import test from 'node:test';
import assert from 'node:assert/strict';
import {FrameProfile, renderRatio} from '../src/lib/renderer/profile.ts';

test('render resolution changes independently of CSS geometry and keeps original high preset', () => {
  assert.deepEqual([1,1.5,3].map(d=>renderRatio('high',d)),[1,1.5,2]);
  assert.equal(renderRatio('balanced',2),1);
  assert.equal(renderRatio('compact',1),.65);
  assert.equal(renderRatio('compact',.5),.5);
});

test('frame percentiles omit pauses, reset on quality change and bound sample storage', () => {
  const p = new FrameProfile();
  for(const t of [0,10,30,60]) p.record(t,true);
  p.record(65,false);
  p.record(8000,true);
  assert.deepEqual(p.summary(),{n:3,p50:20,p95:30});
  for(let i=1;i<=130;i++) p.record(8000+i*10,true);
  assert.deepEqual(p.summary(),{n:120,p50:10,p95:10});
  p.reset();
  assert.equal(p.summary(),null);
});
