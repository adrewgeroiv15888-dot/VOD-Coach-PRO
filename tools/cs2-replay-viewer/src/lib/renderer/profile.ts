export type Quality = 'high' | 'balanced' | 'compact';

export function renderRatio(mode: Quality, dpr: number) {
  const full = Math.min(dpr, 2);
  return mode === 'high' ? full : Math.min(full, mode === 'balanced' ? 1 : .65);
}

// Only aggregate local numeric counters. No wall-clock timestamps or match identifiers.
export class FrameProfile {
  private intervals: number[] = [];
  private previous?: number;

  private run?: ReturnType<typeof measurement>;
  private timer?: ReturnType<typeof setTimeout>;
  get measuring() { return !!this.run; }

  start(done:(status:string, stats:string)=>void) {
    if (this.run) return;
    this.run = measurement(performance.now(),done);
    this.timer = setTimeout(()=>this.finish(),windowMs);
  }

  submitted(now:number, ms:number, smoke:boolean, clip:string) {
    if (!this.run) return;
    if (now >= this.run.deadline || this.run.add(now,ms,smoke,clip)) this.finish(undefined,now);
  }

  onInterrupt?: (reason:Reason)=>void;
  interrupt(reason:Reason) { this.onInterrupt?.(reason); if (this.run) this.finish(reason); }

  private finish(reason?:Reason, now=performance.now()) {
    const run = this.run;
    this.run = undefined;
    clearTimeout(this.timer);
    if (run) run.finish(Math.min(now,run.deadline),reason);
  }

  reset() {
    this.interrupt('графика');
    this.intervals.length = 0;
    this.previous = undefined;
  }

  record(now: number, playing: boolean) {
    if (!playing) { this.interrupt("пауза"); this.previous = undefined; return; }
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

const windowMs = 10_000;
const cap = 1000;
type Reason = 'пауза'|'переход'|'раунд завершён'|'смена повтора'|'окно скрыто'|'камера'|'игрок'|'скорость'|'графика'|'загрузка ресурсов';
function pair(values: number[]) {
  values.sort((a,b)=>a-b);
  return values.length ? [.5,.95].map(q=>values[Math.ceil(q*values.length)-1].toFixed(1)).join('/') : '—';
}

function measurement(start: number, done: (status:string, stats:string)=>void) {
  const cpu:number[] = [], intervals:number[] = [];
  let previous = start, first = start, smoke = 0, hands = 0;
  const clips = new Set<string>();
  return {
    add(now:number, ms:number, activeSmoke:boolean, clip:string) {
      if (cpu.length) intervals.push(now-previous);
      else first = now;
      previous = now;
      cpu.push(ms);
      if (activeSmoke) smoke++;
      if (clip) {
        hands++;
        clips.add(['idle','draw','shoot1','reload'].includes(clip)?clip:'?');
      }
      return cpu.length >= cap;
    },
    deadline:start+windowMs,
    finish(end:number, reason?:Reason) {
      const enough = cpu.length >= 10 && first-start < 1000 && end-previous < 1000;
      const status = reason ? 'Прервано · '+reason+' · несопоставимо' : !enough ? 'Недостаточно кадров · несопоставимо'
        : cpu.length === cap ? 'Лимит 1000 кадров' : 'Завершено';
      done(status, [
        'Окно '+((end-start)/1000).toFixed(2)+' с · кадров '+cpu.length+' · интервалов '+intervals.length,
        'мс p50/p95 · между отправками '+pair(intervals)+' · CPU отправка '+pair(cpu)+' · GPU неизвестно',
        'Интервалы >50 мс: '+intervals.filter(x=>x>50).length+' (пропуски дисплея неизвестны)',
        'Кадры с активным эффектом дыма '+smoke+' · слой рук '+hands+' · клипы '+([...clips].join(', ')||'—')
      ].join('\n'));
    }
  };
}
