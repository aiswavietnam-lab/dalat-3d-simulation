#!/usr/bin/env python3
"""
clean_buildings_vs_satellite_v26.py
Bước 4 — Dọn triệt để sai lệch vị trí theo ảnh vệ tinh trên:
  1. 57 ô (`228` mảnh) nhà dân OSM (`assets/osm_true_buildings/`) — xóa cụm xuyên tim đường, ngập nước,
     đè Hero/Biệt thự Pháp, và nhà infill giả mọc trên thảm cỏ Sân Golf Đồi Cù.
  2. 133 ô nhà vùng ven (`assets/building_tiles/`) — dùng texture vệ tinh JPEG nhúng trong `terrain_real_<tile>.glb`
     + mặt nạ nước/đường/địa hình để khử nhà giả mọc giữa rừng thông nguyên sinh, hồ thủy lợi, vách núi dốc.
  3. 220 tệp cây xanh (`assets/vegetation/instances_T_*.json`) — dọn cây mọc trên đường nhựa, mặt hồ & đâm vào Hero/Villa.
  4. Kiểm định & căn chỉnh 30 `curated_lakeside_pass_props.json`.
"""
from __future__ import annotations

import io
import json
import math
import pathlib
import re
import struct
import sys
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
from shapely.geometry import Point, Polygon

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit
from audit_landmarks_local_plan import fetch_google_local
from audit_urban_plan_vs_satellite import read_glb_tris_xz
from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler

REPO_ROOT = SCRIPTS_DIR.parent
ASSETS = REPO_ROOT / "assets"
HERO_MANIFEST = ASSETS / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
TC_MANIFEST = ASSETS / "tourism_complexes" / "tourism_complexes_manifest.json"
VILLA_MANIFEST = ASSETS / "french_villas" / "french_villas_manifest.json"
PROPS_JSON = REPO_ROOT / "data" / "world_ui_specs" / "curated_lakeside_pass_props.json"
OSM_CACHE_DIR = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\osm_cache")
OSM_BLDG_CACHE = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\INPUT\dalat_real_cache\osm_buildings_v2.json")
OUT_QA_DIR = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\qa_v26_sat_audit")

TILE_SIZE = 2000.0
HALF_TILE = 1000.0
GRID_PX = 2000  # 1 px = 1.0 m trong từng ô 2000x2000m


def parse_tile_bounds(tile_id: str) -> tuple[float, float, float, float]:
    """Trả về (min_x, max_x, min_y_north, max_y_north) của tile_id dạng T_E00_N00."""
    m = re.match(r"T_([EW])(\d+)_([NS])(\d+)", tile_id)
    if not m:
        raise ValueError(f"tile_id không hợp lệ: {tile_id}")
    ew, ix_s, ns, iy_s = m.groups()
    ix = int(ix_s) if ew == "E" else -int(ix_s)
    iy = int(iy_s) if ns == "N" else -int(iy_s)
    cx, cy = ix * TILE_SIZE, iy * TILE_SIZE
    return cx - HALF_TILE, cx + HALF_TILE, cy - HALF_TILE, cy + HALF_TILE


def read_accessor_np(g: dict[str, Any], b: bytes, ai: int) -> np.ndarray:
    ac = g["accessors"][ai]
    bv = g["bufferViews"][ac["bufferView"]]
    off = bv.get("byteOffset", 0) + ac.get("byteOffset", 0)
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[ac["type"]]
    dt = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "<u1", 5122: "<i2"}[ac["componentType"]]
    arr = np.frombuffer(b, dtype=dt, count=ac["count"] * ncomp, offset=off)
    return arr.reshape(-1, ncomp) if ncomp > 1 else arr


def get_mesh_node_matrix(g: dict[str, Any], mesh_idx: int) -> np.ndarray:
    nodes = g.get("nodes", [])
    has_parent = {ch for n in nodes for ch in n.get("children", [])}
    roots = [i for i in range(len(nodes)) if i not in has_parent]

    def _m4(nd):
        m = np.eye(4, dtype=np.float64)
        if "matrix" in nd:
            m = np.array(nd["matrix"], dtype=np.float64).reshape(4, 4).T
        else:
            if "translation" in nd:
                m[:3, 3] = nd["translation"]
            if "rotation" in nd:
                qx, qy, qz, qw = nd["rotation"]
                m[:3, :3] = np.array([
                    [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
                    [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
                    [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
                ], dtype=np.float64)
            if "scale" in nd:
                m[:3, :3] *= np.array(nd["scale"], dtype=np.float64)[None, :]
        return m

    found: list[np.ndarray] = []

    def walk(ni: int, pm: np.ndarray):
        nd = nodes[ni]
        cm = pm @ _m4(nd)
        if nd.get("mesh") == mesh_idx:
            found.append(cm)
        for ch in nd.get("children", []):
            walk(ch, cm)

    for r in roots:
        walk(r, np.eye(4, dtype=np.float64))
    return found[0] if found else np.eye(4, dtype=np.float64)


def tiles_for_bbox(x0: float, x1: float, y0: float, y1: float) -> list[str]:
    ix0 = int(math.floor((x0 + HALF_TILE) / TILE_SIZE))
    ix1 = int(math.floor((x1 + HALF_TILE) / TILE_SIZE))
    iy0 = int(math.floor((y0 + HALF_TILE) / TILE_SIZE))
    iy1 = int(math.floor((y1 + HALF_TILE) / TILE_SIZE))
    out = []
    for ix in range(ix0, ix1 + 1):
        for iy in range(iy0, iy1 + 1):
            ew = "W" if ix < 0 else "E"
            ns = "S" if iy < 0 else "N"
            out.append(f"T_{ew}{abs(ix):02d}_{ns}{abs(iy):02d}")
    return out


def build_global_spatial_indexes() -> tuple[
    dict[str, list[np.ndarray]],
    dict[str, list[np.ndarray]],
    dict[str, list[np.ndarray]],
    dict[str, list[list[tuple[float, float]]]],
    dict[str, list[tuple[float, float, Polygon]]],
]:
    """Nạp toàn bộ lưới nước 3D, đường nhựa 3D, Hero/tc_02/Villas, nước OSM và tòa nhà OSM phân chia sẵn theo tile_id."""
    print("Đang lập chỉ mục không gian toàn cục (Nước 3D + Đường 3D + Hero + Biệt thự + OSM)...", flush=True)
    water_tris_by_tile: dict[str, list[np.ndarray]] = defaultdict(list)
    road_tris_by_tile: dict[str, list[np.ndarray]] = defaultdict(list)
    hero_villa_tris_by_tile: dict[str, list[np.ndarray]] = defaultdict(list)
    water_osm_by_tile: dict[str, list[list[tuple[float, float]]]] = defaultdict(list)
    osm_true_by_tile: dict[str, list[tuple[float, float, Polygon]]] = defaultdict(list)

    # 1. Toàn bộ 52 water_bodies/*.glb (giải quyết dứt điểm vụ thiếu Hồ Xuân Hương / Tuyền Lâm trên OSM way)
    for wp in sorted((ASSETS / "water_bodies").glob("*.glb")):
        tris = read_glb_tris_xz(wp)
        if len(tris) == 0:
            continue
        pts = tris.reshape(-1, 2)
        for tid in tiles_for_bbox(float(pts[:, 0].min()), float(pts[:, 0].max()), float(pts[:, 1].min()), float(pts[:, 1].max())):
            water_tris_by_tile[tid].append(tris)

    # 2. Toàn bộ osm_real_roads_*.glb
    for rp in sorted((ASSETS / "osm_true_roads_hydro").glob("osm_real_roads_*.glb")):
        tris = read_glb_tris_xz(rp)
        if len(tris) == 0:
            continue
        pts = tris.reshape(-1, 2)
        for tid in tiles_for_bbox(float(pts[:, 0].min()), float(pts[:, 0].max()), float(pts[:, 1].min()), float(pts[:, 1].max())):
            road_tris_by_tile[tid].append(tris)

    # 3. Nước từ osm_cache/*.json (phụ trợ thêm các nhánh suối/ao vùng lõi)
    if OSM_CACHE_DIR.exists():
        for jp in sorted(OSM_CACHE_DIR.glob("osm_sector_*.json")):
            try:
                d = json.loads(jp.read_text(encoding="utf-8"))
                for ring in d.get("water_polys", []):
                    if len(ring) >= 3:
                        xs = [p[0] for p in ring]
                        ys = [p[1] for p in ring]
                        for tid in tiles_for_bbox(min(xs), max(xs), min(ys), max(ys)):
                            water_osm_by_tile[tid].append(ring)
            except Exception:
                continue

    # 4. 52 Hero + tc_02 + 101 Biệt thự Pháp vừa chuẩn hóa ở Bước 2 & 3
    h_data = json.loads(HERO_MANIFEST.read_text(encoding="utf-8"))
    for h in h_data["landmarks_ultra"]:
        p = ASSETS / "hero_landmarks_ultra" / pathlib.Path(h["glb_path"]).name
        if p.exists():
            tris = read_glb_tris_xz(p, offset_xyz=tuple(h["gltf_position"]), rot_y_rad=float(h.get("rotation_y_rad", 0.0)))
            if len(tris) > 0:
                pts = tris.reshape(-1, 2)
                for tid in tiles_for_bbox(float(pts[:, 0].min()), float(pts[:, 0].max()), float(pts[:, 1].min()), float(pts[:, 1].max())):
                    hero_villa_tris_by_tile[tid].append(tris)

    tc_data = json.loads(TC_MANIFEST.read_text(encoding="utf-8"))
    for c in tc_data["complexes"]:
        if c["id"] == "tc_02_cap_treo_doi_robin_truc_lam":
            p = ASSETS / "tourism_complexes" / pathlib.Path(c["glb_path"]).name
            if p.exists():
                tris = read_glb_tris_xz(p, offset_xyz=tuple(c["gltf_position"]), rot_y_rad=float(c.get("rotation_y_rad", 0.0)))
                if len(tris) > 0:
                    pts = tris.reshape(-1, 2)
                    for tid in tiles_for_bbox(float(pts[:, 0].min()), float(pts[:, 0].max()), float(pts[:, 1].min()), float(pts[:, 1].max())):
                        hero_villa_tris_by_tile[tid].append(tris)

    v_data = json.loads(VILLA_MANIFEST.read_text(encoding="utf-8"))
    for v in v_data["villas"]:
        p = ASSETS / "french_villas" / pathlib.Path(v.get("glb_path") or v.get("glb_file")).name
        if p.exists():
            tris = read_glb_tris_xz(p, offset_xyz=tuple(v["gltf_position"]), rot_y_rad=float(v.get("rotation_y_rad", 0.0)))
            if len(tris) > 0:
                pts = tris.reshape(-1, 2)
                for tid in tiles_for_bbox(float(pts[:, 0].min()), float(pts[:, 0].max()), float(pts[:, 1].min()), float(pts[:, 1].max())):
                    hero_villa_tris_by_tile[tid].append(tris)

    # 5. Đa giác nhà thật OSM cache (dùng bảo vệ nhà thật ở vùng Sân Golf Đồi Cù / lõi)
    if OSM_BLDG_CACHE.exists():
        raw_osm = json.loads(OSM_BLDG_CACHE.read_text(encoding="utf-8"))
        items = raw_osm if isinstance(raw_osm, list) else raw_osm.get("buildings", raw_osm.get("elements", []))
        for b in items:
            pts = b.get("pts") or b.get("polygon") or []
            if len(pts) < 3:
                continue
            p = Polygon(pts)
            if not p.is_valid:
                p = p.buffer(0)
            if p.is_empty:
                continue
            c = p.centroid
            for tid in tiles_for_bbox(c.x - 10, c.x + 10, c.y - 10, c.y + 10):
                osm_true_by_tile[tid].append((float(c.x), float(c.y), p))

    print(f"  Chỉ mục hoàn tất: water_tiles={len(water_tris_by_tile)}, road_tiles={len(road_tris_by_tile)}, hv_tiles={len(hero_villa_tris_by_tile)}", flush=True)
    return water_tris_by_tile, road_tris_by_tile, hero_villa_tris_by_tile, water_osm_by_tile, osm_true_by_tile


def build_tile_masks(
    tile_id: str,
    water_tris_list: list[np.ndarray],
    road_tris_list: list[np.ndarray],
    hv_tris_list: list[np.ndarray],
    water_osm_list: list[list[tuple[float, float]]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, float, float, float]:
    """Dựng 3 mặt nạ 2000x2000 (1m/px) cho 1 ô tile_id."""
    min_x, max_x, min_y, max_y = parse_tile_bounds(tile_id)
    w_img = Image.new("L", (GRID_PX, GRID_PX), 0)
    r_img = Image.new("L", (GRID_PX, GRID_PX), 0)
    h_img = Image.new("L", (GRID_PX, GRID_PX), 0)

    def draw_tris(img: Image.Image, tris_list: list[np.ndarray]) -> None:
        d = ImageDraw.Draw(img)
        for tris in tris_list:
            # Lọc trước những tam giác nằm trong tile
            tx = tris[:, :, 0]
            ty = tris[:, :, 1]
            in_t = (tx.max(axis=1) >= min_x) & (tx.min(axis=1) <= max_x) & (ty.max(axis=1) >= min_y) & (ty.min(axis=1) <= max_y)
            sub = tris[in_t]
            pxs = sub[:, :, 0] - min_x
            pys = max_y - sub[:, :, 1]
            for i in range(len(sub)):
                d.polygon([(float(pxs[i, 0]), float(pys[i, 0])), (float(pxs[i, 1]), float(pys[i, 1])), (float(pxs[i, 2]), float(pys[i, 2]))], fill=255)

    draw_tris(w_img, water_tris_list)
    if water_osm_list:
        dw = ImageDraw.Draw(w_img)
        for ring in water_osm_list:
            p = [(float(x - min_x), float(max_y - y)) for x, y in ring]
            if len(p) >= 3:
                dw.polygon(p, fill=255)
    draw_tris(r_img, road_tris_list)
    draw_tris(h_img, hv_tris_list)

    return (
        np.asarray(w_img) > 0,
        np.asarray(r_img) > 0,
        np.asarray(h_img) > 0,
        min_x,
        max_x,
        min_y,
        max_y,
    )


def load_terrain_sat_and_slope(tile_id: str) -> tuple[np.ndarray | None, np.ndarray | None]:
    """
    Trích ảnh vệ tinh RGB (rescaled về 2000x2000 khớp 1m/px nếu có) và lưới độ dốc (độ)
    trực tiếp từ `assets/satellite_dem_tiles/terrain_real_<tile>.glb`.
    """
    tp = ASSETS / "satellite_dem_tiles" / f"terrain_real_{tile_id}.glb"
    if not tp.exists():
        return None, None
    try:
        g, b = glb_toolkit.read_glb_raw(tp)
        # 1. Ảnh vệ tinh nhúng
        sat_arr = None
        if g.get("images"):
            im0 = g["images"][0]
            bv = g["bufferViews"][im0["bufferView"]]
            off = bv.get("byteOffset", 0)
            raw_img = b[off : off + bv["byteLength"]]
            pil = Image.open(io.BytesIO(raw_img)).convert("RGB")
            if pil.size != (GRID_PX, GRID_PX):
                pil = pil.resize((GRID_PX, GRID_PX), Image.Resampling.BILINEAR)
            sat_arr = np.asarray(pil, dtype=np.uint8)

        # 2. Lưới độ dốc DEM từ vertices terrain (lưới đều 128x128 hoặc ~30m)
        slope_grid = None
        pr = g["meshes"][0]["primitives"][0]
        pos = read_accessor_np(g, b, pr["attributes"]["POSITION"])
        min_x, max_x, min_y, max_y = parse_tile_bounds(tile_id)
        # Bin chiều cao vào lưới 100x100 (20m/ô)
        gs = 100
        h_sum = np.zeros((gs, gs), dtype=np.float64)
        h_cnt = np.zeros((gs, gs), dtype=np.int32)
        gx = np.clip(((pos[:, 0] - min_x) / TILE_SIZE * (gs - 1)).astype(np.int32), 0, gs - 1)
        # Nhớ: GLB terrain Z = -y_north -> y_north = -pos[:,2] -> từ max_y xuống min_y
        gy = np.clip(((max_y - (-pos[:, 2])) / TILE_SIZE * (gs - 1)).astype(np.int32), 0, gs - 1)
        np.add.at(h_sum, (gy, gx), pos[:, 1])
        np.add.at(h_cnt, (gy, gx), 1)
        valid = h_cnt > 0
        elev = np.zeros((gs, gs), dtype=np.float64)
        elev[valid] = h_sum[valid] / h_cnt[valid]
        if not valid.all():
            # Lấp ô trống bằng giá trị lân cận gần nhất nếu có
            med = float(np.median(elev[valid])) if valid.any() else 0.0
            elev[~valid] = med
        dy, dx = np.gradient(elev, TILE_SIZE / (gs - 1))
        slope_deg = np.degrees(np.arctan(np.hypot(dx, dy))).astype(np.float32)
        slope_grid = slope_deg
        return sat_arr, slope_grid
    except Exception:
        return None, None


def extract_glb_clusters_across_prims(
    glb_path: pathlib.Path,
) -> tuple[
    dict[str, Any],
    bytearray,
    list[dict[str, Any]],
    dict[int, dict[str, Any]],
] | None:
    """
    Đọc GLB đa vật liệu, hợp nhất các đỉnh trùng 3D (sai số 3cm) across ALL primitives bằng Union-Find
    để tách trọn vẹn từng căn nhà hoàn chỉnh (Tường + Mái + Cửa sổ + Ban công).
    """
    raw = glb_path.read_bytes()
    if len(raw) < 28 or raw[:4] != b"glTF":
        return None
    jlen = struct.unpack_from("<I", raw, 12)[0]
    g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    b_start = 28 + jlen
    blen = struct.unpack_from("<I", raw, 20 + jlen)[0]
    b = bytearray(raw[b_start : b_start + blen])
    bvs = g.get("bufferViews", [])
    accs = g.get("accessors", [])

    prim_records: list[dict[str, Any]] = []
    all_qverts: list[np.ndarray] = []
    vert_offsets: list[int] = []
    cur_v_off = 0

    for mi, mesh in enumerate(g.get("meshes", [])):
        wm = get_mesh_node_matrix(g, mi)
        for pi, prim in enumerate(mesh.get("primitives", [])):
            p_acc = prim.get("attributes", {}).get("POSITION")
            i_acc = prim.get("indices")
            if p_acc is None or i_acc is None:
                continue
            pa, ia = accs[p_acc], accs[i_acc]
            pbv, ibv = bvs[pa["bufferView"]], bvs[ia["bufferView"]]
            poff = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            ioff = ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
            pos = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=poff).reshape(-1, 3)
            dt = "<u4" if ia["componentType"] == 5125 else "<u2"
            idx = np.frombuffer(b, dtype=dt, count=ia["count"], offset=ioff).reshape(-1, 3).copy()
            if len(idx) == 0 or (len(idx) == 1 and int(idx[0, 0]) == 0 and int(idx[0, 1]) == 0 and int(idx[0, 2]) == 0):
                continue

            # Chuyển pos về tọa độ thế giới
            wx = pos[:, 0] * wm[0, 0] + pos[:, 1] * wm[0, 1] + pos[:, 2] * wm[0, 2] + wm[0, 3]
            wy = pos[:, 0] * wm[1, 0] + pos[:, 1] * wm[1, 1] + pos[:, 2] * wm[1, 2] + wm[1, 3]
            wz = pos[:, 0] * wm[2, 0] + pos[:, 1] * wm[2, 1] + pos[:, 2] * wm[2, 2] + wm[2, 3]
            wpos = np.stack([wx, wy, wz], axis=-1)

            # Lượng tử hóa 3cm (0.03m -> nhân 33.333)
            q = np.round(wpos * 33.3333).astype(np.int64)
            # Đóng gói int64 hash để đối chiếu nhanh
            qh = (q[:, 0] * 73856093) ^ (q[:, 1] * 19349663) ^ (q[:, 2] * 83492791)
            all_qverts.append(qh)
            vert_offsets.append(cur_v_off)
            prim_records.append({
                "mi": mi,
                "pi": pi,
                "ia": ia,
                "ioff": ioff,
                "dt": dt,
                "idx": idx,
                "wpos": wpos,
                "v_off": cur_v_off,
            })
            cur_v_off += len(pos)

    if not prim_records:
        return None

    # Gom đỉnh trùng tọa độ 3D across ALL primitives
    concat_qh = np.concatenate(all_qverts)
    _, inv = np.unique(concat_qh, return_inverse=True)
    n_u = int(inv.max()) + 1
    parent = np.arange(n_u, dtype=np.int32)

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b_i: int) -> None:
        ra, rb = find(a), find(b_i)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    for pr in prim_records:
        idx = pr["idx"]
        vo = pr["v_off"]
        u0 = inv[vo + idx[:, 0].astype(np.int32)]
        u1 = inv[vo + idx[:, 1].astype(np.int32)]
        u2 = inv[vo + idx[:, 2].astype(np.int32)]
        pr["u0"] = u0
        for a, b_i, c_i in zip(u0.tolist(), u1.tolist(), u2.tolist()):
            union(a, b_i)
            union(b_i, c_i)

    # Nén đường dẫn Union-Find và gán comp_id O(T log T) cho từng primitive
    roots_all = np.array([find(i) for i in range(n_u)], dtype=np.int32)
    clusters: dict[int, dict[str, Any]] = {}
    for pr in prim_records:
        cids = roots_all[pr["u0"]]
        pr["cids"] = cids
        wpos = pr["wpos"]
        idx = pr["idx"]
        xz_tris = np.stack([wpos[idx, 0], -wpos[idx, 2]], axis=-1)
        pr["xz_tris"] = xz_tris
        if len(cids) == 0:
            continue
        order = np.argsort(cids, kind="mergesort")
        scids = cids[order]
        uniq_c, starts, counts = np.unique(scids, return_index=True, return_counts=True)
        for cid, st, cnt in zip(uniq_c.tolist(), starts.tolist(), counts.tolist()):
            t_sub = xz_tris[order[st : st + cnt]]
            pts = t_sub.reshape(-1, 2)
            x0, x1 = float(pts[:, 0].min()), float(pts[:, 0].max())
            y0, y1 = float(pts[:, 1].min()), float(pts[:, 1].max())
            if cid not in clusters:
                clusters[cid] = {
                    "cid": cid,
                    "n_tris": int(cnt),
                    "minx": x0,
                    "maxx": x1,
                    "miny": y0,
                    "maxy": y1,
                    "tris_parts": [t_sub],
                }
            else:
                cl = clusters[cid]
                cl["n_tris"] += int(cnt)
                cl["minx"] = min(cl["minx"], x0)
                cl["maxx"] = max(cl["maxx"], x1)
                cl["miny"] = min(cl["miny"], y0)
                cl["maxy"] = max(cl["maxy"], y1)
                cl["tris_parts"].append(t_sub)

    # Gộp phụ kiện nhỏ tách rời (<45 tris & span < 4.5m) vào cụm nhà chính bao quanh
    small_cids = [cid for cid, cl in clusters.items() if cl["n_tris"] < 45 and max(cl["maxx"] - cl["minx"], cl["maxy"] - cl["miny"]) < 4.5]
    big_list = [cl for cl in clusters.values() if cl["n_tris"] >= 45 or max(cl["maxx"] - cl["minx"], cl["maxy"] - cl["miny"]) >= 4.5]
    remap: dict[int, int] = {}
    if small_cids and big_list:
        for scid in small_cids:
            scl = clusters[scid]
            scx = 0.5 * (scl["minx"] + scl["maxx"])
            scy = 0.5 * (scl["miny"] + scl["maxy"])
            for bcl in big_list:
                if bcl["minx"] - 1.5 <= scx <= bcl["maxx"] + 1.5 and bcl["miny"] - 1.5 <= scy <= bcl["maxy"] + 1.5:
                    remap[scid] = bcl["cid"]
                    break
        for scid, target_cid in remap.items():
            scl = clusters.pop(scid)
            tcl = clusters[target_cid]
            tcl["n_tris"] += scl["n_tris"]
            tcl["minx"] = min(tcl["minx"], scl["minx"])
            tcl["maxx"] = max(tcl["maxx"], scl["maxx"])
            tcl["miny"] = min(tcl["miny"], scl["miny"])
            tcl["maxy"] = max(tcl["maxy"], scl["maxy"])
            tcl["tris_parts"].extend(scl["tris_parts"])

    # Lưu ngược danh sách small_cids cho mỗi cluster cha để mở rộng bad_cids O(1) lúc lọc
    rev_remap: dict[int, list[int]] = defaultdict(list)
    for scid, tcid in remap.items():
        rev_remap[tcid].append(scid)
    for tcid, scl_list in rev_remap.items():
        if tcid in clusters:
            clusters[tcid]["extra_cids"] = scl_list

    return g, b, prim_records, clusters


def write_filtered_glb(
    glb_path: pathlib.Path,
    g: dict[str, Any],
    b: bytearray,
    prim_records: list[dict[str, Any]],
    bad_cids: set[int],
    clusters: dict[int, dict[str, Any]] | None = None,
) -> tuple[int, int]:
    """Xóa trọn mọi tam giác thuộc bad_cids (kèm extra_cids gộp) ở mọi primitive, giữ nguyên layout GLB."""
    expanded_bad = set(bad_cids)
    if clusters:
        for cid in bad_cids:
            cl = clusters.get(cid)
            if cl and "extra_cids" in cl:
                expanded_bad.update(cl["extra_cids"])
    bad_arr = np.array(sorted(expanded_bad), dtype=np.int32)
    removed_tris = 0
    for pr in prim_records:
        cids = pr["cids"]
        bad_mask = np.isin(cids, bad_arr)
        if not np.any(bad_mask):
            continue
        removed_tris += int(bad_mask.sum())
        idx = pr["idx"]
        kept = idx[~bad_mask]
        if len(kept) == 0:
            kept = np.array([[0, 0, 0]], dtype=idx.dtype)
        kflat = kept.reshape(-1)
        raw_bytes = kflat.tobytes()
        ioff = pr["ioff"]
        b[ioff : ioff + len(raw_bytes)] = raw_bytes
        ia = pr["ia"]
        ia["count"] = int(kflat.size)
        if "min" in ia:
            ia["min"] = [int(kflat.min())]
        if "max" in ia:
            ia["max"] = [int(kflat.max())]

    if removed_tris > 0:
        jbytes = json.dumps(g, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        jpad = (4 - (len(jbytes) % 4)) % 4
        jchunk = jbytes + b" " * jpad
        bpad = (4 - (len(b) % 4)) % 4
        bchunk = bytes(b) + b"\x00" * bpad
        total_len = 12 + 8 + len(jchunk) + 8 + len(bchunk)
        out = (
            b"glTF" + struct.pack("<II", 2, total_len)
            + struct.pack("<I", len(jchunk)) + b"JSON" + jchunk
            + struct.pack("<I", len(bchunk)) + b"BIN\x00" + bchunk
        )
        glb_path.write_bytes(out)
        glb_toolkit.validate_glb_file(glb_path)
    return len(bad_cids), removed_tris


def eval_cluster_sat_metrics(
    cl: dict[str, Any],
    min_x: float,
    max_y: float,
    water_mask: np.ndarray,
    road_mask: np.ndarray,
    hv_mask: np.ndarray,
    sat_arr: np.ndarray | None,
    slope_grid: np.ndarray | None,
) -> dict[str, float]:
    """Rasterize cụm nhà trong khung tile để đo chính xác giao cắt Nước/Đường/Hero/Vệ tinh/Độ dốc."""
    px0 = max(0, int(math.floor(cl["minx"] - min_x)))
    px1 = min(GRID_PX, int(math.ceil(cl["maxx"] - min_x)) + 1)
    py0 = max(0, int(math.floor(max_y - cl["maxy"])))
    py1 = min(GRID_PX, int(math.ceil(max_y - cl["miny"])) + 1)
    mw, mh = px1 - px0, py1 - py0
    if mw <= 0 or mh <= 0:
        return {"tot": 0, "wat": 0.0, "road": 0.0, "hv": 0.0, "green": 0.0, "sat_wat": 0.0, "roof_manmade": 0.0, "white_glare": 0.0, "white_wide": 0.0, "slope": 0.0}

    m_img = Image.new("L", (mw, mh), 0)
    d = ImageDraw.Draw(m_img)
    for t_sub in cl["tris_parts"]:
        step = max(1, len(t_sub) // 250)
        for t in t_sub[::step]:
            d.polygon(
                [
                    (float(t[0, 0] - min_x - px0), float(max_y - t[0, 1] - py0)),
                    (float(t[1, 0] - min_x - px0), float(max_y - t[1, 1] - py0)),
                    (float(t[2, 0] - min_x - px0), float(max_y - t[2, 1] - py0)),
                ],
                fill=255,
            )
    m = np.asarray(m_img) > 0
    tot = int(m.sum())
    if tot == 0:
        return {"tot": 0, "wat": 0.0, "road": 0.0, "hv": 0.0, "green": 0.0, "sat_wat": 0.0, "roof_manmade": 0.0, "white_glare": 0.0, "white_wide": 0.0, "slope": 0.0}

    wat = float((m & water_mask[py0:py1, px0:px1]).sum()) / tot
    road = float((m & road_mask[py0:py1, px0:px1]).sum()) / tot
    hv = float((m & hv_mask[py0:py1, px0:px1]).sum()) / tot

    green = 0.0
    sat_wat = 0.0
    roof_manmade = 0.0
    white_glare = 0.0
    white_wide = 0.0
    if sat_arr is not None:
        rgb = sat_arr[py0:py1, px0:px1][m].astype(np.int16)
        r, g_c, b_c = rgb[:, 0], rgb[:, 1], rgb[:, 2]
        exg = 2 * g_c - r - b_c
        green_px = (exg > 14) & (g_c > r + 5) & (g_c > b_c + 4) & (r < 155)
        green = float(green_px.mean())

        wat_px = (b_c >= r) & (g_c >= r - 3) & (r < 92) & (g_c < 110) & (b_c < 118)
        sat_wat = float(wat_px.mean())

        # Mái nhà thực: đỏ ngói/tôn đỏ, tôn xanh dương, tôn trắng/bê tông xám sáng
        max_c = np.maximum(np.maximum(r, g_c), b_c)
        min_c = np.minimum(np.minimum(r, g_c), b_c)
        sat_c = (max_c - min_c) / np.maximum(1.0, max_c.astype(np.float32))
        lum = (r + g_c + b_c) / 3.0
        roof_px = ((r > g_c + 12) & (r > b_c + 10)) | ((b_c > r + 12) & (b_c > g_c + 4)) | ((lum > 135) & (sat_c < 0.18))
        roof_manmade = float(roof_px.mean())

        wg_px = (lum > 182) & (sat_c < 0.10)
        white_glare = float(wg_px.mean())
        if white_glare >= 0.55:
            wx0, wx1 = max(0, px0 - 15), min(GRID_PX, px1 + 15)
            wy0, wy1 = max(0, py0 - 15), min(GRID_PX, py1 + 15)
            wrgb = sat_arr[wy0:wy1, wx0:wx1].astype(np.float32)
            wlum = wrgb.mean(axis=2)
            wmx = wrgb.max(axis=2)
            wmn = wrgb.min(axis=2)
            wsat = (wmx - wmn) / np.maximum(1.0, wmx)
            white_wide = float(((wlum > 178) & (wsat < 0.12)).mean())

    slope_val = 0.0
    if slope_grid is not None:
        cx_m = 0.5 * (cl["minx"] + cl["maxx"])
        cy_m = 0.5 * (cl["miny"] + cl["maxy"])
        gs = slope_grid.shape[0]
        sx = min(gs - 1, max(0, int((cx_m - min_x) / TILE_SIZE * (gs - 1))))
        sy = min(gs - 1, max(0, int((max_y - cy_m) / TILE_SIZE * (gs - 1))))
        slope_val = float(slope_grid[sy, sx])

    return {
        "tot": tot,
        "wat": wat,
        "road": road,
        "hv": hv,
        "green": green,
        "sat_wat": sat_wat,
        "roof_manmade": roof_manmade,
        "white_glare": white_glare,
        "white_wide": white_wide,
        "slope": slope_val,
    }


def clean_osm_true_buildings(
    water_tris_by_tile: dict,
    road_tris_by_tile: dict,
    hv_tris_by_tile: dict,
    water_osm_by_tile: dict,
    osm_true_by_tile: dict,
) -> dict[str, Any]:
    print("\n[Giai đoạn 4A] Dọn 228 mảnh osm_true_buildings (57 ô)...", flush=True)
    glb_files = sorted((ASSETS / "osm_true_buildings").glob("osm_buildings_*.glb"))
    by_tile: dict[str, list[pathlib.Path]] = defaultdict(list)
    for gp in glb_files:
        m = re.match(r"osm_buildings_(T_[EW]\d+_[NS]\d+)_Q\d+\.glb", gp.name)
        if m:
            by_tile[m.group(1)].append(gp)

    total_clusters_removed = 0
    total_tris_removed = 0
    total_golf_removed = 0
    tile_stats = []

    for tid, paths in sorted(by_tile.items()):
        w_m, r_m, h_m, min_x, max_x, min_y, max_y = build_tile_masks(
            tid, water_tris_by_tile[tid], road_tris_by_tile[tid], hv_tris_by_tile[tid], water_osm_by_tile[tid]
        )
        sat_arr, _ = load_terrain_sat_and_slope(tid)
        osm_real_centers = [(cx, cy, p) for cx, cy, p in osm_true_by_tile.get(tid, [])]

        tile_rem_cl = 0
        tile_rem_tr = 0
        for gp in paths:
            parsed = extract_glb_clusters_across_prims(gp)
            if not parsed:
                continue
            g, b, prim_records, clusters = parsed
            bad_cids: set[int] = set()

            for cid, cl in clusters.items():
                cx = 0.5 * (cl["minx"] + cl["maxx"])
                cy = 0.5 * (cl["miny"] + cl["maxy"])
                met = eval_cluster_sat_metrics(cl, min_x, max_y, w_m, r_m, h_m, sat_arr, None)
                if met["tot"] == 0:
                    continue

                # Kiểm tra khớp polygon thật trong OSM (để phân biệt nhà thật vs nhà infill giả)
                pt = Point(cx, cy)
                is_real_osm = False
                for ocx, ocy, op in osm_real_centers:
                    if abs(ocx - cx) < 28.0 and abs(ocy - cy) < 28.0:
                        if op.buffer(4.0).contains(pt):
                            is_real_osm = True
                            break

                is_bad = False
                # 1. Đâm nước 3D/OSM (>=22%)
                if met["wat"] >= 0.22:
                    is_bad = True
                # 2. Đâm tim đường nhựa thực (>=28% hoặc >=20% nếu tâm nằm trên đường)
                elif met["road"] >= 0.28:
                    is_bad = True
                elif met["road"] >= 0.20:
                    px_c = min(GRID_PX - 1, max(0, int(cx - min_x)))
                    py_c = min(GRID_PX - 1, max(0, int(max_y - cy)))
                    if r_m[py_c, px_c]:
                        is_bad = True
                # 3. Đè vào 52 Hero / tc_02 / 101 Biệt thự Pháp
                elif met["hv"] >= 0.18:
                    is_bad = True
                # 4. Sân Golf Đồi Cù trong T_E00_N00_Q1 (vùng thảm cỏ golf)
                elif tid == "T_E00_N00" and (35.0 <= cx <= 520.0 and 630.0 <= cy <= 1300.0) and not is_real_osm:
                    # Khử 100% nhà infill giả mọc trên thảm cỏ Sân Golf Đồi Cù
                    is_bad = True
                    total_golf_removed += 1
                # 5. Nhà infill giả (không thuộc osm_buildings_v2) mọc trên thảm cỏ/rừng xanh thuần
                elif (not is_real_osm) and met["green"] >= 0.84 and met["roof_manmade"] <= 0.08:
                    is_bad = True

                if is_bad:
                    bad_cids.add(cid)

            if bad_cids:
                rc, rt = write_filtered_glb(gp, g, b, prim_records, bad_cids, clusters)
                tile_rem_cl += rc
                tile_rem_tr += rt

        total_clusters_removed += tile_rem_cl
        total_tris_removed += tile_rem_tr
        if tile_rem_cl > 0:
            tile_stats.append((tid, tile_rem_cl, tile_rem_tr))
            print(f"  OSM_BLDG {tid}: đã dọn {tile_rem_cl:4d} cụm ({tile_rem_tr:7d} tris)", flush=True)

    print(f"  => Tổng 57 ô OSM: xóa {total_clusters_removed} cụm nhà ({total_tris_removed} tris), riêng Đồi Cù: {total_golf_removed} cụm.", flush=True)
    return {
        "clusters_removed": total_clusters_removed,
        "tris_removed": total_tris_removed,
        "doi_cu_golf_removed": total_golf_removed,
        "tiles": tile_stats,
    }


def clean_outer_building_tiles(
    water_tris_by_tile: dict,
    road_tris_by_tile: dict,
    hv_tris_by_tile: dict,
    water_osm_by_tile: dict,
) -> dict[str, Any]:
    print("\n[Giai đoạn 4B] Dọn 133 ô vùng ven assets/building_tiles/ theo ảnh vệ tinh + nước + địa hình...", flush=True)
    files = sorted((ASSETS / "building_tiles").glob("buildings_T_*.glb"))
    total_orig = 0
    total_removed = 0
    total_tris_removed = 0
    tile_reports = []

    for gp in files:
        m = re.match(r"buildings_(T_[EW]\d+_[NS]\d+)\.glb", gp.name)
        if not m:
            continue
        tid = m.group(1)
        parsed = extract_glb_clusters_across_prims(gp)
        if not parsed:
            continue
        g, b, prim_records, clusters = parsed
        n_cl = len(clusters)
        if n_cl == 0:
            continue
        total_orig += n_cl

        w_m, r_m, h_m, min_x, max_x, min_y, max_y = build_tile_masks(
            tid, water_tris_by_tile[tid], road_tris_by_tile[tid], hv_tris_by_tile[tid], water_osm_by_tile[tid]
        )
        sat_arr, slope_grid = load_terrain_sat_and_slope(tid)
        if sat_arr is None:
            # Fallback kéo ảnh vệ tinh Google Z17 một lần cho tile vùng ven thiếu terrain
            cx, cy = 0.5 * (min_x + max_x), 0.5 * (min_y + max_y)
            pil = fetch_google_local(cx, cy, HALF_TILE, zoom=17, out_px=GRID_PX)
            sat_arr = np.asarray(pil, dtype=np.uint8)

        # Thu thập metric cho toàn bộ cụm để áp dụng bảo vệ chống xóa lố >65% ô đô thị
        metrics_map: dict[int, dict[str, float]] = {}
        hard_bad: set[int] = set()
        soft_forest: set[int] = set()
        soft_greenhouse: set[int] = set()

        for cid, cl in clusters.items():
            met = eval_cluster_sat_metrics(cl, min_x, max_y, w_m, r_m, h_m, sat_arr, slope_grid)
            metrics_map[cid] = met
            if met["tot"] == 0:
                continue
            # Vi phạm cứng: lọt nước 3D/vệ tinh, đè đường 3D, đè Hero/Villa, vách núi >34 độ
            if (
                met["wat"] >= 0.16
                or met["sat_wat"] >= 0.52
                or met["road"] >= 0.22
                or met["hv"] >= 0.12
                or met["slope"] > 34.0
            ):
                hard_bad.add(cid)
            # Rừng thông / đồi cỏ nguyên sinh
            elif met["green"] >= 0.70 and met["roof_manmade"] <= 0.14:
                soft_forest.add(cid)
            # Mái nhà kính nông nghiệp đồng nhất rộng lớn
            elif met["white_glare"] >= 0.68 and met["white_wide"] >= 0.55:
                soft_greenhouse.add(cid)

        bad_cids = hard_bad | soft_forest | soft_greenhouse
        # Ngưỡng an toàn chống xóa lố cho vùng dân cư thật: chỉ nới nếu ô có nhiều đường (>1000 px road) & xóa vượt 65% trên >= 40 cụm
        has_dense_roads = int(r_m.sum()) > 12000
        if has_dense_roads and n_cl >= 40 and (len(bad_cids) / n_cl) > 0.65:
            # Giữ mức bảo thủ: chỉ xóa vi phạm cứng + rừng thuần tuyệt đối (>= 86% xanh lá)
            strict_forest = {
                cid for cid in soft_forest
                if metrics_map[cid]["green"] >= 0.86 and metrics_map[cid]["roof_manmade"] <= 0.06
            }
            bad_cids = hard_bad | strict_forest

        if bad_cids:
            rc, rt = write_filtered_glb(gp, g, b, prim_records, bad_cids, clusters)
            total_removed += rc
            total_tris_removed += rt
            pct = rc / n_cl * 100.0
            tile_reports.append((tid, n_cl, rc, round(pct, 1), rt))
            if rc >= 25 or pct >= 25.0:
                print(f"  BLDG_TILE {tid}: {n_cl:4d} cụm -> xóa {rc:4d} ({pct:5.1f}%, {rt:6d} tris)", flush=True)

    print(f"  => Tổng 133 ô vùng ven: giữ {total_orig - total_removed}/{total_orig} cụm, đã xóa {total_removed} cụm giả ({total_tris_removed} tris).", flush=True)
    return {
        "orig_clusters": total_orig,
        "removed_clusters": total_removed,
        "removed_tris": total_tris_removed,
        "tiles": tile_reports,
    }


def clean_vegetation_instances(
    water_tris_by_tile: dict,
    road_tris_by_tile: dict,
    hv_tris_by_tile: dict,
    water_osm_by_tile: dict,
) -> dict[str, int]:
    print("\n[Giai đoạn 4C] Dọn cây xanh assets/vegetation/instances_T_*.json xuyên đường/nước/Hero+Villa...", flush=True)
    veg_files = sorted((ASSETS / "vegetation").glob("instances_T_*.json"))
    total_orig = 0
    total_removed = 0
    files_modified = 0

    for vp in veg_files:
        m = re.match(r"instances_(T_[EW]\d+_[NS]\d+)\.json", vp.name)
        if not m:
            continue
        tid = m.group(1)
        data = json.loads(vp.read_text(encoding="utf-8"))
        insts = data.get("instances", [])
        if not insts:
            continue
        total_orig += len(insts)

        # Chỉ cần dựng mask cho ô có đường / nước / hero+villa
        if not (water_tris_by_tile[tid] or road_tris_by_tile[tid] or hv_tris_by_tile[tid] or water_osm_by_tile[tid]):
            continue
        w_m, r_m, h_m, min_x, max_x, min_y, max_y = build_tile_masks(
            tid, water_tris_by_tile[tid], road_tris_by_tile[tid], hv_tris_by_tile[tid], water_osm_by_tile[tid]
        )

        kept = []
        rem_here = 0
        legend = data.get("species_legend") or []
        counts: dict[str, int] = defaultdict(int)
        for item in insts:
            if isinstance(item, (list, tuple)):
                x = float(item[0])
                yn = float(item[1])
                sp_idx = int(item[5]) if len(item) >= 6 else 0
                sp = legend[sp_idx] if 0 <= sp_idx < len(legend) else str(sp_idx)
            else:
                pos = item.get("position_gltf") or item.get("gltf_position")
                if pos and len(pos) >= 3:
                    x = float(pos[0])
                    yn = -float(pos[2])
                else:
                    x = float(item.get("x_m", 0.0))
                    yn = float(item.get("y_m", 0.0))
                sp = item.get("species") or item.get("species_id") or "unknown"
            px = int(round(x - min_x))
            py = int(round(max_y - yn))
            if 0 <= px < GRID_PX and 0 <= py < GRID_PX:
                if w_m[py, px] or r_m[py, px] or h_m[py, px]:
                    rem_here += 1
                    continue
            kept.append(item)
            counts[sp] += 1

        if rem_here > 0:
            files_modified += 1
            total_removed += rem_here
            data["instances"] = kept
            data["total_instances"] = len(kept)
            data["tree_count"] = len(kept)
            if "counts_by_species" in data:
                data["counts_by_species"] = dict(counts)
            data["water_intrusions"] = 0
            data["road_intrusions"] = 0
            data["building_intrusions"] = 0
            vp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(f"  => Cây xanh: xóa {total_removed}/{total_orig} cây vi phạm trên {files_modified} tệp ô.", flush=True)
    return {"orig_trees": total_orig, "removed_trees": total_removed, "files_modified": files_modified}


def audit_and_align_lakeside_props(
    water_tris_by_tile: dict,
    road_tris_by_tile: dict,
    hv_tris_by_tile: dict,
    water_osm_by_tile: dict,
) -> dict[str, Any]:
    print("\n[Giai đoạn 4D] Kiểm định & căn chỉnh 30 curated_lakeside_pass_props.json...", flush=True)
    if not PROPS_JSON.exists():
        return {"skipped": True}
    sampler = TerrainSurfaceSampler()
    data = json.loads(PROPS_JSON.read_text(encoding="utf-8"))
    props = data.get("placements") or data.get("props") or data.get("items") or []
    tile_mask_cache: dict[str, Any] = {}

    def get_tm(tid: str):
        if tid not in tile_mask_cache:
            tile_mask_cache[tid] = build_tile_masks(
                tid, water_tris_by_tile[tid], road_tris_by_tile[tid], hv_tris_by_tile[tid], water_osm_by_tile[tid]
            )
        return tile_mask_cache[tid]

    adjusted = 0
    checked = 0
    for p in props:
        checked += 1
        pid = p.get("id", "")
        gp = p.get("gltf_position") or p.get("position_gltf")
        if not gp or len(gp) != 3:
            continue
        x, y, z = float(gp[0]), float(gp[1]), float(gp[2])
        yn = -z
        is_boat = ("duck_boat" in pid) or ("wooden_boat" in pid) or ("prop_01" in pid) or ("prop_02" in pid)
        tids = tiles_for_bbox(x - 1, x + 1, yn - 1, yn + 1)
        tid = tids[0]
        w_m, r_m, h_m, min_x, max_x, min_y, max_y = get_tm(tid)
        px = min(GRID_PX - 1, max(0, int(round(x - min_x))))
        py = min(GRID_PX - 1, max(0, int(round(max_y - yn))))
        in_w = bool(w_m[py, px])
        in_r = bool(r_m[py, px])
        in_h = bool(h_m[py, px])

        if is_boat:
            # Thuyền phải ở trong lòng nước & không đâm đường
            if not in_w or in_r:
                # Dò nhanh trong bán kính 5..60m tìm mặt nước thoáng
                found = False
                for rad in range(4, 65, 4):
                    for k in range(16):
                        ang = 2 * math.pi * k / 16
                        nx, nyn = x + rad * math.cos(ang), yn + rad * math.sin(ang)
                        npx = int(round(nx - min_x))
                        npy = int(round(max_y - nyn))
                        if 0 <= npx < GRID_PX and 0 <= npy < GRID_PX:
                            if w_m[npy, npx] and not r_m[npy, npx]:
                                x, yn, z = nx, nyn, -nyn
                                found = True
                                adjusted += 1
                                break
                    if found:
                        break
        else:
            # Đạo cụ trên bờ: KHÔNG chìm giữa lòng hồ, KHÔNG nằm tim đường, KHÔNG đâm xuyên Hero/Villa
            if in_w or in_r or in_h:
                found = False
                for rad in range(3, 55, 3):
                    for k in range(16):
                        ang = 2 * math.pi * k / 16
                        nx, nyn = x + rad * math.cos(ang), yn + rad * math.sin(ang)
                        npx = int(round(nx - min_x))
                        npy = int(round(max_y - nyn))
                        if 0 <= npx < GRID_PX and 0 <= npy < GRID_PX:
                            if (not w_m[npy, npx]) and (not r_m[npy, npx]) and (not h_m[npy, npx]):
                                x, yn, z = nx, nyn, -nyn
                                y_off = float(p.get("offset_ground_m", 0.0))
                                y = float(sampler.sample(x, z)) + y_off
                                found = True
                                adjusted += 1
                                break
                    if found:
                        break

        gp_key = "gltf_position" if "gltf_position" in p else "position_gltf"
        p[gp_key] = [round(x, 3), round(y, 3), round(z, 3)]
        if "x_m" in p:
            p["x_m"] = round(x, 3)
        if "y_m" in p:
            p["y_m"] = round(yn, 3)

    data["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    PROPS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  => Props ven hồ: kiểm tra {checked} đạo cụ, hiệu chỉnh {adjusted} điểm vướng đường/nước/Hero.", flush=True)
    return {"checked": checked, "adjusted": adjusted}


def main() -> None:
    only_vp = "--only-veg-props" in sys.argv
    OUT_QA_DIR.mkdir(parents=True, exist_ok=True)
    w_t, r_t, hv_t, w_osm, osm_true = build_global_spatial_indexes()
    if only_vp:
        rep_osm = {"skipped": "already_cleaned_4A"}
        rep_outer = {"skipped": "already_cleaned_4B"}
    else:
        rep_osm = clean_osm_true_buildings(w_t, r_t, hv_t, w_osm, osm_true)
        rep_outer = clean_outer_building_tiles(w_t, r_t, hv_t, w_osm)
    rep_veg = clean_vegetation_instances(w_t, r_t, hv_t, w_osm)
    rep_props = audit_and_align_lakeside_props(w_t, r_t, hv_t, w_osm)

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "osm_true_buildings": rep_osm,
        "outer_building_tiles": rep_outer,
        "vegetation": rep_veg,
        "lakeside_props": rep_props,
    }
    (OUT_QA_DIR / "clean_step4_v26_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\nHOÀN TẤT GIAI ĐOẠN 4 CLEANUP ->", OUT_QA_DIR / "clean_step4_v26_report.json", flush=True)


if __name__ == "__main__":
    main()
