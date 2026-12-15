/**
 * realtime_renderer.js — Bộ Xử Lý Đồ Họa Realtime, Bầu Trời Khí Quyển, Mặt Nước GPU & Hậu Kỳ Mượt 60 FPS
 * Dự án: DALAT_3D_SIMULATION
 * ============================================================================
 * Thiết kế thuần Three.js r128 (Zero-CDN dependency, 0ms shader recompile):
 *   1. Procedural Highland Sky Dome + Đĩa Mặt Trời / Tán xạ Mie + Sao đêm Đà Lạt (1 draw call, khớp tuyệt đối màu FogExp2)
 *   2. PBR Environment Reflection (PMREMGenerator IBL dùng MeshBasicMaterial vertexColors chuẩn RGBM16 r128, cache theo khí hậu)
 *   3. GPU Animated Water Surface (onBeforeCompile gợn sóng đa hướng + phản xạ Fresnel + lấp lánh nắng, chống NaN tuyệt đối)
 *   4. Stabilized Camera-Following Sun Shadows (bám theo tâm nhìn Camera có khóa lưới texel chống rung bóng,
 *      kết hợp cơ chế cache shadowMap thông minh giảm ~40% draw calls khi đứng yên)
 *   5. Hậu kỳ GPU siêu nhẹ (Quarter-Res Separable Bloom RGBA8 + Quầng nắng khí quyển + Vignette nhẹ, giữ nguyên pipeline sRGB)
 *   6. Bộ điều tốc Adaptive DPR tự động giữ khung hình mượt mà (Siêu mượt / Cân bằng / Realtime Ultra)
 */

(function (global) {
  'use strict';

  function ensureDalatValleyFogChunks() {
    if (!global.__DALAT_FOG_UNIFORMS__) {
      global.__DALAT_FOG_UNIFORMS__ = {
        uDalatFogSunDir: { value: new THREE.Vector3(0.5, 0.35, -0.4).normalize() },
        uDalatFogSunColor: { value: new THREE.Color('#FFE6BE') },
        uDalatMistStrength: { value: 0.55 },
      };
    }
    const fu = global.__DALAT_FOG_UNIFORMS__;
    if (THREE.UniformsLib && THREE.UniformsLib.fog) {
      THREE.UniformsLib.fog.uDalatFogSunDir = fu.uDalatFogSunDir;
      THREE.UniformsLib.fog.uDalatFogSunColor = fu.uDalatFogSunColor;
      THREE.UniformsLib.fog.uDalatMistStrength = fu.uDalatMistStrength;
    }
    if (THREE.ShaderLib) {
      ['basic', 'lambert', 'phong', 'standard', 'physical', 'toon', 'matcap', 'points', 'dashed', 'sprite'].forEach((k) => {
        if (THREE.ShaderLib[k] && THREE.ShaderLib[k].uniforms) {
          THREE.ShaderLib[k].uniforms.uDalatFogSunDir = fu.uDalatFogSunDir;
          THREE.ShaderLib[k].uniforms.uDalatFogSunColor = fu.uDalatFogSunColor;
          THREE.ShaderLib[k].uniforms.uDalatMistStrength = fu.uDalatMistStrength;
        }
      });
    }
    if (THREE.ShaderChunk && !THREE.ShaderChunk._dalatValleyFogInstalled) {
      THREE.ShaderChunk._dalatValleyFogInstalled = true;
      THREE.ShaderChunk.fog_pars_vertex = [
        '#ifdef USE_FOG',
        '  varying float fogDepth;',
        '  varying vec3 vDalatFogWorldPos;',
        '#endif',
      ].join('\n');

      THREE.ShaderChunk.fog_vertex = [
        '#ifdef USE_FOG',
        '  fogDepth = - mvPosition.z;',
        '  vDalatFogWorldPos = cameraPosition + vec3(',
        '    dot(viewMatrix[0].xyz, mvPosition.xyz),',
        '    dot(viewMatrix[1].xyz, mvPosition.xyz),',
        '    dot(viewMatrix[2].xyz, mvPosition.xyz)',
        '  );',
        '#endif',
      ].join('\n');

      THREE.ShaderChunk.fog_pars_fragment = [
        '#ifdef USE_FOG',
        '  uniform vec3 fogColor;',
        '  uniform vec3 uDalatFogSunDir;',
        '  uniform vec3 uDalatFogSunColor;',
        '  uniform float uDalatMistStrength;',
        '  varying float fogDepth;',
        '  varying vec3 vDalatFogWorldPos;',
        '  #ifdef FOG_EXP2',
        '    uniform float fogDensity;',
        '  #else',
        '    uniform float fogNear;',
        '    uniform float fogFar;',
        '  #endif',
        '#endif',
      ].join('\n');

      THREE.ShaderChunk.fog_fragment = [
        '#ifdef USE_FOG',
        '  float lakeMistBand = 0.0;',
        '  #ifdef FOG_EXP2',
        '    float effectiveDepth = max(0.0, fogDepth - 55.0);',
        '    float baseFog = 1.0 - exp( - fogDensity * fogDensity * effectiveDepth * effectiveDepth );',
        '    float nearClear = smoothstep(75.0, 290.0, fogDepth);',
        '    baseFog *= mix(0.28, 1.0, nearClear);',
        '    lakeMistBand = smoothstep(28.0, -10.0, vDalatFogWorldPos.y);',
        '    float ridgeMistBand = smoothstep(118.0, 18.0, vDalatFogWorldPos.y) * (1.0 - smoothstep(12.0, -6.0, vDalatFogWorldPos.y) * 0.35);',
        '    float distRamp = smoothstep(190.0, 1650.0, fogDepth);',
        '    float valleyExtra = (lakeMistBand * 0.72 + ridgeMistBand * 0.42) * distRamp * uDalatMistStrength * min(1.0, fogDensity * 5400.0);',
        '    float fogFactor = clamp(baseFog + valleyExtra * (1.0 - baseFog * 0.78), 0.0, 1.0);',
        '    float horizonFade = smoothstep(7800.0, 24500.0, fogDepth) * step(0.00001, fogDensity);',
        '    fogFactor = mix(fogFactor, 1.0, horizonFade);',
        '  #else',
        '    float fogFactor = smoothstep( fogNear, fogFar, fogDepth );',
        '  #endif',
        '  vec3 fogViewDir = normalize(vDalatFogWorldPos - cameraPosition);',
        '  float sunAlign = max(dot(fogViewDir, normalize(uDalatFogSunDir)), 0.0);',
        '  float mieMix = pow(sunAlign, 4.2) * 0.28 * smoothstep(240.0, 3200.0, fogDepth);',
        '  vec3 coolMistTint = fogColor * vec3(0.95, 0.99, 1.04);',
        '  vec3 layeredFogCol = mix(fogColor, coolMistTint, lakeMistBand * 0.38);',
        '  vec3 effectiveFogCol = mix(layeredFogCol, uDalatFogSunColor, clamp(mieMix, 0.0, 0.46));',
        '  gl_FragColor.rgb = mix( gl_FragColor.rgb, effectiveFogCol, fogFactor );',
        '#endif',
      ].join('\n');
    }
  }

  const QUALITY_PRESETS = {
    fast: {
      id: 'fast',
      label_vi: 'Siêu mượt',
      badge_vi: '⚡ Siêu mượt',
      desc_vi: 'Ưu tiên 60 FPS tối đa • Tắt bóng đổ & hậu kỳ nặng',
      minDpr: 0.75,
      maxDpr: 1.1,
      shadows: false,
      shadowMapSize: 512,
      shadowEveryFrame: false,
      shadowFrustumNearM: 1100,
      bloom: false,
      bloomStrength: 0.0,
      envReflection: false,
      waterQuality: 0.45,
      lodScale: 0.78,
      maxConcurrentStreams: 4,
    },
    balanced: {
      id: 'balanced',
      label_vi: 'Cân bằng',
      badge_vi: '✦ Realtime Cân bằng',
      desc_vi: 'PBR Sky IBL • Bóng mềm 2K • Hậu kỳ Bloom dịu GPU',
      minDpr: 0.9,
      maxDpr: 1.75,
      shadows: true,
      shadowMapSize: 2048,
      shadowEveryFrame: false,
      shadowFrustumNearM: 1020,
      bloom: true,
      bloomStrength: 0.16,
      envReflection: true,
      waterQuality: 1.0,
      lodScale: 1.05,
      maxConcurrentStreams: 6,
    },
    ultra: {
      id: 'ultra',
      label_vi: 'Realtime Ultra',
      badge_vi: '💎 Realtime Ultra',
      desc_vi: 'Bóng đổ nét 2K • Phản xạ PBR đầy đủ • Bloom & Tán xạ khí quyển',
      minDpr: 1.15,
      maxDpr: 2.0,
      shadows: true,
      shadowMapSize: 2048,
      shadowEveryFrame: false,
      shadowFrustumNearM: 920,
      bloom: true,
      bloomStrength: 0.28,
      envReflection: true,
      waterQuality: 1.35,
      lodScale: 1.2,
      maxConcurrentStreams: 6,
    },
  };

  const SKY_BASE_URL = './assets/sky';
  const SKY_TEXTURE_FILES = {
    morning: 'sky_morning.jpg',
    day: 'sky_day.jpg',
    sunset: 'sky_sunset.jpg',
    dusk: 'sky_dusk.jpg',
    night: 'sky_night.jpg',
  };

  // Bảng màu khí quyển cao nguyên chi tiết (đồng bộ ảnh bầu trời 360° Poly Haven CC0 + FogExp2)
  const CLIMATE_SKY_PALETTES = {
    early_mist: {
      skyId: 'morning',
      zenith: '#467BB8',
      horizon: '#C6DCEF',
      ground: '#344B3A',
      sunGlow: '#FFE6BE',
      skyTint: '#FFF6EB',
      skyExposure: 1.05,
      cloudColor: '#FFF4E6',
      cloudOpacity: 0.24,
      horizonHazeFactor: 0.48,
      starIntensity: 0.0,
      exposure: 1.04,
      bloomThreshold: 0.76,
      sunShaftStrength: 0.24,
      waterNightGlow: 0.08,
      waterReflectColor: '#FFE8C2',
      gradeTint: '#F6FAFF',
      gradeContrast: 1.09,
      gradeSaturation: 1.08,
    },
    highland_noon: {
      skyId: 'day',
      zenith: '#2567AF',
      horizon: '#B9D8F0',
      ground: '#3B5A3A',
      sunGlow: '#FFFDF4',
      skyTint: '#F5FAFF',
      skyExposure: 1.03,
      cloudColor: '#FFFFFF',
      cloudOpacity: 0.16,
      horizonHazeFactor: 0.40,
      starIntensity: 0.0,
      exposure: 0.98,
      bloomThreshold: 0.80,
      sunShaftStrength: 0.14,
      waterNightGlow: 0.0,
      waterReflectColor: '#FFFFFF',
      gradeTint: '#FFFDF9',
      gradeContrast: 1.09,
      gradeSaturation: 1.08,
    },
    sunset_lake: {
      skyId: 'sunset',
      zenith: '#333B6E',
      horizon: '#E39B7E',
      ground: '#3E2E37',
      sunGlow: '#FFA057',
      skyTint: '#FFE3CC',
      skyExposure: 1.04,
      cloudColor: '#FFC694',
      cloudOpacity: 0.24,
      horizonHazeFactor: 0.54,
      starIntensity: 0.14,
      exposure: 1.07,
      bloomThreshold: 0.62,
      sunShaftStrength: 0.32,
      waterNightGlow: 0.45,
      waterReflectColor: '#FFBA75',
      gradeTint: '#FFECD9',
      gradeContrast: 1.09,
      gradeSaturation: 1.08,
    },
    mountain_night: {
      skyId: 'night',
      zenith: '#050B18',
      horizon: '#101E38',
      ground: '#091220',
      sunGlow: '#8FB2E4',
      skyTint: '#9AB8E6',
      skyExposure: 0.74,
      cloudColor: '#374D75',
      cloudOpacity: 0.08,
      horizonHazeFactor: 0.60,
      starIntensity: 0.95,
      exposure: 1.22,
      bloomThreshold: 0.44,
      sunShaftStrength: 0.10,
      waterNightGlow: 1.0,
      waterReflectColor: '#FFC66E',
      gradeTint: '#E2ECFF',
      gradeContrast: 1.09,
      gradeSaturation: 1.06,
    },
  };

  const SKY_OVERRIDE_TUNING = {
    morning: { skyTint: '#FFF6EB', skyExposure: 1.07, cloudColor: '#FFF4E6', cloudOpacity: 0.22, starIntensity: 0.0 },
    day: { skyTint: '#F5FAFF', skyExposure: 1.05, cloudColor: '#FFFFFF', cloudOpacity: 0.16, starIntensity: 0.0 },
    sunset: { skyTint: '#FFE3CC', skyExposure: 1.04, cloudColor: '#FFC694', cloudOpacity: 0.24, starIntensity: 0.12 },
    dusk: { skyTint: '#F0D8EE', skyExposure: 1.04, cloudColor: '#E5B2D4', cloudOpacity: 0.22, starIntensity: 0.26 },
    night: { skyTint: '#9AB8E6', skyExposure: 0.68, cloudColor: '#374D75', cloudOpacity: 0.08, starIntensity: 0.95 },
  };

  const SKY_VERTEX_SHADER = [
    'varying vec3 vWorldDir;',
    'void main() {',
    '  vWorldDir = position;',
    '  vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);',
    '  gl_Position = projectionMatrix * mvPosition;',
    '}',
  ].join('\n');

  // Shader bầu trời 360° kết hợp ảnh Pure Sky Poly Haven CC0 + mây trôi cao nguyên + sương mù chân trời
  // Xuất trực tiếp không gian sRGB đồng bộ 100% với FogExp2 của Three.js r128, chống NaN tuyệt đối
  const SKY_FRAGMENT_SHADER = [
    'uniform sampler2D uSkyTexA;',
    'uniform sampler2D uSkyTexB;',
    'uniform float uSkyReadyA;',
    'uniform float uSkyReadyB;',
    'uniform float uSkyBlend;',
    'uniform float uSunAzimuth;',
    'uniform float uSkyDrift;',
    'uniform vec3 uSkyTint;',
    'uniform float uSkyExposure;',
    'uniform vec3 uZenithColor;',
    'uniform vec3 uHorizonColor;',
    'uniform vec3 uGroundColor;',
    'uniform vec3 uFogColor;',
    'uniform vec3 uSunDir;',
    'uniform vec3 uSunGlowColor;',
    'uniform vec3 uCloudColor;',
    'uniform float uCloudOpacity;',
    'uniform float uFogBlend;',
    'uniform float uHorizonHazeFactor;',
    'uniform float uStarIntensity;',
    'uniform float uTime;',
    'varying vec3 vWorldDir;',
    '',
    'const float PI = 3.14159265359;',
    'const float TWO_PI = 6.28318530718;',
    '',
    'float hash31(vec3 p) {',
    '  p = fract(p * 0.1031);',
    '  p += dot(p, p.yzx + 33.33);',
    '  return fract((p.x + p.y) * p.z);',
    '}',
    '',
    'float hash21(vec2 p) {',
    '  p = fract(p * vec2(123.34, 456.21));',
    '  p += dot(p, p + 45.32);',
    '  return fract(p.x * p.y);',
    '}',
    '',
    'float vnoise(vec2 p) {',
    '  vec2 i = floor(p);',
    '  vec2 f = fract(p);',
    '  vec2 u = f * f * (3.0 - 2.0 * f);',
    '  float a = hash21(i);',
    '  float b = hash21(i + vec2(1.0, 0.0));',
    '  float c = hash21(i + vec2(0.0, 1.0));',
    '  float d = hash21(i + vec2(1.0, 1.0));',
    '  return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);',
    '}',
    '',
    'float cloudFbm(vec2 p) {',
    '  float v = 0.0;',
    '  float a = 0.52;',
    '  mat2 rot = mat2(0.80, -0.60, 0.60, 0.80);',
    '  for (int i = 0; i < 3; i++) {',
    '    v += a * vnoise(p);',
    '    p = rot * p * 2.07 + vec2(13.1, 7.7);',
    '    a *= 0.48;',
    '  }',
    '  return v;',
    '}',
    '',
    'void main() {',
    '  vec3 dir = normalize(vWorldDir);',
    '  float y = dir.y;',
    '',
    '  // 1. Nền bầu trời khí quyển dự phòng (hiển thị tức thì trước khi ảnh 360° tải xong)',
    '  float upperT = pow(max(y, 0.0001), 0.55);',
    '  vec3 procSky = mix(uHorizonColor, uZenithColor, clamp(upperT, 0.0, 1.0));',
    '  if (y < 0.0) {',
    '    float downT = pow(clamp(-y * 3.0, 0.0001, 1.0), 0.65);',
    '    procSky = mix(uHorizonColor, uGroundColor, downT);',
    '  }',
    '',
    '  // 2. Lấy mẫu bầu trời ảnh thực tế 360° (căn chỉnh góc phương vị mặt trời khớp hướng nắng 3D)',
    '  float az = atan(dir.x, -dir.z);',
    '  float relAz = az - uSunAzimuth + uSkyDrift;',
    '  float eqU = fract(relAz / TWO_PI + 0.5);',
    '  float elev = asin(clamp(y, -1.0, 1.0));',
    '  float eqV = clamp(elev / PI + 0.504, 0.002, 0.998);',
    '  vec2 eqUv = vec2(eqU, eqV);',
    '',
    '  vec3 texColA = mix(procSky, texture2D(uSkyTexA, eqUv).rgb * uSkyTint * uSkyExposure, clamp(uSkyReadyA, 0.0, 1.0));',
    '  vec3 texColB = mix(procSky, texture2D(uSkyTexB, eqUv).rgb * uSkyTint * uSkyExposure, clamp(uSkyReadyB, 0.0, 1.0));',
    '  float hasPhoto = max(uSkyReadyA * (1.0 - uSkyBlend), uSkyReadyB * uSkyBlend);',
    '  vec3 skyCol = mix(texColA, texColB, clamp(uSkyBlend, 0.0, 1.0));',
    '',
    '  if (y < 0.0) {',
    '    float downBlend = smoothstep(0.0, -0.14, y);',
    '    skyCol = mix(skyCol, mix(uFogColor, uGroundColor, 0.45), downBlend);',
    '  }',
    '',
    '  // 3. Lớp mây cao nguyên trôi nhẹ theo thời gian thực để đại cảnh luôn sống động',
    '  vec3 sunDir = normalize(uSunDir);',
    '  float cosTheta = max(dot(dir, sunDir), 0.0001);',
    '  if (uCloudOpacity > 0.01 && y > 0.012) {',
    '    vec2 cloudPlane = dir.xz / (y + 0.24);',
    '    vec2 drift1 = vec2(uTime * 0.0075, uTime * 0.0032);',
    '    vec2 drift2 = vec2(-uTime * 0.0042, uTime * 0.0055);',
    '    float n1 = cloudFbm(cloudPlane * 0.48 + drift1);',
    '    float n2 = cloudFbm(cloudPlane * 0.92 + drift2);',
    '    float wispy = smoothstep(0.50, 0.82, n1 * 0.68 + n2 * 0.32);',
    '    float elevMask = smoothstep(0.012, 0.16, y) * (1.0 - smoothstep(0.75, 0.98, y) * 0.35);',
    '    float sunRim = 0.78 + 0.36 * pow(cosTheta, 3.5);',
    '    vec3 litCloud = min(vec3(1.0), uCloudColor * sunRim);',
    '    skyCol = mix(skyCol, litCloud, clamp(wispy * elevMask * uCloudOpacity, 0.0, 0.42));',
    '  }',
    '',
    '  // 4. Tán xạ khí quyển Mie & đĩa Mặt trời / Mặt trăng (hài hòa với ảnh bầu trời 360°)',
    '  float haloScale = mix(1.0, 0.46, clamp(hasPhoto, 0.0, 1.0));',
    '  float mieHalo = (pow(cosTheta, 6.0) * 0.18 + pow(cosTheta, 42.0) * 0.30) * haloScale;',
    '  float sunDisc = smoothstep(0.99935, 0.99985, cosTheta) * mix(0.95, 0.65, clamp(hasPhoto, 0.0, 1.0));',
    '  float aboveHorizon = smoothstep(-0.04, 0.05, y);',
    '  skyCol = min(vec3(1.0), skyCol + uSunGlowColor * (mieHalo + sunDisc) * aboveHorizon);',
    '',
    '  // 5. Sao đêm lấp lánh dạng điểm tròn sắc nét trên bầu trời phố núi Đà Lạt',
    '  if (uStarIntensity > 0.01 && y > 0.04) {',
    '    vec3 starGrid = dir * 210.0;',
    '    vec3 starCell = floor(starGrid);',
    '    vec3 starLocal = fract(starGrid) - 0.5;',
    '    float rnd = hash31(starCell);',
    '    if (rnd > 0.991) {',
    '      float core = smoothstep(0.22, 0.03, length(starLocal));',
    '      float twinkle = 0.60 + 0.40 * sin(uTime * 2.4 + rnd * 95.0);',
    '      float starFade = smoothstep(0.04, 0.30, y) * (1.0 - clamp(uFogBlend * 0.65, 0.0, 0.8));',
    '      skyCol = min(vec3(1.0), skyCol + vec3(0.88, 0.94, 1.0) * core * ((rnd - 0.991) * 95.0) * twinkle * uStarIntensity * starFade);',
    '    }',
    '  }',
    '',
    '  // 6. Dải sương mù thung lũng cao nguyên — tán xạ ấm hướng nắng, liền mạch tuyệt đối với đồi xa RING_2/3 & FogExp2',
    '  float fb = clamp(uFogBlend, 0.0, 1.0);',
    '  float baseMist = exp(-max(y, 0.0) * mix(26.0, 10.5, fb)) * fb * clamp(uHorizonHazeFactor * 1.35, 0.42, 0.98);',
    '  float horizonSeamAnchor = smoothstep(0.085, -0.015, y) * mix(0.45, 0.98, clamp(fb * 1.25, 0.0, 1.0)) * step(0.02, fb);',
    '  float horizonMist = max(baseMist, horizonSeamAnchor);',
    '  if (y < 0.0) {',
    '    horizonMist = max(horizonMist, smoothstep(0.0, -0.05, y) * 0.96);',
    '  }',
    '  vec3 valleyMistCol = mix(uFogColor, uSunGlowColor, pow(cosTheta, 4.2) * 0.28 * clamp(aboveHorizon, 0.0, 1.0));',
    '  skyCol = mix(skyCol, valleyMistCol, clamp(horizonMist, 0.0, 0.98));',
    '',
    '  gl_FragColor = vec4(clamp(skyCol, 0.0, 1.0), 1.0);',
    '}',
  ].join('\n');

  const POST_QUAD_VERTEX = [
    'varying vec2 vUv;',
    'void main() {',
    '  vUv = uv;',
    '  gl_Position = vec4(position.xy, 0.0, 1.0);',
    '}',
  ].join('\n');

  const BLOOM_PREFILTER_FRAGMENT = [
    'uniform sampler2D tDiffuse;',
    'uniform float uThreshold;',
    'uniform vec2 uTexelSize;',
    'uniform vec2 uSceneUvScale;',
    'varying vec2 vUv;',
    'float dlLuma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }',
    'vec3 karisSample(vec2 uv) {',
    '  vec3 c = max(texture2D(tDiffuse, uv).rgb, vec3(0.0));',
    '  return c / (1.0 + dlLuma(c) * 0.35);',
    '}',
    'void main() {',
    '  vec2 uvMin = uTexelSize * 0.5;',
    '  vec2 uvMax = max(uvMin, uSceneUvScale - uTexelSize * 0.5);',
    '  vec2 baseUv = clamp(vUv * uSceneUvScale, uvMin, uvMax);',
    '  vec3 c0 = karisSample(clamp(baseUv + vec2(-0.5, -0.5) * uTexelSize, uvMin, uvMax));',
    '  vec3 c1 = karisSample(clamp(baseUv + vec2( 0.5, -0.5) * uTexelSize, uvMin, uvMax));',
    '  vec3 c2 = karisSample(clamp(baseUv + vec2(-0.5,  0.5) * uTexelSize, uvMin, uvMax));',
    '  vec3 c3 = karisSample(clamp(baseUv + vec2( 0.5,  0.5) * uTexelSize, uvMin, uvMax));',
    '  vec3 col = 0.25 * (c0 + c1 + c2 + c3);',
    '  float lum = dlLuma(col);',
    '  float warmth = max(0.0, (col.r * 0.7 + col.g * 0.3) - col.b * 0.95);',
    '  float effectiveLum = lum + warmth * 0.24;',
    '  float knee = uThreshold * 0.36 + 0.001;',
    '  float soft = clamp(effectiveLum - uThreshold + knee, 0.0, 2.0 * knee);',
    '  soft = (soft * soft) / (4.0 * knee);',
    '  float contrib = max(soft, effectiveLum - uThreshold) / max(effectiveLum, 0.001);',
    '  gl_FragColor = vec4(clamp(col * clamp(contrib, 0.0, 2.2), 0.0, 4.0), 1.0);',
    '}',
  ].join('\n');

  const KAWASE_DOWN_FRAGMENT = [
    'uniform sampler2D tDiffuse;',
    'uniform vec2 uTexelSize;',
    'varying vec2 vUv;',
    'void main() {',
    '  vec2 h = uTexelSize;',
    '  vec3 sum = texture2D(tDiffuse, vUv).rgb * 4.0;',
    '  sum += texture2D(tDiffuse, vUv - h).rgb;',
    '  sum += texture2D(tDiffuse, vUv + vec2(h.x, -h.y)).rgb;',
    '  sum += texture2D(tDiffuse, vUv + vec2(-h.x, h.y)).rgb;',
    '  sum += texture2D(tDiffuse, vUv + h).rgb;',
    '  gl_FragColor = vec4(sum * 0.125, 1.0);',
    '}',
  ].join('\n');

  const KAWASE_UP_FRAGMENT = [
    'uniform sampler2D tDiffuse;',
    'uniform sampler2D tBase;',
    'uniform vec2 uTexelSize;',
    'uniform float uScatter;',
    'varying vec2 vUv;',
    'void main() {',
    '  vec2 d = uTexelSize * uScatter;',
    '  vec3 up = texture2D(tDiffuse, vUv + vec2(-d.x, -d.y)).rgb;',
    '  up += texture2D(tDiffuse, vUv + vec2(0.0, -d.y)).rgb * 2.0;',
    '  up += texture2D(tDiffuse, vUv + vec2(d.x, -d.y)).rgb;',
    '  up += texture2D(tDiffuse, vUv + vec2(-d.x, 0.0)).rgb * 2.0;',
    '  up += texture2D(tDiffuse, vUv).rgb * 4.0;',
    '  up += texture2D(tDiffuse, vUv + vec2(d.x, 0.0)).rgb * 2.0;',
    '  up += texture2D(tDiffuse, vUv + vec2(-d.x, d.y)).rgb;',
    '  up += texture2D(tDiffuse, vUv + vec2(0.0, d.y)).rgb * 2.0;',
    '  up += texture2D(tDiffuse, vUv + vec2(d.x, d.y)).rgb;',
    '  vec3 baseCol = texture2D(tBase, vUv).rgb;',
    '  gl_FragColor = vec4(baseCol + up * 0.0625, 1.0);',
    '}',
  ].join('\n');

  const COMPOSITE_FRAGMENT = [
    'uniform sampler2D tScene;',
    'uniform sampler2D tBloom;',
    'uniform sampler2D tDepth;',
    'uniform vec2 uInvScreenSize;',
    'uniform vec2 uSceneUvScale;',
    'uniform vec2 uCamNearFar;',
    'uniform float uFxaaEnabled;',
    'uniform float uSsaoStrength;',
    'uniform float uBloomStrength;',
    'uniform vec2 uSunScreenPos;',
    'uniform float uSunVisible;',
    'uniform vec3 uSunGlowColor;',
    'uniform float uAspect;',
    'uniform vec3 uGradeTint;',
    'uniform float uGradeContrast;',
    'uniform float uGradeSaturation;',
    'varying vec2 vUv;',
    '',
    'float dlLinearDepth(vec2 uv) {',
    '  float z = texture2D(tDepth, uv).r * 2.0 - 1.0;',
    '  float n = uCamNearFar.x;',
    '  float f = uCamNearFar.y;',
    '  return (2.0 * n * f) / max(0.001, f + n - z * (f - n));',
    '}',
    '',
    'float dlSampleSsao(vec2 uv, vec2 rcp, vec2 uvMin, vec2 uvMax) {',
    '  float rawZ = texture2D(tDepth, uv).r;',
    '  if (rawZ >= 0.9999) return 1.0;',
    '  float cDepth = dlLinearDepth(uv);',
    '  if (cDepth > 2200.0) return 1.0;',
    '  float distFade = 1.0 - smoothstep(580.0, 2150.0, cDepth);',
    '  if (distFade <= 0.01) return 1.0;',
    '  float ign = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));',
    '  float ang0 = ign * 6.2831853;',
    '  float radPx = clamp(280.0 / max(cDepth, 8.0), 2.8, 17.5);',
    '  float bias = clamp(cDepth * 0.0018, 0.025, 0.95);',
    '  float maxRange = clamp(cDepth * 0.068, 1.8, 15.0);',
    '  float occ = 0.0;',
    '  for (int i = 0; i < 12; i++) {',
    '    float fi = float(i);',
    '    float r = sqrt((fi + 0.5) / 12.0) * radPx;',
    '    float a = ang0 + fi * 2.3999632;',
    '    vec2 suv = clamp(uv + vec2(cos(a), sin(a)) * r * rcp, uvMin, uvMax);',
    '    float sDepth = dlLinearDepth(suv);',
    '    float diff = cDepth - sDepth;',
    '    float rangeCheck = smoothstep(0.0, 1.0, maxRange / max(abs(diff), 0.001));',
    '    occ += smoothstep(bias, bias + max(0.18, maxRange * 0.14), diff) * rangeCheck;',
    '  }',
    '  occ = clamp((occ / 12.0) * 1.18, 0.0, 0.92);',
    '  return 1.0 - occ * uSsaoStrength * distFade;',
    '}',
    '',
    'float fxaaLuma(vec3 rgb) {',
    '  return dot(rgb, vec3(0.299, 0.587, 0.114));',
    '}',
    '',
    'vec3 sampleFxaa(sampler2D tex, vec2 uv, vec2 rcp, vec2 uvMin, vec2 uvMax) {',
    '  vec3 rgbM = texture2D(tex, clamp(uv, uvMin, uvMax)).rgb;',
    '  if (uFxaaEnabled < 0.5) return rgbM;',
    '  vec3 rgbNW = texture2D(tex, clamp(uv + vec2(-1.0, -1.0) * rcp, uvMin, uvMax)).rgb;',
    '  vec3 rgbNE = texture2D(tex, clamp(uv + vec2( 1.0, -1.0) * rcp, uvMin, uvMax)).rgb;',
    '  vec3 rgbSW = texture2D(tex, clamp(uv + vec2(-1.0,  1.0) * rcp, uvMin, uvMax)).rgb;',
    '  vec3 rgbSE = texture2D(tex, clamp(uv + vec2( 1.0,  1.0) * rcp, uvMin, uvMax)).rgb;',
    '  float lumaNW = fxaaLuma(rgbNW);',
    '  float lumaNE = fxaaLuma(rgbNE);',
    '  float lumaSW = fxaaLuma(rgbSW);',
    '  float lumaSE = fxaaLuma(rgbSE);',
    '  float lumaM  = fxaaLuma(rgbM);',
    '  float lumaMin = min(lumaM, min(min(lumaNW, lumaNE), min(lumaSW, lumaSE)));',
    '  float lumaMax = max(lumaM, max(max(lumaNW, lumaNE), max(lumaSW, lumaSE)));',
    '  float range = lumaMax - lumaMin;',
    '  if (range < max(0.0312, lumaMax * 0.125)) return rgbM;',
    '  vec2 dir;',
    '  dir.x = -((lumaNW + lumaNE) - (lumaSW + lumaSE));',
    '  dir.y =  ((lumaNW + lumaSW) - (lumaNE + lumaSE));',
    '  float dirReduce = max((lumaNW + lumaNE + lumaSW + lumaSE) * 0.03125, 1.0 / 128.0);',
    '  float rcpDirMin = 1.0 / (min(abs(dir.x), abs(dir.y)) + dirReduce);',
    '  dir = clamp(dir * rcpDirMin, vec2(-6.0), vec2(6.0)) * rcp;',
    '  vec3 rgbA = 0.5 * (texture2D(tex, clamp(uv + dir * (1.0 / 3.0 - 0.5), uvMin, uvMax)).rgb + texture2D(tex, clamp(uv + dir * (2.0 / 3.0 - 0.5), uvMin, uvMax)).rgb);',
    '  vec3 rgbB = rgbA * 0.5 + 0.25 * (texture2D(tex, clamp(uv + dir * -0.5, uvMin, uvMax)).rgb + texture2D(tex, clamp(uv + dir * 0.5, uvMin, uvMax)).rgb);',
    '  float lumaB = fxaaLuma(rgbB);',
    '  if (lumaB < lumaMin || lumaB > lumaMax) return rgbA;',
    '  return rgbB;',
    '}',
    '',
    'void main() {',
    '  vec2 uvMin = uInvScreenSize * 0.5;',
    '  vec2 uvMax = max(uvMin, uSceneUvScale - uInvScreenSize * 0.5);',
    '  vec2 sceneUv = clamp(vUv * uSceneUvScale, uvMin, uvMax);',
    '  vec3 col = sampleFxaa(tScene, sceneUv, uInvScreenSize, uvMin, uvMax);',
    '  if (uSsaoStrength > 0.005) {',
    '    col *= dlSampleSsao(sceneUv, uInvScreenSize, uvMin, uvMax);',
    '  }',
    '  if (uBloomStrength > 0.001) {',
    '    vec3 bloom = texture2D(tBloom, vUv).rgb;',
    '    col += bloom * (uBloomStrength * 0.55) * (vec3(1.0) - clamp(col, 0.0, 1.0) * 0.35);',
    '  }',
    '',
    '  if (uSunVisible > 0.001) {',
    '    vec2 delta = vUv - uSunScreenPos;',
    '    delta.x *= uAspect;',
    '    float dist = length(delta);',
    '    float radialGlow = exp(-dist * 3.4) * 0.14 + exp(-dist * 9.5) * 0.09;',
    '    col += uSunGlowColor * radialGlow * uSunVisible * (vec3(1.0) - clamp(col, 0.0, 1.0) * 0.3);',
    '  }',
    '',
    '  // Shadow-preserving Filmic Color Grading & bảo toàn chi tiết xanh rừng thông Đà Lạt',
    '  col *= uGradeTint;',
    '  float lumG = dot(col, vec3(0.2126, 0.7152, 0.0722));',
    '  float greenExcess = clamp((col.g - max(col.r, col.b)) * 3.2, 0.0, 1.0);',
    '  float darkFoliageMask = (1.0 - smoothstep(0.08, 0.42, lumG)) * greenExcess;',
    '  float effectiveSat = mix(uGradeSaturation, min(uGradeSaturation, 1.01), darkFoliageMask * 0.72);',
    '  col = mix(vec3(lumG), col, effectiveSat);',
    '  float shadowLift = (1.0 - smoothstep(0.0, 0.24, lumG));',
    '  col += shadowLift * vec3(0.012, 0.014, 0.012);',
    '  vec3 cClamp = clamp(col, 0.0, 1.0);',
    '  vec3 sCurve = cClamp * cClamp * (3.0 - 2.0 * cClamp);',
    '  float curveMix = clamp((uGradeContrast - 1.0) * 1.48, 0.0, 0.25);',
    '  col = mix(col, sCurve, curveMix * smoothstep(0.06, 0.32, lumG));',
    '  float lumPost = dot(col, vec3(0.2126, 0.7152, 0.0722));',
    '  if (lumPost > 0.78) {',
    '    float excess = lumPost - 0.78;',
    '    float compressedLum = 0.78 + (excess / (1.0 + excess * 1.65));',
    '    col *= compressedLum / max(lumPost, 0.0001);',
    '  }',
    '',
    '  vec2 centered = vUv - 0.5;',
    '  float vig = 1.0 - dot(centered, centered) * 0.14;',
    '  col *= clamp(vig, 0.88, 1.0);',
    '',
    '  gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);',
    '}',
  ].join('\n');

  class DalatRealtimeRenderer {
    constructor(engine) {
      ensureDalatValleyFogChunks();
      this.engine = engine;
      this.renderer = engine.renderer;
      this.scene = engine.scene;
      this.camera = engine.camera;

      // Khóa cố định cấu hình toneMapping & sRGBEncoding để không bao giờ biên dịch lại shader khi đổi chế độ
      this.renderer.outputEncoding = THREE.sRGBEncoding;
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 1.06;

      this.qualityId = 'balanced';
      this.autoFps = true;
      this.bloomEnabled = true;
      this.shadowsEnabled = true;

      const nativeDpr = Math.min(window.devicePixelRatio || 1, 2.0);
      this.currentDpr = Math.min(nativeDpr, QUALITY_PRESETS.balanced.maxDpr);
      this._settledDpr = this.currentDpr;
      this._interactiveScale = 0.78;
      this._activeRenderScale = 1.0;
      this._isInteracting = false;
      this._lastInteractionAt = 0;
      this._settleDelayMs = 180;
      this._shadowPendingSettle = false;
      this._shadowUpdateCount = 0;
      this._lastShadowUpdateAt = 0;
      this.currentFps = 60;
      this._highFpsStreakSec = 0;
      this._lowFpsCooldownSec = 0;

      const waterNrmTex =
        (engine.pbrLibrary && engine.pbrLibrary.waterNormalMap) ||
        (() => {
          const dt = new THREE.DataTexture(new Uint8Array([128, 128, 255, 255]), 1, 1, THREE.RGBAFormat);
          dt.needsUpdate = true;
          return dt;
        })();

      // Shared uniforms cho toàn bộ mặt nước GLB & Fallback (cập nhật 1 lần/frame trên GPU)
      this.waterSharedUniforms = {
        uWaterTime: { value: 0.0 },
        uWaterSunDir: { value: new THREE.Vector3(0.4, 0.6, 0.5).normalize() },
        uWaterSunColor: { value: new THREE.Color(0xffe2b0) },
        uWaterSkyColor: { value: new THREE.Color(0xdce6ee) },
        uWaterQuality: { value: 1.0 },
        uWaterNightGlow: { value: 0.08 },
        uWaterReflectColor: { value: new THREE.Color(0xffc266) },
        uWaterNormalMap: { value: waterNrmTex },
      };

      this._lastShadowFocus = new THREE.Vector3(999999, 999999, 999999);
      this._shadowDirty = true;
      this._shadowFrameCounter = 0;
      this._shadowLightForward = new THREE.Vector3();
      this._shadowLightRight = new THREE.Vector3();
      this._shadowLightUp = new THREE.Vector3();
      this._shadowWorldUp = new THREE.Vector3(0, 1, 0);

      this._pmremGenerator = null;
      this._envCache = new Map();
      this._activeClimateId = 'early_mist';
      this._activeClimatePreset = null;
      this._skyOverride = 'auto';
      this._currentSkyId = 'morning';
      this._prevSkyId = 'morning';
      this._skyBlend = 1.0;
      this._skyBlendLocked = false;
      this._lastFrameTime = 0;
      this._currentSunShaftStrength = 0.2;

      this._skyTexLoader = new THREE.TextureLoader();
      this._skyTextures = new Map();
      this._skyLoaded = new Set();
      this._skyPlaceholderTex = new THREE.DataTexture(
        new Uint8Array([136, 174, 212, 255]),
        1,
        1,
        THREE.RGBAFormat
      );
      this._skyPlaceholderTex.needsUpdate = true;

      this._sceneRT = null;
      this._rtAllocCount = 0;
      this._bloomMips = [];
      this._bloomUpMips = [];
      this._lastSceneCalls = 0;
      this._lastSceneTriangles = 0;
      const glCtx = this.renderer.getContext();
      this._isWebGL2 = Boolean(this.renderer.capabilities && this.renderer.capabilities.isWebGL2);
      this._canHalfFloat = Boolean(
        this._isWebGL2 &&
          glCtx &&
          (glCtx.getExtension('EXT_color_buffer_half_float') ||
            glCtx.getExtension('EXT_color_buffer_float'))
      );
      this._useDepthTexture = Boolean(
        this._isWebGL2 && typeof THREE.DepthTexture === 'function'
      );
      this._depthProbeDone = false;
      this._fallbackDepthTex = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1, THREE.RGBAFormat);
      this._fallbackDepthTex.needsUpdate = true;
      this._postCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
      this._postQuadGeo = new THREE.PlaneGeometry(2, 2);
      this._sunProjVec = new THREE.Vector3();

      this._initSkyDome();
      this._initPostMaterials();
      this._initPmrem();
      this._allocateRenderTargets();
      this._preloadSkyTextures();
      this.applyQualityPreset('balanced');
    }

    _initSkyDome() {
      this.skyUniforms = {
        uSkyTexA: { value: this._skyPlaceholderTex },
        uSkyTexB: { value: this._skyPlaceholderTex },
        uSkyReadyA: { value: 0.0 },
        uSkyReadyB: { value: 0.0 },
        uSkyBlend: { value: 1.0 },
        uSunAzimuth: { value: 1.43 },
        uSkyDrift: { value: 0.0 },
        uSkyTint: { value: new THREE.Color('#FFF6EB') },
        uSkyExposure: { value: 1.07 },
        uZenithColor: { value: new THREE.Color('#628FBD') },
        uHorizonColor: { value: new THREE.Color('#DCE7F0') },
        uGroundColor: { value: new THREE.Color('#3D5443') },
        uFogColor: { value: new THREE.Color('#DCE6EE') },
        uSunDir: { value: new THREE.Vector3(0.5, 0.35, -0.4).normalize() },
        uSunGlowColor: { value: new THREE.Color('#FFE6BE') },
        uCloudColor: { value: new THREE.Color('#FFF4E6') },
        uCloudOpacity: { value: 0.22 },
        uFogBlend: { value: 0.65 },
        uHorizonHazeFactor: { value: 0.72 },
        uStarIntensity: { value: 0.0 },
        uTime: { value: 0.0 },
      };

      const skyGeo = new THREE.SphereGeometry(36000, 40, 24);
      const skyMat = new THREE.ShaderMaterial({
        uniforms: this.skyUniforms,
        vertexShader: SKY_VERTEX_SHADER,
        fragmentShader: SKY_FRAGMENT_SHADER,
        side: THREE.BackSide,
        depthWrite: false,
        fog: false,
      });

      this.skyDome = new THREE.Mesh(skyGeo, skyMat);
      this.skyDome.name = 'dalat_realtime_skydome';
      this.skyDome.frustumCulled = false;
      this.skyDome.renderOrder = -1000;
      this.scene.add(this.skyDome);
    }

    _preloadSkyTextures() {
      const initialId = SKY_TEXTURE_FILES[this._currentSkyId] ? this._currentSkyId : 'morning';
      this._ensureSkyTexture(initialId);
      const rest = ['morning', 'day', 'sunset', 'dusk', 'night'].filter((id) => id !== initialId);
      setTimeout(() => {
        let idx = 0;
        const loadNext = () => {
          if (idx >= rest.length) return;
          this._ensureSkyTexture(rest[idx++]);
          if (idx < rest.length) setTimeout(loadNext, 1200);
        };
        loadNext();
      }, 7000);
    }

    _ensureSkyTexture(skyId) {
      const id = SKY_TEXTURE_FILES[skyId] ? skyId : 'morning';
      if (this._skyTextures.has(id)) return this._skyTextures.get(id);

      const url = `${SKY_BASE_URL}/${SKY_TEXTURE_FILES[id]}`;
      const tex = this._skyTexLoader.load(
        url,
        (loadedTex) => {
          this._skyLoaded.add(id);
          loadedTex.needsUpdate = true;
          this._syncSkyTextureBindings();
          if (this._currentSkyId === id) {
            this._refreshEnvironmentBinding();
          }
        },
        undefined,
        (err) => {
          console.warn(`[RealtimeRenderer] Không nạp được ảnh bầu trời ${url}:`, err);
        }
      );
      // Tắt mipmap để tránh đường ghép dọc tại kinh độ atan2(0 <-> 2PI), luôn mượt 360°
      tex.generateMipmaps = false;
      tex.minFilter = THREE.LinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.wrapS = THREE.RepeatWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.encoding = THREE.sRGBEncoding;

      this._skyTextures.set(id, tex);
      return tex;
    }

    _syncSkyTextureBindings() {
      const texA = this._skyTextures.get(this._prevSkyId) || this._skyPlaceholderTex;
      const texB = this._skyTextures.get(this._currentSkyId) || this._skyPlaceholderTex;
      const readyA = this._skyLoaded.has(this._prevSkyId) ? 1.0 : 0.0;
      const readyB = this._skyLoaded.has(this._currentSkyId) ? 1.0 : 0.0;

      this.skyUniforms.uSkyTexA.value = readyA ? texA : this._skyPlaceholderTex;
      this.skyUniforms.uSkyTexB.value = readyB ? texB : this._skyPlaceholderTex;
      this.skyUniforms.uSkyReadyA.value = readyA;
      this.skyUniforms.uSkyReadyB.value = readyB;
    }

    _activateSkyId(targetSkyId, immediate) {
      const nextId = SKY_TEXTURE_FILES[targetSkyId] ? targetSkyId : 'morning';
      this._ensureSkyTexture(nextId);

      if (immediate || nextId === this._currentSkyId) {
        this._prevSkyId = nextId;
        this._currentSkyId = nextId;
        this._skyBlend = 1.0;
      } else {
        this._prevSkyId = this._currentSkyId;
        this._currentSkyId = nextId;
        this._skyBlend = 0.0;
      }
      this.skyUniforms.uSkyBlend.value = this._skyBlend;
      this._syncSkyTextureBindings();
    }

    setSkyOverride(skyMode) {
      const mode = skyMode && (skyMode === 'auto' || SKY_TEXTURE_FILES[skyMode]) ? skyMode : 'auto';
      this._skyOverride = mode;
      const pal = CLIMATE_SKY_PALETTES[this._activeClimateId] || CLIMATE_SKY_PALETTES.early_mist;
      const targetSkyId = mode === 'auto' ? pal.skyId || 'morning' : mode;
      this._skyBlendLocked = false;
      this._activateSkyId(targetSkyId, false);

      const tune = mode === 'auto' ? pal : SKY_OVERRIDE_TUNING[mode] || pal;
      this.skyUniforms.uSkyTint.value.set(tune.skyTint || '#FFFFFF');
      this.skyUniforms.uSkyExposure.value = tune.skyExposure != null ? tune.skyExposure : 1.05;
      this.skyUniforms.uCloudColor.value.set(tune.cloudColor || '#FFFFFF');
      this.skyUniforms.uCloudOpacity.value = tune.cloudOpacity != null ? tune.cloudOpacity : 0.18;
      this.skyUniforms.uStarIntensity.value =
        tune.starIntensity != null ? tune.starIntensity : pal.starIntensity;

      this._refreshEnvironmentBinding();
    }

    _initPmrem() {
      if (typeof THREE.PMREMGenerator !== 'function') return;
      try {
        this._pmremGenerator = new THREE.PMREMGenerator(this.renderer);
        if (typeof this._pmremGenerator.compileCubemapShader === 'function') {
          this._pmremGenerator.compileCubemapShader();
        }
      } catch (err) {
        console.warn('[RealtimeRenderer] PMREMGenerator không khả dụng:', err);
        this._pmremGenerator = null;
      }
    }

    _initPostMaterials() {
      this._prefilterScene = new THREE.Scene();
      this._prefilterMat = new THREE.ShaderMaterial({
        uniforms: {
          tDiffuse: { value: null },
          uThreshold: { value: 0.76 },
          uTexelSize: { value: new THREE.Vector2(1 / 512, 1 / 512) },
          uSceneUvScale: { value: new THREE.Vector2(1.0, 1.0) },
        },
        vertexShader: POST_QUAD_VERTEX,
        fragmentShader: BLOOM_PREFILTER_FRAGMENT,
        depthTest: false,
        depthWrite: false,
      });
      this._prefilterScene.add(new THREE.Mesh(this._postQuadGeo, this._prefilterMat));

      this._kawaseDownScene = new THREE.Scene();
      this._kawaseDownMat = new THREE.ShaderMaterial({
        uniforms: {
          tDiffuse: { value: null },
          uTexelSize: { value: new THREE.Vector2(1 / 512, 1 / 512) },
        },
        vertexShader: POST_QUAD_VERTEX,
        fragmentShader: KAWASE_DOWN_FRAGMENT,
        depthTest: false,
        depthWrite: false,
      });
      this._kawaseDownScene.add(new THREE.Mesh(this._postQuadGeo, this._kawaseDownMat));

      this._kawaseUpScene = new THREE.Scene();
      this._kawaseUpMat = new THREE.ShaderMaterial({
        uniforms: {
          tDiffuse: { value: null },
          tBase: { value: null },
          uTexelSize: { value: new THREE.Vector2(1 / 512, 1 / 512) },
          uScatter: { value: 1.0 },
        },
        vertexShader: POST_QUAD_VERTEX,
        fragmentShader: KAWASE_UP_FRAGMENT,
        depthTest: false,
        depthWrite: false,
      });
      this._kawaseUpScene.add(new THREE.Mesh(this._postQuadGeo, this._kawaseUpMat));

      this._compositeScene = new THREE.Scene();
      this._compositeMat = new THREE.ShaderMaterial({
        uniforms: {
          tScene: { value: null },
          tBloom: { value: null },
          tDepth: { value: this._fallbackDepthTex },
          uInvScreenSize: { value: new THREE.Vector2(1 / 1440, 1 / 900) },
          uSceneUvScale: { value: new THREE.Vector2(1.0, 1.0) },
          uCamNearFar: { value: new THREE.Vector2(1.0, 45000.0) },
          uFxaaEnabled: { value: 1.0 },
          uSsaoStrength: { value: 0.30 },
          uBloomStrength: { value: 0.28 },
          uSunScreenPos: { value: new THREE.Vector2(0.5, 0.5) },
          uSunVisible: { value: 0.0 },
          uSunGlowColor: { value: new THREE.Color('#FFE6BE') },
          uAspect: { value: window.innerWidth / Math.max(1, window.innerHeight) },
          uGradeTint: { value: new THREE.Color('#F4F9FF') },
          uGradeContrast: { value: 1.04 },
          uGradeSaturation: { value: 1.06 },
        },
        vertexShader: POST_QUAD_VERTEX,
        fragmentShader: COMPOSITE_FRAGMENT,
        depthTest: false,
        depthWrite: false,
      });
      this._compositeScene.add(new THREE.Mesh(this._postQuadGeo, this._compositeMat));
    }

    _allocateRenderTargets() {
      this._rtAllocCount = (this._rtAllocCount || 0) + 1;
      const allocDpr = this._settledDpr || this.currentDpr || 1.0;
      const w = Math.max(4, Math.floor(window.innerWidth * allocDpr));
      const h = Math.max(4, Math.floor(window.innerHeight * allocDpr));

      if (this._sceneRT) {
        if (this._sceneRT.depthTexture) this._sceneRT.depthTexture.dispose();
        this._sceneRT.dispose();
      }
      for (const rt of this._bloomMips) rt.dispose();
      for (const rt of this._bloomUpMips) rt.dispose();
      this._bloomMips = [];
      this._bloomUpMips = [];

      const rtType = this._canHalfFloat ? THREE.HalfFloatType : THREE.UnsignedByteType;
      const sceneParams = {
        minFilter: THREE.LinearFilter,
        magFilter: THREE.LinearFilter,
        format: THREE.RGBAFormat,
        type: rtType,
        encoding: THREE.sRGBEncoding,
        depthBuffer: true,
        stencilBuffer: false,
      };
      if (this._useDepthTexture) {
        const dt = new THREE.DepthTexture(w, h, THREE.UnsignedIntType);
        dt.format = THREE.DepthFormat;
        dt.minFilter = THREE.NearestFilter;
        dt.magFilter = THREE.NearestFilter;
        sceneParams.depthTexture = dt;
      }

      const canMsaa =
        this._isWebGL2 && typeof THREE.WebGLMultisampleRenderTarget === 'function';
      if (canMsaa) {
        const msaa = new THREE.WebGLMultisampleRenderTarget(w, h, sceneParams);
        msaa.samples = window.innerWidth <= 640 ? 2 : 4;
        this._sceneRT = msaa;
      } else {
        this._sceneRT = new THREE.WebGLRenderTarget(w, h, sceneParams);
      }

      const bloomType = this._canHalfFloat ? THREE.HalfFloatType : THREE.UnsignedByteType;
      const bloomParams = {
        minFilter: THREE.LinearFilter,
        magFilter: THREE.LinearFilter,
        format: THREE.RGBAFormat,
        type: bloomType,
        depthBuffer: false,
        stencilBuffer: false,
      };
      // 3 tầng mip Kawase: 1/2, 1/4, 1/8
      let mw = Math.max(2, Math.floor(w * 0.5));
      let mh = Math.max(2, Math.floor(h * 0.5));
      for (let i = 0; i < 3; i++) {
        this._bloomMips.push(new THREE.WebGLRenderTarget(mw, mh, bloomParams));
        if (i < 2) {
          this._bloomUpMips.push(new THREE.WebGLRenderTarget(mw, mh, bloomParams));
        }
        mw = Math.max(2, Math.floor(mw * 0.5));
        mh = Math.max(2, Math.floor(mh * 0.5));
      }

      this._prefilterMat.uniforms.uTexelSize.value.set(1.0 / w, 1.0 / h);
      this._prefilterMat.uniforms.uSceneUvScale.value.set(1.0, 1.0);
      this._compositeMat.uniforms.uInvScreenSize.value.set(1.0 / w, 1.0 / h);
      this._compositeMat.uniforms.uSceneUvScale.value.set(1.0, 1.0);
      this._compositeMat.uniforms.uAspect.value = window.innerWidth / Math.max(1, window.innerHeight);
    }

    /**
     * Nâng cấp vật liệu mặt nước (cả GLB thực tế lẫn Fallback) sang V7:
     * gợn sóng 3 lớp xoay góc phi trục, suy giảm pháp tuyến theo khoảng cách chống moiré,
     * Fresnel khí hậu & sắc độ xanh ngọc/xanh lục trầm tự nhiên
     */
    enhanceWaterMaterial(mat) {
      if (!mat) return;
      const mnCheck = String(mat.name || '').toLowerCase();
      if (
        (mat.userData && mat.userData.isWaterfallFoam) ||
        /waterfall|cascade_foam|cascade_water|plunge_foam|mat_foam_water_thac|curtain_plunge|foam_water/.test(
          mnCheck
        )
      ) {
        return this.enhanceWaterfallMaterial(mat);
      }
      if (mat.userData && mat.userData.dalatRealtimeWater) return;
      mat.userData = mat.userData || {};
      mat.userData.dalatRealtimeWater = true;
      mat.roughness = 0.12;
      mat.metalness = 0.22;
      mat.envMapIntensity = 1.25;
      // Triệt tiêu normalMap thẳng trục ở pass chuẩn để ngăn sọc moiré nền trước khi tính 3 lớp sóng V7
      if (mat.normalScale) {
        mat.normalScale.set(0.0, 0.0);
      } else {
        mat.normalScale = new THREE.Vector2(0.0, 0.0);
      }
      if (mat.opacity === undefined || mat.opacity >= 0.99) {
        mat.transparent = true;
        mat.depthWrite = true;
        mat.opacity = 0.92;
      }

      const shared = this.waterSharedUniforms;
      mat.customProgramCacheKey = function () {
        return 'dalat_realtime_water_v7';
      };

      mat.onBeforeCompile = function (shader) {
        const fu = global.__DALAT_FOG_UNIFORMS__;
        if (fu) {
          shader.uniforms.uDalatFogSunDir = fu.uDalatFogSunDir;
          shader.uniforms.uDalatFogSunColor = fu.uDalatFogSunColor;
          shader.uniforms.uDalatMistStrength = fu.uDalatMistStrength;
        }
        shader.uniforms.uWaterTime = shared.uWaterTime;
        shader.uniforms.uWaterSunDir = shared.uWaterSunDir;
        shader.uniforms.uWaterSunColor = shared.uWaterSunColor;
        shader.uniforms.uWaterSkyColor = shared.uWaterSkyColor;
        shader.uniforms.uWaterQuality = shared.uWaterQuality;
        shader.uniforms.uWaterNightGlow = shared.uWaterNightGlow;
        shader.uniforms.uWaterReflectColor = shared.uWaterReflectColor;
        shader.uniforms.uWaterNormalMap = shared.uWaterNormalMap;

        shader.vertexShader =
          [
            'uniform float uWaterTime;',
            'uniform float uWaterQuality;',
            'varying vec3 vDalatWaterWorldPos;',
          ].join('\n') +
          '\n' +
          shader.vertexShader.replace(
            '#include <project_vertex>',
            [
              'vec4 dalatWp0 = modelMatrix * vec4(transformed, 1.0);',
              'float dalatWave = sin(dalatWp0.x * 0.035 + uWaterTime * 1.35) * 0.045 + cos(dalatWp0.z * 0.042 - uWaterTime * 1.05) * 0.04;',
              'transformed.y += dalatWave * step(0.5, uWaterQuality);',
              '#include <project_vertex>',
              'vDalatWaterWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;',
            ].join('\n')
          );

        shader.fragmentShader =
          [
            'uniform float uWaterTime;',
            'uniform vec3 uWaterSunDir;',
            'uniform vec3 uWaterSunColor;',
            'uniform vec3 uWaterSkyColor;',
            'uniform float uWaterQuality;',
            'uniform float uWaterNightGlow;',
            'uniform vec3 uWaterReflectColor;',
            'uniform sampler2D uWaterNormalMap;',
            'varying vec3 vDalatWaterWorldPos;',
          ].join('\n') +
          '\n' +
          shader.fragmentShader.replace(
            '#include <tonemapping_fragment>',
            [
              'vec3 wToCam = cameraPosition - vDalatWaterWorldPos;',
              'float wCamDist = length(wToCam);',
              'vec3 wViewDir = wToCam / max(wCamDist, 0.001);',
              'vec2 wCoord = vDalatWaterWorldPos.xz;',
              'float nearRipMask = 1.0 - smoothstep(180.0, 450.0, wCamDist);',
              'float midRipMask = 1.0 - smoothstep(140.0, 380.0, wCamDist);',
              'float closeAtten = 1.0 - smoothstep(35.0, 210.0, wCamDist);',
              'float farSmooth = smoothstep(180.0, 900.0, wCamDist);',
              'vec2 rotCoordA = vec2(wCoord.x * 0.9336 + wCoord.y * 0.3584, -wCoord.x * 0.3584 + wCoord.y * 0.9336);',
              'vec2 uvA = rotCoordA * 0.0213 + vec2(uWaterTime * 0.011, uWaterTime * 0.007);',
              'vec3 nmA = texture2D(uWaterNormalMap, uvA).xyz * 2.0 - 1.0;',
              'vec2 rotCoordB = vec2(wCoord.x * 0.7986 - wCoord.y * 0.6018, wCoord.x * 0.6018 + wCoord.y * 0.7986);',
              'vec2 uvB = rotCoordB * 0.0471 + nmA.xy * (0.11 * midRipMask) - vec2(uWaterTime * 0.009, uWaterTime * 0.014);',
              'vec3 nmB = texture2D(uWaterNormalMap, uvB).xyz * 2.0 - 1.0;',
              'vec2 rotCoordC = vec2(wCoord.x * 0.3746 - wCoord.y * 0.9272, wCoord.x * 0.9272 + wCoord.y * 0.3746);',
              'vec2 uvC = rotCoordC * 0.1193 - nmB.xy * (0.08 * closeAtten) + vec2(uWaterTime * 0.016, -uWaterTime * 0.011);',
              'vec3 nmC = texture2D(uWaterNormalMap, uvC).xyz * 2.0 - 1.0;',
              'float qualClamp = clamp(uWaterQuality, 0.45, 1.35);',
              'float ripAmp = mix(0.006, 0.195, nearRipMask) * qualClamp;',
              'vec2 nmSum = nmA.xy * (0.65 + 0.35 * nearRipMask) + nmB.xy * (0.62 * midRipMask) + nmC.xy * (0.36 * closeAtten);',
              'vec3 wNormal = normalize(vec3(nmSum.x * ripAmp, 1.0, nmSum.y * ripAmp));',
              'float wNdotV = clamp(dot(wNormal, wViewDir), 0.0001, 1.0);',
              'float fresnelBase = clamp(1.0 - wNdotV, 0.0001, 1.0);',
              'float fresnel = 0.032 + 0.89 * pow(fresnelBase, 4.4);',
              'vec3 sDirW = normalize(uWaterSunDir);',
              'float sunElev = clamp(sDirW.y * 1.4, 0.0, 1.0);',
              'float nightMix = clamp(uWaterNightGlow, 0.0, 1.0);',
              'vec3 jadeShallow = vec3(0.052, 0.228, 0.218) * mix(1.0, 0.32, nightMix);',
              'vec3 shallowCol = mix(gl_FragColor.rgb * 0.62, jadeShallow, 0.66);',
              'vec3 deepCol = vec3(0.015, 0.088, 0.098) * mix(1.0, 0.34, nightMix);',
              'vec3 sunSubsurface = vec3(0.026, 0.145, 0.132) * (0.24 + 0.76 * pow(clamp(dot(-wViewDir, sDirW), 0.0, 1.0), 2.5)) * sunElev * (1.0 - nightMix * 0.85);',
              'vec3 bodyWaterCol = mix(deepCol, shallowCol, wNdotV) + sunSubsurface;',
              'vec3 skyHorizon = mix(uWaterSkyColor * 0.90, vec3(0.18, 0.36, 0.46) * mix(1.0, 0.30, nightMix), 0.16);',
              'vec3 pineShoreRefl = mix(vec3(0.038, 0.085, 0.064) * mix(1.0, 0.28, nightMix), skyHorizon, 0.56);',
              'vec3 reflCol = mix(skyHorizon, pineShoreRefl, smoothstep(0.08, 0.55, fresnelBase) * (1.0 - nightMix * 0.48));',
              'gl_FragColor.rgb = mix(bodyWaterCol, reflCol, clamp(0.12 + fresnel * 0.82, 0.0, 0.89));',
              'vec3 halfVec = normalize(sDirW + wViewDir);',
              'float specDot = max(dot(wNormal, halfVec), 0.0001);',
              'float duskSoft = mix(0.56, 1.0, smoothstep(0.12, 0.65, sunElev)) * (1.0 - nightMix * 0.65);',
              'float tightGlint = pow(specDot, mix(340.0, 96.0, farSmooth)) * mix(1.05, 0.26, farSmooth) * duskSoft;',
              'float softSheen = pow(specDot, mix(48.0, 18.0, farSmooth)) * mix(0.15, 0.06, farSmooth) * duskSoft;',
              'gl_FragColor.rgb += uWaterSunColor * (tightGlint + softSheen) * clamp(uWaterQuality, 0.4, 1.35);',
              'if (uWaterNightGlow > 0.01) {',
              '  float orgSparkle = clamp((nmA.x * nmB.y + nmC.x * 0.4 + 0.35) * 1.35, 0.0, 1.0);',
              '  float ripPath = pow(max(0.0, 0.5 + 0.5 * (nmA.y - nmB.x)), 2.2);',
              '  float shoreBand = smoothstep(0.04, 0.42, fresnelBase);',
              '  float nightFade = 1.0 - smoothstep(320.0, 2200.0, wCamDist);',
              '  float nightMask = uWaterNightGlow * (0.28 + 0.72 * shoreBand) * nightFade;',
              '  float sparkleGate = mix(0.18, 1.0, nearRipMask);',
              '  gl_FragColor.rgb += uWaterReflectColor * (0.06 + 0.24 * orgSparkle * ripPath * sparkleGate) * nightMask;',
              '}',
              'gl_FragColor.a = clamp(mix(0.85, 0.98, fresnel), 0.85, 0.98);',
              '#include <tonemapping_fragment>',
            ].join('\n')
          );
      };
      mat.needsUpdate = true;
    }

    /**
     * Nâng cấp vật liệu màn thác nước & bọt trắng tung trào chuyển động dọc GPU theo UV.y
     */
    enhanceWaterfallMaterial(mat) {
      if (!mat || (mat.userData && mat.userData.dalatRealtimeWaterfall)) return;
      mat.userData = mat.userData || {};
      mat.userData.dalatRealtimeWaterfall = true;
      mat.userData.dalatRealtimeWater = true;
      mat.userData.isWaterfallFoam = true;
      mat.transparent = true;
      mat.opacity = 0.96;
      mat.roughness = 0.18;
      mat.metalness = 0.06;
      mat.depthWrite = true;
      mat.side = THREE.DoubleSide;
      mat.envMapIntensity = 0.88;
      if (!mat.normalMap && this.waterSharedUniforms && this.waterSharedUniforms.uWaterNormalMap) {
        mat.normalMap = this.waterSharedUniforms.uWaterNormalMap.value;
      }

      const shared = this.waterSharedUniforms;
      mat.customProgramCacheKey = function () {
        return 'dalat_realtime_waterfall_v2';
      };

      mat.onBeforeCompile = function (shader) {
        const fu = global.__DALAT_FOG_UNIFORMS__;
        if (fu) {
          shader.uniforms.uDalatFogSunDir = fu.uDalatFogSunDir;
          shader.uniforms.uDalatFogSunColor = fu.uDalatFogSunColor;
          shader.uniforms.uDalatMistStrength = fu.uDalatMistStrength;
        }
        shader.uniforms.uWaterTime = shared.uWaterTime;
        shader.uniforms.uWaterSunDir = shared.uWaterSunDir;
        shader.uniforms.uWaterSunColor = shared.uWaterSunColor;
        shader.uniforms.uWaterSkyColor = shared.uWaterSkyColor;
        shader.uniforms.uWaterNightGlow = shared.uWaterNightGlow;
        shader.uniforms.uWaterNormalMap = shared.uWaterNormalMap;

        shader.vertexShader =
          [
            'uniform float uWaterTime;',
            'varying vec3 vDalatWaterWorldPos;',
            'varying vec2 vDalatWfUv;',
          ].join('\n') +
          '\n' +
          shader.vertexShader.replace(
            '#include <project_vertex>',
            [
              'vec4 wfWp0 = modelMatrix * vec4(transformed, 1.0);',
              '#ifdef USE_UV',
              '  vDalatWfUv = uv;',
              '#else',
              '  vDalatWfUv = vec2(wfWp0.x * 0.12 + wfWp0.z * 0.12, wfWp0.y * 0.16);',
              '#endif',
              'float wfPulse = sin(wfWp0.x * 0.25 + wfWp0.y * 0.35 + uWaterTime * 4.2) * 0.05;',
              'transformed.xz += vec2(wfPulse * 0.45, wfPulse * 0.45);',
              '#include <project_vertex>',
              'vDalatWaterWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;',
            ].join('\n')
          );

        shader.fragmentShader =
          [
            'uniform float uWaterTime;',
            'uniform vec3 uWaterSunDir;',
            'uniform vec3 uWaterSunColor;',
            'uniform vec3 uWaterSkyColor;',
            'uniform float uWaterNightGlow;',
            'uniform sampler2D uWaterNormalMap;',
            'varying vec3 vDalatWaterWorldPos;',
            'varying vec2 vDalatWfUv;',
          ].join('\n') +
          '\n' +
          shader.fragmentShader.replace(
            '#include <tonemapping_fragment>',
            [
              'vec2 wfUv = vDalatWfUv;',
              'vec2 flowUv1 = vec2(wfUv.x * 2.4 + vDalatWaterWorldPos.x * 0.04, wfUv.y * 1.45 + uWaterTime * 1.75);',
              'vec2 flowUv2 = vec2(wfUv.x * 4.1 + 0.37 - vDalatWaterWorldPos.z * 0.04, wfUv.y * 2.35 + uWaterTime * 2.65);',
              'vec2 flowUv3 = vec2(wfUv.x * 6.8 - 0.21, wfUv.y * 3.40 + uWaterTime * 3.45);',
              'vec3 fn1 = texture2D(uWaterNormalMap, flowUv1).xyz;',
              'vec3 fn2 = texture2D(uWaterNormalMap, flowUv2).xyz;',
              'vec3 fn3 = texture2D(uWaterNormalMap, flowUv3).xyz;',
              'float streakRaw = clamp(fn1.x * 0.46 + fn2.y * 0.36 + fn3.z * 0.18, 0.0, 1.0);',
              'float vUnit = fract(clamp(wfUv.y, -10.0, 10.0));',
              'float crestMask = smoothstep(0.76, 0.98, vUnit);',
              'float plungeMask = 1.0 - smoothstep(0.0, 0.28, vUnit);',
              'float churn = 0.5 + 0.5 * sin(wfUv.x * 18.0 + uWaterTime * 4.4) * cos(vDalatWaterWorldPos.y * 0.45 + uWaterTime * 3.1);',
              'float foamStreak = smoothstep(0.28, 0.76, streakRaw + 0.12 + crestMask * 0.22 + plungeMask * 0.28);',
              'float sprayMist = smoothstep(0.42, 0.90, churn) * (0.48 + 0.52 * plungeMask);',
              'vec3 aquaCol = mix(vec3(0.05, 0.22, 0.28), clamp(uWaterSkyColor * 0.45, 0.0, 1.0), 0.24);',
              'vec3 foamWhite = vec3(0.95, 0.985, 1.0);',
              'float foamBlend = clamp(foamStreak * 0.88 + sprayMist * 0.36 + plungeMask * 0.26, 0.0, 1.0);',
              'gl_FragColor.rgb = mix(aquaCol, foamWhite, foamBlend);',
              'if (uWaterNightGlow > 0.01) {',
              '  gl_FragColor.rgb += vec3(0.16, 0.26, 0.34) * uWaterNightGlow * (0.4 + 0.6 * foamStreak);',
              '}',
              'gl_FragColor.a = clamp(0.74 + foamBlend * 0.25, 0.72, 0.98);',
              '#include <tonemapping_fragment>',
            ].join('\n')
          );
      };
      mat.needsUpdate = true;
    }

    /**
     * Dựng PBR IBL Cubemap chuẩn RGBM16 của Three.js r128 từ bầu trời ảnh thực tế 360° (hoặc dự phòng vertexColors)
     */
    _getOrBuildClimateEnvMap(climateId, skyId, zenithHex, horizonHex, groundHex, sunDir, sunHex, tintHex) {
      if (!this._pmremGenerator) return null;
      const hasPhoto = Boolean(skyId && this._skyLoaded.has(skyId) && this._skyTextures.has(skyId));
      const cacheKey = hasPhoto ? `photo:${climateId}:${skyId}` : `proc:${climateId}`;
      if (this._envCache.has(cacheKey)) {
        return this._envCache.get(cacheKey).texture;
      }

      const envScene = new THREE.Scene();
      const sDir = sunDir.clone().normalize();
      let sphereGeo;
      let envMat;
      let sunMesh = null;

      if (hasPhoto) {
        const skyTex = this._skyTextures.get(skyId);
        sphereGeo = new THREE.SphereGeometry(40, 32, 20);
        const tintColor = new THREE.Color(tintHex || '#FFFFFF').convertSRGBToLinear();
        envMat = new THREE.MeshBasicMaterial({
          map: skyTex,
          color: tintColor,
          side: THREE.BackSide,
          depthWrite: false,
        });
        const envMesh = new THREE.Mesh(sphereGeo, envMat);
        const sunAz = Math.atan2(sDir.x, -sDir.z);
        envMesh.rotation.y = -sunAz + Math.PI * 0.5;
        envScene.add(envMesh);

        // Điểm nắng phản chiếu nhẹ giúp mặt hồ Xuân Hương và mái kính lấp lánh đồng bộ hướng nắng
        const sunGeo = new THREE.SphereGeometry(2.4, 10, 8);
        const sunMat = new THREE.MeshBasicMaterial({
          color: new THREE.Color(sunHex || '#FFE6BE').convertSRGBToLinear().multiplyScalar(1.6),
        });
        sunMesh = new THREE.Mesh(sunGeo, sunMat);
        sunMesh.position.copy(sDir).multiplyScalar(32);
        envScene.add(sunMesh);
      } else {
        sphereGeo = new THREE.SphereGeometry(40, 24, 16);
        const posAttr = sphereGeo.attributes.position;
        const colors = new Float32Array(posAttr.count * 3);

        const cZenith = new THREE.Color(zenithHex).convertSRGBToLinear();
        const cHorizon = new THREE.Color(horizonHex).convertSRGBToLinear();
        const cGround = new THREE.Color(groundHex).convertSRGBToLinear();
        const cSun = new THREE.Color(sunHex).convertSRGBToLinear();
        const tmpDir = new THREE.Vector3();
        const tmpCol = new THREE.Color();

        for (let i = 0; i < posAttr.count; i++) {
          tmpDir.set(posAttr.getX(i), posAttr.getY(i), posAttr.getZ(i)).normalize();
          const y = tmpDir.y;
          if (y >= 0) {
            tmpCol.copy(cHorizon).lerp(cZenith, Math.pow(y, 0.58));
          } else {
            tmpCol.copy(cHorizon).lerp(cGround, Math.min(1.0, Math.pow(-y * 2.2, 0.7)));
          }
          const sunDot = Math.max(0, tmpDir.dot(sDir));
          if (sunDot > 0.2 && y > -0.1) {
            const halo = Math.pow(sunDot, 8.0) * 0.45;
            tmpCol.r += cSun.r * halo;
            tmpCol.g += cSun.g * halo;
            tmpCol.b += cSun.b * halo;
          }
          colors[i * 3] = tmpCol.r;
          colors[i * 3 + 1] = tmpCol.g;
          colors[i * 3 + 2] = tmpCol.b;
        }

        sphereGeo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
        envMat = new THREE.MeshBasicMaterial({
          vertexColors: true,
          side: THREE.BackSide,
          depthWrite: false,
        });
        envScene.add(new THREE.Mesh(sphereGeo, envMat));
      }

      const pmremRT = this._pmremGenerator.fromScene(envScene, 0.04, 0.1, 100);
      sphereGeo.dispose();
      envMat.dispose();
      if (sunMesh) {
        sunMesh.geometry.dispose();
        sunMesh.material.dispose();
      }

      this._envCache.set(cacheKey, pmremRT);
      return pmremRT.texture;
    }

    syncClimate(preset, sunLightPos) {
      if (!preset) return;
      const isInitial = !this._activeClimatePreset;
      this._activeClimateId = preset.id || 'early_mist';
      this._activeClimatePreset = preset;
      const pal = CLIMATE_SKY_PALETTES[this._activeClimateId] || CLIMATE_SKY_PALETTES.early_mist;

      const sunDir = sunLightPos.clone().normalize();
      const sunAz = Math.atan2(sunDir.x, -sunDir.z);

      const targetSkyId = this._skyOverride === 'auto' ? pal.skyId || 'morning' : this._skyOverride;
      const tune =
        this._skyOverride === 'auto' ? pal : SKY_OVERRIDE_TUNING[this._skyOverride] || pal;

      this._skyBlendLocked = false;
      this._activateSkyId(targetSkyId, isInitial);

      this.skyUniforms.uSunAzimuth.value = sunAz;
      this.skyUniforms.uZenithColor.value.set(pal.zenith);
      this.skyUniforms.uHorizonColor.value.set(pal.horizon);
      this.skyUniforms.uGroundColor.value.set(pal.ground);
      this.skyUniforms.uFogColor.value.set(preset.fog_hex || pal.horizon);
      this.skyUniforms.uSunDir.value.copy(sunDir);
      this.skyUniforms.uSunGlowColor.value.set(pal.sunGlow);
      this.skyUniforms.uSkyTint.value.set(tune.skyTint || '#FFFFFF');
      this.skyUniforms.uSkyExposure.value = tune.skyExposure != null ? tune.skyExposure : 1.05;
      this.skyUniforms.uCloudColor.value.set(tune.cloudColor || '#FFFFFF');
      this.skyUniforms.uCloudOpacity.value = tune.cloudOpacity != null ? tune.cloudOpacity : 0.18;
      this.skyUniforms.uHorizonHazeFactor.value =
        pal.horizonHazeFactor != null ? pal.horizonHazeFactor : 0.62;
      this.skyUniforms.uStarIntensity.value =
        tune.starIntensity != null ? tune.starIntensity : pal.starIntensity;

      this.waterSharedUniforms.uWaterSunDir.value.copy(sunDir);
      this.waterSharedUniforms.uWaterSunColor.value.set(preset.sun_hex || pal.sunGlow);
      this.waterSharedUniforms.uWaterSkyColor.value.set(pal.horizon);
      this.waterSharedUniforms.uWaterNightGlow.value =
        pal.waterNightGlow != null ? pal.waterNightGlow : 0.0;
      this.waterSharedUniforms.uWaterReflectColor.value.set(pal.waterReflectColor || '#FFC266');

      this.renderer.toneMappingExposure = pal.exposure;
      this._prefilterMat.uniforms.uThreshold.value = pal.bloomThreshold;
      this._compositeMat.uniforms.uSunGlowColor.value.set(pal.sunGlow);
      this._compositeMat.uniforms.uGradeTint.value.set(pal.gradeTint || '#FFFFFF');
      this._compositeMat.uniforms.uGradeContrast.value = pal.gradeContrast != null ? pal.gradeContrast : 1.04;
      this._compositeMat.uniforms.uGradeSaturation.value = pal.gradeSaturation != null ? pal.gradeSaturation : 1.05;
      this._currentSunShaftStrength = pal.sunShaftStrength;

      const fu = global.__DALAT_FOG_UNIFORMS__;
      if (fu) {
        fu.uDalatFogSunDir.value.copy(sunDir);
        fu.uDalatFogSunColor.value.set(pal.sunGlow);
        const mistDefaults = { early_mist: 0.58, highland_noon: 0.14, sunset_lake: 0.48, mountain_night: 0.52 };
        fu.uDalatMistStrength.value = mistDefaults[this._activeClimateId] != null ? mistDefaults[this._activeClimateId] : 0.4;
      }

      this._refreshEnvironmentBinding(pal, sunDir, preset.sun_hex || pal.sunGlow);
      this.markShadowDirty();
    }

    syncSolarTime(preset, sunLightPos, hourFloat) {
      const h = Math.max(5.0, Math.min(23.0, Number(hourFloat) || 6.25));
      const sunDir = sunLightPos.clone().normalize();
      const sunAz = Math.atan2(sunDir.x, -sunDir.z);

      const stops = [
        { h: 5.0, pal: CLIMATE_SKY_PALETTES.mountain_night, sky: 'night' },
        { h: 6.25, pal: CLIMATE_SKY_PALETTES.early_mist, sky: 'morning' },
        { h: 11.5, pal: CLIMATE_SKY_PALETTES.highland_noon, sky: 'day' },
        { h: 17.5, pal: CLIMATE_SKY_PALETTES.sunset_lake, sky: 'sunset' },
        { h: 18.25, pal: CLIMATE_SKY_PALETTES.sunset_lake, sky: 'dusk' },
        { h: 20.0, pal: CLIMATE_SKY_PALETTES.mountain_night, sky: 'night' },
        { h: 23.0, pal: CLIMATE_SKY_PALETTES.mountain_night, sky: 'night' },
      ];
      let s0 = stops[0];
      let s1 = stops[stops.length - 1];
      for (let i = 0; i < stops.length - 1; i++) {
        if (h >= stops[i].h && h <= stops[i + 1].h) {
          s0 = stops[i];
          s1 = stops[i + 1];
          break;
        }
      }
      const t = THREE.MathUtils.clamp((h - s0.h) / Math.max(1e-4, s1.h - s0.h), 0.0, 1.0);
      const p0 = s0.pal;
      const p1 = s1.pal;

      const lerpCol = (c0, c1) => new THREE.Color(c0).lerp(new THREE.Color(c1), t);
      const cZenith = lerpCol(p0.zenith, p1.zenith);
      const cHorizon = lerpCol(p0.horizon, p1.horizon);
      const cGround = lerpCol(p0.ground, p1.ground);
      const cSunGlow = lerpCol(p0.sunGlow, p1.sunGlow);
      const cSkyTint = lerpCol(p0.skyTint, p1.skyTint);
      const cCloud = lerpCol(p0.cloudColor, p1.cloudColor);
      const cWaterRef = lerpCol(p0.waterReflectColor, p1.waterReflectColor);
      const cGradeTint = lerpCol(p0.gradeTint || '#FFFFFF', p1.gradeTint || '#FFFFFF');

      if (this._skyOverride === 'auto') {
        this._ensureSkyTexture(s0.sky);
        this._ensureSkyTexture(s1.sky);
        this._prevSkyId = s0.sky;
        this._currentSkyId = s1.sky;
        this._skyBlend = t;
        this._skyBlendLocked = true;
        this.skyUniforms.uSkyBlend.value = t;
        this._syncSkyTextureBindings();
      }

      this.skyUniforms.uSunAzimuth.value = sunAz;
      this.skyUniforms.uZenithColor.value.copy(cZenith);
      this.skyUniforms.uHorizonColor.value.copy(cHorizon);
      this.skyUniforms.uGroundColor.value.copy(cGround);
      this.skyUniforms.uFogColor.value.set((preset && preset.fog_hex) || `#${cHorizon.getHexString()}`);
      this.skyUniforms.uSunDir.value.copy(sunDir);
      this.skyUniforms.uSunGlowColor.value.copy(cSunGlow);
      this.skyUniforms.uSkyTint.value.copy(cSkyTint);
      this.skyUniforms.uSkyExposure.value = THREE.MathUtils.lerp(p0.skyExposure, p1.skyExposure, t);
      this.skyUniforms.uCloudColor.value.copy(cCloud);
      this.skyUniforms.uCloudOpacity.value = THREE.MathUtils.lerp(p0.cloudOpacity, p1.cloudOpacity, t);
      this.skyUniforms.uHorizonHazeFactor.value = THREE.MathUtils.lerp(p0.horizonHazeFactor, p1.horizonHazeFactor, t);
      this.skyUniforms.uStarIntensity.value = THREE.MathUtils.lerp(p0.starIntensity, p1.starIntensity, t);

      this.waterSharedUniforms.uWaterSunDir.value.copy(sunDir);
      this.waterSharedUniforms.uWaterSunColor.value.set((preset && preset.sun_hex) || `#${cSunGlow.getHexString()}`);
      this.waterSharedUniforms.uWaterSkyColor.value.copy(cHorizon);
      this.waterSharedUniforms.uWaterNightGlow.value = THREE.MathUtils.lerp(p0.waterNightGlow, p1.waterNightGlow, t);
      this.waterSharedUniforms.uWaterReflectColor.value.copy(cWaterRef);

      this.renderer.toneMappingExposure = THREE.MathUtils.lerp(p0.exposure, p1.exposure, t);
      this._prefilterMat.uniforms.uThreshold.value = THREE.MathUtils.lerp(p0.bloomThreshold, p1.bloomThreshold, t);
      this._compositeMat.uniforms.uSunGlowColor.value.copy(cSunGlow);
      this._compositeMat.uniforms.uGradeTint.value.copy(cGradeTint);
      this._compositeMat.uniforms.uGradeContrast.value = THREE.MathUtils.lerp(p0.gradeContrast || 1.04, p1.gradeContrast || 1.04, t);
      this._compositeMat.uniforms.uGradeSaturation.value = THREE.MathUtils.lerp(p0.gradeSaturation || 1.05, p1.gradeSaturation || 1.05, t);
      this._currentSunShaftStrength = THREE.MathUtils.lerp(p0.sunShaftStrength, p1.sunShaftStrength, t);

      const fu = global.__DALAT_FOG_UNIFORMS__;
      if (fu) {
        fu.uDalatFogSunDir.value.copy(sunDir);
        fu.uDalatFogSunColor.value.copy(cSunGlow);
        fu.uDalatMistStrength.value = preset && preset.mist_strength != null ? preset.mist_strength : 0.45;
      }

      this._activeClimateId = (preset && preset.id) || (t < 0.5 ? s0.sky : s1.sky);
      this._refreshEnvironmentBinding(t < 0.5 ? p0 : p1, sunDir, (preset && preset.sun_hex) || `#${cSunGlow.getHexString()}`);
      this.markShadowDirty();
    }

    _refreshEnvironmentBinding(palOverride, sunDirOverride, sunHexOverride) {
      const presetCfg = QUALITY_PRESETS[this.qualityId] || QUALITY_PRESETS.balanced;
      if (!presetCfg.envReflection || !this._pmremGenerator) {
        this.scene.environment = null;
        return;
      }
      const pal = palOverride || CLIMATE_SKY_PALETTES[this._activeClimateId] || CLIMATE_SKY_PALETTES.early_mist;
      const sunDir = sunDirOverride || this.skyUniforms.uSunDir.value;
      const sunHex = sunHexOverride || pal.sunGlow;
      const activeSkyId = this._currentSkyId || pal.skyId || 'morning';
      const tune =
        this._skyOverride === 'auto' ? pal : SKY_OVERRIDE_TUNING[this._skyOverride] || pal;
      this.scene.environment = this._getOrBuildClimateEnvMap(
        this._activeClimateId,
        activeSkyId,
        pal.zenith,
        pal.horizon,
        pal.ground,
        sunDir,
        sunHex,
        tune.skyTint || '#FFFFFF'
      );
    }

    syncFogVisuals(effectiveDensity, baseDensity, fogHex) {
      if (fogHex) {
        this.skyUniforms.uFogColor.value.set(fogHex);
      }
      if (effectiveDensity <= 0.000002) {
        this.skyUniforms.uFogBlend.value = 0.0;
      } else {
        const ratio = baseDensity > 0 ? effectiveDensity / baseDensity : 1.0;
        const norm = Math.min(1.0, Math.pow(effectiveDensity / 0.00065, 0.55) * Math.min(1.35, 0.65 + 0.35 * ratio));
        this.skyUniforms.uFogBlend.value = Math.max(0.08, Math.min(0.96, norm));
      }
    }

    applyQualityPreset(qualityId) {
      const cfg = QUALITY_PRESETS[qualityId] || QUALITY_PRESETS.balanced;
      this.qualityId = cfg.id;
      this.bloomEnabled = cfg.bloom;
      this.shadowsEnabled = cfg.shadows;

      const nativeDpr = Math.min(window.devicePixelRatio || 1, 2.0);
      this._settledDpr = Math.max(cfg.minDpr, Math.min(nativeDpr, cfg.maxDpr));
      this._activeRenderScale = this._isInteracting ? this._getInteractiveRenderScale() : 1.0;
      const targetDpr = this._isInteracting ? this._getInteractiveDpr() : this._settledDpr;
      this._applyPixelRatio(this._settledDpr, true);
      if (this._isInteracting) {
        this.currentDpr = targetDpr;
      }

      this.waterSharedUniforms.uWaterQuality.value = cfg.waterQuality;
      this._compositeMat.uniforms.uBloomStrength.value = this.bloomEnabled ? cfg.bloomStrength : 0.0;

      this._configureShadows(cfg);
      this._refreshEnvironmentBinding();

      if (this.engine.streamer && typeof this.engine.streamer.setQualityProfile === 'function') {
        this.engine.streamer.setQualityProfile(cfg);
      }
      this.markShadowDirty(true);
    }

    _getInteractiveDpr() {
      if (!this.autoFps) return this._settledDpr;
      if (this.qualityId === 'fast') return Math.min(this._settledDpr, 0.85);
      return Math.max(0.68, Math.min(1.25, this._settledDpr * this._interactiveScale));
    }

    _getInteractiveRenderScale() {
      if (!this.autoFps) return 1.0;
      const interactiveDpr = this._getInteractiveDpr();
      const baseDpr = Math.max(0.25, this._settledDpr || 1.0);
      return Math.max(0.62, Math.min(0.95, interactiveDpr / baseDpr));
    }

    notifyInteraction(activeDragging = false) {
      this._lastInteractionAt = performance.now();
      const prevInteracting = this._isInteracting;
      if (!this._isInteracting) {
        this._isInteracting = true;
        if (typeof document !== 'undefined' && document.body) {
          document.body.classList.add('is-interacting');
        }
      }
      if (this.autoFps) {
        this._activeRenderScale = this._getInteractiveRenderScale();
        const targetDpr = Math.round(this._getInteractiveDpr() * 100) / 100;
        const dprChanged = Math.abs(this.currentDpr - targetDpr) >= 0.01;
        this.currentDpr = targetDpr;
        const usePost = Boolean((this.bloomEnabled || this.qualityId !== 'fast') && this._sceneRT);
        if (!usePost && dprChanged) {
          this.renderer.setPixelRatio(targetDpr);
          this.renderer.setSize(window.innerWidth, window.innerHeight);
        }
        if ((!prevInteracting || dprChanged) && this.engine && typeof this.engine._syncRealtimeUi === 'function') {
          this.engine._syncRealtimeUi();
        }
      } else if (!prevInteracting) {
        this._activeRenderScale = 1.0;
        this.currentDpr = this._settledDpr;
      }
      return Boolean(activeDragging);
    }

    _exitInteractionState() {
      if (!this._isInteracting) return;
      this._isInteracting = false;
      this._activeRenderScale = 1.0;
      this.currentDpr = this._settledDpr;
      if (typeof document !== 'undefined' && document.body) {
        document.body.classList.remove('is-interacting');
      }
      if (this._sceneRT) {
        this._sceneRT.viewport.set(0, 0, this._sceneRT.width, this._sceneRT.height);
        this._sceneRT.scissor.set(0, 0, this._sceneRT.width, this._sceneRT.height);
        this._sceneRT.scissorTest = false;
      }
      if (this._prefilterMat && this._prefilterMat.uniforms && this._prefilterMat.uniforms.uSceneUvScale) {
        this._prefilterMat.uniforms.uSceneUvScale.value.set(1.0, 1.0);
      }
      if (this._compositeMat && this._compositeMat.uniforms && this._compositeMat.uniforms.uSceneUvScale) {
        this._compositeMat.uniforms.uSceneUvScale.value.set(1.0, 1.0);
      }
      if (Math.abs(this.renderer.getPixelRatio() - this._settledDpr) >= 0.02) {
        this.renderer.setPixelRatio(this._settledDpr);
        this.renderer.setSize(window.innerWidth, window.innerHeight);
      }
      if (this._shadowPendingSettle) {
        this.markShadowDirty(true);
      }
      if (this.engine && typeof this.engine._syncRealtimeUi === 'function') {
        this.engine._syncRealtimeUi();
      }
    }

    setForceSettled() {
      this._isInteracting = false;
      this._activeRenderScale = 1.0;
      this.currentDpr = this._settledDpr;
      if (typeof document !== 'undefined' && document.body) {
        document.body.classList.remove('is-interacting');
      }
      if (this._sceneRT) {
        this._sceneRT.viewport.set(0, 0, this._sceneRT.width, this._sceneRT.height);
        this._sceneRT.scissor.set(0, 0, this._sceneRT.width, this._sceneRT.height);
        this._sceneRT.scissorTest = false;
      }
      if (this._prefilterMat && this._prefilterMat.uniforms && this._prefilterMat.uniforms.uSceneUvScale) {
        this._prefilterMat.uniforms.uSceneUvScale.value.set(1.0, 1.0);
      }
      if (this._compositeMat && this._compositeMat.uniforms && this._compositeMat.uniforms.uSceneUvScale) {
        this._compositeMat.uniforms.uSceneUvScale.value.set(1.0, 1.0);
      }
      if (Math.abs(this.renderer.getPixelRatio() - this._settledDpr) >= 0.02) {
        this._applyPixelRatio(this._settledDpr, true);
      }
      this.markShadowDirty(true);
      if (this.engine && typeof this.engine._syncRealtimeUi === 'function') {
        this.engine._syncRealtimeUi();
      }
    }

    setAutoFps(enabled) {
      this.autoFps = Boolean(enabled);
      if (!this.autoFps) {
        const cfg = QUALITY_PRESETS[this.qualityId] || QUALITY_PRESETS.balanced;
        const nativeDpr = Math.min(window.devicePixelRatio || 1, 2.0);
        this._settledDpr = Math.max(cfg.minDpr, Math.min(nativeDpr, cfg.maxDpr));
        this._activeRenderScale = 1.0;
        this.currentDpr = this._settledDpr;
        if (this._sceneRT) {
          this._sceneRT.viewport.set(0, 0, this._sceneRT.width, this._sceneRT.height);
          this._sceneRT.scissor.set(0, 0, this._sceneRT.width, this._sceneRT.height);
          this._sceneRT.scissorTest = false;
        }
        if (this._prefilterMat && this._prefilterMat.uniforms && this._prefilterMat.uniforms.uSceneUvScale) {
          this._prefilterMat.uniforms.uSceneUvScale.value.set(1.0, 1.0);
        }
        if (this._compositeMat && this._compositeMat.uniforms && this._compositeMat.uniforms.uSceneUvScale) {
          this._compositeMat.uniforms.uSceneUvScale.value.set(1.0, 1.0);
        }
        this._applyPixelRatio(this.currentDpr);
      } else if (this._isInteracting) {
        this._activeRenderScale = this._getInteractiveRenderScale();
        this.currentDpr = Math.round(this._getInteractiveDpr() * 100) / 100;
      }
    }

    setBloomEnabled(enabled) {
      this.bloomEnabled = Boolean(enabled);
      const cfg = QUALITY_PRESETS[this.qualityId] || QUALITY_PRESETS.balanced;
      const strength = this.bloomEnabled ? (cfg.bloomStrength > 0 ? cfg.bloomStrength : 0.28) : 0.0;
      this._compositeMat.uniforms.uBloomStrength.value = strength;
    }

    setShadowsEnabled(enabled) {
      this.shadowsEnabled = Boolean(enabled);
      const cfg = QUALITY_PRESETS[this.qualityId] || QUALITY_PRESETS.balanced;
      this._configureShadows(cfg);
      this.markShadowDirty(true);
    }

    _configureShadows(cfg) {
      const sun = this.engine.sunLight;
      const enable = Boolean(this.shadowsEnabled);
      this.renderer.shadowMap.enabled = enable;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      this.renderer.shadowMap.autoUpdate = Boolean(enable && cfg.shadowEveryFrame);

      if (sun) {
        sun.castShadow = enable;
        sun.shadow.bias = -0.00028;
        sun.shadow.normalBias = 0.035;
        const desiredSize = cfg.shadowMapSize || 1024;
        if (
          enable &&
          (sun.shadow.mapSize.width !== desiredSize || sun.shadow.mapSize.height !== desiredSize)
        ) {
          sun.shadow.mapSize.width = desiredSize;
          sun.shadow.mapSize.height = desiredSize;
          if (sun.shadow.map) {
            sun.shadow.map.dispose();
            sun.shadow.map = null;
          }
        }
      }
      this.renderer.shadowMap.needsUpdate = enable;
    }

    markShadowDirty(forceImmediate = false) {
      if (this._isInteracting && !forceImmediate) {
        this._shadowPendingSettle = true;
        return;
      }
      this._shadowDirty = true;
      this._shadowPendingSettle = false;
      if (this.renderer.shadowMap.enabled) {
        this.renderer.shadowMap.needsUpdate = true;
      }
    }

    _applyPixelRatio(dpr, skipShadowDirty = false) {
      const clamped = Math.round(dpr * 20) / 20;
      this.currentDpr = clamped;
      this.renderer.setPixelRatio(clamped);
      this.renderer.setSize(window.innerWidth, window.innerHeight);
      this._allocateRenderTargets();
      if (!skipShadowDirty) {
        this.markShadowDirty();
      }
    }

    setActiveCamera(cam) {
      if (cam) {
        this.camera = cam;
        this.markShadowDirty();
      }
    }

    onResize() {
      this.renderer.setSize(window.innerWidth, window.innerHeight);
      this._allocateRenderTargets();
      this.markShadowDirty();
    }

    reportFpsSample(fps, windowSec) {
      this.currentFps = fps;
      if (!this.autoFps || this._isInteracting) return;

      const cfg = QUALITY_PRESETS[this.qualityId] || QUALITY_PRESETS.balanced;
      const nativeMax = Math.max(cfg.minDpr, Math.min(window.devicePixelRatio || 1, cfg.maxDpr));
      const initialStreaming = Boolean(
        this.engine.streamer &&
        (this.engine.streamer._activeStreams > 0 ||
          (this.engine.streamer._streamQueue && this.engine.streamer._streamQueue.length > 4))
      );

      if (this._lowFpsCooldownSec > 0) {
        this._lowFpsCooldownSec = Math.max(0, this._lowFpsCooldownSec - windowSec);
      }

      if (fps < 35 && !initialStreaming && this._settledDpr > cfg.minDpr + 0.04 && this._lowFpsCooldownSec <= 0) {
        const step = fps < 24 ? 0.2 : 0.12;
        const nextDpr = Math.max(cfg.minDpr, this._settledDpr - step);
        if (Math.abs(nextDpr - this._settledDpr) >= 0.05) {
          this._settledDpr = nextDpr;
          this._applyPixelRatio(nextDpr, true);
          this._lowFpsCooldownSec = 1.6;
          this._highFpsStreakSec = 0;
        }
      } else if (fps >= 48 && this._settledDpr < nativeMax - 0.04) {
        this._highFpsStreakSec += windowSec;
        if (this._highFpsStreakSec >= 1.5) {
          const nextDpr = Math.min(nativeMax, this._settledDpr + 0.2);
          if (Math.abs(nextDpr - this._settledDpr) >= 0.05) {
            this._settledDpr = nextDpr;
            this._applyPixelRatio(nextDpr, true);
          }
          this._highFpsStreakSec = 0;
        }
      } else {
        this._highFpsStreakSec = Math.max(0, this._highFpsStreakSec - windowSec * 0.5);
      }
    }

    _updateStabilizedSunShadows(sunOffsetVec) {
      const sun = this.engine.sunLight;
      if (!sun || !this.renderer.shadowMap.enabled) return;

      const presetCfg = QUALITY_PRESETS[this.qualityId] || QUALITY_PRESETS.balanced;
      const camPos = this.camera.position;
      const camDist = camPos.distanceTo(this.engine.target);
      const minSpan = this.qualityId === 'fast' ? 420 : 70;
      const maxSpan = presetCfg.shadowFrustumNearM || 880;
      const halfSpan = THREE.MathUtils.clamp(camDist * 0.72, minSpan, maxSpan);

      if (!sun.target.parent) {
        this.scene.add(sun.target);
      }

      const focusX = THREE.MathUtils.lerp(camPos.x, this.engine.target.x, 0.68);
      const focusZ = THREE.MathUtils.lerp(camPos.z, this.engine.target.z, 0.68);
      const focusY = this.engine.target.y;
      const mapSize = sun.shadow.mapSize.width || 1024;
      const worldTexel = (halfSpan * 2.0) / mapSize;
      const snapStep = Math.max(4.0, worldTexel * 16.0);

      // Snap tâm vùng bóng trong hệ trục trực chuẩn của hướng ánh sáng để triệt tiêu shadow shimmering
      this._shadowLightForward.copy(sunOffsetVec).normalize();
      this._shadowLightRight.crossVectors(this._shadowWorldUp, this._shadowLightForward);
      if (this._shadowLightRight.lengthSq() < 1e-6) {
        this._shadowLightRight.set(1, 0, 0);
      } else {
        this._shadowLightRight.normalize();
      }
      this._shadowLightUp.crossVectors(this._shadowLightForward, this._shadowLightRight).normalize();

      const rawDotR = focusX * this._shadowLightRight.x + focusY * this._shadowLightRight.y + focusZ * this._shadowLightRight.z;
      const rawDotU = focusX * this._shadowLightUp.x + focusY * this._shadowLightUp.y + focusZ * this._shadowLightUp.z;
      const rawDotF = focusX * this._shadowLightForward.x + focusY * this._shadowLightForward.y + focusZ * this._shadowLightForward.z;

      const sR = Math.round(rawDotR / snapStep) * snapStep;
      const sU = Math.round(rawDotU / snapStep) * snapStep;
      const snappedX =
        this._shadowLightRight.x * sR + this._shadowLightUp.x * sU + this._shadowLightForward.x * rawDotF;
      const snappedY =
        this._shadowLightRight.y * sR + this._shadowLightUp.y * sU + this._shadowLightForward.y * rawDotF;
      const snappedZ =
        this._shadowLightRight.z * sR + this._shadowLightUp.z * sU + this._shadowLightForward.z * rawDotF;

      const movedSq =
        (snappedX - this._lastShadowFocus.x) * (snappedX - this._lastShadowFocus.x) +
        (snappedZ - this._lastShadowFocus.z) * (snappedZ - this._lastShadowFocus.z) +
        (snappedY - this._lastShadowFocus.y) * (snappedY - this._lastShadowFocus.y);

      const farJump = movedSq > 2500 * 2500;
      const frustumChanged = Math.abs(sun.shadow.camera.right - halfSpan) > 28.0;

      if (
        this._isInteracting &&
        !this._shadowDirty &&
        (!farJump || performance.now() - (this._lastShadowUpdateAt || 0) < 1000)
      ) {
        if (movedSq > 0.25 || frustumChanged) {
          this._shadowPendingSettle = true;
        }
        return;
      }

      if (movedSq > 0.25 || frustumChanged || this._shadowDirty || this._shadowPendingSettle) {
        this._lastShadowFocus.set(snappedX, snappedY, snappedZ);
        sun.target.position.set(snappedX, snappedY, snappedZ);
        sun.target.updateMatrixWorld();
        sun.position.set(
          snappedX + sunOffsetVec.x,
          snappedY + sunOffsetVec.y,
          snappedZ + sunOffsetVec.z
        );

        sun.shadow.normalBias = THREE.MathUtils.clamp(worldTexel * 0.036, 0.014, 0.068);
        sun.shadow.bias = -THREE.MathUtils.clamp(0.00014 + worldTexel * 0.00016, 0.00016, 0.00042);

        if (frustumChanged) {
          sun.shadow.camera.left = -halfSpan;
          sun.shadow.camera.right = halfSpan;
          sun.shadow.camera.top = halfSpan;
          sun.shadow.camera.bottom = -halfSpan;
          sun.shadow.camera.updateProjectionMatrix();
        }

        this.renderer.shadowMap.needsUpdate = true;
        this._shadowUpdateCount = (this._shadowUpdateCount || 0) + 1;
        this._lastShadowUpdateAt = performance.now();
        this._shadowDirty = false;
        this._shadowPendingSettle = false;
      }
    }

    renderFrame(elapsed, sunOffsetVec) {
      const dt = Math.min(0.1, Math.max(0.0, elapsed - (this._lastFrameTime || 0)));
      this._lastFrameTime = elapsed;

      if (this._isInteracting) {
        const stillActive =
          this.engine &&
          typeof this.engine.isPointerInteracting === 'function' &&
          this.engine.isPointerInteracting();
        if (!stillActive && performance.now() - this._lastInteractionAt >= this._settleDelayMs) {
          this._exitInteractionState();
        }
      }

      if (!this._skyBlendLocked && this._skyBlend < 1.0) {
        this._skyBlend = Math.min(1.0, this._skyBlend + dt * 1.85);
        this.skyUniforms.uSkyBlend.value = this._skyBlend;
      }

      this.skyDome.position.copy(this.camera.position);
      this.skyUniforms.uTime.value = elapsed;
      this.skyUniforms.uSkyDrift.value = elapsed * 0.0012;
      this.waterSharedUniforms.uWaterTime.value = elapsed;

      if (sunOffsetVec) {
        this._updateStabilizedSunShadows(sunOffsetVec);
      }

      const usePost = Boolean((this.bloomEnabled || this.qualityId !== 'fast') && this._sceneRT);
      const scale = this._isInteracting ? (this._activeRenderScale || 1.0) : 1.0;
      if (!usePost) {
        this.renderer.setRenderTarget(null);
        this.renderer.render(this.scene, this.camera);
        this._lastSceneCalls = this.renderer.info.render.calls;
        this._lastSceneTriangles = this.renderer.info.render.triangles;
        return;
      }

      // 1. Vẽ cảnh 3D vào _sceneRT (MSAA 4x + HDR HalfFloat + sRGBEncoding => 0ms shader recompile, zero-realloc scaling)
      const rw = Math.max(4, this._sceneRT.width);
      const rh = Math.max(4, this._sceneRT.height);
      const sw = scale < 0.995 ? Math.max(4, Math.floor(rw * scale)) : rw;
      const sh = scale < 0.995 ? Math.max(4, Math.floor(rh * scale)) : rh;
      this._sceneRT.viewport.set(0, 0, sw, sh);
      this._sceneRT.scissor.set(0, 0, sw, sh);
      this._sceneRT.scissorTest = sw < rw || sh < rh;
      const uvScaleX = sw / rw;
      const uvScaleY = sh / rh;
      if (this._prefilterMat && this._prefilterMat.uniforms && this._prefilterMat.uniforms.uSceneUvScale) {
        this._prefilterMat.uniforms.uSceneUvScale.value.set(uvScaleX, uvScaleY);
      }
      if (this._compositeMat && this._compositeMat.uniforms && this._compositeMat.uniforms.uSceneUvScale) {
        this._compositeMat.uniforms.uSceneUvScale.value.set(uvScaleX, uvScaleY);
      }

      this.renderer.setRenderTarget(this._sceneRT);
      this.renderer.clear();
      this.renderer.render(this.scene, this.camera);
      this._lastSceneCalls = this.renderer.info.render.calls;
      this._lastSceneTriangles = this.renderer.info.render.triangles;

      // 2. Multi-mip Dual Kawase Bloom (rút gọn 1 pass prefilter lúc đang tương tác, đủ 5 pass khi dừng)
      let bloomOutTex = this._bloomMips[0].texture;
      if (this.bloomEnabled && this._bloomMips.length >= 3) {
        this._prefilterMat.uniforms.tDiffuse.value = this._sceneRT.texture;
        this.renderer.setRenderTarget(this._bloomMips[0]);
        this.renderer.render(this._prefilterScene, this._postCamera);

        if (!this._isInteracting) {
          for (let i = 1; i < this._bloomMips.length; i++) {
            const src = this._bloomMips[i - 1];
            const dst = this._bloomMips[i];
            this._kawaseDownMat.uniforms.tDiffuse.value = src.texture;
            this._kawaseDownMat.uniforms.uTexelSize.value.set(1.0 / src.width, 1.0 / src.height);
            this.renderer.setRenderTarget(dst);
            this.renderer.render(this._kawaseDownScene, this._postCamera);
          }

          const scatterVal = this.qualityId === 'ultra' ? 1.25 : 0.95;
          this._kawaseUpMat.uniforms.uScatter.value = scatterVal;

          // Upsample 1/8 -> 1/4
          this._kawaseUpMat.uniforms.tDiffuse.value = this._bloomMips[2].texture;
          this._kawaseUpMat.uniforms.tBase.value = this._bloomMips[1].texture;
          this._kawaseUpMat.uniforms.uTexelSize.value.set(1.0 / this._bloomMips[2].width, 1.0 / this._bloomMips[2].height);
          this.renderer.setRenderTarget(this._bloomUpMips[1]);
          this.renderer.render(this._kawaseUpScene, this._postCamera);

          // Upsample 1/4 -> 1/2
          this._kawaseUpMat.uniforms.tDiffuse.value = this._bloomUpMips[1].texture;
          this._kawaseUpMat.uniforms.tBase.value = this._bloomMips[0].texture;
          this._kawaseUpMat.uniforms.uTexelSize.value.set(1.0 / this._bloomUpMips[1].width, 1.0 / this._bloomUpMips[1].height);
          this.renderer.setRenderTarget(this._bloomUpMips[0]);
          this.renderer.render(this._kawaseUpScene, this._postCamera);

          bloomOutTex = this._bloomUpMips[0].texture;
        }
      }

      // 3. Tính vị trí Mặt trời trên màn hình cho quầng nắng khí quyển nhẹ
      const sunDir = this.skyUniforms.uSunDir.value;
      this._sunProjVec.copy(this.camera.position).addScaledVector(sunDir, 10000.0);
      const camForward = this._sunCheckDir || (this._sunCheckDir = new THREE.Vector3());
      this.camera.getWorldDirection(camForward);
      const facingSun = Math.max(0.0, camForward.dot(sunDir));
      this._sunProjVec.project(this.camera);

      const sunUvX = this._sunProjVec.x * 0.5 + 0.5;
      const sunUvY = this._sunProjVec.y * 0.5 + 0.5;
      this._compositeMat.uniforms.uSunScreenPos.value.set(sunUvX, sunUvY);
      this._compositeMat.uniforms.uSunVisible.value =
        facingSun > 0.15 ? Math.pow(facingSun, 2.2) * this._currentSunShaftStrength : 0.0;
      this._compositeMat.uniforms.uFxaaEnabled.value = this.qualityId === 'fast' ? 0.0 : 1.0;

      const hasDepth = Boolean(this._useDepthTexture && this._sceneRT && this._sceneRT.depthTexture);
      const allowSsao = !this._isInteracting && hasDepth && this.qualityId !== 'fast' && this.currentFps >= 40;
      this._compositeMat.uniforms.tDepth.value = hasDepth ? this._sceneRT.depthTexture : this._fallbackDepthTex;
      this._compositeMat.uniforms.uCamNearFar.value.set(this.camera.near || 1.0, this.camera.far || 45000.0);
      this._compositeMat.uniforms.uSsaoStrength.value = allowSsao
        ? (this.qualityId === 'ultra' ? 0.38 : 0.30)
        : 0.0;

      // 4. Ghép ảnh cuối (FXAA 3.11 + SSAO Lite + Dual Kawase Bloom + Filmic Color Grading) ra màn hình
      this._compositeMat.uniforms.tScene.value = this._sceneRT.texture;
      this._compositeMat.uniforms.tBloom.value = bloomOutTex;
      this.renderer.setRenderTarget(null);
      this.renderer.render(this._compositeScene, this._postCamera);

      if (!this._depthProbeDone && hasDepth) {
        this._depthProbeDone = true;
        const glCtx = this.renderer.getContext();
        if (glCtx && glCtx.getError() !== 0) {
          console.warn('[RealtimeRenderer] DepthTexture MSAA blit không được hỗ trợ trên driver này -> tự động tắt SSAO.');
          this._useDepthTexture = false;
          this._compositeMat.uniforms.uSsaoStrength.value = 0.0;
          this._compositeMat.uniforms.tDepth.value = this._fallbackDepthTex;
          this._allocateRenderTargets();
        }
      }
    }

    getStatusSummary() {
      const cfg = QUALITY_PRESETS[this.qualityId] || QUALITY_PRESETS.balanced;
      return {
        qualityId: this.qualityId,
        label_vi: cfg.label_vi,
        badge_vi: cfg.badge_vi,
        desc_vi: cfg.desc_vi,
        dpr: this.currentDpr,
        fps: this.currentFps,
        autoFps: this.autoFps,
        bloomEnabled: Boolean(this.bloomEnabled && this._sceneRT),
        shadowsEnabled: this.shadowsEnabled,
      };
    }
  }

  global.QUALITY_PRESETS = QUALITY_PRESETS;
  global.DalatRealtimeRenderer = DalatRealtimeRenderer;
})(window);
