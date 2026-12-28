import assert from 'node:assert/strict';
import test from 'node:test';
import { roundEntryTick } from '../src/lib/replay/rounds.ts';

test('Nuke opening tick precedes the first player samples', () => {
  const round = {startTick: 4546, endTick: 9000};
  const frame = (tick, team, isAlive = true) => ({tick, team, isAlive});
  const t = [frame(4545, 3), frame(4548, 2)];
  const entry = ct => roundEntryTick(round, [t, ct], 64);
  assert.equal(entry([frame(4548, 3)]), 4548);
  assert.equal(entry([frame(4546, 3, false), frame(4550, 3)]), 4550);
  assert.equal(entry([]), 4546);
  assert.equal(entry([frame(4563, 3)]), 4546);
  assert.equal(roundEntryTick({...round, endTick: 4547}, [t, [frame(4548, 3)]], 64), 4546);
});

import { hudFrameAt } from '../src/lib/replay/index.ts';

test('disconnected Nuke player expires and can be restored by seeking', () => {
  const frames = [{ tick: 4916, isAlive: true }];
  assert.equal(hudFrameAt(frames, 5900, 4546, 8500), null);
  assert.equal(hudFrameAt(frames, 4916, 4546, 8500), frames[0]);
  assert.equal(hudFrameAt(frames, 4915, 4546, 8500), null);
  assert.equal(hudFrameAt(frames, 4920, 4919, 8500), null);
});

test('automatic round crossing permits reverse seek without reselecting a round', async () => {
  const {seekSpan} = await import('../src/lib/replay/rounds.ts');
  const a = {startTick:160000,endTick:164000}, b = {startTick:164303,endTick:171000};
  const first = seekSpan(null,a,163855);
  const gap = seekSpan(first,a,164020);
  const next = seekSpan(gap,b,168090);
  assert.deepEqual(next,{start:160000,end:171000});
  assert.equal(Math.max(next.start,163978),163978);
  assert.deepEqual(seekSpan(next,a,163855),next);
  assert.equal(seekSpan(null,b,168090).start,164303);
});
