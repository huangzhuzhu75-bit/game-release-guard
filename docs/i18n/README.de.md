<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · **Deutsch** · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>Schütze dein Spiel. Vom ersten Tag an.</p>
<p align="center">Dreiteiliger Release-Schutz für Unity, Unreal, Godot, Cocos Creator und GameMaker: <strong>Lokales CLI/GUI-Toolkit + Fünf-Engine-AI-Skill + Abhängigkeitsfreier lokaler MCP-Server</strong>.</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · Zero-Python-Einzelbinary für alle fünf Engines (`grg`) + Zweisprachige Offline-Konsole + Zweisprachiger Fünf-Engine-AI-Skill (17 Dateien) + Zweisprachiger lokaler 13-Tool-MCP-Server (kontextsichere 32-KiB-Paginierung, Go- & Python-Parität).** Lade ein einziges natives Binary herunter (Windows / macOS Apple Silicon & Intel / Linux, ~7–8 MB, ohne Python oder externe DLLs), um die dunkle Offline-Web-UI (`127.0.0.1` Loopback-only, CSRF-Token-Schutz, sofortiger ZH/EN-Wechsel, 5 Arbeitsbereiche für alle fünf Engines) zu starten, vollständige CLI-Workflows auszuführen (Unity 6, Unreal 5, Godot 4.x `scan/plan/build/verify/launch/pck-inspect`, **Cocos Creator 3.x/4.x `cocos scan`** inkl. Standardpfad `<project>/build/<target>`, **GameMaker `gamemaker scan`**, Shannon-Entropie-Secret- & Build-Hygiene-Audits mit `recon_exposure`-Übersicht, `build-script`, `audit --report-dir` sowie Legacy-Schema-2-Backup-Wiederherstellung) oder den zweisprachigen lokalen 13-Tool-MCP-Server anzubinden (`grg mcp [--lang bilingual|zh|en]` und das kompatible `python -m steam_release_guard mcp`, beide auf 15 Tools & `0.8.8` mit 32-KiB-Inline-Budget und `grg_read_chunk`-Paginierung); benutzerdefinierte Godot-AES-Exporttemplate-Quellkompilierung bleibt über die kompatible Legacy-Python-Pipeline verfügbar. Vorkompilierte Binaries findest du unter [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases), den Quellcode per [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) oder Git.

[Anti-RE-Architektur](#anti-re) · [Schnellstart](#quick-start) · [Skill installieren](#ai-skill) · [Lokaler MCP-Server](#local-mcp) · [Funktionen & Status](#advanced) · [Sicherheitsgrenzen](#boundaries) · [Nachweise](#validation)

## Kernfunktionen (Drei Lieferlinien)

| Lieferlinie / Funktion | Leistungsumfang |
|---|---|
| **1. Engine-Release-Toolkit (Zero-Python `grg` + Legacy-Python-CLI/GUI)** | Backups, Wiederherstellung, Konfigurationsanpassung, Symbol-Staging, Audits und Rollback für Unity 6 & Unreal 5; **nativer Schutz für Godot 4.6.3 / 4.7.2** (`grg godot scan/plan/build/verify/launch/pck-inspect`: GDMaim-0.4.0-Symbolobfuskierung, PCK v3/v4, externe versionierte Ed25519-Signatur/Verifizierung und Handle-gesperrter Verify-then-Launch; Legacy-Python behält benutzerdefinierte 3D-AES-256-Template-Kompilierung und den 57-KB-C-Launcher). |
| **2. Zweisprachiger Standalone-AI-Skill für fünf Engines** | Einordner-[Skill-ZIP](../../downloads/game-release-guard-skill.zip) (17 Dateien, ohne Python, vollständige `SKILL.md` / `SKILL.en.md` + zweisprachige Leitfäden für alle 5 Engines) für mehrsprachige sichere Entwicklung, Nur-Lese-Prüfung und autorisierte Härtung. |
| **3. Abhängigkeitsfreier zweisprachiger lokaler MCP-Server (15 Tools)** | Natives `grg mcp [--lang bilingual\|zh\|en]` (ohne Python) und kompatibles `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]`, beide auf 15 Tools & `0.8.8`, standardmäßig mit EN/ZH-Beschreibungen (11 Nur-Lese-Tools mit 32-KiB-Inline-Budget und `grg_read_chunk`-LRU-Sitzungspaginierung + 2 doppelt abgesicherte Schreib-Tools `dry_run=false` + `confirm=true`). |
| **Cocos Creator & GameMaker: Nativer Nur-Lese-Audit + Skill** | Natives `grg cocos scan` / `grg gamemaker scan` und MCP `grg_cocos_scan` / `grg_gamemaker_scan` (Creator-Version, `cc/env`, `script-backup`-Leaks, Native-JSC/Web-Grenze, `.yyp`, `Included Files` sowie `data.win`-IFF-VM/YYC-Prüfungen) plus AI-Skill-Leitfaden; kein lokaler automatischer Verschlüsseler. |

**Jede Linie lässt sich einzeln oder kombiniert nutzen.** Der AI-Skill und das Einzelbinary `grg` (CLI / Offline-Web-UI / MCP) benötigen kein Python; das kompatible Legacy-Python-Toolkit benötigt Python 3.10+.

<a id="setup-ai"></a>
## Neu in v0.8.8: Ein-Klick-KI-Setup (`grg setup-ai`) + 9-Sprachen-Auto-Trigger-Skill

Mit einer einzigen `grg`-Datei lassen sich **Claude Code, Cursor, OpenAI Codex und Antigravity / OpenClaw (`~/.agents`)** sofort verbinden (alle 17 Skill-Dateien sind direkt im Binary eingebettet, kein extra ZIP nötig):
- **Natürlicher Auto-Trigger in 9 Sprachen (`SKILL.md`)**: Reagiert automatisch auf Deutsch, Englisch, Chinesisch, Japanisch, Koreanisch, Spanisch, Französisch, Portugiesisch und Russisch bei Anfragen zu Build-Härtung, Obfuskation oder `.pdb`/`.map`-Bereinigung vor Steam/itch.
- **Standardmäßig 100 % Nur-Lese-Vorschau (`--apply` explizit)**: `grg setup-ai` ändert standardmäßig 0 Dateien; mit `--apply` wird vor jeder Änderung ein `.bak`-Backup mit Zeitstempel erstellt und nur `"game-release-guard"` im lokalen Offline-stdio-MCP ergänzt (auch im **AI Setup**-Tab von `grg ui`).

```shell
./grg setup-ai          # 100 % Nur-Lese-Vorschau (0 Dateien geändert)
./grg setup-ai --apply  # Installiert eingebetteten Skill & ergänzt lokalen Offline-stdio-MCP inkl. .bak
```

<a id="deployment-profiles"></a>
## Neu in v0.8.8: Update- & Patch-Erkennung + Ein-Klick-Auto-Erkennung (`--profile auto`, Standard)

`v0.8.8` ergänzt 3 Ebenen zur Update- & Patch-Erkennung bei 100 % Offline-Standard ohne Telemetrie:
- **Opt-in-Selbstupdate-Prüfung (`grg update-check` + Web-UI-Schaltfläche "Check Updates")**: Keine Netzwerkaufrufe beim Start. Erst nach explizitem Aufruf wird die GitHub Releases API (5s Timeout, unterstützt `HTTP_PROXY`/`HTTPS_PROXY`) geprüft und `UP_TO_DATE`, `UPDATE_AVAILABLE` oder `OFFLINE` gemeldet.
- **100 % Offline-Build-Patch-Diff (`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI & lokaler Offline-stdio-MCP `grg_patch_check`)**: Vergleicht einen gepatchten Build per SHA-256 gegen ein vorheriges Verzeichnis oder Manifest-JSON, meldet hinzugefügte/geänderte/entfernte Dateien, Byte-Delta und `re_seal_required` und blockiert neu eingeschleppte `.pdb`/`.map`/`.env`/Schlüssel/High-Entropy-Leaks.
- **Hot-Update- & Patch-Kanal-Erkennung (in `--profile auto`)**: Erkennt `project.manifest`, `version.manifest`, `hot-update`, `Addressables`-Remote-Kataloge, `AssetBundle`-Remote-URLs, `PatchDownloader` und `SteamAutoUpdate`, setzt `update_channel_detected: true` und empfiehlt HTTPS + Ed25519-Patch-Prüfung.
- **v0.8.8 Leseintegrität & Manifest-Prüfung**: Meldet explizit Inspection incomplete, wenn eine ausgewählte Projekt- oder Build-Datei gesperrt oder unlesbar ist, weist doppelte Basis-Manifestpfade in patch-check ab, reduziert Windows-Pfadabfragen und stellt den CI-macOS-Runner auf macos-14 um.
- **v0.8.8 Demo-Scope- und Unreleased-Content-Schutz (`grg demo-check` + Web UI + 15. Offline-MCP-Tool `grg_demo_check`)**: erstellt deterministische Allowlists mit `--init-allowlist`, blockiert versehentlich enthaltene Vollversions-Szenen, Skripte oder Assets (`DEMO_SCOPE_UNEXPECTED_FILE`, Exit-Code `2`), lehnt doppelte Pfade ab, listet `unchecked_mutable_paths` unter `--strict-hash` explizit auf, bricht bei gesperrten Dateien mit `Inspection incomplete` ab und behebt CI `macos-latest` sowie den Windows-Exklusivsperren-Test.

Game Release Guard nutzt standardmäßig **`--profile auto`** in der Go-CLI, Python-CLI, Offline-Web-UI (`grg ui`) und im lokalen Offline-stdio-MCP-Server (15 Tools), jederzeit manuell überschreibbar:

| Deployment-Profil | Flag (Alias `--mode`) | Auflösung & Zielarchitektur | Prüf- und Leitfaden-Fokus |
|---|---|---|---|
| **Auto-Erkennung** *(Standard)* | `--profile auto` | Schneller Nur-Lese-Scan nach Netzwerk-SDKs, Nicht-Localhost-Endpunkten und Patch-/Hot-Update-Kanälen (ignoriert harmlose Doku-URLs). | **0 Signale -> `offline`** (Singleplayer ohne Server); **>= 1 Signal -> `online`** (Multiplayer mit Server) inkl. `profile_detected_signals` und `update_channel_detected`. |
| **Singleplayer / Offline** *(Manuell)* | `--profile offline` | 100 % lokales Singleplayer-Spiel (kein Server nötig) | Lokale Build-Härtung: entfernt `.pdb`/`.map`/Inline-Source-Maps, hält Signaturschlüssel außerhalb des Pakets, nutzt treiberlose OS-Dateisperren und meldet verbliebene `localhost`/Staging-URLs (`OFFLINE_LEFTOVER_DEV_ENDPOINT`). Fordert niemals einen Server für Singleplayer-Spiele. |
| **Multiplayer / Mit Server** *(Manuell)* | `--profile online` | Online-, Koop- oder Backend-verbundenes Spiel | Alle lokalen Prüfungen plus Blockade von Klartext-`http://`/`ws://`-Endpunkten (`ONLINE_CLEARTEXT_ENDPOINT`) und TLS-Umgehungen (`ONLINE_INSECURE_TLS`), Prüfung auf Admin-Keys/`.env` im Client (`ONLINE_CLIENT_AUTHORITY_RISK`) und **Client-vs-Server-Autoritäts-Checkliste**. |

```shell
# 100 % Offline-Patch-Diff und Opt-in-Update-Prüfung:
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# Ein-Klick-Auto-Erkennung (--profile auto) & manuelle Auswahl:
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## Wie wir gegen Reverse Engineering (RE) verteidigen

Ausgehend von den vier häufigsten Reverse-Engineering- und Leak-Vektoren wendet Game Release Guard lokal und offline **vier gestaffelte Verteidigungsschichten** über fünf Game-Engines an, um die Kosten für Dekompilierung, Extraktion, Symbol-/Schlüssellecks und Manipulation zu erhöhen  -  bei transparenten Sicherheitsgrenzen:

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>Detaillierte 5-Engine-Verteidigungs- &amp; Sicherheitsgrenzen-Mindmap (Vektor-SVG, zum Einklappen klicken)</strong></summary>

![Game Release Guard Anti-Reverse-Engineering Defense Map](../../docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## 30-Sekunden-Schnellstart

**Nur KI-Leitfaden gewünscht? Lade das [komplette Skill-ZIP](../../downloads/game-release-guard-skill.zip) herunter und gib deinem Assistenten den [Universal-Prompt](#use-with-ai) unten. Kein Python erforderlich.**

**Lokal auf jedem System ohne Python starten (einzelnes 7–8-MB-Binary)?** Lade das native Binary für dein OS unter [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) herunter (`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`):

```shell
# Unter Windows grg-windows-amd64.exe doppelklicken für die lokale Web-UI, oder im Terminal ausführen:
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](../../docs/assets/webui-console-en.png)

Für das Legacy-Python-Toolkit ist ein vorhandenes **Python 3.10+** erforderlich (`tkinter` für die Tk-GUI); reine Standardbibliothek, kein `pip install`. Adapter zielen auf Windows / Steam; plattformübergreifende Go-Binaries und CI prüfen die Toolkit-Logik, ohne Game-Engines zu installieren.

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

Ehemals Steam Release Guard. Python-Paket und CLI bleiben aus Kompatibilitätsgründen `steam_release_guard`; bestehende Unity-Menü- und private Backup-Verzeichnisnamen bleiben ebenfalls erhalten.

Unter Windows öffnet ein Doppelklick auf `Launch.cmd` die GUI. Falls Python nicht gefunden wird, trage den Interpreter-Pfad in `.local/python-path.txt` ein oder setze die Prozessvariable `SRG_PYTHON`. Ersetze den Beispielpfad durch deine **Testkopie** und starte mit einer Vorschau:

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

Für ein echtes Projekt: Engine und Sync-Tools schließen → vollständiges Backup erstellen → verifizieren → in ein neues Verzeichnis wiederherstellen → auf dieser Kopie arbeiten. Jedes dateiverändernde `apply` verlangt weiterhin ein frisches, verifiziertes Backup außerhalb des Projekts; Fehler stoppen den Vorgang. Prüfe die Vorschau und genehmige Schreibvorgänge ausdrücklich; `--yes` allein ersetzt keine Freigabe. [Backup-Workflow](../../workflows/backup.md) · [Detaillierte Anleitung, Chinesisch](../../docs/USAGE.zh-CN.md)

<details>
<summary>Befehle für Backup, Prüfung und Wiederherstellung</summary>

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

Ersetze `BACKUP_ID` durch den vom Backup ausgegebenen Verzeichnisnamen. Zielverzeichnisse für Wiederherstellungen dürfen noch nicht existieren. Die drei `stage`-Verzeichnisse dürfen sich nicht überschneiden; Release- und private Symbolziele müssen neu oder leer sein. `audit` **schreibt HTML/JSON-Berichte**, selbst mit `--json`; ein reiner Lese-KI-Review sollte es nicht automatisch aufrufen. Build-Skripte werden nur erzeugt, nicht ausgeführt. Bestehende CLI-, GUI-, Berichts- und Rollback-Einstiege bleiben erhalten.

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [Paketprüfung](../../workflows/security-audit.md) · [Rollback & Bereinigung](../../workflows/rollback.md)  -  detaillierte Workflows liegen derzeit auf Chinesisch vor.
</details>

<a id="ai-skill"></a>
## AI Skill: Mit deinem bevorzugten Assistenten nutzen

**Ein Skill. Ein Prompt.** Jeder KI-Button unten führt zur selben universellen Anleitung. Nutze denselben Ansatz mit jedem anderen Assistenten, der Markdown lesen kann.

<p>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/deepseek.svg" width="144" height="34" alt="DeepSeek" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/claude-code.svg" width="144" height="34" alt="Claude Code" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/codex.svg" width="144" height="34" alt="OpenAI Codex" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/workbuddy.svg" width="144" height="34" alt="WorkBuddy" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/opencode.svg" width="144" height="34" alt="OpenCode" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/hermes.svg" width="144" height="34" alt="Hermes" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/antigravity.svg" width="144" height="34" alt="Antigravity" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/gemini.svg" width="144" height="34" alt="Gemini CLI" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/grok-build.svg" width="144" height="34" alt="Grok Build" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/kimi.svg" width="144" height="34" alt="Kimi CLI" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/cursor.svg" width="144" height="34" alt="Cursor" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/qwen.svg" width="144" height="34" alt="Qwen Code" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/qoder.svg" width="144" height="34" alt="Qoder CLI" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/copilot.svg" width="144" height="34" alt="GitHub Copilot" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/pi.svg" width="144" height="34" alt="Pi" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/kiro.svg" width="144" height="34" alt="Kiro CLI" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/kilo.svg" width="144" height="34" alt="Kilo" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/mistral-vibe.svg" width="144" height="34" alt="Mistral Vibe" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/reasonix.svg" width="144" height="34" alt="Reasonix" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/aider.svg" width="144" height="34" alt="Aider" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/devin.svg" width="144" height="34" alt="Devin" /></a>
  <a href="#use-with-ai"><img src="../../docs/assets/agents/trae.svg" width="144" height="34" alt="Trae" /></a>
</p>

<a id="use-with-ai"></a>
### In deine KI kopieren

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**Oder direkt herunterladen:** [Standalone Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

Das ZIP enthält den zweisprachigen Kern-Skill (`SKILL.md` / `SKILL.en.md`), zweisprachige Leitfäden für alle fünf Engines, die MIT + Commons Clause-Lizenz sowie Installations- und Beispielanleitungen: 17 Dateien, ganz ohne Python. Behalte den vollständigen Ordner bei. Die KI erkennt das Projekt und liest nur den jeweiligen Engine-Leitfaden. Ohne Internetzugang nutze den lokalen Ordner und bitte um Antworten auf Deutsch.

[中文使用说明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [Example prompts](../../skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## Lokales Offline-stdio-MCP (Abhängigkeitsfreie Standardbibliothek, kein Remote-Server)

Wenn MCP-Clients wie Claude Desktop, Cursor, Antigravity oder Codex **lokale Prüf- und Backup-Tools direkt aufrufen** sollen  -  ganz ohne Drittanbieterpakete  -  starte:

```shell
python -m steam_release_guard mcp
```

- **Protokoll**: Standard JSON-RPC 2.0 über stdio (unterstützt zeilengetrenntes `jsonl`- und `Content-Length`-Framing, MCP `2024-11-05` & `2025-03-26`, `2025-03-26`-JSON-RPC-Batching sowie Top-Level-JSON-RPC-Protokollfehler `-32602` für unbekannte Tools).
- **13 lokale Tools**: 11 Nur-Lese-Tools (`grg_plan`, `grg_audit`, `grg_security_inspect`, `grg_unity_inspect`, `grg_integrity_verify`, `grg_unreal_plan`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`, `grg_backup_verify`, `grg_read_chunk`) + 2 freigabegeschützte Schreib-Tools (`grg_backup`, `grg_stage`, standardmäßig `dry_run=true`, erfordern sowohl `dry_run=false` als auch `confirm=true` vor dem Schreiben).
- **32-KiB-Inline-Budget & Nur-Lese-Host-Lock-Bereich**: Keines der 11 Nur-Lese-Tools verändert geprüfte Projekt-/Build-Dateien oder legt HTML/JSON-Berichte an. Antworten über 32 KiB (32.768 UTF-8-Bytes) werden in einem begrenzten In-Memory-Sitzungs-LRU-Cache (max. 16 Einträge) vorgehalten und liefern eine kompakte Hülle mit `chunk_id`, damit Aufrufer vollständige Nachweise per `grg_read_chunk` paginieren können, ohne das Kontextfenster zu sprengen (Antworten ≤ 32 KiB bleiben unverändert). Um Dirty Reads bei parallelen Schreibvorgängen zu vermeiden, legt `grg_audit` beim ersten Aufruf die kooperative 0-Byte-Sperrdatei `writer.lock` in `SRG_LOCK_DIRECTORY` (Standard `<temp>/steam-release-guard-locks`) an.
- **Sicherheitsgrenze**: Rein offline, startet niemals Engine-Builds, gibt niemals Schlüssel aus und ändert niemals automatisch globale Client-Konfigurationen.

Beispiel-Konfiguration für MCP-Clients (empfohlen: direkt auf das **Zero-Python-Einzelbinary `grg`** verweisen; `python -B -m steam_release_guard mcp` bleibt unterstützt):

```json
{
  "mcpServers": {
    "game-release-guard": {
      "command": "D:/path/to/grg-windows-amd64.exe",
      "args": ["mcp"]
    }
  }
}
```

## Unity-Funktionen

- Der Unity-6-Editor-only-Einstieg wird unter `Assets/SteamReleaseGuard/Editor/` installiert. Die Installation ändert `PlayerSettings` nicht. Das Menü erstellt Windows-x64-IL2CPP-Builds ohne Development-, Script-Debugging- oder Profiler-Optionen.
- Geprüft wird ausschließlich der eigene Build-Pfad dieses Toolkits. Reguläre Builds, eigene Pipelines, Addressables und AssetBundles erfordern separate Integration. Benutzerdefinierte Build Profiles werden derzeit abgelehnt, damit Szenen- oder Einstellungsüberschreibungen nicht stillschweigend ignoriert werden.
- Einstellungen werden bei normalem Beenden wiederhergestellt; nach Absturz oder erzwungenem Abbruch manuell prüfen. Obfuz-Builds laufen nur auf einer aus einem verifizierten Vollbackup wiederhergestellten Kopie.
- Obfuz 4.0.0 nutzt explizite Typ- und Ausschlusslisten, behält Felder standardmäßig bei und sichert private Mappings sowie Assembly-Nachweise. String-/Kontrollflussschutz wird derzeit abgelehnt; Metadata-Verschlüsselung ist nicht implementiert.
- IL2CPP enthält weiterhin analysierbaren nativen Code, Strings und Metadaten. Lösche niemals `global-metadata.dat` oder erforderliche Laufzeit-Plugins.

## Unreal-Funktionen

- Die Basisanpassung setzt Shipping, schließt verteilte Debug-Dateien aus und prüft Einstellungen. GUID-/Quell-Engine-Zuordnungen gelten nicht als verifizierte Version. Plattform-Overrides, Target-Regeln und UAT-Logs müssen separat geprüft werden.
- Advanced Schema 2 wählt explizit `pak-only` oder `pak+iostore`, mit unabhängigen CryptoKeys-Schaltern, Schlüsselerhalt und Rollback. `iostore-only` ist für das aktuelle Windows/UAT-Profil unbestätigt und stoppt vor dem Schreiben. Schema 1 wird nicht automatisch migriert.
- Pak und IoStore besitzen unabhängige Prüfungen für Version, Hilfe-Argumente und Nachweise. UE 5.6 IoStoreUtilities nutzt den offiziellen `UnrealPak.exe IoStore`-Moduleinstieg. Fehlende Tools, inkompatible Versionen oder nicht unterstützte Parameter liefern NOT_VERIFIED.
- Die ältere Basisoption `--encrypt-pak-index` setzt `UsePakFile=True` bei Erhalt von `bUseIoStore`; prüfe diese Container-Änderung vor dem Einsatz. Indexverschlüsselung beweist weder Asset-Inhalts- noch IoStore-Verschlüsselung.
- Die AES-Prüfung kontrolliert nur vorhandenes 32-Byte-Schlüsselmaterial ungleich Null. Kodierungsprüfungen von Signaturfeldern beweisen kein gültiges RSA-Schlüsselpaar und keine gültige Signatur. Produktivschlüssel werden weder erzeugt noch rotiert; Vollverschlüsselung aller Assets wird nicht automatisch aktiviert.

## Godot, Cocos Creator und GameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.en.md): Das Zero-Python-Einzelbinary `grg` bietet nativ `godot scan`, `godot plan`, `godot build` (erfordert externen versionierten Ed25519-Signaturschlüssel, unterstützt PCK-v3/v4-Export, Probes und `--gdmaim-archive` GDMaim-0.4.0-Symbolobfuskierung), `godot pck-inspect`, `godot verify` (groß-/kleinschreibungssensitive Datei- und Unterverzeichnisprüfung ausschließlich gegen einen externen vertrauenswürdigen öffentlichen Schlüssel) sowie Zero-DLL-`godot launch` (erneute Prüfung aller Dateien und Unterverzeichnisse unmittelbar vor Start und nach Beenden) nebst Nur-Lese-MCP `grg_godot_scan`. **Restrisiko**: OS-Handle-Locks (`FILE_SHARE_READ` unter Windows / `O_NOFOLLOW` unter Unix) verhindern Ändern, Löschen oder Umbenennen signierter Manifest-Dateien zur Laufzeit, können jedoch nicht verhindern, dass ein anderer Prozess neue Dateien oder Unterverzeichnisse in einem benutzerschreibbaren Ordner anlegt; Produktionsreleases sollten in einem für Standardbenutzer nicht beschreibbaren Verzeichnis installiert werden (z. B. `Program Files` / SteamApps mit Standard-OS-Rechten). Benutzerdefinierte 3D-AES-256-Exporttemplate-Kompilierung und der 57-KB-C-Win64-Launcher verbleiben im kompatiblen Python-Modul `python -m steam_release_guard.protection.godot`. GDScript-Tokens/Kompression sind keine Verschlüsselung; der Kaltcache-Erststart bleibt `NOT_VERIFIED`.
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.en.md): Zero-Python `grg cocos scan <project> [--build <dir>]` (unterstützt `<project>/build/<target>` und externe Verzeichnisse) + MCP `grg_cocos_scan` + AI-Skill-Leitfaden; liest `package.json#creator.version` (nicht App-`version`), prüft `cc/env`-Guards, Hoch-Entropie-Literale, Klartext-`http://`-Hot-Update-URLs, Leaks von `script-backup`/`.map`/Inline-`sourceMappingURL=data:`/`settings.json` `debug=true`/`.env`/`.pdb`/`.git` und trennt Native-`.jsc`- von Web-Builds. Live verifiziert an Positiv-/Negativ-Builds der Cocos-Creator-`3.8.8`-IDE.
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.en.md): Zero-Python `grg gamemaker scan <project-or-yyp> [--build <dir>]` + MCP `grg_gamemaker_scan` + AI-Skill-Leitfaden; parst `.yyp` mit nachgestellten Kommas, unterscheidet `IDEVersion` von Runtime, meldet `debug_mode`/`code_is_compiled()`/Hoch-Entropie/Secrets und riskante `datafiles/` (`Included Files`) und prüft gepackte `data.win`/`game.unx`-IFF-`FORM`-Chunks auf VM- vs. YYC-Indikatoren (native Kompilierung ist keine Verschlüsselung). Live verifiziert an einem echten GameMaker-`2024.14.4.222`-`.yyp`-Projekt (Kompilieren von `data.win` erfordert IDE-Kontoanmeldung).

Echte Cocos-Creator-`3.8.8`-IDE-Positiv-/Negativ-Builds und echte GameMaker-`2024.14.4.222`-`.yyp`-Scans wurden verifiziert; keine der beiden Engines liefert einen lokalen automatischen Verschlüsseler, und das Kompilieren von `data.win` in der GameMaker-IDE setzt eine authentifizierte IDE-Anmeldung voraus.

<a id="advanced"></a>
## Erweiterter Schutz: Fähigkeiten und Status

<a id="status"></a>
**Implemented** = Code vorhanden; **Tested** = konkreter Prüfumfang getestet; **Not Verified** = Nachweise fehlen; **Not Implemented** = Funktion fehlt. Implementierung, Tests und Schutzwirkung sind getrennte Aussagen.

| Fähigkeit | Implementiert / getestet | Unbestätigt / nicht vorhanden |
|---|---|---|
| Backup, Transaktionen, Rollback, CLI / GUI | **Implemented · Tested**: synthetische Projekte, Fehlerwiederherstellung, echte Tk-Callbacks; echtes Unity-6-Backup/Restore/Rollback verifiziert | Keine Garantie bei Stromausfall, externen Abhängigkeiten oder Host-übergreifender Wiederherstellung |
| Lokaler zweisprachiger MCP-Server (Go & Python, 15 Tools) | **Implemented · Tested**: JSON-RPC 2.0 `jsonl` & `Content-Length`, alle 15 Tools (inkl. `grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk`), 32-KiB-Inline-Budget + 16-Einträge-LRU-Sitzungspaginierung, `--lang bilingual/zh/en`-Beschreibungen, Zustimmungs-Gate-Ablehnung und Manipulationserkennung | Ändert niemals globale Client-Configs; keine automatischen Engine-Builds oder Uploads |
| Godot 4.6.3 / 4.7.2 Programmschutz (Natives `grg` + Legacy M1–M3) | **Implemented · Tested**: Zero-Python-`grg` an einem echten 3D-Godot-4.7.2-Spiel verifiziert mit GDMaim-0.4.0-Obfuskierung (177 umbenannte Symbole), externer versionierter Ed25519-Signatur/Prüfung und Zero-DLL-Handle-gesperrtem `grg godot launch` samt Manipulationsablehnung; Legacy-Python M1–M3 behält 5398/5398 Regeln, AES-256-3D-Template-Kompilierung, Roh-Art/`.ctex`/`.import`-Ausschluss und 57-KB-C-Launcher | **Not Verified**: Kaltcache-Erststart-Performance, realer verschlüsselter PCK-Export (Zero-Python-Pfad), Nicht-Windows-Laufzeit; **Restrisiko**: Handle-Locks stoppen Ändern/Löschen/Umbenennen signierter Dateien, aber nicht das Anlegen neuer Dateien in benutzerschreibbaren Ordnern (Produktion in schreibgeschütztem Verzeichnis installieren) |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` Ende-zu-Ende | **Implemented · Tested (zwei Builds getrennt ausgewiesen)**: (1) der frühere Build `staged-obfuz-il2cpp-v2` bestand den 3-Runden-`1600x900`-Live-Gameplay-Smoke-Test (**`148/148` Checks, `20.613` Frames, 18 Screenshots**); (2) der fixierte `unity-build`-Beleg bestätigte `exit 0` (`66.7s`), `4/4` umbenannte ausgewählte Geschäftsklassen (`+0,17 %` Metadata / `+0,21 %` DLL) sowie `23/26` byte-identische Laufzeitdateien zu `staged-obfuz-il2cpp-v2` (inklusive Haupt-`.exe`, `GameAssembly.dll` und `global-metadata.dat`), plus `stage`, 3-Fälle-Manipulationsablehnung (`audit` / `unity-inspect` / `security-inspect` / `integrity`) und `rollback` | **Not Verified**: ein eigener automatisierter Smoke-Test für den fixierten `unity-build` bleibt `NOT_VERIFIED`; **Ehrliche Grenze**: konservative Allowlist setzt standardmäßig `applyToNestedTypes="0"`, sodass verschachtelte C#-Lambda-Closure-Typen (`<>c`/`<>c__DisplayClass*`) und deren Methodennamen in `global-metadata.dat` verbleiben; **Not Implemented**: Metadata-Verschlüsselung, String-/Kontrollflussobfuskierung |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**: statische & Konfigurationsregeln verifiziert (UE-5.6-Schema-2-Richtlinie, Schlüsselerhalt, Fail-Closed ohne Engine, Rollback, MCP- & Skill-Spezifikation) | **Not Verified**: echtes UE5-Packaging, Verschlüsselung/Signatur, Ressourcenladen, DLCs und Patches (offen für reale Engine-Verifizierung durch die UE-Community) |
| A/B/C-Asset-Klassifizierung | **Implemented · Tested**: Klassifizierung und Kostenhinweise | **Not Implemented**: automatisches Chunking, stufenweise Verschlüsselung, Loader-Umschreibung |
| Integritäts- / DRM-Artefakte | **Implemented · Tested**: SHA256, externer vertrauenswürdiger Pin, Build-ID, 3-Fälle-Manipulationsablehnung und PE-Prüfungen | **Not Implemented**: automatische In-Game-Integration; **Not Verified**: Steam Wrapper / Test-Branch |
| Client-Sicherheit & Release-Hygiene-Audit (Anti-REA P0) | **Implemented · Tested**: Shannon-Entropie-Secret-Screening (`H >= 4.0` Bits/Zeichen, Werte geschwärzt), universelle Release-Ordner-Leak-Prüfungen (`.map`, Inline-`sourceMappingURL=data:`, `.env`, `.pdb`, `.dSYM`, `.git`) und Nur-Lese-`recon_exposure`-Zusammenfassung | Nur Heuristiken und statische Expositionszählungen; kein erfundener 0–100-Score, beweist weder Serversicherheit noch Erreichbarkeit |
| Cocos Creator (`3.8.8`) Nativer Nur-Lese-Scan + Skill | **Implemented · Tested**: echter Positiv-/Negativ-Build-Kontrast in Cocos Creator `3.8.8` IDE (`13` `.map` / `26.10 MiB` (`27,368,268 B`) / `895` wiederherstellbare Quelldateien → `0`), direkter `<project>/build/<target>`-Scan, Blockierung von `script-backup`/Inline-SourceMap/`settings.json` und MCP `grg_cocos_scan` | **Not Implemented**: lokaler automatischer Verschlüsselungsadapter; **Not Verified**: native `.jsc`-Laufzeit auf Android/iOS-Geräten |
| GameMaker (`2024.14.4.222`) Nativer Nur-Lese-Scan + Skill | **Implemented · Tested**: echter Scan eines GameMaker-`2024.14.4.222`-`.yyp`-Projekts verifiziert (tolerantes JSON, GML-Hooks, `datafiles/`-Blockierung), plus synthetische `data.win`-IFF-VM/YYC-Tests und MCP `grg_gamemaker_scan` | **Not Implemented**: lokaler automatischer Verschlüsselungsadapter; **Not Verified**: Live-IDE-Kompilierung von `data.win` / YYC (erfordert authentifizierten GameMaker-IDE-Login) |

Erweiterte Operationen erfordern explizite `advanced`-Befehle; die Basisanpassung der GUI führt sie standardmäßig nicht aus. [P3-Workflow](../../workflows/advanced-protection.md) · [Drittanbieterquellen & Lizenzen](../../docs/P3-REVIEW.md) · [Metadata-Grenzen](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## Sicherheitsgrenzen

**Konfiguration ≠ Build-Artefakte ≠ Laufzeitverhalten.** Exit-Code 0, Dateierweiterungen, Shipping, IL2CPP, Kompression oder Indexverschlüsselung sind kein Beweis für Unknackbarkeit. `REVIEW` / `NOT_VERIFIED` werden niemals zu PASS. `RECORDED_PASS` verknüpft lediglich eine Deklaration mit Nachweisdateien und ersetzt keine unabhängige Laufzeitabnahme.

- **Einzelspieler-Offline-Standard vs Mehrspieler-Grenze**: `grg` richtet sich standardmäßig an **100% lokale Offline-Einzelspieler-Builds (kein Spieleserver erforderlich)** mit Fokus auf Build-Hygiene, externe Signaturschlüssel, gezielte Verschleierung/Verschlüsselung und treiberlose OS-Dateisperren. Erst bei explizitem `--profile online` werden Client-Server-Grenz- und TLS-Prüfungen aktiviert (wichtige Transaktionen, Belohnungen, Berechtigungen und Abrechnungen gehören auf einen vertrauenswürdigen Server). Dies ist kein Anti-Cheat, kein universeller Asset-Verschlüsseler und keine Anti-Piraterie-Garantie.
- Lokale Vorgänge laden keine Projekte hoch. Prüfe Datenrichtlinien von Cloud-KIs sowie Drittanbieter-Engines/Plugins gesondert. Der Skill ist weder Offline-Isolation noch Berechtigungs-Sandbox.
- **Steam DRM ist eine ausdrückliche Ausnahme**: `scripts/Invoke-SteamDrm.ps1` lädt die EXE zu Valve hoch und erfordert explizite Freigabe plus `-AcknowledgeExecutableUpload`. Die Original-EXE bleibt erhalten; es erfolgt kein Depot-Upload und keine Veröffentlichung. Online-/Offline-Verhalten und eine frische Test-Branch-Installation müssen weiterhin getestet werden.
- Halte Backups, Logs, Berichte, Mappings, Symbole und Crypto.json privat und außerhalb des Depots. Backups sind im Ruhezustand nicht verschlüsselt. Berichte enthalten keine Schlüsselwerte, doch auch Pfade können vertraulich sein.
- Vollbackups erfassen versteckte Dateien, `.git`, Caches und Builds im Projekt, nicht jedoch externe Abhängigkeiten/Spielstände/Engines. Links/Junctions werden abgelehnt; ACLs, Alternate Data Streams und weitere Dateisystem-Metadaten sind nicht garantiert. Wiederherstellung erstellt stets nur ein neues Verzeichnis.
- Unbekannte Dateien werden nicht gelöscht und Schlüssel nicht verändert. Konflikte, Korruption oder INCOMPLETE-Zustände müssen den Vorgang anhalten; Rollback überschreibt spätere Änderungen niemals gewaltsam. Staging benötigt Hardlink-Unterstützung, Cleanup verarbeitet nur verifizierte fehlgeschlagene Kopien und Fortsetzen wird nicht unterstützt. Lokale Sperren stoppen keine externen Editoren und koordinieren keine Netzlaufwerke oder Mehrhost-Zugriffe.
- „Ein Klick“ umfasst keine Engine-Installation, Kompatibilitätsnachweise, Steam-Uploads oder Freigaben. Spielstände, Reflection, Netzwerk, DLCs, Patches und Performance erfordern reale Build-Tests.

[Sicherheitsrichtlinie](../../SECURITY.md) · [Vollständige Betriebsgrenzen, Chinesisch](../../docs/USAGE.zh-CN.md) · [Manuelle Release-Checkliste](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## Tests und Validierung

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

Die CI deckt **Windows / Linux × Python 3.10 / 3.12** ab: Verhalten, Backup-Wiederherstellung, Transaktionen, dokumentierte Befehle und Modulkompilierung. Windows prüft zusätzlich die PowerShell-Syntax. Headless-Linux überspringt GUI- und Windows-Dateisperrtests; die Windows-CI führt sie aus. Die lokale Windows-10-Umgebung überspringt den bestehenden Symlink-Test ohne entsprechende Berechtigungen.

PR #2 und der aktualisierte PR #1 haben ihre Matrizen bestanden. Den aktuellen Commit-Status zeigen der Live-Badge und [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions). Synthetische Fixtures sind keine echten Spiele; API-Kompilierung ist kein Engine-Build und kein Laufzeittest. Es wurde noch kein Stable-Release veröffentlicht.

[Fünf-Engine-Skill-Validierung](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [P0-Nachweise](../../docs/P0-ACCEPTANCE-20261125.md) · [Backup-Nachweise](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [P3-Nachweise](../../docs/P3-VALIDATION.md) · [Skill-Nachweise](../../docs/SKILL-VALIDATION-20261125.md)

## Repository-Struktur

```text
steam_release_guard/        CLI, GUI, MCP server, backup, transactions
  mcp_server.py             Zero-dependency local MCP stdio server (15 tools, 32 KiB pagination)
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

## Lizenz

[MIT + Commons Clause](../../LICENSE). Frei nutzbar, kopierbar und anpassbar, einschließlich kommerzieller Spieleentwicklung und Release-Pipelines; Spiele, die du mit diesem Tool erstellst und auslieferst, darfst du frei verkaufen. Nicht gestattet ist der Verkauf der Software selbst, einschließlich kostenpflichtiger Hosting- oder Support-Dienste. Releases bis einschließlich v0.8.5 wurden ausschließlich unter der MIT-Lizenz veröffentlicht; die Commons Clause gilt ab dem nächsten Release. Für Drittanbieter-Engines, SDKs und Protektoren gelten deren eigene Lizenzbedingungen. Dieses Repository verteilt keine kommerziellen Protektoren oder Engine-Binaries. [Quellenverzeichnis](../../docs/SOURCES.md)

Unity, Unreal und Steam sind Marken ihrer jeweiligen Eigentümer. Dieses Projekt steht in keiner Verbindung zu ihnen und wird nicht von ihnen unterstützt.

## Mitwirken und Feedback

Minimale synthetische Reproduktionen, Dokumentationsverbesserungen und versionierte Kompatibilitätsnachweise sind willkommen. Lies [CONTRIBUTING.md](../../CONTRIBUTING.md); bewahre bestehende Tests, Backup/Rollback und Nachweisgrenzen. Für Fragen, Ideen und Austausch besuche [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) oder [BoBopig Dev Lab auf Discord](https://discord.gg/u9CmGFhzvc). Entferne Quellcode, Assets, Geheimnisse und personenbezogene Daten, bevor du ein [Issue eröffnest](https://github.com/huangzhuzhu75-bit/game-release-guard/issues), und beachte [SECURITY.md](../../SECURITY.md) für Sicherheitsmeldungen.

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · **Deutsch** · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)
