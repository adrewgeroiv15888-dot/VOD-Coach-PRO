import type { ReplayData } from '$lib/types/replay/replay_pb';

export type AudioCue = { player?: bigint; tick: number; kind: 'shot' | 'step' | 'reload' | 'bomb' | 'nade';
  x: number; y: number; effect?: string };

export function effectKey(name: string) {
  const id = name.toLowerCase().replace(/^weapon_/, '').replace(/[^a-z0-9]/g, '');
  const aliases: Record<string,string> = {
    m4a1silencer:'m4a1s', m4a1:'m4a1s', uspsilencer:'usps', glock18:'glock',
    deserteagle:'deagle', dualberettas:'elite', scout:'ssg08'
  };
  return aliases[id] || id;
}

export function eventCues(data: ReplayData): AudioCue[] {
  const cues: AudioCue[] = [];
  for (const n of data.noises) {
    // Older "running" also includes PlayerSound with no indication of a footstep.
    const kind = n.noiseType === 'shooting' ? 'shot' : n.noiseType === 'footstep' ? 'step' :
      n.noiseType === 'weapon_reload' ? 'reload' : null;
    if (kind) cues.push({tick: n.tick, player:n.steamId, kind, x: n.x, y: n.y});
  }
  for (const b of data.bombs) cues.push({tick: b.tick, kind: 'bomb', x: b.x, y: b.y});
  for (const n of data.nades) {
    // A projectile record can carry the same tick as the explicit effect.
    if (n.detonationTick > 0 && n.effectRadius > 0 && ['smoke','hegrenade','flashbang'].includes(n.nadeType))
      cues.push({tick:n.detonationTick, kind:'nade', effect:n.nadeType, x:n.endX, y:n.endY});
  }
  return cues.sort((a,b) => a.tick - b.tick);
}

export function firstCueAfter(cues: AudioCue[], tick: number): number {
  let lo = 0, hi = cues.length;
  while (lo < hi) { const mid = (lo + hi) >>> 1; if (cues[mid].tick <= tick) lo = mid + 1; else hi = mid; }
  return lo;
}
