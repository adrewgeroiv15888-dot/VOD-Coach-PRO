import {anchorLabel} from './timeline.mjs';
const throws=new Map(Object.entries({smoke:'Дым',hegrenade:'Осколочная',molotov:'Молотов',incendiary:'Зажигательная',flashbang:'Флешка',decoy:'Ложная',unknown:'Тип неизвестен'}));
const damage=new Map([['HE Grenade','hegrenade'],['Molotov','molotov'],['Incendiary Grenade','incendiary']]);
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
    const type=e.Kind==='blind'?'flashbang':damage.get(e.Kind)??e.Kind;
    let text,enemyHP;
    if(throws.has(e.Kind)){
      if(e.Target!=null||e.HP!=null||e.Seconds!=null)return null;
      const name=throws.get(e.Kind);
      groups.set(name,(groups.get(name)||0)+1);
      thrown++;
      text='Бросок · '+name;
    }else{
      const team=r.roster.get(e.Target);
      const known=count(e.Target)&&e.Target>0&&[2,3].includes(team)&&!r.conflicts?.has(e.Target);
      const enemy=known&&side!==team;
      const target=!known?'Цель неизвестна':e.Target===id?'Сам':(enemy?'Противник':'Союзник')+' №'+e.Target;
      if(e.Kind==='blind'){
        if(!(Number.isFinite(e.Seconds)&&e.Seconds>0&&e.Seconds<=60))return null;
        if(enemy)blinds++;
        if(!known)blinds=NaN;
        text='Флешка · Ослепление · '+target+' · '+(e.Seconds<.01?'<0.01':e.Seconds.toFixed(2))+' с';
      }else if(damage.has(e.Kind)){
        const measured=count(e.HP)&&e.HP>0&&e.HP<=100;
        if(enemy){enemyHP=measured?e.HP:NaN;hp+=enemyHP}
        if(!known)hp=NaN;
        text=throws.get(type)+' · '+target+' · '+(measured?'−'+e.HP:'—')+' HP';
      }else return null;
    }
    items.push({index,tick:e.Tick,type,enemyHP,text,isThrow:throws.has(e.Kind)});
  }
  items.sort((a,b)=>a.tick-b.tick);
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

// Each channel reconciles independently. A damage record can exist without
// a projectile record. A flash event counts a target, not a grenade.
export function utilityTypes(view){
  const [total,hp,blinds]=view.metrics;
  const rows=[];
  for(const [type,name] of throws){
    const events=view.items.filter(e=>e.type===type);
    if(!events.length)continue;
    const n=count(total)?events.filter(e=>e.isThrow).length:'—';
    const effect=type==='flashbang'?'Ослепления · '+blinds:
      [...damage.values()].includes(type)?
        (count(hp)?events.reduce((v,e)=>v+(e.enemyHP??0),0):'—')+' HP':'';
    rows.push({type,name,n,effect});
  }
  return rows;
}

export function mountUtility(data,model,views,who,round,jump){
  const doc=who.ownerDocument,el=id=>doc.getElementById(id),list=el('utilityEvents');
  const groups=el('utilityGroups'),all=el('utilityAll'),note=el('utilityNote');
  let last;
  function mark(){
    let first;
    for(const b of list.children){
      const active=b.dataset.round===round.value;
      b.classList.toggle('in-round',active);
      if(active&&!b.hidden&&!first)first=b;
    }
    list.scrollTop=first?.offsetTop??0;
  }
  function summary(row,title,values){
    row.replaceChildren();
    const th=doc.createElement('th');
    th.scope='row';th.textContent=title;row.append(th);
    for(const value of values)row.insertCell().textContent=value;
  }
  return ()=>{
    const player=data.players[+who.value-1];
    if(last===player){mark();return}
    last=player;
    const view=views.get(player.id);
    el('utilitySummary').hidden=!view;
    for(const node of [list,groups,el('utilityMetrics'),el('utilityTeam')])node.replaceChildren();
    all.onclick=null;
    if(!view){
      note.textContent=model.direct?'Недостаточно событий или данных о составе.':'В ZQ2 нет статистики гранат. Откройте DEM.';
      return;
    }
    const team=teamUtility(player,data.players,model,views);
    summary(el('utilityMetrics'),'Вы · №'+player.id,view.metrics);
    summary(el('utilityTeam'),'Команда',team??Array(4).fill('—'));
    function filter(type){
      all.setAttribute('aria-pressed',String(!type));
      for(const b of groups.children)b.setAttribute('aria-pressed',String(b.dataset.type===type));
      for(const b of list.children)b.hidden=!!type&&b.dataset.type!==type;
      const n=list.querySelectorAll('button:not([hidden])').length;
      note.textContent=n?'По времени · '+n+' из '+view.items.length+' событий. Нажмите для повтора.':'Нет записанных событий игрока.';
      mark();
    }
    all.onclick=()=>filter();
    for(const {type,name,n,effect} of utilityTypes(view)){
      const b=doc.createElement('button'),bar=doc.createElement('meter');
      b.dataset.type=type;b.onclick=()=>filter(type);
      const total=view.metrics[0];
      bar.hidden=!count(n)||!total;
      bar.setAttribute('aria-hidden','true');
      if(!bar.hidden){bar.max=total;bar.value=n}
      for(const text of [name,count(n)?total?n+' из '+total:'0':'—',effect]){
        const span=doc.createElement('span');span.textContent=text;b.append(span);
      }
      b.insertBefore(bar,b.children[1]);groups.append(b);
    }
    for(const e of view.items){
      const b=doc.createElement('button'),at=doc.createElement('small');
      b.dataset.round=e.index;b.dataset.type=e.type;
      at.textContent='Р'+data.rounds[e.index].number+' · '+anchorLabel(b,model,e.index,e.tick,jump);
      b.append(at,e.text);list.append(b);
    }
    filter();
  };
}

// Direct Worker metadata only. ZQ2/bookmarks never supply this evidence.
export async function unpackUtility(meta){
  const u=meta.Utility;
  if(!u||!Object.hasOwn(u,'EventsGzipV1'))return;
  const text=u.EventsGzipV1,limit=128*1024;
  if(typeof text!=='string'||text.length>limit||Object.hasOwn(u,'Events')||
     Object.keys(u).length!==2||!u.Totals)throw Error('utility');
  const bytes=atob(text);
  if(bytes.length<18||btoa(bytes)!==text)throw Error('encoding');
  const gzip=Uint8Array.from(bytes,c=>c.charCodeAt(0));
  const size=new DataView(gzip.buffer).getUint32(gzip.length-4,true);
  if(!size||size>limit||gzip[3]!==0)throw Error('size');
  // Drain to EOF for the browser's gzip CRC32/trailer validation. Never
  // trust ISIZE alone or allocate an unbounded Response.arrayBuffer().
  const reader=new Blob([gzip]).stream().pipeThrough(new DecompressionStream('gzip')).getReader();
  const out=new Uint8Array(size);
  let offset=0;
  for(;;){
    const {done,value}=await reader.read();
    if(done)break;
    if(value.length>size-offset){await reader.cancel();throw Error('size')}
    out.set(value,offset);offset+=value.length;
  }
  if(offset!==size)throw Error('size');
  const json=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(out);
  const events=JSON.parse(json);
  if(!Array.isArray(events)||!events.length||events.length>4096)throw Error('events');
  const slot=v=>count(v)&&v>0&&v<=meta.Players.length;
  const seen=new Set();
  let previous=0;
  for(const e of events){
    if(!slot(e?.By)||!count(e.Tick)||e.Tick<previous||
       !meta.Rounds.some(r=>r.Start<=e.Tick&&e.Tick<=r.End))throw Error('anchor');
    previous=e.Tick;
    const row={Tick:e.Tick,By:e.By,Kind:e.Kind};
    if(throws.has(e.Kind)){
      if(e.XYZ!==undefined){
        if(!Array.isArray(e.XYZ)||e.XYZ.length!==3||
           !e.XYZ.every(v=>Number.isFinite(v)&&Math.abs(v)<=1e6))throw Error('position');
        row.XYZ=e.XYZ;
      }
    }else{
      if(e.Target!==undefined){
        if(!slot(e.Target))throw Error('target');
        row.Target=e.Target;
      }
      if(e.Kind==='blind'){
        if(!Number.isFinite(e.Seconds)||e.Seconds<=0||e.Seconds>60)throw Error('duration');
        row.Seconds=e.Seconds;
      }else if(damage.has(e.Kind)){
        if(e.HP!==undefined){
          if(!count(e.HP)||!e.HP||e.HP>100)throw Error('damage');
          row.HP=e.HP;
        }
      }else throw Error('kind');
    }
    const key=JSON.stringify(row);
    if(seen.has(key)||key!==JSON.stringify(e))throw Error('duplicate or shape');
    seen.add(key);
  }
  if(json!==JSON.stringify(events))throw Error('noncanonical');
  meta.Utility={Events:events,Totals:u.Totals};
}
