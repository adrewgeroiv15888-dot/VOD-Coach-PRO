import test from 'node:test';
import assert from 'node:assert/strict';
import {overview,validateOverview,mountOverview} from '../local-import/overview.mjs';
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

import {create,toBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '../src/lib/types/replay/replay_pb.ts';
import {sanitize} from '../share/sanitize.mjs';
import {verifyPart,digest} from '../share/windows.mjs';
import {replay,reopen} from '../local-import/replay.mjs';

test('local v2 validates every window, rejects private fields, count mismatch and damage',async()=>{
  const original=toBinary(ReplayDataSchema,create(ReplayDataSchema,{
    header:{mapName:'de_example',serverName:'private',tickRate:64,totalTicks:6000},
    players:[{steamId:123456n,name:'private'}],
    rounds:[{roundNumber:1,startTick:10,endTick:5900}],
    frames:Array.from({length:5000},(_,i)=>({steamId:123456n,tick:i+10,team:2,x:23.5,isAlive:true,weapon:'private'}))
  }));
  const clean=sanitize(original);
  await assert.rejects(replay(original,5000));
  await assert.rejects(replay(clean,4999));
  const {frames,archive:a}=await replay(clean,5000);
  const bytes=new Uint8Array(await a.blob.arrayBuffer()),index=bytes.slice(0,a.index);
  assert.equal(await digest(index),a.root);
  assert.equal(await digest(bytes),a.sha);
  assert.equal(new DataView(frames).getFloat32(4,true),23.5);
  assert.equal(new DataView(frames).getUint32(4999*20,true),5009);
  const m=JSON.parse(new TextDecoder().decode(index));
  assert.ok(m.parts.length>=3);
  let offset=a.index;
  for(const [i,part] of m.parts.entries()){
    const chunk=bytes.slice(offset,offset+part[1]);
    const raw=await verifyPart(m,i,chunk);
    assert.ok(!Buffer.from(raw).includes('private'));
    chunk[chunk.length-1]^=1;
    await assert.rejects(verifyPart(m,i,chunk));
    offset+=part[1];
  }
  assert.equal(offset,bytes.length);
  const reopened=await reopen(a.blob);
  assert.equal(reopened.reopened,a.root);
  assert.deepEqual(reopened.frames,frames);
  assert.deepEqual(reopened.meta.Players,[{Name:'Игрок 1'}]);
  assert.equal(reopened.meta.Rounds[0].Number,1);
  await assert.rejects(reopen(a.blob.slice(0,-1)));
  await assert.rejects(reopen(new Blob([a.blob,'x'])));
  await assert.rejects(reopen(new Blob([' ',a.blob])));
  bytes[bytes.length-1]^=1;
  await assert.rejects(reopen(new Blob([bytes])));
  await assert.rejects(reopen({size:100e6,slice(){throw Error('read')}}),/size/);
  await assert.rejects(reopen(new Blob([new Uint8Array(98305)])),/index/);
});

test('browser report distinguishes event ratios from external and missing data',()=>{
  const read=name=>readFileSync(new URL('../local-import/'+name,import.meta.url),'utf8');
  const html=read('index.html');
  assert.match(html,/Табло CS2 и FACEIT могут отличаться/);
  assert.match(html,/5,25 с/);
  assert.doesNotMatch(html,/round_end|dmg_health|HealthDamageTaken/);
  const meta={Players:[{Name:'A',K:21,D:14,A:2,ADR:2043/22,Played:22,Contributed:15,Available:true},
                       {Name:'B',Available:false}],Rounds:Array(22).fill({})};
  const model={direct:true,teams:new Map(),rounds:meta.Rounds};
  const rows=[];
  const body={replaceChildren(){},insertRow(){
    const row={cells:[],insertCell(){const cell={append(){}};this.cells.push(cell);return cell}};
    rows.push(row);return row;
  }};
  const select={replaceChildren(){},ownerDocument:{defaultView:{Option:class{}},
    getElementById:id=>id==='standings'?body:{replaceChildren(){}},
    createElement:()=>({append(){},setAttribute(){}})}};
  mountOverview(overview(meta,model),select,select);
  assert.deepEqual(rows[0].cells.slice(2).map(c=>c.textContent),[21,14,2,'92.9','68.2%']);
  assert.match(rows[0].cells[6].title,/15 из 22/);
  assert.ok(rows[1].cells.slice(2).every(c=>c.textContent==='—'));
});

test('overview keeps valid zeroes and withholds unsupported ratios, copy stats and winners',()=>{
  const p={Name:'',K:0,D:-1,A:null,ADR:NaN,Available:true,Played:1,Contributed:2};
  const meta={Players:[p],Rounds:[{Winner:0},{Winner:3},{Winner:2}]};
  const model={teams:new Map(),rounds:meta.Rounds,direct:true,score:'—'};
  const data=overview(meta,model);
  assert.deepEqual(data.players[0].stats,[0,'—','—','—','—']);
  assert.equal(data.players[0].name,'№1');
  assert.deepEqual(data.rounds.map(r=>r.winner),['—','CT','T']);
  assert.equal(data.score,'—');
  Object.assign(p,{ADR:0,Contributed:0});
  assert.deepEqual(overview(meta,model).players[0].stats.slice(3),['0.0','0.0%']);
  assert.ok(overview(meta,{...model,direct:false}).players[0].stats.every(v=>v==='—'));
  for(const Played of [0,undefined,1.5,4]){
    p.Played=Played;
    assert.ok(overview(meta,model).players[0].stats.every(v=>v==='—'));
  }
});

test('malformed overview cannot replace the previous report',()=>{
  const round={Number:1,Start:10,Live:15,End:20};
  const meta={Rate:64,Players:[{Name:'A'}],Rounds:[round]};
  validateOverview(meta);
  for(const bad of [{Rate:0},{Rate:'64'},{Players:[]},{Players:[{Name:{}}]},{Rounds:[]},
    {Rounds:[round,round]},{Rounds:[{...round,Live:21}]},{Rounds:[{...round,End:9}]}])
    assert.throws(()=>validateOverview({...meta,...bad}));
});
