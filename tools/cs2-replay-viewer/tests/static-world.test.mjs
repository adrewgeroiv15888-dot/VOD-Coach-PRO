import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Bone, Group, Mesh, Scene, Vector3 } from 'three';
import { prepareWorldTransforms } from '../src/lib/renderer/static-world.ts';
import { indexFrames } from '../src/lib/replay/index.ts';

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
