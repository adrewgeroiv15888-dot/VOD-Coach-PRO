import {anchorLabel} from './timeline.mjs';

// Keep the original button as the jump target and focus destination.
// Player names arrive as session-bound nodes, never as copied strings.
export function moment(button,model,index,tick,jump,...content){
  const doc=button.ownerDocument,clock=doc.createElement('small'),label=doc.createElement('span');
  const time=anchorLabel(button,model,index,tick,jump);
  const round=model.rounds[index]?.Number;
  clock.textContent=(round?'Р'+round+' · ':'')+time;
  label.append(...content);
  button.classList.add('moment');
  button.append(clock,label);
}

export function roundHeading(title,number,side,won){
  const result=title.ownerDocument.createElement('span');
  result.className=won==null?'unknown':won?'won':'lost';
  result.textContent=won==null?'Исход неизвестен':won?'Победа':'Поражение';
  title.className='roundTitle';
  title.append('Раунд '+number+' · '+side,result);
}
