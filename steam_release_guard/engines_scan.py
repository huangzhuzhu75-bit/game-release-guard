"""Pure-stdlib read-only project & build scanners for Cocos Creator 3.x/4.x and GameMaker.

Mirrors the Go native adapters (internal/cocos & internal/gamemaker) so the legacy
Python MCP server stays at full 12-tool feature parity with `grg mcp`.
"""
from __future__ import annotations

import json
import os
import re
import struct
from pathlib import Path
from typing import Any

from . import authenticode, core, hygiene, profile as deployment_profile, project_backup
from .operations import GuardError

_COCOS_SKIP = {".git", core.STATE, "node_modules", "temp", "library", "local", "build", "dist", ".creator"}
_GM_SKIP = {".git", core.STATE, "build", "dist", "output"}
_SCRIPT_EXTS = {".ts", ".js", ".mjs", ".cjs"}
_RAW_ASSET_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tga", ".mp3", ".ogg", ".wav", ".glb", ".gltf", ".fbx"}
_SYMBOL_EXTS = {".pdb", ".debug", ".sym", ".map", ".ilk"}
_RISKY_INC_EXTS = {".env", ".pem", ".key", ".p12", ".pfx", ".pdb", ".sql", ".bak", ".psd", ".blend"}

_RE_CC_ENV = re.compile(r"""from\s+['"]cc/env['"]|require\s*\(\s*['"]cc/env['"]\s*\)""")
_RE_DEBUG_CONST = re.compile(r"\b(?:DEBUG|DEV|PREVIEW|EDITOR)\b")
_RE_LEGACY_CC = re.compile(r"\bcc\.(?:loader|director|find|sys|game|Component)\b")
_RE_CHEAT = re.compile(r"(?i)\b(?:debugMenu|devMenu|cheatConsole|godMode|skipLevel|enableCheats|__debug)\b")
_RE_SECRET = re.compile(r"""(?i)\b(?:api[_-]?key|client[_-]?secret|password|access[_-]?token|private[_-]?key|xxtea[_-]?key)\b["']?\s*[:=]\s*["'][^"'\r\n]{8,}["']""")
_RE_PEM = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")
_RE_HTTP = re.compile(r"""(?i)http://[a-z0-9.-]+(?::\d+)?/[^\s"'<>]+""")
_RE_XXTEA = re.compile(r'''(?i)"xxteaKey"\s*:\s*"([^"]+)"''')
_RE_TRAILING_COMMA = re.compile(r",(\s*[}\]])")
_RE_GM_DEBUG_MODE = re.compile(r"\bdebug_mode\b")
_RE_GM_COMPILED = re.compile(r"\bcode_is_compiled\s*\(")
_RE_GM_CHEAT = re.compile(r"(?i)\b(?:show_debug_overlay|god_mode|godmode|skip_level|debug_menu|cheat_console|enable_cheats)\b")
_RE_GM_SAVE_ECON = re.compile(r"(?i)\b(?:ini_write_(?:real|string)|file_text_write_string)\b[^\n]{0,80}(?:coins?|gold|money|gems?|currency|wallet|inventory|unlock|score|admin)")


def _is_relative_to(child: Path, base: Path) -> bool:
    cr = os.path.normcase(os.path.normpath(os.path.abspath(str(child))))
    br = os.path.normcase(os.path.normpath(os.path.abspath(str(base))))
    if cr == br:
        return True
    prefix = br if br.endswith(os.sep) else br + os.sep
    return cr.startswith(prefix)


def _require_disjoint(a: Path, b: Path, msg: str) -> None:
    if _is_relative_to(a, b) or _is_relative_to(b, a):
        raise GuardError(msg)


def _validate_cocos_build_path(project_root: Path, build_root: Path) -> None:
    if not _is_relative_to(project_root, build_root) and not _is_relative_to(build_root, project_root):
        return
    if _is_relative_to(project_root, build_root):
        raise GuardError("Build directory must not be the Cocos Creator source project root or its parent.")
    if _is_relative_to(build_root, project_root / "build"):
        return
    raise GuardError("Build directory inside a Cocos Creator project must be under <project>/build/; otherwise use a separate directory outside the project root.")


def _walk_checked(root: Path, skip_dirs: set[str], label: str):
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        dp = Path(dirpath)
        kept = []
        for dn in sorted(dirnames):
            full = dp / dn
            if full.is_symlink() or core.linked(full):
                rel = full.relative_to(root).as_posix()
                raise GuardError(f"Refusing symlink or junction inside {label}: {rel}")
            if dn not in skip_dirs:
                kept.append(dn)
        dirnames[:] = kept
        for fn in sorted(filenames):
            full = dp / fn
            if full.is_symlink() or core.linked(full):
                rel = full.relative_to(root).as_posix()
                raise GuardError(f"Refusing symlink or junction inside {label}: {rel}")
            yield full


def _sort_findings(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rank = {"FAIL": 0, "WARN": 1, "REVIEW": 2, "PASS": 3}
    return sorted(findings, key=lambda f: (rank.get(f["status"], 4), f.get("file", ""), f.get("line", 0), f["id"]))


def scan_cocos(
    raw_project: str,
    raw_build: str | None = None,
    profile: str | deployment_profile.DeploymentProfile = deployment_profile.DeploymentProfile.AUTO,
) -> dict[str, Any]:
    req_prof = deployment_profile.parse_deployment_profile(profile)
    root = project_backup.safe_path(raw_project)
    if not root.is_dir():
        raise GuardError("Select an existing Cocos Creator project root directory.")
    assets_dir = root / "assets"
    if not assets_dir.is_dir():
        raise GuardError("Missing Cocos Creator assets/ directory.")
    broot_for_prof = project_backup.safe_path(raw_build) if (raw_build and raw_build.strip()) else None
    prof_res = deployment_profile.resolve_effective_profile(
        req_prof, root, [assets_dir, root / "package.json"], broot_for_prof, _COCOS_SKIP
    )
    dep_prof = prof_res.active

    creator_ver = "unknown"
    ver_source = "not_found"
    has_signal = False
    profiles_found: list[str] = []

    pkg_path = root / "package.json"
    if pkg_path.is_file():
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8-sig"))
            if isinstance(pkg, dict) and isinstance(pkg.get("creator"), dict):
                has_signal = True
                cv = pkg["creator"].get("version")
                if isinstance(cv, str) and cv.strip():
                    creator_ver = cv.strip()
                    ver_source = "package.json#creator.version"
        except (OSError, ValueError):
            pass

    for rel in ("settings/v2/packages/project.json", "settings/v2/packages/builder.json", "project.json"):
        p = root / rel
        if not p.is_file():
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        if rel == "project.json":
            if "engine" in doc:
                has_signal = True
                if creator_ver == "unknown" and isinstance(doc.get("version"), str) and doc["version"].strip():
                    creator_ver = doc["version"].strip()
                    ver_source = "project.json#version"
        else:
            has_signal = True
            if creator_ver == "unknown" and isinstance(doc.get("__version__"), str) and doc["__version__"].strip():
                creator_ver = doc["__version__"].strip()
                ver_source = f"{rel}#__version__"

    prof_dir = root / "profiles" / "v2" / "packages"
    if prof_dir.is_dir():
        has_signal = True
        for e in sorted(prof_dir.iterdir()):
            if e.is_file() and e.suffix.lower() == ".json":
                profiles_found.append(f"profiles/v2/packages/{e.name}")

    if not has_signal:
        raise GuardError("Not a recognized Cocos Creator project (missing creator metadata in package.json, settings/v2, profiles/v2, or project.json).")

    if creator_ver.startswith("4."):
        ver_line = "4.x"
    elif creator_ver.startswith("3."):
        ver_line = "3.x"
    elif creator_ver.startswith("2."):
        ver_line = "2.x-legacy"
    else:
        ver_line = "unknown"

    findings: list[dict[str, Any]] = []
    scripts: list[str] = []
    hot_manifests: list[str] = []
    cc_env_files = 0
    secret_hits = 0

    if ver_line == "2.x-legacy":
        findings.append({"id": "COCOS_LEGACY_2X", "status": "REVIEW", "category": "version",
                         "detail": "Detected Cocos Creator 2.x metadata; verify 2.x-specific build menus and APIs instead of applying 3.8/4.0 rules."})
    elif ver_line == "unknown":
        findings.append({"id": "COCOS_VERSION_UNKNOWN", "status": "REVIEW", "category": "version",
                         "detail": "Creator version could not be determined from package.json#creator.version or settings/v2; do not rely on package.json's own app version."})

    for full in _walk_checked(assets_dir, _COCOS_SKIP, "Cocos Creator project"):
        rel = full.relative_to(root).as_posix()
        lname = full.name.lower()
        if lname in ("project.manifest", "version.manifest"):
            hot_manifests.append(rel)
            try:
                txt = full.read_text(encoding="utf-8-sig", errors="replace")
                if _RE_HTTP.search(txt):
                    findings.append({"id": "COCOS_HOTUPDATE_INSECURE_HTTP", "status": "FAIL", "file": rel, "category": "hot_update",
                                     "detail": "Hot-update manifest references plaintext http:// URL; use HTTPS and verifiable signature/integrity checks."})
                else:
                    findings.append({"id": "COCOS_HOTUPDATE_MANIFEST", "status": "REVIEW", "file": rel, "category": "hot_update",
                                     "detail": "Hot-update manifest found; verify HTTPS origin, rollback policy, and out-of-band signature."})
            except OSError:
                pass
            continue
        if full.suffix.lower() not in _SCRIPT_EXTS:
            continue
        scripts.append(rel)
        if full.stat().st_size > 2 * 1024 * 1024:
            continue
        txt = full.read_text(encoding="utf-8-sig", errors="replace")
        if _RE_CC_ENV.search(txt):
            cc_env_files += 1
        has_dbg = bool(_RE_DEBUG_CONST.search(txt))
        for idx, line in enumerate(txt.splitlines(), 1):
            if _RE_PEM.search(line):
                secret_hits += 1
                findings.append({"id": "PRIVATE_KEY_MATERIAL", "status": "FAIL", "file": rel, "line": idx, "category": "secret",
                                 "detail": "Private-key PEM header found in client script; keep keys out of client repo and builds."})
            elif _RE_SECRET.search(line):
                secret_hits += 1
                detail = (
                    "Potential literal secret or encryption key in client script (value redacted); move server credentials off the client to your backend or private store."
                    if dep_prof == deployment_profile.DeploymentProfile.ONLINE else
                    "Potential literal secret or encryption key in client script (value redacted); keep private keys outside the game repository and release build."
                )
                findings.append({"id": "HARDCODED_SECRET", "status": "FAIL", "file": rel, "line": idx, "category": "secret",
                                 "detail": detail})
            else:
                ent_hit = hygiene.find_high_entropy_literal(line)
                if ent_hit is not None:
                    lit_len, ent_val = ent_hit
                    secret_hits += 1
                    detail = (
                        f"High-entropy string literal candidate (length={lit_len}, entropy={ent_val:.2f} bits/char, value redacted); verify whether this is a secret or token and move server secrets off the client."
                        if dep_prof == deployment_profile.DeploymentProfile.ONLINE else
                        f"High-entropy string literal candidate (length={lit_len}, entropy={ent_val:.2f} bits/char, value redacted); verify whether this is a secret or key and keep sensitive keys out of the packaged build."
                    )
                    findings.append({"id": "HIGH_ENTROPY_LITERAL", "status": "REVIEW", "file": rel, "line": idx, "category": "secret",
                                     "detail": detail})
            if _RE_CHEAT.search(line):
                detail = ("Potential debug/cheat entry point found; verify compile-time DEBUG/DEV stripping."
                          if has_dbg else
                          "Potential debug/cheat entry point without cc/env DEBUG/DEV guard in file; hiding UI alone does not strip callable code.")
                findings.append({"id": "COCOS_DEBUG_ENTRY", "status": "REVIEW", "file": rel, "line": idx, "category": "debug", "detail": detail})
            if ver_line in ("3.x", "4.x") and _RE_LEGACY_CC.search(line):
                findings.append({"id": "COCOS_LEGACY_CC_GLOBAL", "status": "REVIEW", "file": rel, "line": idx, "category": "compatibility",
                                 "detail": "Legacy global cc.* access detected on Creator 3.x/4.x; verify current module imports."})

    profiles_summary: list[dict[str, Any]] = []
    for rel in profiles_found:
        try:
            txt = (root / rel).read_text(encoding="utf-8-sig")
            json.loads(txt)
        except (OSError, ValueError):
            continue
        low = txt.lower()
        has_enc = '"encryptjs"' in low
        enc_on = '"encryptjs":true' in low or '"encryptjs": true' in low
        m = _RE_XXTEA.search(txt)
        key_set = bool(m and m.group(1).strip())
        profiles_summary.append({"file": rel, "has_encrypt_js": has_enc, "encrypt_js": enc_on, "xxtea_key_set": key_set,
                                 "is_web_profile": ("web-" in rel.lower() or "web_" in rel.lower())})
        if enc_on and not key_set:
            findings.append({"id": "COCOS_ENCRYPT_JS_EMPTY_KEY", "status": "REVIEW", "file": rel, "category": "native_encrypt_js",
                             "detail": "encryptJs is enabled in profile without a configured xxteaKey in this file."})
        if key_set:
            findings.append({"id": "COCOS_XXTEA_KEY_IN_PROFILE", "status": "REVIEW", "file": rel, "category": "secret",
                             "detail": "Non-empty xxteaKey detected in profile JSON (value redacted); confirm this profile is excluded from public source repositories."})

    build_audit = None
    if raw_build and raw_build.strip():
        broot = project_backup.safe_path(raw_build)
        if not broot.is_dir():
            raise GuardError("Select an existing Cocos Creator packaged build directory.")
        _validate_cocos_build_path(root, broot)
        jsc, js, smaps, inline_smaps, debug_symbols, hygiene_leaks, backups, settings_files = [], [], [], [], [], [], [], []
        pe_targets: list[tuple[Path, str]] = []
        unique_risk_files: set[str] = set()
        unique_sym_map_files: set[str] = set()
        raw_assets = 0
        has_html = False
        has_native = False
        for full in _walk_checked(broot, set(), "Cocos Creator build directory"):
            rel = full.relative_to(broot).as_posix()
            parts = rel.lower().split("/")
            if "script-backup" in parts:
                backups.append(rel)
                unique_risk_files.add(rel)
                unique_sym_map_files.add(rel)
                continue
            lname = full.name.lower()
            ext = full.suffix.lower()
            if lname == "index.html":
                has_html = True
            elif lname == "settings.json":
                settings_files.append(rel)
            elif ext == ".jsc":
                jsc.append(rel)
            elif ext in (".js", ".mjs"):
                js.append(rel)
            elif ext in (".exe", ".dll", ".so", ".dylib", ".apk", ".aab", ".ipa"):
                has_native = True
            if authenticode.is_windows_pe_filename(rel):
                pe_targets.append((full, rel))
            artifact, symbol = hygiene.build_hygiene_kinds(rel, full)
            if artifact or symbol:
                unique_risk_files.add(rel)
            if artifact or symbol == "debug_symbol":
                hygiene_leaks.append(rel)
            if symbol:
                unique_sym_map_files.add(rel)
            if symbol == "sourcemap":
                smaps.append(rel)
            elif symbol == "inline_sourcemap":
                inline_smaps.append(rel)
            elif symbol == "debug_symbol":
                debug_symbols.append(rel)
            if ext in _RAW_ASSET_EXTS:
                raw_assets += 1
        platform_kind = "native" if (jsc or has_native) else ("web" if has_html else "unknown")
        if backups:
            findings.append({"id": "COCOS_SCRIPT_BACKUP_LEAK", "status": "FAIL", "file": backups[0], "category": "build_leak",
                             "detail": f"Packaged build contains {len(backups)} script-backup entry(ies) with unencrypted original scripts."})
        if smaps or inline_smaps:
            first_map = smaps[0] if smaps else inline_smaps[0]
            findings.append({"id": "COCOS_SOURCEMAP_LEAK", "status": "FAIL", "file": first_map, "category": "build_leak",
                             "detail": f"Packaged build contains {len(smaps)} .map file(s) and {len(inline_smaps)} inline data-URI sourceMappingURL file(s)."})
        if hygiene_leaks:
            findings.append({"id": "RELEASE_HYGIENE_LEAK", "status": "FAIL", "file": hygiene_leaks[0], "category": "hygiene",
                             "detail": f"Packaged build contains {len(hygiene_leaks)} sensitive dev/debug hygiene artifact(s) (.env/.pdb/.dSYM/.git/private key)."})
        for srel in settings_files:
            try:
                doc = json.loads((broot / srel).read_text(encoding="utf-8-sig"))
                if isinstance(doc, dict) and doc.get("debug") is True:
                    findings.append({"id": "COCOS_SETTINGS_DEBUG_TRUE", "status": "FAIL", "file": srel, "category": "debug",
                                     "detail": "Packaged settings.json has debug=true; rebuild with Release / non-debug option."})
            except (OSError, ValueError):
                pass
        if platform_kind == "native":
            if not jsc and js:
                findings.append({"id": "COCOS_NATIVE_NO_JSC", "status": "REVIEW", "category": "native_encrypt_js",
                                 "detail": f"Native build has 0 .jsc files and {len(js)} plaintext .js files."})
            elif jsc:
                findings.append({"id": "COCOS_NATIVE_JSC_PRESENT", "status": "REVIEW", "category": "native_encrypt_js",
                                 "detail": f"Detected {len(jsc)} .jsc file(s) and {len(js)} .js file(s). Note: .jsc suffix alone does not prove encryption strength."})
        elif platform_kind == "web":
            web_detail = (
                "Detected Web build layout (index.html). Do not apply Native Encrypt JS to Web; keep server credentials off the Web client and audit source maps and debug flags."
                if dep_prof == deployment_profile.DeploymentProfile.ONLINE else
                "Detected Web build layout (index.html). Do not apply Native Encrypt JS to Web; keep private keys outside the packaged Web build and audit source maps and debug flags."
            )
            findings.append({"id": "COCOS_WEB_TARGET_BOUNDARY", "status": "REVIEW", "category": "web_boundary",
                             "detail": web_detail})
        auth_finding, auth_summary = authenticode.audit_windows_authenticode(pe_targets)
        if auth_finding is not None:
            first_file = (
                auth_summary["unsigned_files"][0]
                if auth_summary["unsigned_files"]
                else (auth_summary["signed_files"][0] if auth_summary["signed_files"] else "")
            )
            entry = {
                "id": auth_finding["id"],
                "status": auth_finding["status"].upper(),
                "category": auth_finding["category"],
                "detail": auth_finding["detail"],
            }
            if first_file:
                entry["file"] = first_file
            findings.append(entry)
        build_audit = {
            "build_root": str(broot), "platform_kind": platform_kind, "jsc_count": len(jsc),
            "js_count": len(js), "source_map_count": len(smaps), "inline_source_map_count": len(inline_smaps),
            "debug_symbol_count": len(debug_symbols),
            "symbol_and_sourcemap_count": len(unique_sym_map_files),
            "hygiene_leak_count": len(unique_risk_files),
            "script_backup_count": len(backups), "raw_asset_count": raw_assets,
            "settings_files": settings_files, "script_backup_leaks": backups,
            "source_maps": smaps, "inline_source_maps": inline_smaps,
            "debug_symbols": debug_symbols, "hygiene_leaks": hygiene_leaks,
            "authenticode": auth_summary,
        }

    for pf in deployment_profile.scan_profile_findings(dep_prof, root, [assets_dir], broot_for_prof, _COCOS_SKIP):
        ev = pf.get("evidence") or []
        first = ev[0] if ev and isinstance(ev[0], dict) else {}
        entry = {"id": pf["id"], "status": pf["status"].upper(), "category": pf["category"], "detail": pf["detail"]}
        if first.get("file"):
            entry["file"] = first["file"]
        if first.get("line"):
            entry["line"] = first["line"]
        findings.append(entry)
    upd_f = deployment_profile.update_channel_finding(prof_res)
    if upd_f is not None:
        entry = {"id": upd_f["id"], "status": upd_f["status"].upper(), "category": upd_f["category"], "detail": upd_f["detail"]}
        if prof_res.update_channel_signals:
            entry["file"] = prof_res.update_channel_signals[0].split(":", 1)[0]
        findings.append(entry)

    findings = _sort_findings(findings)
    blocked = any(f["status"] == "FAIL" for f in findings)
    recon_scripts = build_audit["js_count"] if build_audit is not None else len(scripts)
    recon_sym_maps = build_audit["symbol_and_sourcemap_count"] if build_audit is not None else 0
    recon_hygiene = build_audit["hygiene_leak_count"] if build_audit is not None else 0
    if build_audit is None:
        recon_meta_detail, recon_container = "project_scripts_only", "no_build_supplied"
    elif build_audit["platform_kind"] == "native" and build_audit["jsc_count"] > 0:
        recon_meta_detail, recon_container = "native_jsc_and_js", "native_jsc_present_unverified"
    elif build_audit["platform_kind"] == "native":
        recon_meta_detail, recon_container = "native_plaintext_js", "native_plaintext_js"
    elif build_audit["platform_kind"] == "web":
        recon_meta_detail, recon_container = "web_js_bundle", "web_plaintext_js"
    else:
        recon_meta_detail, recon_container = "build_layout_unknown", "unknown"
    out: dict[str, Any] = {
        "status": "BLOCKED" if blocked else "SCANNED",
        "automated_gate": "failed" if blocked else "passed_with_manual_review",
        **prof_res.fields(),
        "engine": "cocos-creator",
        "creator_version": creator_ver,
        "version_line": ver_line,
        "version_source": ver_source,
        "project_root": str(root),
        "script_count": len(scripts),
        "scripts": sorted(scripts),
        "cc_env_guarded_files": cc_env_files,
        "hot_update_manifests": sorted(hot_manifests),
        "profiles": profiles_summary,
        "finding_count": len(findings),
        "findings": findings,
        "recon_exposure": hygiene.make_recon_exposure(
            exposed_scripts_count=recon_scripts,
            metadata_exposed=False,
            metadata_detail=recon_meta_detail,
            symbol_and_sourcemap_leaks=recon_sym_maps,
            hygiene_leaks=recon_hygiene,
            secret_and_entropy_hits=secret_hits,
            container_protection_status=recon_container,
            boundary_note="Read-only static Cocos exposure summary; .jsc presence does not prove key secrecy, and Web targets remain inspectable in browser.",
        ),
    }
    if build_audit is not None:
        out["build_audit"] = build_audit
    return out


def _inspect_data_win(path: Path, rel: str) -> dict[str, Any]:
    summary: dict[str, Any] = {"file": rel, "valid_iff_form": False, "form_size": 0, "chunk_sizes": {}, "runtime_hint": "unknown"}
    try:
        file_size = path.stat().st_size
        with path.open("rb") as fh:
            hdr = fh.read(8)
            if len(hdr) < 8 or hdr[:4] != b"FORM":
                return summary
            summary["valid_iff_form"] = True
            form_size = struct.unpack("<I", hdr[4:8])[0]
            summary["form_size"] = form_size
            if form_size + 8 > file_size:
                summary["truncated"] = True
            pos = 8
            for _ in range(64):
                if pos + 8 > file_size:
                    break
                ch = fh.read(8)
                if len(ch) < 8:
                    break
                pos += 8
                tag = ch[:4].decode("latin1")
                sz = struct.unpack("<I", ch[4:8])[0]
                if pos + sz > file_size:
                    summary["truncated"] = True
                    break
                summary["chunk_sizes"][tag] = sz
                fh.seek(sz, os.SEEK_CUR)
                pos += sz
    except OSError:
        return summary
    chunks = summary["chunk_sizes"]
    if "CODE" in chunks:
        summary["runtime_hint"] = "vm_bytecode_present" if chunks["CODE"] > 16 else "yyc_or_empty_code_chunk"
    elif "GEN8" in chunks:
        summary["runtime_hint"] = "yyc_no_code_chunk"
    return summary


def scan_gamemaker(
    raw_project: str,
    raw_build: str | None = None,
    profile: str | deployment_profile.DeploymentProfile = deployment_profile.DeploymentProfile.AUTO,
) -> dict[str, Any]:
    req_prof = deployment_profile.parse_deployment_profile(profile)
    cand = project_backup.safe_path(raw_project)
    if not cand.exists():
        raise GuardError("Select an existing GameMaker project directory or .yyp file.")
    if cand.is_file():
        if cand.suffix.lower() != ".yyp":
            raise GuardError("Expected a GameMaker project directory or .yyp file.")
        yyp_path = cand
        root = cand.parent
    else:
        root = cand
        yyps = sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".yyp")
        if not yyps:
            raise GuardError("No .yyp project file found in directory.")
        if len(yyps) > 1:
            raise GuardError("Multiple .yyp files found; pass the specific .yyp file path.")
        yyp_path = yyps[0]

    broot_for_prof = project_backup.safe_path(raw_build) if (raw_build and raw_build.strip()) else None
    prof_res = deployment_profile.resolve_effective_profile(req_prof, root, [root], broot_for_prof, _GM_SKIP)
    dep_prof = prof_res.active

    raw_yyp = yyp_path.read_text(encoding="utf-8-sig")
    try:
        doc = json.loads(_RE_TRAILING_COMMA.sub(r"\1", raw_yyp))
    except ValueError as err:
        raise GuardError(f"Invalid GameMaker .yyp JSON: {err}") from err
    if not isinstance(doc, dict):
        raise GuardError("Invalid GameMaker .yyp root JSON object.")

    ide_ver = "unknown"
    md = doc.get("MetaData")
    if isinstance(md, dict) and isinstance(md.get("IDEVersion"), str) and md["IDEVersion"].strip():
        ide_ver = md["IDEVersion"].strip()
    proj_name = doc.get("name") if isinstance(doc.get("name"), str) else ""
    res_count = len(doc["resources"]) if isinstance(doc.get("resources"), list) else 0

    findings: list[dict[str, Any]] = [{
        "id": "GM_IDE_VS_RUNTIME", "status": "REVIEW", "file": yyp_path.name, "category": "runtime",
        "detail": f"Recorded MetaData.IDEVersion={ide_ver}. IDEVersion is not the Runtime version; confirm actual Runtime channel (GMS2 Runtime vs GMRT) and YYC target.",
    }]
    gml_files: list[str] = []
    included_files: list[str] = []
    secret_hits = 0

    for full in _walk_checked(root, _GM_SKIP, "GameMaker project"):
        rel = full.relative_to(root).as_posix()
        ext = full.suffix.lower()
        parts = rel.lower().split("/")
        if len(parts) >= 2 and parts[0] == "datafiles":
            included_files.append(rel)
            if ext in _RISKY_INC_EXTS:
                findings.append({"id": "GM_RISKY_INCLUDED_FILE", "status": "FAIL", "file": rel, "category": "included_files",
                                 "detail": "Sensitive or non-release file inside datafiles/ (Included Files ship directly with the game)."})
            if full.stat().st_size <= 512 * 1024 and ext in (".json", ".ini", ".txt", ".cfg", ".xml"):
                txt = full.read_text(encoding="utf-8-sig", errors="replace")
                if _RE_PEM.search(txt) or _RE_SECRET.search(txt):
                    secret_hits += 1
                    findings.append({"id": "HARDCODED_SECRET", "status": "FAIL", "file": rel, "category": "secret",
                                     "detail": "Potential secret or private key material inside datafiles/ (value redacted)."})
            continue
        if ext != ".gml":
            continue
        gml_files.append(rel)
        if full.stat().st_size > 2 * 1024 * 1024:
            continue
        txt = full.read_text(encoding="utf-8-sig", errors="replace")
        for idx, line in enumerate(txt.splitlines(), 1):
            if _RE_PEM.search(line):
                secret_hits += 1
                findings.append({"id": "PRIVATE_KEY_MATERIAL", "status": "FAIL", "file": rel, "line": idx, "category": "secret",
                                 "detail": "Private-key PEM marker in GML script."})
            elif _RE_SECRET.search(line):
                secret_hits += 1
                findings.append({"id": "HARDCODED_SECRET", "status": "FAIL", "file": rel, "line": idx, "category": "secret",
                                 "detail": "Potential hardcoded secret in GML script (value redacted)."})
            else:
                ent_hit = hygiene.find_high_entropy_literal(line)
                if ent_hit is not None:
                    lit_len, ent_val = ent_hit
                    secret_hits += 1
                    findings.append({"id": "HIGH_ENTROPY_LITERAL", "status": "REVIEW", "file": rel, "line": idx, "category": "secret",
                                     "detail": f"High-entropy string literal candidate in GML (length={lit_len}, entropy={ent_val:.2f} bits/char, value redacted); confirm whether this is a secret/token."})
            if _RE_GM_DEBUG_MODE.search(line):
                findings.append({"id": "GM_DEBUG_MODE_CHECK", "status": "REVIEW", "file": rel, "line": idx, "category": "debug",
                                 "detail": "debug_mode checks runtime debugger state and does not physically strip development code."})
            if _RE_GM_COMPILED.search(line):
                findings.append({"id": "GM_CODE_IS_COMPILED_CAVEAT", "status": "REVIEW", "file": rel, "line": idx, "category": "yyc_vm",
                                 "detail": "code_is_compiled() alone does not prove YYC native compilation."})
            if _RE_GM_CHEAT.search(line):
                findings.append({"id": "GM_DEBUG_OR_CHEAT_HOOK", "status": "REVIEW", "file": rel, "line": idx, "category": "debug",
                                 "detail": "Potential debug overlay or cheat hook in GML."})
            if _RE_GM_SAVE_ECON.search(line):
                detail = (
                    "Client-side INI/text save write of economy or unlock state; local saves are editable and multiplayer authority must live on a trusted server."
                    if dep_prof == deployment_profile.DeploymentProfile.ONLINE else
                    "Local INI/text save write of progression or currency state; validate bounds on load and handle corrupted saves cleanly in single-player builds."
                )
                findings.append({"id": "GM_LOCAL_ECONOMY_SAVE", "status": "REVIEW", "file": rel, "line": idx, "category": "authority",
                                 "detail": detail})

    build_audit = None
    if raw_build and raw_build.strip():
        broot = project_backup.safe_path(raw_build)
        if not broot.is_dir():
            raise GuardError("Select an existing GameMaker packaged build directory.")
        _require_disjoint(root, broot, "Build directory must be separate from the GameMaker source project root.")
        symbols, inline_smaps, source_leaks, hygiene_leaks, exes, containers = [], [], [], [], [], []
        pe_targets_gm: list[tuple[Path, str]] = []
        unique_risk_files: set[str] = set()
        unique_sym_map_files: set[str] = set()
        for full in _walk_checked(broot, set(), "GameMaker build directory"):
            rel = full.relative_to(broot).as_posix()
            lname = full.name.lower()
            ext = full.suffix.lower()
            is_sym = ext in _SYMBOL_EXTS or ext == ".dwp" or ".dsym/" in f"/{rel.lower()}/" or lname.endswith(".dsym")
            if is_sym:
                symbols.append(rel)
                unique_risk_files.add(rel)
                unique_sym_map_files.add(rel)
            is_src_leak = (not is_sym) and (ext in (".yyp", ".yy", ".gml") or ext in _RISKY_INC_EXTS)
            if is_src_leak:
                source_leaks.append(rel)
                unique_risk_files.add(rel)
            artifact, symbol = hygiene.build_hygiene_kinds(rel, full)
            if artifact or symbol:
                unique_risk_files.add(rel)
                if not is_sym and not is_src_leak:
                    hygiene_leaks.append(rel)
            if symbol:
                unique_sym_map_files.add(rel)
            if symbol == "inline_sourcemap":
                inline_smaps.append(rel)
            if lname in ("data.win", "game.unx", "game.ios", "game.droid"):
                containers.append(_inspect_data_win(full, rel))
            if ext in (".exe", ".app", ".appimage"):
                exes.append(rel)
            if authenticode.is_windows_pe_filename(rel):
                pe_targets_gm.append((full, rel))
        if symbols:
            findings.append({"id": "GM_DEBUG_SYMBOLS_LEAK", "status": "FAIL", "file": symbols[0], "category": "build_leak",
                             "detail": f"Packaged build contains {len(symbols)} debug symbol file(s)."})
        if source_leaks:
            findings.append({"id": "GM_SOURCE_OR_SENSITIVE_LEAK", "status": "FAIL", "file": source_leaks[0], "category": "build_leak",
                             "detail": f"Packaged build contains {len(source_leaks)} source or sensitive file(s)."})
        if hygiene_leaks:
            findings.append({"id": "RELEASE_HYGIENE_LEAK", "status": "FAIL", "file": hygiene_leaks[0], "category": "hygiene",
                             "detail": f"Packaged build contains {len(hygiene_leaks)} leaked .git, .env, or inline sourceMappingURL=data: artifact(s)."})
        runtime_hint = "not_detected"
        for dw in containers:
            runtime_hint = dw["runtime_hint"]
            if runtime_hint == "vm_bytecode_present":
                findings.append({"id": "GM_VM_BYTECODE_DETECTED", "status": "REVIEW", "file": dw["file"], "category": "yyc_vm",
                                 "detail": f"{dw['file']} contains a non-empty IFF CODE chunk, indicating VM bytecode."})
            elif runtime_hint in ("yyc_no_code_chunk", "yyc_or_empty_code_chunk"):
                findings.append({"id": "GM_YYC_INDICATOR", "status": "REVIEW", "file": dw["file"], "category": "yyc_vm",
                                 "detail": f"{dw['file']} has no VM CODE bytecode payload (consistent with YYC; YYC is native compilation, not encryption)."})
        auth_finding_gm, auth_summary_gm = authenticode.audit_windows_authenticode(pe_targets_gm)
        if auth_finding_gm is not None:
            first_file = (
                auth_summary_gm["unsigned_files"][0]
                if auth_summary_gm["unsigned_files"]
                else (auth_summary_gm["signed_files"][0] if auth_summary_gm["signed_files"] else "")
            )
            entry = {
                "id": auth_finding_gm["id"],
                "status": auth_finding_gm["status"].upper(),
                "category": auth_finding_gm["category"],
                "detail": auth_finding_gm["detail"],
            }
            if first_file:
                entry["file"] = first_file
            findings.append(entry)
        build_audit = {
            "build_root": str(broot), "executables": sorted(exes), "data_containers": containers,
            "runtime_hint": runtime_hint, "symbol_count": len(symbols),
            "inline_source_map_count": len(inline_smaps),
            "symbol_and_sourcemap_count": len(unique_sym_map_files),
            "hygiene_leak_count": len(unique_risk_files),
            "symbols": sorted(symbols), "inline_source_maps": sorted(inline_smaps),
            "source_leaks": sorted(source_leaks), "hygiene_leaks": sorted(hygiene_leaks),
            "authenticode": auth_summary_gm,
        }

    for pf in deployment_profile.scan_profile_findings(dep_prof, root, [root], broot_for_prof, _GM_SKIP):
        ev = pf.get("evidence") or []
        first = ev[0] if ev and isinstance(ev[0], dict) else {}
        entry = {"id": pf["id"], "status": pf["status"].upper(), "category": pf["category"], "detail": pf["detail"]}
        if first.get("file"):
            entry["file"] = first["file"]
        if first.get("line"):
            entry["line"] = first["line"]
        findings.append(entry)
    upd_f = deployment_profile.update_channel_finding(prof_res)
    if upd_f is not None:
        entry = {"id": upd_f["id"], "status": upd_f["status"].upper(), "category": upd_f["category"], "detail": upd_f["detail"]}
        if prof_res.update_channel_signals:
            entry["file"] = prof_res.update_channel_signals[0].split(":", 1)[0]
        findings.append(entry)

    findings = _sort_findings(findings)
    blocked = any(f["status"] == "FAIL" for f in findings)
    gm_rh = build_audit["runtime_hint"] if build_audit is not None else "no_build_supplied"
    out: dict[str, Any] = {
        "status": "BLOCKED" if blocked else "SCANNED",
        "automated_gate": "failed" if blocked else "passed_with_manual_review",
        **prof_res.fields(),
        "engine": "gamemaker",
        "project_name": proj_name,
        "ide_version": ide_ver,
        "yyp_path": str(yyp_path),
        "project_root": str(root),
        "resource_count": res_count,
        "gml_count": len(gml_files),
        "gml_files": sorted(gml_files),
        "included_file_count": len(included_files),
        "included_files": sorted(included_files),
        "finding_count": len(findings),
        "findings": findings,
        "recon_exposure": hygiene.make_recon_exposure(
            exposed_scripts_count=len(gml_files),
            metadata_exposed=(gm_rh == "vm_bytecode_present"),
            metadata_detail=gm_rh,
            symbol_and_sourcemap_leaks=build_audit["symbol_and_sourcemap_count"] if build_audit is not None else 0,
            hygiene_leaks=build_audit["hygiene_leak_count"] if build_audit is not None else 0,
            secret_and_entropy_hits=secret_hits,
            container_protection_status=gm_rh,
            boundary_note="Read-only static GameMaker exposure summary; YYC native compilation raises analysis cost but is not encryption.",
        ),
    }
    if build_audit is not None:
        out["build_audit"] = build_audit
    return out
