"""Parity tests for cross-platform pure-byte PE Authenticode & Win11 SAC (0x11C7) detection."""
from __future__ import annotations

import contextlib
import ctypes
import io
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path

from steam_release_guard import authenticode, core, engines_scan, mcp_server
from steam_release_guard.cli import main as cli_main
from steam_release_guard.operations import GuardError


def make_synthetic_pe(*, pe64: bool = True, cert_mode: str = "unsigned") -> bytes:
    """Build a purely synthetic PE32 or PE32+ buffer with ZERO real keys or certificates."""
    pe_off = 0x80
    if pe64:
        magic = 0x020B
        opt_size = 240
        num_dir_off = 108
        sec_dir_off = 144  # 112 + 4*8
    else:
        magic = 0x010B
        opt_size = 224
        num_dir_off = 92
        sec_dir_off = 128  # 96 + 4*8

    hdr_end = pe_off + 24 + opt_size
    cert_off = (hdr_end + 7) & ~7
    buf = bytearray(cert_off)

    # DOS header: MZ + e_lfanew
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, pe_off)

    # PE signature + COFF OptionalHeader size
    buf[pe_off : pe_off + 4] = b"PE\x00\x00"
    struct.pack_into("<H", buf, pe_off + 20, opt_size)

    # Optional Header
    opt_off = pe_off + 24
    struct.pack_into("<H", buf, opt_off, magic)
    struct.pack_into("<I", buf, opt_off + num_dir_off, 16)

    if cert_mode == "signed":
        # Purely synthetic WIN_CERTIFICATE (dwLength=32, wRevision=0x0200, wCertificateType=0x0002)
        cert = bytearray(32)
        struct.pack_into("<IHH", cert, 0, len(cert), 0x0200, 0x0002)
        cert[8:] = b"SYNTHETIC-PLACEHOLDER-00"
        struct.pack_into("<II", buf, opt_off + sec_dir_off, cert_off, len(cert))
        buf.extend(cert)
    elif cert_mode == "truncated":
        struct.pack_into("<II", buf, opt_off + sec_dir_off, cert_off, 4096)
        buf.extend(b"\x00" * 16)
    elif cert_mode == "wrong_cert_type":
        cert = bytearray(24)
        struct.pack_into("<IHH", cert, 0, len(cert), 0x0200, 0x0001)
        struct.pack_into("<II", buf, opt_off + sec_dir_off, cert_off, len(cert))
        buf.extend(cert)

    return bytes(buf)


class AuthenticodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = tempfile.TemporaryDirectory(prefix="grg-auth-test-")
        self.root = Path(self.scratch.name)
        self.addCleanup(self.scratch.cleanup)
        self.old_lock = os.environ.get("SRG_LOCK_DIRECTORY")
        os.environ["SRG_LOCK_DIRECTORY"] = str(self.root / "locks")
        self.addCleanup(self._restore_lock_env)

    def _restore_lock_env(self) -> None:
        if self.old_lock is None:
            os.environ.pop("SRG_LOCK_DIRECTORY", None)
        else:
            os.environ["SRG_LOCK_DIRECTORY"] = self.old_lock

    def _make_unity_project(self) -> core.Project:
        proj = self.root / "unity6"
        (proj / "Assets").mkdir(parents=True, exist_ok=True)
        (proj / "ProjectSettings").mkdir(parents=True, exist_ok=True)
        (proj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.6.6f1\n", encoding="utf-8")
        return core.detect_project(proj)

    def _cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_inspect_pe_authenticode_formats_and_edge_cases(self) -> None:
        cases = [
            ("unsigned_pe32.exe", make_synthetic_pe(pe64=False, cert_mode="unsigned"), False, "PE32", "unsigned_no_certificate_table"),
            ("unsigned_pe64.dll", make_synthetic_pe(pe64=True, cert_mode="unsigned"), False, "PE32+", "unsigned_no_certificate_table"),
            ("signed_pe32.exe", make_synthetic_pe(pe64=False, cert_mode="signed"), True, "PE32", "embedded_authenticode_pkcs7_present"),
            ("signed_pe64.dll", make_synthetic_pe(pe64=True, cert_mode="signed"), True, "PE32+", "embedded_authenticode_pkcs7_present"),
            ("truncated.exe", make_synthetic_pe(pe64=True, cert_mode="truncated"), False, "PE32+", "truncated_certificate_table"),
            ("wrong_type.dll", make_synthetic_pe(pe64=True, cert_mode="wrong_cert_type"), False, "PE32+", "invalid_win_certificate"),
            ("not_pe.exe", b"NOT-A-PE-BINARY" + b"A" * 64, False, "", "not_pe_mz"),
        ]
        for name, data, want_signed, want_fmt, want_reason in cases:
            p = self.root / name
            p.write_bytes(data)
            res = authenticode.inspect_pe_authenticode(p, name)
            self.assertEqual((res.signed, res.format, res.reason), (want_signed, want_fmt, want_reason), name)

    def test_uncertain_inputs_are_neither_signed_nor_unsigned(self) -> None:
        empty_cert = bytearray(make_synthetic_pe(cert_mode="signed"))
        struct.pack_into("<I", empty_cert, len(empty_cert) - 32, 8)
        bad_dirs = bytearray(make_synthetic_pe())
        struct.pack_into("<I", bad_dirs, 0x80 + 24 + 108, 17)
        no_dir = bytearray(make_synthetic_pe(pe64=False))
        struct.pack_into("<I", no_dir, 0x80 + 24 + 92, 4)
        cases = [
            ("Game.exe", b"NOT AN EXECUTABLE", "invalid", "file_too_small"),
            ("Text.dll", bytes(80), "invalid", "not_pe_mz"),
            ("Header.exe", make_synthetic_pe()[:100], "unknown", "truncated_pe_header"),
            ("NoDir.dll", no_dir, "unknown", "no_security_directory"),
            ("BadDirs.exe", bad_dirs, "unknown", "invalid_directory_count"),
            ("Short.dll", make_synthetic_pe(cert_mode="truncated"), "unknown", "truncated_certificate_table"),
            ("Wrong.exe", make_synthetic_pe(cert_mode="wrong_cert_type"), "unknown", "invalid_win_certificate"),
            ("Empty.dll", empty_cert, "unknown", "invalid_win_certificate"),
        ]
        for name, data, kind, reason in cases:
            with self.subTest(name=name):
                p = self.root / name
                p.write_bytes(data)
                finding, summary = authenticode.audit_windows_authenticode([(p, name)])
                self.assertEqual(summary["scanned_count"], 1)
                for state in ("signed", "unsigned"):
                    self.assertEqual(summary[state + "_count"], 0)
                    self.assertEqual(summary[state + "_files"], [])
                self.assertEqual(summary[kind + "_count"], 1)
                self.assertEqual(summary[kind + "_files"], [name])
                self.assertEqual(finding["status"], "warn")
                self.assertIn(reason, finding["detail"])
                if kind == "invalid":
                    self.assertNotEqual(finding["id"], authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK)

    def test_mixed_input_preserves_real_unsigned_warning(self) -> None:
        proj = self._make_unity_project()
        build = self.root / "mixed"
        build.mkdir()
        (build / "Game.exe").write_bytes(make_synthetic_pe())
        (build / "Signed.dll").write_bytes(make_synthetic_pe(cert_mode="signed"))
        (build / "Text.dll").write_bytes(b"NOT AN EXECUTABLE")
        (build / "Short.dll").write_bytes(make_synthetic_pe(cert_mode="truncated"))
        report = core.audit(proj, build)
        self.assertEqual(report["authenticode"]["unsigned_files"], ["Game.exe"])
        finding = next(f for f in report["findings"] if f["id"] == authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK)
        self.assertEqual(finding["status"], "warn")
        self.assertIn("0x11C7", finding["detail"])
        self.assertIn("truncated_certificate_table", finding["detail"])
        self.assertIn("file_too_small", finding["detail"])
        result, error = mcp_server.execute_tool("grg_audit", {"project": str(proj.root), "build": str(build)})
        self.assertFalse(error, result)
        self.assertEqual(result["authenticode"]["scanned_count"], 4)
        for state in ("signed", "unsigned", "invalid", "unknown"):
            self.assertEqual(result["authenticode"][state + "_count"], 1)

    def test_audit_cli_fail_on_warnings_and_64_path_cap(self) -> None:
        proj = self._make_unity_project()

        # 1. Unsigned PE32 + PE32+ build
        unsigned_build = self.root / "build_unsigned"
        (unsigned_build / "Game_Data/il2cpp_data/Metadata").mkdir(parents=True)
        (unsigned_build / "Game.exe").write_bytes(make_synthetic_pe(pe64=True, cert_mode="unsigned"))
        (unsigned_build / "GameAssembly.dll").write_bytes(make_synthetic_pe(pe64=False, cert_mode="unsigned"))
        (unsigned_build / "Game_Data/il2cpp_data/Metadata/global-metadata.dat").write_bytes(b"meta")

        rep = core.audit(proj, unsigned_build)
        self.assertEqual(rep["automated_gate"], "no_detected_blocker")
        by_id = {f["id"]: f for f in rep["findings"]}
        self.assertIn(authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK, by_id)
        f_uns = by_id[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]
        self.assertEqual(f_uns["status"], "warn")
        self.assertIn("0x11C7", f_uns["detail"])
        self.assertIn("1 to 2 weeks", f_uns["detail"])

        # CLI default exit 0, --fail-on-warnings exit 2
        code0, out0, _ = self._cli("audit", str(proj.root), "--build", str(unsigned_build), "--report-dir", str(self.root / "rep0"), "--json")
        self.assertEqual(code0, 0, out0)
        code2, out2, _ = self._cli("audit", str(proj.root), "--build", str(unsigned_build), "--report-dir", str(self.root / "rep2"), "--fail-on-warnings", "--json")
        self.assertEqual(code2, 2, out2)
        self.assertEqual(json.loads(out2)["status"], "BLOCKED")

        # 2. Signed synthetic PE build -> pass, 0 warnings, --fail-on-warnings exits 0
        signed_build = self.root / "build_signed"
        (signed_build / "Game_Data/il2cpp_data/Metadata").mkdir(parents=True)
        (signed_build / "Game.exe").write_bytes(make_synthetic_pe(pe64=True, cert_mode="signed"))
        (signed_build / "GameAssembly.dll").write_bytes(make_synthetic_pe(pe64=True, cert_mode="signed"))
        (signed_build / "Game_Data/il2cpp_data/Metadata/global-metadata.dat").write_bytes(b"meta")

        rep_signed = core.audit(proj, signed_build)
        by_id_signed = {f["id"]: f for f in rep_signed["findings"]}
        self.assertEqual(by_id_signed[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]["status"], "pass")
        code_ok, out_ok, _ = self._cli("audit", str(proj.root), "--build", str(signed_build), "--report-dir", str(self.root / "rep_ok"), "--fail-on-warnings", "--json")
        self.assertEqual(code_ok, 0, out_ok)

        # 3. Truncated DataDirectory[4] -> warn
        trunc_build = self.root / "build_trunc"
        trunc_build.mkdir()
        (trunc_build / "Game.exe").write_bytes(make_synthetic_pe(pe64=True, cert_mode="truncated"))
        rep_trunc = core.audit(proj, trunc_build)
        by_id_trunc = {f["id"]: f for f in rep_trunc["findings"]}
        self.assertEqual(by_id_trunc[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]["status"], "warn")

        # 4. Non-PE build (Linux/Web) -> 0 false positives
        non_pe = self.root / "build_non_pe"
        non_pe.mkdir()
        (non_pe / "Game.x86_64").write_bytes(b"\x7fELF")
        (non_pe / "index.html").write_text("<html></html>", encoding="utf-8")
        rep_non_pe = core.audit(proj, non_pe)
        self.assertNotIn(authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK, {f["id"] for f in rep_non_pe["findings"]})

        # 5. 64-path evidence cap
        many_dir = self.root / "many_dlls"
        many_dir.mkdir()
        uns_bytes = make_synthetic_pe(pe64=True, cert_mode="unsigned")
        targets = []
        for i in range(70):
            name = f"plug_{i:03d}.dll"
            fp = many_dir / name
            fp.write_bytes(uns_bytes)
            targets.append((fp, name))
        finding_many, sum_many = authenticode.audit_windows_authenticode(targets)
        self.assertIsNotNone(finding_many)
        self.assertEqual(sum_many["scanned_count"], 70)
        self.assertEqual(sum_many["unsigned_count"], 70)
        self.assertEqual(len(finding_many["evidence"]), authenticode.MAX_AUTHENTICODE_EVIDENCE_PATHS + 1)
        self.assertIn("+6 more unsigned", finding_many["evidence"][-1])

    def test_cocos_gamemaker_godot_and_mcp_parity(self) -> None:
        unsigned_build = self.root / "win_unsigned"
        unsigned_build.mkdir()
        (unsigned_build / "Game.exe").write_bytes(make_synthetic_pe(pe64=True, cert_mode="unsigned"))

        signed_build = self.root / "win_signed"
        signed_build.mkdir()
        (signed_build / "Game.exe").write_bytes(make_synthetic_pe(pe64=True, cert_mode="signed"))

        # Cocos
        cproj = self.root / "cocos"
        (cproj / "assets").mkdir(parents=True)
        (cproj / "package.json").write_text('{"name":"c","creator":{"version":"3.8.5"}}', encoding="utf-8")
        c_uns = engines_scan.scan_cocos(str(cproj), str(unsigned_build))
        c_by = {f["id"]: f for f in c_uns["findings"]}
        self.assertEqual(c_by[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]["status"], "WARN")
        c_sig = engines_scan.scan_cocos(str(cproj), str(signed_build))
        self.assertEqual({f["id"]: f for f in c_sig["findings"]}[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]["status"], "PASS")

        # GameMaker
        gproj = self.root / "gm"
        (gproj / "scripts").mkdir(parents=True)
        (gproj / "Demo.yyp").write_text('{"name":"Demo","MetaData":{"IDEVersion":"2024.11.0",},}', encoding="utf-8")
        gm_uns = engines_scan.scan_gamemaker(str(gproj), str(unsigned_build))
        self.assertEqual({f["id"]: f for f in gm_uns["findings"]}[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]["status"], "WARN")
        gm_sig = engines_scan.scan_gamemaker(str(gproj), str(signed_build))
        self.assertEqual({f["id"]: f for f in gm_sig["findings"]}[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]["status"], "PASS")

        # Godot via MCP grg_godot_scan --build
        gdproj = self.root / "godot"
        gdproj.mkdir()
        (gdproj / "project.godot").write_text("config_version=5\n", encoding="utf-8")
        (gdproj / "main.gd").write_text("extends Node\n", encoding="utf-8")
        gd_uns, is_err = mcp_server.execute_tool("grg_godot_scan", {"project": str(gdproj), "build": str(unsigned_build)})
        self.assertFalse(is_err, gd_uns)
        self.assertEqual({f["id"]: f for f in gd_uns["profile_findings"]}[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]["status"], "warn")
        self.assertEqual(gd_uns["authenticode"]["unsigned_count"], 1)

        gd_sig, is_err2 = mcp_server.execute_tool("grg_godot_scan", {"project": str(gdproj), "build": str(signed_build)})
        self.assertFalse(is_err2, gd_sig)
        self.assertEqual({f["id"]: f for f in gd_sig["profile_findings"]}[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]["status"], "pass")
        self.assertEqual(gd_sig["authenticode"]["signed_count"], 1)

        # Unity via MCP grg_audit
        uproj = self._make_unity_project()
        au_uns, is_err3 = mcp_server.execute_tool("grg_audit", {"project": str(uproj.root), "build": str(unsigned_build)})
        self.assertFalse(is_err3, au_uns)
        self.assertEqual({f["id"]: f for f in au_uns["findings"]}[authenticode.RULE_WIN_UNSIGNED_PE_SAC_RISK]["status"], "warn")
        self.assertEqual(au_uns["authenticode"]["unsigned_count"], 1)

    @unittest.skipUnless(os.name == "nt", "Windows exclusive CreateFile lock test")
    def test_windows_exclusive_lock_returns_inspection_incomplete(self) -> None:
        from ctypes import wintypes

        proj = self._make_unity_project()
        build_dir = self.root / "build_locked"
        build_dir.mkdir()
        locked_exe = build_dir / "Game.exe"
        locked_exe.write_bytes(make_synthetic_pe(pe64=True, cert_mode="signed"))

        k32 = ctypes.WinDLL("kernel32.dll", winmode=0x800, use_last_error=True)
        create_file = k32.CreateFileW
        create_file.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        ]
        create_file.restype = wintypes.HANDLE
        close_handle = k32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL

        GENERIC_READ = 0x80000000
        GENERIC_WRITE = 0x40000000
        OPEN_EXISTING = 3
        FILE_ATTRIBUTE_NORMAL = 0x80
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

        handle = create_file(
            str(locked_exe), GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None
        )
        self.assertNotEqual(handle, INVALID_HANDLE_VALUE)
        try:
            with self.assertRaisesRegex(GuardError, "Inspection incomplete"):
                authenticode.inspect_pe_authenticode(locked_exe, "Game.exe")
            with self.assertRaisesRegex(GuardError, "Inspection incomplete"):
                core.audit(proj, build_dir)
            code, _, err = self._cli("audit", str(proj.root), "--build", str(build_dir), "--report-dir", str(self.root / "rep_lock"))
            self.assertEqual(code, 1)
            self.assertIn("Inspection incomplete", err)
        finally:
            close_handle(handle)


if __name__ == "__main__":
    unittest.main()
