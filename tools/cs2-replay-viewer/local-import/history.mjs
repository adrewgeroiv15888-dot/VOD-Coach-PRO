import {fragmentTime,playbackStart} from './timeline.mjs';

// The storage boundary is a closed schema. No report, filenames, names,
// timestamps from the filesystem, or references to a replay survive here.
const maps=new Set(['de_mirage','de_nuke','de_dust2','de_inferno','de_ancient','de_anubis',
  'de_train','de_overpass','de_vertigo','de_cache','—']);
export const knownMap=map=>maps.has(map)&&map!=='—';
// Only known map slugs may leave the page in a suggested download name.
export function replayLabel(map,round,rate,{number,slot,side,tick,stats}){
  const known=knownMap(map);
  const start=playbackStart(round),live=start>round.Start;
  const time=fragmentTime(tick-start,rate);
  const clock=time.padStart(9,'0').replace(':','m').replace(',','.')+'s';
  const team=side===3?'CT':'T';
  const title=(known?map:'Неизвестная карта')+' · R'+number+' · №'+slot+' · '+team+
    (live?' · после закупки ':' · от начала записи ')+time;
  const name=['Aqviro',known?map.slice(3):'unknown','R'+number,'P'+slot,team,
    (live?'':'record-')+clock,stats?'snapshot':'bookmark'].join('-')+'.aqreplay';
  return {title,name};
}

const limit=100;
const count=(n,max)=>Number.isInteger(n)&&n>=0&&n<=max;
const fields=['id','token','map','score','slot','played','rounds','stats'];
export function validEntry(e){
  return !!e&&Object.getPrototypeOf(e)===Object.prototype&&Object.keys(e).length===fields.length&&fields.every(k=>Object.hasOwn(e,k))&&
    typeof e.id==='string'&&/^[a-f0-9]{64}$/.test(e.id)&&
    typeof e.token==='string'&&/^[a-f0-9]{32}$/.test(e.token)&&maps.has(e.map)&&
    count(e.rounds,100)&&count(e.played,e.rounds)&&e.played>0&&count(e.slot,64)&&e.slot>0&&
    (e.score==='—'||(typeof e.score==='string'&&/^\d{1,3} : \d{1,3}$/.test(e.score)&&
      e.score.split(' : ').map(Number).reduce((a,b)=>a+b)===e.rounds))&&
    Array.isArray(e.stats)&&e.stats.length===5&&Object.keys(e.stats).length===5&&
    [0,1,2].every(i=>count(e.stats[i],8192)||e.stats[i]==='—')&&
    (e.stats[3]==='—'||typeof e.stats[3]==='string'&&/^\d{1,6}\.\d$/.test(e.stats[3]))&&
    (e.stats[4]==='—'||typeof e.stats[4]==='string'&&/^(\d{1,2}\.\d|100\.0)%$/.test(e.stats[4]))&&
    e.stats.some(x=>x!=='—');
}

const hex=bytes=>Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
export async function summary(data,model,slot){
  const p=data.players.find(x=>x.id===slot);
  if(!model.direct||!p?.played)return null;
  const entry={map:maps.has(data.map)?data.map:'—',score:data.score,slot,played:p.played,
    rounds:model.rounds.length,stats:[...p.stats]};
  // Equivalence of a summary and its round boundaries, not a global match ID.
  const identity=JSON.stringify([entry,model.rounds.map(r=>[r.Number,r.Start,r.Live,r.End,r.Winner])]);
  entry.id=hex(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(identity))));
  entry.token=hex(crypto.getRandomValues(new Uint8Array(16)));
  return validEntry(entry)?entry:null;
}

// Serialize read/check/write in one transaction. A stale tab cannot remove
// a newer insertion with the same digest after deletion and re-import.
export function change(rows,add,remove){
  if(!Array.isArray(rows)||rows.length>limit||Object.keys(rows).length!==rows.length||!rows.every(validEntry)||
     new Set(rows.map(e=>e.id)).size!==rows.length)throw Error('schema');
  if(remove)return rows.filter(e=>e.id!==remove.id||e.token!==remove.token);
  if(!add)return rows;
  if(!validEntry(add))throw Error('entry');
  if(rows.some(e=>e.id===add.id))throw Error('duplicate');
  if(rows.length>=limit)throw Error('limit');
  return [add,...rows];
}

function stored(add,remove){
  return new Promise((resolve,reject)=>{
    const request=indexedDB.open('aqviro.offline.history.v1',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('summaries');
    request.onerror=()=>reject(request.error);
    let blocked=false;
    request.onblocked=()=>{blocked=true;reject(Error('blocked'))};
    request.onsuccess=()=>{
      const db=request.result;
      try{
        if(blocked)return;
        const tx=db.transaction('summaries',add||remove?'readwrite':'readonly');
        const store=tx.objectStore('summaries');
        const read=store.get('v1');
        let rows;
        tx.onabort=()=>reject(tx.error);
        tx.oncomplete=()=>resolve(rows);
        read.onsuccess=()=>{
          try{
            rows=change(read.result===undefined?[]:read.result,add,remove);
            if(add||remove)store.put(rows,'v1');
          }catch(error){reject(error);tx.abort()}
        };
      }catch(error){reject(error)}
      finally{db.close()}
    };
  });
}

export function canPersist(win){
  return win.isSecureContext===true&&win.top===win&&
    ['http:','https:'].includes(win.location.protocol)&&['localhost','127.0.0.1','[::1]'].includes(win.location.hostname);
}

// Filter and order a copy. Equal values keep their insertion order.
const metrics={adr:3,kast:4};
export function orderedHistory(rows,map,order){
  const view=rows.filter(e=>!map||e.map===map);
  const [metric,direction]=order.split('-'),index=metrics[metric];
  if(order==='oldest')return view.reverse();
  if(index===undefined)return view;
  return view.sort((a,b)=>{
    const x=a.stats[index],y=b.stats[index];
    if(x==='—'||y==='—')return Number(x==='—')-Number(y==='—');
    return (parseFloat(x)-parseFloat(y))*(direction==='asc'?1:-1);
  });
}

// IndexedDB returns new objects. Never inherit a selection on re-insertion.
export function retainSelection(picked,rows){
  return picked.map(p=>rows.find(e=>e.id===p.id&&e.token===p.token)).filter(Boolean);
}

// Differences are between the displayed values. KAST is in percentage points.
export function historyDifference(pair){
  const [a,b]=pair;
  if(pair.length!==2||!validEntry(a)||!validEntry(b)||a.id===b.id)return null;
  return [...a.stats,a.played].map((x,i)=>{
    const y=i===5?b.played:b.stats[i];
    if(x==='—'||y==='—')return '—';
    const decimal=i===3||i===4;
    const delta=decimal?Math.round(parseFloat(y)*10)-Math.round(parseFloat(x)*10):y-x;
    return (delta>0?'+':'')+(decimal?(delta/10).toFixed(1):String(delta))+(i===4?' п. п.':'');
  });
}

const label=e=>e.map+' · №'+e.slot+' · '+e.id.slice(0,10);
const letters=['А','Б'];
function comparisonRow(name,stats){
  const tr=document.createElement('tr'),heading=document.createElement('th');
  heading.scope='row';
  heading.textContent=name;
  tr.append(heading);
  for(const value of [stats.slice(0,3).join(' / '),...stats.slice(3)])tr.insertCell().textContent=value;
  return tr;
}

export function mountHistory(el,who){
  const toggle=el('historyLocal'),save=el('historyAdd'),list=el('historyList'),status=el('historyStatus');
  const map=el('historyMap'),sort=el('historySort'),clear=el('historyClear'),table=el('historyRows');
  let memory=[],persistent=false,busy=false,current;
  let rows=[],picked=[],buttons=[];
  toggle.hidden=!canPersist(window);
  function controls(){
    toggle.disabled=busy;
    toggle.textContent=persistent?'Вернуться к памяти вкладки':'Открыть историю в браузере';
    save.disabled=busy||!current;
    save.textContent=current?'Добавить №'+current.slot+(persistent?' в браузер':' во вкладку'):'Нужна DEM со статистикой';
    el('historyMode').textContent=persistent?'Профиль браузера · этот адрес':'Память вкладки · до перезагрузки';
  }
  function compare(){
    for(const [e,button] of buttons){
      const i=picked.indexOf(e);
      button.textContent=i<0?'Выбрать':letters[i]+' · Убрать';
      button.setAttribute('aria-label',button.textContent+' · '+label(e));
      button.setAttribute('aria-pressed',String(i>=0));
      button.disabled=i<0&&picked.length===2;
    }
    clear.disabled=!picked.length;
    el('historyCount').textContent='Выбрано '+picked.length+' из 2';
    const delta=historyDifference(picked);
    el('historyComparison').hidden=!delta;
    table.replaceChildren();
    if(delta){
      picked.forEach((e,i)=>table.append(comparisonRow(letters[i]+' · '+label(e),[...e.stats,e.played])));
      table.append(comparisonRow('Б − А',delta));
    }
  }
  function draw(){
    const visible=orderedHistory(rows,map.value,sort.value);
    const metric=sort.value.split('-')[0];
    buttons=[];
    list.replaceChildren();
    let separated=false;
    for(const e of visible){
      if(!separated&&e.stats[metrics[metric]]==='—'){
        const heading=document.createElement('strong');
        heading.textContent='Нет данных по '+metric.toUpperCase();
        list.append(heading);
        separated=true;
      }
      const card=document.createElement('div'),title=document.createElement('b');
      title.textContent=e.map+' · '+e.score+' · №'+e.slot;
      const info=document.createElement('small');
      info.textContent='Дата неизвестна · Раунды '+e.played+'/'+e.rounds+' · DEM / Go · '+e.id.slice(0,10);
      const pick=document.createElement('button'),del=document.createElement('button');
      buttons.push([e,pick]);
      pick.onclick=()=>{
        if(picked.includes(e))picked=picked.filter(row=>row!==e);
        else if(picked.length<2)picked.push(e);
        compare();
      };
      del.textContent='Удалить';
      del.setAttribute('aria-label','Удалить · '+label(e));
      del.onclick=()=>{
        if(!busy&&confirm('Удалить только эту сводку? '+title.textContent+' · '+e.id.slice(0,10)))update(persistent,false,e);
      };
      const metricsRow=document.createElement('dl');
      for(const [name,value] of [['K / D / A',e.stats.slice(0,3).join(' / ')],['ADR',e.stats[3]],['KAST',e.stats[4]]]){
        const group=document.createElement('div'),key=document.createElement('dt'),stat=document.createElement('dd');
        key.textContent=name;stat.textContent=value;
        group.append(key,stat);metricsRow.append(group);
      }
      card.append(title,metricsRow,info,pick,' ',del);
      list.append(card);
    }
    status.textContent=rows.length?'Показано '+visible.length+' из '+rows.length+' · лимит '+limit:'Сводок пока нет. Добавьте игрока из разобранной DEM.';
    compare();
  }
  function load(next,target){
    const switched=persistent!==target;
    persistent=target;
    rows=next;
    const previous=map.value;
    const names=[...new Set(rows.map(e=>e.map))].sort();
    map.replaceChildren(new Option('Все карты',''),...names.map(m=>new Option(m==='—'?'Карта неизвестна':m,m)));
    if(!switched&&names.includes(previous))map.value=previous;
    if(switched)sort.value='newest';
    picked=switched?[]:retainSelection(picked,rows);
    el('historyTools').hidden=!rows.length;
    draw();
  }
  map.onchange=()=>{picked=[];draw()};
  sort.onchange=draw;
  clear.onclick=()=>{picked=[];compare()};
  async function update(target,add=false,remove=null){
    if(busy)return;
    busy=true;controls();
    try{
      const entry=add?await summary(current.data,current.model,current.slot):null;
      if(add&&!entry)throw Error('entry');
      const next=target?await stored(entry,remove):change(memory,entry,remove);
      if(!target)memory=next;
      load(next,target);
    }catch(error){
      const reason=error?.message;
      if(reason==='duplicate')status.textContent='Эта сводка уже добавлена.';
      else if(reason==='limit')status.textContent='Достигнут предел. Сначала удалите ненужную сводку.';
      else if(reason==='entry')status.textContent='Недостаточно проверенных данных.';
      else{
        load(memory,false);
        status.textContent='Операция не выполнена. Доступна только память вкладки.';
      }
    }finally{busy=false;controls()}
  }
  toggle.onclick=()=>{
    if(persistent||confirm('Только для выделенного локального адреса. Другие страницы этого адреса и пользователи профиля смогут читать сводки. Открыть хранилище браузера? Сводки вкладки не переносятся.'))update(!persistent);
  };
  save.onclick=()=>{if(current)update(persistent,true)};
  load(memory,false);controls();
  return (data,model)=>{
    const slot=+who.value;
    current=model.direct&&data.players[slot-1]?.played?{data,model,slot}:null;
    controls();
  };
}
