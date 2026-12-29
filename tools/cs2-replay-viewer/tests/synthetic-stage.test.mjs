import test from 'node:test';
import assert from 'node:assert/strict';
import stage from '../share/staging.mjs';

test('stage rejects missing Access, alternate hosts, limiter failure and non-fixture data before D1',async()=>{
  const host='staging.example.invalid';
  const gate={limit:async()=>({success:true})};
  const env={STAGE_HOST:host,DB:{},PRIVATE:{},SCENES:{},API_GATE:gate,LOGIN_GATE:gate};
  const request=(path,body='',hostname=host,headers={'Cf-Access-Jwt-Assertion':'synthetic'})=>
    stage.fetch(new Request('https://'+hostname+'/owner/'+path,{method:'POST',headers:{...headers,'CF-Connecting-IP':'192.0.2.1'},body}),env);
  assert.equal((await request('login','',host,{})).status,403);
  assert.equal((await request('login','','other.invalid')).status,403);
  assert.equal((await request('start','{}')).status,422);
  assert.equal((await request('x/part/0',new Uint8Array(5633))).status,422);
  assert.equal((await request('x/part/0',new Uint8Array(5634))).status,413);
  env.LOGIN_GATE={limit:async()=>({success:false})};
  assert.equal((await request('login')).status,429);
  env.API_GATE={limit:async()=>{throw Error()}};
  assert.equal((await request('start')).status,503);
});
