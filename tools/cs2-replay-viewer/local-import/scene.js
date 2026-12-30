import {world} from './world.js';
import {WebGLRenderer,Scene,OrthographicCamera,GridHelper,ConeGeometry,MeshBasicMaterial,Mesh} from 'three';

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
  const draw=(model,points,angle,pack,mode,seconds)=>{

    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(!w||!h)return;
    if(canvas.width!==w||canvas.height!==h)renderer.setSize(w,h,false);
    grid.visible=!pack;
    if(pack){
      for(const m of markers)m.visible=false;
      const view=level.show(pack,points,mode,angle,seconds,w/h);
      renderer.render(scene,view.camera);
      if(view.overlay){
        renderer.autoClear=false;
        try{renderer.clearDepth();renderer.render(scene,view.overlay)}
        finally{renderer.autoClear=true}
      }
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
  draw.reset=level.reset;
  return draw;
}
