import assert from 'node:assert/strict';
import test from 'node:test';
import { MeshBasicMaterial, ShaderChunk, ShaderLib } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { copyMapPaint, prepareMapDefaults } from '../src/lib/renderer/map-materials.ts';

const vrf = 'Source 2 Viewer 21.2.0.0 - https://valveresourceformat.github.io';
function source(paint, shader='csgo_simple.vfx', vertex) {
  return {
    pbrMetallicRoughness:{baseColorFactor:[.48,.32,.16,1],metallicFactor:0,roughnessFactor:.82},
    extras:{vmat:{ShaderName:shader,IntParams:{F_PAINT_VERTEX_COLORS:paint,F_VERTEX_COLOR:vertex}}}
  };
}

async function load(materials, generator=vrf) {
  // All primitives share one unpainted, one black and one coloured vertex.
  const gltf = {
    asset:{version:'2.0',generator},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
    accessors:[
      {componentType:5126,type:'VEC3',count:3,min:[0,0,0],max:[1,1,0]},
      {componentType:5121,type:'VEC4',count:3,normalized:true}
    ],
    meshes:[{primitives:materials.map((_,material)=>({attributes:{POSITION:0,COLOR_0:1},material}))}],
    materials
  };
  const {scene,parser} = await new GLTFLoader().parseAsync(JSON.stringify(gltf),'');
  const meshes=scene.children[0].children;
  const color=meshes[0].geometry.attributes.color;
  color.array.set([0,0,0,0, 0,0,0,255, 32,64,128,255]);
  return {scene,parser,meshes,materials:meshes.map(m=>m.material)};
}

function compile(material, base=ShaderLib.standard) {
  const shader={...base};
  material.onBeforeCompile(shader);
  return shader;
}

test('VRF explicit paint off ignores COLOR_0 without changing a shared glTF accessor or other PBR slots',async()=>{
  const {scene,parser,meshes,materials} = await load([
    source(0),source(0,'csgo_complex.vfx'),source(undefined),source(2),source(0,'other.vfx'),
    source(0,'csgo_simple.vfx',true),{pbrMetallicRoughness:{metallicFactor:0}}
  ]);
  const before=materials.map(m=>[...m.color.toArray(),m.metalness,m.roughness,m.opacity]);
  const color=meshes[0].geometry.attributes.color;
  const values=color.array.slice();
  assert.ok(materials.every(m=>m.vertexColors));
  prepareMapDefaults(scene,parser);
  assert.deepEqual(materials.map(m=>m.vertexColors),[false,false,true,true,true,true,true]);
  assert.deepEqual(materials.map(m=>[...m.color.toArray(),m.metalness,m.roughness,m.opacity]),before);
  assert.ok(meshes.every(m=>m.geometry.attributes.color===color));
  assert.deepEqual(color.array,values);
  assert.ok(materials.every(m=>compile(m).vertexShader===ShaderLib.standard.vertexShader));
});

test('painted VRF treats only exact zero RGBA as neutral, before interpolation and instance tint',async()=>{
  const metal=source(1,'csgo_complex.vfx');
  metal.pbrMetallicRoughness.metallicFactor=0.4;
  const {scene,parser,materials} = await load([source(1),metal,source(0,'csgo_simple.vfx',1),source(1,'other.vfx')]);
  prepareMapDefaults(scene,parser);
  const keys=materials.map(m=>m.customProgramCacheKey());
  assert.equal(new Set(keys).size,3);
  prepareMapDefaults(scene,parser);
  assert.deepEqual(materials.map(m=>m.customProgramCacheKey()),keys);
  for(const m of materials.slice(0,3)){
    assert.ok(m.vertexColors);
    const shader=compile(m);
    assert.match(shader.vertexShader,/USE_COLOR_ALPHA\s+if \( any\( notEqual\( color, vec4\( 0\.0 \) \) \) \) vColor \*= color;/);
    assert.ok(shader.vertexShader.indexOf('notEqual( color')<shader.vertexShader.indexOf('vColor.xyz *= instanceColor'));
    assert.match(shader.vertexShader,/#else\s+vColor \*= color;/);
    const analysis=new MeshBasicMaterial({vertexColors:true});
    copyMapPaint(m,analysis);
    assert.match(compile(analysis,ShaderLib.basic).vertexShader,/notEqual\( color/);
    assert.equal(compile(analysis,ShaderLib.basic).fragmentShader,ShaderLib.basic.fragmentShader);
  }
  assert.equal(compile(materials[0]).fragmentShader,ShaderLib.standard.fragmentShader);
  assert.match(compile(materials[1]).fragmentShader,/indirectSpecular \+= metalnessFactor/);
  assert.equal(compile(materials[3]).vertexShader,ShaderLib.standard.vertexShader);
  assert.doesNotMatch(ShaderChunk.color_vertex,/notEqual\( color/);
});

test('missing provenance and custom shaders do not opt into Source 2 paint rules',async()=>{
  for (const generator of ['other',vrf.replace('21.2','22.0'),vrf]){
    const {scene,parser,materials} = await load([source(0),source(1)],generator);
    if (generator===vrf) for(const m of materials)m.onBeforeCompile=()=>{};
    const originals=materials.map(m=>m.onBeforeCompile);
    prepareMapDefaults(scene,parser);
    assert.ok(materials.every((m,i)=>m.vertexColors&&m.onBeforeCompile===originals[i]));
  }
});
