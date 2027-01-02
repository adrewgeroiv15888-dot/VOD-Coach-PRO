import type { MeshBasicMaterial } from 'three';

// Sample a continuous field on the unit sphere. The texture wraps at the
// meridian and converges at both poles, even when viewed from above.
export function smokeSurface(size: number) {
  const field = new Float32Array(32 ** 3);
  let seed = 137;
  for (let i = 0; i < field.length; i++) {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    field[i] = seed / 4294967296 - .5;
  }
  const at = (i: number, j: number, k: number) => field[(i & 31) + 32 * (j & 31) + 1024 * (k & 31)];
  const smooth = (t: number) => t * t * (3 - 2 * t);
  const mix = (a: number, b: number, t: number) => a + (b - a) * t;
  function noise(x: number, y: number, z: number) {
    const i = Math.floor(x), j = Math.floor(y), k = Math.floor(z);
    const u = smooth(x-i), v = smooth(y-j), w = smooth(z-k);
    const layer = (l: number) => mix(
      mix(at(i,j,l), at(i+1,j,l), u), mix(at(i,j+1,l), at(i+1,j+1,l), u), v);
    return mix(layer(k), layer(k+1), w);
  }
  const pixels = new Uint8ClampedArray(size * size * 4);
  for (let row = 0; row < size; row++) {
    const theta = Math.PI * row / (size - 1), y = Math.cos(theta);
    for (let col = 0; col < size; col++) {
      const phi = 2 * Math.PI * col / (size - 1);
      const x = -Math.cos(phi) * Math.sin(theta), z = Math.sin(phi) * Math.sin(theta);
      let billow = 0;
      for (let f = 3; f <= 48; f *= 2) {
        billow += noise(x*f, y*f, z*f) * (3/f);
      }
      const offset = 4 * (row * size + col);
      const shade = 158 + 15*y + 95*billow;
      pixels[offset] = shade;
      pixels[offset+1] = shade + 3;
      pixels[offset+2] = shade + 6;
      pixels[offset+3] = 255;
    }
  }
  return pixels;
}

// Fade both transparent shells at grazing angles. The squared cosine is
// proportional to squared chord length for a sphere. This is shading only.
export function softenSmoke(material: MeshBasicMaterial) {
  material.customProgramCacheKey = () => 'smoke-rim-v1';
  material.onBeforeCompile = shader => {
    const varyings = 'varying vec3 smokeNormal; varying vec3 smokeView;\n';
    shader.vertexShader = varyings + shader.vertexShader.replace('#include <project_vertex>', `
      #include <project_vertex>
      smokeNormal = normalMatrix * normal;
      smokeView = -mvPosition.xyz;
    `);
    shader.fragmentShader = varyings + shader.fragmentShader.replace('#include <map_fragment>', `
      #include <map_fragment>
      float facing = dot(normalize(smokeNormal), normalize(smokeView));
      float rim = 1.0 - smoothstep(0.13, 0.53, sampledDiffuseColor.g);
      diffuseColor.a *= smoothstep(0.015 + 0.23 * rim, 0.33 + 0.2 * rim, facing * facing);
    `);
  };
}
