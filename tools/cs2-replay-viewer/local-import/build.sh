#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
root=$(go env GOROOT)
mkdir -p "$work/local/zstd" dist
cp ../backend/go.{mod,sum} "$work/"
cp -r ../backend/{parser,protobuf,serialize} "$work/"
cp *.go "$work/local/"
# Go standard streaming Zstd decoder, no third-party JS or CDN.
for f in "$root"/src/internal/zstd/*.go; do
  [[ "$f" == *_test.go ]] || cp "$f" "$work/local/zstd/"
done
cp "$root/LICENSE" dist/Go-LICENSE.txt
cp "$root/lib/wasm/wasm_exec.js" dist/
out=$work
(cd "$work"; GOOS=js GOARCH=wasm go build -trimpath -ldflags="-s -w" -o "$out/parser.wasm" ./local)
if [[ -n ${REFERENCE:-} ]]; then
 (cd "$work"; go build -o "$REFERENCE" ./local)
fi

node cap.mjs "$work/parser.wasm"
cp "$work/parser.wasm" dist/parser.wasm
bash ui.sh
bash licenses.sh
python3 standalone.py
