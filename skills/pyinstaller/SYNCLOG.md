# 上游同步日志（SYNCLOG）

> 追加式日志：每次快照替换/补全记一行（时间、源 id、tag/SHA 变化、文件数、裁剪量、通道）。由 `sync_upstream.py` 自动维护，请勿手工编排历史。

初始化：台账建立，尚未执行首次快照同步。

## 2026-12-13 09:37:35
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c43b254f4e3f718e36d5b4a70a3ed5 → ecd7993d65c4；快照 5047019a5185；通道 sparse/ghfast(仅1258文件)

## 2026-12-13 09:47:21
- pyinstaller: 裁剪本地 .git（75.5MB），纳入裁剪、本地不留

## 2026-12-13 09:51:01
- pyinstaller: 纯本地裁剪 4 项（含残留 .git/无用目录），零下载

## 2026-12-13 09:53:56
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c4 → ecd7993d65c4；快照 5047019a5185；通道 gh-api-blobs；下载 2/跳过 1256/裁剪 0

## 2026-12-13 10:44:18
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c4 → ecd7993d65c4；快照 4718c8cd44e8；通道 gh-api-blobs；下载 0/跳过 1232/裁剪 26

> 说明：09:38:56 重复条目与 09:51:15 无信息量条目已于 2026-12-14 塌缩；其余（通道变迁、裁剪、下载）保留。--check 幂等通过时不再追加自证行。

## 2026-12-28 12:10:00
- 技能结构重构：templates/、references/、scripts/ 核心内容整合进 SKILL.md 与 CORE.md；核心脚本迁至根目录并优化（--contents-directory/--windowed/可恢复清理/三层漂移信号）；原三目录可恢复移出至工作区备份。
- manifest.json：include.dirs 增补 bootloader；include.exclude 清空为 []，不裁剪有用文件（含 doc/man-pages.rst、doc/man/、doc/development/、doc/bootloader-building.rst）；因保留集扩大，snapshot_sha256 待下次 --ensure 按新保留集重算。

## 2026-12-28 12:19:00
- 按用户修正：移除自编 build_windows_exe.py、verify_bundle.py 与 CORE.md（可恢复移入工作区备份）；工作流收敛进 SKILL.md，技术内容仅引用官方快照文档/源码/测试与 Inno Setup 官方手册；仅保留 sync_upstream.py 作为上游同步跟踪执行器。

## 2026-12-28 12:40:00
- manifest.json 新增 2 个源：`pyinstaller-hooks-contrib`（pin v2026.11/b3958c85…，源级 include 保留 `_pyinstaller_hooks_contrib/` + 顶层许可/文档/配置，裁掉 tests/.github/news/scripts 与 test/release 依赖清单）；`pyinstaller-hooksample`（pin master/a2aabc43…，无 release 走 default_branch，源级 include 保留 src/tests，裁掉 Emacs 局部变量与 Sphinx/ReadTheDocs 配置）。
- sync_upstream.py 升级为多源：`include`/`exclude` 由源级配置驱动（缺省回退全局 `CFG["include"]`）；新增 `ref` 字段支持 `latest_release_tag`（缺省）与 `default_branch` 两种版本发现策略；新增 `resolve_ref()`/`default_branch_ref()`；传输层新增 `api()` 统一入口，`gh api` 失败时自动兜底 `urllib` + `GH_TOKEN`/`GITHUB_TOKEN` 直连 api.github.com（本机 gh 二进制因配置 ACL 不可读时也能正常工作）；`_validate_source` 保护清单清理掉已移除的 CORE.md/build_windows_exe.py/verify_bundle.py。
- SKILL.md / README.md 同步更新多源说明与检索指引（第三方 hook 查 `hooks-contrib/`、写新 hook 查 `hooksample/`）。

## 2026-12-28 13:14:30
- pyinstaller-hooks-contrib: v2026.11 → v2026.11；head b3958c85c720 → b3958c85c720；快照 79403dd27ae3；通道 gh-api-blobs；下载 732/跳过 0/裁剪 0

## 2026-12-28 13:14:52
- pyinstaller-hooksample: master → master；head a2aabc4372eb → a2aabc4372eb；快照 885ca6d833a8；通道 gh-api-blobs；下载 20/跳过 0/裁剪 0

## 2026-12-28 13:16:38
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c4 → ecd7993d65c4；快照 47ac0464dfc6；通道 gh-api-blobs；下载 183/跳过 1232/裁剪 0

## 2026-12-28 13:40:00
- 结构变更（sync_upstream.py 625 行最终版部署，备份 sync_upstream.py.bak.20261228-133855；manifest.json 未改）：
  1) tracking.anchors 由全局迁到源级：`_status()` 改读 `src.tracking.anchors`（修复新源被全局锚点误套用、报 `anchor=missing` 假漂移的 bug）；manifest 全局 `tracking` 现仅保留 signals/log/report，三源锚点分别为 pyinstaller[doc/man-pages.rst, doc/runtime-information.rst, doc/usage.rst, PyInstaller/building/api.py, bootloader] / hooks-contrib[_pyinstaller_hooks_contrib/stdhooks, LICENSE, pyproject.toml] / hooksample[src/pyi_hooksample/__init__.py, setup.py, LICENSE]。
  2) 事务 marker 优雅处理：`STALE_MARKER_AGE=1800s` + `_marker_state()`（`started_at` 为主、旧 marker 按 mtime 兜底）；`_status()` 对未陈旧 marker 先逐字核验本地 blob 集与上游一致性，一致则按 `synced` 处理并附注「残留事务marker（内容已逐字核验完整，按 synced 处理）」，不一致仍报 `conflict` 保安全；`_do_sync()` 写 marker 时带 `started_at`，陈旧 marker 自动改名 `.done-stale-<ts>` 退役。
  3) 部署验证：`python sync_upstream.py --check --report` 三源均 `synced`（hooks-contrib 命中「残留 marker 内容已核验」分支，EXIT=0），`py_compile` 通过。

## 2026-12-28 14:30:00
- 结构清理：移除 7 个 `*.bak.*` 备份、`__pycache__/`、2 个 `.done-*` 已完成事务标记（均可恢复、不影响机制）；残留 `.hooks-contrib.sync-recovery.json` 由代码内容核验容忍，不随清理。
- SKILL.md：删除独立「官方内容索引」节并入「1 · 工作流」各阶段；五套官方目录（`PyInstaller/hooks/`、`PyInstaller/utils/hooks/`、`hooks-contrib/_pyinstaller_hooks_contrib/`、`hooksample/`、`tests/functional/`）在各阶段内嵌说明与引用；章节重排为 0 同步 / 1 工作流 / 2 使用边界（共 51 行）；README.md 随附资源措辞同步更新。

## 2026-12-28 14:55:00
- SKILL.md 阶段 8「制作安装包与验证」扩写为 7 个子项：脚本结构（官方手册主题引用：Creating Installations / Script Format Overview / Constants / Common Parameters / [Setup] 等节 / 64-bit 安装模式 / 压缩）、官方示例起步（Examples\ 内各 .iss 用途）、ISCC 编译（Compiler Command-Line Parameters）、静默安装卸载参数（Setup/Uninstaller Command-Line Parameters）、退出码（Setup/Uninstaller Exit Codes）、验证安装启动卸载（SetupLogging / 日志 / Security Measures / .issig / SignTool）、版本差异（whatsnew.htm / FAQ）。全部采用通用写法（不写死本机路径与版本号，适配开源外发）。
- README.md 末段官方文档链接由 jrsoftware.org/ishelp/ 更新为 jrsoftware.org/inno-setup/documentation/，并补 whatsnew.htm。

## 2026-12-28 15:10:00
- 开源外发适配：SKILL.md 阶段 1 增加「先 `pyinstaller --version` 确认本机是否已装，未装按官方 `pip install pyinstaller` 安装（hooks-contrib 同步 pin/升级）」；阶段 8 增加「先查 `ISCC.exe` 确认 Inno Setup 是否已装，未装时从官方站下载或直接用在线官方文档写 .iss」；README.md 补一句前提说明（工作流只依赖 Python 环境）。

## 2026-12-28 15:27:00
- 修正未安装分支：删除「不装也行——由使用者在其机器上编译」的手动兜底，改为工作流自动化——从官方下载页 <https://jrsoftware.org/isdl.php>（jrsoftware/issrc 官方 release 直链）取安装包，按官方 "Setup Command-Line Parameters" 静默安装（`/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR= /LOG=`，非管理员 `/CURRENTUSER`），随后定位 `ISCC.exe` 自动编译；README 前提句与阶段 8 下载链接同步更新。

## 2026-12-29 10:14:11
- pyinstaller: v6.22.3 → v6.22.3；head ecd7993d65c4 → ecd7993d65c4；快照 78f1b7655a51；通道 gh-api-blobs；下载 4/跳过 1415/裁剪 0

## 2026-12-29 16:15:00
- 主线工作流 8 阶段重排为「动作/判据/文档/源码/核对判据」分层子目（信息零删改）；阶段 1 立「体积第一道闸——最小依赖闭包」并补前提校准（纯标准库 app 胖瘦环境产物相同，最小 venv 价值转为防意外 import 与可复现）；阶段 4 补 GUI 库（pywebview 包内 hook 自动发现判据 + tkinter/Tcl-Tk 内置收集与不可排除地板判据）；阶段 6 收口「两道闸」体积纪律与三层证据法。

## 2026-12-29 17:58:00
- 技能内容 v0.1.27：SKILL.md 阶段 4 新增「办公自动化库（xlwings / pywin32 COM）的无 hook 判据与地板」——三层证据法无 hook 不默认 collect-all、纯 Python COM 路线产物不含 xlwingsdll、COM 运行时地板不可 exclude、数值读回 float、真机 Excel 写读冒烟按 PID 核无残留；本地工作区未动，仅远端 skills/pyinstaller 虚拟树镜像
