# Godot M1 本地混淆试验

此入口在核验过的工程恢复件上用固定版本的 GDMaim 改写 GDScript。验收通过后，输出明文 PCK、私有符号映射及探针日志。原生载体类型为 godot-pck，保护发生阶段为 build。P0 的正式入口仍执行 Noop。M1 的 OBFUSCATION_VERIFIED 表示下述本地检查通过。

## 运行

准备 Windows x64 的 4.6.3 官方编辑器和发布模板。每个 GUI EXE 都需要同目录的 _console.exe。选择工程外的全新私有工作目录。源工程应禁用已有编辑器插件。准备项目自己的运行探针，可在用户参数中读取 --probe，并在实际场景、输入和资源检查通过时以 0 退出。用 JSON 声明探针的用户参数 arguments 和需要按顺序逐行匹配的 required_output。

    python -B -m steam_release_guard.protection.godot plan D:/Example/Project --work D:/Private/Trial --editor D:/Tools/Godot/Godot_v4.6.3-stable_win64.exe --template D:/Tools/Godot/windows_release_x86_64.exe --gdmaim-zip D:/Tools/Godot/gdmaim-0.4.0.zip --probe-spec D:/Private/probe.json --project-id example --build-id m1

计划输出含白名单、位置、未解决的复核项和将写入恢复件的文件。对计算值、二进制资源或其他不可静态判读的项，核对具体位置并增加运行覆盖。用 --preserve 添加经复核的字面名称，用 --reviewed 记录该次审阅的完整位置 ID。重新执行 plan，采用最新计划的 SHA-256。随后保留相同参数，将 plan 改为 build，并附上 --approve-plan 和该摘要。

构建依次执行完整备份、恢复和核验、配置事务、Text 导出、PCK 索引及实际字节检查、同名模板运行。源映射写到 private/mappings，PCK 写到 build，命令、退出码及输出摘要写到 evidence。失败详情见 run.json。失败时可用备份恢复到新目录。该步骤保留现场供排查。

静态扫描覆盖可识别的 autoload、导出字段、信号、节点和资源路径及动态名称。它仅解析已识别的字面引用。二进制场景、计算名称与复杂脚本需要结合项目的运行探针复核。

## 固定版本与许可

- Godot 4.6.3-stable，MIT。编辑器和模板版本为 4.6.3.stable.official.7d41c59c4。使用方在本地提供官方文件。 [官方资产和声明](https://github.com/godotengine/godot/releases/tag/4.6.3-stable) · [4.6 导出接口](https://docs.godotengine.org/en/4.6/classes/class_editorexportplugin.html)
- GDMaim 0.4.0，MIT，提交 29b0badea3e6e58123549fa331b0cc439cd3405f。fork.py 校验本地 ZIP 后对已固定源码应用精确修改，保留上游符号重写器和导出 hook。修改包括无头导出时省略界面、过滤打包前的编辑器插件元数据，以及写完私有映射后发出完成记录。 [固定上游](https://github.com/cherriesandmochi/gdmaim/tree/29b0badea3e6e58123549fa331b0cc439cd3405f) · [MIT 许可](LICENSE.GDMaim.md)
- gdbc 1.2.0，MIT，提交 dd07dc05952f08afd189f957f57de30e4502dedf。仅在恢复件中保留已核对的 Windows x64 扩展文件供编辑器加载。Text 模式无需调用 token 编译。其 godot-cpp 依赖为 MIT，提交 abe94570a16e38eec442d1c9acc0c518c479e725。 [固定 gdbc](https://github.com/CodeNameTwister/gdbc/tree/dd07dc05952f08afd189f957f57de30e4502dedf) · [固定 godot-cpp](https://github.com/godotengine/godot-cpp/tree/abe94570a16e38eec442d1c9acc0c518c479e725) · [gdbc 许可](LICENSE.gdbc.md)
