//go:build windows

package guard_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func TestAuthenticodeLockedPEReturnsInspectionIncomplete(t *testing.T) {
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

	buildDir := filepath.Join(tmp, "build_locked")
	if err := os.MkdirAll(buildDir, 0o755); err != nil {
		t.Fatal(err)
	}
	lockedExe := filepath.Join(buildDir, "Game.exe")
	if err := os.WriteFile(lockedExe, makeSyntheticPE(true, "signed"), 0o600); err != nil {
		t.Fatal(err)
	}

	unlock := lockFileExclusivelyWindows(t, lockedExe)
	defer unlock()

	if _, err := guard.InspectPEAuthenticode(lockedExe, "Game.exe"); err == nil || !strings.Contains(err.Error(), "Inspection incomplete") {
		t.Fatalf("expected Inspection incomplete from InspectPEAuthenticode on locked .exe, got: %v", err)
	}
	if _, _, err := guard.AuditWindowsAuthenticode([]guard.PEBinaryTarget{{FullPath: lockedExe, RelPath: "Game.exe"}}); err == nil || !strings.Contains(err.Error(), "Inspection incomplete") {
		t.Fatalf("expected Inspection incomplete from AuditWindowsAuthenticode on locked .exe, got: %v", err)
	}
	if _, err := guard.Audit(proj, buildDir); err == nil || !strings.Contains(err.Error(), "Inspection incomplete") {
		t.Fatalf("expected Inspection incomplete from Audit on build with locked .exe, got: %v", err)
	}
}
