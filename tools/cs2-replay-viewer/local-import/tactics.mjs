import {slotText} from './session-names.mjs';
import {postplants,paintPostplants} from './postplant.mjs';
import {anchorLabel} from './timeline.mjs';
import {weaponEvents} from './weapons.mjs';
import {playerRounds} from './player-stats.mjs';
import {utilityView} from './utility.mjs';

const sideName=side=>side===3?'CT':'T';
const validSide=side=>side===2||side===3;

export function completeDeaths(players,model,meta){
  // A missing death can change the first duel or the trade attribution
  // for someone else, even if that player's own K/D still reconciles.
  const events=meta?.Weapons?.Events;
  if(!model.direct||!Array.isArray(events)||events.length>8192||
     !Array.isArray(players)||!players.length||meta.Players&&meta.Players.length!==players.length)return false;
  const remaining=new Map();
  for(const p of players){
    const deaths=p.stats?.[1];
    if(!Number.isSafeInteger(deaths)||deaths<0||remaining.has(p.id))return false;
    remaining.set(p.id,deaths);
  }
  for(const e of events){
    if(!remaining.get(e?.Victim))return false;
    remaining.set(e.Victim,remaining.get(e.Victim)-1);
  }
  return [...remaining.values()].every(n=>n===0)&&
    (model.rounds||[]).every(r=>[...r.roster.keys()].every(id=>remaining.has(id)));
}

// Like the desktop duel list, keep the entire first enemy-kill tick.
// Responses are counted once, even when the opponent killed multiple allies.
export function tacticsView(player,model,meta,players){
  if(!completeDeaths(players,model,meta))return null;
  const events=weaponEvents(model,meta?.Weapons);
  if(!events?.length||!Number.isSafeInteger(meta.Rate)||meta.Rate<=0||!player)return null;
  const split=playerRounds(player,model.rounds,events);
  if(!split)return null;
  const rows=split.rows.map((line,i)=>{
    const r=model.rounds[i];
    return {...line,won:validSide(r.Winner)&&!r.outcomeConflict?line.side===r.Winner:null,eliminations:[],duels:[],openings:[],responses:[],throws:null};
  });
  const id=player.id,windowTicks=Math.floor(meta.Rate*5.25);
  for(const e of events.sort((a,b)=>a.tick-b.tick)){
    const index=model.rounds.findIndex(r=>r.Start<=e.tick&&e.tick<=r.End);
    const r=model.rounds[index];
    if(!r)return null;
    if(e.tick<(r.Live||r.Start))continue;
    if(rows[index].eliminations.some(k=>k.victim===e.victim))return null;
    rows[index].eliminations.push(e);
    if(!e.by||e.by===e.victim)continue;
    const side=r.roster.get(e.by),other=r.roster.get(e.victim);
    if(!validSide(side)||!validSide(other)||r.conflicts?.has(e.by)||r.conflicts?.has(e.victim))return null;
    if(side===other)continue;
    const row=rows[index];
    if(!row.openings.length||row.openings[0].tick===e.tick)row.openings.push(e);
    // One player can die only once in a competitive round. Do not link
    // across respawns or resolve simultaneous kills by array order.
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
  return {rows,sides,personal:split.sides,conversion:openingConversion(rows,model.rounds,players)};
}

// Count rounds, not frags. The direct Go kill recorder stops at RoundEnd,
// even when the frame window includes the post-round tail.
function openingConversion(rows,rounds,players){
  const totals=new Map(players.map(p=>[p.id,0]));
  const groups=[3,2].map(side=>({side,won:[],lost:[],mixed:[],none:[]}));
  for(const [index,row] of rows.entries()){
    const r=rounds[index];
    if(r.Number!==index+1||r.conflicts?.size||r.roster.size!==players.length||
       !Number.isSafeInteger(r.Live)||r.Live<=r.Start||r.Live>=r.End)return null;
    const same=row.side===rows[0].side;
    for(const p of players){
      const start=rounds[0].roster.get(p.id);
      if(p.played!==rounds.length||!validSide(start)||r.roster.get(p.id)!==(same?start:5-start))return null;
    }
    if(new Set(r.roster.values()).size!==2)return null;
    for(const e of row.duels)totals.set(e.by,totals.get(e.by)+1);
    const ours=row.openings.some(e=>r.roster.get(e.by)===row.side);
    const theirs=row.openings.some(e=>r.roster.get(e.by)!==row.side);
    const kind=ours&&theirs?'mixed':ours?'won':theirs?'lost':'none';
    const group=groups.find(g=>g.side===row.side);
    group[kind].push({index,number:row.number,tick:row.openings[0]?.tick,won:row.won});
  }
  if(players.some(p=>totals.get(p.id)!==p.stats[0]))return null;
  for(const group of groups){
    for(const kind of ['won','lost','mixed','none']){
      const items=group[kind];
      group[kind]={items,wins:items.filter(r=>r.won).length,known:items.filter(r=>r.won!==null).length};
    }
  }
  return groups;
}

function paintConversion(el,groups,jump,model){
  const grid=el('conversion'),doc=grid.ownerDocument;
  grid.replaceChildren();
  el('conversionNote').textContent=groups?
    'Победы / раунды с известным исходом. Смешанная дуэль — обе стороны сделали фраги одновременно в первой дуэли. Нажмите номер раунда для повтора.':
    '— Нет полной сверки смертей, фрагов или составов по раундам.';
  if(!groups)return;
  const labels={won:'Выиграна',lost:'Проиграна',mixed:'Смешанная',none:'Без дуэли'};
  for(const group of groups){
    const column=doc.createElement('div'),title=doc.createElement('b');
    title.className=group.side===3?'ct':'t';
    title.textContent=sideName(group.side);
    column.append(title);
    for(const [kind,label] of Object.entries(labels)){
      const {items,wins,known}=group[kind];
      const line=doc.createElement('div'),value=doc.createElement('b');
      value.textContent=known?wins+' / '+known:'—';
      line.append(label,value);
      column.append(line);
      const rounds=doc.createElement('div');
      rounds.className='openingRounds';
      for(const item of items){
        const result=item.won===null?'Исход неизвестен':item.won?'Победа':'Поражение';
        const tag=doc.createElement(item.tick===undefined?'span':'button');
        tag.textContent='R'+item.number+(item.won===null?' ?':'');
        tag.title='R'+item.number+' · '+result;
        if(item.tick!==undefined){
          tag.title+=' · Первая дуэль · '+anchorLabel(tag,model,item.index,item.tick,jump);
          tag.type='button';
        }
        tag.setAttribute('aria-label',tag.title);
        rounds.append(tag);
      }
      column.append(rounds);
    }
    grid.append(column);
  }
}

export function mountTactics(data,model,meta,who,round,jump,bombs){
  const doc=who.ownerDocument,el=id=>doc.getElementById(id);
  const sides=el('tacticSides'),list=el('tacticList');
  const name=id=>{
    const label=doc.createElement('bdi');
    slotText(label,data.players[id-1]?.name||'—');
    return label;
  };
  let last,view;
  let cards;
  const scrollToRound=()=>{
    const selected=list.children[+round.value];
    if(selected)list.scrollTop=selected.offsetTop;
  };
  const tab=el('showTactics'),show=tab.onclick;
  tab.onclick=()=>{show();scrollToRound()};
  return ()=>{
    const player=data.players[+who.value-1];
    if(player!==last){
      last=player;view=tacticsView(player,model,meta,data.players);
      sides.replaceChildren();list.replaceChildren();
      paintConversion(el,view?.conversion,jump,model);
      if(view?.conversion)cards??=postplants(model,data.ledger,bombs);
      paintPostplants(el('postplant'),model,view?.conversion?cards:[],player.id,jump);
      el('tacticLimits').hidden=!view;
      el('tacticNote').textContent=!model.direct?'Тактика недоступна в ZQ2. Откройте исходную DEM.':
        !view?'Не хватает согласованных данных о смертях всех игроков, фрагах, участии или сторонах.':
        'Факты по раундам · нажмите на событие для повтора. Выбранный игрок сохраняется.';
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
          button.dataset.by=e.by;button.dataset.victim=e.victim;
          at.textContent=kind+' · '+anchorLabel(button,model,i,e.tick,jump);
          button.append(at,name(e.by),' → ',name(e.victim),' · '+e.weapon);
          button.classList.toggle('personal',e.by===player.id||e.victim===player.id);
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
