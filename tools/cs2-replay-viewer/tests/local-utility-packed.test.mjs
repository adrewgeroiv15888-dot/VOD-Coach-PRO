import test from 'node:test';
import assert from 'node:assert/strict';
import {gzipSync} from 'node:zlib';
import {unpackUtility} from '../local-import/utility.mjs';

const smoke={Tick:10,By:1,Kind:'smoke',XYZ:[0.00000125,-0.234567,1e6]};
const blind={Tick:10,By:2,Kind:'blind',Target:1,Seconds:0.12345679};
const hurt={Tick:20,By:1,Kind:'HE Grenade',Target:2,HP:99};
const events=[smoke,blind,hurt],encode=rows=>gzipSync(JSON.stringify(rows));
const report=b=>({Rounds:[{Start:10,End:20}],Players:[{},{}],
  Utility:{Totals:{},EventsGzipV1:b.toString('base64')}});
test('exact values, stable ties and legacy utility',async()=>{
  const meta=report(encode(events));
  await unpackUtility(meta);
  assert.deepEqual(meta.Utility,{Totals:{},Events:events});
  const original=meta.Utility;
  await unpackUtility(meta);
  assert.equal(original,meta.Utility);
  await unpackUtility({});
});
test('reject malformed utility atomically, including valid CRC over invalid data',async()=>{
  const b=encode(events),crc=Buffer.from(b),size=Buffer.from(b);
  crc[crc.length-8]^=1;
  size.writeUInt32LE(131073,size.length-4);
  const huge=gzipSync(' '.repeat(131073));huge.writeUInt32LE(42,huge.length-4);
  for(const payload of [b.subarray(1),b.subarray(0,-1),crc,size,huge,Buffer.concat([b,b]),
      gzipSync('[{"Tick":10,"Tick":10,"By":1,"Kind":"smoke"}]'),
      ...[[],[smoke,smoke],[hurt,blind],Array(4097).fill(smoke),
        ...[{...smoke,Tick:9},{...smoke,Tick:21},{...hurt,HP:101},{...hurt,By:0},
          {...hurt,Target:3},{...blind,Seconds:0},{...smoke,XYZ:[1e7,2,0]},
          {...blind,Name:'forbidden'},{...smoke,Kind:'wrong'}].map(e=>[e])].map(encode)]){
    const meta=report(payload);
    await assert.rejects(unpackUtility(meta));
    assert.equal(meta.Utility.Events,undefined);
  }
  const both=report(b);both.Utility.Events=[];
  await assert.rejects(unpackUtility(both));
});
