import {makeSheet,saveSheet,displayRows} from './summary.mjs';
import {packSession,canReuse} from './pack-session.mjs';
import {takeNames,forgetNames} from './session-names.mjs';
import {snapshot,mountSnapshot} from './snapshot.mjs';
import {stepIndex,glockIndex,listenerSteps,ownShots,mountSteps} from './steps.mjs';
import {labels} from './local-gear.mjs';
import {firePoints,fireFrame} from './fire-points.mjs';
import {effectIndex,smokeIndex,activeCenters} from './smoke-centers.mjs';
import {mountRadar} from './radar.mjs';
import {mountCoach} from './coach.mjs';
import {mountScheme} from './scheme.mjs';
import {roundRoster,mountRoster,indexDeaths} from './roster.mjs';
import {mountTraining} from './training.mjs';
import {selection,saveReplay,verifySelection} from './resume.mjs';
import {mountHistory,replayLabel} from './history.mjs';
import {mountComparison} from './comparison.mjs';
import {mountEpisodes} from './episodes.mjs';
import {mountTactics} from './tactics.mjs';
import {indexTimeline,mountTimeline,playbackStart} from './timeline.mjs';
import {mountUtility,utilityView,unpackUtility} from './utility.mjs';
import {mountWeapons} from './weapons.mjs';
import {mountPlayerStats} from './player-stats.mjs';
import {validateOverview,overview,mountOverview} from './overview.mjs';
import {roundHud,paintHud,mountDeath} from './hud.mjs';
import {mountPlayback} from './playback.mjs';
import {prepare} from './world.js';
import {diagram} from './scene.js';
import {indexReport} from './model.mjs';
import {frameAt,lerpAngleDegrees} from '../src/lib/replay/index.ts';

const el=id=>document.getElementById(id);
const file=el('file'),start=el('start'),stop=el('stop'),progress=el('progress');
const rounds=el('round'),seek=el('seek'),play=el('play'),flat=document.querySelector('canvas');
const errors={bookmark:'Не удалось подтвердить повтор, закладку или снимок. Выберите целый файл .aqreplay или .aqsummary.',archive:'Не удалось проверить ZQ2. Файл повреждён, несовместим или превышает лимит. Выберите исходный экспорт.',size:'Файл пуст или больше 512 МиБ.',format:'Нужен Source 2 DEM или поддерживаемый Zstd с окном до 8 МиБ.',
  parse:'Не удалось разобрать запись. Проверьте целостность файла и доступную память.',
  limit:'Превышен лимит распаковки, раундов или кадров.',incomplete:'Нет полного набора раундов и позиций.',
  runtime:'Не удалось запустить WASM. Проверьте доступность файлов приложения.',
  timeout:'Разбор остановлен через 10 минут.',cancel:'Разбор отменён.'};
const space=el('space'),mode=el('mode'),who=el('who'),speed=el('speed'),orbit=el('orbit');
let scene,archive;
const viewer=el('viewer'),expand=el('expandReplay');
const analysisPlayer=el('analysisPlayer'),openFlat=el('openFlat'),openSpace=el('openSpace');
let launcher;
analysisPlayer.onchange=()=>{who.value=analysisPlayer.value;who.onchange()};
el('toHistory').onclick=()=>{
  const history=el('matchHistory');
  history.open=true;
  history.querySelector('summary').focus({preventScroll:true});
  history.scrollIntoView({block:'start'});
};
el('historyBack').onclick=()=>{
  el('matchHistory').open=false;
  document.querySelector('.view-switch [aria-pressed="true"]').focus({preventScroll:true});
  el('report').scrollIntoView({block:'start'});
};
document.querySelector('.view-switch').addEventListener('click',event=>{
  const button=event.target.closest('button');
  if(!button)return;
  el('sectionTitle').textContent=button.textContent;
  el('report').scrollIntoView({block:'start'});
});
for(const button of [openFlat,openSpace]){
  button.onclick=()=>{
    if(expand.disabled)return;
    launcher={button,scroll:document.querySelector('main').scrollTop};
    watch(true);
    setSpatial(button===openSpace);
    draw();
  };
}
// Leave the same canvases, controls and clock mounted. Only the viewer
// remains reachable by Tab while it covers the surrounding report.
function watch(active){
  if(!active)resetMeasure();
  viewer.classList.toggle('watch',active);
  for(const node of document.querySelectorAll('header,footer,main > :not(#report),#report > :not(#viewer)')){
    node.inert=active;
  }
  expand.setAttribute('aria-pressed',String(active));
  expand.textContent=active?'К статистике · Esc':'Развернуть повтор';
  if(!active&&launcher){
    const button=launcher.button.disabled?openFlat:launcher.button;
    document.querySelector('main').scrollTop=launcher.scroll;
    launcher=null;
    button.focus({preventScroll:true});
    return;
  }
  expand.focus({preventScroll:true});
  if(!active)expand.scrollIntoView({block:'nearest'});
}
expand.onclick=()=>watch(!viewer.classList.contains('watch'));
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&!e.defaultPrevented&&viewer.classList.contains('watch')){
    e.preventDefault();watch(false);
  }
});
const timeline=mountTimeline(el,seek);
const scheme=mountScheme(flat,el,who,draw);
el('save').onclick=()=>{
  if(!archive||!confirm('В файле нет имён и SteamID, но по движениям и событиям можно узнать участников. Сохранить на этом устройстве?'))return;
  download(archive.blob,'replay.zq2');
};
function download(blob,name){
  const url=URL.createObjectURL(blob),a=document.createElement('a');
  a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
};
const originLabel=el('origin').textContent;
const isBookmark=f=>/\.(aqreplay|aqsummary)$/i.test(f?.name);
const isCopy=f=>isBookmark(f)||/\.zq2$/i.test(f?.name);
const historyFile=el('historyFile'),saveMark=el('historySave'),retry=el('historyRetry'),resumeStatus=el('resumeStatus');
let source;
el('historyOpen').onclick=()=>{historyFile.value='';retry.hidden=true;historyFile.click()};
addEventListener('pagehide',()=>{stop.onclick();forgetNames()});
historyFile.onchange=()=>{forgetNames();forgetPack();retry.onclick()};
retry.onclick=()=>{
  const chosen=historyFile.files[0];
  if(!isBookmark(chosen)){resumeStatus.textContent=errors.bookmark;return}
  begin(chosen);
};
function momentLabel(mark){
  return replayLabel(model.map,current,rate,mark).title;
}
const sheetButton=el('saveSheet');
saveMark.onclick=()=>saveSelection(false);
sheetButton.onclick=()=>saveSelection(true);
async function saveSelection(withSheet){
  if(job||!source||saveMark.disabled)return;
  pause();
  const active=source;
  let mark;
  try{mark=selection(model,+rounds.value,+who.value,+seek.value)}
  catch{resumeStatus.textContent='Выберите участника с известной стороной в этом раунде.';return}
  const moment=momentLabel(mark);
  if(withSheet&&!model.sheet)return;
  const stats=!withSheet&&model.snapshot(mark.slot);
  if(stats&&confirm(moment+'\nДобавить к повтору снимок прошлого разбора со счётом, раундами, K/D/A и доступными ADR и KAST? Отмена — оставить только закладку.'))mark.stats=stats;
  const warning=active.hasSnapshot?'Будет создана только закладка без статистики. Сохраните исходный файл со снимком прошлого разбора.\n':'';
  const {name}=replayLabel(model.map,current,rate,mark);
  if(withSheet){
    if(model.sheet[2][mark.slot-1][1][mark.index]!=='1'){
      resumeStatus.textContent='Выберите раунд, в котором участвовал этот игрок.';return;
    }
    if(!confirm(moment+'\nСохранить на устройстве повтор и сводку всех игроков без ников и SteamID? В файле будут состав по раундам, K/D/A, доступные ADR и KAST. По событиям можно узнать участников. Не передавайте файл другим людям.'))return;
  }else if(!confirm(warning+moment+'\n'+name+'\nСохранить на этом устройстве обезличенный повтор, номер игрока, сторону и момент'+(mark.stats?' со снимком':'')+'? По движениям и событиям можно узнать участников. Не передавайте файл другим людям.'))return;
  sheetButton.disabled=saveMark.disabled=true;
  try{
    const blob=withSheet?await saveSheet(active,mark,model.sheet):await saveReplay(active,mark);
    if(active!==source||job)return;
    download(blob,withSheet?name.replace('bookmark.aqreplay','summary.aqsummary'):name);
    resumeStatus.textContent=moment+' · Файл передан браузеру. Сохраните его, чтобы вернуться к этому моменту.';
  }catch{resumeStatus.textContent='Не удалось сохранить повтор. Откройте исходную запись снова.'}
  finally{sheetButton.disabled=saveMark.disabled=!!job||!source}
};
let job,model,rate,current,samples,shots;
const steps=mountSteps(el);
const pause=mountPlayback({steps,play,seek,speed,draw,frameDraw:()=>draw(true),
  onStop:()=>sample?.split('пауза'),round:()=>current,rate:()=>rate});
const radar=mountRadar(el,pause,draw);
const statusLine=el('status'),initialHint=statusLine.textContent;
function importStatus(message){
  if(job?.bookmark)resumeStatus.textContent=message;
  statusLine.textContent=message+(el('report').hidden?'':' Показан предыдущий отчёт.');
}
const meter=el('importMeter'),amount=el('readAmount');
// DEM percentages count bytes, ZQ2 percentages count archive parts. Neither
// measures report construction. Only announce phase changes in the live status.
function readProgress(copy,percent){
  progress.value=percent;
  amount.textContent=(copy?'Проверено ':'Прочитано ')+percent+' %';
}
function assemble(task){
  if(task.assembling)return;
  task.assembling=true;
  progress.removeAttribute('value');
  progress.setAttribute('aria-label','Сборка отчёта');
  amount.textContent='Собираем отчёт…';
  importStatus(amount.textContent);
}
function finish(task,message,success=false){
  if(task!==job)return;
  task.worker.terminate();clearTimeout(task.timer);job=null;
  if(!success)forgetPack();
  packFile.disabled=!!request;
  sheetButton.disabled=saveMark.disabled=!source;
  el('historyOpen').disabled=false;
  if(task.bookmark){
    retry.hidden=success||!historyFile.files.length;
    if(!success)resumeStatus.textContent=message;
  }
  start.disabled=!file.files.length;
  if(document.activeElement===stop)(start.disabled?file:start).focus();
  openFlat.disabled=expand.disabled=false;openSpace.disabled=mode.disabled;stop.disabled=true;
  meter.hidden=progress.hidden=true;
  progress.removeAttribute('value');amount.textContent='';
  if(success)statusLine.textContent=message;
  else {forgetNames();importStatus(message)}
}
stop.onclick=()=>{if(job)finish(job,errors.cancel)};
file.onchange=()=>{
  forgetNames();
  stop.onclick();pause();
  if(!file.files.length||isCopy(file.files[0])||request)forgetPack();
  if(model&&!isBookmark(file.files[0])){radar.bind(model);draw()}
  retry.hidden=true;historyFile.value='';resumeStatus.textContent='';
  start.textContent=isBookmark(file.files[0])?'Продолжить':isCopy(file.files[0])?"Открыть ZQ2":"Разобрать";
  if(!file.files.length&&document.activeElement===start)file.focus();
  start.disabled=!file.files.length;
  importStatus(start.disabled?initialHint:'Нажмите «'+start.textContent+'».');
};
start.onclick=()=>begin(file.files[0]);
function begin(chosen){
  if(job||!chosen)return;
  forgetNames();
  resetMeasure();
  const bookmark=isBookmark(chosen),copy=isCopy(chosen);
  retry.hidden=true;resumeStatus.textContent='';
  pause();
  if(copy||request||!/\.dem(?:\.zst)?$/i.test(chosen.name))forgetPack();
  else if(pack){detach();assetState.textContent=plan();draw()}
  let worker;
  try{worker=new Worker('./worker.js')}catch{forgetPack();importStatus(errors.runtime);return}
  packFile.disabled=true;
  const task=job={worker,bookmark};
  sheetButton.disabled=saveMark.disabled=el('historyOpen').disabled=true;
  task.timer=setTimeout(()=>finish(task,errors.timeout),600000);
  openSpace.disabled=openFlat.disabled=expand.disabled=true;stop.disabled=false;
  if(document.activeElement===start)stop.focus();
  start.disabled=true;
  progress.setAttribute('aria-label',copy?'Проверка пакетов повтора':'Прочитано байтов DEM, %');
  readProgress(copy,0);
  meter.hidden=progress.hidden=false;
  importStatus(copy?'Проверка повтора…':'Чтение и разбор DEM…');
  worker.onerror=()=>finish(task,bookmark?errors.bookmark:errors.parse);
  worker.onmessage=async({data})=>{
    if(task!==job)return;
    if(data.packing||data.percent===100)return assemble(task);
    if(data.percent!=null){
      if(!task.assembling)readProgress(copy,data.percent);
      return;
    }
    if(data.code)return finish(task,errors[data.code]||errors.parse);
    assemble(task);
    try{
      if(bookmark&&(!data.reopened||!data.mark))throw Error();
      const verified=!copy&&!data.reopened&&!!data.archive&&data.verifiedCount===data.meta?.Players?.length;
      if(!data.reopened){
        validateOverview(data.meta);
        if(data.meta.Utility?.EventsGzipV1!==undefined){
          await unpackUtility(data.meta);
          if(task!==job)return;
        }
        takeNames(data.meta.Players,verified?data.verifiedCount:0);
      }
      render(data.meta,data.frames,data.pose,data.gear,data.hud,!!data.reopened,data.mark,verified,data.archive?.blob);
      source=data.archive??(data.reopened&&data.copy?{blob:data.copy,root:data.reopened,hasSnapshot:!!(data.mark?.stats||data.mark?.sheet)}:null);
      archive=data.archive;
      el('save').hidden=!archive;
      el('definitions').hidden=!!data.reopened;
      el('origin').textContent=data.reopened?'Номера участников из копии. Исходные имена и подтверждение полноты статистики отсутствуют.':originLabel;
      el('archive').textContent=data.reopened?'Пакеты проверены. SHA-256 индекса для сверки с оригиналом: '+data.reopened:archive?
        ' v2 · '+archive.parts+' пакетов · '+archive.kills+' убийств · событий C4 '+archive.bombs+
        ' · индекс '+archive.index+' Б · SHA-256 файла '+archive.sha+' · SHA-256 индекса '+archive.root:
        'Экспорт v2 недоступен. Не удалось подтвердить схему, состав или лимиты. Доступен локальный отчёт Go.';
      finish(task,'Готово · '+data.frames.byteLength/20+' записей позиций · '+Math.round((performance.now()-since)/1000)+' с',true);
      const retained=session.next(model);
      if(retained&&reuse.checked)loadPack(retained,true);
      else reuse.checked=false;
      if(bookmark){
        historyFile.value='';file.value='';start.disabled=true;
        resumeStatus.textContent=momentLabel(data.mark)+(data.mark.sheet?' · сохранённая копия, не перепроверена по DEM':data.mark.stats?' · снимок прошлого разбора':' · копия без полной статистики');
        statusLine.textContent=resumeStatus.textContent;
        el('matchHistory').open=false;
        if(data.mark.stats||data.mark.sheet){
          el('showOverview').click();el('analysisPlayer').focus({preventScroll:true});
        }else openFlat.click();
      }
    }catch{finish(task,bookmark?errors.bookmark:errors.incomplete)}
  };
  const since=performance.now();
  // Let an aborted GLB decode dispose before starting the WASM allocation.
  idle.then(()=>{
    if(job!==task)return;
    try{worker.postMessage(chosen)}catch{finish(task,errors.runtime)}
  });
};
const linkMode=el('linkMode'),back=el('backToEvent');
let origin;
function forgetEvent(){
  origin=null;back.hidden=true;
}
el('episodeFilters').addEventListener('click',()=>{
  if(origin&&!origin.button.isConnected)forgetEvent();
});
el('utilitySummary').addEventListener('click',()=>{
  if(origin?.button.hidden)forgetEvent();
});
back.onclick=()=>{
  const source=origin;
  forgetEvent();
  if(!source?.button.isConnected)return;
  if(viewer.classList.contains('watch'))watch(false);
  if(source.tab.getAttribute('aria-pressed')!=='true')source.tab.click();
  source.button.focus({preventScroll:true});
  source.button.scrollIntoView({block:'center'});
};
let pack,request,idle=Promise.resolve();
const session=packSession(),reuse=el('reusePack'),packFile=el('pack');
reuse.checked=false;
function labelMode(){
  linkMode.options[1].textContent=mode.disabled?'3D недоступен':pack?'3D · карта':'3D · схема';
  el('sceneKind').textContent=linkMode.options[1].textContent;
  openSpace.disabled=mode.disabled||expand.disabled;
  if(mode.disabled){
    linkMode.value='flat';linkMode.options[1].disabled=true;
    linkMode.options[0].textContent='2D · 3D недоступен';
  }
}
const assetState=el('assetState'),camera=el('camera');
const shadows=el('mapShadows');
let sample;
const measure=el('measureStart'),clearMeasure=el('measureClear'),result=el('measureText');
function resetMeasure(){
  sample?.stop('отмена');
  result.textContent='';result.hidden=clearMeasure.hidden=true;
  clearMeasure.textContent='Отменить';
}
shadows.onchange=()=>{resetMeasure();draw()};
measure.onclick=()=>{
  if(sample){sample.stop('завершено');result.focus();return}
  if(!scene||space.hidden||!pack||request||job)return;
  resetMeasure();
  sample=scene.measure(text=>{
    sample=null;
    measure.textContent='Замер камер';
    clearMeasure.textContent='Закрыть';
    result.textContent=text;result.hidden=false;
  });
  measure.textContent='Завершить';
  clearMeasure.hidden=false;
};
clearMeasure.onclick=()=>{resetMeasure();measure.focus()};
document.addEventListener('visibilitychange',()=>sample?.split('видимость'));
speed.addEventListener('change',()=>sample?.split('скорость'),true);
function detach(){
  shadows.checked=false;
  resetMeasure();el('measureBar').hidden=true;
  steps.bind(null);
  request?.abort();
  scene?.reset();pack?.dispose();pack=null;labelMode();
  camera.hidden=el('removePack').hidden=true;
  el('stage').classList.remove('radar');flat.hidden=!space.hidden;
}
function plan(){
  if(!model?.pose)return 'Нет данных камеры для загрузки карты.';
  const tags=labels.filter((label,i)=>label&&model.gear?.has(i));
  return model.map+' · карта, CT и T'+(tags.length?' · руки для '+tags.join(', '):'')+
    (model.gear?'':' · нет данных об оружии для POV')+'. Выберите свой файл .zqa из Aqviro (Aqviro-Export.cmd или «Aqviro - Export ZQA» в меню «Пуск»).';
}
function forgetPack(){
  session.clear();reuse.checked=false;
  if(pack||request){detach();assetState.textContent=plan();draw()}
}
reuse.onchange=()=>{
  if(!reuse.checked)forgetPack();
  else if(pack)assetState.textContent='Чтобы запомнить пакет, выберите файл ещё раз.';
};
el('removePack').onclick=forgetPack;
packFile.onchange=()=>{
  const selected=packFile.files[0];packFile.value='';
  if(!selected||!model?.pose||job||request)return;
  session.clear();
  loadPack(selected,false);
};
function loadPack(selected,automatic){
  pause();
  detach();draw();
  if(automatic&&mode.disabled){forgetPack();return}
  const controller=request=new AbortController(),report=model;
  const consent=reuse.checked&&canReuse(report);
  packFile.disabled=true;reuse.disabled=!consent;
  el('removePack').hidden=false;
  assetState.textContent=automatic?'Повторная проверка личного пакета…':'Проверка личного пакета…';
  idle=checkPack();
  async function checkPack(){
    const current=()=>!controller.signal.aborted&&request===controller&&model===report&&!job;
    try{
      const next=await prepare(selected,report.map,controller.signal,msg=>{
        if(current())assetState.textContent=msg;
      },report.gear);
      if(!current()){next.dispose();return}
      pack=next;labelMode();
      session.remember(report,selected,consent&&reuse.checked);
      steps.bind(pack.items.get('step_pcm_v1'),pack.items.get('glock02_pcm_v1'));
      assetState.textContent='Личный пакет этой карты. Совпадение версии с DEM не подтверждено. '+pack.status;
      camera.hidden=false;draw();
    }catch{
      if(current()){
        forgetPack();
        assetState.textContent='Не удалось проверить ресурсы. Повторите с собственным пакетом '+report.map+'. Доступна схема.';
      }
    }finally{
      if(request===controller){request=null;el('removePack').hidden=!pack;el('measureBar').hidden=space.hidden||!pack}
      packFile.disabled=!!job;reuse.disabled=false;
    }
  }
}
const updateHistory=mountHistory(el,who);
let selectSteps,updateOverview,prepareRoster,paintRoster,paintDeath;
function render(meta,buffer,pose,gear,hud,reopened,mark,verified,archiveBlob){
  if(reopened)validateOverview(meta);
  const next=indexReport(meta,buffer,pose,gear,hud?.bombs);
  if(mark)verifySelection(next,mark);
  next.direct=!reopened;next.verifiedRoster=verified;
  next.glock=glockIndex(next.direct?meta.GlockV1:null,meta.Players.length);
  next.steps=stepIndex(next.direct?meta.StepsV2:null,meta.Players.length,next.direct?meta.StepsV3:undefined);
  next.fires=next.direct?effectIndex(next.rounds,meta.FireV1,firePoints(meta.FireV1,meta.FirePointsV1)):new Map();
  next.smokes=next.direct?smokeIndex(next.rounds,meta.SmokeV1,meta.SmokeV2):new Map();
  next.map=meta.Map;next.rate=meta.Rate;next.pose=!!pose;next.gear=gear?new Set(gear):null;
  el('reuseChoice').hidden=!canReuse(next);
  detach();
  forgetEvent();pause();scheme.reset();model=next;radar.bind(model);rate=meta.Rate;assetState.textContent=plan();
  el('watchMap').textContent=model.map;
  const deaths=hud?.kills??meta.Weapons?.Events?.map(e=>({tick:e.Tick,by:e.By,victim:e.Victim}))??[];
  const deathIndex=indexDeaths(next.rounds,meta.Players,deaths);
  next.hud=roundHud(next.rounds,meta.Players,{...hud,kills:deaths},meta.Rate);
  prepareRoster=()=>{
    const rows=roundRoster(current,samples,meta.Players,deaths,rate,model.direct,deathIndex);
    selectSteps=()=>{
      shots=ownShots(model.glock,current,rows,deaths,+who.value);
      steps.select(listenerSteps(model.steps,current,samples,rows,deaths,+who.value,rate),shots);
    };
    selectSteps();
    return mountRoster(el,who,rows);
  };
  const data=overview(meta,model,hud?.kills);
  model.snapshot=id=>snapshot(meta,next,data,id);
  model.sheet=makeSheet(meta,next,data,hud?.kills,archiveBlob);
  sheetButton.hidden=!model.sheet;
  // Only the overview gets display values. Never feed them to analysis or history.
  const saved=mark?.sheet&&displayRows(mark.sheet);
  el('sheetLabel').hidden=!saved;
  const display=saved?{...data,players:data.players.map((p,i)=>({...p,...saved[i]}))}:data;
  const summary=mountOverview(display,who,rounds,jump);
  if(saved){
    const note=el('lineupNote');
    note.hidden=false;
    note.textContent='Сохранённая копия · не перепроверена по DEM. Показатели взяты из файла. Подлинность сводки и роли участников не подтверждены.';
  }
  analysisPlayer.replaceChildren(...Array.from(who.options,o=>o.cloneNode(true)));
  el('sectionTitle').textContent=el('showOverview').textContent;
  const player=mountPlayerStats(data,model,hud?.kills,who,rounds);
  function jump(index,tick,button){
    const target=next.rounds[index];
    if(model!==next||!target||!Number.isSafeInteger(tick)||tick<playbackStart(target)||tick>target.End)return;
    if(button){
      const tab=document.querySelector('.view-switch [aria-pressed="true"]');
      if(!tab||!el(tab.getAttribute('aria-controls')).contains(button))return;
      origin={button,tab};back.hidden=false;
    }
    const spatial=Boolean(button)&&linkMode.value==='space'&&!mode.disabled;
    setSpatial(spatial);
    rounds.value=String(index);openRound(tick);
    if(button){
      back.focus({preventScroll:true});
      viewer.scrollIntoView({block:'start'});
    }
  }
  paintDeath=mountDeath(el('deathJump'),next,meta.Players,jump);
  const weapons=mountWeapons(data,model,meta.Weapons,who,rounds,jump);
  const views=new Map(data.players.map(p=>[p.id,utilityView(p,model,meta.Utility)]));
  model.timeline=indexTimeline(model.rounds,data.players,deaths,hud?.bombs,views);
  const utility=mountUtility(data,model,views,who,rounds,jump);
  const tactics=mountTactics(data,model,meta,who,rounds,jump,hud?.bombs);
  const coach=mountCoach(model,meta,views,who,jump,data,hud?.bombs);
  const episodes=mountEpisodes(data,model,meta.Rate,who,rounds,jump);
  const training=mountTraining(data,model,meta,who,rounds,jump);
  const compare=mountComparison(data,model,meta,who);
  const showSnapshot=mountSnapshot(el,next,who,mark,deaths,jump);
  updateOverview=()=>{
    analysisPlayer.value=who.value;
    summary();showSnapshot();player();weapons();utility();
    const view=tactics();
    coach(view);episodes(view);training(view);compare();updateHistory(data,model);
  };
  el('report').hidden=false;
  if(mark){
    who.value=String(mark.slot);rounds.value=String(mark.index);
    setSpatial(false);
  }
  openRound(mark?.tick);
}
rounds.onchange=()=>openRound();
// Round buttons sit above the inline player, sometimes a full viewport away.
for(const id of ['outcomes','roundStats']){
  el(id).addEventListener('click',event=>{
    if(!event.target.closest('button'))return;
    forgetEvent();
    expand.focus({preventScroll:true});
    viewer.scrollIntoView({block:'start'});
  });
}
function openRound(tick){
  sample?.split('раунд');
  pause();updateOverview();current=model.rounds[+rounds.value];samples=model.samples(current);
  paintRoster=prepareRoster();
  const score=current.scoreBefore;
  el('ctScore').textContent=score?.ct??'—';
  el('tScore').textContent=score?.t??'—';
  el('beforeRound').textContent='Счёт перед раундом '+current.Number;
  el('scoreWarning').textContent=score?score.reason||'':model.scoreReason;
  timeline.open(model.timeline[+rounds.value],rate);
  seek.min=playbackStart(current);seek.max=current.End;seek.value=tick??seek.min;draw();
}
function draw(playback=false){
  if(!current)return;
  if(playback!==true)sample?.split('ручное изменение');
  const tick=+seek.value;
  timeline.update(tick);
  const smokes=activeCenters(current,model.smokes.get(current),tick);
  const fires=fireFrame(activeCenters(current,model.fires.get(current),tick),tick);
  const detailed=fires?.filter(p=>p.cells).length;
  const detail=!detailed?'условный центр':detailed===fires.length?'точки из записи':'точки и условные центры';
  const fireLabel=!fires?'Огонь · нет подтверждённых данных':fires.length?
    'Огонь · '+fires.length+' · '+detail:'Огонь · нет активных отметок';
  const smokeLabel=!smokes?'Дым · нет подтверждённых данных':smokes.length?
    'Дым · '+smokes.length+' · только центр':'Дым · нет активных отметок';
  const label=smokeLabel+'\n'+fireLabel;
  if(el('smokeState').textContent!==label)el('smokeState').textContent=label;
  const {alive,selectedState,death}=paintRoster(tick);
  const points=[];
  for(const [id,list] of samples){
    if(!alive.has(id))continue;
    const pair=frameAt(list,tick,rate,playbackStart(current),current.End);
    if(!pair?.[0].isAlive)continue;
    const [a,b,t]=pair;
    const eye=a.eye&&a.eye.map((v,i)=>b.eye?v+(b.eye[i]-v)*t:v);
    points.push({id,eye,gear:a.gear,yaw:lerpAngleDegrees(a.yaw,b.yaw,t),pitch:lerpAngleDegrees(a.pitch,b.pitch,t),
      duck:a.duck,vx:a.vx,vy:a.vy,team:a.team,selected:id===+who.value,x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t,z:a.z+(b.z-a.z)*t});
  }
  const hud=model.hud(current,tick,+who.value,selectedState?.hp);
  if(!selectedState)hud.selected='Статус неизвестен · '+hud.selected;
  else if(!selectedState.alive)hud.selected='Погиб · '+hud.selected;
  else if(!selectedState.hp)hud.selected+=' · Жив';
  paintHud(el('time'),el('selectedHud'),el('feed'),hud);
  const cross=paintDeath(death,+rounds.value,radar.layer);
  el('notice').textContent=death?'Выбранный игрок погиб. Время и переход к событию — над повтором.':(points.some(p=>p.selected)?'':'Нет активной позиции выбранного игрока. ')+
    (space.hidden?'Выбор по маркеру или в составе. При наложении используйте состав.':'Белый маркер — выбранный игрок. Сетка координат не показывает геометрию карты.');
  el('stage').classList.toggle('radar',!space.hidden);
  flat.hidden=false;
  if(!space.hidden){
    try{
      const label=scene(model,points,+orbit.value*Math.PI/180,pack,camera.value,tick/rate,smokes,fires,
        {tick,rate,samples,shots,shadows:shadows.checked,sample:playback===true&&sample&&!document.hidden?sample:null,speed:sample?+speed.value:0,startTick:playbackStart(current),endTick:current.End});
      if(pack)el('notice').textContent=label;
    }
    catch{unavailable();return draw()}
  }
  scheme.paint(model,points,space.hidden,radar.layer,cross,smokes,fires);
}
function unavailable(){
  resetMeasure();el('measureBar').hidden=true;
  space.hidden=el('turn').hidden=true;flat.hidden=false;
  forgetPack();
  mode.disabled=true;mode.textContent='3D недоступен';labelMode();
}
space.addEventListener('webglcontextlost',()=>{unavailable();draw()});
function setSpatial(active){
  if(active === !space.hidden)return;
  steps.cut();
  if(active&&!scene){
    try{scene=diagram(space)}catch{unavailable();return}
  }
  if(!active)resetMeasure();
  el('measureBar').hidden=!active||!pack||!!request;
  flat.hidden=active;space.hidden=el('turn').hidden=!active;
  mode.textContent=space.hidden?'3D':'2D';
}
mode.onclick=()=>{setSpatial(space.hidden);draw()};
camera.onchange=()=>{sample?.split('камера');draw()};
orbit.oninput=draw;
who.onchange=()=>{sample?.split('игрок');forgetEvent();selectSteps?.();updateOverview?.();draw()};
// The stage also resizes on pause when opening details or the event list.
new ResizeObserver(()=>{
  const canvas=space.hidden?flat:space;
  const scale=space.hidden?window.devicePixelRatio||1:1;
  if(current&&canvas.clientWidth&&canvas.clientHeight&&
    (canvas.width!==Math.round(canvas.clientWidth*scale)||canvas.height!==Math.round(canvas.clientHeight*scale)))draw();
}).observe(el('stage'));
window.onresize=draw;
window.onpagehide=()=>{pause();stop.onclick();forgetPack()};
