"""Build a private Godot (4.6.3 or 4.7.2) Windows x64 release template with a local asset lease."""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import tarfile
import zipfile
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from ... import core, project_backup
from ...advanced.common import read_bounded
from ...operations import Cancelled, GuardError, Operation, safe_error
from .._io import Rejected, file_ref
from ..profile import canonical_json
from ._pairing import require_pairing
from ._process import run_private
from ._residue import require_no_key_residue
from ._template_source import SOURCE_PATCH_SHA256, prepare_split_source, source_patch_sha256
from .export import host_path
from .lease import LocalGodotKeyProvider, asset_lease, child_environment, key_version

TARGET = "windows-x86_64"
SOURCE_NAME = "godot-4.6.3-stable"
SOURCE_COMMIT = "7d41c59c457bd5a245092b4e7eb2d833e3b3f8c3"
TEMPLATE_VERSION = "4.6.3.stable.custom_build.7d41c59c4"
LLVM_NAME = "llvm-mingw-20261202-ucrt-x86_64"
TEMPLATE_NAME = "godot.windows.template_release.x86_64.llvm.exe"
PINS = {
    "godot_source": "2261028c0dfc10e0cf4800a5b2e5a57ea241f72965162327f5764d536a69a46a",
    "llvm_mingw": "89853ceeae5863c9e69b13576d0da910b586aff5b250a3a4c2951cd71b497158",
    "scons": "bd9d1c52f908d874eba92a8c0c0a8dcf2ed9f3b88ab956d0fce1da479c4e7126",
}
NOTICE_SHA256 = {
    "LICENSE.txt": "b0435e3b3e4e55238f05f4b306f30524a1b2e20147810d436eaa554fa6855c80",
    "COPYRIGHT.txt": "b3330849267d56ddd3d62a513817506606c2195034411fe05859f0140bff9d8a",
}
BUILD_OPTIONS = (
    "platform=windows", "arch=x86_64", "target=template_release", "use_mingw=yes", "use_llvm=yes",
    "windows_subsystem=console", "optimize=none", "lto=none", "debug_symbols=no", "d3d12=no",
    "vulkan=no", "opengl3=yes", "brotli=no", "disable_3d=yes", "modules_enabled_by_default=no",
    "module_gdscript_enabled=yes", "module_text_server_fb_enabled=yes", "module_freetype_enabled=yes",
)
BUILD_OPTIONS_3D = (
    "platform=windows", "arch=x86_64", "target=template_release", "use_mingw=yes", "use_llvm=yes",
    "windows_subsystem=console", "optimize=none", "lto=none", "debug_symbols=no", "d3d12=no",
    "vulkan=no", "opengl3=yes", "brotli=no", "disable_3d=no", "modules_enabled_by_default=no",
    "module_gdscript_enabled=yes", "module_text_server_fb_enabled=yes", "module_freetype_enabled=yes",
)

TEMPLATE_ENGINES = {
    "4.6.3": {
        "source_name": SOURCE_NAME,
        "source_commit": SOURCE_COMMIT,
        "template_version": TEMPLATE_VERSION,
        "pins": PINS,
        "notice_sha256": NOTICE_SHA256,
    },
    "4.7.2": {
        "source_name": "godot-4.7.2-stable",
        "source_commit": "ed1daf0bf001b61586d9930840f2f1394092c079",
        "template_version": "4.7.2.stable.custom_build.ed1daf0bf",
        "pins": {
            "godot_source": "a18ce0ccec3ecc40b0dd6c4f5132ca934e9fb7c2979717940ff32aee1eb35481",
            "llvm_mingw": PINS["llvm_mingw"],
            "scons": PINS["scons"],
        },
        "notice_sha256": {
            "LICENSE.txt": "b0435e3b3e4e55238f05f4b306f30524a1b2e20147810d436eaa554fa6855c80",
            "COPYRIGHT.txt": "cb1980c88089573bcacd7221d777c689bb8bbd778799f24c27fca0fe5f774d6d",
        },
    },
}
TEMPLATE_VERSION_TO_ENGINE = {cfg["template_version"]: eng for eng, cfg in TEMPLATE_ENGINES.items()}


def _engine_cfg(engine="4.6.3"):
    if engine == "4.6.3":
        return {
            "source_name": SOURCE_NAME,
            "source_commit": SOURCE_COMMIT,
            "template_version": TEMPLATE_VERSION,
            "pins": PINS,
            "notice_sha256": NOTICE_SHA256,
        }
    if engine not in TEMPLATE_ENGINES:
        raise Rejected("UNSUPPORTED_PROJECT", f"Unsupported Godot template engine: {engine}")
    return TEMPLATE_ENGINES[engine]


def template_version_for(engine="4.6.3"):
    return _engine_cfg(engine)["template_version"]


def _template_descriptor(artifact, version, *, engine="4.6.3", enable_3d=False):
    cfg = _engine_cfg(engine)
    options = BUILD_OPTIONS_3D if enable_3d else BUILD_OPTIONS
    return {"schema": 2, "engine": cfg["template_version"], "target": TARGET, "source_commit": cfg["source_commit"],
            "input_sha256": cfg["pins"], "build_options": list(options), "key_version": asdict(version),
            "source_patch_sha256": source_patch_sha256(engine), "template_sha256": artifact.sha256,
            "template_size": artifact.size, "build_pairing_verified": True,
            "key_residue": {"raw": 0, "hex_lower": 0, "hex_upper": 0}, "notice_sha256": cfg["notice_sha256"]}


def template_binding(template, receipt, version, *, engine=None):
    template, receipt = map(project_backup.safe_path, (template, receipt))
    if template.name != TEMPLATE_NAME or not template.is_file() or not receipt.is_file():
        raise Rejected("TEMPLATE_MISMATCH", "The private Godot release template and its build receipt are required.")
    artifact = file_ref(template)
    raw = read_bounded(receipt, 32 * 1024)
    try:
        record = json.loads(raw)
    except (ValueError, UnicodeError):
        raise Rejected("TEMPLATE_MISMATCH", "The Godot template build receipt is invalid.") from None
    resolved_engine = TEMPLATE_VERSION_TO_ENGINE.get(record.get("engine"))
    if resolved_engine is None and record.get("engine") == TEMPLATE_VERSION:
        resolved_engine = "4.6.3"
    if resolved_engine is None or (engine is not None and resolved_engine != engine):
        raise Rejected("TEMPLATE_MISMATCH", "The Godot template receipt engine does not match the project engine.")
    enable_3d = "disable_3d=no" in (record.get("build_options") or ())
    expected = _template_descriptor(artifact, version, engine=resolved_engine, enable_3d=enable_3d)
    if canonical_json(record) != canonical_json(expected):
        raise Rejected("TEMPLATE_MISMATCH", "The Godot template bytes, build recipe or key version differ from the receipt.")
    return {**expected, "receipt_sha256": core.digest(raw)}


def template_notices(directory, *, engine="4.6.3"):
    if engine not in TEMPLATE_ENGINES:
        raise Rejected("TEMPLATE_MISMATCH", f"Unsupported Godot template engine: {engine}")
    notices = []
    for name, expected in _engine_cfg(engine)["notice_sha256"].items():
        path = core.local_path(directory, name)
        if not path.is_file():
            raise Rejected("TEMPLATE_MISMATCH", "A required Godot release notice is missing.", path=name)
        item = file_ref(path)
        if item.sha256 != expected:
            raise Rejected("TEMPLATE_MISMATCH", "A required Godot release notice has changed.", path=name)
        notices.append(item)
    return tuple(notices)


def _extract_source(archive, work, operation, *, engine="4.6.3"):
    cfg = TEMPLATE_ENGINES[engine]
    source_name = cfg["source_name"]
    with tarfile.open(archive, "r|xz") as source:
        for member in source:
            operation.check_cancel()
            path = PurePosixPath(member.name)
            if (not path.parts or path.parts[0] != source_name or ".." in path.parts or "\\" in member.name):
                raise Rejected("DEPENDENCY_MISMATCH", "Unexpected path in the official Godot source archive.")
            target = work.joinpath(*path.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.extractfile(member) as original, target.open("xb") as copy:
                    shutil.copyfileobj(original, copy)
            elif not member.islnk() and not member.issym():
                raise Rejected("DEPENDENCY_MISMATCH", "Unexpected entry in the official Godot source archive.")
    root = work / source_name
    if (root / ".git/HEAD").read_text(encoding="ascii").strip() != cfg["source_commit"]:
        raise Rejected("DEPENDENCY_MISMATCH", "The Godot source revision differs from the pinned release.")
    return root


def build_template(source_archive, llvm_archive, scons_archive, work, provider, version, *, jobs=4, operation=None,
                   engine="4.6.3", enable_3d=False):
    if os.name != "nt" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise Rejected("NOT_VERIFIED", "The Godot M2 template build requires a Windows x64 host.")
    if engine not in TEMPLATE_ENGINES:
        raise Rejected("UNSUPPORTED_PROJECT", f"Unsupported Godot template engine: {engine}")
    if type(jobs) is not int or not 1 <= jobs <= 32:
        raise Rejected("TEMPLATE_BUILD_FAILED", "Choose between 1 and 32 compile jobs.")
    cfg = TEMPLATE_ENGINES[engine]
    pins = cfg["pins"]
    options = BUILD_OPTIONS_3D if enable_3d else BUILD_OPTIONS
    op = operation or Operation()
    work = project_backup.safe_path(work)
    archives = dict(zip(pins, map(project_backup.safe_path, (source_archive, llvm_archive, scons_archive))))
    for role, path in archives.items():
        op.check_cancel()
        if not path.is_file() or core.file_digest(path) != pins[role]:
            raise Rejected("DEPENDENCY_MISMATCH", "A Godot template build input differs from its pinned digest.", field=role)
    work.mkdir(parents=True, exist_ok=False)
    tmp, scons = work / "temp", work / "scons"
    tmp.mkdir()
    root = _extract_source(archives["godot_source"], work, op, engine=engine)
    for role, destination in (("llvm_mingw", work), ("scons", scons)):
        with zipfile.ZipFile(archives[role]) as archive:
            for member in archive.infolist():
                op.check_cancel()
                archive.extract(member, destination)
    llvm = work / LLVM_NAME
    command = [sys.executable, "-B", "-m", "SCons", "--no-site-dir", "--cache-disable", f"-j{jobs}",
               *options, f"mingw_prefix={host_path(llvm)}"]
    env = child_environment()
    for name in ("SCONSFLAGS", "SCONS_CACHE", "SCONS_CACHE_LIMIT", "SCONS_CACHE_MSVC_CONFIG", "PYTHONHOME",
                 "CC", "CXX", "CFLAGS", "CXXFLAGS", "LDFLAGS"):
        env.pop(name, None)
    env.update(TEMP=host_path(tmp), TMP=host_path(tmp), TMPDIR=host_path(tmp), PYTHONNOUSERSITE="1",
               PYTHONPATH=host_path(scons), PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    env["PATH"] = os.pathsep.join((host_path(llvm / "bin"), str(Path(sys.executable).parent), env["PATH"]))
    record = {"schema": 1, "argv": command, "cwd": host_path(root), "key_version": asdict(version),
              "host": platform.platform(), "python": platform.python_version(), "status": "FAILED",
              "start_utc": datetime.now(timezone.utc).isoformat(), "exit_code": None}
    try:
        with asset_lease(provider, version, op) as material:
            prepare_split_source(root, material, operation=op, engine=engine)
            record["source_patch_sha256"] = source_patch_sha256(engine)
            record["exit_code"], _ = run_private(command, host_path(root), env, operation=op, timeout=2400)
            template = root / "bin" / TEMPLATE_NAME
            if record["exit_code"] != 0 or not template.is_file():
                raise Rejected("TEMPLATE_BUILD_FAILED", "The pinned Godot build did not produce the requested keyed release template.")
            artifact = file_ref(template)
            record["key_residue"] = require_no_key_residue(artifact.path, material, operation=op, expected=artifact)
            version_code, banner = run_private([host_path(artifact.path), "--version"], host_path(tmp), env,
                                               operation=op, timeout=20)
            if version_code != 0 or banner.strip() != cfg["template_version"].encode("ascii"):
                raise Rejected("TEMPLATE_MISMATCH", "The compiled Godot template reported an unexpected engine version.")
            require_pairing(artifact, version, material, work, operation=op, engine=engine)
            descriptor = _template_descriptor(artifact, version, engine=engine, enable_3d=enable_3d)
        for notice in template_notices(root, engine=engine):
            shutil.copyfile(notice.path, work / notice.path.name)
        template_notices(work, engine=engine)
        receipt = work / "template.json"
        core.write_json(receipt, descriptor)
        record.update(status="BUILT", template=host_path(template), **descriptor)
        return receipt, template, descriptor
    finally:
        record["end_utc"] = datetime.now(timezone.utc).isoformat()
        core.write_json(work / "template-build.json", record)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-archive", type=Path, required=True)
    parser.add_argument("--llvm-zip", type=Path, required=True)
    parser.add_argument("--scons-wheel", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--key-version", type=int, required=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--engine", choices=tuple(TEMPLATE_ENGINES), default="4.6.3")
    parser.add_argument("--enable-3d", action="store_true")
    args = parser.parse_args(argv)
    try:
        version = key_version(args.key_version)
        provider = LocalGodotKeyProvider.consume_environment(version.version)
        try:
            receipt, template, descriptor = build_template(args.source_archive, args.llvm_zip, args.scons_wheel,
                                                           args.work, provider, version, jobs=args.jobs,
                                                           engine=args.engine, enable_3d=args.enable_3d)
        finally:
            provider.close()
    except (Cancelled, KeyboardInterrupt):
        return 130
    except Rejected as error:
        print(json.dumps({"status": "FAILED", "error": asdict(error.result("template").error)}, indent=2))
        return 2
    except (GuardError, OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
        print(json.dumps({"status": "FAILED", "message": safe_error(error)}, indent=2))
        return 1
    print(json.dumps({"status": "BUILT", "receipt": host_path(receipt), "template": host_path(template), **descriptor}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
