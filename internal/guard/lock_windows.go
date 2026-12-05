//go:build windows

package guard

import (
	"os"
	"path/filepath"
	"syscall"
	"unsafe"
)

var (
	kernel32               = syscall.NewLazyDLL("kernel32.dll")
	procGetFileAttributesW = kernel32.NewProc("GetFileAttributesW")
	procLockFileEx         = kernel32.NewProc("LockFileEx")
	procUnlockFileEx       = kernel32.NewProc("UnlockFileEx")
)

const (
	fileAttributeReparsePoint = 0x400
	invalidFileAttributes     = 0xFFFFFFFF
	lockfileExclusiveLock     = 0x00000002
	lockfileFailImmediately   = 0x00000001
)

// IsLinked reports whether path is a symlink or Windows NTFS junction/reparse point.
func IsLinked(path string) bool {
	p16, err := syscall.UTF16PtrFromString(path)
	if err != nil {
		return false
	}
	r1, _, _ := procGetFileAttributesW.Call(uintptr(unsafe.Pointer(p16)))
	attrs := uint32(r1)
	if attrs == invalidFileAttributes {
		return false
	}
	return (attrs & fileAttributeReparsePoint) != 0
}

func acquireOSLock(path string) (*os.File, error) {
	if err := RejectLinkedChain(path); err != nil {
		return nil, NewError("Lock path must not contain symlinks or junctions.")
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE|os.O_APPEND, 0o644)
	if err != nil {
		return nil, err
	}
	var ol syscall.Overlapped
	r1, _, _ := procLockFileEx.Call(
		f.Fd(),
		uintptr(lockfileExclusiveLock|lockfileFailImmediately),
		0,
		1,
		0,
		uintptr(unsafe.Pointer(&ol)),
	)
	if r1 == 0 {
		_ = f.Close()
		return nil, NewError("Another write task holds the operation lock. Wait for it to finish; do not delete lock files.")
	}
	return f, nil
}

func releaseOSLock(f *os.File) {
	if f == nil {
		return
	}
	var ol syscall.Overlapped
	_, _, _ = procUnlockFileEx.Call(
		f.Fd(),
		0,
		1,
		0,
		uintptr(unsafe.Pointer(&ol)),
	)
	_ = f.Close()
}
