"""Local, single-use asset leases for the Windows Godot trial."""
from __future__ import annotations

import os
import re
from contextlib import contextmanager
from threading import Lock

from ...operations import Cancelled
from .._io import Rejected
from ..contracts import IKeyProvider
from ..models import KeyHandle, KeyRequest, KeyVersion, Result

KEY_INPUT = "GRG_GODOT_ASSET_KEY_HEX"
VERSION_INPUT = "GRG_GODOT_ASSET_KEY_VERSION"
COMPILE_KEY = "SCRIPT_AES256_ENCRYPTION_KEY"
EXPORT_KEY = "GODOT_SCRIPT_ENCRYPTION_KEY"
_RING = "godot-local"
_KEY_ID = "godot-pck"
_CHILD_ENV_EXCLUDED = {KEY_INPUT, VERSION_INPUT, COMPILE_KEY, EXPORT_KEY,
                       "GRG_RELEASE_SIGNING_SEED_HEX", "GRG_RELEASE_SIGNING_KEY_VERSION"}


def child_environment():
    return {name: value for name, value in os.environ.items()
            if name.upper() not in _CHILD_ENV_EXCLUDED}


def key_request(version):
    return KeyRequest(_RING, _KEY_ID, "asset", "build", version)


def key_version(version):
    if type(version) is not int or not 1 <= version <= 2**31 - 1:
        raise Rejected("KEY_UNAVAILABLE", "Godot requires a positive 31-bit asset key version.")
    return KeyVersion(_KEY_ID, version, "asset")


class LocalGodotKeyProvider(IKeyProvider):
    """Consume an ephemeral build input. The provider issues at most one lease."""

    def __init__(self, version, material):
        self._version = key_version(version)
        if not isinstance(material, bytearray):
            raise TypeError("Godot asset lease storage requires a mutable byte buffer.")
        self._material = material
        self._handle = None
        self._lock = Lock()

    @classmethod
    def consume_environment(cls, version):
        encoded = os.environ.pop(KEY_INPUT, None)
        supplied_version = os.environ.pop(VERSION_INPUT, None)
        key_version(version)
        if supplied_version is None or encoded is None:
            raise Rejected("KEY_UNAVAILABLE", "The versioned Godot asset key input is missing.")
        if supplied_version != str(version):
            raise Rejected("KEY_UNAVAILABLE", "Godot asset key input does not match the approved version.")
        if re.fullmatch(r"[0-9A-Fa-f]{64}", encoded) is None or encoded == "0" * 64:
            raise Rejected("KEY_UNAVAILABLE", "Godot requires a nonzero 32-byte local asset key input.")
        return cls(version, bytearray.fromhex(encoded))

    def resolve_version(self, request, *, operation):
        try:
            operation.check_cancel()
        except Cancelled:
            return Result.failure("CANCELLED", "Godot key operation cancelled.", "keys")
        if (not isinstance(request, KeyRequest) or type(request.version) is not int
                or request != key_request(self._version.version)):
            return Result.failure("KEY_UNAVAILABLE", "Godot asset lease purpose, scope or version mismatch.", "keys")
        return Result.success(self._version)

    def acquire(self, request, *, operation):
        resolved = self.resolve_version(request, operation=operation)
        if not resolved.ok:
            return resolved
        with self._lock:
            if (self._handle is not None or self._material is None
                    or len(self._material) != 32 or not any(self._material)):
                return Result.failure("KEY_UNAVAILABLE", "Godot asset lease is unavailable or already consumed.", "keys")
            self._handle = KeyHandle()
            return Result.success(self._handle)

    def _view(self, handle):
        if handle is None or handle is not self._handle:
            raise Rejected("KEY_UNAVAILABLE", "No active Godot asset lease.")
        return memoryview(self._material).toreadonly()

    def _wipe(self):
        if self._material is not None:
            self._material[:] = bytes(len(self._material))
        self._material = self._handle = None

    def close(self):
        with self._lock:
            self._wipe()

    def release(self, handle):
        with self._lock:
            if handle is not None and handle is self._handle:
                self._wipe()
        return Result.success(None)

    def provision(self, request, *, operation):
        return self._unsupported()

    def derive(self, request, *, operation):
        return self._unsupported()

    def rotate(self, request, *, operation):
        return self._unsupported()

    def public_key(self, version, *, operation):
        return self._unsupported()

    def sign(self, request, *, operation):
        return self._unsupported()

    @staticmethod
    def _unsupported():
        return Result.failure("KEY_UNAVAILABLE", "The local Godot provider only leases a versioned PCK asset key.", "keys")


@contextmanager
def asset_lease(provider, version, operation):
    request = key_request(version.version)
    resolved = provider.resolve_version(request, operation=operation)
    if not resolved.ok:
        raise Rejected(resolved.error.code, resolved.error.message)
    if resolved.value != version:
        raise Rejected("KEY_UNAVAILABLE", "The provider returned a different Godot asset key version.")
    acquired = provider.acquire(request, operation=operation)
    if not acquired.ok:
        raise Rejected(acquired.error.code, acquired.error.message)
    handle = acquired.value
    try:
        operation.check_cancel()
        with provider._view(handle) as material:
            yield material
    finally:
        released = provider.release(handle)
        if not released.ok:
            raise Rejected("KEY_UNAVAILABLE", "Godot asset lease release failed.")
