import {ratio,replayLedger,lastVictim} from './sources.mjs';
import {anchorLabel} from './timeline.mjs';

// AQR2 fixes the method. Only the direct report may originate these counters.
// HP is a saved total, not reconstructible from a ZQ2 kill log.
export function snapshot(meta,model,data,id){
  const p=data.players[id-1],n=model.rounds.length;
  if(!model.direct||!data.ledger||!p||p.played!==n||model.scoreReason||
     !model.rounds.every(r=>r.roster.has(id)&&!r.conflicts.has(id)))return;
  const [ct,t]=model.score.split(' : ').map(Number);
  const hp=meta.Weapons?.Damage?.[id]?.Total;
  const damage=Number.isSafeInteger(hp)&&hp>=0&&hp<=1e6&&hp/n===meta.Players[id-1].ADR?hp:null;
  const kast=lastVictim(p,data.ledger,meta.Rate)?p.contributed:null;
  return [id,n,ct,t,...p.stats.slice(0,3),damage,kast];
}

export function validSnapshot(row,slot){
  if(!Array.isArray(row)||row.length!==9)return false;
  const [id,n,ct,t,k,d,a,hp,kast]=row;
  const count=(v,max)=>Number.isSafeInteger(v)&&v>=0&&v<=max;
  return id===slot&&count(n,100)&&n>0&&count(ct,n)&&count(t,n)&&ct+t===n&&
    count(k,8192)&&count(d,n)&&count(a,8192)&&(hp===null||count(hp,1e6))&&
    (kast===null||count(kast,n));
}

export function checkSnapshot(mark,meta,model,kills){
  const row=mark.stats;
  if(!validSnapshot(row,mark.slot))throw Error('snapshot');
  const [id,n,ct,t,,,,,kast]=row;
  const ledger=replayLedger(model.rounds,meta.Players,kills);
  if(!ledger||!ledger.groups.some(g=>g.length)||n!==model.rounds.length||
    model.score!==ct+' : '+t||!model.rounds.every(r=>r.roster.has(id)&&!r.conflicts.has(id))||
    !ledger.totals[id-1]?.every((v,i)=>v===row[4+i])||
    kast!==null&&(!meta.Rate||meta.Rate%4||!lastVictim({id,contributed:kast},ledger.groups,meta.Rate)))
    throw Error('snapshot');
}

export function mountSnapshot(el,model,who,mark,kills,jump){
  const panel=el('snapshot');
  panel.hidden=true;panel.replaceChildren();
  if(!mark?.stats)return ()=>{};
  const [id,n,ct,t,k,d,a,hp,kast]=mark.stats;
  const label=document.createElement('strong');
  label.textContent='Снимок прошлого разбора · №'+id+' · '+n+' раундов · CT : T на старте '+ct+' : '+t;
  const stats='K / D / A   '+[k,d,a].join(' / ')+'    ·    ADR '+(hp===null?'—':ratio(hp,n))+
    '    ·    KAST '+(kast===null?'—':ratio(100*kast,n)+'%');
  const note=document.createElement('p');
  note.textContent='DEM повторно не проверялась. До исхода раунда · ADR по потере здоровья соперников сохранён без повторной сверки. KAST учитывает групповой размен.';
  const line=document.createElement('div');line.textContent=stats;
  panel.append(label,line,note);
  for(const [index,r] of model.rounds.entries()){
    const event=kills.find(e=>e.tick>=r.Live&&e.tick<=r.End&&(e.by===id||e.victim===id));
    if(!event)continue;
    const button=document.createElement('button');
    button.textContent='R'+r.Number+' · '+anchorLabel(button,model,index,event.tick,jump)+(event.by===id?' · Фраг':' · Гибель');
    panel.append(button);
    if(panel.childElementCount===6)break;
  }
  return ()=>{
    panel.hidden=+who.value!==id;
    if(!panel.hidden)el('focusStats').textContent='Снимок · '+stats;
  };
}
