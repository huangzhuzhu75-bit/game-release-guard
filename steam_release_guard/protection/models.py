"""P0 v1 requests, public metadata and structured outcomes."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Generic, Literal, Mapping, TypeVar, Union

from ..core import Project

T = TypeVar("T")
JsonValue = Union[None, bool, int, str, tuple["JsonValue", ...], Mapping[str, "JsonValue"]]
Parameters = Mapping[str, JsonValue]
Strength = Literal["safe", "standard", "strict"]
KeyPurpose = Literal["asset", "sign"]
KeyAccess = Literal["build", "read"]
Classification = Literal["high_value", "ordinary"]
CheckStatus = Literal["PASS", "FAIL", "REVIEW", "NOT_VERIFIED", "RECORDED_PASS"]
NativeCarrierKind = Literal["godot-pck", "unreal-pak"]
NativeProtectionStage = Literal["build", "encrypt"]

_CARRIERS = {
    "godot-pck": ("godot", ".pck", ("build",)),
    "unreal-pak": ("unreal", ".pak", ("build", "encrypt")),
}


@dataclass(frozen=True)
class ErrorContext:
    phase: str
    run_id: str | None = None
    field: str | None = None
    path: str | None = None
    line: int | None = None


@dataclass(frozen=True)
class GuardIssue:
    code: str
    message: str
    context: ErrorContext


@dataclass(frozen=True)
class Result(Generic[T]):
    ok: bool
    value: T | None = None
    error: GuardIssue | None = None

    @classmethod
    def success(cls, value: T) -> Result[T]:
        return cls(True, value)

    @classmethod
    def failure(cls, code: str, message: str, phase: str, **context) -> Result[T]:
        return cls(False, error=GuardIssue(code, message, ErrorContext(phase, **context)))


@dataclass(frozen=True)
class FileRef:
    path: Path
    size: int
    sha256: str


@dataclass(frozen=True)
class EvidenceRef:
    path: str
    sha256: str


@dataclass(frozen=True)
class NativeCarrierIdentity:
    """One engine-owned container and the phase that can protect its contents."""

    kind: NativeCarrierKind
    protection_stage: NativeProtectionStage
    project_id: str
    build_id: str
    relative_path: str

    def __post_init__(self):
        carrier = _CARRIERS.get(self.kind)
        if carrier is None or self.protection_stage not in carrier[2]:
            raise ValueError("Unsupported native carrier and protection stage.")
        if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", token)
               for token in (self.project_id, self.build_id)):
            raise ValueError("Invalid native carrier project or build ID.")
        parts = self.relative_path.split("/")
        if (not self.relative_path.endswith(carrier[1])
                or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", part) or part.endswith(".")
                       for part in parts)):
            raise ValueError("Invalid native carrier relative path or extension.")

    @property
    def engine(self) -> str:
        return _CARRIERS[self.kind][0]


@dataclass(frozen=True)
class NativeCarrierEvidence:
    """An artifact observation. Release signatures remain independent of this record."""

    identity: NativeCarrierIdentity
    artifact: FileRef
    observed_stage: NativeProtectionStage
    encryption: Literal["plaintext", "not_verified", "encrypted_verified"]
    artifact_evidence: tuple[EvidenceRef, ...] = ()

    def __post_init__(self):
        if (self.observed_stage not in {"build", "encrypt"}
                or self.encryption not in {"plaintext", "not_verified", "encrypted_verified"}
                or self.artifact.size <= 0 or not re.fullmatch(r"[0-9a-f]{64}", self.artifact.sha256)
                or self.artifact.path.name != self.identity.relative_path.rsplit("/", 1)[-1]):
            raise ValueError("Invalid native carrier artifact observation.")
        if ((self.observed_stage == "encrypt" and self.identity.protection_stage != "encrypt")
                or (self.encryption == "encrypted_verified" and self.observed_stage != self.identity.protection_stage)
                or (self.encryption != "not_verified" and (not self.artifact_evidence
                    or any(not item.path or not re.fullmatch(r"[0-9a-f]{64}", item.sha256)
                           for item in self.artifact_evidence)))):
            raise ValueError("A native carrier protection claim requires evidence from its protection stage.")


@dataclass(frozen=True)
class Exclusion:
    kind: str
    selector: str


@dataclass(frozen=True)
class ObfuscatePolicy:
    enabled: bool
    seed: int
    scope_pct: int
    include: tuple[str, ...]
    exclude: tuple[Exclusion, ...]
    baseline_mapping_ref: str | None


@dataclass(frozen=True)
class PackPolicy:
    format: int
    compression: Literal["zstd", "lz4"]
    small_file_max_bytes: int
    chunk_bytes: int


@dataclass(frozen=True)
class AssetRule:
    pattern: str
    classification: Classification
    type: str


@dataclass(frozen=True)
class AssetsPolicy:
    mode: Literal["grgpack", "engine-native", "disabled"]
    rules: tuple[AssetRule, ...]
    grgpack: PackPolicy | None = None


@dataclass(frozen=True)
class KeysPolicy:
    provider: Literal["env", "kms", "fixture"]
    keyring_ref: str
    project_key_ref: str
    signing_key_ref: str
    rotation_policy_ref: str


@dataclass(frozen=True)
class BuildPolicy:
    target: str
    adapter_version: str
    options: Parameters


@dataclass(frozen=True)
class VerifyPolicy:
    max_build_size_growth_pct: int
    max_cold_start_growth_pct: int
    required_runtime_checks: tuple[str, ...]


@dataclass(frozen=True)
class GuardProfile:
    schema: int
    project_id: str
    engine: str
    engine_version: str
    strength: Strength
    obfuscate: ObfuscatePolicy
    assets: AssetsPolicy
    keys: KeysPolicy
    build: BuildPolicy
    verify: VerifyPolicy


@dataclass(frozen=True)
class AdapterCapabilities:
    engine: str
    adapter_version: str
    targets: Mapping[str, tuple[str, ...]]  # Engine version -> supported targets
    options_schema: Mapping
    safe_values: Mapping[str, tuple[JsonValue, ...]]
    stages: tuple[str, ...]
    strengths: tuple[Strength, ...] = ("safe", "standard", "strict")
    asset_modes: tuple[str, ...] = ("grgpack", "disabled")
    native_carriers: tuple[NativeCarrierKind, ...] = ()


@dataclass(frozen=True)
class SafePreset:
    adapter_version: str
    fields: Parameters  # JSON Pointer -> value


@dataclass(frozen=True)
class KeyVersion:
    key_id: str
    version: int
    purpose: KeyPurpose


class KeyHandle:
    """Provider-owned identity token. The handle contains no key material."""

    __slots__ = ()

    def __repr__(self):
        return "<KeyHandle>"

    def __reduce__(self):
        raise TypeError("Key handles cannot be serialized.")


@dataclass(frozen=True)
class KeyRequest:
    keyring_ref: str
    key_ref: str
    purpose: KeyPurpose
    access: KeyAccess
    version: int | None = None


@dataclass(frozen=True)
class DeriveKeyRequest:
    parent: KeyHandle
    level: Literal["project", "build", "resource"]
    project_id: str
    build_id: str | None = None
    pack_id: bytes | None = None
    file_id: str | None = None
    type: str | None = None
    suite: int | None = None


@dataclass(frozen=True)
class ProvisionKeyRequest:
    keyring_ref: str
    key_ref: str
    purpose: KeyPurpose
    authorization_ref: str


@dataclass(frozen=True)
class RotateKeyRequest:
    keyring_ref: str
    key_ref: str
    expected_active_version: int
    rotation_policy_ref: str
    authorization_ref: str


@dataclass(frozen=True)
class SignRequest:
    handle: KeyHandle
    message: bytes = field(repr=False)


@dataclass(frozen=True)
class PublicSigningKey:
    version: KeyVersion
    public_key: bytes


TrustedSigningKeys = Mapping[KeyVersion, PublicSigningKey]


@dataclass(frozen=True)
class RunWorkspace:
    run_id: str
    project: Project
    build_root: Path
    evidence_root: Path
    candidate_root: Path
    plan_sha256: str


@dataclass(frozen=True)
class PackIdentity:
    project_id: str
    build_id: str
    pack_id: bytes


@dataclass(frozen=True)
class ObfuscationRequest:
    workspace: RunWorkspace
    inputs: tuple[FileRef, ...]
    policy: ObfuscatePolicy
    strength: Strength
    baseline_map: FileRef | None


@dataclass(frozen=True)
class SymbolMapping:
    format: str
    private_file: FileRef
    tool_version: str
    input_sha256: str
    policy_sha256: str
    renamed_count: int


@dataclass(frozen=True)
class ObfuscationOutput:
    outputs: tuple[FileRef, ...]
    mapping: SymbolMapping
    evidence: tuple[EvidenceRef, ...]


@dataclass(frozen=True)
class AssetInput:
    file_id: str
    type: str
    relative_path: str
    source: FileRef


@dataclass(frozen=True)
class ClassifiedAsset(AssetInput):
    classification: Classification
    rule_index: int | None


@dataclass(frozen=True)
class ClassificationRequest:
    project: Project
    inputs: tuple[AssetInput, ...]
    policy: AssetsPolicy
    native_carrier: NativeCarrierIdentity | None = None


@dataclass(frozen=True)
class AssetPlan:
    entries: tuple[ClassifiedAsset, ...]
    native_carrier: NativeCarrierIdentity | None = None


@dataclass(frozen=True)
class AssetRecord:
    file_id: str
    type: str
    suite: int
    codec: int
    plain_size: int
    encoded_size: int
    offset: int
    wire_size: int
    chunk_count: int
    cipher_sha256: str


@dataclass(frozen=True)
class AssetManifest:
    project_id: str
    build_id: str
    pack_id: str
    enc_key_id: str
    enc_key_version: int
    sign_key_id: str
    sign_key_version: int
    chunk_bytes: int
    entries: tuple[AssetRecord, ...]


@dataclass(frozen=True)
class EncryptRequest:
    workspace: RunWorkspace
    assets: AssetPlan
    policy: PackPolicy
    identity: PackIdentity
    build_key: KeyHandle
    signer_version: KeyVersion


@dataclass(frozen=True)
class UnsignedPack:
    identity: PackIdentity
    manifest: AssetManifest
    payload: FileRef


@dataclass(frozen=True)
class SealPackRequest:
    workspace: RunWorkspace
    pack: UnsignedPack
    signer: KeyHandle
    output: Path


@dataclass(frozen=True)
class EncryptedAssets:
    pack: FileRef
    manifest: AssetManifest


@dataclass(frozen=True)
class DecryptRequest:
    pack: FileRef
    expected: PackIdentity
    policy: PackPolicy
    file_id: str
    type: str
    build_key: KeyHandle
    trust: TrustedSigningKeys
    output: Path | None


@dataclass(frozen=True)
class VerifiedResource:
    file_id: str
    plain_size: int
    plain_sha256: str
    output: Path | None


@dataclass(frozen=True)
class DetectRequest:
    path: Path
    engine_hint: str | None = None
    tool_path: Path | None = None


@dataclass(frozen=True)
class DetectedProject:
    project: Project
    adapter_version: str
    capabilities: AdapterCapabilities


@dataclass(frozen=True)
class PlanRequest:
    detected: DetectedProject
    profile: GuardProfile
    build_id: str
    source_manifest_sha256: str
    key_versions: tuple[KeyVersion, ...]


@dataclass(frozen=True)
class PlannedChange:
    path: str
    purpose: str
    before_sha256: str | None
    after_sha256: str


@dataclass(frozen=True)
class PlannedAsset:
    file_id: str
    type: str
    relative_path: str
    rule_index: int
    source: FileRef | None


@dataclass(frozen=True)
class ProtectionPlan:
    build_id: str
    profile_sha256: str
    source_manifest_sha256: str
    adapter_version: str
    key_versions: tuple[KeyVersion, ...]
    changes: tuple[PlannedChange, ...]
    assets: tuple[PlannedAsset, ...]
    effective_options: Parameters
    required_checks: tuple[str, ...]
    native_carrier: NativeCarrierIdentity | None = None


@dataclass(frozen=True)
class PrepareBuildRequest:
    workspace: RunWorkspace
    plan: ProtectionPlan


@dataclass(frozen=True)
class PreparedBuild:
    workspace: RunWorkspace
    plan: ProtectionPlan
    transaction_journal: Path | None


@dataclass(frozen=True)
class BuildRequest:
    prepared: PreparedBuild


@dataclass(frozen=True)
class BuildOutput:
    raw_root: Path
    obfuscation: ObfuscationOutput | None
    generated_assets: tuple[AssetInput, ...]
    evidence: tuple[EvidenceRef, ...]
    native_carrier: NativeCarrierEvidence | None = None


@dataclass(frozen=True)
class FinishBuildRequest:
    prepared: PreparedBuild
    built: BuildOutput
    encrypted: EncryptedAssets | None
    native_carrier: NativeCarrierEvidence | None = None


@dataclass(frozen=True)
class CandidateBuild:
    root: Path
    build_id: str
    private_evidence: tuple[EvidenceRef, ...]
    native_carrier: NativeCarrierEvidence | None = None


@dataclass(frozen=True)
class ConfigurationCheck:
    profile: GuardProfile
    capabilities: AdapterCapabilities
    safe_preset: SafePreset
    plugin_profile: GuardProfile
    skill_effective: Parameters | None
    plugin_effective: Parameters | None


@dataclass(frozen=True)
class SignedManifestRef:
    build_id: str
    manifest: FileRef
    signature: FileRef
    signer: KeyVersion


@dataclass(frozen=True)
class ArtifactCheck:
    candidate: CandidateBuild
    expected_pack: PackIdentity | None
    pack_policy: PackPolicy | None
    signed_release_manifest: SignedManifestRef
    asset_plan: AssetPlan
    private_map: SymbolMapping | None
    expected_native_carrier: NativeCarrierIdentity | None = None


@dataclass(frozen=True)
class RuntimeCheck:
    candidate: CandidateBuild
    candidate_manifest: SignedManifestRef
    baseline_root: Path | None
    baseline_manifest: FileRef | None
    baseline_build_id: str | None
    policy: VerifyPolicy
    evidence_root: Path
    measurement_record: EvidenceRef | None


@dataclass(frozen=True)
class Check:
    id: str
    layer: Literal["configuration", "artifact", "runtime"]
    status: CheckStatus
    required: bool
    message: str
    evidence: tuple[EvidenceRef, ...] = ()


@dataclass(frozen=True)
class CheckReport:
    checks: tuple[Check, ...]
