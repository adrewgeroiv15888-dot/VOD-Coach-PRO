# PyInstaller spec -> dist/VODCoachPRO.exe (single file, windowed, Python runtime + deps embedded).
# Build on Windows: pyinstaller vodcoach.spec --noconfirm
from PyInstaller.utils.hooks import collect_all, collect_submodules
import sys

datas, binaries, hidden = [("vodcoach/web", "vodcoach/web")], [], []
for pkg in ("awpy", "webview", "polars"):
    d, b, h = collect_all(pkg); datas += d; binaries += b; hidden += h
hidden += collect_submodules("uvicorn") + ["zstandard", "pydantic"]
win = sys.platform == "win32"
a = Analysis(["run_app.py"], datas=datas, binaries=binaries, hiddenimports=hidden, excludes=["tkinter", "matplotlib"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="VODCoachPRO", console=not win, upx=False,
          icon="assets/icon.ico" if win else None)
