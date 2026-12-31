import { clipAt, quickWeaponLabel } from './pov-time';
import { AmbientLight, DirectionalLight, Group, LoadingManager, Mesh, Object3D, PerspectiveCamera, Quaternion, Vector3, Scene, Texture, WebGLRenderer } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';

type Clip = { duration: number; frames: number[][] };
type Manifest = { limitation?:string; missing?: string[]; base: string; model: string; names: string[]; clips: { idle: Clip; shoot1?: Clip; reload?: Clip; draw?: Clip } };
type Rig = { warning: string; weapon: string; root: Group; bones: (Object3D | undefined)[]; data: Manifest };

export class ViewModel {
  private scene = new Scene();
  private camera = new PerspectiveCamera(56, 1, .01, 4);
  private wanted = '';
  private generation = 0;
  private visible = true;
  private deferred = false;
  private rig?: Rig;
  private previous?: Rig;
  private nextPosition = new Vector3();
  private nextRotation = new Quaternion();
  private time = 0;
  private shot = Infinity;
  private drawAge = Infinity;
  private reloadAge = Infinity;
  private message = document.createElement('span');
  private fetchRig?: (weapon: string) => Promise<Manifest>;
  set request(loader: (weapon: string) => Promise<Manifest>) {
    this.fetchRig = loader;
    // The user can enter POV before the map has finished loading.
    const pending = this.wanted;
    if (pending && !this.rig) {
      this.wanted = '';
      this.update(pending, this.time, this.shot, this.drawAge, this.reloadAge);
    }
  }

  constructor(private invalidate: () => void, private disposeObject: (obj: Object3D) => void) {
    const light = new DirectionalLight(0xffecd4, 2.45);
    light.position.set(-2, 4, 1);
    this.scene.add(new AmbientLight(0xdce9ff, 1.82), light);
    this.message.style.cssText = 'position:fixed;bottom:15%;left:50%;transform:translateX(-50%);background:#11151aee;color:#ffaa55;font:12px sans-serif;pointer-events:none;z-index:5';
    document.body.append(this.message);
  }

  private release(root: Object3D) {
    const textures = new Set<Texture>();
    root.traverse(node => {
      if (!(node instanceof Mesh)) return;
      for (const material of [node.material].flat())
        for (const value of Object.values(material)) if (value instanceof Texture) textures.add(value);
    });
    textures.forEach(texture => { texture.dispose(); texture.image?.close?.(); });
    this.disposeObject(root);
  }

  // The profiler counts all outstanding I/O, including superseded GLBs.
  // Only the current generation can satisfy (or block) a preparation retry.
  pending = 0;
  private loadingGeneration?: number;
  private get loadingWanted() { return this.loadingGeneration === this.generation; }
  onLoadStart?: () => void;
  drawnClip = '';
  portableStatus() {
    if(!this.wanted)return 'не активен';
    const kind=quickWeaponLabel(this.wanted)||'другой предмет';
    return kind+' · '+(this.rig?this.coverage():this.loadingWanted?'загрузка':'нет модели');
  }
  coverage() {
    if (!this.rig || !this.wanted) return 'нет активной модели';
    const available = ['idle','draw','shoot1','reload'].filter(k=>Object.hasOwn(this.rig!.data.clips,k));
    return (this.rig.warning ? 'частично' : 'загружена')+' · '+available.join('/');
  }

  setVisible(visible: boolean) {
    this.visible = visible;
    // Preparation can finish after the desktop has switched back to 2D.
    if (visible && this.deferred) {
      this.deferred = false;
      this.retryMissing();
    }
  }

  update(weapon: string, time: number, shot: number, drawAge = Infinity, reloadAge = Infinity) {
    this.drawAge = drawAge;
    this.reloadAge = reloadAge;
    const crosshair = document.getElementById('pov-aim');
    if (crosshair) crosshair.toggleAttribute('hidden', !weapon || /^(awp|ssg 08|scar-20|g3sg1)$/i.test(weapon));
    this.time = time;
    this.shot = shot;
    if (weapon === this.wanted) return;
    this.deferred = false;
    this.wanted = weapon;
    const generation = ++this.generation;
    this.message.textContent = '';
    if (!weapon || !this.fetchRig) return;
    if (this.rig?.weapon === weapon) {
      this.message.textContent = this.rig.warning;
      return;
    }
    // Keep at most one detached original rig for A → B → A and reverse seeks.
    const reuse = this.previous?.weapon === weapon ? this.previous : undefined;
    if (this.rig) {
      if (this.previous && !reuse) this.release(this.previous.root);
      this.scene.remove(this.rig.root);
      this.previous = this.rig;
    } else if (reuse) this.previous = undefined;
    this.rig = reuse;
    if (reuse) {
      this.scene.add(reuse.root);
      this.message.textContent = reuse.warning;
      this.invalidate();
      return;
    }
    if (!this.visible) {
      this.deferred = true;
      return;
    }
    this.message.textContent = 'POV · загрузка ' + weapon;
    this.onLoadStart?.();
    this.loadingGeneration = generation;
    this.pending++;
    this.load(weapon, generation).catch(error => {
      if (generation === this.generation) this.message.textContent = 'POV без модели рук · ' + weapon + ' · ' + String(error);
    }).finally(() => {
      this.pending--;
      if (this.loadingGeneration === generation) this.loadingGeneration = undefined;
    });
  }

  resetReplay() {
    this.generation++;
    this.deferred = false;
    this.fetchRig = undefined;
    this.wanted = this.message.textContent = '';
    if (this.rig) {
      this.scene.remove(this.rig.root);
      this.release(this.rig.root);
    }
    if (this.previous) this.release(this.previous.root);
    this.rig = this.previous = undefined;
  }

  missingQuickRig() {
    return !this.rig && !this.loadingWanted && !!quickWeaponLabel(this.wanted);
  }

  retryMissing() {
    if (this.wanted && !this.rig && !this.loadingWanted) this.retry(this.wanted);
  }

  retry(weapon: string) {
    if (this.previous?.weapon === weapon) {
      this.release(this.previous.root);
      this.previous = undefined;
    }
    // Death or leaving POV clears wanted but keeps the last rig for reuse.
    // Invalidate that revision too, without loading again until POV resumes.
    if (this.rig?.weapon === weapon) {
      this.scene.remove(this.rig.root);
      this.release(this.rig.root);
      this.rig = undefined;
    }
    if (this.wanted !== weapon) return;
    this.wanted = '';
    this.update(weapon, this.time, this.shot, this.drawAge, this.reloadAge);
  }

  private async load(weapon: string, generation: number) {
    const data = await this.fetchRig!(weapon);
    if (generation !== this.generation) return;
    const manager = new LoadingManager();
    let missing = '';
    manager.onError = url => { missing = url.split('/').pop() || 'текстура'; };
    const loader = new GLTFLoader(manager);
    const root = new Group();
    try {
      const arms = (await loader.loadAsync(data.base + 'arms.glb')).scene;
      root.add(arms);
      if (generation !== this.generation) return;
      const gun = (await loader.loadAsync(data.base + data.model + '.glb')).scene;
      root.add(gun);
      if (generation !== this.generation) return;
      const socket = arms.getObjectByName('wpn');
      const origin = gun.getObjectByName('weapon');
      if (!socket || !origin) throw Error('Несовместимый скелет оружия');
      origin.position.setScalar(0);
      origin.quaternion.identity();
      const hd = gun.children.some(node => node.name.endsWith('body_hd'));
      root.traverse(node => {
        if (node instanceof Mesh) {
          node.frustumCulled = false;
          if (hd && node.name.endsWith('body_legacy')) node.visible = false;
        }
      });
      // Keep skinned meshes and joints under the same world transform.
      socket.add(gun);
      root.quaternion.set(-.5, .5, .5, .5);
      root.position.set(.022, -.014, 0);
      const bones = data.names.map(name => arms.getObjectByName(name));
      const warnings = [];
      if (data.limitation) warnings.push(data.limitation);
      if (missing) warnings.push('не загружено ' + missing);
      if (data.missing?.length) warnings.push('нет анимаций ' + data.missing.join(', '));
      const warning = warnings.length ? 'POV · ' + warnings.join(' · ') : '';
      this.rig = { weapon, root, data, bones, warning };
      this.scene.add(root);
      this.message.textContent = warning;
      this.invalidate();
    } finally {
      if (this.rig?.root !== root) this.release(root);
    }
  }

  draw(renderer: WebGLRenderer, aspect: number) {
    if (!this.wanted || !this.rig) return;
    const { data, bones } = this.rig;
    const [action,t] = clipAt(data.clips, this.time, this.shot, this.drawAge, this.reloadAge);
    this.drawnClip = action;
    const clip = data.clips[action]!;
    // Sample exported poses in demo time, independent of render FPS and seek direction.
    const cursor = t * (clip.frames.length - 1) / (clip.duration || 1);
    const index0 = Math.floor(cursor);
    const frame = clip.frames[index0], next = clip.frames[index0 + 1];
    const blend = cursor - index0;
    bones.forEach((bone, index) => {
      if (!bone) return;
      bone.position.fromArray(frame, index * 7);
      bone.quaternion.fromArray(frame, index * 7 + 3).normalize();
      if (next && blend > 0) {
        bone.position.lerp(this.nextPosition.fromArray(next, index * 7), blend);
        bone.quaternion.slerp(this.nextRotation.fromArray(next, index * 7 + 3).normalize(), blend);
      }
      bone.position.multiplyScalar(.0254);
    });
    // Retain a stable horizontal weapon footprint in a wide replay pane.
    this.camera.fov = 2 * Math.atan(Math.tan(28 * Math.PI / 180) * Math.min(1, (16/9) / aspect)) * 180 / Math.PI;
    this.camera.aspect = aspect;
    this.camera.updateProjectionMatrix();
    const clear = renderer.autoClear;
    try {
      renderer.autoClear = false;
      renderer.clearDepth();
      renderer.render(this.scene, this.camera);
    } finally {
      renderer.autoClear = clear;
    }
  }

  dispose() {
    this.resetReplay();
    this.message.remove();
    this.release(this.scene);
  }
}
