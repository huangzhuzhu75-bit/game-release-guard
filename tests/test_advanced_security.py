import json
import unittest

import test_guard as fixtures
from steam_release_guard import core
from steam_release_guard.advanced.security import audit


class SecurityTests(unittest.TestCase):
    setUp = fixtures.GuardTests.setUp
    put = fixtures.GuardTests.put
    unity = fixtures.GuardTests.unity
    unreal = fixtures.GuardTests.unreal
    cli = fixtures.GuardTests.cli

    def test_unity_finds_concrete_locations_without_secret_values_or_writes(self):
        project = self.unity()
        self.put("Assets/Game/Economy.cs", '''string api_key = "private-secret-not-in-output";
coins += clientReward;
PlayerPrefs.SetInt("coins", coins);
isAdmin = true;
[ServerRpc(RequireOwnership = false)]
void RequestTrade() { }
// loot result
var result = Random.Range(0, 100);
void DebugMenu() { }
''', project.root)
        before = {str(p): p.read_bytes() for p in core.walk_files(project.root)}
        report = audit(project)
        ids = {f["id"] for f in report["findings"]}
        self.assertTrue({"HARDCODED_SECRET", "CLIENT_ECONOMY_WRITE", "LOCAL_CRITICAL_SAVE", "CLIENT_PRIVILEGE", "NETWORK_MUTATION", "LOCAL_REWARD_RANDOMNESS", "RELEASE_DEBUG_ENTRY"}.issubset(ids))
        first = report["findings"][0]["evidence"][0]
        self.assertEqual((first["path"], first["line"]), ("Assets/Game/Economy.cs", 1))
        self.assertNotIn("private-secret-not-in-output", json.dumps(report))
        self.assertEqual(before, {str(p): p.read_bytes() for p in core.walk_files(project.root)})

    def test_unreal_authority_and_dev_guards_are_acknowledged_not_proven(self):
        project = self.unreal()
        self.put("Source/Game/Trade.cpp", '''UFUNCTION(Server, Reliable, WithValidation)
void RequestTrade();
if (HasAuthority()) { balance += reward; }
#if !UE_BUILD_SHIPPING
void EnableCheats();
#endif
''', project.root)
        report = audit(project)
        row = next(f for f in report["findings"] if f["id"] == "CLIENT_ECONOMY_WRITE")
        self.assertTrue(row["evidence"][0]["authority_tokens_present_in_file"])
        self.assertTrue(row["evidence"][0]["development_guard_tokens_present_in_file"])
        self.assertEqual(row["status"], "REVIEW")
        self.assertFalse(any(f["status"] == "PASS" for f in report["findings"]))

    def test_clean_empty_and_oversized_source_never_gets_security_pass(self):
        project = self.unity()
        self.put("Assets/Large.cs", b"x" * (2 * 1024 * 1024 + 1), project.root)
        self.put("Library/Ignored.cs", 'api_key="not-scanned"', project.root)
        report = audit(project)
        coverage = next(f for f in report["findings"] if f["id"] == "SCAN_COVERAGE")
        self.assertEqual(coverage["evidence"][0]["path"], "Assets/Large.cs")
        self.assertFalse(any(f["status"] == "PASS" for f in report["findings"]))
        self.assertEqual(report["release_status"], "REQUIRES_MANUAL_REVIEW")

    def test_utf16_and_cli_do_not_generate_report_files(self):
        project = self.unreal()
        self.put("Config/Client.ini", 'client_secret="fixture-value-123456"'.encode("utf-16"), project.root)
        code, text, _ = self.cli("advanced", "security-inspect", project.root, "--json")
        self.assertEqual(code, 0, text)
        self.assertIn("HARDCODED_SECRET", text)
        self.assertNotIn("fixture-value-123456", text)
        self.assertFalse((project.root / core.STATE).exists())

    def test_high_entropy_literal_detection_filters_benign_and_redacts_values(self):
        project = self.unity()
        secret_tok = "grg_test_9xK2mP7qR4tV8wZ1bN5cF3hJ6yL0dS"
        self.put("Assets/Game/Tokens.cs", f'''public class Tokens {{
    public string live = "{secret_tok}";
    public string url = "https://api.example.com/v1/auth/AbC9xYz123456789";
    public string path = "Assets/Textures/Hero_Diffuse_v02.png";
    public string guid = "550e8400-e29b-41d4-a716-446655440000";
    public string ns = "SteamReleaseGuard.Advanced.ObfuscatedBuild";
    public string ui = "Welcome back adventurer 12345!";
}}
''', project.root)
        report = audit(project)
        ent_findings = [f for f in report["findings"] if f["id"] == "HIGH_ENTROPY_LITERAL"]
        self.assertEqual(len(ent_findings), 1)
        ev = ent_findings[0]["evidence"][0]
        self.assertEqual(ev["path"], "Assets/Game/Tokens.cs")
        self.assertEqual(ev["line"], 2)
        self.assertEqual(ev["length"], len(secret_tok))
        self.assertGreaterEqual(ev["entropy"], 4.0)
        self.assertEqual(ent_findings[0]["status"], "REVIEW")
        self.assertNotIn(secret_tok, json.dumps(report))
        self.assertIn("recon_exposure", report)
        self.assertGreaterEqual(report["recon_exposure"]["secret_and_entropy_hits"], 1)

    def test_high_entropy_parity_across_cs_gd_gml_and_extensions(self):
        from steam_release_guard.advanced import security as sec
        project = self.unity()
        synth_high = "grg_sample_9xK2mP7qR4tV8wZ1bN5cF3hJ6yL0dS"
        synth_low = "aaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        self.put("Assets/Scripts/Auth.cs", f'public class Auth {{\n  string a = "{synth_high}";\n  string b = "{synth_low}";\n}}\n', project.root)
        self.put("Assets/Scripts/auth.gd", f'extends Node\nvar a = "{synth_high}"\nvar b = "{synth_low}"\n', project.root)
        self.put("Assets/Scripts/auth.gml", f'// gml sample\nvar a = "{synth_high}";\nvar b = "{synth_low}";\n', project.root)

        report = audit(project)
        self.assertNotIn(synth_high, json.dumps(report))
        locs = sorted(
            (f["evidence"][0]["path"], f["evidence"][0]["line"])
            for f in report["findings"] if f["id"] == "HIGH_ENTROPY_LITERAL"
        )
        self.assertEqual(locs, [
            ("Assets/Scripts/Auth.cs", 2),
            ("Assets/Scripts/auth.gd", 2),
            ("Assets/Scripts/auth.gml", 2),
        ])
        self.assertEqual(report["recon_exposure"]["secret_and_entropy_hits"], 3)
        required_exts = {
            ".cs", ".gd", ".gml", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
            ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".xml", ".env",
            ".py", ".lua", ".cpp", ".h", ".hpp", ".txt", ".gdshader", ".shader",
        }
        self.assertTrue(required_exts.issubset(sec.TEXT))

    def test_unique_risk_file_counting_and_symbol_parity_across_unity_cocos_gamemaker(self):
        from steam_release_guard import engines_scan
        uproj = self.unity()
        cproj = self.root / "cocos_proj"
        (cproj / "assets").mkdir(parents=True)
        (cproj / "package.json").write_text('{"name":"parity","version":"1.0.0","creator":{"version":"3.8.8"}}', encoding="utf-8")
        (cproj / "assets" / "boot.ts").write_text("export const ok = 1;\n", encoding="utf-8")

        gmproj = self.root / "gm_proj"
        (gmproj / "scripts").mkdir(parents=True)
        (gmproj / "Parity.yyp").write_text('{"name":"Parity","MetaData":{"IDEVersion":"2024.11.0",},}', encoding="utf-8")
        (gmproj / "scripts" / "ok.gml").write_text("var a = 1;\n", encoding="utf-8")

        controls = [
            ("pdb", "game.pdb", "PDB", 1, 1),
            ("dsym", "Game.app.dSYM/Contents/Resources/DWARF/Game", "DSYM", 1, 1),
            ("inline_map", "bundle.js", "console.log(1);\n//# sourceMappingURL=data:application/json;base64,e30=\n", 1, 1),
            ("external_map", "bundle.js.map", "{}", 1, 1),
            ("dotenv", ".env", "KEY=123\n", 1, 0),
            ("private_key", "signing.pem", "PEM", 1, 0),
            ("git", ".git/config", "[core]\n", 1, 0),
        ]
        for name, rel, content, want_risk, want_sym in controls:
            bdir = self.root / f"ctrl_{name}"
            target = bdir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            u_rec = core.audit(uproj, build=bdir)["recon_exposure"]
            c_rec = engines_scan.scan_cocos(str(cproj), str(bdir))["recon_exposure"]
            g_rec = engines_scan.scan_gamemaker(str(gmproj), str(bdir))["recon_exposure"]
            for eng, rec in (("unity", u_rec), ("cocos", c_rec), ("gamemaker", g_rec)):
                with self.subTest(engine=eng, control=name):
                    self.assertEqual(rec["hygiene_leaks"], want_risk)
                    self.assertEqual(rec["symbol_and_sourcemap_leaks"], want_sym)

        mixed = self.root / "mixed_6"
        for _, rel, content, _, _ in controls[:6]:
            target = mixed / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        for eng, rec in (
            ("unity", core.audit(uproj, build=mixed)["recon_exposure"]),
            ("cocos", engines_scan.scan_cocos(str(cproj), str(mixed))["recon_exposure"]),
            ("gamemaker", engines_scan.scan_gamemaker(str(gmproj), str(mixed))["recon_exposure"]),
        ):
            with self.subTest(engine=eng, fixture="mixed_6"):
                self.assertEqual(rec["hygiene_leaks"], 6)
                self.assertEqual(rec["symbol_and_sourcemap_leaks"], 4)
