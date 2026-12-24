from vodcoach.report import build_markdown


def test_markdown_report_escapes_untrusted_html_and_dangerous_schemes():
    result = {
        "player_name": '<img src=x onerror="alert(1)">',
        "steamid": "76561198000000000",
        "map_name": "de_mirage",
        "role_used": "rifler",
        "role_requested": "auto",
        "team_analysis": False,
        "warnings": ["<script>alert(1)</script>"],
        "findings": [{
            "level": "fact",
            "title": "<svg onload=alert(1)>",
            "confidence": None,
            "confidence_label": "ФАКТ",
            "summary": "[open](javascript:alert(1)) <iframe src=data:text/html,hi>",
            "evidence": [{"text": "<img src=x>", "round": 1, "tick": 64}],
            "alternatives": ["data:text/html,evil"],
            "method": "test <script>method</script>",
        }],
    }

    report = build_markdown(result)
    assert "<script>" not in report
    assert "<img" not in report
    assert "<svg" not in report
    assert "javascript-disabled:" in report
    assert "data-disabled:" in report



def test_markdown_report_exports_replay_linked_timeline_safely():
    result = {
        "player_name": "Player", "steamid": "1", "map_name": "de_mirage",
        "role_used": "rifler", "role_requested": "auto", "team_analysis": False,
        "warnings": [], "findings": [],
        "error_timeline": [{
            "round": 4, "tick": 12345, "time_in_round": 23.5,
            "is_error": True, "title": "<script>alert(1)</script>",
            "summary": "Проверяемый момент", "position": {
                "x": 10.0, "y": 20.0, "z": 30.0, "source": "player_snapshot",
                "source_tick": 12340,
            },
            "replay": {"match_id": "0123456789abcdef", "steamid": "1"},
        }],
    }
    output = build_markdown(result)
    assert "## Моменты для Replay" in output
    assert "Раунд 4, тик 12345" in output
    assert "23.50 с" in output
    assert "x=10.0, y=20.0, z=30.0" in output
    assert "match_id=0123456789abcdef" in output
    assert "<script>" not in output
