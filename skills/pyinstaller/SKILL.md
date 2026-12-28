---

name: pyinstaller
description: 把 Python 程序打包成独立可执行文件（.exe、单文件、目录），并分发交付、制作安装包时使用本技能，涵盖上游源码与文档快照的同步与漂移跟踪、按官方手册与官方源码/测试推进打包工作流，以及用 Inno Setup 制作安装包。当用户提到 PyInstaller、pyinstaller 打包、--onefile / --onedir、--contents-directory、spec、hook、冻结 Python 程序、生成 exe、打包后报缺少模块或找不到资源、代码签名/公证、安装包等场景，即使未点名 PyInstaller 也应使用本技能。技能自带官方上游全量快照与台账式同步机制，技术内容一律引用官方资料。
license: MIT
---

# PyInstaller 使用技能

本技能只做两件事：**维护官方上游快照的同步与漂移跟踪**，以及**把工作流指向官方权威资料**。不另编参考文档、构建脚本或模板；所有技术细节以本地快照中的官方文档、源码、测试与 Inno Setup 官方手册为准。

## 0 · 上游同步与漂移跟踪

```bash
python sync_upstream.py --check --report   # 检测漂移并写 .sync_upstream/status.json
python sync_upstream.py --ensure           # 按各源 ref 增量同步并逐文件 SHA 校验
python sync_upstream.py --only <id>        # 只处理单个源（id 见 manifest.json）
```

`manifest.json` 是唯一台账，含 3 个 git 源（各自独立 `local_dir` 与 `include` 保留/裁剪规则）：

| 源 id                        | 上游仓库                                    | ref 策略                           | 本地目录             | 保留集                                                                                                                    |
| --------------------------- | --------------------------------------- | -------------------------------- | ---------------- | ---------------------------------------------------------------------------------------------------------------------- |
| `pyinstaller`               | `pyinstaller/pyinstaller`               | `latest_release_tag`             | `pyinstaller/`   | 不裁剪：全部顶层配置文件 + `PyInstaller/` `doc/` `tests/` `bootloader/` 四个子树全量保留                                                   |
| `pyinstaller-hooks-contrib` | `pyinstaller/pyinstaller-hooks-contrib` | `latest_release_tag`             | `hooks-contrib/` | 只保留运行时 hook 载荷 `_pyinstaller_hooks_contrib/` 与顶层许可/文档/配置；裁掉 `tests/` `.github/` `news/` `scripts/` 与 test/release 依赖清单 |
| `pyinstaller-hooksample`    | `pyinstaller/hooksample`                | `default_branch`（无 release，长期稳定） | `hooksample/`    | 保留示例包本体 `src/` 与自检 `tests/`；裁掉 Emacs 局部变量与 Sphinx/ReadTheDocs 文档构建配置                                                   |

`sync_upstream.py` 先以 `git/trees?recursive=1` 取纯元数据、再按「源级」保留集逐 blob 下载并 SHA 校验后原地写入，本地不留 `.git`；过期内容移入 `.sync_upstream/quarantine/<时间戳>/` 可恢复隔离。传输层优先 `gh api`，本机 gh 二进制缺失或不可用时自动兜底 `urllib` + `GH_TOKEN`/`GITHUB_TOKEN` 直连 `api.github.com`，无需 gh 二进制即可工作。

`--check` 输出三层漂移信号：`commit_sha`、`tracking.anchors` 结构锚点、逐 blob 指纹；结果追加 `SYNCLOG.md`，状态写 `.sync_upstream/status.json`。漂移时先人工核对，不自动修复。三个 `local_dir` 均为同步机制独占目录，勿手工改动。

## 1 · 工作流（按官方资料推进）

按阶段先读官方手册，必要时就近看官方源码与测试；全程只引用官方内容。五套官方目录——`pyinstaller/PyInstaller/hooks/`（内置 hook）、`pyinstaller/PyInstaller/utils/hooks/`（写 hook 的辅助函数）、`hooks-contrib/`（第三方现成 hook）、`hooksample/`（官方 hook 示例包）、`pyinstaller/tests/functional/`（官方功能测试）——在对应阶段按该阶段的说明使用。

1. **环境准备** — 读官方 `pyinstaller/doc/index.rst`（手册总目录）、`requirements.rst`、`installation.rst`，确认平台与 Python 版本支持。**先确认本机是否已安装**：按官方 `installation.rst` 运行 `pyinstaller --version`；未安装（或版本与快照 pin 不匹配）时按官方说明 `pip install pyinstaller`，官方同时要求 `pyinstaller-hooks-contrib` 与 PyInstaller 同步 pin/升级；建立隔离环境后再打包。建立隔离环境时推荐 `python -m venv .venv && pip install pyinstaller pyinstaller-hooks-contrib`（生成完整副本 python.exe，稳定可用）；若已习惯 `uv`，用 `uv venv .venv`（不带 `--python`，生成完整副本）后 `uv pip install pyinstaller pyinstaller-hooks-contrib`。**避免 `uv venv --python <版本/路径>`**：该写法在 Windows 上生成 46592B trampoline 型 python.exe（内嵌 base python 路径的 Rust 启动器），本机实测（uv 0.13.13、Windows、3.12/3.13、managed/显式路径、纯 ASCII 路径）全部以 0xC0000135 STATUS_DLL_NOT_FOUND 失败，而 base python 本身直跑正常；规避法：不带 `--python`（用当前解释器生成完整副本）或改用 `python -m venv`。两种工具安装的包集合基本一致（pyinstaller 6.22.3、pyinstaller-hooks-contrib 2026.11 等），打包体积差异极小（单 entry 仅数 KB），不因 pip/uv 而有显著差异
2. **理解原理并定模式** — 读官方 `pyinstaller/doc/operating-mode.rst`（`What PyInstaller Does and How It Does It`、`Analysis: Finding the Files Your Program Needs`、`Bundling to One Folder` / `Bundling to One File`、`How the One-Folder/One-File Program Works`），按交付渠道在 `--onedir` 与 `--onefile` 间选择；onedir 载荷子目录由官方 `--contents-directory` / `contents_directory` 控制——CLI 说明见 `pyinstaller/doc/pyinstaller.1` 的 `--contents-directory` 条目，特性由来与设 `'.'` 恢复旧布局见 `pyinstaller/doc/CHANGES.rst`，EXE 选项实现与取值校验见 `pyinstaller/PyInstaller/building/api.py`（`contents_directory`）；onefile 的临时解包目录另由 `--runtime-tmpdir` 控制（`usage.rst` 的 `Defining the Extraction Location` 一节即讲它）；CLI 手册页总入口 `pyinstaller/doc/man-pages.rst`；怀疑需要重编 bootloader 时读 `doc/bootloader-building.rst` 并查 `pyinstaller/bootloader/` 源码。
3. **打包命令** — 读官方 `pyinstaller/doc/usage.rst`（`Options`、`Running PyInstaller from Python code`、`Defining the Extraction Location`）；实现见 `pyinstaller/PyInstaller/__main__.py`、`pyinstaller/PyInstaller/building/makespec.py`；基本用法范例读官方功能测试 `pyinstaller/tests/functional/test_basic.py`，spec 范例在 `pyinstaller/tests/functional/specs/`。
4. **spec、hook 与依赖收集** — spec 语法读官方 `pyinstaller/doc/spec-files.rst`（`Spec File Operation`、`Adding Files/Data/Binary Files`、`Globals Available to the Spec File`）。hook 原理先读 `pyinstaller/doc/hooks.rst`（`Understanding PyInstaller Hooks`、`How a Hook Is Loaded`、`Providing PyInstaller Hooks with your Package`、`The hook(hook_api) Function`、`The pre_find_module_path( pfmp_api ) / pre_safe_import_module( psim_api ) Method`、`Useful Items in PyInstaller.utils.hooks`、`Subprocess isolation with PyInstaller.isolated`）与 `pyinstaller/doc/hooks-config.rst`（可配置 hook 的选项）。随后按三条官方路径推进：

   * **内置 hook**：`pyinstaller/PyInstaller/hooks/`（顶层 `hook-*.py`，并含 `pre_find_module_path/`、`pre_safe_import_module/`、`rthooks/` 三类子目录，文件数以目录为准，不写死具体数字）。写 hook 前先确认目标库是否已有内置 hook，照它的结构写、读代码弄清「这个模块/数据为何被（没）收进包」；顶层 `__init__.py` 是 `hook(hook_api)` API 的规范实现。

   * **第三方现成 hook**：按库名查 `hooks-contrib/_pyinstaller_hooks_contrib/`——`stdhooks/`（按 `hook-<库名>*.py` 命名规则检索，先翻这里）、`rthooks/`（运行时 hook）、`pre_find_module_path/` 与 `pre_safe_import_module/`（两类高级 hook）、`utils/`（收集辅助函数）。hook 带配置项时查顶层 `hooks-contrib/hooks-config.rst`；跨版本追查某 hook 何时新增/变更时查 `hooks-contrib/CHANGELOG.rst`。**contrib hook 常是整棵子树全量收集**（如 `stdhooks/hook-webview.py` 用 `collect_data_files('webview', subdir='lib')` 收下整个 `lib` 子树，`subdir` 为相对包的递归子目录语义，见 `pyinstaller/PyInstaller/utils/hooks/__init__.py` 的 `collect_data_files` 文档，可用 `excludes` globs 精确排除）：裁剪它收进的数据文件前，先读该 hook 源码确认收集范围，再回读目标库源码确认哪些目录/文件名被无条件引用，只裁源码中确证不会触达的死重，不按平台直觉盲目裁。

   * **自己写 hook**：参照官方示例包 `hooksample/` 的全套骨架——`src/pyi_hooksample/__pyinstaller/hook-pyi_hooksample.py`（主 hook：收集数据文件 `message.txt` 与隐藏导入 `_hidden`）、`rthooks.dat` + `rthooks/pyi_rth_hooksample.py`（声明运行时 hook）、`pre_find_module_path/` 与 `pre_safe_import_module/` 各一个样例、`test_hooksample_packaging.py` 与 `hooksample/tests/test_basic.py`（干净环境 → 打包 → 运行 → 断言的自测写法）。hook 需要收集数据文件/动态库/子模块时，调用 `pyinstaller/PyInstaller/utils/hooks/` 的官方辅助函数（`collect_data_files`、`collect_submodules`、`collect_dynamic_libs`、`qtmajor` 等；另有 `conda.py`、`django.py`、`gi.py`、`qt/`、`setuptools.py`、`tcl_tk.py` 专门收集器），不自行实现收集逻辑。
5. **运行时资源与路径** — 读官方 `pyinstaller/doc/runtime-information.rst`（`Using __file__`、`Using sys.executable and sys.argv[0]`、`Placing data files at expected locations inside the bundle`）；实现见 `pyinstaller/PyInstaller/loader/`（`pyiboot01_bootstrap.py`、`pyimod02_importers.py`）与 `pyinstaller/PyInstaller/bootloader/`。同一交付内多个入口 EXE 需共享运行时依赖时，按 `spec-files.rst` 的 `Example MERGE spec file`（多包 `MERGE` + 三个 Analysis 共享依赖、后两个 app 引用第一个的 COLLECT 产物）组织 spec，避免每个入口各携一份重复载荷。
6. **排错与高级主题** — 读官方 `pyinstaller/doc/when-things-go-wrong.rst`、`common-issues-and-pitfalls.rst`、`advanced-topics.rst`。需要复现或确认行为时，照 `pyinstaller/tests/functional/` 的官方测试模式做：`scripts/` 是被冻结执行的测试脚本、`modules/` 是其依赖模块、`data/` 数据夹具、`specs/` spec 范例（含多包/onefile 变体）、`logs/` `.toc` 日志；pytest 用例（`test_basic.py`、`test_hook_utilities.py` 等）是断言写法范例，修复后用同样的「最小脚本 + pytest 断言」套路验证。hook 回归另查 `pyinstaller/tests/unit/` 的 `hookutils_files*/`、`hook_order_hooks/` 夹具与用例；hook 跨版本问题查 `hooks-contrib/CHANGELOG.rst`。

   **杀软误报与签名** — Windows 上产物被杀软误报时，官方归因是「预编译 bootloader 被广泛复用所致」：`doc/bootloader-building.rst` 明列 “you want to avoid anti-virus false positives that result from the wide-spread use of pre-compiled bootloaders” 为自编 bootloader 的正当理由，重编步骤全在该文件（Windows 用 VS2017+/MinGW，见其 “Building for Windows”）；官方 `feature-notes.rst` 的签名主题仅覆盖 macOS binary code signing，Windows 侧交付物签名不在 PyInstaller 文档范围内，交给安装包阶段的 `SignTool`（见阶段 8）。构建期 Windows 杀软锁定 exe 的重试逻辑见 `pyinstaller/PyInstaller/building/api.py`（`_retry_operation` 及 sideload 自定义签名注释）。
7. **版本信息、图标、签名与分发** — 读官方 `pyinstaller/doc/feature-notes.rst`（含 macOS binary code signing、代码签名与公证）、`pyinstaller/doc/license.rst`、`pyinstaller/doc/CHANGES.rst`；版本资源工具见 `pyinstaller/PyInstaller/utils/cliutils/`。
8. **制作安装包与验证** — 按 **Inno Setup 官方手册**编写 `.iss` 并用 `ISCC.exe` 编译。安装/卸载行为、参数与退出码一律以官方文档为准。官方手册在 Inno Setup 安装目录（`ISCC.exe` 所在目录）：`ISetup.chm`（完整手册）、`Examples\`（官方示例脚本）、`whatsnew.htm`（版本差异）；在线同源文档 <https://jrsoftware.org/inno-setup/documentation/>。**先确认本机是否已安装 Inno Setup**（查找 `ISCC.exe`）：未安装时由工作流自行完成下载、静默安装与编译，不把安装或编译交给用户手动操作——从官方下载页 <https://jrsoftware.org/isdl.php>（直链为 `jrsoftware/issrc` 官方 release 的 `innosetup-<版本>-x64.exe` / `-x86.exe`）取安装包，按手册 "Setup Command-Line Parameters" 静默安装（`innosetup-….exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="<安装目录>" /LOG="<日志路径>"`；需非管理员安装时加 `/CURRENTUSER`，须安装包 `PrivilegesRequiredOverridesAllowed` 允许），装好后定位 `ISCC.exe` 自动编译。按以下顺序推进，每条以手册对应主题为准：

   * **脚本结构** — 先读手册 "Creating Installations"（流程）、"Script Format Overview"（节结构）、"Constants"（`{app}`、`{autopf}`、`{localappdata}`、`{cmddir}` 等常量）、"Common Parameters"（`flags`/`check` 等公共参数），再按需写 `[Setup]` / `[Files]` / `[Icons]` / `[Run]` & `[UninstallRun]` / `[Registry]` / `[InstallDelete]` / `[UninstallDelete]` 各节——`[InstallDelete]` 按官方安装顺序先于 `[Files]` 执行，专用于升级前清掉旧版布局残留的目录/文件（旧文件会盖同名，但旧版有而新版删了的文件不会自动消失）；`AppId`（跨版本升级须保持稳定）、`PrivilegesRequired`、`ArchitecturesAllowed` / `ArchitecturesInstallIn64BitMode`（64 位安装模式见 "64-bit Inno Setup" 与 "Architecture Identifiers"）、压缩（`Compression` 与 `LZMA*` 指令）以同载荷 A/B 实测体积为准——级别名与直觉可能相反（`max` 不一定比 `ultra64` 小，字典翻倍可能只省噪声级十几 KB），字典上限与相关 bug 随版本变化，以 `whatsnew.htm` 核对；PATH/注册表增删逻辑须成对一致：`[Code]` 里写入侧与删除侧引用的常量/子路径必须逐字一致（写 `{app}\x` 删时也须匹配 `{app}\x`，否则卸载后残留），卸载验证必须实际读取注册表确认条目消失，不能只看退出码。

   * **从官方示例起步** — 照 `Examples\` 里的脚本改（`Readme.txt` 有说明）：`Example1.iss` 最小示例、`Example2.iss` / `Example3.iss` 更完整、`Components.iss` 组件/任务、`DownloadFiles.iss` 按需下载、`64Bit.iss` 64 位模式、`UninstallCodeExample1.iss` / `CodeAutomation.iss` 为 `[Code]` 示例。

   * **编译** — `ISCC.exe [options] <脚本.iss>`；输出目录/文件名覆盖（`--output-dir=`、`-f`）、静默等选项按手册 "Compiler Command-Line Parameters"。

   * **静默安装与卸载** — 脚本/CI 调用生成物时按 "Setup Command-Line Parameters"（`/SILENT`、`/VERYSILENT`、`/SUPPRESSMSGBOXES`、`/LOG="<路径>"`、`/DIR=`）与 "Uninstaller Command-Line Parameters"（`unins000.exe /SILENT`、`/VERYSILENT`、`/NORESTART`、`/LOG`（在 TEMP 建日志）或 `/LOG="<文件名>"`；卸载器位置由 `[Setup]` 的 `UninstallFilesDir` 决定）。**写** **`[Code]`** **卸载清理逻辑时注意**：静默卸载（`/SILENT`、`/VERYSILENT`）只触发 `CurUninstallStepChanged(usUninstall)` 等，不触发 `usPostUninstall`；关键清理（PATH、注册表、残留目录）应同时挂 `usUninstall` 与 `DeinitializeUninstall` 并用标志位做成幂等，排障用卸载器 `/LOG=` 取官方日志，不靠肉眼。

   * **退出码判定** — 安装器按 "Setup Exit Codes"（0 成功；1 初始化失败；2 用户取消；3/4/5 各阶段致命错误）；卸载器按 "Uninstaller Exit Codes"（非 0 即未跑完，不查具体数值）。

   * **验证安装、启动与卸载** — 开启 `SetupLogging`（或 `/LOG=`）读官方安装器日志；启动已安装程序；卸载以卸载器退出码 + 目标文件/目录/快捷方式/卸载登记项消失核验，并用卸载器 `/LOG=` 取官方日志作排障首选（先看官方日志，再决定要不要加自定义诊断）；完整性与签名见手册 "Security Measures"、".issig Signatures"、"Inno Setup Signature Tool"（`ISSigTool.exe`）与 `SignTool` 指令。

   * **版本差异与排错** — Inno Setup 安装目录的 `whatsnew.htm`（当前版本相对旧版的差异）与手册 "Frequently Asked Questions"。Inno Setup 本身的安装/升级见官方下载页 <https://jrsoftware.org/isdl.php>。
