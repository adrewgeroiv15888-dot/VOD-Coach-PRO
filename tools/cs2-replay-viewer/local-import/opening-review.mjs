// Only compare a clear response against repeated gaps. First death is not
// proof of who peeked, what was visible or whether another player could help.
const gun=/^(ak-47|m4a1(-s)?|m4a4|galil ar|famas|aug|sg 553|awp|ssg 08|scar-20|g3sg1|glock-18|usp-s|p2000|p250|desert eagle|dual berettas|five-seven|tec-9|cz75-auto|mac-10|mp5-sd|mp7|mp9|p90|ump-45|pp-bizon)$/i;

export function openingReview(id,model,meta,data,tactics,bombs){
  const {players,ledger}=data,rate=meta.Rate,rounds=model.rounds;
  if(!model.direct||!model.pose||model.scoreReason||!tactics?.conversion||!ledger||!model.confirmsAlive||
     !Array.isArray(bombs)||bombs.some(b=>!Number.isSafeInteger(b?.tick)||b.tick<=0)||
     players.length!==10||players.some(p=>!p.evidence?.hp))return;
  // roundEvidence already reconciled every live enemy hit with the HP audit,
  // board, roster and side totals. No inferred shots from movement or deaths.
  const hits=players.flatMap(p=>meta.Weapons.Damage[p.id].Events.map(e=>({...e,by:p.id})));
  const groups=[3,2].map(side=>({side,gaps:[],trades:[]}));
  for(const [index,row] of tactics.rows.entries()){
    const r=rounds[index],first=row.openings[0],kills=row.eliminations;
    if(row.openings.length!==1||first.victim!==id||kills[0]!==first||!gun.test(first.weapon)||
       kills.length!==ledger[index].length||kills.some((k,i)=>{
         const e=ledger[index][i];
         return k.tick!==e.tick||k.by!==e.by||k.victim!==e.victim||k.assist!==e.assist;
       })||r.roster.size!==10||
       [...r.roster.values()].filter(s=>s===row.side).length!==5)continue;
    const {tick,by:enemy}=first,until=tick+Math.floor(rate*5.25),span=Math.floor(rate/4);
    // End includes playback padding. Require a later live kill as a witness.
    if(!kills.some(k=>k.tick>until)||bombs.some(b=>b.tick>=r.Start&&b.tick<=until)||
       kills.some((k,i)=>i&&(kills[i-1].tick>=k.tick||kills.slice(0,i).some(d=>d.victim===k.by))))continue;
    const damage=hits.filter(e=>e.Tick>=r.Live&&e.Tick<=until);
    const fatal=k=>{
      const at=damage.filter(e=>e.Target===k.victim&&e.Tick===k.tick);
      return damage.filter(e=>e.Target===k.victim&&e.Tick<=k.tick).reduce((n,e)=>n+e.HP,0)===100&&
        at.length===1&&at[0].by===k.by&&gun.test(k.weapon)&&at[0].Weapon.toLowerCase()===k.weapon.toLowerCase();
    };
    const target=damage.filter(e=>e.Target===enemy).sort((a,b)=>a.Tick-b.Tick);
    if(!fatal(first)||target.some((e,i)=>!gun.test(e.Weapon)||e.Tick===tick||target[i-1]?.Tick===e.Tick||
       kills.some(k=>k.victim===e.by&&k.tick<=e.Tick)))continue;
    const incoming=damage.filter(e=>e.Target===id);
    const hpAt=(t,events=target)=>100-events.reduce((sum,e)=>sum+(e.Tick<=t?e.HP:0),0);
    const alive=new Set(r.roster.keys()),check=(start,end)=>model.confirmsAlive(r,start,end,alive,
      (slot,t,hp)=>!alive.has(slot)||(slot!==enemy&&slot!==id)||
        hp>0&&hp===hpAt(t,slot===id?incoming:target));
    if(!check(Math.max(r.Live,tick-span),tick-1))continue;
    alive.delete(id);
    const reply=kills[1],group=groups.find(g=>g.side===row.side);
    if(!check(tick+1,Math.min(tick+span,reply.tick-1)))continue;
    if(reply.tick<=until&&reply.victim===enemy){
      if(!row.responses.some(x=>x.reply===reply&&x.prior.includes(first))||
         !fatal(reply)||hpAt(until)!==0||target.some(e=>e.Tick>reply.tick))continue;
      alive.delete(enemy);
      if(!check(reply.tick+1,Math.min(reply.tick+span,kills[2].tick-1)))continue;
      const early=target.filter(e=>e.Tick>=tick-rate&&e.Tick<tick);
      const support=early.find(e=>e.by===reply.by&&early.some(d=>d.by===id));
      if(!support&&!target.every(e=>e.by===reply.by&&e.Tick>tick))continue;
      group.trades.push({index,tick,reply:reply.tick,support:support?.Tick});
    }else{
      const losses=kills.filter(k=>k.tick<=until);
      if(losses.some(k=>r.roster.get(k.victim)!==row.side)||target.some(e=>e.by!==id||e.Tick>=tick))continue;
      for(const k of losses)alive.delete(k.victim);
      if(check(until,Math.min(until+span,kills[losses.length].tick-1)))group.gaps.push({index,tick});
    }
  }
  return groups.filter(g=>g.gaps.length>=2&&g.trades.length)
    .sort((a,b)=>b.gaps.length-a.gaps.length||b.trades.length-a.trades.length)[0];
}
