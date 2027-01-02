import { cameraSampleTests } from './camera-sample.test.mjs';
import assert from 'node:assert/strict';
import { createServer } from 'vite';
import { Matrix4, Quaternion, Color, Box3, PlaneGeometry, BoxGeometry, Mesh, PerspectiveCamera, Raycaster, Vector3 } from 'three';

const vite = await createServer({ server: { middlewareMode: true, hmr: false } });
try {
  await cameraSampleTests(vite);
  const { ReplayScene } = await vite.ssrLoadModule('$lib/renderer/ReplayScene.ts');
  const { FollowCollision } = await vite.ssrLoadModule('$lib/renderer/follow-collision.ts');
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
    followCollision: new FollowCollision(), cameraFragments: [], mapColliders: [], colliderGrid: new Map(), globalColliders: [],
    raycastCandidates: [], raycastCandidateSet: new Set(), visitedRayCells: new Set()
  });
  // Real sight sweep with a deterministic hit, without a WebGL clock.
  {
    let rays = 0, changed = 0, distance = 3;
    const actor = () => ({
      alive:true, sightLine:{visible:true,material:{}}, lastSightUpdate:-Infinity,
      eye:new Vector3(), direction:new Vector3(1,0,0)
    });
    const first=actor(), second=actor(), hidden=actor();
    hidden.alive=false;
    const view = Object.assign(Object.create(ReplayScene.prototype), {
      profile:{interrupt(){}}, playerVisuals:new Map([[1n,first],[2n,second],[3n,hidden]]),
      sightCursor:0, lastSightRaycast:-Infinity, pendingSightLines:new Set(),
      raycaster:{set(){},intersectObjects(_,recursive,hits){rays++;hits.push({distance});}},
      raycastHits:[], raycastCandidatesFor:()=>[], updateSightLineGeometry(){changed++}
    });
    view.setSightSettings(true,650,5,.5);
    view.frameDirty=false; changed=0;
    view.updateSightLines(0);
    assert.equal(view.frameDirty,true);
    view.frameDirty=false;
    view.updateSightLines(99);
    assert.equal(view.frameDirty,false);
    view.updateSightLines(100);
    assert.equal(view.frameDirty,true);
    view.frameDirty=false;
    for(let now=200;now<=2000;now+=100)view.updateSightLines(now);
    assert.deepEqual([rays,changed,view.frameDirty],[2,2,false]);
    // A new pose can have the same hit distance. A later seek must not
    // lose the pending final ray during the per-player cooldown.
    second.sightLine.visible=false;
    view.queueSightLines();
    view.updateSightLines(2100);
    assert.deepEqual([rays,changed,view.frameDirty],[3,2,false]);
    distance=1;
    view.queueSightLines();
    view.updateSightLines(2599);
    assert.equal(rays,3);
    view.updateSightLines(2600);
    assert.deepEqual([rays,changed,first.sightDistance,view.frameDirty],[4,3,1,true]);
    view.queueSightLines();
    view.setSightSettings(false,650,5,.5);
    view.updateSightLines(4000);
    assert.equal(rays,4);
  }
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
  // Drive the same camera against a large, one-sided panel in both directions.
  // Facing away from the eye, the panel must still block on the return ray.
  scene.cameraFragments.length = 0;
  scene.cameraRegion = undefined;
  const dense = new Mesh(new PlaneGeometry(20, 6, 85, 61));
  dense.position.copy(panel.position);
  dense.updateMatrixWorld();
  scene.mapColliders.push(dense);
  scene.buildColliderIndex();
  scene.updateFollowCamera(player);
  assert.ok(scene.camera.position.z < 14 && scene.camera.position.z > 13);
  const backed = scene.camera.position.clone();
  scene.followCollision = new FollowCollision(); // native fallback without an index
  scene.updateFollowCamera(player);
  assert.deepEqual(scene.camera.position, backed);
  for (const geometry of [dense.geometry, dense.geometry.toNonIndexed()]) {
    const index = new FollowCollision();
    const mesh = new Mesh(geometry);
    mesh.position.set(4, -2, 1);
    mesh.rotation.y = 0.47;
    mesh.scale.set(1.2, 0.6, 1.5);
    mesh.updateMatrixWorld();
    index.add(mesh);
    assert.equal(index.runs.size,1);
    const neighbor = mesh.clone();
    neighbor.position.z += 0.5;
    neighbor.updateMatrixWorld();
    index.add(neighbor);
    assert.equal(index.runs.size,1);
    const objects = [neighbor, mesh];
    const originalRange = {...geometry.drawRange};
    let tested = 0;
    const nativeCast = index.proxy.raycast;
    index.proxy.raycast = function(...args) {
      tested += this.geometry.drawRange.count / 3;
      return nativeCast.apply(this,args);
    };
    const ray = new Raycaster();
    const compare = () => {
      const expected = ray.intersectObjects(objects,false).map(hit=>hit.distance);
      const hits = [];
      index.cast(objects,ray,hits);
      assert.deepEqual(hits.map(hit=>hit.distance).sort((a,b)=>a-b),expected);
      return hits;
    };
    for(const x of [-10,-7.2,0,4.25,9.99,10,11]){
      const a=mesh.localToWorld(new Vector3(x,0.23,2));
      const b=mesh.localToWorld(new Vector3(x,0.23,-2));
      ray.set(a,b.clone().sub(a).normalize());
      ray.near=.02;ray.far=4.5;
      tested=0;
      const hits=compare();
      if(x===0){
        assert.equal(hits.length,2);
        assert.ok(tested>0 && tested<2*85*61, 'both instances should skip most of the plane');
        assert.ok(hits.every(hit=>hit.object!==mesh&&hit.object!==neighbor));
      }
      ray.far=1;compare();
      ray.far=4.5;ray.set(b,a.clone().sub(b).normalize());compare();
    }
    assert.deepEqual(geometry.drawRange,originalRange);
    ray.set(new Vector3(4,-2,4),new Vector3(0,0,-1));
    mesh.layers.set(1);compare();mesh.layers.set(0);
    geometry.setDrawRange(0,3);compare();
    geometry.setDrawRange(0,Infinity);
    const single=mesh.material;
    mesh.material=[single];
    compare();
    mesh.material=single;
    geometry.attributes.position.needsUpdate=true;
    assert.ok(compare().every(hit=>objects.includes(hit.object)));
  }
  const fx = Object.assign(Object.create(ReplayScene.prototype),{
    replay:{rounds:[{startTick:1,endTick:199},{startTick:200,endTick:400}],header:{tickRate:64},kills:[],bombs:[]},
    utilityEffectTexture:()=>null
  });
  fx.utilityVisuals=['smoke','molotov','incendiary'].map(nadeType=>{
    const nade={nadeType,tick:100,detonationTick:100,fadeTick:300,trajectory:[],trajectory3d:[],
      effectRadius:150,endX:1,endY:2,endZ:3};
    return {nade, effect:fx.createUtilityEffect(nade)};
  });
  const [cloud,fire,incendiary]=fx.utilityVisuals.map(v=>v.effect);
  assert.equal(cloud.children.length,1);
  for (const disk of [fire,incendiary]) {
    assert.equal(disk.children.length,1);
    const [batch]=disk.children;
    assert.ok(batch.isInstancedMesh && batch.material.transparent && !batch.material.depthWrite);
    assert.notEqual(disk.material,batch.material);
    assert.equal(batch.renderOrder,disk.renderOrder);
    const radius=disk.geometry.parameters.radius;
    const heights=new Set(), centers=new Set();
    for(let i=0;i<batch.count;i++){
      const m=new Matrix4();
      batch.getMatrixAt(i,m);
      const {x,y,z}=new Vector3().setFromMatrixPosition(m);
      const size=new Vector3().setFromMatrixScale(m);
      assert.equal(z,0);
      // Unit cap plus maximum shader sway in the disk plane.
      assert.ok(Math.hypot(x,y)+1.45*Math.max(size.x,size.y)<radius);
      assert.ok(size.z>0 && size.z<radius*.42);
      heights.add(size.z);
      centers.add(x+','+y);
    }
    assert.ok(heights.size>10 && centers.size>10);
  }
  const at=t=>{
    fx.tick=t;
    fx.updateUtilities();
    assert.equal(fire.visible,incendiary.visible);
    assert.equal(fire.children[0].age.value,incendiary.children[0].age.value);
    return [cloud.visible,fire.visible,fire.children[0].age.value,fire.children[0].material.opacity];
  };
  assert.equal(at(99)[1],false);
  assert.equal(at(100)[2],0);
  const shown=at(130);
  assert.deepEqual(shown.slice(0,3),[true,true,30/64]);
  assert.deepEqual(at(130),shown);
  assert.equal(at(145)[2],45/64);
  assert.deepEqual(at(200).slice(0,2),[false,false]);
  assert.deepEqual(at(130),shown);
  for(const {nade} of fx.utilityVisuals) nade.fadeTick=180;
  assert.ok(at(179)[3]<shown[3]);
  assert.equal(at(180)[1],false);
  assert.deepEqual(at(130),shown);
  console.log('Follow camera: free space and adjacent wall passed');
} finally {
  await vite.close();
}
