import {mountLattice} from './lattice';
import {pin} from './paid';
import {windowPlayer} from './window-player';
import {validate} from '../../share/validate.mjs';
import {hudTimeline} from '$lib/replay/hud-clock';
import {owner} from './owner';
import {indexFrames,frameAt} from '$lib/replay';
import {fromBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '$lib/types/replay/replay_pb';
import {ReplayScene} from '$lib/renderer/ReplayScene';
import {ReplayClock} from '$lib/replay/clock';
import {receive} from './transfer';
import {checkScene} from './format';

window.addEventListener('hashchange',()=>{if(location.hash)location.reload()});
const token=location.hash.slice(1);
history.replaceState(null,'','/');
if(pin && getComputedStyle(document.body).getPropertyValue('--lattice-shell').trim()!=='2'){
  document.body.dataset.boot='failed';
  document.getElementById('boot')!.textContent='Aqviro · Стили не загрузились. Закройте вкладку и откройте исходную ссылку заново.';
  throw Error('Missing v2 stylesheet');
}
if(!token){
  document.getElementById('gate')!.hidden=true;
  document.getElementById('owner')!.hidden=false;
  owner();
}
if(pin)mountLattice(!!token,pin);
const el=(id:string)=>document.getElementById(id)!;
const select=(id:string)=>el(id) as HTMLSelectElement;
const open=el('open') as HTMLButtonElement;
const status=el('status');
let dispose=()=>{};
window.addEventListener('pagehide',()=>{
  if(!token)return;
  dispose();
  el('controls').hidden=true;el('gate').hidden=false;
  open.disabled=false;(el('open-flat') as HTMLButtonElement).disabled=false;status.textContent='Повтор закрыт.';
});

async function start(onlyFlat=false){
  if(open.disabled)return;
  open.disabled=true;
  const alternate=el('open-flat') as HTMLButtonElement;
  alternate.disabled=true;
  const controller=new AbortController();
  const signal=AbortSignal.any([controller.signal,AbortSignal.timeout(240000)]);
  let scene:ReplayScene|undefined, raf=0;
  dispose=()=>{
    controller.abort();cancelAnimationFrame(raf);document.onvisibilitychange=null;
    for(const id of ['play','mode','player','camera','round','tick']){
      const node=el(id);node.onclick=node.oninput=node.onchange=null;
    }
    el('flat').hidden=true;el('scene').parentElement?.classList.remove('waiting','holding');
    if(scene){
      scene.dispose();scene=undefined;
      const canvas=el('scene');
      canvas.replaceWith(canvas.cloneNode(false));
    }
  };
  try{
    if(!/^[a-f0-9]{64}$/.test(token))throw Error('Откройте полную ссылку от владельца матча.');
    const canvas=el('scene') as HTMLCanvasElement;
    if(!onlyFlat&&!window.WebGL2RenderingContext)throw Error('Нет WebGL 2. Выберите 2D.');
    status.textContent='Получаю повтор…';
    const pb=await receive(token,'replay',signal);
    const windows=pb[0]===123?await windowPlayer(pb,token,controller.signal):undefined;
    if(!windows)validate(pb);
    const replay=windows?.replay??fromBinary(ReplayDataSchema,pb,{readUnknownFields:false});
    signal.throwIfAborted();
    const rate=replay.header?.tickRate;
    if(!rate||!Number.isFinite(rate)||rate<=0||rate>512||!replay.frames.length||!replay.players.length||replay.players.length>64||replay.players.some((p,i)=>p.steamId!==BigInt(i+1))||!/^de_[a-z0-9_]{2,40}$/.test(replay.header?.mapName||'')||!replay.rounds.length||
       replay.rounds.some(r=>r.endTick<=r.startTick))throw Error('Неполный повтор.');
    const flat=el('flat') as HTMLCanvasElement;
    const ctx=flat.getContext?.('2d');
    let frames=ctx||windows?indexFrames(replay):undefined;
    if(!onlyFlat){
      status.textContent='Загружаю сцену…';
      const bytes=await receive(token,'scene',signal);
      signal.throwIfAborted();
      checkScene(bytes);
      scene=new ReplayScene(canvas);
      // Do not start the guest loop with an empty world behind the gate.
      if(pin)scene.setRendering(false);
      scene.setPlayerEquipmentSettings(false,false,false);
      scene.setReplay(replay,frames);
      const url=URL.createObjectURL(new Blob([bytes],{type:'model/gltf-binary'}));
      try{await scene.loadMap(url,signal)}finally{URL.revokeObjectURL(url)}
      signal.throwIfAborted();
    }
    const viewer=scene;
    const hud=viewer?viewer.hudAt:hudTimeline(replay.rounds,replay.bombs,rate);
    flat.hidden=!!viewer;canvas.hidden=!viewer;
    el('mode').hidden=!viewer;el('mode').textContent='2D · XY';
    select('camera').disabled=!viewer;
    let left=Infinity,right=-Infinity,bottom=Infinity,top=-Infinity;
    for(const f of replay.frames){
      if(!f.isAlive||!Number.isFinite(f.x+f.y))continue;
      left=Math.min(left,f.x);right=Math.max(right,f.x);
      bottom=Math.min(bottom,f.y);top=Math.max(top,f.y);
    }
    if(windows)[left,right,bottom,top]=windows.extent;
    const rounds=select('round'),player=select('player'),camera=select('camera'),speed=select('speed');
    const slider=el('tick') as HTMLInputElement;
    const play=el('play'), clock=new ReplayClock();
    let tick=0,limit=0,playing=false;
    rounds.replaceChildren(...replay.rounds.map((r,i)=>new Option('Раунд '+r.roundNumber,String(i))));
    player.replaceChildren(...replay.players.map((p,i)=>new Option('Игрок '+(i+1),String(p.steamId))));
    const focus=()=>viewer?.setCamera(camera.value==='free'?'free':camera.value==='player'?'player':'follow',
      camera.value==='free'?null:BigInt(player.value));
    const pause=()=>{playing=false;if(viewer)viewer.playback=false;play.textContent='Играть';cancelAnimationFrame(raf);clock.reset()};
    let waiting=false;
    function loadingWindow(value:boolean,hold=false){
      // During linear playback keep the last verified frame. Never show it as a sought frame.
      if(pin)canvas.parentElement!.classList.toggle('holding',value&&hold);
      if(value===waiting)return;
      waiting=value;
      const host=canvas.parentElement!;
      host.classList.toggle('waiting',value);
      viewer?.setRendering(!waiting&&flat.hidden&&!document.hidden);
    }
    function draw(){
      if(!ctx||!frames||flat.hidden||waiting)return;
      if(flat.width!==flat.clientWidth)flat.width=flat.clientWidth;
      if(flat.height!==flat.clientHeight)flat.height=flat.clientHeight;
      ctx.clearRect(0,0,flat.width,flat.height);
      const scale=Math.min((flat.width-50)/Math.max(1,right-left),(flat.height-50)/Math.max(1,top-bottom));
      const r=replay.rounds[Number(rounds.value)];
      for(const [id,samples] of frames){
        const pair=frameAt(samples,tick,rate,r.startTick,r.endTick);
        if(!pair?.[0].isAlive)continue;
        const [a,b,t]=pair;
        const x=flat.width/2+(a.x+(b.x-a.x)*t-(left+right)/2)*scale;
        const y=flat.height/2-(a.y+(b.y-a.y)*t-(bottom+top)/2)*scale;
        ctx.fillStyle=a.team===2?'#ffaa55':a.team===3?'#5eaaff':'#aaa';
        ctx.beginPath();ctx.arc(x,y,11,0,Math.PI*2);ctx.fill();
        if(String(id)===player.value){ctx.strokeStyle='white';ctx.lineWidth=2;ctx.stroke()}
        ctx.fillStyle='#11151a';ctx.font='bold 13px system-ui';ctx.textAlign='center';ctx.fillText(String(id),x,y+4);
      }
    }
    el('mode').onclick=()=>{
      canvas.parentElement!.classList.remove('holding');
      flat.hidden=!flat.hidden;canvas.hidden=!flat.hidden;
      camera.disabled=!flat.hidden;
      el('mode').textContent=flat.hidden?'2D · XY':'3D';
      viewer?.setRendering(!waiting&&flat.hidden&&!document.hidden);draw();
    };
    window.addEventListener('resize',draw,{signal:controller.signal});
    let pending:AbortController|undefined;
    const seek=(n:number)=>{
      pending?.abort();pending=undefined;
      if(windows&&!windows.contains(n)){
        const request=pending=new AbortController();
        const active=AbortSignal.any([controller.signal,request.signal]);
        const hold=!!pin&&playing&&!waiting&&windows.contains(tick);
        if(!hold){tick=n;slider.value=String(Math.floor(n))}
        if(pin&&!hold)el('position').textContent='—';
        el('time').textContent='Загрузка окна…';
        loadingWindow(true,hold);
        void windows.load(n,active).then(()=>{
          if(active.aborted)return;
          pending=undefined;
          frames=indexFrames(replay);viewer?.setFrameWindow(frames);
          seek(n);clock.reset(performance.now());
          if(playing)raf=requestAnimationFrame(advance);
        }).catch(()=>{
          if(active.aborted)return;
          pending=undefined;pause();loadingWindow(true);tick=n;slider.value=String(Math.floor(n));
          if(pin)el('position').textContent='—';
          el('time').textContent='Окно недоступно. Повторите переход.';
        });
        return false;
      }
      if(windows)loadingWindow(false);
      tick=n;slider.value=String(Math.floor(n));viewer?.setTick(n);draw();
      const c=hud(n).clock;
      if(pin)el('position').textContent='Тик '+slider.value;
      el('time').textContent=c.label+' '+c.time;
      return true;
    };
    const jump=()=>{
      pause();
      const r=replay.rounds[Number(rounds.value)];
      slider.min=String(r.startTick);slider.max=String(limit=r.endTick);
      seek(r.freezetimeEndTick>r.startTick&&r.freezetimeEndTick<limit?r.freezetimeEndTick:r.startTick);
    };
    const advance=(now:number)=>{
      if(!playing)return;
      if(!seek(clock.advance(now,tick,rate,Number(speed.value),limit)))return;
      if(tick>=limit)pause();else raf=requestAnimationFrame(advance);
    };
    play.onclick=()=>{
      if(playing)return pause();
      if(tick>=limit)jump();
      if(pending)return;
      if(windows&&!windows.contains(tick)){seek(tick);return}
      clock.reset(performance.now());playing=true;if(viewer)viewer.playback=true;play.textContent='Пауза';raf=requestAnimationFrame(advance);
    };
    slider.oninput=()=>{pause();seek(Number(slider.value))};
    player.onchange=camera.onchange=()=>{canvas.parentElement!.classList.remove('holding');focus();draw()};rounds.onchange=jump;
    document.onvisibilitychange=()=>{pause();viewer?.setRendering(!waiting&&flat.hidden&&!document.hidden)};
    viewer?.setPlayerSelectHandler(id=>{if(id){player.value=String(id);focus()}});
    // The controls change the grid height. Size both canvases in the final
    // layout, before a post-render resize can clear the first WebGL frame.
    el('map').textContent=replay.header!.mapName;
    el('controls').hidden=false;el('gate').hidden=true;
    jump();focus();viewer?.setRendering(!waiting&&!document.hidden);
  }catch(e){
    if(controller.signal.aborted)return;
    dispose();
    el('controls').hidden=true;el('gate').hidden=false;
    status.textContent=signal.reason?.name==='TimeoutError'?'Загрузка заняла слишком много времени.':
      e instanceof Error?e.message:'Повтор недоступен.';
    open.disabled=false;(el('open-flat') as HTMLButtonElement).disabled=false;open.textContent='Повторить';
  }
}
open.onclick=()=>start();
el('open-flat').onclick=()=>start(true);
open.disabled=false;
(el('open-flat') as HTMLButtonElement).disabled=false;

// Only expose the pinned shell after both assets and the role-specific handlers are ready.
if(pin){
  const shell=el('shell');
  shell.replaceWith(...shell.childNodes);
  el('boot').remove();
  document.body.dataset.boot='ready';
}
