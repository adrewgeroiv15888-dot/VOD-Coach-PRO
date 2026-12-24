from conftest import kill, make

from vodcoach.analyzers.personal import build_personal_stats, weapon_class, weapon_label
from vodcoach.engine import analyze
from vodcoach.models import Role


def test_weapon_classification():
    assert weapon_class("weapon_ak47") == "rifle"
    assert weapon_class("m4a1_silencer") == "rifle"
    assert weapon_class("weapon_deagle") == "pistol"
    assert weapon_class("weapon_awp") == "sniper"
    assert weapon_class("weapon_mp9") == "smg"


def test_personal_stats_are_player_specific_and_weapon_scoped():
    kills = [
        kill(1, 5, "1", "6", weapon="ak47", headshot=True),
        kill(2, 6, "7", "1", side_att="CT", weapon="deagle"),
        kill(2, 12, "2", "7", weapon="m4a1"),
    ]
    match = make(2, kills, {1: "T", 2: "T"})
    stats = build_personal_stats(match, "1")

    assert stats["kills"] == 1
    assert stats["deaths"] == 1
    assert stats["kd"] == 1.0
    assert stats["headshots"] == 1
    assert stats["hs_pct"] == 100.0
    assert stats["opening"] == {"attempts": 2, "wins": 1}
    assert stats["by_class"]["rifle"]["kills"] == 1
    assert stats["by_weapon"]["ak47"]["kills"] == 1
    assert stats["by_class"].get("pistol") is None
    assert stats["weapon_advice"][0]["weapon_class"] == "rifle"


def test_engine_includes_personal_stats_in_serialized_result():
    match = make(1, [kill(1, 5, "1", "6", weapon="ak47")], {1: "T"})
    match.map_snapshots = [{"round": 1, "tick": 100, "steamid": "1", "x": 1.0, "y": 2.0}]
    result = analyze(match, "1", Role.RIFLER).to_dict()
    assert result["map_snapshots"] == match.map_snapshots
    assert result["personal_stats"]["kills"] == 1
    assert result["personal_stats"]["by_weapon"]["ak47"]["kills"] == 1
    assert result["kills"][0]["attacker"] == "1"
    assert result["kills"][0]["is_duel"] is True
    assert result["kills"][0]["weapon"] == "ak47"
    assert result["kill_events"][0]["phase"] == "round"
    assert result["damage_events"] == []
    assert result["bomb_events"] == []
    assert result["event_counts"] == {}
    assert result["players"]["1"]["name"] == "P1"
    assert result["capabilities"]["weapon"] is True
    assert "grenades" not in result["capabilities"]


def test_each_death_gets_its_own_round_context_and_advice():
    kills = [
        kill(1, 5, "7", "1", side_att="CT", weapon="awp"),
        kill(1, 7, "2", "7", weapon="ak47"),
        kill(2, 8, "7", "1", side_att="CT", weapon="awp"),
    ]
    match = make(2, kills, {1: "T", 2: "T"})
    stats = build_personal_stats(match, "1")
    reviews = stats["death_reviews"]

    assert [r["round"] for r in reviews] == [1, 2]
    assert reviews[0]["trade_status"] == "traded"
    assert reviews[1]["trade_status"] == "untraded"
    assert reviews[1]["teammates_alive"] > 0
    assert reviews[1]["victim_weapon_known"] is False
    assert "описание результата" in reviews[1]["advice"]
    assert "Самостоятельный пик может быть правильным" in reviews[1]["advice"]
    assert "быстро ответить на убийство" not in reviews[1]["advice"]


def test_death_review_includes_measured_nearby_position_context():
    match = make(1, [kill(1, 5, "7", "1", side_att="CT", weapon="awp")], {1: "T"})
    death_tick = match.kills[0].tick
    match.map_snapshots = [
        {"round": 1, "tick": death_tick - 16, "steamid": "1", "name": "P1", "side": "terrorist",
         "x": 0.0, "y": 0.0, "yaw": 0.0, "health": 55, "active_weapon": "ak47"},
        {"round": 1, "tick": death_tick - 16, "steamid": "2", "name": "P2", "side": "terrorist",
         "x": 100.0, "y": 0.0, "health": 100},
        {"round": 1, "tick": death_tick - 16, "steamid": "7", "name": "P7", "side": "ct",
         "x": 300.0, "y": 0.0, "health": 100},
    ]
    review = build_personal_stats(match, "1")["death_reviews"][0]
    pos = review["position_context"]

    assert pos["nearest_teammate_distance"] == 100
    assert pos["nearest_enemy_distance"] == 300
    assert pos["killer_distance"] == 300
    assert pos["active_weapon"] == "AK47"


def test_weapon_labels_are_readable_for_new_players():
    assert weapon_label("Elite") == "Dual Berettas"
    assert weapon_label("weapon_elite") == "Dual Berettas"
    assert weapon_label("weapon_awp") == "AWP"


def test_personal_stats_use_official_adr_when_available():
    match = make(1, [kill(1, 5, "1", "6", weapon="ak47")], {1: "T"})
    match.player_stats["1"] = {"adr": 87.5}
    stats = build_personal_stats(match, "1")
    assert stats["adr"] == 87.5
    assert stats["damage_total"] is None


def test_personal_stats_fallback_adr_requires_attributed_damage_events():
    match = make(2, [kill(1, 5, "1", "6", weapon="ak47")], {1: "T", 2: "CT"})
    match.damage_events = [
        {"round": 1, "tick": 100, "fields": {"attacker_steamid": "1", "dmg_health": 42}},
        {"round": 1, "tick": 101, "fields": {"attacker_steamid": "2", "dmg_health": 99}},
        {"round": 1, "tick": 102, "fields": {"dmg_health": 80}},
    ]
    stats = build_personal_stats(match, "1")
    assert stats["damage_total"] == 42.0
    assert stats["damage_events_used"] == 1
    assert stats["adr"] == 21.0


def test_personal_stats_recover_adr_when_parser_round_count_is_missing():
    match = make(2, [kill(1, 5, "1", "6", weapon="ak47")], {1: "T", 2: "CT"})
    match.player_stats["1"] = {"adr": 0, "total_damage": 42, "rounds_played": 0}
    match.damage_events = [
        {"round": 1, "tick": 100, "fields": {"attacker_steamid": "1", "dmg_health": 42}},
    ]
    stats = build_personal_stats(match, "1")
    assert stats["adr"] == 21.0
    assert stats["adr_source"] == "player_hurt"
    assert stats["damage_total"] == 42.0
    assert stats["damage_events_used"] == 1


def test_personal_stats_fallback_adr_matches_attacker_name_when_steamid_missing():
    match = make(2, [kill(1, 5, "1", "6", weapon="ak47")], {1: "T", 2: "CT"})
    match.damage_events = [
        {"round": 1, "tick": 100, "fields": {"attacker_name": "P1", "dmg_health": 53}},
        {"round": 1, "tick": 101, "fields": {"attacker_name": "P2", "dmg_health": 99}},
    ]
    stats = build_personal_stats(match, "1")
    assert stats["damage_total"] == 53.0
    assert stats["adr"] == 26.5
    assert stats["adr_source"] == "player_hurt"


def test_utility_throws_fall_back_to_player_attributed_weapon_fire_events():
    match = make(2, [kill(1, 5, "1", "6", weapon="ak47")], {1: "T", 2: "CT"})
    match.raw_events = [
        {"event": "weapon_fire", "round": 1, "fields": {"user_name": "P1", "weapon": "weapon_smokegrenade"}},
        {"event": "weapon_fire", "round": 1, "fields": {"user_name": "P1", "weapon": "weapon_flashbang"}},
        {"event": "weapon_fire", "round": 1, "fields": {"user_name": "P2", "weapon": "weapon_hegrenade"}},
    ]
    utility = build_personal_stats(match, "1")["utility"]
    assert utility["available"] is True
    assert utility["throws"] == 2
    assert utility["throws_source"] == "weapon_fire"
    assert utility["rounds_with_throws"] == 1


def test_position_context_index_is_reused_and_returns_nearest_prior_frame():
    match = make(1, [kill(1, 5, "7", "1", side_att="CT", weapon="awp")], {1: "T"})
    death_tick = match.kills[0].tick
    match.map_snapshots = [
        {"round": 1, "tick": death_tick - 24, "steamid": "1", "name": "P1", "side": "T", "x": 0.0, "y": 0.0},
        {"round": 1, "tick": death_tick - 24, "steamid": "7", "name": "P7", "side": "CT", "x": 300.0, "y": 0.0},
        {"round": 1, "tick": death_tick - 8, "steamid": "1", "name": "P1", "side": "T", "x": 10.0, "y": 0.0},
        {"round": 1, "tick": death_tick - 8, "steamid": "7", "name": "P7", "side": "CT", "x": 310.0, "y": 0.0},
    ]
    first = build_personal_stats(match, "1")["death_reviews"][0]["position_context"]
    index = match._position_context_index
    second = build_personal_stats(match, "1")["death_reviews"][0]["position_context"]
    assert match._position_context_index is index
    assert first["snapshot_tick"] == death_tick - 8
    assert second["nearest_enemy_distance"] == 300



def test_personal_stats_recover_adr_from_parser_damage_and_participation():
    match = make(10, [kill(1, 5, "1", "6", weapon="ak47")], {r: ("T" if r % 2 else "CT") for r in range(1, 11)})
    match.player_stats["1"] = {
        "adr": 0, "total_damage": 160, "rounds_played": 10
    }
    stats = build_personal_stats(match, "1")
    assert stats["adr"] == 16.0
    assert stats["adr_source"] == "parser_stats"
    assert stats["damage_total"] is None


def test_conflicting_steamid_and_ambiguous_names_cannot_steal_events():
    match = make(2, [kill(1, 5, "1", "6", weapon="ak47")], {1: "T", 2: "CT"})
    match.players["2"]["name"] = "P1"
    match.damage_events = [
        {"fields": {"attacker_steamid": "2", "attacker_name": "P1", "dmg_health": 90}},
        {"fields": {"attacker_name": "P1", "dmg_health": 70}},
        {"fields": {"attacker_steamid": "1", "attacker_name": "renamed", "dmg_health": 12}},
    ]
    match.raw_events = [{"event": "weapon_fire", "fields": {
        "user_steamid": "2", "user_name": "P1", "weapon": "weapon_hegrenade"}}]
    match.capabilities["grenades"] = True
    match.grenade_trajectories = [{"player": "P1", "thrower_steamid": "2", "type": "smoke"}]
    stats = build_personal_stats(match, "1")
    assert stats["damage_total"] == 12
    assert stats["utility"]["throws"] == 0
