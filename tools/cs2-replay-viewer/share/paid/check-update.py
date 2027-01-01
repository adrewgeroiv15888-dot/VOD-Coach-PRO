"""Offline check of a synthetic-v2 update against the current clean build."""
import base64
import hashlib
import re
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
page = 'paid/dist/index.html'
expected = {'access-jwt.mjs', 'access.mjs', 'validate.mjs', 'windows.mjs', 'worker.mjs',
            'paid/entry.mjs', 'paid/pin.json', page}
html = (root / page).read_text(encoding='utf-8')
for attr, suffix in [('src', 'js'), ('href', 'css')]:
    matches = re.findall(rf'{attr}="/(assets/index-[\w-]+\.{suffix})" integrity="sha384-([^"]+)"', html)
    if len(matches) != 1:
        raise SystemExit(f'Expected one {suffix} entry with SRI')
    path, digest = matches[0]
    name = 'paid/dist/' + path
    if hashlib.sha384((root / name).read_bytes()).digest() != base64.b64decode(digest, validate=True):
        raise SystemExit(f'Integrity mismatch: {name}')
    expected.add(name)

with zipfile.ZipFile(sys.argv[1]) as archive:
    if sorted(archive.namelist()) != sorted(expected | {'SHA256SUMS'}):
        raise SystemExit('Missing, duplicate or extra update file')
    manifest = bytearray()
    for name in sorted(expected):
        data = (root / name).read_bytes()
        if archive.read(name) != data:
            raise SystemExit(f'Build mismatch: {name}')
        manifest.extend(f'{hashlib.sha256(data).hexdigest()}  {name}\n'.encode())
    if archive.read('SHA256SUMS') != manifest:
        raise SystemExit('Invalid SHA256SUMS')
print('Verified update archive against build, SRI and SHA256SUMS')
