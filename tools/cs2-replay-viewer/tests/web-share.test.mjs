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
  kills:[{killerSteamId:123456n,victimSteamId:999n,tick:100}],
  bombs:[{playerSteamId:123456n,eventType:'planted'}],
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
    a.kills[0].victimSteamId,a.bombs[0].playerSteamId],[1n,1n,1n,0n,1n]);
  assert.equal(a.noises.length,0);
  assert.throws(()=>sanitize(pb,'de_other'));
});

function fixture(t){
  const db=new DatabaseSync(':memory:');
  t.after(()=>db.close());
  db.exec(readFileSync(new URL('../share/schema.sql',import.meta.url),'utf8'));
  db.prepare('INSERT INTO grants VALUES(?,?,?,unixepoch()+60,4,0)').run(sha(token),sha(body),sha('glb'));
  const keys=[];
  const env={DB:{prepare(sql){
    const first=(...args)=>db.prepare(sql).get(...args);
    return {first,bind:x=>({first:()=>first(x)})};
  }},PRIVATE:{async get(key){
    keys.push(key);
    const bytes=key.includes('/scene/')?Buffer.from('glb'):body;
    return {body:new Response(bytes).body,size:bytes.length};
  }}};
  const get=(path='/private/replay',key=token)=>worker.fetch(new Request('https://example.test'+path,
    {headers:{Authorization:'Bearer '+key}}),env);
  return {get,keys,db,env};
}

test('expired, revoked, wrong and arbitrary paths fail before storage',async t=>{
  const {get,keys,db}=fixture(t);
  assert.equal((await get('/private/replay','b'.repeat(64))).status,404);
  assert.equal((await get('/private/replay?key=another')).status,404);
  db.exec('UPDATE grants SET revoked=1');
  assert.equal((await get()).status,404);
  db.exec('UPDATE grants SET revoked=0,expires=0');
  assert.equal((await get()).status,404);assert.deepEqual(keys,[]);
});

test('same-origin client reads only bounded, verified bytes and rejects substitution',async t=>{
  const {get,keys,env}=fixture(t);
  t.mock.method(globalThis,'fetch',(url,opts)=>{
    assert.equal(opts.redirect,'error');
    return get(url,opts.headers.Authorization.slice(7));
  });
  const signal=new AbortController().signal;
  assert.deepEqual(await receive(token,'replay',signal),body);
  await receive(token,'scene',signal);
  assert.deepEqual(keys,['share-v1/replay/'+sha(body),'share-v1/scene/'+sha('glb')]);
  env.PRIVATE.get=async()=>({body:new Response('wrong').body,size:5});
  await assert.rejects(receive(token,'replay',signal),/целостность/);
  env.PRIVATE.get=async()=>({body:new Response('x').body,size:257*1048576});
  assert.equal((await get()).status,413);
});

test('concurrent reads cannot exceed grant or monthly budget, failed storage is charged',async t=>{
  const {get,keys,db,env}=fixture(t);
  db.exec('UPDATE grants SET remaining=1');
  assert.deepEqual((await Promise.all([get(),get()])).map(r=>r.status).sort(),[200,404]);
  assert.equal(keys.length,1);
  db.exec('UPDATE grants SET remaining=4; UPDATE reads SET used=9999');
  env.PRIVATE.get=async()=>{throw Error('private-error')};
  assert.equal((await get()).status,503);
  assert.equal((await get()).status,429);
  assert.equal(db.prepare('SELECT used FROM reads').get().used,10000);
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
  const {env,get,keys}=fixture(t);
  env.ASSETS={fetch:()=>new Response('page')};
  const page=await get('/');
  assert.equal(page.status,200);
  assert.match(page.headers.get('content-security-policy'),/frame-ancestors 'none'/);
  assert.match(page.headers.get('cache-control'),/no-store/);
  assert.equal(page.headers.get('referrer-policy'),'no-referrer');
  for(const path of ['/assets/example.glb','/grant.sql','/private-link.txt','/assets/replay.pb','/api/3d-viewer/voice']){
    assert.equal((await get(path)).status,404);
  }
  assert.equal((await worker.fetch(new Request('https://example.test/private/replay',{method:'POST'}),env)).status,404);
  assert.deepEqual(keys,[]);
});

test('grant cannot choose another scene or spend budget after a D1 failure',async t=>{
  const {get,env,keys,db}=fixture(t);
  db.exec("UPDATE grants SET scene=replace(hex(zeroblob(32)),'0','/')");
  assert.equal((await get('/private/scene')).status,503);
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
  const context={window:{WebGL2RenderingContext:true,addEventListener:(k,fn)=>events[k]=fn},
    document:doc,location:{hash:'#'+token},history:{replaceState(){removed=true}},
    Option:class{constructor(_,value){this.value=value}},ReplayScene:MockScene,ReplayClock,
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
