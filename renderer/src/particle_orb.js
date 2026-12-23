import * as THREE from 'three';

const PARTICLE_COUNT = 120000;
const ORB_RADIUS = 1.58;
const BLUE = new THREE.Color(0x4b7fd0);
const CYAN = new THREE.Color(0x61c0d2);
const MAGENTA = new THREE.Color(0xbd78ba);
const STATE_PALETTES = {
  idle: [0x396dc3, 0x58b5c9, 0xb767b6],
  listening: [0x3d9a80, 0x6bbfa0, 0x67a4c4],
  thinking: [0x6c5ac7, 0x9a79d2, 0xc36da8],
  speaking: [0x396fc7, 0x5abed3, 0xc56dbf],
  alert: [0xbb704c, 0xc7a057, 0xbf6488],
};

const vertexShader = `
  attribute float aSeed;
  attribute float aSize;
  attribute float aTone;

  uniform float uTime;
  uniform float uMode;
  uniform float uEnergy;
  uniform float uEntrance;
  uniform float uResponse;
  uniform float uPointerActive;
  uniform vec2 uPointer;
  uniform float uPixelRatio;
  uniform vec3 uColorA;
  uniform vec3 uColorB;
  uniform vec3 uColorC;

  varying vec3 vColor;
  varying float vAlpha;

  mat3 rotateY(float angle) {
    float s = sin(angle);
    float c = cos(angle);
    return mat3(c, 0.0, s, 0.0, 1.0, 0.0, -s, 0.0, c);
  }

  mat3 rotateX(float angle) {
    float s = sin(angle);
    float c = cos(angle);
    return mat3(1.0, 0.0, 0.0, 0.0, c, -s, 0.0, s, c);
  }

  void main() {
    float idle = 1.0 - step(0.5, uMode);
    float listening = 1.0 - step(1.5, uMode);
    listening *= step(0.5, uMode);
    float thinking = 1.0 - step(2.5, uMode);
    thinking *= step(1.5, uMode);
    float speaking = 1.0 - step(3.5, uMode);
    speaking *= step(2.5, uMode);
    float alert = step(3.5, uMode);

    float spin = 0.08 + listening * 0.12 + thinking * 0.88 + speaking * 0.1 + alert * 0.22;
    float time = uTime * spin;
    vec3 p = position;
    float phase = aSeed * 6.2831853;
    float breathing = sin(uTime * (1.1 + aSeed) + phase) * 0.045;
    float thoughtFlow = 0.5 + 0.5 * sin(aSeed * 13.0 + uTime * 3.0 + p.y * 2.0);
    float thinkingWave = sin(p.x * 4.0 + p.y * 3.0 + uTime * 3.4 + phase) * thinking * 0.16;
    float thinkingRing = sin(length(p) * 8.0 - uTime * 3.2 + phase) * thinking * 0.1;
    float voiceWave = sin(length(p) * 13.0 - uTime * 8.0 + phase) * speaking * uEnergy * 0.11;
    float listeningWave = sin(uTime * 2.1 + phase) * listening * 0.055;
    float responseWave = sin(length(p) * 12.0 - uTime * 5.5) * uResponse * 0.12;
    float radialShift = breathing + thinkingWave + thinkingRing + voiceWave + listeningWave + responseWave;
    p += normalize(p) * radialShift;
    p += normalize(vec3(-p.z, 0.12, p.x)) * sin(uTime * 1.6 + phase) * thinking * 0.1;

    float cursorDistance = distance(p.xy, uPointer);
    float cursorInfluence = exp(-cursorDistance * cursorDistance * 3.2) * uPointerActive;
    vec2 cursorDirection = p.xy - uPointer;
    vec2 cursorNormal = length(cursorDirection) > 0.001
      ? normalize(cursorDirection)
      : vec2(1.0, 0.0);
    p.xy += cursorNormal * cursorInfluence * (0.08 + uEnergy * 0.09);
    p.xy += vec2(-cursorNormal.y, cursorNormal.x) * cursorInfluence
      * sin(uTime * 2.6 + phase) * 0.055;

    float entry = smoothstep(0.0, 1.0, uEntrance);
    vec3 scatter = normalize(vec3(
      sin(phase * 1.71),
      cos(phase * 2.13),
      sin(phase * 0.83 + 1.4)
    ));
    p += scatter * (1.0 - entry) * (0.65 + aSeed * 0.48);
    p *= 0.78 + entry * 0.22;
    float radiusRatio = clamp(length(p) / 2.37, 0.0, 1.0);
    float differentialTwist = (1.0 - radiusRatio) * (0.24 + thinking * 0.86);
    p = rotateX(sin(uTime * 0.18) * 0.08 + thinking * sin(uTime * 0.5) * 0.12)
      * rotateY(time + differentialTwist + sin(uTime * 0.23 + p.y * 1.8) * 0.12)
      * p;

    vec4 viewPosition = modelViewMatrix * vec4(p, 1.0);
    gl_Position = projectionMatrix * viewPosition;
    float depthScale = 5.0 / max(1.0, -viewPosition.z);
    float speakingSize = 1.0 + speaking * uEnergy * 0.65;
    float thinkingSize = 1.0 + thinking * (0.1 + thoughtFlow * 0.15);
    gl_PointSize = clamp(aSize * uPixelRatio * depthScale * speakingSize * thinkingSize * 1.3, 1.0, 12.0);

    float core = 1.0 - smoothstep(0.08, 0.85, length(position));
    float hueShift = clamp(aTone + core * 0.36 + thinking * (aSeed * 0.18 + thoughtFlow * 0.22), 0.0, 1.0);
    vec3 color = mix(uColorA, uColorB, smoothstep(0.18, 0.78, hueShift));
    color = mix(color, uColorC, clamp(smoothstep(0.48, 0.9, hueShift) * 0.62 + core * 0.2, 0.0, 0.84));
    color = mix(color, vec3(0.88, 0.86, 0.92), core * 0.04);
    vColor = color * (0.78 + core * 0.42 + uEnergy * 0.16 + cursorInfluence * 0.3 + thinking * thoughtFlow * 0.14);
    vAlpha = (0.3 + aSeed * 0.58 + core * 0.06 + cursorInfluence * 0.23 + thinking * (0.06 + thoughtFlow * 0.14))
      * (0.2 + entry * 0.8);
  }
`;

const fragmentShader = `
  varying vec3 vColor;
  varying float vAlpha;

  void main() {
    vec2 point = gl_PointCoord - vec2(0.5);
    float radius = length(point);
    float glow = exp(-radius * 13.0);
    float core = 1.0 - smoothstep(0.06, 0.28, radius);
    float alpha = (glow * 0.54 + core * 0.5) * vAlpha;
    if (alpha < 0.012) discard;
    gl_FragColor = vec4(vColor, alpha);
  }
`;

function createParticleGeometry() {
  const positions = new Float32Array(PARTICLE_COUNT * 3);
  const seeds = new Float32Array(PARTICLE_COUNT);
  const sizes = new Float32Array(PARTICLE_COUNT);
  const tones = new Float32Array(PARTICLE_COUNT);
  let randomSeed = 781223;

  function random() {
    randomSeed = (randomSeed * 16807) % 2147483647;
    return (randomSeed - 1) / 2147483646;
  }

  for (let index = 0; index < PARTICLE_COUNT; index += 1) {
    const y = random() * 2 - 1;
    const angle = random() * Math.PI * 2;
    const horizontal = Math.sqrt(1 - y * y);
    const shell = random() < 0.7;
    const radius = shell
      ? 0.9 + Math.pow(random(), 1.8) * 0.55
      : Math.pow(random(), 1.05) * 0.82;
    const offset = index * 3;

    positions[offset] = Math.cos(angle) * horizontal * radius * ORB_RADIUS;
    positions[offset + 1] = y * radius * ORB_RADIUS * 0.82;
    positions[offset + 2] = Math.sin(angle) * horizontal * radius * ORB_RADIUS * 0.72;
    seeds[index] = random();
    sizes[index] = 1.25 + random() * (shell ? 2.0 : 1.4);
    tones[index] = random();
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('aSeed', new THREE.BufferAttribute(seeds, 1));
  geometry.setAttribute('aSize', new THREE.BufferAttribute(sizes, 1));
  geometry.setAttribute('aTone', new THREE.BufferAttribute(tones, 1));
  geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(), ORB_RADIUS * 2.2);
  return geometry;
}

export function createParticleOrb(camera) {
  const group = new THREE.Group();
  group.position.y = -0.1;
  const colorA = new THREE.Color();
  const colorB = new THREE.Color();
  const colorC = new THREE.Color();
  const uniforms = {
    uTime: { value: 0 },
    uMode: { value: 0 },
    uEnergy: { value: 0 },
    uEntrance: { value: 0 },
    uResponse: { value: 0 },
    uPointerActive: { value: 0 },
    uPointer: { value: new THREE.Vector2() },
    uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 1.75) },
    uColorA: { value: new THREE.Color() },
    uColorB: { value: new THREE.Color() },
    uColorC: { value: new THREE.Color() },
  };
  const material = new THREE.ShaderMaterial({
    uniforms,
    vertexShader,
    fragmentShader,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    toneMapped: false,
  });
  const particles = new THREE.Points(createParticleGeometry(), material);
  particles.frustumCulled = false;
  group.add(particles);

  const raycaster = new THREE.Raycaster();
  const pointerNdc = new THREE.Vector2();
  const pointerTarget = new THREE.Vector2();
  const pointerCurrent = new THREE.Vector2();
  const pointerPlane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);
  const pointerWorld = new THREE.Vector3();
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const modeIndex = { idle: 0, listening: 1, thinking: 2, speaking: 3, alert: 4 };
  let pointerActive = false;
  let responseEnergy = 0;

  function setPointer(clientX, clientY, width, height) {
    pointerNdc.set((clientX / width) * 2 - 1, -(clientY / height) * 2 + 1);
    raycaster.setFromCamera(pointerNdc, camera);
    if (!raycaster.ray.intersectPlane(pointerPlane, pointerWorld)) return;
    group.updateMatrixWorld(true);
    group.worldToLocal(pointerWorld);
    pointerTarget.set(pointerWorld.x, pointerWorld.y);
    pointerActive = true;
  }

  function clearPointer() {
    pointerActive = false;
  }

  function triggerResponse() {
    responseEnergy = 1;
  }

  function update(delta, elapsed, mode, speechLevel = 0) {
    const motionScale = reducedMotion ? 0.32 : 1;
    const safeDelta = Math.min(delta, 0.05);
    const energy = THREE.MathUtils.clamp(speechLevel, 0, 1);
    responseEnergy = Math.max(0, responseEnergy - safeDelta * 0.72);
    pointerCurrent.lerp(pointerTarget, 1 - Math.exp(-safeDelta * 8));

    const palette = STATE_PALETTES[mode] ?? STATE_PALETTES.idle;
    colorA.setHex(palette[0]).lerp(BLUE, mode === 'thinking' ? 0.08 : 0.02);
    colorB.setHex(palette[1]).lerp(CYAN, mode === 'speaking' ? 0.08 : 0.02);
    colorC.setHex(palette[2]).lerp(MAGENTA, mode === 'thinking' ? 0.08 : 0.02);

    uniforms.uTime.value = elapsed * motionScale;
    uniforms.uMode.value = modeIndex[mode] ?? 0;
    uniforms.uEnergy.value = mode === 'speaking'
      ? Math.max(energy, 0.22 + Math.abs(Math.sin(elapsed * 8)) * 0.4)
      : mode === 'thinking' ? 0.58 : mode === 'listening' ? 0.36 : 0.12;
    uniforms.uEntrance.value = reducedMotion ? 1 : Math.min(1, elapsed / 2.4);
    uniforms.uResponse.value = responseEnergy;
    uniforms.uPointerActive.value = pointerActive ? 1 : 0;
    uniforms.uPointer.value.copy(pointerCurrent);
    uniforms.uColorA.value.copy(colorA);
    uniforms.uColorB.value.copy(colorB);
    uniforms.uColorC.value.copy(colorC);

    group.rotation.y = elapsed * 0.08 * motionScale;
    group.rotation.x = Math.sin(elapsed * 0.2) * 0.07 * motionScale;
    const breath = Math.sin(elapsed * (mode === 'listening' ? 1.8 : mode === 'thinking' ? 1.45 : 1.05))
      * (mode === 'thinking' ? 0.04 : 0.025);
    const layoutScale = window.innerWidth < 760 ? 1 : 1.3;
    group.scale.setScalar(layoutScale * (1 + breath + responseEnergy * 0.035));
  }

  return { group, update, setPointer, clearPointer, triggerResponse };
}
