(() => {
"use strict";
const css="#ck-launch{position:static;z-index:91;background:#245874;color:#fff;border:0;border-radius:999px;padding:12px 17px;font-weight:800;box-shadow:0 8px 28px #0008}#ck-shade{position:fixed;inset:0;z-index:110;background:#05080dcc;display:none;align-items:center;justify-content:center;padding:16px}#ck-panel{width:min(760px,100%);max-height:92vh;overflow:auto;background:#101722;color:#edf3fb;border:1px solid #35445b;border-radius:16px;padding:20px;font:14px/1.5 Segoe UI,sans-serif}#ck-panel input,#ck-panel textarea{width:100%;background:#0b111a;color:#edf3fb;border:1px solid #34445a;border-radius:8px;padding:10px;margin:5px 0 12px}#ck-panel textarea{min-height:110px;resize:vertical}.ck-row{display:flex;gap:8px;flex-wrap:wrap}.ck-row>*{flex:1}.ck-btn{border:0;border-radius:8px;padding:10px 14px;background:#245874;color:white;font-weight:700;cursor:pointer}.ck-secondary{background:#29384b;color:#edf3fb}.ck-muted{color:#94a3b8;font-size:12px}.ck-item{padding:10px;border:1px solid #29384b;border-radius:9px;margin:8px 0;overflow-wrap:anywhere}#ck-close{float:right;background:transparent;color:#9eacc0;border:1px solid #34445a;border-radius:8px;padding:7px 12px}";
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);
const btn=document.createElement("button");btn.id="ck-launch";btn.textContent="Captain Knowledge";(document.querySelector("#page-knowledge .intro")||document.body).appendChild(btn);
const shade=document.createElement("div");shade.id="ck-shade";shade.innerHTML="<section id='ck-panel'><button id='ck-close'>Закрыть</button><div class='ck-muted'>zequant · KNOWLEDGE ENGINE</div><h2>База методики капитана</h2><p class='ck-muted'>Добавляй YouTube, видеофайлы или готовые транскрипты. Материалы обрабатываются локально; выбранный AI-провайдер получает только найденные фрагменты текста и ссылки/таймкоды.</p><h3>YouTube</h3><input id='ck-url' placeholder='https://www.youtube.com/watch?v=...'><button class='ck-btn' id='ck-add-url'>Добавить YouTube</button><h3>Локальный видеофайл</h3><input id='ck-path' placeholder='Полный путь к MP4, например C:\\Videos\\captain.mp4'><button class='ck-btn' id='ck-add-video'>Обработать видео</button><h3>Готовая транскрипция</h3><input id='ck-title' placeholder='Название видео / темы'><input id='ck-source' placeholder='Ссылка на исходное видео (необязательно)'><textarea id='ck-text' placeholder='Вставь расшифровку речи капитана...'></textarea><button class='ck-btn' id='ck-add-text'>Сохранить транскрипт</button><h3>Библиотека</h3><div id='ck-status' class='ck-muted'>Загрузка...</div><div id='ck-list'></div><div class='ck-muted'>Для автоматического распознавания нужны FFmpeg и faster-whisper. YouTube загрузка использует yt-dlp. Если автоматическая транскрипция недоступна, можно вставить готовый текст.</div></section>";
document.body.appendChild(shade);
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safeHttpUrl=value=>{try{const url=new URL(String(value));return url.protocol==="http:"||url.protocol==="https:"?url.href:""}catch{return ""}};
async function api(url,opts={}){const r=await fetch(url,{headers:{"Content-Type":"application/json"},...opts});const d=await r.json();if(!r.ok)throw Error(d.detail||r.statusText);return d;}
function open(){shade.style.display="flex";refresh();}function close(){shade.style.display="none";}
btn.addEventListener("click",open);$("ck-close").addEventListener("click",close);shade.addEventListener("click",e=>{if(e.target===shade)close();});
async function action(fn){try{const d=await fn();$("ck-status").textContent=JSON.stringify(d);await refresh();}catch(e){$("ck-status").textContent="Ошибка: "+e.message;}}
$("ck-add-url").onclick=()=>action(()=>api("/api/coach-library/youtube",{method:"POST",body:JSON.stringify({url:$("ck-url").value})}));
$("ck-add-video").onclick=()=>action(()=>api("/api/coach-library/video",{method:"POST",body:JSON.stringify({path:$("ck-path").value})}));
$("ck-add-text").onclick=()=>action(()=>api("/api/coach-library/transcript",{method:"POST",body:JSON.stringify({title:$("ck-title").value,text:$("ck-text").value,source_url:$("ck-source").value,tags:["captain_method"]})}));
$("ck-panel").querySelector("h2").insertAdjacentHTML("afterend",`
<p>Добавь разбор карты от про-игрока в виде текста, видео или ссылки YouTube. Для видео нужен локальный Whisper. После добавления автоматически создаётся поисковый индекс. Это не обучение весов. Передача фрагментов в AI отключена по умолчанию. Включи её в настройках и проверь список источников в разборе эпизода. Для повторной попытки снова нажми кнопку добавления.</p>
<div class="ck-item"><b>Проверить источник</b>
<input id="ck-query" placeholder="Например, Mirage выход на A"><button id="ck-search">Найти фрагмент</button><div id="ck-found" aria-live="polite"></div></div>
<div class="ck-item"><b>Отдельный импорт DEM для разбора</b>
<p>Укажи папку с DEM. Локальный импорт выделит игровые эпизоды. Открой Pro Knowledge для просмотра эпизодов.</p>
<input id="ck-source" maxlength="240" placeholder="Источник · турнир, архив или происхождение неизвестно"><input id="ck-dir" placeholder="Папка с DEM"><button id="ck-import">Импортировать / повторить</button><div id="ck-progress" aria-live="polite"></div></div>`);
$("ck-search").onclick=async()=>{
 const out=$("ck-found");out.textContent="Поиск…";
 try{
  const {matches}=await api("/api/coach-library/search",{method:"POST",body:JSON.stringify({query:$("ck-query").value,limit:6})});
  out.innerHTML=matches.map(x=>`<article class="ck-item"><b>${esc(x.title)}</b> · ${esc(x.status)} · ${new Date(x.created_at*1000).toLocaleDateString("ru")}<p>${esc(x.text)}</p>${safeHttpUrl(x.source_url)?'<a target="_blank" rel="noopener noreferrer" href="'+esc(safeHttpUrl(x.source_url))+'">Открыть источник</a>':''}</article>`).join("")||"Совпадений нет.";
 }catch(e){out.textContent=e.message}
};
$("ck-import").onclick=async()=>{
 $("ck-import").disabled=true;
 try{if(!confirm("Проверь источник и право использовать выбранные DEM в локальной базе. Подтверждаешь право на импорт?"))return;await api("/api/pro-knowledge/import",{method:"POST",body:JSON.stringify({folder:$("ck-dir").value||null,source:$("ck-source").value.trim(),rights:true})});await refresh()}
 catch(e){$("ck-progress").textContent=e.message}
 finally{$("ck-import").disabled=false}
};
async function demoStatus(){
 const d=await api("/api/pro-knowledge"),j=d.job;
 if(!$("ck-dir").value)$("ck-dir").placeholder=d.demo_dir;
 $("ck-progress").textContent=d.demos+" DEM · "+d.episodes+" эпизодов"+(j?" · "+j.status+" "+j.processed+"/"+j.total+" · пропущено "+j.skipped+" · ошибок "+j.failed+" "+(j.error||JSON.stringify(j.errors||[])):"");
}
async function refresh(){try{demoStatus().catch(e=>$("ck-progress").textContent=e.message);const d=await api("/api/coach-library");$("ck-status").textContent=d.source_count+" источников · "+d.chunks+" фрагментов · Whisper "+(d.transcription_available?"доступен":"не настроен");$("ck-list").innerHTML=(d.sources||[]).map(x=>{const href=safeHttpUrl(x.source_url);return "<div class='ck-item'><b>"+esc(x.title)+"</b><div class='ck-muted'>"+esc(x.kind)+" · "+esc(x.status)+" · "+x.chunks+" фрагментов</div>"+(x.error?"<div>"+esc(x.error)+"</div>":"")+(href?"<a target='_blank' rel='noopener noreferrer' href='"+esc(href)+"'>Источник</a>":"")+"</div>"}).join("")||"Пока нет материалов.";for(const j of d.jobs||[]){if(j.status==="failed"||j.status==="error")$("ck-status").textContent+=" · Ошибка: "+(j.error||j.message);if(j.status==="queued"||j.status==="running")$("ck-status").textContent=j.message+" · "+j.job_id;}}catch(e){$("ck-status").textContent=e.message;}}
setInterval(()=>{if(shade.style.display==="flex")refresh();},5000);
})();