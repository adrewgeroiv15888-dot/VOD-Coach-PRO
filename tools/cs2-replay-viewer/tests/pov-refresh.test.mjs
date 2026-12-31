import test from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { buildSync } from 'esbuild';

// Exercise the desktop rig and Three scene graph without a GPU or original assets.
const bundle = buildSync({
  stdin: {
    resolveDir: fileURLToPath(new URL('.', import.meta.url)),
    contents: `export { ViewModel } from '../src/lib/renderer/viewmodel.ts';
      export { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';`
  },
  bundle: true, write: false, format: 'esm'
});
const { ViewModel, GLTFLoader } = await import('data:text/javascript;base64,' +
  Buffer.from(bundle.outputFiles[0].contents).toString('base64'));

test('a refreshed kit replaces the parked POV after death or exiting first person', async t => {
  globalThis.document = {createElement: () => ({style:{}, remove(){}}), body:{append(){}}, getElementById:()=>null};
  t.after(() => { delete globalThis.document; });
  t.mock.method(GLTFLoader.prototype, 'loadAsync', function(url) {
    const name = url.endsWith('/arms.glb') ? 'wpn' : 'weapon';
    return this.parseAsync(JSON.stringify({asset:{version:'2.0'}, scenes:[{nodes:[0]}], nodes:[{name}]}), '');
  });
  const requests = [], disposed = [];
  const pov = new ViewModel(() => {}, node => disposed.push(node));
  t.after(() => pov.dispose());
  const clip = {duration:1, frames:[[0,0,0,0,0,0,1]]};
  let ready = false;
  pov.request = async weapon => {
    requests.push(weapon);
    return {base:ready?'/new/':'/old/', model:'pist_usp_silencer', names:['wpn'],
      clips:ready?{idle:clip,draw:clip}:{idle:clip}, missing:ready?[]:['draw']};
  };
  const draws = [];
  const renderer = {clearDepth(){}, render(scene) {
    const socket = scene.getObjectByName('wpn');
    assert.ok(socket.getObjectByName('weapon'));
    draws.push(pov.drawnClip);
  }};
  async function show(weapon) {
    pov.update(weapon, 10, Infinity, 0);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(pov.pending, 0);
    pov.draw(renderer, 16/9);
  }
  await show('USP-S');
  await show('');
  pov.retry('Glock-18');
  await show('USP-S');
  assert.deepEqual(requests, ['USP-S']);
  await show('');
  ready = true;
  pov.retry('USP-S');
  assert.deepEqual(requests, ['USP-S']); // No background fetch while inactive.
  await show('USP-S');
  assert.deepEqual(draws, ['idle','idle','draw']);
  assert.deepEqual(requests, ['USP-S','USP-S']);
  assert.equal(disposed.length, 1);
  pov.retry('USP-S');
  await show('USP-S');
  assert.deepEqual(requests, ['USP-S','USP-S','USP-S']);
  assert.equal(disposed.length, 2);
});
