[简体中文](unreal.md) | [English](unreal.en.md)

# Unreal Engine 5 Security Development & Hardening

Load only for Unreal projects; core rules and backup discipline come from `SKILL.en.md`. Read `.uproject`, Target/`Build.cs`, platform `Config/` overrides, and `Engine/Build/Build.version` first. Never treat an `EngineAssociation` GUID as a verified version number.

| Area / Technology | Capabilities, Limits & Verification |
| --- | --- |
| Shipping | Release compilation target that strips many dev tools, **not** an anti-reverse-engineering guarantee or custom backdoor remover. Verify Packaging settings, platform INIs, Target rules, UAT logs, and runtime entries. |
| Pak | `.pak` containers are not secret by default. `Encrypt Pak Index` protects the index only, not audio/mesh/texture payloads. Requires an existing valid key and real build evidence. |
| IoStore | `.utoc`/`.ucas` container layout; `bUseIoStore=True` only records config intent. Pak index flags do not prove IoStore encryption; verify actual container flags, signing, and runtime loading. |
| UAsset / Cook | Cooking converts editor data for target platforms; `Encrypt UAsset Files` does not imply all `.ubulk` / IoStore payloads are encrypted. |
| INI Encryption | `Encrypt Pak Ini Files` covers INIs inside Pak only, not loose configs, source folders, logs, or client memory. |
| Pak Signing | Detects tampering and verifies publisher origin (integrity, not secrecy). Keep signing private keys strictly off clients; verify runtime actually rejects bad signatures. |
| Crypto Keys / Full Encryption | Never auto-generate, rotate, or expose `DefaultCrypto.ini` or signing keys. `Encrypt All Asset Files` impacts I/O, patch sizes, and upgrades; measure on real builds. |
| Debug Symbols | Shipping can still emit symbols; disable `IncludeDebugFiles` (exact `UProjectPackagingSettings` property name; do not invent `bIncludeDebugFiles`) in shipping packages while archiving private PDBs externally. |
| **Anti-REA Exposure (Reflection / Symbols / Pak)** | UHT/UObject reflection names (`UCLASS`/`UFUNCTION`/`UPROPERTY`), Blueprint asset names, leaked `.pdb`/`.dSYM`, and unencrypted Pak indexes are primary entry points for automated reverse engineering. Never inject fake PE sections or break binary signatures; prioritize Shipping symbol stripping, removing unnecessary `Exec`/console reflection hooks, scrubbing high-entropy secrets and verbose client logs, and verifying Pak/IoStore encryption and signing on real builds. |

## Inspection, Hardening & Local Tools

- Check **Edit → Project Settings → Packaging** and Encryption/Crypto Keys for the exact UE 5.x minor version. Audit `Config/`, `Source/`, plugins, Target rules, and `WITH_EDITOR` / `UE_BUILD_SHIPPING` guards. Never claim Blueprints were audited unless actually inspected.
- Local toolkit (`grg` / `python -m steam_release_guard` + MCP `grg_plan`, `grg_audit`, `grg_unreal_plan`, `grg_security_inspect`, `grg_stage`) supports schema-2 explicit `pak-only` or `pak+iostore` container policies, key preservation, and rollback. `iostore-only` is currently refused on the Windows/UAT profile; UE 5.6 IoStoreUtilities uses `UnrealPak.exe IoStore` separately from Pak. Missing engine/tool evidence stays `NOT_VERIFIED`.

## Official References

- [UE 5.6 Packaging](https://dev.epicgames.com/documentation/en-us/unreal-engine/packaging-your-project?application_version=5.6)
- [UE Encryption & Packaging Settings](https://dev.epicgames.com/documentation/en-us/unreal-engine/project-section-of-the-unreal-engine-project-settings)
- [UProjectPackagingSettings API](https://dev.epicgames.com/documentation/unreal-engine/API/Developer/DeveloperToolSettings/UProjectPackagingSettings)
- [Crypto Keys API](https://dev.epicgames.com/documentation/unreal-engine/API/Plugins/CryptoKeys/UCryptoKeysSettings)
- [Project Launcher](https://dev.epicgames.com/documentation/en-us/unreal-engine/using-the-project-launcher-in-unreal-engine)

Verified: 2026-11-27. Always switch Epic docs to the project's exact UE 5.x version.
