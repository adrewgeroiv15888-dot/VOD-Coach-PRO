import test from 'node:test';
import assert from 'node:assert/strict';
import {hudTimeline} from '../src/lib/replay/hud-clock.ts';

const round={roundNumber:40,startTick:10,freezetimeEndTick:60,endTick:5000,winnerTeam:3};
const next={roundNumber:41,startTick:5001,freezetimeEndTick:5100,endTick:6000};
const events=[[100,'plant_begin'],[150,'plant_aborted'],[200,'plant_begin'],[250,'planted'],
  [510,'defuse_start'],[550,'defuse_aborted'],[4700,'defuse_start'],[4900,'defused']]
  .map(([tick,eventType])=>({tick,eventType}));

test('HUD follows frame anchors across pause, reverse seek, freeze, C4 and OT',()=>{
  const at=hudTimeline([next,round],[...events].reverse(),50);
  for(const [tick,phase,time] of [
    [9,'unknown','--:--'],[10,'buy','BUY'],[60,'play','+00:00'],[100,'planting','—'],
    [150,'play','+00:01'],[249.99,'planting','—'],[250,'planted','+00:00'],
    [510,'defusing','+00:05'],[550,'planted','+00:06'],[4500,'planted','+01:25'],
    [4900,'defused','—'],[5000,'end','—'],[5001,'buy','BUY'],[5150,'play','+00:01'],
    [510,'defusing','+00:05'],[510,'defusing','+00:05'],[99,'play','+00:00']
  ]){
    const value=at(tick);
    assert.deepEqual([value.clock.phase,value.clock.time],[phase,time],String(tick));
    if(tick>=10)assert.equal(value.round,tick<5001?round:next);
  }
});

test('missing anchors, invalid rates, first frame and isolated attempts never invent a clock',()=>{
  for(const freezetimeEndTick of [undefined,0,-1,10,5000,Infinity]){
    const at=hudTimeline([{...round,freezetimeEndTick}],events,50);
    assert.equal(at(70).clock.time,'--:--');
    assert.equal(at(300).clock.time,'+00:01');
  }
  for(const rate of [undefined,0,-5,Infinity,NaN]){
    const at=hudTimeline([round],events,rate);
    assert.equal(at(300).clock.time,'--:--');
    assert.equal(at(4900).clock.phase,'defused');
  }
  for(const endTick of [0,-5,undefined])assert.equal(hudTimeline([{...round,endTick}],events,50)(300).clock.phase,'unknown');
  const at=hudTimeline([{...round,startTick:0}],[
    ...[-1,0,NaN,5001].map(tick=>({tick,eventType:'planted'})),...events.slice(4,6)],50);
  assert.equal(at(0).clock.phase,'buy');
  assert.equal(at(200).clock.phase,'play');
  assert.equal(at(510).clock.time,'--:--');
  assert.equal(at(550).clock.phase,'unknown');
  assert.equal(at(-1).clock.phase,'unknown');
});

test('no expiry from defaults, no inferred win, overlap uses new round, no cross-replay state',()=>{
  const r={...round,endTick:10000};
  const at=hudTimeline([r],[{tick:10000,eventType:'exploded'}],64);
  assert.equal(at(9020).clock.time,'+02:20');
  assert.equal(at(10000).clock.phase,'exploded');
  assert.equal(at(10001).clock.phase,'end');
  assert.equal(hudTimeline([r,next],events,64)(5001).clock.phase,'buy');
  assert.equal(hudTimeline([round],[],64)(4900).clock.phase,'play');
  assert.equal(hudTimeline([],events,64)(4900).clock.phase,'unknown');
});

import {matchClock} from '../src/lib/replay/hud-clock.ts';
test('only live presentation estimates regulation time, never an outcome',()=>{
  const at=hudTimeline([{...round,endTick:9000}],[],50);
  assert.equal(matchClock(at(60).clock).time,'≈1:55');
  assert.equal(matchClock(at(60+115*50).clock).time,'+01:55');
  const planted=hudTimeline([round],events,50)(250).clock;
  assert.equal(matchClock(planted),planted);
});

import {teamTag} from '../src/lib/replay/hud.ts';
test('game POV tags only live focus teammates on the current side',()=>{
  const pov={team:3,isAlive:true};
  assert.equal(teamTag(false,undefined,3),false);
  assert.equal(teamTag(false,pov,3),true);
  assert.equal(teamTag(true,pov,3),false);
  assert.equal(teamTag(false,pov,2),false);
  pov.team=2;
  assert.equal(teamTag(false,pov,2),true);
  assert.equal(teamTag(false,pov,3),false);
  assert.equal(teamTag(false,{...pov,isAlive:false},2),false);
  assert.equal(teamTag(false,{...pov,team:0},0),false);
});
