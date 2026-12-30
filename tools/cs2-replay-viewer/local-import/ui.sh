set -eu
cp index.html local.css worker.js ../frontend/share/review.css dist/
../frontend/node_modules/.bin/esbuild app.js --bundle --format=esm --outfile=dist/app.js
