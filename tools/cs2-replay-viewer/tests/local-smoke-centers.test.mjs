import test from 'node:test';
import assert from 'node:assert/strict';
import {smokeIndex,activeCenters,maxActive} from '../local-import/smoke-centers.mjs';

const a={Start:10,Live:20,End:99},b={Start:99,Live:100,End:200};
const row=[30,47,1,-2,3];
test('smoke centers use only the selected round and half-open interval, including seeks',()=>{
  const index=smokeIndex([a,b],[row,[100,200,2,4,6]]);
  for(const t of [29,30,46,47,98,36,30,29])
    assert.equal(activeCenters(a,index.get(a),t).length,Number(t>=30&&t<47));
  assert.equal(activeCenters(b,index.get(a),30).length,0);
  assert.equal(activeCenters(b,index.get(b),100).length,1);
  assert.equal(activeCenters(b,index.get(b),200).length,0);
});
test('no throw, unbound data, conflict, invalid point, overlap or excessive layer becomes a center',()=>{
  for(const data of [null,[],[{Tick:30,Kind:'smoke',XYZ:[1,-2,3]}],[row,[30,44,1,-2,3]],
    [[30,30,1,2,3],[30,110,1,2,3],[99,112,1,2,3],[15,40,1,2,3],[31,40,1,2],[30,44,0,2,3],
     [31,40,1,2,Infinity],[31,40,1,2,null]],Array(257).fill(row)]){
    assert.equal(activeCenters(a,smokeIndex([a,b],data).get(a),35),null);
  }
  const rows=Array.from({length:maxActive+1},(_,i)=>[30,47,1,-2,i+1]);
  assert.equal(activeCenters(a,smokeIndex([a],rows).get(a),35),null);
});

test('direct fire and smoke intervals stay independent at seek and round boundaries',async()=>{
  const {effectIndex}=await import('../local-import/smoke-centers.mjs');
  const fire=effectIndex([a,b],[row,[40,60,4,5,6],[97,101,1,2,3]]);
  const smoke=smokeIndex([a,b],[[47,50,1,-2,3]]);
  for(const [tick,n,m] of [[30,1,0],[46,2,0],[47,1,1],[60,0,0],[29,0,0],[40,2,0],[98,0,0]]){
    assert.equal(activeCenters(a,fire.get(a),tick).length,n);
    assert.equal(activeCenters(a,smoke.get(a),tick).length,m);
  }
  assert.equal(activeCenters(b,fire.get(b),100),null);
});
