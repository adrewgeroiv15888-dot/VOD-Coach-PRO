// Source yaw increases counterclockwise. Clip directions are clockwise
// relative to the agent's aim, independent of the spectator camera.
const directions = ['n', 'ne', 'e', 'se', 's', 'sw', 'w', 'nw'];

export function movementClip(dx: number, dy: number, seconds: number, yaw: number, duck: boolean): string {
  const speed = seconds > 0 ? Math.hypot(dx, dy) / seconds : 0;
  if (speed < 5) return duck ? 'idle_crouch_rifle' : 'idle_rifle';
  const gait = duck ? 'crouch' : speed > 143 ? 'run' : 'walk';
  const sector = Math.round((yaw - Math.atan2(dy, dx) * 180 / Math.PI) / 45);
  return gait + '_' + directions[((sector % 8) + 8) % 8] + '_rifle';
}

export function clipKey(name: string): string {
  return name.split(/[\\/]/).pop()!.toLowerCase();
}
