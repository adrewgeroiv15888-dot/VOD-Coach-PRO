import type { PlayerFrame, ReplayData } from '$lib/types/replay/replay_pb';
import type { hudTimeline } from './hud-clock';

export type AudioCue = { player?: bigint; tick: number; kind: 'shot' | 'step' | 'reload' | 'bomb' | 'nade';
  x: number; y: number; z?: number; effect?: string };

export function effectKey(name: string) {
  // demoinfocs displays item 16 as M4A4 and item 60 as M4A1.
  // The internal item-16 classname is not the PB display label.
  if (name.toLowerCase()==='weapon_m4a1') return 'm4a4';
  const id = name.toLowerCase().replace(/^weapon_/, '').replace(/[^a-z0-9]/g, '');
  const aliases: Record<string,string> = {
    m4a1silencer:'m4a1s', uspsilencer:'usps', glock18:'glock',
    deserteagle:'deagle', dualberettas:'elite', scout:'ssg08'
  };
  return Object.prototype.hasOwnProperty.call(aliases,id) ? aliases[id] : id;
}

export function eventCues(data: ReplayData): AudioCue[] {
  const cues: AudioCue[] = [];
  for (const n of data.noises) {
    // Older "running" also includes PlayerSound with no indication of a footstep.
    const kind = n.noiseType === 'shooting' ? 'shot' : n.noiseType === 'footstep' ? 'step' :
      n.noiseType === 'weapon_reload' ? 'reload' : null;
    if (kind) cues.push({tick: n.tick, player:n.steamId, kind, x: n.x, y: n.y, z: n.z});
  }
  for (const b of data.bombs) cues.push({tick: b.tick, kind: 'bomb', x: b.x, y: b.y});
  const flashes = new Map<string, ReplayData['nades'][number]>();
  for (const n of data.nades) {
    // Projectile destruction also has a radius and may be recorded seconds after
    // the actual explosion. Only standalone effect records can trigger a cue.
    if (n.trajectory?.length || n.trajectory3d?.length || !(n.detonationTick > 0 && n.effectRadius > 0) ||
        !['smoke','hegrenade','flashbang'].includes(n.nadeType)) continue;
    if (n.nadeType === 'flashbang' && n.throwerSteamId) {
      // The same flash can arrive twice, once rounded to the 1/32-unit grid.
      // Keep distinct players, positions and ticks, even in the same frame.
      const key = n.throwerSteamId + ':' + n.detonationTick;
      const prev = flashes.get(key);
      if (prev && Math.max(Math.abs(n.endX-prev.endX), Math.abs(n.endY-prev.endY),
                           Math.abs(n.endZ-prev.endZ)) <= 1/64) continue;
      flashes.set(key,n);
    }
    cues.push({tick:n.detonationTick, kind:'nade', effect:n.nadeType, x:n.endX, y:n.endY});
  }
  return cues.sort((a,b) => a.tick - b.tick);
}

// Build the desktop queue once. A movement sample can veto a recorded
// footstep, but can never create one or establish the surface.
export function playbackCues(data: ReplayData, hudAt: ReturnType<typeof hudTimeline>,
    frameAt: (id: bigint, tick: number) => PlayerFrame | null) {
  const rate = data.header?.tickRate;
  const breaks = new Map<bigint, {tick:number}[]>();
  function interrupt(id: bigint, tick: number) {
    if (!breaks.has(id)) breaks.set(id, []);
    breaks.get(id)!.push({tick});
  }
  for (const n of data.noises) if (n.noiseType === 'jump') interrupt(n.steamId,n.tick);
  for (const k of data.kills) interrupt(k.victimSteamId,k.tick);
  for (const events of breaks.values()) events.sort((a,b)=>a.tick-b.tick);

  return eventCues(data).filter(({kind,player,tick}) => {
    if (kind !== 'step') return true;
    if (!player || !rate || !Number.isFinite(rate) || rate <= 0) return false;
    const {round,clock} = hudAt(tick);
    if (!round || !['play','planting','planted','defusing'].includes(clock.phase)) return false;
    const frame = frameAt(player,tick);
    if (!frame?.isAlive || !frame.onGround || frame.tick < round.startTick ||
        frame.tick > tick || tick-frame.tick > rate/4) return false;
    // A jump or death can fall between samples. Never assume an ordering
    // within one tick. Require a newer grounded sample before resuming.
    const events = breaks.get(player);
    const last = events && events[firstCueAfter(events,tick)-1];
    return !last || last.tick < frame.tick;
  });
}

// The selected player's interpolated pose is the listener in both player
// views. The chase camera offset is visual only. Pan is horizontal, while
// distance uses recorded player origins, without a floor or occlusion model.
export function stepMix(event: AudioCue, id: bigint, listener: PlayerFrame | null,
    round: {startTick:number; endTick:number}, rate:number, deathTick?:number) {
  const {tick,x,y,z}=event;
  if (event.kind!=='step' || !event.player || !id || !listener?.isAlive || listener.steamId!==id ||
      (listener.team!==2 && listener.team!==3) || !Number.isFinite(rate) || rate<=0 ||
      !Number.isSafeInteger(tick) || !Number.isSafeInteger(listener.tick) ||
      tick<round.startTick || tick>round.endTick || listener.tick<round.startTick ||
      listener.tick>tick || tick-listener.tick>rate/4 ||
      (deathTick!==undefined && deathTick>=round.startTick && deathTick<=tick)) return null;
  // Local steps belong to the listener even between sparse position samples.
  if (event.player===id) return {pan:0, attenuation:1};
  if (![x,y,listener.x,listener.y,listener.yaw].every(Number.isFinite)) return null;
  const dx=x-listener.x, dy=y-listener.y, yaw=listener.yaw*Math.PI/180;
  const dz=z!==undefined && Number.isFinite(z) && Number.isFinite(listener.z) ? z-listener.z : 0;
  const side=(dx*Math.sin(yaw)-dy*Math.cos(yaw))/Math.max(100,Math.hypot(dx,dy));
  return {pan:Math.max(-1,Math.min(1,side)), attenuation:1/(1+Math.hypot(dx,dy,dz)/900)};
}

export function firstCueAfter(cues: readonly {tick:number}[], tick: number): number {
  let lo = 0, hi = cues.length;
  while (lo < hi) { const mid = (lo + hi) >>> 1; if (cues[mid].tick <= tick) lo = mid + 1; else hi = mid; }
  return lo;
}

// Limit lookups separately from Web Audio sources. A missing sample must
// neither consume a source slot nor get retried on a later update.
export function startCueBatch(cues: readonly AudioCue[], previous: number, tick: number,
    start: (event: AudioCue) => boolean) {
  const begin = firstCueAfter(cues, previous);
  const end = Math.min(cues.length, begin + 32);
  let started = 0;
  for (let i = begin; i < end && cues[i].tick <= tick && started < 12; i++) {
    if (start(cues[i])) started++;
  }
}

type Batch = Record<string, string | {pcm:string; source?:string}>;

// Only fixed extraction tags may enter the support report. A VPK selection
// cannot identify which variant was heard in the recorded match.
function extraction(key:string, source:unknown) {
  if (typeof source!=='string') return;
  if (key==='glock' && source==='glock_02') return 'из VPK · glock_02, вариант в матче неизвестен';
  if ((key==='usp' && /^usp_unsilenced_0[123]$/.test(source)) ||
      (key==='usps' && /^usp_0[123]$/.test(source))) {
    return 'из VPK · '+source+', глушитель в матче не подтверждён';
  }
  if (source==='representative' && !['glock','usp','usps'].includes(key)) {
    return key==='step' ? 'из VPK · пример шага, поверхность неизвестна' : 'из VPK · пример эффекта';
  }
}

const problems = {
  missing:'нет в кэше', unsupported:'извлечение не поддерживается', corrupt:'повреждённый WAV',
  limit:'лимит', omitted:'нет ключа в ответе', decode:'ошибка декодирования', read:'ошибка чтения'
};
type Problem = keyof typeof problems;

// A decode already submitted to Web Audio cannot be cancelled. Serialize across
// toggles and discard results from any superseded session.
export class EffectCache {
  samples = new Map<string,AudioBuffer>();
  private readonly issues = new Map<string,Problem>();

  private readonly sources = new Map<string,string>();

  // Same precedence as cue(). Keep extraction metadata with the decoded buffer.
  describe(key:string, manual:boolean) {
    if (manual) return 'ручной WAV · источник не проверен';
    const issue = this.issues.get(key);
    if (!this.samples.has(key)) return issue ? problems[issue]+' · без звука' : 'WAV не загружен';
    const variant = this.sources.get(key) ?? (key==='step' ? 'источник не подтверждён, поверхность неизвестна' :
      key==='glock' ? 'по ключу Glock, запись не подтверждена' :
      key==='usp'||key==='usps' ? 'источник неизвестен, глушитель не подтверждён' : 'источник не подтверждён');
    return (issue ? 'прежний WAV из памяти ('+problems[issue]+')' : 'WAV из кэша')+' · '+variant;
  }

  private pending = Promise.resolve();
  private session?: AbortController;
  private opening?: AbortSignal;
  private mapKey?: string;
  private readonly encoded = new Map<string,number>();

  private readonly reset = () => this.clear();

  clear() {
    this.session?.abort();
    this.opening?.removeEventListener('abort',this.reset);
    this.opening = undefined;
    this.mapKey = undefined;
    this.samples.clear();
    this.issues.clear();
    this.sources.clear();
    this.encoded.clear();
  }

  load(keys:string[], read:(keys:string[], signal:AbortSignal)=>Promise<Batch>,
       decode:(data:ArrayBuffer)=>Promise<AudioBuffer>, report:(message:string)=>void,
       opening?:AbortSignal, mapKey?:string, published?:string) {
    // A local server has one profile. The server validates map_key against
    // the installation, shared VPKs and exporter on every cache read.
    if (opening?.aborted) return Promise.resolve();
    const pinned = opening && mapKey && /^v4-[a-f0-9]{20}(-r[1-4])?$/.test(mapKey);
    const same = pinned && this.opening===opening && this.mapKey===mapKey;
    // A publication can join an existing user-enabled read, never start or
    // replace a session. Serialize it behind the initial snapshot/decode.
    if (published !== undefined) {
      if (!same || !this.session) return Promise.resolve();
    } else {
      if (same) this.session?.abort();
      else {
        this.clear();
        this.opening = opening;
        this.mapKey = pinned ? mapKey : undefined;
        opening?.addEventListener('abort',this.reset,{once:true});
      }
      this.session = new AbortController();
    }
    const {signal} = this.session;
    const unique = [...new Set(keys.filter(k=>/^[a-z0-9]{1,48}$/.test(k)))];
    const wanted = unique.slice(0,32);
    const requested = published === undefined ? wanted : [published];
    this.pending = this.pending.then(async()=>{
      if (signal.aborted) return;
      if (published !== undefined && (!wanted.includes(published) || this.samples.has(published))) return;
      if (published === undefined) {
        for (const key of this.issues.keys()) if (!wanted.includes(key)) this.issues.delete(key);
      }
      const batch = requested.length ? await read(requested,signal) : {};
      if (signal.aborted) return;
      const counts = {missing:0,unsupported:0,corrupt:0,omitted:0,decode:0,limit:unique.length-wanted.length};
      // Limit both the response and the union of old and new samples. Only
      // replace a working buffer after the corresponding decode succeeds.
      let remaining = 12<<20, encoded = 0, decoded = 0, kept = 0;
      const size = (buffer?:AudioBuffer) => buffer ? buffer.length*buffer.numberOfChannels*4 : 0;
      for (const [key,buffer] of this.samples) {
        if (!wanted.includes(key)) {
          this.samples.delete(key);
          this.sources.delete(key);
          this.encoded.delete(key);
        } else {
          encoded += this.encoded.get(key)!;
          decoded += size(buffer);
          kept++;
        }
      }
      for (const key of requested) {
        if (signal.aborted) return;
        const reject = (reason:Exclude<Problem,'read'>) => {
          counts[reason]++;
          this.issues.set(key,reason);
        };
        if (!Object.hasOwn(batch,key)) { reject('omitted'); continue; }
        const item = batch[key];
        if (item==='missing'||item==='unsupported'||item==='limit') { reject(item); continue; }
        if (!item || typeof item==='string') { reject('corrupt'); continue; }
        let decoding = false;
        try {
          if (item.pcm.length > 4*Math.ceil(Math.min(remaining,4<<20)/3)) { reject('limit'); continue; }
          const raw = atob(item.pcm);
          // decodeAudioData detaches its ArrayBuffer. Account for the WAV first.
          const length = raw.length;
          if (length > Math.min(remaining,4<<20)) { reject('limit'); continue; }
          remaining -= length;
          const nextEncoded = encoded - (this.encoded.get(key) ?? 0) + length;
          if (nextEncoded > (12<<20)) { reject('limit'); continue; }
          const bytes = new Uint8Array(length);
          for (let i=0; i<length; i++) bytes[i] = raw.charCodeAt(i);
          decoding = true;
          const buffer = await decode(bytes.buffer);
          if (signal.aborted) return;
          const old = this.samples.get(key);
          const nextDecoded = decoded - size(old) + size(buffer);
          if (nextDecoded > (48<<20)) { reject('limit'); continue; }
          if (old) kept--;
          encoded = nextEncoded;
          decoded = nextDecoded;
          this.encoded.set(key,length);
          this.samples.set(key,buffer);
          const source = extraction(key,item.source);
          if (source) this.sources.set(key,source);
          else this.sources.delete(key);
          this.issues.delete(key);
        } catch {
          if (signal.aborted) return;
          reject(decoding?'decode':'corrupt');
        }
      }
      if (!signal.aborted) report(`Кэш WAV: ${this.samples.size} · отсутствуют: ${counts.missing} · не поддерживаются: ${counts.unsupported} · повреждены: ${counts.corrupt} · сверх лимита: ${counts.limit} · без ответа: ${counts.omitted} · ошибок декодирования: ${counts.decode} · сохранено прежних: ${kept}`);
    }).catch(()=>{
      if (signal.aborted) return;
      for (const key of requested) this.issues.set(key,'read');
      report('Не удалось проверить кэш WAV. Сохранено прежних: '+this.samples.size+'. Проверьте путь и версию CS2.');
    });
    return this.pending;
  }
}

export function resetSoundCursor(fromClock:boolean, playing:boolean, previous:number, tick:number, rate:number) {
  return !fromClock || !playing || tick < previous || tick - previous > rate * 0.5;
}

// Use the same observed shots/steps/detonations for planning and playback.
// A bomb marker or reload has no generic automatic sample.
export function replayEffects(cues:AudioCue[], weapon:(cue:AudioCue)=>string) {
  const result=new Map<string,string>();
  for (const e of cues) {
    if (e.kind==='step') result.set('step','Шаг · поверхность неизвестна');
    if (e.kind==='nade' && e.effect) result.set(e.effect,'Граната · '+e.effect);
    if (e.kind==='shot' && e.player) {
      const w=weapon(e);
      if (w && effectKey(w)) result.set(effectKey(w),'Выстрел · '+w);
    }
  }
  return result;
}
