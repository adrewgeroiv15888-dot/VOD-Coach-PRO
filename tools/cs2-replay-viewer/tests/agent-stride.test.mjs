import assert from 'node:assert/strict';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { buildSync } from 'esbuild';
import { ReplayClock } from '../src/lib/replay/clock.ts';
import { clipAt } from '../src/lib/renderer/pov-time.ts';
import { hudFrameAt } from '../src/lib/replay/index.ts';

// Exercise ReplayScene.setTick and a real Three mixer without a GPU or game files.
const library = fileURLToPath(new URL('../src/lib', import.meta.url));
const bundle = buildSync({
  stdin: {resolveDir: library, contents: `
    export {localStride} from '../../local-import/world.js';
    export {ReplayScene} from './renderer/ReplayScene.ts';
    export {agentStride, stridePeriods} from './renderer/agent-stride.ts';
    export {Bone, Group, Vector3, BoxGeometry, Mesh, PerspectiveCamera,
      AnimationClip, VectorKeyframeTrack} from 'three';`},
  alias: {'$lib': library}, bundle: true, write: false, format: 'esm'
});
const {localStride, ReplayScene, agentStride, stridePeriods, Bone, Group, Vector3, BoxGeometry,
  Mesh, PerspectiveCamera, AnimationClip, VectorKeyframeTrack} = await import(
    'data:text/javascript;base64,' + Buffer.from(bundle.outputFiles[0].contents).toString('base64'));

const near = (x,y) => assert.ok(Math.abs(x-y) < 1e-6, `${x} != ${y}`);
const round = {startTick:64, endTick:128};
function sample(i, extra={}) {
  const x = Math.min(i,4)*7 + Math.max(0,Math.min(8,i-4))*14;
  return Object.freeze({steamId:7n, team:2, tick:64+i*4, isAlive:true, isDucking:false,
    x, y:2, z:3, yaw:0, pitch:0, utilities:[], onGround:i<7 || i>=10,
    hasEyePosition:true, eyeX:x, eyeY:2, eyeZ:67+i/4, ...extra});
}
const frames = Array.from({length:17}, (_,i)=>sample(i));

function rig(t, input, rounds, planted=false) {
  globalThis.document = {getElementById:()=>null};
  t.after(()=>{delete globalThis.document;});
  const ankle = new Bone();
  ankle.name = 'Ankle';
  const model = new Group();
  model.add(ankle, new Mesh(new BoxGeometry(.4,1.78,.3)));
  const animations = [['walk_n_rifle',1,112],['run_n_rifle',.7333,224],['idle_rifle',1,0]].map(([name,d,speed])=>{
    // A planted foot travels opposite the root during this 80 ms contact.
    const offset = speed*.0254*.04;
    const times = planted ? [0,d/4-.04,d/4,d/4+.04,d*.75,d] : [0,d/4,d/2,d*.75,d];
    const z = planted ? [0,offset,0,-offset,.15,0] : [0,.22,0,-.22,0];
    return new AnimationClip(name,d,[new VectorKeyframeTrack('Ankle.position',
      times,z.flatMap(v=>[0,0,speed ? v : 0]))]);
  });
  const visual = {body:new Group(), bodyMaterial:new Mesh().material, agentSide:0,
    lowPolyParts:[], agentActions:{}, direction:new Vector3(), eye:new Vector3(),
    healthFill:new Mesh(), healthBar:new Group(), sightLine:new Mesh(), flashSheet:new Group(),
    nameLabel:new Group(), weaponLabel:new Group(), inventory:new Group()};
  const scene = Object.assign(Object.create(ReplayScene.prototype), {
    cameraMode:'player', selectedPlayer:7n, camera:new PerspectiveCamera(73.74),
    agentTemplates:new Map([[2,{scene:model,animations}]]), frames:new Map([[7n,input]]),
    replay:{players:[{steamId:7n,team:2}],header:{tickRate:64},rounds},
    playerVisuals:new Map([[7n,visual]]), deathTicks:new Map(), shots:new Map(), reloads:new Map(),
    setPlayerInventory(){}, setPlayerLabel(){}, updateSightLineGeometry(){}, updateBombMarker(){},
    updateUtilities(){}, updateFlashVisuals(){}, updateNoises(){}, updateMuzzleFlashes(){},
    updateDroppedEquipment(){}, viewModel:{update(weapon,seconds){this.seconds=seconds;}}
  });
  function at(tick) {
    scene.setTick(tick);
    assert.equal(scene.tick,tick);
    assert.equal(scene.viewModel.seconds,tick/64);
    const a = visual.agentActions.current;
    return {phase:a.time/a.getClip().duration, name:a.getClip().name,
      foot:visual.agentModel.getObjectByName('Ankle').position.z,
      x:visual.body.position.z, eye:scene.camera.position.toArray()};
  }
  return {scene,at};
}

test('continuous foot phase on a moving walk/run boundary, native tempo and recorded eyes', t=>{
  const {at,scene} = rig(t,frames,[round]);
  const before = at(80-1e-6), run = at(80);
  assert.equal(before.name,'walk_n_rifle');
  assert.equal(run.name,'run_n_rifle');
  near(before.foot,run.foot);
  near(run.phase,.25);
  near(at(86).phase,.25+6/64/.7333);
  const clock = new ReplayClock();
  for (const [width,height] of [[1366,768],[1920,1080]]) {
    scene.camera.aspect = width/height;
    scene.camera.updateProjectionMatrix();
    let tick=64, now=0;
    clock.reset(now);
    for (const [ms,speed] of [[41,1],[84,1],[160,.5],[90,.5],[23,2],[39.5,2]]) {
      tick=clock.advance(now+=ms,tick,64,speed,128);
      const f=at(tick);
      const x=tick<=80?(tick-64)*7/4:28+(tick-80)*14/4;
      near(f.x,x*.0254);
      near(f.eye[2],f.x);
      near(f.eye[1],(67+(tick-64)/16)*.0254);
      assert.equal(hudFrameAt(frames,tick,64,128,64).tick,Math.floor(tick/4)*4);
      assert.deepEqual(at(tick),f);
    }
    assert.equal(tick,88);
    near(at(tick).phase,.25+8/64/.7333);
  }
  near(at(92).phase,at(103.5).phase);
  near(at(104).phase,at(92).phase);
  assert.ok(at(104).x>at(92).x);
  const stop=at(112);
  assert.equal(stop.name,'idle_rifle');
  scene.cameraMode='free';
  assert.deepEqual(at(80),{...run,eye:stop.eye});
  scene.cameraMode='player';
  assert.deepEqual(at(80),run);
});

test('a matched planted foot stays in place across the change in root speed', t=>{
  const {at} = rig(t,frames,[round],true);
  for (const tick of [78,79.5,80,80.125,81,82,78]) {
    const pose = at(tick);
    near(pose.x + pose.foot,28*.0254);
  }
});

test('round, replacements of the same frame window and rewind cannot borrow a phase', t=>{
  const second = frames.map(f=>({...f,tick:f.tick+68,x:f.x+196}));
  const moving = frames.map((f,i)=>({...f,x:i<=12?f.x:140+(i-12)*14}));
  const {at,scene} = rig(t,moving.concat(second),[round,{startTick:132,endTick:196}]);
  const first=at(84);
  near(at(148).phase,148/64%1);
  assert.deepEqual(at(84),first);
  scene.setFrameWindow(new Map([[7n,frames.map((f,i)=>({...f,x:i*14}))]]));
  near(at(84).phase,84/64/.7333%1);
  scene.setFrameWindow(new Map([[7n,frames]]));
  assert.deepEqual(at(84),first);
});

test('gaps, deaths, side changes and teleports break a stride, missing ground flags do not freeze it',()=>{
  const periods = stridePeriods(new Map([['walk_n_rifle',{duration:1}],['run_n_rifle',{duration:.6}]]));
  for (const change of [{isAlive:false},{team:3},{x:900},{tick:84}]) {
    const input=frames.slice();
    input[4]=sample(4,change);
    const stride=agentStride(input,64,round,periods);
    near(stride.timeAt(84,.6),84/64%.6);
  }
  const gap = [...frames.slice(0,6),sample(10),sample(11)];
  near(agentStride(gap,64,round,periods).timeAt(104,.6),104/64%.6);
  const crouch=frames.map((f,i)=>({...f,isDucking:i>=5}));
  const duck=agentStride(crouch,64,round,new Map([...periods,['crouch',.8]]));
  near(duck.timeAt(84,.8)/.8,.25+4/64/.6);
  const missing=frames.map(f=>({...f,onGround:false}));
  const stride=agentStride(missing,64,round,periods);
  near(stride.timeAt(100,.6),(.25*.6+20/64)%.6);
  const mixed=stridePeriods(new Map([['run_n_rifle',{duration:.7}],['run_ne_rifle',{duration:.9}],
    ['crouch_n_rifle',{duration:0}],['idle_rifle',{duration:1}],['walk_custom',{duration:1}]]));
  assert.deepEqual([...mixed],[['run',0],['crouch',0]]);
});

test('POV passes only the selected current action to the hand rig across seeks', t=>{
  const input = frames.map((f,i)=>({...f, weapon:i ? 'USP-S' : 'Knife', isReloading:i===3 || i===4}));
  const {scene} = rig(t,input,[round]);
  scene.shots.set(7n,[69,82]);
  scene.reloads.set(7n,[74]);
  scene.reloads.set(8n,[73]);
  const clips = {idle:{duration:1}, draw:{duration:1}, reload:{duration:2}};
  let pose;
  scene.viewModel.update = (_,time,...ages)=>{pose=clipAt(clips,time,...ages);};
  const at = tick=>{scene.setTick(tick);return pose;};
  assert.deepEqual(at(68), ['draw',0]);
  assert.equal(at(69)[0], 'idle'); // missing shoot1 must not reveal draw
  clips.shoot1={duration:3/64};
  assert.deepEqual(at(69), ['shoot1',0]);
  assert.equal(at(73)[0], 'idle'); // expired shoot1, other player's reload
  assert.deepEqual(at(74), ['reload',0]);
  assert.deepEqual(at(76), ['reload',2/64]);
  assert.deepEqual(at(82), ['shoot1',0]); // before the flag falls at 84
  assert.deepEqual(at(84), ['shoot1',2/64]);
  assert.equal(at(85)[0], 'idle');
  assert.deepEqual(at(75), ['reload',1/64]);
});

test('offline clips use recorded velocity and crouch, keep phase on seek and reject unsupported periods',()=>{
  const clips=new Map([['run_n_rifle',{duration:.75}],['walk_n_rifle',{duration:1}],
    ['crouch_n_rifle',{duration:.8}],['idle_rifle',{duration:1}]]);
  const stride=localStride(clips);
  // The parser derives velocity from the preceding pair, not the next one.
  const list=[100,200,80,80].map((vx,i)=>Object.freeze({tick:64+4*i,team:2,isAlive:true,
    x:i,y:0,z:0,vx,vy:0,duck:i>=2}));
  const at=(tick,key,rows=list,fn=stride)=>fn({tick,startTick:64,endTick:90,rate:64,
    samples:new Map([[1,rows]])},1,key,clips.get(key)?.duration);
  const expected=(4/64+4/64/.75)*.8;
  near(at(72,'crouch_n_rifle'),expected);
  near(at(68,'run_n_rifle'),4/64*.75);
  near(at(71,'run_n_rifle'),4/64*.75+3/64);
  near(at(72,'crouch_n_rifle'),expected);
  for(const patch of [{isAlive:false},{team:3},{x:999},{tick:40},{tick:68}]){
    const rows=[{...list[0],...patch},...list.slice(1)];
    assert.equal(at(64,'walk_n_rifle',rows),undefined);
    near(at(68,'run_n_rifle',rows),68/64%.75);
  }
  const gap=[list[0],{...list[1],tick:84},{...list[2],tick:88}];
  assert.equal(at(64,'walk_n_rifle',gap),undefined);
  near(at(84,'run_n_rifle',gap),84/64%.75);
  assert.equal(at(64,'walk_n_rifle',[{...list[0],vx:undefined},...list.slice(1)]),undefined);
  for(const key of ['run_s_rifle','idle_rifle'])assert.equal(at(68,key),undefined);
  assert.equal(at(68,'run_n_rifle',list,localStride(new Map())),undefined);
  clips.set('run_s_rifle',{duration:.8});
  assert.equal(at(68,'run_n_rifle',list,localStride(clips)),undefined);
});
