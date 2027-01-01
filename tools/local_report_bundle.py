"""Build or verify the four-file local reader. Never walk the web tree."""
import argparse
import base64
import hashlib
import io
import subprocess
import tempfile
import zipfile
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "vodcoach" / "web"
INDEX = "local-report/index.html"
LOGO = "Aqviro-logo.png"
# Review all four inputs together before changing these pins.
PINS = {
    LOGO: "f8cd5dfd009ae7ff0e750ccd52752d7d7798b378aee7e02d15bca3af1d1f4014",
    INDEX: "1fc05966e37ad2243077af2f9cd5d96fd114b8a21566172f5297f68f7c03cdb6",
    "local-report/report.css": "6349bce7a6aa82d4b1888b77579924e8a7ef3b36c5385310b57fcac133dbbeed",
    "local-report/report.js": "5b85641507a3a161eb4734c48034a18c57028e6a07b7c1bbe13da5cc9731eae6",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def assets(root=WEB):
    inputs = {}
    for name, pin in PINS.items():
        path = root / name
        if path.is_symlink() or path.stat().st_size > 1024 * 1024:
            raise ValueError(name)
        data = path.read_bytes()
        if name != LOGO:
            data = data.replace(b"\r\n", b"\n")
        if digest(data) != pin:
            raise ValueError(f"Unreviewed input: {name}")
        inputs[name] = data
    html = inputs.pop(INDEX).decode()
    files = {}
    for name, data in inputs.items():
        path = Path(name)
        versioned = f"{path.stem}.{digest(data)}{path.suffix}"
        files[path.with_name(versioned).as_posix()] = data
        attr = f'"{versioned}"'
        if name != LOGO:
            sri = base64.b64encode(hashlib.sha256(data).digest()).decode()
            attr += f' integrity="sha256-{sri}"'
        else:
            attr = f'"../{versioned}"'
        html = html.replace(f'"{path.name}"' if name != LOGO else f'"../{LOGO}"', attr)
    files[INDEX] = html.encode()
    return files


def archive(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as z:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, data)
    return out.getvalue()


def verify(path, expected):
    # Compare the entire canonical ZIP including directory, comments and trailing bytes.
    if path.stat().st_size != len(expected) or path.read_bytes() != expected:
        raise ValueError("Bundle differs from the reviewed build")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("build", "verify", "smoke"))
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    files = assets()
    expected = archive(files)
    if args.mode == "build":
        with args.bundle.open("xb") as out:
            out.write(expected)
    verify(args.bundle, expected)
    for name, data in sorted(files.items()):
        print(digest(data), name)
    print(digest(expected), "ZIP", flush=True)
    if args.mode == "smoke":
        with tempfile.TemporaryDirectory() as temp:
            with zipfile.ZipFile(io.BytesIO(expected)) as z:
                z.extractall(temp)
            subprocess.run(["node", str(Path(__file__).with_name("local_report_smoke.cjs")), temp], check=True)


if __name__ == "__main__":
    main()
