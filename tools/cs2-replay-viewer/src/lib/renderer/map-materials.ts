import { Mesh, MeshStandardMaterial, type Object3D } from 'three';
import type { GLTFLoaderPlugin, GLTFParser } from 'three/examples/jsm/loaders/GLTFLoader.js';

type MapMaterial = {
  normalTexture?: unknown;
  occlusionTexture?: unknown;
  emissiveTexture?: unknown;
  pbrMetallicRoughness?: { metallicRoughnessTexture?: unknown };
};

// The analytical overlay intentionally uses base color and alpha only. Keep the original PBR maps in CS2 visual mode.
export function skipLightingTextures({ json }: GLTFParser): GLTFLoaderPlugin {
  return {
    name: 'skipLightingTextures',
    beforeRoot() {
      const materials: MapMaterial[] = json.materials ?? [];
      for (const material of materials) {
        delete material.normalTexture;
        delete material.occlusionTexture;
        delete material.emissiveTexture;
        delete material.pbrMetallicRoughness?.metallicRoughnessTexture;
      }
      return null;
    }
  };
}

// Source 2 computes water colour from depth. VRF leaves an opaque white
// glTF default for this shader. Approximate a shallow layer using the VMAT
// fog parameters, while preserving any explicitly exported PBR values.
export function sourceWater({ json }: GLTFParser): GLTFLoaderPlugin {
  return {
    name: 'sourceWater',
    beforeRoot() {
      for (const material of json.materials ?? []) {
        const source = material.extras?.vmat;
        const pbr = material.pbrMetallicRoughness;
        if (source?.ShaderName !== 'csgo_water_fancy.vfx' || material.alphaMode !== 'BLEND' ||
            !pbr || pbr.baseColorTexture || pbr.baseColorFactor) continue;
        const fog = source.VectorParams?.g_vWaterFogColor;
        const strength = source.FloatParams?.g_flWaterFogStrength;
        if (!Array.isArray(fog) || fog.length < 3 || !fog.slice(0, 3).every(Number.isFinite) ||
            !Number.isFinite(strength) || strength < 0) continue;
        const linear = fog.slice(0, 3).map((value: number) => {
          const c = Math.max(0, Math.min(1, value));
          return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
        });
        pbr.baseColorFactor = [...linear, 1 - Math.exp(-strength)];
        const roughness = source.FloatParams?.g_flWaterRoughnessMin;
        if (Number.isFinite(roughness)) pbr.roughnessFactor ??= Math.max(0, Math.min(1, roughness));
      }
      return null;
    }
  };
}

// GLTFLoader's implicit material is a perfect metal. With no environment
// reflection it goes black in shadow, even in an otherwise textured scene.
export function prepareMapDefaults(root: Object3D, parser: GLTFParser): boolean {
  let unassigned = false;
  root.traverseVisible(node => {
    if (!(node instanceof Mesh)) return;
    for (const mat of Array.isArray(node.material) ? node.material : [node.material]) {
      // GLTFLoader preserves the source index on clones for vertex colours.
      // An authored material can be untextured, metallic, or at index zero.
      if (!(mat instanceof MeshStandardMaterial) || mat.map ||
          parser.associations.get(mat)?.materials !== undefined) continue;
      mat.metalness = 0;
      if (!node.geometry.getAttribute('color')) unassigned = true;
    }
  });
  return unassigned;
}
