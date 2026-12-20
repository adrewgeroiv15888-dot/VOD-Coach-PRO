from vodcoach.analyzers.coaching import death_improvement, build_coaching_summary, meta_lessons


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
