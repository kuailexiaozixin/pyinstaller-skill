# 打包模式选型与决策约束


---

PyInstaller 有两种产物形态。选哪种不是纯偏好，而是被**交付渠道反向约束**的——先定渠道，再定模式，不留返工。

## onefile 与 onedir 取舍

| 模式 | 产物形态 | 优点 | 代价 |
|------|---------|------|------|
| `--onedir`（**工程推荐**） | 目录内含 EXE + `_internal/` 依赖（PyInstaller 6 起） | 不解包、启动快、依赖可见易排错 | 整目录分发；移走 `_internal/` 即崩；需安装器规整 |
| `--onefile` | 单个 `.exe`，自包含 | 分发简单，双击即用 | 每次启动解压到 `%TEMP%\_MEIxxxxxx`、启动慢、临时目录崩溃时可能残留、运行期难排查 |

**工程上推荐 `--onedir`**：onefile 的启动解压与临时目录运行带来延迟与排查困难；onedir 启动快、依赖可见。代价是产出**一整个散文件夹**，不便直接投放——所以本技能的交付路径是「onedir bundle → Inno Setup 安装包 → 用户」（见 `09-installer-innosetup`），不做"直接分发散文件夹/制作安装包"的二选一分叉。

onefile 仅在用户明确要"单个 exe、无需安装器、能接受启动慢"时作为备选。

## 杀软误报的正确归因

**纠正一个常见误解**：标准 PyInstaller 的 onefile 与 onedir 误报率**并无显著差异**（VirusTotal 实测均约 4/71）。真正诱发误报的是：

1. **UPX 压缩**——打包务必加 `--noupx`（`.spec` 内用 `EXE(..., upx=False)`）；
2. **未签名**——分发前用 `signtool` 做代码签名并加时间戳（见 `07-troubleshooting`）；
3. **默认 bootloader 签名**——重编译 bootloader 可显著降低误报（约 1/71），属进阶方案。

所以不要把"onedir 误报少"当因果；onedir 的真实优势是**启动快与易排错**，误报要靠 `--noupx` + 签名 + 可选自定义 bootloader 解决。

## 反向约束：渠道倒逼模式

- 上架 **Mac App Store** → 必须 `onedir` + sandbox 签名，`onefile` 无法 sandbox 签名、直接出局；
- **多 OS / 多 Python 环境** → 各目标环境分别构建，PyInstaller 不支持交叉编译，不能一台机器打全平台；
- **GNU/Linux 兼容旧系统** → 须在目标支持的最老 glibc 版本上构建。

上下文见 SKILL.md「三层主线与顺序」。

## 工具选型边界

PyInstaller 是 mainstream 首选（hook 最全、跨平台、社区活跃）。特定场景可评估替代：Nuitka（真编译、启动与体积敏感，内置 PywebViewPlugin）、py2exe（Windows-only、MIT）、pyfuze（跨平台单文件、基于 APE+uv）。本技能主线只讲 PyInstaller，替代工具按需自行评估，不在此展开。

---

## Nuitka 替代方案（体积/启动/逆向敏感时）

Nuitka 把 Python 编译为 C 再成本机机器码，通常更小、更快、更难逆向。对 pywebview 有内置官方插件（standalone 自动激活，自动收后端模块与 webview/lib/js、处理 pythonnet/pyobjc/PyGObject）。

```bash
uv pip install --python .build-venv/Scripts/python.exe nuitka
.build-venv/Scripts/python -m nuitka --standalone --follow-imports \
  --include-package=<你的包> --include-package=uvicorn \
  --output-dir=build_nuitka --windows-console-mode=force main.py
# 产物：build_nuitka/main.dist/main.exe（目录形态）
```

| 维度 | PyInstaller | Nuitka |
|------|-------------|--------|
| 原理 | 字节码打包 | 编译为 C → 机器码 |
| 体积 | 通常 15–30 MB | 通常 20–40 MB |
| 启动 | onefile 解压延迟 | 本机代码直接启动、更快 |
| 逆向 | 字节码可提取 | 难逆向 |
| 构建 | 30–90 秒 | 3–10 分钟 |

进阶优化参数（`--lto=yes`、`--enable-plugin=anti-bloat`、`--nofollow-import-to=<mods>`、`--python-flag=no_docstrings`）实测可降体积 45–65%、启动提升 15–25%，但属可选增强。**Nuitka 只作性能/安全敏感场景的替代**，本技能主线仍是 PyInstaller onedir + Inno Setup；Nuitka standalone 产出目录，切换到它后 onefile/onedir 取舍不再适用。
