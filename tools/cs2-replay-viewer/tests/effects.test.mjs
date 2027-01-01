import test from 'node:test';
import assert from 'node:assert/strict';
import {EffectCache, resetSoundCursor, eventCues, playbackCues, stepMix, firstCueAfter, startCueBatch, effectKey, replayEffects} from '../src/lib/replay/effects.ts';
import {hudTimeline} from '../src/lib/replay/hud-clock.ts';
import {indexFrames, radarFrameAt, latestFrameAt} from '../src/lib/replay/index.ts';
import {clipAt} from '../src/lib/renderer/pov-time.ts';

test('unavailable samples do not crowd out a recorded step or play on a later update',()=>{
  const cues = Array.from({length:14},(_,i)=>({tick:10+i,kind:i===2 || i===12 ? 'step' : 'shot'}));
  const played = [];
  startCueBatch(cues,9,22,event=>{
    if (event.kind !== 'step') return false;
    played.push(event.tick);
    return true;
  });
  assert.deepEqual(played,[12,22]);
  // All samples now available, including those missed during the first batch.
  const ready = event=>{played.push(event.tick);return true};
  startCueBatch(cues,22,22,ready);
  startCueBatch(cues,22,23,ready);
  assert.deepEqual(played,[12,22,23]);
});

test('dense same-tick audio bounds both candidate checks and actual sources',()=>{
  const cues = Array.from({length:100},()=>({tick:20,kind:'shot'}));
  let checked = 0;
  startCueBatch(cues,19,20,()=>{checked++;return false});
  assert.equal(checked,32);
  checked = 0;
  startCueBatch(cues,19,20,()=>++checked % 2 === 0);
  assert.equal(checked,24); // 12 starts
});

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

const pin='v4-'+ '1'.repeat(20);
const pcm={pcm:'AA=='};
const sample=id=>({id,length:10,numberOfChannels:1});

test('same opening keeps verified samples until each successful replacement, including interrupted reads',async()=>{
  const c=new EffectCache(), {signal}=new AbortController(), reports=[];
  const load=(read,decode)=>c.load(['glock','usps','step'],read,decode,m=>reports.push(m),signal,pin);
  await load(async()=>({glock:pcm,step:pcm}),async()=>sample('old'));
  const old=c.samples.get('glock');
  const pending=Promise.withResolvers(), started=Promise.withResolvers();
  const slow=load(async()=>({glock:pcm}),()=>{started.resolve();return pending.promise});
  await started.promise;
  assert.equal(c.samples.get('glock'),old);
  const next=load(async()=>({usps:pcm,step:'limit'}),async()=>sample('new'));
  pending.resolve(sample('stale'));
  await Promise.all([slow,next]);
  assert.equal(reports.length,2);
  assert.match(reports.at(-1),/сохранено прежних: 2/);
  assert.equal(c.samples.get('glock'),old);
  assert.equal(c.samples.get('usps').id,'new');
  assert.equal(c.samples.get('step').id,'old');
  await load(async()=>{throw Error('timeout')},assert.fail);
  assert.equal(c.samples.size,3);
  await load(async()=>({glock:pcm,usps:pcm,step:pcm}),async()=>sample('updated'));
  assert.deepEqual([...c.samples.values()].map(v=>v.id),Array(3).fill('updated'));
});

test('opening A → B → A, unpinned refresh and map revision cannot inherit or revive an old decode',async()=>{
  const c=new EffectCache(), a=new AbortController(), b=new AbortController(), again=new AbortController();
  const reports=[], pending=Promise.withResolvers(), started=Promise.withResolvers();
  const load=(id,opening,map=pin,decode=async()=>sample(id))=>c.load(['step'],async()=>({step:pcm}),
    decode,()=>reports.push(id),opening.signal,map);
  await load('A',a);
  const slow=load('stale',a,pin,()=>{started.resolve();return pending.promise});
  await started.promise;
  const second=load('B',b);
  assert.equal(c.samples.size,0);
  pending.resolve(sample('stale'));
  await Promise.all([slow,second]);
  assert.equal(c.samples.get('step').id,'B');
  const third=load('A2',again);
  assert.equal(c.samples.size,0);
  await third;
  a.abort();b.abort();
  await load('old action',a);
  assert.deepEqual(reports,['A','B','A2']);
  assert.equal(c.samples.get('step').id,'A2');
  const change=load('new revision',again,pin+'-r1');
  assert.equal(c.samples.size,0);
  await change;
  again.abort();
  assert.equal(c.samples.size,0);
  for(const key of ['', 'unknown']){
    const local=new AbortController();
    await load('one',local,key);
    const read=load('two',local,key);
    assert.equal(c.samples.size,0);
    await read;
    local.abort();
    assert.equal(c.samples.size,0);
  }
});

test('retained and replacement WAVs share the same decoded and encoded budgets',async()=>{
  const c=new EffectCache(), {signal}=new AbortController();
  const keys=['glock','usps','step','awp'];
  const load=(batch,decode)=>c.load(keys,async()=>batch,decode,()=>{},signal,pin);
  const full=async()=>({length:2**21,numberOfChannels:2});
  await load({glock:pcm,usps:pcm,step:pcm},full);
  const old=c.samples.get('step');
  await load({step:pcm,awp:pcm},full);
  assert.notEqual(c.samples.get('step'),old);
  assert.deepEqual([...c.samples.keys()],keys.slice(0,3));
  c.clear();
  const wav={pcm:Buffer.alloc(4<<20).toString('base64')};
  await load({glock:wav,usps:wav,step:wav},async data=>{
    structuredClone(data,{transfer:[data]}); // decodeAudioData detaches the input.
    return sample('ok');
  });
  let calls=0;
  await load({awp:pcm},async()=>{calls++;return sample('over')});
  assert.equal(calls,0);
  assert.deepEqual([...c.samples.keys()],keys.slice(0,3));
  await load({glock:pcm,awp:pcm},async()=>sample('fits'));
  assert.equal(c.samples.get('awp').id,'fits');
});

test('published WAV joins the pinned initial read, skips duplicates and never starts an audio session',async()=>{
  const c=new EffectCache(), {signal}=new AbortController();
  const reads=[],keys=['glock','usps','step'], initial=Promise.withResolvers();
  const load=(key,opening=signal,mapKey=pin)=>c.load(keys,async wanted=>{
    reads.push(wanted);
    if(wanted.length>1)return initial.promise;
    return Object.fromEntries(wanted.map(k=>[k,pcm]));
  },async()=>sample('ok'),()=>{},opening,mapKey,key);
  await load('glock');
  assert.deepEqual(reads,[]);
  const start=load(), first=load('glock'), step=load('step'), duplicate=load('step');
  initial.resolve({glock:pcm,usps:'missing',step:'missing'});
  await Promise.all([start,first,step,duplicate]);
  await load('usps',new AbortController().signal);
  await load('usps',signal,pin+'-r1');
  await load('other');
  assert.deepEqual(reads,[keys,['step']]);
  assert.deepEqual([...c.samples.keys()],['glock','step']);
  await load('usps');
  assert.deepEqual(reads.at(-1),['usps']);
  assert.equal(c.samples.size,3);
});

test('mute or replay reset cancels decoding and queued publications without leaking a stale sample',async()=>{
  for(const reset of ['mute','replay']){
    const c=new EffectCache(), opening=new AbortController(), begun=Promise.withResolvers(), late=Promise.withResolvers();
    const reads=[],reports=[];
    const load=key=>c.load(['step','usps'],async wanted=>{
      reads.push(wanted);
      return key?{[key]:pcm}:{};
    },()=>{begun.resolve();return late.promise},m=>reports.push(m),opening.signal,pin,key);
    await load();
    const active=load('step'), queued=load('usps');
    await begun.promise;
    if(reset==='mute')c.clear();else opening.abort();
    late.resolve(sample('old'));
    await Promise.all([active,queued,load('step')]);
    assert.deepEqual(reads,[['step','usps'],['step']]);
    assert.equal(reports.length,1);
    assert.equal(c.samples.size,0);
  }
});

test('an incremental cache read cannot extend the original key or PCM budgets',async()=>{
  const c=new EffectCache(), {signal}=new AbortController();
  const keys=Array.from({length:33},(_,i)=>'k'+i), reads=[];
  const load=key=>c.load(keys,async wanted=>{
    reads.push(wanted);
    return key?{[key]:pcm}:{k0:pcm,k1:pcm,k2:pcm};
  },async()=>({length:2**21,numberOfChannels:2}),()=>{},signal,pin,key);
  await load();
  await load('k3');
  await load('k32');
  assert.deepEqual(reads,[keys.slice(0,32),['k3']]);
  assert.deepEqual([...c.samples.keys()],keys.slice(0,3));
});

test('an omitted WAV is unknown, not corrupt, and diagnostics follow the active source',async()=>{
  const cache=new EffectCache(), opening=new AbortController(), wav={pcm:'AA=='};
  const decode=async()=>({length:1,numberOfChannels:1});
  let summary;
  const load=batch=>cache.load(['step','usps','usp','glock'],async()=>batch,decode,
    msg=>summary=msg,opening.signal,'v4-'+'a'.repeat(20));
  await load({step:wav,usps:'missing',usp:'unsupported',glock:'corrupt'});
  assert.match(cache.describe('step',false),/поверхность неизвестна/);
  assert.match(cache.describe('usps',false),/нет в кэше · без звука/);
  assert.match(cache.describe('usp',false),/не поддерживается/);
  assert.match(cache.describe('glock',false),/повреждённый WAV/);
  await load({usps:wav,usp:wav,glock:wav});
  assert.match(summary,/повреждены: 0 .*без ответа: 1/);
  assert.match(cache.describe('step',false),/прежний WAV из памяти .нет ключа в ответе/);
  assert.match(cache.describe(effectKey('weapon_usp_silencer'),false),/глушитель не подтверждён/);
  assert.match(cache.describe(effectKey('USP'),false),/глушитель не подтверждён/);
  assert.equal(cache.describe(effectKey('Glock-18'),true),'ручной WAV · источник не проверен');
  await load({step:wav});
  assert.doesNotMatch(cache.describe('step',false),/прежний/);
  opening.abort();
  assert.equal(cache.describe('step',false),'WAV не загружен');
  assert.equal(cache.describe('usp',false),'WAV не загружен');
});

test('extraction tags stay with the decoded WAV and never identify a shot or surface in the DEM',async()=>{
  const cache=new EffectCache(), opening=new AbortController();
  const wav=source=>({pcm:'AA==',source});
  const load=batch=>cache.load(['step','usps','usp','glock'],async()=>batch,
    async()=>({length:1,numberOfChannels:1}),()=>{},opening.signal,'v4-'+'b'.repeat(20));
  await load({step:wav('representative'),usps:wav('usp_03'),usp:wav('usp_unsilenced_01'),glock:wav('glock_02')});
  assert.match(cache.describe('usps',false),/usp_03, глушитель в матче не подтверждён/);
  assert.match(cache.describe('usp',false),/usp_unsilenced_01/);
  assert.match(cache.describe('step',false),/из VPK · пример шага, поверхность неизвестна/);
  assert.match(cache.describe('glock',false),/glock_02, вариант в матче неизвестен/);
  assert.doesNotMatch(cache.describe('glock',true),/VPK/);
  await load({glock:'limit',usps:wav('usp_unsilenced_01'),usp:wav('usp_03'),step:wav('/private/file')});
  assert.match(cache.describe('glock',false),/прежний WAV.*glock_02/);
  for(const key of ['usps','usp','step'])assert.doesNotMatch(cache.describe(key,false),/VPK|private/);
  await load({glock:wav()});
  assert.doesNotMatch(cache.describe('glock',false),/VPK/);
});

test('step stereo follows interpolated camera yaw across zero, not the preceding sample',()=>{
  const round={startTick:80,endTick:160};
  const pose={tick:100,team:2,steamId:1n,x:0,y:0,z:10,yaw:340,isAlive:true};
  const frames=[pose,{...pose,tick:104,yaw:20,x:4}];
  const event={kind:'step',player:2n,tick:103,x:903,y:0,z:10};
  const atEvent=radarFrameAt(frames,event.tick,80,160,64);
  const mix=stepMix(event,1n,atEvent,round,64);
  assert.ok(stepMix(event,1n,pose,round,64).pan<0);
  assert.ok(Math.abs(mix.pan-Math.sin(Math.PI/18))<1e-10);
  assert.equal(mix.attenuation,.5);
  assert.deepEqual(stepMix({...event,player:1n},1n,atEvent,round,64),{pan:0,attenuation:1});
});

test('step distance uses recorded height without assigning a floor, missing height keeps XY',()=>{
  const frame={tick:10,team:3,steamId:1n,x:0,y:0,z:100,yaw:0,isAlive:true};
  const [step]=eventCues({noises:[{tick:10,steamId:2n,noiseType:'footstep',x:0,y:300,z:500}],bombs:[],nades:[]});
  const mix=e=>stepMix(e,1n,frame,{startTick:1,endTick:11},64);
  assert.equal(step.z,500);
  assert.deepEqual(mix(step),{pan:-1,attenuation:1/(1+500/900)});
  assert.deepEqual(mix({...step,z:undefined}),{pan:-1,attenuation:1/(1+300/900)});
  assert.deepEqual(mix({...step,y:0}),{pan:0,attenuation:1/(1+400/900)});
});

test('no full-volume fallback for missing, wrong, dead or prior-round step listeners',()=>{
  const frame={tick:99,team:2,steamId:1n,x:0,y:0,z:0,yaw:0,isAlive:true};
  const event={kind:'step',tick:100,player:2n,x:110,y:0,z:0};
  const mix=(listener,death,startTick=90)=>stepMix(event,1n,listener,{startTick,endTick:110},64,death);
  for(const change of [{steamId:2n},{team:0},{tick:101},{tick:89},{isAlive:false},{yaw:NaN}]){
    assert.equal(mix({...frame,...change}),null);
  }
  assert.equal(mix(null),null);
  assert.equal(mix(frame,100),null);
  assert.equal(mix(frame,98),null);
  assert.equal(mix({...frame,tick:83},undefined,80),null);
  assert.ok(mix(frame,89));
  assert.ok(mix(frame,101));
});
