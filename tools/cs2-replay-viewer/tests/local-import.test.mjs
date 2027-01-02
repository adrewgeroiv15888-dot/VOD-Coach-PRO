import test from 'node:test';
import assert from 'node:assert/strict';
import {overview,validateOverview,mountOverview} from '../local-import/overview.mjs';
import {indexReport} from '../local-import/model.mjs';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

function match(sides){
  const meta={Players:[{},{}],Rounds:sides.map((_,i)=>({Number:i+1,Start:i*20,Live:i*20+5,End:i*20+19,Winner:3}))};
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
  const {frames,archive:a,verifiedCount}=await replay(clean,5000);
  assert.equal(verifiedCount,1);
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
  assert.equal(reopened.verifiedCount,undefined);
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

import {playerRounds} from '../local-import/player-stats.mjs';

test('direct local events keep both victims on one tick, side switch and verified assists',()=>{
  const rounds=[3,2].map((side,i)=>({Number:i+1,Start:10+i*10,End:19+i*10,
    roster:new Map([[1,side],[2,5-side],[3,5-side],[4,side]])}));
  const player={id:1,played:2,stats:[2,1,1]};
  const events=[{tick:9,by:1,victim:2},{tick:12,by:1,victim:2,assist:4},
    {tick:12,by:1,victim:3,assist:0},{tick:22,by:4,victim:3,assist:1},
    {tick:23,by:2,victim:1,assist:0},{tick:30,by:1,victim:2}];
  const split=playerRounds(player,rounds,events);
  assert.deepEqual(split.sides,[
    {side:3,played:1,kills:2,deaths:0,assists:0},
    {side:2,played:1,kills:0,deaths:1,assists:1}
  ]);
  assert.equal(split.rows[0].kills,2);
  assert.equal(playerRounds(player,rounds,events.map(({assist,...e})=>e)).rows[0].assists,'—');
  assert.equal(playerRounds({...player,stats:[2,1,2]},rounds,events).sides[1].assists,'—');
  for(const played of [1,null])assert.equal(playerRounds({...player,played},rounds,events),null);
  for(const bad of [undefined,events.slice(2),[...events,events[2]]])
    assert.equal(playerRounds(player,rounds,bad),null);
  rounds[1].conflicts=new Set([1]);
  assert.equal(playerRounds(player,rounds,events),null);
  rounds[1].conflicts.clear();
  rounds[0].roster.delete(3);
  assert.equal(playerRounds(player,rounds,events),null);
});

test('only the direct DEM view exposes the local assist slot for the player breakdown',async()=>{
  const clean=sanitize(toBinary(ReplayDataSchema,create(ReplayDataSchema,{
    header:{mapName:'de_example',tickRate:64,totalTicks:200},
    players:[1n,2n,3n].map(steamId=>({steamId})),
    rounds:[{roundNumber:1,startTick:10,endTick:190,winnerTeam:2}],
    kills:[{tick:20,killerSteamId:1n,victimSteamId:2n,assisterSteamId:3n},
      {tick:40,killerSteamId:2n,victimSteamId:1n,victimX:38,victimY:-21}],
    frames:[{steamId:1n,tick:10,team:2,isAlive:true}]
  })));
  const direct=await replay(clean,1);
  assert.equal(direct.hud.kills[0].assist,3);
  const copy=await reopen(direct.archive.blob);
  assert.deepEqual(copy.hud.kills,[{tick:20,by:1,victim:2},
    {tick:40,by:2,victim:1,victimX:38,victimY:-21}]);
  assert.equal(direct.hud.kills[1].victimY,-21);
  assert.ok(copy.meta.Players.every(p=>p.Played===undefined&&p.Available===undefined));
});

import {selection,verifySelection,saveReplay,splitReplay} from '../local-import/resume.mjs';
test('local bookmark binds the exact validated archive, never a summary with similar rounds',async()=>{
  async function fixture(x){
    return (await replay(toBinary(ReplayDataSchema,create(ReplayDataSchema,{
      header:{mapName:'de_example',tickRate:64,totalTicks:40},
      players:[{steamId:1n,name:'Игрок 1',team:2}],
      rounds:[{roundNumber:1,startTick:1,freezetimeEndTick:6,endTick:40}],
      frames:[{steamId:1n,tick:10,team:2,x,isAlive:true}]
    })),1)).archive;
  }
  const a=await fixture(1),b=await fixture(2);
  const mark={index:0,number:1,slot:1,side:2,tick:11};
  const file=await saveReplay(a,mark),read=f=>reopen(f,undefined,true);
  const copy=await read(file);
  assert.equal(copy.reopened,a.root);
  assert.deepEqual(copy.mark,mark);
  assert.equal(copy.copy.size,a.blob.size);
  assert.equal(copy.meta.Players[0].K,undefined);
  assert.equal(copy.gear,undefined);
  verifySelection(indexReport(copy.meta,copy.frames),copy.mark);
  const header=file.slice(0,file.size-a.blob.size);
  await assert.rejects(read(new Blob([header,b.blob])),/different replay/);
  for(const bad of [file.slice(0,-1),new Blob([file,'x']),a.blob,
    new Blob(['x',file.slice(1)]),new Blob([file.slice(0,170),'!',file.slice(171)])])
    await assert.rejects(read(bad));
  await assert.rejects(splitReplay({size:100e6,slice(){assert.fail()}}));
  await assert.rejects(saveReplay(a,{...mark,tick:1.5}));
});
test('bookmark rejects unknown role, wrong round, pre-live and out-of-round moments',()=>{
  const model=match([[2,3],[3,2]]);
  const mark=selection(model,1,2,25);
  assert.equal(mark.side,2);
  for(const patch of [{index:0},{slot:3},{number:1},{side:3},{tick:24},{tick:40}])
    assert.throws(()=>verifySelection(model,{...mark,...patch}));
  model.rounds[1].conflicts.add(2);
  assert.throws(()=>verifySelection(model,mark));
});

import {snapshot} from '../local-import/snapshot.mjs';
test('AQR2 checks numeric snapshot against replay even with a fresh checksum and keeps direct evidence private',async()=>{
  const players=[2,3,2].map((team,i)=>({steamId:BigInt(i+1),name:'Игрок '+(i+1),team}));
  const {archive}=await replay(toBinary(ReplayDataSchema,create(ReplayDataSchema,{
    header:{mapName:'de_example',tickRate:64,totalTicks:64},players,
    rounds:[{roundNumber:1,startTick:1,freezetimeEndTick:6,endTick:60,winnerTeam:2}],
    frames:players.map(({steamId,team})=>({steamId,team,tick:10,x:1,isAlive:true})),
    kills:[{tick:20,killerSteamId:1n,victimSteamId:2n,assisterSteamId:3n}]
  })),3);
  const mark={index:0,number:1,slot:3,side:2,tick:12};
  const valid=[3,1,0,1,0,0,1,32,1];
  const make=stats=>saveReplay(archive,{...mark,stats});
  const read=async stats=>reopen(await make(stats),undefined,true);
  const copy=await read(valid);
  assert.equal((await make(valid)).size,archive.blob.size+320);
  assert.equal((await make(undefined)).size,archive.blob.size+224);
  assert.deepEqual(copy.mark.stats,valid);
  assert.equal(copy.meta.Players[2].A,undefined);
  assert.deepEqual(copy.hud.kills,[{tick:20,by:1,victim:2}]);
  assert.equal(snapshot(copy.meta,{direct:false,rounds:[]},{players:copy.meta.Players},3),undefined);
  await read([...valid.slice(0,7),null,null]);
  for(const bad of [[...valid,'name'],valid.slice(1),[3,1,1,0,...valid.slice(4)],
    [3,2,1,1,...valid.slice(4)],...[[0,1],[4,1],[5,1],[6,0],[7,'32'],[7,-1],[7,1.1],[7,1000001],[8,0],[8,2]]
      .map(([i,n])=>valid.with(i,n))])await assert.rejects(read(bad));
  const file=await make(valid);
  await assert.rejects(reopen(new Blob([file.slice(0,125),'!',file.slice(126)]),undefined,true));
});

import {takeNames,forgetNames,slotText,playerOption} from '../local-import/session-names.mjs';
test('session labels require the verified roster, keep duplicate nicknames distinct and clear cloned options',()=>{
  const players=['Мята','Мята','<svg>','example.com','a\u202eb','A'.repeat(33),'76561190000000000','',null,'a\u200db','http://x','a\nb','x\ufe0f'].map(Name=>({Name}));
  const doc={defaultView:{Option:class{dataset={};constructor(_,value){this.value=value}}}};
  takeNames(players,players.length);
  const nodes=players.map((p,i)=>playerOption(doc,{id:i+1,name:'№'+(i+1)}));
  assert.ok(players.every(p=>p.Name===''));
  assert.deepEqual(nodes.slice(0,2).map(o=>[o.value,o.textContent]),[[1,'№1 · Мята'],[2,'№2 · Мята']]);
  nodes.slice(2).forEach((o,i)=>assert.equal(o.textContent,'№'+(i+3)));
  nodes.push(structuredClone(nodes[0]));
  const event={dataset:{}};
  slotText(event,'№2 погиб · Убил №1');
  assert.equal(event.textContent,'№2 · Мята погиб · Убил №1 · Мята');
  assert.ok([...nodes,event].every(n=>!JSON.stringify(n.dataset).includes('Мята')));
  forgetNames({querySelectorAll:()=>[...nodes,event].filter(n=>n.dataset.anonymous)});
  assert.ok(nodes.every(o=>o.textContent==='№'+o.value));
  assert.equal(event.textContent,'№2 погиб · Убил №1');
  for(const count of [undefined,0,2]){
    takeNames([{Name:'Old'}],count);
    slotText(event,'№1');
    assert.equal(event.textContent,'№1');
  }
});
