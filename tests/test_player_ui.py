"""Execute the desktop UI helpers without DEM files or external services."""
from pathlib import Path
import shutil
import subprocess

import pytest

WEB = Path(__file__).resolve().parents[1] / "vodcoach/web"
JS = (WEB / "tactical.js").read_text(encoding="utf-8")
HTML = (WEB / "index.html").read_text(encoding="utf-8")
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")


def run(code):
    subprocess.run(["node", "-"], input='const assert=require("node:assert/strict");\n' + code,
                   text=True, encoding="utf-8", check=True, timeout=10)


def section(start, end, source=JS):
    return source[source.index(start):source.index(end, source.index(start))]


def test_profile_identity_and_real_round_tooltips():
    run(section("function initials", "function badge") +
        section("function playerRounds", "function graphHint") + r"""
const esc=String;
assert.equal(initials("   жук"),"Ж");
assert.equal(initials("🦊player"),"🦊");
assert.equal(initials(" "),"?");
const a={steamid:"1",rounds:[{round:27},{round:28}],kills:[
 {round:27,attacker:"1",victim:"2",is_duel:true},
 {round:27,attacker:"1",victim:"1",is_duel:false}]};
const rows=playerRounds(a);
assert.deepEqual(rows[1],{round:28,kills:0,deaths:0});
assert.match(roundGraph(rows,"kills",false),/Раунд 27 — убийств 1 \/ смертей 1/);
assert.match(roundGraph(rows,"deaths",true),/Round 28 — kills 0 \/ deaths 0/);
a.timeline={status:"partial"};
assert.equal(playerRounds(a)[1].kills,null);
""")


def test_tactical_clock_uses_freeze_boundary_not_round_number():
    run(section("function roundTimeLabel", "function tacticalEvidence") + """
const a={tick_rate:64,rounds:[{round:41,start_tick:10,freeze_end_tick:200,end_tick:9000}]};
assert.equal(roundTimeLabel(a,41,136),"Заморозка −00:01");
assert.equal(roundTimeLabel(a,41,200),"00:00");
assert.equal(roundTimeLabel(a,41,4104),"01:01");
assert.equal(roundTimeLabel(a,42,4104),"—");
assert.equal(roundTimeLabel(a,41,9001),"—");
""")


def test_coincident_radar_points_keep_anchors_and_separate_labels():
    run(section("function radarPlacements", "function drawLiveRadar", HTML) + """
const points=Array.from({length:10},(_,i)=>({id:String(i),x:115,y:115,name:"long-player-name"}));
const rows=radarPlacements(points,230,230);
assert.deepEqual(rows,radarPlacements([...points].reverse(),230,230));
for (const [i,r] of rows.entries()){
 assert.equal(r.x,115);assert.equal(r.y,115);
 const a=r.label;
 assert.ok(a && a.x>=0 && a.y>=0 && a.x+a.w<=230 && a.y+a.h<=230);
 for(const {label:b} of rows.slice(0,i))
   assert.ok(a.x+a.w<=b.x || b.x+b.w<=a.x || a.y+a.h<=b.y || b.y+b.h<=a.y);
}
""")
    draw = section("function drawMapSingle", '$("#resetReplayZoom").onclick', HTML)
    assert draw.index("radar-death") < draw.index("drawLiveRadar(")


def test_loadout_uses_real_icons_and_distinguishes_armor_states():
    run(section("const normalize = (w)", "function arsenal") + """
const esc=String;
assert.equal(armorState(0,false)[1],"Без брони");
assert.equal(armorState(100,false)[0],"armor");
assert.equal(armorState(72,true)[0],"armorhelmet");
assert.equal(armorState(100,null)[0],"");
assert.equal(armorState(null,true)[1],"Броня неизвестна");
assert.match(loadout({armor:90,helmet:true,weapons:["AK-47","Flashbang"]}),/armor_helmet.svg/);
assert.match(equipmentIcon("Smoke Grenade"),/smokegrenade.svg/);
assert.equal(equipmentIcon("unknown"),"unknown");
assert.match(radarInventory({armor:90,inventory:"Kevlar + Helmet, AK-47"}).badge,/armor_helmet.svg/);
assert.match(radarInventory({armor:90,inventory:"Kevlar Vest"}).badge,/armor.svg/);
assert.equal(radarInventory({armor:90}).badge,"");
""")


def test_score_audit_keeps_live_and_board_distinct_and_escapes_names():
    run(JS[JS.index("  function scoreAudit("):JS.index("  function statSource(")] + """
    const esc=x=>String(x).replaceAll('<','&lt;'), note=x=>x, fmt=x=>x??'—',
      fmtOneDecimal=x=>x==null?'—':x.toFixed(1);
    const row={scoreboard:{assists:2,total_damage:43,adr:43},rounds_played:1,
      damage_audit:{live_hp:22,post_hp:21,live_assists:1,post_assists:1,event_adr:22}};
    const a={players:{a:{name:'<img>'}},player_stats:{a:row}};
    const result=scoreAudit(a);
    assert.ok(!result.includes('<img>'));
    assert.ok(result.includes('<td>43.0</td><td>22.0</td>'));
    row.damage_audit.event_adr=null;
    assert.ok(scoreAudit(a).includes('<td>43.0</td><td>—</td>'));
    assert.equal(scoreAudit({player_stats:{a:{}}}),"");
    """)
