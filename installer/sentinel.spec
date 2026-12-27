# PyInstaller spec. Usage (from the repository root):  pyinstaller --noconfirm installer/sentinel.spec
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

name = "SentinelFocus"
icon = os.path.join("assets", "focus.ico")

datas, binaries, hidden = [], [], []
for pkg in ("mitmproxy", "mitmproxy_rs", "mitmproxy_windows", "mitmproxy_linux", "pystray"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception:
        pass  # the platform-specific helper packages exist on one OS only
hidden += collect_submodules("sentinel") + ["pystray._win32", "PIL._tkinter_finder"]
datas += [(os.path.join("sentinel", "web"), os.path.join("sentinel", "web"))]

a = Analysis([os.path.join("installer", "run_sentinel.py")], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "test", "unittest.mock"], noarchive=False)
pyz = PYZ(a.pure)
# upx=True only takes effect if the upx executable is actually on PATH (PyInstaller checks for it
# itself and silently skips compression if it's missing) - it compresses the bundled binaries with
# no change to behaviour, so it's safe to leave on even on a machine without upx installed.
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=name, console=False, icon=icon if os.path.exists(icon) else None, upx=True)
coll = COLLECT(exe, a.binaries, a.datas, name=name, upx=True, upx_exclude=[])
