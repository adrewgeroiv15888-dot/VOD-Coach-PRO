import assert from 'node:assert/strict';
import { createServer } from 'vite';
import { Box3, PlaneGeometry, BoxGeometry, Mesh, PerspectiveCamera, Raycaster, Vector3 } from 'three';

const vite = await createServer({ server: { middlewareMode: true, hmr: false } });
try {
  const { ReplayScene } = await vite.ssrLoadModule('$lib/renderer/ReplayScene.ts');
  // Exercise camera geometry without constructing a WebGL context.
  const scene = Object.assign(Object.create(ReplayScene.prototype), {
    camera: new PerspectiveCamera(), raycaster: new Raycaster(), raycastHits: [],
    cameraFragments: [], mapColliders: [], colliderGrid: new Map(), globalColliders: [],
    raycastCandidates: [], raycastCandidateSet: new Set(), visitedRayCells: new Set()
  });
  const eye = new Vector3(0, 1.6, 11.9);
  const player = { eye, direction: new Vector3(0, 0, -1) };
  scene.updateFollowCamera(player);
  assert.ok(scene.camera.position.distanceTo(new Vector3(0, 3.25, 16.1)) < 1e-6);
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
  console.log('Follow camera: free space and adjacent wall passed');
} finally {
  await vite.close();
}
