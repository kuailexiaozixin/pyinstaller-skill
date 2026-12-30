# 自建 hook 库（custom-hooks/）

本目录（`custom-hooks/`）是 pyinstaller 技能自带且自维护的 hook 沉淀库，随技能分发、随仓库更新，供技能开发者与使用者跨项目积累特定库的依赖收集知识。工作流在每次构建时把本目录作为 `--additional-hooks-dir`（或 spec 的 `hookspath`）接入，因此落在其中的 hook 会被后续构建自动发现并调用，无需在每个项目重复声明。

目录结构遵循 PyInstaller 官方加载约定：根目录放 `hook-{完整导入名}.py`（大小写与点号须与真实导入名完全一致，如 `hook-PyQt5.QtCore.py`），标准分析期 hook 在此按 `hook-*.py` 惰性发现；可选的 `rthooks.dat` 也放根目录，其值是 `rthooks/` 下的裸文件名列表，运行时脚本放 `rthooks/pyi_rth_<名称>.py`；`pre_find_module_path/` 与 `pre_safe_import_module/` 两类特殊型 hook 放同名固定子目录，目录名不可改。自建 hook 的优先级高于内置、contrib 与包自带 hook，新增或覆盖既有 hook 前须先确认目标库确无官方或 contrib 现成实现，避免用本地覆盖掩盖上游更新。

沉淀判据是「与特定库绑定、跨项目复用、经实测确认」的确定性知识：字符串或插件式动态导入引出的隐藏子模块、包内数据文件与动态库、按版本或配置条件决定收集内容的逻辑、启动前必须设定的运行时环境，以及确有必要的排除或覆盖规则。一次性项目资源路径、单次隐藏导入或排除、产物布局/图标/版本资源/签名/安装器、最小依赖闭包与 stub 替换、运行时业务逻辑，以及上游已提供且正常工作的 hook 都不写入本目录。每个 hook 文件头注明目标库与核验依据，不写本机私有绝对路径或易变版本号，依赖升级后按自检链复核。

## 当前已沉淀的 hook

| hook | 目标库 | 作用 | 核验依据（不写死版本，按目标安装实际核对） |
| --- | --- | --- | --- |
| `hook-fasthtml.py` | fasthtml | 收全部运行时数据文件、只剔构建期 `.pyi` 类型存根 | fasthtml 三层 hook 皆空（内置/contrib/包内均无）；`fasthtml/js.py` 的 `KatexMarkdownJS()` 运行时读 `Path(__file__).parent/'katex.js'`，裸冻结构建该文件缺失、启动即 `FileNotFoundError`；挂本 hook 后 `_internal/fasthtml/` 出现 `katex.js`、冒烟读到文件成功。其余非 `.py` 文件是构建期存根、运行期不用，故剔除。 |
| `hook-playwright.py` | playwright | 收 node driver（`driver/node.exe` + `driver/package/*.js`） | playwright 运行时经 `playwright/_impl/_driver.py` 的 `compute_driver_executable()` 以包内 `driver/` 定位 node，非 `.py` 载荷裸冻结会丢、`launch()` 报 `Cannot launch Node.js executable at ...`。新版 playwright 已自带 `playwright/_impl/__pyinstaller/` 包内 hook（经 `[pyinstaller40] hook-dirs` entry-point 自动发现），本 hook 对新版是幂等 backstop（TOC 去重、不翻倍）；旧版无包内 hook 时靠它补上。挂法 `--additional-hooks-dir <技能根>/custom-hooks`。 |

**使用**：构建时把 `<技能根>/custom-hooks` 作为 `--additional-hooks-dir`（spec 用 `hookspath`）接入即自动发现。挂上前先确认目标库的包内 `__pyinstaller/` 与 contrib 是否已覆盖——已覆盖且正常时本库对应 hook 是冗余但无害的 backstop，不覆盖时它正是兜底。浏览器二进制（Playwright 的 `chromium`/`chromium_headless_shell`）不在 pip 包内、属用户缓存目录，**不是** hook 能解决的，走 `playwright install` 或 `PLAYWRIGHT_BROWSERS_PATH`（部署期）。
