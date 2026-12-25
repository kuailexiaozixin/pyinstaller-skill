# 打包故障排除与 DLL 诊断


---

# 打包故障排除指南

> 本文档覆盖 PyInstaller 打包后的常见问题及其解决方案。

> **模式约定：本技能默认 `--onedir`（散文件夹，再由 Inno Setup 做成安装包）。** `--onefile` 仅用户明确要单文件时采用；「直接往 `dist/_internal/` 复制文件」式修复不可靠（一律改为 `--add-binary` / `--collect-submodules` / 本技能的 `build_windows_exe` 脚本），取舍依据见 [03-build-commands.md](03-build-commands.md)。

---

## 打包成功但程序无法运行

### 现象

可执行文件生成成功，但双击运行时闪退或报错。

### 原因与对策

#### 1. 缺失 DLL / 依赖库

**原因**：PyInstaller 未能自动收集某些动态库（如 C++ 运行时），或者 `ctypes.CDLL()` 动态加载的 DLL 未通过 `--add-binary` 显式打包。

**对策**：
- 运行 DLL 诊断脚本（参见 [03-build-commands.md#常见故障](03-build-commands.md#常见故障)）
- 使用 `--add-binary` 显式打包缺失 DLL
- 在虚拟机或纯净环境中测试 EXE
- **审计「某 DLL 是否已收全」时，递归搜 `_internal` 且按名称通配**：第三方/共享 DLL（如 OpenSSL 的 `libssl`/`libcrypto`、pythonnet 的 `libffi`）落在哪个深度、叫哪个后缀随 PyInstaller 版本与构建环境变——本机常是 `libssl-3-x64.dll`，干净构建环境上常是 `libssl-3.dll`（无 `-x64` 后缀）。核对用 `Get-ChildItem -Recurse -Filter 'libssl-3*.dll'`（或 `find _internal -name 'libssl-3*.dll'`）先**枚举实际落到的文件名**再判断，不要 grep 单一写死的全名：只查顶层会漏掉嵌套目录的命中（误报「缺失」），写死一个变体会在另一环境误报「缺另一变体」。

#### 2. 静态资源路径错误

**原因**：程序仍尝试从 `src/` 目录加载资源，打包后路径变化导致找不到文件。

**对策**：
- 使用 `sys._MEIPASS` 进行路径兼容性处理（参见 [06-runtime-paths.md](06-runtime-paths.md#路径适配（sysfrozen-检测）)）
- 确认 `--add-data` 的参数格式正确（`源路径;目标路径`）

#### 3. 环境差异

**原因**：打包环境（如 Windows 11）与运行环境（如 Windows 7）版本跨度过大，或架构不一致（x86 vs x64）。

**对策**：
- 尽量在与目标运行环境一致或更低版本的系统中进行打包
- 架构由构建所用的 Python 决定：64 位 Python 产出 64 位 EXE（`--target-arch` 只是 macOS 的 `x86_64`/`arm64`/`universal2` 选项，Windows 上不要传 `64bit`，该值不存在）
- 避免使用仅在较新 Windows 版本上可用的 API

#### 4. 导入失败（ImportError）

**原因**：动态导入或某些第三方库的复杂导入逻辑导致 PyInstaller 未能发现依赖。

**对策**：
- 在命令中添加 `--hidden-import <模块名>`
- 使用 `--collect-submodules <包名>` 收集子模块
- 检查是否有条件导入（`try: import X; except: pass`）

---

## 程序运行慢或内存占用高

### 1. 单文件（--onefile）启动延迟

**原因**：`--onefile` 模式每次启动需将整个包解压到临时目录（`%TEMP%\_MEIxxxxx`），
大型应用解压时间可能达到 3-10 秒。

**缓解措施**：

| 方法 | 效果 | 代价 |
|------|------|------|
| 排除不必要的模块 | 减少解压量 | 需要配置 excludes |
| 使用最小 venv 打包 | 减少依赖体积 | 额外环境管理 |
| 压缩资源文件 | 减少解压时间 | 运行时解压额外开销 |
| 显示启动画面 | 用户体验提升 | 需额外编码 |

**启动日志提示**（在 console 中显示）：

```python
# 在 main.py 入口处
import sys
print(f"[INFO] 正在启动 {getattr(sys, 'frozen', False) and '打包模式' or '源码模式'}")
print("[INFO] 解压完成，正在初始化服务...")
```

### 2. 导入了大量不必要的库

**原因**：`excludes` 列表过空，PyInstaller 将许多运行时不用的模块也打包了。

**对策**：
- 在 excludes 中排除 `unittest`、`tkinter`、`pydoc` 等
- 使用最小 venv 打包（参见 [01-environment.md](01-environment.md#体积控制：最小虚拟环境策略)）
- **注意**：不要排除 `pip` 和 `wheel`（详见 [04-spec-and-hooks.md](04-spec-and-hooks.md#核心原则：不要排除-pip-和-wheel)）

---

## 杀毒软件误报

> 归因校准：标准 PyInstaller 的 onefile/onedir 误报率无显著差异（VirusTotal 基线约 4/71），主因是 UPX 压缩、未签名、默认 bootloader 签名；重编译 bootloader 后可回落到 4/71 或更低（因目标与 AV 引擎版本而异）。onedir 的优势在启动快/易排错，不在误报。

### 1. UPX 压缩导致的误报

**现象**：杀毒软件把产物标记为可疑（特征码匹配）。

**对策**：本技能默认禁用 UPX（`--noupx` / `EXE(..., upx=False)`），重编即可排除该诱因；若曾手动启用过 UPX，按默认禁用重新打包。

### 2. 程序未签名

**原因**：Windows Defender 和 SmartScreen 对未签名的 `.exe` 文件会触发警告。

**对策**：使用 `signtool` 进行数字签名。

### 使用 signtool 进行数字签名

#### 前提条件

- 购买代码签名证书（OV 或 EV 证书）
- 安装 Windows SDK（包含 `signtool.exe`）

#### 签名命令

```powershell
# 基本签名
signtool sign /fd SHA256 /a /f "certificate.pfx" /p "password" MyApp.exe

# 时间戳签名（推荐：证书过期后签名仍然有效）
signtool sign /fd SHA256 /tr "http://timestamp.digicert.com" /td SHA256 ^
  /a /f "certificate.pfx" /p "password" MyApp.exe

# 双重签名（SHA1 + SHA256，兼容旧系统）
signtool sign /fd SHA1 /f "certificate.pfx" /p "password" MyApp.exe
signtool sign /as /fd SHA256 /tr "http://timestamp.digicert.com" /td SHA256 ^
  /a /f "certificate.pfx" /p "password" MyApp.exe
```

#### 验证签名

```bash
signtool verify /a /pa MyApp.exe
# 输出: Successfully verified: MyApp.exe
```

#### 在构建脚本中集成

```powershell
# build.ps1（打包 + 签名）
python -m PyInstaller --onedir --noupx --console --name MyApp main.py

if ($LASTEXITCODE -eq 0) {
    & "C:\Program Files (x86)\Windows Kits\10\bin\10.0.22621.0\x64\signtool.exe" `
        sign /fd SHA256 /tr "http://timestamp.digicert.com" /td SHA256 `
        /a /f "$env:USERPROFILE\certs\mycert.pfx" /p "$env:CERT_PASSWORD" `
        "dist\MyApp.exe"
    Write-Host "[OK] 签名完成"
}
```

### 3. 重编译 bootloader（可选，进阶）

> **适用条件**：仅当 `--noupx` + 签名仍不足以降低误报，且构建环境有 C 工具链（MSVC 或 MinGW-w64）时才考虑。官方 PyInstaller 安装包自带预编译 bootloader，绝大多数场景无需重编译；重编译后误报率可回落到 4/71 或更低，因目标与 AV 引擎版本而异。
>
> **注意**：.NET SDK 无法编译 bootloader（它是 C 代码，用 `waf` 构建），需要 C 编译器。前置工具链见下方「前置条件」。

**前置条件**：
- 安装 C 编译工具链（二选一）：
  - MSVC Build Tools（`winget install Microsoft.VisualStudio.2022.BuildTools`，需勾选「使用 C++ 的桌面开发」工作负载）
  - 或 MinGW-w64（通过 MSYS2 安装）
- PyInstaller 源码（非 pip 安装）：`git clone https://github.com/pyinstaller/pyinstaller`，`cd bootloader`，`python ./waf all`
- 构建成功后，将 `dist/win32/`（或 `dist/win64/`）下的 `python.exe` / `pythonw.exe` 替换到 PyInstaller 安装目录的 `PyInstaller/bootloader/<platform>/` 对应位置（需管理员权限）

**官方文档**：`doc/bootloader-building.rst`（PyInstaller 仓库内）

#### 编译完必须验证：证明 bootloader 真的被换掉（否则静默回退会被当成误报修好了）

重编译最容易踩的坑不是「编不过」，而是**编译脚本静默回退用了预编译 bootloader，却返回 0**——结果误以为修好了，实际没变。判据不是「编译命令退出码」，而是「本地 bootloader 的 SHA256 与官方 wheel 里的不同」。StellarHub 的 `packaging/check_bootloader.py` 是可直接照搬的验证器（`examples/StellarHub/packaging/`，源码级）：

- `installed()`（`:31`）：从 `PyInstaller.HOMEPATH/PyInstaller/bootloader/<PLATFORM>/` 读 `run.exe`/`runw.exe`（`FILES`，`:20`），算 SHA256；
- `official(version)`（`:37`）：`pip download --no-deps --only-binary :all: --platform win_amd64 --python-version 3.13 pyinstaller==<版本>` **只下载不安装**，解出官方 wheel 里 `PyInstaller/bootloader/Windows-64bit-intel/` 下的同名文件算 SHA256；
- `main()`（`:51`）：逐个比对——任一个与官方相同=仍是预编译（`--report` 时退出 0，否则退出 1），全部不同=源码编译（退出 0）。

集成进 `build.ps1` 的做法（StellarHub 实测）：编译前先跑一次 `check_bootloader.py`，退出 0 说明 `.buildenv` 里已是编译版、跳过重编；编译后再跑一次，仍退出 1 就 `throw`（对应 `STELLARHUB_REQUIRE_COMPILED_BOOTLOADER=1`），绝不带着预编译 bootloader 出发布包。本地无 C 编译器时只 `Write-Warning` 并明确标注「本地构建不用于发布」，GitHub Actions 里两个环境变量都设 1 强制编译+校验。

> 注意：这是**验证**手法，不能替代编译本身；`pip download` 需要联网，离线环境应预先缓存官方 wheel 再比对。杀软误报的归因与 4/71 基数的来源见本文件前述「杀毒软件误报」节。

---

## 常见的构建错误

### 错误信息：`Fatal error: Cannot get executable path`

**原因**：路径中包含特殊字符（中文、空格、`&`、`#` 等）或权限不足。

**对策**：
- 将项目移至简单的英文路径（如 `C:\projects\my-app\`）
- 以管理员权限运行构建脚本
- 指定纯英文的 `--workpath` 和 `--distpath`

详细处理参见 [06-runtime-paths.md](06-runtime-paths.md#路径含特殊字符)。

### 错误信息：`AttributeError: module 'xxx' has no attribute 'yyy'`

**原因**：通常是由于 `setuptools` 钩子冲突或包版本不兼容。

**对策**：
- **不要在 excludes 中排除 `pip` 或 `wheel`**
- 升级 / 降级冲突的包
- 使用 `--additional-hooks-dir` 提供自定义钩子

### 错误信息：`Failed to execute script 'main'`

**原因**：通用错误，表示 Python 运行时在 EXE 内部启动时出错。

**诊断步骤**：

```powershell
# 1. 带终端运行以查看错误详情
.\dist\MyApp.exe

# 2. 如果闪退，重定向输出到文件
.\dist\MyApp.exe 2>error.log
Get-Content error.log
```

`PYI_DEBUG` 不是运行时环境变量（它是 bootloader 源码里的编译期宏），设置它不会打开日志。
看不到输出时先确认构建用了 `--console`；`--windowed` 构建没有控制台，先改成 `--console`
重建并从终端运行，才能看到 Python 层报错。

### 错误信息：`ModuleNotFoundError: No module named 'xxx'`

**原因**：PyInstaller 的模块分析器未正确扫描到该模块。

**对策**：
- 添加 `--hidden-import xxx` 到打包命令
- 如果是包内子模块，使用 `--collect-submodules xxx`
- 检查模块是否通过 `__import__()` 或 `importlib` 动态导入

---

## 日志排查通用流程

如果打包后的程序无法查看错误信息：

```powershell
# 1. 临时以 console 模式重建（如果是 --windowed 的 GUI 程序），否则没有输出可看
# 2. 在命令行中直接运行 EXE
.\dist\MyApp.exe

# 3. 捕获并保存控制台输出
.\dist\MyApp.exe > output.log 2>&1
Get-Content output.log

# 4. 使用进程监视器（Procmon）跟踪文件访问
# 下载：https://learn.microsoft.com/en-us/sysinternals/downloads/procmon
```

### 常见返回码速查

Windows 进程退出码是无符号 32 位整数，没有 Unix 的 `-1` 信号值。被 `taskkill` 终止时拿到的是终止进程的退出码（常见为 `1` 或具体 NTSTATUS），按进程是否被外部终止来判断即可。

| 退出码 | 含义 | 常见原因 |
|-------|------|---------|
| 0 | 正常退出 | 程序执行完毕 |
| 1 | 一般错误 | ImportError、启动参数错误 |
| 3221225781 (0xC0000135) | STATUS_DLL_NOT_FOUND | DLL 缺失 |
| 3221225794 (0xC0000005) | STATUS_ACCESS_VIOLATION | 内存访问冲突（C 扩展崩溃） |

---

## 在 Agent / 编排环境下运行打包构建

> AI 代跑构建时，若把构建进程挂到「任务计划程序（schtasks）/ 会被回收进程树的调度方式」下，计划程序在任务「完成后」会回收其进程树，**把仍在跑的 PyInstaller 一并杀死**——表现为日志卡在 `Performing binary vs. data reclassification`、任务 `LastTaskResult` 为 `4294770688`（异常终止）、进程数归零但 `dist/` 下未产出 EXE。

**正确做法（前台运行 + 日志轮询）**：

1. **禁止**通过会被回收进程树的调度方式（schtasks 等）运行 `build_windows_exe.ps1` / `build_windows_exe.sh`。
2. **前台**执行构建脚本，输出重定向到日志（`build_windows_exe.ps1` 已内置写入 `build_pyinstaller.log`）：
   ```powershell
   & ".\scripts\build_windows_exe.ps1" 2>&1 | Tee-Object -FilePath build_run.log -Append
   ```
3. **轮询日志** 判断完成，而非依赖外层任务状态：
   - 完成判据 = 日志出现 `Building EXE ... completed successfully` **且** `dist/<ExeName>.exe` 存在；
   - 失败判据 = 日志出现 `PyInstaller failed` / `PermissionError` / `WinError` / `Traceback`。
4. **耗时基线**：实际观测一个中等规模桌面应用（≈50MB 精简核心）单次 `--onefile` 构建通常 **2–4 分钟**（与机器性能相关）。既不要假设「必须 < 1 分钟」，也不要误以为需 15+ 分钟——后者往往意味着构建进程被中途杀死，应先排查上述调度问题。
