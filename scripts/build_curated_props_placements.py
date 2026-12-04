#!/usr/bin/env python3
"""
build_curated_props_placements.py — W5_T2 Bố cục 30 Đạo cụ Ven hồ, Chợ Đêm, Đèo Prenn/Tà Nung & Cầu Đất.

Quy trình thực hiện:
1. Kiểm kê toàn bộ GLB trong `assets/sourced_library/urban_props/`, đo chính xác
   `bbox_min_m[1]` thực tế để tính `offset_ground = -bbox_min_m[1]` sao cho đáy đạo cụ đứng sát 0.0m.
2. Dùng `TerrainSurfaceSampler` xác định cao độ Copernicus DEM chính xác cho từng vị trí:
   - Giữ nguyên 6 vịt đạp nước Hồ Xuân Hương `prop_01` (y = 0.08).
   - 5 thuyền gỗ Hồ Tuyền Lâm `prop_02`: `max(-99.02, sampler.sample(x, z)) + 0.07` (quanh -98.95) trên vùng mặt nước thoáng gần bến Trúc Lâm & các đảo.
   - Bờ Hồ Tuyền Lâm, Hồ Xuân Hương, Chợ Đà Lạt, Đèo Prenn/Tà Nung & Đồi chè Cầu Đất: lấy `sampler.sample(x, z) + offset_ground`.
3. Kiểm định chéo 5 điểm footprint (tâm + 4 góc xoay theo `rotation_y_rad`) với:
   - `api/road-traffic-routes.json` & `assets/osm_true_roads_hydro/osm_real_roads_*.glb`
   - `assets/osm_true_buildings/` & `assets/building_tiles/`
   - `assets/hero_landmarks_ultra/hero_landmarks_manifest.json`
   - `assets/french_villas/french_villas_manifest.json`
   - `assets/tourism_complexes/tourism_complexes_manifest.json`
   - `assets/water_bodies/water_ho_xuan_huong.glb` & `water_ho_tuyen_lam.glb`
   - `assets/urban_life_props/` (Chợ Đêm & Công viên Yersin) & `assets/vegetation/instances_*.json`
4. Xuất `data/world_ui_specs/curated_lakeside_pass_props.json` và báo cáo kiểm định `shard_06_report.json`.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
from datetime import datetime, timezone
from typing import Any

import numpy as np

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit
from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler, read_mesh_positions

REPO_ROOT = glb_toolkit.REPO_ROOT
ASSETS = REPO_ROOT / "assets"
PROPS_DIR = ASSETS / "sourced_library" / "urban_props"
OUT_SPEC_PATH = REPO_ROOT / "data" / "world_ui_specs" / "curated_lakeside_pass_props.json"
SHARD_REPORT_PATH = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\shards\shard_06_report.json")

TILE_SIZE_M = 2000.0
HALF_TILE_M = 1000.0
TUYEN_LAM_WATER_SURFACE_Y = -99.02
TUYEN_LAM_BOAT_FLOAT_OFFSET = 0.07  # -99.02 + 0.07 = -98.95

KEY_PROP_FILES = [
    "prop_01_hxh_pedal_duck_boat.glb",
    "prop_02_tuyen_lam_wooden_boat.glb",
    "prop_03_lakeside_wooden_pier.glb",
    "prop_06_dalat_wooden_park_bench.glb",
    "prop_07_dalat_flower_pergola_arch.glb",
    "prop_10_cau_dat_wooden_cloud_hunting_deck.glb",
    "prop_13_dalat_horse_carriage_and_vintage_car.glb",
    "prop_15_dalat_night_market_soy_milk_stall_and_umbrella_set.glb",
    "prop_17_dalat_mountain_pass_convex_mirror_km_marker_and_guardrail_kit.glb",
    "prop_20_dalat_flower_festival_arch_and_wooden_signpost.glb",
]


def format_tile_id(ix: int, iy: int) -> str:
    ew = "W" if ix < 0 else "E"
    ns = "S" if iy < 0 else "N"
    return f"T_{ew}{abs(ix):02d}_{ns}{abs(iy):02d}"


def xz_to_tile_id(x_gltf: float, z_gltf: float) -> str:
    ix = int(math.floor((x_gltf + HALF_TILE_M) / TILE_SIZE_M))
    iy = int(math.floor(((-z_gltf) + HALF_TILE_M) / TILE_SIZE_M))
    return format_tile_id(ix, iy)


def inventory_urban_props() -> dict[str, dict[str, Any]]:
    """Kiểm kê toàn bộ GLB đạo cụ và đo chính xác bbox_min_m[1] chưa làm tròn."""
    inventory: dict[str, dict[str, Any]] = {}
    for p in sorted(PROPS_DIR.glob("*.glb")):
        stats = glb_toolkit.validate_glb_file(p)
        g, b = glb_toolkit.read_glb_raw(p)
        raw_min_y = float("inf")
        raw_max_y = float("-inf")
        raw_min_x = float("inf")
        raw_max_x = float("-inf")
        raw_min_z = float("inf")
        raw_max_z = float("-inf")
        for ent in read_mesh_positions(g, b):
            pos = ent["pos"]
            if len(pos) == 0:
                continue
            raw_min_x = min(raw_min_x, float(pos[:, 0].min()))
            raw_min_y = min(raw_min_y, float(pos[:, 1].min()))
            raw_min_z = min(raw_min_z, float(pos[:, 2].min()))
            raw_max_x = max(raw_max_x, float(pos[:, 0].max()))
            raw_max_y = max(raw_max_y, float(pos[:, 1].max()))
            raw_max_z = max(raw_max_z, float(pos[:, 2].max()))
        offset_ground = -raw_min_y if math.isfinite(raw_min_y) else 0.0
        if abs(offset_ground) < 1e-6:
            offset_ground = 0.0
        inventory[p.name] = {
            "file_name": p.name,
            "url": f"./assets/sourced_library/urban_props/{p.name}",
            "abs_path": str(p),
            "exists": True,
            "size_bytes": stats["size_bytes"],
            "triangles": stats["triangles"],
            "vertices": stats["vertices"],
            "bbox_min_m": [round(raw_min_x, 4), round(raw_min_y, 4), round(raw_min_z, 4)],
            "bbox_max_m": [round(raw_max_x, 4), round(raw_max_y, 4), round(raw_max_z, 4)],
            "dimensions_xyz_m": stats["dimensions_xyz_m"],
            "offset_ground": round(offset_ground, 6),
            "sha256": stats["sha256"],
        }
    for req in KEY_PROP_FILES:
        if req not in inventory:
            raise FileNotFoundError(f"Thiếu GLB đạo cụ bắt buộc: {PROPS_DIR / req}")
    return inventory


def _node_local_matrix(nd: dict[str, Any]) -> np.ndarray:
    if "matrix" in nd and len(nd["matrix"]) == 16:
        return np.array(nd["matrix"], dtype=np.float64).reshape(4, 4).T
    t = nd.get("translation", [0.0, 0.0, 0.0])
    s = nd.get("scale", [1.0, 1.0, 1.0])
    q = nd.get("rotation", [0.0, 0.0, 0.0, 1.0])  # xyzw
    qx, qy, qz, qw = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    rot = np.array([
        [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw), 0.0],
        [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw), 0.0],
        [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy), 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=np.float64)
    mat = rot @ np.diag([float(s[0]), float(s[1]), float(s[2]), 1.0])
    mat[0, 3] = float(t[0])
    mat[1, 3] = float(t[1])
    mat[2, 3] = float(t[2])
    return mat


def _mesh_world_matrices(g: dict[str, Any]) -> dict[int, list[np.ndarray]]:
    nodes = g.get("nodes", [])
    if not nodes:
        return {}
    has_parent = set()
    for nd in nodes:
        for ch in nd.get("children", []):
            has_parent.add(ch)
    roots = []
    scenes = g.get("scenes", [])
    if scenes:
        roots = list(scenes[g.get("scene", 0)].get("nodes", []))
    if not roots:
        roots = [i for i in range(len(nodes)) if i not in has_parent]

    mesh_mats: dict[int, list[np.ndarray]] = {}

    def walk(ni: int, parent_m: np.ndarray) -> None:
        nd = nodes[ni]
        cur_m = parent_m @ _node_local_matrix(nd)
        if "mesh" in nd:
            mesh_mats.setdefault(int(nd["mesh"]), []).append(cur_m)
        for ch in nd.get("children", []):
            walk(int(ch), cur_m)

    ident = np.eye(4, dtype=np.float64)
    for r in roots:
        walk(int(r), ident)
    return mesh_mats


def extract_tris_xz(glb_path: pathlib.Path, filter_fn=None) -> np.ndarray:
    if not glb_path.exists():
        return np.zeros((0, 3, 2), dtype=np.float32)
    g, b = glb_toolkit.read_glb_raw(glb_path)
    accs, bvs = g.get("accessors", []), g.get("bufferViews", [])
    mats = g.get("materials", [])
    mesh_mats = _mesh_world_matrices(g)
    out = []
    for mi, m in enumerate(g.get("meshes", [])):
        mn = m.get("name", "")
        world_mats = mesh_mats.get(mi) or [np.eye(4, dtype=np.float64)]
        for pr in m.get("primitives", []):
            mat_name = ""
            if "material" in pr and pr["material"] < len(mats):
                mat_name = mats[pr["material"]].get("name", "")
            if filter_fn and not filter_fn(mn, mat_name):
                continue
            pi = pr.get("attributes", {}).get("POSITION")
            if pi is None:
                continue
            pa = accs[pi]
            pbv = bvs[pa["bufferView"]]
            off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            stride = pbv.get("byteStride", 12)
            if stride == 12:
                pos = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=off).reshape(-1, 3)
            else:
                raw_sub = np.frombuffer(b, dtype=np.uint8, count=pa["count"] * stride, offset=off).reshape(-1, stride)
                pos = np.frombuffer(raw_sub[:, :12].tobytes(), dtype="<f4").reshape(-1, 3)
            if "indices" in pr:
                ia = accs[pr["indices"]]
                ibv = bvs[ia["bufferView"]]
                ioff = ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
                dt = "<u4" if ia["componentType"] == 5125 else ("<u2" if ia["componentType"] == 5123 else "<u1")
                idx = np.frombuffer(b, dtype=dt, count=ia["count"], offset=ioff).reshape(-1, 3)
            else:
                idx = np.arange(len(pos), dtype=np.int32).reshape(-1, 3)
            for wm in world_mats:
                if np.allclose(wm, np.eye(4)):
                    wpos = pos
                else:
                    wpos = (pos.astype(np.float64) @ wm[:3, :3].T + wm[:3, 3]).astype(np.float32)
                out.append(wpos[idx][:, :, [0, 2]])
    return np.concatenate(out, axis=0) if out else np.zeros((0, 3, 2), dtype=np.float32)


def point_to_tris_min_dist_xz(px: float, pz: float, tris_xz: np.ndarray, pad: float = 55.0) -> float:
    if len(tris_xz) == 0:
        return 999.0
    minx = tris_xz[:, :, 0].min(axis=1)
    maxx = tris_xz[:, :, 0].max(axis=1)
    minz = tris_xz[:, :, 1].min(axis=1)
    maxz = tris_xz[:, :, 1].max(axis=1)
    m = (minx - pad <= px) & (maxx + pad >= px) & (minz - pad <= pz) & (maxz + pad >= pz)
    sub = tris_xz[m].astype(np.float64)
    if len(sub) == 0:
        return 999.0
    a, b, c = sub[:, 0], sub[:, 1], sub[:, 2]
    v0, v1 = c - a, b - a
    p = np.array([px, pz], dtype=np.float64)
    v2 = p - a
    d00 = np.einsum("ij,ij->i", v0, v0)
    d01 = np.einsum("ij,ij->i", v0, v1)
    d02 = np.einsum("ij,ij->i", v0, v2)
    d11 = np.einsum("ij,ij->i", v1, v1)
    d12 = np.einsum("ij,ij->i", v1, v2)
    den = d00 * d11 - d01 * d01
    ok = np.abs(den) > 1e-8
    u = np.zeros_like(den)
    v = np.zeros_like(den)
    u[ok] = (d11[ok] * d02[ok] - d01[ok] * d12[ok]) / den[ok]
    v[ok] = (d00[ok] * d12[ok] - d01[ok] * d02[ok]) / den[ok]
    if np.any(ok & (u >= -1e-4) & (v >= -1e-4) & (u + v <= 1.0002)):
        return 0.0
    best_d2 = 1e18
    for i0, i1 in ((0, 1), (1, 2), (2, 0)):
        e0, e1 = sub[:, i0], sub[:, i1]
        seg = e1 - e0
        sl2 = np.einsum("ij,ij->i", seg, seg) + 1e-10
        t = np.clip(np.einsum("ij,ij->i", p - e0, seg) / sl2, 0.0, 1.0)
        d2 = np.sum((e0 + seg * t[:, None] - p) ** 2, axis=1)
        best_d2 = min(best_d2, float(d2.min()))
    return math.sqrt(best_d2)


def min_polyline_dist_xz(px: float, pz: float, segs: np.ndarray) -> float:
    if len(segs) == 0:
        return 999.0
    a = segs[:, :2]
    b = segs[:, 2:4]
    ab = b - a
    p = np.array([px, pz], dtype=np.float32)
    l2 = np.sum(ab * ab, axis=1) + 1e-10
    t = np.clip(np.sum((p - a) * ab, axis=1) / l2, 0.0, 1.0)
    proj = a + ab * t[:, None]
    return float(np.sqrt(np.min(np.sum((proj - p) ** 2, axis=1))))


def prop_sample_points_xz(cx: float, cz: float, bmin: list[float], bmax: list[float], yaw: float) -> list[tuple[float, float]]:
    """Trả về 5 điểm (tâm + 4 góc bounding box XZ sau phép quay Three.js quanh trục Y)."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    pts = [(cx, cz)]
    for lx in (bmin[0], bmax[0]):
        for lz in (bmin[2], bmax[2]):
            wx = cx + lx * cy + lz * sy
            wz = cz - lx * sy + lz * cy
            pts.append((wx, wz))
    return pts


class SpatialAuditor:
    """Bộ kiểm định va chạm 2D/3D với nhà OSM, landmark, đường nhựa, tuyến xe, mặt hồ & cây xanh."""

    def __init__(self, target_tiles: list[str]) -> None:
        self.bldg_tris: dict[str, np.ndarray] = {}
        self.road_tris: dict[str, np.ndarray] = {}
        self.veg_xz: dict[str, np.ndarray] = {}

        for tid in target_tiles:
            bt_parts = []
            for q in ("Q1", "Q2", "Q3", "Q4"):
                bp = ASSETS / "osm_true_buildings" / f"osm_buildings_{tid}_{q}.glb"
                if bp.exists():
                    bt_parts.append(extract_tris_xz(bp))
            bp_single = ASSETS / "osm_true_buildings" / f"osm_buildings_{tid}.glb"
            if bp_single.exists():
                bt_parts.append(extract_tris_xz(bp_single))
            if not bt_parts:
                bp_leg = ASSETS / "building_tiles" / f"buildings_{tid}.glb"
                if bp_leg.exists():
                    bt_parts.append(extract_tris_xz(bp_leg))
            self.bldg_tris[tid] = np.concatenate(bt_parts, axis=0) if bt_parts else np.zeros((0, 3, 2), dtype=np.float32)

            rp = ASSETS / "osm_true_roads_hydro" / f"osm_real_roads_{tid}.glb"
            self.road_tris[tid] = extract_tris_xz(
                rp, lambda _m, mat: "asphalt" in mat.lower() or "bridge" in mat.lower()
            )

            vp = ASSETS / "vegetation" / f"instances_{tid}.json"
            if vp.exists():
                vdoc = json.loads(vp.read_text(encoding="utf-8"))
                self.veg_xz[tid] = np.array([[it[0], -it[1]] for it in vdoc.get("instances", [])], dtype=np.float32)
            else:
                self.veg_xz[tid] = np.zeros((0, 2), dtype=np.float32)

        # Hero landmarks, French villas & tourism complexes OBBs
        self.obbs: list[tuple[str, float, float, float, list[float], list[float]]] = []
        hm_p = ASSETS / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
        if hm_p.exists():
            hm = json.loads(hm_p.read_text(encoding="utf-8"))
            for lm in hm.get("landmarks_ultra", []):
                gp = lm.get("gltf_position")
                qa = lm.get("qa", {})
                if gp and qa.get("bbox_min_m") and qa.get("bbox_max_m"):
                    self.obbs.append((lm["id"], float(gp[0]), float(gp[2]), float(lm.get("rotation_y_rad") or 0.0), qa["bbox_min_m"], qa["bbox_max_m"]))
        fv_p = ASSETS / "french_villas" / "french_villas_manifest.json"
        if fv_p.exists():
            fv = json.loads(fv_p.read_text(encoding="utf-8"))
            for v in fv.get("villas", []):
                gp = v.get("gltf_position")
                fp = v.get("footprint_m", {})
                if gp and fp:
                    w = float(fp.get("width", 14.0)) * 0.5
                    d = float(fp.get("depth", 12.0)) * 0.5
                    self.obbs.append((v["id"], float(gp[0]), float(gp[2]), float(v.get("rotation_y_rad") or 0.0), [-w, -3.5, -d], [w, 12.0, d]))
        tc_p = ASSETS / "tourism_complexes" / "tourism_complexes_manifest.json"
        self.tc_tris: np.ndarray = np.zeros((0, 3, 2), dtype=np.float32)
        if tc_p.exists():
            tc = json.loads(tc_p.read_text(encoding="utf-8"))
            tc_parts = []
            for c in tc.get("complexes", []):
                gp = c.get("gltf_position")
                bmin, bmax = c.get("bbox_min_m"), c.get("bbox_max_m")
                if not (gp and bmin and bmax):
                    continue
                dx_s = float(bmax[0] - bmin[0])
                dz_s = float(bmax[2] - bmin[2])
                if max(dx_s, dz_s) < 250.0:
                    self.obbs.append((c["id"], float(gp[0]), float(gp[2]), float(c.get("rotation_y_rad") or 0.0), bmin, bmax))
                elif c.get("glb_file"):
                    # World-baked multi-site cluster GLB: kiểm tra theo tam giác thực tế thay vì OBB rỗng
                    gp_glb = ASSETS / "tourism_complexes" / c["glb_file"]
                    if gp_glb.exists():
                        tc_parts.append(extract_tris_xz(gp_glb))
            if tc_parts:
                self.tc_tris = np.concatenate(tc_parts, axis=0)

        # Traffic routes (api/road-traffic-routes.json)
        routes_doc = json.loads((REPO_ROOT / "api" / "road-traffic-routes.json").read_text(encoding="utf-8"))
        segs = []
        for r in routes_doc.get("routes", []):
            pts = r.get("pts") or r.get("points_gltf") or []
            for i in range(len(pts) - 1):
                segs.append((float(pts[i][0]), float(pts[i][2]), float(pts[i + 1][0]), float(pts[i + 1][2])))
        self.traffic_segs = np.array(segs, dtype=np.float32) if segs else np.zeros((0, 4), dtype=np.float32)

        # Water & island triangles
        hxh_p = ASSETS / "water_bodies" / "water_ho_xuan_huong.glb"
        tl_p = ASSETS / "water_bodies" / "water_ho_tuyen_lam.glb"
        self.hxh_water_tris = extract_tris_xz(hxh_p, lambda m, _mat: "water_surface" in m.lower())
        self.tl_water_tris = extract_tris_xz(tl_p, lambda m, _mat: "water_surface" in m.lower())
        self.tl_island_tris = extract_tris_xz(tl_p, lambda m, _mat: "island_" in m.lower() or "wooden_boat_pier" in m.lower())

        # Urban life props Cho Dem (để không đè lên sạp hiện hữu tại Chợ Đêm)
        ul_pts = []
        for nm in ("ul_w1_01_cho_dem_gates_and_canopy_stalls.glb", "ul_w1_02_am_thuc_sua_dau_nanh_streetfood.glb"):
            up = ASSETS / "urban_life_props" / nm
            if up.exists():
                g, b = glb_toolkit.read_glb_raw(up)
                for e in read_mesh_positions(g, b):
                    ul_pts.append(e["pos"][:, [0, 2]])
        self.ul_cho_xz = np.vstack(ul_pts) if ul_pts else np.zeros((0, 2), dtype=np.float32)

    def obb_clearance(self, px: float, pz: float) -> float:
        min_d = 999.0
        for _lid, gx, gz, ry, bmin, bmax in self.obbs:
            if math.hypot(px - gx, pz - gz) > 220.0:
                continue
            dx, dz = px - gx, pz - gz
            cr, sr = math.cos(ry), math.sin(ry)
            lx = dx * cr - dz * sr
            lz = dx * sr + dz * cr
            ox = max(bmin[0] - lx, 0.0, lx - bmax[0])
            oz = max(bmin[2] - lz, 0.0, lz - bmax[2])
            min_d = min(min_d, math.hypot(ox, oz))
        return min_d

    def audit_prop(
        self,
        tid: str,
        x: float,
        z: float,
        yaw: float,
        bmin: list[float],
        bmax: list[float],
        sampler: TerrainSurfaceSampler,
    ) -> dict[str, Any]:
        pts = prop_sample_points_xz(x, z, bmin, bmax, yaw)
        b_tris = self.bldg_tris.get(tid, np.zeros((0, 3, 2), dtype=np.float32))
        r_tris = self.road_tris.get(tid, np.zeros((0, 3, 2), dtype=np.float32))
        v_xz = self.veg_xz.get(tid, np.zeros((0, 2), dtype=np.float32))

        bldg_d = min(point_to_tris_min_dist_xz(qx, qz, b_tris) for qx, qz in pts)
        tc_d = min(point_to_tris_min_dist_xz(qx, qz, self.tc_tris) for qx, qz in pts)
        obb_d = min(self.obb_clearance(qx, qz) for qx, qz in pts)
        bldg_all_d = min(bldg_d, tc_d, obb_d)
        road_d = min(point_to_tris_min_dist_xz(qx, qz, r_tris) for qx, qz in pts)
        route_d = min(min_polyline_dist_xz(qx, qz, self.traffic_segs) for qx, qz in pts)
        veg_d = float(np.hypot(v_xz[:, 0] - x, v_xz[:, 1] - z).min()) if len(v_xz) else 999.0
        hxh_wd = point_to_tris_min_dist_xz(x, z, self.hxh_water_tris)
        tl_wd = point_to_tris_min_dist_xz(x, z, self.tl_water_tris)
        tl_isld = min(point_to_tris_min_dist_xz(qx, qz, self.tl_island_tris) for qx, qz in pts)
        ul_cho_d = float(np.hypot(self.ul_cho_xz[:, 0] - x, self.ul_cho_xz[:, 1] - z).min()) if (tid == "T_E00_N00" and x < -700 and z < 0 and len(self.ul_cho_xz)) else 999.0
        foot_ys = [sampler.sample(qx, qz) for qx, qz in pts]

        return {
            "min_osm_bldg_clearance_m": round(bldg_all_d, 2),
            "min_road_asphalt_clearance_m": round(road_d, 2),
            "min_traffic_route_dist_m": round(route_d, 2),
            "min_tree_dist_m": round(veg_d, 2),
            "hxh_water_dist_m": round(hxh_wd, 2),
            "tuyen_lam_water_dist_m": round(tl_wd, 2),
            "tuyen_lam_island_pier_dist_m": round(tl_isld, 2),
            "cho_dem_existing_stall_dist_m": round(ul_cho_d, 2),
            "footprint_terrain_span_m": round(max(foot_ys) - min(foot_ys), 3),
        }


# Danh sách 30 bố cục tinh tuyển đã xác minh địa hình Copernicus DEM, đường bộ & công trình
CURATED_PLACEMENTS_SPEC: list[dict[str, Any]] = [
    # 1. 6 vịt đạp nước Hồ Xuân Hương (giữ nguyên y = 0.08)
    {"id": "hxh_duck_boat_1", "prop_file": "prop_01_hxh_pedal_duck_boat.glb", "x": -520.0, "z": -75.0, "rotation_y_rad": 0.6, "category": "lakeside_watercraft", "mode": "hxh_water_fixed", "note": "Hồ Xuân Hương bờ Tây (giữ nguyên)"},
    {"id": "hxh_duck_boat_2", "prop_file": "prop_01_hxh_pedal_duck_boat.glb", "x": -485.0, "z": -92.0, "rotation_y_rad": 1.9, "category": "lakeside_watercraft", "mode": "hxh_water_fixed", "note": "Hồ Xuân Hương bờ Tây (giữ nguyên)"},
    {"id": "hxh_duck_boat_3", "prop_file": "prop_01_hxh_pedal_duck_boat.glb", "x": -445.0, "z": -62.0, "rotation_y_rad": -0.8, "category": "lakeside_watercraft", "mode": "hxh_water_fixed", "note": "Hồ Xuân Hương gần Thủy Tạ (giữ nguyên)"},
    {"id": "hxh_duck_boat_4", "prop_file": "prop_01_hxh_pedal_duck_boat.glb", "x": -110.0, "z": 15.0, "rotation_y_rad": 2.4, "category": "lakeside_watercraft", "mode": "hxh_water_fixed", "note": "Hồ Xuân Hương trước Lâm Viên (giữ nguyên)"},
    {"id": "hxh_duck_boat_5", "prop_file": "prop_01_hxh_pedal_duck_boat.glb", "x": -65.0, "z": 35.0, "rotation_y_rad": -1.2, "category": "lakeside_watercraft", "mode": "hxh_water_fixed", "note": "Hồ Xuân Hương trước Lâm Viên (giữ nguyên)"},
    {"id": "hxh_duck_boat_6", "prop_file": "prop_01_hxh_pedal_duck_boat.glb", "x": 180.0, "z": -30.0, "rotation_y_rad": 0.9, "category": "lakeside_watercraft", "mode": "hxh_water_fixed", "note": "Hồ Xuân Hương phía Công viên Yersin (giữ nguyên)"},

    # 2. 5 thuyền gỗ Hồ Tuyền Lâm (mặt nước thoáng -98.95m gần bến Trúc Lâm & các đảo)
    {"id": "tuyen_lam_boat_1", "prop_file": "prop_02_tuyen_lam_wooden_boat.glb", "x": -1420.0, "z": 4210.0, "rotation_y_rad": 0.85, "category": "lakeside_watercraft", "mode": "tuyen_lam_water", "note": "Hồ Tuyền Lâm phía Bắc đảo Thông Trung Tâm"},
    {"id": "tuyen_lam_boat_2", "prop_file": "prop_02_tuyen_lam_wooden_boat.glb", "x": -1280.0, "z": 4450.0, "rotation_y_rad": -0.45, "category": "lakeside_watercraft", "mode": "tuyen_lam_water", "note": "Hồ Tuyền Lâm vịnh Đông hướng bến Trúc Lâm"},
    {"id": "tuyen_lam_boat_3", "prop_file": "prop_02_tuyen_lam_wooden_boat.glb", "x": -1040.0, "z": 4880.0, "rotation_y_rad": 2.35, "category": "lakeside_watercraft", "mode": "tuyen_lam_water", "note": "Hồ Tuyền Lâm ngay ngoài bến thuyền Trúc Lâm (hiệu chỉnh khỏi đảo)"},
    {"id": "tuyen_lam_boat_4", "prop_file": "prop_02_tuyen_lam_wooden_boat.glb", "x": -1150.0, "z": 4720.0, "rotation_y_rad": -1.15, "category": "lakeside_watercraft", "mode": "tuyen_lam_water", "note": "Hồ Tuyền Lâm luồng giữa bến Trúc Lâm và đảo Bình Minh (hiệu chỉnh khỏi đồi)"},
    {"id": "tuyen_lam_boat_5", "prop_file": "prop_02_tuyen_lam_wooden_boat.glb", "x": -2150.0, "z": 3980.0, "rotation_y_rad": 1.40, "category": "lakeside_watercraft", "mode": "tuyen_lam_water", "note": "Hồ Tuyền Lâm mặt nước thoáng gần đảo Hoàng Hôn Tây (hiệu chỉnh khỏi đồi)"},

    # 3. 3 cầu tàu gỗ ven bờ Hồ Xuân Hương & Hồ Tuyền Lâm (dùng sampler.sample)
    {"id": "hxh_pier_yersin", "prop_file": "prop_03_lakeside_wooden_pier.glb", "x": 409.0, "z": 33.9, "rotation_y_rad": -0.39, "category": "lakeside_pier", "mode": "ground_terrain", "note": "Cầu tàu gỗ bờ Đông Hồ Xuân Hương - Công viên Yersin"},
    {"id": "hxh_pier_thuy_ta", "prop_file": "prop_03_lakeside_wooden_pier.glb", "x": -401.2, "z": 144.1, "rotation_y_rad": -3.13, "category": "lakeside_pier", "mode": "ground_terrain", "note": "Cầu tàu gỗ bờ Tây Nam Hồ Xuân Hương gần Thủy Tạ"},
    {"id": "tuyen_lam_pier_east", "prop_file": "prop_03_lakeside_wooden_pier.glb", "x": -725.6, "z": 3936.7, "rotation_y_rad": -0.40, "category": "lakeside_pier", "mode": "ground_terrain", "note": "Cầu tàu gỗ bờ Đông Hồ Tuyền Lâm (sampler.sample)"},

    # 4. 3 ghế gỗ công viên (Công viên Yersin, Quảng trường Lâm Viên, bờ Thủy Tạ)
    {"id": "lam_vien_park_bench_1", "prop_file": "prop_06_dalat_wooden_park_bench.glb", "x": -85.0, "z": 130.0, "rotation_y_rad": -3.01, "category": "lakeside_park_furniture", "mode": "ground_terrain", "note": "Ghế gỗ Quảng trường Lâm Viên nhìn ra Hồ Xuân Hương"},
    {"id": "yersin_park_bench_1", "prop_file": "prop_06_dalat_wooden_park_bench.glb", "x": 160.0, "z": 55.0, "rotation_y_rad": -2.47, "category": "lakeside_park_furniture", "mode": "ground_terrain", "note": "Ghế gỗ Công viên Yersin nhìn ra Hồ Xuân Hương"},
    {"id": "thuy_ta_park_bench_1", "prop_file": "prop_06_dalat_wooden_park_bench.glb", "x": -300.0, "z": 160.0, "rotation_y_rad": -3.05, "category": "lakeside_park_furniture", "mode": "ground_terrain", "note": "Ghế gỗ công viên ven bờ Thủy Tạ"},

    # 5. 2 vòm hoa pergola (Quảng trường Lâm Viên & Công viên Yersin)
    {"id": "lam_vien_flower_pergola_1", "prop_file": "prop_07_dalat_flower_pergola_arch.glb", "x": 25.0, "z": 115.0, "rotation_y_rad": -1.02, "category": "lakeside_floral_arch", "mode": "ground_terrain", "note": "Vòm hoa pergola lối dạo Quảng trường Lâm Viên"},
    {"id": "yersin_flower_pergola_1", "prop_file": "prop_07_dalat_flower_pergola_arch.glb", "x": 385.0, "z": 115.0, "rotation_y_rad": -1.38, "category": "lakeside_floral_arch", "mode": "ground_terrain", "note": "Vòm hoa pergola Công viên Yersin"},

    # 6. 2 xe ngựa cổ & xe vintage (Công viên Yersin & bờ Thủy Tạ)
    {"id": "yersin_horse_carriage_1", "prop_file": "prop_13_dalat_horse_carriage_and_vintage_car.glb", "x": 530.0, "z": 100.0, "rotation_y_rad": -0.04, "category": "lakeside_heritage_transport", "mode": "ground_terrain", "note": "Xe ngựa cổ & xe vintage bãi dạo Công viên Yersin"},
    {"id": "thuy_ta_horse_carriage_1", "prop_file": "prop_13_dalat_horse_carriage_and_vintage_car.glb", "x": -335.0, "z": 175.0, "rotation_y_rad": -1.67, "category": "lakeside_heritage_transport", "mode": "ground_terrain", "note": "Xe ngựa cổ & xe vintage ven bờ Thủy Tạ"},

    # 7. 2 cổng hoa Festival & biển gỗ (Quảng trường Lâm Viên & Công viên Yersin)
    {"id": "lam_vien_festival_arch_1", "prop_file": "prop_20_dalat_flower_festival_arch_and_wooden_signpost.glb", "x": -20.0, "z": 115.0, "rotation_y_rad": -2.75, "category": "festival_welcome_arch", "mode": "ground_terrain", "note": "Cổng hoa Festival Quảng trường Lâm Viên"},
    {"id": "yersin_festival_arch_1", "prop_file": "prop_20_dalat_flower_festival_arch_and_wooden_signpost.glb", "x": 475.0, "z": 100.0, "rotation_y_rad": -1.67, "category": "festival_welcome_arch", "mode": "ground_terrain", "note": "Cổng hoa Festival Công viên Yersin"},

    # 8. 2 quầy sữa đậu nành & dù Chợ Đêm tại sân quảng trường Chợ Đà Lạt (T_E00_N00)
    {"id": "cho_da_lat_soy_milk_1", "prop_file": "prop_15_dalat_night_market_soy_milk_stall_and_umbrella_set.glb", "x": -860.0, "z": -182.0, "rotation_y_rad": 0.25, "category": "night_market_stall", "mode": "ground_terrain", "note": "Quầy sữa đậu nành & dù sân quảng trường trước Chợ Đà Lạt"},
    {"id": "cho_da_lat_soy_milk_2", "prop_file": "prop_15_dalat_night_market_soy_milk_stall_and_umbrella_set.glb", "x": -896.0, "z": -122.0, "rotation_y_rad": -0.35, "category": "night_market_stall", "mode": "ground_terrain", "note": "Quầy sữa đậu nành & dù Chợ Đêm quảng trường Nguyễn Thị Minh Khai"},

    # 9. 4 bộ gương cầu lồi & cột mốc đèo dọc lề đường Đèo Prenn (T_E00_S02) & Đèo Tà Nung (T_W02_S01)
    {"id": "prenn_pass_mirror_1", "prop_file": "prop_17_dalat_mountain_pass_convex_mirror_km_marker_and_guardrail_kit.glb", "x": 674.3, "z": 4241.1, "rotation_y_rad": 0.92, "category": "mountain_pass_safety", "mode": "ground_terrain", "note": "Gương cầu lồi, cột mốc & hộ lan lề Đèo Prenn đoạn cua hạ"},
    {"id": "prenn_pass_mirror_2", "prop_file": "prop_17_dalat_mountain_pass_convex_mirror_km_marker_and_guardrail_kit.glb", "x": 561.8, "z": 4293.5, "rotation_y_rad": 0.61, "category": "mountain_pass_safety", "mode": "ground_terrain", "note": "Gương cầu lồi, cột mốc & hộ lan lề Đèo Prenn đoạn cua giữa"},
    {"id": "ta_nung_pass_mirror_1", "prop_file": "prop_17_dalat_mountain_pass_convex_mirror_km_marker_and_guardrail_kit.glb", "x": -4447.1, "z": 2712.1, "rotation_y_rad": 0.70, "category": "mountain_pass_safety", "mode": "ground_terrain", "note": "Gương cầu lồi, cột mốc & hộ lan khúc cua tay áo Đèo Tà Nung Tây"},
    {"id": "ta_nung_pass_mirror_2", "prop_file": "prop_17_dalat_mountain_pass_convex_mirror_km_marker_and_guardrail_kit.glb", "x": -3697.0, "z": 2218.2, "rotation_y_rad": 2.32, "category": "mountain_pass_safety", "mode": "ground_terrain", "note": "Gương cầu lồi, cột mốc & hộ lan khúc cua Đèo Tà Nung Đông"},

    # 10. 1 sàn gỗ săn mây Cầu Đất trên đồi chè (T_E05_S01)
    {"id": "cau_dat_cloud_deck_1", "prop_file": "prop_10_cau_dat_wooden_cloud_hunting_deck.glb", "x": 9820.0, "z": 2660.0, "rotation_y_rad": 0.52, "category": "cloud_hunting_deck", "mode": "ground_terrain", "note": "Sàn gỗ săn mây trên đỉnh đồi chè Cầu Đất hướng nhìn xuống thung lũng"},
]


def main() -> int:
    inventory = inventory_urban_props()
    sampler = TerrainSurfaceSampler()

    target_tiles = sorted({xz_to_tile_id(it["x"], it["z"]) for it in CURATED_PLACEMENTS_SPEC})
    auditor = SpatialAuditor(target_tiles)

    props_out: list[dict[str, Any]] = []
    audit_records: list[dict[str, Any]] = []
    warnings: list[str] = []

    for spec in CURATED_PLACEMENTS_SPEC:
        pf = spec["prop_file"]
        meta = inventory[pf]
        off_g = float(meta["offset_ground"])
        x = float(spec["x"])
        z = float(spec["z"])
        yaw = float(spec["rotation_y_rad"])
        tid = xz_to_tile_id(x, z)
        mode = spec["mode"]

        terrain_y = sampler.sample(x, z)
        if mode == "hxh_water_fixed":
            y = 0.08 + off_g
        elif mode == "tuyen_lam_water":
            water_y = max(TUYEN_LAM_WATER_SURFACE_Y, terrain_y)
            y = water_y + TUYEN_LAM_BOAT_FLOAT_OFFSET + off_g
        else:
            y = terrain_y + off_g

        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z) and math.isfinite(yaw)):
            raise ValueError(f"Tọa độ không hữu hạn cho {spec['id']}")

        url = meta["url"]
        disk_path = REPO_ROOT / url.lstrip("./")
        if not disk_path.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp trên đĩa: {disk_path}")

        qa = auditor.audit_prop(tid, x, z, yaw, meta["bbox_min_m"], meta["bbox_max_m"], sampler)

        # Kiểm tra các điều kiện an toàn
        if qa["min_osm_bldg_clearance_m"] < 3.0:
            warnings.append(f"{spec['id']}: gần công trình ({qa['min_osm_bldg_clearance_m']}m)")
        if mode == "ground_terrain" and qa["min_road_asphalt_clearance_m"] < 0.25:
            warnings.append(f"{spec['id']}: chạm mặt đường nhựa ({qa['min_road_asphalt_clearance_m']}m)")
        if mode == "tuyen_lam_water" and (qa["tuyen_lam_water_dist_m"] > 0.0 or terrain_y > -99.05 or qa["tuyen_lam_island_pier_dist_m"] < 8.0):
            warnings.append(f"{spec['id']}: thuyền Tuyền Lâm chưa thoáng mặt nước (ter_y={terrain_y:.2f}, isl_d={qa['tuyen_lam_island_pier_dist_m']})")

        props_out.append({
            "id": spec["id"],
            "url": url,
            "gltf_position": [round(x, 3), round(y, 4), round(z, 3)],
            "rotation_y_rad": round(yaw, 4),
            "tile_id": tid,
            "category": spec["category"],
        })

        audit_records.append({
            "id": spec["id"],
            "prop_file": pf,
            "tile_id": tid,
            "category": spec["category"],
            "mode": mode,
            "gltf_position": [round(x, 3), round(y, 4), round(z, 3)],
            "rotation_y_rad": round(yaw, 4),
            "terrain_sample_y_m": round(terrain_y, 3),
            "offset_ground_m": off_g,
            "url_exists_on_disk": True,
            "note": spec["note"],
            "clearance": qa,
        })

    # Kiểm tra khoảng cách giữa các prop mới với nhau
    min_pair_dist = 999.0
    closest_pair = None
    for i in range(len(props_out)):
        for j in range(i + 1, len(props_out)):
            p0 = props_out[i]["gltf_position"]
            p1 = props_out[j]["gltf_position"]
            d = math.hypot(p0[0] - p1[0], p0[2] - p1[2])
            if d < min_pair_dist:
                min_pair_dist = d
                closest_pair = (props_out[i]["id"], props_out[j]["id"], round(d, 2))
            if d < 12.0:
                warnings.append(f"Khoảng cách giữa {props_out[i]['id']} và {props_out[j]['id']} chỉ {d:.2f}m")

    spec_doc = {
        "schema_version": "1.0.0",
        "project": "DALAT_3D_SIMULATION",
        "generator": "scripts/build_curated_props_placements.py",
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "count": len(props_out),
        "props": props_out,
    }
    OUT_SPEC_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_SPEC_PATH.write_text(json.dumps(spec_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Tổng hợp theo category và tile_id
    by_category: dict[str, int] = {}
    by_tile: dict[str, int] = {}
    for p in props_out:
        by_category[p["category"]] = by_category.get(p["category"], 0) + 1
        by_tile[p["tile_id"]] = by_tile.get(p["tile_id"], 0) + 1

    report_doc = {
        "task_id": "W5_T2_CURATED_PROPS_PLACEMENTS",
        "shard": "shard_06",
        "status": "passed" if not warnings else "needs_review",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "output_spec_path": str(OUT_SPEC_PATH),
        "total_curated_props": len(props_out),
        "all_urls_verified_on_disk": all((REPO_ROOT / p["url"].lstrip("./")).exists() for p in props_out),
        "count_by_category": by_category,
        "count_by_tile": by_tile,
        "min_inter_prop_distance_m": round(min_pair_dist, 2),
        "closest_pair": closest_pair,
        "warnings": warnings,
        "urban_props_glb_inventory_count": len(inventory),
        "key_props_bbox_ground_offsets": {k: inventory[k] for k in KEY_PROP_FILES},
        "all_urban_props_inventory": list(inventory.values()),
        "placements_audit": audit_records,
    }
    SHARD_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    SHARD_REPORT_PATH.write_text(json.dumps(report_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[CURATED PROPS] Tổng số GLB kiểm kê: {len(inventory)} | Đã bố trí: {len(props_out)} đạo cụ")
    print(f"[CURATED PROPS] Phân bổ theo vùng tile: {by_tile}")
    print(f"[CURATED PROPS] Cảnh báo va chạm: {len(warnings)} | Cặp gần nhất: {closest_pair}")
    if warnings:
        for w in warnings:
            print(f"  [WARN] {w}")
    return 0 if not warnings else 1


if __name__ == "__main__":
    raise SystemExit(main())
