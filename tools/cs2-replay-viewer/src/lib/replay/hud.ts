type HudPlayer = {
  id: string;
  selected: boolean;
  dead: boolean;
  content: string;
};

const rendered = new WeakMap<HTMLElement, string>();

// Callers already escape demo strings while building the icon and label HTML.
export function updateMarkup(node: HTMLElement, html: string): void {
  if (rendered.get(node) === html) return;
  node.innerHTML = html;
  rendered.set(node, html);
}

// Preserve the actual button across HUD updates, including death and rewind.
// Replacing a whole team on every tick loses focus and reloads its icons.
export function updateTeam(panel: HTMLElement, players: HudPlayer[]): void {
  if (!players.length) {
    updateMarkup(panel, '<span class="muted">Нет данных игроков</span>');
    return;
  }
  rendered.delete(panel);
  const ids = new Set(players.map(player => player.id));
  const rows = new Map<string, HTMLElement>();
  for (const child of Array.from(panel.children)) {
    const row = child as HTMLElement;
    const id = row.dataset.steamid;
    if (id && ids.has(id)) rows.set(id, row);
    else row.remove();
  }
  players.forEach(({id, selected, dead, content}, index) => {
    let row = rows.get(id);
    if (!row) {
      row = panel.ownerDocument.createElement('div');
      row.className = 'hud-player';
      row.setAttribute('role', 'button');
      row.tabIndex = 0;
      row.dataset.steamid = id;
    }
    const pressed = String(selected);
    if (row.getAttribute('aria-pressed') !== pressed) row.setAttribute('aria-pressed', pressed);
    row.classList.toggle('dead', dead);
    updateMarkup(row, content);
    const current = panel.children.item(index);
    if (current !== row) panel.insertBefore(row, current);
  });
}

// Use the frame team, never the player's initial side (halftime / overtime).
export function teamTag(ownView:boolean, pov:{team:number; isAlive:boolean}|undefined, side:number){
  return !ownView && !!pov?.isAlive && (pov.team===2||pov.team===3) && side===pov.team;
}
