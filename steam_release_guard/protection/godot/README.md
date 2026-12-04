# Godot 本地混淆与原生 PCK 加密

此入口在核验过的工程恢复件上用固定版本的 GDMaim 改写 GDScript。原生载体类型为 `godot-pck`，保护发生阶段为 `build`。P0 的正式入口仍执行 Noop。

## M1 明文对照

`OBFUSCATION_VERIFIED` 表示明文 PCK、私有符号映射及本地探针通过下述检查。

准备 Windows x64 的 4.6.3 官方编辑器和发布模板。每个 GUI EXE 都需要同目录的 _console.exe。选择工程外的全新私有工作目录。源工程应禁用已有编辑器插件。准备项目自己的运行探针，可在用户参数中读取 --probe，并在实际场景、输入和资源检查通过时以 0 退出。用 JSON 声明探针的用户参数 arguments 和需要按顺序逐行匹配的 required_output。

    python -B -m steam_release_guard.protection.godot plan D:/Example/Project --work D:/Private/Trial --editor D:/Tools/Godot/Godot_v4.6.3-stable_win64.exe --template D:/Tools/Godot/windows_release_x86_64.exe --gdmaim-zip D:/Tools/Godot/gdmaim-0.4.0.zip --probe-spec D:/Private/probe.json --project-id example --build-id m1

计划输出含白名单、位置、未解决的复核项和将写入恢复件的文件。对计算值、二进制资源或其他不可静态判读的项，核对具体位置并增加运行覆盖。用 --preserve 添加经复核的字面名称，用 --reviewed 记录该次审阅的完整位置 ID。重新执行 plan，采用最新计划的 SHA-256。随后保留相同参数，将 plan 改为 build，并附上 --approve-plan 和该摘要。

构建依次执行完整备份、恢复和核验、配置事务、Text 导出、PCK 索引及实际字节检查、同名模板运行。源映射写到 private/mappings，PCK 写到 build，命令、退出码及输出摘要写到 evidence。失败详情见 run.json。失败时可用备份恢复到新目录。该步骤保留现场供排查。

静态扫描覆盖可识别的 autoload、导出字段、信号、节点和资源路径及动态名称。它仅解析已识别的字面引用。二进制场景、计算名称与复杂脚本需要结合项目的运行探针复核。

## M2 Windows x64 原生 AES-256

用官方 4.6.3-stable 源码包冷编 Windows x64 模板。构建入口校验 Godot、LLVM-MinGW 和 SCons 输入摘要，使用独立工作目录并附上 Godot 许可与第三方声明。模板构建和导出各使用同一资产密钥版本的单次 `IKeyProvider` 租约。由调用方在私有子进程中提供 `GRG_GODOT_ASSET_KEY_VERSION` 和 `GRG_GODOT_ASSET_KEY_HEX`。后者要求非零的 32 字节密钥，以 64 个十六进制字符输入。调用方应从同一版本提供同一份材料。预览可在没有密钥输入的进程执行。定制模板和编译中间物应保存在专用私有目录。 [Godot 4.6 编译密钥](https://docs.godotengine.org/en/4.6/engine_details/development/compiling/compiling_with_script_encryption_key.html) · [Windows 导出](https://docs.godotengine.org/en/4.6/tutorials/export/exporting_for_windows.html)

`0.2.1-m2` 的模板构建在摘要锁定的官方源码上应用小范围补丁。本机生成随机掩码和对应掩码片段，分别编译到两个 C++ 翻译单元。Godot 读取加密目录或加密文件时组装密钥，继续走原生 AES 路径。新收据绑定补丁摘要、编译参数、精确 EXE、引擎、平台和资产密钥版本。收据使用 schema 2。旧模板需以修订入口重新编译。

```powershell
python -B -m steam_release_guard.protection.godot.template `
  --source-archive D:/Tools/Godot/godot-4.6.3-stable.tar.xz `
  --llvm-zip D:/Tools/Godot/llvm-mingw-20261202-ucrt-x86_64.zip `
  --scons-wheel D:/Tools/Godot/scons-4.10.1-py3-none-any.whl `
  --work D:/Private/TemplateM2 --key-version 1
```

使用构建成功后返回的 EXE 和 `template.json`。在上述 `plan` 和 `build` 命令中把 `--template` 改为该 EXE，并传入 `--template-receipt D:/Private/TemplateM2/template.json --key-version 1`。用同一组参数预览、处理扫描复核项，并按最新计划摘要批准构建。计划绑定精确编辑器、模板 EXE 及收据、密钥版本、全量文件加密范围、目录加密开关和 PCK 候选身份。需要核对明文目录的私有诊断工作单独预览和构建，传入 `--pck-directory-open`，状态为 `ENCRYPTION_DIAGNOSTIC_VERIFIED`。

模板编译完成后及编辑器导出前，工具分别检查模板完整字节中的密钥残留，并在 Windows 私有桌面使用同一租约保护的临时探针包启动精确模板。探针需成功解密目录和脚本并完成挑战。证据记录版本、模板 SHA-256、退出码和状态；临时探针与原始输出随检查目录清理。同版本材料不相符时，在编辑器导出前以 `TEMPLATE_KEY_MISMATCH` 阻断。

M2 复用固定 GDMaim Fork、Text 模式、保留名单、固定种子及恢复件配置事务。Godot 导出原生 PCK 时先接收插件改写的脚本和资源，再由引擎加密所有载荷及目录。校验用同一租约读取实际 PCK v3 索引，验证目录标记、逐条文件标记、载荷校验和、已计划脚本与资源、映射及插件隔离。工具将匹配的模板、PCK 和两份官方许可通知复制到独立候选，按完整文件检查连续材料与十六进制表示。`after_build` 核对实际候选字节、计划、配对及残留证据后，返回单独的 `candidate` 目录。构建证据和映射继续保留在包外。`ENCRYPTION_VERIFIED` 对应本轮本地候选的检查结果。发行签名、正式 P0 生命周期以及发布流程归 M3。 [Windows CNG](https://learn.microsoft.com/en-us/windows/win32/seccng/cng-property-identifiers#bcrypt_message_block_length)

同一命令省略 M2 参数继续运行明文 M1。CI 在 Windows 和 Ubuntu 上检查格式边界、覆盖闸、异常进程记录、租约释放和 `after_build` 绑定。定制模板编译、原生 AES 和本地运行矩阵需要固定 Godot 及便携编译工具链，在 Windows x64 私有工作区验收。

## 固定版本与许可

- Godot 4.6.3-stable，MIT。编辑器和模板版本为 4.6.3.stable.official.7d41c59c4。使用方在本地提供官方文件。 [官方资产和声明](https://github.com/godotengine/godot/releases/tag/4.6.3-stable) · [4.6 导出接口](https://docs.godotengine.org/en/4.6/classes/class_editorexportplugin.html)
- GDMaim 0.4.0，MIT，提交 29b0badea3e6e58123549fa331b0cc439cd3405f。fork.py 校验本地 ZIP 后对已固定源码应用精确修改，保留上游符号重写器和导出 hook。修改包括无头导出时省略界面、过滤打包前的编辑器插件元数据，以及写完私有映射后发出完成记录。 [固定上游](https://github.com/cherriesandmochi/gdmaim/tree/29b0badea3e6e58123549fa331b0cc439cd3405f) · [MIT 许可](LICENSE.GDMaim.md)
- gdbc 1.2.0，MIT，提交 dd07dc05952f08afd189f957f57de30e4502dedf。仅在恢复件中保留已核对的 Windows x64 扩展文件供编辑器加载。Text 模式无需调用 token 编译。其 godot-cpp 依赖为 MIT，提交 abe94570a16e38eec442d1c9acc0c518c479e725。 [固定 gdbc](https://github.com/CodeNameTwister/gdbc/tree/dd07dc05952f08afd189f957f57de30e4502dedf) · [固定 godot-cpp](https://github.com/godotengine/godot-cpp/tree/abe94570a16e38eec442d1c9acc0c518c479e725) · [gdbc 许可](LICENSE.gdbc.md)
- M2 模板源包内嵌引擎修订 `7d41c59c457bd5a245092b4e7eb2d833e3b3f8c3`，定制模板报告 `4.6.3.stable.custom_build.7d41c59c4`。官方发行 TPZ 与本地编译采用的源包均按固定字节核对。Godot 为 MIT，模板附官方源码包的 `LICENSE.txt`、`COPYRIGHT.txt`。 [正式发行资产](https://github.com/godotengine/godot/releases/tag/4.6.3-stable)
- 编译使用 LLVM-MinGW `20261202`、LLVM `23.1.7`，Apache-2.0 WITH LLVM-exception。MinGW-w64 含 ZPL-2.1 和分项声明。SCons `4.10.1` 为 MIT。Python 本机实测 `3.12.16`，采用 PSF 许可合集。`template.py` 固定源码包、工具链 ZIP 和 wheel 的摘要，复用本地资产，无安装步骤。 [LLVM-MinGW 发行](https://github.com/mstorsjo/llvm-mingw/releases/tag/20261202) · [MinGW-w64 许可](https://github.com/mingw-w64/mingw-w64/blob/44440eafbd82db5accf0d0adb7ae07caf405a816/COPYING) · [SCons 4.10.1](https://scons.org/doc/4.10.1/HTML/scons-user.html) · [Python 许可](https://docs.python.org/3.12/license.html)
