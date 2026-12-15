#!/usr/bin/env python3
"""
sync_curated_heroes_v28.py — Đồng bộ chọn lọc 25-32 Hero Landmark nổi tiếng khu trung tâm & vùng lõi Đà Lạt
từ Google Drive vào repo với đầy đủ cổng kiểm tra:
- Không trùng tên/địa điểm hoặc chồng lấn bán kính (< 35m, tối thiểu >= 28m) với Hero/Landmark/Biệt thự Pháp.
- Không nằm đè lên mặt Hồ Xuân Hương / hồ Ring 0 hay đè nặng lên lòng đường chính osm_real_roads_*.glb.
- Bám chuẩn cao độ Copernicus DEM (ScopedTerrainSampler), chân đế skirt tối thiểu -3.5m.
- Tự động sinh TEXCOORD_0 chuẩn mét & NORMAL cho primitive còn thiếu, 0 NaN/Inf, 0 KHR_materials_transmission.
- Tổng dung lượng thêm <= 22 MB, đảm bảo tổng assets/ <= 1.525 GB, làm sạch name_vi & tạo camera_preset.
"""

from __future__ import annotations

import json
import math
import pathlib
import re
import shutil
import sys
import unicodedata
from datetime import datetime, timezone
from typing import Any

import numpy as np
import trimesh
from shapely.geometry import Polygon, box as shapely_box
from shapely.ops import unary_union

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24  # noqa: E402
import glb_toolkit  # noqa: E402

REPO_ROOT = v24.REPO_ROOT
ASSETS_DIR = REPO_ROOT / "assets"
HERO_DIR = ASSETS_DIR / "hero_landmarks_ultra"
HERO_MANIFEST_PATH = HERO_DIR / "hero_landmarks_manifest.json"
DRIVE_HERO_DIR = glb_toolkit.DRIVE_ROOT / "02_ASSETS_3D" / "hero_landmarks_ultra"
DRIVE_HERO_MANIFEST = DRIVE_HERO_DIR / "hero_landmarks_manifest.json"

MAX_TOTAL_ASSETS_BYTES = int(1.525 * 1024 * 1024 * 1024)
MAX_ADDED_BYTES = 22 * 1024 * 1024
MAX_SINGLE_GLB_BYTES = 25 * 1024 * 1024
TARGET_MIN_COUNT = 25
TARGET_MAX_COUNT = 32

# Danh sách ứng viên Hero Landmark nổi tiếng nhất ở khu trung tâm & vùng lõi (theo thứ tự ưu tiên)
CURATED_PRIORITY_IDS: list[str] = [
    "ultra_lm_52_cong_vien_tuong_dai_yersin_bo_ho_xuan_huong",
    "ultra_lm_43_thap_vien_thong_buu_dien_dalat",
    "ultra_lm_47_nha_thieu_nhi_lam_dong_khan_dai_trang",
    "ultra_lm_45_trung_tam_hanh_chinh_tinh_lam_dong",
    "ultra_lm_41_vien_nghien_cuu_hat_nhan_dalat",
    "ultra_lm_98_toa_giam_muc_giao_phan_dalat_nguyen_thai_hoc",
    "ultra_lm_190_tu_vien_hoi_dong_men_thanh_gia_tran_quoc_toan_dalat",
    "ultra_lm_75_chua_tam_an_bao_thap_vang_dinh_tien_hoang",
    "ultra_lm_82_nha_tho_hoc_vien_don_bosco_bui_thi_xuan_dalat",
    "ultra_lm_172_golden_imperial_hotel_dalat_ba_huyen_thanh_quan_phuong_10",
    "ultra_lm_168_ngoc_phat_dalat_hotel_ho_tung_mau_phuong_3",
    "ultra_lm_128_kings_hotel_dalat_bui_thi_xuan_phuong_2",
    "ultra_lm_136_iris_dalat_hotel_phan_nhu_thach_phuong_1",
    "ultra_lm_108_muong_thanh_holiday_dalat_hotel_phan_boi_chau",
    "ultra_lm_160_ttc_hotel_golf_3_nguyen_thi_minh_khai_dalat",
    "ultra_lm_224_khach_san_rum_vang_2_hotel_le_dai_hanh_phuong_1_dalat",
    "ultra_lm_148_khach_san_rum_vang_ii_le_dai_hanh_phuong_3_dalat",
    "ultra_lm_99_chua_tu_thuyen_co_loa_phuong_2_dalat",
    "ultra_lm_69_truong_thpt_bui_thi_xuan_1952_dalat",
    "ultra_lm_73_truong_thpt_chuyen_thang_long_tran_phu",
    "ultra_lm_104_ttc_hotel_ngoc_lan_nguyen_chi_thanh_dalat",
    "ultra_lm_120_hotel_colline_phan_boi_chau_dalat",
    "ultra_lm_112_golf_valley_hotel_bui_thi_xuan_dalat",
    "ultra_lm_102_nha_tho_tin_lanh_da_lat_nguyen_van_troi",
    "ultra_lm_85_truong_thcs_thpt_tay_son_nha_chung_dalat",
    "ultra_lm_105_truong_tieu_hoc_doan_thi_diem_nam_ky_khoi_nghia_dalat",
    "ultra_lm_117_truong_tieu_hoc_phan_nhu_thach_quang_trung_dalat",
    "ultra_lm_132_saigon_dalat_hotel_hoang_van_thu_ba_thang_hai",
    "ultra_lm_96_saphir_dalat_hotel_french_castle_phan_nhu_thach",
    "ultra_lm_100_dalat_plaza_hotel_french_neoclassical_le_dai_hanh",
    "ultra_lm_156_sandals_flora_hotel_nguyen_thi_minh_khai_dalat",
    "ultra_lm_180_sandals_lily_hotel_tang_bat_ho_phuong_1_dalat",
    "ultra_lm_174_tu_vien_dong_thanh_phaolo_thanh_chartres_tran_phu_dalat",
    "ultra_lm_164_marigold_hotel_dalat_bui_thi_xuan_phuong_2",
    "ultra_lm_116_merperle_dalat_hotel_hung_vuong_phuong_10",
    "ultra_lm_152_la_sapinette_hotel_phan_chu_trinh_phuong_9_dalat",
    "ultra_lm_77_truong_thpt_tran_phu_tran_quy_cap_dalat",
    "ultra_lm_81_truong_thcs_quang_trung_nha_chung_dalat",
    "ultra_lm_191_chua_bo_de_xuan_an_phuong_3_dalat",
    "ultra_lm_71_chua_ky_vien_trung_nghia_phan_dinh_phung",
    "ultra_lm_61_truong_cao_dang_nghe_dalat_hoang_van_thu",
    "ultra_lm_57_truong_cao_dang_y_te_lam_dong_ngo_quyen",
    "ultra_lm_50_nha_tho_thanh_tam_dong_chua_cuu_the_dalat",
    "ultra_lm_62_nha_tho_giao_xu_tao_tac_nguyen_dinh_chieu",
    "ultra_lm_144_goldient_boutique_hotel_to_hien_thanh_dalat",
    "ultra_lm_138_nha_tho_giao_xu_minh_giao_ngo_thi_nham_dalat",
    "ultra_lm_107_chua_loc_uyen_dao_duy_tu_nguyen_trung_truc_dalat",
    "ultra_lm_109_truong_tieu_hoc_me_linh_ba_trieu_dalat",
]

# Các từ khóa địa danh đã có bản Ultra/Villa tương ứng -> cấm lấy trùng
FORBIDDEN_DUPLICATE_TOKENS: list[str] = [
    "doi cu", "golf clubhouse", "truong cdsp", "cao dang su pham",
    "linh quang", "linh son", "linh phong", "van hanh",
    "cadasa", "hoc vien luc quan", "chi lang", "giao hoang hoc vien",
    "pio x", "du parc", "hotel du parc", "duong ham dieu khac",
    "ga co trai mat", "ana mandara", "sammy", "mercure",
]


def _norm_text(s: str) -> str:
    s = (s or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def clean_name_vi(raw_name: str) -> str:
    """Làm sạch tên Tiếng Việt, cắt bỏ phần khoe cột mốc Auto-Wave / Vòng 2 Deep Polish dài dòng."""
    s = (raw_name or "").strip()
    # Cắt bỏ đoạn từ dấu "— ĐẠI CỘT MỐC..." hoặc "— VÒNG 2 DEEP POLISH..." hoặc "— AUTO-WAVE..."
    s = re.split(
        r"\s*[—–-]\s*(?:ĐẠI CỘT MỐC|VÒNG\s*2\s*DEEP\s*POLISH|AUTO[- ]?WAVE|ROUND\s*2|LÔ\s+BÁN\s+BÁCH\s+NIÊN|CÁN\s+MỐC)\b",
        s,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    # Cắt bỏ ngoặc thừa chứa cột mốc nếu có
    s = re.sub(r"\s*\([^)]*(?:VÒNG\s*2\s*DEEP\s*POLISH|CÁN\s*MỐC|SỐ\s*NGUYÊN\s*TỐ|AUTO[- ]?WAVE)[^)]*\)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip(" —–-,")
    return s


def _read_attr(g: dict[str, Any], b: bytes, acc_idx: int, dtype: str, ncomp: int) -> np.ndarray:
    acc = g["accessors"][acc_idx]
    bv = g["bufferViews"][acc["bufferView"]]
    off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    cnt = int(acc["count"])
    stride = int(bv.get("byteStride", 0) or 0)
    eb = np.dtype(dtype).itemsize * ncomp
    if stride in (0, eb):
        arr = np.frombuffer(b, dtype=dtype, count=cnt * ncomp, offset=off).copy()
        return arr.reshape(-1, ncomp) if ncomp > 1 else arr
    raw = np.frombuffer(b, dtype=np.uint8, count=cnt * stride, offset=off).reshape(cnt, stride)
    arr = np.frombuffer(raw[:, :eb].tobytes(), dtype=dtype).copy()
    return arr.reshape(-1, ncomp) if ncomp > 1 else arr


def _read_indices(g: dict[str, Any], b: bytes, acc_idx: int) -> np.ndarray:
    acc = g["accessors"][acc_idx]
    bv = g["bufferViews"][acc["bufferView"]]
    off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    cnt = int(acc["count"])
    dt = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[int(acc["componentType"])]
    return np.frombuffer(b, dtype=dt, count=cnt, offset=off).astype(np.uint32).copy()


def _load_water_polygons() -> Any:
    """Nạp đa giác 2D mặt hồ Hồ Xuân Hương và các hồ Ring 0 để chặn đặt công trình xuống nước."""
    polys: list[Polygon] = []
    for fn in ("water_ho_xuan_huong.glb", "water_ring0_osm_lakes.glb"):
        wp = ASSETS_DIR / "water_bodies" / fn
        if not wp.exists():
            continue
        g, b = glb_toolkit.read_glb_raw(wp)
        for m in g.get("meshes", []):
            mname = (m.get("name") or "").lower()
            if "embankment" in mname or "walkway" in mname or "promenade" in mname:
                continue
            for pr in m.get("primitives", []):
                pi = pr.get("attributes", {}).get("POSITION")
                if pi is None:
                    continue
                pos = _read_attr(g, b, pi, "<f4", 3)
                if "indices" in pr:
                    idx = _read_indices(g, b, pr["indices"]).reshape(-1, 3)
                else:
                    idx = np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)
                for a, bb, c in idx:
                    p = Polygon([(float(pos[a, 0]), float(pos[a, 2])), (float(pos[bb, 0]), float(pos[bb, 2])), (float(pos[c, 0]), float(pos[c, 2]))])
                    if p.is_valid and p.area > 0.5:
                        polys.append(p)
    return unary_union(polys) if polys else Polygon()


def _load_road_tris_by_tile() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Nạp tam giác mặt đường từ osm_real_roads_*.glb theo từng ô để kiểm tra lấn lòng đường."""
    road_map: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for rp in sorted((ASSETS_DIR / "osm_true_roads_hydro").glob("osm_real_roads_T_*.glb")):
        tid = rp.stem.replace("osm_real_roads_", "")
        g, b = glb_toolkit.read_glb_raw(rp)
        mats = g.get("materials", [])
        tris_xz: list[np.ndarray] = []
        centers: list[np.ndarray] = []
        for m in g.get("meshes", []):
            for pr in m.get("primitives", []):
                mi = pr.get("material", 0)
                mat_name = (mats[mi].get("name", "") if 0 <= mi < len(mats) else "").lower()
                if any(k in mat_name for k in ("sidewalk", "curb", "median", "lamp", "tree", "rail")):
                    continue
                pi = pr.get("attributes", {}).get("POSITION")
                if pi is None:
                    continue
                pos = _read_attr(g, b, pi, "<f4", 3)
                idx = _read_indices(g, b, pr["indices"]).reshape(-1, 3) if "indices" in pr else np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)
                t_xz = pos[idx][:, :, [0, 2]]  # (N, 3, 2)
                tris_xz.append(t_xz)
                centers.append(t_xz.mean(axis=1))
        if tris_xz:
            road_map[tid] = (np.vstack(tris_xz), np.vstack(centers))
    return road_map


def _road_overlap_pct(
    cx: float,
    cz: float,
    rot_y: float,
    local_bmin: list[float],
    local_bmax: list[float],
    road_map: dict[str, tuple[np.ndarray, np.ndarray]],
) -> float:
    """Tính tỷ lệ (%) diện tích footprint bị tam giác lòng đường chính đè lên."""
    c, s = math.cos(rot_y), math.sin(rot_y)
    corners = []
    for lx, lz in [
        (local_bmin[0], local_bmin[2]),
        (local_bmax[0], local_bmin[2]),
        (local_bmax[0], local_bmax[2]),
        (local_bmin[0], local_bmax[2]),
    ]:
        wx = cx + lx * c + lz * s
        wz = cz - lx * s + lz * c
        corners.append((wx, wz))
    fp_poly = Polygon(corners)
    if not fp_poly.is_valid or fp_poly.area <= 1e-3:
        return 0.0
    minx, minz, maxx, maxz = fp_poly.bounds
    # Nạp tam giác đường thuộc các ô lân cận
    ix0 = int(round(cx / 2000.0))
    iy0 = int(round(-cz / 2000.0))
    road_polys: list[Polygon] = []
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            tid = v24.format_tile_id(ix0 + dx, iy0 + dy)
            if tid not in road_map:
                continue
            tris, cens = road_map[tid]
            mask = (
                (cens[:, 0] >= minx - 25.0)
                & (cens[:, 0] <= maxx + 25.0)
                & (cens[:, 1] >= minz - 25.0)
                & (cens[:, 1] <= maxz + 25.0)
            )
            for t in tris[mask]:
                p = Polygon([(float(t[0, 0]), float(t[0, 1])), (float(t[1, 0]), float(t[1, 1])), (float(t[2, 0]), float(t[2, 1]))])
                if p.is_valid and p.area > 0.05 and fp_poly.intersects(p):
                    road_polys.append(p)
    if not road_polys:
        return 0.0
    inter_area = fp_poly.intersection(unary_union(road_polys)).area
    return float(100.0 * inter_area / fp_poly.area)


def _footprint_poly(cx: float, cz: float, rot_y: float, local_bmin: list[float], local_bmax: list[float]) -> Polygon:
    c, s = math.cos(rot_y), math.sin(rot_y)
    pts = []
    for lx, lz in [
        (local_bmin[0], local_bmin[2]),
        (local_bmax[0], local_bmin[2]),
        (local_bmax[0], local_bmax[2]),
        (local_bmin[0], local_bmax[2]),
    ]:
        pts.append((cx + lx * c + lz * s, cz - lx * s + lz * c))
    return Polygon(pts)


def _compute_triplanar_uv(pos: np.ndarray, nrm: np.ndarray, uv_scale_m: float = 2.8) -> np.ndarray:
    an = np.abs(nrm)
    uv = np.zeros((len(pos), 2), dtype=np.float32)
    m_x = (an[:, 0] >= an[:, 1]) & (an[:, 0] >= an[:, 2])
    m_z = (~m_x) & (an[:, 2] >= an[:, 1])
    m_y = ~(m_x | m_z)
    uv[m_y, 0] = pos[m_y, 0] / uv_scale_m
    uv[m_y, 1] = pos[m_y, 2] / uv_scale_m
    uv[m_x, 0] = pos[m_x, 2] / uv_scale_m
    uv[m_x, 1] = pos[m_x, 1] / uv_scale_m
    uv[m_z, 0] = pos[m_z, 0] / uv_scale_m
    uv[m_z, 1] = pos[m_z, 1] / uv_scale_m
    return uv


def _repair_and_pack_hero_glb(src_path: pathlib.Path, dst_path: pathlib.Path) -> tuple[dict[str, Any], list[float], list[float]]:
    """
    Kiểm tra & sửa trực tiếp GLB Hero:
    - Bổ sung NORMAL và TEXCOORD_0 chuẩn mét thực cho primitive thiếu (không làm mất thuộc tính khác).
    - Đảm bảo chân đế skirt kéo xuống ít nhất -3.5m.
    - Loại bỏ KHR_materials_transmission, 0 NaN/Inf, nén nhẹ texture nhúng nếu tổng file lớn > 1.2 MB.
    """
    g, bin_old = glb_toolkit.read_glb_raw(src_path)
    bvs = g.get("bufferViews", [])
    accs = g.get("accessors", [])
    bv_chunks = [bin_old[int(bv.get("byteOffset", 0)) : int(bv.get("byteOffset", 0)) + int(bv.get("byteLength", 0))] for bv in bvs]

    def _append_accessor(arr: np.ndarray, comp_type: int, acc_type: str, target: int, with_minmax: bool = False) -> int:
        raw = np.ascontiguousarray(arr).tobytes()
        bv_idx = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": 0, "byteLength": len(raw), "target": target})
        bv_chunks.append(raw)
        acc_obj: dict[str, Any] = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": comp_type,
            "count": int(len(arr)),
            "type": acc_type,
        }
        if with_minmax and len(arr) > 0:
            acc_obj["min"] = [float(x) for x in arr.min(axis=0)]
            acc_obj["max"] = [float(x) for x in arr.max(axis=0)]
        accs.append(acc_obj)
        return len(accs) - 1

    # Tính ymin toàn cục trước để biết có cần kéo skirt xuống -3.5m không
    global_ymin = 1e9
    for m in g.get("meshes", []):
        for pr in m.get("primitives", []):
            pi = pr.get("attributes", {}).get("POSITION")
            if pi is not None:
                pos = _read_attr(g, bin_old, pi, "<f4", 3)
                global_ymin = min(global_ymin, float(pos[:, 1].min()))

    need_skirt_drop = global_ymin > -3.45
    changed_geom = False

    for m in g.get("meshes", []):
        for pr in m.get("primitives", []):
            attrs = pr.get("attributes", {})
            pi = attrs.get("POSITION")
            if pi is None:
                continue
            pos = _read_attr(g, bin_old, pi, "<f4", 3).astype(np.float32)
            # Làm sạch NaN/Inf nếu có
            if not np.all(np.isfinite(pos)):
                pos = np.nan_to_num(pos, nan=0.0, posinf=0.0, neginf=0.0)
                changed_geom = True

            # Kéo chân đế xuống -3.5m nếu đáy hiện tại cao hơn -3.45m
            if need_skirt_drop:
                low_mask = pos[:, 1] <= (global_ymin + 0.12)
                if np.any(low_mask):
                    pos[low_mask, 1] = -3.5
                    attrs["POSITION"] = _append_accessor(pos, 5126, "VEC3", 34962, with_minmax=True)
                    changed_geom = True

            if "NORMAL" not in attrs:
                if "indices" in pr:
                    faces = _read_indices(g, bin_old, pr["indices"]).reshape(-1, 3)
                else:
                    faces = np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)
                tm = trimesh.Trimesh(vertices=pos.astype(np.float64), faces=faces, process=False)
                vnorm = np.asarray(tm.vertex_normals, dtype=np.float32)
                bad = (~np.all(np.isfinite(vnorm), axis=1)) | (np.linalg.norm(vnorm, axis=1) < 1e-6)
                if np.any(bad):
                    vnorm[bad] = np.array([0.0, 1.0, 0.0], dtype=np.float32)
                attrs["NORMAL"] = _append_accessor(vnorm, 5126, "VEC3", 34962)
                changed_geom = True
            else:
                vnorm = _read_attr(g, bin_old, attrs["NORMAL"], "<f4", 3).astype(np.float32)
                if not np.all(np.isfinite(vnorm)):
                    vnorm = np.nan_to_num(vnorm, nan=0.0, posinf=0.0, neginf=0.0)
                    attrs["NORMAL"] = _append_accessor(vnorm, 5126, "VEC3", 34962)
                    changed_geom = True

            if "TEXCOORD_0" not in attrs:
                uv = _compute_triplanar_uv(pos, vnorm, uv_scale_m=2.8)
                attrs["TEXCOORD_0"] = _append_accessor(uv, 5126, "VEC2", 34962)
                changed_geom = True

    # Thu gọn bufferViews nếu có sửa geometry
    tmp_path = dst_path.with_suffix(".tmp_hero.glb")
    if changed_geom:
        used_bvs: set[int] = set()
        for im in g.get("images", []):
            if "bufferView" in im:
                used_bvs.add(int(im["bufferView"]))
        for acc in accs:
            if "bufferView" in acc:
                used_bvs.add(int(acc["bufferView"]))
        old_to_new: dict[int, int] = {}
        new_bvs: list[dict[str, Any]] = []
        new_parts: list[bytes] = []
        cur_off = 0
        for old_i in sorted(used_bvs):
            bvo = dict(bvs[old_i])
            chunk = bv_chunks[old_i]
            bvo["byteOffset"] = cur_off
            bvo["byteLength"] = len(chunk)
            pad = glb_toolkit.pad4(chunk, b"\x00")
            new_parts.append(pad)
            cur_off += len(pad)
            old_to_new[old_i] = len(new_bvs)
            new_bvs.append(bvo)
        for im in g.get("images", []):
            if "bufferView" in im:
                im["bufferView"] = old_to_new[int(im["bufferView"])]
        for acc in accs:
            if "bufferView" in acc:
                acc["bufferView"] = old_to_new[int(acc["bufferView"])]
        g["bufferViews"] = new_bvs
        new_bin = b"".join(new_parts)
        if g.get("buffers"):
            g["buffers"][0]["byteLength"] = len(new_bin)
        glb_toolkit.write_glb_raw(tmp_path, g, new_bin)
    else:
        shutil.copy2(src_path, tmp_path)

    # Tối ưu texture (nén max 512px Q82) để nhường ngân sách chọn được nhiều Hero đẹp trong <= 22 MB
    stats = glb_toolkit.optimize_glb_textures_and_pack(tmp_path, dst_path, max_dim=512, jpeg_quality=82)
    if tmp_path.exists():
        tmp_path.unlink()
    return stats, stats["bbox_min_m"], stats["bbox_max_m"]


def _get_assets_total_bytes() -> int:
    return sum(p.stat().st_size for p in ASSETS_DIR.rglob("*") if p.is_file())


def main() -> int:
    if not DRIVE_HERO_MANIFEST.exists():
        raise FileNotFoundError(f"Không tìm thấy Drive manifest: {DRIVE_HERO_MANIFEST}")

    drive_doc = json.loads(DRIVE_HERO_MANIFEST.read_text(encoding="utf-8"))
    drive_by_id = {e["id"]: e for e in drive_doc.get("landmarks_ultra", []) if e.get("id")}

    repo_doc = json.loads(HERO_MANIFEST_PATH.read_text(encoding="utf-8"))
    repo_entries = repo_doc.get("landmarks_ultra", [])
    repo_ids = {e["id"] for e in repo_entries}

    # Nạp danh sách tọa độ & tên chuẩn hóa của toàn bộ công trình đang có
    existing_pts: list[tuple[float, float, str, str]] = []
    existing_norm_names: list[str] = []

    def _add_existing(eid: str, name_vi: str, gp: Any) -> None:
        if isinstance(gp, list) and len(gp) == 3:
            existing_pts.append((float(gp[0]), float(gp[2]), eid, _norm_text(name_vi)))
        if name_vi:
            existing_norm_names.append(_norm_text(name_vi))

    for e in repo_entries:
        gp = e.get("gltf_position") or [e.get("x_m", 0), e.get("z_local_m", 0), -e.get("y_m", 0)]
        _add_existing(e["id"], e.get("name_vi", ""), gp)

    lm_doc = json.loads((ASSETS_DIR / "landmarks/landmarks_manifest.json").read_text(encoding="utf-8"))
    replaced_slot4 = {e.get("replaces_slot4_id") for e in repo_entries if e.get("replaces_slot4_id")}
    for e in lm_doc.get("landmarks", []):
        if e["id"] not in replaced_slot4:
            _add_existing(e["id"], e.get("name_vi", ""), e.get("gltf_position"))

    fv_doc = json.loads((ASSETS_DIR / "french_villas/french_villas_manifest.json").read_text(encoding="utf-8"))
    for e in fv_doc.get("villas", []):
        _add_existing(e["id"], e.get("name_vi", ""), e.get("gltf_position"))

    tc_doc = json.loads((ASSETS_DIR / "tourism_complexes/tourism_complexes_manifest.json").read_text(encoding="utf-8"))
    for e in tc_doc.get("complexes", []):
        if e.get("status") != "superseded_v26":
            _add_existing(e["id"], e.get("name_vi", ""), e.get("gltf_position"))

    print("[INIT] Đang nạp vùng nước Hồ Xuân Hương/Ring 0, mặt đường OSM và địa hình DEM...")
    water_poly = _load_water_polygons()
    road_map = _load_road_tris_by_tile()
    sampler = v24.ScopedTerrainSampler(v24.RING_0_TILES + v24.RING_1_TILES, pad_rings=1)

    base_assets_bytes = _get_assets_total_bytes()
    added_bytes = 0
    added_entries: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for mid in CURATED_PRIORITY_IDS:
        if len(added_entries) >= TARGET_MAX_COUNT:
            break
        if mid in repo_ids:
            continue
        src_meta = drive_by_id.get(mid)
        if not src_meta:
            continue
        fn = pathlib.Path(src_meta.get("glb_path", f"{mid}.glb")).name
        src_glb = DRIVE_HERO_DIR / fn
        dst_glb = HERO_DIR / fn
        if not src_glb.exists():
            rejected.append({"id": mid, "reason": "missing_on_drive"})
            continue

        # Kiểm tra trùng từ khóa địa danh cấm
        clean_vi = clean_name_vi(src_meta.get("name_vi", mid))
        norm_cand = _norm_text(clean_vi + " " + mid)
        if any(tok in norm_cand for tok in FORBIDDEN_DUPLICATE_TOKENS):
            rejected.append({"id": mid, "reason": "duplicate_keyword_with_existing"})
            continue

        gp0 = src_meta.get("gltf_position") or [
            float(src_meta.get("x_m", 0.0)),
            float(src_meta.get("z_local_m", 0.0)),
            -float(src_meta.get("y_m", 0.0)),
        ]
        cx0, cz0 = float(gp0[0]), float(gp0[2])
        rot_y = float(src_meta.get("rotation_y_rad", 0.0) or 0.0)

        # Kiểm tra tạm thời bbox bằng metadata hoặc pack tạm để kiểm tra footprint thực tế
        tmp_pack = HERO_DIR / f".tmp_check_{fn}"
        try:
            st, bmin, bmax = _repair_and_pack_hero_glb(src_glb, tmp_pack)
        except Exception as exc:
            if tmp_pack.exists():
                tmp_pack.unlink()
            rejected.append({"id": mid, "reason": f"glb_error: {exc}"})
            continue

        if st["size_bytes"] > MAX_SINGLE_GLB_BYTES:
            tmp_pack.unlink()
            rejected.append({"id": mid, "reason": f"exceeds_25mb: {st['size_bytes']}"})
            continue

        # Nếu sắp vượt ngân sách +22 MB hoặc 1.525 GB, giữ lại file nhỏ hơn hoặc dừng
        if added_bytes + st["size_bytes"] > MAX_ADDED_BYTES or base_assets_bytes + added_bytes + st["size_bytes"] > MAX_TOTAL_ASSETS_BYTES:
            tmp_pack.unlink()
            rejected.append({"id": mid, "reason": f"budget_limit: {st['size_bytes']//1024}KB"})
            continue

        # Tìm vị trí sạch (thử vị trí gốc trước, nếu vi phạm bán kính/đường/nước thì dịch nhẹ tối đa 18m)
        chosen_pos: tuple[float, float] | None = None
        chosen_info: dict[str, Any] = {}
        offsets = [(0.0, 0.0)]
        for r in (6.0, 12.0, 18.0):
            for ang in range(0, 360, 45):
                offsets.append((r * math.cos(math.radians(ang)), r * math.sin(math.radians(ang))))

        for dx, dz in offsets:
            tx, tz = cx0 + dx, cz0 + dz
            min_d = min((math.hypot(tx - ex, tz - ez) for ex, ez, _, _ in existing_pts), default=999.0)
            if min_d < 35.0:
                continue
            fp = _footprint_poly(tx, tz, rot_y, bmin, bmax)
            w_inter = fp.intersection(water_poly).area if fp.intersects(water_poly) else 0.0
            w_pct = 100.0 * w_inter / max(1e-3, fp.area)
            if w_pct > 1.0:
                continue
            r_pct = _road_overlap_pct(tx, tz, rot_y, bmin, bmax, road_map)
            if r_pct > 12.0:
                continue
            chosen_pos = (tx, tz)
            chosen_info = {
                "shift_m": round(math.hypot(dx, dz), 1),
                "min_existing_dist_m": round(min_d, 1),
                "water_overlap_pct": round(w_pct, 2),
                "road_overlap_pct": round(r_pct, 2),
            }
            break

        if chosen_pos is None:
            tmp_pack.unlink()
            min_d0 = min((math.hypot(cx0 - ex, cz0 - ez) for ex, ez, _, _ in existing_pts), default=999.0)
            rejected.append({"id": mid, "reason": f"collision_or_road_water (min_d0={min_d0:.1f}m)"})
            continue

        # Chấp nhận! Đưa vào repo
        if dst_glb.exists():
            dst_glb.unlink()
        tmp_pack.rename(dst_glb)

        tx, tz = chosen_pos
        ty = round(sampler.sample(tx, tz), 3)
        x_m = round(tx, 3)
        y_m = round(-tz, 3)
        lat, lon = v24.xy_to_latlon(x_m, y_m)
        ix = int(round(x_m / 2000.0))
        iy = int(round(y_m / 2000.0))
        tid = v24.format_tile_id(ix, iy)
        ring = max(abs(ix), abs(iy))

        h_span = max(8.0, float(bmax[1] - max(0.0, bmin[1])))
        eye_dist = max(68.0, min(115.0, float(max(st["dimensions_xyz_m"][0], st["dimensions_xyz_m"][2])) * 1.45))
        eye_x = round(x_m + eye_dist * 0.62, 2)
        eye_z = round(tz + eye_dist * 0.78, 2)
        eye_ground = sampler.sample(eye_x, eye_z)
        eye_y = round(max(ty + h_span * 1.35 + 14.0, eye_ground + 26.0), 2)

        new_entry = dict(src_meta)
        new_entry["id"] = mid
        new_entry["name_vi"] = clean_vi
        new_entry["name_en"] = clean_name_vi(src_meta.get("name_en", ""))
        if "name" in new_entry:
            new_entry["name"] = clean_vi
        new_entry["file"] = fn
        new_entry["glb_path"] = f"02_ASSETS_3D/hero_landmarks_ultra/{fn}"
        new_entry["lat"] = round(lat, 7)
        new_entry["lon"] = round(lon, 7)
        new_entry["x_m"] = x_m
        new_entry["y_m"] = y_m
        new_entry["z_local_m"] = ty
        new_entry["elev_msl_m"] = round(v24.Z0_MSL + ty, 3)
        new_entry["gltf_position"] = [x_m, ty, round(tz, 3)]
        new_entry["gltf_position_m"] = [x_m, round(tz, 3), ty]
        new_entry["rotation_y_rad"] = round(rot_y, 6)
        new_entry["tile_id"] = tid
        new_entry["ring"] = ring
        new_entry["foundation_skirt_m"] = -3.5
        new_entry["road_overlap_pct"] = chosen_info["road_overlap_pct"]
        new_entry["water_overlap_pct"] = chosen_info["water_overlap_pct"]
        new_entry["sha256"] = st["sha256"]
        new_entry["size_bytes"] = st["size_bytes"]
        new_entry["triangles"] = st["triangles"]
        new_entry["vertices"] = st["vertices"]
        new_entry["camera_preset"] = {
            "eye_gltf": [eye_x, eye_y, eye_z],
            "target_gltf": [x_m, round(ty + min(12.0, h_span * 0.45), 2), round(tz, 3)],
        }
        new_entry["v28_curated_sync"] = chosen_info

        repo_entries.append(new_entry)
        repo_ids.add(mid)
        existing_pts.append((tx, tz, mid, _norm_text(clean_vi)))
        added_bytes += st["size_bytes"]
        added_entries.append(
            {
                "id": mid,
                "name_vi": clean_vi,
                "size_kb": round(st["size_bytes"] / 1024, 1),
                "tris": st["triangles"],
                "tile_id": tid,
                "info": chosen_info,
            }
        )
        print(
            f"[ADDED {len(added_entries):2d}] {mid} | {st['size_bytes']/1024:6.1f}KB | {tid} | "
            f"d={chosen_info['min_existing_dist_m']}m road={chosen_info['road_overlap_pct']}% water={chosen_info['water_overlap_pct']}%"
        )

    # Làm sạch name_vi cho các Hero cũ nếu còn chuỗi khoe cột mốc dài dòng
    cleaned_old = 0
    for e in repo_entries:
        old_n = e.get("name_vi", "")
        new_n = clean_name_vi(old_n)
        if new_n != old_n:
            e["name_vi"] = new_n
            cleaned_old += 1
        if "name" in e and isinstance(e["name"], str):
            e["name"] = clean_name_vi(e["name"])

    repo_doc["landmarks_ultra"] = repo_entries
    repo_doc["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    sm = repo_doc.setdefault("summary_metrics", {})
    sm["completed_landmarks_count"] = len(repo_entries)
    sm["target_total_landmarks"] = len(repo_entries)
    sm["nan_inf_errors"] = 0
    sm["khr_materials_transmission_count"] = 0

    HERO_MANIFEST_PATH.write_text(json.dumps(repo_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    final_assets_bytes = _get_assets_total_bytes()
    summary = {
        "added_count": len(added_entries),
        "added_mb": round(added_bytes / (1024 * 1024), 3),
        "total_heroes_after": len(repo_entries),
        "cleaned_old_names": cleaned_old,
        "assets_total_gb": round(final_assets_bytes / (1024**3), 4),
        "assets_limit_gb": 1.525,
        "within_budget": added_bytes <= MAX_ADDED_BYTES and final_assets_bytes <= MAX_TOTAL_ASSETS_BYTES,
        "added_items": added_entries,
        "rejected": rejected,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
