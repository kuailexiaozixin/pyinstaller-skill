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
