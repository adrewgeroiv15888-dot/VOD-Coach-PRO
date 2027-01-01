import {fragmentTime} from './timeline.mjs';

// Narrower than the desktop flash review: the projection has no complete hit
// sequence. Require an attributed flash assist and never infer the first peek.
export function flashReview(id,model,meta,views,tactics){
  const rate=meta.Rate,events=meta.Utility?.Events;
  if(!model.direct||!tactics||!model.confirmsAlive||!Number.isSafeInteger(rate)||rate<=0||
     !Array.isArray(events)||events.length>4096)return [];
  const blinds=events.filter(e=>e?.Kind==='blind');
  if(blinds.some(b=>!Number.isSafeInteger(b.Tick)||!Number.isFinite(b.Seconds)||b.Seconds<=0||b.Seconds>60))return [];
  const totals=new Map(),cards=[],span=Math.floor(rate/4);
  for(const row of tactics.rows)for(const e of row.eliminations){
    if(e.flash)totals.set(e.assist,(totals.get(e.assist)||0)+1);
  }
  for(const [index,row] of tactics.rows.entries()){
    const r=model.rounds[index],kills=row.eliminations;
    if(!Number.isSafeInteger(r.Live)||r.Live<=r.Start||r.Live>=r.End||r.conflicts.size||
       r.roster.size!==10||[...r.roster.values()].filter(s=>s===row.side).length!==5)continue;
    const alive=new Set(r.roster.keys());
    for(const [i,k] of kills.entries()){
      const {by,victim,assist,tick}=k;
      if(!alive.has(victim)||by&&!alive.has(by))break;
      const before=new Set(alive);
      alive.delete(victim);
      if(!k.flash||![by,assist].includes(id)||new Set([by,victim,assist]).size!==3||
         !alive.has(assist)||!alive.has(by)||r.roster.get(by)!==row.side||
         r.roster.get(assist)!==row.side||r.roster.get(victim)!==5-row.side)continue;
      const metrics=views.get(assist)?.metrics;
      if(!(metrics?.[2]>0)||metrics[3]!==totals.get(assist))continue;
      const matches=blinds.filter(b=>b.Target===victim&&b.Tick>=r.Live&&b.Tick<=tick&&
        tick<b.Tick+Math.round(b.Seconds*rate));
      if(matches.length!==1||matches[0].By!==assist)continue;
      const start=matches[0].Tick;
      if(start>=tick||kills[i-1]?.tick>=start||kills[i+1]?.tick===tick)continue;
      const us=[...alive].filter(p=>r.roster.get(p)===row.side).length,them=alive.size-us;
      // Only highlight transitions into parity or a lead, with all ten slots
      // confirmed before the effect, during it and after the death.
      if(!them||us<them||us>them+1||
         !model.confirmsAlive(r,Math.max(r.Live,start-span,(kills[i-1]?.tick??0)+1),start-1,before)||
         !model.confirmsAlive(r,Math.max(start,tick-span),tick-1,before)||
         !model.confirmsAlive(r,tick+1,Math.min(r.End,tick+span,(kills[i+1]?.tick??Infinity)-1),alive))continue;
      cards.push({index,start,tick,us,them,thrower:assist===id});
      if(cards.length===3)return cards;
      break;
    }
  }
  return cards;
}

export function mountCoach(model,meta,views,who,jump){
  const doc=who.ownerDocument,panel=doc.getElementById('coachPanel');
  let last;
  return tactics=>{
    if(last===who.value)return;
    last=who.value;
    const cards=flashReview(+last,model,meta,views,tactics);
    panel.textContent=!model.direct?'Для разбора нужна исходная DEM. В ZQ2 нет данных о флеш-ассистах.':
      !cards.length?'Нет подтверждённых эпизодов, где под флешку вы сравняли составы или вышли в большинство.':
      'Игра под флешку · время от конца закупки';
    for(const {index,start,tick,us,them,thrower} of cards){
      const r=model.rounds[index],card=doc.createElement('article');
      const add=(tag,text)=>{
        const node=doc.createElement(tag);
        node.textContent=text;card.append(node);return node;
      };
      add('strong','Раунд '+r.Number+' · '+(us===them?'Сравняли составы':'Вышли в большинство'));
      add('p',thrower?'Ты ослепил соперника. Напарник убил его, пока действовала твоя флешка.':
        'Напарник ослепил соперника. Ты успел убить его до конца эффекта.');
      add('b',us+' в '+(them+1)+' → '+us+' в '+them);
      add('p',thrower?'Повторите связку в паре. Предупреди о броске, чтобы напарник мог выйти под взрыв.':
        'Повторите связку в паре. Попроси напарника дать сигнал перед броском и подстрой пик под взрыв.');
      for(const [at,label] of [[start,'Ослепление'],[tick,'Фраг']]){
        const clock=fragmentTime(at-r.Live,meta.Rate).slice(0,-1);
        add('button','2D · '+clock+' · '+label).onclick=()=>jump(index,at);
      }
      panel.append(card);
    }
  };
}
