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
        map_assets._read_url("https://assets.invalid/map.png", max_bytes=8)
