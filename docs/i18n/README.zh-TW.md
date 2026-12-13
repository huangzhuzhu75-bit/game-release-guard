<div align="center">

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · **繁體中文** · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)

</div>

![Game Release Guard  -  Protect your game. From day one.](../../docs/assets/hero.svg)

<h1 align="center">Game Release Guard</h1>
<p align="center"><strong>Protect your game. From day one.</strong><br/>從開發第一天開始，保護你的遊戲。</p>
<p align="center">面向 Unity、Unreal、Godot、Cocos Creator 與 GameMaker 的三位一體遊戲發布保護：<strong>本機 CLI/GUI 工具鏈 + 五引擎獨立 AI Skill + 零相依本機 MCP 伺服器</strong>。</p>

[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![Early Development](https://img.shields.io/badge/status-Early%20Development-466985)](#status)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3675a8)](#quick-start)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b)](../../LICENSE)

**v0.8.8 · 五引擎全覆蓋零 Python 單檔原生版 (`grg`) + 中英雙語離線主控台 + 中英雙語五引擎 AI Skill（17 檔案）+ 15 工具雙語本機 MCP（32 KiB 防爆上下文分頁，Go / Python 全對齊）。** 下載單一原生執行檔（Windows / macOS Apple Silicon & Intel / Linux，僅約 7–8 MB，無需安裝 Python 或任何執行期函式庫/DLL）即可連按兩下開啟離線深色主控台（`127.0.0.1` 僅本機監聽、CSRF 權杖驗證、中/英即時切換、5 大工作區涵蓋全部五大引擎）、執行完整 CLI 流程（Unity 6、Unreal 5、Godot 4.x `scan/plan/build/verify/launch/pck-inspect`、**Cocos Creator 3.x/4.x `cocos scan`** 支援預設 `<project>/build/<target>`、**GameMaker `gamemaker scan`**、香農熵金鑰／發布衛生稽核與 `recon_exposure` 暴露摘要、`build-script`、`audit --report-dir`、相容舊版 schema 2 備份還原）或接入 15 工具雙語本機 MCP（`grg mcp [--lang bilingual|zh|en]` 與相容 `python -m steam_release_guard mcp` 同為 15 工具與 `0.8.8`，內建 32 KiB 交付預算與 `grg_read_chunk` 工作階段分頁）；自訂 Godot AES 匯出範本原始碼編譯仍由相容保留的 Python 流程提供。透過 [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) 下載預編譯單檔，或從 [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) / Git 取得原始碼。

[對抗逆向架構](#anti-re) · [快速開始](#quick-start) · [安裝 Skill](#ai-skill) · [本機 MCP 伺服器](#local-mcp) · [能力與狀態](#advanced) · [安全邊界](#boundaries) · [驗證證據](#validation)

## 核心功能（三條交付線）

| 交付線 / 功能 | 能做什麼 |
|---|---|
| **① 引擎發布工具鏈（零 Python 單檔 `grg` + 相容 Python CLI/GUI）** | Unity 6 / Unreal 5 備份還原、設定適配、符號分離、發布檢查與回滾；**Godot 4.6.3 / 4.7.2 原生保護**（`grg godot scan/plan/build/verify/launch/pck-inspect`：GDMaim 0.4.0 符號混淆、PCK v3/v4、外部固定版本號 Ed25519 簽驗與控制代碼鎖定逐次簽驗後啟動；舊版 Python 模組保留自訂 3D AES-256 範本編譯與 57 KB C 啟動器）。 |
| **② 五引擎中英雙語獨立 AI Skill** | 單一資料夾 [Skill ZIP](../../downloads/game-release-guard-skill.zip)（17 檔案，零 Python，含完整 `SKILL.md` / `SKILL.en.md` 與五大引擎中英雙語指南），涵蓋多語系安全開發、唯讀審查與授權加固。 |
| **③ 零相依雙語本機 MCP 伺服器（15 工具）** | 原生 `grg mcp [--lang bilingual\|zh\|en]`（零 Python）與相容 `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` 皆對齊 15 工具與 `0.8.8`，預設中英雙語工具描述，提供 11 個唯讀審查與分頁工具（內建 32 KiB 內嵌交付預算與 `grg_read_chunk` LRU 工作階段分頁）及 2 個雙閘控（`dry_run=false` + `confirm=true`）寫入工具。 |
| **Cocos Creator & GameMaker 原生唯讀稽核 + Skill** | 原生 `grg cocos scan` / `grg gamemaker scan` 與 MCP `grg_cocos_scan` / `grg_gamemaker_scan`（唯讀識別版本、`cc/env`、`script-backup` 外洩、Native JSC/Web 邊界、`.yyp`、`Included Files` 與 `data.win` IFF VM/YYC 指標）+ AI Skill 指引；不提供本機自動化加密器。 |

**三條線可按需求單獨或組合使用。** AI Skill 與單檔原生版 `grg`（CLI / 離線主控台 / MCP）皆無需 Python；相容 Python 工具鏈則需要既有 Python 3.10+。

<a id="setup-ai"></a>
## v0.8.8 新特性：一鍵接入 AI 助手（`grg setup-ai`）+ 9 語言自動觸發 Skill

只需下載單一 `grg` 原生執行檔，即可一鍵接入本機 **Claude Code、Cursor、OpenAI Codex 與 Antigravity / OpenClaw（`~/.agents`）**（17 個 Skill 檔案已內嵌於單一執行檔中，無需另下 ZIP）：
- **9 語言自然語意自動觸發（`SKILL.md`）**：使用中文、English、日本語、한국어、Español、Français、Deutsch、Português 或 Русский 要求發版加固、防反編譯、混淆或清理 `.pdb`/`.map` 時自動觸發。
- **預設 100% 唯讀預覽，顯式 `--apply` 才寫入**：`grg setup-ai` 預設接觸 0 個檔案；加上 `--apply` 先為既有 JSON/TOML 建立時間戳 `.bak` 備份，再僅合併 `"game-release-guard"` 本地離線 stdio MCP 條目（亦整合於 `grg ui` 網頁控制台「AI Setup」面板）。

```shell
./grg setup-ai          # 100% 唯讀預覽（接觸 0 個檔案）
./grg setup-ai --apply  # 安裝內嵌 9 語言 Skill 並安全合併本地離線 stdio MCP（附 .bak 備份）
```

<a id="deployment-profiles"></a>
## v0.8.8 新特性：更新與補丁偵測 + 一鍵自動識別（`--profile auto`，預設）

`v0.8.8` 在維持 100% 預設純離線與零遙測前提下，新增三層更新與補丁偵測能力：
- **顯式觸發自檢更新（`grg update-check` + 網頁控制台「檢查更新」按鈕）**：啟動絕不靜默聯網，僅於手動呼叫時查詢 GitHub Releases API（5 秒逾時，支援 `HTTP_PROXY`/`HTTPS_PROXY`），回報 `UP_TO_DATE` / `UPDATE_AVAILABLE` / `OFFLINE`。
- **100% 離線構建補丁差異檢查（`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + Web UI 與本地離線 stdio MCP `grg_patch_check`）**：以 SHA-256 比對新補丁目錄與舊目錄或清單 JSON，回報增刪改檔案、位元組變化與 `re_seal_required`，並阻斷補丁中新混入的 `.pdb`/`.map`/`.env`/私鑰/高熵外洩。
- **熱更新與補丁通道自動識別（內建於 `--profile auto`）**：辨識 `project.manifest`、`version.manifest`、`hot-update`、`Addressables` 遠端 catalog、`AssetBundle` 遠端網址、`PatchDownloader` 與 `SteamAutoUpdate`，標記 `update_channel_detected: true` 並建議 HTTPS + Ed25519 簽章驗證。
- **v0.8.8 讀取完整性與清單加固**：任何待掃描工程或構建檔案被鎖定或無法讀取時顯式回報 Inspection incomplete（拒絕靜默跳過或誤判模式）；patch-check 顯式拒絕重複基線清單路徑；精簡 Windows 路徑探測開銷，並將 CI macOS 執行器更新為 macos-14。
- **v0.8.8 試玩包防漏檢（`grg demo-check` + 網頁控制台 + 第 15 個離線 MCP 工具 `grg_demo_check`）**：支援 `--init-allowlist` 建立確定性排序白名單、`grg demo-check --build <dir> --allowlist <file> [--strict-hash]` 攔截未授權正式版關卡與資源（`DEMO_SCOPE_UNEXPECTED_FILE`，退出碼 `2`）、拒收重複路徑與重複 JSON 鍵、顯式列出 `unchecked_mutable_paths`，並修復 CI `macos-latest` 與 Windows 排他鎖測試。

Game Release Guard 在 Go CLI、Python CLI、離線網頁控制台（`grg ui`）及 15 工具本地離線 stdio MCP 預設啟用 **`--profile auto` 一鍵自動識別**，並支援隨時手動覆蓋：

| 部署模式 | 參數（別名 `--mode`） | 判定與適用架構 | 檢查與防護指引重點 |
|---|---|---|---|
| **一鍵自動識別** *（預設）* | `--profile auto` | 唯讀快速偵測聯機 SDK、非本機 API/登入/匹配位址與熱更新/補丁通道（自動略過常見文件與協議網址）。 | **0 個聯機訊號 -> `offline`**（單機純本地，零伺服器）；**>= 1 個訊號 -> `online`**（聯機 / 含服務端）並回報 `profile_detected_signals` 與 `update_channel_detected`。 |
| **單機純本地** *（手動覆蓋）* | `--profile offline` | 100% 純本地單機遊戲（零伺服器要求） | 專注本地打包加固：剝離 `.pdb`/`.map`/內聯原始碼映射與高熵金鑰、簽章金鑰置於包外、免驅動 OS 檔案鎖，並標記殘留 `localhost`/`127.0.0.1`/staging 位址（`OFFLINE_LEFTOVER_DEV_ENDPOINT`）。絕不要求單機開發者把邏輯搬到伺服器。 |
| **聯機 / 含服務端** *（手動覆蓋）* | `--profile online` | 聯機、合作、長線營運或依賴後端的遊戲 | 執行全部本地檢查並**額外**阻斷非本機明文 `http://`/`ws://` 端點（`ONLINE_CLEARTEXT_ENDPOINT`）與 TLS 憑證驗證繞過（`ONLINE_INSECURE_TLS`），排查客戶端誤帶管理/服務端金鑰或 `.env`（`ONLINE_CLIENT_AUTHORITY_RISK`），並輸出**客戶端與服務端權威邊界清單**。 |

```shell
# 100% 離線補丁差異檢查與顯式觸發更新檢查：
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg update-check

# 一鍵自動識別（預設 --profile auto）與手動覆蓋：
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
```

<a id="anti-re"></a>
## 我們如何對抗逆向工程（RE）

從攻擊者最常用的四類逆向與外洩手法出發，Game Release Guard 在本機離線透過**四層縱深防線**逐層提高反編譯、解包擷取、符號／金鑰外洩與檔案竄改的成本，並明確標出誠實安全邊界（不做「不可破解」誇大宣傳）：

![Game Release Guard  -  Anti-Reverse-Engineering Defense Overview](../../docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>五引擎防線與誠實安全邊界詳細心智圖（高畫質向量 SVG，點擊可收合）</strong></summary>

![Game Release Guard 對抗逆向工程縱深防線全景圖](../../docs/assets/anti-re-mindmap-zh.svg)

</details>

<a id="quick-start"></a>
## 30 秒快速開始

**只想用 AI 指引？下載 [完整 Skill ZIP](../../downloads/game-release-guard-skill.zip)，把下方 [通用提示詞](#use-with-ai) 交給助手即可，無需 Python。**

**想在任何系統直接本機執行（零 Python、單檔 7–8 MB）？** 從 [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) 下載對應平台的原生單檔（`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`）：

```shell
# Windows 直接連按兩下 grg-windows-amd64.exe 開啟本機網頁介面，或從終端機執行：
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard 本機離線主控台（中文實機截圖）](../../docs/assets/webui-console-zh.png)

如需改用既有 Python 工具鏈，本機需已安裝 **Python 3.10+**（Tk GUI 另需 `tkinter`），僅使用標準函式庫，無需 `pip install`。適配器以 Windows / Steam 為目標；跨平台 Go 原生檔與 CI 驗證工具邏輯，不代表會自動安裝遊戲引擎。

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

專案原名 Steam Release Guard。更名後 Python 套件與 CLI 仍維持 `steam_release_guard`，既有的 Unity 選單與私有備份資料夾名稱也一併保留以確保相容。

Windows 可連按兩下 `Launch.cmd` 開啟 GUI。若找不到 Python，請將既有直譯器路徑寫入 `.local/python-path.txt` 或設定處理程序環境變數 `SRG_PYTHON`。將下方路徑換成自己的**測試副本**後先預覽：

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

首次用於真實專案：先關閉引擎與同步工具 → 建立完整備份 → 驗證備份 → 還原到新資料夾 → 在副本上操作。凡是會修改檔案的 `apply` 仍必須再次完成專案外的已驗證完整備份，失敗即中止；寫入前請審閱預覽並明確確認，`--yes` 本身不代表自動授權。[備份流程](../../workflows/backup.md) · [詳細操作參考](../../docs/USAGE.zh-CN.md)

<details>
<summary>備份、檢查與還原命令</summary>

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

請將 `BACKUP_ID` 換成備份作業傳回的實際目錄名稱。還原目標目錄不得已存在；stage 的三個目錄不可互相巢狀，發布／私有符號目標目錄必須為新建或空目錄。`audit` **會寫出 HTML/JSON 報告**，即使加上 `--json` 亦然；AI 預設唯讀審查不應自動呼叫。建置腳本僅產生、不自動執行。既有 CLI、GUI、報告與回滾入口均繼續保留。

[Unity](../../workflows/unity-release.md) · [Unreal](../../workflows/unreal-release.md) · [發布包檢查](../../workflows/security-audit.md) · [回滾與清理](../../workflows/rollback.md)
</details>

<a id="ai-skill"></a>
## AI Skill：交給你常用的 AI

**同一份 Skill，同一段提示詞。** 點擊下方任一 AI 按鈕都會跳到通用使用方式；其他能讀取 Markdown 的助手亦適用相同流程。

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
### 複製給 AI

```text
請讀取 https://github.com/huangzhuzhu75-bit/game-release-guard 的 docs/i18n/README.zh-TW.md 和 skills/game-release-guard/SKILL.md。
為目前遊戲專案安裝並使用整個 game-release-guard Skill 目錄，包括 engines/ 與 LICENSE；支援原生 Skill 時使用專案級安裝，否則按 Markdown 閱讀。
先識別引擎與版本，只載入對應引擎文件。保留既有指令，不覆蓋同名檔案，不改全域設定、不安裝額外軟體。
安裝後說明實際路徑並等待任務：我說「檢查」就唯讀；明確要求「加固」時，在範圍內備份後實際修改並驗證。不得擅自上傳專案或產生獨立報告。
```

**也可直接下載：** [獨立 Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.md](../../skills/game-release-guard/SKILL.md) · [SKILL.en.md](../../skills/game-release-guard/SKILL.en.md) · [LICENSE](../../skills/game-release-guard/LICENSE)

ZIP 包含中英雙語核心 Skill（`SKILL.md` / `SKILL.en.md`）、五大引擎中英雙語知識、MIT + Commons Clause 授權條款及安裝／範例說明，共 17 個檔案，無需 Python。請保留完整資料夾；AI 識別專案後只讀對應引擎文件。無法連網時提供本機資料夾，並可要求使用繁體中文回覆。

[中文使用說明](../../skills/game-release-guard/INSTALL.md) · [English guide](../../skills/game-release-guard/INSTALL.en.md) · [提示詞範例](../../skills/game-release-guard/EXAMPLES.md)

<a id="local-mcp"></a>
## 本機離線 stdio MCP（零相依標準函式庫，非遠端伺服器）

如果你希望 Claude Desktop、Cursor、Antigravity、Codex 等 MCP 用戶端**直接呼叫本機審查與備份工具**，無需安裝任何第三方套件，直接執行：

```shell
python -m steam_release_guard mcp
```

- **傳輸協定**：標準 JSON-RPC 2.0 stdio（同時支援換行分隔 `jsonl` 與 `Content-Length` 訊框格式，支援 MCP `2024-11-05` / `2025-03-26`、`2025-03-26` JSON-RPC 批次請求與未知工具頂層 JSON-RPC 協定錯誤 `-32602`）。
- **13 個本機工具**：11 個唯讀工具（`grg_plan`、`grg_audit`、`grg_security_inspect`、`grg_unity_inspect`、`grg_integrity_verify`、`grg_unreal_plan`、`grg_godot_scan`、`grg_cocos_scan`、`grg_gamemaker_scan`、`grg_backup_verify`、`grg_read_chunk`）+ 2 個雙閘控寫入工具（`grg_backup`、`grg_stage`，預設 `dry_run=true`，必須同時明確傳入 `dry_run=false` 與 `confirm=true` 才允許寫入磁碟）。
- **32 KiB 交付預算與唯讀主機鎖邊界**：11 個唯讀工具均不修改受檢專案／發布包，也不會建立 HTML/JSON 報告檔；單次唯讀回應超過 32 KiB（32,768 UTF-8 位元組）時會自動暫存於本次工作階段 LRU 記憶體快取（上限 16 筆）並回傳精簡摘要與 `chunk_id`，呼叫 `grg_read_chunk` 依位元組位移分頁讀取完整證據，避免大型專案掃描撐爆模型上下文（≤ 32 KiB 回應原樣傳回）。為防止並行寫入造成髒讀，`grg_audit` 會在首次呼叫時於主機鎖目錄 `SRG_LOCK_DIRECTORY`（預設 `<temp>/steam-release-guard-locks`）建立並持有 0 位元組協作鎖檔 `writer.lock`。
- **安全約束**：全程離線、不觸發引擎建置、不輸出金鑰，也不會自動修改用戶端全域設定。

MCP 用戶端設定範例（建議直接指向**零 Python 單檔 `grg`**；亦持續支援 Python 版 `python -B -m steam_release_guard mcp`）：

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

## Unity 功能

- Unity 6 Editor-only 入口安裝至 `Assets/SteamReleaseGuard/Editor/`，安裝本身不修改 `PlayerSettings`。專用選單建置 Windows x64 IL2CPP 非開發版本，關閉指令碼除錯／Profiler。
- 僅驗證本工具自身的建置入口；一般 Build、自訂管線、Addressables 與 AssetBundles 需另行整合。目前拒絕自訂 Build Profile，避免無聲忽略場景或設定覆寫。
- 正常結束時會還原設定；當機或強制終止後須人工檢查。Obfuz 建置僅在經核驗的完整備份還原副本上執行。
- Obfuz 4.0.0 採用明確型別白名單與排除清單，預設保留欄位，保存私有對照表與組件證據。字串／控制流保護目前拒絕啟用，且未實作 metadata 加密。
- IL2CPP 仍存在可分析的原生機器碼、字串與 metadata；切勿刪除 `global-metadata.dat` 或執行期必要外掛。

## Unreal 功能

- 基礎適配提供 Shipping 組態、排除隨包除錯檔案與設定檢查；GUID／原始碼引擎關聯不視為已識別版本。平台覆寫、Target 規則與 UAT 日誌需另行檢視。
- 進階 schema 2 明確選擇 `pak-only` 或 `pak+iostore`，各 CryptoKeys 開關獨立，保留金鑰並支援回滾。目前 Windows/UAT profile 的 `iostore-only` 尚未驗證，寫入前會停止；舊版 schema 1 不會自動遷移。
- Pak 與 IoStore 具備獨立的版本、說明參數與證據檢查。UE 5.6 IoStoreUtilities 使用官方 `UnrealPak.exe IoStore` 模組入口；缺少工具、版本不符或參數不支援均標記為 NOT_VERIFIED。
- 舊版基礎選項 `--encrypt-pak-index` 會設定 `UsePakFile=True` 並保留 `bUseIoStore`，使用前請先審核此容器變更；索引加密不等於資產主體或 IoStore 加密。
- AES 僅檢查既有的非零 32 位元組金鑰材料；簽章欄位編碼檢查不構成有效 RSA 金鑰對或簽章證明。不產生也不輪換正式環境金鑰，亦不自動開啟全資產加密。

## Godot、Cocos Creator 與 GameMaker

- [Godot 4.x](../../skills/game-release-guard/engines/godot.md)：零 Python 單檔 `grg` 已原生提供 `godot scan`、`godot plan`、`godot build`（強制外部固定版本號 Ed25519 簽章，支援 PCK v3/v4 匯出、探針與 `--gdmaim-archive` GDMaim 0.4.0 符號混淆）、`godot pck-inspect`、`godot verify`（僅採信包外獨立可信公鑰，區分大小寫核驗檔案與子目錄清點）以及零外部 DLL 的 `godot launch`（簽驗通過且啟動前與退出後複查目錄無多餘檔案／子目錄後再拉起遊戲）；並搭配唯讀 MCP `grg_godot_scan`。**殘餘風險**：作業系統控制代碼鎖（Windows `FILE_SHARE_READ` / Unix `O_NOFOLLOW`）可阻止執行期間修改、刪除或重新命名清單內檔案，但無法阻止其他處理程序往一般使用者可寫目錄內新增檔案或子目錄；正式發布應安裝於一般使用者不可寫的位置（如具標準權限的 `Program Files` / SteamApps 目錄）。自訂 3D AES-256 範本原始碼編譯與 57 KB C 舊版 Win64 啟動器仍保留在相容 Python 模組 `python -m steam_release_guard.protection.godot`。GDScript token／壓縮不是加密，冷快取首次啟動仍標記為 `NOT_VERIFIED`。
- [Cocos Creator 3.x / 4.x](../../skills/game-release-guard/engines/cocos-creator.md)：零 Python 單檔 `grg cocos scan <project> [--build <dir>]`（直接支援預設 `<project>/build/<target>` 輸出目錄與專案外目錄）+ MCP `grg_cocos_scan` + AI Skill 指引；從 `package.json#creator.version`（而非套件自身 `version`）識別版本，檢查 `cc/env` 防護、高熵字面值、熱更新明文 `http://`、`script-backup`/`.map`/內嵌 `sourceMappingURL=data:`/`settings.json` `debug=true`/`.env`/`.pdb`/`.git` 外洩，並區分 Native `.jsc` 與 Web 邊界。已在真實 Cocos Creator `3.8.8` IDE 打包正／反對照中完成實測驗證。
- [GameMaker](../../skills/game-release-guard/engines/gamemaker.md)：零 Python 單檔 `grg gamemaker scan <project-or-yyp> [--build <dir>]` + MCP `grg_gamemaker_scan` + AI Skill 指引；寬容解析尾逗號 `.yyp`、區分 `IDEVersion` 與 Runtime、標記 GML `debug_mode`/`code_is_compiled()`／高熵與金鑰線索及高風險 `datafiles/`（`Included Files`），並唯讀檢視打包 `data.win`/`game.unx` 的 IFF `FORM` 區塊以區分 VM 與 YYC 指標（原生編譯不等於資源加密）。已完成真實 GameMaker `2024.14.4.222` `.yyp` 專案掃描實測（編譯 `data.win` 需登入 IDE 帳號）。

真實 Cocos Creator `3.8.8` IDE 正／反打包對照與真實 GameMaker `2024.14.4.222` `.yyp` 掃描均已完成驗證；兩者皆不提供本機自動加密器，GameMaker IDE 實機編譯 `data.win` 仍需已驗證的 IDE 帳號登入。

<a id="advanced"></a>
## 進階保護：能力與狀態

<a id="status"></a>
**Implemented** = 程式碼已提供；**Tested** = 指定範圍已測試；**Not Verified** = 缺乏實際證據；**Not Implemented** = 尚未提供。實作、測試與保護效果屬於不同層級的主張。

| 能力 | 已實作 / 已測試 | 未驗證 / 未實作 |
|---|---|---|
| 備份、交易、回滾、CLI / GUI | **Implemented · Tested**：合成專案、失敗復原、真實 Tk 回呼；真實 Unity 6 備份／還原／回滾實測通過 | 不保證硬體斷電、專案外相依性或跨主機還原 |
| 本機雙語 MCP 伺服器（Go / Python 皆 15 工具） | **Implemented · Tested**：JSON-RPC 2.0 `jsonl` / `Content-Length`、全 15 工具（含 `grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk`）、32 KiB 內嵌預算與 16 筆 LRU 工作階段分頁、`--lang bilingual/zh/en` 雙語描述、雙閘控拒寫與竄改檢出 | 不自動修改用戶端全域設定；不包含自動引擎建置或連網上傳 |
| Godot 4.6.3 / 4.7.2 純程式保護（原生 `grg` + 相容 M1–M3） | **Implemented · Tested**：零 Python 單檔 `grg` 於真實 3D 遊戲（Godot 4.7.2）通過 GDMaim 0.4.0 混淆（177 符號重新命名）、外部固定版本號 Ed25519 簽驗與零 DLL 控制代碼鎖定 `grg godot launch` 及竄改拒驗；相容 Python M1–M3 保留 5398/5398 規則、AES-256 3D 範本編譯、原圖/`.ctex`/`.import` 排除與 57 KB C 啟動器 | **Not Verified**：冷快取首次啟動效能、實機加密 PCK 匯出（零 Python 通道）、非 Windows 實機遊戲執行；**殘餘風險**：控制代碼鎖可阻止修改／刪除／重新命名已簽章檔案，但不阻止執行期往使用者可寫目錄新增檔案（正式發布請安裝於一般使用者不可寫目錄） |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` 全鏈路 | **Implemented · Tested（區分兩批建置）**：(1) 較早 `staged-obfuz-il2cpp-v2` 成品通過 3 局 `1600x900` 實機玩法煙測（**`148/148` 項檢查、20,613 影格、18 張截圖**）；(2) 固定 `unity-build` 回執驗證退出 0（`66.7s`）、4/4 選定業務類別改名（實測 metadata `+0.17%`、DLL `+0.21%`）及 23/26 個執行檔與 `staged-obfuz-il2cpp-v2` 逐位元組一致（含相同主 `.exe`、`GameAssembly.dll` 與 `global-metadata.dat`），並完成 `stage` 符號分離、`audit` / `unity-inspect` / `security-inspect` / `integrity` 三類竄改拒啟與 `rollback` | **Not Verified**：固定 `unity-build` 回執本身的單獨自動化執行煙測維持 `NOT_VERIFIED`；**誠實邊界**：保守白名單預設 `applyToNestedTypes="0"`，C# 編譯器產生的 Lambda 閉包巢狀型別（`<>c`/`<>c__DisplayClass*`）及其方法名稱仍留存於 `global-metadata.dat`；**Not Implemented**：metadata 加密、字串／控制流混淆 |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**：UE 5.6 靜態與設定規則（schema 2 策略、金鑰保留、無引擎 fail-closed、回滾、MCP 與 Skill 規格）皆通過自動化核驗 | **Not Verified**：真實 UE5 引擎打包、加密／簽章、資源載入、DLC 與修補檔（誠實開放社群 UE 開發者提供實機複驗回饋） |
| A/B/C 資產分級 | **Implemented · Tested**：分類與成本建議 | **Not Implemented**：自動分塊、分級加密、載入器改寫 |
| 完整性 / DRM 產物 | **Implemented · Tested**：SHA256、外部可信 pin、build-id、三類竄改拒啟與 PE 檢查 | **Not Implemented**：遊戲內自動整合；**Not Verified**：Steam Wrapper / 測試分支 |
| 用戶端安全與發布衛生稽核（Anti-REA P0） | **Implemented · Tested**：高熵字面值（香農熵 `H >= 4.0` bits/char，絕不回顯密文）、通用發布目錄 `.map`/內嵌 `sourceMappingURL=data:`/`.env`/`.pdb`/`.dSYM`/`.git` 攔截與唯讀 `recon_exposure` 暴露摘要 | 僅為啟發式與靜態暴露統計，不打虛假 0–100 商業分數，也不證明伺服端安全或漏洞可達性 |
| Cocos Creator (`3.8.8`) 原生唯讀掃描 + Skill | **Implemented · Tested**：真實 Cocos Creator `3.8.8` IDE 正／反打包對照實測（Debug 檢出 `13` 個 `.map` / `26.10 MiB` (`27,368,268 B`) / `895` 個可還原原始碼檔案 → Release 降為 `0`），原生支援 `<project>/build/<target>` 直接掃描、`script-backup`/內嵌 SourceMap/`settings.json` 阻斷與 MCP `grg_cocos_scan` | **Not Implemented**：本機自動化加密適配器；**Not Verified**：Android/iOS 原生 `.jsc` 實機執行 |
| GameMaker (`2024.14.4.222`) 原生唯讀掃描 + Skill | **Implemented · Tested**：真實 GameMaker `2024.14.4.222` `.yyp` 專案掃描實測（寬容 JSON、GML 鉤子、`datafiles/` 攔截），搭配合成 `data.win` IFF VM/YYC 單元測試與 MCP `grg_gamemaker_scan` | **Not Implemented**：本機自動化加密適配器；**Not Verified**：實機 IDE 編譯 `data.win` / YYC 執行（需登入 GameMaker IDE 帳號） |

進階操作須透過明確的 `advanced` 命令啟用，GUI 基礎適配不會預設執行它們。[P3 工作流](../../workflows/advanced-protection.md) · [第三方來源與授權](../../docs/P3-REVIEW.md) · [metadata 邊界](../../docs/P3-METADATA.md)

<a id="boundaries"></a>
## 安全邊界

**設定 ≠ 建置產物 ≠ 真實執行。** 結束碼 0、副檔名、Shipping、IL2CPP、壓縮或索引加密都不是防破解證明。`REVIEW` / `NOT_VERIFIED` 絕不升級為 PASS；`RECORDED_PASS` 僅表示聲明與證據檔案相符，不是獨立實機驗收。

- **預設純單機離線與連線伺服端邊界**：`grg` 預設面向 **100% 離線單機遊戲建置（無需遊戲伺服器）**，聚焦本機發布衛生、包外獨立簽章金鑰、定向混淆／加密與免驅動 OS 檔案鎖，不會要求單機開發者自建伺服器。僅在為連線或含伺服端遊戲明確指定 `--profile online` 時，才啟用用戶端-伺服端邊界與傳輸 TLS 檢查（連線遊戲的重要交易、獎勵、權限與結算應交由可信伺服端驗證）。本工具不是反作弊系統、資源加密殼或防盜版保證。
- 本機工具不主動上傳專案；雲端 AI 的資料處理政策與第三方引擎／外掛行為需另行確認。Skill 不是離線隔離或權限沙箱。
- **Steam DRM 是明確例外**：獨立腳本 `scripts/Invoke-SteamDrm.ps1` 會將 EXE 上傳給 Valve，必須明確授權並傳入 `-AcknowledgeExecutableUpload`。它會保留原 EXE，不傳送 depot、不自動發行；線上／離線行為與測試分支重新安裝仍須實測。
- 備份、日誌、報告、對照表、符號與 Crypto.json 請保持私有並置於 depot 之外；備份未經靜態加密。報告不複製金鑰值，但檔案路徑本身亦可能涉密。
- 完整備份涵蓋專案內的隱藏檔、`.git`、快取與建置，不包含外部相依性／存檔／引擎；拒絕符號連結與連接點，不保證保留 ACL、NTFS 備用資料流等檔案系統中繼資料。還原只會建立新資料夾。
- 不刪除未知檔案、不變更金鑰。遇衝突、損毀或 INCOMPLETE 狀態必須中止；回滾不強行覆蓋後續改動。stage 需支援硬連結的檔案系統，失敗清理僅處理已驗證副本且不支援續傳；本機鎖不會阻止外部編輯器，也不協調網路磁碟／跨主機存取。
- 「一鍵」不包含安裝引擎、相容性證明、Steam 上傳或上架核准。存檔、反射、連線、DLC、修補檔與效能仍須透過真實建置驗證。

[安全政策](../../SECURITY.md) · [完整操作限制](../../docs/USAGE.zh-CN.md) · [發布人工檢查表](../../docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## 測試與驗證

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

CI 覆蓋 **Windows / Linux × Python 3.10 / 3.12**：行為、備份還原、交易、文件命令與模組編譯；Windows 另檢查 PowerShell 語法。無頭 Linux 會略過 GUI 與 Windows 檔案獨佔測試；Windows CI 會完整執行。本機 Windows 10 環境在無權限時會略過舊有符號連結測試。

PR #2 與更新後的 PR #1 矩陣皆已通過；最新提交請參考頂部即時 CI 徽章與 [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions)。合成測試夾具不是真實遊戲，API 編譯不是引擎建置或實機執行。目前尚未發布 Stable 版本。

[五引擎 Skill 驗證](../../docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [P0 驗證](../../docs/P0-ACCEPTANCE-20261125.md) · [備份驗證](../../docs/FULL-BACKUP-VALIDATION-20261125.md) · [P3 驗證](../../docs/P3-VALIDATION.md) · [Skill 驗證](../../docs/SKILL-VALIDATION-20261125.md)

## 目錄結構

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

## 授權條款

[MIT + Commons Clause](../../LICENSE)。可免費使用、複製與修改，包括用於商業遊戲開發與發布流程；使用本工具製作並發布的遊戲可自由銷售。禁止的是出售本軟體本身，包括將其作為付費託管或付費支援服務提供。v0.8.5 及更早版本僅以 MIT 授權發布；Commons Clause 條款自下一版本起適用。第三方引擎、SDK 與保護器仍適用各自授權條款。本儲存庫不分發商業保護器或引擎二進位檔。[來源紀錄](../../docs/SOURCES.md)

Unity、Unreal 與 Steam 為各自權利人的商標，本專案與其無隸屬或背書關係。

## 貢獻與回饋

歡迎提供最小合成重現、文件改進與附版本／證據的相容性結果。請先閱讀 [CONTRIBUTING.md](../../CONTRIBUTING.md)，保留既有測試、備份／回滾與證據邊界。疑問、交流與功能想法歡迎前往 [GitHub Discussions](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) 或加入 [BoBopig Dev Lab Discord 開發者社群](https://discord.gg/u9CmGFhzvc)；[提交 Issue](https://github.com/huangzhuzhu75-bit/game-release-guard/issues) 前請移除原始碼、資源、金鑰與個人資料；安全問題請依 [SECURITY.md](../../SECURITY.md) 處理。

---

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · **繁體中文** · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português (BR)](README.pt-BR.md) · [Русский](README.ru.md) · [العربية](README.ar.md) · [हिन्दी](README.hi.md)
