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

test('one PNG used as colour and data keeps sRGB only on colour slots, including a UV2 clone', async t => {
  const {DataTexture, LoadingManager, NoColorSpace, SRGBColorSpace} = await import('three');
  const {MapBindings} = await import('../src/lib/renderer/map-materials.ts');
  // Intercept only image decoding. Use the installed loader's real texture cache and UV logic.
  const manager = new LoadingManager();
  const texture = new DataTexture(new Uint8Array([128,128,128,255]),1,1);
  let decoded = 0;
  manager.addHandler(/\.png$/, { load(url, done) { decoded++; done(texture); } });
  const originalSelf = globalThis.self;
  globalThis.self = globalThis;
  t.after(() => {
    if (originalSelf === undefined) delete globalThis.self;
    else globalThis.self = originalSelf;
  });
  const doc = {
    asset:{version:'2.0'}, scenes:[{nodes:[0]}], nodes:[{mesh:0}],
    accessors:[{componentType:5126,count:3,type:'VEC3',min:[0,0,0],max:[1,1,1]},
      {componentType:5126,count:3,type:'VEC2'}],
    meshes:[{primitives:[0,1].map(material=>({material,attributes:{POSITION:0,TEXCOORD_0:1,TEXCOORD_1:1}}))}],
    materials:[{pbrMetallicRoughness:{baseColorTexture:{index:0}},emissiveTexture:{index:0}},
      {occlusionTexture:{index:1},pbrMetallicRoughness:{metallicRoughnessTexture:{index:1}},
        normalTexture:{index:1,texCoord:1,scale:.75}}],
    images:[{uri:'private-fixture.png'}],textures:[{source:0},{source:0}]
  };
  const {scene,parser} = await new GLTFLoader(manager).parseAsync(JSON.stringify(doc),'');
  const [color,data] = scene.children[0].children.map(o=>o.material);
  const audit = new MapBindings();
  assert.equal(prepareMapDefaults(scene,parser,audit),false);
  assert.equal(decoded,1);
  for(const slot of [color.map,color.emissiveMap]) assert.equal(slot.colorSpace,SRGBColorSpace);
  for(const slot of [data.aoMap,data.roughnessMap,data.metalnessMap,data.normalMap]){
    assert.equal(slot.colorSpace,NoColorSpace);
    assert.equal(slot.source,color.map.source);
  }
  assert.equal(data.roughnessMap,data.metalnessMap);
  assert.equal(data.roughnessMap,data.aoMap);
  assert.equal(data.normalMap.channel,1);
  assert.equal(data.aoMap.channel,0);
  assert.equal(data.normalScale.x,.75);
  assert.match(audit.summary(),/1\/1\/1\/1\/1\/1\/0/);
  assert.equal(audit.corrected,4);
  assert.doesNotMatch(audit.summary(),/private|png/);
  const previous=data.normalMap;
  scene.children[0].children[1].geometry.deleteAttribute('uv1');
  const again=new MapBindings();
  prepareMapDefaults(scene,parser,again);
  assert.equal(data.normalMap,previous);
  assert.equal(again.corrected,0);
  assert.match(again.summary(),/1\/0\/1\/1\/1\/1\/0/);
  assert.match(again.summary(),/Без изображения или UV 1/);
});
