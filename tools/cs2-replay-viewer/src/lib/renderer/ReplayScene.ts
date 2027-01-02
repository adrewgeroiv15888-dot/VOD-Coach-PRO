import {CameraSample} from './camera-sample';
import { FollowCollision } from './follow-collision';
import {FrameProfile, renderRatio, type Quality} from './profile';
import { isSmokeEffect, smokeActive, smokeEnvelope } from '$lib/replay/smoke';
import { FireClusters } from './fire-surface';
import { smokeSurface, softenSmoke } from './smoke-surface';
import { probeSegment } from './segment';
import { povAction, eyeAt, scopeZoom } from './pov-time';
import { ViewModel } from './viewmodel';
import { fitMapShadow, mapShadowBounds, prepareWorldTransforms, takeMapSunDirection } from './static-world';
import { agentStride, stridePeriods } from './agent-stride';
import { clipKey, movementClip, ankleDistance, figureCycles, figurePose } from './locomotion';
import {
  AmbientLight,
  BackSide,
  AnimationMixer,
  Box3,
  BoxGeometry,
  BufferGeometry,
  CanvasTexture,
  CapsuleGeometry,
  CircleGeometry,
  Clock,
  Color,
  CylinderGeometry,
  DirectionalLight,
  DoubleSide,
  HemisphereLight,
  ACESFilmicToneMapping,
  PCFSoftShadowMap,
  Euler,
  Float32BufferAttribute,
  Group,
  InstancedMesh,
  Line,
  LineBasicMaterial,
  LoadingManager,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  Matrix4,
  NoBlending,
  NormalBlending,
  PerspectiveCamera,
  PlaneGeometry,
  Raycaster,
  Scene,
  SphereGeometry,
  SkinnedMesh,
  Sprite,
  Texture,
  SpriteMaterial,
  SRGBColorSpace,
  TextureLoader,
  Vector2,
  Vector3,
  Quaternion,
  WebGLRenderer
} from 'three';
import type { AnimationAction, AnimationClip, Material, Object3D } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { clone as cloneSkinnedModel } from 'three/examples/jsm/utils/SkeletonUtils.js';
import type {
  DroppedEquipment,
  FlashEvent,
  NadeEvent,
  NadeTrajectoryPoint,
  NoiseEvent,
  PlayerFrame,
  ReplayData,
  RoundData
} from '$lib/types/replay/replay_pb';
import { getWeaponIconPath } from '$lib/equipment-icons';
import { frameAt, indexFrames, latestFrameIndex, lerpAngleDegrees, type FrameIndex } from '$lib/replay';
import { teamTag } from '$lib/replay/hud';
import { hudTimeline } from '$lib/replay/hud-clock';
import { getRoundDisplayEndTick, getRoundForTick } from '$lib/replay/rounds';
import { SOURCE_UNIT_METERS, sourceToThree, sourceViewDirection } from './coordinates';
import { CompactMapBitmaps, softwareRenderer } from './map-bitmaps';
import { copyMapPaint, MapBindings, prepareMapDefaults, skipLightingTextures, sourceWater } from './map-materials';

export type CameraMode = 'free' | 'follow' | 'player';

const CT_COLOR = 0x62aef7;
const T_COLOR = 0xe7a451;
const DEAD_COLOR = 0x8d949c;
const HEALTH_GREEN = 0x35f28a;
const HEALTH_ORANGE = 0xffa52f;
const HEALTH_RED = 0xff4d5e;
const BOMB_PLANTED_COLOR = 0xf97316;
const BOMB_DEFUSED_COLOR = 0x8d949c;
const BOMB_EXPLODED_COLOR = 0xef3340;
const BOMB_MARKER_RADIUS = 9 * SOURCE_UNIT_METERS;
const BOMB_LABEL_HEIGHT = 0.85;
const BOMB_PRIMARY_LABEL_OFFSET = 1.35;
const BOMB_SECONDARY_LABEL_OFFSET = 0.42;
const PLAYER_NAME_LABEL_HEIGHT = 0.32;
const PLAYER_WEAPON_LABEL_HEIGHT = 0.27;
const PLAYER_NAME_LABEL_OFFSET = 0.7;
const PLAYER_WEAPON_LABEL_OFFSET = 0.38;
const PLAYER_INVENTORY_ICON_SIZE = 0.3;
const PLAYER_INVENTORY_ICON_GAP = 0.06;
const PLAYER_INVENTORY_OFFSET = 1.04;
const DROPPED_EQUIPMENT_ICON_SIZE = 0.62;
const DROPPED_EQUIPMENT_HEIGHT_OFFSET = 0.32;
const ROUND_CARRYOVER_DETECTION_TICKS = 16;
const ROUND_CARRYOVER_POSITION_DISTANCE_SQUARED = 64 * 64;
const LOS_MAX_DISTANCE_METERS = 300;
const LOS_RAYCAST_INTERVAL_MS = 500;
const LOS_GLOBAL_INTERVAL_MS = 100;
const COLLIDER_CELL_SIZE_METERS = 12;
const MAX_CELLS_PER_COLLIDER = 512;
const MOUSE_LOOK_SENSITIVITY = 0.0022;
const MAX_FULL_FLASH_DURATION_SECONDS = 5;
const MAX_FLASH_ALPHA = 255;
const FULL_FLASH_INTENSITY_THRESHOLD = 0.99;
const FIRST_PERSON_FLASH_FADE_START_RATIO = 0.6;
const PLAYER_FLASH_SHEET_WIDTH = 0.82;
const PLAYER_FLASH_SHEET_HEIGHT = 0.52;
const PLAYER_FLASH_SHEET_DISTANCE = 0.58;
const FIRST_PERSON_FLASH_DISTANCE = 0.02;
const NOISE_GROUND_OFFSET = 0.035;
const RUNNING_NOISE_HOLD_TICKS = 28;
const RUNNING_NOISE_FADE_TICKS = 14;

const UTILITY_COLORS: Record<string, number> = {
  smoke: 0x858b91,
  flashbang: 0xffdf3a,
  hegrenade: 0xff8c24,
  molotov: 0xe3483e,
  incendiary: 0xe3483e,
  decoy: 0x8b5a2b
};

const SOLID_PHYSICS_NAMES = new Set([
  'func_brush',
  'func_clip_vphysics',
  'prop_door_rotating',
  'prop_dynamic',
  'prop_physics_multiplayer'
]);

interface PlayerVisual {
  body: Group;
  bodyMaterial: MeshStandardMaterial;
  leftArm: Mesh<CylinderGeometry, MeshStandardMaterial>;
  rightArm: Mesh<CylinderGeometry, MeshStandardMaterial>;
  leftLeg: Mesh<CylinderGeometry, MeshStandardMaterial>;
  rightLeg: Mesh<CylinderGeometry, MeshStandardMaterial>;
  leftBoot: Object3D;
  rightBoot: Object3D;
  cycles?: Float32Array;
  lowPolyParts: Object3D[];
  agentModel: Object3D | null;
  agentMixer: AnimationMixer | null;
  agentActions: {
    idle: AnimationAction | null;
    walk: AnimationAction | null;
    run: AnimationAction | null;
    clips?: Map<string, AnimationClip>;
    periods?: ReadonlyMap<string, number>;
    stride?: ReturnType<typeof agentStride>;
    crouch?: AnimationAction; death?: AnimationAction;
    current: AnimationAction | null;
  };
  agentSide: number;
  healthBar: Group;
  healthFill: Mesh<PlaneGeometry, MeshBasicMaterial>;
  nameLabel: Sprite;
  weaponLabel: Sprite;
  inventory: Group;
  inventoryKey: string;
  flashSheet: Mesh<PlaneGeometry, MeshBasicMaterial>;
  sightLine: Mesh<CylinderGeometry, MeshBasicMaterial>;
  eye: Vector3;
  direction: Vector3;
  sightDistance: number;
  alive: boolean;
  lastSightUpdate: number;
}

interface DroppedEquipmentVisual {
  item: DroppedEquipment;
  icon: Sprite;
}

interface UtilityVisual {
  nade: NadeEvent;
  points: NadeTrajectoryPoint[];
  trajectory: Line<BufferGeometry, LineBasicMaterial> | null;
  projectile: Mesh | null;
  effect: Mesh<BufferGeometry, MeshBasicMaterial> | null;
}

interface NoiseVisual {
  circle: Mesh<CircleGeometry, MeshBasicMaterial>;
}

interface MuzzleFlashEvent {
  shooter: bigint;
  startTick: number;
  endTick: number;
  position: Vector3;
}

interface FlashVisibility {
  initialIntensity: number;
  remainingRatio: number;
}

function isDeathMotion(clip: AnimationClip) {
  return /death|die_/i.test(clip.name) && !/death_poses/i.test(clip.name) &&
    clip.duration > 0 && clip.tracks.some(track => track.times.length > 1);
}

export class ReplayScene {
  readonly viewModel = new ViewModel(() => { this.frameDirty = true; }, root => this.disposeObject(root));
  private shots = new Map<bigint, number[]>();
  private reloads = new Map<bigint, number[]>();
  private readonly scene = new Scene();
  // Map exports omit the Source 2 sky. A camera-centred dome keeps the
  // horizon level under pitch changes without writing depth or casting shadows.
  private readonly sky = new Mesh(new SphereGeometry(5000, 32, 32),
    new MeshBasicMaterial({ side: BackSide, depthWrite: false, vertexColors: true, toneMapped: false }));
  private readonly camera = new PerspectiveCamera(73.74, 1, 0.01, 10_000);
  private readonly renderer: WebGLRenderer;
  private readonly sunLight: DirectionalLight;
  private readonly clock = new Clock();
  private readonly players = new Group();
  private readonly utilities = new Group();
  private readonly droppedEquipment = new Group();
  private readonly noises = new Group();
  private readonly muzzleFlashes = new Group();
  private readonly muzzleFlashEvents: MuzzleFlashEvent[] = [];
  private readonly activeMuzzleFlashIndices: number[] = [];
  private muzzleFlashInstances: InstancedMesh<SphereGeometry, MeshBasicMaterial> | null = null;
  private readonly muzzleFlashMatrix = new Matrix4();
  private readonly muzzleFlashQuaternion = new Quaternion();
  private readonly muzzleFlashScale = new Vector3();
  private readonly muzzleFlashColor = new Color(0xffc36a);
  private readonly hiddenMuzzleFlashMatrix = new Matrix4().makeScale(0, 0, 0);
  private readonly playerVisuals = new Map<bigint, PlayerVisual>();
  private readonly agentTemplates = new Map<number, { scene: Object3D; animations: AnimationClip[] }>();
  private readonly agentTextures = new Set<Texture>();
  private readonly utilityVisuals: UtilityVisual[] = [];
  private readonly droppedEquipmentVisuals: DroppedEquipmentVisual[] = [];
  private readonly noiseVisuals: NoiseVisual[] = [];
  private readonly flashEventsBySteamId = new Map<bigint, FlashEvent[]>();
  private noiseEvents: NoiseEvent[] = [];
  private maxNoiseLookbackTicks = 1;
  private droppedEquipmentCarryovers = new WeakSet<DroppedEquipment>();
  private readonly equipmentTextureLoader = new TextureLoader();
  private readonly equipmentTextures = new Map<string, ReturnType<TextureLoader['load']>>();
  private readonly effectTextures = new Map<string, CanvasTexture>();
  private bombMarker: Mesh<SphereGeometry, MeshBasicMaterial> | null = null;
  private bombPrimaryLabel: Sprite | null = null;
  private bombSecondaryLabel: Sprite | null = null;
  private bombPrimaryText = '';
  private bombSecondaryText = '';
  private readonly deathTicks = new Map<bigint, number[]>();
  private readonly pressedKeys = new Set<string>();
  private followCollision = new FollowCollision();
  private readonly raycaster = new Raycaster();
  private readonly raycastHits: ReturnType<Raycaster['intersectObjects']> = [];
  private readonly lookEuler = new Euler(0, 0, 0, 'YXZ');
  private readonly mapCenter = new Vector3();
  private cameraRegion?: { center: Vector3; count: number; fragments: {mesh:Mesh; bounds:Box3}[] };
  private readonly cameraFragments: { mesh: Mesh; bounds: Box3 }[] = [];
  private readonly mapColliders: Object3D[] = [];
  private readonly colliderGrid = new Map<string, Object3D[]>();
  private readonly globalColliders: Object3D[] = [];
  private readonly raycastCandidates: Object3D[] = [];
  private readonly raycastCandidateSet = new Set<Object3D>();
  private readonly visitedRayCells = new Set<string>();
  private replay: ReplayData | null = null;
  private frames: FrameIndex = new Map();
  private tick = 0;
  private selectedPlayer: bigint | null = null;
  private selectedNade = -1;
  private cameraMode: CameraMode = 'free';
  private animationFrame = 0;
  private resizeObserver: ResizeObserver;
  private mapRoot: Group | null = null;
  private mapBindingReport = '';
  private physicsRoot: Group | null = null;
  private analysisMode = false;
  teamTags = false;
  private showAnalysisOverlays = false;
  private readonly analysisMaterials = new Map<Material, MeshBasicMaterial>();
  private looking = false;
  private readonly pendingSightLines = new Set<PlayerVisual>();
  private sightCursor = 0;
  private lastSightRaycast = -Infinity;
  private showSightLines = false;
  private sightLineLength = LOS_MAX_DISTANCE_METERS;
  private sightLineOpacity = 0.5;
  private sightLineWidth = 5;
  private showDroppedWeapons = true;
  private showDroppedUtility = true;
  private showDroppedC4 = true;
  private showDroppedDefuseKit = true;
  private showPlayerUtilities = true;
  private showPlayerC4 = true;
  private showPlayerDefuseKit = true;
  private showNoiseCircles = false;
  private noiseForSelectedPlayer = false;
  private showCtNoiseCircles = true;
  private showTNoiseCircles = true;
  private enabledNoiseSources: Record<string, boolean> = {};
  private noiseOpacity = 0.15;
  private movementSpeed = 36;
  private zoomSpeed = 1;
  private movementKeys = { forward: 'KeyW', left: 'KeyA', backward: 'KeyS', right: 'KeyD' };
  private pointerStart: { x: number; y: number } | null = null;
  private pointerTravelDistance = 0;
  private onPlayerSelect: ((steamId: bigint) => void) | null = null;
  private onCameraMovement: (() => void) | null = null;
  private readonly firstPersonFlashOverlay: Mesh<PlaneGeometry, MeshBasicMaterial>;

  private readonly software: boolean;
  readonly profile = new FrameProfile();
  playback = false;
  private submitMs = 0;
  private comparison?: CameraSample;
  get comparing() { return !!this.comparison; }
  stopComparison(reason:string) { this.comparison?.stop(reason); }

  compareCameras(done:(report:string)=>void) {
    if (this.comparison || this.profile.measuring || !this.playback || this.cameraMode==='free') return false;
    const sample = new CameraSample(this.renderer.getContext() as WebGL2RenderingContext, text=>{
      this.comparison=undefined;
      this.profile.onInterrupt=undefined;
      done(text);
    });
    this.comparison=sample;
    this.profile.onInterrupt=reason=>{
      if (reason==='камера' || reason==='загрузка ресурсов') sample.split(reason);
      else sample.stop(reason);
    };
    sample.observe(this.sunLight.shadow,Array.from(this.playerVisuals.values(),v=>v.body));
    return true;
  }

  setQuality(mode: Quality) {
    this.profile.reset();
    this.renderer.setPixelRatio(renderRatio(mode, devicePixelRatio));
    this.resize();
  }

  modelState() {
    let bound=0, fallback=0;
    for (const v of this.playerVisuals.values()) {
      if(v.body.visible) v.agentModel ? bound++ : fallback++;
    }
    return {ct:this.agentTemplates.has(3),t:this.agentTemplates.has(2),bound,fallback};
  }

  mapLightingReport() {
    if (!this.mapBindingReport) return 'Карта · материал и свет неизвестны';
    const mode = this.analysisMode ? 'анализ · упрощённые материалы' : 'игровой';
    const sun = this.sunLight, renderer = this.renderer;
    const ambient = this.scene.children.find(node => node instanceof AmbientLight);
    const sky = this.scene.children.find(node => node instanceof HemisphereLight);
    return this.mapBindingReport + '\nРежим ' + mode +
      ' · ' + (renderer.toneMapping === ACESFilmicToneMapping ? 'ACES' : 'тон ?') +
      ' × ' + renderer.toneMappingExposure + (renderer.outputColorSpace === SRGBColorSpace ? ' → sRGB' : ' → ?') +
      '\nСвет · фон ' + (ambient?.intensity ?? '?') + ' · полусфера ' + (sky?.intensity ?? '?') +
      ' · солнце ' + sun.intensity + ' · тени ' +
      (renderer.shadowMap.enabled && sun.castShadow ? sun.shadow.mapSize.x : 'выкл');
  }

  portableModels() {
    const {ct,t,bound,fallback}=this.modelState();
    return 'CT/T загружены '+[ct,t].map(ok=>ok?'да':'нет').join('/')+
      ' · модели/фигуры в кадре '+bound+'/'+fallback+' · POV '+this.viewModel.portableStatus();
  }

  agentCoverage() {
    return [3,2].map(side => {
      const team = side === 3 ? 'CT' : 'T';
      const model = this.agentTemplates.get(side);
      if (!model) return team + ' · нет загруженной модели';
      const names = model.animations.map(c => clipKey(c.name));
      const has = (pattern: RegExp) => names.some(name => pattern.test(name)) ? 'есть' : 'нет';
      return team + ' · idle ' + has(/idle|stand/) + ' · ходьба ' + has(/walk/) +
        ' · бег ' + has(/run/) + ' · приседание ' + has(/crouch|duck/) +
        ' · смерть ' + (model.animations.some(isDeathMotion) ? 'типовая' : 'нет клипа');
    }).join('\n');
  }

  private activeSmoke = false;

  sampleContext() {
    const gl = this.renderer.getContext();
    const kind = this.software ? 'software' : gl.getExtension('WEBGL_debug_renderer_info') ? 'вероятно hardware' : '?';
    return [
      kind+' · viewport '+this.canvas.clientWidth+'×'+this.canvas.clientHeight+
        ' · buffer '+gl.drawingBufferWidth+'×'+gl.drawingBufferHeight,
      this.cameraMode+' · '+(this.analysisMode?'анализ':'игровой')+
        ' · карта '+(this.mapRoot?'загружена':'нет')+' · модели CT/T '+
        [3,2].map(side=>this.agentTemplates.has(side)?'есть':'нет').join('/'),
      'POV в начале · '+this.viewModel.coverage()
    ].join('\n');
  }

  sampleEnd(player:bigint|null, start:number) {
    const {render,memory} = this.renderer.info;
    const shot = player && this.latestTickAtOrBefore(this.shots.get(player) ?? [],this.tick);
    let original = 0, fallback = 0;
    for (const v of this.playerVisuals.values()) {
      if (v.body.visible) v.agentModel ? original++ : fallback++;
    }
    return [
      'К завершению · tick '+Math.floor(this.tick)+' · calls '+render.calls+' · triangles '+render.triangles+
        ' · geometries '+memory.geometries+' · textures '+memory.textures,
      'Включённые модели / упрощённые '+original+'/'+fallback+
        ' · последний shooting игрока в окне (tick) '+(shot && shot>=start?shot:'—')
    ].join('\n');
  }

  diagnostics() {
    const gl = this.renderer.getContext();
    const debug = gl.getExtension('WEBGL_debug_renderer_info');
    const name = gl.getParameter(debug?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER);
    const kind = this.software ? 'Программный' : debug ? 'Вероятно аппаратный' : 'Тип неизвестен';
    const {render, memory} = this.renderer.info;
    const time = this.profile.summary();
    return [
      kind + ' · ' + name,
      gl.drawingBufferWidth + ' × ' + gl.drawingBufferHeight + ' · MSAA ' + (gl.getContextAttributes()?.antialias ? 'вкл' : 'выкл'),
      time ? 'Интервалы кадров (' + time.n + ') · p50 ' + time.p50.toFixed(1) + ' мс · p95 ' + time.p95.toFixed(1) + ' мс'
        : 'Для замера запустите воспроизведение',
      'Последний кадр · CPU отправка ' + this.submitMs.toFixed(1) + ' мс',
      'Вызовы отрисовки ' + render.calls + ' · треугольники ' + render.triangles,
      'Геометрии ' + memory.geometries + ' · текстуры ' + memory.textures
    ].join('\n');
  }

  private frameDirty = true;
  private readonly drawnCamera = new Matrix4();
  private readonly drawnProjection = new Matrix4();

  constructor(private readonly canvas: HTMLCanvasElement) {
    this.viewModel.onLoadStart = () => this.profile.interrupt('загрузка ресурсов');
    this.renderer = new WebGLRenderer({ canvas, antialias: true, logarithmicDepthBuffer: true });
    this.software = softwareRenderer(this.renderer.getContext());
    // Aggregate world, hands and flash instead of reporting only the last pass.
    this.renderer.info.autoReset = false;
    this.renderer.outputColorSpace = SRGBColorSpace;
    this.renderer.toneMapping = ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 0.95;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = PCFSoftShadowMap;
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    const normals = this.sky.geometry.getAttribute('normal');
    const colors = new Float32Array(normals.count * 3);
    const zenith = new Color(0x6da6db);
    for (let i = 0; i < normals.count; i++) {
      const height = Math.max(0, normals.getY(i));
      new Color(0xfff6e8).lerp(zenith, Math.sqrt(height)).toArray(colors, i * 3);
    }
    this.sky.geometry.setAttribute('color', new Float32BufferAttribute(colors, 3));
    this.sky.renderOrder = -1;
    this.scene.add(this.sky);
    this.scene.add(new AmbientLight(0xfff5e9, 0.65));
    this.scene.add(new HemisphereLight(0xdce9ff, 0xb99f88, 1.7));
    this.sunLight = new DirectionalLight(0xffefd8, 1.65);
    this.sunLight.position.set(1000, 2200, 600);
    this.sunLight.castShadow = true;
    // On CPU rasterizers cache the static world shadow. Moving actors must
    // stay out of this pass to avoid leaving a shadow at their spawn point.
    this.sunLight.shadow.autoUpdate = !this.software;
    this.sunLight.shadow.mapSize.set(2048, 2048);
    this.sunLight.shadow.bias = -0.00015;
    this.sunLight.shadow.normalBias = 0.025;
    this.sunLight.shadow.camera.near = 1;
    this.sunLight.shadow.camera.far = 6000;
    this.scene.add(this.sunLight, this.players, this.utilities, this.droppedEquipment, this.noises, this.muzzleFlashes, this.camera);

    this.firstPersonFlashOverlay = new Mesh(
      new PlaneGeometry(1, 1),
      new MeshBasicMaterial({
        color: 0xffffff,
        transparent: true,
        opacity: 0,
        depthTest: false,
        depthWrite: false,
        side: DoubleSide
      })
    );
    this.firstPersonFlashOverlay.position.z = -FIRST_PERSON_FLASH_DISTANCE;
    this.firstPersonFlashOverlay.renderOrder = 10_000;
    this.firstPersonFlashOverlay.frustumCulled = false;
    this.firstPersonFlashOverlay.visible = false;
    this.camera.add(this.firstPersonFlashOverlay);

    this.camera.position.set(30, 45, 30);
    this.camera.lookAt(0, 0, 0);

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(canvas);
    canvas.tabIndex = 0;
    window.addEventListener('keydown', this.handleKeyDown);
    window.addEventListener('keyup', this.handleKeyUp);
    window.addEventListener('blur', this.clearInputState);
    window.addEventListener('pointerup', this.handlePointerUp);
    document.addEventListener('pointerlockchange', this.handlePointerLockChange);
    canvas.addEventListener('pointerdown', this.handlePointerDown);
    canvas.addEventListener('pointermove', this.handlePointerMove);
    canvas.addEventListener('wheel', this.handleWheel, { passive: false });
    this.resize();
    this.render();
  }

  setRendering(active: boolean): void {
    if (!active) this.comparison?.stop('окно скрыто');
    this.viewModel.setVisible(active);
    if (!active) {
      cancelAnimationFrame(this.animationFrame);
      this.animationFrame = 0;
      this.clearInputState();
    } else if (!this.animationFrame) {
      this.resize();
      this.animationFrame = requestAnimationFrame(this.render);
    }
  }

  dispose(): void {
    this.comparison?.stop('закрытие');
    this.viewModel.dispose();
    this.disposeObject(this.sky);
    cancelAnimationFrame(this.animationFrame);
    this.resizeObserver.disconnect();
    window.removeEventListener('keydown', this.handleKeyDown);
    window.removeEventListener('keyup', this.handleKeyUp);
    window.removeEventListener('blur', this.clearInputState);
    window.removeEventListener('pointerup', this.handlePointerUp);
    document.removeEventListener('pointerlockchange', this.handlePointerLockChange);
    this.canvas.removeEventListener('pointerdown', this.handlePointerDown);
    this.canvas.removeEventListener('pointermove', this.handlePointerMove);
    this.canvas.removeEventListener('wheel', this.handleWheel);
    if (document.pointerLockElement === this.canvas) document.exitPointerLock();
    this.canvas.style.cursor = '';
    this.disposeObject(this.players);
    this.agentTemplates.forEach((template) => this.disposeObject(template.scene));
    this.agentTemplates.clear();
    this.agentTextures.forEach((texture) => texture.dispose());
    this.agentTextures.clear();
    this.disposeObject(this.utilities);
    this.disposeObject(this.droppedEquipment);
    this.disposeObject(this.noises);
    this.disposeObject(this.muzzleFlashes);
    this.muzzleFlashInstances = null;
    this.muzzleFlashEvents.length = 0;
    this.activeMuzzleFlashIndices.length = 0;
    if (this.mapRoot) this.disposeMapRoot(this.mapRoot);
    this.disposeObject(this.firstPersonFlashOverlay);
    if (this.physicsRoot) this.disposeObject(this.physicsRoot);
    this.analysisMaterials.forEach((material) => material.dispose());
    this.equipmentTextures.forEach((texture) => texture.dispose());
    this.equipmentTextures.clear();
    this.effectTextures.forEach((texture) => texture.dispose());
    this.effectTextures.clear();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }

  hudAt = hudTimeline<ReplayData['rounds'][number]>([], [], 0);

  resetHudTimeline(): void {
    this.hudAt = hudTimeline<ReplayData['rounds'][number]>([], [], 0);
    this.hideBombMarker();
  }

  // The web viewer retains the scene, camera and roster across validated frame windows.
  setFrameWindow(frames:FrameIndex):void {
    this.frames=frames;
    for (const visual of this.playerVisuals.values()) {
      visual.agentActions.stride = undefined;
      visual.cycles = undefined;
    }
    this.deathTicks.clear();
    for(const [id,samples] of frames)this.deathTicks.set(id,this.findDeathTicks(samples));
  }

  setReplay(replay: ReplayData, frames: FrameIndex = indexFrames(replay)): void {
    this.comparison?.stop('смена повтора');
    this.replay = replay;
    this.hudAt = hudTimeline(replay.rounds, replay.bombs, replay.header?.tickRate ?? 0);
    this.frames = frames;
    this.clearGroup(this.players);
    this.clearGroup(this.utilities);
    this.clearGroup(this.droppedEquipment);
    this.clearGroup(this.noises);
    this.clearGroup(this.muzzleFlashes);
    this.muzzleFlashInstances = null;
    this.muzzleFlashEvents.length = 0;
    this.activeMuzzleFlashIndices.length = 0;
    this.playerVisuals.clear();
    this.utilityVisuals.length = 0;
    this.droppedEquipmentVisuals.length = 0;
    this.noiseVisuals.length = 0;
    this.flashEventsBySteamId.clear();
    this.noiseEvents = [...replay.noises].sort((left, right) => left.tick - right.tick);
    this.shots.clear();
    this.reloads.clear();
    for (const noise of this.noiseEvents) {
      const index = noise.noiseType === 'shooting' ? this.shots :
        noise.noiseType === 'weapon_reload' ? this.reloads : undefined;
      if (!index) continue;
      if (!index.has(noise.steamId)) index.set(noise.steamId, []);
      index.get(noise.steamId)!.push(noise.tick);
    }
    this.maxNoiseLookbackTicks = this.noiseEvents.reduce((maximum, noise) => {
      const runningTail = this.normalizeNoiseType(noise.noiseType) === 'running'
        ? RUNNING_NOISE_HOLD_TICKS + RUNNING_NOISE_FADE_TICKS
        : 0;
      return Math.max(maximum, Math.max(1, noise.endTick - noise.tick) + runningTail);
    }, 1);
    for (const flash of replay.flashes) {
      const events = this.flashEventsBySteamId.get(flash.playerSteamId);
      if (events) events.push(flash);
      else this.flashEventsBySteamId.set(flash.playerSteamId, [flash]);
    }
    for (const events of this.flashEventsBySteamId.values()) {
      events.sort((left, right) => left.tick - right.tick);
    }
    this.droppedEquipmentCarryovers = this.buildDroppedEquipmentCarryoverSet(replay);
    this.createMuzzleFlashVisuals(replay.noises);
    this.bombMarker = null;
    this.bombPrimaryLabel = null;
    this.bombSecondaryLabel = null;
    this.bombPrimaryText = '';
    this.bombSecondaryText = '';
    this.deathTicks.clear();

    for (const player of replay.players) {
      const material = new MeshStandardMaterial({
        color: player.team === 3 ? CT_COLOR : T_COLOR,
        roughness: 0.78,
        metalness: 0.02
      });
      const body = new Group();
      body.name = player.name;
      body.userData.steamId = player.steamId;
      const torso = new Mesh(
        new CapsuleGeometry(9 * SOURCE_UNIT_METERS, 30 * SOURCE_UNIT_METERS, 3, 6),
        material
      );
      torso.position.y = 0.02;
      const head = new Mesh(new SphereGeometry(7 * SOURCE_UNIT_METERS, 8, 6), material);
      head.position.y = 21 * SOURCE_UNIT_METERS;
      const armGeometry = new CylinderGeometry(3.2 * SOURCE_UNIT_METERS, 3.2 * SOURCE_UNIT_METERS, 25 * SOURCE_UNIT_METERS, 6);
      // Rotate around the shoulders and hips, not the cylinder centres.
      armGeometry.translate(0,-8 * SOURCE_UNIT_METERS,0);
      const leftArm = new Mesh(armGeometry, material);
      leftArm.position.set(-11 * SOURCE_UNIT_METERS, 10 * SOURCE_UNIT_METERS, 0);
      leftArm.rotation.z = -0.12;
      const rightArm = new Mesh(armGeometry, material);
      rightArm.position.set(11 * SOURCE_UNIT_METERS, 10 * SOURCE_UNIT_METERS, 0);
      rightArm.rotation.z = 0.12;
      const legGeometry = new CylinderGeometry(3.8 * SOURCE_UNIT_METERS, 4.4 * SOURCE_UNIT_METERS, 27 * SOURCE_UNIT_METERS, 6);
      legGeometry.translate(0,-13.5 * SOURCE_UNIT_METERS,0);
      const leftLeg = new Mesh(legGeometry, material);
      leftLeg.position.set(-4.5 * SOURCE_UNIT_METERS, -3.5 * SOURCE_UNIT_METERS, 0);
      const rightLeg = new Mesh(legGeometry, material);
      rightLeg.position.set(4.5 * SOURCE_UNIT_METERS, -3.5 * SOURCE_UNIT_METERS, 0);

      // More readable tactical operator silhouette: helmet, plate carrier,
      // shoulder pads, knee protection, boots and a compact carried rifle.
      const armorMaterial = new MeshStandardMaterial({ color: 0x293746, roughness: 0.88 });
      const trimMaterial = new MeshStandardMaterial({ color: 0x101923, roughness: 0.94 });
      const helmetMaterial = new MeshStandardMaterial({
        color: player.team === 3 ? 0x426b91 : 0x987044,
        roughness: 0.72,
        metalness: 0.04
      });
      const vest = new Mesh(new BoxGeometry(17 * SOURCE_UNIT_METERS, 19 * SOURCE_UNIT_METERS, 9 * SOURCE_UNIT_METERS), armorMaterial);
      vest.position.set(0, 1.5 * SOURCE_UNIT_METERS, 1.2 * SOURCE_UNIT_METERS);
      const helmet = new Mesh(
        new SphereGeometry(7.5 * SOURCE_UNIT_METERS, 10, 7, 0, Math.PI * 2, 0, Math.PI * 0.58),
        helmetMaterial
      );
      helmet.position.set(0, 26 * SOURCE_UNIT_METERS, 0);
      const leftShoulder = new Mesh(new SphereGeometry(4.5 * SOURCE_UNIT_METERS, 7, 5), armorMaterial);
      leftShoulder.position.set(-11 * SOURCE_UNIT_METERS, 10 * SOURCE_UNIT_METERS, 0);
      const rightShoulder = new Mesh(new SphereGeometry(4.5 * SOURCE_UNIT_METERS, 7, 5), armorMaterial);
      rightShoulder.position.set(11 * SOURCE_UNIT_METERS, 10 * SOURCE_UNIT_METERS, 0);
      const leftKnee = new Mesh(new BoxGeometry(8 * SOURCE_UNIT_METERS, 7 * SOURCE_UNIT_METERS, 5 * SOURCE_UNIT_METERS), trimMaterial);
      leftKnee.position.set(0, -15.5 * SOURCE_UNIT_METERS, 2 * SOURCE_UNIT_METERS);
      const rightKnee = new Mesh(new BoxGeometry(8 * SOURCE_UNIT_METERS, 7 * SOURCE_UNIT_METERS, 5 * SOURCE_UNIT_METERS), trimMaterial);
      rightKnee.position.set(0, -15.5 * SOURCE_UNIT_METERS, 2 * SOURCE_UNIT_METERS);
      const leftBoot = new Mesh(new BoxGeometry(9 * SOURCE_UNIT_METERS, 6 * SOURCE_UNIT_METERS, 13 * SOURCE_UNIT_METERS), trimMaterial);
      leftBoot.geometry.translate(0,0,3 * SOURCE_UNIT_METERS);
      leftBoot.position.set(0, -ankleDistance * SOURCE_UNIT_METERS, 0);
      const rightBoot = new Mesh(new BoxGeometry(9 * SOURCE_UNIT_METERS, 6 * SOURCE_UNIT_METERS, 13 * SOURCE_UNIT_METERS), trimMaterial);
      rightBoot.geometry.translate(0,0,3 * SOURCE_UNIT_METERS);
      rightBoot.position.set(0, -ankleDistance * SOURCE_UNIT_METERS, 0);
      const bodyParts = [torso, head, leftArm, rightArm, leftLeg, rightLeg, vest, helmet,
        leftShoulder, rightShoulder];
      body.add(...bodyParts);
      leftLeg.add(leftKnee, leftBoot);
      rightLeg.add(rightKnee, rightBoot);
      bodyParts.push(leftKnee, rightKnee, leftBoot, rightBoot);
      for (const part of bodyParts) {
        part.userData.steamId = player.steamId;
        part.castShadow = !this.software;
        part.receiveShadow = true;
      }
      body.visible = false;

      const healthBar = new Group();
      const healthBack = new Mesh(
        new PlaneGeometry(1.24, 0.16),
        new MeshBasicMaterial({
          color: 0x111820,
          transparent: true,
          opacity: 0.45,
          depthTest: false,
          depthWrite: false
        })
      );
      const healthFill = new Mesh(
        new PlaneGeometry(1.16, 0.1),
        new MeshBasicMaterial({
          color: HEALTH_GREEN,
          transparent: true,
          opacity: 1,
          depthTest: false,
          depthWrite: false
        })
      );
      healthFill.position.z = 0.002;
      healthBack.renderOrder = 10;
      healthFill.renderOrder = 11;
      healthBar.add(healthBack, healthFill);
      healthBar.visible = false;

      const nameLabel = this.createPlayerLabel();
      const weaponLabel = this.createPlayerLabel();
      const inventory = new Group();
      inventory.visible = false;

      const flashSheet = new Mesh(
        new PlaneGeometry(PLAYER_FLASH_SHEET_WIDTH, PLAYER_FLASH_SHEET_HEIGHT),
        new MeshBasicMaterial({
          color: 0xffffff,
          transparent: true,
          opacity: 0,
          depthWrite: false,
          side: DoubleSide
        })
      );
      flashSheet.visible = false;
      flashSheet.renderOrder = 20;

      const sightLine = new Mesh(
        new CylinderGeometry(0.5, 0.5, 1, 10, 1, false),
        new MeshBasicMaterial({ color: player.team === 3 ? CT_COLOR : T_COLOR, transparent: true, opacity: 0.5 })
      );
      sightLine.visible = false;
      sightLine.frustumCulled = false;

      this.players.add(body, healthBar, nameLabel, weaponLabel, inventory, flashSheet, sightLine);
      this.playerVisuals.set(player.steamId, {
        body,
        bodyMaterial: material,
        leftArm,
        rightArm,
        leftLeg,
        rightLeg,
        leftBoot, rightBoot,
        lowPolyParts: bodyParts,
        agentModel: null,
        agentMixer: null,
        agentActions: { idle: null, walk: null, run: null, current: null },
        agentSide: 0,
        healthBar,
        healthFill,
        nameLabel,
        weaponLabel,
        inventory,
        inventoryKey: '',
        flashSheet,
        sightLine,
        eye: new Vector3(),
        direction: new Vector3(0, 0, 1),
        sightDistance: LOS_MAX_DISTANCE_METERS,
        alive: false,
        lastSightUpdate: -Infinity
      });
      this.deathTicks.set(player.steamId, this.findDeathTicks(this.frames.get(player.steamId) ?? []));
    }

    for (const nade of replay.nades) {
      const teamColor = nade.throwerTeam === 3 ? CT_COLOR : T_COLOR;
      const points3D = nade.trajectory3d.length >= 2 ? nade.trajectory3d : nade.trajectory;
      let trajectory: Line<BufferGeometry, LineBasicMaterial> | null = null;
      let projectile: Mesh | null = null;
      if (points3D.length > 0) {
        const points = points3D.map((point) => sourceToThree(point.x, point.y, point.z));
        const geometry = new BufferGeometry().setFromPoints(points);
        geometry.setDrawRange(0, 0);
        trajectory = new Line(geometry, new LineBasicMaterial({ color: teamColor }));
        trajectory.visible = false;
        projectile = this.createUtilityProjectile(nade.nadeType);
        projectile.visible = false;
        this.utilities.add(trajectory, projectile);
      }

      const effect = this.createUtilityEffect(nade);
      if (effect) {
        sourceToThree(nade.endX, nade.endY, nade.endZ, effect.position);
        if (effect.geometry instanceof CircleGeometry) effect.position.y += 0.035;
        effect.visible = false;
        this.utilities.add(effect);
      }
      this.utilityVisuals.push({ nade, points: points3D, trajectory, projectile, effect });
    }

    for (const item of replay.droppedEquipment) {
      const icon = this.createDroppedEquipmentIcon(item);
      this.droppedEquipment.add(icon);
      this.droppedEquipmentVisuals.push({ item, icon });
    }

    this.bombMarker = new Mesh(
      new SphereGeometry(BOMB_MARKER_RADIUS, 20, 14),
      new MeshBasicMaterial({ color: BOMB_PLANTED_COLOR })
    );
    this.bombMarker.visible = false;
    this.bombPrimaryLabel = this.createBombLabel();
    this.bombSecondaryLabel = this.createBombLabel();
    this.utilities.add(this.bombMarker, this.bombPrimaryLabel, this.bombSecondaryLabel);
    this.updateScene();
  }

  readonly assetReport:string[]=[];
  private inspectMaterials(root:Object3D,label:string) {
    const mats=new Set<Material>();
    const missing = new Map<string, number>();
    root.traverseVisible(obj => {
      if (!(obj instanceof Mesh)) return;
      const slots = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const material of slots) {
        mats.add(material);
        const map = (material as MeshStandardMaterial).map;
        if (!map) continue;
        // glTF KHR_texture_transform can select a non-default UV channel.
        const uv = map.channel ? 'uv' + map.channel : 'uv';
        if (!obj.geometry.getAttribute(uv)) missing.set(uv, (missing.get(uv) ?? 0) + 1);
      }
    });
    for (const [channel, count] of missing) {
      this.assetReport.push(label + ' · отсутствует канал ' + channel + ' для цветовой текстуры, привязок: ' + count);
    }
    let mapped=0;
    for(const material of mats){
      const texture=(material as MeshStandardMaterial).map;
      if(texture?.image){texture.colorSpace=SRGBColorSpace;mapped++}
    }
    this.assetReport.push(label+': '+(mapped?'цветовые текстуры '+mapped+'/'+mats.size:'нет цветовых текстур, показана геометрия'));
  }

  async loadPlayerModels(ctUrl: string | null, tUrl: string | null, signal?: AbortSignal, keepExisting = false) {
    this.comparison?.stop('загрузка моделей');
    this.profile.interrupt('загрузка ресурсов');
    const loadOptional = async (url: string | null, side: string) => {
      if (!url) {
        this.assetReport.push(side + ' · файл агента не экспортирован');
        return null;
      }
      const manager = new LoadingManager();
      manager.setURLModifier(path => path.replaceAll('\\', '/'));
      manager.onError = path => {
        if (signal?.aborted) return;
        const warning = side + ' · ресурс недоступен: ' + this.resourceLabel(path);
        if (!this.assetReport.includes(warning)) this.assetReport.push(warning);
      };
      try {
        const result = await new GLTFLoader(manager).loadAsync(url);
        if (signal?.aborted) { this.disposeObject(result.scene); return null; }
        const bounds = new Box3();
        result.scene.updateMatrixWorld(true);
        result.scene.traverse(object => {
          if (/first.?person|view.?model|defuse.?kit/i.test(object.name)) object.visible = false;
        });
        result.scene.traverseVisible(object => {
          if (!(object instanceof Mesh) || !object.geometry.getAttribute('position')) return;
          const materials = Array.isArray(object.material) ? object.material : [object.material];
          if (!materials.some(m => m.visible && (!m.transparent || m.opacity > 0))) return;
          object.geometry.computeBoundingBox();
          if (object.geometry.boundingBox) bounds.union(object.geometry.boundingBox.clone().applyMatrix4(object.matrixWorld));
        });
        const height = bounds.max.y - bounds.min.y;
        if (!Number.isFinite(height) || height <= 0.1) {
          this.disposeObject(result.scene);
          this.assetReport.push(side + ' · отсутствует видимая геометрия агента');
          return null;
        }
        this.inspectMaterials(result.scene,side);
        const clips = result.animations.filter(c =>
          !/viewmodel/i.test(c.name) && /idle|stand|walk|run|duck|crouch|death|die/i.test(c.name)
        );
        this.assetReport.push(side+(clips.length?' · клипы: '+clips.length:' · статическая модель'));
        if (!clips.some(isDeathMotion)) {
          this.assetReport.push(side + ' · нет клипа смерти, поза условная');
        }
        result.animations = clips;
        return result;
      } catch (error) {
        if (signal?.aborted) return null;
        if (!this.assetReport.includes(side + ' · ресурс недоступен: ' + this.resourceLabel(url))) {
          this.assetReport.push(side + " · ошибка чтения модели " + this.resourceLabel(url));
        }
        console.warn(`Unable to load ${side} player model; the other side can still be used.`, error);
        return null;
      }
    };
    const [ct, t] = await Promise.all([
      loadOptional(ctUrl, 'CT'),
      loadOptional(tUrl, 'T')
    ]);
    if (signal?.aborted) {
      if (ct) this.disposeObject(ct.scene);
      if (t) this.disposeObject(t.scene);
      signal.throwIfAborted();
    }
    if (ct) this.trackAgentTextures(ct.scene);
    if (t) this.trackAgentTextures(t.scene);
    const prepare = (gltf: Awaited<ReturnType<GLTFLoader['loadAsync']>> | null) => {
      if (!gltf) return null;
      const clips = gltf.animations || [];
      // Keep genuine CS2 agent geometry even when Source2Viewer cannot export
      // compatible animation clips for this game build. A static original agent
      // is preferable to silently replacing it with the synthetic capsule rig.
      return { scene: gltf.scene, animations: clips };
    };
    const ctTemplate = prepare(ct);
    this.comparison?.stop('обновление моделей');
    const tTemplate = prepare(t);
    for (const [side, previous] of this.agentTemplates) {
      if (!keepExisting && !(side === 3 ? ctTemplate : tTemplate)) {
        this.disposeObject(previous.scene);
        this.agentTemplates.delete(side);
      }
    }
    if (ctTemplate) {
      const previous = this.agentTemplates.get(3);
      if (previous && previous.scene !== ctTemplate.scene) this.disposeObject(previous.scene);
      this.agentTemplates.set(3, ctTemplate);
    }
    if (tTemplate) {
      const previous = this.agentTemplates.get(2);
      if (previous && previous.scene !== tTemplate.scene) this.disposeObject(previous.scene);
      this.agentTemplates.set(2, tTemplate);
    }
    for (const [steamId, visual] of this.playerVisuals) {
      const current = frameAt(this.frames.get(steamId) ?? [], this.tick);
      const player = this.replay?.players.find((candidate) => candidate.steamId === steamId);
      visual.agentSide = -1;
      this.attachAgentModel(visual, current?.[0].team || player?.team || 2);
    }
    this.updateScene();
    const attached = new Set([...this.playerVisuals.values()].filter(v => v.agentModel).map(v => v.agentSide));
    return { ct: attached.has(3), t: attached.has(2) };
  }

  private resourceLabel(path: string): string {
    if (/^(data|blob):/i.test(path)) return 'встроенный ресурс';
    return path.split(/[?#]/)[0].split('/').pop()?.slice(0, 120) || 'glTF';
  }

  private attachAgentModel(visual: PlayerVisual, side: number): void {
    const template = this.agentTemplates.get(side);
    if (visual.agentSide === side && visual.agentModel) return;
    if (template || visual.agentModel) this.comparison?.stop('смена модели');
    if (visual.agentModel) {
      visual.agentMixer?.stopAllAction();
      visual.body.remove(visual.agentModel);
      this.disposeObject(visual.agentModel);
      visual.agentModel = null;
      visual.agentMixer = null;
      visual.agentActions = { idle: null, walk: null, run: null, current: null };
    }
    if(!template){
      visual.lowPolyParts.forEach(part=>{part.visible=true});
      return;
    }
    const model = new Group();
    model.add(cloneSkinnedModel(template.scene));
    model.traverse((object) => {
      if (object instanceof Mesh) {
        object.castShadow = !this.software;
        object.receiveShadow = true;
        object.geometry = object.geometry.clone();
        object.material = Array.isArray(object.material)
          ? object.material.map((material) => material.clone())
          : object.material.clone();
      }
      if (/first.?person|view.?model|defuse.?kit/i.test(object.name)) object.visible = false;
    });
    const bounds = new Box3().setFromObject(model);
    const size = bounds.getSize(new Vector3());
    if (!Number.isFinite(size.y) || size.y <= 0.1) {
      this.disposeObject(model);
      visual.lowPolyParts.forEach(part=>{part.visible=true});
      return;
    }
    const scale = 1.78 / size.y;
    model.scale.setScalar(scale);
    model.position.y = -bounds.min.y * scale;
    visual.body.add(model);
    visual.lowPolyParts.forEach((part) => { part.visible = false; });
    visual.agentModel = model;
    visual.agentSide = side;
    const mixer = new AnimationMixer(model);
    const clips = template.animations;
    const indexed = new Map<string, AnimationClip>();
    for (const clip of clips) {
      const key = clipKey(clip.name);
      if (!indexed.has(key)) indexed.set(key, clip);
    }
    const idleClip = indexed.get('idle_rifle') ?? clips.find(c => /idle|stand/i.test(c.name) && !/duck|crouch/i.test(c.name));
    const walkClip = indexed.get('walk_n_rifle') ?? clips.find(c => /walk/i.test(c.name)) ?? idleClip;
    const runClip = indexed.get('run_n_rifle') ?? clips.find(c => /run/i.test(c.name)) ?? walkClip;
    const crouch = indexed.get('idle_crouch_rifle') ?? clips.find(c => /duck|crouch/i.test(c.name));
    const death = clips.find(isDeathMotion);
    visual.agentMixer = mixer;
    visual.agentActions = {
      clips: indexed,
      periods: stridePeriods(indexed),
      crouch: crouch ? mixer.clipAction(crouch) : undefined,
      death: death ? mixer.clipAction(death) : undefined,
      idle: idleClip ? mixer.clipAction(idleClip) : null,
      walk: walkClip ? mixer.clipAction(walkClip) : null,
      run: runClip ? mixer.clipAction(runClip) : null,
      current: null
    };
  }

  private updateAgentAnimation(visual: PlayerVisual, key: string, tickRate: number,
                               samples: PlayerFrame[], round?: RoundData): void {
    const actions = visual.agentActions;
    const clip = actions.clips?.get(key);
    // Bind only directions actually played by this actor. Three caches each
    // action by clip UUID, so changing direction never creates another mixer.
    const target = clip && visual.agentMixer ? visual.agentMixer.clipAction(clip)
      : key.includes('crouch') && actions.crouch ? actions.crouch
      : key.startsWith('run_') ? actions.run || actions.walk
      : key.startsWith('walk_') ? actions.walk || actions.run
      : actions.idle || actions.walk || actions.run;
    if (!target || !visual.agentMixer) {
      actions.current?.stop();
      actions.current = null;
      return;
    }
    if (actions.current !== target) {
      // Mixer time is absolute and may rewind. A scheduled fade can otherwise
      // leave the new action at zero weight after a seek or a clip loop.
      actions.current?.stop();
      target.reset().setEffectiveWeight(1).play();
      actions.current = target;
    }
    const duration = target.getClip().duration;
    if (!(duration > 0)) return;
    let time = (this.tick / tickRate) % duration;
    const gait = key.slice(0, key.indexOf('_'));
    if (round && actions.periods?.get(gait) === duration &&
        (clip || target.getClip() === actions.clips?.get(gait + '_n_rifle'))) {
      if (actions.stride?.round !== round) {
        actions.stride = agentStride(samples, tickRate, round, actions.periods);
      }
      time = actions.stride.timeAt(this.tick, duration) ?? time;
    }
    visual.agentMixer.setTime(time);
  }

  async loadMap(url: string, signal?: AbortSignal): Promise<void> {
    this.comparison?.stop('загрузка карты');
    this.profile.interrupt('загрузка ресурсов');
    let failedResource = '';
    const manager = new LoadingManager();
    this.assetReport.length=0;
    this.mapBindingReport = '';
    manager.setURLModifier(url=>url.replaceAll('\\','/'));
    manager.onError = (resourceUrl) => {
      failedResource = resourceUrl;
    };
    const loader = new GLTFLoader(manager);
    if (typeof createImageBitmap === 'function' && this.software) {
      const images = new CompactMapBitmaps(manager);
      images.setOptions({ colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
      manager.addHandler(/\.png$/i, images);
      this.assetReport.push('Программный рендер · текстуры карты до 512 px');
    }
    loader.register(sourceWater);
    const baseOnly = this.analysisMode;
    if (baseOnly) loader.register(skipLightingTextures);
    let gltf;
    try {
      gltf = await loader.loadAsync(url);
      if (signal?.aborted) { this.disposeMapRoot(gltf.scene); return; }
    } catch (cause) {
      if (cause instanceof TypeError || (cause instanceof Error && cause.name === 'HttpError')) {
        throw new TypeError('Недоступен ресурс ' + this.resourceLabel(failedResource || url));
      }
      throw new Error('Ошибка чтения glTF ' + this.resourceLabel(url));
    }

    let hasGeometry = false;
    gltf.scene.traverse(object => {
      if (object instanceof Mesh && object.geometry.getAttribute('position')?.count >= 3) hasGeometry = true;
    });
    if (!hasGeometry || failedResource) {
      this.disposeMapRoot(gltf.scene);
      if (failedResource) throw new TypeError('Недоступен ресурс ' + this.resourceLabel(failedResource || url));
      throw new Error('В сцене нет геометрии карты');
    }
    this.inspectMaterials(gltf.scene,'Карта');
    gltf.scene.name = 'map';
    if (this.mapRoot) {
      this.mapRoot.removeFromParent();
      this.disposeMapRoot(this.mapRoot);
    }
    this.analysisMaterials.forEach((material) => material.dispose());
    this.analysisMaterials.clear();
    const bindings = new MapBindings();
    if (prepareMapDefaults(gltf.scene, gltf.parser, bindings)) {
      this.assetReport.unshift('Часть геометрии без назначенных материалов. Проверьте путь к полной установке CS2 и файлы игры в Steam, затем откройте карту заново.');
    }
    this.mapRoot = gltf.scene;
    this.applyMapMaterialMode();

    this.mapColliders.length = 0;
    this.cameraRegion = undefined;
    this.cameraFragments.length = 0;
    prepareWorldTransforms(gltf.scene, gltf.animations.length > 0);
    const sunDirection = takeMapSunDirection(gltf.scene);
    this.assetReport.push(sunDirection ? 'Направление солнца из glTF · яркость условная' : 'Условное направление солнца');
    gltf.scene.traverse((object) => {
      if (object instanceof Mesh) {
        object.receiveShadow = true;
        if (this.isRaycastableMapMesh(object.name)) this.mapColliders.push(object);
        else if (object.name.includes('_agg_merge_') && !/overlay|blocklight/i.test(object.name)) {
          this.cameraFragments.push({mesh: object, bounds: new Box3().setFromObject(object)});
        }
      }
    });
    await this.loadPhysicsColliders(url,signal);
    if (signal?.aborted) return;
    this.buildColliderIndex();
    if (this.showSightLines) this.queueSightLines();
    // Avoid rendering the full world behind the loading screen while physics loads.
    this.frameDirty = true;
    this.scene.add(gltf.scene);

    const bounds = new Box3().setFromObject(gltf.scene);
    const size = bounds.getSize(new Vector3()).length();
    bounds.getCenter(this.mapCenter);
    const shadowBounds = mapShadowBounds(gltf.scene);
    if (!this.software) {
      // Include moving casters once at load, even beyond the static geometry.
      // Never refit to the current camera, round or playback tick.
      const point = new Vector3();
      for (const samples of this.frames.values()) {
        for (const frame of samples) {
          if (frame.isAlive && Number.isFinite(frame.x + frame.y + frame.z))
            shadowBounds.expandByPoint(sourceToThree(frame.x, frame.y, frame.z, point));
        }
      }
    }
    fitMapShadow(this.sunLight, shadowBounds, sunDirection);
    this.mapBindingReport = (baseOnly ? 'Загрузка без карт освещения · PBR неизвестен' : bindings.summary()) +
      ' · направление солнца ' + (sunDirection ? 'glTF' : 'условное');
    this.camera.far = Math.max(10_000, size * 4);
    this.camera.updateProjectionMatrix();
    if (this.cameraMode === 'free') {
      this.camera.position.copy(this.mapCenter).add(new Vector3(size * 0.2, size * 0.25, size * 0.2));
      this.camera.lookAt(this.mapCenter);
    } else {
      this.updateScene();
    }
  }

  inspectLines(id: bigint) {
    const observer = this.playerVisuals.get(id);
    if (!observer?.alive) throw new Error('Нет живого игрока с координатами на этом тике.');
    if (!this.mapRoot || !this.mapColliders.length) throw new Error('Геометрия карты недоступна.');
    // Inspect only on demand. A sampled camera grid can skip a cell at a corner.
    const targets = new Map<bigint | null, Vector3>();
    for (const [other, visual] of this.playerVisuals) {
      if (other !== id && visual.alive) targets.set(other, visual.eye);
    }
    const {plant: bomb, clock} = this.hudAt(this.tick);
    if (bomb && (clock.phase === 'planted' || clock.phase === 'defusing')) {
      const point = new Vector3();
      sourceToThree(bomb.x, bomb.y, bomb.z, point);
      point.y += BOMB_MARKER_RADIUS;
      targets.set(null, point);
    }
    const surfaces = [...this.mapColliders, ...this.cameraFragments.map(f => f.mesh)];
    return Array.from(targets, ([target, point]) => ({
      target, result: probeSegment(observer.eye, point, surfaces)
    }));
  }

  setTick(tick: number): void {
    this.tick = tick;
    this.updateScene();
  }

  setCamera(mode: CameraMode, player: bigint | null): void {
    this.profile.interrupt('камера');
    this.cameraMode = mode;
    this.selectedPlayer = player;
    if (mode !== 'free') this.looking = false;
    this.updateScene();
  }

  setSelectedNade(index: number): void {
    this.frameDirty = true;
    this.selectedNade = index;
    this.updateUtilities();
  }

  setAnalysisMode(enabled: boolean): void {
    this.profile.interrupt('графика');
    if (this.analysisMode === enabled) return;
    this.frameDirty = true;
    this.analysisMode = enabled;
    this.applyMapMaterialMode();
  }

  setAnalysisOverlays(enabled: boolean): void {
    this.profile.interrupt('графика');
    this.showAnalysisOverlays = enabled;
    this.setDroppedEquipmentSettings(enabled, enabled, enabled, enabled);
    this.updateScene();
  }

  setSightSettings(visible: boolean, lengthSourceUnits: number, width: number, opacity: number): void {
    this.profile.interrupt('графика');
    this.frameDirty = true;
    this.showSightLines = visible;
    this.sightLineLength = Math.max(0.1, lengthSourceUnits * SOURCE_UNIT_METERS);
    this.sightLineOpacity = Math.max(0, Math.min(1, opacity));
    this.sightLineWidth = Math.max(1, width);
    for (const visual of this.playerVisuals.values()) {
      visual.sightLine.material.opacity = this.sightLineOpacity;
      visual.sightDistance = this.sightLineLength;
      visual.sightLine.visible = visible && visual.alive;
      this.updateSightLineGeometry(visual);
    }
    this.queueSightLines();
  }

  setDroppedEquipmentSettings(
    showWeapons: boolean,
    showUtility: boolean,
    showC4: boolean,
    showDefuseKit: boolean
  ): void {
    this.frameDirty = true;
    this.showDroppedWeapons = showWeapons;
    this.showDroppedUtility = showUtility;
    this.showDroppedC4 = showC4;
    this.showDroppedDefuseKit = showDefuseKit;
    this.updateDroppedEquipment();
  }

  setPlayerEquipmentSettings(showUtilities: boolean, showC4: boolean, showDefuseKit: boolean): void {
    this.showPlayerUtilities = showUtilities;
    this.showPlayerC4 = showC4;
    this.showPlayerDefuseKit = showDefuseKit;
    this.updateScene();
  }

  setNoiseSettings(
    visible: boolean,
    selectedPlayerOnly: boolean,
    showCtCircles: boolean,
    showTCircles: boolean,
    enabledSources: Record<string, boolean>,
    transparency: number
  ): void {
    this.showNoiseCircles = visible;
    this.frameDirty = true;
    this.noiseForSelectedPlayer = selectedPlayerOnly;
    this.showCtNoiseCircles = showCtCircles;
    this.showTNoiseCircles = showTCircles;
    this.enabledNoiseSources = { ...enabledSources };
    this.noiseOpacity = 1 - Math.max(0, Math.min(1, transparency));
    this.updateNoises();
  }

  setCameraControls(
    movementKeys: { forward: string; left: string; backward: string; right: string },
    movementSpeed: number,
    zoomSpeed: number
  ): void {
    this.movementKeys = { ...movementKeys };
    this.movementSpeed = movementSpeed;
    this.zoomSpeed = zoomSpeed;
  }

  setPlayerSelectHandler(handler: ((steamId: bigint) => void) | null): void {
    this.onPlayerSelect = handler;
  }

  setCameraMovementHandler(handler: (() => void) | null): void {
    this.onCameraMovement = handler;
  }

  private async loadPhysicsColliders(mapUrl: string, signal?: AbortSignal): Promise<void> {
    if (this.physicsRoot) {
      this.disposeObject(this.physicsRoot);
      this.physicsRoot = null;
    }
    const physicsUrl = mapUrl.replace(/(?:\.stream)?\.gltf(?:\?.*)?$/i, '_physics.gltf');
    if (physicsUrl === mapUrl) return;
    try {
      const physics = await new GLTFLoader().loadAsync(physicsUrl);
      if (signal?.aborted) { this.disposeObject(physics.scene); return; }
      this.physicsRoot = physics.scene;
      physics.scene.updateMatrixWorld(true);
      physics.scene.traverse((object) => {
        if (object instanceof Mesh && SOLID_PHYSICS_NAMES.has(object.name)) this.mapColliders.push(object);
      });
    } catch {
      // The visual map still provides bounded collision tests when a physics export is unavailable.
    }
  }

  private updateScene(): void {
    let weapon = '';
    let zoom = 1;
    let shotAge = Infinity, drawAge = Infinity, reloadAge = Infinity;
    this.frameDirty = true;
    if (!this.replay) return;
    const tickRate = this.replay.header?.tickRate || 64;
    const round = this.replay.rounds.find(r => this.tick >= r.startTick && this.tick <= r.endTick);
    const pov = this.teamTags && this.cameraMode==='player' && this.selectedPlayer && round
      ? frameAt(this.frames.get(this.selectedPlayer)??[],this.tick,tickRate,round.startTick,round.endTick)?.[0]
      : undefined;
    for (const [steamId, visual] of this.playerVisuals) {
      const samples = this.frames.get(steamId) ?? [];
      const match = frameAt(samples, this.tick, tickRate, round?.startTick, round?.endTick);
      if (!match) {
        this.hidePlayer(visual);
        continue;
      }
      const alive = match[0].isAlive;
      const deathTick = alive ? -Infinity : this.latestTickAtOrBefore(this.deathTicks.get(steamId) ?? [], this.tick);
      const recentlyDead = !alive && deathTick >= (round?.startTick ?? 0) && this.tick <= deathTick + 3 * tickRate;
      if (!alive && !recentlyDead) {
        this.hidePlayer(visual);
        continue;
      }

      // Dead frames can track a spectator target. Anchor the body to
      // the last live sample, including when seeking directly past a kill.
      const lastLive = alive ? null : frameAt(samples, deathTick - 1, tickRate, round?.startTick, round?.endTick)?.[0];
      const a = lastLive?.isAlive ? lastLive : match[0];
      const b = alive ? match[1] : a;
      const alpha = alive ? match[2] : 0;
      const x = a.x + (b.x - a.x) * alpha;
      const y = a.y + (b.y - a.y) * alpha;
      const z = a.z + (b.z - a.z) * alpha;
      const ownView = this.selectedPlayer === steamId && this.cameraMode === 'player';
      if (ownView) {
        this.updatePlayerCamera(a, b, alpha);
        if (alive) {
          weapon = a.weapon;
          zoom = scopeZoom(weapon, a.zoomLevel);
          if (round) {
            const action = povAction(samples, this.tick, tickRate, round.startTick, round.endTick,
              this.shots.get(steamId) ?? [], this.reloads.get(steamId) ?? []);
            if (action?.kind === 'reload') reloadAge = action.age;
            if (action?.kind === 'draw') drawAge = action.age;
            if (action?.kind === 'shoot1') shotAge = action.age;
          }
        }
      }
      const ducking = a.isDucking;
      sourceToThree(x, y, z, visual.body.position);
      const feet = visual.body.position.clone();

      visual.body.scale.y = ducking ? 0.72 : 1;

      const player = this.replay.players.find((candidate) => candidate.steamId === steamId);
      const team = a.team || (player?.team ?? 2);
      this.attachAgentModel(visual, team);
      // Exported agents have a foot origin. Tactical rigs have a centre origin.
      // A third-person head surrounds the POV camera. Keep the rig bound
      // and restore it automatically on camera or player changes.
      visual.body.visible = !ownView && (visual.agentModel !== null || visual.lowPolyParts.some(part => part.visible));
      if(!visual.agentModel)visual.body.position.y+=33*SOURCE_UNIT_METERS*visual.body.scale.y;
      visual.body.rotation.z=0;
      if(!alive&&!visual.agentModel)visual.body.rotation.z=Math.PI/2;
      const teamColor = team === 3 ? CT_COLOR : T_COLOR;
      visual.bodyMaterial.color.setHex(alive ? teamColor : DEAD_COLOR);
      visual.bodyMaterial.transparent = !alive;
      visual.bodyMaterial.opacity = alive ? 1 : 0.5;
      visual.bodyMaterial.depthWrite = alive;

      if(ducking && visual.agentActions.crouch)visual.body.scale.y=1;
      if(!alive && visual.agentModel){
        const death=visual.agentActions.death;
        if(death && visual.agentMixer){
          visual.agentActions.current?.stop();
          death.reset().play();
          visual.agentMixer.setTime(Math.min((this.tick-deathTick)/tickRate, Math.max(0,death.getClip().duration-0.001)));
          visual.agentActions.current=death;
        }else visual.body.rotation.z=Math.PI/2;
      }
      visual.alive = alive;
      const teammate = teamTag(ownView,pov,a.team);
      const showLabels = !ownView && (this.showAnalysisOverlays || teammate);
      visual.healthBar.visible = alive && showLabels;
      visual.nameLabel.visible = alive && showLabels;
      visual.weaponLabel.visible = alive && showLabels && Boolean(a.weapon);
      visual.inventory.visible = alive && showLabels;
      visual.sightLine.visible = alive && !ownView && this.showSightLines;
      if (!alive) {
        visual.body.rotation.y = a.yaw * Math.PI / 180;
        if (!visual.agentActions.death) {
          visual.agentActions.current?.stop();
          visual.agentActions.current = null;
        }
        continue;
      }

      const health = Math.max(0, Math.min(100, a.health));
      const healthRatio = health / 100;
      visual.healthFill.scale.x = Math.max(0.001, healthRatio);
      visual.healthFill.position.x = -(1.16 * (1 - healthRatio)) / 2;
      visual.healthFill.material.color.setHex(health >= 70 ? HEALTH_GREEN : health >= 40 ? HEALTH_ORANGE : HEALTH_RED);
      visual.healthBar.position.copy(feet);
      visual.healthBar.position.y += (ducking ? 1.75 : 2.25);
      visual.weaponLabel.position.copy(visual.healthBar.position);
      visual.weaponLabel.position.y += PLAYER_WEAPON_LABEL_OFFSET;
      visual.nameLabel.position.copy(visual.healthBar.position);
      visual.nameLabel.position.y += PLAYER_NAME_LABEL_OFFSET;
      visual.inventory.position.copy(visual.healthBar.position);
      visual.inventory.position.y += PLAYER_INVENTORY_OFFSET;
      this.setPlayerLabel(
        visual.nameLabel,
        teammate ? (player?.name || 'Союзник')+' · '+a.health+'%' : player?.name ?? visual.body.name,
        team === 3 ? '#62aef7' : '#e7a451',
        PLAYER_NAME_LABEL_HEIGHT,
        '700'
      );
      this.setPlayerLabel(
        visual.weaponLabel,
        a.weapon ? `${a.weapon}${a.isReloading ? ' (Reloading)' : ''}` : '',
        '#e2e8f0',
        PLAYER_WEAPON_LABEL_HEIGHT,
        '500'
      );
      visual.nameLabel.visible = showLabels;
      visual.weaponLabel.visible = showLabels && Boolean(a.weapon);
      this.setPlayerInventory(visual, [
        ...(this.showPlayerUtilities ? a.utilities : []),
        ...(this.showPlayerC4 && a.hasBomb ? ['C4'] : []),
        ...(this.showPlayerDefuseKit && team === 3 && a.hasDefuseKit ? ['Defuse Kit'] : [])
      ].sort((left, right) => left.localeCompare(right)));
      visual.inventory.visible = showLabels && visual.inventory.children.length > 0;

      const [eyeX, eyeY, eyeZ] = eyeAt(a, b, alpha);
      sourceToThree(eyeX, eyeY, eyeZ, visual.eye);
      const interpolatedYaw = lerpAngleDegrees(a.yaw, b.yaw, alpha);
      sourceViewDirection(
        interpolatedYaw,
        lerpAngleDegrees(a.pitch, b.pitch, alpha),
        visual.direction
      );
      visual.body.rotation.y = (interpolatedYaw * Math.PI) / 180;
      const frameTicks = Math.max(1, b.tick - a.tick);
      const frameSeconds = frameTicks / tickRate;
      if (visual.agentModel) {
        const key = movementClip(b.x - a.x, b.y - a.y, frameSeconds, interpolatedYaw, ducking);
        this.updateAgentAnimation(visual, key, tickRate, samples, round);
      } else {
        visual.cycles ??= figureCycles(samples, tickRate);
        const speed = Math.hypot(b.x - a.x, b.y - a.y) / frameSeconds;
        const { swing, leg, leftHip, rightHip } = figurePose(visual.cycles, latestFrameIndex(samples, a.tick), alpha, speed, ducking);
        visual.leftLeg.position.y = leftHip * SOURCE_UNIT_METERS;
        visual.rightLeg.position.y = rightHip * SOURCE_UNIT_METERS;
        visual.leftArm.rotation.x = -swing;
        visual.rightArm.rotation.x = swing;
        visual.leftLeg.rotation.x = leg;
        visual.rightLeg.rotation.x = -leg;
        // Keep soles parallel to the tactical baseline while the legs swing.
        visual.leftBoot.rotation.x = -visual.leftLeg.rotation.x;
        visual.rightBoot.rotation.x = -visual.rightLeg.rotation.x;
      }
      visual.sightLine.material.color.setHex(teamColor);
      this.updateSightLineGeometry(visual);
    }

    if (this.showSightLines) this.queueSightLines();
    if (zoom !== this.camera.zoom) {
      this.camera.zoom = zoom;
      this.camera.updateProjectionMatrix();
    }
    document.getElementById("pov-scope")?.toggleAttribute("hidden", zoom === 1);
    this.viewModel.update(weapon, this.tick / tickRate, shotAge, drawAge, reloadAge);
    if (this.selectedPlayer !== null && this.cameraMode === 'follow') {
      const visual = this.playerVisuals.get(this.selectedPlayer);
      if (visual?.alive) this.updateFollowCamera(visual);
    }
    this.updateFlashVisuals();
    this.updateNoises();
    this.updateMuzzleFlashes();
    this.updateUtilities();
    this.updateDroppedEquipment();
    this.updateBombMarker();
  }

  private updateFlashVisuals(): void {
    for (const [steamId, visual] of this.playerVisuals) {
      const opacity = this.flashOpacityAt(steamId);
      const visible = this.cameraMode === 'free' && visual.alive && opacity > 0;
      visual.flashSheet.visible = visible;
      if (!visible) continue;
      visual.flashSheet.material.opacity = opacity;
      visual.flashSheet.position.copy(visual.eye).addScaledVector(visual.direction, PLAYER_FLASH_SHEET_DISTANCE);
      visual.flashSheet.quaternion.setFromUnitVectors(new Vector3(0, 0, 1), visual.direction);
    }

    const selectedVisual = this.selectedPlayer === null ? null : this.playerVisuals.get(this.selectedPlayer);
    const opacity = this.cameraMode === 'player' && this.selectedPlayer !== null && selectedVisual?.alive
      ? this.firstPersonFlashOpacityAt(this.selectedPlayer)
      : 0;
    const material = this.firstPersonFlashOverlay.material;
    material.opacity = opacity;
    material.blending = opacity >= 1 ? NoBlending : NormalBlending;
    this.firstPersonFlashOverlay.visible = opacity > 0;
  }

  private flashOpacityAt(steamId: bigint): number {
    const visibility = this.flashVisibilityAt(steamId);
    return visibility ? visibility.initialIntensity * visibility.remainingRatio : 0;
  }

  private firstPersonFlashOpacityAt(steamId: bigint): number {
    const visibility = this.flashVisibilityAt(steamId);
    if (!visibility) return 0;
    if (visibility.initialIntensity < FULL_FLASH_INTENSITY_THRESHOLD) {
      return visibility.initialIntensity * visibility.remainingRatio;
    }
    if (visibility.remainingRatio >= FIRST_PERSON_FLASH_FADE_START_RATIO) return 1;
    return visibility.remainingRatio / FIRST_PERSON_FLASH_FADE_START_RATIO;
  }

  private flashVisibilityAt(steamId: bigint): FlashVisibility | null {
    const events = this.flashEventsBySteamId.get(steamId);
    if (!events?.length) return null;
    let low = 0;
    let high = events.length;
    while (low < high) {
      const middle = (low + high) >>> 1;
      if (events[middle].tick <= this.tick) low = middle + 1;
      else high = middle;
    }
    const flash = events[low - 1];
    if (!flash || flash.endTick <= flash.tick || this.tick >= flash.endTick) return null;
    if (flash.tick < (getRoundForTick(this.replay, this.tick)?.startTick ?? Infinity)) return null;
    const remainingRatio = Math.max(0, Math.min(1, (flash.endTick - this.tick) / (flash.endTick - flash.tick)));
    const durationIntensity = flash.durationSeconds / MAX_FULL_FLASH_DURATION_SECONDS;
    const recordedIntensity = flash.maxAlpha > 0 ? flash.maxAlpha / MAX_FLASH_ALPHA : durationIntensity;
    const initialIntensity = Math.max(0, Math.min(1, recordedIntensity));
    return { initialIntensity, remainingRatio };
  }

  private updateNoises(): void {
    if (!this.replay || !this.showNoiseCircles) {
      this.hideUnusedNoiseVisuals(0);
      return;
    }

    let visibleCount = 0;
    const activeRunningNoises = new Map<bigint, NoiseEvent>();
    const firstRelevantTick = this.tick - this.maxNoiseLookbackTicks;
    let low = 0;
    let high = this.noiseEvents.length;
    while (low < high) {
      const middle = (low + high) >>> 1;
      if (this.noiseEvents[middle].tick < firstRelevantTick) low = middle + 1;
      else high = middle;
    }

    for (let index = low; index < this.noiseEvents.length; index++) {
      const noise = this.noiseEvents[index];
      if (noise.tick > this.tick) break;
      if (noise.radius <= 0 || !this.isNoiseEnabled(noise)) continue;
      const normalizedType = this.normalizeNoiseType(noise.noiseType);
      if (normalizedType === 'running') {
        if (this.tick <= noise.endTick + RUNNING_NOISE_HOLD_TICKS + RUNNING_NOISE_FADE_TICKS) {
          activeRunningNoises.set(noise.steamId, noise);
        }
        continue;
      }
      if (noise.endTick < this.tick) continue;

      const followsPlayer = normalizedType === 'shooting' || normalizedType === 'weapon_reload';
      const playerPosition = followsPlayer ? this.playerPositionAt(noise.steamId) : null;
      if (followsPlayer && !playerPosition) continue;
      const totalTicks = Math.max(1, noise.endTick - noise.tick);
      const remainingRatio = Math.max(0.22, Math.min(1, (noise.endTick - this.tick) / totalTicks));
      visibleCount = this.showNoiseVisual(
        visibleCount,
        playerPosition?.x ?? noise.x,
        playerPosition?.y ?? noise.y,
        playerPosition?.z ?? noise.z,
        noise.radius,
        this.noiseOpacity * remainingRatio,
        this.noiseTeamColor(noise)
      );
    }

    for (const [steamId, noise] of activeRunningNoises) {
      const playerPosition = this.playerPositionAt(steamId);
      if (!playerPosition) continue;
      const fadeTicks = Math.max(0, this.tick - noise.endTick - RUNNING_NOISE_HOLD_TICKS);
      if (fadeTicks > RUNNING_NOISE_FADE_TICKS) continue;
      const fadeRatio = 1 - fadeTicks / RUNNING_NOISE_FADE_TICKS;
      visibleCount = this.showNoiseVisual(
        visibleCount,
        playerPosition.x,
        playerPosition.y,
        playerPosition.z,
        noise.radius,
        this.noiseOpacity * fadeRatio,
        this.noiseTeamColor(noise)
      );
    }
    this.hideUnusedNoiseVisuals(visibleCount);
  }

  private normalizeNoiseType(noiseType: string): string {
    if (!noiseType || noiseType === 'sound' || noiseType === 'footstep') return 'running';
    if (
      noiseType === 'jump' || noiseType === 'running' || noiseType === 'shooting' ||
      noiseType === 'falling' || noiseType === 'weapon_drop' || noiseType === 'utility_drop' ||
      noiseType === 'c4_drop' || noiseType === 'weapon_reload'
    ) {
      return noiseType;
    }
    return '';
  }

  private isNoiseEnabled(noise: NoiseEvent): boolean {
    if (this.noiseForSelectedPlayer && noise.steamId !== this.selectedPlayer) return false;
    const team = this.noiseTeamAtEvent(noise);
    if (team === 3 && !this.showCtNoiseCircles) return false;
    if (team === 2 && !this.showTNoiseCircles) return false;
    const normalizedType = this.normalizeNoiseType(noise.noiseType);
    return normalizedType.length > 0 && (this.enabledNoiseSources[normalizedType] ?? false);
  }

  private noiseTeamColor(noise: NoiseEvent): number {
    return this.noiseTeamAtEvent(noise) === 3 ? CT_COLOR : T_COLOR;
  }

  private noiseTeamAtEvent(noise: NoiseEvent): number {
    const eventFrame = frameAt(this.frames.get(noise.steamId) ?? [], noise.tick)?.[0];
    const storedPlayer = this.replay?.players.find(player => player.steamId === noise.steamId);
    return eventFrame?.team || storedPlayer?.team || 2;
  }

  private playerPositionAt(steamId: bigint): { x: number; y: number; z: number } | null {
    const match = frameAt(this.frames.get(steamId) ?? [], this.tick);
    if (!match || !match[0].isAlive) return null;
    const [a, b, alpha] = match;
    return {
      x: a.x + (b.x - a.x) * alpha,
      y: a.y + (b.y - a.y) * alpha,
      z: a.z + (b.z - a.z) * alpha
    };
  }

  private showNoiseVisual(
    index: number,
    x: number,
    y: number,
    z: number,
    radiusSourceUnits: number,
    opacity: number,
    color: number
  ): number {
    let visual = this.noiseVisuals[index];
    if (!visual) {
      const circle = new Mesh(
        new CircleGeometry(1, 64),
        new MeshBasicMaterial({
          color,
          transparent: true,
          opacity: this.noiseOpacity,
          depthTest: false,
          depthWrite: false,
          side: DoubleSide
        })
      );
      circle.rotation.x = -Math.PI / 2;
      circle.renderOrder = 2;
      visual = { circle };
      this.noiseVisuals.push(visual);
      this.noises.add(circle);
    }
    const radius = Math.max(1, radiusSourceUnits) * SOURCE_UNIT_METERS;
    sourceToThree(x, y, z, visual.circle.position);
    visual.circle.position.y += NOISE_GROUND_OFFSET;
    visual.circle.scale.setScalar(radius);
    visual.circle.material.color.setHex(color);
    visual.circle.material.opacity = Math.max(0, Math.min(this.noiseOpacity, opacity));
    visual.circle.visible = visual.circle.material.opacity > 0;
    return index + 1;
  }

  private hideUnusedNoiseVisuals(firstUnusedIndex: number): void {
    for (let index = firstUnusedIndex; index < this.noiseVisuals.length; index++) {
      this.noiseVisuals[index].circle.visible = false;
    }
  }

  private updateBombMarker(): void {
    if (!this.replay || !this.bombMarker || !this.bombPrimaryLabel || !this.bombSecondaryLabel) return;
    const {plant, clock} = this.hudAt(this.tick);
    if (!plant) {
      this.hideBombMarker();
      return;
    }
    const defused = clock.phase === 'defused';
    const exploded = clock.phase === 'exploded';
    this.bombMarker.material.color.setHex(
      defused ? BOMB_DEFUSED_COLOR : exploded ? BOMB_EXPLODED_COLOR : BOMB_PLANTED_COLOR
    );
    sourceToThree(plant.x, plant.y, plant.z, this.bombMarker.position);
    this.bombMarker.position.y += BOMB_MARKER_RADIUS;
    this.bombMarker.visible = true;

    const primaryText = defused || exploded ? clock.label : `C4 ${clock.time}`;
    const primaryColor = defused ? '#62aef7' : exploded ? '#ef3340' : '#f97316';
    const secondaryText = clock.phase === 'defusing' ? 'Разминирование' : '';
    this.setBombLabel(this.bombPrimaryLabel, primaryText, primaryColor, 'primary');
    this.setBombLabel(this.bombSecondaryLabel, secondaryText, '#62aef7', 'secondary');
    this.positionBombLabels();
  }

  private hideBombMarker(): void {
    if (this.bombMarker) this.bombMarker.visible = false;
    if (this.bombPrimaryLabel) this.bombPrimaryLabel.visible = false;
    if (this.bombSecondaryLabel) this.bombSecondaryLabel.visible = false;
  }

  private createPlayerLabel(): Sprite {
    const canvas = document.createElement('canvas');
    canvas.width = 2;
    canvas.height = 96;
    const material = new SpriteMaterial({
      map: new CanvasTexture(canvas),
      transparent: true,
      depthTest: false,
      depthWrite: false
    });
    const sprite = new Sprite(material);
    sprite.userData.canvas = canvas;
    sprite.renderOrder = 100;
    sprite.visible = false;
    return sprite;
  }

  private setPlayerLabel(
    sprite: Sprite,
    text: string,
    color: string,
    height: number,
    fontWeight: string
  ): void {
    if (
      sprite.userData.text === text &&
      sprite.userData.color === color &&
      sprite.userData.height === height &&
      sprite.userData.fontWeight === fontWeight
    ) {
      sprite.visible = text.length > 0;
      return;
    }
    sprite.userData.text = text;
    sprite.userData.color = color;
    sprite.userData.height = height;
    sprite.userData.fontWeight = fontWeight;
    sprite.visible = text.length > 0;
    if (!text) return;

    const canvas = sprite.userData.canvas as HTMLCanvasElement;
    const font = `${fontWeight} 56px system-ui, sans-serif`;
    const measurement = canvas.getContext('2d');
    if (!measurement) return;
    measurement.font = font;
    canvas.width = Math.max(2, Math.ceil(measurement.measureText(text).width + 32));
    canvas.height = 96;
    const context = canvas.getContext('2d');
    if (!context) return;
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.font = font;
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    context.lineJoin = 'round';
    context.lineWidth = 10;
    context.strokeStyle = 'rgba(4, 8, 14, 0.95)';
    context.strokeText(text, canvas.width / 2, canvas.height / 2);
    context.fillStyle = color;
    context.fillText(text, canvas.width / 2, canvas.height / 2);
    const previousTexture = sprite.material.map;
    sprite.material.map = new CanvasTexture(canvas);
    sprite.material.needsUpdate = true;
    previousTexture?.dispose();
    sprite.scale.set(height * (canvas.width / canvas.height), height, 1);
  }

  private createBombLabel(): Sprite {
    const canvas = document.createElement('canvas');
    canvas.width = 2;
    canvas.height = 160;
    const texture = new CanvasTexture(canvas);
    const material = new SpriteMaterial({
      map: texture,
      transparent: true,
      depthTest: false,
      depthWrite: false
    });
    const sprite = new Sprite(material);
    sprite.userData.canvas = canvas;
    sprite.renderOrder = 100;
    sprite.visible = false;
    return sprite;
  }

  private setBombLabel(sprite: Sprite, text: string, color: string, slot: 'primary' | 'secondary'): void {
    const previousText = slot === 'primary' ? this.bombPrimaryText : this.bombSecondaryText;
    if (previousText === text && sprite.userData.color === color) {
      sprite.visible = text.length > 0;
      return;
    }
    if (slot === 'primary') this.bombPrimaryText = text;
    else this.bombSecondaryText = text;
    sprite.userData.color = color;
    sprite.visible = text.length > 0;
    if (!text) return;

    const canvas = sprite.userData.canvas as HTMLCanvasElement;
    const font = '700 96px system-ui, sans-serif';
    const measurement = canvas.getContext('2d');
    if (!measurement) return;
    measurement.font = font;
    canvas.width = Math.max(2, Math.ceil(measurement.measureText(text).width + 48));
    canvas.height = 160;
    const context = canvas.getContext('2d');
    if (!context) return;
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.font = font;
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    context.lineJoin = 'round';
    context.lineWidth = 14;
    context.strokeStyle = 'rgba(4, 8, 14, 0.95)';
    context.strokeText(text, canvas.width / 2, canvas.height / 2);
    context.fillStyle = color;
    context.fillText(text, canvas.width / 2, canvas.height / 2);
    const previousTexture = sprite.material.map;
    sprite.material.map = new CanvasTexture(canvas);
    sprite.material.needsUpdate = true;
    previousTexture?.dispose();
    sprite.scale.set(BOMB_LABEL_HEIGHT * (canvas.width / canvas.height), BOMB_LABEL_HEIGHT, 1);
  }

  private positionBombLabels(): void {
    if (!this.bombMarker || !this.bombPrimaryLabel || !this.bombSecondaryLabel) return;
    this.bombPrimaryLabel.position.copy(this.bombMarker.position);
    this.bombPrimaryLabel.position.y += BOMB_PRIMARY_LABEL_OFFSET;
    this.bombSecondaryLabel.position.copy(this.bombMarker.position);
    this.bombSecondaryLabel.position.y += BOMB_SECONDARY_LABEL_OFFSET;
  }

  private updateFollowCamera(visual: PlayerVisual): void {
    // Pitch belongs to the POV. Looking up must not drive the chase camera underground.
    const yaw = visual.body?.rotation.y;
    const horizontal = yaw === undefined ? visual.direction.clone().setY(0).normalize()
      : new Vector3(Math.sin(yaw), 0, Math.cos(yaw));
    const behind = horizontal.multiplyScalar(-4.2);
    behind.y += 1.65;
    const ray = this.raycaster;
    const target = visual.eye.clone();
    const length = behind.length();
    const direction = behind.normalize();
    let clearance = 0;
    const up = new Vector3(0, 1, 0);
    // A conservative 2 m margin keeps all possible ray hits until we leave this region.
    const margin = 2;
    if (!this.cameraRegion || this.cameraRegion.count !== this.cameraFragments.length ||
        this.cameraRegion.center.distanceToSquared(visual.eye) > margin * margin) {
      this.cameraRegion = {center: visual.eye.clone(), count: this.cameraFragments.length,
        fragments: this.cameraFragments.filter(({bounds}) => bounds.distanceToPoint(visual.eye) <= length + margin)};
    }
    const nearby = this.cameraRegion.fragments;
    // Look over a shoulder when the player is backed against a wall.
    for (const angle of [0, Math.PI / 3, -Math.PI / 3, Math.PI]) {
      const offset = direction.clone().applyAxisAngle(up, angle);
      ray.set(visual.eye, offset);
      ray.near = 0.02;
      ray.far = length;
      this.raycastHits.length = 0;
      const candidates = this.raycastCandidatesFor(visual.eye, offset, length);
      // VRF merges some solid walls into decorative clusters. Include nearby
      // fragments for camera clearance without changing tactical sight lines.
      for (const {mesh, bounds} of nearby) {
        if (ray.ray.intersectsBox(bounds)) candidates.push(mesh);
      }
      this.followCollision.cast(candidates, ray, this.raycastHits);
      let free = length;
      for (const hit of this.raycastHits) free = Math.min(free, hit.distance);
      // A one-sided face can be visible only from the camera end.
      ray.set(visual.eye.clone().addScaledVector(offset, length), offset.clone().negate());
      this.raycastHits.length = 0;
      this.followCollision.cast(candidates, ray, this.raycastHits);
      for (const reverse of this.raycastHits) free = Math.min(free, length - reverse.distance);
      const available = free < length ? Math.max(0.05, free - 0.15) : length;
      if (available > clearance) {
        clearance = available;
        this.camera.position.copy(visual.eye).addScaledVector(offset, clearance);
      }
      if (clearance >= 1.5) break;
    }
    ray.near = 0;
    ray.far = Infinity;
    this.camera.lookAt(target);
  }

  private updatePlayerCamera(a: PlayerFrame, b: PlayerFrame, alpha: number): void {
    const [eyeX, eyeY, eyeZ] = eyeAt(a, b, alpha);
    sourceToThree(eyeX, eyeY, eyeZ, this.camera.position);
    const direction = sourceViewDirection(
      lerpAngleDegrees(a.yaw, b.yaw, alpha),
      lerpAngleDegrees(a.pitch, b.pitch, alpha)
    );
    this.camera.lookAt(this.camera.position.clone().add(direction));
  }

  private createMuzzleFlashVisuals(noises: NoiseEvent[]): void {
    this.clearGroup(this.muzzleFlashes);
    this.muzzleFlashInstances = null;
    this.muzzleFlashEvents.length = 0;
    this.activeMuzzleFlashIndices.length = 0;

    for (const noise of noises) {
      if (noise.noiseType !== 'shooting') continue;
      const frame = frameAt(this.frames.get(noise.steamId) ?? [], noise.tick);
      if (!frame) continue;
      const [a, b, alpha] = frame;
      const useEyes = a.hasEyePosition && b.hasEyePosition;
      const eyeX = useEyes ? a.eyeX + (b.eyeX - a.eyeX) * alpha : noise.x;
      const eyeY = useEyes ? a.eyeY + (b.eyeY - a.eyeY) * alpha : noise.y;
      const eyeZ = useEyes ? a.eyeZ + (b.eyeZ - a.eyeZ) * alpha : noise.z + (a.isDucking ? 46 : 64);
      const direction = sourceViewDirection(
        lerpAngleDegrees(a.yaw, b.yaw, alpha),
        lerpAngleDegrees(a.pitch, b.pitch, alpha)
      );
      const position = new Vector3();
      sourceToThree(eyeX, eyeY, eyeZ, position);
      position.addScaledVector(direction, 0.42);
      this.muzzleFlashEvents.push({
        shooter: noise.steamId,
        startTick: noise.tick,
        endTick: Math.min(noise.endTick, noise.tick + 5),
        position
      });
    }

    this.muzzleFlashEvents.sort((a, b) => a.startTick - b.startTick);
    if (!this.muzzleFlashEvents.length) return;

    const geometry = new SphereGeometry(0.075, 10, 8);
    const vertexColors = new Float32Array(geometry.attributes.position.count * 3);
    vertexColors.fill(1);
    geometry.setAttribute('color', new Float32BufferAttribute(vertexColors, 3));
    const instances = new InstancedMesh(
      geometry,
      new MeshBasicMaterial({ color: 0xffffff, vertexColors: true, depthWrite: false }),
      this.muzzleFlashEvents.length
    );
    instances.frustumCulled = false;
    const hidden = this.hiddenMuzzleFlashMatrix;
    const baseColor = this.muzzleFlashColor;
    for (let index = 0; index < this.muzzleFlashEvents.length; index += 1) {
      instances.setMatrixAt(index, hidden);
      instances.setColorAt(index, baseColor);
    }
    instances.instanceMatrix.needsUpdate = true;
    if (instances.instanceColor) instances.instanceColor.needsUpdate = true;
    instances.renderOrder = 8;
    this.muzzleFlashInstances = instances;
    this.muzzleFlashes.add(instances);
  }

  private updateMuzzleFlashes(): void {
    const instances = this.muzzleFlashInstances;
    if (!instances) return;

    const matrix = this.muzzleFlashMatrix;
    const quaternion = this.muzzleFlashQuaternion;
    const scale = this.muzzleFlashScale;
    const color = this.muzzleFlashColor;
    const hidden = this.hiddenMuzzleFlashMatrix;

    for (const index of this.activeMuzzleFlashIndices) instances.setMatrixAt(index, hidden);
    this.activeMuzzleFlashIndices.length = 0;

    const minimumTick = this.tick - 5;
    let low = 0;
    let high = this.muzzleFlashEvents.length;
    while (low < high) {
      const middle = (low + high) >>> 1;
      if (this.muzzleFlashEvents[middle].startTick < minimumTick) low = middle + 1;
      else high = middle;
    }

    for (let index = low; index < this.muzzleFlashEvents.length; index += 1) {
      const flash = this.muzzleFlashEvents[index];
      if (flash.startTick > this.tick) break;
      if (this.tick > flash.endTick) continue;
      // The world-space marker sits on the aim axis, inside the shooter's scope.
      if (this.cameraMode === 'player' && flash.shooter === this.selectedPlayer) continue;
      const progress = (this.tick - flash.startTick) / Math.max(1, flash.endTick - flash.startTick);
      const opacity = 0.95 * (1 - progress);
      const visualScale = (0.75 + (1 - progress) * 0.55) * Math.max(0, opacity);
      matrix.compose(flash.position, quaternion, scale.setScalar(visualScale));
      instances.setMatrixAt(index, matrix);
      instances.setColorAt(index, color.setHex(0xffc36a).multiplyScalar(opacity));
      this.activeMuzzleFlashIndices.push(index);
    }

    instances.instanceMatrix.needsUpdate = true;
    if (instances.instanceColor) instances.instanceColor.needsUpdate = true;
  }

  private updateUtilities(): void {
    if (!this.replay) return;
    const tickRate = this.replay.header?.tickRate || 64;
    const roundStart = getRoundForTick(this.replay, this.tick)?.startTick ?? Infinity;
    this.activeSmoke = false;
    this.utilityVisuals.forEach((visual, index) => {
      const { nade, points, trajectory, projectile, effect } = visual;
      if (trajectory && projectile && points.length > 0) {
        const firstTick = points[0].tick;
        const flightEnd = Math.max(firstTick, nade.detonationTick);
        const selected = index === this.selectedNade;
        const active = this.tick >= firstTick && this.tick <= flightEnd;
        trajectory.visible = (selected || active) && (this.cameraMode !== 'player' || this.showAnalysisOverlays);
        if (trajectory.visible) {
          const count = selected ? points.length : this.trajectoryPointCountAt(points, this.tick);
          trajectory.geometry.setDrawRange(0, Math.max(0, count));
        }
        projectile.visible = active;
        if (active) this.utilityPositionAt(points, this.tick, projectile.position);
      }

      if (effect) {
        const endTick = this.utilityEffectEndTick(nade, tickRate);
        const active = nade.nadeType === 'smoke' ? smokeActive(nade, this.tick, roundStart)
          : nade.detonationTick >= roundStart && this.tick >= nade.detonationTick && this.tick < endTick;
        effect.visible = active;
        if (active && nade.nadeType === 'smoke') this.activeSmoke = true;
        if (active) {
          const lifetime = Math.max(1, endTick - nade.detonationTick);
          const age = Math.max(0, Math.min(1, (this.tick - nade.detonationTick) / lifetime));
          if (nade.nadeType === 'smoke') {
            const cloud = smokeEnvelope(age);
            effect.material.opacity = cloud.opacity;
            effect.scale.setScalar(cloud.scale);
            effect.rotation.y = age * 0.22;
          } else if (nade.nadeType === 'molotov' || nade.nadeType === 'incendiary') {
            const seconds = (this.tick - nade.detonationTick) / tickRate;
            const fade = Math.min(1, (endTick - this.tick) / (tickRate * .45));
            effect.material.opacity = .68 * fade;
            const clusters = effect.children[0];
            if (clusters instanceof FireClusters) clusters.update(seconds, fade);
          } else {
            effect.material.opacity = Math.max(0.04, 0.72 * (1 - age));
            effect.scale.setScalar(0.35 + age * 0.8);
          }
        }
      }
    });
  }

  private utilityEffectEndTick(nade: NadeEvent, tickRate: number): number {
    const recordedFadeTick = Math.max(nade.detonationTick, nade.fadeTick);
    switch (nade.nadeType) {
      case 'smoke':
        return recordedFadeTick;
      case 'molotov':
      case 'incendiary':
        return recordedFadeTick > nade.detonationTick ? recordedFadeTick : nade.detonationTick + 7 * tickRate;
      case 'hegrenade':
      case 'flashbang': return nade.detonationTick + 2 * tickRate;
      default: return recordedFadeTick;
    }
  }

  private createUtilityProjectile(nadeType: string): Mesh {
    const color = UTILITY_COLORS[nadeType] ?? 0xffffff;
    const material = new MeshBasicMaterial({ color });
    if (nadeType === 'hegrenade' || nadeType === 'smoke') {
      return new Mesh(new SphereGeometry(4 * SOURCE_UNIT_METERS, 12, 8), material);
    }
    const length = nadeType === 'molotov' || nadeType === 'incendiary' ? 10 : 7;
    return new Mesh(
      new BoxGeometry(3 * SOURCE_UNIT_METERS, length * SOURCE_UNIT_METERS, 3 * SOURCE_UNIT_METERS),
      material
    );
  }

  private utilityEffectTexture(kind: 'smoke' | 'fire'): CanvasTexture {
    const cached = this.effectTextures.get(kind);
    if (cached) return cached;
    const canvas = document.createElement('canvas');
    canvas.width = 256;
    canvas.height = 256;
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Canvas 2D context is unavailable for replay effects');
    context.clearRect(0, 0, 256, 256);
    if (kind === 'smoke') {
      const image = context.createImageData(canvas.width, canvas.height);
      image.data.set(smokeSurface(canvas.width));
      context.putImageData(image, 0, 0);
    } else {
      const glow = context.createRadialGradient(128, 128, 8, 128, 128, 124);
      glow.addColorStop(0, 'rgba(255,244,190,0.98)');
      glow.addColorStop(0.28, 'rgba(255,151,46,0.92)');
      glow.addColorStop(0.68, 'rgba(230,57,25,0.55)');
      glow.addColorStop(1, 'rgba(150,25,12,0)');
      context.fillStyle = glow;
      context.fillRect(0, 0, 256, 256);
    }
    const texture = new CanvasTexture(canvas);
    texture.colorSpace = SRGBColorSpace;
    texture.needsUpdate = true;
    this.effectTextures.set(kind, texture);
    return texture;
  }

  private createUtilityEffect(nade: NadeEvent): Mesh<BufferGeometry, MeshBasicMaterial> | null {
    if (!(nade.nadeType in UTILITY_COLORS)) return null;
    const isSmoke = nade.nadeType === 'smoke';
    if (isSmoke && !isSmokeEffect(nade)) return null;
    const isFire = nade.nadeType === 'molotov' || nade.nadeType === 'incendiary';
    const radiusSourceUnits = nade.nadeType === 'decoy'
      ? 5
      : Math.max(1, nade.effectRadius || this.defaultUtilityRadius(nade.nadeType));
    const radiusScale = isSmoke ? 0.9 : isFire ? 1 : 0.5;
    const radius = radiusSourceUnits * radiusScale * SOURCE_UNIT_METERS;
    const material = new MeshBasicMaterial({
      color: isSmoke ? 0xc3c9cf : isFire ? 0xffffff : UTILITY_COLORS[nade.nadeType],
      map: isSmoke ? this.utilityEffectTexture('smoke') : isFire ? this.utilityEffectTexture('fire') : null,
      transparent: isSmoke || isFire || nade.nadeType === 'flashbang' || nade.nadeType === 'hegrenade',
      opacity: isSmoke ? 0 : isFire ? 0.92 : 0.72,
      depthWrite: false,
      side: DoubleSide,
      blending: NormalBlending
    });
    const geometry = isSmoke
      ? new SphereGeometry(radius, 40, 28)
      : new CircleGeometry(radius, 64);
    const effect = new Mesh(geometry, material);
    if (!isSmoke) effect.rotation.x = -Math.PI / 2;
    if (isSmoke) {
      softenSmoke(material);
      // Same observed centre and envelope, with a denser core. No LOS inference.
      const core = new Mesh(new SphereGeometry(radius * .78, 20, 14), material);
      core.rotation.y = Math.PI;
      core.renderOrder = 2;
      effect.add(core);
    }
    if (isFire) effect.add(new FireClusters(radius));
    effect.renderOrder = 3;
    effect.castShadow = false;
    effect.receiveShadow = false;
    return effect;
  }

  private defaultUtilityRadius(nadeType: string): number {
    if (nadeType === 'smoke') return 200;
    if (nadeType === 'hegrenade') return 250;
    if (nadeType === 'flashbang') return 400;
    if (nadeType === 'molotov' || nadeType === 'incendiary') return 150;
    return 5;
  }

  private createDroppedEquipmentIcon(item: DroppedEquipment): Sprite {
    const iconSize = item.category === 'weapon'
      ? DROPPED_EQUIPMENT_ICON_SIZE * 1.1
      : DROPPED_EQUIPMENT_ICON_SIZE;
    const icon = this.createEquipmentIcon(item.equipmentName, iconSize, 90);
    sourceToThree(item.x, item.y, item.z, icon.position);
    icon.position.y += DROPPED_EQUIPMENT_HEIGHT_OFFSET;
    return icon;
  }

  private createEquipmentIcon(equipmentName: string, iconSize: number, renderOrder: number): Sprite {
    const path = getWeaponIconPath(equipmentName);
    let texture = this.equipmentTextures.get(path);
    if (!texture) {
      texture = this.equipmentTextureLoader.load(path, () => { this.frameDirty = true; });
      this.equipmentTextures.set(path, texture);
    }
    const icon = new Sprite(new SpriteMaterial({
      map: texture,
      transparent: true,
      depthTest: false,
      depthWrite: false
    }));
    icon.scale.set(iconSize, iconSize, 1);
    icon.renderOrder = renderOrder;
    icon.visible = false;
    return icon;
  }

  private setPlayerInventory(visual: PlayerVisual, equipmentNames: string[]): void {
    const inventoryKey = equipmentNames.join('\u0000');
    if (visual.inventoryKey !== inventoryKey) {
      visual.inventoryKey = inventoryKey;
      this.clearGroup(visual.inventory);
      const totalWidth = equipmentNames.length * PLAYER_INVENTORY_ICON_SIZE +
        Math.max(0, equipmentNames.length - 1) * PLAYER_INVENTORY_ICON_GAP;
      const firstX = -totalWidth / 2 + PLAYER_INVENTORY_ICON_SIZE / 2;
      equipmentNames.forEach((equipmentName, index) => {
        const icon = this.createEquipmentIcon(equipmentName, PLAYER_INVENTORY_ICON_SIZE, 100);
        icon.position.x = firstX + index * (PLAYER_INVENTORY_ICON_SIZE + PLAYER_INVENTORY_ICON_GAP);
        icon.visible = true;
        visual.inventory.add(icon);
      });
    }
    visual.inventory.visible = equipmentNames.length > 0;
  }

  private updateDroppedEquipment(): void {
    if (!this.replay) return;
    for (const visual of this.droppedEquipmentVisuals) {
      visual.icon.visible = this.isDroppedEquipmentVisible(visual.item);
    }
  }

  private isDroppedEquipmentVisible(item: DroppedEquipment): boolean {
    if (!this.replay || this.droppedEquipmentCarryovers.has(item)) return false;
    if (item.startTick > this.tick || item.endTick < this.tick) return false;
    const round = getRoundForTick(this.replay, this.tick);
    if (
      round &&
      (item.startTick < round.startTick || item.startTick > getRoundDisplayEndTick(this.replay, round))
    ) {
      return false;
    }
    if (item.category === 'weapon') return this.showDroppedWeapons;
    if (item.category === 'utility') return this.showDroppedUtility;
    if (item.category === 'c4') return this.showDroppedC4;
    if (item.category === 'defuse_kit') return this.showDroppedDefuseKit;
    return false;
  }

  private buildDroppedEquipmentCarryoverSet(replay: ReplayData): WeakSet<DroppedEquipment> {
    const carryovers = new WeakSet<DroppedEquipment>();
    const priorSegmentsByEquipment = new Map<string, DroppedEquipment[]>();
    const sortedItems = [...replay.droppedEquipment].sort((a, b) => a.startTick - b.startTick);
    for (const item of sortedItems) {
      const itemRound = replay.rounds.find(round =>
        item.startTick >= round.startTick &&
        item.startTick <= getRoundDisplayEndTick(replay, round)
      );
      const roundStart = itemRound?.startTick;
      const key = `${item.category}:${item.equipmentName}`;
      const priorSegments = priorSegmentsByEquipment.get(key) ?? [];
      let continuousPreviousSegment: DroppedEquipment | undefined;
      for (let index = priorSegments.length - 1; index >= 0; index--) {
        const previous = priorSegments[index];
        const dx = previous.x - item.x;
        const dy = previous.y - item.y;
        const dz = previous.z - item.z;
        if (
          previous.endTick >= item.startTick - 1 &&
          dx * dx + dy * dy + dz * dz <= ROUND_CARRYOVER_POSITION_DISTANCE_SQUARED
        ) {
          continuousPreviousSegment = previous;
          break;
        }
      }
      const isRoundBoundaryCarryover = roundStart !== undefined &&
        item.startTick <= roundStart + ROUND_CARRYOVER_DETECTION_TICKS &&
        priorSegments.some(previous => {
          const dx = previous.x - item.x;
          const dy = previous.y - item.y;
          const dz = previous.z - item.z;
          return previous.startTick < roundStart &&
            previous.endTick >= roundStart - 1 &&
            dx * dx + dy * dy + dz * dz <= ROUND_CARRYOVER_POSITION_DISTANCE_SQUARED;
        });
      const continuesCarryoverMovement = continuousPreviousSegment !== undefined && carryovers.has(continuousPreviousSegment);
      if (isRoundBoundaryCarryover || continuesCarryoverMovement) carryovers.add(item);
      priorSegments.push(item);
      priorSegmentsByEquipment.set(key, priorSegments);
    }
    return carryovers;
  }

  private utilityPositionAt(points: NadeTrajectoryPoint[], tick: number, target: Vector3): void {
    if (points.length === 0) return;
    if (tick <= points[0].tick) {
      sourceToThree(points[0].x, points[0].y, points[0].z, target);
      return;
    }
    let low = 0;
    let high = points.length - 1;
    while (low <= high) {
      const mid = (low + high) >>> 1;
      if (points[mid].tick <= tick) low = mid + 1;
      else high = mid - 1;
    }
    const a = points[Math.max(0, high)];
    const b = points[Math.min(points.length - 1, high + 1)];
    const alpha = b.tick > a.tick ? (tick - a.tick) / (b.tick - a.tick) : 0;
    sourceToThree(
      a.x + (b.x - a.x) * alpha,
      a.y + (b.y - a.y) * alpha,
      a.z + (b.z - a.z) * alpha,
      target
    );
  }

  private trajectoryPointCountAt(points: NadeTrajectoryPoint[], tick: number): number {
    let low = 0;
    let high = points.length;
    while (low < high) {
      const mid = (low + high) >>> 1;
      if (points[mid].tick <= tick) low = mid + 1;
      else high = mid;
    }
    return low;
  }

  // A ray depends on the recorded pose, sight settings and map, not the
  // spectator camera. Let the throttled sweep finish even after pausing.
  private queueSightLines(): void {
    this.pendingSightLines.clear();
    if (!this.showSightLines) return;
    for (const visual of this.playerVisuals.values()) {
      if (visual.alive && visual.sightLine.visible) this.pendingSightLines.add(visual);
    }
  }

  private updateSightLines(now: number): void {
    if (!this.pendingSightLines.size || now - this.lastSightRaycast < LOS_GLOBAL_INTERVAL_MS) return;
    const active = [...this.playerVisuals.values()].filter((visual) => visual.alive && visual.sightLine.visible);
    for (let attempts = 0; attempts < active.length; attempts++) {
      const visual = active[this.sightCursor % active.length];
      this.sightCursor = (this.sightCursor + 1) % active.length;
      if (now - visual.lastSightUpdate < LOS_RAYCAST_INTERVAL_MS || !this.pendingSightLines.delete(visual)) continue;
      visual.lastSightUpdate = now;
      this.lastSightRaycast = now;
      this.raycaster.set(visual.eye, visual.direction);
      this.raycaster.near = 0.02;
      this.raycaster.far = this.sightLineLength;
      this.raycastHits.length = 0;
      this.raycaster.intersectObjects(this.raycastCandidatesFor(visual.eye, visual.direction), false, this.raycastHits);
      const distance = this.raycastHits.length > 0
        ? this.raycastHits[0].distance
        : this.sightLineLength;
      if (visual.sightDistance !== distance) {
        visual.sightDistance = distance;
        this.updateSightLineGeometry(visual);
        this.frameDirty = true;
      }
      break;
    }
  }

  private updateSightLineGeometry(visual: PlayerVisual): void {
    const end = visual.eye.clone().addScaledVector(visual.direction, visual.sightDistance);
    const delta = end.clone().sub(visual.eye);
    const distance = Math.max(0.001, delta.length());
    visual.sightLine.position.copy(visual.eye).add(end).multiplyScalar(0.5);
    visual.sightLine.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), delta.normalize());
    const diameter = this.sightLineWidth * SOURCE_UNIT_METERS;
    visual.sightLine.scale.set(diameter, distance, diameter);
  }

  private buildColliderIndex(): void {
    this.followCollision = new FollowCollision();
    for (const {mesh} of this.cameraFragments) this.followCollision.add(mesh);
    this.colliderGrid.clear();
    this.globalColliders.length = 0;
    // loadMap and loadPhysicsColliders have already resolved world matrices.
    const bounds = new Box3();
    for (const object of this.mapColliders) {
      this.followCollision.add(object);
      if (!(object instanceof Mesh)) continue;
      if (!object.geometry.boundingBox) object.geometry.computeBoundingBox();
      if (!object.geometry.boundingBox) continue;
      bounds.copy(object.geometry.boundingBox).applyMatrix4(object.matrixWorld);
      const minX = Math.floor(bounds.min.x / COLLIDER_CELL_SIZE_METERS);
      const minY = Math.floor(bounds.min.y / COLLIDER_CELL_SIZE_METERS);
      const minZ = Math.floor(bounds.min.z / COLLIDER_CELL_SIZE_METERS);
      const maxX = Math.floor(bounds.max.x / COLLIDER_CELL_SIZE_METERS);
      const maxY = Math.floor(bounds.max.y / COLLIDER_CELL_SIZE_METERS);
      const maxZ = Math.floor(bounds.max.z / COLLIDER_CELL_SIZE_METERS);
      const cellCount = (maxX - minX + 1) * (maxY - minY + 1) * (maxZ - minZ + 1);
      if (!Number.isFinite(cellCount) || cellCount > MAX_CELLS_PER_COLLIDER) {
        this.globalColliders.push(object);
        continue;
      }
      for (let x = minX; x <= maxX; x++) {
        for (let y = minY; y <= maxY; y++) {
          for (let z = minZ; z <= maxZ; z++) {
            const key = this.colliderCellKey(x, y, z);
            const cell = this.colliderGrid.get(key);
            if (cell) cell.push(object);
            else this.colliderGrid.set(key, [object]);
          }
        }
      }
    }
  }

  private isRaycastableMapMesh(name: string): boolean {
    // VRF aggregate meshes combine repeated decorative pieces spread across the entire map.
    // Their enormous sparse bounds make them unsuitable collision proxies. Base world chunks
    // plus the dedicated solid-entity physics export retain walls, floors, doors, and props.
    return !name.includes('blocklight') && !name.includes('_agg_merge_') && !name.includes('overlay');
  }

  private raycastCandidatesFor(origin: Vector3, direction: Vector3, limit = LOS_MAX_DISTANCE_METERS): Object3D[] {
    this.raycastCandidates.length = 0;
    this.raycastCandidateSet.clear();
    this.visitedRayCells.clear();
    const add = (object: Object3D) => {
      if (this.raycastCandidateSet.has(object)) return;
      this.raycastCandidateSet.add(object);
      this.raycastCandidates.push(object);
    };
    this.globalColliders.forEach(add);
    const step = COLLIDER_CELL_SIZE_METERS / 2;
    for (let i = 0; i <= Math.ceil(limit / step); i++) {
      const distance = Math.min(i * step, limit);
      const x = Math.floor((origin.x + direction.x * distance) / COLLIDER_CELL_SIZE_METERS);
      const y = Math.floor((origin.y + direction.y * distance) / COLLIDER_CELL_SIZE_METERS);
      const z = Math.floor((origin.z + direction.z * distance) / COLLIDER_CELL_SIZE_METERS);
      const key = this.colliderCellKey(x, y, z);
      if (this.visitedRayCells.has(key)) continue;
      this.visitedRayCells.add(key);
      this.colliderGrid.get(key)?.forEach(add);
    }
    return this.raycastCandidates;
  }

  private colliderCellKey(x: number, y: number, z: number): string {
    return `${x},${y},${z}`;
  }

  private resize(): void {
    this.comparison?.stop('размер окна');
    this.profile.interrupt('графика');
    this.frameDirty = true;
    const width = Math.max(1, this.canvas.clientWidth);
    const height = Math.max(1, this.canvas.clientHeight);
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    const overlayHeight = 2 * Math.tan((this.camera.fov * Math.PI) / 360) * FIRST_PERSON_FLASH_DISTANCE * 1.02;
    this.firstPersonFlashOverlay.scale.set(overlayHeight * this.camera.aspect, overlayHeight, 1);
  }

  private applyMapMaterialMode(): void {
    this.mapRoot?.traverse((object) => {
      if (!(object instanceof Mesh)) return;
      const original = object.userData.sourceMaterial ?? object.material;
      object.userData.sourceMaterial = original;
      if (!this.analysisMode) {
        object.material = original;
        return;
      }
      const materials = Array.isArray(original) ? original : [original];
      const converted = materials.map((material) => this.analysisMaterial(material));
      object.material = Array.isArray(original) ? converted : converted[0];
    });
  }

  private analysisMaterial(material: Material): MeshBasicMaterial {
    const cached = this.analysisMaterials.get(material);
    if (cached) return cached;
    const source = material as MeshStandardMaterial;
    const analysis = new MeshBasicMaterial({
      map: source.map ?? null,
      color: source.color?.clone() ?? new Color(0xffffff),
      alphaMap: source.alphaMap ?? null,
      alphaTest: source.alphaTest,
      opacity: source.opacity,
      transparent: source.transparent,
      side: source.side,
      vertexColors: source.vertexColors,
      depthWrite: source.depthWrite
    });
    copyMapPaint(material, analysis);
    analysis.name = `${material.name}-analysis`;
    this.analysisMaterials.set(material, analysis);
    return analysis;
  }

  private handleKeyDown = (event: KeyboardEvent): void => {
    const target = event.target as HTMLElement | null;
    if (target?.matches('input, select, button, textarea')) return;
    if (this.cameraMode === 'player' && Object.values(this.movementKeys).includes(event.code)) {
      this.onCameraMovement?.();
    }
    this.pressedKeys.add(event.code);
  };

  private handleKeyUp = (event: KeyboardEvent): void => {
    this.pressedKeys.delete(event.code);
  };

  private handlePointerDown = (event: PointerEvent): void => {
    if (this.cameraMode !== 'free' || event.button !== 0) return;
    this.pointerStart = { x: event.clientX, y: event.clientY };
    this.pointerTravelDistance = 0;
    this.looking = true;
    this.lookEuler.setFromQuaternion(this.camera.quaternion, 'YXZ');
    this.canvas.setPointerCapture(event.pointerId);
    this.canvas.style.cursor = 'none';
    void this.canvas.requestPointerLock().catch(() => undefined);
    this.canvas.focus();
    event.preventDefault();
  };

  private handlePointerMove = (event: PointerEvent): void => {
    if (!this.looking || this.cameraMode !== 'free') return;
    this.profile.interrupt('камера');
    this.pointerTravelDistance += Math.hypot(event.movementX, event.movementY);
    this.lookEuler.y -= event.movementX * MOUSE_LOOK_SENSITIVITY;
    this.lookEuler.x -= event.movementY * MOUSE_LOOK_SENSITIVITY;
    this.lookEuler.x = Math.max(-Math.PI / 2 + 0.01, Math.min(Math.PI / 2 - 0.01, this.lookEuler.x));
    this.camera.quaternion.setFromEuler(this.lookEuler);
  };

  private handlePointerUp = (event: PointerEvent): void => {
    if (event.button !== 0) return;
    const pointerStart = this.pointerStart;
    this.pointerStart = null;
    this.looking = false;
    this.canvas.style.cursor = '';
    if (document.pointerLockElement === this.canvas) document.exitPointerLock();
    if (this.canvas.hasPointerCapture(event.pointerId)) this.canvas.releasePointerCapture(event.pointerId);
    if (pointerStart && this.pointerTravelDistance < 5) {
      const rect = this.canvas.getBoundingClientRect();
      const pointer = new Vector2(
        ((pointerStart.x - rect.left) / rect.width) * 2 - 1,
        -((pointerStart.y - rect.top) / rect.height) * 2 + 1
      );
      this.raycaster.setFromCamera(pointer, this.camera);
      const hit = this.raycaster.intersectObjects([...this.playerVisuals.values()].filter(visual=>visual.body.visible).map((visual) => visual.body), true).find(({object})=>{
        for(let o:Object3D|null=object;o;o=o.parent)if(!o.visible)return false;
        return true;
      });
      // Raycasting returns the intersected child mesh (agent body/gear), while
      // the Steam ID is stored on the owning player Group. Walk up the scene
      // graph so clicks work for both original skinned agents and fallback rigs.
      let owner: Object3D | null = hit?.object ?? null;
      while (owner && typeof owner.userData.steamId !== 'bigint') owner = owner.parent;
      const steamId = owner?.userData.steamId;
      if (typeof steamId === 'bigint') this.onPlayerSelect?.(steamId);
    }
  };

  private handlePointerLockChange = (): void => {
    if (document.pointerLockElement === this.canvas) {
      if (!this.looking) document.exitPointerLock();
      return;
    }
    if (!this.looking) return;
    this.pointerStart = null;
    this.pointerTravelDistance = 0;
    this.looking = false;
    this.canvas.style.cursor = '';
  };

  private handleWheel = (event: WheelEvent): void => {
    if (this.cameraMode !== 'free') return;
    event.preventDefault();
    const direction = this.camera.getWorldDirection(new Vector3());
    this.profile.interrupt('камера');
    const referenceDistance = Math.max(2, this.camera.position.distanceTo(this.mapCenter));
    const distance = Math.max(1.5, referenceDistance * 0.1) * this.zoomSpeed;
    this.camera.position.addScaledVector(direction, event.deltaY < 0 ? distance : -distance);
  };

  private clearInputState = (): void => {
    this.pressedKeys.clear();
    this.pointerStart = null;
    this.pointerTravelDistance = 0;
    this.looking = false;
    this.canvas.style.cursor = '';
    if (document.pointerLockElement === this.canvas) document.exitPointerLock();
  };

  private moveFreeCamera(deltaSeconds: number): void {
    if (this.cameraMode !== 'free' || this.pressedKeys.size === 0) return;
    this.profile.interrupt('камера');
    const speed = this.movementSpeed * (this.pressedKeys.has('ShiftLeft') || this.pressedKeys.has('ShiftRight') ? 3.75 : 1) * deltaSeconds;
    const forward = this.camera.getWorldDirection(new Vector3());
    if (forward.lengthSq() === 0) return;
    forward.normalize();
    const right = new Vector3(1, 0, 0).applyQuaternion(this.camera.quaternion).normalize();
    const movement = new Vector3();
    if (this.pressedKeys.has(this.movementKeys.forward)) movement.add(forward);
    if (this.pressedKeys.has(this.movementKeys.backward)) movement.sub(forward);
    if (this.pressedKeys.has(this.movementKeys.right)) movement.add(right);
    if (this.pressedKeys.has(this.movementKeys.left)) movement.sub(right);
    if (movement.lengthSq() === 0) return;
    movement.normalize().multiplyScalar(speed);
    this.camera.position.add(movement);
  }

  // Run before the idle-frame check: advancing the replay invalidates the scene.
  beforeRender?: (now: number) => void;

  private render = (now = performance.now()): void => {
    const began = this.comparison ? performance.now() : 0;
    this.beforeRender?.(now);
    this.moveFreeCamera(Math.min(0.1, this.clock.getDelta()));
    // A paused view has no advancing simulation. Skip the world and shadow
    // passes until a camera, asset, resize or scene update invalidates it.
    this.camera.updateMatrix();
    this.updateSightLines(now);
    if (!this.frameDirty &&
        this.drawnCamera.equals(this.camera.matrix) &&
        this.drawnProjection.equals(this.camera.projectionMatrix)) {
      this.animationFrame = requestAnimationFrame(this.render);
      return;
    }
    this.drawnCamera.copy(this.camera.matrix);
    this.drawnProjection.copy(this.camera.projectionMatrix);
    this.frameDirty = false;
    for (const visual of this.playerVisuals.values()) {
      if (visual.healthBar.visible) visual.healthBar.quaternion.copy(this.camera.quaternion);
      if (visual.inventory.visible) visual.inventory.quaternion.copy(this.camera.quaternion);
    }
    this.sky.position.copy(this.camera.position);
    this.profile.record(now, this.playback);
    this.renderer.info.reset();
    this.viewModel.drawnClip = '';
    const sample=this.comparison;
    const updated=sample ? performance.now() : 0;
    sample?.begin(this.cameraMode,this.canvas.width,this.canvas.height,this.viewModel.pending>0);
    const submitted = performance.now();
    try { this.renderPovLayers(); } finally { sample?.end(); }
    const completed = performance.now();
    this.submitMs = completed - submitted;
    sample?.record(now,updated-began,this.submitMs,this.renderer.info.render.calls);
    if (this.profile.measuring) this.profile.submitted(completed,this.submitMs,this.activeSmoke,this.viewModel.drawnClip);
    this.animationFrame = requestAnimationFrame(this.render);
  };

  // Composite a fading flash over both layers. The scope intentionally hides the gun.
  private renderPovLayers(): void {
    const flash = this.firstPersonFlashOverlay;
    const visible = flash.visible;
    const autoClear = this.renderer.autoClear;
    try {
      flash.visible = false;
      this.renderer.render(this.scene, this.camera);
      if (this.camera.zoom === 1) this.viewModel.draw(this.renderer, this.camera.aspect);
      if (visible) {
        flash.visible = true;
        this.renderer.autoClear = false;
        this.renderer.render(flash, this.camera);
      }
    } finally {
      flash.visible = visible;
      this.renderer.autoClear = autoClear;
    }
  }

  private findDeathTicks(frames: PlayerFrame[]): number[] {
    const ticks: number[] = [];
    for (let index = 1; index < frames.length; index++) {
      if (frames[index - 1].isAlive && !frames[index].isAlive) ticks.push(frames[index].tick);
    }
    return ticks;
  }

  private latestTickAtOrBefore(ticks: number[], tick: number): number {
    let low = 0;
    let high = ticks.length - 1;
    while (low <= high) {
      const mid = (low + high) >>> 1;
      if (ticks[mid] <= tick) low = mid + 1;
      else high = mid - 1;
    }
    return high >= 0 ? ticks[high] : -Infinity;
  }

  private hidePlayer(visual: PlayerVisual): void {
    visual.body.visible = false;
    visual.healthBar.visible = false;
    visual.nameLabel.visible = false;
    visual.weaponLabel.visible = false;
    visual.inventory.visible = false;
    visual.flashSheet.visible = false;
    visual.sightLine.visible = false;
    visual.alive = false;
  }

  private clearGroup(group: Group): void {
    for (const child of [...group.children]) {
      child.removeFromParent();
      this.disposeObject(child);
    }
  }

  private disposeMapRoot(root: Object3D): void {
    const textures = new Set<{ dispose: () => void }>();
    const originalMaterials = new Set<Material>();
    root.traverse((object) => {
      if (!(object instanceof Mesh)) return;
      const current = Array.isArray(object.material) ? object.material : [object.material];
      const stored = object.userData.sourceMaterial as Material | Material[] | undefined;
      const originals = stored ? (Array.isArray(stored) ? stored : [stored]) : [];
      originals.forEach((material) => originalMaterials.add(material));
      for (const material of [...current, ...originals]) {
        for (const value of Object.values(material)) {
          const candidates = Array.isArray(value) ? value : [value];
          for (const candidate of candidates) {
            if (
              candidate && typeof candidate === 'object' &&
              'isTexture' in candidate && candidate.isTexture === true &&
              'dispose' in candidate && typeof candidate.dispose === 'function'
            ) {
              textures.add(candidate as { dispose: () => void });
            }
          }
        }
      }
    });
    this.disposeObject(root);
    originalMaterials.forEach((material) => material.dispose());
    const bitmaps = new Set<ImageBitmap>();
    for (const texture of textures) {
      const image = (texture as Texture).image;
      if (typeof ImageBitmap !== 'undefined' && image instanceof ImageBitmap) bitmaps.add(image);
      texture.dispose();
    }
    bitmaps.forEach(image => image.close());
    this.analysisMaterials.clear();
  }

  private trackAgentTextures(root: Object3D): void {
    root.traverse((object) => {
      if (!(object instanceof Mesh)) return;
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      for (const material of materials) {
        for (const value of Object.values(material)) {
          if (value instanceof Texture) this.agentTextures.add(value);
        }
      }
    });
  }

  private disposeObject(root: Object3D): void {
    root.traverse((object) => {
      if (object instanceof Sprite) {
        const texture = object.material.map;
        if (texture && ![...this.equipmentTextures.values()].includes(texture)) texture.dispose();
        object.material.dispose();
        return;
      }
      if (!(object instanceof Mesh || object instanceof Line)) return;
      if (object instanceof InstancedMesh) object.dispose();
      if (object instanceof SkinnedMesh) object.skeleton.dispose();
      object.geometry.dispose();
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      materials.forEach((material) => material.dispose());
    });
  }
}
