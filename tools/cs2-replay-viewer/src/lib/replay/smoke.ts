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
