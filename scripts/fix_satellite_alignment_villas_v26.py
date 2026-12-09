#!/usr/bin/env python3
"""
fix_satellite_alignment_villas_v26.py
Căn chỉnh 101 Biệt thự Pháp theo đa giác OSM, mặt đường nhựa thực tế (`osm_real_roads_*.glb`),
mặt nước (`water_bodies/*.glb`), vòng cấm 52 Hero + Đồi Robin và bám cao độ DEM.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
from datetime import datetime, timezone
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from shapely.geometry import Polygon

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from audit_landmarks_local_plan import (
    fetch_google_local,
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
ASSETS = REPO_ROOT / "assets"
VILLA_MANIFEST = ASSETS / "french_villas" / "french_villas_manifest.json"
HERO_MANIFEST = ASSETS / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
TC_MANIFEST = ASSETS / "tourism_complexes" / "tourism_complexes_manifest.json"
OSM_BLDG_CACHE = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\INPUT\dalat_real_cache\osm_buildings_v2.json")
OUT_QA_DIR = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\qa_v26_sat_audit")

# Vùng phủ toàn bộ 101 biệt thự (1 px = 1.0 m)
MIN_X, MAX_X = -2700.0, 2500.0
MIN_Y, MAX_Y = -1600.0, 3600.0
W_PX = int(MAX_X - MIN_X)  # 5200
H_PX = int(MAX_Y - MIN_Y)  # 5200


def world_to_grid(x: float, y_north: float) -> tuple[float, float]:
    return x - MIN_X, MAX_Y - y_north


def rasterize_tris_to_mask(mask_img: Image.Image, tris_xz: np.ndarray) -> None:
    if len(tris_xz) == 0:
        return
    draw = ImageDraw.Draw(mask_img)
    pts = tris_xz.reshape(-1, 2)
    # Bỏ qua nhanh nếu nằm hoàn toàn ngoài khung raster
    if pts[:, 0].max() < MIN_X or pts[:, 0].min() > MAX_X or pts[:, 1].max() < MIN_Y or pts[:, 1].min() > MAX_Y:
        return
    for t in tris_xz:
        # Lọc tam giác giao với khung raster
        tx = t[:, 0]
        ty = t[:, 1]
        if tx.max() < MIN_X or tx.min() > MAX_X or ty.max() < MIN_Y or ty.min() > MAX_Y:
            continue
        p = [world_to_grid(float(tx[k]), float(ty[k])) for k in range(3)]
        draw.polygon(p, fill=255)


def build_global_raster_masks() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Dựng mặt nạ Đường (1px=1m), Nước và Hero+tc_02 từ GLB 3D thực tế."""
    road_img = Image.new("L", (W_PX, H_PX), 0)
    water_img = Image.new("L", (W_PX, H_PX), 0)
    hero_img = Image.new("L", (W_PX, H_PX), 0)

    for rp in sorted((ASSETS / "osm_true_roads_hydro").glob("osm_real_roads_*.glb")):
        tris = read_glb_tris_xz(rp)
        rasterize_tris_to_mask(road_img, tris)

    for wp in sorted((ASSETS / "water_bodies").glob("*.glb")):
        tris = read_glb_tris_xz(wp)
        rasterize_tris_to_mask(water_img, tris)

    # Nạp 52 Hero đã căn chỉnh & tc_02
    hero_data = json.loads(HERO_MANIFEST.read_text(encoding="utf-8"))
    for h in hero_data["landmarks_ultra"]:
        gp = h["gltf_position"]
        if abs(gp[0]) > 4000 or abs(-gp[2]) > 4000:
            continue
        p = ASSETS / "hero_landmarks_ultra" / pathlib.Path(h["glb_path"]).name
        if p.exists():
            tris = read_glb_tris_xz(p, offset_xyz=tuple(gp), rot_y_rad=float(h.get("rotation_y_rad", 0.0)))
            rasterize_tris_to_mask(hero_img, tris)

    tc_data = json.loads(TC_MANIFEST.read_text(encoding="utf-8"))
    for c in tc_data["complexes"]:
        if c["id"] == "tc_02_cap_treo_doi_robin_truc_lam":
            gp = c["gltf_position"]
            p = ASSETS / "tourism_complexes" / pathlib.Path(c["glb_path"]).name
            if p.exists():
                tris = read_glb_tris_xz(p, offset_xyz=tuple(gp), rot_y_rad=float(c.get("rotation_y_rad", 0.0)))
                rasterize_tris_to_mask(hero_img, tris)

    return np.asarray(road_img) > 0, np.asarray(water_img) > 0, np.asarray(hero_img) > 0


def principal_angle_deg(poly: Polygon) -> float:
    """Trả về góc phương hướng trục dài (độ) của polygon OSM trong (x_east, y_north)."""
    coords = np.asarray(poly.exterior.coords)[:-1]
    if len(coords) < 3:
        return 0.0
    c = coords - coords.mean(axis=0)
    cov = np.cov(c.T)
    vals, vecs = np.linalg.eigh(cov)
    major = vecs[:, int(np.argmax(vals))]
    return math.degrees(math.atan2(major[1], major[0]))


def rotate_tris_local_xz(local_tris: np.ndarray, rot_y_rad: float) -> tuple[np.ndarray, float, float]:
    """Xoay local_tris theo rot_y_rad Three.js, trả về (tris_xy, piv_x, piv_yn)."""
    c, s = math.cos(rot_y_rad), math.sin(rot_y_rad)
    gx = local_tris[:, :, 0]
    gz = -local_tris[:, :, 1]
    rx = c * gx + s * gz
    rz = -s * gx + c * gz
    ryn = -rz
    tris_xy = np.stack([rx, ryn], axis=-1)
    pts = tris_xy.reshape(-1, 2)
    piv_x = 0.5 * (float(pts[:, 0].min()) + float(pts[:, 0].max()))
    piv_yn = 0.5 * (float(pts[:, 1].min()) + float(pts[:, 1].max()))
    return tris_xy, piv_x, piv_yn


def bake_footprint_stencil(tris_xy: np.ndarray, piv_x: float, piv_yn: float) -> tuple[np.ndarray, int, int]:
    """Tạo mask 2D cục bộ 1 lần duy nhất tương đối quanh tâm mesh (0, 0) -> (stencil_bool, off_x, off_y_top)."""
    wx = tris_xy[:, :, 0] - piv_x
    wyn = tris_xy[:, :, 1] - piv_yn
    lx0 = int(math.floor(float(wx.min()))) - 1
    lx1 = int(math.ceil(float(wx.max()))) + 2
    ly0 = int(math.floor(float(-wyn.max()))) - 1
    ly1 = int(math.ceil(float(-wyn.min()))) + 2
    mw = max(1, lx1 - lx0)
    mh = max(1, ly1 - ly0)
    img = Image.new("L", (mw, mh), 0)
    draw = ImageDraw.Draw(img)
    step = max(1, len(tris_xy) // 1600)
    for t in tris_xy[::step]:
        p = [(float(t[k, 0]) - piv_x - lx0, -float(t[k, 1]) + piv_yn - ly0) for k in range(3)]
        draw.polygon(p, fill=255)
    # Nếu lưới quá dày mà có ít tam giác lớn thì vẽ đủ tam giác đáy có diện tích >= 0.05m2
    if step > 1:
        v0 = tris_xy[:, 0]
        v1 = tris_xy[:, 1]
        v2 = tris_xy[:, 2]
        areas = 0.5 * np.abs((v1[:, 0] - v0[:, 0]) * (v2[:, 1] - v0[:, 1]) - (v2[:, 0] - v0[:, 0]) * (v1[:, 1] - v0[:, 1]))
        big_idx = np.where(areas > 0.25)[0]
        for idx_t in big_idx[:1800]:
            t = tris_xy[idx_t]
            p = [(float(t[k, 0]) - piv_x - lx0, -float(t[k, 1]) + piv_yn - ly0) for k in range(3)]
            draw.polygon(p, fill=255)
    return np.asarray(img) > 0, lx0, ly0


def eval_stencil(
    stencil: np.ndarray,
    lx0: int,
    ly0: int,
    cx: float,
    cyn: float,
    road_mask: np.ndarray,
    water_mask: np.ndarray,
    hero_mask: np.ndarray,
    villa_mask: np.ndarray,
) -> tuple[float, float, float, float, int, int, int, int]:
    mh, mw = stencil.shape
    x0 = int(round(cx - MIN_X)) + lx0
    y0 = int(round(MAX_Y - cyn)) + ly0
    x1 = x0 + mw
    y1 = y0 + mh
    if x0 < 0 or y0 < 0 or x1 > W_PX or y1 > H_PX or mh == 0 or mw == 0:
        return 100.0, 100.0, 100.0, 100.0, 0, 0, 0, 0
    tot = int(stencil.sum())
    if tot == 0:
        return 100.0, 100.0, 100.0, 100.0, x0, x1, y0, y1
    r_pct = float((stencil & road_mask[y0:y1, x0:x1]).sum()) / tot * 100.0
    w_pct = float((stencil & water_mask[y0:y1, x0:x1]).sum()) / tot * 100.0
    h_pct = float((stencil & hero_mask[y0:y1, x0:x1]).sum()) / tot * 100.0
    v_pct = float((stencil & villa_mask[y0:y1, x0:x1]).sum()) / tot * 100.0
    return r_pct, w_pct, h_pct, v_pct, x0, x1, y0, y1


def main() -> None:
    OUT_QA_DIR.mkdir(parents=True, exist_ok=True)
    sampler = TerrainSurfaceSampler()
    road_mask, water_mask, hero_mask = build_global_raster_masks()
    villa_occupied = np.zeros((H_PX, W_PX), dtype=bool)

    raw_osm = json.loads(OSM_BLDG_CACHE.read_text(encoding="utf-8"))
    osm_items = raw_osm if isinstance(raw_osm, list) else raw_osm.get("buildings", raw_osm.get("elements", []))
    osm_polys: list[dict[str, Any]] = []
    for idx, b in enumerate(osm_items):
        pts = b.get("pts") or b.get("polygon") or []
        if len(pts) < 3:
            continue
        p = Polygon(pts)
        if not p.is_valid:
            p = p.buffer(0)
        if p.is_empty or p.area < 45.0:
            continue
        c = p.centroid
        if MIN_X <= c.x <= MAX_X and MIN_Y <= c.y <= MAX_Y:
            osm_polys.append({
                "idx": idx,
                "cx": float(c.x),
                "cy": float(c.y),
                "area": float(p.area),
                "poly": p,
                "angle_deg": principal_angle_deg(p),
                "used": False,
            })
    print(f"Villas region OSM buildings (area>=45m2): {len(osm_polys)}")

    v_data = json.loads(VILLA_MANIFEST.read_text(encoding="utf-8"))
    villas = v_data["villas"]

    report: list[dict[str, Any]] = []
    qa_sheet_list: list[dict[str, Any]] = []

    for v in villas:
        vid = v["id"]
        glb_name = pathlib.Path(v.get("glb_path") or v.get("glb_file")).name
        glb_path = ASSETS / "french_villas" / glb_name
        gp_old = v["gltf_position"]
        old_rot = float(v.get("rotation_y_rad", 0.0))

        local_tris = read_glb_tris_xz(glb_path, offset_xyz=(0.0, 0.0, 0.0), rot_y_rad=0.0)
        rot_cache: dict[float, tuple[np.ndarray, float, float, np.ndarray, int, int]] = {}

        def get_rot_bundle(rot_rad: float) -> tuple[np.ndarray, float, float, np.ndarray, int, int]:
            key = round(rot_rad, 4)
            if key not in rot_cache:
                tr, pxr, pyr = rotate_tris_local_xz(local_tris, key)
                st, lx0, ly0 = bake_footprint_stencil(tr, pxr, pyr)
                rot_cache[key] = (tr, pxr, pyr, st, lx0, ly0)
            return rot_cache[key]

        tris0, piv0_x, piv0_yn, st0, lx0_0, ly0_0 = get_rot_bundle(old_rot)
        old_cx = float(gp_old[0]) + piv0_x
        old_yn = (-float(gp_old[2])) + piv0_yn
        pts0 = tris0.reshape(-1, 2)
        v_area = max(30.0, float((pts0[:, 0].max() - pts0[:, 0].min()) * (pts0[:, 1].max() - pts0[:, 1].min())) * 0.75)

        cur_r, cur_w, cur_h, cur_v, x0, x1, y0, y1 = eval_stencil(
            st0, lx0_0, ly0_0, old_cx, old_yn, road_mask, water_mask, hero_mask, villa_occupied
        )
        cur_m = st0

        # Vùng biệt thự đặc biệt cần dời về đúng khuôn viên thực tế (OSM/Photon verified)
        explicit_hub = None
        if vid.startswith("fv_ll_"):
            # Khu nghỉ dưỡng đồi biệt thự cổ Ana Mandara Lê Lai
            explicit_hub = (-2380.0, 560.0, 175.0)
        elif vid.startswith(("fv_nd_04_", "fv_nd_05_")):
            # Quần thể Mercure Dalat Resort đường Nguyễn Du
            explicit_hub = (1550.0, 610.0, 110.0)
        elif vid.startswith("fv_cb_04_"):
            explicit_hub = (758.0, 425.0, 55.0)
        elif vid.startswith("fv_cb_05_"):
            explicit_hub = (808.0, 335.0, 55.0)
        elif vid.startswith("fv_hb_02_"):
            # Đặt vào dãy nhà thương mại/kiến trúc Pháp bên sườn dốc Lê Đại Hành thay vì giữa thảm cỏ công viên
            explicit_hub = (-848.0, -72.0, 32.0)

        # Kiểm tra xem có vi phạm hình học thực tế hoặc nằm trong nhóm phải dời khuôn viên
        needs_fix = (
            cur_r >= 2.0
            or cur_w > 0.0
            or cur_h > 0.0
            or cur_v >= 5.0
            or explicit_hub is not None
        )

        best_cx, best_yn, best_rot = old_cx, old_yn, old_rot
        best_r, best_w, best_h, best_v = cur_r, cur_w, cur_h, cur_v
        best_tris, best_px, best_py = tris0, piv0_x, piv0_yn
        best_sub_m, bx0, bx1, by0, by1 = cur_m, x0, x1, y0, y1
        matched_osm_idx = None

        if needs_fix:
            anchor_x = explicit_hub[0] if explicit_hub else old_cx
            anchor_y = explicit_hub[1] if explicit_hub else old_yn
            max_search_r = explicit_hub[2] if explicit_hub else 38.0

            hub_cands = []
            for ob in osm_polys:
                if ob["used"] or ob["area"] < 45.0:
                    continue
                d_ob = math.hypot(ob["cx"] - anchor_x, ob["cy"] - anchor_y)
                if d_ob <= max_search_r:
                    hub_cands.append((d_ob, ob))
            hub_cands.sort(key=lambda t: t[0])

            # Giai đoạn 1: Ưu tiên khớp vào đa giác OSM nhà thực sự gần đó còn trống & sạch (không đè Hero/đường/nước)
            best_score = 1e9
            found_osm = False
            pts_unrot = local_tris.reshape(-1, 2)
            m_ang0 = 0.0 if (pts_unrot[:, 0].max() - pts_unrot[:, 0].min()) >= (pts_unrot[:, 1].max() - pts_unrot[:, 1].min()) else 90.0

            for d_ob, ob in hub_cands:
                base_a = math.radians(ob["angle_deg"] - m_ang0)
                cand_rots = [old_rot]
                for k_rot in range(4):
                    ang = base_a + k_rot * (math.pi / 2.0)
                    diff = (ang - old_rot + math.pi) % (2.0 * math.pi) - math.pi
                    if abs(diff) <= math.pi * 0.6:
                        cand_rots.append(old_rot + diff)

                for c_rot in cand_rots:
                    tr, pxr, pyr, st, slx0, sly0 = get_rot_bundle(c_rot)
                    rp, wp, hp, vp, sx0, sx1, sy0, sy1 = eval_stencil(
                        st, slx0, sly0, ob["cx"], ob["cy"], road_mask, water_mask, hero_mask, villa_occupied
                    )
                    if wp > 0.0 or hp > 0.0 or vp > 5.0 or rp >= 2.0:
                        continue
                    area_ratio = abs(math.log(max(ob["area"], 10.0) / v_area))
                    sc = rp * 35.0 + vp * 10.0 + d_ob * 0.55 + area_ratio * 12.0
                    if sc < best_score:
                        best_score = sc
                        best_cx, best_yn, best_rot = ob["cx"], ob["cy"], c_rot
                        best_r, best_w, best_h, best_v = rp, wp, hp, vp
                        best_tris, best_px, best_py = tr, pxr, pyr
                        best_sub_m, bx0, bx1, by0, by1 = st, sx0, sx1, sy0, sy1
                        matched_osm_idx = ob["idx"]
                        found_osm = True

            # Giai đoạn 2: Tìm xoắn ốc quanh anchor để đặt vào lô đất sạch (road_pct ~ 0%, không Hero/Water)
            if not found_osm:
                best_spiral_score = 1e9
                ang_list = [old_rot + math.radians(deg) for deg in (0, 15, -15, 30, -30, 45, -45, 90, -90)]
                bundles = [(c_rot, *get_rot_bundle(c_rot)) for c_rot in ang_list]
                radii = [0, 3, 6, 9, 12, 16, 20, 25, 30, 36, 42, 50, 60]
                for rad in radii:
                    steps = 1 if rad == 0 else max(12, int(rad * 1.1))
                    for si in range(steps):
                        theta = (2.0 * math.pi * si) / steps
                        tx = anchor_x + rad * math.cos(theta)
                        ty = anchor_y + rad * math.sin(theta)
                        if not (MIN_X + 35 <= tx <= MAX_X - 35 and MIN_Y + 35 <= ty <= MAX_Y - 35):
                            continue
                        gx_i, gy_i = int(round(tx - MIN_X)), int(round(MAX_Y - ty))
                        if road_mask[gy_i, gx_i] or water_mask[gy_i, gx_i] or hero_mask[gy_i, gx_i]:
                            continue
                        for c_rot, tr, pxr, pyr, st, slx0, sly0 in bundles:
                            rp, wp, hp, vp, sx0, sx1, sy0, sy1 = eval_stencil(
                                st, slx0, sly0, tx, ty, road_mask, water_mask, hero_mask, villa_occupied
                            )
                            if wp > 0.0 or hp > 0.0 or vp > 4.0:
                                continue
                            sc = rp * 50.0 + rad * 1.1 + abs(c_rot - old_rot) * 2.0
                            if sc < best_spiral_score:
                                best_spiral_score = sc
                                best_cx, best_yn, best_rot = tx, ty, c_rot
                                best_r, best_w, best_h, best_v = rp, wp, hp, vp
                                best_tris, best_px, best_py = tr, pxr, pyr
                                best_sub_m, bx0, bx1, by0, by1 = st, sx0, sx1, sy0, sy1
                            if rp < 0.1:
                                break
                    if best_spiral_score < 22.0 and best_r < 0.5:
                        break

        if matched_osm_idx is not None:
            for ob in osm_polys:
                if ob["idx"] == matched_osm_idx:
                    ob["used"] = True
                    break

        # Đánh dấu chiếm chỗ vào villa_occupied
        if best_sub_m.size > 0:
            villa_occupied[by0:by1, bx0:bx1] |= best_sub_m

        gp_x = best_cx - best_px
        gp_z = -(best_yn - best_py)
        dem_y = float(sampler.sample(gp_x, gp_z))
        lat_new, lon_new = local_to_latlon(best_cx, best_yn)
        tile_new = xy_to_tile_id(best_cx, best_yn)
        moved_m = math.hypot(best_cx - old_cx, best_yn - old_yn)

        v["lat"] = round(lat_new, 7)
        v["lon"] = round(lon_new, 7)
        v["x_m"] = round(gp_x, 3)
        v["y_m"] = round(-gp_z, 3)
        v["z_local_m"] = round(dem_y, 3)
        v["elev_msl_m"] = round(1478.0 + dem_y, 3)
        v["gltf_position"] = [round(gp_x, 3), round(dem_y, 3), round(gp_z, 3)]
        v["rotation_y_rad"] = round(best_rot, 6)
        v["heading_deg"] = round((-math.degrees(best_rot)) % 360.0, 2)
        v["tile_id"] = tile_new
        v["v26_alignment"] = {
            "mesh_center_xy_m": [round(best_cx, 2), round(best_yn, 2)],
            "moved_from_v25_m": round(moved_m, 2),
            "old_road_pct": round(cur_r, 2),
            "new_road_pct": round(best_r, 2),
            "new_water_pct": round(best_w, 2),
            "new_hero_pct": round(best_h, 2),
        }

        rec = {
            "id": vid,
            "old_cx": round(old_cx, 2),
            "old_yn": round(old_yn, 2),
            "new_cx": round(best_cx, 2),
            "new_yn": round(best_yn, 2),
            "moved_m": round(moved_m, 2),
            "old_road_pct": round(cur_r, 2),
            "new_road_pct": round(best_r, 2),
            "new_water_pct": round(best_w, 2),
            "new_hero_pct": round(best_h, 2),
            "new_rot_deg": round(math.degrees(best_rot), 1),
            "new_y": round(dem_y, 2),
            "world_tris": np.stack([best_tris[:, :, 0] + (best_cx - best_px), best_tris[:, :, 1] + (best_yn - best_py)], axis=-1),
        }
        report.append({k: val for k, val in rec.items() if k != "world_tris"})
        if moved_m > 1.5 or cur_r >= 3.0 or best_r >= 3.0:
            qa_sheet_list.append(rec)
            print(f"  VILLA {vid[:34]:34s}: d={moved_m:5.1f}m | road {cur_r:4.1f}%->{best_r:4.1f}% | wat={best_w:3.1f}% | hero={best_h:3.1f}%")

    v_data["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    v_data["task_id"] = "W11_SATELLITE_ALIGNMENT_V26"
    VILLA_MANIFEST.write_text(json.dumps(v_data, ensure_ascii=False, indent=2), encoding="utf-8")

    (OUT_QA_DIR / "villa_alignment_v26_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\nCompleted 101 villas! Moved/reviewed: {len(qa_sheet_list)}, remaining road>=5%: {sum(1 for x in report if x['new_road_pct'] >= 5.0)}")

    # Xuất Contact Sheet Z19 cho các biệt thự vừa sửa (tối đa 20 ảnh / tấm)
    cols = 4
    w, h = 420, 420
    for s_idx in range(0, len(qa_sheet_list), 16):
        chunk = qa_sheet_list[s_idx : s_idx + 16]
        rows = math.ceil(len(chunk) / cols)
        canvas = Image.new("RGB", (cols * w, rows * h), (16, 18, 22))
        for i, rec in enumerate(chunk):
            cx, cy = rec["new_cx"], rec["new_yn"]
            span = 72.0
            img = fetch_google_local(cx, cy, span, zoom=19, out_px=w)
            draw = ImageDraw.Draw(img)
            min_x, max_x = cx - span, cx + span
            min_y, max_y = cy - span, cy + span
            # Vẽ đường từ OSM cache gần nhất hoặc glb road mask cục bộ
            # Vẽ các điểm lưới road_mask trong khung 72m để thấy đúng tim đường 3D!
            gx0 = max(0, int(min_x - MIN_X))
            gx1 = min(W_PX, int(max_x - MIN_X))
            gy0 = max(0, int(MAX_Y - max_y))
            gy1 = min(H_PX, int(MAX_Y - min_y))
            if gx1 > gx0 and gy1 > gy0:
                sub_rm = road_mask[gy0:gy1, gx0:gx1]
                # Vẽ biên đường màu xanh lơ mờ lên overlay
                ry, rx = np.where(sub_rm)
                if len(rx) > 0:
                    step_r = max(1, len(rx) // 1800)
                    for py_g, px_g in zip(ry[::step_r], rx[::step_r]):
                        wx_g = MIN_X + gx0 + int(px_g)
                        wy_g = MAX_Y - (gy0 + int(py_g))
                        px_c, py_c = xy_to_px(wx_g, wy_g, min_x, max_x, min_y, max_y, w)
                        draw.point((px_c, py_c), fill=(0, 220, 255))

            tris = rec["world_tris"]
            step = max(1, len(tris) // 250)
            for t in tris[::step]:
                p = [xy_to_px(float(t[k, 0]), float(t[k, 1]), min_x, max_x, min_y, max_y, w) for k in range(3)]
                draw.line([p[0], p[1], p[2], p[0]], fill=(255, 220, 40), width=1)
            px_new = xy_to_px(cx, cy, min_x, max_x, min_y, max_y, w)
            draw.ellipse([(px_new[0] - 4, px_new[1] - 4), (px_new[0] + 4, px_new[1] + 4)], outline=(255, 50, 50), width=2)
            if rec["moved_m"] > 3.0:
                px_old = xy_to_px(rec["old_cx"], rec["old_yn"], min_x, max_x, min_y, max_y, w)
                if 0 <= px_old[0] < w and 0 <= px_old[1] < h:
                    draw.ellipse([(px_old[0] - 4, px_old[1] - 4), (px_old[0] + 4, px_old[1] + 4)], outline=(210, 90, 255), width=2)
            draw.rectangle([(0, 0), (w, 38)], fill=(12, 14, 18))
            draw.text((7, 5), f"{rec['id'][:28]} (d={rec['moved_m']:.0f}m)", fill=(255, 225, 90))
            draw.text((7, 20), f"road {rec['old_road_pct']:.1f}%->{rec['new_road_pct']:.1f}% wat={rec['new_water_pct']:.1f}% y={rec['new_y']:.1f}", fill=(120, 255, 160) if rec['new_road_pct'] < 2.0 else (255, 100, 100))
            r_idx, c_idx = divmod(i, cols)
            canvas.paste(img, (c_idx * w, r_idx * h))
        sheet_num = s_idx // 16 + 1
        out_p = OUT_QA_DIR / f"villas_after_sat_{sheet_num}.jpg"
        canvas.save(out_p, quality=95, subsampling=0)
        print("Saved:", out_p)


if __name__ == "__main__":
    main()
