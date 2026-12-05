"""Zero-dependency local MCP (Model Context Protocol) stdio server for Game Release Guard.

Exposes read-only audit/scan/verify tools and consent-gated backup/staging tools over standard
JSON-RPC 2.0 stdio (supporting both newline-delimited JSON-RPC per MCP 2024-11-05 / 2025-03-26
and Content-Length framed messages). Never runs engine builds, never touches network/secrets,
and requires explicit dry_run=false + confirm=true before writing backup or staging outputs;
grg_audit never modifies inspected projects/builds or writes reports, but acquires the 0-byte
host cooperative lock writer.lock under SRG_LOCK_DIRECTORY on first use.
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import __version__, core, project_backup, staging
from .advanced import binary, integrity, security, unreal
from .operations import GuardError, Operation
from .protection._io import Rejected
from .protection.godot import scan as godot_scan

SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "game-release-guard"


def _tool_definitions() -> list[dict[str, Any]]:
    return [
        {
            "name": "grg_plan",
            "description": "Read-only release adaptation preview for a Unity 6 (6000.x) or Unreal Engine 5.x project.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Absolute path to Unity project root or UE .uproject/root."},
                    "encrypt_pak_index": {"type": "boolean", "default": False, "description": "UE only: preview Pak-index encryption (requires existing 256-bit key)."},
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_audit",
            "description": (
                "Read-only release readiness audit of a Unity 6 or UE 5.x project and optional packaged build directory. "
                "Never modifies inspected project/build files and never writes HTML/JSON report files; acquires the 0-byte "
                "host cooperative lock file writer.lock under SRG_LOCK_DIRECTORY (default <temp>/steam-release-guard-locks) "
                "on first call to serialize against concurrent write operations."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Absolute path to Unity project root or UE .uproject/root."},
                    "build": {"type": "string", "description": "Optional packaged build directory (never the source project root)."},
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_security_inspect",
            "description": "Read-only static triage of C#/C++/INI files for secret literals, client economy writes, cheat hooks, and authority clues.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Absolute path to Unity or UE project root."},
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_unity_inspect",
            "description": "Read-only inspection of a Unity Windows build (PE/DLL imports, Managed vs IL2CPP indicators, metadata).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Absolute path to Unity project root."},
                    "build": {"type": "string", "description": "Absolute path to packaged Unity Windows build directory."},
                },
                "required": ["project", "build"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_integrity_verify",
            "description": "Read-only SHA-256 verification of a packaged build directory against an independently pinned manifest.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "build": {"type": "string", "description": "Absolute path to packaged build directory."},
                    "manifest": {"type": "string", "description": "Absolute path to release manifest JSON."},
                    "build_id": {"type": "string", "description": "Expected build identifier."},
                    "expected_manifest_sha256": {"type": "string", "description": "Independently trusted 64-hex SHA-256 of the manifest file."},
                },
                "required": ["build", "manifest", "build_id", "expected_manifest_sha256"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_unreal_plan",
            "description": "Read-only preview of Unreal Engine 5.x container policy (pak-only / pak+iostore) and CryptoKeys config changes.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Absolute path to UE .uproject or project root."},
                    "config": {"type": "string", "description": "Absolute path to Unreal policy JSON (schema 2)."},
                },
                "required": ["project", "config"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_godot_scan",
            "description": "Read-only Godot 4.6.3 / 4.7.2 project scan reporting GDScript files, auto-preserved dict-key whitelist, and review findings.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Absolute path to Godot project directory containing project.godot."},
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_backup_verify",
            "description": "Read-only SHA-256 verification of a full project backup created by Game Release Guard.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "backup": {"type": "string", "description": "Absolute path to the backup folder containing srg-project-backup.json."},
                },
                "required": ["backup"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_backup",
            "description": "Preview (default dry_run=true) or create (requires dry_run=false and confirm=true) a full verified project backup.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": "Absolute path to source project directory."},
                    "backup_dir": {"type": "string", "description": "Optional parent folder outside the project for the backup."},
                    "dry_run": {"type": "boolean", "default": True, "description": "Preview only when true (default)."},
                    "confirm": {"type": "boolean", "default": False, "description": "Explicit owner consent required when dry_run is false."},
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
        },
        {
            "name": "grg_stage",
            "description": "Preview (default dry_run=true) or execute (requires dry_run=false and confirm=true) release staging and private symbol separation.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "build": {"type": "string", "description": "Absolute path to raw packaged engine build directory."},
                    "release": {"type": "string", "description": "Absolute path to a new empty release depot directory."},
                    "symbols": {"type": "string", "description": "Absolute path to a new empty private symbols directory."},
                    "project": {"type": "string", "description": "Optional source project root to enforce disjointness."},
                    "dry_run": {"type": "boolean", "default": True, "description": "Preview only when true (default)."},
                    "confirm": {"type": "boolean", "default": False, "description": "Explicit owner consent required when dry_run is false."},
                },
                "required": ["build", "release", "symbols"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
        },
    ]


TOOLS = _tool_definitions()
TOOL_MAP = {t["name"]: t for t in TOOLS}


def _require_str(args: dict[str, Any], key: str) -> str:
    val = args.get(key)
    if not isinstance(val, str) or not val.strip():
        raise GuardError(f"Expected non-empty string for argument '{key}'.")
    return val


def _optional_str(args: dict[str, Any], key: str) -> str | None:
    val = args.get(key)
    if val is None:
        return None
    if not isinstance(val, str) or not val.strip():
        raise GuardError(f"Expected non-empty string for optional argument '{key}'.")
    return val


def _optional_bool(args: dict[str, Any], key: str, default: bool) -> bool:
    val = args.get(key, default)
    if type(val) is not bool:
        raise GuardError(f"Expected boolean for argument '{key}'.")
    return val


def _check_allowed_args(tool_name: str, args: dict[str, Any]) -> None:
    if not isinstance(args, dict):
        raise GuardError("Tool arguments must be a JSON object.")
    schema = TOOL_MAP[tool_name]["inputSchema"]
    allowed = set(schema["properties"])
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise GuardError(f"Unknown argument(s) for {tool_name}: {', '.join(unknown)}")


def execute_tool(name: str, arguments: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
    """Execute one MCP tool safely. Returns (structured_payload, is_error)."""
    if name not in TOOL_MAP:
        return {"status": "ERROR", "error": f"Unknown tool: {name}"}, True
    args = {} if arguments is None else arguments
    try:
        _check_allowed_args(name, args)
        op = Operation()

        if name == "grg_plan":
            proj = core.detect_project(_require_str(args, "project"))
            enc_idx = _optional_bool(args, "encrypt_pak_index", False)
            changes = core.plan(proj, encrypt_index=enc_idx)
            return {
                "status": "PLANNED",
                "engine": proj.engine,
                "version": proj.version,
                "project_root": str(proj.root),
                "change_count": len(changes),
                "changes": [{"path": c.path, "purpose": c.purpose, "before_sha256": c.before_sha256} for c in changes],
            }, False

        if name == "grg_audit":
            proj = core.detect_project(_require_str(args, "project"))
            build_arg = _optional_str(args, "build")
            report = core.audit(proj, build=Path(build_arg) if build_arg else None, operation=op)
            return {
                "status": report.get("release_status", "AUDITED"),
                "automated_gate": report.get("automated_gate"),
                "engine": report.get("engine"),
                "engine_version": report.get("engine_version"),
                "findings": report.get("findings", []),
            }, False

        if name == "grg_security_inspect":
            proj = core.detect_project(_require_str(args, "project"))
            res = security.audit(proj, operation=op)
            return {"status": "INSPECTED", "result": res}, False

        if name == "grg_unity_inspect":
            proj = core.detect_project(_require_str(args, "project"))
            if proj.engine != "unity":
                raise GuardError("grg_unity_inspect requires a Unity project.")
            res = binary.unity_audit(proj, Path(_require_str(args, "build")))
            return {"status": "INSPECTED", "result": res}, False

        if name == "grg_integrity_verify":
            res = integrity.verify(
                Path(_require_str(args, "build")),
                Path(_require_str(args, "manifest")),
                _require_str(args, "build_id"),
                _require_str(args, "expected_manifest_sha256"),
                operation=op,
            )
            matched = res.get("status") == "INTEGRITY_MATCH"
            return {"status": res.get("status"), "result": res}, (not matched)

        if name == "grg_unreal_plan":
            proj = core.detect_project(_require_str(args, "project"))
            if proj.engine != "unreal":
                raise GuardError("grg_unreal_plan requires an Unreal Engine project.")
            cfg = unreal.read_json(Path(_require_str(args, "config")))
            planned = unreal.UnrealAdapter().plan(proj, cfg)
            return {
                "status": "PLANNED",
                "engine": proj.engine,
                "version": proj.version,
                "container_policy": cfg.get("container_policy"),
                "change_count": len(planned),
                "changes": [{"path": c.path, "purpose": c.purpose, "before_sha256": c.before_sha256} for c in planned],
            }, False

        if name == "grg_godot_scan":
            root = project_backup.safe_path(_require_str(args, "project"))
            descriptor = core.local_path(root, "project.godot")
            if not descriptor.is_file():
                raise GuardError("Expected a Godot project directory containing project.godot.")
            rel_names = sorted(
                p.relative_to(root).as_posix()
                for p in core.walk_files(root, {".git", ".godot", ".gdmaim", core.STATE}, op)
            )
            scanned = godot_scan.scan_project(root, rel_names, operation=op)
            return {
                "status": "SCANNED",
                "project_root": str(root),
                "script_count": len(scanned.scripts),
                "scripts": list(scanned.scripts),
                "resources": list(scanned.resources),
                "whitelist_count": len(scanned.whitelist),
                "whitelist": list(scanned.whitelist),
                "pending_review": list(scanned.pending_review),
                "findings": [asdict(f) for f in scanned.findings],
            }, False

        if name == "grg_backup_verify":
            res = project_backup.verify(Path(_require_str(args, "backup")), operation=op)
            return {"status": res.get("status", "VERIFIED"), "result": res}, False

        if name == "grg_backup":
            proj_obj = core.detect_project(_require_str(args, "project"))
            bkp_arg = _optional_str(args, "backup_dir")
            dest = Path(bkp_arg) if bkp_arg else None
            dry_run = _optional_bool(args, "dry_run", True)
            confirm = _optional_bool(args, "confirm", False)
            if dry_run:
                res = project_backup.preview(proj_obj, dest, operation=op)
                return {"status": "DRY_RUN", "result": res}, False
            if not confirm:
                raise GuardError("Refusing to write backup without confirm=true when dry_run=false.")
            res = project_backup.create(proj_obj, dest, operation=op)
            return {"status": res.get("status", "COMPLETE"), "result": res}, False

        if name == "grg_stage":
            build_p = Path(_require_str(args, "build"))
            rel_p = Path(_require_str(args, "release"))
            sym_p = Path(_require_str(args, "symbols"))
            proj_arg = _optional_str(args, "project")
            dry_run = _optional_bool(args, "dry_run", True)
            confirm = _optional_bool(args, "confirm", False)
            if dry_run:
                res = staging.preview(build_p, rel_p, sym_p, operation=op)
                return {"status": "DRY_RUN", "result": res}, False
            if not confirm:
                raise GuardError("Refusing to stage release without confirm=true when dry_run=false.")
            proj_obj = core.detect_project(proj_arg) if proj_arg else None
            res = staging.stage_release(build_p, rel_p, sym_p, operation=op, project=proj_obj)
            return {"status": res.get("status", "COMPLETE"), "result": res}, False

        return {"status": "ERROR", "error": f"Unhandled tool: {name}"}, True
    except (GuardError, Rejected, ValueError, OSError) as err:
        code = getattr(err, "code", type(err).__name__)
        return {"status": "ERROR", "code": code, "error": str(err)}, True


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request/notification. Returns response dict or None for notifications."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return {
            "jsonrpc": "2.0",
            "id": msg.get("id") if isinstance(msg, dict) else None,
            "error": {"code": -32600, "message": "Invalid JSON-RPC 2.0 Request."},
        }

    method = msg["method"]
    has_id = "id" in msg
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if not has_id:
        # JSON-RPC notifications (e.g., notifications/initialized, notifications/cancelled) get no reply
        return None

    if method == "initialize":
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        negotiated = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "tools/call requires a string 'name' parameter."},
            }
        tool_name = params["name"]
        if tool_name not in TOOL_MAP:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Unknown tool: {tool_name}"},
            }
        payload, is_error = execute_tool(tool_name, params.get("arguments"))
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                "structuredContent": payload,
                "isError": is_error,
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def handle_payload(payload: Any) -> dict[str, Any] | list[dict[str, Any]] | None:
    """Process one JSON-RPC 2.0 request/notification or JSON-RPC batch array."""
    if isinstance(payload, list):
        if not payload:
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid JSON-RPC 2.0 Request: empty batch."},
            }
        replies: list[dict[str, Any]] = []
        for item in payload:
            reply = handle_message(item)
            if reply is not None:
                replies.append(reply)
        return replies if replies else None
    return handle_message(payload)


def _read_message(stream) -> tuple[dict[str, Any] | None, str, bool]:
    """Read one JSON-RPC message. Returns (parsed_or_none, framing_mode, eof)."""
    while True:
        first = stream.readline()
        if not first:
            return None, "jsonl", True
        stripped = first.strip()
        if not stripped:
            continue
        lower = stripped.lower()
        if lower.startswith(b"content-length:"):
            try:
                length = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                return None, "framed", False
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            if len(body) != length:
                return None, "framed", True
            try:
                return json.loads(body.decode("utf-8")), "framed", False
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None, "framed", False
        try:
            return json.loads(stripped.decode("utf-8")), "jsonl", False
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, "jsonl", False


def _write_message(stream, payload: dict[str, Any] | list[dict[str, Any]], framing: str) -> None:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if framing == "framed":
        header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
        stream.write(header + raw)
    else:
        stream.write(raw + b"\n")
    stream.flush()


def serve_stdio(stdin=None, stdout=None) -> int:
    in_stream = stdin if stdin is not None else sys.stdin.buffer
    out_stream = stdout if stdout is not None else sys.stdout.buffer
    while True:
        msg, framing, eof = _read_message(in_stream)
        if eof:
            return 0
        if msg is None:
            _write_message(
                out_stream,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error: invalid JSON."}},
                framing,
            )
            continue
        response = handle_payload(msg)
        if response is not None:
            _write_message(out_stream, response, framing)


def main() -> int:
    return serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
