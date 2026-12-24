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
