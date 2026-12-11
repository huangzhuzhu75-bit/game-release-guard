"""Typed deployment profile domain model: one-click auto-detect (default) + offline/online override."""
from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from . import hygiene
from .operations import GuardError

MAX_DETECTED_SIGNALS = 8


class DeploymentProfile(str, Enum):
    AUTO = "auto"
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


@dataclass(frozen=True)
class ProfileResolution:
    requested: DeploymentProfile
    active: DeploymentProfile
    source: str
    detected_signals: tuple[str, ...]
    guidance: dict[str, Any]
    update_channel_detected: bool = False
    update_channel_kind: str = "none"
    update_channel_signals: tuple[str, ...] = ()
    update_channel_guidance: str = ""

    def fields(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "requested_profile": self.requested.value,
            "deployment_profile": self.active.value,
            "profile_source": self.source,
            "profile_detected_signals": list(self.detected_signals),
            "update_channel_detected": self.update_channel_detected,
            "update_channel_kind": self.update_channel_kind,
            "update_channel_signals": list(self.update_channel_signals),
            "profile_guidance": self.guidance,
        }
        if self.update_channel_guidance:
            out["update_channel_guidance"] = self.update_channel_guidance
        return out


_PROFILE_ALIASES: dict[str, DeploymentProfile] = {
    "": DeploymentProfile.AUTO,
    "auto": DeploymentProfile.AUTO,
    "detect": DeploymentProfile.AUTO,
    "auto-detect": DeploymentProfile.AUTO,
    "auto_detect": DeploymentProfile.AUTO,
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
            "Pure single-player local build profile (zero game server required). "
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
    """Strictly parse deployment profile; empty or None defaults to AUTO."""
    if isinstance(raw, DeploymentProfile):
        return raw
    if raw is None:
        return DeploymentProfile.AUTO
    if not isinstance(raw, str):
        raise GuardError(
            "Invalid deployment profile: expected 'auto' (default, one-click auto-detect), 'offline' (single-player local), or 'online' (multiplayer with server)."
        )
    norm = raw.strip().lower()
    if norm in _PROFILE_ALIASES:
        return _PROFILE_ALIASES[norm]
    raise GuardError(
        f"Invalid deployment profile {raw!r}: expected 'auto' (default, one-click auto-detect), 'offline' (single-player local), or 'online' (multiplayer with server)."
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
    spec = _PROFILE_REGISTRY.get(norm, _PROFILE_REGISTRY[DeploymentProfile.OFFLINE])
    return spec.to_dict()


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

_RE_AUTO_ENDPOINT_URL = re.compile(
    r"""(?i)\b(https?|wss?)://([a-z0-9.-]+)(?::\d+)?(/[^\s"'<>]*)?"""
)
_RE_ENDPOINT_HOST_HINT = re.compile(
    r"""(?i)(?:^|\.)(?:api|auth|login|match|matchmaking|lobby|game|server|gateway|ws|wss|patch|update|hotupdate|hot-update|backend|rpc|multiplayer|realtime|play|cdn|sync|leaderboard|store|shop|pay)\."""
)
_RE_ENDPOINT_PATH_HINT = re.compile(
    r"""(?i)/(?:api|v[1-9]|login|auth|token|session|match|matchmaking|lobby|room|join|rpc|graphql|ws|socket|update|hotupdate|hot-update|patch|manifest|leaderboard|save|sync|shop|store|pay|purchase|inventory|player|account|telemetry|analytics)(?:/|$|\?)"""
)
_RE_OFFLINE_MP_PEER = re.compile(r"(?i)\bOfflineMultiplayerPeer\b")

_MULTIPLAYER_SIGNAL_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Mirror", re.compile(r"""(?i)(?:\busing\s+Mirror\b|\bMirror\.(?:Network\w*|Transport|Authenticators|SimpleWeb)\b|\bNetworkBehaviour\b|\bcom\.vis2k\.mirror\b|["']Mirror["'])""")),
    ("FishNet", re.compile(r"(?i)\bFishNet\b")),
    ("Photon", re.compile(r"(?i)\b(?:Photon\.Pun|Photon\.Realtime|PhotonNetwork|PhotonView|com\.exitgames\.photon|Photon)\b")),
    ("Unity.Netcode", re.compile(r"(?i)\b(?:Unity\.Netcode|com\.unity\.netcode(?:\.gameobjects)?)\b")),
    ("Nakama", re.compile(r"(?i)\bNakama\b")),
    ("PlayFab", re.compile(r"(?i)\bPlayFab\b")),
    ("SteamNetworkingSockets", re.compile(r"(?i)\b(?:SteamNetworkingSockets|ISteamNetworkingSockets)\b")),
    ("EpicOnlineServices", re.compile(r"(?i)\b(?:EpicOnlineServices|Epic\.OnlineServices)\b")),
    ("ENetMultiplayerPeer", re.compile(r"(?i)\bENetMultiplayerPeer\b")),
    ("WebSocketPeer", re.compile(r"(?i)\bWebSocketPeer\b")),
    ("MultiplayerPeer", re.compile(r"(?i)\b(?:MultiplayerPeer|SceneMultiplayer)\b")),
    ("OnlineSubsystem", re.compile(r"(?i)\bOnlineSubsystem\w*\b")),
    ("SocketIO", re.compile(r"(?i)\b(?:SocketIO|SocketIOClient|socket\.io)\b")),
    ("DedicatedServer", re.compile(r"(?i)\bDedicatedServer\b")),
    ("WebSocket", re.compile(r"(?i)\b(?:ClientWebSocket|WebSocketSharp|WebSocket)\b")),
)

_RE_UPDATE_REMOTE_URL = re.compile(r"""(?i)\bhttps?://([a-z0-9.-]+)(?::\d+)?(?:/[^\s"'<>]*)?""")
_RE_ADDRESSABLES_CATALOG = re.compile(
    r"(?i)\b(?:Addressables\.(?:CheckForCatalogUpdates|UpdateCatalogs|LoadContentCatalogAsync)|ContentCatalogData|RemoteLoadPath|Addressables)\b"
)
_RE_ASSETBUNDLE_REMOTE = re.compile(
    r"(?i)\b(?:UnityWebRequestAssetBundle|AssetBundle\.LoadFrom|LoadFromCacheOrDownload|AssetBundle)\b"
)
_RE_CATALOG_FILENAME = re.compile(r"(?i)^catalog_[a-z0-9._-]+\.(?:json|hash)$")
_THIRD_PARTY_UPDATER_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("hot-update", re.compile(r"(?i)(?:\bhot[-_]?update\b|\bjsb\.AssetsManager\b|\bAssetsManagerEx\b)")),
    ("PatchDownloader", re.compile(r"(?i)\b(?:PatchDownloader|PatchManager|UpdateDownloader|DownloadPatch|ApplyPatch|HotfixManager|WinSparkle|Squirrel\.Windows|AutoUpdater)\b")),
    ("project.manifest", re.compile(r"(?i)\bproject\.manifest\b")),
    ("version.manifest", re.compile(r"(?i)\bversion\.manifest\b")),
)
_PLATFORM_STEAM_UPDATER_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("SteamAutoUpdate", re.compile(r"(?i)\b(?:SteamAutoUpdate|MarkContentCorrupt|BIsDlcInstalled|GetAppBuildId)\b")),
)

_PROFILE_TEXT_EXTS = {
    ".cs", ".cpp", ".c", ".h", ".hpp", ".py", ".lua", ".ini", ".cfg", ".json",
    ".yaml", ".yml", ".xml", ".txt", ".config", ".ts", ".js", ".mjs", ".cjs",
    ".gd", ".gml", ".manifest", ".properties", ".uproject", ".yyp", ".csproj", ".asmdef",
}

_BENIGN_REFERENCE_HOSTS = {
    "localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]",
    "www.w3.org", "w3.org",
    "schemas.microsoft.com", "schemas.android.com", "schemas.openxmlformats.org", "schemas.xmlsoap.org",
    "ns.adobe.com", "purl.org", "xml.org", "xmlpull.org",
    "github.com", "www.github.com", "raw.githubusercontent.com", "gist.github.com", "gitlab.com", "bitbucket.org",
    "unity3d.com", "docs.unity3d.com", "unity.com", "docs.unity.com",
    "unrealengine.com", "docs.unrealengine.com", "epicgames.com",
    "godotengine.org", "docs.godotengine.org",
    "cocos.com", "docs.cocos.com", "cocos2d-x.org",
    "gamemaker.io", "manual.gamemaker.io", "yoyogames.com",
    "apache.org", "www.apache.org", "opensource.org", "www.opensource.org",
    "creativecommons.org", "gnu.org", "www.gnu.org", "mozilla.org", "www.mozilla.org",
    "spdx.org", "mit-license.org", "unlicense.org",
    "example.com", "www.example.com", "example.org", "www.example.org", "example.net", "www.example.net",
    "steampowered.com", "store.steampowered.com", "steamcommunity.com",
    "discord.gg", "discord.com", "twitter.com", "x.com", "youtube.com", "youtu.be",
    "itch.io", "reddit.com", "wikipedia.org",
}

_BENIGN_REFERENCE_SUFFIXES = (
    ".w3.org", ".unity3d.com", ".unity.com", ".unrealengine.com", ".godotengine.org",
    ".cocos.com", ".gamemaker.io", ".yoyogames.com", ".apache.org", ".opensource.org",
    ".github.com", ".githubusercontent.com", ".example.com", ".example.org", ".example.net",
    ".local", ".internal", ".lan",
)


def _is_benign_reference_host(host: str) -> bool:
    h = host.strip().lower()
    if h in _BENIGN_REFERENCE_HOSTS:
        return True
    return h.endswith(_BENIGN_REFERENCE_SUFFIXES)


_FONT_LICENSE_REFERENCE = re.compile(
    r"^[ \t]*This license is copied below, and is also available with a FAQ at:"
    r"[ \t]*https?://scripts\.sil\.org/OFL[ \t]*\r?$",
    re.IGNORECASE | re.MULTILINE,
)


def _profile_scan_text(path: Path, text: str) -> str:
    name = path.name.lower()
    if (name == "ofl.txt" or name.endswith(" - ofl.txt")) and "sil open font license" in text.lower():
        return _FONT_LICENSE_REFERENCE.sub("", text)
    return text


def _is_profile_scan_file(path: Path) -> bool:
    if path.suffix.lower() in _PROFILE_TEXT_EXTS:
        return True
    base = path.name.lower()
    return hygiene.is_env_leak_name(base) or base in ("androidmanifest.xml", "project.godot")


def detect_multiplayer_signals(
    project_root: Path,
    source_roots: list[Path],
    build_dir: Path | None = None,
    skip_dirs: set[str] | None = None,
) -> list[str]:
    """Read-only fast scan for multiplayer SDKs and non-localhost server endpoints."""
    excluded = {d.casefold() for d in (skip_dirs or set())}
    seen: set[str] = set()
    signals: list[str] = []

    def record(rel: str, sig: str) -> None:
        entry = f"{rel}: {sig}"
        if entry not in seen:
            seen.add(entry)
            signals.append(entry)

    def scan_file(base_root: Path, fp: Path) -> None:
        if fp.is_symlink() or not _is_profile_scan_file(fp):
            return
        try:
            st = fp.stat()
            if st.st_size > 2_000_000:
                return
            text = _profile_scan_text(fp, fp.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            return
        try:
            rel = fp.relative_to(base_root).as_posix()
        except ValueError:
            rel = fp.name
        for line in text.splitlines():
            for label, pattern in _MULTIPLAYER_SIGNAL_RULES:
                if pattern.search(line):
                    if label == "MultiplayerPeer" and _RE_OFFLINE_MP_PEER.search(line):
                        continue
                    record(rel, label)
            for m in _RE_AUTO_ENDPOINT_URL.finditer(line):
                scheme = m.group(1).lower()
                host = m.group(2).lower()
                path_part = (m.group(3) or "").lower()
                if _is_benign_reference_host(host):
                    continue
                if scheme in ("ws", "wss", "http"):
                    record(rel, f"endpoint {scheme}://{host}")
                elif _RE_ENDPOINT_HOST_HINT.search(host) or _RE_ENDPOINT_PATH_HINT.search(path_part):
                    record(rel, f"endpoint https://{host}")

    def scan_tree(base_root: Path, roots: list[Path], excl: set[str]) -> None:
        for root in roots:
            if not root.exists():
                continue
            if root.is_file():
                scan_file(base_root, root)
                continue
            if not root.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if d.casefold() not in excl)
                for fn in sorted(filenames):
                    scan_file(base_root, Path(dirpath) / fn)

    scan_tree(project_root, source_roots, excluded)
    if build_dir is not None and build_dir.is_dir():
        scan_tree(build_dir, [build_dir], set())

    signals.sort()
    return signals[:MAX_DETECTED_SIGNALS]


def detect_update_channel_signals(
    project_root: Path,
    source_roots: list[Path],
    build_dir: Path | None = None,
    skip_dirs: set[str] | None = None,
) -> tuple[bool, str, list[str], str]:
    """Read-only fast scan for game patch / hot-update channels and SteamAutoUpdate."""
    excluded = {d.casefold() for d in (skip_dirs or set())}
    seen: set[str] = set()
    signals: list[str] = []
    has_third_party = False
    has_steam = False

    def record(rel: str, sig: str, third_party: bool) -> None:
        nonlocal has_third_party, has_steam
        entry = f"{rel}: {sig}"
        if entry not in seen:
            seen.add(entry)
            signals.append(entry)
        if third_party:
            has_third_party = True
        else:
            has_steam = True

    def line_has_remote_url(line: str) -> bool:
        for m in _RE_UPDATE_REMOTE_URL.finditer(line):
            if not _is_benign_reference_host(m.group(1)):
                return True
        return False

    def scan_file(base_root: Path, fp: Path) -> None:
        if fp.is_symlink():
            return
        try:
            rel = fp.relative_to(base_root).as_posix()
        except ValueError:
            rel = fp.name
        base_lower = fp.name.lower()
        if base_lower == "project.manifest":
            record(rel, "project.manifest (hot-update manifest)", True)
        elif base_lower == "version.manifest":
            record(rel, "version.manifest (hot-update version manifest)", True)
        elif _RE_CATALOG_FILENAME.fullmatch(base_lower):
            record(rel, "Addressables remote catalog artifact", True)
        if not _is_profile_scan_file(fp):
            return
        try:
            st = fp.stat()
            if st.st_size > 2_000_000:
                return
            text = _profile_scan_text(fp, fp.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            return
        file_has_addr = False
        file_has_ab = False
        file_has_remote = False
        for line in text.splitlines():
            for label, pattern in _THIRD_PARTY_UPDATER_RULES:
                if pattern.search(line):
                    record(rel, f"{label} (third-party updater)", True)
            for label, pattern in _PLATFORM_STEAM_UPDATER_RULES:
                if pattern.search(line):
                    record(rel, f"{label} (platform Steam updater)", False)
            has_url = line_has_remote_url(line)
            if has_url:
                file_has_remote = True
            if _RE_ADDRESSABLES_CATALOG.search(line):
                file_has_addr = True
                low = line.lower()
                if has_url or any(k in low for k in ("checkforcatalogupdates", "updatecatalogs", "remoteloadpath", "loadcontentcatalogasync")):
                    record(rel, "Addressables remote catalog", True)
            if _RE_ASSETBUNDLE_REMOTE.search(line):
                file_has_ab = True
                low = line.lower()
                if has_url or any(k in low for k in ("unitywebrequestassetbundle", "loadfromcacheordownload")):
                    record(rel, "AssetBundle remote URL", True)
        if file_has_addr and file_has_remote:
            record(rel, "Addressables remote catalog", True)
        if file_has_ab and file_has_remote:
            record(rel, "AssetBundle remote URL", True)

    def scan_tree(base_root: Path, roots: list[Path], excl: set[str]) -> None:
        for root in roots:
            if not root.exists():
                continue
            if root.is_file():
                scan_file(base_root, root)
                continue
            if not root.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if d.casefold() not in excl)
                for fn in sorted(filenames):
                    scan_file(base_root, Path(dirpath) / fn)

    scan_tree(project_root, source_roots, excluded)
    if build_dir is not None and build_dir.is_dir():
        scan_tree(build_dir, [build_dir], set())

    signals.sort()
    signals = signals[:MAX_DETECTED_SIGNALS]
    if has_third_party and has_steam:
        kind = "mixed"
        guidance = (
            "Detected both SteamAutoUpdate and third-party game patch / hot-update channel signals. "
            "Enforce HTTPS transport and verify every downloaded patch manifest and DLC bundle offline with "
            "an external Ed25519 signature + SHA-256 hash before applying so single-player or online clients cannot be hijacked."
        )
    elif has_third_party:
        kind = "third_party_hot_update"
        guidance = (
            "Detected third-party game patch / hot-update channel signals. "
            "Enforce HTTPS transport and verify every downloaded manifest and patch/DLC payload offline with "
            "an external Ed25519 public key + SHA-256 hashes before applying so single-player or online clients cannot be hijacked."
        )
    elif has_steam:
        kind = "platform_steam"
        guidance = (
            "Detected Steam platform-managed update signal (SteamAutoUpdate). "
            "No third-party patch downloader was detected; still run grg patch-check and verify build hygiene "
            "before uploading each depot update to SteamPipe."
        )
    else:
        kind = "none"
        guidance = ""
    return bool(signals), kind, signals, guidance


def update_channel_finding(res: ProfileResolution) -> dict[str, Any] | None:
    if not res.update_channel_detected:
        return None
    title = (
        "Platform-managed Steam update channel detected (SteamAutoUpdate)"
        if res.update_channel_kind == "platform_steam"
        else "Game patch / hot-update channel detected (HTTPS + Ed25519 verification advised)"
    )
    return {
        "id": "UPDATE_CHANNEL_SECURITY_REVIEW",
        "status": "review",
        "category": "update_channel",
        "title": title,
        "detail": res.update_channel_guidance,
        "evidence": list(res.update_channel_signals),
    }


def resolve_effective_profile(
    requested: DeploymentProfile | str | None,
    project_root: Path,
    source_roots: list[Path],
    build_dir: Path | None = None,
    skip_dirs: set[str] | None = None,
) -> ProfileResolution:
    """Resolve requested profile (auto/offline/online) into an active profile and metadata."""
    norm = parse_deployment_profile(requested)
    if norm in (DeploymentProfile.OFFLINE, DeploymentProfile.ONLINE):
        return ProfileResolution(
            requested=norm,
            active=norm,
            source="manual",
            detected_signals=(),
            guidance=profile_guidance(norm),
        )
    signals = detect_multiplayer_signals(project_root, source_roots, build_dir, skip_dirs)
    upd_det, upd_kind, upd_sigs, upd_guid = detect_update_channel_signals(project_root, source_roots, build_dir, skip_dirs)
    active = DeploymentProfile.ONLINE if signals else DeploymentProfile.OFFLINE
    return ProfileResolution(
        requested=DeploymentProfile.AUTO,
        active=active,
        source="auto",
        detected_signals=tuple(signals),
        guidance=profile_guidance(active),
        update_channel_detected=upd_det,
        update_channel_kind=upd_kind,
        update_channel_signals=tuple(upd_sigs),
        update_channel_guidance=upd_guid,
    )


def scan_profile_findings(
    profile: DeploymentProfile | str | None,
    project_root: Path,
    source_roots: list[Path],
    build_dir: Path | None = None,
    skip_dirs: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Scan source roots and optional build directory for concrete DeploymentProfile findings."""
    norm = parse_deployment_profile(profile)
    if norm == DeploymentProfile.AUTO:
        norm = resolve_effective_profile(norm, project_root, source_roots, build_dir, skip_dirs).active
    excluded = {d.casefold() for d in (skip_dirs or set())}

    dev_endpoints: list[dict[str, Any]] = []
    cleartext_hits: list[dict[str, Any]] = []
    insecure_tls_hits: list[dict[str, Any]] = []
    authority_hits: list[dict[str, Any]] = []

    def scan_file(base_root: Path, scope_label: str, fp: Path) -> None:
        if fp.is_symlink():
            return
        try:
            rel = fp.relative_to(base_root).as_posix()
        except ValueError:
            rel = fp.name
        base_lower = fp.name.lower()
        if norm == DeploymentProfile.ONLINE and hygiene.is_env_leak_name(base_lower):
            authority_hits.append({
                "scope": scope_label,
                "file": rel,
                "line": 0,
                "rule": "server-env-file-in-client",
            })
        if not _is_profile_scan_file(fp):
            return
        try:
            st = fp.stat()
            if st.st_size > 2_000_000:
                return
            text = _profile_scan_text(fp, fp.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            return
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
                if not _is_benign_reference_host(host):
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

    def scan_tree(base_root: Path, scope_label: str, roots: list[Path], excl: set[str]) -> None:
        for root in roots:
            if not root.exists():
                continue
            if root.is_file():
                scan_file(base_root, scope_label, root)
                continue
            if not root.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if d.casefold() not in excl)
                for fn in sorted(filenames):
                    scan_file(base_root, scope_label, Path(dirpath) / fn)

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
