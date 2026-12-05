"""Format and gate regression tests. The Orange replay exercises the real DLL and EXE."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from steam_release_guard import core
from steam_release_guard.advanced import integrity
from steam_release_guard.operations import Cancelled, GuardError, Operation
from steam_release_guard.protection._io import Rejected
from steam_release_guard.protection._native import Sodium
from steam_release_guard.protection.godot import _chunks, _mb8
from steam_release_guard.protection.godot._signing import signing_version
from steam_release_guard.protection.godot.adapter import M3_VERSION
from steam_release_guard.protection.godot.lease import key_version
from steam_release_guard.protection.godot.release import (
    FILES, _release_paths, verified_release, verify_and_launch_window, verify_and_probe,
)
from steam_release_guard.protection.grgpack import RELEASE_DOMAIN
from steam_release_guard.protection.models import NativeCarrierIdentity, PublicSigningKey
from steam_release_guard.protection.profile import canonical_json


class GodotChunkWorkerTests(unittest.TestCase):
    def setUp(self):
        cpu_count = patch.object(_chunks.os, "cpu_count", return_value=2)
        cpu_count.start()
        self.addCleanup(cpu_count.stop)
        self.original = b"a" * 4096 + b"b" * 4096
        self.chunks = [{"offset": index, "bytes": 4096, "sha256": core.digest(self.original[index:index + 4096])}
                       for index in (0, 4096)]

    def check(self, data, operation=None):
        with memoryview(data) as view:
            _chunks._check_chunks(view, self.chunks, "trial.exe", operation or Operation())

    def test_parallel_requests_reuse_workers_and_hash_new_bytes_after_a_rejection(self):
        with (patch.object(_chunks, "ThreadPoolExecutor", side_effect=AssertionError("Constructed another executor")),
              patch.object(_chunks, "_digest", wraps=_chunks._digest) as digest):
            self.check(self.original)
            with self.assertRaises(Rejected):
                self.check(self.original[:-1] + b"c")
            self.check(self.original)
        self.assertGreaterEqual(digest.call_count, 5)

    def test_submission_failure_waits_for_started_reader_and_the_next_request_passes(self):
        started, failed, release, finished = Event(), Event(), Event(), Event()
        digest = _chunks._digest

        def blocked(view, offset, length):
            started.set()
            try:
                if not release.wait(5):
                    raise TimeoutError("The test did not release the running reader")
                return digest(view, offset, length)
            finally:
                finished.set()

        with ThreadPoolExecutor(max_workers=1) as runner, ThreadPoolExecutor(max_workers=1) as worker:
            def submit(job, batch):
                worker.submit(job, batch)
                if not started.wait(5):
                    raise TimeoutError("The test did not observe the running reader")
                failed.set()
                raise OSError("failed after submitting a range")

            trial_pool = Mock(submit=submit)
            with patch.object(_chunks, "_HASH_POOL", trial_pool), patch.object(_chunks, "_digest", blocked):
                future = runner.submit(self.check, self.original)
                try:
                    self.assertTrue(failed.wait(5))
                    self.assertFalse(future.done())
                finally:
                    release.set()
                with self.assertRaisesRegex(OSError, "failed after submitting"):
                    future.result(timeout=5)
                self.assertTrue(finished.is_set())
        self.check(self.original)

    def test_cancel_removes_work_that_has_not_started(self):
        operation, pending = Operation(), Future()

        def enqueue(_job, _batch):
            operation.cancel.set()
            return pending

        with patch.object(_chunks, "_HASH_POOL", Mock(submit=enqueue)):
            with self.assertRaises(Cancelled):
                self.check(self.original, operation)
        self.assertTrue(pending.cancelled())

    def test_mb8_matches_hashlib_detects_single_bit_flips_and_honors_stop_flag(self):
        backend = _mb8.load()
        if backend is None:
            self.skipTest("AVX2 Win64 multi-buffer SHA-256 helper is unavailable on this host")
        for length in (0, 1, 3, 55, 56, 63, 64, 65, 119, 120, 128, 4096, 65536):
            buffers = [bytearray(((lane * 37 + i * 13) & 0xFF) for i in range(length)) for lane in range(8)]
            views = [memoryview(b) for b in buffers]
            try:
                addrs = [_mb8.buffer_address(v) if length else 0 for v in views]
                out = backend.hash_equal(addrs, length, ctypes.c_int(0))
                self.assertIsNotNone(out)
                for lane in range(8):
                    self.assertEqual(out[lane * 32:(lane + 1) * 32], hashlib.sha256(buffers[lane]).digest())
            finally:
                for v in views:
                    v.release()
        # Cooperative early abort via stop_flag
        big = bytearray(1024 * 1024)
        with memoryview(big) as mv:
            addr = _mb8.buffer_address(mv)
            self.assertIsNone(backend.hash_equal([addr] * 8, len(big), ctypes.c_int(1)))

    def test_mb8_chunk_path_detects_single_bit_tamper_in_every_lane_and_falls_back(self):
        backend = _mb8.load()
        if backend is None:
            self.skipTest("AVX2 Win64 multi-buffer SHA-256 helper is unavailable on this host")
        size = _chunks.CHUNK_BYTES
        data = bytearray(9 * size + 77)
        for index in range(9):
            data[index * size] = index + 1
            data[(index + 1) * size - 1] = 250 - index
        data[-1] = 0x5A
        chunks = [
            {"offset": off, "bytes": min(size, len(data) - off),
             "sha256": hashlib.sha256(data[off:off + min(size, len(data) - off)]).hexdigest()}
            for off in range(0, len(data), size)
        ]
        with memoryview(data) as view:
            _chunks._check_chunks(view, chunks, "trial.exe", Operation())
            # Flip a single bit in lane 0, lane 7, and the tail chunk
            for pos in (0, 7 * size + 12345, len(data) - 1):
                data[pos] ^= 1
                try:
                    with self.assertRaises(Rejected) as error:
                        _chunks._check_chunks(view, chunks, "trial.exe", Operation())
                    self.assertEqual(error.exception.code, "RELEASE_FILE_CHANGED")
                finally:
                    data[pos] ^= 1
            # Fallback to hashlib when mb8 is unavailable
            with patch.object(_mb8, "load", return_value=None):
                _chunks._check_chunks(view, chunks, "trial.exe", Operation())

    @unittest.skipUnless(os.name == "nt", "Windows held-handle DLL binding")
    def test_mb8_bound_load_blocks_mutation_during_verify_and_falls_back(self):
        if not _mb8._DLL_PATH.is_file():
            self.skipTest("Shipped Win64 DLL not present")
        with tempfile.TemporaryDirectory() as folder:
            copy_dir = Path(folder) / "native"
            copy_dir.mkdir()
            dll_copy = copy_dir / _mb8._DLL_PATH.name
            dll_copy.write_bytes(_mb8._DLL_PATH.read_bytes())

            lock_proven = []

            def try_mutate(path, _canonical):
                with self.assertRaises(PermissionError):
                    path.write_bytes(b"tampered")
                with self.assertRaises(PermissionError):
                    path.rename(path.with_suffix(".renamed"))
                with self.assertRaises(PermissionError):
                    path.unlink()
                lock_proven.append(True)

            backend = _mb8._load_bound_win64(dll_copy, _mb8._WIN64_SHA256, _before_load=try_mutate)
            self.assertEqual(lock_proven, [True])
            self.assertIsNotNone(backend)
            # Release the temporary copy's HMODULE so TemporaryDirectory cleanup succeeds
            apis = _mb8._win_apis()
            self.assertTrue(apis["FreeLibrary"](backend._lib._handle))

            # Tampered SHA-256 never calls LoadLibraryExW and safely returns None
            tampered = copy_dir / "tampered.dll"
            tampered.write_bytes(b"not-the-pinned-dll")
            apis_mock = dict(apis)
            apis_mock["LoadLibraryExW"] = Mock(side_effect=AssertionError("Loaded unverified DLL"))
            with patch.object(_mb8, "_win_apis", return_value=apis_mock):
                self.assertIsNone(_mb8._load_bound_win64(tampered, _mb8._WIN64_SHA256))

            # Simulated post-load module identity mismatch unloads the module and returns None
            fake_handle = 0x12345678
            apis_mismatch = dict(apis)
            apis_mismatch["LoadLibraryExW"] = Mock(return_value=fake_handle)
            apis_mismatch["GetModuleFileNameW"] = Mock(return_value=0)
            apis_mismatch["FreeLibrary"] = Mock(return_value=1)
            with patch.object(_mb8, "_win_apis", return_value=apis_mismatch):
                self.assertIsNone(_mb8._load_bound_win64(dll_copy, _mb8._WIN64_SHA256))
            apis_mismatch["FreeLibrary"].assert_called_once_with(fake_handle)

            # Concurrent load() calls converge safely on the same backend
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = [f.result() for f in [pool.submit(_mb8.load) for _ in range(16)]]
            self.assertTrue(all(r is results[0] for r in results))

    def test_mb8_preflight_guard_error_falls_back_to_hashlib_and_verifies_chunks(self):
        # Optional helper path preflight rejection must never escape as GuardError;
        # it falls back to standard hashlib.sha256 and completes full chunk verification.
        size = _chunks.CHUNK_BYTES
        data = bytearray(9 * size + 19)
        data[0] = 0x11
        data[-1] = 0x22
        chunks = [
            {"offset": off, "bytes": min(size, len(data) - off),
             "sha256": hashlib.sha256(data[off:off + min(size, len(data) - off)]).hexdigest()}
            for off in range(0, len(data), size)
        ]
        with patch.object(_mb8.project_backup, "safe_path", side_effect=GuardError("reparse helper path")):
            self.assertIsNone(_mb8._load_bound_win64(_mb8._DLL_PATH, _mb8._WIN64_SHA256))
            with patch.object(_mb8, "_LOADED", False), patch.object(_mb8, "_BACKEND", None):
                self.assertIsNone(_mb8.load())
                with memoryview(data) as view:
                    _chunks._check_chunks(view, chunks, "trial.exe", Operation())
                    data[0] ^= 1
                    try:
                        with self.assertRaises(Rejected) as err:
                            _chunks._check_chunks(view, chunks, "trial.exe", Operation())
                        self.assertEqual(err.exception.code, "RELEASE_FILE_CHANGED")
                    finally:
                        data[0] ^= 1


class GodotReleaseGateTests(unittest.TestCase):
    def setUp(self):
        stage = tempfile.TemporaryDirectory()
        self.addCleanup(stage.cleanup)
        root = Path(stage.name)
        self.candidate = root / "candidate"
        self.candidate.mkdir()
        for name in FILES:
            (self.candidate / name).write_bytes(name.encode())
        self.manifest, self.signature = root / "release.json", root / "release.ed25519"
        self.version, self.plan = signing_version(3), "a" * 64
        self.metadata = {"plan_sha256": self.plan, "profile_sha256": "b" * 64,
                         "source_manifest_sha256": "c" * 64, "after_build_sha256": "d" * 64,
                         "engine": "godot", "engine_version": "4.6.3", "target": "windows-x86_64", "adapter_version": M3_VERSION,
                         "carrier": asdict(NativeCarrierIdentity("godot-pck", "build", "fixture", "build", "trial.pck")),
                         "asset_key_version": asdict(key_version(4)), "signer": asdict(self.version),
                         "probe": {"scene": "res://main.tscn", "arguments": ["--probe"],
                                   "required_output": ["PROBE_MAIN scene=res://main.tscn ready", "PROBE_END PASS"]}}
        integrity.create(self.candidate, "build", self.manifest, protection=self.metadata)
        self.raw = self.manifest.read_bytes()
        self.signature.write_bytes(b"d" * 64)
        self.sodium = Mock(spec=Sodium)
        self.sodium.verify.side_effect = lambda key, data, sig: (key, data, sig) == (
            b"p" * 32, RELEASE_DOMAIN + self.raw, b"d" * 64)
        self.public = PublicSigningKey(self.version, b"p" * 32)

    def verify(self, **options):
        pins = {"build_id": "build", "plan_sha256": self.plan, "manifest_sha256": core.digest(self.raw),
                "sodium": self.sodium, "trust": {self.version: self.public}, "operation": Operation(), **options}
        return verified_release(self.candidate, self.manifest, self.signature, **pins)

    def rejected(self, code, **options):
        with self.assertRaises(Rejected) as error:
            with self.verify(**options):
                self.fail("Invalid candidate reached the post-verification gate")
        self.assertEqual(error.exception.code, code)

    def test_release_uses_p0_domain_and_signed_inventory(self):
        with self.verify(expected_binding=self.metadata) as (record, probe):
            self.assertEqual(record["status"], "VERIFIED")
            self.assertEqual(tuple(row["path"] for row in record["files"]), FILES)
            self.assertEqual(probe.required_output[-1], "PROBE_END PASS")
        self.sodium.verify.assert_called_once_with(self.public.public_key, RELEASE_DOMAIN + self.raw, b"d" * 64)

    def test_shared_path_ancestors_remain_checked_once_per_request(self):
        linked = core.linked
        with patch.object(core, "linked", wraps=linked) as observed:
            first = _release_paths(self.candidate, self.manifest, self.signature)
            visited = [str(call.args[0]) for call in observed.call_args_list]
            self.assertEqual(visited.count(str(self.manifest.parent)), 1)
        with patch.object(core, "linked", side_effect=lambda path: path == self.manifest.parent or linked(path)):
            with self.assertRaises(Rejected) as error:
                _release_paths(self.candidate, self.manifest, self.signature)
            self.assertEqual(error.exception.code, "RELEASE_MANIFEST_INVALID")
        self.assertEqual(first, _release_paths(self.candidate, self.manifest, self.signature))

    def test_missing_or_additional_distribution_files_reject(self):
        (self.candidate / "unused").mkdir()
        self.rejected("RELEASE_CANDIDATE_DIRTY")
        (self.candidate / "trial.exe").unlink()
        self.rejected("RELEASE_FILE_MISSING")

    def test_changed_pck_and_wrong_signing_material_reject(self):
        (self.candidate / "trial.pck").write_bytes(b"modified")
        self.rejected("RELEASE_FILE_CHANGED")
        self.rejected("RELEASE_SIGNER_UNTRUSTED", trust={})
        wrong = PublicSigningKey(self.version, b"q" * 32)
        self.rejected("RELEASE_SIGNATURE_INVALID", trust={self.version: wrong})
        self.signature.write_bytes(b"x" * 64)
        self.rejected("RELEASE_SIGNATURE_INVALID")

    def test_plan_and_byte_pins_and_strict_format(self):
        self.rejected("RELEASE_PLAN_MISMATCH", plan_sha256="f" * 64)
        malformed = b'{"schema":2,' + self.raw[1:]
        self.manifest.write_bytes(malformed)
        self.rejected("RELEASE_MANIFEST_PIN")
        self.rejected("RELEASE_MANIFEST_INVALID", manifest_sha256=core.digest(malformed))
        doc = json.loads(self.raw)
        doc["protection"]["probe"]["required_output"] = ["Godot Engine", "PROBE_END PASS"]
        blank = canonical_json(doc)
        self.manifest.write_bytes(blank)
        self.rejected("RELEASE_MANIFEST_INVALID", manifest_sha256=core.digest(blank))

    def chunked_document(self):
        size = 1024**2
        (self.candidate / "trial.exe").write_bytes(b"a" * size + b"b" * size + b"last block")
        document = json.loads(self.raw)
        document["files"], _ = integrity.inventory(self.candidate, [])
        files = []
        for row in document["files"]:
            data = (self.candidate / row["path"]).read_bytes()
            chunks = []
            for offset in range(0, len(data), size):
                part = data[offset:offset + size]
                chunks.append({"offset": offset, "bytes": len(part), "sha256": hashlib.sha256(part).hexdigest()})
            files.append({"path": row["path"], "file_sha256": row["sha256"], "chunks": chunks})
        document["protection"]["file_chunks"] = {"version": 1, "chunk_bytes": size, "files": files}
        return document

    def trust_document(self, document):
        self.raw = canonical_json(document)
        self.manifest.write_bytes(self.raw)

    def test_versioned_chunks_keep_strict_coverage_and_verify_the_legacy_digest(self):
        document = self.chunked_document()
        self.trust_document(document)
        with self.verify() as (record, _):
            self.assertEqual(record["files"], document["files"])
            self.assertEqual(record["integrity_io"]["bytes_hashed"], sum(row["bytes"] for row in document["files"]))
        mutations = {
            "version": lambda policy, _: policy.update(version=True),
            "missing": lambda _, chunks: chunks.pop(),
            "duplicate": lambda _, chunks: chunks[1].update(offset=0),
            "out of bounds": lambda _, chunks: chunks[-1].update(bytes=1024**2),
            "order": lambda _, chunks: chunks.reverse(),
            "bad hash shape": lambda _, chunks: chunks[0].update(sha256="invalid"),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label):
                invalid = json.loads(canonical_json(document))
                policy = invalid["protection"]["file_chunks"]
                mutate(policy, policy["files"][2]["chunks"])
                self.trust_document(invalid)
                self.rejected("RELEASE_MANIFEST_INVALID")
        document["files"][2]["sha256"] = "a" * 64
        self.trust_document(document)
        self.rejected("RELEASE_MANIFEST_INVALID")
        document["protection"]["file_chunks"]["files"][2]["file_sha256"] = "a" * 64
        self.trust_document(document)
        self.rejected("RELEASE_FILE_CHANGED")

    @unittest.skipUnless(os.name == "nt", "Windows mapped candidate verification")
    def test_signed_mapped_chunks_cover_all_files_and_reject_before_probe(self):
        document = self.chunked_document()
        self.trust_document(document)
        with self.verify(hold_files=True) as (gate, _):
            self.assertEqual(gate["integrity_io"]["method"], "signed-sha256-chunks-v1")
            actual = [(row["path"], row["bytes_hashed"], row["chunks"]) for row in gate["integrity_io"]["files"]]
            self.assertEqual(actual, [(row["path"], row["bytes"], 3 if row["path"] == "trial.exe" else 1)
                                      for row in document["files"]])
        exe = self.candidate / "trial.exe"
        stamp = exe.stat()
        with exe.open("r+b") as content:
            content.seek(1024**2)
            content.write(b"x")
        os.utime(exe, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(exe.stat().st_size, stamp.st_size)
        self.assertEqual(exe.stat().st_mtime_ns, stamp.st_mtime_ns)
        pins = {"build_id": "build", "plan_sha256": self.plan, "manifest_sha256": core.digest(self.raw),
                "sodium": self.sodium, "trust": {self.version: self.public}, "operation": Operation()}
        with patch("steam_release_guard.protection.godot.release.run_probe") as spawn:
            with self.assertRaises(Rejected) as error:
                verify_and_probe(self.candidate, self.manifest, self.signature,
                                 evidence=self.manifest.parent / "probe", **pins)
            self.assertEqual(error.exception.code, "RELEASE_FILE_CHANGED")
            spawn.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows read/delete sharing")
    def test_active_windows_gate_hashes_held_bytes_and_rechecks_next_request(self):
        package = self.candidate / "trial.pck"
        original = package.stat()
        with patch.object(integrity, "compare_inventory", side_effect=AssertionError("Reopened the locked distribution by path")):
            with self.verify(hold_files=True) as (record, _):
                self.assertEqual(record["integrity_io"]["bytes_hashed"], sum(map(len, FILES)))
                self.assertEqual(record["integrity_io"]["file_streams"], len(FILES))
                with self.assertRaises(PermissionError):
                    package.write_bytes(b"x" * original.st_size)
                with self.assertRaises(PermissionError):
                    package.rename(package.with_suffix(".other"))
                parent = self.candidate.parent
                with self.assertRaises(PermissionError):
                    parent.rename(parent.with_name(parent.name + "-swapped"))
        package.write_bytes(b"x" * original.st_size)
        os.utime(package, ns=(original.st_atime_ns, original.st_mtime_ns))
        self.rejected("RELEASE_FILE_CHANGED", hold_files=True)

    @unittest.skipUnless(os.name == "nt", "Windows prelaunch verification")
    def test_cancel_or_unexpected_file_after_authentication_never_creates_process(self):
        operation = Operation()
        evidence = self.manifest.parent / "probe"
        pins = {"build_id": "build", "plan_sha256": self.plan, "manifest_sha256": core.digest(self.raw),
                "sodium": self.sodium, "trust": {self.version: self.public}}
        with patch("steam_release_guard.protection.godot.release.run_probe") as spawn:
            evidence.mkdir()
            with self.assertRaises(Rejected) as output:
                verify_and_probe(self.candidate, self.manifest, self.signature, evidence=evidence,
                                 new_evidence=True, operation=operation, **pins)
            self.assertEqual(output.exception.code, "OUTPUT_EXISTS")
            with self.assertRaises(Cancelled):
                verify_and_probe(self.candidate, self.manifest, self.signature, evidence=evidence, operation=operation,
                                 on_verified=lambda _: operation.cancel.set(), **pins)
            operation.cancel.clear()
            with self.assertRaises(Rejected) as error:
                verify_and_probe(self.candidate, self.manifest, self.signature, evidence=evidence, operation=operation,
                                 on_verified=lambda _: (self.candidate / "extra.txt").write_text("unexpected"), **pins)
            self.assertEqual(error.exception.code, "RELEASE_CANDIDATE_DIRTY")
            spawn.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows held-lock windowed launch gate")
    def test_windowed_launch_holds_locks_binds_receipt_and_rejects_zero_starts(self):
        evidence = self.manifest.parent / "win-evidence"
        pins = {"build_id": "build", "plan_sha256": self.plan, "manifest_sha256": core.digest(self.raw),
                "sodium": self.sodium, "trust": {self.version: self.public}}
        observed = {}

        class FakeProc:
            pid = 42424
            returncode = 0

            def wait(self, timeout=None):
                return 0

            def poll(self):
                return 0

        def fake_popen(command, **kwargs):
            gate_file = evidence / "runtime-gate.json"
            self.assertTrue(gate_file.is_file(), "runtime-gate.json must exist before Popen")
            gate_doc = json.loads(gate_file.read_text(encoding="utf-8"))
            self.assertEqual(gate_doc["status"], "VERIFIED")
            self.assertEqual(gate_doc["manifest_sha256"], pins["manifest_sha256"])
            # Distribution files must still be held read-only when Popen runs
            with self.assertRaises(PermissionError):
                (self.candidate / "trial.pck").write_bytes(b"mutated")
            observed["gate_sha"] = core.file_digest(gate_file)
            observed["argv"] = command
            kwargs["stdout"].write(b"Windowed fake log\n")
            return FakeProc()

        with patch("steam_release_guard.protection.godot.release.subprocess.Popen", side_effect=fake_popen) as popen:
            gate, attempt = verify_and_launch_window(
                self.candidate, self.manifest, self.signature,
                evidence=evidence, operation=Operation(), **pins,
            )
            popen.assert_called_once()
        self.assertEqual(attempt["mode"], "windowed")
        self.assertEqual(attempt["start_count"], 1)
        self.assertEqual(attempt["process_id"], 42424)
        self.assertEqual(attempt["gate_receipt_sha256"], observed["gate_sha"])
        self.assertEqual(attempt["verified_manifest_sha256"], gate["manifest_sha256"])
        spawn_doc = json.loads((evidence / "runtime-spawn.json").read_text(encoding="utf-8"))
        self.assertEqual(spawn_doc["process_id"], 42424)
        self.assertEqual(spawn_doc["gate_receipt_sha256"], observed["gate_sha"])

        # Rejection and cancellation must result in zero Popen calls
        with patch("steam_release_guard.protection.godot.release.subprocess.Popen") as popen:
            with self.assertRaises(Rejected) as bad_sig:
                verify_and_launch_window(
                    self.candidate, self.manifest, self.signature,
                    evidence=self.manifest.parent / "win-reject", operation=Operation(),
                    **{**pins, "trust": {}},
                )
            self.assertEqual(bad_sig.exception.code, "RELEASE_SIGNER_UNTRUSTED")
            cancelled = Operation()
            cancelled.cancel.set()
            with self.assertRaises(Cancelled):
                verify_and_launch_window(
                    self.candidate, self.manifest, self.signature,
                    evidence=self.manifest.parent / "win-cancel", operation=cancelled, **pins,
                )
            popen.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows post-spawn cleanup and non-zero exit")
    def test_windowed_launch_reaps_child_on_spawn_receipt_failure(self):
        evidence = self.manifest.parent / "win-spawn-fail"
        pins = {"build_id": "build", "plan_sha256": self.plan, "manifest_sha256": core.digest(self.raw),
                "sodium": self.sodium, "trust": {self.version: self.public}}
        events = {"wait": 0, "terminate": 0, "close": 0}

        class HangingProc:
            pid = 51515
            returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                events["wait"] += 1
                if self.returncode is None:
                    raise __import__("subprocess").TimeoutExpired("trial.exe", timeout)
                return self.returncode

            def terminate(self):
                events["terminate"] += 1
                self.returncode = 1

        real_write = core.write_json

        def fail_spawn_receipt(path, value):
            if Path(path).name == "runtime-spawn.json":
                raise OSError("injected spawn receipt failure")
            return real_write(path, value)

        with (patch("steam_release_guard.protection.godot.release.subprocess.Popen", return_value=HangingProc()) as popen,
              patch("steam_release_guard.protection.godot.release._request_window_close",
                    side_effect=lambda _pid: events.__setitem__("close", events["close"] + 1)),
              patch.object(core, "write_json", side_effect=fail_spawn_receipt)):
            with self.assertRaises(Rejected) as error:
                verify_and_launch_window(
                    self.candidate, self.manifest, self.signature,
                    evidence=evidence, operation=Operation(), **pins,
                )
            popen.assert_called_once()
        self.assertEqual(error.exception.code, "WINDOW_POST_SPAWN_FAILED")
        self.assertIn("start_count=1", str(error.exception))
        self.assertEqual(events["close"], 1)
        self.assertEqual(events["terminate"], 1)
        self.assertGreaterEqual(events["wait"], 2)
        rt_doc = json.loads((evidence / "runtime.json").read_text(encoding="utf-8"))
        self.assertEqual(rt_doc["status"], "POST_SPAWN_FAILED")
        self.assertEqual(rt_doc["start_count"], 1)
        self.assertEqual(rt_doc["process_id"], 51515)

    @unittest.skipUnless(os.name == "nt", "Windows non-zero exit vs voluntary timeout close")
    def test_windowed_launch_propagates_nonzero_exit_and_distinguishes_voluntary_close(self):
        pins = {"build_id": "build", "plan_sha256": self.plan, "manifest_sha256": core.digest(self.raw),
                "sodium": self.sodium, "trust": {self.version: self.public}}

        # Case A: Game exits on its own with exit code 17 -> receipt keeps 17, raises WINDOW_EXIT_FAILED
        class CrashProc:
            pid = 61616
            returncode = 17

            def poll(self):
                return 17

            def wait(self, timeout=None):
                return 17

        ev_crash = self.manifest.parent / "win-crash-17"
        with patch("steam_release_guard.protection.godot.release.subprocess.Popen", return_value=CrashProc()):
            with self.assertRaises(Rejected) as err:
                verify_and_launch_window(
                    self.candidate, self.manifest, self.signature,
                    evidence=ev_crash, operation=Operation(), **pins,
                )
        self.assertEqual(err.exception.code, "WINDOW_EXIT_FAILED")
        self.assertIn("17", str(err.exception))
        rt_crash = json.loads((ev_crash / "runtime.json").read_text(encoding="utf-8"))
        self.assertEqual(rt_crash["exit_code"], 17)
        self.assertFalse(rt_crash["timed_out"])
        self.assertEqual(rt_crash["process_id"], 61616)

        # Case B: Voluntary timeout close -> WM_CLOSE causes clean exit 0 -> succeeds with timed_out=True
        class CleanCloseProc:
            pid = 71717
            returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                if self.returncode is None:
                    raise __import__("subprocess").TimeoutExpired("trial.exe", timeout)
                return self.returncode

        proc_b = CleanCloseProc()
        ev_close = self.manifest.parent / "win-timeout-close"
        with (patch("steam_release_guard.protection.godot.release.subprocess.Popen", return_value=proc_b),
              patch("steam_release_guard.protection.godot.release._request_window_close",
                    side_effect=lambda _pid: setattr(proc_b, "returncode", 0))):
            _gate, attempt = verify_and_launch_window(
                self.candidate, self.manifest, self.signature,
                evidence=ev_close, operation=Operation(), timeout=0.05, **pins,
            )
        self.assertEqual(attempt["exit_code"], 0)
        self.assertTrue(attempt["timed_out"])
        self.assertEqual(attempt["process_id"], 71717)
