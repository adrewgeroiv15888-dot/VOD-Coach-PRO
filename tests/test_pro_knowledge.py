from types import SimpleNamespace

from vodcoach.pro_knowledge import ProKnowledge, extract_episodes


def fake_match():
    rd = SimpleNamespace(num=1, start_tick=100, end_tick=1100, winner_side="CT")
    kill = SimpleNamespace(
        round=1, tick=500, is_duel=True, attacker="1", victim="2",
        attacker_side="CT", victim_side="T", weapon="m4a1", headshot=True,
        assister=None,
    )
    return SimpleNamespace(
        match_id="abc123", map_name="de_mirage", tick_rate=64,
        rounds=[rd], kills=[kill], players={
            "1": {"name": "ProCT"}, "2": {"name": "ProT"}
        },
        map_snapshots=[
            {"round": 1, "tick": 480, "steamid": "2", "name": "ProT", "x": 1, "y": 2},
            {"round": 1, "tick": 520, "steamid": "1", "name": "ProCT", "x": 3, "y": 4},
        ],
        grenade_trajectories=[{"round": 1, "type": "smoke"}],
        item_events=[{"round": 1, "tick": 120, "steamid": "1", "name": "ProCT",
                      "item": "m4a1", "action": "purchase"}],
    )


def test_extract_episodes_preserves_measured_facts():
    episodes = extract_episodes(fake_match(), "vitality_mirage.dem", "Vitality")
    assert len(episodes) == 2
    round_ep, contact_ep = episodes
    assert round_ep["kind"] == "round_context"
    assert round_ep["map"] == "de_mirage"
    assert round_ep["grenades"] == 1
    assert round_ep["item_events"] == 1
    assert contact_ep["kind"] == "contact"
    assert contact_ep["attacker"] == "ProCT"
    assert contact_ep["victim"] == "ProT"
    assert contact_ep["victim_last_snapshot"]["tick"] == 480
    assert "не доказывает" in contact_ep["evidence_limits"][0]


def test_pro_knowledge_database_starts_empty_and_is_persistent(tmp_path):
    db = tmp_path / "data" / "pro.sqlite3"
    demos = tmp_path / "data" / "pro_demos"
    first = ProKnowledge(db, demos)
    state = first.status()
    assert state["demos"] == 0
    assert state["episodes"] == 0
    assert demos.is_dir()
    second = ProKnowledge(db, demos)
    assert second.status()["maps"] == []


def test_import_requires_existing_folder_with_demo_files(tmp_path):
    service = ProKnowledge(tmp_path / "pro.sqlite3", tmp_path / "demos")
    try:
        service.start_import()
    except ValueError as exc:
        assert "нет демок" in str(exc)
    else:
        raise AssertionError("empty folder must not start an import")


def test_auto_learn_file_is_idempotent(tmp_path, monkeypatch):
    import vodcoach.pro_knowledge as module
    monkeypatch.setattr(module, "load_demo", lambda path: fake_match())
    service = ProKnowledge(tmp_path / "pro.sqlite3", tmp_path / "demos")
    source = tmp_path / "sample.dem"
    source.write_bytes(b"demo")
    first = service.learn_file(str(source))
    second = service.learn_file(str(source))
    assert first["status"] == "learned"
    assert first["episodes"] == 2
    assert second["status"] == "already_learned"
    assert service.status()["demos"] == 1
    assert service.status()["episodes"] == 2
