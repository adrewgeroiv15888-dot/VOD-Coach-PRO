import {AnimationMixer,Box3,DirectionalLight,Group,HemisphereLight,LoadingManager,PerspectiveCamera,Vector3} from 'three';
import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js';
import {clone} from 'three/examples/jsm/utils/SkeletonUtils.js';
import {sourceToThree,sourceViewDirection} from '../src/lib/renderer/coordinates.ts';
import {clipKey,movementClip} from '../src/lib/renderer/locomotion.ts';
import {plan,validated} from './assets.mjs';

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

export async function prepare(file,map,signal,progress){
  const files=await plan(file,map);
  const items=new Map(),status=[];
  const dispose=()=>{for(const asset of items.values())release(asset.scene);items.clear()};
  try{
    for(const part of files){
      signal.throwIfAborted();
      progress('Проверка · '+part.role);
      const {buffer,draws,materials}=await validated(part);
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
      if(part.role==='map'){
        let colored=0;
        asset.scene.traverse(o=>{if(o.isMesh&&o.material?.map&&o.geometry.attributes.uv)colored++});
        status.push(map+' · текстура и UV у '+colored+' из '+draws+' примитивов · '+materials+' материалов');
      }else{
        asset.clips=new Map(asset.animations.map(c=>[clipKey(c.name),c]));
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
    return {map,items,status:status.join(' · '),dispose};
  }catch(e){dispose();throw e}
}

export function world(scene){
  const group=new Group(),camera=new PerspectiveCamera(72,1,.04,1500);
  const sun=new DirectionalLight(0xffefd7,1.8);
  sun.position.set(45,90,25);
  const actors=new Map();
  let assets;
  function reset(){
    for(const a of actors.values()){
      a.mixer.stopAllAction();
      a.model.traverse(o=>o.skeleton?.dispose());
    }
    actors.clear();group.clear();scene.remove(group);assets=undefined;
  }
  function show(pack,points,mode,angle,seconds,aspect){
    if(assets!==pack){
      reset();assets=pack;
      group.add(pack.items.get('map').scene,new HemisphereLight(0xe4eeff,0xaa9882,2),sun);
      scene.add(group);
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
        model.scale.setScalar(template.scale);model.position.y=template.offset;
        body.add(model);group.add(body);
        actors.set(key,{model,body,mixer:new AnimationMixer(model)});
      }
      const actor=actors.get(key);
      actor.body.visible=true;
      sourceToThree(p.x,p.y,p.z,actor.body.position);
      actor.body.rotation.y=p.yaw*Math.PI/180;
      const keyName=movementClip(p.vx,p.vy,1,p.yaw,p.duck);
      const clip=template.clips.get(keyName);
      if(clip!==actor.clip){
        actor.mixer.stopAllAction();actor.clip=clip;
        if(clip)actor.mixer.clipAction(clip).play();
      }
      if(clip)actor.mixer.setTime(seconds%Math.max(clip.duration,.001));
      names.add(clip?(keyName.startsWith('run')?'бег':keyName.startsWith('idle')?'стойка':'движение'):'нет клипа');
    }
    const label=!focus?'Нет активной позиции · обзор':pov?'POV по данным глаз':mode==='pov'?'Нет позиции глаз · вид сзади':'Вид сзади';
    return {camera,label:label+' · '+[...names].join(', ')+' · движение оценено по DEM'};
  }
  return {show,reset};
}
