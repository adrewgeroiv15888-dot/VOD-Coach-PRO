// Hosted presentation only. No API client, storage, credentials or fragment handling here.
declare const __AQ_LOGO__:string;

export function mountLattice(guest:boolean,pin:{size:number;count:number;frames:number;map:string}){
  const get=(id:string)=>document.getElementById(id)!;
  const header=document.querySelector('header')!;
  const main=document.querySelector('main')!;
  const nav=document.createElement('nav');
  nav.setAttribute('aria-label','Навигация');
  nav.innerHTML=`<img alt="Aqviro"><small>Рабочая область</small>
    <button id="overview">Обзор стенда</button>
    ${guest?'<button id="view2">2D Replay</button><button id="view3">3D Replay</button>':
    '<button id="upload">Передача</button><button id="archive">Моя история</button>'}
    <small>Недоступно в v2</small>
    ${['Игроки','Оружие','Гранаты','Тактика','Эпизоды','Сравнение','AI Coach','Тренировки и цели']
      .map(name=>`<button disabled>${name}</button>`).join('')}
    <p>Стенд передаёт только тестовые позиции. Аналитика матча отключена.</p>`;
  const logo=nav.querySelector('img')!;
  const url=URL.createObjectURL(new Blob([Uint8Array.from(atob(__AQ_LOGO__),c=>c.charCodeAt(0))],{type:'image/png'}));
  logo.onload=logo.onerror=()=>URL.revokeObjectURL(url);
  logo.src=url;
  header.before(nav);
  header.innerHTML=`<button id="menu" aria-expanded="false" aria-label="Навигация">☰</button>
    <b>${guest?'Гостевой просмотр':'Личное хранилище'}</b><span id="map"></span><small>Синтетический стенд · v2</small>`;
  get('map').textContent=pin.map;
  const glyphs:Record<string,string>={
    overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
    archive:'M3 6h18v15H3z M6 3h12 M9 11h6',
    upload:'M4 15v6h16v-6 M12 3v13 M6 9l6-6 6 6',
    view2:'M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3z M9 3v15 M15 6v15',
    view3:'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10'
  };
  for(const b of nav.querySelectorAll('button[id]')){
    b.insertAdjacentHTML('afterbegin',`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${glyphs[b.id]}"/></svg>`);
  }
  document.querySelector('footer small')!.textContent=guest?
    'Синтетика · 2D показывает XY без этажей · фигуры условные · без голосов, оружия и расчёта видимости':
    'Закрытый контур · только fixture.zq2 · гостевой доступ выдаётся отдельно на 24 часа';
  const panel=document.createElement('div');
  panel.id='summary';
  panel.innerHTML=`<small>REPLAY LAB　 /　 SYNTHETIC V2</small><h1>de_lattice</h1>
    <p>Тест перемотки и смены камеры на синтетических позициях. Результатов игры нет.</p>
    <div><span>Раунды<b>24</b></span><span>Участники<b>10</b></span>
    <span>Записи позиций<b>${pin.frames.toLocaleString('ru')}</b></span>
    <span>Пакеты<b>${pin.count}</b></span><span>Файл<b>${(pin.size/1048576).toFixed(2)} МиБ</b></span></div>`;
  main.prepend(panel);
  const toggle=(show:boolean)=>{
    nav.classList.toggle('expanded',show);
    get('menu').setAttribute('aria-expanded',String(show));
  };
  get('menu').onclick=()=>toggle(!nav.classList.contains('expanded'));
  document.addEventListener('keydown',e=>{if(e.key==='Escape')toggle(false)});
  nav.addEventListener('click',()=>toggle(false));
  const mark=(id:string)=>nav.querySelectorAll('button').forEach(b=>b.setAttribute('aria-current',String(b.id===id)));
  const gate=get('gate'),controls=get('controls');
  const jump=(id:string,target:string)=>{
    mark(id);get(target).scrollIntoView({block:'start'});
  };
  get('overview').onclick=()=>{
    if(guest&&!controls.hidden){
      if(get('play').textContent==='Пауза')get('play').click();
      panel.hidden=!panel.hidden;
      get('overview').textContent=panel.hidden?'Обзор стенда':'К повтору';
      mark(panel.hidden?(get('flat').hidden?'view3':'view2'):'overview');
    }else jump('overview','summary');
  };
  mark('overview');
  if(!guest){
    get('send').textContent='Передать fixture.zq2';
    const history=get('history');
    history.insertAdjacentHTML('beforebegin','<h2 id="mine">Мои передачи</h2>');
    const upload=document.createElement('div');
    const account=get('account');
    const first=account.querySelector('p')!;
    first.textContent='Передать можно только исходный fixture.zq2. Для продолжения прерванной передачи выберите тот же файл.';
    account.insertBefore(upload,first);
    while(upload.nextSibling){
      const next=upload.nextSibling;
      upload.append(next);
      if(next===get('send'))break;
    }
    const change=(id:string)=>{
      panel.hidden=id!=='overview';
      upload.hidden=id==='archive';
      get('owner').querySelector('h1')!.textContent=account.hidden?'Доступ владельца':
        upload.hidden?'История передач':'Передача фикстуры';
      jump(id,id==='overview'?'summary':'owner');
    };
    const update=()=>{
      const locked=get('account').hidden;
      change('overview');
      for(const id of ['archive','upload'])(get(id) as HTMLButtonElement).disabled=locked;
    };
    new MutationObserver(update).observe(get('account'),{attributes:true,attributeFilter:['hidden']});
    for(const id of ['overview','upload','archive'])get(id).onclick=()=>change(id);
    update();
    return;
  }
  get('owner').remove();
  get('open-flat').insertAdjacentHTML('afterend','<p>Для смены 3D ↔ 2D выберите «Открыть повтор». Режим «Только 2D» не запрашивает сцену.</p>');
  get('time').insertAdjacentHTML('beforebegin','<output id="position" aria-label="Тик"></output>');
  const sync=()=>{
    const active=!controls.hidden;
    main.classList.toggle('live',active);
    panel.hidden=active;
    get('overview').textContent='Обзор стенда';
    mark(active?(get('flat').hidden?'view3':'view2'):'overview');
    (get('view3') as HTMLButtonElement).disabled=active&&get('mode').hidden;
  };
  for(const node of [controls,get('flat')])
    new MutationObserver(sync).observe(node,{attributes:true,attributeFilter:['hidden']});
  for(const flat of [true,false]){
    get(flat?'view2':'view3').onclick=()=>{
      if(!gate.hidden)get(flat?'open-flat':'open').click();
      else if(flat===get('flat').hidden)get('mode').click();
      else sync();
    };
  }
}
