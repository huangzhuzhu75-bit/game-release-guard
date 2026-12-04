"""GRGPack v1: bounded, authenticated local resource containers."""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import tempfile
from contextlib import closing, nullcontext
from dataclasses import asdict, fields, replace
from fnmatch import fnmatchcase

from .. import core, project_backup
from ..advanced.integrity import build_id
from ..operations import Cancelled, GuardError
from ._io import Rejected, file_ref, new_file
from ._native import IO_BLOCK
from .contracts import IAssetEncryptor
from .keys import encode_text
from .models import (
    AssetManifest, AssetPlan, AssetRecord, ClassifiedAsset, DecryptRequest, DeriveKeyRequest,
    EncryptedAssets, EncryptRequest, KeyVersion, Result, SealPackRequest, SignRequest,
    UnsignedPack, VerifiedResource,
)
from .profile import ID, SLUG, bounded_json_depth, canonical_json, pack_policy_valid, resource_pattern

MAGIC = b"GRGPACK\x00"
HEADER = struct.Struct("<8sHHIQ")
SIGN_DOMAIN = b"GRGPack-v1\x00"
RELEASE_DOMAIN = b"GRGRelease-v1\x00"
MAX_MANIFEST = 8 * 1024**2
MAX_BODY = 1024**4
MAX_ENTRIES = 100_000
CODECS = {"zstd": 1, "lz4": 2}
AES, STREAM = 1, 2
TAG_MESSAGE, TAG_FINAL = 0, 3
HEX_SHA = re.compile(r"[0-9a-f]{64}")
HEX_PACK = re.compile(r"[0-9a-f]{32}")
_MANIFEST_FIELDS = {field.name for field in fields(AssetManifest)}
_RECORD_FIELDS = {field.name for field in fields(AssetRecord)}


def _reject(message="Invalid GRGPack v1 data."):
    raise Rejected("PACK_INVALID", message)


def _bounded_int(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _token(value, pattern=ID):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _identity(identity):
    if not _token(identity.project_id) or type(identity.pack_id) is not bytes or len(identity.pack_id) != 16:
        _reject("Invalid expected pack identity.")
    build_id(identity.build_id)


def _version(version, purpose):
    return (isinstance(version, KeyVersion) and version.purpose == purpose and _token(version.key_id)
            and _bounded_int(version.version, 1, 2**32 - 1))


def _suite(plain, encoded, policy):
    return AES if max(plain, encoded) <= policy.small_file_max_bytes else STREAM


def _layout(suite, encoded, chunk_bytes):
    if suite == AES:
        return 1, encoded + 28
    chunks = (encoded + chunk_bytes - 1) // chunk_bytes
    return chunks, 24 + encoded + 21 * chunks


def _nonce(identity, ordinal):
    return identity.pack_id[:4] + struct.pack("<Q", ordinal)


def _aad(identity, manifest, record, index, size):
    return (b"GRGPack-AAD-v1\x00" + encode_text(identity.project_id) + encode_text(identity.build_id)
            + identity.pack_id + encode_text(record.file_id) + encode_text(record.type)
            + encode_text(manifest.enc_key_id)
            + struct.pack("<IBBQQIII", manifest.enc_key_version, record.suite, record.codec,
                          record.plain_size, record.encoded_size, manifest.chunk_bytes, index, size))


def _exact(handle, size):
    data = handle.read(size)
    if len(data) != size:
        raise Rejected("PACK_TRUNCATED", "GRGPack ended before the declared data.")
    return data


def _local(path, root):
    value = project_backup.safe_path(path)
    if value == root or not value.is_relative_to(root):
        _reject("Pack input or output is outside its registered directory.")
    return value


def _roots(workspace):
    roots = tuple(project_backup.safe_path(p) for p in (
        workspace.project.root, workspace.build_root, workspace.evidence_root, workspace.candidate_root))
    for index, root in enumerate(roots):
        for previous in roots[:index]:
            project_backup.disjoint(root, previous)
    return roots


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _reject("Duplicate GRGPack Manifest field.")
        result[key] = value
    return result


def _unsigned_number(_):
    _reject("Manifest numbers must be bounded integers.")


def _manifest_json(raw):
    text = raw.decode("utf-8")
    bounded_json_depth(text, 4, compact=True)
    return json.loads(text, object_pairs_hook=_object, parse_float=_unsigned_number, parse_constant=_unsigned_number)


def _checked_manifest(data, body_size, expected, *, policy=None):
    if not isinstance(data, dict) or data.keys() != _MANIFEST_FIELDS:
        _reject("Invalid GRGPack Manifest fields.")
    if (data["project_id"], data["build_id"], data["pack_id"]) != (
            expected.project_id, expected.build_id, expected.pack_id.hex()):
        raise Rejected("PACK_IDENTITY_MISMATCH", "GRGPack identity does not match the trusted expectation.")
    if (not _token(data["enc_key_id"]) or not _bounded_int(data["enc_key_version"], 1, 2**32 - 1)
            or not _token(data["sign_key_id"]) or not _bounded_int(data["sign_key_version"], 1, 2**32 - 1)):
        _reject("Invalid GRGPack key version metadata.")
    chunk = data["chunk_bytes"]
    if not _bounded_int(chunk, 65536, 8388608) or chunk % 65536 or (policy is not None and chunk != policy.chunk_bytes):
        _reject("Invalid GRGPack chunk size.")
    if not isinstance(data["entries"], (list, tuple)) or not 1 <= len(data["entries"]) <= MAX_ENTRIES:
        _reject("Invalid GRGPack resource count.")

    previous, offset, entries = "", 0, []
    for entry in data["entries"]:
        if not isinstance(entry, dict) or entry.keys() != _RECORD_FIELDS:
            _reject("Invalid GRGPack resource fields.")
        record = AssetRecord(**entry)
        if (not _token(record.file_id) or record.file_id <= previous or not _token(record.type, SLUG)
                or not _token(record.cipher_sha256, HEX_SHA) or not _bounded_int(record.suite, AES, STREAM)
                or not _bounded_int(record.codec, 1, 2) or not _bounded_int(record.plain_size, 0, MAX_BODY)
                or not _bounded_int(record.encoded_size, 1, MAX_BODY)
                or not _bounded_int(record.offset, 0, MAX_BODY) or record.offset != offset
                or not _bounded_int(record.wire_size, 1, MAX_BODY)
                or not _bounded_int(record.chunk_count, 1, 2**32 - 1)):
            _reject("Invalid GRGPack resource metadata or order.")
        if record.suite == AES and max(record.plain_size, record.encoded_size) > 8388608:
            _reject("AES-GCM resource exceeds the v1 size limit.")
        if policy is not None and (record.codec != CODECS[policy.compression]
                                  or record.suite != _suite(record.plain_size, record.encoded_size, policy)):
            _reject("GRGPack algorithms do not match the requested policy.")
        if _layout(record.suite, record.encoded_size, chunk) != (record.chunk_count, record.wire_size):
            _reject("GRGPack record framing does not match its declared sizes.")
        previous, offset = record.file_id, offset + record.wire_size
        entries.append(record)
    if offset != body_size:
        _reject("GRGPack records do not cover the declared body.")
    return AssetManifest(**{**data, "entries": tuple(entries)})


def _failure(error, phase):
    if isinstance(error, Cancelled):
        return Result.failure("CANCELLED", "GRGPack operation cancelled.", phase)
    if isinstance(error, Rejected):
        return error.result(phase)
    if isinstance(error, FileExistsError):
        return Result.failure("OUTPUT_EXISTS", "Choose a new output file.", phase)
    if isinstance(error, OSError):
        return Result.failure("PACK_IO_FAILED", "GRGPack could not read or write its local files.", phase)
    return Result.failure("PACK_INVALID", "Invalid GRGPack inputs or bounded data.", phase)


class GRGPack(IAssetEncryptor):
    """The registry is a persistent, private directory shared by writers for this KeyRing."""

    def __init__(self, backends, keys, *, registry_root=None, cache_root=None):
        self._backends = backends
        self._keys = keys
        self._registry = registry_root
        self._cache = cache_root

    def classify(self, request, *, operation) -> Result[AssetPlan]:
        try:
            root = project_backup.safe_path(request.project.root)
            policy = request.policy
            if (policy.mode not in {"grgpack", "engine-native", "disabled"}
                    or any(not resource_pattern(rule.pattern) or rule.classification not in {"high_value", "ordinary"}
                           or not _token(rule.type, SLUG) for rule in policy.rules)):
                _reject("Invalid resource classification policy.")
            seen, paths, entries = set(), set(), []
            for asset in request.inputs:
                operation.check_cancel()
                name = project_backup.relative_name(asset.relative_path)
                path = _local(asset.source.path, root)
                if (not _token(asset.file_id) or not _token(asset.type, SLUG) or asset.file_id in seen
                        or name.casefold() in paths or path != core.local_path(root, name)
                        or not path.is_file() or path.stat().st_size != asset.source.size
                        or not _token(asset.source.sha256, HEX_SHA)):
                    _reject("Invalid, repeated or unbound asset input.")
                seen.add(asset.file_id)
                paths.add(name.casefold())
                matches = [(index, rule) for index, rule in enumerate(policy.rules) if fnmatchcase(name, rule.pattern)]
                if len(matches) > 1 or (matches and matches[0][1].type != asset.type):
                    _reject("Ambiguous resource classification or type.")
                index, classification = None, "ordinary"
                if matches:
                    index, rule = matches[0]
                    classification = rule.classification
                entries.append(ClassifiedAsset(asset.file_id, asset.type, name, asset.source, classification, index))
            if policy.mode != "disabled" and not any(entry.classification == "high_value" for entry in entries):
                _reject("Resource protection requires a selected high-value asset.")
            return Result.success(AssetPlan(tuple(entries)))
        except Exception as error:
            return _failure(error, "classification")

    def _native(self):
        if self._backends is None:
            raise Rejected("NOT_VERIFIED", "The approved GRGPack native backend is unavailable.")
        return self._backends

    def _claim(self, root, candidate, manifest):
        if self._registry is None:
            _reject("A persistent KeyRing pack-ID registry is required for encryption.")
        registry = project_backup.safe_path(self._registry)
        project_backup.disjoint(root, registry)
        project_backup.disjoint(candidate, registry)
        registry.mkdir(parents=True, exist_ok=True)
        name = f"{manifest.enc_key_id}.{manifest.enc_key_version}.{manifest.pack_id}.used"
        try:
            with core.local_path(registry, name).open("xb") as marker:
                marker.write(b"GRGPack-v1\n")
                marker.flush()
                os.fsync(marker.fileno())
        except FileExistsError:
            raise Rejected("PACK_ID_REUSED", "This pack ID was already reserved for the encryption key version.") from None

    def _resource_key(self, parent, identity, record, operation):
        result = self._keys.derive(DeriveKeyRequest(parent, "resource", identity.project_id, identity.build_id,
                                                   identity.pack_id, record.file_id, record.type, record.suite),
                                   operation=operation)
        if not result.ok:
            code = result.error.code if result.error.code in {"NOT_VERIFIED", "CANCELLED"} else "KEY_UNAVAILABLE"
            raise Rejected(code, "Could not derive the scoped resource key.")
        return result.value

    def _release_resource(self, key):
        if not self._keys.release(key).ok:
            raise Rejected("KEY_UNAVAILABLE", "Could not release the scoped resource key.")

    def _compress(self, asset, path, codec, temp, operation):
        checksum = hashlib.sha256()
        size = 0
        with path.open("rb") as source:
            def blocks():
                nonlocal size
                for block in iter(lambda: source.read(IO_BLOCK), b""):
                    operation.check_cancel()
                    size += len(block)
                    if size > asset.source.size:
                        raise Rejected("PLAN_STALE", "A selected source changed while being read.")
                    checksum.update(block)
                    yield block

            def emit(block):
                if temp.tell() + len(block) > MAX_BODY:
                    _reject("Compressed resource exceeds the v1 size limit.")
                temp.write(block)

            codec.compress(blocks(), asset.source.size, emit)
        if size != asset.source.size or checksum.hexdigest() != asset.source.sha256:
            raise Rejected("PLAN_STALE", "A selected source changed while being read.")

    def _write_record(self, output, temp, identity, manifest, record, ordinal, key, operation):
        checksum = hashlib.sha256()

        def write(data):
            output.write(data)
            checksum.update(data)

        sodium = self._native().sodium
        size = record.encoded_size
        if record.suite == AES:
            nonce = _nonce(identity, ordinal)
            write(nonce)
            write(self._keys._aes(key, nonce, _exact(temp, size), _aad(identity, manifest, record, 0, size)))
        else:
            state = sodium.stream_state()
            try:
                write(self._keys._start_stream(key, state))
                for index in range(record.chunk_count):
                    operation.check_cancel()
                    length = min(manifest.chunk_bytes, size - index * manifest.chunk_bytes)
                    tag = TAG_FINAL if index + 1 == record.chunk_count else TAG_MESSAGE
                    data = sodium.stream_push(state, _exact(temp, length), _aad(identity, manifest, record, index, length), tag)
                    write(struct.pack("<I", len(data)))
                    write(data)
            finally:
                sodium.wipe(state)
        return checksum.hexdigest()

    def encrypt(self, request: EncryptRequest, *, operation) -> Result[UnsignedPack]:
        try:
            native = self._native()
            identity, policy = request.identity, request.policy
            _identity(identity)
            if not pack_policy_valid(policy) or not _version(request.signer_version, "sign"):
                _reject("Invalid GRGPack write policy or signer version.")
            root, private, evidence, candidate = _roots(request.workspace)
            version = self._keys._build_version(request.build_key, identity, "build")
            signer = request.signer_version
            manifest = AssetManifest(identity.project_id, identity.build_id, identity.pack_id.hex(), version.key_id,
                                     version.version, signer.key_id, signer.version, policy.chunk_bytes, ())
            entries = sorted((asset for asset in request.assets.entries if asset.classification == "high_value"),
                             key=lambda asset: asset.file_id)
            if not 1 <= len(entries) <= MAX_ENTRIES or len({asset.file_id for asset in entries}) != len(entries):
                _reject("A pack needs unique, selected high-value resources.")
            operation.check_cancel()
            self._claim(root, candidate, manifest)
            payload = core.local_path(evidence, f"{manifest.pack_id}.body")
            codec_id = CODECS[policy.compression]
            records = []
            with new_file(payload) as output:
                for ordinal, asset in enumerate(entries):
                    operation.check_cancel()
                    path = project_backup.safe_path(asset.source.path)
                    if (not (path.is_relative_to(root) or path.is_relative_to(private)) or not path.is_file()
                            or not _token(asset.file_id) or not _token(asset.type, SLUG)
                            or not _bounded_int(asset.source.size, 0, MAX_BODY)
                            or not _token(asset.source.sha256, HEX_SHA)):
                        _reject("Selected resource source or identity is outside the write plan.")
                    with tempfile.TemporaryFile(dir=private) as temporary:
                        self._compress(asset, path, native.codecs[codec_id], temporary, operation)
                        encoded = temporary.tell()
                        suite = _suite(asset.source.size, encoded, policy)
                        chunks, wire = _layout(suite, encoded, policy.chunk_bytes)
                        offset = output.tell()
                        if not encoded or offset + wire > MAX_BODY:
                            _reject("Pack body exceeds the v1 size limits.")
                        record = AssetRecord(asset.file_id, asset.type, suite, codec_id, asset.source.size, encoded,
                                             offset, wire, chunks, "")
                        temporary.seek(0)
                        key = self._resource_key(request.build_key, identity, record, operation)
                        try:
                            checksum = self._write_record(output, temporary, identity, manifest, record,
                                                          ordinal, key, operation)
                        finally:
                            self._release_resource(key)
                    records.append(replace(record, cipher_sha256=checksum))
                manifest = replace(manifest, entries=tuple(records))
                if len(canonical_json(asdict(manifest))) > MAX_MANIFEST:
                    _reject("Pack Manifest exceeds the v1 size limit.")
                operation.check_cancel()
            return Result.success(UnsignedPack(identity, manifest, file_ref(payload)))
        except Exception as error:
            return _failure(error, "encryption")

    def seal(self, request: SealPackRequest, *, operation) -> Result[EncryptedAssets]:
        try:
            self._native()
            pack = request.pack
            _identity(pack.identity)
            _, private, evidence, candidate = _roots(request.workspace)
            payload = _local(pack.payload.path, evidence)
            output = project_backup.safe_path(request.output)
            if output in {private, candidate} or not (output.is_relative_to(private) or output.is_relative_to(candidate)):
                _reject("Sealed pack is outside its registered private output directories.")
            body_size = pack.payload.size
            if not _bounded_int(body_size, 1, MAX_BODY) or payload.stat().st_size != body_size:
                _reject("Unsealed body length does not match its file reference.")
            data = asdict(pack.manifest)
            manifest = _checked_manifest(data, body_size, pack.identity)
            if self._keys._signer_version(request.signer) != KeyVersion(manifest.sign_key_id, manifest.sign_key_version, "sign"):
                raise Rejected("KEY_UNAVAILABLE", "Signer lease does not match the pack Manifest.")
            raw = canonical_json(data)
            if not 1 <= len(raw) <= MAX_MANIFEST:
                _reject("Pack Manifest exceeds the v1 size limit.")
            header = HEADER.pack(MAGIC, 1, 0, len(raw), body_size)
            operation.check_cancel()
            try:
                signed = self._keys.sign(SignRequest(request.signer, SIGN_DOMAIN + header + raw), operation=operation)
            except Cancelled:
                raise
            except Exception:
                raise Rejected("SIGN_FAILED", "Could not sign the GRGPack Manifest.") from None
            if not signed.ok or type(signed.value) is not bytes or len(signed.value) != 64:
                code = signed.error.code if signed.error and signed.error.code in {"NOT_VERIFIED", "CANCELLED"} else "SIGN_FAILED"
                raise Rejected(code, "Could not sign the GRGPack Manifest.")
            checksum = hashlib.sha256()
            with payload.open("rb") as source, new_file(output) as target:
                target.write(header + raw + signed.value)
                for entry in manifest.entries:
                    current = hashlib.sha256()
                    remaining = entry.wire_size
                    while remaining:
                        operation.check_cancel()
                        data = _exact(source, min(remaining, IO_BLOCK))
                        checksum.update(data)
                        current.update(data)
                        target.write(data)
                        remaining -= len(data)
                    if current.hexdigest() != entry.cipher_sha256:
                        raise Rejected("PACK_HASH_MISMATCH", "Unsealed resource ciphertext changed before publication.")
                if source.read(1) or checksum.hexdigest() != pack.payload.sha256:
                    raise Rejected("PACK_HASH_MISMATCH", "Unsealed ciphertext changed before publication.")
            return Result.success(EncryptedAssets(file_ref(output), manifest))
        except Exception as error:
            return _failure(error, "pack-signature")

    def _read_manifest(self, source, request):
        header = _exact(source, HEADER.size)
        magic, version, flags, manifest_size, body_size = HEADER.unpack(header)
        if (magic, version, flags) != (MAGIC, 1, 0) or not _bounded_int(manifest_size, 1, MAX_MANIFEST) or not _bounded_int(body_size, 1, MAX_BODY):
            _reject("Unsupported GRGPack header or length.")
        total = HEADER.size + manifest_size + 64 + body_size
        actual = os.fstat(source.fileno()).st_size
        if actual < total:
            raise Rejected("PACK_TRUNCATED", "Pack data is shorter than its header declares.")
        if total != actual or total != request.pack.size:
            _reject("Pack has an unexpected total length.")
        raw = _exact(source, manifest_size)
        signature = _exact(source, 64)
        data = _manifest_json(raw)
        if not isinstance(data, dict) or not _token(data.get("sign_key_id")) or not _bounded_int(data.get("sign_key_version"), 1, 2**32 - 1):
            _reject("Invalid signer metadata.")
        signer = KeyVersion(data["sign_key_id"], data["sign_key_version"], "sign")
        trusted = request.trust.get(signer)
        if (trusted is None or trusted.version != signer or type(trusted.public_key) is not bytes
                or not self._native().sodium.verify(trusted.public_key, SIGN_DOMAIN + header + raw, signature)):
            raise Rejected("PACK_SIGNATURE_INVALID", "GRGPack signature did not match a pinned public key.")
        return _checked_manifest(data, body_size, request.expected, policy=request.policy)

    def _authenticated_blocks(self, source, identity, manifest, record, ordinal, key, operation):
        checksum = hashlib.sha256()

        def read(count):
            data = _exact(source, count)
            checksum.update(data)
            return data

        sodium = self._native().sodium
        size = record.encoded_size
        if record.suite == AES:
            nonce = read(12)
            if nonce != _nonce(identity, ordinal):
                raise Rejected("PACK_AUTH_FAILED", "GRGPack resource nonce did not match its record.")
            yield self._keys._aes(key, nonce, read(size + 16), _aad(identity, manifest, record, 0, size), decrypt=True)
        else:
            state = sodium.stream_state()
            try:
                self._keys._start_stream(key, state, read(24))
                for index in range(record.chunk_count):
                    operation.check_cancel()
                    length = min(manifest.chunk_bytes, size - index * manifest.chunk_bytes)
                    if struct.unpack("<I", read(4))[0] != length + 17:
                        _reject("SecretStream frame length does not match its record.")
                    data, tag = sodium.stream_pull(state, read(length + 17), _aad(identity, manifest, record, index, length))
                    final = index + 1 == record.chunk_count
                    if final and tag == TAG_MESSAGE:
                        raise Rejected("PACK_TRUNCATED", "GRGPack SecretStream has no final frame.")
                    if tag != (TAG_FINAL if final else TAG_MESSAGE):
                        raise Rejected("PACK_AUTH_FAILED", "Unexpected SecretStream tag or order.")
                    yield data
            finally:
                sodium.wipe(state)
        if checksum.hexdigest() != record.cipher_sha256:
            raise Rejected("PACK_HASH_MISMATCH", "Authenticated ciphertext did not match the signed digest.")

    def decrypt(self, request: DecryptRequest, *, operation) -> Result[VerifiedResource]:
        try:
            native = self._native()
            _identity(request.expected)
            if not pack_policy_valid(request.policy) or not _token(request.file_id) or not _token(request.type, SLUG):
                _reject("Invalid expected GRGPack resource or policy.")
            operation.check_cancel()
            path = project_backup.safe_path(request.pack.path)
            if not path.is_file():
                _reject("Expected a regular local GRGPack file.")
            with path.open("rb") as source:
                manifest = self._read_manifest(source, request)
                body_offset = source.tell()
                selected = next(((index, entry) for index, entry in enumerate(manifest.entries)
                                 if entry.file_id == request.file_id and entry.type == request.type), None)
                if selected is None:
                    raise Rejected("PACK_IDENTITY_MISMATCH", "Requested resource is absent from the signed Manifest.")
                ordinal, record = selected
                version = self._keys._build_version(request.build_key, request.expected, "read")
                if version != KeyVersion(manifest.enc_key_id, manifest.enc_key_version, "asset"):
                    raise Rejected("KEY_UNAVAILABLE", "Read lease does not match the signed key version.")
                output = None
                if request.output is not None:
                    if self._cache is None:
                        _reject("Decrypted output needs a registered private cache directory.")
                    output = _local(request.output, project_backup.safe_path(self._cache))
                source.seek(body_offset + record.offset)
                key = self._resource_key(request.build_key, request.expected, record, operation)
                checksum, decoded_size = hashlib.sha256(), 0
                try:
                    with new_file(output) if output is not None else nullcontext() as target:
                        def emit(data):
                            nonlocal decoded_size
                            decoded_size += len(data)
                            if decoded_size > record.plain_size:
                                _reject("Decompressed resource exceeds its signed size.")
                            checksum.update(data)
                            if target is not None:
                                target.write(data)

                        with closing(self._authenticated_blocks(source, request.expected, manifest, record,
                                                                ordinal, key, operation)) as blocks:
                            native.codecs[record.codec].decompress(blocks, emit)
                        if decoded_size != record.plain_size:
                            _reject("Decompressed resource does not match its signed size.")
                        operation.check_cancel()
                finally:
                    self._release_resource(key)
            return Result.success(VerifiedResource(record.file_id, decoded_size, checksum.hexdigest(), output))
        except Exception as error:
            return _failure(error, "decryption")
