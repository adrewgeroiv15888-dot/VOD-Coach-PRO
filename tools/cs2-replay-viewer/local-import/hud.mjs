import {deathPoint} from '../frontend/src/death-timing.ts';
import {anchorLabel,playbackStart} from './timeline.mjs';
import {hudTimeline} from '../src/lib/replay/hud-clock.ts';

function remaining(ticks,rate){
  const n=Math.ceil(ticks/rate);
  return rate>0&&Number.isSafeInteger(n)&&n>=0&&n<6000?
    Math.floor(n/60)+':'+String(n%60).padStart(2,'0'):'—';
}

export function roundHud(rounds,players,events,rate){
  const roster=players.map((p,i)=>p.Name?.trim()||'№'+(i+1));
  const name=id=>roster[id-1]||'—';
  const timeline=hudTimeline(rounds.map(r=>({startTick:r.Start,endTick:r.End,freezetimeEndTick:r.Live})),events?.bombs||[],rate);
  const kills=(events?.kills||[]).filter(k=>k.tick>0).sort((a,b)=>a.tick-b.tick);
  return (round,tick,slot,hp)=>{
    const {clock,round:entry}=timeline(tick);
    let time='Фаза неизвестна';
    if(entry?.startTick===round.Start){
      if(clock.phase==='buy')time='Заморозка · '+remaining(round.Live-tick,rate);
      else if(clock.phase==='play')time='До конца фрагмента · '+remaining(round.End-tick,rate);
      else if(clock.phase==='defusing'&&clock.time.startsWith('+'))time='Разминирование · от установки C4 '+clock.time;
      else if(clock.phase==='end')time='Конец фрагмента';
      else if(clock.phase!=='unknown')time=clock.label+(clock.time.startsWith('+')?' '+clock.time:'');
    }
    let lo=0,hi=kills.length;
    while(lo<hi){
      const mid=(lo+hi)>>>1;
      if(kills[mid].tick<=tick)lo=mid+1;else hi=mid;
    }
    const feed=[];
    for(let i=lo-1;i>=0&&feed.length<5;i--){
      const k=kills[i];
      if(k.tick<playbackStart(round)||tick-k.tick>=rate*6)break;
      feed.push([name(k.by),name(k.victim)]);
    }
    const selected=name(slot)+(Number.isInteger(hp)&&hp>0&&hp<=100?' · '+hp+' HP':'');
    return {time,selected,feed};
  };
}

export function paintHud(time,player,list,state){
  if(time.textContent!==state.time)time.textContent=state.time;
  if(player.textContent!==state.selected)player.textContent=state.selected;
  const key=JSON.stringify(state.feed);
  if(list.dataset.key===key)return;
  list.dataset.key=key;
  list.replaceChildren(...state.feed.map(pair=>{
    const row=document.createElement('div');
    for(const text of pair){
      const label=document.createElement('bdi');
      label.textContent=label.title=text;
      row.append(label);
    }
    return row;
  }));
}

export function mountDeath(button,model,players,jump){
  const names=players.map(p=>p.Name?.trim());
  const name=id=>{
    const value=names[id-1];
    if(!value)return '№'+id;
    return names.indexOf(value)===names.lastIndexOf(value)?value:value+' (№'+id+')';
  };
  let previous,layer,cross;
  return (event,index,radar)=>{
    if(previous===event&&layer===radar)return cross;
    previous=event;layer=radar;cross=null;
    button.hidden=!event;
    button.onclick=null;
    button.textContent='';
    delete button.dataset.tick;
    if(!event)return null;
    const bounds=radar?.bounds;
    if(bounds&&deathPoint(event,{pos_x:bounds.left,pos_y:bounds.top,scale:(bounds.right-bounds.left)/1024})){
      cross={x:event.victimX,y:event.victimY};
    }
    const {by,victim,tick}=event;
    const actor=Number.isSafeInteger(by)&&by>0&&by<=players.length&&by!==victim?
      'Убил '+name(by):'Соперник не указан';
    const clock=anchorLabel(button,model,index,tick,(i,t)=>jump(i,t));
    button.textContent='R'+model.rounds[index].Number+' · '+clock+' · '+name(victim)+' погиб · '+actor+
      (cross?' · × на радаре':' · Без отметки места')+' · К моменту гибели в 2D';
    return cross;
  };
}
