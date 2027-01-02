const maps = ['mirage','nuke','ancient','anubis','dust2','inferno','overpass','train','vertigo','cache'];
export function heading(map:string, version:string|null, quality:string, player:number, team?:number) {
  // Never copy raw header text, the live diagnostics panel, renderer name or roster.
  const known = maps.find(m=>map===m || map==='de_'+m);
  const pb = version && /^v(?:[789]|1[0-4])$/.test(version) ? version : '?';
  const preset = ['high','balanced','compact'].includes(quality)?quality:'?';
  const slot = Number.isInteger(player) && player>0 && player<=128 ? player : '—';
  return 'Zequant 3D · PB '+pb+' · '+(known?'de_'+known:'?')+' · '+preset+
    ' · #'+slot+' '+(team===3?'CT':team===2?'T':'?');
}

export async function copyReport(field:HTMLTextAreaElement, note:HTMLElement) {
  const text = field.value;
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    if (field.value===text) note.textContent='Скопировано';
  } catch {
    if (field.value!==text || field.hidden) return;
    field.focus();
    field.select();
    note.textContent='Нажмите Ctrl+C для копирования';
  }
}
