import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {checkSheet,displayRows,makeSheet,saveSheet,splitSheet} from '../local-import/summary.mjs';
import {splitReplay} from '../local-import/resume.mjs';
import {digest} from '../share/windows.mjs';

const fixture=fileURLToPath(new URL('../local-import/launch-fixture.mjs',import.meta.url));
const packed=new Blob([execFileSync(process.execPath,[fixture,'--sheet'])]);
const {sheet,replay}=await splitSheet(packed);
const source=await splitReplay(replay);
const {mark}=source;
const players=sheet[2].map(([id,,played,k,d,a,,contributed])=>({id,played,stats:[k,d,a],contributed}));
const meta={Players:players.map(({id})=>({Name:'private',ADR:id===3?50:null})),Rate:64};
const rounds=[1,2].map(Number=>({Number,Start:Number*128-127,Live:Number*128-111,End:Number*128,
  conflicts:new Set(),roster:new Map(players.map(p=>[p.id,p.id<=5?2:3]))}));
const model={rounds,score:'2 : 0',direct:true,verifiedRoster:true,confirmsAlive:()=>true};
const kills=[{tick:180,by:3,victim:7,assist:0}];

test('AQS1 wraps exact AQR1, no names or automatic export from reopened copies',async()=>{
  const build=m=>makeSheet(meta,m,{players},kills,source.blob);
  assert.deepEqual(build(model),sheet);
  assert.equal(build({...model,direct:false}),undefined);
  assert.equal(build({...model,verifiedRoster:false}),undefined);
  assert.equal(build({...model,confirmsAlive:()=>false}),undefined);
  assert.deepEqual(displayRows(sheet)[2].stats,[1,0,0,'50.0','100.0%']);
  const file=await saveSheet(source,mark,sheet);
  assert.deepEqual(await file.arrayBuffer(),await packed.arrayBuffer());
  assert.equal((await file.slice(0,4096).text()).includes('private'),false);
  assert.deepEqual(await file.slice(4096).arrayBuffer(),await replay.arrayBuffer());
  await assert.rejects(splitReplay(file));
  await assert.rejects(splitSheet(replay));
  await assert.rejects(splitSheet({size:67863873}),/summary/);
});

test('AQS1 rejects revision, unexpected data and checksum or bookmark changes',async()=>{
  const raw=await packed.slice(0,4032).text();
  for(const change of [s=>s.replace('AQS1','AQS2'),s=>s.replace('"11"','"<>"'),s=>s.replace('[2,0,','[2,1,').trimEnd()+'\n']){
    const bytes=new TextEncoder().encode(change(raw).padEnd(4032));
    await assert.rejects(splitSheet(new Blob([bytes,await digest(bytes),replay])));
  }
  await assert.rejects(splitSheet(new Blob(['x',packed.slice(1)])));
  await assert.rejects(splitSheet(new Blob([packed.slice(0,4096),'x',replay.slice(1)])));
});

test('AQS1 validates slots, participation, score, event counts and numeric bounds, never authenticates ADR',()=>{
  const check=s=>checkSheet(s,meta,model,kills,mark);
  for(const edit of [s=>s[0]++,s=>s[2].pop(),s=>s[2][1].push('private'),
    ...[[0,1],[1,'10'],[1,'xx'],[2,0],[3,2],[4,-1],[5,1],[6,1.5],[7,3]].map(([j,v])=>s=>s[2][2][j]=v)]){
    const bad=structuredClone(sheet);edit(bad);assert.throws(()=>check(bad));
  }
  const unverified=structuredClone(sheet);unverified[2][2][6]++;
  check(unverified);
  assert.equal(displayRows(unverified)[2].stats[3],'50.5');
  assert.equal(meta.Players[2].ADR,50);
});
