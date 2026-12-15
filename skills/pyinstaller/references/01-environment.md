# 打包前置：环境审计与最小虚拟环境


---

打包膨胀与运行崩溃的根因多为环境不纯。打包前先做依赖审计、再用最小 venv 隔离——这是体积与可复现性的第一道关口。

## 前置检查：环境审计

在开始打包前，先对当前环境做一次依赖审计，避免打包后因版本/路径问题崩溃：

```bash
# 1. 确认当前在项目虚拟环境
where python | findstr .venv

# 2. 列出项目实际依赖（排除系统包）
pip list --format=columns

# 3. 检查关键原生依赖可达

# 4. 确认打包工具版本
python -m PyInstaller --version
```

## 依赖审计命令

打包前运行以下命令确认依赖状态：

```bash
# 列出全部已安装包
pip list

# 只列出项目核心依赖（从 requirements.txt 中筛选）
pip list --not-required

# 检查是否存在 torch/scipy 等无关大包
pip list | findstr /i "torch scipy tensorflow pandas numpy pillow matplotlib"
# 如果上述包存在，说明环境不纯，应使用最小 venv 打包
```

---


## 体积控制：最小虚拟环境策略

打包膨胀的根本原因是 PyInstaller 扫描当前环境所有可导入包。如果系统环境装了 torch、scipy，它们会被递归追踪打包。

### 正确做法

```bash
# 1. 创建最小 venv
python -m venv .build-venv

# 2. 仅安装项目实际依赖
pip install <你的应用实际依赖> pyinstaller

# 3. 在该 venv 中打包
.build-venv\Scripts\python -m PyInstaller --clean --noconfirm main.py

# 4. 清理
Remove-Item -Recurse -Force .build-venv
```

### 效果对比

| 方式 | 体积 | 问题 |
|------|------|------|
| 系统环境直接打包 | 膨胀 | 包含 torch/scipy 等无关包 |
| 最小 venv 打包 | 显著更小 | 仅包含实际依赖 |

### 还原构建环境

```bash
# 如果打包后需要调试，记录最小依赖清单
pip freeze > requirements-build.txt
# 之后可以用这个文件重建环境
pip install -r requirements-build.txt
```

---

### 最小 venv 的两种口径（消除文档/脚本不一致）

- **默认口径**："必须最小 venv" = `python -m venv .venv`，只装真实运行时依赖（不混装 pytest/构建工具）。
- **体积优化变体**：用独立 `.build-venv` 只装框架 + PyInstaller，打包完即删，把体积从膨胀态压到最小。这是**可选优化**，非额外硬性要求。
- 二者都满足"最小 venv 打包"——只要环境干净（无无关大包如 torch/scipy）。

---


---

## 依赖安装：pip 与 uv 双路线

两种安装路线都可用：**默认 pip**（兼容性最广、零额外依赖），**uv 为可选路线**（解析与下载更快、在某些受限网络下更稳）。下文两节分别给出用法与纪律；选定一种即可，不必混用。

`uv`（Rust 实现的 Python 包管理器）可作为 pip 的替代，用于构建 venv 与装依赖。**它是可选增强，不是必需步骤**——pip 能满足全部场景；当 pip 在目标网络下不可用、或需要它的解析速度时再引入。

## 为什么有时需要它

- **网络受限环境**：pip 直连官方源可能被 TLS 指纹拦截（表现为 403 Forbidden）或断流重试耗尽；uv 的另一个 HTTP 栈常能连通国内镜像。
- **速度**：解析与大依赖树安装通常快数倍，适合"每次全新构建"的流水线。

## 基本用法（在已有 venv 里用 uv，装到指定解释器）

```bash
# 指向某个 venv 的解释器装包（venv 仍由 python -m venv 创建）
uv pip install --python <venv>/Scripts/python.exe \
    --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
    <pkg>
```

```bash
# uv 自己建 venv 并装包（一步）
uv venv --python 3.13 .build-venv
uv pip install --python .build-venv/Scripts/python.exe <pkg>
```

```bash
# 从 lockfile 精确复现（CI 推荐）
uv pip sync --python .build-venv/Scripts/python.exe requirements.txt
```

## 在 PyInstaller 工作流里的位置

uv 只替代 venv 创建与装依赖两步；**构建仍是 `python -m PyInstaller`**，在 uv 准备好的那个 venv 解释器上执行：

```bash
uv venv --python 3.13 .build-venv
uv pip install --python .build-venv/Scripts/python.exe <你的应用实际依赖> pyinstaller
.build-venv/Scripts/python.exe -m PyInstaller --clean --noconfirm main.py
```

## 纪律

- **uv 装不进"缺失的原生运行时"**（如 embeddable Python 没有 pip/venv/CA bundle 时，先补齐再谈快；见 11 §5 的 embeddable 清单）。
- 国内镜像优先（清华/阿里/中科大/bfsu），官方源作为最后兜底；**具体可用性随网络环境变化，用前先探活**。
- uv 的 `--index-url`/`--extra-index-url` 语义与 pip 相同；`--python` 指定目标解释器，不会自己再建环境（除非显式 `uv venv`）。
- CI 上用 `astral-sh/setup-uv` 官方 action；或下载单文件二进制（约 15–22MB）随仓库分发——**注意这会加大构建资产**，除非网络真的需要，否则不必捆绑。

---

## 打包前目标应用审计：先给应用"拍照"（运行契约清单）

**上面的检查全是"构建机够不够干净"。冻结前还必须在源码（venv）模式下把目标应用完整跑通一遍，把它的运行契约录下来**——冻结态所有坑（端口占、子进程起不来、通道消失、卸载删不掉）都是契约里某一项没录到。清单（每项落盘成一行笔记再动手）：

| # | 契约项 | 怎么录 | 冻结后果 |
|---|--------|--------|----------|
| 1 | **默认端口 + 占用者** | 起服务看日志打印的端口；`Get-NetTCPConnection -LocalPort <p> -State Listen` 查 OwningProcess | 入口要探端口回退（见 `11-frozen-gateway.md` §6 / `12-double-click-survival.md`）；容器软件等常驻 8765/3000 这类端口在用户机上最常见 |
| 2 | **配置/数据落点** | 看启动日志的 Config/Logs 行；看 CWD 与用户家目录新增了什么 | 决定卸载该删什么、不该删什么；落 {app} 会被 `[UninstallDelete]` 连删（见 09 警告） |
| 3 | **子进程派生方式** | grep `sys.executable` + `"-m"` | `[exe, -m, pkg, ...]` 冻结态需入口翻译（见 11 §2） |
| 4 | **插件/通道发现机制** | grep `importlib.resources`、`import_module("..." + name)` | 探盘型发现 → `module_collection_mode=pyz+py`（见 11 §3） |
| 5 | **安装源差异（wheel vs 源码）** | diff PyPI wheel 的 site-packages 清单与 editable 源码目录 | 有些运行时资产只在 wheel 里、不进 git（如原生 TUI 二进制），或仓库里有 gitignored 构建产物（如 WebUI `dist/` 需先在源码树里存在）；缺哪样冻哪样**运行时才炸**，先核对别临场补 |
| 6 | **首轮交互确认** | 首次启动看是否有 `[Y/n]` 提示 | 冻结入口要自动应答（`--yes` 类参数），双击无终端场景不能卡死 |
| 7 | **卸载时的在跑进程** | 装好启动后跑一次卸载 | detached 子进程锁文件 → 卸载前必须先停（见 09 `[Code]` 钩子） |
| 8 | **源码树卫生** | `find . -name __pycache__` 后清 | `__pycache__`（本次实测 45 个目录、约 2.4MB）在 collect 时会被扫进包，构建前先清 |

> 录契约用源码 venv 版即可（不要等冻结版）：venv 版起不来的问题先解决，冻结版只该复制这个契约、不要新增行为差异。
