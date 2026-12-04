#!/usr/bin/env python3
"""
upgrade_villas_and_complexes.py — Nâng cấp & Kiểm toán 102 Biệt thự Pháp + 7 Quần thể Du lịch (W2_T5)
- Tái khóa cao độ Copernicus GLO-30 DEM cho toàn bộ 102 Biệt thự Pháp (sửa các biệt thự lệch tới 9.4m!).
- Bổ sung emissiveFactor ấm ban đêm cho các biệt thự còn thiếu đèn cửa sổ.
- Khử các khối nhà hộp OSM trùng lặp lên khuôn viên 102 Biệt thự Pháp.
- Kiểm toán 7 Quần thể du lịch đang hoạt động (0 NaN, 0 KHR_materials_transmission, < 25 MB).
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
from typing import Any

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from glb_toolkit import (
    CACHE_DIR,
    REPO_ROOT,
    Z0_MSL,
    backup_to_drive,
    read_glb_raw,
    sync_lock,
    validate_glb_file,
    write_glb_raw,
)
from rebuild_real_dalat_core import CopernicusGlo30Mosaic
from refine_top16_core_and_decollide import decollide_building_glb, tile_center_xz

ASSETS = REPO_ROOT / "assets"
FV_DIR = ASSETS / "french_villas"
FV_MANIFEST = FV_DIR / "french_villas_manifest.json"
TC_DIR = ASSETS / "tourism_complexes"
TC_MANIFEST = TC_DIR / "tourism_complexes_manifest.json"
TILE_RE = re.compile(r"(T_[EW]\d{2}_[NS]\d{2})")


def patch_villa_night_window_emissive(vp: pathlib.Path) -> bool:
    g, b = read_glb_raw(vp)
    changed = False
    mats = g.get("materials", [])
    has_em = any(m.get("emissiveFactor") and max(m["emissiveFactor"]) > 0.02 for m in mats)
    if not has_em:
        for m in mats:
            mn = (m.get("name") or "").lower()
            pbr = m.get("pbrMetallicRoughness", {})
            bc = pbr.get("baseColorFactor", [1, 1, 1, 1])
            alpha_mode = m.get("alphaMode", "OPAQUE")
            if any(k in mn for k in ("window", "glass", "lamp", "lantern", "glow")) or alpha_mode == "BLEND" or (len(bc) == 4 and bc[3] < 0.95):
                m["emissiveFactor"] = [0.58, 0.28, 0.09]
                changed = True
        # Nếu không có material kính tên tường minh, gắn vào material có baseColor tối/ấm hoặc material cuối cùng nhẹ
        if not changed and mats:
            for m in mats:
                mn = (m.get("name") or "").lower()
                if any(k in mn for k in ("shutter", "wood", "frame", "trim")):
                    m["emissiveFactor"] = [0.22, 0.11, 0.04]
                    changed = True
                    break
    # Cũng xóa KHR_materials_transmission nếu có
    if "extensionsUsed" in g and "KHR_materials_transmission" in g["extensionsUsed"]:
        g["extensionsUsed"] = [e for e in g["extensionsUsed"] if e != "KHR_materials_transmission"]
        changed = True
    if changed:
        write_glb_raw(vp, g, b)
    return changed


def main() -> int:
    cop = CopernicusGlo30Mosaic(CACHE_DIR / "copernicus")
    fv_doc = json.loads(FV_MANIFEST.read_text(encoding="utf-8"))
    villas = fv_doc.get("villas", [])

    updated_files: list[pathlib.Path] = []
    dem_fixed = 0
    emissive_added = 0
    villa_obbs: list[dict[str, Any]] = []

    for v in villas:
        vid = v["id"]
        vp = FV_DIR / f"{vid}.glb"
        gp = v.get("gltf_position")
        if isinstance(gp, list) and len(gp) == 3:
            x_m = float(gp[0])
            z_three = float(gp[2])
            y_north = -z_three
            dem_z = round(cop.sample_msl_scalar(x_m, y_north) - Z0_MSL, 3)
            if abs(dem_z - float(gp[1])) > 0.25:
                print(f"[VILLA DEM FIX] {vid}: y {gp[1]:.3f} -> {dem_z:.3f} (diff={dem_z - gp[1]:+.2f}m)", flush=True)
                dem_fixed += 1
            gp[1] = dem_z
            v["gltf_position"] = [round(x_m, 3), dem_z, round(z_three, 3)]
            v["z_local_m"] = dem_z
            v["elev_msl_m"] = round(Z0_MSL + dem_z, 3)

        if vp.exists():
            if patch_villa_night_window_emissive(vp):
                emissive_added += 1
                updated_files.append(vp)
            st = validate_glb_file(vp)
            villa_obbs.append({
                "id": vid,
                "gltf_position": v["gltf_position"],
                "rotation_y_rad": float(v.get("rotation_y_rad", 0.0) or 0.0),
                "qa": {"bbox_min_m": st["bbox_min_m"], "bbox_max_m": st["bbox_max_m"]},
            })

    # Kiểm toán 7 Tourism Complexes đang hoạt động (bỏ qua tc_03..05 đã superseded)
    superseded_tc = {
        "tc_03_chua_linh_phuoc_ve_chai_complex",
        "tc_04_domaine_de_marie_and_cam_ly_churches",
        "tc_05_vuon_hoa_tp_and_thung_lung_tinh_yeu",
    }
    tc_doc = json.loads(TC_MANIFEST.read_text(encoding="utf-8"))
    tc_checked = 0
    for tc in tc_doc.get("complexes", []):
        tid = tc["id"]
        if tid in superseded_tc:
            continue
        tp = TC_DIR / f"{tid}.glb"
        if tp.exists():
            st = validate_glb_file(tp)
            tc_checked += 1
            gp = tc.get("gltf_position")
            if isinstance(gp, list) and len(gp) == 3 and (abs(gp[0]) > 1.0 or abs(gp[2]) > 1.0):
                dem_z = round(cop.sample_msl_scalar(float(gp[0]), -float(gp[2])) - Z0_MSL, 3)
                if abs(dem_z - float(gp[1])) > 0.35:
                    print(f"[TC DEM FIX] {tid}: y {gp[1]:.3f} -> {dem_z:.3f}", flush=True)
                    gp[1] = dem_z
                    tc["z_local_m"] = dem_z
                    tc["elev_msl_m"] = round(Z0_MSL + dem_z, 3)
            print(f"[TC OK] {tid}: {st['size_bytes']//1024}KB, {st['triangles']} tris", flush=True)

    # Khử nhà hộp OSM đè lên 102 Biệt thự Pháp
    decol_files = 0
    decol_blocks = 0
    decol_tris = 0
    for bdir in (ASSETS / "osm_true_buildings", ASSETS / "building_tiles"):
        if not bdir.exists():
            continue
        for bp in sorted(bdir.glob("*.glb")):
            m = TILE_RE.search(bp.name)
            if not m:
                continue
            tc_xz = tile_center_xz(m.group(1))
            if tc_xz is None:
                continue
            near_v = [
                vo for vo in villa_obbs
                if abs(vo["gltf_position"][0] - tc_xz[0]) <= 1250.0
                and abs(vo["gltf_position"][2] - tc_xz[1]) <= 1250.0
            ]
            if not near_v:
                continue
            nc, nt = decollide_building_glb(bp, near_v)
            if nt > 0:
                decol_files += 1
                decol_blocks += nc
                decol_tris += nt
                updated_files.append(bp)
                print(f"[VILLA DE-COLLIDE] {bp.relative_to(REPO_ROOT)}: removed {nc} overlapping OSM blocks ({nt} tris)", flush=True)

    with sync_lock():
        FV_MANIFEST.write_text(json.dumps(fv_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        TC_MANIFEST.write_text(json.dumps(tc_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        updated_files.extend([FV_MANIFEST, TC_MANIFEST])
        copied = backup_to_drive(updated_files)

    print(
        f"[W2_T5 SUMMARY] dem_fixed={dem_fixed}, emissive_added={emissive_added}, tc_checked={tc_checked}, "
        f"decol_files={decol_files} ({decol_blocks} blocks / {decol_tris} tris), backup={copied}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
