#!/usr/bin/env python3
"""
fix_villas_landmarks_v25.py — Kế hoạch Đà Lạt 3D v2.5 (Bước 1.1):
1. Sửa 5 lỗi chồng lấn trong `assets/french_villas/french_villas_manifest.json`
   (xóa `fv_ch_01`, dời `fv_tp_01`, `fv_hb_06`, `fv_cl_09`, `fv_sna_04` sang quỹ đất sạch đường/nhà dân/Hero/villa, kẹp DEM)
   và kiểm tra toàn bộ khoảng cách villa <-> hero (>= 45m, kèm kiểm tra 3D AABB quanh Crazy House) và villa <-> villa (>= 26m).
2. Tách đa vật liệu PBR (`Dalat_Roof_*`, `Dalat_Arch_Foundation_SplitStone`, `Dalat_Arch_Trim_Cornice`,
   `Dalat_Arch_Facade_Cream`/`Ochre`) & chuẩn hóa UV chuẩn mét cho 10 biệt thự đơn vật liệu.
3. Kiểm tra & chỉnh chân đế toàn bộ 101 biệt thự trên sườn dốc (nâng cao độ khi bị đất chôn > 1.3m,
   nối chân móng đá chẻ cắm đủ sâu xuống dưới đáy sườn dốc để không hở gầm, kiểm định `validate_glb_file`).
"""

from __future__ import annotations

import os

for _env_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_env_k, "1")

import argparse
import datetime
import json
import math
import pathlib
import sys
from typing import Any

import numpy as np
import trimesh

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24  # noqa: E402
import glb_toolkit  # noqa: E402

REPO_ROOT = v24.REPO_ROOT
VILLAS_DIR = v24.VILLAS_DIR
VILLAS_MANIFEST_PATH = VILLAS_DIR / "french_villas_manifest.json"
HERO_MANIFEST_PATH = v24.ASSETS_DIR / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"

REMOVE_VILLA_ID = "fv_ch_01_crazy_house_banyan_giraffe_organic_lod0"

TEN_SINGLE_MAT_VILLAS = [
    "fv_cg_01_co_giang_villa_01_03_grand_estate.glb",
    "fv_nb_09_doc_nha_bo_mid_slope_retaining_villas.glb",
    "fv_nb_10_doc_nha_bo_upper_crest_french_manor.glb",
    "fv_nd_04_mercure_nguyen_du_main_chateau_03.glb",
    "fv_qt_08_quang_trung_basque_spanish_villa_03.glb",
    "fv_qt_09_quang_trung_railway_quarter_manor_07.glb",
    "fv_qt_10_quang_trung_yersin_junction_mansard_15.glb",
    "fv_tp_01_hotel_du_parc_heritage_annex_1932.glb",
    "fv_tp_02_sammy_tran_phu_normandy_grand_manor.glb",
    "fv_tp_03_toa_giam_muc_domaine_bishopric_manor.glb",
]

SLATE_ROOF_FILES = {
    "fv_tp_01_hotel_du_parc_heritage_annex_1932.glb",
    "fv_qt_10_quang_trung_yersin_junction_mansard_15.glb",
}

CREAM_FACADE_FILES = {
    "fv_tp_01_hotel_du_parc_heritage_annex_1932.glb",
    "fv_cg_01_co_giang_villa_01_03_grand_estate.glb",
    "fv_nb_10_doc_nha_bo_upper_crest_french_manor.glb",
    "fv_qt_08_quang_trung_basque_spanish_villa_03.glb",
    "fv_qt_10_quang_trung_yersin_junction_mansard_15.glb",
    "fv_tp_03_toa_giam_muc_domaine_bishopric_manor.glb",
}

PBR_MAT_DEFS: dict[str, dict[str, Any]] = {
    "Dalat_Roof_FrenchSlate": {
        "name": "Dalat_Roof_FrenchSlate",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.23, 0.25, 0.30, 1.0],
            "roughnessFactor": 0.66,
            "metallicFactor": 0.08,
        },
    },
    "Dalat_Roof_ClayTerracotta": {
        "name": "Dalat_Roof_ClayTerracotta",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.68, 0.27, 0.17, 1.0],
            "roughnessFactor": 0.72,
            "metallicFactor": 0.04,
        },
    },
    "Dalat_Arch_Foundation_SplitStone": {
        "name": "Dalat_Arch_Foundation_SplitStone",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.35, 0.37, 0.40, 1.0],
            "roughnessFactor": 0.88,
            "metallicFactor": 0.04,
        },
    },
    "Dalat_Arch_Trim_Cornice": {
        "name": "Dalat_Arch_Trim_Cornice",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.93, 0.90, 0.83, 1.0],
            "roughnessFactor": 0.76,
            "metallicFactor": 0.04,
        },
    },
    "Dalat_Arch_Facade_Cream": {
        "name": "Dalat_Arch_Facade_Cream",
        "pbrMetallicRoughness": {
            "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
            "roughnessFactor": 0.84,
            "metallicFactor": 0.03,
        },
    },
    "Dalat_Arch_Facade_Ochre": {
        "name": "Dalat_Arch_Facade_Ochre",
        "pbrMetallicRoughness": {
            "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
            "roughnessFactor": 0.84,
            "metallicFactor": 0.03,
        },
    },
}


# ---------------------------------------------------------------------------
# Tiện ích hình học & đọc/ghi GLB
# ---------------------------------------------------------------------------
def _read_attr(gltf: dict[str, Any], bin_bytes: bytes, acc_idx: int, dtype: str, comps: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    cnt = int(acc["count"])
    stride = int(bv.get("byteStride", 0) or 0)
    elem_bytes = np.dtype(dtype).itemsize * comps
    if stride in (0, elem_bytes):
        arr = np.frombuffer(bin_bytes, dtype=dtype, count=cnt * comps, offset=off).copy()
        return arr.reshape(-1, comps) if comps > 1 else arr
    raw_sub = np.frombuffer(bin_bytes, dtype=np.uint8, count=cnt * stride, offset=off).reshape(-1, stride)
    arr = np.frombuffer(raw_sub[:, :elem_bytes].tobytes(), dtype=dtype).copy()
    return arr.reshape(-1, comps) if comps > 1 else arr


def _read_indices(gltf: dict[str, Any], bin_bytes: bytes, acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    cnt = int(acc["count"])
    ctype = int(acc["componentType"])
    dt = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[ctype]
    return np.frombuffer(bin_bytes, dtype=dt, count=cnt, offset=off).astype(np.uint32).copy()


def _pack_nodes_to_glb(
    out_path: pathlib.Path,
    nodes_parts: list[tuple[str, list[dict[str, Any]]]],
    materials: list[dict[str, Any]],
    generator: str = "Dalat3D-v2.5",
) -> dict[str, Any]:
    """Đóng gói danh sách node/primitive chuẩn glTF 2.0 (0 NaN/Inf, không extension cấm)."""
    new_bin = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    meshes_out: list[dict[str, Any]] = []
    nodes_out: list[dict[str, Any]] = []
    scene_nodes: list[int] = []

    def _pad4() -> None:
        while len(new_bin) % 4 != 0:
            new_bin.append(0)

    def _add_buf(arr: np.ndarray, target: int, acc_type: str, comp_type: int, with_bounds: bool = False) -> int:
        _pad4()
        off = len(new_bin)
        raw = arr.tobytes()
        new_bin.extend(raw)
        bv_idx = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw), "target": target})
        acc: dict[str, Any] = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": comp_type,
            "count": int(len(arr)),
            "type": acc_type,
        }
        if with_bounds and len(arr) > 0:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        acc_idx = len(accessors)
        accessors.append(acc)
        return acc_idx

    for node_name, parts in nodes_parts:
        prims_out: list[dict[str, Any]] = []
        for part in parts:
            pos = np.ascontiguousarray(part["pos"], dtype="<f4")
            nrm = np.ascontiguousarray(part["norm"], dtype="<f4")
            uv = np.ascontiguousarray(part["uv"], dtype="<f4")
            idx = np.ascontiguousarray(part["idx"], dtype="<u4")
            if len(pos) == 0 or len(idx) == 0:
                continue
            if not (np.all(np.isfinite(pos)) and np.all(np.isfinite(nrm)) and np.all(np.isfinite(uv))):
                raise ValueError(f"Phát hiện NaN/Inf khi đóng gói {out_path.name} ({node_name})")
            p_i = _add_buf(pos, 34962, "VEC3", 5126, with_bounds=True)
            n_i = _add_buf(nrm, 34962, "VEC3", 5126, with_bounds=False)
            u_i = _add_buf(uv, 34962, "VEC2", 5126, with_bounds=False)
            i_i = _add_buf(idx, 34963, "SCALAR", 5125, with_bounds=False)
            prims_out.append({
                "attributes": {"POSITION": p_i, "NORMAL": n_i, "TEXCOORD_0": u_i},
                "indices": i_i,
                "material": int(part["mat"]),
            })
        if prims_out:
            mi = len(meshes_out)
            meshes_out.append({"name": node_name, "primitives": prims_out})
            ni = len(nodes_out)
            nodes_out.append({"name": node_name, "mesh": mi})
            scene_nodes.append(ni)

    new_gltf = {
        "asset": {"version": "2.0", "generator": generator},
        "scene": 0,
        "scenes": [{"nodes": scene_nodes}],
        "nodes": nodes_out,
        "meshes": meshes_out,
        "materials": materials,
        "buffers": [{"byteLength": len(new_bin)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }
    glb_toolkit.write_glb_raw(out_path, new_gltf, bytes(new_bin))
    return glb_toolkit.validate_glb_file(out_path)


def _world_aabb(pos: list[float], rot_y: float, bmin: list[float], bmax: list[float]) -> tuple[np.ndarray, np.ndarray]:
    c, s = math.cos(rot_y), math.sin(rot_y)
    pts = []
    for x in (bmin[0], bmax[0]):
        for y in (bmin[1], bmax[1]):
            for z in (bmin[2], bmax[2]):
                pts.append((pos[0] + x * c + z * s, pos[1] + y, pos[2] - x * s + z * c))
    arr = np.asarray(pts, dtype=np.float64)
    return arr.min(axis=0), arr.max(axis=0)


# ---------------------------------------------------------------------------
# Bước 1: Dữ liệu OSM đường / nhà dân & tìm vị trí sạch cho các villa chồng lấn
# ---------------------------------------------------------------------------
def _load_osm_road_segments(tid: str) -> np.ndarray:
    p = v24.resolve_osm_tile_path(tid)
    if p is None or not p.exists():
        return np.zeros((0, 5), dtype=np.float64)
    data = json.loads(p.read_text(encoding="utf-8"))
    segs: list[tuple[float, float, float, float, float]] = []
    for r in data.get("roads", []):
        hw = r.get("highway", "")
        if hw in ("footway", "path", "steps", "cycleway", "pedestrian"):
            half_w = 2.0
        elif hw in ("primary", "trunk", "secondary"):
            half_w = 6.5
        elif hw == "tertiary":
            half_w = 4.5
        else:
            half_w = 3.5
        pts = r.get("pts", [])
        for i in range(len(pts) - 1):
            segs.append((float(pts[i][0]), -float(pts[i][1]), float(pts[i + 1][0]), -float(pts[i + 1][1]), half_w))
    return np.asarray(segs, dtype=np.float64) if segs else np.zeros((0, 5), dtype=np.float64)


def _load_road_glb_points(tid: str) -> np.ndarray:
    rp = v24.ROADS_DIR / f"osm_real_roads_{tid}.glb"
    if not rp.exists():
        return np.zeros((0, 2), dtype=np.float64)
    g, b = glb_toolkit.read_glb_raw(rp)
    pts = []
    for m in g.get("meshes", []):
        for pr in m.get("primitives", []):
            pi = pr.get("attributes", {}).get("POSITION")
            if pi is None:
                continue
            arr = _read_attr(g, b, pi, "<f4", 3)
            pts.append(arr[:, [0, 2]])
    return np.vstack(pts).astype(np.float64) if pts else np.zeros((0, 2), dtype=np.float64)


def _load_osm_bldg_points(tid: str) -> np.ndarray:
    pts = []
    for qp in sorted(v24.OSM_BLDG_DIR.glob(f"osm_buildings_{tid}_Q*.glb")):
        g, b = glb_toolkit.read_glb_raw(qp)
        for m in g.get("meshes", []):
            for pr in m.get("primitives", []):
                pi = pr.get("attributes", {}).get("POSITION")
                if pi is None:
                    continue
                arr = _read_attr(g, b, pi, "<f4", 3)
                pts.append(arr[:, [0, 2]])
    return np.vstack(pts).astype(np.float64) if pts else np.zeros((0, 2), dtype=np.float64)


def _min_road_edge_dist(x: float, z: float, segs: np.ndarray, road_glb_pts: np.ndarray) -> float:
    d_seg = 999.0
    if len(segs) > 0:
        ax, az, bx, bz, hw = segs[:, 0], segs[:, 1], segs[:, 2], segs[:, 3], segs[:, 4]
        dx, dz = bx - ax, bz - az
        len2 = dx * dx + dz * dz + 1e-12
        t = np.clip(((x - ax) * dx + (z - az) * dz) / len2, 0.0, 1.0)
        px, pz = ax + t * dx, az + t * dz
        d_seg = float((np.hypot(x - px, z - pz) - hw).min())
    d_glb = float(np.hypot(road_glb_pts[:, 0] - x, road_glb_pts[:, 1] - z).min()) if len(road_glb_pts) > 0 else 999.0
    return min(d_seg, d_glb)


def _find_clean_spot(
    vid: str,
    x_range: tuple[int, int],
    z_range: tuple[int, int],
    segs: np.ndarray,
    road_glb_pts: np.ndarray,
    bldg_pts: np.ndarray,
    heroes_xz: list[tuple[str, float, float]],
    other_villas_xz: list[tuple[str, float, float]],
    min_hero: float,
    min_villa: float,
    min_road_edge: float = 6.0,
    min_bldg: float = 12.0,
) -> tuple[float, float, dict[str, float]]:
    pad = 45.0
    sub_b = bldg_pts[
        (bldg_pts[:, 0] >= x_range[0] - pad) & (bldg_pts[:, 0] <= x_range[1] + pad)
        & (bldg_pts[:, 1] >= z_range[0] - pad) & (bldg_pts[:, 1] <= z_range[1] + pad)
    ] if len(bldg_pts) else bldg_pts
    sub_rg = road_glb_pts[
        (road_glb_pts[:, 0] >= x_range[0] - pad) & (road_glb_pts[:, 0] <= x_range[1] + pad)
        & (road_glb_pts[:, 1] >= z_range[0] - pad) & (road_glb_pts[:, 1] <= z_range[1] + pad)
    ] if len(road_glb_pts) else road_glb_pts
    sub_s = segs[
        (np.maximum(segs[:, 0], segs[:, 2]) >= x_range[0] - pad)
        & (np.minimum(segs[:, 0], segs[:, 2]) <= x_range[1] + pad)
        & (np.maximum(segs[:, 1], segs[:, 3]) >= z_range[0] - pad)
        & (np.minimum(segs[:, 1], segs[:, 3]) <= z_range[1] + pad)
    ] if len(segs) else segs

    best_score = -1e18
    best_pt: tuple[float, float, dict[str, float]] | None = None
    for x in range(x_range[0], x_range[1] + 1, 2):
        for z in range(z_range[0], z_range[1] + 1, 2):
            dh = min(math.hypot(x - hx, z - hz) for _, hx, hz in heroes_xz)
            if dh < min_hero:
                continue
            dv = min(math.hypot(x - vx, z - vz) for oid, vx, vz in other_villas_xz if oid != vid)
            if dv < min_villa:
                continue
            dr = _min_road_edge_dist(float(x), float(z), sub_s, sub_rg)
            if dr < min_road_edge:
                continue
            db = float(np.hypot(sub_b[:, 0] - x, sub_b[:, 1] - z).min()) if len(sub_b) > 0 else 999.0
            if db < min_bldg:
                continue
            score = min(dr, 25.0) + min(db, 25.0) + 0.2 * min(dh, 120.0) + 0.2 * min(dv, 80.0)
            if score > best_score:
                best_score = score
                best_pt = (
                    float(x),
                    float(z),
                    {
                        "road_edge_m": round(dr, 2),
                        "bldg_dist_m": round(db, 2),
                        "hero_dist_m": round(dh, 2),
                        "villa_dist_m": round(dv, 2),
                    },
                )
    if best_pt is None:
        raise RuntimeError(f"Không tìm thấy điểm trống đạt chuẩn cho {vid} trong X={x_range}, Z={z_range}")
    return best_pt


def _relocate_villa_record(
    v: dict[str, Any],
    new_x_gltf: float,
    new_z_gltf: float,
    new_y_elev: float,
) -> None:
    old_x_m = float(v["x_m"])
    old_y_m = float(v["y_m"])
    old_z_local = float(v["z_local_m"])

    new_x_m = round(new_x_gltf, 3)
    new_y_m = round(-new_z_gltf, 3)
    new_z_local = round(new_y_elev, 3)

    dx_m = new_x_m - old_x_m
    dy_m = new_y_m - old_y_m
    dz_gltf = round(new_z_gltf - (-old_y_m), 3)
    dy_elev = new_z_local - old_z_local

    lat, lon = v24.xy_to_latlon(new_x_m, new_y_m)
    ix = int(round(new_x_m / 2000.0))
    iy = int(round(new_y_m / 2000.0))

    v["lat"] = round(lat, 7)
    v["lon"] = round(lon, 7)
    v["x_m"] = new_x_m
    v["y_m"] = new_y_m
    v["z_local_m"] = new_z_local
    v["elev_msl_m"] = round(v24.Z0_MSL + new_z_local, 3)
    v["gltf_position"] = [new_x_m, new_z_local, round(new_z_gltf, 3)]
    v["tile_id"] = v24.format_tile_id(ix, iy)

    if isinstance(v.get("exclusion_polygon_local_m"), list):
        new_local_poly = []
        new_wgs_poly = []
        for px, py in v["exclusion_polygon_local_m"]:
            nx = round(float(px) + dx_m, 3)
            ny = round(float(py) + dy_m, 3)
            new_local_poly.append([nx, ny])
            plat, plon = v24.xy_to_latlon(nx, ny)
            new_wgs_poly.append([round(plon, 7), round(plat, 7)])
        v["exclusion_polygon_local_m"] = new_local_poly
        if "exclusion_polygon_wgs84" in v:
            v["exclusion_polygon_wgs84"] = new_wgs_poly

    cam = v.get("camera_preset")
    if isinstance(cam, dict):
        for k in ("eye_gltf", "target_gltf"):
            pt = cam.get(k)
            if isinstance(pt, list) and len(pt) == 3:
                cam[k] = [
                    round(float(pt[0]) + dx_m, 3),
                    round(float(pt[1]) + dy_elev, 3),
                    round(float(pt[2]) + dz_gltf, 3),
                ]


def run_step1_decollide(
    vman: dict[str, Any],
    heroes: list[dict[str, Any]],
    sampler: v24.ScopedTerrainSampler,
) -> dict[str, Any]:
    """Bước 1: Xóa fv_ch_01, dời 4 villa chồng lấn & kiểm định mọi cặp va chạm."""
    report: dict[str, Any] = {"removed": None, "relocated": [], "collision_audit": {}}

    # 1A. Xóa fv_ch_01_crazy_house_banyan_giraffe_organic_lod0
    old_len = len(vman.get("villas", []))
    removed_rec = next((v for v in vman["villas"] if v["id"] == REMOVE_VILLA_ID), None)
    if removed_rec is not None:
        vman["villas"] = [v for v in vman["villas"] if v["id"] != REMOVE_VILLA_ID]
        ws = vman.get("wave_summary")
        if isinstance(ws, dict) and ws.get("wave3_crazy_house_bao_tang_count", 0) > 7:
            ws["wave3_crazy_house_bao_tang_count"] = int(ws["wave3_crazy_house_bao_tang_count"]) - 1
        report["removed"] = {
            "id": REMOVE_VILLA_ID,
            "old_pos": removed_rec.get("gltf_position"),
            "old_total": old_len,
            "new_total": len(vman["villas"]),
        }
    dup_glb = VILLAS_DIR / f"{REMOVE_VILLA_ID}.glb"
    if dup_glb.exists():
        dup_glb.unlink()
        if report["removed"] is None:
            report["removed"] = {"id": REMOVE_VILLA_ID, "file_deleted": True}
        else:
            report["removed"]["file_deleted"] = True

    # 1B. Nạp đường & nhà dân OSM cho T_E00_N00 và T_E01_N00
    osm_cache = {}
    for tid in ("T_E00_N00", "T_E01_N00"):
        osm_cache[tid] = {
            "segs": _load_osm_road_segments(tid),
            "road_glb": _load_road_glb_points(tid),
            "bldg": _load_osm_bldg_points(tid),
        }

    heroes_xz = [(h["id"], float(h["gltf_position"][0]), float(h["gltf_position"][2])) for h in heroes]

    reloc_specs = [
        ("fv_tp_01_hotel_du_parc_heritage_annex_1932", "T_E00_N00", (-670, -610), (365, 430), 60.0, 28.0),
        ("fv_hb_06_tang_bat_ho_french_arcade_shophouses", "T_E00_N00", (-955, -855), (-225, -145), 48.0, 28.0),
        ("fv_cl_09_yersin_102_geodesy_heritage_manor", "T_E01_N00", (1545, 1615), (-455, -365), 48.0, 38.0),
        ("fv_sna_04_suong_nguyet_anh_villa_01_lakeview_manor", "T_E01_N00", (980, 1085), (-280, -225), 62.0, 28.0),
    ]

    v_by_id = {v["id"]: v for v in vman["villas"]}
    for vid, tid, xr, zr, min_h, min_v in reloc_specs:
        v = v_by_id[vid]
        old_pos = list(v["gltf_position"])
        other_villas_xz = [(ov["id"], float(ov["gltf_position"][0]), float(ov["gltf_position"][2])) for ov in vman["villas"]]
        # Kiểm tra xem vị trí hiện tại đã nằm trong vùng mới & thỏa hết ngưỡng chưa (để lũy đẳng)
        ox, oz = float(old_pos[0]), float(old_pos[2])
        already_in_zone = (xr[0] <= ox <= xr[1]) and (zr[0] <= oz <= zr[1])
        cur_dh = min(math.hypot(ox - hx, oz - hz) for _, hx, hz in heroes_xz)
        cur_dv = min(math.hypot(ox - vx, oz - vz) for oid, vx, vz in other_villas_xz if oid != vid)
        cur_dr = _min_road_edge_dist(ox, oz, osm_cache[tid]["segs"], osm_cache[tid]["road_glb"])
        cur_db = float(np.hypot(osm_cache[tid]["bldg"][:, 0] - ox, osm_cache[tid]["bldg"][:, 1] - oz).min())

        if already_in_zone and cur_dh >= min_h and cur_dv >= min_v and cur_dr >= 6.0 and cur_db >= 12.0:
            metrics = {
                "road_edge_m": round(cur_dr, 2),
                "bldg_dist_m": round(cur_db, 2),
                "hero_dist_m": round(cur_dh, 2),
                "villa_dist_m": round(cur_dv, 2),
            }
            report["relocated"].append({
                "id": vid,
                "old_pos": [round(float(x), 3) for x in old_pos],
                "new_pos": [round(float(x), 3) for x in old_pos],
                "tile_id": v["tile_id"],
                "metrics": metrics,
                "already_clean": True,
            })
            continue
        nx, nz, metrics = _find_clean_spot(
            vid,
            xr,
            zr,
            osm_cache[tid]["segs"],
            osm_cache[tid]["road_glb"],
            osm_cache[tid]["bldg"],
            heroes_xz,
            other_villas_xz,
            min_hero=min_h,
            min_villa=min_v,
            min_road_edge=6.0,
            min_bldg=12.0,
        )

        ny = sampler.sample(nx, nz)
        _relocate_villa_record(v, nx, nz, ny)
        report["relocated"].append({
            "id": vid,
            "old_pos": [round(float(x), 3) for x in old_pos],
            "new_pos": list(v["gltf_position"]),
            "tile_id": v["tile_id"],
            "metrics": metrics,
        })

    # 1C. Kiểm tra toàn bộ cặp villa <-> hero (< 45m) & villa <-> villa (< 26m)
    hero_by_id = {h["id"]: h for h in heroes}
    lm11 = hero_by_id.get("ultra_lm_11_crazy_house")
    vh_under_45 = []
    for v in vman["villas"]:
        vx, vy, vz = [float(c) for c in v["gltf_position"]]
        for h in heroes:
            hx, hy, hz = [float(c) for c in h["gltf_position"]]
            d = math.hypot(vx - hx, vz - hz)
            if d < 45.0:
                if h["id"] == "ultra_lm_11_crazy_house" and v["id"].startswith(("fv_ch_02", "fv_ch_03")):
                    # Kiểm tra AABB 3D thực tế giữa villa và ultra_lm_11
                    vp = VILLAS_DIR / pathlib.Path(v["glb_path"]).name
                    st_v = glb_toolkit.validate_glb_file(vp)
                    vmin, vmax = _world_aabb(v["gltf_position"], float(v.get("rotation_y_rad", 0.0)), st_v["bbox_min_m"], st_v["bbox_max_m"])
                    lmin, lmax = _world_aabb(lm11["gltf_position"], float(lm11.get("rotation_y_rad", 0.0)), lm11["qa"]["bbox_min_m"], lm11["qa"]["bbox_max_m"])
                    ov_x = max(0.0, min(vmax[0], lmax[0]) - max(vmin[0], lmin[0]))
                    ov_z = max(0.0, min(vmax[2], lmax[2]) - max(vmin[2], lmin[2]))
                    cuts_3d = (ov_x > 0.0) and (ov_z > 0.0)
                    if cuts_3d:
                        # Đẩy nhẹ ra >= 45m theo hướng vector từ lm11 -> villa
                        ang = math.atan2(vz - hz, vx - hx)
                        push_x = round(hx + 47.0 * math.cos(ang), 2)
                        push_z = round(hz + 47.0 * math.sin(ang), 2)
                        push_y = sampler.sample(push_x, push_z)
                        _relocate_villa_record(v, push_x, push_z, push_y)
                        d = math.hypot(push_x - hx, push_z - hz)
                    vh_under_45.append({
                        "villa": v["id"],
                        "hero": h["id"],
                        "center_dist_m": round(d, 2),
                        "aabb_cuts_3d": cuts_3d,
                        "gap_xz_m": [
                            round(max(0.0, max(lmin[0] - vmax[0], vmin[0] - lmax[0])), 2),
                            round(max(0.0, max(lmin[2] - vmax[2], vmin[2] - lmax[2])), 2),
                        ],
                    })
                else:
                    vh_under_45.append({"villa": v["id"], "hero": h["id"], "center_dist_m": round(d, 2), "unexpected": True})

    vv_under_26 = []
    vlist = vman["villas"]
    min_vv_dist = 1e9
    min_vv_pair = None
    for i in range(len(vlist)):
        for j in range(i + 1, len(vlist)):
            d = math.hypot(
                float(vlist[i]["gltf_position"][0]) - float(vlist[j]["gltf_position"][0]),
                float(vlist[i]["gltf_position"][2]) - float(vlist[j]["gltf_position"][2]),
            )
            if d < min_vv_dist:
                min_vv_dist = d
                min_vv_pair = (vlist[i]["id"], vlist[j]["id"])
            if d < 26.0:
                vv_under_26.append({"v1": vlist[i]["id"], "v2": vlist[j]["id"], "dist_m": round(d, 2)})

    unexpected_vh = [x for x in vh_under_45 if x.get("unexpected")]
    if unexpected_vh or vv_under_26:
        raise RuntimeError(f"Còn va chạm sau Bước 1: vh={unexpected_vh}, vv={vv_under_26}")

    report["collision_audit"] = {
        "villa_hero_under_45m": vh_under_45,
        "villa_villa_under_26m": vv_under_26,
        "min_villa_villa_dist_m": round(min_vv_dist, 2),
        "min_villa_villa_pair": min_vv_pair,
    }
    return report


# ---------------------------------------------------------------------------
# Bước 2: Tách đa vật liệu PBR & chuẩn hóa UV cho 10 biệt thự đơn vật liệu
# ---------------------------------------------------------------------------
def _extract_group_submesh(
    pos: np.ndarray,
    v_norm: np.ndarray,
    faces: np.ndarray,
    fn: np.ndarray,
    mask: np.ndarray,
    uv_mode: str,
    y_min: float,
    y_base_wall: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Tách tam giác theo mask, bảo toàn pháp tuyến đỉnh & sinh UV chuẩn mét không bị giật ở góc."""
    sub_faces = faces[mask]
    sub_fn = fn[mask]
    if len(sub_faces) == 0:
        return (
            np.zeros((0, 3), dtype="<f4"),
            np.zeros((0, 3), dtype="<f4"),
            np.zeros((0, 2), dtype="<f4"),
            np.zeros((0,), dtype="<u4"),
        )

    new_pos: list[np.ndarray] = []
    new_nrm: list[np.ndarray] = []
    new_uv: list[tuple[float, float]] = []
    new_idx: list[int] = []
    vert_map: dict[tuple[int, int, int, int], int] = {}

    for fi in range(len(sub_faces)):
        nx, ny, nz = float(sub_fn[fi, 0]), float(sub_fn[fi, 1]), float(sub_fn[fi, 2])
        bucket = (int(round(nx * 4.0)), int(round(ny * 4.0)), int(round(nz * 4.0)))
        h = math.hypot(nx, nz)
        for vi in sub_faces[fi]:
            vi_int = int(vi)
            key = (vi_int, bucket[0], bucket[1], bucket[2])
            mapped = vert_map.get(key)
            if mapped is None:
                p = pos[vi_int]
                n = v_norm[vi_int]
                px, py, pz = float(p[0]), float(p[1]), float(p[2])
                if uv_mode == "roof":
                    if h > 0.15:
                        tux, tuz = nz / h, -nx / h
                        tvx, tvy, tvz = (-nx * ny) / h, h, (-ny * nz) / h
                        u = (px * tux + pz * tuz) / 1.8
                        v = (px * tvx + py * tvy + pz * tvz) / 1.8
                    else:
                        u = px / 1.8
                        v = -pz / 1.8
                elif uv_mode == "foundation":
                    if h > 0.08:
                        along = px * (nz / h) + pz * (-nx / h)
                    else:
                        along = px
                    u = along / 2.5
                    v = (py - y_min) / 2.5
                elif uv_mode == "trim":
                    u = px / 2.4
                    v = -pz / 2.4
                else:  # wall
                    if h > 0.08:
                        along_wall = px * (nz / h) + pz * (-nx / h)
                    else:
                        along_wall = px
                    u = along_wall / 9.6
                    v = (py - y_base_wall) / 9.9

                mapped = len(new_pos)
                vert_map[key] = mapped
                new_pos.append(p)
                new_nrm.append(n)
                new_uv.append((float(u), float(v)))
            new_idx.append(mapped)

    return (
        np.asarray(new_pos, dtype="<f4"),
        np.asarray(new_nrm, dtype="<f4"),
        np.asarray(new_uv, dtype="<f4"),
        np.asarray(new_idx, dtype="<u4"),
    )


def _split_single_material_villa(glb_path: pathlib.Path) -> dict[str, Any]:
    g_raw, _ = glb_toolkit.read_glb_raw(glb_path)
    old_mats = [m.get("name", "") for m in g_raw.get("materials", [])]
    if len(old_mats) >= 4 and all(
        mn.startswith(("Dalat_Roof_", "Dalat_Arch_")) for mn in old_mats
    ):
        st = glb_toolkit.validate_glb_file(glb_path)
        return {"file": glb_path.name, "status": "already_split", "materials": old_mats, "stats": st}

    scene = trimesh.load(str(glb_path), force="scene")
    mesh = scene.to_geometry() if hasattr(scene, "to_geometry") else list(scene.geometry.values())[0]

    pos = np.asarray(mesh.vertices, dtype="<f4")
    v_norm = np.asarray(mesh.vertex_normals, dtype="<f4")
    # Bảo đảm vertex_normals chuẩn hóa và hữu hạn
    nlen = np.linalg.norm(v_norm, axis=1, keepdims=True)
    bad = nlen[:, 0] < 1e-6
    v_norm = np.where(bad[:, None], np.array([[0.0, 1.0, 0.0]], dtype="<f4"), v_norm / np.maximum(nlen, 1e-6))

    faces = np.asarray(mesh.faces, dtype=np.int64)
    fn = np.asarray(mesh.face_normals, dtype=np.float64)
    fc = np.asarray(mesh.triangles_center, dtype=np.float64)

    y_min = float(pos[:, 1].min())
    y_max = float(pos[:, 1].max())
    H = max(1e-4, y_max - y_min)

    is_roof = ((fn[:, 1] > 0.34) & (fc[:, 1] > y_min + 0.46 * H)) | ((fn[:, 1] > 0.58) & (fc[:, 1] > y_min + 0.30 * H))
    is_found = (~is_roof) & (fc[:, 1] < y_min + 2.1) & (np.abs(fn[:, 1]) < 0.75)
    is_trim = (~is_roof) & (~is_found) & (np.abs(fn[:, 1]) > 0.72)
    is_wall = ~(is_roof | is_found | is_trim)

    roof_mat_key = "Dalat_Roof_FrenchSlate" if glb_path.name in SLATE_ROOF_FILES else "Dalat_Roof_ClayTerracotta"
    wall_mat_key = "Dalat_Arch_Facade_Cream" if glb_path.name in CREAM_FACADE_FILES else "Dalat_Arch_Facade_Ochre"

    mat_keys = [
        roof_mat_key,
        "Dalat_Arch_Foundation_SplitStone",
        "Dalat_Arch_Trim_Cornice",
        wall_mat_key,
    ]
    materials = [PBR_MAT_DEFS[k] for k in mat_keys]

    groups = [
        ("roof_pitched_tiles", is_roof, "roof", 0),
        ("granite_foundation_and_stairs", is_found, "foundation", 1),
        ("cornice_trims_and_slabs", is_trim, "trim", 2),
        ("stucco_facade_and_dormers", is_wall, "wall", 3),
    ]

    nodes_parts: list[tuple[str, list[dict[str, Any]]]] = []
    split_counts: dict[str, int] = {}
    for node_name, mask, uv_mode, mat_idx in groups:
        s_pos, s_nrm, s_uv, s_idx = _extract_group_submesh(
            pos, v_norm, faces, fn, mask, uv_mode=uv_mode, y_min=y_min, y_base_wall=0.0
        )
        split_counts[mat_keys[mat_idx]] = int(len(s_idx) // 3)
        if len(s_idx) > 0:
            nodes_parts.append((node_name, [{"mat": mat_idx, "pos": s_pos, "norm": s_nrm, "uv": s_uv, "idx": s_idx}]))

    st = _pack_nodes_to_glb(glb_path, nodes_parts, materials, generator="Dalat3D-FrenchVilla-v2.5")
    return {
        "file": glb_path.name,
        "status": "split_pbr",
        "materials": mat_keys,
        "tri_breakdown": split_counts,
        "stats": st,
    }


def run_step2_split_10_pbr() -> list[dict[str, Any]]:
    results = []
    for fn in TEN_SINGLE_MAT_VILLAS:
        p = VILLAS_DIR / fn
        if not p.exists():
            raise FileNotFoundError(f"Thiếu file GLB cần tách PBR: {p}")
        results.append(_split_single_material_villa(p))
    return results


# ---------------------------------------------------------------------------
# Bước 3: Chỉnh cao độ & chân móng sườn dốc toàn bộ 101 biệt thự
# ---------------------------------------------------------------------------
def _append_foundation_skirt_box(
    pos: np.ndarray,
    norm: np.ndarray,
    uv: np.ndarray,
    idx: np.ndarray,
    x0: float,
    x1: float,
    z0: float,
    z1: float,
    y_top: float,
    y_bot: float,
    uv_scale: float = 2.5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Thêm hộp chân móng đá chẻ kín từ y_top xuống y_bot với UV chuẩn mét."""
    dx = max(0.2, x1 - x0)
    dz = max(0.2, z1 - z0)
    dy = max(0.1, y_top - y_bot)
    u_x, u_z, v_y = dx / uv_scale, dz / uv_scale, dy / uv_scale
    faces = [
        (([x0, y_bot, z1], [x1, y_bot, z1], [x1, y_top, z1], [x0, y_top, z1]), [0.0, 0.0, 1.0], u_x, v_y),
        (([x1, y_bot, z0], [x0, y_bot, z0], [x0, y_top, z0], [x1, y_top, z0]), [0.0, 0.0, -1.0], u_x, v_y),
        (([x1, y_bot, z1], [x1, y_bot, z0], [x1, y_top, z0], [x1, y_top, z1]), [1.0, 0.0, 0.0], u_z, v_y),
        (([x0, y_bot, z0], [x0, y_bot, z1], [x0, y_top, z1], [x0, y_top, z0]), [-1.0, 0.0, 0.0], u_z, v_y),
        (([x0, y_bot, z0], [x1, y_bot, z0], [x1, y_bot, z1], [x0, y_bot, z1]), [0.0, -1.0, 0.0], u_x, u_z),
    ]
    new_p, new_n, new_u, new_i = [], [], [], []
    base = len(pos)
    for (p0, p1, p2, p3), nrm, su, sv in faces:
        new_p.extend([p0, p1, p2, p3])
        new_n.extend([nrm, nrm, nrm, nrm])
        new_u.extend([[0.0, 0.0], [su, 0.0], [su, sv], [0.0, sv]])
        new_i.extend([base, base + 1, base + 2, base, base + 2, base + 3])
        base += 4
    p_out = np.vstack([pos, np.asarray(new_p, dtype="<f4")]) if len(pos) else np.asarray(new_p, dtype="<f4")
    n_out = np.vstack([norm, np.asarray(new_n, dtype="<f4")]) if len(norm) else np.asarray(new_n, dtype="<f4")
    u_out = np.vstack([uv, np.asarray(new_u, dtype="<f4")]) if len(uv) else np.asarray(new_u, dtype="<f4")
    i_out = np.concatenate([idx, np.asarray(new_i, dtype="<u4")]) if len(idx) else np.asarray(new_i, dtype="<u4")
    return p_out, n_out, u_out, i_out


def _extend_glb_foundation_skirt(glb_path: pathlib.Path, target_skirt_y: float, fp_fallback: dict[str, Any]) -> dict[str, Any]:
    g, bin_bytes = glb_toolkit.read_glb_raw(glb_path)
    materials = list(g.get("materials", []))
    nodes_parts: list[tuple[str, list[dict[str, Any]]]] = []
    target_part: dict[str, Any] | None = None
    global_min_y = 1e9

    for node in g.get("nodes", []):
        mi = node.get("mesh")
        if mi is None:
            continue
        n_name = node.get("name", f"node_{mi}")
        mesh = g["meshes"][mi]
        parts: list[dict[str, Any]] = []
        for pr in mesh.get("primitives", []):
            attrs = pr.get("attributes", {})
            pos = _read_attr(g, bin_bytes, attrs["POSITION"], "<f4", 3)
            norm = _read_attr(g, bin_bytes, attrs["NORMAL"], "<f4", 3) if "NORMAL" in attrs else np.tile(np.array([[0.0, 1.0, 0.0]], dtype="<f4"), (len(pos), 1))
            if "TEXCOORD_0" in attrs:
                uv = _read_attr(g, bin_bytes, attrs["TEXCOORD_0"], "<f4", 2)
            else:
                uv = np.column_stack((pos[:, 0] / 2.5, pos[:, 1] / 2.5)).astype("<f4")
            idx = _read_indices(g, bin_bytes, pr["indices"]) if "indices" in pr else np.arange(len(pos), dtype="<u4")
            part = {"mat": int(pr.get("material", 0)), "pos": pos, "norm": norm, "uv": uv, "idx": idx}
            parts.append(part)
            if len(pos):
                global_min_y = min(global_min_y, float(pos[:, 1].min()))
            mat_name = materials[part["mat"]].get("name", "").lower() if part["mat"] < len(materials) else ""
            if target_part is None and (
                "foundation" in n_name.lower() or "splitstone" in mat_name or "plinth" in mat_name or "granite" in mat_name
            ):
                target_part = part
        nodes_parts.append((n_name, parts))

    if target_part is None and nodes_parts and nodes_parts[0][1]:
        target_part = nodes_parts[0][1][0]

    if target_part is None or global_min_y <= target_skirt_y + 0.02:
        return glb_toolkit.validate_glb_file(glb_path)

    tpos = target_part["pos"]
    low = tpos[tpos[:, 1] <= float(tpos[:, 1].min()) + 0.12]
    if len(low) >= 4:
        x0, x1 = float(low[:, 0].min()), float(low[:, 0].max())
        z0, z1 = float(low[:, 2].min()), float(low[:, 2].max())
    else:
        w = float(fp_fallback.get("width", 18.0))
        d = float(fp_fallback.get("depth", 14.0))
        x0, x1 = -0.5 * w - 0.25, 0.5 * w + 0.25
        z0, z1 = -0.5 * d - 0.25, 0.5 * d + 0.25

    y_top = float(tpos[:, 1].min())
    target_part["pos"], target_part["norm"], target_part["uv"], target_part["idx"] = _append_foundation_skirt_box(
        target_part["pos"],
        target_part["norm"],
        target_part["uv"],
        target_part["idx"],
        x0,
        x1,
        z0,
        z1,
        y_top=y_top,
        y_bot=float(target_skirt_y),
        uv_scale=2.5,
    )
    return _pack_nodes_to_glb(glb_path, nodes_parts, materials, generator="Dalat3D-FrenchVilla-v2.5")


def run_step3_slope_plinths(
    vman: dict[str, Any],
    sampler: v24.ScopedTerrainSampler,
) -> dict[str, Any]:
    elevated: list[dict[str, Any]] = []
    skirt_extended: list[dict[str, Any]] = []
    validated_all: list[dict[str, Any]] = []

    for v in vman["villas"]:
        glb_path = VILLAS_DIR / pathlib.Path(v["glb_path"]).name
        if not glb_path.exists():
            raise FileNotFoundError(f"Thiếu GLB: {glb_path}")

        vx = float(v["gltf_position"][0])
        vy = float(v["gltf_position"][1])
        vz = float(v["gltf_position"][2])

        samples_5 = [
            sampler.sample(vx, vz),
            sampler.sample(vx + 8.0, vz),
            sampler.sample(vx - 8.0, vz),
            sampler.sample(vx, vz + 8.0),
            sampler.sample(vx, vz - 8.0),
        ]
        max_dem = max(samples_5)
        min_dem = min(samples_5)

        new_vy = vy
        if max_dem - vy > 1.3:
            new_vy = round(max_dem - 0.8, 3)
            dy_elev = new_vy - vy
            v["z_local_m"] = new_vy
            v["elev_msl_m"] = round(v24.Z0_MSL + new_vy, 3)
            v["gltf_position"][1] = new_vy
            cam = v.get("camera_preset")
            if isinstance(cam, dict):
                for k in ("eye_gltf", "target_gltf"):
                    pt = cam.get(k)
                    if isinstance(pt, list) and len(pt) == 3:
                        pt[1] = round(float(pt[1]) + dy_elev, 3)
            elevated.append({
                "id": v["id"],
                "old_vy": round(vy, 3),
                "new_vy": new_vy,
                "max_dem_8m": round(max_dem, 3),
                "min_dem_8m": round(min_dem, 3),
            })

        st = glb_toolkit.validate_glb_file(glb_path)
        cur_min_y = float(st["bbox_min_m"][1])
        drop = new_vy - min_dem
        need_skirt_y = cur_min_y
        if cur_min_y > -3.5:
            need_skirt_y = min(need_skirt_y, -3.8)
        if drop + 0.5 > -cur_min_y:
            need_skirt_y = min(need_skirt_y, round(-(drop + 0.6), 2))

        if need_skirt_y < cur_min_y - 0.02:
            st = _extend_glb_foundation_skirt(glb_path, need_skirt_y, v.get("footprint_m", {}))
            skirt_extended.append({
                "id": v["id"],
                "old_min_y": round(cur_min_y, 3),
                "new_min_y": float(st["bbox_min_m"][1]),
                "drop_m": round(drop, 2),
            })

        # Đồng bộ lại toàn bộ chỉ số hình học thực tế vào manifest
        v["bbox_y_range_m"] = [float(st["bbox_min_m"][1]), float(st["bbox_max_m"][1])]
        v["foundation_skirt_m"] = float(st["bbox_min_m"][1])
        v["triangles"] = int(st["triangles"])
        v["materials"] = int(st["materials_count"])
        v["nodes"] = int(st["meshes_count"])
        v["size_bytes"] = int(st["size_bytes"])
        v["sha256"] = st["sha256"]
        validated_all.append(st)

    vman["total_villas_built"] = len(vman["villas"])
    vman["total_triangles"] = int(sum(int(v["triangles"]) for v in vman["villas"]))
    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    vman["updated_at_utc"] = datetime.datetime.now(tz_vn).astimezone(datetime.timezone.utc).isoformat()

    return {
        "total_validated": len(validated_all),
        "elevated_count": len(elevated),
        "elevated": elevated,
        "skirt_extended_count": len(skirt_extended),
        "skirt_extended": skirt_extended,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Sửa chồng lấn, tách PBR 10 biệt thự và chỉnh chân đế sườn dốc v2.5")
    ap.add_argument("--dry-run", action="store_true", help="Không ghi thay đổi ra đĩa")
    args = ap.parse_args()

    vman = json.loads(VILLAS_MANIFEST_PATH.read_text(encoding="utf-8"))
    hman = json.loads(HERO_MANIFEST_PATH.read_text(encoding="utf-8"))
    heroes = hman["landmarks_ultra"]

    tile_ids = sorted({v["tile_id"] for v in vman["villas"] if v.get("tile_id")} | {"T_E00_N00", "T_E01_N00", "T_W01_N00"})
    sampler = v24.ScopedTerrainSampler(tile_ids=tile_ids, pad_rings=1)

    if args.dry_run:
        print("[DRY-RUN] Bỏ qua ghi file.", flush=True)
        return 0

    rep1 = run_step1_decollide(vman, heroes, sampler)
    rep2 = run_step2_split_10_pbr()
    rep3 = run_step3_slope_plinths(vman, sampler)

    VILLAS_MANIFEST_PATH.write_text(json.dumps(vman, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Kiểm chứng hậu kiểm toàn bộ 101 GLB trên đĩa khớp manifest
    on_disk = sorted(VILLAS_DIR.glob("fv_*.glb"))
    if len(on_disk) != 101 or len(vman["villas"]) != 101:
        raise RuntimeError(f"Số lượng biệt thự không khớp 101: disk={len(on_disk)}, manifest={len(vman['villas'])}")
    for p in on_disk:
        glb_toolkit.validate_glb_file(p)

    summary = {
        "step1_decollide": rep1,
        "step2_pbr_split_count": len(rep2),
        "step2_pbr_split": [
            {"file": x["file"], "status": x["status"], "materials": x["materials"], "triangles": x["stats"]["triangles"], "size_bytes": x["stats"]["size_bytes"]}
            for x in rep2
        ],
        "step3_slope_plinths": rep3,
        "total_villas_final": len(vman["villas"]),
        "total_triangles_final": vman["total_triangles"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
