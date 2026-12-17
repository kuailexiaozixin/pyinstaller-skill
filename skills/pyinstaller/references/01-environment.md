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

### 本地复现 CI：别 `pip install ./app` 触发 build-isolation（网络坑）

> 仅当你**在本机复现 CI 的"克隆上游源码树 + 构建"流程**时适用；CI 走官方 PyPI 不触发此坑。

**现象**：本机 `pip install <源码树目录>`（源码树直装）在 build-isolation 隔离子进程里要现拉 build backend（如 `hatchling`），报 `No matching distribution found for hatchling` / `Could not find a version`。根因有两层：① **pip 的 build-isolation 隔离子进程不继承环境变量里的镜像源**（`PIP_INDEX_URL` 只作用于顶层 pip，子进程另起炉灶走官方 PyPI）；② 本机网络直连官方 PyPI 慢/被镜像缓存干扰，子进程拉不到 build backend。

**正解（本地）**：不要 `pip install <源码树目录>` 触发 build isolation——
- 让 `.spec` 用 `pathex=[源码树根]` 直接吃**已克隆的源码树**（PyInstaller 阶段本就按 `pathex` 解析 `import`，不需要把 app 装进 venv）；
- 只把该 app 的 **第三方依赖树** 装进 venv（从 `pyproject.toml` 的 `dependencies` 提取清单去重安装，别走 build isolation）；
- 若必须 `pip install <源码树目录>`，则先 `pip install hatchling`（或对应 build backend）再 `--no-build-isolation`，否则隔离子进程照样缺 backend。

**判定**：本地构建报 "No matching distribution"（尤其 build backend）先怀疑**网络 + build-isolation**，别先怀疑 spec 或依赖本身。

---


---

## 依赖安装：pip 为主，uv 为可选加速路线

> 本技能默认 **pip**（覆盖最广、零额外依赖）。**uv 是可选加速路线**——它显著更快，但不是 pip 的即插即换替代品；引入它必须接受下述行为差异。CI/受限网络或依赖树很大时才值得切换；日常 pip 足够。

### 何时用 uv

- 每次全新构建（CI、发布流水线）——解析与安装比 pip 快一个量级（独立基准：冷解析约 10–16×，暖缓存下可达数十倍；首次冷安装仍约 2–8×，差距远小于宣传的 10–100×）。
- 国内镜像或受限网络下 pip 走不通（TLS 指纹拦截/断流重试）——uv 的独立网络栈与并行下载常能完成。
- 依赖树大（数十个直接 + 上百个传递依赖）且需要频繁重解析/重安装。

### uv 的明确行为差异（不是"换一行命令就好"）

- **`--user` 与 venv 要求随 uv 版本变**：早期版本不识别 `--user`、要求显式 venv；较新版本已提供 `--user` 与 `--system`，且当 uv 与 Python 同目录安装时能自动定位解释器。不要凭记忆断言，用 `uv pip install --help` 当场核对这两个开关是否存在，按实测结果选；
- **不读 pip.conf / `PIP_*` 环境变量**——用 `UV_*`、`uv.toml` 或 `pyproject.toml` 的 `[tool.uv.pip]`；
- **默认不编译 .pyc**（首次 import 变慢；Docker 生产建议 `UV_COMPILE_BYTECODE=1`）；
- **索引策略默认 `first-index`**——每个包只从第一个含它的索引取（防御依赖混淆）；pip 是多索引择优。要用 pip 行为须显式 `--index-strategy unsafe-best-match`，并自担依赖混淆风险；
- **解析结果可与 pip 不同**（合法但版本选择不同）。要稳定重现：收紧版本约束或用 lockfile；`uv pip compile` 默认不写文件（要 `-o`）、extras 默认剥离、index 默认不写入；
- **同一个 venv 并行安装会被串行化**（uv 加锁，pip 并行容忍）——多 job 并行需调大 `UV_LOCK_TIMEOUT` 或串行；
- **企业私网/私有索引**需显式配置；uv 能按需下载 Python（`uv python install`），封闭网络里这条路走不通；
- **uv 迭代快**——生产环境必须 pin 版本；
- **uv 补不了"缺失的原生运行时"**（如 embeddable Python 缺 venv/pip/CA bundle 时），先补齐再谈加速。

### 两种路线在 PyInstaller 工作流里的位置

uv 只替代 venv 创建与装依赖两步；**构建仍是 `python -m PyInstaller`**，指向 uv 准备好的那个解释器。

```bash
# pip 路线（默认）
python -m venv .build-venv
.build-venv/Scripts/pip install <你的应用实际依赖> pyinstaller
.build-venv/Scripts/python -m PyInstaller --clean --noconfirm main.py
```

```bash
# uv 路线（可选加速）
uv venv --python 3.13 .build-venv
uv pip install --python .build-venv/Scripts/python.exe     --index-url https://pypi.tuna.tsinghua.edu.cn/simple     <你的应用实际依赖> pyinstaller
.build-venv/Scripts/python -m PyInstaller --clean --noconfirm main.py
```

### 本技能的取舍

**双路线，pip 为主、uv 可选**——不统一改成单路线：

- 单走 pip 会排除掉"CI 全新构建/受限网络"这个 uv 的主要价值场景；
- 单走 uv 又会把 `--user`、多索引择优、企业私网、并行安装这些 pip 行为当既定期望，制造 CI 回归。

两个入口并存、按场景选，是成本最低的兼容方式。国内镜像优先（清华/阿里/中科大/bfsu），官方源最后兜底；具体可用性随网络环境变化，**用前先探活**。CI 上用 `astral-sh/setup-uv` 官方 action；随仓库分发 uv 二进制（15–22MB）前先确认它真能解决你的网络问题——否则只是额外的资产负担。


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
