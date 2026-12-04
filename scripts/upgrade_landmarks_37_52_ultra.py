#!/usr/bin/env python3
"""
upgrade_landmarks_37_52_ultra.py — Nâng cấp 16 Landmark cuối cùng (lm_37..lm_52) lên Hero Landmarks Ultra-LOD0.
- Batch 1 (`--batch 1`): lm_37..lm_44 (8 công trình, lấy biến thể kiến trúc thật giàu PBR từ Drive + tối ưu texture 512px)
- Batch 2 (`--batch 2`): lm_45..lm_52 (4 công trình giàu PBR từ Drive + 4 kiệt tác dựng mới tham số PBR:
    Sân vận động Đà Lạt, Đại Bảo Tháp Kinh Luân Samten Hills 37.22m, Rạp Hòa Bình, Nhà thờ Gỗ Ka Đơn)
- Bảo toàn 100% tọa độ chuẩn & khóa cao độ ESA Copernicus GLO-30 DEM, không KHR_materials_transmission.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
from typing import Any

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from trimesh.visual.material import PBRMaterial

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from glb_toolkit import (
    CACHE_DIR,
    DRIVE_ROOT,
    REPO_ROOT,
    Z0_MSL,
    backup_to_drive,
    optimize_glb_textures_and_pack,
    sync_lock,
    validate_glb_file,
)
from rebuild_real_dalat_core import CopernicusGlo30Mosaic

ASSETS = REPO_ROOT / "assets"
ULTRA_DIR = ASSETS / "hero_landmarks_ultra"
ULTRA_MANIFEST_PATH = ULTRA_DIR / "hero_landmarks_manifest.json"
LM_MANIFEST_PATH = ASSETS / "landmarks" / "landmarks_manifest.json"
DRV_ULTRA_DIR = DRIVE_ROOT / "02_ASSETS_3D" / "hero_landmarks_ultra"
DRV_MANIFEST_PATH = DRV_ULTRA_DIR / "hero_landmarks_manifest (236).json"


# Ánh xạ đích danh 12 công trình có mô hình Ultra-LOD0 giàu chi tiết trên Drive (chọn biến thể nhiều vật liệu & kích thước thật)
DRIVE_MAPPING: dict[str, dict[str, Any]] = {
    "lm_37_biet_dien_tran_le_xuan": {
        "out_id": "ultra_lm_37_biet_dien_tran_le_xuan",
        "drv_id": "ultra_lm_37_biet_dien_tran_le_xuan",
        "short_label": "Biet Dien Tran Le Xuan",
        "wave": 11,
    },
    "lm_38_giao_hoang_hoc_vien": {
        "out_id": "ultra_lm_38_giao_hoang_hoc_vien",
        "drv_id": "ultra_lm_202_giao_hoang_hoc_vien_thanh_pio_x_dong_ten_phu_dong_thien_vuong_dalat",
        "short_label": "Giao Hoang Hoc Vien",
        "wave": 11,
    },
    "lm_39_lang_nguyen_huu_hao": {
        "out_id": "ultra_lm_39_lang_nguyen_huu_hao",
        "drv_id": "ultra_lm_42_lang_nguyen_huu_hao",
        "short_label": "Lang Nguyen Huu Hao",
        "wave": 11,
    },
    "lm_40_thien_vuong_co_sat": {
        "out_id": "ultra_lm_40_thien_vuong_co_sat",
        "drv_id": "ultra_lm_40_thien_vuong_co_sat",
        "short_label": "Thien Vuong Co Sat",
        "wave": 11,
    },
    "lm_41_lang_biet_thu_co_cadasa": {
        "out_id": "ultra_lm_41_lang_biet_thu_co_cadasa",
        "drv_id": "ultra_lm_46_quan_the_biet_thu_phap_tran_hung_dao_cadasa",
        "short_label": "Biet Thu Co Cadasa",
        "wave": 11,
    },
    "lm_42_nha_tho_thanh_mau": {
        "out_id": "ultra_lm_42_nha_tho_thanh_mau",
        "drv_id": "ultra_lm_74_nha_tho_giao_xu_thanh_mau_phuong_7",
        "short_label": "Nha Tho Thanh Mau",
        "wave": 11,
    },
    "lm_43_chua_linh_quang": {
        "out_id": "ultra_lm_43_chua_linh_quang",
        "drv_id": "ultra_lm_39_chua_linh_quang_to_dinh",
        "short_label": "Chua Linh Quang",
        "wave": 11,
    },
    "lm_44_hoc_vien_luc_quan_dalat": {
        "out_id": "ultra_lm_44_hoc_vien_luc_quan_dalat",
        "drv_id": "ultra_lm_49_hoc_vien_luc_quan_dalat_1948",
        "short_label": "Hoc Vien Luc Quan",
        "wave": 11,
    },
    "lm_45_nha_tho_chi_lang": {
        "out_id": "ultra_lm_45_nha_tho_chi_lang",
        "drv_id": "ultra_lm_58_nha_tho_giao_xu_chi_lang_ngo_van_so",
        "short_label": "Nha Tho Chi Lang",
        "wave": 12,
    },
    "lm_46_ho_than_tho_doi_thong_hai_mo": {
        "out_id": "ultra_lm_46_ho_than_tho_doi_thong_hai_mo",
        "drv_id": "ultra_lm_48_danh_thang_ho_than_tho_doi_thong_hai_mo",
        "short_label": "Ho Than Tho Hai Mo",
        "wave": 12,
    },
    "lm_50_chua_linh_phong_su_nu": {
        "out_id": "ultra_lm_50_chua_linh_phong_su_nu",
        "drv_id": "ultra_lm_55_chua_su_nu_linh_phong_co_tu_1940",
        "short_label": "Chua Su Nu Linh Phong",
        "wave": 12,
    },
    "lm_51_nha_cau_lac_bo_golf_doi_cu": {
        "out_id": "ultra_lm_51_nha_cau_lac_bo_golf_doi_cu",
        "drv_id": "ultra_lm_53_doi_cu_dalat_palace_golf_clubhouse_1922",
        "short_label": "CLB Golf Doi Cu",
        "wave": 12,
    },
}


def pick_richest_drive_variant(drv_id: str) -> pathlib.Path:
    cands = sorted(DRV_ULTRA_DIR.glob(f"{drv_id}*.glb"), key=lambda p: p.stat().st_size, reverse=True)
    if not cands:
        raise FileNotFoundError(f"Không tìm thấy GLB cho {drv_id} trên Drive")
    # Ưu tiên biến thể có nhiều vật liệu nhất (>= 9) và dung lượng lớn nhất (tránh bản template ~900KB)
    best = None
    best_score = -1.0
    for c in cands:
        st = validate_glb_file(c)
        dims = st["dimensions_xyz_m"]
        # Tránh template 42x34 hoặc 44x38 4 vật liệu nếu có bản kiến trúc thật
        is_template = st["materials_count"] <= 4 and dims[0] < 55 and dims[2] < 50
        score = (0.0 if is_template else 10000.0) + st["materials_count"] * 200.0 + st["triangles"] * 0.01 + st["size_bytes"] * 1e-6
        if score > best_score:
            best_score = score
            best = c
    return best


def _box_mesh(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, mat: PBRMaterial, rot_y: float = 0.0) -> trimesh.Trimesh:
    m = trimesh.creation.box(extents=[sx, sy, sz])
    if rot_y != 0.0:
        m.apply_transform(trimesh.transformations.rotation_matrix(rot_y, [0, 1, 0]))
    m.apply_translation([cx, cy, cz])
    # Tạo UV planar hộp đơn giản cho mọi đỉnh
    v = m.vertices
    uv = np.column_stack([(v[:, 0] + v[:, 2]) * 0.12, v[:, 1] * 0.12])
    m.visual = trimesh.visual.TextureVisuals(uv=uv, material=mat)
    return m


def _cyl_mesh(cx: float, y_base: float, cz: float, r_bot: float, r_top: float, h: float, segs: int, mat: PBRMaterial) -> trimesh.Trimesh:
    if abs(r_bot - r_top) < 1e-4:
        m = trimesh.creation.cylinder(radius=r_bot, height=h, sections=segs)
    else:
        # Nón cụt chuẩn
        theta = np.linspace(0, 2 * math.pi, segs, endpoint=False)
        vb = np.column_stack([r_bot * np.cos(theta), np.full(segs, -h * 0.5), r_bot * np.sin(theta)])
        vt = np.column_stack([r_top * np.cos(theta), np.full(segs, h * 0.5), r_top * np.sin(theta)])
        cb = np.array([[0.0, -h * 0.5, 0.0]])
        ct = np.array([[0.0, h * 0.5, 0.0]])
        verts = np.vstack([vb, vt, cb, ct])
        ib, it = 2 * segs, 2 * segs + 1
        faces = []
        for i in range(segs):
            ni = (i + 1) % segs
            faces.append([i, ni, segs + ni])
            faces.append([i, segs + ni, segs + i])
            faces.append([ib, ni, i])
            faces.append([it, segs + i, segs + ni])
        m = trimesh.Trimesh(vertices=verts, faces=np.array(faces), process=True)
    m.apply_translation([cx, y_base + h * 0.5, cz])
    v = m.vertices
    ang = np.arctan2(v[:, 2] - cz, v[:, 0] - cx) / (2 * math.pi) + 0.5
    uv = np.column_stack([ang * 3.0, (v[:, 1] - y_base) / max(h, 1.0)])
    m.visual = trimesh.visual.TextureVisuals(uv=uv, material=mat)
    return m


def _make_tex_mat(name: str, img: Image.Image, metallic: float = 0.05, roughness: float = 0.65, emissive=(0.0, 0.0, 0.0), alpha_mode="OPAQUE", alpha=1.0) -> PBRMaterial:
    return PBRMaterial(
        name=name,
        baseColorTexture=img.convert("RGB"),
        baseColorFactor=[1.0, 1.0, 1.0, alpha],
        metallicFactor=metallic,
        roughnessFactor=roughness,
        emissiveFactor=list(emissive),
        alphaMode=alpha_mode,
        doubleSided=False,
    )


def _tex_stadium_pitch() -> Image.Image:
    im = Image.new("RGB", (512, 512), (46, 118, 48))
    dr = ImageDraw.Draw(im)
    for i in range(16):
        col = (52, 128, 54) if i % 2 == 0 else (40, 108, 43)
        dr.rectangle([i * 32, 0, (i + 1) * 32, 512], fill=col)
    # Vạch vôi sân bóng đá
    dr.rectangle([24, 24, 488, 488], outline=(245, 248, 245), width=4)
    dr.line([256, 24, 256, 488], fill=(245, 248, 245), width=4)
    dr.ellipse([206, 206, 306, 306], outline=(245, 248, 245), width=4)
    return im


def _tex_running_track() -> Image.Image:
    im = Image.new("RGB", (512, 512), (168, 68, 52))
    dr = ImageDraw.Draw(im)
    for k in range(8):
        y = k * 64
        dr.line([0, y, 512, y], fill=(238, 232, 224), width=3)
    return im


def _tex_gold_lantsa() -> Image.Image:
    im = Image.new("RGB", (512, 512), (218, 174, 62))
    dr = ImageDraw.Draw(im)
    for row in range(8):
        y0 = row * 64
        col = (238, 198, 86) if row % 2 == 0 else (196, 150, 46)
        dr.rectangle([0, y0, 512, y0 + 58], fill=col)
        dr.rectangle([0, y0 + 58, 512, y0 + 64], fill=(154, 110, 28))
        for col_x in range(8, 512, 32):
            dr.rectangle([col_x, y0 + 14, col_x + 18, y0 + 44], outline=(165, 118, 26), width=3)
    return im


def _tex_pine_slats() -> Image.Image:
    im = Image.new("RGB", (512, 512), (124, 72, 38))
    dr = ImageDraw.Draw(im)
    for x in range(0, 512, 16):
        dr.rectangle([x, 0, x + 10, 512], fill=(142, 86, 46))
        dr.rectangle([x + 10, 0, x + 16, 512], fill=(64, 34, 18))
    return im


def _tex_plaster(rgb=(236, 224, 192), accent=(206, 192, 158)) -> Image.Image:
    rng = np.random.default_rng(42)
    arr = np.zeros((256, 256, 3), dtype=np.uint8)
    noise = rng.integers(-8, 9, size=(256, 256, 1))
    base = np.array(rgb, dtype=np.int16)[None, None, :]
    arr = np.clip(base + noise, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr)
    dr = ImageDraw.Draw(im)
    for y in range(0, 256, 32):
        dr.line([0, y, 256, y], fill=accent, width=2)
    return im


def build_custom_ultra_landmark(slot4_id: str, out_path: pathlib.Path) -> tuple[dict[str, Any], dict[str, Any]]:
    scene = trimesh.Scene()
    meta: dict[str, Any] = {}

    if slot4_id == "lm_47_san_van_dong_da_lat":
        mat_stone = _make_tex_mat("Stadium_SplitStone_Foundation", _tex_plaster((118, 116, 112), (96, 94, 90)), roughness=0.88)
        mat_pitch = _make_tex_mat("Stadium_Grass_Pitch", _tex_stadium_pitch(), roughness=0.82)
        mat_track = _make_tex_mat("Stadium_Tartran_Track8Lanes", _tex_running_track(), roughness=0.72)
        mat_stand = _make_tex_mat("Stadium_Concrete_Grandstand", _tex_plaster((214, 210, 202), (185, 180, 174)), roughness=0.78)
        mat_canopy = _make_tex_mat("Stadium_West_Steel_Canopy", _tex_plaster((228, 232, 238), (195, 202, 212)), metallic=0.55, roughness=0.35)
        mat_flood = _make_tex_mat("Stadium_Floodlight_WarmGlow", _tex_plaster((255, 245, 220), (255, 230, 190)), emissive=(0.95, 0.88, 0.72), roughness=0.2)

        # Nền móng âm -5.5m -> +2.2m nổi rõ trên sườn đồi sân vận động 116 x 96m
        scene.add_geometry(_box_mesh(0, -1.65, 0, 116.0, 7.7, 96.0, mat_stone))
        # Đường chạy điền kinh oval bo ngoài & mặt sân cỏ chính
        scene.add_geometry(_box_mesh(0, 2.35, 0, 102.0, 0.4, 76.0, mat_track))
        scene.add_geometry(_box_mesh(0, 2.65, 0, 82.0, 0.3, 54.0, mat_pitch))
        # Khán đài Tây 4 tầng bậc + mái che vươn
        for step in range(4):
            w_s = 12.0 - step * 2.2
            h_s = 2.8 + step * 2.4
            scene.add_geometry(_box_mesh(-44.0 + step * 1.4, 2.5 + h_s * 0.5, 0, w_s, h_s, 72.0, mat_stand))
        scene.add_geometry(_box_mesh(-42.0, 16.5, 0, 18.0, 1.1, 74.0, mat_canopy, rot_y=0.0))
        # Khán đài Đông / Bắc / Nam đối xứng
        scene.add_geometry(_box_mesh(44.0, 6.6, 0, 10.0, 8.2, 68.0, mat_stand))
        scene.add_geometry(_box_mesh(0, 5.4, -40.5, 72.0, 5.8, 9.0, mat_stand))
        scene.add_geometry(_box_mesh(0, 5.4, 40.5, 72.0, 5.8, 9.0, mat_stand))
        # 4 Trụ đèn pha 24m phát sáng đêm
        for sx in (-50.0, 50.0):
            for sz in (-40.0, 40.0):
                scene.add_geometry(_cyl_mesh(sx, 2.2, sz, 0.9, 0.55, 22.0, 12, mat_canopy))
                scene.add_geometry(_box_mesh(sx, 24.6, sz, 4.8, 2.2, 2.2, mat_flood))
        meta = {
            "out_id": "ultra_lm_47_san_van_dong_da_lat",
            "short_label": "San Van Dong Da Lat",
            "name_vi": "Sân vận động Đà Lạt Khu Văn hóa Thể thao Langbiang Ultra-LOD0",
            "name_en": "Da Lat Stadium & Grandstand Complex Ultra-LOD0",
            "wave": 12,
        }

    elif slot4_id == "lm_48_samten_hills_kinh_luan_dran":
        mat_stone = _make_tex_mat("Samten_Tibetan_Basalt_Plinth", _tex_plaster((128, 120, 114), (104, 96, 90)), roughness=0.86)
        mat_white = _make_tex_mat("Samten_White_Stupa_Wall", _tex_plaster((242, 238, 228), (222, 214, 198)), roughness=0.68)
        mat_crimson = _make_tex_mat("Samten_Himalayan_Crimson_Wall", _tex_plaster((138, 34, 28), (112, 24, 20)), roughness=0.65)
        mat_gold = _make_tex_mat("Samten_Drigung_24K_Gold_Copper", _tex_gold_lantsa(), metallic=0.90, roughness=0.22, emissive=(0.24, 0.16, 0.03))
        mat_glow = _make_tex_mat("Samten_Night_Temple_Glow", _tex_plaster((255, 218, 126), (240, 185, 90)), emissive=(0.82, 0.56, 0.18), roughness=0.3)

        # Đồi đá & bậc đài sen 3 cấp âm -9.0m -> +6.0m nổi uy nghi trên đồi Đơn Dương
        scene.add_geometry(_box_mesh(0, -1.5, 0, 96.0, 15.0, 86.0, mat_stone))
        scene.add_geometry(_box_mesh(0, 7.6, 0, 56.0, 3.4, 56.0, mat_white))
        scene.add_geometry(_box_mesh(0, 10.6, 0, 42.0, 2.8, 42.0, mat_crimson))
        scene.add_geometry(_cyl_mesh(0, 12.0, 0, 14.5, 13.8, 3.8, 24, mat_white))
        # Trụ Đại Bảo Tháp Kinh Luân cao uy nghi (đường kính 16.5m)
        scene.add_geometry(_cyl_mesh(0, 15.8, 0, 8.2, 8.2, 16.8, 32, mat_gold))
        scene.add_geometry(_cyl_mesh(0, 32.6, 0, 9.2, 4.2, 4.4, 24, mat_gold))
        scene.add_geometry(_cyl_mesh(0, 37.0, 0, 2.6, 0.45, 5.6, 20, mat_gold))
        # Nhà Trưng bày Di sản Phật giáo Tây Tạng bên cạnh Kinh Luân
        scene.add_geometry(_box_mesh(-32.0, 9.8, 16.0, 28.0, 7.6, 24.0, mat_white))
        scene.add_geometry(_box_mesh(-32.0, 14.2, 16.0, 30.0, 1.4, 26.0, mat_crimson))
        scene.add_geometry(_box_mesh(-32.0, 15.8, 16.0, 12.0, 2.0, 12.0, mat_gold))
        scene.add_geometry(_box_mesh(-18.2, 9.8, 16.0, 1.0, 4.2, 14.0, mat_glow))
        meta = {
            "out_id": "ultra_lm_48_samten_hills_kinh_luan_dran",
            "short_label": "Samten Hills Kinh Luan",
            "name_vi": "Đại Bảo Tháp Kinh Luân Drigung Kagyu Samten Hills (Cao 37.22m Đồng Mạ Vàng) Ultra-LOD0",
            "name_en": "Samten Hills Great Prayer Wheel Stupa (37.22m) Ultra-LOD0",
            "wave": 12,
        }

    elif slot4_id == "lm_49_rap_hoa_binh_khu_hoa_binh":
        mat_stone = _make_tex_mat("HoaBinh_Granite_Plinth", _tex_plaster((110, 108, 106), (92, 90, 88)), roughness=0.85)
        mat_cream = _make_tex_mat("HoaBinh_1965_Modernist_Cream", _tex_plaster((235, 220, 184), (210, 195, 160)), roughness=0.68)
        mat_terra = _make_tex_mat("HoaBinh_Terracotta_Trim", _tex_plaster((166, 84, 58), (140, 68, 46)), roughness=0.72)
        mat_roof = _make_tex_mat("HoaBinh_Roof_Slate", _tex_plaster((78, 86, 94), (64, 70, 78)), roughness=0.58)
        mat_glow = _make_tex_mat("HoaBinh_Marquee_WarmNightGlow", _tex_plaster((255, 224, 146), (248, 196, 96)), emissive=(0.90, 0.65, 0.22), roughness=0.25)

        scene.add_geometry(_box_mesh(0, -1.65, 0, 64.0, 3.7, 56.0, mat_stone))
        # Khối rạp chính kiến trúc 1965 & tháp mặt đứng vòng cung hướng quảng trường (-Z)
        scene.add_geometry(_box_mesh(0, 6.2, 4.0, 46.0, 12.0, 34.0, mat_cream))
        scene.add_geometry(_cyl_mesh(0, 0.2, -13.0, 16.0, 16.0, 13.5, 24, mat_cream))
        # Mái vươn đón khách + bảng hiệu rực sáng đêm
        scene.add_geometry(_box_mesh(0, 4.8, -21.0, 34.0, 1.1, 10.0, mat_terra))
        scene.add_geometry(_box_mesh(0, 6.2, -25.8, 28.0, 2.2, 1.0, mat_glow))
        scene.add_geometry(_box_mesh(0, 2.4, -20.5, 26.0, 3.8, 1.2, mat_glow))
        # Hệ lam đứng che nắng Modernist
        for lx in range(-18, 21, 3):
            scene.add_geometry(_box_mesh(float(lx), 9.6, -15.5, 0.45, 7.6, 1.2, mat_cream))
        scene.add_geometry(_box_mesh(0, 12.8, 2.0, 48.0, 1.4, 38.0, mat_roof))
        meta = {
            "out_id": "ultra_lm_49_rap_hoa_binh_khu_hoa_binh",
            "short_label": "Rap Hoa Binh",
            "name_vi": "Rạp Hòa Bình & Cụm Di Sản Modernist Khu Hòa Bình Đà Lạt Ultra-LOD0",
            "name_en": "Hoa Binh Cinema & Historic Square Complex Ultra-LOD0",
            "wave": 12,
        }

    elif slot4_id == "lm_52_nha_tho_ka_don_don_duong":
        mat_stone = _make_tex_mat("KaDon_Basalt_Yard_Plinth", _tex_plaster((132, 126, 118), (112, 106, 98)), roughness=0.88)
        mat_wood = _make_tex_mat("KaDon_RedPine_Vertical_Louvers", _tex_pine_slats(), roughness=0.66)
        mat_roof = _make_tex_mat("KaDon_DarkSlate_SteepGable", _tex_plaster((62, 58, 56), (48, 44, 42)), roughness=0.60)
        mat_glow = _make_tex_mat("KaDon_WarmSanctuary_NightGlow", _tex_plaster((255, 212, 130), (242, 182, 88)), emissive=(0.86, 0.58, 0.16), roughness=0.35)

        scene.add_geometry(_box_mesh(0, -1.65, 0, 74.0, 3.7, 64.0, mat_stone))
        # Lõi thánh đường tỏa ánh sáng ấm qua khe lam gỗ thông đỏ
        scene.add_geometry(_box_mesh(0, 5.0, 0, 26.0, 9.6, 46.0, mat_glow))
        # Hệ lam gỗ thông bao quanh 2 bên & mặt đứng
        scene.add_geometry(_box_mesh(-13.8, 5.2, 0, 1.4, 10.0, 48.0, mat_wood))
        scene.add_geometry(_box_mesh(13.8, 5.2, 0, 1.4, 10.0, 48.0, mat_wood))
        # Mái chữ A dốc đặc trưng sà thấp gần mặt đất (2 cánh mái nghiêng)
        m_left = trimesh.creation.box(extents=[24.0, 0.85, 54.0])
        m_left.apply_transform(trimesh.transformations.rotation_matrix(math.radians(42.0), [0, 0, 1]))
        m_left.apply_translation([-8.6, 9.8, 0.0])
        v = m_left.vertices
        m_left.visual = trimesh.visual.TextureVisuals(uv=np.column_stack([v[:, 2] * 0.08, v[:, 1] * 0.08]), material=mat_roof)
        scene.add_geometry(m_left)

        m_right = trimesh.creation.box(extents=[24.0, 0.85, 54.0])
        m_right.apply_transform(trimesh.transformations.rotation_matrix(math.radians(-42.0), [0, 0, 1]))
        m_right.apply_translation([8.6, 9.8, 0.0])
        v2 = m_right.vertices
        m_right.visual = trimesh.visual.TextureVisuals(uv=np.column_stack([v2[:, 2] * 0.08, v2[:, 1] * 0.08]), material=mat_roof)
        scene.add_geometry(m_right)

        # Tháp chuông gỗ thanh thoát bên cạnh
        scene.add_geometry(_box_mesh(-24.0, 9.2, -16.0, 4.2, 18.0, 4.2, mat_wood))
        scene.add_geometry(_box_mesh(-24.0, 19.0, -16.0, 1.2, 3.8, 0.4, mat_glow))
        scene.add_geometry(_box_mesh(-24.0, 19.8, -16.0, 2.8, 0.4, 0.4, mat_glow))
        meta = {
            "out_id": "ultra_lm_52_nha_tho_ka_don_don_duong",
            "short_label": "Nha Tho Go Ka Don",
            "name_vi": "Nhà thờ Gỗ Ka Đơn Đơn Dương (Kiến trúc Gỗ Thông Bản Địa Đạt Giải Thưởng Quốc Tế) Ultra-LOD0",
            "name_en": "Ka Don Wooden Church Don Duong Ultra-LOD0",
            "wave": 12,
        }
    else:
        raise ValueError(f"Chưa hỗ trợ dựng tùy biến cho {slot4_id}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = scene.export(file_type="glb")
    tmp_raw = out_path.with_suffix(".tmp.glb")
    tmp_raw.write_bytes(raw_bytes)
    stats = optimize_glb_textures_and_pack(tmp_raw, out_path, max_dim=512, jpeg_quality=86)
    tmp_raw.unlink(missing_ok=True)
    return stats, meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, choices=[1, 2], required=True)
    args = ap.parse_args()

    batch_ids = (
        [
            "lm_37_biet_dien_tran_le_xuan",
            "lm_38_giao_hoang_hoc_vien",
            "lm_39_lang_nguyen_huu_hao",
            "lm_40_thien_vuong_co_sat",
            "lm_41_lang_biet_thu_co_cadasa",
            "lm_42_nha_tho_thanh_mau",
            "lm_43_chua_linh_quang",
            "lm_44_hoc_vien_luc_quan_dalat",
        ]
        if args.batch == 1
        else [
            "lm_45_nha_tho_chi_lang",
            "lm_46_ho_than_tho_doi_thong_hai_mo",
            "lm_47_san_van_dong_da_lat",
            "lm_48_samten_hills_kinh_luan_dran",
            "lm_49_rap_hoa_binh_khu_hoa_binh",
            "lm_50_chua_linh_phong_su_nu",
            "lm_51_nha_cau_lac_bo_golf_doi_cu",
            "lm_52_nha_tho_ka_don_don_duong",
        ]
    )

    cop = CopernicusGlo30Mosaic(CACHE_DIR / "copernicus")
    lm_doc = json.loads(LM_MANIFEST_PATH.read_text(encoding="utf-8"))
    lm_by_id = {x["id"]: x for x in lm_doc["landmarks"]}

    drv_by_id = {}
    if DRV_MANIFEST_PATH.exists():
        d_doc = json.loads(DRV_MANIFEST_PATH.read_text(encoding="utf-8"))
        drv_by_id = {x["id"]: x for x in d_doc.get("landmarks_ultra", [])}

    ultra_doc = json.loads(ULTRA_MANIFEST_PATH.read_text(encoding="utf-8"))
    ultra_list = ultra_doc["landmarks_ultra"]
    ultra_idx_by_rep = {e.get("replaces_slot4_id"): i for i, e in enumerate(ultra_list) if e.get("replaces_slot4_id")}

    updated_files: list[pathlib.Path] = []
    for lid in batch_ids:
        le = lm_by_id[lid]
        x_m = float(le["x_m"])
        y_m = float(le["y_m"])
        z_dem = round(cop.sample_msl_scalar(x_m, y_m) - Z0_MSL, 3)
        elev_msl = round(Z0_MSL + z_dem, 3)

        if lid in DRIVE_MAPPING:
            cfg = DRIVE_MAPPING[lid]
            out_id = cfg["out_id"]
            src_glb = pick_richest_drive_variant(cfg["drv_id"])
            dst_glb = ULTRA_DIR / f"{out_id}.glb"
            qa_stats = optimize_glb_textures_and_pack(src_glb, dst_glb, max_dim=512, jpeg_quality=84)
            drv_meta = drv_by_id.get(cfg["drv_id"], {})
            entry = {
                "id": out_id,
                "short_label": cfg["short_label"],
                "replaces_slot4_id": lid,
                "name_vi": drv_meta.get("name_vi") or f"{le['name_vi']} Ultra-LOD0",
                "name_en": drv_meta.get("name_en") or f"{le['name_en']} Ultra-LOD0",
                "wave": cfg["wave"],
                "slot": 22,
                "tile_id": le["tile_id"],
                "ring": le.get("ring", 1),
                "lat": le["lat"],
                "lon": le["lon"],
                "elev_msl_m": elev_msl,
                "x_m": round(x_m, 3),
                "y_m": round(y_m, 3),
                "z_local_m": z_dem,
                "gltf_position": [round(x_m, 3), z_dem, round(-y_m, 3)],
                "heading_deg": le.get("heading_deg", 180.0),
                "rotation_y_rad": le.get("rotation_y_rad", -math.pi),
                "architectural_style": le.get("architectural_style", ""),
                "year_completed": le.get("year_completed", ""),
                "description_vi": le.get("description_vi", ""),
                "glb_path": f"02_ASSETS_3D/hero_landmarks_ultra/{out_id}.glb",
                "sha256": qa_stats["sha256"],
                "qa": {**qa_stats, "local_pivot_compatible": True},
            }
            print(f"[UPGRADE {lid}] src={src_glb.name} -> {dst_glb.name} ({qa_stats['size_bytes']//1024}KB, {qa_stats['triangles']} tris, {qa_stats['materials_count']} mats, z={z_dem}m)", flush=True)
        else:
            out_id = f"ultra_{lid}"
            dst_glb = ULTRA_DIR / f"{out_id}.glb"
            qa_stats, cmeta = build_custom_ultra_landmark(lid, dst_glb)
            out_id = cmeta["out_id"]
            entry = {
                "id": out_id,
                "short_label": cmeta["short_label"],
                "replaces_slot4_id": lid,
                "name_vi": cmeta["name_vi"],
                "name_en": cmeta["name_en"],
                "wave": cmeta["wave"],
                "slot": 22,
                "tile_id": le["tile_id"],
                "ring": le.get("ring", 1),
                "lat": le["lat"],
                "lon": le["lon"],
                "elev_msl_m": elev_msl,
                "x_m": round(x_m, 3),
                "y_m": round(y_m, 3),
                "z_local_m": z_dem,
                "gltf_position": [round(x_m, 3), z_dem, round(-y_m, 3)],
                "heading_deg": le.get("heading_deg", 180.0),
                "rotation_y_rad": le.get("rotation_y_rad", -math.pi),
                "architectural_style": le.get("architectural_style", ""),
                "year_completed": le.get("year_completed", ""),
                "description_vi": le.get("description_vi", ""),
                "glb_path": f"02_ASSETS_3D/hero_landmarks_ultra/{out_id}.glb",
                "sha256": qa_stats["sha256"],
                "qa": {**qa_stats, "local_pivot_compatible": True},
            }
            print(f"[CUSTOM {lid}] -> {dst_glb.name} ({qa_stats['size_bytes']//1024}KB, {qa_stats['triangles']} tris, {qa_stats['materials_count']} mats, z={z_dem}m)", flush=True)

        updated_files.append(dst_glb)
        if lid in ultra_idx_by_rep:
            ultra_list[ultra_idx_by_rep[lid]] = entry
        else:
            ultra_idx_by_rep[lid] = len(ultra_list)
            ultra_list.append(entry)

    ultra_doc["summary_metrics"]["completed_landmarks_count"] = len(ultra_list)
    ultra_doc["summary_metrics"]["target_total_landmarks"] = 52
    ultra_doc["summary_metrics"]["registry_coverage_percent"] = round(len(ultra_list) * 100.0 / 52.0, 1)
    ultra_doc["summary_metrics"]["cumulative_total_triangles"] = sum(e["qa"]["triangles"] for e in ultra_list if "qa" in e)
    ultra_doc["summary_metrics"]["cumulative_total_vertices"] = sum(e["qa"]["vertices"] for e in ultra_list if "qa" in e)

    with sync_lock():
        ULTRA_MANIFEST_PATH.write_text(json.dumps(ultra_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        updated_files.append(ULTRA_MANIFEST_PATH)
        copied = backup_to_drive(updated_files)
        print(f"[BACKUP] Đã sao lưu {copied} tệp lên Google Drive cục bộ.", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
