"""Local staging only. No Cloudflare config, account, credentials or upload."""
import hashlib
import json
import sys
from pathlib import Path

from vodcoach.offline_replay import NAME, SHA256, SIZE, checked_page

HERE = Path(__file__).resolve().parent


def build(directory: Path) -> None:
    page = checked_page(HERE.parent / "local-import" / "dist" / NAME)
    csp = page.split(b'http-equiv="Content-Security-Policy" content="', 1)[1].split(b'"', 1)[0].decode("ascii")
    if SIZE > 25 * 1024**2 or not {"default-src 'none'", "form-action 'none'", "base-uri 'none'",
                                "connect-src blob:", "worker-src blob:"}.issubset(csp.split("; ")):
        raise ValueError("Unsupported standalone policy")
    pin = json.dumps(dict(size=SIZE, sha256=SHA256, csp=csp), separators=(",", ":"))
    entry = "import {gate} from './private-replay/gate.mjs';\nconst pin=" + pin + ";\n"
    entry += "export default {fetch(req,env){return gate(req,env,pin)}};\n"
    files = {
        "entry.mjs": entry.encode(),
        "private-replay/gate.mjs": (HERE / "gate.mjs").read_bytes(),
        "share/access-jwt.mjs": (HERE.parent / "share/access-jwt.mjs").read_bytes(),
        "assets/shell.bin": page,
    }
    directory.mkdir(mode=0o700)
    for name, data in files.items():
        path = directory / name
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
        print(hashlib.sha256(data).hexdigest(), name)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
