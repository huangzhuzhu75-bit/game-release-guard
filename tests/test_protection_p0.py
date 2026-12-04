"""P0 Exit 1, 2, 3, 5 and 6. Native checks use only the pinned local libraries."""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import random
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from steam_release_guard import core, project_backup, transactions
from steam_release_guard.operations import Operation
from steam_release_guard.protection import noop, secret_gate
from steam_release_guard.protection._io import file_ref
from steam_release_guard.protection._native import NativeBackends, NativePaths
from steam_release_guard.protection.grgpack import RELEASE_DOMAIN, SIGN_DOMAIN
from steam_release_guard.protection.keys import FixtureKeyProvider
from steam_release_guard.protection.lifecycle import P0Lifecycle, source_manifest
from steam_release_guard.protection.models import Check, CheckReport, ConfigurationCheck, EvidenceRef, Result
from steam_release_guard.protection.profile import canonical_json, compare_effective, load_profile, validate_profile
from steam_release_guard.protection.verification import NoopVerifier

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "protection"
A = EXAMPLES / "A-noop-safe-v1.yaml"
B = EXAMPLES / "B-unity-candidate-v1.yaml"
C = EXAMPLES / "C-invalid-v1.yaml"
FAKE_VALUE = "Fixture_AnonymousValue_6M2UgB0"
DISCLOSURE = "TEST-ONLY raw callback content"


def native_or_skip(test):
    names = ("GRG_TEST_SODIUM", "GRG_TEST_ZSTD", "GRG_TEST_LZ4")
    values = tuple(os.environ.get(name) for name in names)
    if not any(values):
        test.skipTest("NOT_VERIFIED: set GRG_TEST_SODIUM, GRG_TEST_ZSTD and GRG_TEST_LZ4 to the approved libraries")
    test.assertTrue(all(values), "Configure all three exact-version library paths together.")
    native = NativeBackends.load(NativePaths(*(Path(value) for value in values)))
    test.assertTrue(native.ok, native.error)
    return native.value


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json(value) if not isinstance(value, bytes) else value)


def independent_inventory(root):
    files, directories = [], []
    for path in sorted(root.rglob("*"), key=lambda child: child.relative_to(root).as_posix()):
        name = path.relative_to(root).as_posix()
        if path.is_dir():
            directories.append(name)
        else:
            content = path.read_bytes()
            files.append({"path": name, "size": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    return {"directories": directories, "files": files}


def fixture(root, selected=b"GRG vector v1\n", player_size=64 * 1024):
    names = ["Fixture::Selected", "Fixture::Keep", *(f"Fixture::Symbol{index}" for index in range(19))]
    write(root / noop.DESCRIPTOR, {"engine": "noop", "version": noop.VERSION, "purpose": "TEST-ONLY"})
    write(root / noop.SYMBOLS, names)
    for name, _ in noop._WRITES:
        write(root / name, b"fixture initial state\n")
    write(root / noop.ASSETS[0][2], selected)
    write(root / noop.ASSETS[1][2], b"GRG ordinary asset\n")
    write(root / noop.BASELINE / noop.PROGRAM,
          {"schema": 1, "entry": noop.ENTRY, "opcode": "read-fixture-player", "symbols": names})
    write(root / noop.BASELINE / noop.PLAYER, b"GRG NOOP READY\n".ljust(player_size, b"."))
    write(root / ".fixture-hidden", b"private fixture metadata\n")
    (root / "Empty Directory").mkdir()


class Workspace(unittest.TestCase):
    def setUp(self):
        self.operation = Operation()
        temporary = tempfile.TemporaryDirectory(prefix="grg-p0-")
        self.addCleanup(temporary.cleanup)
        self.root = project_backup.safe_path(temporary.name)
        variables = patch.dict(os.environ, {"SRG_LOCK_DIRECTORY": str(self.root / "locks")})
        variables.start()
        self.addCleanup(variables.stop)
        self.git = shutil.which("git")

    def prepare(self, lifecycle, project, profile=A):
        document = json.loads(profile.read_text(encoding="utf-8"))
        return lifecycle.prepare(project, profile, build_id="fixture-001",
                                 skill_effective=document, plugin_effective=copy.deepcopy(document))

    def assert_ok(self, outcome):
        self.assertTrue(outcome.ok, outcome.error)
        return outcome.value

    def assert_code(self, outcome, code):
        self.assertFalse(outcome.ok, outcome)
        self.assertEqual(outcome.error.code, code)
        return outcome.error

    def git_run(self, project, *arguments, expected=0):
        if self.git is None:
            self.skipTest("NOT_VERIFIED: Git executable is unavailable")
        root = str(project).removeprefix("\\\\?\\")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        prefixed = [self.git, "-C", root, "-c", "core.autocrlf=false", "-c", "user.name=GRG Fixture",
                    "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false", *arguments]
        completed = subprocess.run(prefixed, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   creationflags=flags, timeout=20)
        self.assertEqual(completed.returncode, expected, completed.stderr.decode("utf-8", "replace"))
        return completed.stdout

    def scan(self, root, engine="noop", git=None):
        project = core.Project(root, engine, "1.0.0", root / noop.DESCRIPTOR)
        return secret_gate.scan(project, git_executable=git or self.git, operation=self.operation)


class ConfigurationTests(Workspace):
    def test_exit3_effective_settings_not_just_profile_or_order(self):
        data = json.loads(A.read_text(encoding="utf-8"))
        first = self.assert_ok(validate_profile(data, capabilities=noop.CAPABILITIES))
        reverse = dict(reversed(tuple(data.items())))
        check = ConfigurationCheck(first, noop.CAPABILITIES, noop.SAFE_PRESET, first, data, reverse)
        self.assertEqual(self.assert_ok(compare_effective(check)), core.digest(canonical_json(data)))
        changed = copy.deepcopy(reverse)
        changed["obfuscate"]["scope_pct"] = 8
        self.assert_ok(validate_profile(changed, capabilities=noop.CAPABILITIES))
        issue = self.assert_code(compare_effective(replace(check, plugin_effective=changed)), "PROFILE_MISMATCH")
        self.assertEqual(issue.context.field, "/obfuscate/scope_pct")
        self.assert_code(compare_effective(replace(check, plugin_effective=None)), "NOT_VERIFIED")
        mismatched_preset = replace(noop.SAFE_PRESET, fields={"/build/target": "unexpected"})
        self.assert_code(compare_effective(replace(check, safe_preset=mismatched_preset)), "PROFILE_MISMATCH")
        # RFC 8785 orders names by UTF-16 code units and preserves control/string semantics.
        self.assertEqual(canonical_json({"\ue000": 2, "\U0001f600": "\n\\", "z": 1}),
                         '{"z":1,"😀":"\\n\\\\","":2}'.encode("utf-8"))

    def test_exit3_signed_samples_and_yaml_subset(self):
        if load_profile(A).error and load_profile(A).error.code == "NOT_VERIFIED":
            self.skipTest("NOT_VERIFIED: local PyYAML 6.0.3 is unavailable")
        self.assertEqual(self.assert_ok(load_profile(A, capabilities=noop.CAPABILITIES)).engine, "noop")
        self.assertEqual(self.assert_ok(load_profile(B)).engine, "unity")
        self.assert_code(load_profile(B, capabilities=noop.CAPABILITIES), "ADAPTER_UNAVAILABLE")
        error = self.assert_code(load_profile(C), "PROFILE_INVALID")
        self.assertEqual(error.context.field, "/keys/master_key")
        self.assertNotIn("TEST-ONLY-FIELD", repr(error))
        sample = A.read_bytes()
        for number, invalid in enumerate((
                b"\xef\xbb\xbf" + sample, b"---\n" + sample, sample + b"\n---\n{}",
                b'{"schema":1,"schema":1}', b'{"<<":{}}', b'{"k": &a [1], "l": *a}',
                b'{"k": !!str 1}', b'{"k": NaN}', sample.replace(b'"schema": 1', b'"schema": 1.0'),
                sample.replace(b'"schema": 1', b'"schema": true'), b"[" * 17 + b"0" + b"]" * 17,
                b" " * (1024 * 1024 + 1), sample.replace(b"p0-fixture", b"p0-\xff"),
                sample.replace(b"Fixture::Selected", b"Fixture::\\ud800"))):
            with self.subTest(number=number):
                path = self.root / "invalid.yaml"
                path.write_bytes(invalid)
                self.assert_code(load_profile(path), "PROFILE_INVALID")
        with patch.dict("sys.modules", {"yaml": None}):
            self.assert_code(load_profile(A), "NOT_VERIFIED")


class AuditTests(Workspace):
    def test_exit6_work_tree_hard_stop_is_read_only(self):
        if load_profile(A).error:
            self.skipTest("NOT_VERIFIED: local PyYAML 6.0.3 is unavailable")
        project = self.root / "source"
        fixture(project)
        write(project / "Config" / "creds.ini", f'api_key = "{FAKE_VALUE}"\n'.encode())
        before = source_manifest(project)
        lifecycle = P0Lifecycle(self.root / "runs", git_executable=self.git)
        with patch.object(noop.NoopAdapter, "plan") as plan, patch.object(project_backup, "create") as backup:
            issue = self.assert_code(self.prepare(lifecycle, project), "SECRET_FOUND")
        plan.assert_not_called()
        backup.assert_not_called()
        self.assertEqual((issue.context.path, issue.context.line), ("Config/creds.ini", 1))
        self.assertNotIn(FAKE_VALUE, repr(issue))
        self.assertEqual(source_manifest(project), before)
        self.assertFalse((self.root / "runs").exists())
        self.assertFalse((self.root / "locks").exists())

    def test_exit6_current_head_and_staged_index_only(self):
        project = self.root / "source"
        fixture(project)
        self.git_run(project, "init", "-q")
        file = project / "Config/current.ini"
        write(file, b"enabled=true\n")
        self.git_run(project, "add", "--", "Config/current.ini")
        self.assertTrue(self.assert_ok(self.scan(project)).git_checked)
        self.git_run(project, "commit", "-qm", "safe")
        write(file, f'access_token = "{FAKE_VALUE}"\n'.encode())
        self.git_run(project, "add", "--", "Config/current.ini")
        write(file, b"enabled=true\n")
        before = source_manifest(project)
        staged = self.assert_code(self.scan(project), "SECRET_FOUND")
        self.assertEqual(staged.context.path, "Config/current.ini")
        self.assertIn("Git index", staged.message)
        self.assertNotIn(FAKE_VALUE, repr(staged))
        self.assertEqual(source_manifest(project), before)
        self.git_run(project, "commit", "-qm", "fixture secret in HEAD")
        self.git_run(project, "add", "--", "Config/current.ini")
        head = self.assert_code(self.scan(project), "SECRET_FOUND")
        self.assertIn("Git HEAD", head.message)
        self.git_run(project, "commit", "-qm", "safe again")
        self.assertTrue(self.assert_ok(self.scan(project)).git_checked)
        self.assert_code(self.scan(project, git=self.root / "missing-git"), "SECRET_SCAN_INCOMPLETE")

    def test_exit6_native_ue_field_whitelist_is_narrow_and_carriers_are_tracked(self):
        project = self.root / "source"
        project.mkdir()
        self.git_run(project, "init", "-q")
        native = project / "Config/DefaultCrypto.ini"
        fake_aes = base64.b64encode(bytes(range(1, 33))).decode()
        write(native, (f'[{core.CRYPTO}]\nEncryptionKey="{fake_aes}"\nSigningPrivateExponent="{fake_aes}"\n'
                       f'+SecondaryEncryptionKeys=(Name="synthetic",Key="{fake_aes}")\n').encode())
        self.git_run(project, "add", "--", "Config/DefaultCrypto.ini")
        self.git_run(project, "commit", "-qm", "synthetic engine-native config")
        self.assertTrue(self.assert_ok(self.scan(project, "unreal")).git_checked)
        write(native, native.read_bytes() + f'client_secret="{FAKE_VALUE}"\n'.encode())
        issue = self.assert_code(self.scan(project, "unreal"), "SECRET_FOUND")
        self.assertEqual((issue.context.path, issue.context.line), ("Config/DefaultCrypto.ini", 5))
        self.assertNotIn(FAKE_VALUE, repr(issue))
        self.git_run(project, "checkout", "--", "Config/DefaultCrypto.ini")
        write(project / "Keys/depot.pfx", b"synthetic opaque carrier\n")
        self.git_run(project, "add", "--", "Keys/depot.pfx")
        (project / "Keys/depot.pfx").unlink()
        carrier = self.assert_code(self.scan(project, "unreal"), "SECRET_FOUND")
        self.assertEqual(carrier.context.field, "/rules/TRACKED_KEY_CARRIER")
        self.assertEqual(carrier.context.path, "Keys/depot.pfx")

    def test_exit6_broken_git_range_is_not_silent(self):
        root = self.root / "source"
        fixture(root)
        write(root / ".git", b"gitdir: ./nonexistent\n")
        self.assert_code(self.scan(root), "SECRET_SCAN_INCOMPLETE")


class LifecycleTests(Workspace):
    def _prepared(self, native=None, *, name="fixture", large=False):
        if load_profile(A).error:
            self.skipTest("NOT_VERIFIED: local PyYAML 6.0.3 is unavailable")
        container = self.root / name
        project = container / "source"
        work = container / "runs"
        profile = A
        if large:
            document = json.loads(A.read_bytes())
            document["assets"]["grgpack"].update(small_file_max_bytes=65536, chunk_bytes=65536)
            profile = container / "p0-fixture.yaml"
            write(profile, document)
            fixture(project, random.Random(7).randbytes(170_000), 2 * 1024**2)
        else:
            fixture(project)
        lifecycle = P0Lifecycle(work, native, git_executable=self.git)
        before = source_manifest(project)
        prepared = self.assert_ok(self.prepare(lifecycle, project, profile))
        self.assertEqual(prepared.source_manifest, before)
        self.assertFalse(work.exists())
        return project, work, lifecycle, prepared

    def _run(self, lifecycle, prepared, identifier):
        return lifecycle.execute(prepared, run_id=identifier, approved_plan_sha256=prepared.plan_sha256)

    def test_exit5_missing_native_backend_refuses_accepted(self):
        project, work, lifecycle, prepared = self._prepared()
        self.assert_code(self._run(lifecycle, prepared, "missing"), "NOT_VERIFIED")
        self.assertFalse(work.exists())
        self.assertEqual(source_manifest(project), prepared.source_manifest)
        self.assert_code(NativeBackends.load(None), "NOT_VERIFIED")

    def test_exit2_and_5_accepted_fixture_reuses_backup_stage_and_integrity(self):
        native = native_or_skip(self)
        self.assertTrue(native.sodium.aes_available, "NOT_VERIFIED: pinned libsodium has no AES-GCM hardware support")
        project, work, lifecycle, planned = self._prepared(native)
        result = self.assert_ok(self._run(lifecycle, planned, "happy"))
        self.assertEqual(result.status, "ACCEPTED", result)
        self.assertEqual(source_manifest(project), planned.source_manifest)
        self.assertEqual(independent_inventory(project), json.loads(planned.source_manifest))
        self.assertTrue(result.original_unchanged)
        self.assertEqual(result.backup.parent, work / "happy/backups")
        self.assertEqual(project_backup.verify(result.backup)["status"], "VERIFIED")
        self.assertEqual({check.layer for check in result.checks}, {"configuration", "artifact", "runtime"})
        self.assertTrue(all(check.status == "PASS" for check in result.checks), result.checks)
        self.assertEqual(result.candidate, work / "happy/candidate")
        self.assertFalse((result.candidate / noop.ASSETS[0][2]).exists())
        self.assertFalse((result.candidate / noop.MAPPING).exists())
        program = json.loads((result.candidate / noop.PROGRAM).read_bytes())
        self.assertIn(noop.ENTRY, program["symbols"])
        self.assertNotIn("Fixture::Selected", program["symbols"])
        self.assertEqual(sum("::grg_" in name for name in program["symbols"]), 1)
        run = work / "happy/run.json"
        saved = run.read_bytes()
        self.assertEqual(self.assert_ok(self._run(lifecycle, planned, "happy")), result)
        self.assertEqual(run.read_bytes(), saved)
        self.assert_code(P0Lifecycle(work, git_executable=self.git).recover("happy"), "NOT_VERIFIED")
        self.assertNotIn(FAKE_VALUE.encode(), saved)
        (result.candidate / noop.PROGRAM).write_bytes(b"changed after acceptance")
        self.assert_code(self._run(lifecycle, planned, "happy"), "VERIFY_FAILED")

    def test_preflight_stale_plan_and_unverified_backup_do_not_apply(self):
        native = native_or_skip(self)
        project, work, lifecycle, planned = self._prepared(native)
        edit = project / "after-plan.txt"
        write(edit, b"later source edit\n")
        changed = source_manifest(project)
        self.assert_code(self._run(lifecycle, planned, "stale"), "PLAN_STALE")
        self.assertFalse(work.exists())
        self.assertEqual(source_manifest(project), changed)
        edit.unlink()
        with patch.object(project_backup, "verify", return_value={"status": "INCOMPLETE"}), \
                patch.object(noop.NoopAdapter, "before_build") as before_build:
            outcome = self.assert_ok(self._run(lifecycle, planned, "bad-backup"))
        before_build.assert_not_called()
        self.assertEqual(outcome.status, "ABORTED_NO_CHANGES")
        self.assertEqual(outcome.failure_code, "BACKUP_FAILED")
        self.assertEqual(source_manifest(project), planned.source_manifest)

    def _rolled_back(self, outcome, project, work, prepared, phase, cause):
        result = self.assert_ok(outcome)
        self.assertEqual((result.status, result.phase, result.failure_code), ("ROLLED_BACK", phase, cause), result)
        self.assertIsNone(result.candidate)
        self.assertTrue(result.original_unchanged)
        self.assertEqual(project_backup.verify(result.backup)["status"], "VERIFIED")
        self.assertEqual(source_manifest(project), prepared.source_manifest)
        self.assertEqual(source_manifest(result.recovered), prepared.source_manifest)
        self.assertEqual(independent_inventory(project), json.loads(prepared.source_manifest))
        self.assertEqual(independent_inventory(result.recovered), json.loads(prepared.source_manifest))
        receipt = json.loads(result.recovered.with_name(result.recovered.name + ".srg-restore.json").read_bytes())
        self.assertEqual(receipt["status"], "COMPLETE")
        run = json.loads((work / result.run_id / "run.json").read_bytes())
        self.assertEqual(run["status"], "ROLLED_BACK")
        self.assertTrue(run["original_unchanged"])
        self.assertNotIn(DISCLOSURE, repr(run))
        self.assertNotIn(DISCLOSURE, repr(result))
        return result

    def test_exit1_four_fault_groups_rollback_and_exit2_original_bytes(self):
        native = native_or_skip(self)
        # The signed groups each start from the same fixture shape. The resource fault hits after
        # a full SecretStream frame. A separate test exercises the smaller AES-GCM fixture.
        saved_write = core.atomic_write
        saved_sign = FixtureKeyProvider.sign
        saved_push = type(native.sodium).stream_push
        saved_verify = NoopVerifier.verify_runtime

        for name, phase, cause in (
                ("hardening", "hardening", "ADAPTER_FAILED"), ("encryption", "encryption", "PACK_IO_FAILED"),
                ("pack-signature", "pack-signature", "SIGN_FAILED"), ("release-signature", "release-signature", "SIGN_FAILED"),
                ("verifier-fail", "verification", "VERIFY_FAILED"), ("verifier-error", "verification", "VERIFY_FAILED"),
                ("threshold", "verification", "VERIFY_FAILED"), ("recorded-pass", "verification", "VERIFY_FAILED"),
                ("not-verified", "verification", "NOT_VERIFIED")):
            with self.subTest(fault=name):
                project, work, lifecycle, prepared = self._prepared(native, name=name, large=True)
                calls = []
                failed_run = work / "failed"

                def fail_second(path, contents):
                    if path == failed_run / "copy/Config/fixture-two.txt" and contents == noop._WRITES[1][1]:
                        calls.append("second write")
                        self.assertEqual((failed_run / "copy/Config/fixture-one.txt").read_bytes(), noop._WRITES[0][1])
                        self.assertEqual(path.read_bytes(), b"fixture initial state\n")
                        raise OSError(DISCLOSURE)
                    return saved_write(path, contents)

                def fail_frame(sodium, state, data, aad, tag):
                    calls.append("cipher frame")
                    if len(calls) == 2:
                        self.assertEqual(len(data), 65536)
                        raise OSError(DISCLOSURE)
                    return saved_push(sodium, state, data, aad, tag)

                def fail_sign(provider, request, *, operation):
                    target = SIGN_DOMAIN if name == "pack-signature" else RELEASE_DOMAIN
                    if request.message.startswith(target):
                        calls.append("signer invoked")
                        self.assertEqual(len(list((failed_run / "evidence").glob("*.body"))), 1)
                        raise OSError(DISCLOSURE)
                    return saved_sign(provider, request, operation=operation)

                def fail_verify(verifier, request, *, operation):
                    calls.append("verifier invoked")
                    self.assertTrue(request.candidate_manifest.signature.path.is_file())
                    self.assertTrue((request.candidate.root / noop.PACK).is_file())
                    if name == "verifier-error":
                        return Result.failure("VERIFY_FAILED", DISCLOSURE, "runtime")
                    outcome = self.assert_ok(saved_verify(verifier, request, operation=operation))
                    self.assertTrue(all(check.status == "PASS" for check in outcome.checks))
                    statuses = {"verifier-fail": "FAIL", "recorded-pass": "RECORDED_PASS", "not-verified": "NOT_VERIFIED"}
                    failed = replace(outcome.checks[0], status=statuses[name],
                                     evidence=(EvidenceRef("release.json", request.candidate_manifest.manifest.sha256),))
                    return Result.success(CheckReport((failed, *outcome.checks[1:])))

                def over_budget(workspace):
                    calls.append("threshold evidence")
                    path = workspace.evidence_root / "actual-threshold-fixture.json"
                    write(path, {"scope": "TEST-ONLY", "baseline_samples": [10, 10, 10], "candidate_samples": [20, 20, 20]})
                    return EvidenceRef(path.name, file_ref(path).sha256)

                if name == "hardening":
                    injector = patch.object(core, "atomic_write", side_effect=fail_second)
                elif name == "encryption":
                    injector = patch.object(type(native.sodium), "stream_push", fail_frame)
                elif name.endswith("signature"):
                    injector = patch.object(FixtureKeyProvider, "sign", fail_sign)
                elif name == "threshold":
                    injector = patch.object(lifecycle, "_measurement", side_effect=over_budget)
                else:
                    injector = patch.object(NoopVerifier, "verify_runtime", fail_verify)
                with injector:
                    result = self._rolled_back(self._run(lifecycle, prepared, "failed"), project, work, prepared, phase, cause)
                self.assertEqual(len(calls), 2 if name == "encryption" else 1)
                self.assertEqual((failed_run / "copy/Config/fixture-one.txt").read_bytes(), b"fixture initial state\n")
                self.assertEqual((failed_run / "copy/Config/fixture-two.txt").read_bytes(), b"fixture initial state\n")
                if name in {"hardening", "encryption", "pack-signature"}:
                    self.assertFalse((failed_run / "candidate").exists())
                if name == "encryption":
                    self.assertFalse(list((failed_run / "evidence").glob("*.body")))
                if name == "threshold":
                    self.assertEqual(next(check.status for check in result.checks if check.id == "cold-start"), "FAIL")
                later = result.recovered / "Config/fixture-one.txt"
                write(later, b"changed after recovery\n")
                self.assertEqual(self.assert_ok(lifecycle.recover("failed")).recovered, result.recovered)
                self.assertEqual(later.read_bytes(), b"changed after recovery\n")
                retry = self.assert_ok(self._run(lifecycle, prepared, "successful-retry"))
                self._assert_fresh_retry(retry)
                self.assertEqual(source_manifest(project), prepared.source_manifest)

    def _assert_fresh_retry(self, retry):
        self.assertEqual(retry.status, "ACCEPTED", retry)

    def test_restart_recovers_exact_transaction_or_preserves_a_later_edit(self):
        native = native_or_skip(self)
        for conflict in (False, True):
            with self.subTest(conflict=conflict):
                project, work, lifecycle, prepared = self._prepared(native, name=f"restart-{conflict}")
                with patch.object(noop.NoopAdapter, "build", side_effect=SystemExit(77)):
                    with self.assertRaises(SystemExit):
                        self._run(lifecycle, prepared, "restart")
                receipt = work / "restart/run.json"
                interrupted = json.loads(receipt.read_bytes())
                self.assertEqual(interrupted["status"], "RUNNING")
                exact = work / "restart/copy" / interrupted["transaction"]
                self.assertEqual(json.loads(exact.read_bytes())["status"], "applied")
                resume = P0Lifecycle(work, git_executable=self.git)
                if conflict:
                    target = work / "restart/copy/Config/fixture-two.txt"
                    write(target, b"new work outside the interrupted run\n")
                    blocked = self.assert_ok(resume.recover("restart"))
                    self.assertEqual(blocked.status, "ROLLBACK_PENDING")
                    self.assertEqual(target.read_bytes(), b"new work outside the interrupted run\n")
                    self.assertEqual(source_manifest(project), prepared.source_manifest)
                    write(target, noop._WRITES[1][1])
                self._rolled_back(resume.recover("restart"), project, work, prepared, "build", "INTERRUPTED")

    def test_restart_new_recovery_directory_when_a_prior_restore_was_interrupted(self):
        native = native_or_skip(self)
        project, work, lifecycle, prepared = self._prepared(native)
        with patch.object(noop.NoopAdapter, "build", side_effect=SystemExit(77)):
            with self.assertRaises(SystemExit):
                self._run(lifecycle, prepared, "restart")
        real_restore = project_backup.restore

        def interrupted_restore(snapshot, output, **kwargs):
            output.mkdir()
            write(output.with_name(output.name + ".srg-restore.json"), {"status": "INCOMPLETE"})
            raise OSError(DISCLOSURE)

        with patch.object(project_backup, "restore", side_effect=interrupted_restore):
            blocked = self.assert_ok(lifecycle.recover("restart"))
        self.assertEqual(blocked.status, "ROLLBACK_PENDING")
        failed = json.loads((work / "restart/run.json").read_bytes())["recovery_target"]
        self.assertIs(project_backup.restore, real_restore)
        recovered = self._rolled_back(lifecycle.recover("restart"), project, work, prepared, "build", "INTERRUPTED")
        self.assertNotEqual(recovered.recovered.name, failed)
        self.assertTrue((work / "restart" / failed).is_dir())


class RecoveryBridgeTests(Workspace):
    def test_exact_transaction_and_legacy_latest_rollback_share_one_log_format(self):
        project = self.root / "source"
        fixture(project)
        before = independent_inventory(project)
        original = core.Project(project, "noop", noop.VERSION, project / noop.DESCRIPTOR)
        snapshot = project_backup.create(original, self.root / "full")["backup_path"]
        restored = self.root / "copy"
        self.assertEqual(project_backup.restore(snapshot, restored)["status"], "COMPLETE")
        self.assertEqual(independent_inventory(restored), before)
        working = replace(original, root=restored, descriptor=restored / noop.DESCRIPTOR)

        def changes(name, new):
            return [core.Change(name, new, "P0 fixture", core.file_digest(restored / name))]

        first = transactions.apply_restored(working, planner=lambda: changes(noop._WRITES[0][0], b"first"))
        second = transactions.apply(working, planner=lambda: changes(noop._WRITES[1][0], b"second"),
                                    backup_dir=self.root / "second-full")
        self.assertEqual(Path(transactions.rollback_preview(working)["journal"]), second)
        self.assertEqual(transactions.rollback(working, journal_path=first), first)
        self.assertEqual(json.loads(first.read_bytes())["status"], "rolled_back")
        self.assertEqual(json.loads(second.read_bytes())["status"], "applied")
        self.assertEqual((restored / noop._WRITES[0][0]).read_bytes(), b"fixture initial state\n")
        self.assertEqual((restored / noop._WRITES[1][0]).read_bytes(), b"second")
        self.assertEqual(transactions.rollback(working), second)
        self.assertEqual(independent_inventory(project), before)
