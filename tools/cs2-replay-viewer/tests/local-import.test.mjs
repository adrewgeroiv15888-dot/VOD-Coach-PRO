import test from 'node:test';
import assert from 'node:assert/strict';
import {indexReport} from '../local-import/model.mjs';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

function match(sides){
  const meta={Players:[{},{}],Rounds:sides.map((_,i)=>({Start:i*20,Live:i*20+5,End:i*20+19,Winner:3}))};
  const data=new ArrayBuffer(40*sides.length),view=new DataView(data);
  sides.forEach((side,i)=>side.forEach((team,j)=>{
    const at=i*40+j*20;
    view.setUint32(at,i*20+6,true);
    view.setFloat32(at+4,i+0.25,true);
    view.setUint8(at+16,j+1);view.setUint8(at+17,team);view.setUint8(at+18,1);
  }));
  return indexReport(meta,data);
}
test('local report keeps player side identity through switches and independent seek',()=>{
  const m=match([[3,2],[2,3],[2,3],[3,2],[3,2]]);
  assert.equal(m.score,'3 : 2');
  assert.equal(m.samples(m.rounds[4]).get(1)[0].x,4.25);
  assert.equal(m.samples(m.rounds[0]).get(1)[0].tick,6);
  assert.equal(m.samples(m.rounds[1]).get(1)[0].team,2);
});
test('unknown roster is not a guessed score, incomplete packets fail',()=>{
  assert.equal(match([[3,2],[0,2]]).score,'—');
  assert.throws(()=>indexReport({},new ArrayBuffer(19)));
  assert.throws(()=>indexReport({},new ArrayBuffer(16000020)));
});
test('worker bounds input before fetch and reads only fixed local slices',async()=>{
  const events=[],urls=[],lengths=[];
  const context={importScripts(){},postMessage(v){events.push(v)},Go:class{},
    FileReaderSync:class{readAsArrayBuffer(n){return new ArrayBuffer(n)}},
    fetch:async url=>{urls.push(url);return {ok:false}}};
  context.self=context;
  runInNewContext(readFileSync(new URL('../local-import/worker.js',import.meta.url),'utf8'),context);
  for(const size of [0,512*1024**2+1])await context.onmessage({data:{size}});
  assert.equal(urls.length,0);
  assert.deepEqual(events.map(x=>x.code),['size','size']);
  await context.onmessage({data:{name:'example.DEM.ZST',size:500000,slice:(i,j)=>{lengths.push(j-i);return j-i}}});
  assert.equal(context.compressed,true);
  context.readSlice(4000000);
  assert.deepEqual(lengths,[262144]);
  assert.deepEqual(urls,['./parser.wasm']);
});
