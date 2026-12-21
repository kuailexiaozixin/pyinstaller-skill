# 用 Inno Setup 制作安装包


输入是 `--onedir` 产出的散文件夹 `dist/`，输出是一个可双击安装的 `.exe`。**安装位置由用户自定义**：默认落在用户可写目录，向导中可改到任意位置；用户若改到只读目录（如 Program Files），冻结态数据目录须改用 `%APPDATA%`（见 [运行时路径](06-runtime-paths.md)）。

按下面顺序推进：

## 1. 安装 Inno Setup（winget）

官方下载页给出 winget 命令，它绑定官方 Release 的 URL 与 SHA-256，是最不容易拿错版本的途径。先核对再装：

```powershell
winget search --id JRSoftware.InnoSetup.7 -e -s winget   # 7.x（推荐）；6.x 的 id 是 JRSoftware.InnoSetup
winget show   --id JRSoftware.InnoSetup.7 -e -s winget   # 看版本、安装器、元数据
```

标识要记牢：**7.x = `JRSoftware.InnoSetup.7`，6.x = `JRSoftware.InnoSetup`**；7 与 6 的指令集不同（7 新增 `ArchiveExtraction`、`[ISSigKeys]` 等），别拿 6 的手册写 7 的脚本。

安装二选一：**交互式**（官方默认，能看到安装向导）用 `-i`；**无人值守**（脚本化/批量部署）用 `--silent` 并接受两类协议：

```powershell
# 交互式（个人机）
winget install --id JRSoftware.InnoSetup.7 -e -s winget -i

# 无人值守 + 用户级安装（无需管理员）
winget install --id JRSoftware.InnoSetup.7 -e -s winget `
  --silent --accept-package-agreements --accept-source-agreements --scope user
```

`-i`（交互）与 `--silent`（静默）互斥，只能给一个。其他常用开关：`--version` 指定版本、`--scope machine` 机器级（需管理员）、`--custom '/LOG="路径"'` 追加安装器日志、`-o "路径"` 记 winget 客户端日志。要只下载安装包不安装（离线机器）用 `winget download --id JRSoftware.InnoSetup.7 -e -s winget -d <目录>`。

## 2. 定位 ISCC.exe（编译器）

winget 安装**不把 Inno Setup 加入 PATH**，命令行编译要写全路径。先查出安装目录 `{app}`：

```powershell
winget list --id JRSoftware.InnoSetup.7 -e
# 或从卸载登记取 InstallLocation / DisplayIcon（给出真实 {app}）
Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
                 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*' `
  -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like 'Inno Setup*' } |
  Select-Object DisplayName, InstallLocation, DisplayIcon
```

`ISCC.exe` 查找顺序：`{app}\ISCC.exe`（最可靠）→ PATH → Program Files / Program Files (x86) → LOCALAPPDATA 下的 Inno Setup 目录。

装完附带两类权威参考，写复杂 `.iss` 时按需查：`{app}\ISetup.chm`（完整手册，含 `[Setup]`/`[Files]` 各段、ISPP、Pascal Script，可离线全文搜索）；`{app}\Examples\`（官方示例脚本，从最简单的骨架到多架构、下载、签名、ISPP 条件编译都有，照着改最稳）。`whatsnew.htm` 可查"某指令从哪个版本开始支持"。

## 3. 确认参数（禁止臆造默认值）

生成 `.iss` 前逐一向用户确认：软件名称、版本号（SemVer）、发布者/公司名、主程序 EXE 名、源目录（`dist/` 绝对路径）、输出目录、图标（.ico，可选）、官网（可选）。缺项留空并注明。安装位置不写死——由向导让用户自选。

## 4. 写 .iss 脚本（关键段）

```iss
[Setup]
AppId={{GENERATE_RANDOM_GUID}}   ; Tools > Generate GUID 生成唯一值
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\{#MyAppName}   ; 默认用户可写目录；向导中可改到任意位置
PrivilegesRequired=lowest        ; 普通用户安装最低权限；需系统级才 admin
Compression=lzma2/ultra64
SolidCompression=yes
; 仅 64 位构建才设：ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Files]
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; ⚠️ {app}\* 会把安装目录内【一切】删掉——若应用把可写数据（DB/日志/下载）
; 放 EXE 同级（本技能 06 节默认策略），卸载即连用户数据一起删。
; 数据应放 %APPDATA%/{App}（见 06 节），或在此排除保留目录：
; Type: files; Name: "{app}\userdata\*"   配合 [UninstallDelete] 的排除写法
[UninstallDelete]
Type: filesandordirs; Name: "{app}\*"   ; 干净卸载（安装创建的依赖一并清除）

; 有常驻子进程（网关/守护进程）的应用：卸载前先停，否则运行中文件被锁、
; 卸载器报「删除失败」并把残留留在 {app}。标准做法是用 [Code] 的
; UninstallPrepareFileClose 钩子——Inno 在删除每个文件【之前】都会调它。
;
; ⚠️ 该钩子按文件逐个触发，停进程+等待必须只做一次：用模块级标志位守卫，
; 否则 Sleep 会随文件数线性重复（上千文件的包会卡死卸载）。
; ⚠️ 下方是 Inno 7 的三参签名；Inno 6 用两参（去掉 UsesAlwaysInstallElevated）。
[Code]
var
  AppStoppedOnce: Boolean;
procedure UninstallPrepareFileClose(FileName: String;
  var CanSkipIfFileNotFound: Boolean;
  var UsesAlwaysInstallElevated: Boolean);
var
  ResultCode: Integer;
begin
  if AppStoppedOnce then
    Exit;
  // 按项目实际替换 MyApp.exe（及子进程名）：停业务进程并等它退出
  Exec('taskkill', '/F /IM MyApp.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(1500);
  AppStoppedOnce := True;
end;

[Icons]
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"

[Run]
Filename: "{app}\{#MyAppExeName}"; Flags: nowait postinstall skipifsilent
```

- `AppId` GUID 必须唯一（Tools → Generate GUID），否则被当成同一应用覆盖安装；
- `DefaultDirName` 默认 `{localappdata}`（用户可写、免管理员），**不默认 Program Files**，向导保留"选择安装位置"页；
- **架构一致**：32 位 Python → 捆 `vc_redist.x86.exe`，64 位 → `vc_redist.x64.exe`，混配让纯净系统打不开；
- **版本一致**：`AppVersion` 与 `version_info.txt`、`build_info.json`、程序 `__version__` 一致（见 [版本信息与图标](05-version-metadata-icons.md)）；
- 复杂需求（多语言/组件/下载依赖/签名校验/ISPP 条件编译）直接参照 `{app}\Examples\` 的对应脚本。

## 5. 编译安装包

GUI：`Inno Setup Compiler` 打开 `.iss` → `Compile`。命令行（ISCC.exe 写全路径）：

```powershell
& "{app}\ISCC.exe" -qp installer.iss       # Inno Setup 7（GNU 风格参数）
& "{app}\ISCC.exe" /Qp installer.iss       # Inno Setup 6（老式 / 参数）
```

**参数随版本变，别混用**（实测）：7.x 用 `--quiet-progress`/`-qp`、`--output-dir=<路径>`/`-o<路径>`、`--output-filename`/`-f`；6.x 用 `/Qp`、`/O<路径>`。把 6 的 `/Qp` 传给 7 会报 `You may not specify more than one script filename`（被当成脚本名）。输出目录/文件名建议直接写在 `.iss` 的 `OutputDir`/`OutputBaseFilename`，命令行只留 `-qp installer.iss` 最稳。退出码 `0` 成功、`1` 初始化失败、`4` 安装过程致命错误、`7/8` 前置判定无法继续——非 0 先看编译输出，装到目标机失败再看安装器日志（安装命令加 `/LOG="路径"`）。

## 6. 校验安装包（含"安装器自身"冒烟）

- EXE 的 MZ 头（前两字节 `MZ`）+ 文件大小阈值，排除"生成失败但留空壳"；
- **安装器自身也必须冒烟——静默安装 exit 0 **不等于**装好了**（依赖树没装全、入口 shim 没生成都会 exit 0 却跑不起来）。四条阻断项见 [冒烟测试](08-smoke-test.md) 末节：① 用装出来的解释器 `import` 应用主包 + `importlib.metadata.version()`；② 产物形态自检（该在的在、不该在的不在，如"只有 WebUI"时 TUI 目录必须不存在）；③ 无参数/双击等价启动，验**业务主端口** 200（内部健康端点不能替代）；④ 静默卸载后目录与注册表都空、守护子进程已被正确停掉。
- 一定要在**目标系统**上验，不是构建机代测。

## 7. 误报与签名

打包已加 `--noupx`；仍误报时用 `signtool` 对安装包与 EXE 做代码签名（含时间戳，EV 证书可立即建立信任），详见 [故障排除](07-troubleshooting.md)。

## 7.5 进阶：生产级 .iss 的三个实战机制（StellarHub 源码级）

基础 `.iss`（上面 §4 模板）够用于首次安装；当应用要**自己更新自己**、要**便携版**、要**随包补 WebView2 运行时**时，需要下面三套机制。均取自 `pywebview/examples/StellarHub/packaging/StellarHub.iss`（源码级，可照搬思路）。

**① 应用自更新协议**：更新器不是自己覆盖文件，而是让安装包在静默模式下跑一遍。应用更新器下载新安装包后，以 `/SILENT /SELFUPDATE=<state.json路径>` 启动它；iss 的 `[Code]` 用 `ExpandConstant('{param:SELFUPDATE|}')` 读该参数（`KeepProgressInView`，`:381` 用 `SetWindowPos` 把进度窗置顶但不抢焦点——静默更新没有前台权限）。结束时 `WriteSelfUpdateState`（`:848`）向 state.json 写 `done`/`failed`；`CurStepChanged`（`:857`）在 `ssInstall` 阶段用 `--warm` 预跑一次新 EXE（`[Run]` 里 `Check: IsSelfUpdate`，`:752`），因为新版本首次启动要扫全部 DLL（StellarHub 实测 15–20 秒），预热后 `ReopenAfterUpdate`（`:760`）再 `nowait` 重开应用。**纪律**：`[Run]` 的预热用 `runhidden waituntilterminated`，重开用 `nowait runasoriginaluser`；两条都带 `Check` 条件避免普通安装误触发。

**② 便携版标记**：安装包与便携版共用同一份 PyInstaller 产物，区别是一个 marker 文件。`make_portable.py`（`packaging/`，`MARKER` 常量 `:14`）把 `build\dist\StellarHub` 连同 `StellarHub.portable` 标记一起打进 zip（所有内容放在 `StellarHub\` 文件夹下，解压即用）；应用侧读到该标记就把数据目录切到 EXE 旁的 `Data\`（对应 [路径与数据目录](06-runtime-paths.md) 的"EXE 同级为主"约定），删掉标记即变回安装版行为。**纪律**：便携版要带 `LICENSE.txt` 和 `.sha256`；zip 内路径统一用 `/`（`os.path.relpath(...).replace(os.sep, '/')`）。

**③ 便携版 .NET 加载失败的修复**：zip 用资源管理器解压后所有文件带"来自互联网"标记，.NET Framework 拒绝加载 `Python.Runtime.dll`（报 `Failed to resolve Python.Runtime.Loader.Initialize`）。解法是随 EXE 放一个 `StellarHub.exe.config`（PyInstaller 的 `EXE` 不生成它，由 build.ps1 在 PyInstaller 后 `Copy-Item` 过去），内容仅 `<configuration><runtime><loadFromRemoteSources enabled="true"/></runtime></configuration>`——这是微软 documented switch（`loadfromremotesources` 元素）。**适用面**：任何用 pythonnet/CLR 且要发便携版的应用都需要它，纯 CPython 应用不需要。

> 另有两个容易被忽略但值得照搬的细节：`StellarHub.manifest` 声明 `asInvoker`（普通用户启动、管理员是应用内选项）、Win7–11 `supportedOS`（避免兼容垫片）、`dpiAware=true`（与 pywebview 运行时 SetProcessDPIAware 一致）、`longPathAware=true`（清理器要遍历深目录）；`[Files]` 里 WebView2 引导程序用 `Source: "https://go.microsoft.com/fwlink/p/?LinkId=2124703"; ... Flags: external download ...; Check: NeedsWebView2` 从微软官网现拉、仅当系统缺运行时——与 [PyInstaller 集成](../../pywebview/references/07-pyinstaller-intergration.md) 的"WebVIEW2_RUNTIME_PATH 随包分发"是两条路线（随包适合离线，官网现拉省体积），按目标机联网情况选。

**WebView2 运行时三路线取舍**（装包阶段决策，体积/版本以 [WebView2 官方分发文档](../../pywebview/docs/Microsoft%20Edge%20WebView2%20Runtime/concepts/distribution.md) 发布页为准，不在本文写死）：

| 路线 | 做法 | 安装包体积 | 适用 |
|---|---|---|---|
| Evergreen（系统已装） | 不随包、运行时靠目标机系统 WebView2 | 最小 | 联网成熟系统、追求最小下载 |
| 官网现拉（fwlink） | `[Files]` 加 `external download`，仅 `NeedsWebView2` 时拉 | 小（不含运行时） | 允许联网、要覆盖缺运行时的机器 |
| Fixed Version（随包） | 下载官方 Fixed 运行时随包分发 | 最大（含运行时） | 离线/受控环境、版本钉死 |

选路反向约束：目标机离线 → 必须随包（Fixed）；要最小下载且允许联网 → 官网现拉。三路线的具体体积数字、下载 URL、许可条款一律查官方发布页，不抄进本文。

## 8. 升级 / 卸载 / 排错

```powershell
winget upgrade   --id JRSoftware.InnoSetup.7 -e        # 升级（CHM 与 Examples 随之更新）
winget uninstall --id JRSoftware.InnoSetup.7 -e        # 卸载（调用官方卸载器）
```

- **版本对应**：7.x 与 6.x 在安装根目录、上游仓库中同名（`whatsnew.htm` 修订历史；帮助源 `ISHelp/`），7.x 安装版另带 `ISetup-dark.chm`（7.1.1 实测）；
- **装哪了**：`winget list` + 卸载登记的 `InstallLocation` 最准，7.x 默认目录由官方脚本决定（`{autopf}` 随安装模式变化），别凭猜；
- **首次使用卡在协议**：加 `--accept-source-agreements`（源协议）与 `--accept-package-agreements`（包许可），完全非交互再加 `--silent`；
- **CHM 打开空白**：文件带网络标记，PowerShell `Unblock-File "{app}\ISetup.chm"` 解除锁定；
- **卸载想保留文档**：先把 `{app}` 整个目录复制到别处再卸载；
- **scope 冲突**：两种 scope 共用同一 ProductCode，只保留一种，用 `--scope user/machine` 分列后卸载多余的那份。
