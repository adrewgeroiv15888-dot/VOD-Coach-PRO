export type Quality = 'high' | 'balanced' | 'compact';

export function renderRatio(mode: Quality, dpr: number) {
  const full = Math.min(dpr, 2);
  return mode === 'high' ? full : Math.min(full, mode === 'balanced' ? 1 : .65);
}

// Only aggregate local numeric counters. No wall-clock timestamps or match identifiers.
export class FrameProfile {
  private intervals: number[] = [];
  private previous?: number;

  reset() {
    this.intervals.length = 0;
    this.previous = undefined;
  }

  record(now: number, playing: boolean) {
    if (!playing) { this.previous = undefined; return; }
    if (this.previous !== undefined && now > this.previous) {
      if (this.intervals.length === 120) this.intervals.shift();
      this.intervals.push(now - this.previous);
    }
    this.previous = now;
  }

  summary() {
    const times = [...this.intervals].sort((a,b) => a-b);
    const n = times.length;
    return n ? {n, p50: times[Math.ceil(n*.5)-1], p95: times[Math.ceil(n*.95)-1]} : null;
  }
}
