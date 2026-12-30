set -eu
cp index.html local.css ../frontend/share/review.css dist/
../frontend/node_modules/.bin/esbuild replay.mjs --bundle --format=iife --global-name=LocalV2 --outfile=dist/worker.js
cat worker.js >>dist/worker.js
../frontend/node_modules/.bin/esbuild app.js --bundle --format=esm --outfile=dist/app.js
# Inline the approved wordmark once for both offline builds.
python3 - <<'PY'
import base64
from pathlib import Path
page = Path('dist/index.html')
logo = Path('../../../vodcoach/web/Aqviro-logo.png').read_bytes()
page.write_text(page.read_text(encoding='utf8').replace('src="Aqviro-logo.png"',
    'src="data:image/png;base64,' + base64.b64encode(logo).decode() + '"'), encoding='utf8')
PY
