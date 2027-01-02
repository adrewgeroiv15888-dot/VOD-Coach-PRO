// Same two server deadlines as desktop defuseBudget. No fallback to a
// header timer, recorded round end, or inferred duration from kit ownership.
export function defuseReview(id,model,meta,ledger,bombs){
  const clocks=meta.DefuseV1;
  if(!model.direct||!ledger||!Array.isArray(bombs)||bombs.length>2048||
     !Array.isArray(clocks)||clocks.length<2||clocks.length>64||
     !Number.isInteger(meta.Rate)||meta.Rate<1||meta.Rate>1024||model.rate!==meta.Rate)return;
  const starts=new Map();
  for(const row of clocks){
    if(!Array.isArray(row)||row.length!==6||!row.every(v=>Number.isSafeInteger(v)&&Math.abs(v)<2**31))return;
    const [tick,slot,kit,timer,duration,margin]=row;
    if(starts.has(tick)||tick<=0||slot<1||slot>64||![0,1].includes(kit)||
       duration<=0||duration+margin<=0||duration+margin>=timer)return;
    starts.set(tick,{slot,kit:!!kit,timer,duration,margin});
  }
  for(const [index,r] of model.rounds.entries()){
    if(r.Winner!==2||r.outcomeConflict||r.roster.get(id)!==3||r.conflicts.has(id)||
       !(r.Start<r.Live&&r.Live<r.End))continue;
    const events=bombs.filter(e=>e.tick>=r.Start&&e.tick<=r.End);
    const i=events.findIndex(e=>e.eventType==='planted');
    if(i<0||events.length!==i+5||events.some((e,j)=>!Number.isSafeInteger(e.tick)||e.tick<r.Live||
       j>0&&e.tick<=events[j-1].tick||j<i&&!['plant_begin','plant_aborted'].includes(e.eventType)))continue;
    const [plant,tap,release,restart,abort]=events.slice(i);
    if(r.roster.get(plant.by)!==2||r.conflicts.has(plant.by)||
       events.slice(i+1).some((e,j)=>e.by!==id||e.eventType!==(j%2?'defuse_aborted':'defuse_start')))continue;
    const valid=e=>{
      const c=starts.get(e.tick);
      return c&&c.slot===id&&c.kit===e.kit&&c.timer-c.duration-c.margin===e.tick-plant.tick;
    };
    if(!valid(tap)||!valid(restart)||tap.kit!==restart.kit)continue;
    const first=starts.get(tap.tick),{timer,duration,margin,kit}=starts.get(restart.tick);
    if(first.timer!==timer||first.duration!==duration||Math.abs(margin)<=1)continue;
    const rows=ledger[index];
    if(!rows||rows.length<2||rows.slice(0,-2).some(e=>e.tick>=tap.tick||e.victim===id))continue;
    const [frag,loss]=rows.slice(-2);
    if(!(release.tick<frag.tick&&frag.tick<restart.tick&&restart.tick<loss.tick&&
      loss.tick+1===abort.tick&&frag.by===id&&loss.victim===id&&frag.victim!==loss.by&&
      loss.tick-restart.tick<duration+margin))continue;
    return {index,kit,margin,previous:restart.tick-tap.tick,tap:tap.tick,restart:restart.tick,loss:loss.tick};
  }
}
