#!/usr/bin/env python3
"""
refine_top16_core_and_decollide.py — Khôi phục bản Ultra-LOD0 giàu chi tiết (11-13 PBR mats, 25K-44K tris, nén texture 512px)
cho TOP 16 công trình biểu tượng lõi và khử triệt để khối nhà hộp OSM/legacy đè lên khuôn viên Landmark.
- `--batch A` (W2_T3): ultra_lm_01, 06, 05, 12, 13, 14 + De-collision toàn bộ lõi RING_0 & các ô có hero landmark
- `--batch B` (W2_T4): ultra_lm_02, 03, 04, 07, 08, 09, 10, 11, 15, 16 + De-collision toàn bộ ô còn lại
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import re
import struct
import sys
from collections import defaultdict
from typing import Any

import numpy as np

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from glb_toolkit import (
    DRIVE_ROOT,
    REPO_ROOT,
    backup_to_drive,
    optimize_glb_textures_and_pack,
    pad4,
    read_glb_raw,
    sync_lock,
    validate_glb_file,
    write_glb_raw,
)

ASSETS = REPO_ROOT / "assets"
ULTRA_DIR = ASSETS / "hero_landmarks_ultra"
ULTRA_MANIFEST_PATH = ULTRA_DIR / "hero_landmarks_manifest.json"
DRV_ULTRA_DIR = DRIVE_ROOT / "02_ASSETS_3D" / "hero_landmarks_ultra"

BATCH_A_IDS = [
    "ultra_lm_01_quang_truong_lam_vien",
    "ultra_lm_06_nha_hang_thuy_ta",
    "ultra_lm_05_cho_da_lat_hoa_binh",
    "ultra_lm_12_dalat_palace_heritage",
    "ultra_lm_13_bao_tang_lam_dong",
    "ultra_lm_14_vuon_hoa_tp",
]

BATCH_B_IDS = [
    "ultra_lm_02_ga_da_lat",
    "ultra_lm_03_nha_tho_con_ga",
    "ultra_lm_04_truong_cdsp_dalat",
    "ultra_lm_07_dinh_3_bao_dai",
    "ultra_lm_08_dinh_2_bao_dai",
    "ultra_lm_09_dinh_1_bao_dai",
    "ultra_lm_10_domaine_de_marie",
    "ultra_lm_11_crazy_house",
    "ultra_lm_15_thien_vien_truc_lam",
    "ultra_lm_16_chua_linh_phuoc",
]

TILE_RE = re.compile(r"(T_[EW]\d{2}_[NS]\d{2})")


def tile_center_xz(tid: str) -> tuple[float, float] | None:
    m = re.match(r"T_([EW])(\d{2})_([NS])(\d{2})", tid or "")
    if not m:
        return None
    ix = int(m.group(2)) * (-1 if m.group(1) == "W" else 1)
    iy = int(m.group(4)) * (-1 if m.group(3) == "S" else 1)
    return ix * 2000.0, -iy * 2000.0


def pick_best_core_variant(uid: str) -> pathlib.Path:
    cands = sorted(DRV_ULTRA_DIR.glob(f"{uid}*.glb"), key=lambda p: p.stat().st_size, reverse=True)
    if not cands:
        raise FileNotFoundError(f"Không tìm thấy biến thể trên Drive cho {uid}")
    # Với Quảng trường Lâm Viên, bản (3).glb (133.7 x 79m, 44018 tris) khớp 100% satellite_alignment gốc;
    # hoặc (2).glb cho phần lớn biểu tượng khác đều là bản giàu nhất 11-13 mats
    if uid == "ultra_lm_01_quang_truong_lam_vien":
        p3 = DRV_ULTRA_DIR / f"{uid} (3).glb"
        if p3.exists():
            return p3
    best = None
    best_score = -1.0
    for c in cands:
        st = validate_glb_file(c)
        dims = st["dimensions_xyz_m"]
        is_template = st["materials_count"] <= 4 and dims[0] < 58 and dims[2] < 50
        score = (0.0 if is_template else 10000.0) + st["materials_count"] * 300.0 + st["triangles"] * 0.02 + st["size_bytes"] * 1e-6
        if score > best_score:
            best_score = score
            best = c
    return best


def decollide_building_glb(bldg_path: pathlib.Path, landmarks: list[dict[str, Any]]) -> tuple[int, int]:
    """
    Cắt bỏ các cụm công trình OSM/legacy bị chồng lấn lên OBB của hero_landmarks_ultra.
    Trả về (số_cụm_bị_cắt, số_tam_giác_bị_cắt).
    """
    raw = bytearray(bldg_path.read_bytes())
    if len(raw) < 28 or raw[:4] != b"glTF":
        return (0, 0)
    jlen = struct.unpack_from("<I", raw, 12)[0]
    g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    bo = 28 + jlen

    mesh_records = []
    offsets = []
    tot_v = 0
    for mi, m in enumerate(g.get("meshes", [])):
        for pi_idx, pr in enumerate(m.get("primitives", [])):
            pi = pr.get("attributes", {}).get("POSITION")
            if pi is None:
                continue
            pa = g["accessors"][pi]
            pbv = g["bufferViews"][pa["bufferView"]]
            poff = bo + pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            pos = np.frombuffer(raw, dtype="<f4", count=pa["count"] * 3, offset=poff).reshape(-1, 3).copy()

            tris = None
            ioff = 0
            dt = "<u4"
            ia = None
            if "indices" in pr:
                ia = g["accessors"][pr["indices"]]
                ibv = g["bufferViews"][ia["bufferView"]]
                ioff = bo + ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
                dt = "<u4" if ia["componentType"] == 5125 else "<u2"
                tris = np.frombuffer(raw, dtype=dt, count=ia["count"], offset=ioff).reshape(-1, 3).copy()

            offsets.append(tot_v)
            tot_v += len(pos)
            mesh_records.append((len(mesh_records), pa, poff, pos, ia, ioff, dt, tris))

    if not mesh_records or tot_v == 0:
        return (0, 0)

    parent = list(range(tot_v))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    xyz_buckets: dict[tuple[int, int, int], int] = {}
    for idx_r, pa, poff, pos, ia, ioff, dt, tris in mesh_records:
        off = offsets[idx_r]
        if tris is not None:
            for a, b, c in tris:
                if a == b or b == c or a == c:
                    continue
                union(off + int(a), off + int(b))
                union(off + int(b), off + int(c))
        qxyz = np.round(pos * 10.0).astype(np.int64)
        for i in range(len(pos)):
            k = (int(qxyz[i, 0]), int(qxyz[i, 1]), int(qxyz[i, 2]))
            gi = off + i
            if k in xyz_buckets:
                union(gi, xyz_buckets[k])
            else:
                xyz_buckets[k] = gi

    comps = defaultdict(list)
    for idx_r, pa, poff, pos, ia, ioff, dt, tris in mesh_records:
        off = offsets[idx_r]
        for i in range(len(pos)):
            comps[find(off + i)].append((idx_r, i))

    # Chuẩn bị danh sách OBB của landmark
    lm_obbs = []
    for lm in landmarks:
        gp = lm.get("gltf_position")
        qa = lm.get("qa", {})
        bmin = qa.get("bbox_min_m")
        bmax = qa.get("bbox_max_m")
        if not (isinstance(gp, list) and len(gp) == 3 and bmin and bmax):
            continue
        gx, gy, gz = float(gp[0]), float(gp[1]), float(gp[2])
        rot_y = float(lm.get("rotation_y_rad", 0.0) or 0.0)
        # Thu nhẹ 1.0m để tránh xóa nhầm nhà dân lân cận ngoài vỉa hè
        lx0, lx1 = float(bmin[0]) + 1.0, float(bmax[0]) - 1.0
        lz0, lz1 = float(bmin[2]) + 1.0, float(bmax[2]) - 1.0
        if lx1 <= lx0:
            lx0, lx1 = float(bmin[0]), float(bmax[0])
        if lz1 <= lz0:
            lz0, lz1 = float(bmin[2]), float(bmax[2])
        lm_obbs.append((lm["id"], gx, gy, gz, math.cos(rot_y), math.sin(rot_y), lx0, lx1, lz0, lz1))

    overlap_roots = set()
    for root, items in comps.items():
        pts = np.array([mesh_records[ir][3][vi] for ir, vi in items])
        x0, x1 = float(pts[:, 0].min()), float(pts[:, 0].max())
        z0, z1 = float(pts[:, 2].min()), float(pts[:, 2].max())
        y0, y1 = float(pts[:, 1].min()), float(pts[:, 1].max())
        w_m, d_m = x1 - x0, z1 - z0
        # Chỉ khử các khối công trình đơn lẻ/cụm vừa (< 240m) để không cắt nhầm cả cụm nối dài
        if max(w_m, d_m) > 240.0 or w_m < 1.0 or d_m < 1.0:
            continue
        cx, cz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
        test_pts = [(cx, cz), (x0 + 0.25 * w_m, z0 + 0.25 * d_m), (x0 + 0.75 * w_m, z0 + 0.25 * d_m), (x0 + 0.25 * w_m, z0 + 0.75 * d_m), (x0 + 0.75 * w_m, z0 + 0.75 * d_m)]

        for _, gx, gy, gz, cr, sr, lx0, lx1, lz0, lz1 in lm_obbs:
            if abs(cx - gx) > 180.0 or abs(cz - gz) > 180.0:
                continue
            if y1 < gy - 12.0 or y0 > gy + 70.0:
                continue
            hits = 0
            center_hit = False
            for idx_p, (px, pz) in enumerate(test_pts):
                dx, dz = px - gx, pz - gz
                lx = dx * cr - dz * sr
                lz = dx * sr + dz * cr
                if lx0 <= lx <= lx1 and lz0 <= lz <= lz1:
                    hits += 1
                    if idx_p == 0:
                        center_hit = True
            if center_hit or hits >= 2:
                overlap_roots.add(root)
                break

    if not overlap_roots:
        return (0, 0)

    kill_vert = set()
    for root in overlap_roots:
        for ir, vi in comps[root]:
            kill_vert.add((ir, vi))

    culled_tris = 0
    for idx_r, pa, poff, pos, ia, ioff, dt, tris in mesh_records:
        if tris is None or ia is None:
            continue
        kill_arr = np.zeros(len(pos), dtype=bool)
        for ir_k, vi_k in kill_vert:
            if ir_k == idx_r:
                kill_arr[vi_k] = True
        bad_t = kill_arr[tris[:, 0]] | kill_arr[tris[:, 1]] | kill_arr[tris[:, 2]]
        if np.any(bad_t):
            n_bad = int(np.sum(bad_t))
            culled_tris += n_bad
            kept = tris[~bad_t]
            if len(kept) > 0:
                raw[ioff : ioff + kept.size * (4 if dt == "<u4" else 2)] = kept.tobytes()
                ia["count"] = int(len(kept) * 3)
            else:
                # Nếu rỗng hoàn toàn, giữ 1 tam giác suy biến 0-diện tích để giữ hợp lệ schema
                deg = np.array([[0, 0, 0]], dtype=dt)
                raw[ioff : ioff + deg.size * (4 if dt == "<u4" else 2)] = deg.tobytes()
                ia["count"] = 3

    if culled_tris == 0:
        return (0, 0)

    bin_part = bytes(raw[bo:])
    new_j = pad4(json.dumps(g, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(new_j) + 8 + len(bin_part)
    out = (
        struct.pack("<4sII", b"glTF", 2, total_len)
        + struct.pack("<II", len(new_j), 0x4E4F534A)
        + new_j
        + struct.pack("<II", len(bin_part), 0x004E4942)
        + bin_part
    )
    bldg_path.write_bytes(out)
    return (len(overlap_roots), culled_tris)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", choices=["A", "B"], required=True)
    args = ap.parse_args()

    target_ids = BATCH_A_IDS if args.batch == "A" else BATCH_B_IDS
    ultra_doc = json.loads(ULTRA_MANIFEST_PATH.read_text(encoding="utf-8"))
    ultra_list = ultra_doc["landmarks_ultra"]
    by_id = {e["id"]: i for i, e in enumerate(ultra_list)}

    updated_files: list[pathlib.Path] = []
    for uid in target_ids:
        idx = by_id[uid]
        entry = ultra_list[idx]
        src = pick_best_core_variant(uid)
        dst = ULTRA_DIR / f"{uid}.glb"
        qa = optimize_glb_textures_and_pack(src, dst, max_dim=512, jpeg_quality=85)
        entry["sha256"] = qa["sha256"]
        entry["qa"] = {**entry.get("qa", {}), **qa, "local_pivot_compatible": True}
        updated_files.append(dst)
        print(
            f"[REFINE {uid}] src={src.name} -> {dst.name} ({qa['size_bytes']//1024}KB, "
            f"{qa['triangles']} tris, {qa['materials_count']} mats, dims={qa['dimensions_xyz_m']})",
            flush=True,
        )

    ultra_doc["summary_metrics"]["cumulative_total_triangles"] = sum(e["qa"]["triangles"] for e in ultra_list if "qa" in e)
    ultra_doc["summary_metrics"]["cumulative_total_vertices"] = sum(e["qa"]["vertices"] for e in ultra_list if "qa" in e)

    # Landmark Footprint De-collision trên toàn bộ osm_true_buildings & building_tiles nằm trong ô chứa hero_landmarks_ultra
    # (Mở rộng tìm cả các ô liền kề vì landmark ở gần ranh ô như CĐSP hoặc Lâm Viên)
    all_landmarks = ultra_list
    decol_files = 0
    decol_comps = 0
    decol_tris = 0

    bldg_dirs = [ASSETS / "osm_true_buildings", ASSETS / "building_tiles"]
    for bdir in bldg_dirs:
        if not bdir.exists():
            continue
        for bp in sorted(bdir.glob("*.glb")):
            m = TILE_RE.search(bp.name)
            if not m:
                continue
            tc = tile_center_xz(m.group(1))
            if tc is None:
                continue
            # Lọc landmark nằm gần ô này (trong bán kính 1350m từ tâm ô)
            near_lms = [
                lm for lm in all_landmarks
                if isinstance(lm.get("gltf_position"), list)
                and abs(float(lm["gltf_position"][0]) - tc[0]) <= 1350.0
                and abs(float(lm["gltf_position"][2]) - tc[1]) <= 1350.0
            ]
            if not near_lms:
                continue
            n_comp, n_tri = decollide_building_glb(bp, near_lms)
            if n_tri > 0:
                decol_files += 1
                decol_comps += n_comp
                decol_tris += n_tri
                updated_files.append(bp)
                print(f"[DE-COLLIDE] {bp.relative_to(REPO_ROOT)}: removed {n_comp} overlapping OSM blocks ({n_tri} tris)", flush=True)

    print(f"[DE-COLLIDE SUMMARY] {decol_files} files cleaned, {decol_comps} overlapping blocks, {decol_tris} tris purged.", flush=True)

    with sync_lock():
        ULTRA_MANIFEST_PATH.write_text(json.dumps(ultra_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        updated_files.append(ULTRA_MANIFEST_PATH)
        copied = backup_to_drive(updated_files)
        print(f"[BACKUP] Đã sao lưu {copied} tệp lên Google Drive cục bộ.", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
