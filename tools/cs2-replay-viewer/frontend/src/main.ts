import { fromBinary } from '@bufbuild/protobuf';
import { ReplayScene } from '$lib/renderer/ReplayScene';
import { ReplayDataSchema, type PlayerFrame, type ReplayData } from '$lib/types/replay/replay_pb';

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const canvas = $('scene') as HTMLCanvasElement;
const loading = $('loading');
const status = $('status');
const tickInput = $('tick') as HTMLInputElement;
const roundSelect = $('round') as HTMLSelectElement;
const playerSelect = $('player') as HTMLSelectElement;
const clockLabel = $('clock');
const scene = new ReplayScene(canvas);

let replay: ReplayData | null = null;
let currentTick = 0;
let maxTick = 0;
let tickRate = 64;
let playing = false;
let speed = 1;
let lastFrame = 0;
let selectedPlayer: bigint | null = null;
let activeRound = 1;
let sightVisible = false;
let lastHudUpdate = 0;
const framesByPlayer = new Map<bigint, PlayerFrame[]>();
const playerNames = new Map<bigint, string>();

function showError(message: string) {
  loading.hidden = false;
  loading.innerHTML = '<div class="error"></div>';
  loading.querySelector('.error')!.textContent = message;
  status.textContent = 'Ошибка загрузки';
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (!response.ok) {
    let detail = response.statusText;
    try { const payload = await response.json(); detail = payload.detail || detail; } catch {}
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

function latestFrameAt(frames: PlayerFrame[], tick: number): PlayerFrame | null {
  if (!frames.length) return null;
  let low = 0, high = frames.length - 1, found = -1;
  while (low <= high) {
    const mid = (low + high) >>> 1;
    if (frames[mid].tick <= tick) { found = mid; low = mid + 1; }
    else high = mid - 1;
  }
  return frames[Math.max(0, found)];
}

function updateBroadcastHud(force = false) {
  if (!replay) return;
  const now = performance.now();
  if (!force && now - lastHudUpdate < 100) return;
  lastHudUpdate = now;
  const rounds = [...replay.rounds].sort((a, b) => a.startTick - b.startTick);
  const round = rounds.find(r => currentTick >= r.startTick && currentTick <= r.endTick) ||
    [...rounds].reverse().find(r => currentTick >= r.startTick) || rounds[0];
  if (!round) return;
  activeRound = round.roundNumber;
  if (roundSelect.value !== String(activeRound)) roundSelect.value = String(activeRound);
  const ctScore = rounds.filter(r => r.roundNumber <= activeRound && r.winnerTeam === 3).length;
  const tScore = rounds.filter(r => r.roundNumber <= activeRound && r.winnerTeam === 2).length;
  $('hud-ct-score').textContent = String(ctScore);
  $('hud-t-score').textContent = String(tScore);
  $('hud-round').textContent = 'ROUND ' + String(activeRound).padStart(2, '0');
  const freezeEnd = round.freezetimeEndTick || round.startTick;
  const elapsed = Math.max(0, (currentTick - freezeEnd) / tickRate);
  const remaining = Math.max(0, 115 - Math.floor(elapsed));
  $('hud-clock').textContent = currentTick < freezeEnd ? 'BUY' :
    String(Math.floor(remaining / 60)).padStart(2, '0') + ':' + String(remaining % 60).padStart(2, '0');

  const renderTeam = (team: number) => replay!.players
    .filter(p => p.team === team)
    .map(p => ({ player: p, frame: latestFrameAt(framesByPlayer.get(p.steamId) || [], currentTick) }))
    .filter(x => x.frame !== null && currentTick - x.frame.tick <= tickRate * 3)
    .sort((a, b) => Number(b.frame!.isAlive) - Number(a.frame!.isAlive) || a.player.name.localeCompare(b.player.name))
    .map(({ player, frame }) => {
      const f = frame!;
      const dead = !f.isAlive;
      const weapon = f.weapon ? f.weapon.replace(/^weapon_/, '').replace(/_/g, ' ') : '—';
      const utility = (f.utilities || []).map(x => x.replace(/^weapon_/, '').replace(/_/g, ' ')).join(' · ');
      return '<div class="hud-player ' + (dead ? 'dead' : '') + '"><span>' +
        player.name.replace(/[&<>"']/g, '') + '</span><strong>' +
        (dead ? '☠' : String(Math.max(0, f.health)) + ' HP') + '</strong><small>' +
        weapon + ' · ' + Math.max(0, f.armor) + ' armor · 

function setCamera(mode: 'free' | 'follow' | 'player') {
  if (!selectedPlayer && mode !== 'free') return;
  scene.setCamera(mode, mode === 'free' ? null : selectedPlayer);
  $('free').classList.toggle('active', mode === 'free');
  $('follow').classList.toggle('active', mode === 'follow');
  $('pov').classList.toggle('active', mode === 'player');
  canvas.focus();
}

function selectPlayer(id: bigint | null) {
  selectedPlayer = id;
  playerSelect.value = id === null ? '' : id.toString();
  if (id !== null) setCamera('follow'); else setCamera('free');
}

function setRound(roundNumber: number) {
  const round = replay?.rounds.find(r => r.roundNumber === roundNumber);
  if (!round) return;
  activeRound = roundNumber;
  setTick(round.startTick);
}

async function loadReplay(demoPath: string) {
  try {
    status.textContent = 'Подготовка демки…';
    loading.hidden = false;
    loading.textContent = 'Первый раз разбираю демку. Готовый разбор будет сохранён — следующие открытия быстрее.';
    const response = await fetch('/api/3d-viewer/parse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: demoPath })
    });
    if (!response.ok) {
      let detail = response.statusText;
      try { detail = (await response.json()).detail || detail; } catch {}
      throw new Error(detail);
    }
    const cacheHit = response.headers.get('X-VOD-Replay-Cache') === 'HIT';
    loading.textContent = cacheHit ? 'Загружаю сохранённый разбор…' : 'Разбор завершён. Загружаю данные игроков…';
    const bytes = new Uint8Array(await response.arrayBuffer());
    replay = fromBinary(ReplayDataSchema, bytes);
    if (!replay.header?.mapName || !replay.players.length || !replay.frames.length) {
      throw new Error('В демке не найдены полные данные игроков и карты.');
    }
    tickRate = replay.header.tickRate || 64;
    maxTick = replay.header.totalTicks || replay.rounds.at(-1)?.endTick || 1;
    tickInput.max = String(maxTick);
    framesByPlayer.clear();
    playerNames.clear();
    for (const player of replay.players) playerNames.set(player.steamId, player.name);
    for (const frame of replay.frames) {
      const list = framesByPlayer.get(frame.steamId);
      if (list) list.push(frame);
      else framesByPlayer.set(frame.steamId, [frame]);
    }
    for (const list of framesByPlayer.values()) list.sort((a, b) => a.tick - b.tick);
    scene.setReplay(replay);
    scene.setAnalysisMode(true);
    scene.setSightSettings(false, 650, 5, 0.5);
    scene.setPlayerEquipmentSettings(true, true, true);
    scene.setDroppedEquipmentSettings(true, true, true, true);

    roundSelect.innerHTML = replay.rounds.map(r =>
      '<option value="' + r.roundNumber + '">Раунд ' + r.roundNumber + '</option>'
    ).join('');
    playerSelect.innerHTML = '<option value="">Выбрать игрока</option>' + replay.players
      .filter(p => p.team === 2 || p.team === 3)
      .map(p => '<option value="' + p.steamId.toString() + '">' +
        (p.team === 3 ? 'CT · ' : 'T · ') + p.name.replace(/[&<>"']/g, '') + '</option>').join('');
    roundSelect.value = String(replay.rounds[0]?.roundNumber || 1);
    $('map-name').textContent = replay.header.mapName.toUpperCase();
    setTick(replay.rounds[0]?.startTick || 0);
    updateBroadcastHud(true);
    status.textContent = 'Демка разобрана · ' + replay.players.length + ' игроков. Загружаю карту…';

    let map: { url: string; map_name: string };
    try {
      map = await postJson('/api/3d-viewer/map', { map_name: replay.header.mapName });
    } catch (firstError) {
      const gamePath = window.prompt(
        'Не удалось автоматически найти CS2. Укажи папку установки "Counter-Strike Global Offensive":'
      );
      if (!gamePath) throw firstError;
      map = await postJson('/api/3d-viewer/map', { map_name: replay.header.mapName, game_path: gamePath });
    }
    status.textContent = 'Загружаю геометрию и текстуры ' + replay.header.mapName + '…';
    await scene.loadMap(map.url);
    loading.hidden = true;
    canvas.focus();
  } catch (error) {
    showError(error instanceof Error ? error.message : String(error));
  }
}

function animationFrame(now: number) {
  if (playing && replay) {
    if (lastFrame) {
      const delta = Math.min(0.1, (now - lastFrame) / 1000);
      const next = currentTick + delta * tickRate * speed;
      if (next >= maxTick) {
        setTick(maxTick);
        playing = false;
        $('play').textContent = '▶';
      } else {
        setTick(next);
      }
    }
    lastFrame = now;
  } else {
    lastFrame = 0;
  }
  requestAnimationFrame(animationFrame);
}

$('play').addEventListener('click', () => {
  playing = !playing;
  $('play').textContent = playing ? 'Ⅱ' : '▶';
  lastFrame = 0;
});
$('back').addEventListener('click', () => setTick(currentTick - tickRate));
$('forward').addEventListener('click', () => setTick(currentTick + tickRate));
$('speed').addEventListener('change', e => { speed = Number((e.target as HTMLSelectElement).value) || 1; });
tickInput.addEventListener('input', () => setTick(Number(tickInput.value)));
roundSelect.addEventListener('change', () => setRound(Number(roundSelect.value)));
playerSelect.addEventListener('change', () => {
  const value = playerSelect.value;
  selectPlayer(value ? BigInt(value) : null);
});
$('free').addEventListener('click', () => setCamera('free'));
$('follow').addEventListener('click', () => setCamera('follow'));
$('pov').addEventListener('click', () => setCamera('player'));
$('sight').addEventListener('change', e => {
  sightVisible = (e.target as HTMLInputElement).checked;
  scene.setSightSettings(sightVisible, 650, 5, 0.5);
});
scene.setPlayerSelectHandler(selectPlayer);
requestAnimationFrame(animationFrame);

const params = new URLSearchParams(window.location.search);
const demoPath = params.get('demo') || '';
if (demoPath) void loadReplay(demoPath);
else showError('Сначала открой демку в VOD Coach PRO, затем выбери «3D Replay».');
window.addEventListener('beforeunload', () => scene.dispose()); + Math.max(0, f.money) +
        (utility ? '<br>' + utility : '') + '</small></div>';
    }).join('') || '<span class="muted">Нет кадров игроков на этом тике</span>';
  $('hud-ct-list').innerHTML = renderTeam(3);
  $('hud-t-list').innerHTML = renderTeam(2);

  const names = playerNames;
  const killWindow = Math.floor(tickRate * 7);
  const feed = replay.kills.filter(k => k.tick <= currentTick && currentTick - k.tick <= killWindow).slice(-5).reverse();
  $('hud-killfeed').innerHTML = feed.map(k => {
    const killer = names.get(k.killerSteamId) || 'Игрок';
    const victim = names.get(k.victimSteamId) || 'Игрок';
    return '<div class="hud-kill">' + killer.replace(/[&<>"']/g, '') + ' <b>✕</b> ' +
      victim.replace(/[&<>"']/g, '') + ' <small>' +
      k.weapon.replace(/^weapon_/, '').replace(/_/g, ' ') + (k.isHeadshot ? ' · HS' : '') +
      '</small></div>';
  }).join('');
}

function setTick(value: number) {
  currentTick = Math.max(0, Math.min(maxTick, Math.floor(value)));
  scene.setTick(currentTick);
  tickInput.value = String(currentTick);
  const seconds = currentTick / tickRate;
  const mm = Math.floor(seconds / 60).toString().padStart(2, '0');
  const ss = Math.floor(seconds % 60).toString().padStart(2, '0');
  clockLabel.textContent = mm + ':' + ss;
  updateBroadcastHud();
}

function setCamera(mode: 'free' | 'follow' | 'player') {
  if (!selectedPlayer && mode !== 'free') return;
  scene.setCamera(mode, mode === 'free' ? null : selectedPlayer);
  $('free').classList.toggle('active', mode === 'free');
  $('follow').classList.toggle('active', mode === 'follow');
  $('pov').classList.toggle('active', mode === 'player');
  canvas.focus();
}

function selectPlayer(id: bigint | null) {
  selectedPlayer = id;
  playerSelect.value = id === null ? '' : id.toString();
  if (id !== null) setCamera('follow'); else setCamera('free');
}

function setRound(roundNumber: number) {
  const round = replay?.rounds.find(r => r.roundNumber === roundNumber);
  if (!round) return;
  activeRound = roundNumber;
  setTick(round.startTick);
}

async function loadReplay(demoPath: string) {
  try {
    status.textContent = 'Подготовка демки…';
    loading.hidden = false;
    loading.textContent = 'Первый раз разбираю демку. Готовый разбор будет сохранён — следующие открытия быстрее.';
    const response = await fetch('/api/3d-viewer/parse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: demoPath })
    });
    if (!response.ok) {
      let detail = response.statusText;
      try { detail = (await response.json()).detail || detail; } catch {}
      throw new Error(detail);
    }
    const cacheHit = response.headers.get('X-VOD-Replay-Cache') === 'HIT';
    loading.textContent = cacheHit ? 'Загружаю сохранённый разбор…' : 'Разбор завершён. Загружаю данные игроков…';
    const bytes = new Uint8Array(await response.arrayBuffer());
    replay = fromBinary(ReplayDataSchema, bytes);
    if (!replay.header?.mapName || !replay.players.length || !replay.frames.length) {
      throw new Error('В демке не найдены полные данные игроков и карты.');
    }
    tickRate = replay.header.tickRate || 64;
    maxTick = replay.header.totalTicks || replay.rounds.at(-1)?.endTick || 1;
    scene.setReplay(replay);
    scene.setAnalysisMode(true);
    scene.setSightSettings(false, 650, 5, 0.5);
    scene.setPlayerEquipmentSettings(true, true, true);
    scene.setDroppedEquipmentSettings(true, true, true, true);

    roundSelect.innerHTML = replay.rounds.map(r =>
      '<option value="' + r.roundNumber + '">Раунд ' + r.roundNumber + '</option>'
    ).join('');
    playerSelect.innerHTML = '<option value="">Выбрать игрока</option>' + replay.players
      .filter(p => p.team === 2 || p.team === 3)
      .map(p => '<option value="' + p.steamId.toString() + '">' +
        (p.team === 3 ? 'CT · ' : 'T · ') + p.name.replace(/[&<>"']/g, '') + '</option>').join('');
    roundSelect.value = String(replay.rounds[0]?.roundNumber || 1);
    $('map-name').textContent = replay.header.mapName.toUpperCase();
    setTick(replay.rounds[0]?.startTick || 0);
    status.textContent = 'Демка разобрана · ' + replay.players.length + ' игроков. Загружаю карту…';

    let map: { url: string; map_name: string };
    try {
      map = await postJson('/api/3d-viewer/map', { map_name: replay.header.mapName });
    } catch (firstError) {
      const gamePath = window.prompt(
        'Не удалось автоматически найти CS2. Укажи папку установки "Counter-Strike Global Offensive":'
      );
      if (!gamePath) throw firstError;
      map = await postJson('/api/3d-viewer/map', { map_name: replay.header.mapName, game_path: gamePath });
    }
    status.textContent = 'Загружаю геометрию и текстуры ' + replay.header.mapName + '…';
    await scene.loadMap(map.url);
    loading.hidden = true;
    canvas.focus();
  } catch (error) {
    showError(error instanceof Error ? error.message : String(error));
  }
}

function animationFrame(now: number) {
  if (playing && replay) {
    if (lastFrame) {
      const delta = Math.min(0.1, (now - lastFrame) / 1000);
      const next = currentTick + delta * tickRate * speed;
      if (next >= maxTick) {
        setTick(maxTick);
        playing = false;
        $('play').textContent = '▶';
      } else {
        setTick(next);
      }
    }
    lastFrame = now;
  } else {
    lastFrame = 0;
  }
  requestAnimationFrame(animationFrame);
}

$('play').addEventListener('click', () => {
  playing = !playing;
  $('play').textContent = playing ? 'Ⅱ' : '▶';
  lastFrame = 0;
});
$('back').addEventListener('click', () => setTick(currentTick - tickRate));
$('forward').addEventListener('click', () => setTick(currentTick + tickRate));
$('speed').addEventListener('change', e => { speed = Number((e.target as HTMLSelectElement).value) || 1; });
tickInput.addEventListener('input', () => setTick(Number(tickInput.value)));
roundSelect.addEventListener('change', () => setRound(Number(roundSelect.value)));
playerSelect.addEventListener('change', () => {
  const value = playerSelect.value;
  selectPlayer(value ? BigInt(value) : null);
});
$('free').addEventListener('click', () => setCamera('free'));
$('follow').addEventListener('click', () => setCamera('follow'));
$('pov').addEventListener('click', () => setCamera('player'));
$('sight').addEventListener('change', e => {
  sightVisible = (e.target as HTMLInputElement).checked;
  scene.setSightSettings(sightVisible, 650, 5, 0.5);
});
scene.setPlayerSelectHandler(selectPlayer);
requestAnimationFrame(animationFrame);

const params = new URLSearchParams(window.location.search);
const demoPath = params.get('demo') || '';
if (demoPath) void loadReplay(demoPath);
else showError('Сначала открой демку в VOD Coach PRO, затем выбери «3D Replay».');
window.addEventListener('beforeunload', () => scene.dispose());