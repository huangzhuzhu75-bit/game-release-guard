package guard

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// DeploymentProfile represents the requested or resolved game deployment architecture:
// automatic signal detection ("auto", default), pure single-player local ("offline"),
// or multiplayer with a server ("online").
type DeploymentProfile string

const (
	ProfileAuto    DeploymentProfile = "auto"
	ProfileOffline DeploymentProfile = "offline"
	ProfileOnline  DeploymentProfile = "online"

	MaxDetectedSignals = 8
)

// ProfileSpec encodes all profile-specific metadata and guidance in one domain table.
type ProfileSpec struct {
	Mode      DeploymentProfile `json:"mode"`
	LabelEN   string            `json:"label_en"`
	LabelZH   string            `json:"label_zh"`
	Summary   string            `json:"summary"`
	Checklist []string          `json:"checklist"`
}

// ProfileResolution captures the complete domain resolution of requested vs active
// deployment profile, source ("auto" or "manual"), detected signals, update channel
// recognition, and guidance.
type ProfileResolution struct {
	Requested             DeploymentProfile `json:"requested_profile"`
	Active                DeploymentProfile `json:"deployment_profile"`
	Source                string            `json:"profile_source"`
	DetectedSignals       []string          `json:"profile_detected_signals"`
	UpdateChannelDetected bool              `json:"update_channel_detected"`
	UpdateChannelKind     string            `json:"update_channel_kind"`
	UpdateChannelSignals  []string          `json:"update_channel_signals"`
	UpdateChannelGuidance string            `json:"update_channel_guidance,omitempty"`
	Guidance              ProfileSpec       `json:"profile_guidance"`
}

var profileAliases = map[string]DeploymentProfile{
	"":              ProfileAuto,
	"auto":          ProfileAuto,
	"detect":        ProfileAuto,
	"auto-detect":   ProfileAuto,
	"auto_detect":   ProfileAuto,
	"offline":       ProfileOffline,
	"singleplayer":  ProfileOffline,
	"single-player": ProfileOffline,
	"single_player": ProfileOffline,
	"local":         ProfileOffline,
	"online":        ProfileOnline,
	"multiplayer":   ProfileOnline,
	"server":        ProfileOnline,
}

var profileRegistry = map[DeploymentProfile]ProfileSpec{
	ProfileOffline: {
		Mode:    ProfileOffline,
		LabelEN: "Single-Player / Offline (Zero Server)",
		LabelZH: "单机纯本地游戏（零服务器）",
		Summary: "Pure single-player local build profile (zero game server required). Focuses on stripping debug symbols and source maps, keeping signing keys outside the package, per-build random seeds, targeted obfuscation or container encryption, and driverless OS file locks to protect Demo and launch windows against automated AI reverse engineering.",
		Checklist: []string{
			"Strip .pdb, .dSYM, .map files, inline source maps, .env files, and private keys from release packages.",
			"Keep signing and encryption keys strictly outside the game repository and shipped release directory.",
			"Use per-build random obfuscation seeds and targeted symbol or container protection without bloating gameplay binaries.",
			"Use driverless OS file locks and post-stage integrity checks to protect Demo and launch windows against automated reverse engineering.",
			"Remove leftover localhost, 127.0.0.1, or staging development URLs from single-player builds.",
		},
	},
	ProfileOnline: {
		Mode:    ProfileOnline,
		LabelEN: "Multiplayer / With Server (Client + Server Boundary)",
		LabelZH: "联机 / 含服务端游戏（客户端 + 服务端边界）",
		Summary: "Multiplayer and server-backed game profile. Runs all local build hardening checks plus transport TLS, cleartext endpoint, and client-vs-server authority boundary checks.",
		Checklist: []string{
			"Client vs Server Boundary: Keep economy, currency, rewards, inventory, authentication, and matchmaking authoritative on your server.",
			"Transport Security: Require HTTPS/WSS for all non-localhost API, login, hot-update, and matchmaking endpoints, and never disable TLS certificate verification.",
			"Secret Isolation: Never ship admin keys, service-role credentials, or server .env files inside the client repository or packaged build.",
			"Client Hardening: Strip debug symbols and source maps, apply targeted anti-tamper and obfuscation, and verify packaged build integrity.",
		},
	},
}

// ParseDeploymentProfile parses a user-provided deployment profile string strictly.
// Empty string defaults to ProfileAuto. Unknown values are rejected with a coded GuardError.
func ParseDeploymentProfile(raw string) (DeploymentProfile, error) {
	norm := strings.ToLower(strings.TrimSpace(raw))
	if p, ok := profileAliases[norm]; ok {
		return p, nil
	}
	return "", NewCodedError(
		"INVALID_DEPLOYMENT_PROFILE",
		fmt.Sprintf("Invalid deployment profile %q: expected 'auto' (default, one-click auto-detect), 'offline' (single-player local), or 'online' (multiplayer with server).", raw),
	)
}

// ResolveProfileFlag resolves --profile and alias --mode flags, rejecting conflicting values.
func ResolveProfileFlag(profileVal, modeVal string) (DeploymentProfile, error) {
	pRaw := strings.TrimSpace(profileVal)
	mRaw := strings.TrimSpace(modeVal)
	if pRaw != "" && mRaw != "" {
		p1, err1 := ParseDeploymentProfile(pRaw)
		if err1 != nil {
			return "", err1
		}
		p2, err2 := ParseDeploymentProfile(mRaw)
		if err2 != nil {
			return "", err2
		}
		if p1 != p2 {
			return "", NewCodedError("CONFLICTING_DEPLOYMENT_PROFILE", "Conflicting --profile and --mode values; specify only one.")
		}
		return p1, nil
	}
	if pRaw != "" {
		return ParseDeploymentProfile(pRaw)
	}
	return ParseDeploymentProfile(mRaw)
}

// ProfileGuidance returns a fresh copy of the domain specification for a concrete profile (offline or online).
func ProfileGuidance(p DeploymentProfile) ProfileSpec {
	spec, ok := profileRegistry[p]
	if !ok {
		spec = profileRegistry[ProfileOffline]
	}
	cl := make([]string, len(spec.Checklist))
	copy(cl, spec.Checklist)
	spec.Checklist = cl
	return spec
}

type signalRule struct {
	label string
	re    *regexp.Regexp
}

var (
	reOfflineDevEndpoint = regexp.MustCompile(`(?i)\b(?:https?|wss?)://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|(?:staging|dev|qa|preprod|sandbox)\.[a-z0-9.-]+|[a-z0-9.-]+\.(?:local|internal|lan))(?::\d+)?(?:/[^\s"'<>]*)?`)
	reOnlineCleartextURL = regexp.MustCompile(`(?i)\b(?:http|ws)://([a-z0-9.-]+)(?::\d+)?(?:/[^\s"'<>]*)?`)
	reOnlineInsecureTLS  = regexp.MustCompile(`(?i)(?:InsecureSkipVerify\s*[:=]\s*true|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['"]?0['"]?|rejectUnauthorized\s*:\s*false|ServerCertificateValidationCallback\s*(?:\+?=)\s*[^;\r\n]*=>\s*true|ValidateCertificate\s*\([^)]*\)\s*=>\s*true|usesCleartextTraffic\s*=\s*["']?true["']?|CURLOPT_SSL_VERIFYPEER\s*,\s*0|TLSOptions\.client_unsafe\s*\(|verify\s*=\s*False\b)`)
	reOnlineAdminKey     = regexp.MustCompile(`(?i)\b(?:service[_-]?role[_-]?key|supabase[_-]?service[_-]?role|admin[_-]?api[_-]?key|admin[_-]?secret|server[_-]?secret|master[_-]?key|jwt[_-]?secret|database[_-]?url|redis[_-]?url)\b["']?\s*[:=]\s*["'][^"'\r\n]{4,}["']|\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s"'<>]+`)

	reAutoEndpointURL      = regexp.MustCompile(`(?i)\b(https?|wss?)://([a-z0-9.-]+)(?::\d+)?(/[^\s"'<>]*)?`)
	reEndpointHostHint     = regexp.MustCompile(`(?i)(?:^|\.)(?:api|auth|login|match|matchmaking|lobby|game|server|gateway|ws|wss|patch|update|hotupdate|hot-update|backend|rpc|multiplayer|realtime|play|cdn|sync|leaderboard|store|shop|pay)\.`)
	reEndpointPathHint     = regexp.MustCompile(`(?i)/(?:api|v[1-9]|login|auth|token|session|match|matchmaking|lobby|room|join|rpc|graphql|ws|socket|update|hotupdate|hot-update|patch|manifest|leaderboard|save|sync|shop|store|pay|purchase|inventory|player|account|telemetry|analytics)(?:/|$|\?)`)
	reFontLicenseReference = regexp.MustCompile("(?im)^[ \\t]*This license is copied below, and is also available with a FAQ at:[ \\t]*https?://scripts\\.sil\\.org/OFL[ \\t]*\\r?$")
	reOfflineMPPeer        = regexp.MustCompile(`(?i)\bOfflineMultiplayerPeer\b`)

	multiplayerSignalRules = []signalRule{
		{"Mirror", regexp.MustCompile(`(?i)(?:\busing\s+Mirror\b|\bMirror\.(?:Network\w*|Transport|Authenticators|SimpleWeb)\b|\bNetworkBehaviour\b|\bcom\.vis2k\.mirror\b|["']Mirror["'])`)},
		{"FishNet", regexp.MustCompile(`(?i)\bFishNet\b`)},
		{"Photon", regexp.MustCompile(`(?i)\b(?:Photon\.Pun|Photon\.Realtime|PhotonNetwork|PhotonView|com\.exitgames\.photon|Photon)\b`)},
		{"Unity.Netcode", regexp.MustCompile(`(?i)\b(?:Unity\.Netcode|com\.unity\.netcode(?:\.gameobjects)?)\b`)},
		{"Nakama", regexp.MustCompile(`(?i)\bNakama\b`)},
		{"PlayFab", regexp.MustCompile(`(?i)\bPlayFab\b`)},
		{"SteamNetworkingSockets", regexp.MustCompile(`(?i)\b(?:SteamNetworkingSockets|ISteamNetworkingSockets)\b`)},
		{"EpicOnlineServices", regexp.MustCompile(`(?i)\b(?:EpicOnlineServices|Epic\.OnlineServices)\b`)},
		{"ENetMultiplayerPeer", regexp.MustCompile(`(?i)\bENetMultiplayerPeer\b`)},
		{"WebSocketPeer", regexp.MustCompile(`(?i)\bWebSocketPeer\b`)},
		{"MultiplayerPeer", regexp.MustCompile(`(?i)\b(?:MultiplayerPeer|SceneMultiplayer)\b`)},
		{"OnlineSubsystem", regexp.MustCompile(`(?i)\bOnlineSubsystem\w*\b`)},
		{"SocketIO", regexp.MustCompile(`(?i)\b(?:SocketIO|SocketIOClient|socket\.io)\b`)},
		{"DedicatedServer", regexp.MustCompile(`(?i)\bDedicatedServer\b`)},
		{"WebSocket", regexp.MustCompile(`(?i)\b(?:ClientWebSocket|WebSocketSharp|WebSocket)\b`)},
	}

	reUpdateRemoteURL      = regexp.MustCompile(`(?i)\bhttps?://([a-z0-9.-]+)(?::\d+)?(?:/[^\s"'<>]*)?`)
	reAddressablesCatalog  = regexp.MustCompile(`(?i)\b(?:Addressables\.(?:CheckForCatalogUpdates|UpdateCatalogs|LoadContentCatalogAsync)|ContentCatalogData|RemoteLoadPath|Addressables)\b`)
	reAssetBundleRemote    = regexp.MustCompile(`(?i)\b(?:UnityWebRequestAssetBundle|AssetBundle\.LoadFrom|LoadFromCacheOrDownload|AssetBundle)\b`)
	reCatalogFileName      = regexp.MustCompile(`(?i)^catalog_[a-z0-9._-]+\.(?:json|hash)$`)
	thirdPartyUpdaterRules = []signalRule{
		{"hot-update", regexp.MustCompile(`(?i)(?:\bhot[-_]?update\b|\bjsb\.AssetsManager\b|\bAssetsManagerEx\b)`)},
		{"PatchDownloader", regexp.MustCompile(`(?i)\b(?:PatchDownloader|PatchManager|UpdateDownloader|DownloadPatch|ApplyPatch|HotfixManager|WinSparkle|Squirrel\.Windows|AutoUpdater)\b`)},
		{"project.manifest", regexp.MustCompile(`(?i)\bproject\.manifest\b`)},
		{"version.manifest", regexp.MustCompile(`(?i)\bversion\.manifest\b`)},
	}
	platformSteamUpdaterRules = []signalRule{
		{"SteamAutoUpdate", regexp.MustCompile(`(?i)\b(?:SteamAutoUpdate|MarkContentCorrupt|BIsDlcInstalled|GetAppBuildId)\b`)},
	}

	profileTextExts = map[string]bool{
		".cs": true, ".cpp": true, ".c": true, ".h": true, ".hpp": true,
		".py": true, ".lua": true, ".ini": true, ".cfg": true, ".json": true,
		".yaml": true, ".yml": true, ".xml": true, ".txt": true, ".config": true,
		".ts": true, ".js": true, ".mjs": true, ".cjs": true, ".gd": true, ".gml": true,
		".manifest": true, ".properties": true, ".uproject": true, ".yyp": true,
		".csproj": true, ".asmdef": true,
	}

	benignReferenceHosts = map[string]bool{
		"localhost":                  true,
		"127.0.0.1":                  true,
		"0.0.0.0":                    true,
		"::1":                        true,
		"[::1]":                      true,
		"www.w3.org":                 true,
		"w3.org":                     true,
		"schemas.microsoft.com":      true,
		"schemas.android.com":        true,
		"schemas.openxmlformats.org": true,
		"schemas.xmlsoap.org":        true,
		"ns.adobe.com":               true,
		"purl.org":                   true,
		"xml.org":                    true,
		"xmlpull.org":                true,
		"github.com":                 true,
		"www.github.com":             true,
		"raw.githubusercontent.com":  true,
		"gist.github.com":            true,
		"gitlab.com":                 true,
		"bitbucket.org":              true,
		"unity3d.com":                true,
		"docs.unity3d.com":           true,
		"unity.com":                  true,
		"docs.unity.com":             true,
		"unrealengine.com":           true,
		"docs.unrealengine.com":      true,
		"epicgames.com":              true,
		"godotengine.org":            true,
		"docs.godotengine.org":       true,
		"cocos.com":                  true,
		"docs.cocos.com":             true,
		"cocos2d-x.org":              true,
		"gamemaker.io":               true,
		"manual.gamemaker.io":        true,
		"yoyogames.com":              true,
		"apache.org":                 true,
		"www.apache.org":             true,
		"opensource.org":             true,
		"www.opensource.org":         true,
		"creativecommons.org":        true,
		"gnu.org":                    true,
		"www.gnu.org":                true,
		"mozilla.org":                true,
		"www.mozilla.org":            true,
		"spdx.org":                   true,
		"mit-license.org":            true,
		"unlicense.org":              true,
		"example.com":                true,
		"www.example.com":            true,
		"example.org":                true,
		"www.example.org":            true,
		"example.net":                true,
		"www.example.net":            true,
		"steampowered.com":           true,
		"store.steampowered.com":     true,
		"steamcommunity.com":         true,
		"discord.gg":                 true,
		"discord.com":                true,
		"twitter.com":                true,
		"x.com":                      true,
		"youtube.com":                true,
		"youtu.be":                   true,
		"itch.io":                    true,
		"reddit.com":                 true,
		"wikipedia.org":              true,
	}

	benignReferenceSuffixes = []string{
		".w3.org",
		".unity3d.com",
		".unity.com",
		".unrealengine.com",
		".godotengine.org",
		".cocos.com",
		".gamemaker.io",
		".yoyogames.com",
		".apache.org",
		".opensource.org",
		".github.com",
		".githubusercontent.com",
		".example.com",
		".example.org",
		".example.net",
		".local",
		".internal",
		".lan",
	}
)

func isBenignReferenceHost(host string) bool {
	h := strings.ToLower(strings.TrimSpace(host))
	if benignReferenceHosts[h] {
		return true
	}
	for _, suf := range benignReferenceSuffixes {
		if strings.HasSuffix(h, suf) {
			return true
		}
	}
	return false
}

// profileScanText removes only the standard documentation citation in an OFL text file.
func profileScanText(path, text string) string {
	base := strings.ToLower(filepath.Base(path))
	if (base == "ofl.txt" || strings.HasSuffix(base, " - ofl.txt")) && strings.Contains(strings.ToLower(text), "sil open font license") {
		return reFontLicenseReference.ReplaceAllString(text, "")
	}
	return text
}

func isProfileScanFile(fp string) bool {
	ext := strings.ToLower(filepath.Ext(fp))
	if profileTextExts[ext] {
		return true
	}
	base := strings.ToLower(filepath.Base(fp))
	return IsEnvLeakName(base) || base == "androidmanifest.xml" || base == "project.godot"
}

// DetectMultiplayerSignals scans source roots (files or directories) and optional buildDir
// read-only for concrete multiplayer SDK or non-localhost server endpoint signals.
// Returns up to MaxDetectedSignals concise "file: signal" entries without echoing secrets.
func DetectMultiplayerSignals(projectRoot string, sourceRoots []string, buildDir string, skipDirs map[string]bool) ([]string, error) {
	seen := map[string]bool{}
	var signals []string

	record := func(rel, sig string) {
		entry := rel + ": " + sig
		if seen[entry] {
			return
		}
		seen[entry] = true
		signals = append(signals, entry)
	}

	scanFile := func(baseRoot, fp string) {
		if !isProfileScanFile(fp) {
			return
		}
		if IsLinked(fp) {
			return
		}
		st, err := os.Stat(fp)
		if err != nil || !st.Mode().IsRegular() || st.Size() > 2_000_000 {
			return
		}
		raw, err := os.ReadFile(fp)
		if err != nil {
			return
		}
		rel, err := filepath.Rel(baseRoot, fp)
		if err != nil {
			rel = filepath.Base(fp)
		}
		rel = filepath.ToSlash(rel)
		text, _ := DecodeConfig(raw)
		lines := strings.Split(strings.ReplaceAll(profileScanText(fp, text), "\r\n", "\n"), "\n")
		for _, line := range lines {
			for _, rule := range multiplayerSignalRules {
				if rule.re.MatchString(line) {
					if rule.label == "MultiplayerPeer" && reOfflineMPPeer.MatchString(line) {
						continue
					}
					record(rel, rule.label)
				}
			}
			for _, m := range reAutoEndpointURL.FindAllStringSubmatch(line, -1) {
				if len(m) < 4 {
					continue
				}
				scheme := strings.ToLower(m[1])
				host := strings.ToLower(m[2])
				pathPart := strings.ToLower(m[3])
				if isBenignReferenceHost(host) {
					continue
				}
				if scheme == "ws" || scheme == "wss" || scheme == "http" {
					record(rel, "endpoint "+scheme+"://"+host)
				} else if reEndpointHostHint.MatchString(host) || reEndpointPathHint.MatchString(pathPart) {
					record(rel, "endpoint https://"+host)
				}
			}
		}
	}

	scanTree := func(baseRoot string, roots []string, skip map[string]bool) error {
		for _, r := range roots {
			if strings.TrimSpace(r) == "" {
				continue
			}
			fi, err := os.Stat(r)
			if err != nil {
				continue
			}
			if !fi.IsDir() {
				scanFile(baseRoot, r)
				continue
			}
			files, err := WalkFiles(r, skip)
			if err != nil {
				return err
			}
			for _, fp := range files {
				scanFile(baseRoot, fp)
			}
		}
		return nil
	}

	if err := scanTree(projectRoot, sourceRoots, skipDirs); err != nil {
		return nil, err
	}
	if strings.TrimSpace(buildDir) != "" {
		if absBuild, err := AbsolutePath(buildDir); err == nil {
			if fi, statErr := os.Stat(absBuild); statErr == nil && fi.IsDir() {
				if err := scanTree(absBuild, []string{absBuild}, nil); err != nil {
					return nil, err
				}
			}
		}
	}

	sort.Strings(signals)
	if len(signals) > MaxDetectedSignals {
		signals = signals[:MaxDetectedSignals]
	}
	if signals == nil {
		signals = []string{}
	}
	return signals, nil
}

// DetectUpdateChannelSignals scans source roots and optional buildDir read-only for
// real game patch / hot-update mechanisms (project.manifest, version.manifest, hot-update,
// Addressables remote catalog URLs, AssetBundle remote URLs, PatchDownloader, and
// platform-managed SteamAutoUpdate vs third-party updaters).
func DetectUpdateChannelSignals(projectRoot string, sourceRoots []string, buildDir string, skipDirs map[string]bool) (bool, string, []string, string, error) {
	seen := map[string]bool{}
	var signals []string
	hasThirdParty := false
	hasSteam := false

	record := func(rel, sig string, thirdParty bool) {
		entry := rel + ": " + sig
		if !seen[entry] {
			seen[entry] = true
			signals = append(signals, entry)
		}
		if thirdParty {
			hasThirdParty = true
		} else {
			hasSteam = true
		}
	}

	lineHasRemoteURL := func(line string) bool {
		for _, m := range reUpdateRemoteURL.FindAllStringSubmatch(line, -1) {
			if len(m) >= 2 && !isBenignReferenceHost(m[1]) {
				return true
			}
		}
		return false
	}

	scanFile := func(baseRoot, fp string) {
		if IsLinked(fp) {
			return
		}
		rel, err := filepath.Rel(baseRoot, fp)
		if err != nil {
			rel = filepath.Base(fp)
		}
		rel = filepath.ToSlash(rel)
		baseLower := strings.ToLower(filepath.Base(rel))
		switch {
		case baseLower == "project.manifest":
			record(rel, "project.manifest (hot-update manifest)", true)
		case baseLower == "version.manifest":
			record(rel, "version.manifest (hot-update version manifest)", true)
		case reCatalogFileName.MatchString(baseLower):
			record(rel, "Addressables remote catalog artifact", true)
		}
		if !isProfileScanFile(fp) {
			return
		}
		st, err := os.Stat(fp)
		if err != nil || !st.Mode().IsRegular() || st.Size() > 2_000_000 {
			return
		}
		raw, err := os.ReadFile(fp)
		if err != nil {
			return
		}
		text, _ := DecodeConfig(raw)
		lines := strings.Split(strings.ReplaceAll(profileScanText(fp, text), "\r\n", "\n"), "\n")
		fileHasAddressables := false
		fileHasAssetBundle := false
		fileHasRemoteURL := false
		for _, line := range lines {
			for _, rule := range thirdPartyUpdaterRules {
				if rule.re.MatchString(line) {
					record(rel, rule.label+" (third-party updater)", true)
				}
			}
			for _, rule := range platformSteamUpdaterRules {
				if rule.re.MatchString(line) {
					record(rel, rule.label+" (platform Steam updater)", false)
				}
			}
			hasURL := lineHasRemoteURL(line)
			if hasURL {
				fileHasRemoteURL = true
			}
			if reAddressablesCatalog.MatchString(line) {
				fileHasAddressables = true
				lowLine := strings.ToLower(line)
				if hasURL || strings.Contains(lowLine, "checkforcatalogupdates") ||
					strings.Contains(lowLine, "updatecatalogs") ||
					strings.Contains(lowLine, "remoteloadpath") ||
					strings.Contains(lowLine, "loadcontentcatalogasync") {
					record(rel, "Addressables remote catalog", true)
				}
			}
			if reAssetBundleRemote.MatchString(line) {
				fileHasAssetBundle = true
				lowLine := strings.ToLower(line)
				if hasURL || strings.Contains(lowLine, "unitywebrequestassetbundle") ||
					strings.Contains(lowLine, "loadfromcacheordownload") {
					record(rel, "AssetBundle remote URL", true)
				}
			}
		}
		if fileHasAddressables && fileHasRemoteURL {
			record(rel, "Addressables remote catalog", true)
		}
		if fileHasAssetBundle && fileHasRemoteURL {
			record(rel, "AssetBundle remote URL", true)
		}
	}

	scanTree := func(baseRoot string, roots []string, skip map[string]bool) error {
		for _, r := range roots {
			if strings.TrimSpace(r) == "" {
				continue
			}
			fi, err := os.Stat(r)
			if err != nil {
				continue
			}
			if !fi.IsDir() {
				scanFile(baseRoot, r)
				continue
			}
			files, err := WalkFiles(r, skip)
			if err != nil {
				return err
			}
			for _, fp := range files {
				scanFile(baseRoot, fp)
			}
		}
		return nil
	}

	if err := scanTree(projectRoot, sourceRoots, skipDirs); err != nil {
		return false, "none", []string{}, "", err
	}
	if strings.TrimSpace(buildDir) != "" {
		if absBuild, err := AbsolutePath(buildDir); err == nil {
			if fi, statErr := os.Stat(absBuild); statErr == nil && fi.IsDir() {
				if err := scanTree(absBuild, []string{absBuild}, nil); err != nil {
					return false, "none", []string{}, "", err
				}
			}
		}
	}

	sort.Strings(signals)
	if len(signals) > MaxDetectedSignals {
		signals = signals[:MaxDetectedSignals]
	}
	if signals == nil {
		signals = []string{}
	}

	kind := "none"
	guidance := ""
	switch {
	case hasThirdParty && hasSteam:
		kind = "mixed"
		guidance = "Detected both SteamAutoUpdate and third-party game patch / hot-update channel signals. Enforce HTTPS transport and verify every downloaded patch manifest and DLC bundle offline with an external Ed25519 signature + SHA-256 hash before applying so single-player or online clients cannot be hijacked."
	case hasThirdParty:
		kind = "third_party_hot_update"
		guidance = "Detected third-party game patch / hot-update channel signals. Enforce HTTPS transport and verify every downloaded manifest and patch/DLC payload offline with an external Ed25519 public key + SHA-256 hashes before applying so single-player or online clients cannot be hijacked."
	case hasSteam:
		kind = "platform_steam"
		guidance = "Detected Steam platform-managed update signal (SteamAutoUpdate). No third-party patch downloader was detected; still run grg patch-check and verify build hygiene before uploading each depot update to SteamPipe."
	}
	return len(signals) > 0, kind, signals, guidance, nil
}

// UpdateChannelFinding returns an optional review Finding advising HTTPS + Ed25519 patch
// verification whenever a game patch / hot-update channel is detected.
func UpdateChannelFinding(res ProfileResolution) *Finding {
	if !res.UpdateChannelDetected {
		return nil
	}
	title := "Game patch / hot-update channel detected (HTTPS + Ed25519 verification advised)"
	if res.UpdateChannelKind == "platform_steam" {
		title = "Platform-managed Steam update channel detected (SteamAutoUpdate)"
	}
	return &Finding{
		ID:       "UPDATE_CHANNEL_SECURITY_REVIEW",
		Status:   "review",
		Category: "update_channel",
		Title:    title,
		Detail:   res.UpdateChannelGuidance,
		Evidence: res.UpdateChannelSignals,
	}
}

// ResolveEffectiveProfile resolves requested profile ("auto", "offline", or "online")
// into a concrete ProfileResolution with active profile ("offline" or "online"),
// source ("auto" or "manual"), detected signals, update channel recognition, and guidance.
func ResolveEffectiveProfile(requested DeploymentProfile, projectRoot string, sourceRoots []string, buildDir string, skipDirs map[string]bool) (ProfileResolution, error) {
	norm, err := ParseDeploymentProfile(string(requested))
	if err != nil {
		return ProfileResolution{}, err
	}
	if norm == ProfileOffline || norm == ProfileOnline {
		return ProfileResolution{
			Requested:             norm,
			Active:                norm,
			Source:                "manual",
			DetectedSignals:       []string{},
			UpdateChannelDetected: false,
			UpdateChannelKind:     "none",
			UpdateChannelSignals:  []string{},
			Guidance:              ProfileGuidance(norm),
		}, nil
	}
	signals, err := DetectMultiplayerSignals(projectRoot, sourceRoots, buildDir, skipDirs)
	if err != nil {
		return ProfileResolution{}, err
	}
	updDetected, updKind, updSignals, updGuidance, err := DetectUpdateChannelSignals(projectRoot, sourceRoots, buildDir, skipDirs)
	if err != nil {
		return ProfileResolution{}, err
	}
	active := ProfileOffline
	if len(signals) > 0 {
		active = ProfileOnline
	}
	return ProfileResolution{
		Requested:             ProfileAuto,
		Active:                active,
		Source:                "auto",
		DetectedSignals:       signals,
		UpdateChannelDetected: updDetected,
		UpdateChannelKind:     updKind,
		UpdateChannelSignals:  updSignals,
		UpdateChannelGuidance: updGuidance,
		Guidance:              ProfileGuidance(active),
	}, nil
}

// ProjectScanRoots returns the read-only source roots and skip dirs used for Unity/Unreal
// auto-detection and profile scanning.
func ProjectScanRoots(p *Project) ([]string, map[string]bool) {
	skipDirs := map[string]bool{".git": true, StateDir: true, "Library": true, "Intermediate": true, "Binaries": true, "Editor": true, "node_modules": true}
	if p.Engine == "unity" {
		return []string{
			filepath.Join(p.Root, "Assets"),
			filepath.Join(p.Root, "Packages", "manifest.json"),
		}, skipDirs
	}
	return []string{
		filepath.Join(p.Root, "Source"),
		filepath.Join(p.Root, "Plugins"),
		filepath.Join(p.Root, "Config"),
		p.Descriptor,
	}, skipDirs
}

// ScanProfileFindings evaluates concrete DeploymentProfile rules ("offline" or "online")
// over the given source roots and optional packaged build directory.
// Values are never echoed; only file, line, rule, and safe host hints.
func ScanProfileFindings(profile DeploymentProfile, projectRoot string, sourceRoots []string, buildDir string, skipDirs map[string]bool) ([]Finding, error) {
	var devEndpoints []map[string]any
	var cleartextHits []map[string]any
	var insecureTLSHits []map[string]any
	var authorityHits []map[string]any

	scanFile := func(baseRoot, scopeLabel, fp string) {
		rel, _ := filepath.Rel(baseRoot, fp)
		rel = filepath.ToSlash(rel)
		baseLower := strings.ToLower(filepath.Base(rel))
		if profile == ProfileOnline && IsEnvLeakName(baseLower) {
			authorityHits = append(authorityHits, map[string]any{
				"scope": scopeLabel,
				"file":  rel,
				"line":  0,
				"rule":  "server-env-file-in-client",
			})
		}
		if !isProfileScanFile(fp) {
			return
		}
		st, err := os.Stat(fp)
		if err != nil || !st.Mode().IsRegular() || st.Size() > 2_000_000 {
			return
		}
		raw, err := os.ReadFile(fp)
		if err != nil {
			return
		}
		text, _ := DecodeConfig(raw)
		lines := strings.Split(strings.ReplaceAll(profileScanText(fp, text), "\r\n", "\n"), "\n")
		for idx, line := range lines {
			ln := idx + 1
			if profile == ProfileOffline {
				if reOfflineDevEndpoint.MatchString(line) {
					devEndpoints = append(devEndpoints, map[string]any{
						"scope": scopeLabel,
						"file":  rel,
						"line":  ln,
						"rule":  "leftover-dev-endpoint",
					})
				}
				continue
			}
			// Online profile checks
			for _, m := range reOnlineCleartextURL.FindAllStringSubmatch(line, -1) {
				if len(m) >= 2 && !isBenignReferenceHost(m[1]) {
					cleartextHits = append(cleartextHits, map[string]any{
						"scope": scopeLabel,
						"file":  rel,
						"line":  ln,
						"host":  strings.ToLower(m[1]),
						"rule":  "cleartext-endpoint",
					})
					break
				}
			}
			if reOnlineInsecureTLS.MatchString(line) {
				insecureTLSHits = append(insecureTLSHits, map[string]any{
					"scope": scopeLabel,
					"file":  rel,
					"line":  ln,
					"rule":  "insecure-tls-bypass",
				})
			}
			if reOnlineAdminKey.MatchString(line) {
				authorityHits = append(authorityHits, map[string]any{
					"scope": scopeLabel,
					"file":  rel,
					"line":  ln,
					"rule":  "client-embedded-admin-or-service-credential",
				})
			}
		}
	}

	scanTree := func(baseRoot, scopeLabel string, roots []string, skip map[string]bool) error {
		for _, r := range roots {
			if strings.TrimSpace(r) == "" {
				continue
			}
			fi, err := os.Stat(r)
			if err != nil {
				continue
			}
			if !fi.IsDir() {
				scanFile(baseRoot, scopeLabel, r)
				continue
			}
			files, err := WalkFiles(r, skip)
			if err != nil {
				return err
			}
			for _, fp := range files {
				scanFile(baseRoot, scopeLabel, fp)
			}
		}
		return nil
	}

	if err := scanTree(projectRoot, "project", sourceRoots, skipDirs); err != nil {
		return nil, err
	}
	if strings.TrimSpace(buildDir) != "" {
		if absBuild, err := AbsolutePath(buildDir); err == nil {
			if fi, statErr := os.Stat(absBuild); statErr == nil && fi.IsDir() {
				if err := scanTree(absBuild, "build", []string{absBuild}, nil); err != nil {
					return nil, err
				}
			}
		}
	}

	sortEvidence := func(items []map[string]any) {
		sort.Slice(items, func(i, j int) bool {
			fi, _ := items[i]["file"].(string)
			fj, _ := items[j]["file"].(string)
			if fi != fj {
				return fi < fj
			}
			li, _ := items[i]["line"].(int)
			lj, _ := items[j]["line"].(int)
			return li < lj
		})
	}
	sortEvidence(devEndpoints)
	sortEvidence(cleartextHits)
	sortEvidence(insecureTLSHits)
	sortEvidence(authorityHits)

	var out []Finding
	if profile == ProfileOffline {
		if len(devEndpoints) > 0 {
			out = append(out, Finding{
				ID:       "OFFLINE_LEFTOVER_DEV_ENDPOINT",
				Status:   "review",
				Category: "offline_profile",
				Title:    "Leftover localhost or staging development URLs in single-player build",
				Detail:   "Remove leftover localhost, 127.0.0.1, or staging endpoints before shipping a pure single-player offline build.",
				Evidence: devEndpoints,
			})
		}
		return out, nil
	}

	if len(cleartextHits) > 0 {
		out = append(out, Finding{
			ID:       "ONLINE_CLEARTEXT_ENDPOINT",
			Status:   "fail",
			Category: "online_transport",
			Title:    "Cleartext HTTP/WS endpoint detected in multiplayer build",
			Detail:   "Non-localhost http:// or ws:// API, login, hot-update, or matchmaking endpoints expose traffic to interception and tampering. Switch all production endpoints to HTTPS or WSS.",
			Evidence: cleartextHits,
		})
	}
	if len(insecureTLSHits) > 0 {
		out = append(out, Finding{
			ID:       "ONLINE_INSECURE_TLS",
			Status:   "fail",
			Category: "online_transport",
			Title:    "TLS certificate verification bypass detected",
			Detail:   "Disabling TLS verification (InsecureSkipVerify, NODE_TLS_REJECT_UNAUTHORIZED=0, rejectUnauthorized: false, always-true ServerCertificateValidationCallback, or usesCleartextTraffic=true) breaks transport security. Remove bypasses before shipping.",
			Evidence: insecureTLSHits,
		})
	}

	boundaryDetail := "Client vs Server Boundary Checklist (online profile): keep economy, rewards, currency, authentication, and matchmaking authoritative on your server; keep symbol stripping, key isolation, and anti-tamper in the client build."
	if len(authorityHits) > 0 {
		boundaryDetail = "Detected client-embedded admin/service-role credentials or server .env files inside client scope (values redacted). Move all privileged keys and server configs off the client. " + boundaryDetail
	}
	var authEv any = []any{}
	if len(authorityHits) > 0 {
		authEv = authorityHits
	}
	out = append(out, Finding{
		ID:       "ONLINE_CLIENT_AUTHORITY_RISK",
		Status:   "review",
		Category: "online_boundary",
		Title:    "Multiplayer client vs server authority boundary review",
		Detail:   boundaryDetail,
		Evidence: authEv,
	})
	return out, nil
}
