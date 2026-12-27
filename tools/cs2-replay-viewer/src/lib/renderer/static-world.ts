import type { Object3D } from 'three';

// VRF map nodes are already in world space under a fixed identity parent.
// Compute the full hierarchy once, before collider indexing and shadow setup.
// Never freeze bones, agent transforms, or a scene carrying animation tracks.
export function prepareWorldTransforms(root: Object3D, animated: boolean): void {
  root.updateMatrixWorld(true);
  if (animated) return;
  let skinned = false;
  root.traverse(node => {
    if ('isSkinnedMesh' in node || 'isBone' in node) skinned = true;
  });
  if (skinned) return;
  root.traverse(node => {
    node.matrixAutoUpdate = false;
    node.matrixWorldAutoUpdate = false;
  });
}
