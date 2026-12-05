"""Unit tests for Godot 4.7.2 support, 3D template recipe, dict-key scanning, and program-only asset exclusion."""
from __future__ import annotations

import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
from secrets import token_bytes
from unittest import mock

from steam_release_guard import core
from steam_release_guard.operations import Operation
from steam_release_guard.protection.godot._cng import pck_encryptor
from steam_release_guard.protection._io import Rejected, file_ref
from steam_release_guard.protection.godot import _template_source, export, fork, pck, release, scan, template
from steam_release_guard.protection.godot.adapter import GodotM1Adapter, NativePckExport
from steam_release_guard.protection.godot.export import Probe
from steam_release_guard.protection.godot.lease import key_version
from steam_release_guard.protection.models import DetectRequest


def _build_synthetic_pck(entries: list[tuple[str, bytes, bool]], material: bytes | None, *,
                         pck_ver: int, engine_tuple: tuple[int, int, int], dir_encrypted: bool) -> bytes:
    payload = bytearray()
    directory = bytearray()
    enc_ctx = pck_encryptor(material) if material is not None else None
    encrypt = enc_ctx.__enter__() if enc_ctx is not None else None
    try:
        def region(data: bytes, checksum: bytes) -> bytes:
            iv = token_bytes(16)
            return struct.pack("<16sQ16s", checksum, len(data), iv) + encrypt(data + bytes(-len(data) % 16), iv)

        for name, data, is_enc in entries:
            raw_name = name.encode("utf-8")
            raw_name += bytes(-len(raw_name) % 4)
            checksum = hashlib.md5(data, usedforsecurity=False).digest()
            directory.extend(struct.pack("<I", len(raw_name)) + raw_name)
            directory.extend(struct.pack("<QQ16sI", len(payload), len(data), checksum, 1 if is_enc else 0))
            payload.extend(region(data, checksum) if is_enc else data)
        if dir_encrypted:
            index_blob = region(bytes(directory), hashlib.md5(directory, usedforsecurity=False).digest())
        else:
            index_blob = bytes(directory)
    finally:
        if enc_ctx is not None:
            enc_ctx.__exit__(None, None, None)
    base = 104
    flags = 3 if dir_encrypted else 2
    major, minor, patch = engine_tuple
    return (struct.pack("<4s5I2Q", b"GDPC", pck_ver, major, minor, patch, flags, base, base + len(payload))
            + bytes(64) + payload + struct.pack("<I", len(entries)) + index_blob)


class Godot472AndProgramScopeTests(unittest.TestCase):
    def test_scan_preserves_dictionary_literal_identifier_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "project.godot").write_text(
                'config_version=5\n[application]\nrun/main_scene="res://main.tscn"\n',
                encoding="utf-8",
            )
            (root / "rules.gd").write_text(
                'extends RefCounted\n'
                'func make(kind, rank, subsidy):\n'
                '\treturn {"kind": kind, "rank": rank, "subsidy": subsidy, "not valid": 1}\n'
                'func label(x):\n'
                '\tmatch x:\n'
                '\t\t"single":\n'
                '\t\t\treturn 1\n'
                '\treturn 0\n',
                encoding="utf-8",
            )
            result = scan.scan_project(root, ("project.godot", "rules.gd"), operation=Operation())
            self.assertIn("kind", result.whitelist)
            self.assertIn("rank", result.whitelist)
            self.assertIn("subsidy", result.whitelist)
            self.assertNotIn("single", result.whitelist)
            self.assertEqual(result.pending_review, ())

    def test_benign_shutdown_rid_leaks_allowed_but_script_errors_still_rejected(self):
        banner = f"Godot Engine v{fork.ENGINE_PROFILES['4.7.2']['banner']} - https://godotengine.org\n"
        benign_log = (
            banner
            + "CAPTURE_RESULT: 0\n"
            + "ERROR: 2 RID allocations of type 'N5GLES37TextureE' were leaked at exit.\n"
            + "ERROR: Texture with GL ID of 36: leaked 524288 bytes.\n"
        )
        self.assertFalse(export._has_fatal_engine_error(benign_log))
        export._require_engine_success(0, benign_log, "probe", banner=fork.ENGINE_PROFILES["4.7.2"]["banner"])

        fatal_script_log = banner + 'SCRIPT ERROR: Invalid access to property or key "kind" on Dictionary.\n'
        self.assertTrue(export._has_fatal_engine_error(fatal_script_log))
        with self.assertRaises(Rejected) as ctx:
            export._require_engine_success(0, fatal_script_log, "probe", banner=fork.ENGINE_PROFILES["4.7.2"]["banner"])
        self.assertEqual(ctx.exception.code, "GODOT_FAILED")

        fatal_generic_log = banner + "ERROR: Cannot open file res://missing.tscn\n"
        self.assertTrue(export._has_fatal_engine_error(fatal_generic_log))

    def test_pck_v4_472_and_program_only_image_exclusion(self):
        material = token_bytes(32)
        with tempfile.TemporaryDirectory() as tmp:
            pck_path = Path(tmp) / "trial.pck"
            # Program files encrypted, PNG image intentionally unencrypted per exclude filter
            blob = _build_synthetic_pck(
                [
                    ("scripts/table.gd", b"extends Node3D\n", True),
                    ("project.binary", b"BIN", True),
                    ("art/hero.png", b"\x89PNG\r\n\x1a\nDATA", False),
                ],
                material,
                pck_ver=4,
                engine_tuple=(4, 7, 2),
                dir_encrypted=True,
            )
            pck_path.write_bytes(blob)
            artifact = file_ref(pck_path)

            # Without exclude patterns, unencrypted PNG must be rejected as scope mismatch
            with self.assertRaises(Rejected) as mismatch:
                pck.inspect_encrypted_pck(
                    artifact, mapping_name=None, directory_encrypted=True,
                    material=material, operation=Operation(), engine="4.7.2",
                )
            self.assertEqual(mismatch.exception.code, "PCK_SCOPE_MISMATCH")

            # With *.png excluded, program files encrypted + PNG unencrypted passes cleanly
            insp = pck.inspect_encrypted_pck(
                artifact, mapping_name=None, directory_encrypted=True,
                material=material, operation=Operation(), engine="4.7.2",
                excluded_patterns=pck.parse_exclude_filters("*.png,*.jpg"),
            )
            self.assertEqual(insp.encrypted_paths, ("project.binary", "scripts/table.gd"))

            # Wrong engine expectation (4.6.3 on a 4.7.2 v4 PCK) must be rejected
            with self.assertRaises(Rejected) as wrong_eng:
                pck.inspect_encrypted_pck(
                    artifact, mapping_name=None, directory_encrypted=True,
                    material=material, operation=Operation(), engine="4.6.3",
                    excluded_patterns=pck.parse_exclude_filters("*.png"),
                )
            self.assertEqual(wrong_eng.exception.code, "PCK_INVALID")

    def test_adapter_detect_472_and_reject_unsupported_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "game"
            proj.mkdir()
            (proj / "project.godot").write_text(
                'config_version=5\n[application]\nconfig/features=PackedStringArray("4.7", "GL Compatibility")\n',
                encoding="utf-8",
            )
            tc = fork.Toolchain(root / "gdmaim.zip", root / "godot.exe", root / "tpl.exe")
            probe = Probe(("--test",), ("OK",))
            native = NativePckExport(key_version(1), root / "template.json", True, "*.png,*.jpg")
            self.assertEqual(native.scope["exclude"], "*.png,*.jpg")

            adapter = GodotM1Adapter(tc, root / "work", probe, native=native)
            with mock.patch.object(fork.Toolchain, "verify", return_value={"godot": fork.ENGINE_PROFILES["4.7.2"]["banner"]}):
                res = adapter.detect(DetectRequest(proj, engine_hint="godot"), operation=Operation())
            self.assertTrue(res.ok, res.error)
            self.assertEqual(res.value.project.version, "4.7.2")

            # Unsupported 4.5 still rejected
            (proj / "project.godot").write_text(
                'config_version=5\n[application]\nconfig/features=PackedStringArray("4.5", "GL Compatibility")\n',
                encoding="utf-8",
            )
            res_bad = adapter.detect(DetectRequest(proj, engine_hint="godot"), operation=Operation())
            self.assertFalse(res_bad.ok)
            self.assertEqual(res_bad.error.code, "UNSUPPORTED_PROJECT")

    def test_template_472_3d_descriptor_and_source_patch_distinct(self):
        self.assertNotEqual(
            _template_source.source_patch_sha256("4.6.3"),
            _template_source.source_patch_sha256("4.7.2"),
        )
        self.assertIn("disable_3d=no", template.BUILD_OPTIONS_3D)
        self.assertIn("disable_3d=yes", template.BUILD_OPTIONS)
        self.assertEqual(template.template_version_for("4.7.2"), "4.7.2.stable.custom_build.ed1daf0bf")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tpl_file = root / template.TEMPLATE_NAME
            tpl_file.write_bytes(b"FAKE_TEMPLATE_472")
            art = file_ref(tpl_file)
            ver = key_version(1)
            desc = template._template_descriptor(art, ver, engine="4.7.2", enable_3d=True)
            receipt = root / "template.json"
            receipt.write_text(json.dumps(desc), encoding="utf-8")
            bound = template.template_binding(tpl_file, receipt, ver, engine="4.7.2")
            self.assertEqual(bound["engine"], "4.7.2.stable.custom_build.ed1daf0bf")
            self.assertIn("disable_3d=no", bound["build_options"])
            with self.assertRaises(Rejected):
                template.template_binding(tpl_file, receipt, ver, engine="4.6.3")

    def test_persistent_profile_dir_reuses_cache_and_rejects_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "dist"
            root.mkdir()
            (root / "trial.exe").write_bytes(b"EXE")
            profile = base / "player-profile"
            gate = {"manifest_sha256": "a" * 64, "plan_sha256": "b" * 64, "files": []}

            seen_envs = []

            class DummyProc:
                pid = 4321
                returncode = 0

                def poll(self):
                    return 0

                def wait(self, timeout=None):
                    return 0

            def fake_popen(cmd, *, cwd, env, stdin, stdout, stderr):
                seen_envs.append(dict(env))
                return DummyProc()

            with mock.patch("steam_release_guard.protection.godot.release.subprocess.Popen", side_effect=fake_popen):
                ev1 = base / "ev1"
                ev1.mkdir()
                core.write_json(ev1 / "runtime-gate.json", gate)
                att1 = release.run_windowed(root, ev1, Operation(), gate=gate, profile_dir=profile, _verified_root=True)
                self.assertEqual(att1["profile_mode"], "persistent")
                self.assertTrue((profile / "tmp").is_dir())

                ev2 = base / "ev2"
                ev2.mkdir()
                core.write_json(ev2 / "runtime-gate.json", gate)
                att2 = release.run_windowed(root, ev2, Operation(), gate=gate, profile_dir=profile, _verified_root=True)
                self.assertEqual(att2["profile_mode"], "persistent")
                self.assertEqual(seen_envs[0]["APPDATA"], seen_envs[1]["APPDATA"])
                self.assertEqual(seen_envs[0]["LOCALAPPDATA"], seen_envs[1]["LOCALAPPDATA"])
                self.assertNotEqual(ev1, ev2)
                self.assertTrue((ev1 / "runtime.json").is_file() and (ev2 / "runtime.json").is_file())

                # Overlapping profile_dir inside root or evidence must be rejected
                ev3 = base / "ev3"
                ev3.mkdir()
                core.write_json(ev3 / "runtime-gate.json", gate)
                with self.assertRaises(Rejected) as bad_root:
                    release.run_windowed(root, ev3, Operation(), gate=gate, profile_dir=root / "sub", _verified_root=True)
                self.assertEqual(bad_root.exception.code, "INVALID_LAUNCH_OPTIONS")
                with self.assertRaises(Rejected) as bad_ev:
                    release.run_windowed(root, ev3, Operation(), gate=gate, profile_dir=ev3 / "sub", _verified_root=True)
                self.assertEqual(bad_ev.exception.code, "INVALID_LAUNCH_OPTIONS")

    def test_canonical_image_exclude_filter_matches_source_and_imported_artifacts(self):
        canonical = (
            "*.png,*.jpg,*.jpeg,*.webp,*.bmp,*.tga,*.svg,*.gif,"
            "*.ctex,*.png.import,*.jpg.import,*.jpeg.import,*.webp.import,"
            "*.bmp.import,*.tga.import,*.svg.import,*.gif.import"
        )
        patterns = pck.parse_exclude_filters(canonical)
        self.assertTrue(pck.is_excluded_path("synthetic_raw.png", patterns))
        self.assertTrue(pck.is_excluded_path(".godot/imported/synthetic_imported.png-abc123.ctex", patterns))
        self.assertTrue(pck.is_excluded_path("synthetic_imported.png.import", patterns))
        self.assertFalse(pck.is_excluded_path("scripts/table.gd", patterns))
        self.assertFalse(pck.is_excluded_path("scenes/table.tscn", patterns))
        self.assertFalse(pck.is_excluded_path("project.binary", patterns))


if __name__ == "__main__":
    unittest.main()
