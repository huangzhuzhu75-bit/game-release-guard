"""Local Godot obfuscation and native export on a verified restoration."""
from __future__ import annotations

import json
import os
import platform
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path, PurePosixPath

from ... import core, project_backup, transactions
from ...advanced.common import read_bounded
from ...operations import Cancelled, GuardError, Operation, safe_error, writer
from .. import secret_gate
from .._io import Rejected, file_ref
from ..assets import classify_assets
from ..contracts import IBuildAdapter
from ..models import (
    AdapterCapabilities, AssetInput, AssetRule, AssetsPolicy, BuildOutput, BuildRequest, CandidateBuild, ClassificationRequest,
    DetectRequest, DetectedProject, EvidenceRef, FinishBuildRequest, KeyVersion, NativeCarrierEvidence, NativeCarrierIdentity,
    ObfuscationRequest, PlannedAsset, PlannedChange, PlanRequest, PrepareBuildRequest, PreparedBuild, ProtectionPlan, Result,
    RunWorkspace, SafePreset,
)
from ..planning import plan_digest, source_manifest
from ..profile import canonical_json, profile_document
from ._candidate import inspect_inventory, stage_and_scan
from ._pairing import require_pairing
from ._pipeline import GodotPckEncryptor, GodotTextObfuscator
from ._residue import require_no_key_residue
from .export import evidence_file, export_pack, host_path, launch_probe, require_probe, staged_changes, verify_export
from .fork import ADDON, ENGINE, ENGINE_PROFILES, FEATURE_TO_ENGINE, SUPPORTED_ENGINES
from .lease import asset_lease, key_version
from .pck import is_excluded_path, parse_exclude_filters, require_directory_flag
from .scan import IDENTIFIER, declared_symbols, scan_project
from .template import TARGET, template_binding, template_notices

VERSION = "0.1.0-m1"
CAPABILITIES = AdapterCapabilities(
    "godot", VERSION, {ver: ("windows-x86_64",) for ver in SUPPORTED_ENGINES}, {}, {}, ("before_build", "build"),
    asset_modes=("disabled",), native_carriers=("godot-pck",),
)
M2_VERSION = "0.2.1-m2"
M2_CAPABILITIES = replace(CAPABILITIES, adapter_version=M2_VERSION,
                          stages=("before_build", "build", "after_build"), asset_modes=("engine-native",))
M3_VERSION = "0.3.0-m3"
M3_PROFILE_TARGET = "windows-x64"
M3_ARTIFACT_CHECKS = ("after-build", "release-integrity", "protected-assets", "private-mapping", "secret-scan")
M3_REQUIRED = ("effective-profile", *M3_ARTIFACT_CHECKS, "startup", "godot-probe")
_VALUES = {"type": "array", "maxItems": 512, "uniqueItems": True,
           "items": {"type": "string", "minLength": 1, "maxLength": 512}}
_OPTIONS = {"reviewed": _VALUES, "probe_arguments": _VALUES,
            "probe_output": {**_VALUES, "minItems": 2}, "probe_scene": {"type": "string", "minLength": 1, "maxLength": 512}}
M3_CAPABILITIES = replace(M2_CAPABILITIES, adapter_version=M3_VERSION, strengths=("safe",),
                          targets={ver: (M3_PROFILE_TARGET,) for ver in SUPPORTED_ENGINES},
                          options_schema={"type": "object", "additionalProperties": False,
                                          "properties": _OPTIONS, "required": tuple(_OPTIONS)},
                          safe_values={"/strength": ("safe",), "/assets/mode": ("engine-native",),
                                       "/build/target": (M3_PROFILE_TARGET,)})
M3_SAFE_PRESET = SafePreset(M3_VERSION, {"/strength": "safe", "/assets/mode": "engine-native", "/build/target": M3_PROFILE_TARGET})
_CHECKS = ("source-and-backup", "gdmaim-text-export", "pck-content", "probe")
_PACKAGE = "trial.pck"
_NATIVE_EVIDENCE = ("pck-index.json", "template-pairing.json", "candidate-scan.json")


@dataclass(frozen=True)
class M1PlanRequest:
    detected: DetectedProject
    project_id: str
    build_id: str


@dataclass(frozen=True)
class NativePckExport:
    version: KeyVersion
    template_receipt: Path
    directory_encrypted: bool = True
    exclude_filters: str = ""

    def __post_init__(self):
        if (key_version(self.version.version) != self.version or type(self.directory_encrypted) is not bool
                or not isinstance(self.exclude_filters, str) or any(c in self.exclude_filters for c in '\0\r\n"')):
            raise ValueError("Invalid native PCK asset key version, directory scope or exclude filters.")

    @property
    def scope(self):
        return {"scheme": "godot-aes-256", "include": "*", "exclude": self.exclude_filters,
                "directory": self.directory_encrypted}


def _take(result):
    if not result.ok:
        issue = result.error
        raise Rejected(issue.code, issue.message, **{
            key: value for key, value in asdict(issue.context).items() if key != "phase" and value is not None
        })
    return result.value


def _fail(error, phase, *, native=False):
    if isinstance(error, Rejected):
        return error.result(phase)
    if isinstance(error, (Cancelled, KeyboardInterrupt)):
        return Result.failure("CANCELLED", "Godot operation cancelled." if native else "Godot M1 cancelled.", phase)
    return Result.failure("GODOT_M2_FAILED" if native else "GODOT_M1_FAILED", safe_error(error), phase)


def _planned(changes):
    return tuple(PlannedChange(change.path, change.purpose, change.before_sha256, core.digest(change.data))
                 for change in changes)


class GodotM1Adapter(IBuildAdapter):
    def __init__(self, toolchain, work_root, probe, *, seed=61204, preserve=(), reviewed=(), git_executable=None,
                 native=None, key_provider=None, formal_profile=None):
        if type(seed) is not int or not 1 <= seed <= 2**31 - 1:
            raise ValueError("M1 requires a positive fixed 31-bit seed.")
        if any(not isinstance(name, str) or not IDENTIFIER.fullmatch(name) for name in preserve):
            raise ValueError("Preserved names must be literal GDScript identifiers.")
        if any(not isinstance(item, str) or not item for item in reviewed):
            raise ValueError("Invalid review ID.")
        self.toolchain = toolchain
        self.root = project_backup.safe_path(work_root)
        self.probe = probe
        self.seed = seed
        self.preserve = tuple(sorted(set(preserve)))
        self.reviewed = tuple(sorted(set(reviewed)))
        self.git_executable = git_executable
        self.native = native
        self.key_provider = key_provider
        self.formal_profile = formal_profile
        self.encryptor = GodotPckEncryptor() if formal_profile is not None else None
        self.capabilities = M3_CAPABILITIES if self.encryptor else M2_CAPABILITIES if native else CAPABILITIES
        self.version = self.capabilities.adapter_version
        self._engine = ENGINE

    @property
    def copy_path(self):
        return core.local_path(self.root, "copy" if self.formal_profile else "staging")

    @property
    def candidate_path(self):
        return core.local_path(self.root, "pending" if self.formal_profile else "candidate")

    @property
    def mappings(self):
        return core.local_path(self.root, "private/mappings")

    def _toolchain_evidence(self, engine=None):
        resolved = engine or self._engine
        extra = {} if resolved == ENGINE else {"engine": resolved}
        if self.formal_profile:
            return self.toolchain.verify(custom_template=True, formal=True, **extra)
        return self.toolchain.verify(custom_template=True, **extra) if self.native else self.toolchain.verify(**extra)

    def _template_binding(self, engine=None):
        resolved = engine or self._engine
        receipt = project_backup.safe_path(self.native.template_receipt)
        binding = template_binding(self.toolchain.template, receipt, self.native.version, engine=resolved)
        template_notices(receipt.parent, engine=resolved)
        return binding

    def _candidate_sources(self, template, package, engine=None):
        resolved = engine or self._engine
        notices = template_notices(project_backup.safe_path(self.native.template_receipt).parent, engine=resolved)
        return {"trial.exe": template, _PACKAGE: package, **{notice.path.name: notice for notice in notices}}

    def detect(self, request, *, operation) -> Result[DetectedProject]:
        try:
            operation.check_cancel()
            root = project_backup.safe_path(request.path)
            descriptor = core.local_path(root, "project.godot")
            if request.engine_hint not in {None, "godot"} or not descriptor.is_file():
                raise Rejected("ADAPTER_UNAVAILABLE", "A Godot project.godot is required.")
            if request.tool_path is not None and project_backup.safe_path(request.tool_path) != project_backup.safe_path(self.toolchain.editor):
                raise Rejected("DEPENDENCY_MISMATCH", "Detected Godot editor must match the pinned toolchain.")
            source = descriptor.read_text(encoding="utf-8-sig")
            if not re.search(r"(?m)^\s*config_version\s*=\s*5\s*$", source):
                raise Rejected("UNSUPPORTED_PROJECT", "M1 requires a Godot project in config format 5.", path="project.godot")
            version = re.search(r'(?m)^\s*config/features\s*=\s*PackedStringArray\("(\d+\.\d+)"', source)
            if version:
                detected_engine = FEATURE_TO_ENGINE.get(version[1])
                if detected_engine is None:
                    raise Rejected("UNSUPPORTED_PROJECT", "M1 does not migrate project engine versions.", path="project.godot")
            else:
                detected_engine = ENGINE
            self._toolchain_evidence(detected_engine)
            self._engine = detected_engine
            return Result.success(DetectedProject(core.Project(root, "godot", detected_engine, descriptor), self.version, self.capabilities))
        except (Rejected, GuardError, OSError, ValueError, KeyboardInterrupt) as error:
            return _fail(error, "detect", native=self.native is not None)

    def _changes(self, project, whitelist, rename_symbols=None):
        return staged_changes(project, core.local_path(self.root, "build/" + _PACKAGE), self.mappings,
                              self.toolchain.template, self.seed, whitelist,
                              encryption=self.native.scope if self.native else None, rename_symbols=rename_symbols)

    def plan(self, request, *, operation) -> Result[ProtectionPlan]:
        formal = self.formal_profile is not None
        if (formal and not isinstance(request, PlanRequest)) or (not formal and not isinstance(request, M1PlanRequest)):
            return Result.failure("ADAPTER_UNAVAILABLE", "Use the local Godot M1 preview; formal profiles remain gated.", "plan")
        try:
            project = request.detected.project
            project_backup.disjoint(project.root, self.root)
            if request.detected.adapter_version != self.version or project.engine != "godot" or project.version not in SUPPORTED_ENGINES:
                raise Rejected("PLAN_STALE", "Godot M1 project or adapter identity changed.")
            self._engine = project.version
            if self.native:
                project_backup.disjoint(project.root, project_backup.safe_path(self.toolchain.template))
                project_backup.disjoint(project.root, project_backup.safe_path(self.native.template_receipt))
            for name in (ADDON, ".gdmaim", core.STATE):
                if core.local_path(project.root, name).exists():
                    raise Rejected("UNSUPPORTED_PROJECT", "Existing GDMaim or Guard state needs separate migration review.", path=name)
            source = source_manifest(project.root, operation=operation)
            if formal and (request.profile != self.formal_profile or core.digest(source) != request.source_manifest_sha256
                           or not self.native.directory_encrypted or request.key_versions[:1] != (self.native.version,)
                           or len(request.key_versions) != 2):
                raise Rejected("PLAN_STALE", "Godot P0 source, profile, carrier scope or key versions changed.")
            audit = secret_gate.scan(project, operation=operation, git_executable=self.git_executable)
            _take(audit)
            records = json.loads(source)["files"]
            scan = scan_project(project.root, (item["path"] for item in records), operation=operation)
            if not scan.scripts:
                raise Rejected("UNSUPPORTED_PROJECT", "M1 requires at least one standalone GDScript.")
            if set(self.reviewed) - set(scan.pending_review):
                raise Rejected("PLAN_STALE", "A supplied review ID does not identify a current scan finding.")
            whitelist = tuple(sorted(set(scan.whitelist) | set(self.preserve)))
            rename, denominator = None, 0
            if formal:
                eligible = declared_symbols(project.root, scan.scripts) - set(whitelist)
                denominator = len(eligible)
                rename = tuple(sorted(request.profile.obfuscate.include))
                if (not rename or not set(rename).issubset(eligible)
                        or 100 * len(rename) > denominator * request.profile.obfuscate.scope_pct):
                    raise Rejected("PROFILE_INVALID", "Godot rename selection exceeds the approved declared-symbol scope or includes a preserved name.",
                                   field="/obfuscate/include")
                scenes = {item.value for item in scan.findings if item.path == "project.godot" and item.detail == "run/main_scene"}
                if scenes != {request.profile.build.options["probe_scene"]}:
                    raise Rejected("INVALID_PROBE", "The startup probe must name the approved main scene.")
            changes = _planned(self._changes(project, whitelist, rename))
            configured = {change.path for change in changes}
            source_files = {
                item["path"]: item["sha256"] for item in records
                if item["path"] not in configured and all(not part.startswith(".")
                    for part in PurePosixPath(item["path"]).parts)
            }
            options = {
                "target": "windows-x86_64", "script_export_mode": "text", "encryption": "disabled", "seed": self.seed,
                "toolchain": self._toolchain_evidence(project.version), "scripts": scan.scripts, "resources": scan.resources,
                "source_files": source_files,
                "findings": [{**asdict(item), "review_id": item.review_id if item.review else None} for item in scan.findings],
                "whitelist": whitelist, "manual_preserve": self.preserve, "reviewed": self.reviewed,
                "unresolved": tuple(sorted(set(scan.pending_review) - set(self.reviewed))),
                "probe": asdict(self.probe),
            }
            versions, checks = (), _CHECKS
            if self.native:
                options.update(encryption="engine-native", pck=self.native.scope, template=self._template_binding(project.version))
                versions, checks = (self.native.version,), (*_CHECKS[:-1], "template-lease", "native-pck-scope",
                                                            "candidate-key-residue", "after-build")
            project_id = request.profile.project_id if formal else request.project_id
            carrier = NativeCarrierIdentity("godot-pck", "build", project_id, request.build_id, _PACKAGE)
            assets = ()
            profile_sha = core.digest(canonical_json(options))
            if formal:
                if options["unresolved"]:
                    raise Rejected("REVIEW_REQUIRED", "Review unresolved Godot references before approving a formal export.")
                options.update(rename_symbols=rename, scope_denominator=denominator, scope_pct=request.profile.obfuscate.scope_pct,
                               scene=request.profile.build.options["probe_scene"])
                profile_sha = core.digest(canonical_json(profile_document(request.profile)))
                versions, checks = request.key_versions, (*M3_REQUIRED, *sorted(set(request.profile.verify.required_runtime_checks) - set(M3_REQUIRED)))
                classified = _take(self.encryptor.classify(ClassificationRequest(
                    project, self._inputs(project.root, options), request.profile.assets, carrier), operation=operation))
                assets = tuple(PlannedAsset(item.file_id, item.type, item.relative_path, item.rule_index, item.source)
                               for item in classified.entries)
            if source_manifest(project.root, operation=operation) != source:
                raise Rejected("PLAN_STALE", "Godot source changed during planning.")
            return Result.success(ProtectionPlan(request.build_id, profile_sha, core.digest(source), self.version,
                                                  versions, changes, assets, options, checks, carrier))
        except (Rejected, GuardError, OSError, ValueError, KeyboardInterrupt) as error:
            return _fail(error, "plan", native=self.native is not None)

    def before_build(self, request, *, operation) -> Result[PreparedBuild]:
        workspace, plan = request.workspace, request.plan
        project = workspace.project
        try:
            if (plan.effective_options["unresolved"]
                    or plan.native_carrier is None
                    or plan.adapter_version != self.version
                    or project.root != self.copy_path
                    or workspace.build_root != core.local_path(self.root, "build")
                    or workspace.evidence_root != core.local_path(self.root, "evidence")
                    or core.digest(source_manifest(project.root, operation=operation)) != plan.source_manifest_sha256):
                raise Rejected("PLAN_STALE", "M1 requires a reviewed plan and the approved pristine restoration.")

            def planner():
                changes = self._changes(project, plan.effective_options["whitelist"], plan.effective_options.get("rename_symbols"))
                if _planned(changes) != plan.changes:
                    raise Rejected("PLAN_STALE", "Godot staging changes differ from the approved plan.")
                return changes

            journal = transactions.apply_restored(project, planner=planner, operation=operation, expected_plan=planner())
            if self.formal_profile:
                self.mappings.mkdir(parents=True)
            return Result.success(PreparedBuild(workspace, plan, journal))
        except (Rejected, GuardError, OSError, ValueError, KeyboardInterrupt) as error:
            return _fail(error, "before_build", native=self.native is not None)

    @staticmethod
    def _inputs(staging, options):
        return tuple(AssetInput("file-" + core.digest(name.encode("utf-8")), kind, name,
                                file_ref(core.local_path(staging, name)))
                     for kind, paths in (("script", options["scripts"]), ("resource", options["resources"])) for name in paths)

    def build(self, request, *, operation) -> Result[BuildOutput]:
        workspace, plan = request.prepared.workspace, request.prepared.plan
        try:
            options = plan.effective_options
            if plan.native_carrier is None or plan.native_carrier != NativeCarrierIdentity(
                    "godot-pck", "build", plan.native_carrier.project_id, plan.build_id, _PACKAGE):
                raise Rejected("PLAN_STALE", "Godot carrier identity changed.")
            if plan.adapter_version != self.version or self._toolchain_evidence(workspace.project.version) != options["toolchain"]:
                raise Rejected("PLAN_STALE", "Godot adapter or dependencies changed after approval.")
            self._engine = workspace.project.version
            for change in plan.changes:
                if core.file_digest(core.local_path(workspace.project.root, change.path)) != change.after_sha256:
                    raise Rejected("PLAN_STALE", "Staged Godot configuration changed.", path=change.path)
            staging = workspace.project.root
            def confirm_sources():
                for name, expected in options["source_files"].items():
                    operation.check_cancel()
                    if core.file_digest(core.local_path(staging, name)) != expected:
                        raise Rejected("PLAN_STALE", "A staged source input differs from the approved copy.", path=name)

            confirm_sources()
            inputs = self._inputs(staging, options)
            package = core.local_path(workspace.build_root, plan.native_carrier.relative_path)
            def build_and_verify(material=None):
                count, mapping = export_pack(self.toolchain, staging, package, self.mappings, workspace.evidence_root,
                                             operation, material=material, engine=workspace.project.version)
                confirm_sources()
                carrier, obfuscation = verify_export(workspace, plan, package, mapping, count,
                                                     material=material, operation=operation, engine=workspace.project.version)
                return BuildOutput(workspace.build_root, obfuscation, inputs, carrier.artifact_evidence, carrier)

            if not self.native:
                return Result.success(build_and_verify())
            if self.key_provider is None:
                raise Rejected("KEY_UNAVAILABLE", "The Godot M2 build requires a versioned asset lease.")
            self._require_native_plan(plan, workspace.project.version)
            template = file_ref(self.toolchain.template)
            if template.sha256 != options["template"]["template_sha256"]:
                raise Rejected("TEMPLATE_MISMATCH", "The Godot template changed before export.")
            with asset_lease(self.key_provider, self.native.version, operation) as material:
                require_no_key_residue(template.path, material, operation=operation, expected=template)
                require_pairing(template, self.native.version, material, workspace.evidence_root, operation=operation,
                                engine=workspace.project.version)
                if self.formal_profile:
                    profile = self.formal_profile
                    obfuscator = GodotTextObfuscator(self.toolchain, plan, self.encryptor, package, self.mappings, material)
                    obfuscated = _take(obfuscator.obfuscate(ObfuscationRequest(
                        workspace, tuple(item.source for item in inputs if item.type == "script"),
                        profile.obfuscate, profile.strength, None), operation=operation))
                    confirm_sources()
                    carrier = NativeCarrierEvidence(plan.native_carrier, obfuscated.outputs[0], "build",
                                                    "encrypted_verified", obfuscated.evidence)
                    built = BuildOutput(workspace.build_root, obfuscated, inputs, obfuscated.evidence, carrier)
                else:
                    built = build_and_verify(material)
                inputs_root = core.local_path(self.root, "private/candidate-inputs")
                sources = self._candidate_sources(template, built.native_carrier.artifact, workspace.project.version)
                stage_and_scan(inputs_root, sources, workspace.evidence_root / "candidate-scan.json",
                               self.native.version, workspace.plan_sha256, material, operation=operation,
                               include_base64=self.formal_profile is not None)
            evidence = tuple(evidence_file(core.local_path(workspace.evidence_root, name)) for name in _NATIVE_EVIDENCE)
            carrier = replace(built.native_carrier, artifact_evidence=evidence)
            return Result.success(replace(built, evidence=evidence, native_carrier=carrier))
        except (Rejected, GuardError, OSError, ValueError, KeyError, TypeError, KeyboardInterrupt) as error:
            return _fail(error, "build", native=self.native is not None)
    def _require_native_plan(self, plan, engine=None):
        options = plan.effective_options
        expected_keys = 2 if self.formal_profile else 1
        if (plan.adapter_version != self.version or len(plan.key_versions) != expected_keys
                or plan.key_versions[0] != self.native.version
                or options.get("pck") != self.native.scope or options.get("encryption") != "engine-native"
                or options.get("target") != TARGET or options.get("template") != self._template_binding(engine)):
            raise Rejected("PLAN_STALE", "The Godot native scope, key version or template differs from approval.")

    def after_build(self, request, *, operation):
        if not self.native:
            return Result.failure("NOT_VERIFIED", "Godot M1 ends at a local obfuscation trial.", "after_build")
        try:
            operation.check_cancel()
            workspace, plan = request.prepared.workspace, request.prepared.plan
            self._engine = workspace.project.version
            self._require_native_plan(plan, workspace.project.version)
            built, observed = request.built, request.native_carrier
            if (request.encrypted is not None or observed is None or observed != built.native_carrier
                    or observed.identity != plan.native_carrier or observed.identity.build_id != workspace.run_id
                    or observed.observed_stage != "build" or observed.encryption != "encrypted_verified"
                    or workspace.project.root != self.copy_path
                    or workspace.build_root != core.local_path(self.root, "build")
                    or workspace.evidence_root != core.local_path(self.root, "evidence")
                    or workspace.candidate_root != self.candidate_path
                    or built.raw_root != workspace.build_root or built.obfuscation is None
                    or built.obfuscation.outputs != (observed.artifact,)):
                raise Rejected("PCK_EVIDENCE_MISMATCH", "The Godot candidate does not carry the approved native build output.")
            package = core.local_path(workspace.build_root, plan.native_carrier.relative_path)
            paths = tuple(core.local_path(workspace.evidence_root, name) for name in _NATIVE_EVIDENCE)
            mapping = built.obfuscation.mapping.private_file
            if (not package.is_file() or not all(path.is_file() for path in paths) or not mapping.path.is_file()
                    or file_ref(package) != observed.artifact or tuple(workspace.build_root.iterdir()) != (package,)
                    or not mapping.path.is_relative_to(self.mappings) or file_ref(mapping.path) != mapping):
                raise Rejected("PCK_EVIDENCE_MISMATCH", "The Godot candidate PCK or private map differs from the build evidence.")
            payloads = tuple(read_bounded(path, bound) for path, bound in zip(paths, (64 * 1024**2, 32 * 1024, 32 * 1024)))
            evidence = tuple(EvidenceRef(path.name, core.digest(raw)) for path, raw in zip(paths, payloads))
            if evidence != observed.artifact_evidence or evidence != built.evidence:
                raise Rejected("PCK_EVIDENCE_MISMATCH", "The PCK inspection record differs from the build evidence.")
            flags = require_directory_flag(observed.artifact, self.native.directory_encrypted,
                                           engine=workspace.project.version)
            record, pairing, scan = map(json.loads, payloads)
            expected = {"schema": 1, "identity": asdict(plan.native_carrier), "sha256": observed.artifact.sha256,
                        "size": observed.artifact.size, "path": host_path(package), "mapping_sha256": mapping.sha256,
                        "plan_sha256": workspace.plan_sha256, "key_version": asdict(self.native.version),
                        "target": TARGET, "scope": self.native.scope, "template": plan.effective_options["template"],
                        "header_flags": flags, "encryption": "encrypted_verified", "private_entries": [],
                        "payload_checksums_verified": True}
            entries = record["entries"]
            excluded_patterns = parse_exclude_filters(self.native.scope.get("exclude", ""))
            expected_encrypted = sorted(entry["path"] for entry in entries
                                        if not is_excluded_path(entry["path"], excluded_patterns))
            expected_encrypted_set = set(expected_encrypted)
            if (any(record.get(name) != value for name, value in expected.items()) or not entries
                    or any(entry.get("encrypted") is not (entry["path"] in expected_encrypted_set) for entry in entries)
                    or record.get("encrypted_paths") != expected_encrypted):
                raise Rejected("PCK_EVIDENCE_MISMATCH", "PCK scope, key version, flags or template evidence did not match the build.")
            template = file_ref(self.toolchain.template)
            version = asdict(self.native.version)
            if (template.sha256 != expected["template"]["template_sha256"] or pairing != {
                    "template_sha256": template.sha256, "key_version": version, "exit_code": 0,
                    "challenge_observed": True, "mount_error_observed": False, "private_desktop": True,
                    "acknowledged_alerts": 0}):
                raise Rejected("PCK_EVIDENCE_MISMATCH", "The Godot candidate has no matching template pairing proof.")
            sources = self._candidate_sources(template, observed.artifact, workspace.project.version)
            directory = core.local_path(self.root, "private/candidate-inputs")
            entries = inspect_inventory(directory, sources, operation=operation)
            zero = {"raw": 0, "hex_lower": 0, "hex_upper": 0}
            if self.formal_profile:
                zero["base64"] = 0
            if scan != {"schema": 1, "key_version": version, "plan_sha256": workspace.plan_sha256, "files": entries,
                        "residue": {name: zero for name in entries}}:
                raise Rejected("PCK_EVIDENCE_MISMATCH", "The Godot candidate has no matching complete key residue scan.")
            if workspace.candidate_root.exists():
                raise Rejected("PCK_EVIDENCE_MISMATCH", "The Godot candidate destination already exists.")
            operation.check_cancel()
            directory.rename(workspace.candidate_root)
            return Result.success(CandidateBuild(workspace.candidate_root, plan.build_id, evidence, observed))
        except (Rejected, GuardError, OSError, ValueError, AttributeError, KeyError, TypeError, KeyboardInterrupt) as error:
            return _fail(error, "after_build", native=True)

    def preview(self, path, project_id, build_id, *, operation=None):
        op = operation or Operation()
        detected = _take(self.detect(DetectRequest(path, "godot"), operation=op))
        plan = _take(self.plan(M1PlanRequest(detected, project_id, build_id), operation=op))
        return detected, plan, plan_digest(detected, plan, self.root)

    def execute(self, path, project_id, build_id, approved_plan_sha256, *, operation=None):
        if os.name != "nt" or platform.machine().lower() not in {"amd64", "x86_64"}:
            raise Rejected("NOT_VERIFIED", "Godot M1 execution is verified only on a Windows x64 host.")
        op = operation or Operation()
        detected, plan, digest = self.preview(path, project_id, build_id, operation=op)
        if approved_plan_sha256 != digest:
            raise Rejected("PLAN_STALE", "Execution requires the current Godot M1 plan SHA-256.")
        if plan.effective_options["unresolved"]:
            raise Rejected("REVIEW_REQUIRED", "Review all unresolved scan locations before exporting.")
        original = detected.project
        with writer():
            self.root.mkdir(parents=True, exist_ok=False)
            return self._execute(original, plan, digest, op)

    def _execute(self, original, plan, digest, operation):
        snapshot = workspace = transaction = None
        run = {"schema": 1, "status": "FAILED", "plan_sha256": digest,
               "source_manifest_sha256": plan.source_manifest_sha256, "carrier": asdict(plan.native_carrier)}

        def unchanged(root):
            return core.digest(source_manifest(root)) == plan.source_manifest_sha256

        def require_preserved(artifact):
            if (file_ref(artifact.path) != artifact or not unchanged(original.root)
                    or project_backup.verify(snapshot)["status"] != "VERIFIED"):
                raise Rejected("PLAN_STALE", "Godot original, backup or artifact changed before verification.")

        try:
            backup = project_backup.create(original, core.local_path(self.root, "backup"), operation=operation)
            if backup["status"] != "COMPLETE":
                raise Rejected("BACKUP_FAILED", "Godot could not complete the source backup.")
            snapshot = project_backup.safe_path(backup["backup_path"])
            run["backup"] = host_path(snapshot)
            if project_backup.verify(snapshot, operation=operation)["status"] != "VERIFIED":
                raise Rejected("BACKUP_FAILED", "Godot source backup did not verify.")
            staging = core.local_path(self.root, "staging")
            receipt = project_backup.restore(snapshot, staging, operation=operation)
            if receipt["status"] != "COMPLETE" or not unchanged(staging):
                raise Rejected("BACKUP_FAILED", "Godot staging differs from the approved source.")
            project = replace(original, root=staging, descriptor=core.local_path(staging, "project.godot"))
            workspace = RunWorkspace(plan.build_id, project, core.local_path(self.root, "build"),
                                     core.local_path(self.root, "evidence"), core.local_path(self.root, "candidate"), digest)
            for directory in (workspace.build_root, workspace.evidence_root, self.mappings):
                directory.mkdir(parents=True)
            core.write_json(workspace.evidence_root / "plan.json", asdict(plan))
            active = _take(self.before_build(PrepareBuildRequest(workspace, plan), operation=operation))
            transaction = active.transaction_journal
            built = _take(self.build(BuildRequest(active), operation=operation))
            carrier = built.native_carrier
            rules = tuple(AssetRule(pattern, "high_value", kind) for pattern, kind in sorted({
                ("*" + PurePosixPath(asset.relative_path).suffix, asset.type) for asset in built.generated_assets
            })) if self.native else ()
            policy = AssetsPolicy("engine-native" if self.native else "disabled", rules)
            assets = classify_assets(ClassificationRequest(project, built.generated_assets, policy, plan.native_carrier),
                                     operation=operation)
            if carrier.identity != assets.native_carrier:
                raise Rejected("PLAN_STALE", "Godot classification and artifact do not share the approved carrier.")
            if self.native:
                if any(asset.classification != "high_value" for asset in assets.entries):
                    raise Rejected("PCK_SCOPE_MISMATCH", "Native PCK source assets differ from the approved coverage.")
                require_preserved(carrier.artifact)
                candidate = _take(self.after_build(FinishBuildRequest(active, built, None, carrier), operation=operation))
                evidence = candidate.private_evidence
                state = "ENCRYPTION_VERIFIED" if self.native.directory_encrypted else "ENCRYPTION_DIAGNOSTIC_VERIFIED"
                run.update(key_version=asdict(self.native.version), template=plan.effective_options["template"],
                           scope=self.native.scope, after_build="VERIFIED", classified_source_assets=len(assets.entries),
                           candidate_root=host_path(candidate.root))
            else:
                if carrier.encryption != "plaintext":
                    raise Rejected("PLAN_STALE", "M1 requires the approved plaintext carrier.")
                status, log = launch_probe(self.toolchain, carrier.artifact.path, self.probe, workspace.evidence_root)
                require_probe(status, log, self.probe, banner=ENGINE_PROFILES[original.version]["banner"])
                evidence = (*built.evidence, evidence_file(workspace.evidence_root / "runtime.log"))
                state = "OBFUSCATION_VERIFIED"
                require_preserved(carrier.artifact)
            run.update(status=state, encryption=carrier.encryption,
                       path=host_path(carrier.artifact.path), sha256=carrier.artifact.sha256,
                       mapping_sha256=built.obfuscation.mapping.private_file.sha256,
                       evidence=[asdict(item) for item in evidence])
            return run
        except (Rejected, GuardError, OSError, ValueError, KeyboardInterrupt) as error:
            run["error"] = asdict(_fail(error, "execute", native=self.native is not None).error)
            if workspace is not None:
                try:
                    paths = [transaction] if transaction else transactions.pending(workspace.project)
                    for journal in paths:
                        transactions.rollback(workspace.project, journal_path=journal)
                    run["configuration_rollback"] = "COMPLETE" if paths else "NO_CHANGES"
                except (GuardError, OSError, ValueError):
                    run["configuration_rollback"] = "REVIEW"
            if snapshot is not None:
                try:
                    recovery = core.local_path(self.root, "recovered")
                    restored = project_backup.restore(snapshot, recovery)
                    if restored["status"] == "COMPLETE" and unchanged(recovery):
                        run["recovered"] = host_path(recovery)
                except (GuardError, OSError, ValueError):
                    run["recovery"] = "REVIEW"
            raise
        finally:
            core.write_json(core.local_path(self.root, "run.json"), run)
