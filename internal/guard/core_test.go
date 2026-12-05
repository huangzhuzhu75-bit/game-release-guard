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
