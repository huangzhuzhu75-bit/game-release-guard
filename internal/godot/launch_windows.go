//go:build windows

package godot

import (
	"os"
	"syscall"

	"github.com/huangzhuzhu75-bit/game-release-guard/internal/guard"
)

const (
	winFileReadAttributes  = uint32(0x00000080)
	winFileOpenReparsePt   = uint32(0x00200000)
	winFileAttrDevice      = uint32(0x00000040)
	winFileAttrReparsePt   = uint32(0x00000400)
)

// heldHandle represents a TOCTOU-locked OS file or directory handle held open
// with FILE_SHARE_READ across verification and child process execution.
type heldHandle struct {
	file   *os.File
	handle syscall.Handle
	size   int64
	isDir  bool
}

func (h *heldHandle) Close() {
	if h == nil {
		return
	}
	if h.file != nil {
		_ = h.file.Close()
		h.file = nil
		h.handle = 0
		return
	}
	if h.handle != 0 && h.handle != syscall.InvalidHandle {
		_ = syscall.CloseHandle(h.handle)
		h.handle = 0
	}
}

func openHeldPath(path string, isDir bool) (*heldHandle, error) {
	u16, err := syscall.UTF16PtrFromString(path)
	if err != nil {
		return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Invalid path encoding: "+path)
	}
	var access, flags uint32
	if isDir {
		access = winFileReadAttributes
		flags = syscall.FILE_FLAG_BACKUP_SEMANTICS | winFileOpenReparsePt
	} else {
		access = syscall.GENERIC_READ
		flags = syscall.FILE_ATTRIBUTE_NORMAL | winFileOpenReparsePt
	}
	// FILE_SHARE_READ only: blocks write/delete/rename by any other process while held!
	h, err := syscall.CreateFile(u16, access, syscall.FILE_SHARE_READ, nil, syscall.OPEN_EXISTING, flags, 0)
	if err != nil || h == syscall.InvalidHandle {
		return nil, guard.NewCodedError("RELEASE_CANDIDATE_BUSY", "Distribution path could not be locked read-only: "+path)
	}
	var info syscall.ByHandleFileInformation
	if err := syscall.GetFileInformationByHandle(h, &info); err != nil {
		_ = syscall.CloseHandle(h)
		return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Unable to inspect held distribution handle: "+path)
	}
	if info.FileAttributes&(winFileAttrReparsePt|winFileAttrDevice) != 0 {
		_ = syscall.CloseHandle(h)
		return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Refusing symlink, junction, or device in distribution: "+path)
	}
	actualDir := (info.FileAttributes & syscall.FILE_ATTRIBUTE_DIRECTORY) != 0
	if actualDir != isDir {
		_ = syscall.CloseHandle(h)
		return nil, guard.NewCodedError("RELEASE_CANDIDATE_DIRTY", "Unexpected file/directory type in distribution: "+path)
	}
	if isDir {
		return &heldHandle{handle: h, isDir: true}, nil
	}
	sz := (int64(info.FileSizeHigh) << 32) | int64(info.FileSizeLow)
	return &heldHandle{
		file:  os.NewFile(uintptr(h), path),
		size:  sz,
		isDir: false,
	}, nil
}
