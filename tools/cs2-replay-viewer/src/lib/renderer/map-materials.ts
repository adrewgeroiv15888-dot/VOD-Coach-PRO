import { Mesh, MeshStandardMaterial, NoColorSpace, ShaderChunk, SRGBColorSpace, type Material, type Object3D, type Texture } from 'three';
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

const dataSlots = ['normalMap', 'roughnessMap', 'metalnessMap', 'aoMap'] as const;
const channels = ['map', ...dataSlots, 'emissiveMap', 'lightMap'] as const;

// Count mesh/material bindings, not files. One material can be reused with
// different UV attributes. Never retain the scene or export asset metadata.
export class MapBindings {
  private slots = 0;
  private bound = new Map<string, number>();
  private incomplete = 0;
  private secondUV = 0;
  private metalConstant = 0;
  private metalMasked = 0;
  corrected = 0;

  add(mesh: Mesh, material: MeshStandardMaterial) {
    this.slots++;
    if (material.onBeforeCompile === reflectMapLight || material.onBeforeCompile === paintAndReflect) {
      if (material.metalnessMap) this.metalMasked++;
      else this.metalConstant++;
    }
    if (mesh.geometry.getAttribute('uv1')) this.secondUV++;
    for (const slot of channels) {
      const tex = material[slot];
      if (!tex) continue;
      if (!tex.image || !mesh.geometry.getAttribute(tex.channel ? 'uv' + tex.channel : 'uv')) {
        this.incomplete++;
        continue;
      }
      this.bound.set(slot, (this.bound.get(slot) ?? 0) + 1);
    }
  }

  summary() {
    if (!this.slots) return 'Карта · PBR-привязок нет';
    return 'Карта · исходные PBR-слоты ' + this.slots + ' · с UV2 ' + this.secondUV +
      '\nТекстуры с UV · цвет/нормали/шероховатость/металл/AO/эмиссия/свет ' +
      channels.map(k => this.bound.get(k) ?? 0).join('/') +
      '\nБез изображения или UV ' + this.incomplete + ' · исправлено sRGB → данные ' + this.corrected +
      '\nПриближение отражений металла · слоты без маски ' + this.metalConstant +
      ' · с маской ' + this.metalMasked + ' (значения неизвестны)';
  }
}

// Standard glTF metals have no diffuse lobe. Without an environment map
// Three applies the viewer's ambient and hemisphere lights only to diffuse.
// Approximate the missing low-frequency reflection using those same lights.
// No sun, baked light or emissive contribution belongs in this term.
const reflectMapLight: MeshStandardMaterial['onBeforeCompile'] = shader => {
  shader.fragmentShader = shader.fragmentShader.replace('#include <aomap_fragment>', `
    #include <aomap_fragment>
    #ifndef USE_ENVMAP
      if ( metalnessFactor > 0.0 ) {
        vec3 incident = getAmbientLightIrradiance( ambientLightColor );
        vec3 broad = incident;
        #if NUM_HEMI_LIGHTS > 0
          // Same roughness-dependent reflection direction as Three's getIBLRadiance.
          vec3 ray = reflect( -geometryViewDir, geometryNormal );
          ray = normalize( mix( ray, geometryNormal, material.roughness * material.roughness ) );
          for ( int i = 0; i < NUM_HEMI_LIGHTS; i ++ ) {
            incident += getHemisphereLightIrradiance( hemisphereLights[i], ray );
            broad += getHemisphereLightIrradiance( hemisphereLights[i], geometryNormal );
          }
        #endif
        // Evaluate the conductor alone, then weight it once by the sampled mask.
        vec3 singleScatter = vec3( 0.0 ), multiScatter = vec3( 0.0 );
        computeMultiscattering( geometryNormal, geometryViewDir, diffuseColor.rgb, 1.0,
          material.roughness, singleScatter, multiScatter );
        vec3 reflected = ( incident * singleScatter + broad * multiScatter ) * RECIPROCAL_PI;
        #ifdef USE_AOMAP
          reflected *= ambientOcclusion;
        #endif
        reflectedLight.indirectSpecular += metalnessFactor * reflected;
      }
    #endif
  `);
};

// Source2Viewer 21.2 exports COLOR_0 even when paint is off. For these two
// shaders GetUndecodedVertexPaint treats exactly zero RGBA as unpainted.
// Apply the rule before interpolation and before instance/batch tint. Never
// rewrite a shared accessor: an ordinary glTF material may use the same data.
const paintChunk = ShaderChunk.color_vertex.replace('vColor *= color;', `
  #ifdef USE_COLOR_ALPHA
    if ( any( notEqual( color, vec4( 0.0 ) ) ) ) vColor *= color;
  #else
    vColor *= color;
  #endif
`);
const paintVertex: Material['onBeforeCompile'] = shader => {
  shader.vertexShader = shader.vertexShader.replace('#include <color_vertex>', paintChunk);
};
const paintAndReflect: Material['onBeforeCompile'] = (shader, renderer) => {
  paintVertex(shader, renderer);
  reflectMapLight(shader, renderer);
};

function prepareVertexPaint(mat: MeshStandardMaterial, parser: GLTFParser) {
  if (!mat.vertexColors || mat.type !== 'MeshStandardMaterial' ||
      parser.json?.asset?.generator !== 'Source 2 Viewer 21.2.0.0 - https://valveresourceformat.github.io') return;
  const index = parser.associations.get(mat)?.materials;
  if (index === undefined) return;
  const vmat = parser.json.materials?.[index]?.extras?.vmat;
  if (vmat?.ShaderName !== 'csgo_simple.vfx' && vmat?.ShaderName !== 'csgo_complex.vfx') return;
  const flags = vmat.IntParams;
  const paint = flags?.F_PAINT_VERTEX_COLORS;
  const vertex = flags?.F_VERTEX_COLOR;
  if ((paint !== 0 && paint !== 1) || (vertex !== undefined && vertex !== 0 && vertex !== 1)) return;
  const metal = mat.onBeforeCompile === reflectMapLight;
  if (!metal && (mat.onBeforeCompile !== MeshStandardMaterial.prototype.onBeforeCompile ||
                 mat.customProgramCacheKey !== MeshStandardMaterial.prototype.customProgramCacheKey)) return;
  if (!paint && !vertex) {
    mat.vertexColors = false;
  } else {
    mat.onBeforeCompile = metal ? paintAndReflect : paintVertex;
    mat.customProgramCacheKey = () => metal ? 'map-metal-paint-v1' : 'map-paint-v1';
  }
}

export function copyMapPaint(source: Material, analysis: Material) {
  if (source.onBeforeCompile === paintVertex || source.onBeforeCompile === paintAndReflect) {
    analysis.onBeforeCompile = paintVertex;
    analysis.customProgramCacheKey = () => 'map-paint-v1';
  }
}

// GLTFLoader's implicit material is a perfect metal. With no environment
// reflection it goes black in shadow, even in an otherwise textured scene.
export function prepareMapDefaults(root: Object3D, parser: GLTFParser, audit?: MapBindings): boolean {
  const dataViews = new Map<Texture, Texture>();
  let unassigned = false;
  root.traverseVisible(node => {
    if (!(node instanceof Mesh)) return;
    for (const mat of Array.isArray(node.material) ? node.material : [node.material]) {
      if (!(mat instanceof MeshStandardMaterial)) continue;
      // GLTFLoader caches by image + sampler. A shared base/emissive map can
      // leak sRGB into a data slot, even via a cloned TEXCOORD_1 transform.
      for (const slot of dataSlots) {
        const texture = mat[slot];
        if (texture?.colorSpace !== SRGBColorSpace) continue;
        let data = dataViews.get(texture);
        if (!data) {
          data = texture.clone(); // share the decoded source, keep UV and sampler
          data.colorSpace = NoColorSpace;
          dataViews.set(texture, data);
        }
        mat[slot] = data;
        if (audit) audit.corrected++;
      }
      // GLTFLoader preserves the source index on clones for vertex colours.
      // An authored material can be untextured, metallic, or at index zero.
      if (!mat.map && parser.associations.get(mat)?.materials === undefined) {
        mat.metalness = 0;
        if (!node.geometry.getAttribute('color')) unassigned = true;
      } else if (mat.type === 'MeshStandardMaterial' && mat.metalness > 0 && !mat.envMap &&
                 mat.onBeforeCompile === MeshStandardMaterial.prototype.onBeforeCompile &&
                 mat.customProgramCacheKey === MeshStandardMaterial.prototype.customProgramCacheKey) {
        mat.onBeforeCompile = reflectMapLight;
        mat.customProgramCacheKey = () => 'map-metal-reflection-v1';
      }
      prepareVertexPaint(mat, parser);
      audit?.add(node, mat);
    }
  });
  return unassigned;
}
