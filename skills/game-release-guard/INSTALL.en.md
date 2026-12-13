[简体中文](INSTALL.md) | [English](INSTALL.en.md)

# Game Release Guard: universal setup and use

Download once for Unity, Unreal, Godot, Cocos Creator and GameMaker. One core Skill selects the relevant engine guidance. Python and the local toolkit are not required.

## Give this to your AI

```text
Read README.en.md and skills/game-release-guard/SKILL.md at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

## Download manually

Download the [standalone Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip). Extract and keep the entire `game-release-guard/` folder (17 files): bilingual core [SKILL.md](SKILL.md) / [SKILL.en.md](SKILL.en.md), bilingual five-engine `engines/` guides (`.md` + `.en.md`), bilingual setup/examples, and [LICENSE](LICENSE). Copying only SKILL.md leaves required engine references behind.

Point your assistant at SKILL.md. It identifies the project before reading the relevant engine file. Native Skill clients can use their current project-level installation method; other assistants read the Markdown. If file access is unavailable, provide the core and relevant engine document text. Do not upload game code, assets or secrets just to install it.

## Three modes

- **Develop:** “Use Game Release Guard. Check the engine version at [project path], then develop [feature] using secure practices.”
- **Review:** “Review [project path] read-only. Identify file locations, risks and recommendations in this conversation. Do not edit files, run builds or create reports.”
- **Harden:** “Harden [specific scope] in [project path]. Check existing changes/protection, create a recoverable backup, implement applicable edits and verify them. Explain results here; do not rotate production keys, upload the project or create a report.”

[Five-engine examples](EXAMPLES.en.md). Full guidance is available in both Chinese and English ([SKILL.md](SKILL.md) / [SKILL.en.md](SKILL.en.md) and `engines/*.en.md`), and assistants always reply in your language. Installing a Skill does not encrypt a game. Hardening requires project access and authorization for its scope.

## Update, migrate or remove

The previous name was steam-release-guard. Back up the old Skill and your edits, compare changes, then migrate to `game-release-guard`. Avoid activating both old/new copies in the same client. Preserve existing project instructions and update only your Skill reference; leave global configuration alone.

Update the entire folder, not just the core file. Removal deletes only the Skill and references you added, not game code or backups. Installing/removing the Skill does not apply or roll back protection.

The full repository also provides the zero-Python cross-platform single binary `grg` (`v0.8.8`, featuring one-click `grg setup-ai` to preview and explicitly `--apply` the embedded 9-language Skill plus local offline stdio MCP with automatic `.bak` backups, 100% offline Demo-scope guard `grg demo-check` against unreleased full-game leaks, defaulting to `--profile auto` one-click auto-detection + game patch/hot-update channel recognition with manual `--profile offline` / `--profile online` override, fail-closed `Inspection incomplete` guards for locked or unreadable inputs, 100% offline build patch diff `grg patch-check` with duplicate baseline manifest path rejection, and opt-in `grg update-check`; covering Unity 6, Unreal 5, Godot 4.x, Cocos Creator 3.x/4.x, and GameMaker with the bilingual local Web UI `grg ui` and 15-tool local offline stdio MCP `grg mcp [--lang bilingual|zh|en]` featuring `grg_demo_check`, `grg_patch_check`, a strict 32 KiB serialized JSON-RPC response-line budget, and `grg_read_chunk` strict UTF-8 pagination) plus the compatible Python CLI/GUI and 15-tool local offline stdio MCP (`python -m steam_release_guard mcp [--lang bilingual|zh|en]`, including `grg_demo_check`, `grg_patch_check`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`, and `grg_read_chunk`). Download the full repository only when you need local tools or local offline stdio MCP; Cocos Creator and GameMaker have no local automated encryptor, and the standalone Skill itself never requires Python.

[简体中文](INSTALL.md) | [English](INSTALL.en.md)
