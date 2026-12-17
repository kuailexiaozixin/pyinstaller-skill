# 自派生/长驻网关型应用的冻结配方

> 适用对象：**应用自己不只是一个进程**——运行时会 `subprocess` 派生子进程（网关、守护 worker、CLI 服务），子进程用
> `[sys.executable, "-m", "pkg", ...]` 自引用形态启动；或**通道/插件按字符串名动态发现**（
> `importlib.import_module` / `importlib.resources.files(...).is_file()`）。
> 典型：「WebUI 启动器 + detached gateway 子进程 + 插件/通道按名发现」的自托管应用。
> 单进程 Flask 式应用不需要本节，01–10 节主线即可；本节补上那类应用 0 字覆盖的缺口。


---

## 1. 先做两个判定（决定配方走哪条）

| 判定 | 检查方法 | 后果 |
|---|---|---|
| 应用是否 spawn `[sys.executable, "-m", pkg]` 子进程 | 源码 grep `sys.executable` 与 `"-m"` 组合（如 `build_gateway_command`） | 是 → 必须写**入口翻译 shim**（§2），否则子进程起不来 |
| 应用是否用 `importlib.resources` 按落盘文件发现通道/插件 | grep `files(.*).is_file()`、`importlib.import_module(f"...{name}")` | 是 → `module_collection_mode` 用 `pyz+py`（§3） |

两个判定独立，可只中其一。

## 2. 入口翻译 shim（`-m pkg` 自引用派生）

**现象**：冻结后 `sys.executable` 是 `App.exe`（bootloader），子进程命令 `[App.exe, "-m", "pkg", "gateway", "--foreground"]`
里 `-m` 语义丢失，子进程直接失败或行为错乱；而父进程看着健康（它自己起来了），极易误判。

**配方**（入口 shim，以 `entry_app.py` 命名）：

```python
import sys

def main() -> None:
    if getattr(sys, "frozen", False):
        # detached 子进程形态：[App.exe, -m, pkg, gateway, --foreground, ...]
        if len(sys.argv) > 2 and sys.argv[1] == "-m" and sys.argv[2] == "pkg":
            sys.argv = [sys.argv[0]] + sys.argv[3:]     # 剥掉 -m pkg，退回普通子命令
        # 双击/快捷方式无参：等价 <app> webui --yes
        elif len(sys.argv) == 1:
            sys.argv += ["webui", "--yes"]
    from app_pkg.cli.entry import main as app_main
    app_main()
```

纪律：
- 翻译只在 `sys.frozen` 下做，源码模式行为不变；
- 子命令分发入口（`app_pkg.cli.entry.main`）要能被冻结态导入且**不依赖** `python` 解释器路径——若源码里还有 `sys.executable -I -c probe` 的自检（如 update/probe 子进程），要么一并翻译，要么在冻结态显式降级并在文档里写明「冻结版不支持 update」；
- 用 08 节的冒烟脚本验证**子进程**（业务健康端点），不要只验父进程——这正是「防假绿」要拦的场景。

## 3. 通道/插件发现需要落盘 .py：`module_collection_mode`

**现象**：通道/插件包判定依赖 `files("<pkg>.channels").joinpath(name, "manifest.py").is_file()`。
纯 PYZ 收集（默认）下 `.py` 全在归档里不落盘，`is_file()` 恒 False → 所有通道判定「不存在」→
网关起来了却报 `No channels enabled`、监听端口永不开放，且**健康端点仍有响应**（agent 主循环正常）。

**配方**（spec 里只对自己那一方包开 `pyz+py`，别全局开）：

```python
a = Analysis(
    [entry],
    datas=collect_data_files("<pkg>"),
    hiddenimports=collect_submodules("<pkg>"),
    module_collection_mode={"<pkg>": "pyz+py"},   # pyz+py = 归档一份 + 落盘 .py 一份
)
```

| 收集模式 | 落盘 | 适合 |
|---|---|---|
| `pyz`（默认） | 否（进 PYZ） | 纯 `import` 能拿到模块的应用 |
| `pyz+py` / `py+pyz` | 是（`_internal/pkg/**.py` 散落） | 用 `importlib.resources` 探盘的发现机制 |
| `py` | 是（全落盘） | 需要单步调试冻结包的场景 |

判别：凡是「**按路径/文件名**找 .py」（`is_file`/`__file__` 判存/`files()` 探测）的发现机制，都要让那一方包落盘。

## 4. 与安装器的联动（09 节的已知缺陷在此闭合）

- **卸载前必须停网关**：detached 子进程锁着 `{app}` 内文件，卸载器删不动（实测 52 个文件残留、`Removed all? No`）。用 09 节的 `[Code] UninstallPrepareFileClose` 钩子发停止信号；或文档要求用户先 `app gateway stop`。
  - **停服钩子怎么发信号——别假设 venv**：自包含 onedir 冻结产物里**没有 `venv\Scripts\python`**（解释器已被冻结进 `_internal`，装到目标机就是个 EXE），安装器钩子若去调 `{app}\venv\...\python -m ...` 是死代码，停网关永不执行 → 静默卸载残留 50+ 文件。正确做法是**调冻结 EXE 自身**：`{app}\<app>.exe -m <pkg> gateway stop`（同 EXE 也能直接 `<app>.exe gateway stop`，取决于是否带 §2 入口翻译 shim）。若子进程派生是 §2 的 `[EXE, -m, <pkg>, ...]` 自引用形态，则钩子调 `<app>.exe -m <pkg> gateway stop`，由入口 shim 把 `-m <pkg>` 前缀翻译回普通子命令再交给 `gateway`——与 §2 的翻译逻辑同源。停完再 taskkill 兜底 `taskkill /F /IM <app>.exe`。
    - **这条兜底 taskkill 的作用域边界（何时安全、何时误伤）**：`taskkill /F /IM <app>.exe` 是**按镜像名全局匹配**，会杀掉**本机所有**同名 `<app>.exe` 进程。这在「**home-单例网关**」模型下可接受——网关由一份固定 home（`%USERPROFILE%\.<app>`）状态文件记账、全局只应有一份在跑，兜底盲杀正好清掉那个残留。但**多实例应用**（同一 EXE 允许多目录/多 home 并存、各自起一份网关）下，盲杀会**误停同机另一份实例的网关**——此时须把兜底从 `/IM` 全镜像名改成**按进程树/PID 文件作用域**：只杀本 launcher 亲生的子进程（toolhelp32 快照取 `th32ParentProcessID == 自身 PID` 的同名进程，或读 home 状态文件里记录的 PID），绝不跨实例。主停机制（`gateway stop`，走 home 状态文件命中记录 PID）本身是 home-scoped 的；真正危险的只有「全镜像名兜底」这一层，写进交付文档时要点明该应用是单例还是多实例。
- **数据目录**：守护进程的配置/会话/日志默认在 `%USERPROFILE%\.<app>`（可写、不受安装位置影响），`{app}\*` 卸载删除不会误伤——但**若你把工作区指到 `{app}` 内**，就会连数据一起删，按 09 节 `[UninstallDelete]` 的警告处理。
- **升级**：冻结版不能跑应用自带的 update 子命令（它要 `python` 环境做 probe）。升级 = 重新下载安装包覆盖（同 AppId 即 Inno 升级安装），入口 shim 里对 `update` 子命令做「冻结态拒绝 + 提示」是稳妥做法。

## 5. 验收清单（本节专属）

- [ ] 子进程健康端点 200（不是父进程端点）；
- [ ] 通道/插件清单完整（对照源码目录数 `manifest.py` 数量）；
- [ ] 杀全部 App 进程后业务端口释放；
- [ ] 静默卸载后 `{app}` 零残留（配合 §4 的停进程钩子）。

## 5. 打包前契约清单（动手前先录，细节见 01）

本节配方的前提是**先录下被打包应用的运行契约**，清单全文见 `01-environment.md`「目标应用运行契约审计」。对网关型应用至少录全这三项：

| 契约项 | 在本节的落点 |
|---|---|
| 子进程派生方式（`sys.executable -m pkg`） | §2 入口翻译 |
| 插件/通道发现机制（探盘/`importlib.resources`） | §3 `module_collection_mode` |
| 默认端口与占用者 | §6 端口探测回退 |

## 6. 端口冲突回退（交付前必备）

网关型应用的子进程要 bind **业务主端口**。该端口若被容器软件、已装实例或其它服务占用，失败形态是"终端一闪、进程秒退"（错误只活在毫秒级窗口里）。修复在入口层做（不改被打包应用源码）：

```python
import socket
def _port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port)); return True
        except OSError:
            return False

# 无参启动：先探默认端口，被占就走下一个空闲端口再拼 --port 交给 CLI
candidates = (8765, 8766, 8767, 8768, 8769)
chosen = next((p for p in candidates if _port_free(p)), 8765)
argv = ["webui", "--yes"] + (["--port", str(chosen)] if chosen != 8765 else [])
```

验收要在**目标端口被占的真实环境**里跑一遍（例如预占 8765 后无参启动，必须落到回退端口并起服），不要只在空闲端口上测。

## 7. 双击用户可见性（消灭"闪退"）

面向双击/快捷方式用户时，所有失败路径必须**可见**：

- 把未捕获异常**完整 traceback 落到日志文件**（EXE 同级 `webui-errors.log`，安装目录只读时兜底 `%LOCALAPPDATA%\<App>\`）；
- 错误码路径（`SystemExit(code≠0)`）也要落一行（时间 + code + argv），无 traceback 也能在日志里定位；
- 交互终端下（`sys.stdin.isatty()`）才暂停等按键——CI/管道/无人值守场景不挂起。

完整配方与反例见 `12-double-click-survival.md`（本技能内同级章节）。
