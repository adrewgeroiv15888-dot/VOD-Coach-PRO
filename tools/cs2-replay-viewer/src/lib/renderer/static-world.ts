import { DirectionalLight, Vector3, type Object3D } from 'three';

// KHR_lights_punctual emits along local -Z. The viewer positions its shadow
// light in the opposite direction from the target, in the loaded world's axes.
export function takeMapSunDirection(root: Object3D): Vector3 | null {
  const sources: DirectionalLight[] = [];
  root.traverseVisible(node => {
    if (!(node instanceof DirectionalLight)) return;
    sources.push(node);
    // Keep just the viewer's bounded light. Raw VRF lux can clip the entire scene.
    node.visible = false;
  });
  if (sources.length !== 1) return null;
  const [source] = sources;
  if (!Number.isFinite(source.intensity) || source.intensity <= 0) return null;
  const direction = source.getWorldDirection(new Vector3());
  return direction.y > 0 && Number.isFinite(direction.lengthSq()) ? direction : null;
}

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
