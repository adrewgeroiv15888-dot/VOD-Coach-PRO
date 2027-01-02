"""Check extracted CS2 test inputs without printing private demo names."""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    manifest = json.loads(Path(__file__).with_name("resource_manifest.json").read_text())
    expected = {item["sha256"]: item for item in manifest}
    sizes = {i["size"] for i in manifest}
    found = set()
    parts = {f"pak01_{n:03}.vpk" for n in (3, 366, 502, 545)}
    for directory in args.folders:
        if not directory.is_dir():
            parser.error(f"Missing directory: {directory}")
        for path in directory.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            size = path.stat().st_size
            if size:
                parts.discard(path.name.lower())
            if size not in sizes:
                continue
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest in expected and expected[digest].get("name", path.name) == path.name:
                found.add(digest)
    print(f"Verified files: {len(found)}/{len(expected)}")
    for digest, item in expected.items():
        if digest not in found:
            print("Missing or changed:", item.get("name", item["kind"]), digest[:12])
    print("Optional VPK parts absent (presence only):", ", ".join(sorted(parts)) or "none")
    return int(len(found) != len(expected))


if __name__ == "__main__":
    raise SystemExit(main())
