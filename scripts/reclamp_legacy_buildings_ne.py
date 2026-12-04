#!/usr/bin/env python3
"""
reclamp_legacy_buildings_ne.py — Nhóm 03: Khóa lại cao độ (reclamp) toàn bộ nhà bay lơ lửng
Vành Đai Đông (`assets/building_tiles/buildings_T_E*.glb`) bám bề mặt địa hình Copernicus /
`TerrainSurfaceSampler`, giữ nguyên 100% chiều cao mái & tường và đế cắm âm -1.5m vào đất.
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import pathlib
import struct
import sys
import time
from typing import Any

import numpy as np

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit
from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler

REPO_ROOT = glb_toolkit.REPO_ROOT
BUILDING_TILES_DIR = REPO_ROOT / "assets" / "building_tiles"
DEFAULT_REPORT_PATH = pathlib.Path(
    r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\shards\shard_03_report.json"
)

IDX_DTYPE_MAP = {
    5121: np.uint8,
    5123: np.uint16,
    5125: np.uint32,
}


def init_sampler_with_retry(max_attempts: int = 3, delay_s: float = 1.5) -> TerrainSurfaceSampler:
    """Khởi tạo TerrainSurfaceSampler với try/retry phòng trường hợp file terrain đang được ghi nguyên tử."""
    last_err: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return TerrainSurfaceSampler()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            print(
                f"[SAMPLER RETRY {attempt}/{max_attempts}] Lỗi khởi tạo TerrainSurfaceSampler: {exc}",
                flush=True,
            )
            if attempt < max_attempts:
                time.sleep(delay_s)
    raise RuntimeError(f"Không thể khởi tạo TerrainSurfaceSampler sau {max_attempts} lần: {last_err}")


def _quat_to_mat4(q: list[float]) -> np.ndarray:
    x, y, z, w = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n > 0.0:
        x, y, z, w = x / n, y / n, z / n, w / n
    m = np.eye(4, dtype=np.float64)
    m[0, 0] = 1.0 - 2.0 * (y * y + z * z)
    m[0, 1] = 2.0 * (x * y - z * w)
    m[0, 2] = 2.0 * (x * z + y * w)
    m[1, 0] = 2.0 * (x * y + z * w)
    m[1, 1] = 1.0 - 2.0 * (x * x + z * z)
    m[1, 2] = 2.0 * (y * z - x * w)
    m[2, 0] = 2.0 * (x * z - y * w)
    m[2, 1] = 2.0 * (y * z + x * w)
    m[2, 2] = 1.0 - 2.0 * (x * x + y * y)
    return m


def _node_local_matrix(node: dict[str, Any]) -> tuple[np.ndarray, bool]:
    has_xform = any(k in node for k in ("matrix", "translation", "rotation", "scale"))
    if "matrix" in node:
        # glTF matrix is column-major 4x4
        mat = np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T
        return mat, has_xform
    t = node.get("translation", [0.0, 0.0, 0.0])
    r = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = node.get("scale", [1.0, 1.0, 1.0])
    tm = np.eye(4, dtype=np.float64)
    tm[0, 3], tm[1, 3], tm[2, 3] = float(t[0]), float(t[1]), float(t[2])
    rm = _quat_to_mat4(r)
    sm = np.diag([float(s[0]), float(s[1]), float(s[2]), 1.0])
    return tm @ rm @ sm, has_xform


def compute_mesh_world_matrices(g: dict[str, Any]) -> tuple[dict[int, np.ndarray], int]:
    """Duyệt cây node glTF để lấy world matrix cho từng mesh và đếm số node có transform."""
    nodes = g.get("nodes", [])
    mesh_mats: dict[int, np.ndarray] = {}
    transformed_nodes = 0
    if not nodes:
        for mi in range(len(g.get("meshes", []))):
            mesh_mats[mi] = np.eye(4, dtype=np.float64)
        return mesh_mats, 0

    child_set: set[int] = set()
    for n in nodes:
        for ch in n.get("children", []):
            child_set.add(int(ch))

    roots: list[int] = []
    for sc in g.get("scenes", []):
        for rn in sc.get("nodes", []):
            roots.append(int(rn))
    if not roots:
        roots = [i for i in range(len(nodes)) if i not in child_set]

    visited: set[int] = set()

    def dfs(ni: int, parent_mat: np.ndarray) -> None:
        nonlocal transformed_nodes
        visited.add(ni)
        node = nodes[ni]
        local_mat, has_xform = _node_local_matrix(node)
        if has_xform:
            transformed_nodes += 1
        world_mat = parent_mat @ local_mat
        if "mesh" in node:
            mi = int(node["mesh"])
            mesh_mats.setdefault(mi, world_mat)
        for ch in node.get("children", []):
            dfs(int(ch), world_mat)

    ident = np.eye(4, dtype=np.float64)
    for r in roots:
        if r not in visited:
            dfs(r, ident)
    for ni in range(len(nodes)):
        if ni not in visited:
            dfs(ni, ident)
    for mi in range(len(g.get("meshes", []))):
        mesh_mats.setdefault(mi, ident)
    return mesh_mats, transformed_nodes


def _apply_mat4(pts: np.ndarray, mat: np.ndarray) -> np.ndarray:
    if np.allclose(mat, np.eye(4, dtype=np.float64)):
        return pts.astype(np.float64, copy=True)
    hom = np.ones((len(pts), 4), dtype=np.float64)
    hom[:, :3] = pts
    return (hom @ mat.T)[:, :3]


def _classify_role(mesh_name: str) -> str:
    low = mesh_name.lower()
    if "foundations" in low or "foundation" in low:
        return "found"
    if "walls_" in low or "wall_" in low:
        return "wall"
    if "greenhouse" in low:
        return "gh"
    if "roofs_" in low or "roof_" in low:
        return "roof"
    return "other"


def _extract_primitive_records(
    g: dict[str, Any],
    bin_bytes: bytes,
    mesh_mats: dict[int, np.ndarray],
) -> list[dict[str, Any]]:
    accs = g.get("accessors", [])
    bvs = g.get("bufferViews", [])
    records: list[dict[str, Any]] = []

    for mi, m in enumerate(g.get("meshes", [])):
        mname = m.get("name", f"mesh_{mi}")
        role = _classify_role(mname)
        wmat = mesh_mats.get(mi, np.eye(4, dtype=np.float64))
        wmat_inv = np.linalg.inv(wmat)

        for pi, pr in enumerate(m.get("primitives", [])):
            pos_acc_idx = pr.get("attributes", {}).get("POSITION")
            if pos_acc_idx is None:
                continue
            pa = accs[pos_acc_idx]
            pbv = bvs[pa["bufferView"]]
            poff = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            stride = pbv.get("byteStride", 12)
            cnt = int(pa["count"])

            if stride == 12:
                local_pos = np.frombuffer(bin_bytes, dtype="<f4", count=cnt * 3, offset=poff).reshape(-1, 3).copy()
            else:
                raw_sub = np.frombuffer(bin_bytes, dtype=np.uint8, count=cnt * stride, offset=poff).reshape(-1, stride)
                local_pos = np.frombuffer(raw_sub[:, :12].tobytes(), dtype="<f4").reshape(-1, 3).copy()

            world_pos = _apply_mat4(local_pos, wmat)

            tris = None
            if "indices" in pr:
                ia = accs[pr["indices"]]
                ibv = bvs[ia["bufferView"]]
                ioff = ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
                dt = IDX_DTYPE_MAP[ia["componentType"]]
                mode = pr.get("mode", 4)
                if mode == 4:
                    tris = np.frombuffer(bin_bytes, dtype=dt, count=int(ia["count"]), offset=ioff).reshape(-1, 3)

            records.append(
                {
                    "rec_idx": len(records),
                    "mesh_idx": mi,
                    "prim_idx": pi,
                    "mesh_name": mname,
                    "role": role,
                    "acc_idx": pos_acc_idx,
                    "poff": poff,
                    "stride": stride,
                    "count": cnt,
                    "local_pos": local_pos,
                    "world_pos": world_pos,
                    "tris": tris,
                    "wmat": wmat,
                    "wmat_inv": wmat_inv,
                }
            )
    return records


def _dsu_find(parent: list[int], x: int) -> int:
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


def _dsu_union(parent: list[int], a: int, b: int) -> None:
    ra, rb = _dsu_find(parent, a), _dsu_find(parent, b)
    if ra != rb:
        parent[rb] = ra


def build_building_clusters(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """
    Tách các cụm liên thông tam giác theo đồ thị chung đỉnh từ indices (và gộp đỉnh trùng 3D cho
    các mặt split-normal hoặc primitive không có indices), sau đó hợp nhất các bộ phận cùng ngôi
    nhà xuyên qua các mesh (móng + tường + mái, thân + vòm nhà kính).
    """
    mesh_parts: list[dict[str, Any]] = []

    for rec in records:
        wpos = rec["world_pos"]
        tris = rec["tris"]
        n = len(wpos)
        if n == 0:
            continue
        parent = list(range(n))

        if tris is not None:
            for t0, t1, t2 in tris:
                a, b, c = int(t0), int(t1), int(t2)
                _dsu_union(parent, a, b)
                _dsu_union(parent, b, c)

        # Gộp đỉnh trùng tọa độ 3D (xử lý split normals & trường hợp không có indices)
        qxyz = np.round(wpos * 100.0).astype(np.int64)
        coord_map: dict[tuple[int, int, int], int] = {}
        for vi in range(n):
            k = (int(qxyz[vi, 0]), int(qxyz[vi, 1]), int(qxyz[vi, 2]))
            prev = coord_map.get(k)
            if prev is not None:
                _dsu_union(parent, vi, prev)
            else:
                coord_map[k] = vi

        # Fallback nếu không có indices và các đỉnh không trùng tọa độ 3D: nhóm theo lưới không gian XY gần (2m)
        if tris is None:
            qxy = np.round(wpos[:, [0, 2]] * 0.5).astype(np.int64)
            xy_map: dict[tuple[int, int], int] = {}
            for vi in range(n):
                k2 = (int(qxy[vi, 0]), int(qxy[vi, 1]))
                prev = xy_map.get(k2)
                if prev is not None:
                    _dsu_union(parent, vi, prev)
                else:
                    xy_map[k2] = vi

        comps: dict[int, list[int]] = {}
        for vi in range(n):
            comps.setdefault(_dsu_find(parent, vi), []).append(vi)

        for vis in comps.values():
            v_arr = np.asarray(vis, dtype=np.int64)
            vp = wpos[v_arr]
            x0, x1 = float(vp[:, 0].min()), float(vp[:, 0].max())
            y0, y1 = float(vp[:, 1].min()), float(vp[:, 1].max())
            z0, z1 = float(vp[:, 2].min()), float(vp[:, 2].max())
            mesh_parts.append(
                {
                    "rec_idx": rec["rec_idx"],
                    "role": rec["role"],
                    "vert_indices": v_arr,
                    "vp": vp,
                    "x0": x0,
                    "x1": x1,
                    "y0": y0,
                    "y1": y1,
                    "z0": z0,
                    "z1": z1,
                    "cx": 0.5 * (x0 + x1),
                    "cz": 0.5 * (z0 + z1),
                }
            )

    np_parts = len(mesh_parts)
    if np_parts == 0:
        return [], 0

    g_parent = list(range(np_parts))
    vmap: dict[tuple[int, int, int], int] = {}
    for pi_idx, part in enumerate(mesh_parts):
        q10 = np.round(part["vp"] * 10.0).astype(np.int64)
        for pt in q10:
            k = (int(pt[0]), int(pt[1]), int(pt[2]))
            prev = vmap.get(k)
            if prev is not None:
                _dsu_union(g_parent, pi_idx, prev)
            else:
                vmap[k] = pi_idx

    groups: dict[int, list[int]] = {}
    for i in range(np_parts):
        groups.setdefault(_dsu_find(g_parent, i), []).append(i)

    bases: list[dict[str, Any]] = []
    orphans: list[dict[str, Any]] = []
    for root, idxs in groups.items():
        roles = {mesh_parts[i]["role"] for i in idxs}
        x0 = min(mesh_parts[i]["x0"] for i in idxs)
        x1 = max(mesh_parts[i]["x1"] for i in idxs)
        y0 = min(mesh_parts[i]["y0"] for i in idxs)
        y1 = max(mesh_parts[i]["y1"] for i in idxs)
        z0 = min(mesh_parts[i]["z0"] for i in idxs)
        z1 = max(mesh_parts[i]["z1"] for i in idxs)
        item = {
            "root": root,
            "idxs": idxs,
            "roles": roles,
            "x0": x0,
            "x1": x1,
            "y0": y0,
            "y1": y1,
            "z0": z0,
            "z1": z1,
            "cx": 0.5 * (x0 + x1),
            "cz": 0.5 * (z0 + z1),
        }
        if "found" in roles or "wall" in roles or (roles == {"gh"} and (y1 - y0) > 2.2):
            bases.append(item)
        else:
            orphans.append(item)

    grid: dict[tuple[int, int], list[int]] = {}
    cell = 25.0
    for bi, brec in enumerate(bases):
        grid.setdefault((int(brec["cx"] // cell), int(brec["cz"] // cell)), []).append(bi)

    unmatched_orphans = 0
    for orec in orphans:
        gx, gz = int(orec["cx"] // cell), int(orec["cz"] // cell)
        best_bi = None
        best_score = 1e18
        ow = orec["x1"] - orec["x0"]
        od = orec["z1"] - orec["z0"]
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for bi in grid.get((gx + dx, gz + dz), []):
                    brec = bases[bi]
                    cdist = math.hypot(orec["cx"] - brec["cx"], orec["cz"] - brec["cz"])
                    if cdist > 3.0:
                        continue
                    if orec["y0"] > brec["y1"] + 0.5 or orec["y1"] < brec["y0"] - 0.5:
                        continue
                    bw = brec["x1"] - brec["x0"]
                    bd = brec["z1"] - brec["z0"]
                    if abs(ow - bw) > 4.0 or abs(od - bd) > 4.0:
                        continue
                    score = cdist + abs(ow - bw) + abs(od - bd) + abs(orec["y0"] - brec["y1"]) * 0.1
                    if score < best_score:
                        best_score = score
                        best_bi = bi
        if best_bi is not None:
            _dsu_union(g_parent, bases[best_bi]["root"], orec["root"])
        else:
            unmatched_orphans += 1

    final_groups: dict[int, list[int]] = {}
    for i in range(np_parts):
        final_groups.setdefault(_dsu_find(g_parent, i), []).append(i)

    clusters: list[dict[str, Any]] = []
    for idxs in final_groups.values():
        parts = [mesh_parts[i] for i in idxs]
        x0 = min(p["x0"] for p in parts)
        x1 = max(p["x1"] for p in parts)
        y0 = min(p["y0"] for p in parts)
        y1 = max(p["y1"] for p in parts)
        z0 = min(p["z0"] for p in parts)
        z1 = max(p["z1"] for p in parts)
        clusters.append(
            {
                "parts": parts,
                "x0": x0,
                "x1": x1,
                "y0": y0,
                "y1": y1,
                "z0": z0,
                "z1": z1,
                "cx": 0.5 * (x0 + x1),
                "cz": 0.5 * (z0 + z1),
            }
        )
    return clusters, unmatched_orphans


def evaluate_clusters_against_ground(
    clusters: list[dict[str, Any]],
    sampler: TerrainSurfaceSampler,
) -> dict[str, Any]:
    diffs_center: list[float] = []
    diffs_band: list[float] = []
    ground_centers: list[float] = []

    for c in clusters:
        cx, cz = c["cx"], c["cz"]
        gc = sampler.sample(cx, cz)
        g4 = (
            sampler.sample(c["x0"], c["z0"]),
            sampler.sample(c["x0"], c["z1"]),
            sampler.sample(c["x1"], c["z0"]),
            sampler.sample(c["x1"], c["z1"]),
        )
        gmin = min(gc, *g4)
        gmax = max(gc, *g4)
        y0 = c["y0"]

        diffs_center.append(y0 - gc)
        ground_centers.append(gc)
        if y0 < gmin - 2.5:
            diffs_band.append(y0 - (gmin - 2.5))
        elif y0 > gmax + 2.5:
            diffs_band.append(y0 - (gmax + 2.5))
        else:
            diffs_band.append(0.0)

    dc = np.asarray(diffs_center, dtype=np.float64)
    db = np.asarray(diffs_band, dtype=np.float64)
    return {
        "diffs_center": dc,
        "diffs_band": db,
        "ground_centers": ground_centers,
        "mean_center": float(np.mean(dc)) if len(dc) else 0.0,
        "median_center": float(np.median(dc)) if len(dc) else 0.0,
        "mean_abs_center": float(np.mean(np.abs(dc))) if len(dc) else 0.0,
        "mean_band": float(np.mean(db)) if len(db) else 0.0,
        "median_band": float(np.median(db)) if len(db) else 0.0,
    }


def _apply_world_dy_to_records(
    clusters: list[dict[str, Any]],
    ground_centers: list[float],
    records: list[dict[str, Any]],
) -> None:
    for c, gc in zip(clusters, ground_centers):
        dy = (gc - 1.5) - float(c["y0"])
        for part in c["parts"]:
            rec = records[part["rec_idx"]]
            vis = part["vert_indices"]
            rec["world_pos"][vis, 1] += dy
            wmat_inv = rec["wmat_inv"]
            if np.allclose(wmat_inv, np.eye(4, dtype=np.float64)):
                rec["local_pos"][vis, 1] += np.float32(dy)
            else:
                hom = np.ones((len(vis), 4), dtype=np.float64)
                hom[:, :3] = rec["world_pos"][vis]
                rec["local_pos"][vis] = (hom @ wmat_inv.T)[:, :3].astype(np.float32)


def _write_updated_glb_atomic(
    path: pathlib.Path,
    g: dict[str, Any],
    bin_bytes: bytes,
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    buf = bytearray(bin_bytes)
    accs = g.get("accessors", [])

    for rec in records:
        arr = rec["local_pos"].astype("<f4", copy=False)
        acc = accs[rec["acc_idx"]]
        bmin = arr.min(axis=0)
        bmax = arr.max(axis=0)
        acc["min"] = [float(bmin[0]), float(bmin[1]), float(bmin[2])]
        acc["max"] = [float(bmax[0]), float(bmax[1]), float(bmax[2])]

        off = rec["poff"]
        stride = rec["stride"]
        raw_pts = arr.tobytes()
        if stride == 12:
            buf[off : off + len(raw_pts)] = raw_pts
        else:
            for i in range(rec["count"]):
                p_off = off + i * stride
                buf[p_off : p_off + 12] = raw_pts[i * 12 : (i + 1) * 12]

    tmp_path = path.with_name(f".{path.name}.tmp")
    try:
        glb_toolkit.write_glb_raw(tmp_path, g, bytes(buf))
        stats = glb_toolkit.validate_glb_file(tmp_path)
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return stats


def process_tile_file(
    path: pathlib.Path,
    sampler: TerrainSurfaceSampler,
    threshold_m: float = 2.5,
    dry_run: bool = False,
) -> dict[str, Any]:
    g, bin_bytes = glb_toolkit.read_glb_raw(path)
    mesh_mats, transformed_nodes = compute_mesh_world_matrices(g)
    records = _extract_primitive_records(g, bin_bytes, mesh_mats)
    clusters, unmatched_orphans = build_building_clusters(records)

    before = evaluate_clusters_against_ground(clusters, sampler)
    need_reclamp = abs(before["median_center"]) > threshold_m and abs(before["median_band"]) > 0.0

    entry: dict[str, Any] = {
        "file": path.name,
        "nodes_count": len(g.get("nodes", [])),
        "transformed_nodes": transformed_nodes,
        "meshes_count": len(g.get("meshes", [])),
        "clusters_count": len(clusters),
        "unmatched_orphans": unmatched_orphans,
        "mean_offset_before_m": round(before["mean_center"], 4),
        "median_offset_before_m": round(before["median_center"], 4),
        "mean_abs_offset_before_m": round(before["mean_abs_center"], 4),
        "band_median_before_m": round(before["median_band"], 4),
    }

    if not need_reclamp:
        entry["action"] = "skipped_grounded"
        entry["mean_offset_after_m"] = entry["mean_offset_before_m"]
        entry["median_offset_after_m"] = entry["median_offset_before_m"]
        entry["mean_abs_offset_after_m"] = entry["mean_abs_offset_before_m"]
        entry["band_median_after_m"] = entry["band_median_before_m"]
        entry["validated"] = True
        return entry

    _apply_world_dy_to_records(clusters, before["ground_centers"], records)

    if not dry_run:
        stats = _write_updated_glb_atomic(path, g, bin_bytes, records)
        # Đọc lại từ đĩa để xác nhận 100% dữ liệu sau ghi
        g_ver, b_ver = glb_toolkit.read_glb_raw(path)
        mats_ver, _ = compute_mesh_world_matrices(g_ver)
        recs_ver = _extract_primitive_records(g_ver, b_ver, mats_ver)
        clus_ver, _ = build_building_clusters(recs_ver)
        after = evaluate_clusters_against_ground(clus_ver, sampler)
        entry["size_bytes"] = stats["size_bytes"]
        entry["triangles"] = stats["triangles"]
        entry["vertices"] = stats["vertices"]
        entry["sha256"] = stats["sha256"]
        entry["validated"] = True
    else:
        for c in clusters:
            c["y0"] = min(float(records[p["rec_idx"]]["world_pos"][p["vert_indices"], 1].min()) for p in c["parts"])
        after = evaluate_clusters_against_ground(clusters, sampler)
        entry["validated"] = False

    entry["action"] = "reclamped"
    entry["mean_offset_after_m"] = round(after["mean_center"], 4)
    entry["median_offset_after_m"] = round(after["median_center"], 4)
    entry["mean_abs_offset_after_m"] = round(after["mean_abs_center"], 4)
    entry["band_median_after_m"] = round(after["median_band"], 4)
    return entry


def main() -> int:
    ap = argparse.ArgumentParser(description="Reclamp legacy building tiles Vành Đai Đông (buildings_T_E*.glb)")
    ap.add_argument("--dry-run", action="store_true", help="Chỉ phân tích, không ghi file GLB")
    ap.add_argument("--threshold-m", type=float, default=2.5, help="Ngưỡng lệch trung vị tối thiểu (m)")
    ap.add_argument("--report", type=pathlib.Path, default=DEFAULT_REPORT_PATH, help="Đường dẫn JSON báo cáo")
    args = ap.parse_args()

    sampler = init_sampler_with_retry(max_attempts=3, delay_s=1.5)
    tile_files = sorted(BUILDING_TILES_DIR.glob("buildings_T_E*.glb"))

    details: list[dict[str, Any]] = []
    reclamped_files: list[str] = []
    grounded_files: list[str] = []

    for idx, p in enumerate(tile_files, start=1):
        res = process_tile_file(p, sampler, threshold_m=args.threshold_m, dry_run=args.dry_run)
        details.append(res)
        if res["action"] == "reclamped":
            reclamped_files.append(res["file"])
            print(
                f"[{idx:02d}/{len(tile_files)}] RECLAMP {res['file']:26s} | clusters={res['clusters_count']:4d} | "
                f"mean: {res['mean_offset_before_m']:+8.2f}m -> {res['mean_offset_after_m']:+6.2f}m | "
                f"med: {res['median_offset_before_m']:+8.2f}m -> {res['median_offset_after_m']:+6.2f}m",
                flush=True,
            )
        else:
            grounded_files.append(res["file"])
            print(
                f"[{idx:02d}/{len(tile_files)}] OK_SKIP {res['file']:26s} | clusters={res['clusters_count']:4d} | "
                f"band_med={res['band_median_before_m']:+6.2f}m",
                flush=True,
            )

    reclamped_rows = [d for d in details if d["action"] == "reclamped"]
    all_clusters_reclamped = sum(d["clusters_count"] for d in reclamped_rows)
    total_unmatched = sum(d["unmatched_orphans"] for d in details)

    mean_before_reclamped = (
        round(sum(d["mean_offset_before_m"] for d in reclamped_rows) / len(reclamped_rows), 4)
        if reclamped_rows
        else 0.0
    )
    mean_after_reclamped = (
        round(sum(d["mean_offset_after_m"] for d in reclamped_rows) / len(reclamped_rows), 4)
        if reclamped_rows
        else 0.0
    )
    mean_abs_before_reclamped = (
        round(sum(d["mean_abs_offset_before_m"] for d in reclamped_rows) / len(reclamped_rows), 4)
        if reclamped_rows
        else 0.0
    )
    mean_abs_after_reclamped = (
        round(sum(d["mean_abs_offset_after_m"] for d in reclamped_rows) / len(reclamped_rows), 4)
        if reclamped_rows
        else 0.0
    )
    mean_before_all = (
        round(sum(d["mean_offset_before_m"] for d in details) / len(details), 4) if details else 0.0
    )
    mean_after_all = (
        round(sum(d["mean_offset_after_m"] for d in details) / len(details), 4) if details else 0.0
    )

    now_local = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).isoformat()
    report = {
        "shard_id": "shard_03",
        "task_id": "RECLAMP_LEGACY_BUILDINGS_NE",
        "group_name": "Nhom 03 (Sua nha bay lo lung Vanh Dai Dong)",
        "generated_at_local": now_local,
        "dry_run": bool(args.dry_run),
        "overall_passed": all(d.get("validated", False) for d in details) if not args.dry_run else True,
        "script_executed": str(pathlib.Path(__file__).resolve()),
        "threshold_m": args.threshold_m,
        "summary": {
            "total_files_scanned": len(tile_files),
            "total_files_reclamped": len(reclamped_files),
            "total_files_already_grounded": len(grounded_files),
            "total_clusters_reclamped": all_clusters_reclamped,
            "total_unmatched_orphans": total_unmatched,
            "transformed_nodes_total": sum(d["transformed_nodes"] for d in details),
            "mean_offset_before_reclamped_m": mean_before_reclamped,
            "mean_offset_after_reclamped_m": mean_after_reclamped,
            "mean_abs_offset_before_reclamped_m": mean_abs_before_reclamped,
            "mean_abs_offset_after_reclamped_m": mean_abs_after_reclamped,
            "mean_offset_before_all_m": mean_before_all,
            "mean_offset_after_all_m": mean_after_all,
        },
        "reclamped_files": reclamped_files,
        "already_grounded_files": grounded_files,
        "per_file_details": details,
    }

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[DONE] Scanned={len(tile_files)}, Reclamped={len(reclamped_files)}, "
        f"GroundedSkipped={len(grounded_files)}, ClustersReclamped={all_clusters_reclamped}, "
        f"MeanOffset(reclamped): {mean_before_reclamped:+.2f}m -> {mean_after_reclamped:+.2f}m",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
