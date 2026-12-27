import assert from 'node:assert/strict';
import test from 'node:test';
import { movementClip, clipKey } from '../src/lib/renderer/locomotion.ts';
import { frameAt, hudFrameAt } from '../src/lib/replay/index.ts';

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
