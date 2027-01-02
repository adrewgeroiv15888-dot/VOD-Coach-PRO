import {completeDeaths} from './tactics.mjs';

const count=n=>Number.isSafeInteger(n)&&n>=0&&n<=1000000;

// Exact positive fractions, ties up, including 1881/20 and 1841/20.
export function ratio(total,n){
  const tenths=Math.floor((20*total+n)/(2*n));
  return Math.floor(tenths/10)+'.'+tenths%10;
}

// Compare the private Go event list with the round subset of the decoded
// copy from this import. They are projections of one recording. Reconcile
// independent counters from the parser before counting any missing death as survival.
export function checkedLedger(meta,model,players,kills){
  const counts=meta.Sources?.Counts,rounds=model.rounds;
  if(!Array.isArray(counts)||counts.length!==rounds.length||!Array.isArray(kills)||kills.length>8192||
     !Number.isSafeInteger(meta.Rate)||meta.Rate<=0||meta.Rate%4||!completeDeaths(players,model,meta))return;
  const recorded=meta.Weapons.Events;
  if(!recorded?.length)return;
  const ledger=replayLedger(rounds,players,kills);
  if(!ledger)return;
  const {groups,totals,ordered}=ledger;
  let index=0;
  for(const e of ordered){
    const k=recorded[index++];
    if(!k||k.Tick!==e.tick||k.Victim!==e.victim||k.By!==e.by||k.Assist!==e.assist)return;
  }
  if(index!==recorded.length||!groups.every((g,i)=>counts[i]<=64&&counts[i]===g.length)||
     !totals.every((row,i)=>row.every((v,j)=>v===players[i].stats[j])))return;
  return groups;
}

// Replay-only checks never establish that the DEM itself is complete.
export function replayLedger(rounds,players,kills){
  if(!Array.isArray(kills)||kills.length>8192||!rounds.every((r,i)=>r.Number===i+1&&
     r.Start<r.Live&&r.Live<r.End&&[2,3].includes(r.Winner)&&!r.outcomeConflict))return;
  const totals=players.map(()=>[0,0,0]),groups=rounds.map(()=>[]);
  const ordered=[];
  for(const e of kills){
    if(!Number.isSafeInteger(e?.tick))return;
    const i=rounds.findIndex(r=>r.Start<=e.tick&&e.tick<=r.End);
    if(i<0)continue;
    const r=rounds[i];
    if(e.tick===rounds[i+1]?.Start||e.tick<r.Live)return;
    ordered.push(e);
    const {by,victim,assist}=e;
    const valid=id=>Number.isInteger(id)&&id>0&&id<=players.length&&
      [2,3].includes(r.roster.get(id))&&!r.conflicts.has(id);
    if(!valid(by)||!valid(victim)||r.roster.get(by)===r.roster.get(victim)||
       groups[i].some(a=>a.victim===victim))return;
    if(assist!==0){
      if(!valid(assist)||assist===by||r.roster.get(assist)!==r.roster.get(by))return;
      totals[assist-1][2]++;
    }
    totals[by-1][0]++;totals[victim-1][1]++;
    groups[i].push(e);
  }
  return {groups,totals,ordered};
}

// The only difference is whether the same reply credits every traded
// teammate or just the last. Keep all recorded assists, including flashes.
export function lastVictim(p,groups,rate){
  if(!groups||!count(p.contributed)||p.contributed>groups.length)return;
  let base=0;
  const changed=[];
  for(const [i,rows] of groups.entries()){
    const loss=rows.find(k=>k.victim===p.id);
    if(!loss||rows.some(k=>k.by===p.id||k.assist===p.id)){base++;continue}
    const reply=rows.find(k=>k.victim===loss.by);
    if(!reply)continue;
    if(reply.tick<=loss.tick)return;
    if(reply.tick-loss.tick>rate*5.25)continue;
    const victims=rows.filter(k=>k.by===loss.by&&k.tick>=loss.tick);
    if(victims.some(k=>k.tick>=reply.tick||k!==loss&&k.tick===loss.tick))return;
    base++;
    if(victims.length>1)changed.push(i+1);
  }
  if(base===p.contributed)return changed;
}

export function sourceLines(p,meta,model,groups){
  const n=p.played,b=meta.Sources?.Board?.[p.id],lines=[];
  if(!model.direct||!b||!n||n!==model.rounds.length||!model.rounds.every(r=>
     [2,3].includes(r.roster.get(p.id))&&!r.conflicts.has(p.id))||
     !Array.isArray(b.KDA)||b.KDA.length!==3||!b.KDA.every(count))return lines;
  const live=p.stats.slice(0,3);
  if(live.every(count)){
    const different=b.KDA.some((v,i)=>v!==live[i]);
    const late=count(b.LateAssists)&&b.LateAssists>0&&live[2]+b.LateAssists===b.KDA[2];
    lines.push(different?'K/D/A до исхода '+live.join('/')+' · на табло '+b.KDA.join('/')+
      (late?' · ассистов после исхода '+b.LateAssists:''):'K/D/A совпадают с табло CS2');
  }
  if(Array.isArray(b.Damage)&&b.Damage.length===4&&b.Damage.every(count)){
    const [board,hp,hits,post]=b.Damage;
    if(board===hp+post&&meta.Players[p.id-1].ADR===hp/n&&meta.Weapons?.Damage?.[p.id]?.Total===hp){
      const adr=x=>ratio(x,n);
      lines.push('ADR по потере HP до исхода '+adr(hp)+' · табло CS2 '+adr(board)+' · по попаданиям до исхода '+adr(hits));
      lines.push('Потеря HP до исхода — '+hp+', в записях попаданий — '+hits+'. '+(post?'На табло вошли ещё '+post+' HP после исхода.':'Урона после исхода не было.')+' Раундов — '+n+'.');
    }
  }
  const changed=lastVictim(p,groups,meta.Rate);
  if(changed){
    const all=p.contributed,last=all-changed.length;
    lines.push(changed.length?'KAST при размене всей группы '+all+'/'+n+' ('+ratio(100*all,n)+'%) · только последней жертвы '+last+'/'+n+' ('+ratio(100*last,n)+'%). '+(changed.length===1?'Разница в раунде ':'Разница в раундах ')+changed.join(', ')+'.':
      'KAST одинаковый при размене всей группы и только последней жертвы.');
  }
  return lines;
}
