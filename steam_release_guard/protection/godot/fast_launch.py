"""Low-overhead Windows verified windowed launcher for Godot M3 signed releases.

Enforces the exact GRGRelease-v1 Ed25519, manifest-pin, binding, symlink/disjointness,
FILE_SHARE_READ handle hold, 8-way AVX2 MB8 chunk SHA-256, and durable per-launch receipt
security contract of ``release.verify_and_launch_window`` while avoiding heavy build-time
stdlib/package imports so external launcher overhead stays far below the 15% startup bar.
"""
from __future__ import annotations

import ctypes as c
import hashlib
import json
import mmap
import msvcrt
import os
import stat
import subprocess
import threading
import time
from ctypes import wintypes as w

FILES = ("COPYRIGHT.txt", "LICENSE.txt", "trial.exe", "trial.pck")
RELEASE_DOMAIN = b"GRGRelease-v1\0"
SODIUM_VERSION = "1.0.21"
M3_VERSION = "0.3.0-m3"
TARGET = "windows-x86_64"
SUPPORTED_ENGINES = ("4.6.3", "4.7.2")
CHUNK_BYTES = 1024 * 1024
MANIFEST_LIMIT = 64 * 1024 * 1024
MB8_DLL_SHA256 = "0176d7969ec2e5af9b658ca2d001ddfcf3da94b4095cbedc6e0134e0d4af80f8"
MB8_MAX_BYTES = 256 * 1024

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
_HEX = frozenset("0123456789abcdef")
_CHILD_ENV_EXCLUDED = frozenset({
    "GRG_GODOT_ASSET_KEY_HEX",
    "GRG_GODOT_ASSET_KEY_VERSION",
    "SCRIPT_AES256_ENCRYPTION_KEY",
    "GODOT_SCRIPT_ENCRYPTION_KEY",
    "GRG_RELEASE_SIGNING_SEED_HEX",
    "GRG_RELEASE_SIGNING_KEY_VERSION",
})


class FastRejected(RuntimeError):
    """Rejection raised before process start (or on post-spawn non-zero exit)."""

    def __init__(self, code: str, message: str, *, path: str | None = None):
        super().__init__(message)
        self.code = code
        self.path = path


class _FileAttributeTagInfo(c.Structure):
    _fields_ = [("attributes", w.DWORD), ("tag", w.DWORD)]


class _ByHandleFileInfo(c.Structure):
    _fields_ = [
        ("attributes", w.DWORD),
        ("created_lo", w.DWORD), ("created_hi", w.DWORD),
        ("accessed_lo", w.DWORD), ("accessed_hi", w.DWORD),
        ("written_lo", w.DWORD), ("written_hi", w.DWORD),
        ("volume_serial", w.DWORD),
        ("size_hi", w.DWORD), ("size_lo", w.DWORD),
        ("links", w.DWORD),
        ("index_hi", w.DWORD), ("index_lo", w.DWORD),
    ]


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


_K32 = None


def _k32():
    global _K32
    if _K32 is None:
        k = c.WinDLL("kernel32.dll", winmode=0x800, use_last_error=True)
        k.GetFileAttributesW.argtypes = [w.LPCWSTR]
        k.GetFileAttributesW.restype = w.DWORD
        k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
        k.CreateFileW.restype = w.HANDLE
        k.GetFileInformationByHandleEx.argtypes = [w.HANDLE, c.c_int, w.LPVOID, w.DWORD]
        k.GetFileInformationByHandleEx.restype = w.BOOL
        k.GetFileInformationByHandle.argtypes = [w.HANDLE, c.POINTER(_ByHandleFileInfo)]
        k.GetFileInformationByHandle.restype = w.BOOL
        k.LoadLibraryExW.argtypes = [w.LPCWSTR, w.HANDLE, w.DWORD]
        k.LoadLibraryExW.restype = w.HMODULE
        k.GetModuleFileNameW.argtypes = [w.HMODULE, w.LPWSTR, w.DWORD]
        k.GetModuleFileNameW.restype = w.DWORD
        k.FreeLibrary.argtypes = [w.HMODULE]
        k.FreeLibrary.restype = w.BOOL
        k.CloseHandle.argtypes = [w.HANDLE]
        k.CloseHandle.restype = w.BOOL
        _K32 = k
    return _K32


def _utc_now() -> str:
    ns = time.time_ns()
    sec, rem = divmod(ns, 1_000_000_000)
    tm = time.gmtime(sec)
    return f"{tm.tm_year:04d}-{tm.tm_mon:02d}-{tm.tm_mday:02d}T{tm.tm_hour:02d}:{tm.tm_min:02d}:{tm.tm_sec:02d}.{rem // 1000:06d}+00:00"


def _is_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(ch in _HEX for ch in value)


def _valid_resolution(value) -> bool:
    if not isinstance(value, str) or "x" not in value:
        return False
    parts = value.split("x")
    if len(parts) != 2:
        return False
    return all(1 <= len(p) <= 4 and p.isdigit() and p[0] != "0" for p in parts)


def _host_path(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def _win_extended(path: str) -> str:
    if path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


def _safe_abs_path(raw: str | os.PathLike) -> str:
    path = os.path.abspath(os.path.expanduser(os.fspath(raw)))
    k = _k32()
    # Walk every ancestor and reject reparse points / symlinks / junctions.
    cur = path
    while True:
        attrs = k.GetFileAttributesW(_win_extended(cur))
        if attrs != 0xFFFFFFFF and (attrs & _REPARSE_POINT):
            raise FastRejected("RELEASE_MANIFEST_INVALID", f"Symlink or junction rejected: {cur}")
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return _host_path(path)


def _disjoint(a: str, b: str) -> bool:
    na = os.path.normcase(os.path.normpath(_host_path(a)))
    nb = os.path.normcase(os.path.normpath(_host_path(b)))
    if na == nb:
        return False
    sa = na if na.endswith(os.sep) else na + os.sep
    sb = nb if nb.endswith(os.sep) else nb + os.sep
    return not (nb.startswith(sa) or na.startswith(sb))


def _canonical_json(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _atomic_write_json(path: str, payload: dict) -> str:
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    tmp = f"{path}.tmp-{os.getpid()}-{time.perf_counter_ns()}"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return hashlib.sha256(data).hexdigest()


def _read_bounded_regular(path: str, limit: int, err_code: str, err_msg: str) -> bytes:
    try:
        with open(_win_extended(path), "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
                raise FastRejected(err_code, err_msg)
            data = f.read(info.st_size + 1)
            if len(data) != info.st_size:
                raise FastRejected(err_code, err_msg)
            return data
    except FastRejected:
        raise
    except OSError:
        raise FastRejected(err_code, err_msg) from None


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(_win_extended(path), "rb") as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _open_locked(path: str, *, directory: bool):
    k = _k32()
    access = _FILE_READ_ATTRIBUTES if directory else _GENERIC_READ
    flags = _OPEN_REPARSE_POINT | (_BACKUP_SEMANTICS if directory else _FILE_ATTRIBUTE_NORMAL)
    handle = k.CreateFileW(_win_extended(path), access, _FILE_SHARE_READ, None, _OPEN_EXISTING, flags, None)
    if handle == _INVALID_HANDLE or not handle:
        return None
    tag = _FileAttributeTagInfo()
    ok = k.GetFileInformationByHandleEx(handle, 9, c.byref(tag), c.sizeof(tag))
    if (not ok or tag.attributes & (_REPARSE_POINT | _DEVICE)
            or bool(tag.attributes & _DIRECTORY) != directory):
        k.CloseHandle(handle)
        return None
    return handle


def _load_verified_dll(dll_path: str, expected_sha256: str | None, max_bytes: int | None = None):
    safe_dll = _safe_abs_path(dll_path)
    k = _k32()
    parent_h = _open_locked(os.path.dirname(safe_dll), directory=True)
    if not parent_h:
        raise FastRejected("NOT_VERIFIED", f"Cannot lock DLL parent directory for {safe_dll}")
    file_h = None
    fd = None
    hmod = None
    try:
        file_h = _open_locked(safe_dll, directory=False)
        if not file_h:
            raise FastRejected("NOT_VERIFIED", f"Cannot open locked DLL {safe_dll}")
        held_info = _ByHandleFileInfo()
        if not k.GetFileInformationByHandle(file_h, c.byref(held_info)):
            raise FastRejected("NOT_VERIFIED", f"Cannot stat DLL handle {safe_dll}")
        file_size = (held_info.size_hi << 32) | held_info.size_lo
        if file_size <= 0 or (max_bytes is not None and file_size > max_bytes):
            raise FastRejected("NOT_VERIFIED", f"DLL size out of bounds: {safe_dll}")
        fd = msvcrt.open_osfhandle(file_h, os.O_RDONLY | os.O_BINARY)
        file_h = None  # owned by fd now
        with os.fdopen(fd, "rb", closefd=False) as reader:
            h = hashlib.sha256()
            total = 0
            while True:
                chunk = reader.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                h.update(chunk)
            if total != file_size:
                raise FastRejected("NOT_VERIFIED", f"DLL size changed during hash: {safe_dll}")
            digest = h.hexdigest()
        if expected_sha256 is not None and digest != expected_sha256:
            raise FastRejected("NOT_VERIFIED", f"DLL SHA-256 mismatch for {safe_dll}: {digest} != {expected_sha256}")
        hmod = k.LoadLibraryExW(safe_dll, None, _LOAD_LIBRARY_SEARCH_SYSTEM32)
        if not hmod:
            raise FastRejected("NOT_VERIFIED", f"LoadLibraryExW failed for {safe_dll}")
        buf = c.create_unicode_buffer(32768)
        n = k.GetModuleFileNameW(hmod, buf, len(buf))
        if n == 0 or n >= len(buf):
            raise FastRejected("NOT_VERIFIED", f"GetModuleFileNameW failed for {safe_dll}")
        mod_h = _open_locked(buf.value, directory=False)
        if not mod_h:
            raise FastRejected("NOT_VERIFIED", f"Cannot verify loaded module identity for {safe_dll}")
        try:
            mod_info = _ByHandleFileInfo()
            if (not k.GetFileInformationByHandle(mod_h, c.byref(mod_info))
                    or (mod_info.volume_serial, mod_info.index_hi, mod_info.index_lo)
                    != (held_info.volume_serial, held_info.index_hi, held_info.index_lo)):
                raise FastRejected("NOT_VERIFIED", f"Loaded module identity mismatch for {safe_dll}")
        finally:
            k.CloseHandle(mod_h)
        lib = c.CDLL(safe_dll, handle=hmod)
        hmod = None  # owned by process/lib
        return lib
    finally:
        if hmod:
            k.FreeLibrary(hmod)
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if file_h:
            k.CloseHandle(file_h)
        k.CloseHandle(parent_h)


_SODIUM_CACHE: dict[tuple[str, str | None], object] = {}
_MB8_LOADED = False
_MB8_LIB = None


def _get_sodium(dll_path: str, expected_sha256: str | None = None):
    key = (os.path.normcase(os.path.abspath(dll_path)), expected_sha256)
    cached = _SODIUM_CACHE.get(key)
    if cached is not None:
        return cached
    lib = _load_verified_dll(dll_path, expected_sha256)
    lib.sodium_version_string.argtypes = []
    lib.sodium_version_string.restype = c.c_char_p
    lib.sodium_init.argtypes = []
    lib.sodium_init.restype = c.c_int
    if lib.sodium_version_string() != SODIUM_VERSION.encode("ascii") or lib.sodium_init() < 0:
        raise FastRejected("NOT_VERIFIED", "Unsupported libsodium version or init failure.")
    lib.crypto_sign_verify_detached.argtypes = [c.c_char_p, c.c_char_p, c.c_ulonglong, c.c_char_p]
    lib.crypto_sign_verify_detached.restype = c.c_int
    _SODIUM_CACHE[key] = lib
    return lib


def _get_mb8():
    global _MB8_LOADED, _MB8_LIB
    if _MB8_LOADED:
        return _MB8_LIB
    _MB8_LOADED = True
    if os.name != "nt" or c.sizeof(c.c_void_p) != 8:
        return None
    dll_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "native", "grg_sha256_mb8_win64.dll")
    try:
        lib = _load_verified_dll(dll_path, MB8_DLL_SHA256, max_bytes=MB8_MAX_BYTES)
        lib.grg_sha256_mb8_supported.argtypes = []
        lib.grg_sha256_mb8_supported.restype = c.c_int
        lib.grg_sha256_mb8_equal.argtypes = [c.POINTER(c.c_void_p), c.c_size_t, c.c_char_p, c.POINTER(c.c_int)]
        lib.grg_sha256_mb8_equal.restype = c.c_int
        if lib.grg_sha256_mb8_supported() == 1:
            _MB8_LIB = lib
    except (FastRejected, OSError, AttributeError):
        _MB8_LIB = None
    return _MB8_LIB


def _buffer_address(view) -> int:
    buf = _PyBuffer()
    if c.pythonapi.PyObject_GetBuffer(c.py_object(view), c.byref(buf), 0) != 0:
        raise ValueError("Could not obtain contiguous buffer address.")
    try:
        addr = buf.buf
    finally:
        c.pythonapi.PyBuffer_Release(c.byref(buf))
    if not addr:
        raise ValueError("Buffer has no backing address.")
    return int(addr)


def _validate_manifest_and_binding(document: dict, raw: bytes, build_id: str, plan_sha256: str, expected_binding: dict | None):
    if (not isinstance(document, dict) or raw != _canonical_json(document)
            or document.get("schema") != 2 or document.get("algorithm") != "SHA256"
            or document.get("build_id") != build_id or document.get("mutable") != []
            or type(document.get("created_utc")) is not str):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "The native release manifest has invalid header fields or canonical format.")
    files = document.get("files")
    if (not isinstance(files, list) or tuple(e.get("path") for e in files if isinstance(e, dict)) != FILES
            or any(type(e.get("bytes")) is not int or e["bytes"] <= 0 or not _is_sha256(e.get("sha256")) for e in files)):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "Invalid native immutable file inventory.")
    meta = document.get("protection")
    if not isinstance(meta, dict):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "Missing release protection metadata.")
    req_keys = {
        "plan_sha256", "profile_sha256", "source_manifest_sha256", "after_build_sha256",
        "engine", "engine_version", "target", "adapter_version", "carrier", "asset_key_version", "signer", "probe",
    }
    if not req_keys.issubset(meta) or not set(meta).issubset(req_keys | {"file_chunks"}):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "Unexpected or missing release protection fields.")
    for dk in ("plan_sha256", "profile_sha256", "source_manifest_sha256", "after_build_sha256"):
        if not _is_sha256(meta[dk]):
            raise FastRejected("RELEASE_MANIFEST_INVALID", f"Invalid digest field {dk}.")
    if (meta["engine"] != "godot" or meta["target"] != TARGET or meta["adapter_version"] != M3_VERSION
            or meta["engine_version"] not in SUPPORTED_ENGINES):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "Invalid native release scope.")
    carrier = meta["carrier"]
    if (not isinstance(carrier, dict)
            or (carrier.get("kind"), carrier.get("protection_stage"), carrier.get("build_id"), carrier.get("relative_path"))
            != ("godot-pck", "build", build_id, "trial.pck")):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "Invalid native release carrier.")
    signer = meta["signer"]
    asset = meta["asset_key_version"]
    if (not isinstance(signer, dict) or type(signer.get("version")) is not int or signer["version"] < 1
            or not isinstance(asset, dict) or type(asset.get("version")) is not int or asset["version"] < 1):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "Invalid native release key versions.")
    probe = meta["probe"]
    if (not isinstance(probe, dict) or not isinstance(probe.get("scene"), str)
            or not probe["scene"].startswith("res://") or not probe["scene"].endswith((".tscn", ".scn"))
            or type(probe.get("arguments")) is not list or type(probe.get("required_output")) is not list
            or len(probe["required_output"]) < 2
            or not probe["required_output"][0].startswith(f"PROBE_MAIN scene={probe['scene']} ")
            or probe["required_output"][-1] != "PROBE_END PASS"):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "Invalid native release probe.")
    if meta["plan_sha256"] != plan_sha256:
        raise FastRejected("RELEASE_PLAN_MISMATCH", "The signed manifest is for a different approved plan.")
    chunks = meta.get("file_chunks")
    if chunks is not None:
        if (not isinstance(chunks, dict) or chunks.get("version") != 1 or chunks.get("chunk_bytes") != CHUNK_BYTES
                or type(chunks.get("files")) is not list or len(chunks["files"]) != len(files)):
            raise FastRejected("RELEASE_MANIFEST_INVALID", "Invalid chunk policy in release manifest.")
        for row, signed in zip(files, chunks["files"]):
            c_list = signed.get("chunks") if isinstance(signed, dict) else None
            size = row["bytes"]
            if (signed.get("path") != row["path"] or signed.get("file_sha256") != row["sha256"]
                    or type(c_list) is not list or len(c_list) != (size + CHUNK_BYTES - 1) // CHUNK_BYTES):
                raise FastRejected("RELEASE_MANIFEST_INVALID", "Chunk inventory differs from signed file inventory.")
            for idx, ch in enumerate(c_list):
                off = idx * CHUNK_BYTES
                if (not isinstance(ch, dict) or ch.get("offset") != off
                        or ch.get("bytes") != min(CHUNK_BYTES, size - off) or not _is_sha256(ch.get("sha256"))):
                    raise FastRejected("RELEASE_MANIFEST_INVALID", "Invalid signed file range.")
    if expected_binding is not None and _canonical_json(meta) != _canonical_json(expected_binding):
        raise FastRejected("RELEASE_PLAN_MISMATCH", "The signed release scope differs from the audited plan.")
    return meta, signer["version"], chunks


def _verify_candidate_dir(root: str):
    try:
        with os.scandir(_win_extended(root)) as it:
            entries = {item.name: item for item in it}
    except OSError:
        raise FastRejected("RELEASE_FILE_MISSING", "The candidate directory is missing.") from None
    names = set(entries)
    missing = set(FILES) - names
    if missing:
        raise FastRejected("RELEASE_FILE_MISSING", "A required distribution file is missing.", path=sorted(missing)[0])
    if names != set(FILES):
        raise FastRejected("RELEASE_CANDIDATE_DIRTY", "The candidate contains an unexpected file or directory.")
    for item in entries.values():
        try:
            st = item.stat(follow_symlinks=False)
        except OSError:
            raise FastRejected("RELEASE_CANDIDATE_DIRTY", "Cannot stat candidate file.") from None
        if not stat.S_ISREG(st.st_mode) or (getattr(st, "st_file_attributes", 0) & _REPARSE_POINT):
            raise FastRejected("RELEASE_CANDIDATE_DIRTY", "The candidate must contain regular distribution files.")


def _verify_chunks_mmap(view, chunks: list[dict], name: str):
    mb8 = _get_mb8()
    full = [ch for ch in chunks if ch["bytes"] == CHUNK_BYTES] if mb8 is not None else []
    use_mb8 = mb8 is not None and len(full) >= 8
    err_box: list[BaseException] = []
    stop_flag = c.c_int(0)
    lock = threading.Lock()

    if use_mb8:
        base = _buffer_address(view)
        tail = [ch for ch in chunks if ch["bytes"] != CHUNK_BYTES]
        groups = [full[i:i + 8] for i in range(0, len(full), 8)]
        next_idx = [0]

        def worker():
            while True:
                if stop_flag.value:
                    return
                with lock:
                    if next_idx[0] >= len(groups):
                        return
                    grp = groups[next_idx[0]]
                    next_idx[0] += 1
                cnt = len(grp)
                ptrs = (c.c_void_p * 8)(*[base + grp[i if i < cnt else cnt - 1]["offset"] for i in range(8)])
                out = c.create_string_buffer(256)
                rc = mb8.grg_sha256_mb8_equal(ptrs, CHUNK_BYTES, out, c.byref(stop_flag))
                if rc == 1 or stop_flag.value:
                    return
                if rc != 0:
                    stop_flag.value = 1
                    with lock:
                        err_box.append(FastRejected("RELEASE_FILE_CHANGED", "Multi-buffer SHA-256 helper failed.", path=name))
                    return
                raw = out.raw
                for i, ch in enumerate(grp):
                    if raw[i * 32:(i + 1) * 32] != bytes.fromhex(ch["sha256"]):
                        stop_flag.value = 1
                        with lock:
                            err_box.append(FastRejected("RELEASE_FILE_CHANGED", "A distribution file differs from its signed bytes or SHA-256.", path=name))
                        return

        n_workers = min(len(groups), os.cpu_count() or 1, 12)
        threads = [threading.Thread(target=worker, daemon=True) for _ in range(n_workers)]
        for t in threads:
            t.start()
        for ch in tail:
            if stop_flag.value:
                break
            with view[ch["offset"]:ch["offset"] + ch["bytes"]] as blk:
                if hashlib.sha256(blk).hexdigest() != ch["sha256"]:
                    stop_flag.value = 1
                    with lock:
                        err_box.append(FastRejected("RELEASE_FILE_CHANGED", "A distribution file differs from its signed bytes or SHA-256.", path=name))
                    break
        for t in threads:
            t.join()
        if err_box:
            raise err_box[0]
        return

    # Fallback: direct hashlib per chunk
    for ch in chunks:
        with view[ch["offset"]:ch["offset"] + ch["bytes"]] as blk:
            if hashlib.sha256(blk).hexdigest() != ch["sha256"]:
                raise FastRejected("RELEASE_FILE_CHANGED", "A distribution file differs from its signed bytes or SHA-256.", path=name)


def _request_window_close(pid: int) -> None:
    try:
        user32 = c.WinDLL("user32.dll", winmode=0x800, use_last_error=True)
        enum_cb = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        def cb(hwnd, _):
            owner = w.DWORD()
            user32.GetWindowThreadProcessId(hwnd, c.byref(owner))
            if owner.value == pid:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            return True

        user32.EnumWindows(enum_cb(cb), 0)
    except OSError:
        pass


def verify_and_launch_window(
    root: str | os.PathLike,
    manifest: str | os.PathLike,
    signature: str | os.PathLike,
    *,
    evidence: str | os.PathLike,
    plan_sha256: str,
    manifest_sha256: str,
    build_id: str,
    signer_version: int,
    public_key: bytes,
    libsodium_dll: str | os.PathLike,
    libsodium_sha256: str | None = None,
    expected_binding: dict | None = None,
    new_evidence: bool = True,
    resolution: str = "1280x800",
    timeout: float | None = None,
    user_args: tuple[str, ...] = (),
    profile_dir: str | os.PathLike | None = None,
) -> tuple[dict, dict]:
    """Verify Ed25519 + all 4 distribution files under held locks, persist receipts, and launch windowed."""
    if os.name != "nt":
        raise FastRejected("NOT_VERIFIED", "The Godot windowed launch gate requires a Windows x64 host.")
    if not _valid_resolution(resolution):
        raise FastRejected("INVALID_LAUNCH_OPTIONS", "Window resolution must look like 800x600.")
    if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0):
        raise FastRejected("INVALID_LAUNCH_OPTIONS", "Window timeout must be a positive number of seconds.")
    if not (_is_sha256(plan_sha256) and _is_sha256(manifest_sha256)):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "Independent plan and manifest SHA-256 pins are required.")
    if not isinstance(public_key, (bytes, bytearray)) or len(public_key) != 32:
        raise FastRejected("RELEASE_SIGNER_UNTRUSTED", "A 32-byte trusted Ed25519 public key is required.")

    started_ns = time.perf_counter_ns()
    s_root = _safe_abs_path(root)
    s_manifest = _safe_abs_path(manifest)
    s_sig = _safe_abs_path(signature)
    s_evidence = _safe_abs_path(evidence)
    if not (_disjoint(s_root, s_manifest) and _disjoint(s_root, s_sig) and _disjoint(s_root, s_evidence)):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "Release paths must be disjoint.")
    if new_evidence:
        if os.path.exists(_win_extended(s_evidence)):
            raise FastRejected("OUTPUT_EXISTS", "Choose a new private launch evidence directory.")
        if not (_disjoint(s_evidence, s_manifest) and _disjoint(s_evidence, s_sig)):
            raise FastRejected("RELEASE_MANIFEST_INVALID", "Evidence directory must be disjoint from manifest and signature.")

    s_profile = None
    if profile_dir is not None:
        s_profile = _safe_abs_path(profile_dir)
        for other in (s_root, s_evidence, s_manifest, s_sig):
            if not _disjoint(s_profile, other):
                raise FastRejected("INVALID_LAUNCH_OPTIONS", "Persistent player profile directory must be disjoint from release, manifest and evidence.")

    raw = _read_bounded_regular(s_manifest, MANIFEST_LIMIT, "RELEASE_MANIFEST_INVALID", "The bounded release manifest is missing, unreadable or misplaced.")
    if hashlib.sha256(raw).hexdigest() != manifest_sha256:
        raise FastRejected("RELEASE_MANIFEST_PIN", "The release manifest bytes differ from the independent pin.")
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise FastRejected("RELEASE_MANIFEST_INVALID", "The release manifest is not valid UTF-8 JSON.") from None
    meta, m_signer_ver, chunks_policy = _validate_manifest_and_binding(document, raw, build_id, plan_sha256, expected_binding)
    if m_signer_ver != signer_version:
        raise FastRejected("RELEASE_SIGNER_UNTRUSTED", "The manifest signing version has no independently trusted public key.")

    detached = _read_bounded_regular(s_sig, 64, "RELEASE_SIGNATURE_INVALID", "The detached signature is missing or has the wrong size.")
    if len(detached) != 64:
        raise FastRejected("RELEASE_SIGNATURE_INVALID", "The detached signature must be 64 bytes.")
    sodium = _get_sodium(os.fspath(libsodium_dll), libsodium_sha256)
    signed_msg = RELEASE_DOMAIN + raw
    if sodium.crypto_sign_verify_detached(detached, signed_msg, len(signed_msg), bytes(public_key)) != 0:
        raise FastRejected("RELEASE_SIGNATURE_INVALID", "Ed25519 rejected the manifest in the formal P0 release domain.")

    _verify_candidate_dir(s_root)
    k = _k32()
    dir_h = _open_locked(s_root, directory=True)
    if not dir_h:
        raise FastRejected("RELEASE_FILE_CHANGED", "Could not lock distribution directory.")

    readers: dict[str, object] = {}
    held_mmaps: list[tuple[memoryview, mmap.mmap]] = []
    try:
        for name in FILES:
            fp = os.path.join(s_root, name)
            fh = _open_locked(fp, directory=False)
            if not fh:
                raise FastRejected("RELEASE_FILE_CHANGED", "Could not lock distribution file.", path=name)
            fd = msvcrt.open_osfhandle(fh, os.O_RDONLY | os.O_BINARY)
            readers[name] = os.fdopen(fd, "rb", buffering=0)

        covered = []
        read_calls = 0
        chunk_rows = {row["path"]: row["chunks"] for row in chunks_policy["files"]} if chunks_policy is not None else {}
        for row in document["files"]:
            name = row["path"]
            fobj = readers[name]
            before_st = os.fstat(fobj.fileno())
            size = row["bytes"]
            if before_st.st_size != size:
                raise FastRejected("RELEASE_FILE_CHANGED", "A distribution file size differs from its signed manifest.", path=name)
            c_list = chunk_rows.get(name)
            if c_list is not None and len(c_list) > 1:
                mm = mmap.mmap(fobj.fileno(), size, access=mmap.ACCESS_READ)
                mv = memoryview(mm)
                held_mmaps.append((mv, mm))
                _verify_chunks_mmap(mv, c_list, name)
                covered.append({"path": name, "bytes_hashed": size, "chunks": len(c_list)})
            else:
                fobj.seek(0)
                data = fobj.read(size + 1)
                read_calls += 1
                if len(data) != size or hashlib.sha256(data).hexdigest() != row["sha256"]:
                    raise FastRejected("RELEASE_FILE_CHANGED", "A distribution file differs from its signed bytes or SHA-256.", path=name)
                if c_list is not None and len(c_list) == 1:
                    if hashlib.sha256(data).hexdigest() != c_list[0]["sha256"]:
                        raise FastRejected("RELEASE_FILE_CHANGED", "A distribution file chunk differs from its signed SHA-256.", path=name)
                covered.append({"path": name, "bytes_hashed": size, "chunks": 1 if c_list else 0})
            after_st = os.fstat(fobj.fileno())
            if (after_st.st_size, after_st.st_ino, after_st.st_mtime_ns) != (size, before_st.st_ino, before_st.st_mtime_ns):
                raise FastRejected("RELEASE_FILE_CHANGED", "A distribution file changed during verification.", path=name)
            if not os.path.samestat(after_st, os.lstat(_win_extended(os.path.join(s_root, name)))):
                raise FastRejected("RELEASE_FILE_CHANGED", "A distribution path was replaced during verification.", path=name)

        gate = {
            "status": "VERIFIED",
            "domain": RELEASE_DOMAIN[:-1].decode("ascii"),
            "algorithm": "Ed25519",
            "libsodium": SODIUM_VERSION,
            "build_id": build_id,
            "plan_sha256": plan_sha256,
            "release_utc": document["created_utc"],
            "verified_utc": _utc_now(),
            "manifest_sha256": manifest_sha256,
            "signature_sha256": hashlib.sha256(detached).hexdigest(),
            "protection": meta,
            "files": document["files"],
            "integrity_io": {
                "method": "signed-sha256-chunks-v1",
                "file_streams": len(covered),
                "read_calls": read_calls,
                "bytes_hashed": sum(r["bytes_hashed"] for r in covered),
                "files": covered,
            },
        }
        os.makedirs(_win_extended(s_evidence), exist_ok=True)
        gate_receipt_sha256 = _atomic_write_json(os.path.join(s_evidence, "runtime-gate.json"), gate)
        _verify_candidate_dir(s_root)

        if s_profile is None:
            prof = os.path.join(s_evidence, "runtime-profile")
            os.mkdir(_win_extended(prof))
            tmp_d = prof
            profile_mode = "isolated"
        else:
            prof = s_profile
            os.makedirs(_win_extended(prof), exist_ok=True)
            tmp_d = os.path.join(prof, "tmp")
            os.makedirs(_win_extended(tmp_d), exist_ok=True)
            profile_mode = "persistent"

        env = {
            k_name: v_val for k_name, v_val in os.environ.items()
            if k_name.upper() not in _CHILD_ENV_EXCLUDED and not k_name.upper().startswith("GODOT_")
        }
        env["APPDATA"] = prof
        env["LOCALAPPDATA"] = prof
        env["TEMP"] = tmp_d
        env["TMP"] = tmp_d
        env["TMPDIR"] = tmp_d

        command = [os.path.join(s_root, "trial.exe"), "--windowed", "--resolution", resolution]
        if user_args:
            command.extend(["--", *user_args])
        log_path = os.path.join(s_evidence, "runtime.log")
        begin_ns = time.perf_counter_ns()
        attempt = {
            "mode": "windowed",
            "profile_mode": profile_mode,
            "profile_dir": prof,
            "start_count": 0,
            "argv": command,
            "cwd": s_root,
            "verified_manifest_sha256": manifest_sha256,
            "plan_sha256": plan_sha256,
            "gate_receipt_sha256": gate_receipt_sha256,
            "verification_ms": (begin_ns - started_ns) / 1e6,
        }
        timed_out = False
        with open(_win_extended(log_path), "xb") as log_handle:
            proc = subprocess.Popen(
                command,
                cwd=s_root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
            )
            attempt.update(start_count=1, process_id=proc.pid, started_utc=_utc_now())
            _atomic_write_json(os.path.join(s_evidence, "runtime-spawn.json"), attempt)
            deadline = None if timeout is None else (time.monotonic() + float(timeout))
            while True:
                wait_slice = 0.2
                if deadline is not None:
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        timed_out = True
                        _request_window_close(proc.pid)
                        try:
                            proc.wait(timeout=3.0)
                        except subprocess.TimeoutExpired:
                            proc.terminate()
                            proc.wait(timeout=5.0)
                        break
                    wait_slice = min(wait_slice, rem)
                try:
                    proc.wait(timeout=wait_slice)
                    break
                except subprocess.TimeoutExpired:
                    pass
        attempt.update(
            exit_code=proc.returncode,
            timed_out=timed_out,
            log={"path": "runtime.log", "sha256": _file_sha256(log_path)},
            ended_utc=_utc_now(),
            elapsed_ms=(time.perf_counter_ns() - begin_ns) / 1e6,
            files=document["files"],
        )
        _atomic_write_json(os.path.join(s_evidence, "runtime.json"), attempt)
        _verify_candidate_dir(s_root)
        if proc.returncode != 0:
            raise FastRejected("WINDOW_EXIT_FAILED", f"The verified windowed game exited with code {proc.returncode}.", path=os.path.join(s_evidence, "runtime.json"))
        return gate, attempt
    finally:
        # Strict LIFO cleanup: release memoryviews, close mmaps, close file handles, close dir handle
        for mv, mm in reversed(held_mmaps):
            try:
                mv.release()
            except Exception:
                pass
            try:
                mm.close()
            except Exception:
                pass
        for fobj in reversed(list(readers.values())):
            try:
                fobj.close()
            except Exception:
                pass
        k.CloseHandle(dir_h)
