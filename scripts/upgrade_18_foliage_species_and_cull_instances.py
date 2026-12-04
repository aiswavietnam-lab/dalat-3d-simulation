#!/usr/bin/env python3
"""
upgrade_18_foliage_species_and_cull_instances.py — Nâng cấp & Tối ưu 18 Loài Cây Đặc Hữu Đà Lạt (W4_T1)
1. Tối ưu 14 mô hình `assets/foliage_pbr_ultra/*.glb` bằng Blender 5.3 (giảm 4x-6x tam giác thân gỗ
   từ 930-3986 tris xuống 60-240 tris) + tinh giản card lá cho thông cao & liễu rủ + pháp tuyến cầu
   mềm mại cho tán lá + nén texture RGB JPEG Q85 giữ nguyên lá RGBA PNG sắc nét.
2. Nâng cấp 4 mô hình từ `vegetation/` & `vegetation_expanded/` (`tea_bush_row_lod`, `cypress_heritage`,
   `hydrangea_bush`, `tree_fern`) vào `assets/foliage_pbr_ultra/` để đủ 18 loài PBR Ultra.
3. Quét sạch 220 tệp `assets/vegetation/instances_*.json`: tái khóa cao độ Copernicus DEM và cắt bỏ
   100% cây rơi xuống mặt hồ, lòng đường OSM, nhà dân PBR, nhà kính nông nghiệp & khuôn viên di tích.
"""
from __future__ import annotations

import json
import math
import pathlib
import re
import shutil
import struct
import subprocess
import sys
from collections import defaultdict
from typing import Any

import numpy as np

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from glb_toolkit import (
    CACHE_DIR,
    REPO_ROOT,
    Z0_MSL,
    backup_to_drive,
    optimize_glb_textures_and_pack,
    pad4,
    read_glb_raw,
    sync_lock,
    validate_glb_file,
    write_glb_raw,
)
from rebuild_real_dalat_core import CopernicusGlo30Mosaic
from sync_from_drive import _build_terrain_sampler, _find_terrain_glb_for_tile, _load_lake_tris_xz

BLENDER_EXE = pathlib.Path(r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")
ASSETS = REPO_ROOT / "assets"
FOLIAGE_DIR = ASSETS / "foliage_pbr_ultra"
VEG_DIR = ASSETS / "vegetation"
TMP_FOLIAGE_DIR = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\foliage_tmp")
TILE_RE = re.compile(r"(T_[EW]\d{2}_[NS]\d{2})")

TARGET_BARK_TRIS = {
    "pine_dalat_tall.glb": 240,
    "pine_dalat_tall_lod1.glb": 68,
    "pine_dalat_medium.glb": 190,
    "pine_dalat_medium_lod1.glb": 56,
    "pine_dalat_windswept.glb": 210,
    "pine_dalat_young.glb": 110,
    "mai_anh_dao.glb": 160,
    "da_quy_bush.glb": 110,
    "phuong_tim_dalat.glb": 170,
    "cam_tu_cau_bush.glb": 110,
    "cypress_villa_park_dalat.glb": 140,
    "jacaranda_purple.glb": 160,
    "weeping_willow.glb": 170,
    "forest_fern_clump.glb": 90,
}


def postprocess_foliage_glb(glb_path: pathlib.Path, keep_leaf_ratio: float = 1.0) -> None:
    """Làm mượt pháp tuyến cầu cho tán lá AlphaMask & giảm mật độ quad lá dư thừa nếu cần."""
    raw = bytearray(glb_path.read_bytes())
    jlen = struct.unpack_from("<I", raw, 12)[0]
    g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    bo = 28 + jlen
    accs = g.get("accessors", [])
    bvs = g.get("bufferViews", [])
    mats = g.get("materials", [])

    for m in g.get("meshes", []):
        for pr in m.get("primitives", []):
            mi = pr.get("material", 0)
            mname = (mats[mi].get("name") or "").lower() if mi < len(mats) else ""
            is_canopy = mats[mi].get("alphaMode") == "MASK" or any(
                k in mname for k in ("needle", "blossom", "foliage", "alphamask", "leaf", "petal")
            )
            if not is_canopy:
                continue
            # Đảm bảo Blender export vẫn giữ alphaMode=MASK và alphaCutoff=0.45
            mats[mi]["alphaMode"] = "MASK"
            mats[mi]["alphaCutoff"] = 0.45
            mats[mi]["doubleSided"] = True

            attrs = pr.get("attributes", {})
            pi = attrs.get("POSITION")
            ni = attrs.get("NORMAL")
            if pi is None:
                continue
            pa = accs[pi]
            pbv = bvs[pa["bufferView"]]
            poff = bo + pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            pos = np.frombuffer(raw, dtype="<f4", count=pa["count"] * 3, offset=poff).reshape(-1, 3).copy()

            # Tâm tán lá để đẩy pháp tuyến cầu mềm mại (cho ánh sáng xuyên tán tự nhiên)
            cx = float(pos[:, 0].mean())
            cz = float(pos[:, 2].mean())
            cy = float(pos[:, 1].min() + 0.45 * (pos[:, 1].max() - pos[:, 1].min()))
            if ni is not None:
                na = accs[ni]
                nbv = bvs[na["bufferView"]]
                noff = bo + nbv.get("byteOffset", 0) + na.get("byteOffset", 0)
                nrm = np.frombuffer(raw, dtype="<f4", count=na["count"] * 3, offset=noff).reshape(-1, 3).copy()
                vec = pos - np.array([cx, cy, cz], dtype=np.float32)
                vec[:, 1] += 1.2
                ln = np.linalg.norm(vec, axis=1, keepdims=True) + 1e-6
                sph = vec / ln
                blended = nrm * 0.40 + sph * 0.60
                bln = np.linalg.norm(blended, axis=1, keepdims=True) + 1e-6
                nrm[:] = (blended / bln).astype(np.float32)
                raw[noff : noff + nrm.size * 4] = nrm.tobytes()

            if keep_leaf_ratio < 0.98 and "indices" in pr:
                ia = accs[pr["indices"]]
                ibv = bvs[ia["bufferView"]]
                ioff = bo + ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
                dt = "<u4" if ia["componentType"] == 5125 else "<u2"
                tris = np.frombuffer(raw, dtype=dt, count=ia["count"], offset=ioff).reshape(-1, 3).copy()

                # Gom các nhóm tam giác liên thông (từng card lá) để không cắt rách giữa quad
                parent = list(range(len(pos)))

                def find(a: int) -> int:
                    while parent[a] != a:
                        parent[a] = parent[parent[a]]
                        a = parent[a]
                    return a

                def union(a: int, b: int) -> None:
                    ra, rb = find(a), find(b)
                    if ra != rb:
                        parent[rb] = ra

                for a, b, c in tris:
                    union(int(a), int(b))
                    union(int(b), int(c))
                tri_roots = np.array([find(int(t[0])) for t in tris])
                uniq_roots = np.unique(tri_roots)
                # Sắp theo chiều cao Y rồi giữ đều bước theo keep_leaf_ratio
                root_y = {r: float(pos[r, 1]) for r in uniq_roots}
                sorted_roots = sorted(uniq_roots, key=lambda r: (round(root_y[r], 1), r))
                step = max(2, int(round(1.0 / (1.0 - keep_leaf_ratio))))
                kept_roots = {r for idx_r, r in enumerate(sorted_roots) if idx_r % step != 0}

                # Phóng nhẹ các card được giữ 1.16x quanh tâm card để bù mật độ tán
                root_verts = defaultdict(list)
                for vi in range(len(pos)):
                    r = find(vi)
                    if r in kept_roots:
                        root_verts[r].append(vi)
                for r, vis in root_verts.items():
                    pts = pos[vis]
                    c_q = pts.mean(axis=0)
                    pos[vis] = c_q + (pts - c_q) * 1.16
                raw[poff : poff + pos.size * 4] = pos.tobytes()
                pa["min"] = [float(v) for v in pos.min(axis=0)]
                pa["max"] = [float(v) for v in pos.max(axis=0)]

                keep_mask = np.isin(tri_roots, list(kept_roots))
                kept_tris = tris[keep_mask]
                if len(kept_tris) > 0:
                    raw[ioff : ioff + kept_tris.size * (4 if dt == "<u4" else 2)] = kept_tris.tobytes()
                    ia["count"] = int(len(kept_tris) * 3)

    bin_part = bytes(raw[bo:])
    new_j = pad4(json.dumps(g, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(new_j) + 8 + len(bin_part)
    out = (
        struct.pack("<4sII", b"glTF", 2, total_len)
        + struct.pack("<II", len(new_j), 0x4E4F534A)
        + new_j
        + struct.pack("<II", len(bin_part), 0x004E4942)
        + bin_part
    )
    glb_path.write_bytes(out)


def upgrade_4_legacy_foliage() -> list[pathlib.Path]:
    """Đưa 4 loài cây còn ở thư mục cũ lên foliage_pbr_ultra với vật liệu PBR sạch chuẩn gió."""
    sources = [
        (ASSETS / "vegetation/tea_bush_row_lod.glb", FOLIAGE_DIR / "tea_bush_row_lod.glb", "Tea_Hedge_Foliage_PBR", 0.78),
        (ASSETS / "vegetation_expanded/cypress_heritage.glb", FOLIAGE_DIR / "cypress_heritage.glb", "Cypress_Foliage_PBR", 0.80),
        (ASSETS / "vegetation_expanded/hydrangea_bush.glb", FOLIAGE_DIR / "hydrangea_bush.glb", "Hydrangea_Foliage_PBR", 0.72),
        (ASSETS / "vegetation_expanded/tree_fern.glb", FOLIAGE_DIR / "tree_fern.glb", "TreeFern_Foliage_PBR", 0.76),
    ]
    out_paths: list[pathlib.Path] = []
    for src, dst, prefix, rough in sources:
        if not src.exists():
            continue
        g, b = read_glb_raw(src)
        for m in g.get("materials", []):
            mn = (m.get("name") or "").lower()
            if "bark" in mn or "trunk" in mn or "stem" in mn or "soil" in mn or "skirt" in mn:
                m["name"] = f"{prefix}_Bark_PBR"
            else:
                m["name"] = f"{prefix}_Foliage_PBR"
                pbr = m.setdefault("pbrMetallicRoughness", {})
                pbr["roughnessFactor"] = rough
                pbr["metallicFactor"] = 0.02
        write_glb_raw(dst, g, b)
        validate_glb_file(dst)
        out_paths.append(dst)
        print(f"[UPGRADE LEGACY FOLIAGE] {src.name} -> {dst.relative_to(REPO_ROOT)}", flush=True)
    return out_paths


def build_tile_exclusion_grid(tid: str, lake_data, obbs: list[dict], x0: float, z0: float, grid_n: int = 500) -> np.ndarray:
    """Mặt nạ 4m/px lọc cây khỏi mặt hồ, đường nhựa OSM, nhà dân, nhà kính & khuôn viên landmark."""
    blocked = np.zeros((grid_n, grid_n), dtype=bool)
    span_m = 2000.0
    cell_m = span_m / grid_n

    # 1. Mặt hồ
    if lake_data is not None:
        tris_arr, _ = lake_data
        for t in tris_arr:
            minx, maxx = float(t[:, 0].min()), float(t[:, 0].max())
            minz, maxz = float(t[:, 1].min()), float(t[:, 1].max())
            if maxx < x0 or minx > x0 + span_m or maxz < z0 or minz > z0 + span_m:
                continue
            ix0 = max(0, int((minx - x0) / cell_m) - 1)
            ix1 = min(grid_n - 1, int((maxx - x0) / cell_m) + 1)
            iz0 = max(0, int((minz - z0) / cell_m) - 1)
            iz1 = min(grid_n - 1, int((maxz - z0) / cell_m) + 1)
            blocked[iz0 : iz1 + 1, ix0 : ix1 + 1] = True

    # 2. Đường nhựa OSM, nhà PBR, nhà kính
    glbs: list[pathlib.Path] = []
    rp = ASSETS / f"osm_true_roads_hydro/osm_real_roads_{tid}.glb"
    if rp.exists():
        glbs.append(rp)
    for q in ("Q1", "Q2", "Q3", "Q4"):
        bp = ASSETS / f"osm_true_buildings/osm_buildings_{tid}_{q}.glb"
        if bp.exists():
            glbs.append(bp)
    bp_s = ASSETS / f"osm_true_buildings/osm_buildings_{tid}.glb"
    if bp_s.exists():
        glbs.append(bp_s)
    for ap in ASSETS.glob(f"agri_landscapes/*{tid}*.glb"):
        glbs.append(ap)

    for gp in glbs:
        g, b = read_glb_raw(gp)
        accs, bvs = g.get("accessors", []), g.get("bufferViews", [])
        is_road = "road" in gp.name
        is_agri = "agri_" in gp.name
        for m in g.get("meshes", []):
            mn = (m.get("name") or "").lower()
            if is_agri and "soil" in mn:
                continue
            for pr in m.get("primitives", []):
                pi = pr.get("attributes", {}).get("POSITION")
                if pi is None:
                    continue
                pa = accs[pi]
                pbv = bvs[pa["bufferView"]]
                arr = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)).reshape(-1, 3)
                pts = arr[:: (1 if is_road else 2)]
                ix = np.floor((pts[:, 0] - x0) / cell_m).astype(np.int32)
                iz = np.floor((pts[:, 2] - z0) / cell_m).astype(np.int32)
                ok = (ix >= 0) & (ix < grid_n) & (iz >= 0) & (iz < grid_n)
                blocked[iz[ok], ix[ok]] = True

    # 3. OBB của landmarks & biệt thự Pháp nằm trong ô này
    cx_t, cz_t = x0 + 1000.0, z0 + 1000.0
    for ob in obbs:
        gp = ob.get("gltf_position")
        qa = ob.get("qa", {})
        bmin, bmax = qa.get("bbox_min_m"), qa.get("bbox_max_m")
        if not (gp and bmin and bmax):
            continue
        gx, _, gz = float(gp[0]), float(gp[1]), float(gp[2])
        if abs(gx - cx_t) > 1200.0 or abs(gz - cz_t) > 1200.0:
            continue
        rot_y = float(ob.get("rotation_y_rad", 0.0) or 0.0)
        cr, sr = math.cos(rot_y), math.sin(rot_y)
        r_max = max(abs(bmin[0]), abs(bmax[0]), abs(bmin[2]), abs(bmax[2])) + 4.0
        ix0 = max(0, int((gx - r_max - x0) / cell_m))
        ix1 = min(grid_n - 1, int((gx + r_max - x0) / cell_m))
        iz0 = max(0, int((gz - r_max - z0) / cell_m))
        iz1 = min(grid_n - 1, int((gz + r_max - z0) / cell_m))
        if ix1 < ix0 or iz1 < iz0:
            continue
        xs = x0 + (np.arange(ix0, ix1 + 1) + 0.5) * cell_m
        zs = z0 + (np.arange(iz0, iz1 + 1) + 0.5) * cell_m
        gx_m, gz_m = np.meshgrid(xs - gx, zs - gz)
        lx = gx_m * cr - gz_m * sr
        lz = gx_m * sr + gz_m * cr
        hit = (lx >= bmin[0] + 1.0) & (lx <= bmax[0] - 1.0) & (lz >= bmin[2] + 1.0) & (lz <= bmax[2] - 1.0)
        blocked[iz0 : iz1 + 1, ix0 : ix1 + 1] |= hit

    return blocked


def clean_220_vegetation_instances() -> tuple[int, int, list[pathlib.Path]]:
    cop = CopernicusGlo30Mosaic(CACHE_DIR / "copernicus")
    lake_data = _load_lake_tris_xz()

    # Tải danh sách OBB landmarks & villas
    obbs: list[dict] = []
    u_doc = json.loads((ASSETS / "hero_landmarks_ultra/hero_landmarks_manifest.json").read_text(encoding="utf-8"))
    obbs.extend(u_doc.get("landmarks_ultra", []))
    fv_doc = json.loads((ASSETS / "french_villas/french_villas_manifest.json").read_text(encoding="utf-8"))
    for v in fv_doc.get("villas", []):
        vp = ASSETS / "french_villas" / f"{v['id']}.glb"
        if vp.exists() and isinstance(v.get("gltf_position"), list):
            st = validate_glb_file(vp)
            obbs.append({
                "id": v["id"],
                "gltf_position": v["gltf_position"],
                "rotation_y_rad": float(v.get("rotation_y_rad", 0.0) or 0.0),
                "qa": {"bbox_min_m": st["bbox_min_m"], "bbox_max_m": st["bbox_max_m"]},
            })

    updated: list[pathlib.Path] = []
    total_before = 0
    total_after = 0

    all_json = sorted(VEG_DIR.glob("instances_T_*.json"))
    for jp in all_json:
        m = TILE_RE.search(jp.name)
        if not m:
            continue
        tid = m.group(1)
        doc = json.loads(jp.read_text(encoding="utf-8"))
        arr = doc.get("instances") if isinstance(doc, dict) else doc
        if not isinstance(arr, list) or len(arr) == 0:
            continue

        total_before += len(arr)
        ter_glb = _find_terrain_glb_for_tile(tid)
        sampler = _build_terrain_sampler(ter_glb) if ter_glb else None

        m_t = re.match(r"T_([EW])(\d{2})_([NS])(\d{2})", tid)
        ix_t = int(m_t.group(2)) * (-1 if m_t.group(1) == "W" else 1)
        iy_t = int(m_t.group(4)) * (-1 if m_t.group(3) == "S" else 1)
        x0 = ix_t * 2000.0 - 1000.0
        z0 = -iy_t * 2000.0 - 1000.0
        grid_n = 500
        cell_m = 2000.0 / grid_n

        blocked = build_tile_exclusion_grid(tid, lake_data, obbs, x0, z0, grid_n=grid_n)

        xs = np.array([float(it[0] if isinstance(it, list) else it.get("x", it.get("x_m", 0.0))) for it in arr], dtype=np.float64)
        yns = np.array([float(it[1] if isinstance(it, list) else it.get("y", it.get("y_m", 0.0))) for it in arr], dtype=np.float64)
        zs = -yns

        ix_q = np.floor((xs - x0) / cell_m).astype(np.int32)
        iz_q = np.floor((zs - z0) / cell_m).astype(np.int32)
        in_b = (ix_q >= 0) & (ix_q < grid_n) & (iz_q >= 0) & (iz_q < grid_n)
        is_ok = np.ones(len(arr), dtype=bool)
        is_ok[in_b] = ~blocked[iz_q[in_b], ix_q[in_b]]

        # Tính lại cao độ chuẩn Copernicus DEM / terrain_real cho toàn bộ cây giữ lại
        if sampler is not None:
            new_z = sampler(xs, zs)
        else:
            new_z = cop.sample_msl_np(xs, yns) - Z0_MSL

        new_arr = []
        changed = False
        for idx_i, it in enumerate(arr):
            if not is_ok[idx_i]:
                changed = True
                continue
            nz = round(float(new_z[idx_i]), 2)
            if isinstance(it, list):
                if abs(float(it[2]) - nz) > 0.25:
                    changed = True
                it[2] = nz
            else:
                if it.get("z_local") is None or abs(float(it["z_local"]) - nz) > 0.25:
                    changed = True
                it["z_local"] = nz
            new_arr.append(it)

        total_after += len(new_arr)
        if changed:
            if isinstance(doc, dict):
                doc["instances"] = new_arr
                doc["total_instances"] = len(new_arr)
                doc["elevation_source"] = "ESA Copernicus GLO-30 DEM (W4 Cleaned)"
                jp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            else:
                jp.write_text(json.dumps(new_arr, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            updated.append(jp)

    return total_before, total_after, updated


def main() -> int:
    TMP_FOLIAGE_DIR.mkdir(parents=True, exist_ok=True)
    jobs = []
    for fn, target_tris in TARGET_BARK_TRIS.items():
        src = FOLIAGE_DIR / fn
        if src.exists():
            jobs.append({"src": str(src), "dst": str(TMP_FOLIAGE_DIR / fn), "target_bark_tris": target_tris})

    print(f"[W4_T1] Chạy Blender 5.3 decimate thân gỗ cho {len(jobs)} model cây...", flush=True)
    cfg_p = TMP_FOLIAGE_DIR / "jobs.json"
    cfg_p.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
    subprocess.check_call(
        [str(BLENDER_EXE), "-b", "--python", str(SCRIPTS_DIR / "_blender_decimate_foliage.py"), "--", str(cfg_p)],
        stdout=subprocess.DEVNULL,
    )

    updated_files: list[pathlib.Path] = []
    for j in jobs:
        tmp_glb = pathlib.Path(j["dst"])
        dst_glb = pathlib.Path(j["src"])
        keep_r = 0.60 if dst_glb.name in ("pine_dalat_tall.glb", "weeping_willow.glb") else 1.0
        postprocess_foliage_glb(tmp_glb, keep_leaf_ratio=keep_r)
        st = optimize_glb_textures_and_pack(tmp_glb, dst_glb, max_dim=256, jpeg_quality=85)
        updated_files.append(dst_glb)
        print(f"[FOLIAGE OPT] {dst_glb.name}: {st['size_bytes']//1024}KB | {st['triangles']} tris", flush=True)

    shutil.rmtree(TMP_FOLIAGE_DIR, ignore_errors=True)
    updated_files.extend(upgrade_4_legacy_foliage())

    print("[W4_T1] Quét & lọc sạch 220 tệp vegetation/instances_*.json...", flush=True)
    b_cnt, a_cnt, cleaned_jsons = clean_220_vegetation_instances()
    updated_files.extend(cleaned_jsons)
    print(f"[VEG CLEAN SUMMARY] {b_cnt} -> {a_cnt} cây ({b_cnt - a_cnt} cây lấn hồ/đường/nhà kính bị lọc), sửa {len(cleaned_jsons)} tệp JSON.", flush=True)

    with sync_lock():
        copied = backup_to_drive(updated_files)
        print(f"[BACKUP] Đã sao lưu {copied} tệp lên Google Drive.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
