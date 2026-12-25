import * as THREE from 'three';

const DUST_COUNT = 4800;
const VIOLET = new THREE.Color(0x8b7cff);
const INDIGO = new THREE.Color(0x5b4dff);
const MAGENTA = new THREE.Color(0xff5ec8);
const HOT = new THREE.Color(0xffe6fb);

const volumeVertex = `
  varying vec3 vPos;
  void main() {
    vPos = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const volumeFragment = `
  precision highp float;
  uniform float uTime;
  uniform float uMode;
  uniform float uEnergy;
  uniform float uResponse;
  uniform vec3 uCamPos;
  uniform vec3 uColorA;
  uniform vec3 uColorB;
  uniform vec3 uHot;
  varying vec3 vPos;

  float hash(vec3 p) {
    p = fract(p * 0.3183099 + vec3(0.11, 0.17, 0.23));
    p *= 17.0;
    return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
  }

  float noise(vec3 x) {
    vec3 i = floor(x);
    vec3 f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(mix(hash(i), hash(i + vec3(1.0, 0.0, 0.0)), f.x),
          mix(hash(i + vec3(0.0, 1.0, 0.0)), hash(i + vec3(1.0, 1.0, 0.0)), f.x), f.y),
      mix(mix(hash(i + vec3(0.0, 0.0, 1.0)), hash(i + vec3(1.0, 0.0, 1.0)), f.x),
          mix(hash(i + vec3(0.0, 1.0, 1.0)), hash(i + vec3(1.0, 1.0, 1.0)), f.x), f.y),
      f.z
    );
  }

  float fbm(vec3 p) {
    return 0.52 * noise(p) + 0.31 * noise(p * 2.03) + 0.17 * noise(p * 4.11);
  }

  void main() {
    float listening = step(0.5, uMode) * (1.0 - step(1.5, uMode));
    float thinking = step(1.5, uMode) * (1.0 - step(2.5, uMode));
    float speaking = step(2.5, uMode) * (1.0 - step(3.5, uMode));
    float alert = step(3.5, uMode);

    vec3 rd = normalize(vPos - uCamPos);
    vec3 ro = uCamPos;
    float radius = 1.12;
    float b = dot(ro, rd);
    float c = dot(ro, ro) - radius * radius;
    float h = b * b - c;
    if (h < 0.0) discard;
    h = sqrt(h);
    float t0 = max(0.0, -b - h);
    float t1 = -b + h;
    if (t1 <= t0) discard;

    float dt = (t1 - t0) / 48.0;
    vec3 acc = vec3(0.0);
    float alpha = 0.0;
    float pulse = 0.88 + 0.12 * sin(uTime * (1.05 + listening * 1.6 + speaking * 2.4));
    float swirl = uTime * (0.11 + thinking * 0.62 + listening * 0.16 + speaking * 0.28);

    for (int i = 0; i < 48; i += 1) {
      float t = t0 + (float(i) + 0.5) * dt;
      vec3 p = ro + rd * t;
      float cs = cos(swirl * 0.42);
      float sn = sin(swirl * 0.42);
      vec3 q = vec3(p.x * cs - p.z * sn, p.y * 1.02, p.x * sn + p.z * cs);
      float n = fbm(q * 1.85 + vec3(swirl * 0.55, swirl * 0.33, -swirl * 0.41));
      float r = length(p + (n - 0.5) * (0.09 + thinking * 0.08));
      if (r > 1.05) continue;

      float core = exp(-r * r * 22.0);
      float body = exp(-r * r * (5.6 - uEnergy * 1.9));
      float veil = exp(-r * r * 2.35) * 0.58;
      float filament = pow(max(n, 0.0), 2.2) * exp(-r * r * 4.6) * 0.62;
      float density = (core * 2.4 + body * 1.28 + veil + filament) * pulse;
      density *= 0.5 + uEnergy * 0.92 + listening * 0.22 + speaking * 0.34 + uResponse * 0.24;
      density = max(density, 0.0) * dt * 3.6;

      vec3 col = mix(uColorA, uColorB, clamp(0.92 - r * 1.25, 0.0, 1.0));
      col = mix(col, uHot, core * (0.72 + speaking * 0.22));
      if (alert > 0.5) col = mix(col, vec3(1.0, 0.78, 0.38), 0.28);

      acc += col * density * (1.0 - alpha);
      alpha += density * (1.0 - alpha);
      if (alpha > 0.97) break;
    }

    if (alpha < 0.018) discard;
    gl_FragColor = vec4(acc, clamp(alpha, 0.0, 1.0));
  }
`;

const discVertex = `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const hazeFragment = `
  precision highp float;
  uniform float uEnergy;
  uniform float uTime;
  uniform vec3 uColorA;
  uniform vec3 uColorB;
  varying vec2 vUv;
  void main() {
    vec2 p = vUv * 2.0 - 1.0;
    float d = length(p);
    if (d > 0.98) discard;
    float pulse = 0.92 + 0.08 * sin(uTime * 1.15);
    float glow = exp(-d * d * (4.6 - uEnergy * 1.5)) * (0.34 + uEnergy * 0.4) * pulse;
    float rim = exp(-pow(d - 0.32, 2.0) * 28.0) * (0.1 + uEnergy * 0.08);
    float alpha = glow + rim;
    if (alpha < 0.01) discard;
    vec3 col = mix(uColorA, uColorB, clamp(1.0 - d, 0.0, 1.0));
    gl_FragColor = vec4(col, alpha);
  }
`;

const coreFragment = `
  precision highp float;
  uniform float uEnergy;
  uniform float uTime;
  uniform vec3 uHot;
  uniform vec3 uColorB;
  varying vec2 vUv;
  void main() {
    vec2 p = vUv * 2.0 - 1.0;
    float d = length(p);
    if (d > 0.98) discard;
    float pulse = 0.9 + 0.1 * sin(uTime * 2.1);
    float star = exp(-d * d * 42.0) * (0.95 + uEnergy * 0.55) * pulse;
    float bloom = exp(-d * d * 9.5) * (0.45 + uEnergy * 0.4);
    float alpha = star + bloom;
    if (alpha < 0.012) discard;
    vec3 col = mix(uColorB, uHot, clamp(1.15 - d * 1.6, 0.0, 1.0));
    gl_FragColor = vec4(col, clamp(alpha, 0.0, 1.0));
  }
`;

const dustVertex = `
  attribute float aSeed;
  attribute float aSize;
  uniform float uTime;
  uniform float uEnergy;
  uniform float uMode;
  uniform float uPixelRatio;
  uniform vec3 uColorA;
  uniform vec3 uColorB;
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    float listening = step(0.5, uMode) * (1.0 - step(1.5, uMode));
    float speaking = step(2.5, uMode) * (1.0 - step(3.5, uMode));
    float phase = aSeed * 6.2831853;
    vec3 p = position;
    p += normalize(p + 0.001) * sin(uTime * (0.65 + aSeed) + phase) * (0.03 + uEnergy * 0.05);
    p *= 1.0 + sin(uTime * 1.02 + phase) * 0.025;
    vec4 viewPosition = modelViewMatrix * vec4(p, 1.0);
    gl_Position = projectionMatrix * viewPosition;
    float depth = 4.4 / max(1.0, -viewPosition.z);
    gl_PointSize = clamp(aSize * uPixelRatio * depth * (1.0 + uEnergy * 0.4), 4.0, 28.0);
    float inner = 1.0 - smoothstep(0.08, 0.95, length(position));
    vColor = mix(uColorA, uColorB, aSeed);
    vAlpha = (0.05 + inner * 0.2 + uEnergy * 0.14 + listening * 0.07 + speaking * 0.09)
      * (0.5 + aSeed * 0.5);
  }
`;

const dustFragment = `
  precision highp float;
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    vec2 p = gl_PointCoord - vec2(0.5);
    float r = length(p);
    if (r > 0.5) discard;
    float glow = exp(-r * 8.4);
    float alpha = glow * vAlpha;
    if (alpha < 0.014) discard;
    gl_FragColor = vec4(vColor, alpha);
  }
`;

function createDustGeometry() {
  const positions = new Float32Array(DUST_COUNT * 3);
  const seeds = new Float32Array(DUST_COUNT);
  const sizes = new Float32Array(DUST_COUNT);
  let randomSeed = 901217;
  function random() {
    randomSeed = (randomSeed * 16807) % 2147483647;
    return (randomSeed - 1) / 2147483646;
  }
  for (let i = 0; i < DUST_COUNT; i += 1) {
    let x = 0;
    let y = 0;
    let z = 0;
    let tries = 0;
    do {
      x = random() * 2 - 1;
      y = random() * 2 - 1;
      z = random() * 2 - 1;
      tries += 1;
    } while (x * x + y * y + z * z > 1 && tries < 8);
    const falloff = Math.pow(random(), 0.72);
    const radius = 0.18 + falloff * 0.82;
    const offset = i * 3;
    positions[offset] = x * radius;
    positions[offset + 1] = y * radius * 0.94;
    positions[offset + 2] = z * radius;
    seeds[i] = random();
    sizes[i] = 7 + random() * 12;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('aSeed', new THREE.BufferAttribute(seeds, 1));
  geometry.setAttribute('aSize', new THREE.BufferAttribute(sizes, 1));
  geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 1.3);
  return geometry;
}

function glowMaterial(vertexShader, fragmentShader, uniforms) {
  return new THREE.ShaderMaterial({
    uniforms,
    vertexShader,
    fragmentShader,
    transparent: true,
    depthWrite: false,
    depthTest: false,
    blending: THREE.AdditiveBlending,
    toneMapped: false,
  });
}

export function createParticleOrb(camera) {
  const group = new THREE.Group();
  const camLocal = new THREE.Vector3();
  const colorA = new THREE.Color();
  const colorB = new THREE.Color();
  const uniforms = {
    uTime: { value: 0 },
    uMode: { value: 0 },
    uEnergy: { value: 0.12 },
    uResponse: { value: 0 },
    uCamPos: { value: new THREE.Vector3() },
    uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 1.75) },
    uColorA: { value: INDIGO.clone() },
    uColorB: { value: MAGENTA.clone() },
    uHot: { value: HOT.clone() },
  };

  const volume = new THREE.Mesh(
    new THREE.SphereGeometry(1.12, 48, 48),
    glowMaterial(volumeVertex, volumeFragment, uniforms),
  );
  volume.material.side = THREE.BackSide;
  volume.frustumCulled = false;

  const haze = new THREE.Mesh(
    new THREE.PlaneGeometry(2.55, 2.55),
    glowMaterial(discVertex, hazeFragment, uniforms),
  );
  haze.frustumCulled = false;

  const core = new THREE.Mesh(
    new THREE.PlaneGeometry(0.88, 0.88),
    glowMaterial(discVertex, coreFragment, uniforms),
  );
  core.frustumCulled = false;

  const dust = new THREE.Points(
    createDustGeometry(),
    glowMaterial(dustVertex, dustFragment, uniforms),
  );
  dust.frustumCulled = false;

  group.add(haze);
  group.add(volume);
  group.add(dust);
  group.add(core);

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const modeIndex = { idle: 0, listening: 1, thinking: 2, speaking: 3, alert: 4 };
  let responseEnergy = 0;

  function setPointer() {}
  function clearPointer() {}
  function triggerResponse() {
    responseEnergy = 1;
  }

  function update(delta, elapsed, mode, speechLevel = 0) {
    const motionScale = reducedMotion ? 0.28 : 1;
    const safeDelta = Math.min(delta, 0.05);
    const energy = THREE.MathUtils.clamp(speechLevel, 0, 1);
    responseEnergy = Math.max(0, responseEnergy - safeDelta * 0.7);

    colorA.copy(INDIGO);
    colorB.copy(MAGENTA);
    if (mode === 'listening') {
      colorA.lerp(VIOLET, 0.45);
      colorB.lerp(HOT, 0.18);
    } else if (mode === 'speaking') {
      colorA.lerp(VIOLET, 0.35);
      colorB.lerp(HOT, 0.32);
    } else if (mode === 'thinking') {
      colorA.lerp(new THREE.Color(0x4f46c8), 0.3);
    } else if (mode === 'alert') {
      colorA.lerp(new THREE.Color(0xf5c542), 0.28);
    }

    uniforms.uTime.value = elapsed * motionScale;
    uniforms.uMode.value = modeIndex[mode] ?? 0;
    uniforms.uEnergy.value = mode === 'speaking'
      ? Math.max(energy, 0.46 + Math.abs(Math.sin(elapsed * 7.5)) * 0.4)
      : mode === 'listening'
        ? 0.5 + Math.abs(Math.sin(elapsed * 2.15)) * 0.14
        : mode === 'thinking'
          ? 0.42
          : 0.3 + Math.abs(Math.sin(elapsed * 1.12)) * 0.08;
    uniforms.uResponse.value = responseEnergy;
    uniforms.uColorA.value.copy(colorA);
    uniforms.uColorB.value.copy(colorB);
    camLocal.copy(camera.position);
    group.worldToLocal(camLocal);
    uniforms.uCamPos.value.copy(camLocal);

    haze.quaternion.copy(camera.quaternion);
    core.quaternion.copy(camera.quaternion);
    const breath = Math.sin(elapsed * (mode === 'listening' ? 1.9 : mode === 'speaking' ? 2.45 : 1.05))
      * (mode === 'idle' ? 0.016 : 0.03);
    group.scale.setScalar(1.08 + breath + responseEnergy * 0.05);
  }

  return { group, update, setPointer, clearPointer, triggerResponse };
}
