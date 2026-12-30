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
