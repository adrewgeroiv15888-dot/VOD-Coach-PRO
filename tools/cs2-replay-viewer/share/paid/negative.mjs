// Disposable local second owner only. No configurable endpoint or redirects.
import {request} from 'node:https';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import assert from 'node:assert/strict';
import pin from './pin.json' with {type:'json'};
const [dir,seed,auth]=process.argv.slice(2);
const assertion=readFileSync(join(auth,'assertion'),'utf8');
const read=uid=>readFileSync(join(seed,uid),'utf8');
function send(key,path,body,status=200,jwt=assertion){
  return new Promise((resolve,reject)=>{
    const req=request({hostname:'127.0.0.1',port:8792,rejectUnauthorized:false,method:'POST',
      path:'/owner/'+path,headers:{'Cf-Access-Jwt-Assertion':jwt,Authorization:'Bearer '+key,
        'Content-Length':body?.length||0}},res=>{
      const data=[];
      res.on('data',b=>data.push(b));
      res.on('end',()=>{
        try{
          assert.equal(res.statusCode,status,path.split('/').at(-1));
          resolve(status===200?JSON.parse(Buffer.concat(data)):null);
        }catch(e){reject(e)}
      });
    });
    req.on('error',reject);req.setTimeout(8000,()=>req.destroy(Error('timeout')));req.end(body);
  });
}
await send('a'.repeat(64),'login',null,403,'invalid');
const a=(await send(read('one'),'login')).session,b=(await send(read('two'),'login')).session;
assert.deepEqual(await send(b,'history'),[]);
const file=readFileSync(join(dir,'fixture.zq2')),index=file.subarray(0,pin.index);
const packet=file.subarray(pin.index,pin.index+JSON.parse(index).parts[0][1]);
await send(b,'start',Buffer.from('{}'),404);
await send(b,'windows',Buffer.from(index.toString().replace('de_lattice','de_invalid')),422);
const task=await send(b,'windows',index);
assert.equal(task.done,0);
const prefix=task.id+'/';
await send(a,prefix+'part/0',packet,404);
const changed=Buffer.from(packet);changed[10]^=1;
await send(b,prefix+'part/0',changed,422);
await send(b,prefix+'finish',null,409);
await send(b,prefix+'part/0',packet);
await send(b,prefix+'part/0',packet,409);
assert.equal((await send(b,'windows',index)).done,1);
await send(b,prefix+'discard');
assert.deepEqual(await send(b,'history'),[]);
console.log('PASS local JWT rejection, v1, hash, UID, premature finish, retry prefix, discard');
