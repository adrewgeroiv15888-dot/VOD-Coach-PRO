import test from 'node:test';
import assert from 'node:assert/strict';
import {canPersist,change,summary,validEntry} from '../local-import/history.mjs';

const player={id:1,name:'private',played:1,stats:[1,0,0,'80.0','100.0%']};
const data={map:'de_mirage',score:'1 : 0',players:[player,{...player,id:2}]};
const model={direct:true,rounds:[{Number:1,Start:10,Live:20,End:99,Winner:3}]};

test('only secure top-level loopback offers explicit storage',()=>{
  const win={isSecureContext:true,location:{protocol:'http:',hostname:'127.0.0.1'}};
  win.top=win;
  assert.ok(canPersist(win));
  for(const [protocol,hostname] of [['file:',''],['https:','localhost.example'],['https:','example.com']]){
    win.location={protocol,hostname};
    assert.equal(canPersist(win),false);
  }
  win.location={protocol:'http:',hostname:'localhost'};
  win.top={};
  assert.equal(canPersist(win),false);
});

test('history copies only validated direct overview fields, never an identity or untrusted map',async()=>{
  const row=await summary({...data,map:'de_private'},model,1);
  assert.equal(row.map,'—');
  assert.deepEqual(row.stats,player.stats);
  assert.notEqual(row.stats,player.stats);
  assert.ok(!JSON.stringify(row).includes('private'));
  assert.deepEqual(Object.keys(row).sort(),['id','map','played','rounds','score','slot','stats','token']);
  assert.equal(await summary(data,{...model,direct:false},1),null);
  assert.equal(await summary(data,model,3),null);
  assert.equal(await summary({...data,players:[{...player,played:null}]},model,1),null);
  assert.equal(await summary({...data,score:'—'},model,1).then(r=>r.score),'—');
});

test('repeat imports deduplicate and stale delete cannot erase a later insertion',async()=>{
  const a=await summary(data,model,1),b=await summary(data,model,2);
  const next=await summary({...data,players:[{...player,name:'changed'}]},model,1);
  assert.equal(a.id,next.id);
  assert.notEqual(a.token,next.token);
  assert.notEqual(a.id,b.id);
  assert.notEqual(a.id,(await summary(data,{...model,rounds:[{...model.rounds[0],End:101}]},1)).id);
  const rows=change([b],a);
  assert.throws(()=>change(rows,next),/duplicate/);
  assert.deepEqual(change(rows,null,a),[b]);
  assert.deepEqual(change([next,b],null,a),[next,b]);
});

test('do not migrate, overwrite or evict malformed or full history',async()=>{
  const a=await summary(data,model,1);
  for(const bad of [{name:'private'},{map:'private'},{score:'2 : 0'},{stats:[0,0,0,'1.1','101.0%']},{slot:65}]){
    assert.equal(validEntry({...a,...bad}),false);
    assert.throws(()=>change([{...a,...bad}],a),/schema/);
  }
  const full=Array.from({length:100},(_,i)=>({...a,id:i.toString(16).padStart(64,'0')}));
  assert.throws(()=>change(full,a),/limit/);
  assert.equal(full.length,100);
});
