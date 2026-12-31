import type {PlayerFrame} from '$lib/types/replay/replay_pb';

// Source yaw increases counterclockwise. Clip directions are clockwise
// relative to the agent's aim, independent of the spectator camera.
const directions = ['n', 'ne', 'e', 'se', 's', 'sw', 'w', 'nw'];

export function gaitFor(speed:number, duck:boolean) {
  return speed < 5 ? 'idle' : duck ? 'crouch' : speed > 143 ? 'run' : 'walk';
}

export function movementClip(dx: number, dy: number, seconds: number, yaw: number, duck: boolean): string {
  const speed = seconds > 0 ? Math.hypot(dx, dy) / seconds : 0;
  const gait = gaitFor(speed,duck);
  if (gait === 'idle') return duck ? 'idle_crouch_rifle' : 'idle_rifle';
  const sector = Math.round((yaw - Math.atan2(dy, dx) * 180 / Math.PI) / 45);
  return gait + '_' + directions[((sector % 8) + 8) % 8] + '_rifle';
}

export function clipKey(name: string): string {
  return name.split(/[\\/]/).pop()!.toLowerCase();
}

// Tactical figures only. Use the cycle lengths measured on both local rifle rigs.
// Integrate once in replay time so changing gait cannot rephase a moving leg.
// No position, animation clock or source frame is modified.
const period = {walk:1, run:0.7333, crouch:0.8};

export function figureCycles(frames:PlayerFrame[], rate:number) {
  const cycles=new Float32Array(frames.length);
  // Some projections omit ground flags entirely. Use horizontal motion there.
  const groundKnown=frames.some(f=>f.onGround);
  let phase=0;
  for(let i=1;i<frames.length;i++){
    const a=frames[i-1], b=frames[i], seconds=(b.tick-a.tick)/rate;
    if(!a.isAlive||!b.isAlive||a.team!==b.team||!(seconds>0&&seconds<=0.25)){
      phase=0;
    }else if(!groundKnown||a.onGround){
      const gait=gaitFor(Math.hypot(b.x-a.x,b.y-a.y)/seconds,a.isDucking);
      if(gait!=='idle')phase+=seconds/period[gait];
    }
    cycles[i]=phase;
  }
  return cycles;
}

// In Source units the hip is 29.5 above the floor, the boot centre 3.
// Compensate for the shortened vertical projection of the supporting limb.
// This is a schematic pose, not a claim of contact with the map mesh.
export const ankleDistance = 26.5;
export function figurePose(cycles: Float32Array, index: number, alpha: number, speed: number, duck: boolean) {
  const delta = index >= 0 && index+1 < cycles.length ? cycles[index+1]-cycles[index] : 0;
  const moving = delta > 0 && speed >= 5;
  const phase = moving ? 2*Math.PI*(cycles[index]+alpha*delta) : 0;
  const amplitude = moving ? Math.min(1,speed/210)*(duck ? 0.28 : 0.48) : 0;
  const swing = Math.sin(phase)*amplitude;
  const leg = swing*1.15;
  const hip = -3.5 - ankleDistance*(1-Math.cos(leg));
  const lift = Math.cos(phase)*amplitude*8;
  return {swing, leg, leftHip:hip+Math.max(0,-lift), rightHip:hip+Math.max(0,lift)};
}
