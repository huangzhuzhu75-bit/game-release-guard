// Package gamemaker implements zero-dependency read-only project detection,
// GML / Included Files security scanning, and packaged build auditing
// (including read-only IFF FORM chunk inspection of data.win / game.unx)
// for GameMaker projects.
package gamemaker

import (
	"encoding/binary"
	"encoding/json"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

var (
	skipDirs = map[string]bool{
		".git": true, guard.StateDir: true, "build": true, "dist": true, "output": true,
	}
	symbolExts = map[string]bool{
		".pdb": true, ".debug": true, ".sym": true, ".map": true, ".ilk": true,
	}
	riskyIncludedExts = map[string]bool{
		".env": true, ".pem": true, ".key": true, ".p12": true, ".pfx": true,
		".pdb": true, ".sql": true, ".bak": true, ".psd": true, ".blend": true,
	}
	reTrailingComma = regexp.MustCompile(`,(\s*[}\]])`)
	reDebugMode     = regexp.MustCompile(`\bdebug_mode\b`)
	reCodeCompiled  = regexp.MustCompile(`\bcode_is_compiled\s*\(`)
	reCheatHook     = regexp.MustCompile(`(?i)\b(?:show_debug_overlay|god_mode|godmode|skip_level|debug_menu|cheat_console|enable_cheats)\b`)
	reSaveEcon      = regexp.MustCompile(`(?i)\b(?:ini_write_(?:real|string)|file_text_write_string)\b[^\n]{0,80}(?:coins?|gold|money|gems?|currency|wallet|inventory|unlock|score|admin)`)
	reSecretLit     = regexp.MustCompile(`(?i)\b(?:api[_-]?key|client[_-]?secret|password|access[_-]?token|private[_-]?key)\b["']?\s*[:=]\s*["'][^"'\r\n]{8,}["']`)
	rePrivKeyPEM    = regexp.MustCompile(`-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----`)
)

type Finding struct {
	ID       string `json:"id"`
	Status   string `json:"status"`
	File     string `json:"file,omitempty"`
	Line     int    `json:"line,omitempty"`
	Category string `json:"category"`
	Detail   string `json:"detail"`
}

type ProjectInfo struct {
	Root               string `json:"project_root"`
	YYPPath            string `json:"yyp_path"`
	ProjectName        string `json:"project_name"`
	IDEVersion         string `json:"ide_version"`
	ResourceCount      int    `json:"resource_count"`
	IncludedFileCount  int    `json:"included_file_count"`
	ConfigCount        int    `json:"config_count"`
}

// parseLenientJSON strips trailing commas used by GameMaker .yyp / .yy files.
func parseLenientJSON(text string) (map[string]any, error) {
	cleaned := reTrailingComma.ReplaceAllString(text, "$1")
	var out map[string]any
	if err := json.Unmarshal([]byte(cleaned), &out); err != nil {
		return nil, err
	}
	return out, nil
}

// DetectProject resolves a GameMaker project directory or .yyp file.
func DetectProject(raw string) (*ProjectInfo, error) {
	cand, err := guard.SafePath(raw)
	if err != nil {
		return nil, err
	}
	fi, err := os.Stat(cand)
	if err != nil {
		return nil, guard.NewError("Select an existing GameMaker project directory or .yyp file.")
	}

	var root, yypPath string
	if !fi.IsDir() {
		if !strings.EqualFold(filepath.Ext(cand), ".yyp") {
			return nil, guard.NewError("Expected a GameMaker project directory or .yyp file.")
		}
		yypPath = cand
		root = filepath.Dir(cand)
	} else {
		root = cand
		entries, err := os.ReadDir(root)
		if err != nil {
			return nil, err
		}
		var yyps []string
		for _, e := range entries {
			if !e.IsDir() && strings.EqualFold(filepath.Ext(e.Name()), ".yyp") {
				yyps = append(yyps, filepath.Join(root, e.Name()))
			}
		}
		sort.Strings(yyps)
		if len(yyps) == 0 {
			return nil, guard.NewError("No .yyp project file found in directory.")
		}
		if len(yyps) > 1 {
			return nil, guard.NewError("Multiple .yyp files found; pass the specific .yyp file path.")
		}
		yypPath = yyps[0]
	}

	b, err := os.ReadFile(yypPath)
	if err != nil {
		return nil, err
	}
	text, _ := guard.DecodeConfig(b)
	doc, err := parseLenientJSON(text)
	if err != nil {
		return nil, guard.NewError("Invalid GameMaker .yyp JSON: " + err.Error())
	}

	info := &ProjectInfo{
		Root:       root,
		YYPPath:    yypPath,
		IDEVersion: "unknown",
	}
	if name, ok := doc["name"].(string); ok {
		info.ProjectName = name
	}
	if md, ok := doc["MetaData"].(map[string]any); ok {
		if v, ok := md["IDEVersion"].(string); ok && strings.TrimSpace(v) != "" {
			info.IDEVersion = strings.TrimSpace(v)
		}
	}
	if res, ok := doc["resources"].([]any); ok {
		info.ResourceCount = len(res)
	}
	if inc, ok := doc["IncludedFiles"].([]any); ok {
		info.IncludedFileCount = len(inc)
	}
	if cfgs, ok := doc["configs"].(map[string]any); ok {
		if children, ok := cfgs["children"].([]any); ok {
			info.ConfigCount = 1 + len(children)
		} else {
			info.ConfigCount = 1
		}
	}

	return info, nil
}

// Scan performs read-only GameMaker project inspection and optional packaged build audit
// under the default one-click automatic deployment profile detection (auto).
func Scan(rawProject, rawBuild string) (map[string]any, error) {
	return ScanWithProfile(rawProject, rawBuild, guard.ProfileAuto)
}

// ScanWithProfile performs read-only GameMaker project inspection and optional packaged
// build audit under the requested DeploymentProfile (auto default, offline, or online).
func ScanWithProfile(rawProject, rawBuild string, profile guard.DeploymentProfile) (map[string]any, error) {
	normProfile, err := guard.ParseDeploymentProfile(string(profile))
	if err != nil {
		return nil, err
	}
	info, err := DetectProject(rawProject)
	if err != nil {
		return nil, err
	}
	profRes, err := guard.ResolveEffectiveProfile(normProfile, info.Root, []string{info.Root}, rawBuild, skipDirs)
	if err != nil {
		return nil, err
	}
	profile = profRes.Active

	findings := []Finding{}
	gmlFiles := []string{}
	includedFiles := []string{}
	secretHits := 0

	findings = append(findings, Finding{
		ID:       "GM_IDE_VS_RUNTIME",
		Status:   "REVIEW",
		File:     filepath.Base(info.YYPPath),
		Category: "runtime",
		Detail:   fmt.Sprintf("Recorded MetaData.IDEVersion=%s. IDEVersion is not the Runtime version; confirm actual Runtime channel (GMS2 Runtime vs GMRT) and YYC target in build logs.", info.IDEVersion),
	})

	// Walk project for .gml scripts and datafiles/ (Included Files)
	if walkErr := filepath.WalkDir(info.Root, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		rel, _ := filepath.Rel(info.Root, path)
		relSlash := filepath.ToSlash(rel)
		if path != info.Root && (d.Type()&os.ModeSymlink != 0 || guard.IsLinked(path)) {
			return guard.NewError("Refusing symlink or junction inside GameMaker project: " + relSlash)
		}
		if d.IsDir() {
			if skipDirs[d.Name()] {
				return filepath.SkipDir
			}
			return nil
		}
		ext := strings.ToLower(filepath.Ext(d.Name()))
		parts := strings.Split(strings.ToLower(relSlash), "/")

		if len(parts) >= 2 && parts[0] == "datafiles" {
			includedFiles = append(includedFiles, relSlash)
			if riskyIncludedExts[ext] {
				findings = append(findings, Finding{
					ID:       "GM_RISKY_INCLUDED_FILE",
					Status:   "FAIL",
					File:     relSlash,
					Category: "included_files",
					Detail:   "Sensitive or non-release file inside datafiles/ (Included Files ship directly with the game); exclude or remove before release.",
				})
			}
			// Also scan small text datafiles for secret literals
			if fi, err := d.Info(); err == nil && fi.Size() <= 512*1024 && (ext == ".json" || ext == ".ini" || ext == ".txt" || ext == ".cfg" || ext == ".xml") {
				if b, err := os.ReadFile(path); err == nil {
					text, _ := guard.DecodeConfig(b)
					if rePrivKeyPEM.MatchString(text) || reSecretLit.MatchString(text) {
						secretHits++
						findings = append(findings, Finding{
							ID:       "HARDCODED_SECRET",
							Status:   "FAIL",
							File:     relSlash,
							Category: "secret",
							Detail:   "Potential secret or private key material inside datafiles/ (value redacted); Included Files are publicly readable.",
						})
					}
				}
			}
			return nil
		}

		if ext != ".gml" {
			return nil
		}
		gmlFiles = append(gmlFiles, relSlash)
		fi, err := d.Info()
		if err != nil || fi.Size() > 2*1024*1024 {
			return nil
		}
		b, err := os.ReadFile(path)
		if err != nil {
			return nil
		}
		text, _ := guard.DecodeConfig(b)
		lines := strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n")
		for i, line := range lines {
			ln := i + 1
			if rePrivKeyPEM.MatchString(line) {
				secretHits++
				findings = append(findings, Finding{
					ID:       "PRIVATE_KEY_MATERIAL",
					Status:   "FAIL",
					File:     relSlash,
					Line:     ln,
					Category: "secret",
					Detail:   "Private-key PEM marker in GML script; remove credentials from client code.",
				})
			} else if reSecretLit.MatchString(line) {
				secretHits++
				detail := "Potential hardcoded secret in GML script (value redacted); keep private keys and credentials outside the game repository and release build."
				if profile == guard.ProfileOnline {
					detail = "Potential hardcoded secret in GML script (value redacted); move server credentials off the client."
				}
				findings = append(findings, Finding{
					ID:       "HARDCODED_SECRET",
					Status:   "FAIL",
					File:     relSlash,
					Line:     ln,
					Category: "secret",
					Detail:   detail,
				})
			} else if litLen, ent, ok := guard.FindHighEntropyLiteral(line); ok {
				secretHits++
				findings = append(findings, Finding{
					ID:       "HIGH_ENTROPY_LITERAL",
					Status:   "REVIEW",
					File:     relSlash,
					Line:     ln,
					Category: "secret",
					Detail:   fmt.Sprintf("High-entropy string literal candidate in GML (length=%d, entropy=%.2f bits/char, value redacted); confirm whether this is a secret/token.", litLen, ent),
				})
			}
			if reDebugMode.MatchString(line) {
				findings = append(findings, Finding{
					ID:       "GM_DEBUG_MODE_CHECK",
					Status:   "REVIEW",
					File:     relSlash,
					Line:     ln,
					Category: "debug",
					Detail:   "debug_mode checks runtime debugger state and does not physically strip development code from release builds.",
				})
			}
			if reCodeCompiled.MatchString(line) {
				findings = append(findings, Finding{
					ID:       "GM_CODE_IS_COMPILED_CAVEAT",
					Status:   "REVIEW",
					File:     relSlash,
					Line:     ln,
					Category: "yyc_vm",
					Detail:   "code_is_compiled() alone does not prove YYC native compilation (official docs note JS targets can also return true).",
				})
			}
			if reCheatHook.MatchString(line) {
				findings = append(findings, Finding{
					ID:       "GM_DEBUG_OR_CHEAT_HOOK",
					Status:   "REVIEW",
					File:     relSlash,
					Line:     ln,
					Category: "debug",
					Detail:   "Potential debug overlay or cheat hook in GML; confirm it is disabled or excluded from release targets.",
				})
			}
			if reSaveEcon.MatchString(line) {
				detail := "Local INI/text save write of progression or currency state; validate bounds on load and handle corrupted saves cleanly in single-player builds."
				if profile == guard.ProfileOnline {
					detail = "Client-side INI/text save write of economy or unlock state; local saves are editable and multiplayer authority must live on a trusted server."
				}
				findings = append(findings, Finding{
					ID:       "GM_LOCAL_ECONOMY_SAVE",
					Status:   "REVIEW",
					File:     relSlash,
					Line:     ln,
					Category: "authority",
					Detail:   detail,
				})
			}
		}
		return nil
	}); walkErr != nil {
		return nil, walkErr
	}
	sort.Strings(gmlFiles)
	sort.Strings(includedFiles)

	// Optional packaged build audit
	var buildAudit map[string]any
	if strings.TrimSpace(rawBuild) != "" {
		ba, err := inspectBuild(info.Root, rawBuild, &findings)
		if err != nil {
			return nil, err
		}
		buildAudit = ba
	}

	// Profile-specific checks (offline leftover dev endpoints vs online TLS/cleartext/boundary)
	profFindings, err := guard.ScanProfileFindings(profile, info.Root, []string{info.Root}, rawBuild, skipDirs)
	if err != nil {
		return nil, err
	}
	for _, pf := range profFindings {
		st := strings.ToUpper(pf.Status)
		firstFile := ""
		firstLine := 0
		if items, ok := pf.Evidence.([]map[string]any); ok && len(items) > 0 {
			firstFile, _ = items[0]["file"].(string)
			firstLine, _ = items[0]["line"].(int)
		}
		findings = append(findings, Finding{
			ID:       pf.ID,
			Status:   st,
			File:     firstFile,
			Line:     firstLine,
			Category: pf.Category,
			Detail:   pf.Detail,
		})
	}
	if uf := guard.UpdateChannelFinding(profRes); uf != nil {
		firstFile := ""
		if len(profRes.UpdateChannelSignals) > 0 {
			firstFile, _, _ = strings.Cut(profRes.UpdateChannelSignals[0], ":")
		}
		findings = append(findings, Finding{
			ID:       uf.ID,
			Status:   strings.ToUpper(uf.Status),
			File:     firstFile,
			Line:     0,
			Category: uf.Category,
			Detail:   uf.Detail,
		})
	}

	sort.Slice(findings, func(i, j int) bool {
		if findings[i].Status != findings[j].Status {
			return statusRank(findings[i].Status) < statusRank(findings[j].Status)
		}
		if findings[i].File != findings[j].File {
			return findings[i].File < findings[j].File
		}
		if findings[i].Line != findings[j].Line {
			return findings[i].Line < findings[j].Line
		}
		return findings[i].ID < findings[j].ID
	})

	blocked := false
	for _, f := range findings {
		if f.Status == "FAIL" {
			blocked = true
			break
		}
	}
	status := "SCANNED"
	gate := "passed_with_manual_review"
	if blocked {
		status = "BLOCKED"
		gate = "failed"
	}

	reconMetaExposed := false
	reconMetaDetail := "no_build_supplied"
	reconSymMaps := 0
	reconHygiene := 0
	reconContainer := "no_build_supplied"
	if buildAudit != nil {
		if rh, ok := buildAudit["runtime_hint"].(string); ok {
			reconMetaDetail = rh
			reconContainer = rh
			reconMetaExposed = (rh == "vm_bytecode_present")
		}
		if n, ok := buildAudit["symbol_and_sourcemap_count"].(int); ok {
			reconSymMaps = n
		} else if n, ok := buildAudit["symbol_count"].(int); ok {
			reconSymMaps += n
		}
		if n, ok := buildAudit["hygiene_leak_count"].(int); ok {
			reconHygiene = n
		}
	}

	out := map[string]any{
		"status":                   status,
		"automated_gate":           gate,
		"requested_profile":        string(profRes.Requested),
		"deployment_profile":       string(profRes.Active),
		"profile_source":           profRes.Source,
		"profile_detected_signals": profRes.DetectedSignals,
		"update_channel_detected":  profRes.UpdateChannelDetected,
		"update_channel_kind":      profRes.UpdateChannelKind,
		"update_channel_signals":   profRes.UpdateChannelSignals,
		"update_channel_guidance":  profRes.UpdateChannelGuidance,
		"profile_guidance":         profRes.Guidance,
		"engine":              "gamemaker",
		"project_name":        info.ProjectName,
		"ide_version":         info.IDEVersion,
		"yyp_path":            info.YYPPath,
		"project_root":        info.Root,
		"resource_count":      info.ResourceCount,
		"gml_count":           len(gmlFiles),
		"gml_files":           gmlFiles,
		"included_file_count": len(includedFiles),
		"included_files":      includedFiles,
		"finding_count":       len(findings),
		"findings":            findings,
		"recon_exposure": guard.NewReconExposure(
			len(gmlFiles), reconMetaExposed, reconMetaDetail, reconSymMaps, reconHygiene, secretHits, reconContainer,
			"Read-only static GameMaker exposure summary; YYC native compilation raises analysis cost but is not encryption.",
		),
		"notes": []string{
			"YYC compiles GML to native C++ machine code to raise analysis cost, but YYC is not encryption and does not protect strings or assets.",
			"Do not treat Debug Run as YYC validation; verify the final Create Executable output and build log.",
			"Read-only static audit only; real target-runtime execution testing remains required.",
		},
	}
	if buildAudit != nil {
		out["build_audit"] = buildAudit
	}
	return out, nil
}

type dataWinSummary struct {
	File         string         `json:"file"`
	ValidIFFForm bool           `json:"valid_iff_form"`
	Truncated    bool           `json:"truncated,omitempty"`
	FormSize     uint32         `json:"form_size"`
	ChunkSizes   map[string]int `json:"chunk_sizes"`
	RuntimeHint  string         `json:"runtime_hint"`
}

// inspectDataWin reads IFF FORM chunk headers from data.win / game.unx / game.ios / game.droid.
func inspectDataWin(path, rel string) dataWinSummary {
	sum := dataWinSummary{
		File:        rel,
		ChunkSizes:  map[string]int{},
		RuntimeHint: "unknown",
	}
	f, err := os.Open(path)
	if err != nil {
		return sum
	}
	defer f.Close()

	fi, err := f.Stat()
	if err != nil {
		return sum
	}
	fileSize := fi.Size()

	var hdr [8]byte
	if _, err := io.ReadFull(f, hdr[:]); err != nil {
		return sum
	}
	if string(hdr[:4]) != "FORM" {
		return sum
	}
	sum.ValidIFFForm = true
	sum.FormSize = binary.LittleEndian.Uint32(hdr[4:8])
	if int64(sum.FormSize)+8 > fileSize {
		sum.Truncated = true
	}

	// Walk up to 64 top-level IFF chunks safely, bounded by actual file size
	var ch [8]byte
	pos := int64(8)
	for i := 0; i < 64 && pos+8 <= fileSize; i++ {
		if _, err := io.ReadFull(f, ch[:]); err != nil {
			break
		}
		pos += 8
		tag := string(ch[:4])
		sz := int64(binary.LittleEndian.Uint32(ch[4:8]))
		if sz < 0 || pos+sz > fileSize {
			sum.Truncated = true
			break
		}
		sum.ChunkSizes[tag] = int(sz)
		if _, err := f.Seek(sz, io.SeekCurrent); err != nil {
			break
		}
		pos += sz
	}

	if codeSz, hasCode := sum.ChunkSizes["CODE"]; hasCode {
		if codeSz > 16 {
			sum.RuntimeHint = "vm_bytecode_present"
		} else {
			sum.RuntimeHint = "yyc_or_empty_code_chunk"
		}
	} else if _, hasGen8 := sum.ChunkSizes["GEN8"]; hasGen8 {
		sum.RuntimeHint = "yyc_no_code_chunk"
	}
	return sum
}

func inspectBuild(projectRoot, rawBuild string, findings *[]Finding) (map[string]any, error) {
	buildRoot, err := guard.SafePath(rawBuild)
	if err != nil {
		return nil, err
	}
	fi, err := os.Stat(buildRoot)
	if err != nil || !fi.IsDir() {
		return nil, guard.NewError("Select an existing GameMaker packaged build directory.")
	}
	if err := guard.RequireDisjoint(projectRoot, buildRoot, "Build directory must be separate from the GameMaker source project root."); err != nil {
		return nil, err
	}

	symbols := []string{}
	inlineSourceMaps := []string{}
	sourceLeaks := []string{}
	hygieneLeaks := []string{}
	uniqueRiskFiles := map[string]struct{}{}
	uniqueSymMapFiles := map[string]struct{}{}
	dataFiles := []dataWinSummary{}
	executables := []string{}
	peTargets := []guard.PEBinaryTarget{}

	if walkErr := filepath.WalkDir(buildRoot, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		rel, _ := filepath.Rel(buildRoot, path)
		relSlash := filepath.ToSlash(rel)
		if path != buildRoot && (d.Type()&os.ModeSymlink != 0 || guard.IsLinked(path)) {
			return guard.NewError("Refusing symlink or junction inside GameMaker build directory: " + relSlash)
		}
		if d.IsDir() {
			return nil
		}
		lowerName := strings.ToLower(d.Name())
		ext := strings.ToLower(filepath.Ext(d.Name()))

		isSym := symbolExts[ext] || strings.Contains("/"+strings.ToLower(relSlash)+"/", ".dsym/") || strings.HasSuffix(lowerName, ".dsym") || ext == ".dwp"
		if isSym {
			symbols = append(symbols, relSlash)
			uniqueRiskFiles[relSlash] = struct{}{}
			uniqueSymMapFiles[relSlash] = struct{}{}
		}
		isSrcLeak := !isSym && (ext == ".yyp" || ext == ".yy" || ext == ".gml" || riskyIncludedExts[ext])
		if isSrcLeak {
			sourceLeaks = append(sourceLeaks, relSlash)
			uniqueRiskFiles[relSlash] = struct{}{}
		}
		artifact, symbol := guard.BuildHygieneKinds(relSlash, path)
		if artifact != "" || symbol != "" {
			uniqueRiskFiles[relSlash] = struct{}{}
			if !isSym && !isSrcLeak {
				hygieneLeaks = append(hygieneLeaks, relSlash)
			}
		}
		if symbol != "" {
			uniqueSymMapFiles[relSlash] = struct{}{}
		}
		if symbol == "inline_sourcemap" {
			inlineSourceMaps = append(inlineSourceMaps, relSlash)
		}
		if lowerName == "data.win" || lowerName == "game.unx" || lowerName == "game.ios" || lowerName == "game.droid" {
			dataFiles = append(dataFiles, inspectDataWin(path, relSlash))
		}
		if ext == ".exe" || ext == ".app" || ext == ".appimage" {
			executables = append(executables, relSlash)
		}
		if guard.IsWindowsPEFilename(relSlash) {
			peTargets = append(peTargets, guard.PEBinaryTarget{FullPath: path, RelPath: relSlash})
		}
		return nil
	}); walkErr != nil {
		return nil, walkErr
	}

	sort.Strings(symbols)
	sort.Strings(inlineSourceMaps)
	sort.Strings(sourceLeaks)
	sort.Strings(hygieneLeaks)
	sort.Strings(executables)

	if len(symbols) > 0 {
		*findings = append(*findings, Finding{
			ID:       "GM_DEBUG_SYMBOLS_LEAK",
			Status:   "FAIL",
			File:     symbols[0],
			Category: "build_leak",
			Detail:   fmt.Sprintf("Packaged build contains %d debug symbol file(s) (.pdb/.debug/.sym/.map/.dSYM); separate private symbols before release.", len(symbols)),
		})
	}
	if len(sourceLeaks) > 0 {
		*findings = append(*findings, Finding{
			ID:       "GM_SOURCE_OR_SENSITIVE_LEAK",
			Status:   "FAIL",
			File:     sourceLeaks[0],
			Category: "build_leak",
			Detail:   fmt.Sprintf("Packaged build contains %d source or sensitive file(s) (.yyp/.yy/.gml/.env/.key/etc.); remove from release package.", len(sourceLeaks)),
		})
	}
	if len(hygieneLeaks) > 0 {
		*findings = append(*findings, Finding{
			ID:       "RELEASE_HYGIENE_LEAK",
			Status:   "FAIL",
			File:     hygieneLeaks[0],
			Category: "hygiene",
			Detail:   fmt.Sprintf("Packaged build contains %d leaked .git, .env, or inline sourceMappingURL=data: artifact(s); exclude before release.", len(hygieneLeaks)),
		})
	}

	runtimeSummary := "not_detected"
	for _, dw := range dataFiles {
		runtimeSummary = dw.RuntimeHint
		switch dw.RuntimeHint {
		case "vm_bytecode_present":
			*findings = append(*findings, Finding{
				ID:       "GM_VM_BYTECODE_DETECTED",
				Status:   "REVIEW",
				File:     dw.File,
				Category: "yyc_vm",
				Detail:   fmt.Sprintf("%s contains a non-empty IFF CODE chunk (%d bytes), indicating VM bytecode; evaluate YYC native compilation if supported by your target/Runtime.", dw.File, dw.ChunkSizes["CODE"]),
			})
		case "yyc_no_code_chunk", "yyc_or_empty_code_chunk":
			*findings = append(*findings, Finding{
				ID:       "GM_YYC_INDICATOR",
				Status:   "REVIEW",
				File:     dw.File,
				Category: "yyc_vm",
				Detail:   fmt.Sprintf("%s has no VM CODE bytecode payload (consistent with YYC); remember YYC is native compilation, not encryption, and strings/assets remain inspectable.", dw.File),
			})
		}
	}

	authFinding, authSummary, err := guard.AuditWindowsAuthenticode(peTargets)
	if err != nil {
		return nil, err
	}
	if authFinding != nil {
		firstFile := ""
		if len(authSummary.UnsignedFiles) > 0 {
			firstFile = authSummary.UnsignedFiles[0]
		} else if len(authSummary.SignedFiles) > 0 {
			firstFile = authSummary.SignedFiles[0]
		}
		*findings = append(*findings, Finding{
			ID:       authFinding.ID,
			Status:   strings.ToUpper(authFinding.Status),
			File:     firstFile,
			Category: authFinding.Category,
			Detail:   authFinding.Detail,
		})
	}

	return map[string]any{
		"build_root":                 buildRoot,
		"executables":                executables,
		"data_containers":            dataFiles,
		"runtime_hint":               runtimeSummary,
		"symbol_count":               len(symbols),
		"inline_source_map_count":    len(inlineSourceMaps),
		"symbol_and_sourcemap_count": len(uniqueSymMapFiles),
		"hygiene_leak_count":         len(uniqueRiskFiles),
		"symbols":                    symbols,
		"inline_source_maps":         inlineSourceMaps,
		"source_leaks":               sourceLeaks,
		"hygiene_leaks":              hygieneLeaks,
		"authenticode":               authSummary,
	}, nil
}

func statusRank(s string) int {
	switch s {
	case "FAIL":
		return 0
	case "WARN":
		return 1
	case "REVIEW":
		return 2
	case "PASS":
		return 3
	default:
		return 4
	}
}
