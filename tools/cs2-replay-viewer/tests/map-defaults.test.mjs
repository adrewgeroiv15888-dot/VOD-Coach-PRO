import assert from 'node:assert/strict';
import test from 'node:test';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { prepareMapDefaults } from '../src/lib/renderer/map-materials.ts';

async function load(primitives, materials) {
  const doc = {
    asset: {version:'2.0'}, scenes:[{nodes:[0]}], nodes:[{mesh:0}],
    accessors:[{componentType:5126, count:3, type:'VEC3', min:[0,0,0], max:[1,1,1]}],
    meshes:[{primitives:primitives.map(p=>({attributes:{POSITION:0}, ...p}))}],
    materials
  };
  return new GLTFLoader().parseAsync(JSON.stringify(doc), '');
}

test('mixed map only changes the implicit glTF metal, including a vertex colour clone', async () => {
  const {scene, parser} = await load([{material:0}, {}, {attributes:{POSITION:0,COLOR_0:0}}],
    [{pbrMetallicRoughness:{metallicFactor:0.7}}]);
  const values = () => scene.children[0].children.map(m=>m.material.metalness);
  assert.deepEqual(values(), [0.7,1,1]);
  assert.equal(prepareMapDefaults(scene,parser),true);
  assert.deepEqual(values(), [0.7,0,0]);
});

test('authored solids and vertex colours alone do not trigger a missing material warning', async () => {
  const {scene,parser} = await load([{material:0}, {attributes:{POSITION:0,COLOR_0:0}}], [{}]);
  assert.equal(prepareMapDefaults(scene,parser),false);
  assert.equal(scene.children[0].children[0].material.metalness,1);
});

test('geometry-only maps retain their nonmetallic fallback', async () => {
  const {scene,parser} = await load([{}]);
  assert.equal(prepareMapDefaults(scene,parser),true);
  assert.equal(scene.children[0].material.metalness,0);
});
