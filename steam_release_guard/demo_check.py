"""100% offline Demo-scope and unreleased-content allowlist guard."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from . import __version__, core, project_backup
from .operations import GuardError, Operation

DEMO_SCOPE_MODE = "demo-scope"
DEMO_ALLOWLIST_SCHEMA = 1
_MAX_ALLOWLIST_BYTES = 64 * 1024 * 1024
_RE_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")


def _validate_rel_posix(raw: str) -> str:
    norm = raw.replace("\\", "/").strip()
    if not norm or norm.startswith("/") or ":" in norm:
        raise GuardError(f"Invalid relative path: {raw}")
    for part in norm.split("/"):
        if part in ("", ".", ".."):
            raise GuardError(f"Invalid relative path: {raw}")
    return norm


def _compile_demo_glob(pattern: str) -> tuple[str, re.Pattern[str]]:
    norm = pattern.replace("\\", "/").strip()
    if not norm or norm.startswith("/") or ":" in norm:
        raise GuardError(f"Invalid allowlist glob pattern: {pattern}")
    for seg in norm.split("/"):
        if seg in ("", ".", ".."):
            raise GuardError(f"Invalid allowlist glob pattern: {pattern}")
    out: list[str] = ["^"]
    i = 0
    n = len(norm)
    while i < n:
        ch = norm[i]
        if ch == "*":
            if i + 1 < n and norm[i + 1] == "*":
                if i + 2 < n and norm[i + 2] == "/":
                    out.append("(?:.*/)?")
                    i += 3
                else:
                    out.append(".*")
                    i += 2
            else:
                out.append("[^/]*")
                i += 1
        elif ch == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(ch))
            i += 1
    out.append("$")
    return norm, re.compile("".join(out))


def _file_sha256_strict(path: Path, rel: str) -> tuple[int, str]:
    try:
        st = path.stat()
        if not path.is_file():
            raise GuardError(
                f'Inspection incomplete: cannot read demo build file "{rel}". Close the editor or check file access, then retry.'
            )
        h = hashlib.sha256()
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        return st.st_size, h.hexdigest().lower()
    except GuardError:
        raise
    except OSError as exc:
        raise GuardError(
            f'Inspection incomplete: cannot read demo build file "{rel}". Close the editor or check file access, then retry.'
        ) from exc


def _scan_demo_build_inventory(build_dir: str | Path) -> tuple[Path, dict[str, dict[str, Any]]]:
    try:
        safe_build = project_backup.safe_path(build_dir)
    except GuardError as exc:
        raise GuardError("Inspection incomplete: demo build path must not contain symlinks or junctions.") from exc
    if not safe_build.is_dir():
        raise GuardError("Demo build directory does not exist.")
    op = Operation()
    files = core.walk_files(safe_build, set(), op)
    inv: dict[str, dict[str, Any]] = {}
    for fp in files:
        rel = fp.relative_to(safe_build).as_posix()
        if core.linked(fp):
            raise GuardError(f'Inspection incomplete: demo build file "{rel}" is a symlink/junction.')
        sz, digest = _file_sha256_strict(fp, rel)
        inv[rel] = {"path": rel, "bytes": sz, "sha256": digest}
    return safe_build, inv


def preview_demo_allowlist(build_dir: str | Path) -> dict[str, Any]:
    """Scan a clean Demo build directory read-only and build a deterministic allowlist preview."""
    safe_build, inv = _scan_demo_build_inventory(build_dir)
    paths = sorted(inv.keys())
    sha_map = {rel: inv[rel]["sha256"] for rel in paths}
    manifest = {
        "schema": DEMO_ALLOWLIST_SCHEMA,
        "version": __version__,
        "mode": DEMO_SCOPE_MODE,
        "file_count": len(paths),
        "allowed_paths": paths,
        "allowed_globs": [],
        "mutable_paths": [],
        "sha256": sha_map,
    }
    return {
        "status": "PREVIEW",
        "mode": DEMO_SCOPE_MODE,
        "build_path": str(safe_build),
        "file_count": len(paths),
        "allowlist": manifest,
        "summary": f"Demo allowlist preview generated from {len(paths)} file(s) with SHA-256 digests.",
    }


def _is_relative_to_ci(child: Path, base: Path) -> bool:
    c = os.path.normpath(str(child))
    b = os.path.normpath(str(base))
    if os.name == "nt":
        c = c.lower()
        b = b.lower()
    if c == b:
        return True
    sep = os.sep
    if not b.endswith(sep):
        b += sep
    return c.startswith(b)


def init_demo_allowlist(build_dir: str | Path, allowlist_path: str | Path) -> dict[str, Any]:
    """Scan a verified clean Demo build and write a deterministic allowlist JSON outside the build."""
    raw_out = str(allowlist_path).strip()
    if not raw_out:
        raise GuardError("Allowlist output path must not be empty.")
    try:
        safe_out = project_backup.safe_path(allowlist_path)
    except GuardError as exc:
        raise GuardError("Allowlist output path must not contain symlinks or junctions.") from exc
    prev = preview_demo_allowlist(build_dir)
    if _is_relative_to_ci(safe_out, Path(prev["build_path"])):
        raise GuardError("Allowlist file must be written outside the Demo build directory.")
    payload = (json.dumps(prev["allowlist"], ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    core.atomic_write(safe_out, payload)
    prev["status"] = "INITIALIZED"
    prev["allowlist_path"] = str(safe_out)
    prev["summary"] = f"Demo allowlist initialized with {prev['file_count']} file(s) and SHA-256 digests."
    return prev


def _strict_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise GuardError(f"Duplicate key in Demo allowlist JSON: {k}")
        obj[k] = v
    return obj


def _load_demo_allowlist(allowlist_path: str | Path) -> dict[str, Any]:
    try:
        safe_path = project_backup.safe_path(allowlist_path)
    except GuardError as exc:
        raise GuardError("Allowlist path must not contain symlinks or junctions.") from exc
    if not safe_path.is_file():
        raise GuardError("Demo allowlist file is missing.")
    if safe_path.stat().st_size > _MAX_ALLOWLIST_BYTES:
        raise GuardError("Demo allowlist exceeds the supported 64 MiB limit.")
    try:
        raw_text = safe_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise GuardError("Inspection incomplete: cannot read Demo allowlist file.") from exc
    try:
        doc = json.loads(raw_text, object_pairs_hook=_strict_pairs_hook)
    except GuardError:
        raise
    except ValueError as exc:
        raise GuardError("Invalid Demo allowlist JSON.") from exc
    if not isinstance(doc, dict):
        raise GuardError("Invalid Demo allowlist JSON.")
    if str(doc.get("mode") or "").strip() != DEMO_SCOPE_MODE:
        raise GuardError('Demo allowlist JSON must declare mode "demo-scope".')

    def parse_path_list(field: str, required: bool) -> tuple[list[str], set[str]]:
        if field not in doc or doc[field] is None:
            if required:
                raise GuardError(f'Demo allowlist JSON must contain "{field}" array.')
            return [], set()
        raw_list = doc[field]
        if not isinstance(raw_list, list):
            raise GuardError(f'Demo allowlist field "{field}" must be a JSON array.')
        seen: set[str] = set()
        out: list[str] = []
        for item in raw_list:
            if not isinstance(item, str):
                raise GuardError(f'Demo allowlist field "{field}" must contain strings.')
            norm = _validate_rel_posix(item)
            if norm in seen:
                raise GuardError(f"Duplicate path in Demo allowlist {field}: {norm}")
            seen.add(norm)
            out.append(norm)
        out.sort()
        return out, seen

    allowed_order, allowed_set = parse_path_list("allowed_paths", required=True)
    mutable_order, mutable_set = parse_path_list("mutable_paths", required=False)

    globs: list[re.Pattern[str]] = []
    if "allowed_globs" in doc and doc["allowed_globs"] is not None:
        raw_globs = doc["allowed_globs"]
        if not isinstance(raw_globs, list):
            raise GuardError('Demo allowlist field "allowed_globs" must be a JSON array.')
        seen_globs: set[str] = set()
        for item in raw_globs:
            if not isinstance(item, str):
                raise GuardError('Demo allowlist field "allowed_globs" must contain strings.')
            norm, compiled = _compile_demo_glob(item)
            if norm in seen_globs:
                raise GuardError(f"Duplicate glob pattern in Demo allowlist: {norm}")
            seen_globs.add(norm)
            globs.append(compiled)

    sha_map: dict[str, str] = {}
    if "sha256" in doc and doc["sha256"] is not None:
        raw_sha = doc["sha256"]
        if not isinstance(raw_sha, dict):
            raise GuardError('Demo allowlist field "sha256" must be a JSON object.')
        for k, v in raw_sha.items():
            norm = _validate_rel_posix(str(k))
            if not isinstance(v, str):
                raise GuardError(f"Demo allowlist sha256 value must be a 64-hex string: {norm}")
            sv = v.strip().lower()
            if not _RE_HEX64.fullmatch(sv):
                raise GuardError(f"Demo allowlist entry missing valid 64-hex sha256: {norm}")
            if norm in sha_map:
                raise GuardError(f"Duplicate path in Demo allowlist sha256: {norm}")
            sha_map[norm] = sv

    if "file_count" in doc and doc["file_count"] is not None:
        fc = doc["file_count"]
        if not isinstance(fc, int) or isinstance(fc, bool) or fc < 0:
            raise GuardError("Invalid file_count in Demo allowlist JSON.")

    return {
        "safe_path": str(safe_path),
        "allowed_paths": allowed_set,
        "allowed_order": allowed_order,
        "allowed_globs": globs,
        "mutable_paths": mutable_set,
        "mutable_order": mutable_order,
        "sha256": sha_map,
    }


def demo_check(build_dir: str | Path, allowlist_path: str | Path, strict_hash: bool = False) -> dict[str, Any]:
    """Verify a packaged Demo/Playtest build against a demo-scope allowlist JSON."""
    al = _load_demo_allowlist(allowlist_path)
    safe_build, inv = _scan_demo_build_inventory(build_dir)

    allowed_set: set[str] = al["allowed_paths"]
    allowed_order: list[str] = al["allowed_order"]
    globs: list[re.Pattern[str]] = al["allowed_globs"]
    mutable_set: set[str] = al["mutable_paths"]
    sha_map: dict[str, str] = al["sha256"]

    def matches_glob(rel: str) -> bool:
        return any(g.match(rel) is not None for g in globs)

    unexpected: list[dict[str, Any]] = []
    missing: list[str] = []
    mismatches: list[dict[str, str]] = []
    unchecked_mutable: list[str] = []
    findings: list[dict[str, str]] = []

    for rel in sorted(inv.keys()):
        rec = inv[rel]
        in_allowed = rel in allowed_set
        in_mutable = rel in mutable_set
        in_glob = (not in_allowed) and (not in_mutable) and matches_glob(rel)
        if not in_allowed and not in_mutable and not in_glob:
            unexpected.append(rec)
            findings.append({
                "id": "DEMO_SCOPE_UNEXPECTED_FILE",
                "status": "fail",
                "category": "demo_scope",
                "path": rel,
                "detail": "Unexpected file outside the approved Demo allowlist (possible unreleased full-game scene, script, or asset leak).",
            })
            continue
        if in_mutable:
            unchecked_mutable.append(rel)
            continue
        if strict_hash:
            if rel in sha_map:
                expected = sha_map[rel]
                if rec["sha256"] != expected:
                    mismatches.append({
                        "path": rel,
                        "expected_sha256": expected,
                        "actual_sha256": rec["sha256"],
                    })
                    findings.append({
                        "id": "DEMO_SCOPE_HASH_MISMATCH",
                        "status": "fail",
                        "category": "demo_scope",
                        "path": rel,
                        "detail": "Demo file SHA-256 does not match the pinned allowlist digest under --strict-hash.",
                    })
            elif in_allowed:
                mismatches.append({
                    "path": rel,
                    "expected_sha256": "",
                    "actual_sha256": rec["sha256"],
                })
                findings.append({
                    "id": "DEMO_SCOPE_HASH_MISMATCH",
                    "status": "fail",
                    "category": "demo_scope",
                    "path": rel,
                    "detail": "Allowlist entry is missing a pinned SHA-256 digest required by --strict-hash.",
                })

    for req_path in allowed_order:
        if req_path not in inv:
            missing.append(req_path)
            findings.append({
                "id": "DEMO_SCOPE_MISSING_FILE",
                "status": "warn",
                "category": "demo_scope",
                "path": req_path,
                "detail": "Approved Demo file declared in allowlist is missing from the build directory.",
            })

    missing.sort()
    unchecked_mutable.sort()
    blocking = len(unexpected) + len(mismatches)
    if blocking > 0:
        status = "BLOCKED"
        summary = (
            f"Demo scope blocked ({len(unexpected)} unexpected file(s), {len(mismatches)} hash mismatch(es), "
            f"{len(missing)} missing file(s) out of {len(inv)} scanned); remove unreleased full-game content before shipping."
        )
    elif missing:
        status = "WARN"
        summary = (
            f"Demo scope has {len(missing)} missing expected file(s) "
            f"(0 unexpected, 0 hash mismatches out of {len(inv)} scanned)."
        )
    else:
        status = "CLEAN"
        summary = f"Demo scope is clean ({len(inv)} scanned, 0 unexpected, 0 missing, 0 hash mismatches)."

    return {
        "status": status,
        "mode": DEMO_SCOPE_MODE,
        "build_path": str(safe_build),
        "allowlist_path": al["safe_path"],
        "strict_hash": bool(strict_hash),
        "scanned_file_count": len(inv),
        "allowed_path_count": len(allowed_order),
        "allowed_glob_count": len(globs),
        "unexpected_count": len(unexpected),
        "missing_count": len(missing),
        "hash_mismatch_count": len(mismatches),
        "blocking": blocking,
        "unexpected_files": unexpected,
        "missing_files": missing,
        "hash_mismatches": mismatches,
        "unchecked_mutable_paths": unchecked_mutable,
        "findings": findings,
        "summary": summary,
    }
