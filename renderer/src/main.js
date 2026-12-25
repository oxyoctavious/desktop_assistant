import * as THREE from 'three';
import { createParticleOrb } from './particle_orb.js';

const stage = document.querySelector('#stage');
const errorEl = document.querySelector('#error');
const commandInput = document.querySelector('#command');
const commandForm = document.querySelector('#command-form');
const listenButton = document.querySelector('#listen');
const coreHit = document.querySelector('#core-hit');
const statusEl = document.querySelector('#hud-status');
const linkEl = document.querySelector('#hud-link');
const transcriptEl = document.querySelector('#transcript');
const brainEl = document.querySelector('#sys-brain');
const earsEl = document.querySelector('#sys-ears');
const voiceEl = document.querySelector('#sys-voice');
window.__orbErrors = [];
window.addEventListener('error', (event) => {
  window.__orbErrors.push(String(event.message || event.error || 'error'));
});

const scene = new THREE.Scene();
const baseCameraFov = 36;
const camera = new THREE.PerspectiveCamera(baseCameraFov, 1, 0.1, 100);
camera.position.set(0, 0.08, 4.35);
camera.lookAt(0, 0, 0);
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.NoToneMapping;
renderer.setClearColor(0x000000, 0);
stage.prepend(renderer.domElement);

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

function setLink(online) {
  document.body.dataset.link = online ? 'online' : 'offline';
  if (linkEl) linkEl.textContent = online ? 'ONLINE' : 'OFFLINE';
}

function resizeRenderer() {
  const width = Math.max(1, stage.clientWidth);
  const height = Math.max(1, stage.clientHeight);
  camera.aspect = width / height;
  const aspectForFov = Math.min(camera.aspect, 1);
  camera.fov = Math.min(
    78,
    THREE.MathUtils.radToDeg(
      2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(baseCameraFov / 2)) / aspectForFov),
    ),
  );
  camera.position.z = width < 420 ? 4.85 : 4.35;
  camera.position.y = 0.04;
  camera.lookAt(0, 0, 0);
  camera.updateProjectionMatrix();
  renderer.setSize(width, height, false);
}
addEventListener('resize', resizeRenderer);
if (typeof ResizeObserver === 'function') {
  new ResizeObserver(resizeRenderer).observe(stage);
}
resizeRenderer();

const particleOrb = createParticleOrb(camera);
scene.add(particleOrb.group);

function setError(message) {
  errorEl.textContent = message;
}

function appendTranscript(speaker, text) {
  const clean = String(text ?? '').trim();
  if (!clean || !transcriptEl) return;
  const line = document.createElement('p');
  line.className = `log-line ${speaker === 'ORION' ? 'orion' : 'you'}`;
  const who = document.createElement('b');
  who.textContent = speaker;
  line.append(who, document.createTextNode(clean));
  transcriptEl.append(line);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

function setState(next) {
  if (!['idle', 'listening', 'thinking', 'speaking', 'alert'].includes(next)) return;
  mode = next;
  listenButton.setAttribute('aria-pressed', String(next === 'listening'));
  document.body.dataset.state = next;
  const label = STATE_LABELS[next] || 'STANDBY';
  if (statusEl) statusEl.textContent = label;
}

function applySystem(event) {
  if (event.brain && brainEl) brainEl.textContent = event.brain;
  if (event.ears && earsEl) earsEl.textContent = event.ears;
  if (event.voice && voiceEl) voiceEl.textContent = event.voice;
}

window.addEventListener('message', (event) => {
  const data = event.data;
  if (!data || data.source !== 'luna' || typeof data.type !== 'string') return;
  if (data.type === 'state') {
    setState(data.state);
    if (data.state === 'speaking') speechStartedAt = performance.now();
  }
  if (data.type === 'response') {
    appendTranscript('ORION', data.text);
    if (String(data.text ?? '').trim()) particleOrb.triggerResponse();
  }
  if (data.type === 'system') applySystem(data);
  if (data.type === 'speech-level') {
    speechLevel = THREE.MathUtils.clamp(Number(data.level) || 0, 0, 1);
    speechLevelLiveUntil = performance.now() + 220;
  }
});

function connectAssistantBridge() {
  rendererSocket = new WebSocket('ws://127.0.0.1:8765');
  rendererSocket.addEventListener('open', () => {
    setLink(true);
    if (errorEl.textContent.startsWith('ORION backend is offline')) setError('');
    rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'hello' }));
  });
  rendererSocket.addEventListener('message', ({ data }) => {
    try {
      const event = JSON.parse(data);
      if (event.source !== 'luna') return;
      if (event.type === 'state') {
        setState(event.state);
        if (event.state === 'speaking') speechStartedAt = performance.now();
      }
      if (event.type === 'response') {
        appendTranscript('ORION', event.text);
        if (String(event.text ?? '').trim()) particleOrb.triggerResponse();
      }
      if (event.type === 'system') applySystem(event);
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
    setLink(false);
    setError('ORION backend is offline. Reconnecting…');
    setTimeout(connectAssistantBridge, 1500);
  });
  rendererSocket.addEventListener('error', () => rendererSocket.close());
}
connectAssistantBridge();

function startListen() {
  if (rendererSocket?.readyState !== WebSocket.OPEN) {
    setError('ORION is reconnecting. Try again in a moment.');
    return;
  }
  if (mode === 'listening') return;
  setError('');
  rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'listen' }));
}

function sendQuery(text) {
  const payload = text.trim();
  if (!payload) return;
  if (rendererSocket?.readyState !== WebSocket.OPEN) {
    setError('ORION is reconnecting. Try again in a moment.');
    return;
  }

  setError('');
  appendTranscript('YOU', payload);
  rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'query', text: payload }));
  setState('thinking');
  commandInput.value = '';
}

commandForm.addEventListener('submit', (event) => {
  event.preventDefault();
  sendQuery(commandInput.value);
});
listenButton.addEventListener('click', startListen);
coreHit.addEventListener('click', startListen);
window.addEventListener('keydown', (event) => {
  if (event.code !== 'Space' || event.repeat) return;
  const tag = (event.target && event.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || event.target === commandInput) return;
  event.preventDefault();
  startListen();
});
window.lunaInterface = Object.freeze({ setState });
window.orionInterface = window.lunaInterface;

window.addEventListener('pointermove', (event) => {
  const box = stage.getBoundingClientRect();
  particleOrb.setPointer(event.clientX - box.left, event.clientY - box.top, box.width, box.height);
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
