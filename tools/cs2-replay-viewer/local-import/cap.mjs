// Go emits one unshared memory with an initial size and no maximum.
// Add a 1024 MiB maximum. Reject changes to the expected section layout.
import {readFileSync,writeFileSync} from 'node:fs';
const path='dist/parser.wasm', bytes=readFileSync(path);
let i=8;
function number(){
  let value=0;
  for(let shift=0;shift<=28;shift+=7){
    const b=bytes[i++];
    if(b===undefined)break;
    value+=(b&127)*2**shift;
    if(b<128)return value;
  }
  throw Error('Invalid section');
}
while(i<bytes.length){
  const type=bytes[i++],start=i,size=number(),end=i+size;
  if(type===5){
    if(number()!==1 || number()!==0 || size>8)throw Error('Unexpected memory layout');
    const initial=i;
    if(number()>16384 || i!==end)throw Error('Unexpected initial size');
    const capped=Buffer.concat([bytes.subarray(0,start),Buffer.from([size+3,1,1]),bytes.subarray(initial,end),
      Buffer.from([128,128,1]),bytes.subarray(end)]);
    if(!WebAssembly.validate(capped))throw Error('Invalid Wasm');
    writeFileSync(path,capped);
    process.exit(0);
  }
  i=end;
}
throw Error('Missing memory');
