//go:build !windows

package guard

import (
	"os"
	"path/filepath"
	"syscall"
)

// IsLinked reports whether path is a symbolic link.
func IsLinked(path string) bool {
	fi, err := os.Lstat(path)
	if err != nil {
		return false
	}
	return fi.Mode()&os.ModeSymlink != 0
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
	if err := syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		_ = f.Close()
		return nil, NewError("Another write task holds the operation lock. Wait for it to finish; do not delete lock files.")
	}
	return f, nil
}

func releaseOSLock(f *os.File) {
	if f == nil {
		return
	}
	_ = syscall.Flock(int(f.Fd()), syscall.LOCK_UN)
	_ = f.Close()
}
