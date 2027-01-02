const bombLabels=new Map([
  ['plant_begin','Начало установки'],['plant_aborted','Установка прервана'],['planted','Установлена'],
  ['defuse_start','Начало разминирования'],['defuse_aborted','Разминирование прервано'],
  ['defused','Обезврежена'],['exploded','Взрыв']
]);
const icons={start:'|◂',live:'▷',end:'▸|',kill:'У',bomb:'C4',utility:'Г'};

export function fragmentTime(ticks,rate){
  const ms=Math.round(1000*ticks/rate);
  if(!Number.isSafeInteger(ms)||ms<0||!Number.isFinite(rate)||rate<=0)return '—';
  return Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0')+','+String(ms%1000).padStart(3,'0');
}

// Only a recorded boundary strictly inside the round can trim its start.
export function liveBoundary(r){
  return Number.isSafeInteger(r.Live)&&r.Live>r.Start&&r.Live<r.End?r.Live:null;
}
export const playbackStart=r=>liveBoundary(r)??r.Start;

export function anchorLabel(button,model,index,tick,jump){
  const r=model.rounds[index];
  button.dataset.tick=tick;
  if(!r||!Number.isSafeInteger(tick)||tick<r.Start||tick>r.End){
    button.disabled=true;return 'Нет точного момента';
  }
  if(tick<playbackStart(r)){
    button.disabled=true;return 'До конца закупки · повтор недоступен';
  }
  button.onclick=()=>jump(index,tick,button);
  return (liveBoundary(r)===null?'От начала записи раунда · ':'')+fragmentTime(tick-playbackStart(r),model.rate);
}

// Keep the complete index for round ownership. Slice only the displayed rail.
export function playbackRow(row){
  if(row.live===null)return row;
  const marks=row.marks.filter(m=>m.tick>=row.live);
  const excluded=row.marks.filter(m=>m.kind!=='start'&&m.tick<row.live).length;
  return {...row,start:row.live,marks,excluded};
}

// Index once per report. As in Go recordedRound, an event on a shared
// boundary belongs to the later round. Never merge records by tick.
export function indexTimeline(rounds,players,kills,bombs,views){
  const rows=rounds.map(r=>{
    const live=liveBoundary(r);
    const marks=[{tick:r.Start,kind:'start',text:'Начало фрагмента'}];
    if(live!==null)marks.push({tick:live,kind:'live',text:'Конец закупки'});
    return {start:r.Start,end:r.End,live,marks};
  });
  function add(tick,kind,text){
    if(!Number.isSafeInteger(tick)||tick<=0)return;
    const row=rows.findLast(r=>r.start<=tick);
    if(row&&tick<=row.end)row.marks.push({tick,kind,text});
  }
  const slot=id=>Number.isSafeInteger(id)&&id>0&&id<=players.length?'№'+id:'—';
  for(const k of kills||[]){
    if(slot(k?.victim)!=='—')add(k.tick,'kill','Убийство · '+slot(k.by)+' → '+slot(k.victim));
  }
  for(const e of bombs||[]){
    if(bombLabels.has(e?.eventType))add(e.tick,'bomb','C4 · '+bombLabels.get(e.eventType));
  }
  for(const [id,view] of views||[]){
    for(const e of view?.items||[])add(e.tick,'utility',slot(id)+' · '+e.text);
  }
  for(const row of rows){
    row.marks.push({tick:row.end,kind:'end',text:'Конец фрагмента'});
    row.marks.sort((a,b)=>a.tick-b.tick);
  }
  return rows;
}

// Group by screen distance from the first mark, avoiding a chain of
// adjacent events swallowing the entire round. Seeking uses the raw tick.
export function groupsForWidth({marks,start,end},width){
  const groups=[];
  for(const mark of marks){
    const left=Math.round((mark.tick-start)/(end-start)*Math.max(0,width-30));
    const last=groups.at(-1);
    if(last&&left-last.left<33)last.items.push(mark);
    else groups.push({left,items:[mark]});
  }
  return groups;
}

// Whole-second guide labels are offsets from the visible start, never events or rules time.
export function guides({start,end},rate,width){
  const seconds=(end-start)/rate;
  const slots=Math.min(8,Math.floor((width-30)/76));
  const step=[1,2,5,10,15,20,30,60,120,300,600,1200,3600].find(n=>n*slots>=seconds);
  const labels=[];
  if(!step||!Number.isSafeInteger(rate)||rate<=0)return labels;
  for(let offset=0;offset<seconds;offset+=step){
    const x=(width-30)*offset/seconds;
    if(x+50>width)break;
    labels.push({left:x,label:fragmentTime(offset*rate,rate).split(',')[0]});
  }
  return labels;
}

export function mountTimeline(el,seek){
  const rail=el('timeMarks'),panel=el('markPanel'),list=el('markList'),all=el('allMarks');
  let row,rate,opener,lastTick,width;
  const time=tick=>fragmentTime(tick-row.start,rate);
  const describe=m=>time(m.tick)+' · '+m.text;
  function close(){
    panel.hidden=true;
    opener?.setAttribute('aria-expanded','false');
    opener=null;
    list.replaceChildren();
  }
  function dismiss(){
    const target=opener?.isConnected?opener:all;
    close();target.focus();
  }
  function jump(tick){
    if(opener)close();
    seek.value=tick;
    seek.dispatchEvent(new Event('input'));
    seek.focus({preventScroll:true});
  }
  function show(button,items){
    if(opener===button)return dismiss();
    close();opener=button;
    button.setAttribute('aria-expanded','true');
    el('markTitle').textContent=(button===all?'Все отметки':'Группа отметок')+' · '+items.length;
    const entries=document.createDocumentFragment();
    for(const mark of items){
      const choice=document.createElement('button');
      choice.type='button';choice.textContent=describe(mark);
      choice.onclick=()=>jump(mark.tick);
      entries.append(choice);
    }
    list.append(entries);list.scrollTop=0;panel.hidden=false;
    list.firstElementChild.focus();
  }
  all.onclick=()=>show(all,row.marks);
  el('closeMarks').onclick=dismiss;
  panel.onkeydown=e=>{if(e.key==='Escape'){e.preventDefault();dismiss()}};

  function layout(){
    if(!row||width===rail.clientWidth)return;
    width=rail.clientWidth;
    const marks=document.createDocumentFragment();
    for(const {left,items} of groupsForWidth(row,width)){
      const button=document.createElement('button'),first=items[0];
      button.type='button';button.style.left=left+'px';
      if(items.length===1){
        button.dataset.kind=first.kind;
        button.textContent=icons[first.kind];
        button.title=describe(first);
        button.onclick=()=>jump(first.tick);
      }else{
        button.textContent=items.length>99?'99+':String(items.length);
        button.title='Выбрать отметку · '+items.length+' · '+time(first.tick)+' – '+time(items.at(-1).tick);
        button.setAttribute('aria-controls','markPanel');
        button.setAttribute('aria-expanded','false');
        button.onclick=()=>show(button,items);
      }
      button.setAttribute('aria-label',button.title);
      marks.append(button);
    }
    rail.replaceChildren(marks);
    el('timeGuides').replaceChildren(...guides(row,rate,width).map(({left,label})=>{
      const guide=document.createElement('span');
      guide.style.left=left+'px';guide.textContent=label;
      return guide;
    }));
  }
  new ResizeObserver(layout).observe(rail);
  function open(next,tickRate){
    close();row=playbackRow(next);rate=tickRate;lastTick=width=undefined;
    el('utilityKey').hidden=!row.marks.some(m=>m.kind==='utility');
    el('fragmentDuration').textContent=time(row.end);
    el('freezeLabel').textContent=row.live===null?'От начала записи раунда · конец закупки неизвестен':
      'От конца закупки'+(row.excluded?' · до конца закупки вне повтора: '+row.excluded:'');
    all.textContent='Все отметки · '+row.marks.length;
    layout();
  }
  function update(tick){
    if(tick===lastTick)return;
    lastTick=tick;
    const now=time(tick);
    el('fragmentTime').textContent=now;
    seek.setAttribute('aria-valuetext',now+(row.live===null?' от начала записи раунда':' от конца закупки'));
  }
  return {open,update};
}
