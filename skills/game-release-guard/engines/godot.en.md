[简体中文](godot.md) | [English](godot.en.md)

# Godot 4.x Security Development & Hardening

Load only for Godot projects; core rules and backup discipline come from `SKILL.en.md`. Verified baseline: **Godot 4.5–4.7.2** (always confirm exact 4.x minor version flags).

## Identification & Code Boundaries

- Inspect `project.godot`, `export_presets.cfg`, actual Editor/export-template versions, and `.csproj` / `.gdextension` files. `config_version=5` is the file format, not Godot 5.
- GDScript export modes (Text, Binary tokens, Compressed binary tokens) are **not** native machine code or encryption.
- C# assemblies and GDExtension native libraries remain inspectable and often live outside the PCK. Do not hide secrets in C# / C++ or delete required runtime libraries.
- `OS.is_debug_build()` checks runtime mode; it does not physically strip debug code from exported artifacts. Server authority still applies for multiplayer logic.

## PCK AES-256 Prerequisites & Execution

1. Confirm export presets, existing protections, key ownership, and external backups first.
2. **PCK AES-256 requires compiling matching Export Templates with the exact same `SCRIPT_AES256_ENCRYPTION_KEY`.** Official prebuilt templates cannot decrypt encrypted PCKs. Without matching templates, fail closed; never leave broken encryption config or claim encryption succeeded.
3. Never commit, log, or echo keys; never auto-generate/rotate production keys or modify Godot core.
4. Configure include/exclude filters carefully (empty include encrypts nothing); loose files outside the PCK are not encrypted. Client-embedded decryption keys remain recoverable at runtime; PCK encryption does not replace origin signing or server validation.
5. **Anti-REA & embedded `GDPC` tail boundary**: automated static analyzers locate standalone PCK v1–v4 and executable-embedded **`GDPC` tails** (trailing 12 bytes: 8-byte size + `GDPC` magic) in $O(1)$ time to enumerate all `res://` paths and scripts. Enabling `PACK_DIR_ENCRYPTED` (AES-256 directory encryption) stops plain static enumeration at the directory header, whereas appending decoy data to an embedded-PCK executable or injecting fake PE sections breaks the `GDPC` tail offset and code signatures. Combine with zero-bloat semantic hygiene (strip debug logs, high-entropy tokens, and private `.gd.map` files).

## Local Protection Toolchain (Godot 4.6.3 / 4.7.2)

1. **Zero-Python Single Binary (`grg`, pure Go stdlib, zero external DLLs)**:
   - `grg godot scan` & MCP `grg_godot_scan`: read-only GDScript scan + auto-extracted dictionary-key whitelist.
   - `grg godot plan` / `grg godot build`: isolated-copy Windows PCK v3/v4 export requiring an external versioned Ed25519 signing key (`GRG_RELEASE_SIGNING_SEED_HEX` / `GRG_RELEASE_SIGNING_KEY_VERSION`), probe verification, and optional `--gdmaim-archive` **GDMaim 0.4.0** GDScript symbol obfuscation (pinned archive/DLL hashes, whitelist preservation, private `.gd.map` separation).
   - `grg godot pck-inspect`: cross-platform PCK v3/v4 inspection.
   - `grg godot verify`: offline case-sensitive verification of Ed25519 signature, signer version, manifest, and every file/subdirectory against an **external trusted public key** (rejects in-package or beside-package public keys; for a long-term cross-build trusted key file, retain only `public_key_hex` and `signer_version`).
   - `grg godot launch`: zero-DLL handle-locked verify-then-launch (`FILE_SHARE_READ` on Windows, `O_NOFOLLOW` on Unix) re-checking exact file and subdirectory inventory before gate/spawn and after exit. **Residual risk**: handle locks stop editing/deleting/renaming signed manifest files while running, but cannot block creating new files in a user-writable directory; install production releases to a non-user-writable directory (e.g., `Program Files` / SteamApps).
2. **Compatible Python M1–M3 Pipeline (`python -m steam_release_guard.protection.godot`)**:
   - Retains custom 3D AES-256 export-template compilation (`--enable-3d`) and the legacy 57 KB C Win64 launcher (`native/grg_godot_launcher.c`).
- **Limits**: Cold-cache first-launch performance remains `NOT_VERIFIED`; missing toolchains/templates/keys fail closed.

## Official References

- [4.5: Compiling with script encryption key](https://docs.godotengine.org/en/4.5/engine_details/development/compiling/compiling_with_script_encryption_key.html)
- [4.5: EditorExportPreset](https://docs.godotengine.org/en/4.5/classes/class_editorexportpreset.html)
- [4.5: Exporting PCKs](https://docs.godotengine.org/en/4.5/tutorials/export/exporting_pcks.html)
- [4.5: OS](https://docs.godotengine.org/en/4.5/classes/class_os.html) · [Exporting projects](https://docs.godotengine.org/en/4.5/tutorials/export/exporting_projects.html)
