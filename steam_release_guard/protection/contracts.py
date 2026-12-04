"""The five signed engine-independent P0 interfaces (v1)."""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..operations import Operation
from .models import (
    ArtifactCheck, AssetPlan, BuildOutput, BuildRequest, CandidateBuild, CheckReport,
    ClassificationRequest, ConfigurationCheck, DecryptRequest, DeriveKeyRequest,
    DetectRequest, DetectedProject, EncryptRequest, EncryptedAssets, FinishBuildRequest,
    KeyHandle, KeyRequest, KeyVersion, ObfuscationOutput, ObfuscationRequest, PlanRequest,
    PrepareBuildRequest, PreparedBuild, ProtectionPlan, ProvisionKeyRequest, PublicSigningKey,
    Result, RotateKeyRequest, RuntimeCheck, SealPackRequest, SignRequest, UnsignedPack,
    VerifiedResource,
)


class IObfuscator(ABC):
    @abstractmethod
    def obfuscate(self, request: ObfuscationRequest, *, operation: Operation) -> Result[ObfuscationOutput]: ...


class IAssetEncryptor(ABC):
    """Classify either carrier; encrypt/seal/decrypt below implement the GRGPack lane."""

    @abstractmethod
    def classify(self, request: ClassificationRequest, *, operation: Operation) -> Result[AssetPlan]: ...

    @abstractmethod
    def encrypt(self, request: EncryptRequest, *, operation: Operation) -> Result[UnsignedPack]: ...

    @abstractmethod
    def seal(self, request: SealPackRequest, *, operation: Operation) -> Result[EncryptedAssets]: ...

    @abstractmethod
    def decrypt(self, request: DecryptRequest, *, operation: Operation) -> Result[VerifiedResource]: ...


class IKeyProvider(ABC):
    @abstractmethod
    def resolve_version(self, request: KeyRequest, *, operation: Operation) -> Result[KeyVersion]: ...

    @abstractmethod
    def provision(self, request: ProvisionKeyRequest, *, operation: Operation) -> Result[KeyVersion]: ...

    @abstractmethod
    def acquire(self, request: KeyRequest, *, operation: Operation) -> Result[KeyHandle]: ...

    @abstractmethod
    def derive(self, request: DeriveKeyRequest, *, operation: Operation) -> Result[KeyHandle]: ...

    @abstractmethod
    def rotate(self, request: RotateKeyRequest, *, operation: Operation) -> Result[KeyVersion]: ...

    @abstractmethod
    def public_key(self, version: KeyVersion, *, operation: Operation) -> Result[PublicSigningKey]: ...

    @abstractmethod
    def sign(self, request: SignRequest, *, operation: Operation) -> Result[bytes]: ...

    @abstractmethod
    def release(self, handle: KeyHandle) -> Result[None]: ...


class IBuildAdapter(ABC):
    @abstractmethod
    def detect(self, request: DetectRequest, *, operation: Operation) -> Result[DetectedProject]: ...

    @abstractmethod
    def plan(self, request: PlanRequest, *, operation: Operation) -> Result[ProtectionPlan]: ...

    @abstractmethod
    def before_build(self, request: PrepareBuildRequest, *, operation: Operation) -> Result[PreparedBuild]: ...

    @abstractmethod
    def build(self, request: BuildRequest, *, operation: Operation) -> Result[BuildOutput]: ...

    @abstractmethod
    def after_build(self, request: FinishBuildRequest, *, operation: Operation) -> Result[CandidateBuild]: ...


class IProtectionVerifier(ABC):
    @abstractmethod
    def verify_configuration(self, request: ConfigurationCheck, *, operation: Operation) -> Result[CheckReport]: ...

    @abstractmethod
    def verify_artifacts(self, request: ArtifactCheck, *, operation: Operation) -> Result[CheckReport]: ...

    @abstractmethod
    def verify_runtime(self, request: RuntimeCheck, *, operation: Operation) -> Result[CheckReport]: ...
