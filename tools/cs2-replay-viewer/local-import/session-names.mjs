// Only the active direct report may decorate numeric UI labels. Never put
// nicknames in the model, attributes, history, or the anonymous archive.
let names=[];
function nickname(raw){
  if(typeof raw!=='string'||raw.length>64||/[\p{C}\p{Default_Ignorable_Code_Point}]/u.test(raw))return '';
  const s=raw.trim().normalize('NFC');
  return /^[\p{Script=Latin}\p{Script=Cyrillic}0-9 _+!#()\[\]-]{1,32}$/u.test(s)&&
    !/\d{15}|^steam[_ ]?\d|^Игрок \d+$/i.test(s)?s:'';
}

export function takeNames(players,verifiedCount){
  // project and serialize.Clean walk the same roster, in the same order.
  // Clean rejects zero/duplicate IDs. No proof on packing failure or reopen.
  const labels=players.map(p=>nickname(p.Name));
  for(const p of players)p.Name='';
  names=verifiedCount===players.length&&players.length<=64?labels:[];
}

// Call only on app-generated slot labels. Numeric fallback survives option
// cloning and lets us clear even hidden panels without seeking or rerendering.
export function slotText(node,plain){
  const text=names.length?plain.replace(/№(\d+)/g,(slot,id)=>{
    const nick=names[+id-1];
    return nick?slot+' · '+nick:slot;
  }):plain;
  if(node.textContent!==text)node.textContent=text;
  if(text!==plain&&node.dataset.anonymous!==plain)node.dataset.anonymous=plain;
  else if(text===plain&&node.dataset?.anonymous!==undefined)delete node.dataset.anonymous;
}

export function forgetNames(doc=document){
  if(!names.length)return;
  names=[];
  for(const node of doc.querySelectorAll('[data-anonymous]'))slotText(node,node.dataset.anonymous);
}

export function playerOption(doc,p){
  const option=new doc.defaultView.Option('',p.id);
  slotText(option,p.name==='№'+p.id?p.name:p.id+' · '+p.name);
  return option;
}
