"""Stage Godot's Text export and verify the resulting PCK, source map and probe."""
from __future__ import annotations

import json
import os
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
from .fork import ADDON, BANNER_VERSION, COMPLETION, GDMAIM, WHITELIST_FILE, install_fork
from .pck import inspect_plain_pck

PRESET = "Game Release Guard M1"
_EDITOR_SECTION = re.compile(r"(?ms)^\[editor_plugins\][ \t]*\n(.*?)(?=^\[|\Z)")
_ENGINE_ERROR = re.compile(r"(?m)^\s*(?:ERROR|SCRIPT ERROR|USER ERROR):")


def host_path(path):
    value = str(path)
    if value.startswith("\\\\?\\UNC\\"):
        return "\\\\" + value[8:]
    return value.removeprefix("\\\\?\\")


def _godot_string(path):
    return json.dumps(host_path(path).replace("\\", "/"), ensure_ascii=False)


def staged_changes(project, package, mappings, template, seed, whitelist):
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
    preset = f"""[preset.0]
name="{PRESET}"
platform="Windows Desktop"
runnable=true
export_filter="all_resources"
include_filter=""
exclude_filter="addons/gdmaim/*,*.gd.map,*ignore_tokens.txt,export_presets.cfg"
export_path={_godot_string(package)}
patches=PackedStringArray()
encryption_include_filters=""
encryption_exclude_filters=""
encrypt_pck=false
encrypt_directory=false
script_export_mode=0

[preset.0.options]
custom_template/release={_godot_string(template)}
binary_format/architecture="x86_64"
binary_format/embed_pck=false
"""
    changes = []
    for name, content, purpose in (
        ("project.godot", text, "Enable the pinned editor export hook in the restored copy"),
        ("export_presets.cfg", preset, "Create a standalone plaintext PCK in Godot Text mode"),
        (".gdmaim/.gdignore", "", "Exclude editor-only configuration"),
        (".gdmaim/export.cfg", cfg, "Set seed and out-of-project source map destination"),
        (WHITELIST_FILE, "".join(name + "\n" for name in whitelist), "Preserve explicit names"),
    ):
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
    env = dict(os.environ, TMP=host_path(profile), TEMP=host_path(profile), TMPDIR=host_path(profile),
               APPDATA=host_path(profile), LOCALAPPDATA=host_path(profile))
    env.pop("GODOT_SCRIPT_ENCRYPTION_KEY", None)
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


def _require_engine_success(status, log, phase):
    if status != 0 or _ENGINE_ERROR.search(log) or f"Godot Engine v{BANNER_VERSION}" not in log:
        raise Rejected("GODOT_FAILED", f"Godot {phase} failed or emitted an engine error. Inspect the private log.")


def export_pack(toolchain, stage, package, mappings, evidence, operation):
    install_fork(toolchain.archive, stage)
    cmd = (toolchain.editor_console, "--headless", "--path", stage)
    operation.step("importing restored Godot project")
    status, log = _invoke("import", (*cmd, "--editor", "--import"), stage, evidence, timeout=150)
    _require_engine_success(status, log, "import")
    operation.step("exporting Godot Text PCK")
    status, log = _invoke("export", (*cmd, "--export-pack", PRESET, package), stage, evidence, timeout=150)
    _require_engine_success(status, log, "export")
    counts = re.findall(rf"(?m)^{re.escape(COMPLETION)}([1-9]\d*)\s*$", log)
    maps = tuple(mappings.glob("*.gd.map"))
    if (len(counts) != 1 or len(maps) != 1 or not package.is_file()
            or tuple(package.parent.iterdir()) != (package,)):
        raise Rejected("EXPORT_INCOMPLETE", "Required GDMaim completion evidence, one private map, and a standalone PCK are required.")
    return int(counts[0]), maps[0]


def verify_export(workspace, plan, package, mapping_path, exported_script_count):
    options = plan.effective_options
    scripts, resources = set(options["scripts"]), set(options["resources"])
    whitelist = options["whitelist"]
    artifact, mapping = file_ref(package), file_ref(mapping_path)
    indexed = {entry.path: entry for entry in inspect_plain_pck(artifact, mapping_name=mapping_path.name)}
    raw = read_bounded(mapping.path, 128 * 1024**2)
    if not raw.startswith(b"\xff"):
        raise Rejected("MAPPING_INVALID", "Expected the uncompressed GDMaim source map.")
    document = json.loads(raw[1:])
    if (document.get("version") != "2.0" or core.digest(raw) != mapping.sha256
            or exported_script_count != len(scripts) or "project.binary" not in indexed):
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
    renamed = sum(old != new for old, new in symbols.items())
    if not renamed or all(core.file_digest(core.local_path(workspace.project.root, entry.path)) == entry.sha256
                          for entry in outputs):
        raise Rejected("EXPORT_INCOMPLETE", "No renamed symbols and changed script bytes were established.")
    path = workspace.evidence_root / "pck-index.json"
    core.write_json(path, {"identity": asdict(plan.native_carrier), "encryption": "plaintext", "sha256": artifact.sha256,
                           "entries": [asdict(entry) for entry in indexed.values()], "script_count": len(outputs),
                           "mapping_sha256": mapping.sha256, "renamed_symbol_count": renamed, "private_entries": []})
    evidence = evidence_file(path)
    native = NativeCarrierEvidence(plan.native_carrier, artifact, "build", "plaintext", (evidence,))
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


def require_probe(status, log, probe):
    _require_engine_success(status, log, "runtime probe")
    lines = iter(log.splitlines())
    if not all(any(line == expected for line in lines) for expected in probe.required_output):
        raise Rejected("PROBE_FAILED", "Runtime probe did not emit all required output in order.")
