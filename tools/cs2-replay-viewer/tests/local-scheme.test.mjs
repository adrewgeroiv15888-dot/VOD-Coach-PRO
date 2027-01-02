import assert from 'node:assert/strict';
import test from 'node:test';
import {mountScheme,pick,pointer,viewport} from '../local-import/scheme.mjs';
import {roundRoster} from '../local-import/roster.mjs';

const bounds={left:-200,right:600,bottom:-300,top:500};
test('fit, bounded pan, zoom limits and resize keep a centre in world coordinates',()=>{
  for(const [w,h] of [[480,369],[760,518],[320,600]]){
    const fit=viewport(bounds,w,h,-1,{x:900,y:-400});
    assert.deepEqual(fit.project({x:200,y:100}),{x:w/2,y:h/2});
    assert.equal(fit.level,0);
    const zoom=viewport(bounds,w,h,99,fit);
    assert.equal(zoom.scale,4*fit.scale);
    const edge=viewport(bounds,w,h,4,zoom.pan(1e6,-1e6));
    const pos=edge.project({x:bounds.left,y:bounds.bottom});
    assert.ok(Math.abs(pos.x-25)<1e-6&&Math.abs(pos.y-h+25)<1e-6);
    const shifted=viewport(bounds,w,h,4,zoom.pan(20,-20));
    const resize=viewport(bounds,w+50,h+50,4,shifted);
    assert.deepEqual(resize.project(shifted),{x:w/2+25,y:h/2+25});
  }
});

test('selection requires a unique hit inside a fixed CSS radius, even with a scaled canvas',()=>{
  const view=viewport(bounds,480,368);
  const rect={left:30.5,top:105.5,width:720,height:736};
  const a={id:1,x:240,y:184},b={...a,id:2};
  const event={clientX:390.5,clientY:473.5};
  const hit=pointer(view,rect,event);
  assert.equal(pick([a],hit),1);
  assert.equal(pick([a,b],hit),null);
  assert.equal(pick([a,{...b,x:249}],hit),null);
  assert.equal(pick([a],{...hit,x:251}),1);
  assert.equal(pick([a],{...hit,x:252}),null);
  assert.equal(pick([],hit),null);
});

function setup(dpr){
  const buttons={},el=id=>buttons[id]??={};
  const arcs=[],ctx={
    setTransform(x,b,c,y){this.ratio=[x,y]},clearRect(){arcs.length=0},
    beginPath(){},arc(x,y,r){arcs.push({x,y,r})},stroke(){},fill(){},fillText(){}
  };
  const canvas={
    ownerDocument:{defaultView:{devicePixelRatio:dpr}},clientWidth:480,clientHeight:368,getContext:()=>ctx,classList:{toggle(){},remove(){}},
    setPointerCapture(){},getBoundingClientRect:()=>({left:0,top:0,width:480,height:368})
  };
  const who={value:'2',dispatchEvent(){this.changed=true}};
  const paint=(data=points,active=true,radar,cross)=>scheme.paint(bounds,data,active,radar,cross);
  const points=[{x:200,y:100,id:1,team:3}];
  const scheme=mountScheme(canvas,el,who,()=>paint());
  const press=(type,x=240,y=184)=>canvas['onpointer'+type]({clientX:x,clientY:y,isPrimary:true,pointerId:1,button:0});
  paint();
  return {el,canvas,who,paint,arcs,ctx,press,points};
}

test('DPR changes the backing bitmap, never the marker or its hit region',()=>{
  for(const dpr of [1,1.25,2]){
    const {el,canvas,who,paint,arcs,press,ctx}=setup(dpr);
    assert.deepEqual(ctx.ratio,[dpr,dpr]);
    assert.deepEqual([canvas.width,canvas.height],[480*dpr,368*dpr]);
    for(let i=0;i<6;i++)el('zoomIn').onclick();
    assert.ok(el('zoomIn').disabled);
    assert.equal(el('zoomLevel').textContent,'4×');
    assert.deepEqual(arcs,[{x:240,y:184,r:11}]);
    press('down',250);press('up',250);
    assert.equal(who.value,'1');
    canvas.clientWidth=720;paint();
    assert.deepEqual(arcs,[{x:360,y:184,r:11}]);
    el('resetView').onclick();
    assert.ok(el('zoomOut').disabled);
    assert.equal(el('zoomLevel').textContent,'1×');
  }
});

test('no selection after a drag, a frame change under the pointer or a switch to the 3D inset',()=>{
  const {el,press,points,paint,who,canvas,arcs}=setup(1);
  el('zoomIn').onclick();el('zoomIn').onclick();
  press('down');press('move',280);press('up',280);
  assert.equal(arcs[0].x,280);
  canvas.onkeydown({key:'Home',preventDefault(){}});
  assert.equal(arcs[0].x,240);
  press('down');paint([{...points[0],id:3}]);press('up');
  paint(points,false);press('down');press('up');
  assert.equal(who.changed,undefined);
});

test('a missing, stale or event-confirmed dead marker cannot be picked after a seek',()=>{
  const {paint,points,press,who}=setup(1);
  const round={Start:1,End:160,conflicts:new Set(),roster:new Map([[1,3]])};
  const frames=[10,100,104].map(tick=>({tick,team:3,isAlive:tick!==104}));
  const [row]=roundRoster(round,new Map([[1,frames]]),[{}],[{tick:102,victim:1}],64,true);
  for(const tick of [1,27,102,104,101]){
    paint(row.at(tick)?.alive?points:[]);
    press('down');press('up');
    assert.equal(who.value,tick===101?'1':'2');
  }
});

test('zoom anchors the selected position without changing source coordinates or following another slot',()=>{
  const {el,points,arcs,paint,canvas,press,who}=setup(2);
  points[0]=Object.freeze({...points[0],x:250,y:80,selected:true});
  paint();
  const a=arcs[0];
  for(let i=0;i<4;i++){
    el('zoomIn').onclick();
    assert.ok(Math.hypot(arcs[0].x-a.x,arcs[0].y-a.y)<1e-6);
  }
  el('centerPlayer').onclick();
  assert.deepEqual(arcs[0],{x:240,y:184,r:11});
  canvas.onkeydown({key:'ArrowRight',preventDefault(){}});
  assert.equal(arcs[0].x,192);
  paint([{id:3,x:-200,y:-300,team:2}]);
  assert.equal(arcs.length,0);
  assert.ok(el('centerPlayer').disabled);
  press('down',192);press('up',192);
  assert.equal(who.changed,undefined);
  paint();
  assert.equal(arcs[0].x,192);
});

test('the radar and selected hit target share one transform at both zoom levels',()=>{
  const {paint,el,ctx,arcs,press,who}=setup(2);
  const image={},layer={image,bounds:{left:-3230,top:1713,right:1890,bottom:-3407}};
  const points=[{id:1,x:-1230,y:-1287,selected:true,team:3}];
  let box;
  ctx.drawImage=(bitmap,...rect)=>{assert.equal(bitmap,image);box=rect};
  for(let step=0;step<2;step++){
    if(step)el('zoomIn').onclick();
    paint(points,true,layer);
    const [x,y,w,h]=box;
    const px=x+400*w/1024,py=y+600*h/1024;
    assert.ok(Math.hypot(arcs[0].x-px,arcs[0].y-py)<1e-9);
    press('down',px,py);press('up',px,py);
    assert.equal(who.value,'1');
    who.value='2';
    const strokes=[];
    ctx.moveTo=(x,y)=>strokes.push([x,y]);ctx.lineTo=()=>{};
    paint([],true,layer,points[0]);
    assert.equal(strokes.length,2);
    assert.ok(Math.hypot(strokes[0][0]+7-px,strokes[0][1]+7-py)<1e-9);
    press('down',px,py);press('up',px,py);
    assert.equal(who.value,'2');
    paint([],true,null,points[0]);
    assert.equal(strokes.length,2);
  }
  box=null;paint();
  assert.equal(box,null);
});
