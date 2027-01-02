import test from 'node:test';
import assert from 'node:assert/strict';
import {firePoints,fireFrame} from '../local-import/fire-points.mjs';

const rows=[[10,20,1,2,3]];
function fixture(){
  const b=Buffer.alloc(54);
  b[1]=2;b.writeUInt32LE(10,2);b.writeUInt32LE(20,6);
  for(const [base,x] of [[10,1],[26,4],[42,7]])
    for(let j=0;j<3;j++)b.writeFloatLE(x+j,base+j*4);
  b.writeUInt16LE(5,24);b.writeUInt16LE(4,38);b.writeUInt16LE(10,40);
  return b;
}

test('positions are exact, independently bounded on seek, and never mixed with fallback',()=>{
  const points=firePoints(rows,fixture().toString('base64')).get(0);
  const center={x:1},active=[{points},center];
  for(const [tick,xs] of [[10,[4]],[14,[4,7]],[15,[7]],[19,[7]],[10,[4]]]){
    const frame=fireFrame(active,tick);
    assert.deepEqual(frame[0].cells.map(c=>c.x),xs);
    assert.equal(frame[1],center);
  }
  assert.equal(fireFrame(null,15),undefined);
});

test('invalid groups preserve only independently verified centers',()=>{
  const raw=fixture();
  for(const value of [null,'!',raw.subarray(0,-1),Buffer.concat([raw,raw]),Buffer.alloc(72000)])
    assert.equal(firePoints(rows,value?.toString('base64')),undefined);
  for(const change of [b=>b[0]=1,b=>b[1]=17,b=>b[2]++,b=>b.writeFloatLE(-1,10),
    b=>b.writeFloatLE(NaN,26),b=>b[38]=6,b=>b[40]=11,b=>b[40]=9,b=>b[24]=0]){
    const b=fixture();change(b);
    assert.equal(firePoints(rows,b.toString('base64')),undefined);
  }
});
