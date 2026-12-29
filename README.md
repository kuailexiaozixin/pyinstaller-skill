# pyinstaller

面向 Agent 的 PyInstaller 工程参考技能：维护官方上游全量快照与台账式同步跟踪，并把打包工作流指向官方权威资料。不另编参考文档、构建脚本或模板。

## 安装

```bash
gh skill install kuailexiaozixin/pyinstaller-skill
```

## 首次使用必做：补全官方快照

本仓库不含官方上游快照（`pyinstaller/`、`hooks-contrib/`、`hooksample/` 三个目录），由同步机制按需补全：

```bash
python sync_upstream.py --ensure
```

`manifest.json` 为唯一台账，含 3 个源：

- `pyinstaller/`（`pyinstaller/pyinstaller`）：全量保留，不裁剪官方有用文件。
- `hooks-contrib/`（`pyinstaller/pyinstaller-hooks-contrib`）：第三方库现成 hook 库，仅保留运行时 hook 载荷 `_pyinstaller_hooks_contrib/` 与顶层许可/文档/配置，裁掉测试、CI、changelog 片段与 test/release 依赖清单。
- `hooksample/`（`pyinstaller/hooksample`）：官方 hook 编写示例包，保留 `src/` 示例包本体与 `tests/` 自检，裁掉 Emacs 局部变量与 Sphinx/ReadTheDocs 文档构建配置。

各源独立 `include.dirs` + `include.exclude` 决定保留/裁剪；逐文件按 blob SHA 下载校验、原地写入，本地不留 `.git`，过期内容移入 `.sync_upstream/quarantine/` 可恢复隔离。`--check --report` 输出 commit / 结构锚点 / blob 指纹三层漂移信号与状态台账；结果追加 `SYNCLOG.md`。传输层优先 `gh api`，gh 二进制不可用时自动兜底 `urllib` + `GH_TOKEN`/`GITHUB_TOKEN` 直连 `api.github.com`。快照勿手工改动。

## 随附资源

- **`SKILL.md`** — 唯一入口：同步机制、打包工作流（官方文档/源码/测试与五套官方目录的引用嵌入各阶段，含 hooks-contrib/hooksample 检索指引）与使用边界。
- **`sync_upstream.py`** — 唯一保留的执行器，负责三源上游同步与漂移跟踪。
- **`manifest.json` / `SYNCLOG.md` / `.sync_upstream/`** — 同步台账 / 追加日志 / 状态与隔离区。
- **`pyinstaller/`** — PyInstaller 主仓官方全量快照（`doc/`、`PyInstaller/`、`tests/`、`bootloader/`；含 `PyInstaller/hooks/` 内置 hook、`PyInstaller/utils/hooks/` hook 辅助函数、`tests/functional/` 功能测试）。
- **`hooks-contrib/`** — 第三方库现成 hook 官方快照（`_pyinstaller_hooks_contrib/`）。
- **`hooksample/`** — 官方 hook 编写示例包快照（`src/pyi_hooksample/`、`tests/`）。

打包与安装器的技术细节一律引用上述官方快照文档/源码/测试，以及 Inno Setup 安装目录中的官方手册 `ISetup.chm`、`Examples\`、`whatsnew.htm` 与在线官方文档 <https://jrsoftware.org/inno-setup/documentation/>。工作流按「先安装再使用」推进：先安装 Python（固定系统解释器）与 uv（<https://docs.astral.sh/uv/getting-started/installation/>），由 uv 建立隔离环境并安装 PyInstaller 与 pyinstaller-hooks-contrib；制作安装包前再按 Inno Setup 官方下载页 <https://jrsoftware.org/isdl.php> 安装 Inno Setup，随后定位 `ISCC.exe` 编译，无需用户手动准备工具（见 SKILL.md 阶段 1、8）。源码、配置、依赖与发布产物分开管理：源码与打包配置入库，依赖锁入库而 `.venv` 不入库，构建中间物与发布产物独立存放并只从 CI/Release 取权威资产。

## 许可

MIT。
