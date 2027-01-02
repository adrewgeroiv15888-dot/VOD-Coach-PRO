from vodcoach.models import Econ, Kill, Match, Round
from vodcoach.analyzers.personal import build_personal_stats
from vodcoach.analyzers.coaching import death_improvement


def test_personal_report_exposes_utility_and_observed_round_situations():
    match = Match(
        match_id="fixture", map_name="de_mirage", tick_rate=64,
        rounds=[Round(1, 0, 0, 1000, "CT")],
        kills=[
            Kill(100, 1, "p", "e1", "T", "CT", weapon="ak47"),
            Kill(120, 1, "e2", "p", "CT", "T", weapon="m4a1"),
            Kill(140, 1, "ally", "e2", "T", "CT", weapon="m4a1"),
        ],
        econ={(1, "T"): Econ(1, "T", 12000, "full", 5),
              (1, "CT"): Econ(1, "CT", 12000, "full", 5)},
        players={"p": {"name": "Player", "team": "T"},
                 "ally": {"name": "Ally", "team": "T"},
                 "e1": {"name": "Enemy1", "team": "CT"},
                 "e2": {"name": "Enemy2", "team": "CT"}},
        capabilities={"grenades": True},
        grenade_trajectories=[
            {"round": 1, "type": "smoke", "player": "Player", "thrower_steamid": "p"},
            {"round": 1, "type": "flash", "player": "Player", "thrower_steamid": "p"},
        ],
    )

    report = build_personal_stats(match, "p")

    assert report["utility"]["available"] is True
    assert report["utility"]["throws"] == 2
    assert report["utility"]["by_type"] == {"smoke": 1, "flash": 1}
    assert report["situations"]["opening_duels"] == 1
    assert report["situations"]["opening_wins"] == 1
    # p made the opening kill, e2 and ally made the two replies.
    assert report["situations"]["trade_kills"] == 0
    assert build_personal_stats(match, "ally")["situations"]["trade_kills"] == 1
    assert build_personal_stats(match, "e2")["situations"]["trade_kills"] == 1
    assert report["situations"]["traded_deaths"] == 1


def test_death_improvement_is_specific_to_the_episode_not_a_reused_script():
    opening = death_improvement({
        "round": 3, "side": "T", "time_in_round": 18.0,
        "opening_death": True, "trade_status": "traded",
        "teammates_alive": 4, "enemies_alive": 5,
    })
    last_alive = death_improvement({
        "round": 11, "side": "CT", "time_in_round": 101.0,
        "opening_death": False, "trade_status": "no_teammates_alive",
        "teammates_alive": 0, "enemies_alive": 2,
    })

    assert opening["action"] != last_alive["action"]
    assert any("первом зарегистрированном контакте" in fact for fact in opening["facts"])
    assert any("живых союзников" in fact for fact in last_alive["facts"])
    assert "первый контакт" in opening["action"]
    assert "последнего выжившего" in last_alive["action"]
