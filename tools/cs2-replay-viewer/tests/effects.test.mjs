import test from 'node:test';
import assert from 'node:assert/strict';
import {EffectCache, resetSoundCursor, eventCues, playbackCues, firstCueAfter, effectKey, replayEffects} from '../src/lib/replay/effects.ts';
import {hudTimeline} from '../src/lib/replay/hud-clock.ts';
import {indexFrames, latestFrameAt} from '../src/lib/replay/index.ts';
import {clipAt} from '../src/lib/renderer/pov-time.ts';

test('only explicit footsteps and detonations, no duplicate trajectory or ambiguous legacy noise',()=>{
  const nade={nadeType:'hegrenade',detonationTick:90,endX:10,endY:20};
  const cues=eventCues({noises:['running','shooting','footstep'].map((noiseType,i)=>({noiseType,tick:i+1})),
    bombs:[],nades:[nade,{...nade,effectRadius:250}]});
  assert.deepEqual(cues.map(c=>c.kind),['shot','step','nade']);
  assert.equal(cues[2].effect,'hegrenade');
  assert.equal(cues[2].x,10);
  assert.equal(firstCueAfter(cues,3),2);
  assert.equal(firstCueAfter(cues,90),3);
  assert.equal(firstCueAfter(cues,1),0);
  assert.equal(effectKey('Desert Eagle'),'deagle');
  assert.equal(effectKey('AK-47'),'ak47');
});

function queue(data) {
  const index=indexFrames(data);
  const hud=hudTimeline(data.rounds,data.bombs,data.header.tickRate);
  return playbackCues(data,hud,(id,tick)=>latestFrameAt(index.get(id)??[],tick));
}

test('desktop validates explicit steps at their own tick against raw movement and interruptions',()=>{
  const frame=(tick,extra={})=>({tick,steamId:1n,onGround:true,isAlive:true,...extra});
  const noise=(tick,noiseType='footstep',steamId=1n)=>({tick,noiseType,steamId});
  const data={header:{tickRate:64}, rounds:[{startTick:1,freezetimeEndTick:4,endTick:64}],
    frames:[frame(1),frame(4),frame(8,{onGround:false}),frame(12),frame(16),frame(20,{isAlive:false})],
    noises:[noise(2),noise(4),noise(5,'running'),noise(7),noise(8),noise(13),noise(14),
      noise(16),noise(17),noise(18),noise(20),noise(21,'shooting'),noise(7,'jump',2n),
      noise(14,'jump'),noise(6,'jump'),noise(7,'footstep',3n),noise(13,'footstep',0n)],
    kills:[{tick:18,victimSteamId:1n}],bombs:[],nades:[]};
  const cues=queue(data);
  assert.deepEqual(cues.map(e=>[e.tick,e.kind]),[[4,'step'],[13,'step'],[16,'step'],[17,'step'],[21,'shot']]);
  assert.equal(eventCues(data).filter(e=>e.kind==='step').length,12);
  assert.equal(firstCueAfter(cues,17),4);
  assert.equal(firstCueAfter(cues,4),1);
});

test('unknown phase, missing ground evidence and stale or cross-round samples cannot request step audio',()=>{
  const rounds=[{startTick:1,endTick:9},{startTick:10,freezetimeEndTick:11,endTick:50}];
  const data={header:{tickRate:64},rounds,frames:[8,12,16].map(tick=>({
    tick,steamId:1n,isAlive:true,onGround:tick===12?undefined:true})),
    noises:[8,11,12,33,50,51].map(tick=>({tick,steamId:1n,noiseType:'footstep'})),kills:[],bombs:[],nades:[]};
  assert.equal(replayEffects(queue(data),()=> '').size,0);
  data.noises.push({tick:32,steamId:1n,noiseType:'footstep'});
  assert.deepEqual(queue(data).map(e=>e.tick),[32]);
  data.header.tickRate=0;
  assert.deepEqual(queue(data),[]);
});

test('static idle and missing or expired clips survive switching, reload and backward seek',()=>{
  const idle={duration:0}, clips={idle,draw:{duration:1},shoot1:{duration:.7},reload:{duration:2.2}};
  assert.equal(clipAt(clips,1,.2,.1,Infinity)[0],'draw');
  assert.equal(clipAt(clips,2,.1,.2,Infinity)[0],'shoot1');
  assert.equal(clipAt(clips,3,1,1,.2)[0],'reload');
  assert.equal(clipAt(clips,6,2,2,3)[0],'idle');
  assert.equal(clipAt(clips,2,.1,.2,Infinity)[0],'shoot1');
  assert.equal(clipAt({idle},2,.1,.2,.1)[0],'idle');
});

test('one bounded local batch, exact weapon, serial decode and PCM memory cap',async()=>{
  const cache=new EffectCache();
  let requests=0, busy=0, summary='';
  const keys=['awp','awp','ak47','step','smoke','mp9','p250','glock',...Array.from({length:50},(_,i)=>'gun'+i)];
  await cache.load(keys, async wanted=>{
    requests++;
    assert.equal(wanted.length,32);
    assert.equal(new Set(wanted).size,32);
    return {...Object.fromEntries(wanted.map(k=>[k,'missing'])),awp:{pcm:'AA=='},ak47:'missing',step:'unsupported',smoke:{pcm:'!' },
      mp9:{pcm:'AA=='},p250:{pcm:'AA=='},glock:{pcm:'AA=='},other:{pcm:'AA=='}};
  },async()=>{
    assert.equal(++busy,1);
    await Promise.resolve();
    busy--;
    return {length:2**21,numberOfChannels:2};
  },msg=>summary=msg);
  assert.equal(requests,1);
  assert.deepEqual([...cache.samples.keys()],['awp','mp9','p250']);
  assert.match(summary,/отсутствуют: 26 · не поддерживаются: 1 · повреждены: 1 · сверх лимита: 26/);
  assert.notEqual(effectKey('M4A1'),effectKey('M4A1-S'));
});

test('mute and replay switch invalidate in-flight decode, seek and pause consume no past cues',async()=>{
  const cache=new EffectCache();
  let finish, stale=false;
  const first=cache.load(['step'],async()=>({step:{pcm:'AA=='}}),
    ()=>new Promise(resolve=>finish=resolve),()=>{stale=true});
  await Promise.resolve(); await Promise.resolve();
  cache.clear();
  finish({length:1,numberOfChannels:1});
  await first;
  assert.equal(stale,false);
  assert.equal(cache.samples.size,0);
  await cache.load([],()=>assert.fail(),()=>assert.fail(),()=>{});
  assert.equal(resetSoundCursor(false,true,100,103,64),true);
  assert.equal(resetSoundCursor(true,false,100,103,64),true);
  assert.equal(resetSoundCursor(true,true,100,103,64),false);
  assert.equal(firstCueAfter([{tick:101},{tick:103},{tick:104}],103),2);
});

test('projectile teardown is silent and quantized flash copies play once per source and tick',()=>{
  const flash={tick:80,detonationTick:80,fadeTick:83,throwerSteamId:1n,nadeType:'flashbang',
    effectRadius:400,endX:-12.61,endY:8.01,endZ:-3.01,trajectory:[],trajectory3d:[]};
  const rounded={...flash,endX:-12.625,endY:8,endZ:-3};
  const he={...flash,nadeType:'hegrenade',effectRadius:250};
  const nades=[flash,rounded,{...rounded,trajectory:[{}]},he,
    {...he,tick:400,detonationTick:400,trajectory3d:[{}]},
    {...flash,throwerSteamId:2n},{...flash,endZ:4},
    {...flash,tick:81,detonationTick:81},{...flash,nadeType:'smoke',trajectory:[{}]}];
  const cues=eventCues({noises:[],bombs:[],nades});
  assert.deepEqual(cues.map(c=>[c.tick,c.effect]),[
    [80,'flashbang'],[80,'hegrenade'],[80,'flashbang'],[80,'flashbang'],[81,'flashbang']]);
  assert.equal(firstCueAfter(cues,80),4);
  assert.equal(firstCueAfter(cues,79),0);
});

test('PB display labels and raw item names keep separate shot event keys',()=>{
  for(const [name,key] of Object.entries({
    'M4A1':'m4a1','M4A4':'m4a4','weapon_m4a1':'m4a4','M4A1-S':'m4a1s',
    'weapon_m4a1_silencer':'m4a1s','USP':'usp','USP-S':'usps','weapon_usp_silencer':'usps',
    'Glock-18':'glock','Galil AR':'galilar',
  }))assert.equal(effectKey(name),key);
});
