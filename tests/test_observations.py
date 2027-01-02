from vodcoach.analyzers.observations import observations


def test_awp_fresh_samples_do_not_cross_death_or_round():
    def frame(tick, x, number=1):
        return {
            "tick": tick,
            "round": number,
            "steamid": "p",
            "is_alive": True,
            "x": x,
            "y": 0,
            "inventory": "AWP, Smoke Grenade, Flashbang",
        }

    report = {
        "steamid": "p",
        "tick_rate": 64,
        "rounds": [{"round": 1, "start_tick": 0, "end_tick": 500}],
        "map_snapshots": [frame(228, 145), frame(100, 45), frame(229, 700, 2)],
        "shot_events": [
            {
                "round": 1,
                "tick": 100,
                "fields": {"steamid": "p", "weapon": "weapon_awp"},
            }
        ],
    }
    (shot,) = observations(report)
    assert shot["distance_xy"] == 100 and shot["elapsed"] == 2
    report["kills"] = [{"tick": 105, "round": 1, "victim": "p"}]
    shot, inventory = observations(report)
    assert "distance_xy" not in shot and inventory["grenades"] == [
        "Smoke Grenade",
        "Flashbang",
    ]
    report["kills"][0]["tick"] = 120
    assert len(observations(report)) == 1


def test_only_selected_player_events_within_round():
    report = {
        "steamid": "p",
        "tick_rate": 128,
        "rounds": [{"round": 3, "start_tick": 100, "end_tick": 300}],
        "bomb_events": [
            {"round": 3, "tick": 200, "player_steamid": "p", "event_type": "planted"},
            {
                "round": 3,
                "tick": 250,
                "player_steamid": "other",
                "event_type": "defused",
            },
        ],
        "grenade_trajectories": [
            {
                "round": 3,
                "thrower_steamid": "p",
                "type": "flashbang",
                "start_tick": t,
                "points": [{"x": 30}],
            }
            for t in (80, 160, 301)
        ],
    }
    assert [r["kind"] for r in observations(report)] == ["throw", "planted"]


def test_postplants_ignore_stale_frames_friendly_damage_and_duplicate_events():
    from vodcoach.analyzers.observations import postplants

    plant = {"round": 1, "tick": 100, "event_type": "planted", "site": "B"}
    frame = {
        "round": 1,
        "tick": 90,
        "side": "CT",
        "is_alive": True,
        "has_defuser": True,
    }
    hit = {
        "attacker_steamid": "p",
        "victim_steamid": "v",
        "attacker_side": "CT",
        "dmg_health": 7,
    }
    report = {
        "steamid": "p",
        "tick_rate": 64,
        "rounds": [
            {
                "round": 1,
                "start_tick": 50,
                "end_tick": 250,
                "player_side": "CT",
                "won": True,
            }
        ],
        "bomb_events": [
            plant,
            plant,
            dict(plant, tick=280),
            dict(plant, tick=200, player_steamid="p", event_type="defuse_start"),
        ],
        "map_snapshots": [dict(frame, steamid=s) for s in "pabcd"]
        + [dict(frame, tick=102, steamid="p")],
        "damage_events": [
            {"round": 1, "tick": t, "fields": dict(hit, victim_side=side)}
            for t, side in [(90, "T"), (110, "CT"), (164, "T"), (260, "T")]
        ],
    }
    (row,) = postplants(report)
    assert row["first_damage_s"] == 1 and row["ct"] == 5 and row["t"] is None
    assert row["kit"] and row["defuse_starts"] == 1 and row["sample_tick"] == 90
    report["kills"] = [{"round": 1, "tick": 99, "victim": "p"}]
    (row,) = postplants(report)
    assert not row["alive"] and row["ct"] == 4 and row["first_damage_s"] is None
    report.update(kills=[], map_snapshots=[dict(frame, tick=51, steamid="p")])
    assert postplants(report)[0]["alive"] is None
