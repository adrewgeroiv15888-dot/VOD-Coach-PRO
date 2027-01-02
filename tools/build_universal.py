"""python -m tools.build_universal runtime.zip output.zip agents.zip chunks_directory"""

import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .build_portable_collector import build
from .collect_universal import POOL, directory, read


def baseline(agents, folder):
    records = json.loads(
        Path(__file__).with_name("resource_manifest.json").read_text("utf8")
    )
    known = {
        r["name"]: r["sha256"]
        for r in records
        if r.get("name") in {m + ".vpk" for m in POOL}
    }
    with ZipFile(agents) as archive:
        if archive.testzip():
            raise ValueError("Corrupt baseline")
        for item in archive.infolist():
            if item.filename.endswith("_c"):
                known[item.filename.lower()] = [item.CRC, item.file_size]
    index = folder / "pak01_dir.vpk"
    parts = {
        int(p.stem.split("_")[1]) for p in folder.glob("pak01_[0-9][0-9][0-9].vpk")
    }
    with index.open("rb") as stream:
        for name, record in directory(stream):
            if record[0] in parts and name.endswith("_c"):
                data = read(index, record)
                known[name.lower()] = [record[3], len(data)]
    return known


if __name__ == "__main__":
    runtime, output, agents, folder = map(Path, sys.argv[1:])
    known = baseline(agents, folder)
    build(runtime, output, universal=True)
    with ZipFile(output, "a", ZIP_DEFLATED) as archive:
        archive.write(
            Path(__file__).with_name("collect_universal.py"), "collect_universal.py"
        )
        archive.writestr("known.json", json.dumps(known))
