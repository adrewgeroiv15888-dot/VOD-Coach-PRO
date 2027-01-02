import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import {runInNewContext} from 'node:vm';
import {FrameProfile} from '../src/lib/renderer/profile.ts';
import {heading,copyReport} from '../frontend/src/measurement.ts';

function fixture(t) {
  t.mock.timers.enable({apis:['setTimeout']});
  let now=0;
  t.mock.method(performance,'now',()=>now);
  const p=new FrameProfile(), reports=[];
  const start=()=>p.start((...result)=>reports.push(result));
  const frame=(at,clip='')=>p.submitted(now=at,2,true,clip);
  const end=()=>{now=10000;t.mock.timers.tick(now)};
  return {p,reports,start,frame,end};
}

test('wall deadline, actual submissions only, separate intervals, clip whitelist', t=>{
  const {p,reports,start,frame,end}=fixture(t);
  frame(0);
  assert.equal(p.measuring,false);
  start();
  for(let i=1;i<=499;i++) frame(i*20,i===1?'reload':'private-path');
  p.record(9990,true);
  end();
  assert.equal(p.measuring,false);
  assert.equal(reports[0][0],'Завершено');
  assert.match(reports[0][1],/кадров 499 · интервалов 498/);
  assert.match(reports[0][1],/20.0\/20.0 · CPU отправка 2.0\/2.0/);
  assert.match(reports[0][1],/reload/);
  assert.doesNotMatch(reports[0][1],/private/);
});

test('cap cancels timer and no frames after deadline enter a sparse run',t=>{
  const {reports,start,frame,end}=fixture(t);
  start();
  for(let i=1;i<=1001;i++)frame(i);
  end();
  assert.equal(reports.length,1);
  assert.equal(reports[0][0],'Лимит 1000 кадров');
  start();
  frame(10001);
  frame(20000);
  assert.equal(reports[1][0],'Недостаточно кадров · несопоставимо');
  assert.match(reports[1][1],/кадров 1 · интервалов 0/);
});

test('interruptions discard deadline and subsequent runs are independent',t=>{
  const {p,reports,start,frame,end}=fixture(t);
  for(const reason of ['пауза','графика','переход','окно скрыто','загрузка ресурсов','камера','игрок','скорость','раунд завершён']){
    start();
    if(reason==='пауза')p.record(0,false);
    else if(reason==='графика')p.reset();
    else p.interrupt(reason);
    assert.equal(reports.at(-1)[0],'Прервано · '+reason+' · несопоставимо');
  }
  start();frame(100);end();
  assert.equal(reports.length,10);
  assert.equal(reports.at(-1)[0],'Недостаточно кадров · несопоставимо');
});

test('viewer click closes modal, never copies live HUD or arbitrary header, A→B clears text', t=>{
  const {p,frame}=fixture(t);
  const main=readFileSync(new URL('../frontend/src/main.ts',import.meta.url),'utf8');
  const nodes={}, $=id=>nodes[id]??={};
  const calls=[], secret='https://private/76561198000000000';
  const ctx={viewerVersion:"0.1.0",canvas:{focus(){}},$,heading,copyReport,controls:{},loading:{hidden:true},foreground:true,document:{},loadFailed:false,
    effectChoice:{options:[{value:secret},{value:'step',text:secret}]},
    audioEnabled:true,audio:{state:'running'},samples:new Map([[secret,{}]]),
    cachedEffects:{samples:new Map(),describe:key=>key+' test'},wavRead:'—',startedEffects:0,
    plan:{snapshot:()=>''},mapStatus:'',agentSource:'—',playbackSample:{text:()=>''},
    scene:{portableModels:()=>'',profile:p,viewModel:{},sampleContext:()=> 'software',sampleEnd:()=> 'calls 1',
      hudAt:()=>({round:{roundNumber:20,endTick:999},clock:{label:'play',time:'00:05'}})},
    replay:{header:{mapName:secret},players:[{steamId:5n,name:secret}]},currentTick:100,
    quality:{value:'compact'},speed:1,clip:null,maxTick:999,selectedPlayer:5n,
    framesByPlayer:new Map(),tickRate:64,hudFrameAt:()=>({team:2}),playing:false,graphics:{close:()=>calls.push('close')}};
  $('graphics-info').textContent=secret;
  $('play').click=()=>calls.push('play');
  ctx.window={clearTimeout,setTimeout};
  ctx.scene.stopComparison=()=>{};
  $('camera-result').close=()=>{};
  const reset=runInNewContext(stripTypeScriptTypes(main.slice(main.indexOf('let pbVersion:'),main.indexOf('function showCounters()')))+'\nresetMeasurement',ctx);
  Object.assign($('support-data'),{focus(){},select(){}});
  $('copy-support').onclick();
  assert.match($('support-data').value,/step · step test/);
  assert.doesNotMatch($('support-data').value,/private|765611/);
  assert.deepEqual(calls,[]);
  $('measure').onclick();
  assert.deepEqual(calls,['close','play']);
  frame(50);p.record(0,false);
  const report=$('measure-report');
  assert.match(report.value,/#1 T/);
  assert.doesNotMatch(report.value,/private|765611/);
  $('measure').onclick();
  $('camera-report').value='prior';
  reset();
  t.mock.timers.tick(10000);
  assert.equal($('camera-report').value,'');
  assert.equal($('camera-open').disabled,true);
  assert.equal(report.value,'');
  assert.equal($('copy-report').disabled,true);
  assert.match($('measure-note').textContent,/смена повтора/);
});
