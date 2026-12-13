//go:build windows

package guard_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func TestDemoCheckLockedFileReturnsInspectionIncomplete(t *testing.T) {
	tmp := t.TempDir()
	demoDir := filepath.Join(tmp, "DemoBuild")
	if err := os.MkdirAll(demoDir, 0o755); err != nil {
		t.Fatal(err)
	}
	lockedFile := filepath.Join(demoDir, "Game.exe")
	if err := os.WriteFile(lockedFile, []byte("MZ-LOCKED"), 0o600); err != nil {
		t.Fatal(err)
	}

	allowPath := filepath.Join(tmp, "demo-allowlist.json")
	if _, err := guard.InitDemoAllowlist(demoDir, allowPath); err != nil {
		t.Fatalf("InitDemoAllowlist before lock failed: %v", err)
	}

	unlock := lockFileExclusivelyWindows(t, lockedFile)
	defer unlock()

	if _, err := guard.DemoCheck(demoDir, allowPath, false); err == nil || !strings.Contains(err.Error(), "Inspection incomplete") {
		t.Fatalf("expected Inspection incomplete on locked Demo file, got: %v", err)
	}
	if _, err := guard.InitDemoAllowlist(demoDir, filepath.Join(tmp, "allow2.json")); err == nil || !strings.Contains(err.Error(), "Inspection incomplete") {
		t.Fatalf("expected Inspection incomplete on InitDemoAllowlist with locked file, got: %v", err)
	}
}
