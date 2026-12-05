"""Assemble a verified Godot sidecar candidate, with evidence outside the package."""
from __future__ import annotations

import shutil
from dataclasses import asdict

from ... import core
from .._io import Rejected, file_ref
from ._residue import require_no_key_residue


def inspect_inventory(directory, sources, *, operation):
    if not directory.is_dir() or {path.name for path in directory.iterdir()} != set(sources):
        raise Rejected("PCK_EVIDENCE_MISMATCH", "The Godot candidate inventory differs from the build.")
    entries = {}
    for name, expected in sources.items():
        operation.check_cancel()
        copy = file_ref(core.local_path(directory, name))
        if (copy.sha256, copy.size) != (expected.sha256, expected.size):
            raise Rejected("PCK_EVIDENCE_MISMATCH", "A Godot candidate file differs from the build.", path=name)
        entries[name] = {"sha256": copy.sha256, "size": copy.size}
    return entries


def stage_and_scan(directory, sources, output, version, plan_sha256, material, *, operation, include_base64=False):
    directory.mkdir()
    residue = {}
    for name, source in sources.items():
        operation.check_cancel()
        path = core.local_path(directory, name)
        shutil.copyfile(source.path, path)
        residue[name] = require_no_key_residue(path, material, operation=operation, expected=source,
                                               include_base64=include_base64)
    entries = inspect_inventory(directory, sources, operation=operation)
    core.write_json(output, {"schema": 1, "key_version": asdict(version), "plan_sha256": plan_sha256,
                             "files": entries, "residue": residue})
