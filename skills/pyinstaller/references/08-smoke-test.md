# 产物冒烟测试与交付验证


---

# 冒烟测试

> 冒烟测试门禁：打包后**必须**启动 EXE 验证 HTTP 200 和窗口句柄存在。
> **严禁让用户代为测试。**

---

## 冒烟测试目标

1. 确认 EXE 在目标环境中能成功加载所有依赖，10 秒内未崩溃
2. 验证 HTTP 服务端口可达（返回 200）
3. 验证桌面窗口句柄存在（GUI 应用）
4. 支持无头环境（CI/CD）和桌面环境两种模式

---

## 完整冒烟测试 Python 脚本

保存为 `scripts/smoke_test.py`：

```python
"""
冒烟测试脚本：打包后验证 EXE 是否正常启动。

支持三种验证层级：
  1. 进程存活验证（基础）
  2. HTTP 200 验证（Web 应用）
  3. 窗口句柄检测（GUI 桌面应用）

兼容 CI/CD 无头环境和桌面环境。
"""

import logging
import subprocess
import sys
import time
import json
import urllib.request
import urllib.error
from pathlib import Path

# ── 配置 ──────────────────────────────────────────────
# 以下三项是占位示例，粘进项目必须替换为真实值，否则冒烟会在错误端口空等到超时报 FAIL
EXE_PATH = Path("dist/MyApp.exe")   # ← 改成本项目 onedir/onefile 产物的真实路径
WAIT_SECONDS = 10          # 最长等待时间
HTTP_PORT = 51888          # Web 服务端口 ← 改成你的真实服务端口
HTTP_CHECK = True          # 是否验证 HTTP 200
WINDOW_CHECK = False       # 是否验证窗口句柄（桌面环境）
CHECK_URL = f"http://127.0.0.1:{HTTP_PORT}/"
# ──────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)
logger = logging.getLogger("smoke_test")


def check_http(url: str, timeout: int = 5) -> bool:
    """检查 HTTP 服务是否返回 200。"""
    try:
        resp = urllib.request.urlopen(url, timeout=timeout)
        if resp.status == 200:
            return True
        else:
            logger.warning(f"HTTP {resp.status} ({url})")
            return False
    except (urllib.error.URLError, ConnectionRefusedError) as e:
        logger.debug(f"HTTP 请求失败: {e}")
        return False


def check_window(title_keyword: str = "MyApp") -> bool:
    """检查是否存在指定标题关键词的窗口（仅桌面环境）。"""
    try:
        import win32gui

        found = []

        def enum_callback(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if title_keyword.lower() in title.lower():
                    found.append((hwnd, title))

        win32gui.EnumWindows(enum_callback, None)
        if found:
            for hwnd, title in found:
                logger.info(f"  窗口: {title} (HWND={hwnd})")
            return True
        return False
    except ImportError:
        logger.warning("pywin32 未安装，跳过窗口检测")
        return False
    except Exception as e:
        logger.warning(f"窗口检测异常: {e}")
        return False


def run_smoke_test() -> bool:
    """执行冒烟测试全流程。"""
    # —— 启动即校验：模板占位符未替换时不要启动进程再轮询到超时 ——
    if not EXE_PATH.exists():
        logger.error(f"[FAIL] 可执行文件不存在: {EXE_PATH}（占位符未替换或产物未生成；改本文件 EXE_PATH 后再跑）")
        return False
    if HTTP_PORT == 51888 and os.environ.get("SMOKE_ALLOW_PLACEHOLDER_PORT") != "1":
        logger.error("[FAIL] HTTP_PORT 仍是占位符 51888；请改为应用真实端口（或用 --port 覆盖）。"
                     "如真实端口恰为 51888，设 SMOKE_ALLOW_PLACEHOLDER_PORT=1 放行。")
        return False

    logger.info(f"启动 EXE: {EXE_PATH}")
    logger.info(f"等待 {WAIT_SECONDS} 秒...")

    try:
        # 启动进程
        process = subprocess.Popen(
            [str(EXE_PATH)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
            if sys.platform == "win32"
            else 0,
        )

        # 等待服务就绪
        http_ok = False
        for i in range(WAIT_SECONDS):
            if process.poll() is not None:
                # 进程已退出
                _, stderr = process.communicate()
                logger.error(f"程序提前退出 (exit={process.returncode})")
                if stderr.strip():
                    logger.error(f"错误输出:\n{stderr[:2000]}")
                return False

            if HTTP_CHECK and not http_ok:
                http_ok = check_http(CHECK_URL)
                if http_ok:
                    logger.info(f"HTTP 200 OK ({CHECK_URL})")

            if http_ok:
                # HTTP 已就绪，不一定要等满 WAIT_SECONDS
                time.sleep(0.5)
                continue

            time.sleep(1)

        # ── 最终评估 ──
        if process.poll() is not None:
            return False  # 已在上方处理

        passed = True

        if HTTP_CHECK:
            # 做最后一次 HTTP 检查
            if not http_ok:
                http_ok = check_http(CHECK_URL)
            if not http_ok:
                logger.error("HTTP 服务未就绪")
                passed = False
            else:
                logger.info("[PASS] HTTP 200 OK")

        if WINDOW_CHECK and passed:
            window_ok = check_window()
            if window_ok:
                logger.info("[PASS] 桌面窗口已创建")
            else:
                logger.warning("[WARN] 未检测到桌面窗口（无头环境可忽略）")

        if passed:
            logger.info("[PASS] 冒烟测试通过")
        else:
            logger.error("[FAIL] 冒烟测试失败")

        return passed

    except Exception as e:
        logger.error(f"冒烟测试执行异常: {e}")
        return False

    finally:
        # ── 清理进程 ──
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                    capture_output=True, check=False,
                )
            else:
                process.terminate()
                process.wait(timeout=5)
        except Exception:
            pass


# ──────────────────────────────────────────────

# 入口统一收敛到下方「单一 main()」章节的参数化版本
# （--exe / --port / --no-window-check + 环境变量覆盖），
# 此处不再另设简单 main()，避免两份 main() 在同一文件内互相覆盖。

```

---

## CI/CD 适应方案

### 无头环境适配

在 CI/CD（如 GitHub Actions、GitLab CI）中运行冒烟测试时，无桌面环境应跳过窗口检测。
**唯一的入口是下节参数化 `main()`**（上方简单版 `main()` 已删除，避免同文件内两份 main 互相覆盖）：它读取环境变量 `SMOKE_NO_WINDOW_CHECK=1`
或命令行 `--no-window-check` 后置 `WINDOW_CHECK=False`，并支持 `--exe` / `--port` 覆盖模块级默认值：

```python
import argparse, os

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-window-check", action="store_true")
    ap.add_argument("--exe", default=str(EXE_PATH))
    ap.add_argument("--port", type=int, default=HTTP_PORT)
    args = ap.parse_args()
    if args.no_window_check or os.environ.get("SMOKE_NO_WINDOW_CHECK") == "1":
        globals()["WINDOW_CHECK"] = False
    globals()["EXE_PATH"] = Path(args.exe)
    globals()["HTTP_PORT"] = args.port
    globals()["CHECK_URL"] = f"http://127.0.0.1:{args.port}/"
    sys.exit(0 if run_smoke_test() else 1)

if __name__ == "__main__":
    main()
```

```powershell
# PowerShell：无头环境跳过窗口检测
$env:SMOKE_NO_WINDOW_CHECK = "1"
python scripts/smoke_test.py
```

### CI/CD 集成示例（GitHub Actions）

```yaml
# .github/workflows/build.yml
jobs:
  build:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Build EXE
        run: |
          pip install -r requirements.txt
          pip install pyinstaller
          python -m PyInstaller --onefile --console main.py

      - name: Smoke Test
        run: |
          python scripts/smoke_test.py
```

### Jenkins Pipeline

```groovy
stage('Smoke Test') {
    agent { label 'windows' }
    steps {
        bat 'python scripts/smoke_test.py'
    }
    post {
        failure {
            error '冒烟测试失败，构建中止'
        }
    }
}
```

---

## 测试失败的常见原因

| 症状 | 可能原因 | 修复方向 |
|------|---------|---------|
| 进程启动后立即退出 | 缺少 DLL / 导入失败 | 检查 DLL 诊断 + hidden-imports |
| HTTP 服务未就绪 | uvicorn 启动失败 / 端口冲突 | 确认 `reload=False`，换端口 |
| 窗口未创建 | 桌面壳初始化失败 | 检查壳平台后端是否在 hidden-imports 中（如 `clr`/`webview.platforms.*`，WebView 壳应用常见缺口） |
| 进程挂起无响应 | 死锁或文件句柄泄漏 | 减少 WAIT_SECONDS，检查日志 |
| `ModuleNotFoundError` | PyInstaller 漏扫 | 添加 `--hidden-import` |

---

## 测试建议

- **每个主要版本更新前**，必须运行冒烟测试
- 冒烟测试失败视为**构建流程失败**，禁止分发
- 即使 `console=False`，冒烟测试也应能检测依赖缺失引发的静默崩溃（通过 HTTP 检测）
- 测试完成后**必须清理进程**，防止残留进程占用端口

---

## 原生窗口视觉质检（桌面窗口应用）

冒烟测试只验证「EXE 起得来、HTTP 200、窗口在」；界面视觉正确性需另跑窗口视觉质检。
若项目自带窗口视觉质检脚本（如 `ui_window_verify.py`），
让它指向**实际 EXE**（而非 dev server）时，只需让脚本知道 EXE **实际**提供服务的端口——
**不必固定端口**，按场景二选一：

**做法 A（固定端口，适合 CI / 反复复跑）**
- 入口 `main.py` 默认用 `find_free_port()` 在 `5001–6000` 间**自动挑空闲端口**，只有当 `PORT` 环境变量非 0 时才固定（见本技能模板 `templates/generic-desktop/src/main.py.tmpl`：`PORT = int(os.environ.get("PORT", 0)) or find_free_port()`）。因此固定端口是**可选项**，不是必需。
- 若选固定，启动 EXE 时指定端口，并让冒烟脚本与视觉质检都访问同一端口：
  ```powershell
  $env:PORT = "51888"; .\dist\MyApp.exe > exe_run.log 2>&1 &
  python <项目>/scripts/ui_window_verify.py --url http://127.0.0.1:51888/ --out exe_shot.png
  ```
- 本文档内联 `smoke_test.py` 模板默认 `HTTP_PORT = 51888`，与上面的固定端口配套；**如改用其他端口，须同步修改 `HTTP_PORT`**，否则会连错端口。

**做法 B（动态发现端口，零配置、最灵活，推荐）**
- 让 EXE 自己选端口，再从其启动输出里读出**实际**端口传给视觉质检脚本——这正是更稳妥的做法，也避免端口冲突。
- EXE 启动时会打印形如 `[OK] 服务启动：http://127.0.0.1:5099` 的行（端口每次可能不同）。
- 视觉质检脚本本身**不会自动猜端口**，但 `--url` 接受任意端口，且其内置等待会在导航前缓冲等待 EXE 就绪，所以只需把读到的端口喂给它即可：
  ```bash
  ./dist/MyApp.exe > exe_run.log 2>&1 &
  PORT=$(grep -oE 'http://127.0.0.1:[0-9]+' exe_run.log | head -1 | grep -oE '[0-9]+$')
  python <项目>/scripts/ui_window_verify.py --url "http://127.0.0.1:${PORT}/" --out exe_shot.png
  ```

- 验证完成后务必终止 EXE 进程，避免残留占用端口 / 持有 `dist/*.exe` 句柄：
  ```powershell
  Get-Process MyApp -ErrorAction SilentlyContinue | Stop-Process -Force
  ```

---

## 冒烟测试必须验证「业务健康端点」（防假绿）

**"安装器自身"也要冒烟（exit 0 ≠ 成功）**：构建脚本/安装器退出码 0 不代表装好了——依赖树没装全、入口 shim 没生成、内置 Python 没有 pip 都会 exit 0 却跑不起来。安装器自身的验收必须做到：

1. **验 import 目标模块**：用安装出来的解释器执行 `import <应用主包>`，并 `importlib.metadata.version('<包名>')` 拿元数据（仅查目录/文件存在是不够的，缺依赖时目录在、import 炸）。
2. **验产物形态**：主 EXE/启动器存在；不该存在的东西不存在（如"只要 WebUI"时 `site-packages/<包>/tui` 必须没有）。
3. **验主端口可达**：以最终用户的方式启动双击等价路径（无参数/双击/shortcut），轮询业务主端口 200；内部健康端点或子进程健康端口**不能替代**主端口判据。
4. **验卸载**：静默卸载后安装目录与注册表登记都空，且卸载前能正确停掉守护子进程（否则"删除失败"残留 50+ 文件）。

把这四条作为交付阻断项：任一不过，不出包。

原冒烟测试只查 **HTTP 200 + 窗口进程**。这对"HTTP 服务正常、但后台业务子进程崩溃"的场景是**假绿**（见上节）。

**规则**：若应用有后台业务子进程（网关、工作进程等），必须让冒烟测试验证其**业务健康端点**，任一不可达即 `exit 1` 阻断交付：

- 在项目 `src/health_endpoints.txt` 写一行端点（示例：`http://127.0.0.1:8642/health`，请换成被打包应用自身的健康端点）；
- 或运行脚本时传 `-HealthCheckUrls http://127.0.0.1:8642/health`；
- 脚本在 HTTP 200 + 窗口就绪**后**，逐个轮询端点（默认 45s 超时 / 个），全部 200 才算通过；否则 `FAIL` + `exit 1`。

> 若被打包应用已有自己的健康检查轮询逻辑，直接复用其端点地址，不要另造一个。

**网关/daemon 型应用的补充判据**：内部健康端点常在**另一个端口**上，它 200 只证明子进程活着，不证明用户端口能用——典型故障：内部 health 通着，但对外主端口（WebSocket/HTTP 服务）根本没起来（插件发现探盘失败被静默吞掉），此时冒烟若只探 health 就假绿放行。故对此类应用，冒烟**必须同时验证对外主端口**（浏览器/客户端真正连的那个端口）返回 200，内部健康端点只能作附加项，不能替代主端口判据。

---

