# hook-playwright.py — self-built backstop hook: playwright node driver
# Target library: playwright (import name `playwright`; distribution name `playwright`)
#
# Verified basis (per local minimal-venv bare-build audit; do NOT hardcode MB/version):
#   1. playwright computes its node-driver location at runtime from the package itself:
#        playwright/_impl/_driver.py compute_driver_executable()
#          driver_path = Path(inspect.getfile(playwright)).parent / "driver"
#          node  = driver_path / ("node.exe" if win32 else "node")
#          cli   = driver_path / "package" / "cli.js"
#      i.e. the driver is non-.py payload (a bundled node runtime + package/*.js) that a bare
#      frozen build would silently drop, and launch() then fails with
#      "Cannot launch Node.js executable at ...".
#   2. Recent playwright versions ship an in-package hook
#        playwright/_impl/__pyinstaller/hook-playwright.sync_api.py (+ async_api)
#      auto-discovered via the dist-info [pyinstaller40] entry-point
#        hook-dirs = playwright._impl.__pyinstaller:get_hook_dirs
#      which already does collect_data_files("playwright").  Build log line that proves
#      discovery:  Processing standard module hook 'hook-playwright.<api>.py' from
#      .../playwright/_impl/__pyinstaller.
#   3. This file is the BACKSTOP for target versions WITHOUT that in-package hook:
#      it runs when the package ships no __pyinstaller/ dir (checked on the spot:
#      `pip show playwright` + look for playwright/_impl/__pyinstaller/).  Where the
#      in-package hook DOES exist this one is a no-op duplicate (same collect rule,
#      TOC dedupes), so it is safe to always mount via --additional-hooks-dir.
#
#   What it does NOT cover (deployment concern, not packaging): the browser BINARY
#   (chromium etc.) is not inside the pip package; it lives in the user browser cache
#   dir or is re-pointed with PLAYWRIGHT_BROWSERS_PATH.  Smoke criterion for a frozen
#   driver: the bundle contains playwright/driver/{node.exe|node} + package/cli.js AND
#   sync_playwright() reaches the "browser executable not found / playwright install"
#   stage (proves node driver started) rather than "Cannot launch Node.js".

from PyInstaller.utils.hooks import collect_data_files  # type: ignore

datas = collect_data_files("playwright")
