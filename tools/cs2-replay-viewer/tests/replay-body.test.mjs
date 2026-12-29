import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import {runInNewContext} from 'node:vm';
import {replayBody} from '../src/lib/replay/replay-body.ts';

const signal = new AbortController().signal;
function pending(headers={}) {
  let stream, cancelled=false;
  const response=new Response(new ReadableStream({
    start(c){stream=c},
    cancel(){cancelled=true;return new Promise(()=>{});}
  }),{headers});
  return {response,stream,cancelled:()=>cancelled};
}

test('chunked and decoded gzip bytes, exact cap and bounded HTTP detail',async()=>{
  for(const headers of [{},{'Content-Length':'3'},{'Content-Length':'2','Content-Encoding':'gzip'}]){
    const {response,stream}=pending(headers);
    const read=replayBody(response,signal,3);
    stream.enqueue(Uint8Array.of(1));
    await new Promise(resolve=>setTimeout(resolve,5));
    stream.enqueue(Uint8Array.of(2,3));
    stream.close();
    assert.deepEqual([...await read],[1,2,3]);
    assert.equal(response.body.locked,false);
  }
  await assert.rejects(replayBody(Response.json({detail:'Ошибка DEM'},{status:422}),signal),/Ошибка DEM/);
});

test('rejects declared or actual overflow, malformed length, empty and truncated bodies',async()=>{
  for(const [length,pattern] of [['9',/лимит/],['bad',/длина/],['1',/больше/],[null,/лимит/]]){
    const p=pending(length?{'Content-Length':length}:{});
    p.stream.enqueue(new Uint8Array(length?2:4));
    await assert.rejects(replayBody(p.response,signal,3),pattern);
    assert.ok(p.cancelled()&&!p.response.body.locked);
  }
  await assert.rejects(replayBody(new Response('a',{headers:{'Content-Length':'2'}}),signal),/не полностью/);
  await assert.rejects(replayBody(new Response(''),signal),/пустой/);
  const p=pending();
  const read=replayBody(p.response,signal);
  p.stream.error(Error('broken'));
  await assert.rejects(read,/прервана/);
});

test('deadline cancels stalled body without waiting for transport teardown',{timeout:2000},async()=>{
  const p=pending();
  p.stream.enqueue(Uint8Array.of(1));
  await assert.rejects(replayBody(p.response,signal,3,20),/время передачи/);
  assert.ok(p.cancelled()&&!p.response.body.locked);
});

// Run the actual post-header branch up to the first viewer setup call.
const main=readFileSync(new URL('../frontend/src/main.ts',import.meta.url),'utf8');
const branch=main.slice(main.indexOf('    if (lifetime.aborted) {',main.indexOf('window.clearInterval(parseStatusTimer)')),
  main.indexOf('    tickRate = replay.header'));
test('A → B during body or before headers never commits stale URL, status or replay',async()=>{
  const urls=[], loading={}, status={};
  const ctx={replayBody,URL,loading,status,ReplayDataSchema:{},replay:null,demoPath:'',
    fromBinary:(_,bytes)=>({header:{mapName:'map'},players:[1],frames:[1],id:bytes[0]}),
    window:{location:{href:'http://localhost/'},history:{replaceState:(_,__,url)=>urls.push(url)}}};
  const load=runInNewContext(stripTypeScriptTypes('(async (response,lifetime,matchId)=>{'+branch+'})'),ctx);
  const a=new AbortController(), p=pending();
  const old=load(p.response,a.signal,'A');
  a.abort();
  await load(new Response(Uint8Array.of(2)),signal,'B');
  await assert.rejects(old,{name:'AbortError'});
  assert.ok(p.cancelled());
  loading.textContent=status.textContent='B';
  const late=pending();
  await load(late.response,a.signal,'A');
  assert.ok(late.cancelled());
  assert.deepEqual([loading.textContent,status.textContent,ctx.replay.id],['B','B',2]);
  assert.deepEqual(urls,['http://localhost/?match_id=B']);
});
