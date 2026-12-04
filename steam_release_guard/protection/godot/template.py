"""Build a private Godot 4.6.3 Windows x64 release template with a local asset lease."""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import struct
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
from ._process import run_private
from .export import host_path
from .lease import COMPILE_KEY, LocalGodotKeyProvider, asset_lease, child_environment, key_version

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
BUILD_OPTIONS = (
    "platform=windows", "arch=x86_64", "target=template_release", "use_mingw=yes", "use_llvm=yes",
    "windows_subsystem=console", "optimize=none", "lto=none", "debug_symbols=no", "d3d12=no",
    "vulkan=no", "opengl3=yes", "brotli=no", "disable_3d=yes", "modules_enabled_by_default=no",
    "module_gdscript_enabled=yes", "module_text_server_fb_enabled=yes", "module_freetype_enabled=yes",
)


def _template_descriptor(artifact, version):
    return {"schema": 1, "engine": TEMPLATE_VERSION, "target": TARGET, "source_commit": SOURCE_COMMIT,
            "input_sha256": PINS, "build_options": list(BUILD_OPTIONS), "key_version": asdict(version),
            "template_sha256": artifact.sha256, "template_size": artifact.size}


def template_binding(template, receipt, version):
    template, receipt = map(project_backup.safe_path, (template, receipt))
    if template.name != TEMPLATE_NAME or not template.is_file() or not receipt.is_file():
        raise Rejected("TEMPLATE_MISMATCH", "The private Godot release template and its build receipt are required.")
    artifact = file_ref(template)
    raw = read_bounded(receipt, 32 * 1024)
    try:
        record = json.loads(raw)
    except (ValueError, UnicodeError):
        raise Rejected("TEMPLATE_MISMATCH", "The Godot template build receipt is invalid.") from None
    expected = _template_descriptor(artifact, version)
    if canonical_json(record) != canonical_json(expected):
        raise Rejected("TEMPLATE_MISMATCH", "The Godot template bytes, build recipe or key version differ from the receipt.")
    return {**expected, "receipt_sha256": core.digest(raw)}


def require_template_key(template, material, *, operation):
    """Check the pinned compiler's Windows data section for the leased Godot key in memory."""
    with template.open("rb") as binary:
        header = binary.read(64)
        if len(header) != 64 or header[:2] != b"MZ":
            raise Rejected("TEMPLATE_MISMATCH", "The custom Godot template is not a Windows x64 PE image.")
        binary.seek(int.from_bytes(header[60:64], "little"))
        pe = binary.read(24)
        if len(pe) != 24 or pe[:6] != b"PE\0\0\x64\x86":
            raise Rejected("TEMPLATE_MISMATCH", "The custom Godot template is not a Windows x64 PE image.")
        section_count = int.from_bytes(pe[6:8], "little")
        binary.seek(int.from_bytes(pe[20:22], "little"), os.SEEK_CUR)
        sections = [binary.read(40) for _ in range(min(section_count, 96))]
        for section in sections:
            if len(section) != 40 or section[:8].rstrip(b"\0") != b".data":
                continue
            size, offset = struct.unpack_from("<II", section, 16)
            binary.seek(offset)
            tail = b""
            while size:
                operation.check_cancel()
                chunk = binary.read(min(size, 1024**2))
                if not chunk:
                    break
                window = tail + chunk
                if material in window:
                    return
                tail = window[-31:]
                size -= len(chunk)
    raise Rejected("TEMPLATE_KEY_MISMATCH", "The custom Godot template does not contain the leased asset key.")


def _extract_source(archive, work, operation):
    with tarfile.open(archive, "r|xz") as source:
        for member in source:
            operation.check_cancel()
            path = PurePosixPath(member.name)
            if (not path.parts or path.parts[0] != SOURCE_NAME or ".." in path.parts or "\\" in member.name):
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
    root = work / SOURCE_NAME
    if (root / ".git/HEAD").read_text(encoding="ascii").strip() != SOURCE_COMMIT:
        raise Rejected("DEPENDENCY_MISMATCH", "The Godot source revision differs from the pinned release.")
    return root


def build_template(source_archive, llvm_archive, scons_archive, work, provider, version, *, jobs=4, operation=None):
    if os.name != "nt" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise Rejected("NOT_VERIFIED", "The Godot M2 template build requires a Windows x64 host.")
    if type(jobs) is not int or not 1 <= jobs <= 32:
        raise Rejected("TEMPLATE_BUILD_FAILED", "Choose between 1 and 32 compile jobs.")
    op = operation or Operation()
    work = project_backup.safe_path(work)
    archives = dict(zip(PINS, map(project_backup.safe_path, (source_archive, llvm_archive, scons_archive))))
    for role, path in archives.items():
        op.check_cancel()
        if not path.is_file() or core.file_digest(path) != PINS[role]:
            raise Rejected("DEPENDENCY_MISMATCH", "A Godot template build input differs from its pinned digest.", field=role)
    work.mkdir(parents=True, exist_ok=False)
    tmp, scons = work / "temp", work / "scons"
    tmp.mkdir()
    root = _extract_source(archives["godot_source"], work, op)
    for role, destination in (("llvm_mingw", work), ("scons", scons)):
        with zipfile.ZipFile(archives[role]) as archive:
            for member in archive.infolist():
                op.check_cancel()
                archive.extract(member, destination)
    llvm = work / LLVM_NAME
    command = [sys.executable, "-B", "-m", "SCons", "--no-site-dir", "--cache-disable", f"-j{jobs}",
               *BUILD_OPTIONS, f"mingw_prefix={host_path(llvm)}"]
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
            env[COMPILE_KEY] = material.hex()
            try:
                record["exit_code"], output = run_private(command, host_path(root), env, operation=op, timeout=1800)
            finally:
                env.pop(COMPILE_KEY, None)
            record["key_option_observed"] = b"Compiling Godot with custom `SCRIPT_AES256_ENCRYPTION_KEY`" in output
            template = root / "bin" / TEMPLATE_NAME
            if record["exit_code"] != 0 or not record["key_option_observed"] or not template.is_file():
                raise Rejected("TEMPLATE_BUILD_FAILED", "The pinned Godot build did not produce the requested keyed release template.")
            require_template_key(template, material, operation=op)
            version_code, banner = run_private([host_path(template), "--version"], host_path(tmp), env,
                                               operation=op, timeout=20)
            if version_code != 0 or banner.strip() != TEMPLATE_VERSION.encode("ascii"):
                raise Rejected("TEMPLATE_MISMATCH", "The compiled Godot template reported an unexpected engine version.")
            descriptor = _template_descriptor(file_ref(template), version)
        for name in ("LICENSE.txt", "COPYRIGHT.txt"):
            shutil.copyfile(root / name, work / name)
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
    args = parser.parse_args(argv)
    try:
        version = key_version(args.key_version)
        provider = LocalGodotKeyProvider.consume_environment(version.version)
        try:
            receipt, template, descriptor = build_template(args.source_archive, args.llvm_zip, args.scons_wheel,
                                                           args.work, provider, version, jobs=args.jobs)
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
