import test from 'node:test';
import assert from 'node:assert/strict';
import {indexFrames, frameAt, radarFrameAt} from '../src/lib/replay/index.ts';
import {ReplayClock} from '../src/lib/replay/clock.ts';
import {deathDisplayFrames,localKillFeed,roundDeaths,deathPoint,deathTime,elapsedRoundTime,visibleDeath} from '../frontend/src/death-timing.ts';

const player=(tick,isAlive=true,team=3)=>({steamId:7n,tick,isAlive,team,x:tick,y:0,z:0,health:85});
const samples=[player(96),player(100),{...player(104,false),x:900,health:0},player(140)];
const round={startTick:80,endTick:130};
const kill=(tick,victimSteamId=7n)=>({tick,victimSteamId});
function display(kills,frames=samples,rounds=[round]){
  const replay={frames,kills,rounds,header:{tickRate:64}};
  const raw=indexFrames(replay);
  const result=deathDisplayFrames(replay,raw);
  assert.deepEqual(raw.get(7n),frames);
  return result.get(7n);
}
test('victim switches on the kill tick, including a tie with the last live sample',()=>{
  for(const tick of [100,101,102,103]){
    const list=display([kill(tick),kill(tick,8n)]);
    const clock=new ReplayClock();
    for(const t of [tick-1,tick,clock.advance(1900,tick,64,.5,130),104,140,tick-1,tick]){
      const expected=t<tick||t===140;
      assert.equal(frameAt(list,t)[0].isAlive,expected);
      if(t<=130)assert.equal(radarFrameAt(list,t,80,130).isAlive,expected);
    }
    assert.equal(frameAt(list,tick)[0].x,100);
    assert.equal(frameAt(list,tick)[0].health,85);
    assert.equal(frameAt(list,104)[0],samples[2]);
  }
});
test('ambiguous or unsupported transitions keep the sampled fallback',()=>{
  for(const events of [[],[kill(101,8n)],[kill(99)],[kill(105)],[kill(101),kill(102)],[kill(104)]])
    assert.deepEqual(display(events),samples);
  for(const pair of [[player(100),player(104)],[player(100),player(104,false,2)],
    [player(80),player(104,false)],[player(100),player(100),player(104,false)]])
    assert.deepEqual(display([kill(101)],pair),pair);
  assert.deepEqual(display([kill(101)],samples,[{startTick:80,endTick:101},{startTick:102,endTick:130}]),samples);
});

test('two victims on one tick remain distinct and playback can pause and rewind',()=>{
  const second=samples.map(f=>({...f,steamId:8n,team:2}));
  const replay={frames:[...samples,...second],kills:[kill(102,8n),kill(102)],rounds:[round],header:{tickRate:64}};
  const raw=indexFrames(replay);
  const original=structuredClone(raw);
  const shown=deathDisplayFrames(replay,raw);
  const clock=new ReplayClock();
  clock.reset(0);
  const atKill=clock.advance(62.5,100,64,0.5,130);
  assert.equal(atKill,102);
  clock.reset();
  for(const id of [7n,8n]){
    const frames=shown.get(id);
    assert.equal(frameAt(frames,clock.advance(5000,atKill,64,1,130))[0].isAlive,false);
    assert.equal(frameAt(frames,101)[0].isAlive,true);
    assert.equal(frameAt(frames,102)[0].isAlive,false);
    assert.equal(frameAt(raw.get(id),102)[0].isAlive,true);
  }
  assert.deepEqual(raw,original);
});

test('local HUD bypasses throttling on death, expiry and rewind, preserving same-tick order',()=>{
  const kills=[kill(98),kill(100,8n),kill(100),kill(130)];
  const at=(tick,previous)=>localKillFeed(kills,99,tick,64,previous);
  const before=at(99);
  assert.deepEqual(before,[]);
  const hit=at(100,before);
  assert.deepEqual(hit,[kills[1],kills[2]]);
  assert.equal(at(101,hit),hit);
  const last=at(483);
  assert.deepEqual(last,[kills[3],...hit]);
  assert.deepEqual(at(484,last),[kills[3]]);
  assert.deepEqual(at(99,last),[]);
  assert.deepEqual(at(100,last),hit);
  assert.deepEqual(localKillFeed([1,2,3,4,5,6].map(t=>kill(t)),1,6,128).map(k=>k.tick),[6,5,4,3,2]);
});

test('death links require a unique round, victim and event, independent of pose or rig',()=>{
  const a=kill(102),b=kill(102,8n);
  const index=(kills,rounds=[round],ids=[7n,8n])=>roundDeaths({kills,rounds,players:ids.map(steamId=>({steamId}))});
  assert.equal(index([]).size,0);
  assert.equal(index([a],[round,{startTick:100,endTick:180}]).size,0);
  assert.equal(index([a],[round],[7n,7n]).size,0);
  assert.equal(index([kill(102,99n),kill(102,0n),kill(134)]).size,0);
  assert.equal(index([a,{...a,killerSteamId:8n}]).get(80).get(7n),null);
  assert.equal(index([a,b]).get(80).get(8n),b);
  assert.equal(index([a,b]).get(80).get(7n),a);
  assert.equal(visibleDeath(a,101,round,null),null);
  assert.equal(visibleDeath(a,102,round,null),a);
  assert.equal(visibleDeath(a,102,round,player(100)),null);
  assert.equal(visibleDeath(a,105,round,player(104,false)),a);
  assert.equal(visibleDeath(b,105,round,player(104,false)),null);
  assert.equal(visibleDeath(a,106,round,player(106)),null);
  assert.equal(visibleDeath(a,131,round,null),null);
  assert.equal(visibleDeath(a,150,{startTick:140,endTick:180},null),null);
});

test('death marker uses event XY only and time uses known live origin',()=>{
  const t={pos_x:-512,pos_y:512,scale:1},k={...kill(120),victimX:256,victimY:128};
  assert.deepEqual(deathPoint(k,t),{u:.75,v:.375});
  for(const [victimX,victimY] of [[0,0],[NaN,5],[5,Infinity],[550,1]])
    assert.equal(deathPoint({victimX,victimY},t),null);
  assert.equal(deathPoint(k,{...t,scale:0}),null);
  assert.equal(deathTime(k,{...round,freezetimeEndTick:88},16),'0:02');
  for(const freezetimeEndTick of [0,80,124])assert.equal(deathTime(k,{...round,freezetimeEndTick},16),'—');
});

test('revisiting a death cannot start a cue at the destination or replay a missed sound',async()=>{
  const {eventCues,resetSoundCursor,startCueBatch}=await import('../src/lib/replay/effects.ts');
  const record={kills:[kill(102)],bombs:[],nades:[],noises:[]};
  assert.deepEqual(eventCues(record),[]);
  const cues=eventCues({...record,noises:[100,102,104].map(tick=>({tick,noiseType:'shooting',steamId:8n}))});
  for(const origin of [90,120]){
    assert.ok(resetSoundCursor(false,false,origin,102,64));
    const played=[];
    for(const end of [102,104])startCueBatch(cues,102,end,k=>{played.push(k.tick);return true});
    assert.deepEqual(played,[104]);
  }
});

test('viewer cursor needs a known live start and stays inside this round',()=>{
  const r={...round,freezetimeEndTick:88};
  assert.equal(elapsedRoundTime(119.9,r,16),'0:01');
  assert.equal(elapsedRoundTime(120,r,16),'0:02');
  for(const tick of [NaN,87,131])assert.equal(elapsedRoundTime(tick,r,16),'—');
  for(const rate of [0,NaN,Infinity])assert.equal(elapsedRoundTime(120,r,rate),'—');
  for(const freezetimeEndTick of [0,80,130,undefined])assert.equal(elapsedRoundTime(120,{...r,freezetimeEndTick},16),'—');
});
