#!/bin/sh
# build_windows_exe.sh — 将参数转发给同目录 build_windows_exe.ps1（需要 PowerShell）。
# 没有 PowerShell 的环境不要用本包装：直接运行 build_windows_exe.py。
# 用法示例：sh build_windows_exe.sh -ProjectDir . -AppName MyApp
set -eu
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
if command -v powershell.exe >/dev/null 2>&1; then
  PS=powershell.exe
elif command -v pwsh >/dev/null 2>&1; then
  PS=pwsh
else
  echo "[FAIL] 未找到 PowerShell（powershell.exe/pwsh）。请改用 build_windows_exe.py。" >&2
  exit 1
fi
exec "$PS" -NoProfile -File "$SCRIPT_DIR/build_windows_exe.ps1" "$@"
