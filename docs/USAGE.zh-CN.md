# 详细操作参考（v0.8.8）

[中文首页](../README.zh-CN.md) · [English overview](../README.md) · [Discord 社区](https://discord.gg/u9CmGFhzvc)

以下保留 `v0.8.8` 完整操作边界与命令参考，覆盖零 Python 单文件原生版 `grg`（CLI、离线网页控制台 `grg ui`、15 工具本地离线 stdio MCP 与一键接入 AI）及兼容 Python 3.10+ 工具链（`python -m steam_release_guard`）；首页提供更短的安装入口。`v0.8.8` 新增试玩包防漏检（`grg demo-check` + 网页控制台 + 第 15 个离线 MCP 工具 `grg_demo_check`，拦截公开 Demo/Playtest 误夹带的正式版关卡/脚本/资源、拒收重复路径与重复 JSON 键、支持 `--strict-hash` 与显式 `unchecked_mutable_paths`、锁文件返回 `Inspection incomplete`），并修复 CI `macos-latest` 运行器与 Windows 内核排他锁单测。

## 一键接入 AI 助手（`grg setup-ai`）与 9 语种自动触发

下载单个原生 `grg` 可执行文件后，无需另下 Skill ZIP，一条命令即可将内嵌 17 个文件的 Skill 与本地离线 stdio MCP 接入本机 **Claude Code、Cursor、OpenAI Codex 与 Antigravity / OpenClaw（`~/.agents`）**：

- **9 语种自然语义自动触发（`SKILL.md`）**：[SKILL.md](../skills/game-release-guard/SKILL.md) 与 [SKILL.en.md](../skills/game-release-guard/SKILL.en.md) 内置 **中文、English、日本語、한국어、Español、Français、Deutsch、Português、Русский** 9 语种自动触发词。当开发者用上述任意语言要求在 Steam/itch 上架前对游戏构建做加固、防反编译、防解包、代码混淆、清理 `.pdb`/`.map` 或封包审计时，AI 助手即可自动触发 Game Release Guard。
- **单文件内嵌 Skill + 默认 100% 只读预览**：全部 17 个 Skill 文件通过 Go `//go:embed` 直接内嵌在 `grg` 单文件中。默认运行 `grg setup-ai` 只检测本机已安装的 AI 客户端目录（`~/.claude`、`~/.cursor`、`~/.codex`、`~/.agents`），展示精确 Skill 安装路径与本地离线 stdio MCP 配置路径（`~/.claude.json`、`~/.cursor/mcp.json`、`~/.codex/config.toml`、`~/.agents/mcp.json`），**不加 `--apply` 接触 0 个文件**。
- **显式安装与 `.bak` 自动备份（`--apply`）**：传入 `--apply` 后，幂等写入内嵌 17 文件 Skill；修改任何已有 JSON 或 Codex `config.toml` 前先自动创建时间戳 `.bak` 备份，通过原子替换仅安全合并 `"game-release-guard"` 本地离线 stdio MCP 条目（100% 保留原有其他 MCP 服务、注释与 TOML 区块），遇到损坏的 JSON 文件自动 fail-closed 拒写。
- **离线网页控制台可视化接入（`grg ui`）**：运行 `./grg ui` 打开本地离线网页控制台，进入 **「一键接入 AI」** 面板即可先只读预览本机 AI 工具，勾选显式确认后点击安装并查看写入路径与 `.bak` 备份路径。

```shell
# 1. 默认 100% 只读预览（接触 0 个文件，自动检测本机已安装的 AI 客户端）
./grg setup-ai

# 2. 显式安装单文件内嵌 9 语种 Skill，并以 .bak 备份安全合并本地离线 stdio MCP
./grg setup-ai --apply

# 按需指定单个客户端，或在隔离目录输出 JSON 预览
./grg setup-ai --client cursor --apply
./grg setup-ai --client claude --apply
./grg setup-ai --home "D:/tmp/test-home" --json
```

## 一键自动识别单机/联机模式（`--profile auto`）与 3 档离线 WebUI 切换

`v0.8.8` 在 Go 原生 CLI、Python CLI、离线网页控制台（`grg ui` 顶栏 3 档切换：**自动识别** / **单机纯本地** / **联机 / 含服务端**）与 15 工具本地离线 stdio MCP 全链路默认启用 **`--profile auto` 一键自动识别**（别名 `--mode`），同时随时支持手动切换覆盖：

| 模式 | CLI 参数（别名 `--mode`） | 判定方式 | 检查项与边界重点 |
| --- | --- | --- | --- |
| **一键自动识别**（默认） | `--profile auto` | 只读快速扫描工程与打包目录中的联机 SDK（`Mirror`、`FishNet`、`Photon`、`Unity.Netcode`、`Nakama`、`PlayFab`、`SteamNetworkingSockets`、`EpicOnlineServices`、`ENetMultiplayerPeer`、`WebSocketPeer`、`MultiplayerPeer`、`OnlineSubsystem`、`SocketIO`、`DedicatedServer`、`WebSocket`）、非本机 API/登录/匹配/热更新地址（自动忽略常见文档与协议 URL）以及游戏热更/补丁通道。 | **0 个联机信号 -> 自动判定为 `offline`**（纯单机本地，零服务器要求）；**>= 1 个信号 -> 自动切入 `online`** 并输出精确的 `profile_detected_signals`。 |
| **单机纯本地**（手动覆盖） | `--profile offline` | 强制启用纯单机本地模式（`profile_source: manual`） | 执行全部本地包体加固与发布卫生检查：剥离 `.pdb`/`.map`/内联源码映射与调试符号、高熵字面量密钥排查、包外独立签名密钥、每次构建随机种子、定向混淆/加密与免驱动 OS 文件锁，并标记单机包遗留的 `localhost`/`127.0.0.1`/staging 开发地址（`OFFLINE_LEFTOVER_DEV_ENDPOINT`）。**严格遵守纯单机零服务器原则，绝不建议单机开发者自建服务器或把逻辑迁到服务端。** |
| **联机 / 含服务端**（手动覆盖） | `--profile online` | 强制启用联机 / 含服务端模式（`profile_source: manual`） | 执行全部本地检查，并**额外**阻断非本机明文 `http://`/`ws://` 接口（`ONLINE_CLEARTEXT_ENDPOINT`）与 TLS 证书校验绕过（`ONLINE_INSECURE_TLS`），标记客户端误带管理/服务端密钥或 `.env` 文件（`ONLINE_CLIENT_AUTHORITY_RISK`），输出客户端与服务端权威边界清单。 |

```shell
# Go 原生单文件：启动 3 档模式切换的离线网页控制台，或通过 CLI 指定部署模式
./grg ui
./grg audit "D:/Games/MyGame" --build "D:/Builds/MyGame-Win64"
./grg audit "D:/Games/MySinglePlayerGame" --build "D:/Builds/MyGame-Win64" --profile offline
./grg audit "D:/Games/MyMultiplayerGame" --build "D:/Builds/MyGame-Win64" --profile online
./grg godot scan "D:/Games/MyGodotGame" --profile auto
./grg cocos scan "D:/Games/MyCocosGame" --build "D:/Builds/MyCocosNative" --profile auto
./grg gamemaker scan "D:/Games/MyGMGame" --build "D:/Builds/MyGMWin" --profile auto
```

```powershell
# 兼容 Python 工具链：plan / audit 同步支持 --profile auto|offline|online（别名 --mode）
python -m steam_release_guard plan 'D:/Games/MyGame' --profile auto
python -m steam_release_guard audit 'D:/Games/MyGame' --build 'D:/Builds/MyGame-v1' --profile offline
python -m steam_release_guard audit 'D:/Games/MyGame' --build 'D:/Builds/MyGame-v1' --profile online
```

## 按需更新检查、离线补丁增量对比与热更通道识别

工具严格坚持 **默认 100% 离线、零遥测、零偷跑联网**，并提供三层更新与补丁检测能力：

1. **按需工具更新检查（`grg update-check`）**：启动 CLI、网页控制台或本地离线 stdio MCP 时绝不自动联网。仅当用户主动运行 `update-check` 或在 `grg ui` 顶栏主动点击 **「检查更新」** 按钮（点击前始终处于 `v0.8.8 · 离线` 状态）时，才查询 GitHub Releases API（5 秒超时，遵循 `HTTP_PROXY`/`HTTPS_PROXY`，支持 `--api-url` 本地测试覆盖），返回结构化 `UP_TO_DATE` / `UPDATE_AVAILABLE` / `OFFLINE` 与 `sha256sums_url`，绝不自动下载或静默替换本机可执行文件。
2. **100% 离线补丁增量对比（`grg patch-check` + 本地离线 stdio MCP 工具 `grg_patch_check`）**：按 SHA-256 将新补丁构建目录与上一版构建目录或封包/暂存/完整性清单 JSON 逐文件比对，精准输出新增/修改/删除文件清单、字节增量、`patch_detected` 与 `re_seal_required`，并直接阻断补丁中新混入的 `.pdb`、`.map`、`.env`、私钥文件或高熵字面量泄露（存在阻断项时退出码为 `2`）。
3. **100% 离线试玩包防漏检（`grg demo-check` + 第 15 个本地离线 stdio MCP 工具 `grg_demo_check`）**：通过 `grg demo-check --init-allowlist <file> --build <dir>` 从干净试玩包生成确定性排序白名单 JSON（含逐文件 SHA-256），随后通过 `grg demo-check --build <dir> --allowlist <file> [--strict-hash]` 拦截未授权的正式版场景/脚本/资源（`DEMO_SCOPE_UNEXPECTED_FILE`，退出码 `2`），报告缺失文件（`DEMO_SCOPE_MISSING_FILE`），显式列出跳过哈希的可变路径（`unchecked_mutable_paths`），遇到锁文件或不可读文件返回 `Inspection incomplete`（退出码 `1`）。本地离线 stdio MCP 现提供 **15 个纯离线工具**（13 个只读工具 + 2 个 `dry_run=false` 且 `confirm=true` 双门控写入工具；按完整序列化 JSON-RPC JSONL 响应行严格执行 32 KiB 预算，大错误/差异保留 `isError: true` 并自动通过 `grg_read_chunk` 严格 UTF-8 分页；MCP 全程 100% 离线，仅通过本机 stdio 通信，绝非远程服务）。
4. **跨平台纯字节 Windows Authenticode 签名与 Win11 智能应用控制 (`0x11C7`) 检测（`WIN_UNSIGNED_PE_SAC_RISK`）**：在 `audit` 与 `godot scan --build` / `cocos scan --build` / `gamemaker scan --build`（及对应 MCP 工具）中自动扫描 Windows `.exe`/`.dll` 的 PE32/PE32+ `DataDirectory[4]` 与 `WIN_CERTIFICATE` PKCS#7（`0x0002`）结构，零依赖 `signtool.exe`。未签名或证书表截断时输出 `WIN_UNSIGNED_PE_SAC_RISK`（默认 `warn`，加 `--fail-on-warnings` 退出码 `2`），提示提前 1 到 2 周申请代码签名证书并在开启 SAC 的 Win11 机器实机验证；非 PE 构建零误报；遇到被锁定或不可读的 `.exe`/`.dll` 时显式返回 `Inspection incomplete`（退出码 `1`）。
5. **游戏热更与补丁通道自动识别（集成于 `--profile auto`）**：自动检测真实游戏热更/补丁信号（`project.manifest`、`version.manifest`、`hot-update`、`Addressables` 远程 catalog URL、`AssetBundle` 远程 URL、`PatchDownloader`、`SteamAutoUpdate` 与第三方更新器），输出 `update_channel_detected: true` 与匹配信号，并提示使用 HTTPS + Ed25519 补丁签名校验，防止单机或联机游戏的 DLC / 热更包被篡改劫持。

```shell
# Go 原生单文件：按需自检更新（默认 100% 离线，绝不静默联网）
./grg update-check

# Go 原生单文件：100% 离线补丁增量对比（支持旧构建目录或旧清单 JSON 作为基线）
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Builds/MyGame-v1.0"
./grg patch-check "D:/Builds/MyGame-v1.1" --baseline "D:/Trust/v1.0-manifest.json"

# Go 原生单文件：100% 离线试玩包防漏检（生成白名单并拦截未授权的正式版文件）
./grg demo-check --init-allowlist "D:/Trust/demo-allowlist.json" --build "D:/Builds/MyGame-Demo"
./grg demo-check --build "D:/Builds/MyGame-Demo" --allowlist "D:/Trust/demo-allowlist.json" --strict-hash

# 启动 15 工具本地离线 stdio MCP（内置 grg_demo_check 与 grg_patch_check，纯本机标准输入输出通信）
./grg mcp --lang bilingual
```

```powershell
# 兼容 Python 工具链：按需更新检查、离线补丁增量对比、试玩包防漏检与 15 工具本地离线 stdio MCP
python -m steam_release_guard update-check --json
python -m steam_release_guard patch-check 'D:/Builds/MyGame-v1.1' --baseline 'D:/Builds/MyGame-v1.0' --json
python -m steam_release_guard patch-check 'D:/Builds/MyGame-v1.1' --baseline 'D:/Trust/v1.0-manifest.json' --json
python -m steam_release_guard demo-check --init-allowlist 'D:/Trust/demo-allowlist.json' --build 'D:/Builds/MyGame-Demo' --json
python -m steam_release_guard demo-check --build 'D:/Builds/MyGame-Demo' --allowlist 'D:/Trust/demo-allowlist.json' --strict-hash --json
python -m steam_release_guard mcp --lang bilingual
```

## 双击使用

1. 下载并解压仓库；本机需有 **Python 3.10+，含 tkinter**。无需 `pip install`，无需管理员权限。引擎构建另需原工程对应的引擎、许可证和 Windows 构建组件。
2. 双击 **`Launch.cmd`**。如果自动寻找 Python 失败，把已有 `python.exe` 的完整路径写入 `.local/python-path.txt`，或设置进程环境变量 `SRG_PYTHON`。工具不会自行下载 Python。
3. 选择工程根目录，先点击“检查工程 / 发布包”或运行 `plan`。首次试用先关闭引擎和同步工具，点击 **完整备份**，完成后用 **恢复完整备份…** 创建新副本，再把“工程目录”切换到该副本。
4. 点击 **一键适配**，审阅修改范围与完整备份位置。工具先复制并核验所选工程的全部文件，成功后才开始适配；失败就停止。
5. 通过“生成构建脚本…”生成并运行对应版本的构建命令；Unity 也可直接使用新增的菜单入口。选择实际发布包，再执行检查。
6. 如需分离符号，选择三个互不嵌套的目录：原构建、空发布目录、空私有符号目录。复制并校验后，对新发布目录重新检查。

“一键”指配置适配、安装 Unity 构建入口和生成检查报告；它不会替你安装引擎、判断插件兼容性、打包上传 Steam 或批准游戏上线。

## 先保留完整工程，再尝试

每次有文件需要修改的 `apply` 都先创建独立的 **完整工程文件备份**，没有跳过备份开关。默认在工程旁的 `<工程名>.srg-backups/<时间编号>/`，也可用 GUI“备份位置…”或 CLI `--backup-dir` 选择工程外的目录。目录里是 `project/` 原文件副本和 `srg-project-backup.json` 校验清单。

- 复制工程目录内全部普通文件、隐藏文件、`.git`、`.meta`、资源、配置、缓存、已有构建和空目录，不按 Git 忽略规则省略。工程大，备份和核验就需要相应空间与时间。
- 源文件和副本均重新核验 SHA256；磁盘不足、文件占用、源文件变化、损坏或取消都会停止，INCOMPLETE 备份不能用于恢复。已完成备份不自动删除。
- 点击“完整备份”可先单独备份；点击“恢复完整备份…”会核验后创建**新的工程副本**，保留当前工程。首次试用可先恢复副本，再对副本适配。
- 这是工程根目录内的文件内容备份。工程外的本地依赖、玩家存档、引擎和系统环境不在范围内；链接/连接点直接拒绝，不能跳过后假称完整。文件所有者、ACL、NTFS 备用数据流和完整文件系统元数据不保证保留。操作前关闭编辑器和同步工具；不提供系统快照或硬件故障保证。

```powershell
python -m steam_release_guard backup 'D:/Games/MyGame' --backup-dir 'D:/PrivateBackups/MyGame' --dry-run --json
python -m steam_release_guard backup 'D:/Games/MyGame' --backup-dir 'D:/PrivateBackups/MyGame' --yes --json
# 将“时间编号”替换为上一条输出的实际 backup_path
python -m steam_release_guard backup-verify 'D:/PrivateBackups/MyGame/时间编号' --json
python -m steam_release_guard backup-restore 'D:/PrivateBackups/MyGame/时间编号' --output 'D:/Games/MyGame-Restored' --dry-run --json
python -m steam_release_guard backup-restore 'D:/PrivateBackups/MyGame/时间编号' --output 'D:/Games/MyGame-Restored' --yes --json
```

恢复输出目录必须不存在；失败时保留部分输出和相邻的 `.srg-restore.json`，状态为 INCOMPLETE。检查原因后选择另一个新目录重试，不覆盖原工程。备份含源码、资源和可能的密钥，保持本地私有，不上传 GitHub 或 Steam。详见 [完整备份与恢复](../workflows/backup.md)。

测试范围与实物验证记录见 [完整备份验收](../docs/FULL-BACKUP-VALIDATION-20261125.md)。

## 会做什么

| 项目 | 自动执行 | 仍需验收 |
| --- | --- | --- |
| Unity 6 | 安装 Editor-only 构建入口；构建时选择 IL2CPP、Windows x64、非开发模式，关闭脚本调试和性能分析，构建后恢复原设置 | IL2CPP 模块、C++ 工具链、AOT/反射、原生插件、存档、多人模式 |
| Unreal 5 | 修改 `DefaultGame.ini`：`BuildConfiguration=PPBC_Shipping`、`IncludeDebugFiles=False`；保留其他配置和数组 | 平台 INI、Launch Profile、源码 Target 规则、UAT 实际日志与最终运行行为 |
| 开发入口 | 检索候选调试菜单、作弊命令、Shipping 覆盖；检查发布包符号、Unity `boot.config` 和非 Shipping 命名 | 文本命中可能是假阳性；Blueprint、场景、Prefab、二进制插件和运行时快捷键需实测 |
| 资源暴露 | 列出散装音频、模型、贴图、源码及容器；可选启用已有密钥的 UE Pak 索引加密 | Unity 资源内容、Pak 内容与 IoStore 分开验收；扩展名不能证明加密 |
| 私有符号 | 复制分离 PDB、MDB、debug/sym 文件及 Unity 的 do-not-ship 文件夹，保存 SHA256 对照清单 | UE 未暂存到包内的符号仍在构建输出中，需要另行保留并核对同一版本 |
| Steam DRM | 提供独立的显式选择脚本，保留输入 EXE，输出新文件 | 需要 Steamworks 权限；会上传 EXE 给 Valve；需要测试分支重新安装验收 |

## 引擎适配边界

**Unity**

- 安装位置：`Assets/SteamReleaseGuard/Editor/`。安装本身不更改 `PlayerSettings`，不会令现有构建自动变成 IL2CPP。
- 在 **File → Build Profiles** 选择 Windows 的平台配置，切到 Windows x64，并启用需要发布的场景。
- 使用 **Tools → Steam Release Guard → Build Windows Release**，选择新的空输出目录。
- 首版拒绝自定义 Build Profile，避免悄悄忽略其场景、PlayerSettings 和宏覆盖。已有 Addressables、AssetBundle、自定义构建流水线需单独集成；本工具不负责生成这些内容。
- 使用 Unity 编辑器的普通 Build 按钮或其他构建脚本不会自动受到本适配器保护。适配器只校验自己的构建。
- `finally` 恢复正常退出时的后端、开发、调试、分析和子目标设置；Unity 崩溃或进程被强制终止时，需要检查这些设置或从项目版本控制恢复。
- IL2CPP 仍含可逆向的原生代码与元数据，不加密资源。不要自行删除 `global-metadata.dat`。

**Unreal**

- 通过 `EngineAssociation` 识别 UE 5.x；GUID / 自编译引擎关联只能检查，适配前需人工核实版本，不自动升级引擎。
- 可选的 `--encrypt-pak-index` 要求在 **Project Settings → Encryption** 已生成非零的 256-bit 主密钥。不会生成、轮换或打印密钥。
- 该选项写入 `UsePakFile=True` 和 `bEncryptPakIndex=True`，保留 `bUseIoStore`。Pak 索引加密不能证明 `.utoc/.ucas` 或资源主体受到保护。
- 不自动启用 `Encrypt All Asset Files`。已经启用时提示检查加载耗时、补丁大小和更新兼容性。
- `DefaultCrypto.ini` 与本地备份可能含私有密钥；本工具不会把它们上传到此仓库。请按团队密钥管理办法保存，不能因客户端有密钥就宣称无法提取。

## CLI

在仓库根目录运行（下面 `python` 指 Python 3.10+）：

```powershell
# 只预览文件清单；不创建状态目录，不写工程
python -m steam_release_guard plan 'D:/Games/MyGame'

# 先预览；确认本次范围后才使用 --yes 写入
python -m steam_release_guard apply 'D:/Games/MyGame' --dry-run --json
python -m steam_release_guard apply 'D:/Games/MyGame' --yes --json

# Unreal 可选索引加密；必须先在引擎内建立有效密钥
python -m steam_release_guard apply 'D:/Games/MyGame' --encrypt-pak-index --dry-run --json

# 检查实际 Steam depot 内容目录
python -m steam_release_guard audit 'D:/Games/MyGame' --build 'D:/Builds/MyGame-v1'

# 私有符号单独归档，保留原始构建；不会自动删除其他可疑文件
python -m steam_release_guard stage 'D:/Builds/MyGame-v1' `
  --release 'D:/Release/MyGame-v1' --symbols 'D:/PrivateSymbols/MyGame-v1' --dry-run --json

# 回滚最近一次未回滚的适配
python -m steam_release_guard rollback 'D:/Games/MyGame' --dry-run --json
```

构建脚本只生成、不执行；使用原项目准确版本的 `Unity.exe` 或 `RunUAT.bat`：

```powershell
python -m steam_release_guard build-script 'D:/Games/MyGame' `
  --tool 'D:/Engines/Unity/Editor/Unity.exe' `
  --output 'D:/Builds/MyGame-v2' --save 'D:/Builds/build-my-game-v2.ps1' --dry-run --json
```

Unreal 生成 `BuildCookRun -platform=Win64 -clientconfig=Shipping -serverconfig=Shipping -nodebuginfo` 等参数；现有 `bUseIoStore=True` 时增加 `-iostore`。不要用历史 Development 产物填入新构建目录。脚本路径拒绝 `% ! & | < > ^` 等批处理特殊字符，支持空格、中文和单引号。

写操作预览后，用户明确授权才将 `--dry-run` 换为 `--yes` 执行。不加两者时，交互终端询问；非交互/JSON 模式返回 `CONFIRMATION_REQUIRED`。`--json` 输出单个结果对象，`--progress` 向 stderr 输出阶段事件，GUI 同步提供进度和取消按钮。备份/复制阶段可取消，项目写入、回滚和最终提交阶段不可取消。

退出码：`0` = 完成或预览；`1` = 操作错误；`2` = 自动检查阻断（适配可能已保存）；`3` = 尚未确认；`130` = 取消。`audit --fail-on-warnings` 也将候选风险作为 CI 失败。

**退出码 0 不代表可上线。** 没提供发布包时是工程检查；所有报告保留 `REQUIRES_MANUAL_REVIEW` 或 `BLOCKED`，不会把缺失的实机证据算作通过。`review` 是需要人工验证，`warn` 是需要判断的候选问题，`fail` 是已检出的发布阻断项。

报告默认在工程 `.steam-release-guard/reports/latest/`；`--report-dir` 必须使用新的空目录或本工具已有的报告目录。报告列出路径和规则，不复制源码片段或密钥值。

## Steam DRM：独立操作

先阅读 [Valve Steam DRM 文档](https://partner.steamgames.com/doc/features/drm)。该服务在服务器端包裹可执行文件，**会把原始 EXE 上传给 Valve**。

```powershell
./scripts/Invoke-SteamDrm.ps1 `
  -SteamCmd 'D:/Steamworks/tools/ContentBuilder/builder/steamcmd.exe' `
  -AppId 123456 -Account 'your_build_account' `
  -InputExe 'D:/Release/MyGame/Game.exe' `
  -OutputExe 'D:/ReleaseWrapped/MyGame/Game.exe' `
  -AcknowledgeExecutableUpload
```

目录需事先存在，输出文件必须是新文件。SteamCMD 自行处理登录 / Steam Guard；不要把密码写进脚本。`-Flags` 支持官方列出的 `0 / 6 / 32 / 38`，默认 `0`；兼容性模式请按官方说明测试。

脚本不替换原 EXE、不上传 depot、不改上线分支。审核新输出、按发行流程签名、放入新暂存副本，再从测试分支重新安装，验证正版玩家的在线、离线、Steam 启动、存档和联机体验。愿望单与销售比例不能证明盗版损失。

## 恢复与测试

每次有修改的适配先完成工程外的完整文件备份，再保存本次待修改文件的原件并核对 SHA256，最后写新内容。逐文件回滚备份及事务记录仍在 `.steam-release-guard/backups/`，并记录完整备份位置。schema 2 包含状态、数量及日志校验，仍支持旧 schema 1 回滚。后续修改、日志/备份损坏会阻止恢复。写入失败保留日志，解决文件占用/空间不足后可重复 rollback。不要删除恢复目录或锁文件。

同一主机通过 OS 文件锁保守串行化写任务（包括未传工程参数的旧 stage 调用），另有工程锁。默认锁目录在系统临时目录的 `steam-release-guard-locks`；若需指定 D 盘位置，为本工具所有进程设置同一 `SRG_LOCK_DIRECTORY`。不要在操作过程中更换它。锁不阻止外部编辑器，也不支持跨主机/网络盘协调。进程退出后锁自动释放；磁盘预检不能排除复制过程中空间被其他程序耗尽。

stage 使用独立事务；发布目录 `.srg-stage.json` 只有完成后才为 COMPLETE，失败为 INCOMPLETE 并阻断 audit。私有目录保存 `srg-stage-journal.json`。安全清理只删除经核验的失败副本，保留原构建、未知文件与恢复日志：

```powershell
python -m steam_release_guard stage-cleanup 'D:/PrivateSymbols/MyGame-v1/srg-stage-journal.json' --dry-run --json
```

授权清理范围后换为 `--yes`。本版不提供续传。stage 提交副本使用同卷硬链接避免覆盖，输出文件系统需支持硬链接（例如 NTFS）；不支持时会安全失败。初始记录尚未落盘就发生写满/断电，可能需要人工处理空目录或临时记录；不保证硬件断电恢复。SHA256 用于校验意外损坏，不是防恶意篡改签名。

回滚保留本地恢复记录，以及 Unity 后来生成的目录 / `.meta` 文件。不要将 `.steam-release-guard` 复制进 Steam depot；它包含私有工程备份。工具不为用户工程自动执行 Git 提交。

```powershell
python -m unittest discover -s tests -v
python -m compileall -q steam_release_guard
# 已安装 Unity 的机器上，仅编译适配器并核对 API；不打包游戏、不下载依赖
./scripts/Test-UnityAdapter.ps1 -UnityEditor 'D:/Engines/Unity/Editor/Unity.exe'
```

GitHub Actions 覆盖 Windows / Linux、Python 3.10 / 3.12 的工具测试，不含 Unity / Unreal 许可证、引擎下载、游戏构建或 Steam 凭据。

更多：[P0 实施前审查](../docs/V2-P0-REVIEW.md) · [P0 验证记录](../docs/V2-P0-VALIDATION.md) · [发布人工验收表](../docs/RELEASE-CHECKLIST.md) · [来源与复用评估](../docs/SOURCES.md) · [v0.1 验证记录](../docs/VALIDATION.md) · [安全边界](../SECURITY.md)

MIT + Commons Clause（v0.8.5 及更早版本保持纯 MIT）。Unity、Unreal、Steam 为各自权利人的商标，本项目与其无隶属关系。
