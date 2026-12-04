#!/usr/bin/env python3
"""
upgrade_residential_v23_worker.py — Worker Đa Chế Độ Nâng Cấp Kiến Trúc Nhà Dân Đà Lạt (v2.3)
==================================================================================================
Hỗ trợ 2 chế độ chạy song song hoàn toàn độc lập cho 20 nhóm subagent:
  1) `--mode osm_quad --tiles T_...`:
     - Đọc nguyên bản `67ae365` (trước v2.2) qua `git show` (read-only an toàn đa tiến trình).
     - Dựng chi tiết 6 phong cách mặt đứng (Kem, Pháp vàng, Hiện đại lam gỗ, Gạch trần, Hồng phấn, Gỗ thông Chalet),
       thêm bồn hoa ban công, 2 cột gỗ đỡ mái đón hiên trước, tường rào đá thấp cho biệt thự độc lập.
     - Tăng mật độ lấp đầy nhà phố bám đường (850 căn T_E00_N00, 580 căn RING_0, 240 căn RING_1), lọc cây xanh từ 67ae365.
  2) `--mode legacy_bt --files buildings_T_...glb`:
     - Đọc nguyên bản `6a6b075` từ `assets/building_tiles/` (133 ô vùng ven), bảo toàn vòm nhà kính,
       dựng lại toàn bộ nhà dân hộp trơn thành nhà kiến trúc Đà Lạt chuẩn mét thực (UV khớp tầng/gian,
       đầu hồi đặc không cắt cửa sổ, mái dốc có diềm & bề dày thật, móng đá chẻ bám DEM, ban công tầng 2).
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import pathlib
import struct
import subprocess
import sys
import time
from typing import Any

import numpy as np
import scipy.ndimage as ndi
import scipy.sparse as sp
import scipy.sparse.csgraph as csg
from PIL import Image, ImageDraw

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit
import upgrade_residential_buildings_v22 as v22
from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler

REPO_ROOT = glb_toolkit.REPO_ROOT
ASSETS = REPO_ROOT / "assets"
OSM_BLDG_DIR = ASSETS / "osm_true_buildings"
LEGACY_BT_DIR = ASSETS / "building_tiles"
ROAD_DIR = ASSETS / "osm_true_roads_hydro"
VEG_DIR = ASSETS / "vegetation"

# Mở rộng bảng vật liệu v2.3 khớp 100% với js/pbr_material_library.js
v22.MATERIAL_DEFS.update({
    "Dalat_Arch_Facade_Brick": {
        "baseColorFactor": [0.72, 0.42, 0.32, 1.0],
        "roughnessFactor": 0.88,
        "metallicFactor": 0.03,
    },
    "Dalat_Arch_Facade_Rose": {
        "baseColorFactor": [0.90, 0.77, 0.74, 1.0],
        "roughnessFactor": 0.84,
        "metallicFactor": 0.04,
    },
    "Dalat_Arch_Facade_Chalet": {
        "baseColorFactor": [0.62, 0.44, 0.30, 1.0],
        "roughnessFactor": 0.72,
        "metallicFactor": 0.05,
    },
    "Dalat_Arch_Wall_Solid_Brick": {
        "baseColorFactor": [0.68, 0.38, 0.29, 1.0],
        "roughnessFactor": 0.88,
        "metallicFactor": 0.02,
    },
    "Dalat_Arch_Wall_Solid_Rose": {
        "baseColorFactor": [0.89, 0.76, 0.73, 1.0],
        "roughnessFactor": 0.85,
        "metallicFactor": 0.02,
    },
    "Dalat_Arch_Wall_Solid_Chalet": {
        "baseColorFactor": [0.58, 0.41, 0.28, 1.0],
        "roughnessFactor": 0.76,
        "metallicFactor": 0.03,
    },
    "Dalat_Arch_Planter_Foliage": {
        "baseColorFactor": [0.24, 0.48, 0.26, 1.0],
        "roughnessFactor": 0.78,
        "metallicFactor": 0.0,
    },
    "Dalat_Arch_Timber_Post": {
        "baseColorFactor": [0.48, 0.31, 0.19, 1.0],
        "roughnessFactor": 0.66,
        "metallicFactor": 0.04,
    },
})

CORE_FACADES_V23 = [
    ("Dalat_Arch_Facade_Cream", "Dalat_Arch_Wall_Solid_Cream"),
    ("Dalat_Arch_Facade_Cream", "Dalat_Arch_Wall_Solid_Cream"),
    ("Dalat_Arch_Facade_Ochre", "Dalat_Arch_Wall_Solid_Ochre"),
    ("Dalat_Arch_Facade_Ochre", "Dalat_Arch_Wall_Solid_Ochre"),
    ("Dalat_Arch_Facade_Modern", "Dalat_Arch_Wall_Solid_Modern"),
    ("Dalat_Arch_Facade_Modern", "Dalat_Arch_Wall_Solid_Modern"),
    ("Dalat_Arch_Facade_Brick", "Dalat_Arch_Wall_Solid_Brick"),
    ("Dalat_Arch_Facade_Rose", "Dalat_Arch_Wall_Solid_Rose"),
    ("Dalat_Arch_Facade_Chalet", "Dalat_Arch_Wall_Solid_Chalet"),
]

HILL_FACADES_V23 = [
    ("Dalat_Arch_Facade_Chalet", "Dalat_Arch_Wall_Solid_Chalet"),
    ("Dalat_Arch_Facade_Chalet", "Dalat_Arch_Wall_Solid_Chalet"),
    ("Dalat_Arch_Facade_Cream", "Dalat_Arch_Wall_Solid_Cream"),
    ("Dalat_Arch_Facade_Cream", "Dalat_Arch_Wall_Solid_Cream"),
    ("Dalat_Arch_Facade_Ochre", "Dalat_Arch_Wall_Solid_Ochre"),
    ("Dalat_Arch_Facade_Brick", "Dalat_Arch_Wall_Solid_Brick"),
    ("Dalat_Arch_Facade_Rose", "Dalat_Arch_Wall_Solid_Rose"),
    ("Dalat_Arch_Facade_Modern", "Dalat_Arch_Wall_Solid_Modern"),
]


def read_glb_bytes(raw: bytes) -> tuple[dict[str, Any], bytes]:
    if len(raw) < 28 or raw[:4] != b"glTF":
        raise ValueError("Dữ liệu GLB glTF 2.0 không hợp lệ")
    jlen, jtype = struct.unpack_from("<II", raw, 12)
    if jtype != 0x4E4F534A:
        raise ValueError("Chunk JSON không hợp lệ")
    g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    bin_off = 20 + jlen
    bin_bytes = b""
    if bin_off + 8 <= len(raw):
        blen, btype = struct.unpack_from("<II", raw, bin_off)
        if btype == 0x004E4942:
            bin_bytes = raw[bin_off + 8 : bin_off + 8 + blen]
    return g, bin_bytes


def git_show_bytes(rev: str, rel_posix: str) -> bytes | None:
    try:
        res = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show", f"{rev}:{rel_posix}"],
            capture_output=True,
            timeout=30,
        )
        if res.returncode == 0 and res.stdout:
            return res.stdout
    except Exception:
        pass
    return None


def extract_houses_and_greenhouses_from_bytes(
    raw_bytes: bytes,
) -> tuple[list[dict[str, Any]], list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]]:
    g, b = read_glb_bytes(raw_bytes)
    mats = [m.get("name", "") for m in g.get("materials", [])]

    wall_tris_list = []
    greenhouses = []

    for mesh in g.get("meshes", []):
        for pr in mesh.get("primitives", []):
            if "POSITION" not in pr.get("attributes", {}):
                continue
            mname = mats[pr["material"]] if "material" in pr else ""
            pos, norm, uv, idx = v22.extract_prim_arrays(g, b, pr)
            if len(pos) == 0 or len(idx) == 0:
                continue
            if "greenhouse" in mname.lower():
                if uv is None:
                    # Tự tính UV mét thực cho màng nhà kính
                    uv = np.stack([pos[:, 0] * 0.25, pos[:, 2] * 0.25], axis=-1).astype(np.float32)
                greenhouses.append((pos, norm, uv, idx))
            elif "foundation" in mname.lower():
                continue
            elif any(k in mname for k in ("Wall", "Trim", "Window", "Balcony", "Shopfront", "Facade")):
                wall_tris_list.append(pos[idx.reshape(-1, 3)])

    houses: list[dict[str, Any]] = []
    if not wall_tris_list:
        return houses, greenhouses

    tw = np.concatenate(wall_tris_list, axis=0)
    verts_q = np.round(tw.reshape(-1, 3) * 4.0).astype(np.int64)
    _, inv = np.unique(verts_q, axis=0, return_inverse=True)
    f = inv.reshape(-1, 3)
    rows = np.concatenate([f[:, 0], f[:, 1], f[:, 2]])
    cols = np.concatenate([f[:, 1], f[:, 2], f[:, 0]])
    n_v = int(inv.max()) + 1
    adj = sp.coo_matrix((np.ones(len(rows), dtype=np.uint8), (rows, cols)), shape=(n_v, n_v))
    nc, vlabels = csg.connected_components(adj, directed=False)
    tlabels = vlabels[f[:, 0]]

    for cid in range(nc):
        sub = tw[tlabels == cid].reshape(-1, 3)
        if len(sub) < 6:
            continue
        raw_h = float(sub[:, 1].max() - sub[:, 1].min())
        if raw_h < 2.2:
            continue
        cx, cz, w_u, d_v, ang = v22.min_area_obb_xz(sub[:, [0, 2]])
        if w_u < 2.3 or d_v < 2.3:
            continue
        houses.append({
            "cx": cx,
            "cz": cz,
            "w": w_u,
            "d": d_v,
            "angle": ang,
            "h_wall": raw_h,
            "source": "osm",
        })
    return houses, greenhouses


def build_detailed_house_v23(
    acc: v22.MeshAccumulator,
    house: dict[str, Any],
    sampler: TerrainSurfaceSampler,
    detail_tier: int,
    is_legacy_outer: bool = False,
) -> None:
    """
    Dựng hình học chi tiết kiến trúc Đà Lạt v2.3:
    - detail_tier = 2: 9 ô lõi RING_0 + 3 ô điểm nhấn du lịch (bồn hoa, cột hiên, hàng rào đá biệt thự, dormer, ống khói, mái đón, tam cấp)
    - detail_tier = 1: RING_1 (ban công 1 tầng, shopfront, mái có diềm & bề dày, 6 phong cách mặt đứng)
    - detail_tier = 0 / legacy_outer: 133 ô vùng ven + RING_2/3 (móng đá chẻ, tường chuẩn mét, đầu hồi tam giác đặc, mái dốc có diềm, ban công trước nhà >=2 tầng)
    """
    is_hero_tier = detail_tier >= 2 and not is_legacy_outer
    is_mid_tier = (detail_tier >= 1) and not is_legacy_outer

    cx = float(house["cx"])
    cz = float(house["cz"])
    W = float(house["w"])
    D = float(house["d"])
    ang = float(house["angle"])
    h_wall_raw = float(house["h_wall"])
    is_partywall = bool(house.get("rowhouse_partywall", False))

    ca, sa = math.cos(ang), math.sin(ang)
    eu_x, eu_z = ca, sa
    ev_x, ev_z = -sa, ca

    def to_world(u: float, y: float, v: float) -> np.ndarray:
        return np.array([cx + u * eu_x + v * ev_x, y, cz + u * eu_z + v * ev_z], dtype=np.float32)

    hw = 0.5 * W
    hd = 0.5 * D
    sample_pts = [
        (cx, cz),
        (cx - hw * eu_x - hd * ev_x, cz - hw * eu_z - hd * ev_z),
        (cx + hw * eu_x - hd * ev_x, cz + hw * eu_z - hd * ev_z),
        (cx - hw * eu_x + hd * ev_x, cz - hw * eu_z + hd * ev_z),
        (cx + hw * eu_x + hd * ev_x, cz + hw * eu_z + hd * ev_z),
    ]
    ys = [sampler.sample(px, pz) for px, pz in sample_pts]
    y_min = min(ys)
    y_max = max(ys)

    y_base = min(y_max, y_min + 7.5) + 0.18
    y_foot_bot = y_min - 2.0

    seed = abs(int(round(cx * 37.0 + cz * 73.0)))
    aspect = max(W, D) / max(1.0, min(W, D))
    n_floors = int(max(1, min(5, round(h_wall_raw / 3.3))))

    if W >= 9.6 and D >= 9.6 and n_floors in (2, 3) and not is_partywall:
        arch_type = "villa_mansard" if (seed % 5 in (0, 1)) else "villa_l_wing"
    elif n_floors >= 3 and W <= 11.5 and (seed % 4 == 0):
        arch_type = "hotel_parapet"
    elif n_floors >= 2 and (is_partywall or (W <= 11.0 and aspect >= 1.2) or house.get("source") == "infill"):
        arch_type = "shophouse"
    elif n_floors == 1 and seed % 3 == 0:
        arch_type = "hillside_bungalow"
    else:
        arch_type = "townhouse_gable"

    # Chọn 1 trong 6 phong cách mặt đứng theo khu vực (lõi trung tâm vs vùng đồi ven)
    palette_pool = CORE_FACADES_V23 if (is_hero_tier and arch_type in ("shophouse", "hotel_parapet")) else HILL_FACADES_V23
    if not is_hero_tier and not is_legacy_outer:
        palette_pool = CORE_FACADES_V23 if detail_tier == 1 else HILL_FACADES_V23
    facade_mat, solid_mat = palette_pool[(seed // 3) % len(palette_pool)]

    if arch_type == "villa_mansard":
        facade_mat, solid_mat = [("Dalat_Arch_Facade_Ochre", "Dalat_Arch_Wall_Solid_Ochre"), ("Dalat_Arch_Facade_Cream", "Dalat_Arch_Wall_Solid_Cream"), ("Dalat_Arch_Facade_Rose", "Dalat_Arch_Wall_Solid_Rose")][seed % 3]
        roof_mat = "Dalat_Roof_FrenchSlate"
    elif arch_type == "hotel_parapet":
        roof_mat = "Dalat_Arch_ConcreteSlab"
    elif arch_type == "hillside_bungalow" and (is_legacy_outer or detail_tier == 0):
        facade_mat, solid_mat = ("Dalat_Arch_Facade_Chalet", "Dalat_Arch_Wall_Solid_Chalet")
        roof_mat = "Dalat_Roof_PineGreen" if (seed % 2 == 0) else "Dalat_Roof_ClayTerracotta"
    else:
        roof_mat = v22.ROOF_MATS[(seed // 7) % len(v22.ROOF_MATS)]

    # 1. Móng đá chẻ taluy vát loe (4 mặt tiết kiệm đỉnh) + Bậc tam cấp ở lõi
    foot_flare = 0.14
    f_b00 = to_world(-hw - foot_flare, y_foot_bot, -hd - foot_flare)
    f_b10 = to_world(hw + foot_flare, y_foot_bot, -hd - foot_flare)
    f_b11 = to_world(hw + foot_flare, y_foot_bot, hd + foot_flare)
    f_b01 = to_world(-hw - foot_flare, y_foot_bot, hd + foot_flare)
    f_t00 = to_world(-hw - 0.04, y_base, -hd - 0.04)
    f_t10 = to_world(hw + 0.04, y_base, -hd - 0.04)
    f_t11 = to_world(hw + 0.04, y_base, hd + 0.04)
    f_t01 = to_world(-hw - 0.04, y_base, hd + 0.04)
    acc.add_quad("Dalat_Arch_Foundation_SplitStone", f_b01, f_b11, f_t11, f_t01, 0, 0, W / 2.5, (y_base - y_foot_bot) / 2.5)
    acc.add_quad("Dalat_Arch_Foundation_SplitStone", f_b10, f_b00, f_t00, f_t10, 0, 0, W / 2.5, (y_base - y_foot_bot) / 2.5)
    acc.add_quad("Dalat_Arch_Foundation_SplitStone", f_b11, f_b10, f_t10, f_t11, 0, 0, D / 2.5, (y_base - y_foot_bot) / 2.5)
    acc.add_quad("Dalat_Arch_Foundation_SplitStone", f_b00, f_b01, f_t01, f_t00, 0, 0, D / 2.5, (y_base - y_foot_bot) / 2.5)

    if is_hero_tier and W >= 4.2:
        st_hw = min(hw * 0.42, 1.8)
        acc.add_box("Dalat_Arch_Foundation_SplitStone", to_world, -st_hw, st_hw, y_foot_bot, y_base + 0.04, hd, hd + 0.65, skip_bottom=True)

    # 2. Thân công trình: Tầng trệt + Các tầng lầu
    ground_h = 3.65 if arch_type == "shophouse" else 3.35
    upper_floors = max(0, n_floors - 1)
    y_top = y_base + ground_h + upper_floors * 3.3

    bays_u = max(1, min(6, int(round(W / 3.2))))
    bays_v = max(1, min(6, int(round(D / 3.2))))
    uv_u = bays_u / 3.0
    uv_v = bays_v / 3.0

    side_is_solid = is_partywall or (arch_type == "shophouse" and bays_u == 1 and D > W * 1.45)

    if arch_type in ("shophouse", "hotel_parapet") and n_floors >= 2 and not is_legacy_outer:
        y_f1 = y_base + ground_h
        acc.add_quad("Dalat_Arch_Shopfront", to_world(-hw, y_base, hd), to_world(hw, y_base, hd), to_world(hw, y_f1, hd), to_world(-hw, y_f1, hd), 0.0, 0.0, uv_u, 1.0)
        back_m = solid_mat if side_is_solid else facade_mat
        side_m = solid_mat if side_is_solid else facade_mat
        acc.add_quad(back_m, to_world(hw, y_base, -hd), to_world(-hw, y_base, -hd), to_world(-hw, y_f1, -hd), to_world(hw, y_f1, -hd), 0.0, 0.0, uv_u, 1.0 / 3.0)
        acc.add_quad(side_m, to_world(hw, y_base, hd), to_world(hw, y_base, -hd), to_world(hw, y_f1, -hd), to_world(hw, y_f1, hd), 0.0, 0.0, uv_v, 1.0 / 3.0)
        acc.add_quad(side_m, to_world(-hw, y_base, -hd), to_world(-hw, y_base, hd), to_world(-hw, y_f1, hd), to_world(-hw, y_f1, -hd), 0.0, 0.0, uv_v, 1.0 / 3.0)

        # Mái đón tầng trệt 3D nhô ra +0.92m (+V) + 2 cột gỗ đỡ cho căn mặt tiền rộng
        if is_hero_tier:
            awn_mat = "Dalat_Roof_PineGreen" if (seed % 2 == 0) else "Dalat_Roof_ClayTerracotta"
            aw_hw = max(1.6, hw - 0.15)
            acc.add_quad(awn_mat, to_world(-aw_hw, y_f1 - 0.34, hd + 0.92), to_world(aw_hw, y_f1 - 0.34, hd + 0.92), to_world(aw_hw, y_f1 - 0.06, hd), to_world(-aw_hw, y_f1 - 0.06, hd), 0, 0, W / 1.8, 0.8)
            acc.add_quad(awn_mat, to_world(-aw_hw, y_f1 - 0.48, hd + 0.92), to_world(aw_hw, y_f1 - 0.48, hd + 0.92), to_world(aw_hw, y_f1 - 0.34, hd + 0.92), to_world(-aw_hw, y_f1 - 0.34, hd + 0.92), 0, 0, W / 1.8, 0.15)
            acc.add_quad("Dalat_Arch_Trim_Cornice", to_world(-aw_hw, y_f1 - 0.48, hd), to_world(aw_hw, y_f1 - 0.48, hd), to_world(aw_hw, y_f1 - 0.48, hd + 0.92), to_world(-aw_hw, y_f1 - 0.48, hd + 0.92), 0, 0, 1, 1)
            if W >= 6.8 and (seed % 3 == 0):
                for pu in (-aw_hw + 0.25, aw_hw - 0.25):
                    acc.add_box("Dalat_Arch_Timber_Post", to_world, pu - 0.10, pu + 0.10, y_base, y_f1 - 0.48, hd + 0.68, hd + 0.88, skip_top=True, skip_bottom=True)

        uv_vy = upper_floors / 3.0
        acc.add_quad(facade_mat, to_world(-hw, y_f1, hd), to_world(hw, y_f1, hd), to_world(hw, y_top, hd), to_world(-hw, y_top, hd), 0.0, 0.0, uv_u, uv_vy)
        acc.add_quad(facade_mat, to_world(hw, y_f1, -hd), to_world(-hw, y_f1, -hd), to_world(-hw, y_top, -hd), to_world(hw, y_top, -hd), 0.0, 0.0, uv_u, uv_vy)
        acc.add_quad(side_m, to_world(hw, y_f1, hd), to_world(hw, y_f1, -hd), to_world(hw, y_top, -hd), to_world(hw, y_top, hd), 0.0, 0.0, uv_v, uv_vy)
        acc.add_quad(side_m, to_world(-hw, y_f1, -hd), to_world(-hw, y_f1, hd), to_world(-hw, y_top, hd), to_world(-hw, y_top, -hd), 0.0, 0.0, uv_v, uv_vy)
    else:
        uv_vy = n_floors / 3.0
        side_m = solid_mat if (W < 3.8 or D < 3.8) else facade_mat
        acc.add_quad(facade_mat, to_world(-hw, y_base, hd), to_world(hw, y_base, hd), to_world(hw, y_top, hd), to_world(-hw, y_top, hd), 0.0, 0.0, uv_u, uv_vy)
        acc.add_quad(facade_mat, to_world(hw, y_base, -hd), to_world(-hw, y_base, -hd), to_world(-hw, y_top, -hd), to_world(hw, y_top, -hd), 0.0, 0.0, uv_u, uv_vy)
        acc.add_quad(side_m, to_world(hw, y_base, hd), to_world(hw, y_base, -hd), to_world(hw, y_top, -hd), to_world(hw, y_top, hd), 0.0, 0.0, uv_v, uv_vy)
        acc.add_quad(side_m, to_world(-hw, y_base, -hd), to_world(-hw, y_base, hd), to_world(-hw, y_top, hd), to_world(-hw, y_top, -hd), 0.0, 0.0, uv_v, uv_vy)

        # Cột gỗ đỡ mái hiên cho bungalow / nhà vườn vùng ven có hiên nhỏ
        if arch_type == "hillside_bungalow" and W >= 5.2 and (seed % 2 == 0) and (is_hero_tier or is_legacy_outer):
            ph_y = y_base + 2.85
            p_hw = min(hw * 0.45, 2.1)
            acc.add_quad(roof_mat, to_world(-p_hw, ph_y - 0.25, hd + 1.1), to_world(p_hw, ph_y - 0.25, hd + 1.1), to_world(p_hw, ph_y + 0.05, hd), to_world(-p_hw, ph_y + 0.05, hd), 0, 0, p_hw, 0.8)
            for pu in (-p_hw + 0.18, p_hw - 0.18):
                acc.add_box("Dalat_Arch_Timber_Post", to_world, pu - 0.09, pu + 0.09, y_base, ph_y - 0.25, hd + 0.85, hd + 1.03, skip_top=True, skip_bottom=True)

    # 3. Biệt thự cánh L & tường rào đá thấp phía trước sân ở lõi trung tâm
    if arch_type == "villa_l_wing" and is_hero_tier:
        w_wing = min(hw * 0.56, 3.6)
        u_off = (0.32 if (seed % 2 == 0) else -0.32) * hw
        w_y_top = y_base + max(1, n_floors - 1) * 3.3
        w_v1 = hd + 2.35
        acc.add_box("Dalat_Arch_Foundation_SplitStone", to_world, u_off - w_wing, u_off + w_wing, y_foot_bot, y_base, hd, w_v1 + 0.08, skip_top=True, skip_bottom=True)
        acc.add_quad(facade_mat, to_world(u_off - w_wing, y_base, w_v1), to_world(u_off + w_wing, y_base, w_v1), to_world(u_off + w_wing, w_y_top, w_v1), to_world(u_off - w_wing, w_y_top, w_v1), 0, 0, max(1, round((2 * w_wing) / 3.2)) / 3.0, max(1, n_floors - 1) / 3.0)
        acc.add_quad(solid_mat, to_world(u_off + w_wing, y_base, w_v1), to_world(u_off + w_wing, y_base, hd), to_world(u_off + w_wing, w_y_top, hd), to_world(u_off + w_wing, w_y_top, w_v1), 0, 0, 1, 1)
        acc.add_quad(solid_mat, to_world(u_off - w_wing, y_base, hd), to_world(u_off - w_wing, y_base, w_v1), to_world(u_off - w_wing, w_y_top, w_v1), to_world(u_off - w_wing, w_y_top, hd), 0, 0, 1, 1)
        w_pk = w_y_top + 1.55
        acc.add_quad(roof_mat, to_world(u_off + w_wing + 0.35, w_y_top - 0.05, w_v1 + 0.35), to_world(u_off + w_wing + 0.35, w_y_top - 0.05, hd), to_world(u_off, w_pk, hd), to_world(u_off, w_pk, w_v1 + 0.35), 0, 0, 1, 1)
        acc.add_quad(roof_mat, to_world(u_off - w_wing - 0.35, w_y_top - 0.05, hd), to_world(u_off - w_wing - 0.35, w_y_top - 0.05, w_v1 + 0.35), to_world(u_off, w_pk, w_v1 + 0.35), to_world(u_off, w_pk, hd), 0, 0, 1, 1)
        acc.add_tri(solid_mat, to_world(u_off - w_wing, w_y_top, w_v1), to_world(u_off + w_wing, w_y_top, w_v1), to_world(u_off, w_pk, w_v1), (0, 0), (1, 0), (0.5, 0.5))

    if is_hero_tier and not is_partywall and W >= 10.5 and D >= 10.0 and (seed % 4 == 0):
        # Tường rào đá thấp trước sân biệt thự có chừa lối cổng ở giữa
        fence_v = hd + 2.8
        fy_bot = y_min - 0.5
        fy_top = sampler.sample(cx + fence_v * ev_x, cz + fence_v * ev_z) + 0.85
        if fy_top > fy_bot + 0.4:
            acc.add_box("Dalat_Arch_Foundation_SplitStone", to_world, -hw, -1.25, fy_bot, fy_top, fence_v - 0.11, fence_v + 0.11, skip_bottom=True)
            acc.add_box("Dalat_Arch_Foundation_SplitStone", to_world, 1.25, hw, fy_bot, fy_top, fence_v - 0.11, fence_v + 0.11, skip_bottom=True)

    # 4. Gờ phào cổ mái & Ban công nhô 3D mặt tiền + Bồn hoa ban công
    if is_hero_tier:
        acc.add_box("Dalat_Arch_Trim_Cornice", to_world, -hw - 0.12, hw + 0.12, y_top - 0.16, y_top + 0.04, -hd - 0.12, hd + 0.12, skip_bottom=True, skip_top=True)

    show_balcony = (is_mid_tier or (is_legacy_outer and (seed % 2 == 0))) and n_floors >= 2 and W >= 3.8
    if show_balcony:
        bal_hw = min(hw - 0.35, max(1.35, hw * 0.72 if arch_type in ("shophouse", "hotel_parapet", "townhouse_gable") else min(2.1, hw * 0.48)))
        bal_depth = 0.85
        rail_h = 0.90
        v_bal = hd + bal_depth
        u_rail_w = (2.0 * bal_hw) / 2.4
        u_rail_d = bal_depth / 2.4
        for fi in range(1, n_floors):
            if (not is_hero_tier or is_legacy_outer) and fi > 1:
                continue
            if arch_type == "villa_l_wing" and fi > 1:
                continue
            yb = y_base + (ground_h if (arch_type in ("shophouse", "hotel_parapet") and not is_legacy_outer) else 3.35) + (fi - 1) * 3.3
            acc.add_box("Dalat_Arch_Trim_Cornice", to_world, -bal_hw, bal_hw, yb - 0.16, yb, hd, v_bal)
            acc.add_quad("Dalat_Arch_Balcony_Railing", to_world(-bal_hw, yb, v_bal), to_world(bal_hw, yb, v_bal), to_world(bal_hw, yb + rail_h, v_bal), to_world(-bal_hw, yb + rail_h, v_bal), 0.0, 0.0, u_rail_w, 1.0)
            acc.add_quad("Dalat_Arch_Balcony_Railing", to_world(bal_hw, yb, v_bal), to_world(bal_hw, yb, hd), to_world(bal_hw, yb + rail_h, hd), to_world(bal_hw, yb + rail_h, v_bal), 0.0, 0.0, u_rail_d, 1.0)
            acc.add_quad("Dalat_Arch_Balcony_Railing", to_world(-bal_hw, yb, hd), to_world(-bal_hw, yb, v_bal), to_world(-bal_hw, yb + rail_h, v_bal), to_world(-bal_hw, yb + rail_h, hd), 0.0, 0.0, u_rail_d, 1.0)
            # Bồn hoa cây xanh nhỏ đặt mép ngoài ban công tầng 2 ở vùng trung tâm
            if is_hero_tier and fi == 1 and bal_hw >= 1.25 and (seed % 2 == 0):
                pl_hw = min(bal_hw * 0.52, 1.35)
                acc.add_box("Dalat_Arch_Planter_Foliage", to_world, -pl_hw, pl_hw, yb + 0.72, yb + 1.04, v_bal - 0.10, v_bal + 0.18, skip_bottom=True)

    # 5. Hệ mái & Chi tiết trên mái
    if arch_type == "hotel_parapet":
        acc.add_quad("Dalat_Arch_ConcreteSlab", to_world(-hw, y_top, hd), to_world(hw, y_top, hd), to_world(hw, y_top, -hd), to_world(-hw, y_top, -hd), 0, 0, W / 3.4, D / 3.4)
        ph, pt = 0.68, 0.24
        acc.add_box(solid_mat, to_world, -hw, hw, y_top, y_top + ph, hd - pt, hd, skip_bottom=True)
        acc.add_box(solid_mat, to_world, -hw, hw, y_top, y_top + ph, -hd, -hd + pt, skip_bottom=True)
        acc.add_box(solid_mat, to_world, hw - pt, hw, y_top, y_top + ph, -hd + pt, hd - pt, skip_bottom=True)
        acc.add_box(solid_mat, to_world, -hw, -hw + pt, y_top, y_top + ph, -hd + pt, hd - pt, skip_bottom=True)
        if is_hero_tier and W >= 4.2 and D >= 5.0:
            thw, thd = min(1.3, hw * 0.38), min(1.5, hd * 0.32)
            acc.add_box(solid_mat, to_world, -thw, thw, y_top, y_top + 2.25, -hd + 0.6, -hd + 0.6 + thd * 2.0, skip_bottom=True)
            acc.add_box("Dalat_Arch_ConcreteSlab", to_world, -thw - 0.18, thw + 0.18, y_top + 2.25, y_top + 2.40, -hd + 0.42, -hd + 0.78 + thd * 2.0)
            acc.add_box("Dalat_Roof_ZincSilver", to_world, -0.55, 0.55, y_top + 2.48, y_top + 3.25, -hd + 0.8, -hd + 1.9, skip_bottom=True)
            if hd >= 4.0:
                sp_w = min(1.4, hw * 0.45)
                acc.add_quad("Dalat_Roof_HighlandBlue", to_world(-sp_w, y_top + 0.18, 0.9), to_world(sp_w, y_top + 0.18, 0.9), to_world(sp_w, y_top + 0.78, 0.0), to_world(-sp_w, y_top + 0.78, 0.0), 0, 0, 1, 1)
    else:
        ridge_h = max(1.35, min(3.3, min(W, D) * (0.28 if arch_type != "villa_mansard" else 0.30)))
        overhang = 0.48 if arch_type in ("villa_mansard", "villa_l_wing") else 0.35
        if arch_type == "villa_mansard" and not is_legacy_outer:
            rk = "mansard"
        elif arch_type in ("hillside_bungalow", "villa_l_wing"):
            rk = "hip"
        else:
            rk = "gable" if (seed % 3 != 0) else "hip"
        ridge_along_u = W >= D
        v22.add_pitched_roof_with_eaves(acc, roof_mat, solid_mat, to_world, hw, hd, y_top, ridge_h, overhang, rk, ridge_along_u)
        if is_hero_tier:
            v22.add_dormer_and_chimney(acc, roof_mat, facade_mat, solid_mat, to_world, hw, hd, y_top, ridge_h, rk, seed)


def run_osm_quad_tiles(
    tids: list[str],
    sampler: TerrainSurfaceSampler,
    forbidden_boxes: list[tuple[float, float, float, float]],
    water_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    results = []
    for tid in tids:
        t0 = time.time()
        ix, iy, tile_cx, tile_cz = v22.parse_tile_center(tid)
        min_x = tile_cx - v22.HALF_TILE_M
        min_z = tile_cz - v22.HALF_TILE_M
        ring_dist = max(abs(ix), abs(iy))
        is_core_ring01 = ring_dist <= 3
        if ring_dist <= 1 or tid in ("T_E02_N01", "T_W02_N00", "T_E00_S02"):
            detail_tier = 2
        elif ring_dist <= 3:
            detail_tier = 1
        else:
            detail_tier = 0

        raw_houses: list[dict[str, Any]] = []
        greenhouses_by_q: dict[str, list[Any]] = {}
        for q in ("Q1", "Q2", "Q3", "Q4"):
            rel_p = f"assets/osm_true_buildings/osm_buildings_{tid}_{q}.glb"
            raw_b = git_show_bytes("67ae365", rel_p)
            if raw_b is None:
                raw_b = (OSM_BLDG_DIR / f"osm_buildings_{tid}_{q}.glb").read_bytes()
            hs, ghs = extract_houses_and_greenhouses_from_bytes(raw_b)
            raw_houses.extend(hs)
            greenhouses_by_q[q] = ghs

        houses = v22.subdivide_rowhouses(raw_houses) if detail_tier >= 2 else raw_houses
        has_roads = (ROAD_DIR / f"osm_real_roads_{tid}.glb").exists()
        forbid_mask, road_mask, sat_arr = v22.rasterize_water_and_roads_for_tile(tid, min_x, min_z, water_records, forbidden_boxes)
        if has_roads:
            v22.orient_houses_to_nearest_road(houses, road_mask, min_x, min_z)

        infill_houses: list[dict[str, Any]] = []
        if has_roads and is_core_ring01:
            # Tăng giới hạn nhà infill ở 9 ô lõi v2.3: T_E00_N00 -> 850, RING_0 -> 580, RING_1 -> 240
            infill_houses = generate_road_aligned_infill_v23(tid, ix, iy, min_x, min_z, houses, forbid_mask, road_mask, sat_arr, sampler)
            houses.extend(infill_houses)

        accs = {q: v22.MeshAccumulator() for q in ("Q1", "Q2", "Q3", "Q4")}
        for h in houses:
            qx = 0 if h["cx"] < tile_cx else 1
            qz = 0 if h["cz"] < tile_cz else 1
            qname = ("Q1", "Q2", "Q3", "Q4")[qz * 2 + qx]
            build_detailed_house_v23(accs[qname], h, sampler, detail_tier, is_legacy_outer=False)

        for q, ghs in greenhouses_by_q.items():
            for pos, norm, uv, idx in ghs:
                accs[q].add_raw("Dalat_P2_Greenhouse_Poly_Blend80", pos, norm, uv, idx)

        tot_tris = 0
        tot_bytes = 0
        for q in ("Q1", "Q2", "Q3", "Q4"):
            out_p = OSM_BLDG_DIR / f"osm_buildings_{tid}_{q}.glb"
            if len(accs[q].buckets) == 0:
                accs[q].add_box("Dalat_Arch_Foundation_SplitStone", lambda u, y, v: np.array([tile_cx, sampler.sample(tile_cx, tile_cz) - 5.0, tile_cz], dtype=np.float32) + np.array([u, y, v], dtype=np.float32), -0.1, 0.1, 0.0, 0.1, -0.1, 0.1)
            st = accs[q].write_glb(out_p, f"{tid}_{q}")
            tot_tris += st["triangles"]
            tot_bytes += st["size_bytes"]

        # Dọn cây xanh đọc từ bản sạch 67ae365 theo tập footprint nhà mới
        culled_trees = 0
        veg_fp = VEG_DIR / f"instances_{tid}.json"
        if infill_houses and veg_fp.exists():
            raw_v = git_show_bytes("67ae365", f"assets/vegetation/instances_{tid}.json")
            v_text = raw_v.decode("utf-8") if raw_v else veg_fp.read_text(encoding="utf-8")
            occ_im = Image.new("L", (2000, 2000), 0)
            od = ImageDraw.Draw(occ_im)
            for h in infill_houses:
                ca, sa = math.cos(h["angle"]), math.sin(h["angle"])
                hw_b, hd_b = 0.5 * h["w"] + 1.2, 0.5 * h["d"] + 1.2
                pts = [((h["cx"] + su * ca - sv * sa) - min_x, (h["cz"] + su * sa + sv * ca) - min_z) for su, sv in ((-hw_b, -hd_b), (hw_b, -hd_b), (hw_b, hd_b), (-hw_b, hd_b))]
                od.polygon(pts, fill=255)
            occ_arr = np.asarray(occ_im) > 127
            vdoc = json.loads(v_text)
            inst_key = "instances" if "instances" in vdoc else None
            arr = vdoc.get("instances") if inst_key else vdoc
            if isinstance(arr, list):
                kept = []
                for it in arr:
                    if isinstance(it, list) and len(it) >= 2:
                        vx_m, vy_n = float(it[0]), float(it[1])
                    elif isinstance(it, dict):
                        vx_m = float(it.get("x_m", it.get("x", 0.0)))
                        vy_n = float(it.get("y_m", it.get("y", 0.0)))
                    else:
                        kept.append(it)
                        continue
                    px_i = int(round(vx_m - min_x))
                    pz_i = int(round((-vy_n) - min_z))
                    if 0 <= px_i < 2000 and 0 <= pz_i < 2000 and occ_arr[pz_i, px_i]:
                        culled_trees += 1
                    else:
                        kept.append(it)
                if inst_key:
                    vdoc["instances"] = kept
                    if "count" in vdoc:
                        vdoc["count"] = len(kept)
                else:
                    vdoc = kept
                veg_fp.write_text(json.dumps(vdoc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        results.append({
            "tile_id": tid,
            "raw_osm": len(raw_houses),
            "infill_added": len(infill_houses),
            "total_houses": len(houses),
            "total_tris": tot_tris,
            "total_mb": round(tot_bytes / (1024**2), 2),
            "culled_trees": culled_trees,
            "elapsed_s": round(time.time() - t0, 2),
        })
        print(f"  [OSM_V23] {tid}: {len(raw_houses)}->{len(houses)} nhà (+{len(infill_houses)}), {tot_tris} tris, {round(tot_bytes/(1024**2),2)} MB, -cây={culled_trees} ({round(time.time()-t0,2)}s)", flush=True)
    return results


def generate_road_aligned_infill_v23(
    tid: str,
    ix: int,
    iy: int,
    min_x: float,
    min_z: float,
    existing_houses: list[dict[str, Any]],
    forbid_mask: np.ndarray,
    road_mask: np.ndarray,
    sat_arr: np.ndarray | None,
    sampler: TerrainSurfaceSampler,
) -> list[dict[str, Any]]:
    """Tương tự v2.2 nhưng mở rộng trần infill tại T_E00_N00 (850 căn) và 8 ô RING_0 (580 căn)."""
    if not np.any(road_mask):
        return []
    n_px = 2000
    occ_im = Image.new("L", (n_px, n_px), 0)
    o_draw = ImageDraw.Draw(occ_im)
    for h in existing_houses:
        ca, sa = math.cos(h["angle"]), math.sin(h["angle"])
        hw, hd = 0.5 * h["w"] + 1.3, 0.5 * h["d"] + 1.3
        pts = [((h["cx"] + su * ca - sv * sa) - min_x, (h["cz"] + su * sa + sv * ca) - min_z) for su, sv in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))]
        o_draw.polygon(pts, fill=255)

    blocked = forbid_mask | (np.asarray(occ_im) > 127)
    dist, indices = ndi.distance_transform_edt(~road_mask, return_indices=True)
    corridor = (~blocked) & (dist >= 4.5) & (dist <= 15.0)
    zs_c, xs_c = np.where(corridor)
    if len(zs_c) == 0:
        return []

    keep_step = (zs_c % 3 == 0) & (xs_c % 3 == 0)
    zs_c, xs_c = zs_c[keep_step], xs_c[keep_step]

    ring_dist = max(abs(ix), abs(iy))
    if tid == "T_E00_N00":
        max_new = 850
    elif ring_dist <= 1:
        max_new = 580
    else:
        max_new = 240

    rng = np.random.default_rng(abs(hash(tid + "_v23")) % (2**31))
    order = rng.permutation(len(zs_c))
    placed_mask = blocked.copy()
    new_houses: list[dict[str, Any]] = []

    if sat_arr is not None:
        r_ch = sat_arr[..., 0].astype(np.float32)
        g_ch = sat_arr[..., 1].astype(np.float32)
        b_ch = sat_arr[..., 2].astype(np.float32)
        lum = 0.299 * r_ch + 0.587 * g_ch + 0.114 * b_ch
        veg_bad = ((g_ch > r_ch * 1.07) & (g_ch > b_ch * 1.09) & (lum < 142.0)) | ((b_ch > r_ch * 1.08) & (lum < 85.0))
    else:
        veg_bad = np.zeros((n_px, n_px), dtype=bool)

    for idx_k in order:
        if len(new_houses) >= max_new:
            break
        gz, gx = int(zs_c[idx_k]), int(xs_c[idx_k])
        if placed_mask[gz, gx]:
            continue
        rz, rx = int(indices[0, gz, gx]), int(indices[1, gz, gx])
        vx, vz = float(rx - gx), float(rz - gz)
        if math.hypot(vx, vz) < 4.5:
            continue
        ang = math.atan2(-vx, vz)
        ca, sa = math.cos(ang), math.sin(ang)

        if ring_dist <= 1:
            w_lot = float(rng.uniform(5.0, 8.2))
            d_lot = float(rng.uniform(9.2, 13.6))
            floors = int(rng.choice([2, 2, 3, 3, 4]))
        else:
            w_lot = float(rng.uniform(6.2, 9.6))
            d_lot = float(rng.uniform(8.8, 12.6))
            floors = int(rng.choice([1, 2, 2, 3]))

        hw, hd = 0.5 * w_lot, 0.5 * d_lot
        cx, cz = min_x + gx, min_z + gz
        if cx - hw - 2 < min_x or cx + hw + 2 > min_x + n_px or cz - hd - 2 < min_z or cz + hd + 2 > min_z + n_px:
            continue

        bad = False
        corner_ys = []
        for su in (-hw, 0.0, hw):
            for sv in (-hd, 0.0, hd):
                px_m = cx + su * ca - sv * sa
                pz_m = cz + su * sa + sv * ca
                ix_p, iz_p = int(round(px_m - min_x)), int(round(pz_m - min_z))
                if not (1 <= ix_p < n_px - 1 and 1 <= iz_p < n_px - 1) or placed_mask[iz_p, ix_p]:
                    bad = True
                    break
                if abs(su) > 0 and abs(sv) > 0:
                    corner_ys.append(sampler.sample(px_m, pz_m))
            if bad:
                break
        if bad or (corner_ys and (max(corner_ys) - min(corner_ys)) > 6.5):
            continue

        xs_c4 = [cx + su * ca - sv * sa - min_x for su in (-hw, hw) for sv in (-hd, hd)]
        zs_c4 = [cz + su * sa + sv * ca - min_z for su in (-hw, hw) for sv in (-hd, hd)]
        x0, x1 = max(0, int(min(xs_c4))), min(n_px, int(max(xs_c4)) + 1)
        z0, z1 = max(0, int(min(zs_c4))), min(n_px, int(max(zs_c4)) + 1)
        if np.any(placed_mask[z0:z1, x0:x1]):
            step_bad = False
            for uu in np.linspace(-hw, hw, 4):
                for vv in np.linspace(-hd, hd, 4):
                    if placed_mask[int(round(cz + uu * sa + vv * ca - min_z)), int(round(cx + uu * ca - vv * sa - min_x))]:
                        step_bad = True
                        break
                if step_bad:
                    break
            if step_bad:
                continue

        sub_veg = veg_bad[z0:z1, x0:x1]
        if sub_veg.size > 0 and float(sub_veg.mean()) > 0.42:
            continue

        new_houses.append({
            "cx": cx,
            "cz": cz,
            "w": w_lot,
            "d": d_lot,
            "angle": ang,
            "h_wall": floors * 3.3,
            "source": "infill",
            "rowhouse_partywall": False,
        })
        poly_pts = [((cx + su * ca - sv * sa - min_x), (cz + su * sa + sv * ca - min_z)) for su, sv in ((-hw - 0.7, -hd - 0.7), (hw + 0.7, -hd - 0.7), (hw + 0.7, hd + 0.7), (-hw - 0.7, hd + 0.7))]
        p_im = Image.fromarray(placed_mask[z0:z1, x0:x1].astype(np.uint8) * 255, mode="L")
        ImageDraw.Draw(p_im).polygon([(px - x0, pz - z0) for px, pz in poly_pts], fill=255)
        placed_mask[z0:z1, x0:x1] = np.asarray(p_im) > 127

    return new_houses


def run_legacy_bt_files(files: list[str], sampler: TerrainSurfaceSampler) -> list[dict[str, Any]]:
    results = []
    for fn in files:
        t0 = time.time()
        fp = LEGACY_BT_DIR / fn
        if not fp.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp building_tiles: {fp}")
        # Đọc từ bản 6a6b075 (giữ nguyên toàn bộ bước căn chỉnh DEM ở v2.1) để lũy đẳng an toàn
        raw_b = git_show_bytes("6a6b075", f"assets/building_tiles/{fn}")
        if raw_b is None:
            raw_b = fp.read_bytes()
        houses, greenhouses = extract_houses_and_greenhouses_from_bytes(raw_b)

        tid = fn.replace("buildings_", "").replace(".glb", "")
        _, _, tile_cx, tile_cz = v22.parse_tile_center(tid)

        acc = v22.MeshAccumulator()
        for h in houses:
            build_detailed_house_v23(acc, h, sampler, detail_tier=0, is_legacy_outer=True)
        for pos, norm, uv, idx in greenhouses:
            acc.add_raw("Dalat_P2_Greenhouse_Poly_Blend80", pos, norm, uv, idx)
        if len(acc.buckets) == 0:
            acc.add_box("Dalat_Arch_Foundation_SplitStone", lambda u, y, v: np.array([tile_cx, sampler.sample(tile_cx, tile_cz) - 5.0, tile_cz], dtype=np.float32) + np.array([u, y, v], dtype=np.float32), -0.1, 0.1, 0.0, 0.1, -0.1, 0.1)

        st = acc.write_glb(fp, tid)
        results.append({
            "file": fn,
            "tile_id": tid,
            "houses_upgraded": len(houses),
            "greenhouse_groups": len(greenhouses),
            "triangles": st["triangles"],
            "size_mb": round(st["size_bytes"] / (1024**2), 3),
            "elapsed_s": round(time.time() - t0, 2),
        })
        print(f"  [BT_V23] {fn}: {len(houses)} nhà (+{len(greenhouses)} nhà kính), {st['triangles']} tris, {round(st['size_bytes']/(1024**2),2)} MB ({round(time.time()-t0,2)}s)", flush=True)
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="Worker v2.3 cho 20 nhóm subagent nâng cấp 190 ô nhà dân")
    ap.add_argument("--mode", required=True, choices=["osm_quad", "legacy_bt"])
    ap.add_argument("--tiles", nargs="*", default=[])
    ap.add_argument("--files", nargs="*", default=[])
    ap.add_argument("--shard-id", default="shard")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    t0 = time.time()
    sampler = TerrainSurfaceSampler()

    if args.mode == "osm_quad":
        if not args.tiles:
            raise ValueError("Cần truyền --tiles cho --mode osm_quad")
        forbidden_boxes, water_records = v22.collect_global_context_specs()
        items = run_osm_quad_tiles(args.tiles, sampler, forbidden_boxes, water_records)
    else:
        if not args.files:
            raise ValueError("Cần truyền --files cho --mode legacy_bt")
        items = run_legacy_bt_files(args.files, sampler)

    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    summary = {
        "shard_id": args.shard_id,
        "mode": args.mode,
        "passed": True,
        "items_count": len(items),
        "elapsed_s": round(time.time() - t0, 2),
        "updated_at": datetime.datetime.now(tz_vn).isoformat(timespec="seconds"),
        "items": items,
    }
    if args.report:
        rp = pathlib.Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE {args.shard_id}] mode={args.mode} items={len(items)} in {summary['elapsed_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
