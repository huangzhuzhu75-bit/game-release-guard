"""Protocol and integration tests for the local Game Release Guard MCP stdio server."""
from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from steam_release_guard import mcp_server
from steam_release_guard.advanced import integrity


class McpServerTests(unittest.TestCase):
    def _send_jsonl(self, messages: list[dict | str]) -> list[dict]:
        raw_in = "\n".join(m if isinstance(m, str) else json.dumps(m) for m in messages) + "\n"
        repo_root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "steam_release_guard.mcp_server"],
            input=raw_in.encode("utf-8"),
            cwd=str(repo_root),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        lines = [line for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
        return [json.loads(line) for line in lines]

    def test_stdio_lifecycle_initialize_ping_tools_list_and_errors(self):
        responses = self._send_jsonl([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "test"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 4, "method": "nonexistent/method"},
            "{not valid json",
        ])
        self.assertEqual(len(responses), 5)  # notification yields no response
        self.assertEqual(responses[0]["id"], 1)
        self.assertEqual(responses[0]["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "game-release-guard")
        self.assertEqual(responses[0]["result"]["serverInfo"]["version"], "0.8.8")
        self.assertEqual(responses[1]["result"], {})
        tools = responses[2]["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(len(tools), 15)
        for required in ("grg_plan", "grg_audit", "grg_security_inspect", "grg_unity_inspect",
                         "grg_integrity_verify", "grg_unreal_plan", "grg_godot_scan",
                         "grg_cocos_scan", "grg_gamemaker_scan", "grg_patch_check", "grg_demo_check", "grg_read_chunk",
                         "grg_backup", "grg_backup_verify", "grg_stage"):
            self.assertIn(required, names)
        # Bilingual by default, plus --lang zh and --lang en
        self.assertIn(" / ", tools[0]["description"])
        self.assertIn("只读", tools[0]["description"])
        zh_tools = mcp_server._tool_definitions("zh")
        en_tools = mcp_server._tool_definitions("en")
        self.assertNotIn(" / ", zh_tools[0]["description"])
        self.assertIn("只读", zh_tools[0]["description"])
        self.assertNotIn("只读", en_tools[0]["description"])
        self.assertEqual(responses[3]["error"]["code"], -32601)
        self.assertEqual(responses[4]["error"]["code"], -32700)

    def test_mcp_cocos_and_gamemaker_scans(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cproj = root / "cocos_proj"
            (cproj / "assets").mkdir(parents=True)
            (cproj / "package.json").write_text('{"name":"demo","version":"1.0.0","creator":{"version":"3.8.5"}}', encoding="utf-8")
            (cproj / "assets" / "main.ts").write_text("import { DEBUG } from 'cc/env';\nexport const d = DEBUG;\n", encoding="utf-8")

            gmproj = root / "gm_proj"
            (gmproj / "scripts").mkdir(parents=True)
            (gmproj / "Demo.yyp").write_text('{"name":"Demo","MetaData":{"IDEVersion":"2024.11.0",},}', encoding="utf-8")
            (gmproj / "scripts" / "scr_a.gml").write_text("var x = debug_mode;\n", encoding="utf-8")

            resps = self._send_jsonl([
                {"jsonrpc": "2.0", "id": 101, "method": "tools/call", "params": {"name": "grg_cocos_scan", "arguments": {"project": str(cproj)}}},
                {"jsonrpc": "2.0", "id": 102, "method": "tools/call", "params": {"name": "grg_gamemaker_scan", "arguments": {"project": str(gmproj)}}},
            ])
            c_out = resps[0]["result"]["structuredContent"]
            gm_out = resps[1]["result"]["structuredContent"]
            self.assertFalse(resps[0]["result"]["isError"])
            self.assertEqual(c_out["creator_version"], "3.8.5")
            self.assertIn("recon_exposure", c_out)
            self.assertFalse(resps[1]["result"]["isError"])
            self.assertEqual(gm_out["ide_version"], "2024.11.0")
            self.assertIn("recon_exposure", gm_out)

            # Official Cocos default <project>/build/<target> is permitted for read-only scan
            in_proj_build = cproj / "build" / "web-desktop"
            in_proj_build.mkdir(parents=True)
            (in_proj_build / "index.html").write_text("<html></html>", encoding="utf-8")
            (in_proj_build / "settings.json").write_text('{"debug":false}', encoding="utf-8")
            ok_in_proj, err_in_proj = mcp_server.execute_tool("grg_cocos_scan", {"project": str(cproj), "build": str(in_proj_build)})
            self.assertFalse(err_in_proj, ok_in_proj)
            self.assertEqual(ok_in_proj["status"], "SCANNED")

            # Disallowed overlap paths must still fail closed
            (cproj / "settings").mkdir()
            (cproj / "build2").mkdir()
            for bad in (cproj, root, cproj / "assets", cproj / "settings", cproj / "build2"):
                _, bad_err = mcp_server.execute_tool("grg_cocos_scan", {"project": str(cproj), "build": str(bad)})
                self.assertTrue(bad_err, f"Expected error for disallowed Cocos build path {bad}")

    def test_mcp_32kib_delivery_budget_chunk_pagination_and_lru(self):
        mcp_server._reset_chunk_cache()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            uproj = root / "big_u6"
            (uproj / "Assets").mkdir(parents=True)
            (uproj / "ProjectSettings").mkdir(parents=True)
            (uproj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            lines = [f"void F{i}() {{ coins += {i}; }}" for i in range(120)]
            (uproj / "Assets" / "Bulk.cs").write_text("\n".join(lines) + "\n", encoding="utf-8")

            wrapped, is_err = mcp_server.execute_tool("grg_security_inspect", {"project": str(uproj)})
            self.assertFalse(is_err, wrapped)
            self.assertTrue(wrapped.get("truncated"))
            self.assertGreater(wrapped["total_bytes"], mcp_server.INLINE_BUDGET_BYTES)
            chunk_id = wrapped["chunk_id"]
            self.assertLessEqual(len(json.dumps(wrapped, ensure_ascii=False, indent=2).encode("utf-8")), mcp_server.INLINE_BUDGET_BYTES)

            parts = []
            offset = 0
            while True:
                page, p_err = mcp_server.execute_tool("grg_read_chunk", {"chunk_id": chunk_id, "offset": offset, "limit": 8192})
                self.assertFalse(p_err, page)
                parts.append(page["content"])
                if page["eof"]:
                    break
                offset = page["next_offset"]
            full_text = "".join(parts)
            self.assertEqual(len(full_text.encode("utf-8")), wrapped["total_bytes"])
            full_obj = json.loads(full_text)
            self.assertEqual(full_obj["status"], "INSPECTED")

            # LRU eviction after 16 newer entries
            for i in range(mcp_server.MAX_CACHED_CHUNKS):
                mcp_server._SESSION_CHUNKS.put("grg_security_inspect", f'{{"n":{i}}}'.encode("utf-8"))
            miss, miss_err = mcp_server.execute_tool("grg_read_chunk", {"chunk_id": chunk_id})
            self.assertTrue(miss_err)
            self.assertEqual(miss["code"], "CHUNK_NOT_FOUND")

            # Small response (<= 32 KiB) stays unchanged
            small, s_err = mcp_server.execute_tool("grg_plan", {"project": str(uproj)})
            self.assertFalse(s_err)
            self.assertNotIn("truncated", small)

    def test_readonly_cli_refuses_confirmed_calls_and_invalid_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, build = root / "project", root / "build"
            (project / "Assets").mkdir(parents=True)
            (project / "ProjectSettings").mkdir()
            (project / "ProjectSettings/ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            build.mkdir()
            (build / "Demo.exe").write_bytes(b"NOT AN EXECUTABLE")

            def call(i, name, **args):
                args.update(dry_run=False, confirm=True)
                return {"jsonrpc": "2.0", "id": i, "method": "tools/call",
                        "params": {"name": name, "arguments": args, "readOnlyHint": True}}

            messages = [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                call(2, "grg_stage", build=str(build), release=str(root / "out"), symbols=str(root / "symbols")),
                [call(3, "grg_backup", project=str(project), backup_dir=str(root / "backup")),
                 {"jsonrpc": "2.0", "id": 4, "method": "ping"}],
            ]
            data = b"".join(json.dumps(m).encode() + b"\n" for m in messages)
            for entry in (["steam_release_guard", "mcp"], ["steam_release_guard.mcp_server"]):
                with self.subTest(entry=entry):
                    cmd = [sys.executable, "-B", "-m", *entry]
                    proc = subprocess.run(cmd + ["--readonly", "--lang", "zh"], input=data, capture_output=True)
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    listing, direct, batch = map(json.loads, proc.stdout.splitlines())
                    names = {t["name"] for t in listing["result"]["tools"]}
                    self.assertEqual(names, set(mcp_server.TOOL_MAP) - {"grg_stage", "grg_backup"})
                    self.assertEqual(batch[1], {"jsonrpc": "2.0", "id": 4, "result": {}})
                    for reply in (direct, batch[0]):
                        self.assertTrue(reply["result"]["isError"])
                        self.assertIn("--readonly", reply["result"]["structuredContent"]["error"])
                    for flags in (["--read-only"], ["--readonl"], ["--readonly=false"], ["--lang", "--readonly"]):
                        invalid = subprocess.run(cmd + flags, input=data, capture_output=True)
                        self.assertNotEqual(invalid.returncode, 0, flags)
                        self.assertFalse(invalid.stdout)
                    for name in ("out", "symbols", "backup"):
                        self.assertFalse((root / name).exists(), name)

    def test_content_length_framed_transport(self):
        req = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}).encode("utf-8")
        framed = f"Content-Length: {len(req)}\r\n\r\n".encode("ascii") + req
        repo_root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "steam_release_guard.mcp_server"],
            input=framed,
            cwd=str(repo_root),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        self.assertTrue(proc.stdout.startswith(b"Content-Length: "))
        _, body = proc.stdout.split(b"\r\n\r\n", 1)
        resp = json.loads(body.decode("utf-8"))
        self.assertEqual(resp["id"], 9)
        self.assertEqual(resp["result"], {})

    def test_mcp_godot_scan_unity_plan_audit_and_backup_consent_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1) Godot project with dict keys
            gproj = root / "godot_proj"
            gproj.mkdir()
            (gproj / "project.godot").write_text(
                'config_version=5\n[application]\nconfig/features=PackedStringArray("4.7")\nrun/main_scene="res://main.tscn"\n',
                encoding="utf-8",
            )
            (gproj / "main.gd").write_text('extends Node3D\nfunc make(): return {"kind": 1, "rank": 2}\n', encoding="utf-8")
            (gproj / "main.tscn").write_text('[gd_scene format=3]\n[node name="Main" type="Node3D"]\n', encoding="utf-8")

            # 2) Unity 6 project
            uproj = root / "unity_proj"
            (uproj / "Assets").mkdir(parents=True)
            (uproj / "ProjectSettings").mkdir(parents=True)
            (uproj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            (uproj / "Assets" / "Game.cs").write_text("public class Game { public int gold = 100; }\n", encoding="utf-8")

            bkp_parent = root / "backups"
            responses = self._send_jsonl([
                {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "grg_godot_scan", "arguments": {"project": str(gproj)}}},
                {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "grg_plan", "arguments": {"project": str(uproj)}}},
                {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "grg_audit", "arguments": {"project": str(uproj)}}},
                {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "grg_security_inspect", "arguments": {"project": str(uproj)}}},
                # Write tool without confirm=true must refuse!
                {"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "grg_backup", "arguments": {"project": str(uproj), "backup_dir": str(bkp_parent), "dry_run": False}}},
                # Dry-run succeeds without writing
                {"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": {"name": "grg_backup", "arguments": {"project": str(uproj), "backup_dir": str(bkp_parent), "dry_run": True}}},
                # Confirmed backup writes & verifies
                {"jsonrpc": "2.0", "id": 16, "method": "tools/call", "params": {"name": "grg_backup", "arguments": {"project": str(uproj), "backup_dir": str(bkp_parent), "dry_run": False, "confirm": True}}},
            ])

            # Check grg_godot_scan
            r_gd = responses[0]["result"]
            self.assertFalse(r_gd["isError"])
            self.assertIn("kind", r_gd["structuredContent"]["whitelist"])
            self.assertIn("rank", r_gd["structuredContent"]["whitelist"])

            # Check grg_plan & grg_audit & grg_security_inspect
            self.assertFalse(responses[1]["result"]["isError"])
            self.assertEqual(responses[1]["result"]["structuredContent"]["engine"], "unity")
            self.assertFalse(responses[2]["result"]["isError"])
            self.assertEqual(responses[2]["result"]["structuredContent"]["engine"], "unity")
            self.assertFalse(responses[3]["result"]["isError"])

            # Check consent gate refusal
            self.assertTrue(responses[4]["result"]["isError"])
            self.assertIn("confirm=true", responses[4]["result"]["structuredContent"]["error"])

            # Check dry_run then confirmed backup + verify
            self.assertFalse(responses[5]["result"]["isError"])
            self.assertEqual(responses[5]["result"]["structuredContent"]["status"], "DRY_RUN")
            self.assertFalse(responses[6]["result"]["isError"])
            bkp_path = responses[6]["result"]["structuredContent"]["result"]["backup_path"]
            ver_payload, ver_err = mcp_server.execute_tool("grg_backup_verify", {"backup": bkp_path})
            self.assertFalse(ver_err)
            self.assertEqual(ver_payload["status"], "VERIFIED")

    def test_mcp_integrity_verify_pass_and_tamper_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = root / "build"
            build.mkdir()
            (build / "Game.exe").write_bytes(b"GAME_BINARY_V1")
            man_p = root / "manifest.json"
            created = integrity.create(build, "rel-001", man_p)
            man_sha = created["manifest_sha256"]

            # Positive pass
            ok_payload, ok_err = mcp_server.execute_tool("grg_integrity_verify", {
                "build": str(build), "manifest": str(man_p), "build_id": "rel-001", "expected_manifest_sha256": man_sha,
            })
            self.assertFalse(ok_err)
            self.assertEqual(ok_payload["status"], "INTEGRITY_MATCH")

            # Tamper 1 byte -> must return isError=True
            (build / "Game.exe").write_bytes(b"GAME_BINARY_V2")
            bad_payload, bad_err = mcp_server.execute_tool("grg_integrity_verify", {
                "build": str(build), "manifest": str(man_p), "build_id": "rel-001", "expected_manifest_sha256": man_sha,
            })
            self.assertTrue(bad_err)
            self.assertEqual(bad_payload["status"], "INTEGRITY_MISMATCH")

    def test_mcp_cli_subcommand_unreal_plan_unity_inspect_and_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1) Synthetic UE 5.6 project + schema-2 policy
            ue = root / "ue_proj"
            (ue / "Config").mkdir(parents=True)
            (ue / "Content").mkdir(parents=True)
            (ue / "Demo.uproject").write_text(json.dumps({"FileVersion": 3, "EngineAssociation": "5.6"}), encoding="utf-8")
            (ue / "Config" / "DefaultCrypto.ini").write_text(
                "[/Script/CryptoKeys.CryptoKeysSettings]\nEncryptionKey=AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE=\n",
                encoding="utf-8",
            )
            cfg_p = root / "ue_policy.json"
            cfg_p.write_text(json.dumps({
                "schema": 2,
                "engine_version": "5.6",
                "container_policy": "pak+iostore",
                "pak": {"index": True, "ini": True, "uasset": False, "all_assets": False, "signing": False},
                "assets": [{"path": "Content/*", "grade": "B", "loading": "startup"}],
            }), encoding="utf-8")

            # 2) Synthetic Unity 6 project + packaged build with private symbol folder
            uproj = root / "u6"
            (uproj / "Assets").mkdir(parents=True)
            (uproj / "ProjectSettings").mkdir(parents=True)
            (uproj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            ubuild = root / "u6_build"
            (ubuild / "Demo_Data" / "Managed").mkdir(parents=True)
            (ubuild / "Demo_BackUpThisFolder_ButDontShipItWithYourGame").mkdir(parents=True)
            (ubuild / "Demo.exe").write_bytes(b"MZ" + b"\x00" * 64)
            (ubuild / "Demo_Data" / "Managed" / "Assembly-CSharp.dll").write_bytes(b"MZ" + b"\x00" * 64)
            (ubuild / "Demo_BackUpThisFolder_ButDontShipItWithYourGame" / "symbols.pdb").write_bytes(b"PDB")
            rel_dir = root / "staged_release"
            sym_dir = root / "private_symbols"

            # Exercise via `python -m steam_release_guard mcp` subcommand!
            msgs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "grg_unreal_plan", "arguments": {"project": str(ue), "config": str(cfg_p)}}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "grg_unity_inspect", "arguments": {"project": str(uproj), "build": str(ubuild)}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "grg_stage", "arguments": {"build": str(ubuild), "release": str(rel_dir), "symbols": str(sym_dir), "dry_run": False}}},
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "grg_stage", "arguments": {"build": str(ubuild), "release": str(rel_dir), "symbols": str(sym_dir), "dry_run": True}}},
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "grg_stage", "arguments": {"build": str(ubuild), "release": str(rel_dir), "symbols": str(sym_dir), "project": str(uproj), "dry_run": False, "confirm": True}}},
            ]
            raw_in = "\n".join(json.dumps(m) for m in msgs) + "\n"
            repo_root = Path(__file__).resolve().parents[1]
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "steam_release_guard", "mcp"],
                input=raw_in.encode("utf-8"),
                cwd=str(repo_root),
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
            resps = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
            self.assertEqual(len(resps), 6)

            # grg_unreal_plan
            r_ue = resps[1]["result"]
            self.assertFalse(r_ue["isError"], r_ue)
            self.assertEqual(r_ue["structuredContent"]["engine"], "unreal")
            self.assertEqual(r_ue["structuredContent"]["container_policy"], "pak+iostore")
            self.assertGreaterEqual(r_ue["structuredContent"]["change_count"], 2)

            # grg_unity_inspect
            r_ui = resps[2]["result"]
            self.assertFalse(r_ui["isError"], r_ui)
            self.assertEqual(r_ui["structuredContent"]["status"], "INSPECTED")

            # grg_stage consent gate -> dry_run -> confirmed stage
            self.assertTrue(resps[3]["result"]["isError"])
            self.assertIn("confirm=true", resps[3]["result"]["structuredContent"]["error"])
            self.assertFalse(resps[4]["result"]["isError"], resps[4]["result"])
            self.assertEqual(resps[4]["result"]["structuredContent"]["status"], "DRY_RUN")
            self.assertFalse(resps[5]["result"]["isError"], resps[5]["result"])
            self.assertEqual(resps[5]["result"]["structuredContent"]["status"], "COMPLETE")
            self.assertTrue((rel_dir / "Demo.exe").is_file())
            self.assertFalse((rel_dir / "Demo_BackUpThisFolder_ButDontShipItWithYourGame").exists())
            self.assertTrue((sym_dir / "Demo_BackUpThisFolder_ButDontShipItWithYourGame" / "symbols.pdb").is_file())

    def test_mcp_protocol_batching_notifications_and_unknown_tool_errors(self):
        repo_root = Path(__file__).resolve().parents[1]
        for version in ("2024-11-05", "2025-03-26"):
            with self.subTest(protocolVersion=version):
                calls: list[dict | list[dict]] = [
                    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": version, "clientInfo": {"name": "regression"}}},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                ]
                if version == "2025-03-26":
                    calls.append([
                        {"jsonrpc": "2.0", "id": 401, "method": "ping"},
                        {"jsonrpc": "2.0", "method": "notifications/initialized"},
                        {"jsonrpc": "2.0", "id": 402, "method": "ping"},
                    ])
                    calls.append([{"jsonrpc": "2.0", "method": "notifications/initialized"}])
                    calls.append([])
                calls.append({"jsonrpc": "2.0", "id": 600, "method": "tools/call", "params": {"name": "unlisted_local_tool", "arguments": {}}})
                calls.append({"jsonrpc": "2.0", "id": 601, "method": "ping"})
                raw_in = "\n".join(json.dumps(c, separators=(",", ":")) for c in calls) + "\n"
                proc = subprocess.run(
                    [sys.executable, "-B", "-S", "-m", "steam_release_guard", "mcp"],
                    input=raw_in.encode("utf-8"),
                    cwd=str(repo_root),
                    capture_output=True,
                    timeout=20,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
                lines = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
                flat: list[dict] = []
                for item in lines:
                    if isinstance(item, list):
                        flat.extend(item)
                    else:
                        flat.append(item)
                by_id = {m.get("id"): m for m in flat if m.get("id") is not None}
                self.assertEqual(by_id[1]["result"]["protocolVersion"], version)
                if version == "2025-03-26":
                    # Batch response preserves original IDs and omits notifications
                    batch_line = lines[1]
                    self.assertIsInstance(batch_line, list)
                    self.assertEqual([r["id"] for r in batch_line], [401, 402])
                    self.assertEqual(by_id[401]["result"], {})
                    self.assertEqual(by_id[402]["result"], {})
                    # Empty batch yields -32600; notification-only batch yields nothing
                    self.assertEqual(lines[2]["error"]["code"], -32600)
                # Unknown tool must be a top-level JSON-RPC protocol error in both versions
                self.assertNotIn("result", by_id[600])
                self.assertEqual(by_id[600]["error"]["code"], -32602)
                self.assertEqual(by_id[601]["result"], {})

    def test_mcp_audit_host_lock_scope_and_concurrency_protection(self):
        import os
        from steam_release_guard.operations import writer

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            uproj = root / "unity_proj"
            (uproj / "Assets").mkdir(parents=True)
            (uproj / "ProjectSettings").mkdir(parents=True)
            (uproj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            (uproj / "Assets" / "Game.cs").write_text("public class Game {}\n", encoding="utf-8")
            lock_dir = root / "fresh_locks"
            lock_dir.mkdir()

            def snapshot(folder: Path) -> dict[str, str]:
                return {
                    p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted(folder.rglob("*")) if p.is_file()
                }

            before = snapshot(uproj)
            env = {**os.environ, "SRG_LOCK_DIRECTORY": str(lock_dir)}
            req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "grg_audit", "arguments": {"project": str(uproj)}}}) + "\n"
            proc = subprocess.run(
                [sys.executable, "-B", "-S", "-m", "steam_release_guard", "mcp"],
                input=req.encode("utf-8"),
                cwd=str(repo_root),
                env=env,
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
            resp = json.loads(proc.stdout.decode("utf-8").strip())
            self.assertFalse(resp["result"]["isError"], resp)
            # Project untouched, no reports written; only 0-byte writer.lock created in SRG_LOCK_DIRECTORY
            self.assertEqual(snapshot(uproj), before)
            lock_files = sorted(p.relative_to(lock_dir).as_posix() for p in lock_dir.rglob("*") if p.is_file())
            self.assertEqual(lock_files, ["writer.lock"])
            self.assertEqual((lock_dir / "writer.lock").stat().st_size, 0)

            # Concurrency protection preserved: while another writer holds writer.lock, grg_audit refuses cleanly
            prev_lock_env = os.environ.get("SRG_LOCK_DIRECTORY")
            os.environ["SRG_LOCK_DIRECTORY"] = str(lock_dir)
            try:
                with writer():
                    proc2 = subprocess.run(
                        [sys.executable, "-B", "-S", "-m", "steam_release_guard", "mcp"],
                        input=req.encode("utf-8"),
                        cwd=str(repo_root),
                        env=env,
                        capture_output=True,
                        timeout=20,
                    )
                    self.assertEqual(proc2.returncode, 0, proc2.stderr.decode("utf-8", errors="replace"))
                    resp2 = json.loads(proc2.stdout.decode("utf-8").strip())
                    self.assertTrue(resp2["result"]["isError"])
                    self.assertIn("lock", resp2["result"]["structuredContent"]["error"].lower())
            finally:
                if prev_lock_env is None:
                    os.environ.pop("SRG_LOCK_DIRECTORY", None)
                else:
                    os.environ["SRG_LOCK_DIRECTORY"] = prev_lock_env

    def test_mcp_profile_parameter_offline_vs_online(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            uproj_sp = root / "u6_sp"
            (uproj_sp / "Assets").mkdir(parents=True)
            (uproj_sp / "ProjectSettings").mkdir(parents=True)
            (uproj_sp / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            (uproj_sp / "Assets" / "Player.cs").write_text("public class Player { public int hp = 10; }\n", encoding="utf-8")

            sp_res, sp_err = mcp_server.execute_tool("grg_audit", {"project": str(uproj_sp)})
            self.assertFalse(sp_err, sp_res)
            self.assertEqual(sp_res["deployment_profile"], "offline")
            self.assertEqual(sp_res["profile_source"], "auto")
            self.assertNotEqual(sp_res["status"], "BLOCKED")

            uproj = root / "u6_net"
            (uproj / "Assets").mkdir(parents=True)
            (uproj / "ProjectSettings").mkdir(parents=True)
            (uproj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            (uproj / "Assets" / "Net.cs").write_text('const string U = "http://api.game-demo.test/v1/login";\n', encoding="utf-8")

            auto_res, auto_err = mcp_server.execute_tool("grg_audit", {"project": str(uproj)})
            self.assertFalse(auto_err, auto_res)
            self.assertEqual(auto_res["deployment_profile"], "online")
            self.assertEqual(auto_res["profile_source"], "auto")
            self.assertEqual(auto_res["status"], "BLOCKED")

            off_res, off_err = mcp_server.execute_tool("grg_audit", {"project": str(uproj), "profile": "offline"})
            self.assertFalse(off_err, off_res)
            self.assertEqual(off_res["deployment_profile"], "offline")
            self.assertEqual(off_res["profile_source"], "manual")
            self.assertNotEqual(off_res["status"], "BLOCKED")

            on_res, on_err = mcp_server.execute_tool("grg_audit", {"project": str(uproj), "profile": "online"})
            self.assertFalse(on_err, on_res)
            self.assertEqual(on_res["deployment_profile"], "online")
            self.assertEqual(on_res["profile_source"], "manual")
            self.assertEqual(on_res["status"], "BLOCKED")
            ids = {f["id"] for f in on_res["findings"]}
            self.assertIn("ONLINE_CLEARTEXT_ENDPOINT", ids)
            self.assertIn("ONLINE_CLIENT_AUTHORITY_RISK", ids)

            bad_res, bad_err = mcp_server.execute_tool("grg_plan", {"project": str(uproj), "profile": "invalid"})
            self.assertTrue(bad_err)
            self.assertIn("Invalid deployment profile", bad_res["error"])

    def test_mcp_patch_check_read_only_offline(self):
        for td in mcp_server.TOOLS:
            self.assertFalse(td["annotations"]["openWorldHint"], f"{td['name']} must stay air-gapped offline")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b1 = root / "b1"
            b2 = root / "b2"
            b1.mkdir()
            b2.mkdir()
            (b1 / "Game.exe").write_bytes(b"MZ-1")
            (b2 / "Game.exe").write_bytes(b"MZ-2")
            (b2 / "Game.pdb").write_bytes(b"PDB")

            dirty, is_err = mcp_server.execute_tool("grg_patch_check", {"target": str(b2), "baseline": str(b1)})
            self.assertFalse(is_err, dirty)
            self.assertEqual(dirty["status"], "BLOCKED")
            self.assertTrue(dirty["patch_detected"])
            self.assertTrue(dirty["re_seal_required"])
            self.assertEqual(dirty["blocking"], 1)

            (b2 / "Game.pdb").unlink()
            clean, is_err = mcp_server.execute_tool("grg_patch_check", {"target": str(b2), "baseline": str(b1)})
            self.assertFalse(is_err, clean)
            self.assertEqual(clean["status"], "PATCH_DETECTED")
            self.assertEqual(clean["blocking"], 0)

    def _send_jsonl_raw_lines(self, messages: list[dict]) -> list[bytes]:
        raw_in = "\n".join(json.dumps(m) for m in messages) + "\n"
        repo_root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "steam_release_guard.mcp_server"],
            input=raw_in.encode("utf-8"),
            cwd=str(repo_root),
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        return [line for line in proc.stdout.splitlines() if line.strip()]

    def test_mcp_460_item_integrity_diff_paginates_under_32kib_and_preserves_error(self):
        mcp_server._reset_chunk_cache()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build_dir = root / "build"
            for i in range(460):
                p = build_dir / f"assets/sector_{i % 10:02d}/item_data_{i:04d}_payload_entry.bin"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"x")
            (build_dir / "Game.exe").write_bytes(b"MZ")
            man_path = root / "manifest.json"
            created = integrity.create(build_dir, "rel-460", man_path)
            man_sha = created["manifest_sha256"]

            empty_build = root / "empty_build"
            empty_build.mkdir()
            (empty_build / "Game.exe").write_bytes(b"MZ")

            # Run through in-process handle_message to verify exact JSONL line bytes AND persistent session cache
            req = {
                "jsonrpc": "2.0",
                "id": 701,
                "method": "tools/call",
                "params": {
                    "name": "grg_integrity_verify",
                    "arguments": {
                        "build": str(empty_build),
                        "manifest": str(man_path),
                        "build_id": "rel-460",
                        "expected_manifest_sha256": man_sha,
                    },
                },
            }
            resp = mcp_server.handle_message(req)
            wire = json.dumps(resp, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.assertLessEqual(len(wire), mcp_server.INLINE_BUDGET_BYTES)
            res = resp["result"]
            self.assertTrue(res["isError"])
            sc = res["structuredContent"]
            self.assertTrue(sc["truncated"])
            self.assertEqual(sc["status"], "INTEGRITY_MISMATCH")
            self.assertTrue(sc["has_more"])
            self.assertEqual(sc["offset"], 0)
            self.assertGreater(sc["returned_bytes"], 0)
            chunk_id = sc["chunk_id"]
            want_sha = sc["sha256"]
            total_bytes = sc["total_bytes"]
            self.assertEqual(len(want_sha), 64)

            # Reassemble with default grg_read_chunk calls (no limit) checking EVERY JSONL line <= 32768 B
            parts: list[str] = []
            offset = 0
            while True:
                p_resp = mcp_server.handle_message({
                    "jsonrpc": "2.0",
                    "id": 702,
                    "method": "tools/call",
                    "params": {"name": "grg_read_chunk", "arguments": {"chunk_id": chunk_id, "offset": offset}},
                })
                p_wire = json.dumps(p_resp, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                self.assertLessEqual(len(p_wire), mcp_server.INLINE_BUDGET_BYTES)
                self.assertFalse(p_resp["result"]["isError"])
                p_sc = p_resp["result"]["structuredContent"]
                chunk_str = p_sc["content"]
                self.assertEqual(len(chunk_str.encode("utf-8")), p_sc["returned_bytes"])
                self.assertNotIn("\ufffd", chunk_str)
                parts.append(chunk_str)
                if not p_sc["has_more"]:
                    break
                offset = p_sc["next_offset"]
            full_bytes = "".join(parts).encode("utf-8")
            self.assertEqual(len(full_bytes), total_bytes)
            self.assertEqual(hashlib.sha256(full_bytes).hexdigest(), want_sha)
            full_obj = json.loads(full_bytes.decode("utf-8"))
            self.assertEqual(len(full_obj["result"]["missing"]), 460)

            # Max limit=28672 also stays strictly <= 32768 B on the serialized JSONL line
            max_resp = mcp_server.handle_message({
                "jsonrpc": "2.0",
                "id": 703,
                "method": "tools/call",
                "params": {"name": "grg_read_chunk", "arguments": {"chunk_id": chunk_id, "offset": 0, "limit": mcp_server.MAX_CHUNK_LIMIT}},
            })
            max_wire = json.dumps(max_resp, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.assertLessEqual(len(max_wire), mcp_server.INLINE_BUDGET_BYTES)

    def test_mcp_boundary_wire_budget_and_strict_utf8_chunk_slicing(self):
        mcp_server._reset_chunk_cache()
        for n in (1000, 12000, 15000, 18000, 33000):
            payload = {"status": "OK", "blob": "a" * n}
            out = mcp_server._apply_delivery_budget("grg_plan", payload, False, req_id=901)
            wire = mcp_server._serialized_wire_bytes(mcp_server._build_tool_call_response(901, out, False))
            self.assertLessEqual(wire, mcp_server.INLINE_BUDGET_BYTES)
            if n == 1000:
                self.assertNotIn("truncated", out)
            if n >= 18000:
                self.assertTrue(out.get("truncated"))

        # Exact 4-byte UTF-8 rune boundary tests (😀 = 4 UTF-8 bytes)
        raw = '{"status":"OK","file":"prefix_😀_suffix_𠀀_end"}'.encode("utf-8")
        want_sha = hashlib.sha256(raw).hexdigest()
        chunk_id = mcp_server._SESSION_CHUNKS.put("grg_audit", raw)
        emoji_idx = raw.index("😀".encode("utf-8"))

        # limit=1 at start of 4-byte char -> LIMIT_TOO_SMALL_FOR_UTF8_CHAR
        p_small, err_small = mcp_server.execute_tool("grg_read_chunk", {"chunk_id": chunk_id, "offset": emoji_idx, "limit": 1})
        self.assertTrue(err_small)
        self.assertEqual(p_small["code"], "LIMIT_TOO_SMALL_FOR_UTF8_CHAR")

        # mid-character offset (continuation byte) -> INVALID_UTF8_OFFSET
        p_mid, err_mid = mcp_server.execute_tool("grg_read_chunk", {"chunk_id": chunk_id, "offset": emoji_idx + 1, "limit": 3})
        self.assertTrue(err_mid)
        self.assertEqual(p_mid["code"], "INVALID_UTF8_OFFSET")

        # limit=4 at start of 4-byte char -> exact 4 bytes, zero U+FFFD
        p_exact, err_exact = mcp_server.execute_tool("grg_read_chunk", {"chunk_id": chunk_id, "offset": emoji_idx, "limit": 4})
        self.assertFalse(err_exact, p_exact)
        self.assertEqual(p_exact["returned_bytes"], 4)
        self.assertEqual(p_exact["content"], "😀")
        self.assertEqual(p_exact["next_offset"], emoji_idx + 4)

        # Full cursor reassembly with limit=5 across 4-byte UTF-8 chars matches exact SHA-256
        parts = []
        off = 0
        while True:
            pg, pg_err = mcp_server.execute_tool("grg_read_chunk", {"chunk_id": chunk_id, "offset": off, "limit": 5})
            self.assertFalse(pg_err, pg)
            txt = pg["content"]
            self.assertEqual(len(txt.encode("utf-8")), pg["returned_bytes"])
            self.assertLessEqual(pg["returned_bytes"], 5)
            self.assertNotIn("\ufffd", txt)
            parts.append(txt)
            if pg["eof"]:
                break
            off = pg["next_offset"]
        self.assertEqual(hashlib.sha256("".join(parts).encode("utf-8")).hexdigest(), want_sha)


    def test_complete_batch_frames_and_member_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "project.godot").write_text("config_version=5\n", encoding="utf-8")
            for i in range(170):
                (project / f"track_{i:03}_🍊_environment_transition_controller.gd").write_text(
                    "extends Node\n", encoding="utf-8"
                )
            ids = ("one", "two-🍊")
            request = [
                {
                    "jsonrpc": "2.0", "id": id_value, "method": "tools/call",
                    "params": {"name": "grg_godot_scan", "arguments": {"project": str(project)}},
                }
                for id_value in ids
            ]
            for framing in ("jsonl", "framed"):
                with self.subTest(framing=framing):
                    sent, received = io.BytesIO(), io.BytesIO()
                    mcp_server._write_message(sent, request, framing)
                    sent.seek(0)
                    self.assertEqual(mcp_server.serve_stdio(sent, received), 0)
                    self.assertLessEqual(len(received.getvalue()), 32768)
                    received.seek(0)
                    replies, returned_framing, eof = mcp_server._read_message(received)
                    self.assertFalse(eof)
                    self.assertEqual(returned_framing, framing)
                    self.assertEqual([r["id"] for r in replies], list(ids))
                    self.assertTrue(all(not r["result"]["isError"] for r in replies))
                    pages = [r["result"]["structuredContent"] for r in replies
                             if r["result"]["structuredContent"].get("truncated")]
                    self.assertTrue(pages)
                    for page in pages:
                        _, data, sha = mcp_server._SESSION_CHUNKS.get(page["chunk_id"])
                        self.assertEqual(hashlib.sha256(data).hexdigest(), sha)
                        self.assertEqual(sha, page["sha256"])

    def test_mcp_demo_check_and_32kib_pagination(self):
        mcp_server._reset_chunk_cache()
        from steam_release_guard import demo_check
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo = root / "demo_build"
            demo.mkdir()
            (demo / "Game.exe").write_bytes(b"MZ-DEMO")
            (demo / "Level01_Tutorial.unity").write_bytes(b"demo-scene")

            prev, is_err = mcp_server.execute_tool("grg_demo_check", {"build": str(demo), "preview_allowlist": True})
            self.assertFalse(is_err, prev)
            self.assertEqual(prev["status"], "PREVIEW")
            self.assertEqual(prev["file_count"], 2)

            allow_path = root / "allowlist.json"
            demo_check.init_demo_allowlist(demo, allow_path)
            clean, is_err = mcp_server.execute_tool("grg_demo_check", {"build": str(demo), "allowlist": str(allow_path)})
            self.assertFalse(is_err, clean)
            self.assertEqual(clean["status"], "CLEAN")

            for i in range(220):
                p = demo / f"未发布关卡/终极Boss_{i:03d}_secret_fullgame_asset.unity"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"secret")

            req = {
                "jsonrpc": "2.0",
                "id": 801,
                "method": "tools/call",
                "params": {
                    "name": "grg_demo_check",
                    "arguments": {"build": str(demo), "allowlist": str(allow_path)},
                },
            }
            resp = mcp_server.handle_message(req)
            wire = json.dumps(resp, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
            self.assertLessEqual(len(wire), mcp_server.INLINE_BUDGET_BYTES)
            sc = resp["result"]["structuredContent"]
            self.assertTrue(sc["truncated"])
            self.assertEqual(sc["status"], "BLOCKED")
            chunk_id = sc["chunk_id"]
            want_sha = sc["sha256"]

            parts: list[str] = []
            offset = 0
            while True:
                p_resp = mcp_server.handle_message({
                    "jsonrpc": "2.0",
                    "id": 802,
                    "method": "tools/call",
                    "params": {"name": "grg_read_chunk", "arguments": {"chunk_id": chunk_id, "offset": offset}},
                })
                p_wire = json.dumps(p_resp, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
                self.assertLessEqual(len(p_wire), mcp_server.INLINE_BUDGET_BYTES)
                p_sc = p_resp["result"]["structuredContent"]
                chunk_str = p_sc["content"]
                self.assertNotIn("\ufffd", chunk_str)
                parts.append(chunk_str)
                if not p_sc["has_more"]:
                    break
                offset = p_sc["next_offset"]
            full_bytes = "".join(parts).encode("utf-8")
            self.assertEqual(hashlib.sha256(full_bytes).hexdigest(), want_sha)
            full_obj = json.loads(full_bytes.decode("utf-8"))
            self.assertEqual(full_obj["status"], "BLOCKED")
            self.assertEqual(full_obj["unexpected_count"], 220)


if __name__ == "__main__":
    unittest.main()
