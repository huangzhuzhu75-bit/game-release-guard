package guard_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func TestDemoCheckInitCleanUnexpectedMissingGlobsAndStrictHash(t *testing.T) {
	tmp := t.TempDir()
	demoDir := filepath.Join(tmp, "DemoBuild")
	if err := os.MkdirAll(filepath.Join(demoDir, "Data", "Audio"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(demoDir, "Config"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(demoDir, "Game.exe"), []byte("MZ-DEMO-BIN"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(demoDir, "Data", "Level01_Tutorial.unity"), []byte("scene-01"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(demoDir, "Data", "Audio", "bgm.ogg"), []byte("ogg-data"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(demoDir, "Config", "user.ini"), []byte("volume=0.8\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// Disjointness: allowlist cannot be written inside the Demo build directory.
	if _, err := guard.InitDemoAllowlist(demoDir, filepath.Join(demoDir, "allowlist.json")); err == nil {
		t.Fatalf("expected InitDemoAllowlist to reject output path inside Demo build directory")
	}

	allowPath := filepath.Join(tmp, "demo-allowlist.json")
	initRes, err := guard.InitDemoAllowlist(demoDir, allowPath)
	if err != nil {
		t.Fatalf("InitDemoAllowlist failed: %v", err)
	}
	if initRes.Status != "INITIALIZED" || initRes.FileCount != 4 || initRes.Allowlist.Mode != "demo-scope" {
		t.Fatalf("unexpected initRes: %#v", initRes)
	}

	// 1. Clean Demo -> CLEAN (0 blocking)
	cleanRes, err := guard.DemoCheck(demoDir, allowPath, false)
	if err != nil {
		t.Fatalf("clean DemoCheck failed: %v", err)
	}
	if cleanRes.Status != "CLEAN" || cleanRes.Blocking != 0 || cleanRes.UnexpectedCount != 0 || cleanRes.MissingCount != 0 {
		t.Fatalf("expected CLEAN DemoCheck, got %#v", cleanRes)
	}

	// 2. Drop unreleased full-game files -> BLOCKED (DEMO_SCOPE_UNEXPECTED_FILE)
	leak1 := filepath.Join(demoDir, "Data", "Level05_FinalBoss.unity")
	leak2 := filepath.Join(demoDir, "EndingCutscene.mp4")
	_ = os.WriteFile(leak1, []byte("secret-final-boss"), 0o644)
	_ = os.WriteFile(leak2, []byte("secret-ending"), 0o644)

	blockedRes, err := guard.DemoCheck(demoDir, allowPath, false)
	if err != nil {
		t.Fatalf("blocked DemoCheck failed: %v", err)
	}
	if blockedRes.Status != "BLOCKED" || blockedRes.UnexpectedCount != 2 || blockedRes.Blocking != 2 {
		t.Fatalf("expected BLOCKED with 2 unexpected files, got %#v", blockedRes)
	}
	if blockedRes.Findings[0].ID != "DEMO_SCOPE_UNEXPECTED_FILE" {
		t.Fatalf("expected DEMO_SCOPE_UNEXPECTED_FILE finding, got %#v", blockedRes.Findings)
	}
	_ = os.Remove(leak1)
	_ = os.Remove(leak2)

	// 3. Glob pattern allowlist PASS
	globAllow := filepath.Join(tmp, "glob-allowlist.json")
	rawGlob, _ := json.MarshalIndent(map[string]any{
		"schema":        1,
		"version":       guard.Version,
		"mode":          "demo-scope",
		"file_count":    2,
		"allowed_paths": []string{"Game.exe", "Data/Level01_Tutorial.unity"},
		"allowed_globs": []string{"Data/Audio/**/*.ogg", "Config/*.ini"},
		"mutable_paths": []string{},
		"sha256": map[string]string{
			"Game.exe":                   initRes.Allowlist.SHA256["Game.exe"],
			"Data/Level01_Tutorial.unity": initRes.Allowlist.SHA256["Data/Level01_Tutorial.unity"],
		},
	}, "", "  ")
	_ = os.WriteFile(globAllow, rawGlob, 0o644)
	_ = os.MkdirAll(filepath.Join(demoDir, "Data", "Audio", "Chapter1"), 0o755)
	_ = os.WriteFile(filepath.Join(demoDir, "Data", "Audio", "Chapter1", "intro.ogg"), []byte("intro"), 0o644)

	globRes, err := guard.DemoCheck(demoDir, globAllow, false)
	if err != nil {
		t.Fatalf("glob DemoCheck failed: %v", err)
	}
	if globRes.Status != "CLEAN" || globRes.UnexpectedCount != 0 {
		t.Fatalf("expected glob DemoCheck CLEAN, got %#v", globRes)
	}
	_ = os.RemoveAll(filepath.Join(demoDir, "Data", "Audio", "Chapter1"))

	// 4. --strict-hash with mutable_paths: mutable file modified -> CLEAN & explicitly listed in unchecked_mutable_paths
	strictAllow := filepath.Join(tmp, "strict-allowlist.json")
	strictDoc := *initRes.Allowlist
	strictDoc.MutablePaths = []string{"Config/user.ini"}
	if err := guard.WriteJSON(strictAllow, strictDoc); err != nil {
		t.Fatal(err)
	}
	_ = os.WriteFile(filepath.Join(demoDir, "Config", "user.ini"), []byte("volume=0.5\n"), 0o644)

	strictOk, err := guard.DemoCheck(demoDir, strictAllow, true)
	if err != nil {
		t.Fatalf("strict mutable DemoCheck failed: %v", err)
	}
	if strictOk.Status != "CLEAN" || strictOk.HashMismatchCount != 0 {
		t.Fatalf("expected strict DemoCheck CLEAN when only mutable_paths changed, got %#v", strictOk)
	}
	if len(strictOk.UncheckedMutablePaths) != 1 || strictOk.UncheckedMutablePaths[0] != "Config/user.ini" {
		t.Fatalf("expected Config/user.ini in unchecked_mutable_paths, got %#v", strictOk.UncheckedMutablePaths)
	}

	// Modify non-mutable file under --strict-hash -> BLOCKED (DEMO_SCOPE_HASH_MISMATCH)
	_ = os.WriteFile(filepath.Join(demoDir, "Game.exe"), []byte("MZ-TAMPERED"), 0o644)
	strictFail, err := guard.DemoCheck(demoDir, strictAllow, true)
	if err != nil {
		t.Fatalf("strict tamper DemoCheck failed: %v", err)
	}
	if strictFail.Status != "BLOCKED" || strictFail.HashMismatchCount != 1 || strictFail.Findings[0].ID != "DEMO_SCOPE_HASH_MISMATCH" {
		t.Fatalf("expected BLOCKED with DEMO_SCOPE_HASH_MISMATCH, got %#v", strictFail)
	}

	// 5. Missing required file -> WARN (DEMO_SCOPE_MISSING_FILE)
	_ = os.WriteFile(filepath.Join(demoDir, "Game.exe"), []byte("MZ-DEMO-BIN"), 0o644)
	_ = os.Remove(filepath.Join(demoDir, "Data", "Level01_Tutorial.unity"))
	missRes, err := guard.DemoCheck(demoDir, allowPath, false)
	if err != nil {
		t.Fatalf("missing DemoCheck failed: %v", err)
	}
	if missRes.Status != "WARN" || missRes.MissingCount != 1 || missRes.MissingFiles[0] != "Data/Level01_Tutorial.unity" {
		t.Fatalf("expected WARN with 1 missing file, got %#v", missRes)
	}
	if missRes.Findings[0].ID != "DEMO_SCOPE_MISSING_FILE" {
		t.Fatalf("expected DEMO_SCOPE_MISSING_FILE, got %#v", missRes.Findings)
	}
}

func TestDemoCheckRejectsDuplicatePathsAndDuplicateKeys(t *testing.T) {
	tmp := t.TempDir()
	demoDir := filepath.Join(tmp, "DemoBuild")
	_ = os.MkdirAll(demoDir, 0o755)
	_ = os.WriteFile(filepath.Join(demoDir, "Game.exe"), []byte("MZ"), 0o644)

	// Duplicate entry in allowed_paths
	dupArr := filepath.Join(tmp, "dup-arr.json")
	_ = os.WriteFile(dupArr, []byte(`{
  "schema": 1,
  "version": "0.8.8",
  "mode": "demo-scope",
  "allowed_paths": ["Game.exe", "Game.exe"],
  "allowed_globs": [],
  "mutable_paths": [],
  "sha256": {}
}`), 0o644)
	if _, err := guard.DemoCheck(demoDir, dupArr, false); err == nil || !strings.Contains(strings.ToLower(err.Error()), "duplicate") {
		t.Fatalf("expected duplicate path rejection, got: %v", err)
	}

	// Duplicate raw JSON key in sha256 object
	dupKey := filepath.Join(tmp, "dup-key.json")
	h := guard.DigestBytes([]byte("MZ"))
	_ = os.WriteFile(dupKey, []byte(`{
  "schema": 1,
  "version": "0.8.8",
  "mode": "demo-scope",
  "allowed_paths": ["Game.exe"],
  "allowed_globs": [],
  "mutable_paths": [],
  "sha256": {"Game.exe": "`+h+`", "Game.exe": "`+h+`"}
}`), 0o644)
	if _, err := guard.DemoCheck(demoDir, dupKey, true); err == nil || !strings.Contains(strings.ToLower(err.Error()), "duplicate") {
		t.Fatalf("expected duplicate JSON key rejection, got: %v", err)
	}
}
