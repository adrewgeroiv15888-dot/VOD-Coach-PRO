import assert from 'node:assert/strict';
import test from 'node:test';
import { movementClip, clipKey, figureCycles, figurePose, ankleDistance } from '../src/lib/renderer/locomotion.ts';
import { ReplayClock } from '../src/lib/replay/clock.ts';
import { frameAt, hudFrameAt, latestFrameIndex } from '../src/lib/replay/index.ts';

test('movement is relative to Source view yaw, including strafe and reverse', () => {
  for (const yaw of [-360, -179, 0, 90, 270, 359]) {
    for (const [i, dir] of ['n','ne','e','se','s','sw','w','nw'].entries()) {
      const angle = (yaw - 45*i) * Math.PI / 180;
      for (const [gait, speed] of [['crouch',70],['walk',110],['run',230]]) {
        const d = speed / 16;
        assert.equal(movementClip(d*Math.cos(angle), d*Math.sin(angle), 1/16, yaw, gait==='crouch'), gait+'_'+dir+'_rifle');
      }
    }
  }
  assert.equal(clipKey('world\\rifle\\CROUCH_W_RIFLE'), 'crouch_w_rifle');
  assert.equal(movementClip(0,0,1,180,true), 'idle_crouch_rifle');
  assert.equal(movementClip(0,0,1,0,false), 'idle_rifle');
});

test('seek cannot interpolate into a corpse, respawn, teleport or side change', () => {
  const a = {tick:100, x:1, y:2, z:3, team:2, isAlive:true};
  const b = {...a,tick:104,x:11};
  assert.deepEqual(frameAt([a,b],102), [a,b,0.5]);
  for (const other of [{...b,isAlive:false}, {...b,team:3}, {...b,x:900}, {...b,tick:133}]) {
    assert.deepEqual(frameAt([a,other],102), [a,a,0]);
    assert.equal(frameAt([a,other],other.tick)[0],other);
  }
  assert.equal(frameAt([a,b],102,64,101),null);
  assert.deepEqual(frameAt([a,b],102,64,90,103),[a,a,0]);
  assert.equal(frameAt([a,b],99),null);
});

test('HUD and model expire together after 3s and never borrow a future sample', () => {
  const a={tick:100,isAlive:true}, b={tick:900,isAlive:true};
  for (const rate of [32,64,128]) {
    const end=100+rate*3;
    assert.equal(hudFrameAt([a,b],end,0,950,rate),a);
    for (const tick of [end+1,899]) {
      assert.equal(frameAt([a,b],tick,rate),null);
      assert.equal(hudFrameAt([a,b],tick,0,950,rate),null);
    }
  }
});

test('tactical cycle length follows horizontal gait and replay time, not display frame count',()=>{
  for (const [speed,duck,period] of [[110,false,1],[230,false,0.7333],[70,true,0.8]]) {
    const frames=Array.from({length:33},(_,i)=>Object.freeze({
      tick:i*4,x:speed*i/16,y:0,z:0,isDucking:duck,isAlive:true,onGround:true,team:2
    }));
    const cycles=figureCycles(frames,64);
    assert.ok(Math.abs(cycles[16]-1/period)<1e-6);
    const pose=tick=>figurePose(cycles,latestFrameIndex(frames,tick),tick%4/4,speed,duck);
    const first=pose(7);
    for(let i=0;i<128;i++){
      const {leg,leftHip,rightHip}=pose(i);
      const soles=[leftHip,rightHip].map(y=>33+y-ankleDistance*Math.cos(leg)-3);
      assert.ok(Math.abs(Math.min(...soles))<1e-6);
    }
    assert.deepEqual(pose(7),first);
    const clock=new ReplayClock();
    for(const playback of [0.5,1,2]){
      clock.reset(0);
      const tick=clock.advance(1000*7/64/playback,0,64,playback,128);
      assert.deepEqual(pose(tick),first);
      assert.deepEqual(pose(clock.advance(0,tick,64,playback,128)),first);
    }
    assert.notEqual(first.swing,0);
  }
});

test('tactical cycles stop for vertical motion, air, death and holds and keep phase across gait changes',()=>{
  const frame=(tick,x,fields={})=>({tick,x,y:0,z:0,isAlive:true,onGround:true,team:2,...fields});
  const frames=[frame(0,0),frame(4,7),frame(8,21),frame(12,21,{z:19,onGround:false}),
    frame(16,34),frame(20,41,{isAlive:false}),frame(24,43),frame(48,44)];
  const cycles=figureCycles(frames,64);
  assert.ok(Math.abs(cycles[2]-(1+1/0.7333)/16)<1e-6);
  assert.equal(cycles[2],cycles[3]);
  assert.equal(cycles[3],cycles[4]);
  for(const i of [2,3,4,5,6,7])assert.equal(figurePose(cycles,i,.5,210,false).swing,0);
  assert.equal(figurePose(cycles,1,.5,0,false).swing,0);
});
