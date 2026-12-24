import json

from vodcoach.pro_knowledge import ProKnowledge


def test_local_knowledge_retrieval_prefers_recent_same_map_episodes(tmp_path):
    knowledge = ProKnowledge(tmp_path / "knowledge.sqlite3", tmp_path / "demos")
    with knowledge._connect() as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        for match_id, map_name, parsed_at, grenades in (
            ("old", "de_mirage", 10.0, 1),
            ("new", "de_mirage", 20.0, 3),
            ("other", "de_dust2", 30.0, 2),
        ):
            db.execute(
                "INSERT INTO demos VALUES (?,?,?,?,?,?,?,?)",
                (match_id, match_id + ".dem", map_name, parsed_at, "", 24, 1, "[]"),
            )
            payload = {
                "match_id": match_id,
                "map": map_name,
                "kind": "round_context",
                "alive": {"ct_alive_estimate": 5, "t_alive_estimate": 5},
                "grenades": grenades,
            }
            db.execute(
                "INSERT INTO episodes VALUES (?,?,?,?,?,?,?,?)",
                (match_id + ":round", match_id, map_name, 1, "round_context", "", 100, json.dumps(payload)),
            )

    latest = knowledge.list_episodes(map_name="de_mirage", kind="round_context", limit=1)
    assert latest[0]["match_id"] == "new"

    similar = knowledge.find_similar({"map": "de_mirage", "alive_diff": 0, "grenades": 3})
    assert similar["matches"]
    assert all(item["episode"]["map"] == "de_mirage" for item in similar["matches"])
