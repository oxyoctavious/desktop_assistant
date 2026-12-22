import * as THREE from 'three';

const WORDS = [
  ['LUNA', 1.8], ['VOICE', 1.45], ['SEARCH', 1.4], ['TASKS', 1.35], ['MEMORY', 1.4],
  ['PLAN', 1.35], ['ANALYZE', 1.35], ['NOTES', 1.25], ['CHAT', 1.3], ['LEARN', 1.25],
  ['OFFICE', 1.2], ['TOOLS', 1.25], ['LOCAL', 1.2], ['SAFETY', 1.25], ['CONTEXT', 1.3],
  ['REASON', 1.2], ['THINK', 1.2], ['LISTEN', 1.25], ['AUTOMATE', 1.15], ['BRIEFING', 1.15],
  ['TIMER', 1.1], ['TELEMETRY', 1.1], ['CLIPBOARD', 1.2], ['KNOWLEDGE', 1.15], ['DIALOGUE', 1.15],
  ['PERMISSION', 1.05], ['PRIVACY', 1.15], ['ORCHESTRATE', 1.1], ['ASSIST', 1.15], ['RESPOND', 1.1],
  ['RETRIEVE', 1.05], ['PROTECT', 1.1], ['FOCUS', 1.1], ['INTENT', 1.1], ['ANSWER', 1.15],
  ['REMEMBER', 1.2], ['BUILD', 1.05], ['SYNTHESIZE', 1.05], ['ATTENTION', 1], ['PRESENCE', 1],
];

const CALLOUTS = [
  { id: 'VOICE', keywords: ['VOICE', 'LISTEN', 'MIC', 'SPEAK'], pos: [2.28, 0.22, 0] },
  { id: 'SEARCH', keywords: ['SEARCH', 'WEB', 'LOOKUP', 'FIND'], pos: [-2.32, 0.2, 0] },
  { id: 'TASKS', keywords: ['TASK', 'TODO', 'REMIND'], pos: [-2.02, 0.68, 0] },
  { id: 'MEMORY', keywords: ['MEMORY', 'REMEMBER', 'FORGET', 'CONTEXT'], pos: [2.02, -0.38, 0] },
  { id: 'PLAN', keywords: ['PLAN', 'BRIEFING', 'DAILY', 'GENERATE', 'TIMER'], pos: [2.08, 0.62, 0] },
  { id: 'ANALYZE', keywords: ['ANALYZE', 'SUMMARIZE', 'CLIPBOARD', 'OFFICE'], pos: [-2.08, -0.4, 0] },
];
const CALLOUT_IDS = new Set(CALLOUTS.map((item) => item.id));

const NODE_COUNT = 220;
const PARTICLE_COUNT = 520;
const RADIUS = 1.68;
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));
const STATE_COLORS = {
  idle: 0x5cefff,
  listening: 0x5dffc4,
  thinking: 0xd7a6ff,
  speaking: 0x7af0ff,
  alert: 0xffa45a,
};

function pointOnSphere(index, count, radius = RADIUS) {
  const y = 1 - (index / (count - 1)) * 2;
  const horizontal = Math.sqrt(1 - y * y);
  const angle = GOLDEN_ANGLE * index;
  return new THREE.Vector3(
    Math.cos(angle) * horizontal * radius,
    y * radius,
    Math.sin(angle) * horizontal * radius,
  );
}

function makeLabelSprite([text, weight], index, position) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.min(620, Math.max(200, text.length * 42 + 64));
  canvas.height = 160;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Canvas text rendering is unavailable.');

  context.font = `${weight > 1.3 ? 700 : 500} 54px "Segoe UI", sans-serif`;
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.shadowColor = weight > 1.35 ? '#7af0ff' : '#3ee6c4';
  context.shadowBlur = weight > 1.3 ? 18 : 10;
  context.fillStyle = weight > 1.3 ? '#e7fdff' : '#9ec9d4';
  context.fillText(text, canvas.width / 2, canvas.height / 2, canvas.width - 24);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const material = new THREE.SpriteMaterial({
    map: texture,
    transparent: true,
    depthWrite: false,
    opacity: weight > 1.3 ? 0.92 : 0.72,
  });
  const sprite = new THREE.Sprite(material);
  sprite.position.copy(position.clone().normalize().multiplyScalar(RADIUS * 1.08));
  const height = weight > 1.5 ? 0.3 : weight > 1.2 ? 0.24 : 0.19;
  const aspect = canvas.width / canvas.height;
  sprite.scale.set(height * aspect, height, 1);
  sprite.renderOrder = 2;
  return { sprite, baseOpacity: material.opacity, phase: index * 0.71, weight, text, height, aspect };
}

function makeCalloutSprite(text) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 128;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Canvas callout rendering is unavailable.');
  context.strokeStyle = 'rgba(92, 239, 255, 0.7)';
  context.fillStyle = 'rgba(4, 18, 24, 0.55)';
  context.lineWidth = 3;
  context.beginPath();
  if (typeof context.roundRect === 'function') context.roundRect(18, 28, 476, 72, 18);
  else context.rect(18, 28, 476, 72);
  context.fill();
  context.stroke();
  context.font = '700 42px "Segoe UI", sans-serif';
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillStyle = '#e7fdff';
  context.shadowColor = '#5cefff';
  context.shadowBlur = 16;
  context.fillText(text, 256, 64);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
    map: texture,
    transparent: true,
    depthWrite: false,
    opacity: 0.92,
  }));
  sprite.scale.set(0.78, 0.195, 1);
  sprite.renderOrder = 4;
  return sprite;
}

function makeGlowTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Canvas glow rendering is unavailable.');
  const gradient = context.createRadialGradient(128, 128, 6, 128, 128, 128);
  gradient.addColorStop(0, 'rgba(186, 255, 255, 0.55)');
  gradient.addColorStop(0.22, 'rgba(64, 214, 232, 0.22)');
  gradient.addColorStop(0.55, 'rgba(20, 90, 110, 0.1)');
  gradient.addColorStop(1, 'rgba(8, 20, 24, 0)');
  context.fillStyle = gradient;
  context.fillRect(0, 0, 256, 256);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function makeTickRing(group, radius, tickCount, length, tilt, phase) {
  const ring = new THREE.Group();
  ring.rotation.set(tilt, phase, phase * 0.35);
  const ringMaterial = new THREE.MeshBasicMaterial({
    color: STATE_COLORS.idle,
    transparent: true,
    opacity: 0.22,
    depthWrite: false,
  });
  ring.add(new THREE.Mesh(new THREE.TorusGeometry(radius, 0.0035, 6, 200), ringMaterial));
  const tickGeometry = new THREE.BoxGeometry(0.007, length, 0.007);
  const tickMaterial = new THREE.MeshBasicMaterial({
    color: STATE_COLORS.idle,
    transparent: true,
    opacity: 0.38,
    depthWrite: false,
  });
  const ticks = new THREE.InstancedMesh(tickGeometry, tickMaterial, tickCount);
  const dummy = new THREE.Object3D();
  for (let index = 0; index < tickCount; index += 1) {
    const angle = (index / tickCount) * Math.PI * 2;
    dummy.position.set(Math.cos(angle) * radius, Math.sin(angle) * radius, 0);
    dummy.lookAt(0, 0, 0);
    dummy.rotateX(Math.PI / 2);
    dummy.updateMatrix();
    ticks.setMatrixAt(index, dummy.matrix);
  }
  ring.add(ticks);
  const marker = new THREE.Mesh(
    new THREE.SphereGeometry(0.02, 10, 8),
    new THREE.MeshBasicMaterial({ color: STATE_COLORS.idle }),
  );
  ring.add(marker);
  group.add(ring);
  return { ring, marker, ringMaterial, tickMaterial, radius, phase };
}

export function createSphereWordCloud(camera) {
  const root = new THREE.Group();
  const field = new THREE.Group();
  root.position.y = -0.06;
  root.add(field);

  const glowTexture = makeGlowTexture();
  const aura = new THREE.Sprite(new THREE.SpriteMaterial({
    map: glowTexture,
    color: STATE_COLORS.idle,
    transparent: true,
    opacity: 0.86,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  }));
  aura.position.z = -1.85;
  aura.scale.set(6.1, 6.1, 1);
  aura.renderOrder = -2;
  field.add(aura);

  const nucleus = new THREE.Mesh(
    new THREE.SphereGeometry(RADIUS * 0.07, 24, 18),
    new THREE.MeshBasicMaterial({
      color: 0xb8fffb,
      transparent: true,
      opacity: 0.7,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    }),
  );
  field.add(nucleus);
  const nucleusHalo = new THREE.Sprite(new THREE.SpriteMaterial({
    map: glowTexture,
    color: 0x9af7ff,
    transparent: true,
    opacity: 0.82,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  }));
  nucleusHalo.scale.set(0.62, 0.62, 1);
  nucleusHalo.renderOrder = 3;
  field.add(nucleusHalo);

  const geodesic = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.IcosahedronGeometry(RADIUS, 2)),
    new THREE.LineBasicMaterial({
      color: 0x5cefff,
      transparent: true,
      opacity: 0.32,
      depthWrite: false,
    }),
  );
  field.add(geodesic);

  const innerShell = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.IcosahedronGeometry(RADIUS * 0.52, 1)),
    new THREE.LineBasicMaterial({
      color: 0x3ee6c4,
      transparent: true,
      opacity: 0.18,
      depthWrite: false,
    }),
  );
  field.add(innerShell);

  const tickRings = [
    makeTickRing(field, RADIUS + 0.22, 72, 0.046, 1.12, -0.2),
    makeTickRing(field, RADIUS + 0.46, 96, 0.034, 0.48, 0.9),
    makeTickRing(field, RADIUS + 0.68, 48, 0.058, 1.48, 0.35),
  ];

  const responseRingMaterial = new THREE.MeshBasicMaterial({
    color: STATE_COLORS.idle,
    transparent: true,
    opacity: 0,
    depthWrite: false,
  });
  const responseRing = new THREE.Mesh(
    new THREE.TorusGeometry(RADIUS * 0.92, 0.01, 7, 180),
    responseRingMaterial,
  );
  responseRing.rotation.set(1.02, 0.2, -0.28);
  responseRing.renderOrder = 1;
  field.add(responseRing);

  const cursorRingMaterial = new THREE.MeshBasicMaterial({
    color: STATE_COLORS.idle,
    transparent: true,
    opacity: 0,
    depthWrite: false,
  });
  const cursorRing = new THREE.Mesh(
    new THREE.TorusGeometry(0.19, 0.006, 6, 48),
    cursorRingMaterial,
  );
  cursorRing.renderOrder = 2;
  field.add(cursorRing);

  const points = Array.from({ length: NODE_COUNT }, (_, index) => pointOnSphere(index, NODE_COUNT));
  const edgePositions = [];
  const edgeKeys = new Set();
  function addEdge(first, second) {
    const low = Math.min(first, second);
    const high = Math.max(first, second);
    const key = `${low}:${high}`;
    if (low === high || edgeKeys.has(key)) return;
    edgeKeys.add(key);
    edgePositions.push(...points[low].toArray(), ...points[high].toArray());
  }

  for (let index = 0; index < points.length; index += 1) {
    let nearest = [];
    for (let other = 0; other < points.length; other += 1) {
      if (other === index) continue;
      nearest.push({ other, distance: points[index].distanceToSquared(points[other]) });
    }
    nearest.sort((a, b) => a.distance - b.distance);
    for (const { other } of nearest.slice(0, 3)) addEdge(index, other);
    if (index % 2 === 0) {
      addEdge(index, (index + Math.floor(NODE_COUNT / 2) + (index % 9) * 3) % NODE_COUNT);
    }
  }

  const edgeGeometry = new THREE.BufferGeometry();
  edgeGeometry.setAttribute('position', new THREE.Float32BufferAttribute(edgePositions, 3));
  const edgeMaterial = new THREE.LineBasicMaterial({
    color: 0x6ec9d6,
    transparent: true,
    opacity: 0.2,
    depthWrite: false,
  });
  field.add(new THREE.LineSegments(edgeGeometry, edgeMaterial));

  const nodeGeometry = new THREE.SphereGeometry(1, 7, 5);
  const nodeMaterial = new THREE.MeshBasicMaterial({
    color: 0xffffff,
    transparent: true,
    opacity: 0.82,
    depthWrite: false,
  });
  const nodes = new THREE.InstancedMesh(nodeGeometry, nodeMaterial, points.length);
  const dummy = new THREE.Object3D();
  for (let index = 0; index < points.length; index += 1) {
    const prominent = index % 13 === 0;
    dummy.position.copy(points[index]);
    dummy.scale.setScalar(prominent ? 0.024 : 0.013);
    dummy.updateMatrix();
    nodes.setMatrixAt(index, dummy.matrix);
    nodes.setColorAt(
      index,
      new THREE.Color(index % 17 === 0 ? 0x9ad4ff : prominent ? 0x7af7ff : 0x7aa8b0),
    );
  }
  nodes.instanceMatrix.needsUpdate = true;
  field.add(nodes);

  const particleBase = new Float32Array(PARTICLE_COUNT * 3);
  const particlePositions = new Float32Array(PARTICLE_COUNT * 3);
  const particleDirections = new Float32Array(PARTICLE_COUNT * 3);
  const particleColors = new Float32Array(PARTICLE_COUNT * 3);
  const particlePhases = new Float32Array(PARTICLE_COUNT);
  let randomSeed = 934857;
  function random() {
    randomSeed = (randomSeed * 16807) % 2147483647;
    return (randomSeed - 1) / 2147483646;
  }

  for (let index = 0; index < PARTICLE_COUNT; index += 1) {
    const direction = pointOnSphere(index, PARTICLE_COUNT, 1);
    const radius = RADIUS + 0.08 + random() * (index % 5 === 0 ? 1.45 : 0.78);
    const offset = index * 3;
    particleDirections.set(direction.toArray(), offset);
    particleBase[offset] = direction.x * radius;
    particleBase[offset + 1] = direction.y * radius;
    particleBase[offset + 2] = direction.z * radius;
    particlePositions.set(particleBase.subarray(offset, offset + 3), offset);
    particlePhases[index] = random() * Math.PI * 2;
    const color = new THREE.Color(
      index % 19 === 0 ? 0xc9a6ff : index % 7 === 0 ? 0x7de9ff : 0x5cead2,
    );
    color.toArray(particleColors, offset);
  }

  const particleGeometry = new THREE.BufferGeometry();
  const particlePositionAttribute = new THREE.Float32BufferAttribute(particlePositions, 3);
  particlePositionAttribute.setUsage(THREE.DynamicDrawUsage);
  particleGeometry.setAttribute('position', particlePositionAttribute);
  particleGeometry.setAttribute('color', new THREE.Float32BufferAttribute(particleColors, 3));
  particleGeometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(), RADIUS + 2.5);
  const particleMaterial = new THREE.PointsMaterial({
    map: glowTexture,
    size: 0.024,
    sizeAttenuation: true,
    vertexColors: true,
    transparent: true,
    opacity: 0.7,
    alphaTest: 0.015,
    depthWrite: false,
  });
  const particles = new THREE.Points(particleGeometry, particleMaterial);
  particles.renderOrder = 1;
  field.add(particles);

  const cloudWords = WORDS.filter((word) => !CALLOUT_IDS.has(word[0]));
  const labels = cloudWords.map((word, index) => {
    const label = makeLabelSprite(word, index, pointOnSphere(index, cloudWords.length));
    field.add(label.sprite);
    return label;
  });

  const callouts = CALLOUTS.map((spec) => {
    const end = new THREE.Vector3(...spec.pos);
    const start = end.clone().normalize().multiplyScalar(RADIUS * 0.98);
    const mid = start.clone().lerp(end, 0.55);
    const geometry = new THREE.BufferGeometry().setFromPoints([start, mid, end]);
    const material = new THREE.LineBasicMaterial({
      color: STATE_COLORS.idle,
      transparent: true,
      opacity: 0.48,
      depthWrite: false,
    });
    const line = new THREE.Line(geometry, material);
    line.renderOrder = 3;
    const sprite = makeCalloutSprite(spec.id);
    sprite.position.copy(end);
    root.add(line);
    root.add(sprite);
    return { ...spec, line, material, sprite };
  });

  const center = new THREE.Vector3();
  const activeColor = new THREE.Color();
  const coreHot = new THREE.Color(0xdeffff);
  const baseEdgeColor = new THREE.Color(0x4e8896);
  const geodesicBase = new THREE.Color(0x3aa8b8);
  const worldPosition = new THREE.Vector3();
  const toCamera = new THREE.Vector3();
  const directionToCamera = new THREE.Vector3();
  const normal = new THREE.Vector3();
  const raycaster = new THREE.Raycaster();
  const pointerNdc = new THREE.Vector2();
  const pointerPlane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);
  const pointerWorld = new THREE.Vector3();
  const pointerTarget = new THREE.Vector3();
  const pointerCurrent = new THREE.Vector3();
  const parallax = new THREE.Vector2();
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let pointerActive = false;
  let responsePulse = 0;
  let queryHint = '';

  function setPointer(clientX, clientY, width, height) {
    pointerNdc.set((clientX / width) * 2 - 1, -(clientY / height) * 2 + 1);
    raycaster.setFromCamera(pointerNdc, camera);
    if (!raycaster.ray.intersectPlane(pointerPlane, pointerWorld)) return;
    field.updateMatrixWorld(true);
    field.worldToLocal(pointerWorld);
    pointerTarget.copy(pointerWorld);
    pointerActive = true;
  }

  function clearPointer() {
    pointerActive = false;
  }

  function triggerResponse() {
    responsePulse = 1;
  }

  function setQueryHint(text) {
    queryHint = String(text || '').toUpperCase();
  }

  function hintScore(text) {
    if (!queryHint || !text) return 0;
    return queryHint.includes(text) ? 1 : 0;
  }

  function update(delta, elapsed, mode, speechLevel = 0) {
    const stateColor = STATE_COLORS[mode] ?? STATE_COLORS.idle;
    const speed = {
      idle: 0.09,
      listening: 0.2,
      thinking: 0.32,
      speaking: 0.15,
      alert: 0.22,
    }[mode] ?? 0.09;
    const motionScale = reducedMotion ? 0.28 : 1;
    const safeDelta = Math.min(delta, 0.05);
    const follow = 1 - Math.exp(-safeDelta * 8);

    parallax.x += ((pointerActive ? pointerNdc.x * 0.32 : 0) - parallax.x) * follow;
    parallax.y += ((pointerActive ? pointerNdc.y * 0.2 : 0) - parallax.y) * follow;

    field.rotation.y += delta * speed * motionScale;
    field.rotation.x = 0.08 + Math.sin(elapsed * 0.24) * 0.04 * motionScale;
    field.rotation.z = Math.sin(elapsed * 0.17) * 0.025 * motionScale;
    root.position.x = parallax.x * 0.55;
    root.position.y = -0.06 + Math.sin(elapsed * 0.85) * 0.035 * motionScale + parallax.y * 0.2;

    const pulse = mode === 'listening'
      ? 0.1 + Math.sin(elapsed * 4.6) * 0.04
      : mode === 'thinking'
        ? 0.09 + Math.sin(elapsed * 3.1) * 0.03
        : mode === 'speaking'
          ? 0.08 + Math.min(Math.max(speechLevel, 0), 1) * 0.12
          : mode === 'alert'
            ? 0.13 + Math.sin(elapsed * 5.2) * 0.045
            : 0.06 + Math.sin(elapsed * 1.35) * 0.016;

    responsePulse = Math.max(0, responsePulse - safeDelta * 0.72);
    const speakingEnergy = mode === 'speaking'
      ? 0.35 + Math.min(Math.max(speechLevel, 0), 1) * 0.65
      : 0;
    const thinkingEnergy = mode === 'thinking' ? 0.55 + Math.sin(elapsed * 6) * 0.2 : 0;
    pointerCurrent.lerp(pointerTarget, 1 - Math.exp(-safeDelta * 10));
    activeColor.setHex(stateColor);

    geodesic.material.color.copy(geodesicBase).lerp(activeColor, 0.55);
    geodesic.material.opacity = 0.22 + pulse * 0.9 + responsePulse * 0.2;
    geodesic.rotation.y = elapsed * 0.04 * motionScale;
    innerShell.material.color.copy(activeColor);
    innerShell.material.opacity = 0.14 + pulse * 0.5;
    innerShell.rotation.y = -elapsed * (mode === 'thinking' ? 0.55 : 0.18) * motionScale;
    innerShell.rotation.x = elapsed * 0.08;

    const coreScale = 1 + pulse * 0.9 + speakingEnergy * 0.18;
    nucleus.material.color.copy(activeColor).lerp(coreHot, 0.45);
    nucleus.scale.setScalar(coreScale);
    nucleusHalo.material.color.copy(activeColor);
    nucleusHalo.scale.setScalar(0.52 + pulse * 1.15 + responsePulse * 0.35);
    nucleusHalo.material.opacity = 0.62 + pulse;

    nodes.material.opacity = 0.7 + pulse;
    edgeMaterial.color.copy(baseEdgeColor).lerp(activeColor, mode === 'idle' ? 0.2 : 0.48);
    edgeMaterial.opacity = mode === 'idle' ? 0.18 : 0.3;
    aura.material.color.copy(activeColor);
    aura.material.opacity = 0.62 + pulse * 1.7 + responsePulse * 0.24;
    particleMaterial.opacity = 0.62 + pulse * 0.85 + responsePulse * 0.26;
    particleMaterial.size = 0.022 + pulse * 0.02 + speakingEnergy * 0.01;
    responseRingMaterial.color.copy(activeColor);
    responseRingMaterial.opacity = responsePulse * 0.52;
    responseRing.scale.setScalar(1 + (1 - responsePulse) * 0.72);
    cursorRing.material.color.copy(activeColor);
    cursorRing.material.opacity = pointerActive ? 0.55 : 0;
    cursorRing.position.copy(pointerCurrent);
    const cursorScale = 0.86 + Math.sin(elapsed * 5.2) * 0.08;
    cursorRing.scale.set(cursorScale, cursorScale, 1);

    for (const [index, orbit] of tickRings.entries()) {
      orbit.ringMaterial.color.copy(activeColor);
      orbit.tickMaterial.color.copy(activeColor);
      orbit.ringMaterial.opacity = (mode === 'idle' ? 0.16 : 0.28) + pulse * 0.2;
      orbit.tickMaterial.opacity = 0.32 + pulse * 0.4;
      orbit.marker.material.color.copy(activeColor);
      const angle = elapsed * speed * (index === 0 ? 2.6 : index === 1 ? -1.9 : 1.3) + orbit.phase;
      orbit.marker.position.set(
        orbit.radius * Math.cos(angle),
        orbit.radius * Math.sin(angle),
        0,
      );
      orbit.ring.rotation.z += delta * (index % 2 === 0 ? 0.12 : -0.08) * motionScale;
    }

    const particleFollow = 1 - Math.exp(-safeDelta * 7);
    for (let index = 0; index < PARTICLE_COUNT; index += 1) {
      const offset = index * 3;
      const phase = particlePhases[index];
      const swirlTime = mode === 'thinking' ? elapsed * 1.6 : elapsed * 0.42;
      const radialDrift = Math.sin(swirlTime + phase) * (0.035 + thinkingEnergy * 0.05);
      const directionX = particleDirections[offset];
      const directionY = particleDirections[offset + 1];
      const directionZ = particleDirections[offset + 2];
      const baseX = particleBase[offset] + directionX * radialDrift;
      const baseY = particleBase[offset + 1] + directionY * radialDrift;
      const baseZ = particleBase[offset + 2] + directionZ * radialDrift;
      const dx = baseX - pointerCurrent.x;
      const dy = baseY - pointerCurrent.y;
      const distance = Math.sqrt(dx * dx + dy * dy);
      const influence = pointerActive ? Math.max(0, 1 - distance / 1.05) ** 2 : 0;
      const outward = responsePulse * 0.26 + speakingEnergy * 0.1 + thinkingEnergy * 0.08;
      const push = influence * 0.5 + outward;
      const swirl = influence * 0.16 + thinkingEnergy * 0.05;
      const targetX = baseX + directionX * push - (distance > 0 ? dy / distance * swirl : 0);
      const targetY = baseY + directionY * push + (distance > 0 ? dx / distance * swirl : 0);
      const targetZ = baseZ + directionZ * push * 0.65;
      particlePositions[offset] += (targetX - particlePositions[offset]) * particleFollow;
      particlePositions[offset + 1] += (targetY - particlePositions[offset + 1]) * particleFollow;
      particlePositions[offset + 2] += (targetZ - particlePositions[offset + 2]) * particleFollow;
    }
    particlePositionAttribute.needsUpdate = true;

    field.updateMatrixWorld(true);
    field.getWorldPosition(center);
    camera.getWorldPosition(toCamera);
    for (const label of labels) {
      label.sprite.getWorldPosition(worldPosition);
      normal.copy(worldPosition).sub(center).normalize();
      directionToCamera.copy(toCamera).sub(worldPosition).normalize();
      const facing = normal.dot(directionToCamera);
      const visibility = THREE.MathUtils.smoothstep(facing, 0.02, 0.38);
      const shimmer = 0.88 + Math.sin(elapsed * 1.5 + label.phase) * 0.12;
      const cursorDistance = pointerCurrent.distanceTo(label.sprite.position);
      const hover = pointerActive ? Math.max(0, 1 - cursorDistance / 0.8) : 0;
      const hinted = hintScore(label.text);
      const emphasis = (mode === 'idle' ? 1 : label.weight > 1.25 ? 1.18 : 1) + hover * 0.5 + hinted * 0.7;
      label.sprite.material.opacity = Math.min(1, label.baseOpacity * visibility * shimmer * emphasis);
      const scaleBoost = 1 + hinted * 0.18 + hover * 0.08;
      label.sprite.scale.set(label.height * scaleBoost * label.aspect, label.height * scaleBoost, 1);
    }

    for (const callout of callouts) {
      const listeningVoice = mode === 'listening' && callout.id === 'VOICE' ? 1 : 0;
      const hinted = callout.keywords.some((word) => hintScore(word)) ? 1 : 0;
      const energy = Math.max(listeningVoice, hinted, mode === 'thinking' ? 0.25 : 0);
      callout.material.color.copy(activeColor);
      callout.material.opacity = 0.28 + energy * 0.62 + pulse * 0.2;
      callout.sprite.material.opacity = 0.55 + energy * 0.45;
      const scale = 1 + energy * 0.12 + Math.sin(elapsed * 2.2) * 0.02 * energy;
      callout.sprite.scale.set(0.78 * scale, 0.195 * scale, 1);
    }
  }

  return { group: root, update, setPointer, clearPointer, triggerResponse, setQueryHint };
}
