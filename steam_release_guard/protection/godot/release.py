"""Authenticate an exact Godot distribution before creating a game process."""
from __future__ import annotations

import ctypes as c
import hashlib
import os
import re
import stat
import subprocess
from contextlib import ExitStack, contextmanager, nullcontext
from ctypes import wintypes as w
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, perf_counter_ns

from ... import core, project_backup
from ...advanced import integrity
from ...advanced.common import shape
from ...operations import Cancelled, GuardError
from .._io import Rejected, file_ref
from .._native import SODIUM_VERSION, Sodium
from ..models import NativeCarrierIdentity
from ..profile import canonical_json
from . import _chunks
from ._runtime_common import ENGINE, M3_VERSION, RELEASE_DOMAIN, SUPPORTED_ENGINES, TARGET, Probe, evidence_file, host_path
from ._signing import signing_version
from .lease import child_environment, key_version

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


_WIN_HOLD_APIS = None


def _win_hold_apis():
    global _WIN_HOLD_APIS
    if _WIN_HOLD_APIS is None:
        kernel = c.WinDLL("kernel32.dll", winmode=0x800, use_last_error=True)
        create, attributes, close = kernel.CreateFileW, kernel.GetFileInformationByHandleEx, kernel.CloseHandle
        create.restype = w.HANDLE
        create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
        attributes.restype = w.BOOL
        attributes.argtypes = [w.HANDLE, c.c_int, w.LPVOID, w.DWORD]
        close.restype, close.argtypes = w.BOOL, [w.HANDLE]
        _WIN_HOLD_APIS = (create, attributes, close)
    return _WIN_HOLD_APIS


def release_binding(plan, plan_sha256, signer, after_build_sha256, file_chunks, *, engine_version=None):
    resolved_engine = engine_version
    if resolved_engine is None:
        from .fork import ENGINE_PROFILES
        banner = plan.effective_options.get("toolchain", {}).get("godot")
        resolved_engine = next((ver for ver, prof in ENGINE_PROFILES.items() if prof["banner"] == banner), ENGINE)
    return {"plan_sha256": plan_sha256, "profile_sha256": plan.profile_sha256,
            "source_manifest_sha256": plan.source_manifest_sha256, "after_build_sha256": after_build_sha256,
            "engine": "godot", "engine_version": resolved_engine, "target": TARGET, "adapter_version": M3_VERSION,
            "carrier": asdict(plan.native_carrier), "asset_key_version": asdict(plan.key_versions[0]),
            "signer": asdict(signer), "probe": {**plan.effective_options["probe"], "scene": plan.effective_options["scene"]},
            "file_chunks": file_chunks}


def native_manifest(build_id, files, binding):
    data = canonical_json({"schema": 2, "algorithm": "SHA256", "build_id": integrity.build_id(build_id),
                           "created_utc": core.utc_now(), "files": files, "mutable": [], "protection": binding})
    if len(data) > LIMIT:
        raise Rejected("RELEASE_MANIFEST_INVALID", "The Godot release manifest exceeds the supported size.")
    return data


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
                               "carrier", "asset_key_version", "signer", "probe"}, {"file_chunks"})
    if (any(not isinstance(metadata[name], str) or not _SHA.fullmatch(metadata[name]) for name in digests)
            or (metadata["engine"], metadata["target"], metadata["adapter_version"]) != ("godot", TARGET, M3_VERSION)
            or metadata["engine_version"] not in SUPPORTED_ENGINES):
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
    if "file_chunks" in metadata:
        _chunks.validate(metadata["file_chunks"], document["files"])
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

    create, attributes, close = _win_hold_apis()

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


def _verify_held_files(readers, files, operation, *, chunks=None, hold_stack=None):
    if chunks is not None:
        return _chunks.verify_held(readers, files, chunks, operation, hold_stack=hold_stack)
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


def _snapshot(root, paths, operation):
    with ExitStack() as stack:
        if os.name == "nt":
            readers = stack.enter_context(_hold_distribution(root, paths))
        else:
            readers = {path.name: stack.enter_context(path.open("rb")) for path in paths}
        result = _chunks.snapshot(readers, operation)
        _candidate_paths(root)
        if os.name != "nt":
            for path in paths:
                if not os.path.samestat(os.fstat(readers[path.name].fileno()), path.lstat()):
                    raise Rejected("RELEASE_FILE_CHANGED", "A distribution path was replaced during verification.", path=path.name)
        return result


def snapshot_distribution(root, *, operation):
    root = project_backup.safe_path(root)
    files, chunks, _ = _snapshot(root, _candidate_paths(root), operation)
    return files, chunks


def _read_signed_blob(path, limit):
    """Read an already checked path with a bounded allocation from the open file."""
    with path.open("rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
            raise GuardError("Invalid signed input file or size.")
        data = file.read(info.st_size + 1)
        if len(data) != info.st_size:
            raise GuardError("Signed input size changed during the read.")
        return data


def _release_paths(root, manifest, signature):
    try:
        paths = []
        checked = set()
        for value in (root, manifest, signature):
            path = Path(value).expanduser().absolute()
            for part in (path, *path.parents):
                spelling = str(part)
                if spelling not in checked:
                    if core.linked(part):
                        raise GuardError("Release paths must not contain symlinks or junctions.")
                    checked.add(spelling)
            paths.append(core.absolute_path(path))
        root, manifest, signature = paths
        project_backup.disjoint(root, manifest)
        project_backup.disjoint(root, signature)
    except (GuardError, OSError):
        raise Rejected("RELEASE_MANIFEST_INVALID", "The release manifest or signature path is invalid.") from None
    return root, manifest, signature


@contextmanager
def verified_release(root, manifest, signature, *, operation, **pins):
    operation.check_cancel()
    with _verified_release(*_release_paths(root, manifest, signature), operation=operation, **pins) as proof:
        yield proof


@contextmanager
def _verified_release(root, manifest, signature, *, plan_sha256, manifest_sha256, build_id, sodium, trust,
                      operation, hold_files=False, expected_binding=None):
    operation.check_cancel()
    if not isinstance(sodium, Sodium):
        raise Rejected("NOT_VERIFIED", "The pinned Ed25519 backend is unavailable.")
    if not all(isinstance(value, str) and _SHA.fullmatch(value) for value in (plan_sha256, manifest_sha256)):
        raise Rejected("RELEASE_MANIFEST_INVALID", "Independent plan and manifest SHA-256 pins are required.")
    try:
        raw = _read_signed_blob(manifest, LIMIT)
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
        detached = _read_signed_blob(signature, 64)
    except (GuardError, OSError):
        raise Rejected("RELEASE_SIGNATURE_INVALID", "The detached signature is missing or has the wrong size.") from None
    if not sodium.verify(public.public_key, RELEASE_DOMAIN + raw, detached):
        raise Rejected("RELEASE_SIGNATURE_INVALID", "Ed25519 rejected the manifest in the formal P0 release domain.")
    paths = _candidate_paths(root)
    chunks = metadata.get("file_chunks")
    with ExitStack() as hold_stack:
        readers = hold_stack.enter_context(_hold_distribution(root, paths)) if hold_files else None
        if readers is not None:
            io = _verify_held_files(readers, document["files"], operation, chunks=chunks, hold_stack=hold_stack)
        elif chunks is not None:
            files, observed_chunks, io = _snapshot(root, paths, operation)
            for expected, actual, expected_chunks, actual_chunks in zip(document["files"], files, chunks["files"],
                                                                       observed_chunks["files"]):
                if expected != actual or expected_chunks != actual_chunks:
                    raise Rejected("RELEASE_FILE_CHANGED", "A distribution file differs from its signed SHA-256.",
                                   path=expected["path"])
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


def run_probe(root, probe, evidence, operation, *, gate=None, started_ns=None, _verified_root=False):
    """Observe actual process creation, scene readiness and the ordered input probe."""
    profile = evidence / "runtime-profile"
    profile.mkdir()
    env = {name: value for name, value in child_environment().items() if not name.upper().startswith("GODOT_")}
    env.update({name: host_path(profile) for name in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR")})
    if not _verified_root:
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

    from ._desktop import run_pairing_process
    from .export import require_probe
    from .template import TEMPLATE_VERSION, template_version_for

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
    banner = template_version_for(gate["protection"]["engine_version"]) if gate is not None else TEMPLATE_VERSION
    require_probe(status, raw.decode("utf-8", errors="replace"), probe, banner=banner)
    return attempt


_RESOLUTION = re.compile(r"^[1-9]\d{2,3}x[1-9]\d{2,3}$")


def _request_window_close(pid: int) -> None:
    """Politely send WM_CLOSE to top-level windows belonging to pid on Windows."""
    if os.name != "nt":
        return
    try:
        user32 = c.WinDLL("user32.dll", winmode=0x800, use_last_error=True)
        enum_cb = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        def callback(hwnd, _):
            owner = w.DWORD()
            user32.GetWindowThreadProcessId(hwnd, c.byref(owner))
            if owner.value == pid:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            return True

        user32.EnumWindows(enum_cb(callback), 0)
    except OSError:
        pass


def _reap_windowed_child(proc) -> None:
    """Close, terminate if needed, and wait for a spawned windowed child process."""
    if proc.poll() is None:
        _request_window_close(proc.pid)
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5.0)
    else:
        proc.wait()


def _checked_profile_dir(profile_dir, *disjoint_paths):
    try:
        resolved = project_backup.safe_path(profile_dir)
        for other in disjoint_paths:
            if other is not None:
                project_backup.disjoint(resolved, project_backup.safe_path(other))
    except (GuardError, OSError):
        raise Rejected("INVALID_LAUNCH_OPTIONS", "Persistent player profile directory must be a safe path outside release, manifest and evidence.") from None
    return resolved


def run_windowed(root, evidence, operation, *, gate, started_ns=None, resolution="800x600", timeout=None,
                 user_args=(), profile_dir=None, _verified_root=False):
    """Launch the verified Godot candidate in windowed mode while distribution handles remain held."""
    if not isinstance(resolution, str) or not _RESOLUTION.fullmatch(resolution):
        raise Rejected("INVALID_LAUNCH_OPTIONS", "Window resolution must look like 800x600.")
    if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0):
        raise Rejected("INVALID_LAUNCH_OPTIONS", "Window timeout must be a positive number of seconds.")
    operation.check_cancel()
    gate_path = evidence / "runtime-gate.json"
    if not gate_path.is_file():
        raise Rejected("RECEIPT_MISSING", "Durable pre-launch verification receipt is missing.")
    gate_receipt_sha256 = core.file_digest(gate_path)
    if not _verified_root:
        root = project_backup.safe_path(root)
    if profile_dir is None:
        profile = evidence / "runtime-profile"
        profile.mkdir()
        tmp_dir = profile
        profile_mode = "isolated"
    else:
        profile = _checked_profile_dir(profile_dir, root, evidence)
        profile.mkdir(parents=True, exist_ok=True)
        tmp_dir = profile / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        profile_mode = "persistent"
    env = {name: value for name, value in child_environment().items() if not name.upper().startswith("GODOT_")}
    env.update({
        "APPDATA": host_path(profile),
        "LOCALAPPDATA": host_path(profile),
        "TEMP": host_path(tmp_dir),
        "TMP": host_path(tmp_dir),
        "TMPDIR": host_path(tmp_dir),
    })
    command = [host_path(root / "trial.exe"), "--windowed", "--resolution", resolution]
    if user_args:
        command.extend(["--", *user_args])
    log = evidence / "runtime.log"
    begin = perf_counter_ns()
    attempt = {
        "mode": "windowed",
        "profile_mode": profile_mode,
        "profile_dir": host_path(profile),
        "start_count": 0,
        "argv": command,
        "cwd": host_path(root),
        "verified_manifest_sha256": gate["manifest_sha256"],
        "plan_sha256": gate["plan_sha256"],
        "gate_receipt_sha256": gate_receipt_sha256,
        "verification_ms": None if started_ns is None else (begin - started_ns) / 1e6,
    }
    operation.check_cancel()
    timed_out = False
    with log.open("xb") as log_handle:
        proc = subprocess.Popen(
            command,
            cwd=host_path(root),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )
        attempt.update(start_count=1, process_id=proc.pid, started_utc=datetime.now(timezone.utc).isoformat())
        try:
            core.write_json(evidence / "runtime-spawn.json", attempt)
            deadline = None if timeout is None else monotonic() + float(timeout)
            while True:
                wait_slice = 0.2
                if deadline is not None:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        timed_out = True
                        _request_window_close(proc.pid)
                        try:
                            proc.wait(timeout=3.0)
                        except subprocess.TimeoutExpired:
                            proc.terminate()
                            proc.wait(timeout=5.0)
                        break
                    wait_slice = min(wait_slice, remaining)
                try:
                    proc.wait(timeout=wait_slice)
                    break
                except subprocess.TimeoutExpired:
                    operation.check_cancel()
        except BaseException as error:
            _reap_windowed_child(proc)
            attempt.update(
                status="POST_SPAWN_FAILED",
                exit_code=proc.returncode,
                timed_out=timed_out,
                ended_utc=datetime.now(timezone.utc).isoformat(),
                elapsed_ms=(perf_counter_ns() - begin) / 1e6,
                files=gate["files"],
                failure_reason=type(error).__name__,
            )
            try:
                core.write_json(evidence / "runtime.json", attempt)
            except (OSError, GuardError):
                pass
            if isinstance(error, (Cancelled, KeyboardInterrupt)):
                raise
            raise Rejected(
                "WINDOW_POST_SPAWN_FAILED",
                f"Windowed launch failed after process start (pid={proc.pid}, start_count=1, exit_code={proc.returncode}); child process was reaped.",
                path=str(evidence / "runtime-spawn.json"),
            ) from None
    attempt.update(
        exit_code=proc.returncode,
        timed_out=timed_out,
        log=asdict(evidence_file(log)),
        ended_utc=datetime.now(timezone.utc).isoformat(),
        elapsed_ms=(perf_counter_ns() - begin) / 1e6,
        files=gate["files"],
    )
    core.write_json(evidence / "runtime.json", attempt)
    if proc.returncode != 0:
        raise Rejected(
            "WINDOW_EXIT_FAILED",
            f"The verified windowed game exited with code {proc.returncode} (pid={proc.pid}, timed_out={timed_out}).",
            path=str(evidence / "runtime.json"),
        )
    return attempt


def verify_and_launch_window(root, manifest, signature, *, evidence, operation, new_evidence=True,
                             resolution="800x600", timeout=None, user_args=(), profile_dir=None, **pins):
    """Verify Ed25519 + all distribution chunks, persist runtime-gate.json, and launch windowed under the same holds."""
    if os.name != "nt":
        raise Rejected("NOT_VERIFIED", "The Godot windowed launch gate requires a Windows x64 host.")
    if not isinstance(resolution, str) or not _RESOLUTION.fullmatch(resolution):
        raise Rejected("INVALID_LAUNCH_OPTIONS", "Window resolution must look like 800x600.")
    if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0):
        raise Rejected("INVALID_LAUNCH_OPTIONS", "Window timeout must be a positive number of seconds.")
    started = perf_counter_ns()
    operation.check_cancel()
    root, manifest, signature = _release_paths(root, manifest, signature)
    evidence = project_backup.safe_path(evidence)
    project_backup.disjoint(root, evidence)
    resolved_profile = None
    if profile_dir is not None:
        resolved_profile = _checked_profile_dir(profile_dir, root, evidence, manifest, signature)
    if new_evidence:
        if evidence.exists():
            raise Rejected("OUTPUT_EXISTS", "Choose a new private launch evidence directory.")
        for item in (manifest, signature):
            project_backup.disjoint(evidence, item)
    with _verified_release(root, manifest, signature, operation=operation, hold_files=True, **pins) as (gate, _probe):
        operation.check_cancel()
        core.write_json(evidence / "runtime-gate.json", gate)
        _candidate_paths(root)
        operation.check_cancel()
        attempt = run_windowed(root, evidence, operation, gate=gate, started_ns=started,
                               resolution=resolution, timeout=timeout, user_args=user_args,
                               profile_dir=resolved_profile, _verified_root=True)
        _candidate_paths(root)
        return gate, attempt


def verify_and_probe(root, manifest, signature, *, evidence, operation, on_verified=None, new_evidence=False, **pins):
    if os.name != "nt":
        raise Rejected("NOT_VERIFIED", "The Godot release probe requires a Windows x64 host.")
    started = perf_counter_ns()
    operation.check_cancel()
    root, manifest, signature = _release_paths(root, manifest, signature)
    evidence = project_backup.safe_path(evidence)
    project_backup.disjoint(root, evidence)
    if new_evidence:
        if evidence.exists():
            raise Rejected("OUTPUT_EXISTS", "Choose a new private probe evidence directory.")
        for item in (manifest, signature):
            project_backup.disjoint(evidence, item)
    with _verified_release(root, manifest, signature, operation=operation, hold_files=True, **pins) as (gate, probe):
        if on_verified is not None:
            on_verified(gate)
        operation.check_cancel()
        core.write_json(evidence / "runtime-gate.json", gate)
        _candidate_paths(root)
        operation.check_cancel()
        attempt = run_probe(root, probe, evidence, operation, gate=gate, started_ns=started, _verified_root=True)
        _candidate_paths(root)
        return gate, attempt
