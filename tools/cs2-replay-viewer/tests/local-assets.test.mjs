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

import {stepIndex,crossing} from '../local-import/steps.mjs';
test('steps use local slot and open-left playback interval, never motion',()=>{
  const index=stepIndex([[20,2],[16,1],[16,1],[10,1]],2);
  assert.deepEqual(index.get(1),[10,16]);
  assert.equal(crossing(index.get(1),9,10),10);
  assert.equal(crossing(index.get(1),10,15),undefined);
  assert.equal(crossing(index.get(1),10,20),16);
  assert.equal(crossing(index.get(2),15,20),20);
  for(const rows of [null,[[10,0]],[[10,3]],[[10.5,1]],Array(8193).fill([10,1])])
    assert.equal(stepIndex(rows,2).size,0);
});
test('reject arbitrary audio even with matching digest',async()=>{
  await assert.rejects(validated({role:'step_pcm_v1',sha:await digest(bytes),blob:new Blob([bytes])}));
});
