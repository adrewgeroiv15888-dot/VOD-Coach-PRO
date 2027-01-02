from vodcoach.analyzers.tactics import tactical_episodes


def frame(sid, tick, x, y=0, seen=None, side="CT"):
    return {
        "round": 1,
        "tick": tick,
        "steamid": sid,
        "side": side,
        "x": x,
        "y": y,
        "z": 0,
        "is_alive": True,
        "spotted_by": seen,
    }


def match():
    return {
        "steamid": "p",
        "tick_rate": 64,
        "rounds": [
            {
                "round": 1,
                "start_tick": 0,
                "freeze_end_tick": 64,
                "end_tick": 512,
                "player_side": "CT",
            }
        ],
        "map_snapshots": [],
    }


def test_spotting_gap_is_not_occlusion_or_missing_samples():
    r = match()
    for t in range(64, 105, 8):
        r["map_snapshots"].extend(
            [
                frame("p", t, 50),
                frame("a", t, 0, 50),
                frame("e", t, 0, 0, ["p", "a"] if t in (64, 104) else [], "T"),
            ]
        )
    r["map_snapshots"].reverse()
    pair, again = tactical_episodes(r)
    assert pair["kind"] == "crossfire" and pair["evidence"]["angle_deg"] == 90
    assert again["kind"] == "recontact" and again["evidence"]["previous_tick"] == 64
    for p in r["map_snapshots"]:
        if p["tick"] == 80:
            p["spotted_by"] = None
    assert [x["kind"] for x in tactical_episodes(r)] == ["crossfire"]
    r["map_snapshots"] = [p for p in r["map_snapshots"] if p["tick"] not in (80, 88)]
    assert len(tactical_episodes(r)) == 1


def test_support_uses_only_pre_death_frame_and_trade_in_same_round():
    r = match()
    r["map_snapshots"] = [
        frame("p", 96, 0),
        frame("a", 96, 300, 400),
        frame("e", 96, 100, side="T"),
        frame("a", 101, 0),
    ]
    r["kills"] = [
        {
            "round": 1,
            "tick": 100,
            "attacker": "e",
            "victim": "p",
            "attacker_side": "T",
            "victim_side": "CT",
        },
        {
            "round": 1,
            "tick": 164,
            "attacker": "a",
            "victim": "e",
            "attacker_side": "CT",
            "victim_side": "T",
        },
    ]
    (row,) = tactical_episodes(r)
    assert row["evidence"]["distance"] == 500 and row["evidence"]["trade_s"] == 1
    assert row["evidence"]["spotted"] is None
    assert row["start"] == 64 and row["end"] == 420
    r["kills"][1]["round"] = 2
    assert "trade_s" not in tactical_episodes(r)[0]["evidence"]
    r["kills"][0]["tick"] = 130
    assert tactical_episodes(r) == []


def test_rotation_requires_continuous_ct_samples_and_a_real_plant():
    r = match()
    r["bomb_events"] = [
        {"event_type": "planted", "round": 1, "tick": 80, "x": 10, "y": 0, "z": 0}
    ]
    r["map_snapshots"] = [frame("p", t, 1610 - (t - 80) * 4) for t in range(80, 329, 8)]
    (row,) = tactical_episodes(r)
    assert row["kind"] == "rotation" and row["tick"] == 312
    assert row["evidence"]["plant_tick"] == 80 and row["end"] == 512
    r["map_snapshots"] = [p for p in r["map_snapshots"] if p["tick"] not in (160, 168)]
    assert tactical_episodes(r) == []


def test_flash_records_coincidence_not_an_assist():
    r = match()
    r["map_snapshots"] = [frame("p", 100, 0), frame("e", 100, 100, side="T")]
    r["blind_events"] = [
        {
            "round": 1,
            "tick": 100,
            "fields": {"attacker_steamid": "p", "victim_steamid": "e", "duration": 1},
        }
    ]
    r["kills"] = [
        {
            "round": 1,
            "tick": 130,
            "attacker": "a",
            "victim": "e",
            "attacker_side": "CT",
            "victim_side": "T",
        }
    ]
    (row,) = tactical_episodes(r)
    assert row["kind"] == "flash" and row["evidence"]["kill_tick"] == 130
    r["kills"][0]["tick"] = 165
    assert tactical_episodes(r)[0]["evidence"]["kill_tick"] is None


def test_no_advantage_with_incomplete_roster_or_same_tick_trade():
    r = match()
    r["map_snapshots"] = [
        frame(s, 96, 10 * i, side="CT" if i < 5 else "T")
        for i, s in enumerate("pabcdefghj")
    ]
    r["map_snapshots"][-1]["is_alive"] = False
    r["kills"] = [
        {
            "round": 1,
            "tick": 100,
            "attacker": "e",
            "victim": "a",
            "attacker_side": "T",
            "victim_side": "CT",
        }
    ]
    assert tactical_episodes(r)[0]["kind"] == "parity"
    r["kills"].append(
        {
            "round": 1,
            "tick": 100,
            "attacker": "b",
            "victim": "e",
            "attacker_side": "CT",
            "victim_side": "T",
        }
    )
    assert tactical_episodes(r) == []
    r["kills"].pop()
    r["map_snapshots"].pop()
    assert tactical_episodes(r) == []


def test_vertical_separation_delays_proximity_and_preserves_height_sign():
    r = match()
    r["bomb_events"] = [
        {"event_type": "planted", "round": 1, "tick": 80, "x": 10, "y": 0, "z": 300}
    ]
    r["map_snapshots"] = [
        dict(frame("p", t, 1610 - (t - 80) * 4), z=0) for t in range(80, 337, 8)
    ]
    (row,) = tactical_episodes(r)
    assert row["kind"] == "rotation" and row["tick"] == 328
    assert row["evidence"]["vertical_delta"] == -300


def blind(tick=100, target="e", duration=1.125):
    return {
        "round": 1,
        "tick": tick,
        "fields": {
            "attacker_steamid": "p",
            "victim_steamid": target,
            "duration": duration,
        },
    }


def test_flash_after_thrower_dies_keeps_event_without_dead_player_context():
    r = match()
    r["blind_events"] = [blind()]
    r["kills"] = [{"round": 1, "tick": 98, "victim": "p"}]
    for thrower in (
        [],
        [dict(frame("p", 96, 0), active_weapon="AWP", flash_active=True)],
        [dict(frame("p", 96, 0), is_alive=False, money=300)],
    ):
        r["map_snapshots"] = [frame("e", 96, 200, side="T"), *thrower]
        (row,) = tactical_episodes(r)
        assert row["participants"] == ["p", "e"] and row["side"] == "CT"
        assert row["evidence"] == {
            "sample_tick": 96,
            "thrower": "p",
            "victim": "e",
            "victim_side": "T",
            "duration_s": 1.125,
            "friendly": False,
            "kill_tick": None,
        }
        assert all(
            row["context"][k] is None for k in ("weapon", "flash_active", "money")
        )


def test_friendly_flash_and_unknown_telemetry():
    r = match()
    r["blind_events"] = [blind()]
    r["map_snapshots"] = [frame("e", 100, 0)]
    (row,) = tactical_episodes(r)
    assert row["evidence"]["friendly"] is True
    assert row["evidence"]["victim_side"] == "CT"
    for frames in ([], [frame("e", 70, 0)], [frame("e", 101, 0)]):
        r["map_snapshots"] = frames
        (row,) = tactical_episodes(r)
        assert row["evidence"]["friendly"] is None
        assert row["evidence"]["sample_tick"] is None
        assert "соперник" not in row["title"]


def test_blind_event_boundaries_and_invalid_attribution():
    r = match()
    r["blind_events"] = [
        blind(63),
        blind(64),
        blind(512),
        blind(513),
        dict(blind(), round=2),
        dict(blind(), phase="post"),
        blind(target=""),
        blind(duration=None),
        blind(duration=float("nan")),
        blind(duration=0),
    ]
    other = blind()
    other["fields"]["attacker_steamid"] = "other"
    r["blind_events"].append(other)
    r["kills"] = [
        {
            "round": 2,
            "tick": 513,
            "victim": "e",
            "attacker": "a",
            "attacker_side": "CT",
            "victim_side": "T",
        }
    ]
    first, last = tactical_episodes(r)
    assert first["tick"] == first["start"] == 64
    assert last["tick"] == last["end"] == 512
    assert last["evidence"]["kill_tick"] is None


def test_saved_report_with_missing_flash_is_recomputed(tmp_path):
    import json

    from vodcoach.store import Store

    r = match()
    r.update(
        blind_events=[blind()],
        tactical_episodes=[],
        timeline={},
        decisions=[],
        observations=[],
        postplants=[],
    )
    store = Store(tmp_path / "store.sqlite")
    restored = store._hydrate(json.dumps(r))
    assert restored["tactical_episodes_version"] == 2
    assert restored["tactical_episodes"][0]["evidence"]["victim"] == "e"


def test_trade_probe_before_death_and_smoke_boundaries(monkeypatch):
    from vodcoach.analyzers import trade_line as module

    r = match()
    r["map_name"] = "de_nuke"
    ally = dict(
        frame("a", 96, 0),
        eye=[0, 0, 64],
        view_recorded=True,
        yaw=0,
        pitch=0,
        flash_active=False,
    )
    r["map_snapshots"] = [
        frame("p", 96, 1),
        ally,
        dict(frame("e", 96, 1000, side="T"), eye=[1000, 0, 64]),
    ]
    r["kills"] = [
        {
            "round": 1,
            "tick": 100,
            "attacker": "e",
            "victim": "p",
            "attacker_side": "T",
            "victim_side": "CT",
        }
    ]

    def check():
        return next(
            e["evidence"]["trade_line"]
            for e in tactical_episodes(r)
            if e["kind"] == "support"
        )

    def probe(name, rays):
        assert name == "de_nuke"
        assert rays == [[[0, 64 * 0.0254, 0], [0, 64 * 0.0254, 1000 * 0.0254]]]
        return "export", [False]

    monkeypatch.setattr(module, "probe", probe)
    smoke = {
        "round": 1,
        "tick": 96,
        "estimated_end": 110,
        "radius": 200,
        "center": [500, 0, 64],
    }
    r["smoke_effects"] = [
        dict(smoke, round=2),
        dict(smoke, tick=97),
        dict(smoke, estimated_end=96),
        dict(smoke, center=[1400, 0, 64]),
    ]
    assert check()["assessment"] == "candidate"
    r["smoke_effects"].append(smoke)
    assert (
        check()["smoke_tick"] == 96 and check()["assessment"] == "possible_constraint"
    )
    r["smoke_effects"] = []
    ally["yaw"] = 180
    assert (
        check()["angle_deg"] == 180 and check()["assessment"] == "possible_constraint"
    )
    ally["yaw"] = 0
    monkeypatch.setattr(module, "probe", lambda *_: ("export", [True]))
    assert (
        check()["geometry"] == "intersection"
        and check()["assessment"] == "possible_constraint"
    )
    monkeypatch.setattr(module, "probe", lambda *_: None)
    assert check()["assessment"] == "unknown"
    ally.pop("eye")
    assert check()["angle_deg"] is None and check()["geometry"] == "unknown"


def test_trade_separates_nearest_from_responder_and_blind_interval(monkeypatch):
    from vodcoach.analyzers import trade_line as module

    r = match()
    r["smoke_effects"] = []
    r["map_snapshots"] = [
        dict(frame(s, 96, x, side=side), eye=[x, 0, 64], view_recorded=True,
             yaw=0, pitch=0, flash_active=False)
        for s, x, side in (("p", 0, "CT"), ("a", 10, "CT"), ("b", 200, "CT"), ("e", 900, "T"))
    ]
    r["kills"] = [
        dict(round=1, tick=100, attacker="e", victim="p", attacker_side="T", victim_side="CT"),
        dict(round=1, tick=120, attacker="b", victim="e", attacker_side="CT", victim_side="T"),
    ]
    monkeypatch.setattr(module, "probe", lambda name, rays: ("scene", [ray[0][2] < 1 for ray in rays]))

    def facts():
        return next(e["evidence"] for e in tactical_episodes(r) if e["kind"] == "support")

    f = facts()
    assert f["nearest"] == f["trade_line"]["ally"] == "a"
    assert f["trade_line"]["geometry"] == "intersection"
    assert f["trader"] == f["other_trade_lines"][0]["ally"] == "b"
    assert f["other_trade_lines"][0]["assessment"] == "candidate"
    blind = dict(round=1, tick=99, fields=dict(victim_steamid="b", duration=1))
    r["blind_events"] = [blind]
    line = facts()["other_trade_lines"][0]
    assert line["flash"] is False and line["blind_tick"] == 99
    assert line["assessment"] == "possible_constraint"
    r["blind_events"] = [dict(blind, end_tick=100)]
    assert "blind_tick" not in facts()["other_trade_lines"][0]
    r["blind_events"] = [dict(blind, end_tick=101)]
    assert facts()["other_trade_lines"][0]["blind_tick"] == 99
    r["blind_events"] = [dict(blind, tick=101), dict(blind, round=2),
                         dict(blind, tick=96, fields=dict(victim_steamid="b", duration=4/64))]
    assert facts()["other_trade_lines"][0]["assessment"] == "candidate"
    r["map_snapshots"].pop(2)
    assert facts()["trader"] == "b" and "other_trade_lines" not in facts()


def test_trade_does_not_infer_clear_smoke_from_missing_or_invalid_data(monkeypatch):
    from vodcoach.analyzers import trade_line as module

    monkeypatch.setattr(module, "probe", lambda *_: ("scene", [False]))
    ally = dict(eye=[0, 0, 64], view_recorded=True, yaw=0, pitch=0, flash_active=False)
    for effects in (None, [dict(round=1, tick=70, estimated_end=130, center=[10, 0, 64])]):
        line = module.trade_line(ally, {"eye": [100, 0, 64]}, effects, 1, 96)
        module.assess({}, [{"evidence": {"trade_line": line}}])
        assert line["geometry"] == "no_hit_partial"
        assert not line["smoke_checked"] and line["assessment"] == "unknown"


def test_through_smoke_is_a_kill_fact_not_visibility():
    r = match()
    r["map_snapshots"] = [frame("p", 96, 0), frame("e", 96, 100, side="T")]
    r["kills"] = [dict(round=1, tick=100, attacker="e", victim="p",
                       attacker_side="T", victim_side="CT", thrusmoke=True)]
    for effects in (None, [], [{"round": 1, "tick": 80, "estimated_end": 120,
                               "radius": 200, "center": [1000, 0, 0]}]):
        r["smoke_effects"] = effects
        episode = next(e for e in tactical_episodes(r) if e["kind"] == "support")
        facts = episode["evidence"]
        assert (episode["round"], episode["tick"], episode["player"]) == (1, 100, "p")
        assert facts["source"] == "kills" and facts["sample_tick"] == 96
        assert facts["through_smoke"] and facts["visibility"] == "unknown"
