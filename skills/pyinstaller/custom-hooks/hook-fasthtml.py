# hook-fasthtml.py — self-built hook: fasthtml runtime data files
# Target library: fasthtml (import name `fasthtml`; distribution name `python-fasthtml`)
#
# Verified basis (per local minimal-venv bare-build smoke test; do NOT hardcode MB/version):
#   1. fasthtml has NO official hook in any of the three layers
#      (builtin PyInstaller hooks / pyinstaller-hooks-contrib / in-package __pyinstaller).
#   2. fasthtml/js.py KatexMarkdownJS() reads at runtime
#         Path(__file__).parent / "katex.js"   (a data file shipped inside the package dir),
#      and a bare frozen build leaves it out of _internal/fasthtml/  ->
#      FileNotFoundError at startup.  Confirmed by smoke: bare build = KATEX_IN_BUNDLE: False +
#      FileNotFoundError;  build with this hook = KATEX_IN_BUNDLE: True + file read OK.
#   3. The other non-.py files in the package are build-time type stubs
#      (components.pyi / core.pyi / xtend.pyi) that are NEVER needed at runtime, so they are
#      deliberately dropped below to avoid bundling dead weight.
#
# Maintenance judgement (re-check after a fasthtml upgrade): the comprehension keeps every
# real runtime data file (katex.js today, plus any new .js/.json/.html etc. fasthtml ships
# later) and drops only *.pyi stubs.  Re-verify with a bare-build smoke + _internal audit.

from PyInstaller.utils.hooks import collect_data_files  # type: ignore

# Keep all non-Python data files EXCEPT build-time type-stub *.pyi files.
datas = [
    (src, dest)
    for (src, dest) in collect_data_files("fasthtml")
    if not src.lower().endswith(".pyi")
]
