// A tick and a local roster slot only. Never derive steps from speed or proximity.
export function stepIndex(rows,count){
  const index=new Map();
  if(!Array.isArray(rows)||rows.length>8192)return index;
  for(const row of rows){
    if(!Array.isArray(row)||row.length!==2)return new Map();
    const [tick,id]=row;
    if(!Number.isSafeInteger(tick)||tick<=0||tick>0xffffffff||
       !Number.isInteger(id)||id<1||id>count)return new Map();
    if(!index.has(id))index.set(id,new Set());
    index.get(id).add(tick);
  }
  for(const [id,set] of index)index.set(id,[...set].sort((a,b)=>a-b));
  return index;
}

// Never queue a backlog on slow frames. Only the most recent crossing can play.
export function crossing(list,from,to){
  if(!list||to<=from)return;
  let lo=0,hi=list.length;
  while(lo<hi){
    const m=(lo+hi)>>>1;
    if(list[m]<=to)lo=m+1;else hi=m;
  }
  if(lo&&list[lo-1]>from)return list[lo-1];
}

export function mountSteps(el){
  const button=el('stepToggle'),volume=el('stepVolume'),status=el('stepState');
  let since=0,ctx,gain,buffer,sample,list,enabled=false,generation=0;
  const live=new Set();
  function cut(){
    since=performance.now();
    for(const node of live){node.stop();node.disconnect()}
    live.clear();
  }
  function update(){
    button.disabled=!sample||!list?.length;
    button.textContent=enabled?'Выключить шаги':'Включить шаги';
    button.setAttribute('aria-pressed',String(enabled));
    status.textContent=!list?.length?'Нет записанных шагов игрока':!sample?'Нет проверенного звука шага в ZQA':
      'Только выбранный игрок · типовой шаг · поверхность неизвестна';
    el('stepLevel').textContent=volume.value+'%';
  }
  function disable(){
    generation++;enabled=false;cut();
    ctx?.close().catch(()=>{});ctx=gain=buffer=null;
    update();
  }
  function select(events){
    cut();list=events;
    if(!list?.length)disable();else update();
  }
  function bind(data){
    sample=data;disable();
  }
  button.onclick=async()=>{
    if(ctx){disable();return}
    if(button.disabled)return;
    const n=++generation;
    try{
      ctx=new AudioContext();
      const {channels,rate,pcm}=sample;
      buffer=ctx.createBuffer(channels,pcm.byteLength/(2*channels),rate);
      for(let c=0;c<channels;c++){
        const dst=buffer.getChannelData(c);
        for(let i=0;i<dst.length;i++)dst[i]=pcm.getInt16(2*(i*channels+c),true)/32768;
      }
      gain=ctx.createGain();gain.gain.value=+volume.value/100;gain.connect(ctx.destination);
      await ctx.resume();
      if(n!==generation)return;
      if(ctx.state!=='running')throw Error();
      since=performance.now();enabled=true;update();
    }catch{
      if(n===generation){disable();status.textContent='Браузер не включил звук'}
    }
  };
  volume.oninput=()=>{
    if(gain)gain.gain.value=+volume.value/100;
    if(+volume.value===0)cut();
    update();
  };
  function play(from,to,tick,now,msPerTick){
    if(!enabled||ctx.state!=='running'||!+volume.value||live.size>=3)return;
    const event=crossing(list,from,to);
    if(event===undefined)return;
    // Selection, consent or a mode change can land between animation frames.
    const when=now-(tick-event)*msPerTick;
    if(when<since||performance.now()-when>100)return;
    const node=ctx.createBufferSource();
    node.buffer=buffer;node.connect(gain);live.add(node);
    node.onended=()=>{node.disconnect();live.delete(node)};
    node.start();
  }
  document.addEventListener('visibilitychange',()=>{if(document.hidden)disable()});
  update();
  return {bind,select,cut,play,disable};
}
