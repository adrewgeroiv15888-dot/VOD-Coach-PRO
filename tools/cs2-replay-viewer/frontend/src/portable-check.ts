// Sample delivered ticks against monotonic wall time. Never adjust playback here.
export class PlaybackSample {
  private start?:{time:number;tick:number;last:number;end:number;gap:number};
  reset(){this.start=undefined}
  record(time:number,tick:number){
    if(!this.start){
      this.start={time,tick,last:time,end:tick,gap:0};
      return;
    }
    const s=this.start;
    s.gap=Math.max(s.gap,time-s.last);
    s.last=time;
    s.end=tick;
  }
  text(hz:number,speed:number){
    const s=this.start;
    if(!s||s.last-s.time<1000||hz<=0)return 'Для замера включите воспроизведение на 5 с без перемотки';
    const seconds=(s.last-s.time)/1000;
    const ticks=s.end-s.tick;
    return hz+' Гц ×'+speed+' · '+ticks.toFixed(1)+' тиков / '+seconds.toFixed(2)+' с'+
      ' · факт ×'+(ticks/hz/seconds).toFixed(2)+' · макс. интервал '+Math.round(s.gap)+' мс';
  }
}
