/**
 * atlas_hud.js — Architectural Atlas HUD, Tìm kiếm nhanh, Tab gọn, Cinema Mode,
 * Chụp ảnh PNG 4K và cử chỉ kéo đóng Bottom Sheet trên Mobile cho DALAT_3D_SIMULATION.
 * ============================================================================
 * - Xuất toàn cục: window.DalatAtlasHud
 * - Tự khởi tạo khi window.dalatEngine sẵn sàng (qua DOMContentLoaded & poll tối đa 15s)
 */

(function (global) {
  'use strict';

  const ATLAS_PLACES_URL = './api/atlas-places.json';

  const CATEGORY_LABELS = {
    all: 'Tất cả',
    landmark: 'Di sản & Kiến trúc',
    villa: 'Biệt thự Pháp',
    french_villa: 'Biệt thự Pháp',
    nature: 'Thắng cảnh & Thiên nhiên',
    overview: 'Toàn cảnh',
    district: 'Khu vực & Thị trấn',
    infrastructure: 'Hạ tầng & Giao thông',
  };

  /**
   * Chuẩn hóa chuỗi Tiếng Việt: bỏ dấu, chuyển đ/Đ -> d, chữ thường.
   */
  function normalizeVi(value) {
    if (value == null) return '';
    return String(value)
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/đ/g, 'd')
      .replace(/Đ/g, 'D')
      .toLowerCase()
      .trim();
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function isTypingTarget(el) {
    const target = el || document.activeElement;
    if (!target) return false;
    const tag = (target.tagName || '').toUpperCase();
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
      return true;
    }
    return Boolean(target.isContentEditable);
  }

  function toVec3Array(val) {
    if (!Array.isArray(val) || val.length < 3) return null;
    const x = Number(val[0]);
    const y = Number(val[1]);
    const z = Number(val[2]);
    if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) return null;
    return [x, y, z];
  }

  function computeCameraFromTarget(targetPos) {
    const t = toVec3Array(targetPos);
    if (!t) return null;
    return [
      Number((t[0] - 155).toFixed(2)),
      Number(Math.max(t[1] + 68, 36).toFixed(2)),
      Number((t[2] + 195).toFixed(2)),
    ];
  }

  function formatTimestamp(date) {
    const d = date instanceof Date ? date : new Date();
    const pad = (n) => String(n).padStart(2, '0');
    return (
      `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}_` +
      `${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`
    );
  }

  class DalatAtlasHud {
    constructor(engine) {
      this.engine = engine;
      this.places = [];
      this.filteredPlaces = [];
      this.activeCategory = 'all';
      this.searchQuery = '';
      this.activeIndex = -1;

      this._placesLoaded = false;
      this._usedFallback = false;
      this._fallbackHadWorldIndex = false;
      this._loadingPromise = null;
      this._capturing4K = false;
      this._toastTimer = null;

      this._modalEl = null;
      this._searchInputEl = null;
      this._resultsEl = null;
      this._countEl = null;

      this._attachCaptureApi();
      this._bindSearchModal();
      this._bindPanelTabs();
      this._bindCinemaMode();
      this._bindCaptureButton();
      this._bindHelpPopover();
      this._bindMobileQuickSheet();
      this._bindMobileSheetGrabbers();
      this._bindGlobalShortcuts();

      this.loadAtlasPlaces(false);
    }

    isSketchupMode() {
      return Boolean(
        this.engine &&
          this.engine.sketchup &&
          typeof this.engine.sketchup.isSketchupMode === 'function' &&
          this.engine.sketchup.isSketchupMode()
      );
    }

    isSearchModalOpen() {
      const modal = this._getModalEl();
      return Boolean(modal && !modal.classList.contains('hidden'));
    }

    isCinemaMode() {
      return document.body.classList.contains('cinema-mode');
    }

    _getModalEl() {
      if (!this._modalEl || !document.contains(this._modalEl)) {
        this._modalEl = document.getElementById('atlas-search-modal');
      }
      return this._modalEl;
    }

    _getSearchInputEl() {
      const modal = this._getModalEl();
      if (!modal) return null;
      if (!this._searchInputEl || !modal.contains(this._searchInputEl)) {
        this._searchInputEl = modal.querySelector(
          '#atlas-search-input, input[type="search"], input[type="text"], input'
        );
      }
      return this._searchInputEl;
    }

    _getResultsEl() {
      const modal = this._getModalEl();
      if (!modal) return null;
      if (!this._resultsEl || !modal.contains(this._resultsEl)) {
        this._resultsEl =
          modal.querySelector(
            '#atlas-search-results, #atlas-results, .atlas-search-results, .atlas-results, [data-atlas-results]'
          ) || document.getElementById('atlas-search-results');
      }
      return this._resultsEl;
    }

    _getCountEl() {
      const modal = this._getModalEl();
      if (!modal) return null;
      if (!this._countEl || !modal.contains(this._countEl)) {
        this._countEl = modal.querySelector(
          '#atlas-result-count, #atlas-results-count, #atlas-search-count, .atlas-result-count, .atlas-results-count, [data-atlas-count]'
        );
      }
      return this._countEl;
    }

    showToast(message, durationMs = 3000) {
      const toastEl =
        document.getElementById('atlas-toast') || document.getElementById('su-toast');
      if (!toastEl) return;
      toastEl.textContent = String(message || '');
      toastEl.classList.remove('hidden');
      toastEl.classList.add('show');
      if (this._toastTimer) {
        clearTimeout(this._toastTimer);
      }
      this._toastTimer = setTimeout(() => {
        toastEl.classList.add('hidden');
        toastEl.classList.remove('show');
      }, durationMs);
    }

    /* ======================================================================
     * NẠP DỮ LIỆU ARCHITECTURAL ATLAS (API + FALLBACK TỪ STREAMER/TOUR)
     * ====================================================================== */

    _normalizePlaceItem(raw) {
      if (!raw || typeof raw !== 'object') return null;

      const nameVi = String(
        raw.name_vi || raw.title_vi || raw.name || raw.title || raw.id || ''
      ).trim();
      if (!nameVi) return null;

      const targetPos =
        toVec3Array(raw.target_pos) ||
        toVec3Array(raw.target_gltf) ||
        toVec3Array(raw.look_at_gltf) ||
        toVec3Array(raw.gltf_position);
      const cameraPos =
        toVec3Array(raw.camera_pos) ||
        toVec3Array(raw.position_gltf) ||
        toVec3Array(raw.camera_pos_gltf) ||
        computeCameraFromTarget(targetPos);

      if (!cameraPos || !targetPos) return null;

      const rawCat = String(raw.category || raw.cat || raw.type || '').trim();
      const catNorm = normalizeVi(rawCat);
      let category = rawCat ? rawCat.toLowerCase() : 'landmark';
      if (raw.is_french_villa || catNorm.includes('biet thu') || catNorm.includes('villa')) {
        category = 'villa';
      }

      const nameEn = String(raw.name_en || raw.subtitle || '').trim();
      const tileId = String(raw.tile_id || 'T_E00_N00').trim();
      const landmarkId = raw.landmark_id ? String(raw.landmark_id).trim() : null;
      const descVi = String(
        raw.description_vi || raw.description || raw.caption_vi || ''
      ).trim();
      const styleVi = String(raw.architectural_style || raw.style || '').trim();
      const district = String(raw.district || raw.area || raw.zone || '').trim();
      const elevM =
        raw.elev_msl_m != null && Number.isFinite(Number(raw.elev_msl_m))
          ? Number(raw.elev_msl_m)
          : null;

      const searchBlob = normalizeVi(
        [nameVi, nameEn, tileId, category, CATEGORY_LABELS[category] || '', descVi, styleVi, district].join(
          ' '
        )
      );

      return {
        id: raw.id || landmarkId || normalizeVi(nameVi).replace(/\s+/g, '_'),
        name_vi: nameVi,
        name_en: nameEn,
        category,
        categories: Array.isArray(raw.categories)
          ? raw.categories.map((c) => String(c).toLowerCase())
          : [category],
        tile_id: tileId,
        landmark_id: landmarkId,
        camera_pos: cameraPos,
        target_pos: targetPos,
        fov: Number(raw.fov || raw.fov_deg) || 45,
        elev_msl_m: elevM,
        architectural_style: styleVi,
        description_vi: descVi,
        _searchText: searchBlob,
      };
    }

    _resolveCatalogMeta(landmarkId) {
      const streamer = this.engine && this.engine.streamer;
      const catalog = streamer && streamer.landmarkCatalog;
      if (!catalog || !landmarkId) return null;
      const key = String(landmarkId);
      return (
        catalog[key] ||
        catalog[key.replace(/^ultra_/, '')] ||
        catalog[`ultra_${key}`] ||
        null
      );
    }

    _buildFallbackPlaces() {
      const results = [];
      const seenKeys = new Set();

      const pushPlace = (raw) => {
        const item = this._normalizePlaceItem(raw);
        if (!item) return;
        const dedupKey = item.landmark_id
          ? `lm:${item.landmark_id.replace(/^ultra_/, '')}`
          : `name:${normalizeVi(item.name_vi)}`;
        if (seenKeys.has(dedupKey)) return;
        seenKeys.add(dedupKey);
        results.push(item);
      };

      const streamer = this.engine && this.engine.streamer;
      const worldIndex = streamer && streamer.worldIndex;
      const catalog = (streamer && streamer.landmarkCatalog) || {};

      // 1. Trích xuất từ engine.streamer.worldIndex (layers.landmarks)
      const indexLandmarks =
        worldIndex && worldIndex.layers && Array.isArray(worldIndex.layers.landmarks)
          ? worldIndex.layers.landmarks
          : [];
      for (const lm of indexLandmarks) {
        if (!lm) continue;
        const lmId = lm.id ? String(lm.id) : null;
        const catMeta = this._resolveCatalogMeta(lmId);
        const resolvedLmId = catMeta ? catMeta.id : lmId;
        const targetPos =
          toVec3Array(lm.gltf_position) || (catMeta && toVec3Array(catMeta.gltf_position));
        if (!targetPos) continue;
        pushPlace({
          id: lm.id,
          name_vi: lm.name_vi || (catMeta && catMeta.name_vi) || lm.id,
          name_en: lm.name_en || (catMeta && catMeta.name_en) || '',
          category: lm.is_french_villa || (catMeta && catMeta.is_french_villa) ? 'villa' : 'landmark',
          tile_id: lm.tile_id || (catMeta && catMeta.tile_id) || 'T_E00_N00',
          landmark_id: resolvedLmId,
          camera_pos: computeCameraFromTarget(targetPos),
          target_pos: targetPos,
          elev_msl_m: catMeta && catMeta.elev_msl_m,
          architectural_style: catMeta && catMeta.architectural_style,
          description_vi: (catMeta && catMeta.description_vi) || '',
        });
      }

      // 2. Trích xuất từ global.TOUR_WAYPOINTS (15 chặng đặc trưng)
      const waypoints = Array.isArray(global.TOUR_WAYPOINTS) ? global.TOUR_WAYPOINTS : [];
      for (const wp of waypoints) {
        if (!wp) continue;
        const cleanTitle = String(wp.title_vi || '')
          .replace(/^Chặng\s+\d+\/\d+\s*:\s*/i, '')
          .trim();
        const catMeta = wp.landmark_id ? this._resolveCatalogMeta(wp.landmark_id) : null;
        const normTitle = normalizeVi(cleanTitle);
        let category = 'overview';
        if (wp.landmark_id) {
          category = 'landmark';
        } else if (
          /langbiang|thac|ho |dankia|doi |thung lung|cao nguyen|rung|cau dat|ta nung/.test(normTitle)
        ) {
          category = 'nature';
        }
        pushPlace({
          id: wp.id || cleanTitle,
          name_vi: cleanTitle || wp.title_vi,
          name_en: catMeta && catMeta.name_en,
          category,
          tile_id: wp.tile_id || 'T_E00_N00',
          landmark_id: catMeta ? catMeta.id : wp.landmark_id || null,
          camera_pos: wp.position_gltf,
          target_pos: wp.target_gltf,
          fov: wp.fov || 45,
          elev_msl_m: catMeta && catMeta.elev_msl_m,
          architectural_style: catMeta && catMeta.architectural_style,
          description_vi: wp.caption_vi || (catMeta && catMeta.description_vi) || '',
        });
      }

      // 3. Bổ sung từ landmarkCatalog nếu còn mục chưa có
      Object.values(catalog).forEach((meta) => {
        if (!meta || !meta.gltf_position) return;
        pushPlace({
          id: meta.id,
          name_vi: meta.name_vi || meta.id,
          name_en: meta.name_en || '',
          category: meta.is_french_villa ? 'villa' : 'landmark',
          tile_id: meta.tile_id || 'T_E00_N00',
          landmark_id: meta.id,
          camera_pos: computeCameraFromTarget(meta.gltf_position),
          target_pos: meta.gltf_position,
          elev_msl_m: meta.elev_msl_m,
          architectural_style: meta.architectural_style,
          description_vi: meta.description_vi || '',
        });
      });

      // 4. Bổ sung thêm từ engine.cameraPresets (nếu đã nạp)
      const camPresets = Array.isArray(this.engine && this.engine.cameraPresets)
        ? this.engine.cameraPresets
        : [];
      for (const preset of camPresets) {
        if (!preset) continue;
        const catNorm = normalizeVi(preset.category || '');
        let category = 'overview';
        if (preset.landmark_id || catNorm === 'landmark') category = 'landmark';
        else if (/nature|peak|waterfall|lake|valley|highland|pass|tea|coffee/.test(catNorm)) {
          category = 'nature';
        }
        pushPlace({
          id: preset.id,
          name_vi: preset.name_vi,
          category,
          tile_id: preset.tile_id || 'T_E00_N00',
          landmark_id: preset.landmark_id || null,
          camera_pos: preset.position_gltf || preset.camera_pos_gltf,
          target_pos: preset.target_gltf || preset.look_at_gltf,
          fov: preset.fov || preset.fov_deg || 45,
          description_vi: preset.description || '',
        });
      }

      return results;
    }

    async loadAtlasPlaces(forceReload = false) {
      if (this._loadingPromise && !forceReload) {
        return this._loadingPromise;
      }

      this._loadingPromise = (async () => {
        let loadedList = null;
        try {
          const resp = await fetch(ATLAS_PLACES_URL, { cache: 'no-cache' });
          if (resp.ok) {
            const payload = await resp.json();
            const rawList = Array.isArray(payload)
              ? payload
              : (payload &&
                  (payload.places || payload.items || payload.landmarks || payload.data)) ||
                null;
            if (Array.isArray(rawList) && rawList.length > 0) {
              loadedList = rawList
                .map((item) => this._normalizePlaceItem(item))
                .filter(Boolean);
            }
          }
        } catch (err) {
          console.warn('[DalatAtlasHud] Chưa tải được ./api/atlas-places.json, dùng fallback:', err);
        }

        if (loadedList && loadedList.length > 0) {
          this.places = loadedList;
          this._usedFallback = false;
        } else {
          this.places = this._buildFallbackPlaces();
          this._usedFallback = true;
          this._fallbackHadWorldIndex = Boolean(
            this.engine && this.engine.streamer && this.engine.streamer.worldIndex
          );
        }

        this._placesLoaded = true;
        if (this.isSearchModalOpen()) {
          this.filterPlaces();
        }
        return this.places;
      })();

      try {
        return await this._loadingPromise;
      } finally {
        this._loadingPromise = null;
      }
    }

    /* ======================================================================
     * TÌM KIẾM NHANH ARCHITECTURAL ATLAS (CTRL+K / / / MODAL)
     * ====================================================================== */

    _matchesCategory(item, cat) {
      const wanted = String(cat || 'all').toLowerCase();
      if (!wanted || wanted === 'all') return true;
      if (item.category === wanted) return true;
      if (Array.isArray(item.categories) && item.categories.includes(wanted)) return true;
      if (wanted === 'villa' && item.category === 'french_villa') return true;
      if (wanted === 'french_villa' && item.category === 'villa') return true;
      return false;
    }

    filterPlaces() {
      const normQuery = normalizeVi(this.searchQuery);
      const tokens = normQuery ? normQuery.split(/\s+/).filter(Boolean) : [];

      this.filteredPlaces = this.places.filter((item) => {
        if (!this._matchesCategory(item, this.activeCategory)) return false;
        if (tokens.length === 0) return true;
        return tokens.every((tok) => item._searchText.includes(tok));
      });

      this.activeIndex = this.filteredPlaces.length > 0 ? 0 : -1;
      this._renderSearchResults();
    }

    _renderSearchResults() {
      const resultsEl = this._getResultsEl();
      const countEl = this._getCountEl();
      if (countEl) {
        countEl.textContent = `${this.filteredPlaces.length} địa danh`;
      }
      if (!resultsEl) return;

      if (this.filteredPlaces.length === 0) {
        resultsEl.innerHTML =
          '<div class="atlas-empty-state">Không tìm thấy địa danh phù hợp. Hãy thử từ khóa khác (VD: Ga Đa Lat, Ho Xuan Huong, Dinh II).</div>';
        return;
      }

      const htmlParts = this.filteredPlaces.map((item, idx) => {
        const isActive = idx === this.activeIndex;
        const catLabel = CATEGORY_LABELS[item.category] || item.category;
        const subMeta = [catLabel, item.tile_id];
        if (item.elev_msl_m != null) {
          subMeta.push(`${Math.round(item.elev_msl_m)}m MSL`);
        }
        const descPreview = item.name_en || item.architectural_style || item.description_vi;
        const badgeHtml = item.landmark_id
          ? '<span class="atlas-item-badge">Di sản 3D</span>'
          : '';

        return `
          <button
            type="button"
            class="atlas-result-item${isActive ? ' active is-selected' : ''}"
            data-index="${idx}"
            role="option"
            aria-selected="${isActive ? 'true' : 'false'}"
          >
            <div class="atlas-result-main">
              <div class="atlas-result-title-row">
                <span class="atlas-result-title">${escapeHtml(item.name_vi)}</span>
                ${badgeHtml}
              </div>
              ${descPreview ? `<div class="atlas-result-sub">${escapeHtml(descPreview)}</div>` : ''}
            </div>
            <div class="atlas-result-meta">${escapeHtml(subMeta.join(' • '))}</div>
          </button>
        `;
      });

      resultsEl.innerHTML = htmlParts.join('');
    }

    _setActiveResultIndex(nextIdx) {
      const count = this.filteredPlaces.length;
      if (count === 0) {
        this.activeIndex = -1;
        return;
      }
      const wrapped = ((nextIdx % count) + count) % count;
      this.activeIndex = wrapped;

      const resultsEl = this._getResultsEl();
      if (!resultsEl) return;
      const items = resultsEl.querySelectorAll('.atlas-result-item[data-index]');
      items.forEach((el) => {
        const idx = Number(el.dataset.index);
        const active = idx === wrapped;
        el.classList.toggle('active', active);
        el.classList.toggle('is-selected', active);
        el.setAttribute('aria-selected', active ? 'true' : 'false');
        if (active) {
          el.scrollIntoView({ block: 'nearest' });
        }
      });
    }

    selectPlace(item) {
      if (!item || !this.engine) return;

      if (this.engine.minimapHud && this.engine.minimapHud.tourActive) {
        this.engine.minimapHud.stopTour();
      }

      const cameraPos = item.camera_pos || computeCameraFromTarget(item.target_pos);
      const targetPos = item.target_pos;
      if (cameraPos && targetPos && typeof this.engine.flyToPreset === 'function') {
        this.engine.flyToPreset({
          name_vi: item.name_vi,
          position_gltf: cameraPos,
          target_gltf: targetPos,
          fov: 45,
          duration_ms: 1300,
        });
      }

      if (item.landmark_id) {
        const lmMeta = this._resolveCatalogMeta(item.landmark_id);
        if (
          lmMeta &&
          this.engine.minimapHud &&
          typeof this.engine.minimapHud.showLandmarkPopup === 'function'
        ) {
          this.engine.minimapHud.showLandmarkPopup(lmMeta);
        }
      }

      if (window.innerWidth <= 900) {
        const panel = document.getElementById('control-panel');
        if (panel) panel.classList.add('collapsed');
        document.body.classList.remove('mobile-drawer-open');
      }

      this.closeSearchModal();
    }

    async openSearchModal() {
      const modal = this._getModalEl();
      if (!modal) return;

      modal.classList.remove('hidden');
      modal.setAttribute('aria-hidden', 'false');

      const hasWorldIndexNow = Boolean(
        this.engine && this.engine.streamer && this.engine.streamer.worldIndex
      );
      if (!this._placesLoaded || (this._usedFallback && !this._fallbackHadWorldIndex && hasWorldIndexNow)) {
        await this.loadAtlasPlaces(true);
      }

      this.filterPlaces();

      const inputEl = this._getSearchInputEl();
      if (inputEl) {
        setTimeout(() => {
          inputEl.focus();
          if (typeof inputEl.select === 'function') inputEl.select();
        }, 20);
      }
    }

    closeSearchModal() {
      const modal = this._getModalEl();
      if (!modal) return;
      modal.classList.add('hidden');
      modal.setAttribute('aria-hidden', 'true');
      const inputEl = this._getSearchInputEl();
      if (inputEl && document.activeElement === inputEl) {
        inputEl.blur();
      }
    }

    _bindSearchModal() {
      const openBtn = document.getElementById('open-atlas-search-btn');
      if (openBtn) {
        openBtn.addEventListener('click', () => {
          this.openSearchModal();
        });
      }

      const modal = this._getModalEl();
      if (!modal) return;

      // Đóng khi click vùng nền overlay ngoài card hoặc nút đóng
      modal.addEventListener('click', (e) => {
        if (e.target === modal) {
          this.closeSearchModal();
          return;
        }
        const closeTrigger = e.target.closest(
          '#atlas-search-close, #close-atlas-search-btn, [data-atlas-close], .popup-close-btn, .modal-close-btn'
        );
        if (closeTrigger) {
          this.closeSearchModal();
          return;
        }
        const itemBtn = e.target.closest('.atlas-result-item[data-index]');
        if (itemBtn) {
          const idx = Number(itemBtn.dataset.index);
          const item = this.filteredPlaces[idx];
          if (item) this.selectPlace(item);
        }
      });

      const inputEl = this._getSearchInputEl();
      if (inputEl) {
        inputEl.addEventListener('input', () => {
          this.searchQuery = inputEl.value || '';
          this.filterPlaces();
        });
      }

      const chipsWrap = document.getElementById('atlas-category-chips');
      if (chipsWrap) {
        const initialChip = chipsWrap.querySelector('[data-atlas-cat].active');
        if (initialChip && initialChip.dataset.atlasCat) {
          this.activeCategory = initialChip.dataset.atlasCat;
        }
        chipsWrap.addEventListener('click', (e) => {
          const chip = e.target.closest('[data-atlas-cat]');
          if (!chip) return;
          const cat = chip.dataset.atlasCat || 'all';
          this.activeCategory = cat;
          chipsWrap.querySelectorAll('[data-atlas-cat]').forEach((btn) => {
            const isActive = btn === chip;
            btn.classList.toggle('active', isActive);
            btn.setAttribute('aria-pressed', String(isActive));
          });
          this.filterPlaces();
        });
      }
    }

    /* ======================================================================
     * TAB ĐIỀU KHIỂN GỌN (#atlas-panel-tabs)
     * ====================================================================== */

    activatePanelTab(tabId) {
      const tabsContainer = document.getElementById('atlas-panel-tabs');
      if (!tabsContainer) return;
      const targetTab = String(tabId || 'all');

      tabsContainer.querySelectorAll('[data-atlas-tab]').forEach((btn) => {
        const active = (btn.dataset.atlasTab || 'all') === targetTab;
        btn.classList.toggle('active', active);
        btn.setAttribute('aria-selected', String(active));
      });

      const sections = document.querySelectorAll('section[data-atlas-section], [data-atlas-section]');
      sections.forEach((sec) => {
        if (targetTab === 'all') {
          sec.classList.remove('hidden');
          return;
        }
        const raw = String(sec.dataset.atlasSection || '');
        const tokens = raw.split(/[\s,]+/).filter(Boolean);
        const visible = tokens.includes(targetTab);
        sec.classList.toggle('hidden', !visible);
      });
    }

    _bindPanelTabs() {
      const tabsContainer = document.getElementById('atlas-panel-tabs');
      if (!tabsContainer) return;

      tabsContainer.addEventListener('click', (e) => {
        const tabBtn = e.target.closest('[data-atlas-tab]');
        if (!tabBtn) return;
        this.activatePanelTab(tabBtn.dataset.atlasTab || 'all');
      });

      const initialActive = tabsContainer.querySelector('[data-atlas-tab].active');
      if (initialActive) {
        this.activatePanelTab(initialActive.dataset.atlasTab || 'all');
      }
    }

    /* ======================================================================
     * CHẾ ĐỘ CINEMA (ẨN TOÀN BỘ HUD TẬP TRUNG 3D)
     * ====================================================================== */

    setCinemaMode(enabled) {
      const next =
        typeof enabled === 'boolean'
          ? enabled
          : !document.body.classList.contains('cinema-mode');
      document.body.classList.toggle('cinema-mode', next);

      const cinemaBtn = document.getElementById('cinema-mode-btn');
      if (cinemaBtn) {
        cinemaBtn.classList.toggle('is-active', next);
        cinemaBtn.setAttribute('aria-pressed', String(next));
      }

      if (next) {
        if (this.isSearchModalOpen()) this.closeSearchModal();
        if (this.isHelpPopoverOpen()) this.toggleHelpPopover(false);
        this.showToast('Chế độ Cinema: Nhấn H hoặc Esc để hiện lại HUD', 2400);
      }
    }

    isHelpPopoverOpen() {
      const pop = document.getElementById('quick-help-popover');
      return Boolean(pop && !pop.classList.contains('hidden'));
    }

    toggleHelpPopover(forceState) {
      const pop = document.getElementById('quick-help-popover');
      const btn = document.getElementById('quick-help-btn');
      if (!pop) return false;
      const next = typeof forceState === 'boolean' ? forceState : pop.classList.contains('hidden');
      pop.classList.toggle('hidden', !next);
      if (btn) {
        btn.classList.toggle('is-active', next);
        btn.setAttribute('aria-expanded', String(next));
      }
      return next;
    }

    _bindHelpPopover() {
      const btn = document.getElementById('quick-help-btn');
      const closeBtn = document.getElementById('quick-help-close-btn');
      const pop = document.getElementById('quick-help-popover');
      if (btn) {
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          this.toggleHelpPopover();
        });
      }
      if (closeBtn) {
        closeBtn.addEventListener('click', () => {
          this.toggleHelpPopover(false);
        });
      }
      document.addEventListener('click', (e) => {
        if (!this.isHelpPopoverOpen() || !pop) return;
        if (pop.contains(e.target) || (btn && btn.contains(e.target))) return;
        this.toggleHelpPopover(false);
      });
    }

    toggleMinimap() {
      const mm = this.engine && this.engine.minimapHud;
      if (mm && typeof mm.toggleCollapse === 'function') {
        const isCollapsed = mm.toggleCollapse();
        this.showToast(
          isCollapsed ? 'Radar LOD: Đã thu gọn (Phím M)' : 'Radar LOD: Đang mở rộng (Phím M)',
          1800
        );
        return isCollapsed;
      }
      const panel = document.getElementById('minimap-panel');
      if (panel) {
        const isCollapsed = panel.classList.toggle('is-collapsed');
        document.body.classList.toggle('minimap-collapsed', isCollapsed);
        return isCollapsed;
      }
      return false;
    }

    _syncMobileSheetMeta() {
      if (window.innerWidth > 768) return;
      const modeSrc = document.getElementById('mode-badge');
      const tileSrc = document.getElementById('gps-tile');
      const latSrc = document.getElementById('gps-lat');
      const lonSrc = document.getElementById('gps-lon');
      const elevSrc = document.getElementById('gps-elev');

      const modeOut = document.getElementById('mobile-meta-mode');
      const tileOut = document.getElementById('mobile-meta-tile');
      const coordsOut = document.getElementById('mobile-meta-coords');
      if (modeOut && modeSrc) modeOut.textContent = modeSrc.textContent;
      if (tileOut && tileSrc) tileOut.textContent = tileSrc.textContent;
      if (coordsOut && latSrc && lonSrc && elevSrc) {
        coordsOut.textContent = `${latSrc.textContent} • ${lonSrc.textContent} • ${elevSrc.textContent}`;
      }

      const navBtn = document.getElementById('mobile-navmode-btn');
      const navLabel = document.getElementById('quick-nav-mode-label');
      const navSrcBtn = document.getElementById('quick-nav-mode-btn');
      if (navBtn && navLabel) {
        const lblSpan = navBtn.querySelector('span');
        if (lblSpan) lblSpan.textContent = navLabel.textContent;
        if (navSrcBtn) navBtn.classList.toggle('active', navSrcBtn.classList.contains('is-active'));
      }

      const walkBtn = document.getElementById('mobile-walk-btn');
      const walkSrcBtn = document.getElementById('quick-walk-btn');
      if (walkBtn && walkSrcBtn) {
        walkBtn.classList.toggle('active', walkSrcBtn.classList.contains('is-active'));
      }
    }

    _bindMobileQuickSheet() {
      const bindForward = (mobileId, targetId, closeSheetAfter = false) => {
        const el = document.getElementById(mobileId);
        if (!el) return;
        el.addEventListener('click', () => {
          const target = document.getElementById(targetId);
          if (target) target.click();
          if (closeSheetAfter) {
            const panel = document.getElementById('control-panel');
            if (panel) panel.classList.add('collapsed');
            document.body.classList.remove('mobile-drawer-open');
          }
          setTimeout(() => this._syncMobileSheetMeta(), 30);
        });
      };

      bindForward('mobile-navmode-btn', 'quick-nav-mode-btn', false);
      bindForward('mobile-walk-btn', 'quick-walk-btn', true);
      bindForward('mobile-capture-btn', 'capture-4k-btn', true);
      bindForward('mobile-cinema-btn', 'cinema-mode-btn', true);

      const toggleBtn = document.getElementById('toggle-panel-btn');
      if (toggleBtn) {
        toggleBtn.addEventListener('click', () => {
          setTimeout(() => this._syncMobileSheetMeta(), 30);
        });
      }

      setInterval(() => {
        const panel = document.getElementById('control-panel');
        if (panel && !panel.classList.contains('collapsed') && window.innerWidth <= 768) {
          this._syncMobileSheetMeta();
        }
      }, 800);
    }

    _bindCinemaMode() {
      const enterBtn = document.getElementById('cinema-mode-btn');
      if (enterBtn) {
        enterBtn.addEventListener('click', () => {
          this.setCinemaMode();
        });
      }
      const exitBtn = document.getElementById('exit-cinema-btn');
      if (exitBtn) {
        exitBtn.addEventListener('click', () => {
          this.setCinemaMode(false);
        });
      }
    }

    /* ======================================================================
     * CHỤP ẢNH PNG 4K (3840x2160) & KHÔI PHỤC REALTIME TARGETS
     * ====================================================================== */

    _attachCaptureApi() {
      if (!this.engine) return;
      this.engine.captureScreenshot4K = () => this.captureScreenshot4K();
    }

    _downloadBlobOrUrl(href, filename, isObjectUrl) {
      const a = document.createElement('a');
      a.href = href;
      a.download = filename;
      a.style.display = 'none';
      document.body.appendChild(a);
      a.click();
      setTimeout(() => {
        if (a.parentNode) a.parentNode.removeChild(a);
        if (isObjectUrl) URL.revokeObjectURL(href);
      }, 1500);
    }

    captureScreenshot4K() {
      const engine = this.engine;
      if (!engine || !engine.renderer || !engine.camera || !engine.scene) {
        return Promise.resolve(null);
      }
      if (this._capturing4K) {
        return Promise.resolve(null);
      }

      this._capturing4K = true;
      const renderer = engine.renderer;
      const camera = engine.camera;
      const scene = engine.scene;
      const canvas = renderer.domElement;

      const sizeVec = typeof THREE !== 'undefined' ? new THREE.Vector2() : null;
      if (sizeVec && typeof renderer.getSize === 'function') {
        renderer.getSize(sizeVec);
      }
      const oldW = (sizeVec && sizeVec.x) || window.innerWidth;
      const oldH = (sizeVec && sizeVec.y) || window.innerHeight;
      const oldDpr = typeof renderer.getPixelRatio === 'function' ? renderer.getPixelRatio() : 1;
      const oldAspect = camera.aspect;

      // Tạm khóa engine.realtime để không bị rAF hoặc autoFps can thiệp trong lúc chụp 4K
      const rt = engine.realtime || null;
      const oldAutoFps = rt ? rt.autoFps : false;
      if (rt) {
        if (typeof rt.setForceSettled === 'function') rt.setForceSettled();
        rt.autoFps = false;
      }
      engine.realtime = null;

      const filename = `Dalat_3D_4K_${formatTimestamp(new Date())}.png`;
      let capturePromise = Promise.resolve(null);

      try {
        renderer.setPixelRatio(1);
        renderer.setSize(3840, 2160, false);
        if (camera.isPerspectiveCamera) {
          camera.aspect = 3840 / 2160;
          camera.updateProjectionMatrix();
        }

        if (rt) {
          if (typeof rt._allocateRenderTargets === 'function') {
            rt._allocateRenderTargets();
          }
          const elapsed = engine.clock ? engine.clock.elapsedTime : 0;
          rt.renderFrame(elapsed, engine.sunOffsetVec);
        } else {
          renderer.render(scene, camera);
        }

        if (canvas && typeof canvas.toBlob === 'function') {
          capturePromise = new Promise((resolve) => {
            canvas.toBlob((blob) => {
              if (blob) {
                const url = URL.createObjectURL(blob);
                this._downloadBlobOrUrl(url, filename, true);
                this.showToast(`Đã chụp ảnh PNG 4K (3840×2160): ${filename}`);
                resolve(filename);
              } else {
                this.showToast('Không thể xuất ảnh PNG 4K từ bộ đệm đồ họa.');
                resolve(null);
              }
            }, 'image/png');
          });
        } else if (canvas && typeof canvas.toDataURL === 'function') {
          const dataUrl = canvas.toDataURL('image/png');
          this._downloadBlobOrUrl(dataUrl, filename, false);
          this.showToast(`Đã chụp ảnh PNG 4K (3840×2160): ${filename}`);
          capturePromise = Promise.resolve(filename);
        }
      } catch (err) {
        console.error('[DalatAtlasHud] Lỗi khi chụp ảnh 4K:', err);
        this.showToast('Chụp ảnh 4K thất bại. Vui lòng thử lại.');
        capturePromise = Promise.resolve(null);
      } finally {
        engine.realtime = rt;
        renderer.setPixelRatio(oldDpr);
        renderer.setSize(oldW, oldH, false);
        if (camera.isPerspectiveCamera) {
          camera.aspect = oldAspect;
          camera.updateProjectionMatrix();
        }
        if (rt) {
          rt.autoFps = oldAutoFps;
          if (typeof rt._allocateRenderTargets === 'function') {
            rt._allocateRenderTargets();
          }
          if (typeof rt.markShadowDirty === 'function') {
            rt.markShadowDirty();
          }
        }
        this._capturing4K = false;
      }

      return capturePromise;
    }

    _bindCaptureButton() {
      const btn = document.getElementById('capture-4k-btn');
      if (!btn) return;
      btn.addEventListener('click', () => {
        if (this.engine && typeof this.engine.captureScreenshot4K === 'function') {
          this.engine.captureScreenshot4K();
        } else {
          this.captureScreenshot4K();
        }
      });
    }

    /* ======================================================================
     * CỬ CHỈ VUỐT ĐÓNG BOTTOM SHEET TRÊN MOBILE
     * ====================================================================== */

    _bindSheetSwipe(grabberId, sheetId, onDismiss) {
      const grabber = document.getElementById(grabberId);
      const sheet = document.getElementById(sheetId);
      if (!grabber || !sheet) return;

      let activePointerId = null;
      let startY = 0;
      let deltaY = 0;

      const resetVisual = () => {
        sheet.style.transition = '';
        sheet.style.transform = '';
      };

      grabber.addEventListener('pointerdown', (e) => {
        if (e.pointerType === 'mouse' && e.button !== 0) return;
        activePointerId = e.pointerId;
        startY = e.clientY;
        deltaY = 0;
        sheet.style.transition = 'none';
        try {
          grabber.setPointerCapture(e.pointerId);
        } catch (_) {}
      });

      grabber.addEventListener('pointermove', (e) => {
        if (e.pointerId !== activePointerId) return;
        deltaY = e.clientY - startY;
        if (deltaY > 0) {
          if (e.cancelable) e.preventDefault();
          sheet.style.transform = `translateY(${Math.min(deltaY, 260).toFixed(1)}px)`;
        } else {
          sheet.style.transform = '';
        }
      });

      const finishSwipe = (e) => {
        if (e.pointerId !== activePointerId) return;
        const finalDelta = Math.max(deltaY, e.clientY - startY);
        activePointerId = null;
        try {
          grabber.releasePointerCapture(e.pointerId);
        } catch (_) {}
        resetVisual();
        if (e.type === 'pointerup' && finalDelta > 45) {
          onDismiss(sheet);
        }
      };

      grabber.addEventListener('pointerup', finishSwipe);
      grabber.addEventListener('pointercancel', finishSwipe);
    }

    _bindMobileSheetGrabbers() {
      this._bindSheetSwipe('panel-sheet-grabber', 'control-panel', (panel) => {
        panel.classList.add('collapsed');
        document.body.classList.remove('mobile-drawer-open');
      });

      this._bindSheetSwipe('popup-sheet-grabber', 'landmark-info-popup', (popup) => {
        if (
          this.engine &&
          this.engine.minimapHud &&
          typeof this.engine.minimapHud.hideLandmarkPopup === 'function'
        ) {
          this.engine.minimapHud.hideLandmarkPopup();
        } else {
          popup.classList.add('hidden');
        }
      });
    }

    /* ======================================================================
     * PHÍM TẮT TOÀN CỤC (CAPTURE PHASE TRÁNH XUNG ĐỘT SKETCHUP / ENGINE)
     * ====================================================================== */

    _bindGlobalShortcuts() {
      window.addEventListener(
        'keydown',
        (e) => {
          const ctrlOrMeta = e.ctrlKey || e.metaKey;

          // Ctrl+K / Cmd+K -> Mở hoặc đóng modal tìm kiếm Architectural Atlas
          if (ctrlOrMeta && !e.altKey && e.code === 'KeyK') {
            e.preventDefault();
            e.stopPropagation();
            if (this.isSearchModalOpen()) {
              this.closeSearchModal();
            } else {
              this.openSearchModal();
            }
            return;
          }

          // Điều hướng bàn phím khi modal tìm kiếm đang mở
          if (this.isSearchModalOpen()) {
            if (e.code === 'Escape') {
              e.preventDefault();
              e.stopPropagation();
              this.closeSearchModal();
              return;
            }
            if (e.code === 'ArrowDown') {
              e.preventDefault();
              e.stopPropagation();
              this._setActiveResultIndex(this.activeIndex + 1);
              return;
            }
            if (e.code === 'ArrowUp') {
              e.preventDefault();
              e.stopPropagation();
              this._setActiveResultIndex(this.activeIndex - 1);
              return;
            }
            if (e.code === 'Enter') {
              e.preventDefault();
              e.stopPropagation();
              const targetIdx = this.activeIndex >= 0 ? this.activeIndex : 0;
              const selected = this.filteredPlaces[targetIdx];
              if (selected) this.selectPlace(selected);
              return;
            }
            return;
          }

          // Escape thoát chế độ Cinema hoặc đóng popover trợ giúp nhanh nếu đang mở
          if (e.code === 'Escape') {
            if (this.isHelpPopoverOpen()) {
              e.preventDefault();
              this.toggleHelpPopover(false);
              return;
            }
            if (this.isCinemaMode()) {
              e.preventDefault();
              this.setCinemaMode(false);
              return;
            }
          }

          // Không kích hoạt phím đơn khi đang gõ trong input/textarea/select
          if (isTypingTarget(e.target)) return;

          // Phím '?' bật/tắt hướng dẫn phím tắt nhanh
          if (
            (e.key === '?' || (e.code === 'Slash' && e.shiftKey)) &&
            !ctrlOrMeta &&
            !e.altKey &&
            !e.repeat
          ) {
            e.preventDefault();
            e.stopPropagation();
            this.toggleHelpPopover();
            return;
          }

          // Phím '/' mở nhanh tìm kiếm Architectural Atlas
          if (
            (e.key === '/' || e.code === 'Slash') &&
            !ctrlOrMeta &&
            !e.altKey &&
            !e.shiftKey &&
            !e.repeat
          ) {
            e.preventDefault();
            e.stopPropagation();
            this.openSearchModal();
            return;
          }

          // Phím 'M' thu gọn/mở rộng Radar Minimap
          if (
            e.code === 'KeyM' &&
            !ctrlOrMeta &&
            !e.altKey &&
            !e.shiftKey &&
            !e.repeat
          ) {
            e.preventDefault();
            this.toggleMinimap();
            return;
          }

          // Các phím H (Cinema) và P (Chụp 4K) chỉ chạy ngoài chế độ SketchUp
          if (this.isSketchupMode()) return;
          if (ctrlOrMeta || e.altKey || e.shiftKey || e.repeat) return;

          if (e.code === 'KeyH') {
            e.preventDefault();
            this.setCinemaMode();
            return;
          }

          if (e.code === 'KeyP') {
            e.preventDefault();
            if (this.engine && typeof this.engine.captureScreenshot4K === 'function') {
              this.engine.captureScreenshot4K();
            } else {
              this.captureScreenshot4K();
            }
          }
        },
        true
      );
    }
  }

  DalatAtlasHud.normalizeVi = normalizeVi;
  global.DalatAtlasHud = DalatAtlasHud;

  let initialized = false;
  function tryAutoInit() {
    if (initialized) return true;
    const engine = global.dalatEngine;
    if (engine && engine.renderer && engine.camera) {
      initialized = true;
      const hud = new DalatAtlasHud(engine);
      engine.atlasHud = hud;
      global.dalatAtlasHud = hud;
      return true;
    }
    return false;
  }

  function startInitWatcher() {
    if (tryAutoInit()) return;
    const startMs = Date.now();
    const pollTimer = setInterval(() => {
      if (tryAutoInit() || Date.now() - startMs >= 15000) {
        clearInterval(pollTimer);
      }
    }, 80);
  }

  if (document.readyState === 'loading') {
    window.addEventListener('DOMContentLoaded', startInitWatcher, { once: true });
  } else {
    startInitWatcher();
  }
})(window);
