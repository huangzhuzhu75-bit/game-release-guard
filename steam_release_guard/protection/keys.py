"""Local TEST-ONLY KeyRing for P0. Production key sources are interface-only."""
from __future__ import annotations

import ctypes
import struct
import threading
from dataclasses import dataclass, field

from ..advanced.integrity import build_id
from ..operations import Cancelled, GuardError
from ._io import Rejected
from .contracts import IKeyProvider
from .models import DeriveKeyRequest, KeyHandle, KeyRequest, KeyVersion, PublicSigningKey, Result, SignRequest
from .profile import ID, SLUG

TEST_ONLY_RING = "fixture-ring"
TEST_ONLY_ASSET = KeyVersion("fixture-project", 1, "asset")
TEST_ONLY_SIGNER = KeyVersion("fixture-signer", 1, "sign")
_ZERO = bytes(32)
_WRONG_KEY = "No matching lease for the requested key purpose, identity and scope."


def encode_text(value):
    data = value.encode("utf-8")
    return struct.pack("<H", len(data)) + data


@dataclass(frozen=True)
class _Lease:
    version: KeyVersion
    level: str
    access: str
    buffer: object = field(repr=False)
    project_id: str | None = None
    build_id: str | None = None


class FixtureKeyProvider(IKeyProvider):
    """Use only on Noop synthetic data. The fixed fixture materials are public."""

    def __init__(self, sodium):
        self._sodium = sodium
        self._leases = {}
        self._lock = threading.RLock()

    def _unavailable(self):
        return Result.failure("NOT_VERIFIED", "TEST-ONLY key operations require the approved native backend.", "keys")

    def resolve_version(self, request: KeyRequest, *, operation) -> Result[KeyVersion]:
        try:
            operation.check_cancel()
            version = {"asset": TEST_ONLY_ASSET, "sign": TEST_ONLY_SIGNER}.get(request.purpose)
            if (version is None or request.keyring_ref != TEST_ONLY_RING or request.key_ref != version.key_id
                    or request.access not in {"build", "read"}
                    or (request.version is not None and (type(request.version) is not int or request.version != version.version))):
                return Result.failure("KEY_UNAVAILABLE", _WRONG_KEY, "keys")
            return Result.success(version)
        except Cancelled:
            return Result.failure("CANCELLED", "Key operation cancelled.", "keys")
        except (AttributeError, TypeError):
            return Result.failure("KEY_UNAVAILABLE", _WRONG_KEY, "keys")

    def provision(self, request, *, operation) -> Result[KeyVersion]:
        return Result.failure("KEY_UNAVAILABLE", "P0 fixture key provisioning is disabled.", "keys")

    def rotate(self, request, *, operation) -> Result[KeyVersion]:
        return Result.failure("KEY_UNAVAILABLE", "P0 fixture key rotation is disabled.", "keys")

    def _allocate_signer(self, private):
        seed = (ctypes.c_ubyte * 32)(*range(0x20, 0x40))  # TEST-ONLY, never a production seed
        public = (ctypes.c_ubyte * 32)()
        try:
            self._sodium.seed_keypair(seed, public, private)
            return bytes(public)
        finally:
            self._sodium.wipe(seed)

    def acquire(self, request: KeyRequest, *, operation) -> Result[KeyHandle]:
        resolved = self.resolve_version(request, operation=operation)
        if not resolved.ok:
            return resolved
        if self._sodium is None:
            return self._unavailable()
        version = resolved.value
        try:
            if version.purpose == "asset":
                buffer = (ctypes.c_ubyte * 32)(*range(32))  # TEST-ONLY, never a production master
                level = "master"
            else:
                buffer = (ctypes.c_ubyte * 64)()
                try:
                    self._allocate_signer(buffer)
                except BaseException:
                    self._sodium.wipe(buffer)
                    raise
                level = "sign"
            handle = KeyHandle()
            with self._lock:
                self._leases[handle] = _Lease(version, level, request.access, buffer)
            return Result.success(handle)
        except Exception:
            return Result.failure("KEY_UNAVAILABLE", "Fixture key initialization failed.", "keys")

    def _lease(self, handle, level, access=None):
        lease = self._leases.get(handle)
        if lease is None or lease.level != level or (access is not None and lease.access != access):
            raise Rejected("KEY_UNAVAILABLE", _WRONG_KEY)
        return lease

    def _derivation(self, request, parent):
        project, build = request.project_id, request.build_id
        resource = (request.pack_id, request.file_id, request.type, request.suite)
        if not isinstance(project, str) or not ID.fullmatch(project):
            raise Rejected("KEY_UNAVAILABLE", _WRONG_KEY)
        if request.level == "project" and build is None and all(item is None for item in resource):
            version = parent.version
            return _ZERO, (b"GRGPack-project-v1\x00" + encode_text(project) + encode_text(version.key_id)
                           + struct.pack("<I", version.version))
        if parent.project_id != project:
            raise Rejected("KEY_UNAVAILABLE", _WRONG_KEY)
        build_id(build)
        if request.level == "build" and all(item is None for item in resource):
            return _ZERO, b"GRGPack-build-v1\x00" + encode_text(build)
        pack, identifier, kind, suite = resource
        if (request.level == "resource" and parent.build_id == build and type(pack) is bytes and len(pack) == 16
                and isinstance(identifier, str) and ID.fullmatch(identifier) and isinstance(kind, str) and SLUG.fullmatch(kind)
                and type(suite) is int and suite in {1, 2}):
            return pack, b"GRGPack-resource-v1\x00" + encode_text(identifier) + encode_text(kind) + bytes([suite])
        raise Rejected("KEY_UNAVAILABLE", _WRONG_KEY)

    def derive(self, request: DeriveKeyRequest, *, operation) -> Result[KeyHandle]:
        if self._sodium is None:
            return self._unavailable()
        try:
            operation.check_cancel()
            with self._lock:
                parent = self._lease(request.parent, {"project": "master", "build": "project", "resource": "build"}[request.level])
                salt, info = self._derivation(request, parent)
                buffer = (ctypes.c_ubyte * 32)()
                try:
                    self._sodium.hkdf(parent.buffer, salt, info, buffer)
                    handle = KeyHandle()
                    self._leases[handle] = _Lease(parent.version, request.level, parent.access, buffer,
                                                  request.project_id, request.build_id)
                except BaseException:
                    self._sodium.wipe(buffer)
                    raise
            return Result.success(handle)
        except Cancelled:
            return Result.failure("CANCELLED", "Key operation cancelled.", "keys")
        except Exception:
            return Result.failure("KEY_UNAVAILABLE", _WRONG_KEY, "keys")

    def public_key(self, version: KeyVersion, *, operation) -> Result[PublicSigningKey]:
        if self._sodium is None:
            return self._unavailable()
        try:
            operation.check_cancel()
            if version != TEST_ONLY_SIGNER or type(version.version) is not int:
                raise Rejected("KEY_UNAVAILABLE", _WRONG_KEY)
            private = (ctypes.c_ubyte * 64)()
            try:
                return Result.success(PublicSigningKey(version, self._allocate_signer(private)))
            finally:
                self._sodium.wipe(private)
        except Cancelled:
            return Result.failure("CANCELLED", "Key operation cancelled.", "keys")
        except Exception:
            return Result.failure("KEY_UNAVAILABLE", _WRONG_KEY, "keys")

    def sign(self, request: SignRequest, *, operation) -> Result[bytes]:
        if self._sodium is None:
            return self._unavailable()
        try:
            operation.check_cancel()
            with self._lock:
                lease = self._lease(request.handle, "sign", "build")
                return Result.success(self._sodium.sign(lease.buffer, request.message))
        except Rejected as exc:
            return exc.result("keys")
        except Cancelled:
            return Result.failure("CANCELLED", "Key operation cancelled.", "keys")
        except Exception:
            return Result.failure("SIGN_FAILED", "Fixture signing failed.", "keys")

    def release(self, handle: KeyHandle) -> Result[None]:
        try:
            with self._lock:
                if (lease := self._leases.get(handle)) is not None:
                    self._sodium.wipe(lease.buffer)
                    del self._leases[handle]
            return Result.success(None)
        except Exception:
            return Result.failure("KEY_UNAVAILABLE", "Fixture key release failed.", "keys")

    def _build_version(self, handle, identity, access):
        with self._lock:
            lease = self._lease(handle, "build", access)
            if (lease.project_id, lease.build_id) != (identity.project_id, identity.build_id):
                raise Rejected("KEY_UNAVAILABLE", _WRONG_KEY)
            return lease.version

    def _signer_version(self, handle):
        with self._lock:
            return self._lease(handle, "sign", "build").version

    def _aes(self, handle, nonce, data, aad, *, decrypt=False):
        with self._lock:
            lease = self._lease(handle, "resource", "read" if decrypt else "build")
            function = self._sodium.aes_decrypt if decrypt else self._sodium.aes_encrypt
            return function(lease.buffer, nonce, data, aad)

    def _start_stream(self, handle, state, header=None):
        with self._lock:
            lease = self._lease(handle, "resource", "read" if header is not None else "build")
            return self._sodium.stream_start(state, lease.buffer, header)
