import test from 'node:test';
import assert from 'node:assert/strict';
import {plan,validated} from '../local-import/assets.mjs';
import {digest} from '../share/windows.mjs';
const map='de_mirage',bytes=new Uint8Array(48);
const pack=parts=>new Blob([JSON.stringify([1,map,parts]).padEnd(4096),...parts.map(()=>bytes)]);
test('one map and optional agent roles are unique, map-bound and size-bound',async()=>{
  const entry=['map',48,'0'.repeat(64)],ct=['ct',...entry.slice(1)];
  assert.deepEqual((await plan(pack([entry,ct]),map)).map(p=>p.role),['map','ct']);
  await assert.rejects(plan(pack([entry]),'de_nuke'));
  for(const parts of [[ct],[entry,ct,ct],[entry,['url',...ct.slice(1)]],[['map',49,entry[2]]]])
    await assert.rejects(plan(pack(parts),map));
  await assert.rejects(plan({size:385*1048576,slice(){assert.fail()}},map),/карту/);
});
test('checksum and binary validation are independent',async()=>{
  for(const sha of ['0'.repeat(64),await digest(bytes)]){
    const [item]=await plan(pack([['map',48,sha]]),map);
    await assert.rejects(validated(item),/целостность/);
  }
});

import {localGear} from '../local-import/local-gear.mjs';
test('observed local weapon follows tick and slot despite per-tick Go order, never guesses',()=>{
  const make=rows=>{
    const b=new DataView(new ArrayBuffer(rows.length*20));
    rows.forEach(([tick,id],i)=>{b.setUint32(20*i,tick,true);b.setUint8(20*i+16,id)});
    return b.buffer;
  };
  const raw=make([[8,2],[8,1],[9,1]]),tags=Uint8Array.of(1,2,0);
  assert.deepEqual([...localGear(raw,Uint8Array.of(3,4,0),make([[8,1],[8,2],[9,1]]))],[4,3,0]);
  assert.equal(localGear(raw,Uint8Array.of(3,5,0),raw),undefined);
  assert.deepEqual([...localGear(raw,tags,make([[8,1],[8,2],[9,1]]))],[2,1,0]);
  for(const rows of [[[8,1],[8,1],[9,1]],[[8,1],[8,2],[10,1]],[[8,1]]])
    assert.equal(localGear(raw,tags,make(rows)),undefined);
  assert.equal(localGear(raw,undefined,raw),undefined);
});
test('partial POV and incompatible idle pose are rejected',async()=>{
  const bad=new Blob(['[["root"],[1,2]]']);
  await assert.rejects(validated({role:'snip_awp_idle',blob:bad,sha:await digest(new Uint8Array(await bad.arrayBuffer()))}));
  const row=role=>[role,48,'0'.repeat(64)];
  await assert.rejects(plan(pack([row('map'),row('snip_awp')]),map));
});

test('four complete POV roles coexist, reject missing parts, aliases and role-swapped poses',async()=>{
  const row=role=>[role,48,'0'.repeat(64)];
  const triplet=name=>[name,name+'_arms',name+'_idle'].map(row);
  const all=['snip_awp','pist_deagle','pist_glock18','pist_usp_silencer'].flatMap(triplet);
  assert.equal((await plan(pack([row('map'),row('ct'),row('t'),...all]),map)).length,15);
  for(const parts of [all.slice(0,-1),all.slice(1),triplet('pist_usp'),triplet('glock')])
    await assert.rejects(plan(pack([row('map'),...parts]),map));
  const validate=async(role,model)=>{
    const blob=new Blob([JSON.stringify([['wpn'],[40,0,0,0,0,0,1],model])]);
    return validated({role,blob,sha:await digest(new Uint8Array(await blob.arrayBuffer()))});
  };
  await validate('pist_glock18_idle','pist_glock18');
  await assert.rejects(validate('pist_glock18_idle','pist_usp_silencer'));
});

import {stepIndex,listenerSteps,crossing} from '../local-import/steps.mjs';
function encode(rows){
  const b=Buffer.alloc(rows.length*17);
  rows.forEach(([t,id,x,y,z],i)=>{
    b.writeUInt32LE(t,17*i);b[17*i+4]=id;
    [x,y,z].forEach((v,j)=>b.writeFloatLE(v,17*i+5+4*j));
  });
  return b.toString('base64');
}
test('only exact, unambiguous event positions from direct import',()=>{
  const e=[10,2,-1,2,3];
  for(const raw of [null,[[10,2]],'!',encode([e,e]),encode([[10,3,1,2,3]]),
    encode([[10,1,0,0,0]]),encode([[10,1,NaN,1,2]]),encode(Array(8193).fill(e))])
    assert.deepEqual(stepIndex(raw,2),[]);
});
test('recorded POV, centred self, exact others, no dead or missing listener',()=>{
  const events=stepIndex(encode([[10,2,1,900,0],[11,2,1,900,0],[11,1,1,0,0],[12,2,1,-900,900]]),2);
  const rows=[1,2].map(()=>({side:2,at:()=>({alive:true})}));
  const mix=(f={},kills=[])=>listenerSteps(events,{Start:1,End:20},
    new Map([[1,[10,12].map(tick=>({tick,team:2,x:1,y:0,z:0,yaw:0,isAlive:true,...f}))]]),
    rows,kills,1,64);
  const a=mix();
  assert.deepEqual(a.map(e=>[e.tick,e.pan]),[[10,-1],[11,0],[12,1]]);
  assert.equal(a[0].attenuation,.5);
  assert.ok(a[2].attenuation<.5);
  assert.deepEqual(crossing(a,10,12),[a[1],a[2]]);
  assert.deepEqual(crossing(a,12,13),[]);
  assert.deepEqual(mix({yaw:undefined}).map(e=>e.tick),[11]);
  for(const bad of [{isAlive:false},{team:0},{x:NaN},{tick:0}])assert.deepEqual(mix(bad),[]);
  assert.deepEqual(mix({},[{tick:10,victim:1}]),[]);
  assert.deepEqual(mix({},[{tick:10,victim:2}]).map(e=>e.tick),[11]);
});
test('reject arbitrary audio even with matching digest',async()=>{
  await assert.rejects(validated({role:'step_pcm_v1',sha:await digest(bytes),blob:new Blob([bytes])}));
});

import {glockIndex,ownShots} from '../local-import/steps.mjs';
test('Glock audio uses only the confirmed live shooter, with no duplicate, pre-live or stale cue',()=>{
  const one=Buffer.from([11,0,0,0,1]),two=Buffer.from([12,0,0,0,2]);
  const decode=(...items)=>glockIndex(Buffer.concat(items).toString('base64'),2);
  for(const bad of [[one,one],[two,one],[two.slice(1)],[Buffer.from([1,0,0,0,3])]])
    assert.deepEqual(decode(...bad),[]);
  const events=decode(one,two),round={Start:2,Live:10,End:15};
  const select=(id,rd=round,kills=[],alive=true)=>ownShots(events,rd,[1,2].map(()=>({side:2,at:()=>({alive})})),kills,id);
  assert.deepEqual(select(1),[{tick:11,player:1,own:true,glock:true}]);
  assert.equal(select(2)[0].tick,12);
  assert.deepEqual(select(1,{...round,Live:11}),[]);
  assert.deepEqual(select(1,{...round,Live:0}),[]);
  assert.deepEqual(select(1,round,[{tick:11,victim:1}]),[]);
  assert.deepEqual(select(1,round,[],false),[]);
  assert.deepEqual(crossing(select(1),11,12),[]);
});

import {crc32} from 'node:zlib';
test('StepsV3 is lossless, bounded and rejects incomplete or ambiguous streams',()=>{
  const rows=[[65535,2,-0,1,2],[65535,1,1,-1,3],[65536,1,1,1,2],[131071,1,1,2,3]];
  const raw=encode(rows),v2=Buffer.from(raw,'base64'),v3=Buffer.alloc(66);
  v3.writeUInt16LE(4);
  rows.forEach(([t],i)=>{
    v3.writeUInt16LE(t-(rows[i-1]?.[0]??0),2+i*15);
    v2.copy(v3,4+i*15,4+i*17,17+i*17);
  });
  const seal=b=>{b.writeUInt32LE(crc32(b.subarray(0,-4)),b.length-4);return b.toString('base64')};
  const valid=seal(v3),decode=s=>stepIndex(undefined,2,s);
  assert.deepEqual(decode(valid),stepIndex(raw,2));
  assert.deepEqual(stepIndex(raw,2,valid),[]);
  for(const bad of [null,'',valid+'\n',valid.slice(4),Buffer.alloc(6+8193*15).toString('base64')])
    assert.deepEqual(decode(bad),[]);
  for(const change of [b=>b.writeUInt16LE(0,2),b=>b.writeUInt16LE(3),b=>b[4]=0,
    b=>b[4]=3,b=>b[4]=1,b=>b.writeFloatLE(NaN,5),b=>b.fill(0,5,17)]){
    const b=Buffer.from(v3);change(b);assert.deepEqual(decode(seal(b)),[]);
  }
  v3[21]^=1;
  assert.deepEqual(decode(v3.toString('base64')),[]);
});

import {glockAge} from '../local-import/local-gear.mjs';
test('Glock pose samples only the exact shooter and an uninterrupted live gear sequence',()=>{
  const list=[8,12,16,20].map(tick=>({tick,eye:[0,0,64],gear:3,isAlive:true,team:2,x:0,y:1,z:2}));
  const shot={player:1,tick:8,glock:true};
  const age=(tick,rows=list,shots=[shot])=>glockAge({shots,samples:new Map([[1,rows]]),
    tick,startTick:4,endTick:30,rate:64},1,.25);
  assert.deepEqual([7,8,14,20,24,8].map(t=>age(t)),[undefined,0,6/64,12/64,undefined,0]);
  assert.equal(age(16,list,[shot,{...shot,tick:16}]),0);
  for(const shots of [[],[{...shot,player:2}],[{...shot,tick:9}],[{...shot,tick:4}], [{...shot,glock:false}]])
    assert.equal(age(16,list,shots),undefined);
  for(const patch of [{isAlive:false},{team:3},{eye:null},{gear:4},{gear:0},{x:2000},{tick:8}])
    assert.equal(age(16,[list[0],{...list[1],...patch},list[2]]),undefined);
  assert.equal(age(16,[list[0],list[2]]),undefined);
  assert.equal(age(16,list.slice(1)),undefined);
});

test('optional single clip requires exact source and all three bound sections',async()=>{
  const role='glock_shoot1_v1',row=k=>[k,48,'0'.repeat(64)];
  await assert.rejects(plan(pack([row('map'),row(role)]),map));
  const source='animation/anims/viewmodel/pistol/pistol_glock18/shoot1_glock.vnmclip_c';
  const binding=['a','b','c'].map(s=>s.repeat(64)),frame=[0,0,0,0,0,0,1];
  const check=async(data)=>{
    const blob=new Blob([JSON.stringify(data)]);
    return validated({role,blob,binding,sha:await digest(new Uint8Array(await blob.arrayBuffer()))});
  };
  const valid=[source,binding,.2,[frame,frame]];
  assert.equal((await check(valid)).duration,.2);
  for(const bad of [[source+'x',...valid.slice(1)],[source,binding.slice().reverse(),...valid.slice(2)],
    [source,binding,3,valid[3]],[source,binding,0,valid[3]],[source,binding,.2,[frame,Array(7).fill(0)]],
    [source,binding,.2,Array(65).fill(frame)]])await assert.rejects(check(bad));
});

import {packSession} from '../local-import/pack-session.mjs';
test('only a consented File survives a direct same-map switch, never the decoded world',()=>{
  const s=packSession(),report={map,direct:true,verifiedRoster:true,pose:true,gear:new Set([1])};
  const file=new Blob(['local']),other=new Blob(['replacement']);
  s.remember(report,file,false);
  assert.equal(s.next(report),undefined);
  s.remember(report,file,true);
  assert.equal(s.next({...report,gear:new Set([3])}),file);
  s.remember(report,other,true);
  assert.equal(s.next(report),other);
  s.clear();
  assert.equal(s.next(report),undefined);
  for(const change of [{map:'de_ancient'},{direct:false},{verifiedRoster:false},{pose:false},{gear:null},{map:'de_unknown'},{map:'—'}]){
    s.remember(report,file,true);
    const next={...report,...change};
    assert.equal(s.next(next),undefined);
    assert.equal(s.next(report),undefined);
    if(change.map!=='de_ancient'){
      s.remember(next,file,true);
      assert.equal(s.next(next),undefined);
    }
  }
});
