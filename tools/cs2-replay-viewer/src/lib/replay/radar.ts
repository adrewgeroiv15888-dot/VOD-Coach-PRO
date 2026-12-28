// Same half-open lower section as the local de_nuke overview.
export function lowerFloor(map: string, z: number) {
  return map === 'de_nuke' && z >= -10000 && z < -495;
}

export function playerLabel(name: string | undefined, frame?: {team:number; isAlive:boolean; health:number} | null) {
  const side = frame?.team === 3 ? 'CT' : frame?.team === 2 ? 'T' : '';
  const status = !frame || !side ? 'Нет данных' : frame.isAlive ? frame.health + ' HP' : 'Погиб';
  return [side, name?.trim() || 'Без имени', status].filter(Boolean).join(' · ');
}
