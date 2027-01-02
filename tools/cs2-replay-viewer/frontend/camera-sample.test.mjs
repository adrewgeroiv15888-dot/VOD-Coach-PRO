import assert from 'node:assert/strict';
import { DirectionalLight, Group, SkinnedMesh } from 'three';

export async function cameraSampleTests(vite) {
  const {CameraSample,AsyncTimer}=await vite.ssrLoadModule('$lib/renderer/camera-sample.ts');
  function driver() {
    return {
      QUERY_RESULT_AVAILABLE:1, QUERY_RESULT:2, allocated:0, deleted:0, reads:0, active:false,
      getExtension:()=>({TIME_ELAPSED_EXT:3,GPU_DISJOINT_EXT:4}),
      isContextLost:()=>false,
      getParameter(){ return this.disjoint; },
      getQuery(){return this.active;},
      createQuery(){this.allocated++;return {};},
      beginQuery(){assert.ok(!this.active);this.active=true;},
      endQuery(){assert.ok(this.active);this.active=false;},
      deleteQuery(){this.deleted++;},
      getQueryParameter(q,k){
        if(k===1)return !this.stuck;
        assert.ok(!this.stuck);
        this.reads++;
        return 2500000;
      }
    };
  }
  for (const options of [{getExtension:()=>null},{stuck:true},{active:true},{isContextLost:()=>true}]) {
    const gl=Object.assign(driver(),options), times=[];
    const t=new AsyncTimer(gl,times);
    for(let i=0;i<100;i++){t.begin();t.end();}
    t.dispose();
    assert.deepEqual(times,[]);
    assert.equal(gl.reads,0);
    assert.equal(gl.allocated,gl.deleted);
    assert.equal(gl.allocated,options.stuck?8:0);
    assert.equal(gl.active,!!options.active);
  }
  const gl=driver(), body=new Group(), mesh=new SkinnedMesh(), sun=new DirectionalLight();
  body.add(mesh);
  body.name='PRIVATE';
  const original=sun.shadow.updateMatrices, before=mesh.onBeforeRender;
  const outputs=[];
  const run=new CameraSample(gl,text=>outputs.push(text));
  run.observe(sun.shadow,[body]);
  function frames(mode,start,n=16) {
    for(let i=0;i<n;i++) {
      run.begin(mode,1366,768,false);
      mesh.onBeforeRender();mesh.onBeforeRender();
      sun.shadow.updateMatrices(sun);
      run.end();
      run.record(start+i*16,2,4,27);
    }
  }
  frames('player',100);
  gl.disjoint=true;
  frames('player',356,1);
  gl.disjoint=false;
  run.split('камера');
  run.begin('follow',1366,768,true);
  frames('follow',5000);
  run.stop('перемотка');
  run.stop('пауза');
  assert.equal(outputs.length,1);
  const [report]=outputs;
  assert.match(report,/POV .*17 кадров.*камера\n.*GPU неизвестно/);
  assert.match(report,/Следить .*16 кадров.*перемотка\n.*GPU 2.50\/2.50 \(15\)/);
  assert.match(report,/агенты 1.00\/1.00 .*обновлений тени 16/);
  assert.equal(report.match(/кадр 16.00\/16.00/g).length,2);
  assert.doesNotMatch(report,/PRIVATE/);
  assert.equal(mesh.onBeforeRender,before);
  assert.equal(sun.shadow.updateMatrices,original);
  assert.equal(gl.deleted,gl.allocated);
  const limited=new CameraSample(gl,text=>outputs.push(text));
  for(let i=0;i<20;i++)limited.begin(i%2?'follow':'player',1920,1080,false),limited.end();
  assert.match(outputs[1],/лимит отрезков/);
  assert.equal(gl.deleted,gl.allocated);
  const local=new CameraSample(gl,text=>outputs.push(text),true);
  for(const mode of ['player','follow']){
    for(let i=0;i<12;i++){
      local.observeBody(body);
      local.begin(mode,800,600,false,1);
      mesh.onBeforeRender();
      local.end();
      local.record(i*20,2,3,11);
    }
    local.split('пауза');
    assert.equal(gl.deleted,gl.allocated);
  }
  local.begin('free',800,600,false,1);
  local.stop('готово');
  assert.equal(mesh.onBeforeRender,before);
  assert.equal(outputs[2].match(/50.0 FPS/g).length,2);
  assert.match(outputs[2],/Сзади ×1 .*12 кадров/);
  assert.doesNotMatch(outputs[2],/PRIVATE|RAF/);
  assert.equal(gl.deleted,gl.allocated);
  const capped=new CameraSample(gl,text=>outputs.push(text),true);
  for(let i=0;i<2410;i++){
    capped.begin('follow',800,600,false,2);
    capped.end();
    capped.record(i*16,1,2,3);
  }
  assert.equal(outputs.length,4);
  assert.match(outputs[3],/Сзади ×2 .*2400 кадров · лимит кадров/);
  assert.equal(gl.deleted,gl.allocated);
}
