import type { DirectionalLightShadow, Mesh, Object3D, SkinnedMesh } from 'three';

type Mode = 'player'|'follow';
type WindowStats = {
  mode: Mode, speed?:number, width: number, height: number, start: number, end: number,
  frames: number[], update: number[], submit: number[], gpu: number[], calls: number[],
  agents: number[], skeletons: number[], shadows: number, reason: string
};
type Timer = { TIME_ELAPSED_EXT:number, GPU_DISJOINT_EXT:number };

// Never wait for the driver. A failed/disjoint clock invalidates this window's GPU numbers.
export class AsyncTimer {
  private ext?: Timer;
  private pending: WebGLQuery[] = [];
  private active?: WebGLQuery;
  constructor(private gl: WebGL2RenderingContext, private samples: number[]) {
    try { this.ext = gl.getExtension('EXT_disjoint_timer_query_webgl2') ?? undefined; }
    catch { /* CPU only */ }
  }
  begin() {
    const {ext,gl,pending} = this;
    if (!ext) return;
    try {
      if (gl.isContextLost() || gl.getParameter(ext.GPU_DISJOINT_EXT)) return this.fail();
      const first = pending[0];
      if (first && gl.getQueryParameter(first,gl.QUERY_RESULT_AVAILABLE)) {
        const ns = gl.getQueryParameter(first,gl.QUERY_RESULT);
        if (gl.getParameter(ext.GPU_DISJOINT_EXT) || !Number.isFinite(ns) || ns <= 0) return this.fail();
        this.samples.push(ns/1e6);
        pending.shift();
        gl.deleteQuery(first);
      }
      if (pending.length >= 8 || gl.getQuery(ext.TIME_ELAPSED_EXT,gl.CURRENT_QUERY)) return this.fail();
      const q = gl.createQuery();
      if (!q) return this.fail();
      pending.push(q);
      gl.beginQuery(ext.TIME_ELAPSED_EXT,q);
      this.active = q;
    } catch { this.fail(); }
  }
  end() {
    if (!this.active || !this.ext) return;
    this.active = undefined;
    try { this.gl.endQuery(this.ext.TIME_ELAPSED_EXT); } catch { this.fail(); }
  }
  private fail() { this.samples.length = 0; this.dispose(); }
  dispose() {
    this.ext = undefined;
    for (const q of this.pending) {
      try { this.gl.deleteQuery(q); } catch { /* lost context */ }
    }
    this.pending.length = 0;
  }
}

function pair(a:number[]) {
  a.sort((x,y)=>x-y);
  return [.5,.95].map(p=>a[Math.ceil(a.length*p)-1].toFixed(2)).join('/');
}

function describe(w:WindowStats, draws=false) {
  const n=w.calls.length;
  const title=(w.mode==='player'?'POV':draws?'Сзади':'Следить')+(w.speed?' ×'+w.speed:'')+' · '+w.width+'×'+w.height+
    ' · '+((w.end-w.start)/1000).toFixed(2)+' с · '+n+' кадров · '+w.reason;
  if (n<11) return title+' · мало кадров';
  return [
    draws && w.end>w.start ? title+' · '+((n-1)*1000/(w.end-w.start)).toFixed(1)+' FPS' : title,
    'мс p50/p95 · кадр '+pair(w.frames)+' · CPU обновление '+pair(w.update)+' · отправка '+pair(w.submit)+
    ' · GPU '+(w.gpu.length>=10?pair(w.gpu)+' ('+w.gpu.length+')':'неизвестно'),
    'p50/p95 · вызовы '+pair(w.calls)+' · агенты '+pair(w.agents)+' · скелеты '+pair(w.skeletons)+
    ' · обновлений тени '+w.shadows
  ].join('\n');
}

export class CameraSample {
  private windows: WindowStats[] = [];
  private current?: WindowStats;
  private timer?: AsyncTimer;
  private count = 0;
  private timeout: ReturnType<typeof setTimeout>;
  private restore: (()=>void)[] = [];
  private agents = new Set<Object3D>();
  private skeletons = new Set<object>();
  private observed = new WeakSet<Object3D>();
  private skipped = 0;
  private closed = false;
  constructor(private gl: WebGL2RenderingContext, private done:(text:string)=>void, private draws=false) {
    this.timeout=setTimeout(()=>this.stop('30 с'),30000);
  }

  // Only instrument the viewer's sun and actor meshes. Keep Three callbacks intact.
  observe(shadow:DirectionalLightShadow, bodies:Object3D[]) {
    const original=shadow.updateMatrices;
    const sample=this;
    shadow.updateMatrices=function(...args) {
      original.apply(this,args);
      if (sample.current) sample.current.shadows++;
    };
    this.restore.push(()=>{shadow.updateMatrices=original;});
    for(const body of bodies) this.observeBody(body);
  }
  // Local replay actors can enter the scene during a sample.
  observeBody(body:Object3D) {
    if(this.closed || this.observed.has(body)) return;
    this.observed.add(body);
    const sample=this;
    body.traverse(obj=>{
      const mesh=obj as Mesh;
      if(!mesh.isMesh || this.closed) return;
      if(this.restore.length>1024) return this.stop('лимит мешей');
      const before=mesh.onBeforeRender;
      mesh.onBeforeRender=function(...args) {
        before.apply(this,args);
        sample.agents.add(body);
        if((mesh as SkinnedMesh).isSkinnedMesh) sample.skeletons.add((mesh as SkinnedMesh).skeleton);
      };
      this.restore.push(()=>{mesh.onBeforeRender=before;});
    });
  }
  split(reason:string) {
    if(this.current) this.current.reason=reason;
    this.timer?.dispose();
    this.current=this.timer=undefined;
  }
  begin(mode:Mode|'free', width:number, height:number, pending:boolean, speed?:number) {
    if(this.closed) return;
    if(speed!==undefined && ![.5,1,1.5,2,4,8].includes(speed)) speed=undefined;
    if(pending || mode==='free') {
      this.split(pending?'загрузка':this.draws?'нет ракурса':'свободная камера');
      this.skipped++;
      return;
    }
    const w=this.current;
    if(w && (w.speed!==speed || w.mode!==mode || w.width!==width || w.height!==height)) this.split(this.draws?'смена режима или размера':'камера или размер');
    if(!this.current) {
      if(this.windows.length>=8) return this.stop('лимит отрезков');
      this.current={mode,speed,width,height,start:0,end:0,frames:[],update:[],submit:[],gpu:[],calls:[],
        agents:[],skeletons:[],shadows:0,reason:''};
      this.windows.push(this.current);
      this.timer=new AsyncTimer(this.gl,this.current.gpu);
    }
    this.agents.clear();
    this.skeletons.clear();
    this.timer?.begin();
  }
  end() { this.timer?.end(); }
  record(now:number,update:number,submit:number,calls:number) {
    const w=this.current;
    if(!w) return;
    if(w.calls.length) w.frames.push(now-w.end);
    else w.start=now;
    w.end=now;
    w.update.push(update);
    w.submit.push(submit);
    w.calls.push(calls);
    w.agents.push(this.agents.size);
    w.skeletons.push(this.skeletons.size);
    if(++this.count>=2400) this.stop('лимит кадров');
  }
  stop(reason:string) {
    if(this.closed) return;
    this.closed=true;
    clearTimeout(this.timeout);
    this.split(reason);
    for(const undo of this.restore) undo();
    this.restore.length=0;
    const complete=(['follow','player'] as const).every(mode=>
      this.windows.some(w=>w.mode===mode && w.calls.length>=11));
    this.done(['Камеры · '+reason+' · пропущено кадров '+this.skipped,
      complete?'Разные моменты игры.':'Для сравнения нужны обе камеры, от 11 кадров в каждой.',
      this.draws?'FPS по отрисовкам во время игры. Мс — медиана и 95-й процентиль. CPU — подготовка сцены и отправка. GPU — только отрисовка. Время теней отдельно неизвестно.':
      'Кадр по RAF. Агенты и скелеты в основном проходе. Время теней отдельно неизвестно.',
      ...this.windows.map(w=>describe(w,this.draws))].join('\n'));
  }
}
