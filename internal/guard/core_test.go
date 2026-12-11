package guard_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/backup"
	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func TestUnityApplyRollbackAndBackupRestore(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	projDir := filepath.Join(tmp, "UnityGame")
	_ = os.MkdirAll(filepath.Join(projDir, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(projDir, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(projDir, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	_ = os.WriteFile(filepath.Join(projDir, ".gitignore"), []byte("Library/\n"), 0o644)
	origIgnoreSha, _ := guard.FileDigest(filepath.Join(projDir, ".gitignore"))

	proj, err := guard.DetectProject(projDir)
	if err != nil || proj.Engine != "unity" || proj.Version != "6000.6.6f1" {
		t.Fatalf("DetectProject failed: proj=%#v err=%v", proj, err)
	}

	// Backup -> verify -> restore to new dir
	bkp, err := backup.Create(proj, filepath.Join(tmp, "bkps"))
	if err != nil {
		t.Fatal(err)
	}
	bkpPath := bkp["backup_path"].(string)
	if _, err := backup.Verify(bkpPath); err != nil {
		t.Fatalf("backup.Verify failed: %v", err)
	}
	restoredDir := filepath.Join(tmp, "UnityGame_Restored")
	if _, err := backup.Restore(bkpPath, restoredDir); err != nil {
		t.Fatalf("backup.Restore failed: %v", err)
	}
	// Restore into existing dir must fail
	if _, err := backup.Restore(bkpPath, restoredDir); err == nil {
		t.Fatalf("expected restore into existing directory to fail")
	}

	// Plan -> Apply -> verify embedded adapter -> Rollback -> verify exact .gitignore SHA-256 restored
	rProj, err := guard.DetectProject(restoredDir)
	if err != nil {
		t.Fatal(err)
	}
	changes, err := guard.Plan(rProj, false)
	if err != nil || len(changes) != 3 {
		t.Fatalf("expected 3 planned changes, got %d err=%v", len(changes), err)
	}
	if _, err := guard.Apply(rProj, changes); err != nil {
		t.Fatalf("Apply failed: %v", err)
	}
	csBytes, err := os.ReadFile(filepath.Join(restoredDir, filepath.FromSlash(guard.UnityAdapterCS)))
	if err != nil || !strings.Contains(string(csBytes), "SteamReleaseGuard.Editor") {
		t.Fatalf("embedded Unity adapter not installed cleanly: err=%v", err)
	}
	if _, err := guard.Rollback(rProj); err != nil {
		t.Fatalf("Rollback failed: %v", err)
	}
	if _, err := os.Stat(filepath.Join(restoredDir, filepath.FromSlash(guard.UnityAdapterCS))); !os.IsNotExist(err) {
		t.Fatalf("adapter file should be removed by rollback")
	}
	afterIgnoreSha, _ := guard.FileDigest(filepath.Join(restoredDir, ".gitignore"))
	if afterIgnoreSha != origIgnoreSha {
		t.Fatalf(".gitignore SHA-256 mismatch after rollback: %s != %s", afterIgnoreSha, origIgnoreSha)
	}
}

func TestSchema2NanosecondSealBackupCorruptionReportAndBuildScript(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))

	// 1) Synthetic Python-compatible schema-2 backup with 19-digit mtime_ns (> 2^53)
	snap := filepath.Join(tmp, "py_backup")
	payload := filepath.Join(snap, "project")
	_ = os.MkdirAll(filepath.Join(payload, "Assets"), 0o755)
	_ = os.WriteFile(filepath.Join(payload, "Assets", "Code.cs"), []byte("class A {}\n"), 0o644)
	codeSha, _ := guard.FileDigest(filepath.Join(payload, "Assets", "Code.cs"))

	// Exact int64 mtime_ns that loses precision under float64 (1796470938123456789)
	const exactNS int64 = 1796470938123456789
	journal := map[string]any{
		"schema":         2,
		"operation":      "project-backup",
		"status":         "COMPLETE",
		"tool_version":   "0.3.11",
		"source":         filepath.Join(tmp, "orig"),
		"engine":         "unity",
		"engine_version": "6000.6.6f1",
		"created_utc":    "2026-12-05T19:42:18+00:00",
		"directories":    []string{"Assets"},
		"file_count":     1,
		"files": []map[string]any{
			{"path": "Assets/Code.cs", "size": 11, "mtime_ns": exactNS, "mode": 420, "sha256": codeSha},
		},
	}
	if _, err := guard.SealMap(journal); err != nil {
		t.Fatal(err)
	}
	if err := guard.WriteJSON(filepath.Join(snap, backup.ManifestName), journal); err != nil {
		t.Fatal(err)
	}
	// Verify & Restore MUST pass despite 19-digit mtime_ns
	if _, err := backup.Verify(snap); err != nil {
		t.Fatalf("backup.Verify failed on 19-digit mtime_ns schema-2 manifest: %v", err)
	}
	restored := filepath.Join(tmp, "restored_py")
	if _, err := backup.Restore(snap, restored); err != nil {
		t.Fatalf("backup.Restore failed: %v", err)
	}
	// Tamper 1 byte in backup payload -> Verify MUST refuse
	_ = os.WriteFile(filepath.Join(payload, "Assets", "Code.cs"), []byte("class B {}\n"), 0o644)
	if _, err := backup.Verify(snap); err == nil {
		t.Fatalf("corrupted backup must be rejected")
	}

	// 2) SaveReport creates report.html + report.json and refuses foreign non-empty dir
	uproj := filepath.Join(tmp, "u6")
	_ = os.MkdirAll(filepath.Join(uproj, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uproj, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uproj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	proj, err := guard.DetectProject(uproj)
	if err != nil {
		t.Fatal(err)
	}
	rep, err := guard.Audit(proj, "")
	if err != nil {
		t.Fatal(err)
	}
	repDir := filepath.Join(tmp, "out_report")
	htmlPath, err := guard.SaveReport(rep, repDir)
	if err != nil {
		t.Fatalf("SaveReport failed: %v", err)
	}
	if _, err := os.Stat(htmlPath); err != nil {
		t.Fatalf("report.html missing: %v", err)
	}
	if _, err := os.Stat(filepath.Join(repDir, "report.json")); err != nil {
		t.Fatalf("report.json missing: %v", err)
	}
	foreign := filepath.Join(tmp, "foreign_dir")
	_ = os.MkdirAll(foreign, 0o755)
	_ = os.WriteFile(filepath.Join(foreign, "notes.txt"), []byte("hi"), 0o644)
	if _, err := guard.SaveReport(rep, foreign); err == nil {
		t.Fatalf("SaveReport must refuse non-empty foreign directory")
	}

	// 3) BuildScript for Unity (requires adapter installed first)
	fakeUnity := filepath.Join(tmp, "Unity.exe")
	_ = os.WriteFile(fakeUnity, []byte("MZ"), 0o644)
	if _, err := guard.BuildScript(proj, fakeUnity, filepath.Join(tmp, "build_out")); err == nil {
		t.Fatalf("BuildScript must require Unity adapter to be installed first")
	}
	changes, err := guard.Plan(proj, false)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := guard.Apply(proj, changes); err != nil {
		t.Fatal(err)
	}
	script, err := guard.BuildScript(proj, fakeUnity, filepath.Join(tmp, "build_out"))
	if err != nil || !strings.Contains(script, "SteamReleaseGuard.Editor.ReleaseBuilder.BuildWindows") {
		t.Fatalf("BuildScript failed after apply: err=%v", err)
	}
}

func TestSafePathCanonicalizesMissingChildAndAllowsTempDir(t *testing.T) {
	tmp := t.TempDir()
	parent, err := guard.SafePath(tmp)
	if err != nil {
		t.Fatalf("SafePath(t.TempDir()) failed: %v", err)
	}
	missingChild, err := guard.SafePath(filepath.Join(tmp, "nonexistent", "sub"))
	if err != nil {
		t.Fatalf("SafePath(missingChild) failed: %v", err)
	}
	if !guard.IsRelativeTo(missingChild, parent) {
		t.Fatalf("missing child %q must remain relative to canonical parent %q", missingChild, parent)
	}
	if err := guard.RequireDisjoint(parent, missingChild, "nested"); err == nil {
		t.Fatalf("RequireDisjoint must reject missing child nested under canonical parent")
	}
}

func TestHighEntropyLiteralAndReleaseHygieneAudit(t *testing.T) {
	// 1) High-entropy literal detection & false-positive filtering
	const tok = "grg_test_9xK2mP7qR4tV8wZ1bN5cF3hJ6yL0dS"
	l, ent, ok := guard.FindHighEntropyLiteral(`const tok = "` + tok + `";`)
	if !ok || l != len(tok) || ent < 4.0 {
		t.Fatalf("expected high-entropy hit, got len=%d ent=%.2f ok=%v", l, ent, ok)
	}
	for _, benign := range []string{
		`const u = "https://api.example.com/v1/auth/AbC9xYz123456789";`,
		`const p = "Assets/Textures/Hero_Diffuse_v02.png";`,
		`const id = "550e8400-e29b-41d4-a716-446655440000";`,
		`const ns = "SteamReleaseGuard.Advanced.ObfuscatedBuild";`,
		`const msg = "Welcome player 12345 to the arena!";`,
	} {
		if _, _, hit := guard.FindHighEntropyLiteral(benign); hit {
			t.Fatalf("false positive on benign line: %s", benign)
		}
	}

	// 2) Universal release build hygiene checks in Audit (.map, inline sourceMappingURL=data:, .env, .pdb, .dSYM, .git)
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))
	uproj := filepath.Join(tmp, "u6")
	_ = os.MkdirAll(filepath.Join(uproj, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uproj, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uproj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	proj, err := guard.DetectProject(uproj)
	if err != nil {
		t.Fatal(err)
	}

	buildDir := filepath.Join(tmp, "release_build")
	_ = os.MkdirAll(filepath.Join(buildDir, "Game_Data", "il2cpp_data", "Metadata"), 0o755)
	_ = os.MkdirAll(filepath.Join(buildDir, "App.dSYM", "Contents"), 0o755)
	_ = os.MkdirAll(filepath.Join(buildDir, ".git"), 0o755)
	_ = os.WriteFile(filepath.Join(buildDir, "Game.exe"), []byte("MZ"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "GameAssembly.dll"), []byte("MZ"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "Game_Data", "il2cpp_data", "Metadata", "global-metadata.dat"), []byte{0xAF, 0x1B, 0xB1, 0xFA, 108, 0, 0, 0}, 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "bundle.js.map"), []byte(`{"version":3}`), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "inline.js"), []byte("console.log(1);\n//# sourceMappingURL=data:application/json;base64,e30=\n"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, ".env"), []byte("KEY=val\n"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, ".env.production"), []byte("PROD=val\n"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "Game.pdb"), []byte("PDB"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, "App.dSYM", "Contents", "Info.plist"), []byte("plist"), 0o644)
	_ = os.WriteFile(filepath.Join(buildDir, ".git", "HEAD"), []byte("ref: refs/heads/main\n"), 0o644)

	rep, err := guard.Audit(proj, buildDir)
	if err != nil {
		t.Fatal(err)
	}
	if rep["release_status"] != "BLOCKED" {
		t.Fatalf("expected BLOCKED on dirty build, got %#v", rep["release_status"])
	}
	seen := map[string]string{}
	for _, f := range rep["findings"].([]guard.Finding) {
		seen[f.ID] = f.Status
	}
	for _, id := range []string{"PRIVATE_BUILD_FILES", "BUILD_SYMBOLS", "RELEASE_HYGIENE_LEAK"} {
		if seen[id] != "fail" {
			t.Fatalf("expected %s=fail, got %q (all=%v)", id, seen[id], seen)
		}
	}
	reExp, ok := rep["recon_exposure"].(map[string]any)
	if !ok {
		t.Fatalf("missing recon_exposure in audit report")
	}
	if reExp["metadata_exposed"] != true || reExp["symbol_and_sourcemap_leaks"].(int) < 4 || reExp["hygiene_leaks"].(int) < 6 {
		t.Fatalf("unexpected recon_exposure: %#v", reExp)
	}
}

func TestUnitySingleClassControlsAndSixFileMixedHygieneParity(t *testing.T) {
	tmp := t.TempDir()
	t.Setenv("SRG_LOCK_DIRECTORY", filepath.Join(tmp, "locks"))
	uproj := filepath.Join(tmp, "unity_proj")
	_ = os.MkdirAll(filepath.Join(uproj, "Assets"), 0o755)
	_ = os.MkdirAll(filepath.Join(uproj, "ProjectSettings"), 0o755)
	_ = os.WriteFile(filepath.Join(uproj, "ProjectSettings", "ProjectVersion.txt"), []byte("m_EditorVersion: 6000.6.6f1\n"), 0o644)
	proj, err := guard.DetectProject(uproj)
	if err != nil {
		t.Fatal(err)
	}

	type tc struct {
		name      string
		rel       string
		content   string
		wantRisk  int
		wantSymMp int
	}
	controls := []tc{
		{"pdb", "game.pdb", "PDB", 1, 1},
		{"dsym", "Game.app.dSYM/Contents/Resources/DWARF/Game", "DSYM", 1, 1},
		{"inline_map", "bundle.js", "console.log(1);\n//# sourceMappingURL=data:application/json;base64,e30=\n", 1, 1},
		{"external_map", "bundle.js.map", "{}", 1, 1},
		{"dotenv", ".env", "KEY=123\n", 1, 0},
		{"private_key", "signing.pem", "PEM", 1, 0},
		{"git", ".git/config", "[core]\n", 1, 0},
	}
	for _, c := range controls {
		bdir := filepath.Join(tmp, "ctrl_"+c.name)
		full := filepath.Join(bdir, filepath.FromSlash(c.rel))
		_ = os.MkdirAll(filepath.Dir(full), 0o755)
		_ = os.WriteFile(full, []byte(c.content), 0o644)
		rep, err := guard.Audit(proj, bdir)
		if err != nil {
			t.Fatalf("control %s failed: %v", c.name, err)
		}
		recon := rep["recon_exposure"].(map[string]any)
		if recon["hygiene_leaks"].(int) != c.wantRisk || recon["symbol_and_sourcemap_leaks"].(int) != c.wantSymMp {
			t.Fatalf("Unity control %s: got hygiene=%d sym=%d, want %d/%d",
				c.name, recon["hygiene_leaks"].(int), recon["symbol_and_sourcemap_leaks"].(int), c.wantRisk, c.wantSymMp)
		}
	}

	mixed := filepath.Join(tmp, "mixed_6")
	for _, c := range controls[:6] {
		full := filepath.Join(mixed, filepath.FromSlash(c.rel))
		_ = os.MkdirAll(filepath.Dir(full), 0o755)
		_ = os.WriteFile(full, []byte(c.content), 0o644)
	}
	repMix, err := guard.Audit(proj, mixed)
	if err != nil {
		t.Fatalf("Unity mixed scan failed: %v", err)
	}
	reconMix := repMix["recon_exposure"].(map[string]any)
	if reconMix["hygiene_leaks"].(int) != 6 || reconMix["symbol_and_sourcemap_leaks"].(int) != 4 {
		t.Fatalf("Unity mixed 6-file: got %d/%d, want 6/4", reconMix["hygiene_leaks"].(int), reconMix["symbol_and_sourcemap_leaks"].(int))
	}
}
