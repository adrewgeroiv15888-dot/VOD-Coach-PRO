import type { NadeEvent } from '$lib/types/replay/replay_pb';

// Only standalone SmokeStart records describe clouds. Legacy projectile
// destruction records may also have an estimated fade and a nonzero radius.
export function isSmokeEffect(nade: NadeEvent): boolean {
  return nade.nadeType === 'smoke' && !nade.trajectory.length && !nade.trajectory3d.length &&
    nade.tick === nade.detonationTick && nade.effectRadius > 0 && nade.fadeTick > nade.detonationTick &&
    [nade.endX, nade.endY, nade.endZ].every(Number.isFinite);
}

export function smokeActive(nade: NadeEvent, tick: number, roundStart: number): boolean {
  return nade.detonationTick >= roundStart && tick >= nade.detonationTick && tick < nade.fadeTick;
}

// Visual envelope only. Do not use the approximation as a visibility test.
export function smokeEnvelope(age: number) {
  const bloom = Math.max(0, Math.min(1, age * 10));
  const fade = Math.max(0, Math.min(1, (1 - age) * 10));
  return { opacity: .91 * bloom * fade, scale: .25 + .75 * bloom };
}
