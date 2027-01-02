import type { PlayerFrame, RoundData } from '$lib/types/replay/replay_pb';
import { holdsPose, latestFrameIndex } from '../replay/index';
import { gaitFor } from './locomotion';

// Only the exported directional loops have a known one-cycle convention.
// Do not retime a custom action, an idle fallback, or a set with incompatible
// periods (the selected direction can change between two samples).
export function stridePeriods(clips: ReadonlyMap<string, {duration: number}>) {
  const periods = new Map<string, number>();
  for (const [name, clip] of clips) {
    const gait = /^(walk|run|crouch)_(?:n|ne|e|se|s|sw|w|nw)_rifle$/.exec(name)?.[1];
    if (!gait) continue;
    const d = clip.duration;
    const consistent = !periods.has(gait) || periods.get(gait) === d;
    periods.set(gait, consistent && d > 0 && Number.isFinite(d) ? d : 0);
  }
  return periods;
}

// Absolute sampling is required for seeks. Cache one round per actor, with
// one fractional cycle at each sample, never a render-time delta accumulator.
export function agentStride(samples: PlayerFrame[], rate: number, round: RoundData,
                            periods: ReadonlyMap<string, number>,
                            recordedGait?: (frame: PlayerFrame) => string) {
  const first = latestFrameIndex(samples, round.startTick - 1) + 1;
  const last = latestFrameIndex(samples, round.endTick);
  const phases = new Float64Array(Math.max(0, last - first)).fill(NaN);
  let groundKnown = false;
  for (let i = first; i <= last; ++i) {
    if (samples[i].isAlive && samples[i].onGround) { groundKnown = true; break; }
  }
  let phase = NaN;
  for (let i = first; i < last; ++i) {
    const a = samples[i], b = samples[i + 1];
    // Respect exactly the scene's holds at death, side changes, gaps and warps.
    if (holdsPose(a, b, rate)) {
      phase = NaN;
      continue;
    }
    const seconds = (b.tick - a.tick) / rate;
    const gait = recordedGait ? recordedGait(a) : gaitFor(Math.hypot(b.x - a.x, b.y - a.y) / seconds, a.isDucking);
    const duration = periods.get(gait);
    if (!duration) {
      phase = NaN;
      continue;
    }
    // Keep the original phase on entry. On changing gait, carry the fraction
    // of the previous stride into the new clip, not its elapsed seconds.
    if (!Number.isFinite(phase)) phase = (a.tick / rate / duration) % 1;
    phases[i - first] = phase;
    if (!groundKnown || a.onGround) phase = (phase + seconds / duration) % 1;
  }
  return {
    round,
    timeAt(tick: number, duration: number) {
      const index = latestFrameIndex(samples, tick);
      const phase = phases[index - first];
      if (!Number.isFinite(phase)) return undefined;
      const a = samples[index];
      const elapsed = groundKnown && !a.onGround ? 0 : (tick - a.tick) / rate;
      return (phase * duration + elapsed) % duration;
    }
  };
}
