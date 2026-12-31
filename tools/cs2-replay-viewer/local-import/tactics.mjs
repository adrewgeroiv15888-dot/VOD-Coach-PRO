import {weaponEvents} from './weapons.mjs';
import {playerRounds} from './player-stats.mjs';
import {utilityView} from './utility.mjs';

const sideName=side=>side===3?'CT':'T';
const validSide=side=>side===2||side===3;

export function completeDeaths(players,model,meta){
  // A missing death can change the first duel or the trade attribution
  // for someone else, even if that player's own K/D still reconciles.
  const events=meta?.Weapons?.Events;
  return model.direct&&Array.isArray(events)&&events.length<=8192&&
    players.every(p=>Number.isSafeInteger(p.stats[1])&&
      events.filter(e=>e?.Victim===p.id).length===p.stats[1])&&
    players.reduce((n,p)=>n+p.stats[1],0)===events.length;
}

// Like the desktop duel list, keep the entire first enemy-kill tick.
// Responses are counted once, even when the opponent killed multiple allies.
export function tacticsView(player,model,meta){
  const events=weaponEvents(model,meta?.Weapons);
  if(!events?.length||!Number.isSafeInteger(meta.Rate)||meta.Rate<=0||!player)return null;
  const split=playerRounds(player,model.rounds,events);
  if(!split)return null;
  const rows=split.rows.map((line,i)=>{
    const r=model.rounds[i];
    return {...line,won:validSide(r.Winner)?line.side===r.Winner:null,eliminations:[],duels:[],openings:[],responses:[],throws:null};
  });
  const id=player.id,windowTicks=Math.floor(meta.Rate*5.25);
  for(const e of events.sort((a,b)=>a.tick-b.tick)){
    const index=model.rounds.findIndex(r=>r.Start<=e.tick&&e.tick<=r.End);
    const r=model.rounds[index];
    if(!r)return null;
    if(e.tick<(r.Live||r.Start))continue;
    rows[index].eliminations.push(e);
    if(!e.by||e.by===e.victim)continue;
    const side=r.roster.get(e.by),other=r.roster.get(e.victim);
    if(!validSide(side)||!validSide(other)||r.conflicts?.has(e.by)||r.conflicts?.has(e.victim))return null;
    if(side===other)continue;
    const row=rows[index];
    if(!row.openings.length||row.openings[0].tick===e.tick)row.openings.push(e);
    // One player can die only once in a competitive round. Do not link
    // across respawns or resolve simultaneous kills by array order.
    if(row.duels.some(k=>k.victim===e.victim))return null;
    const prior=row.duels.filter(k=>k.by===e.victim&&k.victim!==e.by&&
      r.roster.get(k.victim)===side&&k.tick<e.tick&&e.tick-k.tick<=windowTicks);
    if(prior.length)row.responses.push({reply:e,prior});
    row.duels.push(e);
  }
  const utility=utilityView(player,model,meta.Utility);
  if(utility&&utility.metrics[0]!=='—'){
    for(const row of rows)row.throws=0;
    for(const item of utility.items)if(item.isThrow)rows[item.index].throws++;
  }
  const sides=split.sides.map(({side})=>{
    const group=rows.filter(row=>row.side===side);
    const first=group.flatMap(row=>row.openings);
    return {side,scored:group.filter(row=>row.won!==null).length,wins:group.filter(row=>row.won).length,
      kills:first.filter(e=>e.by===id).length,deaths:first.filter(e=>e.victim===id).length,
      trades:group.flatMap(row=>row.responses).filter(e=>e.reply.by===id).length};
  });
  return {rows,sides,personal:split.sides};
}

export function mountTactics(data,model,meta,who,round,jump){
  const doc=who.ownerDocument,el=id=>doc.getElementById(id);
  const sides=el('tacticSides'),list=el('tacticList');
  const name=id=>data.players[id-1]?.name||'№'+id;
  let last,view;
  const scrollToRound=()=>{
    const selected=list.children[+round.value];
    if(selected)list.scrollTop=selected.offsetTop;
  };
  const tab=el('showTactics'),show=tab.onclick;
  tab.onclick=()=>{show();scrollToRound()};
  return ()=>{
    const player=data.players[+who.value-1];
    if(player!==last){
      last=player;view=tacticsView(player,model,meta);
      sides.replaceChildren();list.replaceChildren();
      el('tacticLimits').hidden=!view;
      el('tacticNote').textContent=!model.direct?'Тактика недоступна в ZQ2. Откройте исходную DEM.':
        !view?'Не хватает согласованных данных о фрагах, участии или сторонах.':
        'Факты по раундам · нажмите на событие для 2D. Выбранный игрок сохраняется.';
      for(const s of view?.sides||[]){
        const card=doc.createElement('div'),title=doc.createElement('strong');
        card.className=s.side===3?'ct':'t';
        title.textContent=sideName(s.side)+' · Победы '+(s.scored?s.wins+' / '+s.scored:'—');
        card.append(title,s.scored||view.rows.some(r=>r.side===s.side)?
          'Первые K/D '+s.kills+' / '+s.deaths+' · Размены '+s.trades:'Нет раундов');
        sides.append(card);
      }
      view?.rows.forEach((row,i)=>{
        const group=doc.createElement('section'),title=doc.createElement('b');
        title.textContent='R'+row.number+' · '+sideName(row.side)+' · '+(row.won===null?'Исход неизвестен':row.won?'Победа':'Поражение');
        group.append(title);
        function link(e,kind){
          const button=doc.createElement('button'),at=doc.createElement('small');
          button.dataset.tick=e.tick;
          button.dataset.by=e.by;button.dataset.victim=e.victim;
          at.textContent=kind+' · '+e.tick;
          button.append(at,name(e.by)+' → '+name(e.victim)+' · '+e.weapon);
          button.classList.toggle('personal',e.by===player.id||e.victim===player.id);
          button.onclick=()=>jump(i,e.tick);
          group.append(button);
        }
        if(!row.openings.length)group.append('Нет подтверждённой первой дуэли');
        for(const e of row.openings)link(e,'Открытие');
        for(const {reply,prior} of row.responses){
          if(reply.by!==player.id&&!prior.some(e=>e.victim===player.id))continue;
          for(const e of prior)if(!row.openings.includes(e))link(e,'Потеря');
          const delay=(reply.tick-prior.at(-1).tick)/meta.Rate;
          link(reply,'Ответ через '+delay.toFixed(2)+' с после последней потери');
        }
        list.append(group);
      });
    }
    const row=view?.rows[+round.value];
    el('tacticRound').textContent=row?'R'+row.number+' · Игрок · K/D/A '+[row.kills,row.deaths,row.assists].join('/')+
      ' · Броски '+(row.throws??'—'):'';
    for(const [i,group] of [...list.children].entries()){
      group.classList.toggle('current',i===+round.value);
    }
    scrollToRound();
    return view;
  };
}
