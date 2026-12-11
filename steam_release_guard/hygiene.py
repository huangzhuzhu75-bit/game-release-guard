"""Clean-room Shannon entropy literal screening, build hygiene checks, and exposure summaries."""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

HIGH_ENTROPY_MIN_LEN = 16
HIGH_ENTROPY_MAX_LEN = 512
HIGH_ENTROPY_THRESHOLD = 4.0
INLINE_SOURCEMAP_SCAN_MAX_BYTES = 512 * 1024

_RE_QUOTED_DOUBLE = re.compile(r'"([^"\\\r\n]{16,512})"')
_RE_QUOTED_SINGLE = re.compile(r"'([^'\\\r\n]{16,512})'")
_RE_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_RE_WIN_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_RE_ISO_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_RE_DOTTED_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)+$")
_RE_PLAIN_IDENT = re.compile(r"^[A-Za-z0-9_.-]+$")

_NON_SECRET_PATH_PREFIXES = (
    "assets/", "content/", "packages/", "projectsettings/", "config/", "resources/",
    "scripts/", "scenes/", "prefabs/", "textures/", "materials/", "audio/", "./", "../", "/",
)
_NON_SECRET_FILE_EXTS = {
    ".png", ".jpg", ".jpeg", ".webp", ".svg", ".ogg", ".wav", ".mp3", ".json", ".xml",
    ".yaml", ".yml", ".ini", ".cfg", ".cs", ".cpp", ".h", ".hpp", ".ts", ".js",
    ".mjs", ".cjs", ".gd", ".gml", ".tscn", ".tres", ".prefab", ".unity", ".uasset", ".umap",
    ".mat", ".shader", ".fbx", ".glb", ".gltf", ".ttf", ".otf", ".dll", ".exe", ".so",
    ".dylib", ".pck", ".pak", ".map", ".txt", ".md", ".html", ".css",
}
_INLINE_MAP_EXTS = {".js", ".mjs", ".cjs", ".css"}
_PRIVATE_KEY_EXTS = {".pem", ".key", ".p8", ".p12", ".pfx"}


def shannon_entropy(text: str) -> float:
    """Compute Shannon entropy in bits per character."""
    n = len(text)
    if n == 0:
        return 0.0
    counts = Counter(text)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def _is_high_entropy_candidate(lit: str) -> tuple[float, bool]:
    n = len(lit)
    if n < HIGH_ENTROPY_MIN_LEN or n > HIGH_ENTROPY_MAX_LEN:
        return 0.0, False
    if any(ch.isspace() for ch in lit):
        return 0.0, False
    low = lit.lower()
    if "://" in low or low.startswith(("data:", "mailto:", "urn:")):
        return 0.0, False
    if _RE_UUID.match(lit) or _RE_WIN_DRIVE.match(lit) or _RE_ISO_TIME.match(lit):
        return 0.0, False
    if "\\" in lit or lit.count("/") >= 2:
        return 0.0, False
    if low.startswith(_NON_SECRET_PATH_PREFIXES):
        return 0.0, False
    if Path(lit).suffix.lower() in _NON_SECRET_FILE_EXTS:
        return 0.0, False
    if _RE_DOTTED_IDENT.match(lit):
        return 0.0, False

    has_lower = any("a" <= ch <= "z" for ch in lit)
    has_upper = any("A" <= ch <= "Z" for ch in lit)
    has_digit = any("0" <= ch <= "9" for ch in lit)
    has_symbol = any(not (("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9")) for ch in lit)
    if not has_digit and _RE_PLAIN_IDENT.match(lit):
        return 0.0, False
    classes = int(has_lower) + int(has_upper) + int(has_digit) + int(has_symbol)
    if classes < 3 and not (has_digit and (has_lower or has_upper) and has_symbol):
        return 0.0, False
    ent = shannon_entropy(lit)
    if ent < HIGH_ENTROPY_THRESHOLD:
        return 0.0, False
    return round(ent, 2), True


def find_high_entropy_literal(line: str) -> tuple[int, float] | None:
    """Return (length, rounded_entropy) for the highest-entropy quoted literal on line, never the value."""
    best: tuple[int, float] | None = None
    for regex in (_RE_QUOTED_DOUBLE, _RE_QUOTED_SINGLE):
        for match in regex.finditer(line):
            lit = match.group(1)
            ent, ok = _is_high_entropy_candidate(lit)
            if ok and (best is None or ent > best[1]):
                best = (len(lit), ent)
    return best


def is_env_leak_name(base_lower: str) -> bool:
    if base_lower == ".env":
        return True
    if base_lower.startswith(".env."):
        return not base_lower.endswith((".example", ".sample", ".template", ".dist"))
    return False


def is_sourcemap_path(rel_posix: str) -> bool:
    return Path(rel_posix).name.lower().endswith(".map")


def has_inline_sourcemap(full_path: Path) -> bool:
    if full_path.suffix.lower() not in _INLINE_MAP_EXTS:
        return False
    try:
        size = full_path.stat().st_size
        needle = b"sourcemappingurl=data:"
        with full_path.open("rb") as handle:
            if size <= INLINE_SOURCEMAP_SCAN_MAX_BYTES:
                return needle in handle.read(INLINE_SOURCEMAP_SCAN_MAX_BYTES).lower()
            half = INLINE_SOURCEMAP_SCAN_MAX_BYTES // 2
            if needle in handle.read(half).lower():
                return True
            handle.seek(max(0, size - half))
            return needle in handle.read(half).lower()
    except OSError:
        return False


def build_hygiene_kinds(rel_posix: str, full_path: Path) -> tuple[str, str]:
    """Return independent development artifact and symbol/map classifications."""
    lower_rel = rel_posix.lower()
    base_lower = Path(rel_posix).name.lower()
    _, dot, suffix = base_lower.rpartition(".")
    ext = dot + suffix if dot else ""
    artifact = ""
    if "/.git/" in f"/{lower_rel}/":
        artifact = "git_dir"
    elif is_env_leak_name(base_lower):
        artifact = "dotenv"
    elif base_lower in ("id_rsa", "id_ed25519") or ext in _PRIVATE_KEY_EXTS:
        artifact = "private_key_file"

    symbol = ""
    if is_sourcemap_path(rel_posix):
        symbol = "sourcemap"
    elif ext in (".pdb", ".dwp") or ".dsym/" in f"/{lower_rel}/" or base_lower.endswith(".dsym"):
        symbol = "debug_symbol"
    elif ext in _INLINE_MAP_EXTS and has_inline_sourcemap(full_path):
        symbol = "inline_sourcemap"
    return artifact, symbol


def classify_build_hygiene(rel_posix: str, full_path: Path) -> str:
    artifact, symbol = build_hygiene_kinds(rel_posix, full_path)
    return artifact or symbol


def make_recon_exposure(
    *,
    exposed_scripts_count: int,
    metadata_exposed: bool,
    metadata_detail: str,
    symbol_and_sourcemap_leaks: int,
    hygiene_leaks: int,
    secret_and_entropy_hits: int,
    container_protection_status: str,
    boundary_note: str,
) -> dict[str, Any]:
    return {
        "exposed_scripts_count": exposed_scripts_count,
        "metadata_exposed": metadata_exposed,
        "metadata_detail": metadata_detail,
        "symbol_and_sourcemap_leaks": symbol_and_sourcemap_leaks,
        "hygiene_leaks": hygiene_leaks,
        "secret_and_entropy_hits": secret_and_entropy_hits,
        "container_protection_status": container_protection_status,
        "boundary_note": boundary_note,
    }
