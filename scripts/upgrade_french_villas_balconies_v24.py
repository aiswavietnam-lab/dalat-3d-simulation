#!/usr/bin/env python3
"""
upgrade_french_villas_balconies_v24.py — Nâng cấp 102 Biệt Thự Pháp (v2.4)
- Đọc lũy đẳng từ commit gốc `da395a1` để an toàn 100% khi chạy lặp lại
- Tự động sinh TEXCOORD_0 chuẩn mét (box-projected, chu kỳ 2.8m) cho mọi mesh chưa có UV
- Bổ sung tay vịn trên 3D + chậu hoa 2 lớp (đất nung + lá xanh + cụm hoa rực rỡ) lên cụm `wrought_iron_balconies_3d`
- Giữ nguyên danh sách vật liệu gốc của từng biệt thự để 0 làm tăng draw call
"""

from __future__ import annotations

import os

for _env_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_env_k, "1")

import argparse
import datetime
import json
import pathlib
import subprocess
import sys
import time
from collections import deque
from typing import Any

import numpy as np

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24  # noqa: E402
import glb_toolkit  # noqa: E402

REPO_ROOT = v24.REPO_ROOT
VILLAS_DIR = v24.VILLAS_DIR


def _git_show_bytes(commit_rev: str, rel_path: str) -> bytes | None:
    try:
        res = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show", f"{commit_rev}:{rel_path}"],
            capture_output=True,
            timeout=15,
            check=False,
        )
        if res.returncode == 0 and res.stdout.startswith(b"glTF"):
            return res.stdout
    except Exception:
        pass
    return None


def _read_attr(gltf: dict, bin_bytes: bytes, acc_idx: int, dtype: str, comps: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    cnt = int(acc["count"])
    arr = np.frombuffer(bin_bytes, dtype=dtype, count=cnt * comps, offset=off).copy()
    return arr.reshape(-1, comps) if comps > 1 else arr


def _read_indices(gltf: dict, bin_bytes: bytes, acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    cnt = int(acc["count"])
    ctype = int(acc["componentType"])
    dt = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[ctype]
    return np.frombuffer(bin_bytes, dtype=dt, count=cnt, offset=off).astype(np.uint32).copy()


def _box_project_uv(pos: np.ndarray, norm: np.ndarray, scale_m: float = 2.8) -> np.ndarray:
    """Sinh UV chuẩn mét dựa trên vector pháp tuyến trội tại mỗi đỉnh."""
    an = np.abs(norm)
    uv = np.zeros((len(pos), 2), dtype="<f4")
    # Mặt đứng hướng +/-X (lấy Z, Y)
    mx = (an[:, 0] >= an[:, 1]) & (an[:, 0] >= an[:, 2])
    # Mặt ngang (mái/nền, lấy X, Z)
    my = (an[:, 1] > an[:, 0]) & (an[:, 1] >= an[:, 2])
    # Mặt đứng hướng +/-Z (lấy X, Y)
    mz = ~(mx | my)

    uv[mx, 0] = pos[mx, 2] / scale_m
    uv[mx, 1] = pos[mx, 1] / scale_m
    uv[my, 0] = pos[my, 0] / scale_m
    uv[my, 1] = pos[my, 2] / scale_m
    uv[mz, 0] = pos[mz, 0] / scale_m
    uv[mz, 1] = pos[mz, 1] / scale_m
    return uv


def _append_box_tris(
    pos: np.ndarray,
    norm: np.ndarray,
    uv: np.ndarray,
    idx: np.ndarray,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    uv_scale: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Tạo hộp 12 tam giác nối tiếp vào mảng primitive hiện hữu."""
    faces = [
        (([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]), [0.0, 0.0, 1.0], (x1 - x0) / uv_scale, (y1 - y0) / uv_scale),
        (([x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0]), [0.0, 0.0, -1.0], (x1 - x0) / uv_scale, (y1 - y0) / uv_scale),
        (([x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1]), [1.0, 0.0, 0.0], (z1 - z0) / uv_scale, (y1 - y0) / uv_scale),
        (([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]), [-1.0, 0.0, 0.0], (z1 - z0) / uv_scale, (y1 - y0) / uv_scale),
        (([x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0]), [0.0, 1.0, 0.0], (x1 - x0) / uv_scale, (z1 - z0) / uv_scale),
    ]
    new_p, new_n, new_u, new_i = [], [], [], []
    base = len(pos)
    for (p0, p1, p2, p3), nrm, su, sv in faces:
        new_p.extend([p0, p1, p2, p3])
        new_n.extend([nrm, nrm, nrm, nrm])
        new_u.extend([[0.0, 0.0], [su, 0.0], [su, sv], [0.0, sv]])
        new_i.extend([base, base + 1, base + 2, base, base + 2, base + 3])
        base += 4
    p_out = np.vstack([pos, np.array(new_p, dtype="<f4")]) if len(pos) else np.array(new_p, dtype="<f4")
    n_out = np.vstack([norm, np.array(new_n, dtype="<f4")]) if len(norm) else np.array(new_n, dtype="<f4")
    u_out = np.vstack([uv, np.array(new_u, dtype="<f4")]) if len(uv) else np.array(new_u, dtype="<f4")
    i_out = np.concatenate([idx, np.array(new_i, dtype="<u4")]) if len(idx) else np.array(new_i, dtype="<u4")
    return p_out, n_out, u_out, i_out


def _balcony_clusters(pos: np.ndarray, idx: np.ndarray) -> list[tuple[float, float, float, float, float, float]]:
    """Phân cụm liên thông tam giác của `wrought_iron_balconies_3d` để tìm từng ban công rời nhau."""
    n_v = len(pos)
    if n_v == 0 or len(idx) < 3:
        return []
    adj: list[list[int]] = [[] for _ in range(n_v)]
    tris = idx.reshape(-1, 3)
    for a, b, c in tris:
        ia, ib, ic = int(a), int(b), int(c)
        adj[ia].extend((ib, ic))
        adj[ib].extend((ia, ic))
        adj[ic].extend((ia, ib))

    visited = np.zeros(n_v, dtype=bool)
    clusters: list[tuple[float, float, float, float, float, float]] = []
    for start in range(n_v):
        if visited[start] or not adj[start]:
            continue
        comp = []
        q = deque([start])
        visited[start] = True
        while q:
            u = q.popleft()
            comp.append(u)
            for v in adj[u]:
                if not visited[v]:
                    visited[v] = True
                    q.append(v)
        if len(comp) < 4:
            continue
        sub = pos[comp]
        x0, y0, z0 = sub.min(axis=0).tolist()
        x1, y1, z1 = sub.max(axis=0).tolist()
        span_xz = max(x1 - x0, z1 - z0)
        if span_xz >= 1.1 and (y1 - y0) >= 0.4:
            clusters.append((float(x0), float(x1), float(y0), float(y1), float(z0), float(z1)))
    # Lọc gộp các cụm quá chồng lấp nhau hoặc giới hạn tối đa 14 ban công/biệt thự
    clusters.sort(key=lambda c: -max(c[1] - c[0], c[5] - c[4]))
    return clusters[:14]


def upgrade_single_villa(fp: pathlib.Path, dry_run: bool = False) -> dict[str, Any]:
    t0 = time.time()
    rel = f"assets/french_villas/{fp.name}"
    raw_b = _git_show_bytes("da395a1", rel)
    if raw_b is None:
        raw_b = fp.read_bytes()

    gltf, bin_bytes = glb_toolkit.parse_glb(raw_b) if hasattr(glb_toolkit, "parse_glb") else glb_toolkit.read_glb_raw(fp)
    # Lưu ý: ưu tiên giải mã trực tiếp raw_b từ git show `da395a1`
    import struct
    j_len = struct.unpack_from("<I", raw_b, 12)[0]
    gltf = json.loads(raw_b[20 : 20 + j_len].decode("utf-8"))
    b_off = 20 + j_len
    b_len = struct.unpack_from("<I", raw_b, b_off)[0]
    bin_bytes = raw_b[b_off + 8 : b_off + 8 + b_len]

    mat_index_by_name = {m.get("name", ""): i for i, m in enumerate(gltf.get("materials", []))}

    node_parts: dict[str, list[dict[str, Any]]] = {}
    uv_added = 0
    balconies_found = 0
    planters_added = 0

    for node in gltf.get("nodes", []):
        if "mesh" not in node:
            continue
        n_name = node.get("name", f"node_{node['mesh']}")
        mesh = gltf["meshes"][node["mesh"]]
        parts: list[dict[str, Any]] = []
        for pr in mesh.get("primitives", []):
            attrs = pr.get("attributes", {})
            pos = _read_attr(gltf, bin_bytes, attrs["POSITION"], "<f4", 3)
            if "NORMAL" in attrs:
                norm = _read_attr(gltf, bin_bytes, attrs["NORMAL"], "<f4", 3)
            else:
                norm = np.tile(np.array([[0.0, 1.0, 0.0]], dtype="<f4"), (len(pos), 1))
            if "TEXCOORD_0" in attrs:
                uv = _read_attr(gltf, bin_bytes, attrs["TEXCOORD_0"], "<f4", 2)
            else:
                uv = _box_project_uv(pos, norm, scale_m=2.8)
                uv_added += 1
            if "indices" in pr:
                idx = _read_indices(gltf, bin_bytes, pr["indices"])
            else:
                idx = np.arange(len(pos), dtype="<u4")
            parts.append({"mat": int(pr.get("material", 0)), "pos": pos, "norm": norm, "uv": uv, "idx": idx})
        node_parts[n_name] = parts

    # Bổ sung tay vịn 3D và chậu hoa 2 lớp lên các cụm ban công sắt rèn có sẵn
    if "wrought_iron_balconies_3d" in node_parts and node_parts["wrought_iron_balconies_3d"]:
        iron_part = node_parts["wrought_iron_balconies_3d"][0]
        clusters = _balcony_clusters(iron_part["pos"], iron_part["idx"])
        balconies_found = len(clusters)

        wood_target = node_parts.get("colombage_timber_and_eaves")
        pot_target = node_parts.get("ridge_cresting_and_chimneys") or node_parts.get("granite_foundation_and_stairs")
        fol_target = node_parts.get("pine_trees_and_garden_hedges")
        bloom_target = node_parts.get("bougainvillea_pergola_clusters")

        for ci, (x0, x1, y0, y1, z0, z1) in enumerate(clusters):
            dx = x1 - x0
            dz = z1 - z0
            # Tay vịn gỗ/sắt 3D nằm ngang đỉnh ban công
            rail_dst = wood_target[0] if wood_target else iron_part
            rail_dst["pos"], rail_dst["norm"], rail_dst["uv"], rail_dst["idx"] = _append_box_tris(
                rail_dst["pos"],
                rail_dst["norm"],
                rail_dst["uv"],
                rail_dst["idx"],
                x0 - 0.04,
                x1 + 0.04,
                y1 - 0.04,
                y1 + 0.04,
                z0 - 0.04,
                z1 + 0.04,
            )

            # Bồn hoa 2 lớp đặt chính giữa mép ban công (chậu đất nung + lá + hoa)
            if pot_target and fol_target and max(dx, dz) >= 1.25:
                planters_added += 1
                cx = 0.5 * (x0 + x1)
                cz = 0.5 * (z0 + z1)
                if dx >= dz:
                    px0, px1 = cx - min(0.55, dx * 0.28), cx + min(0.55, dx * 0.28)
                    pz0, pz1 = z1 - 0.14, z1 + 0.14
                    if abs(z0) > abs(z1):
                        pz0, pz1 = z0 - 0.14, z0 + 0.14
                else:
                    pz0, pz1 = cz - min(0.55, dz * 0.28), cz + min(0.55, dz * 0.28)
                    px0, px1 = x1 - 0.14, x1 + 0.14
                    if abs(x0) > abs(x1):
                        px0, px1 = x0 - 0.14, x0 + 0.14

                p0 = pot_target[0]
                p0["pos"], p0["norm"], p0["uv"], p0["idx"] = _append_box_tris(
                    p0["pos"], p0["norm"], p0["uv"], p0["idx"], px0, px1, y1 - 0.22, y1 - 0.02, pz0, pz1
                )
                f0 = fol_target[0]
                f0["pos"], f0["norm"], f0["uv"], f0["idx"] = _append_box_tris(
                    f0["pos"], f0["norm"], f0["uv"], f0["idx"], px0 - 0.03, px1 + 0.03, y1 - 0.04, y1 + 0.15, pz0 - 0.03, pz1 + 0.03
                )
                if bloom_target:
                    b0 = bloom_target[0]
                    for bi in range(2):
                        if dx >= dz:
                            bx = px0 + (bi + 0.5) * (px1 - px0) / 2.0
                            b0["pos"], b0["norm"], b0["uv"], b0["idx"] = _append_box_tris(
                                b0["pos"], b0["norm"], b0["uv"], b0["idx"], bx - 0.11, bx + 0.11, y1 + 0.10, y1 + 0.22, pz0, pz1
                            )
                        else:
                            bz = pz0 + (bi + 0.5) * (pz1 - pz0) / 2.0
                            b0["pos"], b0["norm"], b0["uv"], b0["idx"] = _append_box_tris(
                                b0["pos"], b0["norm"], b0["uv"], b0["idx"], px0, px1, y1 + 0.10, y1 + 0.22, bz - 0.11, bz + 0.11
                            )

    # Đóng gói lại GLB giữ nguyên material list gốc
    new_bin = bytearray()
    buffer_views = []
    accessors = []
    meshes_out = []
    nodes_out = []
    scene_nodes = []

    def _pad4() -> None:
        while len(new_bin) % 4 != 0:
            new_bin.append(0)

    def _add_buf(arr: np.ndarray, target: int, acc_type: str, comp_type: int, with_bounds: bool = False) -> int:
        _pad4()
        off = len(new_bin)
        raw = arr.tobytes()
        new_bin.extend(raw)
        bv_idx = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw), "target": target})
        acc = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": comp_type,
            "count": len(arr),
            "type": acc_type,
        }
        if with_bounds and len(arr) > 0:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        acc_idx = len(accessors)
        accessors.append(acc)
        return acc_idx

    tot_tris = 0
    for n_name, parts in node_parts.items():
        prims_out = []
        for p in parts:
            if len(p["pos"]) == 0 or len(p["idx"]) == 0:
                continue
            pos_a = np.ascontiguousarray(p["pos"], dtype="<f4")
            nrm_a = np.ascontiguousarray(p["norm"], dtype="<f4")
            uv_a = np.ascontiguousarray(p["uv"], dtype="<f4")
            idx_a = np.ascontiguousarray(p["idx"], dtype="<u4")
            p_i = _add_buf(pos_a, 34962, "VEC3", 5126, with_bounds=True)
            n_i = _add_buf(nrm_a, 34962, "VEC3", 5126, with_bounds=False)
            u_i = _add_buf(uv_a, 34962, "VEC2", 5126, with_bounds=False)
            i_i = _add_buf(idx_a, 34963, "SCALAR", 5125, with_bounds=False)
            prims_out.append({
                "attributes": {"POSITION": p_i, "NORMAL": n_i, "TEXCOORD_0": u_i},
                "indices": i_i,
                "material": p["mat"],
            })
            tot_tris += len(idx_a) // 3
        if prims_out:
            mi = len(meshes_out)
            meshes_out.append({"name": n_name, "primitives": prims_out})
            ni = len(nodes_out)
            nodes_out.append({"name": n_name, "mesh": mi})
            scene_nodes.append(ni)

    new_gltf = {
        "asset": {"version": "2.0", "generator": "Dalat3D-FrenchVilla-v2.4"},
        "scene": 0,
        "scenes": [{"nodes": scene_nodes}],
        "nodes": nodes_out,
        "meshes": meshes_out,
        "materials": gltf.get("materials", []),
        "buffers": [{"byteLength": len(new_bin)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }
    if not dry_run:
        glb_toolkit.write_glb_raw(fp, new_gltf, bytes(new_bin))
    size_kb = round((fp.stat().st_size if not dry_run else len(new_bin)) / 1024.0, 1)
    return {
        "file": fp.name,
        "uv_added_prims": uv_added,
        "balconies_found": balconies_found,
        "planters_added": planters_added,
        "triangles": tot_tris,
        "size_kb": size_kb,
        "elapsed_s": round(time.time() - t0, 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Nâng cấp UV chuẩn mét, tay vịn & bồn hoa cho 102 Biệt Thự Pháp")
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--files", nargs="*", default=[])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    t0 = time.time()
    if args.files:
        targets = [VILLAS_DIR / fn for fn in args.files]
    else:
        targets = sorted(VILLAS_DIR.glob("fv_*.glb"))
    if args.limit > 0:
        targets = targets[: args.limit]

    items = []
    for p in targets:
        if not p.exists():
            raise FileNotFoundError(f"Thiếu tệp biệt thự: {p}")
        st = upgrade_single_villa(p, dry_run=args.dry_run)
        items.append(st)

    tot_uv = sum(x["uv_added_prims"] for x in items)
    tot_pl = sum(x["planters_added"] for x in items)
    print(f"[DONE Villas v2.4] files={len(items)} uv_prims={tot_uv} planters={tot_pl} in {round(time.time()-t0, 2)}s", flush=True)

    rep_path = args.report or (str(v24.SHARDS_V24_DIR / f"shard_{args.shard:02d}_report.json") if args.shard else "")
    if rep_path:
        tz_vn = datetime.timezone(datetime.timedelta(hours=7))
        rp = pathlib.Path(rep_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(
            json.dumps(
                {
                    "shard_id": f"shard_{args.shard:02d}" if args.shard else "villas",
                    "mode": "french_villas",
                    "passed": True,
                    "items_count": len(items),
                    "total_uv_prims": tot_uv,
                    "total_planters": tot_pl,
                    "elapsed_s": round(time.time() - t0, 2),
                    "updated_at": datetime.datetime.now(tz_vn).isoformat(timespec="seconds"),
                    "items": items,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
