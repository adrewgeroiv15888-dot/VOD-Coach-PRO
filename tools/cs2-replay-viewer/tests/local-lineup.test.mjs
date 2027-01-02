import assert from 'node:assert/strict';
import test from 'node:test';
import {lineup,personalLinks} from '../local-import/lineup.mjs';

function sample(){
  const players=Array.from({length:11},(_,i)=>({id:i+1,side:i>=5&&i<10?3:2,
    played:i===0?2:i===10?1:3,name:'Rock',stats:[1,0,0]}));
  const rows=players.map(p=>({Sides:p.id===1?'202':p.id===11?'030':p.side===2?'232':'323'}));
  const rounds=[0,1,2].map(i=>({Number:i+1,Start:100*i,Live:100*i+10,End:100*i+90,conflicts:new Set(),
    roster:new Map(players.map(p=>[p.id,i===1?5-p.side:p.side]))}));
  const model={direct:true,rounds,confirmsAlive:(r,a,b,active)=>active.size===10&&active.has(11)===(r.Number===2)};
  return [{Rate:64,LineupV1:rows,Rounds:rounds},model,players];
}

test('two side changes, replacement and return keep local identities independent',()=>{
  const args=sample(),result=lineup(...args);
  assert.deepEqual(result.members.get(1),{late:false,bot:false,rounds:'1, 3'});
  assert.deepEqual(result.members.get(11),{late:true,bot:false,rounds:'2'});
  assert.equal(result.changes.length,2);
  args[0].LineupV1[10].Bot=true;
  assert.equal(lineup(...args).members.get(11).bot,true);
});

test('no inferred replacement for a copy, sparse frames, overlaps or unknown sides',()=>{
  for(const change of [
    m=>delete m.LineupV1,m=>m.LineupV1[10].Bot='true',m=>m.LineupV1[10].Sides='020',
    (m,o)=>o.direct=false,(m,o)=>o.confirmsAlive=()=>false,(m,o)=>o.rounds[1].conflicts.add(11),
    (m,o,p)=>p[0].played++,(m,o,p)=>{p[0].played++;m.LineupV1[0].Sides='232'},
    (m,o,p)=>p[10].side=3
  ]){
    const args=sample();change(...args);assert.equal(lineup(...args),undefined);
  }
});

test('links require active slots, the original totals and an unambiguous matching replay event',()=>{
  const [m,,players]=sample(),e={Tick:120,By:11,Victim:6,Assist:0},k={tick:120,by:11,victim:6,assist:0};
  m.Weapons={Events:[e]};
  const links=kills=>personalLinks(m,players[10],kills);
  assert.deepEqual(links([k]),[{index:1,tick:120,label:'Фраг'}]);
  for(const rows of [[],[k,k],[{...k,by:1}],[{...k,assist:2}]])assert.deepEqual(links(rows),[]);
  players[10].stats[0]=2;assert.deepEqual(links([k]),[]);
  players[10].stats[0]=1;e.Tick=k.tick=20;assert.deepEqual(links([k]),[]);
});
