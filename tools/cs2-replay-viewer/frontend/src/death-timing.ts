import type {FrameIndex} from '$lib/replay';
import type {ReplayData,PlayerFrame} from '$lib/types/replay/replay_pb';

// Only the local scene and its HUD consume this index. Never change the replay,
// evidence, audio or exported frames. Keep the last pose until the first dead sample.
export function deathDisplayFrames(replay:ReplayData, raw:FrameIndex):FrameIndex {
  const result=new Map(raw);
  const rate=replay.header?.tickRate;
  if(!rate || !Number.isFinite(rate) || rate<=0)return result;
  const events=new Map<bigint,number[]>();
  for(const {tick,victimSteamId:id} of replay.kills){
    if(!id || !Number.isInteger(tick))continue;
    if(!events.has(id))events.set(id,[]);
    events.get(id)!.push(tick);
  }
  for(const [id,ticks] of events){
    const samples=raw.get(id);
    if(!samples)continue;
    ticks.sort((a,b)=>a-b);
    const display:PlayerFrame[]=[];
    let start=0, next=0;
    for(let i=1;i<samples.length;i++){
      const a=samples[i-1], b=samples[i];
      if(!a.isAlive || b.isAlive || a.team!==b.team || ![2,3].includes(a.team) ||
         b.tick<=a.tick || b.tick-a.tick>rate/16 ||
         samples[i-2]?.tick===a.tick || samples[i+1]?.tick===b.tick)continue;
      while(next<ticks.length && ticks[next]<a.tick)next++;
      const tick=ticks[next];
      if(tick===undefined || tick>=b.tick || ticks[next+1]<=b.tick)continue;
      if(!replay.rounds.some(r=>r.startTick<=a.tick && b.tick<=r.endTick))continue;
      // A same-tick live snapshot precedes the kill. frameAt selects the last tie.
      for(;start<i;start++)display.push(samples[start]);
      display.push({...a,tick,isAlive:false});
    }
    if(display.length){
      for(;start<samples.length;start++)display.push(samples[start]);
      result.set(id,display);
    }
  }
  return result;
}

// Match the local 2D feed, including source order for simultaneous events.
// Keep the same array between changes so the HUD can throttle ordinary frames.
export function localKillFeed<T extends {tick:number}>(
  kills:readonly T[], start:number, tick:number, rate:number, previous:readonly T[]=[]
):readonly T[] {
  const feed=kills.filter(k=>k.tick>=start && k.tick<=tick && tick-k.tick<6*rate)
    .sort((a,b)=>b.tick-a.tick).slice(0,5);
  return feed.length===previous.length && feed.every((k,i)=>previous[i]===k) ? previous : feed;
}
