"use strict";
// The digest detects damaged files. It does not authenticate a match or an author.
// Treat even a matching document as untrusted, including every card string.
const labels={kill:"Твой фраг",death:"Гибель",opening:"Первый фраг",lost:"Первая потеря",awp:"Выстрел AWP",site:"У места установки"};
const integer=Number.isSafeInteger;
function check(ok){if(!ok)throw Error("Некорректная копия")}
function tuple(a,n){return Array.isArray(a)&&a.length===n}
function validate(data,version=1){
  check([1,2,3,4].includes(version));
  const keys=version===4?"cards,events,frames,lessons,map,methods,players,rate,rounds":version===3?"cards,frames,lessons,map,methods,players,rate,rounds":version===2?"cards,frames,map,methods,players,rate,rounds":"cards,frames,map,players,rate,rounds";
  check(data&&Object.keys(data).length===5+version&&Object.keys(data).sort().join()===keys);
  const {players,rate,rounds,frames,cards,map}=data;
  check(typeof map==="string"&&/^de_[a-z0-9_]{2,48}$/.test(map)&&Number.isFinite(rate)&&rate>=1&&rate<=1024);
  for(const [rows,max] of [[players,64],[rounds,256],[frames,600000],[cards,2048]])
    check(Array.isArray(rows)&&(rows===cards||rows.length)&&rows.length<=max);
  for(const p of players)check(tuple(p,10)&&p.every((v,i)=>v===null||
    (Number.isFinite(v)&&v>=0&&v<=1e6&&((i===4||i===5)||integer(v))))&&
    p[0]<=rounds.length&&p[5]<=100);
  if(version===2||(version>=3&&data.methods!==null)){
    check(tuple(data.methods,5));
    const [board,reported,post,all,last]=data.methods,p=players[0],n=p[0];
    check(n===rounds.length&&(board!==null||all!==null));
    check(board===null?reported===null&&post===null:
      [board,reported,post].every(v=>integer(v)&&v>=0&&v<=1e6)&&post<=board&&p[4]===board/n);
    check(all===null?last===null:integer(all)&&integer(last)&&last>=0&&last<=all&&all<=n&&
      Number.isFinite(p[5])&&Math.abs(100*all/n-p[5])<=.050001);
  }
  const samples=rounds.map((row,i)=>{
    check(tuple(row,6));
    const [n,start,live,end,won,side]=row;
    check(n===i+1&&integer(start)&&start>=0&&integer(end)&&end>start&&end<2**31&&
      (!i||start>=rounds[i-1][3])&&(live===null||integer(live)&&live>start&&live<end)&&
      [null,true,false].includes(won)&&[null,"T","CT"].includes(side));
    return new Map();
  });
  const inside=(n,t)=>integer(n)&&integer(t)&&rounds[n-1]&&t>=rounds[n-1][1]&&t<=rounds[n-1][3];
  const lineups=rounds.map(()=>new Map());
  let groups=0;
  for(const p of frames){
    check(tuple(p,7));
    const [n,t,id,x,y,side,alive]=p;
    check(inside(n,t)&&integer(id)&&id>=0&&id<players.length&&[x,y].every(v=>Number.isFinite(v)&&Math.abs(v)<=1e6)&&
      [0,1,2].includes(side)&&[null,0,1].includes(alive));
    const round=samples[n-1];
    if(!round.has(t)){check(++groups<=100000);round.set(t,new Map())}
    check(!round.get(t).has(id));
    round.get(t).set(id,p);
    const rd=rounds[n-1],team=lineups[n-1];
    if(t<(rd[2]??rd[1]))continue;
    if(!team.has(id))team.set(id,{side:null,last:-Infinity,dead:Infinity});
    const entry=team.get(id);
    if(side){
      if(entry.side===null)entry.side=side;
      if(entry.side!==side||(!id&&rd[5]&&side!==(rd[5]==="CT"?1:2)))entry.side=0;
    }
    if(alive===1)entry.last=Math.max(t,entry.last);
    if(alive===0)entry.dead=Math.min(t,entry.dead);
  }
  const text=v=>typeof v==="string"&&v.length<=500&&!/[\u0000-\u001f\u202a-\u202e\u2066-\u2069]/.test(v);
  const lines=v=>Array.isArray(v)&&v.length<=10&&v.every(text);
  for(const row of cards){
    check(tuple(row,10));
    const [kind,n,t,start,end,facts,meaning,action,stats,partial]=row;
    check(typeof kind==="string"&&Object.hasOwn(labels,kind)&&inside(n,t)&&inside(n,start)&&inside(n,end)&&start<=t&&t<=end&&
      lines(facts)&&text(meaning)&&text(action)&&lines(stats)&&typeof partial==="boolean");
  }
  const times=samples.map(m=>Array.from(m.keys()).sort((a,b)=>a-b));
  if(version>=3){
    check(Array.isArray(data.lessons)&&data.lessons.length>=(version===4?0:1)&&data.lessons.length<=3);
    const seen=new Set();
    for(const lesson of data.lessons){
      check(tuple(lesson,7));
      const [kind,n,start,end,loss,us,them]=lesson;
      check(["flash","retakeA","retakeB","first","second"].includes(kind)&&inside(n,start)&&inside(n,end)&&
        start<end&&!seen.has(n));
      seen.add(n);
      const [,,live,,won,side]=rounds[n-1];
      check(live!==null&&start>=live&&won!==null&&side!==null);
      if(kind==="first"||kind==="second"){
        check(integer(us)&&us===them&&us>=1&&us<=4&&inside(n,loss)&&loss>end);
      }else check(loss===null&&us===null&&them===null&&(kind==="flash"||side==="CT"));
      for(const t of loss===null?[start,end]:[start,end,loss]){
        const frame=times[n-1].findLast(x=>x<=t);
        check(frame>=live&&t-frame<=rate/4&&samples[n-1].get(frame).get(0)?.[5]===(side==="CT"?1:2));
      }
    }
  }
  const feeds=rounds.map(()=>[]);
  if(version===4){
    check(Array.isArray(data.events)&&data.events.length>0&&data.events.length<=rounds.length*players.length);
    let previous=0;
    for(const event of data.events){
      check(tuple(event,4)&&event.every(integer));
      const [n,t,a,v]=event;
      check(inside(n,t)&&rounds[n-1][2]!==null&&t>=rounds[n-1][2]&&t>=previous);
      const group=lineups[n-1],src=group.get(a),dst=group.get(v);
      check(src?.side&&dst?.side&&src.side!==dst.side&&src.last<src.dead&&src.dead>t&&
        dst.last<dst.dead&&dst.last<=t&&dst.dead>=t&&t-dst.last<=rate/4&&dst.dead-t<=rate/4&&
        !feeds[n-1].some(row=>row[3]===v));
      previous=t;
      feeds[n-1].push(event);
    }
  }
  return {...data,samples,times,lineups,feeds};
}
async function readFile(file){
  check(file.name.toLowerCase().endsWith(".aqreport")&&file.size>42&&file.size<=32*1024*1024+42);
  const bytes=new Uint8Array(await file.arrayBuffer()),body=bytes.subarray(42);
  const decode=new TextDecoder("utf-8",{fatal:true});
  const magic=decode.decode(bytes.subarray(0,10));
  check(/^AQREPORT[1234]\n$/.test(magic));
  const digest=new Uint8Array(await crypto.subtle.digest("SHA-256",body));
  check(digest.every((v,i)=>v===bytes[i+10]));
  return validate(JSON.parse(decode.decode(body)),Number(magic[8]));
}

const $=id=>document.getElementById(id),view=$("view"),nav=[...document.querySelectorAll("nav button")];
let report=null,revision=0,raf=0;
function node(tag,text,cls){
  const el=document.createElement(tag);
  if(text!=null)el.textContent=text;
  if(cls)el.className=cls;
  return el;
}
function button(label,action,cls){
  const el=node("button",label,cls);
  const version=revision;
  el.onclick=()=>{if(el.isConnected&&revision===version)action()};
  return el;
}
function stop(){cancelAnimationFrame(raf);raf=0}
// 1024px overviews with matching calibration from the desktop catalog and
// demoinfocs v5.3.0 examples/_assets/metadata. Never trust a filename or
// calibration supplied by an imported report. No map bytes in this build.
const radars={
  de_mirage:[-3230,1713,5,[
    "5de1cc16362e538dc5f4561a24661cb1fb1c15c77ec289e32b44c0fc07bfb85b",
    "af139a92cf929214f7c0ac35e2d8c82bad385d83e71eeaf7b955dac96467a136"]],
  de_dust2:[-2476,3239,4.4,["5b98bc494753bbe3414e829758fe40f5701e6dd3b6a271be8810c1fe1322542d"]],
  de_ancient:[-2953,2164,5,["a2f7b0f4af985fdc4985589a55ec0dc424dfd6dea65cb4a1b42a966b891d6aa4"]]
};
function project([left,top,scale],x,y){
  return [(x-left)/scale,(top-y)/scale];
}
async function readRadar(file,calibration){
  check(calibration&&file.size>=24&&file.size<=1024*1024);
  const bytes=await file.arrayBuffer(),header=new DataView(bytes);
  check(header.getUint32(0)===0x89504e47&&header.getUint32(16)===1024&&header.getUint32(20)===1024);
  const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
  check(calibration[3].includes(Array.from(hash,v=>v.toString(16).padStart(2,"0")).join("")));
  // Decode the very bytes checked above, even if the local file changes.
  const image=await createImageBitmap(new Blob([bytes],{type:"image/png"}));
  if(image.width!==1024||image.height!==1024){image.close();throw Error()}
  return image;
}
let speed=1,radar=null,focus=0,zoom=1,redraw=null;
window.addEventListener("resize",()=>redraw?.());
function clear(){
  radar?.close();radar=null;speed=1;focus=0;zoom=1;redraw=null;
  ++revision;
  stop();report=null;view.replaceChildren();view.hidden=true;
  $("clock-help").hidden=true;
  $("file").value="";$("status").textContent="";$("start").hidden=false;
  $("context").textContent="Только в этой вкладке";$("close").hidden=true;
  nav.forEach((b,i)=>{b.disabled=i!==0;b.removeAttribute("aria-current")});
}
$("close").onclick=clear;
$("choose").onclick=()=>$("file").click();
$("file").onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  clear();const version=revision;
  $("status").textContent="Читаем локальную копию…";
  try{
    const parsed=await readFile(file);
    if(version!==revision)return;
    report=parsed;
    $("start").hidden=true;$("close").hidden=false;view.hidden=false;
    $("clock-help").hidden=false;
    $("status").textContent="";
    $("context").textContent=report.map+" · "+report.rounds.length+" раундов · ты играешь под №1";
    nav.slice(1,9).forEach(b=>b.disabled=false);
    nav[9].disabled=!report.lessons?.length;
    show(1);
  }catch{
    if(version!==revision)return;
    clear();$("status").textContent="Отчёт не открыт. Нужна целая копия .aqreport версии 1–4 до 32 МиБ.";
  }
};
function clock(n,t){
  const live=report.rounds[n-1][2];
  if(live==null)return "Время неизвестно";
  if(t<live)return "Закупка";
  const s=Math.floor((t-live)/report.rate);
  return [Math.floor(s/60),s%60].map(v=>String(v).padStart(2,"0")).join(":");
}
function methodCard([board,event,post,all,last],p){
  const n=p[0],box=node("details",null,"aq-methods");
  // Keep exact half-tenths visible across toFixed and locale rounding.
  const adrLabel=hp=>(hp/n).toFixed((hp*20)%n===0&&(hp*10)%n!==0?2:1);
  const metrics=[board!=null?"ADR":"",all!=null?"KAST":""].filter(Boolean);
  box.append(node("summary","Как считаются твои показатели · "+metrics.join(" и ")));
  if(board!=null)box.append(node("div","ADR · Табло CS2 "+board+"/"+n+" = "+adrLabel(board)+
    " · По попаданиям до исхода "+event+"/"+n+" = "+adrLabel(event)),
    node("small","Противники потеряли "+(board-post)+" HP до исхода и "+post+" после. В попаданиях записано "+event+" HP до исхода."));
  if(all!=null)box.append(node("div","KAST · Размен всей группы "+all+"/"+n+" = "+p[5].toFixed(1)+
    "% · Только последней жертвы "+last+"/"+n+" = "+(last*100/n).toFixed(1)+"%"),
    node("small","Если напарник убивает соперника, размен получают все погибшие от него за последние 5,25 с или только последний. Фраги, ассисты и выживание считаются одинаково."));
  box.append(node("small","Сравнение по DEM. Формула FACEIT не подтверждена."));
  return box;
}
const fmt=v=>v==null?"—":v.toLocaleString("ru",{maximumFractionDigits:1});
function metric(label,value){
  const box=node("article");box.append(node("small",label),node("strong",value));return box;
}
function table(head,rows){
  const wrap=node("div",null,"scroll"),table=node("table");
  for(const [index,row] of [head,...rows].entries()){
    const tr=node("tr");
    for(const value of row)tr.append(node(index?"td":"th",value));
    table.append(tr);
  }
  wrap.append(table);view.append(wrap);
}
function stories(filter){
  const grid=node("div",null,"grid");
  for(const [kind,n,t,start,end,facts,meaning,action,stats,partial] of report.cards){
    if(!filter.includes(kind))continue;
    const el=node("article"),rd=report.rounds[n-1];
    el.append(node("b","Раунд "+n+" · "+clock(n,t)),node("h2",labels[kind]));
    el.append(node("p",[rd[5],rd[4]==null?null:rd[4]?"Победа":"Поражение"].filter(Boolean).join(" · "),"muted"));
    for(const line of facts)el.append(node("div",line));
    if(meaning)el.append(node("p",meaning));
    if(action)el.append(node("aside",action));
    if(stats.length)el.append(node("p",stats.join(" · "),"muted"));
    if(partial)el.append(node("p","Неполная запись"));
    if(rd[2]!=null&&t<rd[2]){
      el.append(node("p","Эпизод закупки недоступен в 2D.","muted"));
      grid.append(el);continue;
    }
    const links=node("div",null,"line");
    for(const [label,tick] of [["Событие · 2D",t],["Начало",Math.max(start,rd[2]??start)],["Конец",end]])
      links.append(button(label,()=>show(8,n,tick)));
    el.append(links);grid.append(el);
  }
  view.append(grid.childElementCount?grid:node("p","В этой копии нет подтверждённых эпизодов раздела."));
}
function lessons(){
  const grid=node("div",null,"grid");
  for(const [kind,n,start,end,loss,us,them] of report.lessons){
    const el=node("article",null,"lesson"),links=node("div",null,"line");
    const link=(label,t)=>links.append(button(label+" · 2D",()=>show(8,n,t)));
    let title,fact,meaning,action;
    if(kind==="flash"){
      title="Фраг под флешку напарника";
      fact="Напарник ослепил соперника. Ты успел забрать его до конца эффекта.";
      meaning="В момент фрага флешка работала в одну сторону — соперник был под эффектом, ты нет.";
      action="Повторите выход в паре. Напарник даёт сигнал перед броском, ты пикаешь под взрыв. Цель — попасть по сопернику до конца эффекта, самому не ослепнуть.";
      link("Флешка",start);link("Твой фраг",end);
    }else if(kind.startsWith("retake")){
      title="Ретейк вдвоём на "+kind.at(-1);
      fact="После установки ты разменял напарника. Остались 2 в 2.";
      meaning="Пока вас двое, один может прикрыть дефьюз. Если потеряете ещё одного, прикрывать дефьюз будет некому.";
      action="Если дошли до бомбы вдвоём, сразу скажи, кто садится. Второй встречает выход соперника.";
      link("Гибель напарника",start);link("Твой размен",end);
    }else{
      const second=kind==="second";
      title=us===1?"Двое против одного без размена":"Один соперник выиграл обе дуэли";
      fact=second?"После гибели напарника ты попал по тому же сопернику, но он успел убить и тебя.":
        "Напарник попал по сопернику, который тебя убил. Следом тот убил и напарника.";
      meaning="До первой потери у вас было "+(us+1)+" в "+them+". "+(us===1?
        "К моменту ответного попадания уже шла дуэль 1 в 1. Подстраховки у второго не осталось.":
        "После первой потери стало поровну, после второй осталось "+(us-1)+" в "+them+".");
      action=second?"Если планируете пик вдвоём, скажи первому, когда готов. Выходите по одному сигналу, пока оба можете дать урон.":
        "Если время позволяет, дождись от напарника «готов» перед пиком. Так у вас будет шанс попасть по одной цели ещё до первой потери.";
      link(second?"Гибель напарника":"Твоя гибель",start);link(second?"Твоё попадание":"Попадание напарника",end);
      link(second?"Твоя гибель":"Гибель напарника",loss);
    }
    el.append(node("b","Раунд "+n+" · "+clock(n,start)+" · "+report.rounds[n-1][5]),node("h2",title),
      node("p",fact),node("div",meaning),node("aside",action),links);
    grid.append(el);
  }
  view.append(grid);
}
function show(i,n=1,t=null){
  if(!report)return;
  stop();redraw=null;view.replaceChildren(node("h1",nav[i].textContent));
  nav.forEach((b,k)=>b.setAttribute("aria-current",String(i===k)));
  const {players,rounds}=report,p=players[0];
  if(i===1){
    const grid=node("div",null,"grid");
    const wins=rounds.filter(r=>r[4]===true).length;
    grid.append(metric("Твоя команда · счёт",rounds.some(r=>r[4]==null)?"—":wins+" : "+(rounds.length-wins)),
      metric("K / D / A",p.slice(1,4).map(fmt).join(" / ")),metric("ADR  ·  KAST",fmt(p[4])+"  ·  "+fmt(p[5])+(p[5]==null?"":"%")));
    view.append(grid);
    if(report.methods)view.append(methodCard(report.methods,p));
    view.append(node("h2","Что пересмотреть"));stories(["kill","death"]);
  }else if(i===2||i===4){
    const utility=i===4;
    table(utility?["Игрок","Броски","Урон","Ослеплено","Флеш-ассисты"]:["Игрок","Раунды","K","D","A","ADR","KAST %"],
      players.map((row,j)=>[j?"№"+(j+1):"№1 · ты",...(utility?row.slice(6):row.slice(0,6)).map(fmt)]));
  }else if(i===3){
    view.append(node("p","После выстрела AWP · смещение измеряется по прямой между двумя кадрами.","muted"));stories(["awp"]);
  }else if(i===5)stories(["opening","lost","site"]);
  else if(i===6)stories(Object.keys(labels));
  else if(i===7){
    const select=node("select");select.setAttribute("aria-label","Сравнить с игроком");
    players.slice(1).forEach((_,i)=>select.add(new Option("Игрок №"+(i+2),i+1)));
    if(!select.length){view.append(node("p","Нет второго игрока"));return}
    view.append(select);
    select.onchange=()=>{
      view.querySelector(".scroll")?.remove();
      const other=players[select.value];
      table(["Показатель","Ты",select.selectedOptions[0].text,"Разница"],
        ["Раунды","K","D","A","ADR","KAST, п.п."].map((key,k)=>[key,fmt(p[k]),fmt(other[k]),
          p[k]==null||other[k]==null?"—":fmt(p[k]-other[k])]));
    };
    select.onchange();
  }else if(i===8)replay(n,t);
  else if(i===9&&report.lessons)lessons();
  window.scrollTo(0,0);
}
nav.slice(1,10).forEach((b,i)=>b.onclick=()=>show(i+1));

function replay(n,anchor){
  const {rounds,times,samples,rate}=report;
  const [,recorded,live,end]=rounds[n-1],start=live??recorded,index=samples[n-1];
  const ticks=times[n-1].filter(t=>t>=start);
  const select=node("select"),time=node("output"),slider=node("input"),canvas=node("canvas");
  select.setAttribute("aria-label","Раунд");slider.setAttribute("aria-label","Время раунда");
  rounds.forEach(r=>select.add(new Option("Раунд "+r[0],r[0])));
  select.value=n;select.onchange=()=>show(8,Number(select.value));
  slider.type="range";slider.min=start;slider.max=end;slider.step=1;
  const status=node("span"),legend=node("p","При увеличении центр — выбранный игрок. CT — синие, T — оранжевые. №1 — ты. Крестик — погиб.","muted");
  // Number slots never reorder. Bring the chosen dot to the front without
  // moving it or changing the owner of the report.
  const controls=node("div",null,"line");
  const calibration=radars[report.map];
  const hint=report.map+"_radar_psd.png";
  const panel=node("div",null,"line"),mode=node("span",null,"muted");
  mode.setAttribute("role","status");
  const file=node("input");file.type="file";file.accept=".png";file.hidden=true;
  let request=0;
  const choose=button("Подключить PNG",()=>file.click());
  const detach=button("Убрать радар",()=>{++request;resetRadar()});
  function describe(reason=""){
    choose.disabled=!calibration;
    detach.hidden=!radar;
    mode.textContent=radar?"Локальный радар · "+report.map+" · ревизия DEM не сверена":
      "Схема XY · "+(reason||(calibration?"Подходит "+hint+(report.map==="de_mirage"?" или de_mirage-0440429f.png":""):"Для этой карты нет проверенного радара."));
  }
  function resetRadar(reason){
    radar?.close();radar=null;describe(reason);draw();
  }
  file.onchange=async()=>{
    const selected=file.files[0];file.value="";
    if(!selected||!file.isConnected)return;
    const ticket=++request,current=()=>ticket===request&&file.isConnected;
    pause();
    mode.textContent="Проверяем PNG…";
    try{
      if(!report.frames.every(p=>project(calibration,p[3],p[4]).every(v=>v>=0&&v<=1024))){
        resetRadar("Координаты отчёта выходят за границы радара.");return;
      }
      const image=await readRadar(selected,calibration);
      if(!current()){image.close();return}
      radar?.close();radar=image;describe();draw();
    }catch{
      if(current())resetRadar("Не подошёл файл. Нужна проверенная версия PNG 1024×1024 для "+report.map+".");
    }
  };
  const magnification=node("output");
  function magnify(value){zoom=value;magnification.textContent="×"+zoom;draw()}
  magnification.textContent="×"+zoom;
  panel.append(choose,file,detach,mode,button("−",()=>magnify(Math.max(1,zoom/2))),magnification,
    button("+",()=>magnify(Math.min(4,zoom*2))),button("Сброс",()=>magnify(1)));
  describe();
  const lineup=report.lineups[n-1],feed=report.feeds[n-1];
  const stage=node("div",null,"stage"),unknown=node("div",null,"unknown");
  const teams=[unknown,node("div",null,"team ct"),node("div",null,"team t")];
  const scores=[null,node("strong"),node("strong")];
  for(const side of [1,2]){
    const header=node("div",side===1?"CT":"T");
    header.append(scores[side]);teams[side].append(header);
  }
  stage.append(teams[1],canvas,teams[2]);
  unknown.append(node("small","Сторона неизвестна"));
  const badges=report.players.map((_,i)=>{
    const state=node("span");
    const badge=button("",()=>{
      badges[focus].badge.setAttribute("aria-pressed","false");
      focus=i;badge.setAttribute("aria-pressed","true");draw();
    });
    const number="№"+(i+1);
    badge.setAttribute("aria-label",number);
    badge.setAttribute("aria-pressed",String(i===focus));
    badge.append(node("b",number+(i===0?" · ты":"")),state);
    teams[lineup.get(i)?.side||0].append(badge);
    return {badge,state};
  });
  unknown.hidden=unknown.childElementCount===1;
  const prior=rounds.slice(0,n-1);
  const scoreKnown=prior.every(r=>r[4]!==null)&&rounds[n-1][5]&&lineup.get(0)?.side;
  const wins=prior.filter(r=>r[4]).length;
  const ticker=node("div",null,"ticker"),events=node("div",null,"events");
  const caption=node("small","Фраги");
  ticker.append(caption,events);
  const deaths=new Map(feed.map(([,t,,v])=>[v,t]));
  let shown=-1,position=anchor??start,base,origin;
  function updateHud(frame){
    const done=position===end,won=rounds[n-1][4],ct=rounds[n-1][5]==="CT";
    const ours=wins+Number(done&&won===true),theirs=prior.length-wins+Number(done&&won===false);
    const score=scoreKnown&&(!done||won!==null);
    scores[1].textContent=score?(ct?ours:theirs):"—";
    scores[2].textContent=score?(ct?theirs:ours):"—";
    badges.forEach(({state},id)=>{
      const alive=life(id,frame?.get(id)?.[6]);
      const label=alive===1?"Жив":alive===0?"Погиб":"—";
      if(state.textContent!==label){state.textContent=label;state.className=alive===0?"dead":""}
    });
    const count=feed.filter(e=>e[1]<=position).length;
    if(count===shown)return;
    shown=count;
    events.replaceChildren();
    if(!count)events.append(node("span",report.events?"Нет подтверждённых фрагов к этому моменту":"В копии нет ленты фрагов","muted"));
    for(const [,t,a,v] of feed.slice(0,count).reverse()){
      const row=button("",()=>{pause();position=t;draw()});
      row.append(node("time",clock(n,t)),node("b","№"+(a+1),lineup.get(a).side===1?"ct":"t"),
        " → ",node("b","№"+(v+1),lineup.get(v).side===1?"ct":"t"));
      events.append(row);
    }
    events.scrollLeft=0;
  }
  function life(id,alive){
    const p=lineup.get(id);
    if(!p||p.last>=p.dead)return null;
    return deaths.get(id)<=position?0:alive;
  }
  const play=button("Играть",()=>{
    if(raf)return pause();
    if(position>=end)position=start;
    origin=position;base=performance.now();play.textContent="Пауза";raf=requestAnimationFrame(step);
  },"primary");
  function pause(){stop();play.textContent="Играть"}
  function at(now){return Math.min(end,origin+Math.max(0,now-base)*rate*speed/1000)}
  function step(now){
    position=Math.floor(at(now));
    draw();if(position>=end)pause();else raf=requestAnimationFrame(step);
  }
  const speeds=node("div",null,"speeds");
  for(const value of [0.5,1,1.5,2,4,8]){
    const b=button(value+"×",()=>{
      if(raf){
        const now=performance.now();
        origin=at(now);base=now;position=Math.floor(origin);draw();
      }
      speed=value;
      for(const choice of speeds.children)choice.setAttribute("aria-pressed",String(choice===b));
    });
    b.setAttribute("aria-pressed",String(speed===value));speeds.append(b);
  }
  slider.oninput=()=>{pause();position=Number(slider.value);draw()};
  controls.append(select,play,time,slider,speeds);
  // A static projection cannot authorize a local viewer session. Keep the
  // directions text-only, without probing the device or constructing a URL.
  const help=node("details",null,"viewer-help");
  help.append(node("summary","Как открыть 3D в полном приложении"),
    node("div","Копия .aqreport не подтверждает связь с исходным матчем и игроком. Автоматический переход из этой вкладки недоступен."),
    node("p","В Aqviro открой исходный отчёт в «Истории матчей». В «2D Replay» выбери игрока и момент, затем нажми «→ 3D». Вернуться к текущему моменту можно кнопкой «← 2D». Нужны установленный просмотрщик, данные повтора и карта."));
  view.append(controls,panel,stage,unknown,ticker,status,legend,help);
  let left=Infinity,right=-Infinity,top=-Infinity,bottom=Infinity;
  for(const tick of ticks)for(const [,,,x,y] of index.get(tick).values()){
    left=Math.min(left,x);right=Math.max(right,x);top=Math.max(top,y);bottom=Math.min(bottom,y);
  }
  function draw(){
    slider.value=position;time.value=clock(n,position);slider.setAttribute("aria-valuetext",time.value);
    let lo=0,hi=ticks.length;
    while(lo<hi){const mid=(lo+hi)>>1;if(ticks[mid]<=position)lo=mid+1;else hi=mid}
    const tick=ticks[lo-1],frame=position-tick<=rate/4?index.get(tick):null;
    const w=canvas.clientWidth,h=canvas.clientHeight,d=Math.min(devicePixelRatio,2);
    if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){
      canvas.width=Math.round(w*d);canvas.height=Math.round(h*d);
    }
    const c=canvas.getContext("2d");c.setTransform(d,0,0,d,0,0);
    c.fillStyle="#11151a";c.fillRect(0,0,w,h);
    status.textContent=!frame?"Нет свежего кадра":!frame.has(focus)?"Нет позиции игрока №"+(focus+1):
      tick===position?"Позиции в выбранный момент":"По ближайшему предыдущему кадру";
    updateHud(frame);
    const target=frame?.get(focus);
    const scale=zoom*(radar?Math.min(w-16,h-16)/1024:
      Math.min((w-56)/Math.max(1,right-left),(h-56)/Math.max(1,top-bottom)));
    const point=(x,y)=>radar?project(calibration,x,y):[x,-y];
    const [cx,cy]=zoom>1&&target?point(target[3],target[4]):
      radar?[512,512]:[(left+right)/2,-(top+bottom)/2];
    const ox=w/2-cx*scale,oy=h/2-cy*scale;
    if(radar)c.drawImage(radar,ox,oy,1024*scale,1024*scale);
    if(!frame)return;
    c.textAlign="center";c.textBaseline="middle";c.font="bold 13px system-ui";
    for(const [,,id,x,y,side,rawLife] of [...frame.values()].sort((a,b)=>(a[2]===focus)-(b[2]===focus)||b[2]-a[2])){
      const alive=life(id,rawLife);
      const [px,py]=point(x,y);
      const u=ox+px*scale,v=oy+py*scale;
      c.fillStyle=side===1?"#69adff":side===2?"#ff924f":"#b6bec9";
      c.beginPath();c.arc(u,v,13,0,Math.PI*2);c.fill();
      c.strokeStyle=id===focus?"white":"#11151a";c.lineWidth=id===focus?3:1;c.stroke();
      c.fillStyle="#11151a";c.fillText((alive===0?"×":alive==null?"?":"")+(id+1),u,v);
    }
  }
  redraw=draw;draw();
}
