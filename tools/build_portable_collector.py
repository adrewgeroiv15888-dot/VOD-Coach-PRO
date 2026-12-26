"""Bundle the official CPython Windows x64 embeddable distribution, offline."""

import hashlib
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

# https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip
SHA256 = "76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0"
LAUNCH = r"""@echo off
setlocal
cd /d "%~dp0"
"runtime\python.exe" -I -X utf8 "collect_agents.py" --portable "%~1"
if errorlevel 2 echo Check the error above.
pause
"""


def build(runtime, output, maps=False, *, universal=False):
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Unexpected CPython distribution")
    with ZipFile(runtime) as source, ZipFile(output, "x", ZIP_DEFLATED) as result:
        for name in source.namelist():
            result.writestr("runtime/" + name, source.read(name))
        result.write(Path(__file__).with_name("collect_agents.py"), "collect_agents.py")
        launch = LAUNCH.replace("\n", "\r\n")
        if universal:
            launch = launch.replace(
                'collect_agents.py" --portable', 'collect_universal.py"'
            )
        if maps:
            launch = launch.replace(
                '--portable "%~1"', '--portable "%~1" --maps de_mirage'
            )
            pool = "de_mirage de_nuke de_ancient de_anubis de_cache de_inferno de_dust2"
            result.writestr("ALL_7.cmd", launch.replace("de_mirage", pool))
        result.writestr("START.cmd", launch)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]), maps="--maps" in sys.argv[3:])
