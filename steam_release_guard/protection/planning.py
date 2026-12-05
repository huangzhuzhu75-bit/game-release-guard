"""Stable source and approval digests shared by local protection workflows."""
from __future__ import annotations

from dataclasses import asdict, replace

from .. import core, project_backup
from ..operations import Operation
from ._io import Rejected
from .profile import canonical_json


def inventory_bytes(files, directories):
    return canonical_json({"directories": sorted(directories), "files": sorted(files, key=lambda entry: entry["path"])})


def source_manifest(root, *, operation=None):
    """Stable relative paths, sizes, SHA-256 and directory names for the whole source."""
    op = operation or Operation()
    root = project_backup.safe_path(root)
    inventory, directories = project_backup.inventory(root, op)
    records = []
    for name, info in inventory.items():
        path = core.local_path(root, name)
        records.append({"path": name, "size": info[0], "sha256": project_backup._hash(path, op)})
    if project_backup.inventory(root, op) != (inventory, directories):
        raise Rejected("PLAN_STALE", "Source changed while the complete manifest was being read.")
    return inventory_bytes(records, directories)


def plan_document(detected, plan, work_root):
    assets = [{**asdict(replace(asset, source=None)), "source": (
        {"path": asset.source.path.relative_to(detected.project.root).as_posix(),
         "size": asset.source.size, "sha256": asset.source.sha256} if asset.source else None)}
              for asset in plan.assets]
    data = {name: getattr(plan, name) for name in (
        "build_id", "profile_sha256", "source_manifest_sha256", "adapter_version", "key_versions",
        "changes", "effective_options", "required_checks")}
    # This conditional preserves the canonical byte representation of P0 plans.
    if plan.native_carrier is not None:
        data["native_carrier"] = plan.native_carrier
    return {**data, "assets": assets, "source": str(detected.project.root),
            "engine": detected.project.engine, "engine_version": detected.project.version, "work_root": str(work_root)}


def plan_digest(detected, plan, work_root):
    return core.digest(canonical_json(plan_document(detected, plan, work_root)))
