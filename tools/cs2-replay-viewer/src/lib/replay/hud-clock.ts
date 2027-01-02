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
  if(clock.dataset.phase===value.phase && clock.textContent===value.time && label.textContent===value.label)return;
  clock.dataset.phase=value.phase;
  clock.textContent=value.time;
  label.textContent=value.label;
  const since=value.phase==='planted'||value.phase==='defusing'?'после установки C4':'после окончания заморозки';
  const countdown=value.phase==='defusing'||value.phase==='planted';
  const detail=value.time.startsWith('+')?value.time+' '+since:countdown?value.time:'';
  clock.setAttribute('aria-label',detail?value.label+' · '+detail:value.label);
}

// No mp_roundtime_defuse provenance in this PB. Never infer round end.
export function matchClock(value:ReturnType<typeof display>){
  if(value.phase!=='play'||!/^\+\d\d:\d\d$/.test(value.time))return value;
  const left=115-60*Number(value.time.slice(1,3))-Number(value.time.slice(4));
  return left>0?{...value,label:'Оценка · 1:55',time:'≈'+Math.floor(left/60)+':'+String(left%60).padStart(2,'0')}:value;
}

// Desktop-only companion to the existing session-bound seek command.
// The PB header itself cannot establish the C4 duration.
type Attempt = {tick:number;type:string;player:string;kit:boolean;
  clock?:{timer:number;duration:number;margin:number;rate:number}};
type Evidence = {round:number;rate:number;events:Attempt[]};
type NumberedRound = Round & {roundNumber:number};
type ReplayBomb = Bomb & {playerSteamId:bigint;hasKit:boolean};
export function desktopBombClock(data:unknown, rounds:readonly NumberedRound[], bombs:readonly ReplayBomb[], rate:number) {
  const linked=new Map<number,{events:Attempt[];timer:number}>();
  if(Array.isArray(data)&&data.length<=rounds.length&&Number.isSafeInteger(rate)&&rate>0&&rate<=1024){
    for(const proof of data as Evidence[]){
      const round=rounds.find(r=>r.roundNumber===proof?.round);
      if(!round||rounds.filter(r=>r.roundNumber===proof.round).length!==1||proof.rate!==rate||!Array.isArray(proof.events)||data.filter(x=>x?.round===proof.round).length!==1)continue;
      const events=bombs.filter(e=>e.tick>=round.startTick&&e.tick<=round.endTick&&
        !['plant_begin','plant_aborted'].includes(e.eventType)).sort((a,b)=>a.tick-b.tick);
      const first=events[0];
      if(!first||first.eventType!=='planted'||first.tick<(round.freezetimeEndTick??round.startTick)||
         events.length!==proof.events.length)continue;
      let timer=0;
      const valid=events.every((e,i)=>{
        const ref=proof.events[i];
        if(ref?.tick!==e.tick||ref.type!==e.eventType||ref.player!==String(e.playerSteamId)||
           (i>0&&e.tick<=events[i-1].tick))return false;
        if(e.eventType!=='defuse_start')return true;
        const c=ref.clock;
        if(!c||ref.kit!==e.hasKit||c.rate!==rate||![c.timer,c.duration,c.margin].every(Number.isSafeInteger)||
           c.duration<=0||c.timer<=e.tick-first.tick||c.timer-c.duration-c.margin!==e.tick-first.tick||
           (timer!==0&&timer!==c.timer))return false;
        timer=c.timer;
        return true;
      });
      if(valid&&timer)linked.set(round.roundNumber,{events:proof.events,timer});
    }
  }
  return (clock:ReturnType<typeof display>,round:NumberedRound|undefined,tick:number)=>{
    if(clock.phase!=='defusing'&&clock.phase!=='planted')return matchClock(clock);
    if(!clock.time.startsWith('+'))return clock;
    const fallback=clock.phase==='defusing'?{...clock,label:'От установки C4 · дефьюз'}:clock;
    const proof=round&&linked.get(round.roundNumber);
    if(!proof)return fallback;
    const rows=proof.events;
    const remaining=rows[0].tick+proof.timer-tick;
    if(remaining<=0)return fallback;
    const seconds=Math.ceil(remaining/rate);
    const time=String(Math.floor(seconds/60)).padStart(2,'0')+':'+String(seconds%60).padStart(2,'0');
    let label='До взрыва C4';
    if(clock.phase==='defusing'){
      const attempt=rows[floorIndex(rows,tick)];
      if(!attempt?.clock||attempt.type!=='defuse_start')return fallback;
      const progress=(tick-attempt.tick)/attempt.clock.duration;
      label='C4 · Дефьюз '+(progress>=0&&progress<1?Math.floor(progress*100)+'%':'—');
    }
    return {...clock,time,label};
  };
}
