import {knownMap} from './history.mjs';

// One explicit file grant, never a decoded world or a claim of DEM revision.
export function canReuse(report){
  return !!(report?.direct&&report.verifiedRoster&&report.pose&&report.gear&&knownMap(report.map));
}

export function packSession(){
  let file,map;
  function clear(){file=map=undefined}
  return {
    clear,
    remember(report,selected,consent){
      clear();
      if(consent&&canReuse(report)){map=report.map;file=selected}
    },
    next(report){
      if(!canReuse(report)||report.map!==map)clear();
      return file;
    }
  };
}
