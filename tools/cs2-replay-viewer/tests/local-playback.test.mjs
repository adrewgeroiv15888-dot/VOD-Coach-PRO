import test from 'node:test';
import assert from 'node:assert/strict';
import {mountPlayback} from '../local-import/playback.mjs';

function fixture(rate=64,Live,steps){
  const play={},seek={value:1000},speed={value:'1'},pending=new Map(),draws=[];
  let now=0,id=0;
  const clock={
    performance:{now:()=>now},
    requestAnimationFrame(fn){pending.set(id,fn);return id++},
    cancelAnimationFrame(key){pending.delete(key)}
  };
  const stop=mountPlayback({steps,play,seek,speed,draw:()=>draws.push(+seek.value),
    round:()=>({Start:800,End:3000,Live}),rate:()=>rate},clock);
  return {play,seek,stop,pending,draws,
    change(value){speed.value=String(value);speed.onchange()},
    wait(ms){now+=ms},
    frame(ms){
      now+=ms;
      assert.equal(pending.size,1);
      const [[key,fn]]=pending;
      pending.delete(key);fn(now);
    }};
}

test('six playback rates follow elapsed time despite irregular frame delivery',()=>{
  for(const rate of [64,128])for(const speed of [0.5,1,1.5,2,4,8]){
    const c=fixture(rate);
    c.change(speed);c.play.onclick();
    c.frame(7);c.frame(128);c.frame(865);
    assert.equal(c.seek.value,1000+rate*speed);
    c.stop();
    assert.equal(c.pending.size,0);
  }
});

test('a speed change and pause between frames account for time at the old speed',()=>{
  const c=fixture();
  c.play.onclick();c.frame(100);c.wait(25);c.change(2);
  assert.equal(c.seek.value,1008);
  c.frame(125);assert.equal(c.seek.value,1024);
  c.wait(125);c.play.onclick();
  assert.equal(c.seek.value,1040);
  assert.equal(c.pending.size,0);
  c.wait(5000);c.change(1.5);c.play.onclick();c.frame(500);
  assert.equal(c.seek.value,1088);
});

test('fractional ticks survive speed changes and pauses but not a manual seek',()=>{
  const c=fixture();
  c.play.onclick();c.wait(10);c.change(2);c.wait(2);c.play.onclick();
  assert.equal(c.seek.value,1000); // 0.896 tick elapsed
  c.wait(300);c.play.onclick();c.frame(1);
  assert.equal(c.seek.value,1001);
  c.wait(6);c.seek.value=1234;c.seek.oninput();
  assert.equal(c.pending.size,0);
  assert.equal(c.draws.at(-1),1234);
  c.play.onclick();c.frame(2);
  assert.equal(c.seek.value,1234);
});

test('end clamps once, speed changes cannot restart playback, play restarts at round start',()=>{
  for(const action of ['frame','pause','speed']){
    const c=fixture();
    c.seek.value=2999;c.change(8);c.play.onclick();c.wait(50);
    if(action==='frame')c.frame(0);
    if(action==='pause')c.play.onclick();
    if(action==='speed')c.change(4);
    assert.deepEqual(c.draws,[3000]);
    assert.equal(c.play.textContent,'Пуск');
    c.change(1);assert.equal(c.pending.size,0);
    c.play.onclick();c.frame(0);
    assert.equal(c.seek.value,800);
  }
});

test('repeat starts at the recorded end of buy, unknown boundaries retain the recording',()=>{
  for(const [live,start] of [[964,964],[0,800],[undefined,800],[800,800],[3000,800]]){
    const c=fixture(64,live);
    c.seek.value=3000;c.play.onclick();c.frame(0);
    assert.equal(c.seek.value,start);
    c.frame(250);c.change(2);c.frame(250);
    assert.equal(c.seek.value,start+48);
  }
});

test('audio advances only in fresh playback intervals and never catches up after a stall',()=>{
  const calls=[];
  const c=fixture(64,900,{play:(a,b)=>calls.push([a,b]),cut:()=>calls.push('cut')});
  c.play.onclick();c.frame(16);c.frame(500);c.frame(16);c.change(2);c.frame(16);c.play.onclick();
  c.seek.value=1200;c.seek.oninput();c.play.onclick();c.frame(16);
  assert.deepEqual(calls,[[1000,1001],'cut',[1033,1034],'cut',[1034,1036],'cut','cut',[1200,1202]]);
});

test('camera sample receives only changed playback frames, never manual repaints',()=>{
  let now=0,step,measured=0,manual=0,stopped=0;
  const play={},seek={value:20},speed={value:'1'};
  const clock={performance:{now:()=>now},requestAnimationFrame(fn){step=fn;return 1},cancelAnimationFrame(){step=null}};
  mountPlayback({play,seek,speed,round:()=>({Start:0,Live:20,End:100}),rate:()=>64,
    draw:()=>manual++,frameDraw:()=>measured++,onStop:()=>stopped++},clock);
  play.onclick();
  step(now=5);step(now=20);step(now=22);
  assert.equal(measured,1);
  speed.value='2';now=50;speed.onchange();
  now=100;play.onclick();
  seek.value=28;seek.oninput();
  assert.deepEqual([measured,manual,stopped,step],[1,3,2,null]);
});
