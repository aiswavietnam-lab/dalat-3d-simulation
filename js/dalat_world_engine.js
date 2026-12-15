/**
 * dalat_world_engine.js — Realtime Three.js r128 Engine cho DALAT_3D_SIMULATION
 * Dự án: DALAT_3D_SIMULATION (Slot 5 — Wave 3: T5_W3_LOD_STREAMER_MINIMAP_TOUR)
 * ============================================================================
 * - Điều khiển chuột chuẩn SketchUp (thân thiện cho Kiến trúc sư):
 *     + Chuột trái hoặc chuột giữa: Orbit xoay quanh tâm raycast
 *     + Shift + chuột giữa hoặc chuột phải: Pan trượt ngang mặt bằng
 *     + Con lăn chuột: Zoom-to-Cursor Raycast phóng đúng vị trí con trỏ trên 3D
 *     + Click đơn vào công trình nổi bật: Mở Popup Thông Tin Kiến Trúc Đà Lạt
 *     + Phím W/A/S/D + Q/E (+ Shift tăng tốc): bay Flycam quanh thung lũng Đà Lạt
 * - Nâng cấp Wave 3:
 *     + Tích hợp LOD Tile Streamer tự động nạp/gỡ theo khoảng cách camera (RING_0..3)
 *     + Tích hợp Minimap Radar HUD (`DalatMinimapHud`) hiển thị vị trí camera & trạng thái ô Tile
 *     + Hỗ trợ Tour Bay Tự Động 8 chặng quanh Hồ Xuân Hương & lõi di sản Đà Lạt
 */

(function () {
  'use strict';

  const DEFAULT_CLIMATES = [
    {
      id: 'early_mist',
      name_vi: 'Sương sớm (06:15)',
      sky_hex: '#92BCE3',
      fog_hex: '#CADEEF',
      fog_density: 0.000145,
      sun_hex: '#FFE6B8',
      sun_intensity: 2.15,
      sun_elevation_deg: 28,
      sun_azimuth_deg: 95,
      ambient_hex: '#94B8DC',
      ambient_intensity: 0.46,
      ground_hex: '#3E4B3B',
      emissive_scale: 0.28,
    },
    {
      id: 'highland_noon',
      name_vi: 'Trưa cao nguyên (11:30)',
      sky_hex: '#5D9EE2',
      fog_hex: '#B4D3EE',
      fog_density: 0.000085,
      sun_hex: '#FFF9EC',
      sun_intensity: 2.42,
      sun_elevation_deg: 66,
      sun_azimuth_deg: 155,
      ambient_hex: '#A8CAEA',
      ambient_intensity: 0.48,
      ground_hex: '#465442',
      emissive_scale: 0.0,
    },
    {
      id: 'sunset_lake',
      name_vi: 'Hoàng hôn (17:30)',
      sky_hex: '#D97F62',
      fog_hex: '#DF987B',
      fog_density: 0.000175,
      sun_hex: '#FF9A52',
      sun_intensity: 2.32,
      sun_elevation_deg: 16,
      sun_azimuth_deg: 265,
      ambient_hex: '#9A6F82',
      ambient_intensity: 0.44,
      ground_hex: '#46373B',
      emissive_scale: 0.72,
    },
    {
      id: 'mountain_night',
      name_vi: 'Đêm phố núi (20:00)',
      sky_hex: '#0B162C',
      fog_hex: '#12223E',
      fog_density: 0.00025,
      sun_hex: '#82A7DA',
      sun_intensity: 0.56,
      sun_elevation_deg: 38,
      sun_azimuth_deg: 220,
      ambient_hex: '#243A60',
      ambient_intensity: 0.36,
      ground_hex: '#201B18',
      emissive_scale: 1.56,
    },
  ];

  const CLIMATE_DEFAULT_HOURS = {
    early_mist: 6.25,
    highland_noon: 11.5,
    sunset_lake: 17.5,
    mountain_night: 20.0,
  };

  const SOLAR_KEYFRAMES = [
    { h: 5.0, sky: '#182442', fog: '#2B3B5E', dens: 0.00024, sun: '#FFAA6E', si: 0.65, amb: '#3A4F7A', ai: 0.32, gnd: '#242A28', em: 1.15, mist: 0.65 },
    { h: 6.25, sky: '#92BCE3', fog: '#CADEEF', dens: 0.000145, sun: '#FFE6B8', si: 2.15, amb: '#94B8DC', ai: 0.46, gnd: '#3E4B3B', em: 0.28, mist: 0.58 },
    { h: 9.0, sky: '#6EA8E4', fog: '#BCD7EE', dens: 0.00011, sun: '#FFF2D6', si: 2.30, amb: '#9AC0E4', ai: 0.46, gnd: '#445240', em: 0.0, mist: 0.32 },
    { h: 11.5, sky: '#5D9EE2', fog: '#B4D3EE', dens: 0.000085, sun: '#FFF9EC', si: 2.42, amb: '#A8CAEA', ai: 0.48, gnd: '#465442', em: 0.0, mist: 0.14 },
    { h: 15.2, sky: '#70A8DF', fog: '#C4D7E8', dens: 0.00011, sun: '#FFEBC8', si: 2.30, amb: '#9ABBE0', ai: 0.45, gnd: '#44503F', em: 0.05, mist: 0.22 },
    { h: 17.5, sky: '#D97F62', fog: '#DF987B', dens: 0.000175, sun: '#FF9A52', si: 2.32, amb: '#9A6F82', ai: 0.44, gnd: '#46373B', em: 0.72, mist: 0.48 },
    { h: 18.25, sky: '#494774', fog: '#5A517B', dens: 0.00023, sun: '#E07B68', si: 0.90, amb: '#4D4B7A', ai: 0.38, gnd: '#2F2730', em: 1.28, mist: 0.56 },
    { h: 20.0, sky: '#0B162C', fog: '#12223E', dens: 0.00025, sun: '#82A7DA', si: 0.56, amb: '#243A60', ai: 0.36, gnd: '#201B18', em: 1.56, mist: 0.52 },
    { h: 23.0, sky: '#071022', fog: '#0D1930', dens: 0.00025, sun: '#6F93C7', si: 0.48, amb: '#192B4B', ai: 0.32, gnd: '#1A1716', em: 1.56, mist: 0.5 },
  ];

  const DEFAULT_CAMERA_PRESETS = [
    {
      id: 'overview_xuan_huong',
      name_vi: 'Toàn cảnh Hồ Xuân Hương',
      tile_id: 'T_E00_N00',
      position_gltf: [-680, 420, 860],
      target_gltf: [0, 8, -40],
      fov: 48,
      duration_ms: 1400,
    },
    {
      id: 'quang_truong_lam_vien',
      name_vi: 'Quảng trường Lâm Viên',
      landmark_id: 'lm_01_quang_truong_lam_vien',
      tile_id: 'T_E00_N00',
      position_gltf: [-260, 95, 390],
      target_gltf: [-79.6, 12, 185.8],
      fov: 45,
      duration_ms: 1300,
    },
  ];

  class DalatWorldEngine {
    constructor(container) {
      this.container = container;
      this.scene = new THREE.Scene();
      this.scene.fog = new THREE.FogExp2(0xc4d9ec, 0.00014);

      this.camera = new THREE.PerspectiveCamera(
        48,
        window.innerWidth / window.innerHeight,
        1.0,
        45000.0
      );

      this.renderer = new THREE.WebGLRenderer({
        antialias: true,
        powerPreference: 'high-performance',
      });
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
      this.renderer.setSize(window.innerWidth, window.innerHeight);
      this.renderer.outputEncoding = THREE.sRGBEncoding;
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 1.10;
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      this.container.appendChild(this.renderer.domElement);

      this.hemiLight = new THREE.HemisphereLight(0xa6c8e8, 0x364432, 0.42);
      this.scene.add(this.hemiLight);

      this.sunLight = new THREE.DirectionalLight(0xffe4b5, 1.85);
      this.sunLight.castShadow = true;
      this.sunLight.shadow.mapSize.width = 2048;
      this.sunLight.shadow.mapSize.height = 2048;
      this.sunLight.shadow.camera.near = 50;
      this.sunLight.shadow.camera.far = 4500;
      const d = 1200;
      this.sunLight.shadow.camera.left = -d;
      this.sunLight.shadow.camera.right = d;
      this.sunLight.shadow.camera.top = d;
      this.sunLight.shadow.camera.bottom = -d;
      this.sunLight.shadow.bias = -0.00035;
      this.scene.add(this.sunLight);
      this.scene.add(this.sunLight.target);
      this.sunOffsetVec = new THREE.Vector3(1800, 980, -280);

      // Trạng thái Sương mù độc lập (chuyển mượt 0ms không biên dịch lại shader)
      this.fogEnabled = true;
      this.fogDensityPct = 100;
      this._lastNonZeroFogPct = 100;
      this._baseClimateFogDensity = 0.00014;
      this._baseClimateFogHex = '#C4D9EC';
      this._currentFogDensity = 0.00014;
      this._targetFogDensity = 0.00014;
      this.solarHour = 6.25;

      this.pbrLibrary =
        typeof window.DalatPbrMaterialLibrary === 'function'
          ? new window.DalatPbrMaterialLibrary(this.renderer, this.scene)
          : null;

      this.streamer = new window.DalatTileStreamer(this.scene, this.pbrLibrary);

      this.target = new THREE.Vector3(0, 22, -40);
      this.camera.position.set(-680, 265, 895);
      this.camera.lookAt(this.target);

      // Khởi tạo kính hiển vi ảnh vệ tinh thời gian thực Z18/Z19/Z20
      this.ultraHdSatellite =
        typeof window.DalatUltraHdSatellite === 'function'
          ? new window.DalatUltraHdSatellite(this)
          : null;
      if (this.ultraHdSatellite && typeof this.streamer.setTerrainEnhancer === 'function') {
        this.streamer.setTerrainEnhancer((mat) => this.ultraHdSatellite.enhanceTerrainMaterial(mat));
      }

      // Khởi tạo bộ xử lý đồ họa Realtime & kết nối mặt nước GPU / cache bóng đổ
      this.realtime =
        typeof window.DalatRealtimeRenderer === 'function'
          ? new window.DalatRealtimeRenderer(this)
          : null;
      if (this.realtime) {
        this.streamer.setWaterEnhancer((mat) => this.realtime.enhanceWaterMaterial(mat));
        this.streamer.onStreamBatchSettled = () => {
          this.realtime.markShadowDirty();
          if (this.sketchup) this.sketchup.onNewGeometrySettled();
        };
      }

      this.trafficStreamer =
        typeof window.DalatTrafficStreamer === 'function'
          ? new window.DalatTrafficStreamer(this.scene, this.pbrLibrary)
          : null;

      this.dragMode = null;
      this.pointerDownPos = { x: 0, y: 0 };
      this.lastPointer = { x: 0, y: 0 };
      this.activePointers = new Map();
      this.pinchState = null;
      this.touchFly = { x: 0, y: 0, elev: 0 };
      this.keys = new Set();
      this.raycaster = new THREE.Raycaster();
      this.pointerNdc = new THREE.Vector2();
      this.groundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);

      // Bộ lấy mẫu cao độ DEM chống chui xuyên đất + Quán tính mượt + Chế độ Dạo bộ & Vòng Pivot
      this._groundRaycaster = new THREE.Raycaster();
      this._groundDownDir = new THREE.Vector3(0, -1, 0);
      this._groundOrigin = new THREE.Vector3();
      this._groundBoxTmp = new THREE.Box3();
      this._groundCache = new Map();
      this._orbitVel = { theta: 0, phi: 0 };
      this._panVel = new THREE.Vector3();
      this._zoomVel = 0;
      this._zoomGoalPoint = new THREE.Vector3(0, 22, -40);
      this._flyVel = new THREE.Vector3();
      this.walkMode = false;
      this._pivotPulseLeft = 0;
      this._pivotIndicator = this._createPivotIndicator();
      this._compassNeedleEl = null;
      this._compassDirTmp = new THREE.Vector3();
      this._lastCompassDeg = null;

      this.flightAnim = null;

      this.cameraPresets = DEFAULT_CAMERA_PRESETS;
      this.climatePresets = DEFAULT_CLIMATES;

      this.minimapHud =
        typeof window.DalatMinimapHud === 'function'
          ? new window.DalatMinimapHud(this)
          : null;

      this.sketchup =
        typeof window.DalatSketchupController === 'function'
          ? new window.DalatSketchupController(this)
          : null;

      this.clock = new THREE.Clock();
      this._fpsFrames = 0;
      this._fpsLastTime = performance.now();
      this._lodLastTime = 0;
      this._lastHoverRaycastTime = 0;
      this._coreReady = false;

      if (window.innerWidth <= 900) {
        const panel = document.getElementById('control-panel');
        if (panel) panel.classList.add('collapsed');
        document.body.classList.remove('mobile-drawer-open');
      }

      this._bindEvents();
      this._bindUi();
      this._bindMobilePad();
      this.applyClimate('early_mist');
      this._syncFogUi();
      this._syncRealtimeUi();
      this._bootstrap();
      this._animate();
    }

    async _bootstrap() {
      await this._loadCameraPresets();
      await this._refreshWorldIndexAndUi();
      if (this.trafficStreamer) {
        this.trafficStreamer.loadRoutes('./api/road-traffic-routes.json');
      }
      this._coreReady = true;
      if (this.streamer) {
        this.streamer._coreSettledHint = true;
      }
      this.streamer.updateCameraLod(this.camera.position);
      if (this.realtime) this.realtime.markShadowDirty();
      if (this.minimapHud) this.minimapHud.update();
    }

    async _loadCameraPresets() {
      try {
        const resp = await fetch('./data/world_ui_specs/camera_presets_dalat.json', {
          cache: 'no-cache',
        });
        if (resp.ok) {
          const cfg = await resp.json();
          if (Array.isArray(cfg.camera_presets) && cfg.camera_presets.length > 0) {
            this.cameraPresets = cfg.camera_presets;
          }
          if (Array.isArray(cfg.climate_presets) && cfg.climate_presets.length > 0) {
            const byId = new Map(DEFAULT_CLIMATES.map((c) => [c.id, c]));
            this.climatePresets = cfg.climate_presets.map((c) =>
              Object.assign({}, c, byId.get(c.id) || {})
            );
          }
        }
      } catch (err) {
        console.warn('[DalatWorldEngine] Dùng camera presets mặc định:', err);
      }
      this._renderCameraPresetButtons();
    }

    async _refreshWorldIndexAndUi() {
      const badge = document.getElementById('mode-badge');
      if (badge) badge.textContent = 'Đang nạp thế giới 3D Đà Lạt...';

      const index = await this.streamer.refreshWorldIndex();
      if (this.ultraHdSatellite && typeof this.ultraHdSatellite.releaseBootHold === 'function') {
        this.ultraHdSatellite.releaseBootHold();
      }
      const counts = (index && index.counts) || {};
      const hasReal = Boolean(index && index.has_real_assets);

      if (badge) {
        badge.textContent = hasReal
          ? `GLB thực tế (${index.total_glb_count} tệp)`
          : 'Procedural Fallback Đà Lạt';
        badge.className = hasReal ? 'chip chip-emerald' : 'chip chip-amber';
      }

      const setTxt = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = val;
      };
      setTxt('count-terrain', counts.terrain_tiles > 0 ? `${counts.terrain_tiles} GLB` : 'Fallback');
      setTxt('count-water', counts.water_bodies > 0 ? `${counts.water_bodies} GLB` : 'Fallback');
      setTxt(
        'count-vegetation',
        counts.vegetation_instances > 0 ? `${counts.vegetation_instances} JSON` : 'Instanced'
      );
      setTxt('count-landmarks', counts.landmarks > 0 ? `${counts.landmarks} GLB` : '6 lõi');
      setTxt('count-roads', counts.roads_infrastructure > 0 ? `${counts.roads_infrastructure} GLB` : 'Ven hồ');
      setTxt('count-buildings', `${counts.building_tiles || 0} Tile`);

      const tileBadge = document.getElementById('tile-count-badge');
      if (
        tileBadge &&
        index &&
        Array.isArray(index.discovered_tile_ids) &&
        index.discovered_tile_ids.length > 0
      ) {
        tileBadge.textContent = `${index.discovered_tile_ids.length} Tile 3D`;
      }
    }

    _renderCameraPresetButtons() {
      const list = document.getElementById('camera-preset-list');
      if (!list) return;
      list.innerHTML = '';
      this.cameraPresets.forEach((preset, idx) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = idx === 0 ? 'camera-btn active' : 'camera-btn';
        btn.title = preset.description || preset.name_vi;
        btn.innerHTML = `<span>${preset.name_vi}</span><span class="camera-tile-tag">${preset.tile_id || 'T_E00_N00'}</span>`;
        btn.addEventListener('click', () => {
          if (this.minimapHud && this.minimapHud.tourActive) {
            this.minimapHud.stopTour();
          }
          list.querySelectorAll('.camera-btn').forEach((b) => b.classList.remove('active'));
          btn.classList.add('active');
          this.flyToPreset(preset);
          if (window.innerWidth <= 900) {
            const panel = document.getElementById('control-panel');
            if (panel) panel.classList.add('collapsed');
            document.body.classList.remove('mobile-drawer-open');
          }
          if (
            preset.landmark_id &&
            this.minimapHud &&
            this.streamer.landmarkCatalog[preset.landmark_id]
          ) {
            this.minimapHud.showLandmarkPopup(this.streamer.landmarkCatalog[preset.landmark_id]);
          }
        });
        list.appendChild(btn);
      });
    }

    applyClimate(climateId) {
      const preset =
        this.climatePresets.find((c) => c.id === climateId) || this.climatePresets[0];
      if (!preset) return;

      const skyColor = new THREE.Color(preset.sky_hex);
      const fogColor = new THREE.Color(preset.fog_hex);
      this.scene.background = skyColor;

      this._baseClimateFogHex = preset.fog_hex;
      const rawFogDensity = Number(preset.fog_density || 0.00036);
      this._baseClimateFogDensity =
        preset.id === 'early_mist' ? Math.min(rawFogDensity, 0.00036) : rawFogDensity;

      if (!this.scene.fog) {
        this.scene.fog = new THREE.FogExp2(fogColor.getHex(), 0.0);
      } else {
        this.scene.fog.color.copy(fogColor);
      }
      this._recomputeTargetFogDensity(false);

      this.sunLight.color.set(preset.sun_hex);
      this.sunLight.intensity = preset.sun_intensity;

      const elevRad = THREE.MathUtils.degToRad(preset.sun_elevation_deg);
      const azimRad = THREE.MathUtils.degToRad(preset.sun_azimuth_deg);
      const dist = 2200;
      this.sunOffsetVec.set(
        Math.sin(azimRad) * Math.cos(elevRad) * dist,
        Math.sin(elevRad) * dist,
        -Math.cos(azimRad) * Math.cos(elevRad) * dist
      );
      this.sunLight.position.copy(this.target).add(this.sunOffsetVec);

      this.hemiLight.color.set(preset.ambient_hex);
      this.hemiLight.groundColor.set(preset.ground_hex || '#3E4B3B');
      this.hemiLight.intensity = preset.ambient_intensity;

      const emVal = preset.emissive_scale != null ? preset.emissive_scale : 0.2;
      this.streamer.applyEmissiveScale(emVal);
      if (this.trafficStreamer && typeof this.trafficStreamer.applyEmissiveScale === 'function') {
        this.trafficStreamer.applyEmissiveScale(emVal);
      }

      if (this.realtime) {
        this.realtime.syncClimate(preset, this.sunOffsetVec);
        this.realtime.syncFogVisuals(
          this._targetFogDensity,
          this._baseClimateFogDensity,
          this._baseClimateFogHex
        );
      } else if (this.pbrLibrary) {
        this.pbrLibrary.applyClimateEnvironment(preset);
      }

      this.solarHour = CLIMATE_DEFAULT_HOURS[preset.id] != null ? CLIMATE_DEFAULT_HOURS[preset.id] : 6.25;
      const nightFactor = this._computeNightFactor(this.solarHour, preset);
      if (this.pbrLibrary && typeof this.pbrLibrary.applyFoliageNightBalance === 'function') {
        this.pbrLibrary.applyFoliageNightBalance(nightFactor);
      }
      if (this.trafficStreamer && typeof this.trafficStreamer.applyNightBalance === 'function') {
        this.trafficStreamer.applyNightBalance(nightFactor);
      }
      this._syncSolarUi(this.solarHour);

      document.querySelectorAll('#climate-grid .preset-btn').forEach((btn) => {
        btn.classList.toggle('active', btn.dataset.climate === preset.id);
      });

      if (this.sketchup && this.sketchup.faceStyle === 'hidden_line') {
        this.sketchup._savedSceneBackground = skyColor.clone();
        this.sketchup.setFaceStyle('hidden_line');
      }
    }

    _computeNightFactor(hourFloat, preset) {
      if (preset && preset.id === 'mountain_night') return 1.0;
      const h = Number(hourFloat);
      if (Number.isFinite(h)) {
        if (h >= 17.8) return THREE.MathUtils.clamp((h - 17.8) / 1.8, 0.0, 1.0);
        if (h <= 5.8) return THREE.MathUtils.clamp((5.8 - h) / 0.8, 0.0, 1.0);
        return 0.0;
      }
      const em = preset && preset.emissive_scale != null ? preset.emissive_scale : 0.0;
      return THREE.MathUtils.clamp((em - 0.5) / 0.9, 0.0, 1.0);
    }

    _syncSolarUi(hourFloat) {
      const h = Math.max(5.0, Math.min(23.0, Number(hourFloat) || 6.25));
      const hh = Math.floor(h);
      const mm = Math.min(59, Math.round((h - hh) * 60));
      const str = `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
      const valEl = document.getElementById('solar-time-val');
      if (valEl) valEl.textContent = str;
      const slider = document.getElementById('solar-time-slider');
      if (slider && Math.abs(Number(slider.value) - h) > 0.01) {
        slider.value = h.toFixed(2);
      }
    }

    setSolarHour(hourFloat) {
      const h = Math.max(5.0, Math.min(23.0, Number(hourFloat) || 6.25));
      this.solarHour = h;
      this._syncSolarUi(h);

      let k0 = SOLAR_KEYFRAMES[0];
      let k1 = SOLAR_KEYFRAMES[SOLAR_KEYFRAMES.length - 1];
      for (let i = 0; i < SOLAR_KEYFRAMES.length - 1; i++) {
        if (h >= SOLAR_KEYFRAMES[i].h && h <= SOLAR_KEYFRAMES[i + 1].h) {
          k0 = SOLAR_KEYFRAMES[i];
          k1 = SOLAR_KEYFRAMES[i + 1];
          break;
        }
      }
      const span = Math.max(1e-4, k1.h - k0.h);
      const t = THREE.MathUtils.clamp((h - k0.h) / span, 0.0, 1.0);

      const skyCol = new THREE.Color(k0.sky).lerp(new THREE.Color(k1.sky), t);
      const fogCol = new THREE.Color(k0.fog).lerp(new THREE.Color(k1.fog), t);
      const sunCol = new THREE.Color(k0.sun).lerp(new THREE.Color(k1.sun), t);
      const ambCol = new THREE.Color(k0.amb).lerp(new THREE.Color(k1.amb), t);
      const gndCol = new THREE.Color(k0.gnd || '#3E4B3B').lerp(new THREE.Color(k1.gnd || '#3E4B3B'), t);

      const dens = THREE.MathUtils.lerp(k0.dens, k1.dens, t);
      const sunInt = THREE.MathUtils.lerp(k0.si, k1.si, t);
      const ambInt = THREE.MathUtils.lerp(k0.ai, k1.ai, t);
      const emVal = THREE.MathUtils.lerp(k0.em, k1.em, t);
      const mistStr = THREE.MathUtils.lerp(k0.mist, k1.mist, t);

      // Tính góc Mặt trời thực tế tại vĩ độ Đà Lạt 11.94°N
      let elevDeg;
      let azimDeg;
      if (h <= 18.1) {
        const dayFrac = THREE.MathUtils.clamp((h - 5.5) / 12.6, 0.02, 0.98);
        elevDeg = Math.max(4.0, 74.0 * Math.sin(dayFrac * Math.PI));
        azimDeg = THREE.MathUtils.lerp(82.0, 274.0, THREE.MathUtils.clamp((h - 5.3) / 12.8, 0.0, 1.0));
      } else {
        const nightFrac = THREE.MathUtils.clamp((h - 18.1) / 4.9, 0.0, 1.0);
        elevDeg = THREE.MathUtils.lerp(24.0, 46.0, nightFrac);
        azimDeg = THREE.MathUtils.lerp(255.0, 210.0, nightFrac);
      }

      const elevRad = THREE.MathUtils.degToRad(elevDeg);
      const azimRad = THREE.MathUtils.degToRad(azimDeg);
      const dist = 2200;
      this.sunOffsetVec.set(
        Math.sin(azimRad) * Math.cos(elevRad) * dist,
        Math.sin(elevRad) * dist,
        -Math.cos(azimRad) * Math.cos(elevRad) * dist
      );
      this.sunLight.position.copy(this.target).add(this.sunOffsetVec);
      this.sunLight.color.copy(sunCol);
      this.sunLight.intensity = sunInt;
      this.hemiLight.color.copy(ambCol);
      this.hemiLight.groundColor.copy(gndCol);
      this.hemiLight.intensity = ambInt;

      this.scene.background = skyCol;
      this._baseClimateFogHex = `#${fogCol.getHexString()}`;
      this._baseClimateFogDensity = dens;
      if (this.scene.fog) this.scene.fog.color.copy(fogCol);
      this._recomputeTargetFogDensity(true);

      this.streamer.applyEmissiveScale(emVal);
      if (this.trafficStreamer && typeof this.trafficStreamer.applyEmissiveScale === 'function') {
        this.trafficStreamer.applyEmissiveScale(emVal);
      }
      const nightFactor = this._computeNightFactor(h, null);
      if (this.pbrLibrary && typeof this.pbrLibrary.applyFoliageNightBalance === 'function') {
        this.pbrLibrary.applyFoliageNightBalance(nightFactor);
      }
      if (this.trafficStreamer && typeof this.trafficStreamer.applyNightBalance === 'function') {
        this.trafficStreamer.applyNightBalance(nightFactor);
      }

      const dynPreset = {
        id: h < 9.2 ? 'early_mist' : h < 16.0 ? 'highland_noon' : h < 18.4 ? 'sunset_lake' : 'mountain_night',
        fog_hex: this._baseClimateFogHex,
        sun_hex: `#${sunCol.getHexString()}`,
        mist_strength: mistStr,
      };

      if (this.realtime && typeof this.realtime.syncSolarTime === 'function') {
        this.realtime.syncSolarTime(dynPreset, this.sunOffsetVec, h);
        this.realtime.syncFogVisuals(
          this._targetFogDensity,
          this._baseClimateFogDensity,
          this._baseClimateFogHex
        );
      }

      document.querySelectorAll('#climate-grid .preset-btn').forEach((btn) => {
        btn.classList.remove('active');
      });

      if (this.sketchup && this.sketchup.faceStyle === 'hidden_line') {
        this.sketchup._savedSceneBackground = skyCol.clone();
        this.sketchup.setFaceStyle('hidden_line');
      }
    }

    /* ========================================================================
     * ĐIỀU KHIỂN CHẾ ĐỘ BẬT / TẮT & MẬT ĐỘ SƯƠNG MÙ ĐÀ LẠT
     * ======================================================================== */

    _recomputeTargetFogDensity(snapImmediate) {
      const scale = this.fogEnabled ? Math.max(0, this.fogDensityPct) / 100.0 : 0.0;
      this._targetFogDensity = this._baseClimateFogDensity * scale;
      if (snapImmediate) {
        this._currentFogDensity = this._targetFogDensity;
        if (this.scene.fog) this.scene.fog.density = this._currentFogDensity;
        if (this.realtime) {
          this.realtime.syncFogVisuals(
            this._currentFogDensity,
            this._baseClimateFogDensity,
            this._baseClimateFogHex
          );
        }
      }
    }

    setFogEnabled(enabled) {
      const next = Boolean(enabled);
      if (next && this.fogDensityPct <= 0) {
        this.fogDensityPct = this._lastNonZeroFogPct > 0 ? this._lastNonZeroFogPct : 100;
      }
      this.fogEnabled = next;
      this._recomputeTargetFogDensity(false);
      this._syncFogUi();
    }

    toggleFog() {
      this.setFogEnabled(!this.fogEnabled);
    }

    setFogDensityPercent(pct) {
      const clamped = Math.max(0, Math.min(250, Math.round(Number(pct) || 0)));
      this.fogDensityPct = clamped;
      if (clamped > 0) {
        this._lastNonZeroFogPct = clamped;
        this.fogEnabled = true;
      } else {
        this.fogEnabled = false;
      }
      this._recomputeTargetFogDensity(false);
      this._syncFogUi();
    }

    _updateFogTransition(dt) {
      if (!this.scene.fog) return;
      const diff = this._targetFogDensity - this._currentFogDensity;
      if (Math.abs(diff) <= 1e-7) {
        if (this._currentFogDensity !== this._targetFogDensity) {
          this._currentFogDensity = this._targetFogDensity;
          this.scene.fog.density = this._currentFogDensity;
          if (this.realtime) {
            this.realtime.syncFogVisuals(
              this._currentFogDensity,
              this._baseClimateFogDensity,
              null
            );
          }
        }
        return;
      }
      const alpha = Math.min(1.0, dt * 8.5);
      this._currentFogDensity += diff * alpha;
      if (this._currentFogDensity < 1e-6 && this._targetFogDensity === 0) {
        this._currentFogDensity = 0.0;
      }
      this.scene.fog.density = this._currentFogDensity;
      if (this.realtime) {
        this.realtime.syncFogVisuals(this._currentFogDensity, this._baseClimateFogDensity, null);
      }
    }

    _syncFogUi() {
      const isOn = Boolean(this.fogEnabled && this.fogDensityPct > 0);
      const effectivePct = isOn ? this.fogDensityPct : 0;
      const isCompact = window.innerWidth <= 640;

      const quickBtn = document.getElementById('quick-fog-btn');
      const quickLbl = document.getElementById('quick-fog-label');
      if (quickBtn) {
        quickBtn.classList.toggle('is-active', isOn);
        quickBtn.classList.toggle('is-off', !isOn);
        quickBtn.setAttribute('aria-pressed', String(isOn));
      }
      if (quickLbl) {
        quickLbl.textContent = isCompact
          ? isOn
            ? 'Sương mù'
            : 'Tắt sương'
          : isOn
            ? `Sương mù: BẬT (${effectivePct}%)`
            : 'Sương mù: TẮT';
      }

      const card = document.getElementById('fog-control-card');
      if (card) card.classList.toggle('is-fog-off', !isOn);

      const switchBtn = document.getElementById('fog-toggle-btn');
      if (switchBtn) {
        switchBtn.textContent = isOn ? 'Đang BẬT' : 'Đã TẮT';
        switchBtn.classList.toggle('is-on', isOn);
        switchBtn.classList.toggle('is-off', !isOn);
        switchBtn.setAttribute('aria-pressed', String(isOn));
      }

      const slider = document.getElementById('fog-density-slider');
      if (slider && Number(slider.value) !== effectivePct) {
        slider.value = String(effectivePct);
      }

      const valEl = document.getElementById('fog-density-val');
      if (valEl) {
        valEl.textContent = isOn ? `${effectivePct}%` : 'TẮT (0%)';
      }

      document.querySelectorAll('.fog-chip[data-fog-pct]').forEach((chip) => {
        const chipPct = Number(chip.dataset.fogPct);
        chip.classList.toggle('active', effectivePct === chipPct);
      });
    }

    /* ========================================================================
     * ĐIỀU KHIỂN CHẤT LƯỢNG RENDER REALTIME & ADAPTIVE FPS
     * ======================================================================== */

    setQualityPreset(qualityId) {
      if (!this.realtime) return;
      this.realtime.applyQualityPreset(qualityId);
      this._syncRealtimeUi();
    }

    cycleQualityPreset() {
      if (!this.realtime) return;
      const order = ['fast', 'balanced', 'ultra'];
      const idx = order.indexOf(this.realtime.qualityId);
      const nextId = order[(idx + 1) % order.length];
      this.setQualityPreset(nextId);
    }

    _syncRealtimeUi() {
      if (!this.realtime) return;
      const st = this.realtime.getStatusSummary();
      const isCompact = window.innerWidth <= 640;

      document.querySelectorAll('#quality-grid .quality-btn').forEach((btn) => {
        btn.classList.toggle('active', btn.dataset.quality === st.qualityId);
      });

      const descEl = document.getElementById('quality-desc');
      if (descEl) descEl.textContent = st.desc_vi;

      const quickQualLbl = document.getElementById('quick-quality-label');
      if (quickQualLbl) {
        quickQualLbl.textContent = isCompact
          ? st.label_vi === 'Realtime Ultra'
            ? 'Ultra'
            : st.label_vi
          : `Đồ họa: ${st.label_vi}`;
      }

      const renderBadge = document.getElementById('render-badge');
      if (renderBadge) {
        renderBadge.textContent = `${st.badge_vi} • ${st.dpr.toFixed(2)}x`;
      }

      const dprTag = document.getElementById('dpr-readout');
      if (dprTag) {
        dprTag.textContent = `${st.dpr.toFixed(2)}x`;
      }

      const autoChk = document.getElementById('auto-fps-toggle');
      if (autoChk) autoChk.checked = st.autoFps;

      const bloomChk = document.getElementById('bloom-toggle');
      if (bloomChk) bloomChk.checked = st.bloomEnabled;

      const shadowChk = document.getElementById('shadows-toggle');
      if (shadowChk) shadowChk.checked = st.shadowsEnabled;
    }

    setActiveCamera(cam) {
      if (!cam) return;
      this.camera = cam;
      if (this.realtime && typeof this.realtime.setActiveCamera === 'function') {
        this.realtime.setActiveCamera(cam);
      }
    }

    isPointerInteracting() {
      const hasTouch =
        Math.abs(this.touchFly.x) > 0.04 ||
        Math.abs(this.touchFly.y) > 0.04 ||
        this.touchFly.elev !== 0;
      const suDrag = Boolean(this.sketchup && typeof this.sketchup.isDragging === 'function' && this.sketchup.isDragging());
      const suPinch = Boolean(this.sketchup && this.sketchup.activePointers && this.sketchup.activePointers.size >= 2);
      return Boolean(this.dragMode || suDrag || suPinch || this.flightAnim || this.keys.size > 0 || hasTouch);
    }

    flyToPreset(preset) {
      if (!preset) return;
      const posArr = preset.position_gltf || preset.camera_pos_gltf;
      const tgtArr = preset.target_gltf || preset.look_at_gltf;
      if (!posArr || !tgtArr) return;
      if (this.realtime && typeof this.realtime.notifyInteraction === 'function') {
        this.realtime.notifyInteraction(false);
      }
      this.camera.up.set(0, 1, 0);
      this.flightAnim = {
        startTime: performance.now(),
        duration: preset.duration_ms || 1300,
        fromPos: this.camera.position.clone(),
        toPos: new THREE.Vector3().fromArray(posArr),
        fromTarget: this.target.clone(),
        toTarget: new THREE.Vector3().fromArray(tgtArr),
        fromFov: this.camera.isPerspectiveCamera ? this.camera.fov : 48,
        toFov: preset.fov || preset.fov_deg || 48,
        onComplete: typeof preset.onComplete === 'function' ? preset.onComplete : null,
      };
    }

    _setRaycasterFromClient(clientX, clientY) {
      const rect = this.renderer.domElement.getBoundingClientRect();
      this.pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      this.pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    }

    _raycastPoint(clientX, clientY, fastTerrainOnly = false) {
      this._setRaycasterFromClient(clientX, clientY);
      const list = fastTerrainOnly
        ? this.streamer.terrainPickMeshes
        : this.streamer.pickableMeshes;
      if (list && list.length > 0) {
        const sphere = this._raySphereTmp || (this._raySphereTmp = new THREE.Sphere());
        const candidates = [];
        for (let i = 0; i < list.length; i++) {
          const obj = list[i];
          const bs = obj.geometry && obj.geometry.boundingSphere;
          if (!bs) {
            candidates.push(obj);
            continue;
          }
          sphere.copy(bs).applyMatrix4(obj.matrixWorld);
          if (this.raycaster.ray.intersectsSphere(sphere)) {
            candidates.push(obj);
          }
        }
        if (candidates.length > 0) {
          const hits = this.raycaster.intersectObjects(candidates, false);
          if (hits.length > 0) return hits[0].point.clone();
        }
      }
      const fallbackPt = new THREE.Vector3();
      if (this.raycaster.ray.intersectPlane(this.groundPlane, fallbackPt)) {
        return fallbackPt;
      }
      return null;
    }

    _raycastHoverTerrain(clientX, clientY) {
      return this._raycastPoint(clientX, clientY, true);
    }

    _createPivotIndicator() {
      const ringGeo = new THREE.RingGeometry(0.65, 1.0, 24);
      ringGeo.rotateX(-Math.PI * 0.5);
      const ringMat = new THREE.MeshBasicMaterial({
        color: 0x38bdf8,
        transparent: true,
        opacity: 0.0,
        side: THREE.DoubleSide,
        depthTest: false,
      });
      const mesh = new THREE.Mesh(ringGeo, ringMat);
      mesh.visible = false;
      mesh.renderOrder = 940;
      mesh.name = 'dalat_pivot_indicator';
      this.scene.add(mesh);
      return mesh;
    }

    _showPivotIndicator(worldPt) {
      if (!this._pivotIndicator || !worldPt) return;
      const dist = Math.max(8, this.camera.position.distanceTo(worldPt));
      const sc = THREE.MathUtils.clamp(dist * 0.018, 0.45, 22.0);
      this._pivotIndicator.position.set(worldPt.x, worldPt.y + 0.14, worldPt.z);
      this._pivotIndicator.scale.set(sc, 1, sc);
      this._pivotIndicator.visible = true;
      if (this._pivotIndicator.material) this._pivotIndicator.material.opacity = 0.88;
      this._pivotPulseLeft = 0.45;
    }

    _updatePivotIndicator(dt) {
      if (!this._pivotIndicator || !this._pivotIndicator.visible) return;
      this._pivotPulseLeft -= dt;
      if (this._pivotPulseLeft <= 0) {
        this._pivotIndicator.visible = false;
        return;
      }
      const t = this._pivotPulseLeft / 0.45;
      if (this._pivotIndicator.material) {
        this._pivotIndicator.material.opacity = 0.88 * t;
      }
    }

    sampleGroundY(x, z, force = false) {
      const gx = Math.round(x * 0.25);
      const gz = Math.round(z * 0.25);
      const key = `${gx},${gz}`;
      const now = performance.now();
      if (!force && this._groundCache.has(key)) {
        const cached = this._groundCache.get(key);
        if (now - cached.t < 180) return cached.y;
      }

      let groundY = window.DALAT_COORDS.syntheticLocalY(x, -z);
      const list = this.streamer && this.streamer.terrainPickMeshes;
      if (list && list.length > 0) {
        this._groundOrigin.set(x, 2200, z);
        this._groundRaycaster.set(this._groundOrigin, this._groundDownDir);
        this._groundRaycaster.near = 0.1;
        this._groundRaycaster.far = 4500;

        const candidates = [];
        for (let i = 0; i < list.length; i++) {
          const obj = list[i];
          let wb = obj.userData && obj.userData._worldBoxCache;
          if (!wb && obj.geometry) {
            if (!obj.geometry.boundingBox) obj.geometry.computeBoundingBox();
            if (obj.geometry.boundingBox) {
              obj.updateWorldMatrix(true, false);
              wb = obj.geometry.boundingBox.clone().applyMatrix4(obj.matrixWorld);
              obj.userData = obj.userData || {};
              obj.userData._worldBoxCache = wb;
            }
          }
          if (!wb || (x >= wb.min.x - 1 && x <= wb.max.x + 1 && z >= wb.min.z - 1 && z <= wb.max.z + 1)) {
            candidates.push(obj);
          }
        }
        if (candidates.length > 0) {
          const hits = this._groundRaycaster.intersectObjects(candidates, false);
          if (hits.length > 0) groundY = hits[0].point.y;
        }
      }

      if (this._groundCache.size > 256) this._groundCache.clear();
      this._groundCache.set(key, { y: groundY, t: now });
      return groundY;
    }

    clampCameraAboveGround(minClearance = 1.65) {
      const gY = this.sampleGroundY(this.camera.position.x, this.camera.position.z);
      const minY = gY + minClearance;
      if (this.camera.position.y < minY) {
        const diff = minY - this.camera.position.y;
        this.camera.position.y = minY;
        this.target.y += diff * 0.45;
      }
    }

    _pickSmartPivot(clientX, clientY) {
      const hit = this._raycastPoint(clientX, clientY, false) || this._raycastPoint(clientX, clientY, true);
      if (!hit) return null;
      const d = hit.distanceTo(this.camera.position);
      const curDist = this.camera.position.distanceTo(this.target);
      const maxAllow = Math.min(4800, Math.max(250, curDist * 2.4));
      if (d < 2.0 || d > maxAllow) return null;
      return hit;
    }

    setWalkMode(enabled, silent = false) {
      const next = Boolean(enabled);
      if (next === this.walkMode) return;
      this.walkMode = next;

      const btn = document.getElementById('quick-walk-btn');
      if (btn) {
        btn.classList.toggle('is-active', next);
        btn.setAttribute('aria-pressed', String(next));
      }

      this._orbitVel.theta = 0;
      this._orbitVel.phi = 0;
      this._panVel.set(0, 0, 0);
      this._zoomVel = 0;
      this._flyVel.set(0, 0, 0);

      if (next) {
        const gY = this.sampleGroundY(this.camera.position.x, this.camera.position.z, true);
        const eyePos = new THREE.Vector3(this.camera.position.x, gY + 1.75, this.camera.position.z);
        const fwd = new THREE.Vector3();
        this.camera.getWorldDirection(fwd);
        fwd.y = 0;
        if (fwd.lengthSq() < 1e-6) fwd.set(0, 0, -1);
        fwd.normalize();
        const lookTgt = eyePos.clone().addScaledVector(fwd, 36.0);
        lookTgt.y = this.sampleGroundY(lookTgt.x, lookTgt.z) + 1.75;
        this.flyToPreset({
          position_gltf: eyePos.toArray(),
          target_gltf: lookTgt.toArray(),
          fov: 52,
          duration_ms: 480,
        });
        if (!silent && window.dalatAtlasHud) {
          window.dalatAtlasHud.showToast('🚶 Chế độ Dạo bộ (+1.75m): Kéo chuột xoay mắt, WASD/Mũi tên đi bộ • Bấm V để thoát');
        }
      } else if (!silent && window.dalatAtlasHud) {
        window.dalatAtlasHud.showToast('🕊 Đã quay lại chế độ Bay tự do');
      }
    }

    toggleWalkMode() {
      this.setWalkMode(!this.walkMode);
    }

    alignNorth() {
      if (this.sketchup && this.sketchup.isSketchupMode()) {
        this.sketchup.applyStandardView('front');
        return;
      }
      const offset = new THREE.Vector3().subVectors(this.camera.position, this.target);
      const dist = Math.max(12.0, offset.length());
      const horiz = Math.max(8.0, Math.hypot(offset.x, offset.z));
      const toPos = new THREE.Vector3(this.target.x, this.target.y + offset.y, this.target.z + horiz);
      const minG = this.sampleGroundY(toPos.x, toPos.z) + 2.5;
      if (toPos.y < minG) toPos.y = minG;
      if (toPos.distanceTo(this.target) < 4.0) {
        toPos.set(this.target.x, this.target.y + dist * 0.45, this.target.z + dist * 0.88);
      }
      this.flyToPreset({
        position_gltf: toPos.toArray(),
        target_gltf: this.target.toArray(),
        fov: this.camera.isPerspectiveCamera ? this.camera.fov : 48,
        duration_ms: 520,
      });
    }

    _updateCompassUi() {
      if (!this._compassNeedleEl) {
        this._compassNeedleEl = document.getElementById('compass-needle');
      }
      if (!this._compassNeedleEl) return;
      this.camera.getWorldDirection(this._compassDirTmp);
      const azimRad = Math.atan2(this._compassDirTmp.x, -this._compassDirTmp.z);
      const deg = Math.round((-azimRad * 180) / Math.PI);
      if (deg !== this._lastCompassDeg) {
        this._lastCompassDeg = deg;
        this._compassNeedleEl.style.transform = `rotate(${deg}deg)`;
      }
    }

    _updateGpsHud(worldPt) {
      if (!worldPt) return;
      const local = window.DALAT_COORDS.gltfToLocal(worldPt);
      const ll = window.DALAT_COORDS.localToLatLon(local.x, local.y);
      const { ix, iy } = window.DALAT_COORDS.tileIndicesForXY(local.x, local.y);
      const tileId = window.DALAT_COORDS.formatTileId(ix, iy);
      const ring = window.DALAT_COORDS.ringForTile(ix, iy);

      const setTxt = (id, val) => {
        const el = document.getElementById(id);
        if (el) el.textContent = val;
      };
      setTxt('gps-lat', `${ll.lat.toFixed(6)}°`);
      setTxt('gps-lon', `${ll.lon.toFixed(6)}°`);
      setTxt('gps-elev', `${local.elevMsl.toFixed(1)} m`);
      setTxt('gps-local', `${local.x.toFixed(1)}, ${local.y.toFixed(1)} m`);
      setTxt('gps-tile', `${tileId} (RING_${ring})`);
    }

    _bindEvents() {
      const dom = this.renderer.domElement;

      dom.addEventListener('contextmenu', (e) => e.preventDefault());

      const getPinchMetrics = () => {
        const pts = Array.from(this.activePointers.values());
        if (pts.length < 2) return null;
        const a = pts[0];
        const b = pts[1];
        return {
          dist: Math.hypot(b.x - a.x, b.y - a.y),
          midX: (a.x + b.x) * 0.5,
          midY: (a.y + b.y) * 0.5,
        };
      };

      dom.addEventListener('dblclick', (e) => {
        if (this.sketchup && this.sketchup.isSketchupMode()) return;
        const hit = this._raycastPoint(e.clientX, e.clientY, false);
        if (!hit) return;
        this._showPivotIndicator(hit);
        const curDist = this.camera.position.distanceTo(hit);
        const nextDist = THREE.MathUtils.clamp(curDist * 0.34, 34.0, 240.0);
        const dir = new THREE.Vector3().subVectors(this.camera.position, hit);
        if (dir.lengthSq() < 1e-6) dir.set(0, 0.4, 1);
        dir.normalize();
        const toPos = hit.clone().addScaledVector(dir, nextDist);
        const minG = this.sampleGroundY(toPos.x, toPos.z, true) + 6.0;
        if (toPos.y < minG) toPos.y = minG;
        this.setWalkMode(false, true);
        this.flyToPreset({
          position_gltf: toPos.toArray(),
          target_gltf: hit.toArray(),
          fov: this.camera.fov,
          duration_ms: 720,
        });
      });

      dom.addEventListener('pointerdown', (e) => {
        if (this.sketchup && this.sketchup.isSketchupMode()) {
          this.sketchup.onPointerDown(e);
          const suBusy = Boolean(
            (typeof this.sketchup.isDragging === 'function' && this.sketchup.isDragging()) ||
              (this.sketchup.activePointers && this.sketchup.activePointers.size >= 2)
          );
          if (suBusy && this.realtime && typeof this.realtime.notifyInteraction === 'function') {
            this.realtime.notifyInteraction(true);
          }
          return;
        }
        if (this.minimapHud && this.minimapHud.tourActive) {
          this.minimapHud.stopTour();
        }
        this.flightAnim = null;
        this._orbitVel.theta = 0;
        this._orbitVel.phi = 0;
        this._panVel.set(0, 0, 0);
        this.activePointers.set(e.pointerId, { x: e.clientX, y: e.clientY, type: e.pointerType });
        try {
          dom.setPointerCapture(e.pointerId);
        } catch (_) {
          /* ignore */
        }

        if (this.activePointers.size >= 2) {
          this.dragMode = 'pinch';
          this.pinchState = getPinchMetrics();
          this.container.classList.add('is-dragging');
          return;
        }

        this.pointerDownPos = { x: e.clientX, y: e.clientY };
        this.lastPointer = { x: e.clientX, y: e.clientY };

        if (e.button === 2 || (e.button === 1 && e.shiftKey)) {
          this.dragMode = 'pan';
        } else if (e.button === 0 || e.button === 1 || e.pointerType === 'touch') {
          this.dragMode = 'orbit';
          if (e.pointerType !== 'touch' && !this.walkMode) {
            const hit = this._pickSmartPivot(e.clientX, e.clientY);
            if (hit) {
              this.target.copy(hit);
              this._showPivotIndicator(hit);
            }
          }
        }
        if (this.dragMode) {
          this.container.classList.add('is-dragging');
          if (this.realtime && typeof this.realtime.notifyInteraction === 'function') {
            this.realtime.notifyInteraction(true);
          }
        }
      });

      dom.addEventListener('pointermove', (e) => {
        if (this.sketchup && this.sketchup.isSketchupMode()) {
          this.sketchup.onPointerMove(e);
          return;
        }
        if (this.activePointers.has(e.pointerId)) {
          this.activePointers.set(e.pointerId, { x: e.clientX, y: e.clientY, type: e.pointerType });
        }

        if (this.activePointers.size >= 2) {
          if (this.realtime && typeof this.realtime.notifyInteraction === 'function') {
            this.realtime.notifyInteraction(true);
          }
          const nextPinch = getPinchMetrics();
          if (nextPinch && this.pinchState) {
            const mdx = nextPinch.midX - this.pinchState.midX;
            const mdy = nextPinch.midY - this.pinchState.midY;
            if (Math.abs(mdx) > 0.2 || Math.abs(mdy) > 0.2) {
              this._pan(mdx, mdy);
            }
            const prevDist = Math.max(12, this.pinchState.dist);
            const distDelta = nextPinch.dist - prevDist;
            if (Math.abs(distDelta) > 0.5) {
              const vec = new THREE.Vector3().subVectors(this.target, this.camera.position);
              const curDist = vec.length();
              const zoomRatio = THREE.MathUtils.clamp(distDelta / 220, -0.25, 0.25);
              if (!((curDist < 14 && zoomRatio > 0) || (curDist > 18000 && zoomRatio < 0))) {
                this.camera.position.addScaledVector(vec, zoomRatio);
                this.clampCameraAboveGround(1.65);
                this.camera.lookAt(this.target);
                this._updateGpsHud(this.target);
              }
            }
          }
          this.pinchState = nextPinch;
          return;
        }

        if (!this.dragMode) {
          if (e.pointerType !== 'touch' && !this.flightAnim) {
            const nowHover = performance.now();
            if (nowHover - this._lastHoverRaycastTime >= 140) {
              this._lastHoverRaycastTime = nowHover;
              const hoverHit = this._raycastHoverTerrain(e.clientX, e.clientY);
              if (hoverHit) this._updateGpsHud(hoverHit);
            }
          }
          return;
        }

        if (this.realtime && typeof this.realtime.notifyInteraction === 'function') {
          this.realtime.notifyInteraction(true);
        }
        const dx = e.clientX - this.lastPointer.x;
        const dy = e.clientY - this.lastPointer.y;
        this.lastPointer = { x: e.clientX, y: e.clientY };

        if (this.dragMode === 'orbit') {
          if (this.walkMode) {
            this._lookAroundWalk(dx, dy);
          } else {
            this._orbit(dx, dy, true);
          }
        } else if (this.dragMode === 'pan') {
          this._pan(dx, dy, true);
        }
      });

      const endDrag = (e) => {
        if (this.sketchup && this.sketchup.isSketchupMode()) {
          this.sketchup.onPointerUp(e);
          return;
        }
        const wasPinch = this.dragMode === 'pinch';
        this.activePointers.delete(e.pointerId);
        try {
          dom.releasePointerCapture(e.pointerId);
        } catch (_) {
          /* ignore */
        }

        if (this.activePointers.size === 1) {
          const rem = Array.from(this.activePointers.values())[0];
          this.lastPointer = { x: rem.x, y: rem.y };
          this.dragMode = 'orbit';
          this.pinchState = null;
          return;
        }

        this.pinchState = null;
        const movedDist = Math.hypot(
          e.clientX - this.pointerDownPos.x,
          e.clientY - this.pointerDownPos.y
        );

        if (this.dragMode) {
          this.dragMode = null;
          this.container.classList.remove('is-dragging');
        }

        // Click / Tap đơn (< 8px) vào công trình nổi bật -> mở Popup Thông Tin Kiến Trúc
        if (!wasPinch && e.type === 'pointerup' && (e.button === 0 || e.pointerType === 'touch') && movedDist < 8.0) {
          this._setRaycasterFromClient(e.clientX, e.clientY);
          const picked = this.streamer.pickLandmark(this.raycaster);
          if (picked && this.minimapHud) {
            this.minimapHud.showLandmarkPopup(picked.meta);
            this._updateGpsHud(picked.point);
          }
        }
      };
      dom.addEventListener('pointerup', endDrag);
      dom.addEventListener('pointercancel', endDrag);

      // Zoom-to-Cursor Raycast chuẩn SketchUp có giảm chấn mượt
      dom.addEventListener(
        'wheel',
        (e) => {
          if (this.sketchup && this.sketchup.isSketchupMode()) {
            this.sketchup.onWheel(e);
            return;
          }
          e.preventDefault();
          if (this.minimapHud && this.minimapHud.tourActive) {
            this.minimapHud.stopTour();
          }
          this.flightAnim = null;
          if (this.realtime && typeof this.realtime.notifyInteraction === 'function') {
            this.realtime.notifyInteraction(false);
          }
          const nowWheel = performance.now();
          let hit = null;
          if (
            this._lastWheelHit &&
            nowWheel - this._lastWheelHit.time < 120 &&
            Math.hypot(e.clientX - this._lastWheelHit.x, e.clientY - this._lastWheelHit.y) < 8
          ) {
            hit = this._lastWheelHit.point;
          } else {
            hit = this._pickSmartPivot(e.clientX, e.clientY) || this.target.clone();
            this._lastWheelHit = { x: e.clientX, y: e.clientY, time: nowWheel, point: hit.clone() };
            this._showPivotIndicator(hit);
          }
          this._zoomGoalPoint.copy(hit);
          const normDelta = THREE.MathUtils.clamp(-e.deltaY / 120.0, -2.5, 2.5);
          this._zoomVel = THREE.MathUtils.clamp(this._zoomVel + normDelta * 0.16, -0.55, 0.55);

          if (this.walkMode && e.deltaY > 0) {
            const camAGL = this.camera.position.y - this.sampleGroundY(this.camera.position.x, this.camera.position.z);
            if (camAGL > 22.0 || this._zoomVel < -0.24) {
              this.setWalkMode(false);
            }
          }
          this._updateGpsHud(hit);
        },
        { passive: false }
      );

      // Flycam W/A/S/D + Q/E + Mũi tên + V (Dạo bộ) / L (Nhãn) / F (Sương mù) / G (Đồ họa) & Bộ phím tắt SketchUp
      window.addEventListener('keydown', (e) => {
        if (this.sketchup && this.sketchup.isSketchupMode()) {
          if (this.sketchup.onKeyDown(e)) return;
        }
        if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
        if (e.code === 'Escape') {
          if (this.walkMode) this.setWalkMode(false);
          if (this.minimapHud) {
            this.minimapHud.hideLandmarkPopup();
            if (this.minimapHud.tourActive) this.minimapHud.stopTour();
          }
        }
        if (!e.ctrlKey && !e.metaKey && !e.altKey && !e.repeat) {
          if (e.code === 'KeyF') {
            this.toggleFog();
            return;
          }
          if (e.code === 'KeyG') {
            this.cycleQualityPreset();
            return;
          }
          if (e.code === 'KeyV') {
            this.toggleWalkMode();
            return;
          }
          if (e.code === 'KeyL') {
            if (this.streamer && typeof this.streamer.setLabelsVisible === 'function') {
              const nextVis = !this.streamer.labelsVisible;
              this.streamer.setLabelsVisible(nextVis);
              const chk = document.getElementById('toggle-labels-layer');
              if (chk) chk.checked = nextVis;
              if (window.dalatAtlasHud) {
                window.dalatAtlasHud.showToast(nextVis ? '🏷 Nhãn địa danh 3D: HIỆN (L)' : '🏷 Nhãn địa danh 3D: ẨN (L)');
              }
            }
            return;
          }
        }
        if (e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey && e.code === 'KeyS') {
          if (this.sketchup) {
            e.preventDefault();
            this.sketchup.toggleShortcutsModal();
            return;
          }
        }
        if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(e.code)) {
          e.preventDefault();
        }
        this.keys.add(e.code);
      });
      window.addEventListener('keyup', (e) => {
        if (this.sketchup) this.sketchup.onKeyUp(e);
        this.keys.delete(e.code);
      });

      window.addEventListener('resize', () => {
        if (this.camera.isPerspectiveCamera) {
          this.camera.aspect = window.innerWidth / window.innerHeight;
          this.camera.updateProjectionMatrix();
        }
        if (this.sketchup) this.sketchup.onResize();
        if (this.realtime) {
          this.realtime.onResize();
        } else {
          this.renderer.setSize(window.innerWidth, window.innerHeight);
        }
        this._syncFogUi();
        this._syncRealtimeUi();
      });
    }

    _orbit(dx, dy, recordVel = false) {
      const dTheta = -dx * 0.0055;
      const dPhi = -dy * 0.0055;
      const offset = new THREE.Vector3().subVectors(this.camera.position, this.target);
      const spherical = new THREE.Spherical().setFromVector3(offset);
      spherical.theta += dTheta;
      spherical.phi = Math.max(0.08, Math.min(Math.PI * 0.485, spherical.phi + dPhi));
      offset.setFromSpherical(spherical);
      this.camera.position.copy(this.target).add(offset);
      this.clampCameraAboveGround(1.65);
      this.camera.up.set(0, 1, 0);
      this.camera.lookAt(this.target);
      if (recordVel) {
        this._orbitVel.theta = THREE.MathUtils.clamp(dTheta * 0.55, -0.06, 0.06);
        this._orbitVel.phi = THREE.MathUtils.clamp(dPhi * 0.55, -0.05, 0.05);
      }
    }

    _lookAroundWalk(dx, dy) {
      const lookVec = new THREE.Vector3().subVectors(this.target, this.camera.position);
      const dist = Math.max(12.0, lookVec.length());
      const sph = new THREE.Spherical().setFromVector3(lookVec);
      sph.theta -= dx * 0.0044;
      sph.phi = THREE.MathUtils.clamp(sph.phi + dy * 0.0044, 0.16, Math.PI - 0.16);
      lookVec.setFromSpherical(sph).setLength(dist);
      this.target.copy(this.camera.position).add(lookVec);
      this.camera.up.set(0, 1, 0);
      this.camera.lookAt(this.target);
    }

    _pan(dx, dy, recordVel = false) {
      const dist = this.camera.position.distanceTo(this.target);
      const speed = Math.max(0.15, dist * 0.0014);

      const forward = new THREE.Vector3();
      this.camera.getWorldDirection(forward);
      forward.y = 0;
      if (forward.lengthSq() < 1e-6) forward.set(0, 0, -1);
      forward.normalize();

      const right = new THREE.Vector3().crossVectors(forward, new THREE.Vector3(0, 1, 0)).normalize();
      const move = new THREE.Vector3()
        .addScaledVector(right, -dx * speed)
        .addScaledVector(forward, dy * speed);

      this.camera.position.add(move);
      this.target.add(move);
      this.clampCameraAboveGround(1.65);
      this.camera.up.set(0, 1, 0);
      this.camera.lookAt(this.target);
      this._updateGpsHud(this.target);
      if (recordVel) {
        this._panVel.copy(move).multiplyScalar(0.45);
      }
    }

    _updateCameraDamping(dt) {
      if (this.sketchup && this.sketchup.isSketchupMode()) return;
      if (this.flightAnim) return;
      const damp = Math.exp(-14.0 * dt);
      let changed = false;

      if (!this.dragMode && (Math.abs(this._orbitVel.theta) > 1e-5 || Math.abs(this._orbitVel.phi) > 1e-5)) {
        const offset = new THREE.Vector3().subVectors(this.camera.position, this.target);
        const spherical = new THREE.Spherical().setFromVector3(offset);
        spherical.theta += this._orbitVel.theta;
        spherical.phi = Math.max(0.08, Math.min(Math.PI * 0.485, spherical.phi + this._orbitVel.phi));
        offset.setFromSpherical(spherical);
        this.camera.position.copy(this.target).add(offset);
        this._orbitVel.theta *= damp;
        this._orbitVel.phi *= damp;
        if (Math.abs(this._orbitVel.theta) < 1e-5) this._orbitVel.theta = 0;
        if (Math.abs(this._orbitVel.phi) < 1e-5) this._orbitVel.phi = 0;
        changed = true;
      }

      if (!this.dragMode && this._panVel.lengthSq() > 1e-5) {
        this.camera.position.add(this._panVel);
        this.target.add(this._panVel);
        this._panVel.multiplyScalar(damp);
        if (this._panVel.lengthSq() < 1e-5) this._panVel.set(0, 0, 0);
        changed = true;
      }

      if (Math.abs(this._zoomVel) > 0.0015) {
        const stepFrac = THREE.MathUtils.clamp(this._zoomVel * Math.min(1.0, dt * 16.0), -0.35, 0.35);
        const vec = new THREE.Vector3().subVectors(this._zoomGoalPoint, this.camera.position);
        const dist = vec.length();
        if (!((dist < 8 && stepFrac > 0) || (dist > 22000 && stepFrac < 0))) {
          this.camera.position.addScaledVector(vec, stepFrac);
          if (stepFrac > 0) {
            this.target.lerp(this._zoomGoalPoint, Math.min(0.35, stepFrac * 1.4));
          }
          changed = true;
        }
        this._zoomVel *= damp;
        if (Math.abs(this._zoomVel) < 0.0015) this._zoomVel = 0;
      }

      if (changed) {
        this.clampCameraAboveGround(this.walkMode ? 1.75 : 1.65);
        this.camera.up.set(0, 1, 0);
        this.camera.lookAt(this.target);
        this._updateGpsHud(this.target);
      }
    }

    _updateFlycam(dt) {
      const hasTouch =
        Math.abs(this.touchFly.x) > 0.04 ||
        Math.abs(this.touchFly.y) > 0.04 ||
        this.touchFly.elev !== 0;
      const moveKeys =
        this.keys.has('KeyW') || this.keys.has('KeyS') || this.keys.has('KeyA') || this.keys.has('KeyD') ||
        this.keys.has('KeyE') || this.keys.has('KeyQ') ||
        this.keys.has('ArrowUp') || this.keys.has('ArrowDown') || this.keys.has('ArrowLeft') || this.keys.has('ArrowRight');

      const desiredVel = new THREE.Vector3();
      if (moveKeys || hasTouch) {
        const boost = this.keys.has('ShiftLeft') || this.keys.has('ShiftRight') ? 2.8 : 1.0;
        const precision = this.keys.has('AltLeft') || this.keys.has('AltRight') ? 0.30 : 1.0;

        const forward = new THREE.Vector3();
        this.camera.getWorldDirection(forward);
        if (this.walkMode) {
          forward.y = 0;
          if (forward.lengthSq() < 1e-6) forward.set(0, 0, -1);
          forward.normalize();
        }
        const right = new THREE.Vector3().crossVectors(forward, new THREE.Vector3(0, 1, 0)).normalize();

        let speed;
        if (this.walkMode) {
          speed = (boost > 1.0 ? 18.0 : 8.5) * precision;
        } else {
          const groundY = this.sampleGroundY(this.camera.position.x, this.camera.position.z);
          const agl = Math.max(2.0, this.camera.position.y - groundY);
          speed = THREE.MathUtils.clamp(agl * 1.45, 14.0, 1150.0) * boost * precision;
        }

        if (this.keys.has('KeyW') || this.keys.has('ArrowUp')) desiredVel.addScaledVector(forward, speed);
        if (this.keys.has('KeyS') || this.keys.has('ArrowDown')) desiredVel.addScaledVector(forward, -speed);
        if (this.keys.has('KeyD') || this.keys.has('ArrowRight')) desiredVel.addScaledVector(right, speed);
        if (this.keys.has('KeyA') || this.keys.has('ArrowLeft')) desiredVel.addScaledVector(right, -speed);
        if (!this.walkMode) {
          if (this.keys.has('KeyE')) desiredVel.y += speed * 0.75;
          if (this.keys.has('KeyQ')) desiredVel.y -= speed * 0.75;
        }

        if (hasTouch) {
          desiredVel.addScaledVector(forward, -this.touchFly.y * speed * 1.1);
          desiredVel.addScaledVector(right, this.touchFly.x * speed * 1.1);
          if (!this.walkMode) desiredVel.y += this.touchFly.elev * speed * 0.8;
        }
      }

      const blend = 1.0 - Math.exp(-12.0 * dt);
      this._flyVel.lerp(desiredVel, blend);

      if (this._flyVel.lengthSq() > 1e-4) {
        if (this.minimapHud && this.minimapHud.tourActive) {
          this.minimapHud.stopTour();
        }
        this.flightAnim = null;
        if (this.realtime && typeof this.realtime.notifyInteraction === 'function') {
          this.realtime.notifyInteraction(false);
        }
        this.camera.position.addScaledVector(this._flyVel, dt);
        this.target.addScaledVector(this._flyVel, dt);
        if (this.walkMode) {
          const gY = this.sampleGroundY(this.camera.position.x, this.camera.position.z);
          const nextEye = gY + 1.75;
          const dy = nextEye - this.camera.position.y;
          this.camera.position.y = nextEye;
          this.target.y += dy * 0.85;
        } else {
          this.clampCameraAboveGround(1.65);
        }
        this.camera.up.set(0, 1, 0);
        this.camera.lookAt(this.target);
        this._updateGpsHud(this.target);
      } else {
        this._flyVel.set(0, 0, 0);
      }
    }

    _updateFlightAnimation() {
      if (!this.flightAnim) return;
      const anim = this.flightAnim;
      const elapsed = performance.now() - anim.startTime;
      const rawT = Math.min(1.0, elapsed / anim.duration);
      const t = rawT < 0.5 ? 4 * rawT * rawT * rawT : 1 - Math.pow(-2 * rawT + 2, 3) / 2;

      this.camera.position.lerpVectors(anim.fromPos, anim.toPos, t);
      this.target.lerpVectors(anim.fromTarget, anim.toTarget, t);
      if (this.camera.isPerspectiveCamera) {
        this.camera.fov = THREE.MathUtils.lerp(anim.fromFov, anim.toFov, t);
        this.camera.updateProjectionMatrix();
      }
      this.camera.up.set(0, 1, 0);
      this.camera.lookAt(this.target);

      if (rawT >= 1.0) {
        const doneCb = anim.onComplete;
        this.flightAnim = null;
        this._updateGpsHud(this.target);
        if (doneCb) doneCb();
      }
    }

    _bindMobilePad() {
      const flyBtn = document.getElementById('quick-flypad-btn');
      const pad = document.getElementById('dalat-mobile-pad');
      const joyBase = document.getElementById('dalat-joy-base');
      const joyKnob = document.getElementById('dalat-joy-knob');
      const btnUp = document.getElementById('dalat-elev-up');
      const btnDown = document.getElementById('dalat-elev-down');

      if (flyBtn && pad) {
        flyBtn.addEventListener('click', () => {
          const show = pad.classList.toggle('hidden') === false;
          flyBtn.classList.toggle('is-active', show);
          flyBtn.setAttribute('aria-pressed', String(show));
          if (show && window.innerWidth <= 900) {
            const panel = document.getElementById('control-panel');
            if (panel) panel.classList.add('collapsed');
            document.body.classList.remove('mobile-drawer-open');
          }
        });
      }

      if (joyBase && joyKnob) {
        let joyPtr = null;
        const maxR = 34;
        const updateStick = (clientX, clientY) => {
          const rect = joyBase.getBoundingClientRect();
          const cx = rect.left + rect.width * 0.5;
          const cy = rect.top + rect.height * 0.5;
          let dx = clientX - cx;
          let dy = clientY - cy;
          const dist = Math.hypot(dx, dy);
          if (dist > maxR) {
            dx = (dx / dist) * maxR;
            dy = (dy / dist) * maxR;
          }
          joyKnob.style.transform = `translate(${dx.toFixed(1)}px, ${dy.toFixed(1)}px)`;
          this.touchFly.x = dx / maxR;
          this.touchFly.y = dy / maxR;
        };
        const resetStick = () => {
          joyPtr = null;
          joyKnob.style.transform = 'translate(0px, 0px)';
          this.touchFly.x = 0;
          this.touchFly.y = 0;
        };
        joyBase.addEventListener('pointerdown', (e) => {
          e.stopPropagation();
          joyPtr = e.pointerId;
          try {
            joyBase.setPointerCapture(e.pointerId);
          } catch (_) {}
          updateStick(e.clientX, e.clientY);
        });
        joyBase.addEventListener('pointermove', (e) => {
          if (e.pointerId === joyPtr) updateStick(e.clientX, e.clientY);
        });
        joyBase.addEventListener('pointerup', (e) => {
          if (e.pointerId === joyPtr) resetStick();
        });
        joyBase.addEventListener('pointercancel', (e) => {
          if (e.pointerId === joyPtr) resetStick();
        });
      }

      const bindHoldElev = (btn, dir) => {
        if (!btn) return;
        const start = (e) => {
          e.preventDefault();
          e.stopPropagation();
          this.touchFly.elev = dir;
          btn.classList.add('is-pressed');
        };
        const stop = () => {
          if (this.touchFly.elev === dir) this.touchFly.elev = 0;
          btn.classList.remove('is-pressed');
        };
        btn.addEventListener('pointerdown', start);
        btn.addEventListener('pointerup', stop);
        btn.addEventListener('pointercancel', stop);
        btn.addEventListener('pointerleave', stop);
      };
      bindHoldElev(btnUp, 1);
      bindHoldElev(btnDown, -1);
    }

    _bindUi() {
      const toggleBtn = document.getElementById('toggle-panel-btn');
      const panel = document.getElementById('control-panel');
      if (toggleBtn && panel) {
        toggleBtn.addEventListener('click', () => {
          const collapsed = panel.classList.toggle('collapsed');
          document.body.classList.toggle('mobile-drawer-open', !collapsed);
        });
      }

      // Nút Bật / Tắt Sương mù nhanh trên thanh trên & trong bảng điều khiển
      const quickFogBtn = document.getElementById('quick-fog-btn');
      if (quickFogBtn) {
        quickFogBtn.addEventListener('click', () => this.toggleFog());
      }
      const fogSwitchBtn = document.getElementById('fog-toggle-btn');
      if (fogSwitchBtn) {
        fogSwitchBtn.addEventListener('click', () => this.toggleFog());
      }
      const fogSlider = document.getElementById('fog-density-slider');
      if (fogSlider) {
        fogSlider.addEventListener('input', () => {
          this.setFogDensityPercent(Number(fogSlider.value));
        });
      }
      document.querySelectorAll('.fog-chip[data-fog-pct]').forEach((chip) => {
        chip.addEventListener('click', () => {
          this.setFogDensityPercent(Number(chip.dataset.fogPct));
        });
      });

      // Chế độ chất lượng Đồ họa Realtime & Adaptive FPS
      const quickQualityBtn = document.getElementById('quick-quality-btn');
      if (quickQualityBtn) {
        quickQualityBtn.addEventListener('click', () => this.cycleQualityPreset());
      }
      document.querySelectorAll('#quality-grid .quality-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          this.setQualityPreset(btn.dataset.quality);
        });
      });

      const autoFpsToggle = document.getElementById('auto-fps-toggle');
      if (autoFpsToggle) {
        autoFpsToggle.addEventListener('change', () => {
          if (this.realtime) {
            this.realtime.setAutoFps(autoFpsToggle.checked);
            this._syncRealtimeUi();
          }
        });
      }

      const bloomToggle = document.getElementById('bloom-toggle');
      if (bloomToggle) {
        bloomToggle.addEventListener('change', () => {
          if (this.realtime) {
            this.realtime.setBloomEnabled(bloomToggle.checked);
            this._syncRealtimeUi();
          }
        });
      }

      const shadowsToggle = document.getElementById('shadows-toggle');
      if (shadowsToggle) {
        shadowsToggle.addEventListener('change', () => {
          if (this.realtime) {
            this.realtime.setShadowsEnabled(shadowsToggle.checked);
            this._syncRealtimeUi();
          }
        });
      }

      document.querySelectorAll('#climate-grid .preset-btn').forEach((btn) => {
        btn.addEventListener('click', () => {
          this.applyClimate(btn.dataset.climate);
        });
      });

      const solarSlider = document.getElementById('solar-time-slider');
      if (solarSlider) {
        solarSlider.addEventListener('input', () => {
          this.setSolarHour(Number(solarSlider.value));
        });
      }

      const SKY_MODE_LABELS = {
        auto: 'Tự động',
        morning: 'Bình minh',
        day: 'Mây xanh',
        sunset: 'Hoàng hôn',
        dusk: 'Chạng vạng',
        night: 'Đêm sao',
      };
      document.querySelectorAll('#sky-grid .sky-chip').forEach((btn) => {
        btn.addEventListener('click', () => {
          const mode = btn.dataset.sky || 'auto';
          if (this.realtime && typeof this.realtime.setSkyOverride === 'function') {
            this.realtime.setSkyOverride(mode);
          }
          document.querySelectorAll('#sky-grid .sky-chip').forEach((b) => {
            b.classList.toggle('active', b.dataset.sky === mode);
          });
          const tag = document.getElementById('sky-mode-tag');
          if (tag) tag.textContent = SKY_MODE_LABELS[mode] || mode;
        });
      });

      document.querySelectorAll('input[data-layer]').forEach((chk) => {
        chk.addEventListener('change', () => {
          if (chk.dataset.layer === 'labels') {
            if (typeof this.streamer.setLabelsVisible === 'function') {
              this.streamer.setLabelsVisible(chk.checked);
            }
            return;
          }
          this.streamer.setLayerVisible(chk.dataset.layer, chk.checked);
          if (chk.dataset.layer === 'roads' && this.trafficStreamer) {
            this.trafficStreamer.setVisible(chk.checked);
          }
        });
      });

      const walkBtn = document.getElementById('quick-walk-btn');
      if (walkBtn) {
        walkBtn.addEventListener('click', () => this.toggleWalkMode());
      }
      const compassBtn = document.getElementById('compass-widget');
      if (compassBtn) {
        compassBtn.addEventListener('click', () => this.alignNorth());
      }

      const refreshBtn = document.getElementById('refresh-index-btn');
      if (refreshBtn) {
        refreshBtn.addEventListener('click', () => {
          this._refreshWorldIndexAndUi();
        });
      }

      const resetBtn = document.getElementById('reset-view-btn');
      if (resetBtn) {
        resetBtn.addEventListener('click', () => {
          if (this.minimapHud && this.minimapHud.tourActive) {
            this.minimapHud.stopTour();
          }
          if (this.cameraPresets.length > 0) {
            this.flyToPreset(this.cameraPresets[0]);
          }
        });
      }
    }

    _animate() {
      requestAnimationFrame(() => this._animate());
      const dt = Math.min(this.clock.getDelta(), 0.1);
      const elapsed = this.clock.elapsedTime;
      const now = performance.now();

      if (this.sketchup && this.sketchup.isSketchupMode()) {
        this.sketchup.update(dt);
      } else {
        this._updateFlycam(dt);
        this._updateCameraDamping(dt);
      }
      this._updateFlightAnimation();
      this._updatePivotIndicator(dt);
      this._updateCompassUi();
      const isDraggingNow = this.isPointerInteracting();
      if (isDraggingNow && this.realtime && typeof this.realtime.notifyInteraction === 'function') {
        this.realtime.notifyInteraction(true);
      }
      const isRealtimeInteracting = Boolean(
        isDraggingNow || (this.realtime && this.realtime._isInteracting)
      );
      if (this.streamer && typeof this.streamer.setInteractionPaused === 'function') {
        this.streamer.setInteractionPaused(isDraggingNow);
      }
      this._updateFogTransition(dt);
      this.streamer.update(dt, elapsed, this.camera.position);
      if (this.trafficStreamer) this.trafficStreamer.update(dt, isRealtimeInteracting);
      if (this.pbrLibrary) this.pbrLibrary.update(dt);
      if (this.ultraHdSatellite) this.ultraHdSatellite.update(this.camera, this.target, dt, isRealtimeInteracting);

      // Cập nhật LOD theo khoảng cách Camera & Minimap Radar (giãn nhịp khi đang kéo/bay)
      const lodInterval = isRealtimeInteracting ? 450 : 180;
      if (now - this._lodLastTime >= lodInterval && !isDraggingNow) {
        if (this._coreReady) {
          this.streamer.updateCameraLod(this.camera.position);
        }
        if (this.minimapHud) this.minimapHud.update();
        this._lodLastTime = now;
      }

      const fpsWindowMs = now - this._fpsLastTime;
      if (fpsWindowMs >= 650 && this._fpsFrames > 0) {
        const fps = Math.max(1, Math.round((this._fpsFrames * 1000) / fpsWindowMs));
        if (this.realtime) {
          this.realtime.reportFpsSample(fps, fpsWindowMs / 1000.0);
          this._syncRealtimeUi();
        }
        const fpsEl = document.getElementById('fps-badge');
        if (fpsEl) {
          fpsEl.textContent = `${fps} FPS`;
          fpsEl.className = fps >= 45 ? 'chip chip-emerald' : 'chip chip-amber';
        }
        this._fpsFrames = 0;
        this._fpsLastTime = now;
      }

      if (this.realtime) {
        this.realtime.renderFrame(elapsed, this.sunOffsetVec);
      } else {
        this.renderer.render(this.scene, this.camera);
      }

      this._fpsFrames++;
    }
  }

  window.addEventListener('DOMContentLoaded', () => {
    const errOverlay = document.getElementById('error-overlay');
    if (typeof window.THREE === 'undefined') {
      if (errOverlay) {
        errOverlay.classList.remove('hidden');
        errOverlay.textContent =
          'Không thể nạp Three.js r128 từ CDN. Vui lòng kiểm tra kết nối mạng hoặc cung cấp three.min.js nội bộ.';
      }
      return;
    }
    const container = document.getElementById('viewport-container');
    window.dalatEngine = new DalatWorldEngine(container);
  });
})();
