"""Format and gate regression tests. The Orange replay exercises the real DLL and EXE."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock, patch

from steam_release_guard import core
from steam_release_guard.advanced import integrity
from steam_release_guard.operations import Cancelled, Operation
from steam_release_guard.protection._io import Rejected
from steam_release_guard.protection._native import Sodium
from steam_release_guard.protection.godot._signing import signing_version
from steam_release_guard.protection.godot.adapter import M3_VERSION
from steam_release_guard.protection.godot.lease import key_version
from steam_release_guard.protection.godot.release import FILES, verified_release, verify_and_probe
from steam_release_guard.protection.grgpack import RELEASE_DOMAIN
from steam_release_guard.protection.models import NativeCarrierIdentity, PublicSigningKey
from steam_release_guard.protection.profile import canonical_json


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
            with self.assertRaises(Cancelled):
                verify_and_probe(self.candidate, self.manifest, self.signature, evidence=evidence, operation=operation,
                                 on_verified=lambda _: operation.cancel.set(), **pins)
            operation.cancel.clear()
            with self.assertRaises(Rejected) as error:
                verify_and_probe(self.candidate, self.manifest, self.signature, evidence=evidence, operation=operation,
                                 on_verified=lambda _: (self.candidate / "extra.txt").write_text("unexpected"), **pins)
            self.assertEqual(error.exception.code, "RELEASE_CANDIDATE_DIRTY")
            spawn.assert_not_called()
