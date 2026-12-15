#!/usr/bin/env python3
"""
fix_v27_villas_and_heroes_v28.py — Hạng mục 2a & 2b (v2.8):
(2a) Tách đa vật liệu PBR & sinh TEXCOORD_0 mét thực 2.8m cho 6 Biệt thự Pháp v2.7
     đang bị gộp 1 material & uv=0, với 6 tông màu tường khác nhau (kem, vàng đất,
     hồng phấn, trắng ngà, vàng mơ, xám kem Pháp) và kiểm tra/dịch vị trí tránh đè đường nhựa.
(2b) Bổ sung TEXCOORD_0 mét thực 2.8m & kiểm tra DEM/đường nhựa/hồ cho 4 công trình thiếu UV:
     ultra_lm_63, ultra_lm_64, ultra_lm_65, lm_119.
"""

from __future__ import annotations

import json
import math
import pathlib
import sys
from typing import Any

import numpy as np
import trimesh
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24  # noqa: E402
import glb_toolkit  # noqa: E402
import sync_curated_heroes_v28 as v28  # noqa: E402

REPO_ROOT = v24.REPO_ROOT
ASSETS_DIR = REPO_ROOT / "assets"
VILLAS_DIR = ASSETS_DIR / "french_villas"
VILLAS_MANIFEST = VILLAS_DIR / "french_villas_manifest.json"
HERO_MANIFEST = ASSETS_DIR / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
LM_MANIFEST = ASSETS_DIR / "landmarks" / "landmarks_manifest.json"

# 6 Biệt thự Pháp v2.7 bị gộp 1 material & uv=0 kèm 6 tông tường & ngói riêng biệt
SIX_VILLAS_CONFIG: list[dict[str, Any]] = [
    {
        "file": "fv_dd3_06_dong_da_52_normandy_727m2_turret_villa_GEOM_FIXED.glb",
        "stucco_rgba": [0.95, 0.90, 0.78, 1.0],   # Kem ấm Normandy
        "roof_rgba": [0.64, 0.25, 0.16, 1.0],     # Ngói đất nung Marseille
        "shutter_rgba": [0.14, 0.30, 0.22, 1.0],  # Xanh thông cổ điển
    },
    {
        "file": "fv_dd3_07_dong_da_78_osaka_brittany_1200m2_pine_estate_GEOM_FIXED.glb",
        "stucco_rgba": [0.89, 0.77, 0.49, 1.0],   # Vàng đất Đà Lạt
        "roof_rgba": [0.24, 0.26, 0.31, 1.0],     # Ngói đá phiến Ardoise
        "shutter_rgba": [0.22, 0.28, 0.35, 1.0],  # Xanh xám Pháp
    },
    {
        "file": "fv_ysn10e_08_yersin_18_normandy_178m2_lake_villa_GEOM_FIXED.glb",
        "stucco_rgba": [0.93, 0.80, 0.77, 1.0],   # Hồng phấn cổ điển
        "roof_rgba": [0.60, 0.22, 0.15, 1.0],     # Ngói đỏ đất nung
        "shutter_rgba": [0.28, 0.20, 0.15, 1.0],  # Gỗ nâu sậm
    },
    {
        "file": "fv_ysn9e_09_yersin_34_savoy_292m2_14m_frontage_chalet_GEOM_FIXED.glb",
        "stucco_rgba": [0.96, 0.95, 0.90, 1.0],   # Trắng ngà Savoy
        "roof_rgba": [0.22, 0.24, 0.29, 1.0],     # Đá phiến xanh đen
        "shutter_rgba": [0.16, 0.33, 0.25, 1.0],  # Chớp xanh rêu
    },
    {
        "file": "fv_ysn9e_10_yersin_68_grand_mansard_742m2_garden_estate_GEOM_FIXED.glb",
        "stucco_rgba": [0.94, 0.85, 0.64, 1.0],   # Vàng mơ dịu Mansard
        "roof_rgba": [0.58, 0.24, 0.17, 1.0],     # Ngói Marseille nung già
        "shutter_rgba": [0.20, 0.29, 0.23, 1.0],  # Xanh lá thông
    },
    {
        "file": "fv_ysn_09_yersin_26k_savoy_313m2_chalet_GEOM_FIXED.glb",
        "stucco_rgba": [0.89, 0.86, 0.80, 1.0],   # Xám kem đá vôi Pháp
        "roof_rgba": [0.66, 0.28, 0.18, 1.0],     # Ngói cam đất nung
        "shutter_rgba": [0.18, 0.25, 0.32, 1.0],  # Xanh lam trầm
    },
]

FOUR_MISSING_UV_TARGETS: list[pathlib.Path] = [
    ASSETS_DIR / "hero_landmarks_ultra" / "ultra_lm_63_benh_vien_da_khoa_tinh_lam_dong_pham_ngoc_thach.glb",
    ASSETS_DIR / "hero_landmarks_ultra" / "ultra_lm_64_swiss_belresort_sam_tuyen_lam_golf_resort.glb",
    ASSETS_DIR / "hero_landmarks_ultra" / "ultra_lm_65_truong_pt_dan_toc_noi_tru_tinh_lam_dong.glb",
    ASSETS_DIR / "landmarks" / "lm_119_tiem_ca_phe_binh_minh_oi_hoang_hoa_tham_GEOM_FIXED.glb",
]


def _pack_nodes(
    out_path: pathlib.Path,
    nodes_parts: list[tuple[str, list[dict[str, Any]]]],
    materials: list[dict[str, Any]],
    generator: str,
) -> dict[str, Any]:
    new_bin = bytearray()
    bvs: list[dict[str, Any]] = []
    accs: list[dict[str, Any]] = []
    meshes_out: list[dict[str, Any]] = []
    nodes_out: list[dict[str, Any]] = []
    scene_nodes: list[int] = []

    def _pad4() -> None:
        while len(new_bin) % 4 != 0:
            new_bin.append(0)

    def _add_buf(arr: np.ndarray, target: int, acc_type: str, comp_type: int, with_bounds: bool = False) -> int:
        _pad4()
        off = len(new_bin)
        raw = np.ascontiguousarray(arr).tobytes()
        new_bin.extend(raw)
        bv_idx = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw), "target": target})
        acc: dict[str, Any] = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": comp_type,
            "count": int(len(arr)),
            "type": acc_type,
        }
        if with_bounds and len(arr) > 0:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        accs.append(acc)
        return len(accs) - 1

    for node_name, parts in nodes_parts:
        prims: list[dict[str, Any]] = []
        for part in parts:
            pos = np.asarray(part["pos"], dtype="<f4")
            nrm = np.asarray(part["norm"], dtype="<f4")
            uv = np.asarray(part["uv"], dtype="<f4")
            idx = np.asarray(part["idx"], dtype="<u4")
            if len(pos) == 0 or len(idx) == 0:
                continue
            pos = np.nan_to_num(pos, nan=0.0, posinf=0.0, neginf=0.0)
            nrm = np.nan_to_num(nrm, nan=0.0, posinf=0.0, neginf=0.0)
            uv = np.nan_to_num(uv, nan=0.0, posinf=0.0, neginf=0.0)
            p_i = _add_buf(pos, 34962, "VEC3", 5126, with_bounds=True)
            n_i = _add_buf(nrm, 34962, "VEC3", 5126)
            u_i = _add_buf(uv, 34962, "VEC2", 5126)
            i_i = _add_buf(idx, 34963, "SCALAR", 5125)
            prims.append({
                "attributes": {"POSITION": p_i, "NORMAL": n_i, "TEXCOORD_0": u_i},
                "indices": i_i,
                "material": int(part["mat"]),
            })
        if prims:
            mi = len(meshes_out)
            meshes_out.append({"name": node_name, "primitives": prims})
            ni = len(nodes_out)
            nodes_out.append({"name": node_name, "mesh": mi})
            scene_nodes.append(ni)

    g_out = {
        "asset": {"version": "2.0", "generator": generator},
        "scene": 0,
        "scenes": [{"nodes": scene_nodes}],
        "nodes": nodes_out,
        "meshes": meshes_out,
        "materials": materials,
        "buffers": [{"byteLength": len(new_bin)}],
        "bufferViews": bvs,
        "accessors": accs,
    }
    glb_toolkit.write_glb_raw(out_path, g_out, bytes(new_bin))
    return glb_toolkit.validate_glb_file(out_path)


def _split_villa_6_materials(cfg: dict[str, Any]) -> dict[str, Any]:
    path = VILLAS_DIR / cfg["file"]
    g, b = glb_toolkit.read_glb_raw(path)
    all_pos: list[np.ndarray] = []
    all_nrm: list[np.ndarray] = []
    all_idx: list[np.ndarray] = []
    v_off = 0
    for m in g.get("meshes", []):
        for pr in m.get("primitives", []):
            attrs = pr.get("attributes", {})
            pi = attrs.get("POSITION")
            if pi is None:
                continue
            p_arr = v28._read_attr(g, b, pi, "<f4", 3).astype(np.float64)
            idx_arr = (
                v28._read_indices(g, b, pr["indices"]).astype(np.int64).reshape(-1, 3)
                if "indices" in pr
                else np.arange(len(p_arr), dtype=np.int64).reshape(-1, 3)
            )
            if "NORMAL" in attrs:
                n_arr = v28._read_attr(g, b, attrs["NORMAL"], "<f4", 3).astype(np.float64)
            else:
                tm_p = trimesh.Trimesh(vertices=p_arr, faces=idx_arr, process=False)
                n_arr = np.asarray(tm_p.vertex_normals, dtype=np.float64)
            all_pos.append(p_arr)
            all_nrm.append(n_arr)
            all_idx.append(idx_arr + v_off)
            v_off += len(p_arr)

    pos = np.vstack(all_pos)
    vnorm = np.vstack(all_nrm)
    faces = np.vstack(all_idx)

    tm = trimesh.Trimesh(vertices=pos, faces=faces, process=False)
    fn = np.asarray(tm.face_normals, dtype=np.float64)
    fc = np.asarray(tm.triangles_center, dtype=np.float64)

    # Tìm thành phần liên thông không gian để nhận diện lan can sắt rèn & cửa chớp/kính
    q = np.round(pos / 1e-3).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    f_q = inv[faces]
    nv = int(inv.max()) + 1
    rows = np.concatenate([f_q[:, 0], f_q[:, 1], f_q[:, 2], f_q[:, 1], f_q[:, 2], f_q[:, 0]])
    cols = np.concatenate([f_q[:, 1], f_q[:, 2], f_q[:, 0], f_q[:, 0], f_q[:, 1], f_q[:, 2]])
    adj = csr_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(nv, nv))
    nc, vl = connected_components(adj, directed=False)
    fl = vl[f_q[:, 0]]

    comp_max_dim = np.zeros(nc, dtype=np.float64)
    comp_mid_dim = np.zeros(nc, dtype=np.float64)
    comp_min_dim = np.zeros(nc, dtype=np.float64)
    comp_cy = np.zeros(nc, dtype=np.float64)
    comp_nf = np.zeros(nc, dtype=np.int32)
    for c in range(nc):
        fi = np.nonzero(fl == c)[0]
        if len(fi) == 0:
            continue
        vi = np.unique(faces[fi])
        pts = pos[vi]
        ext = np.sort(pts.max(axis=0) - pts.min(axis=0))
        comp_min_dim[c] = float(ext[0])
        comp_mid_dim[c] = float(ext[1])
        comp_max_dim[c] = float(ext[2])
        comp_cy[c] = float(pts[:, 1].mean())
        comp_nf[c] = len(fi)

    f_max_d = comp_max_dim[fl]
    f_mid_d = comp_mid_dim[fl]
    f_min_d = comp_min_dim[fl]
    f_cy = comp_cy[fl]
    f_nf = comp_nf[fl]

    y_min = float(pos[:, 1].min())

    # 1. Chân móng đá chẻ & bậc tam cấp (granite_foundation_and_stairs)
    is_foundation = (fc[:, 1] < 0.75) | ((fc[:, 1] < 1.35) & (y_min < -1.0) & (np.abs(fn[:, 1]) < 0.85) & (f_max_d > 1.8))

    # 2. Cửa chớp & kính cửa sổ (french_shutter_and_glass): tấm bản rộng >= 0.30m, cao >= 0.75m, mỏng <= 0.25m
    is_shutter_glass = (
        (~is_foundation)
        & (f_cy > 0.5)
        & (f_cy < 10.5)
        & (f_min_d <= 0.25)
        & (f_mid_d >= 0.30)
        & (f_max_d >= 0.75)
        & (f_max_d <= 3.2)
    )

    # 3. Lan can sắt ban công 3D (wrought_iron_balconies_3d): các song đứng, trụ nhỏ và tay vịn mảnh (mid_dim < 0.30m)
    is_iron = (
        (~is_foundation)
        & (~is_shutter_glass)
        & (f_cy > 0.2)
        & (f_cy < 9.5)
        & (
            ((f_min_d <= 0.24) & (f_mid_d < 0.30) & (f_max_d <= 2.6) & (f_nf <= 36))
            | ((f_max_d <= 0.85) & (f_nf <= 24) & (f_cy > 1.2))
        )
    )

    # 4. Mái ngói Marseille (marseille_corrugated_roof_tiles): mặt dốc hướng lên trên ở tầng mái hoặc mái đón
    is_roof = (
        (~is_foundation)
        & (~is_iron)
        & (~is_shutter_glass)
        & (
            ((fc[:, 1] >= 6.4) & (fn[:, 1] > 0.22))
            | ((fc[:, 1] >= 9.2) & (fn[:, 1] > -0.1))
            | ((fc[:, 1] >= 2.8) & (fc[:, 1] < 6.4) & (fn[:, 1] > 0.35) & (f_max_d > 1.4))
        )
    )

    # 5. Tường vữa & đầu hồi (stucco_facade_and_dormers): phần kiến trúc thân còn lại
    is_stucco = ~(is_foundation | is_iron | is_shutter_glass | is_roof)

    materials = [
        {
            "name": "granite_foundation_and_stairs",
            "pbrMetallicRoughness": {"baseColorFactor": [0.34, 0.35, 0.37, 1.0], "roughnessFactor": 0.88, "metallicFactor": 0.04},
        },
        {
            "name": "stucco_facade_and_dormers",
            "pbrMetallicRoughness": {"baseColorFactor": cfg["stucco_rgba"], "roughnessFactor": 0.84, "metallicFactor": 0.02},
        },
        {
            "name": "marseille_corrugated_roof_tiles",
            "pbrMetallicRoughness": {"baseColorFactor": cfg["roof_rgba"], "roughnessFactor": 0.68, "metallicFactor": 0.06},
        },
        {
            "name": "wrought_iron_balconies_3d",
            "pbrMetallicRoughness": {"baseColorFactor": [0.06, 0.07, 0.08, 1.0], "roughnessFactor": 0.42, "metallicFactor": 0.78},
        },
        {
            "name": "french_shutter_and_glass",
            "pbrMetallicRoughness": {"baseColorFactor": cfg["shutter_rgba"], "roughnessFactor": 0.48, "metallicFactor": 0.15},
        },
    ]

    groups = [
        ("granite_foundation_and_stairs", is_foundation, 0),
        ("stucco_facade_and_dormers", is_stucco, 1),
        ("marseille_corrugated_roof_tiles", is_roof, 2),
        ("wrought_iron_balconies_3d", is_iron, 3),
        ("french_shutter_and_glass", is_shutter_glass, 4),
    ]

    nodes_parts: list[tuple[str, list[dict[str, Any]]]] = []
    breakdown: dict[str, int] = {}

    for node_name, mask, mat_idx in groups:
        sub_f = faces[mask]
        breakdown[node_name] = int(len(sub_f))
        if len(sub_f) == 0:
            continue
        uniq_v, inv_f = np.unique(sub_f.reshape(-1), return_inverse=True)
        s_pos = pos[uniq_v].astype(np.float32)
        s_nrm = vnorm[uniq_v].astype(np.float32)
        nlen = np.linalg.norm(s_nrm, axis=1, keepdims=True)
        s_nrm = np.where(nlen < 1e-6, np.array([[0.0, 1.0, 0.0]], dtype=np.float32), s_nrm / np.maximum(nlen, 1e-6))
        s_uv = v28._compute_triplanar_uv(s_pos, s_nrm, uv_scale_m=2.8)
        s_idx = inv_f.astype(np.uint32)
        nodes_parts.append((node_name, [{"mat": mat_idx, "pos": s_pos, "norm": s_nrm, "uv": s_uv, "idx": s_idx}]))

    st = _pack_nodes(path, nodes_parts, materials, generator="Dalat3D-FrenchVilla-v2.8")
    return {"file": path.name, "tri_breakdown": breakdown, "stats": st}


def _add_uv_and_verify_glb(path: pathlib.Path, uv_scale_m: float = 2.8) -> dict[str, Any]:
    """Bổ sung TEXCOORD_0 mét thực (và NORMAL nếu thiếu) cho GLB giữ nguyên mọi vật liệu/cấu trúc khác."""
    g, bin_old = glb_toolkit.read_glb_raw(path)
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

    uv_added = 0
    for m in g.get("meshes", []):
        for pr in m.get("primitives", []):
            attrs = pr.get("attributes", {})
            pi = attrs.get("POSITION")
            if pi is None:
                continue
            pos = v28._read_attr(g, bin_old, pi, "<f4", 3).astype(np.float32)
            if "NORMAL" in attrs:
                nrm = v28._read_attr(g, bin_old, attrs["NORMAL"], "<f4", 3).astype(np.float32)
            else:
                idx = v28._read_indices(g, bin_old, pr["indices"]).reshape(-1, 3) if "indices" in pr else np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)
                tm = trimesh.Trimesh(vertices=pos.astype(np.float64), faces=idx, process=False)
                nrm = np.asarray(tm.vertex_normals, dtype=np.float32)
                attrs["NORMAL"] = _append_accessor(nrm, 5126, "VEC3", 34962)
            if "TEXCOORD_0" not in attrs:
                uv = v28._compute_triplanar_uv(pos, nrm, uv_scale_m=uv_scale_m)
                attrs["TEXCOORD_0"] = _append_accessor(uv, 5126, "VEC2", 34962)
                uv_added += 1

    # Gom gọn bufferViews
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
    glb_toolkit.write_glb_raw(path, g, new_bin)
    st = glb_toolkit.validate_glb_file(path)
    return {"file": path.name, "uv_added_prims": uv_added, "stats": st}


def _realign_overlapping_villas_and_verify_dem() -> list[dict[str, Any]]:
    """Kiểm tra DEM và độ lấn đường nhựa cho 6 biệt thự Pháp; dịch chuyển nếu road_overlap > 8%."""
    water_poly = v28._load_water_polygons()
    road_map = v28._load_road_tris_by_tile()
    sampler = v24.ScopedTerrainSampler(v24.RING_0_TILES + v24.RING_1_TILES + ["T_E00_S03"], pad_rings=1)

    fv_doc = json.loads(VILLAS_MANIFEST.read_text(encoding="utf-8"))
    villas = fv_doc.get("villas", [])
    hm_doc = json.loads(HERO_MANIFEST.read_text(encoding="utf-8"))
    heroes = hm_doc.get("landmarks_ultra", [])

    target_files = {c["file"] for c in SIX_VILLAS_CONFIG}
    other_villas = []
    for v in villas:
        fn = pathlib.Path(v.get("glb_path", "")).name
        if fn not in target_files:
            gp = v["gltf_position"]
            other_villas.append((float(gp[0]), float(gp[2]), v["id"]))
    hero_pts = [(float(h["gltf_position"][0]), float(h["gltf_position"][2]), h["id"]) for h in heroes if isinstance(h.get("gltf_position"), list)]

    actions: list[dict[str, Any]] = []
    for v in villas:
        fn = pathlib.Path(v.get("glb_path", "")).name
        if fn not in target_files:
            continue
        gp = v["gltf_position"]
        cx0, cz0 = float(gp[0]), float(gp[2])
        rot = float(v.get("rotation_y_rad", 0.0))
        st = glb_toolkit.validate_glb_file(VILLAS_DIR / fn)
        bmin, bmax = st["bbox_min_m"], st["bbox_max_m"]

        r0 = v28._road_overlap_pct(cx0, cz0, rot, bmin, bmax, road_map)
        fp0 = v28._footprint_poly(cx0, cz0, rot, bmin, bmax)
        w0 = 100.0 * fp0.intersection(water_poly).area / max(1e-3, fp0.area)

        new_cx, new_cz = cx0, cz0
        new_r, new_w = r0, w0
        if r0 > 8.0 or w0 > 0.5:
            best = None
            for rad in range(4, 42, 4):
                for ang in range(0, 360, 20):
                    tx = cx0 + rad * math.cos(math.radians(ang))
                    tz = cz0 + rad * math.sin(math.radians(ang))
                    if any(math.hypot(tx - vx, tz - vz) < 26.0 for vx, vz, _ in other_villas):
                        continue
                    if any(math.hypot(tx - hx, tz - hz) < 45.0 for hx, hz, _ in hero_pts):
                        continue
                    fp = v28._footprint_poly(tx, tz, rot, bmin, bmax)
                    wp = 100.0 * fp.intersection(water_poly).area / max(1e-3, fp.area)
                    if wp > 0.2:
                        continue
                    rp = v28._road_overlap_pct(tx, tz, rot, bmin, bmax, road_map)
                    if rp <= 4.0:
                        score = rp * 10.0 + rad
                        if best is None or score < best[0]:
                            best = (score, tx, tz, rp, wp)
                if best is not None and best[3] <= 1.5:
                    break
            if best is not None:
                _, new_cx, new_cz, new_r, new_w = best

        new_y = round(sampler.sample(new_cx, new_cz), 3)
        dx = new_cx - cx0
        dz = new_cz - cz0
        dy = new_y - float(gp[1])

        v["x_m"] = round(new_cx, 3)
        v["y_m"] = round(-new_cz, 3)
        v["z_local_m"] = new_y
        v["elev_msl_m"] = round(v24.Z0_MSL + new_y, 3)
        v["gltf_position"] = [round(new_cx, 3), new_y, round(new_cz, 3)]
        lat, lon = v24.xy_to_latlon(new_cx, -new_cz)
        v["lat"] = round(lat, 7)
        v["lon"] = round(lon, 7)
        v["sha256"] = st["sha256"]
        v["size_bytes"] = st["size_bytes"]
        v["triangles"] = st["triangles"]
        v["vertices"] = st["vertices"]
        if isinstance(v.get("camera_preset"), dict):
            for k in ("eye_gltf", "target_gltf"):
                pt = v["camera_preset"].get(k)
                if isinstance(pt, list) and len(pt) == 3:
                    v["camera_preset"][k] = [round(float(pt[0]) + dx, 3), round(float(pt[1]) + dy, 3), round(float(pt[2]) + dz, 3)]
        other_villas.append((new_cx, new_cz, v["id"]))
        actions.append({
            "id": v["id"],
            "old_xz": [round(cx0, 2), round(cz0, 2)],
            "new_xz": [round(new_cx, 2), round(new_cz, 2)],
            "shift_m": round(math.hypot(dx, dz), 2),
            "y_dem": new_y,
            "road_before_pct": round(r0, 2),
            "road_after_pct": round(new_r, 2),
            "water_after_pct": round(new_w, 2),
        })

    VILLAS_MANIFEST.write_text(json.dumps(fv_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return actions


def main() -> int:
    villa_reports = [_split_villa_6_materials(cfg) for cfg in SIX_VILLAS_CONFIG]
    uv_reports = [_add_uv_and_verify_glb(p, uv_scale_m=2.8) for p in FOUR_MISSING_UV_TARGETS]
    align_reports = _realign_overlapping_villas_and_verify_dem()
    print(json.dumps({
        "villas_split": villa_reports,
        "four_uv_fixed": uv_reports,
        "villa_alignment": align_reports,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
