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
- `--noupx`：**必加**——默认关闭 UPX 压缩以回避杀软误报（`.spec` 内用 `EXE(..., upx=False)`）；本技能不讨论启用 UPX。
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
| 纯 Python（`scripts/build_fast_example.py` 范式） | 无 PowerShell、路径含空格、跨平台首选 |
| PowerShell（`scripts/build_windows_exe.ps1`） | Windows 交互构建、需自动定位系统 DLL |
| Git Bash 薄包装（`scripts/build_windows_exe.sh`） | 已用 bash 的场景转发到 .ps1 |

> 说明：随附 `scripts/` 下的构建驱动已与主线对齐（`.py`/`.ps1` 均支持 `--mode onedir|onefile`，默认 onedir），栈专属收集一律经参数传入；`--required-import` 声明的依赖才做环境检查，脚本不内置任何特定栈。

### 栈专属传参（通用方法）

通用驱动默认不内置任何框架/桌面壳的收集逻辑；特定栈（Web 框架、桌面壳、常驻网关等）的收集指令由项目或对应技能的打包文档给出，经参数显式传入。通用写法：

```bash
python scripts/build_windows_exe.py --app-name MyApp --entry src/main.py   --collect-submodules <你的Web框架> --collect-all <你的ASGI服务器>   --collect-data <含数据文件的依赖>   --hidden-import <桌面壳平台后端>   --add-data "<依赖资源目录>;资源包内路径"   --required-package <项目必需包>
```

- 桌面壳类应用的 hidden-import（如平台后端模块）与资源目录探测，按所用壳的官方说明或项目自带打包文档；Web 框架类应用的整包收集（`--collect-all <框架>`）与懒加载 `--hidden-import`，按所用框架的官方说明。
- PowerShell 版 `scripts/build_windows_exe.ps1` 对应参数为 `-CollectSubmodules`、`-CollectAll`、`-CollectData`、`-HiddenImport`、`-AddData`、`-AddBinary`（系统 DLL）、`-RequiredPackages`。
- pythonnet 等运行时动态加载的系统 DLL（如 `libffi-8.dll`）静态分析抓不到，经 `--add-binary` 显式传入，不自动探测。
- **核对「某 DLL 是否已进产物」时，递归 `_internal` 且按名称通配**：这类共享/运行时 DLL 落在哪个深度、叫什么后缀随 PyInstaller 版本与构建环境变（如本机是 `libssl-3-x64.dll`、另一台干净构建环境里可能叫 `libssl-3.dll`，无 `-x64` 后缀）。验证用 `Get-ChildItem -Recurse -Filter 'libssl-3*.dll'`（或 `find _internal -name 'libssl-3*.dll'`）先**枚举实际文件名**再判断，不要 grep 单一写死的全名——只查顶层会漏嵌套命中（误报缺失），写死一个变体会在另一环境误报「缺另一变体」。
- **网关/自派生子进程型应用**（应用自己 spawn `[sys.executable, "-m", pkg]` 子进程）有专门配方：入口参数翻译 shim + `module_collection_mode`，见 `references/11-frozen-gateway.md`。

构建脚本纪律：type hints、禁裸 except、`subprocess` 必设 timeout、`pathlib` 处理路径、逐文件写配置、构建后强制冒烟健康端点全 200 才放行（见 `08-smoke-test`）。

## 传入 `.spec` 时的参数合法性

命令传入 `.spec` 文件时，所有 makespec 选项（`--onedir`/`--onefile`/`--console`/`--hidden-import`/`--collect-*`/`--add-data`/`--noupx` 等）**一律报错拒绝**，只能保留进程级选项（`--noconfirm`/`--clean`/`--workpath`/`--distpath`/`--log-level`）。收集指令必须写进 `.spec`。完整清单、onefile/onedir spec 骨架与 stdhook 覆盖法见 `04-spec-and-hooks`。

## 常见故障

| 症状 | 根因 | 修复 |
|------|------|------|
| `Failed to execute script 'main'` | 运行期导入/路径错误 | console 模式重跑看输出，见 `07-troubleshooting` |
| 打包后 `serve()` 卡死 | 冻结态 `reload=True` 失效 | `uvicorn.run(app, reload=False)` |
| 静态文件 404 | 打包后路径变化 | 用冻结资源目录解析，见 `06-runtime-paths` |
| `ModuleNotFoundError` | 懒加载/可选依赖漏收集 | 显式 `--hidden-import`，见 `04-spec-and-hooks` |
| 双击闪退 / `0x8007007E` / DLL 报错 | 运行时动态加载的 DLL 未随 `_internal` 带上（见下表「DLL 诊断」） | 递归 + 名称通配审计 `_internal`，缺则 `--add-binary` 显式补 |

**DLL 诊断（递归 + 名称通配，别只查顶层、别写死全名）**：产物里某个共享 DLL 是否收全，随 PyInstaller 版本与构建环境，落点深度与后缀都变（如 本机 `libssl-3-x64.dll`、另一台干净构建环境里可能叫 `libssl-3.dll`，无 `-x64` 后缀）。审计用递归 `Get-ChildItem -Recurse -Filter`（PowerShell）或 `find -name`（bash）先**枚举实际落到的文件名**再判断，不要 grep 单一写死的全名：

```powershell
# PowerShell：递归 + 通配，枚举 _internal 里某类共享 DLL 实际落到的文件名与路径
Get-ChildItem dist\<App>\_internal -Recurse -Filter 'libssl-3*.dll' | Select-Object FullName, Length
Get-ChildItem dist\<App>\_internal -Recurse -Filter 'libffi*.dll'   | Select-Object FullName, Length
Get-ChildItem dist\<App>\_internal -Recurse -Filter 'ClrLoader.dll' | Select-Object FullName, Length
```

```bash
# bash 等价：先枚举再判断（别只查 _internal/ 顶层，嵌套目录里才是命中）
find dist/App/_internal -name 'libssl-3*.dll' -o -name 'libcrypto-3*.dll' -o -name 'libffi*.dll'
```

命中 0 条 → 该链缺失，按 `--add-binary` / `--collect-dynamic-libs` 补；命中但**后缀变体不同**（`-x64` vs 无）不算失败，只要运行机架构对得上即可。

---

## 打包铁律（默认取舍，onedir 立场）

1. **默认 `--onedir`** + Inno Setup 安装包；用户明确要单文件才 `--onefile`。
2. **最小 venv 打包**（见 `01-environment`）——避免无关大包膨胀。
3. **Web 应用 `console=True`**——用户看得到启动日志与地址。
4. **函数内懒加载模块必须 `--hidden-import`**（项目声明文件见下）——否则打包"成功"但运行时 `ModuleNotFoundError`，冒烟 HTTP 200 仍可能是假绿（后台子进程静默崩溃）。
5. **不要排除 pip / wheel / setuptools**——setuptools 钩子冲突会让第三方包元数据读取失败。
6. **必须 `--noupx`**——本技能默认禁用 UPX（杀软误报主因，见 `02-mode-selection`）；UPX 启用方式不在本技能范围。
7. **清理旧产物前杀残留进程**——冒烟后子进程释放 EXE 句柄有竞态，下一轮覆盖可能 `PermissionError (WinError 5)`；清理前按 AppName 终止残留 + `WaitForExit` + 重试删除。

## 项目声明文件（零 fork 机制）

通用构建驱动通过读取项目内声明文件适配差异，不硬编码专有模块：`src/pyinstaller_hidden_imports.txt`（懒加载/专有模块，每行一个）、`src/health_endpoints.txt`（冒烟必验的业务健康端点）、`src/pyinstaller_excludes.txt`（额外排除）、`src/pyinstaller_hooks/`（自定义 hook 目录）。

## 构建脚本自身编码纪律

用 type hints；禁裸 `except:`（写 `except Exception as e` 并记录）；用 `logging` 而非 `print`；用 `pathlib.Path` 而非字符串拼路径；`subprocess` 必设 `timeout`（PyInstaller 可能永久挂起，无人值守场景会一直烧时间）且检查 `returncode`；函数职责单一（构建/清理/冒烟/校验分离）。
