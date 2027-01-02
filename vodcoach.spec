# PyInstaller spec -> dist/zequant.exe (single file, windowed, Python runtime + deps embedded).
# Build on Windows: pyinstaller vodcoach.spec --noconfirm
from PyInstaller.utils.hooks import collect_all, collect_submodules
import sys
import subprocess
from pathlib import Path

datas, binaries, hidden = [("vodcoach/web", "vodcoach/web")], [], []
for pkg in ("webview",):
    d, b, h = collect_all(pkg); datas += d; binaries += b; hidden += h
hidden += collect_submodules("uvicorn") + ["zstandard", "pydantic"]
win = sys.platform == "win32"
root = Path.cwd()
import runpy
offline = runpy.run_path(str(root / "vodcoach/offline_replay.py"))
page = root / "tools/cs2-replay-viewer/local-import/dist" / offline["NAME"]
offline["checked_page"](page)
datas.append((str(page), "offline"))
viewer_dist = root / "vodcoach" / "web" / "3d-viewer"
parser_exe = root / "tools" / "cs2-replay-viewer" / "cs2-parser.exe"
extractor_dir = root / "tools" / "source2viewer"
if not viewer_dist.is_dir() or not (viewer_dist / "index.html").is_file():
    raise RuntimeError("The embedded CS2 3D viewer frontend has not been built")
if not parser_exe.is_file():
    raise RuntimeError("The CS2 3D replay parser has not been built")
if not (extractor_dir / "Source2Viewer-CLI.exe").is_file():
    raise RuntimeError("The Source 2 map extractor has not been provisioned")
binaries.append((str(parser_exe), "tools/cs2-replay-viewer"))
# Build the read-only desktop entry point beside the bundled VRF. No extra installation.
probe = Path(workpath).resolve() / "aq-map-probe.exe"
probe.parent.mkdir(parents=True, exist_ok=True)
subprocess.run(["go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-s -w -X main.desktopOnly=yes",
                "-o", str(probe), "."], cwd=root / "tools" / "collector", check=True)
binaries.append((str(probe), "tools/source2viewer"))
for runtime_file in extractor_dir.iterdir():
    if runtime_file.is_file() and runtime_file.suffix.lower() in (".exe", ".dll"):
        binaries.append((str(runtime_file), "tools/source2viewer"))
for notice in ("LICENSE", "THIRD_PARTY_NOTICES.txt"):
    file_path = extractor_dir / notice
    if file_path.is_file():
        datas.append((str(file_path), "tools/source2viewer"))
a = Analysis(["run_app.py"], pathex=[str(root / "tools/cs2-replay-viewer/local-import")], datas=datas, binaries=binaries, hiddenimports=hidden, excludes=["tkinter", "matplotlib"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="zequant", console=not win, upx=True,
          icon="assets/icon.ico" if win else None)
