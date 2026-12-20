from conftest import kill, make

from vodcoach.analyzers.personal import build_personal_stats, weapon_class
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
    result = analyze(match, "1", Role.RIFLER).to_dict()
    assert result["personal_stats"]["kills"] == 1
    assert result["personal_stats"]["by_weapon"]["ak47"]["kills"] == 1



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
    assert "размена" in reviews[1]["advice"]
