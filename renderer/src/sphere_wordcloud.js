import * as THREE from 'three';

const WORDS = [
  ['LUNA', 1.8], ['THINK', 1.5], ['MEMORY', 1.45], ['REASON', 1.35], ['VOICE', 1.4],
  ['LEARN', 1.25], ['CONTEXT', 1.3], ['SAFETY', 1.35], ['TOOLS', 1.3], ['LOCAL', 1.35],
  ['SEARCH', 1.2], ['AUTOMATE', 1.2], ['INSIGHT', 1.25], ['FOCUS', 1.15], ['INTENT', 1.2],
  ['TASKS', 1.1], ['NOTES', 1.05], ['OFFICE', 1.15], ['SIGNAL', 1.1], ['CONNECT', 1.1],
  ['CREATE', 1.15], ['ANSWER', 1.15], ['ADAPT', 1.05], ['EXPLORE', 1.1], ['PLAN', 1.1],
  ['REMEMBER', 1.15], ['ANALYZE', 1.15], ['DESIGN', 1.05], ['KNOWLEDGE', 1.1], ['DIALOGUE', 1.1],
  ['BRIEFING', 1], ['PERMISSION', 1], ['PRIVACY', 1.1], ['CLARITY', 1], ['CURIOSITY', 1],
  ['IDEAS', 1], ['SOLVE', 1.05], ['GUIDANCE', 1], ['DISCOVER', 1], ['INSPIRE', 1],
  ['RECALL', 1], ['REFLECT', 1], ['ORCHESTRATE', 1], ['ASSIST', 1.1], ['RESPOND', 1],
  ['RETRIEVE', 1], ['PROTECT', 1], ['UNDERSTAND', 1], ['IMAGINE', 1], ['BUILD', 1],
  ['LISTEN', 1.1], ['SYNTHESIZE', 1], ['ATTENTION', 1], ['CIRCUITS', 1], ['PRESENCE', 1],
];

const NODE_COUNT = 240;
const PARTICLE_COUNT = 420;
const RADIUS = 1.7;
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));
const STATE_COLORS = {
  idle: 0x61e5b5,
  listening: 0x53ffae,
  thinking: 0xe276ef,
  speaking: 0x62dff5,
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
  context.shadowColor = index % 9 === 0 ? '#df62dc' : '#59f0c2';
  context.shadowBlur = weight > 1.3 ? 18 : 10;
  context.fillStyle = index % 9 === 0 ? '#f0b5ed' : weight > 1.3 ? '#d9fff3' : '#b4d2cc';
  context.fillText(text, canvas.width / 2, canvas.height / 2, canvas.width - 24);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const material = new THREE.SpriteMaterial({
    map: texture,
    transparent: true,
    depthWrite: false,
    opacity: weight > 1.3 ? 1 : 0.86,
  });
  const sprite = new THREE.Sprite(material);
  sprite.position.copy(position.clone().normalize().multiplyScalar(RADIUS * 1.08));
  const height = weight > 1.5 ? 0.32 : weight > 1.2 ? 0.26 : 0.21;
  sprite.scale.set(height * canvas.width / canvas.height, height, 1);
  sprite.renderOrder = 2;
  return { sprite, baseOpacity: material.opacity, phase: index * 0.71, weight };
}

function makeGlowTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Canvas glow rendering is unavailable.');
  const gradient = context.createRadialGradient(128, 128, 8, 128, 128, 128);
  gradient.addColorStop(0, 'rgba(63, 227, 174, 0.28)');
  gradient.addColorStop(0.45, 'rgba(38, 150, 128, 0.12)');
  gradient.addColorStop(1, 'rgba(8, 20, 24, 0)');
  context.fillStyle = gradient;
  context.fillRect(0, 0, 256, 256);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function makeOrbitBand(group, radius, tilt, phase) {
  const band = new THREE.Group();
  band.rotation.set(tilt, phase, phase * 0.4);
  const material = new THREE.MeshBasicMaterial({
    color: STATE_COLORS.idle,
    transparent: true,
    opacity: 0.15,
    depthWrite: false,
  });
  band.add(new THREE.Mesh(new THREE.TorusGeometry(radius, 0.004, 6, 180), material));
  const marker = new THREE.Mesh(
    new THREE.SphereGeometry(0.022, 10, 8),
    new THREE.MeshBasicMaterial({ color: STATE_COLORS.idle }),
  );
  band.add(marker);
  group.add(band);
  return { band, marker, material, radius, phase };
}

export function createSphereWordCloud(camera) {
  const group = new THREE.Group();
  group.position.y = 0.12;

  const glowTexture = makeGlowTexture();
  const aura = new THREE.Sprite(new THREE.SpriteMaterial({
    map: glowTexture,
    color: STATE_COLORS.idle,
    transparent: true,
    opacity: 0.8,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  }));
  aura.position.z = -2.05;
  aura.scale.set(5.8, 5.8, 1);
  aura.renderOrder = -2;
  group.add(aura);

  const core = new THREE.Mesh(
    new THREE.SphereGeometry(RADIUS * 0.985, 36, 28),
    new THREE.MeshBasicMaterial({
      color: 0x0c2630,
      wireframe: true,
      transparent: true,
      opacity: 0.11,
      depthWrite: false,
    }),
  );
  group.add(core);

  const orbitBands = [
    makeOrbitBand(group, RADIUS + 0.16, 1.05, -0.22),
    makeOrbitBand(group, RADIUS + 0.34, 0.52, 0.82),
  ];
  const responseRingMaterial = new THREE.MeshBasicMaterial({
    color: STATE_COLORS.idle,
    transparent: true,
    opacity: 0,
    depthWrite: false,
  });
  const responseRing = new THREE.Mesh(
    new THREE.TorusGeometry(RADIUS * 0.92, 0.009, 7, 180),
    responseRingMaterial,
  );
  responseRing.rotation.set(1.02, 0.2, -0.28);
  responseRing.renderOrder = 1;
  group.add(responseRing);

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
  group.add(cursorRing);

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
      const distance = points[index].distanceToSquared(points[other]);
      nearest.push({ other, distance });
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
    color: 0x8db6aa,
    transparent: true,
    opacity: 0.23,
    depthWrite: false,
  });
  const edges = new THREE.LineSegments(
    edgeGeometry,
    edgeMaterial,
  );
  group.add(edges);

  const nodeGeometry = new THREE.SphereGeometry(1, 7, 5);
  const nodeMaterial = new THREE.MeshBasicMaterial({
    color: 0xffffff,
    transparent: true,
    opacity: 0.8,
    depthWrite: false,
  });
  const nodes = new THREE.InstancedMesh(nodeGeometry, nodeMaterial, points.length);
  const dummy = new THREE.Object3D();
  for (let index = 0; index < points.length; index += 1) {
    const prominent = index % 13 === 0;
    dummy.position.copy(points[index]);
    dummy.scale.setScalar(prominent ? 0.026 : 0.014);
    dummy.updateMatrix();
    nodes.setMatrixAt(index, dummy.matrix);
    nodes.setColorAt(
      index,
      new THREE.Color(index % 17 === 0 ? 0xec62de : prominent ? 0x70f3be : 0xa2c8bc),
    );
  }
  nodes.instanceMatrix.needsUpdate = true;
  group.add(nodes);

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
    const radius = RADIUS + 0.1 + random() * (index % 5 === 0 ? 1.35 : 0.72);
    const offset = index * 3;
    particleDirections.set(direction.toArray(), offset);
    particleBase[offset] = direction.x * radius;
    particleBase[offset + 1] = direction.y * radius;
    particleBase[offset + 2] = direction.z * radius;
    particlePositions.set(particleBase.subarray(offset, offset + 3), offset);
    particlePhases[index] = random() * Math.PI * 2;
    const color = new THREE.Color(
      index % 19 === 0 ? 0xf083e4 : index % 7 === 0 ? 0x7de9ff : 0x78edc1,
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
    size: 0.022,
    sizeAttenuation: true,
    vertexColors: true,
    transparent: true,
    opacity: 0.64,
    alphaTest: 0.015,
    depthWrite: false,
  });
  const particles = new THREE.Points(particleGeometry, particleMaterial);
  particles.renderOrder = 1;
  group.add(particles);

  const labels = WORDS.map((word, index) => {
    const label = makeLabelSprite(word, index, pointOnSphere(index, WORDS.length));
    group.add(label.sprite);
    return label;
  });

  const center = new THREE.Vector3();
  const activeColor = new THREE.Color();
  const baseEdgeColor = new THREE.Color(0x78968a);
  const coreBaseColor = new THREE.Color(0x0c2630);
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
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let pointerActive = false;
  let responsePulse = 0;

  function setPointer(clientX, clientY, width, height) {
    pointerNdc.set((clientX / width) * 2 - 1, -(clientY / height) * 2 + 1);
    raycaster.setFromCamera(pointerNdc, camera);
    if (!raycaster.ray.intersectPlane(pointerPlane, pointerWorld)) return;
    group.updateMatrixWorld(true);
    group.worldToLocal(pointerWorld);
    pointerTarget.copy(pointerWorld);
    pointerActive = true;
  }

  function clearPointer() {
    pointerActive = false;
  }

  function triggerResponse() {
    responsePulse = 1;
  }

  function update(delta, elapsed, mode, speechLevel = 0) {
    const stateColor = STATE_COLORS[mode] ?? STATE_COLORS.idle;
    const speed = {
      idle: 0.075,
      listening: 0.17,
      thinking: 0.25,
      speaking: 0.13,
      alert: 0.19,
    }[mode] ?? 0.075;
    const motionScale = reducedMotion ? 0.3 : 1;
    const safeDelta = Math.min(delta, 0.05);
    group.rotation.y += delta * speed * motionScale;
    group.rotation.x = 0.12 + Math.sin(elapsed * 0.22) * 0.045 * motionScale;
    group.rotation.z = Math.sin(elapsed * 0.16) * 0.025 * motionScale;
    group.position.y = 0.12 + Math.sin(elapsed * 0.8) * 0.035 * motionScale;

    const pulse = mode === 'listening'
      ? 0.08 + Math.sin(elapsed * 4.2) * 0.035
      : mode === 'thinking'
        ? 0.075 + Math.sin(elapsed * 2.7) * 0.02
        : mode === 'speaking'
          ? 0.07 + Math.min(Math.max(speechLevel, 0), 1) * 0.1
          : mode === 'alert'
            ? 0.12 + Math.sin(elapsed * 5) * 0.04
            : 0.055 + Math.sin(elapsed * 1.2) * 0.012;

    responsePulse = Math.max(0, responsePulse - safeDelta * 0.72);
    const speakingEnergy = mode === 'speaking'
      ? 0.35 + Math.min(Math.max(speechLevel, 0), 1) * 0.65
      : 0;
    pointerCurrent.lerp(pointerTarget, 1 - Math.exp(-safeDelta * 10));
    activeColor.setHex(stateColor);
    core.material.color.copy(activeColor).lerp(coreBaseColor, 0.72);
    core.material.opacity = pulse;
    nodes.material.opacity = 0.72 + pulse;
    edgeMaterial.color.copy(baseEdgeColor).lerp(activeColor, mode === 'idle' ? 0.12 : 0.38);
    edgeMaterial.opacity = mode === 'idle' ? 0.2 : 0.29;
    aura.material.color.copy(activeColor);
    aura.material.opacity = 0.58 + pulse * 1.6 + responsePulse * 0.22;
    particleMaterial.opacity = 0.58 + pulse * 0.8 + responsePulse * 0.24;
    responseRingMaterial.color.copy(activeColor);
    responseRingMaterial.opacity = responsePulse * 0.48;
    const ringScale = 1 + (1 - responsePulse) * 0.72;
    responseRing.scale.setScalar(ringScale);
    cursorRing.material.color.copy(activeColor);
    cursorRing.material.opacity = pointerActive ? 0.5 : 0;
    cursorRing.position.copy(pointerCurrent);
    const cursorScale = 0.86 + Math.sin(elapsed * 5) * 0.08;
    cursorRing.scale.set(cursorScale, cursorScale, 1);

    for (const [index, orbit] of orbitBands.entries()) {
      orbit.material.color.copy(activeColor);
      orbit.material.opacity = mode === 'idle' ? 0.12 : 0.22;
      orbit.marker.material.color.copy(activeColor);
      const angle = elapsed * speed * (index === 0 ? 2.4 : -1.7) + orbit.phase;
      orbit.marker.position.set(
        orbit.radius * Math.cos(angle),
        orbit.radius * Math.sin(angle),
        0,
      );
    }

    const particleFollow = 1 - Math.exp(-safeDelta * 7);
    for (let index = 0; index < PARTICLE_COUNT; index += 1) {
      const offset = index * 3;
      const phase = particlePhases[index];
      const radialDrift = Math.sin(elapsed * 0.42 + phase) * 0.035;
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
      const outward = responsePulse * 0.24 + speakingEnergy * 0.09;
      const push = influence * 0.48 + outward;
      const swirl = influence * 0.14;
      const targetX = baseX + directionX * push - (distance > 0 ? dy / distance * swirl : 0);
      const targetY = baseY + directionY * push + (distance > 0 ? dx / distance * swirl : 0);
      const targetZ = baseZ + directionZ * push * 0.65;
      particlePositions[offset] += (targetX - particlePositions[offset]) * particleFollow;
      particlePositions[offset + 1] += (targetY - particlePositions[offset + 1]) * particleFollow;
      particlePositions[offset + 2] += (targetZ - particlePositions[offset + 2]) * particleFollow;
    }
    particlePositionAttribute.needsUpdate = true;

    group.updateMatrixWorld(true);
    group.getWorldPosition(center);
    camera.getWorldPosition(toCamera);
    for (const label of labels) {
      label.sprite.getWorldPosition(worldPosition);
      normal.copy(worldPosition).sub(center).normalize();
      directionToCamera.copy(toCamera).sub(worldPosition).normalize();
      const facing = normal.dot(directionToCamera);
      const visibility = THREE.MathUtils.smoothstep(facing, 0.02, 0.38);
      const shimmer = 0.88 + Math.sin(elapsed * 1.4 + label.phase) * 0.12;
      const cursorDistance = pointerCurrent.distanceTo(label.sprite.position);
      const hover = pointerActive ? Math.max(0, 1 - cursorDistance / 0.8) : 0;
      const emphasis = (mode === 'idle' ? 1 : label.weight > 1.25 ? 1.15 : 1) + hover * 0.45;
      label.sprite.material.opacity = Math.min(1, label.baseOpacity * visibility * shimmer * emphasis);
    }
  }

  return { group, update, setPointer, clearPointer, triggerResponse };
}
