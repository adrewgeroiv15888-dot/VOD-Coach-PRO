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
