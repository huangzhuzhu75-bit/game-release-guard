"""Dependency-free project adapters, transactional changes and release inspection."""
from __future__ import annotations

import base64
import ctypes
import hashlib
import html
import json
import os
import re
import shutil
import stat
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, authenticode, hygiene, profile as deployment_profile
from .operations import GuardError, Operation, serialized

_WIN_GET_FILE_ATTRIBUTES = None
_WIN_GET_FINAL_PATH = None
if os.name == "nt":
    import nt as _nt
    from ctypes import wintypes as _wintypes
    _k32 = ctypes.WinDLL("kernel32.dll", winmode=0x800, use_last_error=True)
    _WIN_GET_FILE_ATTRIBUTES = _k32.GetFileAttributesW
    _WIN_GET_FILE_ATTRIBUTES.argtypes = [_wintypes.LPCWSTR]
    _WIN_GET_FILE_ATTRIBUTES.restype = _wintypes.DWORD
    _WIN_GET_FINAL_PATH = getattr(_nt, "_getfinalpathname", None)

STATE = ".steam-release-guard"
PACKAGING = "/Script/UnrealEd.ProjectPackagingSettings"
CRYPTO = "/Script/CryptoKeys.CryptoKeysSettings"
UNITY_ADAPTER = "Assets/SteamReleaseGuard/Editor/SteamReleaseGuardBuild.cs"
REPO = Path(__file__).resolve().parent.parent
SYMBOL_EXTENSIONS = {".pdb", ".mdb", ".debug", ".sym"}
RAW_EXTENSIONS = {
    ".wav", ".ogg", ".mp3", ".flac", ".aiff", ".fbx", ".obj", ".blend", ".gltf",
    ".glb", ".png", ".jpg", ".jpeg", ".tga", ".psd", ".exr", ".tif", ".dds",
}
SOURCE_EXTENSIONS = {".cs", ".cpp", ".c", ".h", ".hpp", ".py", ".lua"}
SOURCE_RULES = {
    "debug-menu": re.compile(r"\b(debugmenu|devmenu|debugconsole|devconsole)\b", re.I),
    "cheat-command": re.compile(r"\b(godmode|noclip|enablecheats|skip_level|levelskip|skipLevel)\b", re.I),
    "shipping-override": re.compile(r"\b(ALLOW_CONSOLE_IN_SHIPPING|bUseLoggingInShipping|bUseChecksInShipping)\b"),
    "unreal-exec": re.compile(r"UFUNCTION\s*\(\s*Exec\b|\bConsoleKeys\s*=", re.I),
}


@dataclass(frozen=True)
class Project:
    root: Path
    engine: str
    version: str
    descriptor: Path


@dataclass(frozen=True)
class Change:
    path: str
    data: bytes
    purpose: str
    before_sha256: str | None = None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def linked(path: Path) -> bool:
    # Python 3.10 has no is_junction(); include Windows reparse points there too.
    if _WIN_GET_FILE_ATTRIBUTES is not None:
        attrs = _WIN_GET_FILE_ATTRIBUTES(str(path))
        if attrs != 0xFFFFFFFF:
            return bool(attrs & 0x400)
        if ctypes.get_last_error() in (2, 3, 123):
            return False
    try:
        info = path.lstat()
        return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)
    except FileNotFoundError:
        return False


def local_path(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or not rel.parts or any(p in {"..", "."} for p in rel.parts):
        raise GuardError(f"Unsafe relative path: {relative}")
    current = root
    for part in rel.parts:
        current = current / part
        if linked(current):
            raise GuardError(f"Refusing a symlink/junction: {relative}")
    if not current.resolve().is_relative_to(root.resolve()):
        raise GuardError(f"Path escapes project: {relative}")
    return current


def _win_extended(text: str) -> str:
    if text.startswith("\\\\?\\"):
        return text
    return "\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text


def absolute_path(value: str | Path) -> Path:
    if _WIN_GET_FINAL_PATH is not None:
        raw = os.path.abspath(os.path.expanduser(os.fspath(value)))
        probe = _win_extended(raw)
        try:
            return Path(_win_extended(_WIN_GET_FINAL_PATH(probe)))
        except OSError:
            tail: list[str] = []
            cur = raw
            while True:
                parent, name = os.path.split(cur)
                if not name or parent == cur:
                    break
                tail.append(name)
                cur = parent
                try:
                    resolved = Path(_win_extended(_WIN_GET_FINAL_PATH(_win_extended(cur))))
                    return resolved.joinpath(*reversed(tail))
                except OSError:
                    continue
    path = Path(value).expanduser().resolve()
    if os.name == "nt":
        path = Path(_win_extended(str(path)))
    return path


def detect_project(value: str | Path) -> Project:
    candidate = absolute_path(value)
    chosen = candidate if candidate.suffix.lower() == ".uproject" and candidate.is_file() else None
    root = chosen.parent if chosen else candidate
    if not root.is_dir():
        raise GuardError("Select an existing project root or .uproject file.")
    unity = root / "ProjectSettings/ProjectVersion.txt"
    unreal = [chosen] if chosen else list(root.glob("*.uproject"))
    if unity.is_file() and unreal:
        raise GuardError("Both engines found. Select a single engine project root.")
    if unity.is_file() and (root / "Assets").is_dir():
        match = re.search(r"m_EditorVersion:\s*(\S+)", unity.read_text(encoding="utf-8-sig"))
        return Project(root, "unity", match.group(1) if match else "unknown", unity)
    if len(unreal) != 1:
        raise GuardError("Expected one Unity project or one .uproject; choose the .uproject explicitly if needed.")
    data = json.loads(unreal[0].read_text(encoding="utf-8-sig"))
    return Project(root, "unreal", str(data.get("EngineAssociation", "unknown")), unreal[0])


def require_supported(project: Project) -> None:
    if project.engine == "unity" and not project.version.startswith("6000."):
        raise GuardError("This adapter targets Unity 6 (6000.x). Other versions are audit-only.")
    if project.engine == "unreal" and not re.match(r"^5\.\d+(?:\.\d+)?$", project.version):
        raise GuardError("This adapter targets UE 5.x. A custom/GUID engine association needs manual version review.")


def decode_config(data: bytes) -> tuple[str, str]:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "utf-16"
    encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
    return data.decode(encoding), encoding


def ini_values(data: bytes, section: str) -> dict[str, str]:
    text, _ = decode_config(data)
    current = ""
    values = {}
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            current = stripped[1:-1].casefold()
        elif current == section.casefold() and "=" in stripped and not stripped.startswith((";", "#")):
            key, value = stripped.split("=", 1)
            values[key.strip().casefold()] = value.strip()
    return values


def patch_ini(data: bytes, section: str, changes: dict[str, str]) -> bytes:
    """Preserve unrelated settings/comments/newlines, including repeated UE array entries."""
    text, encoding = decode_config(data)
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    current = ""
    found_section = False
    seen = set()
    end_of_section = len(lines)
    replacements = {key.casefold(): (key, value) for key, value in changes.items()}
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if current == section.casefold():
                end_of_section = i
            current = stripped[1:-1].casefold()
            if current == section.casefold():
                found_section = True
                end_of_section = len(lines)
        elif current == section.casefold() and "=" in stripped and not stripped.startswith((";", "#")):
            key = stripped.split("=", 1)[0].strip().casefold()
            if key in replacements:
                original, value = replacements[key]
                lines[i] = f"{original}={value}{newline}"
                seen.add(key)
    missing = [f"{key}={value}{newline}" for lower, (key, value) in replacements.items() if lower not in seen]
    if not found_section:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += newline
        lines.extend([newline, f"[{section}]{newline}"] + missing)
    elif missing:
        if end_of_section and not lines[end_of_section - 1].endswith(("\n", "\r")):
            lines[end_of_section - 1] += newline
        lines[end_of_section:end_of_section] = missing
    return "".join(lines).encode(encoding)


def read_optional(root: Path, relative: str) -> bytes:
    path = local_path(root, relative)
    return path.read_bytes() if path.is_file() else b""


def valid_crypto_key(data: bytes) -> bool:
    value = ini_values(data, CRYPTO).get("encryptionkey", "").strip('"')
    try:
        key = base64.b64decode(value, validate=True)
        return len(key) == 32 and any(key)
    except ValueError:
        return False


def plan(project: Project, encrypt_index: bool = False) -> list[Change]:
    from .project_backup import restored_roots
    restored_roots(project.root)  # A partial full restore must not be adapted.
    require_supported(project)
    originals = {}

    def original(relative):
        if relative not in originals:
            path = local_path(project.root, relative)
            originals[relative] = path.read_bytes() if path.exists() else None
        return originals[relative] or b""

    changes = []
    ignore_data = original(".gitignore")
    ignore_text, ignore_encoding = decode_config(ignore_data)
    if f"/{STATE}/" not in ignore_text.splitlines() and f"{STATE}/" not in ignore_text.splitlines():
        newline = "\r\n" if "\r\n" in ignore_text else "\n"
        updated = ignore_text + (newline if ignore_text and not ignore_text.endswith("\n") else "")
        updated += f"# Local release reports, backups and logs; may contain private project data{newline}/{STATE}/{newline}"
        changes.append(Change(".gitignore", updated.encode(ignore_encoding), "Exclude private local state from Git"))
    if project.engine == "unity":
        if encrypt_index:
            raise GuardError("Pak-index encryption is an Unreal option, not a Unity asset encryption feature.")
        changes.append(Change(UNITY_ADAPTER, (REPO / "adapters/unity/SteamReleaseGuardBuild.cs").read_bytes(),
                              "Install the Unity 6 Windows IL2CPP release builder"))
        changes.append(Change("Assets/SteamReleaseGuard/Editor/SteamReleaseGuard.Editor.asmdef",
                              (REPO / "adapters/unity/SteamReleaseGuard.Editor.asmdef").read_bytes(),
                              "Keep the build adapter Editor-only"))
    else:
        game = "Config/DefaultGame.ini"
        changes.append(Change(game, patch_ini(original(game), PACKAGING, {
            "BuildConfiguration": "PPBC_Shipping", "IncludeDebugFiles": "False",
        }), "Set Shipping and exclude debug files from the staged build"))
        if encrypt_index:
            crypto_path = "Config/DefaultCrypto.ini"
            crypto = original(crypto_path)
            if not valid_crypto_key(crypto):
                raise GuardError("Generate a nonzero 256-bit key in Unreal Project Settings > Encryption first. No changes applied.")
            changes.append(Change(game, patch_ini(changes[-1].data, PACKAGING, {"UsePakFile": "True"}),
                                  "Use Pak packaging; preserve the existing IoStore setting"))
            changes.append(Change(crypto_path, patch_ini(crypto, CRYPTO, {"bEncryptPakIndex": "True"}),
                                  "Encrypt the Pak index using the existing key; not asset contents"))
    unique = {change.path: change for change in changes}
    result = []
    for change in unique.values():
        before = original(change.path)
        if before != change.data:
            saved = originals[change.path]
            result.append(Change(change.path, change.data, change.purpose, digest(saved) if saved is not None else None))
    return result


def atomic_write(path: Path, data: bytes) -> None:
    if any(linked(p) for p in (path, *path.parents)):
        raise GuardError("Write path must not contain symlinks or junctions.")
    if not (os.name == "nt" and str(path).startswith("\\\\?\\") and ".." not in path.parts and "." not in path.parts):
        path = absolute_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".srg-" + uuid.uuid4().hex + ".tmp")
    replaced = False
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        replaced = True
    finally:
        if not replaced:
            temporary.unlink(missing_ok=True)


def write_json(path: Path, value: dict) -> None:
    atomic_write(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def apply(project: Project, encrypt_index: bool = False, **kwargs) -> Path | None:
    from .transactions import apply as execute
    return execute(project, encrypt_index, **kwargs)


def rollback(project: Project, **kwargs) -> Path:
    from .transactions import rollback as execute
    return execute(project, **kwargs)


def walk_files(root: Path, excluded: set[str] | None = None, operation: Operation | None = None):
    """Never follow symlinks/junctions or silently ignore unreadable directories."""
    excluded = {item.casefold() for item in (excluded or set())}

    def on_error(error):
        raise GuardError(f"Cannot fully inspect directory: {error.filename}")

    for base, directories, filenames in os.walk(root, followlinks=False, onerror=on_error):
        if operation:
            operation.check_cancel()
        directories.sort()
        filenames.sort()
        for directory in list(directories):
            if directory.casefold() in excluded:
                directories.remove(directory)
            elif linked(Path(base) / directory):
                raise GuardError("Inspection is incomplete: a directory is a symlink/junction.")
        for filename in filenames:
            if operation:
                operation.check_cancel()
            path = Path(base) / filename
            if linked(path):
                raise GuardError("Inspection is incomplete: a file is a symlink.")
            yield path


def private_symbol(relative: Path) -> bool:
    return relative.suffix.lower() in SYMBOL_EXTENSIONS or any(
        part.lower().endswith(".dsym") or "_backupthisfolder_butdontshipitwithyourgame" in part.lower()
        or "_burstdebuginformation_donotship" in part.lower() for part in relative.parts)


def source_candidates(project: Project, operation: Operation | None = None) -> list[dict]:
    roots = [project.root / "Assets"] if project.engine == "unity" else [project.root / p for p in ("Source", "Plugins", "Config")]
    results = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in walk_files(root, {".git", STATE, "Library", "Intermediate", "Binaries", "Editor", "node_modules"}, operation):
            if path.suffix.lower() not in SOURCE_EXTENSIONS | {".ini"}:
                continue
            if path.stat().st_size > 2_000_000:
                results.append({"file": path.relative_to(project.root).as_posix(), "line": 0, "rule": "too-large-to-scan"})
                continue
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            for number, line in enumerate(text.splitlines(), 1):
                if operation and number % 100 == 0:
                    operation.check_cancel()
                for name, pattern in SOURCE_RULES.items():
                    if pattern.search(line):
                        # Do not put code, credentials or config values in reports.
                        results.append({"file": path.relative_to(project.root).as_posix(), "line": number, "rule": name})
    return results


def project_scan_roots(project: Project) -> tuple[list[Path], set[str]]:
    skip_dirs = {".git", STATE, "Library", "Intermediate", "Binaries", "Editor", "node_modules"}
    if project.engine == "unity":
        return [project.root / "Assets", project.root / "Packages" / "manifest.json"], skip_dirs
    return [project.root / "Source", project.root / "Plugins", project.root / "Config", project.descriptor], skip_dirs


@serialized
def audit(project: Project, build: Path | None = None, *, operation: Operation | None = None,
          profile: str | deployment_profile.DeploymentProfile = deployment_profile.DeploymentProfile.AUTO) -> dict:
    from .transactions import pending
    from .staging import MARKER
    req_profile = deployment_profile.parse_deployment_profile(profile)
    findings = []
    op = operation or Operation()
    op.step("checking configuration", 0, 3)

    def add(rule, status, category, title, detail, evidence=None):
        findings.append({"id": rule, "status": status, "category": category, "title": title,
                         "detail": detail, "evidence": evidence or []})

    if pending(project):
        add("INCOMPLETE_PROJECT_TRANSACTION", "fail", "recovery", "Incomplete or damaged project transaction",
            "Preserve recovery records and resolve rollback before release.")
    from .project_backup import restored_roots
    try:
        restored_roots(project.root)
    except GuardError as error:
        add("INCOMPLETE_FULL_RESTORE", "fail", "recovery", "Full project restore is incomplete", str(error))

    try:
        require_supported(project)
    except GuardError as error:
        add("ENGINE_VERSION", "review", "configuration", "Engine version needs review", str(error))
    if project.engine == "unity":
        add("UNITY_ADAPTER", "pass" if (project.root / UNITY_ADAPTER).is_file() else "review", "configuration",
            "Unity release adapter", "Installing the adapter does not change PlayerSettings or prove a release build. Use its Windows release build command.")
        settings = read_optional(project.root, "ProjectSettings/ProjectSettings.asset").decode("utf-8", errors="replace")
        match = re.search(r"(?m)^  scriptingBackend:\s*\r?\n((?:[ \t]+[^\r\n]*\r?\n)*)", settings)
        backend = re.search(r"(?m)^\s+Standalone:\s*(\d+)\s*$", match.group(1)) if match else None
        add("UNITY_BACKEND_CONFIG", "pass" if backend and backend.group(1) == "1" else "review", "code",
            "Global Standalone backend setting", "The global YAML hint is not build evidence; custom Build Profiles can override it. The adapter selects IL2CPP at build time and restores the previous settings.")
        add("UNITY_ASSET_LIMIT", "review", "assets", "Unity assets remain extractable",
            "IL2CPP changes code compilation, not asset encryption. AssetBundles/Addressables and compression are not encryption. Review shipped StreamingAssets and third-party plugins.")
    else:
        game = ini_values(read_optional(project.root, "Config/DefaultGame.ini"), PACKAGING)
        shipping = game.get("buildconfiguration", "").casefold() == "ppbc_shipping"
        debug_off = game.get("includedebugfiles", "").casefold() in {"false", "0"}
        add("UE_SHIPPING", "pass" if shipping else "fail", "configuration", "Shipping packaging configuration",
            "DefaultGame.ini requests Shipping." if shipping else "Set BuildConfiguration=PPBC_Shipping before distribution.")
        add("UE_DEBUG_FILES", "pass" if debug_off else "review", "debug", "Exclude packaged debug files",
            "IncludeDebugFiles=False is explicit; retain private symbols." if debug_off else "Set IncludeDebugFiles=False explicitly and inspect the staged output.")
        crypto = read_optional(project.root, "Config/DefaultCrypto.ini")
        values = ini_values(crypto, CRYPTO)
        encrypt = values.get("bencryptpakindex", "").casefold() in {"true", "1"}
        valid_key = valid_crypto_key(crypto)
        add("UE_PAK_INDEX", "fail" if encrypt and not valid_key else "review", "assets", "Pak-index encryption policy",
            "Enabled without a valid nonzero 256-bit key." if encrypt and not valid_key else
            ("Requested with a valid-length key. Verify packaged Pak behavior; this does not encrypt asset contents." if encrypt else "Optional index encryption is not enabled. Decide based on compatibility and protection needs."))
        if values.get("bencryptallassetfiles", "").casefold() in {"true", "1"}:
            add("UE_ALL_ASSETS", "review", "assets", "Full asset encryption is enabled",
                "Benchmark loading, patch size, DLC and updates with this setting. The tool never enables it automatically.")
        if game.get("buseiostore", "").casefold() in {"true", "1"}:
            add("UE_IOSTORE_CONFIG", "review", "assets", "IoStore is enabled",
                "Pak-index policy alone cannot establish protection of .utoc/.ucas containers; verify with this engine's tools.")
        config = project.root / "Config"
        overrides = []
        if config.is_dir():
            for path in walk_files(config, operation=op):
                if path.suffix.lower() == ".ini" and path != config / "DefaultGame.ini":
                    values = ini_values(path.read_bytes(), PACKAGING)
                    if any(key in values for key in ("buildconfiguration", "includedebugfiles", "usepakfile", "buseiostore")):
                        overrides.append(path.relative_to(project.root).as_posix())
        if overrides:
            add("UE_CONFIG_LAYERS", "review", "configuration", "Other packaging config layers found",
                "Platform configuration, launch profiles and command-line flags can override defaults. Inspect the actual Shipping build.", overrides)
    op.step("inspecting debug candidates", 1, 3)
    candidates = source_candidates(project, op)
    if candidates:
        add("DEBUG_SOURCE_CANDIDATES", "warn", "debug", "Potential developer commands",
            "Heuristic matches only: comments and correctly guarded code can match. Binary plugins and Blueprints are not analyzed. Review each location and test the packaged game.", candidates)
    add("RUNTIME_DEBUG_REVIEW", "review", "debug", "Run the actual release build",
        "Try test menus, cheat consoles, level skipping and developer shortcuts. A clean text scan cannot establish their absence, including in Blueprints, scenes, prefabs and plugins.")
    inventory = {}
    auth_summary: dict = {
        "scanned_count": 0,
        "signed_count": 0,
        "unsigned_count": 0,
        "signed_files": [],
        "unsigned_files": [],
    }
    recon_exposed_scripts = 0
    recon_meta_exposed = False
    recon_meta_detail = "no_build_supplied"
    recon_sym_map_leaks = 0
    recon_hygiene_leaks = 0
    recon_container_status = "no_build_supplied"
    op.step("inspecting packaged files", 2, 3)
    if build is None:
        add("BUILD_REQUIRED", "review", "artifact", "No packaged build supplied", "Select the exact Steam depot content folder for post-build inspection.")
    else:
        build = absolute_path(build)
        if not build.is_dir():
            raise GuardError("The packaged build folder does not exist.")
        if build == project.root or project.root.is_relative_to(build):
            raise GuardError("Select a packaged build folder, not the source project or its parent.")
        marker = build / MARKER
        if marker.exists():
            try:
                staged = json.loads(marker.read_text(encoding="utf-8"))
                complete = (staged.get("schema") == 2 and staged.get("operation") == "stage"
                            and staged.get("status") == "COMPLETE")
            except (ValueError, AttributeError):
                complete = False
            if not complete:
                add("INCOMPLETE_STAGE", "fail", "recovery", "Staging did not complete",
                    "Do not upload this directory. Preserve the private journal and use stage-cleanup or manual recovery.")
        files = list(walk_files(build, operation=op))
        relative = [path.relative_to(build) for path in files]
        names = [path.as_posix() for path in relative]
        inventory = {"file_count": len(files), "bytes": sum(path.stat().st_size for path in files)}
        exes = [p.as_posix() for p in relative if p.suffix.lower() == ".exe"]
        add("BUILD_EXECUTABLE", "pass" if exes else "fail", "artifact", "Windows executable inventory",
            "Executable presence is not proof the game starts or uses release flags.", exes)
        pe_targets = [
            (full_fp, rel_p.as_posix())
            for full_fp, rel_p in zip(files, relative)
            if authenticode.is_windows_pe_filename(rel_p.as_posix())
        ]
        auth_finding, auth_summary = authenticode.audit_windows_authenticode(pe_targets)
        if auth_finding is not None:
            findings.append(auth_finding)
        sensitive = [p.as_posix() for p in relative if p.name.lower() in {"steam_appid.txt", "defaultcrypto.ini", "crypto.json", ".env"}
                     or any(part.lower() in {".git", STATE} for part in p.parts)]
        if sensitive:
            add("PRIVATE_BUILD_FILES", "fail", "artifact", "Development/private files in the depot",
                "Remove these from the distribution staging folder after retaining any required private copies. No secret values are included in this report.", sensitive)
        symbols = [p.as_posix() for p in relative if private_symbol(p)]
        add("BUILD_SYMBOLS", "fail" if symbols else "pass", "debug", "Debug symbols and Unity debug folders",
            "Use stage to create separate release and private-symbol copies; never delete the originals." if symbols else "No known debug-symbol files or Unity do-not-ship folders were found.", symbols)
        hygiene_items = []
        unique_hygiene_files: set[str] = set()
        unique_sym_map_files: set[str] = {p.as_posix() for p in relative if private_symbol(p)}
        for full_fp, rel_p in zip(files, relative):
            rel_posix = rel_p.as_posix()
            artifact, symbol = hygiene.build_hygiene_kinds(rel_posix, full_fp)
            if artifact or symbol:
                unique_hygiene_files.add(rel_posix)
            if symbol:
                unique_sym_map_files.add(rel_posix)
            for h_kind in (artifact, symbol):
                if h_kind in ("sourcemap", "inline_sourcemap", "private_key_file") or (
                    h_kind == "dotenv" and rel_p.name.lower() != ".env"
                ) or (h_kind == "debug_symbol" and not private_symbol(rel_p)):
                    hygiene_items.append({"path": rel_posix, "kind": h_kind})
        recon_hygiene_leaks = len(unique_hygiene_files)
        if hygiene_items:
            add("RELEASE_HYGIENE_LEAK", "fail", "hygiene", "Source maps, inline maps, or sensitive dev artifacts in release build",
                "Remove leaked .map files, inline sourceMappingURL=data: maps, .env files, private keys, and extra debug artifacts from release output without deleting source backups.", hygiene_items)
        raw = [p.as_posix() for p in relative if p.suffix.lower() in RAW_EXTENSIONS and not private_symbol(p)]
        if raw:
            add("LOOSE_ASSETS", "warn", "assets", "Directly accessible audio, models or textures",
                "These files can be copied directly. Some may be intentional (icons, mods, streaming audio); review rather than blindly remove or rename.", raw)
        source = [p.as_posix() for p in relative if p.suffix.lower() in SOURCE_EXTENSIONS and not private_symbol(p)]
        if source:
            add("SOURCE_IN_BUILD", "warn", "code", "Source/script files in the depot",
                "Review whether these are intentionally shipped scripts or accidental source. This tool does not obfuscate or rewrite them.", source)
        archives = [p.as_posix() for p in relative if p.suffix.lower() in {".pak", ".utoc", ".ucas", ".bundle", ".assets"}]
        add("ARCHIVE_REVIEW", "review", "assets", "Container extraction needs a separate test",
            "Archive names and extensions cannot prove encryption. Test your own build with version-matched engine tools; review index access and asset-content access separately.", archives)
        if any(p.suffix.lower() in {".utoc", ".ucas"} for p in relative):
            add("IOSTORE_ARTIFACT", "review", "assets", "IoStore containers detected",
                "No IoStore encryption verification is performed. A Pak index setting does not attest these containers.")
        recon_sym_map_leaks = len(unique_sym_map_files)
        if project.engine == "unity":
            managed = [p.as_posix() for p in relative if p.suffix.lower() == ".dll" and any(x.lower() == "managed" for x in p.parts)]
            native = any(p.name.lower() == "gameassembly.dll" for p in relative)
            metadata = any(p.name.lower() == "global-metadata.dat" for p in relative)
            recon_exposed_scripts = len(source) + len(managed)
            if managed:
                recon_meta_exposed = True
                recon_meta_detail = "managed_dlls"
                recon_container_status = "managed_unencrypted"
            elif native and metadata:
                recon_meta_exposed = True
                recon_meta_detail = "il2cpp_global_metadata"
                recon_container_status = "il2cpp_standard_layout"
            else:
                recon_meta_detail = "not_detected"
                recon_container_status = "not_verified_by_audit"
            add("UNITY_BUILD_CODE", "fail" if managed else ("pass" if native and metadata else "review"), "code",
                "Unity compiled-code indicators", "Managed DLLs remain readily inspectable." if managed else
                ("GameAssembly.dll and IL2CPP metadata are present. Native code and metadata can still be reverse engineered." if native and metadata else "Could not establish an IL2CPP layout. Check the actual build and adapter log."), managed)
            debug_boot = []
            for path in files:
                op.check_cancel()
                if path.name.lower() == "boot.config":
                    text = path.read_text(encoding="utf-8-sig", errors="replace")
                    if re.search(r"(?mi)^\s*(player-connection-debug|wait-for-managed-debugger|profiler-enable|development)\s*=\s*(1|true)\s*$", text):
                        debug_boot.append(path.relative_to(build).as_posix())
            if debug_boot:
                add("UNITY_DEBUG_BOOT", "fail", "debug", "Player debugging/profiling flags found",
                    "Rebuild with development, debugging and profiling disabled.", debug_boot)
        else:
            recon_exposed_scripts = len(source)
            recon_meta_detail = "unreal_packaged_build"
            recon_container_status = "archives_present_unverified" if archives else "no_archives_detected"
            nonshipping = [p.as_posix() for p in relative if re.search(r"-(debug|debuggame|development|test)(?:\.|-)", p.name, re.I)]
            if nonshipping:
                add("UE_NONSHIPPING_BINARY", "fail", "debug", "Non-Shipping binary name found",
                    "Check the build configuration and actual executable. Renaming a binary is not a fix.", nonshipping)
            add("UE_BUILD_PROOF", "review", "configuration", "Verify the packaged configuration",
                "File names and project settings are not proof of the executable's configuration. Retain the UAT log/receipt showing Shipping and test runtime console behavior.")
    add("STEAM_DRM", "review", "steam", "Optional Steam DRM wrapper",
        "Wrapping uploads the executable to Valve. Use the separate opt-in script only with your Steamworks authorization, then reinstall from a test branch. It cannot prevent piracy.")
    scan_roots, skip_dirs = project_scan_roots(project)
    prof_res = deployment_profile.resolve_effective_profile(req_profile, project.root, scan_roots, build, skip_dirs)
    active_prof = prof_res.active
    if active_prof == deployment_profile.DeploymentProfile.ONLINE:
        add("PLAYER_COMPATIBILITY", "review", "runtime", "Compatibility and paying-player checks",
            "Retest plugins, saves, multiplayer networking, TLS endpoints, reconnects, controllers, loading time and patch size using the distributed build.")
    else:
        add("PLAYER_COMPATIBILITY", "review", "runtime", "Compatibility and paying-player checks",
            "Retest plugins, old/new local saves, offline startup, Steam restart behavior, controllers, loading time and patch size using the distributed single-player build.")
    findings.extend(deployment_profile.scan_profile_findings(active_prof, project.root, scan_roots, build, skip_dirs))
    upd_finding = deployment_profile.update_channel_finding(prof_res)
    if upd_finding is not None:
        findings.append(upd_finding)
    failed = sum(f["status"] == "fail" for f in findings)
    op.step("audit completed", 3, 3)
    return {"schema": 1, "tool_version": __version__, "created_utc": utc_now(),
            **prof_res.fields(),
            "engine": project.engine,
            "engine_version": project.version, "project_name": project.root.name, "inventory": inventory,
            "authenticode": auth_summary,
            "recon_exposure": hygiene.make_recon_exposure(
                exposed_scripts_count=recon_exposed_scripts,
                metadata_exposed=recon_meta_exposed,
                metadata_detail=recon_meta_detail,
                symbol_and_sourcemap_leaks=recon_sym_map_leaks,
                hygiene_leaks=recon_hygiene_leaks,
                secret_and_entropy_hits=0,
                container_protection_status=recon_container_status,
                boundary_note="Read-only static audit exposure counts only; not a composite security score or proof of runtime protection.",
            ),
            "automated_gate": "failed" if failed else "no_detected_blocker",
            "release_status": "BLOCKED" if failed else "REQUIRES_MANUAL_REVIEW", "findings": findings}


def validate_report_directory(directory: Path) -> Path:
    directory = absolute_path(directory)
    if directory.exists():
        if not directory.is_dir():
            raise GuardError("Report output must be a directory.")
        marker = directory / ".srg-report-directory"
        if any(directory.iterdir()) and (not marker.is_file() or marker.read_bytes() != b"Steam Release Guard report v1\n"):
            raise GuardError("Report directory is not empty and was not created by this tool. Choose a new dedicated report directory.")
    return directory


@serialized
def save_report(report: dict, directory: Path) -> Path:
    directory = validate_report_directory(directory)
    directory.mkdir(parents=True, exist_ok=True)
    atomic_write(directory / ".srg-report-directory", b"Steam Release Guard report v1\n")
    atomic_write(directory / ".gitignore", b"*\n")
    write_json(directory / "report.json", report)
    cards = []
    for finding in report["findings"]:
        evidence = ""
        if finding["evidence"]:
            lines = [html.escape(item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)) for item in finding["evidence"]]
            evidence = "<details><summary>Evidence / 证据位置 (" + str(len(lines)) + ")</summary><pre>" + "\n".join(lines) + "</pre></details>"
        cards.append(f'<article class="{finding["status"]}"><span>{finding["status"].upper()}</span>'
                     f'<h2>{html.escape(finding["title"])}</h2><p>{html.escape(finding["detail"])}</p>{evidence}</article>')
    page = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    page += '<title>Steam Release Guard report</title><style>body{font:16px/1.6 system-ui,sans-serif;background:#0e1420;color:#e7eef8;margin:0 auto;padding:40px 24px;max-width:1080px}h1{font-size:36px;margin-bottom:4px}header p{color:#abc0d6}article{background:#172235;border-left:4px solid #7194b5;border-radius:8px;padding:18px 24px;margin:16px 0}article.fail{border-color:#ff6868}article.warn{border-color:#eec05a}article.pass{border-color:#42cfa4}span{font-size:12px;letter-spacing:2px;color:#9dc6f0}h2{font-size:19px;margin:6px 0}p{margin:6px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}summary{cursor:pointer}footer{color:#abc0d6;margin-top:28px}</style><header><p>LOCAL RELEASE REVIEW / 本地发布检查</p><h1>Steam Release Guard</h1>'
    dep_prof = report.get("deployment_profile", deployment_profile.DeploymentProfile.OFFLINE.value)
    prof_src = report.get("profile_source")
    prof_label = f"{dep_prof} ({prof_src})" if prof_src else str(dep_prof)
    page += f'<p>{html.escape(report["project_name"])} · {html.escape(report["engine"])} {html.escape(report["engine_version"])} · profile: {html.escape(prof_label)}</p>'
    page += f'<h2>{html.escape(report["release_status"])}</h2><p>Configuration, artifact evidence and manual verification are separate. This is not a piracy-proof certificate.</p></header>'
    page += "".join(cards) + f'<footer>v{__version__} · {html.escape(report["created_utc"])} · No network requests; no source snippets or key values in this report.</footer></html>'
    atomic_write(directory / "report.html", page.encode("utf-8"))
    return directory / "report.html"


def stage_release(build: Path, destination: Path, symbols: Path, **kwargs) -> dict:
    from .staging import stage_release as execute
    return execute(build, destination, symbols, **kwargs)


def powershell_literal(value: str) -> str:
    # Extended paths are for our filesystem I/O, not external engine/batch arguments.
    value = value.replace("\\\\?\\UNC\\", "\\\\").replace("\\\\?\\", "")
    # Batch files ultimately use cmd.exe on Windows. Reject shell expansion characters there.
    if re.search(r'[\r\n"&|<>^%!]', value):
        raise GuardError("Build command paths must not contain shell metacharacters (including %, !, &, quotes or newlines).")
    return "'" + value.replace("'", "''") + "'"


def build_script(project: Project, tool: Path, output: Path) -> str:
    require_supported(project)
    tool, output = absolute_path(tool), absolute_path(output)
    if not tool.is_file():
        raise GuardError("Choose the installed Unity.exe or Unreal Engine/Build/BatchFiles/RunUAT.bat.")
    if output == project.root or project.root.is_relative_to(output):
        raise GuardError("Build output cannot be the project root or its parent.")
    if project.engine == "unity":
        if not (project.root / UNITY_ADAPTER).is_file():
            raise GuardError("Apply the Unity adapter before generating a build script.")
        if tool.name.lower() != "unity.exe":
            raise GuardError("Select Unity.exe for the project's exact Editor version.")
        args = ["-batchmode", "-quit", "-projectPath", str(project.root), "-buildTarget", "Win64",
                "-executeMethod", "SteamReleaseGuard.Editor.ReleaseBuilder.BuildWindows",
                "-srgOutput", str(output / "Game.exe"), "-logFile", str(project.root / STATE / "unity-build.log")]
    else:
        if tool.name.lower() != "runuat.bat":
            raise GuardError("Select this UE version's Engine/Build/BatchFiles/RunUAT.bat.")
        args = ["BuildCookRun", f"-project={project.descriptor}", "-noP4", "-platform=Win64",
                "-clientconfig=Shipping", "-serverconfig=Shipping", "-build", "-cook", "-stage", "-pak", "-package",
                "-archive", f"-archivedirectory={output}", "-nodebuginfo", "-utf8output"]
        game = ini_values(read_optional(project.root, "Config/DefaultGame.ini"), PACKAGING)
        if game.get("buseiostore", "").casefold() in {"true", "1"}:
            args.append("-iostore")
    command = "& " + powershell_literal(str(tool)) + " " + " ".join(powershell_literal(arg) for arg in args)
    out = powershell_literal(str(output))
    return ("# Generated release build command. Review prerequisites and close the Editor first.\n"
            "$ErrorActionPreference = 'Stop'\n"
            f"$srgOutput = {out}\n"
            "if ((Test-Path -LiteralPath $srgOutput) -and (@(Get-ChildItem -LiteralPath $srgOutput -Force).Count -gt 0)) { throw 'Output must be empty; use a new version directory.' }\n"
            + command + "\nif ($LASTEXITCODE -ne 0) { throw \"Engine build failed: $LASTEXITCODE\" }\n"
            "Write-Host 'Engine command completed. Inspect the log, stage private symbols, and audit the exact depot folder.'\n")
