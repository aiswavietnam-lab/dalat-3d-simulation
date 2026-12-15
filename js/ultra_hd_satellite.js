/**
 * ultra_hd_satellite.js — Bộ Tăng Nét Ảnh Vệ Tinh Thời Gian Thực Chuẩn Web Mercator Z18/Z19/Z20
 * Dự án: DALAT_3D_SIMULATION
 * ============================================================================
 * Phối hợp song song 2 tầng độ nét:
 *   1. Tầng nền tĩnh đã nhúng sẵn trong GLB (Google Satellite 4096px T_E00_N00 & 2048px RING_0/1).
 *   2. Tầng kính hiển vi động GPU (file này): Khi người dùng phóng to / hạ thấp góc nhìn xuống gần
 *      bất kỳ khu vực nào trong phạm vi 60x60km, tự động tải cửa sổ 8x8 ô ảnh vệ tinh Google Satellite
 *      gốc độ phân giải tối đa (Z18 = 0.58m/px, Z19 = 0.29m/px, Z20 = 0.146m/px), ghép lên
 *      CanvasTexture 2048x2048 bật lọc Anisotropic 16x và trộn mượt trực tiếp trong fragment shader
 *      địa hình (onBeforeCompile) mà KHÔNG gây Z-fighting hay tốn thêm VRAM hàng trăm MB.
 *   - Tự động giữ nguyên ảnh nền tĩnh nếu trình duyệt ngoại tuyến hoặc bị chặn mạng.
 */
(function (global) {
  'use strict';

  const LAT0 = 11.940419;
  const LON0 = 108.445259;
  const MLAT = 111319.49;
  const MLON = 108911.0;

  const GRID_TILES = 8; // 8 x 8 = 64 ô x 256px = 2048 x 2048 px (Power-of-Two chuẩn WebGL + Mipmap)
  const TILE_PX = 256;
  const CANVAS_PX = GRID_TILES * TILE_PX;

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function worldXZToLatLon(worldX, worldZ) {
    return {
      lat: LAT0 - worldZ / MLAT,
      lon: LON0 + worldX / MLON,
    };
  }

  function latLonToTileFloat(lat, lon, zoom) {
    const n = Math.pow(2, zoom);
    const xt = ((lon + 180.0) / 360.0) * n;
    const lr = (clamp(lat, -85.05, 85.05) * Math.PI) / 180.0;
    const yt = (1.0 - Math.log(Math.tan(lr) + 1.0 / Math.cos(lr)) / Math.PI) * 0.5 * n;
    return { xt, yt, n };
  }

  function tileYToLat(ty, n) {
    const k = Math.PI * (1.0 - (2.0 * ty) / n);
    return (Math.atan(0.5 * (Math.exp(k) - Math.exp(-k))) * 180.0) / Math.PI;
  }

  function tileBoundsWorldXZ(txMin, tyMin, zoom) {
    const n = Math.pow(2, zoom);
    const westLon = (txMin / n) * 360.0 - 180.0;
    const eastLon = ((txMin + GRID_TILES) / n) * 360.0 - 180.0;
    const northLat = tileYToLat(tyMin, n);
    const southLat = tileYToLat(tyMin + GRID_TILES, n);

    const westX = (westLon - LON0) * MLON;
    const eastX = (eastLon - LON0) * MLON;
    const northZ = -(northLat - LAT0) * MLAT;
    const southZ = -(southLat - LAT0) * MLAT;

    return {
      centerX: 0.5 * (westX + eastX),
      centerZ: 0.5 * (northZ + southZ),
      invSpanX: 1.0 / Math.max(1e-3, eastX - westX),
      invSpanZ: 1.0 / Math.max(1e-3, southZ - northZ),
    };
  }

  class DalatUltraHdSatellite {
    constructor(engine) {
      this.engine = engine;
      this.renderer = engine.renderer;
      this.enabled = true;

      this.hwMaxAnisotropy =
        (this.renderer &&
          this.renderer.capabilities &&
          this.renderer.capabilities.getMaxAnisotropy()) ||
        4;
      this.maxAnisotropy = Math.min(this.hwMaxAnisotropy, 8);
      this.detailAnisotropy = Math.min(this.hwMaxAnisotropy, 4);

      this.canvas = document.createElement('canvas');
      this.canvas.width = CANVAS_PX;
      this.canvas.height = CANVAS_PX;
      this.ctx = this.canvas.getContext('2d');

      this.detailTex = new THREE.CanvasTexture(this.canvas);
      this.detailTex.encoding = THREE.sRGBEncoding;
      this.detailTex.wrapS = THREE.ClampToEdgeWrapping;
      this.detailTex.wrapT = THREE.ClampToEdgeWrapping;
      this.detailTex.generateMipmaps = true;
      this.detailTex.minFilter = THREE.LinearMipmapLinearFilter;
      this.detailTex.magFilter = THREE.LinearFilter;
      this.detailTex.anisotropy = this.maxAnisotropy;

      const mkSolidTex = (r, g, b, isSrgb) => {
        const dt = new THREE.DataTexture(new Uint8Array([r, g, b, 255]), 1, 1, THREE.RGBAFormat);
        dt.encoding = isSrgb ? THREE.sRGBEncoding : THREE.LinearEncoding;
        dt.needsUpdate = true;
        return dt;
      };
      this._grassAlbedo = mkSolidTex(128, 128, 128, true);
      this._grassNormal = mkSolidTex(128, 128, 255, false);
      this._grassRough = mkSolidTex(218, 218, 218, false);
      this._rockAlbedo = mkSolidTex(128, 128, 128, true);
      this._rockNormal = mkSolidTex(128, 128, 255, false);
      this._rockRough = mkSolidTex(192, 192, 192, false);

      this.sharedUniforms = {
        uDetailSatTex: { value: this.detailTex },
        uDetailReady: { value: 0.0 },
        uDetailCenterXZ: { value: new THREE.Vector2(0, 0) },
        uDetailInvSpanXZ: { value: new THREE.Vector2(1 / 600, 1 / 600) },
        uPbrGrassTex: { value: this._grassAlbedo },
        uPbrGrassNrm: { value: this._grassNormal },
        uPbrGrassRgh: { value: this._grassRough },
        uPbrRockTex: { value: this._rockAlbedo },
        uPbrRockNrm: { value: this._rockNormal },
        uPbrRockRgh: { value: this._rockRough },
        uPbrTexReady: { value: 0.0 },
      };

      this._terrainPbrQueue = [
        { url: './assets/pbr/lush_grass_albedo.jpg', isSrgb: true, key: 'uPbrGrassTex' },
        { url: './assets/pbr/stone_masonry_albedo.jpg', isSrgb: true, key: 'uPbrRockTex' },
        { url: './assets/pbr/lush_grass_normal.jpg', isSrgb: false, key: 'uPbrGrassNrm' },
        { url: './assets/pbr/lush_grass_rough.jpg', isSrgb: false, key: 'uPbrGrassRgh' },
        { url: './assets/pbr/stone_masonry_normal.jpg', isSrgb: false, key: 'uPbrRockNrm' },
        { url: './assets/pbr/stone_masonry_rough.jpg', isSrgb: false, key: 'uPbrRockRgh' },
      ];
      this._terrainPbrStarted = false;
      this._terrainPbrLoaded = 0;
      this._bootHeld = true;
      this._bootHoldDeadline = performance.now() + 5000;

      this._tileCache = new Map();
      this._maxCacheTiles = 384;
      this._activeWindow = null; // { zoom, txMin, tyMin }
      this._pendingKey = null;
      this._requestSeq = 0;
      this._targetReady = 0.0;
      this._currentReady = 0.0;
      this._lastCheckMs = 0;
      this._pendingTimer = null;
      this._isInteracting = false;
      this._deferredCommit = null;

      setTimeout(() => { this.releaseBootHold(); }, 4000);
    }

    _startTerrainPbrLoads() {
      if (this._terrainPbrStarted || typeof THREE.TextureLoader !== 'function') return;
      this._terrainPbrStarted = true;
      const tLoader = new THREE.TextureLoader();
      const pending = this._terrainPbrQueue.slice();
      let active = 0;

      const pump = () => {
        while (active < 2 && pending.length > 0) {
          const job = pending.shift();
          active++;
          tLoader.load(
            job.url,
            (tex) => {
              tex.wrapS = THREE.RepeatWrapping;
              tex.wrapT = THREE.RepeatWrapping;
              tex.encoding = job.isSrgb ? THREE.sRGBEncoding : THREE.LinearEncoding;
              tex.anisotropy = job.isSrgb ? this.maxAnisotropy : this.detailAnisotropy;
              tex.needsUpdate = true;
              this.sharedUniforms[job.key].value = tex;
              this._terrainPbrLoaded++;
              if (this._terrainPbrLoaded >= 2) this.sharedUniforms.uPbrTexReady.value = 1.0;
              active = Math.max(0, active - 1);
              pump();
            },
            undefined,
            () => {
              active = Math.max(0, active - 1);
              pump();
            }
          );
        }
      };
      pump();
    }

    releaseBootHold() {
      this._bootHeld = false;
      this._startTerrainPbrLoads();
    }

    /**
     * Nâng cấp vật liệu địa hình (GLB nền vệ tinh) với Anisotropic tối ưu + Shader trộn chi tiết Z19/Z20
     */
    enhanceTerrainMaterial(mat) {
      if (!mat) return;
      if (mat.map) {
        mat.map.userData = mat.map.userData || {};
        if (!mat.map.userData._dalatSatAnisoApplied) {
          mat.map.anisotropy = this.maxAnisotropy;
          mat.map.minFilter = THREE.LinearMipmapLinearFilter;
          mat.map.magFilter = THREE.LinearFilter;
          mat.map.userData._dalatSatAnisoApplied = true;
          mat.map.needsUpdate = true;
        }
      }
      if (typeof mat.roughness === 'number') mat.roughness = 0.88;
      if (typeof mat.metalness === 'number') mat.metalness = 0.0;
      mat.envMapIntensity = 0.26;

      if (!mat.map || (mat.userData && mat.userData.dalatUltraHdTerrain)) {
        mat.needsUpdate = true;
        return;
      }
      mat.userData = mat.userData || {};
      mat.userData.dalatUltraHdTerrain = true;

      const shared = this.sharedUniforms;
      const fu = global.__DALAT_FOG_UNIFORMS__;
      mat.customProgramCacheKey = function () {
        return 'dalat_terrain_ultrahd_pbr_v6';
      };

      mat.onBeforeCompile = function (shader) {
        if (fu) {
          shader.uniforms.uDalatFogSunDir = fu.uDalatFogSunDir;
          shader.uniforms.uDalatFogSunColor = fu.uDalatFogSunColor;
          shader.uniforms.uDalatMistStrength = fu.uDalatMistStrength;
        }
        shader.uniforms.uDetailSatTex = shared.uDetailSatTex;
        shader.uniforms.uDetailReady = shared.uDetailReady;
        shader.uniforms.uDetailCenterXZ = shared.uDetailCenterXZ;
        shader.uniforms.uDetailInvSpanXZ = shared.uDetailInvSpanXZ;
        shader.uniforms.uPbrGrassTex = shared.uPbrGrassTex;
        shader.uniforms.uPbrGrassNrm = shared.uPbrGrassNrm;
        shader.uniforms.uPbrGrassRgh = shared.uPbrGrassRgh;
        shader.uniforms.uPbrRockTex = shared.uPbrRockTex;
        shader.uniforms.uPbrRockNrm = shared.uPbrRockNrm;
        shader.uniforms.uPbrRockRgh = shared.uPbrRockRgh;
        shader.uniforms.uPbrTexReady = shared.uPbrTexReady;

        shader.vertexShader =
          [
            'varying vec2 vSatWorldXZ;',
            'varying vec3 vTerrainWorldPos;',
            'varying vec3 vTerrainWorldNrm;',
          ].join('\n') +
          '\n' +
          shader.vertexShader
            .replace(
              '#include <beginnormal_vertex>',
              [
                '#include <beginnormal_vertex>',
                'vTerrainWorldNrm = normalize( ( modelMatrix * vec4( objectNormal, 0.0 ) ).xyz );',
              ].join('\n')
            )
            .replace(
              '#include <project_vertex>',
              [
                'vec4 dSatWp = modelMatrix * vec4(transformed, 1.0);',
                'vSatWorldXZ = dSatWp.xz;',
                'vTerrainWorldPos = dSatWp.xyz;',
                '#include <project_vertex>',
              ].join('\n')
            );

        shader.fragmentShader =
          [
            'uniform sampler2D uDetailSatTex;',
            'uniform float uDetailReady;',
            'uniform vec2 uDetailCenterXZ;',
            'uniform vec2 uDetailInvSpanXZ;',
            'uniform sampler2D uPbrGrassTex;',
            'uniform sampler2D uPbrGrassNrm;',
            'uniform sampler2D uPbrGrassRgh;',
            'uniform sampler2D uPbrRockTex;',
            'uniform sampler2D uPbrRockNrm;',
            'uniform sampler2D uPbrRockRgh;',
            'uniform float uPbrTexReady;',
            'varying vec2 vSatWorldXZ;',
            'varying vec3 vTerrainWorldPos;',
            'varying vec3 vTerrainWorldNrm;',
            'float dlHash21(vec2 p) {',
            '  p = fract(p * vec2(123.34, 456.21));',
            '  p += dot(p, p + 45.32);',
            '  return fract(p.x * p.y);',
            '}',
            'vec3 dlNoiseGrad(vec2 p) {',
            '  vec2 i = floor(p);',
            '  vec2 f = fract(p);',
            '  vec2 u = f * f * (3.0 - 2.0 * f);',
            '  vec2 du = 6.0 * f * (1.0 - f);',
            '  float a = dlHash21(i);',
            '  float b = dlHash21(i + vec2(1.0, 0.0));',
            '  float c = dlHash21(i + vec2(0.0, 1.0));',
            '  float d = dlHash21(i + vec2(1.0, 1.0));',
            '  float val = a + (b - a) * u.x + (c - a) * u.y + (a - b - c + d) * u.x * u.y;',
            '  float dx = du.x * ((b - a) + (a - b - c + d) * u.y);',
            '  float dz = du.y * ((c - a) + (a - b - c + d) * u.x);',
            '  return vec3(val, dx, dz);',
            '}',
          ].join('\n') +
          '\n' +
          shader.fragmentShader
            .replace(
              '#include <map_fragment>',
              [
                'float dlSplNear = 0.0;',
                'float dlSplVeg = 0.0;',
                'float dlSplRock = 0.0;',
                'float dlSplBasalt = 0.0;',
                'float dlSplRoad = 0.0;',
                '#ifdef USE_MAP',
                '  vec4 texelColor = texture2D( map, vUv, -0.4 );',
                '  texelColor = mapTexelToLinear( texelColor );',
                '  if (uDetailReady > 0.001) {',
                '    vec2 dUv = vec2(0.5) + vec2(vSatWorldXZ.x - uDetailCenterXZ.x, -(vSatWorldXZ.y - uDetailCenterXZ.y)) * uDetailInvSpanXZ;',
                '    if (dUv.x > 0.002 && dUv.x < 0.998 && dUv.y > 0.002 && dUv.y < 0.998) {',
                '      float dEdge = min(min(dUv.x, 1.0 - dUv.x), min(dUv.y, 1.0 - dUv.y));',
                '      vec4 dSample = texture2D( uDetailSatTex, dUv, -0.35 );',
                '      float dMask = smoothstep(0.002, 0.14, dEdge) * uDetailReady * smoothstep(0.5, 0.95, dSample.a);',
                '      dSample = mapTexelToLinear( dSample );',
                '      texelColor.rgb = mix(texelColor.rgb, dSample.rgb, dMask);',
                '    }',
                '  }',
                '  float dlCamDist = length(cameraPosition - vTerrainWorldPos);',
                '  float dlNearFade = 1.0 - smoothstep(140.0, 1050.0, dlCamDist);',
                '  float dlMicroFade = 1.0 - smoothstep(60.0, 520.0, dlCamDist);',
                '  float dlSlope = 1.0 - clamp(abs(vTerrainWorldNrm.y), 0.0, 1.0);',
                '  float dlLum = dot(texelColor.rgb, vec3(0.299, 0.587, 0.114));',
                '  float dlChroma = max(texelColor.r, max(texelColor.g, texelColor.b)) - min(texelColor.r, min(texelColor.g, texelColor.b));',
                '  texelColor.rgb = mix(vec3(dlLum), texelColor.rgb, 1.15);',
                '  float dlVegMask = smoothstep(0.01, 0.085, texelColor.g - max(texelColor.r, texelColor.b) * 0.88);',
                '  float dlRoadMask = (1.0 - dlVegMask) * (1.0 - smoothstep(0.05, 0.16, dlSlope)) * (1.0 - smoothstep(0.03, 0.11, dlChroma)) * smoothstep(0.08, 0.22, dlLum);',
                '  float dlRockMask = smoothstep(0.22, 0.52, dlSlope);',
                '  float dlBasaltMask = (1.0 - dlVegMask) * (1.0 - dlRoadMask) * smoothstep(0.05, 0.25, dlSlope) * (1.0 - dlRockMask * 0.68);',
                '  dlSplNear = dlNearFade;',
                '  dlSplVeg = dlVegMask;',
                '  dlSplRock = dlRockMask;',
                '  dlSplBasalt = dlBasaltMask;',
                '  dlSplRoad = dlRoadMask;',
                '  if (uPbrTexReady > 0.5 && dlNearFade > 0.01) {',
                '    vec2 uvGrassA = vSatWorldXZ * 0.19;',
                '    vec2 uvGrassB = vec2(vSatWorldXZ.x * 0.052 - vSatWorldXZ.y * 0.041, vSatWorldXZ.x * 0.041 + vSatWorldXZ.y * 0.052) + vec2(0.37, 0.71);',
                '    vec3 gA = mapTexelToLinear(texture2D(uPbrGrassTex, uvGrassA)).rgb;',
                '    vec3 gB = mapTexelToLinear(texture2D(uPbrGrassTex, uvGrassB)).rgb;',
                '    float gLum = dot(mix(gA, gB, 0.42), vec3(0.333));',
                '    float rLum = dot(mapTexelToLinear(texture2D(uPbrRockTex, vSatWorldXZ * 0.14)).rgb, vec3(0.333));',
                '    float grassMod = clamp(1.0 + (gLum - 0.57) * 0.88, 0.74, 1.18);',
                '    float rockMod  = clamp(1.0 + (rLum - 0.62) * 0.92, 0.70, 1.16);',
                '    float roadMod  = clamp(1.0 + (rLum - 0.60) * 0.48, 0.85, 1.10);',
                '    float grain = mix(mix(rockMod, grassMod, dlVegMask), roadMod, dlRoadMask);',
                '    texelColor.rgb *= mix(1.0, grain, dlNearFade * 0.84);',
                '    vec3 dalatMeadow = vec3(0.075, 0.185, 0.055) * grassMod;',
                '    vec3 dalatRedBasalt = vec3(0.255, 0.135, 0.085) * mix(grassMod, rockMod, 0.50);',
                '    vec3 dalatGranite = vec3(0.21, 0.195, 0.175) * rockMod;',
                '    vec3 dalatPavedGrit = texelColor.rgb * roadMod;',
                '    texelColor.rgb = mix(texelColor.rgb, dalatMeadow, dlVegMask * dlNearFade * 0.27);',
                '    texelColor.rgb = mix(texelColor.rgb, dalatRedBasalt, dlBasaltMask * dlNearFade * 0.32);',
                '    texelColor.rgb = mix(texelColor.rgb, dalatGranite, dlRockMask * dlNearFade * 0.42);',
                '    texelColor.rgb = mix(texelColor.rgb, dalatPavedGrit, dlRoadMask * dlNearFade * 0.32);',
                '  }',
                '  if (dlCamDist < 520.0) {',
                '    vec3 dlN1 = dlNoiseGrad(vSatWorldXZ * 0.34);',
                '    vec2 dlRotMicro = vec2(vSatWorldXZ.x * 0.737 - vSatWorldXZ.y * 0.675, vSatWorldXZ.x * 0.675 + vSatWorldXZ.y * 0.737);',
                '    vec3 dlN2 = dlNoiseGrad(dlRotMicro * 0.42);',
                '    float dlGrassMicro = (dlN2.x - 0.5) * 0.14 + (dlN1.x - 0.5) * 0.08;',
                '    float dlSoilMicro = (dlN1.x - 0.5) * 0.14 + (dlN2.x - 0.5) * 0.10;',
                '    float dlRoadMicro = (dlN2.y - 0.5) * 0.07;',
                '    float dlMicroDetail = mix(mix(dlSoilMicro, dlGrassMicro, dlVegMask), dlRoadMicro, dlRoadMask);',
                '    float dlAliasDamp = 1.0 - smoothstep(180.0, 520.0, dlCamDist) * 0.45;',
                '    float dlMacro = 1.0 + dlMicroDetail * dlMicroFade * dlAliasDamp;',
                '    texelColor.rgb *= clamp(dlMacro, 0.80, 1.18);',
                '  }',
                '  diffuseColor *= texelColor;',
                '#endif',
              ].join('\n')
            )
            .replace(
              '#include <roughnessmap_fragment>',
              [
                '#include <roughnessmap_fragment>',
                'if (uPbrTexReady > 0.5 && dlSplNear > 0.01) {',
                '  float dlGRgh = texture2D(uPbrGrassRgh, vSatWorldXZ * 0.19).g;',
                '  float dlRRgh = texture2D(uPbrRockRgh, vSatWorldXZ * 0.14).g;',
                '  float dlBasaltRgh = mix(0.76, 0.90, dlGRgh);',
                '  float dlGrassRgh = mix(0.74, 0.96, dlGRgh);',
                '  float dlGraniteRgh = mix(0.56, 0.78, dlRRgh);',
                '  float dlSplatRgh = mix(roughnessFactor, dlGrassRgh, dlSplVeg);',
                '  dlSplatRgh = mix(dlSplatRgh, dlBasaltRgh, dlSplBasalt * 0.85);',
                '  dlSplatRgh = mix(dlSplatRgh, dlGraniteRgh, dlSplRock);',
                '  dlSplatRgh = mix(dlSplatRgh, mix(0.62, 0.78, dlRRgh), dlSplRoad * 0.75);',
                '  roughnessFactor = clamp(mix(roughnessFactor, dlSplatRgh, dlSplNear * 0.85), 0.45, 0.98);',
                '}',
              ].join('\n')
            )
            .replace(
              '#include <normal_fragment_maps>',
              [
                '#include <normal_fragment_maps>',
                'float dlTerrDist = length(cameraPosition - vTerrainWorldPos);',
                'float dlBumpFade = 1.0 - smoothstep(120.0, 520.0, dlTerrDist);',
                'if (dlTerrDist < 520.0 && dlBumpFade > 0.01) {',
                '  vec3 b0 = dlNoiseGrad(vSatWorldXZ * 0.065);',
                '  vec3 b1 = dlNoiseGrad(vSatWorldXZ * 0.36);',
                '  float slopeAmt = 1.0 - clamp(abs(vTerrainWorldNrm.y), 0.0, 1.0);',
                '  float slopeBoost = 1.0 + slopeAmt * 2.10 + smoothstep(0.02, 0.24, slopeAmt) * 0.35;',
                '  float roadFlat = 1.0 - dlSplRoad * 0.55;',
                '  vec2 dH = (b0.yz * 0.08 + b1.yz * 0.24) * dlBumpFade * slopeBoost * roadFlat;',
                '  if (uPbrTexReady > 0.5) {',
                '    vec3 texGN = texture2D(uPbrGrassNrm, vSatWorldXZ * 0.21).xyz * 2.0 - 1.0;',
                '    vec3 texRN = texture2D(uPbrRockNrm, vSatWorldXZ * 0.15).xyz * 2.0 - 1.0;',
                '    vec2 blendedN = mix(texGN.xy * 0.76, texRN.xy * 1.10, clamp(dlSplRock * 0.92 + dlSplBasalt * 0.45 + dlSplRoad * 0.28, 0.0, 1.0));',
                '    dH += blendedN * dlBumpFade * slopeBoost * roadFlat;',
                '  }',
                '  dH = clamp(dH, vec2(-0.85), vec2(0.85));',
                '  vec3 worldPerturb = vec3(-dH.x, 0.0, -dH.y);',
                '  vec3 viewPerturb = (viewMatrix * vec4(worldPerturb, 0.0)).xyz;',
                '  normal = normalize(normal + viewPerturb * 0.88);',
                '}',
              ].join('\n')
            );
      };
      mat.needsUpdate = true;
    }

    _loadImageWithTimeout(url, timeoutMs = 5500) {
      return new Promise((resolve) => {
        const img = new Image();
        img.crossOrigin = 'anonymous';
        let settled = false;
        const timer = setTimeout(() => {
          if (!settled) {
            settled = true;
            resolve(null);
          }
        }, timeoutMs);
        img.onload = () => {
          if (settled) return;
          settled = true;
          clearTimeout(timer);
          resolve(img);
        };
        img.onerror = () => {
          if (settled) return;
          settled = true;
          clearTimeout(timer);
          resolve(null);
        };
        img.src = url;
      });
    }

    async _fetchGoogleTile(zoom, tx, ty) {
      const key = `${zoom}_${tx}_${ty}`;
      if (this._tileCache.has(key)) {
        const cached = this._tileCache.get(key);
        this._tileCache.delete(key);
        this._tileCache.set(key, cached);
        return cached;
      }
      const shard = Math.abs(tx + ty) % 4;
      const gUrl = `https://mt${shard}.google.com/vt/lyrs=s&x=${tx}&y=${ty}&z=${zoom}`;
      let img = await this._loadImageWithTimeout(gUrl, 4500);
      if (!img && zoom <= 18) {
        const eUrl = `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${zoom}/${ty}/${tx}`;
        img = await this._loadImageWithTimeout(eUrl, 4500);
      }
      if (img) {
        if (this._tileCache.size >= this._maxCacheTiles) {
          const firstKey = this._tileCache.keys().next().value;
          this._tileCache.delete(firstKey);
        }
        this._tileCache.set(key, img);
      }
      return img;
    }

    _desiredWindow(camera, target) {
      if (!this.enabled || !camera || !target) return null;
      const dist = camera.position.distanceTo(target);
      const alt = Math.max(15, camera.position.y);

      let zoom = 0;
      if (dist < 230 && alt < 165) {
        zoom = 20;
      } else if (dist < 1350 && alt < 1100) {
        zoom = 19;
      } else if (dist < 2800 && alt < 2100) {
        zoom = 18;
      } else {
        return null;
      }

      // Điểm lấy nét nằm hơi về phía trước hướng nhìn khi bay sát đất
      const focusX = 0.72 * target.x + 0.28 * camera.position.x;
      const focusZ = 0.72 * target.z + 0.28 * camera.position.z;
      const { lat, lon } = worldXZToLatLon(focusX, focusZ);
      const { xt, yt } = latLonToTileFloat(lat, lon, zoom);
      const cx = Math.floor(xt);
      const cy = Math.floor(yt);

      return {
        zoom,
        cx,
        cy,
        txMin: cx - Math.floor(GRID_TILES / 2),
        tyMin: cy - Math.floor(GRID_TILES / 2),
      };
    }

    _commitCanvasWindow(win, results) {
      this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
      for (const r of results) {
        if (r.img) {
          this.ctx.drawImage(r.img, r.dx * TILE_PX, r.dy * TILE_PX, TILE_PX, TILE_PX);
        }
      }

      const bounds = tileBoundsWorldXZ(win.txMin, win.tyMin, win.zoom);
      this.sharedUniforms.uDetailCenterXZ.value.set(bounds.centerX, bounds.centerZ);
      this.sharedUniforms.uDetailInvSpanXZ.value.set(bounds.invSpanX, bounds.invSpanZ);
      this.detailTex.needsUpdate = true;

      this._activeWindow = win;
      this._pendingKey = null;
      this._targetReady = 1.0;
    }

    async _loadAndCommitWindow(win) {
      const winKey = `${win.zoom}_${win.txMin}_${win.tyMin}`;
      if (this._pendingKey === winKey) return;
      this._pendingKey = winKey;
      const seq = ++this._requestSeq;

      const coords = [];
      for (let dy = 0; dy < GRID_TILES; dy++) {
        for (let dx = 0; dx < GRID_TILES; dx++) {
          const distSq = (dx - 3.5) * (dx - 3.5) + (dy - 3.5) * (dy - 3.5);
          coords.push({ dx, dy, tx: win.txMin + dx, ty: win.tyMin + dy, distSq });
        }
      }
      coords.sort((a, b) => a.distSq - b.distSq);

      const results = new Array(coords.length);
      let cursor = 0;
      const workerCount = 6;
      const runWorker = async () => {
        while (cursor < coords.length) {
          if (seq !== this._requestSeq) return;
          const idx = cursor++;
          const c = coords[idx];
          const img = await this._fetchGoogleTile(win.zoom, c.tx, c.ty);
          results[idx] = { dx: c.dx, dy: c.dy, img };
        }
      };
      await Promise.all(Array.from({ length: workerCount }, runWorker));
      if (seq !== this._requestSeq) return; // Đã có cửa sổ mới hơn

      const validCount = results.reduce((acc, r) => acc + (r.img ? 1 : 0), 0);
      if (validCount < 8) {
        // Nếu offline / chặn mạng hoàn toàn -> giữ nguyên ảnh nền GLB mượt mà
        this._pendingKey = null;
        if (!this._activeWindow) this._targetReady = 0.0;
        return;
      }

      if (this._isInteracting) {
        this._deferredCommit = { seq, win, results };
        this._pendingKey = null;
        return;
      }

      this._commitCanvasWindow(win, results);
    }

    update(camera, target, dt, isInteracting = false) {
      if (!this.enabled) return;
      this._isInteracting = Boolean(isInteracting);

      // Làm mượt độ mờ biên kính hiển vi vệ tinh
      if (Math.abs(this._currentReady - this._targetReady) > 0.001) {
        const rate = Math.min(1.0, (dt || 0.016) * 4.5);
        this._currentReady += (this._targetReady - this._currentReady) * rate;
        this.sharedUniforms.uDetailReady.value = this._currentReady;
      }

      if (this._isInteracting) return;

      if (this._deferredCommit) {
        const pending = this._deferredCommit;
        this._deferredCommit = null;
        if (pending.seq === this._requestSeq) {
          this._commitCanvasWindow(pending.win, pending.results);
          return;
        }
      }

      const now = performance.now();
      if (now - this._lastCheckMs < 240) return;
      this._lastCheckMs = now;

      if (this._bootHeld) {
        if (now < this._bootHoldDeadline) return;
        this.releaseBootHold();
      }

      const desired = this._desiredWindow(camera, target);
      if (!desired) {
        this._targetReady = 0.0;
        return;
      }

      if (this._activeWindow && this._activeWindow.zoom === desired.zoom) {
        const dx = Math.abs(desired.cx - this._activeWindow.cx);
        const dy = Math.abs(desired.cy - this._activeWindow.cy);
        if (dx <= 1 && dy <= 1) {
          this._targetReady = 1.0;
          return; // Vẫn nằm trong vùng trung tâm an toàn -> không tải lại!
        }
      }

      this._loadAndCommitWindow(desired);
    }
  }

  global.DalatUltraHdSatellite = DalatUltraHdSatellite;
})(window);
