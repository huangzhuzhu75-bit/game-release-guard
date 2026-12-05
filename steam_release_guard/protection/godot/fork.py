"""Recreate the repository's GDMaim Text-mode fork from a pinned local archive."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
from zipfile import ZipFile

from ... import core, project_backup
from .._io import Rejected
from ..profile import canonical_json

ENGINE = "4.6.3"
BANNER_VERSION = "4.6.3.stable.official.7d41c59c4"
GDMAIM = "29b0badea3e6e58123549fa331b0cc439cd3405f"
GDBC = "dd07dc05952f08afd189f957f57de30e4502dedf"
GODOT_CPP = "abe94570a16e38eec442d1c9acc0c518c479e725"
ADDON = "addons/gdmaim"
ARCHIVE_PREFIX = "gdmaim-0.4.0/" + ADDON + "/"
WHITELIST_FILE = ADDON + "/user/ignore_tokens.txt"
COMPLETION = "GRG_GDMAIM_M1 scripts="
MAP_READY = "GRG_GDMAIM_M3 private map sealed before PCK write"
ALLOWED_NAMES_FILE = ".gdmaim/grg-rename.txt"

_PINNED_FILES = {
    "archive": "9d526d3a71f86bc9213dc8a554859c868ec88e0569cd71de8e459be376549fec",
    "editor": "ef90e929ba1a6a4322860285d97f40f4aa349c90329a91b0e8b55b8df0f4cb00",
    "editor_console": "63b3b2208819714c9677fbfdd8217c5b7dee8ecf5f383502e826bc9e2227ff5a",
    "template": "91724f15024a3a545e28ccd83134403d31ce2323a38e51c95e4dfa282f732ab6",
    "template_console": "8c0d228f34db4d6a191b9a2247ec8cb595ac33357ac20c985484f21dc845f69c",
}
_PINNED_FILES_472 = {
    "archive": "9d526d3a71f86bc9213dc8a554859c868ec88e0569cd71de8e459be376549fec",
    "editor": "ab1824f85bfd8e0e4128182c000c4003a3e042245b2967848d089b2a04b22424",
    "editor_console": "c8f0a6bc45a19b33541501e57f6f7cd972ab18453743266339d495cbbe846643",
}
ENGINE_PROFILES = {
    "4.6.3": {
        "feature": "4.6",
        "banner": BANNER_VERSION,
        "pck_version": 3,
        "pck_engine": (4, 6, 3),
        "pins": _PINNED_FILES,
    },
    "4.7.2": {
        "feature": "4.7",
        "banner": "4.7.2.stable.official.ed1daf0bf",
        "pck_version": 4,
        "pck_engine": (4, 7, 2),
        "pins": _PINNED_FILES_472,
    },
}
FEATURE_TO_ENGINE = {profile["feature"]: version for version, profile in ENGINE_PROFILES.items()}
SUPPORTED_ENGINES = tuple(ENGINE_PROFILES)
_GDBC_DLL = "gdbc/windows/gdbc.windows.template_release.x86_64.dll"
_GDBC_SHA = "6a53f7d9d7131f51a7fc6ddbae362bd698aba45cfb9cf672798ca3c2acac2d1f"

_UID_FILTER = (
    '\nfunc _grg_filter_uid_cache(raw: PackedByteArray) -> PackedByteArray:\n'
    '\tvar filtered := PackedByteArray()\n'
    '\tfiltered.resize(4)\n'
    '\tvar kept := 0\n'
    '\tvar cursor := 4\n'
    '\tif raw.size() < cursor:\n'
    '\t\tpush_error("GRG M1: truncated UID cache header")\n'
    '\t\treturn raw\n'
    '\tfor i in range(raw.decode_u32(0)):\n'
    '\t\tif cursor + 12 > raw.size():\n'
    '\t\t\tpush_error("GRG M1: truncated UID cache entry")\n'
    '\t\t\treturn raw\n'
    '\t\tvar end := cursor + 12 + raw.decode_u32(cursor + 8)\n'
    '\t\tif end > raw.size():\n'
    '\t\t\tpush_error("GRG M1: truncated UID cache path")\n'
    '\t\t\treturn raw\n'
    '\t\tvar resource_path := raw.slice(cursor + 12, end).get_string_from_utf8()\n'
    '\t\tif not resource_path.begins_with(_addon_path):\n'
    '\t\t\tfiltered.append_array(raw.slice(cursor, end))\n'
    '\t\t\tkept += 1\n'
    '\t\tcursor = end\n'
    '\tif cursor != raw.size():\n'
    '\t\tpush_error("GRG M1: unexpected UID cache data")\n'
    '\t\treturn raw\n'
    '\tfiltered.encode_u32(0, kept)\n'
    '\treturn filtered\n\n'
)

# Exact, single-match edits against GDMaim 0.4.0. Keep its symbol engine and
# export hook intact. Avoid UI writes, clean export-only metadata, and record
# completion only after a Text export produced a closed source map.
_PATCHES = {
    "plugin.gd": (
        (
            "\tadd_export_plugin(script_processor)\n",
            "\tadd_export_plugin(script_processor)\n"
            "\tif DisplayServer.get_name() == \"headless\":\n\t\treturn\n",
        ),
        (
            "\tremove_export_plugin(script_processor)\n",
            "\tremove_export_plugin(script_processor)\n"
            "\tif DisplayServer.get_name() == \"headless\":\n\t\treturn\n",
        ),
    ),
    "export_plugin.gd": (
        (
            "\nvar settings : _Settings\n",
            '\nconst _GRG_UID_CACHE := "res://.godot/uid_cache.bin"\n'
            'const _GRG_EDITOR_PLUGINS := "editor_plugins/enabled"\n'
            "\nvar _grg_original_plugins: Variant\n"
            "var _grg_plugin_settings_changed := false\n"
            "\nvar settings : _Settings\n",
        ),
        (
            "\t_godot_files.flush()\n",
            '\tif DisplayServer.get_name() == "headless":\n'
            "\t\tif FileAccess.file_exists(_GRG_UID_CACHE):\n"
            "\t\t\tvar cache := FileAccess.get_file_as_bytes(_GRG_UID_CACHE)\n"
            "\t\t\t_godot_files.edit(_GRG_UID_CACHE, cache, _grg_filter_uid_cache(cache))\n"
            "\t\tif ProjectSettings.has_setting(_GRG_EDITOR_PLUGINS):\n"
            "\t\t\t_grg_original_plugins = ProjectSettings.get_setting(_GRG_EDITOR_PLUGINS)\n"
            "\t\t\tProjectSettings.set_setting(_GRG_EDITOR_PLUGINS, null)\n"
            "\t\t\t_grg_plugin_settings_changed = true\n"
            "\t_godot_files.flush()\n",
        ),
        (
            "func _export_end() -> void:\n",
            "func _export_end() -> void:\n"
            "\tif _grg_plugin_settings_changed:\n"
            "\t\tProjectSettings.set_setting(_GRG_EDITOR_PLUGINS, _grg_original_plugins)\n"
            "\t\t_grg_plugin_settings_changed = false\n",
        ),
        (
            "\nfunc _clean_libs(target_path : String) -> void:\n",
            _UID_FILTER + "\nfunc _clean_libs(target_path : String) -> void:\n",
        ),
        (
            "\t\tfile.close()\n\t\tprint(\"GDMaim - A source map",
            "\t\tfile.close()\n"
            "\t\tif settings.export_mode == settings.ExportMode.TEXT and not settings.source_map_inject_name:\n"
            f'\t\t\tprint("{COMPLETION}", _exported_script_count)\n'
            "\t\tprint(\"GDMaim - A source map",
        ),
    ),
}

# Godot 4.6.3 calls _export_begin before save_pack. Materialize Text-mode
# script/resource bytes and write the private map there. _export_file then
# supplies the already-obfuscated bytes to the engine's normal PCK writer.
_FORMAL_PATCHES = (
    ('\t_symbols.obfuscate_symbols()',
     f'\tvar allowed := FileAccess.get_file_as_string("res://{ALLOWED_NAMES_FILE}").split("\\n", false)\n'
     '\tfor symbol : SymbolTable.Symbol in _symbols._global_symbols.values() + _symbols._local_symbols:\n'
     '\t\tif not allowed.has(symbol.get_source_name()):\n'
     '\t\t\t_symbols.lock_symbol_name(symbol.get_source_name())\n'
     '\t_symbols.obfuscate_symbols()'),
    ('\t_godot_files.flush()\n',
     '\t_godot_files.flush()\n'
     '\t_grg_scripts.clear()\n'
     '\tfor ext : String in ["tscn", "tres", "scn", "res"]:\n'
     '\t\tfor resource_path : String in _get_files("res://", "." + ext):\n'
     '\t\t\tvar text : String = _binash.get_text(resource_path) if ext in ["scn", "res"] else FileAccess.get_file_as_string(resource_path)\n'
     '\t\t\tif text.is_empty():\n'
     '\t\t\t\tpush_error("GRG M3: could not prepare a mapped resource")\n'
     '\t\t\t\treturn\n'
     '\t\t\t_obfuscate_resource(resource_path, text)\n'
     '\tfor script_path : String in _src_obfuscators:\n'
     '\t\t_grg_scripts[script_path] = _obfuscate_script(script_path)\n'
     f'\tif _grg_write_map():\n\t\tprint("{MAP_READY}")\n\nvar _grg_scripts : Dictionary = {{}}\n'),
    ('\t_write_file_str(get_script().resource_path.get_base_dir() + "/.gitignore"',
     f'\tprint("{COMPLETION}", _exported_script_count)\n'
     '\t_grg_finish_export()\n\n\nfunc _grg_write_map() -> bool:\n'
     '\t_write_file_str(get_script().resource_path.get_base_dir() + "/.gitignore"'),
    ('\t\tif settings.export_mode == settings.ExportMode.TEXT and not settings.source_map_inject_name:\n'
     f'\t\t\tprint("{COMPLETION}", _exported_script_count)\n'
     '\t\tprint("GDMaim - A source map has been saved to \'" + full_source_map_path + "\'")\n'
     '\telse:\n\t\tpush_warning("GDMaim - Failed to write source map to \'" + full_source_map_path + "\'!")',
     '\t\treturn true\n\tpush_error("GRG M3: could not archive private source map")\n\treturn false\n\n\n'
     'func _grg_finish_export() -> void:'),
    ('_obfuscate_resource(path, FileAccess.get_file_as_string(path))', '_res_obfuscators[path].get_data()'),
    ('var data : String = _binash.get_text(path)\n\t\t\t\n\t\t\tif !data.is_empty():\n'
     '\t\t\t\tdata = _obfuscate_resource(path, data)',
     'var data : String = _res_obfuscators[path].get_data()\n\t\t\t\n\t\t\tif !data.is_empty():'),
    ('var code : String = _obfuscate_script(path)', 'var code : String = _grg_scripts[path]'),
)


@dataclass(frozen=True)
class Toolchain:
    archive: Path
    editor: Path
    template: Path

    def __post_init__(self):
        for role in ("archive", "editor", "template"):
            object.__setattr__(self, role, Path(getattr(self, role)).expanduser().absolute())

    @property
    def editor_console(self):
        return self.editor.with_name(self.editor.stem + "_console.exe")

    @property
    def template_console(self):
        return self.template.with_name(self.template.stem + "_console.exe")

    def verify(self, *, custom_template=False, formal=False, engine=ENGINE):
        if engine not in ENGINE_PROFILES:
            raise Rejected("UNSUPPORTED_PROJECT", f"Unsupported Godot engine version: {engine}")
        profile = ENGINE_PROFILES[engine]
        raw_pins = profile["pins"]
        if not custom_template and "template" not in raw_pins:
            raise Rejected("DEPENDENCY_MISMATCH", f"Godot {engine} requires a receipt-bound custom release template.", field="template")
        pins = {role: digest for role, digest in raw_pins.items()
                if not custom_template or role not in {"template", "template_console"}}
        for role, expected in pins.items():
            path = project_backup.safe_path(getattr(self, role))
            if not path.is_file() or core.file_digest(path) != expected:
                raise Rejected("DEPENDENCY_MISMATCH", f"Godot M1 requires the pinned {role} bytes.",
                               field=role)
        return {
            "godot": profile["banner"], "gdmaim": f"0.4.0@{GDMAIM}",
            "gdbc": f"1.2.0@{GDBC}", "godot_cpp": GODOT_CPP,
            "sha256": {**pins, "gdbc_windows_x64": _GDBC_SHA},
            "fork_sha256": core.digest(canonical_json([_PATCHES, _FORMAL_PATCHES] if formal else _PATCHES)),
        }


def install_fork(archive, staging, *, formal=False):
    """Install only the addon and the existing Windows x64 gdbc library."""
    archive = project_backup.safe_path(archive)
    if core.file_digest(archive) != _PINNED_FILES["archive"]:
        raise Rejected("DEPENDENCY_MISMATCH", "Pinned GDMaim archive changed.")
    installed = set()
    with ZipFile(archive) as bundle:
        for member in bundle.infolist():
            if member.is_dir() or not member.filename.startswith(ARCHIVE_PREFIX):
                continue
            name = project_backup.relative_name(member.filename.removeprefix(ARCHIVE_PREFIX))
            if name.startswith("gdbc/") and name not in {_GDBC_DLL, "gdbc/gdbc.gdextension", "gdbc/LICENSE.md"}:
                continue
            path = core.local_path(staging, ADDON + "/" + name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(member) as source, path.open("xb") as output:
                if name in _PATCHES:
                    text = source.read().decode("utf-8")
                    patches = _PATCHES[name]
                    if formal and name == "export_plugin.gd":
                        patches += _FORMAL_PATCHES
                    for old, new in patches:
                        if text.count(old) != 1:
                            raise Rejected("DEPENDENCY_MISMATCH", "Pinned GDMaim patch context changed.")
                        text = text.replace(old, new, 1)
                    output.write(text.encode("utf-8"))
                else:
                    shutil.copyfileobj(source, output)
            installed.add(name)
    if not {*_PATCHES, _GDBC_DLL, "gdbc/gdbc.gdextension", "plugin.cfg"} <= installed:
        raise Rejected("DEPENDENCY_MISMATCH", "Pinned GDMaim addon is incomplete.")
    if core.file_digest(core.local_path(staging, ADDON + "/" + _GDBC_DLL)) != _GDBC_SHA:
        raise Rejected("DEPENDENCY_MISMATCH", "Pinned gdbc DLL changed.")
