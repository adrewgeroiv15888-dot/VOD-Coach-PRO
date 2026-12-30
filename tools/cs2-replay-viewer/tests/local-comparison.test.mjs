import test from 'node:test';
import assert from 'node:assert/strict';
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
