import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import kill, make
from vodcoach.analyzers.rounds import review_rounds


ROOT = Path(__file__).resolve().parents[1]


def test_round_timeline_has_killer_sides_and_countdown_clock():
    match = make(1, [kill(1, 10, "1", "6")], {1: "T"})
    row = review_rounds(match, "1")[0]
    event = row["kills"][0]
    assert event["attacker"] == "P1"
    assert event["victim"] == "P6"
    assert event["attacker_side"] == "T"
    assert event["victim_side"] == "CT"
    assert event["time"] == "0:10"
    assert event["clock_time"] == "1:45"


def test_map_hud_and_round_buy_ui_are_present():
    html = (ROOT / "vodcoach" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="map-tournament-top"' in html or 'class="map-tournament-top"' in html
    assert 'id="map-killfeed"' in html
    assert 'data-player-id="' in html
    assert "function roundBroadcast(selected,r)" in html
    assert "round-buy-team" in html
    assert "roundClockAt" in html
    assert "function renderLoadoutVisual(p)" in html
    assert "grenades:\"Гранаты\"" not in html
    assert "Compact, evidence-first replay layout" in html
    assert "function explainImpact" in html and 'level:"hypothesis"' in html
    assert "Replay · HUD" not in html


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_inline_app_javascript_parses():
    html = (ROOT / "vodcoach" / "web" / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>", html, flags=re.S)
    inline = "\n".join(script for script in scripts if script.strip())
    result = subprocess.run(
        ["node", "--check", "--input-type=commonjs", "-"],
        input=inline, capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert result.returncode == 0, result.stderr
