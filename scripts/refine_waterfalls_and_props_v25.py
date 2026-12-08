#!/usr/bin/env python3
"""
refine_waterfalls_and_props_v25.py — Bước 1.2 kế hoạch v2.5 tại D:\dalat-3d-simulation:
1. Thu nhỏ quả cầu glow_blend / halo_blend khổng lồ trong ul_w5_02, ul_w4_02, ul_w4_03.
2. Làm giàu chi tiết hình học & vật liệu tự nhiên cho 2 hẻm đá thác Cam Ly & Datanla
   (KHÔNG chạm Mat_Waterfall_Plunge_Foam_PBR / mặt nước).
3. Cập nhật api/road-sidewalk-props.json vùng T_E00_N00 từ road_props_T_E00_N00_v25.json
   và lọc bỏ đèn đường trùng lặp (< 9.0m) với cột đèn Pháp trong ul_w3_03.
4. Kiểm định validate_glb_file cho cả 6 tệp GLB đã sửa và xuất báo cáo chi tiết.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import pathlib
import sys
from typing import Any

import numpy as np
import trimesh
from PIL import Image
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit  # noqa: E402

PROPS_T_E00_N00_V25 = pathlib.Path(
    r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\shards_v24\road_props_T_E00_N00_v25.json"
)
ROAD_PROPS_API = REPO_ROOT / "api" / "road-sidewalk-props.json"
ROAD_T_E00_N00_GLB = REPO_ROOT / "assets" / "osm_true_roads_hydro" / "osm_real_roads_T_E00_N00.glb"

UL_W5_02_GLB = (
    REPO_ROOT
    / "assets"
    / "urban_life_props"
    / "ul_w5_02_ho_xuan_huong_floating_floral_islands_and_musical_sculptures.glb"
)
UL_W4_02_GLB = (
    REPO_ROOT / "assets" / "urban_life_props" / "ul_w4_02_horizon_coffee_pine_valley_ba_thang_tu.glb"
)
UL_W4_03_GLB = (
    REPO_ROOT / "assets" / "urban_life_props" / "ul_w4_03_me_linh_coffee_garden_ta_nung_terrace.glb"
)
UL_W3_03_GLB = (
    REPO_ROOT / "assets" / "urban_life_props" / "ul_w3_03_french_5globe_lamps_and_cast_iron_benches.glb"
)
CAMLY_GLB = REPO_ROOT / "assets" / "natural_wonders_pbr" / "cliff_thac_cam_ly_heritage_gorge.glb"
DATANLA_GLB = REPO_ROOT / "assets" / "natural_wonders_pbr" / "cliff_thac_datanla_alpine_coaster.glb"

_COMP_DTYPE = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
_TYPE_COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _read_accessor(g: dict[str, Any], bin_bytes: bytes, acc_idx: int) -> np.ndarray:
    acc = g["accessors"][acc_idx]
    bv = g["bufferViews"][acc["bufferView"]]
    dtype = _COMP_DTYPE[acc["componentType"]]
    ncomp = _TYPE_COUNT[acc["type"]]
    count = int(acc["count"])
    item_bytes = np.dtype(dtype).itemsize * ncomp
    stride = int(bv.get("byteStride", item_bytes))
    off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    if stride == item_bytes:
        arr = np.frombuffer(bin_bytes, dtype=dtype, count=count * ncomp, offset=off)
        return arr.reshape(count, ncomp).copy() if ncomp > 1 else arr.copy()
    raw = np.frombuffer(bin_bytes, dtype=np.uint8, count=count * stride, offset=off).reshape(count, stride)
    arr = np.frombuffer(raw[:, :item_bytes].tobytes(), dtype=dtype)
    return arr.reshape(count, ncomp).copy() if ncomp > 1 else arr.copy()


def _spatial_face_components(
    vertices: np.ndarray, faces: np.ndarray, tol: float = 1e-4
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Nhóm các tam giác thành thành phần liên thông không gian (bất chấp đỉnh bị tách flat/UV)."""
    q = np.round(vertices / tol).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    f = inv[faces]
    n_v = int(inv.max()) + 1
    rows = np.concatenate([f[:, 0], f[:, 1], f[:, 2], f[:, 1], f[:, 2], f[:, 0]])
    cols = np.concatenate([f[:, 1], f[:, 2], f[:, 0], f[:, 0], f[:, 1], f[:, 2]])
    adj = csr_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(n_v, n_v))
    n_comp, v_labels = connected_components(adj, directed=False)
    f_labels = v_labels[f[:, 0]]
    out: list[tuple[np.ndarray, np.ndarray]] = []
    for c in range(n_comp):
        f_mask = f_labels == c
        if not np.any(f_mask):
            continue
        f_idx = np.nonzero(f_mask)[0]
        v_idx = np.unique(faces[f_idx])
        out.append((v_idx, f_idx))
    return out


def _rebuild_glb_with_replacements(
    path: pathlib.Path,
    mesh_updates: dict[str, dict[str, np.ndarray]] | None = None,
    material_updates: dict[str, dict[str, Any]] | None = None,
    image_updates: dict[int, tuple[bytes, str]] | None = None,
) -> dict[str, Any]:
    """
    Cập nhật có chọn lọc dữ liệu mesh (POSITION/NORMAL/TEXCOORD_0/indices), material và image
    trong GLB gốc mà giữ nguyên 100% các node, mesh, material, texture khác.
    """
    g, bin_old = glb_toolkit.read_glb_raw(path)
    mesh_updates = mesh_updates or {}
    material_updates = material_updates or {}
    image_updates = image_updates or {}

    for mat in g.get("materials", []):
        mname = mat.get("name", "")
        if mname in material_updates:
            upd = material_updates[mname]
            pbr = mat.setdefault("pbrMetallicRoughness", {})
            for k in ("baseColorFactor", "roughnessFactor", "metallicFactor"):
                if k in upd:
                    pbr[k] = upd[k]

    # Thu thập dữ liệu thô của toàn bộ bufferViews trước, sau đó thay thế các accessor của mesh được sửa
    bvs = g.get("bufferViews", [])
    bv_chunks: list[bytes] = []
    for bv in bvs:
        off = int(bv.get("byteOffset", 0))
        ln = int(bv.get("byteLength", 0))
        bv_chunks.append(bin_old[off : off + ln])

    for im_idx, (img_bytes, mime) in image_updates.items():
        im = g["images"][im_idx]
        bv_idx = im["bufferView"]
        bv_chunks[bv_idx] = img_bytes
        bvs[bv_idx]["byteLength"] = len(img_bytes)
        im["mimeType"] = mime

    accs = g.get("accessors", [])

    def _append_bv(data: bytes, target: int | None = None) -> int:
        bv_obj: dict[str, Any] = {"buffer": 0, "byteOffset": 0, "byteLength": len(data)}
        if target is not None:
            bv_obj["target"] = target
        bvs.append(bv_obj)
        bv_chunks.append(data)
        return len(bvs) - 1

    def _make_accessor(
        arr: np.ndarray,
        comp_type: int,
        acc_type: str,
        target: int,
        with_minmax: bool = False,
    ) -> int:
        raw = np.ascontiguousarray(arr).tobytes()
        bv_idx = _append_bv(raw, target=target)
        acc_obj: dict[str, Any] = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": comp_type,
            "count": int(len(arr)),
            "type": acc_type,
        }
        if with_minmax:
            acc_obj["min"] = [float(x) for x in arr.min(axis=0)]
            acc_obj["max"] = [float(x) for x in arr.max(axis=0)]
        accs.append(acc_obj)
        return len(accs) - 1

    for mesh in g.get("meshes", []):
        mname = mesh.get("name", "")
        if mname not in mesh_updates:
            continue
        upd = mesh_updates[mname]
        prim = mesh["primitives"][0]
        attrs = prim["attributes"]

        if "POSITION" in upd:
            pos = np.asarray(upd["POSITION"], dtype="<f4")
            attrs["POSITION"] = _make_accessor(pos, 5126, "VEC3", 34962, with_minmax=True)
        if "NORMAL" in upd:
            norm = np.asarray(upd["NORMAL"], dtype="<f4")
            attrs["NORMAL"] = _make_accessor(norm, 5126, "VEC3", 34962)
        if "TEXCOORD_0" in upd:
            uv = np.asarray(upd["TEXCOORD_0"], dtype="<f4")
            attrs["TEXCOORD_0"] = _make_accessor(uv, 5126, "VEC2", 34962)
        if "indices" in upd:
            idx = np.asarray(upd["indices"]).reshape(-1)
            if int(idx.max()) <= 65535:
                prim["indices"] = _make_accessor(idx.astype("<u2"), 5123, "SCALAR", 34963)
            else:
                prim["indices"] = _make_accessor(idx.astype("<u4"), 5125, "SCALAR", 34963)

    # Nén lại chỉ các bufferView còn được accessor hoặc image tham chiếu (dọn rác bufferView cũ không còn dùng)
    used_bvs: set[int] = set()
    for im in g.get("images", []):
        if "bufferView" in im:
            used_bvs.add(int(im["bufferView"]))
    for acc in accs:
        if "bufferView" in acc:
            used_bvs.add(int(acc["bufferView"]))

    old_to_new_bv: dict[int, int] = {}
    new_bvs: list[dict[str, Any]] = []
    new_bin_parts: list[bytes] = []
    cur_off = 0
    for old_idx in sorted(used_bvs):
        bv_obj = dict(bvs[old_idx])
        chunk = bv_chunks[old_idx]
        bv_obj["byteOffset"] = cur_off
        bv_obj["byteLength"] = len(chunk)
        padded = glb_toolkit.pad4(chunk, b"\x00")
        new_bin_parts.append(padded)
        cur_off += len(padded)
        old_to_new_bv[old_idx] = len(new_bvs)
        new_bvs.append(bv_obj)

    for im in g.get("images", []):
        if "bufferView" in im:
            im["bufferView"] = old_to_new_bv[int(im["bufferView"])]
    for acc in accs:
        if "bufferView" in acc:
            acc["bufferView"] = old_to_new_bv[int(acc["bufferView"])]

    g["bufferViews"] = new_bvs
    new_bin = b"".join(new_bin_parts)
    if g.get("buffers"):
        g["buffers"][0]["byteLength"] = len(new_bin)

    tmp_path = path.with_suffix(".tmp_v25.glb")
    glb_toolkit.write_glb_raw(tmp_path, g, new_bin)
    stats = glb_toolkit.optimize_glb_textures_and_pack(tmp_path, path, max_dim=512, jpeg_quality=84)
    if tmp_path.exists():
        tmp_path.unlink()
    return stats


def _load_mesh_arrays(g: dict[str, Any], bin_bytes: bytes, mesh_name: str) -> tuple[np.ndarray, np.ndarray]:
    for mesh in g.get("meshes", []):
        if mesh.get("name") == mesh_name:
            prim = mesh["primitives"][0]
            pos = _read_accessor(g, bin_bytes, prim["attributes"]["POSITION"]).astype(np.float64)
            if "indices" in prim:
                faces = _read_accessor(g, bin_bytes, prim["indices"]).astype(np.int64).reshape(-1, 3)
            else:
                faces = np.arange(len(pos), dtype=np.int64).reshape(-1, 3)
            return pos, faces
    raise KeyError(f"Không tìm thấy mesh '{mesh_name}'")


def _scale_glow_components(
    pos: np.ndarray,
    faces: np.ndarray,
    mode: str,
) -> tuple[np.ndarray, dict[str, Any]]:
    """
    Thu nhỏ từng thành phần không gian quanh trọng tâm riêng:
    - mode='ul_w5_02_glow': cụm <= 1.25m dùng tỷ lệ 0.34x; cụm khổng lồ > 1.25m (3.1m/3.8m) thu về <= 0.42m.
    - mode='ul_w5_02_core': giữ nguyên <= 0.38m; cụm > 0.38m thu gọn về 0.33-0.36m để lọt gọn trong glow.
    - mode='max_042': giữ nguyên <= 0.42m; cụm > 0.42m thu về 0.40m.
    """
    comps = _spatial_face_components(pos, faces, tol=1e-4)
    new_pos = pos.copy()
    before_dims: list[float] = []
    after_dims: list[float] = []
    scaled_count = 0

    for v_idx, _ in comps:
        pts = pos[v_idx]
        bmin = pts.min(axis=0)
        bmax = pts.max(axis=0)
        ext = bmax - bmin
        max_dim = float(ext.max())
        before_dims.append(max_dim)
        center = 0.5 * (bmin + bmax)

        scale = 1.0
        if mode == "ul_w5_02_glow":
            if 0.45 < max_dim <= 1.25:
                scale = 0.34
            elif max_dim > 1.25:
                scale = 0.42 / max_dim
        elif mode == "ul_w5_02_core":
            if max_dim > 0.45:
                scale = 0.36 / max_dim
            elif max_dim > 0.38:
                scale = 0.33 / max_dim
        elif mode == "max_042":
            if max_dim > 0.42:
                scale = 0.40 / max_dim

        if abs(scale - 1.0) > 1e-6:
            new_pos[v_idx] = center + scale * (pts - center)
            scaled_count += 1
        after_ext = new_pos[v_idx].max(axis=0) - new_pos[v_idx].min(axis=0)
        after_dims.append(float(after_ext.max()))

    info = {
        "components": len(comps),
        "scaled_components": scaled_count,
        "before_min_m": round(min(before_dims), 4),
        "before_max_m": round(max(before_dims), 4),
        "after_min_m": round(min(after_dims), 4),
        "after_max_m": round(max(after_dims), 4),
    }
    return new_pos, info


def process_urban_life_glows() -> dict[str, Any]:
    reports: dict[str, Any] = {}

    # 1. ul_w5_02
    g5, b5 = glb_toolkit.read_glb_raw(UL_W5_02_GLB)
    glow_pos, glow_faces = _load_mesh_arrays(g5, b5, "node_water_lantern_glow_blend")
    glow_new, glow_info = _scale_glow_components(glow_pos, glow_faces, "ul_w5_02_glow")
    core_pos, core_faces = _load_mesh_arrays(g5, b5, "node_water_lantern_core")
    core_new, core_info = _scale_glow_components(core_pos, core_faces, "ul_w5_02_core")
    st5 = _rebuild_glb_with_replacements(
        UL_W5_02_GLB,
        mesh_updates={
            "node_water_lantern_glow_blend": {"POSITION": glow_new},
            "node_water_lantern_core": {"POSITION": core_new},
        },
    )
    reports["ul_w5_02"] = {"glow_blend": glow_info, "lantern_core": core_info, "glb": st5}

    # 2. ul_w4_02
    g42, b42 = glb_toolkit.read_glb_raw(UL_W4_02_GLB)
    h_pos, h_faces = _load_mesh_arrays(g42, b42, "node_horizon_light_halo_blend")
    h_new, h_info = _scale_glow_components(h_pos, h_faces, "max_042")
    st42 = _rebuild_glb_with_replacements(
        UL_W4_02_GLB,
        mesh_updates={"node_horizon_light_halo_blend": {"POSITION": h_new}},
    )
    reports["ul_w4_02"] = {"halo_blend": h_info, "glb": st42}

    # 3. ul_w4_03
    g43, b43 = glb_toolkit.read_glb_raw(UL_W4_03_GLB)
    m_pos, m_faces = _load_mesh_arrays(g43, b43, "node_melinh_bulb_halo_blend")
    m_new, m_info = _scale_glow_components(m_pos, m_faces, "max_042")
    st43 = _rebuild_glb_with_replacements(
        UL_W4_03_GLB,
        mesh_updates={"node_melinh_bulb_halo_blend": {"POSITION": m_new}},
    )
    reports["ul_w4_03"] = {"halo_blend": m_info, "glb": st43}

    return reports


def _fbm_rock_displacement(pts: np.ndarray, seed_offset: float = 0.0) -> np.ndarray:
    """Nhiễu hữu cơ đa tần tất định theo tọa độ không gian thế giới (x, y, z)."""
    x = pts[:, 0] + seed_offset
    y = pts[:, 1] + seed_offset * 0.37
    z = pts[:, 2] - seed_offset * 0.71
    n1 = (
        np.sin(x * 0.23 + z * 0.19 + y * 0.14) * np.cos(z * 0.27 - x * 0.16)
        + 0.65 * np.sin(x * 0.51 - y * 0.43 + z * 0.39)
        + 0.35 * np.cos(x * 1.13 + z * 1.07 - y * 0.89)
    ) / 2.0
    n2 = (
        np.cos(x * 0.31 - z * 0.29 + y * 0.22) * np.sin(x * 0.41 + y * 0.33)
        + 0.5 * np.sin(z * 0.87 + x * 0.73)
    ) / 1.5
    n3 = (
        np.sin(y * 0.61 + x * 0.29 - z * 0.37)
        + 0.45 * np.cos(x * 1.37 - z * 1.29 + y * 0.95)
    ) / 1.45
    return np.column_stack([n1, n3 * 0.65, n2])


def _compute_smooth_normals_and_triplanar_uv(
    vertices: np.ndarray, faces: np.ndarray, uv_scale_m: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Tính smooth vertex normals từ lưới liền đỉnh trước khi tách đỉnh theo trục chiếu UV dominant
    của từng tam giác, giúp UV chuẩn mét không bị kéo dãn ở vách đứng mà vẫn giữ shading mượt.
    """
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    v_norms = np.asarray(mesh.vertex_normals, dtype=np.float64)
    bad = ~np.all(np.isfinite(v_norms), axis=1) | (np.linalg.norm(v_norms, axis=1) < 1e-8)
    if np.any(bad):
        v_norms[bad] = np.array([0.0, 1.0, 0.0])

    fn = np.asarray(mesh.face_normals, dtype=np.float64)
    abs_fn = np.abs(fn)
    # 0 -> chiếu XZ (mặt nằm), 1 -> chiếu ZY (vách X), 2 -> chiếu XY (vách Z)
    dom = np.zeros(len(faces), dtype=np.int32)
    mask_x = (abs_fn[:, 0] >= abs_fn[:, 1]) & (abs_fn[:, 0] >= abs_fn[:, 2])
    mask_z = (~mask_x) & (abs_fn[:, 2] >= abs_fn[:, 1])
    dom[mask_x] = 1
    dom[mask_z] = 2

    # Gán cặp (vertex_index, dominant_axis) để chỉ tách các đỉnh nằm trên đường nối giữa 2 hướng chiếu
    tri_v = faces.reshape(-1)
    tri_dom = np.repeat(dom, 3)
    keys = tri_v * 4 + tri_dom
    uniq_keys, inv = np.unique(keys, return_inverse=True)

    u_vidx = uniq_keys // 4
    u_dom = uniq_keys % 4

    out_pos = vertices[u_vidx].astype(np.float32)
    out_norm = v_norms[u_vidx].astype(np.float32)
    out_uv = np.zeros((len(u_vidx), 2), dtype=np.float32)

    m0 = u_dom == 0
    m1 = u_dom == 1
    m2 = u_dom == 2
    out_uv[m0, 0] = out_pos[m0, 0] / uv_scale_m
    out_uv[m0, 1] = out_pos[m0, 2] / uv_scale_m
    out_uv[m1, 0] = out_pos[m1, 2] / uv_scale_m
    out_uv[m1, 1] = out_pos[m1, 1] / uv_scale_m
    out_uv[m2, 0] = out_pos[m2, 0] / uv_scale_m
    out_uv[m2, 1] = out_pos[m2, 1] / uv_scale_m

    out_faces = inv.reshape(-1, 3)
    return out_pos, out_norm, out_uv, out_faces


def _subdivide_capped(vertices: np.ndarray, faces: np.ndarray, start_max_edge: float, max_tris: int) -> tuple[np.ndarray, np.ndarray]:
    edge = start_max_edge
    v_cur, f_cur = vertices, faces
    for _ in range(5):
        try:
            v_try, f_try = trimesh.remesh.subdivide_to_size(v_cur, f_cur, max_edge=edge, max_iter=10)
            if len(f_try) <= max_tris:
                return v_try, f_try
        except ValueError:
            pass
        edge *= 1.35
    return v_cur, f_cur


def process_cam_ly_cliff() -> dict[str, Any]:
    g, b = glb_toolkit.read_glb_raw(CAMLY_GLB)
    targets = [
        ("CamLy_Heritage_Gorge_Mat_CamLy_Granite_Cliff_PBR", 1.7),
        ("CamLy_Heritage_Gorge_Mat_CamLy_Mossy_Rock_PBR", 4.3),
    ]
    mesh_updates: dict[str, dict[str, np.ndarray]] = {}
    mesh_stats: dict[str, Any] = {}

    for mname, seed_off in targets:
        pos0, faces0 = _load_mesh_arrays(g, b, mname)
        m_merged = trimesh.Trimesh(vertices=pos0, faces=faces0, process=False)
        m_merged.merge_vertices(merge_tex=True, merge_norm=True)

        cur_max_edge = float(m_merged.edges_unique_length.max()) if len(m_merged.edges_unique_length) else 0.0
        if cur_max_edge <= 3.25 and len(faces0) > 2500:
            # Đã được chia nhỏ và biến dạng ở lần chạy trước
            mesh_stats[mname] = {
                "tris_before": int(len(faces0)),
                "tris_after": int(len(faces0)),
                "verts_after": int(len(pos0)),
                "note": "already_refined",
            }
            continue

        v_sub, f_sub = _subdivide_capped(m_merged.vertices, m_merged.faces, start_max_edge=3.2, max_tris=17500)
        bmin = v_sub.min(axis=0)
        bmax = v_sub.max(axis=0)
        span = np.maximum(bmax - bmin, 1e-3)
        rel = (v_sub - bmin) / span
        edge_dist = np.minimum(rel, 1.0 - rel).min(axis=1)
        t_fade = np.clip(edge_dist / 0.10, 0.0, 1.0)
        fade = t_fade * t_fade * (3.0 - 2.0 * t_fade)

        disp_vec = _fbm_rock_displacement(v_sub, seed_offset=seed_off)
        # Biên độ 0.15 - 0.42m tùy độ lớn nhiễu (scale vector để đỉnh biến dạng nằm trong dải tự nhiên)
        amp = 0.285 + 0.135 * np.sin(v_sub[:, 0] * 0.17 + v_sub[:, 2] * 0.21 + seed_off)
        v_disp = v_sub + disp_vec * amp[:, None] * fade[:, None]

        out_pos, out_norm, out_uv, out_faces = _compute_smooth_normals_and_triplanar_uv(
            v_disp, f_sub, uv_scale_m=2.4
        )
        mesh_updates[mname] = {
            "POSITION": out_pos,
            "NORMAL": out_norm,
            "TEXCOORD_0": out_uv,
            "indices": out_faces.reshape(-1),
        }
        mesh_stats[mname] = {
            "tris_before": int(len(faces0)),
            "tris_after": int(len(out_faces)),
            "verts_after": int(len(out_pos)),
        }

    mat_updates = {
        "Mat_CamLy_Granite_Cliff_PBR": {"baseColorFactor": [0.42, 0.43, 0.40, 1.0]},
        "Mat_CamLy_Mossy_Rock_PBR": {"baseColorFactor": [0.30, 0.37, 0.27, 1.0]},
    }
    glb_st = _rebuild_glb_with_replacements(CAMLY_GLB, mesh_updates=mesh_updates, material_updates=mat_updates)
    return {"meshes": mesh_stats, "glb": glb_st}


def _det_rand(key: tuple[int, ...], salt: int) -> float:
    h = hashlib.sha256(f"{key}:{salt}".encode("utf-8")).digest()
    return int.from_bytes(h[:4], "little") / float(2**32 - 1)


def _normalize_rock_texture_for_tint(image_bytes: bytes) -> tuple[bytes, str]:
    """Đưa texture đá bazan tối lên vùng sáng giữ nguyên chi tiết vân đá/rêu để nhân đúng với #4A544A."""
    pil = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    arr = np.asarray(pil, dtype=np.float32)
    mean_c = np.maximum(arr.mean(axis=(0, 1)), 1.0)
    # Chuẩn hóa về mean ~ 225/255 giữ độ tương phản vân đá rõ nét
    arr_bright = np.clip((arr / mean_c[None, None, :]) * 225.0, 60.0, 255.0).astype(np.uint8)
    out_pil = Image.fromarray(arr_bright, mode="RGB")
    buf = io.BytesIO()
    out_pil.save(buf, format="JPEG", quality=88, subsampling=0, optimize=True)
    return buf.getvalue(), "image/jpeg"


def process_datanla_cliff() -> dict[str, Any]:
    g, b = glb_toolkit.read_glb_raw(DATANLA_GLB)
    mname = "Datanla_7Tier_Columnar_Basalt_Gorge"
    pos0, faces0 = _load_mesh_arrays(g, b, mname)
    comps = _spatial_face_components(pos0, faces0, tol=1e-4)

    g_bmin = pos0.min(axis=0)
    g_bmax = pos0.max(axis=0)

    all_verts: list[np.ndarray] = []
    all_faces: list[np.ndarray] = []
    vert_offset = 0
    clusters_seen: set[tuple[int, int]] = set()
    heights_scale: list[float] = []
    tilts_deg: list[float] = []

    for ci, (v_idx, f_idx) in enumerate(comps):
        # Trích riêng trụ đá và remap face index về local
        remap = np.full(len(pos0), -1, dtype=np.int64)
        remap[v_idx] = np.arange(len(v_idx), dtype=np.int64)
        p_loc = pos0[v_idx].copy()
        f_loc = remap[faces0[f_idx]]

        # Hàn đỉnh cục bộ để subdivide sạch mặt cạnh trụ (giới hạn cạnh theo tỷ lệ trụ để tổng mặt < 35.000)
        m_col = trimesh.Trimesh(vertices=p_loc, faces=f_loc, process=False)
        m_col.merge_vertices(merge_tex=True, merge_norm=True)
        col_max_e = float(m_col.edges_unique_length.max()) if len(m_col.edges_unique_length) else 2.0
        target_e = max(3.2, col_max_e / 3.0)
        v_col, f_col = _subdivide_capped(m_col.vertices, m_col.faces, start_max_edge=target_e, max_tris=260)

        y_min = float(v_col[:, 1].min())
        y_max = float(v_col[:, 1].max())
        cx = float(0.5 * (v_col[:, 0].min() + v_col[:, 0].max()))
        cz = float(0.5 * (v_col[:, 2].min() + v_col[:, 2].max()))

        cell = (int(math.floor(cx / 6.0)), int(math.floor(cz / 6.0)))
        clusters_seen.add(cell)

        # Biến thiên chiều cao hữu cơ 0.72..1.25x từ đáy trụ (kết hợp cụm 6x6 và biến thể từng trụ)
        cluster_h_bias = _det_rand(cell, 1) * 0.6 + _det_rand((ci,), 2) * 0.4
        h_scale = 0.72 + cluster_h_bias * (1.25 - 0.72)
        heights_scale.append(h_scale)
        v_col[:, 1] = y_min + h_scale * (v_col[:, 1] - y_min)

        # Nghiêng nhẹ 2–6° quanh tâm đáy (cx, y_min, cz)
        tilt_deg = 2.0 + (_det_rand(cell, 3) * 0.55 + _det_rand((ci,), 4) * 0.45) * 4.0
        tilts_deg.append(tilt_deg)
        azim = (_det_rand(cell, 5) * 0.7 + _det_rand((ci,), 6) * 0.3) * 2.0 * math.pi
        axis = np.array([math.cos(azim), 0.0, math.sin(azim)], dtype=np.float64)
        rad = math.radians(tilt_deg)
        ca, sa = math.cos(rad), math.sin(rad)

        pivot = np.array([cx, y_min, cz], dtype=np.float64)
        rel_p = v_col - pivot
        # Công thức Rodrigues xoay quanh trục nằm ngang đi qua chân trụ
        cross = np.cross(axis, rel_p)
        dot = np.sum(rel_p * axis, axis=1, keepdims=True)
        rel_rot = rel_p * ca + cross * sa + axis * (dot * (1.0 - ca))
        # Giữ chân đáy không bị kéo thụt xuống dưới y_min quá mức hoặc hở gầm
        v_tilted = pivot + rel_rot

        # Nhiễu bề mặt cạnh đá theo tọa độ thế giới (0.12–0.28m), giảm dần sát chân đáy trụ
        col_h = max(0.5, float(v_tilted[:, 1].max() - y_min))
        h_norm = np.clip((v_tilted[:, 1] - y_min) / (0.12 * col_h), 0.0, 1.0)
        base_fade = h_norm * h_norm * (3.0 - 2.0 * h_norm)

        # Giảm nhẹ ở 5% biên tổng thể hẻm đá
        g_rel = (v_tilted - g_bmin) / np.maximum(g_bmax - g_bmin, 1e-3)
        g_edge = np.minimum(g_rel, 1.0 - g_rel).min(axis=1)
        g_fade = np.clip(g_edge / 0.05, 0.0, 1.0)

        noise = _fbm_rock_displacement(v_tilted, seed_offset=11.3)
        amp = 0.20 + 0.08 * np.cos(v_tilted[:, 0] * 0.37 + v_tilted[:, 2] * 0.41)
        v_final = v_tilted + noise * amp[:, None] * (base_fade * g_fade)[:, None]

        all_verts.append(v_final)
        all_faces.append(f_col + vert_offset)
        vert_offset += len(v_final)

    v_merged = np.vstack(all_verts)
    f_merged = np.vstack(all_faces)
    if len(f_merged) >= 35000:
        # Phòng hờ vượt ngân sách tam giác < 35.000
        m_dec = trimesh.Trimesh(vertices=v_merged, faces=f_merged, process=False)
        m_dec = m_dec.simplify_quadric_decimation(face_count=32000)
        v_merged, f_merged = m_dec.vertices, m_dec.faces

    out_pos, out_norm, out_uv, out_faces = _compute_smooth_normals_and_triplanar_uv(
        v_merged, f_merged, uv_scale_m=2.2
    )

    # Chuẩn hóa ảnh texture[0] của Mat_Datanla_Columnar_Basalt_PBR để kết hợp màu bazan rêu ẩm #4A544A
    im0_bv = g["bufferViews"][g["images"][0]["bufferView"]]
    im0_off = int(im0_bv.get("byteOffset", 0))
    im0_len = int(im0_bv.get("byteLength", 0))
    new_im0_bytes, new_im0_mime = _normalize_rock_texture_for_tint(b[im0_off : im0_off + im0_len])

    glb_st = _rebuild_glb_with_replacements(
        DATANLA_GLB,
        mesh_updates={
            mname: {
                "POSITION": out_pos,
                "NORMAL": out_norm,
                "TEXCOORD_0": out_uv,
                "indices": out_faces.reshape(-1),
            }
        },
        material_updates={
            "Mat_Datanla_Columnar_Basalt_PBR": {
                "baseColorFactor": [0.29, 0.33, 0.29, 1.0],
                "roughnessFactor": 0.86,
            }
        },
        image_updates={0: (new_im0_bytes, new_im0_mime)},
    )
    return {
        "columns_count": len(comps),
        "spatial_6x6_clusters": len(clusters_seen),
        "height_scale_range": [round(min(heights_scale), 3), round(max(heights_scale), 3)],
        "tilt_deg_range": [round(min(tilts_deg), 2), round(max(tilts_deg), 2)],
        "tris_before": int(len(faces0)),
        "tris_after": int(len(out_faces)),
        "verts_after": int(len(out_pos)),
        "glb": glb_st,
    }


def merge_road_props_and_dedupe_lamps() -> dict[str, Any]:
    if not PROPS_T_E00_N00_V25.exists():
        raise FileNotFoundError(f"Thiếu tệp props mới của T_E00_N00: {PROPS_T_E00_N00_V25}")

    old_data = json.loads(ROAD_PROPS_API.read_text(encoding="utf-8"))
    new_tile_data = json.loads(PROPS_T_E00_N00_V25.read_text(encoding="utf-8"))

    before_counts = {k: len(v) for k, v in old_data.items() if isinstance(v, list)}

    def _in_core_t_e00_n00(item: list[Any]) -> bool:
        x, z = float(item[0]), float(item[2])
        return -1000.0 <= x <= 1000.0 and -1000.0 <= z <= 1000.0

    merged: dict[str, Any] = {}
    for k, val in old_data.items():
        if isinstance(val, list):
            kept_outside = [it for it in val if not _in_core_t_e00_n00(it)]
            new_inside = [it for it in new_tile_data.get(k, []) if _in_core_t_e00_n00(it)]
            merged[k] = kept_outside + new_inside
        else:
            merged[k] = val

    # Đọc tâm XZ các cột đèn thực tế trong ul_w3_03
    g3, b3 = glb_toolkit.read_glb_raw(UL_W3_03_GLB)
    lamp_pos, lamp_faces = _load_mesh_arrays(g3, b3, "node_french_cast_iron_dark_green")
    lamp_comps = _spatial_face_components(lamp_pos, lamp_faces, tol=1e-4)
    ul_lamp_xz = np.array(
        [[lamp_pos[v_idx, 0].mean(), lamp_pos[v_idx, 2].mean()] for v_idx, _ in lamp_comps],
        dtype=np.float64,
    )

    lamps_before_dedupe = len(merged["lamps"])
    filtered_lamps = []
    removed_lamps = 0
    for item in merged["lamps"]:
        dx = ul_lamp_xz[:, 0] - float(item[0])
        dz = ul_lamp_xz[:, 1] - float(item[2])
        if float(np.hypot(dx, dz).min()) < 9.0:
            removed_lamps += 1
        else:
            filtered_lamps.append(item)
    merged["lamps"] = filtered_lamps

    after_counts = {k: len(v) for k, v in merged.items() if isinstance(v, list)}
    if "counts" in merged and isinstance(merged["counts"], dict):
        merged["counts"] = after_counts
    if "count" in merged:
        merged["count"] = after_counts["lamps"]

    ROAD_PROPS_API.write_text(
        json.dumps(merged, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    # Kiểm tra đọc lại JSON hợp lệ
    verify = json.loads(ROAD_PROPS_API.read_text(encoding="utf-8"))
    assert len(verify["lamps"]) == after_counts["lamps"]

    return {
        "ul_w3_03_lamps_count": int(len(ul_lamp_xz)),
        "lamps_before_dedupe": lamps_before_dedupe,
        "lamps_removed_within_9m": removed_lamps,
        "counts_before": before_counts,
        "counts_after": after_counts,
    }


def main() -> int:
    print("=== BƯỚC 1.2 v2.5: TINH CHỈNH HOA ĐĂNG, HALO, HẺM ĐÁ THÁC & LỌC ĐÈN ===")
    glow_rep = process_urban_life_glows()
    camly_rep = process_cam_ly_cliff()
    datanla_rep = process_datanla_cliff()
    props_rep = merge_road_props_and_dedupe_lamps()

    road_glb_stats = glb_toolkit.validate_glb_file(ROAD_T_E00_N00_GLB)

    all_6_glbs = [
        ("ul_w5_02", UL_W5_02_GLB),
        ("ul_w4_02", UL_W4_02_GLB),
        ("ul_w4_03", UL_W4_03_GLB),
        ("cliff_cam_ly", CAMLY_GLB),
        ("cliff_datanla", DATANLA_GLB),
        ("osm_real_roads_T_E00_N00", ROAD_T_E00_N00_GLB),
    ]
    validation = {}
    for label, p in all_6_glbs:
        st = glb_toolkit.validate_glb_file(p)
        validation[label] = {
            "file_name": st["file_name"],
            "size_mb": round(st["size_bytes"] / (1024 * 1024), 3),
            "triangles": st["triangles"],
            "vertices": st["vertices"],
            "nan_inf_count": st["nan_inf_count"],
            "khr_materials_transmission": st["khr_materials_transmission"],
            "bbox_min_m": st["bbox_min_m"],
            "bbox_max_m": st["bbox_max_m"],
        }

    # Kiểm tra dung lượng 2 hẻm đá thác < 15 MB
    assert validation["cliff_cam_ly"]["size_mb"] < 15.0
    assert validation["cliff_datanla"]["size_mb"] < 15.0

    summary = {
        "urban_life_glows": glow_rep,
        "cam_ly": camly_rep,
        "datanla": datanla_rep,
        "road_props": props_rep,
        "road_T_E00_N00_glb": road_glb_stats,
        "validate_all_6_glbs": validation,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
