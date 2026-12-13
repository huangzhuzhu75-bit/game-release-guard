"""100% offline SHA-256 build patch diff and leak regression check."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from . import core, hygiene, profile as deployment_profile, project_backup
from .operations import GuardError, Operation

_RE_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_RE_PEM = re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")
_STAGE_MARKER = ".srg-stage.json"


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _validate_rel_posix(rel: str) -> str:
    norm = rel.replace("\\", "/").strip()
    if not norm or norm.startswith("/") or ".." in norm.split("/") or ":" in norm:
        raise GuardError(f"Invalid relative path in manifest: {rel!r}")
    return norm


def _scan_dir_inventory(root: Path, ignore_stage_marker: bool = False) -> tuple[dict[str, tuple[int, str]], int]:
    op = Operation()
    inv: dict[str, tuple[int, str]] = {}
    total_bytes = 0
    for fp in core.walk_files(root, set(), op):
        rel = fp.relative_to(root).as_posix()
        if ignore_stage_marker and fp.name.lower() == _STAGE_MARKER:
            continue
        sz = fp.stat().st_size
        inv[rel] = (sz, _file_sha256(fp))
        total_bytes += sz
    return inv, total_bytes


def _load_manifest_baseline(manifest_path: Path) -> tuple[dict[str, tuple[int, str]], int, bool]:
    if not manifest_path.is_file():
        raise GuardError("Baseline manifest file is missing.")
    if manifest_path.stat().st_size > 64 * 1024 * 1024:
        raise GuardError("Baseline manifest exceeds the supported 64 MiB limit.")
    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise GuardError("Invalid baseline manifest JSON.") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("files"), list):
        raise GuardError("Baseline manifest JSON must contain a 'files' array.")

    is_stage = doc.get("operation") == "stage"
    inv: dict[str, tuple[int, str]] = {}
    total_bytes = 0
    for item in doc["files"]:
        if not isinstance(item, dict):
            raise GuardError("Invalid file entry in baseline manifest.")
        loc = str(item.get("location") or "")
        if loc and loc != "release":
            is_stage = True
            continue
        rel = str(item.get("path") or item.get("relative_path") or "")
        rel = _validate_rel_posix(rel)
        sha = str(item.get("sha256") or "").strip().lower()
        if not _RE_HEX64.fullmatch(sha):
            raise GuardError(f"Baseline manifest entry missing valid 64-hex sha256: {rel}")
        raw_sz = item.get("bytes", item.get("size", 0))
        if not isinstance(raw_sz, int) or isinstance(raw_sz, bool) or raw_sz < 0:
            raise GuardError(f"Invalid bytes value in baseline manifest: {rel}")
        if rel in inv:
            raise GuardError("Duplicate release path in baseline manifest.")
        inv[rel] = (raw_sz, sha)
        total_bytes += raw_sz
    return inv, total_bytes, is_stage


def _inspect_patched_file_leaks(target_root: Path, rel: str, change_kind: str) -> list[dict[str, Any]]:
    full_path = core.local_path(target_root, rel)
    leaks: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()

    def add_leak(kind: str, line: int, detail: str) -> None:
        key = (kind, line)
        if key in seen:
            return
        seen.add(key)
        leaks.append({
            "path": rel,
            "change": change_kind,
            "kind": kind,
            "line": line,
            "detail": detail,
            "blocking": True,
        })

    lower_rel = rel.lower()
    base_lower = Path(rel).name.lower()
    if core.private_symbol(Path(rel)):
        add_leak("debug_symbol", 0, "Patched build introduces private debug symbols or do-not-ship debug folder (.pdb/.mdb/.dSYM/.debug/.sym); strip before shipping.")
    h_kind = hygiene.classify_build_hygiene(rel, full_path)
    if h_kind == "debug_symbol":
        add_leak("debug_symbol", 0, "Patched build introduces debug symbol artifact (.pdb/.dwp/.dSYM); strip before shipping.")
    elif h_kind == "sourcemap":
        add_leak("sourcemap", 0, "Patched build introduces source map (.map); strip before shipping.")
    elif h_kind == "inline_sourcemap":
        add_leak("inline_sourcemap", 0, "Patched build introduces inline data-URI sourceMappingURL=data:; strip before shipping.")
    elif h_kind == "dotenv":
        add_leak("dotenv", 0, "Patched build introduces .env configuration file; remove before shipping.")
    elif h_kind == "private_key_file":
        add_leak("private_key_file", 0, "Patched build introduces private key file (.pem/.key/.p8/.p12/.pfx/id_rsa/id_ed25519); keep keys outside the build.")
    elif h_kind == "git_dir":
        add_leak("git_dir", 0, "Patched build introduces .git repository metadata; remove before shipping.")

    if base_lower in ("steam_appid.txt", "defaultcrypto.ini", "crypto.json") or "/script-backup/" in f"/{lower_rel}/":
        add_leak("sensitive_dev_artifact", 0, "Patched build introduces private development/staging artifact (steam_appid.txt, Crypto config, or script-backup); remove before shipping.")

    if deployment_profile._is_profile_scan_file(full_path):
        try:
            st = full_path.stat()
            if st.st_size <= 2_000_000:
                text = full_path.read_text(encoding="utf-8-sig", errors="replace")
                for ln, line in enumerate(text.splitlines(), 1):
                    if _RE_PEM.search(line):
                        add_leak("private_key_material", ln, "Patched file introduces embedded PEM private key material (value redacted).")
                    else:
                        ent = hygiene.find_high_entropy_literal(line)
                        if ent is not None:
                            lit_len, ent_val = ent
                            add_leak(
                                "high_entropy_literal",
                                ln,
                                f"Patched file introduces high-entropy string literal candidate (length={lit_len}, entropy={ent_val:.2f} bits/char, value redacted); verify and keep secrets out of shipped builds.",
                            )
        except OSError:
            pass
    return leaks


def patch_check(target_dir: str | Path, baseline_path: str | Path) -> dict[str, Any]:
    """Compare a new/patched build directory against a previous directory or manifest JSON."""
    safe_target = project_backup.safe_path(target_dir)
    if not safe_target.is_dir():
        raise GuardError("Target build directory does not exist.")
    safe_base = project_backup.safe_path(baseline_path)
    if not safe_base.exists():
        raise GuardError("Baseline directory or manifest file does not exist.")

    if safe_base.is_dir():
        baseline_kind = "directory"
        base_inv, base_bytes = _scan_dir_inventory(safe_base, ignore_stage_marker=False)
        ignore_stage_marker = False
    else:
        baseline_kind = "manifest"
        base_inv, base_bytes, ignore_stage_marker = _load_manifest_baseline(safe_base)

    target_inv, target_bytes = _scan_dir_inventory(safe_target, ignore_stage_marker=ignore_stage_marker)

    added: list[dict[str, Any]] = []
    modified: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    unchanged = 0

    for rel, (t_sz, t_sha) in target_inv.items():
        if rel not in base_inv:
            added.append({"path": rel, "bytes": t_sz, "sha256": t_sha})
        else:
            b_sz, b_sha = base_inv[rel]
            if b_sha != t_sha or b_sz != t_sz:
                modified.append({
                    "path": rel,
                    "old_bytes": b_sz,
                    "new_bytes": t_sz,
                    "byte_delta": t_sz - b_sz,
                    "old_sha256": b_sha,
                    "new_sha256": t_sha,
                })
            else:
                unchanged += 1

    for rel, (b_sz, b_sha) in base_inv.items():
        if rel not in target_inv:
            removed.append({"path": rel, "bytes": b_sz, "sha256": b_sha})

    added.sort(key=lambda x: x["path"])
    modified.sort(key=lambda x: x["path"])
    removed.sort(key=lambda x: x["path"])

    patch_leaks: list[dict[str, Any]] = []
    for item in added:
        patch_leaks.extend(_inspect_patched_file_leaks(safe_target, item["path"], "added"))
    for item in modified:
        patch_leaks.extend(_inspect_patched_file_leaks(safe_target, item["path"], "modified"))
    patch_leaks.sort(key=lambda x: (x["path"], x["line"], x["kind"]))

    blocking = sum(1 for item in patch_leaks if item.get("blocking"))
    patch_detected = bool(added or modified or removed)
    byte_delta = target_bytes - base_bytes

    if blocking > 0:
        status = "BLOCKED"
        summary = (
            f"Patch detected ({len(added)} added, {len(modified)} modified, {len(removed)} removed, {byte_delta:+d} bytes) "
            f"with {blocking} blocking leak regression(s); strip leaks before re-sealing."
        )
    elif patch_detected:
        status = "PATCH_DETECTED"
        summary = (
            f"Clean patch detected ({len(added)} added, {len(modified)} modified, {len(removed)} removed, {byte_delta:+d} bytes, "
            f"0 blocking leaks); re-seal and re-audit required before shipping."
        )
    else:
        status = "NO_CHANGES"
        summary = "No file changes detected against baseline; existing release seal remains valid."

    return {
        "status": status,
        "target_path": str(safe_target),
        "baseline_path": str(safe_base),
        "baseline_kind": baseline_kind,
        "baseline_file_count": len(base_inv),
        "target_file_count": len(target_inv),
        "baseline_bytes": base_bytes,
        "target_bytes": target_bytes,
        "byte_delta": byte_delta,
        "added_count": len(added),
        "modified_count": len(modified),
        "removed_count": len(removed),
        "unchanged_count": unchanged,
        "added": added,
        "modified": modified,
        "removed": removed,
        "patch_detected": patch_detected,
        "re_seal_required": patch_detected,
        "re_audit_required": patch_detected,
        "blocking": blocking,
        "patch_leaks": patch_leaks,
        "summary": summary,
    }
