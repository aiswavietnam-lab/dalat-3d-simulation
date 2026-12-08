#!/usr/bin/env python3
"""
upgrade_roads_v24_worker.py — Worker dựng hạ tầng 33 ô đường phố PBR Đà Lạt 3D (v2.4)
- Mở rộng 25 -> 33 ô đường bộ (9 RING_0 + 16 RING_1 + 8 ô cửa ngõ)
- Dựng GLB đường 9 vật liệu: Nhựa đường (arterial/local), Vỉa hè Terrazzo, Bó vỉa Đá granite,
  Bó vỉa sơn Đỏ–Trắng tại nút giao, Dốc hạ vỉa, Dải phân cách giữa (>= 13.5m), Vạch tim đôi vàng,
  Vạch phân làn đứt trắng, Vạch biên trắng, Vạch ngựa vằn 2 đầu nút giao, Vạch dừng, Gờ giảm tốc, Taluy đá
- Xuất tệp sidecar JSON chứa 8 lớp tiện ích vỉa hè & cây xanh sạch va chạm nhà/hồ/lòng đường:
  lamps, tree_pits, street_trees, flower_planters, benches, traffic_signals, traffic_signs, guardrails, bollards, extra_routes
"""

from __future__ import annotations

import os

for _env_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_env_k, "1")

import argparse
import collections
import datetime
import io
import json
import math
import pathlib
import sys
import time
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24  # noqa: E402
import rebuild_real_dalat_core as core  # noqa: E402
import upgrade_residential_buildings_v22 as v22  # noqa: E402
import upgrade_roads_traffic_props as ur  # noqa: E402

ROADS_DIR = v24.ROADS_DIR


def _make_curb_redwhite_png() -> bytes:
    """Tạo texture tuần hoàn 128x32 PNG kẻ sọc Đỏ–Trắng cảnh báo nút giao (chu kỳ = 1.0m)."""
    im = Image.new("RGB", (128, 32), (242, 240, 234))
    dr = ImageDraw.Draw(im)
    dr.rectangle([0, 0, 63, 31], fill=(214, 34, 34))
    # Vệt dơ nhẹ sát chân bó vỉa
    dr.rectangle([0, 26, 127, 31], fill=(95, 85, 80))
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _build_road_materials_and_images() -> tuple[list[dict[str, Any]], list[tuple[bytes, str]]]:
    base_imgs = ur.build_embedded_road_textures()
    curb_rw_png = _make_curb_redwhite_png()
    images = list(base_imgs) + [(curb_rw_png, "image/png")]
    rw_tex_idx = len(images) - 1

    materials = [
        {
            "name": "Mat_Asphalt_HotMix_Arterial",
            "pbrMetallicRoughness": {"baseColorFactor": [0.92, 0.94, 0.98, 1.0], "baseColorTexture": {"index": 0}, "metallicFactor": 0.04, "roughnessFactor": 0.78},
        },
        {
            "name": "Mat_Asphalt_Hillside_Street",
            "pbrMetallicRoughness": {"baseColorFactor": [0.98, 0.98, 1.0, 1.0], "baseColorTexture": {"index": 0}, "metallicFactor": 0.03, "roughnessFactor": 0.85},
        },
        {
            "name": "Mat_Granite_Curbstone",
            "pbrMetallicRoughness": {"baseColorFactor": [0.76, 0.78, 0.82, 1.0], "baseColorTexture": {"index": 6}, "metallicFactor": 0.06, "roughnessFactor": 0.74},
        },
        {
            "name": "Mat_Sidewalk_Terrazzo_Paver",
            "pbrMetallicRoughness": {"baseColorFactor": [0.80, 0.78, 0.75, 1.0], "baseColorTexture": {"index": 2}, "metallicFactor": 0.04, "roughnessFactor": 0.82},
        },
        {
            "name": "Mat_Dalat_SplitGranite_Taluy",
            "pbrMetallicRoughness": {"baseColorFactor": [0.85, 0.86, 0.88, 1.0], "baseColorTexture": {"index": 4}, "metallicFactor": 0.04, "roughnessFactor": 0.90},
        },
        {
            "name": "Mat_Thermoplastic_Yellow",
            "pbrMetallicRoughness": {"baseColorFactor": [0.98, 0.70, 0.06, 1.0], "metallicFactor": 0.04, "roughnessFactor": 0.45},
        },
        {
            "name": "Mat_Thermoplastic_White",
            "pbrMetallicRoughness": {"baseColorFactor": [0.94, 0.96, 0.98, 1.0], "metallicFactor": 0.04, "roughnessFactor": 0.45},
        },
        {
            "name": "Mat_Bridge_Concrete_Deck",
            "pbrMetallicRoughness": {"baseColorFactor": [0.78, 0.80, 0.83, 1.0], "baseColorTexture": {"index": 6}, "metallicFactor": 0.05, "roughnessFactor": 0.80},
        },
        {
            "name": "Mat_Curb_RedWhite_Warning",
            "pbrMetallicRoughness": {"baseColorFactor": [1.0, 1.0, 1.0, 1.0], "baseColorTexture": {"index": rw_tex_idx}, "metallicFactor": 0.05, "roughnessFactor": 0.68},
        },
    ]
    return materials, images


def _build_forbidden_mask(
    tid: str,
    min_x: float,
    min_z: float,
    water_records: list[dict[str, Any]],
    forbidden_boxes: list[tuple[float, float, float, float]],
) -> np.ndarray:
    """Tạo mặt nạ 2000x2000 (1m/px) chỉ đánh dấu lòng hồ nước, công trình biểu tượng & nhà dân (KHÔNG che vỉa hè)."""
    import glb_toolkit
    occ = Image.new("L", (2000, 2000), 0)
    dr = ImageDraw.Draw(occ)
    max_x, max_z = min_x + 2000.0, min_z + 2000.0

    # 1. Raster trực tiếp từng tam giác mặt nước giao với ô hiện tại
    for wrec in water_records:
        bx0, bx1, bz0, bz1 = wrec["bbox"]
        if bx1 < min_x - 5 or bx0 > max_x + 5 or bz1 < min_z - 5 or bz0 > max_z + 5:
            continue
        try:
            wg, wb = glb_toolkit.read_glb_raw(pathlib.Path(wrec["path"]))
            for wm in wg.get("meshes", []):
                for pr in wm.get("primitives", []):
                    pa = wg["accessors"][pr["attributes"]["POSITION"]]
                    pbv = wg["bufferViews"][pa["bufferView"]]
                    pos = np.frombuffer(wb, dtype="<f4", count=pa["count"] * 3, offset=pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)).reshape(-1, 3)
                    ia = wg["accessors"][pr["indices"]]
                    ibv = wg["bufferViews"][ia["bufferView"]]
                    dt = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[ia["componentType"]]
                    idx = np.frombuffer(wb, dtype=dt, count=ia["count"], offset=ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)).reshape(-1, 3)
                    for a, b, c in idx:
                        p0, p1, p2 = pos[a], pos[b], pos[c]
                        if max(p0[0], p1[0], p2[0]) < min_x or min(p0[0], p1[0], p2[0]) > max_x:
                            continue
                        if max(p0[2], p1[2], p2[2]) < min_z or min(p0[2], p1[2], p2[2]) > max_z:
                            continue
                        dr.polygon([(float(p0[0]) - min_x, float(p0[2]) - min_z), (float(p1[0]) - min_x, float(p1[2]) - min_z), (float(p2[0]) - min_x, float(p2[2]) - min_z)], fill=255)
        except Exception:
            pass

    # 2. Đánh dấu các công trình biểu tượng/biệt thự kích thước vừa (< 140m để không nuốt cả công viên & sân golf)
    for bx0, bx1, bz0, bz1 in forbidden_boxes:
        if (bx1 - bx0) > 140.0 or (bz1 - bz0) > 140.0:
            continue
        if bx1 < min_x or bx0 > max_x or bz1 < min_z or bz0 > max_z:
            continue
        dr.rectangle([bx0 - min_x, bz0 - min_z, bx1 - min_x, bz1 - min_z], fill=255)

    # 3. Đánh dấu footprint nhà dân hiện có trong ô (đệm 0.3m giữ nguyên vỉa hè)
    from upgrade_residential_v23_worker import extract_houses_and_greenhouses_from_bytes

    for q in ("Q1", "Q2", "Q3", "Q4"):
        bp = v24.OSM_BLDG_DIR / f"osm_buildings_{tid}_{q}.glb"
        if bp.exists():
            try:
                hs, _ = extract_houses_and_greenhouses_from_bytes(bp.read_bytes())
                for h in hs:
                    ca, sa = math.cos(h["angle"]), math.sin(h["angle"])
                    hw, hd = 0.5 * h["w"] + 0.3, 0.5 * h["d"] + 0.3
                    pts = [((h["cx"] + su * ca - sv * sa) - min_x, (h["cz"] + su * sa + sv * ca) - min_z) for su, sv in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))]
                    dr.polygon(pts, fill=255)
            except Exception:
                pass
    bt_p = v24.LEGACY_BT_DIR / f"buildings_{tid}.glb"
    if bt_p.exists():
        try:
            hs, _ = extract_houses_and_greenhouses_from_bytes(bt_p.read_bytes())
            for h in hs:
                ca, sa = math.cos(h["angle"]), math.sin(h["angle"])
                hw, hd = 0.5 * h["w"] + 0.3, 0.5 * h["d"] + 0.3
                pts = [((h["cx"] + su * ca - sv * sa) - min_x, (h["cz"] + su * sa + sv * ca) - min_z) for su, sv in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))]
                dr.polygon(pts, fill=255)
        except Exception:
            pass
    return np.asarray(occ) > 127


def _rasterize_road_asphalt_mask(roads: list[dict[str, Any]], min_x: float, min_z: float) -> np.ndarray:
    """Vẽ mặt nạ đúng bề rộng lòng đường nhựa để tránh đặt cây/ghế rơi xuống mặt đường."""
    im = Image.new("L", (2000, 2000), 0)
    dr = ImageDraw.Draw(im)
    for r in roads:
        hw_key = r.get("highway", "residential")
        spec = core.ROAD_CLASS_SPECS.get(hw_key, core.ROAD_CLASS_SPECS["residential"])
        w_m = float(spec[1])
        if r.get("lanes", 0) >= 4 and w_m < 13.5:
            w_m = 14.0
        w_px = max(2, int(round(w_m - 0.3)))
        pts_px = [(float(px) - min_x, float(-py) - min_z) for px, py in r["pts"]]
        if len(pts_px) >= 2:
            dr.line(pts_px, fill=255, width=w_px)
    return np.asarray(im) > 127


def _is_clear_prop(x_gltf: float, z_gltf: float, min_x: float, min_z: float, forbid_mask: np.ndarray, road_mask: np.ndarray | None = None, margin: int = 1) -> bool:
    px = int(round(x_gltf - min_x))
    pz = int(round(z_gltf - min_z))
    if px < margin or px >= 2000 - margin or pz < margin or pz >= 2000 - margin:
        return False
    sub_f = forbid_mask[pz - margin : pz + margin + 1, px - margin : px + margin + 1]
    if np.any(sub_f):
        return False
    if road_mask is not None and road_mask[pz, px]:
        return False
    return True


def _split_clipped_polylines(pts_2d: list[Any], xmin: float, xmax: float, ymin: float, ymax: float, pad: float = 22.0) -> list[list[tuple[float, float]]]:
    """Cắt đường dài thành các đoạn con nằm gọn trong phạm vi ô (+pad m) để không chồng chéo sang ô khác."""
    chunks: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    bx0, bx1, by0, by1 = xmin - pad, xmax + pad, ymin - pad, ymax + pad
    for i, pt in enumerate(pts_2d):
        x, y = float(pt[0]), float(pt[1])
        inside = (bx0 <= x <= bx1) and (by0 <= y <= by1)
        if inside:
            if not cur and i > 0:
                cur.append((float(pts_2d[i - 1][0]), float(pts_2d[i - 1][1])))
            cur.append((x, y))
        else:
            if cur:
                cur.append((x, y))
                if len(cur) >= 2:
                    chunks.append(cur)
                cur = []
    if len(cur) >= 2:
        chunks.append(cur)
    return chunks


def _add_flat_quad_xz(batch: core.MeshBatcher, cx: float, y: float, cy_n: float, ux_n: float, uy_n: float, len_u: float, wid_v: float) -> None:
    """Đặt mặt phẳng ngang theo hệ (x_east, y_local, y_north), đảm bảo winding hướng lên +Y trong glTF."""
    rx_n, ry_n = uy_n, -ux_n
    hu, hv = 0.5 * len_u, 0.5 * wid_v
    p00 = (cx - hu * ux_n - hv * rx_n, y, -(cy_n - hu * uy_n - hv * ry_n))
    p10 = (cx + hu * ux_n - hv * rx_n, y, -(cy_n + hu * uy_n - hv * ry_n))
    p11 = (cx + hu * ux_n + hv * rx_n, y, -(cy_n + hu * uy_n + hv * ry_n))
    p01 = (cx - hu * ux_n + hv * rx_n, y, -(cy_n - hu * uy_n + hv * ry_n))
    base = len(batch.pos)
    batch.pos.extend([p00, p10, p11, p01])
    batch.uv.extend([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
    # Winding CCW nhìn từ +Y (tích có hướng (p01-p00) x (p10-p00) hướng +Y)
    batch.idx.extend([base, base + 3, base + 2, base, base + 2, base + 1])


def _append_arrow_head(batch: core.MeshBatcher, cx: float, y: float, cy_n: float, ux_n: float, uy_n: float) -> None:
    """Vẽ mũi tên chỉ hướng đi thẳng ngay trước vạch dừng xe (hệ x_east, y_north)."""
    rx_n, ry_n = uy_n, -ux_n
    _add_flat_quad_xz(batch, cx - ux_n * 0.7, y, cy_n - uy_n * 0.7, ux_n, uy_n, 1.6, 0.24)
    p_tip = (cx + ux_n * 1.1, y, -(cy_n + uy_n * 1.1))
    p_l = (cx - ux_n * 0.1 - rx_n * 0.42, y, -(cy_n - uy_n * 0.1 - ry_n * 0.42))
    p_r = (cx - ux_n * 0.1 + rx_n * 0.42, y, -(cy_n - uy_n * 0.1 + ry_n * 0.42))
    base = len(batch.pos)
    batch.pos.extend([p_l, p_r, p_tip])
    batch.uv.extend([(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)])
    batch.idx.extend([base, base + 1, base + 2])


def build_single_road_tile_v24(
    tid: str,
    sampler: v24.ScopedTerrainSampler,
    water_records: list[dict[str, Any]],
    forbidden_boxes: list[tuple[float, float, float, float]],
    materials: list[dict[str, Any]],
    images: list[tuple[bytes, str]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    t0 = time.time()
    ix, iy = v24.parse_tile_id(tid)
    rdist = v24.ring_dist(ix, iy)
    xmin, xmax, ymin, ymax = v24.tile_bounds_m(ix, iy)
    min_x, min_z = xmin, -ymax

    osm_p = v24.resolve_osm_tile_path(tid)
    if osm_p is None:
        raise FileNotFoundError(f"Thiếu OSM cache cho ô đường {tid}")
    osm_doc = json.loads(osm_p.read_text(encoding="utf-8"))
    raw_roads = osm_doc.get("roads") or []

    # Lọc đường thuộc phạm vi tile + margin 45m
    tile_roads: list[dict[str, Any]] = []
    node_degree: collections.Counter[tuple[float, float]] = collections.Counter()
    for r in raw_roads:
        pts = r.get("pts") or []
        if len(pts) < 2:
            continue
        hw = r.get("highway", "")
        if hw not in core.ROAD_CLASS_SPECS or r.get("tunnel") in ("yes", "building_passage", "true"):
            continue
        if str(r.get("area", "")).lower() == "yes":
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if max(xs) < xmin - 45 or min(xs) > xmax + 45 or max(ys) < ymin - 45 or min(ys) > ymax + 45:
            continue
        tile_roads.append(r)
        for idx_p, (px, py) in enumerate(pts):
            k = (round(float(px), 1), round(float(py), 1))
            node_degree[k] += (1 if idx_p in (0, len(pts) - 1) else 2)

    forbid_mask = _build_forbidden_mask(tid, min_x, min_z, water_records, forbidden_boxes)
    road_mask = _rasterize_road_asphalt_mask(tile_roads, min_x, min_z)

    # Xây chỉ mục các nút giao (degree >= 3) để thụt vỉa hè & bó vỉa khỏi lòng ngã tư
    junc_grid: dict[tuple[int, int], list[tuple[float, float]]] = collections.defaultdict(list)
    for pt_k, deg in node_degree.items():
        if deg >= 3:
            jx, jy_n = pt_k
            junc_grid[(int(math.floor(jx / 20.0)), int(math.floor(jy_n / 20.0)))].append((jx, jy_n))

    def _dist_to_junc(xm: float, ym: float) -> float:
        gx, gy = int(math.floor(xm / 20.0)), int(math.floor(ym / 20.0))
        best = 1e9
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                for jx, jy_n in junc_grid.get((gx + ox, gy + oy), ()):
                    d = math.hypot(xm - jx, ym - jy_n)
                    if d < best:
                        best = d
        return best

    batches = {k: core.MeshBatcher() for k in ("arterial", "local", "curb", "curb_rw", "sidewalk", "taluy", "yellow", "white", "bridge")}

    props: dict[str, list[Any]] = {
        "lamps": [],
        "tree_pits": [],
        "street_trees": [],
        "flower_planters": [],
        "benches": [],
        "traffic_signals": [],
        "traffic_signs": [],
        "guardrails": [],
        "bollards": [],
        "extra_routes": [],
    }
    used_signal_keys: set[tuple[int, int]] = set()
    used_prop_cells: set[tuple[int, int]] = set()

    def _claim_cell(x: float, z: float, cell_m: float = 5.0) -> bool:
        ck = (int(math.floor(x / cell_m)), int(math.floor(z / cell_m)))
        if ck in used_prop_cells:
            return False
        used_prop_cells.add(ck)
        return True

    for r in tile_roads:
        hw_key = r.get("highway", "residential")
        spec = core.ROAD_CLASS_SPECS[hw_key]
        width_m = float(spec[1])
        if r.get("lanes", 0) >= 4 and width_m < 13.5:
            width_m = 14.0
        half_w = 0.5 * width_m
        is_arterial = hw_key in ("trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link")
        is_urban_street = hw_key in ("trunk", "primary", "secondary", "tertiary", "residential", "unclassified", "living_street", "pedestrian")
        has_sidewalk = is_urban_street and (rdist <= 1 or (rdist <= 3 and is_arterial)) and width_m >= 5.6
        sw_w = 2.5 if (is_arterial and rdist <= 1) else (2.0 if width_m >= 7.0 else 1.5)
        is_bridge = bool(r.get("bridge", False))

        # Cắt đường dài thành các đoạn thuộc phạm vi tile + 20m đệm (giữ đỉnh ~5m tại lõi để vỉa hè ngừng chuẩn ở giao lộ)
        dens_step = 5.0 if rdist == 0 else 8.0
        for seg_idx, sub_pts in enumerate(
            _split_clipped_polylines(core.densify_xy(r["pts"], dens_step), xmin, xmax, ymin, ymax, pad=20.0)
        ):
            if len(sub_pts) < 2:
                continue
            pts_xyz: list[tuple[float, float, float]] = []
            right_xy: list[tuple[float, float]] = []
            for idx_p, (xm, ym) in enumerate(sub_pts):
                x_e, y_n = float(xm), float(ym)
                y_g = sampler.sample(x_e, -y_n) + (0.45 if is_bridge else 0.0)
                pts_xyz.append((x_e, y_g, y_n))
                if idx_p == 0:
                    tx, ty = sub_pts[1][0] - xm, sub_pts[1][1] - ym
                elif idx_p == len(sub_pts) - 1:
                    tx, ty = xm - sub_pts[-2][0], ym - sub_pts[-2][1]
                else:
                    tx, ty = sub_pts[idx_p + 1][0] - sub_pts[idx_p - 1][0], sub_pts[idx_p + 1][1] - sub_pts[idx_p - 1][1]
                mag = max(1e-6, math.hypot(tx, ty))
                rx_n, ry_n = ty / mag, -tx / mag
                right_xy.append((rx_n, ry_n))

            # 1. Mặt nhựa đường & Dốc cầu/Taluy đá
            asph_key = "bridge" if is_bridge else ("arterial" if is_arterial else "local")
            batches[asph_key].add_ribbon(pts_xyz, right_xy, [(-half_w, 0.06, 0.0), (half_w, 0.06, width_m / 6.0)], uv_u_scale=6.0)
            tal_in = sw_w if has_sidewalk else 0.1
            tal_out = sw_w + 0.65 if has_sidewalk else 0.75
            batches["taluy"].add_ribbon(pts_xyz, right_xy, [(-half_w - tal_out, -0.52, 0.0), (-half_w - tal_in, 0.04, 1.0)], uv_u_scale=3.0)
            batches["taluy"].add_ribbon(pts_xyz, right_xy, [(half_w + tal_in, 0.04, 0.0), (half_w + tal_out, -0.52, 1.0)], uv_u_scale=3.0)

            p_start_k = (round(float(sub_pts[0][0]), 1), round(float(sub_pts[0][1]), 1))
            p_end_k = (round(float(sub_pts[-1][0]), 1), round(float(sub_pts[-1][1]), 1))
            start_is_junc = node_degree[p_start_k] >= 3
            end_is_junc = node_degree[p_end_k] >= 3

            # 2. Vỉa hè & Bó vỉa (lùi khỏi nút giao bán kính junc_clear để KHÔNG đâm xuyên qua ngã tư!)
            junc_clear = max(6.8, half_w + 1.8)
            if has_sidewalk and not is_bridge:
                states = []
                for px_e, _, py_n in pts_xyz:
                    dj = _dist_to_junc(px_e, py_n)
                    if dj < junc_clear:
                        states.append("clear")
                    elif dj < junc_clear + 11.5:
                        states.append("curb_rw")
                    else:
                        states.append("curb")

                # Gom các đoạn liên tiếp không bị "clear" để vẽ vỉa hè & bó vỉa cùng lúc
                cur_state = states[0]
                cur_pts = [pts_xyz[0]]
                cur_r = [right_xy[0]]
                for idx_p in range(1, len(pts_xyz)):
                    st_i = states[idx_p]
                    if st_i == cur_state:
                        cur_pts.append(pts_xyz[idx_p])
                        cur_r.append(right_xy[idx_p])
                    else:
                        if cur_state != "clear" and len(cur_pts) >= 2:
                            batches["sidewalk"].add_ribbon(cur_pts, cur_r, [(-half_w - sw_w, 0.20, 0.0), (-half_w - 0.16, 0.20, sw_w / 2.2)], uv_u_scale=2.5)
                            batches["sidewalk"].add_ribbon(cur_pts, cur_r, [(half_w + 0.16, 0.20, 0.0), (half_w + sw_w, 0.20, sw_w / 2.2)], uv_u_scale=2.5)
                            batches[cur_state].add_ribbon(cur_pts, cur_r, [(-half_w - 0.18, 0.21, 0.0), (-half_w, 0.06, 1.0)], uv_u_scale=1.0 if cur_state == "curb_rw" else 3.0)
                            batches[cur_state].add_ribbon(cur_pts, cur_r, [(half_w, 0.06, 0.0), (half_w + 0.18, 0.21, 1.0)], uv_u_scale=1.0 if cur_state == "curb_rw" else 3.0)
                        if cur_state != "clear" and st_i != "clear":
                            # Điểm nối liền giữa đoạn Đỏ-Trắng và Đá granite
                            cur_pts = [pts_xyz[idx_p - 1], pts_xyz[idx_p]]
                            cur_r = [right_xy[idx_p - 1], right_xy[idx_p]]
                        else:
                            cur_pts = [pts_xyz[idx_p]]
                            cur_r = [right_xy[idx_p]]
                        cur_state = st_i
                if cur_state != "clear" and len(cur_pts) >= 2:
                    batches["sidewalk"].add_ribbon(cur_pts, cur_r, [(-half_w - sw_w, 0.20, 0.0), (-half_w - 0.16, 0.20, sw_w / 2.2)], uv_u_scale=2.5)
                    batches["sidewalk"].add_ribbon(cur_pts, cur_r, [(half_w + 0.16, 0.20, 0.0), (half_w + sw_w, 0.20, sw_w / 2.2)], uv_u_scale=2.5)
                    batches[cur_state].add_ribbon(cur_pts, cur_r, [(-half_w - 0.18, 0.21, 0.0), (-half_w, 0.06, 1.0)], uv_u_scale=1.0 if cur_state == "curb_rw" else 3.0)
                    batches[cur_state].add_ribbon(cur_pts, cur_r, [(half_w, 0.06, 0.0), (half_w + 0.18, 0.21, 1.0)], uv_u_scale=1.0 if cur_state == "curb_rw" else 3.0)

            # 3. Dải phân cách giữa & Vạch kẻ đường đầy đủ
            if width_m >= 13.5 and not is_bridge:
                batches["curb"].add_ribbon(pts_xyz, right_xy, [(-0.36, 0.24, 0.0), (0.36, 0.24, 0.5)], uv_u_scale=3.0)
                batches["yellow"].add_ribbon(pts_xyz, right_xy, [(-0.52, 0.085, 0.0), (-0.42, 0.085, 1.0)], uv_u_scale=4.0)
                batches["yellow"].add_ribbon(pts_xyz, right_xy, [(0.42, 0.085, 0.0), (0.52, 0.085, 1.0)], uv_u_scale=4.0)
            elif width_m >= 10.0:
                batches["yellow"].add_ribbon(pts_xyz, right_xy, [(-0.18, 0.085, 0.0), (-0.06, 0.085, 1.0)], uv_u_scale=4.0)
                batches["yellow"].add_ribbon(pts_xyz, right_xy, [(0.06, 0.085, 0.0), (0.18, 0.085, 1.0)], uv_u_scale=4.0)
            elif width_m >= 6.8:
                ur.add_dashed_strip(batches["yellow"], pts_xyz, right_xy, half_w=0.07, dy=0.085, dash_m=3.2, gap_m=3.4)

            if width_m >= 11.2:
                lane_off = max(2.8, half_w * 0.48)
                ur.add_dashed_strip(batches["white"], pts_xyz, right_xy, half_w=0.06, dy=0.085, dash_m=2.8, gap_m=4.2)
                pts_l = [(p[0] - rxy[0] * lane_off, p[1], p[2] - rxy[1] * lane_off) for p, rxy in zip(pts_xyz, right_xy)]
                pts_r = [(p[0] + rxy[0] * lane_off, p[1], p[2] + rxy[1] * lane_off) for p, rxy in zip(pts_xyz, right_xy)]
                ur.add_dashed_strip(batches["white"], pts_l, right_xy, half_w=0.055, dy=0.085, dash_m=2.8, gap_m=4.2)
                ur.add_dashed_strip(batches["white"], pts_r, right_xy, half_w=0.055, dy=0.085, dash_m=2.8, gap_m=4.2)

            if width_m >= 6.8:
                batches["white"].add_ribbon(pts_xyz, right_xy, [(-half_w + 0.14, 0.083, 0.0), (-half_w + 0.25, 0.083, 1.0)], uv_u_scale=4.0)
                batches["white"].add_ribbon(pts_xyz, right_xy, [(half_w - 0.25, 0.083, 0.0), (half_w - 0.14, 0.083, 1.0)], uv_u_scale=4.0)

            # 4. Vạch ngựa vằn CẢ 2 ĐẦU, Vạch dừng, Mũi tên, Gờ giảm tốc, Đèn giao thông & Biển báo
            tot_s = sum(math.hypot(pts_xyz[i + 1][0] - pts_xyz[i][0], pts_xyz[i + 1][2] - pts_xyz[i][2]) for i in range(len(pts_xyz) - 1))
            if tot_s >= 18.0 and width_m >= 5.6 and not is_bridge:
                ends_spec = []
                if start_is_junc and len(pts_xyz) >= 3:
                    dx = pts_xyz[1][0] - pts_xyz[0][0]
                    dy_n = pts_xyz[1][2] - pts_xyz[0][2]
                    t_len = max(1e-5, math.hypot(dx, dy_n))
                    ux_n, uy_n = dx / t_len, dy_n / t_len
                    cw_x = pts_xyz[0][0] + ux_n * 4.8
                    cw_yn = pts_xyz[0][2] + uy_n * 4.8
                    ends_spec.append(("start", (cw_x, sampler.sample(cw_x, -cw_yn), cw_yn), ux_n, uy_n, pts_xyz[0]))
                if end_is_junc and len(pts_xyz) >= 3 and tot_s >= 28.0:
                    dx = pts_xyz[-2][0] - pts_xyz[-1][0]
                    dy_n = pts_xyz[-2][2] - pts_xyz[-1][2]
                    t_len = max(1e-5, math.hypot(dx, dy_n))
                    ux_n, uy_n = dx / t_len, dy_n / t_len
                    cw_x = pts_xyz[-1][0] + ux_n * 4.8
                    cw_yn = pts_xyz[-1][2] + uy_n * 4.8
                    ends_spec.append(("end", (cw_x, sampler.sample(cw_x, -cw_yn), cw_yn), ux_n, uy_n, pts_xyz[-1]))

                for end_tag, p_cw, ux_in_n, uy_in_n, j_pt in ends_spec:
                    cx_w, cy_w, cyn_w = p_cw
                    if not (xmin <= cx_w <= xmax and ymin <= cyn_w <= ymax):
                        continue
                    ur.add_crosswalk_at(batches["white"], p_cw, (ux_in_n, uy_in_n), half_w - 0.3, dy=0.09)
                    rx_n, ry_n = uy_in_n, -ux_in_n
                    if has_sidewalk:
                        _add_flat_quad_xz(batches["sidewalk"], cx_w - rx_n * (half_w + 0.55), cy_w + 0.13, cyn_w - ry_n * (half_w + 0.55), rx_n, ry_n, 0.95, 2.2)
                        _add_flat_quad_xz(batches["sidewalk"], cx_w + rx_n * (half_w + 0.55), cy_w + 0.13, cyn_w + ry_n * (half_w + 0.55), rx_n, ry_n, 0.95, 2.2)
                    stop_x = cx_w + ux_in_n * 2.4
                    stop_yn = cyn_w + uy_in_n * 2.4
                    if width_m >= 6.8:
                        sy_w = sampler.sample(stop_x, -stop_yn)
                        _add_flat_quad_xz(batches["white"], stop_x + rx_n * half_w * 0.45, sy_w + 0.09, stop_yn + ry_n * half_w * 0.45, ux_in_n, uy_in_n, 0.42, half_w * 0.86)
                        arr_x = stop_x + ux_in_n * 3.8
                        arr_yn = stop_yn + uy_in_n * 3.8
                        ay_w = sampler.sample(arr_x, -arr_yn)
                        _append_arrow_head(batches["white"], arr_x + rx_n * half_w * 0.45, ay_w + 0.09, arr_yn + ry_n * half_w * 0.45, -ux_in_n, -uy_in_n)

                    if hw_key in ("residential", "unclassified") and rdist <= 2:
                        sb_x = cx_w + ux_in_n * 7.2
                        sb_yn = cyn_w + uy_in_n * 7.2
                        sby = sampler.sample(sb_x, -sb_yn)
                        for gi in (-0.35, 0.35):
                            _add_flat_quad_xz(batches["yellow"], sb_x + ux_in_n * gi, sby + 0.10, sb_yn + uy_in_n * gi, ux_in_n, uy_in_n, 0.24, width_m - 0.8)

                    jx_k, jz_k = int(round(j_pt[0] / 24.0)), int(round((-j_pt[2]) / 24.0))
                    ux_in_g, uz_in_g = ux_in_n, -uy_in_n
                    rx_g_j, rz_g_j = rx_n, -ry_n
                    if is_arterial and rdist <= 2 and (jx_k, jz_k) not in used_signal_keys and len(props["traffic_signals"]) < 18:
                        sx = stop_x + rx_n * (half_w + 0.68)
                        sz = -(stop_yn + ry_n * (half_w + 0.68))
                        if _is_clear_prop(sx, sz, min_x, min_z, forbid_mask, road_mask, margin=0):
                            sy = sampler.sample(sx, sz)
                            yaw = math.atan2(ux_in_g, uz_in_g)
                            phase_grp = int(abs(round(math.atan2(ux_in_g, uz_in_g) * 2.0 / math.pi))) % 2
                            props["traffic_signals"].append([round(sx, 2), round(sy, 2), round(sz, 2), round(yaw, 3), phase_grp])
                            used_signal_keys.add((jx_k, jz_k))
                    elif width_m >= 5.6 and (rdist <= 1 or is_arterial) and len(props["traffic_signs"]) < 36:
                        bx = cx_w + ux_in_n * 4.5 + rx_n * (half_w + 0.62)
                        bz = -(cyn_w + uy_in_n * 4.5 + ry_n * (half_w + 0.62))
                        if _is_clear_prop(bx, bz, min_x, min_z, forbid_mask, road_mask, margin=0) and _claim_cell(bx, bz, 8.0):
                            by = sampler.sample(bx, bz)
                            yaw = math.atan2(ux_in_g, uz_in_g)
                            sign_kind = (abs(int(round(bx + bz))) + (0 if is_arterial else 1)) % 4
                            props["traffic_signs"].append([round(bx, 2), round(by, 2), round(bz, 2), round(yaw, 3), sign_kind])

            # 5. Tuyến hành trình chạy dọc polyline đặt Đèn, Bồn cây, Cây xanh, Bồn hoa, Ghế, Hộ lan & Trụ Bollard
            acc_dist = 0.0
            next_lamp = 10.0
            next_tree = 8.0
            next_bench = 12.0
            next_guard = 6.0
            lamp_step = 32.0 if is_arterial else (38.0 if rdist <= 1 else 48.0)
            tree_step = 24.0 if is_arterial else 28.0
            side_flip = 1

            if seg_idx == 0 and is_arterial and len(pts_xyz) >= 6 and (rdist >= 2 or len(props["extra_routes"]) < 4):
                pts_in = [[round(float(p[0]), 2), round(float(p[1]), 2), round(float(-p[2]), 2)] for p in pts_xyz[::2]]
                if len(pts_in) >= 4:
                    props["extra_routes"].append({"name": r.get("name", hw_key), "highway": hw_key, "pts": pts_in})

            for idx_p in range(1, len(pts_xyz)):
                p0, p1 = pts_xyz[idx_p - 1], pts_xyz[idx_p]
                dx_s = p1[0] - p0[0]
                dz_s_g = -(p1[2] - p0[2])
                seg = math.hypot(dx_s, dz_s_g)
                if seg < 0.1:
                    continue
                rx_n, ry_n = right_xy[idx_p]
                rx_g, rz_g = rx_n, -ry_n
                yaw_seg = math.atan2(dx_s, dz_s_g)
                acc_dist += seg

                xm_c = 0.5 * (p0[0] + p1[0])
                yn_c = 0.5 * (p0[2] + p1[2])
                zm_c = -yn_c
                if not (xmin <= xm_c <= xmax and ymin <= yn_c <= ymax):
                    continue

                if width_m >= 5.5 and acc_dist >= next_lamp:
                    next_lamp = acc_dist + lamp_step
                    side_flip = -side_flip
                    s_sides = (1, -1) if (is_arterial and rdist <= 1) else (side_flip,)
                    for sd in s_sides:
                        off = half_w + 0.52
                        lx = xm_c + sd * rx_g * off
                        lz = zm_c + sd * rz_g * off
                        if _is_clear_prop(lx, lz, min_x, min_z, forbid_mask, road_mask, margin=0) and _claim_cell(lx, lz, 7.0):
                            ly = sampler.sample(lx, lz)
                            yaw_l = math.atan2(-sd * rx_g, -sd * rz_g)
                            props["lamps"].append([round(lx, 2), round(ly, 2), round(lz, 2), round(yaw_l, 3)])

                if has_sidewalk and sw_w >= 1.85 and acc_dist >= next_tree and not is_bridge:
                    next_tree = acc_dist + tree_step
                    for sd in ((-1, 1) if is_arterial else (side_flip,)):
                        off = half_w + 1.05
                        tx = xm_c + sd * rx_g * off
                        tz = zm_c + sd * rz_g * off
                        if _is_clear_prop(tx, tz, min_x, min_z, forbid_mask, road_mask, margin=0) and _claim_cell(tx, tz, 11.0):
                            ty = sampler.sample(tx, tz)
                            h_seed = abs(int(round(tx * 13 + tz * 29)))
                            species = 0 if (is_arterial and h_seed % 2 == 0) else (1 if h_seed % 3 == 0 else 2)
                            sc = round(0.88 + (h_seed % 24) * 0.012, 2)
                            props["tree_pits"].append([round(tx, 2), round(ty + 0.16, 2), round(tz, 2), round(yaw_seg, 3)])
                            props["street_trees"].append([round(tx, 2), round(ty + 0.16, 2), round(tz, 2), round(yaw_seg + (h_seed % 6), 2), sc, species])
                            if rdist == 0 and h_seed % 2 == 0:
                                fx = xm_c + sd * rx_g * (half_w + 0.72) + math.sin(yaw_seg) * 2.8
                                fz = zm_c + sd * rz_g * (half_w + 0.72) + math.cos(yaw_seg) * 2.8
                                if _is_clear_prop(fx, fz, min_x, min_z, forbid_mask, road_mask, margin=0):
                                    fy = sampler.sample(fx, fz)
                                    props["flower_planters"].append([round(fx, 2), round(fy + 0.18, 2), round(fz, 2), round(yaw_seg, 3), h_seed % 2])

                if rdist == 0 and has_sidewalk and sw_w >= 2.1 and acc_dist >= next_bench and not is_bridge:
                    next_bench = acc_dist + 30.0
                    off = half_w + 1.38
                    bx = xm_c + rx_g * off
                    bz = zm_c + rz_g * off
                    if _is_clear_prop(bx, bz, min_x, min_z, forbid_mask, road_mask, margin=0) and _claim_cell(bx, bz, 8.0):
                        by = sampler.sample(bx, bz)
                        yaw_b = math.atan2(-rx_g, -rz_g)
                        props["benches"].append([round(bx, 2), round(by + 0.18, 2), round(bz, 2), round(yaw_b, 3)])
                        if is_arterial:
                            for bi in (-1.2, 1.2):
                                px_b = xm_c + rx_g * (half_w + 0.34) + math.sin(yaw_seg) * bi
                                pz_b = zm_c + rz_g * (half_w + 0.34) + math.cos(yaw_seg) * bi
                                if _is_clear_prop(px_b, pz_b, min_x, min_z, forbid_mask, road_mask, margin=0):
                                    props["bollards"].append([round(px_b, 2), round(sampler.sample(px_b, pz_b) + 0.16, 2), round(pz_b, 2)])

                if is_arterial and rdist >= 1 and acc_dist >= next_guard and not is_bridge:
                    next_guard = acc_dist + 4.0
                    yc = 0.5 * (p0[1] + p1[1])
                    for sd in (-1, 1):
                        gx = xm_c + sd * rx_g * (half_w + 0.38)
                        gz = zm_c + sd * rz_g * (half_w + 0.38)
                        y_drop = sampler.sample(xm_c + sd * rx_g * (half_w + 3.8), zm_c + sd * rz_g * (half_w + 3.8))
                        if (yc - y_drop) >= 1.8 and _is_clear_prop(gx, gz, min_x, min_z, forbid_mask, road_mask, margin=0):
                            props["guardrails"].append([round(gx, 2), round(yc, 2), round(gz, 2), round(yaw_seg, 3)])

    # Xuất GLB đường bộ PBR (write_road_glb_repeat nhận list of dict)
    node_map = [
        ("arterial", f"OSM_Roads_{tid}_asphalt_primary", 0),
        ("local", f"OSM_Roads_{tid}_asphalt_local", 1),
        ("curb", f"OSM_Roads_{tid}_granite_curb", 2),
        ("curb_rw", f"OSM_Roads_{tid}_curb_redwhite", 8),
        ("sidewalk", f"OSM_Roads_{tid}_sidewalk_paver", 3),
        ("taluy", f"OSM_Roads_{tid}_taluy_embankment", 4),
        ("yellow", f"OSM_Roads_{tid}_marking_yellow", 5),
        ("white", f"OSM_Roads_{tid}_marking_white", 6),
        ("bridge", f"OSM_Roads_{tid}_bridge_deck", 7),
    ]
    primitives_by_node = []
    tot_tris = 0
    for bkey, nname, m_idx in node_map:
        fin = batches[bkey].finalize()
        if fin is not None:
            pos, norm, uv, idx = fin
            tot_tris += len(idx) // 3
            primitives_by_node.append({
                "name": nname,
                "material": m_idx,
                "positions": pos,
                "normals": norm,
                "uvs": uv,
                "indices": idx,
            })

    if not primitives_by_node:
        b0 = batches["local"]
        _add_flat_quad_xz(b0, xmin + 1000.0, sampler.sample(xmin + 1000.0, -ymin - 1000.0) - 5.0, ymin + 1000.0, 1.0, 0.0, 0.2, 0.2)
        pos, norm, uv, idx = b0.finalize()
        primitives_by_node.append({
            "name": f"OSM_Roads_{tid}_asphalt_local",
            "material": 1,
            "positions": pos,
            "normals": norm,
            "uvs": uv,
            "indices": idx,
        })

    ROADS_DIR.mkdir(parents=True, exist_ok=True)
    out_glb = ROADS_DIR / f"osm_real_roads_{tid}.glb"
    glb_bytes = ur.write_road_glb_repeat(out_glb, primitives_by_node, materials, images)

    stats = {
        "tile_id": tid,
        "ring_dist": rdist,
        "roads_count": len(tile_roads),
        "triangles": tot_tris,
        "size_mb": round(glb_bytes / (1024**2), 3),
        "lamps": len(props["lamps"]),
        "street_trees": len(props["street_trees"]),
        "traffic_signals": len(props["traffic_signals"]),
        "traffic_signs": len(props["traffic_signs"]),
        "benches": len(props["benches"]),
        "elapsed_s": round(time.time() - t0, 2),
    }
    print(
        f"  [ROAD_V24] {tid}: {len(tile_roads)} roads, {tot_tris} tris, {stats['size_mb']} MB | "
        f"lamps={stats['lamps']}, trees={stats['street_trees']}, sig={stats['traffic_signals']}, signs={stats['traffic_signs']} ({stats['elapsed_s']}s)",
        flush=True,
    )
    return stats, props


def main() -> int:
    ap = argparse.ArgumentParser(description="Worker v2.4 nâng cấp 33 ô đường bộ, vỉa hè, vạch kẻ & tiện ích đường phố")
    ap.add_argument("--shard", type=int, default=0, help="Shard đường bộ (16, 17 hoặc 18)")
    ap.add_argument("--tiles", nargs="*", default=[])
    ap.add_argument("--props-out", default="")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    t0 = time.time()
    tiles = list(args.tiles)
    props_out = args.props_out
    report_path = args.report

    if args.shard:
        spec = v24.get_shard_spec(args.shard)
        if spec["kind"] != "roads_33":
            raise ValueError(f"Shard {args.shard} không phải shard đường bộ")
        tiles = spec["items"]
        if not props_out:
            props_out = str(v24.SHARDS_V24_DIR / f"road_props_shard_{args.shard:02d}.json")
        if not report_path:
            report_path = str(v24.SHARDS_V24_DIR / f"shard_{args.shard:02d}_report.json")

    if not tiles:
        raise ValueError("Cần truyền --shard hoặc --tiles")

    sampler = v24.ScopedTerrainSampler(tiles, pad_rings=1)
    forbidden_boxes, water_records = v22.collect_global_context_specs()
    materials, images = _build_road_materials_and_images()

    all_stats = []
    merged_props: dict[str, list[Any]] = {
        "lamps": [],
        "tree_pits": [],
        "street_trees": [],
        "flower_planters": [],
        "benches": [],
        "traffic_signals": [],
        "traffic_signs": [],
        "guardrails": [],
        "bollards": [],
        "extra_routes": [],
    }
    for tid in tiles:
        st, p = build_single_road_tile_v24(tid, sampler, water_records, forbidden_boxes, materials, images)
        all_stats.append(st)
        for k in merged_props:
            merged_props[k].extend(p[k])

    if props_out:
        pp = pathlib.Path(props_out)
        pp.parent.mkdir(parents=True, exist_ok=True)
        pp.write_text(json.dumps(merged_props, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    if report_path:
        rp = pathlib.Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(
            json.dumps(
                {
                    "shard_id": f"shard_{args.shard:02d}" if args.shard else "roads_manual",
                    "mode": "roads_33",
                    "passed": True,
                    "items_count": len(all_stats),
                    "props_out": props_out,
                    "elapsed_s": round(time.time() - t0, 2),
                    "updated_at": datetime.datetime.now(tz_vn).isoformat(timespec="seconds"),
                    "items": all_stats,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    print(f"[DONE Roads v2.4] tiles={len(all_stats)} in {round(time.time()-t0, 2)}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
