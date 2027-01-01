// Keep the pinned four-file reader self-contained. local-radar.test.mjs
// enforces identical calibration, projection and PNG validation in both builds.
function check(ok){if(!ok)throw Error()}
// demoinfocs v5.3.0 examples/_assets/metadata. Never trust a filename or
// calibration supplied by an imported report. No map bytes in this build.
const radars={
  de_mirage:[-3230,1713,5,[
    "5de1cc16362e538dc5f4561a24661cb1fb1c15c77ec289e32b44c0fc07bfb85b",
    "af139a92cf929214f7c0ac35e2d8c82bad385d83e71eeaf7b955dac96467a136"]],
  de_dust2:[-2476,3239,4.4,["5b98bc494753bbe3414e829758fe40f5701e6dd3b6a271be8810c1fe1322542d"]],
  de_ancient:[-2953,2164,5,["a2f7b0f4af985fdc4985589a55ec0dc424dfd6dea65cb4a1b42a966b891d6aa4"]]
};
function project([left,top,scale],x,y){
  return [(x-left)/scale,(top-y)/scale];
}
async function readRadar(file,calibration){
  check(calibration&&file.size>=24&&file.size<=1024*1024);
  const bytes=await file.arrayBuffer(),header=new DataView(bytes);
  check(header.getUint32(0)===0x89504e47&&header.getUint32(16)===1024&&header.getUint32(20)===1024);
  const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
  check(calibration[3].includes(Array.from(hash,v=>v.toString(16).padStart(2,"0")).join("")));
  // Decode the very bytes checked above, even if the local file changes.
  const image=await createImageBitmap(new Blob([bytes],{type:"image/png"}));
  if(image.width!==1024||image.height!==1024){image.close();throw Error()}
  return image;
}

export function radarBounds(model){
  const calibration=typeof model.map==='string'&&Object.hasOwn(radars,model.map)&&radars[model.map];
  if(!calibration)return null;
  // Projection is affine, so these extrema cover every active sample and interpolation.
  const {left,right,top,bottom}=model;
  if(!(left<=right&&bottom<=top)||
    ![...project(calibration,left,top),...project(calibration,right,bottom)].every(v=>v>=0&&v<=1024))return null;
  const [x,y,scale]=calibration;
  return {left:x,right:x+1024*scale,top:y,bottom:y-1024*scale};
}

export function mountRadar(el,pause,draw){
  const file=el('radarFile'),choose=el('chooseRadar'),clear=el('clearRadar'),label=el('radarStatus');
  let generation=0,map,bounds,layer;
  function reset(message){
    generation++;
    layer?.image.close();layer=null;
    clear.hidden=true;
    file.value='';
    label.textContent=message;
  }
  function bind(model){
    map=model?.map;
    bounds=model&&radarBounds(model);
    choose.hidden=!bounds;
    reset(bounds?'Схема XY · можно выбрать PNG для '+map:'Схема XY · нет подтверждённой привязки');
  }
  choose.onclick=()=>file.click();
  clear.onclick=()=>{reset('Схема XY · можно выбрать PNG для '+map);draw()};
  file.onchange=async()=>{
    const selected=file.files[0];
    if(!selected||!bounds)return;
    pause();
    reset('Схема XY · проверяем PNG…');
    clear.hidden=false;
    draw();
    const current=generation;
    try{
      const image=await readRadar(selected,radars[map]);
      if(current!==generation){image.close();return}
      layer={image,bounds};
      label.textContent='Радар '+map+' · версия DEM не сверена';
    }catch{
      if(current!==generation)return;
      reset('Схема XY · нужен проверенный PNG 1024×1024 для '+map);
    }
    draw();
  };
  return {bind,get layer(){return layer}};
}
