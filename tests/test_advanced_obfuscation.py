"""Adapter contracts on synthetic projects; no claim of engine protection."""
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import test_guard as fixtures
from steam_release_guard import core, project_backup
from steam_release_guard.advanced import obfuscation as ob
from steam_release_guard.advanced.common import private_run, read_json, subprocess_path


class ObfuscationTests(fixtures.GuardTests.__bases__[0]):
    setUp = fixtures.GuardTests.setUp
    put = fixtures.GuardTests.put
    unity = fixtures.GuardTests.unity
    cli = fixtures.GuardTests.cli

    def config(self):
        return {"schema": 1, "engine_version": "6000.6.6f1", "adapter": "obfuz", "tool_version": "4.0.0",
                "assemblies": [{"name": "Game.Core", "include_types": ["Game.Core.Rules"],
                                "exclude_types": ["Game.Core.Save*"], "rename_fields": False}],
                "reference_assemblies": ["Assembly-CSharp"], "strings": False, "control_flow": False}

    def test_plan_is_read_only_excludes_all_until_explicitly_selected(self):
        project = self.unity()
        before = sorted(core.walk_files(project.root))
        planned = ob.ObfuzAdapter().plan(project, self.config())
        self.assertEqual(before, sorted(core.walk_files(project.root)))
        xml = ET.fromstring(next(p.data for p in planned if p.path.endswith("rename.xml")))
        types = xml.find("assembly").findall("type")
        self.assertEqual(types[0].attrib["obName"], "0")
        self.assertEqual(types[1].attrib["name"], "Game.Core.Rules")
        self.assertEqual(types[1].find("field").attrib["obName"], "0")
        self.assertEqual(types[-1].attrib["name"], "Game.Core.Save*")
        self.assertEqual(types[-1].attrib["obName"], "0")

    def test_unknown_version_wildcard_default_and_unverified_passes_rejected(self):
        project = self.unity()
        for change in ({"tool_version": "99"}, {"engine_version": "6000.1.0f1"}, {"strings": True},
                       {"control_flow": True}, {"assemblies": []}, {"typo": True}):
            with self.subTest(change=change), self.assertRaises(core.GuardError):
                ob.validate(project, {**self.config(), **change})
        config = self.config()
        config["assemblies"][0]["include_types"] = ["*"]
        with self.assertRaises(core.GuardError):
            ob.validate(project, config)

    def test_detect_missing_and_exact_version_without_execution(self):
        project = self.unity()
        adapter = ob.ObfuzAdapter()
        self.assertEqual(adapter.detect(project)["status"], "MISSING")
        with self.assertRaisesRegex(core.GuardError, "missing"):
            ob.apply(project, self.config())
        self.assertFalse((project.root / core.STATE).exists())
        package = self.put("Packages/com.code-philosophy.obfuz/package.json",
                           '{"name":"com.code-philosophy.obfuz","version":"4.0.0"}', project.root)
        self.assertTrue(adapter.detect(project)["installed_candidates"][0]["api_supported"])
        package.write_text('{"name":"com.code-philosophy.obfuz","version":"5.0.0"}')
        self.assertFalse(adapter.detect(project)["installed_candidates"][0]["api_supported"])

    def test_advanced_changes_use_full_backup_and_byte_exact_old_rollback(self):
        project = self.unity()
        self.put("Packages/com.code-philosophy.obfuz/package.json", '{"name":"com.code-philosophy.obfuz","version":"4.0.0"}', project.root)
        before = {str(p.relative_to(project.root)): p.read_bytes() for p in core.walk_files(project.root)}
        planned = ob.ObfuzAdapter().plan(project, self.config())
        manifest = ob.apply(project, self.config(), expected_plan=planned)
        journal = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(project_backup.verify(journal["full_backup"]["backup_path"])["status"], "VERIFIED")
        core.rollback(project)
        after = {str(p.relative_to(project.root)): p.read_bytes() for p in core.walk_files(project.root)
                 if not p.is_relative_to(project.root / core.STATE)}
        self.assertEqual(before, after)

    def test_failed_full_backup_and_stale_plan_do_not_mutate_project(self):
        project = self.unity()
        self.put("Packages/com.code-philosophy.obfuz/package.json", '{"name":"com.code-philosophy.obfuz","version":"4.0.0"}', project.root)
        planned = ob.ObfuzAdapter().plan(project, self.config())
        with mock.patch("steam_release_guard.project_backup.create", side_effect=core.GuardError("backup failed")):
            with self.assertRaises(core.GuardError):
                ob.apply(project, self.config(), expected_plan=planned)
        self.assertFalse((project.root / ob.CONFIG).exists())
        self.put(ob.CONFIG, "user change", project.root)
        with self.assertRaises(core.GuardError):
            ob.apply(project, self.config(), expected_plan=planned)
        self.assertEqual((project.root / ob.CONFIG).read_text(), "user change")

    def test_build_refuses_original_project_even_when_explicitly_requested(self):
        with self.assertRaisesRegex(core.GuardError, "backup-restore"):
            ob.build_preview(self.unity(), self.config(), Path("Unity.exe"), self.root / "build", self.root / "logs")

    def test_cli_preview_consent_missing_tool_and_status(self):
        project = self.unity()
        config = self.put("config.json", json.dumps(self.config()))
        self.assertEqual(self.cli("advanced", "unity-plan", project.root, "--config", config, "--json")[0], 0)
        self.assertEqual(self.cli("advanced", "unity-apply", project.root, "--config", config, "--json")[0], 3)
        self.assertEqual(self.cli("advanced", "unity-apply", project.root, "--config", config, "--yes", "--json")[0], 1)
        self.assertFalse((project.root / ob.CONFIG).exists())

    def test_duplicate_json_fields_rejected(self):
        with self.assertRaises(core.GuardError):
            read_json(self.put("config.json", '{"strings":true,"strings":false}'))

    def test_real_subprocess_has_redacted_bounded_log_and_no_shell(self):
        folder = self.root / "private"
        folder.mkdir()
        record = private_run([Path(sys.executable).resolve(strict=True), "-c", "print('EncryptionKey=DO_NOT_LOG');print('done')"], folder)
        self.assertEqual(record["exit_code"], 0)
        self.assertNotIn("DO_NOT_LOG", (folder / "tool.log").read_text())
        self.assertIn("done", (folder / "tool.log").read_text())
        self.assertFalse((folder / "tool-output.private").exists())

    def test_fast_tool_exceeding_log_limit_is_not_success(self):
        folder = self.root / "private"
        folder.mkdir()

        def fast_process(*args, **kwargs):
            # Explicit fake process: exits before the first poll. The retained
            # bytes must be bounded even without the polling loop running.
            kwargs["stdout"].write(b"x" * (16 * 1024 * 1024 + 1))
            return mock.Mock(poll=mock.Mock(return_value=0), returncode=0)

        with mock.patch("steam_release_guard.advanced.common.subprocess.Popen", side_effect=fast_process):
            with self.assertRaisesRegex(core.GuardError, "log limit"):
                private_run([Path(sys.executable).resolve(strict=True)], folder)
        self.assertLessEqual((folder / "tool.log").stat().st_size, 16 * 1024 * 1024)
        self.assertFalse((folder / "tool-output.private").exists())

    def test_untrusted_build_receipt_requires_exact_assembly_and_output_binding(self):
        project, config = self.unity(), self.config()
        output = self.root / "build"
        executable = self.put("Game.exe", b"synthetic receipt subject, not a runnable game", output)
        receipt = {"configuration": "PASS", "artifact": "PASS", "runtime": "NOT_VERIFIED",
                   "engine_version": project.version, "tool_version": "4.0.0",
                   "executable_sha256": core.file_digest(executable),
                   "assemblies": [{"name": "Game.Core", "before_sha256": "a" * 64,
                                   "after_sha256": "b" * 64, "renamed_selected_types": 1}]}

        for index, change in enumerate(({}, {"runtime": "PASS"}, {"executable_sha256": "0" * 64},
                                        {"assemblies": []}, {"assemblies": receipt["assemblies"] * 2})):
            def fake_tool(argv, folder, **kwargs):
                (folder / "obfuscation.json").write_text(json.dumps({**receipt, **change}), encoding="utf-8")
                return {"exit_code": 0}

            with self.subTest(change=change), mock.patch.object(ob, "build_preview", return_value={}), \
                 mock.patch.object(ob.ObfuzAdapter, "plan", return_value=[]), \
                 mock.patch.object(ob, "private_run", side_effect=fake_tool):
                if change:
                    with self.assertRaises(core.GuardError):
                        ob.build(project, config, self.root / "Unity.exe", output, self.root / f"proof{index}")
                else:
                    record = ob.build(project, config, self.root / "Unity.exe", output, self.root / f"proof{index}")
                    self.assertEqual(record["status"], "REVIEW")
                    self.assertEqual(record["artifact"]["runtime"], "NOT_VERIFIED")

    def test_subprocess_path_strips_windows_extended_prefix_for_unity_cli(self):
        self.assertEqual(subprocess_path(r"\\?\D:\Unity\6000.6.6f1\Editor\Unity.exe"), r"D:\Unity\6000.6.6f1\Editor\Unity.exe")
        self.assertEqual(subprocess_path(r"\\?\UNC\server\share\build"), r"\\server\share\build")
        self.assertEqual(subprocess_path(r"D:\plain\path"), r"D:\plain\path")

        project, config = self.unity(), self.config()
        output = self.root / "build_ext"
        executable = self.put("Game.exe", b"synthetic receipt subject", output)
        receipt = {"configuration": "PASS", "artifact": "PASS", "runtime": "NOT_VERIFIED",
                   "engine_version": project.version, "tool_version": "4.0.0",
                   "executable_sha256": core.file_digest(executable),
                   "assemblies": [{"name": "Game.Core", "before_sha256": "a" * 64,
                                   "after_sha256": "b" * 64, "renamed_selected_types": 1}]}
        captured_argv = []

        def fake_tool(argv, folder, **kwargs):
            captured_argv.extend(argv)
            (folder / "obfuscation.json").write_text(json.dumps(receipt), encoding="utf-8")
            return {"exit_code": 0}

        ext_editor = Path(r"\\?\D:\Unity\Unity Hub\6000.6.6f1\Editor\Unity.exe")
        with mock.patch.object(ob, "build_preview", return_value={}), \
             mock.patch.object(ob.ObfuzAdapter, "plan", return_value=[]), \
             mock.patch.object(ob, "private_run", side_effect=fake_tool):
            record = ob.build(project, config, ext_editor, output, self.root / "proof_ext")
        self.assertEqual(record["status"], "REVIEW")
        self.assertTrue(captured_argv)
        for arg in captured_argv:
            self.assertFalse(str(arg).startswith("\\\\?\\"), f"Extended path leaked into Unity argv: {arg}")
        self.assertEqual(captured_argv[0], r"D:\Unity\Unity Hub\6000.6.6f1\Editor\Unity.exe")

    def test_unity_obfuscation_adapter_finally_guards_destroyed_settings(self):
        adapter_path = Path(__file__).resolve().parents[1] / "adapters" / "unity-advanced" / "SteamReleaseGuardObfuscation.cs"
        source = adapter_path.read_text(encoding="utf-8")
        finally_block = source.split("finally", 1)[1]
        write_idx = finally_block.index("File.WriteAllBytes(settingsPath, settingsBytes);")
        guard_idx = finally_block.index("var current = settings ? settings : ObfuzSettings.Instance;")
        overwrite_idx = finally_block.index("EditorJsonUtility.FromJsonOverwrite(saved, current);")
        refresh_idx = finally_block.index("AssetDatabase.Refresh();")
        self.assertLess(write_idx, guard_idx)
        self.assertLess(guard_idx, overwrite_idx)
        self.assertLess(overwrite_idx, refresh_idx)
        self.assertIn("new AggregateException(", source)
        self.assertIn("settings_bytes_restored=", source)
        self.assertIn("ExceptionDispatchInfo.Capture(buildException).Throw();", source)

    def test_unity_obfuscation_adapter_dual_exception_and_restore_five_scenarios(self):
        import subprocess
        csc = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
        if not csc.is_file():
            self.skipTest("Windows .NET csc.exe not available on this platform")
        adapter_path = Path(__file__).resolve().parents[1] / "adapters" / "unity-advanced" / "SteamReleaseGuardObfuscation.cs"
        harness_dir = self.root / "cs_harness"
        harness_dir.mkdir(parents=True, exist_ok=True)

        # Minimal stubs matching Unity 6 / Obfuz 4.0.0 / dnlib APIs used by SteamReleaseGuardObfuscation.cs
        stubs_cs = harness_dir / "Harness.cs"
        stubs_cs.write_text(r'''
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace dnlib.DotNet
{
    public class AssemblyStub { public string Name = "Game.Core"; }
    public class TypeStub { public string FullName; }
    public class ModuleDefMD : IDisposable
    {
        public AssemblyStub Assembly = new AssemblyStub();
        private readonly List<TypeStub> _types;
        private ModuleDefMD(List<TypeStub> types) { _types = types; }
        public static ModuleDefMD Load(string path)
        {
            var lines = File.ReadAllLines(path);
            return new ModuleDefMD(lines.Select(l => new TypeStub { FullName = l.Trim() }).Where(t => t.FullName.Length > 0).ToList());
        }
        public IEnumerable<TypeStub> GetTypes() { return _types; }
        public void Dispose() { }
    }
}

namespace Obfuz.ObfusPasses
{
    public enum ObfuscationPassType { None = 0, SymbolObfus = 1 }
}

namespace Obfuz.Settings
{
    public class BuildPipelineSettings { public bool enable; }
    public class AssemblySettings
    {
        public string[] assembliesToObfuscate;
        public string[] nonObfuscatedButReferencingObfuscatedAssemblies;
        public bool obfuscateObfuzRuntime;
    }
    public class ObfuscationPassSettings
    {
        public Obfuz.ObfusPasses.ObfuscationPassType enabledPasses;
        public string[] ruleFiles;
    }
    public class SymbolObfusSettings
    {
        public bool debug;
        public bool detectReflectionCompatibility;
        public string[] customRenamePolicyTypes;
        public string[] ruleFiles;
        public string symbolMappingFile;
    }
    public class EncryptionVMSettings { public string codeOutputPath; }
    public class ObfuzSettings
    {
        public static ObfuzSettings Instance;
        public bool Destroyed;
        public BuildPipelineSettings buildPipelineSettings = new BuildPipelineSettings();
        public AssemblySettings assemblySettings = new AssemblySettings();
        public ObfuscationPassSettings obfuscationPassSettings = new ObfuscationPassSettings();
        public SymbolObfusSettings symbolObfusSettings = new SymbolObfusSettings();
        public EncryptionVMSettings encryptionVMSettings = new EncryptionVMSettings();
        public static implicit operator bool(ObfuzSettings o) { return o != null && !o.Destroyed; }
    }
}

namespace Obfuz.Unity
{
    public class ObfuscationEndEventArgs
    {
        public bool success;
        public string originalScriptAssembliesPath;
        public string obfuscatedScriptAssembliesPath;
    }
    public static class ObfuscationProcess
    {
        public static event Action<ObfuscationEndEventArgs> OnObfuscationEnd;
        public static void Raise(ObfuscationEndEventArgs args)
        {
            var h = OnObfuscationEnd;
            if (h != null) h(args);
        }
    }
}

namespace UnityEngine
{
    public static class Application { public static string unityVersion = "6000.6.6f1"; }
    public static class Debug
    {
        public static readonly List<string> Logs = new List<string>();
        public static readonly List<string> Errors = new List<string>();
        public static void Log(object msg) { Logs.Add(msg == null ? "" : msg.ToString()); }
        public static void LogError(object msg) { Errors.Add(msg == null ? "" : msg.ToString()); }
    }
    public static class JsonUtility
    {
        public static T FromJson<T>(string json)
        {
            if (typeof(T) == typeof(SteamReleaseGuard.Advanced.ObfuscatedBuild.Configuration))
            {
                object cfg = new SteamReleaseGuard.Advanced.ObfuscatedBuild.Configuration
                {
                    schema = 1,
                    engine_version = "6000.6.6f1",
                    adapter = "obfuz",
                    tool_version = "4.0.0",
                    strings = false,
                    control_flow = false,
                    reference_assemblies = new[] { "Assembly-CSharp" },
                    assemblies = new[] {
                        new SteamReleaseGuard.Advanced.ObfuscatedBuild.AssemblySelection {
                            name = "Game.Core",
                            include_types = new[] { "Game.Core.Rules" },
                            exclude_types = new[] { "Game.Core.Save*" },
                            rename_fields = false
                        }
                    }
                };
                return (T)cfg;
            }
            return default(T);
        }
        public static string ToJson(object obj, bool pretty) { return "{\"ok\":true}"; }
    }
}

namespace UnityEditor
{
    namespace PackageManager
    {
        public class PackageInfo
        {
            public string name;
            public string version;
            public static PackageInfo FindForAssembly(System.Reflection.Assembly a)
            {
                return new PackageInfo { name = "com.code-philosophy.obfuz", version = "4.0.0" };
            }
        }
    }
    namespace Build
    {
        public class BuildFailedException : Exception
        {
            public BuildFailedException(string msg) : base(msg) { }
        }
    }
    public static class EditorJsonUtility
    {
        public static string ToJson(object obj) { return "{\"saved\":true}"; }
        public static void FromJsonOverwrite(string json, object target) { }
    }
    public static class AssetDatabase
    {
        public static Action OnRefresh;
        public static void Refresh() { if (OnRefresh != null) OnRefresh(); }
    }
}

namespace SteamReleaseGuard.Editor
{
    public static class ReleaseBuilder
    {
        public static Action OnBuild;
        public static void BuildWindows() { if (OnBuild != null) OnBuild(); }
    }
}

public static class Program
{
    public static int Main(string[] args)
    {
        var workRoot = args[0];
        var scenario = args[1];
        Directory.SetCurrentDirectory(workRoot);
        Directory.CreateDirectory("ProjectSettings");
        Directory.CreateDirectory("Assets");
        File.WriteAllText("ProjectSettings/SteamReleaseGuardObfuscation.json", "{}");
        File.WriteAllText("ProjectSettings/Obfuz.asset", "original");
        File.WriteAllText("Assets/VM.cs", "// vm");
        var origAsm = Path.Combine(workRoot, "orig_asm");
        var obfAsm = Path.Combine(workRoot, "obf_asm");
        Directory.CreateDirectory(origAsm);
        Directory.CreateDirectory(obfAsm);
        File.WriteAllText(Path.Combine(origAsm, "Game.Core.dll"), "Game.Core.Rules\nGame.Core.SaveData\n");
        File.WriteAllText(Path.Combine(obfAsm, "Game.Core.dll"), "Obf_001\nGame.Core.SaveData\n");

        var settings = new Obfuz.Settings.ObfuzSettings();
        settings.encryptionVMSettings.codeOutputPath = "Assets/VM.cs";
        Obfuz.Settings.ObfuzSettings.Instance = settings;
        UnityEngine.Debug.Logs.Clear();
        UnityEngine.Debug.Errors.Clear();
        UnityEditor.AssetDatabase.OnRefresh = null;

        FileStream lockStream = null;
        string outputExe = null;
        for (int i = 0; i < args.Length - 1; i++)
            if (args[i] == "-srgOutput") outputExe = args[i + 1];

        SteamReleaseGuard.Editor.ReleaseBuilder.OnBuild = () =>
        {
            // Simulate Unity writing temporary mutated settings during build
            File.WriteAllText("ProjectSettings/Obfuz.asset", "temporary");
            if (scenario == "normal")
            {
                File.WriteAllText(outputExe, "MZ");
                Obfuz.Unity.ObfuscationProcess.Raise(new Obfuz.Unity.ObfuscationEndEventArgs
                {
                    success = true,
                    originalScriptAssembliesPath = origAsm,
                    obfuscatedScriptAssembliesPath = obfAsm
                });
                return;
            }
            if (scenario == "build_failure_with_no_live_settings")
            {
                settings.Destroyed = true;
                Obfuz.Settings.ObfuzSettings.Instance = null;
                throw new ApplicationException("synthetic build failure");
            }
            if (scenario == "build_and_refresh_failure")
            {
                UnityEditor.AssetDatabase.OnRefresh = () => { throw new InvalidOperationException("synthetic refresh failure"); };
                throw new ApplicationException("synthetic build failure");
            }
            if (scenario == "build_and_restore_write_failure")
            {
                lockStream = new FileStream("ProjectSettings/Obfuz.asset", FileMode.Open, FileAccess.ReadWrite, FileShare.None);
                throw new ApplicationException("synthetic build failure");
            }
            throw new ApplicationException("synthetic build failure");
        };

        string exType = "ok";
        string exMsg = "";
        var innerTypes = new List<string>();
        try
        {
            SteamReleaseGuard.Advanced.ObfuscatedBuild.BuildWindows();
        }
        catch (AggregateException agg)
        {
            exType = "AggregateException";
            exMsg = agg.Message;
            foreach (var inner in agg.InnerExceptions)
                innerTypes.Add(inner.GetType().Name + ":" + inner.Message);
        }
        catch (Exception ex)
        {
            exType = ex.GetType().Name;
            exMsg = ex.Message;
        }
        finally
        {
            if (lockStream != null) lockStream.Dispose();
        }

        string fileAfter = File.ReadAllText("ProjectSettings/Obfuz.asset");
        Console.WriteLine("EX_TYPE=" + exType);
        Console.WriteLine("EX_MSG=" + exMsg);
        Console.WriteLine("INNER=" + string.Join("|", innerTypes));
        Console.WriteLine("FILE=" + fileAfter);
        Console.WriteLine("LOGS=" + string.Join("|", UnityEngine.Debug.Logs));
        Console.WriteLine("ERRORS=" + string.Join("|", UnityEngine.Debug.Errors));
        return 0;
    }
}
''', encoding="utf-8")

        exe_path = harness_dir / "Harness.exe"
        compile_proc = subprocess.run(
            [
                str(csc), "/nologo", "/target:exe",
                "/define:UNITY_EDITOR;UNITY_6000_0_OR_NEWER",
                f"/out:{exe_path}",
                str(adapter_path), str(stubs_cs),
            ],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(compile_proc.returncode, 0, compile_proc.stdout + compile_proc.stderr)

        def run_case(name: str) -> dict[str, str]:
            wdir = harness_dir / f"case_{name}"
            ev = wdir / "evidence"
            out_exe = wdir / "out" / "Game.exe"
            ev.mkdir(parents=True, exist_ok=True)
            out_exe.parent.mkdir(parents=True, exist_ok=True)
            proc = subprocess.run(
                [str(exe_path), str(wdir), name, "-srgEvidence", str(ev), "-srgOutput", str(out_exe)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            parsed: dict[str, str] = {}
            for line in proc.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    parsed[k] = v
            return parsed

        # 1) Normal exit
        r1 = run_case("normal")
        self.assertEqual(r1["EX_TYPE"], "ok")
        self.assertEqual(r1["FILE"], "original")
        self.assertIn("settings_bytes_restored=true", r1["LOGS"])

        # 2) Build fails + clean restore
        r2 = run_case("build_failure_only")
        self.assertEqual(r2["EX_TYPE"], "ApplicationException")
        self.assertEqual(r2["EX_MSG"], "synthetic build failure")
        self.assertEqual(r2["FILE"], "original")
        self.assertIn("settings_bytes_restored=true", r2["LOGS"])

        # 3) Build fails + null/destroyed live settings object
        r3 = run_case("build_failure_with_no_live_settings")
        self.assertEqual(r3["EX_TYPE"], "ApplicationException")
        self.assertEqual(r3["EX_MSG"], "synthetic build failure")
        self.assertEqual(r3["FILE"], "original")
        self.assertIn("settings_bytes_restored=true", r3["LOGS"])

        # 4) Build fails + AssetDatabase.Refresh fails -> BOTH preserved + settings_bytes_restored=true
        r4 = run_case("build_and_refresh_failure")
        self.assertEqual(r4["EX_TYPE"], "AggregateException")
        self.assertIn("settings_bytes_restored=true", r4["EX_MSG"])
        self.assertIn("ApplicationException:synthetic build failure", r4["INNER"])
        self.assertIn("InvalidOperationException:synthetic refresh failure", r4["INNER"])
        self.assertEqual(r4["FILE"], "original")
        self.assertIn("settings_bytes_restored=true", r4["ERRORS"])

        # 5) Build fails + ProjectSettings/Obfuz.asset write locked -> BOTH preserved + settings_bytes_restored=false
        r5 = run_case("build_and_restore_write_failure")
        self.assertEqual(r5["EX_TYPE"], "AggregateException")
        self.assertIn("settings_bytes_restored=false", r5["EX_MSG"])
        self.assertIn("ApplicationException:synthetic build failure", r5["INNER"])
        self.assertIn("IOException:", r5["INNER"])
        self.assertEqual(r5["FILE"], "temporary")
        self.assertIn("settings_bytes_restored=false", r5["ERRORS"])

        # Release freshly-compiled Harness.exe cleanly even if Windows AV scans it briefly on exit
        import time
        for _ in range(20):
            try:
                if exe_path.exists():
                    exe_path.unlink()
                break
            except PermissionError:
                time.sleep(0.15)
