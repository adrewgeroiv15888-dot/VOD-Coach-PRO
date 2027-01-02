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

import {crc32} from 'node:zlib';

function pack(rows,count=rows.length){
  const buf=Buffer.alloc(6+18*rows.length);
  buf.writeUInt16LE(count);
  rows.forEach(([start,end,...xyz],i)=>{
    const at=2+18*i;
    buf.writeUInt32LE(start,at);
    buf.writeUInt16LE(end-start,at+4);
    xyz.forEach((v,j)=>buf.writeFloatLE(v,at+6+j*4));
  });
  buf.writeUInt32LE(crc32(buf.subarray(0,-4)),buf.length-4);
  return buf.toString('base64');
}

test('SmokeV2 preserves original centers, seeks and half-open intervals',()=>{
  const rows=[row,[100,200,Math.fround(-21.1234),2.5,3]];
  const index=smokeIndex([a,b],undefined,pack(rows));
  assert.deepEqual(index,smokeIndex([a,b],rows));
  for(const t of [29,30,46,47,30,47])
    assert.equal(activeCenters(a,index.get(a),t).length,Number(t>=30&&t<47));
  const max=Array.from({length:256},(_,i)=>[30,47,i+1,2,3]);
  assert.equal(smokeIndex([a],undefined,pack(max)).get(a).length,256);
});
test('SmokeV2 rejects corrupt or conflicting lists as a whole',()=>{
  const good=pack([row]),crc=Buffer.from(good,'base64');
  crc[8]^=1;
  for(const value of [null,'',good+' ',good.slice(0,-4),good+good,crc.toString('base64'),
    pack([row],2),pack([]),pack(Array(257).fill(row)),...[row,[30,43,1,-2,3],
      [30,30,1,2,3],[30,101,3,2,1],[15,33,1,2,3],[50,51,Infinity,1,2],
      [50,51,NaN,1,2],[50,51,0,1,2],[50,51,1e7,1,2],[0xffffffff,2**32,1,2,3]]
      .map(bad=>pack([row,bad]))]){
    assert.equal(smokeIndex([a,b],undefined,value).size,0);
  }
  assert.equal(smokeIndex([a],[row],good).size,0);
});
