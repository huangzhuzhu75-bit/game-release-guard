"""Opt-in tool self-update check against GitHub Releases API (never runs on startup)."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import __version__

DEFAULT_RELEASES_API_URL = "https://api.github.com/repos/huangzhuzhu75-bit/game-release-guard/releases/latest"
DEFAULT_RELEASE_BASE_URL = "https://github.com/huangzhuzhu75-bit/game-release-guard/releases"
UPDATE_CHECK_TIMEOUT_SEC = 5


def _parse_semver(raw: str) -> tuple[int, int, int, str]:
    s = raw.strip()
    if s.startswith(("v", "V")):
        s = s[1:]
    if "+" in s:
        s = s.split("+", 1)[0]
    pre = ""
    if "-" in s:
        s, pre = s.split("-", 1)
    parts = s.split(".")
    if len(parts) < 2 or len(parts) > 3:
        raise ValueError(f"invalid semver {raw!r}")
    major = int(parts[0])
    minor = int(parts[1])
    patch = int(parts[2]) if len(parts) == 3 else 0
    if major < 0 or minor < 0 or patch < 0:
        raise ValueError(f"invalid semver {raw!r}")
    return major, minor, patch, pre


def compare_semver(a: str, b: str) -> int:
    """Compare semantic versions (with or without leading v). Returns -1, 0, or 1."""
    pa = _parse_semver(a)
    pb = _parse_semver(b)
    if pa[:3] != pb[:3]:
        return -1 if pa[:3] < pb[:3] else 1
    if pa[3] == pb[3]:
        return 0
    if pa[3] == "":
        return 1
    if pb[3] == "":
        return -1
    return -1 if pa[3] < pb[3] else 1


def _normalize_tag(v: str) -> str:
    s = v.strip()
    if not s:
        return ""
    if s.startswith(("v", "V")):
        return "v" + s[1:]
    return "v" + s


def check_for_update(current_version: str = "", api_url: str = "") -> dict[str, Any]:
    """Explicitly opt-in check for newer Game Release Guard releases.

    Never called on startup. Respects HTTP_PROXY / HTTPS_PROXY via urllib's
    default ProxyHandler and enforces a 5-second timeout.
    """
    cur = (current_version or __version__).strip()
    cur_tag = _normalize_tag(cur)
    endpoint = (api_url or DEFAULT_RELEASES_API_URL).strip()

    def offline(reason: str) -> dict[str, Any]:
        return {
            "status": "OFFLINE",
            "current_version": cur_tag,
            "latest_version": "",
            "release_url": "",
            "sha256sums_url": "",
            "checked_online": True,
            "message": "Unable to reach update endpoint; continuing in offline mode.",
            "offline_reason": reason,
        }

    parsed = urllib.parse.urlparse(endpoint)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return offline("invalid update API URL")

    req = urllib.request.Request(
        endpoint,
        headers={
            "User-Agent": f"GameReleaseGuard/{cur_tag.lstrip('v')}",
            "Accept": "application/vnd.github+json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=UPDATE_CHECK_TIMEOUT_SEC) as resp:
            if getattr(resp, "status", 200) != 200:
                return offline(f"HTTP {resp.status} from release API")
            raw = resp.read(1024 * 1024)
    except urllib.error.HTTPError as exc:
        return offline(f"HTTP {exc.code} from release API")
    except Exception:
        return offline("network unreachable or timed out")

    try:
        data = json.loads(raw.decode("utf-8"))
        tag_name = str(data.get("tag_name") or "").strip()
        if not tag_name:
            return offline("invalid release metadata JSON")
        latest_tag = _normalize_tag(tag_name)
        cmp_val = compare_semver(latest_tag, cur_tag)
    except Exception:
        return offline("invalid or unparseable release metadata")

    release_url = str(data.get("html_url") or "").strip() or f"{DEFAULT_RELEASE_BASE_URL}/tag/{latest_tag}"
    sha_url = ""
    assets = data.get("assets")
    if isinstance(assets, list):
        for asset in assets:
            if isinstance(asset, dict) and str(asset.get("name") or "").strip().lower() == "sha256sums.txt":
                cand = str(asset.get("browser_download_url") or "").strip()
                if cand:
                    sha_url = cand
                    break
    if not sha_url:
        sha_url = f"{DEFAULT_RELEASE_BASE_URL}/download/{latest_tag}/SHA256SUMS.txt"

    if cmp_val > 0:
        return {
            "status": "UPDATE_AVAILABLE",
            "current_version": cur_tag,
            "latest_version": latest_tag,
            "release_url": release_url,
            "sha256sums_url": sha_url,
            "checked_online": True,
            "message": f"Update available: {cur_tag} -> {latest_tag}. Verify SHA256SUMS.txt before replacing your binary.",
        }
    return {
        "status": "UP_TO_DATE",
        "current_version": cur_tag,
        "latest_version": latest_tag,
        "release_url": release_url,
        "sha256sums_url": sha_url,
        "checked_online": True,
        "message": f"Game Release Guard {cur_tag} is up to date (latest: {latest_tag}).",
    }
