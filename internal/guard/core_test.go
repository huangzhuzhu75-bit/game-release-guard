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
