import test from 'node:test';
import assert from 'node:assert/strict';
import {mountDeath,roundHud} from '../local-import/hud.mjs';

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
  assert.match(hud(a,160,1).time,/Разминирование · от установки C4 \+00:03/);
  assert.equal(hud(a,129,1).time,'Установка');
  assert.equal(hud(a,830,1).time,'Конец фрагмента');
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

test('aborts, missing plants, terminal events and rewind use only the recorded clock',()=>{
  const bombs=[
    [40,'plant_begin'],[60,'plant_aborted'],[90,'defuse_start'],[100,'defuse_aborted'],
    [210,'planted'],[230,'exploded']
  ].map(([tick,eventType])=>({tick,eventType}));
  const hud=roundHud([a,b],players,{bombs},10);
  for(const [tick,label] of [
    [230,'Взрыв'],[210,'От установки C4 +00:00'],[229,'От установки C4 +00:01'],
    [100,'Фаза неизвестна'],[90,'C4 · разминирование'],[60,'До конца фрагмента · 1:17'],
    [59,'Установка'],[29,'Заморозка · 0:01'],[830,'Конец фрагмента']
  ])assert.equal(hud(a,tick,1).time,label);
  const atEnd=roundHud([a],players,{bombs:[{tick:830,eventType:'defused'}]},10);
  assert.equal(atEnd(a,830,1).time,'Обезврежена');
});

test('pre-live events do not reappear in the HUD at the start of play',()=>{
  const hud=roundHud([a,b],players,{kills:[29,30,832].map(tick=>({tick,by:1,victim:2})),
    bombs:[{tick:29,eventType:'planted'}]},10);
  assert.equal(hud(a,30,1).feed.length,1);
  assert.equal(hud(a,30,1).time,'До конца фрагмента · 1:20');
  assert.equal(hud(b,832,1).feed.length,1);
});

test('only event coordinates support a cross and the exact 2D action clears with selection',()=>{
  const button={dataset:{}},jumps=[];
  const show=mountDeath(button,{rate:64,rounds:[{...a,Number:7},{...b,Number:8}]},players,(...x)=>jumps.push(x));
  const k={by:2,victim:1,tick:95,victimX:120,victimY:-100};
  const layer={bounds:{left:-512,right:512,top:512,bottom:-512}};
  assert.equal(show(k,0,null),null);
  assert.match(button.textContent,/R7 · 0:01,016 · Игрок 1 погиб · Убил Игрок 2/);
  assert.deepEqual(show(k,0,layer),{x:120,y:-100});
  button.onclick();
  assert.deepEqual(jumps,[[0,95]]);
  for(const [victimX,victimY] of [[0,0],[NaN,1],[1,Infinity],[2,-600],[undefined,undefined]])
    assert.equal(show({...k,victimX,victimY},0,layer),null);
  show({...k,tick:850,by:0},1,null);
  assert.match(button.textContent,/От начала записи раунда/);
  assert.doesNotMatch(button.textContent,/Убил|тик/);
  show(null,1,null);
  assert.equal(button.hidden,true);
  assert.equal(button.onclick,null);
  assert.equal(button.textContent,'');
  assert.equal(button.dataset.tick,undefined);
});
