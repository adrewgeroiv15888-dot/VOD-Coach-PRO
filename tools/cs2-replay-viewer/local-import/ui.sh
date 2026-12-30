set -eu
cp index.html local.css ../frontend/share/review.css dist/
../frontend/node_modules/.bin/esbuild replay.mjs --bundle --format=iife --global-name=LocalV2 --outfile=dist/worker.js
cat worker.js >>dist/worker.js
../frontend/node_modules/.bin/esbuild app.js --bundle --format=esm --outfile=dist/app.js
