from __future__ import annotations

import hashlib
import json
import os
import secrets
import struct
import tempfile
import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from steam_release_guard import core, project_backup
from steam_release_guard.operations import Cancelled, Operation
from steam_release_guard.protection._io import Rejected, file_ref
from steam_release_guard.protection.godot.adapter import M2_VERSION, GodotM1Adapter, NativePckExport
from steam_release_guard.protection.godot.export import Probe, _invoke_encrypted_export, verify_export
from steam_release_guard.protection.godot.fork import BANNER_VERSION, COMPLETION, ENGINE
from steam_release_guard.protection.godot.lease import (COMPILE_KEY, EXPORT_KEY, KEY_INPUT, VERSION_INPUT,
                                                     LocalGodotKeyProvider, asset_lease, key_request, key_version)
from steam_release_guard.protection.godot.pck import inspect_encrypted_pck
from steam_release_guard.protection.godot.template import TARGET, TEMPLATE_NAME, _template_descriptor, template_binding
from steam_release_guard.protection.models import (BuildOutput, FinishBuildRequest, NativeCarrierIdentity,
                                                  PreparedBuild, ProtectionPlan, RunWorkspace)


class LeaseTests(unittest.TestCase):
    def test_versioned_lease_is_released_on_success_failure_and_cancel(self):
        version = key_version(7)
        for event in (None, RuntimeError, Cancelled, KeyboardInterrupt):
            with self.subTest(event=event):
                material = bytearray(secrets.token_bytes(32))
                provider = LocalGodotKeyProvider(version.version, material)
                op = Operation()
                self.assertFalse(provider.acquire(key_request(8), operation=op).ok)
                self.assertFalse(provider.acquire(replace(key_request(7), access="read"), operation=op).ok)
                try:
                    with asset_lease(provider, version, op) as borrowed:
                        self.assertTrue(borrowed.readonly)
                        self.assertTrue(any(borrowed))
                        self.assertFalse(provider.acquire(key_request(7), operation=op).ok)
                        if event is not None:
                            raise event()
                except (RuntimeError, Cancelled, KeyboardInterrupt) as error:
                    self.assertIs(type(error), event)
                self.assertEqual(material, bytes(32))
                self.assertFalse(provider.acquire(key_request(7), operation=op).ok)

    def test_missing_or_wrong_version_never_prints_the_input(self):
        material = secrets.token_hex(32)
        for version, supplied in (("8", material), ("7", material + "bad"), ("7", "0" * 64)):
            with self.subTest(version=version, valid_length=len(supplied) == 64):
                with patch.dict(os.environ, {VERSION_INPUT: version, KEY_INPUT: supplied}):
                    with self.assertRaises(Rejected) as error:
                        LocalGodotKeyProvider.consume_environment(7)
                    self.assertEqual(error.exception.code, "KEY_UNAVAILABLE")
                    self.assertNotIn(material, str(error.exception))
                    self.assertNotIn(KEY_INPUT, os.environ)
                    self.assertNotIn(VERSION_INPUT, os.environ)

    def test_export_keeps_only_safe_observations_on_success_and_failure(self):
        key = secrets.token_bytes(32)
        logged = f"Godot Engine v{BANNER_VERSION}\n{COMPLETION}4\n".encode() + key + key.hex().encode()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            injected = {KEY_INPUT: key.hex(), COMPILE_KEY: key.hex(), EXPORT_KEY: "stale"}

            def child(command, cwd, env, *, operation, timeout):
                self.assertNotIn(key.hex(), command)
                self.assertEqual(env[EXPORT_KEY], key.hex())
                self.assertTrue(all(name not in env for name in (KEY_INPUT, COMPILE_KEY)))
                return 0, logged

            target = "steam_release_guard.protection.godot.export.run_private"
            with patch.dict(os.environ, injected), patch(target, side_effect=child):
                _invoke_encrypted_export((root / "editor.exe",), root, root, memoryview(key), Operation())
            raw = (root / "export.json").read_bytes()
            self.assertTrue(json.loads(raw)["gdmaim_completion_observed"])
            self.assertNotIn(key, raw)
            self.assertNotIn(key.hex().encode(), raw)
            with patch(target, side_effect=Cancelled), self.assertRaises(Cancelled):
                _invoke_encrypted_export((root / "editor.exe",), root, root, memoryview(key), Operation())
            record = json.loads((root / "export.json").read_bytes())
            self.assertIsNone(record["exit_code"])
            self.assertFalse(record["raw_output_retained"])


def _digest(data):
    return hashlib.md5(data, usedforsecurity=False).digest()


def _transform(raw, _iv=None):
    # Synthetic transform for format tests. The Windows integration exercises the real AES implementation.
    return bytes(value ^ 0xA7 for value in raw)


@contextmanager
def _fake_decryptor(_material):
    yield _transform


def _pack(rows, directory_encrypted):
    def region(raw):
        return struct.pack("<16sQ16s", _digest(raw), len(raw), bytes(16)) + _transform(raw + bytes(-len(raw) % 16))

    data, index = bytearray(), bytearray()
    for name, raw, encrypted in rows:
        name = name.encode()
        name += bytes(-len(name) % 4)
        index.extend(struct.pack("<I", len(name)) + name)
        index.extend(struct.pack("<QQ16sI", len(data), len(raw), _digest(raw), int(encrypted)))
        data.extend(region(raw) if encrypted else raw)
    header = struct.pack("<4s5I2Q", b"GDPC", 3, 4, 6, 3, 2 | directory_encrypted, 104, 104 + len(data)) + bytes(64)
    return header + data + struct.pack("<I", len(rows)) + (region(index) if directory_encrypted else index)


class NativePckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = project_backup.safe_path(temp.name)
        tool_dir = self.root / "tool"
        tool_dir.mkdir()
        self.template = tool_dir / TEMPLATE_NAME
        self.template.write_bytes(b"synthetic template identity")
        self.version = key_version(7)
        self.receipt = tool_dir / "template.json"
        core.write_json(self.receipt, _template_descriptor(file_ref(self.template), self.version))
        self.op = Operation()
        self.material = memoryview(secrets.token_bytes(32))
        self.rows = (("project.binary", b"ECFG", True), ("scene.tscn", b"scene", True),
                     ("game.gd", b"func renamed(): pass\n", True), ("resource.tres", b"asset", True))

    def inspect(self, path, closed):
        return inspect_encrypted_pck(file_ref(path), mapping_name="symbols.gd.map", directory_encrypted=closed,
                                     material=self.material, operation=self.op)

    @patch("steam_release_guard.protection.godot.pck.pck_decryptor", _fake_decryptor)
    def test_actual_directory_marks_file_scope_and_private_bytes(self):
        path = self.root / "trial.pck"
        for closed in (False, True):
            raw = _pack(self.rows, closed)
            path.write_bytes(raw)
            result = self.inspect(path, closed)
            self.assertEqual(result.header_flags, 3 if closed else 2)
            self.assertEqual(set(result.encrypted_paths), {name for name, *_ in self.rows})
            for wire, expected_scope, code in (
                    (raw, not closed, "PCK_SCOPE_MISMATCH"),
                    (_pack((*self.rows[:3], ("resource.tres", b"asset", False)), closed), closed, "PCK_SCOPE_MISMATCH"),
                    (_pack((*self.rows, ("opaque.bin", b"res://addons/gdmaim/hook.cfg", True)), closed), closed, "PRIVATE_ARTIFACT"),
                    (raw[:-1], closed, "PCK_INVALID"),
                    (raw[:144] + bytes([raw[144] ^ 1]) + raw[145:], closed, "PCK_INVALID"),
            ):
                with self.subTest(closed=closed, code=code), self.assertRaises(Rejected) as error:
                    path.write_bytes(wire)
                    self.inspect(path, expected_scope)
                self.assertEqual(error.exception.code, code)

    def test_template_receipt_rejects_a_different_key_version_or_executable(self):
        self.assertEqual(template_binding(self.template, self.receipt, self.version)["key_version"]["version"], 7)
        with self.assertRaises(Rejected) as error:
            template_binding(self.template, self.receipt, key_version(8))
        self.assertEqual(error.exception.code, "TEMPLATE_MISMATCH")
        self.template.write_bytes(b"replacement")
        with self.assertRaises(Rejected) as error:
            template_binding(self.template, self.receipt, self.version)
        self.assertEqual(error.exception.code, "TEMPLATE_MISMATCH")

    @patch("steam_release_guard.protection.godot.pck.pck_decryptor", _fake_decryptor)
    def test_after_build_binds_the_candidate_and_rejects_missing_planned_assets(self):
        work = self.root / "work"
        native = NativePckExport(self.version, self.receipt)
        tools = type("Tools", (), {"template": self.template})()
        adapter = GodotM1Adapter(tools, work, Probe(("--probe",), ("ready",)), native=native)
        stage, build, evidence = (core.local_path(work, name) for name in ("staging", "build", "evidence"))
        for directory in (stage, build, evidence, adapter.mappings):
            directory.mkdir(parents=True)
        source = "func original(): pass\n"
        (stage / "game.gd").write_bytes(source.encode())
        mapping = adapter.mappings / "symbols.gd.map"
        mapping.write_bytes(b"\xff" + json.dumps({"version": "2.0", "symbols": {"source": {"original": "renamed"}},
            "scripts": {"res://game.gd": {"source_code": source, "export_code": self.rows[2][1].decode()}}}).encode())
        package = build / "trial.pck"
        carrier = NativeCarrierIdentity("godot-pck", "build", "game", "m2", package.name)
        options = {"target": TARGET, "encryption": "engine-native", "pck": native.scope,
                   "template": template_binding(self.template, self.receipt, self.version), "whitelist": (),
                   "scripts": ("game.gd",), "resources": ("scene.tscn", "resource.tres"),
                   "toolchain": {"sha256": {"gdbc_windows_x64": core.digest(b"synthetic editor extension")}}}
        plan = ProtectionPlan("m2", "3" * 64, "4" * 64, M2_VERSION, (self.version,), (), (), options, (), carrier)
        workspace = RunWorkspace("m2", core.Project(stage, "godot", ENGINE, stage / "project.godot"),
                                 build, evidence, work / "candidate", "5" * 64)
        package.write_bytes(_pack(self.rows[:-1], True))
        with self.assertRaises(Rejected) as error:
            verify_export(workspace, plan, package, mapping, 1, material=self.material, operation=self.op)
        self.assertEqual(error.exception.code, "EXPORT_INCOMPLETE")
        self.assertFalse((evidence / "pck-index.json").exists())
        package.write_bytes(_pack((*self.rows, ("opaque.bin", b"prefix" + mapping.read_bytes(), True)), True))
        with self.assertRaises(Rejected) as error:
            verify_export(workspace, plan, package, mapping, 1, material=self.material, operation=self.op)
        self.assertEqual(error.exception.code, "PRIVATE_ARTIFACT")
        package.write_bytes(_pack((*self.rows, ("opaque.bin", b"synthetic editor extension", True)), True))
        with self.assertRaises(Rejected) as error:
            verify_export(workspace, plan, package, mapping, 1, material=self.material, operation=self.op)
        self.assertEqual(error.exception.code, "PRIVATE_ARTIFACT")
        package.write_bytes(_pack(self.rows, True))
        observed, obfuscation = verify_export(workspace, plan, package, mapping, 1, material=self.material, operation=self.op)
        output = BuildOutput(build, obfuscation, (), observed.artifact_evidence, observed)
        request = FinishBuildRequest(PreparedBuild(workspace, plan, None), output, None, observed)
        self.assertTrue(adapter.after_build(request, operation=self.op).ok)
        for rejected in (replace(request, native_carrier=None), replace(request, encrypted=object()),
                         replace(request, prepared=replace(request.prepared, workspace=replace(workspace, run_id="other"))),
                         replace(request, prepared=replace(request.prepared, plan=replace(plan, key_versions=(key_version(8),))))):
            self.assertFalse(adapter.after_build(rejected, operation=self.op).ok)
        (evidence / "pck-index.json").write_bytes(b"{}")
        self.assertEqual(adapter.after_build(request, operation=self.op).error.code, "PCK_EVIDENCE_MISMATCH")
        package.unlink()
        self.assertEqual(adapter.after_build(request, operation=self.op).error.code, "PCK_EVIDENCE_MISMATCH")
