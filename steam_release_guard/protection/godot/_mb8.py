"""Pinned in-process 8-way AVX2 SHA-256 helper for Godot release chunks.

Security boundary on Windows:
1. Reject any symlink or junction along the DLL path before opening.
2. Hold the parent directory and DLL file with FILE_SHARE_READ only (no write
   or delete sharing) across the entire hash-and-load sequence so the file
   cannot be modified, replaced, deleted, or renamed between verification and
   LoadLibraryExW.
3. Read and SHA-256 hash the DLL bytes directly from the held file handle
   (never reopening by path), verifying exact length and pinned SHA-256.
4. Call LoadLibraryExW on the canonical handle path while both handles remain
   held, then verify GetModuleFileNameW resolves to the exact same NTFS volume
   serial and file index before accepting the HMODULE.
5. On any error, mismatch, or unsupported CPU/OS, release the module if loaded
   and safely fall back to standard hashlib.sha256.
"""
from __future__ import annotations

import ctypes as c
import hashlib
import os
from contextlib import ExitStack
from pathlib import Path
from threading import Lock

from ... import project_backup

_DLL_PATH = Path(__file__).resolve().parent / "native" / "grg_sha256_mb8_win64.dll"
_WIN64_SHA256 = "0176d7969ec2e5af9b658ca2d001ddfcf3da94b4095cbedc6e0134e0d4af80f8"
_MAX_DLL_BYTES = 256 * 1024
_LOCK = Lock()
_LOADED = False
_BACKEND = None

_OPEN_REPARSE_POINT = 0x00200000
_BACKUP_SEMANTICS = 0x02000000
_FILE_ATTRIBUTE_NORMAL = 0x80
_FILE_SHARE_READ = 0x00000001
_OPEN_EXISTING = 3
_GENERIC_READ = 0x80000000
_FILE_READ_ATTRIBUTES = 0x80
_DIRECTORY = 0x10
_DEVICE = 0x40
_REPARSE_POINT = 0x400
_LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x00000800
_INVALID_HANDLE = c.c_void_p(-1).value


class _PyBuffer(c.Structure):
    _fields_ = [
        ("buf", c.c_void_p),
        ("obj", c.py_object),
        ("len", c.c_ssize_t),
        ("itemsize", c.c_ssize_t),
        ("readonly", c.c_int),
        ("ndim", c.c_int),
        ("format", c.c_char_p),
        ("shape", c.POINTER(c.c_ssize_t)),
        ("strides", c.POINTER(c.c_ssize_t)),
        ("suboffsets", c.POINTER(c.c_ssize_t)),
        ("internal", c.c_void_p),
    ]


class Sha256Mb8:
    def __init__(self, library):
        self._lib = library
        self._supported = library.grg_sha256_mb8_supported
        self._supported.argtypes = []
        self._supported.restype = c.c_int
        self._hash_equal = library.grg_sha256_mb8_equal
        self._hash_equal.argtypes = [c.POINTER(c.c_void_p), c.c_size_t, c.c_char_p, c.POINTER(c.c_int)]
        self._hash_equal.restype = c.c_int
        if self._supported() != 1:
            raise OSError("CPU or OS does not support AVX2 multi-buffer SHA-256")

    def hash_equal(self, addresses, length, stop_flag):
        ptrs = (c.c_void_p * 8)(*addresses)
        out = c.create_string_buffer(256)
        code = self._hash_equal(ptrs, length, out, c.byref(stop_flag))
        if code == 1:
            return None
        if code != 0:
            raise ValueError("Multi-buffer SHA-256 helper rejected its inputs.")
        return out.raw


def buffer_address(view) -> int:
    """Return the pinned base address of an open contiguous buffer/memoryview."""
    buf = _PyBuffer()
    if c.pythonapi.PyObject_GetBuffer(c.py_object(view), c.byref(buf), 0) != 0:
        raise ValueError("Could not obtain contiguous buffer address.")
    try:
        address = buf.buf
    finally:
        c.pythonapi.PyBuffer_Release(c.byref(buf))
    if not address:
        raise ValueError("Buffer has no backing address.")
    return int(address)


def _is_win64_amd64() -> bool:
    if os.name != "nt" or c.sizeof(c.c_void_p) != 8:
        return False
    arch = (os.environ.get("PROCESSOR_ARCHITECTURE") or os.environ.get("PROCESSOR_ARCHITEW6432") or "").upper()
    return arch in {"AMD64", "X86_64", ""}


_WIN_APIS = None


def _win_apis():
    global _WIN_APIS
    if _WIN_APIS is None:
        from ctypes import wintypes as w

        class _FileAttributeTagInfo(c.Structure):
            _fields_ = [("attributes", w.DWORD), ("tag", w.DWORD)]

        class _ByHandleFileInfo(c.Structure):
            _fields_ = [
                ("dwFileAttributes", w.DWORD),
                ("ftCreationTime", w.FILETIME),
                ("ftLastAccessTime", w.FILETIME),
                ("ftLastWriteTime", w.FILETIME),
                ("dwVolumeSerialNumber", w.DWORD),
                ("nFileSizeHigh", w.DWORD),
                ("nFileSizeLow", w.DWORD),
                ("nNumberOfLinks", w.DWORD),
                ("nFileIndexHigh", w.DWORD),
                ("nFileIndexLow", w.DWORD),
            ]

        k32 = c.WinDLL("kernel32.dll", winmode=0x800, use_last_error=True)

        def bind(name, restype, *argtypes):
            fn = getattr(k32, name)
            fn.restype = restype
            fn.argtypes = argtypes
            return fn

        _WIN_APIS = {
            "FileAttributeTagInfo": _FileAttributeTagInfo,
            "ByHandleFileInfo": _ByHandleFileInfo,
            "CreateFileW": bind("CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE),
            "GetFileInformationByHandleEx": bind("GetFileInformationByHandleEx", w.BOOL, w.HANDLE, c.c_int, w.LPVOID, w.DWORD),
            "GetFileInformationByHandle": bind("GetFileInformationByHandle", w.BOOL, w.HANDLE, c.POINTER(_ByHandleFileInfo)),
            "GetFinalPathNameByHandleW": bind("GetFinalPathNameByHandleW", w.DWORD, w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD),
            "ReadFile": bind("ReadFile", w.BOOL, w.HANDLE, w.LPVOID, w.DWORD, c.POINTER(w.DWORD), w.LPVOID),
            "CloseHandle": bind("CloseHandle", w.BOOL, w.HANDLE),
            "LoadLibraryExW": bind("LoadLibraryExW", w.HMODULE, w.LPCWSTR, w.HANDLE, w.DWORD),
            "GetModuleFileNameW": bind("GetModuleFileNameW", w.DWORD, w.HMODULE, w.LPWSTR, w.DWORD),
            "FreeLibrary": bind("FreeLibrary", w.BOOL, w.HMODULE),
        }
    return _WIN_APIS


def _open_held(apis, path: Path, *, directory: bool, read_data: bool) -> int:
    access = _GENERIC_READ if read_data else _FILE_READ_ATTRIBUTES
    flags = _OPEN_REPARSE_POINT | (_BACKUP_SEMANTICS if directory else _FILE_ATTRIBUTE_NORMAL)
    handle = apis["CreateFileW"](str(path), access, _FILE_SHARE_READ, None, _OPEN_EXISTING, flags, None)
    if not handle or handle == _INVALID_HANDLE:
        raise OSError(f"Could not hold read-only handle for {path.name}")
    info = apis["FileAttributeTagInfo"]()
    if (not apis["GetFileInformationByHandleEx"](handle, 9, c.byref(info), c.sizeof(info))
            or (info.attributes & (_REPARSE_POINT | _DEVICE))
            or bool(info.attributes & _DIRECTORY) != directory):
        apis["CloseHandle"](handle)
        raise OSError(f"Path is not a regular {'directory' if directory else 'file'}: {path.name}")
    return handle


def _handle_identity(apis, handle: int) -> tuple[int, int, int, int, int]:
    info = apis["ByHandleFileInfo"]()
    if not apis["GetFileInformationByHandle"](handle, c.byref(info)):
        raise OSError("Could not query Windows file identity.")
    return (
        int(info.dwVolumeSerialNumber),
        int(info.nFileIndexHigh),
        int(info.nFileIndexLow),
        int(info.nFileSizeHigh),
        int(info.nFileSizeLow),
    )


def _handle_final_path(apis, handle: int) -> str:
    size = apis["GetFinalPathNameByHandleW"](handle, None, 0, 0)
    if not size:
        raise OSError("Could not query canonical handle path.")
    buf = c.create_unicode_buffer(size + 1)
    got = apis["GetFinalPathNameByHandleW"](handle, buf, len(buf), 0)
    if not got or got >= len(buf):
        raise OSError("Canonical handle path query failed.")
    return buf.value


def _hash_handle(apis, handle: int, expected_size: int) -> str:
    if expected_size <= 0 or expected_size > _MAX_DLL_BYTES:
        raise OSError("Helper DLL size is outside bounded limits.")
    from ctypes import wintypes as w

    digest = hashlib.sha256()
    chunk = c.create_string_buffer(65536)
    read_count = w.DWORD()
    total = 0
    while True:
        if not apis["ReadFile"](handle, chunk, len(chunk), c.byref(read_count), None):
            raise OSError("Failed reading held DLL handle.")
        n = int(read_count.value)
        if n == 0:
            break
        total += n
        if total > expected_size:
            raise OSError("Held DLL grew during verification.")
        digest.update(chunk.raw[:n])
    if total != expected_size:
        raise OSError("Held DLL read length mismatch.")
    return digest.hexdigest()


def _module_file_name(apis, hmodule: int) -> str:
    size = 1024
    while size <= 32768:
        buf = c.create_unicode_buffer(size)
        got = apis["GetModuleFileNameW"](hmodule, buf, size)
        if not got:
            raise OSError("GetModuleFileNameW failed.")
        if got < size - 1:
            return buf.value
        size *= 2
    raise OSError("Loaded module path exceeded limit.")


def _load_bound_win64(dll_path: Path, expected_sha256: str, *, _before_load=None) -> Sha256Mb8 | None:
    """Verify and load the pinned DLL while holding read-only locks on file and directory."""
    apis = None
    hmodule = 0
    accepted = False
    try:
        apis = _win_apis()
        path = project_backup.safe_path(dll_path)
        with ExitStack() as holds:
            dir_handle = _open_held(apis, path.parent, directory=True, read_data=False)
            holds.callback(apis["CloseHandle"], dir_handle)
            file_handle = _open_held(apis, path, directory=False, read_data=True)
            holds.callback(apis["CloseHandle"], file_handle)

            identity = _handle_identity(apis, file_handle)
            expected_size = (identity[3] << 32) | identity[4]
            if _hash_handle(apis, file_handle, expected_size) != expected_sha256:
                return None

            canonical = _handle_final_path(apis, file_handle)
            if _before_load is not None:
                _before_load(path, canonical)

            # Load while dir_handle and file_handle remain held with FILE_SHARE_READ only.
            hmodule = apis["LoadLibraryExW"](canonical, None, _LOAD_LIBRARY_SEARCH_SYSTEM32)
            if not hmodule:
                return None

            loaded_path = _module_file_name(apis, hmodule)
            loaded_handle = _open_held(apis, Path(loaded_path), directory=False, read_data=False)
            holds.callback(apis["CloseHandle"], loaded_handle)
            if _handle_identity(apis, loaded_handle) != identity:
                return None

            backend = Sha256Mb8(c.CDLL(loaded_path, handle=hmodule))
            accepted = True
            return backend
    except (OSError, AttributeError, ValueError, TypeError, Exception):
        return None
    finally:
        if hmodule and not accepted and apis is not None:
            apis["FreeLibrary"](hmodule)


def load() -> Sha256Mb8 | None:
    global _LOADED, _BACKEND
    if _LOADED:
        return _BACKEND
    with _LOCK:
        if _LOADED:
            return _BACKEND
        if _is_win64_amd64():
            _BACKEND = _load_bound_win64(_DLL_PATH, _WIN64_SHA256)
        _LOADED = True
        return _BACKEND
