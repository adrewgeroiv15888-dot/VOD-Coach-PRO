import json

from vodcoach.map_assets import get_map_asset, project_world_to_radar, radar_level


def test_map_assets_use_cached_valve_manifest_and_radar(tmp_path):
    root = tmp_path / "assets"
    root.mkdir()
    manifest = {
        "maps": {
            "de_mirage": {
                "hash": "testhash", "display_name": "Mirage",
                "radar_paths": [
                    "https://example.invalid/de_mirage_radar_psd.png",
                    "https://example.invalid/de_mirage_lower_radar_psd.png",
                ],
                "radar_info": {
                    "pos_x": -3230, "pos_y": 1713, "scale": 5.0,
                    "verticalsections": {
                        "lower": {"AltitudeMin": -1000, "AltitudeMax": -5},
                        "default": {"AltitudeMin": -5, "AltitudeMax": 1000},
                    },
                },
            }
        }
    }
    (root / "available.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "de_mirage-testhash.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"test")
    (root / "de_mirage_lower-testhash.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"lower")

    asset = get_map_asset("de_mirage", cache_dir=root)
    lower = get_map_asset("de_mirage", lower=True, cache_dir=root)
    assert asset["display_name"] == "Mirage"
    assert asset["source"] == "cs2-map-icons"
    assert asset["image_path"].read_bytes().endswith(b"test")
    assert lower["image_path"].read_bytes().endswith(b"lower")
    assert asset["has_lower_level"] is True


def test_valve_world_to_radar_transform_and_levels():
    info = {"pos_x": -3230, "pos_y": 1713, "scale": 5.0}
    assert project_world_to_radar(info, -3230, 1713) == (0.0, 0.0)
    assert project_world_to_radar(info, -3230 + 500, 1713 - 250) == (100.0, 50.0)
    sections = {"verticalsections": {"lower": {"AltitudeMin": -100, "AltitudeMax": -5}}}
    assert radar_level(sections, -50) == "lower"
    assert radar_level(sections, 20) == "default"


def test_parallel_radar_downloads_do_not_share_temporary_files(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    import vodcoach.map_assets as assets

    manifest = {
        "maps": {
            "de_test": {
                "hash": "testhash",
                "radar_paths": ["https://example.invalid/radar.png"],
                "radar_info": {"pos_x": 0, "pos_y": 0, "scale": 1},
            }
        }
    }
    (tmp_path / "available.json").write_text(json.dumps(manifest), encoding="utf-8")
    barrier = Barrier(2)

    def download(_url):
        barrier.wait(timeout=5)
        return b"\x89PNG\r\n\x1a\n" + b"radar"

    monkeypatch.setattr(assets, "_read_url", download)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(assets.get_map_asset, "de_test", cache_dir=tmp_path) for _ in range(2)]
        results = [future.result(timeout=10) for future in futures]
    assert results[0]["image_path"] == results[1]["image_path"]
    assert results[0]["image_path"].read_bytes().endswith(b"radar")
    assert not list(tmp_path.glob("*.tmp"))


def test_expired_catalogue_uses_exact_local_revision_before_refresh(tmp_path, monkeypatch):
    import base64
    import os
    import time

    import pytest

    from vodcoach import map_assets as assets

    item = {"hash": "r1", "radar_paths": [assets.MANIFEST_URL.replace("data/available.json",
                                                                      "images/radars/de_test_radar.png")],
            "radar_info": {"pos_x": -12, "pos_y": 32, "scale": 2}}
    index = tmp_path / "available.json"

    def expire():
        index.write_text(json.dumps({"maps": {"de_test": item}}), encoding="utf-8")
        old = time.time() - assets.CACHE_TTL - 10
        os.utime(index, (old, old))

    calls = []

    def offline(url, **kwargs):
        calls.append(url)
        raise OSError("offline")

    monkeypatch.setattr(assets, "_read_url", offline)
    expire()
    image = tmp_path / "de_test-r1.png"
    # Synthetic 1x1 PNG, no map artwork.
    image.write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
    hit = get_map_asset("de_test", cache_dir=tmp_path)
    assert assets.read_radar_png(hit) == image.read_bytes()
    assert project_world_to_radar(hit["transform"], 0, 30) == (6, 1)
    assert not calls
    pinned = tmp_path / "de_mirage-0440429f.png"
    pinned.write_bytes(image.read_bytes())
    with pytest.raises(assets.MapAssetError, match="калибровка"):
        assets.read_radar_png(dict(hit, image_path=pinned, map="de_mirage",
                                   url=hit["url"].replace("de_test", "de_mirage"),
                                   transform={"pos_x": -3230, "pos_y": 1713, "scale": 5}))
    image.write_bytes(b"broken")
    with pytest.raises(assets.MapAssetError, match="PNG"):
        assets.read_radar_png(hit)
    with pytest.raises(assets.MapAssetError, match="Источник"):
        assets.read_radar_png(dict(hit, map="de_other"))
    item["hash"] = "r2"
    expire()
    with pytest.raises(assets.MapAssetUnavailable):
        get_map_asset("de_test", cache_dir=tmp_path)
    assert calls == [assets.MANIFEST_URL, item["radar_paths"][0]]
