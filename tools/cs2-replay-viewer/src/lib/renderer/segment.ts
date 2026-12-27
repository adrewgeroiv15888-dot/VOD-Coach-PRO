import { Raycaster, type Object3D, type Vector3 } from 'three';

// VRF meshes can be single-sided. Probe both ways, measuring from the observer.
export function probeSegment(start: Vector3, end: Vector3, surfaces: Object3D[]) {
  const length = start.distanceTo(end);
  const margin = 0.02;
  if (!surfaces.length || !Number.isFinite(length) || length <= 2 * margin) return null;
  const direction = end.clone().sub(start).normalize();
  const ray = new Raycaster(start.clone(), direction, margin, length - margin);
  const forward = ray.intersectObjects(surfaces, false)[0];
  ray.set(end, direction.clone().negate());
  const reverse = ray.intersectObjects(surfaces, false);
  const nearest = Math.min(forward?.distance ?? Infinity,
    reverse.length ? length - reverse[reverse.length - 1].distance : Infinity);
  return { length, obstacle: Number.isFinite(nearest) ? nearest : null };
}
