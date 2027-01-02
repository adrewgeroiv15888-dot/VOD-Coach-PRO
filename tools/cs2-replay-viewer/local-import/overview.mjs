import {moment} from './moment.mjs';
import {lineup,personalLinks} from './lineup.mjs';
import {slotText,playerOption} from './session-names.mjs';
import {roundEvidence} from './player-stats.mjs';
import {checkedLedger,sourceLines,ratio} from './sources.mjs';
// Go projection only. A reopened ZQ2 has no per-player statistical evidence.
const count=n=>Number.isSafeInteger(n)&&n>=0;
export function validateOverview(meta){
  if(!count(meta?.Rate)||!meta.Rate||!Array.isArray(meta.Players)||!meta.Players.length||
     meta.Players.length>64||!Array.isArray(meta.Rounds)||!meta.Rounds.length||meta.Rounds.length>100)
    throw Error('incomplete');
  for(const p of meta.Players)if(!p||(p.Name!=null&&typeof p.Name!=='string'))throw Error('player');
  let end=-1,number=0;
  for(const r of meta.Rounds){
    if(!count(r?.Number)||r.Number<=number||!count(r.Start)||r.Start<end||
       !count(r.End)||r.End<=r.Start||r.End>0xffffffff||
       (r.Live!=null&&r.Live!==0&&(!count(r.Live)||r.Live<r.Start||r.Live>r.End)))throw Error('round');
    end=r.End;number=r.Number;
  }
}

// Direct-only Go counters, indexed by team number minus two (T, CT).
// Reconcile integers before formatting. Never split rounded match ratios.
function sideMetrics(p,id,rounds){
  const rows=p.Sides;
  if(!Array.isArray(rows)||rows.length!==2||p.Played!==rounds.length)return null;
  const played=[0,0];
  for(const r of rounds){
    const side=r.roster?.get(id);
    if(![2,3].includes(side)||r.conflicts?.has(id)||![2,3].includes(r.Winner))return null;
    played[side-2]++;
  }
  if(!rows.every((s,i)=>s?.Played===played[i]&&count(s.Contributed)&&s.Contributed<=s.Played)||
      rows[0].Contributed+rows[1].Contributed!==p.Contributed)return null;
  const damage=rows.every(s=>count(s.HP)&&(s.Played||!s.HP))&&
    (rows[0].HP+rows[1].HP)/p.Played===p.ADR;
  return rows.map(s=>s.Played?[
    damage?ratio(s.HP,s.Played):'—',ratio(100*s.Contributed,s.Played)+'%'
  ]:null);
}

export function overview(meta,model,kills){
  const players=meta.Players.map((p,i)=>{
    const id=i+1,available=model.direct&&p.Available===true&&count(p.Played)&&
      p.Played>0&&p.Played<=meta.Rounds.length;
    const stats=[p.K,p.D,p.A].map(n=>available&&count(n)?n:'—');
    const hp=Math.round(p.ADR*p.Played);
    stats.push(available&&Number.isFinite(p.ADR)&&p.ADR>=0?
      (count(hp)&&hp<=1e6&&hp/p.Played===p.ADR?ratio(hp,p.Played):p.ADR.toFixed(1)):'—');
    stats.push(available&&count(p.Contributed)&&p.Contributed<=p.Played?
      ratio(100*p.Contributed,p.Played)+'%':'—');
    return {id,name:p.Name?.trim()||'№'+id,side:model.teams.get(id),stats,
      evidence:roundEvidence(meta,model,id),played:available?p.Played:null,contributed:p.Contributed,sideMetrics:available?sideMetrics(p,id,model.rounds):null};
  });
  const ledger=checkedLedger(meta,model,players,kills);
  for(const p of players)p.sources=sourceLines(p,meta,model,ledger);
  const rounds=model.rounds.map(r=>({number:r.Number,winner:r.Winner===3?'CT':r.Winner===2?'T':'—'}));
  const plan=lineup(meta,model,players);
  if(plan)for(const p of players)if(p.played<rounds.length)plan.members.get(p.id).links=personalLinks(meta,p,kills);
  return {players,rounds,ledger,lineup:plan,score:model.score,scoreReason:model.scoreReason,map:typeof meta.Map==='string'&&meta.Map.trim()||'Карта неизвестна'};
}

export function mountOverview(data,who,round,jump){
  const doc=who.ownerDocument,el=id=>doc.getElementById(id),body=el('standings');
  el('roundCount').textContent='Раундов · '+data.rounds.length;
  const map=doc.createElement('bdi'),result=doc.createElement('b');
  map.textContent=data.map;
  result.textContent=data.score;
  el('score').replaceChildren(map,' ',result);
  el('scoreNote').textContent=data.scoreReason?'Счёт недоступен. '+data.scoreReason:
    'Счёт по стартовым сторонам CT : T';
  who.replaceChildren(...data.players.map(p=>playerOption(doc,p)));
  round.replaceChildren(...data.rounds.map((r,i)=>new doc.defaultView.Option('Раунд '+r.number,i)));
  const buttons=data.rounds.map(({number,winner},i)=>{
    const b=doc.createElement('button');
    b.className=winner==='—'?'':winner.toLowerCase();
    b.textContent=number;
    const label=doc.createElement('small');label.textContent=winner;b.append(label);
    b.title='Раунд '+number+' · '+(winner==='—'?'Исход неизвестен':'Победа '+winner);
    b.setAttribute('aria-label',b.title);
    b.onclick=()=>{round.value=String(i);round.onchange()};
    return b;
  });
  el('outcomes').replaceChildren(...buttons);
  body.replaceChildren();
  const rows=new Map(),plan=data.lineup,notice=el('lineupNote');
  notice.hidden=data.players.length<=10;
  notice.textContent=notice.hidden?'':plan?
    'Стартовали 5 на 5. '+(plan.changes.length===1?plan.changes[0]+'. ':'Состав менялся. ')+'Показатели каждого участника указаны отдельно.':
    'Все участники за матч. Данных для подтверждения замен по раундам недостаточно.';
  const late=p=>Number(plan?.members.get(p.id)?.late??false);
  for(const p of [...data.players].sort((a,b)=>late(a)-late(b)||(b.side||0)-(a.side||0)||
    (Number(b.stats[0])||0)-(Number(a.stats[0])||0))){
    const row=body.insertRow();rows.set(p.id,row);
    row.className=p.side===2?'t':p.side===3?'ct':'';
    const side=p.side===3?'CT':p.side===2?'T':'—';
    row.insertCell().textContent=side+' · '+p.id;
    const button=doc.createElement('button');slotText(button,p.name);
    button.setAttribute("data-slot",p.id);
    button.onclick=()=>{who.value=String(p.id);who.onchange()};
    const identity=row.insertCell();
    identity.append(button);
    if(!notice.hidden){
      const member=plan?.members.get(p.id);
      if(member?.late)row.classList.add('replacement');
      const span=doc.createElement('span');
      span.textContent=member?
        (member.late?'Замена · ':'')+(member.bot?'Бот · ':'')+'Р'+member.rounds+' · '+p.played+' из '+data.rounds.length:
        p.played?'Сыграно '+p.played+' из '+data.rounds.length:'Участие неизвестно';
      const line=doc.createElement('div');
      line.className='lineup-player';
      line.append(button,span);identity.append(line);
    }
    for(const value of p.stats)row.insertCell().textContent=value;
    if(p.stats[3]!=='—')row.cells[5].title='Потеря здоровья до исхода · сыграно раундов: '+p.played;
    if(p.stats[4]!=='—')row.cells[6].title='Раундов с вкладом: '+p.contributed+' из '+p.played;
  }
  let last;
  return ()=>{
    buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===+round.value)));
    for(const [id,row] of rows)row.querySelector('button').setAttribute('aria-pressed',String(id===+who.value));
    const p=data.players[+who.value-1];
    if(last!==p){
      last=p;
      const links=plan?.members.get(p.id)?.links,list=el('lineupEvents');
      list.replaceChildren();
      el('lineupFoot').hidden=!links?.length;
      el('lineupTitle').textContent=links?.length?'События №'+p.id+' за сыгранные раунды':'';
      for(const e of links??[]){
        const b=doc.createElement('button');
        moment(b,plan.clock,e.index,e.tick,jump,e.label);
        list.append(b);
      }
    }
    slotText(el('focusName'),p.name);
    const details=el('statSources');
    details.hidden=!p.sources.length;
    el('sourceLines').replaceChildren(...p.sources.map(line=>{
      const row=doc.createElement('p');row.textContent=line;return row;
    }));
    el('focusStats').replaceChildren(...[
      ['K / D / A',p.stats.slice(0,3).join(' / ')],['ADR',p.stats[3]],['KAST',p.stats[4]]
    ].map(([label,value])=>{
      const metric=doc.createElement('span'),figure=doc.createElement('b');
      figure.textContent=value;
      metric.append(label+' ',figure);
      return metric;
    }));
  };
}
