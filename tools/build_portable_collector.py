"""Bundle the official CPython Windows x64 embeddable distribution, offline."""
import hashlib
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

# https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip
SHA256 = "76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0"
LAUNCH = r'''@echo off
setlocal
cd /d "%~dp0"
"runtime\python.exe" -I -X utf8 "collect_agents.py" --portable "%~1"
if errorlevel 2 echo Check the error above.
pause
'''


def build(runtime, output):
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Unexpected CPython distribution")
    with ZipFile(runtime) as source, ZipFile(output, "x", ZIP_DEFLATED) as result:
        for name in source.namelist():
            result.writestr("runtime/" + name, source.read(name))
        result.write(Path(__file__).with_name("collect_agents.py"), "collect_agents.py")
        result.writestr("START.cmd", LAUNCH.replace("\n", "\r\n"))


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
