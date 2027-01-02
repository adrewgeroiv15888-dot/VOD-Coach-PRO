import {slotText} from './session-names.mjs';
import {playbackStart} from './timeline.mjs';
import {deathDisplayFrames,roundDeaths,visibleDeath} from '../frontend/src/death-timing.ts';
import {latestFrameIndex} from '../src/lib/replay/index.ts';

// Slot numbers are the only player identifiers in the browser projection.
// Check round ownership before trimming playback (including shared boundaries).
export function indexDeaths(rounds,players,kills){
  return roundDeaths({
    rounds:rounds.map(r=>({startTick:r.Start,endTick:r.End})),
    players:players.map((_,i)=>({steamId:i+1})),
    kills:kills.filter(k=>k.tick>0).map(k=>({...k,victimSteamId:k.victim,killerSteamId:k.by}))
  });
}

// Keep the original samples for analysis. As in the desktop display,
// only a unique death bracketed by close live/dead samples advances the marker.
export function roundRoster(round,samples,players,kills,rate,direct,index=indexDeaths([round],players,kills)){
  const start=playbackStart(round);
  const deaths=new Map(),events=[];
  const interval={startTick:start,endTick:round.End};
  const unique=index.get(round.Start);
  for(const k of kills){
    if(!Number.isSafeInteger(k.tick)||k.tick<=0||k.tick<start||k.tick>round.End||
       !Number.isSafeInteger(k.victim)||!samples.has(k.victim))continue;
    if(!deaths.has(k.victim))deaths.set(k.victim,[]);
    deaths.get(k.victim).push(k.tick);
    if(unique?.get(k.victim)?.tick===k.tick)events.push({tick:k.tick,victimSteamId:k.victim});
  }
  const frames=deathDisplayFrames({header:{tickRate:rate},kills:events,
    rounds:[interval]},samples);
  // Numbered slots are stable across switches, deaths, seeks and selections.
  return players.map((p,i)=>{
    const id=i+1,team=round.roster.get(id);
    const side=!round.conflicts.has(id)&&[2,3].includes(team)?team:0;
    const list=frames.get(id)||[],raw=samples.get(id)||[];
    const duplicates=new Set();
    for(let j=1;j<raw.length;j++)if(raw[j].tick===raw[j-1].tick)duplicates.add(raw[j].tick);
    const event=unique?.get(id);
    // A recorded event can outlast its samples. Never carry the notice
    // across a subsequent living frame, duplicate sample or side conflict.
    const conflict=event&&raw.find(f=>f.tick>=start&&(
      f.tick<event.tick?!f.isAlive:f.tick>event.tick&&f.isAlive));
    function deathAt(tick){
      if(!side||!event||event.tick<start||tick<event.tick||duplicates.has(event.tick)||
          (conflict&&conflict.tick<=tick))return null;
      const sample=list[latestFrameIndex(list,tick)];
      if(sample&&(duplicates.has(sample.tick)||sample.team!==side))return null;
      return visibleDeath(event,tick,interval,sample&&{steamId:id,tick:sample.tick,isAlive:sample.isAlive});
    }
    function at(tick){
      if(!side||tick<start||tick>round.End)return null;
      const f=list[latestFrameIndex(list,tick)];
      if(!f||f.tick<start||f.team!==side||duplicates.has(f.tick)||tick-f.tick>rate/4)return null;
      if(f.isAlive===false)return {alive:false};
      // Do not carry HP across an unconfirmed death or borrow a future sample.
      if(!f.isAlive||deaths.get(id)?.some(t=>f.tick<=t&&t<=tick))return null;
      const hp=direct&&Number.isInteger(f.health)&&f.health>0&&f.health<=100?f.health:null;
      return {alive:true,hp};
    }
    return {id,side,name:direct?p.Name?.trim()||'':'',direct,at,deathAt};
  });
}

export function mountRoster(el,who,rows){
  const doc=who.ownerDocument,buttons=[];
  for(const [side,key] of [[3,'ctRoster'],[2,'tRoster'],[0,'unknownRoster']]){
    const group=el(key),list=group.querySelector('div');
    list.replaceChildren();
    for(const row of rows){
      if(row.side!==side)continue;
      const button=doc.createElement('button'),name=doc.createElement('bdi'),status=doc.createElement('small');
      button.type='button';button.dataset.slot=row.id;
      slotText(name,'№'+row.id);
      button.append(name,status);
      button.onclick=()=>{who.value=String(row.id);who.dispatchEvent(new Event('change'))};
      list.append(button);
      buttons.push({row,button,status});
    }
    if(side===0)group.hidden=!list.childElementCount;
    else if(!list.childElementCount)list.textContent='Нет данных';
  }
  return tick=>{
    const alive=new Map();
    let selectedState=null,death=null;
    for(const {row,button,status} of buttons){
      const event=row.deathAt(tick);
      const state=event?{alive:false}:row.at(tick);
      if(row.id===+who.value){selectedState=state;death=event}
      if(state?.alive)alive.set(row.id,state.hp);
      const label=!state?'Неизвестно':!state.alive?'Погиб':
        state.hp?'Жив · '+state.hp+' HP':row.direct?'Жив · HP —':'Жив';
      if(status.textContent!==label){
        status.textContent=label;
        button.dataset.state=!state?'unknown':state.alive?'alive':'dead';
      }
      const selected=String(row.id===+who.value);
      if(button.getAttribute('aria-pressed')!==selected)button.setAttribute('aria-pressed',selected);
    }
    return {alive,selectedState,death};
  };
}
