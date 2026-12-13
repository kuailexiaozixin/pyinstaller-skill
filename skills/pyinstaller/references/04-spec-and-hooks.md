# spec、Hook 与依赖收集加固


---

# 构建加固（高级陷阱与实战经验）

> 适用范围：均为**依赖/环境相关**的进阶坑。日常「最小 venv + Web 框架/桌面壳/uvicorn」栈较少触发，但一旦遇到会导致构建直接失败，故收录为加固知识。
> 诚实边界：条目 1（stdhook 覆盖法）、条目 2（裁剪优于全量收集）为通用模式，需在受限 CI / 含不稳定 stdhook 的第三方包环境下实测；**条目 3（`.spec` 时 CLI flag 非法）已于 2026-07-30 本机 PyInstaller 6.21.0 实跑验证**，且与官方文档一致：当构建命令传入 `.spec` 文件时，PyInstaller 自 5.0 起拒绝一切 makespec 选项（`--onefile`/`--windowed`/`--console`/`--hidden-import`/`--collect-submodules`/`--add-data`/`--noupx` 等），只允许进程级选项（见官方 [Spec Files](https://pyinstaller.org/en/stable/spec-files.html)）。

---

## 1. 不稳定 stdhook 覆盖法（避开 Windows 隔离子进程崩溃）

某些标准 hook（`_pyinstaller_hooks_contrib` 中的 `hook-markdown.py` 等）会在**隔离子进程**里跑 `collect_submodules(...)`，在 Windows 上**间歇性崩溃**（`SubprocessDiedError: Child process died calling _is_package()`），直接中止整个构建。被影响的包通常不能排除（是真实依赖）。

**解法**：在 `hookspath=['pyinstaller_hooks']` 指向的目录里放**同名** `hook-<pkg>.py` 覆盖 stdhook，改为在**主进程**里 import 该包后直接遍历文件系统收集子模块：

```python
# pyinstaller_hooks/hook-markdown.py
import os, markdown
hiddenimports = ["markdown"]
base = os.path.dirname(markdown.__file__)
for root, _d, files in os.walk(base):
    rel = os.path.relpath(root, base)
    for f in files:
        if not f.endswith(".py"):
            continue
        if f == "__init__.py":
            mod = "markdown" if rel == "." else "markdown." + rel.replace(os.sep, ".")
        else:
            dotted = f[:-3] if rel == "." else rel + os.sep + f[:-3]
            mod = "markdown." + dotted.replace(os.sep, ".")
        hiddenimports.append(mod)
```

此法稳定且产出完整子模块列表，避免隔离子进程崩溃。

---

## 2. 裁剪优于全量收集（体积与速度）

对含大量子模块的大包（如 `*_cli`、`*_agent`），**不要用 `collect_submodules("big_pkg")`**——它会递归强导所有 submodule（含用不到的 provider SDK / TUI），既膨胀体积又可能触发沙箱资源上限被杀死。

**做法**：从入口追踪 + 仅加真正用到的 `hiddenimports` + `excludes` 掉 TUI 与未用 provider。对纯 Python 小包（如 `fasthtml`）则 `collect_submodules` 成本低且安全——本技能构建命令中的 `--collect-submodules fasthtml` 即此理。

| 包类型 | 推荐方式 |
|--------|----------|
| 小、纯 Python（fasthtml） | `--collect-submodules fasthtml`（安全、低成本） |
| 大、含大量可选 provider（*_cli/*_agent） | 手动列 `hiddenimports` + `excludes` 未用部分，**禁止** blanket collect |

---

## 3. 传入 `.spec` 时绝大多数 CLI flag 非法（PyInstaller 6.21.0 实测）

当构建命令传入一个 `.spec` 文件路径时，PyInstaller 把所有「会写进 spec **内容**」的 CLI 参数当作非法并**直接报错**（不是静默忽略）：

    ERROR: option(s) not allowed:
      --onedir/--onefile
    makespec options not valid when a .spec file is given

**本机实测（2026-07-30，PyInstaller 6.21.0）被拒清单**：

| 传入的 CLI flag | 结果 |
|----------------|------|
| `--onefile`(`-F`)/`--onedir`(`-D`) | ❌ 报错 `makespec options not valid` |
| `--windowed`(`-w`)/`--console`(`-c`) | ❌ 报错 |
| `--specpath` | ❌ 报错 |
| `--add-data`/`--add-binary` | ❌ 报错 |
| `--hidden-import`(`--hiddenimport`) | ❌ 报错 |
| `--collect-submodules`/`--collect-data`/`--collect-all` | ❌ 报错 |
| `--noupx`（禁用 UPX 的开关） | ❌ 报错（UPX 属 EXE 内容） |

> ⚠️ **重要纠正（推翻上游「可在 CLI 用」的说法）**：上游 python-pyinstaller-build 原表述「`--collect-submodules` / `--hidden-import` 等**可以**在 CLI 用、只是无需重复」**不成立**——这两个同样是 makespec 选项，传 `.spec` 时一并被拒。所有收集指令必须写进 `.spec` 的 `hiddenimports` / `Analysis(collect_submodules=[...], collect_data=[...])`，不能靠 CLI 补。

**关于 `--upx`**：它**不是合法 CLI flag**（会报 `error: ambiguous option: --upx could match --upx-exclude, --upx-dir`）。禁用 UPX 在 CLI 用 `--noupx`，在 `.spec` 内用 `EXE(..., upx=False)`；`--upx-dir` / `--upx-exclude` 是合法 CLI flag（可与 `.spec` 同用，属进程级）。

**可与 `.spec` 同用的合法 CLI flag（官方文档确认）**：`--noconfirm`、`--clean`、`--workpath`、`--distpath`、`--log-level`、`--upx-dir`、`--upx-exclude`。

**正确做法**：用 `.spec` 驱动构建时，命令行只保留上面这些进程级选项和 `<spec文件>`；`onefile` / `console` / `upx` / `hidden-import` / `collect-submodules` 全部写进 spec。单文件（onefile）与目录（onedir）的 spec 骨架不同——**带 `COLLECT` 的是 onedir（本技能默认）**，没有 `COLLECT` 的是 onefile（用户明确要单文件时用）：

```python
# xxx.spec —— onedir（本技能默认）
a = Analysis(['src/main.py'],
             hiddenimports=['<按需的模块>'],
             collect_submodules=['<按需的包>'])
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name='MyApp', console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name='MyApp')   # onedir 有 COLLECT
```

```python
# xxx.spec —— onefile（用户明确要单文件时；无 COLLECT，EXE 直接吃全部产物）
a = Analysis(['src/main.py'], hiddenimports=['<按需的模块>'])
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas,
          name='MyApp', console=True, upx=False)
```

> 本技能默认走 CLI 直调（`scripts/build_windows_exe.py` / `.ps1`，不传 `.spec`）；本条仅在切换到 spec 文件驱动构建时适用。裸 `.spec` 构建在 PyInstaller 6.21.0 已实测可正常产出 EXE。

---

## excludes 配置详解（Analysis 排除策略）

### 核心原则：不要排除 pip 和 wheel

在 `Analysis` 的 `excludes` 列表中：

```python
a = Analysis(
    ['src/main.py'],
    excludes=[
        # 仅在确认运行时代码（含依赖）不引用时才排除，见下方清单
        'unittest',
        'test',
        'pydoc',
    ],
    # 其余参数（hiddenimports / collect_* / datas 等）按项目需要补充
)
```

**`pip`、`wheel`、`setuptools` 绝对不能排除**，原因：

| 排除的包 | 后果 |
|---------|------|
| `pip` | `setuptools` 钩子冲突，某些包的元数据读取失败 |
| `wheel` | 同上，间接依赖 `setuptools` 的包会报 `PackageNotFoundError` |
| `setuptools` | 大量第三方包（含 pkg_resources）无法工作 |

不要把 `inspect`、`email`、`http.server` 放入排除清单：FastHTML/uvicorn/pydantic 等运行时代码会导入它们，排除后构建看似成功、应用启动即崩溃。`tkinter` 只在确认项目与依赖都不引用时排除。

### 命令行 --exclude-module 写法

```powershell
python -m PyInstaller --onedir --noupx --console `
  --exclude-module unittest `
  --exclude-module pydoc `
  main.py
```

### 可安全排除的模块清单（需逐项验证）

| 模块 | 大小节省 | 前提 |
|------|---------|------|
| `unittest` | ~1.5 MB | 生产应用不导入测试框架；部分库在顶层 `import unittest` 时排除无效（依赖图会拉回） |
| `test` | ~5 MB | 标准库测试套件未被引用时 |
| `pydoc` | ~0.5 MB | 文档生成未被引用时 |
| `tkinter` | ~3 MB | 纯 Web/pywebview 应用且依赖未间接引用时 |

---

---

## `--exclude-module` 的有效性边界

`--exclude-module` 并非万能瘦身工具，受依赖图约束：**仅当被排除模块不被任何已打包模块间接引用时才有效**。若 A（已打包）`import B`，即使 `--exclude-module B` 仍会被强制收集。有效排除示例：`unittest`/`pydoc`/`test`（标准库测试工具，几乎无运行时引用）；`tkinter` 若被 GUI 库间接引用则静默无效。验证：对比加/不加的体积，不变即无效。**体积优化顺序**：① 最小 venv（最有效）→ ② 仅排除确认无间接依赖者 → ③ `--noupx` → ④ 裁剪 collect 范围。切勿依赖 exclude 做主要优化。

## CDN 资源与打包

PyInstaller 只收集本地模块/静态文件/二进制；HTML 里 `https://cdn...` 不会被打进 EXE，但 WebView 运行时会联网加载——**联网环境下 CDN 可直接用、不必本地化**。唯一规则：**运行时必须从本地读取的静态文件（离线字体、本地 JS/CSS、图片）必须用 `--add-data` 显式收进产物**，并用冻结路径规则定位（见 `06-runtime-paths`）；只存在远程 URL、未落本地的资源无法收集。
