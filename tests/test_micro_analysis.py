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


def test_engine_builds_tick_and_position_linked_error_timeline():
    from vodcoach.models import Evidence, Finding, Level

    match = make(1, [], {1: "T"})
    match.map_snapshots = [
        {"round": 1, "tick": 1100, "steamid": "1", "x": 125.0, "y": -40.0,
         "z": 12.0, "yaw": 90.0, "is_alive": True},
    ]
    match.micro_frames = [
        {"round": 1, "tick": 1100, "steamid": "1", "velocity_x": 120.0,
         "velocity_y": 0.0, "velocity_known": True},
        {"round": 1, "tick": 1102, "steamid": "1", "velocity_x": 120.0,
         "velocity_y": 0.0, "velocity_known": True},
    ]
    match.shot_events = [
        {"round": 1, "tick": 1102, "fields": {"steamid": "1", "weapon": "ak47",
         "x": 125.0, "y": -40.0, "z": 12.0,
         "has_eye_position": True, "eye_x": 126.0, "eye_y": -41.0, "eye_z": 64.0}},
    ]
    match.kills = []
    finding = Finding(
        key="test_error", title="Тестовая ошибка", level=Level.CONCLUSION,
        confidence=0.9, summary="Подтверждённый статистический сигнал.",
        category="mechanics", evidence=[Evidence(1, 1102, 1.59, "Эпизод")],
        severity=0.8, is_issue=True,
    )
    from vodcoach.evidence_timeline import build_evidence_timeline
    timeline = build_evidence_timeline(match, "1", [finding], {}, {"shots": []})
    assert timeline
    item = next(row for row in timeline if row["source"] == "finding")
    assert item["tick"] == 1102 and item["round"] == 1
    assert item["position"]["x"] == 126.0
    assert item["position"]["source"] == "shot_eye_position"
    assert item["position"]["source_tick"] == 1102
    assert item["replay"]["steamid"] == "1"

    # The same pipeline must be wired into the public AnalysisResult, not just
    # callable as a helper in isolation.
    integrated = analyze(match, "1").to_dict()
    assert "error_timeline" in integrated
    shot_signal = next(row for row in integrated["error_timeline"]
                       if row["source"] == "micro_telemetry")
    assert shot_signal["tick"] == 1102
    assert shot_signal["position"]["source"] == "shot_eye_position"
    assert shot_signal["position"]["x"] == 126.0
    assert shot_signal["time_in_round"] == 1.594
    assert shot_signal["map_name"] == match.map_name
