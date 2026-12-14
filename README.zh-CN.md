<div align="center">

[English](README.md) · **简体中文** · [繁體中文](docs/i18n/README.zh-TW.md) · [日本語](docs/i18n/README.ja.md) · [한국어](docs/i18n/README.ko.md) · [Español](docs/i18n/README.es.md) · [Français](docs/i18n/README.fr.md) · [Deutsch](docs/i18n/README.de.md) · [Português (BR)](docs/i18n/README.pt-BR.md) · [Русский](docs/i18n/README.ru.md) · [العربية](docs/i18n/README.ar.md) · [हिन्दी](docs/i18n/README.hi.md)

# Game Release Guard (`grg`)

**在游戏上架前，拦住 10 秒一键解包与自动化反逆向。**

面向 **Unity 6、Unreal 5、Godot 4、Cocos Creator 与 GameMaker** 的 7-8 MB 零 Python 离线 CLI、离线网页控制台、五引擎 AI Skill 及 15 工具本地离线 stdio MCP。**v0.8.8** 新增 **试玩包防漏检（`grg demo-check` + 网页控制台 + 第 15 个纯离线 MCP 工具 `grg_demo_check`）**，防止公开 Demo/Playtest 打包时意外泄露正式版关卡、脚本或资源（支持确定性白名单初始化、glob 规则、重复路径/重复键拒收、`--strict-hash` 严格校验与显式列出 `unchecked_mutable_paths`、锁文件/不可读输入 `Inspection incomplete` 阻断），并同步修复两项 CI 运行器问题（`macos-latest` 与 Windows 内核排他锁单测）；继续内置 32 KiB 完整序列化 JSON-RPC 预算与严格 UTF-8 分页、**一键接入 AI 助手（`grg setup-ai`）**（单文件内嵌 9 语言自动触发 Skill，默认只读预览、显式 `--apply` 带 `.bak` 备份合并本地离线 stdio MCP）、**更新与补丁检测**（显式触发 `grg update-check`、100% 离线 SHA-256 补丁差异检查 `grg patch-check`、热更通道识别）与 **一键自动识别（`--profile auto`，默认）**，自动区分 **纯单机离线构建（零服务器要求）** 与 **联机 / 含服务端构建**，并随时支持 `--profile offline` / `--profile online` 手动覆盖。零运行时注入，极低实测构建开销。

[![Zero-Python Native CLI](https://img.shields.io/badge/CLI-Zero--Python%20Native-16a34a?style=flat-square)](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)
[![Binary Size](https://img.shields.io/badge/体积-7--8%20MB%20纯离线-0284c7?style=flat-square)](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)
[![Local Offline stdio MCP](https://img.shields.io/badge/本地离线%20stdio%20MCP-15%20个工具-7c3aed?style=flat-square)](#local-mcp)
[![Release](https://img.shields.io/badge/版本-v0.8.8-f59e0b?style=flat-square)](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)
[![Engines](https://img.shields.io/badge/引擎-Unity%20%7C%20Unreal%20%7C%20Godot%20%7C%20Cocos%20%7C%20GameMaker-334155?style=flat-square)](#30-秒看懂为什么用它)
[![CI](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/huangzhuzhu75-bit/game-release-guard/actions/workflows/test.yml)
[![MIT + Commons Clause](https://img.shields.io/badge/license-MIT%20%2B%20Commons%20Clause-71869b?style=flat-square)](LICENSE)

<br />

![使用 Game Release Guard 加固前后的实测对比](docs/assets/grg-before-after-split-en.gif)

*左图：默认打包产物在毫秒级被一键解包器扒光。右图：发布前经 `grg` 加固后的拦截效果。*

</div>

[30 秒看懂](#30-秒看懂为什么用它) · [一键接入 AI](#setup-ai) · [一键识别单机与联机](#deployment-profiles) · [对抗逆向防线](#anti-re) · [快速开始](#quick-start) · [安装 Skill](#ai-skill) · [本地离线 stdio MCP](#local-mcp) · [能力与状态](#advanced) · [安全边界](#boundaries) · [路线图与社区](#路线图与社区)

---

## 30 秒看懂为什么用它

绝大多数独立游戏在默认打包状态下几乎处于“裸奔”状态。任何人拿一个现成的免费解包工具，几秒内就能扒出你的脚本、源码映射表和核心资源。

`grg` 充当你本地电脑或 CI 流水线里的最后一道发布闸门：自动排查敏感泄漏、清理暴露的调试映射，并对引擎包体完成加固，全程不侵入你的游戏业务代码。

### 真实构建实测对照

| 游戏引擎 | 未保护包体（实测） | 经 `grg` 加固后（实测） | 体积与性能代价 |
|---|---|---|---|
| **Unity 6** | **2.83 ms** 即可被扒光 | 拦住一键解包工具 | `global-metadata.dat` 仅增 **`+15.7 KB (+0.17%)`** / `GameAssembly.dll` 仅增 **`+65 KB (+0.21%)`** |
| **Cocos 3.8.8** | **398.67 ms** 还原 **895** 份源码 | 清除 `.map` 泄漏，一键还原彻底失效 | **`0%`**（包体更小） |
| **Godot 4.7.2** | 明文符号与裸露 `.pck` 可直接读取 | **177** 个符号改名 + **14** 个 PCK 加密 + **23/23** 篡改包全拦 | 几乎可忽略，零运行库膨胀 |

> **其余两大引擎诚实状态**：**GameMaker (`2024.14.4.222`)** 已完成真实 `.yyp` 工程只读扫描实测与合成 `data.win` IFF VM/YYC 校验（实机 IDE 编译 `data.win` 需登录官方账号，不提供本地自动加密器）；**Unreal Engine 5 (`5.x`)** 已通过 Pak/IoStore schema 2 静态策略、密钥保留、无引擎 fail-closed 与回滚自动化测试（真实 UE5 引擎打包与加密实机仍标 `NOT_VERIFIED`，欢迎社区 UE 开发者参与复验）。

### 为真实发版流程设计

- **彻底免装 Python**：下载单个 7-8 MB 原生可执行文件（Windows、macOS Apple Silicon 与 Intel、Linux），开箱即跑 CLI、离线网页控制台与 MCP，不污染本机开发环境。
- **默认纯离线运行**：所有游戏包体、密钥与符号表全程留在本地，不上传任何云端服务器。通过 [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) 获取预编译单文件，或从 [main ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/archive/refs/heads/main.zip) / Git 获取源码。
- **零游戏体积膨胀**：不往你的游戏成品里塞入笨重的第三方运行时 SDK。
- **诚实的安全边界**：没有任何客户端方案能保证绝对防住顶级人工 reverse engineering。`grg` 的核心目标，是在发版前堵死低级源码泄漏，让 10 秒一键解包器和批量自动化工具直接失效。

<a id="setup-ai"></a>
## 一键接入 AI 助手（`grg setup-ai`）+ 9 语言自动触发 Skill（`v0.8.8`）

只需下载单个 `grg` 原生可执行文件，一条命令即可接入本机 **Claude Code、Cursor、OpenAI Codex 与 Antigravity / OpenClaw（`~/.agents`）**（全部 17 个 Skill 文件已通过 Go `//go:embed` 直接内嵌在单文件中，无需另下 ZIP）：

- **9 语言自然语义自动触发（`SKILL.md`）**：开发者只要用 **中文、English、日本語、한국어、Español、Français、Deutsch、Português 或 Русский** 让 AI 在 Steam/itch 上架前对游戏构建做加固、防反编译、代码混淆、剥离 `.pdb`/`.map` 或封包审计，AI 助手就会自动触发 Game Release Guard。
- **默认 100% 只读预览（接触 0 个文件）**：`grg setup-ai` 自动检测本机已安装的 AI 客户端目录（`~/.claude`、`~/.cursor`、`~/.codex`、`~/.agents`），展示精确 Skill 安装路径与本地离线 stdio MCP 配置路径，不加 `--apply` 绝不写入磁盘。
- **显式安装带 `.bak` 备份（`--apply`）**：修改任何已有 JSON 或 Codex `config.toml` 前先自动保存时间戳 `.bak` 备份，仅安全合并 `"game-release-guard"` 本地离线 stdio MCP 条目（100% 保留现有其他 MCP 服务与 TOML 配置），并幂等写入内嵌 17 文件 Skill。离线网页控制台 `grg ui` 也内置「一键接入 AI」面板与显式勾选确认门控。

```shell
# 1. 默认 100% 只读预览（接触 0 个文件，检测本机已安装 AI 工具）：
./grg setup-ai

# 2. 显式安装内嵌 9 语言 Skill 并合并本地离线 stdio MCP（修改前自动创建 .bak 备份）：
./grg setup-ai --apply

# 指定单个 AI 客户端或在隔离目录中演练：
./grg setup-ai --client cursor --apply
./grg setup-ai --home "D:/tmp/test-home" --json
```

<a id="deployment-profiles"></a>
## 更新与补丁检测 + 一键自动识别（`--profile auto`，默认）

Game Release Guard 在坚持 100% 默认纯离线、零遥测边界的前提下，提供**三层更新与补丁检测能力**：

1. **显式触发自检更新（`grg update-check` + 网页控制台「检查更新」按钮）**：启动时绝不静默联网。仅当用户主动运行 CLI 或点击网页顶栏「检查更新」按钮（点击前保持 `v0.8.8 · 离线` 状态）时，查询 GitHub Releases API（5 秒超时，遵循 `HTTP_PROXY`/`HTTPS_PROXY`，支持 `--api-url` 本地测试覆盖），返回结构化 `UP_TO_DATE` / `UPDATE_AVAILABLE` / `OFFLINE` 与 `sha256sums_url`。
2. **100% 离线构建补丁差异与泄露回归检查（`grg patch-check <new-dir> --baseline <prev-dir-or-manifest>` + 网页控制台与 MCP `grg_patch_check`）**：按 SHA-256 将新补丁构建与上一版目录或封包/暂存/完整性清单 JSON 逐文件对比，精准输出新增/修改/删除文件、字节增量、`patch_detected` / `re_seal_required`，并直接拦截补丁中新混入的 `.pdb`、`.map`、`.env`、私钥文件或高熵字面量泄露。
3. **100% 离线试玩包防漏检（`grg demo-check --build <dir> --allowlist <file>` + 网页控制台与 MCP `grg_demo_check`）**：防止公开 Demo/Playtest 打包时意外夹带正式版关卡、脚本或资源。从干净试玩包一键初始化确定性排序白名单（`grg demo-check --init-allowlist demo-allowlist.json --build <dir>`），发现未授权额外文件直接阻断（`DEMO_SCOPE_UNEXPECTED_FILE`，退出码 `2`），报告缺失文件（`DEMO_SCOPE_MISSING_FILE`），支持 `--strict-hash` 严格校验并在 `unchecked_mutable_paths` 中明确列出跳过的可变路径，遇到锁文件或不可读文件显式返回 `Inspection incomplete`（退出码 `1`）。
4. **跨平台纯字节 Windows Authenticode 签名与 Win11 智能应用控制 (`0x11C7`) 守卫（`WIN_UNSIGNED_PE_SAC_RISK`）**：在 Unity、Unreal、Godot、Cocos Creator、GameMaker 审计中自动对所有 Windows `.exe`/`.dll` 执行纯字节 PE32/PE32+ `DataDirectory[4]`（`IMAGE_DIRECTORY_ENTRY_SECURITY`）与 `WIN_CERTIFICATE` PKCS#7（`0x0002`）结构检查（零依赖 `signtool.exe`，在 Windows/macOS/Linux 上 100% 离线一致运行）。检出未签名或证书表截断的 PE 二进制时输出 `WIN_UNSIGNED_PE_SAC_RISK`（默认 `warn` 不打断开发构建，加 `--fail-on-warnings` 退出码 `2`）并附提前 1 到 2 周申请代码签名证书及 Win11 SAC 实机验证指引，证据路径上限 64 条适配 32 KiB MCP 预算，非 PE 构建零误报，遇到锁定/不可读二进制显式失败返回 `Inspection incomplete`（退出码 `1`）。
5. **热更新与补丁通道自动识别（集成于 `--profile auto`）**：自动识别真实游戏补丁/热更机制（`project.manifest`、`version.manifest`、`hot-update`、`Addressables` 远程 catalog URL、`AssetBundle` 远程 URL、`PatchDownloader` 以及 `SteamAutoUpdate` 与第三方更新器），清晰标记 `update_channel_detected: true` 与匹配信号，并提示使用 HTTPS + Ed25519 补丁签名校验，防止单机或联机游戏的 DLC/热更包被劫持。

Game Release Guard 在 Go 原生 CLI、Python CLI、离线网页控制台（`grg ui` 顶部三态模式栏）以及 15 工具本地离线 stdio MCP 全链路默认启用 **`--profile auto` 一键自动识别**，同时保留一键手动覆盖能力：

| 部署模式 | 参数（别名 `--mode`） | 判定与工作方式 | 检查项与防护指引重点 |
|---|---|---|---|
| **一键自动识别** *（默认）* | `--profile auto` | 只读快速探测工程与打包目录中的联机 SDK（`Mirror`、`FishNet`、`Photon`、`Unity.Netcode`、`Nakama`、`PlayFab`、`SteamNetworkingSockets`、`EpicOnlineServices`、`ENetMultiplayerPeer`、`WebSocketPeer`、`MultiplayerPeer`、`OnlineSubsystem`、`SocketIO`、`DedicatedServer`、`WebSocket`）、非本机 API/登录/匹配/热更新地址（自动忽略常见文档与协议 URL）以及游戏热更/补丁通道（`project.manifest`、`version.manifest`、`Addressables`、`AssetBundle`、`PatchDownloader`、`SteamAutoUpdate`）。 | **0 个联机信号 -> `offline`**（单机纯本地，零服务器要求）；**>= 1 个信号 -> `online`**（联机 / 含服务端），并列出精确的 `profile_detected_signals`；检出热更/补丁通道时标记 `update_channel_detected: true` 并输出 HTTPS + Ed25519 校验指引。 |
| **单机纯本地** *（手动覆盖）* | `--profile offline` | 强制走纯单机本地模式（`profile_source: manual`） | 完整本地构建加固：剥离 `.pdb`/`.map`/内联源码映射与调试符号、高熵密钥排查、签名密钥包外独立保存、每次构建随机种子、定向混淆/加密与免驱动 OS 文件锁，并标记单机包遗留的 `localhost`/`127.0.0.1`/staging 开发地址（`OFFLINE_LEFTOVER_DEV_ENDPOINT`）。绝不向单机开发者输出“把逻辑放到服务端”的建议。 |
| **联机 / 含服务端** *（手动覆盖）* | `--profile online` | 强制走联机 / 含服务端模式（`profile_source: manual`） | 执行全部本地构建检查，并**额外**阻断非本机明文 `http://`/`ws://` 接口（`ONLINE_CLEARTEXT_ENDPOINT`）与 TLS 证书校验绕过（`ONLINE_INSECURE_TLS`），标记客户端误带管理/服务端密钥或 `.env` 文件（`ONLINE_CLIENT_AUTHORITY_RISK`），并输出**客户端与服务端权威边界清单**。 |

```shell
# 100% 离线试玩包防漏检（初始化干净试玩包白名单，拦截未授权的正式版关卡/资源）：
./grg demo-check --init-allowlist "D:/Trust/demo-allowlist.json" --build "D:/Builds/MyGame-Demo"
./grg demo-check --build "D:/Builds/MyGame-Demo" --allowlist "D:/Trust/demo-allowlist.json" --strict-hash

# 100% 离线构建补丁差异与泄露回归检查（支持对比旧目录或旧清单 JSON）：
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Trust/v1.0-manifest.json"

# 显式触发自检更新（启动时绝不自动联网）：
./grg update-check

# 一键自动识别（默认 --profile auto：0 个联机信号判为 offline，检出信号自动切入 online）：
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64"
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64" --profile auto

# 随时手动覆盖任意引擎的部署模式：
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative" --profile auto
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin" --profile auto
./grg godot scan "D:/Games/MyGodotGame" --profile auto
```

## 核心功能（三条交付线）

| 交付线 / 功能 | 能做什么 |
|---|---|
| **① 引擎发布工具链（零 Python 单文件 `grg` + 兼容 Python CLI/GUI）** | Unity 6 / Unreal 5 备份恢复、配置适配、符号分离、发布检查与回滚；**Godot 4.6.3 / 4.7.2 原生保护**（`grg godot scan/plan/build/verify/launch/pck-inspect`：GDMaim 0.4.0 符号混淆、PCK v3/v4、外部固定版本号 Ed25519 签验与句柄锁定逐次签验后启动；旧 Python 模块继续保留自定义 3D AES-256 模板编译与 57 KB C 启动器）。 |
| **② 五引擎中英双语 AI Skill** | 单目录 [Skill ZIP](downloads/game-release-guard-skill.zip)（17 文件，零 Python，含 `SKILL.md` / `SKILL.en.md` 与五大引擎中英双语文档），覆盖 Unity、Unreal、Godot、Cocos Creator、GameMaker 的多语言安全开发、只读检查与授权加固。 |
| **③ 零依赖本地离线 stdio MCP（15 工具）** | 原生 `grg mcp [--lang bilingual\|zh\|en]`（零 Python）与兼容 `python -m steam_release_guard mcp [--lang bilingual\|zh\|en]` 均对齐 15 工具与 `0.8.8`，仅通过本机标准输入输出（stdio）纯离线通信（绝非远程服务，全程 100% 离线），默认中英双语工具描述，提供 13 个只读审查与分页工具（含试玩包防漏检 `grg_demo_check` 与离线补丁对比 `grg_patch_check`，支持可选 `profile: "auto"\|"offline"\|"online"`，默认 `"auto"`；在完整序列化 JSON-RPC 传输帧层面严格执行 32 KiB 预算，覆盖成功内联、保留 `isError: true` 的大错误/差异分页与 `grg_read_chunk` 严格 UTF-8 字符边界 LRU 会话分页）及 2 个双门控（`dry_run=false` + `confirm=true`）写入工具。 |
| **Cocos Creator & GameMaker 原生只读审计 + Skill** | 原生 `grg cocos scan` / `grg gamemaker scan` 与 MCP `grg_cocos_scan` / `grg_gamemaker_scan`（只读识别版本、`cc/env`、`script-backup` 泄露、Native JSC/Web 边界、`.yyp`、`Included Files` 与 `data.win` IFF VM/YYC 指标）+ AI Skill 指引；不提供本地自动化加密器。 |

**三条线可按需单用或组合。** AI Skill 与单文件原生版 `grg`（CLI / 离线控制台 / 本地离线 stdio MCP）均无需 Python；兼容 Python 工具链需要已有 Python 3.10+。

<a id="anti-re"></a>
## 我们如何对抗逆向工程

从攻击者最常用的四类 reverse engineering 与泄露手段出发，Game Release Guard 在本地离线通过**四层纵深防线**逐层提高反编译、解包提取、符号/密钥泄露与文件篡改的成本，并明确标出诚实安全边界（不做“不可破解”夸大宣传）：

![Game Release Guard Reverse Engineering Defense Overview](docs/assets/anti-re-overview.jpg)

<details open>
<summary><strong>五引擎防线与诚实安全边界详细思维导图（高清矢量 SVG，点击可收起）</strong></summary>

![Game Release Guard 对抗逆向工程纵深防线全景图](docs/assets/anti-re-mindmap-zh.svg)

</details>

<a id="quick-start"></a>
## 30 秒快速开始

**只用 AI？下载 [完整 Skill ZIP](downloads/game-release-guard-skill.zip)，把下方 [通用提示词](#use-with-ai) 交给助手，无需 Python。**

**想直接在本机任何系统运行（零 Python、单文件 7–8 MB）？** 从 [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases) 下载对应平台的单文件原生二进制（`grg-windows-amd64.exe` / `grg-darwin-arm64` / `grg-darwin-amd64` / `grg-linux-amd64` / `grg-linux-arm64`）：

```shell
# Windows 直接双击 grg-windows-amd64.exe 打开本地网页界面，或命令行运行：
./grg ui
./grg plan "D:/Games/MyGame-Copy"
./grg godot scan "D:/Games/MyGodotGame"
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative"
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin"
./grg mcp
```

![Game Release Guard 本地离线控制台（中文实机截图）](docs/assets/webui-console-zh.png)

如需运行原有 Python 版工具链，需要已有 **Python 3.10+**（GUI 另需 `tkinter`），标准库实现无需 `pip install`。适配面向 Windows / Steam；Go 原生版与 Linux/macOS CI 验证工具逻辑，不代表自动安装游戏引擎。

```shell
git clone https://github.com/huangzhuzhu75-bit/game-release-guard.git
cd game-release-guard
python -m steam_release_guard --help
```

项目原名 Steam Release Guard。更名后 Python 包和 CLI 仍使用 `steam_release_guard`，已有 Unity 菜单与私有备份目录名也保留，兼容旧工程。

Windows 可双击 `Launch.cmd` 打开 GUI。找不到 Python 时，将已有解释器路径写入 `.local/python-path.txt` 或设置进程变量 `SRG_PYTHON`。把下面路径换成自己的**测试副本**，先预览：

```powershell
python -m steam_release_guard plan "D:/Games/MyGame-Copy"
python -m steam_release_guard apply "D:/Games/MyGame-Copy" --dry-run --json
```

首次使用真实工程：关闭引擎和同步工具 → 完整备份 → 核验 → 恢复新目录 → 在副本尝试。`apply` 有修改时仍必须再次完成工程外的完整备份，失败就停止；写入前审阅并明确确认，`--yes` 不是自动授权。[备份流程](workflows/backup.md) · [详细操作参考](docs/USAGE.zh-CN.md)

<details>
<summary>备份、检查与恢复命令</summary>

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

`BACKUP_ID` 换成返回的真实目录名。恢复目标必须不存在；stage 的三个目录不能嵌套，发布/私有符号目录必须新建或为空。`audit` **会写 HTML/JSON 报告**，即使带 `--json`；AI 默认只读检查不应自动调用它。构建脚本只生成、不执行。旧 CLI、GUI、报告与回滚入口保留。

[Unity](workflows/unity-release.md) · [Unreal](workflows/unreal-release.md) · [发布包检查](workflows/security-audit.md) · [回滚与清理](workflows/rollback.md)
</details>

<a id="ai-skill"></a>
## AI Skill：交给你常用的 AI

**同一份 Skill，同一个提示词。** 点击下方任意 AI 入口，跳到通用使用方式；其他能读取 Markdown 的助手也走相同流程。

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
### 复制给 AI

```text
请读取 https://github.com/huangzhuzhu75-bit/game-release-guard 的 README.zh-CN.md 和 skills/game-release-guard/SKILL.md。
为当前游戏项目安装并使用整个 game-release-guard Skill 目录，包括 engines/ 和 LICENSE；支持原生 Skill 时使用项目级安装，否则按 Markdown 阅读。
先识别引擎和版本，只加载对应引擎文档。保留已有指令，不覆盖同名文件，不改全局配置、不安装额外软件。
安装后说明实际路径，等待任务：我说“检查”就只读；明确要求“加固”时，在范围内备份后实际修改和验证。不擅自上传工程或生成独立报告。
```

**也可以直接下载：** [独立 Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip) · [SKILL.md](skills/game-release-guard/SKILL.md) · [SKILL.en.md](skills/game-release-guard/SKILL.en.md) · [LICENSE](skills/game-release-guard/LICENSE)

ZIP 包含中英双语核心 Skill（`SKILL.md` / `SKILL.en.md`）、五大引擎中英双语知识、MIT + Commons Clause 许可及安装/示例说明，共 17 个文件，无需 Python。保留整个目录；AI 识别项目后只读对应引擎文档。无法联网时提供本地目录，可要求用你的语言回复。

[中文使用说明](skills/game-release-guard/INSTALL.md) · [English guide](skills/game-release-guard/INSTALL.en.md) · [提示词示例](skills/game-release-guard/EXAMPLES.md)

<a id="local-mcp"></a>
## 本地离线 stdio MCP

`grg` 内置了 **14 工具本地离线 stdio MCP**（仅通过本机标准输入输出通道运行，绝非远程服务器）。你可以直接将其接入 Claude Desktop、Cursor、Windsurf、Antigravity、Codex 或任意支持 MCP 协议的 AI 编程助手，让 AI 在本地完成发版前体检、离线补丁对比、泄漏审计与加固校验，全程无需上传游戏文件。

### 快速启动（推荐，零 Python）

使用原生可执行文件直接启动本地离线 stdio MCP：

```bash
grg mcp
```

也可以直接将以下配置写入你的 MCP 客户端配置文件（例如 `claude_desktop_config.json` 或 `.cursor/mcp.json`）：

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

- **传输协议**：标准 JSON-RPC 2.0 本地离线 stdio（支持换行分隔 `jsonl` 与 `Content-Length` 帧格式，支持 MCP `2024-11-05` / `2025-03-26`、`2025-03-26` JSON-RPC 批量请求与未知工具顶层 JSON-RPC 协议错误 `-32602`）。
- **15 个本地工具**：13 个只读工具（`grg_plan`、`grg_audit`、`grg_security_inspect`、`grg_unity_inspect`、`grg_integrity_verify`、`grg_unreal_plan`、`grg_godot_scan`、`grg_cocos_scan`、`grg_gamemaker_scan`、`grg_patch_check`、`grg_demo_check`、`grg_backup_verify`、`grg_read_chunk`）+ 2 个双门控写入工具（`grg_backup`、`grg_stage`，默认 `dry_run=true`，必须显式同时传入 `dry_run=false` 与 `confirm=true` 才允许写盘）。只读审查工具（`grg_plan`、`grg_audit`、`grg_godot_scan`、`grg_cocos_scan`、`grg_gamemaker_scan`）均支持可选参数 `profile: "auto"|"offline"|"online"`（默认 `"auto"`）。
- **分页防爆上下文与只读宿主锁边界**：13 个只读工具均不修改受检工程/发布包，也不生成 HTML/JSON 报告文件，且全部 15 个 MCP 工具保持 100% 空气隔离离线（`update-check` 仅限 CLI 与网页控制台手动触发）；**32 KiB（`32,768 B`）预算严格按完整序列化 JSON-RPC 传输帧（JSONL 含行尾 LF，Content-Length 含头部）计量**，统一覆盖内联成功回复、超大错误/差异回复（如 460 项 `grg_integrity_verify` 差异，保留 `isError: true`）以及 `grg_read_chunk` 分页读取，并在多字节 UTF-8 边界严格校验（`INVALID_UTF8_OFFSET` / `LIMIT_TOO_SMALL_FOR_UTF8_CHAR`）与支持 SHA-256 逐字节重组验证。合批超限时对成员结果分页，保留 ID 和错误标记。若成员的封装仍放不进一帧，按原顺序发送多个完整数组帧。使用 `grg_read_chunk` 读回原结果。`grg_audit` 为防止并发写入造成脏读，会在宿主锁目录 `SRG_LOCK_DIRECTORY`（默认 `<temp>/steam-release-guard-locks`）首次调用时创建并持有 0 字节协作锁文件 `writer.lock`。
- **安全约束**：100% 本地离线 stdio 通信，不监听网络端口、不触发引擎构建、不读取/回显密钥；用户自行决定是否加入客户端配置。

<details>
<summary>备选方案：从 Python 源码环境启动</summary>

如果你是为了参与源码开发、通过 Python 环境安装的套件（而非下载原生二进制文件），仍可使用旧命令启动本地离线 stdio MCP：

```bash
python -m steam_release_guard mcp
```

</details>

## Unity 功能

- Unity 6 Editor-only 入口安装到 `Assets/SteamReleaseGuard/Editor/`，安装本身不改 `PlayerSettings`。专用菜单构建 Windows x64 IL2CPP、非开发版本，关闭脚本调试/Profiler。
- 只校验本工具自己的构建入口；普通 Build、自定义流水线、Addressables、AssetBundles 需另行集成。当前拒绝自定义 Build Profile，避免忽略场景和设置覆盖。
- 清理块受控恢复原始设置字节并显式输出 `settings_bytes_restored=true|false`；若构建与清理同时失败，通过 `AggregateException` 同时保留双方异常不吞错；强退/崩溃后仍须人工检查。Obfuz 构建只在核验过的备份恢复副本执行。
- Obfuz 4.0.0 使用明确类型名单、排除名单，默认保留字段，保存私有映射和程序集证据。字符串/控制流保护暂拒绝启用，没有 metadata 加密。
- IL2CPP 仍有可分析的原生代码、字符串和 metadata；不要删除 `global-metadata.dat` 或运行必需的插件。

## Unreal 功能

- 基础适配提供 Shipping、关闭随包调试文件及配置检查；GUID/源码引擎关联不能视为已识别版本。平台覆盖、Target 规则和 UAT 日志需另行检查。
- 高级 schema 2 明确选择 `pak-only` 或 `pak+iostore`，各 CryptoKeys 开关独立，保留密钥和回滚。当前 Windows/UAT profile 的 `iostore-only` 未验证，写入前停止；旧 schema 1 不自动迁移。
- Pak / IoStore 独立检查版本、帮助参数和记录。UE 5.6 IoStoreUtilities 使用官方 `UnrealPak.exe IoStore` 模块入口；缺工具、版本或参数不符记 NOT_VERIFIED。
- 基础兼容参数 `--encrypt-pak-index` 会设置 `UsePakFile=True` 并保留 `bUseIoStore`，使用前必须审核这一容器变化；索引加密不等于资源主体或 IoStore 加密。
- AES 只检查已有非零 32 字节密钥；签名字段编码检查不是 RSA key 对/签名有效性证明。不生成或轮换生产密钥，不自动开启全资源加密。

## Godot、Cocos Creator 与 GameMaker

原 Godot M3 发行清单在签名覆盖的 `protection.signer` 与 `protection.plan_sha256` 中保存绑定信息。升级后可以原样使用原清单及分离签名，直接执行 `grg godot verify` 和 `grg godot launch`。请从独立目录提供原发布者可信公钥描述文件，保留其中的 `build_id`、`manifest_sha256`、`plan_sha256` 和 `signer_version`。

- [Godot 4.x](skills/game-release-guard/engines/godot.md)：零 Python 单文件 `grg` 已原生提供 `godot scan`、`godot plan`、`godot build`（强制外部固定版本号 Ed25519 签名，支持 PCK v3/v4 导出、探针与 `--gdmaim-archive` GDMaim 0.4.0 符号混淆）、`godot pck-inspect`、`godot verify`（仅认包外独立可信公钥，区分大小写核验文件与子目录清点）以及零外部 DLL 的 `godot launch`（签验通过且启动前复查目录无多余文件/子目录后再拉起游戏）；并配合只读 MCP 扫描 `grg_godot_scan`。**残余风险**：句柄锁（Windows `FILE_SHARE_READ` / Unix `O_NOFOLLOW`）能阻止运行期间改动、删除或重命名清单内文件，但无法阻止其他进程往普通用户可写目录内新增文件或子目录，正式发布应安装到普通用户不可写的位置（如具备标准权限的 `Program Files` / Steam 安装目录）。自定义 3D AES-256 模板源码编译与 57 KB C 编写的旧版 Win64 启动器仍保留在兼容 Python 模块 `python -m steam_release_guard.protection.godot`。GDScript token/压缩不是加密，冷缓存首启仍标 `NOT_VERIFIED`。
- [Cocos Creator 3.x / 4.x](skills/game-release-guard/engines/cocos-creator.md)：零 Python 单文件 `grg cocos scan <project> [--build <dir>]`（直接支持默认 `<project>/build/<target>` 输出目录与工程外目录）+ MCP `grg_cocos_scan` + AI Skill 指引；从 `package.json#creator.version`（而非包自身 `version`）识别版本，检查 `cc/env` 守卫、高熵字面量、热更新明文 HTTP、`script-backup`/`.map`/内联 `sourceMappingURL=data:`/`settings.json` `debug=true`/`.env`/`.pdb`/`.git` 泄露，区分 Native `.jsc` 与 Web 边界（不将 Native Encrypt JS 套到 Web）。已在真实 Cocos Creator `3.8.8` IDE 打包正/反对照中完成实测验证。
- [GameMaker](skills/game-release-guard/engines/gamemaker.md)：零 Python 单文件 `grg gamemaker scan <project-or-yyp> [--build <dir>]` + MCP `grg_gamemaker_scan` + AI Skill 指引；宽容解析 `.yyp` 尾逗号、`IDEVersion` 与 Runtime 区分提示、GML `debug_mode`/`code_is_compiled()`/高熵与密钥线索、`datafiles/`（Included Files）高危文件拦截，以及对打包 `data.win`/`game.unx` 做只读 IFF `FORM` 区块检查区分 VM/YYC 指标（原生编译不等于资源加密）。已完成真实 GameMaker `2024.14.4.222` `.yyp` 工程扫描实测（编译 `data.win` 需 IDE 账号登录）。

Cocos Creator（`3.8.8` 真机 IDE 正/反打包对照）与 GameMaker（`2024.14.4.222` 真实 `.yyp` 扫描）已完成实测；两者均不提供本地自动加密器，GameMaker 实机编译 `data.win` 仍需用户本机登录 IDE 验证。

<a id="advanced"></a>
## 高级保护：能力与状态

<a id="status"></a>
**Implemented** = 代码已提供；**Tested** = 指定范围已测试；**Not Verified** = 缺实际证据；**Not Implemented** = 尚未提供。实现、测试和保护效果是不同层级。

| 能力 | 已实现 / 已测试 | 未验证 / 未实现 |
|---|---|---|
| 备份、事务、回滚、CLI / GUI | **Implemented · Tested**：合成工程、失败恢复、真实 Tk 回调；Unity 6 真项目备份/恢复/回滚实测 | 不保证硬件断电、工程外依赖或跨主机恢复 |
| 本地离线 stdio MCP（Go / Python 均 15 工具） | **Implemented · Tested**：JSON-RPC 2.0 `jsonl` / `Content-Length`、全 15 个纯离线工具（含 `grg_demo_check` / `grg_patch_check` / `grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk`）、按完整序列化 JSON-RPC 传输帧严格执行 32 KiB 预算（覆盖内联成功、保留 `isError: true` 的大错误/差异分页与 `grg_read_chunk` 默认/上限页）、16 条 LRU 会话缓存（同一批次的分页成员共占一条）与严格 UTF-8 字符边界校验、`--lang bilingual/zh/en` 多语言描述、双门控拒写与篡改检出 | 不自动修改客户端全局配置；不包含自动构建或联网上传 |
| 一键接入 AI 助手（`v0.8.8`） | **Implemented · Tested**：`grg setup-ai`（默认 100% 只读预览，显式 `--apply` 安装内嵌 17 文件 9 语言自动触发 Skill 并以时间戳 `.bak` 备份安全合并 Claude Code / Cursor / Codex TOML / `~/.agents` JSON 本地离线 stdio MCP，重复执行幂等）与网页控制台「一键接入 AI」显式确认面板 | 不加 `--apply` 或未勾选确认绝不修改任何配置；遇到损坏 JSON 自动 fail-closed 拒写 |
| 试玩包防漏检（`v0.8.8`） | **Implemented · Tested**：Go/Python 对齐 `grg demo-check`（`--init-allowlist` 确定性白名单、glob 白名单、重复路径与重复键显式拒收、`DEMO_SCOPE_UNEXPECTED_FILE` 退出码 `2` 阻断、`DEMO_SCOPE_MISSING_FILE` 告警、`--strict-hash` 严格校验并在 `unchecked_mutable_paths` 中明确列出可变路径、锁文件 `Inspection incomplete` 阻断）、网页控制台「试玩包防漏检」面板与第 15 个离线 MCP 工具 `grg_demo_check`（支持 32 KiB 分页） | 负责文件级范围与 SHA-256 守卫，不替代引擎导出过滤，也不拆解二进制场景包内部资产 |
| 更新与补丁检测 | **Implemented · Tested**：显式触发 `grg update-check`（启动零联网、5 秒超时、支持 `HTTP_PROXY`/`HTTPS_PROXY`、语义化版本对比）、100% 离线 SHA-256 `grg patch-check`（支持目录/清单基线、重复基线路径显式拒收与泄露回归阻断）、锁文件/不可读输入 `Inspection incomplete` 守卫与精简路径探测、网页控制台检查更新与补丁对比，以及 `--profile auto` 热更通道识别 | 不自动下载或静默替换本地二进制文件；所有补丁比对与泄露阻断均在本地离线完成 |
| Godot 4.6.3 / 4.7.2 纯程序保护（原生 `grg` + 兼容 M1–M3） | **Implemented · Tested**：零 Python 单文件 `grg` 在真实 3D 游戏（Godot 4.7.2）通过 GDMaim 0.4.0 混淆（177 符号重命名）、外部固定版本号 Ed25519 签验、`grg godot launch` 零 DLL 句柄锁定启动与篡改拒验；兼容 Python M1–M3 保留 5398/5398 规则、AES-256 3D 模板编译、原图/`.ctex`/`.import` 排除与 57 KB C 启动器 | **Not Verified**：冷缓存首次启动性能、实机加密 PCK 导出（零 Python 通道）、非 Windows 实机游戏运行；**残余风险**：句柄锁防改/删/重命名清单内文件，但不防运行期往可写目录新增文件（正式发布需装在普通用户不可写目录） |
| Unity 6 (`6000.6.6f1`) IL2CPP + Obfuz `4.0.0` 全链路 | **Implemented · Tested（区分两批构建）**：(1) 较早 `staged-obfuz-il2cpp-v2` 成品通过 3 局 `1600x900` 实机玩法烟测（**`148/148` 项检查、20,613 帧、18 张截图**）；(2) 固定 `unity-build` 回执验证退出 0（`66.7s`）、4/4 选中业务类改名（实测 metadata `+0.17%`、DLL `+0.21%`）及 23/26 个运行文件与 `staged-obfuz-il2cpp-v2` 逐字节一致（含相同主 `.exe`、`GameAssembly.dll` 与 `global-metadata.dat`），并完成 `stage` 符号分离、`audit` / `unity-inspect` / `security-inspect` / `integrity` 三类篡改拒启与 `rollback` | **Not Verified**：固定 `unity-build` 回执自身的单独自动化运行烟测保持 `NOT_VERIFIED`；**诚实边界**：保守白名单默认 `applyToNestedTypes="0"`，C# 编译器生成的 Lambda 闭包嵌套类型（`<>c`/`<>c__DisplayClass*`）及其方法名仍保留在 `global-metadata.dat`；**Not Implemented**：metadata 加密、字符串/控制流混淆 |
| Unreal Engine 5 (`5.x`) Pak / IoStore | **Implemented · Tested**：UE 5.6 静态与配置规则（schema 2 策略、密钥保留、无引擎 fail-closed、回滚、MCP 与 Skill 规格）已通过自动化核验 | **Not Verified**：真实 UE5 引擎打包、加密/签名、资源加载、DLC 与补丁（诚实开放给社区 UE 开发者提供实机复验反馈） |
| A/B/C 资源分级 | **Implemented · Tested**：分类及成本建议 | **Not Implemented**：自动分块、分级加密、加载器改写 |
| 完整性 / DRM 产物 | **Implemented · Tested**：SHA256、外部可信 pin、build-id、三类篡改拒启与 PE 检查 | **Not Implemented**：游戏内自动集成；**Not Verified**：Steam Wrapper / 测试分支 |
| 客户端安全与发布卫生审计（Anti-REA P0） | **Implemented · Tested**：Go/Python 对齐的 28 类源码/配置扩展名（含 `.cs`/`.gd`/`.gml`）高熵字面量筛查（香农熵 ≥ 4.0 bit/char，绝不回显密文）、按唯一文件路径去重计数的通用发布卫生检查（`.map`/内联 `sourceMappingURL=data:`/`.env`/`.pdb`/`.dSYM`/`.git`/私钥，Unity/Cocos/GameMaker 三端一致）与只读 `recon_exposure` 暴露汇总 | 启发式与静态暴露统计，不打虚假 0–100 商业分，不证明服务端安全或漏洞可达性 |
| Cocos Creator (`3.8.8`) 原生只读扫描 + Skill | **Implemented · Tested**：真实 Cocos Creator `3.8.8` IDE 正/反打包对照实测（Debug 检出 `13` 个 `.map` / `26.10 MiB` (`27,368,268 B`) / `895` 条有内容源码记录 → Release 降为 `0`），原生支持 `<project>/build/<target>` 直接扫描、`script-backup`/内联 SourceMap/`settings.json` 阻断与 MCP `grg_cocos_scan` | **Not Implemented**：本地自动化加密适配器；**Not Verified**：Android/iOS 原生 `.jsc` 真机运行 |
| GameMaker (`2024.14.4.222`) 原生只读扫描 + Skill | **Implemented · Tested**：真实 GameMaker `2024.14.4.222` `.yyp` 工程扫描实测（宽容 JSON、GML 钩子、`datafiles/` 拦截），配合合成 `data.win` IFF VM/YYC 单测与 MCP `grg_gamemaker_scan` | **Not Implemented**：本地自动化加密适配器；**Not Verified**：实机 IDE 编译 `data.win` / YYC 运行（需登录 GameMaker IDE 账号） |

高级操作通过显式 `advanced` 命令启用，GUI 基础适配不会默认运行它们。[P3 工作流](workflows/advanced-protection.md) · [第三方来源与许可](docs/P3-REVIEW.md) · [metadata 边界](docs/P3-METADATA.md)

<a id="boundaries"></a>
## 安全边界

**配置 ≠ 构建产物 ≠ 真实运行。** 退出码 0、扩展名、Shipping、IL2CPP、压缩或索引加密都不是防破解证明。`REVIEW` / `NOT_VERIFIED` 不升级为 PASS；`RECORDED_PASS` 只表示声明与证据文件匹配，不是独立实机验收。

- **一键自动识别与单机/联机边界**：`grg` 默认采用 `--profile auto` 一键自动识别，无联机信号的工程自动归入 **100% 纯离线单机游戏构建（无需游戏服务器）**，专注本地包体卫生清理、包外独立签名密钥、定向混淆/加密与免驱动 OS 文件锁，绝不要求单机开发者自建服务器。当自动检出联机/服务端信号，或手动指定 `--profile online` 时，额外启用客户端-服务端边界与传输 TLS 检查（联机场景的重要交易、奖励、权限与结算应交由可信服务端验证），随时可用 `--profile offline` 或 `--profile online` 手动覆盖。本工具不是反作弊系统、资源加密壳或防盗版保证。
- 本地工具不上传工程；云端 AI 的数据使用和第三方引擎/插件行为需另行确认。Skill 不是离线隔离或权限沙箱。
- **Steam DRM 是明确例外**：独立的 `scripts/Invoke-SteamDrm.ps1` 会上传 EXE 给 Valve，必须明确授权并使用 `-AcknowledgeExecutableUpload`。保留原 EXE，不上传 depot、不自动发行；在线/离线和测试分支重新安装仍需实测。
- 备份、日志、报告、映射、符号、Crypto.json 保持私有并放在 depot 外；备份未做静态加密。报告不复制密钥值，但路径也可能保密。
- 完整备份包括工程内隐藏文件、`.git`、缓存和构建，不涵盖外部依赖/存档/引擎；拒绝链接和连接点，不保证 ACL、备用数据流等元数据。恢复只创建新目录。
- 不删除未知文件、不改密钥。冲突、损坏或 INCOMPLETE 状态应停止；回滚不强行覆盖后续改动。stage 需要支持硬链接的文件系统，失败清理只处理已核实副本，无续传；本机锁不阻止外部编辑器，不协调网络盘/跨主机。
- “一键”不包括安装引擎、兼容性证明、Steam 上传或上线批准。存档、反射、联机、DLC、补丁与性能仍需真实构建验证。

[安全政策](SECURITY.md) · [完整操作限制](docs/USAGE.zh-CN.md) · [发布人工检查表](docs/RELEASE-CHECKLIST.md)

<a id="validation"></a>
## 测试和验证

```shell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
```

CI 覆盖 **Windows / Linux × Python 3.10 / 3.12**：行为、备份恢复、事务、文档命令、模块编译；Windows 另检查 PowerShell 语法。Linux 无桌面显示时跳过 GUI 和 Windows 文件占用测试；Windows CI 执行这些项目。本机 Windows 10 的旧 symlink 测试受权限限制跳过。

Windows、Linux 与 macOS（Python 3.10/3.12 与 Go 原生二进制）的实时构建与测试状态见顶部 CI 徽章与 [Actions](https://github.com/huangzhuzhu75-bit/game-release-guard/actions)；各版本预编译二进制与发布说明见 [Releases](https://github.com/huangzhuzhu75-bit/game-release-guard/releases)。合成夹具不是实际游戏，API 编译不是引擎构建或游戏运行。

[五引擎 Skill 验证](docs/MULTI-ENGINE-SKILL-VALIDATION.md) · [P0 验证](docs/P0-ACCEPTANCE-20261125.md) · [备份验证](docs/FULL-BACKUP-VALIDATION-20261125.md) · [P3 验证](docs/P3-VALIDATION.md) · [Skill 验证](docs/SKILL-VALIDATION-20261125.md)

## 目录结构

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

[MIT + Commons Clause](LICENSE)。可免费使用、复制和修改，包括用于商业游戏开发与发布流水线；用本工具制作并发布的游戏可自由销售。禁止的是出售本软件本身，包括将其作为付费托管或付费支持服务提供。v0.8.5 及以前的版本仅以 MIT 许可证发布；Commons Clause 条款自下一版本起适用。第三方引擎、SDK、保护器仍适用各自许可证。本仓库不分发商业保护器或引擎二进制。[来源记录](docs/SOURCES.md)

Unity、Unreal、Steam 是各自权利人的商标，本项目与其无隶属或背书关系。

## 路线图与社区

`game-release-guard` 将持续深耕 **Unity 6、Unreal 5、Godot 4、Cocos Creator 与 GameMaker** 的游戏发版前防护，把单引擎实测与零负担体验做到极致。

面向更广泛的软件交付场景，我们正在推进从 `game-release-guard` 演进而来的全软件栈发布加固与抗 AI 逆向套件：**ShipArmor (SA)**。它在五大游戏引擎的基础上，进一步把防护能力扩展到全栈产物：

- **全软件产物覆盖**：除五大游戏引擎外，扩展覆盖 **Web / JS / TS**、**Electron / ASAR**、**WASM**、原生 **PE / ELF / Mach-O**、**.NET / Go / Rust / Python**、移动端 **APK / DEX**，以及 **AI 模型与 MCP 配置**。
- **核心工程原则**：延续纯本地离线、零依赖零膨胀、零内核驱动、零杀软误报，并坚持**柯克霍夫原则**（源码公开也不怕 AI 翻底朝天）。
- **同样友好的许可口径**：采用 **`MIT + Commons Clause`**（免费源码公开，商业软件与游戏均可自由使用和销售）。

欢迎加入我们的免费源码公开开发者社区，交流发版防逆向经验、提交目标格式与引擎适配需求，或第一时间跟进 ShipArmor (SA) 的进展：

- **Discord 社区**：[BoBopig Dev Lab](https://discord.gg/u9CmGFhzvc)

## 贡献与反馈

欢迎最小合成复现、文档改进和带版本/证据的兼容性结果。先读 [CONTRIBUTING.md](CONTRIBUTING.md)，保留旧测试、备份/回滚与证据边界。使用疑问、经验交流与功能想法欢迎前往 [Discussions 讨论区](https://github.com/huangzhuzhu75-bit/game-release-guard/discussions) 或加入 [BoBopig Dev Lab Discord 开发者社区](https://discord.gg/u9CmGFhzvc)；[提交 Issue](https://github.com/huangzhuzhu75-bit/game-release-guard/issues) 前请移除源码、资源、密钥及个人信息；安全问题按 [SECURITY.md](SECURITY.md) 处理。

---

[English](README.md) · **简体中文** · [繁體中文](docs/i18n/README.zh-TW.md) · [日本語](docs/i18n/README.ja.md) · [한국어](docs/i18n/README.ko.md) · [Español](docs/i18n/README.es.md) · [Français](docs/i18n/README.fr.md) · [Deutsch](docs/i18n/README.de.md) · [Português (BR)](docs/i18n/README.pt-BR.md) · [Русский](docs/i18n/README.ru.md) · [العربية](docs/i18n/README.ar.md) · [हिन्दी](docs/i18n/README.hi.md)
