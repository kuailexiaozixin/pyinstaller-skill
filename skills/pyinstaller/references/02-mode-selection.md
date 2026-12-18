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
3. **默认 bootloader 签名**——重编译 bootloader 后误报率可回落到 4/71 或更低（因目标与 AV 引擎版本而异），属进阶方案，前置条件见 [07-troubleshooting.md](07-troubleshooting.md#重编译-bootloader-可选)。

所以不要把"onedir 误报少"当因果；onedir 的真实优势是**启动快与易排错**，误报要靠 `--noupx` + 签名 + 可选自定义 bootloader 解决。

## 反向约束：渠道倒逼模式

- 上架 **Mac App Store** → 必须 `onedir` + sandbox 签名，`onefile` 无法 sandbox 签名、直接出局；
- **多 OS / 多 Python 环境** → 各目标环境分别构建，PyInstaller 不支持交叉编译，不能一台机器打全平台；
- **GNU/Linux 兼容旧系统** → 须在目标支持的最老 glibc 版本上构建。

上下文见 SKILL.md「三层主线与顺序」。

## 工具选型边界

本技能主线只讲 PyInstaller（hook 最全、跨平台、社区活跃）；本技能**不建议**迁移到 Nuitka 等替代打包器——真编译路线构建慢、体积收益与工程复杂度不成比例，且需要另立一套插件与排错体系。确有性能或逆向需求时，按 PyInstaller 官方文档与替代工具自身文档另行评估，不在本技能范围。
