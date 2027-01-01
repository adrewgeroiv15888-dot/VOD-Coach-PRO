import {anchorLabel} from './timeline.mjs';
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
