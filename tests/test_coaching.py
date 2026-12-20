from vodcoach.analyzers.coaching import death_improvement, build_coaching_summary, meta_lessons, tactical_principles_for_context, tactical_scenarios_for_death


def test_awp_context_is_conditional_not_a_default_reposition_order():
    review = {
        "trade_status": "untraded", "opening_death": False, "teammates_alive": 2,
        "position_context": {"active_weapon": "AWP", "nearest_teammate_distance": 300,
                             "snapshot_age_seconds": 0.2},
    }
    result = death_improvement(review)
    assert result["assessment"] == "недостаточно данных для вердикта"
    assert any("AWP" in fact for fact in result["facts"])
    assert any("повторный пик" in question for question in result["questions"])
    assert "размена" not in result["action"].lower()


def test_untraded_death_does_not_automatically_recommend_closing_distance():
    review = {
        "trade_status": "untraded", "opening_death": False, "teammates_alive": 1,
        "position_context": {"active_weapon": "AK47", "nearest_teammate_distance": 800},
    }
    result = death_improvement(review)
    assert result["assessment"] == "недостаточно данных для вердикта"
    assert any("не зафиксирован" in fact for fact in result["facts"])
    assert any("контроль другой зоны" in question for question in result["questions"])
    assert "сократи разрыв" not in result["action"].lower()


def test_death_review_does_not_show_teammate_distance_in_meters():
    result = death_improvement({
        "trade_status": "untraded", "opening_death": False, "teammates_alive": 1,
        "position_context": {"nearest_teammate_distance": 250, "active_weapon": "ak47"},
    })
    assert not any("м по прямой" in fact for fact in result["facts"])
    assert any("линия поддержки" in question for question in result["questions"])


def test_opening_death_is_not_treated_as_automatic_mistake():
    result = death_improvement({
        "trade_status": "untraded", "opening_death": True, "teammates_alive": 3,
        "position_context": None,
    })
    assert any("первая смерть" in fact for fact in result["facts"])
    assert "ошибкой" in result["action"]
    assert result["sources"] == []


def test_summary_does_not_turn_missing_trades_into_a_recurring_error():
    result = build_coaching_summary([
        {"trade_status": "untraded", "opening_death": True},
        {"trade_status": "untraded", "opening_death": False},
    ])
    assert result == []


def test_meta_lessons_are_cs2_specific_and_have_public_sources():
    lessons = meta_lessons()
    assert len(lessons) >= 5
    assert all(item["source"]["url"].startswith("https://") for item in lessons)
    assert all(item.get("review") and item.get("try") and item.get("principle") for item in lessons)
    assert any("гранаты" in item["title"].lower() for item in lessons)
    assert any("размен" in item["title"].lower() for item in lessons)


def test_ct_late_round_can_use_smoke_or_molotov_as_time_block():
    rules = tactical_principles_for_context(
        map_name="de_anubis", side="CT", time_in_round=65,
        teammates_alive=1, enemies_alive=2,
    )
    assert any("задержать выход" in item["tactical_idea"] for item in rules)
    assert any("не наносить урон" in item["limitations"] for item in rules)


def test_ct_three_v_three_with_thirty_seconds_gets_space_control_principle():
    rules = tactical_principles_for_context(
        map_name="de_anubis", side="CT", time_in_round=85,
        teammates_alive=3, enemies_alive=3,
    )
    assert any("перекрыть наиболее вероятные маршруты" in item["tactical_idea"] for item in rules)


def test_t_three_v_three_contact_grouping_is_conditional_not_mandatory():
    rules = tactical_principles_for_context(
        map_name="de_anubis", side="T", time_in_round=50,
        teammates_alive=3, enemies_alive=3,
    )
    assert any("синхронизировать игроков" in item["tactical_idea"] for item in rules)
    assert any("флешка" in item["limitations"] for item in rules)


def test_tactical_context_does_not_claim_unseen_utility_or_map_control():
    rules = tactical_principles_for_context(
        map_name="de_anubis", side="CT", time_in_round=90,
        teammates_alive=3, enemies_alive=5,
    )
    assert any("не нужно ли перераспределить внимание" in item["tactical_idea"] for item in rules)
    assert any("гипотеза" in item["limitations"] for item in rules)



def test_ct_late_solo_round_can_use_utility_to_deny_route():
    scenarios = tactical_scenarios_for_death({
        "side": "CT", "time_in_round": 70, "teammates_alive": 0,
        "enemies_alive": 2, "map_name": "de_anubis",
    })
    assert any("задержка соло-позиции" in item["title"].lower() for item in scenarios)
    assert any("выиграть время" in item["idea"] for item in scenarios)


def test_t_three_v_three_prefers_coordinated_contact_but_keeps_utility_conditional():
    scenarios = tactical_scenarios_for_death({
        "side": "T", "time_in_round": 55, "teammates_alive": 2,
        "enemies_alive": 3, "map_name": "de_anubis",
    })
    assert any("сгруппированный контакт" in item["title"].lower() for item in scenarios)
    assert any("не приказ" in item["caveat"] for item in scenarios)


def test_anubis_empty_probe_requires_explicit_zone_evidence():
    base = {"side": "CT", "time_in_round": 45, "teammates_alive": 3,
            "enemies_alive": 4, "map_name": "de_anubis"}
    assert not any("Anubis CT" in item["title"] for item in tactical_scenarios_for_death(base))
    enriched = {**base, "last_probed_zone": "water", "probe_no_contact": True}
    assert any("Anubis CT" in item["title"] for item in tactical_scenarios_for_death(enriched))


def test_death_improvement_exposes_tactical_context_separately_from_trade_advice():
    result = death_improvement({
        "side": "CT", "time_in_round": 70, "teammates_alive": 0,
        "enemies_alive": 2, "map_name": "de_anubis", "trade_status": "no_teammates_alive",
    })
    assert result["tactical_scenarios"]
    assert "размена" not in result["tactical_scenarios"][0]["idea"].lower()
