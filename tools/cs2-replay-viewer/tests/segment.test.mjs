import test from 'node:test';
import assert from 'node:assert/strict';
import { Mesh, PlaneGeometry, Vector3 } from 'three';
import { probeSegment } from '../src/lib/renderer/segment.ts';

const point = z => new Vector3(0,0,z);
function wall(z) {
  const mesh = new Mesh(new PlaneGeometry(4,4));
  mesh.position.z = z;
  mesh.updateMatrixWorld();
  return mesh;
}
test('nearest one-sided face is measured from the observer in either direction', () => {
  const surfaces = [wall(7), wall(2), wall(12)];
  const start = point(0);
  assert.deepEqual(probeSegment(start, point(10), surfaces), {length:10,obstacle:2});
  assert.equal(probeSegment(point(10), start, surfaces).obstacle,3);
  assert.deepEqual(start,point(0));
});
test('endpoint contacts and geometry beyond target are excluded', () => {
  assert.equal(probeSegment(point(0),point(5),[wall(0),wall(5),wall(6)]).obstacle,null);
});
test('missing geometry and invalid samples do not imply an open line', () => {
  assert.equal(probeSegment(point(0),point(5),[]),null);
  assert.equal(probeSegment(point(1),point(1),[wall(3)]),null);
  assert.equal(probeSegment(point(NaN),point(1),[wall(3)]),null);
});
