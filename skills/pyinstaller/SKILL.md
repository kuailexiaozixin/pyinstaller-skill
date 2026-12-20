---
name: pyinstaller
description: 把 Python 程序打包成独立可执行文件（.exe、单文件、目录），并分发交付、制作安装包时使用本技能，涵盖安装、spec 文件、hook 与隐藏依赖收集、运行时资源定位、打包与运行排错、代码签名与多渠道分发、用 Inno Setup 制作安装包。当用户提到 PyInstaller、pyinstaller 打包、--onefile / --onedir、spec、hook、冻结 Python 程序、生成 exe、打包后报缺少模块或找不到资源、代码签名/公证、安装包等场景，即使未点名 PyInstaller 也应使用本技能。技能自带官方最新源码与文档快照及台账式上游同步机制。
license: MIT
---

# PyInstaller 使用技能

把 Python 程序及其依赖打包成目标机无需 Python 即可运行的独立包。**主线是本地交互式制作安装包**（本机构建 → Inno 封装 → 交付），不依赖任何 CI/CD 服务；若要把同一流程搬上 GitHub Actions / Jenkins 等流水线，另见专题 [CI/CD 自动化构建](references/14-ci-cd-automation.md)。随附官方上游快照（`pyinstaller/doc/` 手册、`pyinstaller/PyInstaller/` 源码、`pyinstaller/tests/` 测试）与自研实战库（`references/` 细节、`scripts/` 构建驱动、`templates/` 脚手架）；路径相对技能根目录、可整体搬移外发。下面是一条主线工作流，每阶段把「该读的官方文档 + 该看的实现/范例 + 自研细节」就地给出，每个文件只出现一次。

## 第零步 · 同步上游快照

阅读前先确保快照对齐到官方最新 release（幂等，可反复运行）：

```bash
python scripts/sync_upstream.py --ensure
```

[同步脚本](scripts/sync_upstream.py)以 [台账](manifest.json) 为唯一事实来源：`git/trees` 只识别清单（零内容下载）→ 内存裁剪白名单与排除项 → 逐文件按 blob SHA 下载校验、原地写入；本地不留 `.git`、不建临时目录。日常 `--check` 只看是否需更新（有异样退出码 1），`--force` 逐文件重核；每次替换追加到 [同步日志](SYNCLOG.md)。下方 `pyinstaller/` 是同步机制独占的快照，勿手工改动，否则 `--check` 报内容漂移。

## 使用工作流

按阶段推进，每阶段先读官方文档（原理与用法），不够再就近看对应源码（实现）与测试（范例/复现），细节读 `references/` 语义化链接。官方 `doc/` 讲原理与 API，`references/` 讲本机实证与工程取舍。括号内是文件内真实小节标题或符号名，便于搜索。

**三层主线**：① 冻结/编译层（源码 → `dist/` bundle）→ ② 安装器层（bundle → 安装包）→ ③ 分发渠道层（安装包 → 用户），层层以前一层产出为输入。**反向约束**：③ 的渠道目标倒过来决定 ① 的模式（如上架 Mac App Store 必须 `onedir` + sandbox 签名），故在定模式阶段即按渠道决策，不留返工。唯一交付物是**安装包**，单一路径不分叉。术语：正文 one-folder / `onedir` 同指单目录，one-file / `onefile` 指单文件；命令行写 `--onedir` / `--onefile`，搜索两种写法都要试。

1. **准备环境** — 确认平台/Python 版本支持（[环境要求](pyinstaller/doc/requirements.rst)），按[安装步骤](pyinstaller/doc/installation.rst)（`Installing from the source archive`、`Installed commands`）装好 PyInstaller；打包前做环境审计、目标应用契约审计与最小 venv 隔离（[环境准备](references/01-environment.md)）。venv/依赖可用 uv 加速或回退 pip 双路线（见 01「依赖安装」节，可选）；装完先做体积解剖再决定要不要优化（[体积解剖与最小化](references/13-volume-optimization.md)）。

2. **理解原理与定模式** — 读[工作原理](pyinstaller/doc/operating-mode.rst)（`Analysis: Finding the Files Your Program Needs`、`Bundling to One Folder` / `Bundling to One File`、`How the One-Folder/One-File Program Works`），这是唯一从原理和优劣对比两种模式的文档。**如何选**：先看交付渠道（商店/多平台倒逼 `onedir`），无特殊渠道工程上推荐 `onedir`；onefile/onedir 取舍、杀软误报的正确归因（未签名/bootloader，非 onefile 本身）、渠道约束见 [模式选型](references/02-mode-selection.md)。

3. **首次打包** — [命令行主文档](pyinstaller/doc/usage.rst)（`Options` 的 `--onedir`/`--onefile`/`--windowed`、`Shortening the Command`、`Running PyInstaller from Python code`、`Defining the Extraction Location`、`Using the --runtime-tmpdir option`）与[手册总目录](pyinstaller/doc/index.rst)一次读全。具体命令、参数、构建驱动三路线（[ scripts ](scripts/)下的 `build_windows_exe.py`/`.ps1`/`.sh` 等）与 spec 传参陷阱见 [打包命令](references/03-build-commands.md)；看实现[命令行入口](pyinstaller/PyInstaller/__main__.py)、看范例[端到端用例](pyinstaller/tests/functional/test_basic.py)。

4. **进阶定制打包内容** — 改写 `.spec` 时读 [Spec 文件](pyinstaller/doc/spec-files.rst)（`Spec File Operation`、`Adding Files/Data/Binary Files`、`Globals Available to the Spec File`）；收集隐藏依赖读 [Hook 原理](pyinstaller/doc/hooks.rst)（`Understanding PyInstaller Hooks`、`The hook(hook_api) Function`）与 [Hook 配置](pyinstaller/doc/hooks-config.rst)（`Supported hooks and options`），源码未单列的 `--collect-*`、`--recursive-copy-metadata`、excludes 策略与懒加载陷阱见 [spec 与依赖收集](references/04-spec-and-hooks.md)，实现见[内置 hooks 目录](pyinstaller/PyInstaller/hooks/)（如 `hook-PIL.py`）；版本信息/构建元数据/图标见 [版本与元数据](references/05-version-metadata-icons.md)。**应用会派生 `[sys.executable, -m, pkg]` 子进程或按落盘文件发现通道/插件时**（网关型、插件型应用），必读 [自派生/长驻网关型应用的冻结配方](references/11-frozen-gateway.md)（入口翻译 shim + `module_collection_mode=pyz+py`）。

5. **运行时资源定位** — 打包后找不到数据文件/资源，读[运行时信息](pyinstaller/doc/runtime-information.rst)（`Using __file__`、`Using sys.executable and sys.argv[0]`、`Placing data files at expected locations inside the bundle`）；实现看[加载器](pyinstaller/PyInstaller/loader/)（`pyiboot01_bootstrap.py`、`pyimod02_importers.py`）与[预编译引导程序](pyinstaller/PyInstaller/bootloader/)，范例看[归档 TOC](pyinstaller/tests/unit/test_TOC.py)、[依赖分析](pyinstaller/tests/unit/test_bindepend.py)。冻结态数据目录（默认 EXE 同级、只读目录才用 APPDATA）、空格/特殊字符路径等实操见 [路径与数据目录](references/06-runtime-paths.md)。

6. **排错与调试** — 打包失败或运行报错，按现象查[排错指南](pyinstaller/doc/when-things-go-wrong.rst)（`Build-time Messages`、`Build-Time Dependency Graph`、`Helping PyInstaller Find Modules`）与[常见陷阱](pyinstaller/doc/common-issues-and-pitfalls.rst)（`Symbolic Links in Frozen Application`、`Multi-processing`、`Security Validation Failure Errors`），用最小用例复现；DLL 诊断、闪退、构建错误、误报与签名实操见 [故障排除](references/07-troubleshooting.md)。专题机制（压缩归档、运行时 hook、环境变量）读[高级主题](pyinstaller/doc/advanced-topics.rst)。

7. **交付：制作安装包并分发** — 按时间顺序先封装后投放，单一路线：
   - **封装** — 把 `onedir` 的 `dist/` 用 **Inno Setup** 做成安装包（安装位置由用户自定义、默认用户可写目录，快捷方式、干净卸载）；安装/`.iss` 模板/编译/MZ 头校验见 [Inno Setup 安装包](references/09-installer-innosetup.md)。
   - **准入** — 签名与合规：macOS 用 `--osx-bundle-identifier` 设 `CFBundleIdentifier` 做 code signing、公证与多架构见[平台专题](pyinstaller/doc/feature-notes.rst)的 `macOS binary code signing`；Windows 随附 VCRedist/Universal CRT 并写版本资源；再分发遵守[许可条款](pyinstaller/doc/license.rst)。
   - **投放** — 单平台直接投放安装包；多 OS / 多 Python 环境在各自目标环境分别构建后投放；上架 Mac App Store 用 `onedir` 安装包走签名 + 公证。跨平台构建矩阵见 [签名与分发](references/10-distribution.md)。
   - **验证** — 纯净环境安装 → 运行 → 检查依赖资源 → 卸载无残留；冒烟脚本与防假绿见 [冒烟测试](references/08-smoke-test.md)。
     **双击用户场景必读 [闪崩/端口冲突与可观测性](references/12-double-click-survival.md)**：无参数启动冒烟、默认端口占用回退（容器软件等常驻 8765）、入口错误日志 + 暂停，杜绝「终端一闪即逝」。
   追溯某项行为属哪个版本读[变更日志](pyinstaller/doc/CHANGES.rst)（历史分卷 [1.x](pyinstaller/doc/CHANGES-1.rst)/[2.x](pyinstaller/doc/CHANGES-2.rst)/[3.x](pyinstaller/doc/CHANGES-3.rst)）；参与贡献读[贡献指南](pyinstaller/doc/contributing.rst)、[致谢](pyinstaller/doc/CREDITS.rst)。

8. **（可选）把上述流程搬上 CI/CD** — 只有当你要在流水线里自动构建时才需要：[CI/CD 自动化构建](references/14-ci-cd-automation.md)（本机与 runner 的差异清单、build-isolation 坑、无头冒烟适配、ISCC 跨机器用法、GitHub Actions 与 Jenkins 完整参考实现、无 Windows runner 时的 Wine/Docker 交叉构建替代与第三方 action 复用纪律、只在 runner 上出现的失败排错）。本地制作安装包不需要读它。

