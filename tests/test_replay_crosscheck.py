import sys
import types
import pytest

from vodcoach.replay_crosscheck import diagnose_demo


def test_demoparser2_reports_tick_density_and_player_motion(tmp_path, monkeypatch):
    demo = tmp_path / "match.dem"
    demo.write_bytes(b"demo")
    rows = [
        {"tick": 100, "steamid": 11, "X": 0.0, "Y": 0.0, "Z": 0.0, "yaw": 0.0, "pitch": 0.0, "health": 100, "is_alive": True},
        {"tick": 101, "steamid": 11, "X": 8.0, "Y": 0.0, "Z": 0.0, "yaw": 1.0, "pitch": 0.0, "health": 100, "is_alive": True},
        {"tick": 100, "steamid": 22, "X": 50.0, "Y": 0.0, "Z": 0.0, "yaw": 0.0, "pitch": 0.0, "health": 100, "is_alive": True},
        {"tick": 101, "steamid": 22, "X": 50.0, "Y": 0.0, "Z": 0.0, "yaw": 0.0, "pitch": 0.0, "health": 100, "is_alive": True},
    ]

    class FakeFrame:
        def to_dict(self, orient):
            assert orient == "records"
            return rows

    class FakeParser:
        def __init__(self, path):
            assert path == str(demo)

        def parse_ticks(self, props):
            assert {"X", "Y", "Z", "yaw", "pitch"}.issubset(set(props))
            return FakeFrame()

    monkeypatch.setitem(sys.modules, "demoparser2", types.SimpleNamespace(DemoParser=FakeParser))
    result = diagnose_demo(demo)

    assert result["engine"] == "demoparser2"
    assert result["frames"] == 4
    assert result["players"] == 2
    assert result["moving_players"] == 1
    assert result["tick_min"] == 100
    assert result["tick_max"] == 101
    assert result["median_tick_gap"] == 1.0


def test_demoparser2_requires_unpacked_demo(tmp_path):
    with pytest.raises(ValueError, match="unpacked .dem"):
        diagnose_demo(tmp_path / "match.dem.zst")
