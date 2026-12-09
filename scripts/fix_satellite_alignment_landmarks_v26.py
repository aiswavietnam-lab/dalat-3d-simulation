#!/usr/bin/env python3
"""
fix_satellite_alignment_landmarks_v26.py
Chuẩn hóa 100% vị trí, góc xoay & cao độ bám DEM cho 52 Hero Landmarks và tc_02 Cáp treo Đồi Robin,
khử triệt để sai lệch với ảnh vệ tinh Google Z18/Z19 & OpenStreetMap.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
from datetime import datetime, timezone
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
from shapely.geometry import Polygon
from shapely.ops import unary_union

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from audit_landmarks_local_plan import (
    fetch_google_local,
    latlon_to_local,
    local_to_latlon,
    xy_to_tile_id,
)
from audit_urban_plan_vs_satellite import (
    load_osm_masks_for_sector,
    read_glb_tris_xz,
    xy_to_px,
)
from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler

REPO_ROOT = SCRIPTS_DIR.parent
HERO_MANIFEST = REPO_ROOT / "assets" / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
TC_MANIFEST = REPO_ROOT / "assets" / "tourism_complexes" / "tourism_complexes_manifest.json"
OSM_BLDG_CACHE = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\INPUT\dalat_real_cache\osm_buildings_v2.json")
OUT_QA_DIR = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\qa_v26_sat_audit")

# Bảng tọa độ mặt đất (x_east_m, y_north_m) đã xác minh từ Google Satellite Z18/Z19 + OSM + Photon
# Kèm danh sách một số điểm cần giữ rot hoặc chỉnh góc xoay
EXACT_TARGET_OVERRIDES_XY: dict[str, tuple[float, float]] = {
    # Các công trình vừa xác minh trực quan từng mét trên ảnh Google Z18/Z19 (tinh chỉnh đợt 2 cho 16 điểm)
    "tc_02_cap_treo_doi_robin_truc_lam": (-165.0, -1890.0),
    "ultra_lm_02_ga_da_lat": (1013.0, 155.0),
    "ultra_lm_03_nha_tho_con_ga": (-824.1, -474.7),
    "ultra_lm_04_truong_cdsp_dalat": (822.6, 565.7),
    "ultra_lm_07_dinh_3_bao_dai": (-1692.9, -1148.6),
    "ultra_lm_08_dinh_2_bao_dai": (294.4, -533.2),
    "ultra_lm_09_dinh_1_bao_dai": latlon_to_local(11.944455, 108.469868),      # (2680.2, 449.3) Dinh I Bảo Đại giữa rừng thông
    "ultra_lm_10_domaine_de_marie": (-1648.6, 1033.7),
    "ultra_lm_11_crazy_house": (-1612.5, -609.8),
    "ultra_lm_12_dalat_palace_hotel": (-531.9, -321.4),
    "ultra_lm_13_bao_tang_lam_dong": (1595.0, 17.4),
    "ultra_lm_14_vuon_hoa_tp": (495.0, 1170.0),                                # Sân vườn hoa phía trong cổng tròn Vườn hoa TP (0% đường/nước)
    "ultra_lm_15_thien_vien_truc_lam": (-1140.6, -4036.6),                     # Đỉnh núi Phụng Hoàng Trúc Lâm
    "ultra_lm_16_chua_linh_phuoc": (5902.6, 424.7),
    "ultra_lm_17_thung_lung_tinh_yeu": (340.5, 4626.2),                        # KDL Thung Lũng Tình Yêu OSM
    "ultra_lm_18_phan_vien_sinh_hoc": latlon_to_local(11.971262, 108.421826),  # (-2552.1, 3433.4) Lâu đài đá Gothic
    "ultra_lm_19_thuy_dien_ankroet": (-8120.0, 5742.0),                        # Bờ Nam đập đá & nhà máy Thủy điện Ankroet (giảm ngập hồ)
    "ultra_lm_20_dinh_langbiang": (-3502.5, 10272.7),                          # Đỉnh Radar Langbiang 1929m (sân & mái radar Z19)
    "ultra_lm_21_lang_cu_lan": (-8938.0, 9672.0),                              # Nhà Rông & 6 nhà sàn Làng Cù Lần cạnh Hồ Trái Tim
    "ultra_lm_22_dien_gio_cau_dat": (13895.0, -6720.0),                        # Giữa cụm tuabin Điện gió Cầu Đất
    "ultra_lm_23_san_bay_lien_khuong": (-8381.6, -21303.0),                    # Nhà ga hoa dã quỳ Sân bay Liên Khương
    "ultra_lm_24_chua_linh_an_nam_ban": (-12160.8, -12909.7),
    "ultra_lm_25_dai_hoc_da_lat": (-140.8, 1665.9),
    "ultra_lm_26_nha_tho_cam_ly": (-2531.8, 388.6),
    "ultra_lm_27_vien_pasteur_da_lat": (-1955.8, -790.8),
    "ultra_lm_28_chua_linh_quy_phap_an": (-13800.0, -21600.0),                 # Đồi xanh trống sạch không nhà dân trên probe hill_C
    "ultra_lm_29_cuc_ban_do_dalat": (768.1, 357.9),
    "ultra_lm_30_thien_vien_van_hanh": (-154.6, 2622.4),
    "ultra_lm_31_nha_tho_du_sinh": (-2932.4, -748.7),
    "ultra_lm_32_duong_ham_dieu_khac": (-3707.0, -6406.2),                     # Đường hầm Điêu khắc trên bán đảo phía Tây Tuyền Lâm
    "ultra_lm_33_couvent_des_oiseaux": (-2495.9, -225.3),
    "ultra_lm_34_chua_linh_son": (-897.3, 1097.1),
    "ultra_lm_35_dinh_tinh_truong": (-858.9, 598.6),
    "ultra_lm_36_nha_may_che_cau_dat_1927": (12840.0, -8052.0),                # Hai xưởng dài mái tôn xanh Nhà máy Chè cổ Cầu Đất
    "ultra_lm_37_biet_dien_tran_le_xuan": (-2058.6, 351.2),
    "ultra_lm_38_giao_hoang_hoc_vien": (-312.6, 951.9),
    "ultra_lm_39_lang_nguyen_huu_hao": (-3281.0, 286.8),
    "ultra_lm_40_thien_vuong_co_sat": (1560.8, -1611.5),
    "ultra_lm_41_lang_biet_thu_co_cadasa": (995.0, -267.0),                    # Sâu trong khuôn viên Nam tránh đè mặt đường Trần Hưng Đạo
    "ultra_lm_42_nha_tho_thanh_mau": (-968.0, 3675.0),                         # Nhà thờ mái đỏ Đồi Thánh Mẫu
    "ultra_lm_43_chua_linh_quang": (-1834.5, 1839.6),
    "ultra_lm_44_hoc_vien_luc_quan_dalat": (2410.0, 1696.0),                   # Tòa Hiệu bộ mái ngói đỏ Học viện Lục quân
    "ultra_lm_45_nha_tho_chi_lang": (2822.0, 1724.0),                          # Nhà thờ Chi Lăng (tránh sát đường Ngô Văn Sở)
    "ultra_lm_46_ho_than_tho_doi_thong_hai_mo": (3575.0, 1865.0),              # Mũi đồi thông bờ Tây Hồ Than Thở (khử ngập nước)
    "ultra_lm_47_san_van_dong_da_lat": (-1406.5, 2112.9),                      # SVĐ Langbiang 1 Xô Viết Nghệ Tĩnh
    "ultra_lm_48_samten_hills_kinh_luan_dran": (-2322.0, -27610.0),            # Tâm đài sen Đại Bảo Tháp Kinh Luân bằng đồng
    "ultra_lm_49_rap_hoa_binh_khu_hoa_binh": (-963.5, 258.8),
    "ultra_lm_50_chua_linh_phong_su_nu": (2132.0, -1198.0),                    # Lùi triền đồi Tây-Bắc tránh đè Hoàng Hoa Thám
    "ultra_lm_51_nha_cau_lac_bo_golf_doi_cu": (-71.8, 676.9),                  # Tòa Clubhouse Sân Golf Đồi Cù trên ảnh Z19
    "ultra_lm_52_nha_tho_ka_don_don_duong": (6092.6, -23976.0),                # Chính tâm mái gỗ Nhà thờ Ka Đơn
}

# Khóa góc xoay thủ công (độ) cho công trình có hình khối định hướng rõ trên ảnh vệ tinh
EXACT_ROTATION_OVERRIDES_DEG: dict[str, float] = {
    "ultra_lm_02_ga_da_lat": -145.0,
    "ultra_lm_18_phan_vien_sinh_hoc": -65.0,
}

REFINED_V2_IDS = {
    "tc_02_cap_treo_doi_robin_truc_lam",
    "ultra_lm_02_ga_da_lat",
    "ultra_lm_18_phan_vien_sinh_hoc",
    "ultra_lm_19_thuy_dien_ankroet",
    "ultra_lm_21_lang_cu_lan",
    "ultra_lm_23_san_bay_lien_khuong",
    "ultra_lm_28_chua_linh_quy_phap_an",
    "ultra_lm_36_nha_may_che_cau_dat_1927",
    "ultra_lm_41_lang_biet_thu_co_cadasa",
    "ultra_lm_42_nha_tho_thanh_mau",
    "ultra_lm_44_hoc_vien_luc_quan_dalat",
    "ultra_lm_45_nha_tho_chi_lang",
    "ultra_lm_46_ho_than_tho_doi_thong_hai_mo",
    "ultra_lm_48_samten_hills_kinh_luan_dran",
    "ultra_lm_50_chua_linh_phong_su_nu",
    "ultra_lm_52_nha_tho_ka_don_don_duong",
}

# Ánh xạ thẳng tên OSM building polygon ưu tiên để tối ưu góc xoay (IoU)
OSM_ROTATE_PREF_KW: dict[str, list[str]] = {
    "ultra_lm_03_nha_tho_con_ga": ["nha tho chanh toa", "chinh toa"],
    "ultra_lm_04_truong_cdsp_dalat": ["cao dang su pham", "cdsp"],
    "ultra_lm_10_domaine_de_marie": ["domaine de marie"],
    "ultra_lm_12_dalat_palace_hotel": ["dalat palace"],
    "ultra_lm_24_chua_linh_an_nam_ban": ["linh an tu"],
    "ultra_lm_25_dai_hoc_da_lat": ["a3", "dai hoc da lat"],
    "ultra_lm_30_thien_vien_van_hanh": ["van hanh"],
    "ultra_lm_31_nha_tho_du_sinh": ["du sinh"],
    "ultra_lm_33_couvent_des_oiseaux": ["couvent des oiseaux"],
}


def compute_tris_center_and_bounds(tris_xz: np.ndarray) -> tuple[float, float, float, float, float, float]:
    """Tính tâm & bbox (cx, cy_north, minx, maxx, miny, maxy) từ mảng tam giác (N,3,2)."""
    if len(tris_xz) == 0:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    pts = tris_xz.reshape(-1, 2)
    minx, miny = float(pts[:, 0].min()), float(pts[:, 1].min())
    maxx, maxy = float(pts[:, 0].max()), float(pts[:, 1].max())
    return 0.5 * (minx + maxx), 0.5 * (miny + maxy), minx, maxx, miny, maxy


def load_osm_building_polygons() -> list[tuple[str, float, float, Polygon]]:
    if not OSM_BLDG_CACHE.exists():
        return []
    raw = json.loads(OSM_BLDG_CACHE.read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else raw.get("buildings", raw.get("elements", []))
    out: list[tuple[str, float, float, Polygon]] = []
    for b in items:
        pts = b.get("pts") or b.get("polygon") or []
        if len(pts) < 3:
            continue
        try:
            poly = Polygon(pts)
            if not poly.is_valid:
                poly = poly.buffer(0)
            if poly.is_empty or poly.area < 12.0:
                continue
            c = poly.centroid
            name = str(b.get("name", "") or "").strip()
            out.append((name, float(c.x), float(c.y), poly))
        except Exception:
            continue
    return out


def find_best_rotation_for_osm(
    glb_path: pathlib.Path,
    base_rot_rad: float,
    target_x: float,
    target_yn: float,
    nearby_polys: list[Polygon],
) -> float:
    """Tinh chỉnh góc xoay quanh base_rot_rad (±55 độ) để khớp đa giác OSM tốt nhất."""
    if not nearby_polys:
        return base_rot_rad
    osm_union = unary_union(nearby_polys)
    if osm_union.is_empty:
        return base_rot_rad

    # Đọc tam giác gốc ở rot=0, offset=0
    local_tris = read_glb_tris_xz(glb_path, offset_xyz=(0.0, 0.0, 0.0), rot_y_rad=0.0)
    if len(local_tris) == 0:
        return base_rot_rad
    # Lấy đại diện convex hull / sample để tính nhanh IoU footprint
    pts_local = local_tris.reshape(-1, 2)
    # Dịch về tâm cục bộ trước khi xoay (theo góc X, -Y_n)
    # Chú ý: read_glb_tris_xz xoay quanh (0,0) bằng cos/sin(rot_y) với z_rot = -sin*x + cos*z, x_rot = cos*x + sin*z, y_n = -z_rot
    best_rot = base_rot_rad
    best_score = -1.0

    # Mẫu 1 tập tam giác lớn hoặc hộp bao ngoại tiếp lưới
    step_tri = max(1, len(local_tris) // 250)
    sub_tris = local_tris[::step_tri]

    for d_deg in range(-58, 60, 2):
        cand_rot = base_rot_rad + math.radians(d_deg)
        c, s = math.cos(cand_rot), math.sin(cand_rot)
        # Chuyển ngược từ (x, y_n) sang gltf (x, z = -y_n) để xoay đúng Three.js
        gx = sub_tris[:, :, 0]
        gz = -sub_tris[:, :, 1]
        rx = c * gx + s * gz
        rz = -s * gx + c * gz
        ryn = -rz
        # Tính tâm tại rot=cand_rot để đặt mesh_center trùng (target_x, target_yn)
        cx_r = 0.5 * (float(rx.min()) + float(rx.max()))
        cyn_r = 0.5 * (float(ryn.min()) + float(ryn.max()))
        wx = rx + (target_x - cx_r)
        wyn = ryn + (target_yn - cyn_r)
        polys_tri = []
        for t_i in range(len(wx)):
            p = Polygon([(wx[t_i, 0], wyn[t_i, 0]), (wx[t_i, 1], wyn[t_i, 1]), (wx[t_i, 2], wyn[t_i, 2])])
            if p.is_valid and p.area > 0.2:
                polys_tri.append(p)
        if not polys_tri:
            continue
        mesh_u = unary_union(polys_tri)
        inter = mesh_u.intersection(osm_union).area
        union = mesh_u.union(osm_union).area
        iou = inter / union if union > 1.0 else 0.0
        # Ưu tiên giữ góc gần góc gốc nếu điểm bằng nhau
        score = iou - 0.0001 * abs(d_deg)
        if score > best_score:
            best_score = score
            best_rot = cand_rot
    return best_rot


def build_contact_sheet(records: list[dict[str, Any]], out_path: pathlib.Path, cols: int = 4) -> None:
    w, h = 440, 440
    rows = math.ceil(len(records) / cols)
    canvas = Image.new("RGB", (cols * w, rows * h), (16, 18, 22))
    for i, rec in enumerate(records):
        cx, cy = rec["new_cx"], rec["new_yn"]
        max_dim = max(rec["size_x"], rec["size_yn"], 70.0)
        span = max(85.0, min(260.0, max_dim * 1.35))
        zoom = 19 if span <= 170 else 18
        img = fetch_google_local(cx, cy, span, zoom=zoom, out_px=w)
        draw = ImageDraw.Draw(img)

        min_x, max_x = cx - span, cx + span
        min_y, max_y = cy - span, cy + span

        # Vẽ road & water mask OSM nhẹ để nhìn va chạm đường/nước
        try:
            wm, rm, rlines, _ = load_osm_masks_for_sector(min_x, max_x, min_y, max_y, w)
            for seg in rlines:
                if len(seg) >= 2:
                    draw.line([tuple(p) for p in seg], fill=(0, 220, 255), width=2)
        except Exception:
            pass

        # Vẽ từng cạnh tam giác ngoại biên / sample footprint màu vàng tươi
        tris = rec["tris_xz"]
        step = max(1, len(tris) // 350)
        for t in tris[::step]:
            pts = [xy_to_px(float(t[k, 0]), float(t[k, 1]), min_x, max_x, min_y, max_y, w) for k in range(3)]
            draw.line([pts[0], pts[1], pts[2], pts[0]], fill=(255, 220, 40), width=1)

        # Vẽ tâm mới (đỏ) & tâm cũ (tím nếu di chuyển > 12m)
        px_new = xy_to_px(cx, cy, min_x, max_x, min_y, max_y, w)
        draw.ellipse([(px_new[0] - 5, px_new[1] - 5), (px_new[0] + 5, px_new[1] + 5)], outline=(255, 50, 50), width=2)
        if rec["moved_m"] > 12.0:
            px_old = xy_to_px(rec["old_cx"], rec["old_yn"], min_x, max_x, min_y, max_y, w)
            if 0 <= px_old[0] < w and 0 <= px_old[1] < h:
                draw.ellipse([(px_old[0] - 5, px_old[1] - 5), (px_old[0] + 5, px_old[1] + 5)], outline=(210, 90, 255), width=2)

        draw.rectangle([(0, 0), (w, 40)], fill=(12, 14, 18))
        tag_col = (120, 255, 160) if rec["moved_m"] > 5.0 else (200, 230, 255)
        draw.text((7, 5), f"{rec['id'][:30]} (d={rec['moved_m']:.0f}m)", fill=(255, 225, 90))
        draw.text((7, 21), f"rot={math.degrees(rec['new_rot']):.1f}deg y={rec['new_y']:.1f} road={rec['road_pct']:.1f}% wat={rec['water_pct']:.1f}%", fill=tag_col)
        r_idx, c_idx = divmod(i, cols)
        canvas.paste(img, (c_idx * w, r_idx * h))
    canvas.save(out_path, quality=95, subsampling=0)
    print("Saved contact sheet:", out_path)


def check_tris_road_water(tris_xz: np.ndarray, water_mask_size: int = 320) -> tuple[float, float]:
    if len(tris_xz) == 0:
        return 0.0, 0.0
    pts = tris_xz.reshape(-1, 2)
    min_x, max_x = float(pts[:, 0].min()) - 25.0, float(pts[:, 0].max()) + 25.0
    min_y, max_y = float(pts[:, 1].min()) - 25.0, float(pts[:, 1].max()) + 25.0
    span_x = max(80.0, max_x - min_x)
    span_y = max(80.0, max_y - min_y)
    max_s = max(span_x, span_y)
    cx, cy = 0.5 * (min_x + max_x), 0.5 * (min_y + max_y)
    bx0, bx1 = cx - 0.5 * max_s, cx + 0.5 * max_s
    by0, by1 = cy - 0.5 * max_s, cy + 0.5 * max_s
    wm, rm, _, _ = load_osm_masks_for_sector(bx0, bx1, by0, by1, water_mask_size)

    # Tạo mask từ các tam giác để đếm tỷ lệ pixel giao đường / nước
    mask_img = Image.new("L", (water_mask_size, water_mask_size), 0)
    draw = ImageDraw.Draw(mask_img)
    for t in tris_xz:
        p = [xy_to_px(float(t[k, 0]), float(t[k, 1]), bx0, bx1, by0, by1, water_mask_size) for k in range(3)]
        draw.polygon(p, fill=255)
    m_arr = np.asarray(mask_img) > 0
    tot = int(m_arr.sum())
    if tot == 0:
        return 0.0, 0.0
    r_pct = float((m_arr & rm).sum()) / tot * 100.0
    w_pct = float((m_arr & wm).sum()) / tot * 100.0
    return r_pct, w_pct


def main() -> None:
    only_refined = "--only-refined" in sys.argv
    OUT_QA_DIR.mkdir(parents=True, exist_ok=True)
    sampler = TerrainSurfaceSampler()
    osm_polys = load_osm_building_polygons() if not only_refined else []
    print(f"Loaded OSM buildings: {len(osm_polys)} (only_refined={only_refined})")

    hero_data = json.loads(HERO_MANIFEST.read_text(encoding="utf-8"))
    tc_data = json.loads(TC_MANIFEST.read_text(encoding="utf-8"))

    # Thu thập danh sách 52 Hero + tc_02 để xử lý đồng nhất
    all_records: list[dict[str, Any]] = []
    qa_sheet_records: list[dict[str, Any]] = []

    def process_entry(entry: dict[str, Any], glb_path: pathlib.Path, is_tc02: bool = False) -> None:
        lid = entry["id"]
        if only_refined and lid not in REFINED_V2_IDS:
            return
        gp_old = entry.get("gltf_position", [0.0, 0.0, 0.0])
        old_rot = float(entry.get("rotation_y_rad", 0.0))

        # Đo tâm hiện tại của GLB trong hệ thế giới
        if glb_path.exists():
            tris_old = read_glb_tris_xz(glb_path, offset_xyz=tuple(gp_old), rot_y_rad=old_rot)
            old_cx, old_yn, _, _, _, _ = compute_tris_center_and_bounds(tris_old)
        else:
            old_cx, old_yn = float(gp_old[0]), -float(gp_old[2])

        target_x, target_yn = EXACT_TARGET_OVERRIDES_XY.get(lid, (old_cx, old_yn))
        new_rot = math.radians(EXACT_ROTATION_OVERRIDES_DEG[lid]) if lid in EXACT_ROTATION_OVERRIDES_DEG else old_rot

        # Nếu là Hero nằm trong danh sách cần căn chỉnh góc xoay với OSM
        if lid not in EXACT_ROTATION_OVERRIDES_DEG and lid in OSM_ROTATE_PREF_KW and glb_path.exists() and osm_polys:
            kws = OSM_ROTATE_PREF_KW[lid]
            near = [
                p for nm, px, py, p in osm_polys
                if math.hypot(px - target_x, py - target_yn) < 90.0
                and (not nm or any(k in nm.lower() for k in kws))
            ]
            if not near:
                near = [p for _, px, py, p in osm_polys if math.hypot(px - target_x, py - target_yn) < 55.0]
            if near:
                new_rot = find_best_rotation_for_osm(glb_path, old_rot, target_x, target_yn, near)

        # Giải ngược Internal GLB Pivot Offset ở góc new_rot để mesh_center trùng (target_x, target_yn)
        if glb_path.exists():
            tris_local = read_glb_tris_xz(glb_path, offset_xyz=(0.0, 0.0, 0.0), rot_y_rad=new_rot)
            piv_x, piv_yn, lx0, lx1, ly0, ly1 = compute_tris_center_and_bounds(tris_local)
            sx, syn = lx1 - lx0, ly1 - ly0
        else:
            piv_x, piv_yn, sx, syn = 0.0, 0.0, 60.0, 60.0

        gp_x = target_x - piv_x
        gp_z = -(target_yn - piv_yn)

        # Tính cao độ DEM thực tế bằng TerrainSurfaceSampler
        dem_y = float(sampler.sample(gp_x, gp_z))
        # Riêng Thủy Tạ trên mặt nước Hồ Xuân Hương giữ tối thiểu y >= 0.12
        if lid == "ultra_lm_06_nha_hang_thuy_ta":
            dem_y = max(0.12, dem_y)

        # Bắn lại tọa độ thực trên GLB sau chỉnh sửa để đo QA
        tris_new = read_glb_tris_xz(glb_path, offset_xyz=(gp_x, dem_y, gp_z), rot_y_rad=new_rot) if glb_path.exists() else np.zeros((0, 3, 2))
        new_cx, new_yn, _, _, _, _ = compute_tris_center_and_bounds(tris_new)
        road_pct, water_pct = check_tris_road_water(tris_new)

        lat_new, lon_new = local_to_latlon(target_x, target_yn)
        tile_id_new = xy_to_tile_id(target_x, target_yn)
        moved_m = math.hypot(new_cx - old_cx, new_yn - old_yn)

        entry["lat"] = round(lat_new, 7)
        entry["lon"] = round(lon_new, 7)
        entry["x_m"] = round(gp_x, 3)
        entry["y_m"] = round(-gp_z, 3)
        entry["z_local_m"] = round(dem_y, 3)
        entry["elev_msl_m"] = round(1478.0 + dem_y, 3)
        entry["gltf_position"] = [round(gp_x, 3), round(dem_y, 3), round(gp_z, 3)]
        entry["rotation_y_rad"] = round(new_rot, 6)
        entry["heading_deg"] = round((-math.degrees(new_rot)) % 360.0, 2)
        entry["tile_id"] = tile_id_new
        if is_tc02:
            entry["coordinate_space"] = "local_pivot_at_robin_hill"
            entry["mesh_center_xy_m"] = [round(new_cx, 2), round(new_yn, 2)]
        else:
            sa = entry.setdefault("satellite_alignment", {})
            sa["v26_mesh_center_xy_m"] = [round(new_cx, 2), round(new_yn, 2)]
            sa["v26_pivot_offset_m"] = [round(piv_x, 2), round(piv_yn, 2)]
            sa["v26_moved_from_v25_m"] = round(moved_m, 2)
            sa["v26_road_overlap_pct"] = round(road_pct, 2)
            sa["v26_water_overlap_pct"] = round(water_pct, 2)
            sa["v26_verified_utc"] = datetime.now(timezone.utc).isoformat()

        rec_summary = {
            "id": lid,
            "old_cx": round(old_cx, 2),
            "old_yn": round(old_yn, 2),
            "new_cx": round(new_cx, 2),
            "new_yn": round(new_yn, 2),
            "new_y": round(dem_y, 2),
            "old_rot": old_rot,
            "new_rot": new_rot,
            "moved_m": round(moved_m, 2),
            "road_pct": round(road_pct, 2),
            "water_pct": round(water_pct, 2),
            "tile_id": tile_id_new,
        }
        all_records.append(rec_summary)
        qa_sheet_records.append(
            {
                **rec_summary,
                "size_x": sx,
                "size_yn": syn,
                "tris_xz": tris_new,
            }
        )
        if moved_m > 1.0 or abs(new_rot - old_rot) > 0.02:
            print(f"  MOVED {lid:42s}: ({old_cx:8.1f},{old_yn:8.1f}) -> ({new_cx:8.1f},{new_yn:8.1f}) d={moved_m:7.1f}m | rot {math.degrees(old_rot):6.1f}->{math.degrees(new_rot):6.1f} | road={road_pct:4.1f}% wat={water_pct:4.1f}%")

    for item in hero_data["landmarks_ultra"]:
        glb_name = pathlib.Path(item["glb_path"]).name
        process_entry(item, REPO_ROOT / "assets" / "hero_landmarks_ultra" / glb_name, is_tc02=False)

    for comp in tc_data["complexes"]:
        cid = comp["id"]
        if cid == "tc_02_cap_treo_doi_robin_truc_lam":
            process_entry(comp, REPO_ROOT / "assets" / "tourism_complexes" / pathlib.Path(comp["glb_path"]).name, is_tc02=True)
        else:
            comp["superseded_by_hero_landmark"] = True
            comp["status"] = "superseded_v26"

    hero_data["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    hero_data["task_id"] = "W11_SATELLITE_ALIGNMENT_V26"
    HERO_MANIFEST.write_text(json.dumps(hero_data, ensure_ascii=False, indent=2), encoding="utf-8")

    tc_data["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    TC_MANIFEST.write_text(json.dumps(tc_data, ensure_ascii=False, indent=2), encoding="utf-8")

    if only_refined:
        build_contact_sheet(qa_sheet_records, OUT_QA_DIR / "heroes_refined_16_qa.jpg", cols=4)
    else:
        report_path = OUT_QA_DIR / "hero_alignment_v26_report.json"
        report_path.write_text(json.dumps(all_records, ensure_ascii=False, indent=2), encoding="utf-8")
        build_contact_sheet(qa_sheet_records[:20], OUT_QA_DIR / "heroes_after_sat_1.jpg")
        build_contact_sheet(qa_sheet_records[20:40], OUT_QA_DIR / "heroes_after_sat_2.jpg")
        build_contact_sheet(qa_sheet_records[40:], OUT_QA_DIR / "heroes_after_sat_3.jpg")


if __name__ == "__main__":
    main()
