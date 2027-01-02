import test from 'node:test';
import assert from 'node:assert/strict';
import {indexReport} from '../local-import/model.mjs';
import {postplants} from '../local-import/postplant.mjs';

function fixture(edit=()=>{}){
  const r={Number:1,Start:1,Live:20,End:400,Winner:3};
  const kills=[{tick:50,by:1,victim:6},{tick:150,by:7,victim:1}];
  const bombs=[{tick:100,eventType:'planted'},{tick:300,eventType:'defused'}];
  const frames=[];
  for(const t of [96,104,146,154])for(let id=1;id<=10;id++){
    const f=Buffer.alloc(20);
    f.writeUInt32LE(t);f[16]=id;f[17]=id<=5?2:3;
    f[18]=+(id!==6&&!(t>150&&id===1));
    frames.push(f);
  }
  const data={r,kills,bombs,frames,direct:true,ledger:[kills]};
  edit(data);
  const model=indexReport({Rounds:[r],Players:Array(10).fill({})},Uint8Array.from(Buffer.concat(frames)).buffer,null,null,bombs);
  return postplants({...model,rate:64,direct:data.direct},data.ledger,bombs);
}

test('only first parity change, outcome independent of advantage',()=>{
  const [c]=fixture();
  assert.deepEqual(c.initial,{ct:4,ts:5});
  assert.deepEqual([c.plant,c.event.tick,c.equal,c.end.tick],[100,150,4,300]);
  const win=fixture(({r,bombs})=>{r.Winner=2;bombs[1].eventType='exploded'});
  assert.equal(win[0].end.eventType,'exploded');
});

test('no claim on incomplete, ambiguous, stale or contradictory postplant',()=>{
  for(const edit of [
    d=>d.direct=false,d=>d.ledger=null,d=>d.r.Winner=0,d=>d.r.Live=0,
    d=>d.bombs[0].eventType='plant_begin',d=>d.bombs[0].tick=10,
    d=>d.bombs.splice(1,0,{tick:120,eventType:'planted'}),
    d=>d.bombs.pop(),d=>d.bombs[1].eventType='exploded',d=>d.bombs[1].tick=140,
    d=>d.kills[1].tick=100,d=>d.kills[1].by=6,d=>d.kills.shift(),
    d=>d.kills.push({tick:150,by:2,victim:8}),
    d=>d.frames.pop(),d=>d.frames[4][17]=3,d=>d.frames[30][18]=1,
    d=>d.frames[11][18]=0,d=>d.frames[10].writeUInt32LE(105)
  ])assert.deepEqual(fixture(edit),[],String(edit));
});
