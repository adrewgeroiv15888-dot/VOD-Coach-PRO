import test from 'node:test';
import assert from 'node:assert/strict';
import {tacticsView} from '../local-import/tactics.mjs';

const round={Start:1,Live:10,End:500,Number:1,Winner:2,
  roster:new Map([[1,2],[2,3],[3,2],[4,2],[5,3],[6,2]])};
const model={direct:true,rounds:[round]};
const event=(By,Victim,Tick)=>({By,Victim,Tick,Weapon:'Example',Assist:0,HS:false,Flash:false});
const meta=Events=>({Rate:64,Weapons:{Events}});
const player={id:1,played:1,stats:[1,0,0]};

test('one response credits multiple fallen allies through the inclusive 5.25 s boundary',()=>{
  const data=meta([event(2,3,12),event(2,4,20),event(2,6,25),event(1,2,348)]);
  const v=tacticsView(player,model,data);
  assert.equal(v.rows[0].responses.length,1);
  assert.deepEqual(v.rows[0].responses[0].prior.map(e=>e.victim),[3,4,6]);
  assert.equal(v.sides.find(s=>s.side===2).trades,1);
  data.Weapons.Events.at(-1).Tick++;
  assert.deepEqual(tacticsView(player,model,data).rows[0].responses[0].prior.map(e=>e.victim),[4,6]);
});

test('all enemy kills at the first tick survive. Simultaneous events cannot prove a response',()=>{
  const v=tacticsView(player,model,meta([event(0,6,2),event(3,4,11),event(2,3,20),event(1,2,20)]));
  assert.equal(v.rows[0].openings.length,2);
  assert.equal(v.rows[0].responses.length,0);
  assert.equal(v.rows[0].throws,null);
  assert.equal(v.rows[0].won,true);
});

test('no cross-round response, no fabricated result and stable perspective on side switch',()=>{
  const r={...round,Number:2,Start:501,Live:510,End:700,Winner:0,roster:new Map([[1,3],[2,2],[3,3]])};
  const v=tacticsView({...player,played:2},{...model,rounds:[round,r]},meta([event(2,3,498),event(1,2,511)]));
  assert.equal(v.rows[1].responses.length,0);
  assert.equal(v.rows[1].won,null);
  assert.equal(v.rows[1].side,3);
  assert.equal(v.sides.find(s=>s.side===3).scored,0);
});

test('copy, partial evidence, unknown participant, conflicting side or duplicate death fail closed',()=>{
  const e=event(1,2,20);
  assert.equal(tacticsView(player,{...model,direct:false},meta([e])),null);
  assert.equal(tacticsView(player,model,{}),null);
  assert.equal(tacticsView(player,model,meta([e,event(55,3,22)])),null);
  assert.equal(tacticsView(player,model,meta([e,e])),null);
  assert.equal(tacticsView(player,{...model,rounds:[{...round,conflicts:new Set([2])}]},meta([e])),null);
  assert.equal(tacticsView({...player,stats:[2,0,0]},model,meta([e])),null);
});
