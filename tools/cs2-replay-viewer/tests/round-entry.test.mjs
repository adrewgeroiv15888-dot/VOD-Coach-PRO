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
