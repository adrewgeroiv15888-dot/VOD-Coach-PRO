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
    if (!prev.isAlive || prev.tick < start || prev.team !== current.team || samples[i].tick - prev.tick > rate / 4) break;
    // A switch into an already reloading sample does not date the reload.
    if (prev.weapon !== current.weapon)
      return current.isReloading ? Infinity : (tick - samples[i].tick) / rate;
    if (current.isReloading && !prev.isReloading)
      return (tick - samples[i].tick) / rate;
  }
  return Infinity;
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
