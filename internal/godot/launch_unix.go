//go:build !windows

package godot

import (
	"os"
	"syscall"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

type heldHandle struct {
	file  *os.File
	size  int64
	isDir bool
}

func (h *heldHandle) Close() {
	if h != nil && h.file != nil {
		_ = h.file.Close()
		h.file = nil
	}
}

func openHeldPath(path string, isDir bool) (*heldHandle, error) {
	f, err := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW, 0)
	if err != nil {
		return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Cannot open distribution path without following symlinks: "+path)
	}
	fi, err := f.Stat()
	if err != nil {
		_ = f.Close()
		return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Cannot stat distribution handle: "+path)
	}
	lfi, err := os.Lstat(path)
	if err != nil || !os.SameFile(fi, lfi) {
		_ = f.Close()
		return nil, guard.NewCodedError("RELEASE_FILE_CHANGED", "Distribution path changed during open: "+path)
	}
	if isDir {
		if !fi.IsDir() {
			_ = f.Close()
			return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Expected directory in distribution: "+path)
		}
		return &heldHandle{file: f, isDir: true}, nil
	}
	if !fi.Mode().IsRegular() {
		_ = f.Close()
		return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Refusing non-regular file in distribution: "+path)
	}
	return &heldHandle{file: f, size: fi.Size(), isDir: false}, nil
}
