"""Synthetic TEST-ONLY adapter for the P0 lifecycle."""
from __future__ import annotations

import json
import re
import shutil
from types import MappingProxyType

from .. import core, project_backup, staging, transactions
from ..advanced import integrity
from ..advanced.common import read_bounded
from ..operations import Cancelled, GuardError
from ._io import Rejected, file_ref, new_file
from .contracts import IBuildAdapter, IObfuscator
from .models import (
    AdapterCapabilities, AssetInput, BuildOutput, CandidateBuild, ClassificationRequest, DetectedProject, EvidenceRef,
    ObfuscationOutput, ObfuscationRequest, PlannedAsset, PlannedChange, PreparedBuild, ProtectionPlan, Result,
    SafePreset, SymbolMapping,
)
from .profile import canonical_json, profile_document

VERSION = "1.0.0"
DESCRIPTOR = "grg-noop.json"
SYMBOLS = "fixture-symbols.json"
BASELINE = "FixtureBuild"
PLAYER = "fixture-player.bin"
PROGRAM = "fixture-program.json"
PACK = "fixture-assets.grgpack"
STAGE_SYMBOLS = "stage-symbols"
MAPPING = "fixture-mapping.json"
ENTRY = "Fixture::Keep"
STAGES = ("before_build", "build", "after_build")
CONFIG_CHECK = "effective-profile"
ARTIFACT_CHECKS = ("release-integrity", "private-mapping", "secret-scan")
RUNTIME_CHECKS = ("lifecycle_smoke", "build-size", "cold-start")
CAPABILITIES = AdapterCapabilities(
    "noop", VERSION, MappingProxyType({VERSION: ("fixture",)}),
    MappingProxyType({"type": "object", "additionalProperties": False}),
    MappingProxyType({"/strength": ("safe", "standard", "strict"), "/build/target": ("fixture",)}),
    STAGES, asset_modes=("grgpack", "disabled"),
)
SAFE_PRESET = SafePreset(VERSION, MappingProxyType({"/strength": "safe", "/build/target": "fixture"}))
ASSETS = (("asset-a", "blob", "Assets/Guarded/selected.bin"), ("asset-public", "blob", "Assets/Public/shared.bin"))
_SYMBOL = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}::[A-Za-z_][A-Za-z0-9_]{0,63}")
_WRITES = (("Config/fixture-one.txt", b"noop: fixture-one protected\n"),
           ("Config/fixture-two.txt", b"noop: fixture-two protected\n"))


def _failure(error, phase):
    if isinstance(error, Rejected):
        return error.result(phase)
    if isinstance(error, Cancelled):
        return Result.failure("CANCELLED", "The Noop operation was cancelled.", phase)
    return Result.failure("ADAPTER_FAILED", "The synthetic Noop operation could not complete.", phase)


def _write(path, data):
    with new_file(path) as output:
        output.write(canonical_json(data))
    return file_ref(path)


def symbols(path):
    names = json.loads(read_bounded(path, 64 * 1024))
    if (not isinstance(names, list) or not names or len(names) > 1000
            or any(not isinstance(name, str) or not _SYMBOL.fullmatch(name) for name in names)
            or len(set(names)) != len(names) or ENTRY not in names):
        raise GuardError("Invalid Noop fixture symbol table.")
    return names


def _renames(names, policy):
    preserved = {ENTRY, *(entry.selector for entry in policy.exclude)}
    eligible = set(names) - preserved
    selected = set(policy.include) & eligible if policy.enabled else set()
    if len(selected) > len(eligible) * policy.scope_pct // 100:
        raise Rejected("PROFILE_INVALID", "Noop symbol selection exceeds the approved scope.", field="/obfuscate/scope_pct")
    return dict((name, name.partition("::")[0] + "::grg_" + core.digest(canonical_json([policy.seed, name]))[:24])
                for name in sorted(selected)), len(eligible)


def _changes(project):
    result = []
    for name, contents in _WRITES:
        target = core.local_path(project.root, name)
        if not target.is_file():
            raise GuardError("Expected existing Noop project configuration.")
        result.append(core.Change(name, contents, "Noop fixture configuration", core.file_digest(target)))
    return result


def _public_changes(changes):
    return tuple(PlannedChange(change.path, change.purpose, change.before_sha256, core.digest(change.data)) for change in changes)


def _assets(project):
    return tuple(AssetInput(identifier, kind, name, file_ref(core.local_path(project.root, name)))
                 for identifier, kind, name in ASSETS)


class NoopObfuscator(IObfuscator):
    def obfuscate(self, request: ObfuscationRequest, *, operation) -> Result[ObfuscationOutput]:
        try:
            operation.check_cancel()
            workspace = request.workspace
            root = project_backup.safe_path(workspace.project.root)
            private, evidence = (project_backup.safe_path(path) for path in (workspace.build_root, workspace.evidence_root))
            project_backup.disjoint(root, private)
            project_backup.disjoint(root, evidence)
            project_backup.disjoint(private, evidence)
            source = core.local_path(root, SYMBOLS)
            if request.baseline_map is not None or request.inputs != (file_ref(source),):
                raise Rejected("PLAN_STALE", "Noop symbol input does not match the planned fixture.")
            names = symbols(source)
            renames, _ = _renames(names, request.policy)
            emitted = [renames.get(name, name) for name in names]
            if len(set(emitted)) != len(names):
                raise GuardError("Noop symbol output has a collision.")
            rows = [{"module": name.partition("::")[0], "kind": "fixture", "original_id": name, "obfuscated_id": replaced}
                    for name, replaced in renames.items()]
            mapping = _write(core.local_path(evidence, MAPPING), {"schema": 1, "entries": rows})
            result = _write(core.local_path(private, "raw/" + PROGRAM),
                            {"schema": 1, "entry": ENTRY, "opcode": "read-fixture-player", "symbols": emitted})
            return Result.success(ObfuscationOutput((result,), SymbolMapping(
                "grg-noop-symbols-v1", mapping, VERSION, request.inputs[0].sha256,
                core.digest(canonical_json(request.policy)), len(rows)), (EvidenceRef(mapping.path.name, mapping.sha256),)))
        except Exception as error:
            return _failure(error, "obfuscation")


class NoopAdapter(IBuildAdapter):
    def __init__(self, profile, classifier, obfuscator=None):
        self.profile = profile
        self.classifier = classifier
        self.obfuscator = obfuscator if obfuscator is not None else NoopObfuscator()

    def detect(self, request, *, operation) -> Result[DetectedProject]:
        try:
            operation.check_cancel()
            root = project_backup.safe_path(request.path)
            marker = core.local_path(root, DESCRIPTOR)
            if (request.engine_hint not in {None, "noop"} or request.tool_path is not None
                    or not marker.is_file() or json.loads(read_bounded(marker, 1024)) !=
                    {"engine": "noop", "version": VERSION, "purpose": "TEST-ONLY"}):
                raise Rejected("ADAPTER_UNAVAILABLE", "P0 only executes the explicit TEST-ONLY Noop fixture.")
            project_backup.restored_roots(root)
            return Result.success(DetectedProject(core.Project(root, "noop", VERSION, marker), VERSION, CAPABILITIES))
        except Exception as error:
            return _failure(error, "audit")

    def plan(self, request, *, operation) -> Result[ProtectionPlan]:
        try:
            project, profile = request.detected.project, request.profile
            if profile.obfuscate.baseline_mapping_ref is not None:
                raise Rejected("ADAPTER_UNAVAILABLE", "Noop has no inherited mapping.", field="/obfuscate/baseline_mapping_ref")
            if request.detected.adapter_version != VERSION or profile != self.profile:
                raise Rejected("PLAN_STALE", "Noop profile or adapter version changed.")
            classified = self.classifier.classify(ClassificationRequest(project, _assets(project), profile.assets), operation=operation)
            if not classified.ok:
                return classified
            selected = tuple(PlannedAsset(asset.file_id, asset.type, asset.relative_path, asset.rule_index, asset.source)
                             for asset in classified.value.entries if asset.classification == "high_value")
            renames, denominator = _renames(symbols(core.local_path(project.root, SYMBOLS)), profile.obfuscate)
            baseline = core.local_path(project.root, BASELINE)
            if not core.local_path(baseline, PLAYER).is_file() or not core.local_path(baseline, PROGRAM).is_file():
                raise GuardError("Missing baseline Noop fixture build.")
            asset_check = "protected-assets" if profile.assets.mode == "grgpack" else "ordinary-assets"
            checks = (CONFIG_CHECK, *ARTIFACT_CHECKS, asset_check, *RUNTIME_CHECKS)
            plan = ProtectionPlan(
                integrity.build_id(request.build_id), core.digest(canonical_json(profile_document(profile))),
                request.source_manifest_sha256, VERSION, request.key_versions, _public_changes(_changes(project)), selected,
                MappingProxyType({"scope_denominator": denominator, "rename_count": len(renames),
                                  "target": profile.build.target}), checks)
            return Result.success(plan)
        except Exception as error:
            return _failure(error, "plan")

    def before_build(self, request, *, operation) -> Result[PreparedBuild]:
        try:
            project = request.workspace.project

            def planner():
                changes = _changes(project)
                if _public_changes(changes) != request.plan.changes:
                    raise Rejected("PLAN_STALE", "Noop configuration changed after the plan approved it.")
                return changes

            journal = transactions.apply_restored(project, planner=planner, operation=operation, expected_plan=planner())
            return Result.success(PreparedBuild(request.workspace, request.plan, journal))
        except Exception as error:
            return _failure(error, "hardening")

    def build(self, request, *, operation) -> Result[BuildOutput]:
        try:
            workspace = request.prepared.workspace
            project = workspace.project
            raw = core.local_path(workspace.build_root, "raw")
            raw.mkdir()
            obfuscated = self.obfuscator.obfuscate(
                ObfuscationRequest(workspace, (file_ref(core.local_path(project.root, SYMBOLS)),),
                                   self.profile.obfuscate, self.profile.strength, None), operation=operation)
            if not obfuscated.ok:
                return obfuscated
            shutil.copyfile(core.local_path(project.root, BASELINE + "/" + PLAYER), core.local_path(raw, PLAYER))
            return Result.success(BuildOutput(raw, obfuscated.value, _assets(project), obfuscated.value.evidence))
        except Exception as error:
            return _failure(error, "build")

    def after_build(self, request, *, operation) -> Result[CandidateBuild]:
        try:
            workspace, built = request.prepared.workspace, request.built
            raw = core.local_path(workspace.build_root, "raw")
            if project_backup.safe_path(built.raw_root) != raw:
                raise Rejected("PLAN_STALE", "Noop build output moved outside the planned workspace.")
            classified = self.classifier.classify(ClassificationRequest(workspace.project, built.generated_assets,
                                                                        self.profile.assets), operation=operation)
            if not classified.ok:
                return classified
            for asset in classified.value.entries:
                operation.check_cancel()
                if self.profile.assets.mode == "disabled" or asset.classification == "ordinary":
                    target = core.local_path(raw, asset.relative_path)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(asset.source.path, target)
                    if core.file_digest(target) != asset.source.sha256:
                        raise Rejected("PLAN_STALE", "A copied fixture asset changed.")
            if self.profile.assets.mode == "grgpack":
                if request.encrypted is None or request.encrypted.pack.path != core.local_path(raw, PACK):
                    raise Rejected("PACK_INVALID", "Noop requires the sealed pack in its build directory.")
            staged = staging.stage_release(raw, workspace.candidate_root, core.local_path(workspace.evidence_root, STAGE_SYMBOLS),
                                           operation=operation)
            if staged["status"] != "COMPLETE":
                raise Rejected("STAGE_FAILED", "Noop staging did not complete.")
            return Result.success(CandidateBuild(workspace.candidate_root, request.prepared.plan.build_id, built.evidence))
        except Exception as error:
            return _failure(error, "staging")
