import test from 'node:test';
import assert from 'node:assert/strict';
import { povAction, quickWeaponLabel } from '../src/lib/renderer/pov-time.ts';

function actionAge(samples, tick, rate, start) {
  return povAction(samples, tick, rate, start, Infinity, [], [])?.age ?? Infinity;
}

const frames = [0, 8, 16, 24, 32, 40, 100].map(tick => ({
  tick, steamId:7n, team:2, isAlive:true, weapon:tick < 8 ? 'Knife' : 'AK-47', isReloading:tick >= 24,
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

const item = (tick, extra={}) => ({
  steamId:7n, team:2, isAlive:true, weapon:'Glock-18', isReloading:false, tick, ...extra,
});
const loading = tick => item(tick, {isReloading:true});

test('only a corroborated reload starts between samples, including on reverse seek', () => {
  const f = [item(8), item(12), loading(16), loading(20), item(24)];
  for (const event of [12, 13, 14, 15, 16]) {
    const at = tick => povAction(f, tick, 64, 8, 24, [], [event]);
    for (const t of [event, 16, 19.5, event, 16])
      assert.deepEqual(at(t), {kind:'reload', age:(t-event)/64});
    assert.equal(at(event-.25), undefined);
    assert.equal(at(24), undefined);
  }
  for (const events of [[], [11], [17], [13,14], [13,13]]) {
    assert.equal(povAction(f, 15, 64, 8, 24, [], events), undefined);
    assert.deepEqual(povAction(f, 16, 64, 8, 24, [], events), {kind:'reload', age:0});
  }
  assert.deepEqual(povAction([item(0),loading(8)], 9, 128, 0, 16, [], [3]),
    {kind:'reload', age:6/128});
});

test('a reload event alone cannot bridge missing evidence or borrow a future item', () => {
  for (const next of [item(8), loading(12), ...[
    {isAlive:false}, {team:3}, {steamId:8n}, {weapon:''}, {weapon:'USP-S'}
  ].map(change=>({...loading(8),...change}))]) {
    assert.equal(povAction([item(4),next], 7, 64, 4, 20, [], [6]), undefined);
  }
  const f = [item(4), loading(8)];
  assert.equal(povAction(f, 7, 64, 4, 7, [], [6]), undefined);
  assert.equal(povAction(f, 8, 64, 8, 16, [], [6]), undefined);
  assert.equal(povAction([...f,item(8)], 7, 64, 4, 16, [], [6]), undefined);
  assert.equal(povAction([item(4),...f], 8, 64, 4, 16, [], [6]), undefined);
  assert.equal(povAction([item(4)], 22, 64, 0, 30, [21], []), undefined);
});

test('a recorded shot beats a lingering reload flag without restarting at the next sample', () => {
  const f = [item(0), loading(4), loading(8), item(12), item(16)];
  const at = tick => povAction(f, tick, 64, 0, 20, [10], [1]);
  assert.deepEqual(at(9), {kind:'reload', age:8/64});
  for (const t of [10, 10.75, 12, 16, 12, 10])
    assert.deepEqual(at(t), {kind:'shoot1', age:(t-10)/64});
  assert.deepEqual(at(9), {kind:'reload', age:8/64});
});

test('draw and fire do not cross reload completion, missing items, gaps or re-equips', () => {
  const knife = tick => item(tick, {weapon:'Knife'});
  const f = [knife(0), item(4), item(8), item(12), knife(16), item(20)];
  const at = tick => povAction(f, tick, 64, 0, 20, [6], []);
  assert.deepEqual(at(4), {kind:'draw', age:0});
  const action = at(12);
  assert.deepEqual(action, {kind:'shoot1', age:6/64});
  assert.deepEqual(at(20), {kind:'draw', age:0});
  assert.equal(povAction([item(0), item(4,{weapon:''}), item(8)], 8, 64, 0, 10, [1], []), undefined);
  assert.equal(povAction([item(0), item(20)], 20, 64, 0, 30, [1], []), undefined);
  assert.equal(povAction([knife(0),item(4),loading(8),item(12)], 12, 64, 0, 20, [5], [6]), undefined);
});
