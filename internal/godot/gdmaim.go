package godot

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

const (
	GDMaimAddonDir            = "addons/gdmaim"
	GDMaimArchivePrefix       = "gdmaim-0.4.0/addons/gdmaim/"
	GDMaimWhitelistFile       = "addons/gdmaim/user/ignore_tokens.txt"
	GDMaimAllowedNamesFile    = ".gdmaim/grg-rename.txt"
	GDMaimCompletionPrefix    = "GRG_GDMAIM_M1 scripts="
	GDMaimMapReadyBanner      = "GRG_GDMAIM_M3 private map sealed before PCK write"
	PinnedGDMaimArchiveSHA256 = "9d526d3a71f86bc9213dc8a554859c868ec88e0569cd71de8e459be376549fec"
	PinnedGDBCDLLRel          = "gdbc/windows/gdbc.windows.template_release.x86_64.dll"
	PinnedGDBCDLLSHA256       = "6a53f7d9d7131f51a7fc6ddbae362bd698aba45cfb9cf672798ca3c2acac2d1f"
)

type patchPair struct {
	old string
	new string
}

const gdmaimUIDFilter = "\nfunc _grg_filter_uid_cache(raw: PackedByteArray) -> PackedByteArray:\n" +
	"\tvar filtered := PackedByteArray()\n" +
	"\tfiltered.resize(4)\n" +
	"\tvar kept := 0\n" +
	"\tvar cursor := 4\n" +
	"\tif raw.size() < cursor:\n" +
	"\t\tpush_error(\"GRG M1: truncated UID cache header\")\n" +
	"\t\treturn raw\n" +
	"\tfor i in range(raw.decode_u32(0)):\n" +
	"\t\tif cursor + 12 > raw.size():\n" +
	"\t\t\tpush_error(\"GRG M1: truncated UID cache entry\")\n" +
	"\t\t\treturn raw\n" +
	"\t\tvar end := cursor + 12 + raw.decode_u32(cursor + 8)\n" +
	"\t\tif end > raw.size():\n" +
	"\t\t\tpush_error(\"GRG M1: truncated UID cache path\")\n" +
	"\t\t\treturn raw\n" +
	"\t\tvar resource_path := raw.slice(cursor + 12, end).get_string_from_utf8()\n" +
	"\t\tif not resource_path.begins_with(_addon_path):\n" +
	"\t\t\tfiltered.append_array(raw.slice(cursor, end))\n" +
	"\t\t\tkept += 1\n" +
	"\t\tcursor = end\n" +
	"\tif cursor != raw.size():\n" +
	"\t\tpush_error(\"GRG M1: unexpected UID cache data\")\n" +
	"\t\treturn raw\n" +
	"\tfiltered.encode_u32(0, kept)\n" +
	"\treturn filtered\n\n"

var gdmaimPatches = map[string][]patchPair{
	"plugin.gd": {
		{
			old: "\tadd_export_plugin(script_processor)\n",
			new: "\tadd_export_plugin(script_processor)\n" +
				"\tif DisplayServer.get_name() == \"headless\":\n\t\treturn\n",
		},
		{
			old: "\tremove_export_plugin(script_processor)\n",
			new: "\tremove_export_plugin(script_processor)\n" +
				"\tif DisplayServer.get_name() == \"headless\":\n\t\treturn\n",
		},
	},
	"export_plugin.gd": {
		{
			old: "\nvar settings : _Settings\n",
			new: "\nconst _GRG_UID_CACHE := \"res://.godot/uid_cache.bin\"\n" +
				"const _GRG_EDITOR_PLUGINS := \"editor_plugins/enabled\"\n" +
				"\nvar _grg_original_plugins: Variant\n" +
				"var _grg_plugin_settings_changed := false\n" +
				"\nvar settings : _Settings\n",
		},
		{
			old: "\t_godot_files.flush()\n",
			new: "\tif DisplayServer.get_name() == \"headless\":\n" +
				"\t\tif FileAccess.file_exists(_GRG_UID_CACHE):\n" +
				"\t\t\tvar cache := FileAccess.get_file_as_bytes(_GRG_UID_CACHE)\n" +
				"\t\t\t_godot_files.edit(_GRG_UID_CACHE, cache, _grg_filter_uid_cache(cache))\n" +
				"\t\tif ProjectSettings.has_setting(_GRG_EDITOR_PLUGINS):\n" +
				"\t\t\t_grg_original_plugins = ProjectSettings.get_setting(_GRG_EDITOR_PLUGINS)\n" +
				"\t\t\tProjectSettings.set_setting(_GRG_EDITOR_PLUGINS, null)\n" +
				"\t\t\t_grg_plugin_settings_changed = true\n" +
				"\t_godot_files.flush()\n",
		},
		{
			old: "func _export_end() -> void:\n",
			new: "func _export_end() -> void:\n" +
				"\tif _grg_plugin_settings_changed:\n" +
				"\t\tProjectSettings.set_setting(_GRG_EDITOR_PLUGINS, _grg_original_plugins)\n" +
				"\t\t_grg_plugin_settings_changed = false\n",
		},
		{
			old: "\nfunc _clean_libs(target_path : String) -> void:\n",
			new: gdmaimUIDFilter + "\nfunc _clean_libs(target_path : String) -> void:\n",
		},
		{
			old: "\t\tfile.close()\n\t\tprint(\"GDMaim - A source map",
			new: "\t\tfile.close()\n" +
				"\t\tif settings.export_mode == settings.ExportMode.TEXT and not settings.source_map_inject_name:\n" +
				"\t\t\tprint(\"" + GDMaimCompletionPrefix + "\", _exported_script_count)\n" +
				"\t\tprint(\"GDMaim - A source map",
		},
	},
}

var gdmaimFormalPatches = []patchPair{
	{
		old: "\t_symbols.obfuscate_symbols()",
		new: "\tvar allowed := FileAccess.get_file_as_string(\"res://" + GDMaimAllowedNamesFile + "\").split(\"\\n\", false)\n" +
			"\tfor symbol : SymbolTable.Symbol in _symbols._global_symbols.values() + _symbols._local_symbols:\n" +
			"\t\tif not allowed.has(symbol.get_source_name()):\n" +
			"\t\t\t_symbols.lock_symbol_name(symbol.get_source_name())\n" +
			"\t_symbols.obfuscate_symbols()",
	},
	{
		old: "\t_godot_files.flush()\n",
		new: "\t_godot_files.flush()\n" +
			"\t_grg_scripts.clear()\n" +
			"\tfor ext : String in [\"tscn\", \"tres\", \"scn\", \"res\"]:\n" +
			"\t\tfor resource_path : String in _get_files(\"res://\", \".\" + ext):\n" +
			"\t\t\tvar text : String = _binash.get_text(resource_path) if ext in [\"scn\", \"res\"] else FileAccess.get_file_as_string(resource_path)\n" +
			"\t\t\tif text.is_empty():\n" +
			"\t\t\t\tpush_error(\"GRG M3: could not prepare a mapped resource\")\n" +
			"\t\t\t\treturn\n" +
			"\t\t\t_obfuscate_resource(resource_path, text)\n" +
			"\tfor script_path : String in _src_obfuscators:\n" +
			"\t\t_grg_scripts[script_path] = _obfuscate_script(script_path)\n" +
			"\tif _grg_write_map():\n\t\tprint(\"" + GDMaimMapReadyBanner + "\")\n\nvar _grg_scripts : Dictionary = {}\n",
	},
	{
		old: "\t_write_file_str(get_script().resource_path.get_base_dir() + \"/.gitignore\"",
		new: "\tprint(\"" + GDMaimCompletionPrefix + "\", _exported_script_count)\n" +
			"\t_grg_finish_export()\n\n\nfunc _grg_write_map() -> bool:\n" +
			"\t_write_file_str(get_script().resource_path.get_base_dir() + \"/.gitignore\"",
	},
	{
		old: "\t\tif settings.export_mode == settings.ExportMode.TEXT and not settings.source_map_inject_name:\n" +
			"\t\t\tprint(\"" + GDMaimCompletionPrefix + "\", _exported_script_count)\n" +
			"\t\tprint(\"GDMaim - A source map has been saved to '\" + full_source_map_path + \"'\")\n" +
			"\telse:\n\t\tpush_warning(\"GDMaim - Failed to write source map to '\" + full_source_map_path + \"'!\")",
		new: "\t\treturn true\n\tpush_error(\"GRG M3: could not archive private source map\")\n\treturn false\n\n\n" +
			"func _grg_finish_export() -> void:",
	},
	{
		old: "_obfuscate_resource(path, FileAccess.get_file_as_string(path))",
		new: "_res_obfuscators[path].get_data()",
	},
	{
		old: "var data : String = _binash.get_text(path)\n\t\t\t\n\t\t\tif !data.is_empty():\n" +
			"\t\t\t\tdata = _obfuscate_resource(path, data)",
		new: "var data : String = _res_obfuscators[path].get_data()\n\t\t\t\n\t\t\tif !data.is_empty():",
	},
	{
		old: "var code : String = _obfuscate_script(path)",
		new: "var code : String = _grg_scripts[path]",
	},
}

var (
	reEditorSection      = regexp.MustCompile(`(?ms)^\[editor_plugins\][ \t]*\r?\n(.*?)(?:^\[|\z)`)
	reEmptyEditorPlugins = regexp.MustCompile(`^\s*(?:enabled\s*=\s*PackedStringArray\(\s*\)\s*)?$`)
	reGDMaimCompletion   = regexp.MustCompile(`(?m)^` + regexp.QuoteMeta(GDMaimCompletionPrefix) + `([1-9]\d{0,6})\s*$`)
)

// GDMaimReport summarizes verified GDMaim obfuscation evidence for a release build.
type GDMaimReport struct {
	ArchiveSHA256   string `json:"archive_sha256"`
	MapPath         string `json:"map_path"`
	MapSHA256       string `json:"map_sha256"`
	ExportedScripts int    `json:"exported_scripts"`
	RenamedSymbols  int    `json:"renamed_symbols"`
	WhitelistCount  int    `json:"whitelist_count"`
	FormalAllowlist bool   `json:"formal_allowlist"`
	Seed            int64  `json:"seed"`
}

// VerifyGDMaimArchive validates the pinned GDMaim 0.4.0 archive on disk.
func VerifyGDMaimArchive(archivePath string) (string, string, error) {
	safe, err := guard.SafePath(archivePath)
	if err != nil {
		return "", "", err
	}
	fi, err := os.Stat(safe)
	if err != nil || fi.IsDir() {
		return "", "", guard.NewCodedError("DEPENDENCY_MISMATCH", "Pinned GDMaim archive not found: "+safe)
	}
	sha, err := guard.FileDigest(safe)
	if err != nil {
		return "", "", err
	}
	if !strings.EqualFold(sha, PinnedGDMaimArchiveSHA256) {
		return "", "", guard.NewCodedError("DEPENDENCY_MISMATCH", "Pinned GDMaim 0.4.0 archive SHA-256 mismatch (got "+sha+").")
	}
	return safe, strings.ToLower(sha), nil
}

// InstallGDMaimFork extracts the pinned GDMaim 0.4.0 addon into stageDir/addons/gdmaim
// and applies exact single-match headless/security patches (1-to-1 with Python fork.py).
func InstallGDMaimFork(archivePath, stageDir string, formal bool) error {
	safeArchive, _, err := VerifyGDMaimArchive(archivePath)
	if err != nil {
		return err
	}
	zr, err := zip.OpenReader(safeArchive)
	if err != nil {
		return guard.NewCodedError("DEPENDENCY_MISMATCH", "Cannot open GDMaim archive: "+err.Error())
	}
	defer zr.Close()

	allowedGDBC := map[string]bool{
		PinnedGDBCDLLRel:          true,
		"gdbc/gdbc.gdextension":   true,
		"gdbc/LICENSE.md":         true,
	}
	installed := map[string]bool{}

	for _, f := range zr.File {
		if f.FileInfo().IsDir() || !strings.HasPrefix(f.Name, GDMaimArchivePrefix) {
			continue
		}
		if f.Mode()&os.ModeSymlink != 0 {
			return guard.NewCodedError("DEPENDENCY_MISMATCH", "GDMaim archive contains unexpected symlink.")
		}
		rel := strings.TrimPrefix(f.Name, GDMaimArchivePrefix)
		if err := guard.ValidateRelativePOSIX(rel); err != nil {
			return guard.NewCodedError("DEPENDENCY_MISMATCH", "Unsafe path inside GDMaim archive: "+rel)
		}
		if strings.HasPrefix(rel, "gdbc/") && !allowedGDBC[rel] {
			continue
		}
		dst, err := guard.LocalPath(stageDir, GDMaimAddonDir+"/"+rel)
		if err != nil {
			return err
		}
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			return err
		}
		rc, err := f.Open()
		if err != nil {
			return err
		}
		data, readErr := io.ReadAll(rc)
		_ = rc.Close()
		if readErr != nil {
			return readErr
		}
		if patches, ok := gdmaimPatches[rel]; ok {
			text := string(data)
			allPatches := append([]patchPair{}, patches...)
			if formal && rel == "export_plugin.gd" {
				allPatches = append(allPatches, gdmaimFormalPatches...)
			}
			for _, pp := range allPatches {
				if strings.Count(text, pp.old) != 1 {
					return guard.NewCodedError("DEPENDENCY_MISMATCH", "Pinned GDMaim patch context changed in "+rel)
				}
				text = strings.Replace(text, pp.old, pp.new, 1)
			}
			data = []byte(text)
		}
		out, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
		if err != nil {
			return err
		}
		_, wErr := out.Write(data)
		cErr := out.Close()
		if wErr != nil {
			return wErr
		}
		if cErr != nil {
			return cErr
		}
		installed[rel] = true
	}

	required := []string{"plugin.gd", "export_plugin.gd", "plugin.cfg", PinnedGDBCDLLRel, "gdbc/gdbc.gdextension"}
	for _, req := range required {
		if !installed[req] {
			return guard.NewCodedError("DEPENDENCY_MISMATCH", "Pinned GDMaim addon is incomplete (missing "+req+").")
		}
	}
	dllPath, err := guard.LocalPath(stageDir, GDMaimAddonDir+"/"+PinnedGDBCDLLRel)
	if err != nil {
		return err
	}
	dllSha, err := guard.FileDigest(dllPath)
	if err != nil || !strings.EqualFold(dllSha, PinnedGDBCDLLSHA256) {
		return guard.NewCodedError("DEPENDENCY_MISMATCH", "Pinned gdbc DLL SHA-256 mismatch.")
	}
	return nil
}

// ConfigureGDMaimStage enables addons/gdmaim in the isolated project copy's project.godot
// and writes .gdmaim/export.cfg, ignore_tokens.txt, and optional grg-rename.txt.
func ConfigureGDMaimStage(stageDir, mapDir string, seed int64, whitelist, renameSymbols []string) error {
	if err := guard.RequireDisjoint(stageDir, mapDir, "GDMaim source map directory must be disjoint from staged project."); err != nil {
		return err
	}
	if err := os.MkdirAll(mapDir, 0o755); err != nil {
		return err
	}

	projGodot, err := guard.LocalPath(stageDir, "project.godot")
	if err != nil {
		return err
	}
	raw, err := os.ReadFile(projGodot)
	if err != nil {
		return guard.NewError("Unable to read staged project.godot.")
	}
	raw = bytes.TrimPrefix(raw, []byte{0xEF, 0xBB, 0xBF})
	text := string(raw)
	setting := `enabled=PackedStringArray("res://` + GDMaimAddonDir + `/plugin.cfg")`
	locs := reEditorSection.FindAllStringSubmatchIndex(text, -1)
	if len(locs) > 0 {
		if len(locs) != 1 || !reEmptyEditorPlugins.MatchString(text[locs[0][2]:locs[0][3]]) {
			return guard.NewCodedError("UNSUPPORTED_PROJECT", "GDMaim obfuscation requires editor plugins disabled in the source project.")
		}
		bodyStart, bodyEnd := locs[0][2], locs[0][3]
		text = text[:bodyStart] + setting + "\n\n" + text[bodyEnd:]
	} else {
		text = strings.TrimRight(text, "\r\n") + "\n\n[editor_plugins]\n\n" + setting + "\n"
	}
	if err := guard.AtomicWrite(projGodot, []byte(text)); err != nil {
		return err
	}

	quotedMaps, _ := json.Marshal(filepath.ToSlash(mapDir))
	cfg := fmt.Sprintf(`[obfuscator]
enabled=true
export_vars=true
shuffle_top_level=false

[post_process]
export_mode=0
strip_editor_annotations=false
strip_static_typing=false

[id]
seed=%d
dynamic_seed=false
target_length=11

[source_mapping]
filepath=%s
compress=false
inject_name=false

[exclude_files_category]
custom_tokens_enabled=true
custom_tokens_as_regex_enabled=false
`, seed, string(quotedMaps))

	writeStageFile := func(rel string, body []byte) error {
		p, err := guard.LocalPath(stageDir, rel)
		if err != nil {
			return err
		}
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			return err
		}
		return guard.AtomicWrite(p, body)
	}

	if err := writeStageFile(".gdmaim/.gdignore", []byte{}); err != nil {
		return err
	}
	if err := writeStageFile(".gdmaim/export.cfg", []byte(cfg)); err != nil {
		return err
	}
	var wlBuf strings.Builder
	for _, w := range whitelist {
		wlBuf.WriteString(w)
		wlBuf.WriteByte('\n')
	}
	if err := writeStageFile(GDMaimWhitelistFile, []byte(wlBuf.String())); err != nil {
		return err
	}
	if len(renameSymbols) > 0 {
		if err := writeStageFile(GDMaimAllowedNamesFile, []byte(strings.Join(renameSymbols, "\n")+"\n")); err != nil {
			return err
		}
	}
	return nil
}

// VerifyGDMaimExport verifies the GDMaim completion marker, private .gd.map JSON v2.0,
// absence of private artifacts in the exported PCK, exact match between every obfuscated
// script's export_code and its PCK entry SHA-256, whitelist preservation, and >0 renamed symbols.
func VerifyGDMaimExport(projectRoot, mapDir string, pckInsp *PckInspection, exportLog string, scan *ScanResult, whitelist, renameSymbols []string, formal bool, seed int64) (*GDMaimReport, error) {
	matches := reGDMaimCompletion.FindAllStringSubmatch(exportLog, -1)
	if len(matches) != 1 {
		return nil, guard.NewCodedError("EXPORT_INCOMPLETE", "GDMaim completion marker missing or duplicated in Godot export log.")
	}
	exportedCount, _ := strconv.Atoi(matches[0][1])
	if formal {
		lines := strings.Split(strings.ReplaceAll(exportLog, "\r\n", "\n"), "\n")
		readyCnt := 0
		for _, l := range lines {
			if l == GDMaimMapReadyBanner {
				readyCnt++
			}
		}
		idxReady := strings.Index(exportLog, GDMaimMapReadyBanner)
		idxComp := strings.Index(exportLog, GDMaimCompletionPrefix)
		if readyCnt != 1 || idxReady < 0 || idxComp < 0 || idxReady >= idxComp {
			return nil, guard.NewCodedError("EXPORT_INCOMPLETE", "Private GDMaim mapping hook did not finish before PCK export.")
		}
	}

	mapEntries, err := filepath.Glob(filepath.Join(mapDir, "*.gd.map"))
	if err != nil || len(mapEntries) != 1 {
		return nil, guard.NewCodedError("EXPORT_INCOMPLETE", "Expected exactly one private *.gd.map file in "+mapDir)
	}
	mapPath := mapEntries[0]
	rawMap, err := os.ReadFile(mapPath)
	if err != nil || len(rawMap) < 2 || len(rawMap) > 128*1024*1024 || rawMap[0] != 0xff {
		return nil, guard.NewCodedError("MAPPING_INVALID", "Expected unchanged uncompressed GDMaim source map starting with 0xFF.")
	}
	mapSha := guard.DigestBytes(rawMap)

	var doc struct {
		Version string `json:"version"`
		Scripts map[string]struct {
			SourceCode string `json:"source_code"`
			ExportCode string `json:"export_code"`
		} `json:"scripts"`
		Symbols struct {
			Source map[string]string `json:"source"`
		} `json:"symbols"`
	}
	if err := json.Unmarshal(rawMap[1:], &doc); err != nil || doc.Version != "2.0" {
		return nil, guard.NewCodedError("MAPPING_INVALID", "Unsupported or invalid GDMaim source map JSON (expected version 2.0).")
	}

	// Build PCK entry index and reject any private artifact leakage.
	indexed := map[string]PckEntry{}
	for _, e := range pckInsp.Entries {
		p := strings.TrimPrefix(e.Path, "res://")
		if strings.HasPrefix(p, GDMaimAddonDir+"/") || strings.HasSuffix(p, ".gd.map") || p == filepath.Base(mapPath) {
			return nil, guard.NewCodedError("PRIVATE_ARTIFACT", "PCK payload leaked private GDMaim artifact: "+p)
		}
		if strings.EqualFold(e.SHA256, mapSha) || strings.EqualFold(e.SHA256, PinnedGDBCDLLSHA256) {
			return nil, guard.NewCodedError("PRIVATE_ARTIFACT", "PCK payload contains private source map or gdbc DLL bytes.")
		}
		indexed[p] = e
	}
	if _, ok := indexed["project.binary"]; !ok {
		return nil, guard.NewCodedError("EXPORT_INCOMPLETE", "Exported PCK is missing project.binary.")
	}
	if exportedCount != scan.ScriptCount {
		return nil, guard.NewCodedError("EXPORT_INCOMPLETE", fmt.Sprintf("GDMaim exported %d scripts, expected %d.", exportedCount, scan.ScriptCount))
	}

	// Verify every scanned .gd script matches its obfuscated export_code inside the PCK.
	anyScriptChanged := false
	for _, scPath := range scan.Scripts {
		outRec, ok := doc.Scripts["res://"+scPath]
		entry, okPCK := indexed[scPath]
		if !ok || !okPCK || outRec.ExportCode == "" {
			return nil, guard.NewCodedError("EXPORT_INCOMPLETE", "Planned script missing from GDMaim map or PCK: "+scPath)
		}
		if !strings.EqualFold(guard.DigestBytes([]byte(outRec.ExportCode)), entry.SHA256) {
			return nil, guard.NewCodedError("EXPORT_INCOMPLETE", "PCK script bytes do not match GDMaim export_code: "+scPath)
		}
		srcPath, err := guard.LocalPath(projectRoot, scPath)
		if err != nil {
			return nil, err
		}
		if srcSha, err := guard.FileDigest(srcPath); err == nil && !strings.EqualFold(srcSha, entry.SHA256) {
			anyScriptChanged = true
		}
	}

	// Enforce whitelist preservation & optional explicit rename allowlist.
	for _, name := range whitelist {
		if mapped, ok := doc.Symbols.Source[name]; ok && mapped != name {
			return nil, guard.NewCodedError("WHITELIST_VIOLATION", "GDMaim renamed a whitelisted symbol: "+name)
		}
	}
	changed := map[string]bool{}
	for oldSym, newSym := range doc.Symbols.Source {
		if oldSym != newSym {
			changed[oldSym] = true
		}
	}
	if len(renameSymbols) > 0 {
		allowed := map[string]bool{}
		for _, s := range renameSymbols {
			allowed[s] = true
		}
		if len(changed) != len(allowed) {
			return nil, guard.NewCodedError("WHITELIST_VIOLATION", "Actual renamed GDMaim symbols differ from --gdmaim-rename allowlist.")
		}
		for s := range changed {
			if !allowed[s] {
				return nil, guard.NewCodedError("WHITELIST_VIOLATION", "GDMaim renamed symbol outside --gdmaim-rename allowlist: "+s)
			}
		}
	}
	if len(changed) == 0 || !anyScriptChanged {
		return nil, guard.NewCodedError("EXPORT_INCOMPLETE", "No renamed symbols and changed script bytes were established.")
	}

	return &GDMaimReport{
		ArchiveSHA256:   PinnedGDMaimArchiveSHA256,
		MapPath:         mapPath,
		MapSHA256:       mapSha,
		ExportedScripts: exportedCount,
		RenamedSymbols:  len(changed),
		WhitelistCount:  len(whitelist),
		FormalAllowlist: len(renameSymbols) > 0,
		Seed:            seed,
	}, nil
}

func mergeWhitelist(scan *ScanResult, extra []string) []string {
	seen := map[string]bool{}
	var out []string
	if scan != nil {
		for _, k := range scan.Whitelist {
			k = strings.TrimSpace(k)
			if k != "" && !seen[k] {
				seen[k] = true
				out = append(out, k)
			}
		}
	}
	for _, k := range extra {
		k = strings.TrimSpace(k)
		if k != "" && !seen[k] {
			seen[k] = true
			out = append(out, k)
		}
	}
	sort.Strings(out)
	return out
}
