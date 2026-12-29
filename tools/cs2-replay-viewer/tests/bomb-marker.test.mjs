import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import {runInNewContext} from 'node:vm';
import {hudTimeline} from '../src/lib/replay/hud-clock.ts';

// Execute the renderer methods without initializing WebGL. Use synthetic positions.
const source=readFileSync(new URL('../src/lib/renderer/ReplayScene.ts',import.meta.url),'utf8');
const section=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
const Scene=runInNewContext(stripTypeScriptTypes(`(class {
  ${section('  resetHudTimeline()', '  setReplay(')}
  ${section('  setReplay(', '    this.frames = frames;')}
  }
  ${section('  private updateBombMarker()', '  private createPlayerLabel(')}
})`),{
  hudTimeline, BOMB_MARKER_RADIUS:1,BOMB_PLANTED_COLOR:1,BOMB_DEFUSED_COLOR:2,BOMB_EXPLODED_COLOR:3,
  sourceToThree(x,y,z,p){Object.assign(p,{x,y,z})}
});
const round={startTick:251112,freezetimeEndTick:252392,endTick:259900};
const plant={tick:257883,eventType:'planted',x:-10,y:20,z:0};
function fixture(bombs,rate=64){
  const scene=new Scene();
  const marker={material:{color:{setHex(v){marker.color=v}}},position:{}};
  const primary={},secondary={};
  Object.assign(scene,{bombMarker:marker,bombPrimaryLabel:primary,bombSecondaryLabel:secondary,
    setBombLabel(label,text){label.text=text;label.visible=!!text},positionBombLabels(){}});
  scene.setReplay({rounds:[round,{startTick:260000,endTick:270000}],bombs,header:{tickRate:rate}},new Map());
  Object.defineProperty(scene.replay,'bombs',{get(){throw Error('per-frame scan')}});
  function seek(tick){
    scene.tick=tick;
    scene.updateBombMarker();
    assert.equal(marker.visible,!!scene.hudAt(tick).plant);
    if(!marker.visible)assert.ok(!primary.visible&&!secondary.visible);
    return marker.visible?[primary.text,secondary.text,marker.color]:null;
  }
  return {scene,seek,marker};
}

test('Nuke R41 event frames, terminal, reverse seek, gaps and replay replacement',()=>{
  const {scene,seek,marker}=fixture([{tick:257683,eventType:'plant_begin'},plant,
    {tick:259132,eventType:'defuse_start',x:200},{tick:259452,eventType:'defused',x:700}]);
  assert.equal(seek(257683),null);
  assert.deepEqual(seek(257883),['C4 +00:00','',1]);
  assert.deepEqual(seek(259132),['C4 +00:19','Разминирование',1]);
  assert.deepEqual(seek(259452),['Обезврежена','',2]);
  assert.deepEqual(marker.position,{x:-10,y:21,z:0});
  for(const tick of [259900,259950,260000,251111])assert.equal(seek(tick),null);
  assert.deepEqual(seek(259131),['C4 +00:19','',1]);
  scene.resetHudTimeline();
  assert.equal(marker.visible,false);
  scene.setReplay({rounds:[round],bombs:[],header:{tickRate:64}},new Map());
  assert.equal(seek(259131),null);
});

test('no expiry by duration or kit, aborted attempt and observed explosion',()=>{
  const {seek}=fixture([plant,{tick:257884,eventType:'defuse_start',hasKit:true},
    {tick:259400,eventType:'defuse_aborted'},{tick:259500,eventType:'exploded'}],25);
  assert.deepEqual(seek(259384),['C4 +01:00','Разминирование',1]);
  assert.deepEqual(seek(259400),['C4 +01:00','',1]);
  assert.deepEqual(seek(259500),['Взрыв','',3]);
  assert.equal(seek(259900),null);
  const missing=fixture([plant],0);
  assert.deepEqual(missing.seek(259899),['C4 --:--','',1]);
  assert.equal(missing.seek(259900),null);
});

test('invalid or absent plant point never borrows actor or terminal coordinates',()=>{
  for(const position of [{x:0,y:0,z:0},{y:NaN},{z:Infinity},{x:undefined}]){
    const {seek,scene}=fixture([{...plant,...position,playerSteamId:5n},
      {...plant,tick:259452,eventType:'defused'}]);
    assert.equal(seek(257883),null);
    assert.equal(seek(259452),null);
    assert.equal(scene.hudAt(259452).clock.phase,'defused');
  }
});
