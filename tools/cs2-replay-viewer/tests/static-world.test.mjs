import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Bone, Box3, BoxGeometry, DirectionalLight, Group, InstancedMesh, Matrix4, Mesh, MeshStandardMaterial, PointLight, Scene, Vector3 } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { fitMapShadow, mapShadowBounds, prepareWorldTransforms, takeMapSunDirection } from '../src/lib/renderer/static-world.ts';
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

test('shadow bounds exclude hidden subtrees and clear primitives without guessing by name',()=>{
  const root=new Group(), hidden=new Group();
  const box=new BoxGeometry(2,2,2);
  const add=(parent,x,options)=>{
    const mesh=new Mesh(box,new MeshStandardMaterial(options));
    mesh.name='same';
    mesh.position.x=x;
    parent.add(mesh);
    return mesh;
  };
  root.add(hidden);
  hidden.visible=false;
  add(hidden,700,{});
  const clear=add(root,-500,{transparent:true,opacity:0});
  const disabled=add(root,600,{visible:false});
  const cut=add(root,-400,{alphaTest:.5,opacity:.25});
  const wall=add(root,0,{opacity:0}); // OPAQUE ignores alpha.
  const mask=add(root,1,{alphaTest:.5,opacity:.5});
  const blended=add(root,3,{transparent:true,opacity:.35});
  const child=add(clear,505,{}); // A transparent parent doesn't hide its children.
  prepareWorldTransforms(root,false);
  const bounds=mapShadowBounds(root);
  assert.deepEqual(bounds.min.toArray(),[-1,-1,-1]);
  assert.deepEqual(bounds.max.toArray(),[6,1,1]);
  for(const mesh of [wall,mask,blended,child])assert.equal(mesh.castShadow,true);
  for(const mesh of [clear,disabled,cut])assert.equal(mesh.castShadow,false);
  assert.equal(clear.visible,true);
  assert.equal(mask.material.alphaTest,.5);
});

test('fixed metric shadow includes off-centre instances, edge actors and depth for all sun directions',()=>{
  const root=new Group(), light=new DirectionalLight();
  root.position.set(152,24,-225);
  root.rotation.y=Math.PI/2;
  const blocks=new InstancedMesh(new BoxGeometry(2,4,8),new MeshStandardMaterial(),2);
  blocks.setMatrixAt(0,new Matrix4().makeTranslation(-25,0,0));
  blocks.setMatrixAt(1,new Matrix4().makeTranslation(40,5,0));
  root.add(blocks);
  prepareWorldTransforms(root,false);
  const bounds=mapShadowBounds(root);
  assert.ok(bounds.min.distanceTo(new Vector3(148,22,-266))<1e-9);
  assert.ok(bounds.max.distanceTo(new Vector3(156,31,-199))<1e-9);
  const large=new Box3(new Vector3(-405,-70,-180),new Vector3(440,90,155));
  for(const world of [bounds,large,new Box3().expandByPoint(new Vector3(6,4,2))]){
    for(const sun of [null,new Vector3(0,1,0),new Vector3(-1,.001,1).normalize(),new Vector3(0,.6,-.8)]){
      light.shadow.needsUpdate=false;
      fitMapShadow(light,world,sun);
      assert.equal(light.shadow.needsUpdate,true);
      light.updateMatrixWorld();
      light.shadow.updateMatrices(light);
      const dir=light.position.clone().sub(light.target.position).normalize();
      assert.ok(dir.distanceTo(sun??new Vector3(1,1.8,1).normalize())<1e-9);
      const {camera,matrix}=light.shadow;
      assert.ok(camera.near>0 && camera.far>camera.near);
      if(world===bounds)assert.ok(camera.right-camera.left<80);
      for(const x of [world.min.x,world.max.x])
        for(const y of [world.min.y,world.max.y,world.max.y+1.9])
          for(const z of [world.min.z,world.max.z]){
            const p=new Vector3(x,y,z).applyMatrix4(matrix);
            assert.ok(p.toArray().every(t=>t>0 && t<1));
          }
    }
  }
});
