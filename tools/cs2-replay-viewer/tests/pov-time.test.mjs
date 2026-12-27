import test from 'node:test';
import assert from 'node:assert/strict';
import { actionAge } from '../src/lib/renderer/pov-time.ts';

const frames = [0, 8, 16, 24, 32, 40, 100].map(tick => ({
  tick, isAlive:true, weapon:tick < 8 ? 'Knife' : 'AK-47', isReloading:tick >= 24,
}));

test('POV draw and reload use demo time after reverse seeks', () => {
  assert.equal(actionAge(frames, 34, 64, 0), 10/64);
  assert.equal(actionAge(frames, 20, 64, 0), 12/64);
  assert.equal(actionAge(frames, 24, 64, 0), 0);
});

test('POV never borrows a previous round, missing segment or death', () => {
  assert.equal(actionAge(frames, 34, 64, 24), Infinity);
  assert.equal(actionAge(frames, 100, 64, 0), Infinity);
  assert.equal(actionAge([{...frames[0],isAlive:false},frames[1]], 8, 64, 0), Infinity);
});

test('scope zoom follows the recorded level and resets outside scoped rifles', async () => {
  const { scopeZoom } = await import('../src/lib/renderer/pov-time.ts');
  assert.equal(scopeZoom('AWP', 0), 1);
  assert.ok(scopeZoom('AWP', 2) > scopeZoom('AWP', 1));
  assert.ok(scopeZoom('AWP', 1) > 2);
  assert.equal(scopeZoom('Knife', 1), 1);
});
