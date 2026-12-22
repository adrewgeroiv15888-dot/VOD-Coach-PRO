from conftest import make

from vodcoach.analyzers.micro import build_micro_analysis
from vodcoach.engine import analyze


def test_micro_analysis_flags_measured_moving_shots_and_groups_cadence():
    match = make(1, [], {1: "T"})
    match.micro_frames = [
        {"round": 1, "tick": 100, "steamid": "1", "velocity_x": 100, "velocity_y": 0},
        {"round": 1, "tick": 140, "steamid": "1", "velocity_x": 100, "velocity_y": 0},
        {"round": 1, "tick": 148, "steamid": "1", "velocity_x": 0, "velocity_y": 0},
    ]
    match.shot_events = [
        {"round": 1, "tick": 102, "fields": {"steamid": "1", "weapon": "ak47"}},
        {"round": 1, "tick": 104, "fields": {"steamid": "1", "weapon": "ak47"}},
        {"round": 1, "tick": 150, "fields": {"steamid": "1", "weapon": "ak47"}},
        {"round": 1, "tick": 160, "fields": {"steamid": "2", "weapon": "ak47"}},
    ]

    result = build_micro_analysis(match, "1")
    assert result["available"] is True
    assert result["summary"]["shots"] == 3
    assert result["summary"]["moving_shots"] == 2
    assert result["summary"]["moving_shot_pct"] == 66.7
    assert [row["mode_observed"] for row in result["sequences"]] == ["short_burst", "tap"]
    assert result["shots"][0]["sample_quality"] == "nearby"
    assert result["shots"][2]["braking_before_shot"] is True
    assert result["summary"]["shots_with_observed_braking"] == 1
    assert "не доказывают" in result["limitations"][2]


def test_micro_analysis_does_not_invent_movement_when_velocity_missing():
    match = make(1, [], {1: "T"})
    match.micro_frames = [{"round": 1, "tick": 100, "steamid": "1"}]
    match.shot_events = [
        {"round": 1, "tick": 101, "fields": {"steamid": "1", "weapon": "ak47"}},
    ]
    result = build_micro_analysis(match, "1")
    assert result["summary"]["shots_without_speed"] == 1
    assert result["shots"][0]["moving_at_shot"] is None
    assert result["summary"]["moving_shot_pct"] is None


def test_engine_serializes_micro_analysis():
    match = make(1, [], {1: "T"})
    match.micro_frames = [{"round": 1, "tick": 100, "steamid": "1", "velocity_x": 0, "velocity_y": 0}]
    match.shot_events = [
        {"round": 1, "tick": 101, "fields": {"steamid": "1", "weapon": "ak47"}},
    ]
    result = analyze(match, "1").to_dict()
    assert result["micro_analysis"]["summary"]["shots"] == 1
