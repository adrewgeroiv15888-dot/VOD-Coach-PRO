import { replayTarget } from './replay-command';
import { version as viewerVersion } from '../package.json';
import { heading, copyReport } from './measurement';
import {PlaybackSample} from './portable-check';
import {assetPanel,claimPreparation,failureCode} from './asset-plan';
import { AssetActions } from '$lib/replay/asset-actions';
import { replayEffects, resetSoundCursor, EffectCache, playbackCues, stepMix, startCueBatch, effectKey, type AudioCue } from '$lib/replay/effects';
import {playerLabel} from '$lib/replay/radar';
import './pov.css';
import { layout, paintPov, paintRadar, paintDeathRadar } from './pov';
import { updateMarkup, updateTeam } from '$lib/replay/hud';
import { voiceSession } from '$lib/replay/voice-session';
import { replayBody } from '$lib/replay/replay-body';
import { desktopBombClock, paintHudClock } from '$lib/replay/hud-clock';
import { ReplayClock } from '$lib/replay/clock';
import { deathDisplayFrames, localKillFeed, roundDeaths, deathTime, elapsedRoundTime, visibleDeath } from './death-timing';
import { hudFrameAt, radarFrameAt, indexFrames, latestFrameAt, rosterEvidence3D } from '$lib/replay';
import { roundEntryTick, seekSpan } from '$lib/replay/rounds';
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
window.addEventListener('pagehide', (event) => {
  setVisible(false);
  if (!event.persisted) {
    actions.reset();
    voice.reset();
    muteEffects();
    void audio?.close();
    scene.dispose();
  }
});

let replay: ReplayData | null = null;
let desktopClock = desktopBombClock(null,[],[],0);
let currentTick = 0;
let maxTick = 0;
let tickRate = 64;
let playing = false;
const playbackSample=new PlaybackSample();
let agentSource='не проверен';
let cancelledStart = false;
let clip: {start:number;end:number;event:number}|null=null;
function pausePlayback(){
 playing=false;scene.playback=false;scene.profile.record(0,false);playbackClock.reset();stopSounds();pauseVoice();$('play').textContent='▶';
}
const params = new URLSearchParams(window.location.search);
const session = window.parent!==window ? params.get('session') : null;
let foreground = !session, lastCommand = 0, bridgeReady = false;
let loadFailed = false;
function setVisible(visible: boolean){
  const active = visible && !document.hidden && !loadFailed;
  if(!visible)plan.requestStop();
  if(active)maybePrepare();
  scene.setRendering(active);
  if (!active) {
    scene.profile.interrupt('окно скрыто');
    voice.stop();
    cancelledStart = true;
    pausePlayback();
  }
}
window.addEventListener('message',e=>{
  if(e.origin!==location.origin || e.source!==window.parent)return;
  const d=e.data;
  if(!session || d?.session!==session)return;
  if(d.type==='replay-visible'){
    foreground=d.visible===true;
    setVisible(foreground);
    return;
  }
  if(d.type!=='replay-seek'||!bridgeReady||!foreground||d.matchId!==matchId||
     !Number.isSafeInteger(d.seq)||d.seq<=lastCommand||!replay)return;
  lastCommand=d.seq;
  let ok=false;
  try {
    const target=replayTarget(d.target,replay.rounds,framesByPlayer);
    desktopClock=desktopBombClock(d.clocks,replay.rounds,replay.bombs,replay.header?.tickRate??0);
    pausePlayback();
    clip=target?.clip??null;
    span=null;
    if(!target && d.owner && /^[1-9]\d{0,19}$/.test(d.owner) && framesByPlayer.has(BigInt(d.owner))){
      selectPlayer(BigInt(d.owner));
    }
    if(target){
      speed=target.rate;
      $<HTMLSelectElement>('speed').value=String(speed);
      audioCursor=target.tick;
      setTick(target.tick);
      selectPlayer(target.player);
      if(target.resume&&!document.hidden)$('play').click();
    }
    updateBroadcastHud(true);
    ok=true;
  } catch(error) {
    status.textContent=error instanceof Error?error.message:'Не удалось перейти к эпизоду';
  }
  window.parent.postMessage({type:'replay-ack',session,matchId,seq:lastCommand,ok,
    player:currentParticipant(),round:activeRound,tick:currentTick},location.origin);
});
document.addEventListener('visibilitychange',()=>setVisible(foreground));
window.addEventListener('pageshow',()=>setVisible(foreground));
let speed = 1;
const playbackClock = new ReplayClock();
let selectedPlayer: bigint | null = null;
let activeRound = 1;
let span: ReturnType<typeof seekSpan> | null = null;
const hudClock = $('hud-clock'), hudPhase = $('hud-phase');
let sortedRounds: ReplayData['rounds'] = [];
const orientation = new Map<number, boolean>();
function indexSides(data: ReplayData) {
  orientation.clear();
  const members = new Map<bigint, boolean>();
  for (const round of [...data.rounds].sort((a,b)=>a.startTick-b.startTick)) {
    const sides = new Map<bigint, boolean>();
    let votes = 0;
    for (const [id, frames] of framesByPlayer) {
      let frame = latestFrameAt(frames, round.freezetimeEndTick || round.startTick);
      if(!frame || frame.tick<round.startTick)frame=frames.find(f=>f.tick >= round.startTick && f.tick <= round.endTick)??null;
      if (!frame || frame.tick < round.startTick || ![2,3].includes(frame.team)) continue;
      const ct = frame.team === 3;
      sides.set(id,ct);
      if (members.has(id)) votes += members.get(id) === ct ? 1 : -1;
    }
    if (!sides.size || (members.size && !votes)) continue;
    const aCT = votes > 0;
    orientation.set(round.roundNumber,aCT);
    for (const [id,ct] of sides) if (!members.has(id)) members.set(id,ct === aCT);
  }
}
function currentSide(id:bigint|null) {
  return id === null ? undefined : latestFrameAt(framesByPlayer.get(id)||[],currentTick)?.team;
}
function roundTime(ticks:number) {
  const s = Math.floor(Math.max(0,ticks)/Math.max(tickRate,1));
  return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');
}
let sightVisible = false;
let activeDemoPath = '';
let lastHudUpdate = 0;
let lastFeed:Readonly<ReplayData['kills']> = [];
let framesByPlayer = new Map<bigint, PlayerFrame[]>();
let displayFrames = framesByPlayer;
const playerNames = new Map<bigint, string>();

function escapeHtml(value: unknown): string {
  const entities: Record<string, string> = {
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  };
  return String(value ?? '').replace(/[&<>"']/g, ch => entities[ch] ?? ch);
}

function showError(message: string) {
  loadFailed=true;setVisible(false);
  canvas.style.visibility = "hidden";
  loading.hidden = false;
  loading.innerHTML = '<div class="error"></div>';
  loading.querySelector('.error')!.textContent = message;
  const retry=document.createElement('button');
  retry.textContent='Повторить загрузку';
  retry.onclick=()=>location.reload();
  loading.querySelector('.error')!.append(document.createElement('br'),retry);
  status.textContent = 'Ошибка загрузки';
}

class MissingGamePath extends Error {}

async function postJson<T>(url: string, body: unknown, lifetime?: AbortSignal): Promise<T> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.any([AbortSignal.timeout(600_000), ...(lifetime ? [lifetime] : [])]),
    body: JSON.stringify(body)
  });
  if (!response.ok) {
    let detail = response.statusText;
    try { const payload = await response.json(); detail = payload.detail || detail; } catch {}
    if (response.headers.get('X-Map-Error') === 'game-path') throw new MissingGamePath(detail);
    if (response.status >= 500) throw Object.assign(new Error('Ошибка сервера ' + response.status + ': ' + detail),{status:response.status});
    throw Object.assign(new Error(detail),{status:response.status,limited:response.headers.has('X-Asset-Limit')});
  }
  return response.json() as Promise<T>;
}

type Kill = ReplayData['kills'][number];
let deaths: ReturnType<typeof roundDeaths> = new Map();
let confirmedKills: Kill[] = [];
let shownDeath: Kill | null = null;
const notice = $<HTMLButtonElement>('death-notice');

function canVisit(k: Kill) {
  return !clip || (k.tick >= clip.start && k.tick <= clip.end);
}

function visitDeath(k?: Kill | null) {
  const round = scene.hudAt(currentTick).round;
  if (!k || !round || !canVisit(k) || k.tick > currentTick ||
      deaths.get(round.startTick)?.get(k.victimSteamId) !== k) return;
  pausePlayback();
  setTick(k.tick);
  selectPlayer(k.victimSteamId);
}
notice.addEventListener('click', () => visitDeath(shownDeath));
$('hud-killfeed').addEventListener('click', e => {
  const button = (e.target as Element).closest<HTMLButtonElement>('button[data-event]');
  if (button) visitDeath(lastFeed[Number(button.dataset.event)]);
});

function selectedDeath(round: ReplayData['rounds'][number], force:boolean) {
  const event = selectedPlayer ? deaths.get(round.startTick)?.get(selectedPlayer) : null;
  const frame = event ? hudFrameAt(displayFrames.get(event.victimSteamId) ?? [],currentTick,
    round.startTick,round.endTick,tickRate) : null;
  const k = visibleDeath(event,currentTick,round,frame);
  const changed = k !== shownDeath;
  if (!changed && !force) return false;
  shownDeath = k;
  notice.hidden = !k;
  if (!k) return changed;
  const name = playerNames.get(k.victimSteamId) || 'Игрок';
  const killer = playerNames.get(k.killerSteamId);
  const time = deathTime(k, round, replay!.header?.tickRate ?? 0);
  $('death-title').textContent = name + ' · Погиб';
  $('death-clock').textContent = 'Раунд ' + round.roundNumber + (time === '—' ? '' : ' · ' + time + ' от конца закупки');
  $('death-source').textContent = [killer && k.killerSteamId !== k.victimSteamId ? 'Убил ' + killer : '',
    k.weapon.replace(/^weapon_/, '')].filter(Boolean).join(' · ');
  notice.disabled = !canVisit(k);
  paintDeathRadar(replay!.header?.mapName ?? '',k,()=>updateBroadcastHud(true));
  $('death-action').textContent = (notice.disabled ? 'За пределами эпизода' : '↶ К моменту гибели') +
    ($<HTMLCanvasElement>('death-radar').hidden ? ' · Без отметки на карте' : '');
  return changed;
}

function momentLabel(round: ReturnType<typeof scene.hudAt>['round']) {
  if (!round) return 'Время раунда неизвестно';
  const time = elapsedRoundTime(currentTick,round,replay?.header?.tickRate ?? 0);
  return 'Раунд ' + round.roundNumber + ' · ' +
    (time === '—' ? 'время неизвестно' : time + ' от конца закупки');
}

function updateBroadcastHud(force = false) {
  if (!replay) return;
  const rounds = sortedRounds;
  const {round,clock} = scene.hudAt(currentTick);
  const label = momentLabel(round);
  if (tickInput.getAttribute('aria-valuetext') !== label) tickInput.setAttribute('aria-valuetext',label);
  paintHudClock(hudClock,hudPhase,desktopClock(clock,round,currentTick));
  if (!round) { $('pov-game').hidden=true; updateMarkup($('hud-killfeed'),''); lastFeed=[]; shownDeath=null; notice.hidden=true; $('hud-round').textContent = 'ROUND —'; return; }

  const now = performance.now();
  const changed = selectedDeath(round,force);
  const feed = localKillFeed(currentTick > round.endTick ? [] : confirmedKills,
    round.startTick, currentTick, tickRate, lastFeed);
  if (!force && !changed && feed === lastFeed && activeRound === round.roundNumber && currentTick <= Number(tickInput.max)
      && now - lastHudUpdate < 80) {
    if(selectedPlayer && $('pov').classList.contains('active') && !$('pov-game').hidden){
      const sample=(id:bigint)=>radarFrameAt(displayFrames.get(id)??[],currentTick,round.startTick,round.endTick,tickRate);
      const focus=sample(selectedPlayer);
      if(focus?.isAlive)paintRadar(replay.header?.mapName??'',focus,replay.players.map(p=>sample(p.steamId)),
        playerNames.get(selectedPlayer),()=>updateBroadcastHud(true));
      else $('pov-game').hidden=true;
    }
    return;
  }
  lastFeed = feed;
  lastHudUpdate = now;
  activeRound = round.roundNumber;
  if (roundSelect.value !== String(activeRound)) roundSelect.value = String(activeRound);
  span = clip ?? seekSpan(span,round,currentTick);
  tickInput.min=String(span.start);
  tickInput.max=String(span.end);
  tickInput.value=String(Math.floor(currentTick));
  $('round-time').textContent=(clip?'Эпизод · событие '+roundTime(clip.event-clip.start)+' · ':'')+roundTime(currentTick-Number(tickInput.min))+' / '+roundTime(Number(tickInput.max)-Number(tickInput.min));
  const hudFrames = new Map(replay.players.map(player => [
    player.steamId, radarFrameAt(displayFrames.get(player.steamId) ?? [], currentTick, round.startTick, round.endTick, tickRate)
  ]));
  for(const opt of Array.from(playerSelect.options)){
    if(!opt.value)continue;
    const id=BigInt(opt.value);
    const label=playerLabel(playerNames.get(id),hudFrames.get(id));
    if(opt.text!==label)opt.text=label;
  }
  const teamAIsCTAtRound=(n:number)=>orientation.get(n);
  let complete=orientation.has(activeRound);
  let firstTeamScore = 0, secondTeamScore = 0;
  for (const item of rounds.filter(r => r.roundNumber < activeRound || (r.roundNumber === activeRound && currentTick >= r.endTick))) {
    const teamAIsCT = teamAIsCTAtRound(item.roundNumber);
    if (teamAIsCT===undefined || ![2,3].includes(item.winnerTeam)){complete=false;continue}
    if ((teamAIsCT && item.winnerTeam === 3) || (!teamAIsCT && item.winnerTeam === 2)) firstTeamScore++;
    else if ((teamAIsCT && item.winnerTeam === 2) || (!teamAIsCT && item.winnerTeam === 3)) secondTeamScore++;
  }
  const activeTeamAIsCT = teamAIsCTAtRound(activeRound);
  const ctScore = activeTeamAIsCT ? firstTeamScore : secondTeamScore;
  const tScore = activeTeamAIsCT ? secondTeamScore : firstTeamScore;
  $('hud-ct-score').textContent = complete?String(ctScore):'—';
  $('hud-t-score').textContent = complete?String(tScore):'—';
  $('hud-round').textContent = 'ROUND ' + String(activeRound).padStart(2, '0');

  const iconFiles: Record<string, string> = {
    ak47: 'ak47.svg', awp: 'awp.svg', m4a1: 'm4a1.svg', m4a1s: 'm4a1_silencer.svg',
    m4a1_silencer: 'm4a1_silencer.svg', m4a4: 'm4a1.svg', deagle: 'deagle.svg',
    glock: 'glock.svg', glock18: 'glock.svg', usp: 'usp_silencer.svg', usps: 'usp_silencer.svg', usp_silencer: 'usp_silencer.svg',
    p2000: 'p2000.svg', hkp2000: 'p2000.svg', p250: 'p250.svg', ssg08: 'ssg08.svg',
    famas: 'famas.svg', galilar: 'galilar.svg', aug: 'aug.svg', sg556: 'sg556.svg',
    mp9: 'mp9.svg', mac10: 'mac10.svg', ump45: 'ump45.svg', mp7: 'mp7.svg',
    mp5sd: 'mp5sd.svg', p90: 'p90.svg', bizon: 'bizon.svg', nova: 'nova.svg',
    xm1014: 'xm1014.svg', mag7: 'mag7.svg', negev: 'negev.svg', m249: 'm249.svg',
    fiveseven: 'fiveseven.svg', tec9: 'tec9.svg', cz75a: 'cz75a.svg',
    elite: 'elite.svg', revolver: 'revolver.svg', scar20: 'scar20.svg', g3sg1: 'g3sg1.svg',
    hegrenade: 'hegrenade.svg', flashbang: 'flashbang.svg', smokegrenade: 'smokegrenade.svg',
    molotov: 'inferno.svg', incgrenade: 'inferno.svg', incendiarygrenade: 'inferno.svg',
    decoy: 'decoy.svg', decoygrenade: 'decoy.svg', kevlar: 'armor.svg',
    kevlarvest: 'armor.svg', kevlarhelmet: 'armor_helmet.svg', armor: 'armor.svg',
    helmet: 'armor_helmet.svg', vest: 'armor.svg', defuser: 'defuser.svg',
    defusekit: 'defuser.svg', c4: 'c4.svg', knife: 'knife.svg', taser: 'taser.svg',
  };
  const cleanItem = (item: string) => {
    const key = item.toLowerCase().replace(/^weapon_/, '').replace(/[^a-z0-9]/g, '');
    return key;
  };
  const itemIcon = (item: string, label: string) => {
    const key = cleanItem(item);
    const file = iconFiles[key] || Object.entries(iconFiles).find(([name]) => name.replace(/[^a-z0-9]/g, '') === key)?.[1];
    return file ? '<img class="hud-icon" src="/3d-viewer/equipment-icons/' + file +
      '" alt="' + escapeHtml(label) + '" title="' + escapeHtml(label) + '">' :
      '<span class="hud-item-fallback">' + escapeHtml(label.slice(0, 3).toUpperCase()) + '</span>';
  };
  paintPov(replay.header?.mapName ?? '', selectedPlayer ? hudFrames.get(selectedPlayer) : null,
    hudFrames.values(), playerNames.get(selectedPlayer ?? 0n), itemIcon, () => updateBroadcastHud(true));
  const renderTeam = (team: number) => replay!.players
    .map(p => ({ player: p, frame: hudFrames.get(p.steamId) ?? null }))
    .filter(x => x.frame !== null && x.frame.team === team)
    .sort((a,b)=>a.player.steamId.toString().localeCompare(b.player.steamId.toString()))
    .map(({ player, frame }) => {
      const f = frame!;
      const dead = !f.isAlive;
      const weapon = f.weapon ? f.weapon.replace(/^weapon_/, '').replace(/_/g, ' ') : '';
      const inventory = f.utilities || [];
      const hasHelmet = inventory.some(x => /helmet|kevlar \+ helmet|assaultsuit/i.test(x));
      const armorKnown = Number.isFinite(f.armor) && f.armor >= 0;
      const armorIcon = hasHelmet ? 'armor_helmet.svg' : 'armor.svg';
      // PlayerFrame.Utilities also contains carried guns. Only grenades and
      // tactical equipment belong in the compact utility row.
      const utilityItems = inventory.filter(x => /zeus|flashbang|smoke|hegrenade|he grenade|molotov|incendiary|decoy|defuse.?kit/i.test(x));
      const utilityIcons = utilityItems.slice(0, 5).map(x => itemIcon(x, x.replace(/^weapon_/, '').replace(/_/g, ' '))).join('') +
        (f.hasBomb ? itemIcon('c4', 'C4') : '') +
        (f.hasDefuseKit ? itemIcon('defuser', 'Defuse kit') : '');
      const content =
        '<i class="life" style="--hp:'+ (dead ? 0 : Math.min(100, Math.max(0, f.health || 0))) +'%"></i>' +
        '<div class="hud-player-main"><span class="hud-player-name">' + escapeHtml(player.name) + '</span>' +
        '<span class="hud-vitals">' + (dead ? '<b class="dead-mark">ELIM</b>' :
        '<b class="hp-pill">' + Math.max(0, f.health) + '<small>HP</small></b>' +
        (armorKnown && f.armor > 0 ? '<b class="armor-pill"><img class="hud-icon" src="/3d-viewer/equipment-icons/' + armorIcon + '" alt="Armor">' + f.armor + '</b>' : '')) +
        '</span></div>' +
        '<div class="hud-player-gear">' + (weapon ? itemIcon(f.weapon || weapon, weapon) : '') +
        '<span class="hud-money">$' + Math.max(0, f.money).toLocaleString('en-US') + '</span>' +
        '<span class="hud-utility-icons">' + utilityIcons + '</span></div>';
      return {id: String(player.steamId), selected: player.steamId === selectedPlayer, dead, content};
    });

  updateTeam($('hud-ct-list'), renderTeam(3));
  updateTeam($('hud-t-list'), renderTeam(2));

  updateMarkup($('hud-killfeed'), feed.map((k,i) => {
    const killer = playerNames.get(k.killerSteamId) || '—';
    const victim = playerNames.get(k.victimSteamId) || 'Игрок';
    const weapon = (k.weapon || '').replace(/^weapon_/, '').replace(/_/g, ' ');
    const selected = k.victimSteamId === selectedPlayer;
    const time = deathTime(k,round,replay!.header?.tickRate ?? 0);
    return '<button class="hud-kill' + (selected ? ' selected' : '') + '" data-event="' + i + '"' +
      (canVisit(k) ? '' : ' disabled') + ' title="Время от конца закупки · Перейти к гибели игрока">' +
      '<time>' + time + '</time><span>' + escapeHtml(killer) + '</span>' +
      itemIcon(k.weapon || '', weapon) + '<span>→ ' + escapeHtml(victim) + '</span>' +
      (k.throughSmoke ? '<b class="hs-mark" title="DEM отмечает выстрел через дым. Форма дыма приблизительная. Видимость неизвестна, даже если облака на экране нет.">Дым</b>' : '') +
      (k.isHeadshot ? '<b class="hs-mark">HS</b>' : '') + '</button>';
  }).join(''));
}

function volumeControl(label:string, title:string, initial:number) {
  const container=document.createElement('label'), input=document.createElement('input');
  container.className='volume';
  input.type='range'; input.min='0'; input.max='100'; input.value=String(initial);
  input.title=title;input.setAttribute('aria-label',title);
  const value=document.createElement('span');
  const update=()=>{
    value.textContent=input.value+'%';
    input.setAttribute('aria-valuetext',value.textContent);
  };
  input.addEventListener('input',update);
  update();
  container.append(label,input,value);
  $('play').parentElement!.appendChild(container);
  return input;
}
// Sound stays off until explicitly enabled for this replay.
let audio: AudioContext | null = null;
let effectsOutput: GainNode | null = null;
let audioEnabled = false;
let wavRead='—', startedEffects=0;
let audioCursor = 0;
let audioCues: AudioCue[] = [];
const activeSounds = new Set<AudioScheduledSourceNode>();
const soundButton = document.createElement('button');
soundButton.type = 'button';
soundButton.textContent = 'Звук: выкл';
const cachedEffects = new EffectCache();
const samples=new Map<string,AudioBuffer>();
const files=document.createElement('input');
files.type='file';files.accept='.wav';files.multiple=true;files.hidden=true;
const loadSounds=document.createElement('button');
loadSounds.textContent='Выбрать WAV';
loadSounds.title=soundButton.title='Включите звук для загрузки кэша CS2. Свои WAV можно выбрать по ключу, например glock, usps, step, ak47, awp. Без файла событие беззвучно.';
loadSounds.onclick=()=>files.click();
soundButton.disabled=true;
$('play').parentElement!.append(loadSounds,files);
files.onchange=async()=>{
  audio??=new AudioContext();
  const lifetime = actions.signal;
  const source = replay;
  const failed:string[]=[];
  for(const f of Array.from(files.files||[]).slice(0,32)){
    if(f.size>4*1024*1024){failed.push(f.name);continue}
    try{
      const key=effectKey(f.name.replace(/\.wav$/i,''));
      const buffer=await audio.decodeAudioData(await f.arrayBuffer());
      if(lifetime.aborted || source!==replay)return;
      if(buffer.duration>6 || buffer.numberOfChannels>2 || (!samples.has(key)&&samples.size>=32))throw Error();
      samples.set(key,buffer);
    }
    catch{failed.push(f.name)}
  }
  if (lifetime.aborted) return;
  soundButton.textContent='Звук: '+(audioEnabled?'вкл':'выкл');
  showAssets();
  status.textContent='Локальных WAV: '+samples.size+'. '+loadSounds.title+(failed.length?' Не прочитаны: '+failed.join(', '):'');
};
$('play').parentElement!.appendChild(soundButton);
const effectsVolume=volumeControl('Эффекты','Громкость игровых эффектов',100);
function updateEffectsVolume(){
  if(effectsOutput)effectsOutput.gain.setValueAtTime(Number(effectsVolume.value)/100,effectsOutput.context.currentTime);
}
effectsVolume.addEventListener('input',updateEffectsVolume);
const activeSteps = new Set<AudioScheduledSourceNode>();
function stopSteps() {
  for (const source of activeSteps) {
    try { source.stop(); } catch {}
    activeSounds.delete(source);
  }
  activeSteps.clear();
}
function stopSounds() {
  activeSteps.clear();
  for (const source of activeSounds) { try { source.stop(); } catch {} }
  activeSounds.clear();
}
function muteEffects() {
  audioEnabled = false;
  wavRead='—';startedEffects=0;
  cachedEffects.clear();
  stopSounds();
  soundButton.textContent = 'Звук: выкл';
  soundButton.title = loadSounds.title;
}
// The plan may discover a revision change before the next WAV request.
let effectRevision:string|null=null;
function effectInventory(identity:string|null) {
  if (!identity || (effectRevision && effectRevision!==identity)) {
    if (cachedEffects.samples.size) stopSounds();
    cachedEffects.clear();
    if (audioEnabled) {
      wavRead='ревизия не подтверждена';
      showAssets();
    }
  }
  effectRevision=identity;
}
function restoreEffects(first?:string, published?:string) {
  assetChoices();
  const keys = Array.from(effectChoice.options, o=>o.value);
  keys.unshift(...['glock','usps','usp','step'].filter(key=>keys.includes(key)));
  if (first && keys.includes(first)) keys.unshift(first);
  const body = assetBody();
  return cachedEffects.load(keys.filter(k=>!samples.has(k)), async (keys,signal)=>{
    wavRead='загрузка';
    showAssets();
    const response = await fetch('/api/3d-viewer/effects/cache',{
      method:'POST', cache:'no-store', redirect:'error', mode:'same-origin',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({...body,keys}),
      signal:AbortSignal.any([signal,AbortSignal.timeout(15000)])});
    if (!response.ok) {
      if(!signal.aborted) {
        if ([400,404,409,422].includes(response.status)) {
          effectInventory(null);
          soundButton.title=status.textContent='Кэш WAV недоступен. Проверьте путь и версию CS2.';
        }
        wavRead='HTTP '+response.status;
      }
      throw Error();
    }
    return response.json();
  }, data=>audio!.decodeAudioData(data), message=>{
    if(wavRead==='загрузка')wavRead=message.startsWith('Кэш WAV:')?'ответ получен':'ошибка';
    soundButton.title = message+' · Новые эффекты доступны через подготовку CS2.';
    status.textContent = soundButton.title;
    showAssets();
  },actions.signal,body.map_key,published);
}
soundButton.addEventListener('click', async () => {
  if (audioEnabled) { muteEffects(); showAssets(); return; }
  soundButton.disabled = true;
  const lifetime = actions.signal;
  const source = replay;
  try {
    audio ??= new AudioContext();
    await audio.resume();
    if (lifetime.aborted || !source || source!==replay) return;
    if(!effectsOutput){
      effectsOutput=audio.createGain();
      updateEffectsVolume();
      effectsOutput.connect(audio.destination);
    }
    audioEnabled = true; audioCursor = currentTick;
    soundButton.textContent = 'Звук: вкл';
    void restoreEffects();
  } catch { if (lifetime.aborted) return; muteEffects(); soundButton.textContent = 'Звук недоступен'; }
  finally { if (!lifetime.aborted) soundButton.disabled = false; }
});
function cue(event: AudioCue): boolean {
  if (!audio || !effectsOutput || !audioEnabled || audio.state !== 'running') return false;
  const {tick: eventTick, kind, x, y, effect} = event;
  const ctx = audio, now = ctx.currentTime;
  const weapon = kind === 'shot' ? observedWeapon(event) : '';
  if (kind === 'shot' && !weapon) return false;
  const key = kind === 'shot' ? effectKey(weapon) : effect || kind;
  const buffer=samples.get(key) ?? cachedEffects.samples.get(key);
  if (!buffer) return false;
  let mix;
  if (kind === 'step' && selectedPlayer !== null) {
    const {round} = scene.hudAt(eventTick);
    if (!round) return false;
    const listener = radarFrameAt(displayFrames.get(selectedPlayer) ?? [], eventTick,
      round.startTick, round.endTick, tickRate);
    const death = deaths.get(round.startTick)?.get(selectedPlayer);
    mix = stepMix(event, selectedPlayer, listener, round, tickRate, death?.tick);
    if (!mix) return false;
  }
  const source=ctx.createBufferSource(),gain=ctx.createGain();
  source.buffer=buffer;
  gain.gain.value = kind === 'shot' ? 0.22 : 0.08;
  const pan = ctx.createStereoPanner();
  let attenuation = 1;
  const listener = kind === 'step' || selectedPlayer === null
    ? null : latestFrameAt(framesByPlayer.get(selectedPlayer) ?? [], eventTick);
  if (mix) {
    pan.pan.value = mix.pan;
    attenuation = mix.attenuation;
  } else if (listener && eventTick-listener.tick <= tickRate/4 && listener.isAlive && x !== undefined && y !== undefined) {
    const dx = x - listener.x, dy = y - listener.y, distance = Math.hypot(dx, dy);
    const yaw = listener.yaw * Math.PI / 180;
    pan.pan.value = Math.max(-1, Math.min(1, (dx * Math.sin(yaw) - dy * Math.cos(yaw)) / Math.max(100, distance)));
    attenuation = 1 / (1 + distance / 900);
  }
  gain.gain.value *= attenuation;
  source.connect(gain); gain.connect(pan); pan.connect(effectsOutput);
  activeSounds.add(source);
  if (kind === 'step') activeSteps.add(source);
  source.onended = () => { activeSteps.delete(source); activeSounds.delete(source); source.disconnect(); gain.disconnect(); pan.disconnect(); };
  source.start(now);
  startedEffects++;
  return true;
}
function advanceAudio(tick: number) {
  if (!replay || !audioEnabled) { audioCursor = tick; return; }
  if (tick < audioCursor || tick - audioCursor > tickRate * 0.5) {
    stopSounds(); audioCursor = tick; return;
  }
  const start = scene.hudAt(tick).round?.startTick;
  if (start !== undefined && audioCursor < start) stopSteps();
  startCueBatch(audioCues, audioCursor, tick, event =>
    event.kind === 'step' && start !== undefined && event.tick < start ? false : cue(event));
  audioCursor = tick;
}

// Voice tracks use demo-relative timestamps from the local extractor.
const voiceButton = document.createElement('button');
voiceButton.type = 'button';
voiceButton.textContent = 'Загрузить голоса';
$('play').parentElement!.appendChild(voiceButton);
const voiceMode = document.createElement('select');
voiceMode.title = 'Кого слушать';
voiceMode.innerHTML = '<option value="all">Все голоса</option><option value="selected">Выбранный игрок</option><option value="team">Команда игрока</option>';
$('play').parentElement!.appendChild(voiceMode);
const voiceVolume=volumeControl('Голоса','Громкость голосов',75);
const voice = voiceSession(voiceButton, () => {
  const team=currentSide(selectedPlayer);
  return {
    seconds:currentTick/Math.max(1,tickRate), playing, speed, volume:Number(voiceVolume.value)/100,
    allowed:id=>voiceMode.value==='all' || (voiceMode.value==='selected' && id===selectedPlayer) ||
      (voiceMode.value==='team' && (team===2 || team===3) && currentSide(id)===team),
  };
});
const pauseVoice=voice.pause, syncVoice=voice.sync;
voiceMode.addEventListener('change',()=>syncVoice(true));
voiceVolume.addEventListener('input',()=>syncVoice());
window.addEventListener('popstate',voice.reset);

function setTick(value: number, fromClock = false) {
  if (scene.comparing && fromClock && scene.hudAt(value).round?.startTick!==comparisonRound)
    scene.stopComparison('раунд завершён');
  if (!fromClock) playbackSample.reset();
  if (!fromClock) scene.profile.interrupt('переход');
  else if (scene.profile.measuring && (value >= measurementEnd ||
    scene.hudAt(value).round?.startTick !== measurementRound)) scene.profile.interrupt('раунд завершён');
  if (!fromClock && playing) playbackClock.reset(performance.now());
  if(clip)value=Math.max(clip.start,Math.min(clip.end,value));
  const target = Math.max(0, Math.min(maxTick, value));
  if (resetSoundCursor(fromClock,playing,currentTick,target,tickRate)) { stopSounds(); audioCursor = target; }
  currentTick = target;
  syncVoice(!playing);
  scene.setTick(currentTick);
  tickInput.value = String(Math.floor(currentTick));
  const seconds = currentTick / Math.max(1, tickRate);
  const mins = Math.floor(seconds / 60);
  const secs = Math.floor(seconds % 60);
  clockLabel.textContent = String(mins).padStart(2, '0') + ':' + String(secs).padStart(2, '0');
  updateBroadcastHud(!playing || !fromClock);
}

function setCamera(mode: 'free' | 'follow' | 'player') {
  if (!selectedPlayer && mode !== 'free') return;
  scene.teamTags=$<HTMLSelectElement>('pov-layout').value==='game';
  scene.setCamera(mode, mode === 'free' ? null : selectedPlayer);
  $('free').classList.toggle('active', mode === 'free');
  $('follow').classList.toggle('active', mode === 'follow');
  $('pov').classList.toggle('active', mode === 'player');
  layout(mode === 'player');
  updateBroadcastHud(true);
  canvas.focus();
}

$('pov-layout').addEventListener('change',()=>setCamera('player'));

for(const panel of [$('hud-ct-list'),$('hud-t-list')]){
  function pick(e:Event){
    const id=(e.target as Element).closest<HTMLElement>('[data-steamid]')?.dataset.steamid;
    if(id)selectPlayer(BigInt(id));
  }
  panel.addEventListener('pointerdown',pick);
  panel.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' ')pick(e)});
}
function currentParticipant(){
  if(selectedPlayer===null || !framesByPlayer.has(selectedPlayer) ||
    replay?.players.filter(p=>p.steamId===selectedPlayer).length!==1)return null;
  return String(selectedPlayer);
}
function selectPlayer(id: bigint | null) {
  scene.profile.interrupt('игрок');
  if (id !== selectedPlayer) stopSteps();
  selectedPlayer = id; updateBroadcastHud(true);syncVoice(true);
  if(session && bridgeReady && foreground){
    window.parent.postMessage({type:'replay-player',session,matchId,seq:lastCommand,
      player:currentParticipant()},location.origin);
  }
  playerSelect.value = id === null ? '' : id.toString();
  if (id !== null) setCamera($('pov').classList.contains('active') ? 'player' : 'follow'); else setCamera('free');
}

function setRound(roundNumber: number) {
  scene.stopComparison('смена раунда');
  const round = replay?.rounds.find(r => r.roundNumber === roundNumber);
  if (!round) return;
  clip=null;span=null;activeRound = roundNumber;
  stopSounds(); audioCursor = roundEntryTick(round, framesByPlayer.values(), tickRate);
  setTick(audioCursor); syncVoice(true);
}

async function loadReplay(demoPath: string, matchId = '') {
  resetMeasurement();
  voice.reset();
  const lifetime = actions.reset();
  pendingPreparation=null;
  bridgeReady=false;
  scene.resetHudTimeline();
  desktopClock=desktopBombClock(null,[],[],0);
  clip=null; span=null;
  paintHudClock(hudClock,hudPhase,scene.hudAt(0).clock);
  $('hud-round').textContent = 'ROUND —';
  plan.reset();
  prepareBar.hidden=true;
  prepareError='';
  agentSource='не проверен';
  $('asset-hint').textContent='';
  playbackSample.reset();
  supportData.hidden=true;
  supportData.value=supportNote.textContent='';
  controls.disabled = true;
  assetInfo.textContent = assetStatus = mapStatus = $('asset-live').textContent = '';
  planCheck=undefined;
  assetPath = undefined;
  assetMapKey = undefined;
  effectRevision = null;
  indexedReplay = null;
  effectChoice.replaceChildren();
  showEffectSource();
  $<HTMLButtonElement>('share-copy').disabled=true;
  $('share-note').textContent='Локальный файл .zqr без имён, SteamID, карты и голосов. Движения и счёт могут раскрыть матч. Передавайте только с разрешения.';
  scene.viewModel.resetReplay();
  muteEffects(); samples.clear(); files.value = ""; soundButton.disabled = true;
  // Switching during export would strip PBR texture slots in the analysis loader.
  renderModeButton.disabled = true;
  activeDemoPath = demoPath;
  try {
    canvas.style.visibility = "visible";
    status.textContent = 'Подготовка демки…';
    loading.hidden = false;
    loading.textContent = 'Первый раз разбираю демку. Готовый разбор будет сохранён — следующие открытия быстрее.';
    const parseStartedAt = Date.now();
    const parseController = new AbortController();
    const parseTimeout = window.setTimeout(() => parseController.abort(), 930_000);
    const parseStatusTimer = window.setInterval(() => {
      if (lifetime.aborted) return;
      const elapsed = Math.floor((Date.now() - parseStartedAt) / 1000);
      const minutes = Math.floor(elapsed / 60);
      const seconds = String(elapsed % 60).padStart(2, '0');
      loading.textContent = 'Разбираю демку локально… ' + minutes + ':' + seconds +
        '. Большие матчи могут обрабатываться несколько минут; не закрывай окно.';
      status.textContent = 'Парсинг 3D Replay · ' + minutes + ':' + seconds;
    }, 1000);
    let response: Response;
    try {
      response = await fetch('/api/3d-viewer/parse', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(matchId ? { match_id: matchId, ...(demoPath ? { path: demoPath } : {}) } : { path: demoPath }),
        signal: AbortSignal.any([lifetime,parseController.signal]),
      });
    } catch (error) {
      if (parseController.signal.aborted) {
        throw new Error('Разбор 3D Replay превысил 15 минут. Проверь файл демки и свободную память, затем попробуй ещё раз.');
      }
      throw error;
    } finally {
      window.clearTimeout(parseTimeout);
      window.clearInterval(parseStatusTimer);
    }
    if (lifetime.aborted) {
      void response.body?.cancel().catch(() => {});
      return;
    }
    const cacheHit = response.headers.get('X-VOD-Replay-Cache') === 'HIT';
    const version = response.headers.get('X-VOD-Replay-Version');
    const stale = response.headers.get('X-VOD-Replay-Stale') === 'true';
    pbVersion = version;
    const cacheInfo = stale ? 'Устаревший кэш ' + version + ' · часть данных может отсутствовать' :
      version ? (cacheHit ? 'Кэш ' : 'Новый разбор ') + version : '';
    loading.textContent = cacheHit ? 'Загружаю сохранённый разбор…' :
      'Разбор завершён. Загружаю данные игроков…';
    status.textContent = 'Получение 3D Replay…';
    const bytes = await replayBody(response, lifetime);
    if (lifetime.aborted) return;

    try {
      replay = fromBinary(ReplayDataSchema, bytes);
    } catch {
      throw new Error('Не удалось прочитать данные 3D Replay. Повторите загрузку или откройте 2D Replay.');
    }
    if (!replay.header?.mapName || !replay.players.length || !replay.frames.length) {
      throw new Error('В демке не найдены полные данные игроков и карты.');
    }
    const confirmedMatch=response.headers.get('X-VOD-Match-ID');
    const resolvedMatchId = confirmedMatch || matchId;
    if(matchId && resolvedMatchId!==matchId)throw Error('Загружен другой матч');
    if (resolvedMatchId) {
      const url = new URL(window.location.href);
      url.searchParams.set('match_id', resolvedMatchId);
      if (demoPath) url.searchParams.set('demo', demoPath);
      window.history.replaceState({}, '', url.toString());
    }
    tickRate = replay.header.tickRate || 64;
    maxTick = Math.max(replay.header.totalTicks || 0, replay.rounds.at(-1)?.endTick || 0, 1);
    tickInput.max = String(maxTick);
    framesByPlayer = indexFrames(replay);
    playerNames.clear();
    for (const player of replay.players) playerNames.set(player.steamId, player.name);
    sortedRounds = [...replay.rounds].sort((a, b) => a.startTick - b.startTick);
    const firstRound = sortedRounds[0];
    indexSides(replay);
    displayFrames = deathDisplayFrames(replay, framesByPlayer);
    scene.setReplay(replay, displayFrames);
    deaths = roundDeaths(replay);
    confirmedKills = replay.kills.filter(k => {
      const round = scene.hudAt(k.tick).round;
      return round && deaths.get(round.startTick)?.get(k.victimSteamId) === k;
    });
    audioCues = playbackCues(replay, scene.hudAt, (id,tick)=>latestFrameAt(framesByPlayer.get(id)??[],tick));
    $<HTMLButtonElement>('share-copy').disabled=false;
    scene.setAnalysisMode(false);
    analysisView = false;
    renderModeButton.classList.add('active');
    renderModeButton.textContent = 'Режим CS2';
    scene.setAnalysisOverlays(false);
    scene.setSightSettings(false, 650, 5, 0.5);
    scene.setPlayerEquipmentSettings(true, true, true);
    scene.setDroppedEquipmentSettings(false, false, false, false);

    roundSelect.innerHTML = replay.rounds.map(r =>
      '<option value="' + r.roundNumber + '">Раунд ' + r.roundNumber + '</option>'
    ).join('');
    playerSelect.innerHTML = '<option value="">Выбрать игрока</option>' + replay.players
      .filter(p => framesByPlayer.has(p.steamId))
      .map(p => '<option value="' + p.steamId.toString() + '">' +
        escapeHtml(p.name) + '</option>').join('');
    roundSelect.value = String(firstRound?.roundNumber || 1);
    $('map-name').textContent = replay.header.mapName.toUpperCase();
    const params=new URLSearchParams(session ? "" : location.search);
    const requestedTick=Number(params.get('tick'));
    const rate=Number(params.get('speed'));
    if([0.5,1,1.5,2,4,8].includes(rate)){speed=rate;($('speed') as HTMLSelectElement).value=String(rate)}
    if(params.has('focus')){
      const rd=replay.rounds.find(r=>r.roundNumber===Number(params.get('round')));
      const id=BigInt(params.get('focus')!);
      if(!rd||!framesByPlayer.has(id)||!Number.isFinite(requestedTick))throw Error('Не найден раунд или игрок для перехода из 2D');
      setTick(Math.max(rd.startTick,Math.min(rd.endTick,requestedTick)));
      selectPlayer(id);
    }else if(params.has('player')){
      const id=BigInt(params.get('player')!);
      const rd=replay.rounds.find(r=>r.roundNumber===Number(params.get('round')));
      const start=Number(params.get('start')),end=Number(params.get('end'));
      if(!rd||!framesByPlayer.has(id)||!(rd.startTick<=start&&start<=requestedTick&&requestedTick<=end&&end<=rd.endTick&&end>start))
        throw Error('Эпизод не соответствует игроку или раунду этой демки');
      clip={start,end,event:requestedTick};
      setTick(params.get("anchor")==="1" ? requestedTick : start);selectPlayer(id);
    }else setTick(Number.isFinite(requestedTick)&&requestedTick>0?requestedTick:(firstRound ? roundEntryTick(firstRound, framesByPlayer.values(), tickRate) : 0));
    updateBroadcastHud(true);
    status.textContent = 'Демка разобрана · ' + replay.players.length + ' игроков. Загружаю карту…';

    let map: { cache_key?: string; status: string; url?: string; map_name: string; job_id?: string; error?: string };
    const mapRequest = async (url:string, body:unknown) => {
      const result = await postJson<typeof map>(url,body,lifetime);
      lifetime.throwIfAborted();
      return result;
    };
    let mapGamePath: string | undefined;
    try {
      map = await mapRequest('/api/3d-viewer/map', { map_name: replay.header.mapName });
    } catch (firstError) {
      if (lifetime.aborted) return;
      if (!(firstError instanceof MissingGamePath)) throw firstError;
      const gamePath = window.prompt(
        'Не найдены game/csgo/gameinfo.gi или game/csgo/maps/'+replay.header.mapName+'.vpk. Укажите корневую папку CS2 из Steam.'
      );
      if (!gamePath) throw firstError;
      mapGamePath = gamePath;
      map = await mapRequest('/api/3d-viewer/map', {
        map_name: replay.header.mapName, game_path: gamePath
      });
    }
    if (map.status !== 'ready') {
      const started = Date.now();
      let statusRouteRecoveries = 0;
      while (Date.now() - started < 1_800_000) {
        status.textContent = 'Подготавливаю карту ' + replay.header.mapName +
          ' в фоне… ' + Math.floor((Date.now() - started) / 1000) + ' сек.';
        await new Promise(resolve => window.setTimeout(resolve, 1500));
        if (lifetime.aborted) return;
        map = await mapRequest('/api/3d-viewer/map?status_only=true', {
          map_name: replay.header.mapName, game_path: mapGamePath
        });
        if (map.status === 'ready') break;
        if (map.status === 'error') {
          const message = map.error || 'Не удалось подготовить 3D-карту.';
          if (statusRouteRecoveries++ === 0 && /не найдена|прервана/i.test(message)) {
            map = await mapRequest('/api/3d-viewer/map', { map_name: replay.header.mapName, game_path: mapGamePath });
            if (map.status === 'ready') break;
            continue;
          }
          throw new Error(message);
        }
      }
    }
    if (map.status !== 'ready' || !map.url) {
      throw new Error('Подготовка 3D-карты заняла слишком много времени. Готовый разбор демки сохранён — повторный запуск не будет парсить её заново.');
    }
    status.textContent = 'Загружаю геометрию и текстуры ' + replay.header.mapName + '…';
    try {
      await scene.loadMap(map.url,lifetime);
      if (lifetime.aborted) return;
    } catch (error) {
      throw new Error('Карта ' + replay.header.mapName + ' · ' + (error instanceof Error ? error.message : 'ошибка чтения ресурсов'));
    }
    mapStatus = [replay.header.mapName+' · геометрия загружена',...scene.assetReport,cacheInfo].filter(Boolean).join(' · ');
    loading.hidden = true;
    if(confirmedMatch && (!matchId || matchId===confirmedMatch))voice.bind(confirmedMatch,demoPath,lifetime);
    if(((clip && params.get('anchor')!=='1') || params.get('resume')==='1') && !cancelledStart && !document.hidden && !playing)$('play').click();
    if(session){
      bridgeReady=true;
      const context = confirmedMatch && confirmedMatch === matchId &&
        response.headers.get('X-VOD-Replay-Origin') === 'analysis-set'
        ? response.headers.get('X-VOD-Replay-Context') : null;
      window.parent.postMessage({type:'replay-ready',session,matchId,context},location.origin);
    }
    if(foreground)canvas.focus();

    assetPath = mapGamePath;
    assetMapKey = map.cache_key;
    soundButton.disabled = false;
    const povMap = replay.header.mapName;
    scene.viewModel.request = weapon => postJson('/api/3d-viewer/viewmodel', {
      map_name: povMap, game_path: mapGamePath, map_key:map.cache_key, weapon
    },lifetime);
    // Player-agent models are exported from the user's own CS2 pak01 VPK.
    // Preserve original CS2 meshes even when this game build exposes no usable clips.
    try {
      status.textContent = 'Проверяю локальные модели агентов CS2…';
      const agents = await postJson<{
        available: boolean;
        models: { ct?: string; t?: string };
        warnings: string[];
      }>('/api/3d-viewer/agents', { map_name: replay.header.mapName, game_path:mapGamePath, map_key:map.cache_key },lifetime);
      if (lifetime.aborted) return;
      agentSource=agentSummary(agents);
      $('asset-hint').textContent=' · нужны модели';
      if (agents.available && (agents.models.ct || agents.models.t)) {
        const loaded = await scene.loadPlayerModels(agents.models.ct || null, agents.models.t || null,lifetime);
        if (lifetime.aborted) return;
        if(loaded.ct&&loaded.t)$('asset-hint').textContent='';
        status.textContent = loaded.ct && loaded.t
          ? 'Оригинальные модели CT/T загружены · позиции синхронизированы с демкой'
          : loaded.ct || loaded.t
            ? 'Модель ' + (loaded.ct ? 'CT' : 'T') + ' подключена. Для другой стороны используются тактические фигуры.'
            : 'Модели не подключены. Показаны тактические фигуры.';
        if (agents.warnings?.length) status.textContent += ' · ' + agents.warnings.join(' · ');
      } else {
        status.textContent = 'Оригинальные агенты недоступны: ' +
          (agents.warnings || []).join(' · ') + ' · показаны тактические фигуры по данным DEM.';
      }
    } catch (modelError) {
      if (lifetime.aborted) return;
      agentSource=failureCode(modelError);
      $('asset-hint').textContent=' · ошибка моделей';
      status.textContent = 'Модели агентов не загружены; доступны тактические фигуры. ' +
        (modelError instanceof Error ? modelError.message : String(modelError));
    }
    assetStatus = [...scene.assetReport, cacheInfo, status.textContent].filter(Boolean).join(" · ");
    status.textContent = assetStatus;
    controls.disabled = false;
    showAssets();
    prepareBar.hidden=false;
    const inventory=refreshPlan();
    paintPreparation();
    renderModeButton.disabled = false;
    await inventory;
    if(lifetime.aborted || !session || !confirmedMatch || !plan.automaticIdentity())return;
    pendingPreparation=confirmedMatch;
    maybePrepare();
  } catch (error) {
    if (lifetime.aborted) return;
    showError(error instanceof MissingGamePath
      ? 'Steam → CS2 → Управление → Просмотреть локальные файлы. Выберите папку Counter-Strike Global Offensive с game/csgo/maps и game/csgo/gameinfo.gi.'
      : error instanceof Error ? error.message : String(error));
  }
}

function advancePlayback(now: number) {
  if (!playing || !replay) return;
  const limit = clip?.end ?? maxTick;
  const nextTick = playbackClock.advance(now, currentTick, tickRate, speed, limit);
  if (nextTick !== currentTick) {
    advanceAudio(nextTick);
    playbackSample.record(performance.now(),nextTick);
    setTick(nextTick, true);
  }
  if (nextTick >= limit) pausePlayback();
}

// Sample the desktop clock in the same RAF that submits the world and POV.
scene.beforeRender = advancePlayback;

let analysisView = false;
let assetStatus = "", mapStatus = "";
const renderModeButton = $('render-mode') as HTMLButtonElement;
renderModeButton.classList.add('active');
renderModeButton.addEventListener('click', () => {
  analysisView = !analysisView;
  scene.setAnalysisMode(analysisView);
  renderModeButton.classList.toggle('active', !analysisView);
  renderModeButton.textContent = analysisView ? 'Аналитический режим' : 'Режим CS2';
  status.textContent = analysisView
    ? 'Аналитический режим: упрощённые материалы для читаемости'
    : assetStatus;
});

$('crosscheck').addEventListener('click', async () => {
  if (!activeDemoPath) return;
  const button = $('crosscheck') as HTMLButtonElement;
  button.disabled = true;
  const previous = status.textContent;
  status.textContent = 'Сверяю координаты вторым Rust-парсером…';
  try {
    const report = await postJson<{
      engine: string; version: string; frames: number; players: number;
      moving_players: number; tick_min: number | null; tick_max: number | null;
      median_tick_gap: number | null; warning: string | null;
    }>('/api/3d-viewer/diagnostics', { path: activeDemoPath });
    status.textContent = report.warning ||
      'Rust ' + report.version + ' · ' + report.frames.toLocaleString('ru-RU') +
      ' кадров · ' + report.players + ' игроков · движутся: ' +
      report.moving_players + ' · шаг тиков: ' + (report.median_tick_gap ?? '—');
  } catch (error) {
    status.textContent = 'Проверка второго парсера: ' +
      (error instanceof Error ? error.message : String(error));
  } finally {
    button.disabled = false;
  }
});

$('play').addEventListener('click', () => {
  if (!replay) return;
  if(!playing&&clip&&currentTick>=clip.end)setTick(clip.start);
  playing = !playing;
  if(playing)playbackSample.reset();
  scene.playback = playing;
  if (!playing) scene.profile.record(0,false);
  audioCursor = currentTick;
  if (!playing) { stopSounds(); pauseVoice(); } else syncVoice(true);
  $('play').textContent = playing ? 'Ⅱ' : '▶';
  playbackClock.reset(playing ? performance.now() : null);
});
$('back').addEventListener('click', () => setTick(currentTick - tickRate));
$('forward').addEventListener('click', () => setTick(currentTick + tickRate));
$('speed').addEventListener('change', e => {
  advancePlayback(performance.now());
  scene.profile.interrupt('скорость');
  playbackSample.reset();
  speed = Number((e.target as HTMLSelectElement).value) || 1;
  syncVoice(true);
});
tickInput.addEventListener('input', () => { scene.stopComparison('перемотка'); pausePlayback();audioCursor=Number(tickInput.value);setTick(audioCursor); });
roundSelect.addEventListener('change', () => setRound(Number(roundSelect.value)));
playerSelect.addEventListener('change', () => {
  const value = playerSelect.value;
  selectPlayer(value ? BigInt(value) : null);
});
$('free').addEventListener('click', () => setCamera('free'));
$('follow').addEventListener('click', () => setCamera('follow'));
$('pov').addEventListener('click', () => setCamera('player'));
$('analysis-overlays').addEventListener('change', e => {
  scene.setAnalysisOverlays((e.target as HTMLInputElement).checked);
});
$('sight').addEventListener('change', e => {
  sightVisible = (e.target as HTMLInputElement).checked;
  scene.setSightSettings(sightVisible, 650, 5, 0.5);
});
scene.setPlayerSelectHandler(selectPlayer);


const demoPath = params.get('demo') || '';
const matchId = params.get('match_id') || '';
if(window.parent!==window && matchId){
 $('return2d').hidden=false;
 $('return2d').onclick=()=>{
   window.parent.postMessage({type:'return-2d',matchId,session,seq:lastCommand,round:activeRound,tick:currentTick,
     player:selectedPlayer?.toString(),speed,playing},location.origin);
   voice.stop();
   pausePlayback();
 };
}
const lines = $('lines') as HTMLDialogElement;
$('probe').addEventListener('click', () => {
  if (playing) $('play').click();
  const list = $('line-list');
  list.replaceChildren();
  $('line-title').textContent = 'Проверка препятствий';
  try {
    if (selectedPlayer === null) throw new Error('Выберите игрока для проверки.');
    const rows = scene.inspectLines(selectedPlayer);
    $('line-title').textContent = (playerNames.get(selectedPlayer) || String(selectedPlayer)) +
      ' · ' + momentLabel(scene.hudAt(currentTick).round);
    if (!rows.length) list.textContent = 'В этот момент нет данных о положении целей.';
    for (const {target, result} of rows) {
      const row = document.createElement('div');
      const name = target === null ? 'C4' : (playerNames.get(target) || String(target));
      row.textContent = name + ' · ' + (!result ? 'нет данных' :
        result.length.toFixed(2) + ' м · ' + (result.obstacle === null ?
          'пересечений нет' : 'поверхность через ' + result.obstacle.toFixed(2) + ' м'));
      if (result?.obstacle != null) row.className = 'hit';
      list.append(row);
    }
  } catch (error) {
    list.textContent = error instanceof Error ? error.message : String(error);
  }
  lines.showModal();
});

const weaponChoice = $<HTMLSelectElement>('asset-weapon');
const effectChoice = $<HTMLSelectElement>('asset-effect');
const assetInfo = $('asset-info');
let assetPath: string | undefined;
let assetMapKey: string | undefined;
let indexedReplay: ReplayData | null = null;
function assetChoices() {
  if (!replay || indexedReplay === replay) return;
  indexedReplay = replay;
  const weapons = new Set<string>();
  for (const f of replay.frames) if (f.weapon && f.isAlive) weapons.add(f.weapon);
  weaponChoice.replaceChildren(...[...weapons].sort().map(w=>new Option(w,w)));
  const effects = replayEffects(audioCues,observedWeapon);
  effectChoice.replaceChildren(...[...effects].map(([key,label])=>new Option(label,key)));
  showEffectSource();
}
function observedWeapon(e: AudioCue) {
  const frame = e.player && latestFrameAt(framesByPlayer.get(e.player) || [],e.tick);
  return frame && frame.isAlive && e.tick-frame.tick <= tickRate/4 &&
    sortedRounds.some(rd=>rd.startTick<=frame.tick && e.tick<=rd.endTick) ? frame.weapon : '';
}
const actions = new AssetActions();
const controls = $<HTMLFieldSetElement>('asset-controls');
function localAction(id: string, title: string, task: (signal:AbortSignal) => Promise<string>) {
  $(id).onclick = () => {
    if (controls.disabled) return;
    const signal=actions.signal;
    return runAction(title,task).then(()=>{
      if(!signal.aborted && (id==='asset-pov'||id==='asset-sound'))refreshPlan();
    });
  };
}
function runAction(title:string, task:(signal:AbortSignal)=>Promise<string>){
  prepareError='';
  return actions.run(title,async signal=>{
    try{return await task(signal)}
    catch(error){if(!signal.aborted)prepareError=failureCode(error);throw error}
  },text=>assetInfo.textContent=text,busy=>{
    controls.disabled=busy;
    paintPreparation();
  });
}
const assetBody = () => ({map_name:replay?.header?.mapName,game_path:assetPath,map_key:assetMapKey});
localAction('asset-check','Проверка VPK',async signal=>{
  const weapon = weaponChoice.value;
  const r = await postJson<{source:Record<string,string>;cached:string[]}>('/api/3d-viewer/viewmodel?inspect_only=true',
    {...assetBody(),weapon},signal);
  return weapon+' · кэш: '+(r.cached.join(', ')||'нет')+'\n'+Object.entries(r.source).map(([k,v])=>k+' — '+v).join(' · ');
});
localAction('asset-pov','Экспорт модели, рук и клипов',async signal=>{
  const weapon = weaponChoice.value;
  const r = await postJson<{clips:Record<string,unknown>;missing:string[]}>('/api/3d-viewer/viewmodel',
    {...assetBody(),weapon,extract:true},signal);
  signal.throwIfAborted();
  scene.viewModel.retry(weapon);
  return weapon+' · кэш: '+Object.keys(r.clips).join(', ')+(r.missing.length?' · не извлечено: '+r.missing.join(', '):'');
});
function agentSummary(result:{models:{ct?:string;t?:string};warnings?:string[]}){
  const warnings=(result.warnings??[]).join(' ');
  const reason=/нет модели для этой версии/.test(warnings)?'нет кэша':
    /не прошли проверку|не удалось проверить/.test(warnings)?'проверка модели':
    /не найдена в VPK/.test(warnings)?'VPK/GLB':(!result.models.ct||!result.models.t)?'нет модели':'';
  return (result.models.ct?'CT':'—')+'/'+(result.models.t?'T':'—')+' '+reason;
}
async function prepareAgents(signal:AbortSignal,identity?:string){
  const result = await postJson<{models:{ct?:string;t?:string};warnings:string[]}>('/api/3d-viewer/agents',
    {...assetBody(),extract:true,identity},signal);
  signal.throwIfAborted();
  agentSource=agentSummary(result);
  if (!result.models.ct && !result.models.t) throw Error(result.warnings.join(' · ') || 'Нет моделей CT/T');
  const loaded = await scene.loadPlayerModels(result.models.ct||null,result.models.t||null,signal,true);
  signal.throwIfAborted();
  $('asset-hint').textContent=loaded.ct&&loaded.t?'':' · проверьте модели';
  assetStatus = [mapStatus,scene.agentCoverage(),...result.warnings].filter(Boolean).join(' · ');
  showAssets();
  showCounters();
  status.textContent = assetStatus;
  return 'CT '+(loaded.ct?'загружена':'недоступна')+' · T '+(loaded.t?'загружена':'недоступна')+' · '+result.warnings.join(' · ');
}
localAction('asset-agents','Экспорт CT/T',prepareAgents);
localAction('asset-sound','Проверка и распаковка эффекта',async signal=>{
  const key = effectChoice.value;
  if (!key) throw Error('Нет подходящих событий DEM');
  audio ??= new AudioContext();
  const response = await fetch('/api/3d-viewer/effect',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({...assetBody(),weapon:key,extract:true}),signal:AbortSignal.any([signal,AbortSignal.timeout(120000)])});
  if (!response.ok) throw Error((await response.json()).detail || 'Нет WAV');
  await response.body?.cancel();
  signal.throwIfAborted();
  if (audioEnabled) await restoreEffects(key);
  signal.throwIfAborted();
  return key+' · WAV сохранён. '+(audioEnabled?soundButton.title:'Включите звук на панели воспроизведения.');
});

const graphics = $('graphics-panel') as HTMLDialogElement;
const plan = assetPanel(document,postJson,w=>scene.viewModel.retry(w),effectInventory);
let planCheck:Promise<void>|undefined;
function refreshPlan(){
  if(!replay||controls.disabled||planCheck)return;
  const check=readPlan(actions.signal);
  planCheck=check;
  return check.finally(()=>{if(planCheck===check){planCheck=undefined;paintPreparation()}});
}
function readPlan(signal:AbortSignal){
  assetChoices();
  const valid=(key:string)=>/^[a-zA-Z0-9 ._+-]{1,64}$/.test(key);
  const weapons=Array.from(weaponChoice.options,o=>valid(o.value)?o.value:"unknown");
  const effects=new Map(Array.from(effectChoice.options,o=>[o.value,o.text] as const).filter(([k])=>valid(k)));
  for(const cue of audioCues){
    if(cue.kind==='shot'&&!observedWeapon(cue))effects.set('unknownshot','Выстрел · предмет неизвестен');
    if(cue.kind==='bomb')effects.set('bomb','Событие C4');
    if(cue.kind==='reload')effects.set('reload','Перезарядка');
  }
  return plan.refresh(assetBody(),weapons,effects,signal);
}
$('plan-refresh').onclick=refreshPlan;
let pendingPreparation:string|null=null;
function maybePrepare(){
  if(!pendingPreparation || !bridgeReady || !foreground || document.hidden || loadFailed)return;
  const match=pendingPreparation;
  pendingPreparation=null;
  if(controls.disabled || planCheck || actions.signal.aborted)return;
  const models=scene.modelState();
  // A warm inspection isn't an attempt. Files may be evicted before the next visit.
  if(models.ct && models.t && !plan.brief().remaining)return;
  if(!claimPreparation(window,match,assetMapKey,plan.automaticIdentity()))return;
  void runAction('Автоподготовка CS2',prepareReplay(true,true));
  paintPreparation();
}
function prepareReplay(scope:true|'quick', fromInventory=false) {
  return async (signal:AbortSignal)=>{
    if(!replay)throw Error('Сначала откройте повтор');
    const body=assetBody();
    let agents='';
    supportData.hidden=true;supportNote.textContent='';
    // Automatic start consumes the exact confirmed inventory synchronously.
    if(!fromInventory)await (planCheck??readPlan(signal));
    signal.throwIfAborted();
    if(session&&!foreground)return 'Подготовка отменена при выходе из 3D.';
    await plan.run(body,signal,scope,async identity=>{
      const models=scene.modelState();
      if(models.ct && models.t && (fromInventory || (scope==='quick' && !models.fallback)))return;
      agentSource='подготовка';
      try { agents=await prepareAgents(signal,identity); }
      catch(error){
        if(!signal.aborted&&agentSource==='подготовка')agentSource=failureCode(error);
        agents='Агенты · '+String(error);throw error;
      }
    },fromInventory ? {effectReady(key,identity){
      // Read only the newly verified sample. Never delay the serial exports
      // on playback I/O, or move the cursor back to a missed event.
      if(audioEnabled && effectRevision===identity)void restoreEffects(undefined,key);
    }} : undefined);
    signal.throwIfAborted();
    scene.viewModel.retryMissing();
    if(!fromInventory && audioEnabled)await restoreEffects();
    signal.throwIfAborted();
    return agents;
  };
}
localAction('plan-auto','Подготовка CS2',prepareReplay(true));
localAction('plan-quick','Быстрый тест',prepareReplay('quick'));

const prepareBar=$('prepare-bar'), prepareButton=$<HTMLButtonElement>('prepare-inline');
const prepareStop=$<HTMLButtonElement>('prepare-stop');
let prepareError='';
prepareButton.onclick=()=>{
  if(controls.disabled||planCheck)return;
  plan.prepareInline(refreshPlan);
  paintPreparation();
};
prepareStop.onclick=()=>{$('plan-stop').click();paintPreparation()};

function paintPreparation(){
  if(prepareBar.hidden||document.hidden)return;
  const p=plan.brief(), m=scene.modelState();
  const ready=m.ct&&m.t&&!m.fallback;
  const active=scene.viewModel.portableStatus();
  const retryPov=scene.viewModel.missingQuickRig();
  const busy=controls.disabled;
  const cache=(v:typeof p.guns[number]['status'])=>!v?'—':v==='ready'?'есть':v==='partial'?'частично':v==='invalid'?'ошибка':'нет';
  const text=(id:string,value:string)=>{const node=$(id);if(node.textContent!==value)node.textContent=value};
  const sound=audioEnabled?(audio?.state==='running'?'вкл':'пауза'):'выкл';
  const report=p.lastRun==='не запускалась'?'':p.lastRun;
  text('prepare-state',[
    ready?'CT/T загружены':('CT '+(m.ct?'есть':'нет')+' · T '+(m.t?'есть':'нет')+' · фигур в кадре '+m.fallback+' · API '+agentSource),
    'POV '+active,'Звук '+sound+' · WAV в кэше '+(p.identified?p.wav:'—')+' · декодировано '+(cachedEffects.samples.size+samples.size)
  ].join('   /   '));
  const issue=plan.installationIssue();
  text('prepare-detail',issue?issue+' · Проверьте путь в настройках CS2 и откройте 3D заново.':p.identified?
    'Кэш POV · '+(p.guns.map(g=>g.label+' '+cache(g.status)).join(' · ')||'—')+' · без образца '+p.unsupported+
    '   /   Осталось POV и WAV · '+p.remaining:
    p.check==='проверка'?'Проверяю локальный кэш…':
    p.check+' · Steam → CS2 → Управление → Просмотреть локальные файлы. Проверьте game/csgo/pak01_dir.vpk и откройте 3D заново.');
  text('prepare-progress',busy?(p.stopping?'Остановка после текущей позиции…':p.progress||'Проверяю ресурсы…'):
    [report&&'Очередь '+report,prepareError].filter(Boolean).join(' · ')||
      (p.identified&&(!ready||p.remaining)?'Полный план повтора · CT/T, POV и эффекты из локальной CS2 · до 4 ГиБ':''));
  prepareStop.hidden=!p.progress;
  prepareStop.disabled=p.stopping;
  prepareButton.hidden=!!p.progress||(p.identified&&ready&&!p.remaining&&!retryPov&&!prepareError);
  prepareButton.disabled=busy||!!planCheck;
  text('prepare-inline',!p.identified?'Проверить кэш CS2':report?'Повторить подготовку':'Подготовить ресурсы повтора');
}
// Sample live scene state without touching the playback clock or queue.
const prepareTimer=setInterval(paintPreparation,500);
window.addEventListener('pagehide',event=>{if(!event.persisted)clearInterval(prepareTimer)});

localAction('plan-start','Подготовка очереди',async signal=>{
  const result=await plan.run(assetBody(),signal);
  signal.throwIfAborted();
  if(result.sound && audioEnabled)await restoreEffects();
  signal.throwIfAborted();
  return $('plan-summary').textContent||'Очередь завершена';
});
const quality = $('quality') as HTMLSelectElement;
let pbVersion:string|null = null;
let measurementEnd = 0, measurementRound = 0;
const report = $<HTMLTextAreaElement>('measure-report');
const copyButton = $<HTMLButtonElement>('copy-report');
const note = $('measure-note');
const badge = $('measure-state');
const measure = $('measure');
copyButton.onclick = () => void copyReport(report,note);

const compareButton=$('compare-cameras'), cameraResult=$<HTMLDialogElement>('camera-result');
const cameraOpen=$<HTMLButtonElement>('camera-open');
cameraOpen.onclick=()=>cameraResult.showModal();
const cameraReport=$<HTMLTextAreaElement>('camera-report'), cameraTip=$('camera-tip');
let comparisonRound:number|undefined, tipTimeout:number|undefined;
function tip(text:string, delay=4500) {
  window.clearTimeout(tipTimeout);
  cameraTip.textContent=text;
  cameraTip.hidden=!text;
  if(text) tipTimeout=window.setTimeout(()=>cameraTip.hidden=true,delay);
}
$('copy-cameras').onclick=()=>void copyReport(cameraReport,$('camera-copy-note'));
compareButton.onclick=()=>{
  if(scene.comparing) return scene.stopComparison('остановлено');
  comparisonRound=scene.hudAt(currentTick).round?.startTick;
  const rate=speed;
  if(!playing || !replay || !selectedPlayer || $('free').classList.contains('active') || comparisonRound===undefined || !foreground || document.hidden ||
     controls.disabled || !loading.hidden || loadFailed || scene.profile.measuring) {
    tip('Выберите игрока, дождитесь загрузки и включите воспроизведение.');
    return;
  }
  cameraOpen.disabled=true;
  $('camera-copy-note').textContent='';
  compareButton.textContent='Остановить';
  tip('До 30 с · переключите POV и «Следить» во время игры.',8000);
  if(!scene.compareCameras(text=>{
    compareButton.textContent='Замер камер';
    cameraReport.value='Скорость '+rate+'× · '+text;
    cameraOpen.disabled=false;
    tip('Замер готов · нажмите «Итог»');
  })) {
    compareButton.textContent='Замер камер';
    tip('Включите POV или «Следить».');
  }
};

function resetMeasurement() {
  scene.stopComparison('смена повтора');
  cameraResult.close();
  cameraReport.value='';
  cameraOpen.disabled=true;
  tip('');
  const interrupted = scene.profile.measuring;
  scene.profile.interrupt('смена повтора');
  pbVersion = null;
  report.value = badge.textContent = '';
  report.hidden = copyButton.disabled = true;
  note.textContent = interrupted ? 'Прервано · смена повтора. Запустите ещё раз.' :
    '10 с или 1000 кадров. Воспроизведение продолжится. Результат здесь.';
}

measure.onclick = () => {
  if (!replay || controls.disabled || scene.viewModel.pending || !loading.hidden || loadFailed ||
      !foreground || document.hidden || scene.profile.measuring) {
    note.textContent = 'Дождитесь загрузки в активном окне и повторите.';
    return;
  }
  const start = currentTick;
  const {round,clock} = scene.hudAt(start);
  if (!round || !Number.isSafeInteger(round.endTick) || start>=round.endTick || start>=(clip?.end ?? maxTick)) {
    note.textContent = 'Выберите момент внутри раунда с запасом 10 секунд.';
    return;
  }
  const player = selectedPlayer;
  const slot = replay.players.findIndex(p=>p.steamId===player)+1;
  const frame = player && hudFrameAt(framesByPlayer.get(player)??[],start,round.startTick,round.endTick,tickRate);
  const context = [
    'Viewer '+viewerVersion+' · '+heading(replay.header?.mapName??'',pbVersion,quality.value,slot,frame?frame.team:undefined),
    'R'+round.roundNumber+' · tick '+Math.floor(start)+' · '+clock.label+' '+clock.time+' · play '+speed+'×',
    scene.sampleContext()
  ];
  measurementEnd = round.endTick;
  measurementRound = round.startTick;
  report.value = '';
  report.hidden = copyButton.disabled = true;
  graphics.close();
  canvas.focus();
  if (!playing) $('play').click();
  badge.textContent = ' ⏱';
  scene.profile.start((result,stats)=>{
    badge.textContent = result.startsWith('Прервано') || result.startsWith('Недостаточно') ? ' ↻' : ' ✓';
    note.textContent = result+' · для сравнения вернитесь к исходному кадру.';
    report.value = [...context,result,stats,scene.sampleEnd(player,start)].join('\n');
    report.hidden = copyButton.disabled = false;
    measure.textContent = '▶ Повторить с текущего кадра';
  });
};

const supportData=$<HTMLTextAreaElement>('support-data'), supportNote=$('support-note');
$('copy-support').onclick=()=>{
  // No text from the UI, asset URLs, server messages or user filenames.
  const sound=audioEnabled?(audio?.state==='running'?'вкл':'приостановлен'):'выкл';
  supportData.value=[
    'Aqviro 3D · геометрия '+(mapStatus?'есть':loadFailed?'ошибка':'ожидание')+' · агенты API '+agentSource,
    mapStatus ? scene.mapLightingReport() : 'Карта · материал и свет неизвестны',
    scene.portableModels(),plan.snapshot(),
    'Звук '+sound+' · WAV из кэша '+cachedEffects.samples.size+' · ручных '+samples.size+
      ' · чтение '+wavRead+' · запусков Web Audio '+startedEffects,
    ...['glock','usp','usps','step'].filter(key=>Array.from(effectChoice.options).some(o=>o.value===key))
      .map(key=>key+' · '+effectSource(key)),
    playbackSample.text(tickRate,speed)
  ].join('\n');
  supportData.hidden=false;
  void copyReport(supportData,supportNote);
};
function effectSource(key:string) {
  return audioEnabled ? cachedEffects.describe(key,samples.has(key)) : 'звук выключен';
}
function showEffectSource() {
  const key=effectChoice.value;
  $('effect-source').textContent=key ? key+' · '+effectSource(key) : '';
}
effectChoice.onchange=showEffectSource;
function showAssets() {
  showEffectSource();
  const keys=[...new Set([...samples.keys(),...cachedEffects.samples.keys()])];
  $('asset-live').textContent=mapStatus
    ? [mapStatus,scene.agentCoverage(),audioEnabled
        ? 'Звук включён · декодированы WAV: '+(keys.map(k=>['m4a1','m4a1s','usp','usps'].includes(k)?k+' (предположительно)':k).join(', ')||'нет')
        : 'Звук выключен'].join('\n')
    : 'Карта ещё не загружена';
}
function showCounters() {
  $('graphics-info').textContent = scene.diagnostics() + '\n' + (mapStatus ? scene.mapLightingReport() + '\n' : '') + scene.agentCoverage() + '\n\n' +
    rosterEvidence3D(replay, framesByPlayer, activeRound, currentTick, tickRate, selectedPlayer);
}
$('graphics').onclick = () => {
  pausePlayback();
  showCounters();
  assetChoices();
  showAssets();
  const current = selectedPlayer && latestFrameAt(framesByPlayer.get(selectedPlayer)||[],currentTick);
  if(current && current.weapon) weaponChoice.value = current.weapon;
  supportData.hidden=true;supportNote.textContent='';
  graphics.showModal();
  graphics.scrollTop=0;
  refreshPlan();
};
$('reset-profile').onclick = () => { scene.profile.reset(); showCounters(); };
quality.onchange = () => {
  const mode = quality.value;
  if (mode === 'high' || mode === 'balanced' || mode === 'compact') {
    scene.setQuality(mode);
    requestAnimationFrame(showCounters);
  }
};

setVisible(foreground);
if (matchId) void loadReplay(demoPath, matchId);
else if (demoPath) void loadReplay(demoPath);
else showError('Сначала открой матч в zequant, затем выбери «3D Replay».');

// A local download only. Never send profile data or deployment credentials from desktop.
$('share-copy').onclick=async()=>{
  const current=replay,signal=actions.signal;
  if(!current?.header)return;
  const note=$('share-note');
  try{
    const [{sanitize},{toBinary}]=await Promise.all([import('../../share/sanitize.mjs'),import('@bufbuild/protobuf')]);
    if(signal.aborted||replay!==current)return;
    const bytes=sanitize(toBinary(ReplayDataSchema,current,{writeUnknownFields:false}),current.header.mapName);
    const url=URL.createObjectURL(new Blob([bytes.slice().buffer],{type:'application/octet-stream'}));
    const a=document.createElement('a');
    a.href=url;a.download='zequant.zqr';a.click();
    setTimeout(()=>URL.revokeObjectURL(url),60000);
    note.textContent='Запрошено сохранение .zqr. Проверьте загрузки. Ничего не отправлено. В кабинете Web выберите файл и подтвердите передачу.';
  }catch{if(!signal.aborted)note.textContent='Копия не создана. Проверьте состав и версию повтора.'}
};
