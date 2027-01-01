"""Exercise the frozen app's extractor over loopback with an original silent fixture."""
import base64
import io
import json
import re
import struct
import sys
import tempfile
import urllib.error
import urllib.request
import wave
import zlib
from pathlib import Path


# Synthetic VPK names only. Each allowed entry references the same generated silence.
SAMPLES = {
    "step": "player/footsteps/concrete1",
    "glock": "weapons/glock18/glock_02",
    "galilar": "weapons/galilar/galil_01",
    "usp": "weapons/usp/usp_unsilenced_02",
    "usps": "weapons/usp/usp_03",
    "m4a1": "weapons/m4a1/m4a1_04",
    "m4a4": "weapons/m4a1/m4a1_02",
    "m4a1s": "weapons/m4a1/m4a1_silencer_01",
    "hegrenade": "weapons/hegrenade/hegrenade_detonate_02",
}


def make_game(root):
    game = root / "game/csgo"
    (game / "maps").mkdir(parents=True)
    (game / "maps/de_mirage.vpk").touch()  # installation marker only, no scene export
    (game / "gameinfo.gi").touch()

    # Source 2 v4 PCM16 mono. The streaming tail is outside the resource header size.
    pcm = bytes(4410 * 2)
    data = struct.pack("<HBBiIf6Ii", 44100, 0, 1, -1, 4410, 0.1, 0, 0, 0, len(pcm), 0, 0, 0)
    resource = struct.pack("<IHHII4sII", 28 + len(data), 12, 4, 8, 1, b"DATA", 8, len(data)) + data + pcm
    # Split VPK v2. Reading the index alone cannot produce the expected WAV.
    # The first Glock entry is a decoy with no sound. Only Single (02) is valid.
    entry = struct.pack("<IHHIIH", zlib.crc32(resource), 0, 1, 0, len(resource), 65535)
    decoy = struct.pack("<IHHIIH", zlib.crc32(b"x"), 0, 1, len(resource), 1, 65535)
    folders = {"weapons/glock18": {"glock_01": decoy}}
    for path in SAMPLES.values():
        folder, name = path.rsplit("/", 1)
        folders.setdefault(folder, {})[name] = entry
    tree = bytearray(b"vsnd_c\0")
    for folder, names in folders.items():
        tree.extend(f"sounds/{folder}\0".encode())
        for name, record in names.items():
            tree.extend(name.encode() + b"\0" + record)
        tree.append(0)
    tree.extend(bytes(2))
    (game / "pak01_dir.vpk").write_bytes(struct.pack("<7I", 0x55AA1234, 2, len(tree), 0, 0, 0, 0) + tree)
    part = game / "pak01_001.vpk"
    part.write_bytes(resource + b"x")
    return part, pcm


def smoke(url, root):
    if not re.fullmatch(r"http://127\.0\.0\.1:\d+/", url):
        raise ValueError("Expected a loopback GUI server")
    part, pcm = make_game(root)
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    context = dict(map_name="de_mirage", game_path=str(root))

    def post(route, expected=200, **fields):
        body = {**context, **fields}
        req = urllib.request.Request(url + "api/3d-viewer/" + route, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with client.open(req, timeout=90) as response:
                if response.status != expected:
                    raise AssertionError((route, response.status, expected))
                if route == "effects/cache":
                    assert response.headers.get("Cache-Control") == "no-store"
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if expected != exc.code:
                raise
            return None

    # Read only the server-derived revision. A cold cache must not claim a ready scene.
    cold = post("map?status_only=true")
    assert cold["status"] == "error" and re.fullmatch(r"v4-[0-9a-f]{20}", cold["job_id"])
    context = dict(map_name="de_mirage", map_key=cold["job_id"])  # saved installation
    plan = post("asset-plan", weapons=[], effects=["step"])
    assert plan["identity"] and plan["items"][0]["status"] == "missing"
    job = dict(identity=plan["identity"], extract=True)
    post("agents", 409, map_key="v4-" + "0" * 20, **job)
    agents = post("agents", **job)
    assert agents["available"] is False and not agents["models"]
    inventory = post("viewmodel?inspect_only=true", weapon="awp", **job)
    assert not inventory["cached"] and inventory["source"]["idle"] == "не найден"
    post("effect", 422, weapon="ak47", **job)
    for key in SAMPLES:
        assert post("effect", weapon=key, **job)["status"] == "ready", key
    post("effect", 400, weapon="smoke", **job)
    cached = post("effects/cache", keys=[*SAMPLES, "smoke"])
    # Identical PCM across all nine members, distinct extractor selections.
    tags = {"glock": "glock_02", "usp": "usp_unsilenced_02", "usps": "usp_03"}
    assert set(cached) == {*SAMPLES, "smoke"} and cached["smoke"] == "unsupported"
    for key in SAMPLES:
        assert cached[key] == {"pcm": cached["step"]["pcm"], "source": tags.get(key, "representative")}, key
    with wave.open(io.BytesIO(base64.b64decode(cached["step"]["pcm"], validate=True))) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) == (44100, 1, 2, 4410)
        assert wav.readframes(4410) == pcm
    context.pop("map_key")  # test the shared index identity separately
    part.unlink()
    post("effect", 409, weapon="step", **job)
    assert post("effects/cache", keys=["step"])["step"] == "missing"
    print("Portable cold cache OK: split VPK -> 4410 silent PCM frames (step + 8 groups including Glock 02), missing assets and stale identity rejected")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="Steam Library ") as folder:
        smoke(sys.argv[1], Path(folder).resolve())
