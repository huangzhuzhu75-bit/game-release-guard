"""P0 Exit 4: real authenticated read/write and GRGPack v1 wire vectors."""
from __future__ import annotations

import hashlib
import json
import random
import shutil
import struct
import tracemalloc
from contextlib import ExitStack
from dataclasses import replace
from unittest.mock import patch

from steam_release_guard import core
from steam_release_guard.protection import grgpack
from steam_release_guard.protection._io import Rejected, file_ref
from steam_release_guard.protection.keys import FixtureKeyProvider, TEST_ONLY_ASSET, TEST_ONLY_RING, TEST_ONLY_SIGNER
from steam_release_guard.protection.models import (
    AssetInput, AssetRule, AssetsPolicy, ClassificationRequest, DecryptRequest, DeriveKeyRequest, EncryptRequest,
    KeyRequest, PackIdentity, PackPolicy, RunWorkspace, SealPackRequest, SignRequest,
)
from steam_release_guard.protection.profile import canonical_json

from test_protection_p0 import ROOT, Workspace, native_or_skip, write

GOLDEN = ROOT / "tests/fixtures/grgpack-v1-golden-20261204.json"


def blocks(size):
    counter = 0
    while size:
        count = min(size, 1024 * 1024)
        values = range(counter, counter + (count + 31) // 32)
        yield b"".join(hashlib.sha256(struct.pack("<Q", n)).digest() for n in values)[:count]
        counter = values.stop
        size -= count


class PackTests(Workspace):
    def setUp(self):
        super().setUp()
        self.native = native_or_skip(self)
        self.keys = FixtureKeyProvider(self.native.sodium)
        self.leases = ExitStack()
        self.addCleanup(self.leases.close)
        public = self.assert_ok(self.keys.public_key(TEST_ONLY_SIGNER, operation=self.operation))
        self.trust = {public.version: public}
        self.signer = self.hold(self.keys.acquire(KeyRequest(TEST_ONLY_RING, TEST_ONLY_SIGNER.key_id, "sign", "build", 1),
                                                 operation=self.operation))

    def hold(self, result):
        handle = self.assert_ok(result)
        self.leases.callback(self.keys.release, handle)
        return handle

    def key(self, identity, access):
        master = self.hold(self.keys.acquire(KeyRequest(TEST_ONLY_RING, TEST_ONLY_ASSET.key_id, "asset", access, 1),
                                             operation=self.operation))
        project = self.hold(self.keys.derive(DeriveKeyRequest(master, "project", identity.project_id),
                                              operation=self.operation))
        return self.hold(self.keys.derive(DeriveKeyRequest(project, "build", identity.project_id, identity.build_id),
                                          operation=self.operation))

    def context(self, name, policy, pack_id=None):
        root = self.root / name
        source, private, evidence, cache = (root / leaf for leaf in ("source", "build", "evidence", "cache"))
        for folder in (source, private, evidence, cache):
            folder.mkdir(parents=True)
        target = core.Project(source, "noop", "1.0.0", source / "fixture.json")
        workspace = RunWorkspace(name, target, private, evidence, root / "candidate", "0" * 64)
        identity = PackIdentity("p0-fixture", "fixture-001", pack_id or bytes(range(0xa0, 0xb0)))
        pack = grgpack.GRGPack(self.native, self.keys, registry_root=root / "registry", cache_root=cache)
        return pack, workspace, identity, cache, policy

    def create(self, context, inputs):
        pack, workspace, identity, _, policy = context
        items = []
        for file, data in inputs.items():
            name = ("Ordinary/" if file == "asset-public" else "High/") + file + ".bin"
            target = workspace.project.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                for block in (data,) if isinstance(data, bytes) else data:
                    output.write(block)
            items.append(AssetInput(file, "blob", name, file_ref(target)))
        assets = self.assert_ok(pack.classify(ClassificationRequest(
            workspace.project, tuple(items),
            AssetsPolicy("grgpack", (AssetRule("High/*.bin", "high_value", "blob"),), policy)),
            operation=self.operation))
        request = EncryptRequest(workspace, assets, policy, identity, self.key(identity, "build"), TEST_ONLY_SIGNER)
        unsigned = self.assert_ok(pack.encrypt(request, operation=self.operation))
        sealed = self.assert_ok(pack.seal(SealPackRequest(workspace, unsigned, self.signer,
                                                           workspace.build_root / "fixture.grgpack"), operation=self.operation))
        return sealed, request

    def probe(self, context, path, file="asset-a", kind="blob", output=None):
        pack, _, identity, _, policy = context
        request = DecryptRequest(file_ref(path), identity, policy, file, kind, self.key(identity, "read"), self.trust, output)
        return pack.decrypt(request, operation=self.operation)

    def _require_aes(self):
        self.assertTrue(self.native.sodium.aes_available, "NOT_VERIFIED: pinned libsodium lacks hardware AES-256-GCM")

    def test_exit4_v01_aes_round_trip_both_codecs_empty_and_frozen_vectors(self):
        self._require_aes()
        vectors = json.loads(GOLDEN.read_bytes())
        self.assertEqual(vectors["scope"], "TEST-ONLY")
        for vector in vectors["vectors"]:
            with self.subTest(vector=vector["name"]):
                name = vector["name"]
                size = vector["chunk_bytes"]
                context = self.context(name, PackPolicy(1, vector["codec"], size, size), bytes.fromhex(vector["pack_id"]))
                pack, workspace, _, cache, policy = context
                frozen = workspace.build_root / "reference.grgpack"
                frozen.write_bytes(bytes.fromhex(vector["wire_hex"]))
                decoded = self.assert_ok(self.probe(context, frozen, output=cache / "golden.bin"))
                self.assertEqual((decoded.plain_size, decoded.plain_sha256), (vector["plain_size"], vector["plain_sha256"]))
                self.assert_code(self.probe(context, frozen, output=cache / "golden.bin"), "OUTPUT_EXISTS")
                if "aes" not in name:
                    continue
                data = (cache / "golden.bin").read_bytes()
                self.assertEqual(data, b"" if name.endswith("empty") else b"GRG vector v1\n")
                real, write_request = self.create(context, {"asset-a": data, "asset-public": b"keep open"})
                self.assertEqual(tuple(entry.file_id for entry in real.manifest.entries), ("asset-a",))
                self.assertEqual(real.manifest.entries[0].suite, grgpack.AES)
                self.assertEqual(real.pack.path.read_bytes(), frozen.read_bytes())
                self.assert_ok(self.probe(context, real.pack.path))
                # A different writer instance cannot claim an already reserved ID for the same key generation.
                other = grgpack.GRGPack(self.native, self.keys, registry_root=workspace.build_root.parent / "registry")
                self.assert_code(other.encrypt(write_request, operation=self.operation), "PACK_ID_REUSED")
                saw_aes = patch.object(type(self.native.sodium), "aes_available", new_callable=lambda: property(lambda _: False))
                with saw_aes:
                    self.assert_code(pack.decrypt(DecryptRequest(real.pack, context[2], policy, "asset-a", "blob",
                                                                  self.key(context[2], "read"), self.trust, None),
                                                  operation=self.operation), "NOT_VERIFIED")

    def test_exit4_v02_one_cipher_byte_or_manifest_signature_changed(self):
        self._require_aes()
        context = self.context("tamper", PackPolicy(1, "lz4", 65536, 65536))
        sealed, _ = self.create(context, {"asset-a": b"GRG vector v1\n"})
        path, cache = sealed.pack.path, context[3]
        data = bytearray(path.read_bytes())
        _, _, _, length, _ = grgpack.HEADER.unpack_from(data)
        body = grgpack.HEADER.size + length + 64
        mutated = path.with_name("tampered.grgpack")
        data[body + 12] ^= 1
        mutated.write_bytes(data)
        self.assert_code(self.probe(context, mutated, output=cache / "none"), "PACK_AUTH_FAILED")
        self.assertFalse((cache / "none").exists())
        data[body + 12] ^= 1
        data[grgpack.HEADER.size + length] ^= 1
        mutated.write_bytes(data)
        self.assert_code(self.probe(context, mutated), "PACK_SIGNATURE_INVALID")
        self.assertEqual(list(cache.iterdir()), [])

    def test_exit4_v03_resigned_cross_resource_substitution_and_real_aad(self):
        self._require_aes()
        context = self.context("substitute", PackPolicy(1, "zstd", 65536, 65536))
        pack, _, identity, _, _ = context
        sealed, _ = self.create(context, {"asset-a": b"alpha......", "asset-b": b"bravo......"})
        data = sealed.pack.path.read_bytes()
        _, _, _, length, _ = grgpack.HEADER.unpack_from(data)
        start = grgpack.HEADER.size + length + 64
        manifest = json.loads(data[grgpack.HEADER.size:grgpack.HEADER.size + length])
        first, second = sealed.manifest.entries
        self.assertEqual(first.wire_size, second.wire_size)
        replacement = data[start + second.offset:start + second.offset + second.wire_size]
        body = replacement + data[start + second.offset:]
        manifest["entries"][0]["cipher_sha256"] = core.digest(replacement)
        raw = canonical_json(manifest)
        header = grgpack.HEADER.pack(grgpack.MAGIC, 1, 0, len(raw), len(body))
        signature = self.assert_ok(self.keys.sign(SignRequest(self.signer, grgpack.SIGN_DOMAIN + header + raw),
                                                  operation=self.operation))
        tampered = sealed.pack.path.with_name("cross-resource.grgpack")
        tampered.write_bytes(header + raw + signature + body)
        self.assert_code(self.probe(context, tampered), "PACK_AUTH_FAILED")

        # Read the same ciphertext with the same resource key and nonce while varying only AAD.
        held_read = pack._resource_key(self.key(identity, "read"), identity, first, self.operation)
        self.addCleanup(self.keys.release, held_read)
        nonce = data[start:start + 12]
        encrypted = data[start + 12:start + first.wire_size]
        aad = grgpack._aad(identity, sealed.manifest, first, 0, first.encoded_size)
        self.assertEqual(len(self.keys._aes(held_read, nonce, encrypted, aad, decrypt=True)), first.encoded_size)
        for changed_identity, changed_record in (
                (identity, replace(first, file_id="asset-b")),
                (replace(identity, build_id="changed"), first),
                (identity, replace(first, type="text"))):
            wrong = grgpack._aad(changed_identity, sealed.manifest, changed_record, 0, first.encoded_size)
            with self.assertRaises(Rejected) as cm:
                self.keys._aes(held_read, nonce, encrypted, wrong, decrypt=True)
            self.assertEqual(cm.exception.code, "PACK_AUTH_FAILED")

    def test_exit4_v04_truncation_and_authenticated_missing_final(self):
        policy = PackPolicy(1, "lz4", 65536, 65536)
        context = self.context("truncate", policy)
        data = random.Random(7).randbytes(200_000)
        sealed, _ = self.create(context, {"asset-a": data})
        content = sealed.pack.path.read_bytes()
        entry = sealed.manifest.entries[0]
        last = entry.encoded_size - (entry.chunk_count - 1) * policy.chunk_bytes
        for cut in (1, last + 21):
            path = sealed.pack.path.with_name(f"cut-{cut}.grgpack")
            path.write_bytes(content[:-cut])
            self.assert_code(self.probe(context, path, output=context[3] / "none"), "PACK_TRUNCATED")
            self.assertFalse((context[3] / "none").exists())
        original = type(self.native.sodium).stream_push

        def omit_final(sodium, state, frame, aad, tag):
            return original(sodium, state, frame, aad, grgpack.TAG_MESSAGE)

        other = self.context("no-final", policy, bytes(range(0xd0, 0xe0)))
        with patch.object(type(self.native.sodium), "stream_push", omit_final):
            missing, _ = self.create(other, {"asset-a": data})
        self.assert_code(self.probe(other, missing.pack.path, output=other[3] / "none"), "PACK_TRUNCATED")
        self.assertEqual(list(other[3].iterdir()), [])

    def test_exit4_v05_large_bounded_secretstream_both_codecs_and_frame_order(self):
        unit = 1024 * 1024
        for codec in ("zstd", "lz4"):
            with self.subTest(codec=codec):
                peaks = []
                for size in (8 * unit + 123, 64 * unit + 123):
                    context = self.context(f"large-{codec}-{size}", PackPolicy(1, codec, unit, unit),
                                           size.to_bytes(16, "little"))
                    tracemalloc.start()
                    try:
                        pack, request = self.create(context, {"asset-a": blocks(size)})
                        _, write_peak = tracemalloc.get_traced_memory()
                    finally:
                        tracemalloc.stop()
                    record = pack.manifest.entries[0]
                    self.assertEqual(record.suite, grgpack.STREAM)
                    self.assertGreaterEqual(record.chunk_count, 3)
                    with pack.pack.path.open("rb") as wire:
                        _, _, _, length, _ = grgpack.HEADER.unpack(wire.read(grgpack.HEADER.size))
                    body_start = grgpack.HEADER.size + length + 64
                    checked_reads = []
                    read_original = grgpack._exact

                    def checked_read(handle, count):
                        if handle.tell() >= body_start:
                            self.assertLessEqual(count, unit + 17)
                            checked_reads.append(count)
                        return read_original(handle, count)

                    tracemalloc.start()
                    try:
                        with patch.object(grgpack, "_exact", checked_read):
                            plain = self.assert_ok(self.probe(context, pack.pack.path))
                        _, read_peak = tracemalloc.get_traced_memory()
                    finally:
                        tracemalloc.stop()
                    self.assertEqual((plain.plain_size, plain.plain_sha256), (size, request.assets.entries[0].source.sha256))
                    self.assertGreaterEqual(sum(value > 24 for value in checked_reads), record.chunk_count)
                    peaks.append((write_peak, read_peak))
                    if size < 64 * unit:
                        continue
                    for alteration in ("swap", "repeat"):
                        changed = pack.pack.path.with_name(alteration + ".grgpack")
                        shutil.copyfile(pack.pack.path, changed)
                        frame_size = 4 + unit + 17
                        with changed.open("r+b") as stream:
                            stream.seek(body_start + 24)
                            first, second = stream.read(frame_size), stream.read(frame_size)
                            stream.seek(body_start + 24)
                            stream.write(second + first if alteration == "swap" else first + first)
                        self.assert_code(self.probe(context, changed, output=context[3] / "none"), "PACK_AUTH_FAILED")
                        self.assertFalse((context[3] / "none").exists())
                for small, large in zip(*peaks):
                    self.assertLess(large, small + 6 * unit, peaks)
                    self.assertLess(large, 24 * unit, peaks)

    def test_pack_and_provider_fail_closed_without_an_approved_backend(self):
        context = self.context("missing", PackPolicy(1, "lz4", 65536, 65536))
        pack_without_native = grgpack.GRGPack(None, self.keys)
        written, request = self.create(context, {"asset-a": random.Random(2).randbytes(70000)})
        self.assert_code(pack_without_native.encrypt(request, operation=self.operation), "NOT_VERIFIED")
        self.assert_code(pack_without_native.decrypt(
            DecryptRequest(written.pack, context[2], context[4], "asset-a", "blob", self.key(context[2], "read"),
                           self.trust, None), operation=self.operation), "NOT_VERIFIED")
        handle = self.hold(self.keys.acquire(KeyRequest(TEST_ONLY_RING, TEST_ONLY_ASSET.key_id, "asset", "build", 1),
                                             operation=self.operation))
        lease = self.keys._leases[handle]
        self.assertEqual(repr(handle), "<KeyHandle>")
        self.assert_ok(self.keys.release(handle))
        self.assertEqual(bytes(lease.buffer), bytes(32))  # Test-only observation of a released native buffer.
        self.assert_ok(self.keys.release(handle))
