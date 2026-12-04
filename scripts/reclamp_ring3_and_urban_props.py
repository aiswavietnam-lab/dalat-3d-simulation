#!/usr/bin/env python3
"""
reclamp_ring3_and_urban_props.py
================================================================================
Kiểm toán & Căn chỉnh đồng bộ 20 tệp `assets/ring3_districts_ultra/*.glb` và
30 tệp `assets/urban_life_props/*.glb` lên bề mặt địa hình Copernicus đang hiển
thị (`TerrainSurfaceSampler`), bảo toàn kết cấu cầu/đập/tòa nhà/cây cối/hồ nước
và kiểm định 100% qua `glb_toolkit.validate_glb_file()`.

Phạm vi ghi:
- `D:\\dalat-3d-simulation\\assets\\ring3_districts_ultra\\*.glb` (chỉ tệp cần sửa)
- `D:\\dalat-3d-simulation\\assets\\urban_life_props\\*.glb` (chỉ tệp cần sửa)
- `D:\\MAA\\OUTPUT\\02_NHAT_KY_HE_THONG_AI\\dalat_24x7\\shards\\shard_05_report.json`
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import pathlib
import sys
import time
from collections import defaultdict
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit
from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler

REPO_ROOT = glb_toolkit.REPO_ROOT
ASSETS_DIR = REPO_ROOT / "assets"
RING3_DIR = ASSETS_DIR / "ring3_districts_ultra"
URBAN_DIR = ASSETS_DIR / "urban_life_props"
WORLD_INDEX_PATH = REPO_ROOT / "api" / "world-index.json"
DEFAULT_REPORT_PATH = pathlib.Path(
    r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\shards\shard_05_report.json"
)

THRESHOLD_M = 2.5
MAX_CLUSTER_SPAN_URBAN_M = 60.0
MAX_CLUSTER_SPAN_RING3_M = 140.0


def _find(parent: list[int], x: int) -> int:
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


def _union(parent: list[int], a: int, b: int) -> None:
    ra, rb = _find(parent, a), _find(parent, b)
    if ra != rb:
        parent[rb] = ra


def load_world_index_map() -> dict[str, dict[str, Any]]:
    if not WORLD_INDEX_PATH.exists():
        return {}
    data = json.loads(WORLD_INDEX_PATH.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for layer_name in ("landmarks", "urban_props", "props"):
        for item in data.get("layers", {}).get(layer_name, []):
            if item.get("id"):
                out[item["id"]] = item
            if item.get("filename"):
                out[item["filename"]] = item
    return out


def extract_accessor_pos_and_indices(
    g: dict[str, Any], bin_bytes: bytes
) -> list[dict[str, Any]]:
    accs = g.get("accessors", [])
    bvs = g.get("bufferViews", [])
    records: list[dict[str, Any]] = []
    for mi, mesh in enumerate(g.get("meshes", [])):
        mname = mesh.get("name", f"mesh_{mi}")
        for pi, pr in enumerate(mesh.get("primitives", [])):
            attrs = pr.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            acc_idx = attrs["POSITION"]
            pa = accs[acc_idx]
            pbv = bvs[pa["bufferView"]]
            off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            stride = pbv.get("byteStride") or 12
            cnt = pa["count"]
            if stride == 12:
                pos = (
                    np.frombuffer(bin_bytes, dtype="<f4", count=cnt * 3, offset=off)
                    .reshape(-1, 3)
                    .copy()
                )
            else:
                raw_sub = np.frombuffer(
                    bin_bytes, dtype=np.uint8, count=cnt * stride, offset=off
                ).reshape(-1, stride)
                pos = np.frombuffer(raw_sub[:, :12].tobytes(), dtype="<f4").reshape(-1, 3).copy()

            if "indices" in pr:
                ia = accs[pr["indices"]]
                ibv = bvs[ia["bufferView"]]
                ioff = ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
                dt = (
                    "<u4"
                    if ia["componentType"] == 5125
                    else ("<u2" if ia["componentType"] == 5123 else "<u1")
                )
                idx = (
                    np.frombuffer(bin_bytes, dtype=dt, count=ia["count"], offset=ioff)
                    .astype(np.int32)
                )
            else:
                idx = np.arange(cnt, dtype=np.int32)

            mat_name = ""
            if "material" in pr and pr["material"] < len(g.get("materials", [])):
                mat_name = g["materials"][pr["material"]].get("name", "")

            records.append(
                {
                    "mesh_idx": mi,
                    "prim_idx": pi,
                    "mesh_name": mname,
                    "mat_name": mat_name,
                    "acc_idx": acc_idx,
                    "off": off,
                    "stride": stride,
                    "count": cnt,
                    "pos": pos,
                    "tris": idx.reshape(-1, 3) if len(idx) >= 3 else np.empty((0, 3), dtype=np.int32),
                }
            )
    return records


def write_updated_positions(
    path: pathlib.Path, g: dict[str, Any], bin_bytes: bytes, records: list[dict[str, Any]]
) -> None:
    buf = bytearray(bin_bytes)
    accs = g["accessors"]
    for rec in records:
        arr = rec["pos"].astype("<f4")
        acc = accs[rec["acc_idx"]]
        if len(arr) > 0:
            acc["min"] = [float(v) for v in arr.min(axis=0)]
            acc["max"] = [float(v) for v in arr.max(axis=0)]
        off = rec["off"]
        stride = rec["stride"]
        if stride == 12:
            raw = arr.tobytes()
            buf[off : off + len(raw)] = raw
        else:
            raw_pts = arr.tobytes()
            for i in range(rec["count"]):
                p_off = off + i * stride
                buf[p_off : p_off + 12] = raw_pts[i * 12 : (i + 1) * 12]
    glb_toolkit.write_glb_raw(path, g, bytes(buf))


def split_primitive_islands(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tách thành phần liên thông theo `indices` + hàn các đỉnh trùng khoảng cách <= 5cm."""
    sub_islands: list[dict[str, Any]] = []
    for rec_id, rec in enumerate(records):
        pos = rec["pos"]
        cnt = len(pos)
        if cnt == 0:
            continue
        par = list(range(cnt))
        for a, b_idx, c_idx in rec["tris"]:
            ia, ib, ic = int(a), int(b_idx), int(c_idx)
            if ia < cnt and ib < cnt and ic < cnt:
                _union(par, ia, ib)
                _union(par, ia, ic)

        q = np.round(pos * 20.0).astype(np.int64)
        buckets: dict[tuple[int, int, int], int] = {}
        for vi in range(cnt):
            key = (int(q[vi, 0]), int(q[vi, 1]), int(q[vi, 2]))
            prev = buckets.get(key)
            if prev is None:
                buckets[key] = vi
            else:
                _union(par, prev, vi)

        comp: dict[int, list[int]] = defaultdict(list)
        for vi in range(cnt):
            comp[_find(par, vi)].append(vi)

        for vis in comp.values():
            va = np.asarray(vis, dtype=np.int32)
            pts = pos[va]
            mn = pts.min(axis=0)
            mx = pts.max(axis=0)
            sub_islands.append(
                {
                    "rec_id": rec_id,
                    "mesh_name": rec["mesh_name"],
                    "mat_name": rec["mat_name"],
                    "vis": va,
                    "bbox": (
                        float(mn[0]),
                        float(mx[0]),
                        float(mn[1]),
                        float(mx[1]),
                        float(mn[2]),
                        float(mx[2]),
                    ),
                    "cx": 0.5 * float(mn[0] + mx[0]),
                    "cz": 0.5 * float(mn[2] + mx[2]),
                    "span_x": float(mx[0] - mn[0]),
                    "span_y": float(mx[1] - mn[1]),
                    "span_z": float(mx[2] - mn[2]),
                }
            )
    return sub_islands


def group_nearby_islands(
    sub_islands: list[dict[str, Any]],
    max_span_merge: float,
    pad_xz: float = 1.2,
    pad_y: float = 3.0,
    allowed_indices: set[int] | None = None,
) -> list[list[int]]:
    """Gộp các thành phần liên thông chồng lấn/gần nhau trong không gian 3D thành một đối tượng hoàn chỉnh."""
    indices = sorted(allowed_indices) if allowed_indices is not None else list(range(len(sub_islands)))
    if not indices:
        return []
    gpar = {i: i for i in indices}

    def gfind(x: int) -> int:
        while gpar[x] != x:
            gpar[x] = gpar[gpar[x]]
            x = gpar[x]
        return x

    def gunion(a: int, b: int) -> None:
        ra, rb = gfind(a), gfind(b)
        if ra != rb:
            gpar[rb] = ra

    cell = max(8.0, pad_xz * 6.0)
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i in indices:
        isl = sub_islands[i]
        if isl["span_x"] > max_span_merge or isl["span_z"] > max_span_merge:
            continue
        x0, x1, y0, y1, z0, z1 = isl["bbox"]
        c0 = int(math.floor((x0 - pad_xz) / cell))
        c1 = int(math.floor((x1 + pad_xz) / cell))
        r0 = int(math.floor((z0 - pad_xz) / cell))
        r1 = int(math.floor((z1 + pad_xz) / cell))
        for gx in range(c0, c1 + 1):
            for gz in range(r0, r1 + 1):
                for j in grid[(gx, gz)]:
                    ox0, ox1, oy0, oy1, oz0, oz1 = sub_islands[j]["bbox"]
                    if (
                        x0 - pad_xz <= ox1
                        and x1 + pad_xz >= ox0
                        and z0 - pad_xz <= oz1
                        and z1 + pad_xz >= oz0
                        and (y0 - pad_y <= oy1 and y1 + pad_y >= oy0 or abs(y0 - oy0) < 16.0)
                    ):
                        gunion(i, j)
                grid[(gx, gz)].append(i)

    groups_map: dict[int, list[int]] = defaultdict(list)
    for i in indices:
        groups_map[gfind(i)].append(i)
    return list(groups_map.values())


def is_local_origin_asset(
    path: pathlib.Path,
    records: list[dict[str, Any]],
    wi_entry: dict[str, Any] | None,
) -> tuple[bool, str]:
    """Kiểm tra tệp có đặt ở gốc local (0,0,0) nhỏ gọn kèm `gltf_position` trong `world-index.json` hay không."""
    all_pts = [r["pos"] for r in records if len(r["pos"]) > 0]
    if not all_pts:
        return True, "empty_geometry"
    pts = np.vstack(all_pts)
    mn = pts.min(axis=0)
    mx = pts.max(axis=0)
    cx = 0.5 * float(mn[0] + mx[0])
    cz = 0.5 * float(mn[2] + mx[2])
    span_xz = max(float(mx[0] - mn[0]), float(mx[2] - mn[2]))
    gpos = (wi_entry or {}).get("gltf_position")
    has_valid_gpos = (
        isinstance(gpos, list)
        and len(gpos) == 3
        and math.hypot(float(gpos[0]), float(gpos[2])) > 35.0
    )
    if has_valid_gpos and abs(cx) < 120.0 and abs(cz) < 120.0:
        return True, "has_gltf_position_local_origin"
    if abs(cx) < 120.0 and abs(cz) < 120.0 and span_xz < 250.0:
        return True, "compact_local_origin"
    return False, f"world_space_baked (cx={cx:.1f}, cz={cz:.1f}, span={span_xz:.1f}m)"


# ==============================================================================
# XỬ LÝ TỐI ƯU CHO 20 TỆP RING3 DISTRICTS ULTRA
# ==============================================================================
def _is_terrain_mesh(name: str) -> bool:
    nl = name.lower()
    return nl.startswith("terrain_") or nl.endswith("_terrain") or "escarpment" in nl


def _classify_ring3_island(isl: dict[str, Any]) -> str:
    mn = isl["mesh_name"].lower()
    sp = max(isl["span_x"], isl["span_z"])
    sy = isl["span_y"]

    # 1. Nước phẳng (hồ / đập chứa / ao)
    if any(k in mn for k in ("water", "lake", "reservoir", "pond", "pool", "tailrace")) and not any(
        k in mn for k in ("waterfall", "foam", "curtain", "stream", "river", "canal", "floodlight")
    ):
        if sy < 2.2:
            return "FLAT_LAKE"

    # 2. Các dải liên tục dài bám địa hình (kiểm tra TRƯỚC bridge/dam để không kéo nhầm đường đèo 4km thành khối cứng!)
    if sp > 100.0 and any(
        k in mn
        for k in (
            "road",
            "highway",
            "ql20",
            "ql27",
            "ql28",
            "dt72",
            "expressway",
            "runway",
            "taxiway",
            "apron",
            "shoulders",
            "markings",
            "median",
            "guardrail",
            "trail",
            "avenue",
            "sidewalk",
            "terrace",
            "orchard",
            "plantation",
            "fairway",
            "green",
            "bunker",
            "rice",
            "field",
            "river",
            "stream",
            "canal",
            "penstock",
            "cliff",
            "retaining",
            "embankment",
            "waterfall",
            "plunge",
            "plazas_gong",
            "stilt",
            "visitorcenter",
            "nightlights",
        )
    ):
        # Nếu là đường đèo / đường bộ / lan can đường trải dài > 250m hoặc mặt đường/sông/ống áp lực -> CONTINUOUS_FOLLOW
        if sp > 250.0 or any(
            k in mn
            for k in (
                "road",
                "highway",
                "ql2",
                "dt7",
                "expressway",
                "runway",
                "taxiway",
                "apron",
                "shoulders",
                "markings",
                "median",
                "river",
                "stream",
                "canal",
                "penstock",
                "terrace",
                "orchard",
                "plantation",
                "fairway",
                "cliff",
                "embankment",
            )
        ):
            if not any(k in mn for k in ("main_earthrockfill_dam", "main_626m_dam", "bridge_dran", "bridge_danhim", "tainter")):
                return "CONTINUOUS_FOLLOW"

    # 3. Cấu kiện cầu / đập / tràn / nhà máy thủy điện cần giữ kết cấu cứng
    if any(
        k in mn
        for k in (
            "dam_",
            "_dam",
            "spillway",
            "tainter",
            "valvehouse",
            "intaketower",
            "bridge",
            "cau",
            "overpass",
            "footbridge",
            "powerhouse",
            "curtainglass",
        )
    ):
        return "BRIDGE_DAM"

    return "DISCRETE_OBJ"


def _build_local_terrain_interpolator(records: list[dict[str, Any]]) -> tuple[cKDTree | None, np.ndarray | None]:
    terr_pts = [r["pos"] for r in records if _is_terrain_mesh(r["mesh_name"]) and len(r["pos"]) > 0]
    if not terr_pts:
        return None, None
    all_t = np.vstack(terr_pts)
    return cKDTree(all_t[:, [0, 2]]), all_t[:, 1].astype(np.float64)


def _sample_local_terrain(
    tree: cKDTree | None, y_vals: np.ndarray | None, xs: np.ndarray, zs: np.ndarray
) -> np.ndarray | None:
    if tree is None or y_vals is None:
        return None
    pts2d = np.column_stack([xs, zs])
    k = min(4, len(y_vals))
    dists, idxs = tree.query(pts2d, k=k)
    if k == 1:
        return y_vals[idxs]
    w = 1.0 / np.maximum(dists, 0.25) ** 2
    return np.sum(w * y_vals[idxs], axis=1) / np.sum(w, axis=1)


def _clamp_group_to_ground(
    sampler: TerrainSurfaceSampler,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    is_bridge_dam: bool = False,
) -> float:
    """Tính `dy` dịch chuyển an toàn sao cho đáy khối bám sát `sampler(cx, cz) - 1.2m` và không làm chìm công trình."""
    cx = 0.5 * (x0 + x1)
    cz = 0.5 * (z0 + z1)
    h = max(0.05, y1 - y0)
    dem_c = sampler.sample(cx, cz)

    span = max(x1 - x0, z1 - z0)
    if span > 10.0:
        sample_xs = np.array([cx, x0, x1, x0, x1], dtype=np.float64)
        sample_zs = np.array([cz, z0, z0, z1, z1], dtype=np.float64)
        dems = sampler.sample_array(sample_xs, sample_zs)
        dem_min = float(dems.min())
        dem_med = float(np.median(dems))
        dem_max = float(dems.max())
    else:
        dem_min = dem_med = dem_max = dem_c

    if is_bridge_dam:
        # Bảo toàn cầu/đập cứng: đáy cắm đất ở vùng thấp, mặt trên nổi rõ trên dem_med
        target_min_y = min(dem_min, dem_c) - 1.2
        min_top_clearance = max(2.0, 0.45 * h)
        if target_min_y + h < dem_med + min_top_clearance:
            target_min_y = (dem_med + min_top_clearance) - h
        # Khống chế để chân không bị hổng lên quá cao so với mặt đất tại tâm
        if target_min_y > dem_c + 1.0 and h >= 6.0:
            target_min_y = min(target_min_y, dem_c + 0.5)
        return target_min_y - y0

    if h >= 4.0:
        # Công trình/cây/cột cao: cắm móng sâu tối đa 1.2m dưới điểm mặt đất, giữ phần thân/mái nổi rõ trên đất
        target_min_y = min(dem_c, dem_min) - 1.2
        if target_min_y < dem_c - 2.2:
            target_min_y = dem_c - 2.0
        min_top_above = max(1.2, 0.40 * h)
        if target_min_y + h < dem_max + min_top_above:
            needed_min = (dem_max + min_top_above) - h
            target_min_y = min(dem_c + 0.5, max(target_min_y, needed_min))
    else:
        # Vật thể thấp (< 4m: xe, bệ đá, hoa, người, thiết bị): không chôn -1.2m làm chìm mất vật thể
        embed = min(0.35, 0.15 * h)
        target_min_y = dem_c - embed
        if target_min_y + h < dem_max + 0.45 * h and span > 10.0:
            target_min_y = min(dem_c + 0.5, (dem_max + 0.45 * h) - h)

    return target_min_y - y0


def process_ring3_file(
    path: pathlib.Path,
    sampler: TerrainSurfaceSampler,
    wi_entry: dict[str, Any] | None,
) -> dict[str, Any]:
    g, bin_bytes = glb_toolkit.read_glb_raw(path)
    records = extract_accessor_pos_and_indices(g, bin_bytes)
    is_local, space_note = is_local_origin_asset(path, records, wi_entry)
    if is_local:
        st = glb_toolkit.validate_glb_file(path)
        return {
            "file": path.name,
            "group": "ring3_districts_ultra",
            "status": "SKIPPED_LOCAL",
            "space_note": space_note,
            "modified": False,
            "errors": 0,
            "validate": st,
        }

    terr_tree, terr_ys = _build_local_terrain_interpolator(records)
    has_images = len(g.get("images", [])) > 0

    # Đánh giá sai lệch ban đầu trên mẫu toàn bộ đỉnh & cụm
    all_pts = np.vstack([r["pos"] for r in records if len(r["pos"]) > 0])
    step_s = max(1, len(all_pts) // 250)
    samp_pts = all_pts[::step_s]
    svals_pre = sampler.sample_array(samp_pts[:, 0], samp_pts[:, 2])
    pre_vdiff = samp_pts[:, 1] - svals_pre
    pre_med_abs_diff = float(np.median(np.abs(pre_vdiff)))
    pre_max_abs_diff = float(np.max(np.abs(pre_vdiff)))

    sub_islands = split_primitive_islands(records)

    # Phân loại thành phần
    terrain_rec_ids = {i for i, r in enumerate(records) if _is_terrain_mesh(r["mesh_name"])}
    flat_lake_isls: list[int] = []
    cont_follow_isls: list[int] = []
    bridge_dam_indices: set[int] = set()
    discrete_indices: set[int] = set()

    for idx_i, isl in enumerate(sub_islands):
        if isl["rec_id"] in terrain_rec_ids:
            continue
        role = _classify_ring3_island(isl)
        if role == "FLAT_LAKE":
            flat_lake_isls.append(idx_i)
        elif role == "CONTINUOUS_FOLLOW":
            cont_follow_isls.append(idx_i)
        elif role == "BRIDGE_DAM":
            bridge_dam_indices.add(idx_i)
        else:
            discrete_indices.add(idx_i)

    # Kiểm tra trước khi sửa xem terrain nội bộ hoặc cụm rời có vượt ngưỡng 2.5m không (idempotent)
    terr_pts_list = [records[rid]["pos"] for rid in terrain_rec_ids if len(records[rid]["pos"]) > 0]
    if terr_pts_list:
        tp_all = np.vstack(terr_pts_list)
        tp_sub = tp_all[:: max(1, len(tp_all) // 200)]
        tp_s = sampler.sample_array(tp_sub[:, 0], tp_sub[:, 2])
        terr_max_diff = float(np.max(np.abs(tp_sub[:, 1] - tp_s)))
    else:
        terr_max_diff = pre_max_abs_diff

    pre_disc_groups = group_nearby_islands(
        sub_islands,
        max_span_merge=MAX_CLUSTER_SPAN_RING3_M,
        pad_xz=1.2,
        pad_y=3.5,
        allowed_indices=discrete_indices,
    )
    pre_outliers = 0
    for members in pre_disc_groups:
        x0 = min(sub_islands[m]["bbox"][0] for m in members)
        x1 = max(sub_islands[m]["bbox"][1] for m in members)
        y0 = min(sub_islands[m]["bbox"][2] for m in members)
        z0 = min(sub_islands[m]["bbox"][4] for m in members)
        z1 = max(sub_islands[m]["bbox"][5] for m in members)
        if max(x1 - x0, z1 - z0) <= 25.0:
            dem = sampler.sample(0.5 * (x0 + x1), 0.5 * (z0 + z1))
            if abs(y0 - dem) > THRESHOLD_M:
                pre_outliers += 1

    need_fix = terr_max_diff > THRESHOLD_M or pre_outliers > 0

    clusters_shifted = 0
    terrain_verts_shifted = 0
    continuous_verts_shifted = 0
    lakes_shifted = 0
    bridge_dam_groups_shifted = 0

    if need_fix:
        # 1. Dịch từng đỉnh địa hình nội bộ `Terrain_*` về khớp `TerrainSurfaceSampler`
        terr_offset = 0.15 if has_images else -0.35
        for rec_id in terrain_rec_ids:
            pos = records[rec_id]["pos"]
            if len(pos) == 0:
                continue
            s_arr = sampler.sample_array(pos[:, 0], pos[:, 2])
            pos[:, 1] = (s_arr + terr_offset).astype(np.float32)
            terrain_verts_shifted += len(pos)

        # 2. Dịch các dải liên tục (đường bộ, sân bay, sông suối, ruộng bậc thang, ống áp lực)
        for idx_i in cont_follow_isls:
            isl = sub_islands[idx_i]
            rec = records[isl["rec_id"]]
            vis = isl["vis"]
            pts = rec["pos"][vis]
            s_arr = sampler.sample_array(pts[:, 0], pts[:, 2])
            t_loc = _sample_local_terrain(terr_tree, terr_ys, pts[:, 0], pts[:, 2])
            mn = isl["mesh_name"].lower()
            if t_loc is not None:
                h_rel = pts[:, 1].astype(np.float64) - t_loc
                # Nếu là dải đường/quảng trường bị lệch bất thường trước đó (> 15m so với mặt terrain mới), khôi phục bám sát mặt đất
                if any(k in mn for k in ("road", "guardrail", "plazas_gong", "highway")):
                    if np.median(np.abs(h_rel)) > 15.0 or np.min(h_rel) < -8.0:
                        default_h = 0.75 if "guardrail" in mn else 0.35
                        h_rel = np.where((h_rel < -3.0) | (h_rel > 12.0), default_h, h_rel)
                if any(k in mn for k in ("water", "river", "stream", "canal")):
                    h_rel = np.maximum(h_rel, 0.12)
                elif any(k in mn for k in ("road", "highway", "ql2", "dt7", "expressway", "runway", "taxiway", "apron", "marking", "plaza")):
                    h_rel = np.maximum(h_rel, 0.08)
                elif "nightlights" in mn and "penstock" not in mn:
                    h_rel = np.maximum(h_rel, 3.5)
                pts[:, 1] = (s_arr + h_rel).astype(np.float32)
            else:
                dy = float(np.median(s_arr - pts[:, 1]))
                pts[:, 1] += np.float32(dy)
            rec["pos"][vis] = pts
            continuous_verts_shifted += len(vis)

        # 3. Mặt hồ phẳng (`FLAT_LAKE`): giữ phẳng ngang theo vùng trũng lòng hồ trên DEM
        for idx_i in flat_lake_isls:
            isl = sub_islands[idx_i]
            rec = records[isl["rec_id"]]
            vis = isl["vis"]
            pts = rec["pos"][vis]
            s_arr = sampler.sample_array(pts[:, 0], pts[:, 2])
            target_lake_y = float(np.percentile(s_arr, 25)) + 0.25
            dy = target_lake_y - float(np.median(pts[:, 1]))
            pts[:, 1] += np.float32(dy)
            rec["pos"][vis] = pts
            lakes_shifted += 1

        # 4. Cầu & Đập (`BRIDGE_DAM`): gộp chặt theo không gian 3D để bảo toàn kết cấu cầu/đập cứng
        bd_groups = group_nearby_islands(
            sub_islands,
            max_span_merge=800.0,
            pad_xz=2.0,
            pad_y=35.0,
            allowed_indices=bridge_dam_indices,
        )
        for members in bd_groups:
            x0 = min(sub_islands[m]["bbox"][0] for m in members)
            x1 = max(sub_islands[m]["bbox"][1] for m in members)
            y0 = min(sub_islands[m]["bbox"][2] for m in members)
            y1 = max(sub_islands[m]["bbox"][3] for m in members)
            z0 = min(sub_islands[m]["bbox"][4] for m in members)
            z1 = max(sub_islands[m]["bbox"][5] for m in members)

            pts_grp = np.vstack([records[sub_islands[m]["rec_id"]]["pos"][sub_islands[m]["vis"]] for m in members])
            s_grp = sampler.sample_array(pts_grp[:, 0], pts_grp[:, 2])
            dem_p10 = float(np.percentile(s_grp, 10))
            dem_med = float(np.median(s_grp))
            dem_p90 = float(np.percentile(s_grp, 90))
            h_obj = max(0.5, y1 - y0)
            is_bridge_like = any("bridge" in sub_islands[m]["mesh_name"].lower() or "cau" in sub_islands[m]["mesh_name"].lower() for m in members)

            if is_bridge_like and (dem_p90 - dem_p10 > 20.0):
                # Cầu bắc qua khe sâu: neo theo cao độ hai bên bờ (dem_med..dem_p90) để không kéo sập cầu xuống lòng khe
                target_min_y = dem_med - min(2.0, 0.3 * h_obj)
                if target_min_y + h_obj < dem_med + 2.0:
                    target_min_y = (dem_med + 2.0) - h_obj
            else:
                target_min_y = dem_p10 - 1.2
                min_top = max(2.2, 0.45 * h_obj)
                if target_min_y + h_obj < dem_med + min_top:
                    target_min_y = (dem_med + min_top) - h_obj
                if target_min_y > dem_med + 0.8 and h_obj >= 6.0:
                    target_min_y = min(target_min_y, dem_med + 0.5)

            dy = target_min_y - y0
            for m in members:
                isl = sub_islands[m]
                records[isl["rec_id"]]["pos"][isl["vis"], 1] += np.float32(dy)
            bridge_dam_groups_shifted += 1

        # 5. Toàn bộ các cụm công trình, nhà cửa, tượng, cây cối, cột đèn, máy bay rời
        disc_groups = group_nearby_islands(
            sub_islands,
            max_span_merge=MAX_CLUSTER_SPAN_RING3_M,
            pad_xz=1.2,
            pad_y=3.5,
            allowed_indices=discrete_indices,
        )
        for members in disc_groups:
            x0 = min(sub_islands[m]["bbox"][0] for m in members)
            x1 = max(sub_islands[m]["bbox"][1] for m in members)
            y0 = min(sub_islands[m]["bbox"][2] for m in members)
            y1 = max(sub_islands[m]["bbox"][3] for m in members)
            z0 = min(sub_islands[m]["bbox"][4] for m in members)
            z1 = max(sub_islands[m]["bbox"][5] for m in members)
            dy = _clamp_group_to_ground(sampler, x0, x1, y0, y1, z0, z1, is_bridge_dam=False)
            for m in members:
                isl = sub_islands[m]
                records[isl["rec_id"]]["pos"][isl["vis"], 1] += np.float32(dy)
            clusters_shifted += 1

        write_updated_positions(path, g, bin_bytes, records)

    # Kiểm định sau khi sửa
    st = glb_toolkit.validate_glb_file(path)
    g2, b2 = glb_toolkit.read_glb_raw(path)
    rec2 = extract_accessor_pos_and_indices(g2, b2)
    all_pts2 = np.vstack([r["pos"] for r in rec2 if len(r["pos"]) > 0])
    samp2 = all_pts2[:: max(1, len(all_pts2) // 250)]
    svals_post = sampler.sample_array(samp2[:, 0], samp2[:, 2])
    post_vdiff = samp2[:, 1] - svals_post

    # Kiểm tra riêng các cụm rời sau khi sửa để chắc chắn 0 cụm lệch > 2.5m và 0 cụm chìm
    sub2 = split_primitive_islands(rec2)
    disc2_idx = {
        idx_i
        for idx_i, isl in enumerate(sub2)
        if not _is_terrain_mesh(isl["mesh_name"]) and _classify_ring3_island(isl) == "DISCRETE_OBJ"
    }
    disc2_groups = group_nearby_islands(
        sub2, max_span_merge=MAX_CLUSTER_SPAN_RING3_M, pad_xz=1.2, pad_y=3.5, allowed_indices=disc2_idx
    )
    post_outliers = 0
    post_sunk = 0
    for members in disc2_groups:
        x0 = min(sub2[m]["bbox"][0] for m in members)
        x1 = max(sub2[m]["bbox"][1] for m in members)
        y0 = min(sub2[m]["bbox"][2] for m in members)
        y1 = max(sub2[m]["bbox"][3] for m in members)
        z0 = min(sub2[m]["bbox"][4] for m in members)
        z1 = max(sub2[m]["bbox"][5] for m in members)
        cx, cz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
        dem = sampler.sample(cx, cz)
        if abs(y0 - dem) > THRESHOLD_M and max(x1 - x0, z1 - z0) <= 25.0:
            post_outliers += 1
        if y1 < dem - 0.1:
            post_sunk += 1

    return {
        "file": path.name,
        "group": "ring3_districts_ultra",
        "status": "RECLAMPED" if need_fix else "OK_NO_CHANGE",
        "space_note": space_note,
        "modified": bool(need_fix),
        "pre_med_abs_diff_m": round(pre_med_abs_diff, 3),
        "pre_max_abs_diff_m": round(pre_max_abs_diff, 3),
        "post_med_diff_m": round(float(np.median(post_vdiff)), 3),
        "post_discrete_groups": len(disc2_groups),
        "post_discrete_outliers_gt_2_5m": post_outliers,
        "post_discrete_sunk": post_sunk,
        "terrain_verts_shifted": terrain_verts_shifted,
        "continuous_verts_shifted": continuous_verts_shifted,
        "lakes_shifted": lakes_shifted,
        "bridge_dam_groups_shifted": bridge_dam_groups_shifted,
        "discrete_clusters_shifted": clusters_shifted,
        "errors": 0 if (post_outliers == 0 and post_sunk == 0) else 1,
        "validate": st,
    }


# ==============================================================================
# XỬ LÝ TỐI ƯU CHO 30 TỆP URBAN LIFE PROPS
# ==============================================================================
class WaterAndRoadContext:
    """Ngữ cảnh mặt hồ (Hồ Xuân Hương, Hồ Tuyền Lâm) & mạng đường lõi T_E00_N00 để tránh làm chìm prop trên cầu/bờ kè."""

    def __init__(self) -> None:
        self.hxh_tris, self.hxh_y = self._load_water_tris(ASSETS_DIR / "water_bodies" / "water_ho_xuan_huong.glb")
        self.tl_tris, self.tl_y = self._load_water_tris(ASSETS_DIR / "water_bodies" / "water_ho_tuyen_lam.glb")
        self.prom_pts, self.prom_tree = self._load_mesh_tree(
            ASSETS_DIR / "water_bodies" / "water_ho_xuan_huong.glb", ("promenade", "coping", "embankment")
        )
        self.road_pts, self.road_tree = self._load_mesh_tree(
            ASSETS_DIR / "osm_true_roads_hydro" / "osm_real_roads_T_E00_N00.glb", None
        )

    @staticmethod
    def _load_water_tris(path: pathlib.Path) -> tuple[np.ndarray, float]:
        if not path.exists():
            return np.empty((0, 3, 2), dtype=np.float32), 0.0
        g, b = glb_toolkit.read_glb_raw(path)
        tris_xz, ys = [], []
        for m in g.get("meshes", []):
            if "surface" not in m.get("name", "").lower():
                continue
            for pr in m.get("primitives", []):
                pa = g["accessors"][pr["attributes"]["POSITION"]]
                pbv = g["bufferViews"][pa["bufferView"]]
                off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
                pos = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=off).reshape(-1, 3)
                ia = g["accessors"][pr["indices"]]
                ibv = g["bufferViews"][ia["bufferView"]]
                ioff = ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
                dt = "<u4" if ia["componentType"] == 5125 else "<u2"
                idx = np.frombuffer(b, dtype=dt, count=ia["count"], offset=ioff).reshape(-1, 3)
                tris_xz.append(pos[idx][:, :, [0, 2]])
                ys.append(float(np.median(pos[:, 1])))
        if not tris_xz:
            return np.empty((0, 3, 2), dtype=np.float32), 0.0
        return np.vstack(tris_xz), float(np.median(ys))

    @staticmethod
    def _load_mesh_tree(path: pathlib.Path, name_filters: tuple[str, ...] | None, min_y_filter: float | None = None):
        if not path.exists():
            return np.empty((0, 3), dtype=np.float32), None
        g, b = glb_toolkit.read_glb_raw(path)
        pts_list = []
        for m in g.get("meshes", []):
            mn = m.get("name", "").lower()
            if name_filters and not any(k in mn for k in name_filters):
                continue
            for pr in m.get("primitives", []):
                pa = g["accessors"][pr["attributes"]["POSITION"]]
                pbv = g["bufferViews"][pa["bufferView"]]
                off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
                pts_list.append(np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=off).reshape(-1, 3))
        if not pts_list:
            return np.empty((0, 3), dtype=np.float32), None
        arr = np.vstack(pts_list)
        if min_y_filter is not None:
            sub = arr[arr[:, 1] >= min_y_filter]
            if len(sub) > 0:
                arr = sub
        return arr, cKDTree(arr[:, [0, 2]])

    @staticmethod
    def point_in_tris(x: float, z: float, tris: np.ndarray) -> bool:
        if len(tris) == 0:
            return False
        a = tris[:, 0, :]
        b = tris[:, 1, :]
        c = tris[:, 2, :]
        v0 = c - a
        v1 = b - a
        v2 = np.array([x, z], dtype=np.float32) - a
        d00 = np.einsum("ij,ij->i", v0, v0)
        d01 = np.einsum("ij,ij->i", v0, v1)
        d02 = np.einsum("ij,ij->i", v0, v2)
        d11 = np.einsum("ij,ij->i", v1, v1)
        d12 = np.einsum("ij,ij->i", v1, v2)
        den = d00 * d11 - d01 * d01
        ok = np.abs(den) > 1e-8
        inv = np.zeros_like(den)
        inv[ok] = 1.0 / den[ok]
        u = (d11 * d02 - d01 * d12) * inv
        v = (d00 * d12 - d01 * d02) * inv
        return bool(np.any(ok & (u >= -1e-3) & (v >= -1e-3) & (u + v <= 1.001)))


def _eval_slope_aware_bottom_diff(
    sampler: TerrainSurfaceSampler, pts: np.ndarray
) -> float:
    """Đo độ lệch đáy theo từng ô lưới 8m x 8m để bỏ qua cọc móng cắm sâu và sàn vươn dốc."""
    cx_min, cz_min = float(pts[:, 0].min()), float(pts[:, 2].min())
    cell = 8.0
    ix = np.floor((pts[:, 0] - cx_min) / cell).astype(np.int64)
    iz = np.floor((pts[:, 2] - cz_min) / cell).astype(np.int64)
    cell_min: dict[tuple[int, int], tuple[float, float, float]] = {}
    for k in range(len(pts)):
        key = (int(ix[k]), int(iz[k]))
        y = float(pts[k, 1])
        cur = cell_min.get(key)
        if cur is None or y < cur[1]:
            cell_min[key] = (float(pts[k, 0]), y, float(pts[k, 2]))
    if not cell_min:
        return 0.0
    arr = np.array(list(cell_min.values()), dtype=np.float64)
    dem_vals = sampler.sample_array(arr[:, 0], arr[:, 2])
    diffs = arr[:, 1] - dem_vals
    p15 = float(np.percentile(diffs, 15))
    p50 = float(np.percentile(diffs, 50))
    p75 = float(np.percentile(diffs, 75))
    # Nếu một đầu chân sàn chạm đất (p15 <= 2.5m) và không bị chìm toàn khối (p75 >= -2.5m) -> bảo toàn công trình dốc
    if p15 <= THRESHOLD_M and p75 >= -THRESHOLD_M:
        return 0.0
    return p50


def process_urban_prop_file(
    path: pathlib.Path,
    sampler: TerrainSurfaceSampler,
    ctx: WaterAndRoadContext,
    wi_entry: dict[str, Any] | None,
) -> dict[str, Any]:
    g, bin_bytes = glb_toolkit.read_glb_raw(path)
    records = extract_accessor_pos_and_indices(g, bin_bytes)
    is_local, space_note = is_local_origin_asset(path, records, wi_entry)
    if is_local:
        st = glb_toolkit.validate_glb_file(path)
        return {
            "file": path.name,
            "group": "urban_life_props",
            "status": "SKIPPED_LOCAL",
            "space_note": space_note,
            "modified": False,
            "errors": 0,
            "validate": st,
        }

    is_water_asset = any(k in path.name.lower() for k in ("swan_boats", "floating_floral"))
    sub_islands = split_primitive_islands(records)
    groups = group_nearby_islands(
        sub_islands,
        max_span_merge=MAX_CLUSTER_SPAN_URBAN_M,
        pad_xz=1.2,
        pad_y=3.0,
    )

    shifted_clusters = 0
    water_reclamped = 0
    land_reclamped = 0
    preserved_bridge_prom = 0
    preserved_slope = 0
    actions_log: list[str] = []

    for members in groups:
        x0 = min(sub_islands[m]["bbox"][0] for m in members)
        x1 = max(sub_islands[m]["bbox"][1] for m in members)
        y0 = min(sub_islands[m]["bbox"][2] for m in members)
        y1 = max(sub_islands[m]["bbox"][3] for m in members)
        z0 = min(sub_islands[m]["bbox"][4] for m in members)
        z1 = max(sub_islands[m]["bbox"][5] for m in members)
        cx, cz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
        span = max(x1 - x0, z1 - z0)
        h = max(0.05, y1 - y0)
        dem_c = sampler.sample(cx, cz)

        # 1. Tài sản mặt nước (thuyền vịt / thuyền gỗ / đảo hoa nổi)
        if is_water_asset:
            in_hxh = ctx.point_in_tris(cx, cz, ctx.hxh_tris)
            in_tl = ctx.point_in_tris(cx, cz, ctx.tl_tris)
            if in_hxh and dem_c < 0.5:
                target_y = 0.08
                if abs(y0 - target_y) > 0.35:
                    dy = target_y - y0
                    for m in members:
                        isl = sub_islands[m]
                        records[isl["rec_id"]]["pos"][isl["vis"], 1] += np.float32(dy)
                    shifted_clusters += 1
                    water_reclamped += 1
                    actions_log.append(f"HXH_WATER ({cx:.1f},{cz:.1f}) {y0:.2f}->{target_y:.2f}")
                continue
            if in_tl and dem_c < -95.0:
                target_y = ctx.tl_y + 0.08
                if abs(y0 - target_y) > 1.2:
                    dy = target_y - y0
                    for m in members:
                        isl = sub_islands[m]
                        records[isl["rec_id"]]["pos"][isl["vis"], 1] += np.float32(dy)
                    shifted_clusters += 1
                    water_reclamped += 1
                    actions_log.append(f"TL_WATER ({cx:.1f},{cz:.1f}) {y0:.2f}->{target_y:.2f}")
                continue
            # Mép nước ngay sát Hồ Xuân Hương (vd hoa đăng nổi lơ lửng ngay rìa nước, nhưng không nằm trên mặt đường ven hồ)
            if ctx.prom_tree is not None and abs(cx) < 1200 and abs(cz) < 1000 and dem_c < -0.5:
                on_road = False
                if ctx.road_tree is not None:
                    dr, ir = ctx.road_tree.query([cx, cz])
                    ry = float(ctx.road_pts[ir, 1])
                    if dr <= 6.0 and ry >= 0.0 and abs(y0 - ry) <= 0.8:
                        on_road = True
                if not on_road:
                    dp, ip = ctx.prom_tree.query([cx, cz])
                    if dp < 5.0 and any(
                        k in sub_islands[m_idx]["mesh_name"].lower()
                        for m_idx in members
                        for k in ("topiary", "water_lantern", "pontoon")
                    ):
                        target_y = 0.08
                        if abs(y0 - target_y) > 0.35:
                            dy = target_y - y0
                            for m in members:
                                isl = sub_islands[m]
                                records[isl["rec_id"]]["pos"][isl["vis"], 1] += np.float32(dy)
                            shifted_clusters += 1
                            water_reclamped += 1
                            actions_log.append(f"HXH_EDGE_WATER ({cx:.1f},{cz:.1f}) {y0:.2f}->{target_y:.2f}")
                        continue

        # 2. Cụm trải rộng trên sườn dốc (`span > 25m`) -> kiểm tra theo ô lưới đáy 8m x 8m
        if span > 25.0:
            pts_grp = np.vstack([records[sub_islands[m]["rec_id"]]["pos"][sub_islands[m]["vis"]] for m in members])
            bdiff = _eval_slope_aware_bottom_diff(sampler, pts_grp)
            if abs(bdiff) <= THRESHOLD_M:
                preserved_slope += 1
                continue
            dy = -bdiff - (0.3 if h >= 4.0 else 0.1)
            for m in members:
                isl = sub_islands[m]
                records[isl["rec_id"]]["pos"][isl["vis"], 1] += np.float32(dy)
            shifted_clusters += 1
            land_reclamped += 1
            actions_log.append(f"SLOPE_CLUSTER ({cx:.1f},{cz:.1f}) span={span:.1f}m bdiff={bdiff:.2f}")
            continue

        # 3. Bảo vệ cụm đặt trên Cầu Ông Đạo, mặt đường nhựa lõi T_E00_N00 hoặc bờ kè Hồ Xuân Hương
        if abs(cx) < 1200.0 and abs(cz) < 1000.0 and dem_c < 0.2:
            on_road_or_prom = False
            if ctx.road_tree is not None:
                dr, ir = ctx.road_tree.query([cx, cz])
                ry = float(ctx.road_pts[ir, 1])
                if dr <= 16.0 and ry >= -0.5 and abs(y0 - ry) <= 2.5:
                    on_road_or_prom = True
            if not on_road_or_prom and ctx.prom_tree is not None:
                dp, ip = ctx.prom_tree.query([cx, cz])
                if dp <= 15.0 and 0.25 <= y0 <= 1.6:
                    on_road_or_prom = True
            if on_road_or_prom:
                preserved_bridge_prom += 1
                continue

        # 4. Cụm rời thông thường có sai lệch > 2.5m so với mặt đất
        if abs(y0 - dem_c) > THRESHOLD_M:
            dy = _clamp_group_to_ground(sampler, x0, x1, y0, y1, z0, z1, is_bridge_dam=False)
            for m in members:
                isl = sub_islands[m]
                records[isl["rec_id"]]["pos"][isl["vis"], 1] += np.float32(dy)
            shifted_clusters += 1
            land_reclamped += 1
            actions_log.append(
                f"GROUND ({cx:.1f},{cz:.1f}) y0={y0:.2f}->dem={dem_c:.2f} dy={dy:.2f} [{sub_islands[members[0]]['mesh_name'][:24]}]"
            )

    modified = shifted_clusters > 0
    if modified:
        write_updated_positions(path, g, bin_bytes, records)

    st = glb_toolkit.validate_glb_file(path)
    return {
        "file": path.name,
        "group": "urban_life_props",
        "status": "RECLAMPED" if modified else "OK_NO_CHANGE",
        "space_note": space_note,
        "modified": modified,
        "total_clusters": len(groups),
        "shifted_clusters": shifted_clusters,
        "water_reclamped": water_reclamped,
        "land_reclamped": land_reclamped,
        "preserved_bridge_promenade": preserved_bridge_prom,
        "preserved_slope_clusters": preserved_slope,
        "actions_sample": actions_log[:12],
        "errors": 0,
        "validate": st,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Kiểm toán & căn chỉnh 20 tệp ring3_districts_ultra và 30 tệp urban_life_props."
    )
    parser.add_argument("--report", type=pathlib.Path, default=DEFAULT_REPORT_PATH)
    args = parser.parse_args()

    t0 = time.time()
    print("[INIT] Nạp TerrainSurfaceSampler & ngữ cảnh mặt nước/đường HXH...", flush=True)
    sampler = TerrainSurfaceSampler()
    ctx = WaterAndRoadContext()
    wi_map = load_world_index_map()

    ring3_files = sorted(RING3_DIR.glob("*.glb"))
    urban_files = sorted(URBAN_DIR.glob("*.glb"))
    print(f"[AUDIT] Phát hiện {len(ring3_files)} tệp ring3_districts_ultra và {len(urban_files)} tệp urban_life_props.", flush=True)

    results: list[dict[str, Any]] = []
    errors = 0

    print("\n=== 1. KIỂM TOÁN & CĂN CHỈNH 20 TỆP RING3 ===", flush=True)
    for p in ring3_files:
        try:
            wi_ent = wi_map.get(p.name) or wi_map.get(p.stem)
            res = process_ring3_file(p, sampler, wi_ent)
            results.append(res)
            errors += int(res.get("errors", 0))
            print(
                f"  [{res['status']:13s}] {p.name:68s} | pre_med={res.get('pre_med_abs_diff_m',0):6.1f}m -> post_med={res.get('post_med_diff_m',0):5.2f}m | disc_out={res.get('post_discrete_outliers_gt_2_5m',0)} sunk={res.get('post_discrete_sunk',0)}",
                flush=True,
            )
        except Exception as exc:
            errors += 1
            results.append({"file": p.name, "group": "ring3_districts_ultra", "status": "ERROR", "error": str(exc), "errors": 1})
            print(f"  [ERROR] {p.name}: {exc}", flush=True)

    print("\n=== 2. KIỂM TOÁN & CĂN CHỈNH 30 TỆP URBAN LIFE PROPS ===", flush=True)
    for p in urban_files:
        try:
            wi_ent = wi_map.get(p.name) or wi_map.get(p.stem)
            res = process_urban_prop_file(p, sampler, ctx, wi_ent)
            results.append(res)
            errors += int(res.get("errors", 0))
            print(
                f"  [{res['status']:13s}] {p.name:68s} | clusters={res.get('total_clusters',0):3d} shifted={res.get('shifted_clusters',0):2d} (water={res.get('water_reclamped',0)}, land={res.get('land_reclamped',0)})",
                flush=True,
            )
        except Exception as exc:
            errors += 1
            results.append({"file": p.name, "group": "urban_life_props", "status": "ERROR", "error": str(exc), "errors": 1})
            print(f"  [ERROR] {p.name}: {exc}", flush=True)

    modified_files = [r["file"] for r in results if r.get("modified")]
    skipped_local = [r["file"] for r in results if r.get("status") == "SKIPPED_LOCAL"]
    ok_no_change = [r["file"] for r in results if r.get("status") == "OK_NO_CHANGE"]

    report_payload = {
        "shard": "shard_05",
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "elapsed_seconds": round(time.time() - t0, 2),
        "threshold_m": THRESHOLD_M,
        "total_checked": len(results),
        "ring3_count": len(ring3_files),
        "urban_props_count": len(urban_files),
        "modified_count": len(modified_files),
        "ok_no_change_count": len(ok_no_change),
        "skipped_local_count": len(skipped_local),
        "errors": errors,
        "checked_files": [r["file"] for r in results],
        "modified_files": modified_files,
        "ok_no_change_files": ok_no_change,
        "skipped_local_files": skipped_local,
        "details": results,
    }

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(report_payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"\n[DONE] Checked={len(results)} (Ring3={len(ring3_files)}, Urban={len(urban_files)}) | Modified={len(modified_files)} | Errors={errors} | Report={args.report} ({time.time()-t0:.1f}s)",
        flush=True,
    )
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
