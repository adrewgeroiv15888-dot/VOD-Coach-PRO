import {smokeBadge} from './smoke-centers.mjs';
// View coordinates and marker sizes are in CSS pixels. Only the backing
// bitmap depends on DPR. The camera centre stays in recorded world units.
const levels=[1,1.5,2,3,4],radius=11;
const clamp=(value,min,max)=>Math.max(min,Math.min(value,max));

export function viewport(bounds,width,height,level=0,center){
  const {left,right,top,bottom}=bounds;
  level=clamp(level,0,levels.length-1);
  const w=Math.max(1,width-50),h=Math.max(1,height-50);
  const scale=levels[level]*Math.min(w/Math.max(1,right-left),h/Math.max(1,top-bottom));
  function axis(lo,hi,span,value){
    const half=span/(2*scale);
    if(value==null||hi-lo<=2*half)return (lo+hi)/2;
    return clamp(value,lo+half,hi-half);
  }
  const x=axis(left,right,w,center?.x),y=axis(bottom,top,h,center?.y);
  return {width,height,level,x,y,scale,
    project:p=>({x:width/2+(p.x-x)*scale,y:height/2-(p.y-y)*scale}),
    pan:(dx,dy)=>({x:x-dx/scale,y:y+dy/scale})
  };
}

export function pointer(view,rect,event){
  return {x:(event.clientX-rect.left)*view.width/rect.width,
    y:(event.clientY-rect.top)*view.height/rect.height};
}

export function pick(markers,{x,y}){
  let id=null;
  for(const m of markers){
    if(Math.hypot(x-m.x,y-m.y)<=radius){
      if(id!==null)return null;
      id=m.id;
    }
  }
  return id;
}

export function mountScheme(canvas,el,who,redraw){
  const ctx=canvas.getContext('2d');
  let view,center,focus,drag,level=0,markers=[];
  function reset(){
    level=0;center=drag=null;
  }
  function zoom(step){
    if(!view)return;
    const next=clamp(level+step,0,levels.length-1);
    if(next===level)return;
    // Keep the selected marker under the same screen point when possible.
    const anchor=markers.find(m=>m.selected);
    if(anchor){
      const factor=1-levels[level]/levels[next];
      center=view.pan((view.width/2-anchor.x)*factor,(view.height/2-anchor.y)*factor);
    }
    level=next;
    redraw();
  }
  el('zoomIn').onclick=()=>zoom(1);
  el('zoomOut').onclick=()=>zoom(-1);
  el('resetView').onclick=()=>{reset();redraw()};
  el('centerPlayer').onclick=()=>{if(view&&level&&focus){center=focus;redraw()}};
  canvas.onkeydown=e=>{
    if(!view||!level||e.ctrlKey||e.altKey||e.metaKey)return;
    const delta={ArrowLeft:[48,0],ArrowRight:[-48,0],ArrowUp:[0,48],ArrowDown:[0,-48]}[e.key];
    if(delta)center=view.pan(...delta);
    else if(e.key==='Home')reset();
    else return;
    e.preventDefault();redraw();
  };
  const position=e=>pointer(view,canvas.getBoundingClientRect(),e);
  canvas.onpointerdown=e=>{
    if(!view||!e.isPrimary||e.button!==0)return;
    const start=position(e);
    drag={pointer:e.pointerId,start,view,id:pick(markers,start)};
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove=e=>{
    if(!drag||drag.pointer!==e.pointerId)return;
    const p=position(e),dx=p.x-drag.start.x,dy=p.y-drag.start.y;
    if(!drag.moved&&Math.hypot(dx,dy)<4)return;
    drag.moved=true;
    if(level){center=drag.view.pan(dx,dy);redraw()}
  };
  canvas.onlostpointercapture=canvas.onpointercancel=e=>{
    if(drag?.pointer===e.pointerId)drag=null;
  };
  canvas.onpointerup=e=>{
    if(!drag||drag.pointer!==e.pointerId)return;
    const {id,moved,start}=drag,p=position(e);
    drag=null;
    // Playback may have advanced between press and release.
    if(moved||id===null||Math.hypot(p.x-start.x,p.y-start.y)>=4||pick(markers,p)!==id)return;
    who.value=String(id);who.dispatchEvent(new Event('change'));
  };

  function paint(model,points,active,radar,cross,smokes,fires){
    const width=canvas.clientWidth,height=canvas.clientHeight;
    const dpr=active?canvas.ownerDocument.defaultView.devicePixelRatio||1:1;
    const w=Math.round(width*dpr),h=Math.round(height*dpr);
    if(canvas.width!==w)canvas.width=w;
    if(canvas.height!==h)canvas.height=h;
    markers=[];
    if(!active||!w||!h){drag=view=null;canvas.tabIndex=-1;canvas.classList.remove('zoomed')}
    if(!w||!h)return;
    const bounds=radar?.bounds??model;
    const frame=viewport(bounds,width,height,active?level:0,active?center:null);
    if(active){
      const previous=canvas.ownerDocument.activeElement;
      if(view?.level!==level){
        canvas.tabIndex=level?0:-1;
        canvas.classList.toggle('zoomed',level>0);
        el('zoomLevel').textContent=String(levels[level]).replace('.',',')+'×';
        el('zoomOut').disabled=el('resetView').disabled=!level;
        el('zoomIn').disabled=level===levels.length-1;
      }
      view=frame;
      center={x:view.x,y:view.y};
      focus=points.find(p=>p.selected);
      const disabled=!level||!focus;
      if(el('centerPlayer').disabled!==disabled)el('centerPlayer').disabled=disabled;
      // Keep keyboard navigation inside the scheme when a limit disables its button.
      if(previous?.disabled&&el('schemeTools').contains(previous)){
        (level?canvas:el('zoomIn')).focus({preventScroll:true});
      }
    }
    ctx.setTransform(w/width,0,0,h/height,0,0);
    ctx.clearRect(0,0,width,height);
    if(radar){
      const origin=frame.project({x:bounds.left,y:bounds.top});
      const size=(bounds.right-bounds.left)*frame.scale;
      ctx.drawImage(radar.image,origin.x,origin.y,size,size);
    }
    // Only draw confirmed points provided by the roster. Paint selection last.
    for(const p of points){
      const {x,y}=frame.project(p);
      if(!(x>=0&&x<=width&&y>=0&&y<=height))continue;
      markers.push({id:p.id,team:p.team,selected:p.selected,x,y});
    }
    // A fixed-size flame pin, never an area of effect. Players draw last.
    if(fires?.length){
      ctx.save();
      for(const point of fires){
        if(point.cells){
          ctx.fillStyle='#ff782e';ctx.strokeStyle='#421c0a';ctx.lineWidth=1;
          for(const cell of point.cells){
            const {x,y}=frame.project(cell);
            ctx.beginPath();ctx.arc(x,y,active?2.6:1.6,0,2*Math.PI);ctx.fill();ctx.stroke();
          }
          continue;
        }
        const {x,y}=frame.project(point);
        ctx.save();ctx.translate(x,y);if(!active)ctx.scale(.75,.75);
        ctx.beginPath();ctx.moveTo(0,5);
        ctx.bezierCurveTo(-10,4,-8,-5,-4,-9);
        ctx.lineTo(-3,-5);ctx.quadraticCurveTo(1,-10,-1,-15);
        ctx.bezierCurveTo(7,-10,11,4,0,5);
        ctx.fillStyle='#ff782e';ctx.fill();ctx.lineWidth=2;ctx.strokeStyle='#11151a';ctx.stroke();
        ctx.beginPath();ctx.arc(0,0,3,0,Math.PI*2);ctx.fillStyle='#fff0ac';ctx.fill();
        ctx.restore();
      }
      ctx.restore();
    }
    if(smokes?.length){
      const size=active?40:32;
      for(const point of smokes){
        const {x,y}=frame.project(point);
        // Only the caption can change sides. Keep the dot and all hit
        // targets fixed, and give player numbers priority in a crowd.
        const clearance=cy=>{
          let gap=Math.min(radius,cy-size/5,height-cy-size/5);
          for(const m of markers){
            const dx=Math.abs(m.x-x)-size/2,dy=Math.abs(m.y-cy)-size/5;
            gap=Math.min(gap,Math.max(dx,dy));
          }
          return gap;
        };
        const below=clearance(y+size*.28)>clearance(y-size*.28);
        ctx.drawImage(smokeBadge(below),x-size/2,y-size/2,size,size);
      }
    }
    // An event XY is not a player hit target or a sampled pose.
    if(radar&&cross){
      const {x,y}=frame.project(cross);
      ctx.beginPath();ctx.moveTo(x-7,y-7);ctx.lineTo(x+7,y+7);
      ctx.moveTo(x-7,y+7);ctx.lineTo(x+7,y-7);
      ctx.strokeStyle='#11151a';ctx.lineWidth=6;ctx.stroke();
      ctx.strokeStyle='#fff';ctx.lineWidth=3;ctx.stroke();
    }
    if(active)markers.sort((a,b)=>Number(a.selected)-Number(b.selected));
    for(const {x,y,id,team,selected} of markers){
      ctx.fillStyle=team===2?'#ffaa55':'#5eaaff';
      ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.fill();
      if(selected){ctx.strokeStyle='white';ctx.lineWidth=2;ctx.stroke()}
      ctx.fillStyle='#11151a';ctx.font='bold 13px system-ui';ctx.textAlign='center';ctx.fillText(id,x,y+4);
    }
  }
  return {reset,paint};
}
