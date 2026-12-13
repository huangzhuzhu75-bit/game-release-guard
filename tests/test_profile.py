"""Unit tests for DeploymentProfile (one-click auto-detect default + offline/online manual override)."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from steam_release_guard import cli, core, engines_scan, profile
from steam_release_guard.operations import GuardError


class DeploymentProfileTests(unittest.TestCase):
    def test_unreadable_profile_input_requires_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "client.json"
            config.write_text('{"service":"http://api.match.example.invalid/demo"}', encoding="utf-8")
            scans = (profile.detect_multiplayer_signals, profile.detect_update_channel_signals)
            with mock.patch.object(Path, "open", side_effect=PermissionError("private OS detail")):
                for scan in scans:
                    with self.subTest(scan=scan.__name__):
                        with self.assertRaises(GuardError) as caught:
                            scan(root, [root])
                        self.assertNotIn("private OS detail", str(caught.exception))
                with self.assertRaises(GuardError):
                    profile.scan_profile_findings("online", root, [], root)
            self.assertTrue(profile.detect_multiplayer_signals(root, [root]))

    def test_parser_aliases_and_invalid_rejection(self):
        for val in ("", None, "auto", "AUTO", "detect", "auto-detect"):
            self.assertEqual(profile.parse_deployment_profile(val), profile.DeploymentProfile.AUTO)
        for val in ("offline", "OFFLINE", "singleplayer", "single-player", "local"):
            self.assertEqual(profile.parse_deployment_profile(val), profile.DeploymentProfile.OFFLINE)
        for val in ("online", "ONLINE", "multiplayer", "server"):
            self.assertEqual(profile.parse_deployment_profile(val), profile.DeploymentProfile.ONLINE)
        for bad in ("hybrid", "cloud", "lan-only"):
            with self.assertRaises(GuardError):
                profile.parse_deployment_profile(bad)
        with self.assertRaises(GuardError):
            profile.resolve_profile_flag("offline", "online")
        with self.assertRaises(GuardError):
            profile.resolve_profile_flag("auto", "online")

    def test_offline_guidance_has_no_server_advice(self):
        off_g = profile.profile_guidance(profile.DeploymentProfile.OFFLINE)
        self.assertEqual(off_g["mode"], "offline")
        self.assertNotIn("on the server", off_g["summary"].lower())
        on_g = profile.profile_guidance(profile.DeploymentProfile.ONLINE)
        self.assertEqual(on_g["mode"], "online")
        self.assertTrue(any("Client vs Server Boundary" in item for item in on_g["checklist"]))

    def test_auto_detect_offline_with_benign_url_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_dir = root / "SinglePlayerClean"
            (proj_dir / "Assets" / "Scripts").mkdir(parents=True)
            (proj_dir / "ProjectSettings").mkdir(parents=True)
            (proj_dir / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            (proj_dir / "Assets" / "Scripts" / "Credits.cs").write_text(
                "\n".join([
                    "// http://www.w3.org/2001/XMLSchema http://schemas.microsoft.com/developer/msbuild/2003",
                    "// https://github.com/example/game https://docs.unity3d.com/Manual/ https://godotengine.org/",
                    "// https://cocos.com/ http://www.apache.org/licenses/LICENSE-2.0 https://opensource.org/licenses/MIT",
                    'const string DevUrl = "http://localhost:9000/test";',
                    "public class Credits { public int Score = 42; }",
                ]) + "\n",
                encoding="utf-8",
            )
            proj = core.detect_project(proj_dir)
            rep = core.audit(proj)
            self.assertEqual(rep["requested_profile"], "auto")
            self.assertEqual(rep["deployment_profile"], "offline")
            self.assertEqual(rep["profile_source"], "auto")
            self.assertEqual(rep["profile_detected_signals"], [])
            self.assertEqual(rep["automated_gate"], "no_detected_blocker")

    def test_audit_auto_online_and_manual_overrides_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_dir = root / "UnityProj"
            (proj_dir / "Assets" / "Scripts").mkdir(parents=True)
            (proj_dir / "ProjectSettings").mkdir(parents=True)
            (proj_dir / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            (proj_dir / "Assets" / "Scripts" / "Client.cs").write_text(
                "\n".join([
                    "using Photon.Pun;",
                    'const string DevUrl = "http://localhost:9000/test";',
                    'const string ProdUrl = "http://api.game-example.invalid/login";',
                    'const string service_role_key = "grg_test_synthetic_service_key";',
                    "const bool InsecureSkipVerify = true;",
                ]) + "\n",
                encoding="utf-8",
            )
            build_dir = root / "UnityBuild"
            (build_dir / "Game_Data" / "il2cpp_data" / "Metadata").mkdir(parents=True)
            (build_dir / "Game.exe").write_bytes(b"MZ")
            (build_dir / "GameAssembly.dll").write_bytes(b"MZ")
            (build_dir / "Game_Data" / "il2cpp_data" / "Metadata" / "global-metadata.dat").write_bytes(b"META")

            proj = core.detect_project(proj_dir)
            auto_rep = core.audit(proj, build_dir)
            self.assertEqual(auto_rep["requested_profile"], "auto")
            self.assertEqual(auto_rep["deployment_profile"], "online")
            self.assertEqual(auto_rep["profile_source"], "auto")
            self.assertTrue(any("Photon" in s for s in auto_rep["profile_detected_signals"]))
            self.assertTrue(any("http://api.game-example.invalid" in s for s in auto_rep["profile_detected_signals"]))
            self.assertEqual(auto_rep["automated_gate"], "failed")
            self.assertEqual(auto_rep["release_status"], "BLOCKED")

            off_rep = core.audit(proj, build_dir, profile="offline")
            self.assertEqual(off_rep["requested_profile"], "offline")
            self.assertEqual(off_rep["deployment_profile"], "offline")
            self.assertEqual(off_rep["profile_source"], "manual")
            self.assertEqual(off_rep["automated_gate"], "no_detected_blocker")
            off_ids = {f["id"]: f["status"] for f in off_rep["findings"]}
            self.assertEqual(off_ids.get("OFFLINE_LEFTOVER_DEV_ENDPOINT"), "review")
            self.assertNotIn("ONLINE_CLEARTEXT_ENDPOINT", off_ids)
            self.assertNotIn("ONLINE_INSECURE_TLS", off_ids)
            self.assertNotIn("ONLINE_CLIENT_AUTHORITY_RISK", off_ids)

            on_rep = core.audit(proj, build_dir, profile="online")
            self.assertEqual(on_rep["requested_profile"], "online")
            self.assertEqual(on_rep["deployment_profile"], "online")
            self.assertEqual(on_rep["profile_source"], "manual")
            self.assertEqual(on_rep["automated_gate"], "failed")
            self.assertEqual(on_rep["release_status"], "BLOCKED")
            on_ids = {f["id"]: f["status"] for f in on_rep["findings"]}
            self.assertEqual(on_ids.get("ONLINE_CLEARTEXT_ENDPOINT"), "fail")
            self.assertEqual(on_ids.get("ONLINE_INSECURE_TLS"), "fail")
            self.assertEqual(on_ids.get("ONLINE_CLIENT_AUTHORITY_RISK"), "review")
            self.assertNotIn("OFFLINE_LEFTOVER_DEV_ENDPOINT", on_ids)

    def test_cli_plan_and_audit_profile_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj_dir = root / "UnityCLI"
            (proj_dir / "Assets").mkdir(parents=True)
            (proj_dir / "ProjectSettings").mkdir(parents=True)
            (proj_dir / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
            (proj_dir / "Assets" / "Net.cs").write_text('const string U = "http://match.online-game.test/join";\n', encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["plan", str(proj_dir), "--json"])
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertEqual(out["result"]["requested_profile"], "auto")
            self.assertEqual(out["result"]["deployment_profile"], "online")
            self.assertEqual(out["result"]["profile_source"], "auto")

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = cli.main(["audit", str(proj_dir), "--report-dir", str(root / "rep"), "--json"])
            self.assertEqual(rc2, 2)
            out2 = json.loads(buf2.getvalue())
            self.assertEqual(out2["status"], "BLOCKED")
            self.assertEqual(out2["result"]["report"]["deployment_profile"], "online")
            self.assertEqual(out2["result"]["report"]["profile_source"], "auto")

    def test_cocos_and_gamemaker_profile_scans(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cproj = root / "cocos_p"
            (cproj / "assets").mkdir(parents=True)
            (cproj / "package.json").write_text('{"name":"demo","creator":{"version":"3.8.8"}}', encoding="utf-8")
            (cproj / "assets" / "net.ts").write_text("const api = 'http://lobby.demo-net.test/v1';\n", encoding="utf-8")
            c_auto = engines_scan.scan_cocos(str(cproj))
            self.assertEqual(c_auto["deployment_profile"], "online")
            self.assertEqual(c_auto["profile_source"], "auto")
            self.assertEqual(c_auto["status"], "BLOCKED")
            c_off = engines_scan.scan_cocos(str(cproj), profile="offline")
            self.assertEqual(c_off["deployment_profile"], "offline")
            self.assertEqual(c_off["profile_source"], "manual")
            self.assertEqual(c_off["status"], "SCANNED")

            gproj = root / "gm_p"
            (gproj / "scripts").mkdir(parents=True)
            (gproj / "Demo.yyp").write_text('{"name":"Demo","MetaData":{"IDEVersion":"2024.14.4.222",},}', encoding="utf-8")
            (gproj / "scripts" / "net.gml").write_text('var u = "http://match.demo-net.test/v1";\n', encoding="utf-8")
            g_auto = engines_scan.scan_gamemaker(str(gproj))
            self.assertEqual(g_auto["deployment_profile"], "online")
            self.assertEqual(g_auto["profile_source"], "auto")
            self.assertEqual(g_auto["status"], "BLOCKED")
            g_off = engines_scan.scan_gamemaker(str(gproj), profile="offline")
            self.assertEqual(g_off["deployment_profile"], "offline")
            self.assertEqual(g_off["profile_source"], "manual")
            self.assertEqual(g_off["status"], "SCANNED")


if __name__ == "__main__":
    unittest.main()
