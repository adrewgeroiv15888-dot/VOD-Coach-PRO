import type { PlayerFrame } from '../types/replay/replay_pb';

function lastIndexAtOrBefore(list: readonly (PlayerFrame | number)[], tick: number) {
  let lo = 0, hi = list.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    const item = list[mid];
    if ((typeof item === 'number' ? item : item.tick) <= tick) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}

// weapon_reload records a player and tick, but no item. Only refine a rising
// flag on the same item across one native sample (16 Hz). Older recordings
// without events keep the first observed flag as their visual approximation.
function reloadStart(a: PlayerFrame, b: PlayerFrame, rate: number, reloads: readonly number[]) {
  if (b.tick - a.tick > Math.max(1, Math.round(rate / 16))) return b.tick;
  const i = lastIndexAtOrBefore(reloads, b.tick);
  if (i < 0 || reloads[i] < a.tick || (i > 0 && reloads[i - 1] >= a.tick)) return b.tick;
  return reloads[i];
}

// Return just the current action. A missing or finished clip cannot uncover
// an older draw or shot. Recompute from the selected player's timeline on seek.
export function povAction(samples: PlayerFrame[], tick: number, rate: number, start: number, end: number,
                          shots: readonly number[], reloads: readonly number[]) {
  const index = lastIndexAtOrBefore(samples, tick);
  const current = samples[index];
  if (!current?.isAlive || !current.steamId || !current.weapon || (current.team !== 2 && current.team !== 3) ||
      rate <= 0 || current.tick < start || tick > end ||
      tick - current.tick > rate / 4 || samples[index - 1]?.tick === current.tick) return;
  const shot = shots[lastIndexAtOrBefore(shots, tick)] ?? -Infinity;
  const age = (at: number) => (tick - at) / rate;
  const fire = () => ({kind: 'shoot1', age: age(shot)} as const);
  const reload = (at: number) => ({kind: 'reload', age: age(at)} as const);
  function linked(i: number): boolean {
    const a = samples[i], b = samples[i + 1];
    return a?.isAlive && b?.isAlive && !!a.weapon && !!b.weapon && a.steamId === b.steamId && a.team === b.team &&
      a.tick >= start && b.tick <= end && b.tick > a.tick && b.tick - a.tick <= rate / 4 &&
      samples[i - 1]?.tick !== a.tick && samples[i + 2]?.tick !== b.tick;
  }

  // The next sample can corroborate an event already reached, never start it early.
  const next = samples[index + 1];
  if (!current.isReloading && next?.isReloading && linked(index) && next.weapon === current.weapon) {
    const at = reloadStart(current, next, rate, reloads);
    if (at <= tick && at > shot) return reload(at);
  }
  for (let i = index; i >= 0 && tick - samples[i].tick <= rate * 6; --i) {
    const b = samples[i];
    if (shot >= b.tick) return fire();
    if (!linked(i - 1)) return;
    const a = samples[i - 1];
    if (a.weapon !== b.weapon)
      return b.isReloading ? undefined : {kind: 'draw', age: age(b.tick)} as const;
    if (!a.isReloading && b.isReloading) {
      const at = reloadStart(a, b, rate, reloads);
      return shot >= at ? fire() : reload(at);
    }
    // An exact shot can precede the first sample with the reload flag down.
    if (a.isReloading && !b.isReloading) return shot >= a.tick ? fire() : undefined;
  }
}

// Source FOV values are horizontal at 4:3. Three's camera uses vertical FOV.
// The standard replay camera corresponds to 90 degrees horizontal.
export function scopeZoom(weapon: string, level: number) {
  if (!level) return 1;
  const fov = level === 1 ? 40 : weapon === 'AWP' ? 10 : 15;
  return /^(AWP|SSG 08|SCAR-20|G3SG1)$/i.test(weapon) ? 1 / Math.tan(fov * Math.PI / 360) : 1;
}

// Keep each valid eye sample even if its neighbour lacks an eye channel.
export function eyeAt(a: PlayerFrame, b: PlayerFrame, alpha: number) {
  function eye(f: PlayerFrame) {
    return f.hasEyePosition ? [f.eyeX, f.eyeY, f.eyeZ] : [f.x, f.y, f.z + (f.isDucking ? 46 : 64)];
  }
  const left = eye(a), right = eye(b);
  return left.map((v, i) => v + (right[i] - v) * alpha);
}

// Select only exported actions. A missing clip never dates a new action.
export function clipAt(clips: {idle:{duration:number};draw?:{duration:number};shoot1?:{duration:number};reload?:{duration:number}},
                       time: number, shot: number, drawAge: number, reloadAge: number) {
  if (clips.reload && reloadAge >= 0 && reloadAge < clips.reload.duration) return ['reload',reloadAge] as const;
  if (clips.shoot1 && shot >= 0 && shot < clips.shoot1.duration && shot <= drawAge) return ['shoot1',shot] as const;
  if (clips.draw && drawAge >= 0 && drawAge < clips.draw.duration) return ['draw',drawAge] as const;
  return ['idle',time % (clips.idle.duration || 1)] as const;
}

// Replay display names, including the reader's label for item 60.
// Keep the diagnostic restricted to fixed labels, even for imported replays.
export function quickWeaponLabel(weapon: string) {
  switch (weapon.toLowerCase()) {
    case 'glock': case 'glock-18': return 'Glock-18';
    case 'usp_silencer': case 'usp-s': return 'USP-S';
    case 'awp': return 'AWP';
    case 'deagle': case 'desert eagle': return 'Deagle';
    case 'ak47': case 'ak-47': return 'AK-47';
    case 'm4a1': case 'm4a1-s': return 'M4A1-S';
    case 'm4a4': return 'M4A4';
    default: return '';
  }
}
