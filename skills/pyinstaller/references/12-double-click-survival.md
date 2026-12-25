# 面向终端用户打包：闪退、端口冲突与可观测性

> 面向「双击/快捷方式启动」用户的交付场景。01–11 节假设有人看控制台；本节的用户只看一扇闪过就关的窗口。
> 结论来自真实交付事故：用户双击 EXE 后看到"闪退"——实为默认端口被占用后 Exit(1)，控制台瞬间关闭，错误信息从未被看见。

## 1. 头号事故：默认端口撞车 → 用户感知为"闪退"

**现象**：安装后双击 EXE，终端一闪即逝，应用没起来；从命令行启动却能看到一行红字
`Cannot open this WebUI: WebUI port <默认端口> address is already in use` + exit 1。

**根因**（两层，缺一不可）：

| 层 | 说明 |
|---|---|
| 环境 | 默认监听端口被**非本应用**占用：容器/开发服务类软件常驻常见端口（8765/3000/8080 等） |
| 交付 | 冻结 EXE 以 console 模式启动，失败即 exit；双击场景下控制台**毫秒级关闭**，错误不可见 |

**先诊断环境，再怀疑打包**（PowerShell）：

```powershell
Get-NetTCPConnection -LocalPort 8765 -State Listen | Select-Object OwningProcess
Get-Process -Id <OwningProcess> | Select-Object ProcessName, Path
```

**修复（打包侧，不改被打包应用）**——入口 shim 做探测回退：

```python
def _port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port)); return True
        except OSError:
            return False

def _choose_webui_port() -> int | None:
    for cand in (8765, 8766, 8767, 8768, 8769):  # 默认端口优先，然后回退
        if _port_free(cand):
            return cand
    return None
```

纪律：
- 回退必须在 `sys.argv` 改写阶段完成（进入应用 CLI 之前）；
- 回退时打印「端口 <默认> 已被占用，改用 <N>」并让提示留在窗口里；
- 端口清单放 `[Setup]` 安装器注释里，卸载/迁移时用户能自查。

## 2. 消灭闪退：所有失败路径必须"可见"

无论什么语言/框架，冻结 EXE 的入口都要有这层壳：

```python
def main() -> None:
    try:
        app_main()
    except SystemExit as exc:
        if exc.code not in (0, None):
            write_crash_log(f"exit({exc.code}")   # EXE 同级或 %LOCALAPPDATA%\<App>\
            print(f"详细信息: {log_path}")
            pause_if_interactive()
        raise
    except BaseException:
        write_crash_log(traceback.format_exc())   # 附带完整堆栈
        traceback.print_exc()                     # 控制台可见
        pause_if_interactive()                    # 双击用户能看到原因
        raise SystemExit(1)
```

要点：
- **无参数/默认路径也要走壳**：用户最多的启动方式恰是无参数双击；
- 日志位置双写（EXE 同级 + `%LOCALAPPDATA%\<App>\`），安装目录只读时后者兜底；
- `pause` 仅在 `sys.stdin.isatty()`（真终端）时执行，避免挂起管道/无人值守场景；
- 这条同样守护"打包成、启动即炸"（缺 DLL 等 07 节场景）——日志把不可见变可见。

## 3. 冒烟必须覆盖「用户路径」（双击/无参启动），不只是脚本路径

技能 08 的冒烟面向健康端点，但对双击用户要补两条：

- [ ] **无参数启动冒烟**（模拟双击，`subprocess` 不带任何 argv）——多数事故只爆这一条路径；
- [ ] **冲突场景冒烟**：起一个占位进程 hold 住默认端口，验证回退 + 可见提示，然后再验显式 `--port` 路径；
- [ ] 验收清单加一条：**在装着常见常驻服务的真实目标机上验证**，不止构建机；
- [ ] 交付的是**最新构建**：交付前过一遍 08 的「EXE 版本陈旧检测」（mtime + 版本探针双判据）——双击用户没有版本对比能力，拿到旧包只会当成"软件坏了"报障。

## 4. 交付清单（双击用户版）

- 入口壳已就位（回退 + 日志 + 暂停）；
- 支持命令行覆盖端口（`--port`），冒烟两条路径都过；
- 错误文案**非终端**也有人情味：指明端口冲突对手方（`Get-NetTCPConnection` 输出）与解决方式；
- 已知限制写进 README/安装完成页：默认端口、回退端口段、日志文件路径。
