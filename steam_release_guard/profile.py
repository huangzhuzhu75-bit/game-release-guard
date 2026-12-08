"""Typed deployment profile domain model: single-player offline (default) vs multiplayer online."""
from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from . import hygiene
from .operations import GuardError


class DeploymentProfile(str, Enum):
    OFFLINE = "offline"
    ONLINE = "online"


@dataclass(frozen=True)
class ProfileSpec:
    mode: str
    label_en: str
    label_zh: str
    summary: str
    checklist: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["checklist"] = list(self.checklist)
        return d


_PROFILE_ALIASES: dict[str, DeploymentProfile] = {
    "": DeploymentProfile.OFFLINE,
    "offline": DeploymentProfile.OFFLINE,
    "singleplayer": DeploymentProfile.OFFLINE,
    "single-player": DeploymentProfile.OFFLINE,
    "single_player": DeploymentProfile.OFFLINE,
    "local": DeploymentProfile.OFFLINE,
    "online": DeploymentProfile.ONLINE,
    "multiplayer": DeploymentProfile.ONLINE,
    "server": DeploymentProfile.ONLINE,
}

_PROFILE_REGISTRY: dict[DeploymentProfile, ProfileSpec] = {
    DeploymentProfile.OFFLINE: ProfileSpec(
        mode=DeploymentProfile.OFFLINE.value,
        label_en="Single-Player / Offline (Zero Server)",
        label_zh="单机纯本地游戏（零服务器）",
        summary=(
            "Pure single-player local build profile (default, zero game server required). "
            "Focuses on stripping debug symbols and source maps, keeping signing keys outside the package, "
            "per-build random seeds, targeted obfuscation or container encryption, and driverless OS file locks "
            "to protect Demo and launch windows against automated AI reverse engineering."
        ),
        checklist=(
            "Strip .pdb, .dSYM, .map files, inline source maps, .env files, and private keys from release packages.",
            "Keep signing and encryption keys strictly outside the game repository and shipped release directory.",
            "Use per-build random obfuscation seeds and targeted symbol or container protection without bloating gameplay binaries.",
            "Use driverless OS file locks and post-stage integrity checks to protect Demo and launch windows against automated reverse engineering.",
            "Remove leftover localhost, 127.0.0.1, or staging development URLs from single-player builds.",
        ),
    ),
    DeploymentProfile.ONLINE: ProfileSpec(
        mode=DeploymentProfile.ONLINE.value,
        label_en="Multiplayer / With Server (Client + Server Boundary)",
        label_zh="联机 / 含服务端游戏（客户端 + 服务端边界）",
        summary=(
            "Multiplayer and server-backed game profile. Runs all local build hardening checks plus "
            "transport TLS, cleartext endpoint, and client-vs-server authority boundary checks."
        ),
        checklist=(
            "Client vs Server Boundary: Keep economy, currency, rewards, inventory, authentication, and matchmaking authoritative on your server.",
            "Transport Security: Require HTTPS/WSS for all non-localhost API, login, hot-update, and matchmaking endpoints, and never disable TLS certificate verification.",
            "Secret Isolation: Never ship admin keys, service-role credentials, or server .env files inside the client repository or packaged build.",
            "Client Hardening: Strip debug symbols and source maps, apply targeted anti-tamper and obfuscation, and verify packaged build integrity.",
        ),
    ),
}


def parse_deployment_profile(raw: str | DeploymentProfile | None) -> DeploymentProfile:
    """Strictly parse deployment profile; empty or None defaults to OFFLINE."""
    if isinstance(raw, DeploymentProfile):
        return raw
    if raw is None:
        return DeploymentProfile.OFFLINE
    if not isinstance(raw, str):
        raise GuardError(
            "Invalid deployment profile: expected 'offline' (single-player local, default) or 'online' (multiplayer with server)."
        )
    norm = raw.strip().lower()
    if norm in _PROFILE_ALIASES:
        return _PROFILE_ALIASES[norm]
    raise GuardError(
        f"Invalid deployment profile {raw!r}: expected 'offline' (single-player local, default) or 'online' (multiplayer with server)."
    )


def resolve_profile_flag(profile_val: str | None, mode_val: str | None) -> DeploymentProfile:
    p_raw = (profile_val or "").strip()
    m_raw = (mode_val or "").strip()
    if p_raw and m_raw:
        p1 = parse_deployment_profile(p_raw)
        p2 = parse_deployment_profile(m_raw)
        if p1 != p2:
            raise GuardError("Conflicting --profile and --mode values; specify only one.")
        return p1
    return parse_deployment_profile(p_raw or m_raw)


def profile_guidance(profile: DeploymentProfile | str | None) -> dict[str, Any]:
    norm = parse_deployment_profile(profile)
    return _PROFILE_REGISTRY[norm].to_dict()


_RE_OFFLINE_DEV_ENDPOINT = re.compile(
    r"""(?i)\b(?:https?|wss?)://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|(?:staging|dev|qa|preprod|sandbox)\.[a-z0-9.-]+|[a-z0-9.-]+\.(?:local|internal|lan))(?::\d+)?(?:/[^\s"'<>]*)?"""
)
_RE_ONLINE_CLEARTEXT_URL = re.compile(
    r"""(?i)\b(?:http|ws)://([a-z0-9.-]+)(?::\d+)?(?:/[^\s"'<>]*)?"""
)
_RE_ONLINE_INSECURE_TLS = re.compile(
    r"""(?i)(?:InsecureSkipVerify\s*[:=]\s*true|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['"]?0['"]?|rejectUnauthorized\s*:\s*false|ServerCertificateValidationCallback\s*(?:\+?=)\s*[^;\r\n]*=>\s*true|ValidateCertificate\s*\([^)]*\)\s*=>\s*true|usesCleartextTraffic\s*=\s*["']?true["']?|CURLOPT_SSL_VERIFYPEER\s*,\s*0|TLSOptions\.client_unsafe\s*\(|verify\s*=\s*False\b)"""
)
_RE_ONLINE_ADMIN_KEY = re.compile(
    r"""(?i)\b(?:service[_-]?role[_-]?key|supabase[_-]?service[_-]?role|admin[_-]?api[_-]?key|admin[_-]?secret|server[_-]?secret|master[_-]?key|jwt[_-]?secret|database[_-]?url|redis[_-]?url)\b["']?\s*[:=]\s*["'][^"'\r\n]{4,}["']|\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s"'<>]+"""
)

_PROFILE_TEXT_EXTS = {
    ".cs", ".cpp", ".c", ".h", ".hpp", ".py", ".lua", ".ini", ".cfg", ".json",
    ".yaml", ".yml", ".xml", ".txt", ".config", ".ts", ".js", ".mjs", ".cjs",
    ".gd", ".gml", ".manifest", ".properties",
}

_BENIGN_CLEARTEXT_HOSTS = {
    "localhost", "127.0.0.1", "0.0.0.0", "www.w3.org", "w3.org",
    "schemas.microsoft.com", "schemas.android.com", "schemas.openxmlformats.org",
    "ns.adobe.com", "purl.org", "xml.org", "example.com", "www.example.com",
    "unity3d.com", "docs.unity3d.com", "unrealengine.com", "godotengine.org",
}


def _is_benign_cleartext_host(host: str) -> bool:
    h = host.strip().lower()
    if h in _BENIGN_CLEARTEXT_HOSTS:
        return True
    return h.endswith((".w3.org", ".example.com", ".invalid"))


def _is_profile_scan_file(path: Path) -> bool:
    if path.suffix.lower() in _PROFILE_TEXT_EXTS:
        return True
    base = path.name.lower()
    return hygiene.is_env_leak_name(base) or base in ("androidmanifest.xml", "project.godot")


def scan_profile_findings(
    profile: DeploymentProfile | str | None,
    project_root: Path,
    source_roots: list[Path],
    build_dir: Path | None = None,
    skip_dirs: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Scan source roots and optional build directory for DeploymentProfile-specific findings."""
    norm = parse_deployment_profile(profile)
    excluded = {d.casefold() for d in (skip_dirs or set())}

    dev_endpoints: list[dict[str, Any]] = []
    cleartext_hits: list[dict[str, Any]] = []
    insecure_tls_hits: list[dict[str, Any]] = []
    authority_hits: list[dict[str, Any]] = []

    def scan_tree(base_root: Path, scope_label: str, roots: list[Path], excl: set[str]) -> None:
        for root in roots:
            if not root.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if d.casefold() not in excl)
                for fn in sorted(filenames):
                    fp = Path(dirpath) / fn
                    if fp.is_symlink():
                        continue
                    rel = fp.relative_to(base_root).as_posix()
                    base_lower = fn.lower()
                    if norm == DeploymentProfile.ONLINE and hygiene.is_env_leak_name(base_lower):
                        authority_hits.append({
                            "scope": scope_label,
                            "file": rel,
                            "line": 0,
                            "rule": "server-env-file-in-client",
                        })
                    if not _is_profile_scan_file(fp):
                        continue
                    try:
                        st = fp.stat()
                        if st.st_size > 2_000_000:
                            continue
                        text = fp.read_text(encoding="utf-8-sig", errors="replace")
                    except OSError:
                        continue
                    for ln, line in enumerate(text.splitlines(), 1):
                        if norm == DeploymentProfile.OFFLINE:
                            if _RE_OFFLINE_DEV_ENDPOINT.search(line):
                                dev_endpoints.append({
                                    "scope": scope_label,
                                    "file": rel,
                                    "line": ln,
                                    "rule": "leftover-dev-endpoint",
                                })
                            continue
                        for m in _RE_ONLINE_CLEARTEXT_URL.finditer(line):
                            host = m.group(1)
                            if not _is_benign_cleartext_host(host):
                                cleartext_hits.append({
                                    "scope": scope_label,
                                    "file": rel,
                                    "line": ln,
                                    "host": host.lower(),
                                    "rule": "cleartext-endpoint",
                                })
                                break
                        if _RE_ONLINE_INSECURE_TLS.search(line):
                            insecure_tls_hits.append({
                                "scope": scope_label,
                                "file": rel,
                                "line": ln,
                                "rule": "insecure-tls-bypass",
                            })
                        if _RE_ONLINE_ADMIN_KEY.search(line):
                            authority_hits.append({
                                "scope": scope_label,
                                "file": rel,
                                "line": ln,
                                "rule": "client-embedded-admin-or-service-credential",
                            })

    scan_tree(project_root, "project", source_roots, excluded)
    if build_dir is not None and build_dir.is_dir():
        scan_tree(build_dir, "build", [build_dir], set())

    for bucket in (dev_endpoints, cleartext_hits, insecure_tls_hits, authority_hits):
        bucket.sort(key=lambda item: (item["file"], item["line"]))

    findings: list[dict[str, Any]] = []
    if norm == DeploymentProfile.OFFLINE:
        if dev_endpoints:
            findings.append({
                "id": "OFFLINE_LEFTOVER_DEV_ENDPOINT",
                "status": "review",
                "category": "offline_profile",
                "title": "Leftover localhost or staging development URLs in single-player build",
                "detail": "Remove leftover localhost, 127.0.0.1, or staging endpoints before shipping a pure single-player offline build.",
                "evidence": dev_endpoints,
            })
        return findings

    if cleartext_hits:
        findings.append({
            "id": "ONLINE_CLEARTEXT_ENDPOINT",
            "status": "fail",
            "category": "online_transport",
            "title": "Cleartext HTTP/WS endpoint detected in multiplayer build",
            "detail": "Non-localhost http:// or ws:// API, login, hot-update, or matchmaking endpoints expose traffic to interception and tampering. Switch all production endpoints to HTTPS or WSS.",
            "evidence": cleartext_hits,
        })
    if insecure_tls_hits:
        findings.append({
            "id": "ONLINE_INSECURE_TLS",
            "status": "fail",
            "category": "online_transport",
            "title": "TLS certificate verification bypass detected",
            "detail": "Disabling TLS verification (InsecureSkipVerify, NODE_TLS_REJECT_UNAUTHORIZED=0, rejectUnauthorized: false, always-true ServerCertificateValidationCallback, or usesCleartextTraffic=true) breaks transport security. Remove bypasses before shipping.",
            "evidence": insecure_tls_hits,
        })

    boundary_detail = (
        "Client vs Server Boundary Checklist (online profile): keep economy, rewards, currency, "
        "authentication, and matchmaking authoritative on your server; keep symbol stripping, "
        "key isolation, and anti-tamper in the client build."
    )
    if authority_hits:
        boundary_detail = (
            "Detected client-embedded admin/service-role credentials or server .env files inside client scope (values redacted). "
            "Move all privileged keys and server configs off the client. " + boundary_detail
        )
    findings.append({
        "id": "ONLINE_CLIENT_AUTHORITY_RISK",
        "status": "review",
        "category": "online_boundary",
        "title": "Multiplayer client vs server authority boundary review",
        "detail": boundary_detail,
        "evidence": authority_hits,
    })
    return findings
