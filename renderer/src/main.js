import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm';

const stage = document.querySelector('#stage');
const stateEl = document.querySelector('#state');
const captionEl = document.querySelector('#caption');
const errorEl = document.querySelector('#error');
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(32, innerWidth / innerHeight, 0.1, 100);
camera.position.set(0, 1.5, 5.8);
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

function makeFallback() {
  // Temporary procedural stand-in for the licensed VRM asset.
  const group = new THREE.Group();
  const titanium = new THREE.MeshStandardMaterial({ color: 0x83949d, metalness: 0.88, roughness: 0.28 });
  const dark = new THREE.MeshStandardMaterial({ color: 0x111d26, metalness: 0.8, roughness: 0.34 });
  const glow = new THREE.MeshStandardMaterial({ color: 0x61eaff, emissive: 0x13bce0, emissiveIntensity: 3.1, metalness: 0.25, roughness: 0.2 });
  const add = (geo, mat, pos, scale) => { const m = new THREE.Mesh(geo, mat); m.position.set(...pos); m.scale.set(...scale); group.add(m); return m; };
  add(new THREE.SphereGeometry(0.79, 48, 32), titanium, [0, 1.45, 0], [0.84, 1, 0.68]);
  add(new THREE.BoxGeometry(1.22, 0.23, 0.2), dark, [0, 1.79, 0.57], [1, 1, 0.35]);
  for (const x of [-0.31, 0.31]) add(new THREE.SphereGeometry(0.105, 24, 16), glow, [x, 1.78, 0.66], [1.35, 0.72, 0.35]);
  add(new THREE.BoxGeometry(0.28, 0.3, 0.16), dark, [0, 1.43, 0.59], [1, 1, 0.5]);
  const mouth = add(new THREE.BoxGeometry(0.52, 0.055, 0.09), glow, [0, 1.13, 0.62], [1, 1, 1]);
  add(new THREE.CylinderGeometry(0.42, 0.52, 0.32, 8), dark, [0, 0.75, 0], [1, 1, 0.8]);
  add(new THREE.CylinderGeometry(0.66, 0.45, 0.7, 8), titanium, [0, 0.25, 0], [1, 1, 0.62]);
  for (const x of [-0.68, 0.68]) add(new THREE.SphereGeometry(0.16, 20, 16), dark, [x, 1.45, 0], [0.8, 1.35, 0.75]);
  group.userData.mouth = mouth;
  return group;
}

async function loadAvatar(url) {
  const loader = new GLTFLoader();
  loader.register((parser) => new VRMLoaderPlugin(parser));
  const gltf = await loader.loadAsync(url);
  avatar = gltf.userData.vrm;
  VRMUtils.removeUnnecessaryVertices(gltf.scene);
  VRMUtils.removeUnnecessaryJoints(gltf.scene);
  avatar.scene.position.y = -0.25;
  scene.add(avatar.scene);
  mixer = new THREE.AnimationMixer(avatar.scene);
}

scene.add(makeFallback());
const modelUrl = new URLSearchParams(location.search).get('model');
if (modelUrl) loadAvatar(modelUrl).catch((err) => { errorEl.textContent = `Could not load VRM: ${err.message}`; });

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
  if (fallback) fallback.userData.mouth.scale.y = mode === 'speaking' ? 1 + Math.abs(Math.sin(t * 12)) * 4 : 1;
  if (avatar) { avatar.update(delta); mixer?.update(delta); }
  renderer.render(scene, camera);
}
requestAnimationFrame(frame);
addEventListener('resize', () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });
