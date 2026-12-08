package guard

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// DeploymentProfile represents the explicit game deployment architecture:
// single-player pure-local ("offline", default) or multiplayer with a server ("online").
type DeploymentProfile string

const (
	ProfileOffline DeploymentProfile = "offline"
	ProfileOnline  DeploymentProfile = "online"
)

// ProfileSpec encodes all profile-specific metadata and guidance in one domain table.
type ProfileSpec struct {
	Mode      DeploymentProfile `json:"mode"`
	LabelEN   string            `json:"label_en"`
	LabelZH   string            `json:"label_zh"`
	Summary   string            `json:"summary"`
	Checklist []string          `json:"checklist"`
}

var profileAliases = map[string]DeploymentProfile{
	"":              ProfileOffline,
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
		Summary: "Pure single-player local build profile (default, zero game server required). Focuses on stripping debug symbols and source maps, keeping signing keys outside the package, per-build random seeds, targeted obfuscation or container encryption, and driverless OS file locks to protect Demo and launch windows against automated AI reverse engineering.",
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
// Empty string defaults to ProfileOffline. Unknown values are rejected with a coded GuardError.
func ParseDeploymentProfile(raw string) (DeploymentProfile, error) {
	norm := strings.ToLower(strings.TrimSpace(raw))
	if p, ok := profileAliases[norm]; ok {
		return p, nil
	}
	return "", NewCodedError(
		"INVALID_DEPLOYMENT_PROFILE",
		fmt.Sprintf("Invalid deployment profile %q: expected 'offline' (single-player local, default) or 'online' (multiplayer with server).", raw),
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

// ProfileGuidance returns a fresh copy of the domain specification for p.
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

var (
	reOfflineDevEndpoint = regexp.MustCompile(`(?i)\b(?:https?|wss?)://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|(?:staging|dev|qa|preprod|sandbox)\.[a-z0-9.-]+|[a-z0-9.-]+\.(?:local|internal|lan))(?::\d+)?(?:/[^\s"'<>]*)?`)
	reOnlineCleartextURL = regexp.MustCompile(`(?i)\b(?:http|ws)://([a-z0-9.-]+)(?::\d+)?(?:/[^\s"'<>]*)?`)
	reOnlineInsecureTLS  = regexp.MustCompile(`(?i)(?:InsecureSkipVerify\s*[:=]\s*true|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['"]?0['"]?|rejectUnauthorized\s*:\s*false|ServerCertificateValidationCallback\s*(?:\+?=)\s*[^;\r\n]*=>\s*true|ValidateCertificate\s*\([^)]*\)\s*=>\s*true|usesCleartextTraffic\s*=\s*["']?true["']?|CURLOPT_SSL_VERIFYPEER\s*,\s*0|TLSOptions\.client_unsafe\s*\(|verify\s*=\s*False\b)`)
	reOnlineAdminKey     = regexp.MustCompile(`(?i)\b(?:service[_-]?role[_-]?key|supabase[_-]?service[_-]?role|admin[_-]?api[_-]?key|admin[_-]?secret|server[_-]?secret|master[_-]?key|jwt[_-]?secret|database[_-]?url|redis[_-]?url)\b["']?\s*[:=]\s*["'][^"'\r\n]{4,}["']|\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s"'<>]+`)

	profileTextExts = map[string]bool{
		".cs": true, ".cpp": true, ".c": true, ".h": true, ".hpp": true,
		".py": true, ".lua": true, ".ini": true, ".cfg": true, ".json": true,
		".yaml": true, ".yml": true, ".xml": true, ".txt": true, ".config": true,
		".ts": true, ".js": true, ".mjs": true, ".cjs": true, ".gd": true, ".gml": true,
		".manifest": true, ".properties": true,
	}

	benignCleartextHosts = map[string]bool{
		"localhost":           true,
		"127.0.0.1":           true,
		"0.0.0.0":             true,
		"www.w3.org":          true,
		"w3.org":              true,
		"schemas.microsoft.com": true,
		"schemas.android.com": true,
		"schemas.openxmlformats.org": true,
		"ns.adobe.com":        true,
		"purl.org":            true,
		"xml.org":             true,
		"example.com":         true,
		"www.example.com":     true,
		"unity3d.com":         true,
		"docs.unity3d.com":    true,
		"unrealengine.com":    true,
		"godotengine.org":     true,
	}
)

func isBenignCleartextHost(host string) bool {
	h := strings.ToLower(strings.TrimSpace(host))
	if benignCleartextHosts[h] {
		return true
	}
	return strings.HasSuffix(h, ".w3.org") || strings.HasSuffix(h, ".example.com") || strings.HasSuffix(h, ".invalid")
}

func isProfileScanFile(fp string) bool {
	ext := strings.ToLower(filepath.Ext(fp))
	if profileTextExts[ext] {
		return true
	}
	base := strings.ToLower(filepath.Base(fp))
	return IsEnvLeakName(base) || base == "androidmanifest.xml" || base == "project.godot"
}

// ScanProfileFindings evaluates DeploymentProfile-specific rules over the given source roots
// and optional packaged build directory. Values are never echoed; only file, line, rule, and safe host hints.
func ScanProfileFindings(profile DeploymentProfile, projectRoot string, sourceRoots []string, buildDir string, skipDirs map[string]bool) ([]Finding, error) {
	var devEndpoints []map[string]any
	var cleartextHits []map[string]any
	var insecureTLSHits []map[string]any
	var authorityHits []map[string]any

	scanTree := func(baseRoot, scopeLabel string, roots []string, skip map[string]bool) error {
		for _, r := range roots {
			fi, err := os.Stat(r)
			if err != nil || !fi.IsDir() {
				continue
			}
			files, err := WalkFiles(r, skip)
			if err != nil {
				return err
			}
			for _, fp := range files {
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
					continue
				}
				st, err := os.Stat(fp)
				if err != nil || !st.Mode().IsRegular() || st.Size() > 2_000_000 {
					continue
				}
				raw, err := os.ReadFile(fp)
				if err != nil {
					continue
				}
				text, _ := DecodeConfig(raw)
				lines := strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n")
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
						if len(m) >= 2 && !isBenignCleartextHost(m[1]) {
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
