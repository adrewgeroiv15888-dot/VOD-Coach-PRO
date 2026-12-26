import assert from 'node:assert/strict';
import test from 'node:test';
import { sourceWater } from '../src/lib/renderer/map-materials.ts';

test('Ancient shallow water uses VMAT fog without overriding authored materials', () => {
  const water = { alphaMode: 'BLEND', extras: {vmat: {
    ShaderName: 'csgo_water_fancy.vfx',
    VectorParams: {g_vWaterFogColor: [0.592157,0.490196,0.34902,1]},
    FloatParams: {g_flWaterFogStrength: 0.7, g_flWaterRoughnessMin: 0.799}
  }}, pbrMetallicRoughness: {metallicFactor: 0}};
  const untouched = [{...water, alphaMode:'OPAQUE', pbrMetallicRoughness:{}},
    {...water, pbrMetallicRoughness:{baseColorTexture:{index:0}}},
    {...water, extras:{}, pbrMetallicRoughness:{}}];
  const before = structuredClone(untouched);
  sourceWater({json:{materials:[water,...untouched]}}).beforeRoot();
  assert.deepEqual(untouched,before);
  const [r,g,b,a] = water.pbrMetallicRoughness.baseColorFactor;
  assert.ok(r > g && g > b && b > 0 && a > 0 && a < 1);
  assert.equal(water.pbrMetallicRoughness.roughnessFactor,0.799);
});
