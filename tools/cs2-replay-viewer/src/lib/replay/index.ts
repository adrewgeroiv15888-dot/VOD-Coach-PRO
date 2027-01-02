import type { PlayerFrame, ReplayData, RoundData } from '$lib/types/replay/replay_pb';

export type FrameIndex = Map<bigint, PlayerFrame[]>;

export function indexFrames(replay: ReplayData): FrameIndex {
  const index: FrameIndex = new Map();
  for (const frame of replay.frames) {
    const list = index.get(frame.steamId);
    if (list) list.push(frame);
    else index.set(frame.steamId, [frame]);
  }
  for (const frames of index.values()) frames.sort((a, b) => a.tick - b.tick);
  return index;
}

export function roundStart(round: RoundData): number {
  return round.freezetimeEndTick > round.startTick ? round.freezetimeEndTick : round.startTick;
}

// Root interpolation and the gait clock must break at the same discontinuities.
export function holdsPose(a: PlayerFrame, b: PlayerFrame, rate: number) {
  const span = b.tick - a.tick;
  return span <= 0 || span > rate / 4 || !a.isAlive || !b.isAlive || a.team !== b.team ||
    Math.hypot(b.x - a.x, b.y - a.y, b.z - a.z) > 32 + 1200 * span / rate;
}

export function frameAt(frames: PlayerFrame[], tick: number, tickRate = 64, start = -Infinity, end = Infinity): [PlayerFrame, PlayerFrame, number] | null {
  if (!frames.length || tick < start || tick > end || tick < frames[0].tick) return null;
  const rate = tickRate > 0 ? tickRate : 64;
  let low = 0;
  let high = frames.length - 1;
  while (low <= high) {
    const mid = (low + high) >>> 1;
    if (frames[mid].tick <= tick) low = mid + 1;
    else high = mid - 1;
  }
  const a = frames[Math.max(0, high)];
  const b = frames[Math.min(frames.length - 1, high + 1)];
  const span = b.tick - a.tick;
  // Never borrow a future player or interpolate a respawn, spectator
  // switch or missing segment. A short hold keeps the HUD and camera aligned.
  if (a.tick < start || tick - a.tick > 3 * rate) return null;
  if (b.tick > end || holdsPose(a, b, rate)) return [a, a, 0];
  return [a, b, (tick - a.tick) / span];
}

export function lerpAngleDegrees(a: number, b: number, alpha: number): number {
  const delta = ((b - a + 540) % 360) - 180;
  return a + delta * alpha;
}

/** Match the camera pose while keeping inventory, HP and life state at the last observation. */
export function radarFrameAt(frames: PlayerFrame[], tick: number, start: number, end: number, tickRate = 64): PlayerFrame | null {
  const match = frameAt(frames, tick, tickRate, start, end);
  if (!match) return null;
  const [a,b,t] = match;
  if (!t) return a;
  return {...a, x:a.x+(b.x-a.x)*t, y:a.y+(b.y-a.y)*t, z:a.z+(b.z-a.z)*t,
    yaw:lerpAngleDegrees(a.yaw,b.yaw,t)};
}

/** HUD values must not outlive their actor or disclose a future sample. */
export function hudFrameAt(frames: PlayerFrame[], tick: number, start: number, end: number, tickRate = 64): PlayerFrame | null {
  return frameAt(frames, tick, tickRate, start, end)?.[0] ?? null;
}

export function latestFrameIndex(frames: PlayerFrame[], tick: number): number {
  let low = 0, high = frames.length - 1, found = -1;
  while (low <= high) {
    const mid = (low + high) >>> 1;
    if (frames[mid].tick <= tick) { found = mid; low = mid + 1; }
    else high = mid - 1;
  }
  return found;
}

export function latestFrameAt(frames: PlayerFrame[], tick: number): PlayerFrame | null {
  const found = latestFrameIndex(frames, tick);
  return found >= 0 ? frames[found] : null;
}

export function rosterEvidence3D(replay: ReplayData | null, framesByPlayer: FrameIndex, activeRound: number,
                          currentTick: number, tickRate: number, selectedPlayer: bigint | null): string {
  const rd = replay?.rounds.find(r => r.roundNumber === activeRound);
  if (!rd || !replay) return 'Нет кадра';
  const ids = [...new Set(replay.players.map(p => p.steamId))].sort();
  const lines: string[] = [];
  let t = 0, ct = 0, stale = 0, unknown = 0, duplicates = replay.players.length - ids.length;
  ids.forEach((id, i) => {
    const frames = framesByPlayer.get(id) ?? [];
    const f = hudFrameAt(frames, currentTick, rd.startTick, rd.endTick, tickRate);
    const last = f ?? latestFrameAt(frames, currentTick);
    const label = '#' + (i + 1) + (id === selectedPlayer ? '*' : '');
    if (!last || last.tick < rd.startTick || last.tick > rd.endTick) {
      lines.push(label + ' нет снимка');
      return;
    }
    const duplicate = frames[frames.lastIndexOf(last) - 1]?.tick === last.tick;
    if (duplicate) duplicates++;
    const late = currentTick - last.tick > tickRate * .5;
    if (late) stale++;
    const side = last.team === 2 ? 'T' : last.team === 3 ? 'CT' : '?';
    if (!id || side === '?') unknown++;
    if (f && side === 'T') t++;
    if (f && side === 'CT') ct++;
    lines.push(label + ' ' + side + (last.isAlive ? ' жив' : ' погиб') + ' @' + last.tick +
      (duplicate ? ' дубль' : '') + (late ? ' вне окна' : '') + (!f ? ' вне HUD' : ''));
  });
  return '3D · R' + activeRound + ' · тик ' + Math.round(currentTick) + ' · HUD T ' + t + ' / CT ' + ct +
    ' · дубли ' + duplicates + ' · неизвестно ' + unknown + ' · вне окна ' + stale +
    '\n' + lines.join(' · ') + '\n# — номер ID в составе, * — выбран, @ — тик записи. Вне окна — старше 0,5 с.';
}
