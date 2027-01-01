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
    assert 'id="page-replay"' in html and 'id="page-performance"' in html
    assert 'id="page-3d"' in html and 'id="viewerFrame"' in html
    assert 'id="page-coach"' in html and 'id="mapHud"' in html
    assert 'async function openDemoPicker' in html
    assert 'data-page="performance"' in html and 'class="match-team-tables"' in html
    assert 'id="sub-events"' not in html
    assert 'id="mapInner"' in html and 'id="mapInnerLower"' in html
    assert 'id="mapFloorPair"' in html and 'id="mapLowerPanel"' in html
    assert 'id="floorSelect"' not in html
    assert 'data-sub="player"' not in html and 'id="sub-player"' not in html
    assert "const onFloor=" in html and "verticalsections" in html
    assert "function currentFrame()" in html
    assert "frameIndexAtTick" in html and "setReplayElapsed" in html
    assert 'aria-label="Время раунда в секундах"' in html
    assert 'slider.max=String(duration)' in html
    assert "function startReplay2D()" in html and "setReplayElapsed(next)" in html
    assert "function applyReplayZoom()" in html and "zoomReplay2D" in html
    assert 'id="zoomIn2d"' in html and 'id="zoomOut2d"' in html
    assert 'id="resetReplayZoom"' in html
    assert 'svg.style.cssText="position:absolute;inset:0;width:100%;height:100%;overflow:visible"' in html
    assert 'upper.has_lower_level?await api' in html and 'drawMapSingle(mapInfoLower,true,"mapInnerLower","lower")' in html
    assert 'classList.toggle("has-lower-floor",!!mapInfoLower)' in html
    assert '"radar_x","radar_y"' in html
    assert 'style.aspectRatio=width+"/"+height' in html
    assert 'id="play2d"' in html and 'id="tickLabel"' in html
    assert 'data-speed="2"' in html and 'data-speed="4"' in html and 'data-speed="8"' in html
    assert 'textContent=(snap<freezeTick?"BUY · ":"")+clock' in html
    assert "freezeTick=replayLiveTick(roundData)" in html
    assert 'freezeTick==null?"—"' in html
    assert 'skull.textContent="☠"' in html
    assert 'function snapshotAlive(p)' in html
    assert 'p.is_alive===true||p.is_alive===1' in html
    assert "snapshotsByTick.get(t0)" in html and "snapshotsByRound.get(Number(x.round))" in html
    assert "replaySnapshots.filter(x=>Number(x.tick)===t0)" not in html
    assert 'id="sub-utility"' in html and 'data-sub="utility"' in html
    assert 'id="page-compare"' in html and 'data-page="compare"' in html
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
    assert 'function openReplayAtTick(tick)' in html
    assert 'function renderTrainingPages()' in html and "Следующее действие" in html
    assert "Подтверждённые факты" in html and "Что проверить в демке" in html
    assert 'id="workspaceToggle"' in html and 'id="sidebarBackdrop"' in html
    assert '.layout{display:block!important' in html
    assert 'transform:translateX(calc(-100% - 24px))' in html
    assert 'main{width:100%!important;max-width:none!important;margin:0!important' in html
    assert '#page-3d .viewer{height:calc(100vh - 145px)!important' in html
    assert '.map-floor-pair.has-lower-floor{grid-template-columns:repeat(2,minmax(0,1fr))}' in html
    assert '#page-replay .map-viewport .map-hud{width:min(820px,calc(100% - 24px))!important;max-width:calc(100% - 24px)!important' in html
    assert "function renderMicroMechanics()" in html
    assert "u/s" not in html and "mode_observed" not in html
    assert 'data-sub="player"' not in html
    assert '@media(max-width:760px)' in html
    assert "function drawMap()" in html and "function snapshotAlive(p)" in html
    assert "AI Coach" in html
    assert 'id="page-training"' in html and 'id="page-goals"' in html
    assert 'id="page-tactical"' in html and 'id="tacticalInsights"' in html
    assert "firstDuels" not in html or "tacticalInsights" in html
    assert 'id="deathReviews"' in html
    assert 'id="coachEpisodes"' in html and "function renderCoachEpisodes()" in html
    assert "function renderDeathReviews()" in html and "function renderCoachEpisodes()" in html
    assert "Как менялась численность" in html and "Численность после контакта не установлена" in html
    assert "Первый зарегистрированный фраг" in html and "кто первым потерял игрока" in html and "kill timeline" not in html
    assert "data-key-moment-tick" in html and "data-coach-episode-tick" in html
    assert "data-training-tick" in html and "Открыть исходный эпизод" in html
    assert not re.search(r"(?<!\$)\$\([^)]*\)\.forEach", html)
    # The 3D scene is hidden behind an opaque error/loading layer, not fake white placeholders.
    viewer_html = (ROOT / "tools" / "cs2-replay-viewer" / "frontend" / "index.html").read_text(encoding="utf-8")
    viewer_main = (ROOT / "tools" / "cs2-replay-viewer" / "frontend" / "src" / "main.ts").read_text(encoding="utf-8")
    scene = (ROOT / "tools" / "cs2-replay-viewer" / "src" / "lib" / "renderer" / "ReplayScene.ts").read_text(encoding="utf-8")
    assert ".loading{background:#080d14!important" in viewer_html
    assert "statusRouteRecoveries" in viewer_main
    assert "const ownView = this.selectedPlayer === steamId && this.cameraMode === 'player';" in scene
    assert "visual.body.visible = !ownView && (visual.agentModel !== null || visual.lowPolyParts.some(part => part.visible));" in scene
    assert ".hud-score{font-size:18px!important}" in viewer_html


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


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_header_uses_live_viewer_return_and_recovers_unloaded_frame():
    html = (ROOT / "vodcoach/web/index.html").read_text(encoding="utf-8")
    fn = re.search(r"function returnFromViewer\(\)\{.*?\n\}", html, re.S).group()
    assert '$("#close3d").onclick=returnFromViewer' in html
    subprocess.run(["node", "-"], input=fn + """
const assert = require('node:assert/strict');
const analysis={match_id:"a"}, panel={hidden:false};
let clicked=0, reset=0, later, discarded=0;
let viewerSession={report:'current',seq:1,ack:1};
function discardViewer(){discarded++;viewerSession=null}
const control={click(){clicked++}};
const frame={contentDocument:{getElementById:id=>id==='return2d'?control:null}};
control.ownerDocument=frame.contentDocument;
const $=s=>s==='#viewerFrame'?frame:panel;
const page=n=>{assert.equal(n,'replay');reset++};
const setTimeout=cb=>{later=cb};
returnFromViewer();
assert.equal(clicked,1);
panel.hidden=true; // viewer sent return-2d and seek has started
later();
assert.equal(reset,0);
panel.hidden=false;
returnFromViewer();
later();
assert.equal(reset,1);
viewerSession.seq++;
returnFromViewer();
assert.equal(discarded,1);
assert.equal(clicked,2);
assert.equal(reset,2);
frame.contentDocument=null;
returnFromViewer();
assert.equal(reset,3);
""", text=True, encoding="utf-8", check=True, timeout=10)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_roster_uses_one_frame_at_side_switch_and_rejoin():
    html = (ROOT / "vodcoach/web/index.html").read_text(encoding="utf-8")
    helpers = html[html.index("function openingRoster"):html.index("function showRound(n)")]
    side = html[html.index("function normMatchSide"):html.index("function buildMatchTeamContext")]
    assert "fullFrame=frameRoster(fullFrame)" in html
    subprocess.run(["node", "-"], input=side + helpers + """
const assert=require("node:assert/strict");
const row=(steamid,tick,side="T")=>({steamid,tick,side});
const initial=[1,2,3,4,5].map(id=>row(id,40));
const later=[2,3,4,5,6].map(id=>row(id,80));
const all=[row(7,30),...later,...initial,row(5,40),row(8,40,"spectator")];
assert.deepEqual(openingRoster(all,35).map(x=>x.steamid),[1,2,3,4,5]);
assert.deepEqual(frameRoster(later).map(x=>x.steamid),[2,3,4,5,6]);
assert.equal(frameRoster([...later,row(7,80)]).length,6);
""", text=True, encoding="utf-8", check=True, timeout=10)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_dashboard_renders_for_report_owner_and_discards_late_history():
    html = (ROOT / "vodcoach/web/index.html").read_text(encoding="utf-8")
    helpers = html[html.index("function hudFmt"):html.index("const REPORT_VERSION")]
    helpers += html[html.index("function comparisonRows"):html.index("function renderComparePage")]
    side = html[html.index("function normMatchSide"):html.index("function buildMatchTeamContext")]
    subprocess.run(["node", "-"], input=helpers + side + r"""
const assert=require("node:assert/strict");
const nodes=new Map(),esc=String,selected='other';
assert.equal(fmtOneDecimal(1881/20,1881,20),'94.1');
assert.equal(fmtOneDecimal(1841/20,1841,20),'92.1');
assert.equal(fmtOneDecimal(94.05),'94.1');
assert.equal(fmtOneDecimal(94.049),'94.0');
assert.equal(fmtOneDecimal(100,2000,20),'100.0');
assert.equal(fmtOneDecimal(0,0,20),'0.0');
assert.equal(fmtOneDecimal(Infinity),'—');
assert.equal(historyADR({adr:94,adr_damage:1881,adr_rounds:20}),'94.1');
assert.equal(historyADR({adr:null,adr_damage:1881,adr_rounds:20}),'—');
assert.equal(historyADR({adr:94,adr_damage:2000,adr_rounds:20}),'94.0');
assert.equal(fmtOneDecimal(2043/22,2043,22),'92.9');
assert.equal(fmtOneDecimal(null,0,20),'—');
const $=s=>{
 if(!nodes.has(s))nodes.set(s,{style:{},querySelectorAll:()=>[],appendChild:()=>{}});
 return nodes.get(s);
};
const buttons=['kd','win','adr','impact'].map(trend=>({dataset:{trend},classList:{toggle(){}}}));
const $$=s=>s==='.aim-trend-tabs button'?buttons:[];
const document={createElement:()=>({})};
const api=async()=>[{steamid:'a',match_id:'m',map_name:'de_nuke'},
                     {steamid:'other',match_id:'n',map_name:'de_mirage'}];
let analysis={steamid:'a',players:{a:{name:'Alpha'}},personal_stats:{kd:0.5,kills:1,deaths:2},
 rounds:[{round:1,won:true},{round:2,player_side:'CT',winner_side:'T'},{round:3}],
 kills:[{round:1,victim:'a',attacker:'b'}]};
(async()=>{
 renderHud();
 await Promise.resolve();
 assert.match($('#hudTrend').innerHTML,/<circle/);
 assert.match($('#hudFacts').innerHTML,/Нет подтверждённых/);
 const sample={rounds:analysis.rounds,personal_stats:{rounds_played:3,opening:{wins:0,attempts:2},
   situations:{traded_deaths:1,untraded_deaths:1,multikill_rounds:0},
   utility:{available:true,rounds_with_throws:1}},
   timeline:{diagnostics:{skipped:4,sources:{shot_events:{skipped:4},kills:{skipped:0}}}}};
 const raw=JSON.stringify(sample);
 renderHudFacts(sample);
 assert.equal(JSON.stringify(sample),raw);
 const facts=$('#hudFacts').innerHTML;
 assert.doesNotMatch(facts,/svg|100|%/);
 assert.match(facts,/Первые дуэли.*0 \/ 2/);
 assert.match(facts,/Тебя разменяли.*1 \/ 2/);
 assert.match(facts,/Два фрага.*0 \/ 3/);
 assert.match(facts,/Броски гранат.*1 \/ 3/);
 sample.timeline.diagnostics.sources.kills.skipped=1;
 renderHudFacts(sample);
 assert.doesNotMatch($('#hudFacts').innerHTML,/дуэли|разменяли|фрага/);
 assert.match($('#hudFacts').innerHTML,/Броски/);
 sample.timeline.diagnostics.sources.kills.skipped=0;
 sample.personal_stats={opening:{wins:2,attempts:1},situations:{traded_deaths:0},utility:{available:false}};
 renderHudFacts(sample);
 assert.doesNotMatch($('#hudFacts').innerHTML,/button/);
 assert.equal($('#hudPlayerName').textContent,'Alpha');
 assert.equal($('#hudWinRate').textContent,'50.0%');
 assert.match($('#hudRounds').innerHTML,/unknown/);
 assert.match($('#hudRecommendations').innerHTML,/K\/D/);
 assert.match($('#hudRecentMatches').innerHTML,/de_nuke/);
 assert.doesNotMatch($('#hudRecentMatches').innerHTML,/de_mirage/);
 buttons[1].onclick();
 assert.equal($('#hudTrend').innerHTML.match(/<circle/g).length,2);
 buttons[2].onclick();
 assert.match($('#hudTrend').innerHTML,/нужны/);
 const late=renderHudRecent();
 analysis={steamid:'other'};
 $('#hudRecentMatches').innerHTML='new';
 await late;
 assert.equal($('#hudRecentMatches').innerHTML,'new');
 analysis=null;
 await renderHudRecent();
 assert.equal($('#hudMatches').textContent,2);
 assert.match($('#hudRecentMatches').innerHTML,/de_mirage/);
})().catch(err=>{console.error(err);process.exitCode=1});
""", text=True, encoding="utf-8", check=True, timeout=10)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_roster_diagnostic_anonymizes_and_counts_before_deduplication():
    html = (ROOT / "vodcoach/web/index.html").read_text(encoding="utf-8")
    helpers = html[html.index("function frameRoster"):html.index("function showRound(n)")]
    side = html[html.index("function normMatchSide"):html.index("function buildMatchTeamContext")]
    diag = html[html.index("function rosterEvidence"):html.index("function updateRosterEvidence")]
    subprocess.run(["node", "-"], input=side + helpers + diag + """
const assert=require("node:assert/strict"),snapshotAlive=p=>p.is_alive;
const ids=Array.from({length:6},(_,i)=>'7656119999999999'+i);
const rows=ids.map(steamid=>({steamid,side:'T',tick:80,is_alive:true,name:'hidden'}));
rows.push({...rows[0],is_alive:false}, {side:'spectator',tick:1});
const text=rosterEvidence(rows,ids,80,64,ids[0]);
assert.ok(text.includes("T 6 (живы 5)"));
assert.ok(text.includes("дубли 1 · неизвестно 1 · вне окна 1"));
assert.ok(text.includes("#1* T погиб @80 дубль"));
assert.doesNotMatch(text,/765611|hidden/);
assert.match(rosterEvidence([],ids,81,64,null),/Нет снимка/);
""", text=True, encoding="utf-8", check=True, timeout=10)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_archive_open_requires_listed_revision_and_cancels_on_filter_change():
    html = (ROOT / "vodcoach/web/index.html").read_text(encoding="utf-8")
    api = html[html.index("const reportContexts="):html.index("async function pollApi")]
    intent = html[html.index("let reportIntent="):html.index("// The report owner is fixed")]
    controls = html[html.index("function cancelHistoryOpen"):html.index("let knowledgeSequence")]
    subprocess.run(["node", "-"], input=r"""
const assert=require('node:assert/strict');
const window={addEventListener(){}};
let selected=null, analysis=null, viewerSession=null,faceitNames={}, opened=0, filter, reply;
const renderAnalysis=()=>opened++, page=()=>{};
const button={isConnected:true,setAttribute(){this.busy=true},removeAttribute(){this.busy=false}};
function $(selector){
 if(selector==='#historyList')return {addEventListener(name,fn){filter=fn}};
 if(selector.includes('aria-busy'))return button.busy?button:null;
 return {};
}
const tag='a'.repeat(64);
""" + api + intent + controls + r"""
function fetch(url,opts){
 assert.equal(opts.headers['If-Match'],'"'+tag+'"');
 return new Promise(resolve=>reply=etag=>resolve({
  ok:true,headers:{get:k=>k==='ETag'?etag:'local'},json:async()=>({match_id:'m',steamid:'1'})
 }));
}
(async()=>{
 const start=()=>openSaved(button,'m','1',false,tag);
 const a=start(),late=reply;
 filter({target:{closest:()=>true}});
 assert(!button.disabled);
 const b=start();
 reply('"other"');
 await b;
 assert.equal(opened,0);
 const c=start();
 reply('"'+tag+'"');
 await c; late('"'+tag+'"');await a;
 assert.equal(opened,1);
 assert.equal(selected,'1');
 assert.equal(reportContexts.get(analysis),'local');
})().catch(e=>{console.error(e);process.exitCode=1});
""",
                   text=True, encoding="utf-8", check=True, timeout=10)
