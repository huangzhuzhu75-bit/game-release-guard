"""Godot policy and verification for the shared P0 lifecycle."""
from __future__ import annotations

import json
import os
import platform
from dataclasses import asdict, dataclass

from ... import core, project_backup
from ...advanced.common import read_bounded
from ...operations import Cancelled, GuardError
from .. import secret_gate
from .._io import Rejected, file_ref
from ..contracts import IKeyProvider, IProtectionVerifier
from ..models import Check, CheckReport, EvidenceRef, KeyRequest, PublicSigningKey, Result
from ..profile import compare_effective, validate_profile
from ._signing import KEY_ID, RING
from .adapter import M3_ARTIFACT_CHECKS, M3_CAPABILITIES, M3_SAFE_PRESET, GodotM1Adapter, NativePckExport
from .export import evidence_file
from .fork import Toolchain
from .release import checked_probe, verified_release, verify_and_probe
from .scan import IDENTIFIER


def require_host():
    if os.name != "nt" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise Rejected("NOT_VERIFIED", "Godot P0 execution is verified only on a Windows x64 host.")


@dataclass(frozen=True)
class GodotTrust:
    sodium: object
    public: PublicSigningKey

    @property
    def trust(self):
        return {self.public.version: self.public}


@dataclass(frozen=True)
class GodotRelease(GodotTrust):
    toolchain: Toolchain
    native: NativePckExport
    signer: IKeyProvider
    asset_provider: IKeyProvider | None = None

    def adapter(self, run, profile, git_executable):
        options = profile.build.options
        if self.native.directory_encrypted is not True:
            raise Rejected("PROFILE_INVALID", "Formal Godot releases must encrypt both the PCK directory and the files.")
        operational = validate_profile(profile, capabilities=M3_CAPABILITIES)
        if not operational.ok:
            issue = operational.error
            raise Rejected(issue.code, issue.message, field=issue.context.field)
        obfuscate, keys = profile.obfuscate, profile.keys
        preserve = tuple(item.selector for item in obfuscate.exclude)
        if (not obfuscate.enabled or obfuscate.baseline_mapping_ref is not None or not 1 <= obfuscate.seed <= 2**31 - 1
                or any(not IDENTIFIER.fullmatch(name) for name in (*preserve, *obfuscate.include))):
            raise Rejected("PROFILE_INVALID", "Godot Safe requires an explicit rename scope and literal exclusions.", field="/obfuscate")
        if (keys.provider, keys.keyring_ref, keys.project_key_ref, keys.signing_key_ref) != ("env", RING, self.native.version.key_id, KEY_ID):
            raise Rejected("PROFILE_INVALID", "GuardProfile key references do not match the authorized local leases.", field="/keys")
        if set(profile.verify.required_runtime_checks) - {"startup"}:
            raise Rejected("NOT_VERIFIED", "The Godot candidate has no trusted runner for another required runtime check.",
                           field="/verify/required_runtime_checks")
        try:
            probe = checked_probe(options["probe_scene"], options["probe_arguments"], options["probe_output"])
        except (ValueError, GuardError):
            raise Rejected("INVALID_PROBE", "Configure the exact main-scene and completion markers in GuardProfile.") from None
        return GodotM1Adapter(self.toolchain, run, probe, seed=obfuscate.seed, preserve=preserve, reviewed=options["reviewed"],
                              git_executable=git_executable, native=self.native, key_provider=self.asset_provider,
                              formal_profile=profile)

    def signing_request(self, version=None):
        return KeyRequest(RING, KEY_ID, "sign", "build", None if version is None else version.version)


class GodotVerifier(IProtectionVerifier):
    def __init__(self, release, workspace=None, binding=None):
        self.release = release
        self.workspace = workspace
        self.binding = binding

    def verify_configuration(self, request, *, operation):
        operation.check_cancel()
        compared = compare_effective(request)
        if not compared.ok:
            return compared
        return Result.success(CheckReport((Check("effective-profile", "configuration", "PASS", True,
                                                 "Both execution surfaces resolve to the same Godot Safe GuardProfile."),)))

    def _pins(self, signed):
        return {"plan_sha256": self.workspace.plan_sha256, "manifest_sha256": signed.manifest.sha256,
                "build_id": signed.build_id, "sodium": self.release.sodium, "trust": self.release.trust,
                "expected_binding": self.binding}

    def _artifact_checks(self, request, gate, operation):
        candidate, observed = request.candidate, request.candidate.native_carrier
        signed = request.signed_release_manifest
        evidence = self.workspace.evidence_root
        audit_path = core.local_path(evidence, "after-build.json")
        audit_raw = read_bounded(audit_path, 64 * 1024)
        audit = EvidenceRef(audit_path.name, core.digest(audit_raw))
        if (observed is None or observed.encryption != "encrypted_verified"
                or observed.identity != request.expected_native_carrier or signed.build_id != candidate.build_id
                or observed.identity != request.asset_plan.native_carrier
                or candidate.private_evidence != observed.artifact_evidence
                or signed.signature.size != 64 or gate["signature_sha256"] != signed.signature.sha256
                or gate["protection"]["signer"] != asdict(signed.signer)
                or audit.sha256 != self.binding["after_build_sha256"]):
            raise Rejected("PCK_EVIDENCE_MISMATCH", "The signed candidate differs from its after_build audit.")
        refs = tuple(evidence_file(core.local_path(evidence, item.path)) for item in candidate.private_evidence)
        if refs != candidate.private_evidence:
            raise Rejected("PCK_EVIDENCE_MISMATCH", "Godot build evidence changed.")
        mapping = request.private_map.private_file
        if (not mapping.path.is_relative_to(self.workspace.build_root.parent / "private" / "mappings")
                or candidate.root in mapping.path.parents or file_ref(mapping.path) != mapping):
            raise Rejected("PCK_EVIDENCE_MISMATCH", "The private source map differs from the audited map.")
        if gate["files"] != json.loads(audit_raw)["files"]:
            raise Rejected("PCK_EVIDENCE_MISMATCH", "The signed distribution differs from the complete audited inventory.")
        actual_pck = next((item for item in gate["files"] if item["path"] == observed.identity.relative_path), None)
        if actual_pck is None or (actual_pck["sha256"], actual_pck["bytes"]) != (observed.artifact.sha256, observed.artifact.size):
            raise Rejected("PCK_EVIDENCE_MISMATCH", "The signed PCK differs from the PCK inspected with the asset lease.")
        core.write_json(evidence / "release-verification.json", gate)
        scanned = secret_gate.scan(core.Project(candidate.root, "godot", self.binding["engine_version"],
                                                candidate.root / "trial.exe"), operation=operation, include_git=False)
        if not scanned.ok:
            issue = scanned.error
            raise Rejected(issue.code, issue.message, **{
                name: value for name, value in asdict(issue.context).items() if name != "phase" and value is not None
            })
        signature = evidence_file(evidence / "release-verification.json")
        return CheckReport((
            Check("after-build", "artifact", "PASS", True, "Rechecked the after_build audit and native evidence.", (audit, *refs)),
            Check("release-integrity", "artifact", "PASS", True, "Verified the formal P0 signature and all distribution bytes.", (signature,)),
            Check("protected-assets", "artifact", "PASS", True, "Bound the inspected native encrypted PCK to the signed distribution.", refs),
            Check("private-mapping", "artifact", "PASS", True, "Rechecked the private source map outside the distribution.", (audit,)),
            Check("secret-scan", "artifact", "PASS", True, "Scanned distribution text and checked the bound full asset-key residue report.", refs),
        ))

    def verify_artifacts(self, request, *, operation):
        try:
            candidate, signed = request.candidate, request.signed_release_manifest
            with verified_release(candidate.root, signed.manifest.path, signed.signature.path,
                                  operation=operation, **self._pins(signed)) as (gate, _):
                return Result.success(self._artifact_checks(request, gate, operation))
        except (Cancelled, KeyboardInterrupt):
            return Result.failure("CANCELLED", "Godot artifact verification cancelled.", "artifact")
        except Rejected as error:
            return error.result("artifact")
        except (GuardError, OSError, TypeError, ValueError, AttributeError):
            return Result.failure("VERIFY_FAILED", "Could not verify the P0 Godot candidate.", "artifact")

    def verify_runtime(self, request, *, operation):
        return self._verify_runtime(request, operation=operation)

    def verify_candidate(self, artifact, runtime, *, operation):
        """Verify artifacts and run the probe while the same distribution is held."""
        if (artifact.candidate != runtime.candidate or artifact.signed_release_manifest != runtime.candidate_manifest
                or runtime.evidence_root != self.workspace.evidence_root):
            return Result.failure("PCK_EVIDENCE_MISMATCH", "Artifact and runtime requests identify different Godot releases.", "artifact")
        report = None

        def check_artifacts(gate):
            nonlocal report
            report = self._artifact_checks(artifact, gate, operation)
            if ({check.id for check in report.checks if check.required and check.status == "PASS"} != set(M3_ARTIFACT_CHECKS)
                    or any(check.status == "FAIL" for check in report.checks)):
                raise Rejected("VERIFY_FAILED", "A required Godot artifact check did not pass.")

        result = self._verify_runtime(runtime, operation=operation, on_verified=check_artifacts)
        return Result.success((report, result.value)) if result.ok else result

    def _verify_runtime(self, request, *, operation, on_verified=None):
        try:
            require_host()
            signed, evidence = request.candidate_manifest, request.evidence_root
            project_backup.disjoint(request.candidate.root, evidence)
            verify_and_probe(request.candidate.root, signed.manifest.path, signed.signature.path, evidence=evidence,
                             operation=operation, on_verified=on_verified, **self._pins(signed))
            refs = tuple(evidence_file(evidence / name) for name in
                         ("runtime-gate.json", "runtime-spawn.json", "runtime.json", "runtime.log"))
            return Result.success(CheckReport((
                Check("startup", "runtime", "PASS", True, "The verified distribution reached the approved main scene.", refs),
                Check("godot-probe", "runtime", "PASS", True, "The actual process completed the ordered input and scene probes.", refs),
                Check("cold-start", "runtime", "NOT_VERIFIED", False, "A cold-cache baseline and comparable cold-cache samples are required."),
            )))
        except (Cancelled, KeyboardInterrupt):
            return Result.failure("CANCELLED", "Godot runtime verification cancelled.", "runtime")
        except Rejected as error:
            return error.result("runtime")
        except (GuardError, OSError, TypeError, ValueError, AttributeError):
            return Result.failure("VERIFY_FAILED", "Could not run the verified P0 Godot candidate.", "runtime")
