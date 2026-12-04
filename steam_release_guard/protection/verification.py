"""Three P0 verification layers over existing integrity and acceptance checks."""
from __future__ import annotations

import json
from dataclasses import asdict

from .. import core, project_backup
from ..advanced import acceptance, integrity
from ..advanced.common import read_bounded
from ..operations import Cancelled, GuardError
from . import noop, secret_gate
from ._io import file_ref
from .contracts import IProtectionVerifier
from .grgpack import RELEASE_DOMAIN
from .models import Check, CheckReport, DecryptRequest, EvidenceRef, Result
from .profile import canonical_json, compare_effective


def _evidence(root, item):
    return EvidenceRef(item.path.relative_to(root).as_posix(), item.sha256)


def _pinned_bytes(item, root, limit):
    path = project_backup.safe_path(item.path)
    if not path.is_relative_to(root):
        raise GuardError("Evidence is outside its registered root.")
    data = read_bounded(path, limit)
    if (len(data), core.digest(data)) != (item.size, item.sha256):
        raise GuardError("Evidence no longer matches its pinned file reference.")
    return data


def fixture_smoke(root):
    program = json.loads(read_bounded(core.local_path(root, noop.PROGRAM), 64 * 1024))
    if (not isinstance(program, dict) or set(program) != {"schema", "entry", "opcode", "symbols"}
            or type(program["schema"]) is not int or program["schema"] != 1
            or program["entry"] != noop.ENTRY or program["opcode"] != "read-fixture-player"
            or not isinstance(program["symbols"], list) or noop.ENTRY not in program["symbols"]):
        return False
    # The fixture opcode resolves its preserved entry point to this local data read.
    with core.local_path(root, noop.PLAYER).open("rb") as player:
        return player.read(len(b"GRG NOOP READY\n")) == b"GRG NOOP READY\n"


class NoopVerifier(IProtectionVerifier):
    def __init__(self, workspace, profile, pack, native, trust, read_key):
        self.workspace = workspace
        self.profile = profile
        self.pack = pack
        self.native = native
        self.trust = trust
        self.read_key = read_key

    def verify_configuration(self, request, *, operation) -> Result[CheckReport]:
        try:
            operation.check_cancel()
            result = compare_effective(request)
            if not result.ok:
                return result
            return Result.success(CheckReport((Check(noop.CONFIG_CHECK, "configuration", "PASS", True,
                                                     "Validated equivalent effective Skill and plugin settings."),)))
        except Cancelled:
            return Result.failure("CANCELLED", "Configuration verification cancelled.", "configuration")
        except Exception:
            return Result.failure("VERIFY_FAILED", "Could not verify the effective configuration.", "configuration")

    def _mapping_pass(self, request):
        mapping = request.private_map
        if mapping is None:
            return False
        actual = json.loads(_pinned_bytes(mapping.private_file, self.workspace.evidence_root, 512 * 1024))
        if set(actual) != {"schema", "entries"} or type(actual["schema"]) is not int or actual["schema"] != 1:
            return False
        source = core.local_path(self.workspace.project.root, noop.SYMBOLS)
        names = noop.symbols(source)
        expected, _ = noop._renames(names, self.profile.obfuscate)
        rows = [{"module": name.partition("::")[0], "kind": "fixture", "original_id": name, "obfuscated_id": renamed}
                for name, renamed in expected.items()]
        program = json.loads(read_bounded(core.local_path(request.candidate.root, noop.PROGRAM), 64 * 1024))
        return (actual["entries"] == rows and len(rows) == mapping.renamed_count
                and mapping.input_sha256 == core.file_digest(source)
                and mapping.policy_sha256 == core.digest(canonical_json(self.profile.obfuscate))
                and program["symbols"] == [expected.get(name, name) for name in names])

    def _assets_pass(self, request, files, operation):
        candidate = request.candidate
        for asset in request.asset_plan.entries:
            if asset.classification == "ordinary" or request.expected_pack is None:
                installed = files.get(asset.relative_path)
                if installed is None or installed["sha256"] != asset.source.sha256:
                    return "FAIL"
        pack_path = core.local_path(candidate.root, noop.PACK)
        if request.expected_pack is None:
            return "FAIL" if pack_path.exists() else "PASS"
        protected = {item.file_id: item for item in request.asset_plan.entries if item.classification == "high_value"}
        if not protected or not pack_path.is_file() or request.pack_policy is None:
            return "FAIL"
        pack = file_ref(pack_path)
        plain_hashes = {asset.source.sha256 for asset in protected.values()}
        if any(item["sha256"] in plain_hashes for item in files.values()):
            return "FAIL"
        probes = (DecryptRequest(pack, request.expected_pack, request.pack_policy, asset.file_id, asset.type,
                                 self.read_key, self.trust, None) for asset in protected.values())
        first = next(iter(protected.values()))
        first_request = DecryptRequest(pack, request.expected_pack, request.pack_policy, first.file_id, first.type,
                                       self.read_key, self.trust, None)
        with pack_path.open("rb") as source:
            manifest = self.pack._read_manifest(source, first_request)
        if {entry.file_id for entry in manifest.entries} != set(protected):
            return "FAIL"
        for probe in probes:
            result = self.pack.decrypt(probe, operation=operation)
            if not result.ok:
                if result.error.code == "CANCELLED":
                    raise Cancelled("Resource probe cancelled.")
                return "NOT_VERIFIED" if result.error.code == "NOT_VERIFIED" else "FAIL"
            source = protected[probe.file_id].source
            if (result.value.plain_size, result.value.plain_sha256) != (source.size, source.sha256):
                return "FAIL"
        return "PASS"

    def verify_artifacts(self, request, *, operation) -> Result[CheckReport]:
        try:
            candidate = request.candidate
            root = self.workspace.evidence_root
            signed = request.signed_release_manifest
            manifest_raw = _pinned_bytes(signed.manifest, root, 64 * 1024**2)
            signature = _pinned_bytes(signed.signature, root, 64)
            public = self.trust.get(signed.signer)
            release_check = integrity.verify(candidate.root, signed.manifest.path, signed.build_id,
                                             signed.manifest.sha256, operation=operation)
            release_pass = (signed.build_id == candidate.build_id and public is not None
                            and self.native.sodium.verify(public.public_key, RELEASE_DOMAIN + manifest_raw, signature)
                            and release_check["status"] == "INTEGRITY_MATCH")
            pinned = integrity.load_pinned(signed.manifest.path, signed.manifest.sha256, signed.build_id)
            files = {item["path"]: item for item in pinned["files"]}
            manifest_refs = (_evidence(root, signed.manifest), _evidence(root, signed.signature))
            expected = {noop.PROGRAM, noop.PLAYER, ".srg-stage.json"}
            expected |= {item.relative_path for item in request.asset_plan.entries
                         if item.classification == "ordinary" or request.expected_pack is None}
            if request.expected_pack is not None:
                expected.add(noop.PACK)
            player_source = core.local_path(self.workspace.project.root, noop.BASELINE + "/" + noop.PLAYER)
            mapping_ok = (set(files) == expected and self._mapping_pass(request)
                          and files[noop.PLAYER]["sha256"] == core.file_digest(player_source))
            secret_check = secret_gate.scan(core.Project(candidate.root, "noop", noop.VERSION, candidate.root / noop.PROGRAM),
                                            operation=operation, include_git=False)
            if not secret_check.ok and secret_check.error.code == "CANCELLED":
                raise Cancelled("Secret verification cancelled.")
            secret_status = ("PASS" if secret_check.ok else
                             "FAIL" if secret_check.error.code == "SECRET_FOUND" else "NOT_VERIFIED")
            checks = (
                Check("release-integrity", "artifact", "PASS" if release_pass else "FAIL", True,
                      "Checked the detached release signature and the existing integrity manifest.", manifest_refs),
                Check("private-mapping", "artifact", "PASS" if mapping_ok else "FAIL", True,
                      "Checked fixture symbol selection, preserved symbols and candidate inventory.", manifest_refs),
                Check("secret-scan", "artifact", secret_status, True, "Scanned candidate text for known credential shapes."),
            )
            result = self._assets_pass(request, files, operation) if release_pass else "FAIL"
            if request.expected_pack is None and result == "PASS":
                checks += (Check("ordinary-assets", "artifact", "PASS", True, "Compared ordinary asset hashes.", manifest_refs),)
            else:
                checks += (Check("protected-assets", "artifact", result, True,
                                 "Checked exact resource membership, authentication and source hashes.", manifest_refs),)
            return Result.success(CheckReport(checks))
        except Cancelled:
            return Result.failure("CANCELLED", "Artifact verification cancelled.", "artifact")
        except Exception:
            return Result.failure("VERIFY_FAILED", "Could not verify the signed Noop candidate.", "artifact")

    def verify_runtime(self, request, *, operation) -> Result[CheckReport]:
        try:
            operation.check_cancel()
            subject, baseline = request.candidate, request.baseline_root
            record = acceptance.template()
            record["environment"].update(engine_version=noop.VERSION, hardware="fixture", os="fixture",
                                         scenario="TEST-ONLY lifecycle smoke", measurement_tool="fixture-model")
            record["baseline"].update(build_id=request.baseline_build_id, manifest_sha256=request.baseline_manifest.sha256)
            record["candidate"].update(build_id=subject.build_id, manifest_sha256=request.candidate_manifest.manifest.sha256)
            record["metrics"]["file_bytes"]["max_regression_pct"] = request.policy.max_build_size_growth_pct
            record["metrics"]["startup_ms"]["max_regression_pct"] = request.policy.max_cold_start_growth_pct
            refs = ()
            if request.measurement_record is not None:
                refs = (request.measurement_record,)
                measurement = core.local_path(request.evidence_root, request.measurement_record.path)
                data = read_bounded(measurement, 64 * 1024)
                if core.digest(data) != request.measurement_record.sha256:
                    raise GuardError("Measurement evidence changed.")
                samples = json.loads(data)
                if not isinstance(samples, dict) or set(samples) != {"scope", "baseline_samples", "candidate_samples"} or samples["scope"] != "TEST-ONLY":
                    raise GuardError("Wrong Noop measurement scope.")
                record["metrics"]["startup_ms"].update(
                    baseline_samples=samples["baseline_samples"], candidate_samples=samples["candidate_samples"],
                    evidence=[asdict(item) for item in refs])
            result = acceptance.check(record, baseline, subject.root, request.baseline_manifest.path,
                                      request.candidate_manifest.manifest.path, request.evidence_root)
            metrics = result.get("metrics", {})

            def status(name):
                value = metrics.get(name, {}).get("status", "NOT_VERIFIED")
                return "PASS" if value == "WITHIN_LIMIT" else value

            smoke_pass = fixture_smoke(baseline) and fixture_smoke(subject.root)
            return Result.success(CheckReport((
                Check("lifecycle_smoke", "runtime", "PASS" if smoke_pass else "FAIL", True,
                      "Executed the local fixture entry point and read the expected payload."),
                Check("build-size", "runtime", status("file_bytes"), True, "Checked file-byte growth from the two pinned builds."),
                Check("cold-start", "runtime", status("startup_ms"), True,
                      "Applied the startup threshold to three deterministic TEST-ONLY samples per build.", refs),
            )))
        except Cancelled:
            return Result.failure("CANCELLED", "Runtime verification cancelled.", "runtime")
        except Exception:
            return Result.failure("VERIFY_FAILED", "Could not verify the synthetic runtime and measurement inputs.", "runtime")
