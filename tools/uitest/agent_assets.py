"""Verify actual CT/T exports against a running local VOD Coach instance."""
import argparse
import json
from urllib.parse import urljoin
from urllib.request import Request, urlopen


def check(port, game, map_name):
    origin = f"http://127.0.0.1:{port}"
    request = Request(
        origin + "/api/3d-viewer/agents",
        data=json.dumps({"map_name": map_name, "game_path": game}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=1900) as response:
        result = json.load(response)
    for team in ("ct", "t"):
        path = result["models"].get(team)
        assert path and path.startswith("/api/3d-viewer/agents/"), result.get("warnings")
        with urlopen(origin + path, timeout=30) as response:
            header = response.read(20)
            assert header[:4] == b"glTF" and header[16:] == b"JSON"
            doc = json.loads(response.read(int.from_bytes(header[12:16], "little")))
        assert doc["meshes"] and doc["skins"] and doc["images"]
        for image in doc["images"]:
            if "bufferView" in image:
                continue
            url = urljoin(origin + path, image["uri"])
            assert url.startswith(origin + "/api/3d-viewer/agents/")
            with urlopen(url, timeout=30) as response:
                assert response.headers.get_content_type() == "image/png"
                assert response.read(8) == b"\x89PNG\r\n\x1a\n"
        clips = {a["name"].replace("\\", "/").split("/")[-1] for a in doc["animations"]
                 if "viewmodel" not in a["name"].lower() and a.get("channels")}
        assert {"idle_rifle", "idle_crouch_rifle", "run_n_rifle", "walk_n_rifle"} <= clips
        print(team, len(doc["images"]), "images,", len(clips), "world clips")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("game", help="CS2 installation root containing game/csgo")
    parser.add_argument("--map", default="de_mirage")
    args = parser.parse_args()
    check(args.port, args.game, args.map)
