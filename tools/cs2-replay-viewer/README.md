# Embedded CS2 3D Replay engine

The replay parser, protobuf schema, Three.js replay scene, camera controls and equipment icon mapping in this folder are adapted from **CS2 Replay Viewer** by CliptionCode.

- Upstream: https://github.com/CliptionCode/CS2-Replay-Viewer
- Upstream version used: 0.2.6 (MIT)
- License: ../cs2-replay-viewer-upstream/LICENSE
- Parser: Go + demoinfocs-golang v5
- 3D map extraction: ValveResourceFormat CLI 21.2 (separately licensed; notices are bundled by the provisioning script)
- Map assets are extracted from the user's own local Counter-Strike 2 installation and cached locally.

The embedded frontend is built from `frontend/` into `vodcoach/web/3d-viewer/`. The Windows build provisions the Go parser and Source 2 extractor before running PyInstaller.


## Visual rendering modes

The embedded viewer now opens in **CS2 visual mode** by default. This mode preserves the GLTF map's original PBR materials and lighting textures, uses ACES filmic tone mapping, hemisphere and directional lighting, and soft directional shadows. The toolbar's **Режим CS2** button switches to the simplified analytical material mode when higher contrast is more useful for tactical review.

The map and agent assets are exported locally from the user's installed CS2 content by the Source 2 asset pipeline. The viewer does not launch the CS2 executable or display a separate game window.

This is a higher-fidelity WebGL reconstruction, not Valve's Source 2 renderer: exact shader parity, volumetric smoke/fire, particles, decals, weapon viewmodels, and all map-specific post-processing are not guaranteed. Visual fidelity depends on the assets and material channels available from the local export.


## Replay scene effects and fidelity notes

The visual renderer uses the map GLTF's exported PBR materials, lighting textures and alpha channels. The embedded scene adds tone mapping, hemisphere/directional illumination and soft shadows. CS2 agent models are exported from the user's local `pak01_dir.vpk`; CT and T exports are loaded independently, so one missing model does not block the other side.

Grenade effects are reconstructed on the replay timeline: smoke uses a soft layered alpha volume, incendiary grenades use a procedural fire decal, and HE/flash events use short-lived impact visuals. Recorded weapon-fire events produce tick-synchronized muzzle flashes. These are replay approximations, not Valve's original particle systems or shader implementations. The DEM parser does not expose a complete per-bullet world trajectory, so the viewer deliberately does not invent bullet tracers or impact paths.


Agent exports now explicitly resolve dependencies against the local `game/csgo` search path. The exporter first requests the documented third-person body/glove mesh groups, validates that the result is a real GLB containing mesh geometry, and falls back to a complete model export if the filtered export is empty. This avoids shipping a broken/empty agent asset and reduces the chance of including first-person-only geometry.


The default scene is kept visually clean: floating names, health bars, weapon labels and dropped-equipment markers are hidden. Enable **Метки анализа** in the toolbar to show those tactical overlays; sight lines remain a separate toggle.
