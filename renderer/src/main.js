import * as THREE from 'three';
import { createSphereWordCloud } from './sphere_wordcloud.js';

const stage = document.querySelector('#stage');
const stateEl = document.querySelector('#state');
const captionEl = document.querySelector('#caption');
const errorEl = document.querySelector('#error');
const connectionEl = document.querySelector('#connection');
const commandInput = document.querySelector('#command');
const commandForm = document.querySelector('#command-form');
const listenButton = document.querySelector('#listen');
const workActions = document.querySelector('.work-actions');
const scene = new THREE.Scene();
const baseCameraFov = 38;
const camera = new THREE.PerspectiveCamera(baseCameraFov, innerWidth / innerHeight, 0.1, 100);
camera.position.set(0, 0.08, 5.8);
camera.lookAt(0, 0, 0);
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
renderer.setSize(innerWidth, innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
stage.append(renderer.domElement);
function resizeRenderer() {
  camera.aspect = innerWidth / innerHeight;
  const aspectForFov = Math.min(camera.aspect, 1);
  camera.fov = Math.min(
    80,
    THREE.MathUtils.radToDeg(
      2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(baseCameraFov / 2)) / aspectForFov),
    ),
  );
  camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight);
}
addEventListener('resize', resizeRenderer);
resizeRenderer();

const wordCloud = createSphereWordCloud(camera);
scene.add(wordCloud.group);
let mode = 'idle';
let started = performance.now();

function setState(next, text) {
  if (!['idle', 'listening', 'thinking', 'speaking', 'alert'].includes(next)) return;
  mode = next;
  stateEl.textContent = next.toUpperCase();
  stateEl.dataset.state = next;
  if (typeof text === 'string') captionEl.textContent = text;
}

function setResponse(text) {
  captionEl.textContent = String(text ?? '');
  wordCloud.triggerResponse();
}

let speechLevel = 0;

// Renderer message contract. A later Python bridge can send these same events.
window.addEventListener('message', (event) => {
  const data = event.data;
  if (!data || data.source !== 'luna' || typeof data.type !== 'string') return;
  if (data.type === 'state') setState(data.state, data.text);
  if (data.type === 'response') setResponse(data.text);
  if (data.type === 'speech-level') speechLevel = THREE.MathUtils.clamp(Number(data.level) || 0, 0, 1);
});
let rendererSocket;
function connectAssistantBridge() {
  rendererSocket = new WebSocket('ws://127.0.0.1:8765');
  rendererSocket.addEventListener('open', () => { connectionEl.textContent = 'BACKEND ONLINE'; connectionEl.style.color = '#67e8a5'; });
  rendererSocket.addEventListener('message', ({ data }) => {
    try {
      const event = JSON.parse(data);
      if (event.source !== 'luna') return;
      if (event.type === 'state') setState(event.state, event.text);
      if (event.type === 'response') setResponse(event.text);
      if (event.type === 'speech-level') speechLevel = THREE.MathUtils.clamp(Number(event.level) || 0, 0, 1);
      if (event.type === 'transcript') { commandInput.value = String(event.text ?? ''); commandInput.focus(); }
      if (event.type === 'error') errorEl.textContent = String(event.text ?? 'Voice input failed.');
    } catch (err) { console.warn('Invalid LUNA bridge event:', err); }
  });
  rendererSocket.addEventListener('close', () => { connectionEl.textContent = 'BACKEND OFFLINE'; connectionEl.style.color = '#ffbf8d'; setTimeout(connectAssistantBridge, 1500); });
  rendererSocket.addEventListener('error', () => rendererSocket.close());
}
connectAssistantBridge();
function sendQuery(text) {
  text = text.trim();
  if (!text || rendererSocket?.readyState !== WebSocket.OPEN) return;
  rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'query', text }));
  setState('thinking', text);
  commandInput.value = '';
}
commandForm.addEventListener('submit', (event) => { event.preventDefault(); sendQuery(commandInput.value); });
workActions.addEventListener('click', (event) => {
  const button = event.target.closest('button[data-query]');
  if (button) sendQuery(button.dataset.query);
});
listenButton.addEventListener('click', () => {
  if (rendererSocket?.readyState === WebSocket.OPEN) rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'listen' }));
});
window.lunaInterface = Object.freeze({ setState });

window.addEventListener('pointermove', (event) => {
  wordCloud.setPointer(event.clientX, event.clientY, innerWidth, innerHeight);
}, { passive: true });
window.addEventListener('pointerout', (event) => {
  if (event.relatedTarget === null) wordCloud.clearPointer();
});
window.addEventListener('blur', wordCloud.clearPointer);

const clock = new THREE.Clock();
function frame(now) {
  requestAnimationFrame(frame);
  const t = (now - started) / 1000;
  const delta = clock.getDelta();
  wordCloud.update(delta, t, mode, speechLevel);
  renderer.render(scene, camera);
}
requestAnimationFrame(frame);
