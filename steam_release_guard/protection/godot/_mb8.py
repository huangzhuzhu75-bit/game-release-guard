"""Pinned in-process 8-way AVX2 SHA-256 helper for Godot release chunks."""
from __future__ import annotations

import ctypes as c
import os
from pathlib import Path
from threading import Lock

from ... import core, project_backup

_DLL_PATH = Path(__file__).resolve().parent / "native" / "grg_sha256_mb8_win64.dll"
_WIN64_SHA256 = "0176d7969ec2e5af9b658ca2d001ddfcf3da94b4095cbedc6e0134e0d4af80f8"
_LOCK = Lock()
_LOADED = False
_BACKEND = None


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


def load() -> Sha256Mb8 | None:
    global _LOADED, _BACKEND
    if _LOADED:
        return _BACKEND
    with _LOCK:
        if _LOADED:
            return _BACKEND
        if _is_win64_amd64():
            try:
                path = project_backup.safe_path(_DLL_PATH)
                if path.is_file() and core.file_digest(path) == _WIN64_SHA256:
                    _BACKEND = Sha256Mb8(c.CDLL(str(path)))
            except (OSError, AttributeError, ValueError, TypeError, Exception):
                _BACKEND = None
        _LOADED = True
        return _BACKEND
