#!/usr/bin/env python3
"""
upgrade_residential_v24_worker.py — Worker nâng cấp chi tiết ban công, lan can & sân thượng Đà Lạt 3D (v2.4)
- Kế thừa 100% hệ mặt đứng 6 phong cách, infill mật độ cao, lọc cây xanh & nguồn gốc sạch (67ae365 / 6a6b075)
- Nâng cấp toàn diện ban công trên cả 190 ô nhà dân (57 ô lõi OSM + 133 ô vùng ven):
  + 4 hệ lan can PBR xuyên thấu (Sắt mỹ thuật, Con tiện đá, Nan gỗ thông, Kính cường lực khung thép)
  + Sàn ban công dày 0.18m + 2-3 dầm công-xôn vát chéo 3D + trụ góc & tay vịn trên 3D
  + Khung cửa đôi đi ra ban công ở lõi trung tâm, biến thể ban công góc L & ban công Pháp Juliet
  + Bồn hoa 2 lớp (chậu đất nung + lá xanh + cụm hoa hồng đỏ / cẩm tú cầu xanh)
  + Sân thượng lan can thoáng + giàn lam gỗ Pergola cho khách sạn/nhà phố mái bằng
- Dùng ScopedTerrainSampler (< 100 MB RAM) và single-thread BLAS cho 14 subagent chạy song song.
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
import time
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24  # noqa: E402
import upgrade_residential_buildings_v22 as v22  # noqa: E402
import upgrade_residential_v23_worker as v23  # noqa: E402

# Đăng ký bổ sung 7 vật liệu v2.4 vào từ điển vật liệu của v22 để MeshAccumulator.write_glb xuất chuẩn GLTF PBR
EXTRA_MATERIALS_V24: dict[str, dict[str, Any]] = {
    "Dalat_Arch_Balcony_Balustrade": {
        "baseColorFactor": [0.92, 0.89, 0.82, 1.0],
        "roughnessFactor": 0.74,
        "metallicFactor": 0.04,
    },
    "Dalat_Arch_Balcony_WoodSlat": {
        "baseColorFactor": [0.78, 0.55, 0.34, 1.0],
        "roughnessFactor": 0.62,
        "metallicFactor": 0.12,
    },
    "Dalat_Arch_Balcony_GlassSteel": {
        "baseColorFactor": [0.84, 0.93, 0.96, 1.0],
        "roughnessFactor": 0.24,
        "metallicFactor": 0.42,
    },
    "Dalat_Arch_Handrail_Iron": {
        "baseColorFactor": [0.16, 0.18, 0.21, 1.0],
        "roughnessFactor": 0.42,
        "metallicFactor": 0.65,
    },
    "Dalat_Arch_Planter_Box": {
        "baseColorFactor": [0.68, 0.42, 0.30, 1.0],
        "roughnessFactor": 0.80,
        "metallicFactor": 0.02,
    },
    "Dalat_Arch_Planter_Bloom_Rose": {
        "baseColorFactor": [0.88, 0.22, 0.34, 1.0],
        "roughnessFactor": 0.72,
        "metallicFactor": 0.02,
    },
    "Dalat_Arch_Planter_Bloom_Hydrangea": {
        "baseColorFactor": [0.42, 0.62, 0.94, 1.0],
        "roughnessFactor": 0.70,
        "metallicFactor": 0.02,
    },
}
v22.MATERIAL_DEFS.update(EXTRA_MATERIALS_V24)

OSM_BLDG_DIR = v24.OSM_BLDG_DIR
LEGACY_BT_DIR = v24.LEGACY_BT_DIR
ROAD_DIR = v24.ROADS_DIR
VEG_DIR = v24.ASSETS_DIR / "vegetation"


def _pick_railing_style(arch_type: str, facade_mat: str, seed: int) -> tuple[str, str]:
    """Chọn cặp (vật liệu tấm lan can PBR, vật liệu trụ & tay vịn 3D) hài hòa phong cách công trình."""
    if arch_type == "villa_mansard" or "Ochre" in facade_mat:
        if seed % 3 != 0:
            return "Dalat_Arch_Balcony_Balustrade", "Dalat_Arch_Trim_Cornice"
        return "Dalat_Arch_Balcony_Railing", "Dalat_Arch_Handrail_Iron"
    if "Chalet" in facade_mat or "Brick" in facade_mat or arch_type == "hillside_bungalow":
        if seed % 3 != 0:
            return "Dalat_Arch_Balcony_WoodSlat", "Dalat_Arch_Timber_Post"
        return "Dalat_Arch_Balcony_Railing", "Dalat_Arch_Handrail_Iron"
    if "Modern" in facade_mat or arch_type == "hotel_parapet":
        if seed % 4 != 0:
            return "Dalat_Arch_Balcony_GlassSteel", "Dalat_Arch_Handrail_Iron"
        return "Dalat_Arch_Balcony_WoodSlat", "Dalat_Arch_Timber_Post"
    pool = [
        ("Dalat_Arch_Balcony_Railing", "Dalat_Arch_Handrail_Iron"),
        ("Dalat_Arch_Balcony_Balustrade", "Dalat_Arch_Trim_Cornice"),
        ("Dalat_Arch_Balcony_WoodSlat", "Dalat_Arch_Timber_Post"),
        ("Dalat_Arch_Balcony_GlassSteel", "Dalat_Arch_Handrail_Iron"),
    ]
    return pool[(seed // 5) % len(pool)]


def _add_balcony_planter_v24(
    acc: v22.MeshAccumulator,
    to_world,
    u_min: float,
    u_max: float,
    y_rail_top: float,
    v_min: float,
    v_max: float,
    seed: int,
) -> None:
    """Dựng bồn hoa 2 lớp (chậu đất nung + lá xanh + cụm hoa hồng/cẩm tú cầu) trên ban công."""
    # Lớp 1: Bồn chậu đá/gốm đất nung
    acc.add_box("Dalat_Arch_Planter_Box", to_world, u_min, u_max, y_rail_top - 0.24, y_rail_top - 0.04, v_min, v_max, skip_bottom=True)
    # Lớp 2: Tán lá xanh nhô cao hơn chậu
    acc.add_box(
        "Dalat_Arch_Planter_Foliage",
        to_world,
        u_min - 0.03,
        u_max + 0.03,
        y_rail_top - 0.06,
        y_rail_top + 0.14,
        v_min - 0.03,
        v_max + 0.03,
        skip_bottom=True,
    )
    # Lớp 3: Dải hoa hồng đỏ hoặc cẩm tú cầu xanh nở rộ liên tục trên tán lá (gọn đỉnh)
    bloom_mat = "Dalat_Arch_Planter_Bloom_Rose" if (seed % 2 == 0) else "Dalat_Arch_Planter_Bloom_Hydrangea"
    vc = 0.5 * (v_min + v_max)
    u0_b = min(u_min + 0.06, 0.5 * (u_min + u_max) - 0.12)
    u1_b = max(u_max - 0.06, 0.5 * (u_min + u_max) + 0.12)
    acc.add_box(
        bloom_mat,
        to_world,
        u0_b,
        u1_b,
        y_rail_top + 0.09,
        y_rail_top + 0.21,
        vc - 0.10,
        vc + 0.10,
        skip_bottom=True,
    )


def _add_corbel_bracket(
    acc: v22.MeshAccumulator,
    to_world,
    uc: float,
    yb_bot: float,
    v_wall: float,
    v_tip: float,
    drop: float = 0.26,
    half_t: float = 0.075,
) -> None:
    """Dựng dầm công-xôn vát chéo 3D đỡ dưới bản sàn ban công (tiết kiệm tối đa đỉnh)."""
    y_low = yb_bot - drop
    # Mặt hông trái & phải dạng tam giác vát + mặt vát dưới
    acc.add_tri("Dalat_Arch_Trim_Cornice", to_world(uc - half_t, yb_bot, v_wall), to_world(uc - half_t, y_low, v_wall), to_world(uc - half_t, yb_bot, v_tip), (0, 1), (0, 0), (1, 1))
    acc.add_tri("Dalat_Arch_Trim_Cornice", to_world(uc + half_t, yb_bot, v_tip), to_world(uc + half_t, y_low, v_wall), to_world(uc + half_t, yb_bot, v_wall), (1, 1), (0, 0), (0, 1))
    acc.add_quad(
        "Dalat_Arch_Trim_Cornice",
        to_world(uc - half_t, y_low, v_wall),
        to_world(uc + half_t, y_low, v_wall),
        to_world(uc + half_t, yb_bot, v_tip),
        to_world(uc - half_t, yb_bot, v_tip),
        0,
        0,
        0.3,
        1.0,
    )


def build_detailed_house_v24(
    acc: v22.MeshAccumulator,
    house: dict[str, Any],
    sampler: v24.ScopedTerrainSampler,
    detail_tier: int,
    is_legacy_outer: bool = False,
) -> None:
    """
    Dựng hình học kiến trúc Đà Lạt v2.4:
    Giữ nguyên hệ mặt đứng, móng, mái của v2.3 và nâng cấp sâu ban công 4 kiểu lan can,
    công-xôn, trụ tay vịn 3D, cửa đôi, bồn hoa 2 lớp, góc L, Juliet & sân thượng Pergola.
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

    palette_pool = v23.CORE_FACADES_V23 if (is_hero_tier and arch_type in ("shophouse", "hotel_parapet")) else v23.HILL_FACADES_V23
    if not is_hero_tier and not is_legacy_outer:
        palette_pool = v23.CORE_FACADES_V23 if detail_tier == 1 else v23.HILL_FACADES_V23
    facade_mat, solid_mat = palette_pool[(seed // 3) % len(palette_pool)]

    if arch_type == "villa_mansard":
        facade_mat, solid_mat = [
            ("Dalat_Arch_Facade_Ochre", "Dalat_Arch_Wall_Solid_Ochre"),
            ("Dalat_Arch_Facade_Cream", "Dalat_Arch_Wall_Solid_Cream"),
            ("Dalat_Arch_Facade_Rose", "Dalat_Arch_Wall_Solid_Rose"),
        ][seed % 3]
        roof_mat = "Dalat_Roof_FrenchSlate"
    elif arch_type == "hotel_parapet":
        roof_mat = "Dalat_Arch_ConcreteSlab"
    elif arch_type == "hillside_bungalow" and (is_legacy_outer or detail_tier == 0):
        facade_mat, solid_mat = ("Dalat_Arch_Facade_Chalet", "Dalat_Arch_Wall_Solid_Chalet")
        roof_mat = "Dalat_Roof_PineGreen" if (seed % 2 == 0) else "Dalat_Roof_ClayTerracotta"
    else:
        roof_mat = v22.ROOF_MATS[(seed // 7) % len(v22.ROOF_MATS)]

    # 1. Móng đá chẻ taluy vát loe + Bậc tam cấp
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

        if arch_type == "hillside_bungalow" and W >= 5.2 and (seed % 2 == 0) and (is_hero_tier or is_legacy_outer):
            ph_y = y_base + 2.85
            p_hw = min(hw * 0.45, 2.1)
            acc.add_quad(roof_mat, to_world(-p_hw, ph_y - 0.25, hd + 1.1), to_world(p_hw, ph_y - 0.25, hd + 1.1), to_world(p_hw, ph_y + 0.05, hd), to_world(-p_hw, ph_y + 0.05, hd), 0, 0, p_hw, 0.8)
            for pu in (-p_hw + 0.18, p_hw - 0.18):
                acc.add_box("Dalat_Arch_Timber_Post", to_world, pu - 0.09, pu + 0.09, y_base, ph_y - 0.25, hd + 0.85, hd + 1.03, skip_top=True, skip_bottom=True)

    # 3. Cánh L & tường rào đá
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
        fence_v = hd + 2.8
        fy_bot = y_min - 0.5
        fy_top = y_base + 0.95
        acc.add_box("Dalat_Arch_Foundation_SplitStone", to_world, -hw, -1.25, fy_bot, fy_top, fence_v - 0.11, fence_v + 0.11, skip_bottom=True)
        acc.add_box("Dalat_Arch_Foundation_SplitStone", to_world, 1.25, hw, fy_bot, fy_top, fence_v - 0.11, fence_v + 0.11, skip_bottom=True)

    # 4. HỆ BAN CÔNG & LAN CAN CHI TIẾT V2.4 (4 loại lan can, công-xôn, trụ 3D, tay vịn, cửa đôi, bồn hoa)
    if is_hero_tier:
        acc.add_box("Dalat_Arch_Trim_Cornice", to_world, -hw - 0.12, hw + 0.12, y_top - 0.16, y_top + 0.04, -hd - 0.12, hd + 0.12, skip_bottom=True, skip_top=True)

    rail_mat, rail_trim_mat = _pick_railing_style(arch_type, facade_mat, seed)
    show_balcony = (is_mid_tier or (is_legacy_outer and (seed % 2 == 0))) and n_floors >= 2 and W >= 3.6
    if show_balcony:
        bal_hw = min(hw - 0.28, max(1.30, hw * 0.76 if arch_type in ("shophouse", "hotel_parapet", "townhouse_gable") else min(2.4, hw * 0.52)))
        bal_depth = 1.02 if arch_type in ("villa_mansard", "hotel_parapet") else 0.92
        rail_h = 0.92
        v_bal = hd + bal_depth
        u_rail_w = (2.0 * bal_hw) / 2.4
        u_rail_d = bal_depth / 2.4

        for fi in range(1, n_floors):
            if (not is_hero_tier or is_legacy_outer) and fi > 1:
                continue
            if arch_type == "villa_l_wing" and fi > 1:
                continue
            yb = y_base + (ground_h if (arch_type in ("shophouse", "hotel_parapet") and not is_legacy_outer) else 3.35) + (fi - 1) * 3.3

            # Biến thể Ban công Pháp nhỏ (Juliet) trên tầng phụ ở khu lõi
            if is_hero_tier and fi >= 2 and W >= 4.2 and (seed + fi) % 3 == 0:
                j_hw = min(bal_hw * 0.55, 0.78)
                v_j = hd + 0.28
                acc.add_box("Dalat_Arch_Trim_Cornice", to_world, -j_hw - 0.08, j_hw + 0.08, yb - 0.14, yb, hd, v_j)
                acc.add_quad(rail_mat, to_world(-j_hw, yb, v_j), to_world(j_hw, yb, v_j), to_world(j_hw, yb + rail_h, v_j), to_world(-j_hw, yb + rail_h, v_j), 0, 0, (2.0 * j_hw) / 2.4, 1.0)
                acc.add_box(rail_trim_mat, to_world, -j_hw - 0.04, j_hw + 0.04, yb + rail_h - 0.06, yb + rail_h + 0.02, v_j - 0.04, v_j + 0.04)
                continue

            # Ban công chữ L ôm góc cho biệt thự/nhà góc tại tầng 2
            wrap_l = is_mid_tier and fi == 1 and W >= 7.2 and D >= 7.2 and (not is_partywall) and (arch_type != "villa_l_wing") and (seed % 5 == 0)

            # Bản sàn ban công dày 0.18m
            acc.add_box("Dalat_Arch_Trim_Cornice", to_world, -bal_hw, bal_hw, yb - 0.18, yb, hd, v_bal)
            if wrap_l:
                v_side_start = max(-hd + 0.4, 0.0)
                acc.add_box("Dalat_Arch_Trim_Cornice", to_world, hw, hw + bal_depth, yb - 0.18, yb, v_side_start, v_bal)
                if hw - bal_hw > 0.05:
                    acc.add_box("Dalat_Arch_Trim_Cornice", to_world, bal_hw, hw, yb - 0.18, yb, hd, v_bal)

            # Dầm công-xôn vát chéo 3D đỡ ban công tầng 2 (25 ô lõi & vành đai 1)
            if is_mid_tier and fi == 1 and bal_hw >= 1.1:
                c_pos = (-bal_hw * 0.65, bal_hw * 0.65)
                for uc in c_pos:
                    _add_corbel_bracket(acc, to_world, uc, yb - 0.18, hd, hd + bal_depth * 0.84)

            # Tấm lan can PBR 3 mặt
            u_right_edge = (hw + bal_depth) if wrap_l else bal_hw
            u_front_len = u_right_edge - (-bal_hw)
            acc.add_quad(rail_mat, to_world(-bal_hw, yb, v_bal), to_world(u_right_edge, yb, v_bal), to_world(u_right_edge, yb + rail_h, v_bal), to_world(-bal_hw, yb + rail_h, v_bal), 0.0, 0.0, u_front_len / 2.4, 1.0)
            acc.add_quad(rail_mat, to_world(-bal_hw, yb, hd), to_world(-bal_hw, yb, v_bal), to_world(-bal_hw, yb + rail_h, v_bal), to_world(-bal_hw, yb + rail_h, hd), 0.0, 0.0, u_rail_d, 1.0)
            if wrap_l:
                v_side_start = max(-hd + 0.4, 0.0)
                acc.add_quad(rail_mat, to_world(u_right_edge, yb, v_bal), to_world(u_right_edge, yb, v_side_start), to_world(u_right_edge, yb + rail_h, v_side_start), to_world(u_right_edge, yb + rail_h, v_bal), 0.0, 0.0, (v_bal - v_side_start) / 2.4, 1.0)
                acc.add_quad(rail_mat, to_world(u_right_edge, yb, v_side_start), to_world(hw, yb, v_side_start), to_world(hw, yb + rail_h, v_side_start), to_world(u_right_edge, yb + rail_h, v_side_start), 0.0, 0.0, u_rail_d, 1.0)
            else:
                acc.add_quad(rail_mat, to_world(bal_hw, yb, v_bal), to_world(bal_hw, yb, hd), to_world(bal_hw, yb + rail_h, hd), to_world(bal_hw, yb + rail_h, v_bal), 0.0, 0.0, u_rail_d, 1.0)

            # Tay vịn trên 3D mặt trước + 2 trụ góc mặt trước ở khu lõi (giữ nhẹ đỉnh)
            if is_mid_tier:
                acc.add_box(rail_trim_mat, to_world, -bal_hw - 0.045, u_right_edge + 0.045, yb + rail_h - 0.06, yb + rail_h + 0.02, v_bal - 0.045, v_bal + 0.045, skip_bottom=True)
                if is_hero_tier and fi == 1:
                    acc.add_box(rail_trim_mat, to_world, -bal_hw - 0.045, -bal_hw + 0.045, yb, yb + rail_h, v_bal - 0.045, v_bal + 0.045, skip_bottom=True, skip_top=True)
                    acc.add_box(rail_trim_mat, to_world, u_right_edge - 0.045, u_right_edge + 0.045, yb, yb + rail_h, v_bal - 0.045, v_bal + 0.045, skip_bottom=True, skip_top=True)

            # Khung cửa đôi ra ban công (1 quad kính nổi tiết kiệm đỉnh tối đa ở vùng lõi)
            if is_hero_tier and fi == 1 and bal_hw >= 1.1:
                dw = min(0.72, bal_hw * 0.45)
                acc.add_quad("Dalat_Arch_Shopfront", to_world(-dw, yb, hd + 0.04), to_world(dw, yb, hd + 0.04), to_world(dw, yb + 2.15, hd + 0.04), to_world(-dw, yb + 2.15, hd + 0.04), 0.0, 0.0, 0.45, 0.65)

            # Bồn hoa 2 lớp (chậu + lá + hoa hồng/cẩm tú cầu) đặt mép ngoài ban công tầng 2
            if is_mid_tier and fi == 1 and bal_hw >= 1.2 and (seed % 2 == 0):
                pl_hw = min(bal_hw * 0.56, 1.38)
                _add_balcony_planter_v24(acc, to_world, -pl_hw, pl_hw, yb + rail_h, v_bal - 0.14, v_bal + 0.16, seed + fi)

    # 5. Hệ mái & Sân thượng lan can thoáng + Giàn lam gỗ Pergola
    if arch_type == "hotel_parapet":
        acc.add_quad("Dalat_Arch_ConcreteSlab", to_world(-hw, y_top, hd), to_world(hw, y_top, hd), to_world(hw, y_top, -hd), to_world(-hw, y_top, -hd), 0, 0, W / 3.4, D / 3.4)
        if is_mid_tier:
            pt = 0.22
            ph_base = 0.30
            acc.add_box(solid_mat, to_world, -hw, hw, y_top, y_top + ph_base, hd - pt, hd, skip_bottom=True)
            acc.add_box(solid_mat, to_world, -hw, hw, y_top, y_top + ph_base, -hd, -hd + pt, skip_bottom=True)
            acc.add_box(solid_mat, to_world, hw - pt, hw, y_top, y_top + ph_base, -hd + pt, hd - pt, skip_bottom=True)
            acc.add_box(solid_mat, to_world, -hw, -hw + pt, y_top, y_top + ph_base, -hd + pt, hd - pt, skip_bottom=True)
            # Lan can sân thượng thoáng bao 4 cạnh
            yr0 = y_top + ph_base
            yr1 = yr0 + 0.78
            vr = 0.5 * pt
            acc.add_quad(rail_mat, to_world(-hw, yr0, hd - vr), to_world(hw, yr0, hd - vr), to_world(hw, yr1, hd - vr), to_world(-hw, yr1, hd - vr), 0, 0, W / 2.4, 1.0)
            acc.add_quad(rail_mat, to_world(hw, yr0, -hd + vr), to_world(-hw, yr0, -hd + vr), to_world(-hw, yr1, -hd + vr), to_world(hw, yr1, -hd + vr), 0, 0, W / 2.4, 1.0)
            acc.add_quad(rail_mat, to_world(hw - vr, yr0, hd - vr), to_world(hw - vr, yr0, -hd + vr), to_world(hw - vr, yr1, -hd + vr), to_world(hw - vr, yr1, hd - vr), 0, 0, D / 2.4, 1.0)
            acc.add_quad(rail_mat, to_world(-hw + vr, yr0, -hd + vr), to_world(-hw + vr, yr0, hd - vr), to_world(-hw + vr, yr1, hd - vr), to_world(-hw + vr, yr1, -hd + vr), 0, 0, D / 2.4, 1.0)
            # Giàn lam gỗ Pergola & chậu hoa trên sân thượng tại lõi trung tâm
            if is_hero_tier and W >= 5.2 and D >= 5.5 and (seed % 3 == 0):
                pu = min(hw - 0.9, 1.8)
                pv0, pv1 = max(-hd + 1.4, -0.5), min(hd - 0.8, 2.2)
                if pv1 - pv0 >= 1.6:
                    for xu in (-pu, pu):
                        for zv in (pv0, pv1):
                            acc.add_box("Dalat_Arch_Timber_Post", to_world, xu - 0.08, xu + 0.08, y_top, y_top + 2.35, zv - 0.08, zv + 0.08, skip_bottom=True, skip_top=True)
                    acc.add_box("Dalat_Arch_Timber_Post", to_world, -pu - 0.15, pu + 0.15, y_top + 2.30, y_top + 2.44, pv0 - 0.07, pv0 + 0.07, skip_bottom=True)
                    acc.add_box("Dalat_Arch_Timber_Post", to_world, -pu - 0.15, pu + 0.15, y_top + 2.30, y_top + 2.44, pv1 - 0.07, pv1 + 0.07, skip_bottom=True)
                    for rj in range(3):
                        ru = -pu + (rj + 0.5) * (2.0 * pu) / 3.0
                        acc.add_box("Dalat_Arch_Timber_Post", to_world, ru - 0.05, ru + 0.05, y_top + 2.42, y_top + 2.52, pv0 - 0.2, pv1 + 0.2, skip_bottom=True)
                _add_balcony_planter_v24(acc, to_world, -min(hw * 0.45, 1.4), min(hw * 0.45, 1.4), yr1, hd - 0.25, hd + 0.05, seed + 9)
        else:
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


def _filter_greenhouse_chunks(
    pos: np.ndarray,
    norm: np.ndarray,
    uv: np.ndarray,
    idx: np.ndarray,
    road_mask: np.ndarray,
    min_x: float,
    min_z: float,
    is_inner_urban: bool,
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """Tách thành phần liên thông của lưới nhà kính và loại bỏ khối ma trùm lên mặt đường giao thông."""
    from collections import deque

    n_v = len(pos)
    if n_v == 0 or len(idx) < 3:
        return []
    tris = idx.reshape(-1, 3)
    adj: list[list[int]] = [[] for _ in range(n_v)]
    for a, b, c in tris:
        ia, ib, ic = int(a), int(b), int(c)
        adj[ia].extend((ib, ic))
        adj[ib].extend((ia, ic))
        adj[ic].extend((ia, ib))

    tri_mask = np.zeros(len(tris), dtype=bool)
    vert_to_tris: list[list[int]] = [[] for _ in range(n_v)]
    for ti, (a, b, c) in enumerate(tris):
        vert_to_tris[int(a)].append(ti)

    visited = np.zeros(n_v, dtype=bool)
    kept: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    has_road = road_mask is not None and bool(np.any(road_mask))

    for start in range(n_v):
        if visited[start] or not adj[start]:
            continue
        comp_v = []
        q = deque([start])
        visited[start] = True
        while q:
            u = q.popleft()
            comp_v.append(u)
            for nxt in adj[u]:
                if not visited[nxt]:
                    visited[nxt] = True
                    q.append(nxt)
        sub_p = pos[comp_v]
        x0, x1 = float(sub_p[:, 0].min()), float(sub_p[:, 0].max())
        z0, z1 = float(sub_p[:, 2].min()), float(sub_p[:, 2].max())
        dx, dz = x1 - x0, z1 - z0
        # Loại bỏ các lồng nhựa ma cỡ khổng lồ (> 45m) nằm ngay giữa lõi đô thị (Ngã 5 Đại Học, Phan Đình Phùng...)
        if is_inner_urban and max(dx, dz) > 45.0:
            continue
        # Loại bỏ mọi đa giác nhựa cắt ngang qua mặt đường giao thông
        if has_road:
            hits = 0
            tot_s = 0
            for sx in np.linspace(x0 + 1.0, x1 - 1.0, 5):
                for sz in np.linspace(z0 + 1.0, z1 - 1.0, 5):
                    px = int(round(float(sx) - min_x))
                    pz = int(round(float(sz) - min_z))
                    if 0 <= px < 2000 and 0 <= pz < 2000:
                        tot_s += 1
                        if road_mask[pz, px]:
                            hits += 1
            if tot_s > 0 and (hits / tot_s) > 0.12:
                continue

        comp_tris = []
        for v in comp_v:
            comp_tris.extend(vert_to_tris[v])
        if not comp_tris:
            continue
        v_map = {old_i: new_i for new_i, old_i in enumerate(comp_v)}
        sub_tris = tris[comp_tris]
        new_idx = np.array([v_map[int(k)] for k in sub_tris.ravel()], dtype=np.uint32)
        kept.append((sub_p.copy(), norm[comp_v].copy(), uv[comp_v].copy(), new_idx))
    return kept


def run_osm_quad_tiles(
    tids: list[str],
    sampler: v24.ScopedTerrainSampler,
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
            raw_b = v23.git_show_bytes("67ae365", rel_p)
            if raw_b is None:
                raw_b = (OSM_BLDG_DIR / f"osm_buildings_{tid}_{q}.glb").read_bytes()
            hs, ghs = v23.extract_houses_and_greenhouses_from_bytes(raw_b)
            raw_houses.extend(hs)
            greenhouses_by_q[q] = ghs

        houses = v22.subdivide_rowhouses(raw_houses) if detail_tier >= 2 else raw_houses
        has_roads = (ROAD_DIR / f"osm_real_roads_{tid}.glb").exists()
        forbid_mask, road_mask, sat_arr = v22.rasterize_water_and_roads_for_tile(tid, min_x, min_z, water_records, forbidden_boxes)
        if has_roads:
            v22.orient_houses_to_nearest_road(houses, road_mask, min_x, min_z)

        infill_houses: list[dict[str, Any]] = []
        if has_roads and is_core_ring01:
            infill_houses = v23.generate_road_aligned_infill_v23(tid, ix, iy, min_x, min_z, houses, forbid_mask, road_mask, sat_arr, sampler)
            houses.extend(infill_houses)

        accs = {q: v22.MeshAccumulator() for q in ("Q1", "Q2", "Q3", "Q4")}
        for h in houses:
            qx = 0 if h["cx"] < tile_cx else 1
            qz = 0 if h["cz"] < tile_cz else 1
            qname = ("Q1", "Q2", "Q3", "Q4")[qz * 2 + qx]
            build_detailed_house_v24(accs[qname], h, sampler, detail_tier, is_legacy_outer=False)

        for q, ghs in greenhouses_by_q.items():
            for pos, norm, uv, idx in ghs:
                # Lọc bỏ đa giác nhựa mờ ma (nhà kính khổng lồ/bãi xe/ngã tư bị gán nhầm trên OSM) đè lên mặt đường hoặc giữa nội đô
                kept_prims = _filter_greenhouse_chunks(pos, norm, uv, idx, road_mask, min_x, min_z, ring_dist <= 1)
                for kp, kn, ku, ki in kept_prims:
                    accs[q].add_raw("Dalat_P2_Greenhouse_Poly_Blend80", kp, kn, ku, ki)

        tot_tris = 0
        tot_bytes = 0
        for q in ("Q1", "Q2", "Q3", "Q4"):
            out_p = OSM_BLDG_DIR / f"osm_buildings_{tid}_{q}.glb"
            if len(accs[q].buckets) == 0:
                accs[q].add_box(
                    "Dalat_Arch_Foundation_SplitStone",
                    lambda u, y, v: np.array([tile_cx, sampler.sample(tile_cx, tile_cz) - 5.0, tile_cz], dtype=np.float32) + np.array([u, y, v], dtype=np.float32),
                    -0.1,
                    0.1,
                    0.0,
                    0.1,
                    -0.1,
                    0.1,
                )
            st = accs[q].write_glb(out_p, f"{tid}_{q}")
            tot_tris += st["triangles"]
            tot_bytes += st["size_bytes"]

        # Dọn cây xanh theo bản gốc sạch 67ae365
        culled_trees = 0
        veg_fp = VEG_DIR / f"instances_{tid}.json"
        if infill_houses and veg_fp.exists():
            raw_v = v23.git_show_bytes("67ae365", f"assets/vegetation/instances_{tid}.json")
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
            inst_key = "instances" if isinstance(vdoc, dict) and "instances" in vdoc else None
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
        print(f"  [OSM_V24] {tid}: {len(raw_houses)}->{len(houses)} nhà (+{len(infill_houses)}), {tot_tris} tris, {round(tot_bytes/(1024**2),2)} MB ({round(time.time()-t0,2)}s)", flush=True)
    return results


def run_legacy_bt_files(files: list[str], sampler: v24.ScopedTerrainSampler) -> list[dict[str, Any]]:
    results = []
    for fn in files:
        t0 = time.time()
        fp = LEGACY_BT_DIR / fn
        if not fp.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp building_tiles: {fp}")
        raw_b = v23.git_show_bytes("6a6b075", f"assets/building_tiles/{fn}")
        if raw_b is None:
            raw_b = fp.read_bytes()
        houses, greenhouses = v23.extract_houses_and_greenhouses_from_bytes(raw_b)

        tid = fn.replace("buildings_", "").replace(".glb", "")
        _, _, tile_cx, tile_cz = v22.parse_tile_center(tid)

        acc = v22.MeshAccumulator()
        for h in houses:
            build_detailed_house_v24(acc, h, sampler, detail_tier=0, is_legacy_outer=True)
        for pos, norm, uv, idx in greenhouses:
            acc.add_raw("Dalat_P2_Greenhouse_Poly_Blend80", pos, norm, uv, idx)
        if len(acc.buckets) == 0:
            acc.add_box(
                "Dalat_Arch_Foundation_SplitStone",
                lambda u, y, v: np.array([tile_cx, sampler.sample(tile_cx, tile_cz) - 5.0, tile_cz], dtype=np.float32) + np.array([u, y, v], dtype=np.float32),
                -0.1,
                0.1,
                0.0,
                0.1,
                -0.1,
                0.1,
            )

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
        print(f"  [BT_V24] {fn}: {len(houses)} nhà, {st['triangles']} tris, {round(st['size_bytes']/(1024**2),2)} MB ({round(time.time()-t0,2)}s)", flush=True)
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="Worker v2.4 nâng cấp ban công & lan can cho 190 ô nhà dân")
    ap.add_argument("--shard", type=int, default=0, help="Chạy tự động theo shard_id (1..14)")
    ap.add_argument("--mode", choices=["osm_quad", "legacy_bt"], default="")
    ap.add_argument("--tiles", nargs="*", default=[])
    ap.add_argument("--files", nargs="*", default=[])
    ap.add_argument("--shard-id", default="")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    mode = args.mode
    tiles = list(args.tiles)
    files = list(args.files)
    shard_label = args.shard_id or (f"shard_{args.shard:02d}" if args.shard else "manual")
    report_path = args.report

    if args.shard:
        spec = v24.get_shard_spec(args.shard)
        if spec["kind"] == "osm_buildings":
            mode = "osm_quad"
            tiles = spec["items"]
        elif spec["kind"] == "legacy_building_tiles":
            mode = "legacy_bt"
            files = spec["items"]
        else:
            raise ValueError(f"Shard {args.shard} không thuộc nhà dân (kind={spec['kind']})")
        if not report_path:
            report_path = str(v24.SHARDS_V24_DIR / f"shard_{args.shard:02d}_report.json")

    if not mode:
        raise ValueError("Cần truyền --shard hoặc --mode")

    t0 = time.time()
    scope_tids = tiles if mode == "osm_quad" else [fn.replace("buildings_", "").replace(".glb", "") for fn in files]
    sampler = v24.ScopedTerrainSampler(scope_tids, pad_rings=1)

    if mode == "osm_quad":
        if not tiles:
            raise ValueError("Thiếu --tiles cho --mode osm_quad")
        forbidden_boxes, water_records = v22.collect_global_context_specs()
        items = run_osm_quad_tiles(tiles, sampler, forbidden_boxes, water_records)
    else:
        if not files:
            raise ValueError("Thiếu --files cho --mode legacy_bt")
        items = run_legacy_bt_files(files, sampler)

    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    summary = {
        "shard_id": shard_label,
        "mode": mode,
        "passed": True,
        "items_count": len(items),
        "elapsed_s": round(time.time() - t0, 2),
        "updated_at": datetime.datetime.now(tz_vn).isoformat(timespec="seconds"),
        "items": items,
    }
    if report_path:
        rp = pathlib.Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE {shard_label}] mode={mode} items={len(items)} in {summary['elapsed_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
