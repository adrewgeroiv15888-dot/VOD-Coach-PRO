import { test } from 'node:test';
import assert from 'node:assert/strict';
import { MeshBasicMaterial, ShaderChunk, ShaderLib, Texture } from 'three';
import { smokeSurface, softenSmoke } from '../src/lib/renderer/smoke-surface.ts';
import { isSmokeEffect, smokeActive } from '../src/lib/replay/smoke.ts';

test('cloud is separate from projectile, seek is reversible and reset clears old smoke', () => {
  const smoke = {nadeType:'smoke', tick:120, detonationTick:120, fadeTick:200,
    trajectory:[], trajectory3d:[], effectRadius:200, endX:1, endY:2, endZ:3};
  assert.ok(isSmokeEffect(smoke));
  for (const patch of [{trajectory:[{}]}, {trajectory3d:[{}]}, {effectRadius:0}, {fadeTick:120}])
    assert.equal(isSmokeEffect({...smoke,...patch}),false);
  assert.deepEqual([119,120,199,200,125,110].map(t=>smokeActive(smoke,t,100)),
    [false,true,true,false,true,false]);
  assert.equal(smokeActive(smoke,170,165),false);
});

test('smoke visual growth and fade are reversible and bounded by the event', async () => {
  const {smokeEnvelope} = await import('../src/lib/replay/smoke.ts');
  assert.deepEqual([0,.05,.5,1,.5].map(t=>smokeEnvelope(t).opacity),[0,.455,.91,0,.91]);
  assert.ok(smokeEnvelope(.98).opacity < smokeEnvelope(.95).opacity);
  assert.ok(smokeEnvelope(.03).scale < smokeEnvelope(.1).scale);
});

test('radar interpolates camera yaw and floor without borrowing future HP or crossing gaps',async()=>{
  const {radarFrameAt}=await import('../src/lib/replay/index.ts');
  const {lowerFloor}=await import('../src/lib/replay/radar.ts');
  const a={tick:100,team:3,isAlive:true,x:1,y:0,z:-497,yaw:359,health:100};
  const b={...a,tick:108,x:9,z:-493,yaw:1,health:30};
  const at=t=>radarFrameAt([a,b],t,100,200);
  assert.deepEqual([104,108,102,104].map(t=>[at(t).x,at(t).health,lowerFloor('de_nuke',at(t).z)]),
    [[5,100,false],[9,30,false],[3,100,true],[5,100,false]]);
  assert.equal(at(104).yaw%360,0);
  for(const patch of [{team:2},{tick:150},{isAlive:false},{x:2000}])
    assert.equal(radarFrameAt([a,{...b,...patch}],104,100,200),a);
  assert.equal(at(99),null);
});

test('cloud texture is repeatable, continuous across the UV seam and converges at the poles', () => {
  const n = 256, pixels = smokeSurface(n);
  assert.deepEqual(pixels, smokeSurface(n));
  const pixel = (x, y) => pixels.subarray((y * n + x) * 4, (y * n + x + 1) * 4);
  for (let i = 0; i < n; i++) {
    assert.deepEqual(pixel(0, i), pixel(n-1, i));
    assert.deepEqual(pixel(i, 0), pixel(0, 0));
    assert.deepEqual(pixel(i, n-1), pixel(0, n-1));
  }
  const equator = Array.from({length:n}, (_, i) => pixel(i, n/2)[1]);
  assert.ok(Math.max(...equator) - Math.min(...equator) > 40);
});

test('smoke patches the installed basic shader without changing projection, depth or shared materials', () => {
  const base = new MeshBasicMaterial({map:new Texture(), transparent:true, opacity:.455, depthWrite:false});
  const smoke = base.clone();
  softenSmoke(smoke);
  assert.notEqual(smoke.customProgramCacheKey(), base.customProgramCacheKey());
  assert.equal(smoke.opacity, base.opacity);
  assert.equal(smoke.map, base.map);
  assert.equal(smoke.depthWrite, false);
  const shader = {...ShaderLib.basic};
  smoke.onBeforeCompile(shader);
  assert.match(ShaderChunk.project_vertex, /vec4 mvPosition/);
  assert.match(ShaderChunk.map_fragment, /vec4 sampledDiffuseColor/);
  assert.match(shader.vertexShader, /#include <project_vertex>[\s\S]*smokeView = -mvPosition.xyz/);
  assert.match(shader.fragmentShader, /#include <map_fragment>[\s\S]*diffuseColor.a \*= smoothstep/);
  assert.match(shader.fragmentShader, /#include <logdepthbuf_fragment>/);
  assert.doesNotMatch(ShaderLib.basic.fragmentShader, /smokeView/);
});
