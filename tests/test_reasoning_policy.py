from vodcoach.reasoning_policy import choose_effort


def test_simple_tasks_use_low():
    assert choose_effort("summary") == "low"
    assert choose_effort("statistics") == "low"


def test_coaching_and_unknown_tasks_use_high():
    for task in ("death", "round_batch", "match_review", "unknown"):
        assert choose_effort(task) == "high"


def test_moment_routing():
    facts = {"round_kills": [1, 2], "evidence": ["observed"]}
    assert choose_effort("moment", facts) == "low"
    assert choose_effort("moment", {**facts, "grenade_events": [1]}) == "high"
    assert choose_effort("moment", {**facts, "round_kills": [1, 2, 3]}) == "high"
    assert choose_effort("moment", {}) == "high"
