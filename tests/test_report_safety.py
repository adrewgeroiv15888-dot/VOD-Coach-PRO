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
