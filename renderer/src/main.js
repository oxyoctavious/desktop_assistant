import * as THREE from 'three';
import { createParticleOrb } from './particle_orb.js';

const stage = document.querySelector('#stage');
const errorEl = document.querySelector('#error');
const responseEl = document.querySelector('#response');
const commandInput = document.querySelector('#command');
const commandForm = document.querySelector('#command-form');
const listenButton = document.querySelector('#listen');
const statusEl = document.querySelector('#hud-status');
const modeEl = document.querySelector('#hud-mode');
const timeEl = document.querySelector('#hud-time');
const dateEl = document.querySelector('#hud-date');
const scene = new THREE.Scene();
const baseCameraFov = 36;
const camera = new THREE.PerspectiveCamera(baseCameraFov, innerWidth / innerHeight, 0.1, 100);
camera.position.set(0, 0.08, 5.9);
camera.lookAt(0, 0, 0);
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
renderer.setSize(innerWidth, innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
stage.append(renderer.domElement);

let mode = 'idle';
let started = performance.now();
let speechLevel = 0;
let speechStartedAt = 0;
let speechLevelLiveUntil = 0;
let rendererSocket;

const STATE_LABELS = {
  idle: 'STANDBY',
  listening: 'LISTENING',
  thinking: 'PROCESSING',
  speaking: 'SPEAKING',
  alert: 'ALERT',
};

function tickClock() {
  const now = new Date();
  if (timeEl) {
    timeEl.textContent = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
  }
  if (dateEl) {
    dateEl.textContent = now.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' }).toUpperCase();
  }
}
tickClock();
setInterval(tickClock, 1000);

function resizeRenderer() {
  camera.aspect = innerWidth / innerHeight;
  const aspectForFov = Math.min(camera.aspect, 1);
  camera.fov = Math.min(
    78,
    THREE.MathUtils.radToDeg(
      2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(baseCameraFov / 2)) / aspectForFov),
    ),
  );
  const short = innerHeight < 700;
  camera.position.z = innerWidth < 760 ? (short ? 7.55 : 6.85) : (short ? 6.85 : 6.05);
  camera.position.y = short ? 0.18 : 0.12;
  camera.lookAt(0, -0.12, 0);
  camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight);
}
addEventListener('resize', resizeRenderer);
resizeRenderer();

const particleOrb = createParticleOrb(camera);
scene.add(particleOrb.group);

function setError(message) {
  errorEl.textContent = message;
}

function setState(next) {
  if (!['idle', 'listening', 'thinking', 'speaking', 'alert'].includes(next)) return;
  mode = next;
  listenButton.setAttribute('aria-pressed', String(next === 'listening'));
  document.body.dataset.state = next;
  const label = STATE_LABELS[next] || 'STANDBY';
  if (statusEl) statusEl.textContent = label;
  if (modeEl) modeEl.textContent = label;
}

function setResponse(text) {
  responseEl.textContent = String(text ?? '').trim();
  responseEl.classList.toggle('visible', Boolean(responseEl.textContent));
  if (responseEl.textContent) particleOrb.triggerResponse();
}

window.addEventListener('message', (event) => {
  const data = event.data;
  if (!data || data.source !== 'luna' || typeof data.type !== 'string') return;
  if (data.type === 'state') {
    setState(data.state);
    if (data.state === 'speaking') speechStartedAt = performance.now();
  }
  if (data.type === 'response') setResponse(data.text);
  if (data.type === 'speech-level') {
    speechLevel = THREE.MathUtils.clamp(Number(data.level) || 0, 0, 1);
    speechLevelLiveUntil = performance.now() + 220;
  }
});

function connectAssistantBridge() {
  rendererSocket = new WebSocket('ws://127.0.0.1:8765');
  rendererSocket.addEventListener('open', () => {
    if (errorEl.textContent.startsWith('ORION backend is offline')) setError('');
  });
  rendererSocket.addEventListener('message', ({ data }) => {
    try {
      const event = JSON.parse(data);
      if (event.source !== 'luna') return;
      if (event.type === 'state') {
        setState(event.state);
        if (event.state === 'speaking') speechStartedAt = performance.now();
      }
      if (event.type === 'response') setResponse(event.text);
      if (event.type === 'speech-level') {
        speechLevel = THREE.MathUtils.clamp(Number(event.level) || 0, 0, 1);
        speechLevelLiveUntil = performance.now() + 220;
      }
      if (event.type === 'transcript') {
        commandInput.value = String(event.text ?? '');
        commandInput.focus();
      }
      if (event.type === 'error') {
        setError(String(event.text ?? 'Voice input failed.'));
        if (mode === 'listening') setState('idle');
      }
    } catch (err) {
      console.warn('Invalid ORION bridge event:', err);
    }
  });
  rendererSocket.addEventListener('close', () => {
    setError('ORION backend is offline. Reconnecting…');
    setTimeout(connectAssistantBridge, 1500);
  });
  rendererSocket.addEventListener('error', () => rendererSocket.close());
}
connectAssistantBridge();

function sendQuery(text) {
  const payload = text.trim();
  if (!payload) return;
  if (rendererSocket?.readyState !== WebSocket.OPEN) {
    setError('ORION is reconnecting. Try again in a moment.');
    return;
  }

  setError('');
  setResponse('');
  rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'query', text: payload }));
  setState('thinking');
  commandInput.value = '';
}

commandForm.addEventListener('submit', (event) => {
  event.preventDefault();
  sendQuery(commandInput.value);
});
listenButton.addEventListener('click', () => {
  if (rendererSocket?.readyState !== WebSocket.OPEN) {
    setError('ORION is reconnecting. Try again in a moment.');
    return;
  }
  setError('');
  rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'listen' }));
});
window.lunaInterface = Object.freeze({ setState });
window.orionInterface = window.lunaInterface;

window.addEventListener('pointermove', (event) => {
  particleOrb.setPointer(event.clientX, event.clientY, innerWidth, innerHeight);
}, { passive: true });
window.addEventListener('pointerout', (event) => {
  if (event.relatedTarget === null) particleOrb.clearPointer();
});
window.addEventListener('blur', particleOrb.clearPointer);

const clock = new THREE.Clock();
function frame(now) {
  requestAnimationFrame(frame);
  const elapsed = (now - started) / 1000;
  const delta = clock.getDelta();
  if (mode === 'speaking' && now > speechLevelLiveUntil && speechLevel < 0.04) {
    speechLevel = 0.16 + Math.abs(Math.sin((now - speechStartedAt) / 115)) * 0.62
      + Math.abs(Math.sin((now - speechStartedAt) / 71)) * 0.18;
  } else if (mode !== 'speaking') {
    speechLevel *= 0.82;
  }
  particleOrb.update(delta, elapsed, mode, speechLevel);
  renderer.render(scene, camera);
}
requestAnimationFrame(frame);
