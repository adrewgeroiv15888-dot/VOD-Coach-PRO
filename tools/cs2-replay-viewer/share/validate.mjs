// Canonical, flat subset of proto/replay.proto emitted by sanitize.mjs.
// No recursive descent, object graph or unbounded carry across R2 chunks.
const tick=8_000_000, stat=1_000_000;
const schema={
  1:{1:'text',2:512,3:tick,5:'float',6:'float'},
  2:{1:64,2:'text',3:3,4:8192,5:8192,6:8192,7:'float',8:100,9:stat,10:stat},
  3:{1:512,2:tick,3:tick,4:3,6:128,7:tick},
  4:{1:tick,2:'id',3:'id',5:1,6:256,7:'float',8:'float',9:'float',10:'float',
     11:1,12:'id',13:1,14:1,15:1,16:1},
  6:{1:tick,2:'id',3:'float',4:'float',5:'float',6:'float',7:'float',8:100,9:100,
     11:1,13:1,14:1,15:'float',16:'float',17:'float',18:1,19:1,20:1,
     21:'float',22:'float',23:'float',24:3,25:1,27:8,28:4096,29:4096},
  10:{1:tick,2:'text',3:'id',5:1,6:'float',7:'float',8:'float'}
};
const caps={1:1,2:64,3:256,4:8192,6:500000,10:2048};
const events=new Set(['plant_begin','plant_aborted','planted','defuse_start','defuse_aborted','defused','exploded']);
const invalid=()=>{throw new RangeError('Недопустимый формат или сложность Web-повтора.')};

export function validator(expectedMap){return wire(expectedMap,null)}
// v2 has one metadata packet and strictly increasing, non-overlapping tick windows.
// No v2 policy is selectable from the v1 validator.
export function segment(map,bytes,context){
  const check=wire(map,context||{},bytes);
  check.write(bytes);
  return check.finish();
}
function wire(expectedMap,window,packet){
  // v2 has a complete, bounded packet. v1 still needs carry for split records.
  if(packet&&packet.length>131072)invalid();
  const buf=packet??new Uint8Array(256);
  const view=new DataView(buf.buffer,buf.byteOffset,buf.byteLength);
  const decoder=window?.players?null:new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
  const counts=new Uint32Array(11), last=new Int32Array(65).fill(-1);
  const fields=window?.players?new Float64Array(30):new Array(30);
  let group=0, size=0, used=0, p=0, total=0, complexity=0;
  let previousRound=0,end=-1, duration=0;
  let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
  let first=-1,latest=-1,sceneMap;
  if(window?.players){
    counts[2]=window.players;
    duration=window.duration;end=window.end;
  }
  function integer(){
    let n=0;
    for(let shift=0;shift<=21;shift+=7){
      if(p>=size)invalid();
      const b=buf[p++];
      n|=(b&127)<<shift;
      if(b<128){
        if(shift&&b===0)invalid();
        return n;
      }
    }
    invalid();
  }
  function record(start){
    fields.fill(0,0,window?.players?5:30);
    let previous=0;
    p=start;
    while(p<size){
      if(++complexity>12000000)invalid();
      const tag=integer(), key=tag>>>3, wire=tag&7;
      const rule=schema[group][key];
      if(!rule||key<=previous)invalid();
      previous=key;
      if(rule==='text'){
        if(wire!==2)invalid();
        const length=integer();
        if(!length||length>43||p+length>size)invalid();
        fields[key]=decoder.decode(buf.subarray(p,p+length));p+=length;
      }else if(rule==='float'){
        if(wire!==5||p+4>size)invalid();
        const f=view.getFloat32(p,true);p+=4;
        if(!Number.isFinite(f)||Math.abs(f)>stat||(group===1&&f<0))invalid();
        fields[key]=f;
      }else{
        if(wire!==0)invalid();
        const n=integer();
        if((!n&&key!==28&&key!==29)||n>(rule==='id'?counts[2]:rule))invalid();
        fields[key]=n;
      }
    }
    const a=fields[1],b=fields[2],c=fields[3];
    if(group===1){
      if(!/^de_[a-z0-9_]{2,40}$/.test(a)||!b||(expectedMap!==undefined&&expectedMap!==a))invalid();
      sceneMap=a;duration=c;
    }else if(group===2){
      if(a!==counts[2]||b!=='Игрок '+a)invalid();
    }else if(group===3){
      if(a<=previousRound||b<end||c<=b||(duration&&c>duration)||
         (fields[7]&&(fields[7]<b||fields[7]>c)))invalid();
      previousRound=a;end=c;
    }else{
      if(end<0||a>(duration||end)+4096)invalid();
      if(group===6){
        if(!b||a<=last[b])invalid();
        if(window){
          if(a<latest)invalid();
          if(first<0)first=a;
          latest=a;
          xmin=Math.min(xmin,c);xmax=Math.max(xmax,c);
          ymin=Math.min(ymin,fields[4]);ymax=Math.max(ymax,fields[4]);
        }
        last[b]=a;
      }
      if(group===4&&(!c||!a))invalid();
      if(group===10&&(!events.has(b)||!a))invalid();
    }
  }
  // Outer tags are one byte. Lengths use at most two canonical bytes.
  let phase=0;
  return {
    write(chunk){
      total+=chunk.length;
      if(total>268435456)invalid();
      for(let i=0;i<chunk.length;){
        if(phase===0){
          const tag=chunk[i++], next=tag>>>3;
          if((tag&7)!==2||!caps[next]||next<group||++counts[next]>caps[next])invalid();
          if(window&&((next===6)!==!!window.players||counts[6]>4096))invalid();
          group=next;phase=1;
        }else if(phase===1){
          const b=chunk[i++];size=b&127;
          if(!b)invalid();
          phase=b>=128?2:3;
        }else if(phase===2){
          const b=chunk[i++];
          if(!b||b>2||(size+=128*b)>256)invalid();
          phase=3;
        }else if(packet){
          // integer(), text and float reads all check this record's exclusive end.
          size+=i;
          if(size>chunk.length)invalid();
          record(i);i=size;phase=0;
        }else{
          const n=Math.min(size-used,chunk.length-i);
          buf.set(chunk.subarray(i,i+n),used);used+=n;i+=n;
          if(used===size){record(0);used=0;phase=0}
        }
      }
    },
    finish(){
      if(window){
        if(phase||!total||total>131072)invalid();
        if(window.players){
          if(!counts[6])invalid();
          return [first,latest,counts[6],complexity,Math.floor(xmin),Math.ceil(xmax),Math.floor(ymin),Math.ceil(ymax)];
        }
        if(!counts[1]||!counts[2]||!counts[3])invalid();
        return [sceneMap,counts[2],duration,end,complexity];
      }
      if(phase||!counts[1]||!counts[2]||!counts[3]||!counts[6])invalid();
    }
  };
}
export function validate(bytes){
  const check=validator();check.write(bytes);check.finish();
}
