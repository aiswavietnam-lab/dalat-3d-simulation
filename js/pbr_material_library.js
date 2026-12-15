/**
 * pbr_material_library.js — Hệ Thống Vật Liệu Bề Mặt PBR Dùng Chung & Bù UV Tự Động
 * Dự án: DALAT_3D_SIMULATION (Three.js r128)
 * ============================================================================
 * - Nâng cấp hàng ngàn vật liệu màu solid trong 532+ tệp GLB & Procedural Fallback
 *   lên vật liệu PBR quét thật (Poly Haven CC0 nén nhẹ 512px Albedo + NormalGL + Roughness).
 * - Material Pooling: Tái sử dụng chung thực thể MeshStandardMaterial giữa các ô Tile,
 *   giúp tiết kiệm VRAM, tránh biên dịch lặp shader và giữ vững FPS ổn định.
 * - Tangent-Slope Metric UV: Tự động sinh tọa độ UV chuẩn tỉ lệ mét thực theo phương ngang
 *   tường & độ dốc mái cho hơn 6.200 khối công trình/biệt thự/cây xanh chưa có TEXCOORD_0.
 * - PMREM Sky Reflection: Tạo bản đồ phản xạ môi trường bầu trời cao nguyên theo từng
 *   khí hậu (Sương sớm / Trưa nắng / Hoàng hôn / Đêm phố núi) giúp kính màu, mái ngói,
 *   kim loại và mặt Hồ Xuân Hương phản chiếu ánh sáng chân thực mà không tốn chi phí render.
 */

(function (global) {
  'use strict';

  const PBR_BASE_URL = './assets/pbr';

  const SURFACE_ARCHETYPES = {
    stone_masonry: {
      albedo: 'stone_masonry_albedo.jpg',
      normal: 'stone_masonry_normal.jpg',
      rough: 'stone_masonry_rough.jpg',
      tileScaleM: 2.5,
      roughness: 0.86,
      metalness: 0.03,
      normalScale: 1.48,
      envIntensity: 0.48,
      minLum: 0.055,
      colorBoost: 1.08,
    },
    granite_paver: {
      albedo: 'granite_paver_albedo.jpg',
      normal: 'granite_paver_normal.jpg',
      rough: 'granite_paver_rough.jpg',
      tileScaleM: 2.4,
      roughness: 0.72,
      metalness: 0.05,
      normalScale: 0.95,
      envIntensity: 0.68,
      minLum: 0.06,
      colorBoost: 1.12,
    },
    heritage_stucco: {
      albedo: 'heritage_stucco_albedo.jpg',
      normal: 'heritage_stucco_normal.jpg',
      rough: 'heritage_stucco_rough.jpg',
      tileScaleM: 3.2,
      roughness: 0.8,
      metalness: 0.02,
      normalScale: 0.92,
      envIntensity: 0.5,
      minLum: 0.05,
      colorBoost: 1.08,
    },
    arch_concrete: {
      albedo: 'arch_concrete_albedo.jpg',
      normal: 'arch_concrete_normal.jpg',
      rough: 'arch_concrete_rough.jpg',
      tileScaleM: 3.4,
      roughness: 0.82,
      metalness: 0.03,
      normalScale: 0.92,
      envIntensity: 0.55,
      minLum: 0.055,
      colorBoost: 1.12,
    },
    clay_brick: {
      albedo: 'clay_brick_albedo.jpg',
      normal: 'clay_brick_normal.jpg',
      rough: 'clay_brick_rough.jpg',
      tileScaleM: 2.0,
      roughness: 0.83,
      metalness: 0.02,
      normalScale: 1.12,
      envIntensity: 0.52,
      minLum: 0.055,
      colorBoost: 1.16,
    },
    terracotta_paver: {
      albedo: 'terracotta_paver_albedo.jpg',
      normal: 'terracotta_paver_normal.jpg',
      rough: 'terracotta_paver_rough.jpg',
      tileScaleM: 2.2,
      roughness: 0.74,
      metalness: 0.03,
      normalScale: 0.98,
      envIntensity: 0.62,
      minLum: 0.055,
      colorBoost: 1.14,
    },
    clay_roof: {
      albedo: 'clay_roof_albedo.jpg',
      normal: 'clay_roof_normal.jpg',
      rough: 'clay_roof_rough.jpg',
      tileScaleM: 1.75,
      roughness: 0.72,
      metalness: 0.03,
      normalScale: 1.48,
      envIntensity: 0.65,
      minLum: 0.05,
      colorBoost: 1.05,
    },
    glazed_roof: {
      albedo: 'clay_roof_albedo.jpg',
      normal: 'clay_roof_normal.jpg',
      rough: 'clay_roof_rough.jpg',
      tileScaleM: 1.65,
      roughness: 0.24,
      metalness: 0.08,
      normalScale: 1.24,
      envIntensity: 1.18,
      minLum: 0.05,
      colorBoost: 1.12,
    },
    slate_roof: {
      albedo: 'slate_roof_albedo.jpg',
      normal: 'slate_roof_normal.jpg',
      rough: 'slate_roof_rough.jpg',
      tileScaleM: 2.0,
      roughness: 0.68,
      metalness: 0.06,
      normalScale: 1.35,
      envIntensity: 0.70,
      minLum: 0.05,
      colorBoost: 1.04,
    },
    corrugated_metal: {
      albedo: 'corrugated_metal_albedo.jpg',
      normal: 'corrugated_metal_normal.jpg',
      rough: 'corrugated_metal_rough.jpg',
      tileScaleM: 1.85,
      roughness: 0.46,
      metalness: 0.44,
      normalScale: 1.18,
      envIntensity: 0.96,
      minLum: 0.05,
      colorBoost: 1.04,
    },
    fine_wood: {
      albedo: 'fine_wood_albedo.jpg',
      normal: 'fine_wood_normal.jpg',
      rough: 'fine_wood_rough.jpg',
      tileScaleM: 1.8,
      roughness: 0.66,
      metalness: 0.04,
      normalScale: 0.75,
      envIntensity: 0.65,
      minLum: 0.045,
      colorBoost: 1.2,
    },
    tree_bark: {
      albedo: 'tree_bark_albedo.jpg',
      normal: 'tree_bark_normal.jpg',
      rough: 'tree_bark_rough.jpg',
      tileScaleM: 1.15,
      roughness: 0.9,
      metalness: 0.0,
      normalScale: 1.0,
      envIntensity: 0.42,
      minLum: 0.045,
      colorBoost: 1.22,
    },
    road_asphalt: {
      albedo: 'road_asphalt_albedo.jpg',
      normal: 'road_asphalt_normal.jpg',
      rough: 'road_asphalt_rough.jpg',
      tileScaleM: 3.8,
      roughness: 0.78,
      metalness: 0.05,
      normalScale: 0.94,
      envIntensity: 0.72,
      minLum: 0.048,
      colorBoost: 1.28,
    },
    greenhouse_poly: {
      albedo: null,
      normal: null,
      rough: null,
      tileScaleM: 2.8,
      roughness: 0.24,
      metalness: 0.08,
      normalScale: 0.35,
      envIntensity: 1.32,
      minLum: 0.14,
      colorBoost: 1.08,
      emissiveHex: '#FFAF45',
      emissiveIntensity: 0.42,
    },
    lush_grass: {
      albedo: 'lush_grass_albedo.jpg',
      normal: 'lush_grass_normal.jpg',
      rough: 'lush_grass_rough.jpg',
      tileScaleM: 4.5,
      roughness: 0.88,
      metalness: 0.0,
      normalScale: 0.82,
      envIntensity: 0.45,
      minLum: 0.045,
      colorBoost: 1.18,
    },
    brushed_metal: {
      albedo: 'brushed_metal_albedo.jpg',
      normal: 'brushed_metal_normal.jpg',
      rough: 'brushed_metal_rough.jpg',
      tileScaleM: 1.6,
      roughness: 0.36,
      metalness: 0.72,
      normalScale: 0.48,
      envIntensity: 1.25,
      minLum: 0.05,
      colorBoost: 1.18,
    },
    foliage_canopy: {
      albedo: 'foliage_canopy_albedo.jpg',
      normal: 'foliage_canopy_normal.jpg',
      rough: 'foliage_canopy_rough.jpg',
      tileScaleM: 1.65,
      roughness: 0.76,
      metalness: 0.0,
      normalScale: 0.72,
      envIntensity: 0.5,
      minLum: 0.042,
      colorBoost: 1.18,
    },
    water_ripple: {
      albedo: null,
      normal: 'water_ripple_normal.jpg',
      rough: null,
      tileScaleM: 28.0,
      roughness: 0.16,
      metalness: 0.12,
      normalScale: 0.22,
      envIntensity: 0.65,
      minLum: 0.018,
      colorBoost: 0.96,
    },
    waterfall_foam: {
      albedo: null,
      normal: 'water_ripple_normal.jpg',
      rough: null,
      tileScaleM: 4.0,
      roughness: 0.20,
      metalness: 0.08,
      normalScale: 0.52,
      envIntensity: 0.85,
      minLum: 0.35,
      colorBoost: 1.08,
    },
    glass_reflective: {
      albedo: null,
      normal: null,
      rough: null,
      tileScaleM: 2.0,
      roughness: 0.14,
      metalness: 0.18,
      normalScale: 0.18,
      envIntensity: 1.65,
      minLum: 0.04,
      colorBoost: 1.04,
    },
    warm_window_2700k: {
      albedo: null,
      normal: null,
      rough: null,
      tileScaleM: 2.0,
      roughness: 0.16,
      metalness: 0.14,
      normalScale: 0.18,
      envIntensity: 1.45,
      minLum: 0.045,
      colorBoost: 1.02,
      emissiveHex: '#FFAE4D',
      emissiveIntensity: 1.15,
    },
    hydrangea_bloom: {
      albedo: null,
      normal: 'foliage_canopy_normal.jpg',
      rough: 'foliage_canopy_rough.jpg',
      tileScaleM: 1.4,
      roughness: 0.70,
      metalness: 0.0,
      normalScale: 0.82,
      envIntensity: 0.52,
      minLum: 0.06,
      colorBoost: 1.12,
    },
    bronze_patina: {
      albedo: null,
      normal: 'brushed_metal_normal.jpg',
      rough: 'brushed_metal_rough.jpg',
      tileScaleM: 1.5,
      roughness: 0.42,
      metalness: 0.76,
      normalScale: 0.65,
      envIntensity: 1.32,
      minLum: 0.045,
      colorBoost: 1.06,
    },
    basalt_wet_cliff: {
      albedo: 'stone_masonry_albedo.jpg',
      normal: 'stone_masonry_normal.jpg',
      rough: 'stone_masonry_rough.jpg',
      tileScaleM: 2.8,
      roughness: 0.46,
      metalness: 0.06,
      normalScale: 1.45,
      envIntensity: 0.52,
      minLum: 0.02,
      colorBoost: 0.65,
    },
    facade_cream_shutters: {
      albedo: 'dalat_facade_cream_shutters_albedo.jpg',
      normal: 'dalat_facade_cream_shutters_normal.jpg',
      rough: 'dalat_facade_cream_shutters_rough.jpg',
      emissive: 'dalat_facade_cream_shutters_emissive.jpg',
      emissiveHex: '#FFB454',
      emissiveIntensity: 0.95,
      tileScaleM: 9.9,
      roughness: 0.85,
      metalness: 0.04,
      normalScale: 0.92,
      envIntensity: 0.85,
      minLum: 0.08,
      colorBoost: 1.02,
      preserveAlbedoColor: true,
    },
    facade_french_ochre: {
      albedo: 'dalat_facade_french_ochre_albedo.jpg',
      normal: 'dalat_facade_french_ochre_normal.jpg',
      rough: 'dalat_facade_french_ochre_rough.jpg',
      emissive: 'dalat_facade_french_ochre_emissive.jpg',
      emissiveHex: '#FFB454',
      emissiveIntensity: 0.95,
      tileScaleM: 9.9,
      roughness: 0.86,
      metalness: 0.04,
      normalScale: 0.94,
      envIntensity: 0.82,
      minLum: 0.08,
      colorBoost: 1.02,
      preserveAlbedoColor: true,
    },
    facade_shophouse_modern: {
      albedo: 'dalat_facade_shophouse_modern_albedo.jpg',
      normal: 'dalat_facade_shophouse_modern_normal.jpg',
      rough: 'dalat_facade_shophouse_modern_rough.jpg',
      emissive: 'dalat_facade_shophouse_modern_emissive.jpg',
      emissiveHex: '#FFB960',
      emissiveIntensity: 0.95,
      tileScaleM: 9.9,
      roughness: 0.82,
      metalness: 0.06,
      normalScale: 0.88,
      envIntensity: 0.92,
      minLum: 0.08,
      colorBoost: 1.02,
      preserveAlbedoColor: true,
    },
    facade_shopfront_ground: {
      albedo: 'dalat_shopfront_ground_albedo.jpg',
      normal: 'dalat_shopfront_ground_normal.jpg',
      rough: 'dalat_shopfront_ground_rough.jpg',
      emissive: 'dalat_shopfront_ground_emissive.jpg',
      emissiveHex: '#FFAC46',
      emissiveIntensity: 1.05,
      tileScaleM: 3.8,
      roughness: 0.82,
      metalness: 0.06,
      normalScale: 0.95,
      envIntensity: 0.95,
      minLum: 0.08,
      colorBoost: 1.02,
      preserveAlbedoColor: true,
    },
    balcony_railing: {
      albedo: 'dalat_balcony_railing_albedo.png',
      normal: 'dalat_balcony_railing_normal.jpg',
      rough: 'dalat_balcony_railing_rough.jpg',
      tileScaleM: 2.4,
      roughness: 0.48,
      metalness: 0.35,
      normalScale: 0.95,
      envIntensity: 0.88,
      minLum: 0.05,
      colorBoost: 1.0,
      preserveAlbedoColor: true,
      alphaTest: 0.45,
      doubleSide: true,
    },
    facade_terracotta_brick: {
      albedo: 'dalat_facade_terracotta_brick_albedo.jpg',
      normal: 'dalat_facade_terracotta_brick_normal.jpg',
      rough: 'dalat_facade_terracotta_brick_rough.jpg',
      emissive: 'dalat_facade_terracotta_brick_emissive.jpg',
      emissiveHex: '#FFB454',
      emissiveIntensity: 0.95,
      tileScaleM: 9.9,
      roughness: 0.88,
      metalness: 0.03,
      normalScale: 0.98,
      envIntensity: 0.78,
      minLum: 0.08,
      colorBoost: 1.02,
      preserveAlbedoColor: true,
    },
    facade_pastel_rose: {
      albedo: 'dalat_facade_pastel_rose_albedo.jpg',
      normal: 'dalat_facade_pastel_rose_normal.jpg',
      rough: 'dalat_facade_pastel_rose_rough.jpg',
      emissive: 'dalat_facade_pastel_rose_emissive.jpg',
      emissiveHex: '#FFB454',
      emissiveIntensity: 0.95,
      tileScaleM: 9.9,
      roughness: 0.84,
      metalness: 0.04,
      normalScale: 0.92,
      envIntensity: 0.84,
      minLum: 0.08,
      colorBoost: 1.02,
      preserveAlbedoColor: true,
    },
    facade_pine_chalet: {
      albedo: 'dalat_facade_pine_chalet_albedo.jpg',
      normal: 'dalat_facade_pine_chalet_normal.jpg',
      rough: 'dalat_facade_pine_chalet_rough.jpg',
      emissive: 'dalat_facade_pine_chalet_emissive.jpg',
      emissiveHex: '#FFB454',
      emissiveIntensity: 0.95,
      tileScaleM: 9.9,
      roughness: 0.72,
      metalness: 0.05,
      normalScale: 0.96,
      envIntensity: 0.82,
      minLum: 0.08,
      colorBoost: 1.02,
      preserveAlbedoColor: true,
    },
    balcony_railing_balustrade: {
      albedo: 'dalat_railing_balustrade_albedo.png',
      normal: 'dalat_railing_balustrade_normal.jpg',
      rough: 'dalat_railing_balustrade_rough.jpg',
      tileScaleM: 2.4,
      roughness: 0.72,
      metalness: 0.04,
      normalScale: 0.96,
      envIntensity: 0.80,
      minLum: 0.08,
      colorBoost: 1.0,
      preserveAlbedoColor: true,
      alphaTest: 0.42,
      doubleSide: true,
    },
    balcony_railing_wood_slat: {
      albedo: 'dalat_railing_wood_slat_albedo.png',
      normal: 'dalat_railing_wood_slat_normal.jpg',
      rough: 'dalat_railing_wood_slat_rough.jpg',
      tileScaleM: 2.4,
      roughness: 0.62,
      metalness: 0.12,
      normalScale: 0.95,
      envIntensity: 0.84,
      minLum: 0.06,
      colorBoost: 1.02,
      preserveAlbedoColor: true,
      alphaTest: 0.42,
      doubleSide: true,
    },
    balcony_railing_glass_steel: {
      albedo: 'dalat_railing_glass_steel_albedo.png',
      normal: 'dalat_railing_glass_steel_normal.jpg',
      rough: 'dalat_railing_glass_steel_rough.jpg',
      tileScaleM: 2.4,
      roughness: 0.24,
      metalness: 0.42,
      normalScale: 0.85,
      envIntensity: 1.05,
      minLum: 0.08,
      colorBoost: 1.02,
      preserveAlbedoColor: true,
      alphaTest: 0.42,
      doubleSide: true,
    },
  };

  class DalatPbrMaterialLibrary {
    constructor(renderer, scene) {
      this.renderer = renderer;
      this.scene = scene;
      this.texLoader = new THREE.TextureLoader();
      this.hwMaxAnisotropy =
        (renderer && renderer.capabilities && renderer.capabilities.getMaxAnisotropy()) || 1;
      this.maxAnisotropy = Math.min(this.hwMaxAnisotropy, 8);
      this.detailAnisotropy = Math.min(this.hwMaxAnisotropy, 4);
      this.textureCache = new Map();
      this.materialPool = new Map();
      this.sharedNamedMatPool = new Map();
      this.envCache = new Map();
      this.foliageMaterials = new Set();
      this._currentNightFactor = 0.0;
      this._tmpFoliageHsl = { h: 0, s: 0, l: 0 };
      this._tmpFoliageColor = new THREE.Color();
      this._nightFoliageWarmTint = new THREE.Color(0x9a8874);
      this._tmpNightTintScaled = new THREE.Color();
      this.pendingTextures = 0;
      this._texQueue = [];
      this._activeTexLoads = 0;
      this._maxConcurrentTex = 3;
      this.pmremGenerator = null;

      if (renderer && typeof THREE.PMREMGenerator === 'function') {
        try {
          this.pmremGenerator = new THREE.PMREMGenerator(renderer);
          if (typeof this.pmremGenerator.compileCubemapShader === 'function') {
            this.pmremGenerator.compileCubemapShader();
          }
        } catch (_) {
          this.pmremGenerator = null;
        }
      }

      // Khởi tạo sẵn texture mặt nước động dùng chung cho Hồ Xuân Hương, Tuyền Lâm, Đa Nhim
      this.waterNormalMap = this._getTexture('water_ripple_normal.jpg', false);
      this.windUniforms = {
        uWindTime: { value: 0.0 },
      };
      this.foliageNightUniforms = {
        uFoliageNightFactor: { value: 0.0 },
      };
    }

    /**
     * Đăng ký vật liệu tán cây để tự động cân bằng sắc độ & phản xạ môi trường ban đêm (không làm mất màu gốc)
     */
    registerFoliageMaterial(mat, metaOpts = {}) {
      if (!mat || !mat.isMaterial) return;
      mat.userData = mat.userData || {};
      if (!mat.userData._dalatFoliageRegistered) {
        mat.userData._dalatFoliageRegistered = true;
        if (mat.color) {
          if (!mat.userData._baseColor) mat.userData._baseColor = mat.color.clone();
          if (mat.userData._baseColorHex == null) mat.userData._baseColorHex = mat.color.getHex();
        }
        if (mat.userData._baseEnvMapIntensity == null) {
          mat.userData._baseEnvMapIntensity =
            mat.envMapIntensity != null ? mat.envMapIntensity : 0.5;
        }
        if (mat.userData._baseEmissiveIntensity == null) {
          mat.userData._baseEmissiveIntensity =
            mat.emissiveIntensity != null ? mat.emissiveIntensity : 0.0;
        }
      }

      const mName = String(mat.name || '').toLowerCase();
      const autoBlossom =
        /blossom|flower|petal|mai_anh_dao|phuong_tim|jacaranda|cherry|hydrangea|bougainvillea|da_quy|cam_tu_cau/.test(
          mName
        );
      if (metaOpts && metaOpts.isBlossom != null) {
        mat.userData._isBlossomFoliage = Boolean(mat.userData._isBlossomFoliage || metaOpts.isBlossom || autoBlossom);
      } else if (mat.userData._isBlossomFoliage == null) {
        mat.userData._isBlossomFoliage = autoBlossom;
      }

      this.foliageMaterials.add(mat);
      this._applyNightDampingToMaterial(mat, this._currentNightFactor || 0.0);
    }

    _applyNightDampingToMaterial(mat, nightFactor) {
      if (!mat || !mat.userData || !mat.userData._dalatFoliageRegistered) return;
      const baseColor = mat.userData._baseColor;
      const baseEnv =
        mat.userData._baseEnvMapIntensity != null ? mat.userData._baseEnvMapIntensity : 0.5;
      const baseEm =
        mat.userData._baseEmissiveIntensity != null ? mat.userData._baseEmissiveIntensity : 0.0;
      const isBlossom = Boolean(mat.userData._isBlossomFoliage);

      const nf = THREE.MathUtils.clamp(Number(nightFactor) || 0.0, 0.0, 1.0);
      const dampT = nf > 0.3 ? THREE.MathUtils.smoothstep(nf, 0.3, 0.92) : 0.0;

      if (dampT <= 0.001) {
        if (mat.color && baseColor) {
          mat.color.copy(baseColor);
        }
        mat.envMapIntensity = baseEnv;
        if (baseEm > 0) {
          mat.emissiveIntensity = baseEm;
        }
        return;
      }

      // Giảm phản xạ môi trường tán cây ~45-55% khi về đêm để chìm vào bóng đêm tự nhiên
      mat.envMapIntensity = baseEnv * THREE.MathUtils.lerp(1.0, isBlossom ? 0.46 : 0.50, dampT);

      if (mat.color && baseColor) {
        const hsl = this._tmpFoliageHsl;
        const tmpCol = this._tmpFoliageColor;
        tmpCol.copy(baseColor);
        tmpCol.getHSL(hsl);

        if (isBlossom) {
          const nextS = hsl.s * THREE.MathUtils.lerp(1.0, 0.54, dampT);
          const nextL = hsl.l * THREE.MathUtils.lerp(1.0, 0.58, dampT);
          tmpCol.setHSL(hsl.h, nextS, nextL);
          this._tmpNightTintScaled
            .copy(this._nightFoliageWarmTint)
            .multiplyScalar(Math.max(0.28, nextL * 0.86));
          tmpCol.lerp(this._tmpNightTintScaled, dampT * 0.24);
        } else {
          const nextS = hsl.s * THREE.MathUtils.lerp(1.0, 0.78, dampT);
          const nextL = hsl.l * THREE.MathUtils.lerp(1.0, 0.72, dampT);
          tmpCol.setHSL(hsl.h, nextS, nextL);
        }
        mat.color.copy(tmpCol);
      }

      if (baseEm > 0) {
        mat.emissiveIntensity = baseEm * THREE.MathUtils.lerp(1.0, 0.35, dampT);
      }
    }

    /**
     * Điều tiết độ rực & độ sáng tán cây theo hệ số ban đêm (nightFactor: 0..1 hoặc emissiveScale)
     */
    applyFoliageNightBalance(nightFactorOrScale, isEmissiveScale = false) {
      const raw = Number(nightFactorOrScale) || 0.0;
      const nf = isEmissiveScale
        ? THREE.MathUtils.clamp((raw - 0.35) / 1.05, 0.0, 1.0)
        : THREE.MathUtils.clamp(raw, 0.0, 1.0);
      this._currentNightFactor = nf;
      if (this.foliageNightUniforms && this.foliageNightUniforms.uFoliageNightFactor) {
        this.foliageNightUniforms.uFoliageNightFactor.value = nf;
      }
      for (const mat of this.foliageMaterials) {
        this._applyNightDampingToMaterial(mat, nf);
      }
    }

    /**
     * Tiêm hiệu ứng gió cao nguyên lay ngọn cây, xuyên sáng ngược nắng & điều tiết sắc độ đêm trên GPU
     */
    applyFoliageWindShader(mat, customDepthMat, opts = {}) {
      if (!mat) return;
      this.registerFoliageMaterial(mat, opts);
      if (mat.userData && mat.userData._dalatWindBound) return;
      mat.userData = mat.userData || {};
      mat.userData._dalatWindBound = true;
      const windShared = this.windUniforms;
      const nightShared = this.foliageNightUniforms;
      const isBlossom = Boolean(mat.userData && mat.userData._isBlossomFoliage);

      mat.customProgramCacheKey = function () {
        return isBlossom ? 'dalat_foliage_wind_v2_blossom' : 'dalat_foliage_wind_v2_leaf';
      };
      mat.onBeforeCompile = function (shader) {
        const fu = global.__DALAT_FOG_UNIFORMS__;
        if (fu) {
          shader.uniforms.uDalatFogSunDir = fu.uDalatFogSunDir;
          shader.uniforms.uDalatFogSunColor = fu.uDalatFogSunColor;
          shader.uniforms.uDalatMistStrength = fu.uDalatMistStrength;
        }
        shader.uniforms.uWindTime = windShared.uWindTime;
        shader.uniforms.uFoliageNightFactor = nightShared.uFoliageNightFactor;
        shader.vertexShader =
          'uniform float uWindTime;\n' +
          shader.vertexShader.replace(
            '#include <begin_vertex>',
            [
              '#include <begin_vertex>',
              'vec4 dlTreeBase = vec4(0.0, 0.0, 0.0, 1.0);',
              '#ifdef USE_INSTANCING',
              '  dlTreeBase = instanceMatrix * dlTreeBase;',
              '#endif',
              'dlTreeBase = modelMatrix * dlTreeBase;',
              'float dlHMask = smoothstep(0.45, 7.5, transformed.y);',
              'float dlPhase = dlTreeBase.x * 0.043 + dlTreeBase.z * 0.037;',
              'float dlGust = sin(uWindTime * 1.45 + dlPhase) * 0.14 + sin(uWindTime * 2.85 + dlPhase * 1.7 + transformed.y * 0.28) * 0.06;',
              'float dlFlutter = cos(uWindTime * 4.3 + transformed.x * 1.9 + transformed.z * 2.1) * 0.025;',
              'transformed.x += (dlGust + dlFlutter) * dlHMask;',
              'transformed.z += (dlGust * 0.65 - dlFlutter * 0.8) * dlHMask;',
            ].join('\n')
          );

        const fragHeader =
          (isBlossom ? '#define DALAT_BLOSSOM_FOLIAGE\n' : '') +
          'uniform float uFoliageNightFactor;\n';
        shader.fragmentShader =
          fragHeader +
          shader.fragmentShader.replace(
            '#include <tonemapping_fragment>',
            [
              'float dlDayTransMask = 1.0 - smoothstep(0.20, 0.65, uFoliageNightFactor);',
              '#ifdef USE_FOG',
              '  vec3 dlLeafView = normalize(cameraPosition - vDalatFogWorldPos);',
              '  vec3 dlLeafSun = normalize(uDalatFogSunDir);',
              '  float dlTrans = pow(clamp(dot(-dlLeafView, dlLeafSun), 0.0, 1.0), 3.0);',
              '  float dlUpMask = smoothstep(0.1, 0.8, dlLeafSun.y + 0.25);',
              '  gl_FragColor.rgb += gl_FragColor.rgb * uDalatFogSunColor * dlTrans * dlUpMask * dlDayTransMask * 0.42;',
              '#endif',
              'if (uFoliageNightFactor > 0.30) {',
              '  float dlNightDamp = smoothstep(0.30, 0.92, uFoliageNightFactor);',
              '  float dlLumN = dot(gl_FragColor.rgb, vec3(0.2126, 0.7152, 0.0722));',
              '  #ifdef DALAT_BLOSSOM_FOLIAGE',
              '    gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(dlLumN) * vec3(1.04, 0.96, 0.88), dlNightDamp * 0.44);',
              '    gl_FragColor.rgb *= mix(1.0, 0.78, dlNightDamp);',
              '  #else',
              '    gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(dlLumN) * vec3(0.98, 1.00, 0.94), dlNightDamp * 0.24);',
              '    gl_FragColor.rgb *= mix(1.0, 0.88, dlNightDamp);',
              '  #endif',
              '}',
              '#include <tonemapping_fragment>',
            ].join('\n')
          );
      };
      mat.needsUpdate = true;

      if (customDepthMat && !(customDepthMat.userData && customDepthMat.userData._dalatWindDepthBound)) {
        customDepthMat.userData = customDepthMat.userData || {};
        customDepthMat.userData._dalatWindDepthBound = true;
        customDepthMat.customProgramCacheKey = function () {
          return 'dalat_foliage_wind_depth_v1';
        };
        customDepthMat.onBeforeCompile = function (shader) {
          shader.uniforms.uWindTime = windShared.uWindTime;
          shader.vertexShader =
            'uniform float uWindTime;\n' +
            shader.vertexShader.replace(
              '#include <begin_vertex>',
              [
                '#include <begin_vertex>',
                'vec4 dlTreeBase = vec4(0.0, 0.0, 0.0, 1.0);',
                '#ifdef USE_INSTANCING',
                '  dlTreeBase = instanceMatrix * dlTreeBase;',
                '#endif',
                'dlTreeBase = modelMatrix * dlTreeBase;',
                'float dlHMask = smoothstep(0.45, 7.5, transformed.y);',
                'float dlPhase = dlTreeBase.x * 0.043 + dlTreeBase.z * 0.037;',
                'float dlGust = sin(uWindTime * 1.45 + dlPhase) * 0.14 + sin(uWindTime * 2.85 + dlPhase * 1.7 + transformed.y * 0.28) * 0.06;',
                'transformed.x += dlGust * dlHMask;',
                'transformed.z += (dlGust * 0.65) * dlHMask;',
              ].join('\n')
            );
        };
        customDepthMat.needsUpdate = true;
      }
    }

    _makeNeutralCanvas(kind) {
      const c = document.createElement('canvas');
      c.width = 2;
      c.height = 2;
      const ctx = c.getContext('2d');
      ctx.fillStyle =
        kind === 'normal' ? '#8080ff' :
        kind === 'emissive' ? '#000000' :
        kind === 'rough' ? '#cccccc' : '#dcdcdc';
      ctx.fillRect(0, 0, 2, 2);
      return c;
    }

    _pumpTexQueue() {
      if (!this._texQueue.length || this._activeTexLoads >= this._maxConcurrentTex) return;
      this._texQueue.sort((a, b) => a.priority - b.priority);
      while (this._activeTexLoads < this._maxConcurrentTex && this._texQueue.length > 0) {
        const job = this._texQueue.shift();
        this._activeTexLoads += 1;
        const img = new Image();
        img.crossOrigin = 'anonymous';
        const finalize = () => {
          this._activeTexLoads = Math.max(0, this._activeTexLoads - 1);
          this.pendingTextures = Math.max(0, this.pendingTextures - 1);
          this._pumpTexQueue();
        };
        img.onload = () => {
          job.tex.image = img;
          job.tex.needsUpdate = true;
          finalize();
        };
        img.onerror = finalize;
        img.src = job.url;
      }
    }

    _getTexture(filename, isSrgb) {
      if (!filename) return null;
      const key = `${filename}|${isSrgb ? 'srgb' : 'lin'}`;
      if (this.textureCache.has(key)) return this.textureCache.get(key);

      const url = `${PBR_BASE_URL}/${filename}`;
      const lower = String(filename).toLowerCase();
      const kind = lower.includes('emissive')
        ? 'emissive'
        : (lower.includes('normal') ? 'normal' : (lower.includes('rough') ? 'rough' : 'albedo'));
      const tex = new THREE.CanvasTexture(this._makeNeutralCanvas(kind));
      tex.wrapS = THREE.RepeatWrapping;
      tex.wrapT = THREE.RepeatWrapping;
      tex.anisotropy = isSrgb ? this.maxAnisotropy : this.detailAnisotropy;
      if (THREE.sRGBEncoding !== undefined) {
        tex.encoding = isSrgb ? THREE.sRGBEncoding : THREE.LinearEncoding;
      }
      this.textureCache.set(key, tex);

      this.pendingTextures += 1;
      const priority = (lower.includes('water_ripple') || isSrgb) && !lower.includes('emissive') ? 0 : 1;
      this._texQueue.push({ url, tex, priority });
      this._pumpTexQueue();
      return tex;
    }

    /**
     * Tạo & lưu đệm bản đồ phản xạ bầu trời PMREM theo từng chế độ khí hậu Đà Lạt
     */
    applyClimateEnvironment(climatePreset) {
      if (!this.pmremGenerator || !this.scene || !climatePreset) return;
      const cacheKey = climatePreset.id || 'default';
      if (this.envCache.has(cacheKey)) {
        this.scene.environment = this.envCache.get(cacheKey);
        return;
      }

      try {
        const envScene = new THREE.Scene();
        const geo = new THREE.SphereGeometry(30, 20, 14);
        const pos = geo.attributes.position;
        const colors = new Float32Array(pos.count * 3);

        const topCol = new THREE.Color(climatePreset.sky_hex || '#7BB5E8');
        const horCol = new THREE.Color(climatePreset.fog_hex || '#DCE6EE').lerp(
          new THREE.Color(climatePreset.sun_hex || '#FFE2B0'),
          0.28
        );
        const gndCol = new THREE.Color('#2c3a2d').lerp(topCol, 0.22);
        const tmp = new THREE.Color();

        for (let i = 0; i < pos.count; i++) {
          const ny = pos.getY(i) / 30.0;
          if (ny >= 0) {
            tmp.copy(horCol).lerp(topCol, Math.pow(ny, 0.65));
          } else {
            tmp.copy(horCol).lerp(gndCol, Math.min(1.0, Math.pow(-ny, 0.55) * 1.25));
          }
          colors[i * 3] = tmp.r;
          colors[i * 3 + 1] = tmp.g;
          colors[i * 3 + 2] = tmp.b;
        }
        geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));

        const dome = new THREE.Mesh(
          geo,
          new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.BackSide })
        );
        envScene.add(dome);

        // Điểm sáng mặt trời tạo phản xạ specular trên mặt hồ, kính màu và mái ngói
        const elevRad = THREE.MathUtils.degToRad(climatePreset.sun_elevation_deg || 35);
        const azimRad = THREE.MathUtils.degToRad(climatePreset.sun_azimuth_deg || 120);
        const sunDisc = new THREE.Mesh(
          new THREE.SphereGeometry(2.6, 10, 8),
          new THREE.MeshBasicMaterial({
            color: new THREE.Color(climatePreset.sun_hex || '#FFF4D8').multiplyScalar(1.8),
          })
        );
        sunDisc.position.set(
          Math.sin(azimRad) * Math.cos(elevRad) * 24,
          Math.sin(elevRad) * 24,
          -Math.cos(azimRad) * Math.cos(elevRad) * 24
        );
        envScene.add(sunDisc);

        const rt = this.pmremGenerator.fromScene(envScene, 0.035);
        geo.dispose();
        dome.material.dispose();
        sunDisc.geometry.dispose();
        sunDisc.material.dispose();

        if (rt && rt.texture) {
          this.envCache.set(cacheKey, rt.texture);
          this.scene.environment = rt.texture;
        }
      } catch (err) {
        console.warn('[DalatPBR] Không tạo được PMREM environment:', err);
      }
    }

    /**
     * Phân loại ngữ nghĩa tên vật liệu + thuộc tính màu sang đúng bề mặt vật lý Đà Lạt
     */
    classifyMaterial(mat, isWaterLayer) {
      const n = String((mat && mat.name) || '').toLowerCase();
      if (isWaterLayer && !/embankment|promenade|stone|granite|grass|verge|spillway|concrete|bridge|bank/.test(n)) {
        return 'water_ripple';
      }

      // 1. Không gắn texture đè lên đèn phát sáng thuần túy, hào quang đêm, vạch kẻ đường phát sáng hoặc kính
      if (
        /bulb|neon|streetlamp_emissive|lantern_glow|water_lantern|halo_blend|glow_blend|headlight|taillight|ember|stringlights|string_bulb|growlight|retrosign|road_marking|centerline|pitch_lines|icao_white|taxi_yellow|thermoplastic|dalat_arch_planter_bloom|mat_curb_redwhite_warning/.test(
          n
        )
      ) {
        return null;
      }

      if (/waterfall|cascade_foam|cascade_water|plunge_foam|mat_foam_water_thac|curtain_plunge|foam_water/.test(n)) {
        return 'waterfall_foam';
      }
      if (/water|ho_xuan_huong|settlingbasin|retention_water/.test(n)) {
        return 'water_ripple';
      }
      if (/warm_window_2700k|window_warm_2700k/.test(n)) {
        return 'warm_window_2700k';
      }
      if (/window_recess|glass_reflective|french_shutter_and_glass|reflective_glass/.test(n)) {
        return 'glass_reflective';
      }
      if (/basalt_wet_cliff|wet_basalt|waterfall_cliff/.test(n)) {
        return 'basalt_wet_cliff';
      }
      if (/lakeside_granite_cap|cornice_stone/.test(n)) {
        return 'granite_paver';
      }
      if (/mansard_slate/.test(n)) {
        return 'slate_roof';
      }
      if (/hydrangea_bloom/.test(n)) {
        return 'hydrangea_bloom';
      }
      if (/bronze_patina/.test(n)) {
        return 'bronze_patina';
      }
      if (/dalat_arch_facade_brick/.test(n)) {
        return 'facade_terracotta_brick';
      }
      if (/dalat_arch_facade_rose/.test(n)) {
        return 'facade_pastel_rose';
      }
      if (/dalat_arch_facade_chalet/.test(n)) {
        return 'facade_pine_chalet';
      }
      if (/dalat_arch_planter_foliage/.test(n)) {
        return 'foliage_canopy';
      }
      if (/dalat_arch_planter_box/.test(n)) {
        return 'terracotta_paver';
      }
      if (/dalat_arch_timber_post/.test(n)) {
        return 'fine_wood';
      }
      if (/dalat_arch_facade_cream|dalat_wall_wall_dalat_cream_stucco/.test(n)) {
        return 'facade_cream_shutters';
      }
      if (/dalat_arch_facade_ochre|dalat_wall_wall_french_ochre_villa/.test(n)) {
        return 'facade_french_ochre';
      }
      if (/dalat_arch_facade_modern|dalat_wall_wall_modern_warm_white|dalat_wall_wall_pastel_sand_gray/.test(n)) {
        return 'facade_shophouse_modern';
      }
      if (/dalat_arch_shopfront/.test(n)) {
        return 'facade_shopfront_ground';
      }
      if (/dalat_arch_balcony_balustrade/.test(n)) {
        return 'balcony_railing_balustrade';
      }
      if (/dalat_arch_balcony_woodslat/.test(n)) {
        return 'balcony_railing_wood_slat';
      }
      if (/dalat_arch_balcony_glasssteel/.test(n)) {
        return 'balcony_railing_glass_steel';
      }
      if (/dalat_arch_balcony_railing/.test(n)) {
        return 'balcony_railing';
      }
      if (/dalat_arch_handrail_iron|wrought_iron_balustrade/.test(n)) {
        return 'brushed_metal';
      }
      if (/dalat_arch_wall_solid/.test(n)) {
        return 'heritage_stucco';
      }
      if (/dalat_arch_concrete|roof_commercial_flat_parapet/.test(n)) {
        return 'arch_concrete';
      }
      if (/dalat_arch_trim_cornice/.test(n)) {
        return 'granite_paver';
      }
      if (/dalat_arch_foundation_splitstone|dalat_foundation_splitstone/.test(n)) {
        return 'stone_masonry';
      }
      if (/dalat_roof_clayterracotta|roof_terracotta/.test(n)) {
        return 'clay_roof';
      }
      if (/dalat_roof_frenchslate/.test(n)) {
        return 'slate_roof';
      }
      if (/dalat_roof_pinegreen|dalat_roof_highlandblue|dalat_roof_zincsilver/.test(n)) {
        return 'corrugated_metal';
      }
      if (/bark|flutedbark|stem_base/.test(n)) {
        return 'tree_bark';
      }
      if (
        /foliage|canopy_deep|canopy_mid|canopy_sunlit|pine_canopy|emerald|tea_hedge|blossom|flower|petal|hydrangea|bougainvillea|climbing_rose|pink_grass|vine_/.test(
          n
        )
      ) {
        return 'foliage_canopy';
      }
      if (/grass|turf|lawn|pitch|verge|plateau_terrain|soil/.test(n)) {
        return 'lush_grass';
      }
      if (/asphalt|runway|road_|cau_ong_dao|tire/.test(n)) {
        return 'road_asphalt';
      }
      if (/glazed_crimson|luu_ly/.test(n)) {
        return 'glazed_roof';
      }
      if (/terracotta_gable|terracotta_tile|roof_tile|clay_roof|marseille|ridge_cap/.test(n)) {
        return 'clay_roof';
      }
      if (/slate|mansard|shingle/.test(n)) {
        return 'slate_roof';
      }
      if (/greenhouse|nha_kinh|poly_film|glasshouse/.test(n)) {
        return 'greenhouse_poly';
      }
      if (
        /pine_green_hip|highland_blue_gable|zinc_silver_gable|corrugated|container_|galvanized|sheds/.test(
          n
        )
      ) {
        return 'corrugated_metal';
      }
      if (/brick|cdsp|chimney_brick/.test(n)) {
        return 'clay_brick';
      }
      if (/terracotta_piste/.test(n)) {
        return 'terracotta_paver';
      }
      if (
        /splitstone|split_stone|split_granite|taluy|embankment|riprap|retaining_wall|stone_skirt|stone_foot|basalt|cliff/.test(
          n
        )
      ) {
        return 'stone_masonry';
      }
      if (
        /granite|paver|promenade|plaza|curb|coping|sandstone|quoin|trim_stone|cornice|baluster|sculpture/.test(
          n
        )
      ) {
        return 'granite_paver';
      }
      if (/wood|timber|truss|shutter|louver_wood|deck|cedar|columns_and_rafters/.test(n)) {
        return 'fine_wood';
      }
      if (
        /iron|steel|brass|bronze|gilded|gold_accent|diagrid|tour_van|jeep_army|jeep_orange|jeep_sand|balcony_iron|wrought_iron|railing_iron/.test(
          n
        )
      ) {
        return 'brushed_metal';
      }
      if (/concrete|spillway|weir|apron|flat_parapet|bowl_structure|concourse/.test(n)) {
        return 'arch_concrete';
      }
      if (/stucco|wall|ochre|cream|pastel|warmwhite|warm_white|backing|canopy_|tent|canvas|coat|seats_/.test(n)) {
        return 'heritage_stucco';
      }

      // Fallback thông minh theo độ kim loại / độ nhám nếu tên vật liệu chung chung
      if (mat && typeof mat.metalness === 'number' && mat.metalness >= 0.45) {
        return 'brushed_metal';
      }
      return 'heritage_stucco';
    }

    /**
     * Sinh tọa độ UV chuẩn tỉ lệ mét thực theo phương ngang tường & độ dốc mái
     * cho các BufferGeometry chưa có thuộc tính `uv` (0 chi phí runtime sau khi nạp)
     */
    ensureMetricUVs(geometry, tileScaleM) {
      if (!geometry || !geometry.attributes || !geometry.attributes.position) return;
      if (geometry.userData && geometry.userData._pbrUvReady) return;

      const existingUv = geometry.attributes.uv;
      if (existingUv && existingUv.count > 0) {
        const arr = existingUv.array;
        let minU = Infinity,
          maxU = -Infinity,
          minV = Infinity,
          maxV = -Infinity;
        const sampleStep = Math.max(1, Math.floor(existingUv.count / 96)) * 2;
        for (let i = 0; i < arr.length; i += sampleStep) {
          const u = arr[i];
          const v = arr[i + 1];
          if (u < minU) minU = u;
          if (u > maxU) maxU = u;
          if (v < minV) minV = v;
          if (v > maxV) maxV = v;
        }
        const uvSpan = Math.max(maxU - minU, maxV - minV);
        if (uvSpan > 1e-3) {
          if (!geometry.boundingBox) geometry.computeBoundingBox();
          const bb = geometry.boundingBox;
          const geomSpan = bb
            ? Math.max(bb.max.x - bb.min.x, bb.max.y - bb.min.y, bb.max.z - bb.min.z)
            : 0;
          const targetTile = Math.max(tileScaleM || 2.5, 0.5);
          const isStretchedBoxUv =
            geomSpan > targetTile * 3.4 && geomSpan / uvSpan > targetTile * 3.4;
          if (!isStretchedBoxUv) {
            geometry.userData = geometry.userData || {};
            geometry.userData._pbrUvReady = true;
            return;
          }
        }
      }

      if (!geometry.attributes.normal) {
        geometry.computeVertexNormals();
      }
      if (!geometry.boundingBox) {
        geometry.computeBoundingBox();
      }
      const bb = geometry.boundingBox;
      const cx = bb ? 0.5 * (bb.min.x + bb.max.x) : 0;
      const cz = bb ? 0.5 * (bb.min.z + bb.max.z) : 0;
      const radiusXZ = bb ? Math.max(0.35, 0.25 * (bb.max.x - bb.min.x + (bb.max.z - bb.min.z))) : 1.0;

      const pos = geometry.attributes.position;
      const norm = geometry.attributes.normal;
      const count = pos.count;
      const pArr = pos.array;
      const nArr = norm ? norm.array : null;
      const uvArr = new Float32Array(count * 2);
      const invScale = 1.0 / Math.max(tileScaleM || 2.5, 0.25);

      let uMin = Infinity,
        uMax = -Infinity;
      for (let i = 0; i < count; i++) {
        const i3 = i * 3;
        const x = pArr[i3];
        const y = pArr[i3 + 1];
        const z = pArr[i3 + 2];

        const nx = nArr ? nArr[i3] : 0;
        const ny = nArr ? nArr[i3 + 1] : 1;
        const nz = nArr ? nArr[i3 + 2] : 0;
        const h = Math.hypot(nx, nz);

        let u, v;
        if (h > 0.08) {
          const tux = nz / h;
          const tuz = -nx / h;
          const tvx = (-nx * ny) / h;
          const tvy = h;
          const tvz = (-ny * nz) / h;
          u = ((x - cx) * tux + (z - cz) * tuz) * invScale;
          v = (x * tvx + y * tvy + z * tvz) * invScale;
        } else {
          u = x * invScale;
          v = -z * invScale;
        }
        if (u < uMin) uMin = u;
        if (u > uMax) uMax = u;
        const i2 = i * 2;
        uvArr[i2] = u;
        uvArr[i2 + 1] = v;
      }

      // Khối tròn xoay đồng tâm (thân cây, tán thông hình nón, cột tròn, tháp): chiếu trụ Polar 360°
      if (uMax - uMin < 0.12 && radiusXZ > 0.2) {
        const circum = 2.0 * Math.PI * radiusXZ * invScale;
        for (let i = 0; i < count; i++) {
          const i3 = i * 3;
          const dx = pArr[i3] - cx;
          const y = pArr[i3 + 1];
          const dz = pArr[i3 + 2] - cz;
          const ang = Math.atan2(dz, dx) / (2.0 * Math.PI) + 0.5;
          uvArr[i * 2] = ang * Math.max(1.0, Math.round(circum));
          uvArr[i * 2 + 1] = y * invScale;
        }
      }

      geometry.setAttribute('uv', new THREE.BufferAttribute(uvArr, 2));
      geometry.userData = geometry.userData || {};
      geometry.userData._pbrUvReady = true;
    }

    _calibrateColor(srcColor, spec) {
      const c = srcColor ? srcColor.clone() : new THREE.Color(0xffffff);
      c.multiplyScalar(spec.colorBoost || 1.1);
      const lum = 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b;
      const minLum = spec.minLum || 0.045;
      if (lum < minLum) {
        if (lum < 1e-4) {
          c.setScalar(minLum);
        } else {
          const lift = (minLum + lum * 0.5) / lum;
          c.multiplyScalar(Math.min(lift, 3.2));
        }
      }
      c.r = Math.min(c.r, 1.0);
      c.g = Math.min(c.g, 1.0);
      c.b = Math.min(c.b, 1.0);
      return c;
    }

    /**
     * Nâng cấp một vật liệu đơn lẻ sang thực thể PBR dùng chung (Pooled MeshStandardMaterial)
     */
    upgradeMaterial(mat, isWaterLayer) {
      if (!mat) return { material: mat, tileScaleM: null };

      // Vật liệu đã có sẵn texture hợp lệ riêng (DEM vệ tinh, Datanla PBR, biển hiệu...) -> giữ nguyên & tái sử dụng pool tên chuẩn
      if ((mat.map && mat.map.image) || (mat.normalMap && mat.normalMap.image)) {
        const matName = String(mat.name || '');
        const isSharedTileMat =
          /^(Dalat_P2_|Mat_Asphalt_|Mat_Sidewalk_|Mat_Granite_Curbstone|Mat_Dalat_SplitGranite|Mat_Bridge_Concrete|Mat_Thermoplastic_)/.test(
            matName
          );
        if (isSharedTileMat && this.sharedNamedMatPool.has(matName)) {
          return { material: this.sharedNamedMatPool.get(matName), tileScaleM: null };
        }
        if (mat.map) {
          mat.map.userData = mat.map.userData || {};
          if (!mat.map.userData._dalatAnisoApplied) {
            mat.map.anisotropy = this.maxAnisotropy;
            mat.map.minFilter = THREE.LinearMipmapLinearFilter;
            mat.map.magFilter = THREE.LinearFilter;
            mat.map.userData._dalatAnisoApplied = true;
            mat.map.needsUpdate = true;
          }
        }
        if (mat.normalMap) mat.normalMap.anisotropy = this.detailAnisotropy;
        if (mat.roughnessMap) mat.roughnessMap.anisotropy = this.detailAnisotropy;
        const isSatTerrain = /terrainreal|esri_satellite|highland_backdrop|satellite/i.test(matName);
        if (isSatTerrain) {
          mat.roughness = 0.96;
          mat.metalness = 0.0;
          mat.envMapIntensity = 0.18;
        } else {
          mat.envMapIntensity = mat.envMapIntensity != null ? mat.envMapIntensity : 0.75;
        }
        const isFoliageMat =
          Boolean(mat.userData && mat.userData._isBlossomFoliage) ||
          /foliage|canopy|pine|pinus|needle|alphamask|blossom|flower|petal|hydrangea|fern|willow|cypress|jacaranda|da_quy|tea_bush|leaf|leaves|phuong_tim|mai_anh_dao|cam_tu_cau|cherry/i.test(
            matName
          );
        if (isFoliageMat) {
          this.applyFoliageWindShader(mat, null, {
            isBlossom: Boolean(mat.userData && mat.userData._isBlossomFoliage),
          });
        }
        if (isSharedTileMat) {
          this.sharedNamedMatPool.set(matName, mat);
        }
        return { material: mat, tileScaleM: null };
      }

      // Màn thác nước & bọt trắng tung trào: dùng shader dòng chảy dọc động riêng
      const mnWaterfall = String(mat.name || '');
      if (/waterfall|cascade_foam|cascade_water|plunge_foam|mat_foam_water_thac|curtain_plunge|foam_water/i.test(mnWaterfall)) {
        mat.color = new THREE.Color('#D8F3FA');
        mat.roughness = 0.20;
        mat.metalness = 0.08;
        mat.envMapIntensity = 0.88;
        mat.transparent = true;
        mat.opacity = 0.96;
        mat.depthWrite = true;
        mat.side = THREE.DoubleSide;
        mat.userData = Object.assign(mat.userData || {}, { isWaterfallFoam: true });
        mat.needsUpdate = true;
        return { material: mat, tileScaleM: 4.0 };
      }

      // Kính màu (Hoa Dã Quỳ, Nụ Atiso), cửa sổ biệt thự, màng nhà kính, hào quang đèn đêm -> tinh chỉnh vật liệu
      if (!isWaterLayer && (mat.transparent || (typeof mat.opacity === 'number' && mat.opacity < 0.96))) {
        const mn = String(mat.name || '');
        if (/halo_blend|glow_blend|lantern_glow|bulb_halo/i.test(mn)) {
          mat.blending = THREE.AdditiveBlending;
          mat.depthWrite = false;
          mat.transparent = true;
          mat.roughness = 0.4;
          mat.metalness = 0.0;
          mat.envMapIntensity = 0.0;
          mat.userData = Object.assign(mat.userData || {}, { isNightHalo: true });
        } else if (/greenhouse|nha_kinh|poly_film|glasshouse/i.test(mn)) {
          mat.roughness = 0.36;
          mat.metalness = 0.04;
          mat.envMapIntensity = 0.35;
          mat.opacity = 0.72;
          mat.depthWrite = false;
          mat.emissive = new THREE.Color('#FF6E08');
          mat.emissiveIntensity = 1.25;
          mat.userData = Object.assign(mat.userData || {}, { isGreenhousePoly: true });
        } else if (/window_recess|glass_reflective|french_shutter_and_glass/i.test(mn)) {
          mat.roughness = 0.14;
          mat.metalness = 0.18;
          mat.envMapIntensity = 1.65;
        } else {
          mat.roughness = Math.min(mat.roughness != null ? mat.roughness : 0.22, 0.26);
          mat.metalness = Math.max(mat.metalness != null ? mat.metalness : 0.12, 0.12);
          mat.envMapIntensity = 1.35;
        }
        mat.needsUpdate = true;
        return { material: mat, tileScaleM: null };
      }

      // Bỏ qua vật liệu dùng vertexColors (địa hình fallback đã phối màu cao độ hoặc đá thác Blender v2.9)
      if (mat.vertexColors) {
        const vcName = String(mat.name || '');
        if (/basalt_wet_cliff|basalt|cliff|gorge|canyon/i.test(vcName)) {
          const cliffSpec = SURFACE_ARCHETYPES.basalt_wet_cliff;
          mat.normalMap = this._getTexture(cliffSpec.normal, false);
          mat.roughnessMap = this._getTexture(cliffSpec.rough, false);
          mat.normalScale = new THREE.Vector2(cliffSpec.normalScale, cliffSpec.normalScale);
          mat.roughness = cliffSpec.roughness;
          mat.metalness = cliffSpec.metalness;
          mat.envMapIntensity = cliffSpec.envIntensity;
          mat.needsUpdate = true;
          return { material: mat, tileScaleM: cliffSpec.tileScaleM };
        }
        const grassSpec = SURFACE_ARCHETYPES.lush_grass;
        mat.normalMap = this._getTexture(grassSpec.normal, false);
        mat.roughnessMap = this._getTexture(grassSpec.rough, false);
        mat.normalScale = new THREE.Vector2(0.55, 0.55);
        mat.envMapIntensity = 0.45;
        mat.needsUpdate = true;
        return { material: mat, tileScaleM: 12.0 };
      }

      const archetypeKey = this.classifyMaterial(mat, isWaterLayer);
      if (!archetypeKey || !SURFACE_ARCHETYPES[archetypeKey]) {
        return { material: mat, tileScaleM: null };
      }

      const spec = SURFACE_ARCHETYPES[archetypeKey];
      const hasExplicitArchUv = /^Dalat_Arch_/i.test(String(mat.name || ''));
      const calColor = this._calibrateColor(mat.color, spec);
      const matColor = spec.preserveAlbedoColor ? new THREE.Color(0xffffff) : calColor;
      const hasEmissive =
        Boolean(mat.emissive) &&
        (mat.emissive.r > 0.005 || mat.emissive.g > 0.005 || mat.emissive.b > 0.005);

      const roughVal =
        archetypeKey === 'water_ripple' || archetypeKey === 'glazed_roof' || spec.preserveAlbedoColor
          ? spec.roughness
          : mat.roughness != null
            ? THREE.MathUtils.lerp(mat.roughness, spec.roughness, 0.65)
            : spec.roughness;

      const metalVal =
        mat.metalness != null && mat.metalness > spec.metalness
          ? THREE.MathUtils.lerp(mat.metalness, spec.metalness, 0.35)
          : spec.metalness;

      const sideVal = spec.doubleSide ? THREE.DoubleSide : mat.side != null ? mat.side : THREE.FrontSide;
      const isBlossomTag =
        Boolean(mat.userData && mat.userData._isBlossomFoliage) ||
        /blossom|flower|petal|mai_anh_dao|phuong_tim|jacaranda|cherry|hydrangea|bougainvillea|da_quy|cam_tu_cau/i.test(
          String(mat.name || '')
        );
      const isWarmWin2700k = archetypeKey === 'warm_window_2700k';
      const warmLevelTag = isWarmWin2700k ? String(mat.name || '') : '';
      const poolKey = [
        archetypeKey,
        matColor.getHexString(),
        Math.round(roughVal * 25),
        Math.round(metalVal * 25),
        sideVal,
        isWaterLayer ? 1 : 0,
        isBlossomTag ? 'blossom' : 'std',
        hasEmissive ? `${mat.emissive.getHexString()}_${Math.round((mat.emissiveIntensity || 1) * 20)}` : 'noem',
        warmLevelTag,
      ].join('|');

      if (this.materialPool.has(poolKey)) {
        return {
          material: this.materialPool.get(poolKey),
          tileScaleM: hasExplicitArchUv ? null : spec.tileScaleM,
          preserveExplicitUv: hasExplicitArchUv,
        };
      }

      const albedoMap = spec.albedo ? this._getTexture(spec.albedo, true) : null;
      const isFoam = archetypeKey === 'waterfall_foam';
      const normalMap =
        archetypeKey === 'water_ripple' || isFoam
          ? this.waterNormalMap
          : spec.normal
            ? this._getTexture(spec.normal, false)
            : null;
      const roughMap = spec.rough ? this._getTexture(spec.rough, false) : null;
      const emissiveMap = spec.emissive ? this._getTexture(spec.emissive, true) : null;

      const pbrMat = new THREE.MeshStandardMaterial({
        name: `${mat.name || archetypeKey}_PBR`,
        color: isFoam ? new THREE.Color('#D8F3FA') : matColor,
        map: albedoMap,
        normalMap: normalMap,
        normalScale: new THREE.Vector2(spec.normalScale, spec.normalScale),
        roughnessMap: roughMap,
        roughness: roughVal,
        metalness: metalVal,
        emissiveMap: emissiveMap,
        alphaTest: spec.alphaTest || 0.0,
        side: isFoam ? THREE.DoubleSide : sideVal,
        transparent: archetypeKey === 'water_ripple' || isFoam,
        opacity: isFoam ? 0.92 : archetypeKey === 'water_ripple' ? 0.9 : 1.0,
        depthWrite: true,
        envMapIntensity: spec.envIntensity,
      });
      if (isFoam) {
        pbrMat.userData = Object.assign(pbrMat.userData || {}, { isWaterfallFoam: true });
      }

      if (hasEmissive) {
        pbrMat.emissive = mat.emissive.clone();
        pbrMat.emissiveIntensity = mat.emissiveIntensity != null ? mat.emissiveIntensity : 1.0;
      } else if (isWarmWin2700k) {
        // Cửa sổ ấm 2700K đa mức vào ban đêm (tắt khi emissive_scale = 0.0 ban ngày)
        let hashAcc = 0;
        const wName = String(mat.name || '');
        for (let hi = 0; hi < wName.length; hi++) {
          hashAcc = (hashAcc * 31 + wName.charCodeAt(hi)) & 0xffff;
        }
        const levelPresets = [0.65, 0.95, 1.35, 1.15];
        let mult = levelPresets[hashAcc % levelPresets.length];
        if (/dim|soft|low/i.test(wName)) mult = 0.62;
        else if (/bright|high|lobby|sanh/i.test(wName)) mult = 1.42;
        pbrMat.emissive = new THREE.Color(spec.emissiveHex || '#FFAE4D');
        pbrMat.emissiveIntensity = mult;
      } else if (spec.emissiveHex || emissiveMap) {
        pbrMat.emissive = new THREE.Color(spec.emissiveHex || '#FFB454');
        pbrMat.emissiveIntensity = spec.emissiveIntensity != null ? spec.emissiveIntensity : 0.9;
      }

      if (archetypeKey === 'foliage_canopy' || archetypeKey === 'hydrangea_bloom') {
        this.applyFoliageWindShader(pbrMat, null, { isBlossom: isBlossomTag || archetypeKey === 'hydrangea_bloom' });
      } else if (archetypeKey !== 'water_ripple' && !isFoam) {
        pbrMat.customProgramCacheKey = function () {
          return 'dalat_pbr_fog_v1';
        };
        pbrMat.onBeforeCompile = function (shader) {
          const fu = global.__DALAT_FOG_UNIFORMS__;
          if (fu) {
            shader.uniforms.uDalatFogSunDir = fu.uDalatFogSunDir;
            shader.uniforms.uDalatFogSunColor = fu.uDalatFogSunColor;
            shader.uniforms.uDalatMistStrength = fu.uDalatMistStrength;
          }
        };
      }

      this.materialPool.set(poolKey, pbrMat);
      return {
        material: pbrMat,
        tileScaleM: hasExplicitArchUv ? null : spec.tileScaleM,
        preserveExplicitUv: hasExplicitArchUv,
      };
    }

    /**
     * Duyệt toàn bộ cây Object3D vừa nạp, nâng cấp vật liệu PBR & bù UV tự động
     */
    upgradeObjectHierarchy(root, isWaterLayer) {
      if (!root) return;
      const texProps = ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'emissiveMap'];
      const beforeTexs = new Set();
      const beforeMats = new Set();
      root.traverse((obj) => {
        if (!obj.isMesh || !obj.material) return;
        const arr = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const m of arr) {
          if (!m) continue;
          beforeMats.add(m);
          for (const tp of texProps) {
            if (m[tp]) beforeTexs.add(m[tp]);
          }
        }
      });

      root.traverse((obj) => {
        if (!obj.isMesh || !obj.geometry || !obj.material) return;

        if (Array.isArray(obj.material)) {
          let chosenScale = null;
          let preserveUv = false;
          obj.material = obj.material.map((m) => {
            const res = this.upgradeMaterial(m, isWaterLayer);
            if (!chosenScale && res.tileScaleM) chosenScale = res.tileScaleM;
            if (res.preserveExplicitUv) preserveUv = true;
            return res.material;
          });
          if (chosenScale && !(preserveUv && obj.geometry.attributes && obj.geometry.attributes.uv)) {
            this.ensureMetricUVs(obj.geometry, chosenScale);
          }
        } else {
          const res = this.upgradeMaterial(obj.material, isWaterLayer);
          obj.material = res.material;
          if (res.tileScaleM && !(res.preserveExplicitUv && obj.geometry.attributes && obj.geometry.attributes.uv)) {
            this.ensureMetricUVs(obj.geometry, res.tileScaleM);
          }
        }
      });

      if (beforeTexs.size > 0) {
        const afterTexs = new Set();
        const afterMats = new Set();
        root.traverse((obj) => {
          if (!obj.isMesh || !obj.material) return;
          const arr = Array.isArray(obj.material) ? obj.material : [obj.material];
          for (const m of arr) {
            if (!m) continue;
            afterMats.add(m);
            for (const tp of texProps) {
              if (m[tp]) afterTexs.add(m[tp]);
            }
          }
        });
        for (const tex of beforeTexs) {
          if (!afterTexs.has(tex)) {
            if (tex.image && typeof tex.image.close === 'function') {
              try {
                tex.image.close();
              } catch (_) {}
            }
            try {
              tex.dispose();
            } catch (_) {}
          }
        }
        for (const m of beforeMats) {
          if (!afterMats.has(m)) {
            try {
              m.dispose();
            } catch (_) {}
          }
        }
      }
    }

    /**
     * Cập nhật chuyển động gợn sóng mặt nước nhẹ trên GPU mỗi khung hình (~0.005ms)
     */
    update(dt) {
      if (this.windUniforms) {
        this.windUniforms.uWindTime.value += Math.min(0.05, Math.max(0.0, dt || 0.016));
      }
      if (this.waterNormalMap) {
        this.waterNormalMap.offset.x = (this.waterNormalMap.offset.x + dt * 0.016) % 1.0;
        this.waterNormalMap.offset.y = (this.waterNormalMap.offset.y + dt * 0.011) % 1.0;
      }
    }
  }

  global.DalatPbrMaterialLibrary = DalatPbrMaterialLibrary;
})(window);
