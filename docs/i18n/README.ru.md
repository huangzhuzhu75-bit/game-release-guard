<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · **Русский** · [العربية](README.ar.md) · [हिन्दी](README.hi.md)

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>Защищайте свою игру. С первого дня разработки.</p>
<p align="center">Трёхуровневая защита релизов для Unity, Unreal, Godot, Cocos Creator и GameMaker: <strong>локальный CLI/GUI-инструментарий + AI Skill для пяти движков + локальный MCP-сервер без зависимостей</strong>.</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · Единый нативный бинарник без Python для всех пяти движков (`grg`) + двуязычная офлайн-консоль + двуязычный AI Skill для пяти движков (17 файлов) + двуязычный локальный MCP-сервер на 15 инструментов (пагинация с бюджетом 32 KiB против переполнения контекста, полный паритет Go и Python).** Скачайте один нативный исполняемый файл (Windows / macOS Apple Silicon & Intel / Linux, ~7–8 МБ, без Python и внешних DLL), чтобы открыть тёмный офлайн Web UI (только loopback `127.0.0.1`, защита CSRF-токеном, мгновенное переключение ZH/EN, 5 рабочих областей для всех пяти движков), запускать полные CLI-сценарии (Unity 6, Unreal 5, Godot 4.x `scan/plan/build/verify/launch/pck-inspect`, **Cocos Creator 3.x/4.x `cocos scan`** с поддержкой пути `<project>/build/<target>`, **GameMaker `gamemaker scan`**, аудит секретов по энтропии Шеннона и гигиены сборок со сводкой `recon_exposure`, `build-script`, `audit --report-dir` и восстановление резервных копий schema-2) или подключить двуязычный локальный MCP-сервер на 15 инструментов (`grg mcp [--lang bilingual|zh|en]` и совместимый `python -m steam_release_guard mcp`, оба на 13 инструментах и `0.8.8` с бюджетом 32 KiB и пагинацией `grg_read_chunk`); сборка кастомных шаблонов экспорта Godot с AES из исходников по-прежнему доступна через совместимый Python-конвейер. Готовые бинарники доступны в [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases), исходный код доступен в [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) или Git.

[Архитектура Anti-RE](#anti-re) · [Быстрый старт](#quick-start) · [Установка Skill](#ai-skill) · [Локальный MCP-сервер](#local-mcp) · [Возможности и статус](#advanced) · [Границы безопасности](#boundaries) · [Доказательства](#validation)

## Основные возможности (Три линии поставки)

| Линия поставки / Функция | Что предоставляет |
|---|---|
| **1. Релизный инструментарий (`grg` без Python + совместимый Python CLI/GUI)** | Резервное копирование, восстановление, адаптация конфигов, отделение символов, аудит и откат для Unity 6 и Unreal 5; **нативная защита Godot 4.6.3 / 4.7.2** (`grg godot scan/plan/build/verify/launch/pck-inspect`: обфускация символов GDMaim 0.4.0, PCK v3/v4, внешняя версионированная подпись/проверка Ed25519 и запуск после проверки с блокировкой файловых дескрипторов; Python-ветка сохраняет сборку 3D AES-256 шаблонов и C-лаунчер на 57 КБ). |
| **2. Двуязычный автономный AI Skill для пяти движков** | Единая папка [Skill ZIP](../../downloads/game-release-guard-skill.zip) (17 файлов, без Python, полные `SKILL.md` / `SKILL.en.md` + двуязычные руководства для всех 5 движков) для многоязычной безопасной разработки, аудита «только чтение» и согласованного усиления защиты. |
| **3. Локальный двуязычный MCP-сервер без зависимостей (15 инструментов)** | Нативный `grg mcp [--lang bilingual\|zh\|en]` (без Python) и совместимый `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` полностью синхронизированы (15 инструментов, `0.8.8`), по умолчанию с EN/ZH описаниями (11 инструментов только для чтения с бюджетом 32 KiB и сеансовой LRU-пагинацией `grg_read_chunk` + 2 инструмента записи с двойным подтверждением `dry_run=false` + `confirm=true`). |
| **Нативный read-only аудит + Skill для Cocos Creator и GameMaker** | Нативные `grg cocos scan` / `grg gamemaker scan` и MCP `grg_cocos_scan` / `grg_gamemaker_scan` (версия Creator, `cc/env`, утечки `script-backup`, граница Native JSC/Web, `.yyp`, `Included Files` и проверка IFF-секций VM/YYC в `data.win`) + руководство AI Skill; локальный автоматический шифратор не предоставляется. |

**Каждую линию можно использовать отдельно или вместе.** AI Skill и единый бинарник `grg` (CLI / офлайн Web UI / MCP) не требуют Python; совместимому Python-инструментарию нужен Python 3.10+.

<a id="setup-ai"></a>
## Новое в v0.8.8: Подключение ИИ в один клик (`grg setup-ai`) + автотриггер Skill на 9 языках

Одного бинарного файла `grg` достаточно для настройки **Claude Code, Cursor, OpenAI Codex и Antigravity / OpenClaw (`~/.agents`)** (все 17 файлов Skill встроены прямо в бинарник, дополнительный ZIP не нужен):
- **Естественный автотриггер на 9 языках (`SKILL.md`)**: Автоматически срабатывает на русском, английском, китайском, японском, корейском, испанском, французском, немецком и португальском при запросах о защите, обфускации и очистке `.pdb`/`.map` перед релизом в Steam или itch.
- **По умолчанию 100% предпросмотр без записи (`--apply` явно)**: `grg setup-ai` по умолчанию не меняет ни одного файла; с `--apply` создает резервную копию `.bak` с отметкой времени и безопасно добавляет только `"game-release-guard"` в локальный офлайн stdio MCP (также доступно во вкладке **AI Setup** в `grg ui`).

```shell
./grg setup-ai          # Предпросмотр без записи (0 измененных файлов)
./grg setup-ai --apply  # Установка встроенного Skill и безопасное слияние локального stdio MCP с .bak
```

<a id="deployment-profiles"></a>
## Новое в v0.8.8: Обнаружение обновлений и патчей + Автоопределение (`--profile auto`, по умолчанию)

В `v0.8.8` добавлены 3 уровня обнаружения обновлений и патчей при сохранении 100% офлайн-режима по умолчанию и нулевой телеметрии:
- **Добровольная проверка обновлений (`grg update-check` + кнопка «Check Updates» в Web UI)**: Никогда не выходит в сеть при запуске. Только по явному запросу проверяет GitHub Releases API (таймаут 5 с, поддержка `HTTP_PROXY`/`HTTPS_PROXY`) и возвращает `UP_TO_DATE`, `UPDATE_AVAILABLE` или `OFFLINE`.
- **100% офлайн-сравнение патчей сборки (`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI и локальный офлайн stdio MCP `grg_patch_check`)**: Сравнивает по SHA-256 новую сборку с предыдущим каталогом или JSON-манифестом, показывает добавленные/измененные/удаленные файлы, разницу в байтах, `re_seal_required` и блокирует вновь попавшие `.pdb`/`.map`/`.env`/приватные ключи/высокоэнтропийные утечки.
- **Распознавание каналов патчей и hot-update (внутри `--profile auto`)**: Определяет `project.manifest`, `version.manifest`, `hot-update`, удаленные каталоги `Addressables`, удаленные URL `AssetBundle`, `PatchDownloader` и `SteamAutoUpdate`, выставляет `update_channel_detected: true` и рекомендует HTTPS + проверку подписи Ed25519.
- **v0.8.8 Контроль чтения и проверка манифестов**: явно возвращает ошибку Inspection incomplete, если выбранный файл заблокирован или недоступен для чтения, отклоняет дублирующиеся пути в базовом манифесте patch-check, сокращает проверки путей в Windows и переводит macOS-раннер CI на macos-14.
- **v0.8.8 Защита границ Demo-сборки от утечки невыпущенного контента (`grg demo-check` + Web UI + 15-й офлайн MCP-инструмент `grg_demo_check`)**: создает детерминированный allowlist через `--init-allowlist`, блокирует неожиданные сцены, скрипты и ассеты полной версии (`DEMO_SCOPE_UNEXPECTED_FILE`, код выхода `2`), отклоняет дублирующиеся пути, явно выводит `unchecked_mutable_paths` при `--strict-hash`, завершается с `Inspection incomplete` на заблокированных файлах и исправляет CI `macos-latest` и тест эксклюзивной блокировки Windows.

Game Release Guard по умолчанию использует **`--profile auto`** в Go CLI, Python CLI, офлайн Web UI (`grg ui`) и локальном офлайн stdio MCP-сервере (15 инструментов), сохраняя мгновенное ручное переопределение:

| Профиль развертывания | Флаг (синоним `--mode`) | Как определяется | Фокус проверок и рекомендаций |
|---|---|---|---|
| **Автоопределение** *(По умолчанию)* | `--profile auto` | Быстрое сканирование только для чтения сетевых SDK, нелокальных эндпоинтов и каналов патчей/hot-update (игнорируя безопасные URL документации). | **0 сигналов -> `offline`** (одиночная игра без сервера); **>= 1 сигнала -> `online`** (мультиплеер с сервером) с `profile_detected_signals` и `update_channel_detected`. |
| **Одиночная / Офлайн** *(Вручную)* | `--profile offline` | 100% локальная одиночная игра (сервер не нужен) | Локальное укрепление сборки: удаление `.pdb`/`.map`/inline source maps, хранение ключей подписи вне пакета, файловые блокировки ОС без драйверов и проверка остаточных URL `localhost`/staging (`OFFLINE_LEFTOVER_DEV_ENDPOINT`). Никогда не советует переносить логику на сервер. |
| **Мультиплеер / С сервером** *(Вручную)* | `--profile online` | Сетевая, кооперативная или серверная игра | Все локальные проверки плюс блокировка открытых `http://`/`ws://` эндпоинтов (`ONLINE_CLEARTEXT_ENDPOINT`) и обхода проверки TLS (`ONLINE_INSECURE_TLS`), выявление админ-ключей и `.env` в клиенте (`ONLINE_CLIENT_AUTHORITY_RISK`) и **чек-лист границ Клиент vs Сервер**. |

```shell
# 100% офлайн-проверка патча и добровольная проверка обновлений:
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# Автоопределение (--profile auto) и ручной выбор:
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## Как мы противодействуем реверс-инжинирингу (RE)

Исходя из четырёх наиболее частых векторов реверс-инжиниринга и утечек, Game Release Guard локально и офлайн применяет **четыре эшелонированных уровня защиты** для пяти игровых движков, повышая стоимость декомпиляции, распаковки, утечки символов/ключей и подмены файлов  -  при полной прозрачности границ безопасности:

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>Подробная карта защиты 5 движков и границ безопасности (векторный SVG, нажмите для сворачивания)</strong></summary>

![Game Release Guard Anti-Reverse-Engineering Defense Map](../../docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## Быстрый старт за 30 секунд

**Нужны только инструкции для ИИ? Скачайте [полный Skill ZIP](../../downloads/game-release-guard-skill.zip) и передайте ассистенту [универсальный промпт](#use-with-ai) ниже. Python не требуется.**

**Хотите запускать локально на любой ОС без Python (один бинарник 7–8 МБ)?** Скачайте нативный файл для вашей системы из [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) (`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`):

```shell
# На Windows дважды кликните grg-windows-amd64.exe для локального Web UI, или запустите в терминале:
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](../../docs/assets/webui-console-en.png)

Для использования совместимого Python-инструментария потребуется установленный **Python 3.10+** (`tkinter` для Tk GUI); используется только стандартная библиотека, без `pip install`. Адаптеры ориентированы на Windows / Steam; кроссплатформенные Go-бинарники и CI проверяют логику инструмента без установки игровых движков.

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

Ранее проект назывался Steam Release Guard. Для совместимости имя Python-пакета и CLI остаётся `steam_release_guard`, а также сохраняются существующее меню Unity и имена приватных каталогов резервных копий.

В Windows можно открыть GUI двойным щелчком по `Launch.cmd`. Если Python не найден, укажите путь к интерпретатору в `.local/python-path.txt` или переменной среды `SRG_PYTHON`. Замените путь в примере на собственную **тестовую копию** и сначала выполните предпросмотр:

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

Для реального проекта: закройте движок и инструменты синхронизации → создайте полную резервную копию → проверьте её → восстановите в новый каталог → работайте с копией. Каждый `apply`, изменяющий файлы, требует свежей проверенной резервной копии вне проекта; любая ошибка останавливает операцию. Просмотрите предпросмотр и явно подтвердите запись; сам флаг `--yes` не является автоматическим разрешением. [Сценарий резервного копирования](../../workflows/backup.md) · [Подробное руководство, китайский](../../docs/USAGE.zh-CN.md)

<details>
<summary>Команды резервного копирования, проверки и восстановления</summary>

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

Замените `BACKUP_ID` на реальное имя каталога, возвращённое командой резервного копирования. Целевой каталог восстановления не должен существовать. Три каталога `stage` не должны пересекаться; каталоги релиза и приватных символов должны быть новыми или пустыми. `audit` **записывает HTML/JSON-отчёты**, даже с `--json`; ИИ-проверка в режиме «только чтение» не должна запускать его автоматически. Скрипты сборки только генерируются, но не выполняются. Все прежние точки входа CLI, GUI, отчётов и отката сохранены.

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [Проверка пакета](../../workflows/security-audit.md) · [Откат и очистка](../../workflows/rollback.md)  -  подробные руководства пока доступны на китайском языке.
</details>

<a id="ai-skill"></a>
## AI Skill: используйте с вашим ИИ-ассистентом

**Один Skill. Один промпт.** Каждая кнопка ИИ ниже ведёт к одним и тем же универсальным инструкциям. Используйте тот же подход с любым ассистентом, читающим Markdown.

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
### Скопируйте вашему ИИ

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**Или скачайте напрямую:** [Автономный Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

Архив ZIP включает двуязычный базовый Skill (`SKILL.md` / `SKILL.en.md`), двуязычные руководства по всем пяти движкам, лицензию MIT + Commons Clause и инструкции по установке/примерам: 17 файлов, без Python. Сохраняйте папку целиком. ИИ определит проект и прочитает только руководство нужного движка. Без интернета передайте локальную папку и попросите отвечать на русском языке.

[中文使用说明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [Example prompts](../../skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## Локальный офлайн stdio MCP (только стандартная библиотека, не удалённый сервер)

Чтобы MCP-клиенты вроде Claude Desktop, Cursor, Antigravity или Codex могли **напрямую вызывать локальные инструменты проверки и резервного копирования** без сторонних пакетов, запустите:

```shell
python -m steam_release_guard mcp
```

- **Протокол**: стандартный JSON-RPC 2.0 поверх stdio (поддержка `jsonl` с разделителем перевода строки и `Content-Length`, MCP `2024-11-05` и `2025-03-26`, пакетные запросы JSON-RPC `2025-03-26` и ошибка протокола верхнего уровня `-32602` для неизвестных инструментов).
- **13 локальных инструментов**: 11 инструментов только для чтения (`grg_plan`, `grg_audit`, `grg_security_inspect`, `grg_unity_inspect`, `grg_integrity_verify`, `grg_unreal_plan`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`, `grg_backup_verify`, `grg_read_chunk`) + 2 инструмента записи с двойным подтверждением (`grg_backup`, `grg_stage`, по умолчанию `dry_run=true`, для записи требуются одновременно `dry_run=false` и `confirm=true`).
- **Бюджет 32 KiB и область кооперативной блокировки**: ни один из 11 read-only инструментов не меняет проверяемые файлы и не создаёт HTML/JSON-отчёты. Ответы свыше 32 KiB (32 768 байт UTF-8) сохраняются в ограниченном LRU-кэше сеанса в памяти (макс. 16 записей) и возвращают компактную обёртку с `chunk_id` для постраничного чтения через `grg_read_chunk` без переполнения контекста (ответы ≤ 32 KiB возвращаются как есть). Чтобы избежать грязного чтения при параллельной записи, `grg_audit` при первом вызове создаёт кооперативный 0-байтовый файл блокировки `writer.lock` в `SRG_LOCK_DIRECTORY` (по умолчанию `<temp>/steam-release-guard-locks`).
- **Граница безопасности**: только офлайн, никогда не запускает сборки движка, не выводит ключи и не правит глобальные конфиги клиентов автоматически.

Пример конфигурации MCP-клиента (рекомендуется указывать напрямую **единый бинарник без Python `grg`**; `python -B -m steam_release_guard mcp` также поддерживается):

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

## Возможности для Unity

- Editor-only точка входа для Unity 6 устанавливается в `Assets/SteamReleaseGuard/Editor/`. Установка не изменяет `PlayerSettings`. Специальное меню собирает Windows x64 IL2CPP без опций Development, отладки скриптов и Profiler.
- Проверяется только собственный путь сборки данного инструмента. Обычный Build, кастомные пайплайны, Addressables и AssetBundles требуют отдельной интеграции. Кастомные Build Profiles сейчас отклоняются, чтобы не проигнорировать незаметно сцены или переопределения настроек.
- При штатном завершении настройки восстанавливаются; после сбоя или принудительного закрытия проверьте их вручную. Сборки с Obfuz выполняются только на копии, восстановленной из проверенного полного бэкапа.
- Obfuz 4.0.0 использует явные списки типов и исключений, по умолчанию сохраняет поля и записывает приватные маппинги и доказательства сборок. Защита строк и потока управления пока отклоняется; шифрование metadata не реализовано.
- В IL2CPP всё равно остаются анализируемый нативный код, строки и метаданные. Не удаляйте `global-metadata.dat` и обязательные плагины времени выполнения.

## Возможности для Unreal

- Базовая адаптация включает конфигурацию Shipping, исключает распространяемые отладочные файлы и проверяет настройки. Привязка по GUID/исходникам движка не считается подтверждённой версией. Переопределения платформ, Target-правила и логи UAT требуют отдельной проверки.
- Расширенная схема 2 явно выбирает `pak-only` или `pak+iostore`, с независимыми переключателями CryptoKeys, сохранением ключей и откатом. Режим `iostore-only` не проверен для текущего профиля Windows/UAT и останавливается до записи. Схема 1 не мигрируется автоматически.
- Pak и IoStore имеют независимые проверки версии, аргументов справки и доказательств. UE 5.6 IoStoreUtilities использует официальную точку входа модуля `UnrealPak.exe IoStore`. Отсутствующие утилиты, несовместимые версии или неподдерживаемые флаги дают NOT_VERIFIED.
- Устаревший базовый флаг `--encrypt-pak-index` устанавливает `UsePakFile=True` при сохранении `bUseIoStore`; проверьте это изменение контейнера до применения. Шифрование индекса не равно шифрованию содержимого ассетов или IoStore.
- Проверка AES валидирует только наличие существующего ненулевого 32-байтового ключа. Проверка кодирования полей подписи не доказывает валидность пары ключей RSA или подписи. Боевые ключи не генерируются/не ротируются, а шифрование всех ассетов не включается автоматически.

## Godot, Cocos Creator и GameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.en.md): Единый бинарник без Python `grg` нативно предоставляет `godot scan`, `godot plan`, `godot build` (требует внешний версионированный ключ Ed25519, поддерживает экспорт PCK v3/v4, зонды и обфускацию символов GDMaim 0.4.0 через `--gdmaim-archive`), `godot pck-inspect`, `godot verify` (регистрозависимая инвентаризация файлов и подкаталогов строго по внешнему доверенному публичному ключу) и `godot launch` без внешних DLL (повторная проверка файлов и подкаталогов непосредственно перед запуском и после выхода), а также read-only MCP `grg_godot_scan`. **Остаточный риск**: блокировки дескрипторов ОС (`FILE_SHARE_READ` в Windows / `O_NOFOLLOW` в Unix) не дают изменять, удалять или переименовывать подписанные файлы манифеста во время работы, но не запрещают другому процессу создавать новые файлы или подкаталоги в каталоге, доступном пользователю для записи; боевые релизы следует устанавливать в каталог без прав записи у обычных пользователей (например, `Program Files` / SteamApps со стандартными правами ОС). Сборка кастомных 3D AES-256 шаблонов и C-лаунчер Win64 на 57 КБ сохранены в совместимом Python-модуле `python -m steam_release_guard.protection.godot`. Токены/сжатие GDScript не являются шифрованием; первый холодный запуск остаётся `NOT_VERIFIED`.
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.en.md): `grg cocos scan <project> [--build <dir>]` без Python (поддержка `<project>/build/<target>` по умолчанию и внешних каталогов) + MCP `grg_cocos_scan` + руководство AI Skill; читает `package.json#creator.version` (не `version` приложения), проверяет гарды `cc/env`, высокоэнтропийные литералы, открытые `http://` URL горячих обновлений, утечки `script-backup`/`.map`/встроенного `sourceMappingURL=data:`/`settings.json` `debug=true`/`.env`/`.pdb`/`.git`, и разделяет границы Native `.jsc` и Web. Проверено вживую на позитивной и негативной сборках IDE Cocos Creator `3.8.8`.
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.en.md): `grg gamemaker scan <project-or-yyp> [--build <dir>]` без Python + MCP `grg_gamemaker_scan` + руководство AI Skill; устойчиво разбирает `.yyp` с висячими запятыми, разделяет `IDEVersion` и Runtime, отмечает `debug_mode`/`code_is_compiled()`/высокую энтропию/секреты и опасные файлы в `datafiles/` (`Included Files`), а также инспектирует IFF-блоки `FORM` в `data.win`/`game.unx` для признаков VM vs YYC (нативная компиляция не равна шифрованию). Проверено вживую на реальном проекте `.yyp` GameMaker `2024.14.4.222` (компиляция `data.win` требует входа в аккаунт IDE).

Реальные позитивная/негативная сборки Cocos Creator `3.8.8` IDE и реальное сканирование `.yyp` в GameMaker `2024.14.4.222` проверены; ни один из этих движков не включает локальный автоматический шифратор, а компиляция `data.win` в GameMaker IDE требует авторизованного входа в IDE.

<a id="advanced"></a>
## Расширенная защита: возможности и статус

<a id="status"></a>
**Implemented**  -  код существует; **Tested**  -  проверено в указанном объёме; **Not Verified**  -  нет фактических доказательств; **Not Implemented**  -  функция отсутствует. Реализация, тестирование и эффективность защиты  -  отдельные утверждения.

| Возможность | Реализовано / протестировано | Не проверено / отсутствует |
|---|---|---|
| Бэкапы, транзакции, откат, CLI / GUI | **Implemented · Tested**: синтетические проекты, восстановление после сбоев, реальные Tk-колбэки; проверены реальный бэкап/восстановление/откат Unity 6 | Нет гарантий при сбое питания, внешних зависимостях или кросс-хостовом восстановлении |
| Локальный двуязычный MCP-сервер (Go и Python, 15 инструментов) | **Implemented · Tested**: JSON-RPC 2.0 `jsonl` и `Content-Length`, все 15 инструментов (включая `grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk`), бюджет 32 KiB + LRU-пагинация на 16 записей, описания `--lang bilingual/zh/en`, отказ без двойного согласия и выявление подмены | Никогда не меняет глобальные конфиги клиентов; нет автосборки движков и сетевых загрузок |
| Защита только кода Godot 4.6.3 / 4.7.2 (нативный `grg` + legacy M1–M3) | **Implemented · Tested**: `grg` без Python проверен на реальной 3D-игре Godot 4.7.2 с обфускацией GDMaim 0.4.0 (177 переименованных символов), внешней версионированной подписью/проверкой Ed25519 и `grg godot launch` без DLL с блокировкой дескрипторов и отказом при подмене; Python M1–M3 сохраняет 5398/5398 правил, сборку 3D AES-256 шаблона, исключение исходного арта/`.ctex`/`.import` и 57 КБ C-лаунчер | **Not Verified**: производительность первого холодного запуска, реальный зашифрованный экспорт PCK (ветка без Python), запуск вне Windows; **Остаточный риск**: блокировка дескрипторов останавливает изменение/удаление/переименование подписанных файлов, но не создание новых файлов в каталоге с правом записи пользователя (устанавливайте релиз в защищённый каталог) |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` сквозной цикл | **Implemented · Tested (две сборки разделены)**: (1) ранняя сборка `staged-obfuz-il2cpp-v2` прошла 3-раундовый живой smoke-тест `1600x900` (**`148/148` проверок, `20 613` кадров, 18 скриншотов**); (2) фиксированная квитанция `unity-build` подтвердила `exit 0` (`66.7s`), переименование `4/4` выбранных бизнес-классов (`+0.17%` metadata / `+0.21%` DLL) и побайтовое совпадение `23/26` файлов рантайма с `staged-obfuz-il2cpp-v2` (включая основной `.exe`, `GameAssembly.dll` и `global-metadata.dat`), плюс `stage`, отказ при 3 видах подмены (`audit` / `unity-inspect` / `security-inspect` / `integrity`) и `rollback` | **Not Verified**: отдельный автоматический smoke-тест самой фиксированной сборки `unity-build` остаётся `NOT_VERIFIED`; **Честная граница**: консервативный белый список по умолчанию задаёт `applyToNestedTypes="0"`, оставляя вложенные типы C# Lambda-замыканий (`<>c`/`<>c__DisplayClass*`) и имена их методов в `global-metadata.dat`; **Not Implemented**: шифрование metadata, обфускация строк/потока управления |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**: проверены статические и конфигурационные правила (политика schema-2 для UE 5.6, сохранение ключей, fail-closed без движка, откат, спецификации MCP и Skill) | **Not Verified**: реальная упаковка движком UE5, шифрование/подпись, загрузка ресурсов, DLC и патчи (открыто для проверки сообществом UE-разработчиков на реальном движке) |
| Классификация ассетов A/B/C | **Implemented · Tested**: классификация и рекомендации по затратам | **Not Implemented**: автоматический чанкинг, уровневое шифрование, переписывание загрузчика |
| Артефакты целостности / DRM | **Implemented · Tested**: SHA256, внешний доверенный pin, build-id, отказ при 3 видах подмены и PE-проверки | **Not Implemented**: автоматическая интеграция в игру; **Not Verified**: Steam Wrapper / тестовая ветка |
| Аудит безопасности клиента и гигиены релиза (Anti-REA P0) | **Implemented · Tested**: поиск секретов по энтропии Шеннона (`H >= 4.0` бит/символ, значения скрываются), универсальные проверки утечек в релизной папке (`.map`, встроенный `sourceMappingURL=data:`, `.env`, `.pdb`, `.dSYM`, `.git`) и read-only сводка `recon_exposure` | Только эвристики и статические счётчики; без выдуманной оценки 0–100, не доказывает безопасность сервера или достижимость уязвимостей |
| Нативный read-only скан + Skill для Cocos Creator (`3.8.8`) | **Implemented · Tested**: реальный позитивный/негативный контраст в IDE Cocos Creator `3.8.8` (`13` `.map` / `26.10 MiB` (`27,368,268 B`) / `895` восстановимых исходников → `0`), прямое сканирование `<project>/build/<target>`, блокировка `script-backup`/встроенного SourceMap/`settings.json` и MCP `grg_cocos_scan` | **Not Implemented**: локальный автоматический адаптер шифрования; **Not Verified**: нативный `.jsc` на устройствах Android/iOS |
| Нативный read-only скан + Skill для GameMaker (`2024.14.4.222`) | **Implemented · Tested**: проверен реальный скан `.yyp`-проекта GameMaker `2024.14.4.222` (мягкий JSON, GML-хуки, блокировка `datafiles/`), плюс синтетические IFF VM/YYC тесты `data.win` и MCP `grg_gamemaker_scan` | **Not Implemented**: локальный автоматический адаптер шифрования; **Not Verified**: реальная компиляция `data.win` / YYC в IDE (требуется вход в аккаунт GameMaker IDE) |

Расширенные операции требуют явных команд `advanced`; базовая адаптация GUI по умолчанию их не запускает. [Сценарий P3](../../workflows/advanced-protection.md) · [Сторонние источники и лицензии](../../docs/P3-REVIEW.md) · [Границы metadata](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## Границы безопасности

**Конфигурация ≠ артефакты сборки ≠ поведение в рантайме.** Код возврата 0, расширение файла, Shipping, IL2CPP, сжатие или шифрование индекса не доказывают защиту от взлома. `REVIEW` / `NOT_VERIFIED` никогда не становятся PASS. `RECORDED_PASS` лишь связывает декларацию с файлами доказательств и не заменяет независимую проверку запуска.

- **Офлайн-профиль по умолчанию и сетевая граница**: по умолчанию `grg` рассчитан на **100% офлайн одиночные сборки (игровой сервер не требуется)** с упором на гигиену релиза, внешние ключи подписи, точечную обфускацию/шифрование и блокировки файлов ОС. Проверки TLS и границы клиент-сервер включаются только при явном `--profile online` (критичные транзакции, награды, права и расчёты должны выполняться на доверенном сервере). Это не античит, не универсальный шифратор ассетов и не гарантия от пиратства.
- Локальные операции не загружают проекты в сеть. Политику данных облачных ИИ и поведение сторонних движков/плагинов оценивайте отдельно. Skill не является офлайн-изоляцией или песочницей прав.
- **Steam DRM  -  явное исключение**: `scripts/Invoke-SteamDrm.ps1` отправляет EXE в Valve и требует явного разрешения плюс `-AcknowledgeExecutableUpload`. Исходный EXE сохраняется; загрузка depot и публикация не выполняются. Поведение онлайн/офлайн и чистая установка из тестовой ветки требуют отдельной проверки.
- Храните бэкапы, логи, отчёты, маппинги, символы и Crypto.json приватно и вне depot. Бэкапы не шифруются на диске. Отчёты не содержат значений ключей, но пути к файлам также могут быть чувствительными.
- Полный бэкап включает скрытые файлы, `.git`, кэши и сборки внутри проекта, но не внешние зависимости, сохранения и движки. Симлинки и junctions отклоняются; ACL, альтернативные потоки данных и прочие метаданные ФС не гарантируются. Восстановление создаёт только новый каталог.
- Неизвестные файлы не удаляются, ключи не меняются. Конфликты, повреждения или статус INCOMPLETE обязаны останавливать операцию; откат никогда не перезаписывает последующие правки принудительно. Для staging нужна поддержка жёстких ссылок, очистка затрагивает только проверенные неудачные копии, докачка не поддерживается. Локальные блокировки не останавливают внешние редакторы и не координируют сетевые диски или несколько хостов.
- «Один клик» не включает установку движка, доказательство совместимости, загрузку в Steam или одобрение релиза. Сохранения, рефлексия, сеть, DLC, патчи и производительность требуют проверки на реальных сборках.

[Политика безопасности](../../SECURITY.md) · [Полные ограничения, китайский](../../docs/USAGE.zh-CN.md) · [Ручной чек-лист релиза](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## Тесты и валидация

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

CI охватывает **Windows / Linux × Python 3.10 / 3.12**: поведение, восстановление бэкапов, транзакции, команды из документации и компиляцию модулей. На Windows также проверяется синтаксис PowerShell. Headless Linux пропускает GUI и тесты блокировок файлов Windows; Windows CI их выполняет. Локальная Windows 10 пропускает прежний тест symlink при нехватке прав.

PR #2 и обновлённый PR #1 прошли свои матрицы. Актуальный статус коммита смотрите на живом бейдже и в [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions). Синтетические фикстуры не являются реальными играми; компиляция API не заменяет сборку движком и запуск игры. Версия Stable пока не выпущена.

[Валидация Skill для пяти движков](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [Доказательства P0](../../docs/P0-ACCEPTANCE-20261125.md) · [Доказательства бэкапов](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [Доказательства P3](../../docs/P3-VALIDATION.md) · [Доказательства Skill](../../docs/SKILL-VALIDATION-20261125.md)

## Структура репозитория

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

## Лицензия

[MIT + Commons Clause](../../LICENSE). Бесплатно для использования, копирования и изменения, включая коммерческую разработку и релизные пайплайны игр; игры, созданные и выпущенные с помощью этого инструмента, можно свободно продавать. Запрещено продавать само Программное обеспечение, включая предоставление его в качестве платного хостинга или платной поддержки. Версии до v0.8.5 включительно публиковались только под лицензией MIT; условие Commons Clause применяется со следующего релиза. Сторонние движки, SDK и протекторы регулируются собственными лицензиями. Этот репозиторий не распространяет коммерческие протекторы или бинарники движков. [Реестр источников](../../docs/SOURCES.md)

Unity, Unreal и Steam являются товарными знаками своих правообладателей. Проект не связан с ними и не одобрен ими.

## Участие и обратная связь

Приветствуются минимальные синтетические воспроизведения, улучшения документации и отчёты о совместимости с указанием версий и доказательств. Прочитайте [CONTRIBUTING.md](../../CONTRIBUTING.md); сохраняйте существующие тесты, бэкап/откат и границы доказательств. Для вопросов, идей и общения заходите в [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) или присоединяйтесь к [BoBopig Dev Lab в Discord](https://discord.gg/u9CmGFhzvc). Удалите исходный код, ассеты, секреты и личные данные перед [созданием Issue](https://github.com/huangzhuzhu75-bit/game-release-guard/issues), а по вопросам безопасности следуйте [SECURITY.md](../../SECURITY.md).

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · **Русский** · [العربية](README.ar.md) · [हिन्दी](README.hi.md)
