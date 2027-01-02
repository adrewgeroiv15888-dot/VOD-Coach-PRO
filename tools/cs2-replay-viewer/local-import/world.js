import {weapons,labels,glockAge} from './local-gear.mjs';
import {cacheMapShadow,clearMapShadow} from './map-shadow.mjs';
import {bakeMap} from './frame-work.mjs';
import {AnimationMixer,Box3,DirectionalLight,Group,HemisphereLight,LoadingManager,PerspectiveCamera,Quaternion,Vector3} from 'three';
import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js';
import {clone} from 'three/examples/jsm/utils/SkeletonUtils.js';
import {sourceToThree,sourceViewDirection} from '../src/lib/renderer/coordinates.ts';
import {agentStride,stridePeriods} from '../src/lib/renderer/agent-stride.ts';
import {clipKey,movementClip,gaitFor} from '../src/lib/renderer/locomotion.ts';
import {prepareMapDefaults} from '../src/lib/renderer/map-materials.ts';
import {plan,validated,shotRole} from './assets.mjs';

function release(root){
  const textures=new Set();
  root.traverse(o=>{
    o.skeleton?.dispose();
    o.geometry?.dispose();
    for(const m of [o.material].flat())if(m){
      for(const entry of Object.values(m))if(entry?.isTexture)textures.add(entry);
      m.dispose();
    }
  });
  for(const t of textures){t.dispose();t.image?.close?.()}
}

function rig(items,name){
  const arms=items.get(name+'_arms').scene,gun=items.get(name).scene;
  const {names,frame}=items.get(name+'_idle');
  const socket=arms.getObjectByName('wpn'),origin=gun.getObjectByName('weapon');
  const bones=names.map(n=>arms.getObjectByName(n));
  if(!socket||!origin||bones.some(b=>!b))return;
  bones.forEach((b,i)=>{
    b.position.fromArray(frame,i*7).multiplyScalar(.0254);
    b.quaternion.fromArray(frame,i*7+3).normalize();
  });
  origin.position.setScalar(0);origin.quaternion.identity();
  socket.add(gun);
  const root=new Group();
  root.add(arms);root.quaternion.set(-.5,.5,.5,.5);root.position.set(.022,-.014,0);
  const hd=gun.children.some(node=>node.name.endsWith('body_hd'));
  root.traverse(o=>{
    o.layers.set(1);
    if(o.isMesh){o.frustumCulled=false;if(hd&&o.name.endsWith('body_legacy'))o.visible=false}
  });
  const clip=name==='pist_glock18'&&items.get(shotRole);
  // GLTFLoader may rename duplicate nodes. Require a unique raw mapping too.
  const unique=(role,n)=>items.get(role).parser.json.nodes.filter(node=>node.name===n).length===1;
  if(clip&&clip.frames[0].length===frame.length&&names.includes('wpn')&&
      unique(name,'weapon')&&names.every(n=>unique(name+'_arms',n))){
    const position=new Vector3(),rotation=new Quaternion();
    root.sampleShot=(motion,id)=>{
      const age=glockAge(motion,id,clip.duration);
      const cursor=age===undefined?0:age*(clip.frames.length-1)/clip.duration;
      const index=Math.floor(cursor),blend=cursor-index;
      const a=age===undefined?frame:clip.frames[index],b=clip.frames[index+1];
      bones.forEach((bone,i)=>{
        const offset=i*7;
        bone.position.fromArray(a,offset);
        bone.quaternion.fromArray(a,offset+3).normalize();
        if(blend&&b){
          bone.position.lerp(position.fromArray(b,offset),blend);
          bone.quaternion.slerp(rotation.fromArray(b,offset+3).normalize(),blend);
        }
        bone.position.multiplyScalar(.0254);
      });
      return age!==undefined;
    };
  }
  return root;
}

export async function prepare(file,map,signal,progress,gear){
  const files=await plan(file,map);
  const items=new Map(),status=[],rigs=new Map();
  let pixels=0,geometry=0,vertices=0,models=0;
  function dispose(){
    for(const [role,asset] of items){
      if(!asset.scene||rigs.has(weapons.indexOf(role)))continue; // gun attached to arms
      release(asset.scene);
    }
    rigs.clear();items.clear();
  }
  try{
    for(const part of files){
      signal.throwIfAborted();
      progress('Проверка · '+part.role);
      const contents=await validated(part);
      const idx=weapons.findIndex(n=>n&&part.role.startsWith(n));
      if(idx>0&&!gear?.has(idx))continue;
      if(part.role===shotRole||part.role.endsWith('_pcm_v1')||part.role.endsWith('_idle')){items.set(part.role,contents);continue}
      const {buffer,draws,materials}=contents;
      // Preserve the previous aggregate ceiling of six non-map GLBs.
      if(part.role!=='map'){
        geometry+=contents.total;vertices+=contents.vertices;models+=draws;
        if(geometry>6*48*1048576||vertices>6000000||models>6*256)throw Error('Лимит моделей');
      }
      pixels+=contents.pixels;
      if(pixels>192*1048576)throw Error('Лимит текстур');
      signal.throwIfAborted();
      const manager=new LoadingManager();
      let missing=false;
      manager.setURLModifier(url=>{
        if(!url.startsWith('blob:'))throw Error('Внешний ресурс запрещён');
        return url;
      });
      manager.onError=()=>{missing=true};
      progress('Загрузка · '+part.role);
      const asset=await new GLTFLoader(manager).parseAsync(buffer,'');
      items.set(part.role,asset);
      if(missing)throw Error('Не удалось декодировать текстуры');
      if(idx>0)continue;
      if(part.role==='map'){
        if(prepareMapDefaults(asset.scene,asset.parser))status.push('Есть поверхности без материала');
        let colored=0;
        asset.scene.traverse(o=>{if(o.isMesh&&o.material?.map&&o.geometry.attributes.uv)colored++});
        status.push(map+' · текстура и UV у '+colored+' из '+draws+' примитивов · '+materials+' материалов');
      }else{
        asset.clips=new Map(asset.animations.map(c=>[clipKey(c.name),c]));
        asset.stride=localStride(asset.clips);
        asset.scene.traverse(o=>{if(/first.?person|view.?model|defuse.?kit/i.test(o.name))o.visible=false});
        const bounds=new Box3().setFromObject(asset.scene);
        const height=bounds.max.y-bounds.min.y;
        if(!Number.isFinite(height)||height<=.1)throw Error('Недопустимый размер модели');
        asset.scale=1.78/height;
        asset.offset=-bounds.min.y*asset.scale;
        status.push(part.role.toUpperCase()+' · '+asset.clips.size+' клипов');
      }
    }
    signal.throwIfAborted();
    for(const side of ['ct','t'])if(!items.has(side))status.push(side.toUpperCase()+' · нет модели');
    if(!gear)status.push('ZQ2 без сведений об оружии · руки недоступны');
    else for(let i=1;i<weapons.length;i++){
      if(!gear.has(i))continue;
      const name=weapons[i],root=items.has(name)&&rig(items,name);
      if(root)rigs.set(i,root);
      status.push(labels[i]+(root?.sampleShot?' · поза покоя и выстрел':root?' · поза покоя':' · нет совместимых рук'));
    }
    return {map,items,rigs,status:status.join(' · '),dispose};
  }catch(e){dispose();throw e}
}

export function world(scene){
  const group=new Group(),camera=new PerspectiveCamera(72,1,.04,1500);
  const lens=new PerspectiveCamera(56,1,.001,10);
  lens.layers.set(1);
  const sun=new DirectionalLight(0xffefd7,1.8);
  sun.position.set(45,90,25);
  const actors=new Map();
  let assets,shaded=false;
  function reset(){
    for(const a of actors.values()){
      a.mixer.stopAllAction();
      a.model.traverse(o=>o.skeleton?.dispose());
    }
    if(shaded)clearMapShadow(sun);
    shaded=false;
    actors.clear();group.clear();scene.remove(group);assets=undefined;
  }
  function show(pack,points,mode,angle,seconds,aspect,motion){
    if(assets!==pack){
      reset();assets=pack;
      const ambient=new HemisphereLight(0xe4eeff,0xaa9882,2);
      ambient.layers.enable(1);sun.layers.enable(1);
      group.add(pack.items.get('map').scene,ambient,sun,...pack.rigs.values());
      scene.add(group);
      const map=pack.items.get('map').scene;
      bakeMap(map);
    }
    if(shaded!==!!motion?.shadows){
      shaded=!!motion?.shadows;
      if(shaded)cacheMapShadow(sun,pack.items.get('map').scene);
      else clearMapShadow(sun);
    }
    camera.aspect=aspect;camera.updateProjectionMatrix();
    const focus=points.find(p=>p.selected);
    const pov=mode==='pov'&&focus?.eye;
    const target=focus?sourceToThree(focus.x,focus.y,focus.z):null;
    if(pov){
      sourceToThree(...focus.eye,camera.position);
      camera.lookAt(sourceViewDirection(focus.yaw,focus.pitch).add(camera.position));
    }else if(target){
      target.y+=1.35;
      camera.position.copy(target).addScaledVector(sourceViewDirection(focus.yaw+angle*180/Math.PI,0),-4.5);
      camera.position.y+=1.7;camera.lookAt(target);
    }else{
      const p=points[0];
      const center=p?sourceToThree(p.x,p.y,p.z):new Vector3();
      camera.position.copy(center).add(new Vector3(0,40,18));camera.lookAt(center);
    }
    const names=new Set();
    const active=new Set(points.map(p=>p.id*4+p.team));
    for(const [id,actor] of actors){
      actor.body.visible=false;
      if(!active.has(id)&&actors.size+active.size>24){
        actor.mixer.stopAllAction();
        actor.model.traverse(o=>o.skeleton?.dispose());
        group.remove(actor.body);actors.delete(id);
      }
    }
    for(const p of points){
      if(pov&&p.selected)continue;
      const template=assets.items.get(p.team===3?'ct':'t');
      if(!template)continue;
      const key=p.id*4+p.team;
      if(!actors.has(key)){
        if(actors.size>=24){names.add('лимит моделей · см. радар');continue}
        const model=clone(template.scene),body=new Group();
        model.traverse(o=>{if(o.isMesh)o.receiveShadow=true});
        model.scale.setScalar(template.scale);model.position.y=template.offset;
        body.add(model);group.add(body);
        actors.set(key,{model,body,mixer:new AnimationMixer(model)});
      }
      const actor=actors.get(key);
      motion?.sample?.observeBody(actor.body);
      actor.body.visible=true;
      sourceToThree(p.x,p.y,p.z,actor.body.position);
      actor.body.rotation.y=p.yaw*Math.PI/180;
      const keyName=movementClip(p.vx,p.vy,1,p.yaw,p.duck);
      const clip=template.clips.get(keyName);
      if(clip!==actor.clip){
        actor.mixer.stopAllAction();actor.clip=clip;
        if(clip)actor.mixer.clipAction(clip).play();
      }
      if(clip){
        const time=template.stride(motion,p.id,keyName,clip.duration);
        actor.mixer.setTime(time??(seconds%Math.max(clip.duration,.001)));
      }
      names.add(clip?(keyName.startsWith('run')?'бег':keyName.startsWith('idle')?'стойка':'движение'):'нет клипа');
    }
    const label=!focus?'Нет активной позиции · обзор':pov?'POV по данным глаз':mode==='pov'?'Нет позиции глаз · вид сзади':'Вид сзади';
    const hands=!!pov&&assets.rigs.has(focus.gear);
    for(const [id,root] of assets.rigs)root.visible=hands&&id===focus.gear;
    lens.aspect=aspect;
    lens.fov=360/Math.PI*Math.atan(Math.tan(28*Math.PI/180)*Math.min(1,(16/9)/aspect));
    lens.updateProjectionMatrix();
    const shooting=hands&&assets.rigs.get(focus.gear).sampleShot?.(motion,focus.id);
    const weapon=pov&&labels[focus.gear];
    const detail=weapon?' · '+weapon+(shooting?' · одиночный выстрел':hands?' · статичная поза':' · нет совместимых рук')+
      (focus.gear===4?' · состояние глушителя неизвестно':''):' · без рук';
    return {measuredMode:!focus||mode==='pov'&&!pov?'free':pov?'player':'follow',camera,overlay:hands?lens:null,label:[label+(pov?detail:''),...names,...(shaded?[sun.castShadow?'тени карты приблизительные':'тени недоступны']:[]),'движение оценено по DEM'].join(' · ')};
  }
  return {show,reset,sun};
}

// One template per side, one sample list per player and round. Weak keys let
// old rounds go. No ground flag in this projection: horizontal estimate only.
export function localStride(clips){
  const periods=stridePeriods(clips),cache=new WeakMap();
  function recordedGait(f){
    if(!Number.isFinite(f.vx)||!Number.isFinite(f.vy))return '';
    return gaitFor(Math.hypot(f.vx,f.vy),f.duck);
  }
  return (motion,id,key,duration)=>{
    const gait=key.split('_',1)[0];
    if(!motion||clips.get(key)?.duration!==duration||!(duration>0)||periods.get(gait)!==duration)return;
    const {samples,rate,startTick,endTick,tick}=motion;
    const list=samples.get(id);
    if(!list||!(rate>0)||tick<startTick||tick>endTick)return;
    let stride=cache.get(list);
    if(!stride){
      stride=agentStride(list,rate,{startTick,endTick},periods,recordedGait);
      cache.set(list,stride);
    }
    return stride.timeAt(tick,duration);
  };
}
