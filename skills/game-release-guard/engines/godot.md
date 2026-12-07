[简体中文](godot.md) | [English](godot.en.md)

# Godot 4.x 安全开发与加固

先按核心 Skill 选择开发、只读检查或授权加固。本文件只在 Godot 工程加载。核对日期：2026-11-27；以下 **4.5 文档**是明确基线，不表示每个 4.x 小版本的参数相同。

## 识别与代码边界

- 读 `project.godot`、`export_presets.cfg`、实际 Editor 和导出模板版本/平台/架构；`config_version=5` 不是 Godot 5，`config/features` 不保证给出精确补丁号。另查 `.csproj`、`.gdextension`、原生库和构建记录，区分 GDScript、C#、GDExtension。
- 4.5 的 GDScript 导出模式包括 Text、Binary tokens、Compressed binary tokens；二进制 token 和压缩都不是原生机器码或加密。选项/数值以目标版本为准，不照搬旧版脚本导出选项。
- C# 程序集与 GDExtension 原生代码仍可分析，动态库/符号可能在 PCK 外。不能把秘密移进 C# / C++ 就视为安全，也不能删除必需的库。
- 检查运行时调试菜单、远程调试参数、Editor 插件和 Autoload。按版本使用 `OS.is_debug_build()` 等条件并核对 Release 模板；运行条件不等于相关代码从产物物理移除。多人敏感操作仍需服务端验证。

## PCK AES-256 前提与实施

1. 已授权加固时，先核对 preset、已有保护与密钥来源、资源加载和过滤规则，保留原配置并核验工程外备份。
2. **必须使用相同密钥自行编译匹配版本的 Export Templates**，在 preset 选择对应平台/架构的自定义模板。官方预编译模板不满足此流程；没有匹配模板时，不留下会破坏运行的加密配置，也不宣布加密成功。
3. 模板编译使用 `SCRIPT_AES256_ENCRYPTION_KEY`，与导出时的 AES-256 密钥一致。局部检查编码、长度和匹配关系但不显示值；经受控私有环境传入，不提交 Git、不写日志或聊天。不要自动生成/轮换生产密钥，不修改 Godot 引擎核心。模板编译只在已授权并具备工具链的环境进行。
4. 配置要加密的 include / exclude 过滤器，区分 PCK 文件内容与目录加密。4.5 官方说明 include 为空时不会加密任何文件；散装文件也不自动受保护。按模型、贴图、音频、脚本、场景的加载方式决定范围。
5. 密钥进入客户端模板后仍可被分析或通过运行时解密路径取得。PCK 加密不能代替来源签名、反篡改或服务端校验。

## 产物、补丁与回退

- **Anti-REA 与 PCK 尾部边界**：自动化静态解析器对未加密的独立 PCK v1–v4 及内嵌于可执行文件末尾的 **`GDPC` 尾部定界**（末尾 12 字节含 8B 长度 + `GDPC` 魔数）可 $O(1)$ 定位并枚举全部 `res://` 路径与脚本；启用 `PACK_DIR_ENCRYPTED`（AES-256 目录加密）会令纯静态解包在目录层止步，但切忌往内嵌 PCK 的 EXE 尾部拼接任何额外数据或改写 PE 区段（会直接破坏 `GDPC` 尾部偏移与签名）。另须配合零膨胀语义降噪（清除调试日志、高熵硬编码 Token 与泄露的 `.gd.map`）。
- 核对模板来源/构建证据、导出记录和实际 PCK，不凭开关、后缀或退出码下结论。验证最终游戏启动、首场景/切换、纹理/音频、C# / 扩展库、存档和目标平台；没执行就说明运行未验证。模板缺失时继续调试入口等适用静态加固，保留加密待办。
- PCK/ZIP 可以携带脚本与场景。`load_resource_pack` 成功不代表来源可信；同路径资源可覆盖已加载内容，加载顺序影响补丁。核对 `replace_files`、命名空间和既有 DLC/模组契约，不直接禁掉覆盖而破坏正常更新。
- 加载外来包前检查可信下载渠道、版本绑定与现有签名/来源验证。可一并替换的 hash 清单不是发布者认证；不要声称 Godot 自动验证所有 PCK 的签名。不发明加密器或擅自重写加载器，不删除用户模组功能。
- 比较包顺序、补丁体积、旧版升级、密钥延续、资源加载和耗时。回退时恢复原 preset 与匹配模板到新副本，保留旧构建和符号。

## 本地保护工具链（Godot 4.6.3 / 4.7.2）

仓库提供两套互补入口（区分清晰边界，不混用口径）：

1. **零 Python 全平台单文件原生版（`grg`，纯 Go 标准库，零外部 DLL）**：
   - `grg godot scan`（与 MCP `grg_godot_scan`）：只读扫描 GDScript 并提取字典字面量键白名单。
   - `grg godot plan` / `grg godot build`：隔离副本导出 Windows PCK v3/v4（支持外部固定版本号 Ed25519 签名 `GRG_RELEASE_SIGNING_SEED_HEX` / `GRG_RELEASE_SIGNING_KEY_VERSION`，严禁临时生成密钥），支持加密/明文 PCK 检查、探针核验，以及通过 `--gdmaim-archive <gdmaim-0.4.0.zip>` 原生启用 **GDMaim 0.4.0 GDScript 符号混淆**（校验固定归档与 `gdbc` DLL 哈希、白名单保护、私有 `.gd.map` 落盘与无泄漏检查）。
   - `grg godot pck-inspect`：纯 Go `crypto/aes` 跨平台解析 PCK v3/v4（支持 `--exclude` 过滤）。
   - `grg godot verify`：读取**包外独立保存的可信公钥**（`--trusted-public-key`），离线按原样区分大小写核对 Ed25519 签名、签名版本、清单及每个分发文件的大小与 SHA-256（拒绝包内/包旁公钥）。构建生成的 `release-public.json` 会额外绑定当次 `manifest_sha256`、`build_id` 与 `plan_sha256`；如需保存**长期跨版本可信公钥**，请只保留 `public_key_hex` 和 `signer_version`。
   - `grg godot launch`：原生零 Python / 零外部 DLL 的**逐次签验后启动**（Windows 通过 `FILE_SHARE_READ` 句柄锁定所有分发文件直至游戏进程退出，Unix 使用 `O_NOFOLLOW` 只读文件描述符防 TOCTOU；在哈希完成后、写 `runtime-gate.json` 与拉起进程前以及游戏退出后均重新清点全部文件与子目录，多出任意文件或空子目录即以退出码 2 拒验）。**残余风险**：句柄锁能阻止运行期间改动、删除或重命名清单内的文件，但无法阻止其他进程往普通用户可写目录内新增文件或子目录（例如运行期塞入同名 DLL 或 `override.cfg`），因此正式发布版应安装到普通用户不可写的位置（如具备标准系统权限的 `Program Files` / Steam 安装目录）。
2. **旧 Python M1–M3 兼容流程（`python -m steam_release_guard.protection.godot`）**：
   - 保留自定义 3D AES-256 导出模板源码编译编排（`--enable-3d`）以及 57 KB C 编写的独立 Win64 启动器源码（`native/grg_godot_launcher.c`），供仍在使用原有 Python 流水线的工程兼容沿用。
- **未验证与边界**：冷缓存首次启动性能仍标 `NOT_VERIFIED`；缺匹配编译工具链/自定义模板或外部签名密钥时 fail-closed，不宣称加密或签名生效；仍不替代服务端校验。

## 官方参考

- [4.5：PCK encryption key 与自定义模板](https://docs.godotengine.org/en/4.5/engine_details/development/compiling/compiling_with_script_encryption_key.html)
- [4.5：EditorExportPreset（脚本模式、加密过滤）](https://docs.godotengine.org/en/4.5/classes/class_editorexportpreset.html)
- [4.5：资源包、补丁与模组](https://docs.godotengine.org/en/4.5/tutorials/export/exporting_pcks.html)
- [4.5：OS](https://docs.godotengine.org/en/4.5/classes/class_os.html) · [导出工程](https://docs.godotengine.org/en/4.5/tutorials/export/exporting_projects.html)

导出总览页有可能过时的提示，具体参数交叉核对目标版本 API/编辑器。Context7 返回未锁定版本的索引，不能代替版本页；其他 4.x 版本通过官方文档选择器核对。
