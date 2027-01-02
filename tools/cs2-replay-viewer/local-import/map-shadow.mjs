import {Vector3} from 'three';
import {fitMapShadow,mapShadowBounds} from '../src/lib/renderer/static-world.ts';

// Only the immutable, already transformed ZQA map belongs in this pass.
// Keep the local viewer's light direction even for off-origin maps.
const direction=new Vector3(45,90,25).normalize();
export function cacheMapShadow(sun,map){
  const bounds=mapShadowBounds(map);
  if(bounds.isEmpty()||!Number.isFinite(bounds.getSize(new Vector3()).length()))return;
  map.traverseVisible(node=>{if(node.isMesh)node.receiveShadow=true});
  sun.castShadow=true;
  sun.shadow.autoUpdate=false;
  sun.shadow.mapSize.set(2048,2048);
  sun.shadow.bias=-.00015;
  sun.shadow.normalBias=.025;
  fitMapShadow(sun,bounds,direction);
}

export function clearMapShadow(sun){
  sun.castShadow=false;
  sun.shadow.dispose();
  sun.shadow.map=null;
  sun.shadow.needsUpdate=false;
  sun.target.position.set(0,0,0);
  sun.target.updateMatrixWorld();
  sun.position.set(45,90,25);
}
