#!/usr/bin/env python3
"""
reclamp_legacy_buildings_west.py — Quét và hạ/nâng các cụm nhà bay lơ lửng hoặc chìm sâu
trong các tệp vành đai Tây (`assets/building_tiles/buildings_T_W*.glb`) về đúng cao độ
bề mặt Copernicus DEM (`TerrainSurfaceSampler`), cắm móng âm -1.5m giữ nguyên 100% chiều cao thiết kế.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time
from typing import Any

import numpy as np

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit
from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler

BUILDING_TILES_DIR = glb_toolkit.REPO_ROOT / "assets" / "building_tiles"
REPORT_PATH = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\shards\shard_04_report.json")
EMBED_DEPTH_M = 1.5
DEVIATION_THRESHOLD_M = 2.5


def load_sampler_with_retry(max_attempts: int = 8, delay_s: float = 0.75) -> TerrainSurfaceSampler:
    """Khởi tạo TerrainSurfaceSampler với retry nhẹ đề phòng tile terrain đang được ghi nguyên tử."""
    last_err: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return TerrainSurfaceSampler()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < max_attempts:
                time.sleep(delay_s)
    raise RuntimeError(f"Không thể nạp TerrainSurfaceSampler sau {max_attempts} lần thử: {last_err}")


def _read_indices_u32(acc: dict[str, Any], bv: dict[str, Any], bin_bytes: bytes) -> np.ndarray:
    """Đọc mảng chỉ số tam giác theo componentType của glTF (UNSIGNED_BYTE/SHORT/INT)."""
    ctype = acc["componentType"]
    dtype_map = {5121: "<u1", 5123: "<u2", 5125: "<u4"}
    if ctype not in dtype_map:
        raise ValueError(f"componentType indices không hỗ trợ: {ctype}")
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    arr = np.frombuffer(bin_bytes, dtype=dtype_map[ctype], count=acc["count"], offset=off)
    return arr.reshape(-1, 3).astype(np.int32)


def _read_positions_f32(acc: dict[str, Any], bv: dict[str, Any], bin_bytes: bytes) -> tuple[np.ndarray, int, int]:
    """Đọc mảng đỉnh POSITION float32 kèm offset và stride gốc."""
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    cnt = acc["count"]
    if stride == 12:
        pos = np.frombuffer(bin_bytes, dtype="<f4", count=cnt * 3, offset=off).reshape(-1, 3).copy()
    else:
        raw = np.frombuffer(bin_bytes, dtype=np.uint8, count=cnt * stride, offset=off).reshape(-1, stride)
        pos = np.frombuffer(raw[:, :12].tobytes(), dtype="<f4").reshape(-1, 3).copy()
    return pos, off, stride


def load_tile_geometry(g: dict[str, Any], bin_bytes: bytes) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[dict[str, Any]]]:
    """Gom toàn bộ đỉnh, chỉ số mesh, tam giác và thông tin primitive để cập nhật lại buffer."""
    accs = g.get("accessors", [])
    bvs = g.get("bufferViews", [])
    all_verts: list[np.ndarray] = []
    all_mids: list[np.ndarray] = []
    all_tris: list[np.ndarray] = []
    prim_entries: list[dict[str, Any]] = []
    v_off = 0

    for mi, m in enumerate(g.get("meshes", [])):
        mesh_name = m.get("name", "")
        for pi, pr in enumerate(m.get("primitives", [])):
            pos_acc_idx = pr["attributes"]["POSITION"]
            pa = accs[pos_acc_idx]
            pbv = bvs[pa["bufferView"]]
            pos, off, stride = _read_positions_f32(pa, pbv, bin_bytes)
            cnt = len(pos)

            if "indices" in pr:
                ia = accs[pr["indices"]]
                ibv = bvs[ia["bufferView"]]
                tris = _read_indices_u32(ia, ibv, bin_bytes)
            else:
                tris = np.arange(cnt, dtype=np.int32).reshape(-1, 3)

            all_verts.append(pos)
            all_mids.append(np.full(cnt, mi, dtype=np.int32))
            all_tris.append(tris + v_off)
            prim_entries.append(
                {
                    "mesh_idx": mi,
                    "prim_idx": pi,
                    "mesh_name": mesh_name,
                    "acc_idx": pos_acc_idx,
                    "off": off,
                    "stride": stride,
                    "count": cnt,
                    "v_start": v_off,
                    "v_end": v_off + cnt,
                }
            )
            v_off += cnt

    V = np.vstack(all_verts) if all_verts else np.zeros((0, 3), dtype=np.float32)
    M = np.concatenate(all_mids) if all_mids else np.zeros((0,), dtype=np.int32)
    T = np.vstack(all_tris) if all_tris else np.zeros((0, 3), dtype=np.int32)
    return V, M, T, prim_entries


def segment_houses(V: np.ndarray, M: np.ndarray, T: np.ndarray, mesh_names: list[str]) -> tuple[list[dict[str, Any]], int]:
    """
    Tách thành phần liên thông theo từng ngôi nhà hoàn chỉnh:
    1) Union-Find theo tam giác `indices` + khớp tọa độ 3D (dung sai 1cm).
    2) Ghép các mảnh không tiếp đỉnh (mái có hiên nhô, vòm nhà kính, đầu hồi tường) vào
       đúng cụm móng (`foundation`) chồng lấn XZ & chạm Y bằng sweep-line.
    """
    n = len(V)
    if n == 0:
        return [], 0

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for tri in T:
        a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
        union(a, b)
        union(a, c)

    # Nối các đỉnh phẳng trùng tọa độ 3D (1cm) giữa các mặt tách normal
    keys = np.round(V, 2)
    coord_map: dict[tuple[float, float, float], int] = {}
    for i in range(n):
        k = (float(keys[i, 0]), float(keys[i, 1]), float(keys[i, 2]))
        prev = coord_map.get(k)
        if prev is not None:
            union(prev, i)
        else:
            coord_map[k] = i

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    bases: list[dict[str, Any]] = []
    non_bases: list[dict[str, Any]] = []
    for idxs in groups.values():
        pts = V[idxs]
        mids_set = {int(M[i]) for i in idxs}
        names = [mesh_names[m] for m in mids_set]
        has_f = any("foundation" in nm for nm in names)
        bmin = pts.min(axis=0)
        bmax = pts.max(axis=0)
        comp = {
            "idxs": idxs,
            "has_f": has_f,
            "min": bmin,
            "max": bmax,
            "cx": float((bmin[0] + bmax[0]) * 0.5),
            "cz": float((bmin[2] + bmax[2]) * 0.5),
        }
        if has_f:
            bases.append(comp)
        else:
            non_bases.append(comp)

    houses: list[dict[str, Any]] = [
        {"all_idxs": list(bs["idxs"]), "base_idxs": list(bs["idxs"]), "base": bs} for bs in bases
    ]

    # Sweep-line theo X để gắn nhanh các phần mái/tường rời vào đúng base
    unmatched_count = 0
    if bases and non_bases:
        pad = 0.5
        base_order = sorted(range(len(bases)), key=lambda i: float(bases[i]["min"][0]))
        nb_order = sorted(range(len(non_bases)), key=lambda i: float(non_bases[i]["min"][0]))
        active_start = 0

        for ni in nb_order:
            nb = non_bases[ni]
            nb_xmin, nb_xmax = float(nb["min"][0]), float(nb["max"][0])
            nb_ymin, nb_ymax = float(nb["min"][1]), float(nb["max"][1])
            nb_zmin, nb_zmax = float(nb["min"][2]), float(nb["max"][2])

            while active_start < len(base_order) and float(bases[base_order[active_start]]["max"][0]) + pad < nb_xmin:
                active_start += 1

            best_score: tuple[float, float] | None = None
            best_bi: int | None = None
            for k in range(active_start, len(base_order)):
                bi = base_order[k]
                bs = bases[bi]
                if float(bs["min"][0]) > nb_xmax + pad:
                    break
                if (
                    nb_zmin <= float(bs["max"][2]) + pad
                    and float(bs["min"][2]) <= nb_zmax + pad
                    and nb_ymin <= float(bs["max"][1]) + pad
                    and nb_ymax >= float(bs["min"][1]) - pad
                ):
                    ix = max(0.0, min(nb_xmax, float(bs["max"][0])) - max(nb_xmin, float(bs["min"][0])))
                    iz = max(0.0, min(nb_zmax, float(bs["max"][2])) - max(nb_zmin, float(bs["min"][2])))
                    d = ((nb["cx"] - bs["cx"]) ** 2 + (nb["cz"] - bs["cz"]) ** 2) ** 0.5
                    score = (ix * iz, -d)
                    if best_score is None or score > best_score:
                        best_score = score
                        best_bi = bi

            if best_bi is not None:
                houses[best_bi]["all_idxs"].extend(nb["idxs"])
            else:
                unmatched_count += 1
                houses.append({"all_idxs": list(nb["idxs"]), "base_idxs": list(nb["idxs"]), "base": nb})
    elif non_bases:
        for nb in non_bases:
            unmatched_count += 1
            houses.append({"all_idxs": list(nb["idxs"]), "base_idxs": list(nb["idxs"]), "base": nb})

    return houses, unmatched_count


def evaluate_houses(
    V: np.ndarray,
    M: np.ndarray,
    mesh_names: list[str],
    houses: list[dict[str, Any]],
    sampler: TerrainSurfaceSampler,
) -> dict[str, Any]:
    """Đánh giá sai lệch cao độ của các cụm nhà so với mặt đất Copernicus thực."""
    fmin_minus_gmin: list[float] = []
    fmax_minus_gmax: list[float] = []
    center_errs: list[float] = []
    ground_mins: list[float] = []
    cluster_ymins: list[float] = []
    floating_count = 0

    is_found_mesh = ["foundation" in nm for nm in mesh_names]

    for h in houses:
        idxs = h["all_idxs"]
        all_pts = V[idxs]
        base_pts = V[h["base_idxs"]]
        mids = M[idxs]
        f_mask = np.array([is_found_mesh[int(m)] for m in mids], dtype=bool)
        f_pts = all_pts[f_mask] if np.any(f_mask) else base_pts

        c_ymin = float(all_pts[:, 1].min())
        b_ymin = float(f_pts[:, 1].min())
        f_ymax = float(f_pts[:, 1].max())

        # Lấy mẫu mặt đất tại toàn bộ điểm đáy chân móng + 4 góc BBox + tâm nhà
        bot_pts = f_pts[f_pts[:, 1] <= b_ymin + 0.5]
        uxz = np.unique(np.round(bot_pts[:, [0, 2]], 2), axis=0)
        bmin_x, bmax_x = float(f_pts[:, 0].min()), float(f_pts[:, 0].max())
        bmin_z, bmax_z = float(f_pts[:, 2].min()), float(f_pts[:, 2].max())
        cx, cz = (bmin_x + bmax_x) * 0.5, (bmin_z + bmax_z) * 0.5

        corner_xs = np.array([bmin_x, bmax_x, bmin_x, bmax_x, cx], dtype=np.float64)
        corner_zs = np.array([bmin_z, bmin_z, bmax_z, bmax_z, cz], dtype=np.float64)
        xs = np.concatenate([uxz[:, 0], corner_xs])
        zs = np.concatenate([uxz[:, 1], corner_zs])
        gs = sampler.sample_array(xs, zs)

        g_min = float(gs[: len(uxz)].min()) if len(uxz) else float(gs.min())
        g_max_corners = float(gs[len(uxz) : len(uxz) + 4].max())
        g_center = float(gs[-1])

        fmin_minus_gmin.append(b_ymin - g_min)
        fmax_minus_gmax.append(f_ymax - g_max_corners)
        center_errs.append(c_ymin - g_center)
        ground_mins.append(min(g_min, g_center))
        cluster_ymins.append(c_ymin)

        if c_ymin > g_min + 0.1:
            floating_count += 1

    arr_fmin = np.array(fmin_minus_gmin, dtype=np.float64)
    arr_fmax = np.array(fmax_minus_gmax, dtype=np.float64)
    arr_ctr = np.array(center_errs, dtype=np.float64)

    return {
        "houses_count": len(houses),
        "floating_houses": floating_count,
        "med_fmin_minus_gmin_m": round(float(np.median(arr_fmin)), 3) if len(arr_fmin) else 0.0,
        "med_abs_fmin_minus_gmin_m": round(float(np.median(np.abs(arr_fmin))), 3) if len(arr_fmin) else 0.0,
        "med_abs_fmax_minus_gmax_m": round(float(np.median(np.abs(arr_fmax))), 3) if len(arr_fmax) else 0.0,
        "med_cmin_minus_gcenter_m": round(float(np.median(arr_ctr)), 3) if len(arr_ctr) else 0.0,
        "ground_mins": ground_mins,
        "cluster_ymins": cluster_ymins,
    }


def write_updated_glb_atomic(
    path: pathlib.Path,
    g: dict[str, Any],
    bin_bytes: bytes,
    V: np.ndarray,
    prim_entries: list[dict[str, Any]],
) -> dict[str, Any]:
    """Ghi lại POSITION đã dịch chuyển, cập nhật accessor min/max, validate và thay thế nguyên tử."""
    buf = bytearray(bin_bytes)
    accs = g["accessors"]
    for ent in prim_entries:
        sub = V[ent["v_start"] : ent["v_end"]].astype("<f4")
        acc = accs[ent["acc_idx"]]
        acc["min"] = [round(float(v), 5) for v in sub.min(axis=0)]
        acc["max"] = [round(float(v), 5) for v in sub.max(axis=0)]

        off = ent["off"]
        stride = ent["stride"]
        raw = sub.tobytes()
        if stride == 12:
            buf[off : off + len(raw)] = raw
        else:
            for i in range(ent["count"]):
                p_off = off + i * stride
                buf[p_off : p_off + 12] = raw[i * 12 : (i + 1) * 12]

    tmp_path = path.with_name(f".{path.stem}.tmp.glb")
    try:
        glb_toolkit.write_glb_raw(tmp_path, g, bytes(buf))
        stats = glb_toolkit.validate_glb_file(tmp_path)
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return stats


def process_all_west_tiles(verify_only: bool = False) -> dict[str, Any]:
    t0 = time.time()
    sampler = load_sampler_with_retry()
    tile_paths = sorted(BUILDING_TILES_DIR.glob("buildings_T_W*.glb"))

    results: list[dict[str, Any]] = []
    reclamped_count = 0
    skipped_count = 0
    total_houses_reclamped = 0
    total_floating_before = 0
    total_floating_after = 0
    total_node_translations = 0

    for idx, p in enumerate(tile_paths, start=1):
        g, bin_bytes = glb_toolkit.read_glb_raw(p)
        nodes = g.get("nodes", [])
        node_trans = [n for n in nodes if "translation" in n or "matrix" in n]
        total_node_translations += len(node_trans)

        V, M, T, prim_entries = load_tile_geometry(g, bin_bytes)
        mesh_names = [m.get("name", "") for m in g.get("meshes", [])]
        houses, unmatched = segment_houses(V, M, T, mesh_names)
        before_stats = evaluate_houses(V, M, mesh_names, houses, sampler)
        total_floating_before += before_stats["floating_houses"]

        # Phân biệt tile đã chuẩn (đáy móng cắm âm -1.5m..-2.5m, 0 nhà bay)
        # với tile legacy bị lệch cao độ (> 2.5m).
        needs_reclamp = (
            before_stats["med_abs_fmin_minus_gmin_m"] > 2.6
            or before_stats["med_fmin_minus_gmin_m"] > -1.0
            or (before_stats["houses_count"] > 0 and before_stats["floating_houses"] / before_stats["houses_count"] > 0.01)
        )

        if verify_only:
            val_chk = glb_toolkit.validate_glb_file(p)
            if needs_reclamp or before_stats["floating_houses"] > 0 or abs(before_stats["med_fmin_minus_gmin_m"] + EMBED_DEPTH_M) > 0.05:
                raise AssertionError(
                    f"Hậu kiểm thất bại ở {p.name}: needs_reclamp={needs_reclamp}, "
                    f"floating={before_stats['floating_houses']}, med_fmin_minus_gmin={before_stats['med_fmin_minus_gmin_m']}"
                )
            skipped_count += 1
            results.append({"file_name": p.name, "status": "VERIFIED_OK", "validation": val_chk})
            continue

        tile_entry: dict[str, Any] = {
            "file_name": p.name,
            "node_translations_count": len(node_trans),
            "houses_count": before_stats["houses_count"],
            "unmatched_components": unmatched,
            "before": {
                "floating_houses": before_stats["floating_houses"],
                "med_fmin_minus_gmin_m": before_stats["med_fmin_minus_gmin_m"],
                "med_abs_fmin_minus_gmin_m": before_stats["med_abs_fmin_minus_gmin_m"],
                "med_abs_fmax_minus_gmax_m": before_stats["med_abs_fmax_minus_gmax_m"],
                "med_cmin_minus_gcenter_m": before_stats["med_cmin_minus_gcenter_m"],
            },
        }

        if not needs_reclamp:
            skipped_count += 1
            total_floating_after += before_stats["floating_houses"]
            tile_entry["status"] = "SKIPPED_ALREADY_CLAMPED"
            tile_entry["after"] = dict(tile_entry["before"])
            results.append(tile_entry)
            print(
                f"[{idx:02d}/{len(tile_paths)}] SKIP  {p.name} | n={before_stats['houses_count']} "
                f"| med(fmin-gmin)={before_stats['med_fmin_minus_gmin_m']:.2f}m | bay={before_stats['floating_houses']}",
                flush=True,
            )
            continue

        # Dịch chuyển từng cụm nhà theo dy = (ground_y - 1.5) - cluster_y_min
        seen_indices: set[int] = set()
        dys: list[float] = []
        for h, g_y, c_ymin in zip(houses, before_stats["ground_mins"], before_stats["cluster_ymins"]):
            idxs = h["all_idxs"]
            seen_indices.update(idxs)
            dy = (g_y - EMBED_DEPTH_M) - float(c_ymin)
            dys.append(dy)
            V[idxs, 1] += np.float32(dy)
        if len(seen_indices) != len(V):
            raise AssertionError(f"Phát hiện lệch số đỉnh khi gom cụm ở {p.name}: {len(seen_indices)} != {len(V)}")

        val_stats = write_updated_glb_atomic(p, g, bin_bytes, V, prim_entries)

        # Hậu kiểm lại trên đĩa sau khi replace
        g_chk, b_chk = glb_toolkit.read_glb_raw(p)
        V_chk, M_chk, T_chk, _ = load_tile_geometry(g_chk, b_chk)
        mesh_names_chk = [m.get("name", "") for m in g_chk.get("meshes", [])]
        houses_chk, _ = segment_houses(V_chk, M_chk, T_chk, mesh_names_chk)
        after_stats = evaluate_houses(V_chk, M_chk, mesh_names_chk, houses_chk, sampler)

        reclamped_count += 1
        total_houses_reclamped += len(houses)
        total_floating_after += after_stats["floating_houses"]

        dy_arr = np.array(dys, dtype=np.float64)
        tile_entry["status"] = "RECLAMPED"
        tile_entry["dy_stats_m"] = {
            "min": round(float(dy_arr.min()), 3),
            "median": round(float(np.median(dy_arr)), 3),
            "max": round(float(dy_arr.max()), 3),
        }
        tile_entry["after"] = {
            "floating_houses": after_stats["floating_houses"],
            "med_fmin_minus_gmin_m": after_stats["med_fmin_minus_gmin_m"],
            "med_abs_fmin_minus_gmin_m": after_stats["med_abs_fmin_minus_gmin_m"],
            "med_abs_fmax_minus_gmax_m": after_stats["med_abs_fmax_minus_gmax_m"],
            "med_cmin_minus_gcenter_m": after_stats["med_cmin_minus_gcenter_m"],
        }
        tile_entry["validation"] = {
            "size_bytes": val_stats["size_bytes"],
            "triangles": val_stats["triangles"],
            "vertices": val_stats["vertices"],
            "nan_inf_count": val_stats["nan_inf_count"],
            "khr_materials_transmission": val_stats["khr_materials_transmission"],
            "sha256": val_stats["sha256"],
        }
        results.append(tile_entry)
        print(
            f"[{idx:02d}/{len(tile_paths)}] FIXED {p.name} | n={len(houses)} "
            f"| before_bay={before_stats['floating_houses']} -> after_bay={after_stats['floating_houses']} "
            f"| med(fmin-gmin): {before_stats['med_fmin_minus_gmin_m']:.2f}m -> {after_stats['med_fmin_minus_gmin_m']:.2f}m",
            flush=True,
        )

    elapsed_s = round(time.time() - t0, 2)
    report = {
        "task": "Nhóm 04 — Sửa nhà bay lơ lửng Vành Đai Tây (buildings_T_W*.glb)",
        "embed_depth_m": EMBED_DEPTH_M,
        "deviation_threshold_m": DEVIATION_THRESHOLD_M,
        "ground_sampling_mode": "min_at_footprint_base_and_center",
        "elapsed_seconds": elapsed_s,
        "summary": {
            "total_west_tiles_scanned": len(tile_paths),
            "tiles_reclamped": reclamped_count,
            "tiles_skipped_already_clamped": skipped_count,
            "total_houses_reclamped": total_houses_reclamped,
            "total_node_translations_found": total_node_translations,
            "total_floating_houses_before": total_floating_before,
            "total_floating_houses_after": total_floating_after,
            "all_validations_passed": all(
                t.get("validation", {}).get("nan_inf_count", 0) == 0 for t in results if t["status"] == "RECLAMPED"
            ),
        },
        "tiles": results,
    }
    if not verify_only:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nHOAN TAT trong {elapsed_s}s | Đã sửa {reclamped_count}/{len(tile_paths)} tiles ({total_houses_reclamped} nhà). Bao cao: {REPORT_PATH}", flush=True)
    else:
        print(f"\nVERIFY OK trong {elapsed_s}s | 100% ({skipped_count}/{len(tile_paths)}) tile vành đai Tây đạt chuẩn (-1.5m, 0 nhà bay, validate GLB PASS).", flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sửa và kiểm định nhà bay lơ lửng vành đai Tây.")
    parser.add_argument("--verify-only", action="store_true", help="Chỉ hậu kiểm toàn bộ 69 tile mà không ghi đè tệp hay báo cáo.")
    args = parser.parse_args()
    process_all_west_tiles(verify_only=args.verify_only)
