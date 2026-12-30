const throws=new Map(Object.entries({smoke:'Дым',hegrenade:'HE',molotov:'Молотов',incendiary:'Зажигательная',flashbang:'Флеш',decoy:'Ложная',unknown:'Тип неизвестен'}));
const damage=new Map([['HE Grenade','HE'],['Molotov','Молотов'],['Incendiary Grenade','Зажигательная']]);
const count=v=>Number.isSafeInteger(v)&&v>=0;

// Classify the target in the event round, never by a player's starting side.
export function utilityView(player,model,source){
  if(!model.direct||!player?.played||!Array.isArray(source?.Events)||!source.Events.length||source.Events.length>4096)return null;
  const id=player.id,totals=source.Totals?.[id];
  if(!totals)return null;
  const items=[],groups=new Map();
  let thrown=0,hp=0,blinds=0;
  for(const e of source.Events){
    if(!count(e?.By)||!e.By||!count(e.Tick))return null;
    if(e.By!==id)continue;
    const index=model.rounds.findLastIndex(r=>r.Start<=e.Tick&&e.Tick<=r.End);
    const r=model.rounds[index],side=r?.roster.get(id);
    if(![2,3].includes(side)||r.conflicts?.has(id))return null;
    let text;
    if(throws.has(e.Kind)){
      if(e.Target!=null||e.HP!=null||e.Seconds!=null)return null;
      const name=throws.get(e.Kind);
      groups.set(name,(groups.get(name)||0)+1);
      thrown++;
      const xyz=Array.isArray(e.XYZ)&&e.XYZ.length===3&&e.XYZ.every(v=>Number.isFinite(v)&&Math.abs(v)<=1e6);
      text='Бросок · '+name+(xyz?' · XYZ '+e.XYZ.map(Math.round).join(' / '):'');
    }else{
      const team=r.roster.get(e.Target);
      const known=count(e.Target)&&e.Target>0&&[2,3].includes(team)&&!r.conflicts?.has(e.Target);
      const enemy=known&&side!==team;
      const target=!known?'Цель неизвестна':e.Target===id?'Сам':(enemy?'Противник':'Союзник')+' №'+e.Target;
      if(e.Kind==='blind'){
        if(!(Number.isFinite(e.Seconds)&&e.Seconds>0&&e.Seconds<=60))return null;
        if(enemy)blinds++;
        if(!known)blinds=NaN;
        text='Ослепление · '+target+' · '+(e.Seconds<.01?'<0.01':e.Seconds.toFixed(2))+' с';
      }else if(damage.has(e.Kind)){
        const measured=count(e.HP)&&e.HP>0&&e.HP<=100;
        if(enemy)hp+=measured?e.HP:NaN;
        if(!known)hp=NaN;
        text=damage.get(e.Kind)+' · '+target+' · '+(measured?'−'+e.HP:'—')+' HP';
      }else return null;
    }
    items.push({index,tick:e.Tick,text,isThrow:throws.has(e.Kind)});
  }
  const checked=(n,v)=>count(n)&&n===v?n:'—';
  const total=checked(thrown,totals.Throws);
  return {items,groups:total==='—'?[]:[...groups],metrics:[total,checked(hp,totals.Damage),
    checked(blinds,totals.Blinds),count(totals.FlashAssists)?totals.FlashAssists:'—']};
}

// Sum only a complete, stable roster. Starting teams persist through side switches.
export function teamUtility(player,players,model,views){
  if(!model.direct||!model.score||model.score==='—'||![2,3].includes(player.side)||
     players.some(p=>![2,3].includes(p.side)||p.played!==model.rounds.length)||
     model.rounds.some(r=>r.conflicts?.size||r.roster.size!==players.length))return null;
  const members=players.filter(p=>p.side===player.side);
  if(members.length<2)return null;
  const totals=members.map(p=>views.get(p.id)?.metrics);
  return [0,1,2,3].map(i=>totals.every(row=>count(row?.[i]))?
    totals.reduce((n,row)=>n+row[i],0):'—');
}

export function mountUtility(data,model,source,who,round,jump){
  const doc=who.ownerDocument,el=id=>doc.getElementById(id),list=el('utilityEvents');
  const views=new Map(data.players.map(p=>[p.id,utilityView(p,model,source)]));
  let last;
  return ()=>{
    const player=data.players[+who.value-1];
    if(last!==player){
      last=player;
      const view=views.get(player.id);
      const team=view&&teamUtility(player,data.players,model,views);
      el('utilityTeam').textContent=team?
        'Команда с игроком · Броски '+team[0]+' · Урон '+team[1]+' HP · Ослепления '+team[2]+' · Флеш-ассисты '+team[3]:
        'Командный итог недоступен';
      el('utilityMetrics').replaceChildren(...['Броски','Урон врагам, HP','Ослепления врагов','Флеш-ассисты'].map((title,i)=>{
        const card=doc.createElement('div'),n=doc.createElement('b');
        n.textContent=view?.metrics[i]??'—';card.append(n,title);return card;
      }));
      el('utilityGroups').replaceChildren(...(view?.groups||[]).map(([name,n])=>{
        const tag=doc.createElement('span');tag.textContent=name+' · '+n;return tag;
      }));
      list.replaceChildren();
      for(const e of view?.items||[]){
        const b=doc.createElement('button'),at=doc.createElement('small');
        b.dataset.round=e.index;
        at.textContent='R'+data.rounds[e.index].number+' · '+e.tick;
        b.append(at,e.text);b.onclick=()=>jump(e.index,e.tick);list.append(b);
      }
      el('utilityNote').textContent=!model.direct?'В ZQ2 личная статистика недоступна. Откройте DEM.':
        !view?'Недостаточно согласованных событий или данных о составе.':
        !view.items.length?'Нет подтверждённых событий игрока.':
        'Выберите событие для повтора в 2D. XYZ — первая позиция снаряда. Время ослепления указано для каждого события.';
    }
    let first;
    for(const b of list.children){
      const active=b.dataset.round===round.value;
      b.classList.toggle('in-round',active);
      if(active&&!first)first=b;
    }
    if(first)list.scrollTop=first.offsetTop;
    else list.scrollTop=0;
  };
}
