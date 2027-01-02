set -eu
(cd ../backend; GOOS=js GOARCH=wasm go list -deps -f '{{if .Module}}{{if not .Module.Main}}{{.Module.Path}} {{.Module.Version}} {{.Module.Dir}}{{end}}{{end}}' ./parser) |
sort -u | while read -r name version dir; do
  test -n "$name" || continue
  echo "$name $version"
  cat "$dir"/LICENSE*
  echo
done > dist/licenses.txt
test -s dist/licenses.txt
cat ../frontend/node_modules/three/LICENSE >>dist/licenses.txt
