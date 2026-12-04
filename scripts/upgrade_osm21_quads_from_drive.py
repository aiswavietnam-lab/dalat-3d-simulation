#!/usr/bin/env python3
"""
upgrade_osm21_quads_from_drive.py — Nâng cấp 21 ô osm_true_buildings chưa tách PBR 4 mảnh (_Q1.._Q4)
từ kho Google Drive cục bộ, kèm:
- Tối ưu texture nhúng 512px Q84
- Ép kẹp cao độ lên terrain_real_T_*.glb (Copernicus GLO-30 DEM) qua reclamp_pbr_building_glb_to_terrain
- Khử chồng lấn với toàn bộ hero_landmarks_ultra & french_villas qua decollide_building_glb
- Xóa tệp nguyên ô cũ osm_buildings_T_XX_YY.glb & kiểm tra 0 NaN / < 25 MB
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from glb_toolkit import (
    DRIVE_ROOT,
    REPO_ROOT,
    backup_to_drive,
    optimize_glb_textures_and_pack,
    sync_lock,
    validate_glb_file,
)
from refine_top16_core_and_decollide import decollide_building_glb
from sync_from_drive import (
    _find_terrain_glb_for_tile,
    _load_lake_tris_xz,
    is_valid_pbr_building_glb,
    reclamp_pbr_building_glb_to_terrain,
)

ASSETS = REPO_ROOT / "assets"
OSM_DIR = ASSETS / "osm_true_buildings"
DRV_OSM_DIR = DRIVE_ROOT / "02_ASSETS_3D" / "osm_true_buildings"

BATCHES = {
    1: ["T_E00_N03", "T_E00_S03", "T_E01_N03", "T_E02_N03", "T_E03_N00", "T_E03_N01", "T_E03_N02"],
    2: ["T_E03_S01", "T_E04_N00", "T_E04_N01", "T_E05_S03", "T_E06_S03", "T_E06_S04", "T_W01_N03"],
    3: ["T_W01_S03", "T_W03_N00", "T_W03_N04", "T_W04_N00", "T_W04_S01", "T_W05_N04", "T_W05_S01"],
}


def load_all_obbs() -> list[dict]:
    obbs: list[dict] = []
    u_doc = json.loads((ASSETS / "hero_landmarks_ultra/hero_landmarks_manifest.json").read_text(encoding="utf-8"))
    for e in u_doc.get("landmarks_ultra", []):
        if isinstance(e.get("gltf_position"), list) and e.get("qa", {}).get("bbox_min_m"):
            obbs.append(e)
    fv_doc = json.loads((ASSETS / "french_villas/french_villas_manifest.json").read_text(encoding="utf-8"))
    for v in fv_doc.get("villas", []):
        vp = ASSETS / "french_villas" / f"{v['id']}.glb"
        if vp.exists() and isinstance(v.get("gltf_position"), list):
            st = validate_glb_file(vp)
            obbs.append({
                "id": v["id"],
                "gltf_position": v["gltf_position"],
                "rotation_y_rad": float(v.get("rotation_y_rad", 0.0) or 0.0),
                "qa": {"bbox_min_m": st["bbox_min_m"], "bbox_max_m": st["bbox_max_m"]},
            })
    return obbs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, choices=[1, 2, 3], required=True)
    args = ap.parse_args()

    tids = BATCHES[args.batch]
    lake_data = _load_lake_tris_xz()
    obbs = load_all_obbs()

    created_quads: list[pathlib.Path] = []
    removed_singles: list[pathlib.Path] = []
    total_reclamped = 0
    total_decol_tris = 0

    for tid in tids:
        ter_glb = _find_terrain_glb_for_tile(tid)
        if ter_glb is None:
            raise FileNotFoundError(f"Thiếu terrain GLB cho {tid}")

        tile_ok = True
        for q in ("Q1", "Q2", "Q3", "Q4"):
            fn = f"osm_buildings_{tid}_{q}.glb"
            src = DRV_OSM_DIR / fn
            if not src.exists():
                raise FileNotFoundError(f"Thiếu {src} trên Drive")
            dst = OSM_DIR / fn
            optimize_glb_textures_and_pack(src, dst, max_dim=512, jpeg_quality=84)
            if not is_valid_pbr_building_glb(dst):
                tile_ok = False
                raise ValueError(f"{dst} không vượt qua kiểm định is_valid_pbr_building_glb")
            sv, ct = reclamp_pbr_building_glb_to_terrain(dst, ter_glb, lake_data=lake_data)
            nc, nt = decollide_building_glb(dst, obbs)
            validate_glb_file(dst)
            total_reclamped += sv
            total_decol_tris += ct + nt
            created_quads.append(dst)

        if tile_ok:
            old_single = OSM_DIR / f"osm_buildings_{tid}.glb"
            if old_single.exists():
                old_single.unlink()
                removed_singles.append(old_single)
            print(f"[QUAD OK] {tid}: 4 mảnh PBR đã kẹp DEM & xóa {old_single.name}", flush=True)

    with sync_lock():
        copied = backup_to_drive(created_quads)
    print(
        f"[BATCH {args.batch} SUMMARY] quads={len(created_quads)}, removed_old={len(removed_singles)}, "
        f"reclamped_verts={total_reclamped}, purged_tris={total_decol_tris}, backup={copied}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
