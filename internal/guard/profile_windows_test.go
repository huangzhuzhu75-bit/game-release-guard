package guard_test

import (
	"os"
	"path/filepath"
	"syscall"
	"testing"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

func TestUnreadableProfileInputRequiresRetry(t *testing.T) {
	root := t.TempDir()
	config := filepath.Join(root, "client.json")
	if err := os.WriteFile(config, []byte("{\"channel\":\"SteamAutoUpdate\"}"), 0600); err != nil {
		t.Fatal(err)
	}
	path, err := syscall.UTF16PtrFromString(config)
	if err != nil {
		t.Fatal(err)
	}
	h, err := syscall.CreateFile(path, syscall.GENERIC_READ, 0, nil, syscall.OPEN_EXISTING, syscall.FILE_ATTRIBUTE_NORMAL, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer syscall.CloseHandle(h)
	if _, err := os.ReadFile(config); err == nil {
		t.Fatal("fixture must be unreadable")
	}
	if _, err := guard.DetectMultiplayerSignals(root, []string{root}, "", nil); err == nil {
		t.Error("incomplete automatic profile check succeeded")
	}
	if _, _, _, _, err := guard.DetectUpdateChannelSignals(root, []string{root}, "", nil); err == nil {
		t.Error("incomplete update check succeeded")
	}
	if _, err := guard.ScanProfileFindings(guard.ProfileOnline, root, nil, root, nil); err == nil {
		t.Error("incomplete online scan succeeded")
	}
}
