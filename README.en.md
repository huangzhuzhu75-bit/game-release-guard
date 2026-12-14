<div align="center">

**English** · [简体中文](README.zh-CN.md) · [繁體中文](docs/i18n/README.zh-TW.md) · [日本語](docs/i18n/README.ja.md) · [한국어](docs/i18n/README.ko.md) · [Español](docs/i18n/README.es.md) · [Français](docs/i18n/README.fr.md) · [Deutsch](docs/i18n/README.de.md) · [Português (BR)](docs/i18n/README.pt-BR.md) · [Русский](docs/i18n/README.ru.md) · [العربية](docs/i18n/README.ar.md) · [हिन्दी](docs/i18n/README.hi.md)

# Game Release Guard (`grg`)

**Stop 10-second one-click unpacking and reverse engineering before you ship on Steam.**

A 7-8 MB Zero-Python offline CLI, offline Web UI, five-engine AI Skill, and 15-tool local offline stdio MCP for **Unity 6, Unreal 5, Godot 4, Cocos Creator & GameMaker**. **v0.8.8** adds the **Demo-Scope & Unreleased-Content Guard (`grg demo-check` + Web UI + 15th offline MCP tool `grg_demo_check`)** to stop public Demo/Playtest builds from accidentally leaking unreleased full-game scenes, scripts, or asset bundles (deterministic allowlist generation, glob rules, duplicate-path rejection, `--strict-hash` with explicit `unchecked_mutable_paths`, and fail-closed `Inspection incomplete` read checks), and fixes both CI runner issues (`macos-latest` and Windows exclusive kernel-lock tests), on top of strict 32 KiB serialized JSON-RPC MCP response budgeting & UTF-8 boundary paging, **One-Click AI Assistant Setup (`grg setup-ai`)** with 9-language auto-triggering Skill embedded directly inside the binary, **Update & Patch Detection** (opt-in `grg update-check`, 100% offline SHA-256 `grg patch-check`, and hot-update channel recognition), and **One-Click Auto-Detect (`--profile auto`, default)** separating **Single-Player / Offline builds (zero game server required)** from **Multiplayer / With Server builds**, with instant manual override (`--profile offline` / `--profile online`). Zero runtime injection, minimal measured build overhead.

[![Zero-Python Native CLI](https://img.shields.io/badge/CLI-Zero--Python%20Native-16a34a?style=flat-square)](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)
[![Binary Size](https://img.shields.io/badge/Size-7--8%20MB%20Offline-0284c7?style=flat-square)](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)
[![Local Offline stdio MCP](https://img.shields.io/badge/Local%20Offline%20stdio%20MCP-15%20Tools-7c3aed?style=flat-square)](#local-mcp)
[![Release](https://img.shields.io/badge/Version-v0.8.8-f59e0b?style=flat-square)](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)
[![Engines](https://img.shields.io/badge/Engines-Unity%20%7C%20Unreal%20%7C%20Godot%20%7C%20Cocos%20%7C%20GameMaker-334155?style=flat-square)](#why-game-release-guard-in-30-seconds)
[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b?style=flat-square)](LICENSE)

<br />

![Before vs After hardening with Game Release Guard](docs/assets/grg-before-after-split-en.gif)

*Left: default build stripped by one-click unpackers in milliseconds. Right: hardened with `grg` before release.*

</div>

[Why `grg` in 30s](#why-game-release-guard-in-30-seconds) · [One-Click AI Setup](#setup-ai) · [Auto-Detect: Offline vs Online](#deployment-profiles) · [Reverse Engineering Defense](#anti-re) · [Quick start](#quick-start) · [Install the Skill](#ai-skill) · [Local Offline stdio MCP](#local-mcp) · [Capabilities](#advanced) · [Security boundaries](#boundaries) · [Roadmap & Community](#roadmap--community)

---

## Why Game Release Guard in 30 Seconds

Most indie builds ship completely exposed. Anyone with a free unpacker can dump your scripts, source maps, and game assets in seconds.

`grg` runs as a final pre-release gate on your local machine or CI pipeline. It audits leaks, strips exposed debug artifacts, and hardens engine packages without touching your gameplay code.

### Measured Results Across Real Builds

| Engine | Unprotected Build (Measured) | After `grg` Hardening (Measured) | Overhead |
|---|---|---|---|
| **Unity 6** | Stripped clean in **2.83 ms** | One-click unpackers blocked | **`+15.7 KB (+0.17%)`** on `global-metadata.dat` / **`+65 KB (+0.21%)`** on `GameAssembly.dll` |
| **Cocos 3.8.8** | **895** source files recovered in **398.67 ms** | `.map` leaks wiped, automated recovery neutralized | **`0%`** (smaller build) |
| **Godot 4.7.2** | Plain symbols and raw `.pck` archives exposed | **177** symbols renamed, **14** PCK packs encrypted, **23/23** tampered packs blocked | Negligible, zero runtime bloat |

> **Other two engines (Honest Status):** **GameMaker (`2024.14.4.222`)** real `.yyp` project read-only scanning and synthetic `data.win` IFF VM/YYC checks are verified (live IDE `data.win` compilation requires an authenticated GameMaker login; no local automated encryptor). **Unreal Engine 5 (`5.x`)** static Pak/IoStore schema-2 config rules, key preservation, fail-closed checks, and rollback are verified in automated tests (real UE5 engine packaging and encryption remain `NOT_VERIFIED` and open to community verification).

### Built for Real Release Workflows

- **No Python required**: Download a single 7-8 MB native binary (Windows, macOS Apple Silicon & Intel, Linux) and run `grg` immediately from CLI, local Web UI, or MCP.
- **100% offline by default**: Your game builds, keys, and symbols never leave your machine. Get prebuilt binaries from [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases), or source from [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) / Git.
- **Zero game bloat**: No heavy third-party runtime SDKs bundled into your shipping game.
- **Honest security boundary**: No client-side tool can guarantee unbreakable protection against a dedicated human reverse engineer. `grg` is designed to eliminate low-effort leaks and break automated 10-second unpacking tools before launch day.

<a id="setup-ai"></a>
## One-Click AI Assistant Setup (`grg setup-ai`) + 9-Language Auto-Trigger Skill (`v0.8.8`)

Download a single `grg` binary and connect it to **Claude Code, Cursor, OpenAI Codex, and Antigravity / OpenClaw (`~/.agents`)** in one command (no extra Skill ZIP download required; all 17 Skill files are embedded directly inside `grg`):

- **9-Language Natural Auto-Trigger (`SKILL.md`)**: Automatically triggers Game Release Guard whenever a developer asks in **English, Chinese, Japanese, Korean, Spanish, French, German, Portuguese, or Russian** to harden, protect, audit anti-reverse-engineering exposure, obfuscate, strip `.pdb`/`.map`, or seal a game build before Steam or itch launch.
- **100% Read-Only Dry-Run by Default**: `grg setup-ai` detects installed local AI client directories (`~/.claude`, `~/.cursor`, `~/.codex`, `~/.agents`) and previews exact Skill and local offline stdio MCP config paths while touching **0 files**.
- **Safe Explicit Apply (`--apply`)**: Creates a timestamped `.bak` backup before editing any existing JSON or TOML config, safely merges only the `"game-release-guard"` local offline stdio MCP entry (preserving 100% of existing user MCP servers and Codex TOML sections), and installs the embedded 17-file Skill cleanly and idempotently. Also available visually inside `grg ui` under the **AI Setup** tab with explicit confirmation gating.

```shell
# 1. Safe read-only preview (0 files touched; detects installed local AI tools):
./grg setup-ai

# 2. Explicitly install embedded 9-language Skill + merge local offline stdio MCP (.bak backups created):
./grg setup-ai --apply

# Target a single AI client or test against an isolated home directory:
./grg setup-ai --client cursor --apply
./grg setup-ai --home "D:/tmp/test-home" --json
```

<a id="deployment-profiles"></a>
## Update & Patch Detection + One-Click Auto-Detect (`--profile auto`, Default)

Game Release Guard pairs **three clean Update & Patch Detection layers** with 100% offline-by-default, zero-telemetry integrity:

1. **Opt-in Tool Self-Update Check (`grg update-check` + Web UI "Check Updates" button)**: Never phones home on startup. Only when explicitly invoked via CLI or the Web UI top bar button (`v0.8.8 · Offline` until clicked), checks GitHub Releases API (5s timeout, respects `HTTP_PROXY`/`HTTPS_PROXY`, `--api-url` override for local testing) and reports `UP_TO_DATE`, `UPDATE_AVAILABLE`, or `OFFLINE` with `sha256sums_url`.
2. **100% Offline Build Patch Diff (`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI & MCP `grg_patch_check`)**: Compares a patched game build against a prior build directory or seal/stage/integrity manifest JSON via SHA-256, reporting exact added/modified/removed files, byte delta, `patch_detected` / `re_seal_required`, and blocking newly introduced `.pdb`, `.map`, `.env`, private key, or high-entropy leaks inside the patch.
3. **100% Offline Demo-Scope & Unreleased-Content Guard (`grg demo-check --build <dir> --allowlist <file>` + Web UI & MCP `grg_demo_check`)**: Prevents public Demo/Playtest builds from accidentally leaking unreleased full-game scenes, scripts, or asset bundles. Initialize a deterministic sorted allowlist from a clean Demo (`grg demo-check --init-allowlist demo-allowlist.json --build <dir>`), block any unexpected extra file (`DEMO_SCOPE_UNEXPECTED_FILE`, exit `2`), report missing required Demo files (`DEMO_SCOPE_MISSING_FILE`), enforce optional `--strict-hash` while explicitly listing skipped `mutable_paths` under `unchecked_mutable_paths`, and fail closed (`Inspection incomplete`, exit `1`) on locked or unreadable files.
4. **Cross-Platform Pure-Byte Windows Authenticode & Win11 Smart App Control (`0x11C7`) Guard (`WIN_UNSIGNED_PE_SAC_RISK`)**: Automatically inspects every `.exe` and `.dll` in Windows builds across Unity, Unreal, Godot, Cocos Creator, and GameMaker via pure-byte PE32/PE32+ `DataDirectory[4]` (`IMAGE_DIRECTORY_ENTRY_SECURITY`) + `WIN_CERTIFICATE` PKCS#7 (`0x0002`) structure checks (zero dependency on `signtool.exe`, works offline on Windows, macOS, and Linux). Emits `WIN_UNSIGNED_PE_SAC_RISK` (`warn` by default, exit `2` with `--fail-on-warnings`) with 1 to 2 weeks code-signing certificate and Win11 SAC verification guidance, caps evidence at 64 paths for the 32 KiB MCP budget, reports zero false positives on non-PE builds, and fails closed (`Inspection incomplete`, exit `1`) on locked or unreadable binaries.
5. **Auto-Detect Game Patch / Hot-Update Channel Recognition (inside `--profile auto`)**: Recognizes real game patch and hot-update mechanisms (`project.manifest`, `version.manifest`, `hot-update`, `Addressables` remote catalog URLs, `AssetBundle` remote URLs, `PatchDownloader`, and `SteamAutoUpdate` vs third-party updaters), setting `update_channel_detected: true` with matched signals and advising HTTPS + Ed25519 patch verification so single-player or online games with hot-update/DLC patches cannot be hijacked.

Across the Go CLI, Python CLI, offline Web UI (`grg ui` 3-way top bar), and 15-tool local offline stdio MCP, `grg` defaults to **`--profile auto`** (fast read-only signal detection) while keeping manual overrides one click or flag away:

| Mode | Flag (Alias `--mode`) | How It Resolves | Checks & Guidance Focus |
|---|---|---|---|
| **Auto Detect** *(Default)* | `--profile auto` | Fast read-only scan for networking SDKs (`Mirror`, `FishNet`, `Photon`, `Unity.Netcode`, `Nakama`, `PlayFab`, `SteamNetworkingSockets`, `EpicOnlineServices`, `ENetMultiplayerPeer`, `WebSocketPeer`, `MultiplayerPeer`, `OnlineSubsystem`, `SocketIO`, `DedicatedServer`, `WebSocket`), non-localhost API/login/matchmaking/hot-update endpoints (ignoring benign schema/license/doc URLs), and game patch / hot-update channels (`project.manifest`, `version.manifest`, `Addressables`, `AssetBundle`, `PatchDownloader`, `SteamAutoUpdate`). | **0 server signals -> `offline`** (`Single-Player / Offline`, zero server needed). **>= 1 signal -> `online`** (`Multiplayer / With Server`) with exact `profile_detected_signals`. Flags `update_channel_detected: true` + HTTPS/Ed25519 guidance whenever a patch channel is present. |
| **Single-Player / Offline** *(Manual)* | `--profile offline` | Forces pure single-player local profile (`profile_source: manual`) | Full local build hardening: strips `.pdb`/`.map`/inline source maps/debug symbols, screens high-entropy leaks, keeps signing keys outside the package, uses per-build random seeds, targeted obfuscation/encryption, and driverless OS file locks; flags leftover `localhost`/`127.0.0.1`/staging URLs (`OFFLINE_LEFTOVER_DEV_ENDPOINT`). Never tells single-player developers to move logic to a server. |
| **Multiplayer / With Server** *(Manual)* | `--profile online` | Forces multiplayer / server-backed profile (`profile_source: manual`) | Runs all local build checks **plus** blocks non-localhost cleartext `http://`/`ws://` endpoints (`ONLINE_CLEARTEXT_ENDPOINT`) and TLS certificate verification bypasses (`ONLINE_INSECURE_TLS`), flags client-embedded admin/service-role keys or server `.env` files (`ONLINE_CLIENT_AUTHORITY_RISK`), and emits a **Client vs Server Boundary Checklist**. |

```shell
# 100% offline Demo-scope guard against unreleased full-game leaks:
./grg demo-check --init-allowlist "D:/Trust/demo-allowlist.json" --build "D:/Builds/MyGame-Demo"
./grg demo-check --build "D:/Builds/MyGame-Demo" --allowlist "D:/Trust/demo-allowlist.json" --strict-hash

# 100% offline build patch diff & leak regression check (dir or manifest JSON baseline):
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Trust/v1.0-manifest.json"

# Opt-in self-update check (never runs automatically on startup):
./grg update-check

# One-click auto-detect (default --profile auto: 0 server signals -> offline; >=1 signal -> online):
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64"
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto

# Manual overrides anytime across all engines:
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative" --profile auto
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin" --profile auto
./grg godot scan "D:/Games/MyGodotGame" --profile auto
```

## Core capabilities (Three Delivery Lines)

| Delivery line / Feature | What it provides |
|---|---|
| **1. Engine Release Toolkit (Zero-Python `grg` + Legacy Python CLI/GUI)** | Unity 6 & Unreal 5 backups, restore, config adaptation, symbol staging, audits and rollback; **Godot 4.6.3 / 4.7.2 native protection** (`grg godot scan/plan/build/verify/launch/pck-inspect`: GDMaim 0.4.0 symbol obfuscation, PCK v3/v4, external versioned Ed25519 signing/verification and handle-locked verify-then-launch; legacy Python retains custom 3D AES-256 template compilation and the 57 KB C launcher). |
| **2. Bilingual Five-Engine Standalone AI Skill** | Single-folder [Skill ZIP](downloads/game-release-guard-skill.zip) (17 files, no Python, full `SKILL.md` / `SKILL.en.md` + bilingual guides for all 5 engines) covering multilingual secure development, read-only review, and authorized hardening. |
| **3. Zero-Dependency Local Offline stdio MCP (15 Tools)** | Native `grg mcp [--lang bilingual\|zh\|en]` (zero Python) and compatible `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` both at 15 tools & `0.8.8`, running strictly over local offline stdio (never a remote server, 100% air-gapped offline), defaulting to EN/ZH bilingual tool descriptions (13 read-only tools including `grg_demo_check` and `grg_patch_check`, optional `profile: "auto"\|"offline"\|"online"`, default `"auto"`, a strict 32 KiB budget enforced on the complete serialized JSON-RPC transport frames across inline success, paginated errors/diffs preserving `isError: true`, and `grg_read_chunk` LRU session pagination with strict UTF-8 rune boundaries + 2 double-gated `dry_run=false` + `confirm=true` write tools). |
| **Cocos Creator & GameMaker Native Read-Only Audit + Skills** | Native `grg cocos scan` / `grg gamemaker scan` and MCP `grg_cocos_scan` / `grg_gamemaker_scan` (Creator version, `cc/env`, `script-backup` leaks, Native JSC/Web boundary, `.yyp`, `Included Files`, and `data.win` IFF VM/YYC checks) plus AI Skill guidance; no local automated encryptor. |

**Use any line standalone or together.** The AI Skill and single-binary `grg` (CLI / offline Web UI / local offline stdio MCP) require zero Python; the compatible legacy Python toolkit requires Python 3.10+.

<a id="anti-re"></a>
## How We Defend Against Reverse Engineering

Starting from the four most common reverse engineering and leak vectors, Game Release Guard applies **four offline defense-in-depth layers** across five game engines to raise decompilation, extraction, symbol/key leak, and tampering costs while keeping security boundaries transparent:

![Game Release Guard Reverse Engineering Defense Overview](docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>Detailed 5-Engine Defense &amp; Security Boundary Mindmap (Crisp Vector SVG, click to collapse)</strong></summary>

![Game Release Guard Reverse Engineering Defense Map](docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## 30-second quick start

**Just want the AI guidance? Download the [complete Skill ZIP](downloads/game-release-guard-skill.zip) and give your assistant the [universal prompt](#use-with-ai) below. No Python required.**

**Want to run locally on any machine with zero Python (single 7–8 MB binary)?** Download the native binary for your OS from [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) (`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`):

```shell
# Double-click grg-windows-amd64.exe to open the local Web UI, or run from terminal:
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](docs/assets/webui-console-en.png)

To use the legacy Python toolkit instead, an existing **Python 3.10+** installation is required (`tkinter` for Tk GUI); standard library only, no `pip install`. Adapters target Windows / Steam; cross-platform Go binaries and CI verify toolkit logic without installing game engines.

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

Formerly Steam Release Guard. The Python package and CLI remain `steam_release_guard`; existing Unity menu and private backup directory names are also preserved for compatibility.

On Windows, double-click `Launch.cmd` for the GUI. If Python is not found, put your existing interpreter path in `.local/python-path.txt` or set the process variable `SRG_PYTHON`. Replace the example path with your own **test copy**, then preview:

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

For a real project, first close the engine and sync tools → create a full backup → verify it → restore into a new directory → work on that copy. Every `apply` that changes files still requires a fresh verified backup outside the project; failure stops the operation. Review the preview and explicitly approve writes. `--yes` is not authorization by itself. [Backup workflow](workflows/backup.md) · [Detailed usage, Chinese](docs/USAGE.zh-CN.md)

<details>
<summary>Backup, inspection and recovery commands</summary>

```powershell
python -m steam_release_guard backup "D:/Games/MyGame" --backup-dir "D:/PrivateBackups/MyGame" --dry-run --json
python -m steam_release_guard backup "D:/Games/MyGame" --backup-dir "D:/PrivateBackups/MyGame" --yes --json
python -m steam_release_guard backup-verify "D:/PrivateBackups/MyGame/BACKUP_ID" --json
python -m steam_release_guard backup-restore "D:/PrivateBackups/MyGame/BACKUP_ID" --output "D:/Games/MyGame-Copy" --dry-run --json
python -m steam_release_guard backup-restore "D:/PrivateBackups/MyGame/BACKUP_ID" --output "D:/Games/MyGame-Copy" --yes --json
python -m steam_release_guard audit "D:/Games/MyGame-Copy" --build "D:/Builds/MyGame-v1"
python -m steam_release_guard stage "D:/Builds/MyGame-v1" --release "D:/Release/MyGame-v1" --symbols "D:/PrivateSymbols/MyGame-v1" --dry-run --json
python -m steam_release_guard stage-cleanup "D:/PrivateSymbols/MyGame-v1/srg-stage-journal.json" --dry-run --json
python -m steam_release_guard rollback "D:/Games/MyGame-Copy" --dry-run --json
python -m steam_release_guard build-script "D:/Games/MyGame-Copy" --tool "D:/Engines/Unity/Editor/Unity.exe" --output "D:/Builds/MyGame-v2" --save "D:/Builds/build-my-game-v2.ps1" --dry-run --json
python -m steam_release_guard advanced --help
```

Replace `BACKUP_ID` with the directory name returned by the backup operation. Restore targets must not exist. The three staging directories must not overlap; release/private-symbol destinations must be new or empty. `audit` **writes HTML/JSON reports**, even with `--json`; a default read-only AI review should not run it automatically. Build scripts are generated, not executed. Existing CLI, GUI, reports and rollback entry points remain available.

[Unity](workflows/unity-release.md) · [Unreal](workflows/unreal-release.md) · [Package inspection](workflows/security-audit.md) · [Rollback and cleanup](workflows/rollback.md) (detailed workflows are currently in Chinese).
</details>

<a id="ai-skill"></a>
## AI Skill: use your preferred assistant

**One Skill. One prompt.** Every AI button below opens the same universal instructions. Use the same approach with other assistants that can read Markdown.

<p>
  <a href="#use-with-ai"><img src="docs/assets/agents/deepseek.svg" width="144" height="34" alt="DeepSeek" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/claude-code.svg" width="144" height="34" alt="Claude Code" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/codex.svg" width="144" height="34" alt="OpenAI Codex" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/workbuddy.svg" width="144" height="34" alt="WorkBuddy" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/opencode.svg" width="144" height="34" alt="OpenCode" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/hermes.svg" width="144" height="34" alt="Hermes" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/antigravity.svg" width="144" height="34" alt="Antigravity" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/gemini.svg" width="144" height="34" alt="Gemini CLI" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/grok-build.svg" width="144" height="34" alt="Grok Build" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/kimi.svg" width="144" height="34" alt="Kimi CLI" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/cursor.svg" width="144" height="34" alt="Cursor" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/qwen.svg" width="144" height="34" alt="Qwen Code" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/qoder.svg" width="144" height="34" alt="Qoder CLI" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/copilot.svg" width="144" height="34" alt="GitHub Copilot" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/pi.svg" width="144" height="34" alt="Pi" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/kiro.svg" width="144" height="34" alt="Kiro CLI" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/kilo.svg" width="144" height="34" alt="Kilo" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/mistral-vibe.svg" width="144" height="34" alt="Mistral Vibe" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/reasonix.svg" width="144" height="34" alt="Reasonix" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/aider.svg" width="144" height="34" alt="Aider" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/devin.svg" width="144" height="34" alt="Devin" /></a>
  <a href="#use-with-ai"><img src="docs/assets/agents/trae.svg" width="144" height="34" alt="Trae" /></a>
</p>

<a id="use-with-ai"></a>
### Copy this to your AI

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**Or download it directly:** [Standalone Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](skills/game-release-guard/SKILL.en.md) · [SKILL.md](skills/game-release-guard/SKILL.md) · [LICENSE](skills/game-release-guard/LICENSE)

The ZIP contains the bilingual core Skill (`SKILL.md` / `SKILL.en.md`), bilingual guides for all five engines, the MIT + Commons Clause license, and bilingual installation/example docs: 17 files, with no Python required. Keep the whole folder. The AI identifies the project and reads only its engine guide. Without internet access, use the local folder, and request replies in your preferred language.

[中文使用说明](skills/game-release-guard/INSTALL.md) · [English guide](skills/game-release-guard/INSTALL.en.md) · [Example prompts](skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## Local Offline stdio MCP

`grg` ships with a built-in **14-tool local offline stdio MCP** (runs locally over standard I/O, never a remote server) so your AI coding assistant (Claude Desktop, Cursor, Windsurf, Antigravity, Codex, or any MCP-compatible client) can audit builds, run offline patch diffs, inspect leak reports, and run release checks locally without uploading your game files.

### Quick Start (Recommended, Zero-Python)

Start the local offline stdio MCP directly from the native binary:

```bash
grg mcp
```

Or add `grg` to your MCP client configuration (for example, `claude_desktop_config.json` or `.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "game-release-guard": {
      "command": "grg",
      "args": ["mcp"]
    }
  }
}
```

- **Protocol**: Standard JSON-RPC 2.0 over local offline stdio (supports both newline-delimited `jsonl` and `Content-Length` framing, MCP `2024-11-05` & `2025-03-26`, `2025-03-26` JSON-RPC batching, and top-level JSON-RPC protocol error `-32602` for unknown tools).
- **15 local tools**: 13 read-only tools (`grg_plan`, `grg_audit`, `grg_security_inspect`, `grg_unity_inspect`, `grg_integrity_verify`, `grg_unreal_plan`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`, `grg_patch_check`, `grg_demo_check`, `grg_backup_verify`, `grg_read_chunk`) + 2 consent-gated write tools (`grg_backup`, `grg_stage`, defaulting to `dry_run=true` and requiring both `dry_run=false` and `confirm=true` before writing). Read-only scan/plan/audit tools (`grg_plan`, `grg_audit`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`) accept optional `profile: "auto"|"offline"|"online"` (default `"auto"`).
- **Context-safe paging & read-only lock scope**: None of the 13 read-only tools modify inspected project/build files or create HTML/JSON report files, and all 15 MCP tools stay 100% air-gapped offline (`update-check` is strictly CLI/Web UI opt-in). The **32 KiB (`32,768 B`) budget is enforced strictly on the complete serialized JSON-RPC transport frame (JSONL including LF, or Content-Length including headers)** across inline success replies, oversized error/diff replies (such as large `grg_integrity_verify` mismatches, preserving `isError: true`), and `grg_read_chunk` pages, with strict UTF-8 rune-boundary validation (`INVALID_UTF8_OFFSET` / `LIMIT_TOO_SMALL_FOR_UTF8_CHAR`) and SHA-256 reassembly verification. Oversized batches page individual tool results while preserving their request IDs and error flags. If the remaining envelopes cannot fit one frame, they are sent as consecutive arrays of complete members. Read pages with `grg_read_chunk` to retrieve the original result. To prevent dirty reads during concurrent writes, `grg_audit` acquires the 0-byte host cooperative lock file `writer.lock` inside `SRG_LOCK_DIRECTORY` (default `<temp>/steam-release-guard-locks`) on first use.
- **Safety boundary**: 100% local offline stdio only, never listens on a network port, never triggers engine builds, never prints keys, and never edits global client configs automatically.

<details>
<summary>Alternative: Running from a Python source installation</summary>

If you installed the package from Python source for local development instead of using the native binary, you can still start the local offline stdio MCP with:

```bash
python -m steam_release_guard mcp
```

</details>

## Unity capabilities

- The Unity 6 Editor-only entry point installs into `Assets/SteamReleaseGuard/Editor/`. Installation does not change `PlayerSettings`. Its menu builds Windows x64 IL2CPP without development, script debugging or Profiler options.
- Only this toolkit's own build path is checked. Regular Build, custom pipelines, Addressables and AssetBundles need separate integration. Custom Build Profiles are currently rejected to avoid silently ignoring scene or settings overrides.
- Settings are restored in guarded cleanup blocks that explicitly report `settings_bytes_restored=true|false` and preserve both build and cleanup exceptions via `AggregateException` when both fail; inspect settings after a crash or forced termination. Obfuz builds run only on a copy restored from a verified full backup.
- Obfuz 4.0.0 uses explicit type and exclusion lists, preserves fields by default and saves private mappings/assembly evidence. String/control-flow protection is currently rejected. Metadata encryption is not implemented.
- IL2CPP still exposes analyzable native code, strings and metadata. Do not delete `global-metadata.dat` or required runtime plugins.

## Unreal capabilities

- Basic adaptation provides Shipping configuration, excludes distributed debug files and checks settings. GUID/source-engine associations are not treated as a verified version. Platform overrides, Target rules and UAT logs require separate review.
- Advanced schema 2 explicitly selects `pak-only` or `pak+iostore`, with independent CryptoKeys switches and preserved keys/rollback. `iostore-only` is unverified for the current Windows/UAT profile and stops before writing. Schema 1 is not migrated automatically.
- Pak and IoStore have independent version, help-argument and evidence checks. UE 5.6 IoStoreUtilities uses the official `UnrealPak.exe IoStore` module entry point. Missing tools, incompatible versions or unsupported arguments produce NOT_VERIFIED.
- The legacy basic option `--encrypt-pak-index` sets `UsePakFile=True` while preserving `bUseIoStore`; review that container change before using it. Index encryption does not establish asset-content or IoStore encryption.
- AES validation checks existing nonzero 32-byte material only. Signing-field encoding checks do not prove a valid RSA key pair or signature. Production keys are not generated/rotated, and all-asset encryption is not enabled automatically.

## Godot, Cocos Creator and GameMaker

Original Godot M3 release manifests with the signed `protection.signer` and `protection.plan_sha256` fields work with `grg godot verify` and `grg godot launch`. Keep the original manifest and detached signature byte-for-byte. Supply the original trusted public-key descriptor from an independent directory, including its `build_id`, `manifest_sha256`, `plan_sha256`, and `signer_version`.

- [Godot 4.x](skills/game-release-guard/engines/godot.en.md): The zero-Python single binary `grg` natively provides `godot scan`, `godot plan`, `godot build` (requiring an external versioned Ed25519 signing key, supporting PCK v3/v4 export, probes, and `--gdmaim-archive` GDMaim 0.4.0 symbol obfuscation), `godot pck-inspect`, `godot verify` (case-sensitive file and subdirectory inventory check against an external trusted public key only), and zero-DLL `godot launch` (re-checking all files and subdirectories immediately before spawn and after exit), alongside read-only MCP `grg_godot_scan`. **Residual risk**: OS handle locks (`FILE_SHARE_READ` on Windows / `O_NOFOLLOW` on Unix) prevent modifying, deleting, or renaming signed manifest files while running, but cannot block another process from creating new files or subdirectories inside a user-writable folder during runtime; production releases should be installed to a directory not writable by standard users (such as `Program Files` / SteamApps with standard OS permissions). Custom 3D AES-256 export-template compilation and the legacy 57 KB C Win64 launcher remain in the compatible Python module `python -m steam_release_guard.protection.godot`. GDScript tokens/compression are not encryption; cold-cache first launch remains `NOT_VERIFIED`.
- [Cocos Creator 3.x / 4.x](skills/game-release-guard/engines/cocos-creator.en.md): Zero-Python `grg cocos scan <project> [--build <dir>]` (supporting both Cocos Creator's default `<project>/build/<target>` output and separate directories) + MCP `grg_cocos_scan` + AI Skill guidance; reads `package.json#creator.version` (not app `version`), checks `cc/env` guards, high-entropy literals, plaintext `http://` hot-update URLs, `script-backup`/`.map`/inline `sourceMappingURL=data:`/`settings.json` `debug=true`/`.env`/`.pdb`/`.git` leaks, and separates Native `.jsc` from Web builds. Verified live on Cocos Creator `3.8.8` IDE positive/negative builds.
- [GameMaker](skills/game-release-guard/engines/gamemaker.en.md): Zero-Python `grg gamemaker scan <project-or-yyp> [--build <dir>]` + MCP `grg_gamemaker_scan` + AI Skill guidance; parses trailing-comma `.yyp`, distinguishes `IDEVersion` from Runtime, flags `debug_mode`/`code_is_compiled()`/high-entropy/secrets and risky `datafiles/` (`Included Files`), and inspects packaged `data.win`/`game.unx` IFF `FORM` chunks for VM vs YYC indicators (native compilation is not encryption). Verified live on a real GameMaker `2024.14.4.222` `.yyp` project (compiling `data.win` requires IDE account login).

Real Cocos Creator `3.8.8` positive/negative IDE builds and real GameMaker `2024.14.4.222` `.yyp` scanning have been verified; neither engine ships a local automated encryptor, and compiling `data.win` in GameMaker IDE remains dependent on an authenticated IDE login.

<a id="advanced"></a>
## Advanced protection: capabilities and status

<a id="status"></a>
**Implemented** means code exists; **Tested** names a tested scope; **Not Verified** means evidence is missing; **Not Implemented** means the feature is absent. Implementation, testing and protection effectiveness are separate claims.

| Capability | Implemented / tested | Unverified / absent |
|---|---|---|
| Backup, transactions, rollback, CLI / GUI | **Implemented · Tested**: synthetic projects, failure recovery, actual Tk callbacks; real Unity 6 backup/restore/rollback verified | No hardware power-loss, external-dependency or cross-host recovery guarantee |
| Local Offline stdio MCP (Go & Python 15 tools) | **Implemented · Tested**: JSON-RPC 2.0 `jsonl` & `Content-Length`, all 15 air-gapped offline tools (including `grg_demo_check` / `grg_patch_check` / `grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk`), strict 32 KiB serialized JSON-RPC transport-frame budget across inline success, paginated errors/diffs (`isError: true` preserved), and `grg_read_chunk` pages with 16-entry LRU session cache (paged members of one batch share an entry) & strict UTF-8 rune boundaries, `--lang bilingual/zh/en` descriptions, consent-gate refusal and tamper detection | Never edits global client configs; no automatic engine builds or network uploads |
| One-Click AI Assistant Setup (`v0.8.8`) | **Implemented · Tested**: `grg setup-ai` (100% read-only dry-run default, `--apply` installs embedded 17-file 9-language Skill and safely merges `"game-release-guard"` into Claude Code / Cursor / Codex TOML / `~/.agents` JSON with timestamped `.bak` backups and idempotency), plus Web UI AI Setup workspace with explicit confirmation gate | Never modifies configs without explicit `--apply` or Web UI checkbox confirmation; fails closed on malformed JSON |
| Demo-Scope & Unreleased-Content Guard (`v0.8.8`) | **Implemented · Tested**: Go/Python `grg demo-check` (`--init-allowlist` deterministic manifest, glob allowlists, duplicate path & key rejection, `DEMO_SCOPE_UNEXPECTED_FILE` exit `2` blocking, `DEMO_SCOPE_MISSING_FILE` warning, `--strict-hash` with explicit `unchecked_mutable_paths`, fail-closed `Inspection incomplete` on locked files), Web UI Demo Scope Guard workspace, and 15th offline MCP tool `grg_demo_check` with 32 KiB pagination | Enforces file-level allowlist & SHA-256 scope; does not unpack internal binary scenes or replace engine build filtering |
| Update & Patch Detection | **Implemented · Tested**: opt-in `grg update-check` (never runs on startup, 5s timeout, `HTTP_PROXY`/`HTTPS_PROXY`, semver compare), 100% offline SHA-256 `grg patch-check` (dir or manifest baseline, contradictory duplicate baseline path rejection, leak regression gate), fail-closed `Inspection incomplete` guard on locked or unreadable profile inputs with streamlined path probes, Web UI Check Updates & Patch Diff, and hot-update channel detection in `--profile auto` | Does not auto-download or auto-replace binaries; verifies patch diffs and leak regressions locally |
| Godot 4.6.3 / 4.7.2 Program-Only Protection (Native `grg` + Legacy M1–M3) | **Implemented · Tested**: zero-Python `grg` verified on a real 3D Godot 4.7.2 game with GDMaim 0.4.0 obfuscation (177 renamed symbols), external versioned Ed25519 signing/verification, and zero-DLL handle-locked `grg godot launch` with tamper refusal; legacy Python M1–M3 retains 5398/5398 rules, AES-256 3D template compilation, raw art/`.ctex`/`.import` exclusion, and the 57 KB C launcher | **Not Verified**: cold-cache first launch performance, real encrypted PCK export (zero-Python path), non-Windows game runtime; **Residual risk**: handle locks stop editing/deleting/renaming signed files but not creating new files in a user-writable directory during runtime (install production releases to a non-user-writable directory) |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` End-to-End | **Implemented · Tested (Two Builds Distinguished)**: (1) earlier `staged-obfuz-il2cpp-v2` build passed the 3-round `1600x900` live gameplay smoke test (**`148/148` checks, `20,613` frames, 18 screenshots**); (2) fixed `unity-build` receipt verified `exit 0` (`66.7s`), `4/4` selected business classes renamed (`+0.17%` metadata / `+0.21%` DLL overhead), and `23/26` runtime files byte-identical to `staged-obfuz-il2cpp-v2` (including identical main `.exe`, `GameAssembly.dll`, and `global-metadata.dat`), plus `stage` symbol separation, `audit` / `unity-inspect` / `security-inspect` / `integrity` 3-case tamper refusal, and `rollback` | **Not Verified**: separate automated runtime smoke on the fixed `unity-build` receipt itself remains `NOT_VERIFIED`; **Honest boundary**: conservative allowlist defaults to `applyToNestedTypes="0"`, leaving C# Lambda closure nested types (`<>c`/`<>c__DisplayClass*`) and their method names in `global-metadata.dat`; **Not Implemented**: metadata encryption, string/control-flow obfuscation |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**: static & config rules verified (UE 5.6 schema-2 policy, key preservation, fail-closed without engine, rollback, MCP & Skill spec) | **Not Verified**: real UE5 engine packaging, encryption/signing, resource loads, DLC, and patches (open for community UE developers to contribute real-engine verification) |
| A/B/C asset classification | **Implemented · Tested**: classification and cost advice | **Not Implemented**: automatic chunks, per-grade encryption, loader rewrites |
| Integrity / DRM artifacts | **Implemented · Tested**: SHA256, external trusted pin, build-id, 3-case tamper refusal and PE checks | **Not Implemented**: automatic in-game integration; **Not Verified**: Steam Wrapper / test branch |
| Client security & release hygiene audit (Anti-REA P0) | **Implemented · Tested**: Go/Python aligned Shannon-entropy secret screening (`H >= 4.0` bits/char across 28 text/source/config extensions including `.cs`/`.gd`/`.gml`, values redacted), unique-file release hygiene checks (`.map`, inline `sourceMappingURL=data:`, `.env`, `.pdb`, `.dSYM`, `.git`, private keys) with Unity/Cocos/GameMaker parity, and read-only `recon_exposure` summary | Heuristic & static exposure counts only; no fabricated 0–100 score, does not prove server security or reachability |
| Cocos Creator (`3.8.8`) Native Read-Only Scan + Skill | **Implemented · Tested**: real Cocos Creator `3.8.8` IDE positive & negative build contrast (`13` `.map` / `26.10 MiB` (`27,368,268 B`) / `895` source records → `0`), direct `<project>/build/<target>` scanning, `script-backup`/inline SourceMap/`settings.json` blocking, and MCP `grg_cocos_scan` | **Not Implemented**: local automated encryption adapter; **Not Verified**: Android/iOS native `.jsc` device runtime |
| GameMaker (`2024.14.4.222`) Native Read-Only Scan + Skill | **Implemented · Tested**: real GameMaker `2024.14.4.222` `.yyp` project scan verified (lenient JSON, GML hooks, `datafiles/` blocking), plus synthetic `data.win` IFF VM/YYC tests and MCP `grg_gamemaker_scan` | **Not Implemented**: local automated encryption adapter; **Not Verified**: live IDE `data.win` / YYC compilation (requires authenticated GameMaker IDE login) |

Advanced operations require explicit `advanced` commands; the GUI's basic adaptation does not run them by default. [P3 workflow](workflows/advanced-protection.md) · [Third-party sources and licenses](docs/P3-REVIEW.md) · [Metadata limits](docs/P3-METADATA.md)

<a id="boundaries"></a>
## Security boundaries

**Configuration ≠ build artifacts ≠ runtime behavior.** Exit code 0, a file extension, Shipping, IL2CPP, compression or index encryption is not proof against cracking. `REVIEW` / `NOT_VERIFIED` never become PASS. `RECORDED_PASS` only associates a declaration with evidence files; it is not independent runtime acceptance.

- **One-click auto-detect & offline vs online boundary**: `grg` defaults to `--profile auto`, automatically resolving projects with zero multiplayer/server signals to **100% offline single-player builds (no game server required)**, focusing on local build hygiene, external signing keys, targeted obfuscation/encryption, and driverless OS file locks rather than asking single-player developers to build a server. When multiplayer/server signals are auto-detected or when you pass `--profile online`, `grg` enables client-server boundary and transport TLS checks (important multiplayer transactions, rewards, permissions, and settlement belong on your trusted server). You can override manually with `--profile offline` or `--profile online` at any time. This toolkit is not anti-cheat, an asset encryption shell, or a piracy guarantee.
- Local operations do not upload projects. Review cloud AI data handling and third-party engine/plugin behavior separately. The Skill is not offline isolation or a permission sandbox.
- **Steam DRM is an explicit exception**: `scripts/Invoke-SteamDrm.ps1` uploads the EXE to Valve and requires explicit authorization plus `-AcknowledgeExecutableUpload`. It preserves the original EXE and does not upload a depot or publish a game. Online/offline behavior and a fresh test-branch installation still need testing.
- Keep backups, logs, reports, mappings, symbols and Crypto.json private and outside the depot. Backups are not encrypted at rest. Reports omit key values, but paths can also be confidential.
- Full backups include hidden files, `.git`, caches and builds inside the project, not external dependencies/saves/engines. Links/junctions are rejected; ACLs, alternate data streams and other filesystem metadata are not guaranteed. Restore creates a new directory only.
- Unknown files are not deleted and keys are not changed. Conflicts, corruption or INCOMPLETE state must stop the operation; rollback never forces over later edits. Staging requires hard-link support, cleanup handles only verified failed copies, and resume is not supported. Local locks do not stop external editors or coordinate network drives/multiple hosts.
- “One click” does not include engine installation, compatibility proof, Steam upload or launch approval. Saves, reflection, networking, DLC, patches and performance require real-build testing.

[Security policy](SECURITY.md) · [Full operational limits, Chinese](docs/USAGE.zh-CN.md) · [Manual release checklist](docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## Tests and validation

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

CI covers **Windows / Linux × Python 3.10 / 3.12**: behavior, backup recovery, transactions, documented commands and module compilation. Windows also parses PowerShell scripts. Headless Linux skips GUI and Windows file-sharing tests; Windows CI runs them. The local Windows 10 environment skips the existing symlink test when permissions are unavailable.

Current test and build status across Windows, Linux, and macOS (Python 3.10/3.12 and Go native) is tracked by the live CI badge above and [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions); prebuilt binaries and versioned release notes are published on [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases). Synthetic fixtures are not real games; API compilation is not an engine build or game runtime test.

[Five-engine Skill validation](docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [P0 evidence](docs/P0-ACCEPTANCE-20261125.md) · [Backup evidence](docs/FULL-BACKUP-VALIDATION-20261125.md) · [P3 evidence](docs/P3-VALIDATION.md) · [Skill evidence](docs/SKILL-VALIDATION-20261125.md)

## Repository layout

```text
steam_release_guard/        CLI, GUI, MCP server, backup, transactions
  mcp_server.py             Zero-dependency local offline stdio MCP (15 tools, 32 KiB pagination)
  advanced/                 Opt-in adapters and evidence checks
  protection/godot/         Godot 4.6.3 / 4.7.2 M1-M3 pipeline & native Win64 launcher
adapters/                   Unity / Obfuz Editor bridges
skills/game-release-guard/   Core Skill + engines/, installation, examples, license
workflows/                  Backup, engines, inspection, rollback
docs/                       Sources, validation, detailed usage
downloads/                  Standalone Skill ZIP (no toolkit required)
scripts/                    Launcher, API checks, Skill packaging, Steam DRM
tests/                      Behavioral, MCP, Godot, recovery and documentation tests
```

## License

[MIT + Commons Clause](LICENSE). Free to use, copy, and modify, including in commercial game development and release pipelines; games you build and ship with this tool are yours to sell. What you may not do is Sell the Software itself, including offering it as a paid hosted or support service. Releases up to and including v0.8.5 were published under the MIT License alone; the Commons Clause condition applies from the next release onward. Third-party engines, SDKs and protectors retain their own license terms. This repository does not distribute commercial protectors or engine binaries. [Source records](docs/SOURCES.md)

Unity, Unreal and Steam are trademarks of their respective owners. This project is not affiliated with or endorsed by them.

## Roadmap & Community

`game-release-guard` stays focused on fast, reliable pre-release protection for **Unity 6, Unreal 5, Godot 4, Cocos Creator, and GameMaker** games.

Looking ahead, we are building **ShipArmor (SA)**, a broader full-stack release hardening and anti-AI reverse engineering suite evolving directly from `game-release-guard`. It extends the same engineering foundation across the full software delivery stack:

- **Full-stack coverage**: Beyond the five game engines, ShipArmor (SA) expands to **Web / JS / TS**, **Electron / ASAR**, **WASM**, native **PE / ELF / Mach-O** binaries, **.NET / Go / Rust / Python** builds, mobile **APK / DEX** packages, plus **AI models and MCP configurations**.
- **Core engineering principles**: 100% local and offline by default, zero runtime dependencies and zero bundle bloat, driverless with zero OS drivers and zero antivirus false positives, and built on **Kerckhoffs's principle** (public source code holds up even when AI inspects every line).
- **Same practical licensing**: Published under **`MIT + Commons Clause`** (free, source-available; commercial software and games you build and ship with it remain completely free to use and sell).

Want to share your engine setup, request a target format, or follow ShipArmor (SA) as it takes shape? Join our source-available developer community:

- **Discord**: [BoBopig Dev Lab](https://discord.gg/u9CmGFhzvc)

## Contributing and feedback

Minimal synthetic reproductions, documentation improvements and versioned compatibility evidence are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md); preserve existing tests, backup/rollback and evidence boundaries. For questions, ideas, and community chat, visit [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) or join [BoBopig Dev Lab on Discord](https://discord.gg/u9CmGFhzvc). Remove source code, assets, secrets and personal data before [opening an Issue](https://github.com/huangzhuzhu75-bit/game-release-guard/issues), and follow [SECURITY.md](SECURITY.md) for security concerns.

---

**English** · [简体中文](README.zh-CN.md) · [繁體中文](docs/i18n/README.zh-TW.md) · [日本語](docs/i18n/README.ja.md) · [한국어](docs/i18n/README.ko.md) · [Español](docs/i18n/README.es.md) · [Français](docs/i18n/README.fr.md) · [Deutsch](docs/i18n/README.de.md) · [Português (BR)](docs/i18n/README.pt-BR.md) · [Русский](docs/i18n/README.ru.md) · [العربية](docs/i18n/README.ar.md) · [हिन्दी](docs/i18n/README.hi.md)
