from vodcoach.analyzers.coaching import death_improvement, build_coaching_summary, meta_lessons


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



def test_meta_lessons_are_cs2_specific_and_have_public_sources():
    lessons = meta_lessons()
    assert len(lessons) >= 5
    assert all(item["source"]["url"].startswith("https://") for item in lessons)
    assert all(item.get("review") and item.get("try") and item.get("principle") for item in lessons)
    assert any("гранаты" in item["title"].lower() for item in lessons)
    assert any("размен" in item["title"].lower() for item in lessons)
