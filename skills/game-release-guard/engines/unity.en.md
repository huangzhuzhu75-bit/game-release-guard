[简体中文](unity.md) | [English](unity.en.md)

# Unity 6 Security Development & Hardening

Load only for Unity projects; core rules and backup discipline come from `SKILL.en.md`. Read `ProjectSettings/ProjectVersion.txt`, `Packages/packages-lock.json`, `.asmdef`, build scripts, and Build Profiles first. Menus below use Unity 6 (`6000.x`) as baseline; never auto-upgrade or migrate the user's project.

| Area / Technology | Capabilities, Limits & Verification |
| --- | --- |
| IL2CPP | Compiles managed C# assemblies via C++ to AOT native code, raising the bar over raw C# IL. **Not encryption**; native binaries, strings, and assets remain inspectable. Verify real build logs and outputs, not just Editor settings. |
| C# Obfuscation | Renames symbols / transforms control flow to raise reading cost. Must support your exact Unity/IL2CPP version, reflection, serialization, RPCs, and hot-updates. Keep private symbol maps and exclusions; never rename Unity messages, reflection entries, or serialized fields blindly. |
| String Protection | Slows static search but strings recover at runtime. Never hide server secrets here; assess performance and SDK/logging impact. |
| `global-metadata.dat` | Standard IL2CPP runtime metadata; its presence is normal and not a packaging failure. Never delete or rename it. Custom metadata protection depends on exact runtime and stays `NOT_VERIFIED` unless tested on real artifacts. |
| AssetBundles | Asset container/compression format, not secrecy by default. CRC/hashes check integrity/versioning, not tamper-proof origin. |
| Addressables | Manages catalog/dependencies/providers (usually over AssetBundles). Remote URLs, hashed filenames, or catalog hashes are not encryption or access control. |
| Native Plugins | C/C++ DLLs still disassemble and contain strings; check ABI, AOT calls, architectures, and private symbols. |
| Debug Symbols & Stripping | Keep `.pdb`/`.mdb` and `DoNotShip` folders in private archives keyed by build ID; do not discard your only crash symbols. Managed Stripping removes unused code, not obfuscation. |

## Inspection, Hardening & Local Tools

- Check `ProjectSettings/ProjectVersion.txt`, `.asmdef`, build scripts, and Build Profile overrides. For authorized configuration on Unity 6: select IL2CPP under **Edit → Project Settings → Player → Other Settings → Configuration**, disable Development Build under **File → Build Profiles → Windows**, and verify Script Debugging / Profiler flags.
- Inspect `Assets/`, scenes/prefabs, `StreamingAssets`, `Resources`, Addressables, plugins, and `UNITY_EDITOR` / `DEVELOPMENT_BUILD` guards. Disabling Development Build does not automatically remove custom runtime menus or hotkeys.
- Local toolkit (`grg` / `python -m steam_release_guard` + MCP `grg_plan`, `grg_audit`, `grg_unity_inspect`, `grg_security_inspect`, `grg_integrity_verify`, `grg_stage`) provides Unity 6 Windows build entry (`SteamReleaseGuardBuild.cs`), private symbol staging, build inspection, and opt-in allowlisted Obfuz 4.0.0 adaptation (fields preserved; no metadata encryption; string/control-flow protection refused by default). Verified on a real Unity 6 (`6000.6.6f1`) Mono project (`SteamReleaseGuardBuild.cs` 0 errors, fail-closed without IL2CPP/MSVC, Mono `audit` block, `stage`, `integrity` tamper refusal, `rollback`); real IL2CPP `GameAssembly.dll` + Obfuz builds remain `NOT_VERIFIED` on Mono-only hosts.

## Official References

- [Unity 6.0 IL2CPP](https://docs.unity3d.com/6000.0/Documentation/Manual/scripting-backends-il2cpp.html)
- [Unity 6.0 BuildOptions](https://docs.unity3d.com/6000.0/Documentation/ScriptReference/BuildOptions.html)
- [Unity 6.0 AssetBundle Integrity](https://docs.unity3d.com/6000.0/Documentation/Manual/AssetBundles-Integrity.html)
- [Addressables 1.21 Packing & Loading](https://docs.unity3d.com/Packages/com.unity.addressables@1.21/manual/ContentPackingAndLoadingSchema.html)

Verified: 2026-11-27. Always verify exact package versions in `packages-lock.json` before applying versioned references.
