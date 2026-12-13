# 打包命令、参数与构建驱动


---

## 标准打包命令（onedir 为准）

```bash
python -m PyInstaller --onedir --clean --noconfirm \
  --name MyApp \
  --additional-hooks-dir pyinstaller_hooks \
  --add-data "src;src" \
  --icon assets/icon.ico \
  --version-file version_info.txt \
  main.py
```

- `--onedir`：**本技能默认**（散文件夹，再由 Inno Setup 做成安装包）；用户明确要单文件时改 `--onefile`。
- `--noupx`：禁用 UPX 压缩、回避杀软误报（**必加**；`.spec` 内用 `EXE(..., upx=False)`）。
- `--console`：Web 桌面应用保留终端看启动日志；纯 GUI 用户程序可 `--windowed`（但 stdout 为 None、排障困难）。
- `--clean --noconfirm --distpath --workpath`：构建驱动常用清理与路径选项。
- `--hidden-import <模块>`：函数内懒加载模块静态分析抓不到，需显式声明；也可写进 `src/pyinstaller_hidden_imports.txt` 由构建脚本读取。
- `--collect-all/submodules/data/binaries`：第三方库依赖收集，详见 `04-spec-and-hooks`。
- `--add-data`：Windows 分隔符 `;`、macOS/Linux `:`；资源路径处理见 `06-runtime-paths`。
- `--version-file` / `--icon`：见 `05-version-metadata-icons`。

> 桌面壳/框架专属参数（如桌面壳的平台后端 `--hidden-import`、框架整包 `--collect-submodules`）不在本文默认清单，须按项目栈经参数传入（示例见下「栈示例传参」节）；本文只列通用参数。

## 构建驱动三路线

| 路线 | 适用 |
|------|------|
| 纯 Python（`scripts/build_fast_example.py` 范式） | 无 PowerShell、CI、路径含空格首选 |
| PowerShell（`scripts/build_windows_exe.ps1`） | Windows 交互构建、需自动定位系统 DLL |
| Git Bash 薄包装（`scripts/build_windows_exe.sh`） | 已用 bash 的场景转发到 .ps1 |

> 说明：随附 `scripts/` 下的构建驱动是特定实证栈（FastHTML+pywebview）的参考实现，其头部注释沿用当时的 `--onefile` 默认；本技能当前立场是 `--onedir` + Inno Setup 安装包（见 `02-mode-selection`）。使用脚本时按需把参数改为 onedir，或据此自行改写。

### 栈示例传参（FastHTML + 桌面壳）

通用驱动默认不内置任何框架/桌面壳收集；以 FastHTML + pywebview 栈为例，调用 `scripts/build_windows_exe.py` 时显式传入（工具名/包名自明，不指向其他技能）：

```bash
python scripts/build_windows_exe.py --app-name MyApp --entry src/main.py \
  --collect-submodules fasthtml --collect-all uvicorn --collect-all starlette \
  --collect-data certifi \
  --hidden-import clr \
  --hidden-import webview.platforms.winforms \
  --hidden-import webview.platforms.edgechromium \
  --add-data "<webview 包目录>/lib;webview/lib" \
  --required-package python-fasthtml --required-package pywebview \
  --required-package pythonnet --required-package uvicorn
```

说明：

- `<webview 包目录>/lib` 先在项目 venv 内探测：`python -c "import webview,pathlib;print(pathlib.Path(webview.__file__).parent/'lib')"`；macOS 改 `webview.platforms.cocoa`、Linux 改 `webview.platforms.gtk`（含 `gi`），矩阵以本技能 `references/07` 之外的桌面壳官方说明为准。
- PowerShell 版 `scripts/build_windows_exe.ps1` 对应参数为 `-CollectSubmodules fasthtml`、`-CollectAll uvicorn,starlette`、`-CollectData certifi`、`-HiddenImport clr,webview.platforms.winforms,...`、`-AddData`、`-AddBinary`（系统 DLL）、`-RequiredPackages`。
- pythonnet 系统 DLL（如 `libffi-8.dll`）静态分析抓不到，经 `--add-binary` 显式传入，不自动探测。

构建脚本纪律：type hints、禁裸 except、`subprocess` 必设 timeout、`pathlib` 处理路径、逐文件写配置、构建后强制冒烟健康端点全 200 才放行（见 `08-smoke-test`）。

## 传入 `.spec` 时的参数合法性（PyInstaller 6.21.0 实测）

命令传入 `.spec` 文件时，所有 makespec 选项（`--onedir`/`--onefile`/`--console`/`--hidden-import`/`--collect-*`/`--add-data`/`--noupx` 等）**一律报错拒绝**，只能保留进程级选项（`--noconfirm`/`--clean`/`--workpath`/`--distpath`/`--log-level`/`--upx-dir`/`--upx-exclude`）。收集指令必须写进 `.spec`。完整清单、onefile/onedir spec 骨架与 stdhook 覆盖法见 `04-spec-and-hooks`。

## 常见故障

| 症状 | 根因 | 修复 |
|------|------|------|
| `Failed to execute script 'main'` | 运行期导入/路径错误 | console 模式重跑看输出，见 `07-troubleshooting` |
| 打包后 `serve()` 卡死 | 冻结态 `reload=True` 失效 | `uvicorn.run(app, reload=False)` |
| 静态文件 404 | 打包后路径变化 | 用冻结资源目录解析，见 `06-runtime-paths` |
| `ModuleNotFoundError` | 懒加载/可选依赖漏收集 | 显式 `--hidden-import`，见 `04-spec-and-hooks` |

---

## 打包铁律（默认取舍，onedir 立场）

1. **默认 `--onedir`** + Inno Setup 安装包；用户明确要单文件才 `--onefile`。
2. **最小 venv 打包**（见 `01-environment`）——避免无关大包膨胀。
3. **Web 应用 `console=True`**——用户看得到启动日志与地址。
4. **函数内懒加载模块必须 `--hidden-import`**（项目声明文件见下）——否则打包"成功"但运行时 `ModuleNotFoundError`，冒烟 HTTP 200 仍可能是假绿（后台子进程静默崩溃）。
5. **不要排除 pip / wheel / setuptools**——setuptools 钩子冲突会让第三方包元数据读取失败。
6. **必须 `--noupx`**——回避杀软误报（真正的误报主因，见 `02-mode-selection`）。
7. **清理旧产物前杀残留进程**——冒烟后子进程释放 EXE 句柄有竞态，下一轮覆盖可能 `PermissionError (WinError 5)`；清理前按 AppName 终止残留 + `WaitForExit` + 重试删除。

## 项目声明文件（零 fork 机制）

通用构建驱动通过读取项目内声明文件适配差异，不硬编码专有模块：`src/pyinstaller_hidden_imports.txt`（懒加载/专有模块，每行一个）、`src/health_endpoints.txt`（冒烟必验的业务健康端点）、`src/pyinstaller_excludes.txt`（额外排除）、`src/pyinstaller_hooks/`（自定义 hook 目录）。

## 构建脚本自身编码纪律

用 type hints；禁裸 `except:`（写 `except Exception as e` 并记录）；用 `logging` 而非 `print`；用 `pathlib.Path` 而非字符串拼路径；`subprocess` 必设 `timeout`（PyInstaller 可能挂起阻塞 CI）且检查 `returncode`；函数职责单一（构建/清理/冒烟/校验分离）。
