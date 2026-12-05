"""Version-pinned in-process GRGPack v1 primitives. No loader fallback."""
from __future__ import annotations

import ctypes as C
from dataclasses import dataclass
from pathlib import Path

from ..operations import GuardError
from ..project_backup import safe_path
from ._io import Rejected
from .models import Result

SODIUM_VERSION = "1.0.21"
ZSTD_VERSION = 10507
LZ4_VERSION = 11000
IO_BLOCK = 128 * 1024

_ptr, _size, _sizep = C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)
_num, _byte, _int = C.c_ulonglong, C.c_ubyte, C.c_int
_nump, _bytep = C.POINTER(_num), C.POINTER(_byte)


@dataclass(frozen=True)
class NativePaths:
    sodium: Path
    zstd: Path
    lz4: Path


def _load_library(value):
    path = safe_path(value)
    if not Path(value).is_absolute() or not path.is_file():
        raise OSError("Explicit local library required")
    return C.CDLL(str(path))


def _bind(lib, signatures):
    for name, (result, *arguments) in signatures.items():
        function = getattr(lib, name)
        function.restype = result
        function.argtypes = arguments


class Sodium:
    def __init__(self, lib):
        self.lib = lib
        _bind(lib, {"sodium_version_string": (C.c_char_p,), "sodium_init": (_int,)})
        if lib.sodium_version_string() != SODIUM_VERSION.encode("ascii") or lib.sodium_init() < 0:
            raise OSError("Unsupported libsodium")
        _bind(lib, {
            "sodium_memzero": (None, _ptr, _size),
            "crypto_kdf_hkdf_sha256_extract": (_int, _ptr, _ptr, _size, _ptr, _size),
            "crypto_kdf_hkdf_sha256_expand": (_int, _ptr, _size, _ptr, _size, _ptr),
            "crypto_sign_seed_keypair": (_int, _ptr, _ptr, _ptr),
            "crypto_sign_detached": (_int, _ptr, _nump, _ptr, _num, _ptr),
            "crypto_sign_verify_detached": (_int, _ptr, _ptr, _num, _ptr),
            "crypto_aead_aes256gcm_is_available": (_int,),
            "crypto_aead_aes256gcm_encrypt": (_int, _ptr, _nump, _ptr, _num, _ptr, _num, _ptr, _ptr, _ptr),
            "crypto_aead_aes256gcm_decrypt": (_int, _ptr, _nump, _ptr, _ptr, _num, _ptr, _num, _ptr, _ptr),
            "crypto_secretstream_xchacha20poly1305_statebytes": (_size,),
            "crypto_secretstream_xchacha20poly1305_init_push": (_int, _ptr, _ptr, _ptr),
            "crypto_secretstream_xchacha20poly1305_push": (_int, _ptr, _ptr, _nump, _ptr, _num, _ptr, _num, _byte),
            "crypto_secretstream_xchacha20poly1305_init_pull": (_int, _ptr, _ptr, _ptr),
            "crypto_secretstream_xchacha20poly1305_pull": (_int, _ptr, _ptr, _nump, _bytep, _ptr, _num, _ptr, _num),
        })

    @property
    def aes_available(self):
        return self.lib.crypto_aead_aes256gcm_is_available() == 1

    def require_aes(self):
        if not self.aes_available:
            raise Rejected("NOT_VERIFIED", "The approved libsodium backend lacks hardware AES-256-GCM support.")

    def wipe(self, buffer):
        self.lib.sodium_memzero(buffer, C.sizeof(buffer))

    def hkdf(self, parent, salt, info, output):
        prk = (_byte * 32)()
        try:
            if (self.lib.crypto_kdf_hkdf_sha256_extract(prk, salt, len(salt), parent, C.sizeof(parent)) != 0
                    or self.lib.crypto_kdf_hkdf_sha256_expand(output, C.sizeof(output), info, len(info), prk) != 0):
                self.wipe(output)
                raise Rejected("KEY_UNAVAILABLE", "Native HKDF derivation failed.")
        finally:
            self.wipe(prk)

    def seed_keypair(self, seed, public, private):
        if self.lib.crypto_sign_seed_keypair(public, private, seed) != 0:
            raise Rejected("KEY_UNAVAILABLE", "Native signing key initialization failed.")

    def sign(self, key, message):
        signature, size = (_byte * 64)(), _num()
        if self.lib.crypto_sign_detached(signature, C.byref(size), message, len(message), key) != 0 or size.value != 64:
            raise Rejected("SIGN_FAILED", "Native Ed25519 signing failed.")
        return bytes(signature)

    def verify(self, public, message, signature):
        return (len(public) == 32 and len(signature) == 64
                and self.lib.crypto_sign_verify_detached(signature, message, len(message), public) == 0)

    def aes_encrypt(self, key, nonce, data, aad):
        self.require_aes()
        out, size = (_byte * (len(data) + 16))(), _num()
        code = self.lib.crypto_aead_aes256gcm_encrypt(out, C.byref(size), data, len(data), aad, len(aad), None, nonce, key)
        if code != 0 or size.value != len(out):
            raise Rejected("PACK_ENCRYPT_FAILED", "AES-256-GCM encryption failed.")
        return bytes(out)

    def aes_decrypt(self, key, nonce, data, aad):
        self.require_aes()
        out, size = (_byte * (len(data) - 16))(), _num()
        try:
            code = self.lib.crypto_aead_aes256gcm_decrypt(out, C.byref(size), None, data, len(data), aad, len(aad), nonce, key)
            if code != 0 or size.value != len(out):
                raise Rejected("PACK_AUTH_FAILED", "AES-256-GCM authentication failed.")
            return bytes(out)
        finally:
            self.wipe(out)

    def stream_state(self):
        return (_byte * self.lib.crypto_secretstream_xchacha20poly1305_statebytes())()

    def stream_start(self, state, key, header=None):
        if header is None:
            wire = (_byte * 24)()
            if self.lib.crypto_secretstream_xchacha20poly1305_init_push(state, wire, key) != 0:
                raise Rejected("PACK_ENCRYPT_FAILED", "SecretStream could not start.")
            return bytes(wire)
        if self.lib.crypto_secretstream_xchacha20poly1305_init_pull(state, header, key) != 0:
            raise Rejected("PACK_AUTH_FAILED", "SecretStream header was rejected.")

    def stream_push(self, state, data, aad, tag):
        out, size = (_byte * (len(data) + 17))(), _num()
        code = self.lib.crypto_secretstream_xchacha20poly1305_push(state, out, C.byref(size), data, len(data), aad, len(aad), tag)
        if code != 0 or size.value != len(out):
            raise Rejected("PACK_ENCRYPT_FAILED", "SecretStream encryption failed.")
        return bytes(out)

    def stream_pull(self, state, data, aad):
        out, size, tag = (_byte * (len(data) - 17))(), _num(), _byte()
        try:
            code = self.lib.crypto_secretstream_xchacha20poly1305_pull(
                state, out, C.byref(size), C.byref(tag), data, len(data), aad, len(aad))
            if code != 0 or size.value != len(out):
                raise Rejected("PACK_AUTH_FAILED", "SecretStream authentication failed.")
            return bytes(out), tag.value
        finally:
            self.wipe(out)


class _ZstdInput(C.Structure):
    _fields_ = [("src", _ptr), ("size", _size), ("pos", _size)]


class _ZstdOutput(C.Structure):
    _fields_ = [("dst", _ptr), ("size", _size), ("pos", _size)]


def _zstd_header(data):
    if len(data) < 6 or data[:4] != b"\x28\xb5\x2f\xfd" or data[4] & 3:
        raise Rejected("PACK_INVALID", "Expected one standard Zstd frame without a dictionary.")
    descriptor = data[4]
    if descriptor & 0x20:
        count = (1, 2, 4, 8)[descriptor >> 6]
        window = int.from_bytes(data[5:5 + count], "little") + (256 if count == 2 else 0)
    else:
        base = 1 << (10 + (data[5] >> 3))
        window = base + (base // 8) * (data[5] & 7)
    if window > 8 * 1024**2:
        raise Rejected("PACK_INVALID", "Zstd window exceeds 8 MiB.")


def _lz4_header(data):
    if len(data) < 7 or data[:4] != b"\x04\x22\x4d\x18" or data[4] & 1 or not 4 <= (data[5] >> 4) <= 7:
        raise Rejected("PACK_INVALID", "Expected one LZ4 frame without a dictionary and blocks at most 4 MiB.")


class Zstd:
    def __init__(self, lib):
        self.lib = lib
        _bind(lib, {"ZSTD_versionNumber": (C.c_uint,)})
        if lib.ZSTD_versionNumber() != ZSTD_VERSION:
            raise OSError("Unsupported Zstd")
        _bind(lib, {
            "ZSTD_isError": (C.c_uint, _size),
            "ZSTD_createCCtx": (_ptr,), "ZSTD_freeCCtx": (_size, _ptr),
            "ZSTD_CCtx_setParameter": (_size, _ptr, _int, _int),
            "ZSTD_CCtx_setPledgedSrcSize": (_size, _ptr, _num),
            "ZSTD_compressStream2": (_size, _ptr, C.POINTER(_ZstdOutput), C.POINTER(_ZstdInput), _int),
            "ZSTD_createDCtx": (_ptr,), "ZSTD_freeDCtx": (_size, _ptr),
            "ZSTD_DCtx_setParameter": (_size, _ptr, _int, _int),
            "ZSTD_decompressStream": (_size, _ptr, C.POINTER(_ZstdOutput), C.POINTER(_ZstdInput)),
        })

    def _checked(self, code):
        if self.lib.ZSTD_isError(code):
            raise Rejected("PACK_INVALID", "Zstd rejected the bounded stream.")
        return code

    def compress(self, blocks, size, emit):
        lib = self.lib
        context = lib.ZSTD_createCCtx()
        if not context:
            raise Rejected("PACK_ENCRYPT_FAILED", "Zstd context is unavailable.")
        try:
            self._checked(lib.ZSTD_CCtx_setParameter(context, 100, 3))  # ZSTD_c_compressionLevel
            self._checked(lib.ZSTD_CCtx_setParameter(context, 101, 23))  # ZSTD_c_windowLog
            self._checked(lib.ZSTD_CCtx_setPledgedSrcSize(context, size))
            output = C.create_string_buffer(IO_BLOCK)
            for data in blocks:
                source = _ZstdInput(C.cast(C.c_char_p(data), _ptr), len(data), 0)
                while source.pos < source.size:
                    target = _ZstdOutput(C.addressof(output), len(output), 0)
                    self._checked(lib.ZSTD_compressStream2(context, C.byref(target), C.byref(source), 0))
                    emit(output[:target.pos])
            source = _ZstdInput(None, 0, 0)
            remaining = 1
            while remaining:
                target = _ZstdOutput(C.addressof(output), len(output), 0)
                remaining = self._checked(lib.ZSTD_compressStream2(context, C.byref(target), C.byref(source), 2))
                emit(output[:target.pos])
        finally:
            lib.ZSTD_freeCCtx(context)

    def decompress(self, blocks, emit):
        lib = self.lib
        context = lib.ZSTD_createDCtx()
        if not context:
            raise Rejected("PACK_INVALID", "Zstd context is unavailable.")
        try:
            self._checked(lib.ZSTD_DCtx_setParameter(context, 100, 23))  # ZSTD_d_windowLogMax
            output = C.create_string_buffer(IO_BLOCK)
            remaining, first = 1, True
            for data in blocks:
                if remaining == 0:
                    raise Rejected("PACK_INVALID", "Unexpected data after the Zstd frame.")
                if first:
                    _zstd_header(data)
                    first = False
                source = _ZstdInput(C.cast(C.c_char_p(data), _ptr), len(data), 0)
                while True:
                    start = source.pos
                    target = _ZstdOutput(C.addressof(output), len(output), 0)
                    remaining = self._checked(lib.ZSTD_decompressStream(context, C.byref(target), C.byref(source)))
                    emit(output[:target.pos])
                    if remaining == 0 and source.pos != source.size:
                        raise Rejected("PACK_INVALID", "Unexpected data after the Zstd frame.")
                    if remaining == 0 or (source.pos == source.size and target.pos < target.size):
                        break
                    if source.pos == start and target.pos == 0:
                        raise Rejected("PACK_INVALID", "Zstd decoder stopped making progress.")
            if remaining:
                raise Rejected("PACK_TRUNCATED", "Zstd frame is incomplete.")
        finally:
            lib.ZSTD_freeDCtx(context)


class Lz4:
    def __init__(self, lib):
        self.lib = lib
        _bind(lib, {"LZ4_versionNumber": (_int,)})
        if lib.LZ4_versionNumber() != LZ4_VERSION:
            raise OSError("Unsupported LZ4")
        _bind(lib, {
            "LZ4F_isError": (C.c_uint, _size),
            "LZ4F_createCompressionContext": (_size, C.POINTER(_ptr), C.c_uint),
            "LZ4F_freeCompressionContext": (_size, _ptr),
            "LZ4F_compressBegin": (_size, _ptr, _ptr, _size, _ptr),
            "LZ4F_compressBound": (_size, _size, _ptr),
            "LZ4F_compressUpdate": (_size, _ptr, _ptr, _size, _ptr, _size, _ptr),
            "LZ4F_compressEnd": (_size, _ptr, _ptr, _size, _ptr),
            "LZ4F_createDecompressionContext": (_size, C.POINTER(_ptr), C.c_uint),
            "LZ4F_freeDecompressionContext": (_size, _ptr),
            "LZ4F_decompress": (_size, _ptr, _ptr, _sizep, _ptr, _sizep, _ptr),
        })

    def _checked(self, code):
        if self.lib.LZ4F_isError(code):
            raise Rejected("PACK_INVALID", "LZ4 rejected the bounded stream.")
        return code

    def compress(self, blocks, size, emit):
        lib = self.lib
        context = _ptr()
        self._checked(lib.LZ4F_createCompressionContext(C.byref(context), 100))  # LZ4F_VERSION
        try:
            output = C.create_string_buffer(self._checked(lib.LZ4F_compressBound(IO_BLOCK, None)))
            emit(output[:self._checked(lib.LZ4F_compressBegin(context, output, len(output), None))])
            for data in blocks:
                count = self._checked(lib.LZ4F_compressUpdate(context, output, len(output), data, len(data), None))
                emit(output[:count])
            emit(output[:self._checked(lib.LZ4F_compressEnd(context, output, len(output), None))])
        finally:
            lib.LZ4F_freeCompressionContext(context)

    def decompress(self, blocks, emit):
        lib = self.lib
        context = _ptr()
        self._checked(lib.LZ4F_createDecompressionContext(C.byref(context), 100))
        try:
            output = C.create_string_buffer(IO_BLOCK)
            remaining, first = 1, True
            for data in blocks:
                if remaining == 0:
                    raise Rejected("PACK_INVALID", "Unexpected data after the LZ4 frame.")
                if first:
                    _lz4_header(data)
                    first = False
                source = C.c_char_p(data)
                position = 0
                while True:
                    available, written = _size(len(data) - position), _size(len(output))
                    location = _ptr(C.cast(source, _ptr).value + position)
                    remaining = self._checked(lib.LZ4F_decompress(context, output, C.byref(written), location,
                                                                C.byref(available), None))
                    position += available.value
                    emit(output[:written.value])
                    if remaining == 0:
                        if position != len(data):
                            raise Rejected("PACK_INVALID", "Unexpected data after the LZ4 frame.")
                        break
                    if position == len(data) and written.value < len(output):
                        break
                    if not available.value and not written.value:
                        raise Rejected("PACK_INVALID", "LZ4 decoder stopped making progress.")
            if remaining:
                raise Rejected("PACK_TRUNCATED", "LZ4 frame is incomplete.")
        finally:
            lib.LZ4F_freeDecompressionContext(context)


class NativeBackends:
    def __init__(self, sodium, zstd, lz4):
        self.sodium = sodium
        self.codecs = {1: zstd, 2: lz4}

    @classmethod
    def approved(cls, value):
        return (isinstance(value, cls) and isinstance(value.sodium, Sodium)
                and isinstance(value.codecs.get(1), Zstd) and isinstance(value.codecs.get(2), Lz4))

    @classmethod
    def load(cls, paths: NativePaths | None):
        try:
            if paths is None:
                raise OSError("Explicit approved paths required")
            return Result.success(cls(Sodium(_load_library(paths.sodium)), Zstd(_load_library(paths.zstd)),
                                      Lz4(_load_library(paths.lz4))))
        except (OSError, AttributeError, TypeError, ValueError, GuardError):
            return Result.failure("NOT_VERIFIED", "GRGPack v1 requires approved local libsodium 1.0.21, Zstd 1.5.7 and LZ4 1.10.0.",
                                  "backend")
