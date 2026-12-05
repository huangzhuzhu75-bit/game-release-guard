"""Classify source assets independently of the container that will carry them."""
from __future__ import annotations

from fnmatch import fnmatchcase

from .. import core, project_backup
from ._io import Rejected
from .models import AssetPlan, ClassifiedAsset, ClassificationRequest
from .profile import ID, SLUG, resource_pattern


def classify_assets(request: ClassificationRequest, *, operation) -> AssetPlan:
    root = project_backup.safe_path(request.project.root)
    policy, carrier = request.policy, request.native_carrier
    if (policy.mode not in {"grgpack", "engine-native", "disabled"}
            or any(not resource_pattern(rule.pattern) or rule.classification not in {"high_value", "ordinary"}
                   or not isinstance(rule.type, str) or not SLUG.fullmatch(rule.type) for rule in policy.rules)):
        raise Rejected("PACK_INVALID", "Invalid resource classification policy.")
    if carrier is not None and (policy.mode == "grgpack" or carrier.engine != request.project.engine):
        raise Rejected("PACK_INVALID", "Native carrier does not match the project or classification policy.")
    seen, paths, entries = set(), set(), []
    for asset in request.inputs:
        operation.check_cancel()
        name = project_backup.relative_name(asset.relative_path)
        path = project_backup.safe_path(asset.source.path)
        if (not isinstance(asset.file_id, str) or not ID.fullmatch(asset.file_id)
                or not isinstance(asset.type, str) or not SLUG.fullmatch(asset.type) or asset.file_id in seen
                or name.casefold() in paths or path != core.local_path(root, name)
                or not path.is_file() or path.stat().st_size != asset.source.size
                or not isinstance(asset.source.sha256, str) or len(asset.source.sha256) != 64
                or any(char not in "0123456789abcdef" for char in asset.source.sha256)):
            raise Rejected("PACK_INVALID", "Invalid, repeated or unbound asset input.")
        seen.add(asset.file_id)
        paths.add(name.casefold())
        matches = [(index, rule) for index, rule in enumerate(policy.rules) if fnmatchcase(name, rule.pattern)]
        if len(matches) > 1 or (matches and matches[0][1].type != asset.type):
            raise Rejected("PACK_INVALID", "Ambiguous resource classification or type.")
        index, classification = None, "ordinary"
        if matches:
            index, rule = matches[0]
            classification = rule.classification
        entries.append(ClassifiedAsset(asset.file_id, asset.type, name, asset.source, classification, index))
    if policy.mode != "disabled" and not any(entry.classification == "high_value" for entry in entries):
        raise Rejected("PACK_INVALID", "Resource protection requires a selected high-value asset.")
    return AssetPlan(tuple(entries), carrier)
