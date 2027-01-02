import { deathPoint } from './death-timing';
import type { KillEvent } from '$lib/types/replay/replay_pb';
import {lowerFloor} from '$lib/replay/radar';
import type { PlayerFrame } from '$lib/types/replay/replay_pb';
import { updateMarkup } from '$lib/replay/hud';

const el = (id: string) => document.getElementById(id)!;
const radar = el('pov-radar') as HTMLCanvasElement;
const ctx = radar.getContext('2d')!;
const stage = radar.parentElement!.parentElement!;
const mode = el('pov-layout') as HTMLSelectElement;
type Transform = {pos_x:number; pos_y:number; scale:number};
const assets = new Map<string, {image: HTMLImageElement; transform:Transform; singleLevel:boolean}>();
const requested = new Set<string>();
let current = '';
let focused = false;

export function layout(active: boolean) {
  focused = active;
  mode.hidden = !active;
  stage.dataset.pov = active ? mode.value : '';
}
mode.onchange = () => layout(focused);

async function loadRadar(name: string, lower: boolean, refresh: () => void) {
  const key = name + lower;
  if (requested.has(key)) return;
  requested.add(key);
  try {
    const response = await fetch('/api/maps/' + encodeURIComponent(name) + (lower ? '?lower=true' : ''));
    if (!response.ok) throw Error((await response.json()).detail);
    const data = await response.json();
    const image = new Image();
    image.src = data.image;
    await image.decode();
    assets.set(key, { image, transform: data.transform,
      singleLevel:data.map===name && data.lower===false && data.has_lower_level===false });
    if (current === key) refresh();
  } catch (error) {
    if (current === key) el('radar-error').textContent = 'Радар · ' + String(error);
  }
}

export function paintPov(name: string, player: PlayerFrame | null | undefined,
  frames: Iterable<PlayerFrame | null | undefined>, nickname:string|undefined, icon: (item:string,label:string)=>string, refresh:()=>void) {
  const hud = el('pov-game');
  hud.hidden = !player?.isAlive;
  if (!player?.isAlive || !focused) return;
  hud.dataset.side = player.team === 3 ? 'CT' : 'T';
  el('pov-side').textContent = hud.dataset.side;
  el('pov-hp').textContent = String(player.health);
  el('pov-armor').textContent = String(player.armor);
  el('pov-mag').textContent = player.magazine?.toString() ?? '';
  el('pov-stock').textContent = player.reserve?.toString() ?? '';
  el('pov-weapon').textContent = player.weapon;
  const items = player.utilities.filter(item => item && !/kevlar|kit/i.test(item));
  if (player.weapon && !items.includes(player.weapon)) items.unshift(player.weapon);
  updateMarkup(el('pov-kit'), items.map(item => icon(item,item)).join(''));
  paintRadar(name,player,frames,nickname,refresh);
}

export function paintRadar(name:string, player:PlayerFrame, frames:Iterable<PlayerFrame|null|undefined>,
  nickname:string|undefined, refresh:()=>void){
  if(!focused || mode.value!=='game')return;
  const lower = lowerFloor(name, player.z);
  const floor = name === 'de_nuke' ? (lower ? ' · Нижний' : ' · Верхний') : '';
  const label = el('radar-label'), text = (nickname || 'Без имени') + floor + ' · ↑ взгляд';
  if(label.textContent !== text) label.textContent = text;
  const key = name + lower;
  if (current !== key) el('radar-error').textContent = '';
  current = key;
  const asset = assets.get(key);
  radar.hidden = !asset;
  if (!asset) { void loadRadar(name,lower,refresh); return; }
  const {image,transform:t} = asset;
  const scale = 320 / 520;
  const x = (player.x-t.pos_x)/t.scale;
  const y = (t.pos_y-player.y)/t.scale;
  ctx.fillStyle = '#141921';
  ctx.fillRect(0,0,320,320);
  ctx.save();
  ctx.translate(160,160);
  ctx.rotate(player.yaw*Math.PI/180 - Math.PI/2);
  ctx.scale(scale,scale);
  ctx.translate(-x,-y);
  ctx.drawImage(image,0,0,1024,1024);
  for (const other of frames) {
    if (!other?.isAlive || other.team !== player.team || other.steamId === player.steamId) continue;
    if (lowerFloor(name, other.z) !== lower) continue;
    ctx.fillStyle = player.team === 3 ? '#80cdff' : '#ffc76a';
    ctx.beginPath();
    ctx.arc((other.x-t.pos_x)/t.scale,(t.pos_y-other.y)/t.scale,10,0,Math.PI*2);
    ctx.fill(); ctx.stroke();
  }
  ctx.restore();
  ctx.fillStyle='#ffdf62';
  ctx.beginPath(); ctx.moveTo(160,141); ctx.lineTo(174,173); ctx.lineTo(160,167); ctx.lineTo(146,173); ctx.closePath();
  ctx.fill(); ctx.stroke();
}

// Shared local overview, north up. The kill record has no floor information.
export function paintDeathRadar(name:string, kill:KillEvent, refresh:()=>void) {
  const canvas = el('death-radar') as HTMLCanvasElement;
  canvas.hidden = true;
  if (!name || (!kill.victimX && !kill.victimY)) return;
  current = name + false;
  const asset = assets.get(current);
  if (!asset) { void loadRadar(name,false,refresh); return; }
  if (!asset.singleLevel || !asset.transform) return;
  const point = deathPoint(kill,asset.transform);
  const c = canvas.getContext('2d');
  if (!point || !c) return;
  const size = canvas.width;
  c.clearRect(0,0,size,size);
  c.drawImage(asset.image,0,0,size,size);
  const x=point.u*size, y=point.v*size;
  c.beginPath();
  c.moveTo(x-10,y-10); c.lineTo(x+10,y+10);
  c.moveTo(x-10,y+10); c.lineTo(x+10,y-10);
  c.strokeStyle='#130c09'; c.lineWidth=11; c.stroke();
  c.strokeStyle='#ff9237'; c.lineWidth=6; c.stroke();
  canvas.hidden=false;
}
