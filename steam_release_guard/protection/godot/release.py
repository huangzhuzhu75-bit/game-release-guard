"""Authenticate an exact Godot distribution before creating a game process."""
from __future__ import annotations

import ctypes as c
import hashlib
import os
import re
from contextlib import ExitStack, contextmanager, nullcontext
from ctypes import wintypes as w
from dataclasses import asdict
from datetime import datetime, timezone
from time import perf_counter_ns

from ... import core, project_backup
from ...advanced import integrity
from ...advanced.common import read_bounded, shape
from ...operations import GuardError
from .._io import Rejected, file_ref
from .._native import SODIUM_VERSION, Sodium
from ..grgpack import RELEASE_DOMAIN
from ..models import NativeCarrierIdentity
from ..profile import canonical_json
from ._desktop import run_pairing_process
from ._signing import signing_version
from .adapter import M3_VERSION
from .export import Probe, evidence_file, host_path, require_probe
from .fork import ENGINE
from .lease import child_environment, key_version
from .template import TARGET, TEMPLATE_VERSION

MANIFEST = "release.json"
SIGNATURE = "release.ed25519"
FILES = ("COPYRIGHT.txt", "LICENSE.txt", "trial.exe", "trial.pck")
LIMIT = 64 * 1024**2
_SHA = re.compile(r"[0-9a-f]{64}")
_OPEN_REPARSE_POINT = 0x00200000
_DIRECTORY = 0x10
_DEVICE = 0x40
_REPARSE_POINT = 0x400


class _FileAttributeTagInfo(c.Structure):
    _fields_ = [("attributes", w.DWORD), ("tag", w.DWORD)]


def release_binding(plan, plan_sha256, signer, after_build_sha256):
    return {"plan_sha256": plan_sha256, "profile_sha256": plan.profile_sha256,
            "source_manifest_sha256": plan.source_manifest_sha256, "after_build_sha256": after_build_sha256,
            "engine": "godot", "engine_version": ENGINE, "target": TARGET, "adapter_version": M3_VERSION,
            "carrier": asdict(plan.native_carrier), "asset_key_version": asdict(plan.key_versions[0]),
            "signer": asdict(signer), "probe": {**plan.effective_options["probe"], "scene": plan.effective_options["scene"]}}


def checked_probe(scene, arguments, output):
    if (not isinstance(scene, str) or not scene.startswith("res://") or not scene.endswith((".tscn", ".scn"))):
        raise ValueError("Expected a Godot main scene resource path.")
    project_backup.relative_name(scene.removeprefix("res://"))
    probe = Probe(tuple(arguments), tuple(output))
    if (len(probe.required_output) < 2 or not probe.required_output[0].startswith(f"PROBE_MAIN scene={scene} ")
            or probe.required_output[-1] != "PROBE_END PASS"):
        raise ValueError("A formal probe needs a main-scene marker followed by PROBE_END PASS.")
    return probe


def _binding(document, build_id, plan_sha256):
    metadata = document["protection"]
    digests = {"plan_sha256", "profile_sha256", "source_manifest_sha256", "after_build_sha256"}
    shape(metadata, digests | {"engine", "engine_version", "target", "adapter_version",
                               "carrier", "asset_key_version", "signer", "probe"})
    if (any(not isinstance(metadata[name], str) or not _SHA.fullmatch(metadata[name]) for name in digests)
            or (metadata["engine"], metadata["engine_version"], metadata["target"], metadata["adapter_version"])
            != ("godot", ENGINE, TARGET, M3_VERSION)):
        raise ValueError("Invalid native release scope.")
    carrier = NativeCarrierIdentity(**metadata["carrier"])
    if (carrier.kind, carrier.protection_stage, carrier.build_id, carrier.relative_path) != ("godot-pck", "build", build_id, "trial.pck"):
        raise ValueError("Invalid native release carrier.")
    try:
        signer = signing_version(metadata["signer"]["version"])
        asset = key_version(metadata["asset_key_version"]["version"])
    except Rejected:
        raise ValueError("Invalid native release key versions.") from None
    if metadata["signer"] != asdict(signer) or metadata["asset_key_version"] != asdict(asset):
        raise ValueError("Invalid native release key versions.")
    options = metadata["probe"]
    shape(options, {"scene", "arguments", "required_output"})
    if any(type(options[name]) is not list or len(options[name]) > 512 for name in ("arguments", "required_output")):
        raise ValueError("Invalid native release probe.")
    probe = checked_probe(options["scene"], options["arguments"], options["required_output"])
    if metadata["plan_sha256"] != plan_sha256:
        raise Rejected("RELEASE_PLAN_MISMATCH", "The signed manifest is for a different approved plan.")
    return metadata, signer, probe


def _candidate_paths(root):
    try:
        with os.scandir(root) as listing:
            entries = {item.name: item for item in listing}
    except (FileNotFoundError, NotADirectoryError):
        raise Rejected("RELEASE_FILE_MISSING", "The candidate directory is missing.") from None
    names = set(entries)
    missing = set(FILES) - names
    if missing:
        raise Rejected("RELEASE_FILE_MISSING", "A required distribution file is missing.", path=sorted(missing)[0])
    if names != set(FILES):
        raise Rejected("RELEASE_CANDIDATE_DIRTY", "The candidate contains an unexpected file or directory.")
    if not all(item.is_file(follow_symlinks=False)
               and not getattr(item.stat(follow_symlinks=False), "st_file_attributes", 0) & _REPARSE_POINT
               for item in entries.values()):
        raise Rejected("RELEASE_CANDIDATE_DIRTY", "The candidate must contain regular distribution files.")
    return tuple(root / name for name in FILES)


@contextmanager
def _hold_distribution(root, paths):
    """Keep the same Windows file handles through hashing and process exit."""
    import msvcrt

    kernel = c.WinDLL("kernel32.dll", winmode=0x800, use_last_error=True)
    create, attributes, close = kernel.CreateFileW, kernel.GetFileInformationByHandleEx, kernel.CloseHandle
    create.restype = w.HANDLE
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    attributes.restype = w.BOOL
    attributes.argtypes = [w.HANDLE, c.c_int, w.LPVOID, w.DWORD]
    close.restype, close.argtypes = w.BOOL, [w.HANDLE]

    def open_locked(path, *, directory):
        access = 0x80 if directory else 0x80000000  # FILE_READ_ATTRIBUTES / GENERIC_READ
        flags = _OPEN_REPARSE_POINT | (0x02000000 if directory else 0x80)
        handle = create(str(path), access, 1, None, 3, flags, None)  # FILE_SHARE_READ, OPEN_EXISTING
        if handle == c.c_void_p(-1).value or not handle:
            raise Rejected("RELEASE_CANDIDATE_BUSY", "A distribution path could not be held read-only.", path=path.name)
        info = _FileAttributeTagInfo()
        if (not attributes(handle, 9, c.byref(info), c.sizeof(info))  # FileAttributeTagInfo
                or info.attributes & (_REPARSE_POINT | _DEVICE) or bool(info.attributes & _DIRECTORY) != directory):
            close(handle)
            raise Rejected("RELEASE_CANDIDATE_DIRTY", "A held distribution path is not a regular file or directory.", path=path.name)
        return handle

    with ExitStack() as holds:
        holds.callback(close, open_locked(root, directory=True))
        readers = {}
        for path in paths:
            handle = open_locked(path, directory=False)
            try:
                descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY)
            except OSError:
                close(handle)
                raise
            holds.callback(os.close, descriptor)
            readers[path.name] = holds.enter_context(os.fdopen(descriptor, "rb", buffering=0, closefd=False))
        yield readers


def _verify_held_files(readers, files, operation):
    reads = byte_count = 0
    with memoryview(bytearray(1024 * 1024)) as buffer:
        for row in files:
            name, size = row["path"], row["bytes"]
            file = readers[name]
            checksum, length = hashlib.sha256(), 0
            if os.fstat(file.fileno()).st_size != size:
                raise Rejected("RELEASE_FILE_CHANGED", "A distribution file differs from its signed size.", path=name)
            while True:
                operation.check_cancel()
                count = file.readinto(buffer)
                reads += 1
                if not count:
                    break
                length += count
                if length > size:
                    break
                checksum.update(buffer[:count])
            if length != size or checksum.hexdigest() != row["sha256"]:
                raise Rejected("RELEASE_FILE_CHANGED", "A distribution file differs from its signed SHA-256.", path=name)
            byte_count += length
    return {"file_streams": len(files), "read_calls": reads, "bytes_hashed": byte_count}


@contextmanager
def verified_release(root, manifest, signature, *, plan_sha256, manifest_sha256, build_id, sodium, trust,
                     operation, hold_files=False, expected_binding=None):
    operation.check_cancel()
    if not isinstance(sodium, Sodium):
        raise Rejected("NOT_VERIFIED", "The pinned Ed25519 backend is unavailable.")
    if not all(isinstance(value, str) and _SHA.fullmatch(value) for value in (plan_sha256, manifest_sha256)):
        raise Rejected("RELEASE_MANIFEST_INVALID", "Independent plan and manifest SHA-256 pins are required.")
    try:
        root, manifest, signature = map(project_backup.safe_path, (root, manifest, signature))
        project_backup.disjoint(root, manifest)
        project_backup.disjoint(root, signature)
        raw = read_bounded(manifest, LIMIT)
    except (GuardError, OSError):
        raise Rejected("RELEASE_MANIFEST_INVALID", "The bounded release manifest is missing, unreadable or misplaced.") from None
    if core.digest(raw) != manifest_sha256:
        raise Rejected("RELEASE_MANIFEST_PIN", "The release manifest bytes differ from the independent pin.")
    try:
        document = integrity.parse_manifest(raw, build_id, native=True)
        if (raw != canonical_json(document) or document["mutable"] != [] or type(document["created_utc"]) is not str
                or datetime.fromisoformat(document["created_utc"].replace("Z", "+00:00")).utcoffset() != timezone.utc.utcoffset(None)
                or tuple(entry["path"] for entry in document["files"]) != FILES
                or any(not entry["bytes"] for entry in document["files"])):
            raise ValueError("Invalid native immutable file inventory.")
        metadata, version, probe = _binding(document, build_id, plan_sha256)
    except (GuardError, KeyError, TypeError, ValueError):
        raise Rejected("RELEASE_MANIFEST_INVALID", "The native release manifest has invalid fields, format or inventory.") from None
    if expected_binding is not None and canonical_json(metadata) != canonical_json(expected_binding):
        raise Rejected("RELEASE_PLAN_MISMATCH", "The signed release scope differs from the audited plan.")
    public = trust.get(version)
    if public is None or public.version != version:
        raise Rejected("RELEASE_SIGNER_UNTRUSTED", "The manifest signing version has no independently trusted public key.")
    try:
        detached = read_bounded(signature, 64)
    except (GuardError, OSError):
        raise Rejected("RELEASE_SIGNATURE_INVALID", "The detached signature is missing or has the wrong size.") from None
    if not sodium.verify(public.public_key, RELEASE_DOMAIN + raw, detached):
        raise Rejected("RELEASE_SIGNATURE_INVALID", "Ed25519 rejected the manifest in the formal P0 release domain.")
    paths = _candidate_paths(root)
    with _hold_distribution(root, paths) if hold_files else nullcontext() as readers:
        if readers is not None:
            io = _verify_held_files(readers, document["files"], operation)
        else:
            missing, unexpected, changed, _ = integrity.compare_inventory(root, document, operation=operation)
            if missing or unexpected:
                raise Rejected("RELEASE_CANDIDATE_DIRTY", "The distribution inventory changed during verification.")
            if changed:
                raise Rejected("RELEASE_FILE_CHANGED", "A distribution file differs from its signed SHA-256.", path=changed[0])
            io = None
        operation.check_cancel()
        gate = {"status": "VERIFIED", "domain": RELEASE_DOMAIN[:-1].decode("ascii"), "algorithm": "Ed25519",
                "libsodium": SODIUM_VERSION, "build_id": build_id, "plan_sha256": plan_sha256,
                "release_utc": document["created_utc"], "verified_utc": datetime.now(timezone.utc).isoformat(),
                "manifest_sha256": manifest_sha256, "signature_sha256": core.digest(detached),
                "protection": metadata, "files": document["files"]}
        if io is not None:
            gate["integrity_io"] = io
        yield gate, probe


def run_probe(root, probe, evidence, operation, *, gate=None, started_ns=None):
    """Observe actual process creation, scene readiness and the ordered input probe."""
    profile = evidence / "runtime-profile"
    profile.mkdir()
    env = {name: value for name, value in child_environment().items() if not name.upper().startswith("GODOT_")}
    env.update({name: host_path(profile) for name in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR")})
    root = project_backup.safe_path(root)
    command = [host_path(root / "trial.exe"), "--headless", "--", *probe.arguments]
    log = evidence / "runtime.log"
    begin = perf_counter_ns()
    marker = probe.required_output[0].encode("utf-8")
    ready = None
    attempt = {"start_count": 0, "argv": command, "cwd": host_path(root), "verified_manifest_sha256": None}
    if gate is not None:
        attempt["verified_manifest_sha256"] = gate["manifest_sha256"]
        attempt["verification_ms"] = (begin - started_ns) / 1e6

    def spawned(pid):
        attempt.update(start_count=1, process_id=pid, started_utc=datetime.now(timezone.utc).isoformat())
        core.write_json(evidence / "runtime-spawn.json", attempt)

    def observed(data):
        nonlocal ready
        if ready is None and marker in data.splitlines():
            ready = perf_counter_ns()

    status, raw, alerts = run_pairing_process(command, host_path(root), log, env, operation=operation, timeout=30,
                                             on_start=spawned, on_output=observed)
    attempt.update(exit_code=status, acknowledged_alerts=alerts, log=asdict(evidence_file(log)),
                   ended_utc=datetime.now(timezone.utc).isoformat(), elapsed_ms=(perf_counter_ns() - begin) / 1e6,
                   launch_to_scene_ms=None if ready is None else (ready - begin) / 1e6,
                   request_to_scene_ms=None if ready is None else (ready - (started_ns or begin)) / 1e6)
    if gate is not None:
        attempt["plan_sha256"] = gate["plan_sha256"]
        attempt["files"] = gate["files"]
    core.write_json(evidence / "runtime.json", attempt)
    if alerts or ready is None or attempt["start_count"] != 1:
        raise Rejected("PROBE_FAILED", "The verified candidate did not reach its approved main scene.")
    require_probe(status, raw.decode("utf-8", errors="replace"), probe, banner=TEMPLATE_VERSION)
    return attempt


def verify_and_probe(root, manifest, signature, *, evidence, operation, on_verified=None, **pins):
    if os.name != "nt":
        raise Rejected("NOT_VERIFIED", "The Godot release probe requires a Windows x64 host.")
    started = perf_counter_ns()
    root, evidence = map(project_backup.safe_path, (root, evidence))
    project_backup.disjoint(root, evidence)
    with verified_release(root, manifest, signature, operation=operation, hold_files=True, **pins) as (gate, probe):
        if on_verified is not None:
            on_verified(gate)
        operation.check_cancel()
        core.write_json(evidence / "runtime-gate.json", gate)
        _candidate_paths(root)
        operation.check_cancel()
        attempt = run_probe(root, probe, evidence, operation, gate=gate, started_ns=started)
        _candidate_paths(root)
        return gate, attempt
