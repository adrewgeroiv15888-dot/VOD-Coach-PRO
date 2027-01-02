from vodcoach import cache
from vodcoach.go_parser import _to_match


def _sample():
    return {
        "Header": {"MapName": "de_mirage", "TickRate": 64, "TotalTicks": 300},
        "Rounds": [{"RoundNumber": 1, "StartTick": 100, "EndTick": 200,
                    "FreezetimeEndTick": 120, "WinnerTeam": 3, "EconomyKnown": True,
                    "TeamTEquipmentValue": 800, "TeamCTEquipmentValue": 4500,
                    "TeamTPlayers": 1, "TeamCTPlayers": 1,
                    "PlayerBuys": [
                        {"SteamID": 76561198000000001, "Name": "Alpha", "Team": 2,
                         "Money": 3500, "EquipmentValue": 4200, "Armor": 100,
                         "Helmet": True, "DefuseKit": False, "Weapons": ["ak47", "flashbang"]},
                        {"SteamID": 76561198000000002, "Name": "Bravo", "Team": 3,
                         "Money": 1200, "EquipmentValue": 1800, "Armor": 100,
                         "Helmet": False, "DefuseKit": True, "Weapons": ["m4a1"]},
                    ]}],
        "Players": [
            {"SteamID": 76561198000000001, "Name": "Alpha", "Team": 2,
             "Kills": 1, "Deaths": 0, "ADR": 87.5, "KAST": 100, "TotalDamage": 175,
             "UtilityDamage": 24, "UtilityDamageTaken": 18,
             "UtilityThrows": 3, "UtilityRoundsWithThrows": 2,
             "EnemiesFlashed": 2, "FlashAssists": 1,
             "RoundsPlayed": 1},
            {"SteamID": 76561198000000002, "Name": "Bravo", "Team": 3,
             "Kills": 0, "Deaths": 1, "ADR": 12.5, "KAST": 50, "TotalDamage": 25},
        ],
        "PlayerFrames": [
            {"Tick": 150, "SteamID": 76561198000000001, "X": 10, "Y": 20, "Z": 30,
             "Yaw": 90, "Health": 100, "Armor": 100, "Weapon": "ak47",
             "IsAlive": True, "Team": 2, "Utilities": ["smoke"],
             "VelocityX": 120, "VelocityY": 5, "VelocityZ": 0, "HasVelocity": True, "OnGround": True, "IsDucking": False},
            {"Tick": 150, "SteamID": 76561198000000002, "X": 40, "Y": 50, "Z": 60,
             "Yaw": 180, "Health": 0, "Armor": 0, "Weapon": "m4a1",
             "IsAlive": False, "Team": 3, "Utilities": []},
        ],
        "Kills": [{"Tick": 150, "KillerSteamID": 76561198000000001,
                   "VictimSteamID": 76561198000000002, "Weapon": "ak47",
                   "IsHeadshot": True, "ThroughSmoke": False}],
        "Nades": [{"Tick": 140, "ThrowerSteamID": 76561198000000001,
                   "NadeType": "smoke", "DetonationTick": 160,
                   "Trajectory3D": [{"Tick": 140, "X": 1, "Y": 2, "Z": 3},
                                    {"Tick": 160, "X": 4, "Y": 5, "Z": 6}]}],
        "Flashes": [],
        "ShotEvents": [{"Tick": 145, "PlayerSteamID": 76561198000000001, "Weapon": "weapon_awp", "X": 1, "Y": 2, "Z": 3, "Yaw": 15, "Pitch": -2, "EyeX": 1, "EyeY": 2, "EyeZ": 4, "HasEyePosition": True}],
        "DamageEvents": [{"Tick": 155, "AttackerSteamID": 76561198000000001,
                          "VictimSteamID": 76561198000000002, "Weapon": "ak47",
                          "DamageHealth": 42, "DamageHealthTaken": 35, "DamageArmor": 10}],
    }


def test_go_parser_json_is_normalized_to_shared_match(tmp_path):
    match = _to_match(_sample(), tmp_path / "demo.dem", "match-id")
    assert match.map_name == "de_mirage"
    assert len(match.rounds) == 1
    assert len(match.kills) == 1
    kill = match.kills[0]
    assert (kill.attacker_side, kill.victim_side, kill.weapon, kill.headshot) == ("T", "CT", "ak47", True)
    assert match.player_stats["76561198000000001"]["adr"] == 87.5
    assert match.player_stats["76561198000000001"]["utility_damage"] == 24
    assert match.player_stats["76561198000000001"]["utility_damage_taken"] == 18
    assert match.player_stats["76561198000000001"]["utility_throws"] == 3
    assert match.player_stats["76561198000000001"]["utility_rounds_with_throws"] == 2
    assert match.player_stats["76561198000000001"]["enemies_flashed"] == 2
    assert match.player_stats["76561198000000001"]["flash_assists"] == 1
    assert match.player_stats["76561198000000001"]["rounds_played"] == 1
    assert match.capabilities["positions"] is True
    assert match.map_snapshots[0]["name"] == "Alpha"
    assert match.map_snapshots[1]["name"] == "Bravo"
    assert match.micro_frames[0]["velocity_x"] == 120
    assert match.micro_frames[0]["velocity_known"] is True
    assert match.micro_frames[0]["on_ground"] is True
    assert match.capabilities["grenades"] is True
    assert match.grenade_trajectories[0]["points"][-1]["x"] == 4
    assert match.capabilities["damage_events"] is True
    assert match.damage_events[0]["fields"]["dmg_health"] == 42
    assert match.damage_events[0]["fields"]["dmg_health_taken"] == 35
    assert match.econ[(1, "T")].buy_type == "pistol"
    assert match.econ[(1, "CT")].buy_type == "full"
    assert match.item_events[0]["event"] == "round_buy"
    assert match.item_events[0]["fields"]["steamid"] == "76561198000000001"
    assert match.item_events[0]["fields"]["weapons"] == ["ak47", "flashbang"]
    assert match.item_events[1]["fields"]["side"] == "CT"
    assert match.item_events[1]["fields"]["defuse_kit"] is True
    assert match.capabilities["round_player_buys"] is True
    assert match.capabilities["round_economy"] is True
    assert match.capabilities["shot_events"] is True
    assert match.shot_events[0]["fields"]["yaw"] == 15
    assert match.shot_events[0]["fields"]["pitch"] == -2
    assert match.shot_events[0]["fields"]["has_eye_position"] is True
    assert match.awp_rounds_hint["76561198000000001"] == {1}
    assert match.awp_shots["76561198000000001"][1] == 1


def test_cache_roundtrip_keeps_go_parser_telemetry(tmp_path):
    demo = tmp_path / "demo.dem"
    demo.write_bytes(b"fixture")
    raw = _sample()
    raw.setdefault("Nades", []).append({"NadeType": "smoke", "Tick": 145, "DetonationTick": 145,
                                      "FadeTick": 1297, "EffectRadius": 200, "EndX": 1, "EndY": 2, "EndZ": 3})
    match = _to_match(raw, demo, "match-id")
    cache.save(tmp_path / "cache", str(demo), match)
    loaded = cache.load(tmp_path / "cache", str(demo))
    assert loaded is not None
    assert loaded.smoke_effects == [{"round": 1, "tick": 145, "estimated_end": 1297, "end_source": "estimate",
                                     "radius": 200, "center": [1, 2, 3]}]
    assert loaded.player_stats == match.player_stats
    assert loaded.grenade_trajectories == match.grenade_trajectories
    assert loaded.damage_events == match.damage_events
    assert loaded.shot_events == match.shot_events
    assert loaded.awp_shots == match.awp_shots
    assert loaded.econ == match.econ
    assert loaded.item_events == match.item_events
    assert loaded.map_snapshots == match.map_snapshots
    assert loaded.micro_frames == match.micro_frames


def test_round_lookup_handles_boundaries_and_gaps():
    from pathlib import Path

    from vodcoach.go_parser import _to_match

    data = _sample()
    data["Rounds"] = [
        {"RoundNumber": 1, "StartTick": 100, "EndTick": 200, "FreezetimeEndTick": 120, "WinnerTeam": 3},
        {"RoundNumber": 2, "StartTick": 300, "EndTick": 400, "FreezetimeEndTick": 320, "WinnerTeam": 2},
    ]
    data["PlayerFrames"] = [
        {"Tick": 100, "SteamID": 76561198000000001, "X": 1, "Y": 2, "Z": 3, "Team": 2},
        {"Tick": 200, "SteamID": 76561198000000001, "X": 2, "Y": 3, "Z": 4, "Team": 2},
        {"Tick": 250, "SteamID": 76561198000000001, "X": 3, "Y": 4, "Z": 5, "Team": 2},
        {"Tick": 300, "SteamID": 76561198000000001, "X": 4, "Y": 5, "Z": 6, "Team": 2},
        {"Tick": 400, "SteamID": 76561198000000001, "X": 5, "Y": 6, "Z": 7, "Team": 2},
    ]
    match = _to_match(data, Path("sample.dem"), "round-lookup")
    assert [row["round"] for row in match.map_snapshots] == [1, 1, 2, 2]
    assert [row["tick"] for row in match.map_snapshots] == [100, 200, 300, 400]



def test_all_event_families_use_indexed_round_lookup():
    data = _sample()
    data["Rounds"] = [
        {"RoundNumber": 1, "StartTick": 100, "EndTick": 200, "FreezetimeEndTick": 120, "WinnerTeam": 3},
        {"RoundNumber": 2, "StartTick": 300, "EndTick": 400, "FreezetimeEndTick": 320, "WinnerTeam": 2},
    ]
    data["Kills"] = [
        {"Tick": 150, "KillerSteamID": 76561198000000001, "VictimSteamID": 76561198000000002, "Weapon": "ak47"},
        {"Tick": 250, "KillerSteamID": 76561198000000001, "VictimSteamID": 76561198000000002, "Weapon": "ak47"},
        {"Tick": 350, "KillerSteamID": 76561198000000001, "VictimSteamID": 76561198000000002, "Weapon": "ak47"},
    ]
    data["ShotEvents"].append({"Tick": 350, "PlayerSteamID": 76561198000000001, "Weapon": "ak47"})
    data["Nades"].append({"Tick": 340, "ThrowerSteamID": 76561198000000001, "NadeType": "smoke", "DetonationTick": 360})
    data["Flashes"] = [{"Tick": 355, "PlayerSteamID": 76561198000000002,
                        "AttackerSteamID": 76561198000000001, "DurationSeconds": 1.2, "EndTick": 432}]
    data["DamageEvents"].append({"Tick": 360, "AttackerSteamID": 76561198000000001,
                                 "VictimSteamID": 76561198000000002, "Weapon": "hegrenade",
                                 "DamageHealth": 25, "DamageArmor": 0})

    match = _to_match(data, "sample.dem", "event-rounds")
    assert [item.round for item in match.kills] == [1, 2]
    assert [item.round for item in match.post_round_kills] == [1]
    assert match.shot_events[-1]["round"] == 2
    assert match.grenade_trajectories[-1]["round"] == 2
    assert match.blind_events[-1]["round"] == 2
    assert match.blind_events[-1]["end_tick"] == 432
    assert match.damage_events[-1]["round"] == 2


def test_player_utility_metrics_are_exposed_to_analysis():
    from vodcoach.analyzers.personal import build_personal_stats

    match = _to_match(_sample(), "sample.dem", "utility-stats")
    result = build_personal_stats(match, "76561198000000001")
    utility = result["utility"]
    assert utility["available"] is True
    assert utility["throws"] == 3
    assert utility["rounds_with_throws"] == 2
    assert utility["utility_damage"] == 24
    assert utility["utility_damage_known"] is True
    assert utility["utility_damage_taken"] == 18
    assert utility["utility_damage_taken_known"] is True
    assert utility["enemies_flashed"] == 2
    assert utility["flash_assists"] == 1
    contribution = next(x for x in result["team_contribution"]["players"]
                        if x["steamid"] == "76561198000000001")
    assert contribution["utility_throws"] == 3
    assert contribution["utility_throws_known"] is True
    assert contribution["utility_damage_taken"] == 18
    assert contribution["utility_damage_taken_known"] is True



def test_fallback_adr_uses_player_rounds_and_excludes_friendly_fire():
    from vodcoach.analyzers.personal import build_personal_stats
    from vodcoach.models import Round

    match = _to_match(_sample(), "sample.dem", "adr-fallback")
    sid = "76561198000000001"
    match.player_stats[sid].pop("adr")
    match.rounds.append(Round(num=2, start_tick=300, freeze_end_tick=320,
                              end_tick=400, winner_side="T"))
    match.damage_events.append({
        "event": "player_hurt", "tick": 160, "round": 1,
        "fields": {"attacker_steamid": sid, "victim_steamid": "76561198000000002",
                   "dmg_health": 100, "dmg_health_taken": 100,
                   "attacker_side": "T", "victim_side": "T"},
    })
    result = build_personal_stats(match, sid)
    assert result["adr"] == 42.0
    assert result["damage_total"] == 42.0
    assert result["adr_source"] == "player_hurt"


def test_analysis_snapshots_are_sampled_at_eight_hz_without_losing_side_lookup():
    data = _sample()
    data["PlayerFrames"] = [
        {"Tick": tick, "SteamID": 76561198000000001, "X": tick, "Y": 20, "Z": 30, "Team": 2}
        for tick in range(100, 145, 4)
    ]
    match = _to_match(data, "sample.dem", "sampled-snapshots")
    assert [row["tick"] for row in match.map_snapshots] == [100, 108, 116, 124, 132, 140]
    # Side attribution still has access to the full 16 Hz parser frame stream.
    assert match.kills[0].attacker_side == "T"


def test_player_team_falls_back_to_last_observed_frame_when_final_scoreboard_is_unassigned():
    data = _sample()
    data["Players"][0]["Team"] = 0
    match = _to_match(data, "sample.dem", "team-fallback")
    assert match.players["76561198000000001"]["team"] == "T"


def test_unknown_zero_and_partial_damage_contract():
    from vodcoach.analyzers.personal import build_personal_stats

    data = _sample()
    row = data["Players"][0]
    sid = str(row["SteamID"])
    for key in ("ADR", "TotalDamage", "UtilityDamage"):
        del row[key]
    data["DamageEvents"] = []
    data["PlayerFrames"][0].pop("Armor")

    def read():
        match = _to_match(data.copy(), "sample.dem", "stats-contract")
        assert match.map_snapshots[0]["armor"] is None
        return build_personal_stats(match, sid)

    unknown = read()
    assert unknown["adr"] is None and unknown["adr_status"] == "unavailable"
    assert unknown["utility"]["utility_damage"] is None
    assert not unknown["utility"]["utility_damage_known"]
    row.update(ADR=0, UtilityDamage=0)
    zero = read()
    assert zero["adr"] == 0 and zero["adr_status"] == "complete"
    assert zero["utility"]["utility_damage"] == 0 and zero["utility"]["utility_damage_known"]
    row["StatsAvailable"] = False
    data["DamageEvents"] = _sample()["DamageEvents"]
    partial = read()
    assert partial["adr"] == 42 and partial["adr_status"] == "partial"
    assert partial["utility"]["utility_damage"] is None


def test_effect_records_are_not_extra_throws_and_flight_starts_before_detonation():
    data = _sample()
    flight = data["Nades"][0]
    flight.update(Tick=160, DetonationTick=160)
    data["Nades"].append({k: v for k, v in flight.items() if k != "Trajectory3D"})
    match = _to_match(data, "sample.dem", "projectile")
    assert len(match.grenade_trajectories) == 1
    nade = match.grenade_trajectories[0]
    assert (nade["start_tick"], nade["end_tick"]) == (140, 160)


def test_prematch_damage_is_retained_but_not_credited():
    from vodcoach.analyzers.personal import build_personal_stats

    data = _sample()
    data["Players"][0].pop("ADR")
    data["DamageEvents"].insert(0, dict(data["DamageEvents"][0], Tick=50, DamageHealth=88))
    match = _to_match(data, "sample.dem", "prematch")
    assert len(match.damage_events) == 2
    stats = build_personal_stats(match, "76561198000000001")
    assert stats["damage_total"] == stats["adr"] == 42


def test_capped_damage_stable_roster_and_partial_buy():
    data = _sample()
    for player in data["Players"]:
        player["Name"] = "Same"
    del data["Rounds"][0]["PlayerBuys"][0]["Armor"]
    data["Rounds"].append({"RoundNumber": 27, "StartTick": 300, "EndTick": 500, "WinnerTeam": 3})
    data["PlayerFrames"].extend([dict(f, Team=5-f["Team"], Tick=400) for f in data["PlayerFrames"]])
    data["Kills"].append(data["Kills"][0].copy())
    data["DamageEvents"] = [{"Tick": 400, "AttackerSteamID": data["Players"][0]["SteamID"],
                             "VictimSteamID": data["Players"][1]["SteamID"], "DamageHealth": 120,
                             "DamageHealthTaken": 5, "HealthAfter": 0, "AttackerTeam": 3, "VictimTeam": 2}]
    match = _to_match(data, "example.dem", "overtime")
    assert len(match.kills) == 1
    assert match.item_events[0]["fields"]["armor"] is None
    assert {p["match_team"] for p in match.players.values()} == {"A", "B"}
    hit = match.damage_events[0]["fields"]
    assert hit["dmg_health"] == 5 and hit["dmg_health_raw"] == 120
    assert hit["attacker_side"] == "CT" and hit["victim_side"] == "T"


def test_scoreboard_uses_scoring_tick_and_keeps_combat_counts(tmp_path):
    from vodcoach.engine import analyze
    raw = _sample()
    row = raw["Players"][0]
    sid = str(row["SteamID"])
    row.update(Board={"Tick": 182, "Kills": 2, "Deaths": 1, "Assists": 3, "Damage": 198}, KASTRounds=1)
    match = _to_match(raw, tmp_path / "offline.dem", "mid")
    assert match.player_stats[sid]["kills"] == 1
    result = analyze(match, sid).to_dict()
    assert result["player_stats"][sid]["scoreboard_tick"] == 182
    assert result["player_stats"][sid]["kast_rounds"] == 1
    stats = result["personal_stats"]
    assert [stats[k] for k in ("kills", "deaths", "assists", "adr", "kd")] == [2, 1, 3, 198, 2]
    for key in ("kills", "deaths", "assists"):
        assert stats["event_" + key] == match.player_stats[sid][key]
    for invalid in ({"Tick": 201}, {"Tick": 99}, {"Assists": None}, {"Damage": -1}):
        raw["Players"][0] = {**row, "Board": {**row["Board"], **invalid}}
        fallback = _to_match(raw, tmp_path / "offline.dem", "mid").display_stats(sid)
        assert "scoreboard_tick" not in fallback and fallback["kills"] == 1


def test_smoke_effect_expiry_is_independent_of_kill_and_projectile(tmp_path):
    raw = _sample()
    raw["Kills"][0]["ThroughSmoke"] = True
    demo = tmp_path / "synthetic.dem"
    demo.write_bytes(b"fixture")
    before = _to_match(raw, demo, "match-id")
    assert before.kills[0].thrusmoke and not before.smoke_effects
    raw["Nades"].append({"NadeType": "smoke", "Tick": 145, "DetonationTick": 145,
                         "FadeTick": 176, "SmokeEndSource": "expired", "EffectRadius": 200,
                         "EndX": 5, "EndY": 6, "EndZ": 7})
    after = _to_match(raw, demo, "match-id")
    assert after.grenade_trajectories == before.grenade_trajectories
    assert after.smoke_effects == [{"round": 1, "tick": 145, "estimated_end": 176,
                                    "end_source": "expired", "center": [5, 6, 7], "radius": 200}]


def test_recorded_smoke_survives_estimate_until_exclusive_expiry(tmp_path):
    from vodcoach.analyzers.trade_line import trade_line

    raw = _sample()
    raw["Header"]["TotalTicks"] = raw["Rounds"][0]["EndTick"] = 2000
    start, expiry = 145, 1557
    raw["Nades"].append({"NadeType": "smoke", "Tick": start, "DetonationTick": start,
                         "FadeTick": expiry, "SmokeEndSource": "expired", "EffectRadius": 200,
                         "EndX": 300, "EndY": 167, "EndZ": 50})
    demo = tmp_path / "synthetic.dem"
    demo.write_bytes(b"fixture")
    match = _to_match(raw, demo, "match-id")
    assert not match.kills[0].thrusmoke
    assert match.smoke_effects[0]["end_source"] == "expired"

    def probe(tick, rnd=1):
        line = trade_line({"eye": [0, 0, 50]}, {"eye": [600, 0, 50]},
                          match.smoke_effects, rnd, tick)
        assert line["assessment"] == "unknown"
        return line["smoke_tick"]

    late = start + 1289  # 20.14 s at 64 Hz, beyond the fallback estimate
    assert [probe(t) for t in (start - 1, start, late, expiry - 1, expiry, late)] == [
        None, start, start, start, None, start]
    assert probe(late, rnd=2) is None


def test_scoreboard_numerator_and_assists_do_not_mix_with_combat(tmp_path):
    from vodcoach.engine import analyze
    raw = _sample()
    row = raw["Players"][0]
    row.update(Assists=2, FlashAssists=1, RoundsPlayed=1,
               Board={"Tick": 182, "Kills": 1, "Deaths": 0, "Assists": 1, "Damage": 90})
    match = _to_match(raw, tmp_path / "offline.dem", "mid")
    sid = str(row["SteamID"])
    match.damage_events = [
        {"fields": {"attacker_steamid": sid, "attacker_side": "T", "victim_side": side,
                    "dmg_health_raw": 110, "dmg_health": 42, "dmg_health_taken": 42}} for side in ("CT", "T")
    ]
    ps = analyze(match, sid).to_dict()["personal_stats"]
    assert ps["adr_source"] == "scoreboard"
    assert ps["damage_total"] == ps["adr"] == 90
    assert (ps["event_damage_total"], ps["event_assists"], ps["assists"]) == (42, 2, 1)


def test_current_freeze_inventory_not_previous_freeze_or_spending(tmp_path):
    from vodcoach.go_parser import _buy_type
    raw = _sample()
    rd = raw["Rounds"][0]
    rd.update(RoundNumber=3, TeamTEquipmentValue=340, TeamTPlayers=5)
    rd["PlayerBuys"] = [
        dict(SteamID=i, Team=2, Money=50, Spent=0, EquipmentValue=4360, Weapons=["AK-47"])
        for i in range(1, 6)
    ]
    match = _to_match(raw, tmp_path / "r3.dem", "m")
    assert match.econ[3, "T"].buy_type == "full"
    assert match.econ[3, "T"].equipment_value == 4360
    assert match.item_events[0]["fields"]["spent"] == 0
    assert (3, "CT") not in match.econ
    assert [_buy_type(25, 1640, cash) for cash in (500, 1400)] == ["force", "half"]
    assert _buy_type(13, 800) == "pistol"
    rd["PlayerBuys"][0]["EquipmentValue"] = 0
    assert not _to_match(raw, tmp_path / "missing.dem", "m").econ
    rd["PlayerBuys"][0].update(EquipmentValue=5000, SteamID=2)
    assert not _to_match(raw, tmp_path / "duplicate.dem", "m").econ


def test_roster_excludes_warmup_and_freeze_only_but_keeps_live_replacement():
    data = _sample()
    template = data["PlayerFrames"][0]
    for sid, tick, team in [(101, 80, 2), (102, 110, 3), (103, 140, 1),
                            (104, 160, 3), (104, 175, 3)]:
        data["PlayerFrames"].append(dict(template, SteamID=sid, Tick=tick, Team=team))
    match = _to_match(data, "roster.dem", "mid")
    assert set(match.players) == {str(p["SteamID"]) for p in data["Players"]} | {"104"}
    assert {s["steamid"] for s in match.map_snapshots} == set(match.players)
    assert len(match.kills) == 1


def test_live_hp_and_post_score_evidence_are_distinct(tmp_path):
    from vodcoach.engine import analyze
    raw = _sample()
    raw["DamageMeasured"] = True
    p = raw["Players"][0]
    sid = str(p["SteamID"])
    p.update(TotalDamage=22, ADR=22, Assists=1, RoundsPlayed=1,
             Board={"Tick": 182, "Kills": 1, "Deaths": 0, "Assists": 2, "Damage": 43},
             DamageAudit={"Live": 22, "Capped": 19, "Post": 21, "UnknownLive": 0, "UnknownPost": 0, "PostAssists": 1})
    raw["DamageEvents"][0].update(HealthBefore=100, HealthAfter=78, DamageHealthTaken=22, ReportedTaken=19,
                                 AttackerTeam=2, VictimTeam=3)
    match = _to_match(raw, tmp_path / "audit.dem", "mid")
    fields = match.damage_events[0]["fields"]
    assert fields["health_before"] - fields["health_after"] == 22
    assert fields["reported_taken"] == 19
    report = analyze(match, sid).to_dict()
    row = report["player_stats"][sid]
    assert (row["adr"], row["assists"]) == (43, 2)
    assert row["damage_audit"] == {"live_hp": 22, "capped": 19, "post_hp": 21, "event_adr": 22,
                                   "live_assists": 1, "post_assists": 1, "unknown_hits": 0,
                                   "coverage": "events", "observed_hits": 1}
    assert report["personal_stats"]["event_damage_total"] == 22
    p["DamageAudit"]["UnknownLive"] = 1
    match = _to_match(raw, tmp_path / "partial.dem", "mid")
    assert match.display_stats(sid)["damage_audit"]["event_adr"] is None
    assert match.display_stats(sid)["adr"] == 43
    assert analyze(match, sid).to_dict()["personal_stats"]["event_damage_total"] is None


def _damage_sample():
    raw = _sample()
    raw["DamageMeasured"] = True
    for i, player in enumerate(raw["Players"]):
        hp = 0 if i else 35
        player.update(TotalDamage=hp, ADR=hp, RoundsPlayed=1,
                      Board={"Tick": 182, "Kills": 0, "Deaths": 0, "Assists": 0, "Damage": hp},
                      DamageAudit={"Live": hp, "Capped": hp, "Post": 0, "UnknownLive": 0,
                                   "UnknownPost": 0, "PostAssists": 0})
    raw["DamageEvents"][0].update(HealthBefore=100, HealthAfter=65, ReportedTaken=35,
                                  AttackerTeam=2, VictimTeam=3)
    return raw


def test_damage_zero_needs_individual_evidence():
    raw = _damage_sample()
    player = raw["Players"][1]
    sid = str(player["SteamID"])
    assert _to_match(raw.copy(), "a.dem", "a").player_stats[sid]["damage_audit"]["event_adr"] == 0
    del player["Board"]
    row = _to_match(raw, "a.dem", "a").player_stats[sid]
    assert row["adr"] is None and row["damage_audit"]["capped"] is None


def test_damage_go_only_and_discarded_round():
    raw = _damage_sample()
    player = raw["Players"][0]
    player["DamageAudit"].update(Live=0, UnknownLive=1)
    raw["DamageEvents"][0]["HealthBefore"] = None
    raw["DamageEvents"].insert(0, dict(raw["DamageEvents"][0], Tick=1))
    row = _to_match(raw, "a.dem", "a").display_stats(str(player["SteamID"]))
    audit = row["damage_audit"]
    assert row["adr"] == 35 and audit["event_adr"] is None
    assert audit["coverage"] == "go_only" and audit["capped"] == 35 and audit["observed_hits"] == 1


def test_damage_missing_or_corrupt_stream_keeps_board():
    for key in ("empty", "bad", "duplicate", "victim", "legacy", "bad_tick", "team", "unmeasured"):
        raw = _damage_sample()
        events = raw["DamageEvents"]
        if key == "empty":
            events.clear()
        elif key == "bad":
            events.append(None)
        elif key == "duplicate":
            events.append(events[0])
        elif key == "victim":
            raw["Players"].pop()
        elif key == "legacy":
            del raw["Players"][0]["DamageAudit"]
        elif key == "bad_tick":
            events[0]["Tick"] = {}
        elif key == "team":
            events[0].pop("VictimTeam")
        else:
            raw["DamageMeasured"] = False
        row = _to_match(raw, "a.dem", "a").display_stats(str(raw["Players"][0]["SteamID"]))
        audit = row["damage_audit"]
        assert row["adr"] == 35 and audit["coverage"] == "partial", key
        assert audit["event_adr"] is None and audit["capped"] is None


def test_missing_go_field_preserves_hp_and_rejoin_denominator():
    raw = _damage_sample()
    raw["Rounds"].append(dict(raw["Rounds"][0], RoundNumber=2, StartTick=210, EndTick=300))
    raw["Players"][0]["Board"]["Tick"] = 290
    del raw["DamageEvents"][0]["ReportedTaken"]
    row = _to_match(raw, "a.dem", "a").display_stats(str(raw["Players"][0]["SteamID"]))
    audit = row["damage_audit"]
    assert audit["coverage"] == "hp_only" and audit["capped"] is None and audit["event_adr"] == 35


def test_cache_rejects_truncated_damage_evidence(tmp_path):
    import json

    demo = tmp_path / "copy.dem"
    demo.write_bytes(b"fixture")
    match = _to_match(_damage_sample(), demo, "mid")
    folder = tmp_path / "cache"
    cache.save(folder, str(demo), match)
    path = next(folder.glob("*.json"))
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["match"]["damage_events"] = []
    path.write_text(json.dumps(saved), encoding="utf-8")
    assert cache.load(folder, str(demo)) is None
    assert demo.read_bytes() == b"fixture"


def test_malformed_hp_audit_keeps_go_and_partial_map_does_not_invent_full_adr():
    raw = _damage_sample()
    player = raw["Players"][0]
    sid = str(player["SteamID"])
    player["DamageAudit"]["UnknownLive"] = False
    row = _to_match(raw.copy(), "a.dem", "a").player_stats[sid]
    assert row["damage_audit"]["coverage"] == "go_only"
    assert row["damage_audit"]["capped"] == 35 and row["adr"] is None
    player["RoundsPlayed"] = 2
    row = _to_match(raw, "a.dem", "b").player_stats[sid]
    assert row["damage_audit"]["coverage"] == "partial" and row["adr"] is None
    assert row["scoreboard"]["total_damage"] == 35


def test_mismatched_board_keeps_observed_go_without_deriving_full_adr():
    raw = _damage_sample()
    player = raw["Players"][0]
    player["Board"]["Damage"] = 55
    row = _to_match(raw, "partial.dem", "a").display_stats(str(player["SteamID"]))
    audit = row["damage_audit"]
    assert row["adr"] == 55 and audit["observed_go"] == 35
    assert audit["coverage"] == "partial" and audit["event_adr"] is None and audit["capped"] is None


def test_buy_debit_keeps_freeze_and_separates_inventory_from_spending(tmp_path):
    for number in (1, 3, 25):
        raw = _sample()
        rd = raw["Rounds"][0]
        rd.update(RoundNumber=number, PlayerBuys=[
            {"SteamID": i, "Team": 3, "Money": 800, "Spent": 0, "Armor": 0, "Helmet": False,
             "EquipmentValue": 200, "Weapons": ["USP-S"]} for i in range(1, 6)
        ])
        first = rd["PlayerBuys"][0]
        later = dict(first, Tick=195, Spent=650, Money=150, Armor=100, EquipmentValue=850)
        first["AfterFreeze"] = later
        match = _to_match(raw, tmp_path / "late.dem", "m")
        assert match.econ[number, "CT"].equipment_value == 330
        event = match.item_events[0]
        assert event["tick"] == 195
        f = event["fields"]
        assert (f["money"], f["spent"], f["armor"], f["helmet"]) == (150, 650, 100, False)
        assert f["freeze"]["money"] == 800 and f["freeze"]["armor"] == 0
        assert match.item_events[1]["fields"]["spent"] == 0
        for change in ({"Tick": 120}, {"Tick": 201}, {"Team": 2}, {"SteamID": 8},
                       {"Spent": None}, {"Money": 800}, {"Spent": 200}):
            first["AfterFreeze"] = {**later, **change}
            match = _to_match(raw, tmp_path / "invalid.dem", "m")
            assert match.econ[number, "CT"].equipment_value == 200
            assert match.item_events[0]["tick"] == 120


def test_inactive_controller_does_not_vote_or_displace_ot_substitute(tmp_path):
    data = {"Header": {"MapName": "de_test", "TickRate": 64},
            "Players": [{"SteamID": i, "Team": 2 if i <= 5 else 3, "Name": f"P{i}",
                         "RoundsPlayed": 3 if i == 5 else 4} for i in range(1, 11)],
            "PlayerFrames": [], "Rounds": []}
    for n, switched in [(1, False), (13, True), (25, False), (28, True)]:
        t = n * 500
        data["Rounds"].append(dict(RoundNumber=n, StartTick=t, FreezetimeEndTick=t + 10,
                                   EndTick=t + 200, WinnerTeam=2))
        for i in range(1, 11):
            # The fifth participant returns after the substitute's single live round.
            sid = 11 if n == 25 and i == 5 else i
            data["PlayerFrames"].append(dict(SteamID=sid, Tick=t + 20, IsAlive=True,
                                             Team=2 if (i <= 5) != switched else 3))
        data["PlayerFrames"].append(dict(SteamID=12, Tick=t + 20, IsAlive=False,
                                         Team=3 if switched else 2))
    demo = tmp_path / "roster.dem"
    demo.write_bytes(b"fixture")
    match = _to_match(data, demo, "mid")
    assert {k for k, p in match.players.items() if p["match_team"] == "A"} == {"1", "2", "3", "4", "5", "11"}
    assert {k for k, p in match.players.items() if p["match_team"] == "B"} == {"6", "7", "8", "9", "10"}
    assert len(match.player_stats) == 10
    assert any("Вне состава" in w for w in match.warnings)
    for stream in (match.map_snapshots, match.micro_frames):
        assert {s["steamid"] for s in stream} == match.players.keys()

    # A pre-fix parsed cache must work without another native parse.
    match.perf.update(parser="demoinfocs-golang-v5", rows={"players": 12})
    match.players["12"] = dict(name="12", team="T", match_team="A")
    match.micro_frames.append(dict(match.micro_frames[0], steamid="12", is_alive=False))
    match.map_snapshots.append(dict(match.map_snapshots[0], steamid="12", is_alive=False, health=0))
    folder = tmp_path / "cache"
    cache.save(folder, str(demo), match)
    restored = cache.load(folder, str(demo))
    assert restored.player_stats == match.player_stats
    assert restored.perf["rows"]["players"] == 11
    assert restored.players == {k: v for k, v in match.players.items() if k != "12"}
    assert restored.map_snapshots == match.map_snapshots[:-1]
    assert restored.micro_frames == match.micro_frames[:-1]


def test_dead_frames_alone_do_not_overrule_credit_combat_or_unknown_life():
    data = _sample()
    bot = (1 << 62) + 7
    data["Players"].append(dict(SteamID=bot, Team=2, Name="Bot", RoundsPlayed=1))
    for sid in [bot, 11, 12, 13, 14, 15]:
        data["PlayerFrames"].append(dict(Tick=150, SteamID=sid, Team=2, IsAlive=False))
    data["PlayerFrames"].append(dict(Tick=151, SteamID=14, Team=2))
    data["Kills"][0].update(VictimSteamID=11, AssisterSteamID=12)
    data["ShotEvents"][0]["PlayerSteamID"] = 13
    match = _to_match(data, "roster.dem", "mid")
    assert {str(bot), "11", "12", "13", "14"} <= match.players.keys()
    assert "15" not in match.players
    assert match.kills[0].victim == "11" and match.kills[0].assister == "12"


def test_tick_groups_keep_sample_history_player_values_and_frame_order():
    data = _sample()
    a, b = data["PlayerFrames"]
    big = 2**64 - 1
    data["Players"][0].update(SteamID=big, Name="Лёд 🎮")
    a.update(SteamID=big, Tick=120, X=0.125, Pitch=-1.25)
    b.update(SteamID=str(b["SteamID"]), Tick=120, X=-1.75, Pitch=3.5)
    data["PlayerFrames"] = [
        dict(a, Tick=99), dict(a, Tick=99),  # outside the round
        dict(a, Tick=118, Team=0),  # must not start the sampling interval
        a, b, dict(b, Tick=124), dict(a, Tick=124),
        dict(b, Tick=128), dict(a, Tick=128),
        dict(a, Tick=120), dict(b, Tick=124),  # late rows, sampled then unsampled
        dict(a, Tick=136, SteamID=123),  # genuine live replacement
    ]
    match = _to_match(data, "sample.dem", "sample")
    assert [row["tick"] for row in match.micro_frames] == [120, 120, 124, 124, 128, 128, 120, 124, 136]
    snaps = match.map_snapshots
    assert [row["tick"] for row in snaps] == [120, 120, 128, 128, 120, 136]
    assert [row["steamid"] for row in snaps] == [str(big), b["SteamID"], b["SteamID"], str(big), str(big), "123"]
    assert [row["name"] for row in snaps] == ["Лёд 🎮", "Bravo", "Bravo", "Лёд 🎮", "Лёд 🎮", "123"]
    for row, original in zip(snaps, [a, b, b, a, a, a]):
        assert (row["x"], row["pitch"]) == (original["X"], original["Pitch"])
        assert row["side"] == ("T" if original["Team"] == 2 else "CT")


def test_native_import_consumes_private_frames_without_changing_match(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from subprocess import CompletedProcess

    import pytest

    from vodcoach import demo_files, go_parser

    source = tmp_path / "test.dem"
    source.write_bytes(b"synthetic")
    data = _sample()
    data["Players"][0]["Name"] = 'Пример 🎮 "A"'
    data["PlayerFrames"][0].update(SpottedBy=[2**64 - 1], X=-123.45678901234567)
    raw = json.dumps(data, ensure_ascii=False).encode() + b"\n"

    def run(args, **_):
        Path(args[-1]).write_bytes(output)
        return CompletedProcess(args, 0)

    monkeypatch.setattr(go_parser, "_parser_executable", lambda: tmp_path / "parser")
    monkeypatch.setattr(go_parser, "_run_parser_process", run)
    reference = json.loads(raw)
    frames = reference["PlayerFrames"]
    expected = _to_match(reference, source, go_parser._sha1(source))
    assert frames == data["PlayerFrames"]
    iterator = go_parser._consume_frames(frames)
    assert next(iterator) == data["PlayerFrames"][0] and len(frames) == 1
    assert list(iterator) == data["PlayerFrames"][1:] and not frames
    output = raw
    monkeypatch.setattr(demo_files, "MAX_JOB_JSON", len(raw))
    actual = go_parser.load_demo_go(source, workdir=tmp_path)
    actual.perf.clear()
    assert actual == expected
    monkeypatch.setattr(demo_files, "MAX_JOB_JSON", len(raw) - 1)
    with pytest.raises(demo_files.DemoSizeLimitError):
        go_parser.load_demo_go(source, workdir=tmp_path)
    for output in (raw[:-2], b'{}{}', b'{"Players":"\xff"}'):
        with pytest.raises(ValueError):
            go_parser.load_demo_go(source, workdir=tmp_path)


def test_defuse_deadlines_are_optional_and_never_inferred_from_header():
    data = _sample()
    data["Header"]["BombTimeSeconds"] = 40
    event = {"Tick": 150, "EventType": "defuse_start", "HasKit": False,
             "PlayerSteamID": 76561198000000002}
    clock = {"Rate": 64, "TimerTicks": 2000, "DurationTicks": 600, "MarginTicks": 128}
    data["Bombs"] = [event, dict(event, Clock=clock), dict(event, Clock=clock, HasKit=None),
                     dict(event, Clock=dict(clock, Rate=32)), dict(event, Clock=dict(clock, MarginTicks=True)),
                     dict(event, Clock=dict(clock, DurationTicks=0)), dict(event, Clock=clock, EventType="defused")]
    rows = _to_match(data, "sample.dem", "clock").bomb_events
    assert rows[1]["defuse_clock"] == {"rate": 64, "timer": 2000, "duration": 600, "margin": 128}
    assert all("defuse_clock" not in row for i, row in enumerate(rows) if i != 1)
