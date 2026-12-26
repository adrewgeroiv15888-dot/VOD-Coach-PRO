// Timestamps are monotonic milliseconds. An animation callback may carry a
// timestamp older than an input event handled during the same browser frame.
export class ReplayClock {
  private anchor: number | null = null;

  reset(now: number | null = null) {
    this.anchor = now;
  }

  advance(now: number, tick: number, tickRate: number, speed: number, limit: number) {
    if (this.anchor === null || now <= this.anchor) return tick;
    const elapsed = now - this.anchor;
    this.anchor = now;
    return Math.min(limit, tick + elapsed * tickRate * speed / 1000);
  }
}
