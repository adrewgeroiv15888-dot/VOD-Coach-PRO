"""Run from tools/cs2-replay-viewer. A closed file list, never include working state or deployment config."""
from pathlib import Path
import argparse
import base64
import hashlib
import json
import re
import subprocess
import tempfile
import zipfile

cli = argparse.ArgumentParser(allow_abbrev=False)
cli.add_argument('--update', action='store_true', help='Existing synthetic-v2 only: runtime and pin, no setup files')
cli.add_argument('output')
args = cli.parse_args()
src = Path('share')
paid = src / 'paid'
runtime = ('worker.mjs', 'access.mjs', 'windows.mjs', 'access-jwt.mjs', 'validate.mjs',
           'paid/entry.mjs', 'paid/pin.json')
files = {name: (src / name).read_bytes() for name in runtime}
pin = json.loads(files['paid/pin.json'])
if not args.update:
    files['README.md'] = Path('../../docs/WEB_PAID_SYNTHETIC.md').read_bytes()
    for name in ['schema.sql', 'paid/check.mjs', 'paid/negative.mjs', 'paid/local-auth.mjs',
                 'paid/smoke.mjs', 'paid/wrangler.v2.toml']:
        files[name] = (src / name).read_bytes()
    if b'STAGE_HOST = "closed.invalid"' not in files['paid/wrangler.v2.toml']:
        raise ValueError('Package only the unconfigured template')
with tempfile.TemporaryDirectory() as work:
    subprocess.run(['node', str(paid / 'generate.mjs'), work], check=True)
    if (Path(work) / 'pin.json').read_bytes() != files['paid/pin.json']:
        raise ValueError('Fixture does not reproduce release pin')
    subprocess.run(['node', str(paid / 'check.mjs'), work], check=True)
    if not args.update:
        for name in ['fixture.glb', 'fixture.zq2']:
            files['paid/' + name] = (Path(work) / name).read_bytes()
index = 'paid/dist/index.html'
files[index] = (src / index).read_bytes()
assets = re.findall(r'"/(assets/index-[\w-]+\.(?:css|js))"', files[index].decode())
if sorted(Path(a).suffix for a in assets) != ['.css', '.js']:
    raise ValueError('Unexpected public files')
for name in assets:
    data = (paid / 'dist' / name).read_bytes()
    digest = base64.b64encode(hashlib.sha384(data).digest()).decode('ascii')
    if f'"/{name}" integrity="sha384-{digest}"' not in files[index].decode():
        raise ValueError(f'Asset does not match v2 HTML: {name}')
    if name.endswith('.js') and not all(pin[k].encode() in data for k in ['root', 'file', 'scene']):
        raise ValueError('Build with ZEQUANT_SYNTHETIC=2')
    files['paid/dist/' + name] = data
files['SHA256SUMS'] = ''.join(f'{hashlib.sha256(files[n]).hexdigest()}  {n}\n' for n in sorted(files)).encode()
with zipfile.ZipFile(args.output, 'x') as out:
    for name in sorted(files):
        out.writestr(zipfile.ZipInfo(name), files[name], compress_type=zipfile.ZIP_DEFLATED)
