import type { GLTFLoaderPlugin, GLTFParser } from 'three/examples/jsm/loaders/GLTFLoader.js';

type MapMaterial = {
  normalTexture?: unknown;
  occlusionTexture?: unknown;
  emissiveTexture?: unknown;
  pbrMetallicRoughness?: { metallicRoughnessTexture?: unknown };
};

// The unlit replay view needs only base color and alpha. Skip lighting maps before Three decodes them.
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
