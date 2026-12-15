"""Zero-dependency local MCP (Model Context Protocol) stdio server for Game Release Guard.

Exposes read-only audit/scan/verify tools and consent-gated backup/staging tools over standard
JSON-RPC 2.0 stdio (supporting both newline-delimited JSON-RPC per MCP 2024-11-05 / 2025-03-26
and Content-Length framed messages). Never runs engine builds, never touches network/secrets,
and requires explicit dry_run=false + confirm=true before writing backup or staging outputs;
grg_audit never modifies inspected projects/builds or writes reports, but acquires the 0-byte
host cooperative lock writer.lock under SRG_LOCK_DIRECTORY on first use.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sys
import threading
from collections import OrderedDict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import __version__, authenticode, core, demo_check as demo_scope_check, engines_scan, patch_check as build_patch_check, profile as deployment_profile, project_backup, staging
from .advanced import binary, integrity, security, unreal
from .operations import GuardError, Operation
from .protection._io import Rejected
from .protection.godot import scan as godot_scan

SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "game-release-guard"
INLINE_BUDGET_BYTES = 32768
MAX_CACHED_CHUNKS = 16
DEFAULT_CHUNK_LIMIT = 8192
MAX_CHUNK_LIMIT = 28672
PREVIEW_BYTES = 4096
_DEFAULT_BUDGET_REQ_ID = "00000000-0000-0000-0000-000000000000"

_PAGINATION_HINT = "Full response exceeded the 32 KiB serialized JSON-RPC response budget and is retained in this MCP session cache. Do NOT re-run the tool; call grg_read_chunk with chunk_id and offset to page through the rest (or offset=0 from start)."


class _ChunkCache:
    def __init__(self, max_entries: int = MAX_CACHED_CHUNKS) -> None:
        self._max_entries = max_entries
        self._lock = threading.Lock()
        self._store: OrderedDict[str, dict[str, tuple[str, bytes, str]]] = OrderedDict()

    def put(self, tool: str, data: bytes, group: str = "") -> str:
        with self._lock:
            nonce = secrets.token_hex(8)
            chunk_id = f"{group}.{nonce}" if group else f"chk-{nonce}"
            group = group or chunk_id
            digest = hashlib.sha256(data).hexdigest()
            self._store.setdefault(group, {})[chunk_id] = (tool, data, digest)
            self._store.move_to_end(group)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)
            return chunk_id

    def get(self, chunk_id: str) -> tuple[str, bytes, str] | None:
        with self._lock:
            group = chunk_id.partition(".")[0]
            entry = self._store.get(group, {}).get(chunk_id)
            if entry is not None:
                self._store.move_to_end(group)
            return entry

    def reset(self) -> None:
        with self._lock:
            self._store.clear()


_SESSION_CHUNKS = _ChunkCache()


def _reset_chunk_cache() -> None:
    _SESSION_CHUNKS.reset()


class _CodedMcpError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _utf8_safe_slice_strict(data: bytes, offset: int, limit: int) -> tuple[bytes, int, str]:
    total = len(data)
    if offset < 0:
        raise GuardError("Argument 'offset' must be >= 0.")
    if offset >= total:
        return b"", total, ""
    if (data[offset] & 0xC0) == 0x80:
        raise _CodedMcpError(
            "INVALID_UTF8_OFFSET",
            "Offset falls inside a multi-byte UTF-8 character; pass a valid UTF-8 character boundary offset (such as 0 or a previous next_offset).",
        )
    if limit < 1:
        raise GuardError("Argument 'limit' must be >= 1.")
    end = min(offset + limit, total)
    if end < total:
        while end > offset and (data[end] & 0xC0) == 0x80:
            end -= 1
        if end == offset:
            raise _CodedMcpError(
                "LIMIT_TOO_SMALL_FOR_UTF8_CHAR",
                "Requested limit is smaller than the UTF-8 byte length of the character at offset; increase limit (at least 4 bytes for any UTF-8 character).",
            )
    chunk = data[offset:end]
    try:
        text = chunk.decode("utf-8")
    except UnicodeDecodeError as err:
        raise _CodedMcpError(
            "INVALID_UTF8_OFFSET",
            "Selected byte range is not valid UTF-8; pass a valid UTF-8 character boundary offset.",
        ) from err
    return chunk, end, text


def _build_tool_call_response(req_id: Any, payload: dict[str, Any], is_error: bool) -> dict[str, Any]:
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {
            "content": [{"type": "text", "text": compact}],
            "structuredContent": payload,
            "isError": is_error,
        },
    }


def _encode_response(resp: Any) -> bytes:
    return json.dumps(resp, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _serialized_wire_bytes(resp: Any) -> int:
    return len(_encode_response(resp))


def _response_body_limit(framing: str = "jsonl") -> int:
    if framing == "framed":
        return INLINE_BUDGET_BYTES - len(b"Content-Length: 32768\r\n\r\n")
    return INLINE_BUDGET_BYTES - 1


def _budget_id(req_id: Any) -> Any:
    return _DEFAULT_BUDGET_REQ_ID if req_id is None else req_id


def _apply_delivery_budget(tool_name: str, payload: dict[str, Any], is_error: bool, req_id: Any = None) -> dict[str, Any]:
    if tool_name == "grg_read_chunk":
        return payload
    if tool_name not in TOOL_MAP:
        return payload
    b_id = _budget_id(req_id)
    limit = _response_body_limit()
    if _serialized_wire_bytes(_build_tool_call_response(b_id, payload, is_error)) <= limit:
        return payload
    return _paginate_tool_payload(tool_name, payload, is_error, b_id, limit, "", PREVIEW_BYTES)


def _paginate_tool_payload(
    tool_name: str, payload: dict[str, Any], is_error: bool, req_id: Any,
    limit: int, group: str, preview_limit: int,
) -> dict[str, Any]:
    raw = _encode_response(payload)
    chunk_id = _SESSION_CHUNKS.put(tool_name, raw, group)
    digest = hashlib.sha256(raw).hexdigest()
    while True:
        preview_bytes = b""
        preview_text = ""
        next_offset = 0
        if preview_limit > 0:
            try:
                preview_bytes, next_offset, preview_text = _utf8_safe_slice_strict(raw, 0, preview_limit)
            except _CodedMcpError:
                preview_bytes, next_offset, preview_text = b"", 0, ""
        has_more = next_offset < len(raw)
        out: dict[str, Any] = {
            "truncated": True,
            "tool": tool_name,
            "chunk_id": chunk_id,
            "offset": 0,
            "returned_bytes": len(preview_bytes),
            "total_bytes": len(raw),
            "budget_bytes": INLINE_BUDGET_BYTES,
            "next_offset": next_offset if has_more else None,
            "has_more": has_more,
            "sha256": digest,
            "preview": preview_text,
            "hint": _PAGINATION_HINT,
        }
        if "status" in payload:
            out["status"] = payload["status"]
        if is_error:
            out["is_error"] = True
        if _serialized_wire_bytes(_build_tool_call_response(req_id, out, is_error)) <= limit or preview_limit == 0:
            return out
        preview_limit //= 2
        if preview_limit < 4:
            preview_limit = 0


def _normalize_lang(lang: str = "") -> str:
    val = (lang or os.environ.get("GRG_LANG", "")).strip().lower()
    if val in ("zh", "zh-cn", "zh_cn", "cn"):
        return "zh"
    if val in ("en", "en-us", "en_us"):
        return "en"
    return "bilingual"


def _loc(lang: str, en: str, zh: str) -> str:
    mode = _normalize_lang(lang)
    if mode == "zh":
        return zh
    if mode == "en":
        return en
    return f"{en} / {zh}"


def _tool_definitions(lang: str = "bilingual") -> list[dict[str, Any]]:
    profile_prop = {
        "type": "string",
        "enum": ["auto", "offline", "online"],
        "default": "auto",
        "description": _loc(
            lang,
            "Deployment profile: 'auto' (default, one-click auto-detect: 0 server signals -> offline, >=1 signal -> online), 'offline' (pure single-player local build, zero server), or 'online' (multiplayer with server, adds TLS & client-server boundary checks).",
            "部署模式：'auto'（默认，一键自动识别：0 个联机/服务端信号判为单机纯本地，发现信号判为联机/含服务端）、'offline'（单机纯本地游戏，零服务器）或 'online'（联机/含服务端游戏，额外开启 TLS 与客户端-服务端边界检查）。",
        ),
    }
    return [
        {
            "name": "grg_plan",
            "description": _loc(lang, "Read-only release adaptation preview for a Unity 6 (6000.x) or Unreal Engine 5.x project.", "只读预览 Unity 6 (6000.x) 或 Unreal Engine 5.x 工程的发布适配改动（不改文件）。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": _loc(lang, "Absolute path to Unity project root or UE .uproject/root.", "Unity 工程根目录或 UE .uproject / 根目录绝对路径。")},
                    "encrypt_pak_index": {"type": "boolean", "default": False, "description": _loc(lang, "UE only: preview Pak-index encryption (requires existing 256-bit key).", "仅 UE：预览 Pak 索引加密（需已有 256 位密钥）。")},
                    "profile": profile_prop,
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_audit",
            "description": _loc(
                lang,
                "Read-only release readiness audit of a Unity 6 or UE 5.x project and optional packaged build directory. "
                "Never modifies inspected project/build files and never writes HTML/JSON report files; acquires the 0-byte "
                "host cooperative lock file writer.lock under SRG_LOCK_DIRECTORY (default <temp>/steam-release-guard-locks) "
                "on first call to serialize against concurrent write operations.",
                "只读审计 Unity 6 或 UE 5.x 工程及可选打包目录。不修改工程或产物文件，也不落盘 HTML/JSON 报告；首次调用会在 SRG_LOCK_DIRECTORY 下创建 0 字节协作锁 writer.lock 防止并发脏读。",
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": _loc(lang, "Absolute path to Unity project root or UE .uproject/root.", "Unity 工程根目录或 UE .uproject / 根目录绝对路径。")},
                    "build": {"type": "string", "description": _loc(lang, "Optional packaged build directory (never the source project root).", "可选打包产物目录（必须与源工程目录互斥）。")},
                    "profile": profile_prop,
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_security_inspect",
            "description": _loc(lang, "Read-only static triage of C#/C++/INI/GDScript/GML files for secret literals, client economy writes, cheat hooks, and authority clues.", "只读静态扫描 C#/C++/INI/GDScript/GML 源码中的明文密钥、客户端经济写入、作弊入口与权威校验线索。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": _loc(lang, "Absolute path to Unity or UE project root.", "Unity 或 UE 工程根目录绝对路径。")},
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_unity_inspect",
            "description": _loc(lang, "Read-only inspection of a Unity Windows build (PE/DLL imports, Managed vs IL2CPP indicators, metadata).", "只读检查 Unity Windows 打包产物（PE/DLL 导入、Mono/IL2CPP 指标与 metadata）。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": _loc(lang, "Absolute path to Unity project root.", "Unity 工程根目录绝对路径。")},
                    "build": {"type": "string", "description": _loc(lang, "Absolute path to packaged Unity Windows build directory.", "已打包的 Unity Windows 产物目录绝对路径。")},
                },
                "required": ["project", "build"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_integrity_verify",
            "description": _loc(lang, "Read-only SHA-256 verification of a packaged build directory against an independently pinned manifest.", "按外部固定可信 SHA-256 清单逐文件只读校验打包目录完整性。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "build": {"type": "string", "description": _loc(lang, "Absolute path to packaged build directory.", "已打包发布目录绝对路径。")},
                    "manifest": {"type": "string", "description": _loc(lang, "Absolute path to release manifest JSON.", "发布清单 JSON 文件绝对路径。")},
                    "build_id": {"type": "string", "description": _loc(lang, "Expected build identifier.", "预期构建号 build_id。")},
                    "expected_manifest_sha256": {"type": "string", "description": _loc(lang, "Independently trusted 64-hex SHA-256 of the manifest file.", "包外独立可信的 64 位清单 SHA-256。")},
                },
                "required": ["build", "manifest", "build_id", "expected_manifest_sha256"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_unreal_plan",
            "description": _loc(lang, "Read-only preview of Unreal Engine 5.x container policy (pak-only / pak+iostore) and CryptoKeys config changes.", "只读预览 Unreal Engine 5.x 容器策略（pak-only / pak+iostore）与 CryptoKeys 配置变更。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": _loc(lang, "Absolute path to UE .uproject or project root.", "UE .uproject 或工程根目录绝对路径。")},
                    "config": {"type": "string", "description": _loc(lang, "Absolute path to Unreal policy JSON (schema 2).", "Unreal schema 2 策略配置 JSON 路径。")},
                },
                "required": ["project", "config"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_godot_scan",
            "description": _loc(lang, "Read-only Godot 4.6.3 / 4.7.2 project scan and optional packaged Windows build Authenticode check reporting GDScript files, auto-preserved dict-key whitelist, and review findings.", "只读扫描 Godot 4.6.3 / 4.7.2 工程及可选 Windows 打包目录 Authenticode 签名检查：输出 GDScript 列表、自动提取字典键白名单及待复核项。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": _loc(lang, "Absolute path to Godot project directory containing project.godot.", "含 project.godot 的 Godot 工程目录绝对路径。")},
                    "build": {"type": "string", "description": _loc(lang, "Optional packaged Godot build directory (never the source project root).", "可选 Godot 打包产物目录（必须与源工程目录互斥）。")},
                    "profile": profile_prop,
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_cocos_scan",
            "description": _loc(lang, "Read-only Cocos Creator 3.x / 4.x project scan and optional packaged build audit (Creator version, cc/env guards, Native Encrypt JS/.jsc & script-backup leak checks, Web boundary).", "只读扫描 Cocos Creator 3.x / 4.x 工程及可选打包目录（核验 creator.version、cc/env 守卫、script-backup/.map/debug 泄露与 Native JSC/Web 边界）。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": _loc(lang, "Absolute path to Cocos Creator project root directory.", "Cocos Creator 工程根目录绝对路径。")},
                    "build": {"type": "string", "description": _loc(lang, "Optional packaged Cocos build directory (<project>/build/<target> or a separate directory outside the project root).", "可选 Cocos 打包产物目录（支持默认 <project>/build/<target> 或源工程外的独立目录）。")},
                    "profile": profile_prop,
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_gamemaker_scan",
            "description": _loc(lang, "Read-only GameMaker project scan and optional packaged build audit (.yyp IDEVersion vs Runtime, GML debug_mode/secrets, Included Files audit, data.win IFF VM vs YYC check).", "只读扫描 GameMaker 工程及可选打包目录（解析 .yyp、区分 IDEVersion 与 Runtime、扫描 GML 与 datafiles 高危文件，并对 data.win/game.unx 做 IFF VM/YYC 指标检查）。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": _loc(lang, "Absolute path to GameMaker project directory or .yyp file.", "GameMaker 工程目录或 .yyp 文件绝对路径。")},
                    "build": {"type": "string", "description": _loc(lang, "Optional packaged GameMaker build directory (must be separate from project root).", "可选 GameMaker 打包产物目录（必须与源工程目录互斥）。")},
                    "profile": profile_prop,
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_patch_check",
            "description": _loc(
                lang,
                "100% offline read-only SHA-256 build patch diff comparing a new build directory against a previous build directory or manifest JSON, reporting added/modified/removed files, byte delta, re-seal requirement, and newly introduced leak regressions (.pdb/.map/.env/private keys/high-entropy literals).",
                "100% 纯离线只读构建补丁差异与泄露回归检查：按 SHA-256 对比新构建目录与上一版构建目录或清单 JSON，输出新增/修改/删除文件、字节增量、是否需要重新封包审计，并拦截补丁中新混入的 .pdb/.map/.env/私钥/高熵泄露。",
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": _loc(lang, "Absolute path to the new/patched build directory.", "新构建或已打补丁的发布目录绝对路径。")},
                    "baseline": {"type": "string", "description": _loc(lang, "Absolute path to the previous build directory OR a previous manifest JSON file.", "上一版构建目录或上一版封包/暂存/完整性清单 JSON 文件绝对路径。")},
                },
                "required": ["target", "baseline"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_demo_check",
            "description": _loc(
                lang,
                "100% offline read-only Demo-scope and unreleased-content guard comparing a public Demo/Playtest build directory against a deterministic allowlist JSON (or previewing an allowlist without writing), blocking unexpected full-game scenes, scripts, or asset leaks and flagging missing files or optional --strict-hash drift.",
                "100% 纯离线只读试玩包防漏检：对照确定性白名单 JSON 校验 Demo/Playtest 打包目录（或只读预览白名单），拦截误混入的正式版关卡、脚本或资源泄露，报告缺失文件及可选严格 SHA-256 漂移。",
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "build": {"type": "string", "description": _loc(lang, "Absolute path to the packaged Demo/Playtest build directory.", "待检查的 Demo/Playtest 打包目录绝对路径。")},
                    "allowlist": {"type": "string", "description": _loc(lang, "Absolute path to the Demo allowlist JSON file (required unless preview_allowlist is true).", "Demo 白名单 JSON 文件绝对路径（preview_allowlist 为 true 时省略）。")},
                    "strict_hash": {"type": "boolean", "default": False, "description": _loc(lang, "Enforce SHA-256 digest matching for non-mutable allowed files (explicitly declared mutable_paths are skipped and listed in unchecked_mutable_paths).", "开启严格 SHA-256 校验（显式声明的 mutable_paths 会跳过哈希并在 unchecked_mutable_paths 中明确列出）。")},
                    "preview_allowlist": {"type": "boolean", "default": False, "description": _loc(lang, "When true, scans the clean Demo build read-only and returns a deterministic allowlist preview without writing to disk.", "为 true 时仅只读扫描干净试玩包并返回确定性白名单预览，不写盘。")},
                },
                "required": ["build"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_read_chunk",
            "description": _loc(lang, "Read-only paginated retrieval of a cached MCP tool response that exceeded the 32 KiB inline delivery budget.", "只读分页读取超出 32 KiB 内联交付预算并保留在本次 MCP 会话内存缓存中的完整结果切片。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "chunk_id": {"type": "string", "description": _loc(lang, "Chunk identifier returned by a truncated read-only MCP tool response.", "被截断的只读 MCP 工具响应返回的 chunk_id。")},
                    "offset": {"type": "integer", "default": 0, "minimum": 0, "description": _loc(lang, "UTF-8 byte offset to start reading from (default 0).", "起始 UTF-8 字节偏移量（默认 0）。")},
                    "limit": {"type": "integer", "default": DEFAULT_CHUNK_LIMIT, "minimum": 1, "maximum": MAX_CHUNK_LIMIT, "description": _loc(lang, "Maximum UTF-8 bytes to return (default 8192, capped at 28672; dynamically trimmed to keep the complete JSON-RPC line <= 32768 B).", "单次最大返回 UTF-8 字节数（默认 8192，上限 28672；自动裁剪以确保完整 JSON-RPC 响应行 <= 32768 B）。")},
                },
                "required": ["chunk_id"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_backup_verify",
            "description": _loc(lang, "Read-only SHA-256 verification of a full project backup created by Game Release Guard.", "只读核验 Game Release Guard 生成的工程外完整备份 SHA-256 清单。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "backup": {"type": "string", "description": _loc(lang, "Absolute path to the backup folder containing srg-project-backup.json.", "含 srg-project-backup.json 的备份目录绝对路径。")},
                },
                "required": ["backup"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
        },
        {
            "name": "grg_backup",
            "description": _loc(lang, "Preview (default dry_run=true) or create (requires dry_run=false and confirm=true) a full verified project backup.", "预览（默认 dry_run=true）或在双门控（dry_run=false 且 confirm=true）下创建工程外完整校验备份。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "project": {"type": "string", "description": _loc(lang, "Absolute path to source project directory.", "源工程目录绝对路径。")},
                    "backup_dir": {"type": "string", "description": _loc(lang, "Optional parent folder outside the project for the backup.", "可选工程外备份存放父目录。")},
                    "dry_run": {"type": "boolean", "default": True, "description": _loc(lang, "Preview only when true (default).", "为 true 时仅预览不写盘（默认）。")},
                    "confirm": {"type": "boolean", "default": False, "description": _loc(lang, "Explicit owner consent required when dry_run is false.", "dry_run=false 时必须显式置 true 确认写入。")},
                },
                "required": ["project"],
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
        },
        {
            "name": "grg_stage",
            "description": _loc(lang, "Preview (default dry_run=true) or execute (requires dry_run=false and confirm=true) release staging and private symbol separation.", "预览（默认 dry_run=true）或执行（需 dry_run=false 且 confirm=true）发布暂存与私有调试符号分离。"),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "build": {"type": "string", "description": _loc(lang, "Absolute path to raw packaged engine build directory.", "引擎原始打包目录绝对路径。")},
                    "release": {"type": "string", "description": _loc(lang, "Absolute path to a new empty release depot directory.", "新建或空的公开发布目标目录绝对路径。")},
                    "symbols": {"type": "string", "description": _loc(lang, "Absolute path to a new empty private symbols directory.", "新建或空的私有符号目标目录绝对路径。")},
                    "project": {"type": "string", "description": _loc(lang, "Optional source project root to enforce disjointness.", "可选源工程目录，用于校验路径互不嵌套。")},
                    "dry_run": {"type": "boolean", "default": True, "description": _loc(lang, "Preview only when true (default).", "为 true 时仅预览不写盘（默认）。")},
                    "confirm": {"type": "boolean", "default": False, "description": _loc(lang, "Explicit owner consent required when dry_run is false.", "dry_run=false 时必须显式置 true 确认写入。")},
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


def _optional_int(args: dict[str, Any], key: str, default: int) -> int:
    val = args.get(key, default)
    if val is None:
        return default
    if type(val) is not int:
        raise GuardError(f"Expected integer for argument '{key}'.")
    return val


def _check_allowed_args(tool_name: str, args: dict[str, Any]) -> None:
    if not isinstance(args, dict):
        raise GuardError("Tool arguments must be a JSON object.")
    schema = TOOL_MAP[tool_name]["inputSchema"]
    allowed = set(schema["properties"])
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise GuardError(f"Unknown argument(s) for {tool_name}: {', '.join(unknown)}")


def execute_tool(name: str, arguments: dict[str, Any] | None, *, _req_id: Any = None) -> tuple[dict[str, Any], bool]:
    """Execute one MCP tool safely. Returns (structured_payload, is_error)."""
    payload, is_error = _execute_tool_raw(name, arguments, req_id=_req_id)
    return _apply_delivery_budget(name, payload, is_error, req_id=_req_id), is_error


def _execute_tool_raw(
    name: str, arguments: dict[str, Any] | None, *, req_id: Any = None,
    body_limit: int = INLINE_BUDGET_BYTES - 1,
) -> tuple[dict[str, Any], bool]:
    if name not in TOOL_MAP:
        return {"status": "ERROR", "error": f"Unknown tool: {name}"}, True
    args = {} if arguments is None else arguments
    try:
        _check_allowed_args(name, args)
        op = Operation()

        if name == "grg_plan":
            proj = core.detect_project(_require_str(args, "project"))
            enc_idx = _optional_bool(args, "encrypt_pak_index", False)
            req_prof = deployment_profile.parse_deployment_profile(_optional_str(args, "profile"))
            scan_roots, skip_dirs = core.project_scan_roots(proj)
            prof_res = deployment_profile.resolve_effective_profile(req_prof, proj.root, scan_roots, None, skip_dirs)
            changes = core.plan(proj, encrypt_index=enc_idx)
            return {
                "status": "PLANNED",
                **prof_res.fields(),
                "engine": proj.engine,
                "version": proj.version,
                "project_root": str(proj.root),
                "change_count": len(changes),
                "changes": [{"path": c.path, "purpose": c.purpose, "before_sha256": c.before_sha256} for c in changes],
            }, False

        if name == "grg_audit":
            proj = core.detect_project(_require_str(args, "project"))
            build_arg = _optional_str(args, "build")
            req_prof = deployment_profile.parse_deployment_profile(_optional_str(args, "profile"))
            report = core.audit(proj, build=Path(build_arg) if build_arg else None, operation=op, profile=req_prof)
            out = {
                "status": report.get("release_status", "AUDITED"),
                "automated_gate": report.get("automated_gate"),
                "requested_profile": report.get("requested_profile"),
                "deployment_profile": report.get("deployment_profile"),
                "profile_source": report.get("profile_source"),
                "profile_detected_signals": report.get("profile_detected_signals", []),
                "update_channel_detected": report.get("update_channel_detected", False),
                "update_channel_kind": report.get("update_channel_kind", "none"),
                "update_channel_signals": report.get("update_channel_signals", []),
                "update_channel_guidance": report.get("update_channel_guidance", ""),
                "profile_guidance": report.get("profile_guidance"),
                "engine": report.get("engine"),
                "engine_version": report.get("engine_version"),
                "recon_exposure": report.get("recon_exposure"),
                "findings": report.get("findings", []),
            }
            auth_sum = report.get("authenticode")
            if isinstance(auth_sum, dict):
                out["authenticode"] = {k: v for k, v in auth_sum.items() if k.endswith("_count")}
            return out, False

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
            build_arg = _optional_str(args, "build")
            req_prof = deployment_profile.parse_deployment_profile(_optional_str(args, "profile"))
            descriptor = core.local_path(root, "project.godot")
            if not descriptor.is_file():
                raise GuardError("Expected a Godot project directory containing project.godot.")
            build_root: Path | None = None
            if build_arg is not None:
                build_root = project_backup.safe_path(build_arg)
                if not build_root.is_dir():
                    raise GuardError("The packaged Godot build folder does not exist.")
                if build_root == root or root.is_relative_to(build_root):
                    raise GuardError("Select a packaged Godot build folder, not the source project or its parent.")
            skip = {".git", ".godot", ".gdmaim", core.STATE}
            proj_files = list(core.walk_files(root, skip, op))
            rel_names = sorted(p.relative_to(root).as_posix() for p in proj_files)
            scanned = godot_scan.scan_project(root, rel_names, operation=op)
            pe_targets: list[tuple[Path, str]] = []
            if build_root is not None:
                for bf in core.walk_files(build_root, None, op):
                    brel = bf.relative_to(build_root).as_posix()
                    if authenticode.is_windows_pe_filename(brel):
                        pe_targets.append((bf, brel))
            else:
                for pf_path in proj_files:
                    prel = pf_path.relative_to(root).as_posix()
                    if any(part.startswith(".") for part in prel.split("/")):
                        continue
                    if authenticode.is_windows_pe_filename(prel):
                        pe_targets.append((pf_path, prel))
            prof_res = deployment_profile.resolve_effective_profile(req_prof, root, [root], build_root, skip)
            prof_findings = deployment_profile.scan_profile_findings(prof_res.active, root, [root], build_root, skip)
            upd_f = deployment_profile.update_channel_finding(prof_res)
            if upd_f is not None:
                prof_findings.append(upd_f)
            auth_finding, auth_summary = authenticode.audit_windows_authenticode(pe_targets)
            if auth_finding is not None:
                prof_findings.append(auth_finding)
            blocked = any(pf["status"] == "fail" for pf in prof_findings)
            out = {
                "status": "BLOCKED" if blocked else "SCANNED",
                "automated_gate": "failed" if blocked else "passed_with_manual_review",
                **prof_res.fields(),
                "project_root": str(root),
                "script_count": len(scanned.scripts),
                "scripts": list(scanned.scripts),
                "resources": list(scanned.resources),
                "whitelist_count": len(scanned.whitelist),
                "whitelist": list(scanned.whitelist),
                "pending_review": list(scanned.pending_review),
                "findings": [asdict(f) for f in scanned.findings],
                "profile_findings": prof_findings,
            }
            if build_root is not None or auth_summary["scanned_count"] > 0:
                out["authenticode"] = {k: v for k, v in auth_summary.items() if k.endswith("_count")}
            return out, False

        if name == "grg_cocos_scan":
            dep_prof = deployment_profile.parse_deployment_profile(_optional_str(args, "profile"))
            res = engines_scan.scan_cocos(_require_str(args, "project"), _optional_str(args, "build"), profile=dep_prof)
            return res, False

        if name == "grg_gamemaker_scan":
            dep_prof = deployment_profile.parse_deployment_profile(_optional_str(args, "profile"))
            res = engines_scan.scan_gamemaker(_require_str(args, "project"), _optional_str(args, "build"), profile=dep_prof)
            return res, False

        if name == "grg_patch_check":
            res = build_patch_check.patch_check(_require_str(args, "target"), _require_str(args, "baseline"))
            return res, False

        if name == "grg_demo_check":
            build_path = _require_str(args, "build")
            allow_path = _optional_str(args, "allowlist")
            strict_hash = _optional_bool(args, "strict_hash", False)
            preview_allowlist = _optional_bool(args, "preview_allowlist", False)
            if preview_allowlist and allow_path:
                raise GuardError("Specify either 'allowlist' or 'preview_allowlist: true', not both.")
            if preview_allowlist:
                res = demo_scope_check.preview_demo_allowlist(build_path)
                return res, False
            if not allow_path:
                raise GuardError("Expected non-empty string for argument 'allowlist' (or set preview_allowlist: true).")
            res = demo_scope_check.demo_check(build_path, allow_path, strict_hash=strict_hash)
            return res, False

        if name == "grg_read_chunk":
            chunk_id = _require_str(args, "chunk_id")
            offset = _optional_int(args, "offset", 0)
            if offset < 0:
                raise GuardError("Argument 'offset' must be >= 0.")
            limit = _optional_int(args, "limit", DEFAULT_CHUNK_LIMIT)
            if limit < 1:
                raise GuardError("Argument 'limit' must be >= 1.")
            if limit > MAX_CHUNK_LIMIT:
                limit = MAX_CHUNK_LIMIT
            entry = _SESSION_CHUNKS.get(chunk_id)
            if entry is None:
                return {"status": "ERROR", "code": "CHUNK_NOT_FOUND", "error": "Chunk ID not found or evicted from session cache."}, True
            orig_tool, data, digest = entry
            b_id = _budget_id(req_id)
            eff_limit = limit
            while True:
                chunk_bytes, next_off, chunk_text = _utf8_safe_slice_strict(data, offset, eff_limit)
                eof = next_off >= len(data)
                page = {
                    "status": "CHUNK",
                    "chunk_id": chunk_id,
                    "tool": orig_tool,
                    "offset": offset,
                    "returned_bytes": len(chunk_bytes),
                    "total_bytes": len(data),
                    "next_offset": None if eof else next_off,
                    "has_more": not eof,
                    "eof": eof,
                    "sha256": digest,
                    "content": chunk_text,
                }
                wire_len = _serialized_wire_bytes(_build_tool_call_response(b_id, page, False))
                if wire_len <= body_limit or len(chunk_bytes) == 0:
                    return page, False
                next_limit = (len(chunk_bytes) * (body_limit - 1024)) // wire_len
                if next_limit >= len(chunk_bytes):
                    next_limit = len(chunk_bytes) - 1
                if next_limit < 1:
                    raise _CodedMcpError("RESPONSE_BUDGET_EXCEEDED", "Chunk cannot fit within the 32 KiB serialized JSON-RPC response budget.")
                eff_limit = next_limit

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
    except (_CodedMcpError, GuardError, Rejected, ValueError, OSError) as err:
        code = getattr(err, "code", type(err).__name__)
        return {"status": "ERROR", "code": code, "error": str(err)}, True


def _allowed(name: str, readonly: bool) -> bool:
    return not readonly or TOOL_MAP[name]["annotations"].get("readOnlyHint") is True


def _handle_one(msg: Any, lang: str, body_limit: int, readonly: bool) -> dict[str, Any] | None:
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
        tools = [t for t in _tool_definitions(lang) if _allowed(t["name"], readonly)]
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}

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
        if not _allowed(tool_name, readonly):
            error = {"status": "ERROR", "code": "READ_ONLY", "error": f"{tool_name} is disabled in --readonly mode."}
            return _build_tool_call_response(req_id, error, True)
        if not _can_return_tool_result(req_id, tool_name, body_limit):
            return _rpc_error(
                req_id, -32600, "Request ID leaves insufficient room for a tool response within the 32 KiB frame budget."
            )
        payload, is_error = _execute_tool_raw(tool_name, params.get("arguments"), req_id=req_id, body_limit=body_limit)
        return _build_tool_call_response(req_id, payload, is_error)

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _can_return_tool_result(req_id: Any, tool_name: str, limit: int) -> bool:
    if _serialized_wire_bytes(req_id) <= limit // 2:
        return True
    # Reserve room for continuation metadata before executing a tool that can write.
    reservation = {
        "truncated": True, "tool": tool_name, "chunk_id": "chk-0000000000000000.0000000000000000",
        "sha256": "0" * 64, "total_bytes": 1 << 62, "budget_bytes": INLINE_BUDGET_BYTES,
        "offset": 0, "returned_bytes": 0, "next_offset": 0, "has_more": True, "preview": "",
        "status": "REQUIRES_MANUAL_REVIEW", "is_error": True, "hint": _PAGINATION_HINT,
    }
    return _serialized_wire_bytes(_build_tool_call_response(req_id, reservation, True)) <= limit


def _compact_tool_reply(
    reply: dict[str, Any], tool: str, limit: int, group: str, preview: int,
) -> dict[str, Any]:
    if not tool or tool == "grg_read_chunk":
        return reply
    result = reply.get("result", {})
    payload = result.get("structuredContent")
    if not isinstance(payload, dict) or payload.get("truncated") is True:
        return reply
    is_error = result.get("isError", False)
    page = _paginate_tool_payload(tool, payload, is_error, reply["id"], limit, group, preview)
    smaller = _build_tool_call_response(reply["id"], page, is_error)
    return smaller if _serialized_wire_bytes(smaller) < _serialized_wire_bytes(reply) else reply


def _collect_reply(msg: Any, lang: str, limit: int, group: str, readonly: bool) -> tuple[dict[str, Any] | None, str, int]:
    reply = _handle_one(msg, lang, limit, readonly)
    if reply is None:
        return None, "", 0
    tool = ""
    if isinstance(msg, dict) and msg.get("method") == "tools/call":
        params = msg.get("params")
        if isinstance(params, dict) and isinstance(params.get("name"), str):
            tool = params["name"]
    size = _serialized_wire_bytes(reply)
    if size > limit:
        reply = _compact_tool_reply(reply, tool, limit, group, 0 if group else PREVIEW_BYTES)
        size = _serialized_wire_bytes(reply)
        if size > limit:
            code = reply.get("error", {}).get("code", -32600)
            reply = _rpc_error(reply["id"], code, "Response cannot fit within the 32 KiB frame budget.")
            if _serialized_wire_bytes(reply) > limit:
                reply["id"] = None
            size = _serialized_wire_bytes(reply)
    return reply, tool, size


def handle_message(msg: Any, lang: str = "bilingual", *, readonly: bool = False) -> dict[str, Any] | None:
    """Process one request or notification with the JSONL frame budget."""
    return _collect_reply(msg, lang, _response_body_limit(), "", readonly)[0]


def handle_payload(
    payload: Any, lang: str = "bilingual", *, framing: str = "jsonl", readonly: bool = False,
) -> dict[str, Any] | list[dict[str, Any]] | None:
    """Process one request or retain the correlated members of a JSON-RPC batch."""
    limit = _response_body_limit(framing)
    if not isinstance(payload, list):
        return _collect_reply(payload, lang, limit, "", readonly)[0]
    if not payload:
        return _rpc_error(None, -32600, "Invalid JSON-RPC 2.0 Request: empty batch.")
    group = "chk-" + secrets.token_hex(8)
    replies: list[tuple[dict[str, Any], str, int]] = []
    size = 1  # Brackets and a comma per member, minus the last comma.
    for item in payload:
        reply, tool, n = _collect_reply(item, lang, limit - 2, group, readonly)
        if reply is not None:
            replies.append((reply, tool, n))
            size += n + 1
    if size > limit:
        for i in sorted(range(len(replies)), key=lambda i: -replies[i][2]):
            reply, tool, before = replies[i]
            if size <= limit or before <= 2048:
                break
            smaller = _compact_tool_reply(reply, tool, limit - 2, group, 0)
            n = _serialized_wire_bytes(smaller)
            replies[i] = (smaller, tool, n)
            size -= before - n
    return [reply for reply, _, _ in replies] or None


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
    limit = _response_body_limit(framing)

    def emit(raw: bytes) -> None:
        if len(raw) > limit:
            raise ValueError(f"MCP response exceeded the {INLINE_BUDGET_BYTES}-byte frame budget")
        if framing == "framed":
            header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
            stream.write(header + raw)
        else:
            stream.write(raw + b"\n")
        stream.flush()

    raw = _encode_response(payload)
    if not isinstance(payload, list) or len(raw) <= limit:
        emit(raw)
        return

    # Ordinary batches fit one array. Preserve full member envelopes even if
    # the residual reply array itself cannot fit a single transport frame.
    members: list[bytes] = []
    size = 1
    for reply in payload:
        body = _encode_response(reply)
        if members and size + len(body) + 1 > limit:
            emit(b"[" + b",".join(members) + b"]")
            members, size = [], 1
        members.append(body)
        size += len(body) + 1
    emit(b"[" + b",".join(members) + b"]")


def serve_stdio(stdin=None, stdout=None, lang: str = "", *, readonly: bool = False) -> int:
    in_stream = stdin if stdin is not None else sys.stdin.buffer
    out_stream = stdout if stdout is not None else sys.stdout.buffer
    norm_lang = _normalize_lang(lang)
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
        response = handle_payload(msg, lang=norm_lang, framing=framing, readonly=readonly)
        if response is not None:
            _write_message(out_stream, response, framing)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Game Release Guard local MCP stdio server", allow_abbrev=False)
    ap.add_argument("--readonly", action="store_true", help="Offer only 13 read-only tools. Reject grg_backup and grg_stage even with confirmation.")
    ap.add_argument("--lang", choices=("bilingual", "zh", "en"), default="", help="Tool description language")
    args = ap.parse_args(argv)
    return serve_stdio(lang=args.lang, readonly=args.readonly)


if __name__ == "__main__":
    raise SystemExit(main())
