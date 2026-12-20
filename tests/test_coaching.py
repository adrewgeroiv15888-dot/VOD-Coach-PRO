from vodcoach.analyzers.coaching import death_improvement, build_coaching_summary


def test_awp_death_suggests_repositioning_only_when_snapshot_confirms_awp():
    review = {
        "trade_status": "untraded", "opening_death": False, "teammates_alive": 2,
        "position_context": {"active_weapon": "AWP", "nearest_teammate_distance": 300},
    }
    result = death_improvement(review)
    assert "смени угол" in result["action"]
    assert "не доказывает" in result["why"]


def test_untraded_death_uses_distance_as_context_not_proof():
    review = {
        "trade_status": "untraded", "opening_death": False, "teammates_alive": 1,
        "position_context": {"active_weapon": "AK47", "nearest_teammate_distance": 800},
    }
    result = death_improvement(review)
    assert "сократи разрыв" in result["action"]
    assert "не доказывает" in result["why"]


def test_learning_summary_only_reports_patterns_present_in_demo():
    result = build_coaching_summary([
        {"trade_status": "untraded", "opening_death": True},
        {"trade_status": "traded", "opening_death": False},
    ])
    titles = [item["title"] for item in result]
    assert "Подготовка размена" in titles
    assert "Первые контакты" in titles
    assert "Сохранение оружия" not in titles
