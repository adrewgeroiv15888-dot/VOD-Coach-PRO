import test from 'node:test';
import assert from 'node:assert/strict';
import {roundHud} from '../local-import/hud.mjs';

const a={Start:10,Live:30,End:830},b={Start:831,Live:0,End:900};
const players=[{Name:'Игрок 1'},{Name:'Игрок 2'}];
test('freeze, recorded tail, C4 and reverse seek never infer a rules countdown',()=>{
  const bombs=['plant_begin','planted','defuse_start','defuse_aborted','defused']
    .map((eventType,i)=>({eventType,tick:100+i*30}));
  const hud=roundHud([a,b],players,{bombs},10);
  assert.match(hud(a,10,1).time,/0:02/);
  assert.match(hud(a,30,1).time,/фрагмента · 1:20/);
  assert.equal(hud(a,220,1).time,'Обезврежена');
  assert.match(hud(a,190,1).time,/C4 \+00:06/);
  assert.match(hud(a,160,1).time,/разминирование \+00:03/);
  assert.equal(hud(a,129,1).time,'Установка');
  assert.equal(hud(a,830,1).time,'Конец раунда');
  assert.equal(hud(b,831,1).time,'Фаза неизвестна');
});
test('killfeed retains same-tick pairs, expires, resets and does not invent identity or health',()=>{
  const kills=[780,790,790,801,810].map(tick=>({tick,by:1,victim:2}));
  const hud=roundHud([a,b],players,{kills},10);
  assert.equal(hud(a,810,1).feed.length,5);
  assert.equal(hud(a,790,1).feed.length,3);
  assert.deepEqual(hud(a,779,1).feed,[]);
  assert.deepEqual(hud(b,831,1).feed,[]);
  assert.equal(hud(a,790,1).selected,'Игрок 1');
  assert.equal(hud(a,790,1,71).selected,'Игрок 1 · 71 HP');
  const other=roundHud([a],players,{kills:[{tick:70,by:0,victim:1}]},10);
  assert.deepEqual(other(a,70,2).feed,[['—','Игрок 1']]);
  assert.deepEqual(other(a,130,2).feed,[]);
});
