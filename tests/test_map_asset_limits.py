import pytest

from vodcoach import map_assets


class _OversizedResponse:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        return b"x" * size


def test_remote_map_asset_reads_are_size_bounded(monkeypatch):
    monkeypatch.setattr(map_assets, "urlopen", lambda *_args, **_kwargs: _OversizedResponse())
    with pytest.raises(map_assets.MapAssetError, match="превышает допустимый размер"):
        map_assets._read_url("https://raw.githubusercontent.com/MurkyYT/cs2-map-icons/main/images/radars/de_mirage_radar_psd.png", max_bytes=8)


def test_remote_map_asset_rejects_non_allowlisted_hosts(monkeypatch):
    def unexpected_request(*_args, **_kwargs):
        raise AssertionError("network request must not be made for an untrusted host")

    monkeypatch.setattr(map_assets, "urlopen", unexpected_request)
    with pytest.raises(map_assets.MapAssetError, match="разрешённый HTTPS-каталог"):
        map_assets._read_url("https://127.0.0.1/private")


def test_manifest_hash_cannot_escape_map_asset_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(
        map_assets,
        "load_manifest",
        lambda _root: {
            "maps": {
                "de_mirage": {
                    "hash": "../../outside",
                    "radar_info": {"pos_x": 0, "pos_y": 0, "scale": 1},
                    "radar_paths": [
                        "https://raw.githubusercontent.com/MurkyYT/cs2-map-icons/main/images/radars/de_mirage_radar_psd.png"
                    ],
                }
            }
        },
    )
    with pytest.raises(map_assets.MapAssetError, match="Некорректный идентификатор"):
        map_assets.get_map_asset("de_mirage", cache_dir=tmp_path)
