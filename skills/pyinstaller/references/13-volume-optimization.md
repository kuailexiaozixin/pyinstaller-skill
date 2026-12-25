# 体积解剖与最小化

## 先解剖，再谈优化（比任何姿势都优先）

`du` 一眼定位，把 100% 的优化精力花在正确的桶里：

```bash
du -s dist/<App>/_internal/* | sort -rn | head -15     # 依赖树大头
du -s dist/<App>/_internal/<pkg>/* | sort -rn | head -8 # 自方包内部
du -s <App>.exe                                          # EXE 本体
```

把体积分成三类，只有第三类可动：

| 类别 | 判据 | 处置 |
|---|---|---|
| **运行时必需**（解释器运行库、框架、C/Rust 扩展） | 缺了启动即崩 | **不优化**，写进交付说明 |
| **原生二进制**（PIL/cryptography/primp/pydantic_core 等） | 已编译产物，任何姿势都不缩 | **不优化**，写进交付说明 |
| **可裁模块**（未启用的渠道/插件、tests、docs、可选前端） | 入口根本不到 | **只裁这一类**：改用最小依赖集、`--exclude-module`、裁剪 collect |

## 安装包体积 ≠ 安装后体积

- **安装包体积**由安装器压缩档决定：`lzma2/ultra64` + `SolidCompression=yes` 是 Inno 侧压缩率最优组合（见 09）。这是**减少下载量**的胜负手，与冻结产物体积正交。
- **安装后体积**由 frozen bundle 决定。压缩参数动不了它。
- 两者都要对用户说清楚：别拿"安装包 64MB"解释成"装完 64MB"。

## 优化顺序（重排版）

1. **最小 venv**——只装运行时依赖，不混 pytest/开发工具（最有效，见 `01-environment.md`）；
2. **裁功能模块**——从入口追踪；`--exclude-module` 仅对"确认无间接引用"的模块有效（依赖图会把它拉回来）。验证：对比加/不加的体积，不变即无效；
3. **裁剪 collect 范围**——大包不 blanket `collect_submodules`，按需枚举（见 04 §2）；
4. **安装器压缩**——`lzma2/ultra64` + solid，只为砍下载量；
5. **仍不满意才换技术路线**——按替代工具自身文档另行评估（见 `02-mode-selection.md`）。

**明确不属于体积优化的项**：`--noupx`（它禁用的是 UPX 压缩，实为**反向**影响体积，目的仅是消误报——见 02）；onefile↔onedir 互切（onefile 只是把同样的字节塞进自解压壳）。

### 启动速度优先于体积：生产应用为何主动放弃 UPX 与 onefile（StellarHub 实测）

体积不是唯一目标——对已安装的桌面应用，**首次启动速度**往往更重要。StellarHub.spec 头部注释把取舍讲得很清楚（`examples/StellarHub/packaging/StellarHub.spec`）：

- **onedir 而非 onefile**：onefile 每次启动把整个运行时解压到 `%TEMP%`；onedir 直接从 Program Files 起，省掉每次解压。
- **不用 UPX**：压缩 DLL 每次启动要在内存解压；且加壳程序是杀软误报经典触发器（Defender 还会扫更久）。这与"UPX 减体积"的直觉相反——**减了下载体积，却牺牲了每次启动和误报率**。
- **精准 excludes 而非大包**：Pillow 的 AVIF 编解码器约 7.9 MB（`PIL._avif`/`PIL.AvifImagePlugin`），图标只用 PNG/ICO/WebP 时直接排除；Pygments 的图片 formatter 会连带拉进全部 PIL 插件，只排 `pygments.formatters.img` 即可。**纪律**：exclude 要精确到触发链上的那个模块，别一刀切排掉业务可能用的整个库。
- **预热对抗首次扫描**：即便 onedir，新版本首次启动仍要被 Defender 扫全部 DLL（StellarHub 实测 15–20 秒只显示启动画面）。解法不是压缩，而是安装/更新后用 `--warm` 参数静默预跑一次 EXE（把 DLL 加载进系统缓存），第二次启动只需零头；由 Inno 的 `[Run]` `Check: IsSelfUpdate` 触发，见 [Inno Setup 安装包](09-installer-innosetup.md) 的「自更新协议」节。

**判据**：交付已安装的应用时，先问"启动速度 vs 下载体积谁优先"——选启动速度就 onedir + 无 UPX + 精准 excludes + 预热；只在"下载量敏感且可接受每次解压"时才考虑 onefile/UPX。二者是反向权衡，别同时追求。

## 依赖去重与重复栈体检（先定性再动手）

体积变大的常见诱因不是"多装一个包"，而是**新增依赖拉进重复的功能栈或传递依赖膨胀**。动手裁之前先做体检，判断是真重复还是必要成本——误判成"重复栈"去裁必要依赖，比体积大更糟。

**体检步骤（改前必做，改后复核）**：

1. **分离体积来源**：对比"加依赖前"与"加依赖后"的 `Successfully installed` 清单，逐包查 wheel 大小（`pip index versions` 或 PyPI JSON），把大头文件（原生扩展、SDK、含数据文件的包）与传递依赖分开记账；
2. **检查同名不同栈**：`pip list | grep -iE '<功能名>'` 看是否存在功能相同、包名不同的两套（如 `httpx`/`httpx2`、`grpcio`/`grpcio-tools`）。**先查主程序源码实际 import 哪个**，再判断共存是否上游有意设计——很多项目的双栈是刻意隔离（一套给核心、一套给某 provider），不是可裁的重复；
3. **检查版本降级**：新增依赖若收紧版本区间，pip 会把已装包降级（如某 SDK 设了版本上限，把核心依赖降到更低版本）。用 `pip check` 验证求解后无冲突；只要降级版本仍同时满足各方约束，就是**正常求解、非缺陷**，不要为它改代码；
4. **检查传递依赖膨胀**：`pip show <新包>` 的 `Requires` 递归展开，看是否拉入整个新栈（APScheduler→tzlocal→tzdata、telegram→tornado/httpx 等）。这部分是**功能的必要成本**，除非砍功能否则不可省。

**判据**：
- **真重复**（可裁）：主程序只 import 其中一套，另一套无人引用 → 在 spec 用 `--exclude-module` 排除，并验证体积确实下降、功能不回归；
- **有意共存**（不可裁）：源码明确分别 import 两套 → 写进交付说明，接受体积；
- **版本降级**（通常无害）：`pip check` 通过即放过，只在功能实测异常时才 pin 版本。

> 实测教训：曾把"核心 httpx + 新增 SDK 拉入的 httpx 约束"误判为"重复 HTTP 栈"，实际查源码发现核心本就用标准 `httpx`、另一套是上游刻意隔离的 `httpx2`，降级只是满足新 SDK 的正常求解。**先查源码 import 与 `pip check`，再下结论**，别凭包名像不像就裁。

## 宿主型应用：解剖须分离冻结产物与运行时数据目录

> **适用场景**：EXE 内嵌浏览器引擎（WebView2 / CEF / Electron 同理）或运行时自建数据目录的应用。这是上面三桶分类之外的第四个桶。

宿主型应用首次运行后会在 EXE 同级（或 UDF 指定位置）生成**运行时数据目录**（WebView2 的 `EBWebView/`：缓存、GPU cache、扩展、LocalStorage），其体积随使用无限增长——冻结产物只有 25MB 量级时它可膨胀到同等量级。两条纪律：

1. **体积口径只对 frozen bundle 记账**：`du` 解剖前先确认扫的是 `dist/<App>/`（构建产物），不含运行时生成目录；把运行时数据目录算进"安装后体积"是对用户说谎——那是使用痕迹不是交付成本。交付文档里两者分列：EXE 体积 + "运行时数据随使用增长（位置、如何清理）"。
2. **运行时数据目录是冻结产物的可写挂载点，不是优化对象**：任何"清理 EBWebView 瘦身"的做法都会破坏用户会话（缓存/登录态/扩展），排除在体积优化之外；只优化 frozen bundle 侧（excludes / 裁 collect）。运行时数据目录的位置选择（可写权限、多实例共享）见 06-runtime-paths.md 与被嵌引擎自身的文档。
