import test from 'node:test';
import assert from 'node:assert/strict';
import {overview} from '../local-import/overview.mjs';
import {comparison} from '../local-import/comparison.mjs';

const model={direct:true,rounds:[
  {Number:1,Start:1,Live:10,End:500,roster:new Map([[1,3],[2,2],[3,3]])},
  {Number:2,Start:501,Live:510,End:1000,roster:new Map([[1,2],[2,3],[3,2]])},
]};
const event=(By,Victim,Tick)=>({By,Victim,Tick,Assist:0,HS:false,Flash:false});
const meta={Rate:64,Weapons:{Events:[event(2,3,10),event(1,2,346),event(1,2,510)]}};
const players=[
  {id:1,played:2,stats:[2,0,0,'96.5','100.0%']},
  {id:2,played:2,stats:[1,2,0,'—','50.0%']},
  {id:3,played:2,stats:[0,1,0,'—','—']},
];

test('comparison uses independent side rosters, match-only ADR/KAST and credited responses',()=>{
  const compare=comparison(players,model,meta);
  assert.deepEqual(compare(1,2,0).map(r=>r.slice(1)),[
    [2,2],['2 / 0 / 0','1 / 2 / 0'],['96.5','—'],['100.0%','50.0%'],['1 / 0','1 / 1'],[1,0],
  ]);
  assert.deepEqual(compare(1,2,3).map(r=>r.slice(1)),[
    [1,1],['1 / 0 / 0','0 / 1 / 0'],['—','—'],['—','—'],['0 / 0','0 / 1'],[1,0],
  ]);
  assert.deepEqual(compare(2,1,2).map(r=>r.slice(1)),[
    [1,1],['1 / 1 / 0','1 / 0 / 0'],['—','—'],['—','—'],['1 / 0','1 / 0'],[0,0],
  ]);
});

test('comparison requires two distinct full participants and a direct import',()=>{
  const compare=comparison(players,model,meta);
  for(const args of [[1,1,0],[1,0,0],[1,4,0],[1,2,1]])assert.equal(compare(...args),null);
  assert.equal(comparison(players,{...model,direct:false},meta)(1,2,0),null);
  assert.equal(comparison([players[0],{...players[1],played:1}],model,meta)(1,2,0),null);
});

test('missing event evidence leaves independent totals and never fabricates a side or a zero',()=>{
  for(const input of [{},{...meta,Weapons:{Events:meta.Weapons.Events.slice(1)}}]){
    const compare=comparison(players,model,input);
    assert.equal(compare(1,2,3),null);
    const rows=compare(1,2,0);
    assert.equal(rows[1][2],'1 / 2 / 0');
    assert.equal(rows[4][1],'—');
    assert.equal(rows[5][1],'—');
    assert.equal(rows[4][2],'—');
    assert.equal(rows[5][2],'—');
  }
  const oneSide={...model,rounds:model.rounds.map(r=>({...r,roster:model.rounds[0].roster}))};
  assert.equal(comparison(players,oneSide,meta)(1,2,2),null);
});

test('a reconciled HP sum and a traded flash assistant do not prove side ADR or KAST',()=>{
  // Player 3 dies, then gets both a flash assist and a traded death at 5.25 s.
  // They count once. No death in R2 does not prove survival at the outcome.
  const all=structuredClone(players);
  all[2].stats=[0,1,1,'10.0','50.0%'];
  all[2].contributed=1;
  const source=structuredClone(meta);
  Object.assign(source.Weapons.Events[1],{Assist:3,Flash:true});
  source.Weapons.Damage={3:{Total:20,Events:[{Tick:10,Target:2,Weapon:'AK',HP:20}]}};
  const compare=comparison(all,model,source);
  const column=side=>compare(3,1,side).map(row=>row[1]);
  assert.deepEqual(column(0).slice(0,4),[2,'0 / 1 / 1','10.0','50.0%']);
  assert.deepEqual(column(3).slice(0,4),[1,'0 / 1 / 1','—','—']);
  assert.deepEqual(column(2).slice(0,4),[1,'0 / 0 / 0','—','—']);
  assert.equal(column(3)[5],0); // The responder, not the victim, made the reply.
});

test('missing or conflicting side samples and unmatched tail deaths block side comparisons',()=>{
  for(const change of [r=>r.roster.delete(1),r=>r.conflicts=new Set([1])]){
    const partial=structuredClone(model);
    change(partial.rounds[1]);
    assert.equal(comparison(players,partial,meta)(1,2,3),null);
  }
  const tail=structuredClone(meta);
  tail.Weapons.Events.push(event(2,1,1000));
  const compare=comparison(players,model,tail);
  assert.equal(compare(1,2,2),null);
  assert.deepEqual(compare(1,2,0).slice(2,4).map(r=>r[1]),['96.5','100.0%']);
});

test('one survival in two played rounds cannot be assigned from zero recorded deaths',()=>{
  // A participant sampled alive early in both rounds can disconnect before
  // either outcome. Both orders give Played=2, Contributed=1 and no deaths.
  const observed=structuredClone(model);
  observed.rounds[0].roster.set(4,3);
  observed.rounds[1].roster.set(4,2);
  const p={id:4,played:2,contributed:1,stats:[0,0,0,'—','50.0%']};
  const compare=comparison([...players,p],observed,meta);
  assert.equal(compare(4,1,0)[3][1],'50.0%');
  for(const side of [3,2]){
    const rows=compare(4,1,side);
    assert.equal(rows[0][1],1);
    assert.equal(rows[3][1],'—');
  }
});

test('only reconciled direct outcome counters supply side ADR and KAST',()=>{
  const observed={...model,teams:new Map(),rounds:model.rounds.map(r=>({...r,Winner:3}))};
  const direct={...meta,Rounds:observed.rounds,Players:players.map(({stats:[K,D,A]})=>({
    K,D,A,Available:true,Played:2,Contributed:1,ADR:10,
    Sides:[{Played:1,Contributed:0,HP:0},{Played:1,Contributed:1,HP:20}]
  }))};
  // Player 2 kills as T, dies on both sides and earns no CT contribution.
  direct.Players[1].Sides.reverse();
  direct.Players[0].Contributed=2;
  direct.Players[0].Sides[0].Contributed=1;
  const read=()=>{
    const data=overview(direct,observed);
    return comparison(data.players,observed,direct);
  };
  const metrics=(side)=>read()(2,1,side).slice(2,4).map(r=>r[1]);
  assert.deepEqual(metrics(2),['20.0','100.0%']);
  assert.deepEqual(metrics(3),['0.0','0.0%']);
  assert.deepEqual(metrics(0),['10.0','50.0%']);
  assert.equal(overview(direct,{...observed,direct:false}).players[0].sideMetrics,null);
  const ct=direct.Players[1].Sides[1];
  for(const HP of [null,1,-1,0.1]){
    ct.HP=HP;
    assert.deepEqual(metrics(2),['—','100.0%']);
    assert.deepEqual(metrics(3),['—','0.0%']);
  }
  ct.HP=0;
  ct.Contributed=1;
  assert.deepEqual(metrics(2),['—','—']);
  ct.Contributed=0;
  ct.Played=2;
  assert.deepEqual(metrics(3),['—','—']);
  assert.deepEqual(metrics(0),['10.0','50.0%']);
});
