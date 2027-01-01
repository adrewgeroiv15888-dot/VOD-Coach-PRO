import {validator,validate,segment} from '../share/validate.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {create,toBinary,fromBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '../src/lib/types/replay/replay_pb.ts';
import {sanitize} from '../share/prepare.mjs';
import {checkScene} from '../frontend/share/format.ts';
import {receive} from '../frontend/share/transfer.ts';
import worker from '../share/worker.mjs';

const pb=toBinary(ReplayDataSchema,create(ReplayDataSchema,{
  header:{mapName:'de_fixture',serverName:'private-server',tickRate:64},
  players:[{steamId:123456n,name:'private-player'}],
  rounds:[{roundNumber:1,startTick:10,endTick:250}],
  frames:[{steamId:123456n,tick:100,team:2,weapon:'private-string'}],
  kills:[{killerSteamId:123456n,victimSteamId:123456n,tick:100}],
  bombs:[{playerSteamId:123456n,tick:101,eventType:'planted'}],
  noises:[{steamId:123456n}],map:{name:'private-map'}
}));
const body=sanitize(pb,'de_fixture');
const sha=x=>createHash('sha256').update(x).digest('hex');
const token='a'.repeat(64);

test('share removes identities, server, map data, opaque fields and noises, retains frame anchors',()=>{
  const a=fromBinary(ReplayDataSchema,body);
  assert(!Buffer.from(body).includes('private'));
  assert.equal(a.frames[0].tick,100);
  assert.deepEqual([a.players[0].steamId,a.frames[0].steamId,a.kills[0].killerSteamId,
    a.kills[0].victimSteamId,a.bombs[0].playerSteamId],[1n,1n,1n,1n,1n]);
  assert.equal(a.noises.length,0);
  assert.throws(()=>sanitize(pb,'de_other'));
});

async function fixture(t){
  const {db,a,id,env,send,calls:keys}=await accountFixture(t);
  await send(a,id+'/part/0',body);
  assert.equal((await send(a,id+'/finish')).status,200);
  db.prepare("INSERT INTO links VALUES(?,?,unixepoch()+60,4,0)").run(sha(token),id);
  keys.length=0;
  const get=(path='/private/replay',key=token)=>worker.fetch(new Request('https://example.test'+path,
    {headers:{Authorization:'Bearer '+key}}),env);
  return {get,keys,db,env};
}

test('expired, revoked, wrong and arbitrary paths fail before storage',async t=>{
  const {get,keys,db}=await fixture(t);
  assert.equal((await get('/private/replay','b'.repeat(64))).status,404);
  assert.equal((await get('/private/replay?key=another')).status,404);
  db.exec('UPDATE links SET revoked=1');
  assert.equal((await get()).status,404);
  db.exec('UPDATE links SET revoked=0,expires=0');
  assert.equal((await get()).status,404);assert.deepEqual(keys,[]);
});

test('same-origin client reads only bounded, verified bytes and rejects substitution',async t=>{
  const {get,keys,env}=await fixture(t);
  t.mock.method(globalThis,'fetch',(url,opts)=>{
    assert.equal(opts.redirect,'error');
    return get(url,opts.headers.Authorization.slice(7));
  });
  const signal=new AbortController().signal;
  assert.deepEqual(await receive(token,'replay',signal),body);
  await receive(token,'scene',signal);
  assert.deepEqual(keys,['get','scene']);
  env.PRIVATE.get=async()=>({body:new Response(new Uint8Array(body.length)).body,size:body.length});
  await assert.rejects(receive(token,'replay',signal),/целостность/);
  env.PRIVATE.get=async()=>({body:new Response('x').body,size:257*1048576});
  await assert.rejects((await get()).arrayBuffer(),/Incomplete/);
});

test('concurrent reads cannot exceed grant or monthly budget, failed storage is charged',async t=>{
  const {get,keys,db,env}=await fixture(t);
  db.exec('UPDATE links SET remaining=1');
  assert.deepEqual((await Promise.all([get(),get()])).map(r=>r.status).sort(),[200,404]);
  assert.equal(keys.length,1);
  db.exec("UPDATE links SET remaining=4; UPDATE meters SET used=9999 WHERE kind LIKE 'b%'");
  env.PRIVATE.get=async()=>{throw Error('private-error')};
  await assert.rejects((await get()).arrayBuffer());
  assert.equal((await get()).status,429);
  assert.equal(db.prepare("SELECT used FROM meters WHERE kind LIKE 'b%'").get().used,10000);
});

test('reject external scene redirects and malformed GLB',()=>{
  function scene(extra){
    const json=Buffer.from(JSON.stringify({asset:{version:'2.0'},meshes:[{}],buffers:[extra]}));
    const b=Buffer.alloc(32+json.length);
    [0x46546c67,2,b.length,json.length,0x4e4f534a].forEach((v,i)=>b.writeUInt32LE(v,4*i));
    json.copy(b,20);b.writeUInt32LE(4,20+json.length);b.writeUInt32LE(0x004e4942,24+json.length);
    return b;
  }
  assert.throws(()=>checkScene(scene({uri:'https://example.test/a'})));
  assert.throws(()=>checkScene(scene({}).subarray(1)));
  checkScene(scene({}));
});

test('static bundle entry is private by default and cannot serve stored files',async t=>{
  const {env,get,keys}=await fixture(t);
  env.ASSETS={fetch:()=>new Response('page')};
  const page=await get('/');
  assert.equal(page.status,200);
  assert.match(page.headers.get('content-security-policy'),/frame-ancestors 'none'/);
  assert.match(page.headers.get('cache-control'),/no-store/);
  assert.equal(page.headers.get('referrer-policy'),'no-referrer');
  for(const path of ['/assets/example.glb','/grant.sql','/private-link.txt','/assets/replay.pb','/api/3d-viewer/voice']){
    assert.equal((await get(path)).status,404);
  }
  assert.equal((await worker.fetch(new Request('https://example.test/private/replay',{method:'POST'}),env)).status,403);
  assert.deepEqual(keys,[]);
});

test('grant cannot choose another scene or spend budget after a D1 failure',async t=>{
  const {get,env,keys,db}=await fixture(t);
  db.exec("UPDATE uploads SET scene=replace(hex(zeroblob(32)),'0','/')");
  assert.equal((await get('/private/scene')).status,404);
  env.DB.prepare=()=>{throw Error('private database failure')};
  const failure=await get();
  assert.equal(failure.status,503);
  assert.equal(await failure.text(),'');
  assert.deepEqual(keys,[]);
});

import {stripTypeScriptTypes} from 'node:module';
import {runInNewContext} from 'node:vm';
import {ReplayClock} from '../src/lib/replay/clock.ts';
test('web entry is explicit, clears fragment and advances a single playback clock after seek',async()=>{
  const script=readFileSync(new URL('../frontend/share/review.ts',import.meta.url),'utf8');
  const elements={},events={},reads=[],ticks=[];
  const el=id=>elements[id]??={disabled:false,value:'1',
    replaceChildren(first){this.value=first.value},cloneNode(){return this},replaceWith(){}};
  let next,mode,loads=0,disposed=0,removed=false;
  class MockScene {
    setReplay(){} setPlayerEquipmentSettings(){} setRendering(){} setPlayerSelectHandler(){}
    async loadMap(){loads++}
    setCamera(m){mode=m}
    setTick(t){ticks.push(t)}
    hudAt(){return {clock:{label:'play',time:'+00:00'}}}
    dispose(){disposed++}
  }
  const doc={getElementById:el,hidden:false};
  // The VM executes the entry after imports. Model the regular (non-lattice) share build.
  el('scene').parentElement={classList:{remove(){}}};
  const context={pin:false,mountLattice(){assert.fail('regular viewer must not mount the pinned shell')},
    window:{WebGL2RenderingContext:true,addEventListener:(k,fn)=>events[k]=fn},
    document:doc,location:{hash:'#'+token},history:{replaceState(){removed=true}},
    validate,Option:class{constructor(_,value){this.value=value}},ReplayScene:MockScene,ReplayClock,
    AbortController,AbortSignal,URL,Blob,fromBinary,ReplayDataSchema,checkScene(){},
    performance:{now:()=>1000},requestAnimationFrame:cb=>{next=cb;return 1},
    cancelAnimationFrame:()=>{next=null},
    receive:async(key,kind)=>{assert.equal(key,token);reads.push(kind);return body}};
  runInNewContext(stripTypeScriptTypes(script.slice(script.indexOf('const token='))),context);
  assert.ok(removed);assert.equal(reads.length,0);
  await el('open').onclick();
  assert.deepEqual(reads,['replay','scene']);
  el('tick').value='100';el('tick').oninput();
  el('camera').value='player';el('camera').onchange();
  el('play').onclick();next(1500);
  assert.equal(ticks.at(-1),132);assert.equal(mode,'player');assert.equal(loads,1);
  doc.hidden=true;doc.onvisibilitychange();assert.equal(next,null);
  events.pagehide();assert.equal(disposed,1);
});

import {indexFrames,frameAt} from '../src/lib/replay/index.ts';
import {hudTimeline} from '../src/lib/replay/hud-clock.ts';

test('pinned guest sizes the first XY and 3D frames after revealing the controls',async()=>{
  const script=readFileSync(new URL('../frontend/share/review.ts',import.meta.url),'utf8');
  const entry=stripTypeScriptTypes(script.slice(script.indexOf('const token=')));
  const fixture=fromBinary(ReplayDataSchema,body);
  fixture.rounds[0].freezetimeEndTick=fixture.frames[0].tick;
  fixture.frames[0].isAlive=true;
  const bytes=toBinary(ReplayDataSchema,fixture);
  for(const flat of [true,false]){
    const elements={},reads=[],rendering=[];
    const el=id=>elements[id]??={value:'1',childNodes:[],remove(){},replaceWith(){},
      replaceChildren(first){this.value=first.value}};
    el('controls').hidden=true;
    const height=()=>el('controls').hidden?668:615;
    const labels=[];
    const ctx={clearRect(){},beginPath(){},arc(){},fill(){},stroke(){},fillText:id=>labels.push(id)};
    Object.assign(el('flat'),{clientWidth:1170,getContext:()=>ctx});
    Object.defineProperty(el('flat'),'clientHeight',{get:height});
    el('scene').parentElement={classList:{remove(){}}};
    const loaded=Promise.withResolvers(),started=Promise.withResolvers();
    let tick,player;
    class Scene {
      setReplay(){} setPlayerEquipmentSettings(){} setPlayerSelectHandler(){}
      setRendering(active){rendering.push([active,height(),tick,player])}
      async loadMap(){started.resolve();await loaded.promise}
      setTick(t){tick=t}
      setCamera(mode,id){player=id}
      hudAt(){return {clock:{label:'play',time:'+00:00'}}}
    }
    const doc={getElementById:el,hidden:false,body:{dataset:{}}};
    runInNewContext(entry,{
      pin:{},mountLattice(){},getComputedStyle:()=>({getPropertyValue:()=>'2'}),
      window:{WebGL2RenderingContext:true,addEventListener(){}},document:doc,
      location:{hash:'#'+token},history:{replaceState(){}},Option:class{constructor(_,v){this.value=v}},
      validate,fromBinary,ReplayDataSchema,checkScene(){},ReplayScene:Scene,ReplayClock,
      indexFrames,frameAt,hudTimeline,AbortController,AbortSignal,URL,Blob,cancelAnimationFrame(){},
      receive:async(key,kind)=>{assert.equal(key,token);reads.push(kind);return bytes}
    });
    assert.equal(doc.body.dataset.boot,'ready');
    assert.equal(el('controls').hidden,true);
    const opening=el(flat?'open-flat':'open').onclick();
    if(!flat){
      await started.promise;
      assert.equal(el('controls').hidden,true);
      assert.deepEqual(rendering,[[false,668,undefined,undefined]]);
      loaded.resolve();
    }
    await opening;
    assert.equal(el('controls').hidden,false);
    assert.equal(el('gate').hidden,true);
    assert.deepEqual(reads,flat?['replay']:['replay','scene']);
    assert.equal(el('tick').value,'100');
    if(flat){
      assert.equal(el('flat').height,615);
      assert.deepEqual(labels,['1']);
    }else assert.deepEqual(rendering.at(-1),[true,615,100,1n]);
  }
});

async function accountFixture(t){
  const db=new DatabaseSync(':memory:');
  db.exec(readFileSync(new URL('../share/schema.sql',import.meta.url),'utf8'));
  const other='b'.repeat(64);
  db.prepare("INSERT INTO owners(uid,login) VALUES('one',?),('two',?)").run(sha(token),sha(other));
  db.prepare("INSERT INTO scenes(map,hash,bytes) VALUES('de_fixture',?,3)").run(sha('glb'));
  const objects=new Map(),calls=[];
  const env={DB:{prepare(sql){
    const q=db.prepare(sql);
    return {bind:(...args)=>({first:()=>q.get(...args),all:()=>({results:q.all(...args)}),run:()=>q.run(...args)})};
  }},PRIVATE:{
    async put(key,value){calls.push('put');objects.set(key,value);return {size:value.length}},
    async get(key){calls.push('get');const value=objects.get(key);return {size:value.length,body:new Response(value).body}},
    async delete(keys){calls.push('delete');keys.forEach(k=>objects.delete(k))}
  },SCENES:{async get(key){calls.push('scene');assert.equal(key,'approved/'+sha('glb'));return {size:3,body:'glb'}}}};
  const previous=crypto.DigestStream;
  crypto.DigestStream=class extends WritableStream{
    constructor(){
      const h=createHash('sha256');super({write:b=>{h.update(b)}});
      Object.defineProperty(this,'digest',{get:()=>h.digest()});
    }
  };
  t.after(()=>{db.close();if(previous)crypto.DigestStream=previous;else delete crypto.DigestStream});
  const send=(key,path,data)=>worker.fetch(new Request('https://test.invalid/'+(path.startsWith('private/')?path:'owner/'+path),
    {method:path.startsWith('private/')?'GET':'POST',headers:{Authorization:'Bearer '+key},body:data}),env);
  const login=async key=>(await (await send(key,'login')).json()).session;
  const a=await login(token),b=await login(other);
  const info={map:'de_fixture',sha:sha(body),chunks:[sha(body)],size:body.length};
  const start=(opts={})=>send(a,'start',JSON.stringify({...info,...opts}));
  const {id}=await (await start()).json();
  return {db,env,send,a,b,start,id,calls,objects};
}
test('owner isolation, resume, digest, scope, revoked and expired grants',async t=>{
  const {db,a,b,send,id,calls,start}=await accountFixture(t);
  assert.deepEqual(await (await send(b,'history')).json(),[]);
  for(const op of ['part/0','link','finish','discard','revoke']){
    assert.equal((await send(b,id+'/'+op)).status,404);
  }
  assert.equal((await send(a,id+'/link')).status,409);
  assert.equal((await send(a,id+'/part/0',body.slice(1))).status,422);
  assert.deepEqual(calls,[]);
  const put=()=>send(a,id+'/part/0',body);
  assert.deepEqual((await Promise.all([put(),put()])).map(r=>r.status).sort(),[200,409]);
  assert.equal((await (await start()).json()).done,1);
  assert.equal((await send(a,id+'/finish')).status,200);
  assert.equal((await send(a,id+'/finish')).status,200);
  assert.deepEqual(calls,['put','get']);
  assert.equal((await send(a,id+'/discard')).status,409);
  const grant=async()=>(await (await send(a,id+'/link')).json()).link;
  const link=await grant();
  assert.equal((await send(link,'history')).status,403);
  assert.equal(await (await send(link,'private/scene')).text(),'glb');
  assert.equal(sha(Buffer.from(await (await send(link,'private/replay')).arrayBuffer())),sha(body));
  await send(a,id+'/revoke');
  assert.equal((await send(link,'private/replay')).status,404);
  const expired=await grant();
  db.exec('UPDATE links SET expires=unixepoch()');
  assert.equal((await send(expired,'private/scene')).status,404);
  await send(a,'logout');
  assert.equal((await send(a,'history')).status,403);
  db.exec('UPDATE sessions SET expires=0');
  assert.equal((await send(b,'history')).status,403);
});
test('lost PUT acknowledgement retains a fence even after timeout',async t=>{
  const {env,send,id,start,db,a}=await accountFixture(t);
  const put=env.PRIVATE.put;
  env.PRIVATE.put=async(...args)=>{await put(...args);throw Error()};
  assert.equal((await send(a,id+'/part/0',body)).status,503);
  db.exec('UPDATE uploads SET until=0');
  assert.equal((await start()).status,409);
  assert.equal((await send(a,id+'/discard')).status,409);
  assert.equal((await (await send(a,'history')).json())[0].state,'uncertain');
});
test('cleanup retry, whole digest mismatch and raw input rejection',async t=>{
  const {env,send,id,start,objects,a}=await accountFixture(t);
  assert.equal((await send(a,id+'/part/0',body)).status,200);
  const remove=env.PRIVATE.delete;
  env.PRIVATE.delete=async()=>{throw Error()};
  assert.equal((await send(a,id+'/discard')).status,503);
  assert.equal((await start()).status,409);
  env.PRIVATE.delete=remove;
  assert.equal((await send(a,id+'/discard')).status,200);
  assert.equal(objects.size,0);
  const bad=(await (await start({sha:sha('bad')})).json()).id;
  assert.equal((await send(a,bad+'/part/0',body)).status,200);
  assert.equal((await send(a,bad+'/finish')).status,422);
  assert.equal((await send(a,bad+'/link')).status,409);
  const raw=(await (await start({sha:sha(pb),size:pb.length,chunks:[sha(pb)]})).json()).id;
  assert.equal((await send(a,raw+'/part/0',pb)).status,422);
});
test('monthly reservations fail before R2 and storage includes incomplete uploads',async t=>{
  const {db,send,a,id,calls,start}=await accountFixture(t);
  const cap=kind=>db.prepare("INSERT OR REPLACE INTO meters VALUES(?||strftime('%Y-%m','now'),100000)").run(kind);
  cap('a');
  assert.equal((await send(a,id+'/part/0',body)).status,429);
  assert.deepEqual(calls,[]);
  db.exec('DELETE FROM meters');
  await send(a,id+'/part/0',body);
  cap('b');
  assert.equal((await send(a,id+'/finish')).status,429);
  assert.deepEqual(calls,['put']);
  const size=268435456,chunks=Array(32).fill(sha(body));
  for(let n=0;n<4;n++)assert.equal((await start({size,chunks,sha:sha(String(n))})).status,n===3?429:200);
  cap('request');
  assert.equal((await send(a,'history')).status,429);
});

test('canonical wire filter survives every split and rejects invalid nested data',()=>{
  for(let i=0;i<=body.length;i++){
    const check=validator('de_fixture');
    check.write(body.subarray(0,i));check.write(body.subarray(i));check.finish();
  }
  for(const mutate of [
    a=>a.header.serverName='secret',a=>a.players[0].name='other',
    a=>a.frames[0].weapon='private',a=>a.frames[0].x=Infinity,a=>a.frames[0].eyeY=NaN,
    a=>a.frames[0].steamId=2n,a=>a.kills[0].killerSteamId=999n,
    a=>a.bombs[0].eventType='other',a=>a.bombs[0].playerSteamId=2n,
    a=>a.rounds[0].endTick=9,a=>a.rounds=Array(257).fill(a.rounds[0]),
    a=>a.frames.push(a.frames[0]),a=>a.frames=[],
  ]){
    const replay=fromBinary(ReplayDataSchema,body);mutate(replay);
    assert.throws(()=>validate(toBinary(ReplayDataSchema,replay)));
  }
  for(const tail of [[0],[82,255,2],[82,2,8],[82,2,8,128],[82,2,80,1],[82,4,8,1,8,2],[82,3,8,129,0]])
    assert.throws(()=>validate(Uint8Array.from([...body,...tail])));
  assert.throws(()=>validator('de_wrong').write(body));
  assert.throws(()=>validate(body.slice(0,-1)));
});
test('correct full hash cannot bless an arbitrary suffix, legacy ready is not verified',async t=>{
  const {db,a,send,start,env,id}=await accountFixture(t);
  const bytes=Uint8Array.from([...body,90,2,8,1]);
  const bad=(await (await start({size:bytes.length,sha:sha(bytes),chunks:[sha(bytes)]})).json()).id;
  assert.equal((await send(a,bad+'/part/0',bytes)).status,200);
  assert.equal((await send(a,bad+'/finish')).status,422);
  assert.equal((await send(a,bad+'/link')).status,409);
  await send(a,id+'/part/0',body);
  db.exec("UPDATE uploads SET state='ready'");
  db.prepare("INSERT INTO links VALUES(?,?,unixepoch()+60,4,0)").run(sha(token),id);
  assert.equal((await send(token,'private/replay')).status,404);
  assert.equal((await send(a,id+'/link')).status,409);
  assert.equal((await send(a,id+'/finish')).status,200);
  assert.equal((await send(a,id+'/link')).status,200);
  delete env.SCENES;
  assert.equal((await send(token,'private/replay')).status,404);
});
test('expired lease cannot authorize discard or another writer while PUT is in flight',async t=>{
  const {db,a,id,env,send,objects}=await accountFixture(t);
  const entered=Promise.withResolvers(),release=Promise.withResolvers();
  const put=env.PRIVATE.put;
  env.PRIVATE.put=async(...args)=>{entered.resolve();await release.promise;return put(...args)};
  const pending=send(a,id+'/part/0',body);
  await entered.promise;
  db.exec('UPDATE uploads SET until=0');
  for(const op of ['discard','part/0','finish','link'])assert.equal((await send(a,id+'/'+op,body)).status,409);
  release.resolve();assert.equal((await pending).status,200);
  assert.equal((await send(a,id+'/discard')).status,200);
  assert.equal(objects.size,0);
});

import {pack,inspect,verifyPart,digest,windowIndex} from '../share/windows.mjs';
test('v2 lossless windows keep full tick groups, span gaps and reject altered contracts',async()=>{
  const a=fromBinary(ReplayDataSchema,body);
  a.rounds[0].endTick=20000;
  a.frames=Array.from({length:9000},(_,i)=>({...a.frames[0],tick:10+i*2,x:i%23}));
  const original=toBinary(ReplayDataSchema,a);
  const {manifest:m,chunks}=await pack(original);
  assert.equal(inspect(m).frames,a.frames.length);
  assert.ok(chunks.length>=4);
  const decoded=fromBinary(ReplayDataSchema,await verifyPart(m,0,chunks[0]));
  for(let i=1;i<chunks.length;i++){
    const raw=await verifyPart(m,i,chunks[i]);
    decoded.frames.push(...fromBinary(ReplayDataSchema,raw).frames);
    assert.equal(windowIndex(m.parts,m.parts[i][3]),i);
    if(i>1)assert.equal(windowIndex(m.parts,m.parts[i][3]-1),i-1);
  }
  assert.deepEqual(toBinary(ReplayDataSchema,decoded),original);
  for(const change of [m=>m.parts[2][3]=m.parts[1][4],m=>m.parts.reverse(),
    m=>m.parts[1][5]=4097,m=>m.meta[1]=0,m=>m.parts[1][7]=NaN]){
    const copy=structuredClone(m);change(copy);assert.throws(()=>inspect(copy));
  }
  for(const i of [2,3,4,5,6,7]){
    const copy=structuredClone(m);copy.parts[1][i]++;
    await assert.rejects(verifyPart(copy,1,chunks[1]));
  }
  const copy=structuredClone(m);copy.meta[1]=2;
  await assert.rejects(verifyPart(copy,0,chunks[0]));
  const bad=chunks[1].slice();bad[15]^=1;
  await assert.rejects(verifyPart(m,1,bad));
  const compressed=new Uint8Array(await new Response(new Blob([new Uint8Array(140000)]).stream()
    .pipeThrough(new CompressionStream('gzip'))).arrayBuffer());
  copy.parts[1][0]=await digest(compressed);copy.parts[1][1]=compressed.length;
  await assert.rejects(verifyPart(copy,1,compressed));
  a.frames[4040].tick=1;
  await assert.rejects(pack(toBinary(ReplayDataSchema,a)));
});

test('v2 prefix CAS, retry, owner isolation, publication and revoke cover all windows',async t=>{
  const {env,db,a,b,send,calls}=await accountFixture(t);
  const {manifest,chunks}=await pack(body);
  const start=()=>send(a,'windows',JSON.stringify(manifest));
  assert.equal((await start()).status,403);
  env.WINDOWS_LOCAL='1';
  const {id}=await (await start()).json();
  assert.equal((await send(b,id+'/part/0',chunks[0])).status,404);
  assert.equal((await send(a,id+'/part/1',chunks[1])).status,409);
  assert.equal((await send(a,id+'/finish')).status,409);
  const sendHead=()=>send(a,id+'/part/0',chunks[0]);
  assert.deepEqual((await Promise.all([sendHead(),sendHead()])).map(r=>r.status).sort(),[200,409]);
  assert.equal((await (await start()).json()).done,1);
  assert.equal((await send(a,id+'/link')).status,409);
  assert.equal((await send(a,id+'/part/1',chunks[1])).status,200);
  assert.equal((await send(a,id+'/finish')).status,200);
  assert.equal((await send(a,id+'/finish')).status,200);
  assert.deepEqual(calls,['put','put']);
  assert.equal(db.prepare('SELECT count(*) n FROM verified_v1').get().n,0);
  const {link}=await (await send(a,id+'/link')).json();
  assert.deepEqual(await (await send(link,'private/replay')).json(),manifest);
  assert.equal((await send(link,'private/window/2')).status,404);
  db.exec('UPDATE window_reads SET left_count=1');
  assert.equal((await send(link,'private/window/1')).status,200);
  assert.equal((await send(link,'private/window/0')).status,404);
  db.exec('UPDATE window_reads SET left_count=1; UPDATE links SET remaining=0');
  assert.equal((await (await send(a,'history')).json()).find(r=>r.id===id).active,1);
  await send(a,id+'/revoke');
  assert.equal((await send(link,'private/window/0')).status,404);
  assert.deepEqual(calls,['put','put','get']);
});

test('v2 direct reads respect backing offsets, per-record bounds and missing defaults',()=>{
  const context={players:1,duration:20,end:20};
  const first=[50,9,8,1,16,1,29,0,0,128,63]; // x=1
  const next=[50,4,8,2,16,1]; // omitted x defaults to zero
  const bytes=Uint8Array.from([255,...first,...next,255]);
  const view=bytes.subarray(1,bytes.length-1);
  assert.deepEqual(segment('de_fixture',view,context),[1,2,2,5,0,1,0,0]);
  for(const record of [
    [50,3,8,2,16], // cannot read a varint from the following record
    [50,5,8,2,16,1,29], // truncated float
    [50,2,8,2], // no inherited player ID
    [50,129,2,...new Uint8Array(257)], // record length >256
  ])assert.throws(()=>segment('de_fixture',Uint8Array.from([...first,...record,50,4,8,3,16,1]),context));
  assert.throws(()=>segment('de_fixture',view.subarray(0,-1),context));
  assert.throws(()=>segment('de_fixture',new Uint8Array(131073),context));
});

test('pinned synthetic v2 rejects v1, alternate replay, altered windows and mismatched D1 without R2',async t=>{
  const {env,db,a,b,send,calls}=await accountFixture(t);
  const {manifest,chunks}=await pack(body);
  const index=JSON.stringify(manifest);
  env.PAID_PIN={root:sha(index),map:'de_fixture',scene:sha('glb'),sceneBytes:3,
    bytes:inspect(manifest).bytes,index:index.length};
  const start=()=>send(a,'windows',index);
  assert.equal((await send(a,'start','{}')).status,404);
  assert.equal((await send(a,'windows',index.replace('fixture','another'))).status,422);
  const {id}=await (await start()).json();
  assert.ok(id);
  assert.equal((await send(b,id+'/part/0',chunks[0])).status,404);
  const bad=chunks[0].slice();bad[10]^=1;
  assert.equal((await send(a,id+'/part/0',bad)).status,422);
  assert.deepEqual(calls,[]);
  assert.equal((await send(a,id+'/part/0',chunks[0])).status,200);
  assert.equal((await send(a,id+'/part/0',chunks[0])).status,409);
  assert.equal((await (await start()).json()).done,1);
  db.exec("UPDATE meters SET used=10000 WHERE kind LIKE 'a%'");
  assert.equal((await send(a,id+'/part/1',chunks[1])).status,429);
  assert.deepEqual(calls,['put']);
  db.exec("UPDATE meters SET used=1 WHERE kind LIKE 'a%'");
  assert.equal((await send(a,id+'/part/1',chunks[1])).status,200);
  assert.equal((await send(a,id+'/finish')).status,200);
  const {link}=await (await send(a,id+'/link')).json();
  assert.equal((await send(link,'private/window/1')).status,404); // missing stored checksum
  assert.deepEqual(calls,['put','put','get']);
  db.prepare('UPDATE uploads SET chunks=? WHERE id=?').run(index.replace('fixture','another'),id);
  assert.equal((await send(link,'private/replay')).status,404);
  assert.equal((await send(link,'private/window/0')).status,404);
  db.prepare('UPDATE uploads SET chunks=? WHERE id=?').run(index,id);
  db.exec('UPDATE links SET expires=unixepoch()-1');
  assert.equal((await send(link,'private/window/0')).status,404);
  assert.deepEqual(calls,['put','put','get']);
});

test('pinned discard budgets the confirmed prefix plus one possible unacknowledged part',async t=>{
  const {env,db,a,b,send,calls,objects}=await accountFixture(t);
  const {manifest,chunks}=await pack(body);
  const index=JSON.stringify(manifest);
  assert.ok(chunks.length>1);
  env.PAID_PIN={root:sha(index),map:'de_fixture',scene:sha('glb'),sceneBytes:3,
    bytes:inspect(manifest).bytes,index:index.length};
  const start=()=>send(a,'windows',index);
  const {id}=await (await start()).json();
  // PUT succeeded, but D1 could not advance done. The first key must still be removed.
  db.exec("CREATE TRIGGER interrupt BEFORE UPDATE OF done ON uploads BEGIN SELECT RAISE(ABORT,'offline'); END");
  assert.equal((await send(a,id+'/part/0',chunks[0])).status,503);
  assert.equal(objects.size,1);
  assert.equal((await (await start()).json()).done,0);
  assert.equal((await send(b,id+'/discard')).status,404);
  db.exec("INSERT INTO meters VALUES('remove'||strftime('%Y-%m','now'),10000)");
  const discard=()=>send(a,id+'/discard');
  assert.equal((await discard()).status,429);
  assert.equal((await start()).status,409);
  assert.deepEqual(calls,['put']);
  db.exec("UPDATE meters SET used=9999 WHERE kind LIKE 'remove%'");
  const remove=env.PRIVATE.delete,keys=[];
  env.PRIVATE.delete=async batch=>{keys.push(...batch);await remove(batch)};
  assert.equal((await discard()).status,200);
  assert.deepEqual(keys,['review-v2/'+id+'/0']);
  assert.equal(objects.size,0);
  assert.equal(db.prepare("SELECT used FROM meters WHERE kind LIKE 'remove%'").get().used,10000);
  assert.equal((await discard()).status,404);
  assert.deepEqual(calls,['put','delete']);
});

test('pinned discard includes a part committed between lookup and discard lock',async t=>{
  const {env,db,a,send,objects}=await accountFixture(t);
  const {manifest,chunks}=await pack(body);
  const index=JSON.stringify(manifest);
  env.PAID_PIN={root:sha(index),map:'de_fixture',scene:sha('glb'),sceneBytes:3,
    bytes:inspect(manifest).bytes,index:index.length};
  const {id}=await (await send(a,'windows',index)).json();
  const prepare=env.DB.prepare;
  let interleaved=false;
  env.DB.prepare=sql=>{
    const stmt=prepare(sql);
    if(!sql.includes("SET state='discarding'"))return stmt;
    return {bind:(...args)=>({first:async()=>{
      assert.equal((await send(a,id+'/part/0',chunks[0])).status,200);
      assert.equal((await send(a,id+'/part/1',chunks[1])).status,200);
      interleaved=true;
      return stmt.bind(...args).first();
    }})};
  };
  assert.equal((await send(a,id+'/discard')).status,200);
  assert.ok(interleaved);
  assert.equal(objects.size,0);
  assert.equal(db.prepare("SELECT used FROM meters WHERE kind LIKE 'remove%'").get().used,2);
});

async function pendingPin(t){
  const f=await accountFixture(t);
  const {manifest,chunks}=await pack(body);
  const index=JSON.stringify(manifest);
  f.env.PAID_PIN={root:sha(index),map:'de_fixture',scene:sha('glb'),sceneBytes:3,
    bytes:inspect(manifest).bytes,index:index.length};
  const {id}=await (await f.send(f.a,'windows',index)).json();
  const meter=kind=>f.db.prepare("SELECT used FROM meters WHERE kind=?||strftime('%Y-%m','now')").get(kind)?.used||0;
  const row=()=>f.db.prepare('SELECT * FROM uploads WHERE id=?').get(id);
  const expire=()=>f.db.prepare('UPDATE uploads SET until=0 WHERE id=?').run(id);
  return {...f,id,row,expire,meter,put:()=>f.send(f.a,id+'/part/0',chunks[0]),discard:()=>f.send(f.a,id+'/discard')};
}

test('pinned discard admits one in-flight delete and charges only its keys',async t=>{
  const {env,discard,meter,row,send,id,b}=await pendingPin(t);
  const entered=Promise.withResolvers(),release=Promise.withResolvers();
  let attempts=0;
  env.PRIVATE.delete=async()=>{if(++attempts===1){entered.resolve();await release.promise}};
  const first=discard();
  await entered.promise;
  const other=await send(b,id+'/discard');
  const duplicate=await discard();
  const retained=row()?.state;
  release.resolve();
  const result=await first;
  assert.deepEqual([other.status,duplicate.status,result.status,retained,attempts,meter('remove')],
    [404,409,200,'discarding',1,1]);
});

test('pinned part only charges the winner and never reopens an uncertain PUT',async t=>{
  const {env,put,discard,expire,meter,row}=await pendingPin(t);
  const entered=Promise.withResolvers(),release=Promise.withResolvers();
  let attempts=0;
  env.PRIVATE.put=async()=>{attempts++;entered.resolve();await release.promise;throw Error('lost ack')};
  const first=put();
  await entered.promise;
  expire();
  assert.equal((await put()).status,409);
  assert.equal((await discard()).status,409);
  release.resolve();
  assert.equal((await first).status,503);
  assert.equal((await put()).status,409);
  assert.ok(row().busy);
  assert.deepEqual([attempts,meter('a')],[1,1]);
});

test('pinned lost DELETE and failed D1 completion preserve storage through bounded retries',async t=>{
  const {env,db,put,discard,expire,meter,row,objects,calls}=await pendingPin(t);
  assert.equal((await put()).status,200);
  const remove=env.PRIVATE.delete;
  env.PRIVATE.delete=async keys=>{await remove(keys);throw Error('lost ack')};
  assert.equal((await discard()).status,503);
  assert.equal(objects.size,0);
  const original=row();
  assert.equal(original.state,'discarding');
  assert.ok(original.until>Math.floor(Date.now()/1000)+850);
  assert.equal((await discard()).status,409);
  assert.equal((await put()).status,409);
  assert.equal(meter('remove'),2);
  expire();
  env.PRIVATE.delete=remove;
  db.exec("CREATE TRIGGER offline BEFORE DELETE ON uploads BEGIN SELECT RAISE(ABORT,'offline'); END");
  assert.equal((await discard()).status,503);
  assert.equal(row().size,original.size);
  assert.notEqual(row().busy,original.busy);
  assert.equal((await discard()).status,409);
  assert.equal(meter('remove'),4);
  db.exec('DROP TRIGGER offline');
  expire();
  assert.equal((await discard()).status,200);
  assert.equal(row(),undefined);
  assert.equal(meter('remove'),6);
  assert.deepEqual(calls,['put','delete','delete','delete']);
});

test('pinned late DELETE cannot release a newer discard reservation',async t=>{
  const {env,discard,expire,meter,row}=await pendingPin(t);
  const entered=Promise.withResolvers(),release=Promise.withResolvers();
  env.PRIVATE.delete=async()=>{entered.resolve();await release.promise};
  const first=discard();
  await entered.promise;
  expire();
  env.PRIVATE.delete=async()=>{throw Error('offline')};
  assert.equal((await discard()).status,503);
  const retry=row();
  release.resolve();
  assert.equal((await first).status,409);
  assert.deepEqual(row(),retry);
  assert.equal((await discard()).status,409);
  assert.equal(meter('remove'),2);
});

test('pinned D1 meter failures release only pre-dispatch locks',async t=>{
  const {db,put,discard,row,calls}=await pendingPin(t);
  db.exec(`CREATE TRIGGER offline BEFORE INSERT ON meters
    WHEN NEW.kind LIKE 'a%' OR NEW.kind LIKE 'remove%' BEGIN SELECT RAISE(ABORT,'offline'); END`);
  assert.equal((await put()).status,503);
  assert.equal(row().busy,null);
  assert.equal(row().state,'pending');
  assert.equal((await discard()).status,503);
  assert.equal(row().busy,null);
  assert.equal(row().state,'discarding');
  assert.deepEqual(calls,[]);
  db.exec('DROP TRIGGER offline');
  assert.equal((await discard()).status,200);
  assert.deepEqual(calls,['delete']);
});
