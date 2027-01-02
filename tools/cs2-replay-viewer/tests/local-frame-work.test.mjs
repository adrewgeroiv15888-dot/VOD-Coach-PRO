import test from 'node:test';
import assert from 'node:assert/strict';
import {Group,Scene} from 'three';
import {advance,bakeMap} from '../local-import/frame-work.mjs';

test('half speed playback draws once per changed tick and clamps the last frame',()=>{
  const seek={value:'42457'},draws=[];
  const step=t=>advance(seek,t,42464,()=>draws.push(+seek.value));
  for(let i=0;i<12;i++)assert.equal(step(42457+Math.floor(i*32/60)),false);
  assert.deepEqual(draws,[42458,42459,42460,42461,42462]);
  assert.equal(step(42500),true);
  assert.equal(step(42501),true);
  assert.equal(draws.length,6);
  assert.equal(draws.at(-1),42464);
  assert.equal(step(42440),false);
  assert.equal(draws.at(-1),42440);
});

test('static nested map keeps its world transform while actors keep moving',()=>{
  const scene=new Scene(),parent=new Group(),map=new Group(),wall=new Group(),actor=new Group();
  scene.add(parent);parent.add(map,actor);map.add(wall);
  parent.position.x=2;map.rotation.y=Math.PI/2;wall.position.z=3;
  bakeMap(map);
  const initial=wall.matrixWorld.clone();
  assert.ok(Math.abs(initial.elements[12]-5)<1e-6);
  wall.updateMatrix=()=>assert.fail('static local transform recomputed');
  wall.matrixWorld.multiplyMatrices=()=>assert.fail('static world transform recomputed');
  for(const x of [3,0,-1]){
    actor.position.x=x;scene.updateMatrixWorld(true);
    assert.ok(wall.matrixWorld.equals(initial));
    assert.equal(actor.matrixWorld.elements[12],x+2);
  }
});
