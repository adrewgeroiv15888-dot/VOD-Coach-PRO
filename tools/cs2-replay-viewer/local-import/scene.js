import {CameraSample} from '../src/lib/renderer/camera-sample.ts';
import {smokeBadge,maxActive} from './smoke-centers.mjs';
import {sourceToThree} from '../src/lib/renderer/coordinates.ts';
import {BufferGeometry,BufferAttribute,Points,PointsMaterial,CanvasTexture,SRGBColorSpace,Matrix4,Vector3} from 'three';
import {FireClusters} from '../src/lib/renderer/fire-surface.ts';
import {world} from './world.js';
import {PCFSoftShadowMap,WebGLRenderer,Scene,OrthographicCamera,GridHelper,ConeGeometry,MeshBasicMaterial,Mesh} from 'three';

// An original coordinate diagram, without invented map geometry or game assets.
export function diagram(canvas){
  const renderer=new WebGLRenderer({canvas,antialias:true});
  renderer.setClearColor(0x11151a);
  const scene=new Scene(),camera=new OrthographicCamera(-1,1,1,-1,1,1e7);
  const grid=new GridHelper(1,20,0x69768b,0x314155);
  scene.add(grid);
  const geometry=new ConeGeometry(1,2,12);
  const colors=[0xffaa55,0x5eaaff,0xffffff].map(color=>new MeshBasicMaterial({color}));
  const markers=[];
  const level=world(scene);
  // One reusable point batch, depth tested against the map. No cloud
  // geometry, world-space radius or extra render pass.
  let labels;
  const position=new Vector3();
  function showSmoke(rows,pack){
    if(!rows?.length){
      if(labels)labels.visible=false;
      return;
    }
    if(!labels){
      const texture=new CanvasTexture(smokeBadge());
      texture.colorSpace=SRGBColorSpace;
      const buffer=new BufferGeometry();
      buffer.setAttribute('position',new BufferAttribute(new Float32Array(maxActive*3),3));
      labels=new Points(buffer,new PointsMaterial({map:texture,size:40,sizeAttenuation:false,
        transparent:true,depthWrite:false,toneMapped:false}));
      labels.frustumCulled=false;scene.add(labels);
    }
    labels.visible=true;
    const attr=labels.geometry.attributes.position;
    rows.forEach(({x,y,z},i)=>{
      if(pack)sourceToThree(x,y,z,position);
      else position.set(x,z,-y);
      attr.setXYZ(i,position.x,position.y,position.z);
    });
    attr.needsUpdate=true;
    labels.geometry.setDrawRange(0,rows.length);
  }
  // Reuse the viewer's low translucent clusters as a center marker. No
  // ground projection, terrain fit, light, damage radius or wall clock.
  const flames=[],matrix=new Matrix4(),offset=new Vector3();
  function place(point,pack,target){
    if(pack)sourceToThree(point.x,point.y,point.z,target);
    else target.set(point.x,point.z,-point.y);
  }
  function showFire(rows,pack,seconds,rate,scale){
    const count=rows?.length??0;
    for(let i=count;i<flames.length;i++)flames[i].visible=false;
    for(let i=0;i<count;i++){
      if(!flames[i]){
        const mesh=new FireClusters(1);
        mesh.rotation.x=-Math.PI/2;
        mesh.userData.center=mesh.instanceMatrix.array.slice();
        scene.add(mesh);flames.push(mesh);
      }
      const mesh=flames[i],p=rows[i];
      mesh.visible=true;
      place(p,pack,mesh.position);
      // One instanced draw per effect. The existing mesh rotates local +Z
      // to world +Y. Position each glyph exactly, without spreading a disk.
      mesh.frustumCulled=!p.cells;
      if(p.cells){
        mesh.scale.setScalar(1);
        mesh.count=p.cells.length;
        for(let j=0;j<mesh.count;j++){
          place(p.cells[j],pack,offset);
          offset.sub(mesh.position);
          matrix.makeScale(.15*scale,.15*scale,.36*scale);
          matrix.setPosition(offset.x,-offset.z,offset.y);
          mesh.setMatrixAt(j,matrix);
        }
        mesh.instanceMatrix.needsUpdate=true;
      }else{
        mesh.scale.setScalar(scale);
        if(mesh.count!==mesh.instanceMatrix.count){
          mesh.count=mesh.instanceMatrix.count;
          mesh.instanceMatrix.array.set(mesh.userData.center);
          mesh.instanceMatrix.needsUpdate=true;
        }
      }
      mesh.update(seconds-p.detonationTick/rate,Math.min(1,(p.fadeTick/rate-seconds)*5));
    }
  }
  const draw=(model,points,angle,pack,mode,seconds,smokes,fires,motion)=>{

    const sample=motion?.sample;
    const start=sample?performance.now():0;
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(!w||!h){sample?.split('скрыто');return}
    if(canvas.width!==w||canvas.height!==h)renderer.setSize(w,h,false);
    showSmoke(smokes,pack);
    grid.visible=!pack;
    renderer.shadowMap.enabled=!!pack&&!!motion?.shadows;
    if(pack){
      for(const m of markers)m.visible=false;
      showFire(fires,true,seconds,model.rate,1);
      const view=level.show(pack,points,mode,angle,seconds,w/h,motion);
      renderer.shadowMap.type=PCFSoftShadowMap;
      renderer.shadowMap.autoUpdate=false;
      renderer.shadowMap.needsUpdate=level.sun.shadow.needsUpdate;
      sample?.begin(view.measuredMode,w,h,false,motion.speed);
      const submit=sample?performance.now():0;
      let calls=0;
      try{
        renderer.render(scene,view.camera);
        if(sample)calls=renderer.info.render.calls;
        if(view.overlay){
          renderer.autoClear=false;
          try{renderer.clearDepth();renderer.render(scene,view.overlay)}
          finally{renderer.autoClear=true}
          // Three resets the draw counter for each pass, including POV hands.
          if(sample)calls+=renderer.info.render.calls;
        }
      }finally{sample?.end()}
      sample?.record(start,submit-start,performance.now()-submit,calls);
      return view.label;
    }
    const {left,right,top,bottom,low,high}=model;
    const size=Math.max(100,Math.hypot(right-left,top-bottom,high-low));
    const radius=size*.57;
    const x=(left+right)/2,z=-(top+bottom)/2,y=(low+high)/2;
    grid.scale.setScalar(size);grid.position.set(x,low,z);
    camera.position.set(x+Math.sin(angle)*size,y+size,z+Math.cos(angle)*size);
    camera.lookAt(x,y,z);
    camera.top=radius*Math.max(1,h/w);camera.bottom=-camera.top;
    camera.right=radius*Math.max(1,w/h);camera.left=-camera.right;
    camera.updateProjectionMatrix();
    showFire(fires,false,seconds,model.rate,32*camera.top/h);
    for(const marker of markers)marker.visible=false;
    points.forEach((p,i)=>{
      if(!markers[i]){markers[i]=new Mesh(geometry,colors[0]);scene.add(markers[i])}
      const m=markers[i];
      m.visible=true;m.material=colors[p.selected?2:p.team-2];
      const s=size*(p.selected ? .023 : .014);
      m.scale.set(s,s*1.6,s);m.position.set(p.x,p.z+s*1.6,-p.y);
    });
    renderer.render(scene,camera);
  };
  draw.measure=done=>{
    const label=level.sun.castShadow?'Тени карты включены':'Тени карты выключены';
    const sample=new CameraSample(renderer.getContext(),text=>done(label+'\n'+text),true);
    sample.observe(level.sun.shadow,[]);
    return sample;
  };
  draw.reset=level.reset;
  return draw;
}
