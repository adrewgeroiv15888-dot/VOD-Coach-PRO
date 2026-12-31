// Stable local IDs across side switches. Refuse ambiguous rounds instead of
// counting CT and T wins as if the players never swapped.
export function indexReport(meta,buffer,pose,gear){
  const view=new DataView(buffer);
  if(!view.byteLength || view.byteLength%20 || view.byteLength>16e6)throw Error();
  const rounds=meta.Rounds.map(r=>({...r,roster:new Map(),conflicts:new Set(),offsets:[]}));
  let low=Infinity,high=-Infinity,left=Infinity,right=-Infinity,bottom=Infinity,top=-Infinity;
  for(let i=0;i<view.byteLength;i+=20){
    const tick=view.getUint32(i,true),id=view.getUint8(i+16),team=view.getUint8(i+17);
    if(!id || id>meta.Players.length || ![2,3].includes(team))continue;
    const r=rounds.find(r=>tick>=r.Start && tick<=r.End);
    if(!r)continue;
    if(tick>=r.Live){
      if(!r.roster.has(id))r.roster.set(id,team);
      else if(r.roster.get(id)!==team)r.conflicts.add(id);
    }
    r.offsets.push(i);
    if(!view.getUint8(i+18))continue;
    const x=view.getFloat32(i+4,true),y=view.getFloat32(i+8,true);
    const z=view.getFloat32(i+12,true);low=Math.min(low,z);high=Math.max(high,z);
    left=Math.min(x,left);right=Math.max(x,right);bottom=Math.min(y,bottom);top=Math.max(y,top);
  }
  if(!Number.isFinite(left))throw Error();
  let ct=0,t=0,scoreReason='';
  const teams=new Map();
  for(const [index,r] of rounds.entries()){
    const votes=new Set();
    for(const [id,side] of r.roster)if(teams.has(id))votes.add(teams.get(id)===side);
    if(r.conflicts.size||votes.size>1){
      teams.clear();
      scoreReason='В раунде '+r.Number+' противоречат друг другу данные о сторонах игроков.';
      break;
    }
    if(r.Number!==index+1){
      scoreReason='В записи нет раунда '+(index+1)+'.';
      break;
    }
    if(new Set(r.roster.values()).size!==2){
      scoreReason='В раунде '+r.Number+' нет данных об обеих сторонах.';
      break;
    }
    if(index&&!votes.size){
      scoreReason='В раунде '+r.Number+' нет общих игроков с известными составами.';
      break;
    }
    const same=!index||votes.has(true);
    for(const [id,side] of r.roster)teams.set(id,same?side:5-side);
    // An unknown outcome does not invalidate observed team membership.
    if(![2,3].includes(r.Winner)){
      scoreReason||='Победитель раунда '+r.Number+' неизвестен.';
    }else if((r.Winner===3)===same)ct++;
    else t++;
  }
  function samples(round){
    const result=new Map();
    for(const i of round.offsets){
      const id=view.getUint8(i+16);
      if(!result.has(id))result.set(id,[]);
      const off=i/20*8;
      result.get(id).push({health:pose?.[off+5]>>2,gear:gear?.[i/20],yaw:pose?.[off],pitch:pose?.[off+1],duck:!!(pose?.[off+5]&2),
        eye:pose?.[off+5]&1?[pose[off+2],pose[off+3],pose[off+4]]:null,
        vx:pose?.[off+6],vy:pose?.[off+7],tick:view.getUint32(i,true),team:view.getUint8(i+17),
        isAlive:!!view.getUint8(i+18),x:view.getFloat32(i+4,true),y:view.getFloat32(i+8,true),z:view.getFloat32(i+12,true)});
    }
    for(const list of result.values())list.sort((a,b)=>a.tick-b.tick);
    return result;
  }
  // Require a single complete sample. Never stitch together players from different ticks.
  function confirmsAlive(round,start,end,alive){
    const frames=new Map();
    for(const i of round.offsets){
      const tick=view.getUint32(i,true);
      if(tick<start||tick>end)continue;
      if(!frames.has(tick))frames.set(tick,new Set());
      const ids=frames.get(tick),id=view.getUint8(i+16);
      if(!ids)continue;
      if(ids.has(id)||round.roster.get(id)!==view.getUint8(i+17)||Number(alive.has(id))!==view.getUint8(i+18))
        frames.set(tick,null);
      else ids.add(id);
    }
    return [...frames.values()].some(ids=>ids?.size===round.roster.size);
  }
  return {low,high,rounds,teams,confirmsAlive,scoreReason,score:scoreReason?'—':ct+' : '+t,samples,left,right,bottom,top};
}
