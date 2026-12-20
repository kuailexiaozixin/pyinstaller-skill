# CI/CD 自动化构建（PyInstaller 专项）

> 本文覆盖把 PyInstaller 打包流程放进**自动化流水线**的全部工程细节。主线文档（`01`/`03`/`08` 等）面向**本地交互式制作安装包**，不涉及流水线；凡属流水线的内容都在本文，需要时来此查阅。
>
> 适用读者：要把「构建 → 冒烟 → 封装 → 投放」搬上 CI/CD（GitHub Actions / Jenkins / GitLab CI / Azure Pipelines 等）的工程实践。若只在本地制作安装包，本文可整篇跳过。

## 0. 流水线化的前提：三条铁律

流水线与本地构建的差异不是"换个地方敲命令"，而是三条硬约束，违反任何一条都会在 runner 上产出**看似成功实则不可用**的产物：

1. **无交互、无桌面、无真人**——任何 `input()`、`pause`、GUI 点击、MessageBox 等待都会让 runner 挂死直到超时；
2. **每次都是干净环境**——runner 不继承你本机的 venv、环境变量、PATH、证书存储、代理配置；
3. **失败必须显式**——退出码非 0 才是唯一可信的失败信号；日志里出现 `Error`/`Traceback` 而退出码 0 的，是假绿。

### 本地能跑 ≠ runner 能跑：差异清单

| 维度 | 本地 | CI runner | 流水线侧对策 |
|---|---|---|---|
| Python 环境 | 你装好的 venv | 裸机 | 用 `actions/setup-python` 或 runner 镜像自带的 Python |
| 桌面会话 | 有（窗口可见） | **无**（headless） | 冒烟测试关窗检，GUI 相关断言全部降级 |
| 磁盘 | 充裕 | 配额有限（≈14GB） | 及时删 `build/`、`dist/` 中间产物 |
| 网络 | 直连/代理/镜像均可 | 机房出口 | 依赖源走可用镜像；CI 直连 PyPI 不通时设 `PIP_INDEX_URL`/`PIP_TRUSTED_HOST`（第三方 action 里即其 `pypi_url`/`pypi_index_url` 输入），但 build isolation 子进程不继承镜像（见第 1 节）；**构建期不拉外部运行时**（见第 4 节） |
| 时区/区域 | 本机 | UTC | 时间戳相关断言（构建号、版本）用 UTC 或显式设定 |
| 时间配额 | 无限制 | job 级 `timeout-minutes` | PyInstaller 必须 `subprocess` 设 `timeout`，防挂死烧穿配额 |
| 文件编码 | 系统 GBK/UTF-8 随你 | **UTF-8 优先，控制台默认 UTF-8 也可能 GBK** | 脚本读写统一 `encoding="utf-8"`；写文件给 BOM 与否按消费方定 |
| 退出码语义 | 你自己看 | **唯一信号** | 每个阶段 `if ($LASTEXITCODE -ne 0) { throw }`，别让失败被吞 |

---

## 0.5 发布构建的门禁：bootloader 必须源码编译且验证（StellarHub CI 实践）

对杀软误报敏感的应用，发布构建要把"bootloader 是否源码编译"做成**硬门禁**而非可选优化（StellarHub 的 `build.ps1` + `check_bootloader.py`，`examples/StellarHub/packaging/`）：

1. **编译时机**：装好 pinned PyInstaller 后，用 `vswhere` 找 MSVC C++ 编译器；找到就设 `PYINSTALLER_COMPILE_BOOTLOADER=1` 后 `pip install --no-binary pyinstaller` 从 sdist 编译（卸载预编译版在前）。
2. **验证不回退**：编译后再跑 `check_bootloader.py`——它下载同版本官方 wheel 比 `run.exe`/`runw.exe` 的 SHA256，相同=静默回退了预编译版（退出 1）。
3. **CI 强制、本地宽容**：GitHub Actions 里设 `STELLARHUB_COMPILE_BOOTLOADER=1` 且 `STELLARHUB_REQUIRE_COMPILED_BOOTLOADER=1`，验证失败就 `throw`（绝不带着预编译 bootloader 出发布包）；本地无编译器时只 `Write-Warning` 并标注"本地构建不用于发布"。
4. **编译前先探测**：`.buildenv` 里若已是编译版（`check_bootloader.py` 退出 0），跳过重编，省几分钟。

**判据**：发布版通过"SHA256 与官方 wheel 不同"证明编译成功；只看"编译命令退出 0"会被静默回退骗过。验证器源码与集成手法见 [故障排除](07-troubleshooting.md) 的「编译完必须验证」节。

## 1. 依赖安装：build-isolation 是本地复现的头号坑

**症状**：你按 CI 的做法在本机 `pip install ./app`（源码树安装），报 `No matching distribution found for hatchling`（或 `hatchling`/`setuptools`/`wheel` 任一）——而换台机器同样的命令却成功。

**根因**：`pip install <本地目录>` 默认开启 **build isolation**——pip 会新建一个隔离环境、只装 `pyproject.toml` 的 `[build-system] requires`（如 `hatchling`），然后从**默认 index** 下载它。此时：

- 你配的镜像源（`PIP_INDEX_URL` 环境变量）**不会**被这个隔离子进程继承——pip 的设计就是隔离；
- CI runner 直连 PyPI 通，所以 CI 上不暴露；你的机器直连 PyPI 不通，于是"本地失败、CI 成功"。

**对策（按场景二选一）**：

| 场景 | 正确做法 |
|---|---|
| CI 流水线装应用 | 正常 `pip install ./app`——runner 能直连 PyPI，build isolation 无害 |
| 本地复现 CI 的"源码树 + 构建"流程 | **不走 build isolation**：只把该 app 的**第三方依赖树**装进 venv（从 `pyproject.toml` 的 `dependencies` 提取清单去重安装），源码本身用 `pathex` 让 PyInstaller 直接引用，不 `pip install` |
| 无论如何都拿不到 hatchling | 显式给隔离环境喂源：`pip install --no-build-isolation ./app`（需本机已装 build backend），或 `PIP_INDEX_URL=<镜像> pip install ./app` 仍无效时改用上一条 |

**教训**：CI 上装应用与本地装应用的正确姿势不同；把 CI 命令抄到本机跑之前，先确认你的网络能不能直连默认 index。

---

## 2. 构建驱动脚本：为无人值守而写

PyInstaller 一个命令可能跑数分钟；在流水线里它必须**不会挂死**、**失败必报**。构建驱动脚本（无论 Python/PowerShell/bash）的纪律：

- **`subprocess` 必设 `timeout` 并检查 `returncode`**：PyInstaller 的 Analysis 阶段遇到异常依赖可能永久挂起（等一个不存在的 stdin、死循环递归），本地你能 Ctrl+C，runner 只会烧到 job 超时；
- **用 `logging` 而非 `print`**：runner 按行捕获 stdout/stderr，`logging` 的时间戳与级别让日志可检索；
- **禁裸 `except:`**：写 `except Exception as e` 并记录——否则一个模块没收集到会被静默吞掉，产出缺文件的"成功"包；
- **路径用 `pathlib.Path`**：runner 的 workspace 路径可能含空格与中文，字符串拼路径在异编码环境下脆弱；
- **构建/清理/冒烟/校验职责分离**：单函数只做一件事——流水线需要按阶段并行或跳过某些阶段，耦合在一起就无法复用；
- **POSIX 兼容细节**：文件编码（见第 0 节）、行尾（`core.autocrlf`）、可执行位（PowerShell/bash 脚本在 checkout 时保留或丢失）。

---

## 3. 冒烟测试：无头环境适配

PyInstaller 的冒烟测试（起 EXE → 探端口 → 断言）在桌面上很直观，但 **runner 没有桌面**——凡是"窗口句柄在不在""截图非空"这类 GUI 断言，在 headless 环境必然失败。冒烟脚本必须支持**降级开关**：

```python
import argparse, os, sys
from pathlib import Path

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-window-check", action="store_true")
    ap.add_argument("--exe", default=str(EXE_PATH))
    ap.add_argument("--port", type=int, default=HTTP_PORT)
    args = ap.parse_args()

    # 无头环境（CI runner / SSH 会话 / 远程桌面断开）跳过窗口检测
    if args.no_window_check or os.environ.get("SMOKE_NO_WINDOW_CHECK") == "1":
        globals()["WINDOW_CHECK"] = False
    globals()["EXE_PATH"] = Path(args.exe)
    globals()["HTTP_PORT"] = args.port
    globals()["CHECK_URL"] = f"http://127.0.0.1:{args.port}/"
    sys.exit(0 if run_smoke_test() else 1)

if __name__ == "__main__":
    main()
```

```powershell
# PowerShell：无头环境跳过窗口检测
$env:SMOKE_NO_WINDOW_CHECK = "1"
python scripts/smoke_test.py
```

**设计要点**：入口只有一个参数化 `main()`（同时支持 `--exe`/`--port`/`--no-window-check` 与环境变量），不要在文件里放两份 `main()`——后者会被前者覆盖，排错时看哪份生效都分不清。

**退出码契约**：`0` = 冒烟通过，非 0 = 失败。CI 的 step 只看退出码；日志里"看起来没问题"不算数。

### 端口选择：固定 vs 动态发现

冒烟与视觉质检都需要知道 EXE **实际**监听端口，两种姿势：

- **固定端口**（适合需要反复复跑、与外部断言对齐的场景）：启动时给 `PORT=51888`，冒烟脚本与视觉脚本访问同一个。代价是端口冲突时失败。
- **动态发现**（**推荐**、零配置）：让 EXE 自己 `find_free_port()` 在区间内挑空闲端口，启动输出打印 `[OK] 服务启动：http://127.0.0.1:5099`，冒烟/质检脚本从输出正则读回真实端口。彻底避开 8765/8766 这类被容器软件常驻的端口冲突。

---

## 4. 构建期依赖纪律：外部资产前置到仓库

**原则**：构建期**不联网拉运行时资产**。凡是构建必需的、不会随 pip 安装进来的二进制（运行时库、bootstrapper、VC++ 分发件、WebView2 Runtime 安装器等）：

1. 先在本机拉一次，校验头字节与大小（可执行文件应为 `MZ`），提交进仓库；
2. 流水线只做**离线校验**（size + MZ 头），不从公网现拉。

**反面案例**：某次把"联网下载 Evergreen Bootstrapper"写进 CI step，runner 拉到的是 CDN 的 JS 中间页（几 KB 的 HTML）而非 1.6MB 的 exe——校验缺失时打包进安装包，用户侧才暴露"装不上"。

### 新增 pip 依赖的评审清单（CI 里加依赖前必过）

上面讲的是"二进制资产"，但 CI 最常见的问题是**为加功能盲装 pip 依赖**：一句 `pip install` 看着轻巧，PyInstaller 会把整棵依赖树收进 frozen 包，体积和冲突都在构建后才暴露。任何往构建环境新增 pip 依赖的改动，先在**本机**过完这张清单再写进 workflow：

1. **体积记账**：逐个查新包 wheel 大小与安装后体积（`pip show`/PyPI JSON），预估对冻结包的影响；对大头（SDK、原生扩展、带数据文件的包）要有心理预期，别事后才发现体积暴涨；
2. **传递依赖展开**：`pip show <包>` 的 `Requires` 递归看一遍，确认会拉入哪些新栈（调度器、HTTP 客户端、加密库等），判断是必要成本还是可避免；
3. **版本冲突/降级检查**：把新依赖与项目现有依赖一起 `pip install` 到临时 venv，跑 `pip check`；若有版本降级，确认降级版本仍满足所有约束（详见[体积篇](13-volume-optimization.md) "依赖去重与重复栈体检"）；
4. **frozen 可导入性**：确认这些包在 PyInstaller 下能被收集——动态导入的 SDK 要补 `hiddenimports`，带 dist-info 元数据查询的要用 `collect_all` 或显式收 metadata（见 04）；本机 `import` 成功不等于 frozen 后成功；
5. **冒烟断言**：CI 打包后加断言——新功能依赖能 `import`、对应能力在产物里可见，避免"构建绿但功能缺失"的假绿。

**判据**：清单五项全过才把 `pip install` 写进 workflow；任何一项存疑，先在本机用同一套命令复现并核对，再决定。

---

## 5. 封装安装包：ISCC 在流水线上的用法

Inno Setup 的编译器是命令行程序，天然适合无人值守：

```powershell
# 7.x（推荐）-qp 静默进度；6.x 对应 /Qp
& "D:\Inno Setup 7\ISCC.exe" -qp installer.iss
if ($LASTEXITCODE -ne 0) { throw "ISCC failed: $LASTEXITCODE" }
```

**跨机器注意事项**：

- **安装 Inno 的姿势**：winget/Chocolatey 装的 Inno **不在 PATH**，写全路径或用 choco 的 shim；runner 镜像通常没有 Inno，需在 workflow 里显式装；
- **版本敏感**：choco 的 `--version` 只吃精确版本号（不接受 `7.x` 范围）；`--order-by-popularity` 语法已变，用 `--exact --limit-output` 拿 `name|version` 再正则校验；
- **参数随版本变**：7.x 用 `-qp`，6.x 用 `/Qp`——把 6 的 `/Qp` 传给 7 会报 `You may not specify more than one script filename`（被当成脚本名）；
- **相对路径陷阱**：`.iss` 里 `Source:`/`OutputDir:`/`MessagesFile:` 一律相对 **.iss 文件所在目录**解析，不是 CWD；流水线里先把 `.iss` 拷到固定目录、把所有占位符替换为绝对路径再编译；
- **退出码**：`0` 成功、`1` 初始化失败、`4` 编译过程致命错误、`7/8` 前置判定无法继续——非 0 先看编译输出，装到目标机失败再看安装器日志（安装命令加 `/LOG="路径"`）。

---

## 6. GitHub Actions 参考实现

```yaml
name: build-installer
on:
  workflow_dispatch:
  schedule:
    - cron: "0 18 * * *"     # 每天 UTC 18:00
  push:
    paths: ['.github/workflows/**', 'packaging/**', 'scripts/**']

permissions:
  contents: write            # 需要建 release

concurrency:
  group: build-installer
  cancel-in-progress: false  # 构建不取消

jobs:
  build:
    runs-on: windows-latest
    timeout-minutes: 25
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 1
          persist-credentials: false   # 用 PAT 发 release 时避免令牌残留

      - name: Setup Python 3.13
        uses: actions/setup-python@v5
        with:
          python-version: "3.13"
          check-latest: true

      - name: Install Inno Setup 7 (exact version)
        shell: powershell
        run: |
          $line = (choco search innosetup --exact --limit-output) | Select-Object -First 1
          $ver = ($line -split '\|')[1].Trim()
          if ($ver -notmatch '^\d+\.\d+(\.\d+)*$') { throw "bad version: '$line'" }
          choco install innosetup --version $ver --yes --no-progress
          if ($LASTEXITCODE -ne 0) { throw "choco install failed" }

      - name: Build EXE
        shell: powershell
        run: |
          python -m pip install --upgrade pip
          python -m pip install ./upstream
          python -m pip install pyinstaller==6.22.3
          python -m PyInstaller --noconfirm --clean packaging/App.spec
          if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

      - name: Compile installer
        shell: powershell
        run: |
          $iss = Get-Content packaging/app.iss -Raw -Encoding utf8
          $iss = $iss.Replace('{SOURCE_DIR}', (Resolve-Path dist/App).Path)
          $tmp = Join-Path $env:RUNNER_TEMP app-build.iss
          $iss | Set-Content $tmp -Encoding utf8 -NoNewline
          Copy-Item packaging/ChineseSimplified.isl (Join-Path $env:RUNNER_TEMP 'ChineseSimplified.isl') -Force
          & "C:\Program Files (x86)\Inno Setup 7\ISCC.exe" -qp $tmp
          if ($LASTEXITCODE -ne 0) { throw "ISCC failed: $LASTEXITCODE" }

      - name: Smoke test (double-click equivalent)
        shell: powershell
        run: |
          $env:SMOKE_NO_WINDOW_CHECK = "1"
          python scripts/smoke_test.py --exe dist/App/App.exe
          if ($LASTEXITCODE -ne 0) { throw "smoke failed" }

      - name: Publish pre-release
        if: github.event_name != 'push'
        uses: softprops/action-gh-release@v2
        with:
          tag_name: nightly-${{ github.run_number }}
          prerelease: true
          files: packaging/installer/*.exe
```

### 工程要点

- **`persist-credentials: false`**：push 动作会往仓库写认证令牌；用 PAT/App 令牌发 release 时必须关掉，避免长期残留；
- **`concurrency` + `cancel-in-progress: false`**：保证构建串行且不互相取消（一次取消可能留下半套产物）；
- **发布门禁**：`if: github.event_name != 'push'`——只有手动/定时触发才发 release，纯 push 不污染 release 列表；
- **英文名 vs 数字名**：tag 用 `nightly-<run_number>`，run_number 单调递增、天然唯一，比日期更抗并发；
- **每个 step 都查 `$LASTEXITCODE`**：PowerShell 的 native 命令失败不会自动中断，漏查就是假绿。

---

## 7. Jenkins Pipeline 参考实现

```groovy
pipeline {
    agent { label 'windows' }
    stages {
        stage('Build') {
            steps {
                bat 'python -m pip install pyinstaller'
                bat 'python -m PyInstaller --noconfirm --clean packaging/App.spec'
            }
        }
        stage('Compile installer') {
            steps {
                bat '"C:\\Program Files (x86)\\Inno Setup 7\\ISCC.exe" -qp installer.iss'
            }
        }
        stage('Smoke Test') {
            steps {
                bat 'set SMOKE_NO_WINDOW_CHECK=1 && python scripts/smoke_test.py --exe dist\\App\\App.exe'
            }
            post {
                failure { error '冒烟测试失败，构建中止' }
            }
        }
    }
    post {
        always { cleanWs() }        // runner 磁盘配额有限，CI 失败也要收尾
        failure { emailext body: 'check log', subject: 'BUILD FAILED', to: 'team@example.com' }
    }
}
```

**要点**：`post { failure { error } }` 显式把失败升级为构建失败；`always { cleanWs() }` 保证配额回收。

---

## 7.5 runner 路线：原生 Windows（主线） vs Wine/Docker 交叉构建（降级替代）

上面第 6/7 节的参考实现都跑在**原生 Windows runner**（`windows-latest` 或自托管 Windows 机）上——这是主线：GUI 冒烟、ISCC 封装、第 0.5 节 bootloader 门禁、代码签名全链路可跑。

**降级替代**：账号/团队拿不到 Windows runner 时，可用「ubuntu runner + Wine 容器」交叉构建 Windows EXE（第三方现成实现：JackMcKew/pyinstaller-action-windows，血缘 cdrx/docker-pyinstaller；用法与版本现状见 7.6 节）。但它有**三条硬边界**，任何一条命中就回到原生 Windows 路线：

1. **产物只到 EXE 为止**——无 GUI 冒烟（Wine 里起窗不可信）、ISCC 封装与 MSVC/bootloader 门禁（vswhere）都不可用；
2. **PyInstaller 版本被第三方镜像 pin**（JackMcKew 默认 5.13，变体 6.8.0）——版本失控即 hook/缺陷问题（见 7.6 节已知缺陷）；
3. **Wine 仿真脆弱**（`ucrtbase.dll.crealf` 等未实现函数需 xvfb + winetricks vcrun2019 绕过），产物与原生 Windows 构建行为可能有差异，发布级产物仍应在原生 Windows 上复验一次。

## 7.6 复用第三方 CI action 的纪律

用第三方 PyInstaller action（如 JackMcKew/pyinstaller-action-windows，marketplace 名 “PyInstaller Windows”）时，四条前置核对：

1. **pin 到 tag，不 `@main`**——`@main` 意味着构建随上游仓库漂移，复现性归零；
2. **核对镜像内 PyInstaller 版本**——JackMcKew 默认镜像 pin 5.13；5.13 + setuptools≥70 缺 `pkg_resources` 钩子，报 `ModuleNotFoundError: pkg_resources.extern`，需按 issue #51 / 上游 pyinstaller#8554 在 `.spec` 手工加 `hiddenimports=['pkg_resources.extern']`（或用其 6.8.0 变体）；
3. **核对维护状态**——该 action 最后提交 2025-03（v0.1.2），休眠项目：用前过一遍 open issues，把已知坑写进 workflow 注释；
4. **构建纪律不随 action 消失**——action 只替“构建”一个 step，第 0 节三铁律、退出码检查、产物校验仍由 workflow 承担；artifact 路径以 action 入口脚本实际输出为准（JackMcKew 是 `./dist/windows`，相对 `path` 输入目录；其 README 示例里的 `src/dist/windows` 是旧路径，别照抄）。

（对照研究全文与可点击出处见工作区 `pyinstaller-ci-research/jackmckew-action-contrast-study.md`，技能内只留主干结论。）

---

## 8. 排错：只在 runner 上出现的失败

| 现象 | 根因 | 处置 |
|---|---|---|
| `No matching distribution for <backend>` | build isolation 子进程不吃你的镜像源 | 见第 1 节 |
| 窗口相关断言全失败 | headless 无桌面 | `SMOKE_NO_WINDOW_CHECK=1` |
| 端口 bind 失败 | 8765/8766 被容器软件常驻 | 动态发现端口（第 3 节） |
| `ISCC You may not specify more than one script filename` | 把 6.x 的 `/Qp` 传给了 7.x | 用 `-qp`（第 5 节） |
| ISCC 报找不到 `.isl`/`Source:` 路径 | 相对路径按 .iss 目录解析，非 CWD | 占位符替换为绝对路径（第 5 节） |
| choco `--version 7.x` 报错 | 只吃精确版本 | `--exact --limit-output` + 正则校验 |
| job 跑到 timeout 被杀 | PyInstaller 挂起 | `subprocess(timeout=...)`（第 2 节） |
| 产物"构建成功"但缺文件 | `except:` 吞掉收集失败 | 显式 `except Exception as e` + 记录（第 2 节） |
| 发 release 403 | 缺 `permissions: contents: write` 或令牌被 checkout 冲掉 | 加 permissions + `persist-credentials: false` |
| 下载的运行时资产是 HTML 不是 exe | 构建期联网拉到 CDN 中间页 | 资产前置仓库 + 离线校验（第 4 节） |
| DLL 名单与本地不同 | runner 与本地环境命名变体不同（`libssl-3.dll` vs `libssl-3-x64.dll`） | 递归 + 通配审计，别写死全名 |
| `ModuleNotFoundError: pkg_resources.extern` | 第三方 action pin 旧 PyInstaller（5.13）+ setuptools≥70 缺钩子 | `.spec` 补 `hiddenimports=['pkg_resources.extern']` 或换 6.x 变体（第 7.6 节） |
| 第三方 action 构建后行为漂移/失败不可复现 | 用了 `@main`、镜像内版本 pin 旧或已休眠 | pin 到 tag + 核对维护状态（第 7.6 节）；发布级产物回原生 Windows runner（第 7.5 节） |

---

## 9. 上游同步与漂移跟踪（流水线可选）

若技能/文档树通过流水线同步上游源码，两条纪律：

- **同步只整目录替换指定子树**，绝不触碰脚本、台账与流水线自身；
- **漂移用三层信号**：commit 漂移（提示级）、结构锚点（硬，STALE 必修）、逐 blob 指纹（硬）。任一层不一致时停下人工核对，不要让流水线"自动修复"一份它没读懂的状态。