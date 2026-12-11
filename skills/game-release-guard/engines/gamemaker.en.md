[简体中文](gamemaker.md) | [English](gamemaker.en.md)

# GameMaker / GML Security Development & Hardening

Load only for GameMaker projects; core rules and backup discipline come from `SKILL.en.md`. Verified against official monthly manual (2026-11-27; rolling docs, always confirm your exact Runtime).

## Distinguish IDE, Runtime & Target

- When the zero-Python single binary `grg` or local MCP is available, run read-only `grg gamemaker scan <project-or-yyp> [--build <dir>]` (or MCP `grg_gamemaker_scan`) first to parse `.yyp`, audit GML debug hooks and risky `datafiles/` (`Included Files`), and perform bounded read-only IFF `FORM` chunk inspection on packaged `data.win`/`game.unx` (VM vs YYC indicator plus `.pdb`/source leak blocking) without editing the project.
- `MetaData.IDEVersion` in `.yyp` is **not** the Runtime version; record actual Runtime version/channel, target platform, and Output.
- Distinguish legacy GMS2 Runtime from the newer **GMRT**; do not copy legacy serializer fields or compiler toggles across runtimes, and never invent YYC switches where unsupported.

## VM, YYC & Debugging

- VM runs bytecode via the runner; **YYC (YoYo Compiler)** compiles GML through C++ to native code, raising direct analysis cost. **Anti-REA boundary**: VM `data.win` (IFF `FORM`) containers carry full `CODE`/`STRG` bytecode and string tables that automated tools readily decompile back to GML; YYC removes the VM `CODE` payload to raise static analysis cost, but **YYC is still not encryption**: strings, assets, `Included Files`, and client secrets remain inspectable, and `.pdb`/`.map`/`.env`/`.git` leaks must still be stripped.
- Confirm the user's license, target YYC module, and C++ toolchain; if missing, state it plainly without fabricating native outputs.
- Build with Create Executable in Release/YYC mode and verify build logs + artifacts. `code_is_compiled()` returning `true` alone does not prove YYC (JS targets can also return `true`).
- `debug_mode` reflects runtime debugger state and does not physically strip dev/cheat code. Never treat Debug Run as YYC validation.
- Keep server credentials out of GML, extensions, and `Included Files`. Local INI/JSON saves are editable; multiplayer authority must live on a trusted server.

## Assets & Authorized Hardening

1. Verify external backups and existing edits before touching GML, extensions, or `Included Files` (`datafiles/`).
2. Filter platform exports for `Included Files` carefully; remove `.env`, keys, symbols, and raw source leaks while preserving required runtime data and `.yy` metadata.
3. Plain compression/packing/renaming is not secrecy; never invent custom encryptors or rewrite runtime loaders.
4. When IDE/Runtime/licenses are unavailable, complete verified static edits and mark YYC artifacts and runtime behavior `NOT_VERIFIED`.

## Official References

- [Compiling: VM, YYC, JS & Runtime](https://manual.gamemaker.io/monthly/en/Introduction/Compiling.htm)
- [YoYo Compiler: SDKs & Modules](https://manual.gamemaker.io/monthly/en/Settings/YoYo_Compiler.htm)
- [debug_mode](https://manual.gamemaker.io/monthly/en/GameMaker_Language/GML_Reference/Debugging/debug_mode.htm)
- [code_is_compiled](https://manual.gamemaker.io/monthly/en/GameMaker_Language/GML_Reference/Debugging/code_is_compiled.htm)
- [Included Files](https://manual.gamemaker.io/monthly/en/Settings/Included_Files.htm)
