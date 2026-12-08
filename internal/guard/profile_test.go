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
		{"", guard.ProfileOffline, true},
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

func TestAuditOfflineVsOnlineDifferentiation(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	projDir := filepath.Join(tmp, "UnitySample")
	_ = os.MkdirAll(filepath.Join(projDir, "Assets", "Scripts"), 0o755)
	_ = os.MkdirAll(filepath.Join(projDir, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(projDir, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	_ = os.WriteFile(filepath.Join(projDir, "Assets", "Scripts", "NetClient.cs"), []byte(strings.Join([]string{
		"public class NetClient {",
		`    const string DevUrl = "http://127.0.0.1:8080/debug";`,
		`    const string ProdApi = "http://api.example-game-net.test/v1/login";`,
		`    const string AdminKey = "grg_test_synthetic_token_001";`,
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

	// 1. Offline mode (default): no online blockers, flags leftover localhost dev endpoint as review.
	offRep, err := guard.AuditWithProfile(proj, buildDir, guard.ProfileOffline)
	if err != nil {
		t.Fatal(err)
	}
	if offRep["deployment_profile"] != "offline" {
		t.Fatalf("expected deployment_profile=offline, got %v", offRep["deployment_profile"])
	}
	if offRep["automated_gate"] != "no_detected_blocker" {
		t.Fatalf("offline audit should not block on online-only checks, got gate=%v findings=%#v", offRep["automated_gate"], offRep["findings"])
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

	// 2. Online mode: catches cleartext endpoint (BLOCK/fail), insecure TLS (BLOCK/fail), and client authority risk (REVIEW).
	onRep, err := guard.AuditWithProfile(proj, buildDir, guard.ProfileOnline)
	if err != nil {
		t.Fatal(err)
	}
	if onRep["deployment_profile"] != "online" {
		t.Fatalf("expected deployment_profile=online, got %v", onRep["deployment_profile"])
	}
	if onRep["automated_gate"] != "failed" || onRep["release_status"] != "BLOCKED" {
		t.Fatalf("online audit should be BLOCKED, got gate=%v status=%v", onRep["automated_gate"], onRep["release_status"])
	}
	onIDs := map[string]string{}
	for _, f := range onRep["findings"].([]guard.Finding) {
		onIDs[f.ID] = f.Status
	}
	if onIDs["ONLINE_CLEARTEXT_ENDPOINT"] != "fail" {
		t.Fatalf("expected ONLINE_CLEARTEXT_ENDPOINT=fail, got %#v", onIDs)
	}
	if onIDs["ONLINE_INSECURE_TLS"] != "fail" {
		t.Fatalf("expected ONLINE_INSECURE_TLS=fail, got %#v", onIDs)
	}
	if onIDs["ONLINE_CLIENT_AUTHORITY_RISK"] != "review" {
		t.Fatalf("expected ONLINE_CLIENT_AUTHORITY_RISK=review, got %#v", onIDs)
	}
	if _, exists := onIDs["OFFLINE_LEFTOVER_DEV_ENDPOINT"]; exists {
		t.Fatalf("online mode should not emit OFFLINE_LEFTOVER_DEV_ENDPOINT")
	}
}

func TestMultiEngineProfileScans(t *testing.T) {
	tmp := t.TempDir()

	// Cocos
	cproj := filepath.Join(tmp, "cocos_app")
	_ = os.MkdirAll(filepath.Join(cproj, "assets"), 0o755)
	_ = os.WriteFile(filepath.Join(cproj, "package.json"), []byte(`{"name":"demo","creator":{"version":"3.8.8"}}`), 0o644)
	_ = os.WriteFile(filepath.Join(cproj, "assets", "net.ts"), []byte("const u = 'http://lobby.demo-game.test/match';\nconst o = { rejectUnauthorized: false };\n"), 0o644)
	cOff, err := cocos.ScanWithProfile(cproj, "", guard.ProfileOffline)
	if err != nil || cOff["deployment_profile"] != "offline" || cOff["status"] != "SCANNED" {
		t.Fatalf("cocos offline failed: %v %#v", err, cOff)
	}
	cOn, err := cocos.ScanWithProfile(cproj, "", guard.ProfileOnline)
	if err != nil || cOn["deployment_profile"] != "online" || cOn["status"] != "BLOCKED" {
		t.Fatalf("cocos online should block on cleartext+TLS bypass: %v %#v", err, cOn)
	}

	// GameMaker
	gproj := filepath.Join(tmp, "gm_app")
	_ = os.MkdirAll(filepath.Join(gproj, "scripts"), 0o755)
	_ = os.WriteFile(filepath.Join(gproj, "Demo.yyp"), []byte(`{"name":"Demo","MetaData":{"IDEVersion":"2024.14.4.222",},}`), 0o644)
	_ = os.WriteFile(filepath.Join(gproj, "scripts", "net.gml"), []byte("var url = \"http://match.demo-game.test/join\";\n"), 0o644)
	gOff, err := gamemaker.ScanWithProfile(gproj, "", guard.ProfileOffline)
	if err != nil || gOff["deployment_profile"] != "offline" || gOff["status"] != "SCANNED" {
		t.Fatalf("gamemaker offline failed: %v %#v", err, gOff)
	}
	gOn, err := gamemaker.ScanWithProfile(gproj, "", guard.ProfileOnline)
	if err != nil || gOn["deployment_profile"] != "online" || gOn["status"] != "BLOCKED" {
		t.Fatalf("gamemaker online should block on cleartext URL: %v %#v", err, gOn)
	}

	// Godot
	gdproj := filepath.Join(tmp, "gd_app")
	_ = os.MkdirAll(gdproj, 0o755)
	_ = os.WriteFile(filepath.Join(gdproj, "project.godot"), []byte("config_version=5\n"), 0o644)
	_ = os.WriteFile(filepath.Join(gdproj, "net.gd"), []byte("extends Node\nvar tls = TLSOptions.client_unsafe()\n"), 0o644)
	gdOff, err := godot.ScanProjectWithProfile(gdproj, guard.ProfileOffline)
	if err != nil || gdOff.DeploymentProfile != "offline" || gdOff.Status != "SCANNED" {
		t.Fatalf("godot offline failed: %v %#v", err, gdOff)
	}
	gdOn, err := godot.ScanProjectWithProfile(gdproj, guard.ProfileOnline)
	if err != nil || gdOn.DeploymentProfile != "online" || gdOn.Status != "BLOCKED" {
		t.Fatalf("godot online should block on TLSOptions.client_unsafe: %v %#v", err, gdOn)
	}
}
