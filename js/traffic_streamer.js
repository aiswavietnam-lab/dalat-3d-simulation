/**
 * traffic_streamer.js — Hệ Thống Giao Thông 3D Điêu Khắc & Tiện Ích Đường Phố Đà Lạt v2.4
 * Dự án: DALAT_3D_SIMULATION (Three.js r128)
 * ============================================================================
 * - Vận hành ~340 phương tiện 3D điêu khắc bo cong + bánh trụ tròn (Xe khách Phương Trang/Đà Lạt,
 *   Ô tô/Sedan cổ điển, Xe máy Scooter có người lái) chạy mượt theo làn phải & độ dốc địa hình
 * - Dựng 100% bằng THREE.InstancedMesh từ `./api/road-sidewalk-props.json` (60 FPS):
 *   1. Đèn đường 5 bóng kiểu Pháp (`lamps`, phát sáng theo `applyEmissiveScale`)
 *   2. Bồn cây vỉa hè (`tree_pits`: viền granite + đất ẩm)
 *   3. Cây vỉa hè 3 loài tỉa cao (`street_trees`: Phượng tím, Mai anh đào, Thông 3 lá)
 *   4. Chậu hoa vỉa hè (`flower_planters`: đất nung + tán lá + cụm hoa 2 sắc)
 *   5. Ghế gỗ công viên (`benches`: chân gang đen + nan gỗ thông)
 *   6. Đèn tín hiệu giao thông cần vươn (`traffic_signals`: 2 nhóm pha Đỏ/Vàng/Xanh 16s)
 *   7. Biển báo QCVN 41 (`traffic_signs`: CanvasTexture 128x128 sắc nét 4 loại)
 *   8. Hộ lan tôn lượn sóng (`guardrails`: thanh W-beam mạ kẽm + trụ thép)
 *   9. Trụ bollard phản quang (`bollards`: trụ đứng 0.8m + vòng vàng phản quang)
 */

(function (global) {
  'use strict';

  function mergePartGeometries(geoms, includeUv = false) {
    const clean = geoms.map((g) => (g.index ? g.toNonIndexed() : g));
    let totalVerts = 0;
    for (const g of clean) {
      totalVerts += g.attributes.position.count;
    }

    const pos = new Float32Array(totalVerts * 3);
    const nrm = new Float32Array(totalVerts * 3);
    const uvs = includeUv ? new Float32Array(totalVerts * 2) : null;
    let offset = 0;

    for (const g of clean) {
      if (!g.attributes.normal) g.computeVertexNormals();
      const p = g.attributes.position.array;
      const n = g.attributes.normal.array;
      pos.set(p, offset * 3);
      nrm.set(n, offset * 3);
      if (uvs && g.attributes.uv) {
        uvs.set(g.attributes.uv.array, offset * 2);
      }
      offset += g.attributes.position.count;
      g.dispose();
    }

    const out = new THREE.BufferGeometry();
    out.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    out.setAttribute('normal', new THREE.BufferAttribute(nrm, 3));
    if (uvs) {
      out.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    }
    out.computeBoundingSphere();
    return out;
  }

  function extrudeProfileSide(pts2D, width, bevel = 0.08) {
    const shape = new THREE.Shape();
    shape.moveTo(pts2D[0][0], pts2D[0][1]);
    for (let i = 1; i < pts2D.length; i++) {
      shape.lineTo(pts2D[i][0], pts2D[i][1]);
    }
    shape.closePath();
    const innerW = Math.max(0.1, width - bevel * 2);
    const g = new THREE.ExtrudeGeometry(shape, {
      depth: innerW,
      bevelEnabled: bevel > 0.005,
      bevelThickness: bevel,
      bevelSize: bevel,
      bevelSegments: 2,
      curveSegments: 4,
    });
    // Map Shape (+X -> forward +Z, +Y -> height +Y) & center extruded depth along X
    g.rotateY(-Math.PI * 0.5);
    g.translate(innerW * 0.5, 0, 0);
    return g;
  }

  function makeWheel(x, y, z, radius, tireW) {
    const w = new THREE.CylinderGeometry(radius, radius, tireW, 12);
    w.rotateZ(Math.PI * 0.5);
    w.translate(x, y, z);
    return w;
  }

  function makeBox(w, h, d, x = 0, y = 0, z = 0, rx = 0) {
    const b = new THREE.BoxGeometry(w, h, d);
    if (rx) b.rotateX(rx);
    b.translate(x, y, z);
    return b;
  }

  class DalatTrafficStreamer {
    constructor(scene, pbrLibrary = null) {
      this.scene = scene;
      this.pbrLibrary = pbrLibrary || null;
      this.loader = typeof THREE.GLTFLoader === 'function' ? new THREE.GLTFLoader() : null;
      this.group = new THREE.Group();
      this.group.name = 'layer_live_traffic';
      this.scene.add(this.group);

      this.routes = [];
      this.enabled = true;
      this.loaded = false;

      this.busMeshes = null;
      this.carMeshes = null;
      this.bikeMeshes = null;
      this.lampGroup = null;
      this.lampGlobeMat = null;
      this.lampHaloMat = null;
      this.lampHaloMesh = null;
      this.vehicleHeadMats = [];
      this.vehicleTailMats = [];
      this.propsGroup = null;
      this.streetTreeMaterials = new Set();
      this._currentNightFactor = 0.0;
      this._hasExplicitNightFactor = false;
      this._tmpFoliageHsl = { h: 0, s: 0, l: 0 };
      this._tmpFoliageCol = new THREE.Color();
      this._nightFoliageWarmTint = new THREE.Color(0x9a8874);
      this._tmpNightTintScaled = new THREE.Color();
      this._pendingEmissiveScale = 0.25;
      this._signalTimer = 0.0;
      this._signalMeshes = null;
      this._treeLoadSeq = 0;
      this._streetTreesReadyCount = 0;
      this._streetTreesTargetCount = 0;

      this._tmpMat = new THREE.Matrix4();
      this._tmpPos = new THREE.Vector3();
      this._tmpQuat = new THREE.Quaternion();
      this._tmpScale = new THREE.Vector3(1, 1, 1);
      this._tmpColor = new THREE.Color();
      this._pos = new THREE.Vector3();
      this._fwd = new THREE.Vector3();
      this._right = new THREE.Vector3();
      this._up = new THREE.Vector3();
      this._worldUp = new THREE.Vector3(0, 1, 0);
    }

    setVisible(vis) {
      this.enabled = Boolean(vis);
      this.group.visible = this.enabled;
    }

    _registerStreetFoliageMaterial(mat, isBlossom = false) {
      if (!mat || !mat.isMaterial) return;
      if (this.pbrLibrary && typeof this.pbrLibrary.registerFoliageMaterial === 'function') {
        this.pbrLibrary.registerFoliageMaterial(mat, { isBlossom: Boolean(isBlossom) });
        return;
      }
      mat.userData = mat.userData || {};
      if (!mat.userData._dalatStreetFoliageRegistered) {
        mat.userData._dalatStreetFoliageRegistered = true;
        if (mat.color) {
          if (!mat.userData._baseColor) mat.userData._baseColor = mat.color.clone();
          if (mat.userData._baseColorHex == null) mat.userData._baseColorHex = mat.color.getHex();
        }
        if (mat.userData._baseEnvMapIntensity == null) {
          mat.userData._baseEnvMapIntensity =
            mat.envMapIntensity != null ? mat.envMapIntensity : 0.5;
        }
        mat.userData._isBlossomFoliage = Boolean(isBlossom);
      }
      this.streetTreeMaterials.add(mat);
      this._applyStreetFoliageNightDamping(mat, this._currentNightFactor || 0.0);
    }

    _applyStreetFoliageNightDamping(mat, nightFactor) {
      if (!mat || !mat.userData || !mat.userData._dalatStreetFoliageRegistered) return;
      const baseColor = mat.userData._baseColor;
      const baseEnv =
        mat.userData._baseEnvMapIntensity != null ? mat.userData._baseEnvMapIntensity : 0.5;
      const isBlossom = Boolean(mat.userData._isBlossomFoliage);
      const nf = THREE.MathUtils.clamp(Number(nightFactor) || 0.0, 0.0, 1.0);
      const dampT = nf > 0.3 ? THREE.MathUtils.smoothstep(nf, 0.3, 0.92) : 0.0;

      if (dampT <= 0.001) {
        if (mat.color && baseColor) mat.color.copy(baseColor);
        mat.envMapIntensity = baseEnv;
        return;
      }

      mat.envMapIntensity = baseEnv * THREE.MathUtils.lerp(1.0, isBlossom ? 0.46 : 0.50, dampT);
      if (mat.color && baseColor) {
        const hsl = this._tmpFoliageHsl;
        const tmpCol = this._tmpFoliageCol;
        tmpCol.copy(baseColor);
        tmpCol.getHSL(hsl);
        if (isBlossom) {
          const nextS = hsl.s * THREE.MathUtils.lerp(1.0, 0.54, dampT);
          const nextL = hsl.l * THREE.MathUtils.lerp(1.0, 0.55, dampT);
          tmpCol.setHSL(hsl.h, nextS, nextL);
          this._tmpNightTintScaled
            .copy(this._nightFoliageWarmTint)
            .multiplyScalar(Math.max(0.26, nextL * 0.85));
          tmpCol.lerp(this._tmpNightTintScaled, dampT * 0.25);
        } else {
          const nextS = hsl.s * THREE.MathUtils.lerp(1.0, 0.78, dampT);
          const nextL = hsl.l * THREE.MathUtils.lerp(1.0, 0.70, dampT);
          tmpCol.setHSL(hsl.h, nextS, nextL);
        }
        mat.color.copy(tmpCol);
      }
    }

    /**
     * Điều tiết độ rực & độ sáng cây đường phố khi chuyển ngày/đêm (không làm mất màu gốc)
     */
    applyNightBalance(nightFactor) {
      const nf = THREE.MathUtils.clamp(Number(nightFactor) || 0.0, 0.0, 1.0);
      this._hasExplicitNightFactor = true;
      this._currentNightFactor = nf;
      for (const mat of this.streetTreeMaterials) {
        this._applyStreetFoliageNightDamping(mat, nf);
      }
    }

    applyEmissiveScale(scale) {
      const s = Number.isFinite(scale) ? Math.max(0.0, scale) : 0.25;
      this._pendingEmissiveScale = s;
      if (this.lampGlobeMat) {
        // Ban ngày sáng dịu tự nhiên; Hoàng hôn & Đêm rực ấm ăn Bloom dịu
        this.lampGlobeMat.emissiveIntensity = 0.14 + s * 1.65;
      }
      if (this.lampHaloMat) {
        const haloOp = s < 0.35 ? 0.0 : Math.min(0.44, Math.max(0.0, (s - 0.30) * 0.42));
        this.lampHaloMat.opacity = haloOp;
        if (this.lampHaloMesh) this.lampHaloMesh.visible = haloOp > 0.01;
      }
      const vehBoost = s >= 0.35 ? 1.0 + Math.min(1.0, (s - 0.35) * 0.85) : 0.85;
      for (const hm of this.vehicleHeadMats) {
        if (hm && hm.color) hm.color.setRGB(1.0 * vehBoost, 0.95 * vehBoost, 0.77 * vehBoost);
      }
      for (const tm of this.vehicleTailMats) {
        if (tm && tm.color) tm.color.setRGB(1.0 * vehBoost, 0.17 * vehBoost, 0.12 * vehBoost);
      }
      if (!this._hasExplicitNightFactor) {
        const derivedNf = THREE.MathUtils.clamp((s - 0.50) / 0.90, 0.0, 1.0);
        this._currentNightFactor = derivedNf;
        for (const mat of this.streetTreeMaterials) {
          this._applyStreetFoliageNightDamping(mat, derivedNf);
        }
      }
    }

    async loadRoutes(url = './api/road-traffic-routes.json') {
      // Load sculpted streetlamps concurrently (non-blocking)
      this._loadStreetLamps('./api/road-sidewalk-props.json');

      try {
        const resp = await fetch(url, { cache: 'no-cache' });
        if (!resp.ok) return false;
        const data = await resp.json();
        const rawRoutes = Array.isArray(data && data.routes) ? data.routes : [];
        if (rawRoutes.length === 0) return false;

        this.routes = [];
        for (const r of rawRoutes) {
          if (!Array.isArray(r.pts) || r.pts.length < 2) continue;
          const pts = r.pts.map((p) => new THREE.Vector3(p[0], p[1], p[2]));
          const cum = [0];
          let tot = 0;
          for (let i = 1; i < pts.length; i++) {
            tot += pts[i].distanceTo(pts[i - 1]);
            cum.push(tot);
          }
          if (tot < 80) continue;
          this.routes.push({
            tier: r.tier || 2,
            laneOff: r.lane_off || 1.8,
            loop: Boolean(r.loop),
            pts,
            cum,
            totalLen: tot,
          });
        }

        if (this.routes.length === 0) return false;
        this._spawnVehiclesAndMeshes();
        this.loaded = true;
        return true;
      } catch (_) {
        return false;
      }
    }

    async _loadStreetLamps(url) {
      try {
        const resp = await fetch(url, { cache: 'no-cache' });
        if (!resp.ok) return;
        const data = await resp.json();
        if (!data || typeof data !== 'object') return;
        this._buildStreetFurnitureFromProps(data);
      } catch (_) {}
    }

    _buildStreetFurnitureFromProps(data) {
      if (!data || typeof data !== 'object') return;

      if (!this.propsGroup) {
        this.propsGroup = new THREE.Group();
        this.propsGroup.name = 'layer_street_furniture_props';
        this.group.add(this.propsGroup);
      } else {
        while (this.propsGroup.children.length > 0) {
          this.propsGroup.remove(this.propsGroup.children[0]);
        }
        this.streetTreeMaterials.clear();
        this.lampGlobeMat = null;
        this.lampHaloMat = null;
        this.lampHaloMesh = null;
        this._signalMeshes = null;
      }

      if (Array.isArray(data.lamps) && data.lamps.length > 0) {
        this._buildLampInstances(data.lamps);
      }
      if (Array.isArray(data.tree_pits) && data.tree_pits.length > 0) {
        this._buildTreePitInstances(data.tree_pits);
      }
      if (Array.isArray(data.street_trees) && data.street_trees.length > 0) {
        this._buildStreetTreeInstances(data.street_trees);
      }
      if (Array.isArray(data.flower_planters) && data.flower_planters.length > 0) {
        this._buildFlowerPlanterInstances(data.flower_planters);
      }
      if (Array.isArray(data.benches) && data.benches.length > 0) {
        this._buildBenchInstances(data.benches);
      }
      if (Array.isArray(data.traffic_signals) && data.traffic_signals.length > 0) {
        this._buildTrafficSignalInstances(data.traffic_signals);
      }
      if (Array.isArray(data.traffic_signs) && data.traffic_signs.length > 0) {
        this._buildTrafficSignInstances(data.traffic_signs);
      }
      if (Array.isArray(data.guardrails) && data.guardrails.length > 0) {
        this._buildGuardrailInstances(data.guardrails);
      }
      if (Array.isArray(data.bollards) && data.bollards.length > 0) {
        this._buildBollardInstances(data.bollards);
      }
    }

    _composeYawMatrix(x, y, z, yaw = 0, scale = 1) {
      this._tmpPos.set(x, y, z);
      this._tmpQuat.setFromAxisAngle(this._worldUp, yaw || 0);
      this._tmpScale.set(scale, scale, scale);
      this._tmpMat.compose(this._tmpPos, this._tmpQuat, this._tmpScale);
      return this._tmpMat;
    }

    _filterValidCoords(items) {
      const out = [];
      for (let i = 0; i < items.length; i++) {
        const it = items[i];
        if (!Array.isArray(it) || it.length < 3) continue;
        if (!Number.isFinite(it[0]) || !Number.isFinite(it[1]) || !Number.isFinite(it[2])) continue;
        out.push(it);
      }
      return out;
    }

    _buildLampInstances(rawLamps) {
      const lamps = this._filterValidCoords(rawLamps);
      const n = lamps.length;
      if (n === 0) return;

      // 1. Cast-iron heritage dark-green post & curved 5-arm top candelabra
      const postParts = [];
      const basePed = new THREE.CylinderGeometry(0.14, 0.24, 0.85, 8);
      basePed.translate(0, 0.42, 0);
      postParts.push(basePed);
      const shaft = new THREE.CylinderGeometry(0.065, 0.115, 4.15, 8);
      shaft.translate(0, 2.88, 0);
      postParts.push(shaft);
      postParts.push(makeBox(0.95, 0.08, 0.08, 0, 4.92, 0));
      postParts.push(makeBox(0.08, 0.08, 0.95, 0, 4.92, 0));
      const postGeo = mergePartGeometries(postParts);

      // 2. Warm brass collar & 5 lantern cups
      const brassParts = [];
      const midCollar = new THREE.CylinderGeometry(0.16, 0.16, 0.12, 8);
      midCollar.translate(0, 0.88, 0);
      brassParts.push(midCollar);
      for (const [gx, gy, gz] of [
        [0, 5.25, 0],
        [-0.44, 4.98, 0],
        [0.44, 4.98, 0],
        [0, 4.98, -0.44],
        [0, 4.98, 0.44],
      ]) {
        const cup = new THREE.CylinderGeometry(0.09, 0.05, 0.12, 7);
        cup.translate(gx, gy, gz);
        brassParts.push(cup);
      }
      const brassGeo = mergePartGeometries(brassParts);

      // 3. 5 glowing frosted cream globes
      const globeParts = [];
      for (const [gx, gy, gz, rad] of [
        [0, 5.45, 0, 0.2],
        [-0.44, 5.16, 0, 0.155],
        [0.44, 5.16, 0, 0.155],
        [0, 5.16, -0.44, 0.155],
        [0, 5.16, 0.44, 0.155],
      ]) {
        const sp = new THREE.SphereGeometry(rad, 8, 6);
        sp.translate(gx, gy, gz);
        globeParts.push(sp);
      }
      const globeGeo = mergePartGeometries(globeParts);

      const mPost = new THREE.InstancedMesh(
        postGeo,
        new THREE.MeshStandardMaterial({ color: 0x1e352a, roughness: 0.55, metalness: 0.65 }),
        n
      );
      const mBrass = new THREE.InstancedMesh(
        brassGeo,
        new THREE.MeshStandardMaterial({ color: 0xc59a45, roughness: 0.35, metalness: 0.8 }),
        n
      );
      this.lampGlobeMat = new THREE.MeshStandardMaterial({
        color: 0xf9efd6,
        emissive: new THREE.Color(0xffc96b),
        emissiveIntensity: 0.14 + this._pendingEmissiveScale * 1.55,
        roughness: 0.34,
        metalness: 0.05,
      });
      const mGlobes = new THREE.InstancedMesh(globeGeo, this.lampGlobeMat, n);
      mPost.name = 'props_lamps_post';
      mBrass.name = 'props_lamps_brass';
      mGlobes.name = 'props_lamps_globes';
      mPost.castShadow = true;
      mPost.receiveShadow = true;
      mPost.frustumCulled = false;
      mBrass.frustumCulled = false;
      mGlobes.frustumCulled = false;

      for (let i = 0; i < n; i++) {
        const it = lamps[i];
        const mat = this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1);
        mPost.setMatrixAt(i, mat);
        mBrass.setMatrixAt(i, mat);
        mGlobes.setMatrixAt(i, mat);
      }
      mPost.instanceMatrix.needsUpdate = true;
      mBrass.instanceMatrix.needsUpdate = true;
      mGlobes.instanceMatrix.needsUpdate = true;
      this.propsGroup.add(mPost, mBrass, mGlobes);

      // 4. Quầng hào quang đèn đường ban đêm (1 draw call AdditiveBlending, tắt hoàn toàn ban ngày)
      if (typeof document !== 'undefined') {
        const hCanvas = document.createElement('canvas');
        hCanvas.width = 128;
        hCanvas.height = 128;
        const hCtx = hCanvas.getContext('2d');
        const grad = hCtx.createRadialGradient(64, 64, 2, 64, 64, 62);
        grad.addColorStop(0.0, 'rgba(255, 240, 196, 1.0)');
        grad.addColorStop(0.32, 'rgba(255, 198, 102, 0.68)');
        grad.addColorStop(0.68, 'rgba(255, 156, 51, 0.22)');
        grad.addColorStop(1.0, 'rgba(255, 140, 30, 0.0)');
        hCtx.fillStyle = grad;
        hCtx.fillRect(0, 0, 128, 128);
        const haloTex = new THREE.CanvasTexture(hCanvas);
        haloTex.encoding = THREE.sRGBEncoding;

        const q1 = new THREE.PlaneGeometry(2.8, 2.8);
        q1.translate(0, 5.32, 0);
        const q2 = new THREE.PlaneGeometry(2.8, 2.8);
        q2.rotateY(Math.PI * 0.5);
        q2.translate(0, 5.32, 0);
        const haloGeo = mergePartGeometries([q1, q2], true);

        const sNow = this._pendingEmissiveScale || 0.25;
        const initOp = sNow < 0.35 ? 0.0 : Math.min(0.44, Math.max(0.0, (sNow - 0.30) * 0.42));
        this.lampHaloMat = new THREE.MeshBasicMaterial({
          map: haloTex,
          transparent: true,
          opacity: initOp,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
          side: THREE.DoubleSide,
        });
        const mHalo = new THREE.InstancedMesh(haloGeo, this.lampHaloMat, n);
        mHalo.name = 'props_lamps_night_halos';
        mHalo.frustumCulled = false;
        mHalo.visible = initOp > 0.01;
        for (let i = 0; i < n; i++) {
          const it = lamps[i];
          mHalo.setMatrixAt(i, this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1));
        }
        mHalo.instanceMatrix.needsUpdate = true;
        this.lampHaloMesh = mHalo;
        this.propsGroup.add(mHalo);
      }
    }

    _buildTreePitInstances(rawPits) {
      const pits = this._filterValidCoords(rawPits);
      const n = pits.length;
      if (n === 0) return;

      // Viền đá granite vuông 1.28 x 0.22 x 1.28m (4 thanh viền rỗng giữa tránh z-fighting với đất)
      const borderGeo = mergePartGeometries([
        makeBox(1.28, 0.22, 0.12, 0, 0.09, -0.58),
        makeBox(1.28, 0.22, 0.12, 0, 0.09, 0.58),
        makeBox(0.12, 0.22, 1.04, -0.58, 0.09, 0),
        makeBox(0.12, 0.22, 1.04, 0.58, 0.09, 0),
      ]);
      // Phần đất nâu ẩm 1.04 x 0.16 x 1.04m ở giữa
      const soilGeo = makeBox(1.04, 0.16, 1.04, 0, 0.06, 0);

      const borderMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#8E9297').convertSRGBToLinear(),
        roughness: 0.78,
        metalness: 0.06,
      });
      const soilMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#4B3524').convertSRGBToLinear(),
        roughness: 0.94,
        metalness: 0.02,
      });

      const mBorder = new THREE.InstancedMesh(borderGeo, borderMat, n);
      const mSoil = new THREE.InstancedMesh(soilGeo, soilMat, n);
      mBorder.name = 'props_tree_pits_granite';
      mSoil.name = 'props_tree_pits_soil';
      mBorder.receiveShadow = true;
      mSoil.receiveShadow = true;
      mBorder.frustumCulled = false;
      mSoil.frustumCulled = false;

      for (let i = 0; i < n; i++) {
        const it = pits[i];
        const mat = this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1);
        mBorder.setMatrixAt(i, mat);
        mSoil.setMatrixAt(i, mat);
      }
      mBorder.instanceMatrix.needsUpdate = true;
      mSoil.instanceMatrix.needsUpdate = true;
      this.propsGroup.add(mBorder, mSoil);
    }

    _buildStreetTreeInstances(rawTrees) {
      const trees = this._filterValidCoords(rawTrees);
      const total = trees.length;
      if (total === 0) return;

      const bySpecies = [[], [], []];
      for (let i = 0; i < total; i++) {
        const it = trees[i];
        const yaw = it[3] || 0;
        const sc = Number.isFinite(it[4]) && it[4] > 0.1 ? it[4] : 1.0;
        const spRaw = it.length >= 6 && Number.isFinite(it[5]) ? Math.round(it[5]) : 0;
        const spIdx = spRaw >= 0 && spRaw <= 2 ? spRaw : ((spRaw % 3) + 3) % 3;
        bySpecies[spIdx].push([it[0], it[1], it[2], yaw, sc]);
      }

      if (!this.loader) {
        this._buildStreetTreeFallback(bySpecies);
        return;
      }

      const seq = ++this._treeLoadSeq;
      const SPECIES_SPECS = [
        { spIdx: 0, url: './assets/foliage_pbr_ultra/phuong_tim_dalat.glb', baseScale: 0.58, tag: 'phuong_tim' },
        { spIdx: 1, url: './assets/foliage_pbr_ultra/mai_anh_dao.glb', baseScale: 0.66, tag: 'mai_anh_dao' },
        { spIdx: 2, url: './assets/foliage_pbr_ultra/pine_dalat_young.glb', baseScale: 0.62, tag: 'pine_young' },
      ];
      this._streetTreesReadyCount = 0;
      this._streetTreesTargetCount = SPECIES_SPECS.filter((s) => bySpecies[s.spIdx] && bySpecies[s.spIdx].length > 0).length;

      SPECIES_SPECS.forEach((spec) => {
        const list = bySpecies[spec.spIdx];
        if (!list || list.length === 0) return;
        this.loader.load(
          spec.url,
          (gltf) => {
            if (seq !== this._treeLoadSeq || !this.propsGroup) return;
            const root = gltf.scene || (gltf.scenes && gltf.scenes[0]);
            if (!root) {
              this._streetTreesReadyCount++;
              return;
            }
            const isBlossomSp = spec.spIdx === 0 || spec.spIdx === 1;
            root.traverse((obj) => {
              if (obj.isMesh && obj.material && isBlossomSp) {
                const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
                for (const m of mats) {
                  if (!m) continue;
                  const mn = String(m.name || '').toLowerCase();
                  if (!/bark|trunk|stem|wood/i.test(mn)) {
                    m.userData = m.userData || {};
                    m.userData._isBlossomFoliage = true;
                  }
                }
              }
            });
            if (this.pbrLibrary) {
              this.pbrLibrary.upgradeObjectHierarchy(root, false);
            }
            const leafParts = [];
            root.updateMatrixWorld(true);
            root.traverse((obj) => {
              if (obj.isMesh && obj.geometry) {
                leafParts.push(obj);
              }
            });
            leafParts.forEach((srcMesh, partIdx) => {
              const geo = srcMesh.geometry.clone();
              geo.applyMatrix4(srcMesh.matrixWorld);
              const mat = Array.isArray(srcMesh.material) ? srcMesh.material[0] : srcMesh.material;
              if (mat) {
                const mName = String(mat.name || '').toLowerCase();
                if (/blossom|needle|alphamask|foliage|canopy/i.test(mName)) {
                  mat.alphaTest = 0.42;
                  mat.side = THREE.DoubleSide;
                  mat.transparent = false;
                  mat.needsUpdate = true;
                }
                if (!/bark|trunk|stem|wood/i.test(mName)) {
                  this._registerStreetFoliageMaterial(mat, isBlossomSp);
                }
              }
              const inst = new THREE.InstancedMesh(geo, mat, list.length);
              inst.name = `props_street_trees_pbr_sp${spec.spIdx}_m${partIdx}_${spec.tag}`;
              inst.castShadow = true;
              inst.receiveShadow = true;
              inst.frustumCulled = false;

              for (let i = 0; i < list.length; i++) {
                const it = list[i];
                const finalScale = spec.baseScale * it[4];
                inst.setMatrixAt(i, this._composeYawMatrix(it[0], it[1] - 0.12, it[2], it[3], finalScale));
                const v = 0.88 + ((i * 53 + spec.spIdx * 17) % 21) * 0.01;
                if (spec.spIdx === 0) {
                  this._tmpColor.setRGB(v * 0.97, v * 0.96, Math.min(1.08, v * 1.03));
                } else if (spec.spIdx === 1) {
                  this._tmpColor.setRGB(Math.min(1.08, v * 1.03), v * 0.97, v * 0.99);
                } else {
                  this._tmpColor.setRGB(v * 0.95, Math.min(1.08, v * 1.02), v * 0.94);
                }
                inst.setColorAt(i, this._tmpColor);
              }
              inst.instanceMatrix.needsUpdate = true;
              if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
              this.propsGroup.add(inst);
            });
            this._streetTreesReadyCount++;
          },
          undefined,
          () => {
            if (seq !== this._treeLoadSeq || !this.propsGroup) return;
            const singleSpecies = [[], [], []];
            singleSpecies[spec.spIdx] = list;
            this._buildStreetTreeFallback(singleSpecies);
            this._streetTreesReadyCount++;
          }
        );
      });
    }

    _buildStreetTreeFallback(bySpecies) {
      const flat = [...bySpecies[0], ...bySpecies[1], ...bySpecies[2]];
      const total = flat.length;
      if (total === 0) return;

      // Dự phòng nếu chưa có GLTFLoader: thân gỗ mảnh + tán đa cụm
      const trunkParts = [];
      const mainTrunk = new THREE.CylinderGeometry(0.075, 0.135, 2.95, 6);
      mainTrunk.translate(0, 1.38, 0);
      trunkParts.push(mainTrunk);
      const trunkGeo = mergePartGeometries(trunkParts);
      const trunkMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#5A3E2B').convertSRGBToLinear(),
        roughness: 0.92,
        metalness: 0.02,
      });
      const mTrunks = new THREE.InstancedMesh(trunkGeo, trunkMat, total);
      mTrunks.name = 'props_street_trees_trunks_fb';
      mTrunks.castShadow = true;
      mTrunks.receiveShadow = true;
      mTrunks.frustumCulled = false;

      for (let i = 0; i < total; i++) {
        const it = flat[i];
        mTrunks.setMatrixAt(i, this._composeYawMatrix(it[0], it[1], it[2], it[3], it[4]));
      }
      mTrunks.instanceMatrix.needsUpdate = true;
      this.propsGroup.add(mTrunks);

      const buildColoredCanopyGeo = (specs) => {
        const chunks = [];
        let totalVerts = 0;
        const cTmp = new THREE.Color();
        for (const [rx, ry, rz, px, py, pz, sx, sy, sz, rotY, hexCol] of specs) {
          const baseG = new THREE.IcosahedronGeometry(1.0, 1);
          baseG.scale(rx * sx, ry * sy, rz * sz);
          if (rotY) baseG.rotateY(rotY);
          baseG.translate(px, py, pz);
          const nonIdx = baseG.toNonIndexed();
          nonIdx.computeVertexNormals();
          baseG.dispose();
          const posArr = nonIdx.attributes.position.array;
          const nrmArr = nonIdx.attributes.normal.array;
          const vCount = posArr.length / 3;
          cTmp.set(hexCol).convertSRGBToLinear();
          chunks.push({ posArr, nrmArr, vCount, r: cTmp.r, g: cTmp.g, b: cTmp.b });
          totalVerts += vCount;
        }
        const outPos = new Float32Array(totalVerts * 3);
        const outNrm = new Float32Array(totalVerts * 3);
        const outCol = new Float32Array(totalVerts * 3);
        let ptr = 0;
        for (const ch of chunks) {
          outPos.set(ch.posArr, ptr * 3);
          outNrm.set(ch.nrmArr, ptr * 3);
          for (let vi = 0; vi < ch.vCount; vi++) {
            const o = (ptr + vi) * 3;
            outCol[o] = ch.r;
            outCol[o + 1] = ch.g;
            outCol[o + 2] = ch.b;
          }
          ptr += ch.vCount;
        }
        const merged = new THREE.BufferGeometry();
        merged.setAttribute('position', new THREE.BufferAttribute(outPos, 3));
        merged.setAttribute('normal', new THREE.BufferAttribute(outNrm, 3));
        merged.setAttribute('color', new THREE.BufferAttribute(outCol, 3));
        return merged;
      };

      const cols = ['#8B6FD0', '#EE9FC0', '#336642'];
      const names = ['props_trees_jacaranda_fb', 'props_trees_cherry_blossom_fb', 'props_trees_pine_fb'];
      for (let sp = 0; sp < 3; sp++) {
        if (!bySpecies[sp] || bySpecies[sp].length === 0) continue;
        const g = buildColoredCanopyGeo([
          [0.72, 0.46, 0.68, 0.0, 3.6, 0.0, 1, 1, 1, 0.4, cols[sp]],
          [0.54, 0.40, 0.52, 0.35, 3.9, 0.25, 1, 1, 1, 1.5, cols[sp]],
        ]);
        const m = new THREE.MeshStandardMaterial({ color: 0xffffff, vertexColors: true, roughness: 0.80, metalness: 0.02 });
        this._registerStreetFoliageMaterial(m, sp === 0 || sp === 1);
        this._fillTreeCanopyInstances(g, m, bySpecies[sp], names[sp], sp);
      }
    }

    _fillTreeCanopyInstances(geo, mat, list, name, speciesId) {
      const count = list.length;
      const mesh = new THREE.InstancedMesh(geo, mat, count);
      mesh.name = name;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.frustumCulled = false;

      for (let i = 0; i < count; i++) {
        const it = list[i];
        mesh.setMatrixAt(i, this._composeYawMatrix(it[0], it[1], it[2], it[3], it[4]));
        const v = 0.88 + ((i * 53 + speciesId * 17) % 23) * 0.010;
        if (speciesId === 0) {
          this._tmpColor.setRGB(v * 0.96, v * 0.94, Math.min(1.12, v * 1.04));
        } else if (speciesId === 1) {
          this._tmpColor.setRGB(Math.min(1.10, v * 1.04), v * 0.96, v * 0.99);
        } else {
          this._tmpColor.setRGB(v * 0.93, Math.min(1.10, v * 1.02), v * 0.92);
        }
        mesh.setColorAt(i, this._tmpColor);
      }
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
      this.propsGroup.add(mesh);
    }

    _buildFlowerPlanterInstances(rawPlanters) {
      const planters = this._filterValidCoords(rawPlanters);
      const n = planters.length;
      if (n === 0) return;

      // 1. Chậu đất nung
      const potBody = new THREE.CylinderGeometry(0.42, 0.28, 0.44, 8);
      potBody.translate(0, 0.20, 0);
      const potRim = new THREE.CylinderGeometry(0.45, 0.43, 0.07, 8);
      potRim.translate(0, 0.40, 0);
      const potGeo = mergePartGeometries([potBody, potRim]);
      const potMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#B55A38').convertSRGBToLinear(),
        roughness: 0.84,
        metalness: 0.03,
      });

      // 2. Tán lá xanh
      const leafParts = [];
      for (const [lx, ly, lz, rad] of [
        [0, 0.48, 0, 0.34],
        [0.18, 0.46, 0.14, 0.24],
        [-0.17, 0.46, -0.15, 0.24],
        [-0.14, 0.46, 0.16, 0.22],
      ]) {
        const lf = new THREE.DodecahedronGeometry(rad, 0);
        lf.scale(1.1, 0.72, 1.1);
        lf.translate(lx, ly, lz);
        leafParts.push(lf);
      }
      const leafGeo = mergePartGeometries(leafParts);
      const leafMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#3A6F3B').convertSRGBToLinear(),
        roughness: 0.80,
        metalness: 0.02,
      });
      this._registerStreetFoliageMaterial(leafMat, false);

      // 3. Cụm hoa (color_idx: 0 = hồng đỏ, 1 = xanh tím)
      const flowerParts = [];
      for (const [fx, fy, fz, fr] of [
        [0, 0.64, 0, 0.15],
        [0.18, 0.58, 0.12, 0.12],
        [-0.18, 0.57, -0.12, 0.12],
        [0.12, 0.56, -0.18, 0.11],
        [-0.13, 0.58, 0.17, 0.11],
      ]) {
        const fl = new THREE.DodecahedronGeometry(fr, 0);
        fl.translate(fx, fy, fz);
        flowerParts.push(fl);
      }
      const flowerGeo = mergePartGeometries(flowerParts);
      const flowerMat = new THREE.MeshStandardMaterial({
        color: 0xffffff,
        roughness: 0.68,
        metalness: 0.02,
      });
      this._registerStreetFoliageMaterial(flowerMat, true);

      const mPot = new THREE.InstancedMesh(potGeo, potMat, n);
      const mLeaf = new THREE.InstancedMesh(leafGeo, leafMat, n);
      const mFlower = new THREE.InstancedMesh(flowerGeo, flowerMat, n);
      mPot.name = 'props_planters_pot';
      mLeaf.name = 'props_planters_leaf';
      mFlower.name = 'props_planters_flower';
      mPot.receiveShadow = true;
      mPot.frustumCulled = false;
      mLeaf.frustumCulled = false;
      mFlower.frustumCulled = false;

      const cPinkRed = new THREE.Color('#E63968').convertSRGBToLinear();
      const cBlueViolet = new THREE.Color('#6D4EE8').convertSRGBToLinear();

      for (let i = 0; i < n; i++) {
        const it = planters[i];
        const mat = this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1);
        mPot.setMatrixAt(i, mat);
        mLeaf.setMatrixAt(i, mat);
        mFlower.setMatrixAt(i, mat);

        const cIdx = it.length >= 5 && Number.isFinite(it[4]) ? Math.abs(Math.round(it[4])) % 2 : i % 2;
        const baseC = cIdx === 0 ? cPinkRed : cBlueViolet;
        const shade = 0.90 + ((i * 31) % 17) * 0.012;
        this._tmpColor.copy(baseC).multiplyScalar(shade);
        mFlower.setColorAt(i, this._tmpColor);
      }
      mPot.instanceMatrix.needsUpdate = true;
      mLeaf.instanceMatrix.needsUpdate = true;
      mFlower.instanceMatrix.needsUpdate = true;
      if (mFlower.instanceColor) mFlower.instanceColor.needsUpdate = true;
      this.propsGroup.add(mPot, mLeaf, mFlower);
    }

    _buildBenchInstances(rawBenches) {
      const benches = this._filterValidCoords(rawBenches);
      const n = benches.length;
      if (n === 0) return;

      // 1. 2 chân gang đen + khung tựa lưng + tay vịn (mặt ghế quay về +Z)
      const ironParts = [];
      for (const sx of [-0.66, 0.66]) {
        ironParts.push(makeBox(0.06, 0.45, 0.06, sx, 0.20, 0.18));  // chân trước
        ironParts.push(makeBox(0.06, 0.45, 0.06, sx, 0.20, -0.18)); // chân sau
        ironParts.push(makeBox(0.06, 0.06, 0.46, sx, 0.40, 0.0));   // thanh đỡ ngồi
        ironParts.push(makeBox(0.05, 0.50, 0.05, sx, 0.65, -0.22, -0.18)); // khung tựa lưng
        ironParts.push(makeBox(0.06, 0.04, 0.44, sx, 0.58, -0.01)); // tay vịn
        ironParts.push(makeBox(0.05, 0.18, 0.05, sx, 0.49, 0.17));  // trụ đỡ tay vịn trước
      }
      const ironGeo = mergePartGeometries(ironParts);
      const ironMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#1F2328').convertSRGBToLinear(),
        roughness: 0.48,
        metalness: 0.72,
      });

      // 2. Mặt nan gỗ thông & tựa lưng
      const woodParts = [];
      for (const sz of [-0.14, 0.01, 0.16]) {
        woodParts.push(makeBox(1.64, 0.04, 0.12, 0, 0.44, sz));
      }
      for (const [wy, wz] of [
        [0.57, -0.21],
        [0.70, -0.235],
        [0.83, -0.26],
      ]) {
        woodParts.push(makeBox(1.64, 0.095, 0.035, 0, wy, wz, -0.18));
      }
      const woodGeo = mergePartGeometries(woodParts);
      const woodMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#A86E3E').convertSRGBToLinear(),
        roughness: 0.72,
        metalness: 0.05,
      });

      const mIron = new THREE.InstancedMesh(ironGeo, ironMat, n);
      const mWood = new THREE.InstancedMesh(woodGeo, woodMat, n);
      mIron.name = 'props_benches_iron';
      mWood.name = 'props_benches_wood';
      mIron.castShadow = true;
      mWood.castShadow = true;
      mWood.receiveShadow = true;
      mIron.frustumCulled = false;
      mWood.frustumCulled = false;

      for (let i = 0; i < n; i++) {
        const it = benches[i];
        const mat = this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1);
        mIron.setMatrixAt(i, mat);
        mWood.setMatrixAt(i, mat);
      }
      mIron.instanceMatrix.needsUpdate = true;
      mWood.instanceMatrix.needsUpdate = true;
      this.propsGroup.add(mIron, mWood);
    }

    _buildTrafficSignalInstances(rawSignals) {
      const signals = this._filterValidCoords(rawSignals);
      const n = signals.length;
      if (n === 0) return;

      // 1. Trụ thép xám cao 5.4m + tay vươn ngang hướng +Z (+2.6m)
      const poleParts = [];
      const baseFoot = new THREE.CylinderGeometry(0.24, 0.28, 0.24, 10);
      baseFoot.translate(0, 0.10, 0);
      poleParts.push(baseFoot);
      const mast = new THREE.CylinderGeometry(0.11, 0.16, 5.44, 10);
      mast.translate(0, 2.68, 0);
      poleParts.push(mast);
      const cap = new THREE.SphereGeometry(0.11, 8, 6);
      cap.translate(0, 5.40, 0);
      poleParts.push(cap);
      const arm = new THREE.CylinderGeometry(0.075, 0.095, 2.62, 8);
      arm.rotateX(Math.PI * 0.5);
      arm.translate(0, 5.20, 1.30);
      poleParts.push(arm);
      const brace = new THREE.CylinderGeometry(0.045, 0.045, 1.36, 6);
      brace.rotateX(0.88);
      brace.translate(0, 4.78, 0.54);
      poleParts.push(brace);
      const poleGeo = mergePartGeometries(poleParts);

      // 2. Hộp đèn ngang (housing đen + 3 kính nền tối khi đèn tắt)
      const boxParts = [
        makeBox(1.22, 0.36, 0.24, 0, 4.92, 2.58),
        makeBox(0.10, 0.18, 0.12, 0, 5.10, 2.58),
      ];
      for (const lx of [-0.36, 0.0, 0.36]) {
        const darkLens = new THREE.CylinderGeometry(0.105, 0.105, 0.255, 12);
        darkLens.rotateX(Math.PI * 0.5);
        darkLens.translate(lx, 4.92, 2.58);
        boxParts.push(darkLens);
      }
      const housingGeo = mergePartGeometries(boxParts);

      const poleMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#707982').convertSRGBToLinear(),
        roughness: 0.42,
        metalness: 0.78,
      });
      const housingMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#191D22').convertSRGBToLinear(),
        roughness: 0.38,
        metalness: 0.45,
      });

      const mPole = new THREE.InstancedMesh(poleGeo, poleMat, n);
      const mHousing = new THREE.InstancedMesh(housingGeo, housingMat, n);
      mPole.name = 'props_signals_pole';
      mHousing.name = 'props_signals_housing';
      mPole.castShadow = true;
      mPole.frustumCulled = false;
      mHousing.frustumCulled = false;

      const g0 = [];
      const g1 = [];
      for (let i = 0; i < n; i++) {
        const it = signals[i];
        const mat = this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1);
        mPole.setMatrixAt(i, mat);
        mHousing.setMatrixAt(i, mat);
        const grp = it.length >= 5 && Number.isFinite(it[4]) ? Math.abs(Math.round(it[4])) % 2 : 0;
        if (grp === 0) g0.push(it);
        else g1.push(it);
      }
      mPole.instanceMatrix.needsUpdate = true;
      mHousing.instanceMatrix.needsUpdate = true;
      this.propsGroup.add(mPole, mHousing);

      const makeLensGeo = (offsetX) => {
        const lg = new THREE.CylinderGeometry(0.095, 0.095, 0.275, 12);
        lg.rotateX(Math.PI * 0.5);
        lg.translate(offsetX, 4.92, 2.58);
        return lg;
      };
      const redGeo = makeLensGeo(-0.36);
      const amberGeo = makeLensGeo(0.0);
      const greenGeo = makeLensGeo(0.36);

      const redMat = new THREE.MeshBasicMaterial({ color: 0xff2b1f });
      const amberMat = new THREE.MeshBasicMaterial({ color: 0xffb800 });
      const greenMat = new THREE.MeshBasicMaterial({ color: 0x16ea6d });

      const buildGroupBulbs = (list, tag) => {
        if (list.length === 0) return null;
        const mR = new THREE.InstancedMesh(redGeo, redMat, list.length);
        const mA = new THREE.InstancedMesh(amberGeo, amberMat, list.length);
        const mG = new THREE.InstancedMesh(greenGeo, greenMat, list.length);
        mR.name = `props_signals_${tag}_red`;
        mA.name = `props_signals_${tag}_amber`;
        mG.name = `props_signals_${tag}_green`;
        mR.frustumCulled = false;
        mA.frustumCulled = false;
        mG.frustumCulled = false;
        for (let i = 0; i < list.length; i++) {
          const it = list[i];
          const mat = this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1);
          mR.setMatrixAt(i, mat);
          mA.setMatrixAt(i, mat);
          mG.setMatrixAt(i, mat);
        }
        mR.instanceMatrix.needsUpdate = true;
        mA.instanceMatrix.needsUpdate = true;
        mG.instanceMatrix.needsUpdate = true;
        this.propsGroup.add(mR, mA, mG);
        return { mR, mA, mG };
      };

      this._signalMeshes = {
        g0: buildGroupBulbs(g0, 'g0'),
        g1: buildGroupBulbs(g1, 'g1'),
      };
      this._applySignalPhase();
    }

    _applySignalPhase() {
      const sm = this._signalMeshes;
      if (!sm) return;
      const t = this._signalTimer;
      if (sm.g0) {
        sm.g0.mG.visible = t < 6.5;
        sm.g0.mA.visible = t >= 6.5 && t < 8.0;
        sm.g0.mR.visible = t >= 8.0;
      }
      if (sm.g1) {
        sm.g1.mR.visible = t < 8.0;
        sm.g1.mG.visible = t >= 8.0 && t < 14.5;
        sm.g1.mA.visible = t >= 14.5;
      }
    }

    _makeTrafficSignTexture(kind) {
      if (typeof document === 'undefined') return null;
      const canvas = document.createElement('canvas');
      canvas.width = 128;
      canvas.height = 128;
      const ctx = canvas.getContext('2d');
      if (!ctx) return null;

      ctx.clearRect(0, 0, 128, 128);
      const cx = 64;
      const cy = 64;

      if (kind === 0) {
        // 0 = STOP bát giác đỏ chữ STOP
        const r = 56;
        ctx.beginPath();
        for (let i = 0; i < 8; i++) {
          const ang = (i * Math.PI) / 4 + Math.PI / 8;
          const px = cx + r * Math.cos(ang);
          const py = cy + r * Math.sin(ang);
          if (i === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.closePath();
        ctx.fillStyle = '#D9211B';
        ctx.fill();

        const rIn = 50;
        ctx.beginPath();
        for (let i = 0; i < 8; i++) {
          const ang = (i * Math.PI) / 4 + Math.PI / 8;
          const px = cx + rIn * Math.cos(ang);
          const py = cy + rIn * Math.sin(ang);
          if (i === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.closePath();
        ctx.lineWidth = 4;
        ctx.strokeStyle = '#FFFFFF';
        ctx.stroke();

        ctx.fillStyle = '#FFFFFF';
        ctx.font = 'bold 31px Arial, sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText('STOP', cx, cy + 2);
      } else if (kind === 1) {
        // 1 = Cấm đỗ xanh viền đỏ gạch chéo
        ctx.beginPath();
        ctx.arc(cx, cy, 56, 0, Math.PI * 2);
        ctx.fillStyle = '#FFFFFF';
        ctx.fill();

        ctx.beginPath();
        ctx.arc(cx, cy, 53, 0, Math.PI * 2);
        ctx.fillStyle = '#0F4EA8';
        ctx.fill();

        ctx.beginPath();
        ctx.arc(cx, cy, 46, 0, Math.PI * 2);
        ctx.lineWidth = 14;
        ctx.strokeStyle = '#D9211B';
        ctx.stroke();

        ctx.save();
        ctx.beginPath();
        ctx.arc(cx, cy, 48, 0, Math.PI * 2);
        ctx.clip();
        ctx.beginPath();
        ctx.moveTo(22, 22);
        ctx.lineTo(106, 106);
        ctx.lineWidth = 12;
        ctx.strokeStyle = '#D9211B';
        ctx.stroke();
        ctx.restore();
      } else if (kind === 2) {
        // 2 = Nhường đường tam giác vàng viền đỏ
        const p1x = 64, p1y = 14;
        const p2x = 116, p2y = 108;
        const p3x = 12, p3y = 108;
        ctx.beginPath();
        ctx.moveTo(p1x, p1y);
        ctx.lineTo(p2x, p2y);
        ctx.lineTo(p3x, p3y);
        ctx.closePath();
        ctx.lineJoin = 'round';
        ctx.lineWidth = 16;
        ctx.strokeStyle = '#D9211B';
        ctx.stroke();
        ctx.fillStyle = '#F7C600';
        ctx.fill();
      } else {
        // 3 = Tốc độ tối đa 40 tròn trắng viền đỏ số 40
        ctx.beginPath();
        ctx.arc(cx, cy, 56, 0, Math.PI * 2);
        ctx.fillStyle = '#FFFFFF';
        ctx.fill();

        ctx.beginPath();
        ctx.arc(cx, cy, 48, 0, Math.PI * 2);
        ctx.lineWidth = 13;
        ctx.strokeStyle = '#D9211B';
        ctx.stroke();

        ctx.fillStyle = '#141414';
        ctx.font = 'bold 48px Arial, sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText('40', cx, cy + 3);
      }

      const tex = new THREE.CanvasTexture(canvas);
      tex.encoding = THREE.sRGBEncoding;
      tex.anisotropy = 4;
      tex.needsUpdate = true;
      return tex;
    }

    _buildTrafficSignInstances(rawSigns) {
      const signs = this._filterValidCoords(rawSigns);
      const n = signs.length;
      if (n === 0) return;

      // Trụ thép mảnh
      const postGeo = new THREE.CylinderGeometry(0.036, 0.042, 2.66, 8);
      postGeo.translate(0, 1.28, 0);
      const postMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#9AA3AC').convertSRGBToLinear(),
        roughness: 0.44,
        metalness: 0.74,
      });

      const mPost = new THREE.InstancedMesh(postGeo, postMat, n);
      mPost.name = 'props_signs_post';
      mPost.castShadow = true;
      mPost.frustumCulled = false;

      const byKind = [[], [], [], []];
      for (let i = 0; i < n; i++) {
        const it = signs[i];
        mPost.setMatrixAt(i, this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1));
        const kRaw = it.length >= 5 && Number.isFinite(it[4]) ? Math.round(it[4]) : 0;
        const kIdx = ((kRaw % 4) + 4) % 4;
        byKind[kIdx].push(it);
      }
      mPost.instanceMatrix.needsUpdate = true;
      this.propsGroup.add(mPost);

      // Hai mặt Plane quay lưng nhau (UV giữ chuẩn 2 phía để chữ STOP/40 không lật ngược)
      const fPlane = new THREE.PlaneGeometry(0.70, 0.70);
      fPlane.translate(0, 2.34, 0.044);
      const bPlane = new THREE.PlaneGeometry(0.70, 0.70);
      bPlane.rotateY(Math.PI);
      bPlane.translate(0, 2.34, -0.044);
      const plateGeo = mergePartGeometries([fPlane, bPlane], true);

      for (let k = 0; k < 4; k++) {
        const list = byKind[k];
        if (list.length === 0) continue;
        const tex = this._makeTrafficSignTexture(k);
        const plateMat = new THREE.MeshStandardMaterial({
          map: tex,
          alphaTest: 0.5,
          roughness: 0.45,
          metalness: 0.08,
        });
        const mPlate = new THREE.InstancedMesh(plateGeo, plateMat, list.length);
        mPlate.name = `props_signs_plate_k${k}`;
        mPlate.frustumCulled = false;
        for (let i = 0; i < list.length; i++) {
          const it = list[i];
          mPlate.setMatrixAt(i, this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1));
        }
        mPlate.instanceMatrix.needsUpdate = true;
        this.propsGroup.add(mPlate);
      }
    }

    _buildGuardrailInstances(rawRails) {
      const rails = this._filterValidCoords(rawRails);
      const n = rails.length;
      if (n === 0) return;

      // Thanh hộ lan tôn lượn sóng mạ kẽm dài 4.0m (dọc trục +Z khớp yaw_seg)
      const beamGeo = mergePartGeometries([
        makeBox(0.07, 0.075, 4.02, 0.02, 0.74, 0),
        makeBox(0.05, 0.11, 4.02, -0.015, 0.64, 0),
        makeBox(0.07, 0.075, 4.02, 0.02, 0.54, 0),
      ]);
      // 2 trụ thép dọc đèo
      const postGeo = mergePartGeometries([
        makeBox(0.095, 0.88, 0.095, 0, 0.37, -1.0),
        makeBox(0.095, 0.88, 0.095, 0, 0.37, 1.0),
      ]);

      const beamMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#C7CED6').convertSRGBToLinear(),
        roughness: 0.34,
        metalness: 0.80,
      });
      const postMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#535C66').convertSRGBToLinear(),
        roughness: 0.52,
        metalness: 0.68,
      });

      const mBeam = new THREE.InstancedMesh(beamGeo, beamMat, n);
      const mPost = new THREE.InstancedMesh(postGeo, postMat, n);
      mBeam.name = 'props_guardrails_beam';
      mPost.name = 'props_guardrails_posts';
      mBeam.receiveShadow = true;
      mBeam.frustumCulled = false;
      mPost.frustumCulled = false;

      for (let i = 0; i < n; i++) {
        const it = rails[i];
        const mat = this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1);
        mBeam.setMatrixAt(i, mat);
        mPost.setMatrixAt(i, mat);
      }
      mBeam.instanceMatrix.needsUpdate = true;
      mPost.instanceMatrix.needsUpdate = true;
      this.propsGroup.add(mBeam, mPost);
    }

    _buildBollardInstances(rawBollards) {
      const bollards = this._filterValidCoords(rawBollards);
      const n = bollards.length;
      if (n === 0) return;

      // Trụ đứng 0.8m
      const bodyCyl = new THREE.CylinderGeometry(0.07, 0.075, 0.78, 10);
      bodyCyl.translate(0, 0.37, 0);
      const bodyCap = new THREE.SphereGeometry(0.07, 8, 6);
      bodyCap.scale(1, 0.65, 1);
      bodyCap.translate(0, 0.76, 0);
      const bodyGeo = mergePartGeometries([bodyCyl, bodyCap]);

      // 2 vòng vàng phản quang
      const r1 = new THREE.CylinderGeometry(0.074, 0.074, 0.065, 10);
      r1.translate(0, 0.54, 0);
      const r2 = new THREE.CylinderGeometry(0.074, 0.074, 0.065, 10);
      r2.translate(0, 0.67, 0);
      const reflGeo = mergePartGeometries([r1, r2]);

      const bodyMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#232830').convertSRGBToLinear(),
        roughness: 0.44,
        metalness: 0.68,
      });
      const reflMat = new THREE.MeshStandardMaterial({
        color: new THREE.Color('#FFD21F').convertSRGBToLinear(),
        emissive: new THREE.Color(0xffb800),
        emissiveIntensity: 0.35,
        roughness: 0.28,
        metalness: 0.15,
      });

      const mBody = new THREE.InstancedMesh(bodyGeo, bodyMat, n);
      const mRefl = new THREE.InstancedMesh(reflGeo, reflMat, n);
      mBody.name = 'props_bollards_body';
      mRefl.name = 'props_bollards_reflective';
      mBody.frustumCulled = false;
      mRefl.frustumCulled = false;

      for (let i = 0; i < n; i++) {
        const it = bollards[i];
        const mat = this._composeYawMatrix(it[0], it[1], it[2], it[3] || 0, 1);
        mBody.setMatrixAt(i, mat);
        mRefl.setMatrixAt(i, mat);
      }
      mBody.instanceMatrix.needsUpdate = true;
      mRefl.instanceMatrix.needsUpdate = true;
      this.propsGroup.add(mBody, mRefl);
    }

    _spawnVehiclesAndMeshes() {
      const busAgents = [];
      const carAgents = [];
      const bikeAgents = [];

      let seed = 18932027;
      const rand = () => {
        seed = (seed * 1664525 + 1013904223) >>> 0;
        return seed / 4294967296;
      };

      const busPalette = [
        new THREE.Color('#E85A1B'), // Phương Trang FUTA Cam
        new THREE.Color('#196B47'), // Xe buýt xanh Đà Lạt
        new THREE.Color('#D94E28'), // Xe khách du lịch cam đỏ
        new THREE.Color('#235B8C'), // Xe khách cao nguyên xanh dương
      ];
      const carPalette = [
        new THREE.Color('#EDE5CF'), // Citroen cổ kem
        new THREE.Color('#F2B705'), // Taxi vàng Lado / Mai Linh
        new THREE.Color('#7C2430'), // Bordeaux cổ điển
        new THREE.Color('#2C5886'), // Xanh dương
        new THREE.Color('#CFD6DD'), // Bạc ánh kim
        new THREE.Color('#2E4C3E'), // Xanh rêu
        new THREE.Color('#F4F6F8'), // Trắng sứ
      ];
      const bikePalette = [
        new THREE.Color('#D63E3E'),
        new THREE.Color('#2B4F78'),
        new THREE.Color('#E09F1F'),
        new THREE.Color('#26323D'),
        new THREE.Color('#E6ECEF'),
        new THREE.Color('#3F6E58'),
      ];

      const totalWeight = this.routes.reduce(
        (acc, r) => acc + r.totalLen * (r.tier === 1 ? 1.85 : 0.85),
        0
      );

      const targetTotal = 340;
      for (let ri = 0; ri < this.routes.length; ri++) {
        const r = this.routes[ri];
        const share = (r.totalLen * (r.tier === 1 ? 1.85 : 0.85)) / Math.max(1, totalWeight);
        let count = Math.round(share * targetTotal);
        if (r.tier === 1 && count < 3 && r.totalLen > 160) count = 3;
        for (let k = 0; k < count; k++) {
          const pRoll = rand();
          const dir = rand() > 0.5 ? 1 : -1;
          const s = rand() * r.totalLen;
          const baseLane = r.laneOff * (0.85 + rand() * 0.28);

          if (pRoll < 0.14 && r.tier === 1) {
            busAgents.push({
              routeIdx: ri,
              s,
              dir,
              speed: 7.5 + rand() * 3.5,
              laneOff: baseLane * 0.92,
              color: busPalette[Math.floor(rand() * busPalette.length)],
            });
          } else if (pRoll < 0.56) {
            carAgents.push({
              routeIdx: ri,
              s,
              dir,
              speed: (r.tier === 1 ? 9.5 : 7.2) + rand() * 4.5,
              laneOff: baseLane,
              color: carPalette[Math.floor(rand() * carPalette.length)],
            });
          } else {
            bikeAgents.push({
              routeIdx: ri,
              s,
              dir,
              speed: (r.tier === 1 ? 10.5 : 8.4) + rand() * 4.2,
              laneOff: baseLane + 0.55 + rand() * 0.35,
              color: bikePalette[Math.floor(rand() * bikePalette.length)],
            });
          }
        }
      }

      // 1. SCULPTED COACH / BUS (+Z = front)
      if (busAgents.length > 0) {
        const bodyG = mergePartGeometries([
          // Aerodynamic curved coach body profile
          extrudeProfileSide(
            [
              [-4.25, 0.52],
              [4.12, 0.52],
              [4.28, 0.95],
              [4.24, 1.85],
              [3.88, 2.68],
              [3.55, 2.86],
              [-3.95, 2.86],
              [-4.22, 2.66],
            ],
            2.32,
            0.09
          ),
          // Roof AC pod
          makeBox(1.42, 0.2, 2.8, 0, 2.98, -0.45),
        ]);
        const trimG = mergePartGeometries([
          // Panoramic tinted side & front windshield belt
          makeBox(2.38, 0.88, 7.35, 0, 2.02, 0.35),
          makeBox(2.1, 0.92, 0.16, 0, 1.98, 4.18, -0.22), // sloped front windshield
          makeBox(2.38, 0.18, 8.45, 0, 0.52, 0),          // dark chassis bumper skirt
          // 6 genuine round rubber tires protruding below fender skirt
          makeWheel(-1.02, 0.44, 2.58, 0.44, 0.28),
          makeWheel(1.02, 0.44, 2.58, 0.44, 0.28),
          makeWheel(-1.02, 0.44, -2.15, 0.44, 0.28),
          makeWheel(1.02, 0.44, -2.15, 0.44, 0.28),
          makeWheel(-1.02, 0.44, -3.15, 0.44, 0.28),
          makeWheel(1.02, 0.44, -3.15, 0.44, 0.28),
        ]);
        const headG = mergePartGeometries([
          makeBox(0.36, 0.2, 0.14, -0.78, 0.84, 4.32),
          makeBox(0.36, 0.2, 0.14, 0.78, 0.84, 4.32),
        ]);
        const tailG = mergePartGeometries([
          makeBox(0.34, 0.26, 0.14, -0.84, 0.96, -4.3),
          makeBox(0.34, 0.26, 0.14, 0.84, 0.96, -4.3),
        ]);
        this.busMeshes = this._makeCompoundInstanced(busAgents, bodyG, trimG, headG, tailG, 0.26, 0.22);
      }

      // 2. SCULPTED SEDAN & VINTAGE CAR
      if (carAgents.length > 0) {
        const bodyG = mergePartGeometries([
          extrudeProfileSide(
            [
              [-2.05, 0.36],
              [2.02, 0.36],
              [2.12, 0.68],
              [1.92, 0.86],
              [0.98, 0.92],
              [0.42, 1.44],
              [-0.86, 1.44],
              [-1.48, 0.96],
              [-2.02, 0.9],
            ],
            1.74,
            0.07
          ),
        ]);
        const trimG = mergePartGeometries([
          // Tinted cabin glass + front/rear windshields
          extrudeProfileSide(
            [
              [-1.38, 0.96],
              [0.86, 0.96],
              [0.36, 1.4],
              [-0.82, 1.4],
            ],
            1.6,
            0.03
          ),
          // Bumpers & grill
          makeBox(1.76, 0.16, 4.18, 0, 0.36, -0.01),
          // 4 round wheels
          makeWheel(-0.82, 0.31, 1.28, 0.31, 0.22),
          makeWheel(0.82, 0.31, 1.28, 0.31, 0.22),
          makeWheel(-0.82, 0.31, -1.26, 0.31, 0.22),
          makeWheel(0.82, 0.31, -1.26, 0.31, 0.22),
        ]);
        const headG = mergePartGeometries([
          makeBox(0.28, 0.15, 0.12, -0.58, 0.66, 2.12),
          makeBox(0.28, 0.15, 0.12, 0.58, 0.66, 2.12),
        ]);
        const tailG = mergePartGeometries([
          makeBox(0.3, 0.14, 0.12, -0.58, 0.72, -2.08),
          makeBox(0.3, 0.14, 0.12, 0.58, 0.72, -2.08),
        ]);
        this.carMeshes = this._makeCompoundInstanced(carAgents, bodyG, trimG, headG, tailG, 0.2, 0.38);
      }

      // 3. SCOOTER / MOTORBIKE + HELMETED RIDER
      if (bikeAgents.length > 0) {
        const torso = new THREE.CylinderGeometry(0.16, 0.2, 0.64, 7);
        torso.rotateX(0.24);
        torso.translate(0, 1.04, -0.05);
        const head = new THREE.SphereGeometry(0.15, 8, 6);
        head.translate(0, 1.5, 0.04);
        const shield = makeBox(0.38, 0.48, 0.14, 0, 0.68, 0.45, -0.25);
        const bodyG = mergePartGeometries([torso, head, shield]);

        const trimG = mergePartGeometries([
          makeWheel(0, 0.24, 0.54, 0.24, 0.12),
          makeWheel(0, 0.24, -0.52, 0.24, 0.12),
          makeBox(0.24, 0.22, 0.92, 0, 0.58, -0.1),  // saddle & frame
          makeBox(0.56, 0.06, 0.06, 0, 0.96, 0.38),  // handlebar
        ]);
        const headG = mergePartGeometries([makeBox(0.15, 0.14, 0.1, 0, 0.86, 0.66)]);
        const tailG = mergePartGeometries([makeBox(0.14, 0.1, 0.1, 0, 0.64, -0.68)]);
        this.bikeMeshes = this._makeCompoundInstanced(bikeAgents, bodyG, trimG, headG, tailG, 0.42, 0.12);
      }

      this.update(0.016);
    }

    _makeCompoundInstanced(agents, bodyGeo, trimGeo, headGeo, tailGeo, roughVal, metalVal) {
      const count = agents.length;
      const bodyMat = new THREE.MeshStandardMaterial({
        color: 0xffffff,
        roughness: roughVal,
        metalness: metalVal,
      });
      const trimMat = new THREE.MeshStandardMaterial({
        color: 0x1a2028,
        roughness: 0.18,
        metalness: 0.62,
        envMapIntensity: 1.25,
      });
      const headMat = new THREE.MeshBasicMaterial({ color: 0xfff3c4 });
      const tailMat = new THREE.MeshBasicMaterial({ color: 0xff2b1f });
      this.vehicleHeadMats.push(headMat);
      this.vehicleTailMats.push(tailMat);

      const mBody = new THREE.InstancedMesh(bodyGeo, bodyMat, count);
      const mTrim = new THREE.InstancedMesh(trimGeo, trimMat, count);
      const mHead = new THREE.InstancedMesh(headGeo, headMat, count);
      const mTail = new THREE.InstancedMesh(tailGeo, tailMat, count);

      mBody.castShadow = true;
      mBody.receiveShadow = true;
      mBody.frustumCulled = false;
      mTrim.frustumCulled = false;
      mHead.frustumCulled = false;
      mTail.frustumCulled = false;

      for (let i = 0; i < count; i++) {
        mBody.setColorAt(i, agents[i].color);
      }
      if (mBody.instanceColor) mBody.instanceColor.needsUpdate = true;

      this.group.add(mBody, mTrim, mHead, mTail);
      return { agents, mBody, mTrim, mHead, mTail };
    }

    _sampleRoutePose(route, sTarget, dir, laneOff) {
      const s = Math.max(0.01, Math.min(route.totalLen - 0.01, sTarget));
      const cum = route.cum;
      const pts = route.pts;

      let lo = 0;
      let hi = cum.length - 2;
      while (lo < hi) {
        const mid = (lo + hi + 1) >> 1;
        if (cum[mid] <= s) lo = mid;
        else hi = mid - 1;
      }

      const span = Math.max(1e-4, cum[lo + 1] - cum[lo]);
      const t = (s - cum[lo]) / span;
      this._pos.lerpVectors(pts[lo], pts[lo + 1], t);

      this._fwd.subVectors(pts[lo + 1], pts[lo]);
      if (dir < 0) this._fwd.negate();
      if (this._fwd.lengthSq() < 1e-6) this._fwd.set(0, 0, 1);
      else this._fwd.normalize();

      this._right.crossVectors(this._fwd, this._worldUp);
      if (this._right.lengthSq() < 1e-6) this._right.set(1, 0, 0);
      else this._right.normalize();

      this._up.crossVectors(this._right, this._fwd).normalize();
      this._pos.addScaledVector(this._right, laneOff);

      const e = this._tmpMat.elements;
      e[0] = -this._right.x; e[4] = this._up.x; e[8]  = this._fwd.x; e[12] = this._pos.x;
      e[1] = -this._right.y; e[5] = this._up.y; e[9]  = this._fwd.y; e[13] = this._pos.y;
      e[2] = -this._right.z; e[6] = this._up.z; e[10] = this._fwd.z; e[14] = this._pos.z;
      e[3] = 0;              e[7] = 0;          e[11] = 0;           e[15] = 1;
    }

    _updateGroup(grp, dt) {
      if (!grp) return;
      const { agents, mBody, mTrim, mHead, mTail } = grp;
      for (let i = 0; i < agents.length; i++) {
        const ag = agents[i];
        const r = this.routes[ag.routeIdx];
        ag.s += ag.dir * ag.speed * dt;
        if (ag.s >= r.totalLen) {
          if (r.loop) ag.s %= r.totalLen;
          else { ag.s = r.totalLen - 0.1; ag.dir = -1; }
        } else if (ag.s <= 0) {
          if (r.loop) ag.s = ((ag.s % r.totalLen) + r.totalLen) % r.totalLen;
          else { ag.s = 0.1; ag.dir = 1; }
        }
        this._sampleRoutePose(r, ag.s, ag.dir, ag.laneOff);
        mBody.setMatrixAt(i, this._tmpMat);
        mTrim.setMatrixAt(i, this._tmpMat);
        mHead.setMatrixAt(i, this._tmpMat);
        mTail.setMatrixAt(i, this._tmpMat);
      }
      mBody.instanceMatrix.needsUpdate = true;
      mTrim.instanceMatrix.needsUpdate = true;
      mHead.instanceMatrix.needsUpdate = true;
      mTail.instanceMatrix.needsUpdate = true;
    }

    update(dt, isInteracting = false) {
      if (!this.enabled) return;
      const step = Math.min(Math.max(dt || 0.016, 0.0), 0.12);
      if (this._signalMeshes) {
        this._signalTimer = (this._signalTimer + step) % 16.0;
        this._applySignalPhase();
      }
      if (!this.loaded) return;
      if (isInteracting) {
        this._accumInteractDt = (this._accumInteractDt || 0) + step;
        if (this._accumInteractDt < 0.048) return;
        const s = this._accumInteractDt;
        this._accumInteractDt = 0;
        this._updateGroup(this.busMeshes, s);
        this._updateGroup(this.carMeshes, s);
        this._updateGroup(this.bikeMeshes, s);
        return;
      }
      const flush = step + (this._accumInteractDt || 0);
      this._accumInteractDt = 0;
      this._updateGroup(this.busMeshes, Math.min(flush, 0.16));
      this._updateGroup(this.carMeshes, Math.min(flush, 0.16));
      this._updateGroup(this.bikeMeshes, Math.min(flush, 0.16));
    }
  }

  global.DalatTrafficStreamer = DalatTrafficStreamer;
})(window);
