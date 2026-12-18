# pyinstaller

把 Python 程序打包成目标机无需 Python 即可运行的独立可执行文件（`.exe`），覆盖从环境准备、模式选型、依赖收集、运行时资源定位、排错，到用 Inno Setup 制作安装包并分发的完整工作流。面向 Agent 的工程参考技能。

## 安装

```bash
gh skill install kuailexiaozixin/pyinstaller-skill
```

## 首次使用必做：补全官方快照

本仓库**不含**官方上游快照（`pyinstaller/` 下的 `doc/` 手册、`PyInstaller/` 源码、`tests/` 测试）——它们体量大且会随上游更新，由同步机制在用户端按需补全。首次使用（或 Agent 执行本技能前）运行：

```bash
python scripts/sync_upstream.py --ensure
```

机制：`git/trees` 只识别清单（零内容下载）→ 内存裁剪 → 逐文件按 blob SHA 下载校验、原地写入；不留 `.git`、不建临时目录。`--check` 只看是否需更新，`--force` 强制重核。快照由 [manifest.json](manifest.json) 台账管理，勿手工改动。

## 随附资源（按工作流定位）

安装完成后，Agent 从 `SKILL.md` 的「使用工作流」进入，按阶段查对应资源：

- **`SKILL.md`** — 唯一入口：一条主线工作流，每阶段就地给出「该读的官方文档 + 该看的实现/范例 + 自研细节入口」。
- **`references/`** — 自研实战细节库（环境、模式选型、命令、spec/hooks、版本元数据、路径、排错、冒烟、Inno Setup、分发、CI/CD 自动化），按工作流阶段组织，由 `SKILL.md` 语义化链接指向；讲工程原理、通用做法与取舍依据。
- **`scripts/`** — `sync_upstream.py`（同步执行器）+ 构建驱动（`build_windows_exe.py`/`.ps1`/`.sh` 等）。
- **`templates/`** — 项目脚手架与冻结感知入口模板。
- **`manifest.json` / `SYNCLOG.md`** — 同步台账与追加日志。

官方 `pyinstaller/doc/` 讲原理与 API，`references/` 讲本地落地的工程做法，两层互补。**主线是本地交互式制作安装包**；把同一流程搬上 GitHub Actions / Jenkins 等流水线的内容集中在 `references/14-ci-cd-automation.md`，与本地主线不混排。打包默认 `onedir`，安装器只用 Inno Setup，安装位置由用户自定义。

## 许可

MIT。
