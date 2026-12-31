import test from 'node:test';
import assert from 'node:assert/strict';
import { actionAge, quickWeaponLabel } from '../src/lib/renderer/pov-time.ts';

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

test('a weapon switch, gap or team change cannot start a reload', () => {
  const reloading = {...frames[3], tick:8};
  assert.equal(actionAge([frames[0], reloading], 9, 64, 0), Infinity);
  assert.equal(actionAge([frames[1], {...reloading,tick:25}], 25, 64, 0), Infinity);
  assert.equal(actionAge([{...frames[1],team:2}, {...reloading,team:3,tick:10}], 11, 64, 0), Infinity);
});

test('missing eye channel on one side preserves the measured endpoint', async () => {
  const {eyeAt} = await import('../src/lib/renderer/pov-time.ts');
  const a = {hasEyePosition:true,eyeX:2,eyeY:4,eyeZ:52};
  const b = {x:4,y:6,z:0,isDucking:true};
  assert.deepEqual(eyeAt(a,b,0),[2,4,52]);
  assert.deepEqual(eyeAt(a,b,.5),[3,5,49]);
  assert.deepEqual(eyeAt(b,a,1),[2,4,52]);
});

test('active quick POV distinguishes reader M4 labels and hides arbitrary names',()=>{
  assert.deepEqual(['AK-47','M4A1','M4A1-S','M4A4','AWP','Desert Eagle','M4A1 private','P250']
    .map(quickWeaponLabel),['AK-47','M4A1-S','M4A1-S','M4A4','AWP','Deagle','','']);
});

test('portable pistol labels reveal only canonical names',()=>{
  assert.deepEqual(['Glock-18','USP-S','usp_silencer','Glock-18 user'].map(quickWeaponLabel),
    ['Glock-18','USP-S','USP-S','']);
});
