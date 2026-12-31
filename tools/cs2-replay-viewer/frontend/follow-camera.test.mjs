import assert from 'node:assert/strict';
import { createServer } from 'vite';
import { Matrix4, Quaternion, Color, Box3, PlaneGeometry, BoxGeometry, Mesh, PerspectiveCamera, Raycaster, Vector3 } from 'three';

const vite = await createServer({ server: { middlewareMode: true, hmr: false } });
try {
  const { ReplayScene } = await vite.ssrLoadModule('$lib/renderer/ReplayScene.ts');
  const { ViewModel } = await vite.ssrLoadModule('$lib/renderer/viewmodel.ts');
  // Exercise the real selection/cache transitions without loading private assets.
  const detached = [], loads = [];
  const rig = name => ({weapon:name, root:name, warning:'notice '+name});
  const vm = Object.assign(Object.create(ViewModel.prototype), {
    generation:0, pending:0, wanted:'A', rig:rig('A'), previous:rig('B'), message:{},
    scene:{add(){},remove(){}}, invalidate(){}, release(root){detached.push(root);},
    async load(weapon){loads.push(weapon);}, fetchRig(){}
  });
  const doc = globalThis.document;
  try {
    globalThis.document = {getElementById:()=>null};
    vm.setVisible(true); // Object.create skips the visible viewer's field initializers.
    for (const weapon of ['B','A','','B']) vm.update(weapon, 1, Infinity);
    assert.deepEqual(loads, []);
    assert.equal(vm.message.textContent, 'notice B');
    vm.update('C', 2, Infinity);
    assert.deepEqual(detached, ['A']);
    assert.equal(vm.rig, undefined);
    vm.update('B', 1, Infinity);
    assert.deepEqual(loads, ['C']);
    assert.equal(vm.rig.weapon, 'B');
    assert.equal(vm.previous, undefined);
    await new Promise(resolve=>setImmediate(resolve));
    vm.retryMissing();
    assert.deepEqual(loads,['C']);
    vm.update('X',3,Infinity);
    await new Promise(resolve=>setImmediate(resolve));
    vm.retryMissing();
    assert.deepEqual(loads,['C','X','X']);
  } finally { globalThis.document = doc; }
  // Exercise camera geometry without constructing a WebGL context.
  const scene = Object.assign(Object.create(ReplayScene.prototype), {
    camera: new PerspectiveCamera(), raycaster: new Raycaster(), raycastHits: [],
    cameraFragments: [], mapColliders: [], colliderGrid: new Map(), globalColliders: [],
    raycastCandidates: [], raycastCandidateSet: new Set(), visitedRayCells: new Set()
  });
  const layers = [];
  const overlay = {visible:true};
  const composite = Object.assign(Object.create(ReplayScene.prototype), {
    camera: new PerspectiveCamera(), firstPersonFlashOverlay: overlay,
    renderer:{autoClear:true, render(obj) {
      if (obj === overlay) assert.ok(overlay.visible && !this.autoClear);
      else assert.equal(overlay.visible,false);
      layers.push(obj === overlay ? 'flash' : 'map');
    }},
    viewModel:{draw(){layers.push('arms')}}
  });
  composite.renderPovLayers();
  assert.deepEqual(layers.splice(0), ['map','arms','flash']);
  assert.ok(composite.renderer.autoClear && overlay.visible);
  composite.camera.zoom = 2;
  composite.renderPovLayers();
  assert.deepEqual(layers.splice(0), ['map','flash']);
  composite.camera.zoom = 1;
  overlay.visible = false;
  composite.renderPovLayers();
  assert.deepEqual(layers, ['map','arms']);
  const flashes = Object.assign(Object.create(ReplayScene.prototype), {
    cameraMode: 'player', selectedPlayer: 1n, tick: 100,
    muzzleFlashEvents: [1n, 2n].map(shooter => ({shooter, startTick: 100, endTick: 105, position: new Vector3()})),
    activeMuzzleFlashIndices: [], muzzleFlashMatrix: new Matrix4(), hiddenMuzzleFlashMatrix: new Matrix4(),
    muzzleFlashQuaternion: new Quaternion(), muzzleFlashScale: new Vector3(), muzzleFlashColor: new Color(),
    muzzleFlashInstances: {instanceMatrix: {}, setMatrixAt() {}, setColorAt() {}}
  });
  for (const [mode, id, tick, expected] of [
    ['player', 1n, 100, [1]], ['player', 2n, 100, [0]], ['follow', 1n, 100, [0,1]],
    ['free', null, 100, [0,1]], ['player', 1n, 106, []], ['player', 1n, 100, [1]]
  ]) {
    Object.assign(flashes, {cameraMode: mode, selectedPlayer: id, tick});
    flashes.updateMuzzleFlashes();
    assert.deepEqual(flashes.activeMuzzleFlashIndices, expected);
  }
  const eye = new Vector3(0, 1.6, 11.9);
  const player = { eye, direction: new Vector3(0, 0, -1) };
  scene.updateFollowCamera(player);
  assert.ok(scene.camera.position.distanceTo(new Vector3(0, 3.25, 16.1)) < 1e-6);
  for (const pitch of [-1, 1]) {
    scene.updateFollowCamera({eye, direction:new Vector3(0, pitch, -0.02).normalize()});
    assert.ok(scene.camera.position.distanceTo(new Vector3(0, 3.25, 16.1)) < 1e-6);
  }
  const region = scene.cameraRegion;
  scene.updateFollowCamera({eye, direction:new Vector3(0,1,0),body:{rotation:{y:Math.PI}}});
  assert.ok(scene.camera.position.distanceTo(new Vector3(0, 3.25, 16.1)) < 1e-6);
  assert.equal(region,scene.cameraRegion);
  scene.updateFollowCamera({...player,eye:new Vector3(90,1.6,90)});
  assert.notEqual(region,scene.cameraRegion);
  scene.updateFollowCamera(player);
  // Wall lies in the next 12 m grid cell. Camera travel is shorter than one grid step.
  const wall = new Mesh(new BoxGeometry(20, 6, 0.1));
  wall.position.set(0, 2, 12.5);
  wall.updateMatrixWorld();
  scene.mapColliders.push(wall);
  scene.buildColliderIndex();
  scene.updateFollowCamera(player);
  assert.ok(scene.camera.position.z < 12.45);
  assert.ok(scene.camera.position.distanceTo(eye) > 1.5);
  assert.equal(scene.raycaster.far, Infinity);
  scene.mapColliders.length = 0;
  scene.buildColliderIndex();
  const panel = new Mesh(new PlaneGeometry(20, 6));
  panel.name = "n0_lr0_agg_merge_marble_01_0_fragment27";
  panel.position.set(0, 2, 14);
  panel.updateMatrixWorld();
  scene.cameraFragments.push({mesh: panel, bounds: new Box3().setFromObject(panel)});
  scene.updateFollowCamera(player);
  assert.ok(scene.camera.position.z < 14 && scene.camera.position.z > 13);
  assert.equal(scene.raycastCandidatesFor(eye, player.direction).length, 0);
  const fx = Object.assign(Object.create(ReplayScene.prototype),{
    replay:{rounds:[{startTick:1,endTick:199},{startTick:200,endTick:400}],header:{tickRate:64},kills:[],bombs:[]},
    utilityEffectTexture:()=>null
  });
  fx.utilityVisuals=['smoke','molotov'].map(nadeType=>{
    const nade={nadeType,tick:100,detonationTick:100,fadeTick:300,trajectory:[],trajectory3d:[],
      effectRadius:150,endX:1,endY:2,endZ:3};
    return {nade, effect:fx.createUtilityEffect(nade)};
  });
  const [cloud,fire]=fx.utilityVisuals.map(v=>v.effect);
  assert.equal(cloud.children.length,1);
  assert.equal(fire.children.length,2);
  assert.notEqual(fire.material,fire.children[0].material);
  const at=t=>{fx.tick=t;fx.updateUtilities();return [cloud.visible,fire.visible,fire.children[0].scale.y]};
  const shown=at(130);
  assert.deepEqual(shown.slice(0,2),[true,true]);
  assert.notEqual(at(145)[2],shown[2]);
  assert.deepEqual(at(200).slice(0,2),[false,false]);
  assert.deepEqual(at(130),shown);
  console.log('Follow camera: free space and adjacent wall passed');
} finally {
  await vite.close();
}
