"""Execute the desktop UI helpers without DEM files or external services."""
import shutil
import subprocess
from pathlib import Path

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
for(const [side,weapon] of [["CT","USP-S"],["T","Glock-18"]]){
  const html=loadout({side,weapons:[weapon],spent:650,money:150,armor:100,helmet:false});
  assert.ok(html.includes("Стартовая выдача "+weapon+" · бесплатно ($0)"));
  assert.ok(!html.includes("$200"));
}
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
      damage_audit:{coverage:"events",live_hp:22,post_hp:21,live_assists:1,post_assists:1,event_adr:22}};
    const a={players:{a:{name:'<img>'}},player_stats:{a:row}};
    const result=scoreAudit(a);
    assert.ok(!result.includes('<img>'));
    assert.ok(result.includes('<td>43.0</td><td>22.0</td>'));
    row.damage_audit.event_adr=null;
    assert.ok(scoreAudit(a).includes('<td>43.0</td><td>—</td>'));
    a.players.b={name:"Returning"};
    assert.match(scoreAudit(a),/Returning.*Нет статистики/);
    assert.equal(scoreAudit({player_stats:{a:{}}}),"");
    """)


def test_score_audit_parser_estimate_uses_participation_without_post_or_extra_flash():
    run(JS[JS.index("  function scoreAudit("):JS.index("  function statSource(")] + r"""
    const esc=String, note=String, fmt=x=>x??'—', fmtOneDecimal=x=>x==null?'—':x.toFixed(1);
    const h={coverage:"events",live_assists:3,post_assists:1,live_hp:81,post_hp:17,capped:79,event_adr:40.5};
    const p={rounds_played:2,flash_assists:2,damage_audit:h,scoreboard:{assists:4,adr:49,total_damage:98}};
    const render=()=>scoreAudit({player_stats:{a:p}});
    const cells=()=>Array.from(render().matchAll(/<td>(.*?)<\/td>/g),m=>m[1]);
    assert.match(render(),/ADR по попаданиям/);
    assert.doesNotMatch(render(),/round_end|HealthDamageTaken|dmg_health|ADR Go/);
    assert.match(render(),/FACEIT независимо не подтверждена/);
    assert.match(render(),/title="[^"]*5,25/);
    assert.deepEqual(cells().slice(2,13),['4','3','2','1','98','81','17','49.0','40.5','79','39.5']);
    delete h.coverage;
    assert.equal(cells()[12],'—');
    assert.equal(cells()[10],'—');
    assert.equal(cells()[11],'79');
    h.coverage='go_only';
    h.live_hp=h.event_adr=null;
    assert.equal(cells()[12],'39.5');
    assert.match(cells()[13],/Только попадания/);
    h.capped=0;
    assert.equal(cells()[12],'0.0');
    p.rounds_played=0;
    assert.equal(cells()[12],'—');
    p.rounds_played=2;
    h.capped=null;
    assert.equal(cells()[12],'—');
    """)


def test_player_symbol_weapon_displacement_and_trend_choices():
    assert 'data-trend="kd"' in HTML and 'data-trend="impact"' not in HTML
    assert 'class="profile-sight"' in JS
    run(section("function reviewRound", "function reviewParagraphs") +
        section("function replayLiveTick", "function configureReplayTimeline", HTML) +
        section("function awpMovement", "function utility") +
        section("function episodeWindow", "function openReplayAtTick", HTML) + r"""
const rd={round:1,start_tick:10,freeze_end_tick:30,end_tick:240,player_side:"CT",winner_side:"T",won:false,score:[0,1]};
const shot={event:"weapon_fire",round:1,tick:55,fields:{steamid:"1",weapon:"awp"}};
const obs={kind:"awp_shot",distance_xy:210,elapsed:2.12,round:1,tick:55,player:"1",samples:[52,188]};
const analysis={match_id:"a",steamid:"1",players:{1:{}},tick_rate:64,rounds:[rd],observations:[obs],shot_events:[shot]};
const selected="1",esc=String,note=String,roundTimeLabel=()=>"00:00";
const p={steamid:"1",tick:52,x:0,y:0,is_alive:true,health:90,side:"CT"};
const frames=[p,{...p,tick:188,x:210,health:60},{...p,steamid:"9",health:20}];
const snapshotsByRound=new Map([[1,frames]]);
const render=()=>evidenceRows(["awp_shot"]),html=render();
assert.match(html,/Раунд 1 · 00:00/);
assert.doesNotMatch(html,/тик |тики|Сверь|\?/);
assert.match(html,/90 HP → после 60 HP/);
assert.match(html,/Смещение по прямой · 210 ед/);
assert.match(html,/счёт после раунда 0:1/);
assert.match(html,/data-focus="1" data-round="1" data-tick="55"/);
assert.match(html,/data-tick="30" data-review-start.*data-tick="240" data-review-end/s);
rd.freeze_end_tick=60;
assert.match(render(),/Эпизод закупки недоступен в 2D/);
assert.doesNotMatch(render(),/data-proof="2D"/);
assert.match(render(),/data-proof="3D".*data-tick="55"/);
rd.freeze_end_tick=30;
assert.match(awpMovement(obs),/другой точке/);
analysis.timeline={status:"partial"};
frames.push({...p,health:12});
assert.match(render(),/Запись неполная/);
assert.doesNotMatch(render(),/210 ед|90 HP|12 HP|20 HP/);
frames.pop();
rd.score=[1,0];
assert.doesNotMatch(render(),/счёт после/);
analysis.shot_events.push(shot);
assert.doesNotMatch(render(),/data-proof|210 ед/);
analysis.shot_events.pop();
obs.player="9";
assert.equal(render(),"");
obs.player="1";
shot.fields.steamid="9";
assert.doesNotMatch(render(),/data-proof/);
shot.fields.steamid="1";
obs.tick=shot.tick=245;
assert.doesNotMatch(render(),/data-proof/);
assert.match(awpMovement({distance_xy:0,elapsed:2}),/округления/);
assert.match(awpMovement({distance_xy:null,elapsed:2}),/Нет двух позиций/);
""")


def test_desktop_radar_retains_free_offsets_and_resets_on_round_or_rewind():
    run(section("function radarPlacements", "function drawLiveRadar", HTML) + """
let snapshotsByTick=new Map(),replaySeconds=0,mapInfoLower=null;
const a={id:"a",x:100,y:100,name:"aaaaaaaa"},b={id:"b",x:189,y:100,name:"b"};
const initial=radarPlacements([a,b],290,260,currentRadarAnchors());
assert.equal(initial[0].label.x,112);
const seen=currentRadarAnchors();
for(const x of [188,189,188,189]){
  replaySeconds+=.125;
  const rows=radarPlacements([{...b,x},a],290,260,currentRadarAnchors());
  assert.deepEqual(rows.map(p=>p.id),["a","b"]);
  const box=rows[0].label;
  assert.ok(Math.abs(box.x-112)<=2 && box.y===92 && box.x+box.w<=x-9);
  assert.equal(rows[1].label.x-x,12);
  assert.equal(rows[0].x,a.x);
}
const kept=seen.get("a");
const moved=radarPlacements([{...a,x:104,y:102}],290,260,currentRadarAnchors());
assert.equal(moved[0].label.x,104+kept.dx);
assert.equal(moved[0].label.y,102+kept.dy);
assert.ok(!seen.has("b"));
replaySeconds=0;
assert.deepEqual(radarPlacements([b,a],290,260,currentRadarAnchors()),initial);
snapshotsByTick=new Map();
assert.equal(currentRadarAnchors().size,0);
const prior=currentRadarAnchors();
replaySeconds+=5;
assert.notEqual(currentRadarAnchors(),prior);
mapInfoLower={};
assert.equal(currentRadarAnchors(),null);
""")


def test_crowded_radar_can_slide_past_search_boundary_without_flipping():
    run(section("function radarPlacements", "function drawLiveRadar", HTML) + """
const anchors=new Map([["a",{dx:-34,dy:-48}]]);
const a={id:"a",x:120,y:120,name:"aaaaaaaa"},b={id:"b",x:100,y:98,name:"bbbb"};
function draw(y,x=120){
  const [p,q]=radarPlacements([{...b,y},{...a,x}],240,240,anchors);
  assert.deepEqual([p.id,p.x,p.y,q.id,q.x,q.y],["a",x,120,"b",100,y]);
  const box=p.label;
  assert.ok(box.y+box.h<=q.y-9 && box.y+box.h<=q.label.y);
  return [box.x-p.x,box.y-p.y];
}
assert.deepEqual(draw(98),[-34,-48]);
// A two-pixel movement used to shift the stationary player's name 24 px.
assert.deepEqual(draw(96),[-34,-49]);
assert.deepEqual(draw(95),[-34,-50]);
assert.deepEqual(draw(95),[-34,-50]);
assert.deepEqual(draw(109),[-34,-50]);
// Once the neighbour moves away, keep the newly valid offset even if A moves.
assert.deepEqual(draw(111,121),[-34,-50]);
assert.deepEqual(draw(111,121),[-34,-50]);
""")


def test_radar_zoom_keeps_labels_clear_and_does_not_repeat_displacement():
    run(section("function radarPlacements", "function drawLiveRadar", HTML) + """
const anchors=new Map([["a",{dx:48,dy:-8}]]);
const points=[{id:"a",x:100,y:120,name:"aaaaaaaa"},{id:"b",x:138,y:120,name:"bbbb"}];
function draw(scale){
  const rows=points.map(p=>({...p,x:p.x*scale,y:p.y*scale}));
  const [a,b]=radarPlacements(rows,300*scale,300*scale,anchors);
  assert.equal(a.x,100*scale);
  assert.equal(b.x,138*scale);
  assert.equal(a.label.w,68);
  assert.equal(a.label.y-a.y,-8);
  assert.ok(a.label.x>=b.x+9 && b.label.y+b.label.h<=a.label.y);
  return a.label.x-a.x;
}
assert.equal(draw(1),48);
const enlarged=draw(1.25);
assert.ok(enlarged>=56.5 && enlarged<=57);
assert.equal(draw(1.25),enlarged);
assert.equal(draw(1),48);
assert.equal(draw(1.25),enlarged);
assert.equal(draw(1),48);
""")


def test_radar_reset_reclaims_a_narrow_slot_and_revalidates_it_after_motion():
    run(section("function radarPlacements", "function drawLiveRadar", HTML) + """
let snapshotsByTick=new Map(),replaySeconds=2,mapInfoLower=null;
const anchors=currentRadarAnchors();
anchors.set("a",{dx:-34,dy:-78});
const points=[{id:"a",y:140},{id:"b",y:88},{id:"c",y:52}];
function draw(scale){
  const input=points.map(p=>({...p,name:"aaaaaaaa",x:120*scale,y:p.y*scale}));
  const rows=radarPlacements([...input].reverse(),300*scale,300*scale,currentRadarAnchors());
  const busy=input.map(p=>({x:p.x-9,y:p.y-9,w:18,h:18}));
  for(const [i,p] of rows.entries()){
    const {label,...player}=p;
    assert.deepEqual(player,input[i]);
    assert.ok(label);
    for(const b of busy)assert.ok(label.x+label.w<=b.x || b.x+b.w<=label.x ||
      label.y+label.h<=b.y || b.y+b.h<=label.y);
    busy.push(label);
  }
  return rows[0].label.y-rows[0].y;
}
const start=draw(1),near=draw(1.25),reset=draw(1);
assert.equal(start,-78);
assert.ok(near<=-90 && Math.abs(reset-near)<=12 && Math.abs(reset-start)<=1);
for(let i=0;i<4;i++){
  assert.equal(draw(1.25),near);
  assert.equal(draw(1.25),near);
  assert.equal(draw(1),reset);
  assert.equal(draw(1),reset);
}
draw(1.25);
assert.equal(anchors.get("a").base.dy,start);
assert.equal(anchors.get("a").base.base,undefined);
replaySeconds+=.125;
points[2].y=69; // A's original slot now contains C's marker.
draw(1.25);
assert.ok([...anchors.values()].every(anchor=>!anchor.base));
assert.notEqual(draw(1),start);
points.pop();
draw(1);
assert.ok(!anchors.has("c"));
draw(2);
replaySeconds=1;
assert.equal(currentRadarAnchors().size,0);
draw(2);
draw(1);
snapshotsByTick=new Map();
assert.equal(currentRadarAnchors().size,0);
""")


def test_radar_deep_zoom_cannot_carry_an_enlarged_gap_back_to_normal_scale():
    run(section("function radarPlacements", "function drawLiveRadar", HTML) + """
const anchors=new Map([["a",{dx:48,dy:-8}]]);
function draw(scale){
  const rows=[100,138].map((x,i)=>({id:i?"b":"a",name:i?"bbbb":"aaaaaaaa",x:x*scale,y:120*scale}));
  const [a,b]=radarPlacements(rows,300*scale,300*scale,anchors);
  const box=a.label;
  assert.equal(a.x,100*scale);
  assert.equal(b.x,138*scale);
  // The shortest free path can pass above or below the other dot.
  for(const p of [a,b]){
    assert.ok(box.x>=p.x+9 || box.x+box.w<=p.x-9 ||
      box.y>=p.y+9 || box.y+box.h<=p.y-9);
  }
  assert.ok(box.x>=b.label.x+b.label.w || box.x+box.w<=b.label.x ||
    box.y>=b.label.y+b.label.h || box.y+box.h<=b.label.y);
  const dx=box.x-a.x,dy=box.y-a.y;
  assert.ok(Math.hypot(Math.max(0,dx,-dx-box.w),Math.max(0,dy,-dy-box.h))<=88);
  return [dx,dy];
}
const distance=([x,y],[x0,y0])=>Math.hypot(x-x0,y-y0);
const initial=draw(1);
assert.deepEqual(initial,[48,-8]);
let previous;
for(let i=0;i<3;i++){
  const path=[1.25,2,3,4,4,1].map(draw);
  assert.deepEqual(path[3],path[4]);
  assert.ok(distance(path[4],path[5])<=12);
  assert.ok(distance(path[5],initial)<=8);
  if(previous)assert.deepEqual(path,previous);
  previous=path;
}
for(const level of [1.25,2,3,4,3,2,1.25])draw(level);
assert.ok(distance(draw(1),initial)<=8);
""")


def test_converging_names_share_a_gap_without_moving_either_marker():
    run(section("function radarPlacements", "function drawLiveRadar", HTML) + """
const a={id:"a",x:80,y:100,name:"aaaaaa"},b={id:"b",x:206,y:100,name:"bbbbb"};
const anchors=new Map([[a.id,{...a,dx:12,dy:-8,width:250,height:250}],
                       [b.id,{...b,dx:-58,dy:-8,width:250,height:250}]]);
const incoming={...b,x:202};
const rows=radarPlacements([incoming,a],250,250,anchors);
const [first,second]=rows;
assert.deepEqual(rows.map(r=>[r.id,r.x,r.y,r.label.y]),[["a",80,100,92],["b",202,100,92]]);
// The second label used to jump an entire line, despite three free pixels.
assert.equal(first.label.x,89);
assert.equal(second.label.x,144);
assert.ok(first.label.x+first.label.w<second.label.x);
assert.deepEqual(radarPlacements([a,incoming],250,250,anchors),rows);
""")


def test_joint_radar_placement_is_atomic_local_and_deterministic():
    layout = section("function radarPlacements", "function drawLiveRadar", HTML)
    scenario = """
const pins=new Map();
const rows=coords=>coords.map(([x,y],id)=>({x,y,id:String(id),name:"player"}));
const first=rows([[130,91],[128,131],[53,54],[127,110]]);
const next=rows([[132,94],[129,126],[56,49],[127,109]]);
radarPlacements(first,220,220,pins);
const before=new Map(pins);
const out=radarPlacements(next,220,220,pins);
assert.deepEqual(out,radarPlacements([...next].reverse(),220,220,new Map(before)));
assert.deepEqual(out,radarPlacements(next,220,220,pins)); // paused redraw
const shifts=out.map(({id,x,y,label:b},i)=>{
  assert.deepEqual([id,x,y],[next[i].id,next[i].x,next[i].y]);
  for(const other of out){
    assert.ok(b.x+b.w<=other.x-9 || other.x+9<=b.x || b.y+16<=other.y-9 || other.y+9<=b.y);
    const a=other.label;
    assert.ok(a===b || b.x+b.w<=a.x || a.x+a.w<=b.x || b.y+16<=a.y || a.y+16<=b.y);
  }
  const old=before.get(id);
  return Math.hypot(b.x-x-old.dx,b.y-y-old.dy);
});
"""
    # Two names can share a small adjustment. Unrelated offsets stay fixed.
    run(layout + scenario + "assert.deepEqual(shifts,[1,0,0,3]);")
    # Interrupt the bounded search. No tentative moves may leak to the old layout.
    limited = layout.replace("let budget=512", "let budget=1")
    assert limited != layout
    run(limited + scenario + "assert.deepEqual(shifts,[0,0,0,32]);")
