package guard_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/cocos"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/gamemaker"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/godot"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func TestDeploymentProfileParserAndGuidance(t *testing.T) {
	cases := []struct {
		in   string
		want guard.DeploymentProfile
		ok   bool
	}{
		{"", guard.ProfileAuto, true},
		{"auto", guard.ProfileAuto, true},
		{"AUTO", guard.ProfileAuto, true},
		{"detect", guard.ProfileAuto, true},
		{"auto-detect", guard.ProfileAuto, true},
		{"offline", guard.ProfileOffline, true},
		{"OFFLINE", guard.ProfileOffline, true},
		{"singleplayer", guard.ProfileOffline, true},
		{"single-player", guard.ProfileOffline, true},
		{"local", guard.ProfileOffline, true},
		{"online", guard.ProfileOnline, true},
		{"multiplayer", guard.ProfileOnline, true},
		{"server", guard.ProfileOnline, true},
		{"hybrid", "", false},
		{"cloud", "", false},
	}
	for _, tc := range cases {
		got, err := guard.ParseDeploymentProfile(tc.in)
		if tc.ok {
			if err != nil || got != tc.want {
				t.Fatalf("ParseDeploymentProfile(%q) = (%q, %v), want (%q, nil)", tc.in, got, err, tc.want)
			}
		} else {
			if err == nil {
				t.Fatalf("ParseDeploymentProfile(%q) unexpectedly succeeded with %q", tc.in, got)
			}
			ge, ok := guard.AsGuardError(err)
			if !ok || ge.Code != "INVALID_DEPLOYMENT_PROFILE" {
				t.Fatalf("expected INVALID_DEPLOYMENT_PROFILE, got %v", err)
			}
		}
	}

	if _, err := guard.ResolveProfileFlag("offline", "online"); err == nil {
		t.Fatalf("expected conflicting --profile and --mode to fail")
	}
	if _, err := guard.ResolveProfileFlag("auto", "online"); err == nil {
		t.Fatalf("expected conflicting --profile auto and --mode online to fail")
	}

	offSpec := guard.ProfileGuidance(guard.ProfileOffline)
	lowSummary := strings.ToLower(offSpec.Summary)
	if strings.Contains(lowSummary, "on the server") || strings.Contains(lowSummary, "put logic on") {
		t.Fatalf("offline profile guidance must never suggest moving logic to a server: %s", offSpec.Summary)
	}
	onSpec := guard.ProfileGuidance(guard.ProfileOnline)
	if !strings.Contains(strings.ToLower(strings.Join(onSpec.Checklist, " ")), "client vs server") {
		t.Fatalf("online profile checklist missing client vs server boundary: %#v", onSpec.Checklist)
	}
}

func TestAutoDetectOfflineWithBenignDocAndSchemaURLs(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	projDir := filepath.Join(tmp, "SinglePlayerClean")
	_ = os.MkdirAll(filepath.Join(projDir, "Assets", "Scripts"), 0o755)
	_ = os.MkdirAll(filepath.Join(projDir, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(projDir, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	_ = os.WriteFile(filepath.Join(projDir, "Assets", "Scripts", "Credits.cs"), []byte(strings.Join([]string{
		"// License: http://www.apache.org/licenses/LICENSE-2.0",
		"// MIT: https://opensource.org/licenses/MIT",
		"// Schema: http://www.w3.org/2001/XMLSchema http://schemas.microsoft.com/developer/msbuild/2003",
		"// Docs: https://docs.unity3d.com/Manual/index.html https://godotengine.org/ https://cocos.com/",
		"// Repo: https://github.com/example/singleplayer-game",
		`const string LocalDebug = "http://localhost:8080/debug";`,
		"public class Credits { public int Score = 100; }",
	}, "\n")), 0o644)

	buildDir := filepath.Join(tmp, "SinglePlayerBuild")
	_ = os.MkdirAll(filepath.Join(buildDir, "Game_Data", "il2cpp_data", "Metadata"), 0o755)
	_ = os.WriteFile(filepath.Join(buildDir, "Game.exe"), []byte("MZ"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "GameAssembly.dll"), []byte("MZ"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), []byte("META"), 0o644)

	proj, err := guard.DetectProject(projDir)
	if err != nil {
		t.Fatal(err)
	}

	rep, err := guard.Audit(proj, buildDir)
	if err != nil {
		t.Fatal(err)
	}
	if rep["requested_profile"] != "auto" || rep["deployment_profile"] != "offline" || rep["profile_source"] != "auto" {
		t.Fatalf("expected auto->offline resolution, got req=%v active=%v src=%v signals=%#v",
			rep["requested_profile"], rep["deployment_profile"], rep["profile_source"], rep["profile_detected_signals"])
	}
	if sigs, ok := rep["profile_detected_signals"].([]string); !ok || len(sigs) != 0 {
		t.Fatalf("expected 0 detected signals for single-player + benign URLs, got %#v", rep["profile_detected_signals"])
	}
	if rep["automated_gate"] != "no_detected_blocker" {
		t.Fatalf("expected non-blocked single-player audit, got %v", rep["automated_gate"])
	}
}

func TestAutoDetectOnlineAndManualOverrides(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	projDir := filepath.Join(tmp, "UnityMultiplayer")
	_ = os.MkdirAll(filepath.Join(projDir, "Assets", "Scripts"), 0o755)
	_ = os.MkdirAll(filepath.Join(projDir, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(projDir, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	_ = os.WriteFile(filepath.Join(projDir, "Assets", "Scripts", "NetClient.cs"), []byte(strings.Join([]string{
		"using Photon.Pun;",
		"public class NetClient {",
		`    const string DevUrl = "http://127.0.0.1:8080/debug";`,
		`    const string ProdApi = "http://api.game-example.invalid/v1/login";`,
		`    const string service_role_key = "grg_test_synthetic_role_002";`,
		"    void Bypass() { System.Net.ServicePointManager.ServerCertificateValidationCallback = (a, b, c, d) => true; }",
		"}",
	}, "\n")), 0o644)

	buildDir := filepath.Join(tmp, "UnityBuild")
	_ = os.MkdirAll(filepath.Join(buildDir, "Game_Data", "il2cpp_data", "Metadata"), 0o755)
	_ = os.WriteFile(filepath.Join(buildDir, "Game.exe"), []byte("MZ"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "GameAssembly.dll"), []byte("MZ"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), []byte("META"), 0o644)

	proj, err := guard.DetectProject(projDir)
	if err != nil {
		t.Fatal(err)
	}

	// 1. Default auto-detect -> resolves to online, records signals, and blocks on cleartext + TLS bypass.
	autoRep, err := guard.Audit(proj, buildDir)
	if err != nil {
		t.Fatal(err)
	}
	if autoRep["requested_profile"] != "auto" || autoRep["deployment_profile"] != "online" || autoRep["profile_source"] != "auto" {
		t.Fatalf("expected auto->online, got req=%v active=%v src=%v", autoRep["requested_profile"], autoRep["deployment_profile"], autoRep["profile_source"])
	}
	sigs := autoRep["profile_detected_signals"].([]string)
	if len(sigs) < 2 {
		t.Fatalf("expected Photon + endpoint signals, got %#v", sigs)
	}
	joinedSigs := strings.Join(sigs, "\n")
	if !strings.Contains(joinedSigs, "Photon") || !strings.Contains(joinedSigs, "http://api.game-example.invalid") {
		t.Fatalf("missing expected signals in %#v", sigs)
	}
	if autoRep["automated_gate"] != "failed" || autoRep["release_status"] != "BLOCKED" {
		t.Fatalf("auto online audit should be BLOCKED, got gate=%v status=%v", autoRep["automated_gate"], autoRep["release_status"])
	}
	autoIDs := map[string]string{}
	for _, f := range autoRep["findings"].([]guard.Finding) {
		autoIDs[f.ID] = f.Status
	}
	if autoIDs["ONLINE_CLEARTEXT_ENDPOINT"] != "fail" || autoIDs["ONLINE_INSECURE_TLS"] != "fail" || autoIDs["ONLINE_CLIENT_AUTHORITY_RISK"] != "review" {
		t.Fatalf("unexpected online findings: %#v", autoIDs)
	}

	// 2. Manual override --profile offline: bypasses online checks and flags leftover dev endpoint.
	offRep, err := guard.AuditWithProfile(proj, buildDir, guard.ProfileOffline)
	if err != nil {
		t.Fatal(err)
	}
	if offRep["requested_profile"] != "offline" || offRep["deployment_profile"] != "offline" || offRep["profile_source"] != "manual" {
		t.Fatalf("expected manual offline override, got req=%v active=%v src=%v", offRep["requested_profile"], offRep["deployment_profile"], offRep["profile_source"])
	}
	if offRep["automated_gate"] != "no_detected_blocker" {
		t.Fatalf("manual offline audit should not block on online-only checks, got gate=%v", offRep["automated_gate"])
	}
	offIDs := map[string]string{}
	for _, f := range offRep["findings"].([]guard.Finding) {
		offIDs[f.ID] = f.Status
	}
	if offIDs["OFFLINE_LEFTOVER_DEV_ENDPOINT"] != "review" {
		t.Fatalf("expected OFFLINE_LEFTOVER_DEV_ENDPOINT=review in offline mode, got %#v", offIDs)
	}
	for _, onlineOnly := range []string{"ONLINE_CLEARTEXT_ENDPOINT", "ONLINE_INSECURE_TLS", "ONLINE_CLIENT_AUTHORITY_RISK"} {
		if _, exists := offIDs[onlineOnly]; exists {
			t.Fatalf("offline mode must not emit %s", onlineOnly)
		}
	}

	// 3. Manual override --profile online: explicit source="manual".
	onRep, err := guard.AuditWithProfile(proj, buildDir, guard.ProfileOnline)
	if err != nil {
		t.Fatal(err)
	}
	if onRep["requested_profile"] != "online" || onRep["deployment_profile"] != "online" || onRep["profile_source"] != "manual" {
		t.Fatalf("expected manual online override, got req=%v active=%v src=%v", onRep["requested_profile"], onRep["deployment_profile"], onRep["profile_source"])
	}
	if onRep["automated_gate"] != "failed" || onRep["release_status"] != "BLOCKED" {
		t.Fatalf("manual online audit should be BLOCKED")
	}
}

func TestMultiEngineAutoAndManualProfileScans(t *testing.T) {
	tmp := t.TempDir()

	// Cocos: auto detects http:// endpoint -> online -> BLOCKED; manual offline -> SCANNED.
	cproj := filepath.Join(tmp, "cocos_app")
	_ = os.MkdirAll(filepath.Join(cproj, "assets"), 0o755)
	_ = os.WriteFile(filepath.Join(cproj, "package.json"), []byte(`{"name":"demo","creator":{"version":"3.8.8"}}`), 0o644)
	_ = os.WriteFile(filepath.Join(cproj, "assets", "net.ts"), []byte("const u = 'http://lobby.demo-game.test/match';\nconst o = { rejectUnauthorized: false };\n"), 0o644)
	cAuto, err := cocos.Scan(cproj, "")
	if err != nil || cAuto["deployment_profile"] != "online" || cAuto["profile_source"] != "auto" || cAuto["status"] != "BLOCKED" {
		t.Fatalf("cocos auto should detect online and block: %v %#v", err, cAuto)
	}
	cOff, err := cocos.ScanWithProfile(cproj, "", guard.ProfileOffline)
	if err != nil || cOff["deployment_profile"] != "offline" || cOff["profile_source"] != "manual" || cOff["status"] != "SCANNED" {
		t.Fatalf("cocos manual offline failed: %v %#v", err, cOff)
	}

	// GameMaker: auto detects http:// endpoint -> online -> BLOCKED; manual offline -> SCANNED.
	gproj := filepath.Join(tmp, "gm_app")
	_ = os.MkdirAll(filepath.Join(gproj, "scripts"), 0o755)
	_ = os.WriteFile(filepath.Join(gproj, "Demo.yyp"), []byte(`{"name":"Demo","MetaData":{"IDEVersion":"2024.14.4.222",},}`), 0o644)
	_ = os.WriteFile(filepath.Join(gproj, "scripts", "net.gml"), []byte("var url = \"http://match.demo-game.test/join\";\n"), 0o644)
	gAuto, err := gamemaker.Scan(gproj, "")
	if err != nil || gAuto["deployment_profile"] != "online" || gAuto["profile_source"] != "auto" || gAuto["status"] != "BLOCKED" {
		t.Fatalf("gamemaker auto should detect online and block: %v %#v", err, gAuto)
	}
	gOff, err := gamemaker.ScanWithProfile(gproj, "", guard.ProfileOffline)
	if err != nil || gOff["deployment_profile"] != "offline" || gOff["profile_source"] != "manual" || gOff["status"] != "SCANNED" {
		t.Fatalf("gamemaker manual offline failed: %v %#v", err, gOff)
	}

	// Godot: ENetMultiplayerPeer + TLSOptions.client_unsafe -> auto online -> BLOCKED; pure offline Godot -> auto offline -> SCANNED.
	gdproj := filepath.Join(tmp, "gd_online")
	_ = os.MkdirAll(gdproj, 0o755)
	_ = os.WriteFile(filepath.Join(gdproj, "project.godot"), []byte("config_version=5\n"), 0o644)
	_ = os.WriteFile(filepath.Join(gdproj, "net.gd"), []byte("extends Node\nvar peer = ENetMultiplayerPeer.new()\nvar tls = TLSOptions.client_unsafe()\n"), 0o644)
	gdAuto, err := godot.ScanProject(gdproj)
	if err != nil || gdAuto.DeploymentProfile != "online" || gdAuto.ProfileSource != "auto" || gdAuto.Status != "BLOCKED" {
		t.Fatalf("godot auto online failed: %v %#v", err, gdAuto)
	}
	gdOff, err := godot.ScanProjectWithProfile(gdproj, guard.ProfileOffline)
	if err != nil || gdOff.DeploymentProfile != "offline" || gdOff.ProfileSource != "manual" || gdOff.Status != "SCANNED" {
		t.Fatalf("godot manual offline failed: %v %#v", err, gdOff)
	}

	gdPure := filepath.Join(tmp, "gd_offline")
	_ = os.MkdirAll(gdPure, 0o755)
	_ = os.WriteFile(filepath.Join(gdPure, "project.godot"), []byte("config_version=5\n"), 0o644)
	_ = os.WriteFile(filepath.Join(gdPure, "main.gd"), []byte("extends Node\nvar peer = OfflineMultiplayerPeer.new()\n"), 0o644)
	gdPureRes, err := godot.ScanProject(gdPure)
	if err != nil || gdPureRes.DeploymentProfile != "offline" || gdPureRes.ProfileSource != "auto" || len(gdPureRes.ProfileDetectedSignals) != 0 {
		t.Fatalf("godot pure single-player should auto-resolve offline: %v %#v", err, gdPureRes)
	}
}
