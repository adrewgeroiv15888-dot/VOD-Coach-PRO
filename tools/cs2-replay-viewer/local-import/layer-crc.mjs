// IEEE CRC32 trailer, little endian. Callers bound and verify length first.
export function validLayerCrc(bytes,v){
  let crc=-1;
  for(let i=0;i<bytes.length-4;i++){
    crc^=bytes[i];
    for(let j=0;j<8;j++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);
  }
  return (~crc>>>0)===v.getUint32(bytes.length-4,true);
}
