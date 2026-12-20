# -*- coding: utf-8 -*-
"""build_fast_example.py — 扁平布局项目 Windows EXE 构建驱动（通用）。

扁平布局：main.py / web_app.py / db.py / seed.py / web/ / static/ / swagger.json 全在仓库根。
对照 01-announcement-downloader 的已验证配方（SKILL.md 铁律）：
  * 冻结态 RESOURCE_DIR = sys._MEIPASS（顶层，无 app/ 子目录）——见各示例 main.py
  * 默认 --onedir --noupx --console（本技能立场：onedir → Inno Setup 安装包）；
    仅当用户明确要单文件时用 -Mode onefile 切到 --onefile
  * 栈专属收集经 --collect-submodules / --collect-data / --hidden-import 参数传入
  * --additional-hooks-dir scripts/pyinstaller_hooks（hook-sqlite3 保证 _sqlite3 二进制入包）
  * 桌面壳运行时文件由壳自带 hook 收集或经 --add-data 传入（按栈而定）
  * --add-data static；web/static；swagger.json（项目数据文件由 import 自动收集）
  * 强制冒烟：以 SERVER_ONLY=1 + 固定 PORT 启动 EXE，轮询 http://127.0.0.1:<port>/ 直到 200

用法：
    python scripts/build_fast_example.py --project-dir . --app-name FastCRM --port 5006 \
        [--build-venv C:/.../python.exe] [--skip-smoke]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


def log(level: str, msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} [{level}] {msg}", flush=True)


class Builder:
    def __init__(self, a: argparse.Namespace) -> None:
        self.project = Path(a.project_dir).resolve()
        self.app = a.app_name
        self.port = a.port
        self.python = Path(a.build_venv) if a.build_venv else \
            self.project / ".venv" / "Scripts" / "python.exe"
        self.entry = self.project / "main.py"
        self.dist = self.project / "dist"
        self.work = self.project / "build"
        self.hook_dir = Path(__file__).resolve().parent / "pyinstaller_hooks"
        self.skip_smoke = a.skip_smoke
        self.mode = getattr(a, "mode", "onedir")
        self.required_packages = ["PyInstaller", "_sqlite3"] + list(a.required_package or [])
        self.collect_submodules = list(a.collect_submodules or [])
        self.collect_data = list(a.collect_data or [])
        self.hidden_imports = list(a.hidden_import or [])

    def check(self) -> bool:
        if not self.python.exists():
            log("FAIL", f"未找到打包 venv：{self.python}")
            return False
        if not self.entry.exists():
            log("FAIL", "未找到入口 main.py")
            return False
        for m in self.required_packages:
            if subprocess.run([str(self.python), "-c", f"import {m}"],
                              capture_output=True).returncode != 0:
                log("FAIL", f"打包 venv 缺依赖：{m}（最小 venv 原则：手动装缺的包）")
                return False
        return True

    def _exe_path(self) -> Path:
        """产物路径：onedir = dist/<App>/<App>.exe；onefile = dist/<App>.exe"""
        if self.mode == "onedir":
            return self.dist / self.app / f"{self.app}.exe"
        return self.dist / f"{self.app}.exe"

    def clean(self) -> None:
        for exe in (self.dist / f"{self.app}.exe", self.dist / self.app / f"{self.app}.exe"):
            if exe.exists():
                if exe.is_dir():
                    shutil.rmtree(exe, ignore_errors=True)
                else:
                    exe.unlink()
                log("OK", f"已删除旧产物：{exe.name}")
        if self.work.exists():
            shutil.rmtree(self.work, ignore_errors=True)

    def build(self) -> Path | None:
        mode_flag = "--onedir" if self.mode == "onedir" else "--onefile"
        cmd = [str(self.python), "-m", "PyInstaller",
               mode_flag, "--noupx", "--console",
               "--name", self.app,
               "--distpath", str(self.dist),
               "--workpath", str(self.work),
               "--specpath", str(self.project), "-y",
               "--hidden-import", "_sqlite3"]
        for m in self.collect_submodules:
            cmd += ["--collect-submodules", m]
        for m in self.collect_data:
            cmd += ["--collect-data", m]
        for m in self.hidden_imports:
            cmd += ["--hidden-import", m]
        if self.hook_dir.exists():
            cmd += ["--additional-hooks-dir", str(self.hook_dir)]
        # 桌面壳运行时文件（按栈经 hook 或 --add-data 传入）
        # 扁平布局：项目模块（web_app/db/seed/web）由 import 自动收集；
        # 仅 cwd 相对服务的数据文件需显式 --add-data 到 _MEIPASS 顶层。
        for src_rel, dst_rel in (("static", "static"), ("web/static", "web/static"), ("swagger.json", ".")):
            if (self.project / src_rel).exists():
                cmd += ["--add-data", f"{src_rel};{dst_rel}"]
            else:
                log("WARN", f"数据文件不存在，跳过 --add-data：{src_rel}")
        cmd.append(str(self.entry))
        log("INFO", f"PyInstaller 构建中（{self.mode}，外层请带大 timeout 或后台运行）...")
        t0 = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", cwd=str(self.project))
        if r.returncode != 0:
            log("FAIL", f"PyInstaller 退出码 {r.returncode}\n{r.stderr[-3000:]}")
            return None
        log("OK", f"构建完成，耗时 {time.time() - t0:.0f}s")
        exe = self._exe_path()
        return exe if exe.exists() else None

    def smoke(self, exe: Path) -> bool:
        url = f"http://127.0.0.1:{self.port}/"
        env = dict(os.environ)
        env["PORT"] = str(self.port)
        env["SERVER_ONLY"] = "1"   # 无头模式，仅 HTTP，避免无显示器时建窗失败
        log("INFO", f"冒烟测试：启动 EXE 并轮询 {url}（SERVER_ONLY=1）")
        proc = subprocess.Popen([str(exe)], cwd=str(exe.parent), env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.time() + 90
            while time.time() < deadline:
                if proc.poll() is not None and proc.returncode != 0:
                    log("FAIL", f"EXE 提前退出，exit={proc.returncode}")
                    return False
                try:
                    with urllib.request.urlopen(url, timeout=2) as resp:
                        if resp.status == 200:
                            log("OK", f"健康端点 200：{url}")
                            return True
                except OSError:
                    pass
                time.sleep(1)
            log("FAIL", "健康端点超时未 200（防假绿：阻断交付）")
            return False
        finally:
            if proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
                # Windows 上 uvicorn 子线程/子进程可能残留，导致 EXE 文件被锁；
                # 用 taskkill /T 强制回收整棵进程树。
                if sys.platform.startswith("win"):
                    try:
                        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    except Exception:
                        pass
                try:
                    proc.wait(timeout=5)
                except Exception:
                    pass

    def run(self) -> int:
        if not self.check():
            return 1
        self.clean()
        exe = self.build()
        if exe is None:
            return 1
        log("OK", f"产物 {exe.name}  {exe.stat().st_size / 1048576:.1f} MB")
        if self.skip_smoke:
            log("WARN", "已跳过冒烟测试（--skip-smoke）：交付前必须另行冒烟，铁律不可豁免")
            return 0
        return 0 if self.smoke(exe) else 1


def main() -> int:
    p = argparse.ArgumentParser(
        description="pyinstaller 技能扁平布局项目 EXE 构建驱动",
        epilog=(
            "示例目录清洁铁律：examples 演示场景『复用全局、不建 .venv』，故不要在本脚本默认位置"
            "（<project-dir>/.venv）建打包 venv——那会在示例目录里残留 .venv，既撑大技能目录、"
            "又易被误当成『示例自带的 .venv』（正是要消除的混同）。构建示例时请传入 --build-venv"
            " 指向示例目录之外的独立 venv（如 %TEMP%/fd_build_03），构建后该 venv 可随时删除。"
        ),
    )
    p.add_argument("--project-dir", required=True)
    p.add_argument("--app-name", required=True)
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--build-venv", default=None,
                   help="独立干净打包 venv 的 python.exe（构建示例时务必指向示例目录之外，保持目录干净）")
    p.add_argument("--hidden-import", action="append", default=[], help="栈专属 hidden-import，可重复")
    p.add_argument("--collect-submodules", action="append", default=[], help="包名，可重复")
    p.add_argument("--collect-data", action="append", default=[], help="包名，可重复")
    p.add_argument("--required-package", action="append", default=[], help="必需包名（导入可达校验），可重复")
    p.add_argument("--mode", choices=["onedir", "onefile"], default="onedir",
                   help="打包模式：默认 onedir（→ Inno 安装包）；onefile 仅用户明确要单文件时用")
    p.add_argument("--skip-smoke", action="store_true")
    return Builder(p.parse_args()).run()


if __name__ == "__main__":
    sys.exit(main())
