// PB ticks are replay frames. Neither round duration nor the provenance of
// bombTimeSeconds is available. Never infer an expiry or a result from time.
type Round = {startTick:number; endTick:number; freezetimeEndTick?:number};
type Position = {x:number; y:number; z:number};
type Bomb = {tick:number; eventType:string} & Partial<Position>;
function plantPoint({x,y,z}:Bomb):Position|undefined {
  // The recorder stores the planter position. All-zero is also PB's missing value.
  if(x===undefined || y===undefined || z===undefined ||
     ![x,y,z].every(Number.isFinite) || (x===0 && y===0 && z===0))return undefined;
  return {x,y,z};
}
type Phase = 'unknown'|'buy'|'play'|'planting'|'planted'|'defusing'|'defused'|'exploded'|'end';
type State = {tick:number; phase:Phase; origin?:number; plant?:Position};
const labels:Record<Phase,string> = {
  unknown:'Нет времени', buy:'Закупка', play:'От старта', planting:'Установка',
  planted:'От установки C4', defusing:'C4 · разминирование', defused:'Обезврежена',
  exploded:'Взрыв', end:'Конец раунда'
};

function floorIndex(items:readonly {tick:number}[], tick:number) {
  let lo=0, hi=items.length;
  while(lo<hi){
    const mid=(lo+hi)>>>1;
    if(items[mid].tick<=tick)lo=mid+1;
    else hi=mid;
  }
  return lo-1;
}

function display(phase:Phase, time='—'){
  return {phase,time,label:labels[phase]};
}

// Build once. Each seek reads the last known transition, even when moving backwards.
export function hudTimeline<R extends Round>(rounds:readonly R[], bombs:readonly Bomb[], rate:number) {
  const entries = rounds.filter(r=>Number.isSafeInteger(r.startTick)&&r.startTick>=0)
    .map(round=>{
      const {startTick:tick,endTick:end,freezetimeEndTick:freeze}=round;
      const valid=Number.isSafeInteger(end)&&end>tick;
      const live=valid && freeze!==undefined && Number.isSafeInteger(freeze) && freeze>tick && freeze<end
        ? freeze : undefined;
      const states:State[]=[{tick,phase:live===undefined?'unknown':'buy'}];
      if(live!==undefined)states.push({tick:live,phase:'play',origin:live});
      return {round,tick,end,valid,live,states};
    }).sort((a,b)=>a.tick-b.tick);

  for(const event of [...bombs].sort((a,b)=>a.tick-b.tick)){
    const {tick,eventType}=event;
    if(!Number.isSafeInteger(tick)||tick<=0)continue;
    const entry=entries[floorIndex(entries,tick)];
    if(!entry?.valid || tick>entry.end || tick<(entry.live??entry.tick))continue;
    const {states,live}=entry;
    const last=states[states.length-1];
    if(last.phase==='defused'||last.phase==='exploded')continue;
    const active=last.phase==='planted'||last.phase==='defusing';
    switch(eventType){
      case 'plant_begin':
        if(!active)states.push({tick,phase:'planting'});
        break;
      case 'plant_aborted':
        if(!active)states.push({tick,phase:live===undefined?'unknown':'play',origin:live});
        break;
      case 'planted':
        if(!active||last.origin===undefined)states.push({tick,phase:'planted',origin:tick,plant:plantPoint(event)});
        break;
      case 'defuse_start':
        states.push({tick,phase:'defusing',origin:active?last.origin:undefined,plant:last.plant});
        break;
      case 'defuse_aborted':
        if(active)states.push({tick,phase:last.origin===undefined?'unknown':'planted',origin:last.origin,plant:last.plant});
        break;
      case 'defused': case 'exploded':
        states.push({tick,phase:eventType,plant:last.plant});
    }
  }

  return (tick:number)=>{
    const entry=Number.isFinite(tick)?entries[floorIndex(entries,tick)]:undefined;
    const round=entry?.round;
    if(!entry?.valid)return {round,clock:display('unknown','--:--')};
    const state=entry.states[floorIndex(entry.states,tick)];
    // Go may include a clipped post-round tail. endTick is a replay
    // boundary, not the timestamp of a server win or a C4 outcome.
    if(tick>=entry.end && !(tick===entry.end && state.tick===tick && (state.phase==='defused'||state.phase==='exploded')))
      return {round,clock:display('end')};
    if(state.phase==='buy')return {round,clock:display('buy','BUY')};
    if(['defused','exploded','planting'].includes(state.phase))return {round,clock:display(state.phase),plant:state.plant};
    const seconds=state.origin===undefined?NaN:Math.floor((tick-state.origin)/rate);
    const time=rate>0 && Number.isFinite(rate) && Number.isSafeInteger(seconds) && seconds>=0 && seconds<6000
      ? '+'+String(Math.floor(seconds/60)).padStart(2,'0')+':'+String(seconds%60).padStart(2,'0') : '--:--';
    return {round,clock:display(state.phase,time),plant:state.plant};
  };
}

export function paintHudClock(clock:HTMLElement, label:HTMLElement, value:ReturnType<typeof display>){
  if(clock.dataset.phase===value.phase && clock.textContent===value.time)return;
  clock.dataset.phase=value.phase;
  clock.textContent=value.time;
  label.textContent=value.label;
  const since=value.phase==='planted'||value.phase==='defusing'?'после установки C4':'после окончания заморозки';
  clock.setAttribute('aria-label',value.label+(value.time.startsWith('+')?' · '+value.time+' '+since:''));
}

// No mp_roundtime_defuse provenance in this PB. Never infer round end.
export function matchClock(value:ReturnType<typeof display>){
  if(value.phase!=='play'||!/^\+\d\d:\d\d$/.test(value.time))return value;
  const left=115-60*Number(value.time.slice(1,3))-Number(value.time.slice(4));
  return left>0?{...value,label:'Оценка · 1:55',time:'≈'+Math.floor(left/60)+':'+String(left%60).padStart(2,'0')}:value;
}
