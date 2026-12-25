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
