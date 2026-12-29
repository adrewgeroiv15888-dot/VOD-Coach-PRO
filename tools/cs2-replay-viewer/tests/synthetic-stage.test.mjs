import test from 'node:test';
import assert from 'node:assert/strict';
import stage from '../share/staging.mjs';

test('stage rejects missing Access, alternate hosts, limiter failure and non-fixture data before D1',async()=>{
  const host='staging.example.invalid';
  const gate={limit:async()=>({success:true})};
  const env={STAGE_HOST:host,DB:{},PRIVATE:{},SCENES:{},API_GATE:gate,LOGIN_GATE:gate};
  const keys=await crypto.subtle.generateKey({name:'RSASSA-PKCS1-v1_5',modulusLength:2048,
    publicExponent:new Uint8Array([1,0,1]),hash:'SHA-256'},true,['sign','verify']);
  env.ACCESS_PUBLIC_KEYS=JSON.stringify([{...await crypto.subtle.exportKey('jwk',keys.publicKey),kid:'example'}]);
  env.ACCESS_AUD='a'.repeat(64);env.ACCESS_ISSUER='https://test.cloudflareaccess.com';
  const now=Math.floor(Date.now()/1000),enc=value=>Buffer.from(JSON.stringify(value)).toString('base64url');
  async function signed(overrides={}){
    const header=enc({alg:'RS256',kid:'example'});
    const payload=enc({iss:env.ACCESS_ISSUER,aud:[env.ACCESS_AUD],exp:now+60,iat:now,sub:'one',type:'app',...overrides});
    const message=header+'.'+payload;
    const sig=await crypto.subtle.sign('RSASSA-PKCS1-v1_5',keys.privateKey,Buffer.from(message));
    return message+'.'+Buffer.from(sig).toString('base64url');
  }
  const jwt=await signed();
  const request=(path,body='',hostname=host,headers={'Cf-Access-Jwt-Assertion':jwt})=>
    stage.fetch(new Request('https://'+hostname+'/owner/'+path,{method:'POST',headers:{...headers,'CF-Connecting-IP':'192.0.2.1'},body}),env);
  assert.equal((await request('login','',host,{})).status,403);
  assert.equal((await request('login','','other.invalid')).status,403);
  for(const token of ['synthetic',jwt.slice(0,-6)+'AAAAAA',await signed({exp:now-1}),await signed({nbf:now+90}),
    await signed({aud:['b'.repeat(64)]}),await signed({iss:'https://other.cloudflareaccess.com'})]){
    assert.equal((await request('login','',host,{'Cf-Access-Jwt-Assertion':token})).status,403);
  }
  assert.equal((await request('windows','{}')).status,403);
  assert.equal((await request('start','{}')).status,422);
  assert.equal((await request('x/part/0',new Uint8Array(5633))).status,422);
  assert.equal((await request('x/part/0',new Uint8Array(5634))).status,413);
  env.LOGIN_GATE={limit:async()=>({success:false})};
  assert.equal((await request('login')).status,429);
  env.API_GATE={limit:async()=>{throw Error()}};
  assert.equal((await request('start')).status,503);
});
