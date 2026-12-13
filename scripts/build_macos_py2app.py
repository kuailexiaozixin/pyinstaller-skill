# -*- coding: utf-8 -*-
"""macOS py2app 打包脚本（通用）：栈专属 packages/includes 经参数传入。

⚠️ 仅能在 macOS 上执行：py2app 是 macOS 专属打包器。
说明：packages 为动态 import 重的包整包收集（等价于 PyInstaller --collect-submodules）；
桌面壳后端模块经 --includes 声明（py2app 对 pyobjc 有原生识别）。

前置（macOS）：
  python3 -m venv venv && source venv/bin/activate
  pip install py2app  # 其余依赖按项目栈自行安装

用法：python scripts/build_macos_py2app.py [--project-dir .] [--entry main.py] [--app-name MyApp] [--icon assets/icon.icns]
产物：dist/<AppName>.app
校验（macOS）：./dist/<AppName>.app/Contents/MacOS/<AppName>   # demo 自跑断言 ALL_PASS
签名/公证（macOS，分发必需）：
  codesign --deep --force --options runtime --sign "Developer ID Application: <name>" dist/<AppName>.app
  xcrun notarytool submit <zip> --keychain-profile <profile> --wait && xcrun stapler staple dist/<AppName>.app
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project-dir", type=Path, default=Path("."),
                    help="target project directory (build paths are relative to it)")
    ap.add_argument("--entry", default="main.py")
    ap.add_argument("--app-name", default="MyApp")
    ap.add_argument("--icon", default=None, help="可选 .icns 图标路径")
    ap.add_argument("--packages", action="append", default=[], help="整包收集的包名，可重复")
    ap.add_argument("--includes", action="append", default=[], help="额外包含的模块，可重复")
    args = ap.parse_args()

    if sys.platform != "darwin":
        print(f"[FATAL] 本脚本仅限 macOS 执行（当前 {sys.platform}）。"
              "py2app 不支持交叉编译。请在 macOS 上运行。")
        return 1

    project_dir = args.project_dir.resolve()
    entry = (project_dir / args.entry).resolve()
    if not entry.exists():
        print(f"[FATAL] 入口文件不存在: {entry}")
        return 1

    os.chdir(project_dir)
    from setuptools import setup

    data_files: list = []  # 如有静态资源目录再加 ("assets", ["assets/x.png"])；纯 SSR 项目可保持空
    options = {
        "argv_emulation": False,      # 桌面壳官方模板取 False；True 会与 Cocoa 事件循环冲突（如适用）
        "strip": True,
        "packages": list(args.packages or []),  # 动态 import 重的包经 --packages 整包收集
        "includes": list(args.includes or []),
        "plist": {
            "CFBundleName": args.app_name,
            "CFBundleIdentifier": f"com.example.{args.app_name.lower()}",
            "NSHighResolutionCapable": True,
            # 本地回环服务器（127.0.0.1）不需要额外网络权限声明
        },
    }
    if args.icon:
        options["iconfile"] = str((project_dir / args.icon).resolve())

    setup(
        app=[str(entry)],
        name=args.app_name,
        data_files=data_files,
        options={"py2app": options},
        setup_requires=["py2app"],
        script_args=["py2app"],
    )
    print("BUILD_RESULT=OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
