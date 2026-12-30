import {pin,uploadFixture} from './paid';
import {pack} from '../../share/windows.mjs';
declare const __SYNTHETIC__:boolean;
import {validate} from '../../share/validate.mjs';
import {preparedCopy} from '../../share/sanitize.mjs';

const get=(id:string)=>document.getElementById(id)!;
const input=(id:string)=>get(id) as HTMLInputElement;
const unit=8*1024*1024;
async function hash(data:Uint8Array<ArrayBuffer>){
  const digest=await crypto.subtle.digest('SHA-256',data);
  return Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('');
}
export function owner(){
  if(__SYNTHETIC__)get('account').querySelector('p')!.textContent='Изолированный стенд. Выберите только синтетический fixture.zqr.';
  if(pin){
    get('account').querySelector('p')!.textContent='Синтетический стенд v2 · только fixture.zq2 из комплекта. 24 раунда, около двух минут на загрузку. При остановке выберите тот же файл.';
    input('prepared').accept='.zq2';
  }
  const localV2=!__SYNTHETIC__&&['127.0.0.1','localhost'].includes(location.hostname);
  get('v2-option').hidden=!localV2;
  const controls=get('owner-actions') as HTMLFieldSetElement;
  const status=get('owner-status');
  let session='',current:AbortController|undefined;
  const say=(text:string)=>{status.textContent=text};
  function clear(){
    current?.abort();session='';input('credential').value='';input('prepared').value='';
    input('consent').checked=false;input('link').value='';get('history').replaceChildren();
    get('login-form').hidden=false;get('account').hidden=true;
  }
  window.addEventListener('pagehide',clear);
  async function post(path:string,body?:BodyInit,key=session){
    const signal=AbortSignal.any([current!.signal,AbortSignal.timeout(90000)]);
    const response=await fetch('/owner/'+path,{method:'POST',body,signal,redirect:'error',mode:'same-origin',
      credentials:typeof __SYNTHETIC__!=='undefined'&&__SYNTHETIC__?'same-origin':'omit',cache:'no-store',headers:{Authorization:'Bearer '+key}});
    if(response.status===403){clear();throw Error('Проверьте доступ или войдите снова.')}
    if(!response.ok)throw Error(({429:'Лимит исчерпан.',409:'Проверьте состояние операции и повторите.',
      422:'Проверьте разрешённую карту или содержимое файла.',413:'Превышен размер файла.'} as Record<number,string>)[response.status]||
      'Не удалось выполнить действие. Обновите список и повторите.');
    const value=await response.json();signal.throwIfAborted();return value;
  }
  async function run(fn:()=>Promise<void>){
    if(controls.disabled)return;
    controls.disabled=true;current=new AbortController();input('link').value='';say('Выполняется…');
    try{await fn()}catch(e){say(e instanceof Error?e.message:'Повторите действие.')}
    finally{controls.disabled=false;current=undefined}
  }
  async function history(){
    const rows=await post('history');
    const host=get('history');host.replaceChildren();
    for(const row of rows){
      const line=document.createElement('article');
      line.textContent=row.map+(row.windows?' · v2':'')+' · '+new Date(row.created*1000).toLocaleString(pin?'ru':undefined)+(pin?' · пакеты без индекса · ':' · ')+(row.size/1048576).toFixed(2)+' МиБ · ';
      const action=(title:string,route:string)=>{
        const b=document.createElement('button');b.textContent=title;
        b.onclick=()=>run(async()=>{
          const res=await post(row.id+'/'+route);
          if(res.link)input('link').value=location.origin+'/#'+res.link;
          await history();say(res.link?(row.windows?'24 часа, до 24 запросов индекса и сцены и 1024 чтений окон. Передайте ссылку лично.':
            'Ссылка действует 24 часа или 24 чтения. Передайте её лично.'):'Готово.');
        });
        line.append(b);
      };
      if(row.state==='ready'){
        line.append('Ссылок · '+row.active+' ');
        action('Создать ссылку','link');
        if(row.active)action('Отозвать все','revoke');
      }else if(row.state==='writing'||row.state==='uncertain'){
        line.append(row.state==='writing'?'Идёт запись. Обновите список позже.':
          'Запись не подтверждена. Требуется проверка оператором. Место зарезервировано.');
      }else if(row.state==='unchecked'){
        line.append('Требуется проверка старой версии ');
        action('Проверить','finish');
        if(row.active)action('Отозвать все','revoke');
      }else{
        line.append('Незавершённая передача · частей '+row.done+' ');
        action('Удалить незавершённую копию','discard');
      }
      host.append(line);
    }
    say(rows.length?'Выберите матч.':'Матчей пока нет.');
  }
  get('login').onclick=()=>run(async()=>{
    const key=input('credential').value.trim();input('credential').value='';
    if(!/^[a-f0-9]{64}$/.test(key))throw Error('Нужен код доступа владельца.');
    session=(await post('login',undefined,key)).session;
    get('login-form').hidden=true;get('account').hidden=false;await history();
  });
  get('logout').onclick=()=>run(async()=>{
    try{await post('logout');say('Сеанс завершён.')}finally{clear()}
  });
  get('refresh').onclick=()=>run(history);
  get('send').onclick=()=>run(async()=>{
    const file=input('prepared').files?.[0];
    if(pin){
      if(!file||!input('consent').checked)throw Error('Выберите fixture.zq2 и подтвердите передачу.');
      await uploadFixture(file,current!.signal,hash,post,say);
      input('consent').checked=false;await history();say('Окна матча проверены. Создайте ссылку.');return;
    }
    if(!file||!file.name.endsWith('.zqr')||!file.size||file.size>32*unit||!input('consent').checked)
      throw Error('Выберите .zqr до 256 МиБ и подтвердите право передачи.');
    say('Проверяю локальную копию…');
    const windows=localV2&&input('windows').checked;
    if(windows&&file.size>64*1048576)throw Error('Для v2 максимум 64 МиБ.');
    const bytes=new Uint8Array(await file.arrayBuffer());
    if(windows){
      const {manifest,chunks}=await pack(bytes,current!.signal);
      const task=await post('windows',JSON.stringify(manifest));
      for(let i=task.done;i<chunks.length;i++){
        say('Окно '+(i+1)+' из '+chunks.length);
        await post(task.id+'/part/'+i,chunks[i]);
      }
      await post(task.id+'/finish');
      input('consent').checked=false;await history();say('Окна матча проверены. Создайте ссылку.');return;
    }
    validate(bytes);
    const {map,bytes:clean}=preparedCopy(bytes);
    const sha=await hash(bytes);
    if(__SYNTHETIC__&&sha!=='328b40a9d3e65c02554765cd9193c40b2b893545a38ba28ba1980a70891271ce')
      throw Error('На этом стенде разрешён только fixture.zqr.');
    if(bytes.length!==clean.length||!bytes.every((x,i)=>x===clean[i]))throw Error('Нужна очищенная копия из desktop.');
    const chunks=[];
    for(let i=0;i<bytes.length;i+=unit)chunks.push(await hash(bytes.subarray(i,i+unit)));
    const task=await post('start',JSON.stringify({map,sha,size:bytes.length,chunks}));
    for(let i=task.done;i<chunks.length;i++){
      say('Часть '+(i+1)+' из '+chunks.length);
      await post(task.id+'/part/'+i,bytes.subarray(i*unit,(i+1)*unit));
    }
    await post(task.id+'/finish');
    input('consent').checked=false;await history();say('Матч сохранён. Доступ открывается отдельной ссылкой.');
  });
  get('stop').onclick=()=>current?.abort();
  input('link').onclick=()=>input('link').select();
}
