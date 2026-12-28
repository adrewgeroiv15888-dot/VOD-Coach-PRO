import test from 'node:test';
import assert from 'node:assert/strict';
import {eventCues, firstCueAfter, effectKey} from '../src/lib/replay/effects.ts';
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

test('static idle and missing or expired clips survive switching, reload and backward seek',()=>{
  const idle={duration:0}, clips={idle,draw:{duration:1},shoot1:{duration:.7},reload:{duration:2.2}};
  assert.equal(clipAt(clips,1,.2,.1,Infinity)[0],'draw');
  assert.equal(clipAt(clips,2,.1,.2,Infinity)[0],'shoot1');
  assert.equal(clipAt(clips,3,1,1,.2)[0],'reload');
  assert.equal(clipAt(clips,6,2,2,3)[0],'idle');
  assert.equal(clipAt(clips,2,.1,.2,Infinity)[0],'shoot1');
  assert.equal(clipAt({idle},2,.1,.2,.1)[0],'idle');
});
