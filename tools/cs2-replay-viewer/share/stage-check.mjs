// Fixed loopback only. No Cloudflare credentials or real match inputs.
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const read=name=>readFileSync(join(process.argv[2],name));
const hash=b=>createHash('sha256').update(b).digest('hex');
const bytes=read('fixture.zqr'),sha=hash(bytes);
assert.equal(sha,'328b40a9d3e65c02554765cd9193c40b2b893545a38ba28ba1980a70891271ce');
async function call(key,path,status=200,body){
  const res=await fetch('http://127.0.0.1:8791/'+path,{method:path.startsWith('private/')?'GET':'POST',
    redirect:'error',headers:{Authorization:'Bearer '+key},body,signal:AbortSignal.timeout(10000)});
  assert.equal(res.status,status,path.split('/').at(-1));
  return res;
}
const login=async name=>(await (await call(read(name).toString(),'owner/login')).json()).session;
const a=await login('one'),b=await login('two');
const meta={map:'de_fixture',size:bytes.length,sha,chunks:[sha]};
await call(a,'owner/start',422,JSON.stringify({...meta,map:'de_other'}));
const task=await (await call(a,'owner/start',200,JSON.stringify(meta))).json();
const p='owner/'+task.id+'/';
await call(b,p+'link',404);
const bad=Buffer.from(bytes);bad[bad.length-1]^=1;
await call(a,p+'part/0',422,bad);
if(!task.done)await call(a,p+'part/0',200,bytes);
await call(a,p+'finish');
const link=(await (await call(a,p+'link')).json()).link;
for(const kind of ['replay','scene']){
  const res=await call(link,'private/'+kind);
  assert.match(res.headers.get('cache-control'),/no-store/);
  assert.equal(hash(Buffer.from(await res.arrayBuffer())),kind==='scene'?read('hash').toString():sha);
}
await call(a,p+'revoke');
await call(link,'private/replay',404);
await call(a,'owner/logout');await call(b,'owner/logout');
console.log('PASS synthetic only, isolation, replay, scene, revoke');
