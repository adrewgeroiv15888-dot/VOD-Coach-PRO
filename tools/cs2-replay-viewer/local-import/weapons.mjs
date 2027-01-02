import {anchorLabel,liveBoundary} from './timeline.mjs';
import {playerRounds} from './player-stats.mjs';

const label=s=>typeof s==='string'&&s.length<=80&&s.trim()||'—';

// Only direct Go evidence can supply a weapon. Never infer it from equipment
// in adjacent frames, or attribute a killer's weapon to the assistant.
export function weaponEvents(model,source){
  if(!model.direct||!Array.isArray(source?.Events)||source.Events.length>8192)return null;
  const events=[];
  for(const e of source.Events){
    if(!Number.isSafeInteger(e?.Tick)||typeof e.HS!=='boolean'||typeof e.Flash!=='boolean')return null;
    events.push({tick:e.Tick,by:e.By,victim:e.Victim,assist:e.Assist,weapon:label(e.Weapon),hs:e.HS,flash:e.Flash});
  }
  return events;
}

function damageView(id,rounds,h){
  if(!Number.isSafeInteger(h?.Total)||h.Total<0||!Array.isArray(h.Events)||h.Events.length>8192)return null;
  const items=[];
  let total=0;
  for(const d of h.Events){
    if(!Number.isSafeInteger(d?.Tick)||!Number.isSafeInteger(d.Target)||d.Target<1||d.Target>64||
       !Number.isSafeInteger(d.HP)||d.HP<1||d.HP>100||label(d.Weapon)==='—')return null;
    const index=rounds.findIndex(r=>r.Start<=d.Tick&&d.Tick<=r.End);
    const r=rounds[index];
    if(!r||d.Tick===rounds[index+1]?.Start||r.conflicts?.has(d.Target)||
       ![2,3].includes(r.roster.get(d.Target))||r.roster.get(id)===r.roster.get(d.Target))return null;
    total+=d.HP;
    items.push({index,tick:d.Tick,kind:'Урон '+d.HP+' HP',hp:d.HP,weapon:label(d.Weapon),other:d.Target});
  }
  return total===h.Total?{total,items}:null;
}

export function weaponView(player,model,source){
  const events=weaponEvents(model,source);
  if(!events)return null;
  const split=playerRounds(player,model.rounds,events);
  if(!split)return null;
  const id=player.id,items=[],groups=new Map();
  function group(weapon){
    if(!groups.has(weapon))groups.set(weapon,{weapon,kills:0,hs:0,deaths:0,shots:'—'});
    return groups.get(weapon);
  }
  const shots=source.Shots?.[id];
  if(shots&&typeof shots==='object'&&!Array.isArray(shots)){
    for(const [key,n] of Object.entries(shots)){
      if(Number.isSafeInteger(n)&&n>0)group(label(key)).shots=n;
    }
  }
  const assists=split.rows[0].assists!=='—';
  for(const e of events){
    if(e.by!==id&&e.victim!==id&&e.assist!==id)continue;
    const index=model.rounds.findIndex(r=>r.Start<=e.tick&&e.tick<=r.End);
    if(index<0)continue;
    const r=model.rounds[index];
    if(e.victim===id){
      group(e.weapon).deaths++;
      items.push({index,tick:e.tick,kind:'Смерть',weapon:e.weapon,other:e.by});
    }else if(e.by===id&&r.roster.get(id)!==r.roster.get(e.victim)){
      const row=group(e.weapon);
      row.kills++;
      if(e.hs)row.hs++;
      items.push({index,tick:e.tick,kind:e.hs?'Фраг · HS':'Фраг',weapon:e.weapon,other:e.victim});
    }else if(assists&&e.assist===id){
      items.push({index,tick:e.tick,kind:e.flash?'Флеш-ассист':'Ассист',weapon:'',other:e.victim});
    }
  }
  const damage=damageView(id,model.rounds,source.Damage?.[id]);
  if(damage){
    for(const e of damage.items){
      const g=group(e.weapon);
      g.hp=(g.hp??0)+e.hp;
      g.hurts=(g.hurts??0)+1;
      items.push(e);
    }
    for(const g of groups.values()){
      g.hp??=0;
      g.hurts??=0;
    }
    items.sort((a,b)=>a.tick-b.tick);
  }
  return {items,damage,groups:[...groups.values()].sort((a,b)=>b.kills-a.kills||b.deaths-a.deaths)};
}

// Compare event times, never infer a projectile hit from proximity.
export function awpReview(id,model,source,ledger,damage){
  const times=source?.AwpTimes?.[id],cards=[];
  if(!model.direct||!ledger||!damage||!Array.isArray(times)||times.length>512||
     times.length!==source.Shots?.[id]?.AWP||!Number.isSafeInteger(model.rate)||model.rate<=0||
     times.some((t,i)=>!Number.isSafeInteger(t)||t<=0||i&&times[i-1]>=t))return cards;
  for(const [index,r] of model.rounds.entries()){
    const live=liveBoundary(r),kills=ledger[index];
    if(live===null||!kills)continue;
    const death=kills.find(e=>e.victim===id);
    const series=[];
    for(const tick of times){
      if(tick<live||tick>=r.End||death&&tick>=death.tick)continue;
      if(series.length&&tick-series[0].tick>5*model.rate)series.length=0;
      const hits=damage.items.filter(h=>h.index===index&&h.tick===tick&&h.weapon==='AWP');
      const frags=kills.filter(k=>k.by===id&&k.tick===tick);
      if(frags.some(k=>!hits.some(h=>h.other===k.victim)||
          !source.Events.some(e=>e.Tick===tick&&e.By===id&&e.Victim===k.victim&&e.Weapon==='AWP'))){
        series.length=0;continue;
      }
      series.push({tick,hits,frags});
      if(series.length>1&&frags.length){
        // Don't skip a separate damage/kill event between displayed shots.
        const between=t=>t>=series[0].tick&&t<=tick&&!series.some(e=>e.tick===t);
        if(kills.some(k=>k.by===id&&between(k.tick))||
           damage.items.some(h=>h.index===index&&between(h.tick)))break;
        cards.push({index,series});break;
      }
      if(series.length===4)series.shift();
    }
    if(cards.length===3)break;
  }
  return cards;
}

function paintShots(panel,model,cards,jump){
  panel.replaceChildren();
  panel.hidden=!cards.length;
  if(!cards.length)return;
  const add=(parent,tag,text)=>{
    const node=panel.ownerDocument.createElement(tag);
    node.textContent=text;parent.append(node);return node;
  };
  add(panel,'strong','После выстрела · AWP');
  for(const {index,series} of cards){
    const card=add(panel,'article','');
    add(card,'b','Раунд '+model.rounds[index].Number+' · AWP');
    const last=series.length===2?'вторым':series.length===3?'третьим':'четвёртым';
    const count=series.at(-1).frags.length;
    const finish=count===1?'твой фраг':count===2?'два твоих фрага':'несколько твоих фрагов';
    add(card,'p',(series[0].frags.length?'В начале отрезка ты уже сделал фраг. ':'')+
      'Одновременно с '+last+' выстрелом в этом отрезке игра записала '+finish+'.');
    for(const [i,e] of series.entries()){
      const b=add(card,'button','');
      const at=anchorLabel(b,model,index,e.tick,jump);
      const info=e.hits.map(h=>'№'+h.other+' −'+h.hp+' HP').join(', ');
      b.textContent=at+' · Выстрел '+(i+1)+(info?' · '+info:'')+
        (e.frags.length?' · '+(e.frags.length===1?'фраг':'фрагов '+e.frags.length):'');
    }
  }
  add(panel,'small','На кнопках собраны записи за один момент. Совпадение по времени не доказывает попадание. Без записи об уроне нельзя говорить о промахе.');
}

export function mountWeapons(data,model,source,who,round,jump){
  const doc=who.ownerDocument,body=doc.getElementById('weaponRows'),list=doc.getElementById('weaponEvents');
  const summary=doc.getElementById('weaponDamage');
  let last;
  return ()=>{
    const player=data.players[+who.value-1];
    if(last!==player){
      last=player;
      const view=weaponView(player,model,source);
      const damage=view?.damage;
      paintShots(doc.getElementById('shotReview'),model,awpReview(player.id,model,source,data.ledger,damage),jump);
      summary.textContent=damage?damage.total+' HP по противникам · событий урона '+damage.items.length:
        model.direct?'Нет полной сверки потерь HP. Урон по оружию недоступен.':'';
      body.replaceChildren();
      for(const g of view?.groups||[]){
        const row=body.insertRow();
        for(const v of [g.weapon,g.kills,g.hs,g.deaths,g.shots,g.hp??'—',g.hurts??'—'])row.insertCell().textContent=v;
      }
      list.replaceChildren();
      for(const e of view?.items||[]){
        const b=doc.createElement('button');
        b.dataset.round=e.index;
        const at=doc.createElement('small');
        at.textContent='R'+data.rounds[e.index].number+' · '+anchorLabel(b,model,e.index,e.tick,jump);
        b.append(at,[e.kind,e.weapon,e.other?'№'+e.other:''].filter(Boolean).join(' · '));

        list.append(b);
      }
      doc.getElementById('weaponNote').textContent=!model.direct?'В ZQ2 названия оружия и статистика недоступны. Откройте DEM.':
        !view?'Нет согласованных данных о составе, участии и событиях.':
        view.items.length?'Выберите событие для перехода к моменту в повторе. Номер указывает на второго участника.':'У игрока нет подтверждённых событий K/D/A.';
    }
    for(const b of list.children)b.classList.toggle('in-round',b.dataset.round===round.value);
  };
}
