package godot

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

const (
	EnvKeyHex         = "GRG_GODOT_ASSET_KEY_HEX"
	EnvKeyVersion     = "GRG_GODOT_ASSET_KEY_VERSION"
	EnvSignSeedHex    = "GRG_RELEASE_SIGNING_SEED_HEX"
	EnvSignKeyVersion = "GRG_RELEASE_SIGNING_KEY_VERSION"
	GodotExportKV     = "GODOT_SCRIPT_ENCRYPTION_KEY"
)

var (
	reGodotBanner = regexp.MustCompile(`^(4\.6\.3|4\.7\.2)\.stable\.official`)
	reEngineErr   = regexp.MustCompile(`(?m)^\s*(?:ERROR|SCRIPT ERROR|USER ERROR):`)
	reBenignLeak  = regexp.MustCompile(`^\s*ERROR:\s*(?:\d+\s+RID allocations of type .+ were leaked at exit\.|Texture with GL ID of \d+: leaked \d+ bytes\.)\s*$`)
	reCleanID     = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`)
	reHex64       = regexp.MustCompile(`^[0-9a-fA-F]{64}$`)
)

type ProbeSpec struct {
	Arguments      []string `json:"arguments"`
	RequiredOutput []string `json:"required_output"`
}

type ReleaseOptions struct {
	ProjectDir           string
	WorkDir              string
	EditorPath           string
	TemplatePath         string
	TemplateReceipt      string
	ProbeSpecPath        string
	ProjectID            string
	BuildID              string
	KeyVersion           int
	SigningKeyVersion    int
	PckDirectoryOpen     bool
	ExcludeAssets        string
	GDMaimArchive        string
	GDMaimSeed           int64
	GDMaimRenameSymbols  []string
	GDMaimExtraWhitelist []string
}

type ReleasePlan struct {
	Schema               int         `json:"schema"`
	ToolVersion          string      `json:"tool_version"`
	ProjectID            string      `json:"project_id"`
	BuildID              string      `json:"build_id"`
	Engine               string      `json:"engine"`
	EngineBanner         string      `json:"engine_banner"`
	ProjectRoot          string      `json:"project_root"`
	WorkDir              string      `json:"work_dir"`
	EditorPath           string      `json:"editor_path"`
	EditorSHA256         string      `json:"editor_sha256"`
	TemplatePath         string      `json:"template_path"`
	TemplateSHA256       string      `json:"template_sha256"`
	Encrypted            bool        `json:"encrypted"`
	KeyVersion           int         `json:"key_version"`
	SigningKeyVersion    int         `json:"signing_key_version"`
	DirectoryEncrypt     bool        `json:"directory_encrypted"`
	ExcludeAssets        string      `json:"exclude_assets"`
	GDMaimArchive        string      `json:"gdmaim_archive,omitempty"`
	GDMaimArchiveSHA256  string      `json:"gdmaim_archive_sha256,omitempty"`
	GDMaimSeed           int64       `json:"gdmaim_seed,omitempty"`
	GDMaimRenameSymbols  []string    `json:"gdmaim_rename_symbols,omitempty"`
	GDMaimExtraWhitelist []string    `json:"gdmaim_extra_whitelist,omitempty"`
	ProbeSpec            *ProbeSpec  `json:"probe_spec,omitempty"`
	Scan                 *ScanResult `json:"scan"`
}

func resolveConsoleEditor(editor string) string {
	dir := filepath.Dir(editor)
	base := filepath.Base(editor)
	low := strings.ToLower(base)
	if strings.HasSuffix(low, "_console.exe") {
		return editor
	}
	if strings.HasSuffix(low, ".exe") {
		cand := filepath.Join(dir, base[:len(base)-4]+"_console.exe")
		if fi, err := os.Stat(cand); err == nil && !fi.IsDir() {
			return cand
		}
	}
	return editor
}

func probeEditorVersion(editor string) (string, string, error) {
	runner := resolveConsoleEditor(editor)
	out, err := exec.Command(runner, "--version").CombinedOutput()
	if err != nil {
		return "", "", guard.NewError("Failed to query Godot editor --version: " + err.Error())
	}
	banner := strings.TrimSpace(string(out))
	if nl := strings.IndexAny(banner, "\r\n"); nl >= 0 {
		banner = strings.TrimSpace(banner[:nl])
	}
	m := reGodotBanner.FindStringSubmatch(banner)
	if len(m) != 2 {
		return "", "", guard.NewError("Unsupported Godot editor version (expected 4.6.3 or 4.7.2 official): " + banner)
	}
	return m[1], banner, nil
}

func validateTemplateReceipt(receiptPath, templatePath, templateSha string, keyVersion int, engineVer string) error {
	safeR, err := guard.SafePath(receiptPath)
	if err != nil {
		return err
	}
	raw, err := os.ReadFile(safeR)
	if err != nil {
		return guard.NewError("Unable to read template receipt JSON.")
	}
	var rec map[string]any
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if err := dec.Decode(&rec); err != nil {
		return guard.NewError("Invalid template receipt JSON.")
	}
	recSha, _ := rec["template_sha256"].(string)
	if !strings.EqualFold(recSha, templateSha) {
		return guard.NewError("Template receipt SHA-256 does not match the supplied --template binary.")
	}
	recEng, _ := rec["engine"].(string)
	if !strings.HasPrefix(recEng, engineVer+".") {
		return guard.NewError("Template receipt engine version does not match editor version " + engineVer + ".")
	}
	if kvMap, ok := rec["key_version"].(map[string]any); ok {
		if v, ok := guard.JSONInt64(kvMap["version"]); !ok || int(v) != keyVersion {
			return guard.NewError("Template receipt key_version does not match --key-version.")
		}
	} else {
		return guard.NewError("Template receipt missing key_version metadata.")
	}
	return nil
}

func loadProbeSpec(p string) (*ProbeSpec, error) {
	if strings.TrimSpace(p) == "" {
		return nil, nil
	}
	safe, err := guard.SafePath(p)
	if err != nil {
		return nil, err
	}
	raw, err := os.ReadFile(safe)
	if err != nil {
		return nil, guard.NewError("Unable to read --probe-spec JSON.")
	}
	var spec ProbeSpec
	if err := json.Unmarshal(raw, &spec); err != nil {
		return nil, guard.NewCodedError("INVALID_PROBE", "Invalid probe specification JSON.")
	}
	if spec.Arguments == nil || spec.RequiredOutput == nil {
		return nil, guard.NewCodedError("INVALID_PROBE", "Probe specification requires arguments and required_output arrays.")
	}
	return &spec, nil
}

// PlanRelease validates all Godot release prerequisites read-only and returns the
// canonical plan together with its SHA-256 digest for --approve-plan binding.
func PlanRelease(opts ReleaseOptions) (*ReleasePlan, string, error) {
	if !reCleanID.MatchString(opts.ProjectID) || !reCleanID.MatchString(opts.BuildID) {
		return nil, "", guard.NewError("project-id and build-id must be non-empty alphanumeric identifiers.")
	}
	if (opts.KeyVersion > 0) != (strings.TrimSpace(opts.TemplateReceipt) != "") {
		return nil, "", guard.NewError("Native AES-256 PCK scope requires both --key-version (>0) and --template-receipt.")
	}
	if (opts.PckDirectoryOpen || strings.TrimSpace(opts.ExcludeAssets) != "") && opts.KeyVersion <= 0 {
		return nil, "", guard.NewError("--pck-directory-open and --exclude-assets require --key-version and --template-receipt.")
	}

	projRoot, err := guard.SafePath(opts.ProjectDir)
	if err != nil {
		return nil, "", err
	}
	workDir, err := guard.SafePath(opts.WorkDir)
	if err != nil {
		return nil, "", err
	}
	if err := guard.RequireDisjoint(projRoot, workDir, "Work directory must be disjoint from the Godot project."); err != nil {
		return nil, "", err
	}
	editorPath, err := guard.SafePath(opts.EditorPath)
	if err != nil {
		return nil, "", err
	}
	if fi, err := os.Stat(editorPath); err != nil || fi.IsDir() {
		return nil, "", guard.NewError("Godot editor executable not found: " + editorPath)
	}
	tplPath, err := guard.SafePath(opts.TemplatePath)
	if err != nil {
		return nil, "", err
	}
	if fi, err := os.Stat(tplPath); err != nil || fi.IsDir() {
		return nil, "", guard.NewError("Godot release template executable not found: " + tplPath)
	}

	engVer, banner, err := probeEditorVersion(editorPath)
	if err != nil {
		return nil, "", err
	}
	editorSha, err := guard.FileDigest(editorPath)
	if err != nil {
		return nil, "", err
	}
	tplSha, err := guard.FileDigest(tplPath)
	if err != nil {
		return nil, "", err
	}
	if opts.KeyVersion > 0 {
		if err := validateTemplateReceipt(opts.TemplateReceipt, tplPath, tplSha, opts.KeyVersion, engVer); err != nil {
			return nil, "", err
		}
	}
	probeSpec, err := loadProbeSpec(opts.ProbeSpecPath)
	if err != nil {
		return nil, "", err
	}
	scanned, err := ScanProject(projRoot)
	if err != nil {
		return nil, "", err
	}

	var gdmaimSafe, gdmaimSha string
	var gdmaimSeed int64
	if strings.TrimSpace(opts.GDMaimArchive) != "" {
		var err error
		gdmaimSafe, gdmaimSha, err = VerifyGDMaimArchive(opts.GDMaimArchive)
		if err != nil {
			return nil, "", err
		}
		gdmaimSeed = opts.GDMaimSeed
		if gdmaimSeed == 0 {
			gdmaimSeed = 20261206
		}
	}
	if opts.SigningKeyVersion <= 0 {
		opts.SigningKeyVersion = 1
	}
	if opts.SigningKeyVersion > 2147483647 {
		return nil, "", guard.NewCodedError("KEY_UNAVAILABLE", "Signing key version must be a positive 31-bit integer.")
	}
	plan := &ReleasePlan{
		Schema:               1,
		ToolVersion:          guard.Version,
		ProjectID:            opts.ProjectID,
		BuildID:              opts.BuildID,
		Engine:               engVer,
		EngineBanner:         banner,
		ProjectRoot:          projRoot,
		WorkDir:              workDir,
		EditorPath:           editorPath,
		EditorSHA256:         editorSha,
		TemplatePath:         tplPath,
		TemplateSHA256:       tplSha,
		Encrypted:            opts.KeyVersion > 0,
		KeyVersion:           opts.KeyVersion,
		SigningKeyVersion:    opts.SigningKeyVersion,
		DirectoryEncrypt:     opts.KeyVersion > 0 && !opts.PckDirectoryOpen,
		ExcludeAssets:        strings.TrimSpace(opts.ExcludeAssets),
		GDMaimArchive:        gdmaimSafe,
		GDMaimArchiveSHA256:  gdmaimSha,
		GDMaimSeed:           gdmaimSeed,
		GDMaimRenameSymbols:  opts.GDMaimRenameSymbols,
		GDMaimExtraWhitelist: opts.GDMaimExtraWhitelist,
		ProbeSpec:            probeSpec,
		Scan:                 scanned,
	}
	canon, err := guard.CanonicalJSON(plan)
	if err != nil {
		return nil, "", err
	}
	return plan, guard.DigestBytes(canon), nil
}

func hasFatalGodotError(logText string) bool {
	for _, line := range strings.Split(strings.ReplaceAll(logText, "\r\n", "\n"), "\n") {
		if reEngineErr.MatchString(line) && !reBenignLeak.MatchString(line) {
			return true
		}
	}
	return false
}

func copyTreeIsolated(srcRoot, dstRoot string) (int, error) {
	skip := map[string]bool{".git": true, ".godot": true, ".gdmaim": true, guard.StateDir: true}
	files, err := guard.WalkFiles(srcRoot, skip)
	if err != nil {
		return 0, err
	}
	if err := os.MkdirAll(dstRoot, 0o755); err != nil {
		return 0, err
	}
	for _, fp := range files {
		rel, err := filepath.Rel(srcRoot, fp)
		if err != nil {
			return 0, err
		}
		posix := filepath.ToSlash(rel)
		dst, err := guard.LocalPath(dstRoot, posix)
		if err != nil {
			return 0, err
		}
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			return 0, err
		}
		in, err := os.Open(fp)
		if err != nil {
			return 0, err
		}
		out, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
		if err != nil {
			_ = in.Close()
			return 0, err
		}
		_, copyErr := io.CopyBuffer(out, in, make([]byte, 1024*1024))
		_ = in.Close()
		closeErr := out.Close()
		if copyErr != nil {
			return 0, copyErr
		}
		if closeErr != nil {
			return 0, closeErr
		}
	}
	return len(files), nil
}

func filteredChildEnv(profileDir string, extra map[string]string) []string {
	blocked := map[string]bool{
		EnvKeyHex: true, EnvKeyVersion: true, GodotExportKV: true,
		"SCRIPT_AES256_ENCRYPTION_KEY":    true,
		"GRG_RELEASE_SIGNING_SEED_HEX":    true,
		"GRG_RELEASE_SIGNING_KEY_VERSION": true,
	}
	var env []string
	for _, kv := range os.Environ() {
		k, _, _ := strings.Cut(kv, "=")
		ku := strings.ToUpper(k)
		if blocked[ku] || ku == "APPDATA" || ku == "LOCALAPPDATA" || ku == "TEMP" || ku == "TMP" {
			continue
		}
		env = append(env, kv)
	}
	appData := filepath.Join(profileDir, "roaming")
	localData := filepath.Join(profileDir, "local")
	tmpDir := filepath.Join(profileDir, "tmp")
	_ = os.MkdirAll(appData, 0o755)
	_ = os.MkdirAll(localData, 0o755)
	_ = os.MkdirAll(tmpDir, 0o755)
	env = append(env,
		"APPDATA="+appData,
		"LOCALAPPDATA="+localData,
		"TEMP="+tmpDir,
		"TMP="+tmpDir,
	)
	for k, v := range extra {
		env = append(env, k+"="+v)
	}
	return env
}

func consumeSigningKeyFromEnv(expectedVersion int) (ed25519.PrivateKey, ed25519.PublicKey, string, error) {
	seedHex := strings.TrimSpace(os.Getenv(EnvSignSeedHex))
	verStr := strings.TrimSpace(os.Getenv(EnvSignKeyVersion))
	// Immediately remove signing secrets from process environment before any child spawns.
	_ = os.Unsetenv(EnvSignSeedHex)
	_ = os.Unsetenv(EnvSignKeyVersion)

	if expectedVersion < 1 || expectedVersion > 2147483647 {
		return nil, nil, "", guard.NewCodedError("KEY_UNAVAILABLE", "Use a positive 31-bit Godot signing key version.")
	}
	if verStr != strconv.Itoa(expectedVersion) {
		return nil, nil, "", guard.NewCodedError("KEY_UNAVAILABLE", "External signing key version ("+EnvSignKeyVersion+") is missing or does not match --signing-key-version.")
	}
	if !reHex64.MatchString(seedHex) {
		return nil, nil, "", guard.NewCodedError("KEY_UNAVAILABLE", "External 64-hex Ed25519 signing seed ("+EnvSignSeedHex+") is missing or malformed.")
	}
	seed, err := hex.DecodeString(seedHex)
	if err != nil || len(seed) != ed25519.SeedSize {
		return nil, nil, "", guard.NewCodedError("KEY_UNAVAILABLE", "Invalid Ed25519 signing seed.")
	}
	nonZero := false
	for _, b := range seed {
		if b != 0 {
			nonZero = true
			break
		}
	}
	if !nonZero {
		clear(seed)
		return nil, nil, "", guard.NewCodedError("KEY_UNAVAILABLE", "Refusing all-zero Ed25519 signing seed.")
	}
	priv := ed25519.NewKeyFromSeed(seed)
	clear(seed)
	pub := make(ed25519.PublicKey, ed25519.PublicKeySize)
	copy(pub, priv.Public().(ed25519.PublicKey))
	return priv, pub, seedHex, nil
}

// BuildRelease executes the approved zero-Python Godot export pipeline in an isolated work directory,
// verifies the exported PCK with pure-Go crypto/aes (or plaintext inspection), runs the optional
// probe spec on the real exported EXE, and signs the release manifest with an externally supplied
// versioned Ed25519 signing seed (GRG_RELEASE_SIGNING_SEED_HEX / GRG_RELEASE_SIGNING_KEY_VERSION).
func BuildRelease(opts ReleaseOptions, approvePlan string) (map[string]any, error) {
	var result map[string]any
	err := guard.WithWriterLock("", func() error {
		plan, planSha, err := PlanRelease(opts)
		if err != nil {
			return err
		}
		if !strings.EqualFold(strings.TrimSpace(approvePlan), planSha) {
			return guard.NewCodedError("PLAN_MISMATCH", "Provided --approve-plan does not match the current plan SHA-256 ("+planSha+").")
		}

		// Validate external signing key & optional AES key BEFORE creating any work directory (zero leftovers on failure!)
		signPriv, signPub, signSeedHex, err := consumeSigningKeyFromEnv(plan.SigningKeyVersion)
		if err != nil {
			return err
		}
		defer clear(signPriv)

		var keyBytes []byte
		var keyHex string
		if plan.Encrypted {
			keyHex = strings.TrimSpace(os.Getenv(EnvKeyHex))
			_ = os.Unsetenv(EnvKeyHex)
			vStr := strings.TrimSpace(os.Getenv(EnvKeyVersion))
			_ = os.Unsetenv(EnvKeyVersion)
			if vStr != "" {
				if v, err := strconv.Atoi(vStr); err != nil || v != plan.KeyVersion {
					return guard.NewCodedError("KEY_VERSION_MISMATCH", EnvKeyVersion+" does not match --key-version.")
				}
			}
			kb, err := hex.DecodeString(keyHex)
			if err != nil || len(kb) != 32 {
				return guard.NewCodedError("MISSING_KEY", "Encrypted Godot build requires a 64-hex AES-256 key in "+EnvKeyHex+".")
			}
			nonZeroAES := false
			for _, b := range kb {
				if b != 0 {
					nonZeroAES = true
					break
				}
			}
			if !nonZeroAES {
				clear(kb)
				return guard.NewCodedError("MISSING_KEY", "Refusing all-zero AES-256 key.")
			}
			keyBytes = kb
			defer clear(keyBytes)
		}

		// Require work dir to be absent or empty so prior builds are never clobbered
		if fi, err := os.Stat(plan.WorkDir); err == nil {
			if !fi.IsDir() {
				return guard.NewError("Work path must be a directory.")
			}
			if ents, err := os.ReadDir(plan.WorkDir); err != nil || len(ents) > 0 {
				return guard.NewError("Work directory must be new or empty; never overwrites an existing build.")
			}
		}

		projCopy := filepath.Join(plan.WorkDir, "project-copy")
		distDir := filepath.Join(plan.WorkDir, "dist")
		logsDir := filepath.Join(plan.WorkDir, "logs")
		envDir := filepath.Join(plan.WorkDir, "godot-env")
		for _, d := range []string{distDir, logsDir, envDir} {
			if err := os.MkdirAll(d, 0o755); err != nil {
				return err
			}
		}
		copiedCount, err := copyTreeIsolated(plan.ProjectRoot, projCopy)
		if err != nil {
			return err
		}

		exePath := filepath.Join(distDir, plan.BuildID+".exe")
		pckPath := filepath.Join(distDir, plan.BuildID+".pck")
		presetName := "Game Release Guard Native"
		incFilter := ""
		if plan.Encrypted {
			incFilter = "*"
		}
		quotedExport, _ := json.Marshal(filepath.ToSlash(exePath))
		quotedTpl, _ := json.Marshal(filepath.ToSlash(plan.TemplatePath))
		presetCfg := fmt.Sprintf(`[preset.0]
name=%q
platform="Windows Desktop"
runnable=true
export_filter="all_resources"
include_filter=""
exclude_filter="addons/gdmaim/*,*.gd.map,*ignore_tokens.txt,export_presets.cfg"
export_path=%s
patches=PackedStringArray()
encryption_include_filters=%q
encryption_exclude_filters=%q
encrypt_pck=%t
encrypt_directory=%t
script_export_mode=0

[preset.0.options]
custom_template/release=%s
binary_format/architecture="x86_64"
binary_format/embed_pck=false
`, presetName, string(quotedExport), incFilter, plan.ExcludeAssets, plan.Encrypted, plan.DirectoryEncrypt, string(quotedTpl))

		if err := guard.AtomicWrite(filepath.Join(projCopy, "export_presets.cfg"), []byte(presetCfg)); err != nil {
			return err
		}

		runner := resolveConsoleEditor(plan.EditorPath)
		var mapDir string
		var whitelist []string
		if plan.GDMaimArchive != "" {
			mapDir = filepath.Join(plan.WorkDir, "private-maps")
			whitelist = mergeWhitelist(plan.Scan, plan.GDMaimExtraWhitelist)
			formal := len(plan.GDMaimRenameSymbols) > 0
			if err := InstallGDMaimFork(plan.GDMaimArchive, projCopy, formal); err != nil {
				return err
			}
			if err := ConfigureGDMaimStage(projCopy, mapDir, plan.GDMaimSeed, whitelist, plan.GDMaimRenameSymbols); err != nil {
				return err
			}
			// Run headless --editor --import so GDMaim addon and uid_cache.bin initialize cleanly
			impCtx, impCancel := context.WithTimeout(context.Background(), 150*time.Second)
			impCmd := exec.CommandContext(impCtx, runner, "--headless", "--path", projCopy, "--editor", "--import")
			impCmd.Env = filteredChildEnv(envDir, nil)
			impOut, impErr := impCmd.CombinedOutput()
			impCancel()
			impLog := string(impOut)
			impLogPath := filepath.Join(logsDir, "godot-import.log")
			_ = guard.AtomicWrite(impLogPath, []byte(impLog))
			if impErr != nil || hasFatalGodotError(impLog) {
				return guard.NewCodedError("GODOT_IMPORT_FAILED", "Godot headless import failed; inspect "+impLogPath)
			}
		}

		// Run real Godot editor headless export
		extraEnv := map[string]string{}
		if plan.Encrypted {
			extraEnv[GodotExportKV] = strings.ToLower(keyHex)
		}
		expCtx, expCancel := context.WithTimeout(context.Background(), 150*time.Second)
		exportCmd := exec.CommandContext(expCtx, runner, "--headless", "--path", projCopy, "--export-release", presetName, exePath)
		exportCmd.Env = filteredChildEnv(envDir, extraEnv)
		exportOut, exportErr := exportCmd.CombinedOutput()
		expCancel()
		exportLog := string(exportOut)
		// Scrub secrets if somehow echoed
		for _, secret := range []string{keyHex, signSeedHex} {
			if secret != "" {
				exportLog = strings.ReplaceAll(exportLog, secret, "[REDACTED]")
				exportLog = strings.ReplaceAll(exportLog, strings.ToLower(secret), "[REDACTED]")
				exportLog = strings.ReplaceAll(exportLog, strings.ToUpper(secret), "[REDACTED]")
			}
		}
		exportLogPath := filepath.Join(logsDir, "godot-export.log")
		_ = guard.AtomicWrite(exportLogPath, []byte(exportLog))
		if exportErr != nil || hasFatalGodotError(exportLog) {
			return guard.NewCodedError("GODOT_EXPORT_FAILED", "Godot headless export failed; inspect "+exportLogPath)
		}
		if _, err := os.Stat(exePath); err != nil {
			return guard.NewCodedError("GODOT_EXPORT_FAILED", "Exported EXE missing: "+exePath)
		}
		if _, err := os.Stat(pckPath); err != nil {
			return guard.NewCodedError("GODOT_EXPORT_FAILED", "Exported PCK missing: "+pckPath)
		}

		// Pure-Go PCK v3/v4 inspection (AES-256 or plaintext)
		var excl []string
		if plan.ExcludeAssets != "" {
			excl = strings.Split(plan.ExcludeAssets, ",")
		}
		pckInsp, err := InspectPCK(pckPath, keyBytes, excl)
		if err != nil {
			return err
		}

		var gdmaimRep *GDMaimReport
		if plan.GDMaimArchive != "" {
			gdmaimRep, err = VerifyGDMaimExport(plan.ProjectRoot, mapDir, pckInsp, exportLog, plan.Scan, whitelist, plan.GDMaimRenameSymbols, len(plan.GDMaimRenameSymbols) > 0, plan.GDMaimSeed)
			if err != nil {
				return err
			}
		}

		// Optional live probe execution on exported EXE (headless with -- separator & bounded timeout)
		probeResult := map[string]any{"status": "NOT_REQUESTED"}
		if plan.ProbeSpec != nil {
			probeEnv := filteredChildEnv(filepath.Join(plan.WorkDir, "probe-env"), nil)
			probeArgs := append([]string{"--headless", "--quit-after", "180", "--"}, plan.ProbeSpec.Arguments...)
			pCtx, pCancel := context.WithTimeout(context.Background(), 60*time.Second)
			probeCmd := exec.CommandContext(pCtx, exePath, probeArgs...)
			probeCmd.Dir = distDir
			probeCmd.Env = probeEnv
			pOut, pErr := probeCmd.CombinedOutput()
			pCancel()
			pLog := string(pOut)
			pLogPath := filepath.Join(logsDir, "godot-probe.log")
			_ = guard.AtomicWrite(pLogPath, []byte(pLog))
			if pErr != nil || hasFatalGodotError(pLog) {
				return guard.NewCodedError("GODOT_PROBE_FAILED", "Exported Godot binary probe failed; inspect "+pLogPath)
			}
			// Verify ordered required_output lines
			cursor := 0
			for _, req := range plan.ProbeSpec.RequiredOutput {
				idx := strings.Index(pLog[cursor:], req)
				if idx < 0 {
					return guard.NewCodedError("GODOT_PROBE_FAILED", "Required probe output missing or out of order: "+req)
				}
				cursor += idx + len(req)
			}
			probeResult = map[string]any{
				"status":      "PASSED",
				"log_path":    pLogPath,
				"matched_cnt": len(plan.ProbeSpec.RequiredOutput),
			}
		}

		// Build distribution file inventory + Ed25519 signature (pure Go crypto/ed25519)
		distFiles, err := guard.WalkFiles(distDir, nil)
		if err != nil {
			return err
		}
		var fileList []map[string]any
		for _, fp := range distFiles {
			rel, _ := filepath.Rel(distDir, fp)
			st, _ := os.Stat(fp)
			sha, err := guard.FileDigest(fp)
			if err != nil {
				return err
			}
			fileList = append(fileList, map[string]any{
				"path":   filepath.ToSlash(rel),
				"bytes":  st.Size(),
				"sha256": sha,
			})
		}
		sort.Slice(fileList, func(i, j int) bool { return fileList[i]["path"].(string) < fileList[j]["path"].(string) })

		manifestObj := map[string]any{
			"schema":          2,
			"algorithm":       "SHA256",
			"tool_version":    guard.Version,
			"project_id":      plan.ProjectID,
			"build_id":        plan.BuildID,
			"plan_sha256":     planSha,
			"engine":          plan.Engine,
			"encrypted":       plan.Encrypted,
			"obfuscated":      gdmaimRep != nil,
			"created_utc":     guard.UTCNow(),
			"files":           fileList,
			"pck_entry_count": pckInsp.EntryCount,
			"signer": map[string]any{
				"key_id":  "godot-release",
				"version": plan.SigningKeyVersion,
				"purpose": "sign",
			},
		}
		manifestBytes, err := guard.CanonicalJSON(manifestObj)
		if err != nil {
			return err
		}
		domain := append([]byte("GRGRelease-v1\x00"), manifestBytes...)
		sig := ed25519.Sign(signPriv, domain)
		if err := VerifyEd25519Release(manifestBytes, sig, signPub); err != nil {
			return err
		}

		manPath := filepath.Join(plan.WorkDir, "release-manifest.json")
		sigPath := filepath.Join(plan.WorkDir, "release.ed25519")
		pubPath := filepath.Join(plan.WorkDir, "release-public.json")
		// Write exact signed canonical bytes so sha256(release-manifest.json) == manifest_sha256
		if err := guard.AtomicWrite(manPath, manifestBytes); err != nil {
			return err
		}
		if err := guard.AtomicWrite(sigPath, sig); err != nil {
			return err
		}
		if err := guard.WriteJSON(pubPath, map[string]any{
			"algorithm":       "Ed25519",
			"domain":          "GRGRelease-v1",
			"key_id":          "godot-release",
			"signer_version":  plan.SigningKeyVersion,
			"public_key_hex":  hex.EncodeToString(signPub),
			"manifest_sha256": guard.DigestBytes(manifestBytes),
			"plan_sha256":     planSha,
			"build_id":        plan.BuildID,
		}); err != nil {
			return err
		}

		result = map[string]any{
			"status":              "COMPLETE",
			"project_id":          plan.ProjectID,
			"build_id":            plan.BuildID,
			"engine":              plan.Engine,
			"plan_sha256":         planSha,
			"signing_key_version": plan.SigningKeyVersion,
			"public_key_hex":      hex.EncodeToString(signPub),
			"copied_sources":      copiedCount,
			"dist_dir":            distDir,
			"exe_path":            exePath,
			"pck_path":            pckPath,
			"pck_inspection":      pckInsp,
			"probe":               probeResult,
			"manifest_path":       manPath,
			"manifest_sha256":     guard.DigestBytes(manifestBytes),
			"signature_path":      sigPath,
			"public_key_path":     pubPath,
			"export_log":          exportLogPath,
		}
		if gdmaimRep != nil {
			result["gdmaim"] = gdmaimRep
		}
		return nil
	})
	return result, err
}

// VerifyReleaseOptions configures offline cryptographic verification of a signed Godot release.
type VerifyReleaseOptions struct {
	DistDir                string
	ManifestPath           string
	SignaturePath          string
	TrustedPublicKeyPath   string
	ExpectedManifestSHA256 string
	ExpectedBuildID        string
}

// verifyManifestBinding checks metadata covered by an already-verified Ed25519 signature.
func verifyManifestBinding(man map[string]any, trustedSignerVer int64, trustedBuildID, trustedManSha, trustedPlanSha, expectedBuildID string) (string, string, error) {
	schema, ok := guard.JSONInt64(man["schema"])
	if !ok || schema != 2 || man["algorithm"] != "SHA256" {
		return "", "", guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Unsupported release manifest schema or algorithm.")
	}
	binding := man
	_, hasSigner := man["signer"]
	_, hasPlan := man["plan_sha256"]
	if !hasSigner && !hasPlan {
		// The original M3 manifest signed the same schema and domain, with the
		// release binding in protection. Require the original per-release pins.
		legacy, ok := man["protection"].(map[string]any)
		if !ok || legacy["engine"] != "godot" || legacy["adapter_version"] != "0.3.0-m3" {
			return "", "", guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Release manifest missing signer metadata.")
		}
		if trustedBuildID == "" || !reHex64.MatchString(trustedManSha) || !reHex64.MatchString(trustedPlanSha) {
			return "", "", guard.NewCodedError("TRUSTED_KEY_INVALID", "Original M3 manifests require a trusted public key file with the original build_id, manifest_sha256, and plan_sha256.")
		}
		legacySigner, ok := legacy["signer"].(map[string]any)
		if !ok || legacySigner["purpose"] != "sign" {
			return "", "", guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Original M3 manifest lacks its signed release-purpose metadata.")
		}
		binding = legacy
	}
	signer, ok := binding["signer"].(map[string]any)
	if !ok {
		return "", "", guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Release manifest missing signer metadata.")
	}
	signerVer, ok := guard.JSONInt64(signer["version"])
	if signer["key_id"] != "godot-release" || !ok || signerVer != trustedSignerVer {
		return "", "", guard.NewCodedError("SIGNER_VERSION_MISMATCH", "Manifest signer key_id or version does not match trusted public key.")
	}

	buildID, _ := man["build_id"].(string)
	if expectedBuildID != "" && buildID != expectedBuildID {
		return "", "", guard.NewCodedError("RELEASE_BUILD_ID_MISMATCH", "Manifest build_id does not match --build-id.")
	}
	if trustedBuildID != "" && buildID != trustedBuildID {
		return "", "", guard.NewCodedError("RELEASE_BUILD_ID_MISMATCH", "Manifest build_id does not match trusted-public.json build_id.")
	}
	planSha, _ := binding["plan_sha256"].(string)
	if trustedPlanSha != "" && !strings.EqualFold(planSha, trustedPlanSha) {
		return "", "", guard.NewCodedError("RELEASE_PLAN_MISMATCH", "Manifest plan_sha256 does not match trusted-public.json plan_sha256.")
	}
	return buildID, planSha, nil
}

// VerifyRelease verifies a signed Godot distribution against an independently stored
// trusted-public.json file outside the package and the signature directories.
func VerifyRelease(opts VerifyReleaseOptions) (map[string]any, error) {
	distDir, err := guard.SafePath(opts.DistDir)
	if err != nil {
		return nil, err
	}
	manPath, err := guard.SafePath(opts.ManifestPath)
	if err != nil {
		return nil, err
	}
	sigPath, err := guard.SafePath(opts.SignaturePath)
	if err != nil {
		return nil, err
	}
	pubPath, err := guard.SafePath(opts.TrustedPublicKeyPath)
	if err != nil {
		return nil, err
	}

	// Enforce external trust boundary: trusted public key must NEVER live inside distDir
	// or in the same directory as the untrusted manifest/signature (prevents attacker key swap).
	if guard.IsRelativeTo(pubPath, distDir) {
		return nil, guard.NewCodedError("UNTRUSTED_KEY_LOCATION", "Trusted public key must be stored outside the distribution directory.")
	}
	sameDir := func(a, b string) bool {
		return strings.EqualFold(filepath.Clean(filepath.Dir(a)), filepath.Clean(filepath.Dir(b)))
	}
	if sameDir(pubPath, manPath) || sameDir(pubPath, sigPath) {
		return nil, guard.NewCodedError("UNTRUSTED_KEY_LOCATION", "Trusted public key must not be loaded from alongside the release manifest or signature.")
	}
	if fi, err := os.Stat(distDir); err != nil || !fi.IsDir() {
		return nil, guard.NewCodedError("RELEASE_DIR_MISSING", "Distribution directory is missing.")
	}

	// 1) Parse external trusted-public.json
	pubRaw, err := os.ReadFile(pubPath)
	if err != nil {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Unable to read external trusted public key file.")
	}
	var pubDoc map[string]any
	pDec := json.NewDecoder(bytes.NewReader(pubRaw))
	pDec.UseNumber()
	if err := pDec.Decode(&pubDoc); err != nil {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Invalid JSON in external trusted public key file.")
	}
	pubHex, _ := pubDoc["public_key_hex"].(string)
	if !reHex64.MatchString(pubHex) {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Trusted public key file requires a 64-hex public_key_hex.")
	}
	pubBytes, err := hex.DecodeString(pubHex)
	if err != nil || len(pubBytes) != ed25519.PublicKeySize {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Invalid Ed25519 public key bytes.")
	}
	nonZeroPub := false
	for _, b := range pubBytes {
		if b != 0 {
			nonZeroPub = true
			break
		}
	}
	if !nonZeroPub {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Refusing all-zero Ed25519 public key.")
	}
	trustedSignerVer, okVer := guard.JSONInt64(pubDoc["signer_version"])
	if !okVer || trustedSignerVer < 1 || trustedSignerVer > 2147483647 {
		return nil, guard.NewCodedError("TRUSTED_KEY_INVALID", "Trusted public key file requires a positive integer signer_version.")
	}
	trustedBuildID, _ := pubDoc["build_id"].(string)
	trustedManSha, _ := pubDoc["manifest_sha256"].(string)
	trustedPlanSha, _ := pubDoc["plan_sha256"].(string)

	// 2) Read manifest & signature (bounded <= 64 MiB)
	manInfo, err := os.Stat(manPath)
	if err != nil || manInfo.IsDir() || manInfo.Size() == 0 || manInfo.Size() > 64*1024*1024 {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Release manifest is missing, empty, or exceeds 64 MiB.")
	}
	manRaw, err := os.ReadFile(manPath)
	if err != nil {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Unable to read release manifest.")
	}
	actualManSha := guard.DigestBytes(manRaw)
	if opts.ExpectedManifestSHA256 != "" {
		if !reHex64.MatchString(opts.ExpectedManifestSHA256) || !strings.EqualFold(actualManSha, opts.ExpectedManifestSHA256) {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_PIN_MISMATCH", "Release manifest SHA-256 does not match --expected-manifest-sha256.")
		}
	}
	if trustedManSha != "" && !strings.EqualFold(actualManSha, trustedManSha) {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_PIN_MISMATCH", "Release manifest SHA-256 does not match trusted-public.json manifest_sha256.")
	}

	sigRaw, err := os.ReadFile(sigPath)
	if err != nil || len(sigRaw) != ed25519.SignatureSize {
		return nil, guard.NewCodedError("RELEASE_SIGNATURE_INVALID", "Release signature file is missing or not 64 bytes.")
	}
	if err := VerifyEd25519Release(manRaw, sigRaw, pubBytes); err != nil {
		return nil, err
	}

	// 3) Parse verified manifest and check schema, signer version, build_id, plan_sha256
	var man map[string]any
	mDec := json.NewDecoder(bytes.NewReader(manRaw))
	mDec.UseNumber()
	if err := mDec.Decode(&man); err != nil {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Invalid release manifest JSON.")
	}
	manBuildID, _, err := verifyManifestBinding(man, trustedSignerVer, trustedBuildID, trustedManSha, trustedPlanSha, opts.ExpectedBuildID)
	if err != nil {
		return nil, err
	}

	// 4) Compare distribution directory file-by-file (exact inventory, size, SHA-256)
	rawFiles, okFiles := man["files"].([]any)
	if !okFiles || len(rawFiles) == 0 {
		return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Release manifest contains no files.")
	}
	type expEntry struct {
		path  string
		bytes int64
		sha   string
	}
	expected := map[string]expEntry{}
	expectedPaths := map[string]bool{}
	for _, rf := range rawFiles {
		fm, ok := rf.(map[string]any)
		if !ok {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Malformed file entry in manifest.")
		}
		p, okP := fm["path"].(string)
		sz, okSz := guard.JSONInt64(fm["bytes"])
		sha, okSha := fm["sha256"].(string)
		if !okP || !okSz || sz < 0 || !okSha || !reHex64.MatchString(sha) {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Invalid file entry in manifest.")
		}
		if err := guard.ValidateRelativePOSIX(p); err != nil {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Unsafe file path in manifest: "+p)
		}
		if _, dup := expected[p]; dup {
			return nil, guard.NewCodedError("RELEASE_MANIFEST_INVALID", "Duplicate file entry in manifest: "+p)
		}
		expected[p] = expEntry{path: p, bytes: sz, sha: strings.ToLower(sha)}
		expectedPaths[p] = true
	}

	if err := checkExactDistInventory(distDir, expectedPaths); err != nil {
		return nil, err
	}
	actualPaths, err := guard.WalkFiles(distDir, nil)
	if err != nil {
		return nil, err
	}
	actualSet := map[string]string{}
	for _, fp := range actualPaths {
		rel, _ := filepath.Rel(distDir, fp)
		posix := filepath.ToSlash(rel)
		if _, ok := expected[posix]; !ok {
			return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Unexpected extra file in distribution directory: "+posix)
		}
		if _, dup := actualSet[posix]; dup {
			return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Duplicate file in distribution directory: "+posix)
		}
		actualSet[posix] = fp
	}
	for p, exp := range expected {
		fp, ok := actualSet[p]
		if !ok {
			return nil, guard.NewCodedError("RELEASE_FILE_MISSING", "Missing file from distribution directory: "+exp.path)
		}
		st, err := os.Stat(fp)
		if err != nil || st.Size() != exp.bytes {
			return nil, guard.NewCodedError("RELEASE_FILE_CHANGED", "File size mismatch: "+exp.path)
		}
		gotSha, err := guard.FileDigest(fp)
		if err != nil || !strings.EqualFold(gotSha, exp.sha) {
			return nil, guard.NewCodedError("RELEASE_FILE_CHANGED", "File SHA-256 mismatch: "+exp.path)
		}
	}

	return map[string]any{
		"status":          "VERIFIED",
		"build_id":        manBuildID,
		"signer_version":  trustedSignerVer,
		"public_key_hex":  strings.ToLower(pubHex),
		"manifest_sha256": actualManSha,
		"file_count":      len(expected),
		"dist_dir":        distDir,
	}, nil
}
