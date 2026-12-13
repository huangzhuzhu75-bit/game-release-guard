"""Unit tests for v0.8.8 Demo-scope & unreleased-content allowlist guard."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from steam_release_guard import cli, demo_check


def _run_cli(argv: list[str]) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(argv + ["--json"])
    return code, json.loads(buf.getvalue())


class DemoCheckTests(unittest.TestCase):
    def test_init_clean_unexpected_globs_missing_and_strict_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo = root / "DemoBuild"
            (demo / "Data" / "Audio").mkdir(parents=True)
            (demo / "Config").mkdir(parents=True)
            (demo / "Game.exe").write_bytes(b"MZ-DEMO-BIN")
            (demo / "Data" / "Level01_Tutorial.unity").write_bytes(b"scene-01")
            (demo / "Data" / "Audio" / "bgm.ogg").write_bytes(b"ogg-data")
            (demo / "Config" / "user.ini").write_bytes(b"volume=0.8\n")

            # Allowlist cannot be written inside the Demo build directory
            bad_code, bad_out = _run_cli(["demo-check", "--init-allowlist", str(demo / "allow.json"), "--build", str(demo)])
            self.assertEqual(bad_code, 1)
            self.assertEqual(bad_out["status"], "ERROR")

            allow_path = root / "demo-allowlist.json"
            init_code, init_out = _run_cli(["demo-check", "--init-allowlist", str(allow_path), "--build", str(demo)])
            self.assertEqual(init_code, 0, init_out)
            self.assertEqual(init_out["status"], "INITIALIZED")
            self.assertEqual(init_out["result"]["file_count"], 4)
            self.assertEqual(init_out["result"]["allowlist"]["mode"], "demo-scope")

            # 1. Clean Demo -> exit 0, CLEAN
            code, out = _run_cli(["demo-check", "--build", str(demo), "--allowlist", str(allow_path)])
            self.assertEqual(code, 0, out)
            self.assertEqual(out["status"], "CLEAN")
            self.assertEqual(out["result"]["unexpected_count"], 0)
            self.assertEqual(out["result"]["blocking"], 0)

            # 2. Unexpected full-game scene & cutscene -> exit 2, BLOCKED
            leak1 = demo / "Data" / "Level05_FinalBoss.unity"
            leak2 = demo / "EndingCutscene.mp4"
            leak1.write_bytes(b"secret-boss")
            leak2.write_bytes(b"secret-ending")
            code, out = _run_cli(["demo-check", "--build", str(demo), "--allowlist", str(allow_path)])
            self.assertEqual(code, 2, out)
            self.assertEqual(out["status"], "BLOCKED")
            self.assertEqual(out["result"]["unexpected_count"], 2)
            self.assertEqual(out["result"]["findings"][0]["id"], "DEMO_SCOPE_UNEXPECTED_FILE")
            leak1.unlink()
            leak2.unlink()

            # 3. Glob pattern allowlist PASS
            manifest = json.loads(allow_path.read_text(encoding="utf-8"))
            glob_allow = root / "glob-allowlist.json"
            glob_allow.write_text(json.dumps({
                "schema": 1,
                "version": manifest["version"],
                "mode": "demo-scope",
                "file_count": 2,
                "allowed_paths": ["Data/Level01_Tutorial.unity", "Game.exe"],
                "allowed_globs": ["Data/Audio/**/*.ogg", "Config/*.ini"],
                "mutable_paths": [],
                "sha256": {
                    "Data/Level01_Tutorial.unity": manifest["sha256"]["Data/Level01_Tutorial.unity"],
                    "Game.exe": manifest["sha256"]["Game.exe"],
                },
            }), encoding="utf-8")
            (demo / "Data" / "Audio" / "Chapter1").mkdir(parents=True)
            (demo / "Data" / "Audio" / "Chapter1" / "intro.ogg").write_bytes(b"intro")
            code, out = _run_cli(["demo-check", "--build", str(demo), "--allowlist", str(glob_allow)])
            self.assertEqual(code, 0, out)
            self.assertEqual(out["status"], "CLEAN")
            (demo / "Data" / "Audio" / "Chapter1" / "intro.ogg").unlink()
            (demo / "Data" / "Audio" / "Chapter1").rmdir()

            # 4. --strict-hash with mutable_paths
            strict_allow = root / "strict-allowlist.json"
            manifest["mutable_paths"] = ["Config/user.ini"]
            strict_allow.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            (demo / "Config" / "user.ini").write_bytes(b"volume=0.3\n")

            code, out = _run_cli(["demo-check", "--build", str(demo), "--allowlist", str(strict_allow), "--strict-hash"])
            self.assertEqual(code, 0, out)
            self.assertEqual(out["status"], "CLEAN")
            self.assertEqual(out["result"]["unchecked_mutable_paths"], ["Config/user.ini"])

            # Non-mutable tamper under --strict-hash -> exit 2, DEMO_SCOPE_HASH_MISMATCH
            (demo / "Game.exe").write_bytes(b"MZ-TAMPERED")
            code, out = _run_cli(["demo-check", "--build", str(demo), "--allowlist", str(strict_allow), "--strict-hash"])
            self.assertEqual(code, 2, out)
            self.assertEqual(out["status"], "BLOCKED")
            self.assertEqual(out["result"]["hash_mismatch_count"], 1)
            self.assertEqual(out["result"]["findings"][0]["id"], "DEMO_SCOPE_HASH_MISMATCH")

            # 5. Missing required Demo file -> exit 0, WARN, DEMO_SCOPE_MISSING_FILE
            (demo / "Game.exe").write_bytes(b"MZ-DEMO-BIN")
            (demo / "Data" / "Level01_Tutorial.unity").unlink()
            code, out = _run_cli(["demo-check", "--build", str(demo), "--allowlist", str(allow_path)])
            self.assertEqual(code, 0, out)
            self.assertEqual(out["status"], "WARN")
            self.assertEqual(out["result"]["missing_files"], ["Data/Level01_Tutorial.unity"])
            self.assertEqual(out["result"]["findings"][0]["id"], "DEMO_SCOPE_MISSING_FILE")

    def test_duplicate_allowlist_paths_and_keys_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo = root / "DemoBuild"
            demo.mkdir()
            (demo / "Game.exe").write_bytes(b"MZ")
            digest = hashlib.sha256(b"MZ").hexdigest()

            dup_arr = root / "dup-arr.json"
            dup_arr.write_text(json.dumps({
                "schema": 1,
                "version": "0.8.8",
                "mode": "demo-scope",
                "allowed_paths": ["Game.exe", "Game.exe"],
                "allowed_globs": [],
                "mutable_paths": [],
                "sha256": {},
            }), encoding="utf-8")
            code, out = _run_cli(["demo-check", "--build", str(demo), "--allowlist", str(dup_arr)])
            self.assertEqual(code, 1)
            self.assertIn("duplicate", out["error"].lower())

            dup_key = root / "dup-key.json"
            dup_key.write_text(
                '{"schema":1,"version":"0.8.8","mode":"demo-scope","allowed_paths":["Game.exe"],'
                f'"sha256":{{"Game.exe":"{digest}","Game.exe":"{digest}"}}}}',
                encoding="utf-8",
            )
            code, out = _run_cli(["demo-check", "--build", str(demo), "--allowlist", str(dup_key)])
            self.assertEqual(code, 1)
            self.assertIn("duplicate", out["error"].lower())

    def test_locked_unreadable_file_returns_inspection_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo = root / "DemoBuild"
            demo.mkdir()
            (demo / "Game.exe").write_bytes(b"MZ")
            allow_path = root / "demo-allowlist.json"
            demo_check.init_demo_allowlist(demo, allow_path)

            with mock.patch.object(Path, "open", side_effect=PermissionError("private OS handle detail")):
                code, out = _run_cli(["demo-check", "--build", str(demo), "--allowlist", str(allow_path)])
            self.assertEqual(code, 1)
            self.assertIn("Inspection incomplete", out["error"])
            self.assertNotIn("private OS handle detail", out["error"])


if __name__ == "__main__":
    unittest.main()
