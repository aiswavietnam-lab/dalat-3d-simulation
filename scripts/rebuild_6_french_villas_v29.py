#!/usr/bin/env python3
"""
rebuild_6_french_villas_v29.py — Chiến dịch v2.9: Tái dựng 6 Biệt thự Pháp v2.7
thành 6 mẫu kiến trúc Pháp khác biệt nhau (Normandy Turret, Brittany Twin-Gable,
Normandy Bay-Window, Savoy Chalet mái dốc lớn, Grand Mansard Manor, Savoy L-Wing),
đủ cửa sổ lõm 0.22m, chớp gỗ, kính phản xạ + đèn đêm 2700K, ban công sắt 3D + chậu hoa,
Dormer, ống khói gạch, chân đá chẻ -3.5m; giữ nguyên gltf_position trong manifest.
"""
from __future__ import annotations

import datetime
import json
import math
import pathlib
import sys
from typing import Any

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit  # noqa: E402
from rebuild_detailed_heroes_v29 import ArchMeshBuilder  # noqa: E402

REPO_ROOT = glb_toolkit.REPO_ROOT
VILLAS_DIR = REPO_ROOT / "assets" / "french_villas"
VILLAS_MANIFEST = VILLAS_DIR / "french_villas_manifest.json"


def _add_colombage_frame(
    b: ArchMeshBuilder,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z_face: float,
    sgn: float,
    mat_wood: str = "wood_shutter_brown",
) -> None:
    """Khung gỗ Colombage nổi mặt tường đặc trưng Normandy."""
    z_a = z_face if sgn > 0 else z_face - 0.06
    z_b = z_face + 0.06 if sgn > 0 else z_face
    b.add_box(mat_wood, x0, x1, y0 - 0.06, y0 + 0.08, z_a, z_b)
    b.add_box(mat_wood, x0, x1, y1 - 0.08, y1 + 0.04, z_a, z_b)
    n_posts = max(3, int((x1 - x0) / 3.2))
    for k in range(n_posts + 1):
        px = x0 + (x1 - x0) * (k / n_posts)
        b.add_box(mat_wood, px - 0.06, px + 0.06, y0, y1, z_a, z_b)


def _add_villa_porch_stairs(
    b: ArchMeshBuilder,
    cx: float,
    z_wall: float,
    y0: float,
    w: float = 5.4,
    depth: float = 2.4,
    h: float = 3.4,
    mat_wall: str = "stucco_facade",
    sgn: float = 1.0,
) -> None:
    z_out = z_wall + sgn * depth
    z0, z1 = min(z_wall, z_out), max(z_wall, z_out)
    hw = w * 0.5
    # Chân đế & 3 bậc tam cấp granite
    b.add_box("granite_foundation", cx - hw - 0.4, cx + hw + 0.4, -3.5, y0 - 0.45, z0 - 0.3, z1 + 0.3)
    for si in range(3):
        yy = y0 - (3 - si) * 0.15
        pad = (2 - si) * 0.25
        b.add_box("granite_foundation", cx - hw - pad, cx + hw + pad, yy, yy + 0.15, z0 - pad * 0.5, z1 + pad)
    # 2 trụ đá + cột gỗ/đá nâng mái hiên
    z_col = z_out - sgn * 0.35
    for sx in (-1.0, 1.0):
        px = cx + sx * (hw - 0.45)
        b.add_box("granite_foundation", px - 0.26, px + 0.26, y0, y0 + 0.75, z_col - 0.26, z_col + 0.26)
        b.add_cylinder("cornice_stone", px, z_col, y0 + 0.75, y0 + h - 0.3, 0.16, 0.14, segs=10)
    b.add_box(mat_wall, cx - hw - 0.15, cx + hw + 0.15, y0 + h - 0.30, y0 + h + 0.08, z0, z1)
    b.add_box("cornice_stone", cx - hw - 0.22, cx + hw + 0.22, y0 + h + 0.05, y0 + h + 0.20, z0 - 0.1, z1 + 0.1)
    b.add_balcony_3d(cx, y0 + h + 0.20, z_wall + sgn * (depth * 0.45), w * 0.86, depth * 0.50, "+z" if sgn > 0 else "-z", with_flower_pot=True, baluster_step=0.38)
    # Cửa chính vào nhà
    b.add_box("window_recess", cx - 1.1, cx + 1.1, y0, y0 + 2.55, z_wall - 0.22, z_wall + 0.22)
    b.add_box("warm_window_2700k", cx - 0.90, cx + 0.90, y0 + 0.1, y0 + 2.40, z_wall - 0.14, z_wall + 0.14)


def build_villa_normandy_turret(cfg: dict[str, Any]) -> ArchMeshBuilder:
    """Mẫu 1: Biệt thự Normandy có Tháp tròn góc chóp nón & khung gỗ Colombage."""
    b = ArchMeshBuilder(seed=cfg["seed"], uv_scale_m=2.6)
    b.set_material_color("stucco_facade", cfg["stucco_rgba"], "stucco_facade")
    b.set_material_color("marseille_corrugated_roof_tiles", cfg["roof_rgba"], "marseille_corrugated_roof_tiles")
    b.set_material_color("wood_shutter", cfg["shutter_rgba"], "wood_shutter")

    w, d = 19.6, 13.8
    y0 = 1.05
    b.add_box("granite_foundation", -w * 0.5 - 0.9, w * 0.5 + 0.9, -3.5, y0, -d * 0.5 - 0.9, d * 0.5 + 0.9)
    b.add_box("cornice_stone", -w * 0.5 - 0.25, w * 0.5 + 0.25, y0 - 0.14, y0 + 0.06, -d * 0.5 - 0.25, d * 0.5 + 0.25)

    floors = [3.9, 3.6]
    b.add_facade_grid_box(
        "stucco_facade", "cornice_stone", "wood_shutter",
        0.0, 0.0, w, d, y0, floors,
        bay_w_target=3.3, with_shutters=True, with_pilasters=True,
        lit_ratio=0.62, balcony_floors={1}, balcony_sides={"+z", "-z", "-x"}, balcony_flower=True,
    )
    # Khung gỗ Colombage tầng 2
    _add_colombage_frame(b, -w * 0.48, w * 0.30, y0 + floors[0], y0 + sum(floors), d * 0.5, 1.0)
    _add_colombage_frame(b, -w * 0.48, w * 0.48, y0 + floors[0], y0 + sum(floors), -d * 0.5, -1.0)

    # Mái ngói Marseille 4 dốc dày 0.42m + 3 Dormer + 2 ống khói gạch
    y_roof = y0 + sum(floors)
    b.add_hip_roof("marseille_corrugated_roof_tiles", "cornice_stone", 0.0, 0.0, w, d, y_roof, 4.4, overhang=0.72, thick=0.45)
    for dx, lit in [(-4.8, True), (0.0, False), (4.5, True)]:
        b.add_dormer("stucco_facade", "marseille_corrugated_roof_tiles", "cornice_stone", dx, y_roof + 0.55, d * 0.5 - 1.5, "+z", w=1.25, h=1.35, lit=lit)
        b.add_dormer("stucco_facade", "marseille_corrugated_roof_tiles", "cornice_stone", dx, y_roof + 0.55, -d * 0.5 + 1.5, "-z", w=1.25, h=1.35, lit=not lit)
    b.add_chimney(-5.2, -1.2, y_roof + 2.5, y_roof + 5.6)
    b.add_chimney(3.8, 1.0, y_roof + 2.5, y_roof + 5.3)

    # Tháp tròn góc mặt tiền (+X, +Z) chóp nón Normandy đặc trưng
    tx, tz = w * 0.5 - 0.6, d * 0.5 - 0.6
    b.add_cylinder("granite_foundation", tx, tz, -3.5, y0, 3.05, 2.95, segs=16)
    b.add_cylinder("stucco_facade", tx, tz, y0, y_roof + 1.6, 2.85, 2.85, segs=16)
    b.add_cylinder("cornice_stone", tx, tz, y0 + floors[0] - 0.1, y0 + floors[0] + 0.1, 3.0, 3.0, segs=16)
    b.add_cylinder("cornice_stone", tx, tz, y_roof + 1.4, y_roof + 1.68, 3.05, 3.05, segs=16)
    # Cửa sổ tháp tròn (3 mặt)
    for ang_deg, lit in [(35, True), (90, False), (-20, True)]:
        ang = math.radians(ang_deg)
        wx, wz = tx + math.cos(ang) * 2.86, tz + math.sin(ang) * 2.86
        b.add_oriented_box("warm_window_2700k" if lit else "glass_reflective", wx, y0 + 2.0, wz, 0.9, 1.6, 0.16, yaw_rad=-ang + math.pi * 0.5)
        b.add_oriented_box("warm_window_2700k" if not lit else "glass_reflective", wx, y0 + 5.6, wz, 0.9, 1.5, 0.16, yaw_rad=-ang + math.pi * 0.5)
    b.add_cylinder("marseille_corrugated_roof_tiles", tx, tz, y_roof + 1.68, y_roof + 6.4, 3.35, 0.08, segs=16)

    _add_villa_porch_stairs(b, -2.2, d * 0.5, y0, w=5.2, depth=2.3, h=3.4, sgn=1.0)
    return b


def build_villa_brittany_twin_gable(cfg: dict[str, Any]) -> ArchMeshBuilder:
    """Mẫu 2: Biệt thự Brittany Twin-Gable (2 mái đầu hồi nhọn song song + hiên vòm đá 3 nhịp)."""
    b = ArchMeshBuilder(seed=cfg["seed"], uv_scale_m=2.6)
    b.set_material_color("stucco_facade", cfg["stucco_rgba"], "stucco_facade")
    b.set_material_color("mansard_slate", cfg["roof_rgba"], "mansard_slate")
    b.set_material_color("wood_shutter", cfg["shutter_rgba"], "wood_shutter")

    w, d = 20.6, 14.4
    y0 = 1.15
    b.add_box("granite_foundation", -w * 0.5 - 1.0, w * 0.5 + 1.0, -3.5, y0, -d * 0.5 - 1.0, d * 0.5 + 1.0)
    b.add_box("cornice_stone", -w * 0.5 - 0.25, w * 0.5 + 0.25, y0 - 0.14, y0 + 0.06, -d * 0.5 - 0.25, d * 0.5 + 0.25)

    floors = [3.8, 3.6]
    # Khối thân sau
    b.add_facade_grid_box(
        "stucco_facade", "cornice_stone", "wood_shutter",
        0.0, -1.0, w, d - 2.6, y0, floors,
        bay_w_target=3.2, with_shutters=True, with_pilasters=True,
        lit_ratio=0.60, balcony_floors={1}, balcony_sides={"-z", "+x", "-x"}, balcony_flower=True,
    )
    y_roof = y0 + sum(floors)
    b.add_gable_roof("mansard_slate", "stucco_facade", "cornice_stone", 0.0, -1.0, w, d - 2.6, y_roof, 4.4, axis="x", overhang=0.68, thick=0.42)

    # 2 cánh đầu hồi nhọn hướng mặt tiền (+Z)
    wing_w = 7.4
    for sx in (-1.0, 1.0):
        wx = sx * (w * 0.5 - wing_w * 0.5 - 0.2)
        b.add_facade_grid_box(
            "stucco_facade", "cornice_stone", "wood_shutter",
            wx, d * 0.5 - 3.6, wing_w, 7.2, y0, floors,
            bay_w_target=3.1, with_shutters=True, with_pilasters=True,
            lit_ratio=0.65, balcony_floors={1}, balcony_sides={"+z"}, balcony_flower=True, skip_sides={"-z"},
        )
        b.add_gable_roof("mansard_slate", "stucco_facade", "cornice_stone", wx, d * 0.5 - 3.6, wing_w, 7.2, y_roof, 4.1, axis="z", overhang=0.62, thick=0.40)

    # Hiên vòm đá 3 nhịp ở khoảng giữa 2 đầu hồi
    for ai in range(3):
        ax = -2.2 + ai * 2.2
        b.add_arch_opening("stucco_facade", "cornice_stone", ax, d * 0.5 - 1.2, y0, 2.2, 3.5, 0.45, axis="z", arch_segs=5)
    b.add_box("granite_foundation", -3.8, 3.8, -3.5, y0, d * 0.5 - 1.5, d * 0.5 + 1.4)
    b.add_balcony_3d(0.0, y0 + 3.65, d * 0.5 - 1.0, 5.2, 1.1, "+z", with_flower_pot=True, baluster_step=0.36)

    b.add_chimney(-5.8, -1.5, y_roof + 2.2, y_roof + 5.4)
    b.add_chimney(5.8, -1.5, y_roof + 2.2, y_roof + 5.4)
    return b


def build_villa_normandy_bay_window(cfg: dict[str, Any]) -> ArchMeshBuilder:
    """Mẫu 3: Biệt thự Normandy có khối Bay-Window nhô ra & cửa sổ áp mái Lucarne."""
    b = ArchMeshBuilder(seed=cfg["seed"], uv_scale_m=2.6)
    b.set_material_color("stucco_facade", cfg["stucco_rgba"], "stucco_facade")
    b.set_material_color("marseille_corrugated_roof_tiles", cfg["roof_rgba"], "marseille_corrugated_roof_tiles")
    b.set_material_color("wood_shutter", cfg["shutter_rgba"], "wood_shutter_brown")

    w, d = 19.6, 14.0
    y0 = 1.0
    b.add_box("granite_foundation", -w * 0.5 - 0.9, w * 0.5 + 0.9, -3.5, y0, -d * 0.5 - 0.9, d * 0.5 + 0.9)
    floors = [3.8, 3.5]
    b.add_facade_grid_box(
        "stucco_facade", "cornice_stone", "wood_shutter",
        0.0, 0.0, w, d, y0, floors,
        bay_w_target=3.1, with_shutters=True, with_pilasters=True,
        lit_ratio=0.58, balcony_floors={1}, balcony_sides={"+z", "-z", "+x"}, balcony_flower=True,
    )
    # Khối Bay-Window nhô bên trái mặt tiền (+Z)
    b.add_facade_grid_box(
        "stucco_facade", "cornice_stone", "wood_shutter",
        -4.8, d * 0.5 + 1.1, 5.2, 2.4, y0, floors,
        bay_w_target=2.4, with_shutters=False, with_pilasters=True, lit_ratio=0.75, skip_sides={"-z"},
    )
    y_roof = y0 + sum(floors)
    b.add_hip_roof("marseille_corrugated_roof_tiles", "cornice_stone", -4.8, d * 0.5 + 1.1, 5.4, 2.6, y_roof, 2.2, overhang=0.45, thick=0.35)
    b.add_hip_roof("marseille_corrugated_roof_tiles", "cornice_stone", 0.0, 0.0, w, d, y_roof, 4.6, overhang=0.72, thick=0.45)

    for dx, lit in [(-4.8, True), (0.0, True), (4.8, False)]:
        b.add_dormer("stucco_facade", "marseille_corrugated_roof_tiles", "cornice_stone", dx, y_roof + 0.5, d * 0.5 - 1.5, "+z", w=1.35, h=1.45, lit=lit)
        b.add_dormer("stucco_facade", "marseille_corrugated_roof_tiles", "cornice_stone", dx, y_roof + 0.5, -d * 0.5 + 1.5, "-z", w=1.35, h=1.45, lit=not lit)
    b.add_chimney(-3.5, 0.5, y_roof + 2.8, y_roof + 5.7)
    b.add_chimney(4.2, -0.5, y_roof + 2.8, y_roof + 5.5)
    _add_villa_porch_stairs(b, 3.2, d * 0.5, y0, w=5.0, depth=2.3, h=3.4, sgn=1.0)
    return b


def build_villa_savoy_chalet_steep(cfg: dict[str, Any]) -> ArchMeshBuilder:
    """Mẫu 4: Biệt thự Chalet Savoy mái dốc lớn vươn rộng & ban công suốt mặt tiền."""
    b = ArchMeshBuilder(seed=cfg["seed"], uv_scale_m=2.6)
    b.set_material_color("stucco_facade", cfg["stucco_rgba"], "stucco_facade")
    b.set_material_color("mansard_slate", cfg["roof_rgba"], "mansard_slate")
    b.set_material_color("wood_shutter", cfg["shutter_rgba"], "wood_shutter")

    w, d = 20.0, 14.4
    y0 = 1.35  # Chân đá chẻ cao kiểu Savoy
    b.add_box("granite_foundation", -w * 0.5 - 1.0, w * 0.5 + 1.0, -3.5, y0, -d * 0.5 - 1.0, d * 0.5 + 1.0)
    b.add_box("cornice_stone", -w * 0.5 - 0.25, w * 0.5 + 0.25, y0 - 0.14, y0 + 0.06, -d * 0.5 - 0.25, d * 0.5 + 0.25)

    floors = [3.8, 3.4]
    b.add_facade_grid_box(
        "stucco_facade", "cornice_stone", "wood_shutter",
        0.0, 0.0, w, d, y0, floors,
        bay_w_target=3.0, with_shutters=True, with_pilasters=True,
        lit_ratio=0.64, balcony_floors=set(), skip_sides=set(),
    )
    # Ban công gỗ & sắt chạy suốt mặt tiền tầng 2 (+Z) và 2 mặt bên
    b.add_balcony_3d(0.0, y0 + floors[0] + 0.08, d * 0.5, w - 1.4, 1.05, "+z", with_flower_pot=True, mat_slab="wood_shutter_brown", baluster_step=0.28)
    b.add_balcony_3d(0.0, y0 + floors[0] + 0.08, -d * 0.5, w * 0.65, 0.90, "-z", with_flower_pot=True, mat_slab="wood_shutter_brown", baluster_step=0.30)
    b.add_balcony_3d(w * 0.5, y0 + floors[0] + 0.08, 0.0, d * 0.55, 0.85, "+x", with_flower_pot=True, mat_slab="wood_shutter_brown", baluster_step=0.35)
    b.add_balcony_3d(-w * 0.5, y0 + floors[0] + 0.08, 0.0, d * 0.55, 0.85, "-x", with_flower_pot=True, mat_slab="wood_shutter_brown", baluster_step=0.35)

    # Mái dốc chữ A Savoy vươn diềm mái 1.05m
    y_roof = y0 + sum(floors)
    b.add_gable_roof("mansard_slate", "stucco_facade", "wood_shutter_brown", 0.0, 0.0, w, d, y_roof, 5.4, axis="x", overhang=1.05, thick=0.44)
    for dx, lit in [(-4.2, True), (4.2, False)]:
        b.add_dormer("stucco_facade", "mansard_slate", "cornice_stone", dx, y_roof + 0.8, d * 0.5 - 1.2, "+z", w=1.4, h=1.5, lit=lit)
        b.add_dormer("stucco_facade", "mansard_slate", "cornice_stone", dx, y_roof + 0.8, -d * 0.5 + 1.2, "-z", w=1.4, h=1.5, lit=not lit)
    # Khung gỗ đầu hồi Chalet (+X và -X)
    for sgn in (-1.0, 1.0):
        b.add_box("wood_shutter_brown", sgn * (w * 0.5) - 0.08, sgn * (w * 0.5) + 0.08, y_roof, y_roof + 2.8, -2.5, 2.5)
    b.add_chimney(2.4, -1.2, y_roof + 3.2, y_roof + 6.4)
    _add_villa_porch_stairs(b, 0.0, d * 0.5, y0, w=5.8, depth=2.3, h=3.4, sgn=1.0)
    return b


def build_villa_grand_mansard(cfg: dict[str, Any]) -> ArchMeshBuilder:
    """Mẫu 5: Dinh thự Grand Mansard Manor (22.8x15m, sảnh cột Porte-Cochère, mái Mansard + Dormer vòm)."""
    b = ArchMeshBuilder(seed=cfg["seed"], uv_scale_m=2.6)
    b.set_material_color("stucco_facade", cfg["stucco_rgba"], "stucco_facade")
    b.set_material_color("marseille_corrugated_roof_tiles", cfg["roof_rgba"], "marseille_corrugated_roof_tiles")
    b.set_material_color("wood_shutter", cfg["shutter_rgba"], "wood_shutter")

    w, d = 22.8, 15.0
    y0 = 1.15
    b.add_box("granite_foundation", -w * 0.5 - 1.1, w * 0.5 + 1.1, -3.5, y0, -d * 0.5 - 1.1, d * 0.5 + 1.1)
    floors = [4.1, 3.8]
    b.add_facade_grid_box(
        "stucco_facade", "cornice_stone", "wood_shutter",
        0.0, 0.0, w, d, y0, floors,
        bay_w_target=3.2, with_shutters=True, with_pilasters=True,
        lit_ratio=0.62, balcony_floors={1}, balcony_sides={"+z", "-z", "+x", "-x"}, balcony_flower=True,
    )
    y_roof = y0 + sum(floors)
    b.add_mansard_roof("mansard_slate", "cornice_stone", 0.0, 0.0, w, d, y_roof, h_mansard=3.6, inset=2.1, overhang=0.50)
    for dx, lit in [(-6.6, True), (-2.2, False), (2.2, True), (6.6, False)]:
        b.add_dormer("stucco_facade", "mansard_slate", "cornice_stone", dx, y_roof + 0.35, d * 0.5 - 0.55, "+z", w=1.35, h=1.55, lit=lit)
        b.add_dormer("stucco_facade", "mansard_slate", "cornice_stone", dx, y_roof + 0.35, -d * 0.5 + 0.55, "-z", w=1.35, h=1.55, lit=not lit)
    for dz, lit in [(-3.0, True), (3.0, False)]:
        b.add_dormer("stucco_facade", "mansard_slate", "cornice_stone", w * 0.5 - 0.55, y_roof + 0.35, dz, "+x", w=1.35, h=1.55, lit=lit)
        b.add_dormer("stucco_facade", "mansard_slate", "cornice_stone", -w * 0.5 + 0.55, y_roof + 0.35, dz, "-x", w=1.35, h=1.55, lit=not lit)

    b.add_chimney(-6.4, 0.0, y_roof + 2.8, y_roof + 4.9)
    b.add_chimney(6.4, 0.0, y_roof + 2.8, y_roof + 4.9)
    b.add_porte_cochere(0.0, d * 0.5, y0, w=7.2, depth=3.0, h=4.0, sgn=1.0) if False else _add_villa_porch_stairs(b, 0.0, d * 0.5, y0, w=7.2, depth=2.9, h=3.8, sgn=1.0)
    return b


def build_villa_savoy_l_wing(cfg: dict[str, Any]) -> ArchMeshBuilder:
    """Mẫu 6: Biệt thự Savoy chữ L bất đối xứng (1 cánh đầu hồi nhô + 1 cánh hiên ngói cam đất nung)."""
    b = ArchMeshBuilder(seed=cfg["seed"], uv_scale_m=2.6)
    b.set_material_color("stucco_facade", cfg["stucco_rgba"], "stucco_facade")
    b.set_material_color("marseille_corrugated_roof_tiles", cfg["roof_rgba"], "marseille_corrugated_roof_tiles")
    b.set_material_color("wood_shutter", cfg["shutter_rgba"], "wood_shutter")

    w, d = 20.0, 14.4
    y0 = 1.05
    b.add_box("granite_foundation", -w * 0.5 - 1.0, w * 0.5 + 1.0, -3.5, y0, -d * 0.5 - 1.0, d * 0.5 + 1.0)
    floors = [3.9, 3.6]
    # Khối chính
    b.add_facade_grid_box(
        "stucco_facade", "cornice_stone", "wood_shutter",
        0.0, -1.6, w, d - 3.2, y0, floors,
        bay_w_target=3.0, with_shutters=True, with_pilasters=True,
        lit_ratio=0.58, balcony_floors={1}, balcony_sides={"+z", "-z", "+x"}, balcony_flower=True,
    )
    y_roof = y0 + sum(floors)
    b.add_hip_roof("marseille_corrugated_roof_tiles", "cornice_stone", 0.0, -1.6, w, d - 3.2, y_roof, 4.3, overhang=0.72, thick=0.44)

    # Cánh chữ L nhô về phía trước bên phải (+X, +Z)
    wing_w = 8.4
    b.add_facade_grid_box(
        "stucco_facade", "cornice_stone", "wood_shutter",
        w * 0.5 - wing_w * 0.5, d * 0.5 - 3.2, wing_w, 6.4, y0, floors,
        bay_w_target=3.0, with_shutters=True, with_pilasters=True,
        lit_ratio=0.66, balcony_floors={1}, balcony_sides={"+z", "+x"}, balcony_flower=True, skip_sides={"-z"},
    )
    b.add_gable_roof("marseille_corrugated_roof_tiles", "stucco_facade", "cornice_stone", w * 0.5 - wing_w * 0.5, d * 0.5 - 3.2, wing_w, 6.4, y_roof, 4.1, axis="z", overhang=0.68, thick=0.42)

    for dx, lit in [(-5.5, True), (-1.5, False), (5.5, True)]:
        b.add_dormer("stucco_facade", "marseille_corrugated_roof_tiles", "cornice_stone", dx, y_roof + 0.5, -d * 0.5 + 1.4, "-z", w=1.25, h=1.35, lit=lit)
    b.add_chimney(-3.6, -1.6, y_roof + 2.4, y_roof + 5.2)
    b.add_chimney(5.6, 0.8, y_roof + 2.4, y_roof + 5.1)
    _add_villa_porch_stairs(b, -4.4, d * 0.5 - 3.2, y0, w=5.6, depth=2.6, h=3.4, sgn=1.0)
    return b


SIX_VILLAS_CONFIG: list[dict[str, Any]] = [
    {
        "file": "fv_dd3_06_dong_da_52_normandy_727m2_turret_villa_GEOM_FIXED.glb",
        "seed": 106,
        "builder": build_villa_normandy_turret,
        "stucco_rgba": [0.95, 0.90, 0.78, 1.0],
        "roof_rgba": [0.64, 0.25, 0.16, 1.0],
        "shutter_rgba": [0.14, 0.30, 0.22, 1.0],
    },
    {
        "file": "fv_dd3_07_dong_da_78_osaka_brittany_1200m2_pine_estate_GEOM_FIXED.glb",
        "seed": 107,
        "builder": build_villa_brittany_twin_gable,
        "stucco_rgba": [0.89, 0.77, 0.49, 1.0],
        "roof_rgba": [0.24, 0.26, 0.31, 1.0],
        "shutter_rgba": [0.22, 0.28, 0.35, 1.0],
    },
    {
        "file": "fv_ysn10e_08_yersin_18_normandy_178m2_lake_villa_GEOM_FIXED.glb",
        "seed": 108,
        "builder": build_villa_normandy_bay_window,
        "stucco_rgba": [0.93, 0.80, 0.77, 1.0],
        "roof_rgba": [0.60, 0.22, 0.15, 1.0],
        "shutter_rgba": [0.28, 0.20, 0.15, 1.0],
    },
    {
        "file": "fv_ysn9e_09_yersin_34_savoy_292m2_14m_frontage_chalet_GEOM_FIXED.glb",
        "seed": 109,
        "builder": build_villa_savoy_chalet_steep,
        "stucco_rgba": [0.96, 0.95, 0.90, 1.0],
        "roof_rgba": [0.22, 0.24, 0.29, 1.0],
        "shutter_rgba": [0.16, 0.33, 0.25, 1.0],
    },
    {
        "file": "fv_ysn9e_10_yersin_68_grand_mansard_742m2_garden_estate_GEOM_FIXED.glb",
        "seed": 110,
        "builder": build_villa_grand_mansard,
        "stucco_rgba": [0.94, 0.85, 0.64, 1.0],
        "roof_rgba": [0.58, 0.24, 0.17, 1.0],
        "shutter_rgba": [0.20, 0.29, 0.23, 1.0],
    },
    {
        "file": "fv_ysn_09_yersin_26k_savoy_313m2_chalet_GEOM_FIXED.glb",
        "seed": 111,
        "builder": build_villa_savoy_l_wing,
        "stucco_rgba": [0.89, 0.86, 0.80, 1.0],
        "roof_rgba": [0.66, 0.28, 0.18, 1.0],
        "shutter_rgba": [0.18, 0.25, 0.32, 1.0],
    },
]


def main() -> int:
    fv_doc = json.loads(VILLAS_MANIFEST.read_text(encoding="utf-8"))
    villas = fv_doc.get("villas", [])
    cfg_by_file = {c["file"]: c for c in SIX_VILLAS_CONFIG}
    reports: list[dict[str, Any]] = []

    for v in villas:
        fn = pathlib.Path(v.get("glb_path", "")).name
        cfg = cfg_by_file.get(fn)
        if not cfg:
            continue
        out_path = VILLAS_DIR / fn
        old_size = out_path.stat().st_size if out_path.exists() else 0
        old_tris = int(v.get("triangles", 0))

        builder = cfg["builder"](cfg)
        st = builder.pack_glb(out_path, generator="Dalat3D-FrenchVilla-v2.9")

        # Giữ nguyên gltf_position, rotation_y_rad, x_m, y_m, z_local_m, lat, lon!
        v["sha256"] = st["sha256"]
        v["size_bytes"] = st["size_bytes"]
        v["triangles"] = st["triangles"]
        v["vertices"] = st["vertices"]
        v["bbox_y_range_m"] = [st["bbox_min_m"][1], st["bbox_max_m"][1]]
        reports.append({
            "id": v["id"],
            "file": fn,
            "old_size": old_size,
            "new_size": st["size_bytes"],
            "old_tris": old_tris,
            "new_tris": st["triangles"],
            "dim": st["dimensions_xyz_m"],
        })

    fv_doc["updated_at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    fv_doc["total_triangles"] = sum(int(v.get("triangles", 0)) for v in villas)
    VILLAS_MANIFEST.write_text(json.dumps(fv_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    for r in reports:
        print(f"{r['id']:54s} | tris={r['new_tris']:6d} (old {r['old_tris']:5d}) | size={r['new_size']/1024:6.1f} KB (old {r['old_size']/1024:6.1f} KB) | dim={r['dim']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
