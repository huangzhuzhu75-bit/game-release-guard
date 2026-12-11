[简体中文](cocos-creator.md) | [English](cocos-creator.en.md)

# Cocos Creator 3.x / 4.x Security Development & Hardening

Load only for Cocos Creator projects; core rules and backup discipline come from `SKILL.en.md`. Verified against **3.8 LTS / 4.0 LTS** Native docs (2026-11-27); do not apply 2.x menus or APIs to 3.x/4.x.

## Identification & Read-Only Inspection

- When the zero-Python single binary `grg` or local MCP is available, run read-only `grg cocos scan <project> [--build <dir>]` (or MCP `grg_cocos_scan`, supporting both Cocos Creator's default `<project>/build/<target>` output and separate directories) first to verify `package.json#creator.version`, `cc/env` guards, high-entropy literals, plaintext `http://` hot-update URLs, and packaged `script-backup`/`.map`/inline `sourceMappingURL=data:`/`settings.json` `debug=true`/`.env`/`.pdb`/`.git` leaks without modifying the project or auto-encrypting.
- **Anti-REA exposure focus**: leaked `.map` files, inline `sourceMappingURL=data:`, and `script-backup` directories let automated reverse-engineering tools reconstruct near-lossless TypeScript source trees (verified live on Cocos Creator `3.8.8`: Debug build leaked 13 `.map` files / `26.10 MiB` (`27,368,268 B`) / 895 source records → 0 in Release). Stripping source maps, backups, and semantic debug logs is a zero-bloat, zero-regression defense.
- Resolve Creator version from `package.json#creator.version`, `settings/v2`, or `profiles/v2`; never assume the app's own `package.json` `version` is the Creator version. Distinguish Native (Windows/Android/iOS), Web, and MiniGame targets.
- TypeScript-to-JS transpilation, minification, and MD5 filenames are **not** encryption.
- On 3.8, use `cc/env` (`DEBUG`, `DEV`) and verify actual Release build options to strip debug menus/cheats; hiding UI alone leaves code callable. Check current 4.x module APIs instead of legacy global `cc.*`.
- Never place server keys, permissions, or authoritative economy rules in JS/JSC or native plugins.

## Native Encrypt JS

1. Verify backups, existing edits, build scripts, and approved key ownership first. Enable **Encrypt JS** in Native build config using the owner's approved JS Encryption Key; never rotate, print, or commit keys.
2. Creator 3.8/4.0 generates `.jsc` and places unencrypted originals in `script-backup`, which must **never** ship in release packages. Inspect real build outputs and custom copy scripts.
3. Never delete original project JS/TS or private backups; fix packaging exclusion rules if `script-backup` leaked into the build, and keep required bootstrap JS intact.
4. Zip compression only shrinks size; a `.jsc` extension alone does not prove encryption strength, nor does it encrypt textures, audio, models, or every bundle.
5. **Never apply Native Encrypt JS to Web builds.** Web scripts and memory remain inspectable; focus on moving secrets server-side, stripping source maps/debug flags, and access control.

## Assets, Hot Updates & Verification

- Audit `settings.json`, bundle `config.json`, hot-update manifests, HTTPS origins, rollback policies, and out-of-band signatures (co-hosted MD5 manifests alone do not prove origin).
- Test final artifacts on real target platforms (Windows testing does not replace Android/iOS validation). Without Creator installed, complete verified static/config fixes and mark builds/runtime `NOT_VERIFIED`; never fake `.jsc` outputs.

## Official References

- [3.8: Native Build Options / Encrypt JS](https://docs.cocos.com/creator/3.8/manual/en/editor/publish/native-options.html)
- [4.0: Native Build Options / Encrypt JS](https://docs.cocos.com/creator/4.0/manual/en/editor/publish/native-options.html)
- [3.8: Build Process & Manifests](https://docs.cocos.com/creator/3.8/manual/en/editor/publish/build-guide.html)
- [3.8: Engine Modules / cc/env](https://docs.cocos.com/creator/3.8/manual/en/scripting/modules/engine.html)
- [3.8: Command-Line Publishing](https://docs.cocos.com/creator/3.8/manual/en/editor/publish/publish-in-command-line.html)
