# Embedded CS2 3D Replay engine

The replay parser, protobuf schema, Three.js replay scene, camera controls and equipment icon mapping in this folder are adapted from **CS2 Replay Viewer** by CliptionCode.

- Upstream: https://github.com/CliptionCode/CS2-Replay-Viewer
- Upstream version used: 0.2.6 (MIT)
- License: ../cs2-replay-viewer-upstream/LICENSE
- Parser: Go + demoinfocs-golang v5
- 3D map extraction: ValveResourceFormat CLI 21.2 (separately licensed; notices are bundled by the provisioning script)
- Map assets are extracted from the user's own local Counter-Strike 2 installation and cached locally.

The embedded frontend is built from `frontend/` into `vodcoach/web/3d-viewer/`. The Windows build provisions the Go parser and Source 2 extractor before running PyInstaller.
