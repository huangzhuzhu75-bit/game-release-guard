// Package advanced implements opt-in P3 protection inspection tools:
// client security triage, Unity PE/metadata inspection, SHA-256 release
// integrity verification, and Unreal Engine 5.x CryptoKeys/container policy.
package advanced

import (
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

var (
	secSkip = map[string]bool{
		".git": true, guard.StateDir: true, "Library": true, "Temp": true, "Logs": true,
		"obj": true, "Obj": true, "Intermediate": true, "Saved": true, "Binaries": true,
		"node_modules": true, "Builds": true, "build": true, "dist": true, "__pycache__": true,
	}
	secTextExts = map[string]bool{
		".c": true, ".cc": true, ".cfg": true, ".cjs": true, ".config": true,
		".cpp": true, ".cs": true, ".env": true, ".gd": true, ".gdshader": true,
		".gml": true, ".h": true, ".hpp": true, ".ini": true, ".js": true,
		".json": true, ".jsx": true, ".lua": true, ".mjs": true, ".py": true,
		".shader": true, ".toml": true, ".ts": true, ".tsx": true, ".txt": true,
		".xml": true, ".yaml": true, ".yml": true,
	}
	reEconomy    = regexp.MustCompile(`(?i)\b(?:coins?|currency|wallet|balance|inventory|rewards?|trade|winner|score|rank|loot|damage)\w*\b`)
	reEconWrite  = regexp.MustCompile(`(?i)\b(?:coins?|currency|wallet|balance|inventory|rewards?|trade|winner|score|rank|loot|damage)\w*\b[^\n]{0,80}(?:\+=|-=|=[^=]|\.Add\(|\.Remove\()`)
	reServerHint = regexp.MustCompile(`\b(?:IsServer|HasAuthority|WithValidation|RequireOwnership|_Validate)\b|\[Server\]`)
	reDevHint    = regexp.MustCompile(`UNITY_EDITOR|DEVELOPMENT_BUILD|UE_BUILD_SHIPPING|WITH_EDITOR`)
	reRNG        = regexp.MustCompile(`\b(?:Random\.(?:Range|Next|value)|FMath::Rand\w*)\b`)

	secRules = []struct {
		id      string
		re      *regexp.Regexp
		problem string
		remedy  string
	}{
		{
			"HARDCODED_SECRET",
			regexp.MustCompile(`(?i)\b(?:api[_-]?key|client[_-]?secret|password|access[_-]?token|private[_-]?key)\b["']?\s*[:=]\s*["'][^"'\r\n]{8,}["']`),
			"Potential literal credential in client code/config.",
			"Confirm privately. Move privileged secrets to a server/secret store; revoke exposed credentials through the owner's approved process, never rotate automatically.",
		},
		{
			"PRIVATE_KEY_MATERIAL",
			regexp.MustCompile(`-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----`),
			"Private-key material marker in project text.",
			"Keep production private keys out of the client and depot; do not copy values into chat/reports.",
		},
		{
			"CLIENT_ECONOMY_WRITE",
			reEconWrite,
			"Potential client-side mutation of a valuable result.",
			"Trace the authoritative server path. Server should validate ownership, balance, prices, limits, replay/idempotency and atomic settlement.",
		},
		{
			"LOCAL_CRITICAL_SAVE",
			regexp.MustCompile(`(?i)PlayerPrefs\.Set(?:Int|Float|String)\s*\(\s*["'][^"']*(?:coins?|currency|wallet|balance|inventory|rewards?|trade|winner|score|rank|loot|damage)`),
			"Important-looking game data stored in editable client preferences.",
			"Multiplayer economy/permissions must be checked against authoritative server state.",
		},
		{
			"CLIENT_PRIVILEGE",
			regexp.MustCompile(`(?i)\b(?:isAdmin|adminRole|userRole|permissionLevel)\b\s*(?:=|\+=)|(?:role|permission)\s*=\s*["']admin["']`),
			"Client-side permission/role assignment candidate.",
			"Server must derive permissions from the authenticated session.",
		},
		{
			"NETWORK_MUTATION",
			regexp.MustCompile(`\b(?:ServerRpc|RequireOwnership|WithValidation)\b|UFUNCTION\s*\([^\n]*\bServer\b|\b(?:Request|Submit|Send)(?:Trade|Reward|Result|Purchase)\b`),
			"Network entry point or authority annotation needs semantic review.",
			"Inspect the matching server handler for identity, ownership, ranges, rate/replay checks and transaction consistency.",
		},
		{
			"UNTRUSTED_DESERIALIZATION",
			regexp.MustCompile(`\bBinaryFormatter\b|TypeNameHandling\s*=\s*TypeNameHandling\.(?:All|Auto|Objects)`),
			"Deserialization mode can be risky with untrusted save/network data.",
			"Prefer explicit bounded schemas and permitted types.",
		},
		{
			"TLS_VALIDATION_BYPASS",
			regexp.MustCompile(`ServerCertificateValidationCallback[^\n]*(?:=>\s*true|return\s+true)|ValidateCertificate[^\n]*=>\s*true`),
			"Possible certificate-validation bypass.",
			"Restore normal certificate checks for release.",
		},
		{
			"RELEASE_DEBUG_ENTRY",
			regexp.MustCompile(`(?i)\b(?:DebugMenu|GodMode|SkipLevel|CheatConsole|EnableCheats)\b|UFUNCTION\s*\([^\n]*\bExec\b`),
			"Potential development/cheat entry point.",
			"Verify compile-time guards and the actual Shipping/non-development build.",
		},
	}
)

func makeFinding(id, layer, status, detail string, ev any) map[string]any {
	if ev == nil {
		ev = []any{}
	}
	return map[string]any{
		"id":       id,
		"layer":    layer,
		"status":   status,
		"detail":   detail,
		"evidence": ev,
	}
}

func makeResult(engine, version string, findings []map[string]any) map[string]any {
	failed := false
	for _, f := range findings {
		if f["status"] == "FAIL" {
			failed = true
			break
		}
	}
	rel := "REQUIRES_MANUAL_REVIEW"
	if failed {
		rel = "BLOCKED"
	}
	return map[string]any{
		"schema":         1,
		"tool_version":   guard.Version,
		"created_utc":    guard.UTCNow(),
		"engine":         engine,
		"engine_version": version,
		"release_status": rel,
		"findings":       findings,
	}
}

// SecurityInspect performs read-only location-only client security triage without writing report files.
func SecurityInspect(p *guard.Project) (map[string]any, error) {
	paths, err := guard.WalkFiles(p.Root, secSkip)
	if err != nil {
		return nil, err
	}
	var findings []map[string]any
	var skipped []map[string]any
	scanned := 0
	secretHits := 0
	envFiles := 0
	for _, fp := range paths {
		ext := strings.ToLower(filepath.Ext(fp))
		base := filepath.Base(fp)
		baseLow := strings.ToLower(base)
		isEnv := guard.IsEnvLeakName(baseLow)
		if !secTextExts[ext] && !isEnv {
			continue
		}
		if isEnv {
			envFiles++
		}
		rel, _ := filepath.Rel(p.Root, fp)
		rel = filepath.ToSlash(rel)
		st, err := os.Stat(fp)
		if err != nil {
			return nil, err
		}
		if st.Size() > 2*1024*1024 {
			skipped = append(skipped, map[string]any{"path": rel, "reason": "text file exceeds 2 MiB review limit"})
			continue
		}
		raw, err := os.ReadFile(fp)
		if err != nil {
			return nil, err
		}
		text, _ := guard.DecodeConfig(raw)
		scanned++
		lines := strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n")
		authTok := reServerHint.MatchString(text)
		devTok := reDevHint.MatchString(text)
		for idx, line := range lines {
			ln := idx + 1
			matchedSecret := false
			for _, rule := range secRules {
				if rule.re.MatchString(line) {
					if rule.id == "HARDCODED_SECRET" || rule.id == "PRIVATE_KEY_MATERIAL" {
						matchedSecret = true
						secretHits++
					}
					findings = append(findings, makeFinding(rule.id, "configuration", "REVIEW", rule.problem+" "+rule.remedy, []map[string]any{
						{"path": rel, "line": ln, "authority_tokens_present_in_file": authTok, "development_guard_tokens_present_in_file": devTok},
					}))
				}
			}
			if !matchedSecret {
				if litLen, ent, ok := guard.FindHighEntropyLiteral(line); ok {
					secretHits++
					findings = append(findings, makeFinding("HIGH_ENTROPY_LITERAL", "configuration", "REVIEW",
						"High-entropy string literal candidate in client text (value redacted). Confirm whether this is a secret/token, public identifier, or fixture; move privileged secrets off the client.",
						[]map[string]any{{
							"path":                                     rel,
							"line":                                     ln,
							"length":                                   litLen,
							"entropy":                                  ent,
							"authority_tokens_present_in_file":         authTok,
							"development_guard_tokens_present_in_file": devTok,
						}}))
				}
			}
			if reRNG.MatchString(line) {
				lo := idx - 3
				if lo < 0 {
					lo = 0
				}
				hi := idx + 3
				if hi > len(lines) {
					hi = len(lines)
				}
				if reEconomy.MatchString(strings.Join(lines[lo:hi], "\n")) {
					findings = append(findings, makeFinding("LOCAL_REWARD_RANDOMNESS", "configuration", "REVIEW",
						"Local RNG near valuable outcomes. Multiplayer reward outcomes must be generated/validated by the server.",
						[]map[string]any{{"path": rel, "line": ln, "authority_tokens_present_in_file": authTok, "development_guard_tokens_present_in_file": devTok}}))
				}
			}
			if len(findings) >= 2000 {
				skipped = append(skipped, map[string]any{"path": rel, "reason": "finding limit reached; narrow the review scope"})
				break
			}
		}
		if len(findings) >= 2000 {
			break
		}
	}
	findings = append(findings, makeFinding("SERVER_AUTHORITY", "runtime", "NOT_VERIFIED",
		"Text matches do not establish that server checks are missing or correct. Review handlers against an authorized test server.", nil))
	covStatus := "NOT_VERIFIED"
	if len(skipped) > 0 {
		covStatus = "REVIEW"
	}
	findings = append(findings, makeFinding("SCAN_COVERAGE", "configuration", covStatus,
		"Heuristic text triage only; comments/examples may match. Negative results are not a security PASS.", skipped))

	excl := make([]string, 0, len(secSkip))
	for k := range secSkip {
		excl = append(excl, k)
	}
	sort.Strings(excl)
	out := makeResult(p.Engine, p.Version, findings)
	out["scanned_text_files"] = scanned
	out["excluded_directory_names"] = excl
	out["recon_exposure"] = guard.NewReconExposure(
		scanned, false, "source_triage_only", 0, envFiles, secretHits, "not_assessed",
		"Static text triage counts only; high-entropy and regex hits require manual confirmation and do not prove exploitability or safety.",
	)
	out["output"] = "Conversation/stdout only; no report file written."
	return out, nil
}
