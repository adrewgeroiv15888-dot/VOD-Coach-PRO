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

function fixture(t) {
  globalThis.document = {createElement: () => ({style:{}, remove(){}}), body:{append(){}}, getElementById:()=>null};
  t.after(() => { delete globalThis.document; });
  const disposed=[], loads=[], requests=[];
  const pov=new ViewModel(()=>{},root=>disposed.push(root));
  const oldArms=Promise.withResolvers();
  t.mock.method(GLTFLoader.prototype,'loadAsync',async function(url) {
    loads.push(url);
    if(url==='/old/arms.glb')await oldArms.promise;
    const name=url.endsWith('/arms.glb')?'wpn':'weapon';
    return this.parseAsync(JSON.stringify({asset:{version:'2.0'},scenes:[{nodes:[0]}],nodes:[{name}]}),'');
  });
  const clip={duration:1,frames:[[0,0,0,0,0,0,1]]};
  const kit=base=>({base,model:'pist_glock18',names:['wpn'],clips:{idle:clip,draw:clip}});
  const retry=Promise.withResolvers();
  pov.request=async weapon=>{
    requests.push(weapon);
    if(requests.length===1)return kit('/old/');
    if(requests.length===4)return retry.promise;
    throw Error('not ready');
  };
  const update=weapon=>pov.update(weapon,10,Infinity,0);
  return {pov,disposed,loads,requests,oldArms,kit,retry,update};
}
const settle=()=>new Promise(resolve=>setImmediate(resolve));

test('late preparation retries current Glock once while an earlier Glock arm request is still pending',async t=>{
  const {pov,disposed,loads,requests,oldArms,kit,retry,update}=fixture(t);
  t.after(()=>pov.dispose());
  update('Glock-18');await settle();
  update('USP-S');await settle();
  update('Glock-18');await settle();
  assert.equal(pov.pending,1); // still counts for the performance guard
  assert.equal(pov.missingQuickRig(),true);
  assert.equal(pov.portableStatus(),'Glock-18 · нет модели');
  pov.retryMissing();pov.retryMissing();
  assert.equal(pov.pending,2);
  assert.equal(pov.missingQuickRig(),false);
  oldArms.resolve();await settle();
  assert.equal(pov.pending,1);
  assert.equal(disposed.length,1);
  assert.equal(pov.portableStatus(),'Glock-18 · загрузка');
  pov.retryMissing();
  assert.deepEqual(requests,['Glock-18','USP-S','Glock-18','Glock-18']);
  retry.resolve(kit('/new/'));await settle();
  assert.deepEqual(loads,['/old/arms.glb','/new/arms.glb','/new/pist_glock18.glb']);
  assert.equal(pov.pending,0);
  assert.match(pov.coverage(),/^загружена/);
});

test('a failed refresh never loops on playback, stale completion, death or exit',async t=>{
  const {pov,oldArms,requests,retry,update}=fixture(t);
  t.after(()=>pov.dispose());
  update('Glock-18');await settle();
  update('USP-S');await settle();
  update('Glock-18');await settle();
  pov.retryMissing();
  assert.equal(requests.length,4);
  retry.reject(Error('still missing'));await settle();
  assert.equal(pov.missingQuickRig(),true);
  for(let i=0;i<10;i++)update('Glock-18');
  update('');pov.retryMissing();
  oldArms.resolve();await settle();
  assert.equal(requests.length,4);
  assert.equal(pov.portableStatus(),'не активен');
  assert.equal(pov.pending,0);
});

test('reset or disposal invalidates a late arm load and the preparation callback',async t=>{
  const {pov,requests,loads,disposed,oldArms,update}=fixture(t);
  update('Glock-18');await settle();
  pov.resetReplay();pov.retryMissing();
  oldArms.resolve();await settle();
  assert.equal(disposed.length,1);
  assert.deepEqual(loads,['/old/arms.glb']);
  assert.deepEqual(requests,['Glock-18']);
  pov.request=async weapon=>{requests.push(weapon);throw Error('missing')};
  update('USP-S');await settle();
  pov.dispose();pov.retryMissing();await settle();
  assert.deepEqual(requests,['Glock-18','USP-S']);
  assert.equal(pov.pending,0);
});

test('hidden preparation waits for the same active POV, without a retry on every resume',async t=>{
  const {pov,oldArms,requests,retry,update}=fixture(t);
  t.after(()=>pov.dispose());
  update('Glock-18');await settle();
  update('USP-S');await settle();
  pov.setVisible(false);
  pov.retryMissing();
  assert.equal(requests.length,2);
  update(''); // POV ended before resume.
  pov.setVisible(true);
  assert.equal(requests.length,2);
  update('Glock-18');await settle();
  pov.setVisible(false);
  pov.retryMissing();
  assert.equal(requests.length,3);
  oldArms.resolve();await settle();
  assert.equal(requests.length,3);
  pov.setVisible(true);
  assert.equal(requests.length,4);
  retry.reject(Error('not ready'));await settle();
  pov.setVisible(false);pov.setVisible(true);
  assert.equal(requests.length,4);
  assert.equal(pov.missingQuickRig(),true);
});

test('a superseded gun cannot bind to a newer socket, and missing wpn never yields a substitute',async t=>{
  const {pov,kit,disposed}=fixture(t);
  const ready=Promise.withResolvers(), gun=Promise.withResolvers();
  t.after(()=>pov.dispose());
  // Release the old GLB only after the next generation has checked its own arms.
  GLTFLoader.prototype.loadAsync.mock.mockImplementation(async function(url) {
    const arms=url.endsWith('/arms.glb');
    if(url==='/old/pist_glock18.glb'){ready.resolve();await gun.promise}
    const name=arms?(url.startsWith('/bad/')?'wrong':'wpn'):'weapon';
    return this.parseAsync(JSON.stringify({asset:{version:'2.0'},scenes:[{nodes:[0]}],nodes:[{name}]}),'');
  });
  pov.request=async weapon=>weapon==='Glock-18'?kit('/old/'):{...kit('/bad/'),model:'pist_usp_silencer'};
  pov.update('Glock-18',1,Infinity);
  await ready.promise;
  pov.update('USP-S',1,Infinity);await settle();
  assert.equal(pov.missingQuickRig(),true);
  gun.resolve();await settle();
  assert.equal(pov.pending,0);
  assert.equal(pov.portableStatus(),'USP-S · нет модели');
  assert.equal(new Set(disposed).size,2);
  pov.draw({clearDepth:assert.fail,render:assert.fail},16/9);
});
