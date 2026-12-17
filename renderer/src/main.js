import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm';

const stage = document.querySelector('#stage');
const stateEl = document.querySelector('#state');
const captionEl = document.querySelector('#caption');
const errorEl = document.querySelector('#error');
const connectionEl = document.querySelector('#connection');
const commandInput = document.querySelector('#command');
const commandForm = document.querySelector('#command-form');
const listenButton = document.querySelector('#listen');
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(32, innerWidth / innerHeight, 0.1, 100);
camera.position.set(0, 2.25, 3.7);
camera.lookAt(0, 2.35, 0);
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
stage.append(renderer.domElement);
scene.add(new THREE.HemisphereLight(0xb8eaff, 0x101720, 2.0));
const key = new THREE.DirectionalLight(0xc8f4ff, 3.2); key.position.set(-3, 4, 5); scene.add(key);
const rim = new THREE.PointLight(0x11c9ed, 22, 9); rim.position.set(2.6, 1.7, -1); scene.add(rim);

let avatar = null;
let mixer = null;
let mode = 'idle';
let started = performance.now();

function removeSideWeapon(model) {
  const remove = [];
  model.updateMatrixWorld(true);
  model.traverse((object) => {
    if (!object.isMesh || !object.geometry) return;
    if (!object.geometry.boundingBox) object.geometry.computeBoundingBox();
    const box = object.geometry.boundingBox;
    // This asset stores the weapon as three meshes far to +X of the body.
    if (box && box.min.x > 110) remove.push(object);
  });
  for (const object of remove) object.parent?.remove(object);
}

function makeFallback() {
  // Temporary procedural stand-in for the licensed VRM asset.
  const group = new THREE.Group();
  const titanium = new THREE.MeshStandardMaterial({ color: 0x83949d, metalness: 0.88, roughness: 0.28 });
  const dark = new THREE.MeshStandardMaterial({ color: 0x111d26, metalness: 0.8, roughness: 0.34 });
  const glow = new THREE.MeshStandardMaterial({ color: 0x61eaff, emissive: 0x13bce0, emissiveIntensity: 3.1, metalness: 0.25, roughness: 0.2 });
  const add = (geo, mat, pos, scale) => { const m = new THREE.Mesh(geo, mat); m.position.set(...pos); m.scale.set(...scale); group.add(m); return m; };
  const trim = new THREE.MeshStandardMaterial({ color: 0x273c48, metalness: 0.92, roughness: 0.22 });
  const red = new THREE.MeshStandardMaterial({ color: 0x671e31, emissive: 0x9b1738, emissiveIntensity: 1.1, metalness: 0.72, roughness: 0.27 });
  add(new THREE.SphereGeometry(0.79, 48, 32), titanium, [0, 1.65, 0], [0.84, 1, 0.68]);
  add(new THREE.SphereGeometry(0.68, 48, 32), dark, [0, 1.69, 0.47], [0.86, 0.78, 0.32]);
  add(new THREE.BoxGeometry(1.22, 0.23, 0.2), trim, [0, 1.92, 0.57], [1, 1, 0.35]);
  for (const x of [-0.31, 0.31]) add(new THREE.SphereGeometry(0.105, 24, 16), glow, [x, 1.91, 0.66], [1.35, 0.72, 0.35]);
  for (const x of [-0.54, 0.54]) add(new THREE.BoxGeometry(0.14, 0.48, 0.12), trim, [x, 1.62, 0.62], [1, 1, 1]);
  add(new THREE.ConeGeometry(0.11, 0.28, 8), red, [0, 2.38, 0.02], [1, 1.4, 1]);
  add(new THREE.BoxGeometry(0.28, 0.3, 0.16), dark, [0, 1.55, 0.59], [1, 1, 0.5]);
  const mouth = add(new THREE.BoxGeometry(0.52, 0.055, 0.09), glow, [0, 1.25, 0.62], [1, 1, 1]);
  add(new THREE.CylinderGeometry(0.42, 0.52, 0.32, 8), dark, [0, 0.88, 0], [1, 1, 0.8]);
  add(new THREE.TorusGeometry(0.45, 0.035, 8, 48), glow, [0, 0.75, 0], [1, 0.38, 0.72]);
  add(new THREE.CylinderGeometry(0.66, 0.45, 0.7, 8), titanium, [0, 0.38, 0], [1.25, 1.05, 0.75]);
  add(new THREE.CylinderGeometry(0.35, 0.58, 0.68, 6), dark, [0, -0.2, 0], [1.1, 1, 0.7]);
  add(new THREE.TorusGeometry(0.58, 0.055, 8, 48), trim, [0, 0.2, 0], [1, 0.35, 0.72]);
  for (const x of [-0.68, 0.68]) {
    add(new THREE.SphereGeometry(0.16, 20, 16), dark, [x, 1.65, 0], [0.8, 1.35, 0.75]);
    add(new THREE.TorusGeometry(0.18, 0.035, 8, 32), glow, [x * 1.04, 1.65, 0], [0.8, 1.2, 0.75]);
    const shoulder = add(new THREE.IcosahedronGeometry(0.42, 1), titanium, [x * 1.42, 0.58, 0], [1.15, 0.85, 0.72]);
    shoulder.rotation.z = x < 0 ? 0.25 : -0.25;
    add(new THREE.BoxGeometry(0.24, 0.68, 0.38), trim, [x * 1.72, -0.03, 0], [1, 1, 1]);
  }
  for (let i = 0; i < 5; i++) add(new THREE.BoxGeometry(0.16, 0.09, 0.08), i === 2 ? glow : red, [-0.34 + i * 0.17, 0.47, 0.39], [1, 1, 1]);
  group.userData.mouth = mouth;
  return group;
}

async function loadAvatar(url) {
  const loader = new GLTFLoader();
  loader.register((parser) => new VRMLoaderPlugin(parser));
  const gltf = await loader.loadAsync(url);
  const vrm = gltf.userData.vrm;
  if (vrm) {
    avatar = vrm;
    VRMUtils.removeUnnecessaryVertices(gltf.scene);
    VRMUtils.removeUnnecessaryJoints(gltf.scene);
    avatar.scene.position.y = -0.25;
    scene.add(avatar.scene);
    mixer = new THREE.AnimationMixer(avatar.scene);
  } else {
    // Generic GLB fallback: center and fit static or animated glTF models.
    const model = gltf.scene;
    removeSideWeapon(model);
    const bounds = new THREE.Box3().setFromObject(model);
    const size = bounds.getSize(new THREE.Vector3());
    const center = bounds.getCenter(new THREE.Vector3());
    const height = Math.max(size.y, 0.001);
    model.scale.setScalar(3.5 / height);
    model.position.set(-center.x * model.scale.x, -bounds.min.y * model.scale.y - 0.25, -center.z * model.scale.z);
    scene.add(model);
    camera.position.set(0, 2.35, 3.65);
    camera.lookAt(0, 2.45, 0);
    avatar = { scene: model, update() {} };
    if (gltf.animations.length) {
      mixer = new THREE.AnimationMixer(model);
      gltf.animations.forEach((clip) => mixer.clipAction(clip).play());
    }
    // Remove the procedural placeholder once the supplied asset is ready.
    const standIn = scene.children.find((child) => child.userData.mouth);
    if (standIn) scene.remove(standIn);
    errorEl.textContent = '';
  }
}

async function loadLocalModel(file) {
  const loader = new GLTFLoader();
  loader.register((parser) => new VRMLoaderPlugin(parser));
  errorEl.textContent = `Loading ${file.name}…`;
  const data = await file.arrayBuffer();
  const gltf = await new Promise((resolve, reject) => loader.parse(data, '', resolve, reject));
  const vrm = gltf.userData.vrm;
  const model = vrm?.scene ?? gltf.scene;
  if (!vrm) removeSideWeapon(model);
  const bounds = new THREE.Box3().setFromObject(model);
  const size = bounds.getSize(new THREE.Vector3());
  const center = bounds.getCenter(new THREE.Vector3());
  model.scale.setScalar(3.5 / Math.max(size.y, 0.001));
  model.position.set(-center.x * model.scale.x, -bounds.min.y * model.scale.y - 0.25, -center.z * model.scale.z);
  scene.add(model);
  camera.position.set(0, 2.35, 3.65);
  camera.lookAt(0, 2.45, 0);
  if (avatar?.scene && avatar.scene !== model) scene.remove(avatar.scene);
  avatar = vrm ?? { scene: model, update() {} };
  mixer = null;
  if (gltf.animations.length) {
    mixer = new THREE.AnimationMixer(model);
    gltf.animations.forEach((clip) => mixer.clipAction(clip).play());
  }
  const standIn = scene.children.find((child) => child.userData.mouth);
  if (standIn) scene.remove(standIn);
  errorEl.textContent = gltf.animations.length ? '' : `${file.name} loaded · static model (no embedded animation)`;
  captionEl.textContent = file.name.replace(/\.(glb|gltf)$/i, '');
}

scene.add(makeFallback());
const haloMat = new THREE.MeshBasicMaterial({ color: 0x20cbed, transparent: true, opacity: 0.2, side: THREE.DoubleSide });
const halo = new THREE.Mesh(new THREE.TorusGeometry(1.55, 0.012, 8, 120), haloMat);
halo.position.set(0, 1.15, -0.75); scene.add(halo);
const innerHalo = new THREE.Mesh(new THREE.TorusGeometry(1.34, 0.008, 8, 120), new THREE.MeshBasicMaterial({ color: 0x467fbb, transparent: true, opacity: 0.35 }));
innerHalo.position.set(0, 1.15, -0.8); scene.add(innerHalo);
const modelUrl = new URLSearchParams(location.search).get('model') || '/models/optimus_prime.glb';
if (modelUrl) loadAvatar(modelUrl).catch((err) => { errorEl.textContent = `Local model not found. Use LOAD LOCAL GLB to choose your file.`; console.warn('Model load failed:', err); });
const modelInput = document.querySelector('#model-file');
document.querySelector('#load-model').addEventListener('click', () => modelInput.click());
modelInput.addEventListener('change', async () => {
  const file = modelInput.files?.[0];
  if (!file) return;
  try { await loadLocalModel(file); }
  catch (err) { errorEl.textContent = `Could not load ${file.name}: ${err.message}`; }
  modelInput.value = '';
});

function setState(next, text) {
  if (!['idle', 'listening', 'thinking', 'speaking', 'alert'].includes(next)) return;
  mode = next; stateEl.textContent = next.toUpperCase();
  if (typeof text === 'string') captionEl.textContent = text;
}

// Renderer message contract. A later Python bridge can send these same events.
window.addEventListener('message', (event) => {
  const data = event.data;
  if (!data || data.source !== 'luna' || typeof data.type !== 'string') return;
  if (data.type === 'state') setState(data.state, data.text);
  if (data.type === 'response') captionEl.textContent = String(data.text ?? '');
  if (data.type === 'speech-level' && avatar?.expressionManager) {
    avatar.expressionManager.setValue('aa', THREE.MathUtils.clamp(Number(data.level) || 0, 0, 1));
  }
});
let rendererSocket;
function connectAssistantBridge() {
  rendererSocket = new WebSocket('ws://127.0.0.1:8765');
  rendererSocket.addEventListener('open', () => { connectionEl.textContent = 'LUNA BACKEND CONNECTED'; connectionEl.style.color = '#67e8a5'; });
  rendererSocket.addEventListener('message', ({ data }) => {
    try {
      const event = JSON.parse(data);
      if (event.source !== 'luna') return;
      if (event.type === 'state') setState(event.state, event.text);
      if (event.type === 'response') captionEl.textContent = String(event.text ?? '');
      if (event.type === 'transcript') { commandInput.value = String(event.text ?? ''); commandInput.focus(); }
      if (event.type === 'error') errorEl.textContent = String(event.text ?? 'Voice input failed.');
    } catch (err) { console.warn('Invalid LUNA bridge event:', err); }
  });
  rendererSocket.addEventListener('close', () => { connectionEl.textContent = 'BACKEND OFFLINE · START LUNA'; connectionEl.style.color = '#ffbf8d'; setTimeout(connectAssistantBridge, 1500); });
  rendererSocket.addEventListener('error', () => rendererSocket.close());
}
connectAssistantBridge();
commandForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const text = commandInput.value.trim();
  if (!text || rendererSocket?.readyState !== WebSocket.OPEN) return;
  rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'query', text }));
  commandInput.value = '';
});
listenButton.addEventListener('click', () => {
  if (rendererSocket?.readyState === WebSocket.OPEN) rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'listen' }));
});
window.lunaAvatar = Object.freeze({ setState, loadAvatar });

const clock = new THREE.Clock();
function frame(now) {
  requestAnimationFrame(frame);
  const t = (now - started) / 1000;
  const delta = clock.getDelta();
  const pulse = mode === 'listening' ? 0.045 : mode === 'thinking' ? 0.025 : mode === 'speaking' ? 0.035 : 0.012;
  const fallback = scene.children.find((o) => o.userData.mouth);
  const target = avatar?.scene ?? fallback;
  if (target) { target.rotation.y = Math.sin(t * (mode === 'thinking' ? 1.1 : 0.38)) * pulse * 4; target.position.y = -0.25 + Math.sin(t * 1.3) * pulse; }
  halo.rotation.z = t * 0.12;
  innerHalo.rotation.z = -t * 0.18;
  haloMat.opacity = mode === 'listening' ? 0.42 + Math.sin(t * 4) * 0.12 : 0.18 + Math.sin(t * 1.2) * 0.035;
  if (fallback) fallback.userData.mouth.scale.y = mode === 'speaking' ? 1 + Math.abs(Math.sin(t * 12)) * 4 : 1;
  if (avatar) { avatar.update(delta); mixer?.update(delta); }
  renderer.render(scene, camera);
}
requestAnimationFrame(frame);
addEventListener('resize', () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });
