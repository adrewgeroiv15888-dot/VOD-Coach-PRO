import test from 'node:test';
import assert from 'node:assert/strict';
import {fixture,sha} from '../private-replay/fixture.mjs';
import {gate} from '../private-replay/gate.mjs';

const f=fixture(),body='test page',pin={size:body.length,sha256:sha(body),csp:"default-src 'none'"};
const host=f.env.REPLAY_HOST,root='https://'+host+'/';
function request(token,path='',headers={},method='GET'){
  return new Request(root+path,{method,headers:{Host:host,...token&&{'Cf-Access-Jwt-Assertion':token},...headers}});
}
async function denied(res,status){
  assert.equal(res.status,status);
  assert.match(res.headers.get('cache-control'),/no-store/);
  assert.equal(res.headers.get('access-control-allow-origin'),null);
  assert.equal(await res.text(),'');
}
test('private replay rejects before reading the asset, including a signed guest',async()=>{
  let hits=0;
  const env={...f.env,ASSETS:{fetch(){hits++;throw Error()}}};
  for(const token of [null,'bad',f.guest,f.expired,f.future,f.wrongIssuer,f.wrongAudience,f.owner+'xx']){
    await denied(await gate(request(token,'',{'Cf-Access-Authenticated-User-Email':'test-owner'}),env,pin),403);
  }
  for(const key of Object.keys(f.env))await denied(await gate(request(f.owner),{...env,[key]:undefined},pin),403);
  for(const path of ['?x=1','shell.bin','assets/shell.bin','Replay-Local.html','api','owner/login','%2Fshell.bin']){
    await denied(await gate(request(f.owner,path),env,pin),403);
  }
  for(const h of [{Host:'other.invalid'},{Range:'bytes=0-1'},{'Content-Length':'4'},{'Transfer-Encoding':'chunked'}]){
    await denied(await gate(request(f.owner,'',h),env,pin),403);
  }
  for(const method of ['POST','PUT','DELETE','OPTIONS'])await denied(await gate(request(f.owner,'',{},method),env,pin),403);
  assert.equal(hits,0);
});
test('private replay checks the entire pinned body on GET and HEAD, never proxies headers',async()=>{
  const req=request(f.owner,'',{Cookie:'ignored',Authorization:'ignored'});
  await denied(await gate(req,f.env,pin),503);
  for(const response of [new Response('test Page'),new Response(body+'!'),new Response(body.slice(1)),
    Response.redirect(root),new Response(null,{status:404}),new Response(body,{status:206}),
    new Response(body,{headers:{'Content-Length':'1'}})]){
    await denied(await gate(req,{...f.env,ASSETS:{fetch:()=>response}},pin),503);
  }
  const env={...f.env,ASSETS:{fetch(asset){
    assert.equal(asset.url,'https://assets.invalid/shell.bin');
    assert.equal(asset.method,'GET');
    assert.equal(asset.redirect,'manual');
    assert.deepEqual([...asset.headers],[]);
    return new Response(body,{headers:{'Set-Cookie':'bad','Access-Control-Allow-Origin':'*'}});
  }}};
  for(const method of ['GET','HEAD']){
    const r=method==='GET'?req:request(f.owner,'',{},method);
    await denied(await gate(r,env,{...pin,sha256:sha('wrong')}),503);
    const res=await gate(r,env,pin);
    assert.equal(res.status,200);
    assert.equal(res.headers.get('set-cookie'),null);
    assert.equal(res.headers.get('access-control-allow-origin'),null);
    assert.equal(await res.text(),method==='GET'?body:'');
  }
});
