[简体中文](INSTALL.md) | [English](INSTALL.en.md)

# Game Release Guard：通用安装与使用

下载一次，适用于 Unity、Unreal、Godot、Cocos Creator 和 GameMaker。一个核心 Skill 根据项目选择引擎知识，不需要 Python 或本地工具。

## 交给 AI

```text
请读取 https://github.com/huangzhuzhu75-bit/game-release-guard 的 README.md 和 skills/game-release-guard/SKILL.md。
为当前游戏项目安装并使用整个 game-release-guard Skill 目录，包括 engines/ 和 LICENSE；支持原生 Skill 时使用项目级安装，否则按 Markdown 阅读。
先识别引擎和版本，只加载对应引擎文档。保留已有指令，不覆盖同名文件，不改全局配置、不安装额外软件。
安装后说明实际路径，等待任务：我说“检查”就只读；明确要求“加固”时，在范围内备份后实际修改和验证。不擅自上传工程或生成独立报告。
```

## 手动下载

下载 [独立 Skill ZIP](https://github.com/huangzhuzhu75-bit/game-release-guard/raw/refs/heads/main/downloads/game-release-guard-skill.zip)，解压并保留整个 `game-release-guard/` 目录（共 17 个文件）：双语核心 [SKILL.md](SKILL.md) / [SKILL.en.md](SKILL.en.md)、`engines/` 五大引擎中英双语知识、双语说明/示例及 [LICENSE](LICENSE)。不要只复制 SKILL.md 而遗漏引擎文件。

让 AI 读取该目录下的 SKILL.md；它先识别项目，再加载对应引擎文件。支持原生 Skill 的客户端使用其当前版本的项目级安装方式，其他工具直接读 Markdown。不能访问文件的助手可阅读你提供的核心及对应引擎文档内容，不要为安装而上传游戏、资源或密钥。

## 三种用法

- **开发**：“使用 Game Release Guard，先检查【工程路径】的引擎版本，按安全规范开发【功能】。”
- **检查**：“只读检查【工程路径】，在对话中指出文件位置、风险和建议；不改文件、不运行构建、不生成报告。”
- **加固**：“帮我加固【工程路径】的【明确范围】。核对已有修改和保护，建立可恢复备份后实施适用修改，验证并在对话中说明结果；不换生产密钥、不上传、不生成报告。”

[五引擎示例](EXAMPLES.md)。本 Skill 全套提供中英双语正文（[SKILL.md](SKILL.md) / [SKILL.en.md](SKILL.en.md) 与 `engines/*.en.md`），并要求助手始终用你的提问语言回复。安装 Skill 本身不会加密游戏；加固需要 AI 能访问工程且用户已授权具体范围。

## 更新、迁移与移除

旧名称为 steam-release-guard。先备份旧 Skill 和用户改动，比较差异，再迁移到 `game-release-guard`；同一客户端不要同时启用两份同名/旧名知识副本。保留已有项目指令，只更新你添加的 Skill 引用，不覆盖全局配置。

更新时复制完整目录，不能只更新核心文件。移除时仅移除本次安装的 Skill 与引用，不删除游戏代码或备份。安装/卸载 Skill 不会应用或回滚游戏保护。

完整仓库另提供零 Python 全平台单文件原生版 `grg`（v0.8.8，内置 `grg setup-ai` 一键接入本地 AI 助手：默认只读预览，加 `--apply` 安装内嵌 9 语言自动触发 Skill 并以 `.bak` 备份安全合并本地离线 stdio MCP；`grg demo-check` 只核对试玩包文件路径和指定哈希，不展开资源包；默认 `--profile auto` 一键自动识别单机纯本地 / 联机含服务端及游戏热更/补丁通道，支持 `--profile offline` / `--profile online` 手动覆盖、锁文件/不可读输入 `Inspection incomplete` 守卫、纯离线构建补丁差异与重复清单路径拒收检查 `grg patch-check` 与显式触发更新检查 `grg update-check`；覆盖 Unity 6、Unreal 5、Godot 4.x、Cocos Creator 3.x/4.x 与 GameMaker，含三态双语离线控制台 `grg ui` 与 15 工具本地离线 stdio MCP `grg mcp [--lang bilingual|zh|en]`，内置 `grg_demo_check` 与 `grg_patch_check`、按完整序列化 JSON-RPC 响应行执行的 32 KiB 预算与 `grg_read_chunk` 严格 UTF-8 分页）及兼容 Python CLI / GUI / 15 工具本地离线 stdio MCP（`python -m steam_release_guard mcp [--lang bilingual|zh|en]`，含 `grg_demo_check` / `grg_patch_check` / `grg_godot_scan` / `grg_cocos_scan` / `grg_gamemaker_scan` / `grg_read_chunk`）。只有需要本地工具或本地离线 stdio MCP 时才获取完整仓库并先读真实 CLI/工作流；Cocos Creator 与 GameMaker 无本地自动加密器，独立 Skill 本身始终不需要 Python。

[简体中文](INSTALL.md) | [English](INSTALL.en.md)
