"""Unit tests for Godot 4.7.2 support, 3D template recipe, dict-key scanning, and program-only asset exclusion."""
from __future__ import annotations

import hashlib
import json
import os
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

    @unittest.skipUnless(os.name == "nt", "Godot AES PCK inspection requires Windows CNG")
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

    def test_fast_launch_contract_verification_and_refusals(self):
        import os
        if os.name != "nt":
            self.skipTest("Windows x64 only")
        from steam_release_guard.protection._native import SODIUM_VERSION, Sodium, _byte, _load_library
        from steam_release_guard.protection.godot import fast_launch
        from steam_release_guard.protection.godot._signing import signing_version
        from steam_release_guard.protection.grgpack import RELEASE_DOMAIN

        # Find local libsodium.dll if available; otherwise skip native signing test
        dll_candidates = [
            Path(r"D:\grg-ag-animal47-20261205\runtime-deps\libsodium.dll"),
            Path(r"D:\ocra工作区\GameReleaseGuard-children\godot-feasibility-20261204-isolated\.local\godot-poc\vendor\libsodium-1.0.21-msvc\x64\Release\v143\dynamic\libsodium.dll"),
        ]
        dll_path = next((p for p in dll_candidates if p.is_file()), None)
        if dll_path is None:
            self.skipTest("Pinned libsodium.dll not present in test environment")

        sodium = Sodium(_load_library(dll_path))
        dll_sha = hashlib.sha256(dll_path.read_bytes()).hexdigest()
        seed1 = (_byte * 32)(*range(1, 33))
        pub1, sec1 = (_byte * 32)(), (_byte * 64)()
        sodium.seed_keypair(seed1, pub1, sec1)
        pub1_bytes = bytes(pub1)
        seed2 = (_byte * 32)(*range(33, 65))
        pub2, sec2 = (_byte * 32)(), (_byte * 64)()
        sodium.seed_keypair(seed2, pub2, sec2)
        pub2_bytes = bytes(pub2)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dist = base / "dist"
            dist.mkdir()
            (dist / "COPYRIGHT.txt").write_bytes(b"COPYRIGHT")
            (dist / "LICENSE.txt").write_bytes(b"LICENSE")
            (dist / "trial.exe").write_bytes(b"X" * (2 * 1024 * 1024 + 17))  # 3 chunks -> exercises mmap path
            (dist / "trial.pck").write_bytes(b"GDPC_MOCK")
            files, chunks = release.snapshot_distribution(dist, operation=Operation())
            sv = signing_version(1)
            plan_sha = "1" * 64
            binding = {
                "plan_sha256": plan_sha,
                "profile_sha256": "2" * 64,
                "source_manifest_sha256": "3" * 64,
                "after_build_sha256": "4" * 64,
                "engine": "godot",
                "engine_version": "4.7.2",
                "target": "windows-x86_64",
                "adapter_version": "0.3.0-m3",
                "carrier": {"kind": "godot-pck", "protection_stage": "build", "project_id": "p", "build_id": "b1", "relative_path": "trial.pck"},
                "asset_key_version": {"key_id": "godot-pck", "version": 1, "purpose": "asset"},
                "signer": {"key_id": sv.key_id, "version": sv.version, "purpose": sv.purpose},
                "probe": {"scene": "res://scenes/table.tscn", "arguments": ["--p"], "required_output": ["PROBE_MAIN scene=res://scenes/table.tscn ok=1", "PROBE_END PASS"]},
                "file_chunks": chunks,
            }
            manifest_bytes = release.native_manifest("b1", files, binding)
            sig_bytes = sodium.sign(sec1, RELEASE_DOMAIN + manifest_bytes)
            sodium.wipe(seed1); sodium.wipe(sec1); sodium.wipe(seed2); sodium.wipe(sec2)
            man_p = base / "release.json"
            sig_p = base / "release.ed25519"
            man_p.write_bytes(manifest_bytes)
            sig_p.write_bytes(sig_bytes)
            man_sha = hashlib.sha256(manifest_bytes).hexdigest()

            class DummyProc:
                pid = 777
                returncode = 0
                def wait(self, timeout=None): return 0

            common = dict(
                plan_sha256=plan_sha, manifest_sha256=man_sha, build_id="b1",
                signer_version=1, public_key=pub1_bytes, libsodium_dll=dll_path,
                libsodium_sha256=dll_sha, expected_binding=binding,
            )
            prof = base / "player-profile"
            with mock.patch("steam_release_guard.protection.godot.fast_launch.subprocess.Popen", return_value=DummyProc()):
                gate, att = fast_launch.verify_and_launch_window(
                    dist, man_p, sig_p, evidence=base / "ev-ok", profile_dir=prof, **common,
                )
                self.assertEqual(gate["status"], "VERIFIED")
                self.assertEqual(gate["libsodium"], SODIUM_VERSION)
                self.assertEqual(att["profile_mode"], "persistent")
                self.assertTrue((base / "ev-ok" / "runtime-gate.json").is_file())
                self.assertTrue((base / "ev-ok" / "runtime.json").is_file())

                # Refusal 1: wrong public key
                with self.assertRaises(fast_launch.FastRejected) as r1:
                    fast_launch.verify_and_launch_window(dist, man_p, sig_p, evidence=base / "ev-r1", **{**common, "public_key": pub2_bytes})
                self.assertEqual(r1.exception.code, "RELEASE_SIGNATURE_INVALID")

                # Refusal 2: overlapping profile_dir
                with self.assertRaises(fast_launch.FastRejected) as r2:
                    fast_launch.verify_and_launch_window(dist, man_p, sig_p, evidence=base / "ev-r2", profile_dir=dist / "p", **common)
                self.assertEqual(r2.exception.code, "INVALID_LAUNCH_OPTIONS")

                # Refusal 3: tampered libsodium SHA-256
                with self.assertRaises(fast_launch.FastRejected) as r3:
                    fast_launch.verify_and_launch_window(dist, man_p, sig_p, evidence=base / "ev-r3", **{**common, "libsodium_sha256": "0" * 64})
                self.assertEqual(r3.exception.code, "NOT_VERIFIED")

                # Refusal 4: dirty extra file
                (dist / "extra.dll").write_bytes(b"NO")
                with self.assertRaises(fast_launch.FastRejected) as r4:
                    fast_launch.verify_and_launch_window(dist, man_p, sig_p, evidence=base / "ev-r4", **common)
                self.assertEqual(r4.exception.code, "RELEASE_CANDIDATE_DIRTY")
                (dist / "extra.dll").unlink()

                # Refusal 5: tampered trial.pck 1-bit
                (dist / "trial.pck").write_bytes(b"GDPC_MOCL")
                with self.assertRaises(fast_launch.FastRejected) as r5:
                    fast_launch.verify_and_launch_window(dist, man_p, sig_p, evidence=base / "ev-r5", **common)
                self.assertEqual(r5.exception.code, "RELEASE_FILE_CHANGED")

    def test_native_win64_launcher_refuses_all_tamper_cases(self):
        import os
        import subprocess
        if os.name != "nt":
            self.skipTest("Windows x64 only")
        launcher = Path(__file__).resolve().parents[1] / "steam_release_guard" / "protection" / "godot" / "native" / "grg_godot_launcher_win64.exe"
        if not launcher.is_file():
            self.skipTest("Native Win64 launcher binary not built")
        from steam_release_guard.protection._native import Sodium, _byte, _load_library
        from steam_release_guard.protection.godot._signing import signing_version
        from steam_release_guard.protection.grgpack import RELEASE_DOMAIN

        dll_candidates = [
            Path(r"D:\grg-ag-animal47-20261205\runtime-deps\libsodium.dll"),
            Path(r"D:\ocra工作区\GameReleaseGuard-children\godot-feasibility-20261204-isolated\.local\godot-poc\vendor\libsodium-1.0.21-msvc\x64\Release\v143\dynamic\libsodium.dll"),
        ]
        dll_path = next((p for p in dll_candidates if p.is_file()), None)
        if dll_path is None:
            self.skipTest("Pinned libsodium.dll not present in test environment")

        sodium = Sodium(_load_library(dll_path))
        dll_sha = hashlib.sha256(dll_path.read_bytes()).hexdigest()
        seed1 = (_byte * 32)(*range(11, 43))
        pub1, sec1 = (_byte * 32)(), (_byte * 64)()
        sodium.seed_keypair(seed1, pub1, sec1)
        pub1_hex = bytes(pub1).hex()
        seed2 = (_byte * 32)(*range(51, 83))
        pub2, sec2 = (_byte * 32)(), (_byte * 64)()
        sodium.seed_keypair(seed2, pub2, sec2)
        pub2_hex = bytes(pub2).hex()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dist = root / "m3-signed-release"
            auth = root / "m3-authority"
            deps = root / "runtime-deps"
            dist.mkdir(); auth.mkdir(); deps.mkdir()
            (deps / "libsodium.dll").write_bytes(dll_path.read_bytes())
            (dist / "COPYRIGHT.txt").write_bytes(b"COPYRIGHT")
            (dist / "LICENSE.txt").write_bytes(b"LICENSE")
            (dist / "trial.exe").write_bytes(b"E" * (2 * 1024 * 1024 + 33))
            (dist / "trial.pck").write_bytes(b"GDPC_NATIVE_TEST")
            files, chunks = release.snapshot_distribution(dist, operation=Operation())
            sv = signing_version(1)
            plan_sha = "a" * 64
            binding = {
                "plan_sha256": plan_sha, "profile_sha256": "b" * 64,
                "source_manifest_sha256": "c" * 64, "after_build_sha256": "d" * 64,
                "engine": "godot", "engine_version": "4.7.2", "target": "windows-x86_64",
                "adapter_version": "0.3.0-m3",
                "carrier": {"kind": "godot-pck", "protection_stage": "build", "project_id": "p", "build_id": "b-nat", "relative_path": "trial.pck"},
                "asset_key_version": {"key_id": "godot-pck", "version": 1, "purpose": "asset"},
                "signer": {"key_id": sv.key_id, "version": sv.version, "purpose": sv.purpose},
                "probe": {"scene": "res://scenes/table.tscn", "arguments": ["--p"], "required_output": ["PROBE_MAIN scene=res://scenes/table.tscn ok=1", "PROBE_END PASS"]},
                "file_chunks": chunks,
            }
            man_bytes = release.native_manifest("b-nat", files, binding)
            sig_bytes = sodium.sign(sec1, RELEASE_DOMAIN + man_bytes)
            sodium.wipe(seed1); sodium.wipe(sec1); sodium.wipe(seed2); sodium.wipe(sec2)
            (auth / "release.json").write_bytes(man_bytes)
            (auth / "release.ed25519").write_bytes(sig_bytes)
            pub_base = {
                "build_id": "b-nat", "plan_sha256": plan_sha,
                "manifest_sha256": hashlib.sha256(man_bytes).hexdigest(),
                "signer_version": 1, "public_key_hex": pub1_hex,
                "libsodium_rel": "runtime-deps/libsodium.dll", "libsodium_sha256": dll_sha,
            }

            def run_refuse(extra_args=()):
                res = subprocess.run([str(launcher), "--root", str(root), *extra_args], capture_output=True, text=True, timeout=15)
                self.assertEqual(res.returncode, 2, (res.stdout, res.stderr))
                return json.loads(res.stderr)["code"]

            # 1) Wrong public key
            (auth / "trusted-public.json").write_text(json.dumps({**pub_base, "public_key_hex": pub2_hex}), encoding="utf-8")
            self.assertEqual(run_refuse(), "RELEASE_SIGNATURE_INVALID")
            (auth / "trusted-public.json").write_text(json.dumps(pub_base), encoding="utf-8")

            # 2) Tampered libsodium SHA-256
            (auth / "trusted-public.json").write_text(json.dumps({**pub_base, "libsodium_sha256": "0" * 64}), encoding="utf-8")
            self.assertEqual(run_refuse(), "NOT_VERIFIED")
            (auth / "trusted-public.json").write_text(json.dumps(pub_base), encoding="utf-8")

            # 3) Overlapping profile dir inside release dir
            self.assertEqual(run_refuse(["--profile-dir", str(dist / "bad-prof")]), "INVALID_LAUNCH_OPTIONS")

            # 4) Dirty extra file
            (dist / "injected.dll").write_bytes(b"NO")
            self.assertEqual(run_refuse(), "RELEASE_CANDIDATE_DIRTY")
            (dist / "injected.dll").unlink()

            # 5) Tampered trial.pck 1-bit
            (dist / "trial.pck").write_bytes(b"GDPC_NATIVE_TESU")
            self.assertEqual(run_refuse(), "RELEASE_FILE_CHANGED")
            (dist / "trial.pck").write_bytes(b"GDPC_NATIVE_TEST")

            # 6) Missing trial.pck
            (dist / "trial.pck").unlink()
            self.assertEqual(run_refuse(), "RELEASE_FILE_MISSING")

    def test_native_win64_launcher_normal_path_and_length_boundaries(self):
        import os
        import subprocess
        if os.name != "nt":
            self.skipTest("Windows x64 only")
        launcher = Path(__file__).resolve().parents[1] / "steam_release_guard" / "protection" / "godot" / "native" / "grg_godot_launcher_win64.exe"
        if not launcher.is_file():
            self.skipTest("Native Win64 launcher binary not built")
        from steam_release_guard.protection._native import SODIUM_VERSION, Sodium, _byte, _load_library
        from steam_release_guard.protection.godot._signing import signing_version
        from steam_release_guard.protection.grgpack import RELEASE_DOMAIN

        dll_candidates = [
            Path(r"D:\grg-ag-animal47-20261205\runtime-deps\libsodium.dll"),
            Path(r"D:\ocra工作区\GameReleaseGuard-children\godot-feasibility-20261204-isolated\.local\godot-poc\vendor\libsodium-1.0.21-msvc\x64\Release\v143\dynamic\libsodium.dll"),
        ]
        dll_path = next((p for p in dll_candidates if p.is_file()), None)
        if dll_path is None:
            self.skipTest("Pinned libsodium.dll not present in test environment")

        # 1) Exhaustive CLI path-length, join-overflow, truncation, and missing-value boundary tests
        over_1040 = "D:\\" + "a" * 1037
        over_2048 = "D:\\" + "b" * 2045
        over_4096 = "D:\\" + "c" * 4093
        join_root_1030 = "D:\\" + "r" * 1027          # fits PATH_CAP, but + \m3-signed-release overflows PATH_CAP
        join_prof_1037 = "D:\\" + "p" * 1034          # fits PATH_CAP, but + \tmp overflows PATH_CAP
        join_ev_1022   = "D:\\" + "e" * 1019          # fits PATH_CAP, but + \runtime-spawn.json.tmp-<pid> overflows PATH_CAP

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dist = root / "m3-signed-release"
            auth = root / "m3-authority"
            deps = root / "runtime-deps"
            dist.mkdir(); auth.mkdir(); deps.mkdir()
            (deps / "libsodium.dll").write_bytes(dll_path.read_bytes())
            # Use system cmd.exe as a real harmless Win64 executable that exits 0 immediately when stdin=NULL
            cmd_sys = Path(os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe"))
            (dist / "COPYRIGHT.txt").write_bytes(b"COPYRIGHT")
            (dist / "LICENSE.txt").write_bytes(b"LICENSE")
            (dist / "trial.exe").write_bytes(cmd_sys.read_bytes())
            (dist / "trial.pck").write_bytes(b"GDPC_BOUNDARY_OK")

            sodium = Sodium(_load_library(dll_path))
            dll_sha = hashlib.sha256(dll_path.read_bytes()).hexdigest()
            seed = (_byte * 32)(*range(21, 53))
            pub, sec = (_byte * 32)(), (_byte * 64)()
            sodium.seed_keypair(seed, pub, sec)
            pub_hex = bytes(pub).hex()

            files, chunks = release.snapshot_distribution(dist, operation=Operation())
            sv = signing_version(1)
            plan_sha = "f" * 64
            binding = {
                "plan_sha256": plan_sha, "profile_sha256": "e" * 64,
                "source_manifest_sha256": "d" * 64, "after_build_sha256": "c" * 64,
                "engine": "godot", "engine_version": "4.7.2", "target": "windows-x86_64",
                "adapter_version": "0.3.0-m3",
                "carrier": {"kind": "godot-pck", "protection_stage": "build", "project_id": "p", "build_id": "b-len", "relative_path": "trial.pck"},
                "asset_key_version": {"key_id": "godot-pck", "version": 1, "purpose": "asset"},
                "signer": {"key_id": sv.key_id, "version": sv.version, "purpose": sv.purpose},
                "probe": {"scene": "res://scenes/table.tscn", "arguments": ["--p"], "required_output": ["PROBE_MAIN scene=res://scenes/table.tscn ok=1", "PROBE_END PASS"]},
                "file_chunks": chunks,
            }
            man_bytes = release.native_manifest("b-len", files, binding)
            sig_bytes = sodium.sign(sec, RELEASE_DOMAIN + man_bytes)
            sodium.wipe(seed); sodium.wipe(sec)
            (auth / "release.json").write_bytes(man_bytes)
            (auth / "release.ed25519").write_bytes(sig_bytes)
            (auth / "trusted-public.json").write_text(json.dumps({
                "build_id": "b-len", "plan_sha256": plan_sha,
                "manifest_sha256": hashlib.sha256(man_bytes).hexdigest(),
                "signer_version": 1, "public_key_hex": pub_hex,
                "libsodium_rel": "runtime-deps/libsodium.dll", "libsodium_sha256": dll_sha,
            }), encoding="utf-8")

            # Positive normal-path launch: must verify Ed25519 + chunks, write all 3 receipts, and exit 0
            ev_ok = root / "ev-normal-ok"
            prof_ok = root / "player-profile-ok"
            ok_res = subprocess.run(
                [str(launcher), "--root", str(root), "--evidence", str(ev_ok), "--profile-dir", str(prof_ok), "10"],
                capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(ok_res.returncode, 0, (ok_res.stdout, ok_res.stderr))
            ok_out = json.loads(ok_res.stdout)
            self.assertEqual(ok_out["status"], "VERIFIED_AND_EXITED")
            self.assertEqual(ok_out["libsodium"], SODIUM_VERSION)
            self.assertEqual(ok_out["profile_mode"], "persistent")
            self.assertTrue((ev_ok / "runtime-gate.json").is_file())
            self.assertTrue((ev_ok / "runtime-spawn.json").is_file())
            self.assertTrue((ev_ok / "runtime.json").is_file())

            # Negative boundary & over-limit path cases: ALL must cleanly return exit 2 + readable INVALID_LAUNCH_OPTIONS JSON
            bad_cases = [
                ["--root", over_1040],
                ["--root=" + over_2048],
                ["--root", over_4096],
                ["--root", join_root_1030],
                ["--root", str(root), "--profile-dir", over_1040],
                ["--root", str(root), "--profile-dir=" + over_2048],
                ["--root", str(root), "--profile-dir", join_prof_1037],
                ["--root", str(root), "--evidence", over_1040],
                ["--root", str(root), "--evidence=" + over_2048],
                ["--root", str(root), "--evidence", join_ev_1022],
                ["--root", str(root), "--capture", over_1040],
                ["--root", str(root), "--capture=" + over_2048],
                ["--root", str(root), "--resolution", "1" * 64],
                ["--root"],
                ["--root", str(root), "--profile-dir"],
                ["--root", str(root), "--evidence"],
                ["--root", str(root), "--capture"],
            ]
            for argv in bad_cases:
                res = subprocess.run([str(launcher), *argv], capture_output=True, text=True, timeout=10)
                self.assertEqual(res.returncode, 2, f"Expected exit 2 for {argv[:2]}: rc={res.returncode} err={res.stderr}")
                payload = json.loads(res.stderr)
                self.assertEqual(payload["status"], "REJECTED")
                self.assertEqual(payload["code"], "INVALID_LAUNCH_OPTIONS", payload)
                self.assertTrue(len(payload["message"]) > 10, payload)


if __name__ == "__main__":
    unittest.main()
