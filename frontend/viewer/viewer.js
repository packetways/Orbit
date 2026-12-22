// 3D Gaussian viewer for light Idol results, in plain JavaScript (works with Vue or without a framework).
//
//   import { createViewer, createCompare } from './viewer.js';
//   const viewer = createViewer(document.querySelector('#view'), { onStats: s => console.log(s) });
//   await viewer.load('/media/jobs/x/model.ply', { camera: '/media/jobs/x/camera.json' });
//   await viewer.load('/media/jobs/v/model.sog', { scene: { shadow: false, distance: 1.1 } }); // a place, from a video
//   viewer.resetView();
//   viewer.dispose();
//
// The page maps the bare names 'three', 'three/addons/' and '@sparkjsdev/spark' with an import map (demo.html) or a
// bundler. The functions below do not expose Spark, so the renderer can be swapped (docs/viewer-choice.md).
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { SparkRenderer, SplatMesh } from '@sparkjsdev/spark';

// Idol saves .ply files the way PLY viewers expect: (x, y, z)_ply = (x, -z, y)_idol, where Idol's world is z-up. So in
// the file "up" is -y. three.js is y-up, so the object is turned half a turn about x: (x, y, z)_three = (x, -y, -z)_ply.
const PLY_TO_THREE = new THREE.Quaternion(1, 0, 0, 0);
const plyToThree = ([x, y, z]) => new THREE.Vector3(x, -y, -z);
const idolToThree = ([x, y, z]) => new THREE.Vector3(x, z, -y);

// Idol's angles: azimuth from +y towards +x, elevation towards +z (src/idol_compress/render.py, direction).
function idolDirection(azimuth, elevation) {
  return [Math.sin(azimuth) * Math.cos(elevation), Math.cos(azimuth) * Math.cos(elevation), Math.sin(elevation)];
}

const DEFAULT_VIEW = { azimuth: 0, elevation: 15 }; // degrees, used when there is no camera
const FILE_TYPES = ['.ply', '.spz', '.sog', '.splat', '.ksplat', '.rad'];

/** The view the photo was taken from, in three.js coordinates: { position, target, fov } (fov: vertical, degrees, for
 *  a square picture), or null when there is no camera. camera: the content of <name>_camera.json ("idol-lite camera
 *  v1"), or Idol's raw prediction ({ yaw, pitch } in radians, radius, fov in degrees). */
export function photoView(camera) {
  if (camera && camera.ply && camera.ply.c2w && camera.intrinsics) {
    const m = camera.ply.c2w, k = camera.intrinsics;
    const position = plyToThree([m[0][3], m[1][3], m[2][3]]);
    const forward = plyToThree([m[0][2], m[1][2], m[2][2]]).normalize(); // OpenCV camera: z looks forward
    // the point on the line of sight nearest the object centre (the fitted camera looks at the centre)
    const target = position.clone().addScaledVector(forward, Math.max(0.1, -position.dot(forward)));
    const fov = THREE.MathUtils.radToDeg(2 * Math.atan(k.height / 2 / k.fy));
    return { position, target, fov };
  }
  if (camera && [camera.yaw, camera.pitch, camera.radius, camera.fov].every(Number.isFinite)) {
    const direction = idolToThree(idolDirection(camera.yaw, camera.pitch)).normalize();
    return { position: direction.multiplyScalar(camera.radius), target: new THREE.Vector3(), fov: camera.fov };
  }
  return null;
}

/** The box around everything that is not background in the frame just drawn, in CSS pixels from the canvas's top left
 *  ({ x, y, width, height }), or null if nothing shows. Read right after render, like objectVisible. Every 2nd pixel
 *  is enough for a box. */
function objectBox(renderer) {
  const gl = renderer.getContext();
  const width = gl.drawingBufferWidth, height = gl.drawingBufferHeight;
  const pixels = new Uint8Array(width * height * 4);
  gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
  const [r0, g0, b0] = pixels; // corner = background
  let left = width, right = -1, bottom = height, top = -1;
  for (let y = 0; y < height; y += 2) {
    for (let x = 0; x < width; x += 2) {
      const i = (y * width + x) * 4;
      if (Math.abs(pixels[i] - r0) + Math.abs(pixels[i + 1] - g0) + Math.abs(pixels[i + 2] - b0) > 24) {
        if (x < left) left = x;
        if (x > right) right = x;
        if (y < bottom) bottom = y;
        if (y > top) top = y;
      }
    }
  }
  if (right < 0) return null;
  const scale = renderer.domElement.clientWidth / width; // drawing-buffer pixels -> CSS pixels; GL rows start at the bottom
  return { x: left * scale, y: (height - 1 - top) * scale, width: (right - left + 1) * scale, height: (top - bottom + 1) * scale };
}

/** A soft round shadow for the floor under the object (option `shadow`, 12/13; the app turns it on since 12/14): a flat square lying under
 *  the object's lowest point, darkest in the middle and gone at its edge. Spark draws the object see-through and
 *  without depth, so the shadow is drawn first (renderOrder -1) and the object lies over it. Seen from below, the
 *  square's back is not drawn. */
function floorShadow() {
  const size = 256;
  const canvas = Object.assign(document.createElement('canvas'), { width: size, height: size });
  const g = canvas.getContext('2d');
  const gradient = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  gradient.addColorStop(0, 'rgba(0, 0, 0, .5)');     // where the object touches the floor
  gradient.addColorStop(0.3, 'rgba(0, 0, 0, .28)');
  gradient.addColorStop(0.65, 'rgba(0, 0, 0, .07)');
  gradient.addColorStop(1, 'rgba(0, 0, 0, 0)');
  g.fillStyle = gradient;
  g.fillRect(0, 0, size, size);
  const texture = new THREE.CanvasTexture(canvas);
  const material = new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, toneMapped: false });
  const plane = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), material);
  plane.rotation.x = -Math.PI / 2; // lying flat, facing up (three.js is y-up)
  plane.renderOrder = -1;
  plane.visible = false;
  return plane;
}

function defaultDirection() {
  const rad = Math.PI / 180;
  return idolToThree(idolDirection(DEFAULT_VIEW.azimuth * rad, DEFAULT_VIEW.elevation * rad)).normalize();
}

async function readCamera(camera) {
  if (!camera) return null;
  if (typeof camera === 'object' && !(camera instanceof Blob)) return camera;
  const text = camera instanceof Blob ? await camera.text() : await (await fetchOk(camera)).text();
  return JSON.parse(text);
}

async function fetchOk(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`파일을 받지 못했습니다 (${response.status}): ${url}`);
  return response;
}

function fileName(source) {
  const name = source instanceof File ? source.name : String(source).split(/[?#]/)[0];
  const lower = name.toLowerCase();
  if (!FILE_TYPES.some(end => lower.endsWith(end))) {
    throw new Error(`읽을 수 있는 3D 파일이 아닙니다: ${name} (${FILE_TYPES.join(', ')})`);
  }
  return name;
}

let webgl2 = null;
function hasWebGL2() {
  if (webgl2 === null) {
    const gl = document.createElement('canvas').getContext('webgl2');
    webgl2 = !!gl;
    if (gl) gl.getExtension('WEBGL_lose_context')?.loseContext(); // browsers allow only a few live contexts
  }
  return webgl2;
}

/** True when a block in the middle of the picture just drawn differs from the corner pixel (the background), that
 *  is the object shows. Read right after render, before the browser clears the canvas. Only used until it is true. */
function objectVisible(renderer) {
  const gl = renderer.getContext();
  const background = new Uint8Array(4);
  gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, background);
  const size = 24, x = Math.floor(gl.drawingBufferWidth / 2 - size / 2), y = Math.floor(gl.drawingBufferHeight / 2 - size / 2);
  const pixels = new Uint8Array(size * size * 4);
  gl.readPixels(Math.max(0, x), Math.max(0, y), size, size, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
  for (let i = 0; i < pixels.length; i += 4) {
    if (Math.abs(pixels[i] - background[0]) + Math.abs(pixels[i + 1] - background[1]) +
        Math.abs(pixels[i + 2] - background[2]) > 24) return true;
  }
  return false;
}

/**
 * container: an element with a size (the canvas fills it).
 * options.background  CSS colour behind the object, default '#1d1f24'
 * options.maxPixelRatio  cap on devicePixelRatio, default 1.5 (phones have 3, which costs a lot for little)
 * options.fov  vertical field of view in degrees, default 40
 * options.shadow  a soft shadow on the floor under the object (see floorShadow), default false (the app's ViewerPane passes true)
 * options.onStats  called about once a second with { downloadMs, firstFrameMs, fps, longestFrameMs, splats, bytes }
 *   downloadMs: reading the file; firstFrameMs: from the start of load() to the first frame where the object shows;
 *   longestFrameMs: the longest gap between two frames in the last second (above ~50 ms a turn looks jerky).
 */
export function createViewer(container, options = {}) {
  // onFrame(canvas): called right after each frame is drawn, while the canvas still holds it (the app's ?look=glass
  // lens copies it then; a WebGL canvas read later in the frame may already be cleared).
  const { background = '#1d1f24', maxPixelRatio = 1.5, fov = 40, onStats = null, onFrame = null } = options;
  let shadowOn = !!options.shadow;
  let sceneView = null; // load()'s `scene`: how to show a place (a video's result) instead of one object
  if (!hasWebGL2()) throw new Error('이 브라우저는 WebGL2를 쓸 수 없어 3D를 보여 줄 수 없습니다.');

  const renderer = new THREE.WebGLRenderer({ antialias: false });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, maxPixelRatio));
  renderer.setClearColor(new THREE.Color(background));
  renderer.domElement.style.display = 'block';
  renderer.domElement.style.width = '100%';
  renderer.domElement.style.height = '100%';
  renderer.domElement.style.touchAction = 'none'; // the page must not scroll while a finger turns the object
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(fov, 1, 0.01, 100);
  const spark = new SparkRenderer({ renderer });
  scene.add(spark);
  const floor = floorShadow();
  scene.add(floor);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.enablePan = false; // the object stays in the middle; one finger turns, two fingers zoom
  controls.rotateSpeed = 0.8;

  let mesh = null;
  let home = { target: new THREE.Vector3(), position: new THREE.Vector3(0, 0, 3) };
  let radius = 0.87; // Idol objects fit in [-0.5, 0.5]^3
  const stats = { downloadMs: null, firstFrameMs: null, fps: 0, longestFrameMs: 0, splats: 0, bytes: null };
  let loadStart = null, waitingFirstFrame = false, frames = 0, lastReport = performance.now();
  let lastFrame = null, longest = 0;
  const linked = new Set();
  let syncing = false;
  let visibleWaiters = []; // whenVisible() promises, kept until the object shows
  let boxWaiters = [];     // objectBox() promises, answered right after the next frame is drawn
  let turn = null;         // turnOnce(): { start, duration, offset, done } while the camera goes once around

  /** turnOnce(): the camera goes once around the object at the same height and distance, slow-fast-slow, and ends
   *  exactly where it started. A hand on the object stops it at once. */
  function stepTurn(now) {
    const t = Math.min(1, (now - turn.start) / turn.duration);
    const eased = (1 - Math.cos(Math.PI * t)) / 2;
    camera.position.copy(controls.target).add(turn.offset.clone().applyAxisAngle(camera.up, eased * Math.PI * 2));
    if (t >= 1) endTurn();
  }
  function endTurn() {
    if (!turn) return;
    const { done } = turn;
    turn = null;
    done();
  }

  let photoFov = null; // the photo's field of view, used instead of `fov` when the camera file is given

  /** The photo is square: on a screen taller than wide, keep the photo's angle across the narrow (horizontal) side,
   *  so the object fills the width the way it filled the photo. */
  function applyFov() {
    const base = photoFov || fov;
    camera.fov = camera.aspect >= 1 ? base
      : THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(base) / 2) / camera.aspect));
    camera.updateProjectionMatrix();
  }

  function resize() {
    const width = Math.max(1, container.clientWidth), height = Math.max(1, container.clientHeight);
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    applyFov();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(container);
  resize();

  /** Distance at which a sphere of `radius` fills the narrower side of the view. */
  function fitDistance() {
    const vertical = THREE.MathUtils.degToRad(camera.fov);
    const horizontal = 2 * Math.atan(Math.tan(vertical / 2) * camera.aspect);
    return 1.1 * radius / Math.sin(Math.min(vertical, horizontal) / 2);
  }

  /** First view: where the photo was taken from (same angle, distance and field of view), or else from the front
   *  and a little above, at the distance where the object fills the view. */
  function setHome(view, sphere) {
    photoFov = view ? view.fov : null;
    applyFov();
    if (sceneView && sceneView.distance) {
      const up = THREE.MathUtils.degToRad(sceneView.elevation == null ? DEFAULT_VIEW.elevation : sceneView.elevation);
      const target = new THREE.Vector3(...(sceneView.target || [0, 0, 0]));
      home = { target, position: target.clone().addScaledVector(idolToThree(idolDirection(0, up)), sceneView.distance) };
    } else if (view) {
      home = { target: view.target.clone(), position: view.position.clone() };
    } else {
      home = { target: sphere.center.clone(),
               position: sphere.center.clone().addScaledVector(defaultDirection(), fitDistance()) };
    }
    camera.position.copy(home.position);
    controls.target.copy(home.target);
    controls.minDistance = radius * 0.6;
    controls.maxDistance = Math.max(fitDistance(), home.position.distanceTo(home.target)) * 4;
    controls.maxPolarAngle = Math.PI;
    if (sceneView && sceneView.distance) { // inside a place: near what was filmed, and not under the ground
      controls.minDistance = sceneView.distance * 0.5; // closer than this the view is only blur
      controls.maxDistance = sceneView.distance * 2.5;
      controls.maxPolarAngle = Math.PI / 2;
    }
    controls.update();
  }

  /** Where the camera looks from, and how far relative to the distance that fits the object. */
  function pose() {
    const offset = camera.position.clone().sub(controls.target);
    return { direction: offset.clone().normalize(), zoom: offset.length() / fitDistance() };
  }

  controls.addEventListener('start', endTurn);
  controls.addEventListener('change', () => {
    if (syncing) return;
    const current = pose();
    for (const other of linked) other._follow(current);
  });

  renderer.setAnimationLoop(() => {
    if (turn) stepTurn(performance.now());
    controls.update();
    // the frames read to find the object (objectVisible, objectBox) leave the shadow out, so it never counts as object
    floor.visible = shadowOn && !(sceneView && sceneView.shadow === false) && !!mesh && !waitingFirstFrame && !boxWaiters.length;
    renderer.render(scene, camera);
    if (onFrame) onFrame(renderer.domElement);
    if (boxWaiters.length) {
      const box = objectBox(renderer);
      for (const resolve of boxWaiters) resolve(box);
      boxWaiters = [];
    }
    frames += 1;
    const now = performance.now();
    if (lastFrame !== null) longest = Math.max(longest, now - lastFrame);
    lastFrame = now;
    // Spark sorts in a worker, so the object can appear a few frames after the file is decoded: wait for it.
    if (waitingFirstFrame && (objectVisible(renderer) || now - loadStart > 20000)) {
      waitingFirstFrame = false;
      stats.firstFrameMs = Math.round(now - loadStart);
      for (const resolve of visibleWaiters) resolve();
      visibleWaiters = [];
    }
    if (now - lastReport >= 1000) {
      stats.fps = Math.round(frames * 1000 / (now - lastReport));
      stats.longestFrameMs = Math.round(longest);
      frames = 0;
      longest = 0;
      lastReport = now;
      if (onStats) onStats({ ...stats });
    }
  });

  const viewer = {
    /** source: URL, File, or { bytes: ArrayBuffer, name: 'x.ply' }. options.camera: URL, File, object or null.
     *  options.scene (지시 20): for a place made from a video; without it everything is as for one object.
     *    rotation   [x, y, z] in degrees, on top of the usual turn (a file whose "up" is not -y), default none
     *    shadow     false: no floor shadow under it
     *    distance   where the first view starts from, in the file's units (else: the whole file is fitted)
     *    target     the point the first view looks at, default [0, 0, 0]; elevation: degrees above it, default 15 */
    async load(source, { camera: cameraSource = null, scene: asScene = null } = {}) {
      loadStart = performance.now();
      stats.downloadMs = stats.firstFrameMs = null;
      let bytes, name;
      if (source && source.bytes) {
        bytes = source.bytes;
        name = fileName(source.name);
      } else {
        name = fileName(source);
        bytes = source instanceof File ? await source.arrayBuffer() : await (await fetchOk(source)).arrayBuffer();
      }
      stats.bytes = bytes.byteLength;
      stats.downloadMs = Math.round(performance.now() - loadStart);
      const cameraRecord = await readCamera(cameraSource);

      const next = new SplatMesh({ fileBytes: new Uint8Array(bytes), fileName: name });
      next.quaternion.copy(PLY_TO_THREE);
      if (asScene && asScene.rotation) {
        const [x, y, z] = asScene.rotation.map(THREE.MathUtils.degToRad);
        next.quaternion.premultiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(x, y, z)));
      }
      try {
        await next.initialized;
      } catch (error) {
        next.dispose();
        throw new Error(`3D 파일을 열지 못했습니다: ${name} (${error.message || error})`);
      }
      if (mesh) {
        scene.remove(mesh);
        mesh.dispose();
      }
      mesh = next;
      sceneView = asScene;
      scene.add(mesh);
      mesh.updateMatrixWorld(true);

      const box = mesh.getBoundingBox(true).applyMatrix4(mesh.matrixWorld);
      const sphere = box.getBoundingSphere(new THREE.Sphere());
      radius = Math.max(sphere.radius, 0.05);
      // the shadow: under the lowest point, as wide and deep as the object's footprint and a little more
      const across = Math.max(box.max.x - box.min.x, box.max.z - box.min.z);
      floor.scale.set(1.3 * Math.max(box.max.x - box.min.x, 0.5 * across), 1.3 * Math.max(box.max.z - box.min.z, 0.5 * across), 1);
      floor.position.set((box.min.x + box.max.x) / 2, box.min.y - 0.002, (box.min.z + box.max.z) / 2);
      stats.splats = mesh.packedSplats ? mesh.packedSplats.numSplats : null;
      setHome(photoView(cameraRecord), sphere);
      waitingFirstFrame = true;
      return { ...stats };
    },

    /** Go back to the first view (where the photo was taken, if the camera was given). */
    resetView() {
      endTurn();
      camera.position.copy(home.position);
      controls.target.copy(home.target);
      controls.update();
    },

    /** The soft shadow under the object on or off (option `shadow`). */
    setShadow(on) {
      shadowOn = !!on;
    },

    /** Colour behind the object (any CSS colour), e.g. when the page switches between its light and dark look. */
    setBackground(color) {
      renderer.setClearColor(new THREE.Color(color));
    },

    /** Resolves on the first frame where the object of the last load() shows (at once if it already shows). */
    whenVisible() {
      if (mesh && !waitingFirstFrame) return Promise.resolve();
      return new Promise(resolve => visibleWaiters.push(resolve));
    },

    /** Where the object is on the canvas in the next frame: { x, y, width, height } in CSS pixels, or null. */
    objectBox() {
      return new Promise(resolve => boxWaiters.push(resolve));
    },

    /** Once around the object in `duration` ms, ending where it started (the app shows "this is 3D" with it when a
     *  result first opens). Resolves when it ends, or when a hand on the object stops it. */
    turnOnce(duration = 3600) {
      endTurn();
      return new Promise(resolve => {
        turn = { start: performance.now(), duration, offset: camera.position.clone().sub(controls.target), done: resolve };
      });
    },

    /** Turn slowly by itself (for watching, and for measuring the frame rate while the view keeps changing). */
    setAutoRotate(on, speed = 4) {
      if (on) endTurn();
      controls.autoRotate = !!on;
      controls.autoRotateSpeed = speed; // 4 = one turn in 15 s at 60 fps
    },

    /** Turning one viewer turns the other (two results side by side). Each keeps its own object in frame: the
     *  same direction, and the same zoom relative to the distance that fits its object. */
    link(other) {
      linked.add(other);
      other._links().add(viewer);
      other._follow(pose());
    },

    unlink(other) {
      linked.delete(other);
      other._links().delete(viewer);
    },

    get stats() {
      return { ...stats };
    },

    dispose() {
      endTurn();
      renderer.setAnimationLoop(null);
      for (const other of [...linked]) viewer.unlink(other);
      observer.disconnect();
      controls.dispose();
      if (mesh) mesh.dispose();
      floor.geometry.dispose();
      floor.material.map.dispose();
      floor.material.dispose();
      spark.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
    },

    _links: () => linked,

    _follow({ direction, zoom }) {
      syncing = true;
      camera.position.copy(controls.target).addScaledVector(direction, zoom * fitDistance());
      controls.update();
      syncing = false;
    },
  };
  return viewer;
}

/**
 * Two results side by side (or one above the other on a phone held upright), turning together.
 * container: an element with a size. Returns { left, right, dispose }.
 */
export function createCompare(container, options = {}) {
  const wrap = document.createElement('div');
  wrap.className = 'idol-compare';
  Object.assign(wrap.style, { display: 'grid', gap: '2px', width: '100%', height: '100%' });
  const panes = [document.createElement('div'), document.createElement('div')];
  for (const pane of panes) {
    Object.assign(pane.style, { position: 'relative', minWidth: '0', minHeight: '0' });
    wrap.appendChild(pane);
  }
  container.appendChild(wrap);
  const layout = () => {
    const upright = container.clientHeight > container.clientWidth;
    wrap.style.gridTemplateColumns = upright ? '1fr' : '1fr 1fr';
    wrap.style.gridTemplateRows = upright ? '1fr 1fr' : '1fr';
  };
  const observer = new ResizeObserver(layout);
  observer.observe(container);
  layout();

  const left = createViewer(panes[0], { ...options, onStats: options.onStatsLeft });
  const right = createViewer(panes[1], { ...options, onStats: options.onStatsRight });
  if (options.linked !== false) left.link(right);
  return {
    left, right, panes,
    dispose() {
      observer.disconnect();
      left.dispose();
      right.dispose();
      wrap.remove();
    },
  };
}
