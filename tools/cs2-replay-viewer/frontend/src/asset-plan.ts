// Only fixed labels and numeric counters can enter the portable support readout.
// Never include exception text, filenames, DEM fields or cache identities.
export function failureCode(error: unknown) {
  const e=error as {status?:number;limited?:boolean;name?:string;message?:string}|null;
  const msg=String(e?.message??'');
  if(e?.limited) return /мест|диск|ГиБ|МиБ/.test(msg)?'лимит места/размера':'лимит CLI';
  if(e?.name==='TimeoutError')return 'таймаут';
  if(e?.status===409)return '409 ревизия/занято';
  if(e?.status===422 && msg.includes('Нет подходящего VSND'))return '422 нет VSND';
  if(e?.status===422 && msg.includes('VPK'))return '422 VPK';
  if(e?.status===422 && msg.includes('Source2Viewer'))return '422 CLI';
  if(typeof e?.status==='number'&&Number.isInteger(e.status)&&e.status>=400&&e.status<=599)return 'HTTP '+e.status;
  return 'сбой';
}

type Resource = {
  kind:'pov'|'effect'; key:string; names:string[]; detail:string; selectable:boolean;
  status:'ready'|'partial'|'invalid'|'missing'|'unknown'|'unsupported';
};
type Plan = {detail?:string; identity:string|null; items:Resource[]; auto_ready?:boolean};
type Entry = {item:Resource; check:HTMLInputElement; text:HTMLElement; label:string};
type Post = <T>(url:string, body:unknown, signal:AbortSignal)=>Promise<T>;

const states = {ready:'В кэше',partial:'Частично',invalid:'Ошибка кэша',missing:'Нет в кэше',
  unknown:'Не проверено',unsupported:'Не поддерживается'};
const limit=6;

// The desktop shell can replace its iframe (A → B → A). Keep attempts in that
// shell's memory, never in replay files, browser storage or support reports.
export function claimPreparation(view:Window, match:string, mapKey?:string, identity?:string) {
  if(!/^[0-9a-f]{16}$/.test(match) || !mapKey || !identity ||
     view.location.protocol!=='http:' || !['127.0.0.1','localhost'].includes(view.location.hostname) ||
     view.parent===view || view.parent!==view.top || !view.frameElement ||
     view.parent.document.getElementById('viewerFrame')!==view.frameElement)return false;
  const host=view.parent as Window & {aqviroAttempts?:Set<string>};
  const attempts=host.aqviroAttempts??=new Set<string>();
  const key=JSON.stringify([match,mapKey,identity]);
  if(attempts.has(key))return false;
  attempts.add(key);
  return true;
}
// Never copy arbitrary DEM labels or server details into the inline readout.
const quickGuns=new Map([
  ['awp','AWP'],['desert eagle','Deagle'],['ak-47','AK-47'],['m4a1-s','M4A1-S'],['m4a4','M4A4']
]);
const povLabels=new Map([...quickGuns, ['glock-18','Glock-18'], ['usp-s','USP-S']]);
const sounds=new Set('step hegrenade flashbang m4a1 m4a1s m4a4 usps usp ak47 awp glock galilar deagle mp9 mac10 aug famas ssg08 p250 tec9 mp7 scar20 mag7 xm1014 negev fiveseven elite'.split(' '));

// The server lists all POV kits before all effects. During desktop autostart
// keep the small, observed pistol/step WAVs and pistol kits ahead of bulk work.
function startupPriority({item}:Entry) {
  if(item.kind==='effect' && ['step','glock','usps','usp'].includes(item.key))return 0;
  if(item.kind==='pov' && ['glock-18','usp-s'].includes(item.key))return 1;
  return 2;
}

export function assetPanel(doc:Document, post:Post, retry:(weapon:string)=>void,
    revision?:(identity:string|null)=>void) {
  const list=doc.getElementById('plan-list')!;
  const summary=doc.getElementById('plan-summary')!;
  const coverage=doc.getElementById('plan-coverage')!;
  const start=doc.getElementById('plan-start') as HTMLButtonElement;
  const stop=doc.getElementById('plan-stop') as HTMLButtonElement;
  let generation=0, stopping=false;
  let entries:Entry[]=[], identity:string|null=null;
  let verified=false, issue='';
  const automaticIdentity=()=>verified && identity?identity:undefined;
  const selected=()=>entries.filter(e=>e.item.selectable && e.check.checked);
  function preview(){
    coverage.textContent=identity?(['pov','effect'] as const).map(kind=>{
      const group=entries.filter(e=>e.item.kind===kind);
      const names=(state:string)=>group.filter(e=>e.item.status===state).map(e=>e.item.key);
      const ready=names('ready'), partial=names('partial');
      return (kind==='pov'?'POV':'WAV')+' в кэше · '+(ready.join(', ')||'нет')+
        (partial.length?' · частично: '+partial.join(', '):'')+
        ' · прочие позиции: '+(group.length-ready.length-partial.length);
    }).join('\n'):'';
    const hasEffect=(key:string)=>identity && entries.some(e=>e.item.kind==='effect' && e.item.key===key);
    if(entries.some(e=>e.item.kind==='effect') && identity){
      coverage.textContent+='\nWAV — образец. Вариант звука в матче неизвестен. Без образца событие беззвучно.';
    }
    const silencerKeys=['m4a1','m4a1s','usps','usp'].filter(hasEffect);
    if(silencerKeys.length){
      coverage.textContent+='\n'+silencerKeys.map(k=>k.toUpperCase()).join(', ')+
        ' · звук предположительный. Состояние глушителя не записано.';
    }
    if(hasEffect('hegrenade'))coverage.textContent+='\nHE · пример детонации BaseGrenade.Explode.';
    if(hasEffect('smoke'))coverage.textContent+='\nДым · нет подтверждённого WAV для SmokeGrenade.Explode.';
    const choices=selected();
    start.disabled=!identity||!choices.length||choices.length>limit;
    summary.textContent=choices.length
      ? 'Выбрано '+choices.length+' / '+limit+' · '+choices.map(e=>e.label).join(', ')
      : 'Позиции: '+entries.length+' · выберите до '+limit;
    for(const e of entries)e.check.disabled=!e.item.selectable||!identity||(!e.check.checked&&choices.length>=limit);
  }
  let check='не проверен', lastRun='не запускалась', progress='';
  const quickItem=(e:Entry)=>e.item.kind==='effect'||quickGuns.has(e.item.key);
  const needsWork=(e:Entry)=>e.item.selectable && ['missing','partial','invalid'].includes(e.item.status);
  function visibleCache(){
    return [...povLabels].flatMap(([key,label])=>{
      const gun=entries.find(e=>e.item.kind==='pov'&&e.item.key===key);
      return gun?[{label,status:gun.item.status}]:[];
    });
  }
  function brief(){
    const effects=entries.filter(e=>e.item.kind==='effect');
    return {identified:!!identity,check,progress,lastRun,stopping:!!progress&&stopping,
      guns:visibleCache(),
      wav:effects.filter(e=>e.item.status==='ready').length,
      unsupported:effects.filter(e=>['unknown','unsupported'].includes(e.item.status)).length,
      remaining:entries.filter(needsWork).length};
  }
  function snapshot(){
    const cache=(kind:Resource['kind'])=>entries.filter(e=>e.item.kind===kind&&e.item.status==='ready').length;
    const partial=entries.filter(e=>e.item.kind==='pov'&&e.item.status==='partial').length;
    return 'План · '+check+' · POV полностью '+cache('pov')+' · частично '+partial+' · WAV '+cache('effect')+
      '\n'+visibleCache().map(g=>g.label+' '+states[g.status]).join(' · ')+'\nОчередь · '+lastRun;
  }
  function reset(newReplay=true){
    if(newReplay)lastRun='не запускалась';
    progress='';
    check='не проверен';
    generation++;
    entries=[]; identity=null; verified=false; issue='';
    stop.hidden=true;
    start.disabled=true;
    list.replaceChildren();
    summary.textContent=coverage.textContent='';
  }
  function describe(e:Entry){
    e.text.textContent=states[e.item.status]+(e.item.detail?' · '+e.item.detail:'');
  }
  async function refresh(body:object, weapons:string[], effects:Map<string,string>, signal:AbortSignal){
    reset(false);
    check='проверка';
    const id=generation;
    summary.textContent='Проверяю локальный кэш…';
    try {
      const plan=await post<Plan>('/api/3d-viewer/asset-plan',{...body,weapons,effects:[...effects.keys()]},signal);
      if(signal.aborted||id!==generation)return;
      identity=plan.identity;
      revision?.(identity);
      check=identity?'ревизия найдена':plan.detail?.includes('pak01_dir')?'нет pak01':
        plan.detail?.includes('изменилась')?'смена ревизии':'нет доступа к CS2';
      for(const item of plan.items){
        const label=item.kind==='pov'?'POV · '+item.names.join(' / '):'Звук · '+(effects.get(item.key)||item.key);
        const row=doc.createElement('label'),check=doc.createElement('input'),text=doc.createElement('small');
        check.type='checkbox';
        check.onchange=preview;
        row.append(check,label,text);
        list.append(row);
        const e={item,check,text,label};
        entries.push(e);
        describe(e);
      }
      preview();
      verified=plan.auto_ready===true;
      if(!verified)issue=plan.detail||'Установка CS2 для этой карты не подтверждена.';
      if(!identity)summary.textContent=plan.detail||'Проверьте путь к CS2 и обновите план.';
    } catch(error) {
      if(!signal.aborted&&id===generation){
        reset(false);
        check=failureCode(error);
        summary.textContent='Кэш не проверен · '+String(error);
      }
    }
  }
  function requestStop(){
    if(!progress)return;
    stopping=true;
    stop.disabled=true;
    summary.textContent='Остановка после текущей позиции…';
  }
  stop.onclick=requestStop;
  async function run(body:object, signal:AbortSignal, automatic:boolean|'quick'=false,
                     agents?:(key:string)=>Promise<void>, startup?:{effectReady:(key:string,identity:string)=>void}){
    // Scope only server-canonical entries already observed in this replay.
    const inScope=(e:Entry)=>automatic!=='quick'||quickItem(e);
    const id=generation, key=identity, tasks=automatic
      ? entries.filter(e=>inScope(e) && needsWork(e))
      : selected();
    if(!key){
      lastRun='нет ревизии';
      throw Error('Не найдена установка CS2 или кэш недоступен. Проверьте путь и обновите план. '+summary.textContent);
    }
    if(automatic ? entries.length>96 : !tasks.length||tasks.length>limit)
      throw Error(automatic?'План превышает 96 позиций':'Выберите от 1 до 6 позиций');
    if(startup){
      if(automatic!==true || !verified)throw Error('Автоподготовка требует проверенной установки CS2');
      tasks.sort((a,b)=>startupPriority(a)-startupPriority(b));
    }
    const fatal=(error:unknown)=>{
      const code=(error as {status?:number})?.status;
      if(code===409){identity=null;revision?.(null)}
      return (error as {limited?:boolean})?.limited||code===409||code===413||code===507||!!code&&code>=500||
        error instanceof TypeError||error instanceof DOMException;
    };
    verified=false;
    stopping=false;
    stop.hidden=false;stop.disabled=false;
    lastRun='в работе';
    const failures=new Set<string>();
    let done=0, failed=0, sound=false;
    const stale=()=>signal.aborted||id!==generation;
    try {
      if(automatic && agents && !stale()){
        progress=summary.textContent='Подготовка агентов CT/T…';
        try { await agents(key); }
        catch(error){
          failures.add('CT/T '+failureCode(error));
          if(stale()||fatal(error)){stopping=true;throw error}
          failed++;
        }
      }
      let position=0;
      for(const e of tasks){
        if(stale()||stopping)break;
        const {item}=e;
        const label=item.kind==='effect'?(sounds.has(item.key)?'WAV · '+item.key:'WAV'):
          (povLabels.get(item.key)??'POV');
        progress=(++position)+' / '+tasks.length+' · '+label;
        summary.textContent=position+' / '+tasks.length+' · '+e.label;
        e.text.textContent='Подготовка…';
        try{
          const endpoint=item.kind==='pov'?'viewmodel':'effect';
          const result=await post<Resource>('/api/3d-viewer/'+endpoint,
            {...body,weapon:item.key,extract:true,identity:key},signal);
          if(stale())break;
          if(result.key!==item.key||result.kind!==item.kind||!['ready','partial'].includes(result.status))
            throw Error('Кэш не прошёл проверку');
          e.item={...result,names:item.names};
          e.check.checked=false;
          describe(e);
          if(item.kind==='pov')item.names.forEach(retry);
          else {
            sound=true;
            if(result.status==='ready')startup?.effectReady(item.key,key);
          }
          done++;
        }catch(error){
          if(stale())break;
          failed++;
          failures.add((item.kind==='effect'?'WAV':(povLabels.get(item.key)??'POV'))+' '+failureCode(error));
          e.text.textContent='Ошибка · '+(error instanceof Error?error.message:String(error));
          if(fatal(error))stopping=true;
        }
      }
    } finally {
      if(!stale()){
        progress='';
        if(!identity)check='обновите план';
        lastRun=(automatic==='quick'?'быстрая':automatic?'полная':'ручная')+
          (stopping?' остановлена':failed?' частично':' завершена')+
          (tasks.length?' · POV/WAV '+done+'/'+tasks.length:' · без задач POV/WAV')+
          (failures.size?' · '+[...failures].slice(0,6).join(', '):'');
        stop.hidden=true;
        preview();
        summary.textContent=(identity?(stopping?'Остановлено. ':''):'Обновите план. ')+
          (automatic==='quick'?'Быстрый тест · ':automatic?'Полный план · ':'')+
          'POV и WAV обработано: '+done+' из '+tasks.length+' · ошибок: '+failed+
          (selected().length?' · выбрано: '+selected().map(e=>e.label).join(', '):'');
      }
    }
    return {sound:!stale()&&!!identity&&sound};
  }
  // The primary button and the full plan share the same serial action, including
  // revision checks, stop and retry. A cache check never implies consent to export.
  function prepareInline(refreshPlan:()=>void){
    if(!identity){refreshPlan();return}
    doc.getElementById('plan-auto')!.click();
  }
  return {reset,refresh,run,snapshot,brief,prepareInline,requestStop,automaticIdentity,installationIssue:()=>issue};
}
