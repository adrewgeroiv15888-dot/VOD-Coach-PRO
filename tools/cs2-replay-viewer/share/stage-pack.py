"""Run from tools/cs2-replay-viewer after the synthetic build. Never glob private data."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import zipfile

src = Path('share')
fixture = Path(subprocess.check_output(['node', 'share/fixture.mjs', '--assets-only'], text=True).strip())
files = {name: (src / name).read_bytes() for name in (
    'staging.mjs', 'access-jwt.mjs', 'windows.mjs', 'worker.mjs', 'access.mjs', 'validate.mjs', 'schema.sql',
    'wrangler.stage.toml', 'stage-check.mjs', 'stage-seed.mjs', 'preflight.mjs')}
files['README.md'] = Path('../../docs/WEB_STAGING.md').read_bytes()
for suffix, digest in [('zqr', '328b40a9d3e65c02554765cd9193c40b2b893545a38ba28ba1980a70891271ce'),
                       ('glb', '1f6c25df9cdd258b43d8b9f46db4b073b5077b927b4c5914e985d0f783998ac3')]:
    name = 'fixture.' + suffix
    files[name] = (fixture / name).read_bytes()
    if hashlib.sha256(files[name]).hexdigest() != digest:
        raise ValueError('Unexpected fixture')
index = 'stage-dist/index.html'
files[index] = (src / index).read_bytes()
assets = re.findall(r'"/(assets/index-[\w-]+\.(?:css|js))"', files[index].decode())
if len(assets) != 2:
    raise ValueError('Unexpected static build')
for asset in assets:
    name = 'stage-dist/' + asset
    files[name] = (src / name).read_bytes()
    if asset.endswith('.js') and hashlib.sha256(files['fixture.zqr']).hexdigest().encode() not in files[name]:
        raise ValueError('Expected synthetic-only client')
with zipfile.ZipFile(sys.argv[1], 'x') as out:
    for name in sorted(files):
        out.writestr(zipfile.ZipInfo(name), files[name], compress_type=zipfile.ZIP_DEFLATED)
