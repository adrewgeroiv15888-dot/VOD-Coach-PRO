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
  if (span <= 0 || span > rate / 4 || b.tick > end ||
      !a.isAlive || !b.isAlive || a.team !== b.team ||
      Math.hypot(b.x - a.x, b.y - a.y, b.z - a.z) > 32 + 1200 * span / rate) {
    return [a, a, 0];
  }
  return [a, b, (tick - a.tick) / span];
}

export function lerpAngleDegrees(a: number, b: number, alpha: number): number {
  const delta = ((b - a + 540) % 360) - 180;
  return a + delta * alpha;
}

/** HUD values must not outlive their actor or disclose a future sample. */
export function hudFrameAt(frames: PlayerFrame[], tick: number, start: number, end: number, tickRate = 64): PlayerFrame | null {
  return frameAt(frames, tick, tickRate, start, end)?.[0] ?? null;
}
