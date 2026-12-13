"""Unit tests for v0.8.4 Update & Patch Detection (update-check, patch-check, hot-update auto-detect)."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from steam_release_guard import cli, core, patch_check, update_check
from steam_release_guard.advanced import integrity


def _start_mock_server(status_code: int, payload: dict | None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            if payload is not None:
                self.wfile.write(json.dumps(payload).encode("utf-8"))

        def log_message(self, format, *args):
            return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_port}/releases/latest"


class UpdateAndPatchDetectionTests(unittest.TestCase):
    def test_semver_and_opt_in_update_check_states(self):
        self.assertGreater(update_check.compare_semver("v0.8.5", "v0.8.4"), 0)
        self.assertEqual(update_check.compare_semver("0.8.4", "v0.8.4"), 0)
        self.assertGreater(update_check.compare_semver("v0.8.4", "v0.8.4-rc1"), 0)
        self.assertLess(update_check.compare_semver("v0.8.3", "v0.8.4"), 0)

        # UP_TO_DATE
        srv_up, url_up = _start_mock_server(200, {
            "tag_name": "v0.8.4",
            "html_url": "https://github.com/huangzhuzhu75-bit/game-release-guard/releases/tag/v0.8.4",
            "assets": [{
                "name": "SHA256SUMS.txt",
                "browser_download_url": "https://github.com/huangzhuzhu75-bit/game-release-guard/releases/download/v0.8.4/SHA256SUMS.txt",
            }],
        })
        try:
            res = update_check.check_for_update("0.8.4", url_up)
            self.assertEqual(res["status"], "UP_TO_DATE")
            self.assertTrue(res["checked_online"])
            self.assertEqual(res["current_version"], "v0.8.4")
            self.assertEqual(res["latest_version"], "v0.8.4")
            self.assertTrue(res["sha256sums_url"].endswith("/v0.8.4/SHA256SUMS.txt"))
        finally:
            srv_up.shutdown()
            srv_up.server_close()

        # UPDATE_AVAILABLE via CLI
        srv_new, url_new = _start_mock_server(200, {
            "tag_name": "v0.9.1",
            "html_url": "https://github.com/huangzhuzhu75-bit/game-release-guard/releases/tag/v0.9.1",
            "assets": [],
        })
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["update-check", "--api-url", url_new, "--json"])
            self.assertEqual(rc, 0)
            env = json.loads(buf.getvalue())
            self.assertEqual(env["status"], "UPDATE_AVAILABLE")
            self.assertEqual(env["result"]["latest_version"], "v0.9.1")
            self.assertTrue(env["result"]["checked_online"])
        finally:
            srv_new.shutdown()
            srv_new.server_close()

        # OFFLINE via HTTP 503
        srv_err, url_err = _start_mock_server(503, None)
        try:
            res_off = update_check.check_for_update("0.8.4", url_err)
            self.assertEqual(res_off["status"], "OFFLINE")
            self.assertTrue(res_off["checked_online"])
            self.assertEqual(res_off["latest_version"], "")
        finally:
            srv_err.shutdown()
            srv_err.server_close()

    def test_duplicate_release_path_is_not_a_valid_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "build"
            target.mkdir()
            baseline = root / "before.json"
            first = {"path": "demo.json", "bytes": 49, "sha256": "0" * 64}
            second = {**first, "sha256": "1" * 64}
            baseline.write_text(json.dumps({"files": [first, second]}), encoding="utf-8")
            with self.assertRaises(core.GuardError):
                patch_check.patch_check(target, baseline)

    def test_patch_check_directory_manifest_and_leak_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v1 = root / "build-v1"
            (v1 / "data").mkdir(parents=True)
            (v1 / "Game.exe").write_bytes(b"MZ-v1")
            (v1 / "data" / "world.bin").write_bytes(b"world-v1")

            # Identical -> NO_CHANGES
            v1_copy = root / "build-v1-copy"
            (v1_copy / "data").mkdir(parents=True)
            (v1_copy / "Game.exe").write_bytes(b"MZ-v1")
            (v1_copy / "data" / "world.bin").write_bytes(b"world-v1")
            same = patch_check.patch_check(v1_copy, v1)
            self.assertEqual(same["status"], "NO_CHANGES")
            self.assertFalse(same["patch_detected"])
            self.assertFalse(same["re_seal_required"])
            self.assertEqual(same["blocking"], 0)

            # Dirty patch (1 modified + 1 added + leaked .pdb + .env + high-entropy) -> BLOCKED (CLI rc=2)
            v2_dirty = root / "build-v2-dirty"
            (v2_dirty / "data").mkdir(parents=True)
            (v2_dirty / "Game.exe").write_bytes(b"MZ-v2-patched")
            (v2_dirty / "data" / "world.bin").write_bytes(b"world-v1")
            (v2_dirty / "data" / "dlc.bin").write_bytes(b"dlc-v2")
            (v2_dirty / "Game.pdb").write_bytes(b"PDB")
            (v2_dirty / ".env").write_text("SECRET=demo\n", encoding="utf-8")
            (v2_dirty / "data" / "cfg.json").write_text('{"k":"Q7x9Lm2Kp4Rz8Vn1Ty6Wb3Hc5Df0Jg!"}', encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["patch-check", str(v2_dirty), "--baseline", str(v1), "--json"])
            self.assertEqual(rc, 2)
            env = json.loads(buf.getvalue())
            self.assertEqual(env["status"], "BLOCKED")
            res = env["result"]
            self.assertTrue(res["patch_detected"])
            self.assertTrue(res["re_seal_required"])
            self.assertGreaterEqual(res["blocking"], 3)
            kinds = {item["kind"] for item in res["patch_leaks"]}
            self.assertIn("debug_symbol", kinds)
            self.assertIn("dotenv", kinds)
            self.assertIn("high_entropy_literal", kinds)

            # Clean patch against manifest baseline -> PATCH_DETECTED, blocking=0 (CLI rc=0)
            man_path = root / "v1-manifest.json"
            integrity.create(v1, "v1.0.0", man_path)
            v2_clean = root / "build-v2-clean"
            (v2_clean / "data").mkdir(parents=True)
            (v2_clean / "Game.exe").write_bytes(b"MZ-v2-patched")
            (v2_clean / "data" / "world.bin").write_bytes(b"world-v1")
            (v2_clean / "data" / "dlc.bin").write_bytes(b"dlc-v2")

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = cli.main(["patch-check", str(v2_clean), "--baseline", str(man_path), "--json"])
            self.assertEqual(rc2, 0)
            env2 = json.loads(buf2.getvalue())
            self.assertEqual(env2["status"], "PATCH_DETECTED")
            self.assertEqual(env2["result"]["baseline_kind"], "manifest")
            self.assertTrue(env2["result"]["patch_detected"])
            self.assertTrue(env2["result"]["re_seal_required"])
            self.assertEqual(env2["result"]["blocking"], 0)
            self.assertEqual(env2["result"]["added_count"], 1)
            self.assertEqual(env2["result"]["modified_count"], 1)

    def test_auto_profile_update_channel_recognition(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_dir = root / "SinglePlayerHotUpdate"
            (proj_dir / "Assets" / "Scripts").mkdir(parents=True)
            (proj_dir / "ProjectSettings").mkdir(parents=True)
            (proj_dir / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            (proj_dir / "Assets" / "version.manifest").write_text('{"version":"1.0.2"}', encoding="utf-8")
            (proj_dir / "Assets" / "Scripts" / "Updater.cs").write_text(
                'public class Updater { PatchDownloader p; void Run() { Addressables.CheckForCatalogUpdates(); } }\n',
                encoding="utf-8",
            )
            proj = core.detect_project(proj_dir)
            rep = core.audit(proj)
            self.assertTrue(rep["update_channel_detected"])
            self.assertEqual(rep["update_channel_kind"], "third_party_hot_update")
            self.assertIn("Ed25519", rep["update_channel_guidance"])
            self.assertIn("HTTPS", rep["update_channel_guidance"])
            self.assertTrue(any(f["id"] == "UPDATE_CHANNEL_SECURITY_REVIEW" for f in rep["findings"]))

            steam_dir = root / "SinglePlayerSteam"
            (steam_dir / "Assets" / "Scripts").mkdir(parents=True)
            (steam_dir / "ProjectSettings").mkdir(parents=True)
            (steam_dir / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            (steam_dir / "Assets" / "Scripts" / "SteamUp.cs").write_text("public class SteamUp { bool SteamAutoUpdate = true; }\n", encoding="utf-8")
            p_steam = core.detect_project(steam_dir)
            rep_steam = core.audit(p_steam)
            self.assertEqual(rep_steam["deployment_profile"], "offline")
            self.assertTrue(rep_steam["update_channel_detected"])
            self.assertEqual(rep_steam["update_channel_kind"], "platform_steam")


if __name__ == "__main__":
    unittest.main()
