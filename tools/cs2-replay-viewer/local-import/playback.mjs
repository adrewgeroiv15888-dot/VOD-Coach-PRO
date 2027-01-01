import {playbackStart} from './timeline.mjs';
import {advance} from './frame-work.mjs';

// Time between animation frames belongs to the speed active during that
// interval. Round only for display, including across a pause and resume.
export function mountPlayback({play,seek,speed,draw,round,rate},clock=window){
  let frame=null,anchor,started,multiplier,fraction=0;
  function stop(){
    if(frame!==null)clock.cancelAnimationFrame(frame);
    frame=null;
    fraction=0;
    play.textContent='Пуск';
  }
  function position(now){
    return anchor+Math.max(0,now-started)*rate()*multiplier/1000;
  }
  function display(tick){
    if(!advance(seek,Math.floor(tick),round().End,draw))return true;
    stop();
    return false;
  }
  function step(now){
    if(display(position(now)))frame=clock.requestAnimationFrame(step);
  }
  speed.onchange=()=>{
    if(frame===null)return;
    const now=clock.performance.now();
    anchor=position(now);
    started=now;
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
    started=now;
    multiplier=Number(speed.value);
    play.textContent='Пауза';
    frame=clock.requestAnimationFrame(step);
  };
  return stop;
}
