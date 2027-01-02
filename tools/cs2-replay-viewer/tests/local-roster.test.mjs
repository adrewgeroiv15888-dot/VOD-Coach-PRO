import assert from 'node:assert/strict';
import test from 'node:test';
import {indexDeaths,roundRoster} from '../local-import/roster.mjs';

const frame=(tick,isAlive=true,health=81,team=3)=>({tick,team,isAlive,health});
const round={Start:80,Live:95,End:140,roster:new Map([[2,2],[1,3]]),conflicts:new Set()};
const players=[{Name:'Alice'},{Name:'Bob'}];
function rows(frames,kills=[],direct=true,r=round){
  return roundRoster(r,new Map([[1,frames]]),players,kills.map(tick=>({tick,victim:1})),64,direct);
}

test('current round determines teams, never sorting by alive state or starting group',()=>{
  const group=rows([frame(100)]);
  assert.deepEqual(group.map(x=>[x.id,x.name,x.side]),[[1,'Alice',3],[2,'Bob',2]]);
  assert.equal(group[1].at(100),null);
  const switched=rows([frame(100,true,75,2)],[],true,{...round,roster:new Map([[1,2],[2,3]])});
  assert.deepEqual(switched.map(x=>x.side),[2,3]);
  assert.equal(switched[0].at(100).hp,75);
  for(const r of [{...round,conflicts:new Set([1])},{...round,roster:new Map()}]){
    const [p]=rows([frame(100)],[],true,r);
    assert.equal(p.side,0);
    assert.equal(p.at(100),null);
  }
});

test('hide future, stale, duplicate or wrong-side observations and unavailable HP',()=>{
  const [p]=rows([frame(100),frame(125,false)]);
  assert.equal(p.at(99),null);
  assert.deepEqual(p.at(116),{alive:true,hp:81});
  assert.equal(p.at(117),null);
  assert.deepEqual(p.at(125),{alive:false});
  assert.equal(p.at(141),null);
  assert.equal(rows([frame(100),frame(100,false)])[0].at(100),null);
  assert.equal(rows([frame(100,true,80,2)])[0].at(100),null);
  for(const hp of [0,101,1.5,NaN,null])assert.equal(rows([frame(100,true,hp)])[0].at(100).hp,null);
  const [copy]=rows([frame(100)],[],false);
  assert.equal(copy.name,'');
  assert.deepEqual(copy.at(100),{alive:true,hp:null});
});

test('death changes the HUD on the event tick, rewind restores the actual last live sample',()=>{
  const frames=[frame(96),frame(100,true,12),frame(104,false),frame(130)];
  const original=structuredClone(frames);
  for(const tick of [100,101,102,103,104]){
    const [p]=rows(frames,[tick]);
    assert.deepEqual(p.at(tick),{alive:false});
    assert.deepEqual(p.at(tick-1),{alive:true,hp:tick===100?81:12});
    assert.deepEqual(p.at(130),{alive:true,hp:81});
    assert.equal(p.at(121),null);
  }
  assert.deepEqual(frames,original);
});

test('unsupported death events cannot turn a missing sample into a confirmed death',()=>{
  assert.equal(rows([frame(100),frame(112,false)],[102])[0].at(102),null);
  assert.equal(rows([frame(100),frame(104,false)],[102,103])[0].at(102),null);
  assert.equal(rows([frame(100)],[102])[0].at(103),null);
  assert.equal(rows([frame(100)],[79,141])[0].at(103).hp,81);
});

test('do not hold a buy frame or borrow future HP at the live boundary',()=>{
  const [row]=rows([frame(94),frame(97,true,73)]);
  assert.equal(row.at(95),null);
  assert.deepEqual(row.at(97),{alive:true,hp:73});
});

test('death notice follows the selected round and exact event across gaps and reverse seek',()=>{
  const r={...round,End:800};
  const frames=[frame(100),frame(104,false),frame(700)];
  const [row]=rows(frames,[102],true,r);
  for(const tick of [101,102,103,600,699,700,600,101,801]){
    assert.equal(row.deathAt(tick)?.tick??null,tick>=102&&tick<700?102:null);
  }
  assert.equal(rows(frames,[],false,r)[0].deathAt(104),null);
  assert.equal(rows(frames,[102,102],true,r)[0].deathAt(104),null);
  assert.equal(rows(frames,[102,103],true,r)[0].deathAt(104),null);
  assert.equal(rows(frames,[90],true,r)[0].deathAt(104),null);
  assert.equal(rows([frame(100),frame(115,false)],[102])[0].deathAt(102),null);
  assert.equal(rows([frame(102),frame(102,false)],[102])[0].deathAt(102),null);
  assert.equal(rows([frame(99,false),frame(104,false)],[102])[0].deathAt(104),null);
  const kills=[{tick:140,victim:1,by:2}];
  const index=indexDeaths([round,{Start:140,End:200}],players,kills);
  assert.equal(roundRoster(round,new Map([[1,[frame(140,false)]]]),players,kills,64,true,index)[0].deathAt(140),null);
});
