"""Stage Godot's Text export and verify the resulting PCK, source map and probe."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

from ... import core, project_backup
from ...advanced.common import read_bounded
from .._io import Rejected, file_ref
from ..models import EvidenceRef, NativeCarrierEvidence, ObfuscationOutput, SymbolMapping
from ..profile import canonical_json
from ._process import run_private
from .fork import ADDON, ALLOWED_NAMES_FILE, BANNER_VERSION, COMPLETION, ENGINE, ENGINE_PROFILES, GDMAIM, MAP_READY, WHITELIST_FILE, install_fork
from .lease import EXPORT_KEY, child_environment
from .pck import inspect_encrypted_pck, inspect_plain_pck, parse_exclude_filters

PRESET = "Game Release Guard M1"
NATIVE_PRESET = "Game Release Guard M2"
_EDITOR_SECTION = re.compile(r"(?ms)^\[editor_plugins\][ \t]*\n(.*?)(?=^\[|\Z)")
_ENGINE_ERROR = re.compile(r"(?m)^\s*(?:ERROR|SCRIPT ERROR|USER ERROR):")
_BENIGN_SHUTDOWN_LEAK = re.compile(
    r"^\s*ERROR:\s*(?:\d+\s+RID allocations of type .+ were leaked at exit\.|"
    r"Texture with GL ID of \d+: leaked \d+ bytes\.)\s*$"
)
_COMPLETION_COUNT = re.compile(rf"(?m)^{re.escape(COMPLETION)}([1-9]\d{{0,6}})\s*$")


def _has_fatal_engine_error(log: str) -> bool:
    for line in log.splitlines():
        if _ENGINE_ERROR.match(line) and not _BENIGN_SHUTDOWN_LEAK.match(line):
            return True
    return False


def host_path(path):
    value = str(path)
    if value.startswith("\\\\?\\UNC\\"):
        return "\\\\" + value[8:]
    return value.removeprefix("\\\\?\\")


def _godot_string(path):
    return json.dumps(host_path(path).replace("\\", "/"), ensure_ascii=False)


def staged_changes(project, package, mappings, template, seed, whitelist, *, encryption=None, rename_symbols=None):
    project_backup.disjoint(project.root, mappings)
    project_backup.disjoint(package.parent, mappings)
    project_backup.disjoint(project.root, package.parent)
    text = project.descriptor.read_text(encoding="utf-8-sig")
    setting = f'enabled=PackedStringArray("res://{ADDON}/plugin.cfg")'
    sections = tuple(_EDITOR_SECTION.finditer(text))
    if sections:
        if len(sections) != 1 or not re.fullmatch(r"\s*(?:enabled\s*=\s*PackedStringArray\(\s*\)\s*)?", sections[0][1]):
            raise Rejected("UNSUPPORTED_PROJECT", "M1 requires editor plugins disabled in the source project.",
                           path="project.godot")
        start, end = sections[0].span(1)
        text = text[:start] + setting + "\n\n" + text[end:]
    else:
        text = text.rstrip() + "\n\n[editor_plugins]\n\n" + setting + "\n"
    cfg = f"""[obfuscator]
enabled=true
export_vars=true
shuffle_top_level=false

[post_process]
export_mode=0
strip_editor_annotations=false
strip_static_typing=false

[id]
seed={seed}
dynamic_seed=false
target_length=11

[source_mapping]
filepath={_godot_string(mappings)}
compress=false
inject_name=false

[exclude_files_category]
custom_tokens_enabled=true
custom_tokens_as_regex_enabled=false
"""
    preset_name = NATIVE_PRESET if encryption else PRESET
    include = encryption["include"] if encryption else ""
    exclude = encryption.get("exclude", "") if encryption else ""
    encrypt_directory = bool(encryption and encryption["directory"])
    description = "Create a standalone AES-256 PCK in Godot Text mode" if encryption else (
        "Create a standalone plaintext PCK in Godot Text mode")
    preset = f"""[preset.0]
name="{preset_name}"
platform="Windows Desktop"
runnable=true
export_filter="all_resources"
include_filter=""
exclude_filter="addons/gdmaim/*,*.gd.map,*ignore_tokens.txt,export_presets.cfg"
export_path={_godot_string(package)}
patches=PackedStringArray()
encryption_include_filters="{include}"
encryption_exclude_filters="{exclude}"
encrypt_pck={str(bool(encryption)).lower()}
encrypt_directory={str(encrypt_directory).lower()}
script_export_mode=0

[preset.0.options]
custom_template/release={_godot_string(template)}
binary_format/architecture="x86_64"
binary_format/embed_pck=false
"""
    entries = (
        ("project.godot", text, "Enable the pinned editor export hook in the restored copy"),
        ("export_presets.cfg", preset, description),
        (".gdmaim/.gdignore", "", "Exclude editor-only configuration"),
        (".gdmaim/export.cfg", cfg, "Set seed and out-of-project source map destination"),
        (WHITELIST_FILE, "".join(name + "\n" for name in whitelist), "Preserve explicit names"),
    )
    if rename_symbols is not None:
        entries += ((ALLOWED_NAMES_FILE, "\n".join(rename_symbols) + "\n", "Limit GDMaim to the approved explicit symbols"),)
    changes = []
    for name, content, purpose in entries:
        path = core.local_path(project.root, name)
        before = core.file_digest(path) if path.is_file() else None
        changes.append(core.Change(name, content.encode("utf-8"), purpose, before))
    return changes


@dataclass(frozen=True)
class Probe:
    arguments: tuple[str, ...]
    required_output: tuple[str, ...]

    def __post_init__(self):
        for sequence in (self.arguments, self.required_output):
            if not isinstance(sequence, tuple) or any(
                    not isinstance(value, str) or not value or len(value) > 4096
                    or any(char in value for char in "\0\r\n") for value in sequence):
                raise ValueError("Probe requires single-line strings.")
        if not self.required_output or len(set(self.required_output)) != len(self.required_output):
            raise ValueError("Probe requires distinct, ordered output checks.")


def _invoke(label, args, cwd, evidence, *, timeout):
    profile = evidence / "godot-profile"
    profile.mkdir(exist_ok=True)
    env = dict(child_environment(), TMP=host_path(profile), TEMP=host_path(profile), TMPDIR=host_path(profile),
               APPDATA=host_path(profile), LOCALAPPDATA=host_path(profile))
    command = [host_path(arg) for arg in args]
    log = evidence / f"{label}.log"
    start = datetime.now(timezone.utc).isoformat()
    clock = monotonic()
    with log.open("xb") as output:
        try:
            status = subprocess.run(command, cwd=host_path(cwd), env=env, stdout=output,
                                    stderr=subprocess.STDOUT, timeout=timeout,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
        except subprocess.TimeoutExpired:
            status = None
    record = {"argv": command, "cwd": host_path(cwd), "start_utc": start, "elapsed_ms": int((monotonic() - clock) * 1000),
              "exit_code": status, "log": asdict(evidence_file(log))}
    core.write_json(evidence / f"{label}.json", record)
    return status, log.read_text(encoding="utf-8", errors="replace")


def evidence_file(path):
    return EvidenceRef(path.name, core.file_digest(path))


def _invoke_encrypted_export(args, cwd, evidence, material, operation, *, formal=False, banner=BANNER_VERSION):
    profile = evidence / "godot-profile"
    env = dict(child_environment(), TMP=host_path(profile), TEMP=host_path(profile), TMPDIR=host_path(profile),
               APPDATA=host_path(profile), LOCALAPPDATA=host_path(profile))
    command = [host_path(arg) for arg in args]
    path = evidence / "export.json"
    record = {"argv": command, "cwd": host_path(cwd), "start_utc": datetime.now(timezone.utc).isoformat(),
              "exit_code": None, "raw_output_retained": False}
    env[EXPORT_KEY] = material.hex()
    try:
        record["exit_code"], data = run_private(command, host_path(cwd), env, operation=operation, timeout=150)
        log = data.decode("utf-8", errors="replace")
        counts = _COMPLETION_COUNT.findall(log)
        record.update(godot_banner_observed=f"Godot Engine v{banner}" in log,
                      engine_error_observed=_has_fatal_engine_error(log), gdmaim_completion_observed=len(counts) == 1)
        if formal:
            record["private_map_before_pack_observed"] = (log.splitlines().count(MAP_READY) == 1
                                                         and 0 <= log.find(MAP_READY) < log.find(COMPLETION))
            if not record["private_map_before_pack_observed"]:
                raise Rejected("EXPORT_INCOMPLETE", "The private mapping hook did not finish before native export.")
        return record["exit_code"], log
    finally:
        env.pop(EXPORT_KEY, None)
        record["end_utc"] = datetime.now(timezone.utc).isoformat()
        core.write_json(path, record)


def _require_engine_success(status, log, phase, *, banner=BANNER_VERSION):
    if status != 0 or _has_fatal_engine_error(log) or f"Godot Engine v{banner}" not in log:
        raise Rejected("GODOT_FAILED", f"Godot {phase} failed or emitted an engine error. Inspect the private evidence.")


def export_pack(toolchain, stage, package, mappings, evidence, operation, *, material=None, formal=False, engine=ENGINE):
    banner = ENGINE_PROFILES[engine]["banner"]
    if formal:
        install_fork(toolchain.archive, stage, formal=True)
    else:
        install_fork(toolchain.archive, stage)
    cmd = (toolchain.editor_console, "--headless", "--path", stage)
    operation.step("importing restored Godot project")
    status, log = _invoke("import", (*cmd, "--editor", "--import"), stage, evidence, timeout=150)
    _require_engine_success(status, log, "import", banner=banner)
    operation.step("exporting Godot native PCK" if formal else "exporting Godot Text PCK")
    if material is None:
        status, log = _invoke("export", (*cmd, "--export-pack", PRESET, package), stage, evidence, timeout=150)
    else:
        status, log = _invoke_encrypted_export((*cmd, "--export-pack", NATIVE_PRESET, package), stage, evidence,
                                               material, operation, formal=formal, banner=banner)
    _require_engine_success(status, log, "export" if material is None else "native export", banner=banner)
    counts = _COMPLETION_COUNT.findall(log)
    maps = tuple(mappings.glob("*.gd.map"))
    if (len(counts) != 1 or len(maps) != 1 or not package.is_file()
            or tuple(package.parent.iterdir()) != (package,)):
        raise Rejected("EXPORT_INCOMPLETE", "Required GDMaim completion evidence, one private map, and a standalone PCK are required.")
    return int(counts[0]), maps[0]


def verify_export(workspace, plan, package, mapping_path, exported_script_count, *, material=None, operation=None,
                  engine=None):
    options = plan.effective_options
    resolved_engine = engine or options.get("engine_version") or workspace.project.version or ENGINE
    scripts, resources = set(options["scripts"]), set(options["resources"])
    whitelist = options["whitelist"]
    artifact, mapping = file_ref(package), file_ref(mapping_path)
    if material is None:
        entries = inspect_plain_pck(artifact, mapping_name=mapping_path.name, engine=resolved_engine)
    raw = read_bounded(mapping.path, 128 * 1024**2)
    if not raw.startswith(b"\xff") or core.digest(raw) != mapping.sha256:
        raise Rejected("MAPPING_INVALID", "Expected the unchanged uncompressed GDMaim source map.")
    if material is not None:
        excluded_patterns = parse_exclude_filters(options["pck"].get("exclude", ""))
        inspection = inspect_encrypted_pck(artifact, mapping_name=mapping_path.name,
                                           directory_encrypted=options["pck"]["directory"], material=material,
                                           operation=operation, map_prefix=raw[:128], engine=resolved_engine,
                                           excluded_patterns=excluded_patterns)
        entries = inspection.entries
        private_digests = {mapping.sha256, options["toolchain"]["sha256"]["gdbc_windows_x64"]}
        if any(entry.sha256 in private_digests for entry in entries):
            raise Rejected("PRIVATE_ARTIFACT", "PCK payload includes the private map or editor extension bytes.")
    indexed = {entry.path: entry for entry in entries}
    document = json.loads(raw[1:])
    if (document.get("version") != "2.0" or exported_script_count != len(scripts) or "project.binary" not in indexed):
        raise Rejected("EXPORT_INCOMPLETE", "GDMaim did not process the planned standalone scripts.")
    outputs = []
    for name in sorted(scripts):
        output = document["scripts"].get("res://" + name)
        source = core.local_path(workspace.project.root, name)
        entry = indexed.get(name)
        if (entry is None or output is None or not output.get("export_code")
                or (source.read_text(encoding="utf-8-sig").strip() + "\n") != output.get("source_code")
                or core.digest(output["export_code"].encode("utf-8")) != entry.sha256):
            raise Rejected("EXPORT_INCOMPLETE", "A planned script was missing or did not match its actual emitted bytes.", path=name)
        outputs.append(entry)
    for name in sorted(resources):
        if name.endswith((".scn", ".res")):
            basename, extension = name.rsplit(".", 1)
            if name + ".remap" not in indexed or f"{basename}.t{extension}" not in indexed:
                raise Rejected("EXPORT_INCOMPLETE", "Planned binary resource did not retain its export remap.", path=name)
        elif name not in indexed:
            raise Rejected("EXPORT_INCOMPLETE", "A planned resource is missing from the PCK.", path=name)
    symbols = document["symbols"]["source"]
    if any(symbols.get(name, name) != name for name in whitelist):
        raise Rejected("WHITELIST_VIOLATION", "GDMaim changed a protected name.")
    changed = {old for old, new in symbols.items() if old != new}
    if "rename_symbols" in options and changed != set(options["rename_symbols"]):
        raise Rejected("WHITELIST_VIOLATION", "Actual renamed GDMaim symbols differ from the approved scope.")
    renamed = len(changed)
    if not renamed or all(core.file_digest(core.local_path(workspace.project.root, entry.path)) == entry.sha256
                          for entry in outputs):
        raise Rejected("EXPORT_INCOMPLETE", "No renamed symbols and changed script bytes were established.")
    encrypted = material is not None
    encryption = "encrypted_verified" if encrypted else "plaintext"
    record = {"identity": asdict(plan.native_carrier), "encryption": encryption, "sha256": artifact.sha256,
              "entries": [asdict(entry) for entry in indexed.values()], "script_count": len(outputs),
              "mapping_sha256": mapping.sha256, "renamed_symbol_count": renamed, "private_entries": []}
    if encrypted:
        allowed = set(inspection.encrypted_paths)
        record.update(schema=1, size=artifact.size, path=host_path(artifact.path), plan_sha256=workspace.plan_sha256,
                      target=options["target"], key_version=asdict(plan.key_versions[0]), scope=options["pck"],
                      template=options["template"], header_flags=inspection.header_flags,
                      encrypted_paths=list(inspection.encrypted_paths), payload_checksums_verified=True)
        for entry in record["entries"]:
            entry["encrypted"] = entry["path"] in allowed
    path = workspace.evidence_root / "pck-index.json"
    core.write_json(path, record)
    evidence = evidence_file(path)
    native = NativeCarrierEvidence(plan.native_carrier, artifact, "build", encryption, (evidence,))
    obfuscation = ObfuscationOutput((artifact,), SymbolMapping(
        "gdmaim-2.0", mapping, f"0.4.0@{GDMAIM}", plan.source_manifest_sha256,
        core.digest(canonical_json(options)), renamed), (evidence,))
    return native, obfuscation


def launch_probe(toolchain, package, probe, evidence):
    runtime = evidence / "probe-runtime"
    runtime.mkdir()
    for source, name in ((toolchain.template, "trial.exe"), (toolchain.template_console, "trial_console.exe"),
                         (package, "trial.pck")):
        target = runtime / name
        shutil.copyfile(source, target)
        if core.file_digest(source) != core.file_digest(target):
            raise Rejected("PROBE_FAILED", "Runtime inputs changed while preparing the probe.")
    return _invoke("runtime", (runtime / "trial_console.exe", "--headless", "--quit-after", "180",
                              "--", *probe.arguments), runtime, evidence, timeout=30)


def require_probe(status, log, probe, *, banner=BANNER_VERSION):
    _require_engine_success(status, log, "runtime probe", banner=banner)
    lines = iter(log.splitlines())
    if not all(any(line == expected for line in lines) for expected in probe.required_output):
        raise Rejected("PROBE_FAILED", "Runtime probe did not emit all required output in order.")
