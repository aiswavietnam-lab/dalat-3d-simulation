#!/usr/bin/env python3
"""
upgrade_hxh_lakeside_landscape_v29.py — Trọng tâm 3 (Chiến dịch v2.9):
Làm dày chi tiết cảnh quan ven Hồ Xuân Hương:
1. Bổ sung vào `assets/water_bodies/water_ho_xuan_huong.glb`:
   - Dải mũ tường kè đá granite nổi khối 3D có vát cạnh (`lakeside_granite_cap`) dọc toàn bộ mép kè.
   - Dải bó vỉa phân làn lối đi bộ ven hồ (`promenade_granite_curb`) dọc các tuyến dạo bộ, không z-fighting,
     giữ nguyên mặt nước Water V7 sạch.
2. Bổ sung vào `assets/urban_life_props/ul_w3_01_cong_vien_yersin_and_anh_sang_landscapes.glb`:
   - Hàng lan can trụ đá granite + dây xích sắt rèn ven hồ dọc các đoạn ngắm cảnh chính đường Trần Quốc Toản
     (Quảng trường Lâm Viên – Yersin – Thủy Tạ – Cầu Ông Đạo – bán đảo Thanh Thủy).
   - 2 chòi vọng cảnh kiểu Pháp (mái ngói lục giác, cột gỗ/đá, lan can sắt rèn, đỉnh đồng) ở 2 điểm ngắm hồ đẹp.
3. Bổ sung vào `assets/urban_life_props/ul_w3_02_hxh_hydrangea_marigold_planters_and_carts.glb`:
   - Làm dày dải bồn hoa Cẩm Tú Cầu & Dã Quỳ nhiều tầng sắc màu bám sát DEM bờ hồ.
4. Kiểm định 100% qua `glb_toolkit.validate_glb_file`, kiểm tra không đè mặt hồ nước, không đè lòng đường nhựa,
   và kiểm soát tổng dung lượng tăng thêm cho nhóm `water_ho_xuan_huong` + `ul_w3` <= +2.8 MB.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
from typing import Any

import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit  # noqa: E402
from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler  # noqa: E402

REPO_ROOT = glb_toolkit.REPO_ROOT
ASSETS_DIR = REPO_ROOT / "assets"
HXH_WATER_PATH = ASSETS_DIR / "water_bodies" / "water_ho_xuan_huong.glb"
UL_W3_01_PATH = ASSETS_DIR / "urban_life_props" / "ul_w3_01_cong_vien_yersin_and_anh_sang_landscapes.glb"
UL_W3_02_PATH = ASSETS_DIR / "urban_life_props" / "ul_w3_02_hxh_hydrangea_marigold_planters_and_carts.glb"
UL_W3_03_PATH = ASSETS_DIR / "urban_life_props" / "ul_w3_03_french_5globe_lamps_and_cast_iron_benches.glb"
HERO_MANIFEST_PATH = ASSETS_DIR / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
ROADS_DIR = ASSETS_DIR / "osm_true_roads_hydro"

V29_PREFIX = "HXH_V29_"
# Tổng dung lượng gốc của 4 tệp (water_ho_xuan_huong + ul_w3_01/02/03) trước v2.9
ORIGINAL_GROUP_BYTES = 409224 + 962560 + 1958132 + 3461024  # 6,790,940 bytes (~6.476 MB)
MAX_DELTA_BYTES = int(2.8 * 1024 * 1024)


# ---------------------------------------------------------------------------
# Bộ đọc/đóng gói glTF 2.0 nhẹ chuẩn xác, bảo toàn toàn bộ mesh cũ
# ---------------------------------------------------------------------------

def _read_accessor(g: dict[str, Any], b: bytes, acc_idx: int) -> np.ndarray:
    ac = g["accessors"][acc_idx]
    bv = g["bufferViews"][ac["bufferView"]]
    off = bv.get("byteOffset", 0) + ac.get("byteOffset", 0)
    cnt = int(ac["count"])
    comp_map = {5120: "<i1", 5121: "<u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
    ncomp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    dt = comp_map[ac["componentType"]]
    nc = ncomp_map[ac["type"]]
    stride = bv.get("byteStride")
    item_sz = np.dtype(dt).itemsize * nc
    if not stride or stride == item_sz:
        arr = np.frombuffer(b, dtype=dt, count=cnt * nc, offset=off)
        return arr.reshape(-1, nc).copy() if nc > 1 else arr.copy()
    out = np.empty((cnt, nc) if nc > 1 else (cnt,), dtype=dt)
    for i in range(cnt):
        out[i] = np.frombuffer(b, dtype=dt, count=nc, offset=off + i * stride)
    return out


def _extract_existing_meshes(g: dict[str, Any], b: bytes) -> list[dict[str, Any]]:
    """Trích xuất toàn bộ mesh hiện có (bỏ qua phần HXH_V29_ nếu chạy lại idempotent)."""
    mats = g.get("materials", [])
    items: list[dict[str, Any]] = []
    for mesh in g.get("meshes", []):
        mname = mesh.get("name", "mesh")
        if mname.startswith(V29_PREFIX):
            continue
        for pi, pr in enumerate(mesh.get("primitives", [])):
            attrs = pr.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            pos = _read_accessor(g, b, attrs["POSITION"]).astype(np.float32)
            if "NORMAL" in attrs:
                nrm = _read_accessor(g, b, attrs["NORMAL"]).astype(np.float32)
            else:
                nrm = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(pos), 1))
            if "TEXCOORD_0" in attrs:
                uv = _read_accessor(g, b, attrs["TEXCOORD_0"]).astype(np.float32)
            else:
                uv = np.stack([pos[:, 0] * 0.4, pos[:, 2] * 0.4], axis=1).astype(np.float32)
            col = _read_accessor(g, b, attrs["COLOR_0"]) if "COLOR_0" in attrs else None
            if "indices" in pr:
                idx = _read_accessor(g, b, pr["indices"]).astype(np.uint32).reshape(-1)
            else:
                idx = np.arange(len(pos), dtype=np.uint32)
            mat_obj = dict(mats[pr["material"]]) if "material" in pr and pr["material"] < len(mats) else {
                "name": f"mat_{mname}",
                "pbrMetallicRoughness": {"baseColorFactor": [0.7, 0.7, 0.7, 1.0], "roughnessFactor": 0.75},
            }
            out_name = mname if pi == 0 else f"{mname}_p{pi}"
            items.append({
                "name": out_name,
                "pos": pos,
                "nrm": nrm,
                "uv": uv,
                "col": col,
                "idx": idx,
                "mat": mat_obj,
            })
    return items


def _pack_glb(out_path: pathlib.Path, items: list[dict[str, Any]], generator: str) -> dict[str, Any]:
    new_bin = bytearray()
    bvs: list[dict[str, Any]] = []
    accs: list[dict[str, Any]] = []
    meshes_out: list[dict[str, Any]] = []
    nodes_out: list[dict[str, Any]] = []
    mats_out: list[dict[str, Any]] = []
    scene_nodes: list[int] = []

    def _pad4() -> None:
        while len(new_bin) % 4 != 0:
            new_bin.append(0)

    def _add_buf(arr: np.ndarray, target: int, acc_type: str, comp_type: int, bounds: bool = False) -> int:
        _pad4()
        off = len(new_bin)
        raw = np.ascontiguousarray(arr).tobytes()
        new_bin.extend(raw)
        bv_i = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw), "target": target})
        acc: dict[str, Any] = {
            "bufferView": bv_i,
            "byteOffset": 0,
            "componentType": comp_type,
            "count": int(len(arr)),
            "type": acc_type,
        }
        if bounds and len(arr) > 0:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        accs.append(acc)
        return len(accs) - 1

    for it in items:
        pos = np.nan_to_num(it["pos"], nan=0.0, posinf=0.0, neginf=0.0).astype("<f4")
        nrm = np.nan_to_num(it["nrm"], nan=0.0, posinf=0.0, neginf=0.0).astype("<f4")
        nrm_len = np.linalg.norm(nrm, axis=1, keepdims=True)
        bad_n = nrm_len[:, 0] < 1e-6
        if np.any(bad_n):
            nrm[bad_n] = np.array([0.0, 1.0, 0.0], dtype="<f4")
            nrm_len = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = (nrm / nrm_len).astype("<f4")
        uv = np.nan_to_num(it["uv"], nan=0.0, posinf=0.0, neginf=0.0).astype("<f4")
        idx = it["idx"].astype("<u4")
        if len(pos) == 0 or len(idx) == 0:
            continue

        mat_i = len(mats_out)
        mats_out.append(it["mat"])
        attrs: dict[str, int] = {
            "POSITION": _add_buf(pos, 34962, "VEC3", 5126, bounds=True),
            "NORMAL": _add_buf(nrm, 34962, "VEC3", 5126),
            "TEXCOORD_0": _add_buf(uv, 34962, "VEC2", 5126),
        }
        if it.get("col") is not None:
            col = it["col"]
            if col.ndim == 2 and col.shape[1] in (3, 4):
                ct = 5126 if col.dtype == np.float32 else (5121 if col.dtype == np.uint8 else 5123)
                at = "VEC3" if col.shape[1] == 3 else "VEC4"
                c_acc = _add_buf(col, 34962, at, ct)
                if ct != 5126:
                    accs[c_acc]["normalized"] = True
                attrs["COLOR_0"] = c_acc

        idx_acc = _add_buf(idx, 34963, "SCALAR", 5125)
        mi = len(meshes_out)
        meshes_out.append({
            "name": it["name"],
            "primitives": [{"attributes": attrs, "indices": idx_acc, "material": mat_i}],
        })
        ni = len(nodes_out)
        nodes_out.append({"name": it["name"], "mesh": mi})
        scene_nodes.append(ni)

    g_out = {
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
    glb_toolkit.write_glb_raw(out_path, g_out, bytes(new_bin))
    return glb_toolkit.validate_glb_file(out_path)


# ---------------------------------------------------------------------------
# Hình học cơ bản phẳng/sắc nét + UV mét thực
# ---------------------------------------------------------------------------

class MeshBuilder:
    """Bộ gom hình học có pháp tuyến sắc nét (flat hoặc smooth) và UV chuẩn mét thực."""

    def __init__(self, name: str, mat: dict[str, Any], uv_scale_m: float = 2.0):
        self.name = name
        self.mat = mat
        self.uv_scale_m = max(0.25, float(uv_scale_m))
        self.pos_chunks: list[np.ndarray] = []
        self.nrm_chunks: list[np.ndarray] = []
        self.uv_chunks: list[np.ndarray] = []
        self.idx_chunks: list[np.ndarray] = []
        self.vcount = 0

    def add_triangles(self, verts: np.ndarray, tris: np.ndarray, uvs: np.ndarray | None = None, flat: bool = True) -> None:
        if len(tris) == 0:
            return
        if flat:
            v_flat = verts[tris.reshape(-1)].astype(np.float32)
            p0 = v_flat[0::3]
            p1 = v_flat[1::3]
            p2 = v_flat[2::3]
            fn = np.cross(p1 - p0, p2 - p0)
            fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
            valid = fn_len[:, 0] > 1e-8
            if not np.any(valid):
                return
            if not np.all(valid):
                mask3 = np.repeat(valid, 3)
                v_flat = v_flat[mask3]
                fn = fn[valid]
                fn_len = fn_len[valid]
            fn = (fn / fn_len).astype(np.float32)
            n_flat = np.repeat(fn, 3, axis=0)
            if uvs is not None:
                uv_flat = uvs[tris.reshape(-1)].astype(np.float32)
                if not np.all(valid):
                    uv_flat = uv_flat[np.repeat(valid, 3)]
            else:
                uv_flat = self._auto_uv(v_flat, n_flat)
            idx_local = np.arange(len(v_flat), dtype=np.uint32) + self.vcount
            self.pos_chunks.append(v_flat)
            self.nrm_chunks.append(n_flat)
            self.uv_chunks.append(uv_flat)
            self.idx_chunks.append(idx_local)
            self.vcount += len(v_flat)
        else:
            v_arr = verts.astype(np.float32)
            n_acc = np.zeros_like(v_arr)
            p0, p1, p2 = v_arr[tris[:, 0]], v_arr[tris[:, 1]], v_arr[tris[:, 2]]
            fn = np.cross(p1 - p0, p2 - p0)
            for k in range(3):
                np.add.at(n_acc, tris[:, k], fn)
            nl = np.linalg.norm(n_acc, axis=1, keepdims=True)
            nl[nl < 1e-8] = 1.0
            n_arr = (n_acc / nl).astype(np.float32)
            uv_arr = uvs.astype(np.float32) if uvs is not None else self._auto_uv(v_arr, n_arr)
            idx_local = tris.reshape(-1).astype(np.uint32) + self.vcount
            self.pos_chunks.append(v_arr)
            self.nrm_chunks.append(n_arr)
            self.uv_chunks.append(uv_arr)
            self.idx_chunks.append(idx_local)
            self.vcount += len(v_arr)

    def _auto_uv(self, pos: np.ndarray, nrm: np.ndarray) -> np.ndarray:
        inv = 1.0 / self.uv_scale_m
        h = np.hypot(nrm[:, 0], nrm[:, 2])
        u = np.where(h > 0.25, (pos[:, 0] * nrm[:, 2] - pos[:, 2] * nrm[:, 0]) / np.maximum(h, 1e-4), pos[:, 0]) * inv
        v = np.where(h > 0.25, pos[:, 1], -pos[:, 2]) * inv
        return np.stack([u, v], axis=1).astype(np.float32)

    def add_box(self, center: tuple[float, float, float], size: tuple[float, float, float], yaw: float = 0.0) -> None:
        """Tạo khối hộp 6 mặt phẳng sắc nét (chia sẻ 4 đỉnh/mặt = 24 đỉnh thay vì 36 đỉnh)."""
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        corners = np.array([
            [-hx, -hy, -hz], [hx, -hy, -hz], [hx, -hy, hz], [-hx, -hy, hz],
            [-hx,  hy, -hz], [hx,  hy, -hz], [hx,  hy, hz], [-hx,  hy, hz],
        ], dtype=np.float32)
        c, s = math.cos(yaw), math.sin(yaw)
        rot = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float32)
        w = corners @ rot.T + np.array(center, dtype=np.float32)
        quads = [
            ([0, 3, 2, 1], [0.0, -1.0, 0.0]),
            ([4, 5, 6, 7], [0.0,  1.0, 0.0]),
            ([0, 1, 5, 4], [0.0,  0.0, -1.0]),
            ([1, 2, 6, 5], [1.0,  0.0,  0.0]),
            ([2, 3, 7, 6], [0.0,  0.0,  1.0]),
            ([3, 0, 4, 7], [-1.0, 0.0,  0.0]),
        ]
        verts = []
        nrms = []
        uvs = []
        tris = []
        inv = 1.0 / self.uv_scale_m
        for qi, (q_idx, ln) in enumerate(quads):
            base = qi * 4
            wn = (np.array(ln, dtype=np.float32) @ rot.T)
            p_q = w[q_idx]
            verts.append(p_q)
            nrms.append(np.tile(wn, (4, 1)))
            if abs(ln[1]) > 0.5:
                uv_q = np.stack([p_q[:, 0] * inv, -p_q[:, 2] * inv], axis=1)
            else:
                # Chiều ngang theo cạnh đáy quad, chiều đứng theo Y
                e_u = np.linalg.norm(p_q[1] - p_q[0]) * inv
                h_v = np.linalg.norm(p_q[3] - p_q[0]) * inv
                uv_q = np.array([[0.0, 0.0], [e_u, 0.0], [e_u, h_v], [0.0, h_v]], dtype=np.float32)
            uvs.append(uv_q)
            tris.append([base, base + 1, base + 2])
            tris.append([base, base + 2, base + 3])
        v_arr = np.vstack(verts).astype(np.float32)
        n_arr = np.vstack(nrms).astype(np.float32)
        u_arr = np.vstack(uvs).astype(np.float32)
        t_arr = np.array(tris, dtype=np.uint32) + self.vcount
        self.pos_chunks.append(v_arr)
        self.nrm_chunks.append(n_arr)
        self.uv_chunks.append(u_arr)
        self.idx_chunks.append(t_arr.reshape(-1))
        self.vcount += len(v_arr)

    def add_frustum(
        self,
        center_xz: tuple[float, float],
        y0: float,
        y1: float,
        r0: float,
        r1: float,
        sides: int = 4,
        yaw: float = 0.0,
        cap_top: bool = True,
        cap_bottom: bool = False,
        flat: bool = True,
    ) -> None:
        ang = np.arange(sides, dtype=np.float32) * (2.0 * math.pi / sides) + yaw
        cx, cz = center_xz
        ring0 = np.stack([cx + np.cos(ang) * r0, np.full(sides, y0, dtype=np.float32), cz + np.sin(ang) * r0], axis=1)
        ring1 = np.stack([cx + np.cos(ang) * r1, np.full(sides, y1, dtype=np.float32), cz + np.sin(ang) * r1], axis=1)
        verts = np.vstack([ring0, ring1])
        tris = []
        for i in range(sides):
            j = (i + 1) % sides
            tris.append([i, j, sides + j])
            tris.append([i, sides + j, sides + i])
        if cap_top and r1 > 1e-4:
            tc = len(verts)
            verts = np.vstack([verts, np.array([[cx, y1, cz]], dtype=np.float32)])
            for i in range(sides):
                j = (i + 1) % sides
                tris.append([sides + i, sides + j, tc])
        if cap_bottom and r0 > 1e-4:
            bc = len(verts)
            verts = np.vstack([verts, np.array([[cx, y0, cz]], dtype=np.float32)])
            for i in range(sides):
                j = (i + 1) % sides
                tris.append([j, i, bc])
        self.add_triangles(verts, np.array(tris, dtype=np.uint32), flat=flat)

    def add_tube_segment(self, p0: np.ndarray, p1: np.ndarray, radius: float, sides: int = 3) -> None:
        d = p1 - p0
        L = float(np.linalg.norm(d))
        if L < 1e-4:
            return
        fwd = d / L
        up_ref = np.array([0.0, 1.0, 0.0], dtype=np.float32) if abs(fwd[1]) < 0.92 else np.array([1.0, 0.0, 0.0], dtype=np.float32)
        right = np.cross(up_ref, fwd)
        right /= max(1e-6, float(np.linalg.norm(right)))
        up = np.cross(fwd, right)
        ang = np.arange(sides, dtype=np.float32) * (2.0 * math.pi / sides)
        ring_off = (np.cos(ang)[:, None] * right[None, :] + np.sin(ang)[:, None] * up[None, :]) * radius
        verts = np.vstack([p0[None, :] + ring_off, p1[None, :] + ring_off]).astype(np.float32)
        tris = []
        for i in range(sides):
            j = (i + 1) % sides
            tris.append([i, j, sides + j])
            tris.append([i, sides + j, sides + i])
        self.add_triangles(verts, np.array(tris, dtype=np.uint32), flat=False)

    def add_icosahedron_cluster(self, center: tuple[float, float, float], rx: float, ry: float, rz: float, yaw: float = 0.0) -> None:
        """Khối tán hoa cẩm tú cầu/dã quỳ 20 mặt gọn nhẹ (20 tris)."""
        phi = (1.0 + math.sqrt(5.0)) * 0.5
        raw = np.array([
            [-1, phi, 0], [1, phi, 0], [-1, -phi, 0], [1, -phi, 0],
            [0, -1, phi], [0, 1, phi], [0, -1, -phi], [0, 1, -phi],
            [phi, 0, -1], [phi, 0, 1], [-phi, 0, -1], [-phi, 0, 1],
        ], dtype=np.float32)
        raw /= np.linalg.norm(raw, axis=1, keepdims=True)
        # Xoay nhẹ và ép đáy tự nhiên
        c, s = math.cos(yaw), math.sin(yaw)
        rot = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float32)
        v = raw * np.array([rx, ry, rz], dtype=np.float32)
        v = v @ rot.T + np.array(center, dtype=np.float32)
        faces = np.array([
            [0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11],
            [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
            [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9],
            [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1],
        ], dtype=np.uint32)
        self.add_triangles(v, faces, flat=False)

    def add_extruded_profile(self, ring_pts_xz: np.ndarray, profile_offsets_y: list[tuple[float, float]], outward_dirs: np.ndarray, closed: bool = True, skip_last_face: bool = True) -> None:
        """
        Đùn một mặt cắt 2D [(offset_from_edge, y), ...] dọc theo dải điểm `ring_pts_xz`.
        `outward_dirs`: vector đơn vị ngang hướng vào đất liền (vuông góc với bờ).
        """
        n_pts = len(ring_pts_xz)
        n_prof = len(profile_offsets_y)
        if n_pts < 2 or n_prof < 3:
            return
        # Loại điểm cuối nếu trùng điểm đầu để xử lý vòng khép kín sạch
        pts = ring_pts_xz[:-1] if closed and np.linalg.norm(ring_pts_xz[0] - ring_pts_xz[-1]) < 1e-2 else ring_pts_xz
        dirs = outward_dirs[:len(pts)]
        m = len(pts)
        if m < 2:
            return

        # Tính độ dài tích lũy để gán UV chuẩn mét
        diffs = np.roll(pts, -1, axis=0) - pts
        seg_lens = np.linalg.norm(diffs, axis=1)
        s_cum = np.zeros(m + 1, dtype=np.float32)
        s_cum[1:] = np.cumsum(seg_lens)

        prof_arr = np.array(profile_offsets_y, dtype=np.float32)
        p_diffs = np.roll(prof_arr, -1, axis=0) - prof_arr
        p_cum = np.zeros(n_prof + 1, dtype=np.float32)
        p_cum[1:] = np.cumsum(np.linalg.norm(p_diffs, axis=1))

        # Dùng đỉnh chia sẻ trên từng vòng (mỗi đoạn chia sẻ đỉnh theo cạnh sắc của profile? Tốt nhất chia sẻ 4 đỉnh cho mỗi quad phẳng -> giảm 33% đỉnh mà vẫn giữ cạnh sắc!)
        inv_uv = 1.0 / self.uv_scale_m
        verts_list = []
        nrms_list = []
        uvs_list = []
        tris_list = []

        n_segs = m if closed else (m - 1)
        n_faces_prof = (n_prof - 1) if skip_last_face else n_prof
        v_base = 0
        for i in range(n_segs):
            j = (i + 1) % m
            pi, pj = pts[i], pts[j]
            di, dj = dirs[i], dirs[j]
            si, sj = float(s_cum[i]), float(s_cum[i + 1])

            for k in range(n_faces_prof):
                k2 = (k + 1) % n_prof
                off0, y0 = float(prof_arr[k, 0]), float(prof_arr[k, 1])
                off1, y1 = float(prof_arr[k2, 0]), float(prof_arr[k2, 1])

                v00 = np.array([pi[0] + di[0] * off0, y0, pi[1] + di[1] * off0], dtype=np.float32)
                v01 = np.array([pi[0] + di[0] * off1, y1, pi[1] + di[1] * off1], dtype=np.float32)
                v11 = np.array([pj[0] + dj[0] * off1, y1, pj[1] + dj[1] * off1], dtype=np.float32)
                v10 = np.array([pj[0] + dj[0] * off0, y0, pj[1] + dj[1] * off0], dtype=np.float32)

                fn = np.cross(v01 - v00, v11 - v00)
                fl = float(np.linalg.norm(fn))
                if fl < 1e-8:
                    continue
                fn /= fl

                u0, u1 = si * inv_uv, sj * inv_uv
                t0, t1 = float(p_cum[k]) * inv_uv, float(p_cum[k + 1]) * inv_uv
                verts_list.extend([v00, v01, v11, v10])
                nrms_list.extend([fn, fn, fn, fn])
                uvs_list.extend([[u0, t0], [u0, t1], [u1, t1], [u1, t0]])
                tris_list.extend([v_base, v_base + 1, v_base + 2, v_base, v_base + 2, v_base + 3])
                v_base += 4

        if verts_list:
            v_arr = np.array(verts_list, dtype=np.float32)
            n_arr = np.array(nrms_list, dtype=np.float32)
            u_arr = np.array(uvs_list, dtype=np.float32)
            t_arr = np.array(tris_list, dtype=np.uint32) + self.vcount
            self.pos_chunks.append(v_arr)
            self.nrm_chunks.append(n_arr)
            self.uv_chunks.append(u_arr)
            self.idx_chunks.append(t_arr)
            self.vcount += len(v_arr)

    def to_item(self) -> dict[str, Any] | None:
        if not self.pos_chunks:
            return None
        return {
            "name": self.name,
            "pos": np.vstack(self.pos_chunks),
            "nrm": np.vstack(self.nrm_chunks),
            "uv": np.vstack(self.uv_chunks),
            "col": None,
            "idx": np.concatenate(self.idx_chunks),
            "mat": self.mat,
        }


# ---------------------------------------------------------------------------
# Trích xuất không gian chuẩn (mặt hồ, lòng đường nhựa, Hero landmarks, props)
# ---------------------------------------------------------------------------

def _compute_ring_outward_dirs(ring_inner: np.ndarray, ring_ref: np.ndarray, toward_ref: bool = True) -> np.ndarray:
    """Tính vector đơn vị ngang vuông góc với tiếp tuyến bờ hồ, hướng về phía đất liền."""
    n = len(ring_inner)
    pts = ring_inner[:-1] if n > 2 and np.linalg.norm(ring_inner[0] - ring_inner[-1]) < 1e-2 else ring_inner
    refs = ring_ref[:len(pts)]
    m = len(pts)
    dirs = np.zeros((m, 2), dtype=np.float32)
    for i in range(m):
        p_prev = pts[(i - 1) % m]
        p_next = pts[(i + 1) % m]
        tang = p_next - p_prev
        tlen = float(np.linalg.norm(tang))
        if tlen < 1e-6:
            tang = np.array([1.0, 0.0], dtype=np.float32)
        else:
            tang = tang / tlen
        nrm = np.array([-tang[1], tang[0]], dtype=np.float32)
        ref_vec = (refs[i] - pts[i]) if toward_ref else (pts[i] - refs[i])
        if float(np.dot(nrm, ref_vec)) < 0.0:
            nrm = -nrm
        dirs[i] = nrm
    if n > m:
        dirs = np.vstack([dirs, dirs[:1]])
    return dirs


def _extract_hxh_rings(g_w: dict[str, Any], b_w: bytes) -> dict[str, Any]:
    items = _extract_existing_meshes(g_w, b_w)
    by_name = {it["name"]: it for it in items}
    emb = by_name["embankment_stone_slope"]
    prom = by_name["lakeside_promenade_walkway"]
    wat = by_name["water_surface_ho_xuan_huong"]

    emb_pos = emb["pos"]
    emb_slices = [
        (0, 35, "peninsula_east"),
        (35, 62, "peninsula_west"),
        (62, 388, "main_shore"),
        (388, 411, "island_northeast"),
        (411, 440, "island_thuy_ta"),
    ]
    emb_rings = {}
    for s, e, label in emb_slices:
        water_edge = emb_pos[s * 3 + 1 : e * 3 : 3][:, [0, 2]]
        top_edge = emb_pos[s * 3 + 2 : e * 3 : 3][:, [0, 2]]
        # Sửa hướng cho từng vòng: từ water_edge -> top_edge là hướng lên bờ (vào đất liền)
        dirs = _compute_ring_outward_dirs(top_edge, water_edge, toward_ref=False)
        emb_rings[label] = (top_edge, dirs)

    prom_pos = prom["pos"]
    prom_slices = [
        (0, 35, "peninsula_east"),
        (35, 62, "peninsula_west"),
        (62, 388, "main_shore"),
    ]
    prom_rings = {}
    for s, e, label in prom_slices:
        in_edge = prom_pos[s * 3 : e * 3 : 3][:, [0, 2]]
        out_edge = prom_pos[s * 3 + 1 : e * 3 : 3][:, [0, 2]]
        dirs = _compute_ring_outward_dirs(in_edge, out_edge, toward_ref=True)
        prom_rings[label] = (in_edge, out_edge, dirs)

    # Xây dựng polygon mặt nước Hồ Xuân Hương từ vòng main_shore (với lỗ đảo nếu có) hoặc KDTree mặt nước
    wat_pos = wat["pos"]
    wat_tris = wat["idx"].reshape(-1, 3)
    wat_pts_dense = np.vstack([wat_pos[:, [0, 2]], wat_pos[wat_tris].mean(axis=1)[:, [0, 2]]])
    wat_tree = cKDTree(wat_pts_dense)

    main_top = emb_rings["main_shore"][0]
    pen_e_top = emb_rings["peninsula_east"][0]
    pen_w_top = emb_rings["peninsula_west"][0]
    isl_ne_top = emb_rings["island_northeast"][0]
    isl_tt_top = emb_rings["island_thuy_ta"][0]
    water_poly = Polygon(main_top[:-1]).buffer(0)
    for sub_ring in (pen_e_top, pen_w_top):
        p_sub = Polygon(sub_ring[:-1]).buffer(0)
        if p_sub.is_valid:
            water_poly = water_poly.difference(p_sub)
    # Bảo vệ thêm 2 đảo nhỏ (bên trong đảo cũng là đất/công trình)
    island_polys = unary_union([Polygon(isl_ne_top[:-1]).buffer(0), Polygon(isl_tt_top[:-1]).buffer(0)])

    return {
        "existing_items": items,
        "emb_rings": emb_rings,
        "prom_rings": prom_rings,
        "water_poly": water_poly,
        "island_polys": island_polys,
        "wat_tree": wat_tree,
    }


def _load_road_asphalt_tree() -> cKDTree:
    pts_all = []
    for fn in ("osm_real_roads_T_E00_N00.glb", "osm_real_roads_T_W01_N00.glb", "osm_real_roads_T_E00_S01.glb", "osm_real_roads_T_W01_S01.glb"):
        p = ROADS_DIR / fn
        if not p.exists():
            continue
        g, b = glb_toolkit.read_glb_raw(p)
        for m in g.get("meshes", []):
            if "asphalt" not in m.get("name", "").lower():
                continue
            pr = m["primitives"][0]
            pos = _read_accessor(g, b, pr["attributes"]["POSITION"])
            idx = _read_accessor(g, b, pr["indices"]).reshape(-1, 3)
            # Mật độ cao dọc tam giác đường
            tri_pts = pos[idx]
            mids = np.vstack([
                tri_pts.mean(axis=1),
                0.5 * (tri_pts[:, 0] + tri_pts[:, 1]),
                0.5 * (tri_pts[:, 1] + tri_pts[:, 2]),
                0.5 * (tri_pts[:, 2] + tri_pts[:, 0]),
            ])
            combined = np.vstack([pos, mids])[:, [0, 2]]
            mask = (combined[:, 0] > -950) & (combined[:, 0] < 950) & (combined[:, 1] > -1250) & (combined[:, 1] < 320)
            if np.any(mask):
                pts_all.append(combined[mask])
    return cKDTree(np.vstack(pts_all))


def _load_hero_exclusion_boxes() -> list[tuple[float, float, float, float]]:
    boxes = []
    if not HERO_MANIFEST_PATH.exists():
        return boxes
    data = json.loads(HERO_MANIFEST_PATH.read_text(encoding="utf-8"))
    for it in data.get("landmarks_ultra", []):
        gp = it.get("gltf_position")
        if not gp or len(gp) < 3:
            continue
        gx, gz = float(gp[0]), float(gp[2])
        if -950 <= gx <= 950 and -1250 <= gz <= 320:
            fn = pathlib.Path(it.get("path") or it.get("file") or it.get("glb_path") or "").name
            p = ASSETS_DIR / "hero_landmarks_ultra" / fn
            if p.exists():
                st = glb_toolkit.validate_glb_file(p)
                bmin, bmax = st["bbox_min_m"], st["bbox_max_m"]
                boxes.append((gx + bmin[0] - 2.0, gx + bmax[0] + 2.0, gz + bmin[2] - 2.0, gz + bmax[2] + 2.0))
    return boxes


def _point_in_boxes(x: float, z: float, boxes: list[tuple[float, float, float, float]]) -> bool:
    for xmin, xmax, zmin, zmax in boxes:
        if xmin <= x <= xmax and zmin <= z <= zmax:
            return True
    return False


# ---------------------------------------------------------------------------
# 1. Nâng cấp water_ho_xuan_huong.glb (Mũ kè granite + bó vỉa phân làn)
# ---------------------------------------------------------------------------

def build_hxh_embankment_and_curbs(hxh_info: dict[str, Any]) -> dict[str, Any]:
    cap_mat = {
        "name": "lakeside_granite_cap_embankment",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.66, 0.65, 0.62, 1.0],
            "metallicFactor": 0.05,
            "roughnessFactor": 0.72,
        },
    }
    curb_mat = {
        "name": "promenade_granite_curb_lane",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.55, 0.56, 0.58, 1.0],
            "metallicFactor": 0.05,
            "roughnessFactor": 0.74,
        },
    }

    cap_mb = MeshBuilder(f"{V29_PREFIX}Granite_Embankment_Cap", cap_mat, uv_scale_m=2.2)
    # Mặt cắt mũ kè granite vát 6 cạnh nổi khối:
    # đáy ngoài (-0.10, 0.85) -> vai ngoài (-0.10, 1.02) -> đỉnh vát (-0.04, 1.075) -> (+0.42, 1.075) -> (+0.48, 1.02) -> đáy trong (+0.48, 0.88)
    cap_profile = [
        (-0.10, 0.85),
        (-0.10, 1.02),
        (-0.04, 1.075),
        (0.42, 1.075),
        (0.48, 1.02),
        (0.48, 0.88),
    ]
    for label, (ring_pts, dirs) in hxh_info["emb_rings"].items():
        cap_mb.add_extruded_profile(ring_pts, cap_profile, dirs, closed=True)

    curb_mb = MeshBuilder(f"{V29_PREFIX}Promenade_Curb_Granite", curb_mat, uv_scale_m=2.0)
    # 1) Bó vỉa mép ngoài lối đi bộ (giáp cỏ/vỉa hè)
    outer_curb_prof = [
        (-0.14, 0.85),
        (-0.14, 0.99),
        (-0.09, 1.02),
        (0.11, 1.02),
        (0.15, 0.99),
        (0.15, 0.85),
    ]
    # Chỉ đá granite phân làn giữa dạo bộ ven hồ & xe đạp/chạy bộ (nằm chính giữa lối đi, không z-fighting)
    lane_curb_prof = [
        (-0.09, 0.89),
        (-0.08, 0.945),
        (0.08, 0.945),
        (0.09, 0.89),
    ]
    for label, (in_pts, out_pts, dirs) in hxh_info["prom_rings"].items():
        curb_mb.add_extruded_profile(out_pts, outer_curb_prof, dirs, closed=True)
        mid_pts = in_pts * 0.46 + out_pts * 0.54
        curb_mb.add_extruded_profile(mid_pts, lane_curb_prof, dirs, closed=True)

    out_items = list(hxh_info["existing_items"])
    for mb in (cap_mb, curb_mb):
        it = mb.to_item()
        if it:
            out_items.append(it)
    return _pack_glb(HXH_WATER_PATH, out_items, generator="Dalat3D-HXH-Lakeside-v2.9")


# ---------------------------------------------------------------------------
# 2. Lan can trụ đá + xích sắt & 2 Chòi vọng cảnh kiểu Pháp (ul_w3_01)
# ---------------------------------------------------------------------------

def _sample_polyline_posts(pts_xz: np.ndarray, dirs_xz: np.ndarray, spacing_m: float = 5.2, inset_m: float = 0.19) -> list[tuple[float, float, float]]:
    """Chia bước đều dọc đoạn bờ kè, trả về danh sách (x, z, yaw)."""
    posts: list[tuple[float, float, float]] = []
    if len(pts_xz) < 2:
        return posts
    acc = 0.0
    next_s = 0.0
    for i in range(len(pts_xz) - 1):
        p0, p1 = pts_xz[i], pts_xz[i + 1]
        d0, d1 = dirs_xz[i], dirs_xz[i + 1]
        seg = p1 - p0
        L = float(np.linalg.norm(seg))
        if L < 0.2:
            continue
        yaw = math.atan2(float(seg[1]), float(seg[0]))
        while next_s <= acc + L:
            t = (next_s - acc) / L
            pos = p0 * (1.0 - t) + p1 * t
            dn = d0 * (1.0 - t) + d1 * t
            dnl = max(1e-6, float(np.linalg.norm(dn)))
            dn = dn / dnl
            px = float(pos[0] + dn[0] * inset_m)
            pz = float(pos[1] + dn[1] * inset_m)
            posts.append((px, pz, yaw))
            next_s += spacing_m
        acc += L
    return posts


def _build_french_gazebo(
    cx: float,
    cz: float,
    y_ground: float,
    y_skirt_min: float,
    stone_mb: MeshBuilder,
    wood_mb: MeshBuilder,
    iron_mb: MeshBuilder,
    roof_mb: MeshBuilder,
    bronze_mb: MeshBuilder,
) -> None:
    """Dựng 1 Chòi vọng cảnh kiểu Pháp lục giác (cột gỗ/đá, lan can sắt, mái ngói lục giác, đỉnh đồng)."""
    sides = 6
    yaw0 = math.pi / 6.0
    # 1. Nền đá granite 2 bậc tam cấp + chân skirt bám DEM
    stone_mb.add_frustum((cx, cz), y_skirt_min, y_ground + 0.18, 3.55, 3.45, sides=sides, yaw=yaw0, cap_top=True)
    stone_mb.add_frustum((cx, cz), y_ground + 0.16, y_ground + 0.36, 3.18, 3.12, sides=sides, yaw=yaw0, cap_top=True)

    y_floor = y_ground + 0.36
    r_col = 2.78
    ang = np.arange(sides, dtype=np.float32) * (2.0 * math.pi / sides) + yaw0
    col_pts = [(cx + math.cos(float(a)) * r_col, cz + math.sin(float(a)) * r_col) for a in ang]

    # 2. 6 cột trụ chân đá - thân gỗ & 5 nhịp lan can sắt (chừa nhịp i=0 làm lối vào)
    for i, (px, pz) in enumerate(col_pts):
        col_yaw = float(ang[i])
        # Chân đá cột
        stone_mb.add_box((px, y_floor + 0.34, pz), (0.32, 0.68, 0.32), yaw=col_yaw)
        stone_mb.add_box((px, y_floor + 0.70, pz), (0.36, 0.08, 0.36), yaw=col_yaw)
        # Thân cột gỗ Pháp + đầu cột
        wood_mb.add_box((px, y_floor + 1.88, pz), (0.20, 2.36, 0.20), yaw=col_yaw)
        wood_mb.add_box((px, y_floor + 3.06, pz), (0.30, 0.12, 0.30), yaw=col_yaw)

    for i in range(sides):
        if i == 0:
            continue  # lối lên chòi
        p0 = np.array([col_pts[i][0], 0.0, col_pts[i][1]], dtype=np.float32)
        p1 = np.array([col_pts[(i + 1) % sides][0], 0.0, col_pts[(i + 1) % sides][1]], dtype=np.float32)
        mid = 0.5 * (p0 + p1)
        seg = p1 - p0
        seg_len = float(np.linalg.norm(seg))
        ryaw = math.atan2(float(seg[0]), float(seg[2]))
        # Tay vịn gỗ & thanh sắt trên/dưới
        wood_mb.add_box((float(mid[0]), y_floor + 0.92, float(mid[2])), (0.10, 0.07, seg_len - 0.16), yaw=ryaw)
        iron_mb.add_box((float(mid[0]), y_floor + 0.14, float(mid[2])), (0.05, 0.05, seg_len - 0.18), yaw=ryaw)
        # 5 con tiện sắt đứng giữa nhịp
        for k in range(1, 6):
            t = k / 6.0
            bx = float(p0[0] * (1.0 - t) + p1[0] * t)
            bz = float(p0[2] * (1.0 - t) + p1[2] * t)
            iron_mb.add_box((bx, y_floor + 0.53, bz), (0.04, 0.74, 0.04), yaw=ryaw)

    # 3. Diềm gỗ + kèo mái + mái ngói lục giác 2 tầng kiểu Pháp + chóp đồng
    y_eave = y_floor + 3.12
    wood_mb.add_frustum((cx, cz), y_eave - 0.14, y_eave + 0.08, 3.02, 3.15, sides=sides, yaw=yaw0, cap_top=True)
    # Mái chính nhô rộng 3.72m
    roof_mb.add_frustum((cx, cz), y_eave + 0.04, y_eave + 1.28, 3.72, 1.38, sides=sides, yaw=yaw0, cap_top=True, cap_bottom=True)
    # Cổ thoáng lục giác nhỏ trên mái
    wood_mb.add_frustum((cx, cz), y_eave + 1.24, y_eave + 1.60, 1.18, 1.18, sides=sides, yaw=yaw0, cap_top=False)
    # Chóp mái nhọn tầng trên
    roof_mb.add_frustum((cx, cz), y_eave + 1.56, y_eave + 2.48, 1.48, 0.10, sides=sides, yaw=yaw0, cap_top=True, cap_bottom=True)
    # Đỉnh đồng patina
    bronze_mb.add_frustum((cx, cz), y_eave + 2.44, y_eave + 2.95, 0.13, 0.02, sides=6, yaw=yaw0, cap_top=True)


def upgrade_ul_w3_01(
    hxh_info: dict[str, Any],
    sampler: TerrainSurfaceSampler,
    road_tree: cKDTree,
    hero_boxes: list[tuple[float, float, float, float]],
) -> dict[str, Any]:
    g, b = glb_toolkit.read_glb_raw(UL_W3_01_PATH)
    out_items = _extract_existing_meshes(g, b)

    # Vật liệu mới cho lan can & 2 chòi vọng cảnh
    post_mat = {
        "name": "lakeside_granite_cap_railing_post",
        "pbrMetallicRoughness": {"baseColorFactor": [0.68, 0.67, 0.64, 1.0], "metallicFactor": 0.04, "roughnessFactor": 0.72},
    }
    chain_mat = {
        "name": "wrought_iron_balustrade_lakeside_chain",
        "pbrMetallicRoughness": {"baseColorFactor": [0.16, 0.18, 0.20, 1.0], "metallicFactor": 0.74, "roughnessFactor": 0.36},
    }
    gaz_stone_mat = {
        "name": "lakeside_granite_cap_gazebo_base",
        "pbrMetallicRoughness": {"baseColorFactor": [0.64, 0.63, 0.60, 1.0], "metallicFactor": 0.05, "roughnessFactor": 0.74},
    }
    gaz_wood_mat = {
        "name": "dalat_gazebo_fine_wood_column",
        "pbrMetallicRoughness": {"baseColorFactor": [0.38, 0.24, 0.15, 1.0], "metallicFactor": 0.04, "roughnessFactor": 0.64},
    }
    gaz_iron_mat = {
        "name": "wrought_iron_balustrade_gazebo",
        "pbrMetallicRoughness": {"baseColorFactor": [0.15, 0.17, 0.19, 1.0], "metallicFactor": 0.74, "roughnessFactor": 0.36},
    }
    gaz_roof_mat = {
        "name": "marseille_corrugated_roof_tiles_gazebo",
        "pbrMetallicRoughness": {"baseColorFactor": [0.58, 0.24, 0.17, 1.0], "metallicFactor": 0.03, "roughnessFactor": 0.70},
    }
    gaz_bronze_mat = {
        "name": "bronze_patina_gazebo_finial",
        "pbrMetallicRoughness": {"baseColorFactor": [0.34, 0.45, 0.38, 1.0], "metallicFactor": 0.78, "roughnessFactor": 0.40},
    }

    post_mb = MeshBuilder(f"{V29_PREFIX}Lakeside_Railing_Stone_Posts", post_mat, uv_scale_m=1.5)
    chain_mb = MeshBuilder(f"{V29_PREFIX}Lakeside_Railing_Iron_Chains", chain_mat, uv_scale_m=1.2)
    gaz_stone_mb = MeshBuilder(f"{V29_PREFIX}French_Gazebo_Stone_Base", gaz_stone_mat, uv_scale_m=2.0)
    gaz_wood_mb = MeshBuilder(f"{V29_PREFIX}French_Gazebo_Wood_Columns", gaz_wood_mat, uv_scale_m=1.8)
    gaz_iron_mb = MeshBuilder(f"{V29_PREFIX}French_Gazebo_Iron_Balustrade", gaz_iron_mat, uv_scale_m=1.4)
    gaz_roof_mb = MeshBuilder(f"{V29_PREFIX}French_Gazebo_Hex_Tile_Roof", gaz_roof_mat, uv_scale_m=1.7)
    gaz_bronze_mb = MeshBuilder(f"{V29_PREFIX}French_Gazebo_Bronze_Finial", gaz_bronze_mat, uv_scale_m=1.2)

    # Các đoạn bờ ngắm cảnh chính dọc đường Trần Quốc Toản (Cầu Ông Đạo - Thủy Tạ - Lâm Viên - Yersin - Thanh Thủy)
    main_pts, main_dirs = hxh_info["emb_rings"]["main_shore"]
    pen_e_pts, pen_e_dirs = hxh_info["emb_rings"]["peninsula_east"]

    railing_segments = [
        (main_pts[217:237], main_dirs[217:237]),  # Cầu Ông Đạo -> Bờ Tây Nam
        (main_pts[237:297], main_dirs[237:297]),  # Đối diện Thủy Tạ -> Quảng trường Lâm Viên -> Yersin
        (pen_e_pts[2:25], pen_e_dirs[2:25]),     # Mũi bán đảo Công viên Yersin / Thanh Thủy
    ]

    total_posts = 0
    total_chains = 0
    for seg_pts, seg_dirs in railing_segments:
        posts = _sample_polyline_posts(seg_pts, seg_dirs, spacing_m=7.4, inset_m=0.19)
        # Lọc nếu chạm lòng đường nhựa (< 1.2m)
        valid_posts = []
        for px, pz, yaw in posts:
            d_r, _ = road_tree.query([px, pz])
            if d_r < 1.2:
                valid_posts.append(None)
                continue
            valid_posts.append((px, pz, yaw))
            # Dựng trụ đá granite kiểu Pháp trên mũ kè (y = 0.90 .. 1.90m) gọn tối ưu
            post_mb.add_box((px, 1.38, pz), (0.24, 0.90, 0.24), yaw=yaw)
            post_mb.add_frustum((px, pz), 1.82, 1.93, 0.19, 0.025, sides=4, yaw=yaw + math.pi * 0.25, cap_top=True, flat=True)
            total_posts += 1

        # Dây xích sắt rèn võng catenary 3 đoạn nối giữa các trụ kề nhau
        n_sub = 3
        for i in range(len(valid_posts) - 1):
            a, b_p = valid_posts[i], valid_posts[i + 1]
            if a is None or b_p is None:
                continue
            dist = math.hypot(b_p[0] - a[0], b_p[1] - a[1])
            if dist > 9.0 or dist < 1.5:
                continue
            for s in range(n_sub):
                t0, t1 = s / n_sub, (s + 1) / n_sub
                sag0 = 4.0 * t0 * (1.0 - t0) * 0.20
                sag1 = 4.0 * t1 * (1.0 - t1) * 0.20
                q0 = np.array([a[0] * (1.0 - t0) + b_p[0] * t0, 1.58 - sag0, a[1] * (1.0 - t0) + b_p[1] * t0], dtype=np.float32)
                q1 = np.array([a[0] * (1.0 - t1) + b_p[0] * t1, 1.58 - sag1, a[1] * (1.0 - t1) + b_p[1] * t1], dtype=np.float32)
                chain_mb.add_tube_segment(q0, q1, radius=0.025, sides=3)
            total_chains += 1

    # 2 Chòi vọng cảnh kiểu Pháp tại 2 điểm ngắm hồ đẹp đã kiểm chứng DEM & khoảng hở đường/hồ/Hero
    gazebo_candidates = [
        ("Gazebo_ThuyTa_Viewpoint", -300.0, 150.0),
        ("Gazebo_LamVien_Yersin", 195.0, 65.0),
    ]
    placed_gazebos: list[tuple[float, float]] = []
    for gname, gx, gz in gazebo_candidates:
        d_road, _ = road_tree.query([gx, gz])
        in_water = hxh_info["water_poly"].buffer(4.0).contains(Point(gx, gz))
        in_hero = _point_in_boxes(gx, gz, hero_boxes)
        if d_road < 8.0 or in_water or in_hero:
            raise RuntimeError(f"Vi trí chòi {gname} không an toàn: d_road={d_road:.1f}, in_water={in_water}, in_hero={in_hero}")
        # Lấy mẫu DEM quanh bán kính 3.5m để bám kín địa hình không hở chân
        ys = [float(sampler.sample(gx + dx, gz + dz)) for dx in (-3.2, 0.0, 3.2) for dz in (-3.2, 0.0, 3.2)]
        y_center = float(sampler.sample(gx, gz))
        y_min_skirt = min(ys) - 1.6
        _build_french_gazebo(
            gx, gz, y_center, y_min_skirt,
            gaz_stone_mb, gaz_wood_mb, gaz_iron_mb, gaz_roof_mb, gaz_bronze_mb
        )
        placed_gazebos.append((gx, gz))

    for mb in (post_mb, chain_mb, gaz_stone_mb, gaz_wood_mb, gaz_iron_mb, gaz_roof_mb, gaz_bronze_mb):
        it = mb.to_item()
        if it:
            out_items.append(it)

    st = _pack_glb(UL_W3_01_PATH, out_items, generator="Dalat3D-HXH-Railing-Gazebo-v2.9")
    print(f"[ul_w3_01] posts={total_posts}, chains={total_chains}, gazebos={len(placed_gazebos)} ({placed_gazebos}), size={st['size_bytes']/1024:.1f} KB, tris={st['triangles']}")
    return {"stats": st, "gazebos": placed_gazebos, "posts": total_posts, "chains": total_chains}


# ---------------------------------------------------------------------------
# 3. Dải bồn hoa Cẩm Tú Cầu & Dã Quỳ nhiều tầng sắc màu bám sát DEM (ul_w3_02)
# ---------------------------------------------------------------------------

def upgrade_ul_w3_02(
    hxh_info: dict[str, Any],
    sampler: TerrainSurfaceSampler,
    road_tree: cKDTree,
    hero_boxes: list[tuple[float, float, float, float]],
    gazebo_centers: list[tuple[float, float]],
) -> dict[str, Any]:
    g, b = glb_toolkit.read_glb_raw(UL_W3_02_PATH)
    out_items = _extract_existing_meshes(g, b)

    # Thu thập tọa độ bồn hoa cũ để tránh đè khít vào nhau
    old_planter_pts = []
    for it in out_items:
        if "planter_split_granite" in it["name"]:
            old_planter_pts.append(it["pos"][:, [0, 2]])
    old_tree = cKDTree(np.vstack(old_planter_pts)) if old_planter_pts else None

    mat_stone = {
        "name": "planter_split_granite_v29",
        "pbrMetallicRoughness": {"baseColorFactor": [0.54, 0.53, 0.50, 1.0], "metallicFactor": 0.04, "roughnessFactor": 0.84},
    }
    mat_soil = {
        "name": "highland_humus_soil_v29",
        "pbrMetallicRoughness": {"baseColorFactor": [0.22, 0.15, 0.10, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.92},
    }
    mat_leaf = {
        "name": "hydrangea_leaf_green_v29",
        "pbrMetallicRoughness": {"baseColorFactor": [0.16, 0.36, 0.14, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.78},
    }
    mat_blue = {
        "name": "hydrangea_bloom_sky_blue_v29",
        "pbrMetallicRoughness": {"baseColorFactor": [0.42, 0.65, 0.94, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.68},
    }
    mat_lav = {
        "name": "hydrangea_bloom_lavender_v29",
        "pbrMetallicRoughness": {"baseColorFactor": [0.64, 0.52, 0.90, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.68},
    }
    mat_pink = {
        "name": "hydrangea_bloom_pastel_pink_v29",
        "pbrMetallicRoughness": {"baseColorFactor": [0.92, 0.58, 0.72, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.68},
    }
    mat_gold = {
        "name": "dalat_marigold_da_quy_gold_v29",
        "pbrMetallicRoughness": {"baseColorFactor": [0.98, 0.74, 0.10, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.66},
    }

    mb_stone = MeshBuilder(f"{V29_PREFIX}Planter_Split_Granite", mat_stone, uv_scale_m=2.0)
    mb_soil = MeshBuilder(f"{V29_PREFIX}Highland_Humus_Soil", mat_soil, uv_scale_m=2.0)
    mb_leaf = MeshBuilder(f"{V29_PREFIX}Hydrangea_Leaf_Green", mat_leaf, uv_scale_m=1.5)
    mb_blue = MeshBuilder(f"{V29_PREFIX}Hydrangea_Bloom_SkyBlue", mat_blue, uv_scale_m=1.2)
    mb_lav = MeshBuilder(f"{V29_PREFIX}Hydrangea_Bloom_Lavender", mat_lav, uv_scale_m=1.2)
    mb_pink = MeshBuilder(f"{V29_PREFIX}Hydrangea_Bloom_PastelPink", mat_pink, uv_scale_m=1.2)
    mb_gold = MeshBuilder(f"{V29_PREFIX}Dalat_Marigold_DaQuy_Gold", mat_gold, uv_scale_m=1.2)
    bloom_mbs = [mb_blue, mb_lav, mb_pink]

    # Tạo danh sách ứng viên bám dọc ngoài lối đi bộ (offset 2.2m & 4.4m từ mép ngoài promenade)
    # Ưu tiên các đoạn ngắm cảnh chính bờ Nam – Đông – Tây Nam – bán đảo Công viên Yersin
    _, prom_main_out, prom_main_dirs = hxh_info["prom_rings"]["main_shore"]
    _, prom_pen_out, prom_pen_dirs = hxh_info["prom_rings"]["peninsula_east"]

    shore_segments = [
        (prom_main_out[217:297], prom_main_dirs[217:297]),
        (prom_pen_out[2:26], prom_pen_dirs[2:26]),
    ]

    placed_centers: list[tuple[float, float]] = []
    rng = np.random.default_rng(20261215)

    for out_pts, dirs in shore_segments:
        # Nội suy điểm dọc bờ mỗi 7.5m
        for i in range(len(out_pts) - 1):
            p0, p1 = out_pts[i], out_pts[i + 1]
            d0, d1 = dirs[i], dirs[i + 1]
            seg = p1 - p0
            L = float(np.linalg.norm(seg))
            if L < 0.5:
                continue
            steps = max(1, int(L // 7.5))
            yaw = math.atan2(float(seg[1]), float(seg[0]))
            for s in range(steps):
                t = (s + 0.5) / steps
                bp = p0 * (1.0 - t) + p1 * t
                dn = d0 * (1.0 - t) + d1 * t
                dn /= max(1e-6, float(np.linalg.norm(dn)))
                for off_d in (2.2, 5.5):
                    fx = float(bp[0] + dn[0] * off_d)
                    fz = float(bp[1] + dn[1] * off_d)

                    # Kiểm tra các cổng an toàn:
                    # 1) Không đè mặt nước Hồ Xuân Hương & đảo Thủy Tạ
                    pt2d = Point(fx, fz)
                    if hxh_info["water_poly"].buffer(2.2).contains(pt2d):
                        continue
                    if hxh_info["island_polys"].buffer(1.8).contains(pt2d):
                        continue
                    # 2) Không đè lên lòng đường nhựa (tối thiểu 3.4m tính từ tâm bồn hoa dài 3.6m x 1.5m)
                    d_road, _ = road_tree.query([fx, fz])
                    if d_road < 3.4:
                        continue
                    # 3) Không đè Hero Landmark hoặc 2 chòi vọng cảnh
                    if _point_in_boxes(fx, fz, hero_boxes):
                        continue
                    if any(math.hypot(fx - gx, fz - gz) < 6.2 for gx, gz in gazebo_centers):
                        continue
                    # 4) Không chồng lên bồn hoa cũ hoặc bồn hoa mới đã đặt
                    if old_tree is not None:
                        d_old, _ = old_tree.query([fx, fz])
                        if d_old < 4.2:
                            continue
                    if any(math.hypot(fx - px, fz - pz) < 11.2 for px, pz in placed_centers):
                        continue

                    # Lấy cao độ DEM xung quanh bồn hoa
                    y_dem = float(sampler.sample(fx, fz))
                    y_edges = [
                        float(sampler.sample(fx + dx, fz + dz))
                        for dx in (-1.6, 1.6) for dz in (-1.0, 1.0)
                    ]
                    # Vùng sát mép promenade (y_dem < 0.85 do khoét lòng hồ): neo tối thiểu y=0.90 để ngang bằng mặt đường dạo,
                    # còn lại bám sát DEM bờ hồ với skirt cắm sâu -1.2m dưới điểm thấp nhất!
                    y_base = max(0.90, y_dem) if off_d < 3.5 else max(0.90, max(y_dem, min(y_edges) + 0.1))
                    if y_dem > 0.85:
                        y_base = y_dem
                    y_skirt = min(min(y_edges) - 1.2, y_base - 1.1)

                    placed_centers.append((fx, fz))
                    bed_len = float(rng.uniform(3.4, 4.4))
                    bed_w = float(rng.uniform(1.35, 1.75))
                    bed_h = float(y_base + 0.36 - y_skirt)
                    y_mid_box = 0.5 * (y_skirt + y_base + 0.36)

                    # Tường đá granite bồn hoa + đất mùn
                    mb_stone.add_box((fx, y_mid_box, fz), (bed_len, bed_h, bed_w), yaw=yaw)
                    mb_soil.add_box((fx, y_base + 0.35, fz), (bed_len - 0.24, 0.14, bed_w - 0.24), yaw=yaw)

                    # Tầng lá xanh & đa tầng hoa Cẩm Tú Cầu + Dã Quỳ
                    tx_dir = math.cos(yaw)
                    tz_dir = math.sin(yaw)
                    nx_dir = -tz_dir
                    nz_dir = tx_dir

                    # 3 cụm tán lá gốc
                    for li in range(3):
                        u_off = (-0.32 + li * 0.32) * bed_len
                        lx = fx + tx_dir * u_off
                        lz = fz + tz_dir * u_off
                        mb_leaf.add_icosahedron_cluster((lx, y_base + 0.56, lz), 0.62, 0.34, 0.56, yaw=yaw + li * 0.7)

                    # Tầng cao phía sau (Cẩm Tú Cầu nhiều màu) & tầng thấp phía trước (Hoa Dã Quỳ vàng)
                    color_idx = len(placed_centers) % 3
                    for bi in range(4):
                        u_off = (-0.36 + bi * 0.24) * bed_len + float(rng.uniform(-0.08, 0.08))
                        v_off = float(rng.uniform(-0.14, 0.22)) * bed_w
                        bx = fx + tx_dir * u_off + nx_dir * v_off
                        bz = fz + tz_dir * u_off + nz_dir * v_off
                        # Tầng Cẩm Tú Cầu cao 0.74..0.95m
                        bloom_mbs[(color_idx + bi) % 3].add_icosahedron_cluster(
                            (bx, y_base + float(rng.uniform(0.72, 0.90)), bz),
                            float(rng.uniform(0.28, 0.36)),
                            float(rng.uniform(0.25, 0.31)),
                            float(rng.uniform(0.28, 0.36)),
                            yaw=float(rng.uniform(0, math.pi)),
                        )
                    # Tầng Dã Quỳ vàng viền phía trước/xen kẽ
                    for mi in range(3):
                        u_off = (-0.30 + mi * 0.30) * bed_len + float(rng.uniform(-0.07, 0.07))
                        v_off = float(rng.uniform(-0.34, -0.10)) * bed_w
                        mx = fx + tx_dir * u_off + nx_dir * v_off
                        mz = fz + tz_dir * u_off + nz_dir * v_off
                        mb_gold.add_icosahedron_cluster(
                            (mx, y_base + float(rng.uniform(0.62, 0.78)), mz),
                            float(rng.uniform(0.24, 0.30)),
                            float(rng.uniform(0.21, 0.27)),
                            float(rng.uniform(0.24, 0.30)),
                            yaw=float(rng.uniform(0, math.pi)),
                        )

    for mb in (mb_stone, mb_soil, mb_leaf, mb_blue, mb_lav, mb_pink, mb_gold):
        it = mb.to_item()
        if it:
            out_items.append(it)

    st = _pack_glb(UL_W3_02_PATH, out_items, generator="Dalat3D-HXH-Hydrangea-DaQuy-v2.9")
    print(f"[ul_w3_02] new_planters={len(placed_centers)}, size={st['size_bytes']/1024:.1f} KB, tris={st['triangles']}")
    return {"stats": st, "new_planters": len(placed_centers)}


def main() -> int:
    before_sizes = {
        p.name: p.stat().st_size
        for p in (HXH_WATER_PATH, UL_W3_01_PATH, UL_W3_02_PATH, UL_W3_03_PATH)
    }
    before_total = sum(before_sizes.values())
    print(f"Tổng dung lượng ban đầu (4 tệp HXH + ul_w3): {before_total / (1024*1024):.3f} MB")

    g_w, b_w = glb_toolkit.read_glb_raw(HXH_WATER_PATH)
    hxh_info = _extract_hxh_rings(g_w, b_w)
    sampler = TerrainSurfaceSampler()
    road_tree = _load_road_asphalt_tree()
    hero_boxes = _load_hero_exclusion_boxes()

    st_water = build_hxh_embankment_and_curbs(hxh_info)
    print(f"[water_ho_xuan_huong] size={st_water['size_bytes']/1024:.1f} KB, tris={st_water['triangles']}, nan={st_water['nan_inf_count']}")

    res_01 = upgrade_ul_w3_01(hxh_info, sampler, road_tree, hero_boxes)
    res_02 = upgrade_ul_w3_02(hxh_info, sampler, road_tree, hero_boxes, res_01["gazebos"])
    st_03 = glb_toolkit.validate_glb_file(UL_W3_03_PATH)

    after_sizes = {
        p.name: p.stat().st_size
        for p in (HXH_WATER_PATH, UL_W3_01_PATH, UL_W3_02_PATH, UL_W3_03_PATH)
    }
    after_total = sum(after_sizes.values())
    delta_bytes = after_total - ORIGINAL_GROUP_BYTES

    print("\n=== TỔNG KẾT KIỂM ĐỊNH v2.9 (HXH + ul_w3) ===")
    for name, st in [
        (HXH_WATER_PATH.name, st_water),
        (UL_W3_01_PATH.name, res_01["stats"]),
        (UL_W3_02_PATH.name, res_02["stats"]),
        (UL_W3_03_PATH.name, st_03),
    ]:
        print(
            f"  - {name}: {st['size_bytes']/1024:.1f} KB | tris={st['triangles']} | "
            f"nan_inf={st['nan_inf_count']} | transmission={st['khr_materials_transmission']}"
        )
        assert st["nan_inf_count"] == 0, f"Lỗi NaN/Inf trong {name}"
        assert st["khr_materials_transmission"] is False, f"Lỗi KHR_materials_transmission trong {name}"
        assert st["size_bytes"] <= 25 * 1024 * 1024, f"Vượt 25MB trong {name}"

    print(f"Tổng dung lượng gốc: {ORIGINAL_GROUP_BYTES / (1024*1024):.3f} MB -> sau v2.9: {after_total / (1024*1024):.3f} MB (chênh lệch: {delta_bytes / (1024*1024):+.3f} MB, giới hạn <= +2.800 MB)")
    if delta_bytes > MAX_DELTA_BYTES:
        raise RuntimeError(f"Vượt quá giới hạn tăng dung lượng: {delta_bytes} > {MAX_DELTA_BYTES}")
    print("VALIDATION_PASS_100")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
