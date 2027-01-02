import {defuseReview} from './defuse-review.mjs';
import {openingReview} from './opening-review.mjs';
import {moment} from './moment.mjs';

// Narrower than the desktop flash review: the projection has no complete hit
// sequence. Require an attributed flash assist and never infer the first peek.
export function flashReview(id,model,meta,views,tactics,ledger){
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
      const card={index,start,tick,us,them,thrower:assist===id};
      // Only extend a lead through the very next kill. Reuse the tactics
      // trade window and cross-check the replay ledger and both live rosters.
      const reply=kills[i+1],group=ledger?.[index];
      if(us>them&&reply?.victim===by&&alive.has(reply.by)&&r.roster.get(reply.by)===5-row.side&&
         row.responses.some(t=>t.reply===reply&&t.prior.includes(k))&&kills[i+2]?.tick!==reply.tick&&
         group?.length===kills.length&&kills.every((e,j)=>{
           const other=group[j];
           return other?.tick===e.tick&&other.by===e.by&&other.victim===e.victim&&other.assist===e.assist;
         })&&model.confirmsAlive(r,Math.max(tick+1,reply.tick-span),reply.tick-1,alive)){
        const after=new Set(alive);
        after.delete(by);
        if(model.confirmsAlive(r,reply.tick+1,Math.min(r.End,reply.tick+span,(kills[i+2]?.tick??Infinity)-1),after))
          card.reply=reply.tick;
      }
      cards.push(card);
      if(cards.length===3)return cards;
      break;
    }
  }
  return cards;
}

export function defuseText({kit,margin,previous}){
  const fact='Ты прервал дефьюз, забрал соперника и снова начал разминировать '+(kit?'с китами':'без китов')+'. На второй попытке тебя убили.';
  const timing=margin<0?'На второй попытке ты уже не успевал, даже если бы держал дефьюз до конца.':
    margin>previous+1?'По таймеру хватало ещё на один выход и полный дефьюз с нуля, если бы ты вернулся так же быстро.':
    margin<previous-1?'На второй попытке ты успевал, если держал до конца. На такой же выход и новый дефьюз времени уже не хватало.':
    'На второй попытке ты успевал, если держал дефьюз до конца.';
  return {fact,timing};
}

export function mountCoach(model,meta,views,who,jump,data,bombs){
  const doc=who.ownerDocument,panel=doc.getElementById('coachPanel');
  let last;
  return tactics=>{
    if(last===who.value)return;
    last=who.value;
    const cards=flashReview(+last,model,meta,views,tactics,data.ledger);
    const priority=openingReview(+last,model,meta,data,tactics,bombs);
    const defuse=defuseReview(+last,model,meta,data.ledger,bombs);
    panel.textContent=!model.direct?'Для разбора нужна исходная DEM. В ZQ2 нет данных о флеш-ассистах.':
      !defuse&&!priority&&!cards.length?'Для этого игрока не хватает подтверждённых эпизодов.':
      'Время от конца закупки';
    const add=(card,tag,text)=>{
      const node=doc.createElement(tag);node.textContent=text;card.append(node);return node;
    };
    const advice=(card,text)=>{
      const note=add(card,'p','');
      note.className='advice';
      add(note,'b','На следующую игру');
      note.append(text);
    };
    if(defuse){
      const {index,margin,tap,restart,loss}=defuse;
      const card=doc.createElement('article');
      add(card,'strong','Раунд '+model.rounds[index].Number+' · '+(margin>0?'На второй дефьюз времени хватало':'Второй дефьюз начался слишком поздно'));
      const {fact,timing}=defuseText(defuse);
      add(card,'p',fact);
      add(card,'b',timing);
      for(const [tick,label] of [[tap,'Первый тап'],[restart,'Второй дефьюз'],[loss,'Гибель']]){
        const button=add(card,'button','');
        moment(button,model,index,tick,jump,label);
      }
      panel.append(card);
    }
    if(priority){
      const {side,gaps,trades}=priority,trade=trades.find(t=>t.support)??trades[0];
      const card=doc.createElement('article');
      const link=({index},at,label)=>{
        const button=add(card,'button','');
        moment(button,model,index,at,jump,label);
      };
      add(card,'strong',(side===3?'CT':'T')+' · Первый контакт в паре');
      add(card,'p','Дважды ты погиб первым. В обоих случаях тебя не разменяли. До конца окна размена никто из своих не нанёс урон этому сопернику.');
      for(const gap of gaps.slice(0,2))link(gap,gap.tick,'Без размена');
      add(card,'b','Раунд '+model.rounds[trade.index].Number+' · Сравняли составы, 4 в 4');
      add(card,'p',trade.support?
        'Вы с напарником успели попасть по одному сопернику. Когда ты погиб, напарник добил его следующим фрагом.':
        'Напарник разменял тебя следующим фрагом. Весь урон по этому сопернику он нанёс уже после твоей смерти.');
      if(trade.support)link(trade,trade.support,'Попадание напарника');
      link(trade,trade.tick,'Первая потеря');
      link(trade,trade.reply,'Размен');
      advice(card,trade.support?
        'Когда играете вдвоём, заранее назови угол и договорись, кто встречает первым. Задача второго — подключиться к той же дуэли ещё до размена.':
        'Перед парным выходом назови угол и дождись сигнала второго. Выходите друг за другом, чтобы соперник не успел уйти после первого контакта.');
      panel.append(card);
    }
    if(cards.length)add(panel,'p','Игра под флешку');
    for(const {index,start,tick,us,them,thrower,reply} of cards){
      const r=model.rounds[index],card=doc.createElement('article');
      const moments=[[start,'Ослепление'],[tick,'Фраг']];
      if(reply){
        add(card,'strong','Раунд '+r.Number+' · Фраг под флешку и ответный размен');
        add(card,'p',thrower?
          'Напарник забрал соперника под твою флешку. Следом погиб и сам. Составы снова сравнялись.':
          'Ты забрал соперника под флешку напарника. Следом погиб ты, и составы снова сравнялись.');
        add(card,'b',us+' в '+us+' → '+us+' в '+them+' → '+them+' в '+them);
        moments.push([reply,'Ответный фраг']);
      }else{
        add(card,'strong','Раунд '+r.Number+' · '+(us===them?'Сравняли составы':'Вышли в большинство'));
        add(card,'p',thrower?'Ты ослепил соперника. Напарник убил его, пока действовала твоя флешка.':
          'Напарник ослепил соперника. Ты успел убить его до конца эффекта.');
        add(card,'b',us+' в '+(them+1)+' → '+us+' в '+them);
        advice(card,thrower?'Повторите связку в паре. Предупреди о броске, чтобы напарник мог выйти под взрыв.':
          'Повторите связку в паре. Попроси напарника дать сигнал перед броском и подстрой пик под взрыв.');
      }
      for(const [at,label] of moments){
        const button=add(card,'button','');
        moment(button,model,index,at,jump,label);
      }
      panel.append(card);
    }
  };
}
