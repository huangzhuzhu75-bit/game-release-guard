"""Bind the P0 interfaces to Godot's coupled obfuscate-and-export hook."""
from __future__ import annotations

from .._io import Rejected
from ..assets import classify_assets
from ..contracts import IAssetEncryptor, IObfuscator
from ..models import Result
from .export import export_pack, verify_export


class GodotPckEncryptor(IAssetEncryptor):
    def classify(self, request, *, operation):
        try:
            assets = classify_assets(request, operation=operation)
            if (request.policy.mode != "engine-native" or assets.native_carrier is None
                    or any(asset.classification != "high_value" for asset in assets.entries)):
                raise Rejected("PCK_SCOPE_MISMATCH", "The native PCK requires coverage of every scanned script and resource.")
            return Result.success(assets)
        except Rejected as error:
            return error.result("classify")

    def export(self, toolchain, workspace, package, mappings, material, operation):
        return export_pack(toolchain, workspace.project.root, package, mappings, workspace.evidence_root,
                           operation, material=material, formal=True, engine=workspace.project.version)

    def encrypt(self, request, *, operation):
        return self._native_only()

    def seal(self, request, *, operation):
        return self._native_only()

    def decrypt(self, request, *, operation):
        return self._native_only()

    @staticmethod
    def _native_only():
        return Result.failure("ADAPTER_UNAVAILABLE", "Godot PCK encryption is performed by the native export hook.", "encryption")


class GodotTextObfuscator(IObfuscator):
    def __init__(self, toolchain, plan, encryptor, package, mappings, material):
        self.toolchain, self.plan, self.encryptor = toolchain, plan, encryptor
        self.package, self.mappings, self.material = package, mappings, material

    def obfuscate(self, request, *, operation):
        workspace = request.workspace
        expected = {workspace.project.root / name for name in self.plan.effective_options["scripts"]}
        if ({item.path for item in request.inputs} != expected or request.baseline_map is not None
                or request.strength != "safe" or request.policy.seed != self.plan.effective_options["seed"]
                or set(request.policy.include) != set(self.plan.effective_options["rename_symbols"])):
            return Result.failure("PLAN_STALE", "Godot obfuscation input or scope differs from approval.", "obfuscation")
        count, mapping = self.encryptor.export(self.toolchain, workspace, self.package, self.mappings, self.material, operation)
        _, protected = verify_export(workspace, self.plan, self.package, mapping, count,
                                     material=self.material, operation=operation)
        return Result.success(protected)
