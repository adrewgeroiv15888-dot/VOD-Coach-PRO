import {slotText} from './session-names.mjs';
import {anchorLabel} from './timeline.mjs';
// Desktop uses the last survivor against at least one live opponent.
// Require both the recorded deaths and complete frames either side of that tick.
function lastStanding(id,row,r,model,rate){
  if(!r.Live||r.roster.size!==10||r.conflicts?.size||!model.confirmsAlive)return null;
  const side=row.side,alive=new Set(r.roster.keys()),events=row.eliminations;
  const allies=()=>[...alive].filter(p=>r.roster.get(p)===side);
  if(allies().length!==5||[...alive].some(p=>![2,3].includes(r.roster.get(p))))return null;
  if(!events.length)return null;
  const span=Math.floor(rate/4);
  if(!model.confirmsAlive(r,r.Live,Math.min(r.Live+span,events[0].tick-1),alive))return null;
  let candidate=null;
  for(let i=0;i<events.length;){
    const start=i,tick=events[i].tick,before=new Set(alive);
    // Apply simultaneous losses together. No transient 1vX based on array order.
    while(i<events.length&&events[i].tick===tick){
      if(!alive.delete(events[i++].victim))return null;
    }
    if(!alive.has(id)||alive.size<2||allies().length!==1||candidate)continue;
    const from=Math.max(r.Live,tick-span,(events[start-1]?.tick??0)+1);
    const to=Math.min(r.End,tick+span,(events[i]?.tick??Infinity)-1);
    if(!model.confirmsAlive(r,from,tick-1,before)||!model.confirmsAlive(r,tick+1,to,alive))return null;
    candidate={opponents:alive.size-1,losses:events.slice(start,i).filter(e=>r.roster.get(e.victim)===side)};
  }
  return candidate;
}

export function episodeView(player,model,rate,tactics){
  if(!model.direct||!player||!tactics||!Number.isSafeInteger(rate)||rate<=0)return null;
  const id=player.id,groups=[];
  tactics.rows.forEach((row,index)=>{
    const r=model.rounds[index],kills=row.duels.filter(e=>e.by===id);
    const multi=kills.length>=2?kills:[];
    const opening=row.openings.filter(e=>e.by===id||e.victim===id);
    const clutch=lastStanding(id,row,r,model,rate);
    if(!multi.length&&!opening.length&&!clutch)return;
    const evidence=new Set([...multi,...opening,...(clutch?.losses??[])]);
    if(clutch)for(const e of row.duels){
      if(e.tick>=clutch.losses[0].tick&&(e.by===id||e.victim===id))evidence.add(e);
    }
    const events=row.eliminations.filter(e=>evidence.has(e));
    groups.push({index,number:row.number,side:row.side,won:row.won,multi,opening,clutch,events});
  });
  return groups;
}

export function mountEpisodes(data,model,rate,who,round,jump){
  const doc=who.ownerDocument,el=id=>doc.getElementById(id),make=tag=>doc.createElement(tag);
  const list=el('episodeList'),filters=el('episodeFilters'),tab=el('showEpisodes'),show=tab.onclick;
  const name=id=>{
    const label=doc.createElement('bdi');
    slotText(label,data.players[id-1]?.name||'—');
    return label;
  };
  const categories=[['Все',()=>true],['2K+',g=>g.multi.length],['Открытие',g=>g.opening.length],['1vX',g=>g.clutch]];
  let active=0,last,view,groups;
  function mark(){
    for(const card of list.children)card.classList.toggle('current',card.dataset.round===round.value);
  }
  function paint(){
    filters.replaceChildren();list.replaceChildren();
    const note=el('episodeNote');
    if(!groups){
      note.textContent=model.direct?'Не хватает согласованных событий или данных о составе.':'Эпизоды недоступны в ZQ2. Откройте исходную DEM.';
      return;
    }
    categories.forEach(([title,test],i)=>{
      const button=make('button');
      button.textContent=title+' · '+groups.filter(test).length;
      button.setAttribute('aria-pressed',String(i===active));
      button.onclick=()=>{active=i;paint()};
      filters.append(button);
    });
    const visible=groups.filter(categories[active][1]);
    note.textContent=visible.length?'По раундам · выберите событие для просмотра':'Нет подтверждённых эпизодов этого типа.';
    for(const g of visible){
      const card=make('section'),title=make('strong'),tags=make('div');
      card.dataset.round=g.index;
      title.textContent='R'+g.number+' · '+(g.side===3?'CT':'T')+' · '+(g.won===null?'Исход неизвестен':g.won?'Победа':'Поражение');
      tags.textContent=[g.multi.length&&g.multi.length+'K',g.opening.length&&'Открытие',g.clutch&&'1v'+g.clutch.opponents].filter(Boolean).join(' · ');
      card.append(title,tags);
      const first=g.events[0].tick,end=g.events.at(-1).tick;
      if(end>first){
        const interval=make('small');
        interval.textContent='Между событиями · '+((end-first)/rate).toFixed(2)+' с';
        card.append(interval);
      }
      for(const e of g.events){
        const button=make('button'),at=make('small');
        button.dataset.victim=e.victim;
        const kind=g.clutch?.losses.includes(e)?'Потеря союзника':e.by===last.id?'Фраг':'Смерть';
        at.textContent=anchorLabel(button,model,g.index,e.tick,jump);
        button.append(at,kind+(g.opening.includes(e)?' в открытии':'')+' · ',name(e.by),' → ',name(e.victim),' · '+e.weapon+(e.hs?' · HS':''));
        card.append(button);
      }
      list.append(card);
    }
    list.scrollTop=0;mark();
  }
  function update(tactics){
    view=tactics;
    if(el('episodePanel').hidden)return;
    const player=data.players[+who.value-1];
    if(last===player){mark();return}
    last=player;active=0;
    groups=episodeView(player,model,rate,view);
    paint();
  }
  filters.replaceChildren();list.replaceChildren();el('episodeNote').textContent='';
  tab.onclick=()=>{show();update(view)};
  return update;
}
