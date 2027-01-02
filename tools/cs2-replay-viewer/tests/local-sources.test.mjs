import test from 'node:test';
import assert from 'node:assert/strict';
import {overview} from '../local-import/overview.mjs';
import {ratio} from '../local-import/sources.mjs';

function match(){
  const rows=[[0,1,0],[0,1,0],[1,0,0],[2,1,0]];
  const Players=rows.map(([K,D,A])=>({K,D,A,Played:1,Available:true,ADR:40,Contributed:1}));
  const kills=[[4,1,15],[4,2,20],[3,4,25]].map(([by,victim,tick])=>({by,victim,tick,assist:0}));
  const Events=kills.map(k=>({Tick:k.tick,By:k.by,Victim:k.victim,Assist:0}));
  const Board={1:{KDA:[1,1,1],LateAssists:1,Damage:[50,40,38,10]}};
  const rounds=[{Number:1,Start:1,Live:10,End:500,Winner:3,
    roster:new Map([[1,3],[2,3],[3,3],[4,2]]),conflicts:new Set()}];
  const model={direct:true,rounds,teams:new Map()};
  const meta={Players,Rate:64,Rounds:rounds,Sources:{Board,Counts:[3]},Weapons:{Events,Damage:{1:{Total:40}}}};
  const read=()=>overview(meta,model,kills).players[0];
  return {read,model,meta,kills};
}
test('round exact HP fractions half up and leave primary live totals intact',()=>{
  assert.deepEqual([1881,1841,1855,0,200].map(n=>ratio(n,20)),['94.1','92.1','92.8','0.0','10.0']);
  const {read,meta,model}=match();
  const p=read();
  assert.deepEqual(p.stats,[0,1,0,'40.0','100.0%']);
  assert.match(p.sources[0],/0\/1\/0.*1\/1\/1.*после исхода 1/);
  assert.match(p.sources[1],/40\.0.*50\.0.*38\.0/);
  assert.match(p.sources.at(-1),/1\/1.*0\/1.*раунде 1/);
  meta.Sources.Board[1].Damage[0]++;
  assert.ok(!read().sources.some(s=>s.includes('ADR')));
  model.direct=false;assert.deepEqual(read().sources,[]);
  model.direct=true;delete meta.Sources;assert.deepEqual(read().sources,[]);
});
test('withhold last-victim comparison on incomplete, conflicting or ambiguous ledger',()=>{
  for(const change of [
    ({kills})=>kills.pop(),
    ({kills})=>kills[1].assist=2,
    ({meta})=>meta.Players[3].K++,
    ({meta})=>meta.Players[0].Contributed=0,
    ({meta})=>meta.Sources.Counts[0]--,
    ({model})=>model.rounds[0].conflicts.add(2),
    ({kills,meta})=>kills[1].tick=meta.Weapons.Events[1].Tick=15,
    ({model})=>model.rounds[0].Live=0
  ]){
    const fixture=match();change(fixture);
    assert.ok(!fixture.read().sources.some(s=>s.includes('KAST')));
  }
});
