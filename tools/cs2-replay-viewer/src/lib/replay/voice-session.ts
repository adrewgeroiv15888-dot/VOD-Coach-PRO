// Private split-full voice is independent of the game's sound effects.
type Session = {id:string; path:string; lifetime:AbortSignal};
type Track = {id:bigint; url:string};
type Player = {id:bigint; audio:HTMLAudioElement; pending:boolean};
type State = {seconds:number; playing:boolean; speed:number; volume:number; allowed:(id:bigint)=>boolean};
const route='/api/3d-viewer/voice';

function checkedTracks(id:string, tracks:unknown):Track[] {
  if(!Array.isArray(tracks) || !tracks.length || tracks.length>16)throw Error('Неверный список голосов');
  const seen=new Set<string>();
  return tracks.map(row=>{
    const sid=row?.steam_id;
    if(typeof sid!=='string' || !/^[0-9]{17}$/.test(sid) || seen.has(sid) ||
       BigInt(sid)<=76561197960265728n || BigInt(sid)>=76561202255233024n ||
       row.url!==route+'/'+id+'/'+sid)throw Error('Неверный адрес или игрок голосовой дорожки');
    seen.add(sid);
    return {id:BigInt(sid),url:location.origin+route+'/'+id+'/'+sid};
  });
}

export function voiceSession(button:HTMLButtonElement, state:()=>State) {
  let session:Session|undefined;
  let request:AbortController|undefined;
  let ready:Track[]=[];
  let players:Player[]=[];
  function label(text:string, hint='Только локальные голоса из DEM'){
    button.textContent=text;
    button.title=hint;
    button.disabled=!session;
    button.setAttribute('aria-pressed',String(players.length>0));
  }
  function matches(s:Session){
    const ids=new URLSearchParams(location.search).getAll('match_id');
    return session===s && !s.lifetime.aborted && ids.length===1 && ids[0]===s.id;
  }
  function pause(){
    for(const p of players)p.audio.pause();
  }
  function stop(){
    const old=players;
    players=[];
    ready=[];
    request?.abort();
    request=undefined;
    for(const {audio} of old){
      audio.onerror=null;
      audio.pause();
      audio.removeAttribute('src');
      audio.load();
    }
    label('Загрузить голоса');
  }
  function reset(){
    session?.lifetime.removeEventListener('abort',reset);
    session=undefined;
    stop();
  }
  function bind(id:string,path:string,lifetime:AbortSignal){
    reset();
    const next={id,path,lifetime};
    if(!/^[0-9a-f]{16}$/.test(id))return;
    session=next;
    if(!matches(next)){reset();return;}
    lifetime.addEventListener('abort',reset,{once:true});
    label('Загрузить голоса');
  }
  function fail(message:string){
    stop();
    label('Ошибка голосов · повторить',message);
  }
  function sync(force=false){
    if(!players.length)return;
    if(!session || !matches(session)){reset();return;}
    const {seconds,playing,speed,volume,allowed}=state();
    for(const p of players){
      const a=p.audio;
      try{
        if(!playing || !allowed(p.id) || (Number.isFinite(a.duration)&&seconds>=a.duration)){
          a.pause();
          continue;
        }
        a.volume=volume;
        a.playbackRate=Math.max(0.5,Math.min(8,speed));
        if(force || Math.abs(a.currentTime-seconds)>0.18)a.currentTime=seconds;
        if(a.paused && !p.pending){
          p.pending=true;
          void a.play().catch(error=>{
            if(players.includes(p) && error?.name!=='AbortError')fail('Проверьте разрешение на воспроизведение');
          }).finally(()=>{p.pending=false;});
        }
      }catch{fail('Не удалось синхронизировать голоса');return;}
    }
  }
  async function click(){
    const s=session;
    if(!s || !matches(s)){reset();return;}
    if(request || players.length){stop();return;}
    if(ready.length){
      try{
        for(const track of ready){
          const audio=new Audio();
          const player={audio,id:track.id,pending:false};
          players.push(player);
          audio.preload='metadata';
          audio.onerror=()=>{
            if(players.includes(player))fail('Не удалось загрузить или декодировать голоса');
          };
          audio.src=track.url;
        }
        label('Выключить голоса');
        sync(true);
      }catch{fail('Ошибка аудиоустройства');}
      return;
    }
    const token=new AbortController();
    request=token;
    label('Голоса · отменить ожидание','Извлечение на компьютере может завершиться после отмены ожидания');
    const signal=AbortSignal.any([token.signal,s.lifetime,AbortSignal.timeout(930_000)]);
    const current=()=>request===token && session===s;
    try{
      const response=await fetch(route,{
        method:'POST',mode:'same-origin',redirect:'error',cache:'no-store',signal,
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({match_id:s.id,...(s.path?{path:s.path}:{})})
      });
      if(!current())return;
      const result=await response.json();
      if(!current())return;
      if(!matches(s)){reset();return;}
      signal.throwIfAborted();
      if(!response.ok)throw Error(result.detail || 'Ошибка подготовки голосов');
      if(result.match_id!==s.id)throw Error('Голоса не соответствуют матчу');
      switch(result.status){
        case 'ready':
          ready=checkedTracks(s.id,result.tracks);
          label('Включить голоса');
          break;
        case 'no_voice': label('Модуль не вернул дорожки','Это не доказывает отсутствие голоса в игре. Проверьте совместимость csgove.exe.');button.disabled=true;break;
        case 'source_missing': label('Нужна исходная DEM · повторить');break;
        case 'extractor_missing':
          label('Нет модуля голосов · повторить','Установите csgove.exe вручную в data/voice-extractor');
          break;
        default: throw Error('Неизвестный ответ модуля голосов');
      }
    }catch(error){
      if(current()){
        if(!matches(s))reset();
        else fail(signal.aborted?'Истекло время ожидания голосов':error instanceof Error?error.message:'Ошибка голосов');
      }
    }finally{
      if(current())request=undefined;
    }
  }
  button.addEventListener('click',click);
  reset();
  return {bind,reset,stop,pause,sync};
}
