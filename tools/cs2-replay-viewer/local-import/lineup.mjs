// Keep the match roster intact. Frames can retain disconnected controllers.
// Require both per-round credit and a complete live lineup near freeze end.
export function lineup(meta,model,players){
  const rows=meta.LineupV1,rounds=model.rounds;
  if(!model.direct||model.scoreReason||!model.confirmsAlive||players.length<=10||
     !Array.isArray(rows)||rows.length!==players.length||rows.length>64||
     !rounds.length||rounds.length>100||!Number.isInteger(meta.Rate)||meta.Rate<1||meta.Rate>1024)return;
  const members=new Map();
  for(const [i,p] of players.entries()){
    const row=rows[i],s=row?.Sides;
    if(p.id!==i+1||![2,3].includes(p.side)||typeof s!=='string'||s.length!==rounds.length||
       /[^023]/.test(s)||!p.played||s.replaceAll('0','').length!==p.played||
       (row.Bot!==undefined&&row.Bot!==true))return;
    const ranges=[];
    for(const match of s.matchAll(/[23]+/g)){
      const from=match.index+1,to=match.index+match[0].length;
      ranges.push(from===to?String(from):from+'–'+to);
    }
    members.set(p.id,{late:s[0]==='0',bot:row.Bot===true,rounds:ranges.join(', ')});
  }
  const changes=[];
  let prior;
  for(const [i,r] of rounds.entries()){
    if(r.Number!==i+1||r.conflicts.size||!(r.Start<r.Live&&r.Live<r.End))return;
    const active=new Set(),teams=new Map([[2,[]],[3,[]]]),sides=new Set();
    for(const p of players){
      const side=+rows[p.id-1].Sides[i];
      if(!side)continue;
      if(r.roster.get(p.id)!==side||(!i&&p.side!==side))return;
      sides.add(p.side===side);
      teams.get(p.side).push(p.id);
      active.add(p.id);
    }
    if(sides.size!==1||[...teams.values()].some(ids=>ids.length!==5)||
       !model.confirmsAlive(r,r.Live,Math.min(r.End,r.Live+Math.floor(meta.Rate/4)),active))return;
    if(prior)for(const [team,ids] of teams){
      const before=prior.get(team),out=before.filter(id=>!ids.includes(id)),enter=ids.filter(id=>!before.includes(id));
      if(!enter.length)continue;
      // Multiple simultaneous changes don't prove individual pairings.
      if(enter.length===1)changes.push('Раунд '+r.Number+' · вместо №'+out[0]+' — №'+enter[0]+(members.get(enter[0]).bot?' (бот)':''));
      else changes.push('Раунд '+r.Number+' · несколько замен в команде '+(team===3?'CT':'T'));
    }
    prior=teams;
  }
  return {members,changes,clock:{rounds:meta.Rounds,rate:meta.Rate}};
}

// The full-match split deliberately excludes substitutes. Keep these links
// separate and require agreement with both the replay and the original totals.
export function personalLinks(meta,player,kills){
  const events=meta.Weapons?.Events,rows=meta.LineupV1;
  if(!Array.isArray(events)||events.length>8192||!Array.isArray(kills)||kills.length>8192||!rows)return [];
  const links=[],counts=[0,0,0],seen=new Set();
  const replay=new Map();
  for(const k of kills){
    if(!Number.isSafeInteger(k?.tick)||!Number.isSafeInteger(k.victim))return [];
    const key=k.tick+":"+k.victim;
    replay.set(key,replay.has(key)?null:k);
  }
  for(const e of events){
    if(!e)return [];
    const ids=[e.By,e.Victim,e.Assist],role=ids.indexOf(player.id);
    if(role===-1)continue;
    const tick=e.Tick;
    if(!Number.isSafeInteger(tick))return [];
    const index=meta.Rounds.findIndex(r=>r.Live<=tick&&tick<=r.End);
    const side=id=>rows[id-1]?.Sides[index];
    if(index<0||tick===meta.Rounds[index+1]?.Start||!Number.isSafeInteger(e.Victim)||seen.has(index+':'+e.Victim)||
       !ids.every(id=>Number.isSafeInteger(id)&&id>=0&&id<=rows.length)||!['2','3'].includes(side(e.By))||
       !['2','3'].includes(side(e.Victim))||side(e.By)===side(e.Victim)||
       e.Assist!==0&&(side(e.Assist)!==side(e.By)||e.Assist===e.By))return [];
    const match=replay.get(tick+':'+e.Victim);
    if(!match||match.by!==e.By||match.assist!==e.Assist)return [];
    seen.add(index+':'+e.Victim);
    counts[role]++;
    links.push({index,tick,label:['Фраг','Гибель','Ассист'][role]});
  }
  return counts.every((n,i)=>n===player.stats[i])?links.sort((a,b)=>a.tick-b.tick):[];
}
