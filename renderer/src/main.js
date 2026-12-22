import * as THREE from 'three';
import { createSphereWordCloud } from './sphere_wordcloud.js';

const stage = document.querySelector('#stage');
const stateEl = document.querySelector('#state');
const captionEl = document.querySelector('#caption');
const errorEl = document.querySelector('#error');
const connectionEl = document.querySelector('#connection');
const latencyEl = document.querySelector('#latency');
const commandInput = document.querySelector('#command');
const commandForm = document.querySelector('#command-form');
const listenButton = document.querySelector('#listen');
const sparkleButton = document.querySelector('#sparkle');
const workActions = document.querySelector('.work-actions');
const modesEl = document.querySelector('.modes');
const waveform = document.querySelector('#waveform');
const waveCtx = waveform?.getContext('2d');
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

const MODE_META = {
  chat: { placeholder: 'Ask anything…', seed: 'CHAT DIALOGUE LUNA' },
  search: { placeholder: 'Search the web…', seed: 'SEARCH' },
  generate: { placeholder: 'Describe what to draft…', seed: 'PLAN NOTES TASKS GENERATE' },
  analyze: { placeholder: 'Analyze text, or send empty for clipboard…', seed: 'ANALYZE CLIPBOARD OFFICE' },
};

let queryMode = 'chat';
let mode = 'idle';
let started = performance.now();
let querySentAt = 0;
let lastLatencyMs = null;
let inputEnergy = 0;
let speechLevel = 0;
let speechStartedAt = 0;
let speechLevelLiveUntil = 0;
let rendererSocket;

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

const wordCloud = createSphereWordCloud(camera);
scene.add(wordCloud.group);

function setLatencyLabel(text) {
  if (latencyEl) latencyEl.textContent = text;
}

function syncQueryHint() {
  const meta = MODE_META[queryMode] ?? MODE_META.chat;
  wordCloud.setQueryHint(`${meta.seed} ${commandInput.value}`);
}

function setQueryMode(next) {
  if (!MODE_META[next]) return;
  queryMode = next;
  commandInput.placeholder = MODE_META[next].placeholder;
  for (const button of modesEl.querySelectorAll('[data-mode]')) {
    button.setAttribute('aria-selected', String(button.dataset.mode === next));
  }
  syncQueryHint();
}

function applyMode(text) {
  const trimmed = text.trim();
  if (queryMode === 'search') {
    if (!trimmed) return '';
    if (/^(search|look up|web search|list |find )/i.test(trimmed)) return trimmed;
    return `search web for ${trimmed}`;
  }
  if (queryMode === 'analyze') {
    if (!trimmed) return 'summarize clipboard';
    if (/^(summarize|analyze|explain|inspect)/i.test(trimmed)) return trimmed;
    return `analyze ${trimmed}`;
  }
  return trimmed;
}

function setState(next, text) {
  if (!['idle', 'listening', 'thinking', 'speaking', 'alert'].includes(next)) return;
  const previous = mode;
  mode = next;
  const labels = {
    idle: 'Idle',
    listening: 'Listening',
    thinking: 'Thinking',
    speaking: 'Streaming',
    alert: 'Alert',
  };
  stateEl.textContent = labels[next];
  stateEl.dataset.state = next;
  listenButton.setAttribute('aria-pressed', String(next === 'listening'));
  document.body.dataset.state = next;
  if (typeof text === 'string') captionEl.textContent = text;
  else if (next === 'idle' && previous === 'listening') captionEl.textContent = 'Ready when you are.';
  if (next === 'thinking' && querySentAt) setLatencyLabel('Lat …');
}

function setResponse(text) {
  captionEl.textContent = String(text ?? '');
  wordCloud.triggerResponse();
  if (querySentAt) {
    lastLatencyMs = Math.round(performance.now() - querySentAt);
    querySentAt = 0;
    setLatencyLabel(`Lat ${lastLatencyMs} ms`);
  }
}

window.addEventListener('message', (event) => {
  const data = event.data;
  if (!data || data.source !== 'luna' || typeof data.type !== 'string') return;
  if (data.type === 'state') { setState(data.state, data.text); if (data.state === 'speaking') speechStartedAt = performance.now(); }
  if (data.type === 'response') setResponse(data.text);
  if (data.type === 'speech-level') {
    speechLevel = THREE.MathUtils.clamp(Number(data.level) || 0, 0, 1);
    speechLevelLiveUntil = performance.now() + 220;
  }
});

function connectAssistantBridge() {
  rendererSocket = new WebSocket('ws://127.0.0.1:8765');
  rendererSocket.addEventListener('open', () => {
    connectionEl.textContent = 'System online';
    connectionEl.style.color = '#67e8d6';
  });
  rendererSocket.addEventListener('message', ({ data }) => {
    try {
      const event = JSON.parse(data);
      if (event.source !== 'luna') return;
      if (event.type === 'state') { setState(event.state, event.text); if (event.state === 'speaking') speechStartedAt = performance.now(); }
      if (event.type === 'response') setResponse(event.text);
      if (event.type === 'speech-level') {
        speechLevel = THREE.MathUtils.clamp(Number(event.level) || 0, 0, 1);
        speechLevelLiveUntil = performance.now() + 220;
      }
      if (event.type === 'transcript') { commandInput.value = String(event.text ?? ''); commandInput.focus(); syncQueryHint(); }
      if (event.type === 'error') {
        errorEl.textContent = String(event.text ?? 'Voice input failed.');
        if (mode === 'listening') setState('idle', 'Ready when you are.');
      }
    } catch (err) { console.warn('Invalid LUNA bridge event:', err); }
  });
  rendererSocket.addEventListener('close', () => {
    connectionEl.textContent = 'System offline';
    connectionEl.style.color = '#ffbf8d';
    setTimeout(connectAssistantBridge, 1500);
  });
  rendererSocket.addEventListener('error', () => rendererSocket.close());
}
connectAssistantBridge();

function sendQuery(text, { raw = false } = {}) {
  const payload = raw ? text.trim() : applyMode(text);
  if (!payload || rendererSocket?.readyState !== WebSocket.OPEN) return;
  querySentAt = performance.now();
  rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'query', text: payload }));
  setState('thinking', payload);
  commandInput.value = '';
  inputEnergy = 0.9;
  syncQueryHint();
  wordCloud.triggerResponse();
}

commandForm.addEventListener('submit', (event) => {
  event.preventDefault();
  sendQuery(commandInput.value);
});
workActions.addEventListener('click', (event) => {
  const button = event.target.closest('button[data-query]');
  if (button) sendQuery(button.dataset.query, { raw: true });
});
modesEl.addEventListener('click', (event) => {
  const button = event.target.closest('button[data-mode]');
  if (button) {
    setQueryMode(button.dataset.mode);
    commandInput.focus();
  }
});
listenButton.addEventListener('click', () => {
  if (rendererSocket?.readyState !== WebSocket.OPEN) return;
  rendererSocket.send(JSON.stringify({ source: 'renderer', type: 'listen' }));
  wordCloud.setQueryHint(`${MODE_META.chat.seed} VOICE LISTEN`);
});
sparkleButton.addEventListener('click', () => commandInput.focus());
commandInput.addEventListener('input', () => {
  inputEnergy = Math.min(1, inputEnergy + 0.35);
  syncQueryHint();
});
window.lunaInterface = Object.freeze({ setState, setQueryMode });

window.addEventListener('pointermove', (event) => {
  wordCloud.setPointer(event.clientX, event.clientY, innerWidth, innerHeight);
}, { passive: true });
window.addEventListener('pointerout', (event) => {
  if (event.relatedTarget === null) wordCloud.clearPointer();
});
window.addEventListener('blur', wordCloud.clearPointer);
syncQueryHint();

function drawWaveform(now, level) {
  if (!waveCtx || !waveform) return;
  const width = waveform.width;
  const height = waveform.height;
  waveCtx.clearRect(0, 0, width, height);
  const bars = 18;
  const listeningBoost = mode === 'listening' ? 0.55 : 0;
  const thinkingBoost = mode === 'thinking' ? 0.4 : 0;
  for (let index = 0; index < bars; index += 1) {
    const wave = Math.abs(Math.sin(now / 170 + index * 0.62));
    const amp = Math.min(1, level * 0.9 + inputEnergy * 0.45 + listeningBoost + thinkingBoost * wave);
    const barHeight = Math.max(4, (0.18 + wave * amp) * height * 0.86);
    const x = 4 + index * ((width - 8) / bars);
    waveCtx.fillStyle = `rgba(92, 239, 255, ${0.28 + amp * 0.6})`;
    waveCtx.fillRect(x, (height - barHeight) / 2, 4, barHeight);
  }
}

const clock = new THREE.Clock();
function frame(now) {
  requestAnimationFrame(frame);
  const t = (now - started) / 1000;
  const delta = clock.getDelta();
  if (mode === 'speaking' && now > speechLevelLiveUntil && speechLevel < 0.04) {
    speechLevel = 0.16 + Math.abs(Math.sin((now - speechStartedAt) / 115)) * 0.62
      + Math.abs(Math.sin((now - speechStartedAt) / 71)) * 0.18;
  } else if (mode !== 'speaking') {
    speechLevel *= 0.82;
  }
  inputEnergy *= 0.94;
  drawWaveform(now, speechLevel);
  wordCloud.update(delta, t, mode, speechLevel);
  renderer.render(scene, camera);
}
requestAnimationFrame(frame);
