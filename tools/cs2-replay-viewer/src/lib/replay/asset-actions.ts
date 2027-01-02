// One lifetime per replay opening, even when the path and match repeat.
// Aborting the local HTTP wait does not roll back an extractor on the server.
export class AssetActions {
  private lifetime = new AbortController();
  private busy = false;

  get signal() { return this.lifetime.signal; }

  reset() {
    this.lifetime.abort();
    this.lifetime = new AbortController();
    this.busy = false;
    return this.lifetime.signal;
  }

  async run(title:string, task:(signal:AbortSignal)=>Promise<string>,
            report:(text:string)=>void, disable:(busy:boolean)=>void) {
    if (this.busy) return;
    const {signal} = this.lifetime;
    this.busy = true;
    disable(true);
    const start = performance.now();
    const update = () => {
      if (!signal.aborted) report(title+' · '+Math.floor((performance.now()-start)/1000)+' с');
    };
    update();
    const timer = setInterval(update,1000);
    const stop = () => clearInterval(timer);
    signal.addEventListener('abort',stop,{once:true});
    try {
      const result = await task(signal);
      if (!signal.aborted) report(result);
    } catch (e) {
      if (!signal.aborted) report((e instanceof Error ? e.message : String(e))+' · Проверьте файлы Steam и повторите.');
    } finally {
      stop();
      signal.removeEventListener('abort',stop);
      if (!signal.aborted) {
        this.busy = false;
        disable(false);
      }
    }
  }
}
