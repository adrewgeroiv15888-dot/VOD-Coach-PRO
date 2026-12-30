import test from 'node:test';
import assert from 'node:assert/strict';
import {indexFrames, frameAt, radarFrameAt} from '../src/lib/replay/index.ts';
import {ReplayClock} from '../src/lib/replay/clock.ts';
import {deathDisplayFrames,localKillFeed} from '../frontend/src/death-timing.ts';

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
