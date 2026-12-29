import {fromBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '$lib/types/replay/replay_pb';
import {ReplayScene} from '$lib/renderer/ReplayScene';
import {ReplayClock} from '$lib/replay/clock';
import {receive} from './transfer';
import {checkScene} from './format';

const token=location.hash.slice(1);
history.replaceState(null,'','/');
const el=(id:string)=>document.getElementById(id)!;
const select=(id:string)=>el(id) as HTMLSelectElement;
const open=el('open') as HTMLButtonElement;
const status=el('status');
let dispose=()=>{};
window.addEventListener('pagehide',()=>{
  dispose();
  el('controls').hidden=true;el('gate').hidden=false;
  open.disabled=false;status.textContent='Повтор закрыт.';
});

async function start(){
  if(open.disabled)return;
  open.disabled=true;
  const controller=new AbortController();
  const signal=AbortSignal.any([controller.signal,AbortSignal.timeout(240000)]);
  let scene:ReplayScene|undefined, raf=0;
  dispose=()=>{
    controller.abort();cancelAnimationFrame(raf);document.onvisibilitychange=null;
    if(scene){
      scene.dispose();scene=undefined;
      const canvas=el('scene');
      canvas.replaceWith(canvas.cloneNode(false));
    }
  };
  try{
    if(!/^[a-f0-9]{64}$/.test(token))throw Error('Откройте полную ссылку от владельца матча.');
    const canvas=el('scene') as HTMLCanvasElement;
    if(!window.WebGL2RenderingContext)throw Error('Нужен браузер с WebGL 2.');
    status.textContent='Получаю повтор…';
    const replay=fromBinary(ReplayDataSchema,await receive(token,'replay',signal),{readUnknownFields:false});
    signal.throwIfAborted();
    const rate=replay.header?.tickRate;
    if(!rate||rate<=0||rate>512||!replay.frames.length||!replay.players.length||!replay.rounds.length||
       replay.rounds.some(r=>r.endTick<=r.startTick))throw Error('Неполный повтор.');
    status.textContent='Загружаю сцену…';
    const bytes=await receive(token,'scene',signal);
    signal.throwIfAborted();
    checkScene(bytes);
    const viewer=scene=new ReplayScene(canvas);
    viewer.setPlayerEquipmentSettings(false,false,false);
    viewer.setReplay(replay);
    const url=URL.createObjectURL(new Blob([bytes],{type:'model/gltf-binary'}));
    try{await viewer.loadMap(url,signal)}finally{URL.revokeObjectURL(url)}
    signal.throwIfAborted();
    const rounds=select('round'),player=select('player'),camera=select('camera'),speed=select('speed');
    const slider=el('tick') as HTMLInputElement;
    const play=el('play'), clock=new ReplayClock();
    let tick=0,limit=0,playing=false;
    rounds.replaceChildren(...replay.rounds.map((r,i)=>new Option('Раунд '+r.roundNumber,String(i))));
    player.replaceChildren(...replay.players.map((p,i)=>new Option('Игрок '+(i+1),String(p.steamId))));
    const focus=()=>viewer.setCamera(camera.value==='free'?'free':camera.value==='player'?'player':'follow',
      camera.value==='free'?null:BigInt(player.value));
    const pause=()=>{viewer.playback=playing=false;play.textContent='Играть';cancelAnimationFrame(raf);clock.reset()};
    const seek=(n:number)=>{
      tick=n;slider.value=String(Math.floor(n));viewer.setTick(n);
      const c=viewer.hudAt(n).clock;
      el('time').textContent=c.label+' '+c.time;
    };
    const jump=()=>{
      pause();
      const r=replay.rounds[Number(rounds.value)];
      slider.min=String(r.startTick);slider.max=String(limit=r.endTick);
      seek(r.freezetimeEndTick>r.startTick&&r.freezetimeEndTick<limit?r.freezetimeEndTick:r.startTick);
    };
    const advance=(now:number)=>{
      if(!playing)return;
      seek(clock.advance(now,tick,rate,Number(speed.value),limit));
      if(tick>=limit)pause();else raf=requestAnimationFrame(advance);
    };
    play.onclick=()=>{
      if(playing)return pause();
      if(tick>=limit)jump();
      clock.reset(performance.now());viewer.playback=playing=true;play.textContent='Пауза';raf=requestAnimationFrame(advance);
    };
    slider.oninput=()=>{pause();seek(Number(slider.value))};
    player.onchange=camera.onchange=focus;rounds.onchange=jump;
    document.onvisibilitychange=()=>{pause();viewer.setRendering(!document.hidden)};
    viewer.setPlayerSelectHandler(id=>{if(id){player.value=String(id);focus()}});
    jump();focus();viewer.setRendering(!document.hidden);
    el('map').textContent=replay.header!.mapName;
    el('controls').hidden=false;el('gate').hidden=true;
  }catch(e){
    if(controller.signal.aborted)return;
    dispose();
    status.textContent=signal.reason?.name==='TimeoutError'?'Загрузка заняла слишком много времени.':
      e instanceof Error?e.message:'Повтор недоступен.';
    open.disabled=false;open.textContent='Повторить';
  }
}
open.onclick=start;
