from vodcoach.store import Store


def test_history_survives_unreadable_report(tmp_path):
    store = Store(tmp_path / "data.sqlite")
    store.db.execute("INSERT INTO analyses(match_id,steamid,payload) VALUES('a','1','{')")
    row, = store.list_analyses()
    assert row['version'] is None and row['rounds'] is None


def test_timeline_orders_sources_and_preserves_null_time():
    from vodcoach.timeline import timeline
    data = dict(rounds=[dict(round=1, start_tick=64, end_tick=160)],
                kills=[dict(round=1, tick=128), dict(round=1, tick=170)],
                grenade_trajectories=[dict(round=1, points=[dict(tick=65)])])
    assert timeline(data)['events'][0]['timestamp'] is None
    rows = timeline(dict(data, tick_rate=64))['events']
    assert [r['tick'] for r in rows] == [65, 128]
    assert rows[-1]['timestamp'] == 1


def test_unknown_side_does_not_invent_score():
    from vodcoach.analyzers.rounds import review_rounds
    from test_core import awp_match
    match = awp_match()
    match.rounds[0].winner_side = None
    match.rounds[0].win_reason = "Time"
    rows = review_rounds(match, next(iter(match.players)))
    assert rows[0]['win_reason'] == 'Time'
    assert all(r['score'] is None for r in rows)


def test_replay_controls():
    from pathlib import Path
    html = Path('vodcoach/web/index.html').read_text(encoding='utf8')
    for speed in ('0.5', '1', '1.5', '2', '4', '8'):
        assert f'data-speed="{speed}"' in html
    assert html.index("CT SIDE</b>") < html.index("T SIDE</b>'+roster(\"t\")")


def test_replay_bridge_checks_identity():
    from pathlib import Path
    ui = Path('vodcoach/web/index.html').read_text(encoding="utf8")
    assert 'analysis.match_id!==d.matchId' in ui
    assert 'event.origin!==location.origin' in ui
    assert 'event.source!==$("#viewerFrame").contentWindow' in ui


def test_opening_is_evidence_not_blame():
    from vodcoach.timeline import decisions
    report = dict(steamid="1", tick_rate=64, rounds=[dict(round=1, start_tick=0, end_tick=250, won=False)],
                  kills=[dict(round=1, tick=100, attacker="1", victim="2", attacker_side="CT", victim_side="T")])
    clip, = decisions(report)
    assert clip['start'] == 0 and clip['end'] == 250 and clip['level'] == 'fact'
    assert clip['title'] == "Первый фраг · раунд проигран"


def test_review_rejects_nonexistent_evidence():
    import pytest
    from vodcoach.llm import validated_review
    answer = '{"text":"R2","priorities":["Practice"],"references":[1]}'
    assert validated_review(answer, 2)[1] == [1]
    with pytest.raises(ValueError):
        validated_review(answer, 1)
