import {playbackStart} from './timeline.mjs';
import {advance} from './frame-work.mjs';

// Time between animation frames belongs to the speed active during that
// interval. Round only for display, including across a pause and resume.
export function mountPlayback({steps,play,seek,speed,draw,frameDraw=draw,onStop,round,rate},clock=window){
  let last,previous,frame=null,anchor,started,multiplier,fraction=0;
  function stop(){
    steps?.cut();
    if(frame!==null)clock.cancelAnimationFrame(frame);
    onStop?.();
    frame=null;
    fraction=0;
    play.textContent='Пуск';
  }
  function position(now){
    return anchor+Math.max(0,now-started)*rate()*multiplier/1000;
  }
  function display(tick,paint=draw){
    if(!advance(seek,Math.floor(tick),round().End,paint))return true;
    stop();
    return false;
  }
  function step(now){
    const tick=position(now);
    if(display(tick,frameDraw)){
      if(now-last<=100)steps?.play(previous,Math.floor(tick),tick,now,1000/(rate()*multiplier));
      else steps?.cut();
      previous=Math.floor(tick);last=now;
      frame=clock.requestAnimationFrame(step);
    }
  }
  speed.onchange=()=>{
    steps?.cut();
    if(frame===null)return;
    const now=clock.performance.now();
    anchor=position(now);
    last=started=now;previous=Math.floor(anchor);
    multiplier=Number(speed.value);
    display(anchor);
  };
  seek.oninput=()=>{stop();draw()};
  play.onclick=()=>{
    const now=clock.performance.now();
    if(frame!==null){
      const tick=position(now);
      stop();
      if(display(tick))fraction=tick-Math.floor(tick);
      return;
    }
    anchor=+seek.value>=round().End?playbackStart(round()):+seek.value+fraction;
    last=started=now;previous=Math.floor(anchor);
    multiplier=Number(speed.value);
    play.textContent='Пауза';
    frame=clock.requestAnimationFrame(step);
  };
  return stop;
}
