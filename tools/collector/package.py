"""Maintainer-only packaging. No Python dependency on the owner's machine."""

import hashlib
import sys
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

out = Path(sys.argv[1])
exe = "Aqviro-3D-Resource-Collector.exe"
files = {exe: (out / exe).read_bytes(), "README.txt": Path("README.txt").read_bytes()}
for name in ("go.mod", "main.go", "vpk.go", "mapaudit.go", "mapaudit_test.go", "worlddata.go", "worlddata_test.go", "plan.go", "profile.go",
             "platform_linux.go", "platform_windows.go", "collector_test.go"):
    files["source/" + name] = Path(name).read_bytes()
for name in files:
    if name != exe:
        files[name] = files[name].replace(b"\r\n", b"\n")
files["SHA256SUMS.txt"] = "".join(
    f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()
).encode()
target = out / "Aqviro-3D-Resource-Collector-x64.zip"
with ZipFile(target, "x", ZIP_STORED) as archive:
    for name, data in files.items():
        info = ZipInfo(name)
        info.create_system = 0
        info.external_attr = 32
        archive.writestr(info, data)
with ZipFile(target) as archive:
    assert archive.namelist() == list(files) and archive.testzip() is None
    assert all(archive.read(name) == data for name, data in files.items())
for file in (target, out / exe):
    print(file.name, file.stat().st_size, hashlib.sha256(file.read_bytes()).hexdigest())
