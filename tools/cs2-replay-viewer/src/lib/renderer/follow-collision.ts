import { Box3, BufferGeometry, Matrix4, Mesh, Ray, Vector3 } from 'three';
import type { Intersection, Object3D, Raycaster } from 'three';

// Whole-map physics meshes can occupy every broad-phase cell. Bound contiguous
// runs in original triangle order, without cloning vertex buffers or touching
// the draw range of the rendered world. This index is only for camera rays.
const RUN = 128 * 3;
const MAX_RUNS = 32768;

function geometryIndex(source: BufferGeometry) {
  const position = source.attributes.position, index = source.index;
  const count = index?.count ?? position.count;
  const point = new Vector3();
  const boxes: Box3[] = [];
  for (let start = 0; start < count; start += RUN) {
    const box = new Box3();
    const end = Math.min(start + RUN, count);
    for (let i = start; i < end; i++) {
      point.fromBufferAttribute(position, index ? index.getX(i) : i);
      if (!Number.isFinite(point.x + point.y + point.z)) return;
      box.expandByPoint(point);
    }
    boxes.push(box.expandByScalar(1e-6));
  }
  const geometry = new BufferGeometry();
  geometry.setIndex(index);
  geometry.setAttribute('position', position);
  // Pay the usual Three.js sphere setup once during map preparation,
  // never on the first camera switch. Keep the same coarse bounds.
  if (!source.boundingSphere) source.computeBoundingSphere();
  geometry.boundingSphere = source.boundingSphere;
  geometry.boundingBox = source.boundingBox;
  return { boxes, geometry, position, index, count,
    posVersion: version(position), indexVersion: index?.version };
}

function version(attribute: BufferGeometry['attributes'][string]) {
  return 'data' in attribute ? attribute.data.version : attribute.version;
}

export class FollowCollision {
  private readonly runs = new Map<BufferGeometry, NonNullable<ReturnType<typeof geometryIndex>>>();
  private readonly proxy = new Mesh();
  private readonly local = new Ray();
  private readonly inverse = new Matrix4();
  private remaining = MAX_RUNS;

  add(object: Object3D): void {
    if (!(object instanceof Mesh) || object.constructor !== Mesh) return;
    const source = object.geometry;
    if (this.runs.has(source) || !source.attributes.position || source.morphAttributes.position) return;
    const count = source.index?.count ?? source.attributes.position.count;
    if (count < 4096 * 3 || count % 3 || Math.ceil(count / RUN) > this.remaining) return;
    const data = geometryIndex(source);
    if (!data) return;
    this.remaining -= data.boxes.length;
    this.runs.set(source, data);
  }

  // Append distances for the current direction. The caller uses only the
  // minimum clearance, including back faces reached from the opposite end.
  cast(objects: Object3D[], caster: Raycaster, hits: Intersection[]): void {
    for (const object of objects) {
      if (!object.layers.test(caster.layers)) continue;
      const mesh = object as Mesh;
      const source = mesh.geometry;
      const data = this.runs.get(source);
      if (!data || mesh.constructor !== Mesh || mesh.raycast !== Mesh.prototype.raycast ||
          Array.isArray(mesh.material) || source.drawRange.start !== 0 || source.drawRange.count < data.count ||
          source.attributes.position !== data.position || data.posVersion !== version(data.position) ||
          source.index !== data.index || data.index?.version !== data.indexVersion || source.morphAttributes.position ||
          !mesh.matrixWorld.determinant()) {
        object.raycast(caster, hits);
        continue;
      }
      this.local.copy(caster.ray).applyMatrix4(this.inverse.copy(mesh.matrixWorld).invert());
      this.proxy.matrixWorld.copy(mesh.matrixWorld);
      this.proxy.geometry = data.geometry;
      this.proxy.material = mesh.material;
      // Consecutive runs may all overlap in poorly ordered triangle soups.
      // Submit adjacent ranges together instead of raycasting each separately.
      let first = -1;
      for (let i = 0; i <= data.boxes.length; i++) {
        if (i < data.boxes.length && this.local.intersectsBox(data.boxes[i])) {
          if (first < 0) first = i;
        } else if (first >= 0) {
          data.geometry.setDrawRange(first * RUN, (i - first) * RUN);
          this.proxy.raycast(caster, hits);
          first = -1;
        }
      }
    }
  }
}
