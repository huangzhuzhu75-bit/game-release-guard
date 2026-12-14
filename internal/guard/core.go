package guard

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"unicode/utf16"

	"github.com/huangzhuzhu75-bit/game-release-guard/adapters"
)

var (
	reUnityVer   = regexp.MustCompile(`m_EditorVersion:\s*(\S+)`)
	reUEVer      = regexp.MustCompile(`^5\.\d+(?:\.\d+)?$`)
	reStandalone = regexp.MustCompile(`(?m)^\s+Standalone:\s*(\d+)\s*$`)
	reBootDebug  = regexp.MustCompile(`(?mi)^\s*(player-connection-debug|wait-for-managed-debugger|profiler-enable|development)\s*=\s*(1|true)\s*$`)
	reNonShip    = regexp.MustCompile(`(?i)-(debug|debuggame|development|test)(?:\.|-)`)

	symbolExts = map[string]bool{".pdb": true, ".mdb": true, ".debug": true, ".sym": true}
	rawExts    = map[string]bool{
		".wav": true, ".ogg": true, ".mp3": true, ".flac": true, ".aiff": true,
		".fbx": true, ".obj": true, ".blend": true, ".gltf": true, ".glb": true,
		".png": true, ".jpg": true, ".jpeg": true, ".tga": true, ".psd": true,
		".exr": true, ".tif": true, ".dds": true,
	}
	sourceExts = map[string]bool{
		".cs": true, ".cpp": true, ".c": true, ".h": true, ".hpp": true, ".py": true, ".lua": true,
	}
	sourceRules = []struct {
		name string
		re   *regexp.Regexp
	}{
		{"debug-menu", regexp.MustCompile(`(?i)\b(debugmenu|devmenu|debugconsole|devconsole)\b`)},
		{"cheat-command", regexp.MustCompile(`(?i)\b(godmode|noclip|enablecheats|skip_level|levelskip|skipLevel)\b`)},
		{"shipping-override", regexp.MustCompile(`\b(ALLOW_CONSOLE_IN_SHIPPING|bUseLoggingInShipping|bUseChecksInShipping)\b`)},
		{"unreal-exec", regexp.MustCompile(`(?i)UFUNCTION\s*\(\s*Exec\b|\bConsoleKeys\s*=`)},
	}
)

// DetectProject identifies a Unity or Unreal project from a root directory or .uproject file.
func DetectProject(raw string) (*Project, error) {
	cand, err := AbsolutePath(raw)
	if err != nil {
		return nil, err
	}
	var chosen string
	root := cand
	if fi, err := os.Stat(cand); err == nil && !fi.IsDir() && strings.EqualFold(filepath.Ext(cand), ".uproject") {
		chosen = cand
		root = filepath.Dir(cand)
	}
	if fi, err := os.Stat(root); err != nil || !fi.IsDir() {
		return nil, NewError("Select an existing project root or .uproject file.")
	}
	unityVer := filepath.Join(root, "ProjectSettings", "ProjectVersion.txt")
	_, uErr := os.Stat(unityVer)
	isUnity := uErr == nil
	var unrealFiles []string
	if chosen != "" {
		unrealFiles = []string{chosen}
	} else {
		if entries, err := os.ReadDir(root); err == nil {
			for _, e := range entries {
				if !e.IsDir() && strings.EqualFold(filepath.Ext(e.Name()), ".uproject") {
					unrealFiles = append(unrealFiles, filepath.Join(root, e.Name()))
				}
			}
			sort.Strings(unrealFiles)
		}
	}
	if isUnity && len(unrealFiles) > 0 {
		return nil, NewError("Both engines found. Select a single engine project root.")
	}
	if isUnity {
		if afi, err := os.Stat(filepath.Join(root, "Assets")); err == nil && afi.IsDir() {
			data, err := os.ReadFile(unityVer)
			if err != nil {
				return nil, err
			}
			text, _ := DecodeConfig(data)
			ver := "unknown"
			if m := reUnityVer.FindStringSubmatch(text); len(m) == 2 {
				ver = m[1]
			}
			return &Project{Root: root, Engine: "unity", Version: ver, Descriptor: unityVer}, nil
		}
	}
	if len(unrealFiles) != 1 {
		return nil, NewError("Expected one Unity project or one .uproject; choose the .uproject explicitly if needed.")
	}
	data, err := os.ReadFile(unrealFiles[0])
	if err != nil {
		return nil, err
	}
	text, _ := DecodeConfig(data)
	var up map[string]any
	if err := json.Unmarshal([]byte(text), &up); err != nil {
		return nil, NewError("Invalid .uproject JSON.")
	}
	ver := "unknown"
	if v, ok := up["EngineAssociation"]; ok && v != nil {
		ver = fmt.Sprint(v)
	}
	return &Project{Root: root, Engine: "unreal", Version: ver, Descriptor: unrealFiles[0]}, nil
}

func RequireSupported(p *Project) error {
	if p.Engine == "unity" && !strings.HasPrefix(p.Version, "6000.") {
		return NewError("This adapter targets Unity 6 (6000.x). Other versions are audit-only.")
	}
	if p.Engine == "unreal" && !reUEVer.MatchString(p.Version) {
		return NewError("This adapter targets UE 5.x. A custom/GUID engine association needs manual version review.")
	}
	return nil
}

// DecodeConfig decodes UTF-8, UTF-8-BOM, or UTF-16LE/BE config files.
func DecodeConfig(data []byte) (string, string) {
	if len(data) >= 2 && data[0] == 0xFF && data[1] == 0xFE {
		return decodeUTF16(data[2:], true), "utf-16le"
	}
	if len(data) >= 2 && data[0] == 0xFE && data[1] == 0xFF {
		return decodeUTF16(data[2:], false), "utf-16be"
	}
	if bytes.HasPrefix(data, []byte{0xEF, 0xBB, 0xBF}) {
		return string(data[3:]), "utf-8-sig"
	}
	return string(data), "utf-8"
}

func EncodeConfig(text, enc string) []byte {
	switch enc {
	case "utf-8-sig":
		return append([]byte{0xEF, 0xBB, 0xBF}, []byte(text)...)
	case "utf-16le":
		u := utf16.Encode([]rune(text))
		out := make([]byte, 2+len(u)*2)
		out[0], out[1] = 0xFF, 0xFE
		for i, c := range u {
			out[2+i*2] = byte(c)
			out[2+i*2+1] = byte(c >> 8)
		}
		return out
	case "utf-16be":
		u := utf16.Encode([]rune(text))
		out := make([]byte, 2+len(u)*2)
		out[0], out[1] = 0xFE, 0xFF
		for i, c := range u {
			out[2+i*2] = byte(c >> 8)
			out[2+i*2+1] = byte(c)
		}
		return out
	default:
		return []byte(text)
	}
}

func decodeUTF16(b []byte, le bool) string {
	n := len(b) / 2
	u := make([]uint16, n)
	for i := 0; i < n; i++ {
		if le {
			u[i] = uint16(b[i*2]) | uint16(b[i*2+1])<<8
		} else {
			u[i] = uint16(b[i*2])<<8 | uint16(b[i*2+1])
		}
	}
	return string(utf16.Decode(u))
}

func INIValues(data []byte, section string) map[string]string {
	text, _ := DecodeConfig(data)
	cur := ""
	target := strings.ToLower(section)
	vals := map[string]string{}
	for _, line := range strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n") {
		s := strings.TrimSpace(line)
		if strings.HasPrefix(s, "[") && strings.HasSuffix(s, "]") {
			cur = strings.ToLower(s[1 : len(s)-1])
		} else if cur == target && strings.Contains(s, "=") && !strings.HasPrefix(s, ";") && !strings.HasPrefix(s, "#") {
			k, v, _ := strings.Cut(s, "=")
			vals[strings.ToLower(strings.TrimSpace(k))] = strings.TrimSpace(v)
		}
	}
	return vals
}

// PatchINI updates or appends keys inside section while preserving comments, order, and line endings.
func PatchINI(data []byte, section string, updates map[string]string) []byte {
	text, enc := DecodeConfig(data)
	nl := "\n"
	if strings.Contains(text, "\r\n") {
		nl = "\r\n"
	}
	rawLines := splitKeepLines(text)
	target := strings.ToLower(section)
	repl := make(map[string][2]string, len(updates))
	order := make([]string, 0, len(updates))
	for k, v := range updates {
		kl := strings.ToLower(k)
		repl[kl] = [2]string{k, v}
		order = append(order, kl)
	}
	sort.Strings(order)

	cur := ""
	foundSec := false
	endSec := len(rawLines)
	seen := map[string]bool{}
	for i, line := range rawLines {
		s := strings.TrimSpace(line)
		if strings.HasPrefix(s, "[") && strings.HasSuffix(s, "]") {
			if cur == target {
				endSec = i
			}
			cur = strings.ToLower(s[1 : len(s)-1])
			if cur == target {
				foundSec = true
				endSec = len(rawLines)
			}
		} else if cur == target && strings.Contains(s, "=") && !strings.HasPrefix(s, ";") && !strings.HasPrefix(s, "#") {
			k, _, _ := strings.Cut(s, "=")
			kl := strings.ToLower(strings.TrimSpace(k))
			if pair, ok := repl[kl]; ok {
				rawLines[i] = pair[0] + "=" + pair[1] + nl
				seen[kl] = true
			}
		}
	}
	var missing []string
	for _, kl := range order {
		if !seen[kl] {
			pair := repl[kl]
			missing = append(missing, pair[0]+"="+pair[1]+nl)
		}
	}
	if !foundSec {
		if len(rawLines) > 0 && !strings.HasSuffix(rawLines[len(rawLines)-1], "\n") && !strings.HasSuffix(rawLines[len(rawLines)-1], "\r") {
			rawLines[len(rawLines)-1] += nl
		}
		rawLines = append(rawLines, nl, "["+section+"]"+nl)
		rawLines = append(rawLines, missing...)
	} else if len(missing) > 0 {
		if endSec > 0 && !strings.HasSuffix(rawLines[endSec-1], "\n") && !strings.HasSuffix(rawLines[endSec-1], "\r") {
			rawLines[endSec-1] += nl
		}
		out := make([]string, 0, len(rawLines)+len(missing))
		out = append(out, rawLines[:endSec]...)
		out = append(out, missing...)
		out = append(out, rawLines[endSec:]...)
		rawLines = out
	}
	return EncodeConfig(strings.Join(rawLines, ""), enc)
}

func splitKeepLines(s string) []string {
	if s == "" {
		return nil
	}
	var out []string
	start := 0
	for i := 0; i < len(s); i++ {
		if s[i] == '\n' {
			out = append(out, s[start:i+1])
			start = i + 1
		}
	}
	if start < len(s) {
		out = append(out, s[start:])
	}
	return out
}

func ReadOptional(root, rel string) ([]byte, error) {
	p, err := LocalPath(root, rel)
	if err != nil {
		return nil, err
	}
	b, err := os.ReadFile(p)
	if os.IsNotExist(err) {
		return nil, nil
	}
	return b, err
}

func ValidCryptoKey(data []byte) bool {
	v := strings.Trim(INIValues(data, CryptoSec)["encryptionkey"], `"`)
	if v == "" {
		return false
	}
	raw, err := base64.StdEncoding.DecodeString(v)
	if err != nil || len(raw) != 32 {
		return false
	}
	for _, b := range raw {
		if b != 0 {
			return true
		}
	}
	return false
}

func IsPrivateSymbol(relPOSIX string) bool {
	ext := strings.ToLower(filepath.Ext(relPOSIX))
	if symbolExts[ext] {
		return true
	}
	for _, part := range strings.Split(relPOSIX, "/") {
		l := strings.ToLower(part)
		if strings.HasSuffix(l, ".dsym") ||
			strings.Contains(l, "_backupthisfolder_butdontshipitwithyourgame") ||
			strings.Contains(l, "_burstdebuginformation_donotship") {
			return true
		}
	}
	return false
}

// Plan previews exact file changes for Unity 6 or UE 5.x without writing anything.
func Plan(p *Project, encryptIndex bool) ([]Change, error) {
	if err := RequireSupported(p); err != nil {
		return nil, err
	}
	originals := map[string][]byte{}
	exists := map[string]bool{}
	loadOrig := func(rel string) ([]byte, error) {
		if _, ok := exists[rel]; !ok {
			lp, err := LocalPath(p.Root, rel)
			if err != nil {
				return nil, err
			}
			b, err := os.ReadFile(lp)
			if os.IsNotExist(err) {
				exists[rel] = false
				originals[rel] = nil
			} else if err != nil {
				return nil, err
			} else {
				exists[rel] = true
				originals[rel] = b
			}
		}
		return originals[rel], nil
	}

	var staged []Change
	igRaw, err := loadOrig(".gitignore")
	if err != nil {
		return nil, err
	}
	igText, igEnc := DecodeConfig(igRaw)
	hasState := false
	for _, line := range strings.Split(strings.ReplaceAll(igText, "\r\n", "\n"), "\n") {
		if line == "/"+StateDir+"/" || line == StateDir+"/" {
			hasState = true
			break
		}
	}
	if !hasState {
		nl := "\n"
		if strings.Contains(igText, "\r\n") {
			nl = "\r\n"
		}
		upd := igText
		if upd != "" && !strings.HasSuffix(upd, "\n") {
			upd += nl
		}
		upd += "# Local release reports, backups and logs; may contain private project data" + nl + "/" + StateDir + "/" + nl
		staged = append(staged, Change{Path: ".gitignore", Data: EncodeConfig(upd, igEnc), Purpose: "Exclude private local state from Git"})
	}

	if p.Engine == "unity" {
		if encryptIndex {
			return nil, NewError("Pak-index encryption is an Unreal option, not a Unity asset encryption feature.")
		}
		staged = append(staged,
			Change{Path: UnityAdapterCS, Data: adapters.UnityBuildCS, Purpose: "Install the Unity 6 Windows IL2CPP release builder"},
			Change{Path: UnityAsmdef, Data: adapters.UnityEditorAsmdef, Purpose: "Keep the build adapter Editor-only"},
		)
	} else {
		gamePath := "Config/DefaultGame.ini"
		gameOrig, err := loadOrig(gamePath)
		if err != nil {
			return nil, err
		}
		patchedGame := PatchINI(gameOrig, PackagingSec, map[string]string{
			"BuildConfiguration": "PPBC_Shipping",
			"IncludeDebugFiles":  "False",
		})
		staged = append(staged, Change{Path: gamePath, Data: patchedGame, Purpose: "Set Shipping and exclude debug files from the staged build"})
		if encryptIndex {
			cryptoPath := "Config/DefaultCrypto.ini"
			cryptoOrig, err := loadOrig(cryptoPath)
			if err != nil {
				return nil, err
			}
			if !ValidCryptoKey(cryptoOrig) {
				return nil, NewError("Generate a nonzero 256-bit key in Unreal Project Settings > Encryption first. No changes applied.")
			}
			patchedGame = PatchINI(patchedGame, PackagingSec, map[string]string{"UsePakFile": "True"})
			staged[len(staged)-1] = Change{Path: gamePath, Data: patchedGame, Purpose: "Use Pak packaging; preserve the existing IoStore setting"}
			staged = append(staged, Change{
				Path:    cryptoPath,
				Data:    PatchINI(cryptoOrig, CryptoSec, map[string]string{"bEncryptPakIndex": "True"}),
				Purpose: "Encrypt the Pak index using the existing key; not asset contents",
			})
		}
	}

	var result []Change
	for _, ch := range staged {
		orig, err := loadOrig(ch.Path)
		if err != nil {
			return nil, err
		}
		if !bytes.Equal(orig, ch.Data) {
			var before *string
			if exists[ch.Path] {
				h := DigestBytes(orig)
				before = &h
			}
			ch.BeforeSHA256 = before
			result = append(result, ch)
		}
	}
	return result, nil
}

// Audit inspects a Unity 6 or UE 5.x project and optional packaged build directory
// using the default one-click automatic deployment profile detection (auto).
func Audit(p *Project, buildDir string) (map[string]any, error) {
	return AuditWithProfile(p, buildDir, ProfileAuto)
}

// AuditWithProfile inspects a Unity 6 or UE 5.x project and optional packaged build
// directory under the requested DeploymentProfile (auto default, offline, or online).
// It never modifies the project/build or writes report files, and acquires the host
// cooperative writer.lock to prevent reading mid-write state.
func AuditWithProfile(p *Project, buildDir string, profile DeploymentProfile) (map[string]any, error) {
	normProfile, err := ParseDeploymentProfile(string(profile))
	if err != nil {
		return nil, err
	}
	var report map[string]any
	err = WithWriterLock("", func() error {
		var findings []Finding
		add := func(id, status, cat, title, detail string, ev any) {
			if ev == nil {
				ev = []any{}
			}
			findings = append(findings, Finding{ID: id, Status: status, Category: cat, Title: title, Detail: detail, Evidence: ev})
		}

		if err := RequireSupported(p); err != nil {
			add("ENGINE_VERSION", "review", "configuration", "Engine version needs review", err.Error(), nil)
		}
		if p.Engine == "unity" {
			adapterOK := false
			if lp, err := LocalPath(p.Root, UnityAdapterCS); err == nil {
				if fi, err := os.Stat(lp); err == nil && !fi.IsDir() {
					adapterOK = true
				}
			}
			st := "review"
			if adapterOK {
				st = "pass"
			}
			add("UNITY_ADAPTER", st, "configuration", "Unity release adapter",
				"Installing the adapter does not change PlayerSettings or prove a release build. Use its Windows release build command.", nil)

			psBytes, _ := ReadOptional(p.Root, "ProjectSettings/ProjectSettings.asset")
			backendPass := false
			if idx := strings.Index(string(psBytes), "  scriptingBackend:"); idx >= 0 {
				if m := reStandalone.FindStringSubmatch(string(psBytes)[idx:]); len(m) == 2 && m[1] == "1" {
					backendPass = true
				}
			}
			bst := "review"
			if backendPass {
				bst = "pass"
			}
			add("UNITY_BACKEND_CONFIG", bst, "code", "Global Standalone backend setting",
				"The global YAML hint is not build evidence; custom Build Profiles can override it. The adapter selects IL2CPP at build time and restores the previous settings.", nil)
			add("UNITY_ASSET_LIMIT", "review", "assets", "Unity assets remain extractable",
				"IL2CPP changes code compilation, not asset encryption. AssetBundles/Addressables and compression are not encryption. Review shipped StreamingAssets and third-party plugins.", nil)
		} else {
			gameRaw, _ := ReadOptional(p.Root, "Config/DefaultGame.ini")
			game := INIValues(gameRaw, PackagingSec)
			shipping := strings.EqualFold(game["buildconfiguration"], "ppbc_shipping")
			debugOff := strings.EqualFold(game["includedebugfiles"], "false") || game["includedebugfiles"] == "0"
			if shipping {
				add("UE_SHIPPING", "pass", "configuration", "Shipping packaging configuration", "DefaultGame.ini requests Shipping.", nil)
			} else {
				add("UE_SHIPPING", "fail", "configuration", "Shipping packaging configuration", "Set BuildConfiguration=PPBC_Shipping before distribution.", nil)
			}
			if debugOff {
				add("UE_DEBUG_FILES", "pass", "debug", "Exclude packaged debug files", "IncludeDebugFiles=False is explicit; retain private symbols.", nil)
			} else {
				add("UE_DEBUG_FILES", "review", "debug", "Exclude packaged debug files", "Set IncludeDebugFiles=False explicitly and inspect the staged output.", nil)
			}
			cryptoRaw, _ := ReadOptional(p.Root, "Config/DefaultCrypto.ini")
			cvals := INIValues(cryptoRaw, CryptoSec)
			enc := strings.EqualFold(cvals["bencryptpakindex"], "true") || cvals["bencryptpakindex"] == "1"
			validKey := ValidCryptoKey(cryptoRaw)
			switch {
			case enc && !validKey:
				add("UE_PAK_INDEX", "fail", "assets", "Pak-index encryption policy", "Enabled without a valid nonzero 256-bit key.", nil)
			case enc:
				add("UE_PAK_INDEX", "review", "assets", "Pak-index encryption policy", "Requested with a valid-length key. Verify packaged Pak behavior; this does not encrypt asset contents.", nil)
			default:
				add("UE_PAK_INDEX", "review", "assets", "Pak-index encryption policy", "Optional index encryption is not enabled. Decide based on compatibility and protection needs.", nil)
			}
			if strings.EqualFold(cvals["bencryptallassetfiles"], "true") || cvals["bencryptallassetfiles"] == "1" {
				add("UE_ALL_ASSETS", "review", "assets", "Full asset encryption is enabled", "Benchmark loading, patch size, DLC and updates with this setting. The tool never enables it automatically.", nil)
			}
			if strings.EqualFold(game["buseiostore"], "true") || game["buseiostore"] == "1" {
				add("UE_IOSTORE_CONFIG", "review", "assets", "IoStore is enabled", "Pak-index policy alone cannot establish protection of .utoc/.ucas containers; verify with this engine's tools.", nil)
			}
		}

		// Source debug candidates
		var candidates []map[string]any
		var scanRoots []string
		if p.Engine == "unity" {
			scanRoots = []string{filepath.Join(p.Root, "Assets")}
		} else {
			scanRoots = []string{filepath.Join(p.Root, "Source"), filepath.Join(p.Root, "Plugins"), filepath.Join(p.Root, "Config")}
		}
		skipDirs := map[string]bool{".git": true, StateDir: true, "Library": true, "Intermediate": true, "Binaries": true, "Editor": true, "node_modules": true}
		for _, r := range scanRoots {
			fi, err := os.Stat(r)
			if err != nil || !fi.IsDir() {
				continue
			}
			files, err := WalkFiles(r, skipDirs)
			if err != nil {
				return err
			}
			for _, fp := range files {
				ext := strings.ToLower(filepath.Ext(fp))
				if !sourceExts[ext] && ext != ".ini" {
					continue
				}
				rel, _ := filepath.Rel(p.Root, fp)
				rel = filepath.ToSlash(rel)
				st, err := os.Stat(fp)
				if err != nil {
					return err
				}
				if st.Size() > 2_000_000 {
					candidates = append(candidates, map[string]any{"file": rel, "line": 0, "rule": "too-large-to-scan"})
					continue
				}
				raw, err := os.ReadFile(fp)
				if err != nil {
					return err
				}
				text, _ := DecodeConfig(raw)
				for idx, line := range strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n") {
					for _, rule := range sourceRules {
						if rule.re.MatchString(line) {
							candidates = append(candidates, map[string]any{"file": rel, "line": idx + 1, "rule": rule.name})
						}
					}
				}
			}
		}
		if len(candidates) > 0 {
			add("DEBUG_SOURCE_CANDIDATES", "warn", "debug", "Potential developer commands",
				"Heuristic matches only: comments and correctly guarded code can match. Review each location and test the packaged game.", candidates)
		}
		add("RUNTIME_DEBUG_REVIEW", "review", "debug", "Run the actual release build",
			"Try test menus, cheat consoles, level skipping and developer shortcuts.", nil)

		inv := map[string]any{}
		authSummary := AuthenticodeSummary{
			SignedFiles:   []string{},
			UnsignedFiles: []string{},
		}
		reconExposedScripts := 0
		reconMetaExposed := false
		reconMetaDetail := "no_build_supplied"
		reconSymMapLeaks := 0
		reconHygieneLeaks := 0
		reconContainerStatus := "no_build_supplied"
		if buildDir == "" {
			add("BUILD_REQUIRED", "review", "artifact", "No packaged build supplied", "Select the exact Steam depot content folder for post-build inspection.", nil)
		} else {
			absBuild, err := AbsolutePath(buildDir)
			if err != nil {
				return err
			}
			bfi, err := os.Stat(absBuild)
			if err != nil || !bfi.IsDir() {
				return NewError("The packaged build folder does not exist.")
			}
			if absBuild == p.Root || IsRelativeTo(p.Root, absBuild) {
				return NewError("Select a packaged build folder, not the source project or its parent.")
			}
			markerPath := filepath.Join(absBuild, StageMarker)
			if raw, err := os.ReadFile(markerPath); err == nil {
				var st map[string]any
				ok := json.Unmarshal(raw, &st) == nil &&
					st["operation"] == "stage" && st["status"] == "COMPLETE"
				if !ok {
					add("INCOMPLETE_STAGE", "fail", "recovery", "Staging did not complete",
						"Do not upload this directory. Preserve the private journal and use stage-cleanup or manual recovery.", nil)
				}
			}
			files, err := WalkFiles(absBuild, nil)
			if err != nil {
				return err
			}
			var totalBytes int64
			var exes, sensitive, symbols, rawAssets, srcFiles, archives, managed, debugBoot, nonShip []string
			var peTargets []PEBinaryTarget
			var hygieneItems []map[string]any
			uniqueHygieneFiles := map[string]struct{}{}
			uniqueSymMapFiles := map[string]struct{}{}
			hasGameAsm, hasMeta, hasIoStore := false, false, false
			for _, fp := range files {
				st, err := os.Stat(fp)
				if err != nil {
					return err
				}
				totalBytes += st.Size()
				rel, _ := filepath.Rel(absBuild, fp)
				rel = filepath.ToSlash(rel)
				ext := strings.ToLower(filepath.Ext(rel))
				base := strings.ToLower(filepath.Base(rel))
				if ext == ".exe" {
					exes = append(exes, rel)
				}
				if IsWindowsPEFilename(rel) {
					peTargets = append(peTargets, PEBinaryTarget{FullPath: fp, RelPath: rel})
				}
				if base == "steam_appid.txt" || base == "defaultcrypto.ini" || base == "crypto.json" || base == ".env" ||
					strings.Contains("/"+strings.ToLower(rel)+"/", "/.git/") ||
					strings.Contains("/"+strings.ToLower(rel)+"/", "/"+StateDir+"/") {
					sensitive = append(sensitive, rel)
				}
				if IsPrivateSymbol(rel) {
					symbols = append(symbols, rel)
					uniqueSymMapFiles[rel] = struct{}{}
				} else {
					if rawExts[ext] {
						rawAssets = append(rawAssets, rel)
					}
					if sourceExts[ext] {
						srcFiles = append(srcFiles, rel)
					}
				}
				artifact, symbol := BuildHygieneKinds(rel, fp)
				if artifact != "" || symbol != "" {
					uniqueHygieneFiles[rel] = struct{}{}
				}
				if symbol != "" {
					uniqueSymMapFiles[rel] = struct{}{}
				}
				for _, hKind := range []string{artifact, symbol} {
					if hKind == "sourcemap" || hKind == "inline_sourcemap" || hKind == "private_key_file" ||
						(hKind == "dotenv" && base != ".env") || (hKind == "debug_symbol" && !IsPrivateSymbol(rel)) {
						hygieneItems = append(hygieneItems, map[string]any{"path": rel, "kind": hKind})
					}
				}
				if ext == ".pak" || ext == ".utoc" || ext == ".ucas" || ext == ".bundle" || ext == ".assets" {
					archives = append(archives, rel)
				}
				if ext == ".utoc" || ext == ".ucas" {
					hasIoStore = true
				}
				if p.Engine == "unity" {
					if ext == ".dll" && strings.Contains("/"+strings.ToLower(rel)+"/", "/managed/") {
						managed = append(managed, rel)
					}
					if base == "gameassembly.dll" {
						hasGameAsm = true
					}
					if base == "global-metadata.dat" {
						hasMeta = true
					}
					if base == "boot.config" {
						if b, err := os.ReadFile(fp); err == nil {
							txt, _ := DecodeConfig(b)
							if reBootDebug.MatchString(txt) {
								debugBoot = append(debugBoot, rel)
							}
						}
					}
				} else if reNonShip.MatchString(base) {
					nonShip = append(nonShip, rel)
				}
			}
			inv = map[string]any{"file_count": len(files), "bytes": totalBytes}
			reconExposedScripts = len(srcFiles) + len(managed)
			reconHygieneLeaks = len(uniqueHygieneFiles)
			reconSymMapLeaks = len(uniqueSymMapFiles)
			if len(hygieneItems) > 0 {
				add("RELEASE_HYGIENE_LEAK", "fail", "hygiene", "Source maps, inline maps, or sensitive dev artifacts in release build",
					"Remove leaked .map files, inline sourceMappingURL=data: maps, .env files, private keys, and extra debug artifacts from release output without deleting source backups.", hygieneItems)
			}
			if p.Engine == "unity" {
				switch {
				case len(managed) > 0:
					reconMetaExposed = true
					reconMetaDetail = "managed_dlls"
					reconContainerStatus = "managed_unencrypted"
				case hasGameAsm && hasMeta:
					reconMetaExposed = true
					reconMetaDetail = "il2cpp_global_metadata"
					reconContainerStatus = "il2cpp_standard_layout"
				default:
					reconMetaDetail = "not_detected"
					reconContainerStatus = "not_verified_by_audit"
				}
			} else {
				reconMetaDetail = "unreal_packaged_build"
				if len(archives) > 0 {
					reconContainerStatus = "archives_present_unverified"
				} else {
					reconContainerStatus = "no_archives_detected"
				}
			}
			if len(exes) > 0 {
				add("BUILD_EXECUTABLE", "pass", "artifact", "Windows executable inventory", "Executable presence is not proof the game starts or uses release flags.", exes)
			} else {
				add("BUILD_EXECUTABLE", "fail", "artifact", "Windows executable inventory", "No Windows executable found in build directory.", exes)
			}
			authFinding, aSum, err := AuditWindowsAuthenticode(peTargets)
			if err != nil {
				return err
			}
			authSummary = aSum
			if authFinding != nil {
				findings = append(findings, *authFinding)
			}
			if len(sensitive) > 0 {
				add("PRIVATE_BUILD_FILES", "fail", "artifact", "Development/private files in the depot",
					"Remove these from the distribution staging folder after retaining any required private copies.", sensitive)
			}
			if len(symbols) > 0 {
				add("BUILD_SYMBOLS", "fail", "debug", "Debug symbols and Unity debug folders",
					"Use stage to create separate release and private-symbol copies; never delete the originals.", symbols)
			} else {
				add("BUILD_SYMBOLS", "pass", "debug", "Debug symbols and Unity debug folders",
					"No known debug-symbol files or Unity do-not-ship folders were found.", nil)
			}
			if len(rawAssets) > 0 {
				add("LOOSE_ASSETS", "warn", "assets", "Directly accessible audio, models or textures",
					"These files can be copied directly; review rather than blindly remove.", rawAssets)
			}
			if len(srcFiles) > 0 {
				add("SOURCE_IN_BUILD", "warn", "code", "Source/script files in the depot",
					"Review whether these are intentionally shipped scripts or accidental source.", srcFiles)
			}
			add("ARCHIVE_REVIEW", "review", "assets", "Container extraction needs a separate test",
				"Archive names and extensions cannot prove encryption.", archives)
			if hasIoStore {
				add("IOSTORE_ARTIFACT", "review", "assets", "IoStore containers detected",
					"No IoStore encryption verification is performed.", nil)
			}
			if p.Engine == "unity" {
				switch {
				case len(managed) > 0:
					add("UNITY_BUILD_CODE", "fail", "code", "Unity compiled-code indicators", "Managed DLLs remain readily inspectable.", managed)
				case hasGameAsm && hasMeta:
					add("UNITY_BUILD_CODE", "pass", "code", "Unity compiled-code indicators", "GameAssembly.dll and IL2CPP metadata are present. Native code and metadata can still be reverse engineered.", nil)
				default:
					add("UNITY_BUILD_CODE", "review", "code", "Unity compiled-code indicators", "Could not establish an IL2CPP layout. Check the actual build and adapter log.", nil)
				}
				if len(debugBoot) > 0 {
					add("UNITY_DEBUG_BOOT", "fail", "debug", "Player debugging/profiling flags found", "Rebuild with development, debugging and profiling disabled.", debugBoot)
				}
			} else {
				if len(nonShip) > 0 {
					add("UE_NONSHIPPING_BINARY", "fail", "debug", "Non-Shipping binary name found", "Check the build configuration and actual executable.", nonShip)
				}
				add("UE_BUILD_PROOF", "review", "configuration", "Verify the packaged configuration", "Retain the UAT log/receipt showing Shipping and test runtime console behavior.", nil)
			}
		}

		add("STEAM_DRM", "review", "steam", "Optional Steam DRM wrapper",
			"Wrapping uploads the executable to Valve; use only with explicit authorization.", nil)

		detectRoots, profSkipDirs := ProjectScanRoots(p)
		profRes, err := ResolveEffectiveProfile(normProfile, p.Root, detectRoots, buildDir, profSkipDirs)
		if err != nil {
			return err
		}
		activeProfile := profRes.Active

		if activeProfile == ProfileOnline {
			add("PLAYER_COMPATIBILITY", "review", "runtime", "Compatibility and paying-player checks",
				"Retest plugins, saves, multiplayer networking, TLS endpoints, reconnects, and loading times using the distributed build.", nil)
		} else {
			add("PLAYER_COMPATIBILITY", "review", "runtime", "Compatibility and paying-player checks",
				"Retest plugins, local saves, offline startup, controllers, and loading times using the distributed single-player build.", nil)
		}

		profFindings, err := ScanProfileFindings(activeProfile, p.Root, detectRoots, buildDir, profSkipDirs)
		if err != nil {
			return err
		}
		findings = append(findings, profFindings...)
		if uf := UpdateChannelFinding(profRes); uf != nil {
			findings = append(findings, *uf)
		}

		failed := 0
		for _, f := range findings {
			if f.Status == "fail" {
				failed++
			}
		}
		gate := "no_detected_blocker"
		relStatus := "REQUIRES_MANUAL_REVIEW"
		if failed > 0 {
			gate = "failed"
			relStatus = "BLOCKED"
		}
		report = map[string]any{
			"schema":                   1,
			"tool_version":             Version,
			"created_utc":              UTCNow(),
			"requested_profile":        string(profRes.Requested),
			"deployment_profile":       string(profRes.Active),
			"profile_source":           profRes.Source,
			"profile_detected_signals": profRes.DetectedSignals,
			"update_channel_detected":  profRes.UpdateChannelDetected,
			"update_channel_kind":      profRes.UpdateChannelKind,
			"update_channel_signals":   profRes.UpdateChannelSignals,
			"update_channel_guidance":  profRes.UpdateChannelGuidance,
			"profile_guidance":         profRes.Guidance,
			"engine":                   p.Engine,
			"engine_version":           p.Version,
			"project_name":             filepath.Base(p.Root),
			"inventory":                inv,
			"authenticode":             authSummary,
			"recon_exposure": NewReconExposure(
				reconExposedScripts, reconMetaExposed, reconMetaDetail,
				reconSymMapLeaks, reconHygieneLeaks, 0, reconContainerStatus,
				"Read-only static audit exposure counts only; not a composite security score or proof of runtime protection.",
			),
			"automated_gate": gate,
			"release_status": relStatus,
			"findings":       findings,
		}
		return nil
	})
	return report, err
}

// Apply writes planned changes transactionally with a sealed schema-2 rollback journal.
func Apply(p *Project, changes []Change) (string, error) {
	if len(changes) == 0 {
		return "", nil
	}
	var journalPath string
	err := WithWriterLock(p.Root, func() error {
		txID := UTCNow()
		txID = strings.NewReplacer(":", "", "-", "").Replace(txID) + "-" + RandomHex(4)
		txDir := filepath.Join(p.Root, StateDir, "backups", txID)
		if err := os.MkdirAll(txDir, 0o755); err != nil {
			return err
		}
		var records []map[string]any
		for _, ch := range changes {
			lp, err := LocalPath(p.Root, ch.Path)
			if err != nil {
				return err
			}
			orig, err := os.ReadFile(lp)
			existed := err == nil
			if err != nil && !os.IsNotExist(err) {
				return err
			}
			var beforeSha any = nil
			if existed {
				h := DigestBytes(orig)
				if ch.BeforeSHA256 == nil || *ch.BeforeSHA256 != h {
					return NewError("File changed after preview: " + ch.Path)
				}
				beforeSha = h
				backupCopy := filepath.Join(txDir, "before", filepath.FromSlash(ch.Path))
				if err := AtomicWrite(backupCopy, orig); err != nil {
					return err
				}
			} else if ch.BeforeSHA256 != nil {
				return NewError("File disappeared after preview: " + ch.Path)
			}
			records = append(records, map[string]any{
				"path":          ch.Path,
				"existed":       existed,
				"before_sha256": beforeSha,
				"after_sha256":  DigestBytes(ch.Data),
			})
		}
		journalPath = filepath.Join(txDir, "manifest.json")
		journal := map[string]any{
			"schema":       2,
			"operation":    "apply",
			"tool_version": Version,
			"created_utc":  UTCNow(),
			"status":       "INCOMPLETE",
			"files":        records,
		}
		if _, err := SealMap(journal); err != nil {
			return err
		}
		if err := WriteJSON(journalPath, journal); err != nil {
			return err
		}
		for _, ch := range changes {
			lp, err := LocalPath(p.Root, ch.Path)
			if err != nil {
				return err
			}
			if err := AtomicWrite(lp, ch.Data); err != nil {
				return err
			}
		}
		journal["status"] = "COMPLETE"
		if _, err := SealMap(journal); err != nil {
			return err
		}
		return WriteJSON(journalPath, journal)
	})
	return journalPath, err
}

// Rollback reverts the latest completed apply transaction if files match after_sha256.
func Rollback(p *Project) (string, error) {
	var reverted string
	err := WithWriterLock(p.Root, func() error {
		bdir := filepath.Join(p.Root, StateDir, "backups")
		entries, err := os.ReadDir(bdir)
		if err != nil {
			return NewError("No transaction backups found to roll back.")
		}
		var names []string
		for _, e := range entries {
			if e.IsDir() {
				names = append(names, e.Name())
			}
		}
		sort.Strings(names)
		if len(names) == 0 {
			return NewError("No transaction backups found to roll back.")
		}
		latestDir := filepath.Join(bdir, names[len(names)-1])
		jPath := filepath.Join(latestDir, "manifest.json")
		journal, err := VerifyJournal(jPath, "apply")
		if err != nil {
			return err
		}
		if journal["status"] == "ROLLED_BACK" {
			return NewError("Latest transaction was already rolled back.")
		}
		files, _ := journal["files"].([]any)
		// Preflight conflict check before touching any file
		for _, raw := range files {
			rec, _ := raw.(map[string]any)
			rel, _ := rec["path"].(string)
			afterSha, _ := rec["after_sha256"].(string)
			lp, err := LocalPath(p.Root, rel)
			if err != nil {
				return err
			}
			curSha, err := FileDigest(lp)
			if err != nil || curSha != afterSha {
				return NewError("Rollback conflict: file modified after apply (" + rel + "). Refusing to overwrite.")
			}
		}
		for _, raw := range files {
			rec, _ := raw.(map[string]any)
			rel, _ := rec["path"].(string)
			existed, _ := rec["existed"].(bool)
			lp, err := LocalPath(p.Root, rel)
			if err != nil {
				return err
			}
			if existed {
				bCopy := filepath.Join(latestDir, "before", filepath.FromSlash(rel))
				orig, err := os.ReadFile(bCopy)
				if err != nil {
					return err
				}
				if err := AtomicWrite(lp, orig); err != nil {
					return err
				}
			} else {
				_ = os.Remove(lp)
			}
		}
		journal["status"] = "ROLLED_BACK"
		if _, err := SealMap(journal); err != nil {
			return err
		}
		reverted = jPath
		return WriteJSON(jPath, journal)
	})
	return reverted, err
}
