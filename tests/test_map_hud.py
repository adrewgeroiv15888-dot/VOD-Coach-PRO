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
    assert 'id="page-review"' in html
    assert 'id="page-demo"' in html and 'data-page="demo"' in html
    assert 'id="page-replay"' in html
    assert 'id="page-performance"' in html
    assert 'id="page-3d"' in html and 'id="viewerFrame"' in html
    assert 'id="page-coach"' in html
    assert 'id="mapHud"' in html
    assert 'async function openDemoPicker' in html
    assert 'id="playerStats"' in html and 'data-page="performance"' in html
    assert 'id="sub-events"' not in html
    assert 'id="mapInner"' in html
    assert "preserveAspectRatio" in html
    assert 'id="floorSelect"' in html
    assert "onFloor" in html and "radar_level" in html
    assert "frameTicks" in html
    assert "function currentFrame()" in html
    assert "const idx=Math.max(0,Math.min(frameTick" in html
    assert '"radar_x","radar_y"' in html
    assert 'style.aspectRatio=width+"/"+height' in html
    assert 'id="play2d"' in html
    assert 'data-trend="kd"' in html and 'data-trend="adr"' in html
    assert 'data-trend="win"' in html and 'data-trend="impact"' in html
    assert 'textContent=(snap<freezeTick?"BUY · ":"")+clock' in html
    assert 'data-speed="2"' in html and 'data-speed="4"' in html and 'data-speed="8"' in html
    assert 'function startReplay2D()' in html and 'frameTick+0.12*replay2dSpeed' in html
    assert 'setupReplay().then(()=>startReplay2D())' in html
    # Responsive workspace: document owns vertical scrolling and pages grow naturally.
    assert "body{min-height:100dvh;overflow-y:auto}" in html
    assert ".layout{display:grid;grid-template-columns:clamp(210px,18vw,264px) minmax(0,1fr)" in html
    assert "main{display:block;width:100%;max-width:none;min-width:0;min-height:100dvh;height:auto" in html
    assert "main>section{display:block;width:100%;max-width:none;min-width:0}" in html
    assert ".map-viewport{position:relative;isolation:isolate;display:flex" in html
    assert "height:clamp(320px,65dvh,720px)" in html
    assert "#page-3d iframe.viewer{display:block;width:100%;max-width:100%;height:clamp(420px,68dvh,900px)" in html
    assert "@media(max-width:760px)" in html
    assert "function drawMap()" in html
    assert "function snapshotAlive(p)" in html
    assert "freezeTick=Number(roundData.freeze_end_tick" in html
    assert "snap<freezeTick" in html
    assert 'id="sidebarToggle"' in html and 'id="primarySidebar"' in html
    assert ".layout.sidebar-collapsed{grid-template-columns:0 minmax(0,1fr)}" in html
    assert "transform:translateX(-100%)" in html
    assert ".map-viewport .map-hud{position:absolute!important;left:50%!important" in html
    assert "grenade_trajectories" in html and "createElementNS" in html and "polyline" in html
    assert "rounds.map((r,i)" in html
    assert "AI Coach" in html
    assert not re.search(r"(?<!\$)\$\([^)]*\)\.forEach", html)
    assert 'id="page-training"' in html and 'id="page-goals"' in html
    assert '@media(max-width:560px)' in html
    assert '@media(max-width:1100px){.layout{grid-template-columns:1fr}' not in html
    # Current workspace uses a two-column grid with a sticky sidebar;
    # mobile layout intentionally switches to a stacked navigation row.
    assert ".aim-sidebar{position:sticky;top:0" in html
    assert ".layout{display:flex;flex-direction:column;align-items:stretch;width:100%;min-height:100dvh}" in html
    assert "main{display:block;width:100%;max-width:none;min-width:0;min-height:100dvh;height:auto" in html
    assert "grid-template-areas" not in html
    assert 'map-hud-rosters' in html
    assert 'map-hud-clock' in html
    # Regression: unavailable K/D must not be coerced from None to 0.
    assert "ps.kd!=null&&ps.kd!==\"\"" in html
    # 3D HUD must not show a future player sample before the first observed frame.
    replay_ui = (ROOT / "tools" / "cs2-replay-viewer" / "frontend" / "src" / "main.ts").read_text(encoding="utf-8")
    assert "return found >= 0 ? frames[found] : null;" in replay_ui
    assert "grid-template-columns:minmax(0,1fr) auto minmax(0,1fr)" in html
    assert 'skull.textContent="☠"' in html
    assert 'is_alive===false' in html

    assert "snapshotsByTick.get(t0)" in html and "snapshotsByRound.get(Number(x.round))" in html
    assert "replaySnapshots.filter(x=>Number(x.tick)===t0)" not in html
    assert 'id="sub-utility"' in html and 'id="page-compare"' in html and 'data-page="compare"' in html
    # Match-centre regression: two team tables, HS% prominence, round score and complete kill feed.
    assert 'data-sub="player"' in html and 'data-sub="rounds"' in html and 'data-sub="kills"' in html
    assert 'id="matchRoundHistory"' in html and 'id="matchKillFeed"' in html
    assert "function renderMatchCenter()" in html and "function normMatchSide(value)" in html
    assert "function buildMatchTeamContext()" in html and "sideAByRound" in html
    assert "function renderPerformancePage()" in html and 'id="performanceMetrics"' in html
    assert "function playerTableRows(teamKey,ctx)" in html
    assert "function playerTableHtml(teamKey,ctx)" in html
    assert 'class="match-team-tables"' in html
    assert "<th>HS%</th>" in html and "hs-emphasis" in html
    assert 'data-player-id="' not in html and "match-player-kda" not in html
    assert "SteamID скрыты" in html
    assert "match-round-disclosure" in html and "round-buy-grid" in html
    assert "winner_side" in html and "attacker_side" in html and "victim_side" in html
    assert '/3d-viewer/?demo=' in html
    assert 'function buildMatchTeamContext()' in html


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
