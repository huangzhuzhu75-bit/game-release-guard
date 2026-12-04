"""One versioned local release-signing lease. Trust is supplied independently."""
from __future__ import annotations

import ctypes
import os
import re
from threading import Lock

from ...operations import Cancelled, GuardError
from ... import core, project_backup
from .._io import Rejected
from .._native import Sodium, _load_library
from ..contracts import IKeyProvider
from ..models import KeyHandle, KeyRequest, KeyVersion, PublicSigningKey, Result

SEED_INPUT = "GRG_RELEASE_SIGNING_SEED_HEX"
VERSION_INPUT = "GRG_RELEASE_SIGNING_KEY_VERSION"
RING = "godot-local"
KEY_ID = "godot-release"
_SODIUM_SHA256 = "cf020c31eb50f0979b040e2711adc59a50ac1a4873ab6bbae44e3f0a1869c5e9"


def signing_backend(path):
    try:
        library = project_backup.safe_path(path)
        if core.file_digest(library) != _SODIUM_SHA256:
            raise OSError("Library does not match its release pin")
        return Sodium(_load_library(library))
    except (GuardError, OSError, AttributeError, ValueError, TypeError):
        raise Rejected("NOT_VERIFIED", "Godot release signing requires the pinned Windows x64 libsodium 1.0.21 DLL.") from None


def signing_version(number):
    if type(number) is not int or not 1 <= number <= 2**31 - 1:
        raise Rejected("KEY_UNAVAILABLE", "Use a positive 31-bit Godot signing key version.")
    return KeyVersion(KEY_ID, number, "sign")


class LocalReleaseSigner(IKeyProvider):
    def __init__(self, sodium, version, material=None):
        self.sodium = sodium
        self.version = signing_version(version)
        self._seed = material
        self._secret = self._public = self._handle = None
        self._lock = Lock()

    @classmethod
    def consume_environment(cls, sodium, version):
        encoded = os.environ.pop(SEED_INPUT, None)
        supplied_version = os.environ.pop(VERSION_INPUT, None)
        if supplied_version != str(version) or encoded is None or not re.fullmatch(r"[0-9A-Fa-f]{64}", encoded) or encoded == "0" * 64:
            raise Rejected("KEY_UNAVAILABLE", "The local release-signing seed or its version is unavailable.")
        return cls(sodium, version, bytearray.fromhex(encoded))

    def resolve_version(self, request, *, operation):
        try:
            operation.check_cancel()
        except Cancelled:
            return Result.failure("CANCELLED", "Release signing cancelled.", "keys")
        if request not in (KeyRequest(RING, KEY_ID, "sign", "build"),
                           KeyRequest(RING, KEY_ID, "sign", "build", self.version.version)):
            return self._unavailable()
        return Result.success(self.version)

    def acquire(self, request, *, operation):
        resolved = self.resolve_version(request, operation=operation)
        if not resolved.ok:
            return resolved
        with self._lock:
            if self._handle is not None or self._seed is None or not isinstance(self.sodium, Sodium):
                return self._unavailable()
            seed = (ctypes.c_ubyte * 32).from_buffer(self._seed)
            private, public = (ctypes.c_ubyte * 64)(), (ctypes.c_ubyte * 32)()
            try:
                self.sodium.seed_keypair(seed, public, private)
            except Rejected as error:
                self.sodium.wipe(private)
                return error.result("keys")
            finally:
                self.sodium.wipe(seed)
                self._seed = None
            self._secret, self._public, self._handle = private, bytes(public), KeyHandle()
            return Result.success(self._handle)

    def public_key(self, version, *, operation):
        operation.check_cancel()
        with self._lock:
            if version != self.version or self._public is None:
                return self._unavailable()
            return Result.success(PublicSigningKey(version, self._public))

    def sign(self, request, *, operation):
        operation.check_cancel()
        with self._lock:
            if self._handle is None or request.handle is not self._handle:
                return self._unavailable()
            try:
                return Result.success(self.sodium.sign(self._secret, request.message))
            except Rejected as error:
                return error.result("keys")

    def _wipe(self):
        if self._seed is not None:
            self._seed[:] = bytes(len(self._seed))
        if self._secret is not None:
            self.sodium.wipe(self._secret)
        self._seed = self._secret = self._public = self._handle = None

    def release(self, handle):
        with self._lock:
            if self._handle is not None and handle is self._handle:
                self._wipe()
        return Result.success(None)

    def close(self):
        with self._lock:
            self._wipe()

    def provision(self, request, *, operation):
        return self._unavailable()

    def derive(self, request, *, operation):
        return self._unavailable()

    def rotate(self, request, *, operation):
        return self._unavailable()

    @staticmethod
    def _unavailable():
        return Result.failure("KEY_UNAVAILABLE", "The local provider only signs with its configured Godot release key version.", "keys")
