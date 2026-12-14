// Package cocos implements zero-dependency read-only project detection,
// source/profile security scanning, and packaged build auditing for
// Cocos Creator 3.x / 4.x projects.
package cocos

import (
	"encoding/json"
	"fmt"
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
		".git": true, guard.StateDir: true, "node_modules": true, "temp": true,
		"library": true, "local": true, "build": true, "dist": true, ".creator": true,
	}
	scriptExts = map[string]bool{
		".ts": true, ".js": true, ".mjs": true, ".cjs": true,
	}
	rawAssetExts = map[string]bool{
		".png": true, ".jpg": true, ".jpeg": true, ".webp": true, ".tga": true,
		".mp3": true, ".ogg": true, ".wav": true, ".glb": true, ".gltf": true, ".fbx": true,
	}
	reCCEnvImport = regexp.MustCompile(`from\s+['"]cc/env['"]|require\s*\(\s*['"]cc/env['"]\s*\)`)
	reDebugConst  = regexp.MustCompile(`\b(?:DEBUG|DEV|PREVIEW|EDITOR)\b`)
	reLegacyCC    = regexp.MustCompile(`\bcc\.(?:loader|director|find|sys|game|Component)\b`)
	reCheatHook   = regexp.MustCompile(`(?i)\b(?:debugMenu|devMenu|cheatConsole|godMode|skipLevel|enableCheats|__debug)\b`)
	reSecretLit   = regexp.MustCompile(`(?i)\b(?:api[_-]?key|client[_-]?secret|password|access[_-]?token|private[_-]?key|xxtea[_-]?key)\b["']?\s*[:=]\s*["'][^"'\r\n]{8,}["']`)
	rePrivKeyPEM  = regexp.MustCompile(`-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----`)
	reHTTPURL     = regexp.MustCompile(`(?i)http://[a-z0-9.-]+(?::\d+)?/[^\s"'<>]+`)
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
	Root           string   `json:"project_root"`
	CreatorVersion string   `json:"creator_version"`
	VersionLine    string   `json:"version_line"`
	VersionSource  string   `json:"version_source"`
	PackageName    string   `json:"package_name,omitempty"`
	ProfilesFound  []string `json:"profiles_found"`
}

// DetectProject verifies a Cocos Creator project root and resolves Creator version
// strictly from Creator metadata (never confusing package.json's own "version" field).
func DetectProject(raw string) (*ProjectInfo, error) {
	root, err := guard.SafePath(raw)
	if err != nil {
		return nil, err
	}
	fi, err := os.Stat(root)
	if err != nil || !fi.IsDir() {
		return nil, guard.NewError("Select an existing Cocos Creator project root directory.")
	}
	assetsDir := filepath.Join(root, "assets")
	afi, aErr := os.Stat(assetsDir)
	if aErr != nil || !afi.IsDir() {
		return nil, guard.NewError("Missing Cocos Creator assets/ directory.")
	}

	info := &ProjectInfo{
		Root:           root,
		CreatorVersion: "unknown",
		VersionLine:    "unknown",
		VersionSource:  "not_found",
		ProfilesFound:  []string{},
	}

	hasCreatorSignal := false

	// 1. package.json: check creator.version (NOT top-level package version)
	pkgPath := filepath.Join(root, "package.json")
	if b, err := os.ReadFile(pkgPath); err == nil {
		text, _ := guard.DecodeConfig(b)
		var pkg map[string]any
		if json.Unmarshal([]byte(text), &pkg) == nil {
			if name, ok := pkg["name"].(string); ok {
				info.PackageName = name
			}
			if creator, ok := pkg["creator"].(map[string]any); ok {
				hasCreatorSignal = true
				if v, ok := creator["version"].(string); ok && strings.TrimSpace(v) != "" {
					info.CreatorVersion = strings.TrimSpace(v)
					info.VersionSource = "package.json#creator.version"
				}
			}
		}
	}

	// 2. settings/v2/packages/project.json or project.json (Creator 2.x/3.x/4.x signals)
	for _, rel := range []string{
		filepath.Join("settings", "v2", "packages", "project.json"),
		filepath.Join("settings", "v2", "packages", "builder.json"),
		"project.json",
	} {
		p := filepath.Join(root, rel)
		b, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		text, _ := guard.DecodeConfig(b)
		var doc map[string]any
		if json.Unmarshal([]byte(text), &doc) != nil {
			continue
		}
		if rel == "project.json" {
			if _, ok := doc["engine"]; ok {
				hasCreatorSignal = true
				if info.CreatorVersion == "unknown" {
					if v, ok := doc["version"].(string); ok && strings.TrimSpace(v) != "" {
						info.CreatorVersion = strings.TrimSpace(v)
						info.VersionSource = "project.json#version"
					}
				}
			}
		} else {
			hasCreatorSignal = true
			if info.CreatorVersion == "unknown" {
				if v, ok := doc["__version__"].(string); ok && strings.TrimSpace(v) != "" {
					info.CreatorVersion = strings.TrimSpace(v)
					info.VersionSource = filepath.ToSlash(rel) + "#__version__"
				}
			}
		}
	}

	// 3. Collect profiles/v2/packages/*.json if present
	profDir := filepath.Join(root, "profiles", "v2", "packages")
	if entries, err := os.ReadDir(profDir); err == nil {
		hasCreatorSignal = true
		for _, e := range entries {
			if !e.IsDir() && strings.EqualFold(filepath.Ext(e.Name()), ".json") {
				info.ProfilesFound = append(info.ProfilesFound, filepath.ToSlash(filepath.Join("profiles/v2/packages", e.Name())))
			}
		}
		sort.Strings(info.ProfilesFound)
	}

	if !hasCreatorSignal {
		return nil, guard.NewError("Not a recognized Cocos Creator project (missing creator metadata in package.json, settings/v2, profiles/v2, or project.json).")
	}

	switch {
	case strings.HasPrefix(info.CreatorVersion, "4."):
		info.VersionLine = "4.x"
	case strings.HasPrefix(info.CreatorVersion, "3."):
		info.VersionLine = "3.x"
	case strings.HasPrefix(info.CreatorVersion, "2."):
		info.VersionLine = "2.x-legacy"
	default:
		info.VersionLine = "unknown"
	}

	return info, nil
}

// Scan performs read-only Cocos Creator project analysis and optional packaged build audit
// under the default one-click automatic deployment profile detection (auto).
func Scan(rawProject, rawBuild string) (map[string]any, error) {
	return ScanWithProfile(rawProject, rawBuild, guard.ProfileAuto)
}

// ScanWithProfile performs read-only Cocos Creator project analysis and optional packaged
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
	assetsRoot := filepath.Join(info.Root, "assets")
	detectRoots := []string{assetsRoot, filepath.Join(info.Root, "package.json")}
	profRes, err := guard.ResolveEffectiveProfile(normProfile, info.Root, detectRoots, rawBuild, skipDirs)
	if err != nil {
		return nil, err
	}
	profile = profRes.Active

	findings := []Finding{}
	scripts := []string{}
	ccEnvFiles := 0
	hotUpdateManifests := []string{}
	secretHits := 0

	if info.VersionLine == "2.x-legacy" {
		findings = append(findings, Finding{
			ID:       "COCOS_LEGACY_2X",
			Status:   "REVIEW",
			Category: "version",
			Detail:   "Detected Cocos Creator 2.x metadata; verify 2.x-specific build menus and APIs instead of applying 3.8/4.0 rules.",
		})
	} else if info.VersionLine == "unknown" {
		findings = append(findings, Finding{
			ID:       "COCOS_VERSION_UNKNOWN",
			Status:   "REVIEW",
			Category: "version",
			Detail:   "Creator version could not be determined from package.json#creator.version or settings/v2; do not rely on package.json's own app version.",
		})
	}

	// Scan project source scripts and hot-update manifests under assets/
	if walkErr := filepath.WalkDir(assetsRoot, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		rel, _ := filepath.Rel(info.Root, path)
		relSlash := filepath.ToSlash(rel)
		if path != assetsRoot && (d.Type()&os.ModeSymlink != 0 || guard.IsLinked(path)) {
			return guard.NewError("Refusing symlink or junction inside Cocos Creator project: " + relSlash)
		}
		if d.IsDir() {
			if skipDirs[d.Name()] {
				return filepath.SkipDir
			}
			return nil
		}
		lowerName := strings.ToLower(d.Name())

		if lowerName == "project.manifest" || lowerName == "version.manifest" {
			hotUpdateManifests = append(hotUpdateManifests, relSlash)
			if b, err := os.ReadFile(path); err == nil {
				text, _ := guard.DecodeConfig(b)
				if reHTTPURL.MatchString(text) {
					findings = append(findings, Finding{
						ID:       "COCOS_HOTUPDATE_INSECURE_HTTP",
						Status:   "FAIL",
						File:     relSlash,
						Category: "hot_update",
						Detail:   "Hot-update manifest references plaintext http:// URL; use HTTPS and verifiable signature/integrity checks.",
					})
				} else {
					findings = append(findings, Finding{
						ID:       "COCOS_HOTUPDATE_MANIFEST",
						Status:   "REVIEW",
						File:     relSlash,
						Category: "hot_update",
						Detail:   "Hot-update manifest found; verify HTTPS origin, rollback policy, and out-of-band signature (co-hosted MD5 alone is not proof of origin).",
					})
				}
			}
			return nil
		}

		ext := strings.ToLower(filepath.Ext(d.Name()))
		if !scriptExts[ext] {
			return nil
		}
		scripts = append(scripts, relSlash)
		fi, err := d.Info()
		if err != nil || fi.Size() > 2*1024*1024 {
			return nil
		}
		b, err := os.ReadFile(path)
		if err != nil {
			return nil
		}
		text, _ := guard.DecodeConfig(b)
		if reCCEnvImport.MatchString(text) {
			ccEnvFiles++
		}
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
					Detail:   "Private-key PEM header found in client script; keep keys out of client repo and builds.",
				})
			} else if reSecretLit.MatchString(line) {
				secretHits++
				detail := "Potential literal secret or encryption key in client script (value redacted); keep private keys outside the game repository and release build."
				if profile == guard.ProfileOnline {
					detail = "Potential literal secret or encryption key in client script (value redacted); move server credentials off the client to your backend or private store."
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
				detail := fmt.Sprintf("High-entropy string literal candidate (length=%d, entropy=%.2f bits/char, value redacted); verify whether this is a secret or key and keep sensitive keys out of the packaged build.", litLen, ent)
				if profile == guard.ProfileOnline {
					detail = fmt.Sprintf("High-entropy string literal candidate (length=%d, entropy=%.2f bits/char, value redacted); verify whether this is a secret or token and move server secrets off the client.", litLen, ent)
				}
				findings = append(findings, Finding{
					ID:       "HIGH_ENTROPY_LITERAL",
					Status:   "REVIEW",
					File:     relSlash,
					Line:     ln,
					Category: "secret",
					Detail:   detail,
				})
			}
			if reCheatHook.MatchString(line) {
				detail := "Potential debug/cheat entry point found; verify compile-time DEBUG/DEV stripping."
				if !reDebugConst.MatchString(text) {
					detail = "Potential debug/cheat entry point without cc/env DEBUG/DEV guard in file; hiding UI alone does not strip callable code."
				}
				findings = append(findings, Finding{
					ID:       "COCOS_DEBUG_ENTRY",
					Status:   "REVIEW",
					File:     relSlash,
					Line:     ln,
					Category: "debug",
					Detail:   detail,
				})
			}
			if (info.VersionLine == "4.x" || info.VersionLine == "3.x") && reLegacyCC.MatchString(line) {
				findings = append(findings, Finding{
					ID:       "COCOS_LEGACY_CC_GLOBAL",
					Status:   "REVIEW",
					File:     relSlash,
					Line:     ln,
					Category: "compatibility",
					Detail:   "Legacy global cc.* access detected on Creator 3.x/4.x; verify current module imports.",
				})
			}
		}
		return nil
	}); walkErr != nil {
		return nil, walkErr
	}
	sort.Strings(scripts)
	sort.Strings(hotUpdateManifests)

	// Inspect profiles/v2/packages/*.json for Encrypt JS config (NEVER log key value)
	profileSummary := inspectProfiles(info.Root, info.ProfilesFound, &findings)

	// Optional packaged build audit
	var buildAudit map[string]any
	if strings.TrimSpace(rawBuild) != "" {
		ba, err := inspectBuild(info.Root, rawBuild, profile, &findings)
		if err != nil {
			return nil, err
		}
		buildAudit = ba
	}

	// Profile-specific checks (offline leftover dev endpoints vs online TLS/cleartext/boundary)
	profFindings, err := guard.ScanProfileFindings(profile, info.Root, []string{assetsRoot}, rawBuild, skipDirs)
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

	reconScripts := len(scripts)
	reconMetaDetail := "project_scripts_only"
	reconSymMaps := 0
	reconHygiene := 0
	reconContainer := "no_build_supplied"
	if buildAudit != nil {
		if n, ok := buildAudit["js_count"].(int); ok {
			reconScripts = n
		}
		if n, ok := buildAudit["symbol_and_sourcemap_count"].(int); ok {
			reconSymMaps = n
		} else {
			if n, ok := buildAudit["source_map_count"].(int); ok {
				reconSymMaps += n
			}
			if n, ok := buildAudit["inline_source_map_count"].(int); ok {
				reconSymMaps += n
			}
			if n, ok := buildAudit["debug_symbol_count"].(int); ok {
				reconSymMaps += n
			}
			if n, ok := buildAudit["script_backup_count"].(int); ok {
				reconSymMaps += n
			}
		}
		if n, ok := buildAudit["hygiene_leak_count"].(int); ok {
			reconHygiene = n
		}
		pk, _ := buildAudit["platform_kind"].(string)
		jscN, _ := buildAudit["jsc_count"].(int)
		switch {
		case pk == "native" && jscN > 0:
			reconMetaDetail = "native_jsc_and_js"
			reconContainer = "native_jsc_present_unverified"
		case pk == "native":
			reconMetaDetail = "native_plaintext_js"
			reconContainer = "native_plaintext_js"
		case pk == "web":
			reconMetaDetail = "web_js_bundle"
			reconContainer = "web_plaintext_js"
		default:
			reconMetaDetail = "build_layout_unknown"
			reconContainer = "unknown"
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
		"engine":               "cocos-creator",
		"creator_version":      info.CreatorVersion,
		"version_line":         info.VersionLine,
		"version_source":       info.VersionSource,
		"project_root":         info.Root,
		"script_count":         len(scripts),
		"scripts":              scripts,
		"cc_env_guarded_files": ccEnvFiles,
		"hot_update_manifests": hotUpdateManifests,
		"profiles":             profileSummary,
		"finding_count":        len(findings),
		"findings":             findings,
		"recon_exposure": guard.NewReconExposure(
			reconScripts, false, reconMetaDetail, reconSymMaps, reconHygiene, secretHits, reconContainer,
			"Read-only static Cocos exposure summary; .jsc presence does not prove key secrecy, and Web targets remain inspectable in browser.",
		),
		"notes": []string{
			"TypeScript-to-JS transpilation, minification, and MD5 filenames are not encryption.",
			"Native Encrypt JS (.jsc) does not apply to Web targets and does not automatically encrypt textures, audio, or models.",
			"Read-only static audit only; real target-platform build and runtime verification remain required.",
		},
	}
	if buildAudit != nil {
		out["build_audit"] = buildAudit
	}
	return out, nil
}

func inspectProfiles(root string, profiles []string, findings *[]Finding) []map[string]any {
	res := []map[string]any{}
	for _, rel := range profiles {
		p := filepath.Join(root, filepath.FromSlash(rel))
		b, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		text, _ := guard.DecodeConfig(b)
		var doc map[string]any
		if json.Unmarshal([]byte(text), &doc) != nil {
			continue
		}
		lower := strings.ToLower(text)
		hasEncryptFlag := strings.Contains(lower, "\"encryptjs\"")
		encryptEnabled := strings.Contains(lower, "\"encryptjs\":true") || strings.Contains(lower, "\"encryptjs\": true")
		hasXXTeaKey := strings.Contains(lower, "\"xxteakey\"")
		hasNonEmptyKey := false
		if hasXXTeaKey {
			if m := regexp.MustCompile(`(?i)"xxteaKey"\s*:\s*"([^"]+)"`).FindStringSubmatch(text); len(m) == 2 && strings.TrimSpace(m[1]) != "" {
				hasNonEmptyKey = true
			}
		}
		isWebProfile := strings.Contains(strings.ToLower(rel), "web-") || strings.Contains(strings.ToLower(rel), "web_")
		entry := map[string]any{
			"file":            rel,
			"has_encrypt_js":  hasEncryptFlag,
			"encrypt_js":      encryptEnabled,
			"xxtea_key_set":   hasNonEmptyKey,
			"is_web_profile":  isWebProfile,
		}
		res = append(res, entry)

		if encryptEnabled && !hasNonEmptyKey {
			*findings = append(*findings, Finding{
				ID:       "COCOS_ENCRYPT_JS_EMPTY_KEY",
				Status:   "REVIEW",
				File:     rel,
				Category: "native_encrypt_js",
				Detail:   "encryptJs is enabled in profile without a configured xxteaKey in this file; confirm approved key supply in your build pipeline.",
			})
		}
		if hasNonEmptyKey {
			*findings = append(*findings, Finding{
				ID:       "COCOS_XXTEA_KEY_IN_PROFILE",
				Status:   "REVIEW",
				File:     rel,
				Category: "secret",
				Detail:   "Non-empty xxteaKey detected in profile JSON (value redacted); confirm this profile is excluded from public source repositories.",
			})
		}
	}
	return res
}

// validateCocosBuildPath allows read-only cocos scan when buildRoot is strictly
// disjoint from projectRoot, OR equals <projectRoot>/build or any subdirectory
// strictly under <projectRoot>/build/ (Cocos Creator's official default output).
// It rejects build == project, project inside build, build inside assets/settings/profiles,
// and symlinks/junctions (already checked by guard.SafePath).
func validateCocosBuildPath(projectRoot, buildRoot string) error {
	if !guard.IsRelativeTo(projectRoot, buildRoot) && !guard.IsRelativeTo(buildRoot, projectRoot) {
		return nil
	}
	if guard.IsRelativeTo(projectRoot, buildRoot) {
		return guard.NewError("Build directory must not be the Cocos Creator source project root or its parent.")
	}
	defaultBuildDir := filepath.Join(projectRoot, "build")
	if guard.IsRelativeTo(buildRoot, defaultBuildDir) {
		return nil
	}
	return guard.NewError("Build directory inside a Cocos Creator project must be under <project>/build/; otherwise use a separate directory outside the project root.")
}

func inspectBuild(projectRoot, rawBuild string, profile guard.DeploymentProfile, findings *[]Finding) (map[string]any, error) {
	buildRoot, err := guard.SafePath(rawBuild)
	if err != nil {
		return nil, err
	}
	fi, err := os.Stat(buildRoot)
	if err != nil || !fi.IsDir() {
		return nil, guard.NewError("Select an existing Cocos Creator packaged build directory.")
	}
	if err := validateCocosBuildPath(projectRoot, buildRoot); err != nil {
		return nil, err
	}

	jscFiles := []string{}
	jsFiles := []string{}
	sourceMaps := []string{}
	inlineSourceMaps := []string{}
	debugSymbols := []string{}
	hygieneLeaks := []string{}
	scriptBackupEntries := []string{}
	uniqueRiskFiles := map[string]struct{}{}
	uniqueSymMapFiles := map[string]struct{}{}
	rawAssets := 0
	hasIndexHTML := false
	hasNativeBinary := false
	settingsFiles := []string{}
	peTargets := []guard.PEBinaryTarget{}

	if walkErr := filepath.WalkDir(buildRoot, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		rel, _ := filepath.Rel(buildRoot, path)
		relSlash := filepath.ToSlash(rel)
		if path != buildRoot && (d.Type()&os.ModeSymlink != 0 || guard.IsLinked(path)) {
			return guard.NewError("Refusing symlink or junction inside Cocos Creator build directory: " + relSlash)
		}
		lowerName := strings.ToLower(d.Name())
		parts := strings.Split(strings.ToLower(relSlash), "/")

		for _, part := range parts {
			if part == "script-backup" {
				if !d.IsDir() || lowerName == "script-backup" {
					scriptBackupEntries = append(scriptBackupEntries, relSlash)
				}
				if !d.IsDir() {
					uniqueRiskFiles[relSlash] = struct{}{}
					uniqueSymMapFiles[relSlash] = struct{}{}
				}
				return nil
			}
		}
		if d.IsDir() {
			return nil
		}

		ext := strings.ToLower(filepath.Ext(d.Name()))
		switch {
		case lowerName == "index.html":
			hasIndexHTML = true
		case lowerName == "settings.json":
			settingsFiles = append(settingsFiles, relSlash)
		case ext == ".jsc":
			jscFiles = append(jscFiles, relSlash)
		case ext == ".js" || ext == ".mjs":
			jsFiles = append(jsFiles, relSlash)
		case ext == ".exe" || ext == ".dll" || ext == ".so" || ext == ".dylib" || ext == ".apk" || ext == ".aab" || ext == ".ipa":
			hasNativeBinary = true
		}
		if guard.IsWindowsPEFilename(relSlash) {
			peTargets = append(peTargets, guard.PEBinaryTarget{FullPath: path, RelPath: relSlash})
		}
		artifact, symbol := guard.BuildHygieneKinds(relSlash, path)
		if artifact != "" || symbol != "" {
			uniqueRiskFiles[relSlash] = struct{}{}
		}
		if artifact != "" || symbol == "debug_symbol" {
			hygieneLeaks = append(hygieneLeaks, relSlash)
		}
		if symbol != "" {
			uniqueSymMapFiles[relSlash] = struct{}{}
		}
		switch symbol {
		case "sourcemap":
			sourceMaps = append(sourceMaps, relSlash)
		case "inline_sourcemap":
			inlineSourceMaps = append(inlineSourceMaps, relSlash)
		case "debug_symbol":
			debugSymbols = append(debugSymbols, relSlash)
		}
		if rawAssetExts[ext] {
			rawAssets++
		}
		return nil
	}); walkErr != nil {
		return nil, walkErr
	}

	sort.Strings(jscFiles)
	sort.Strings(jsFiles)
	sort.Strings(sourceMaps)
	sort.Strings(inlineSourceMaps)
	sort.Strings(debugSymbols)
	sort.Strings(hygieneLeaks)
	sort.Strings(scriptBackupEntries)
	sort.Strings(settingsFiles)

	platformKind := "unknown"
	switch {
	case len(jscFiles) > 0 || hasNativeBinary:
		platformKind = "native"
	case hasIndexHTML:
		platformKind = "web"
	}

	if len(scriptBackupEntries) > 0 {
		*findings = append(*findings, Finding{
			ID:       "COCOS_SCRIPT_BACKUP_LEAK",
			Status:   "FAIL",
			File:     scriptBackupEntries[0],
			Category: "build_leak",
			Detail:   fmt.Sprintf("Packaged build contains %d script-backup entry(ies) with unencrypted original scripts; exclude script-backup from distribution without deleting source backups.", len(scriptBackupEntries)),
		})
	}

	if len(sourceMaps) > 0 || len(inlineSourceMaps) > 0 {
		firstMap := ""
		if len(sourceMaps) > 0 {
			firstMap = sourceMaps[0]
		} else {
			firstMap = inlineSourceMaps[0]
		}
		*findings = append(*findings, Finding{
			ID:       "COCOS_SOURCEMAP_LEAK",
			Status:   "FAIL",
			File:     firstMap,
			Category: "build_leak",
			Detail:   fmt.Sprintf("Packaged build contains %d .map file(s) and %d inline data-URI sourceMappingURL file(s); keep source maps private outside release packages.", len(sourceMaps), len(inlineSourceMaps)),
		})
	}

	if len(hygieneLeaks) > 0 {
		*findings = append(*findings, Finding{
			ID:       "RELEASE_HYGIENE_LEAK",
			Status:   "FAIL",
			File:     hygieneLeaks[0],
			Category: "hygiene",
			Detail:   fmt.Sprintf("Packaged build contains %d sensitive dev/debug hygiene artifact(s) (.env/.pdb/.dSYM/.git/private key); exclude from distribution.", len(hygieneLeaks)),
		})
	}

	for _, rel := range settingsFiles {
		p := filepath.Join(buildRoot, filepath.FromSlash(rel))
		if b, err := os.ReadFile(p); err == nil {
			text, _ := guard.DecodeConfig(b)
			var doc map[string]any
			if json.Unmarshal([]byte(text), &doc) == nil {
				if dbg, ok := doc["debug"].(bool); ok && dbg {
					*findings = append(*findings, Finding{
						ID:       "COCOS_SETTINGS_DEBUG_TRUE",
						Status:   "FAIL",
						File:     rel,
						Category: "debug",
						Detail:   "Packaged settings.json has debug=true; rebuild with Release / non-debug option.",
					})
				}
			}
		}
	}

	if platformKind == "native" {
		if len(jscFiles) == 0 && len(jsFiles) > 0 {
			*findings = append(*findings, Finding{
				ID:       "COCOS_NATIVE_NO_JSC",
				Status:   "REVIEW",
				Category: "native_encrypt_js",
				Detail:   fmt.Sprintf("Native build has 0 .jsc files and %d plaintext .js files; confirm whether Native Encrypt JS should be enabled for this target.", len(jsFiles)),
			})
		} else if len(jscFiles) > 0 {
			*findings = append(*findings, Finding{
				ID:       "COCOS_NATIVE_JSC_PRESENT",
				Status:   "REVIEW",
				Category: "native_encrypt_js",
				Detail:   fmt.Sprintf("Detected %d .jsc file(s) and %d .js file(s). Note: .jsc suffix alone does not prove encryption strength, and bootstrap JS files may legitimately remain.", len(jscFiles), len(jsFiles)),
			})
		}
	} else if platformKind == "web" {
		webDetail := "Detected Web build layout (index.html). Do not apply Native Encrypt JS to Web; keep private keys outside the packaged Web build and audit source maps and debug flags."
		if profile == guard.ProfileOnline {
			webDetail = "Detected Web build layout (index.html). Do not apply Native Encrypt JS to Web; keep server credentials off the Web client and audit source maps and debug flags."
		}
		*findings = append(*findings, Finding{
			ID:       "COCOS_WEB_TARGET_BOUNDARY",
			Status:   "REVIEW",
			Category: "web_boundary",
			Detail:   webDetail,
		})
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
		"platform_kind":              platformKind,
		"jsc_count":                  len(jscFiles),
		"js_count":                   len(jsFiles),
		"source_map_count":           len(sourceMaps),
		"inline_source_map_count":    len(inlineSourceMaps),
		"debug_symbol_count":         len(debugSymbols),
		"symbol_and_sourcemap_count": len(uniqueSymMapFiles),
		"hygiene_leak_count":         len(uniqueRiskFiles),
		"script_backup_count":        len(scriptBackupEntries),
		"raw_asset_count":            rawAssets,
		"settings_files":             settingsFiles,
		"script_backup_leaks":        scriptBackupEntries,
		"source_maps":                sourceMaps,
		"inline_source_maps":         inlineSourceMaps,
		"debug_symbols":              debugSymbols,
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
