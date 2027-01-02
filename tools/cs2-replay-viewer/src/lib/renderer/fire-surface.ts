import { InstancedMesh, Matrix4, MeshBasicMaterial, Sphere, SphereGeometry, Vector3 } from 'three';

// Graphic detail inside the existing disk. No per-cell positions, terrain
// heights or damage are inferred. Local +Z is up after the disk rotation.
export class FireClusters extends InstancedMesh<SphereGeometry, MeshBasicMaterial> {
  readonly age = { value: 0 };

  constructor(radius: number) {
    const groups = 18;
    const cap = new SphereGeometry(1, 10, 8, 0, 2*Math.PI, 0, Math.PI/2).rotateX(Math.PI/2);
    super(cap, new MeshBasicMaterial({ transparent: true, depthWrite: false }), groups * 3);
    const matrix = new Matrix4();
    for (let i = 0; i < groups; i++) {
      const angle = i * 2.4;
      const r = .65 * Math.sqrt(i / (groups - 1));
      const height = .28 + .125 * Math.sin(i * 7.96 + 1);
      for (let j = 0; j < 3; j++) {
        const a = angle * 3 + j * 2.6;
        const width = j === 0 ? .17 : .09;
        const x = r * Math.cos(angle) + (j ? .11 * Math.cos(a) : 0);
        const y = r * Math.sin(angle) + (j ? .11 * Math.sin(a) : 0);
        matrix.makeScale(radius * width, radius * width, radius * height * (1 - .21 * j));
        matrix.setPosition(radius * x, radius * y, 0);
        this.setMatrixAt(i * 3 + j, matrix);
      }
    }
    // Include shader displacement when testing the camera frustum.
    this.boundingSphere = new Sphere(new Vector3(), 1.1 * radius);
    this.renderOrder = 3;
    this.material.customProgramCacheKey = () => 'fire-clusters-v1';
    this.material.onBeforeCompile = shader => {
      shader.uniforms.fireAge = this.age;
      const varyings = 'varying vec3 fireNormal, fireView, fireUp; varying float fireHeight;\n';
      shader.vertexShader = varyings + 'uniform float fireAge;\n' + shader.vertexShader
        .replace('#include <begin_vertex>', `
          #include <begin_vertex>
          float h = clamp(position.z, 0., 1.);
          float phase = float(gl_InstanceID) * 2.39;
          float t = fireAge * 8. + phase;
          float wave = sin(t - 6. * h);
          transformed.xy *= 1. - h * (.70 + .15 * wave);
          transformed.xy += h * vec2(.33 * wave, .29 * cos(t * .73 - 5. * h));
          transformed.z *= .84 + .11 * sin(t) + .05 * cos(t * 1.71);
          fireHeight = h;
        `)
        .replace('#include <project_vertex>', `
          #include <project_vertex>
          fireView = -mvPosition.xyz;
          fireUp = normalMatrix * vec3(0., 0., 1.);
          fireNormal = normalMatrix * normal;
        `);
      shader.fragmentShader = varyings + shader.fragmentShader.replace('#include <map_fragment>', `
        vec3 view = normalize(fireView);
        float overhead = smoothstep(.32, .94, dot(normalize(fireUp), view));
        float facing = max(0., dot(normalize(fireNormal), view));
        float core = facing * mix(1. - smoothstep(.05, .72, fireHeight), fireHeight, overhead);
        float tip = mix(1. - smoothstep(.32, 1., fireHeight), .68, overhead);
        diffuseColor.rgb = mix(vec3(1.4, .10, .008), vec3(3., 1.55, .32), core * core);
        diffuseColor.a *= smoothstep(.12, .98, facing) * smoothstep(0., .26, fireHeight) * tip;
      `);
    };
  }

  update(seconds: number, fade: number) {
    this.age.value = seconds;
    this.material.opacity = .7 * fade;
  }
}
