import {firstCueAfter,stepMix} from '../src/lib/replay/effects.ts';
import {latestFrameIndex} from '../src/lib/replay/index.ts';
import {playbackStart} from './timeline.mjs';

function position({x,y,z}){
  return [x,y,z].every(v=>Number.isFinite(v)&&Math.abs(v)<=1e6)&&(x!==0||y!==0||z!==0);
}

// Direct Go projection only. Each 17-byte record binds the event's original
// float32 XYZ to its tick and local slot, independent of frame sorting.
export function stepIndex(encoded,count){
  if(typeof encoded!=='string'||encoded.length>Math.ceil(8192*17/3)*4)return [];
  let bytes;
  try{bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0))}catch{return []}
  if(bytes.length%17||bytes.length>8192*17)return [];
  const view=new DataView(bytes.buffer),unique=new Map();
  for(let i=0;i<bytes.length;i+=17){
    const tick=view.getUint32(i,true),player=bytes[i+4];
    if(!tick||!player||player>count)return [];
    const event={tick,player,kind:'step',x:view.getFloat32(i+5,true),
      y:view.getFloat32(i+9,true),z:view.getFloat32(i+13,true)};
    const key=tick*65+player;
    unique.set(key,!unique.has(key)&&position(event)?event:null);
  }
  return [...unique.values()].filter(Boolean).sort((a,b)=>a.tick-b.tick);
}

export function listenerSteps(events,round,samples,rows,kills,id,rate){
  const frames=samples.get(id),startTick=playbackStart(round),endTick=round.End;
  if(!frames?.length||!rows[id-1]?.side)return [];
  const dead=new Map(),mixes=[];
  for(const k of kills)if(k.tick>=round.Start&&k.tick<=endTick)
    dead.set(k.victim,Math.min(k.tick,dead.get(k.victim)??Infinity));
  for(let i=firstCueAfter(events,startTick);i<events.length;i++){
    const event=events[i],{tick,player}=event;
    if(tick>=endTick)break;
    if(dead.get(player)<=tick||dead.get(id)<=tick||
       !rows[player-1]?.at(tick)?.alive||!rows[id-1].at(tick)?.alive)continue;
    const f=frames[latestFrameIndex(frames,tick)],own=player===id;
    // A self event is already centred. Never approximate another player's
    // direction from an earlier (or future) listener frame.
    if(!f||!position(f)||(!own&&f.tick!==tick))continue;
    const mix=stepMix(event,id,{...f,steamId:id},{startTick,endTick},rate,dead.get(id));
    if(mix)mixes.push({tick,own,...mix});
  }
  return mixes;
}

export function crossing(list,from,to){
  if(!list||to<=from)return [];
  const end=firstCueAfter(list,to),begin=Math.max(firstCueAfter(list,from),end-32);
  return list.slice(begin,end).reverse().sort((a,b)=>Number(b.own)-Number(a.own)).slice(0,3);
}

export function mountSteps(el){
  const button=el('stepToggle'),volume=el('stepVolume'),status=el('stepState');
  let since=0,ctx,gain,buffer,sample,list,enabled=false,generation=0;
  const live=new Set();
  function cut(){
    since=performance.now();
    for(const node of live){node.stop();node.disconnect()}
    live.clear();
  }
  function update(){
    button.disabled=!sample||!list?.length;
    button.textContent=enabled?'Выключить шаги':'Включить шаги';
    button.setAttribute('aria-pressed',String(enabled));
    status.textContent=!list?.length?'Нет подтверждённых шагов для этого игрока в раунде':!sample?'Нет проверенного звука шага в ZQA':
      'От лица игрока · типовой шаг · стены и покрытие не учтены';
    el('stepLevel').textContent=volume.value+'%';
  }
  function disable(){
    generation++;enabled=false;cut();
    ctx?.close().catch(()=>{});ctx=gain=buffer=null;
    update();
  }
  function select(events){
    cut();list=events;
    if(!list?.length)disable();else update();
  }
  function bind(data){
    sample=data;disable();
  }
  button.onclick=async()=>{
    if(ctx){disable();return}
    if(button.disabled)return;
    const n=++generation;
    try{
      ctx=new AudioContext();
      const {channels,rate,pcm}=sample;
      buffer=ctx.createBuffer(1,pcm.byteLength/(2*channels),rate);
      const dst=buffer.getChannelData(0);
      for(let c=0;c<channels;c++){
        for(let i=0;i<dst.length;i++)dst[i]+=pcm.getInt16(2*(i*channels+c),true)/(32768*channels);
      }
      gain=ctx.createGain();gain.channelCount=2;gain.channelCountMode='explicit';
      gain.gain.value=+volume.value/100;gain.connect(ctx.destination);
      await ctx.resume();
      if(n!==generation)return;
      if(ctx.state!=='running')throw Error();
      since=performance.now();enabled=true;update();
    }catch{
      if(n===generation){disable();status.textContent='Браузер не включил звук'}
    }
  };
  volume.oninput=()=>{
    if(gain)gain.gain.value=+volume.value/100;
    cut();
    update();
  };
  function play(from,to,tick,now,msPerTick){
    if(!enabled||ctx.state!=='running'||!+volume.value||live.size>=3)return;
    for(const event of crossing(list,from,to)){
      if(live.size>=3||(!event.own&&live.size>=2))break; // reserve the last voice for self
      const when=now-(tick-event.tick)*msPerTick;
      if(when<since||performance.now()-when>100)continue;
      const node=ctx.createBufferSource();
      node.buffer=buffer;
      let level,pan;
      if(event.own)node.connect(gain);
      else{
        level=ctx.createGain();level.gain.value=event.attenuation;
        pan=ctx.createStereoPanner();pan.pan.value=event.pan;
        node.connect(level);level.connect(pan);pan.connect(gain);
      }
      live.add(node);
      node.onended=()=>{node.disconnect();level?.disconnect();pan?.disconnect();live.delete(node)};
      node.start();
    }
  }
  document.addEventListener('visibilitychange',()=>{if(document.hidden)disable()});
  update();
  return {bind,select,cut,play,disable};
}
