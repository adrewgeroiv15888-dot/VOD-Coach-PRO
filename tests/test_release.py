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
