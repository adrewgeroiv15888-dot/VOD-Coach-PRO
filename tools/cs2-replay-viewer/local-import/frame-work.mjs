// Only the playback clock may skip a draw. Manual input and resize still
// invalidate the scene immediately, even when the displayed tick is unchanged.
export function advance(seek,tick,end,draw){
  const next=Math.min(tick,end);
  if(next!==Number(seek.value)){
    seek.value=next;
    draw();
  }
  return next>=end;
}

// The validated map has no animation or skins, and its parents stay fixed.
// Bake after attachment, never on the shared parent of map and actors.
export function bakeMap(map){
  map.updateWorldMatrix(true,true);
  map.traverse(node=>{
    node.matrixAutoUpdate=false;
    node.matrixWorldAutoUpdate=false;
  });
}
