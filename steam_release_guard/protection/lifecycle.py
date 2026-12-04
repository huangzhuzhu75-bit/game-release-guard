"""Read-only plan, verified-copy execution, sealed receipt and exact P0 recovery."""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import tempfile
from contextlib import ExitStack
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from .. import core, project_backup, staging, transactions
from ..advanced import integrity
from ..advanced.common import read_bounded
from ..operations import Cancelled, GuardError, Operation, load_journal, seal, writer
from . import noop, secret_gate
from ._io import Rejected, file_ref, new_file
from ._native import NativeBackends
from .grgpack import GRGPack, RELEASE_DOMAIN
from .keys import FixtureKeyProvider, TEST_ONLY_SIGNER
from .models import (
    ArtifactCheck, BuildRequest, Check, ClassificationRequest, ConfigurationCheck, DeriveKeyRequest,
    DetectRequest, DetectedProject, EncryptRequest, EvidenceRef, FinishBuildRequest, KeyRequest, PackIdentity,
    PlanRequest, PrepareBuildRequest, ProtectionPlan, PublicSigningKey, Result, RunWorkspace, RuntimeCheck,
    SealPackRequest, SignRequest, SignedManifestRef,
)
from .planning import inventory_bytes as _inventory_bytes, plan_digest as _plan_hash, plan_document, source_manifest
from .profile import canonical_json, load_profile, profile_document
from .verification import NoopVerifier

_RUN_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_SHA = re.compile(r"[0-9a-f]{64}")
_COPY = "copy"
_BACKUPS = "backups"
_BUILD = "build"
_EVIDENCE = "evidence"
_CANDIDATE = "candidate"
_PENDING = "pending"
_RUN = "run.json"
_TERMINAL = {"ACCEPTED", "ROLLED_BACK", "ABORTED_NO_CHANGES"}
_PIN = PublicSigningKey(TEST_ONLY_SIGNER, bytes.fromhex("29acbae141bccaf0b22e1a94d34d0bc7361e526d0bfe12c89794bc9322966dd7"))
_TRUST = {TEST_ONLY_SIGNER: _PIN}
_SAFE_CODES = {
    "ADAPTER_FAILED", "ADAPTER_UNAVAILABLE", "BACKUP_FAILED", "CANCELLED", "KEY_UNAVAILABLE", "NOT_VERIFIED",
    "OUTPUT_EXISTS", "PACK_AUTH_FAILED", "PACK_ENCRYPT_FAILED", "PACK_HASH_MISMATCH", "PACK_IDENTITY_MISMATCH",
    "PACK_ID_REUSED", "PACK_INVALID", "PACK_IO_FAILED", "PACK_SIGNATURE_INVALID", "PACK_TRUNCATED",
    "PLAN_STALE", "PROFILE_INVALID", "PROFILE_MISMATCH", "SECRET_FOUND", "SECRET_SCAN_INCOMPLETE",
    "SIGN_FAILED", "STAGE_FAILED", "VERIFY_FAILED",
    "DEPENDENCY_MISMATCH", "EXPORT_INCOMPLETE", "GODOT_FAILED", "GODOT_M2_FAILED", "INVALID_PROBE", "MAPPING_INVALID",
    "PCK_EVIDENCE_MISMATCH", "PCK_SCOPE_MISMATCH", "PRIVATE_ARTIFACT", "PROBE_FAILED", "REVIEW_REQUIRED",
    "RELEASE_CANDIDATE_BUSY", "RELEASE_CANDIDATE_DIRTY", "RELEASE_FILE_CHANGED", "RELEASE_FILE_MISSING",
    "RELEASE_MANIFEST_INVALID", "RELEASE_MANIFEST_PIN", "RELEASE_PLAN_MISMATCH", "RELEASE_SIGNATURE_INVALID",
    "RELEASE_SIGNER_UNTRUSTED", "TEMPLATE_KEY_MISMATCH", "TEMPLATE_KEY_RESIDUE", "TEMPLATE_MISMATCH",
    "TEMPLATE_PAIRING_FAILED", "UNSUPPORTED_PROJECT", "WHITELIST_VIOLATION",
}


@dataclass(frozen=True)
class PreparedRun:
    detected: DetectedProject
    configuration: ConfigurationCheck
    plan: ProtectionPlan
    plan_sha256: str
    source_manifest: bytes = field(repr=False)


@dataclass(frozen=True)
class RunResult:
    run_id: str
    status: str
    phase: str
    source_manifest_sha256: str
    original_unchanged: bool
    backup: Path | None = None
    recovered: Path | None = None
    candidate: Path | None = None
    checks: tuple[Check, ...] = ()
    failure_code: str | None = None
    isolation: str | None = None


def _backup_manifest(journal):
    return _inventory_bytes(({key: item[key] for key in ("path", "size", "sha256")} for item in journal["files"]),
                            journal["directories"])


def _safe_restore(source, document):
    for item in json.loads(document)["files"]:
        normalized = "/" + item["path"].casefold()
        if normalized.endswith(("/.git", "/.git/commondir", "/.git/objects/info/alternates", "/.git/objects/info/http-alternates")):
            raise Rejected("BACKUP_FAILED", "P0 execution requires self-contained Git metadata in the restored copy.")
    config = core.local_path(source, ".git/config")
    if config.is_file() and re.search(rb"(?im)^\s*worktree\s*(?:=|\r?$)", read_bounded(config, 1024 * 1024)):
        raise Rejected("BACKUP_FAILED", "P0 execution cannot reuse Git metadata pointing to another work tree.")


def _take(result, default):
    if result.ok:
        return result.value
    code = result.error.code if result.error and result.error.code in _SAFE_CODES else default
    raise Rejected(code, "The required P0 operation did not complete.")


def _operation(operation):
    if operation is None:
        return Operation()
    # Older backup callbacks include paths. P0 forwards only the known progress fields.
    child = Operation(lambda event: operation.progress(
        {name: event[name] for name in ("phase", "current", "total", "cancellable") if name in event}))
    child.cancel = operation.cancel
    return child


def _checks(reports, plan):
    checks = tuple(check for report in reports for check in report.checks)
    required = {check.id for check in checks if check.required and check.status == "PASS"}
    if (len({check.id for check in checks}) != len(checks) or set(plan.required_checks) - required
            or any(check.status == "FAIL" or (check.required and check.status != "PASS") for check in checks)):
        code = "NOT_VERIFIED" if any(check.status == "NOT_VERIFIED" for check in checks) else "VERIFY_FAILED"
        raise Rejected(code, "A mandatory P0 acceptance check did not pass.")


def _record(run, journal, **update):
    journal.update(update, updated_utc=core.utc_now())
    core.write_json(core.local_path(run, _RUN), seal(journal))


def _read(run):
    path = core.local_path(run, _RUN)
    journal = json.loads(read_bounded(path, 1024 * 1024))
    if (not isinstance(journal, dict) or journal.get("schema") != 1 or journal.get("operation") != "protection-p0"
            or journal.get("run_id") != run.name or journal.get("status") not in _TERMINAL | {"RUNNING", "ROLLBACK_PENDING"}
            or seal(dict(journal))["integrity_sha256"] != journal.get("integrity_sha256")
            or not _SHA.fullmatch(journal.get("source_manifest_sha256", ""))
            or not _SHA.fullmatch(journal.get("plan_sha256", ""))
            or type(journal.get("write_started")) is not bool):
        raise GuardError("Invalid P0 run receipt.")
    return journal


def _result(run, journal, native=None, godot=None):
    status = journal["status"]
    backup = _snapshot(run, journal) if journal["backup"] else None
    recovered = core.local_path(run, journal["recovered"]) if journal["recovered"] else None
    candidate = None
    if status == "ACCEPTED":
        candidate = core.local_path(run, _CANDIDATE)
        manifest = core.local_path(run, _EVIDENCE + "/release.json")
        signature = core.local_path(run, _EVIDENCE + "/release.ed25519")
        if journal.get("engine") == "godot":
            from .godot.release import verified_release
            if godot is None:
                raise Rejected("NOT_VERIFIED", "The Godot acceptance receipt requires independent release trust.")
            with verified_release(candidate, manifest, signature, plan_sha256=journal["plan_sha256"],
                                  manifest_sha256=journal["release_sha256"], build_id=journal["build_id"],
                                  sodium=godot.sodium, trust=godot.trust, operation=Operation()):
                for name, expected in journal["promotion_evidence"].items():
                    if core.file_digest(core.local_path(run, _EVIDENCE + "/" + name)) != expected:
                        raise Rejected("VERIFY_FAILED", "A Godot promotion or runtime receipt has changed.")
        else:
            if not NativeBackends.approved(native):
                raise Rejected("NOT_VERIFIED", "The P0 acceptance receipt requires the pinned local signing backend.")
            data = read_bounded(manifest, 64 * 1024**2)
            signed = (core.digest(data) == journal["release_sha256"] and
                      native.sodium.verify(_PIN.public_key, RELEASE_DOMAIN + data, read_bounded(signature, 64)))
            checked = integrity.verify(candidate, manifest, journal["build_id"], journal["release_sha256"])
            if not signed or checked["status"] != "INTEGRITY_MATCH":
                raise Rejected("VERIFY_FAILED", "The previously accepted candidate or its signed receipt has changed.")
    checks = tuple(Check(item["id"], item["layer"], item["status"], item["required"], item["message"],
                         tuple(EvidenceRef(**ref) for ref in item["evidence"])) for item in journal.get("checks", ()))
    return RunResult(journal["run_id"], status, journal.get("failed_phase", journal["phase"]), journal["source_manifest_sha256"],
                     journal.get("original_unchanged", False), backup, recovered, candidate, checks,
                     journal["failure_code"], journal.get("isolation"))


def _snapshot(run, journal):
    relative = project_backup.relative_name(journal["backup"])
    if len(relative.split("/")) != 2 or not relative.startswith(_BACKUPS + "/"):
        raise GuardError("Invalid P0 backup ownership.")
    snapshot = core.local_path(run, relative)
    _, document = project_backup._load(snapshot)
    if (project_backup.safe_path(document["source"]) != project_backup.safe_path(journal["source"])
            or core.digest(_backup_manifest(document)) != journal["source_manifest_sha256"]):
        raise GuardError("P0 backup does not match the original project baseline.")
    return snapshot


def _restored(run, journal, path, op):
    receipt = project_backup._restoration(path)
    return (receipt is not None and receipt[0] == _snapshot(run, journal)
            and core.digest(source_manifest(path, operation=op)) == journal["source_manifest_sha256"])


def _eligible_lock(root):
    lock = project_backup.safe_path(os.environ.get("SRG_LOCK_DIRECTORY", Path(tempfile.gettempdir()) / "steam-release-guard-locks"))
    project_backup.disjoint(root, lock)


class P0Lifecycle:
    """Execute the approved protection plan inside one verified-copy transaction."""

    def __init__(self, work_root, backends=None, *, git_executable=None, godot=None):
        self.work_root = work_root
        self.backends = backends
        self.git_executable = git_executable
        self.godot = godot

    def _components(self, root, profile, build_id):
        if profile.engine == "godot" and self.godot is not None:
            _, run = self._location(build_id)
            adapter = self.godot.adapter(run, profile, self.git_executable)
            return self.godot.signer, adapter.encryptor, adapter
        if profile.engine != "noop":
            raise Rejected("ADAPTER_UNAVAILABLE", "P0 has no configured adapter for this engine.")
        keys = FixtureKeyProvider(self.backends.sodium if self.backends is not None else None)
        pack = GRGPack(self.backends, keys, registry_root=root / "pack-ids")
        return keys, pack, noop.NoopAdapter(profile, pack)

    def _configuration(self, profile, plugin, skill, plugin_effective, pack):
        if profile.engine == "godot":
            from .godot.formal import GodotVerifier, M3_CAPABILITIES, M3_SAFE_PRESET
            return (ConfigurationCheck(profile, M3_CAPABILITIES, M3_SAFE_PRESET, plugin, skill, plugin_effective),
                    GodotVerifier(self.godot))
        return (ConfigurationCheck(profile, noop.CAPABILITIES, noop.SAFE_PRESET, plugin, skill, plugin_effective),
                NoopVerifier(None, profile, pack, self.backends, _TRUST, None))

    def prepare(self, project, profile_path, *, build_id, skill_effective=None, plugin_effective=None,
                plugin_profile_path=None, operation=None) -> Result[PreparedRun]:
        op = _operation(operation)
        try:
            profile = load_profile(profile_path)
            if not profile.ok:
                return profile
            root = project_backup.safe_path(self.work_root)
            project_backup.disjoint(project_backup.safe_path(project), root)
            keys, pack, adapter = self._components(root, profile.value, build_id)
            detected = adapter.detect(DetectRequest(project, profile.value.engine), operation=op)
            if not detected.ok:
                return detected
            original = detected.value.project
            before = source_manifest(original.root, operation=op)
            scan = secret_gate.scan(original, git_executable=self.git_executable, operation=op)
            if not scan.ok:
                return scan
            _safe_restore(original.root, before)
            plugin = profile if plugin_profile_path is None else load_profile(plugin_profile_path)
            if not plugin.ok:
                return plugin
            config, verifier = self._configuration(profile.value, plugin.value, skill_effective, plugin_effective, pack)
            configured = verifier.verify_configuration(config, operation=op)
            if not configured.ok:
                return configured
            if original.engine == "godot":
                version = _take(keys.resolve_version(self.godot.signing_request(), operation=op), "KEY_UNAVAILABLE")
                if version not in self.godot.trust:
                    raise Rejected("RELEASE_SIGNER_UNTRUSTED", "The approved signing version must have independent trust.")
                versions = self.godot.native.version, version
            else:
                versions = tuple(_take(keys.resolve_version(request, operation=op), "KEY_UNAVAILABLE") for request in (
                    KeyRequest(profile.value.keys.keyring_ref, profile.value.keys.project_key_ref, "asset", "build"),
                    KeyRequest(profile.value.keys.keyring_ref, profile.value.keys.signing_key_ref, "sign", "build")))
            plan = adapter.plan(PlanRequest(detected.value, profile.value, build_id, core.digest(before), versions), operation=op)
            if not plan.ok:
                return plan
            if source_manifest(original.root, operation=op) != before:
                raise Rejected("PLAN_STALE", "Project changed during read-only audit and planning.")
            return Result.success(PreparedRun(detected.value, config, plan.value,
                                              _plan_hash(detected.value, plan.value, root), before))
        except Rejected as error:
            return error.result("plan")
        except (Cancelled, KeyboardInterrupt):
            return Result.failure("CANCELLED", "P0 planning cancelled.", "plan")
        except Exception:
            return Result.failure("PLAN_FAILED", "P0 could not establish a stable read-only plan.", "plan")

    def _location(self, run_id):
        if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
            raise Rejected("PLAN_INVALID", "Use a bounded lowercase P0 run ID.")
        root = project_backup.safe_path(self.work_root)
        return root, core.local_path(root, run_id)

    def execute(self, prepared, *, run_id, approved_plan_sha256, operation=None) -> Result[RunResult]:
        op = _operation(operation)
        try:
            root, run = self._location(run_id)
            original = prepared.detected.project
            project_backup.disjoint(original.root, root)
            _eligible_lock(original.root)
            plan = prepared.plan
            if (approved_plan_sha256 != prepared.plan_sha256 or approved_plan_sha256 != _plan_hash(prepared.detected, plan, root)
                    or core.digest(prepared.source_manifest) != plan.source_manifest_sha256):
                raise Rejected("PLAN_STALE", "Execution requires approval for this exact P0 plan.")
            existing = core.local_path(run, _RUN)
            if original.engine == "godot":
                from .godot.formal import require_host
                require_host()
                if (run_id != plan.build_id or self.godot is None or plan.native_carrier is None
                        or plan.profile_sha256 != core.digest(canonical_json(profile_document(prepared.configuration.profile)))):
                    raise Rejected("PLAN_STALE", "Godot requires the exact approved profile, carrier and matching run ID.")
            elif not existing.is_file() and not NativeBackends.approved(self.backends):
                raise Rejected("NOT_VERIFIED", "P0 execution requires the pinned local GRGPack and Ed25519 backends.")
            with writer():
                if existing.is_file():
                    journal = _read(run)
                    if journal["plan_sha256"] != approved_plan_sha256:
                        raise Rejected("PLAN_STALE", "This run ID is already bound to a different plan.")
                    return self._resume(run, journal)
                if run.exists():
                    raise Rejected("OUTPUT_EXISTS", "Choose a new run ID for the existing work directory.")
                if source_manifest(original.root, operation=op) != prepared.source_manifest:
                    raise Rejected("PLAN_STALE", "Original project changed after its P0 plan was prepared.")
                scan = secret_gate.scan(original, git_executable=self.git_executable, operation=op)
                if not scan.ok:
                    return scan
                profile = prepared.configuration.profile
                keys, pack, adapter = self._components(root, profile, plan.build_id)
                expected, verifier = self._configuration(profile, prepared.configuration.plugin_profile,
                    prepared.configuration.skill_effective, prepared.configuration.plugin_effective, pack)
                config = verifier.verify_configuration(expected, operation=op)
                if not config.ok:
                    return config
                run.mkdir(parents=True, exist_ok=False)
                journal = {}
                _record(run, journal, schema=1, operation="protection-p0", run_id=run_id, status="RUNNING",
                        phase="backup", source=str(original.root), build_id=plan.build_id, plan_sha256=approved_plan_sha256,
                        source_manifest_sha256=plan.source_manifest_sha256, write_started=False, backup=None, transaction=None,
                        recovered=None, recovery_target=None, failure_code=None, created_utc=core.utc_now())
                try:
                    if original.engine == "godot":
                        _record(run, journal, engine=original.engine, engine_version=original.version,
                                descriptor=original.descriptor.relative_to(original.root).as_posix())
                    self._apply(run, journal, prepared, config.value, keys, pack, adapter, op)
                except (Cancelled, KeyboardInterrupt):
                    return self._rollback_result(run, journal, "CANCELLED")
                except Rejected as error:
                    return self._rollback_result(run, journal, error.code)
                except Exception:
                    code = {"backup": "BACKUP_FAILED", "restore": "BACKUP_FAILED",
                            "release-signature": "SIGN_FAILED", "verification": "VERIFY_FAILED"}.get(journal["phase"], "ADAPTER_FAILED")
                    return self._rollback_result(run, journal, code)
                return Result.success(_result(run, journal, self.backends, self.godot))
        except Rejected as error:
            return error.result("execute")
        except (Cancelled, KeyboardInterrupt):
            return Result.failure("CANCELLED", "P0 execution cancelled.", "execute")
        except Exception:
            return Result.failure("RUN_FAILED", "P0 could not start or read the local execution receipt.", "execute")

    def _apply(self, run, journal, prepared, config, keys, pack, adapter, operation):
        original, plan = prepared.detected.project, prepared.plan
        native = plan.native_carrier is not None
        backup = project_backup.create(original, core.local_path(run, _BACKUPS), operation=operation)
        if backup["status"] != "COMPLETE":
            raise Rejected("BACKUP_FAILED", "Complete source backup was not available.")
        snapshot = project_backup.safe_path(backup["backup_path"])
        backup_name = snapshot.relative_to(run).as_posix()
        if (_snapshot(run, {**journal, "backup": backup_name}) != snapshot
                or project_backup.verify(snapshot, operation=operation)["status"] != "VERIFIED"):
            raise Rejected("BACKUP_FAILED", "Complete source backup could not be verified.")
        _record(run, journal, phase="restore", backup=backup_name)
        restored = core.local_path(run, _COPY)
        receipt = project_backup.restore(snapshot, restored, operation=operation)
        if receipt["status"] != "COMPLETE" or not _restored(run, journal, restored, operation):
            raise Rejected("BACKUP_FAILED", "Restored working copy did not match the planned baseline.")
        project = replace(original, root=restored, descriptor=core.local_path(restored,
                          original.descriptor.relative_to(original.root).as_posix()))
        workspace = RunWorkspace(journal["run_id"], project, core.local_path(run, _BUILD),
                                 core.local_path(run, _EVIDENCE),
                                 core.local_path(run, _PENDING if native else _CANDIDATE), prepared.plan_sha256)
        workspace.build_root.mkdir()
        workspace.evidence_root.mkdir()
        if native:
            with new_file(workspace.evidence_root / "source-manifest.json") as output:
                output.write(prepared.source_manifest)
            with new_file(workspace.evidence_root / "plan.json") as output:
                output.write(canonical_json({"plan_sha256": workspace.plan_sha256,
                                             "plan": plan_document(prepared.detected, plan, run.parent)}))
        baseline_dir = baseline_ref = baseline_id = None
        if not native:
            baseline_dir = core.local_path(restored, noop.BASELINE)
            baseline_id = "baseline-" + prepared.plan_sha256[:24]
            if baseline_id == plan.build_id:
                baseline_id += "-source"
            baseline = workspace.evidence_root / "baseline.json"
            baseline_pin = integrity.create(baseline_dir, baseline_id, baseline, operation=operation)
            baseline_ref = file_ref(baseline)
            if baseline_ref.sha256 != baseline_pin["manifest_sha256"]:
                raise Rejected("VERIFY_FAILED", "Baseline Manifest changed after creation.")
        history = [path.relative_to(restored).as_posix() for path in transactions.manifests(project)]
        operation.check_cancel()
        _record(run, journal, phase="hardening", write_started=True, prior_transactions=history)
        active = _take(adapter.before_build(PrepareBuildRequest(workspace, plan), operation=operation), "ADAPTER_FAILED")
        transaction = active.transaction_journal
        if transaction is None:
            raise Rejected("ADAPTER_FAILED", "The adapter did not record its required configuration transaction.")
        _record(run, journal, phase="encryption" if native else "build", transaction=transaction.relative_to(restored).as_posix())
        operation.step("building protected Godot native PCK" if native else "building Noop fixture")
        built = _take(adapter.build(BuildRequest(active), operation=operation), "ADAPTER_FAILED")
        profile = prepared.configuration.profile
        assets = _take(pack.classify(ClassificationRequest(project, built.generated_assets, profile.assets, plan.native_carrier),
                                     operation=operation), "PACK_INVALID")
        wanted = {(asset.file_id, asset.type, asset.relative_path, asset.rule_index, asset.source.size, asset.source.sha256)
                  for asset in plan.assets}
        chosen = {(asset.file_id, asset.type, asset.relative_path, asset.rule_index, asset.source.size, asset.source.sha256)
                  for asset in assets.entries if asset.classification == "high_value"}
        if chosen != wanted:
            raise Rejected("PLAN_STALE", "Actual resource classification differs from the approved plan.")
        if native and (built.native_carrier is None or built.native_carrier.identity != plan.native_carrier
                       or assets.native_carrier != plan.native_carrier):
            raise Rejected("PCK_EVIDENCE_MISMATCH", "The native carrier does not match the approved build and classification.")

        mapping = built.obfuscation.mapping if built.obfuscation else None
        with ExitStack() as leases:
            def hold(result):
                handle = _take(result, "KEY_UNAVAILABLE")
                leases.callback(lambda: _take(keys.release(handle), "KEY_UNAVAILABLE"))
                return handle

            def request(version, access):
                return KeyRequest(profile.keys.keyring_ref, version.key_id, version.purpose, access, version.version)

            asset_version, signer_version = plan.key_versions
            if not native:
                signer = hold(keys.acquire(request(signer_version, "build"), operation=operation))
                if _take(keys.public_key(signer_version, operation=operation), "KEY_UNAVAILABLE") != _PIN:
                    raise Rejected("SIGN_FAILED", "Noop signing version does not match the independent fixture trust pin.")

            def build_key(access):
                master = hold(keys.acquire(request(asset_version, access), operation=operation))
                project_key = hold(keys.derive(DeriveKeyRequest(master, "project", profile.project_id), operation=operation))
                return hold(keys.derive(DeriveKeyRequest(project_key, "build", profile.project_id, plan.build_id),
                                        operation=operation))

            encrypted = expected_pack = read_key = None
            if profile.assets.mode == "grgpack":
                expected_pack = PackIdentity(profile.project_id, plan.build_id, secrets.token_bytes(16))
                encryption_key = build_key("build")
                _record(run, journal, phase="encryption", pack_id=expected_pack.pack_id.hex())
                unsigned = _take(pack.encrypt(EncryptRequest(workspace, assets, profile.assets.grgpack, expected_pack,
                                                              encryption_key, signer_version), operation=operation), "PACK_ENCRYPT_FAILED")
                _record(run, journal, phase="pack-signature")
                encrypted = _take(pack.seal(SealPackRequest(workspace, unsigned, signer,
                                                           core.local_path(built.raw_root, noop.PACK)), operation=operation), "SIGN_FAILED")
                read_key = build_key("read")
            _record(run, journal, phase="after-build" if native else "staging")
            candidate = _take(adapter.after_build(FinishBuildRequest(active, built, encrypted, built.native_carrier),
                                                  operation=operation), "STAGE_FAILED")
            if candidate.root != workspace.candidate_root or candidate.build_id != plan.build_id:
                raise Rejected("PLAN_STALE", "Candidate escaped or changed its planned identity.")
            binding = native_inventory = None
            if native:
                from .godot.formal import GodotVerifier
                from .godot.release import release_binding, snapshot_distribution
                audit = workspace.evidence_root / "after-build.json"
                scan_ref = next(ref for ref in candidate.private_evidence if ref.path == "candidate-scan.json")
                scan = read_bounded(workspace.evidence_root / scan_ref.path, 32 * 1024)
                native_inventory, chunks = snapshot_distribution(candidate.root, operation=operation)
                files = {row["path"]: {"size": row["bytes"], "sha256": row["sha256"]} for row in native_inventory}
                if core.digest(scan) != scan_ref.sha256 or json.loads(scan)["files"] != files:
                    raise Rejected("PCK_EVIDENCE_MISMATCH", "The after_build distribution differs from the bound key residue scan.")
                core.write_json(audit, {"status": "VERIFIED", "observed_utc": core.utc_now(),
                                        "plan_sha256": workspace.plan_sha256, "carrier": asdict(plan.native_carrier),
                                        "files": native_inventory,
                                        "evidence": [asdict(item) for item in candidate.private_evidence],
                                        "mapping_sha256": mapping.private_file.sha256})
                binding = release_binding(plan, workspace.plan_sha256, signer_version, core.file_digest(audit), chunks)
                _record(run, journal, phase="release-signature")
                operation.step("signing the Godot P0 release manifest")
                signer = hold(keys.acquire(request(signer_version, "build"), operation=operation))
                if _take(keys.public_key(signer_version, operation=operation), "KEY_UNAVAILABLE") != self.godot.trust.get(signer_version):
                    raise Rejected("SIGN_FAILED", "Godot signing material differs from the independently trusted signing version.")
                verifier = GodotVerifier(self.godot, workspace, binding)
            else:
                _record(run, journal, phase="release-signature")
                operation.step("signing the Noop release manifest")
                verifier = NoopVerifier(workspace, profile, pack, self.backends, _TRUST, read_key)
            signed = self._sign_release(candidate, workspace, keys, signer, signer_version, operation,
                                        binding=binding, native_inventory=native_inventory)
            _record(run, journal, phase="verification", release_sha256=signed.manifest.sha256)
            artifact_request = ArtifactCheck(candidate, expected_pack, profile.assets.grgpack, signed, assets, mapping,
                                             plan.native_carrier)
            runtime_request = RuntimeCheck(candidate, signed, baseline_dir, baseline_ref, baseline_id,
                                           profile.verify, workspace.evidence_root, None)
            if native:
                operation.step("verifying the Godot P0 release")
                art, runtime = _take(verifier.verify_candidate(artifact_request, runtime_request, operation=operation), "VERIFY_FAILED")
            else:
                art = _take(verifier.verify_artifacts(artifact_request, operation=operation), "VERIFY_FAILED")
                runtime = _take(verifier.verify_runtime(replace(runtime_request, measurement_record=self._measurement(workspace)),
                                                        operation=operation), "VERIFY_FAILED")
            _record(run, journal, checks=[asdict(check) for report in (config, art, runtime) for check in report.checks])
            _checks((config, art, runtime), plan)

        if source_manifest(original.root, operation=operation) != prepared.source_manifest:
            raise Rejected("PLAN_STALE", "The original project changed before P0 could accept the candidate.")
        operation.check_cancel()
        if native:
            from .godot.release import verified_release
            _record(run, journal, phase="promotion")
            root = workspace.evidence_root
            names = ("after-build.json", "release-signature.json", "release-verification.json", "runtime-gate.json",
                     "runtime-spawn.json", "runtime.json", "runtime.log")
            promotion = {name: core.file_digest(core.local_path(root, name)) for name in names}
            destination = core.local_path(run, _CANDIDATE)
            if destination.exists():
                raise Rejected("OUTPUT_EXISTS", "The Godot local release destination is already occupied.")
            # The Windows image loader can retain the directory that hosted the
            # probe. Publish a freshly copied and reverified distribution.
            staged = core.local_path(run, "private/promotion-inputs")
            pins = {"plan_sha256": workspace.plan_sha256, "manifest_sha256": signed.manifest.sha256,
                    "build_id": plan.build_id, "sodium": self.godot.sodium, "trust": self.godot.trust,
                    "operation": operation, "expected_binding": binding}
            with verified_release(candidate.root, signed.manifest.path, signed.signature.path, hold_files=True,
                                  **pins) as (gate, _):
                staged.mkdir()
                for item in gate["files"]:
                    operation.check_cancel()
                    name = item["path"]
                    shutil.copyfile(core.local_path(candidate.root, name), core.local_path(staged, name))
            with verified_release(staged, signed.manifest.path, signed.signature.path, **pins) as (gate, _):
                operation.check_cancel()
                staged.rename(destination)
            receipt = root / "promotion.json"
            core.write_json(receipt, {"status": "PROMOTED", "promoted_utc": core.utc_now(),
                                       "plan_sha256": workspace.plan_sha256, "manifest_sha256": signed.manifest.sha256,
                                       "files": gate["files"], "evidence": promotion})
            _record(run, journal, promotion_evidence={**promotion, "promotion.json": core.file_digest(receipt)})
            operation.check_cancel()
        _record(run, journal, phase="accepted", status="ACCEPTED", original_unchanged=True)

    def _sign_release(self, candidate, workspace, keys, signer, version, operation, *, binding=None, native_inventory=None):
        manifest = core.local_path(workspace.evidence_root, "release.json")
        signature = core.local_path(workspace.evidence_root, "release.ed25519")
        if binding is None:
            created = integrity.create(candidate.root, candidate.build_id, manifest, operation=operation)
            manifest_pin = created["manifest_sha256"]
        else:
            from .godot.release import native_manifest
            snapshot = native_manifest(candidate.build_id, native_inventory, binding)
            manifest_pin = core.digest(snapshot)
            operation.check_cancel()
            with new_file(manifest) as output:
                output.write(snapshot)
        data = read_bounded(manifest, 64 * 1024**2)
        if core.digest(data) != manifest_pin:
            raise Rejected("VERIFY_FAILED", "Release Manifest changed before signing.")
        value = _take(keys.sign(SignRequest(signer, RELEASE_DOMAIN + data), operation=operation), "SIGN_FAILED")
        if type(value) is not bytes or len(value) != 64:
            raise Rejected("SIGN_FAILED", "Invalid detached Ed25519 signature.")
        with new_file(signature) as output:
            output.write(value)
        manifest_ref, signature_ref = file_ref(manifest), file_ref(signature)
        if (manifest_ref.sha256, signature_ref.sha256) != (manifest_pin, core.digest(value)):
            raise Rejected("VERIFY_FAILED", "Signed release evidence changed during publication.")
        if binding is not None:
            core.write_json(workspace.evidence_root / "release-signature.json",
                            {"status": "SIGNED", "signed_utc": core.utc_now(), "domain": RELEASE_DOMAIN[:-1].decode("ascii"),
                             "algorithm": "Ed25519", "plan_sha256": workspace.plan_sha256, "signer": asdict(version),
                             "manifest_sha256": manifest_ref.sha256, "signature_sha256": signature_ref.sha256})
        return SignedManifestRef(candidate.build_id, manifest_ref, signature_ref, version)

    def _measurement(self, workspace):
        path = core.local_path(workspace.evidence_root, "fixture-measurement.json")
        # Fixed, comparable samples exercise the existing threshold arithmetic for the fixture.
        with new_file(path) as output:
            output.write(canonical_json({"scope": "TEST-ONLY", "baseline_samples": [10, 10, 10],
                                         "candidate_samples": [10, 10, 10]}))
        return EvidenceRef(path.name, core.file_digest(path))

    def recover(self, run_id) -> Result[RunResult]:
        try:
            _, run = self._location(run_id)
            initial = _read(run)
            original = project_backup.safe_path(initial["source"])
            project_backup.disjoint(run, original)
            _eligible_lock(original)
            with writer():
                return self._resume(run, _read(run))
        except Rejected as error:
            return error.result("rollback")
        except Exception:
            return Result.failure("ROLLBACK_PENDING", "P0 could not verify the existing run receipt for recovery.", "rollback")

    def _resume(self, run, journal):
        if journal["status"] in _TERMINAL:
            return Result.success(_result(run, journal, self.backends, self.godot))
        return self._rollback_result(run, journal, journal["failure_code"] or "INTERRUPTED")

    def _rollback_result(self, run, journal, code):
        op = Operation()
        phase = journal.get("failed_phase", journal["phase"])
        unchanged = False
        try:
            _record(run, journal, status="ROLLBACK_PENDING", phase="rollback", failure_code=code, failed_phase=phase)
            source = project_backup.safe_path(journal["source"])
            project_backup.disjoint(run, source)
            unchanged = core.digest(source_manifest(source, operation=op)) == journal["source_manifest_sha256"]
            if not unchanged:
                raise GuardError("Original changed outside the P0 operation.")
            if journal["write_started"]:
                snapshot = _snapshot(run, journal)
                if journal.get("engine") == "godot":
                    candidate = core.local_path(run, _CANDIDATE)
                    if candidate.exists():
                        rejected = core.local_path(run, "rejected-candidate")
                        if rejected.exists():
                            raise GuardError("The native rejected candidate destination is occupied.")
                        candidate.rename(rejected)
                else:
                    self._rollback_stage(run, op)
                self._rollback_transaction(run, journal, op)
                name = journal["recovery_target"]
                path = core.local_path(run, name) if name is not None and re.fullmatch(r"recovered-[0-9a-f]{16}", name) else None
                reused = False
                if path is not None and path.exists():
                    try:
                        reused = _restored(run, journal, path, op)
                    except (GuardError, OSError):
                        pass  # Keep incomplete or unreadable previous targets.
                if not reused:
                    name = "recovered-" + secrets.token_hex(8)
                    path = core.local_path(run, name)
                    _record(run, journal, recovery_target=name)
                    receipt = project_backup.restore(snapshot, path, operation=op)
                    if receipt["status"] != "COMPLETE" or not _restored(run, journal, path, op):
                        raise GuardError("The new recovery copy did not match the original baseline.")
                if core.digest(source_manifest(source, operation=op)) != journal["source_manifest_sha256"]:
                    unchanged = False
                    raise GuardError("Original changed during recovery.")
                _record(run, journal, status="ROLLED_BACK", original_unchanged=True, recovered=name,
                        isolation="Failed workspace and any complete stage remain private.")
            else:
                _record(run, journal, status="ABORTED_NO_CHANGES", original_unchanged=True)
            return Result.success(_result(run, journal))
        except (Exception, KeyboardInterrupt):
            try:
                _record(run, journal, status="ROLLBACK_PENDING", original_unchanged=unchanged)
            except Exception:
                pass  # The last sealed receipt still identifies this interrupted run.
            return Result.success(RunResult(journal["run_id"], "ROLLBACK_PENDING", phase,
                                            journal["source_manifest_sha256"], unchanged, failure_code=code,
                                            isolation="Preserved the private run for a conflict-aware recovery retry."))

    def _rollback_stage(self, run, operation):
        symbols = core.local_path(run, _EVIDENCE + "/" + noop.STAGE_SYMBOLS)
        file = core.local_path(symbols, staging.JOURNAL)
        if not file.exists():
            return
        stage = load_journal(file, "stage")
        expected = (core.local_path(run, _BUILD + "/raw"), core.local_path(run, _CANDIDATE), symbols)
        if tuple(project_backup.safe_path(stage[name]) for name in ("build", "release", "symbols")) != expected:
            raise GuardError("P0 stage ownership no longer matches.")
        if stage["status"] in {"INCOMPLETE", "CLEANING"}:
            staging.cleanup_stage(file, operation=operation, expected_integrity=stage["integrity_sha256"])
        elif stage["status"] not in {"COMPLETE", "CLEANED"}:
            raise GuardError("Invalid P0 stage recovery status.")

    def _rollback_transaction(self, run, journal, operation):
        root = core.local_path(run, _COPY)
        project = core.Project(root, journal.get("engine", "noop"), journal.get("engine_version", noop.VERSION),
                               core.local_path(root, journal.get("descriptor", noop.DESCRIPTOR)))
        original = set(journal["prior_transactions"])
        matches = [path for path in transactions.manifests(project) if path.relative_to(root).as_posix() not in original]
        if not matches and journal["transaction"] is None:
            return  # _apply cannot mutate its targets before creating the transaction manifest.
        if len(matches) != 1 or (journal["transaction"] is not None and matches[0].relative_to(root).as_posix()
                                 != journal["transaction"]):
            raise GuardError("P0 transaction ownership is ambiguous.")
        file = matches[0]
        current = transactions.read_manifest(project, file)
        if project_backup.safe_path(current["root"]) != root or current["schema"] != 2:
            raise GuardError("The recorded transaction does not belong to this copy.")
        if current["status"] != "rolled_back":
            transactions.rollback(project, operation=operation, journal_path=file)
