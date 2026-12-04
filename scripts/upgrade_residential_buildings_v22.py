#!/usr/bin/env python3
"""
upgrade_residential_buildings_v22.py — Nâng Cấp Kiến Trúc Chi Tiết Nhà Dân Đà Lạt 3D (v2.2)
===========================================================================================
1. Trích xuất toàn bộ footprint nhà OSM từ 57 ô (228 mảnh _Q1..Q4) hiện hành, tự động chia lô
   các dãy nhà phố dài trên OSM thành từng căn shophouse nhịp 5.5m–7.5m sát vách nhau.
2. Dựng lại 100% nhà dân với kiến trúc chi tiết 3D Đà Lạt (0 ảnh nhúng trùng lặp):
   - Móng đá chẻ taluy vát loe bám dốc địa hình + bậc tam cấp đá mặt tiền
   - Tầng trệt shophouse cửa tiệm cafe/cửa hàng + mái đón hiên 3D nhô 0.95m
   - Mặt đứng tầng lầu 3 phong cách (Vữa kem cửa chớp xanh, Pháp vàng đất cửa vòm, Hiện đại lam gỗ)
     khớp chẵn từng gian x tầng (UV chuẩn mét, không méo tỷ lệ cửa sổ)
   - Tường hông/đầu hồi tam giác không cửa sổ (tránh lỗi cắt cửa ở đầu hồi)
   - Gờ phào chỉ phân tầng, ban công nhô 0.88m + lan can 3 mặt, mái dốc có diềm & bề dày thật
   - Chi tiết trên mái: Cửa sổ áp mái (Dormer), Ống khói đá/gạch, Tum cầu thang, Bồn nước & Solar
3. Bổ sung lấp đầy nhà phố bám dốc theo mạng đường thực (`osm_real_roads_T_*.glb`) + lọc ảnh vệ tinh
   tránh 100% hồ nước, đường, 193 công trình biểu tượng, công viên xanh & rừng thông trên 25 ô RING_0/RING_1.
4. Dọn cây xanh trong `assets/vegetation/instances_T_*.json` không mọc xuyên qua mái nhà vừa dựng.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import math
import os
import pathlib
import re
import sys
import time
from typing import Any

import numpy as np
import scipy.ndimage as ndi
import scipy.sparse as sp
import scipy.sparse.csgraph as csg
from scipy.spatial import ConvexHull
from PIL import Image, ImageDraw

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit
from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler

REPO_ROOT = glb_toolkit.REPO_ROOT
ASSETS = REPO_ROOT / "assets"
OSM_BLDG_DIR = ASSETS / "osm_true_buildings"
ROAD_DIR = ASSETS / "osm_true_roads_hydro"
DEM_DIR = ASSETS / "satellite_dem_tiles"
WATER_DIR = ASSETS / "water_bodies"
VEG_DIR = ASSETS / "vegetation"

TILE_SIZE_M = 2000.0
HALF_TILE_M = 1000.0

# Khai báo vật liệu chuẩn khớp 100% với js/pbr_material_library.js (Dalat_Arch_*)
MATERIAL_DEFS: dict[str, dict[str, Any]] = {
    "Dalat_Arch_Foundation_SplitStone": {
        "baseColorFactor": [0.35, 0.37, 0.40, 1.0],
        "roughnessFactor": 0.88,
        "metallicFactor": 0.04,
    },
    "Dalat_Arch_Facade_Cream": {
        "baseColorFactor": [0.92, 0.88, 0.78, 1.0],
        "roughnessFactor": 0.85,
        "metallicFactor": 0.04,
    },
    "Dalat_Arch_Facade_Ochre": {
        "baseColorFactor": [0.87, 0.77, 0.61, 1.0],
        "roughnessFactor": 0.86,
        "metallicFactor": 0.04,
    },
    "Dalat_Arch_Facade_Modern": {
        "baseColorFactor": [0.94, 0.92, 0.89, 1.0],
        "roughnessFactor": 0.82,
        "metallicFactor": 0.06,
    },
    "Dalat_Arch_Shopfront": {
        "baseColorFactor": [0.88, 0.84, 0.76, 1.0],
        "roughnessFactor": 0.80,
        "metallicFactor": 0.06,
    },
    "Dalat_Arch_Wall_Solid_Cream": {
        "baseColorFactor": [0.88, 0.84, 0.75, 1.0],
        "roughnessFactor": 0.86,
        "metallicFactor": 0.02,
    },
    "Dalat_Arch_Wall_Solid_Ochre": {
        "baseColorFactor": [0.84, 0.74, 0.58, 1.0],
        "roughnessFactor": 0.86,
        "metallicFactor": 0.02,
    },
    "Dalat_Arch_Wall_Solid_Modern": {
        "baseColorFactor": [0.91, 0.89, 0.85, 1.0],
        "roughnessFactor": 0.84,
        "metallicFactor": 0.03,
    },
    "Dalat_Arch_Trim_Cornice": {
        "baseColorFactor": [0.93, 0.90, 0.83, 1.0],
        "roughnessFactor": 0.76,
        "metallicFactor": 0.04,
    },
    "Dalat_Arch_Balcony_Railing": {
        "baseColorFactor": [0.24, 0.25, 0.28, 1.0],
        "roughnessFactor": 0.48,
        "metallicFactor": 0.35,
    },
    "Dalat_Roof_ClayTerracotta": {
        "baseColorFactor": [0.68, 0.27, 0.17, 1.0],
        "roughnessFactor": 0.72,
        "metallicFactor": 0.04,
    },
    "Dalat_Roof_PineGreen": {
        "baseColorFactor": [0.18, 0.36, 0.27, 1.0],
        "roughnessFactor": 0.50,
        "metallicFactor": 0.24,
    },
    "Dalat_Roof_FrenchSlate": {
        "baseColorFactor": [0.23, 0.25, 0.30, 1.0],
        "roughnessFactor": 0.66,
        "metallicFactor": 0.08,
    },
    "Dalat_Roof_HighlandBlue": {
        "baseColorFactor": [0.22, 0.34, 0.44, 1.0],
        "roughnessFactor": 0.48,
        "metallicFactor": 0.28,
    },
    "Dalat_Roof_ZincSilver": {
        "baseColorFactor": [0.56, 0.60, 0.65, 1.0],
        "roughnessFactor": 0.42,
        "metallicFactor": 0.46,
    },
    "Dalat_Arch_ConcreteSlab": {
        "baseColorFactor": [0.46, 0.49, 0.53, 1.0],
        "roughnessFactor": 0.85,
        "metallicFactor": 0.04,
    },
    "Dalat_P2_Greenhouse_Poly_Blend80": {
        "baseColorFactor": [0.86, 0.91, 0.94, 0.76],
        "roughnessFactor": 0.34,
        "metallicFactor": 0.05,
        "alphaMode": "BLEND",
    },
}

# Các vùng mảng xanh di sản & công viên nội đô KHÔNG được phép sinh nhà infill
# Tọa độ theo hệ glTF Y-Up (x = x_m, z = -y_north_m)
PROTECTED_GREEN_ZONES_XZ: list[tuple[float, float, float, float]] = [
    (-280.0, 680.0, -860.0, -100.0),    # Sân Golf Đồi Cù & ven bờ Bắc HXH
    (430.0, 960.0, -890.0, -450.0),     # Vườn Hoa Thành Phố Đà Lạt
    (-430.0, 340.0, -155.0, 260.0),     # Quảng trường Lâm Viên, CV Yersin & CV Ánh Sáng
    (-690.0, -420.0, -210.0, 25.0),     # Công viên Thủy Tạ & Cầu Ông Đạo bờ Tây HXH
    (-1950.0, 350.0, 4150.0, 5600.0),   # Hồ Tuyền Lâm & Thiền Viện Trúc Lâm
    (-3450.0, -2600.0, -1100.0, -700.0),# Thác Cam Ly
    (300.0, 750.0, 3950.0, 4450.0),     # Thác Datanla
    (380.0, 950.0, 7950.0, 8650.0),     # Thác Prenn
]


def parse_tile_center(tid: str) -> tuple[int, int, float, float]:
    m = re.match(r"T_([EW])(\d+)_([NS])(\d+)", tid)
    if not m:
        return 0, 0, 0.0, 0.0
    ix = int(m.group(2)) * (1 if m.group(1) == "E" else -1)
    iy = int(m.group(4)) * (1 if m.group(3) == "N" else -1)
    return ix, iy, ix * TILE_SIZE_M, -iy * TILE_SIZE_M


class MeshAccumulator:
    """Bộ tích lũy hình học theo từng tên vật liệu để xuất batch GLB cực ít draw call."""

    def __init__(self) -> None:
        self.buckets: dict[str, dict[str, list[Any]]] = {}

    def _get(self, mat_name: str) -> dict[str, list[Any]]:
        b = self.buckets.get(mat_name)
        if b is None:
            b = {"pos": [], "norm": [], "uv": [], "idx": [], "vcount": 0}
            self.buckets[mat_name] = b
        return b

    def add_raw(self, mat_name: str, pos: np.ndarray, norm: np.ndarray, uv: np.ndarray, idx: np.ndarray) -> None:
        if len(pos) == 0 or len(idx) == 0:
            return
        b = self._get(mat_name)
        base = b["vcount"]
        b["pos"].append(pos.astype(np.float32))
        b["norm"].append(norm.astype(np.float32))
        b["uv"].append(uv.astype(np.float32))
        b["idx"].append(idx.astype(np.uint32) + base)
        b["vcount"] += len(pos)

    def add_tri(self, mat_name: str, p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, uv0, uv1, uv2) -> None:
        n = np.cross(p1 - p0, p2 - p0)
        nl = float(np.linalg.norm(n))
        if nl < 1e-8:
            return
        n = (n / nl).astype(np.float32)
        b = self._get(mat_name)
        base = b["vcount"]
        b["pos"].append(np.vstack([p0, p1, p2]).astype(np.float32))
        b["norm"].append(np.vstack([n, n, n]))
        b["uv"].append(np.array([uv0, uv1, uv2], dtype=np.float32))
        b["idx"].append(np.array([base, base + 1, base + 2], dtype=np.uint32))
        b["vcount"] += 3

    def add_quad(
        self,
        mat_name: str,
        p0: np.ndarray,
        p1: np.ndarray,
        p2: np.ndarray,
        p3: np.ndarray,
        u0: float = 0.0,
        v0: float = 0.0,
        u1: float = 1.0,
        v1: float = 1.0,
    ) -> None:
        """Thêm tứ giác CCW nhìn từ mặt ngoài: p0(BL) -> p1(BR) -> p2(TR) -> p3(TL)."""
        e1 = p1 - p0
        e2 = p3 - p0
        n = np.cross(e1, e2)
        nl = float(np.linalg.norm(n))
        if nl < 1e-8:
            return
        n = (n / nl).astype(np.float32)
        b = self._get(mat_name)
        base = b["vcount"]
        b["pos"].append(np.vstack([p0, p1, p2, p3]).astype(np.float32))
        b["norm"].append(np.vstack([n, n, n, n]))
        b["uv"].append(np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]], dtype=np.float32))
        b["idx"].append(np.array([base, base + 1, base + 2, base, base + 2, base + 3], dtype=np.uint32))
        b["vcount"] += 4

    def add_box(
        self,
        mat_name: str,
        to_world,
        u_min: float,
        u_max: float,
        y_min: float,
        y_max: float,
        v_min: float,
        v_max: float,
        uv_scale_m: float = 2.4,
        skip_bottom: bool = False,
        skip_top: bool = False,
        uv_y_exact: tuple[float, float] | None = None,
        uv_u_bays: float | None = None,
    ) -> None:
        du = max(0.05, u_max - u_min)
        dy = max(0.05, y_max - y_min)
        dv = max(0.05, v_max - v_min)
        if du <= 0.02 or dy <= 0.02 or dv <= 0.02:
            return

        c000 = to_world(u_min, y_min, v_min)
        c100 = to_world(u_max, y_min, v_min)
        c110 = to_world(u_max, y_max, v_min)
        c010 = to_world(u_min, y_max, v_min)
        c001 = to_world(u_min, y_min, v_max)
        c101 = to_world(u_max, y_min, v_max)
        c111 = to_world(u_max, y_max, v_max)
        c011 = to_world(u_min, y_max, v_max)

        vy0, vy1 = uv_y_exact if uv_y_exact is not None else (0.0, dy / uv_scale_m)
        uu = uv_u_bays if uv_u_bays is not None else (du / uv_scale_m)
        vv = uv_u_bays if uv_u_bays is not None else (dv / uv_scale_m)

        # +V front, -V back, +U right, -U left, +Y top, -Y bottom (tất cả CCW nhìn từ ngoài)
        self.add_quad(mat_name, c001, c101, c111, c011, 0.0, vy0, uu, vy1)
        self.add_quad(mat_name, c100, c000, c010, c110, 0.0, vy0, uu, vy1)
        self.add_quad(mat_name, c101, c100, c110, c111, 0.0, vy0, vv, vy1)
        self.add_quad(mat_name, c000, c001, c011, c010, 0.0, vy0, vv, vy1)
        if not skip_top:
            self.add_quad(mat_name, c011, c111, c110, c010, 0.0, 0.0, du / uv_scale_m, dv / uv_scale_m)
        if not skip_bottom:
            self.add_quad(mat_name, c000, c100, c101, c001, 0.0, 0.0, du / uv_scale_m, dv / uv_scale_m)

    def write_glb(self, out_path: pathlib.Path, tile_label: str) -> dict[str, Any]:
        mat_names = sorted(self.buckets.keys())
        materials = []
        new_bvs = []
        new_accs = []
        bin_parts = []
        cur_off = 0
        prims = []

        def push_arr(arr: np.ndarray, target: int, acc_type: str, comp_type: int, minmax: bool = False) -> int:
            nonlocal cur_off
            raw = arr.tobytes()
            padded = glb_toolkit.pad4(raw, b"\x00")
            bv_i = len(new_bvs)
            new_bvs.append({"buffer": 0, "byteOffset": cur_off, "byteLength": len(raw), "target": target})
            bin_parts.append(padded)
            cur_off += len(padded)
            acc = {"bufferView": bv_i, "componentType": comp_type, "count": int(len(arr)), "type": acc_type}
            if minmax:
                acc["min"] = [round(float(v), 5) for v in arr.min(axis=0)]
                acc["max"] = [round(float(v), 5) for v in arr.max(axis=0)]
            acc_i = len(new_accs)
            new_accs.append(acc)
            return acc_i

        for mname in mat_names:
            b = self.buckets[mname]
            pos = np.concatenate(b["pos"], axis=0).astype("<f4")
            norm = np.concatenate(b["norm"], axis=0).astype("<f4")
            uv = np.concatenate(b["uv"], axis=0).astype("<f4")
            idx = np.concatenate(b["idx"], axis=0)
            if len(pos) == 0 or len(idx) == 0:
                continue

            mdef = MATERIAL_DEFS.get(
                mname,
                {"baseColorFactor": [0.85, 0.85, 0.85, 1.0], "roughnessFactor": 0.8, "metallicFactor": 0.05},
            )
            mat_obj: dict[str, Any] = {
                "name": mname,
                "pbrMetallicRoughness": {
                    "baseColorFactor": mdef["baseColorFactor"],
                    "roughnessFactor": mdef["roughnessFactor"],
                    "metallicFactor": mdef["metallicFactor"],
                },
            }
            if mdef.get("alphaMode"):
                mat_obj["alphaMode"] = mdef["alphaMode"]
            if "Greenhouse" in mname:
                mat_obj["emissiveFactor"] = [1.0, 0.44, 0.04]

            mi = len(materials)
            materials.append(mat_obj)

            p_acc = push_arr(pos, 34962, "VEC3", 5126, minmax=True)
            n_acc = push_arr(norm, 34962, "VEC3", 5126)
            u_acc = push_arr(uv, 34962, "VEC2", 5126)
            if len(pos) < 65535:
                i_acc = push_arr(idx.astype("<u2"), 34963, "SCALAR", 5123)
            else:
                i_acc = push_arr(idx.astype("<u4"), 34963, "SCALAR", 5125)

            prims.append({
                "attributes": {"POSITION": p_acc, "NORMAL": n_acc, "TEXCOORD_0": u_acc},
                "indices": i_acc,
                "material": mi,
            })

        new_bin = b"".join(bin_parts)
        g = {
            "asset": {"version": "2.0", "generator": "Dalat3D-ResidentialArch-v2.2"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"name": f"osm_buildings_{tile_label}", "mesh": 0}],
            "meshes": [{"name": f"osm_buildings_{tile_label}", "primitives": prims}],
            "materials": materials,
            "accessors": new_accs,
            "bufferViews": new_bvs,
            "buffers": [{"byteLength": len(new_bin)}],
        }
        glb_toolkit.write_glb_raw(out_path, g, new_bin)
        return glb_toolkit.validate_glb_file(out_path)


def extract_prim_arrays(g: dict, b: bytes, pr: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray]:
    accs, bvs = g["accessors"], g["bufferViews"]

    def read_vec(attr_name: str, comps: int) -> np.ndarray:
        aa = accs[pr["attributes"][attr_name]]
        abv = bvs[aa["bufferView"]]
        stride = abv.get("byteStride", comps * 4)
        off = abv.get("byteOffset", 0) + aa.get("byteOffset", 0)
        if stride == comps * 4:
            return np.frombuffer(b, dtype="<f4", count=aa["count"] * comps, offset=off).reshape(-1, comps).copy()
        raw_s = np.frombuffer(b, dtype=np.uint8, count=aa["count"] * stride, offset=abv.get("byteOffset", 0)).reshape(-1, stride)
        aoff = aa.get("byteOffset", 0)
        return np.frombuffer(raw_s[:, aoff : aoff + comps * 4].tobytes(), dtype="<f4").reshape(-1, comps).copy()

    pos = read_vec("POSITION", 3)
    norm = read_vec("NORMAL", 3) if "NORMAL" in pr["attributes"] else np.tile([0.0, 1.0, 0.0], (len(pos), 1)).astype(np.float32)
    uv = read_vec("TEXCOORD_0", 2) if "TEXCOORD_0" in pr["attributes"] else None
    if "indices" in pr:
        ia = accs[pr["indices"]]
        ibv = bvs[ia["bufferView"]]
        dt = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32}[ia["componentType"]]
        idx = np.frombuffer(b, dtype=dt, count=ia["count"], offset=ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)).copy()
    else:
        idx = np.arange(len(pos), dtype=np.uint32)
    return pos, norm, uv, idx


def min_area_obb_xz(pts_xz: np.ndarray) -> tuple[float, float, float, float, float]:
    """Tính Hộp bao định hướng (OBB) diện tích nhỏ nhất trên XZ: (cx, cz, W, D, theta)."""
    uniq = np.unique(np.round(pts_xz, 2), axis=0)
    if len(uniq) < 3:
        mn, mx = pts_xz.min(axis=0), pts_xz.max(axis=0)
        return float(0.5 * (mn[0] + mx[0])), float(0.5 * (mn[1] + mx[1])), float(max(3.6, mx[0] - mn[0])), float(max(3.6, mx[1] - mn[1])), 0.0

    try:
        hull = ConvexHull(uniq)
        hv = uniq[hull.vertices]
    except Exception:
        mn, mx = pts_xz.min(axis=0), pts_xz.max(axis=0)
        return float(0.5 * (mn[0] + mx[0])), float(0.5 * (mn[1] + mx[1])), float(max(3.6, mx[0] - mn[0])), float(max(3.6, mx[1] - mn[1])), 0.0

    best_area = 1e18
    best_res = (0.0, 0.0, 6.0, 6.0, 0.0)
    nh = len(hv)
    for i in range(nh):
        p0, p1 = hv[i], hv[(i + 1) % nh]
        edge = p1 - p0
        el = float(np.hypot(edge[0], edge[1]))
        if el < 1e-4:
            continue
        ang = math.atan2(edge[1], edge[0])
        ca, sa = math.cos(ang), math.sin(ang)
        # Xoay vào hệ (eU=(ca,sa), eV=(-sa,ca))
        u = uniq[:, 0] * ca + uniq[:, 1] * sa
        v = -uniq[:, 0] * sa + uniq[:, 1] * ca
        u0, u1 = float(u.min()), float(u.max())
        v0, v1 = float(v.min()), float(v.max())
        du, dv = u1 - u0, v1 - v0
        area = du * dv
        if area < best_area:
            best_area = area
            uc = 0.5 * (u0 + u1)
            vc = 0.5 * (v0 + v1)
            cx = uc * ca - vc * sa
            cz = uc * sa + vc * ca
            best_res = (cx, cz, du, dv, ang)
    return best_res


def extract_houses_and_greenhouses_from_quad(glb_path: pathlib.Path) -> tuple[list[dict[str, Any]], list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]]:
    """Tách danh sách ngôi nhà OBB & lưới nhà kính từ 1 tệp osm_buildings_T_*_Q*.glb."""
    if not glb_path.exists():
        return [], []
    g, b = glb_toolkit.read_glb_raw(glb_path)
    mats = [m.get("name", "") for m in g.get("materials", [])]

    wall_tris_list = []
    roof_tris_list = []
    greenhouses = []

    for mesh in g.get("meshes", []):
        for pr in mesh.get("primitives", []):
            if "POSITION" not in pr.get("attributes", {}):
                continue
            mname = mats[pr["material"]] if "material" in pr else ""
            pos, norm, uv, idx = extract_prim_arrays(g, b, pr)
            if len(pos) == 0 or len(idx) == 0:
                continue
            if "greenhouse" in mname.lower():
                if uv is None:
                    uv = np.zeros((len(pos), 2), dtype=np.float32)
                greenhouses.append((pos, norm, uv, idx))
            elif "foundation" in mname.lower():
                continue
            elif any(k in mname for k in ("Wall", "Trim", "Window", "Balcony")):
                wall_tris_list.append(pos[idx.reshape(-1, 3)])
            elif "Roof" in mname:
                roof_tris_list.append(pos[idx.reshape(-1, 3)])

    houses: list[dict[str, Any]] = []
    if not wall_tris_list:
        return houses, greenhouses

    tw = np.concatenate(wall_tris_list, axis=0)  # (T, 3, 3)
    # Gom thành phần liên thông tường ở mức 0.25m
    verts_q = np.round(tw.reshape(-1, 3) * 4.0).astype(np.int64)
    _, inv = np.unique(verts_q, axis=0, return_inverse=True)
    f = inv.reshape(-1, 3)
    rows = np.concatenate([f[:, 0], f[:, 1], f[:, 2]])
    cols = np.concatenate([f[:, 1], f[:, 2], f[:, 0]])
    n_v = int(inv.max()) + 1
    adj = sp.coo_matrix((np.ones(len(rows), dtype=np.uint8), (rows, cols)), shape=(n_v, n_v))
    nc, vlabels = csg.connected_components(adj, directed=False)
    tlabels = vlabels[f[:, 0]]

    for cid in range(nc):
        sub = tw[tlabels == cid].reshape(-1, 3)
        if len(sub) < 6:
            continue
        raw_h = float(sub[:, 1].max() - sub[:, 1].min())
        if raw_h < 2.2:
            continue
        cx, cz, w_u, d_v, ang = min_area_obb_xz(sub[:, [0, 2]])
        if w_u < 2.3 or d_v < 2.3:
            continue
        houses.append({
            "cx": cx,
            "cz": cz,
            "w": w_u,
            "d": d_v,
            "angle": ang,
            "h_wall": raw_h,
            "source": "osm",
        })

    return houses, greenhouses


def subdivide_rowhouses(houses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Chỉ chia lô các dãy nhà ống OSM quá dài thuôn (L >= 19.0m và tỷ lệ L/S >= 1.95) tại lõi đô thị
    thành các căn shophouse nhịp 6.0m–7.5m; bảo toàn các biệt thự đồi vuông vắn (14m x 13m).
    """
    out: list[dict[str, Any]] = []
    for h in houses:
        w, d, ang = h["w"], h["d"], h["angle"]
        long_is_u = w >= d
        L = w if long_is_u else d
        S = d if long_is_u else w
        if L >= 19.0 and (L / max(1.0, S) >= 1.95) and S <= 19.5:
            lot_w = 6.5 if L < 28.0 else 7.2
            n_lots = max(2, min(12, int(round(L / lot_w))))
            step = L / n_lots
            lot_ang = ang if long_is_u else (ang + math.pi * 0.5)
            eu_x, eu_z = math.cos(lot_ang), math.sin(lot_ang)

            for li in range(n_lots):
                offset_u = (-0.5 * L + (li + 0.5) * step)
                lcx = h["cx"] + offset_u * eu_x
                lcz = h["cz"] + offset_u * eu_z
                seed_l = abs(int(round(lcx * 13.0 + lcz * 29.0)))
                dh_var = ((seed_l % 5) - 2) * 0.65 if h["h_wall"] >= 5.5 else 0.0
                d_depth = S * (0.90 + 0.10 * ((seed_l % 3) / 2.0))
                out.append({
                    "cx": lcx,
                    "cz": lcz,
                    "w": max(4.0, step - 0.14),
                    "d": max(4.5, min(16.0, d_depth)),
                    "angle": lot_ang,
                    "h_wall": max(3.3, h["h_wall"] + dh_var),
                    "source": "osm_subdiv",
                    "rowhouse_partywall": True,
                })
        else:
            out.append(h)
    return out


# ============================================================================
# BỘ DỰNG HÌNH HỌC KIẾN TRÚC CHI TIẾT ĐÀ LẠT (6 MẪU HÌNH + CHI TIẾT MÁI)
# ============================================================================

STYLE_FACADES = [
    ("Dalat_Arch_Facade_Cream", "Dalat_Arch_Wall_Solid_Cream"),
    ("Dalat_Arch_Facade_Ochre", "Dalat_Arch_Wall_Solid_Ochre"),
    ("Dalat_Arch_Facade_Modern", "Dalat_Arch_Wall_Solid_Modern"),
]
ROOF_MATS = [
    "Dalat_Roof_ClayTerracotta",
    "Dalat_Roof_PineGreen",
    "Dalat_Roof_FrenchSlate",
    "Dalat_Roof_HighlandBlue",
    "Dalat_Roof_ZincSilver",
]


def add_pitched_roof_with_eaves(
    acc: MeshAccumulator,
    roof_mat: str,
    gable_wall_mat: str,
    to_world,
    hw: float,
    hd: float,
    y_eave: float,
    ridge_h: float,
    overhang: float,
    roof_kind: str,
    ridge_along_u: bool = True,
) -> None:
    """
    Dựng mái dốc (gable / hip / mansard) có vươn mái overhang + diềm fascia dày 0.16m + mặt dưới soffit,
    tuyệt đối 0 mặt hở và đầu hồi tam giác đặc (không cửa sổ).
    """
    oh_u = hw + overhang
    oh_v = hd + overhang
    fascia = 0.16
    y_bot_oh = y_eave - 0.08
    y_top_oh = y_bot_oh + fascia
    y_peak = y_top_oh + ridge_h

    if roof_kind == "gable":
        if ridge_along_u:
            # 2 mái dốc theo trục V (+V và -V), đầu hồi ở +-hw
            slope_len = math.hypot(oh_v, ridge_h)
            u_span = (2.0 * oh_u) / 1.75
            s_span = slope_len / 1.75
            # Mái phía +V (người nhìn từ +V): BL=(-oh_u, oh_v), BR=(oh_u, oh_v), TR=(oh_u, 0, peak), TL=(-oh_u, 0, peak)
            acc.add_quad(roof_mat, to_world(-oh_u, y_top_oh, oh_v), to_world(oh_u, y_top_oh, oh_v), to_world(oh_u, y_peak, 0.0), to_world(-oh_u, y_peak, 0.0), 0.0, 0.0, u_span, s_span)
            # Mái phía -V
            acc.add_quad(roof_mat, to_world(oh_u, y_top_oh, -oh_v), to_world(-oh_u, y_top_oh, -oh_v), to_world(-oh_u, y_peak, 0.0), to_world(oh_u, y_peak, 0.0), 0.0, 0.0, u_span, s_span)
            # 2 đầu hồi tam giác khép kín khối mái (tại +-hw)
            p_p0, p_p1, p_pk = to_world(hw, y_eave, -hd), to_world(hw, y_eave, hd), to_world(hw, y_peak, 0.0)
            acc.add_tri(gable_wall_mat, p_p1, p_p0, p_pk, (0.0, 0.0), (1.0, 0.0), (0.5, 0.5))
            q_p0, q_p1, q_pk = to_world(-hw, y_eave, -hd), to_world(-hw, y_eave, hd), to_world(-hw, y_peak, 0.0)
            acc.add_tri(gable_wall_mat, q_p0, q_p1, q_pk, (0.0, 0.0), (1.0, 0.0), (0.5, 0.5))
            # Diềm bọc mép mái (fascia + soffit) ở +V, -V và tam giác mép +-oh_u
            acc.add_quad(roof_mat, to_world(-oh_u, y_bot_oh, oh_v), to_world(oh_u, y_bot_oh, oh_v), to_world(oh_u, y_top_oh, oh_v), to_world(-oh_u, y_top_oh, oh_v), 0, 0, u_span, 0.15)
            acc.add_quad(roof_mat, to_world(oh_u, y_bot_oh, -oh_v), to_world(-oh_u, y_bot_oh, -oh_v), to_world(-oh_u, y_top_oh, -oh_v), to_world(oh_u, y_top_oh, -oh_v), 0, 0, u_span, 0.15)
            acc.add_tri(roof_mat, to_world(oh_u, y_bot_oh, oh_v), to_world(oh_u, y_bot_oh, -oh_v), to_world(oh_u, y_peak, 0.0), (0, 0), (1, 0), (0.5, 0.5))
            acc.add_tri(roof_mat, to_world(-oh_u, y_bot_oh, -oh_v), to_world(-oh_u, y_bot_oh, oh_v), to_world(-oh_u, y_peak, 0.0), (0, 0), (1, 0), (0.5, 0.5))
        else:
            # 2 mái dốc theo trục U (+U và -U), đầu hồi ở +-hd
            slope_len = math.hypot(oh_u, ridge_h)
            v_span = (2.0 * oh_v) / 1.75
            s_span = slope_len / 1.75
            acc.add_quad(roof_mat, to_world(oh_u, y_top_oh, oh_v), to_world(oh_u, y_top_oh, -oh_v), to_world(0.0, y_peak, -oh_v), to_world(0.0, y_peak, oh_v), 0, 0, v_span, s_span)
            acc.add_quad(roof_mat, to_world(-oh_u, y_top_oh, -oh_v), to_world(-oh_u, y_top_oh, oh_v), to_world(0.0, y_peak, oh_v), to_world(0.0, y_peak, -oh_v), 0, 0, v_span, s_span)
            acc.add_tri(gable_wall_mat, to_world(-hw, y_eave, hd), to_world(hw, y_eave, hd), to_world(0.0, y_peak, hd), (0, 0), (1, 0), (0.5, 0.5))
            acc.add_tri(gable_wall_mat, to_world(hw, y_eave, -hd), to_world(-hw, y_eave, -hd), to_world(0.0, y_peak, -hd), (0, 0), (1, 0), (0.5, 0.5))
            acc.add_quad(roof_mat, to_world(oh_u, y_bot_oh, oh_v), to_world(oh_u, y_bot_oh, -oh_v), to_world(oh_u, y_top_oh, -oh_v), to_world(oh_u, y_top_oh, oh_v), 0, 0, v_span, 0.15)
            acc.add_quad(roof_mat, to_world(-oh_u, y_bot_oh, -oh_v), to_world(-oh_u, y_bot_oh, oh_v), to_world(-oh_u, y_top_oh, oh_v), to_world(-oh_u, y_top_oh, -oh_v), 0, 0, v_span, 0.15)
            acc.add_tri(roof_mat, to_world(-oh_u, y_bot_oh, oh_v), to_world(oh_u, y_bot_oh, oh_v), to_world(0.0, y_peak, oh_v), (0, 0), (1, 0), (0.5, 0.5))
            acc.add_tri(roof_mat, to_world(oh_u, y_bot_oh, -oh_v), to_world(-oh_u, y_bot_oh, -oh_v), to_world(0.0, y_peak, -oh_v), (0, 0), (1, 0), (0.5, 0.5))
        # Mặt gầm diềm mái (soffit) tránh nhìn từ dưới lên bị rỗng
        acc.add_quad("Dalat_Arch_Trim_Cornice", to_world(-oh_u, y_bot_oh, -oh_v), to_world(oh_u, y_bot_oh, -oh_v), to_world(oh_u, y_bot_oh, oh_v), to_world(-oh_u, y_bot_oh, oh_v), 0, 0, 1, 1)

    elif roof_kind == "mansard":
        # Mái Mansard Pháp 2 tầng dốc: Váy slate dốc đứng cao 1.75m + Đỉnh kẽm thoải
        skirt_h = min(1.85, max(1.25, ridge_h * 0.72))
        cap_h = max(0.45, ridge_h * 0.28)
        y_mid = y_top_oh + skirt_h
        y_apex = y_mid + cap_h
        in_u = max(0.8, hw - 0.65)
        in_v = max(0.8, hd - 0.65)
        # Bệ diềm quanh chân mái
        acc.add_box(roof_mat, to_world, -oh_u, oh_u, y_bot_oh, y_top_oh, -oh_v, oh_v, uv_scale_m=1.8, skip_top=True)
        # 4 mặt váy đá đen Mansard
        acc.add_quad(roof_mat, to_world(-oh_u, y_top_oh, oh_v), to_world(oh_u, y_top_oh, oh_v), to_world(in_u, y_mid, in_v), to_world(-in_u, y_mid, in_v), 0, 0, hw / 1.2, skirt_h / 1.8)
        acc.add_quad(roof_mat, to_world(oh_u, y_top_oh, -oh_v), to_world(-oh_u, y_top_oh, -oh_v), to_world(-in_u, y_mid, -in_v), to_world(in_u, y_mid, -in_v), 0, 0, hw / 1.2, skirt_h / 1.8)
        acc.add_quad(roof_mat, to_world(oh_u, y_top_oh, oh_v), to_world(oh_u, y_top_oh, -oh_v), to_world(in_u, y_mid, -in_v), to_world(in_u, y_mid, in_v), 0, 0, hd / 1.2, skirt_h / 1.8)
        acc.add_quad(roof_mat, to_world(-oh_u, y_top_oh, -oh_v), to_world(-oh_u, y_top_oh, oh_v), to_world(-in_u, y_mid, in_v), to_world(-in_u, y_mid, -in_v), 0, 0, hd / 1.2, skirt_h / 1.8)
        # Chóp tôn kẽm/xám thoai thoải trên đỉnh Mansard
        deck_mat = "Dalat_Roof_ZincSilver"
        ru = max(0.0, in_u - in_v * 0.55)
        acc.add_quad(deck_mat, to_world(-in_u, y_mid, in_v), to_world(in_u, y_mid, in_v), to_world(ru, y_apex, 0.0), to_world(-ru, y_apex, 0.0), 0, 0, 1, 1)
        acc.add_quad(deck_mat, to_world(in_u, y_mid, -in_v), to_world(-in_u, y_mid, -in_v), to_world(-ru, y_apex, 0.0), to_world(ru, y_apex, 0.0), 0, 0, 1, 1)
        acc.add_tri(deck_mat, to_world(in_u, y_mid, in_v), to_world(in_u, y_mid, -in_v), to_world(ru, y_apex, 0.0), (0, 0), (1, 0), (0.5, 0.5))
        acc.add_tri(deck_mat, to_world(-in_u, y_mid, -in_v), to_world(-in_u, y_mid, in_v), to_world(-ru, y_apex, 0.0), (0, 0), (1, 0), (0.5, 0.5))

    else:  # hip (mái 4 dốc)
        acc.add_box(roof_mat, to_world, -oh_u, oh_u, y_bot_oh, y_top_oh, -oh_v, oh_v, uv_scale_m=1.8, skip_top=True)
        if oh_u >= oh_v:
            ru = max(0.0, oh_u - oh_v * 0.88)
            acc.add_quad(roof_mat, to_world(-oh_u, y_top_oh, oh_v), to_world(oh_u, y_top_oh, oh_v), to_world(ru, y_peak, 0.0), to_world(-ru, y_peak, 0.0), 0, 0, oh_u / 1.5, oh_v / 1.5)
            acc.add_quad(roof_mat, to_world(oh_u, y_top_oh, -oh_v), to_world(-oh_u, y_top_oh, -oh_v), to_world(-ru, y_peak, 0.0), to_world(ru, y_peak, 0.0), 0, 0, oh_u / 1.5, oh_v / 1.5)
            acc.add_tri(roof_mat, to_world(oh_u, y_top_oh, oh_v), to_world(oh_u, y_top_oh, -oh_v), to_world(ru, y_peak, 0.0), (0, 0), (1, 0), (0.5, 0.5))
            acc.add_tri(roof_mat, to_world(-oh_u, y_top_oh, -oh_v), to_world(-oh_u, y_top_oh, oh_v), to_world(-ru, y_peak, 0.0), (0, 0), (1, 0), (0.5, 0.5))
        else:
            rv = max(0.0, oh_v - oh_u * 0.88)
            acc.add_quad(roof_mat, to_world(oh_u, y_top_oh, oh_v), to_world(oh_u, y_top_oh, -oh_v), to_world(0.0, y_peak, -rv), to_world(0.0, y_peak, rv), 0, 0, oh_v / 1.5, oh_u / 1.5)
            acc.add_quad(roof_mat, to_world(-oh_u, y_top_oh, -oh_v), to_world(-oh_u, y_top_oh, oh_v), to_world(0.0, y_peak, rv), to_world(0.0, y_peak, -rv), 0, 0, oh_v / 1.5, oh_u / 1.5)
            acc.add_tri(roof_mat, to_world(-oh_u, y_top_oh, oh_v), to_world(oh_u, y_top_oh, oh_v), to_world(0.0, y_peak, rv), (0, 0), (1, 0), (0.5, 0.5))
            acc.add_tri(roof_mat, to_world(oh_u, y_top_oh, -oh_v), to_world(-oh_u, y_top_oh, -oh_v), to_world(0.0, y_peak, -rv), (0, 0), (1, 0), (0.5, 0.5))


def add_dormer_and_chimney(
    acc: MeshAccumulator,
    roof_mat: str,
    facade_mat: str,
    solid_wall_mat: str,
    to_world,
    hw: float,
    hd: float,
    y_eave: float,
    ridge_h: float,
    roof_kind: str,
    seed: int,
) -> None:
    """Thêm cửa sổ áp mái (Dormer) & ống khói đá/gạch trên các mái dốc/Mansard đủ lớn."""
    if hw < 2.8 or hd < 2.8:
        return
    # Ống khói nhỏ sát đỉnh dốc mái sau
    ch_u = (0.35 if (seed % 2 == 0) else -0.35) * hw
    ch_v = -0.25 * hd
    ch_y0 = y_eave + ridge_h * 0.45
    ch_y1 = y_eave + ridge_h + 0.65
    acc.add_box(solid_wall_mat, to_world, ch_u - 0.30, ch_u + 0.30, ch_y0, ch_y1, ch_v - 0.30, ch_v + 0.30)
    acc.add_box("Dalat_Arch_Trim_Cornice", to_world, ch_u - 0.38, ch_u + 0.38, ch_y1, ch_y1 + 0.14, ch_v - 0.38, ch_v + 0.38)

    # 1 hoặc 2 Cửa sổ áp mái mặt trước (+V)
    if roof_kind in ("mansard", "gable", "hip") and hw >= 3.0 and ridge_h >= 1.5:
        n_d = 2 if hw >= 5.2 else 1
        d_us = [-hw * 0.42, hw * 0.42] if n_d == 2 else [0.0]
        d_y0 = y_eave + 0.15
        d_y1 = d_y0 + min(1.15, ridge_h * 0.62)
        d_v_front = hd * (0.72 if roof_kind == "mansard" else 0.52)
        d_v_back = hd * 0.15
        if d_v_front > d_v_back + 0.45:
            for du in d_us:
                acc.add_quad(facade_mat, to_world(du - 0.55, d_y0, d_v_front), to_world(du + 0.55, d_y0, d_v_front), to_world(du + 0.55, d_y1, d_v_front), to_world(du - 0.55, d_y1, d_v_front), 0.05, 0.05, 0.28, 0.28)
                acc.add_quad(solid_wall_mat, to_world(du + 0.55, d_y0, d_v_front), to_world(du + 0.55, d_y0, d_v_back), to_world(du + 0.55, d_y1, d_v_back), to_world(du + 0.55, d_y1, d_v_front), 0, 0, 1, 1)
                acc.add_quad(solid_wall_mat, to_world(du - 0.55, d_y0, d_v_back), to_world(du - 0.55, d_y0, d_v_front), to_world(du - 0.55, d_y1, d_v_front), to_world(du - 0.55, d_y1, d_v_back), 0, 0, 1, 1)
                # Mái chóp nhọn nhỏ trên dormer
                pk_y = d_y1 + 0.42
                dvf_oh = d_v_front + 0.22
                acc.add_quad(roof_mat, to_world(du + 0.68, d_y1, dvf_oh), to_world(du + 0.68, d_y1, d_v_back), to_world(du, pk_y, d_v_back), to_world(du, pk_y, dvf_oh), 0, 0, 1, 1)
                acc.add_quad(roof_mat, to_world(du - 0.68, d_y1, d_v_back), to_world(du - 0.68, d_y1, dvf_oh), to_world(du, pk_y, dvf_oh), to_world(du, pk_y, d_v_back), 0, 0, 1, 1)
                acc.add_tri(solid_wall_mat, to_world(du - 0.55, d_y1, d_v_front), to_world(du + 0.55, d_y1, d_v_front), to_world(du, pk_y, d_v_front), (0, 0), (1, 0), (0.5, 0.5))


def build_detailed_house(
    acc: MeshAccumulator,
    house: dict[str, Any],
    sampler: TerrainSurfaceSampler,
    detail_tier: int,
) -> None:
    """detail_tier: 2 = Ultra chi tiết (RING_0 9 ô + điểm nhấn du lịch), 1 = Standard chi tiết (RING_1), 0 = Outer (RING_2/3)."""
    is_hero_tier = detail_tier >= 2
    is_mid_tier = detail_tier >= 1
    cx = float(house["cx"])
    cz = float(house["cz"])
    W = float(house["w"])
    D = float(house["d"])
    ang = float(house["angle"])
    h_wall_raw = float(house["h_wall"])
    is_partywall = bool(house.get("rowhouse_partywall", False))

    ca, sa = math.cos(ang), math.sin(ang)
    eu_x, eu_z = ca, sa
    ev_x, ev_z = -sa, ca

    def to_world(u: float, y: float, v: float) -> np.ndarray:
        return np.array([cx + u * eu_x + v * ev_x, y, cz + u * eu_z + v * ev_z], dtype=np.float32)

    hw = 0.5 * W
    hd = 0.5 * D
    # Lấy mẫu 5 điểm chân công trình trên bề mặt Copernicus/TerrainSurfaceSampler
    sample_pts = [
        (cx, cz),
        (cx - hw * eu_x - hd * ev_x, cz - hw * eu_z - hd * ev_z),
        (cx + hw * eu_x - hd * ev_x, cz + hw * eu_z - hd * ev_z),
        (cx - hw * eu_x + hd * ev_x, cz - hw * eu_z + hd * ev_z),
        (cx + hw * eu_x + hd * ev_x, cz + hw * eu_z + hd * ev_z),
    ]
    ys = [sampler.sample(px, pz) for px, pz in sample_pts]
    y_min = min(ys)
    y_max = max(ys)

    # Ngăn chặn móng nhô quá dị thường ở sườn dốc quá cao (>9m chênh lệch góc)
    y_base = min(y_max, y_min + 7.5) + 0.18
    y_foot_bot = y_min - 2.0

    seed = abs(int(round(cx * 37.0 + cz * 73.0)))

    # Phân loại 1 trong 6 mẫu hình Đà Lạt
    aspect = max(W, D) / max(1.0, min(W, D))
    n_floors = int(max(1, min(5, round(h_wall_raw / 3.3))))

    if W >= 9.6 and D >= 9.6 and n_floors in (2, 3) and not is_partywall:
        arch_type = "villa_mansard" if (seed % 5 in (0, 1)) else "villa_l_wing"
    elif n_floors >= 3 and W <= 11.5 and (seed % 4 == 0):
        arch_type = "hotel_parapet"
    elif n_floors >= 2 and (is_partywall or (W <= 11.0 and aspect >= 1.2) or house.get("source") == "infill"):
        arch_type = "shophouse"
    elif n_floors == 1 and seed % 3 == 0:
        arch_type = "hillside_bungalow"
    else:
        arch_type = "townhouse_gable"

    # Chọn phong cách tường & màu mái hài hòa
    style_idx = (seed // 3) % len(STYLE_FACADES)
    facade_mat, solid_mat = STYLE_FACADES[style_idx]
    if arch_type == "villa_mansard":
        facade_mat, solid_mat = STYLE_FACADES[1] if (seed % 2 == 0) else STYLE_FACADES[0]
        roof_mat = "Dalat_Roof_FrenchSlate"
    elif arch_type == "hotel_parapet":
        roof_mat = "Dalat_Arch_ConcreteSlab"
    else:
        roof_mat = ROOF_MATS[(seed // 7) % len(ROOF_MATS)]

    # 1. Móng đá chẻ taluy vát loe nhẹ + Bậc tam cấp trước mặt tiền (+V)
    foot_flare = 0.14
    f_b00 = to_world(-hw - foot_flare, y_foot_bot, -hd - foot_flare)
    f_b10 = to_world(hw + foot_flare, y_foot_bot, -hd - foot_flare)
    f_b11 = to_world(hw + foot_flare, y_foot_bot, hd + foot_flare)
    f_b01 = to_world(-hw - foot_flare, y_foot_bot, hd + foot_flare)
    f_t00 = to_world(-hw - 0.04, y_base, -hd - 0.04)
    f_t10 = to_world(hw + 0.04, y_base, -hd - 0.04)
    f_t11 = to_world(hw + 0.04, y_base, hd + 0.04)
    f_t01 = to_world(-hw - 0.04, y_base, hd + 0.04)
    acc.add_quad("Dalat_Arch_Foundation_SplitStone", f_b01, f_b11, f_t11, f_t01, 0, 0, W / 2.5, (y_base - y_foot_bot) / 2.5)
    acc.add_quad("Dalat_Arch_Foundation_SplitStone", f_b10, f_b00, f_t00, f_t10, 0, 0, W / 2.5, (y_base - y_foot_bot) / 2.5)
    acc.add_quad("Dalat_Arch_Foundation_SplitStone", f_b11, f_b10, f_t10, f_t11, 0, 0, D / 2.5, (y_base - y_foot_bot) / 2.5)
    acc.add_quad("Dalat_Arch_Foundation_SplitStone", f_b00, f_b01, f_t01, f_t00, 0, 0, D / 2.5, (y_base - y_foot_bot) / 2.5)

    # Bậc tam cấp đá ở +V cho nhà ở lõi (detail_tier == 2)
    if is_hero_tier and W >= 4.2:
        st_hw = min(hw * 0.42, 1.8)
        acc.add_box("Dalat_Arch_Foundation_SplitStone", to_world, -st_hw, st_hw, y_foot_bot, y_base + 0.04, hd, hd + 0.65, skip_bottom=True)

    # 2. Thân công trình: Tầng trệt + Các tầng lầu
    ground_h = 3.65 if arch_type == "shophouse" else 3.35
    upper_floors = max(0, n_floors - 1)
    y_top = y_base + ground_h + upper_floors * 3.3

    bays_u = max(1, min(6, int(round(W / 3.2))))
    bays_v = max(1, min(6, int(round(D / 3.2))))
    uv_u = bays_u / 3.0
    uv_v = bays_v / 3.0

    # Hông trái/phải của nhà ống sát vách (< 6m rộng và là partywall hoặc shophouse hẹp) dùng tường đặc không cửa sổ
    side_is_solid = is_partywall or (arch_type == "shophouse" and bays_u == 1 and D > W * 1.45)

    if arch_type in ("shophouse", "hotel_parapet") and n_floors >= 2:
        y_f1 = y_base + ground_h
        # Tầng trệt: Mặt tiền (+V) dùng Shopfront (uv_y 0..1), 3 mặt còn lại dùng solid/facade
        acc.add_quad("Dalat_Arch_Shopfront", to_world(-hw, y_base, hd), to_world(hw, y_base, hd), to_world(hw, y_f1, hd), to_world(-hw, y_f1, hd), 0.0, 0.0, uv_u, 1.0)
        back_m = solid_mat if side_is_solid else facade_mat
        side_m = solid_mat if side_is_solid else facade_mat
        acc.add_quad(back_m, to_world(hw, y_base, -hd), to_world(-hw, y_base, -hd), to_world(-hw, y_f1, -hd), to_world(hw, y_f1, -hd), 0.0, 0.0, uv_u, 1.0 / 3.0)
        acc.add_quad(side_m, to_world(hw, y_base, hd), to_world(hw, y_base, -hd), to_world(hw, y_f1, -hd), to_world(hw, y_f1, hd), 0.0, 0.0, uv_v, 1.0 / 3.0)
        acc.add_quad(side_m, to_world(-hw, y_base, -hd), to_world(-hw, y_base, hd), to_world(-hw, y_f1, hd), to_world(-hw, y_f1, -hd), 0.0, 0.0, uv_v, 1.0 / 3.0)

        # Mái đón tầng trệt 3D nhô ra +0.92m phía trước (+V) ở vùng trung tâm
        if is_hero_tier:
            awn_mat = "Dalat_Roof_PineGreen" if (seed % 2 == 0) else "Dalat_Roof_ClayTerracotta"
            aw_hw = max(1.6, hw - 0.15)
            acc.add_quad(awn_mat, to_world(-aw_hw, y_f1 - 0.34, hd + 0.92), to_world(aw_hw, y_f1 - 0.34, hd + 0.92), to_world(aw_hw, y_f1 - 0.06, hd), to_world(-aw_hw, y_f1 - 0.06, hd), 0, 0, W / 1.8, 0.8)
            acc.add_quad(awn_mat, to_world(-aw_hw, y_f1 - 0.48, hd + 0.92), to_world(aw_hw, y_f1 - 0.48, hd + 0.92), to_world(aw_hw, y_f1 - 0.34, hd + 0.92), to_world(-aw_hw, y_f1 - 0.34, hd + 0.92), 0, 0, W / 1.8, 0.15)
            acc.add_quad("Dalat_Arch_Trim_Cornice", to_world(-aw_hw, y_f1 - 0.48, hd), to_world(aw_hw, y_f1 - 0.48, hd), to_world(aw_hw, y_f1 - 0.48, hd + 0.92), to_world(-aw_hw, y_f1 - 0.48, hd + 0.92), 0, 0, 1, 1)

        # Các tầng lầu trên (nếu có)
        uv_vy = upper_floors / 3.0
        acc.add_quad(facade_mat, to_world(-hw, y_f1, hd), to_world(hw, y_f1, hd), to_world(hw, y_top, hd), to_world(-hw, y_top, hd), 0.0, 0.0, uv_u, uv_vy)
        acc.add_quad(facade_mat, to_world(hw, y_f1, -hd), to_world(-hw, y_f1, -hd), to_world(-hw, y_top, -hd), to_world(hw, y_top, -hd), 0.0, 0.0, uv_u, uv_vy)
        acc.add_quad(side_m, to_world(hw, y_f1, hd), to_world(hw, y_f1, -hd), to_world(hw, y_top, -hd), to_world(hw, y_top, hd), 0.0, 0.0, uv_v, uv_vy)
        acc.add_quad(side_m, to_world(-hw, y_f1, -hd), to_world(-hw, y_f1, hd), to_world(-hw, y_top, hd), to_world(-hw, y_top, -hd), 0.0, 0.0, uv_v, uv_vy)
    else:
        # Toàn bộ thân nhà dùng mặt đứng kiến trúc chuẩn khớp đúng số tầng
        uv_vy = n_floors / 3.0
        side_m = solid_mat if (W < 3.8 or D < 3.8) else facade_mat
        acc.add_quad(facade_mat, to_world(-hw, y_base, hd), to_world(hw, y_base, hd), to_world(hw, y_top, hd), to_world(-hw, y_top, hd), 0.0, 0.0, uv_u, uv_vy)
        acc.add_quad(facade_mat, to_world(hw, y_base, -hd), to_world(-hw, y_base, -hd), to_world(-hw, y_top, -hd), to_world(hw, y_top, -hd), 0.0, 0.0, uv_u, uv_vy)
        acc.add_quad(side_m, to_world(hw, y_base, hd), to_world(hw, y_base, -hd), to_world(hw, y_top, -hd), to_world(hw, y_top, hd), 0.0, 0.0, uv_v, uv_vy)
        acc.add_quad(side_m, to_world(-hw, y_base, -hd), to_world(-hw, y_base, hd), to_world(-hw, y_top, hd), to_world(-hw, y_top, -hd), 0.0, 0.0, uv_v, uv_vy)

    # 3. Nếu là biệt thự cánh L (`villa_l_wing`): thêm sảnh hiên / khối cánh phụ nhô mặt tiền +V
    if arch_type == "villa_l_wing" and is_hero_tier:
        w_wing = min(hw * 0.56, 3.6)
        u_off = (0.32 if (seed % 2 == 0) else -0.32) * hw
        w_y_top = y_base + max(1, n_floors - 1) * 3.3
        w_v1 = hd + 2.35
        acc.add_box("Dalat_Arch_Foundation_SplitStone", to_world, u_off - w_wing, u_off + w_wing, y_foot_bot, y_base, hd, w_v1 + 0.08, skip_top=True, skip_bottom=True)
        acc.add_quad(facade_mat, to_world(u_off - w_wing, y_base, w_v1), to_world(u_off + w_wing, y_base, w_v1), to_world(u_off + w_wing, w_y_top, w_v1), to_world(u_off - w_wing, w_y_top, w_v1), 0, 0, max(1, round((2 * w_wing) / 3.2)) / 3.0, max(1, n_floors - 1) / 3.0)
        acc.add_quad(solid_mat, to_world(u_off + w_wing, y_base, w_v1), to_world(u_off + w_wing, y_base, hd), to_world(u_off + w_wing, w_y_top, hd), to_world(u_off + w_wing, w_y_top, w_v1), 0, 0, 1, 1)
        acc.add_quad(solid_mat, to_world(u_off - w_wing, y_base, hd), to_world(u_off - w_wing, y_base, w_v1), to_world(u_off - w_wing, w_y_top, w_v1), to_world(u_off - w_wing, w_y_top, hd), 0, 0, 1, 1)
        # Mái dốc riêng cho cánh phụ nhô ra mặt tiền
        w_pk = w_y_top + 1.55
        acc.add_quad(roof_mat, to_world(u_off + w_wing + 0.35, w_y_top - 0.05, w_v1 + 0.35), to_world(u_off + w_wing + 0.35, w_y_top - 0.05, hd), to_world(u_off, w_pk, hd), to_world(u_off, w_pk, w_v1 + 0.35), 0, 0, 1, 1)
        acc.add_quad(roof_mat, to_world(u_off - w_wing - 0.35, w_y_top - 0.05, hd), to_world(u_off - w_wing - 0.35, w_y_top - 0.05, w_v1 + 0.35), to_world(u_off, w_pk, w_v1 + 0.35), to_world(u_off, w_pk, hd), 0, 0, 1, 1)
        acc.add_tri(solid_mat, to_world(u_off - w_wing, w_y_top, w_v1), to_world(u_off + w_wing, w_y_top, w_v1), to_world(u_off, w_pk, w_v1), (0, 0), (1, 0), (0.5, 0.5))

    # 4. Gờ phào chỉ cổ mái & Ban công nhô 3D mặt tiền (dùng DoubleSide 3 quad siêu nhẹ!)
    if is_hero_tier:
        acc.add_box("Dalat_Arch_Trim_Cornice", to_world, -hw - 0.12, hw + 0.12, y_top - 0.16, y_top + 0.04, -hd - 0.12, hd + 0.12, skip_bottom=True, skip_top=True)

    if is_mid_tier and n_floors >= 2 and W >= 3.8:
        bal_hw = min(hw - 0.35, max(1.35, hw * 0.72 if arch_type in ("shophouse", "hotel_parapet", "townhouse_gable") else min(2.1, hw * 0.48)))
        bal_depth = 0.88
        rail_h = 0.90
        v_bal = hd + bal_depth
        u_rail_w = (2.0 * bal_hw) / 2.4
        u_rail_d = bal_depth / 2.4
        for fi in range(1, n_floors):
            if not is_hero_tier and fi > 1:
                continue
            if arch_type == "villa_l_wing" and fi > 1:
                continue
            yb = y_base + (ground_h if arch_type in ("shophouse", "hotel_parapet") else 3.35) + (fi - 1) * 3.3
            # Tấm sàn ban công nhô ra từ mặt tiền (+V) (chỉ cần trước + 2 bên + trên + dưới = 20 verts)
            acc.add_box("Dalat_Arch_Trim_Cornice", to_world, -bal_hw, bal_hw, yb - 0.16, yb, hd, v_bal)
            # 3 mặt lan can đứng dùng DoubleSide + alphaTest PNG (12 verts thay vì 72 verts!)
            acc.add_quad("Dalat_Arch_Balcony_Railing", to_world(-bal_hw, yb, v_bal), to_world(bal_hw, yb, v_bal), to_world(bal_hw, yb + rail_h, v_bal), to_world(-bal_hw, yb + rail_h, v_bal), 0.0, 0.0, u_rail_w, 1.0)
            acc.add_quad("Dalat_Arch_Balcony_Railing", to_world(bal_hw, yb, v_bal), to_world(bal_hw, yb, hd), to_world(bal_hw, yb + rail_h, hd), to_world(bal_hw, yb + rail_h, v_bal), 0.0, 0.0, u_rail_d, 1.0)
            acc.add_quad("Dalat_Arch_Balcony_Railing", to_world(-bal_hw, yb, hd), to_world(-bal_hw, yb, v_bal), to_world(-bal_hw, yb + rail_h, v_bal), to_world(-bal_hw, yb + rail_h, hd), 0.0, 0.0, u_rail_d, 1.0)

    # 5. Hệ mái & Chi tiết trên mái
    if arch_type == "hotel_parapet":
        # Sân thượng bê tông + tường lan can sê-nô 4 cạnh cao 0.68m
        acc.add_quad("Dalat_Arch_ConcreteSlab", to_world(-hw, y_top, hd), to_world(hw, y_top, hd), to_world(hw, y_top, -hd), to_world(-hw, y_top, -hd), 0, 0, W / 3.4, D / 3.4)
        ph, pt = 0.68, 0.24
        acc.add_box(solid_mat, to_world, -hw, hw, y_top, y_top + ph, hd - pt, hd, skip_bottom=True)
        acc.add_box(solid_mat, to_world, -hw, hw, y_top, y_top + ph, -hd, -hd + pt, skip_bottom=True)
        acc.add_box(solid_mat, to_world, hw - pt, hw, y_top, y_top + ph, -hd + pt, hd - pt, skip_bottom=True)
        acc.add_box(solid_mat, to_world, -hw, -hw + pt, y_top, y_top + ph, -hd + pt, hd - pt, skip_bottom=True)
        if is_hero_tier and W >= 4.2 and D >= 5.0:
            # Tum thang sân thượng + bồn nước Inox + tấm năng lượng mặt trời
            thw, thd = min(1.3, hw * 0.38), min(1.5, hd * 0.32)
            acc.add_box(solid_mat, to_world, -thw, thw, y_top, y_top + 2.25, -hd + 0.6, -hd + 0.6 + thd * 2.0, skip_bottom=True)
            acc.add_box("Dalat_Arch_ConcreteSlab", to_world, -thw - 0.18, thw + 0.18, y_top + 2.25, y_top + 2.40, -hd + 0.42, -hd + 0.78 + thd * 2.0)
            # Bồn nước Inox nằm ngang trên nắp tum
            acc.add_box("Dalat_Roof_ZincSilver", to_world, -0.55, 0.55, y_top + 2.48, y_top + 3.25, -hd + 0.8, -hd + 1.9, skip_bottom=True)
            # Tấm thu nhiệt mặt trời nghiêng xanh thẫm
            if hd >= 4.0:
                sp_w = min(1.4, hw * 0.45)
                acc.add_quad("Dalat_Roof_HighlandBlue", to_world(-sp_w, y_top + 0.18, 0.9), to_world(sp_w, y_top + 0.18, 0.9), to_world(sp_w, y_top + 0.78, 0.0), to_world(-sp_w, y_top + 0.78, 0.0), 0, 0, 1, 1)
    else:
        ridge_h = max(1.35, min(3.3, min(W, D) * (0.28 if arch_type != "villa_mansard" else 0.30)))
        overhang = 0.48 if arch_type in ("villa_mansard", "villa_l_wing") else 0.36
        if arch_type == "villa_mansard":
            rk = "mansard"
        elif arch_type in ("hillside_bungalow", "villa_l_wing"):
            rk = "hip"
        else:
            rk = "gable" if (seed % 3 != 0) else "hip"
        ridge_along_u = W >= D
        add_pitched_roof_with_eaves(acc, roof_mat, solid_mat, to_world, hw, hd, y_top, ridge_h, overhang, rk, ridge_along_u)
        if is_hero_tier:
            add_dormer_and_chimney(acc, roof_mat, facade_mat, solid_mat, to_world, hw, hd, y_top, ridge_h, rk, seed)


# ============================================================================
# TRÍCH XUẤT MẶT NẠ CẤM TOÀN CỤC & XỬ LÝ TỪNG Ô TILE
# ============================================================================

def collect_global_context_specs() -> tuple[list[tuple[float, float, float, float]], list[dict[str, Any]]]:
    """Thu thập hộp bao cấm của 193 landmarks/villas/tourism/agri/props & dữ liệu tam giác nước."""
    world_idx = json.loads((REPO_ROOT / "api" / "world-index.json").read_text(encoding="utf-8"))
    layers = world_idx.get("layers", {})

    forbidden_boxes: list[tuple[float, float, float, float]] = list(PROTECTED_GREEN_ZONES_XZ)

    def box_of_item(fp: pathlib.Path, gp: list[float], rot_y: float) -> tuple[float, float, float, float] | None:
        if not fp.exists() or fp.suffix.lower() != ".glb":
            return None
        g, _ = glb_toolkit.read_glb_raw(fp)
        accs = g.get("accessors", [])
        xs, zs = [], []
        for m in g.get("meshes", []):
            for pr in m.get("primitives", []):
                pi = pr.get("attributes", {}).get("POSITION")
                if pi is None:
                    continue
                pa = accs[pi]
                if "min" in pa and "max" in pa:
                    xs.extend([pa["min"][0], pa["max"][0]])
                    zs.extend([pa["min"][2], pa["max"][2]])
        if not xs:
            return None
        lx0, lx1 = min(xs), max(xs)
        lz0, lz1 = min(zs), max(zs)
        if abs(rot_y) > 1e-4:
            c, s = math.cos(rot_y), math.sin(rot_y)
            corners = [(lx0, lz0), (lx1, lz0), (lx1, lz1), (lx0, lz1)]
            wxs = [px * c + pz * s + gp[0] for px, pz in corners]
            wzs = [-px * s + pz * c + gp[2] for px, pz in corners]
            return (min(wxs), max(wxs), min(wzs), max(wzs))
        return (lx0 + gp[0], lx1 + gp[0], lz0 + gp[2], lz1 + gp[2])

    for lname in ("landmarks", "agri_landscapes"):
        for it in layers.get(lname, []):
            u = it.get("url", "").lstrip("./")
            if not u:
                continue
            gp = it.get("gltf_position") or [0.0, 0.0, 0.0]
            rot_y = float(it.get("rotation_y_rad") or 0.0)
            bx = box_of_item(REPO_ROOT / u, gp, rot_y)
            if bx is not None:
                # Bỏ qua các file tổng hợp quá rộng (> 180m) vì dễ ôm trọn cả khu dân cư xung quanh
                if (bx[1] - bx[0]) < 180.0 and (bx[3] - bx[2]) < 180.0:
                    forbidden_boxes.append((bx[0] - 5.0, bx[1] + 5.0, bx[2] - 5.0, bx[3] + 5.0))
                elif lname == "landmarks" and (bx[1] - bx[0]) < 320.0 and (bx[3] - bx[2]) < 320.0:
                    forbidden_boxes.append((bx[0] - 3.0, bx[1] + 3.0, bx[2] - 3.0, bx[3] + 3.0))

    # Các file nước (water_bodies/*.glb): chỉ lấy tam giác mặt nước cho mask tile
    water_records: list[dict[str, Any]] = []
    for wp in sorted(WATER_DIR.glob("*.glb")):
        st = glb_toolkit.validate_glb_file(wp)
        mn, mx = st["bbox_min_m"], st["bbox_max_m"]
        water_records.append({"path": str(wp), "bbox": (mn[0], mx[0], mn[2], mx[2])})

    return forbidden_boxes, water_records


def rasterize_water_and_roads_for_tile(
    tid: str,
    min_x: float,
    min_z: float,
    water_records: list[dict[str, Any]],
    forbidden_boxes: list[tuple[float, float, float, float]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """Tạo water_road_forbidden_mask (2000x2000), road_mask (2000x2000) và satellite RGB (2000x2000) của ô tid."""
    n_px = 2000
    max_x, max_z = min_x + n_px, min_z + n_px

    water_im = Image.new("L", (n_px, n_px), 0)
    w_draw = ImageDraw.Draw(water_im)
    for wr in water_records:
        bx = wr["bbox"]
        if bx[1] < min_x - 10 or bx[0] > max_x + 10 or bx[3] < min_z - 10 or bx[2] > max_z + 10:
            continue
        g, b = glb_toolkit.read_glb_raw(pathlib.Path(wr["path"]))
        mats = [m.get("name", "") for m in g.get("materials", [])]
        for mesh in g.get("meshes", []):
            for pr in mesh.get("primitives", []):
                mname = mats[pr["material"]].lower() if "material" in pr else ""
                if any(k in mname for k in ("embankment", "promenade", "stone", "walkway", "bridge")):
                    continue
                pos, _, _, idx = extract_prim_arrays(g, b, pr)
                tris = pos[idx.reshape(-1, 3)]
                t_mn_x = tris[:, :, 0].min(axis=1)
                t_mx_x = tris[:, :, 0].max(axis=1)
                t_mn_z = tris[:, :, 2].min(axis=1)
                t_mx_z = tris[:, :, 2].max(axis=1)
                keep = (t_mx_x >= min_x - 2) & (t_mn_x <= max_x + 2) & (t_mx_z >= min_z - 2) & (t_mn_z <= max_z + 2)
                for tr in tris[keep]:
                    pts = [(float(tr[k, 0] - min_x), float(tr[k, 2] - min_z)) for k in range(3)]
                    w_draw.polygon(pts, fill=255)

    water_mask = ndi.binary_dilation(np.asarray(water_im) > 127, iterations=8)

    road_im = Image.new("L", (n_px, n_px), 0)
    r_draw = ImageDraw.Draw(road_im)
    road_fp = ROAD_DIR / f"osm_real_roads_{tid}.glb"
    has_road_file = road_fp.exists()
    if has_road_file:
        g, b = glb_toolkit.read_glb_raw(road_fp)
        mats = [m.get("name", "") for m in g.get("materials", [])]
        for mesh in g.get("meshes", []):
            for pr in mesh.get("primitives", []):
                mname = mats[pr["material"]].lower() if "material" in pr else ""
                if "taluy" in mname or "marking" in mname:
                    continue
                pos, _, _, idx = extract_prim_arrays(g, b, pr)
                tris = pos[idx.reshape(-1, 3)]
                for tr in tris:
                    pts = [(float(tr[k, 0] - min_x), float(tr[k, 2] - min_z)) for k in range(3)]
                    r_draw.polygon(pts, fill=255)

    road_mask = np.asarray(road_im) > 127
    road_forbid = ndi.binary_dilation(road_mask, iterations=2)

    forbid = water_mask | road_forbid
    for bx in forbidden_boxes:
        if bx[1] < min_x or bx[0] > max_x or bx[3] < min_z or bx[2] > max_z:
            continue
        x0 = max(0, int(math.floor(bx[0] - min_x)))
        x1 = min(n_px, int(math.ceil(bx[1] - min_x)))
        z0 = max(0, int(math.floor(bx[2] - min_z)))
        z1 = min(n_px, int(math.ceil(bx[3] - min_z)))
        if x1 > x0 and z1 > z0:
            forbid[z0:z1, x0:x1] = True

    sat_arr = None
    terr_fp = DEM_DIR / f"terrain_real_{tid}.glb"
    if has_road_file and terr_fp.exists():
        gt, bt = glb_toolkit.read_glb_raw(terr_fp)
        if gt.get("images"):
            bv = gt["bufferViews"][gt["images"][0]["bufferView"]]
            raw_img = bt[bv.get("byteOffset", 0) : bv.get("byteOffset", 0) + bv["byteLength"]]
            pil_sat = Image.open(io.BytesIO(raw_img)).convert("RGB").resize((n_px, n_px), Image.Resampling.BILINEAR)
            sat_arr = np.asarray(pil_sat, dtype=np.uint8)

    return forbid, road_mask, sat_arr


def orient_houses_to_nearest_road(houses: list[dict[str, Any]], road_mask: np.ndarray, min_x: float, min_z: float) -> None:
    """Xoay trục mặt tiền +V của các ngôi nhà gần đường (<= 26m) quay thẳng ra đường."""
    if not np.any(road_mask):
        return
    dist, indices = ndi.distance_transform_edt(~road_mask, return_indices=True)
    n_px = road_mask.shape[0]
    for h in houses:
        gx = int(round(h["cx"] - min_x))
        gz = int(round(h["cz"] - min_z))
        if not (0 <= gx < n_px and 0 <= gz < n_px):
            continue
        d = float(dist[gz, gx])
        if d < 1.0 or d > 28.0:
            continue
        rz, rx = int(indices[0, gz, gx]), int(indices[1, gz, gx])
        # Vector từ tâm nhà hướng tới mép đường (dx, dz)
        vx, vz = float(rx - gx), float(rz - gz)
        a = h["angle"]
        # 4 hướng ứng viên của hình chữ nhật (W, D, angle): giữ nguyên hình dạng OBB, chỉ chọn cạnh quay mặt tiền +V ra đường
        cands = [
            (h["w"], h["d"], a),
            (h["w"], h["d"], a + math.pi),
            (h["d"], h["w"], a + math.pi * 0.5),
            (h["d"], h["w"], a - math.pi * 0.5),
        ]
        best_dot = -1e9
        best_c = cands[0]
        for cw, cd, ca in cands:
            # +V = (-sin(ca), cos(ca))
            dot = (-math.sin(ca)) * vx + math.cos(ca) * vz
            if dot > best_dot:
                best_dot = dot
                best_c = (cw, cd, ca)
        h["w"], h["d"], h["angle"] = best_c


def generate_road_aligned_infill(
    tid: str,
    ix: int,
    iy: int,
    min_x: float,
    min_z: float,
    existing_houses: list[dict[str, Any]],
    forbid_mask: np.ndarray,
    road_mask: np.ndarray,
    sat_arr: np.ndarray | None,
    sampler: TerrainSurfaceSampler,
) -> list[dict[str, Any]]:
    """Sinh bổ sung nhà phố Đà Lạt dọc hai bên đường OSM thật ở 25 ô RING_0 & RING_1."""
    if not np.any(road_mask):
        return []

    n_px = 2000
    occ_im = Image.new("L", (n_px, n_px), 0)
    o_draw = ImageDraw.Draw(occ_im)
    for h in existing_houses:
        ca, sa = math.cos(h["angle"]), math.sin(h["angle"])
        hw, hd = 0.5 * h["w"] + 1.4, 0.5 * h["d"] + 1.4
        pts = []
        for su, sv in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)):
            px = (h["cx"] + su * ca - sv * sa) - min_x
            pz = (h["cz"] + su * sa + sv * ca) - min_z
            pts.append((px, pz))
        o_draw.polygon(pts, fill=255)

    blocked = forbid_mask | (np.asarray(occ_im) > 127)
    dist, indices = ndi.distance_transform_edt(~road_mask, return_indices=True)

    # Vùng đất trống sát đường (cách mép đường/vỉa hè 5.0m đến 14.5m)
    corridor = (~blocked) & (dist >= 5.0) & (dist <= 14.5)
    zs_c, xs_c = np.where(corridor)
    if len(zs_c) == 0:
        return []

    # Chọn ứng viên theo bước lưới 3m để phân bố gọn & chạy nhanh
    keep_step = (zs_c % 3 == 0) & (xs_c % 3 == 0)
    zs_c, xs_c = zs_c[keep_step], xs_c[keep_step]

    ring_dist = max(abs(ix), abs(iy))
    if tid == "T_E00_N00":
        max_new = 650
    elif ring_dist <= 1:
        max_new = 450
    else:
        max_new = 240

    rng = np.random.default_rng(abs(hash(tid)) % (2**31))
    order = rng.permutation(len(zs_c))

    # Lưới chiếm chỗ động khi đặt thêm nhà mới (để các căn liền kề không chồng đè)
    placed_mask = blocked.copy()
    new_houses: list[dict[str, Any]] = []

    if sat_arr is not None:
        r_ch = sat_arr[..., 0].astype(np.float32)
        g_ch = sat_arr[..., 1].astype(np.float32)
        b_ch = sat_arr[..., 2].astype(np.float32)
        lum = 0.299 * r_ch + 0.587 * g_ch + 0.114 * b_ch
        is_pine_or_grass = (g_ch > r_ch * 1.07) & (g_ch > b_ch * 1.09) & (lum < 142.0)
        is_water_dark = (b_ch > r_ch * 1.08) & (lum < 85.0)
        veg_bad = is_pine_or_grass | is_water_dark
    else:
        veg_bad = np.zeros((n_px, n_px), dtype=bool)

    for idx_k in order:
        if len(new_houses) >= max_new:
            break
        gz = int(zs_c[idx_k])
        gx = int(xs_c[idx_k])
        if placed_mask[gz, gx]:
            continue

        rz, rx = int(indices[0, gz, gx]), int(indices[1, gz, gx])
        vx, vz = float(rx - gx), float(rz - gz)
        vl = math.hypot(vx, vz)
        if vl < 4.5:
            continue
        # Mặt tiền +V = (-sin(a), cos(a)) hướng về (vx, vz) -> a = atan2(-vx, vz)
        ang = math.atan2(-vx, vz)
        ca, sa = math.cos(ang), math.sin(ang)

        if ring_dist <= 1:
            w_lot = float(rng.uniform(5.2, 8.2))
            d_lot = float(rng.uniform(9.5, 13.8))
            floors = int(rng.choice([2, 2, 3, 3, 4]))
        else:
            w_lot = float(rng.uniform(6.2, 9.6))
            d_lot = float(rng.uniform(8.8, 12.6))
            floors = int(rng.choice([1, 2, 2, 3]))

        hw, hd = 0.5 * w_lot, 0.5 * d_lot
        # Giữ mép ngoài không vượt khỏi tile
        cx = min_x + gx
        cz = min_z + gz
        if cx - hw - 2 < min_x or cx + hw + 2 > min_x + n_px or cz - hd - 2 < min_z or cz + hd + 2 > min_z + n_px:
            continue

        # Kiểm tra nhanh 9 điểm bên trong footprint + 4 góc trên placed_mask & veg_bad
        bad = False
        corner_ys = []
        for su in (-hw, 0.0, hw):
            for sv in (-hd, 0.0, hd):
                px_m = cx + su * ca - sv * sa
                pz_m = cz + su * sa + sv * ca
                ix_p = int(round(px_m - min_x))
                iz_p = int(round(pz_m - min_z))
                if not (1 <= ix_p < n_px - 1 and 1 <= iz_p < n_px - 1):
                    bad = True
                    break
                if placed_mask[iz_p, ix_p]:
                    bad = True
                    break
                if abs(su) > 0 and abs(sv) > 0:
                    corner_ys.append(sampler.sample(px_m, pz_m))
            if bad:
                break
        if bad:
            continue

        # Kiểm tra độ dốc địa hình tại thửa đất (<= 6.5m giữa các góc)
        if corner_ys and (max(corner_ys) - min(corner_ys)) > 6.5:
            continue

        # Kiểm tra phần lớn pixel ảnh vệ tinh trong vùng thửa (hộp AABB nhanh)
        xs_c4 = [cx + su * ca - sv * sa - min_x for su in (-hw, hw) for sv in (-hd, hd)]
        zs_c4 = [cz + su * sa + sv * ca - min_z for su in (-hw, hw) for sv in (-hd, hd)]
        x0, x1 = max(0, int(min(xs_c4))), min(n_px, int(max(xs_c4)) + 1)
        z0, z1 = max(0, int(min(zs_c4))), min(n_px, int(max(zs_c4)) + 1)
        if np.any(placed_mask[z0:z1, x0:x1]):
            # Cho phép quay góc không đụng nếu test polygon khít hơn — đơn giản kiểm tra tỷ lệ đụng ở AABB hẹp
            # Để tránh trùng chéo, yêu cầu hộp xoay bên trong sạch hẳn ở bước kiểm tra lưới 2m
            step_bad = False
            for uu in np.linspace(-hw, hw, 4):
                for vv in np.linspace(-hd, hd, 4):
                    ix_p = int(round(cx + uu * ca - vv * sa - min_x))
                    iz_p = int(round(cz + uu * sa + vv * ca - min_z))
                    if placed_mask[iz_p, ix_p]:
                        step_bad = True
                        break
                if step_bad:
                    break
            if step_bad:
                continue

        sub_veg = veg_bad[z0:z1, x0:x1]
        if sub_veg.size > 0 and float(sub_veg.mean()) > 0.42:
            continue

        # Đặt nhà & đánh dấu vùng đã chiếm (+ 0.8m đệm để không dính chồng)
        new_houses.append({
            "cx": cx,
            "cz": cz,
            "w": w_lot,
            "d": d_lot,
            "angle": ang,
            "h_wall": floors * 3.3,
            "source": "infill",
            "rowhouse_partywall": False,
        })
        poly_pts = [
            (
                cx + su * ca - sv * sa - min_x,
                cz + su * sa + sv * ca - min_z,
            )
            for su, sv in ((-hw - 0.8, -hd - 0.8), (hw + 0.8, -hd - 0.8), (hw + 0.8, hd + 0.8), (-hw - 0.8, hd + 0.8))
        ]
        # Sơn trực tiếp hình đa giác nhỏ vào bounding subgrid
        p_im = Image.fromarray(placed_mask[z0:z1, x0:x1].astype(np.uint8) * 255, mode="L")
        ImageDraw.Draw(p_im).polygon([(px - x0, pz - z0) for px, pz in poly_pts], fill=255)
        placed_mask[z0:z1, x0:x1] = np.asarray(p_im) > 127

    return new_houses


# ============================================================================
# WORKER SONG SONG CHO TỪNG TILE
# ============================================================================
_W_CTX: dict[str, Any] = {}


def _init_worker(forbidden_boxes, water_records) -> None:
    _W_CTX["sampler"] = TerrainSurfaceSampler()
    _W_CTX["forbidden_boxes"] = forbidden_boxes
    _W_CTX["water_records"] = water_records


def process_tile_worker(args: tuple[str, bool, bool]) -> dict[str, Any]:
    tid, do_infill, clean_veg = args
    t0 = time.time()
    sampler: TerrainSurfaceSampler = _W_CTX["sampler"]
    forbidden_boxes = _W_CTX["forbidden_boxes"]
    water_records = _W_CTX["water_records"]

    ix, iy, tile_cx, tile_cz = parse_tile_center(tid)
    min_x = tile_cx - HALF_TILE_M
    min_z = tile_cz - HALF_TILE_M
    ring_dist = max(abs(ix), abs(iy))
    is_core_ring01 = ring_dist <= 3
    if ring_dist <= 1 or tid in ("T_E02_N01", "T_W02_N00", "T_E00_S02"):
        detail_tier = 2
    elif ring_dist <= 3:
        detail_tier = 1
    else:
        detail_tier = 0

    # 1. Đọc toàn bộ nhà + nhà kính từ 4 mảnh Q1..Q4 hiện có
    raw_houses: list[dict[str, Any]] = []
    greenhouses_by_q: dict[str, list[Any]] = {}
    for q in ("Q1", "Q2", "Q3", "Q4"):
        qp = OSM_BLDG_DIR / f"osm_buildings_{tid}_{q}.glb"
        hs, ghs = extract_houses_and_greenhouses_from_quad(qp)
        raw_houses.extend(hs)
        greenhouses_by_q[q] = ghs

    # 2. Chia lô các khối nhà dài OSM tại 9 ô lõi + điểm nhấn du lịch (giữ nguyên biệt thự đồi)
    houses = subdivide_rowhouses(raw_houses) if detail_tier >= 2 else raw_houses

    # 3. Mặt nạ đường & nước + quay mặt tiền + lấp đầy nhà phố
    has_roads = (ROAD_DIR / f"osm_real_roads_{tid}.glb").exists()
    forbid_mask, road_mask, sat_arr = rasterize_water_and_roads_for_tile(tid, min_x, min_z, water_records, forbidden_boxes)
    if has_roads:
        orient_houses_to_nearest_road(houses, road_mask, min_x, min_z)

    infill_houses: list[dict[str, Any]] = []
    if do_infill and has_roads and is_core_ring01:
        infill_houses = generate_road_aligned_infill(tid, ix, iy, min_x, min_z, houses, forbid_mask, road_mask, sat_arr, sampler)
        houses.extend(infill_houses)

    # 4. Phân chia về 4 mảnh Q1..Q4 và dựng hình học 3D chi tiết
    accs = {q: MeshAccumulator() for q in ("Q1", "Q2", "Q3", "Q4")}
    for h in houses:
        qx = 0 if h["cx"] < tile_cx else 1
        qz = 0 if h["cz"] < tile_cz else 1
        qname = ("Q1", "Q2", "Q3", "Q4")[qz * 2 + qx]
        build_detailed_house(accs[qname], h, sampler, detail_tier)

    for q, ghs in greenhouses_by_q.items():
        for pos, norm, uv, idx in ghs:
            accs[q].add_raw("Dalat_P2_Greenhouse_Poly_Blend80", pos, norm, uv, idx)

    # Ngăn rỗng một mảnh nếu không có nhà nào
    for q in ("Q1", "Q2", "Q3", "Q4"):
        if len(accs[q].buckets) == 0:
            accs[q].add_box("Dalat_Arch_Foundation_SplitStone", lambda u, y, v: np.array([tile_cx, sampler.sample(tile_cx, tile_cz) - 5.0, tile_cz], dtype=np.float32) + np.array([u, y, v], dtype=np.float32), -0.1, 0.1, 0.0, 0.1, -0.1, 0.1)

    quad_stats = {}
    tot_tris = 0
    tot_bytes = 0
    for q in ("Q1", "Q2", "Q3", "Q4"):
        out_p = OSM_BLDG_DIR / f"osm_buildings_{tid}_{q}.glb"
        st = accs[q].write_glb(out_p, f"{tid}_{q}")
        quad_stats[q] = {"tris": st["triangles"], "mb": round(st["size_bytes"] / (1024**2), 2), "imgs": st["embedded_textures"]}
        tot_tris += st["triangles"]
        tot_bytes += st["size_bytes"]

    # 5. Dọn cây xanh mọc đè lên nhà mới infill trên 25 ô có đường
    culled_trees = 0
    if clean_veg and infill_houses:
        veg_fp = VEG_DIR / f"instances_{tid}.json"
        if veg_fp.exists():
            occ_im = Image.new("L", (2000, 2000), 0)
            od = ImageDraw.Draw(occ_im)
            for h in infill_houses:
                ca, sa = math.cos(h["angle"]), math.sin(h["angle"])
                hw, hd = 0.5 * h["w"] + 1.2, 0.5 * h["d"] + 1.2
                pts = [((h["cx"] + su * ca - sv * sa) - min_x, (h["cz"] + su * sa + sv * ca) - min_z) for su, sv in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))]
                od.polygon(pts, fill=255)
            occ_arr = np.asarray(occ_im) > 127

            vdoc = json.loads(veg_fp.read_text(encoding="utf-8"))
            inst_key = "instances" if "instances" in vdoc else None
            arr = vdoc.get("instances") if inst_key else vdoc
            if isinstance(arr, list):
                kept = []
                for it in arr:
                    if isinstance(it, list) and len(it) >= 2:
                        vx_m, vy_n = float(it[0]), float(it[1])
                    elif isinstance(it, dict):
                        vx_m = float(it.get("x_m", it.get("x", 0.0)))
                        vy_n = float(it.get("y_m", it.get("y", 0.0)))
                    else:
                        kept.append(it)
                        continue
                    px_i = int(round(vx_m - min_x))
                    pz_i = int(round((-vy_n) - min_z))
                    if 0 <= px_i < 2000 and 0 <= pz_i < 2000 and occ_arr[pz_i, px_i]:
                        culled_trees += 1
                    else:
                        kept.append(it)
                if culled_trees > 0:
                    if inst_key:
                        vdoc["instances"] = kept
                        if "count" in vdoc:
                            vdoc["count"] = len(kept)
                    else:
                        vdoc = kept
                    veg_fp.write_text(json.dumps(vdoc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    return {
        "tile_id": tid,
        "raw_osm": len(raw_houses),
        "after_subdiv": len(houses) - len(infill_houses),
        "infill_added": len(infill_houses),
        "total_houses": len(houses),
        "total_tris": tot_tris,
        "total_mb": round(tot_bytes / (1024**2), 2),
        "culled_trees": culled_trees,
        "elapsed_s": round(time.time() - t0, 2),
        "quads": quad_stats,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Nâng cấp toàn diện kiến trúc nhà dân Đà Lạt 3D (v2.2)")
    ap.add_argument("--tiles", nargs="*", help="Danh sách tile cần xử lý (mặc định toàn bộ 57 tile)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--skip-infill", action="store_true")
    ap.add_argument("--no-clean-veg", action="store_true")
    args = ap.parse_args()

    all_tids = sorted({
        "_".join(p.stem.split("_")[2:5])
        for p in OSM_BLDG_DIR.glob("osm_buildings_T_*_Q1.glb")
    })
    target_tids = args.tiles if args.tiles else all_tids
    print(f"[v2.2] Chuẩn bị xử lý {len(target_tids)} ô nhà dân ({len(target_tids)*4} mảnh GLB), workers={args.workers}...", flush=True)

    t0 = time.time()
    forbidden_boxes, water_records = collect_global_context_specs()
    print(f"[v2.2] Đã nạp {len(forbidden_boxes)} vùng cấm & {len(water_records)} mặt nước ({time.time()-t0:.2f}s).", flush=True)

    jobs = [(tid, not args.skip_infill, not args.no_clean_veg) for tid in target_tids]
    results = []
    if args.workers <= 1 or len(jobs) == 1:
        _init_worker(forbidden_boxes, water_records)
        for j in jobs:
            res = process_tile_worker(j)
            results.append(res)
            print(f"  [OK] {res['tile_id']}: {res['raw_osm']}->{res['total_houses']} nhà (+{res['infill_added']} infill), {res['total_tris']} tris, {res['total_mb']} MB, -cây={res['culled_trees']} ({res['elapsed_s']}s)", flush=True)
    else:
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=args.workers,
            initializer=_init_worker,
            initargs=(forbidden_boxes, water_records),
        ) as ex:
            for res in ex.map(process_tile_worker, jobs):
                results.append(res)
                print(f"  [OK] {res['tile_id']}: {res['raw_osm']}->{res['total_houses']} nhà (+{res['infill_added']} infill), {res['total_tris']} tris, {res['total_mb']} MB, -cây={res['culled_trees']} ({res['elapsed_s']}s)", flush=True)

    tot_houses = sum(r["total_houses"] for r in results)
    tot_infill = sum(r["infill_added"] for r in results)
    tot_mb = sum(r["total_mb"] for r in results)
    tot_culled = sum(r["culled_trees"] for r in results)
    print(f"[DONE v2.2] Hoàn tất {len(results)} ô ({len(results)*4} GLB): {tot_houses} nhà dân (+{tot_infill} lấp đầy), {tot_mb:.2f} MB, dọn {tot_culled} cây lấn mái trong {time.time()-t0:.1f}s!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
