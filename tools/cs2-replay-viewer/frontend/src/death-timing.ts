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

type Kill = ReplayData['kills'][number];
type Round = ReplayData['rounds'][number];

// One recorded elimination per victim per round in standard match replays.
// Never resolve conflicting actors by array order, or infer a kill from a pose.
export function roundDeaths(replay: ReplayData) {
  const repeated = new Set<bigint>();
  const players = new Set<bigint>();
  for (const p of replay.players) {
    if (players.has(p.steamId)) repeated.add(p.steamId);
    players.add(p.steamId);
  }
  const result = new Map<number, Map<bigint, Kill | null>>();
  for (const k of replay.kills) {
    if (!k.victimSteamId || !players.has(k.victimSteamId) ||
        repeated.has(k.victimSteamId) || !Number.isSafeInteger(k.tick) || k.tick < 0) continue;
    const rounds = replay.rounds.filter(r => r.startTick <= k.tick && k.tick <= r.endTick);
    if (rounds.length !== 1) continue;
    const start = rounds[0].startTick;
    if (!result.has(start)) result.set(start, new Map());
    const byVictim = result.get(start)!;
    byVictim.set(k.victimSteamId, byVictim.has(k.victimSteamId) || repeated.has(k.killerSteamId) ? null : k);
  }
  return result;
}

export function deathTime(k: Kill, round: Round, rate: number) {
  return elapsedRoundTime(k.tick,round,rate);
}

export function elapsedRoundTime(tick:number, round:Round, rate:number) {
  const start = round.freezetimeEndTick;
  if (!Number.isFinite(rate) || rate <= 0 || !Number.isFinite(tick) ||
      ![round.startTick,start,round.endTick].every(Number.isSafeInteger) ||
      !start || start <= round.startTick || start >= round.endTick ||
      start > tick || tick > round.endTick) return '—';
  const s = Math.floor((tick - start) / rate);
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2,'0');
}

// Victim.Position() at the event supplies XY only. No floor or sampled Z.
export function deathPoint(k: Kill, transform: {pos_x:number;pos_y:number;scale:number}) {
  const {victimX:x, victimY:y} = k;
  if ((!x && !y) || !Number.isFinite(transform.pos_x) || !Number.isFinite(transform.pos_y) ||
      !Number.isFinite(transform.scale) || transform.scale <= 0) return null;
  const u = (x-transform.pos_x) / transform.scale / 1024;
  const v = (transform.pos_y-y) / transform.scale / 1024;
  return u>=0 && u<=1 && v>=0 && v<=1 ? {u,v} : null;
}

// Keep the historical event if frames are missing. A live HUD sample conflicts
// with a death status, even when it is a held sample before a telemetry gap.
export function visibleDeath(event: Kill | null | undefined, tick: number, round: Round,
  sample: PlayerFrame | null) {
  if (!event || tick < event.tick || tick > round.endTick || event.tick < round.startTick) return null;
  if (sample && (sample.steamId !== event.victimSteamId || sample.tick > tick ||
      (sample.tick >= round.startTick && sample.isAlive))) return null;
  return event;
}
