import {desktopBombClock} from '../src/lib/replay/hud-clock.ts';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import {runInNewContext} from 'node:vm';
import {replayTarget} from '../frontend/src/replay-command.ts';

const source=readFileSync(new URL('../frontend/src/main.ts',import.meta.url),'utf8');
const handler=stripTypeScriptTypes(source.slice(source.indexOf("window.addEventListener('message'"),
  source.indexOf("document.addEventListener('visibilitychange'")));
const participant=stripTypeScriptTypes(source.slice(source.indexOf("function currentParticipant("),
  source.indexOf("function selectPlayer(")));
const target={round:'41',tick:'300',speed:'2',player:'42',start:'120',end:'480'};
function viewer(){
  const events={},ack=[],controls={speed:{},play:{click(){ctx.playing=true}}};
  const parent={postMessage:d=>ack.push(d)};
  const ctx={replayTarget,desktopBombClock,desktopClock:null,window:{parent,addEventListener:(k,fn)=>events[k]=fn},
    document:{hidden:false},location:{origin:'http://local'},session:'7',matchId:'A',lastCommand:0,
    bridgeReady:true,foreground:true,status:{},span:{},clip:null,audioCursor:0,speed:1,
    selectedPlayer:null,activeRound:41,currentTick:100,framesByPlayer:new Map([[42n,[]],[43n,[]]]),replay:{players:[{steamId:42n},{steamId:43n}],bombs:[],header:{tickRate:64},rounds:[{roundNumber:41,startTick:100,endTick:900}]},
    $:id=>controls[id],pausePlayback:()=>ctx.playing=false,setTick:t=>ctx.currentTick=ctx.tick=t,
    selectPlayer:id=>ctx.selectedPlayer=ctx.player=id,updateBroadcastHud(){},setVisible:visible=>ctx.visible=visible};
  runInNewContext(participant+handler,ctx);
  const send=(seq,data={},event={})=>events.message({origin:ctx.location.origin,source:parent,
    data:{type:'replay-seek',session:'7',matchId:'A',seq,target,...data},...event});
  return {ctx,send,ack};
}

test('loaded viewer seeks repeatedly without loading a replay, and normal mode releases clip',()=>{
  const {ctx,send,ack}=viewer();
  send(1);
  assert.equal(typeof ctx.desktopClock,"function");
  assert.deepEqual([ctx.player,ctx.speed,ctx.tick,ctx.clip.event,ctx.playing],[42n,2,120,300,true]);
  send(2,{target:{...target,anchor:'1'}});
  assert.equal(ctx.tick,300);assert.equal(ctx.playing,false);
  send(3,{target:null});
  assert.deepEqual([ctx.clip,ctx.span,ctx.tick,ctx.player,ctx.speed],[null,null,300,42n,2]);
  send(4,{target:{round:'41',tick:'750',speed:'0.5',focus:'43',resume:'1'}});
  assert.deepEqual([ctx.tick,ctx.player,ctx.audioCursor,ctx.speed,ctx.playing],[750,43n,750,.5,true]);
  assert.deepEqual(ack.map(d=>[d.player,d.round,d.tick]),
    [['42',41,120],['42',41,300],['42',41,300],['43',41,750]]);
  assert.deepEqual(ack.map(d=>[d.seq,d.ok]),[[1,true],[2,true],[3,true],[4,true]]);
});

test('owner selection acknowledges only a unique roster participant with frames',()=>{
  const {ctx,send,ack}=viewer();
  send(1,{target:null,owner:'42'});
  assert.equal(ack.at(-1).player,'42');
  ctx.replay.players.push({steamId:42n});
  send(2,{target:null,owner:'42'});
  assert.equal(ack.at(-1).player,null);
  ctx.replay.players.pop();
  ctx.framesByPlayer.delete(42n);
  send(3,{target:null,owner:'42'});
  assert.equal(ack.at(-1).player,null);
});

test('wrong source, identity, generation, background, stale sequence and invalid seek',()=>{
  const {ctx,send,ack}=viewer();
  send(1,{}, {origin:'https://other.invalid'});
  send(1,{}, {source:{}});
  send(1,{session:'6'});send(1,{matchId:'B'});
  send(1,{type:'replay-visible',visible:false});send(1);
  assert.equal(ack.length,0);
  send(1,{type:'replay-visible',visible:true});send(3);send(2);send(3);
  assert.equal(ack.length,1);
  for(const [i,change] of [{player:'99'},{tick:'901'},{speed:'0'},{end:'299'},{round:'40'}].entries()){
    send(4+i,{target:{...target,...change}});
    assert.equal(ack.at(-1).ok,false);
    assert.equal(ctx.tick,120);
  }
});

test('pagehide suspends cached pages, releases requests, voices, audio and scene on unload',()=>{
  const teardown=stripTypeScriptTypes(source.slice(source.indexOf("window.addEventListener('pagehide'"),source.indexOf('let replay:')));
  const calls=[];
  let listener;
  const record=()=>calls.push('reset');
  runInNewContext(teardown,{window:{addEventListener:(_,fn)=>listener=fn},
    setVisible:on=>calls.push(on),actions:{reset:record},voice:{reset:record},muteEffects:record,
    audio:{close:()=>calls.push('audio')},scene:{dispose:()=>calls.push('scene')}});
  listener({persisted:true});
  assert.deepEqual(calls,[false]);
  listener({persisted:false});
  assert.deepEqual(calls,[false,false,'reset','reset','reset','audio','scene']);
});
