<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · **한국어** · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>개발 첫날부터 당신의 게임을 보호하세요.</p>
<p align="center">Unity, Unreal, Godot, Cocos Creator, GameMaker를 위한 3중 릴리스 보호: <strong>로컬 CLI/GUI 툴킷 + 5대 엔진 AI Skill + 제로 의존성 로컬 MCP 서버</strong>.</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · 5대 엔진 전체 지원 제로 Python 단일 바이너리 (`grg`) + 이중 언어 오프라인 로컬 콘솔 + 이중 언어 5대 엔진 AI Skill(17개 파일) + 15개 도구 이중 언어 로컬 MCP(32 KiB 컨텍스트 보호 페이지네이션, Go / Python 완전 일치).** 네이티브 단일 바이너리(Windows / macOS Apple Silicon & Intel / Linux, 약 7–8 MB, Python 및 외부 DLL 불필요) 하나만 다운로드하면 다크 테마 오프라인 Web UI(`127.0.0.1` 루프백 전용, CSRF 토큰 보호, ZH/EN 즉시 전환, 5대 엔진 전체 워크스페이스)를 바로 실행하고, 전체 CLI 워크플로(Unity 6, Unreal 5, Godot 4.x `scan/plan/build/verify/launch/pck-inspect`, **Cocos Creator 3.x/4.x `cocos scan`** 기본 `<project>/build/<target>` 지원, **GameMaker `gamemaker scan`**, 섀넌 엔트로피 시크릿·빌드 위생 감사 및 `recon_exposure` 요약, `build-script`, `audit --report-dir`, 레거시 schema-2 백업 복구)를 구동하거나 15개 도구 이중 언어 로컬 MCP 서버(`grg mcp [--lang bilingual|zh|en]` 및 호환 `python -m steam_release_guard mcp` 모두 15개 도구 & `0.8.8`, 32 KiB 인라인 전달 예산 및 `grg_read_chunk` 페이지네이션 내장)에 연결할 수 있습니다. 커스텀 Godot AES 내보내기 템플릿 소스 빌드는 호환 유지된 레거시 Python 파이프라인을 통해 계속 제공됩니다. 사전 빌드 바이너리는 [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)에서, 소스는 [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) 또는 Git으로 받을 수 있습니다.

[리버스 엔지니어링 방어 구조](#anti-re) · [빠른 시작](#quick-start) · [Skill 설치](#ai-skill) · [로컬 MCP 서버](#local-mcp) · [기능 및 상태](#advanced) · [보안 경계](#boundaries) · [검증 근거](#validation)

## 핵심 기능 (3개 제공 라인)

| 제공 라인 / 기능 | 제공 내용 |
|---|---|
| **1. 엔진 릴리스 툴킷 (제로 Python `grg` + 호환 Python CLI/GUI)** | Unity 6 및 Unreal 5 백업, 복구, 설정 적용, 심볼 분리, 감사 및 롤백; **Godot 4.6.3 / 4.7.2 네이티브 보호**(`grg godot scan/plan/build/verify/launch/pck-inspect`: GDMaim 0.4.0 심볼 난독화, PCK v3/v4, 외부 버전 고정 Ed25519 서명·검증 및 핸들 잠금 기반 검증 후 실행; 레거시 Python은 커스텀 3D AES-256 템플릿 컴파일과 57 KB C 런처를 유지). |
| **2. 이중 언어 5대 엔진 독립 AI Skill** | 단일 폴더 [Skill ZIP](../../downloads/game-release-guard-skill.zip)(17개 파일, Python 불필요, 전체 `SKILL.md` / `SKILL.en.md` + 5대 엔진 이중 언어 가이드)로 다국어 시큐어 코딩, 읽기 전용 검토, 승인 기반 하드닝을 지원. |
| **3. 제로 의존성 이중 언어 로컬 MCP 서버 (15개 도구)** | 네이티브 `grg mcp [--lang bilingual\|zh\|en]`(Python 불필요)와 호환 `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` 모두 15개 도구 & `0.8.8`로 일치하며, 기본 EN/ZH 이중 언어 도구 설명과 함께 읽기 전용 11개 도구(32 KiB 인라인 예산 및 `grg_read_chunk` LRU 세션 페이지네이션) + 이중 게이트 쓰기 2개 도구(`dry_run=false` + `confirm=true`) 제공. |
| **Cocos Creator & GameMaker 네이티브 읽기 전용 감사 + Skill** | 네이티브 `grg cocos scan` / `grg gamemaker scan` 및 MCP `grg_cocos_scan` / `grg_gamemaker_scan`(Creator 버전, `cc/env`, `script-backup` 유출, Native JSC/Web 경계, `.yyp`, `Included Files`, `data.win` IFF VM/YYC 지표 검사) + AI Skill 안내; 로컬 자동 암호화기는 제공하지 않음. |

**각 라인은 단독 또는 조합하여 사용할 수 있습니다.** AI Skill과 단일 바이너리 `grg`(CLI / 오프라인 Web UI / MCP)는 Python이 필요 없으며, 호환 레거시 Python 툴킷은 Python 3.10+가 필요합니다.

<a id="setup-ai"></a>
## v0.8.8 신규 기능: 원클릭 AI 어시스턴트 연동(`grg setup-ai`) + 9개 언어 자동 트리거 Skill

단일 `grg` 바이너리 하나로 **Claude Code, Cursor, OpenAI Codex, Antigravity / OpenClaw(`~/.agents`)**에 바로 연결할 수 있습니다(17개 Skill 파일 바이너리 내장, 별도 ZIP 불필요):
- **9개 언어 자연어 자동 트리거(`SKILL.md`)**: 한국어, 영어, 중국어, 일본어, 스페인어, 프랑스어, 독일어, 포르투갈어, 러시아어로 Steam/itch 출시 전 보안 강화, 난독화, `.pdb`/`.map` 제거를 요청하면 자동으로 활성화됩니다.
- **기본 100% 읽기 전용 미리보기, `--apply`로 안전 설치**: `grg setup-ai`는 기본적으로 파일을 0개 수정합니다. `--apply` 실행 시 기존 JSON/TOML의 타임스탬프 `.bak` 백업을 만든 뒤 `"game-release-guard"` 로컬 오프라인 stdio MCP 항목만 안전하게 병합합니다(`grg ui`의 **AI Setup** 탭 지원).

```shell
./grg setup-ai          # 100% 읽기 전용 미리보기 (수정 파일 0개)
./grg setup-ai --apply  # 내장 9개 언어 Skill 설치 + .bak 백업 후 로컬 오프라인 stdio MCP 병합
```

<a id="deployment-profiles"></a>
## v0.8.8 신규 기능: 업데이트 및 패치 감지 + 원클릭 자동 감지(`--profile auto`, 기본값)

`v0.8.8`는 100% 기본 오프라인·무텔레메트리 원칙을 유지하면서 3계층 업데이트 및 패치 감지 기능을 추가했습니다.
- **선택적 자체 업데이트 확인(`grg update-check` + Web UI "Check Updates" 버튼)**: 시작 시 절대 자동 통신하지 않습니다. 사용자가 명시적으로 실행할 때만 GitHub Releases API(5초 타임아웃, `HTTP_PROXY`/`HTTPS_PROXY` 지원)를 확인하여 `UP_TO_DATE` / `UPDATE_AVAILABLE` / `OFFLINE`을 반환합니다.
- **100% 오프라인 빌드 패치 비교(`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI 및 로컬 오프라인 stdio MCP `grg_patch_check`)**: 이전 빌드 디렉터리 또는 매니페스트 JSON과 SHA-256으로 비교해 추가/수정/삭제 파일, 바이트 변화, `re_seal_required`를 보고하고 새로 유입된 `.pdb`/`.map`/`.env`/개인키/고엔트로피 유출을 차단합니다.
- **핫업데이트 및 패치 채널 자동 인식(`--profile auto` 내장)**: `project.manifest`, `version.manifest`, `hot-update`, `Addressables` 원격 카탈로그, `AssetBundle` 원격 URL, `PatchDownloader`, `SteamAutoUpdate`를 식별해 `update_channel_detected: true`와 HTTPS + Ed25519 서명 검증 가이드를 안내합니다.
- **v0.8.8 읽기 무결성 및 매니페스트 보호 강화**: 선택된 프로젝트 또는 빌드 파일이 잠겨 있거나 읽을 수 없으면 Inspection incomplete 오류로 명시적으로 중단하며, patch-check는 중복 기준 매니페스트 경로를 거부합니다. Windows 경로 탐색을 간소화하고 CI macOS 러너를 macos-14로 수정했습니다.
- **v0.8.8 데모 범위 및 미공개 콘텐츠 유출 방지(`grg demo-check` + Web UI + 15번째 오프라인 MCP 도구 `grg_demo_check`)**: `--init-allowlist`로 결정론적 허용 목록을 생성하고 `grg demo-check --build <dir> --allowlist <file> [--strict-hash]`로 미공개 정식 버전 씬/스크립트/에셋 유출을 차단(`DEMO_SCOPE_UNEXPECTED_FILE`, 종료 코드 `2`), 중복 경로 거부, `unchecked_mutable_paths` 명시, 잠긴 파일 `Inspection incomplete` 중단, CI `macos-latest` 및 Windows 배타적 잠금 테스트 수정을 포함합니다.

Game Release Guard는 Go CLI, Python CLI, 오프라인 Web UI(`grg ui`) 및 15개 도구 로컬 오프라인 stdio MCP 전반에서 **`--profile auto` 원클릭 자동 감지**를 기본으로 제공하며 언제든 수동으로 전환할 수 있습니다.

| 배포 프로필 | 플래그(별칭 `--mode`) | 판별 방식 및 대상 아키텍처 | 검사 및 가이드 초점 |
|---|---|---|---|
| **자동 감지** *(기본값)* | `--profile auto` | 읽기 전용으로 네트워크 SDK, 비-localhost API/로그인 엔드포인트 및 패치/핫업데이트 채널을 감지(문서 URL 제외). | **신호 0개 -> `offline`**(서버 불필요 싱글플레이); **1개 이상 -> `online`**(멀티플레이)으로 자동 전환하며 `profile_detected_signals`와 `update_channel_detected`를 보고합니다. |
| **싱글플레이 / 오프라인** *(수동)* | `--profile offline` | 100% 로컬 싱글플레이 게임(게임 서버 불필요) | `.pdb`/`.map`/인라인 소스맵 제거, 고엔트로피 시크릿 점검, 패키지 외부 서명 키 보관, 드라이버 없는 OS 파일 잠금, 잔여 `localhost`/staging URL 점검(`OFFLINE_LEFTOVER_DEV_ENDPOINT`). 싱글플레이 개발자에게 서버 이전을 강요하지 않습니다. |
| **멀티플레이 / 서버 포함** *(수동)* | `--profile online` | 온라인, 협동, 라이브 서비스 게임 | 모든 로컬 검사에 더해 비-localhost 평문 `http://`/`ws://`(`ONLINE_CLEARTEXT_ENDPOINT`) 및 TLS 검증 우회(`ONLINE_INSECURE_TLS`)를 차단하고, 클라이언트 내 관리자 키/`.env`(`ONLINE_CLIENT_AUTHORITY_RISK`)와 **클라이언트 vs 서버 권한 경계 체크리스트**를 출력합니다. |

```shell
# 100% 오프라인 패치 비교 및 선택적 업데이트 확인:
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# 원클릭 자동 감지(기본 --profile auto) 및 수동 지정:
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## 리버스 엔지니어링(RE) 방어 방식

공격자가 가장 흔히 사용하는 4가지 역공학·유출 경로를 출발점으로, Game Release Guard는 5개 게임 엔진 전반에 걸쳐 로컬 오프라인 **4계층 심층 방어**를 적용하여 디컴파일, 언패킹 추출, 심볼/시크릿 유출, 파일 변조 비용을 단계적으로 높이며 보안 경계를 투명하게 공개합니다.

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>5대 엔진 방어선 &amp; 보안 경계 상세 마인드맵 (고해상도 벡터 SVG, 클릭하여 접기)</strong></summary>

![Game Release Guard Anti-Reverse-Engineering Defense Map](../../docs/assets/anti-re-mindmap-en.svg)

</details>

<a id="quick-start"></a>
## 30초 빠른 시작

**AI 가이드만 필요하신가요? [전체 Skill ZIP](../../downloads/game-release-guard-skill.zip)을 다운로드하고 아래 [공용 프롬프트](#use-with-ai)를 어시스턴트에 전달하세요. Python이 필요 없습니다.**

**어느 머신에서든 Python 없이 바로 로컬 실행(단일 7–8 MB 바이너리)하려면:** [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)에서 OS에 맞는 네이티브 바이너리(`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`)를 다운로드하세요.

```shell
# Windows에서는 grg-windows-amd64.exe를 더블클릭해 로컬 Web UI 실행, 또는 터미널에서 실행:
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard Local Offline Console (English Live Screenshot)](../../docs/assets/webui-console-en.png)

기존 Python 툴킷을 사용하려면 **Python 3.10+**가 필요합니다(Tk GUI에는 `tkinter` 필요). 표준 라이브러리만으로 동작하며 `pip install`이 필요 없습니다. 어댑터는 Windows / Steam 대상이며, 크로스 플랫폼 Go 바이너리와 CI는 게임 엔진을 자동 설치하지 않고 툴킷 로직을 검증합니다.

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

이전 이름은 Steam Release Guard입니다. 호환성을 위해 Python 패키지와 CLI 이름은 `steam_release_guard`로 유지되며, 기존 Unity 메뉴 및 프라이빗 백업 디렉터리 이름도 그대로 보존됩니다.

Windows에서는 `Launch.cmd`를 더블클릭해 GUI를 열 수 있습니다. Python을 찾지 못하면 `.local/python-path.txt`에 기존 인터프리터 경로를 적거나 프로세스 환경 변수 `SRG_PYTHON`을 설정하세요. 아래 예시 경로를 본인의 **테스트 사본**으로 바꾼 뒤 먼저 미리보기하세요.

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

실제 프로젝트 최초 사용 절차: 엔진 및 동기화 도구 종료 → 전체 백업 생성 → 백업 검증 → 새 디렉터리로 복구 → 복구된 사본에서 작업. 파일을 변경하는 모든 `apply`는 프로젝트 외부의 새로 검증된 백업을 요구하며, 실패 시 즉시 중단됩니다. 미리보기를 검토하고 쓰기를 명시적으로 승인하세요(`--yes` 단독으로는 자동 승인이 아닙니다). [백업 워크플로](../../workflows/backup.md) · [상세 사용법(중국어)](../../docs/USAGE.zh-CN.md)

<details>
<summary>백업, 검사 및 복구 명령어</summary>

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

`BACKUP_ID`는 백업 작업이 반환한 실제 디렉터리 이름으로 바꾸세요. 복구 대상 디렉터리는 존재하지 않아야 합니다. stage의 세 디렉터리는 서로 중첩될 수 없으며, 릴리스/프라이빗 심볼 대상은 새로 만들거나 비어 있어야 합니다. `audit`은 `--json`을 주어도 **HTML/JSON 리포트를 기록**하므로 기본 읽기 전용 AI 리뷰에서 자동 실행하지 마세요. 빌드 스크립트는 생성만 하며 실행하지 않습니다. 기존 CLI, GUI, 리포트, 롤백 진입점은 모두 유지됩니다.

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [패키지 검사](../../workflows/security-audit.md) · [롤백 및 정리](../../workflows/rollback.md)  -  상세 워크플로는 현재 중국어로 제공됩니다.
</details>

<a id="ai-skill"></a>
## AI Skill: 선호하는 AI 어시스턴트와 함께 사용

**하나의 Skill, 하나의 프롬프트.** 아래 AI 버튼 중 무엇을 눌러도 동일한 공용 안내로 이동합니다. Markdown을 읽을 수 있는 다른 어시스턴트도 같은 방식으로 사용하세요.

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
### AI에게 복사해 전달하기

```text
Read README.md and skills/game-release-guard/SKILL.en.md (or skills/game-release-guard/SKILL.md) at https://github.com/huangzhuzhu75-bit/game-release-guard.
Set up the entire game-release-guard Skill folder, including engines/ and LICENSE, for this project. Use project-level native Skill support if available; otherwise read it as Markdown.
Identify the engine and version, then read only its engine guide. Preserve existing instructions. Do not overwrite files, change global configuration or install extra software.
State the actual path and wait for my task: review means read-only; an explicit hardening request means back up, implement scoped changes and verify. Do not upload the project or create a separate report.
```

**또는 직접 다운로드:** [독립 Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

ZIP에는 이중 언어 핵심 Skill(`SKILL.md` / `SKILL.en.md`), 5대 엔진 이중 언어 가이드, MIT + Commons Clause 라이선스, 설치/예시 문서 총 17개 파일이 포함되며 Python이 필요 없습니다. 전체 폴더를 그대로 유지하세요. AI가 프로젝트를 식별한 뒤 해당 엔진 문서만 읽습니다. 인터넷이 없는 환경에서는 로컬 폴더를 제공하고 한국어로 답변하도록 요청하세요.

[中文使用说明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [Example prompts](../../skills/game-release-guard/EXAMPLES.en.md)

<a id="local-mcp"></a>
## 로컬 오프라인 stdio MCP (표준 라이브러리 전용, 원격 서버 아님)

Claude Desktop, Cursor, Antigravity, Codex 같은 MCP 클라이언트가 서드파티 패키지 없이 **로컬 검사 및 백업 도구를 직접 호출**하게 하려면 다음을 실행하세요.

```shell
python -m steam_release_guard mcp
```

- **프로토콜**: 표준 JSON-RPC 2.0 over stdio(줄바꿈 구분 `jsonl` 및 `Content-Length` 프레이밍 지원, MCP `2024-11-05` & `2025-03-26`, `2025-03-26` JSON-RPC 배치 요청, 알 수 없는 도구에 대한 최상위 JSON-RPC 프로토콜 오류 `-32602`).
- **13개 로컬 도구**: 읽기 전용 11개 도구(`grg_plan`, `grg_audit`, `grg_security_inspect`, `grg_unity_inspect`, `grg_integrity_verify`, `grg_unreal_plan`, `grg_godot_scan`, `grg_cocos_scan`, `grg_gamemaker_scan`, `grg_backup_verify`, `grg_read_chunk`) + 동의 게이트 쓰기 2개 도구(`grg_backup`, `grg_stage`, 기본 `dry_run=true`, 쓰기 전 `dry_run=false`와 `confirm=true` 모두 필수).
- **32 KiB 인라인 예산 및 읽기 전용 호스트 잠금 범위**: 11개 읽기 전용 도구는 검사 대상 프로젝트/빌드 파일을 수정하거나 HTML/JSON 리포트를 생성하지 않습니다. 32 KiB(32,768 UTF-8 바이트)를 초과하는 응답은 세션 메모리 LRU 캐시(최대 16개 항목)에 보관되고 `chunk_id`가 포함된 간결한 래퍼를 반환하며, 호출자는 `grg_read_chunk`로 바이트 오프셋 단위 페이지네이션 조회를 수행해 컨텍스트 초과를 방지합니다(32 KiB 이하 응답은 원본 반환). 동시 쓰기 중 더티 리드를 방지하기 위해 `grg_audit`은 최초 호출 시 `SRG_LOCK_DIRECTORY`(기본 `<temp>/steam-release-guard-locks`)에 0바이트 협력 잠금 파일 `writer.lock`을 획득합니다.
- **안전 경계**: 완전 오프라인, 엔진 빌드 미실행, 키 출력 금지, 클라이언트 전역 설정 자동 수정 금지.

MCP 클라이언트 설정 예시(권장: **제로 Python 단일 바이너리 `grg`** 직접 지정; `python -B -m steam_release_guard mcp`도 계속 지원):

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

## Unity 기능

- Unity 6 Editor-only 진입점을 `Assets/SteamReleaseGuard/Editor/`에 설치하며, 설치 자체는 `PlayerSettings`를 변경하지 않습니다. 전용 메뉴는 비개발, 스크립트 디버깅 및 Profiler 비활성화 상태로 Windows x64 IL2CPP 빌드를 생성합니다.
- 이 툴킷의 고유 빌드 경로만 검증됩니다. 일반 Build, 커스텀 파이프라인, Addressables, AssetBundles는 별도 통합이 필요합니다. 씬이나 설정 덮어쓰기를 조용히 무시하지 않도록 커스텀 Build Profile은 현재 거부합니다.
- 정상 종료 시 설정이 복원되며, 크래시나 강제 종료 후에는 수동 점검이 필요합니다. Obfuz 빌드는 검증된 전체 백업에서 복구한 사본에서만 실행합니다.
- Obfuz 4.0.0은 명시적 타입/제외 목록을 사용하고 기본으로 필드를 보존하며 프라이빗 매핑과 어셈블리 증빙을 저장합니다. 문자열/제어 흐름 보호는 현재 거부되며 metadata 암호화는 미구현입니다.
- IL2CPP에도 분석 가능한 네이티브 코드, 문자열, metadata가 남습니다. `global-metadata.dat`이나 런타임 필수 플러그인을 삭제하지 마세요.

## Unreal 기능

- 기본 어댑터는 Shipping 구성, 배포 디버그 파일 제외, 설정 검사를 제공합니다. GUID/소스 엔진 연결은 검증된 버전으로 간주하지 않으며, 플랫폼 오버라이드·Target 규칙·UAT 로그는 별도 검토가 필요합니다.
- 고급 schema 2는 `pak-only` 또는 `pak+iostore`를 명시적으로 선택하며, CryptoKeys 스위치를 독립 관리하고 키 보존과 롤백을 지원합니다. 현재 Windows/UAT 프로파일에서 `iostore-only`는 미검증 상태로 쓰기 전에 중단됩니다. schema 1은 자동 마이그레이션하지 않습니다.
- Pak과 IoStore는 버전·도움말 인자·증빙을 독립적으로 검사합니다. UE 5.6 IoStoreUtilities는 공식 `UnrealPak.exe IoStore` 모듈 진입점을 사용하며, 도구 누락·비호환 버전·미지원 인자는 NOT_VERIFIED로 기록됩니다.
- 레거시 기본 옵션 `--encrypt-pak-index`는 `bUseIoStore`를 유지하면서 `UsePakFile=True`를 설정하므로 사용 전 컨테이너 변경을 검토하세요. 인덱스 암호화는 에셋 본문이나 IoStore 암호화를 보장하지 않습니다.
- AES 검증은 기존의 비영(nonzero) 32바이트 키 소재만 확인합니다. 서명 필드 인코딩 검사는 유효한 RSA 키 쌍이나 서명의 증명이 아닙니다. 프로덕션 키 생성/교체나 전체 에셋 자동 암호화는 수행하지 않습니다.

## Godot, Cocos Creator 및 GameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.en.md): 제로 Python 단일 바이너리 `grg`가 `godot scan`, `godot plan`, `godot build`(외부 버전 고정 Ed25519 서명 키 필수, PCK v3/v4 내보내기, 프로브, `--gdmaim-archive` GDMaim 0.4.0 심볼 난독화 지원), `godot pck-inspect`, `godot verify`(외부 신뢰 공개 키만으로 대소문자 구분 파일 및 하위 디렉터리 목록 검증), 제로 DLL `godot launch`(실행 직전·종료 후 여분 파일/하위 디렉터리 재검증)와 읽기 전용 MCP `grg_godot_scan`을 네이티브 제공합니다. **잔여 위험**: OS 핸들 잠금(Windows `FILE_SHARE_READ` / Unix `O_NOFOLLOW`)은 실행 중 서명된 매니페스트 파일의 수정·삭제·이름 변경을 막지만, 일반 사용자 쓰기 가능 폴더에 다른 프로세스가 새 파일이나 하위 디렉터리를 생성하는 것까지는 막지 못합니다. 프로덕션 릴리스는 일반 사용자가 쓸 수 없는 디렉터리(표준 권한의 `Program Files` / SteamApps 등)에 설치해야 합니다. 커스텀 3D AES-256 템플릿 소스 컴파일과 레거시 57 KB C Win64 런처는 호환 Python 모듈 `python -m steam_release_guard.protection.godot`에 유지됩니다. GDScript 토큰/압축은 암호화가 아니며, 콜드 캐시 첫 실행은 계속 `NOT_VERIFIED`입니다.
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.en.md): 제로 Python `grg cocos scan <project> [--build <dir>]`(기본 `<project>/build/<target>` 및 별도 디렉터리 모두 지원) + MCP `grg_cocos_scan` + AI Skill 가이드; `package.json#creator.version`(앱 `version` 아님)을 읽고 `cc/env` 가드, 고엔트로피 리터럴, 평문 `http://` 핫업데이트 URL, `script-backup`/`.map`/인라인 `sourceMappingURL=data:`/`settings.json` `debug=true`/`.env`/`.pdb`/`.git` 유출을 점검하며 Native `.jsc`와 Web 빌드 경계를 구분합니다. 실제 Cocos Creator `3.8.8` IDE 양성/음성 대조 빌드로 검증 완료.
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.en.md): 제로 Python `grg gamemaker scan <project-or-yyp> [--build <dir>]` + MCP `grg_gamemaker_scan` + AI Skill 가이드; 후행 쉼표가 있는 `.yyp` 관용 파싱, `IDEVersion`과 Runtime 구분, `debug_mode`/`code_is_compiled()`/고엔트로피/시크릿 및 위험한 `datafiles/`(`Included Files`) 탐지, 패키징된 `data.win`/`game.unx`의 IFF `FORM` 청크 읽기 전용 검사를 통한 VM vs YYC 지표 확인(네이티브 컴파일은 암호화가 아님). 실제 GameMaker `2024.14.4.222` `.yyp` 프로젝트 스캔 검증 완료(`data.win` 컴파일은 IDE 계정 로그인 필요).

실제 Cocos Creator `3.8.8` IDE 양성/음성 빌드와 실제 GameMaker `2024.14.4.222` `.yyp` 스캔이 검증되었습니다. 두 엔진 모두 로컬 자동 암호화기를 제공하지 않으며, GameMaker IDE에서의 `data.win` 컴파일은 인증된 IDE 로그인에 의존합니다.

<a id="advanced"></a>
## 고급 보호: 기능 및 상태

<a id="status"></a>
**Implemented** = 코드 존재; **Tested** = 지정 범위 테스트 완료; **Not Verified** = 실증 근거 없음; **Not Implemented** = 기능 미제공. 구현, 테스트, 보호 효과는 서로 다른 주장입니다.

| 기능 | 구현됨 / 테스트됨 | 미검증 / 미구현 |
|---|---|---|
| 백업, 트랜잭션, 롤백, CLI / GUI | **Implemented · Tested**: 합성 프로젝트, 장애 복구, 실제 Tk 콜백; 실제 Unity 6 백업/복구/롤백 검증 | 하드웨어 정전, 외부 의존성, 이기종 호스트 복구는 미보장 |
| 로컬 이중 언어 MCP 서버 (Go & Python 15개 도구) | **Implemented · Tested**: JSON-RPC 2.0 `jsonl` & `Content-Length`, 전체 15개 도구(`grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk` 포함), 32 KiB 인라인 예산 + 16항목 LRU 세션 페이지네이션, `--lang bilingual/zh/en` 설명, 동의 게이트 거부 및 변조 탐지 | 클라이언트 전역 설정 미수정; 자동 엔진 빌드·네트워크 업로드 없음 |
| Godot 4.6.3 / 4.7.2 프로그램 전용 보호 (네이티브 `grg` + 레거시 M1–M3) | **Implemented · Tested**: 실제 3D Godot 4.7.2 게임에서 제로 Python `grg` 검증(GDMaim 0.4.0 난독화 177개 심볼 변경, 외부 버전 고정 Ed25519 서명·검증, 제로 DLL 핸들 잠금 `grg godot launch` 및 변조 거부); 레거시 Python M1–M3은 5398/5398 규칙, AES-256 3D 템플릿 컴파일, 원본 아트/`.ctex`/`.import` 제외, 57 KB C 런처 유지 | **Not Verified**: 콜드 캐시 첫 실행 성능, 실제 암호화 PCK 내보내기(제로 Python 경로), 비-Windows 게임 런타임; **잔여 위험**: 핸들 잠금은 서명된 파일의 수정·삭제·이름 변경을 막지만 실행 중 사용자 쓰기 가능 디렉터리에 새 파일이 생성되는 것은 막지 못함(프로덕션은 일반 사용자 쓰기 불가 디렉터리에 설치) |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` 엔드투엔드 | **Implemented · Tested (두 빌드 구분 명시)**: (1) 이전 `staged-obfuz-il2cpp-v2` 빌드가 3라운드 `1600x900` 실기 게임플레이 스모크 테스트 통과(**`148/148` 항목, `20,613` 프레임, 18장 스크린샷**); (2) 고정 `unity-build` 영수증은 `exit 0`(`66.7s`), 선택 비즈니스 클래스 `4/4` 이름 변경(metadata `+0.17%` / DLL `+0.21%`), 메인 `.exe`/`GameAssembly.dll`/`global-metadata.dat` 포함 23/26 런타임 파일 바이트 일치를 검증했으며 `stage` 심볼 분리, `audit` / `unity-inspect` / `security-inspect` / `integrity` 3종 변조 차단 및 `rollback` 완료 | **Not Verified**: 고정 `unity-build` 자체의 별도 자동 스모크 테스트는 `NOT_VERIFIED`; **솔직한 경계**: 보수적 허용 목록은 기본 `applyToNestedTypes="0"`로 C# Lambda 클로저 중첩 타입(`<>c`/`<>c__DisplayClass*`)과 메서드명이 `global-metadata.dat`에 남음; **Not Implemented**: metadata 암호화, 문자열/제어 흐름 난독화 |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**: 정적 및 설정 규칙 검증(UE 5.6 schema-2 정책, 키 보존, 엔진 부재 시 fail-closed, 롤백, MCP & Skill 사양) | **Not Verified**: 실제 UE5 엔진 패키징, 암호화/서명, 리소스 로드, DLC 및 패치(커뮤니티 UE 개발자의 실기 검증 기여 환영) |
| A/B/C 에셋 분류 | **Implemented · Tested**: 분류 및 비용 가이드 | **Not Implemented**: 자동 청크 분할, 등급별 암호화, 로더 재작성 |
| 무결성 / DRM 산출물 | **Implemented · Tested**: SHA256, 외부 신뢰 pin, build-id, 3종 변조 거부 및 PE 검사 | **Not Implemented**: 게임 내 자동 통합; **Not Verified**: Steam Wrapper / 테스트 브랜치 |
| 클라이언트 보안 및 릴리스 위생 감사 (Anti-REA P0) | **Implemented · Tested**: 섀넌 엔트로피 시크릿 검사(`H >= 4.0` bits/char, 값 마스킹), 범용 릴리스 디렉터리 유출 검사(`.map`, 인라인 `sourceMappingURL=data:`, `.env`, `.pdb`, `.dSYM`, `.git`), 읽기 전용 `recon_exposure` 요약 | 휴리스틱 및 정적 노출 건수만 제공; 근거 없는 0–100 점수 미제공, 서버 보안이나 취약점 도달성 미증명 |
| Cocos Creator (`3.8.8`) 네이티브 읽기 전용 스캔 + Skill | **Implemented · Tested**: 실제 Cocos Creator `3.8.8` IDE 양성/음성 빌드 대조 검증(Debug `13` `.map` / `26.10 MiB` (`27,368,268 B`) / `895` 복구 가능 소스 파일 → Release `0`), `<project>/build/<target>` 직접 스캔, `script-backup`/인라인 SourceMap/`settings.json` 차단 및 MCP `grg_cocos_scan` | **Not Implemented**: 로컬 자동 암호화 어댑터; **Not Verified**: Android/iOS 네이티브 `.jsc` 실기기 런타임 |
| GameMaker (`2024.14.4.222`) 네이티브 읽기 전용 스캔 + Skill | **Implemented · Tested**: 실제 GameMaker `2024.14.4.222` `.yyp` 프로젝트 스캔 검증(관용 JSON, GML 훅, `datafiles/` 차단), 합성 `data.win` IFF VM/YYC 테스트 및 MCP `grg_gamemaker_scan` | **Not Implemented**: 로컬 자동 암호화 어댑터; **Not Verified**: 실기 IDE `data.win` / YYC 컴파일(인증된 GameMaker IDE 로그인 필요) |

고급 작업에는 명시적인 `advanced` 명령이 필요하며 GUI 기본 적용에서는 실행되지 않습니다. [P3 워크플로](../../workflows/advanced-protection.md) · [서드파티 출처 및 라이선스](../../docs/P3-REVIEW.md) · [Metadata 한계](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## 보안 경계

**설정 ≠ 빌드 산출물 ≠ 런타임 동작.** 종료 코드 0, 파일 확장자, Shipping, IL2CPP, 압축 또는 인덱스 암호화는 크랙 방지 증명이 아닙니다. `REVIEW` / `NOT_VERIFIED`는 절대 PASS로 승격되지 않으며, `RECORDED_PASS`는 선언과 증빙 파일의 일치만 뜻할 뿐 독립적 런타임 승인이 아닙니다.

- **싱글플레이어 오프라인 기본값 및 온라인 경계**: `grg`는 기본적으로 **100% 오프라인 싱글플레이어 빌드(게임 서버 불필요)**를 대상으로 로컬 빌드 위생, 외부 서명 키, 선별적 난독화/암호화, 무드라이버 OS 파일 잠금에 집중합니다. 멀티플레이어 또는 서버 연동 게임에서 `--profile online`을 명시적으로 선택할 때만 클라이언트-서버 경계 및 TLS 검사가 활성화됩니다(중요한 거래, 보상, 권한, 정산은 신뢰할 수 있는 서버에서 검증해야 합니다). 이 도구는 안티치트, 에셋 암호화 쉘 또는 불법 복제 방지 보증이 아닙니다.
- 로컬 작업은 프로젝트를 업로드하지 않습니다. 클라우드 AI 데이터 처리와 서드파티 엔진/플러그인 동작은 별도로 확인하세요. Skill은 오프라인 격리나 권한 샌드박스가 아닙니다.
- **Steam DRM은 명시적 예외**: `scripts/Invoke-SteamDrm.ps1`은 EXE를 Valve에 업로드하므로 명시적 승인과 `-AcknowledgeExecutableUpload`가 필요합니다. 원본 EXE를 보존하며 depot 업로드나 게임 배포는 하지 않습니다. 온라인/오프라인 동작 및 테스트 브랜치 신규 설치는 추가 테스트가 필요합니다.
- 백업, 로그, 리포트, 매핑, 심볼, Crypto.json은 비공개로 유지하고 depot 밖에 보관하세요. 백업은 저장 시 암호화되지 않습니다. 리포트는 키 값을 생략하지만 경로 자체도 민감할 수 있습니다.
- 전체 백업은 프로젝트 내 숨김 파일, `.git`, 캐시, 빌드를 포함하지만 외부 의존성/세이브/엔진은 제외됩니다. 심볼릭 링크/정션은 거부되며 ACL, 대체 데이터 스트림 등 파일시스템 메타데이터는 보장하지 않습니다. 복구는 항상 새 디렉터리만 생성합니다.
- 알 수 없는 파일은 삭제하지 않으며 키를 변경하지 않습니다. 충돌·손상·INCOMPLETE 상태에서는 작업을 중단해야 하며, 롤백은 이후 편집을 강제로 덮어쓰지 않습니다. 스테이징은 하드 링크 지원 파일시스템이 필요하며, 정리는 검증된 실패 사본만 처리하고 이어받기를 지원하지 않습니다. 로컬 잠금은 외부 편집기를 막지 못하며 네트워크 드라이브나 다중 호스트를 조율하지 않습니다.
- "원클릭"에는 엔진 설치, 호환성 증명, Steam 업로드, 출시 승인이 포함되지 않습니다. 세이브, 리플렉션, 네트워킹, DLC, 패치, 성능은 실제 빌드 테스트가 필요합니다.

[보안 정책](../../SECURITY.md) · [전체 운영 제한(중국어)](../../docs/USAGE.zh-CN.md) · [수동 릴리스 체크리스트](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## 테스트 및 검증

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

CI는 **Windows / Linux × Python 3.10 / 3.12**를 대상으로 동작, 백업 복구, 트랜잭션, 문서 명령어 및 모듈 컴파일을 검증하며 Windows에서는 PowerShell 구문도 검사합니다. 헤드리스 Linux는 GUI와 Windows 파일 공유 테스트를 건너뛰며 Windows CI에서 이를 실행합니다. 로컬 Windows 10 환경에서 권한이 없을 경우 기존 symlink 테스트는 건너뜁니다.

PR #2 및 업데이트된 PR #1 매트릭스를 통과했습니다. 현재 커밋 상태는 상단 실시간 배지와 [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions)를 확인하세요. 합성 픽스처는 실제 게임이 아니며, API 컴파일은 엔진 빌드나 런타임 테스트가 아닙니다. 아직 Stable 릴리스는 발표되지 않았습니다.

[5대 엔진 Skill 검증](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [P0 근거](../../docs/P0-ACCEPTANCE-20261125.md) · [백업 근거](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [P3 근거](../../docs/P3-VALIDATION.md) · [Skill 근거](../../docs/SKILL-VALIDATION-20261125.md)

## 저장소 구조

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

## 라이선스

[MIT + Commons Clause](../../LICENSE). 상업용 게임 개발 및 배포 파이프라인을 포함해 무료로 사용, 복사, 수정할 수 있으며, 이 도구로 제작해 출시한 게임은 자유롭게 판매할 수 있습니다. 소프트웨어 자체를 판매하는 행위(유료 호스팅 또는 유료 지원 서비스 제공 포함)는 허용되지 않습니다. v0.8.5 및 이전 릴리스는 MIT 라이선스 단독으로 배포되었으며, Commons Clause 조건은 다음 릴리스부터 적용됩니다. 서드파티 엔진, SDK, 프로텍터에는 각자의 라이선스 조건이 적용됩니다. 이 저장소는 상용 프로텍터나 엔진 바이너리를 배포하지 않습니다. [출처 기록](../../docs/SOURCES.md)

Unity, Unreal, Steam은 각 소유자의 상표이며 본 프로젝트와 제휴하거나 보증 관계에 있지 않습니다.

## 기여 및 피드백

최소 합성 재현 사례, 문서 개선, 버전 및 증빙을 포함한 호환성 결과를 환영합니다. [CONTRIBUTING.md](../../CONTRIBUTING.md)를 먼저 읽고 기존 테스트, 백업/롤백, 증빙 경계를 유지해 주세요. 질문, 아이디어, 커뮤니티 대화는 [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) 또는 [BoBopig Dev Lab Discord 커뮤니티](https://discord.gg/u9CmGFhzvc)에서 나눌 수 있습니다. [Issue 등록](https://github.com/huangzhuzhu75-bit/game-release-guard/issues) 전 소스 코드, 에셋, 시크릿, 개인정보를 제거하고 보안 문제는 [SECURITY.md](../../SECURITY.md)를 따라 주세요.

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · **한국어** · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)
