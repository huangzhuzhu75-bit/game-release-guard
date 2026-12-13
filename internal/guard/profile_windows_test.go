//go:build windows

package guard_test

import (
	"errors"
	"os"
	"path/filepath"
	"syscall"
	"testing"
	"unsafe"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

const (
	winErrSharingViolation  = syscall.Errno(32)
	winErrLockViolation     = syscall.Errno(33)
	winLockfileExclusive    = 0x00000002
	winLockfileFailImm      = 0x00000001
)

var (
	testKernel32     = syscall.NewLazyDLL("kernel32.dll")
	testLockFileEx   = testKernel32.NewProc("LockFileEx")
	testUnlockFileEx = testKernel32.NewProc("UnlockFileEx")
)

func lockFileExclusivelyWindows(t *testing.T, path string) func() {
	t.Helper()
	p16, err := syscall.UTF16PtrFromString(path)
	if err != nil {
		t.Fatal(err)
	}
	// Hold both GENERIC_READ|GENERIC_WRITE with dwShareMode=0 so the Windows kernel
	// rejects any second os.Open() with ERROR_SHARING_VIOLATION (32) even for elevated
	// Administrators on CI runners, and add a mandatory whole-file LockFileEx exclusive
	// byte-range lock so any ReadFile on another handle also fails with ERROR_LOCK_VIOLATION (33).
	h, err := syscall.CreateFile(
		p16,
		syscall.GENERIC_READ|syscall.GENERIC_WRITE,
		0,
		nil,
		syscall.OPEN_EXISTING,
		syscall.FILE_ATTRIBUTE_NORMAL,
		0,
	)
	if err != nil {
		t.Fatalf("CreateFile exclusive lock failed: %v", err)
	}
	var ol syscall.Overlapped
	r1, _, lockErr := testLockFileEx.Call(
		uintptr(h),
		uintptr(winLockfileExclusive|winLockfileFailImm),
		0,
		uintptr(0xFFFFFFFF),
		uintptr(0xFFFFFFFF),
		uintptr(unsafe.Pointer(&ol)),
	)
	if r1 == 0 {
		_ = syscall.CloseHandle(h)
		t.Fatalf("LockFileEx exclusive lock failed: %v", lockErr)
	}
	return func() {
		var uol syscall.Overlapped
		_, _, _ = testUnlockFileEx.Call(
			uintptr(h),
			0,
			uintptr(0xFFFFFFFF),
			uintptr(0xFFFFFFFF),
			uintptr(unsafe.Pointer(&uol)),
		)
		_ = syscall.CloseHandle(h)
	}
}

func TestUnreadableProfileInputRequiresRetry(t *testing.T) {
	root := t.TempDir()
	config := filepath.Join(root, "client.json")
	if err := os.WriteFile(config, []byte("{\"channel\":\"SteamAutoUpdate\"}"), 0o600); err != nil {
		t.Fatal(err)
	}
	unlock := lockFileExclusivelyWindows(t, config)
	defer unlock()

	if f, err := os.Open(config); err == nil {
		_ = f.Close()
		t.Fatal("fixture must fail os.Open with ERROR_SHARING_VIOLATION")
	} else if !errors.Is(err, winErrSharingViolation) && !errors.Is(err, winErrLockViolation) {
		t.Fatalf("expected ERROR_SHARING_VIOLATION (32) or ERROR_LOCK_VIOLATION (33), got: %v", err)
	}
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
