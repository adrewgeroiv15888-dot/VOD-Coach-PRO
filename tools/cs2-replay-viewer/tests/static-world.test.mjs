import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Bone, Group, Mesh, PointLight, Scene, Vector3 } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { prepareWorldTransforms, takeMapSunDirection } from '../src/lib/renderer/static-world.ts';
import { indexFrames } from '../src/lib/replay/index.ts';

async function world(suns) {
  const doc={
    asset:{version:'2.0'}, scenes:[{nodes:[0]}],
    extensionsUsed:['KHR_lights_punctual'],
    extensions:{KHR_lights_punctual:{lights:suns.map(intensity=>({type:'directional',intensity}))}},
    nodes:[{translation:[43,-2,76], rotation:[0,Math.SQRT1_2,0,Math.SQRT1_2],children:suns.map((_,i)=>i+1)},
      ...suns.map((_,i)=>({rotation:[-0.5,0,0,Math.sqrt(.75)],extensions:{KHR_lights_punctual:{light:i}}}))]
  };
  return (await new GLTFLoader().parseAsync(JSON.stringify(doc),'')).scene;
}

test('glTF sun uses the transformed direction towards the light, never its lux or position',async()=>{
  const root=await world([2049]),local=new PointLight();
  root.add(local);
  prepareWorldTransforms(root,false);
  const sun=root.children[0].children[0];
  const direction=takeMapSunDirection(root);
  assert.ok(direction.distanceTo(new Vector3(.5,Math.sqrt(.75),0))<1e-6);
  assert.equal(sun.visible,false);
  assert.equal(local.visible,true);
  assert.equal(sun.intensity,2049);
});

test('no direction inferred from absent, ambiguous, disabled or below-horizon lights',async()=>{
  for(const suns of [[],[10,20],[0]]){
    const root=await world(suns);
    assert.equal(takeMapSunDirection(root),null);
    root.traverseVisible(node=>assert.ok(!node.isDirectionalLight));
  }
  for(const angle of [0,Math.PI/4]){
    const root=await world([1]);
    root.children[0].children[0].rotation.x=angle;
    assert.equal(takeMapSunDirection(root),null);
  }
});

test('map transforms stay identical during redraws while actors move', () => {
  const scene = new Scene(), map = new Group(), actor = new Group(), wall = new Mesh();
  map.add(wall);
  map.rotation.y = Math.PI / 2;
  map.position.set(1,2,3);
  wall.position.set(0,0,4);
  prepareWorldTransforms(map, false);
  scene.add(map,actor);
  const position = node => new Vector3().setFromMatrixPosition(node.matrixWorld);
  const expected = position(wall);
  assert.ok(expected.distanceTo(new Vector3(5,2,3)) < 1e-8);
  assert.equal(wall.matrixAutoUpdate,false);
  actor.position.set(5,6,7);
  scene.updateMatrixWorld(true);
  assert.deepEqual(position(wall),expected);
  assert.deepEqual(position(actor),actor.position);
});

test('animation tracks and skeletal hierarchies stay dynamic', () => {
  for (const animated of [true,false]) {
    const group = new Group(), child = animated ? new Group() : new Bone();
    group.add(child);
    prepareWorldTransforms(group, animated);
    child.position.x = 2;
    group.updateMatrixWorld(true);
    assert.equal(child.matrixWorld.elements[12],2);
  }
});

test('shared HUD and scene index keeps original frame order intact', () => {
  const frames=[{steamId:1n,tick:20},{steamId:2n,tick:11},{steamId:1n,tick:5}];
  const byPlayer=indexFrames({frames});
  assert.deepEqual(byPlayer.get(1n),[frames[2],frames[0]]);
  assert.equal(byPlayer.get(2n)[0],frames[1]);
  assert.equal(frames[0].tick,20);
});
