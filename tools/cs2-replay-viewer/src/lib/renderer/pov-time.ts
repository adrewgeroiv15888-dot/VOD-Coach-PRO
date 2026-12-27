import type { PlayerFrame } from '../types/replay/replay_pb';

// Derive action starts from the same sorted samples on play and on seek.
export function actionAge(samples: PlayerFrame[], tick: number, rate: number, start: number) {
  let lo = 0, hi = samples.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (samples[mid].tick <= tick) lo = mid + 1;
    else hi = mid;
  }
  const current = samples[lo - 1];
  if (!current?.isAlive || current.tick < start) return Infinity;
  for (let i = lo - 1; i > 0 && tick - samples[i].tick <= rate * 6; --i) {
    const prev = samples[i - 1];
    if (!prev.isAlive || prev.tick < start || samples[i].tick - prev.tick > rate / 2) break;
    if (prev.weapon !== current.weapon || (current.isReloading && !prev.isReloading))
      return (tick - samples[i].tick) / rate;
  }
  return Infinity;
}
