import { NeuralOrb } from './neuralOrb';
import { OrbParams, resolveOrbState } from './orbStates';
import { drawSphere, makeMesh } from './neuralSphere';

const ACCENT = '#b388ff';
const hud = document.querySelector('#hud');
const canvas = document.querySelector('#orb-canvas');
const errorEl = document.querySelector('#error');
const commandInput = document.querySelector('#command');
const commandForm = document.querySelector('#command-form');
const listenButton = document.querySelector('#listen');
const coreHit = document.querySelector('#core-hit');
const statusEl = document.querySelector('#hud-status');
const nowStatusEl = document.querySelector('#now-status');
const nowPulse = document.querySelector('#now-pulse');
const nowFeed = document.querySelector('#now-feed');
const linkEl = document.querySelector('#hud-link');
const subEl = document.querySelector('#hud-sub');
const offlineEl = document.querySelector('#hud-offline');
const transcriptEl = document.querySelector('#transcript');
const brainEl = document.querySelector('#sys-brain');
const earsEl = document.querySelector('#sys-ears');
const voiceEl = document.querySelector('#sys-voice');
const clockEl = document.querySelector('#hud-clock');
const dateEl = document.querySelector('#hud-date');
const keysScrim = document.querySelector('#keys-scrim');
const keysList = document.querySelector('#keys-list');
const keysOpen = document.querySelector('#keys-open');
const studyOpen = document.querySelector('#study-open');
const studyScrim = document.querySelector('#study-scrim');
const studyClose = document.querySelector('#study-close');
const studyStatus = document.querySelector('#study-status');
const studyTopic = document.querySelector('#study-topic');
const studyStartForm = document.querySelector('#study-start-form');
const studyQuizBtn = document.querySelector('#study-quiz');
const studyCardsBtn = document.querySelector('#study-cards');
const studyTopics = document.querySelector('#study-topics');
const studyActive = document.querySelector('#study-active');
const studyFollowups = document.querySelector('#study-followups');
const studyProgress = document.querySelector('#study-progress');
const studyCurrent = document.querySelector('#study-current');
const studyAnswerForm = document.querySelector('#study-answer-form');
const studyAnswer = document.querySelector('#study-answer');
const studyFlip = document.querySelector('#study-flip');
const studyNext = document.querySelector('#study-next');
const keysClose = document.querySelector('#keys-close');
const keysAddForm = document.querySelector('#keys-add-form');
const keysProvider = document.querySelector('#keys-provider');
const keysLabel = document.querySelector('#keys-label');
const keysSecret = document.querySelector('#keys-secret');
const keysImportText = document.querySelector('#keys-import-text');
const keysImport = document.querySelector('#keys-import');
const keysFile = document.querySelector('#keys-file');
const settingsForm = document.querySelector('#settings-form');
const settingsProvider = document.querySelector('#settings-provider');
const settingsModel = document.querySelector('#settings-model');
const settingsProviders = document.querySelector('#settings-providers');
const settingsIntegrations = document.querySelector('#settings-integrations');
const settingsSessionBudget = document.querySelector('#settings-session-budget');
const settingsDailyBudget = document.querySelector('#settings-daily-budget');
const settingsSessionCost = document.querySelector('#settings-session-cost');
const settingsDailyCost = document.querySelector('#settings-daily-cost');
const costEl = document.querySelector('#sys-cost');
const settingsCostNote = document.querySelector('#settings-cost-note');
const settingsAttempts = document.querySelector('#settings-attempts');
const settingsBackoff = document.querySelector('#settings-backoff');
const settingsOnlineFallback = document.querySelector('#settings-online-fallback');
const settingsResolved = document.querySelector('#settings-resolved');
const settingsUsage = document.querySelector('#settings-usage');
const settingsStatus = document.querySelector('#settings-status');
const settingsReset = document.querySelector('#settings-reset');
let settingsAck = '';
const confirmScrim = document.querySelector('#confirm-scrim');
const confirmTitle = document.querySelector('#confirm-title');
const confirmSummary = document.querySelector('#confirm-summary');
const confirmDetails = document.querySelector('#confirm-details');
const confirmTtl = document.querySelector('#confirm-ttl');
const confirmOk = document.querySelector('#confirm-ok');
const confirmCancel = document.querySelector('#confirm-cancel');
let pendingConfirmation = null;
let confirmTimer = 0;

window.__orbErrors = [];
window.addEventListener('error', (event) => {
  window.__orbErrors.push(String(event.message || event.error || 'error'));
});

const STATE_LABELS = {
  idle: 'STANDBY',
  listening: 'LISTENING',
  thinking: 'PROCESSING',
  speaking: 'SPEAKING',
  alert: 'ALERT',
};

const PHASE = {
  idle: 'idle',
  listening: 'listening',
  thinking: 'thinking',
  speaking: 'speaking',
  alert: 'idle',
};

let mode = 'idle';
let rendererSocket;
let speechLevel = 0;
let speechLevelLiveUntil = 0;
let speechStartedAt = 0;
let wakeAt = -Infinity;
let doneAt = -Infinity;
let errorAt = -Infinity;
let feedEmpty = true;

function tickClock() {
  const now = new Date();
  clockEl.textContent = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  dateEl.textContent = now.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
}
tickClock();
setInterval(tickClock, 1000);

function setLink(online) {
  hud.dataset.link = online ? 'online' : 'offline';
  linkEl.textContent = online ? 'ONLINE' : 'OFFLINE';
  subEl.textContent = online ? 'Neural interface · online' : 'Neural interface · offline';
  offlineEl.hidden = online;
}

function setError(message) {
  errorEl.textContent = message;
}

const SOURCE_KINDS = new Set(['local_file', 'knowledge', 'web', 'provider', 'cache', 'memory']);

function sanitizeSourceText(value) {
  return String(value ?? '')
    .replace(/<[^>]*>/g, '')
    .replace(/[\u0000-\u001f\u007f]/g, '')
    .replace(/[<>]/g, '')
    .replace(/(javascript|data|vbscript)\s*:/gi, '')
    .trim()
    .slice(0, 80);
}

function appendSourceBadges(line, sources) {
  if (!Array.isArray(sources) || !sources.length) return;
  const row = document.createElement('span');
  row.className = 'jv-badges';
  sources.forEach((raw) => {
    if (!raw || typeof raw !== 'object') return;
    const kind = sanitizeSourceText(raw.kind).toLowerCase();
    if (!SOURCE_KINDS.has(kind)) return;
    const badge = document.createElement('span');
    badge.className = `jv-badge jv-badge-${kind}`;
    badge.textContent = sanitizeSourceText(raw.label) || kind.toUpperCase();
    const title = sanitizeSourceText(raw.title);
    if (title) badge.title = title;
    row.append(badge);
  });
  if (row.childNodes.length) line.append(row);
}

function appendTranscript(speaker, text, sources) {
  const clean = String(text ?? '').trim();
  if (!clean || !transcriptEl) return;
  const line = document.createElement('p');
  line.className = `jv-line ${speaker === 'ORION' ? 'jv-orion' : 'jv-user'}`;
  const who = document.createElement('b');
  who.textContent = speaker === 'ORION' ? 'ORION' : speaker === 'YOU' ? 'You' : speaker;
  line.append(who, document.createTextNode(clean));
  if (speaker === 'ORION') appendSourceBadges(line, sources);
  transcriptEl.append(line);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

function pushFeed(tool, result) {
  if (feedEmpty) {
    nowFeed.replaceChildren();
    feedEmpty = false;
  }
  const item = document.createElement('li');
  const title = document.createElement('b');
  title.textContent = tool;
  const when = document.createElement('time');
  when.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const detail = document.createElement('span');
  detail.textContent = result;
  item.append(title, when, detail);
  nowFeed.prepend(item);
  while (nowFeed.children.length > 8) nowFeed.lastElementChild.remove();
}

function applySystem(event) {
  if (event.brain && brainEl) brainEl.textContent = event.brain;
  if (event.ears && earsEl) earsEl.textContent = event.ears;
  if (event.voice && voiceEl) voiceEl.textContent = event.voice;
  if (costEl && event.cost_label) costEl.textContent = event.cost_label;
}

function sendBridge(payload) {
  if (rendererSocket?.readyState !== WebSocket.OPEN) {
    setError('ORION is reconnecting. Try again in a moment.');
    return false;
  }
  rendererSocket.send(JSON.stringify({ source: 'renderer', ...payload }));
  return true;
}

function renderKeys(keys) {
  if (!keysList) return;
  keysList.replaceChildren();
  if (!keys || !keys.length) {
    const empty = document.createElement('li');
    empty.className = 'jv-hint';
    empty.textContent = 'No stored keys. Add one or import a .env file.';
    keysList.append(empty);
    return;
  }
  for (const key of keys) {
    const item = document.createElement('li');
    const title = document.createElement('b');
    title.textContent = `${key.provider} · ${key.label}`;
    const ops = document.createElement('div');
    ops.className = 'jv-key-ops';
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.textContent = key.enabled ? 'On' : 'Off';
    toggle.addEventListener('click', () => {
      sendBridge({ type: 'keys-toggle', id: key.id, enabled: !key.enabled });
    });
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.textContent = 'Delete';
    remove.addEventListener('click', () => {
      sendBridge({ type: 'keys-delete', id: key.id });
    });
    ops.append(toggle, remove);
    const mask = document.createElement('code');
    mask.textContent = String(key.mask || '••••');
    item.append(title, ops, mask);
    keysList.append(item);
  }
}

function applyKeys(event) {
  renderKeys(event.keys || []);
  if (typeof event.imported === 'number') {
    setError(event.imported ? `Imported ${event.imported} key(s).` : 'No new keys in that import.');
  }
}

function setSettingsNote(text) {
  if (settingsStatus) settingsStatus.textContent = text;
}

function renderProviderToggles(providers) {
  if (!settingsProviders) return;
  settingsProviders.replaceChildren();
  for (const provider of providers || []) {
    const item = document.createElement('li');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.checked = Boolean(provider.enabled);
    box.dataset.provider = provider.id;
    const name = document.createElement('span');
    name.textContent = provider.label || provider.id;
    const chip = document.createElement('span');
    chip.className = `jv-status-chip ${provider.status || ''}`;
    chip.textContent = String(provider.status || 'unknown').replace('-', ' ');
    item.append(box, name, chip);
    settingsProviders.append(item);
  }
}

function renderIntegrations(connectors) {
  if (!settingsIntegrations) return;
  settingsIntegrations.replaceChildren();
  for (const item of connectors || []) {
    const row = document.createElement('li');
    row.dataset.integration = item.id;
    const head = document.createElement('div');
    head.className = 'jv-integration-head';
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.checked = Boolean(item.enabled);
    box.dataset.enabled = '1';
    const name = document.createElement('span');
    name.textContent = item.label || item.id;
    const chip = document.createElement('span');
    chip.className = `jv-status-chip ${item.status || ''}`;
    chip.textContent = String(item.status || 'disabled').replace(/-/g, ' ');
    head.append(box, name, chip);
    row.append(head);
    ['permission', 'privacy', 'disclosure', 'reason'].forEach((field) => {
      if (!item[field]) return;
      const line = document.createElement('p');
      line.textContent = item[field];
      row.append(line);
    });
    const ops = document.createElement('div');
    ops.className = 'jv-integration-ops';
    const account = document.createElement('input');
    account.type = 'text';
    account.dataset.account = '1';
    account.placeholder = 'Account label';
    account.value = item.account_label || '';
    ops.append(account);
    if (item.has_credential) {
      const mask = document.createElement('code');
      mask.textContent = item.mask || '••••';
      const clear = document.createElement('button');
      clear.type = 'button';
      clear.textContent = 'Clear secret';
      clear.addEventListener('click', () => {
        sendBridge({ type: 'integrations-secret-clear', id: item.id });
      });
      ops.append(mask, clear);
    } else {
      const secret = document.createElement('input');
      secret.type = 'password';
      secret.autocomplete = 'off';
      secret.placeholder = 'Credential (stored in OS vault)';
      const save = document.createElement('button');
      save.type = 'button';
      save.textContent = 'Store secret';
      save.addEventListener('click', () => {
        sendBridge({ type: 'integrations-secret', id: item.id, secret: secret.value });
        secret.value = '';
      });
      ops.append(secret, save);
    }
    row.append(ops);
    settingsIntegrations.append(row);
  }
}

function applySettings(event) {
  if (settingsProvider && event.active_provider) {
    settingsProvider.value = event.active_provider;
  }
  if (settingsModel) settingsModel.value = event.active_model || '';
  if (settingsSessionBudget) settingsSessionBudget.value = String(event.session_token_budget ?? 0);
  if (settingsDailyBudget) settingsDailyBudget.value = String(event.daily_token_budget ?? 0);
  if (settingsSessionCost) settingsSessionCost.value = String(event.session_cost_budget_usd ?? 0);
  if (settingsDailyCost) settingsDailyCost.value = String(event.daily_cost_budget_usd ?? 0);
  if (settingsAttempts) settingsAttempts.value = String(event.provider_max_attempts ?? 2);
  if (settingsBackoff) settingsBackoff.value = String(event.provider_retry_backoff ?? 0.25);
  if (settingsOnlineFallback) settingsOnlineFallback.checked = Boolean(event.online_fallback);
  const radios = settingsForm ? settingsForm.querySelectorAll('input[name="privacy_mode"]') : [];
  radios.forEach((radio) => {
    radio.checked = radio.value === event.privacy_mode;
  });
  renderProviderToggles(event.providers);
  renderIntegrations(event.integrations);
  if (settingsResolved && event.resolved) {
    const provider = event.resolved.provider || 'none';
    const model = event.resolved.model || 'none';
    settingsResolved.textContent = `Resolved: ${provider} / ${model}`;
  }
  if (settingsUsage && event.usage) {
    const usage = event.usage;
    const sessionLimit = usage.session_limit || 'unlimited';
    const dailyLimit = usage.daily_limit || 'unlimited';
    const rows = [
      ['Tokens', String(usage.total_tokens ?? 0)],
      ['Calls', String(usage.llm_calls ?? 0)],
      ['Cache', String(usage.cache_hits ?? 0)],
      ['Session', `${usage.session_tokens ?? 0}/${sessionLimit}`],
      ['Daily', `${usage.daily_tokens ?? 0}/${dailyLimit}`],
      ['Session cost', usage.session_cost_display || 'USD 0.00 est.'],
      ['Daily cost', usage.daily_cost_display || 'USD 0.00 est.'],
      ['Total cost', usage.total_cost_display || 'USD 0.00 est.'],
    ];
    (usage.by_provider || []).forEach((item) => {
      rows.push([item.provider || 'provider', item.display || 'USD n/a est.']);
    });
    settingsUsage.replaceChildren();
    rows.forEach(([label, value]) => {
      const dt = document.createElement('dt');
      dt.textContent = label;
      const dd = document.createElement('dd');
      dd.textContent = value;
      settingsUsage.append(dt, dd);
    });
    if (settingsCostNote) {
      settingsCostNote.textContent = usage.disclaimer || 'Estimated from list prices. Not a billing confirmation.';
    }
  }
  if (event.error) {
    setSettingsNote(event.error);
    setError(event.error);
    settingsAck = '';
  } else if (settingsAck) {
    setSettingsNote(settingsAck);
    settingsAck = '';
  } else {
    setSettingsNote('Provider, privacy, budgets, and masked API keys. Secrets stay out of this panel.');
  }
}

function hideConfirmation() {
  pendingConfirmation = null;
  if (confirmOk) confirmOk.disabled = false;
  if (confirmCancel) confirmCancel.disabled = false;
  if (confirmTimer) {
    window.clearInterval(confirmTimer);
    confirmTimer = 0;
  }
  if (confirmScrim) confirmScrim.hidden = true;
}

function applyConfirmation(event) {
  if (
    !event ||
    event.status === 'cleared' ||
    !event.id ||
    !event.action
  ) {
    hideConfirmation();
    return;
  }
  const blocked = ['pin', 'password', 'secret', 'token', 'api_key', 'credential', 'key'];
  pendingConfirmation = { id: event.id, expiresIn: Number(event.expires_in) || 45 };
  if (confirmTitle) confirmTitle.textContent = event.label || 'Confirm action';
  if (confirmSummary) confirmSummary.textContent = event.summary || 'A sensitive action is waiting.';
  if (confirmDetails) {
    confirmDetails.replaceChildren();
    const details = event.details && typeof event.details === 'object' ? event.details : {};
    Object.entries(details).forEach(([key, value]) => {
      if (blocked.includes(String(key).toLowerCase())) return;
      const dt = document.createElement('dt');
      dt.textContent = key;
      const dd = document.createElement('dd');
      dd.textContent = String(value);
      confirmDetails.append(dt, dd);
    });
  }
  if (confirmTtl) confirmTtl.textContent = String(pendingConfirmation.expiresIn);
  if (confirmScrim) {
    confirmScrim.hidden = false;
    confirmOk?.focus();
  }
  if (confirmTimer) window.clearInterval(confirmTimer);
  confirmTimer = window.setInterval(() => {
    if (!pendingConfirmation) return;
    pendingConfirmation.expiresIn = Math.max(0, pendingConfirmation.expiresIn - 1);
    if (confirmTtl) confirmTtl.textContent = String(pendingConfirmation.expiresIn);
    if (pendingConfirmation.expiresIn <= 0) {
      hideConfirmation();
    }
  }, 1000);
}

function collectSettingsPayload() {
  const providers = {};
  settingsProviders?.querySelectorAll('input[type="checkbox"]').forEach((box) => {
    providers[box.dataset.provider] = box.checked;
  });
  const integrations = [];
  settingsIntegrations?.querySelectorAll('[data-integration]').forEach((row) => {
    integrations.push({
      id: row.dataset.integration,
      enabled: Boolean(row.querySelector('input[data-enabled]')?.checked),
      account_label: row.querySelector('input[data-account]')?.value || '',
    });
  });
  const privacy = settingsForm?.querySelector('input[name="privacy_mode"]:checked');
  return {
    type: 'settings-save',
    active_provider: settingsProvider?.value || 'auto',
    active_model: settingsModel?.value || '',
    privacy_mode: privacy?.value || 'balanced',
    session_token_budget: Number(settingsSessionBudget?.value || 0),
    daily_token_budget: Number(settingsDailyBudget?.value || 0),
    session_cost_budget_usd: Number(settingsSessionCost?.value || 0),
    daily_cost_budget_usd: Number(settingsDailyCost?.value || 0),
    provider_max_attempts: Number(settingsAttempts?.value || 2),
    provider_retry_backoff: Number(settingsBackoff?.value || 0),
    online_fallback: Boolean(settingsOnlineFallback?.checked),
    providers,
    integrations,
  };
}

function setState(next) {
  if (!['idle', 'listening', 'thinking', 'speaking', 'alert'].includes(next)) return;
  const prev = mode;
  mode = next;
  listenButton.setAttribute('aria-pressed', String(next === 'listening'));
  listenButton.classList.toggle('on', next === 'listening');
  hud.classList.remove('jv-idle', 'jv-listening', 'jv-thinking', 'jv-speaking');
  hud.classList.add(`jv-${PHASE[next] || 'idle'}`);
  const label = STATE_LABELS[next] || 'STANDBY';
  statusEl.textContent = label;
  nowStatusEl.textContent = label.charAt(0) + label.slice(1).toLowerCase();
  nowPulse.className = `jv-pulse jv-pulse-${PHASE[next] || 'idle'}`;
  if (next === 'listening' && prev !== 'listening') wakeAt = performance.now();
  if (next === 'alert') errorAt = performance.now();
}

window.addEventListener('message', (event) => {
  const data = event.data;
  if (!data || data.source !== 'luna' || typeof data.type !== 'string') return;
  if (data.type === 'state') {
    setState(data.state);
    if (data.state === 'speaking') speechStartedAt = performance.now();
  }
  if (data.type === 'response') {
    appendTranscript('ORION', data.text, data.sources);
    if (String(data.text ?? '').trim()) {
      doneAt = performance.now();
      pushFeed('reply', data.text);
    }
  }
  if (data.type === 'system') applySystem(data);
  if (data.type === 'keys') applyKeys(data);
  if (data.type === 'settings') applySettings(data);
  if (data.type === 'confirmation') applyConfirmation(data);
  if (data.type === 'study') applyStudy(data);
  if (data.type === 'speech-level') {
    speechLevel = Math.min(1, Math.max(0, Number(data.level) || 0));
    speechLevelLiveUntil = performance.now() + 220;
  }
  if (data.type === 'transcript') {
    commandInput.value = String(data.text ?? '');
    commandInput.focus();
    pushFeed('heard', data.text);
  }
  if (data.type === 'error') {
    setError(String(data.text ?? 'Voice input failed.'));
    errorAt = performance.now();
    if (mode === 'listening') setState('idle');
  }
});

function connectAssistantBridge() {
  rendererSocket = new WebSocket('ws://127.0.0.1:8765');
  rendererSocket.addEventListener('open', () => {
    setLink(true);
    hideConfirmation();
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
        appendTranscript('ORION', event.text, event.sources);
        if (String(event.text ?? '').trim()) {
          doneAt = performance.now();
          pushFeed('reply', event.text);
        }
      }
      if (event.type === 'system') applySystem(event);
      if (event.type === 'keys') applyKeys(event);
      if (event.type === 'settings') applySettings(event);
      if (event.type === 'confirmation') applyConfirmation(event);
      if (event.type === 'study') applyStudy(event);
      if (event.type === 'speech-level') {
        speechLevel = Math.min(1, Math.max(0, Number(event.level) || 0));
        speechLevelLiveUntil = performance.now() + 220;
      }
      if (event.type === 'transcript') {
        commandInput.value = String(event.text ?? '');
        commandInput.focus();
        pushFeed('heard', event.text);
      }
      if (event.type === 'error') {
        setError(String(event.text ?? 'Voice input failed.'));
        errorAt = performance.now();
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
hideConfirmation();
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
  pushFeed('query', payload);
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
function applyStudy(event) {
  if (studyTopics) {
    studyTopics.replaceChildren();
    (event.topics || []).forEach((item) => {
      const row = document.createElement('li');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = item.title || 'topic';
      btn.addEventListener('click', () => sendBridge({ type: 'study-resume', id: item.id }));
      row.append(btn);
      studyTopics.append(row);
    });
    if (!(event.topics || []).length) {
      const empty = document.createElement('li');
      empty.className = 'jv-hint';
      empty.textContent = 'No saved topics yet.';
      studyTopics.append(empty);
    }
  }
  if (studyActive) {
    if (event.active) {
      studyActive.textContent = `${event.active.title}: ${event.active.explanation || ''}`;
    } else {
      studyActive.textContent = 'No topic yet. Start one above or say “study python”.';
    }
  }
  if (studyFollowups) {
    studyFollowups.replaceChildren();
    (event.active?.followups || []).forEach((question) => {
      const row = document.createElement('li');
      row.textContent = question;
      studyFollowups.append(row);
    });
  }
  if (studyProgress && event.progress) {
    studyProgress.textContent = `Quiz ${event.progress.quiz_done || 0}/${event.progress.quiz_total || 0} · Cards ${event.progress.cards_done || 0}/${event.progress.cards_total || 0}`;
  }
  if (studyCurrent) {
    const current = event.current;
    if (current?.kind === 'quiz') {
      const options = (current.options || []).join(' / ');
      studyCurrent.textContent = options ? `${current.prompt} (${options})` : current.prompt;
    } else if (current?.kind === 'cards') {
      studyCurrent.textContent = current.front || '';
    } else {
      studyCurrent.textContent = 'Say quiz me or flashcards, or use the buttons.';
    }
  }
  if (studyStatus) {
    studyStatus.textContent = event.needs_provider
      ? event.provider_message || 'No live model. Local outlines still work.'
      : 'Topics, quizzes, and flashcards stay on this PC.';
  }
}

keysOpen?.addEventListener('click', () => {
  keysScrim.hidden = false;
  sendBridge({ type: 'keys-list' });
  sendBridge({ type: 'settings-get' });
});
studyOpen?.addEventListener('click', () => {
  if (studyScrim) studyScrim.hidden = false;
  sendBridge({ type: 'study-get' });
});
studyClose?.addEventListener('click', () => {
  if (studyScrim) studyScrim.hidden = true;
});
studyScrim?.addEventListener('click', (event) => {
  if (event.target === studyScrim) studyScrim.hidden = true;
});
studyStartForm?.addEventListener('submit', (event) => {
  event.preventDefault();
  sendBridge({ type: 'study-start', topic: studyTopic?.value || '' });
});
studyQuizBtn?.addEventListener('click', () => sendBridge({ type: 'study-quiz', topic: studyTopic?.value || '' }));
studyCardsBtn?.addEventListener('click', () => sendBridge({ type: 'study-cards', topic: studyTopic?.value || '' }));
studyAnswerForm?.addEventListener('submit', (event) => {
  event.preventDefault();
  sendBridge({ type: 'study-answer', text: studyAnswer?.value || '' });
  if (studyAnswer) studyAnswer.value = '';
});
studyFlip?.addEventListener('click', () => sendBridge({ type: 'study-flip' }));
studyNext?.addEventListener('click', () => sendBridge({ type: 'study-next' }));
settingsForm?.addEventListener('submit', (event) => {
  event.preventDefault();
  settingsAck = 'Saved. Runtime routing, privacy, budgets, and retry now use these values.';
  setSettingsNote('Saving…');
  sendBridge(collectSettingsPayload());
});
settingsReset?.addEventListener('click', () => {
  settingsAck = 'Restored environment defaults. Stored API keys were kept.';
  setSettingsNote('Restoring defaults…');
  sendBridge({ type: 'settings-reset' });
});
confirmOk?.addEventListener('click', () => {
  if (!pendingConfirmation) return;
  const confirmationId = pendingConfirmation.id;
  confirmOk.disabled = true;
  confirmCancel.disabled = true;
  if (!sendBridge({ type: 'confirmation-confirm', id: confirmationId })) {
    confirmOk.disabled = false;
    confirmCancel.disabled = false;
    return;
  }
  hideConfirmation();
});
confirmCancel?.addEventListener('click', () => {
  if (!pendingConfirmation) return;
  const confirmationId = pendingConfirmation.id;
  confirmOk.disabled = true;
  confirmCancel.disabled = true;
  if (!sendBridge({ type: 'confirmation-cancel', id: confirmationId })) {
    confirmOk.disabled = false;
    confirmCancel.disabled = false;
    return;
  }
  hideConfirmation();
});
keysClose?.addEventListener('click', () => {
  keysScrim.hidden = true;
});
keysScrim?.addEventListener('click', (event) => {
  if (event.target === keysScrim) keysScrim.hidden = true;
});
keysAddForm?.addEventListener('submit', (event) => {
  event.preventDefault();
  const secret = keysSecret.value;
  keysSecret.value = '';
  sendBridge({
    type: 'keys-add',
    provider: keysProvider.value,
    label: keysLabel.value,
    secret,
  });
});
keysImport?.addEventListener('click', () => {
  const text = keysImportText.value;
  keysImportText.value = '';
  sendBridge({ type: 'keys-import', text });
});
keysFile?.addEventListener('change', async () => {
  const file = keysFile.files && keysFile.files[0];
  keysFile.value = '';
  if (!file) return;
  sendBridge({ type: 'keys-import', text: await file.text() });
});
window.addEventListener('keydown', (event) => {
  if (confirmScrim && !confirmScrim.hidden) {
    if (event.code === 'Escape') {
      event.preventDefault();
      confirmCancel?.click();
    }
    if (event.code === 'Enter' && event.target !== confirmCancel) {
      event.preventDefault();
      confirmOk?.click();
    }
    return;
  }
  if (event.code === 'Escape' && studyScrim && !studyScrim.hidden) {
    studyScrim.hidden = true;
    return;
  }
  if (event.code === 'Escape' && keysScrim && !keysScrim.hidden) {
    keysScrim.hidden = true;
    return;
  }
  if (event.code !== 'Space' || event.repeat) return;
  if (event.ctrlKey) {
    event.preventDefault();
    startListen();
    return;
  }
  const tag = (event.target && event.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || event.target === commandInput) return;
  if (keysScrim && !keysScrim.hidden) return;
  if (studyScrim && !studyScrim.hidden) return;
  event.preventDefault();
  startListen();
});
window.lunaInterface = Object.freeze({ setState });
window.orionInterface = window.lunaInterface;

const orb = NeuralOrb.create(canvas);
const fallbackCtx = orb ? null : canvas.getContext('2d');
const mesh = orb ? null : makeMesh();
const orbParams = new OrbParams();
let last = performance.now();
const started = last;
let orbState = 'idle';
let orbSince = started;

function sizeCanvas() {
  const size = canvas.clientWidth;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const px = Math.max(8, Math.round(size * dpr));
  if (canvas.width !== px) canvas.width = canvas.height = px;
}

function frame(now) {
  requestAnimationFrame(frame);
  const dt = Math.min((now - last) / 1000, 0.1);
  last = now;
  if (mode === 'speaking' && now > speechLevelLiveUntil && speechLevel < 0.04) {
    speechLevel = 0.16 + Math.abs(Math.sin((now - speechStartedAt) / 115)) * 0.62
      + Math.abs(Math.sin((now - speechStartedAt) / 71)) * 0.18;
  } else if (mode !== 'speaking' && mode !== 'listening') {
    speechLevel *= 0.82;
  }
  sizeCanvas();
  const phase = PHASE[mode] || 'idle';
  const state = resolveOrbState({
    phase,
    effort: 'normal',
    tools: 0,
    wakeAt,
    doneAt,
    errorAt,
    now,
  });
  if (state !== orbState) {
    orbState = state;
    orbSince = now;
  }
  const params = orbParams.step(state, dt);
  const t = (now - started) / 1000;
  const amp = mode === 'speaking' ? speechLevel : 0;
  const listen = mode === 'listening' ? Math.max(0.2, speechLevel) : 0;
  if (orb && !orb.contextLost) {
    orb.render({
      t,
      dt,
      params,
      stateAge: (now - orbSince) / 1000,
      amp,
      listen,
      sinceWake: wakeAt > 0 ? (now - wakeAt) / 1000 : Infinity,
      sinceDone: doneAt > 0 ? (now - doneAt) / 1000 : Infinity,
      accent: ACCENT,
    });
    return;
  }
  if (fallbackCtx && mesh) {
    const S = canvas.width;
    fallbackCtx.clearRect(0, 0, S, S);
    const level = Math.max(amp, listen * 0.6, mode === 'thinking' ? 0.35 : 0.12);
    drawSphere(fallbackCtx, mesh, S / 2, S * 0.28, now, level, ACCENT);
  }
}
requestAnimationFrame(frame);
