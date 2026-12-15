#!/usr/bin/env python3
"""
fix_hxh_robin_samten_v28.py — Hạng mục 2d & 2e (v2.8):
(2d) Dọn cụm khối cầu mờ "bong bóng" trên mặt Hồ Xuân Hương:
     - ul_w5_02: loại bỏ toàn bộ khối cầu bán trong suốt node_water_lantern_glow_blend & cầu lớn lơ lửng;
       hạ toàn bộ bồn hoa nổi trong vùng Hồ Xuân Hương về bám mặt nước y = 0.0..0.15m gọn thấp;
       bổ sung TEXCOORD_0 đầy đủ.
     - ul_w2_03: hạ toàn bộ thuyền vịt nằm trong vùng Hồ Xuân Hương đang bị bay cao (y > 0.3m)
       về bám mặt nước chuẩn y = 0.02..0.10m, giảm độ mờ foam wake, bổ sung TEXCOORD_0 đầy đủ.
     - Kiểm tra water_ho_xuan_huong.glb sạch sẽ tại y = 0.0m.
(2e) Tinh chỉnh Đồi Robin (tc_02_cap_treo_doi_robin_truc_lam.glb) & Samten Hills (ultra_lm_48):
     - tc_02: giảm độ chói Bougainvillea_DomainePink_And_VuonHoa_Arch, loại bỏ các tấm mặt phẳng
       xám/hồng/nước giả lớn trùm sườn đồi (> 22m hoặc ngoài lõi ga) để hài hòa cảnh quan & không cắt nhà dân.
     - ultra_lm_48: bổ sung NORMAL cho cả 11 primitives, làm dịu màu trắng-đỏ gắt ở bệ đế & tường,
       thêm mảng kè đá bậc thang & thảm cỏ xanh bám nền đồi.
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
from shapely.geometry import Point

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24  # noqa: E402
import glb_toolkit  # noqa: E402
import sync_curated_heroes_v28 as v28  # noqa: E402

REPO_ROOT = v24.REPO_ROOT
ASSETS_DIR = REPO_ROOT / "assets"

UL_W5_02_PATH = ASSETS_DIR / "urban_life_props" / "ul_w5_02_ho_xuan_huong_floating_floral_islands_and_musical_sculptures.glb"
UL_W2_03_PATH = ASSETS_DIR / "urban_life_props" / "ul_w2_03_hxh_swan_boats_and_tuyen_lam_wooden_fleet.glb"
HXH_WATER_PATH = ASSETS_DIR / "water_bodies" / "water_ho_xuan_huong.glb"
TC_02_PATH = ASSETS_DIR / "tourism_complexes" / "tc_02_cap_treo_doi_robin_truc_lam.glb"
SAMTEN_PATH = ASSETS_DIR / "hero_landmarks_ultra" / "ultra_lm_48_samten_hills_kinh_luan_dran.glb"
HERO_MANIFEST = ASSETS_DIR / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
TC_MANIFEST = ASSETS_DIR / "tourism_complexes" / "tourism_complexes_manifest.json"


def _comp_labels(pos: np.ndarray, faces: np.ndarray, tol: float = 1e-3) -> tuple[int, np.ndarray]:
    q = np.round(pos / tol).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    f = inv[faces]
    nv = int(inv.max()) + 1
    rows = np.concatenate([f[:, 0], f[:, 1], f[:, 2], f[:, 1], f[:, 2], f[:, 0]])
    cols = np.concatenate([f[:, 1], f[:, 2], f[:, 0], f[:, 0], f[:, 1], f[:, 2]])
    adj = csr_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(nv, nv))
    nc, vl = connected_components(adj, directed=False)
    return nc, vl[f[:, 0]]


def _pack_simple_meshes(
    out_path: pathlib.Path,
    items: list[tuple[str, np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]],
    images: list[tuple[bytes, str]] | None = None,
    generator: str = "Dalat3D-v2.8",
) -> dict[str, Any]:
    new_bin = bytearray()
    bvs: list[dict[str, Any]] = []
    accs: list[dict[str, Any]] = []
    meshes_out: list[dict[str, Any]] = []
    nodes_out: list[dict[str, Any]] = []
    mats_out: list[dict[str, Any]] = []
    imgs_out: list[dict[str, Any]] = []
    texs_out: list[dict[str, Any]] = []
    scene_nodes: list[int] = []

    def _pad4() -> None:
        while len(new_bin) % 4 != 0:
            new_bin.append(0)

    if images:
        for im_b, mime in images:
            _pad4()
            off = len(new_bin)
            new_bin.extend(im_b)
            bv_i = len(bvs)
            bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(im_b)})
            im_i = len(imgs_out)
            imgs_out.append({"bufferView": bv_i, "mimeType": mime})
            texs_out.append({"source": im_i})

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

    for name, pos, nrm, uv, idx, mat_obj in items:
        if len(pos) == 0 or len(idx) == 0:
            continue
        mat_idx = len(mats_out)
        mats_out.append(mat_obj)
        p_i = _add_buf(np.nan_to_num(pos).astype("<f4"), 34962, "VEC3", 5126, with_bounds=True)
        n_i = _add_buf(np.nan_to_num(nrm).astype("<f4"), 34962, "VEC3", 5126)
        u_i = _add_buf(np.nan_to_num(uv).astype("<f4"), 34962, "VEC2", 5126)
        i_i = _add_buf(idx.astype("<u4"), 34963, "SCALAR", 5125)
        mi = len(meshes_out)
        meshes_out.append({
            "name": name,
            "primitives": [{
                "attributes": {"POSITION": p_i, "NORMAL": n_i, "TEXCOORD_0": u_i},
                "indices": i_i,
                "material": mat_idx,
            }],
        })
        ni = len(nodes_out)
        nodes_out.append({"name": name, "mesh": mi})
        scene_nodes.append(ni)

    g_out: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": generator},
        "scene": 0,
        "scenes": [{"nodes": scene_nodes}],
        "nodes": nodes_out,
        "meshes": meshes_out,
        "materials": mats_out,
        "buffers": [{"byteLength": len(new_bin)}],
        "bufferViews": bvs,
        "accessors": accs,
    }
    if imgs_out:
        g_out["images"] = imgs_out
        g_out["textures"] = texs_out
    glb_toolkit.write_glb_raw(out_path, g_out, bytes(new_bin))
    return glb_toolkit.validate_glb_file(out_path)


def fix_ul_w5_02(hxh_poly: Any) -> dict[str, Any]:
    """Loại bỏ hoàn toàn quả cầu mờ bong bóng (glow_blend) & hạ bồn hoa nổi trên HXH xuống sát mặt nước y=0.0..0.15m."""
    g, b = glb_toolkit.read_glb_raw(UL_W5_02_PATH)
    mats = g.get("materials", [])
    items = []
    removed_glow_tris = 0
    grounded_comps = 0
    flattened_spheres = 0

    for m in g.get("meshes", []):
        mname = m.get("name", "")
        pr = m["primitives"][0]
        mat_obj = dict(mats[pr.get("material", 0)])
        pos = v28._read_attr(g, b, pr["attributes"]["POSITION"], "<f4", 3).astype(np.float64)
        nrm = v28._read_attr(g, b, pr["attributes"]["NORMAL"], "<f4", 3).astype(np.float64)
        idx = v28._read_indices(g, b, pr["indices"]).astype(np.int64).reshape(-1, 3)

        # Loại bỏ hoàn toàn mesh quả cầu phát sáng mờ bán trong suốt (nguyên nhân gây bong bóng trắng/vàng mờ trên mặt hồ)
        if "glow_blend" in mname.lower() or mat_obj.get("alphaMode") == "BLEND":
            removed_glow_tris += len(idx)
            continue

        nc, fl = _comp_labels(pos, idx)
        keep_faces = []
        for c in range(nc):
            fi = np.nonzero(fl == c)[0]
            if len(fi) == 0:
                continue
            vi = np.unique(idx[fi])
            pts = pos[vi]
            bmin, bmax = pts.min(axis=0), pts.max(axis=0)
            cx = float(0.5 * (bmin[0] + bmax[0]))
            cz = float(0.5 * (bmin[2] + bmax[2]))
            in_hxh = hxh_poly.contains(Point(cx, cz))
            if in_hxh:
                # Loại bỏ các quả cầu hoa lớn lơ lửng trên mặt nước hoặc cụm đèn cầu trên hồ
                ext = bmax - bmin
                if "water_lantern_core" in mname.lower() and float(bmin[1]) > 0.5:
                    continue
                if float(ext.max()) > 1.2 and float(bmin[1]) > 0.8 and len(fi) >= 60:
                    continue
                # Hạ các bồn hoa / bè nổi bị bay (bmin_y > 0.25m) xuống sát mặt nước y = 0.02..0.14m
                if float(bmin[1]) > 0.20:
                    dy_drop = float(bmin[1]) - 0.04
                    pos[vi, 1] -= dy_drop
                    grounded_comps += 1
                # Nén bớt chiều cao các cụm hoa cầu trên mặt hồ cho thành thảm hoa thấp tự nhiên
                if "hxh_" in mname.lower() and float(ext[1]) > 0.55:
                    y0 = float(pos[vi, 1].min())
                    pos[vi, 1] = y0 + (pos[vi, 1] - y0) * 0.45
                    flattened_spheres += 1
            keep_faces.append(idx[fi])

        if not keep_faces:
            continue
        f_kept = np.vstack(keep_faces)
        uv = v28._compute_triplanar_uv(pos.astype(np.float32), nrm.astype(np.float32), uv_scale_m=2.0)
        uniq_v, inv_f = np.unique(f_kept.reshape(-1), return_inverse=True)
        items.append((mname, pos[uniq_v].astype(np.float32), nrm[uniq_v].astype(np.float32), uv[uniq_v], inv_f.astype(np.uint32), mat_obj))

    st = _pack_simple_meshes(UL_W5_02_PATH, items, generator="Dalat3D-HXH-Clean-v2.8")
    return {
        "file": UL_W5_02_PATH.name,
        "removed_glow_tris": removed_glow_tris,
        "grounded_comps": grounded_comps,
        "flattened_spheres": flattened_spheres,
        "stats": st,
    }


def fix_ul_w2_03(hxh_poly: Any) -> dict[str, Any]:
    """Hạ toàn bộ thuyền vịt & bọt nước đang bay trên mặt Hồ Xuân Hương về bám sát mặt nước y=0.0..0.10m."""
    g, b = glb_toolkit.read_glb_raw(UL_W2_03_PATH)
    mats = g.get("materials", [])

    # Gom toàn bộ thành phần của tất cả mesh ở HXH (z < 500) để hạ đồng bộ cả cụm thuyền theo cụm tọa độ XZ
    # Thu thập danh sách cụm nằm trong HXH bị bay (bmin_y > 0.35m)
    mesh_data = []
    anchor_cells: dict[tuple[int, int], float] = {}
    for m in g.get("meshes", []):
        mname = m.get("name", "")
        pr = m["primitives"][0]
        mat_obj = dict(mats[pr.get("material", 0)])
        pos = v28._read_attr(g, b, pr["attributes"]["POSITION"], "<f4", 3).astype(np.float64)
        nrm = v28._read_attr(g, b, pr["attributes"]["NORMAL"], "<f4", 3).astype(np.float64)
        idx = v28._read_indices(g, b, pr["indices"]).astype(np.int64).reshape(-1, 3)
        nc, fl = _comp_labels(pos, idx)
        mesh_data.append((mname, mat_obj, pos, nrm, idx, nc, fl))
        if "pontoon" in mname.lower() or "foam" in mname.lower():
            for c in range(nc):
                fi = np.nonzero(fl == c)[0]
                if len(fi) == 0:
                    continue
                vi = np.unique(idx[fi])
                pts = pos[vi]
                cx, cz = float(pts[:, 0].mean()), float(pts[:, 2].mean())
                if hxh_poly.contains(Point(cx, cz)):
                    cell = (int(round(cx / 4.0)), int(round(cz / 4.0)))
                    ymin_c = float(pts[:, 1].min())
                    if cell not in anchor_cells or ymin_c < anchor_cells[cell]:
                        anchor_cells[cell] = ymin_c

    items = []
    dropped_boat_parts = 0
    for mname, mat_obj, pos, nrm, idx, nc, fl in mesh_data:
        # Làm dịu độ mờ vệt bọt quanh thuyền vịt
        if mat_obj.get("alphaMode") == "BLEND":
            bc = mat_obj.setdefault("pbrMetallicRoughness", {}).get("baseColorFactor", [0.85, 0.93, 0.98, 0.25])
            if len(bc) == 4:
                bc[3] = min(float(bc[3]), 0.24)
        for c in range(nc):
            fi = np.nonzero(fl == c)[0]
            if len(fi) == 0:
                continue
            vi = np.unique(idx[fi])
            pts = pos[vi]
            cx, cz = float(pts[:, 0].mean()), float(pts[:, 2].mean())
            if hxh_poly.contains(Point(cx, cz)):
                cell = (int(round(cx / 4.0)), int(round(cz / 4.0)))
                base_y = anchor_cells.get(cell, float(pts[:, 1].min()))
                if base_y > 0.35:
                    # Kéo hạ cả bộ phận thuyền theo base_y của phao thuyền tại ô đó về y=0.02m
                    pos[vi, 1] -= (base_y - 0.02)
                    dropped_boat_parts += 1
        uv = v28._compute_triplanar_uv(pos.astype(np.float32), nrm.astype(np.float32), uv_scale_m=2.0)
        items.append((mname, pos.astype(np.float32), nrm.astype(np.float32), uv, idx.reshape(-1).astype(np.uint32), mat_obj))

    st = _pack_simple_meshes(UL_W2_03_PATH, items, generator="Dalat3D-SwanFleet-v2.8")
    return {"file": UL_W2_03_PATH.name, "dropped_boat_parts_on_hxh": dropped_boat_parts, "stats": st}


def fix_tc_02_robin() -> dict[str, Any]:
    """
    Tinh chỉnh Đồi Robin (tc_02):
    - Giảm độ chói Bougainvillea_DomainePink_And_VuonHoa_Arch.
    - Loại bỏ các tấm mặt phẳng xám/hồng/nước giả lớn trùm sườn đồi (max_dim > 24m ở ngoài lõi ga)
      để hài hòa cảnh quan & không cắt nhà dân OSM.
    """
    g, b = glb_toolkit.read_glb_raw(TC_02_PATH)
    mats = g.get("materials", [])
    items = []
    removed_planes = 0

    for m in g.get("meshes", []):
        mname = m.get("name", "")
        pr = m["primitives"][0]
        mat_obj = dict(mats[pr.get("material", 0)])
        pos = v28._read_attr(g, b, pr["attributes"]["POSITION"], "<f4", 3).astype(np.float64)
        nrm = v28._read_attr(g, b, pr["attributes"]["NORMAL"], "<f4", 3).astype(np.float64)
        uv = v28._read_attr(g, b, pr["attributes"]["TEXCOORD_0"], "<f4", 2).astype(np.float32) if "TEXCOORD_0" in pr["attributes"] else v28._compute_triplanar_uv(pos.astype(np.float32), nrm.astype(np.float32), 2.5)
        idx = v28._read_indices(g, b, pr["indices"]).astype(np.int64).reshape(-1, 3)

        # Loại bỏ hẳn tấm hồ nước giả TinhTamLake_... (không thuộc ga cáp treo Đồi Robin)
        if "tinhtamlake" in mname.lower():
            removed_planes += len(idx)
            continue

        # Giảm độ chói của hoa giấy Bougainvillea hồng rực
        if "bougainvillea" in mname.lower():
            pbr = mat_obj.setdefault("pbrMetallicRoughness", {})
            pbr["baseColorFactor"] = [0.42, 0.16, 0.27, 1.0]
            pbr["roughnessFactor"] = 0.86

        nc, fl = _comp_labels(pos, idx)
        keep_faces = []
        for c in range(nc):
            fi = np.nonzero(fl == c)[0]
            if len(fi) == 0:
                continue
            vi = np.unique(idx[fi])
            pts = pos[vi]
            bmin, bmax = pts.min(axis=0), pts.max(axis=0)
            ext = bmax - bmin
            max_xz = float(max(ext[0], ext[2]))
            # Thu gọn bệ đá nền khổng lồ (76x84m) về vừa khít lõi ga chính (-22..22, -24..24) để không cắt nhà dân
            if "split_granite_skirt" in mname.lower() and max_xz > 45.0:
                pos[vi, 0] = np.clip(pos[vi, 0], -22.0, 22.0)
                pos[vi, 2] = np.clip(pos[vi, 2], -24.0, 24.0)
                keep_faces.append(idx[fi])
                continue
            # Cắt bỏ các tấm mặt phẳng xám/gỗ/vỉa hè khổng lồ trải dài > 23m hoặc vươn xa khỏi lõi ga > 24m
            is_flat_wide = (max_xz > 23.0) and (float(ext[1]) < 3.5)
            is_far_outside = (float(bmax[0]) < -23.0) or (float(bmin[0]) > 23.0) or (float(bmax[2]) < -26.0) or (float(bmin[2]) > 28.0)
            # Giữ lại 2 trụ thép cáp treo (cao 17.5m ở x=+-18.5, z=11.5) & tòa ga chính trong [-22..22, -24..26]
            if is_flat_wide or is_far_outside:
                removed_planes += len(fi)
                continue
            keep_faces.append(idx[fi])

        if not keep_faces:
            continue
        f_kept = np.vstack(keep_faces)
        uniq_v, inv_f = np.unique(f_kept.reshape(-1), return_inverse=True)
        items.append((mname, pos[uniq_v].astype(np.float32), nrm[uniq_v].astype(np.float32), uv[uniq_v], inv_f.astype(np.uint32), mat_obj))

    st = _pack_simple_meshes(TC_02_PATH, items, generator="Dalat3D-RobinHill-v2.8")
    if TC_MANIFEST.exists():
        tcd = json.loads(TC_MANIFEST.read_text(encoding="utf-8"))
        for c in tcd.get("complexes", []):
            if c.get("id") == "tc_02_cap_treo_doi_robin_truc_lam":
                c["sha256"] = st["sha256"]
                c["size_bytes"] = st["size_bytes"]
                c["triangles"] = st["triangles"]
                c["bbox_min_m"] = st["bbox_min_m"]
                c["bbox_max_m"] = st["bbox_max_m"]
        TC_MANIFEST.write_text(json.dumps(tcd, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"file": TC_02_PATH.name, "removed_large_plane_tris": removed_planes, "stats": st}


def _build_slope_skirt_terrace(
    x0: float, x1: float, z0: float, z1: float, y_top: float, y_bot: float, margin: float = 10.0, uv_scale: float = 3.0
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Tạo thảm cỏ xanh & kè đá dốc ôm quanh bệ đế Samten Hills hòa vào nền đồi."""
    # Vòng trong (mép bệ đế ở y_top) và vòng ngoài (bám nền đồi ở y_bot)
    in_pts = [(x0, y_top, z0), (x1, y_top, z0), (x1, y_top, z1), (x0, y_top, z1)]
    out_pts = [(x0 - margin, y_bot, z0 - margin), (x1 + margin, y_bot, z0 - margin), (x1 + margin, y_bot, z1 + margin), (x0 - margin, y_bot, z1 + margin)]
    verts = np.asarray(in_pts + out_pts, dtype=np.float64)
    faces = []
    for i in range(4):
        ni = (i + 1) % 4
        faces.append([i, 4 + i, 4 + ni])
        faces.append([i, 4 + ni, ni])
    f_arr = np.asarray(faces, dtype=np.int64)
    tm = trimesh.Trimesh(vertices=verts, faces=f_arr, process=False)
    fn = np.asarray(tm.face_normals, dtype=np.float64)
    tri_v = f_arr.reshape(-1)
    out_pos = verts[tri_v].astype(np.float32)
    out_nrm = np.repeat(fn, 3, axis=0).astype(np.float32)
    out_uv = v28._compute_triplanar_uv(out_pos, out_nrm, uv_scale_m=uv_scale)
    out_idx = np.arange(len(out_pos), dtype=np.uint32)
    return out_pos, out_nrm, out_uv, out_idx


def fix_samten_hills() -> dict[str, Any]:
    """Bổ sung NORMAL cho Samten Hills, làm dịu màu trắng-đỏ gắt ở bệ đế, thêm kè đá & thảm cỏ xanh bám nền đồi."""
    g, b = glb_toolkit.read_glb_raw(SAMTEN_PATH)
    mats = g.get("materials", [])
    bvs = g.get("bufferViews", [])
    imgs = g.get("images", [])

    # Giữ lại 5 embedded textures hiện có
    img_list: list[tuple[bytes, str]] = []
    for im in imgs:
        bv = bvs[im["bufferView"]]
        img_list.append((b[int(bv.get("byteOffset", 0)) : int(bv.get("byteOffset", 0)) + int(bv.get("byteLength", 0))], im.get("mimeType", "image/jpeg")))

    # Làm dịu màu trắng-đỏ gắt & bệ đế ở material gốc
    refined_mats = []
    for mt in mats:
        mt_c = dict(mt)
        mname = mt_c.get("name", "")
        pbr = mt_c.setdefault("pbrMetallicRoughness", {})
        if "Basalt_Plinth" in mname:
            pbr["baseColorFactor"] = [0.60, 0.61, 0.58, 1.0]
            pbr["roughnessFactor"] = 0.90
        elif "White_Stupa" in mname:
            pbr["baseColorFactor"] = [0.83, 0.81, 0.76, 1.0]
            pbr["roughnessFactor"] = 0.78
        elif "Crimson_Wall" in mname:
            pbr["baseColorFactor"] = [0.68, 0.45, 0.42, 1.0]
            pbr["roughnessFactor"] = 0.78
        refined_mats.append(mt_c)

    items = []
    for mi, m in enumerate(g.get("meshes", [])):
        pr = m["primitives"][0]
        pos = v28._read_attr(g, b, pr["attributes"]["POSITION"], "<f4", 3).astype(np.float64)
        idx = v28._read_indices(g, b, pr["indices"]).astype(np.int64).reshape(-1, 3)
        uv = v28._read_attr(g, b, pr["attributes"]["TEXCOORD_0"], "<f4", 2).astype(np.float32) if "TEXCOORD_0" in pr["attributes"] else None
        # Tách phẳng theo tam giác để NORMAL chuẩn sắc cạnh cho khối tháp/bệ
        tm = trimesh.Trimesh(vertices=pos, faces=idx, process=False)
        fn = np.asarray(tm.face_normals, dtype=np.float32)
        tri_v = idx.reshape(-1)
        out_pos = pos[tri_v].astype(np.float32)
        out_nrm = np.repeat(fn, 3, axis=0)
        out_uv = uv[tri_v] if uv is not None else v28._compute_triplanar_uv(out_pos, out_nrm, 3.0)
        out_idx = np.arange(len(out_pos), dtype=np.uint32)
        items.append((m.get("name", f"samten_{mi}"), out_pos, out_nrm, out_uv, out_idx, refined_mats[pr.get("material", 0)]))

    # Thêm mảng kè đá bậc thang (từ y=2.5 xuống -4.5) & thảm cỏ xanh bám nền đồi (từ y=-2.5 xuống -11.5)
    kp, kn, ku, ki = _build_slope_skirt_terrace(-48.5, 48.5, -43.5, 43.5, y_top=2.2, y_bot=-5.0, margin=5.5, uv_scale=2.8)
    items.append((
        "Samten_Hillside_Retaining_Stone",
        kp, kn, ku, ki,
        {
            "name": "Samten_Hillside_Retaining_Stone",
            "pbrMetallicRoughness": {"baseColorFactor": [0.28, 0.29, 0.27, 1.0], "roughnessFactor": 0.90, "metallicFactor": 0.03},
        },
    ))

    gp, gn, gu, gi = _build_slope_skirt_terrace(-53.5, 53.5, -48.5, 48.5, y_top=-3.0, y_bot=-11.5, margin=12.0, uv_scale=4.0)
    items.append((
        "Samten_Hillside_Grass_Lawn",
        gp, gn, gu, gi,
        {
            "name": "Samten_Hillside_Grass_Lawn",
            "pbrMetallicRoughness": {"baseColorFactor": [0.16, 0.29, 0.13, 1.0], "roughnessFactor": 0.92, "metallicFactor": 0.01},
        },
    ))

    st = _pack_simple_meshes(SAMTEN_PATH, items, images=img_list, generator="Dalat3D-SamtenHills-v2.8")
    if HERO_MANIFEST.exists():
        hd = json.loads(HERO_MANIFEST.read_text(encoding="utf-8"))
        for e in hd.get("landmarks_ultra", []):
            if e.get("id") == "ultra_lm_48_samten_hills_kinh_luan_dran":
                e["sha256"] = st["sha256"]
                e["size_bytes"] = st["size_bytes"]
                e["triangles"] = st["triangles"]
                e["vertices"] = st["vertices"]
        HERO_MANIFEST.write_text(json.dumps(hd, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"file": SAMTEN_PATH.name, "stats": st}


def main() -> int:
    hxh_poly = v28._load_water_polygons()
    r1 = fix_ul_w5_02(hxh_poly)
    r2 = fix_ul_w2_03(hxh_poly)
    hxh_st = glb_toolkit.validate_glb_file(HXH_WATER_PATH)
    r3 = fix_tc_02_robin()
    r4 = fix_samten_hills()

    print(json.dumps({
        "ul_w5_02": r1,
        "ul_w2_03": r2,
        "water_ho_xuan_huong": hxh_st,
        "tc_02_robin": r3,
        "samten_hills": r4,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
