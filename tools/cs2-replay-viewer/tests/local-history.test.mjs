import test from 'node:test';
import assert from 'node:assert/strict';
import {replayLabel,canPersist,change,historyDifference,orderedHistory,retainSelection,summary,validEntry} from '../local-import/history.mjs';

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

test('history sorts a filtered copy numerically, keeping ties stable and unknowns last',async()=>{
  const a=await summary(data,model,1);
  const b=await summary({...data,map:'de_nuke'},model,1);
  const c=await summary({...data,players:[{...player,stats:[0,0,0,'100.0','0.0%']}]},model,1);
  const d=await summary({...data,players:[{...player,stats:[0,0,0,'—','—']}]},model,1);
  const rows=Object.freeze([d,a,c,b]);
  assert.deepEqual(orderedHistory(rows,'','newest'),rows);
  assert.deepEqual(orderedHistory(rows,'','oldest'),[b,c,a,d]);
  assert.deepEqual(orderedHistory(rows,'','adr-desc'),[c,a,b,d]);
  assert.deepEqual(orderedHistory(rows,'','adr-asc'),[a,b,c,d]);
  assert.deepEqual(orderedHistory(rows,'de_mirage','kast-asc'),[c,a,d]);
  assert.deepEqual(orderedHistory(rows,'de_mirage','kast-desc'),[a,c,d]);
  assert.deepEqual(orderedHistory(rows,'—','newest'),[]);
});

test('only two distinct summaries produce signed differences in selection order',async()=>{
  const a=await summary(data,model,1);
  const b=await summary({...data,score:'—',players:[{...player,played:3,stats:[0,1,0,'80.1','66.7%']}]},
    {...model,rounds:[1,2,3].map(n=>({...model.rounds[0],Number:n,Start:n*100,Live:n*100+10,End:n*100+99}))},1);
  const replacement=await summary(data,model,1);
  for(const pair of [[],[a],[a,replacement],[a,b,replacement],[a,{...b,extra:true}]])
    assert.equal(historyDifference(pair),null);
  assert.deepEqual(historyDifference([a,b]),['-1','+1','0','+0.1','-33.3 п. п.','+2']);
  assert.deepEqual(historyDifference([b,a]),['+1','-1','0','-0.1','+33.3 п. п.','-2']);
});

test('unknown components stay unknown independently, including zero vs missing',async()=>{
  const a=await summary({...data,players:[{...player,stats:['—',0,0,'—','0.0%']}]},model,1);
  const b=await summary({...data,players:[{...player,id:2,stats:[0,0,'—','0.0','—']}]},model,2);
  assert.deepEqual(historyDifference([a,b]),['—','0','—','—','—','0']);
  assert.deepEqual(historyDifference([b,a]),['—','0','—','—','—','0']);
});

test('a refreshed history keeps manual order and drops deleted or replaced picks',async()=>{
  const a=await summary(data,model,1),b=await summary(data,model,2);
  const next=await summary(data,model,1);
  const rows=structuredClone([b,a]);
  const pair=retainSelection([a,b],rows);
  assert.equal(pair[0],rows[1]);
  assert.equal(pair[1],rows[0]);
  const removed=change(rows,null,a);
  assert.deepEqual(retainSelection(pair,removed),[b]);
  assert.deepEqual(retainSelection(pair,change(removed,next)),[b]);
  assert.deepEqual(retainSelection([],rows),[]);
});

test('portable names use only known maps and the selected moment, side and copy type',()=>{
  const r={Start:1,Live:65,End:5000};
  const mark={number:8,slot:3,side:3,tick:65+18*64+8};
  const label=(map,round=r,current=mark)=>replayLabel(map,round,64,current);
  assert.equal(label('de_mirage').name,'Aqviro-mirage-R8-P3-CT-00m18.125s-bookmark.aqreplay');
  assert.equal(label('de_ancient',r,{...mark,stats:[1]}).name,'Aqviro-ancient-R8-P3-CT-00m18.125s-snapshot.aqreplay');
  for(const map of ['de_mirage/../../private','C:\\private','de_mirage\nprivate','—',null]){
    const copy=label(map,{...r,Live:0},{...mark,side:2});
    assert.equal(copy.name,'Aqviro-unknown-R8-P3-T-record-00m19.125s-bookmark.aqreplay');
    assert.match(copy.title,/Неизвестная карта .* от начала записи 0:19,125/);
  }
});
