import test from 'node:test';
import assert from 'node:assert/strict';
import {completeDeaths,tacticsView} from '../local-import/tactics.mjs';

const round={Start:1,Live:10,End:500,Number:1,Winner:2,
  roster:new Map([[1,2],[2,3],[3,2],[4,2],[5,3],[6,2]])};
const model={direct:true,rounds:[round]};
const event=(By,Victim,Tick)=>({By,Victim,Tick,Weapon:'Example',Assist:0,HS:false,Flash:false});
const meta=Events=>({Rate:64,Weapons:{Events}});
const player={id:1,played:1,stats:[1,0,0]};

function withRoster(selected,report,data){
  const players=Array.from({length:6},(_,i)=>({id:i+1,played:selected.played,
    stats:[0,data.Weapons?.Events.filter(e=>e.Victim===i+1).length,0]}));
  players[0]=selected;
  return tacticsView(selected,report,data,players);
}


test('one response credits multiple fallen allies through the inclusive 5.25 s boundary',()=>{
  const data=meta([event(2,3,12),event(2,4,20),event(2,6,25),event(1,2,348)]);
  const v=withRoster(player,model,data);
  assert.equal(v.rows[0].responses.length,1);
  assert.deepEqual(v.rows[0].responses[0].prior.map(e=>e.victim),[3,4,6]);
  assert.equal(v.sides.find(s=>s.side===2).trades,1);
  data.Weapons.Events.at(-1).Tick++;
  assert.deepEqual(withRoster(player,model,data).rows[0].responses[0].prior.map(e=>e.victim),[4,6]);
});

test('all enemy kills at the first tick survive. Simultaneous events cannot prove a response',()=>{
  const v=withRoster(player,model,meta([event(0,6,2),event(3,4,11),event(2,3,20),event(1,2,20)]));
  assert.equal(v.rows[0].openings.length,2);
  assert.equal(v.rows[0].responses.length,0);
  assert.equal(v.rows[0].throws,null);
  assert.equal(v.rows[0].won,true);
});

test('no cross-round response, no fabricated result and stable perspective on side switch',()=>{
  const r={...round,Number:2,Start:501,Live:510,End:700,Winner:0,roster:new Map([[1,3],[2,2],[3,3]])};
  const v=withRoster({...player,played:2},{...model,rounds:[round,r]},meta([event(2,3,498),event(1,2,511)]));
  assert.equal(v.rows[1].responses.length,0);
  assert.equal(v.rows[1].won,null);
  assert.equal(v.rows[1].side,3);
  assert.equal(v.sides.find(s=>s.side===3).scored,0);
});

test('copy, partial evidence, unknown participant, conflicting side or duplicate death fail closed',()=>{
  const e=event(1,2,20);
  assert.equal(withRoster(player,{...model,direct:false},meta([e])),null);
  assert.equal(withRoster(player,model,{}),null);
  assert.equal(withRoster(player,model,meta([e,event(55,3,22)])),null);
  assert.equal(withRoster(player,model,meta([e,e])),null);
  assert.equal(withRoster(player,{...model,rounds:[{...round,conflicts:new Set([2])}]},meta([e])),null);
  assert.equal(withRoster({...player,stats:[2,0,0]},model,meta([e])),null);
});

// Fixed counters, independent of event mutations below. Slots 1 and 3
// switch together at R5. The selected player need not take the first duel.
function conversionFixture(){
  const rounds=[3,3,2,0,2,3,2].map((Winner,i)=>{
    const side=i<4?3:2;
    return {Number:i+1,Start:100*i+1,Live:100*i+10,End:100*i+100,Winner,
      roster:new Map([[1,side],[2,5-side],[3,side],[4,5-side]]),conflicts:new Set()};
  });
  const report={direct:true,rounds};
  const data=meta([
    event(3,2,10),event(3,4,10),                // two same-side openings
    event(2,1,120),event(3,2,190),               // response, not another opening
    event(1,4,215),event(2,3,215),               // both sides
    event(1,2,315),                               // unknown winner
    event(0,3,410),event(2,4,415),event(1,2,420), // world and friendly kills
    event(4,4,523),                               // suicide only
    event(4,3,610),event(1,2,699)                 // near the recorded end
  ]);
  const players=[[4,1],[2,5],[3,3],[1,4]].map(([k,d],i)=>({id:i+1,played:7,stats:[k,d,0]}));
  const view=(id=1)=>tacticsView(players[id-1],report,data,players);
  return {view,report,players,data};
}

test('team conversion counts one round per opening tick and excludes unknown outcomes from ratios',()=>{
  const {view,data}=conversionFixture();
  const [ct,t]=view().conversion;
  assert.deepEqual(ct.won.items.map(x=>[x.number,x.tick,x.won]),[[1,10,true],[4,315,null]]);
  assert.equal(ct.won.known,1);
  assert.equal(ct.won.wins,1);
  assert.deepEqual(ct.lost.items.map(x=>x.number),[2]);
  assert.deepEqual(ct.mixed.items.map(x=>[x.number,x.tick]),[[3,215]]);
  assert.equal(ct.mixed.wins,0);
  assert.equal(ct.mixed.known,1);
  assert.deepEqual(t.won.items.map(x=>x.tick),[420]);
  assert.deepEqual(t.none.items.map(x=>[x.number,x.tick]),[[6,undefined]]);
  assert.deepEqual(t.lost.items.map(x=>x.tick),[610]);
  assert.deepEqual(view(3).conversion,[ct,t]);
  assert.equal(view(2).conversion[1].lost.items[0].number,1);
  data.Weapons.Events.reverse();
  assert.deepEqual(view().conversion,[ct,t]);
});

test('a missing foreign death invalidates tactics even when the selected player still reconciles',()=>{
  const {players,report,data,view}=conversionFixture();
  assert.equal(completeDeaths(players,report,data),true);
  data.Weapons.Events.shift();
  assert.equal(completeDeaths(players,report,data),false);
  assert.equal(view(),null);
  assert.equal(tacticsView(players[0],report,data),null);
  assert.equal(completeDeaths(players.slice(0,2),report,meta([event(1,2,20)])),false);
});

test('a partial roster, a missing live boundary or inconsistent foreign kills cannot prove conversion',()=>{
  for(const change of [
    ({players})=>players[3].played--,
    ({report})=>report.rounds[5].roster.delete(3),
    ({report})=>report.rounds[5].conflicts.add(3),
    ({report})=>report.rounds[5].roster.set(3,3),
    ({report})=>report.rounds[5].Live=0,
    ({report})=>report.rounds[6].Number=8,
    ({players})=>players[2].stats[0]++
  ]){
    const f=conversionFixture();change(f);
    assert.equal(f.view()?.conversion??null,null);
  }
});

test('an uncredited tail death or repeated victim cannot create an opening, disputed winners stay unknown',()=>{
  const {view,data,report,players}=conversionFixture();
  report.rounds[0].outcomeConflict=true;
  assert.equal(view().conversion[0].won.known,0);
  data.Weapons.Events.push(event(2,4,599));
  assert.equal(view(),null);
  players[3].stats[1]++;
  assert.equal(view(),null);
});

test('dropping the opposing opener cannot promote a later personal kill to an opening',()=>{
  const report={direct:true,rounds:[{...round,roster:new Map([[1,2],[2,3],[3,2],[4,3]])}]};
  const players=[[1,0],[1,1],[0,1],[0,0]].map(([k,d],i)=>({id:i+1,played:1,stats:[k,d,0]}));
  const data=meta([event(2,3,25),event(1,2,50)]);
  const view=()=>tacticsView(players[0],report,data,players);
  assert.equal(view().conversion[1].lost.items[0].tick,25);
  data.Weapons.Events.shift();
  assert.equal(view(),null);
  players[2].stats[1]='—';
  assert.equal(view(),null);
});
