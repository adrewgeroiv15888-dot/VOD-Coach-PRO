import { Box3, DirectionalLight, InstancedMesh, Mesh, SkinnedMesh, Vector3, type Material, type Object3D } from 'three';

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

// Three's packed depth pass ignores uniform opacity. glTF primitives are
// separate meshes. Keep cutouts (including their texture alpha test) and
// partially blended surfaces unless the *whole* primitive is provably clear.
function canCover(material: Material): boolean {
  return material.visible && !(material.transparent && material.opacity === 0) &&
    !(material.alphaTest > material.opacity);
}

export function mapShadowBounds(root: Object3D): Box3 {
  const bounds = new Box3(), world = new Box3();
  root.traverseVisible(node => {
    if (!(node instanceof Mesh)) return;
    node.castShadow = Array.isArray(node.material) ? node.material.some(canCover) : canCover(node.material);
    if (!node.castShadow) return;
    // Box3.setFromObject also includes hidden descendants. Transform this
    // primitive alone, respecting instance transforms and skinned bounds.
    const source = node instanceof InstancedMesh || node instanceof SkinnedMesh ? node : node.geometry;
    if (!source.boundingBox) source.computeBoundingBox();
    if (source.boundingBox) bounds.union(world.copy(source.boundingBox).applyMatrix4(node.matrixWorld));
  });
  return bounds;
}

// A fixed sphere around the entire world works for every sun direction and
// every view. VRF coordinates are metres. Allow a standing rig at an edge
// and keep the existing 10% margin on large maps.
export function fitMapShadow(light: DirectionalLight, bounds: Box3, direction: Vector3 | null): void {
  const radius = bounds.getSize(new Vector3()).length() / 2;
  const extent = radius + Math.max(2, radius * 0.1);
  const {camera} = light.shadow;
  const towardSun = direction ?? new Vector3(1, 1.8, 1).normalize();
  bounds.getCenter(light.target.position);
  camera.near = 1;
  camera.far = camera.near + 2 * extent;
  camera.left = camera.bottom = -extent;
  camera.right = camera.top = extent;
  if (Math.abs(towardSun.y) > 0.9999) camera.up.set(0, 0, 1);
  else camera.up.set(0, 1, 0);
  light.position.copy(light.target.position).addScaledVector(towardSun, camera.near + extent);
  light.target.updateMatrixWorld();
  camera.updateProjectionMatrix();
  light.shadow.needsUpdate = true;
}
