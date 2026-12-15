#!/usr/bin/env python3
"""
rebuild_detailed_heroes_v29.py — Chiến dịch v2.9: Tái dựng 34 công trình Hero
chi tiết kiến trúc 3D thực sự (4.000 - 12.000 tris/tòa, 180 - 650 KB/tòa,
UV mét thực 2.5-3.0m, chân đế granite_foundation -3.5m, 0 texture nhúng).

Nhóm mục tiêu (34 công trình):
  - 14 Khách sạn Tân Cổ Điển (gồm thu gọn 4 KS 156/160/164/180 về 30-46m)
  - 9 Trường học & Bệnh viện (nổi bật ultra_lm_117 bên Hồ Xuân Hương)
  - 6 Nhà thờ, Tu viện & Tòa Giám mục
  - 4 Chùa & Tịnh xá (gồm Bảo Tháp Vàng 7 tầng ở ultra_lm_75)
  - Công viên & Tượng đài Yersin (ultra_lm_52, bỏ toàn bộ cây nón thô)
"""
from __future__ import annotations

import datetime
import json
import math
import pathlib
import random
import sys
from typing import Any

import numpy as np

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit  # noqa: E402

REPO_ROOT = glb_toolkit.REPO_ROOT
ASSETS_DIR = REPO_ROOT / "assets"
HERO_DIR = ASSETS_DIR / "hero_landmarks_ultra"
HERO_MANIFEST = HERO_DIR / "hero_landmarks_manifest.json"

DEFAULT_MAT_SPECS: dict[str, dict[str, Any]] = {
    "granite_foundation": {
        "baseColorFactor": [0.38, 0.39, 0.41, 1.0],
        "roughnessFactor": 0.86,
        "metallicFactor": 0.04,
    },
    "stucco_facade": {
        "baseColorFactor": [0.95, 0.91, 0.81, 1.0],
        "roughnessFactor": 0.82,
        "metallicFactor": 0.02,
    },
    "stucco_facade_warm": {
        "baseColorFactor": [0.93, 0.84, 0.66, 1.0],
        "roughnessFactor": 0.82,
        "metallicFactor": 0.02,
    },
    "stucco_facade_rose": {
        "baseColorFactor": [0.92, 0.80, 0.76, 1.0],
        "roughnessFactor": 0.82,
        "metallicFactor": 0.02,
    },
    "stucco_facade_ivory": {
        "baseColorFactor": [0.96, 0.95, 0.90, 1.0],
        "roughnessFactor": 0.80,
        "metallicFactor": 0.02,
    },
    "cornice_stone": {
        "baseColorFactor": [0.89, 0.88, 0.84, 1.0],
        "roughnessFactor": 0.74,
        "metallicFactor": 0.04,
    },
    "mansard_slate": {
        "baseColorFactor": [0.22, 0.25, 0.30, 1.0],
        "roughnessFactor": 0.64,
        "metallicFactor": 0.08,
    },
    "marseille_corrugated_roof_tiles": {
        "baseColorFactor": [0.64, 0.25, 0.16, 1.0],
        "roughnessFactor": 0.68,
        "metallicFactor": 0.05,
    },
    "glazed_crimson_roof": {
        "baseColorFactor": [0.68, 0.18, 0.14, 1.0],
        "roughnessFactor": 0.26,
        "metallicFactor": 0.08,
    },
    "gold_accent_stupa": {
        "baseColorFactor": [0.88, 0.70, 0.22, 1.0],
        "roughnessFactor": 0.28,
        "metallicFactor": 0.82,
    },
    "window_recess": {
        "baseColorFactor": [0.16, 0.15, 0.14, 1.0],
        "roughnessFactor": 0.42,
        "metallicFactor": 0.18,
    },
    "glass_reflective": {
        "baseColorFactor": [0.18, 0.27, 0.35, 1.0],
        "roughnessFactor": 0.14,
        "metallicFactor": 0.22,
    },
    "warm_window_2700k": {
        "baseColorFactor": [0.20, 0.24, 0.28, 1.0],
        "roughnessFactor": 0.16,
        "metallicFactor": 0.14,
        "emissiveFactor": [1.0, 0.72, 0.36],
    },
    "wood_shutter": {
        "baseColorFactor": [0.16, 0.34, 0.24, 1.0],
        "roughnessFactor": 0.64,
        "metallicFactor": 0.04,
    },
    "wood_shutter_brown": {
        "baseColorFactor": [0.32, 0.20, 0.13, 1.0],
        "roughnessFactor": 0.64,
        "metallicFactor": 0.04,
    },
    "wrought_iron_balconies_3d": {
        "baseColorFactor": [0.09, 0.10, 0.12, 1.0],
        "roughnessFactor": 0.38,
        "metallicFactor": 0.76,
    },
    "clay_brick_chimney": {
        "baseColorFactor": [0.56, 0.25, 0.18, 1.0],
        "roughnessFactor": 0.84,
        "metallicFactor": 0.02,
    },
    "bronze_patina": {
        "baseColorFactor": [0.24, 0.36, 0.31, 1.0],
        "roughnessFactor": 0.44,
        "metallicFactor": 0.72,
    },
    "hydrangea_bloom": {
        "baseColorFactor": [0.46, 0.62, 0.90, 1.0],
        "roughnessFactor": 0.72,
        "metallicFactor": 0.0,
    },
    "hydrangea_bloom_pink": {
        "baseColorFactor": [0.85, 0.56, 0.72, 1.0],
        "roughnessFactor": 0.72,
        "metallicFactor": 0.0,
    },
    "foliage_canopy_park": {
        "baseColorFactor": [0.18, 0.36, 0.17, 1.0],
        "roughnessFactor": 0.78,
        "metallicFactor": 0.0,
    },
    "lush_grass_park": {
        "baseColorFactor": [0.25, 0.44, 0.20, 1.0],
        "roughnessFactor": 0.88,
        "metallicFactor": 0.0,
    },
    "terracotta_courtyard_paver": {
        "baseColorFactor": [0.60, 0.34, 0.24, 1.0],
        "roughnessFactor": 0.76,
        "metallicFactor": 0.02,
    },
}


def _v3_sub(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _v3_cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _v3_dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _v3_norm(v: tuple[float, float, float]) -> tuple[float, float, float]:
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if ln < 1e-8:
        return (0.0, 1.0, 0.0)
    return (v[0] / ln, v[1] / ln, v[2] / ln)


class ArchMeshBuilder:
    """Bộ dựng lưới kiến trúc 3D tối ưu đỉnh, UV mét thực và loại mặt khuất."""

    def __init__(self, seed: int = 42, uv_scale_m: float = 2.75) -> None:
        self.rng = random.Random(seed)
        self.uv_scale_m = uv_scale_m
        self.buckets: dict[str, dict[str, list[Any]]] = {}
        self.mat_overrides: dict[str, dict[str, Any]] = {}

    def set_material_color(self, mat_key: str, rgba: list[float], base_spec_key: str | None = None) -> None:
        spec = dict(DEFAULT_MAT_SPECS.get(base_spec_key or mat_key, DEFAULT_MAT_SPECS["stucco_facade"]))
        spec["baseColorFactor"] = [float(rgba[0]), float(rgba[1]), float(rgba[2]), float(rgba[3] if len(rgba) > 3 else 1.0)]
        self.mat_overrides[mat_key] = spec

    def _bucket(self, mat_key: str) -> dict[str, list[Any]]:
        b = self.buckets.get(mat_key)
        if b is None:
            b = {"pos": [], "norm": [], "uv": [], "idx": []}
            self.buckets[mat_key] = b
        return b

    @staticmethod
    def _auto_uv_tri(
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        n: tuple[float, float, float],
        sc: float,
    ) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
        an = (abs(n[0]), abs(n[1]), abs(n[2]))
        pts = (p0, p1, p2)
        out = []
        if an[1] >= an[0] and an[1] >= an[2]:
            for p in pts:
                out.append((p[0] / sc, -p[2] / sc))
        else:
            h = math.hypot(n[0], n[2])
            tx, tz = (n[2] / h, -n[0] / h) if h > 1e-4 else (1.0, 0.0)
            for p in pts:
                out.append(((p[0] * tx + p[2] * tz) / sc, p[1] / sc))
        return out[0], out[1], out[2]

    def add_tri_auto(
        self,
        mat_key: str,
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        expected_dir: tuple[float, float, float] | None = None,
        uv_scale: float | None = None,
    ) -> None:
        e1 = _v3_sub(p1, p0)
        e2 = _v3_sub(p2, p0)
        c = _v3_cross(e1, e2)
        if _v3_dot(c, c) < 1e-12:
            return
        if expected_dir is not None and _v3_dot(c, expected_dir) < 0.0:
            p1, p2 = p2, p1
            c = (-c[0], -c[1], -c[2])
        n = _v3_norm(c)
        sc = uv_scale or self.uv_scale_m
        uv0, uv1, uv2 = self._auto_uv_tri(p0, p1, p2, n, sc)
        b = self._bucket(mat_key)
        base = len(b["pos"])
        b["pos"].extend([p0, p1, p2])
        b["norm"].extend([n, n, n])
        b["uv"].extend([uv0, uv1, uv2])
        b["idx"].extend([base, base + 1, base + 2])

    def add_quad_auto(
        self,
        mat_key: str,
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        p3: tuple[float, float, float],
        expected_dir: tuple[float, float, float] | None = None,
        uv_scale: float | None = None,
    ) -> None:
        e1 = _v3_sub(p1, p0)
        e2 = _v3_sub(p2, p0)
        c = _v3_cross(e1, e2)
        if _v3_dot(c, c) < 1e-12:
            return
        if expected_dir is not None and _v3_dot(c, expected_dir) < 0.0:
            p1, p3 = p3, p1
            c = _v3_cross(_v3_sub(p1, p0), _v3_sub(p2, p0))
        n = _v3_norm(c)
        sc = uv_scale or self.uv_scale_m
        uv0, uv1, uv2 = self._auto_uv_tri(p0, p1, p2, n, sc)
        _, _, uv3 = self._auto_uv_tri(p0, p2, p3, n, sc)
        b = self._bucket(mat_key)
        base = len(b["pos"])
        b["pos"].extend([p0, p1, p2, p3])
        b["norm"].extend([n, n, n, n])
        b["uv"].extend([uv0, uv1, uv2, uv3])
        b["idx"].extend([base, base + 1, base + 2, base, base + 2, base + 3])

    def add_box(
        self,
        mat_key: str,
        x0: float,
        x1: float,
        y0: float,
        y1: float,
        z0: float,
        z1: float,
        uv_scale: float | None = None,
        skip_bottom: bool = True,
        skip_top: bool = False,
        skip_faces: set[str] | None = None,
    ) -> None:
        if x1 <= x0 + 1e-5 or y1 <= y0 + 1e-5 or z1 <= z0 + 1e-5:
            return
        sf = skip_faces or set()
        sc = uv_scale or self.uv_scale_m
        if "+z" not in sf:
            self.add_quad_auto(mat_key, (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (0, 0, 1), sc)
        if "-z" not in sf:
            self.add_quad_auto(mat_key, (x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (0, 0, -1), sc)
        if "+x" not in sf:
            self.add_quad_auto(mat_key, (x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (1, 0, 0), sc)
        if "-x" not in sf:
            self.add_quad_auto(mat_key, (x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (-1, 0, 0), sc)
        if not skip_top and "+y" not in sf:
            self.add_quad_auto(mat_key, (x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0), (0, 1, 0), sc)
        if not skip_bottom and "-y" not in sf:
            self.add_quad_auto(mat_key, (x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (0, -1, 0), sc)

    def add_oriented_box(
        self,
        mat_key: str,
        cx: float,
        cy: float,
        cz: float,
        sx: float,
        sy: float,
        sz: float,
        yaw_rad: float = 0.0,
        uv_scale: float | None = None,
    ) -> None:
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        ca, sa = math.cos(yaw_rad), math.sin(yaw_rad)

        def rot(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
            return (cx + lx * ca + lz * sa, cy + ly, cz - lx * sa + lz * ca)

        p000 = rot(-hx, -hy, -hz)
        p100 = rot(hx, -hy, -hz)
        p110 = rot(hx, hy, -hz)
        p010 = rot(-hx, hy, -hz)
        p001 = rot(-hx, -hy, hz)
        p101 = rot(hx, -hy, hz)
        p111 = rot(hx, hy, hz)
        p011 = rot(-hx, hy, hz)
        sc = uv_scale or self.uv_scale_m
        self.add_quad_auto(mat_key, p001, p101, p111, p011, (sa, 0, ca), sc)
        self.add_quad_auto(mat_key, p100, p000, p010, p110, (-sa, 0, -ca), sc)
        self.add_quad_auto(mat_key, p101, p100, p110, p111, (ca, 0, -sa), sc)
        self.add_quad_auto(mat_key, p000, p001, p011, p010, (-ca, 0, sa), sc)
        self.add_quad_auto(mat_key, p011, p111, p110, p010, (0, 1, 0), sc)
        self.add_quad_auto(mat_key, p000, p100, p101, p001, (0, -1, 0), sc)

    def add_cylinder(
        self,
        mat_key: str,
        cx: float,
        cz: float,
        y0: float,
        y1: float,
        r_bot: float,
        r_top: float,
        segs: int = 12,
        uv_scale: float | None = None,
        cap_top: bool = True,
        cap_bot: bool = False,
    ) -> None:
        if y1 <= y0 + 1e-5:
            return
        sc = uv_scale or self.uv_scale_m
        b = self._bucket(mat_key)
        base = len(b["pos"])
        circ = max(1.0, round(2.0 * math.pi * max(r_bot, r_top, 0.1) / sc))
        dy = y1 - y0
        dr = r_bot - r_top
        slope_len = math.hypot(dy, dr)
        ny_side = dr / slope_len if slope_len > 1e-6 else 0.0
        nr_side = dy / slope_len if slope_len > 1e-6 else 1.0

        for i in range(segs + 1):
            t = i / segs
            ang = t * 2.0 * math.pi
            ca, sa = math.cos(ang), math.sin(ang)
            nx, nz = ca * nr_side, sa * nr_side
            b["pos"].append((cx + ca * r_bot, y0, cz + sa * r_bot))
            b["norm"].append((nx, ny_side, nz))
            b["uv"].append((t * circ, y0 / sc))
            b["pos"].append((cx + ca * r_top, y1, cz + sa * r_top))
            b["norm"].append((nx, ny_side, nz))
            b["uv"].append((t * circ, y1 / sc))
        for i in range(segs):
            i0 = base + i * 2
            i1, i2, i3 = i0 + 1, i0 + 2, i0 + 3
            b["idx"].extend([i0, i1, i3, i0, i3, i2])

        if cap_top and r_top > 1e-4:
            c_idx = len(b["pos"])
            b["pos"].append((cx, y1, cz))
            b["norm"].append((0.0, 1.0, 0.0))
            b["uv"].append((cx / sc, -cz / sc))
            ring_start = len(b["pos"])
            for i in range(segs + 1):
                ang = (i / segs) * 2.0 * math.pi
                px, pz = cx + math.cos(ang) * r_top, cz + math.sin(ang) * r_top
                b["pos"].append((px, y1, pz))
                b["norm"].append((0.0, 1.0, 0.0))
                b["uv"].append((px / sc, -pz / sc))
            for i in range(segs):
                b["idx"].extend([c_idx, ring_start + i + 1, ring_start + i])

        if cap_bot and r_bot > 1e-4:
            c_idx = len(b["pos"])
            b["pos"].append((cx, y0, cz))
            b["norm"].append((0.0, -1.0, 0.0))
            b["uv"].append((cx / sc, -cz / sc))
            ring_start = len(b["pos"])
            for i in range(segs + 1):
                ang = (i / segs) * 2.0 * math.pi
                px, pz = cx + math.cos(ang) * r_bot, cz + math.sin(ang) * r_bot
                b["pos"].append((px, y0, pz))
                b["norm"].append((0.0, -1.0, 0.0))
                b["uv"].append((px / sc, -pz / sc))
            for i in range(segs):
                b["idx"].extend([c_idx, ring_start + i, ring_start + i + 1])

    def add_sphere_cluster(
        self,
        mat_key: str,
        cx: float,
        cy: float,
        cz: float,
        rx: float,
        ry: float,
        rz: float,
        rings: int = 5,
        segs: int = 8,
        uv_scale: float = 1.6,
    ) -> None:
        b = self._bucket(mat_key)
        base = len(b["pos"])
        for r in range(rings + 1):
            v = r / rings
            phi = v * math.pi
            sp, cp = math.sin(phi), math.cos(phi)
            for s in range(segs + 1):
                u = s / segs
                th = u * 2.0 * math.pi
                ct, st = math.cos(th), math.sin(th)
                nx, ny, nz = sp * ct, cp, sp * st
                b["pos"].append((cx + rx * nx, cy + ry * ny, cz + rz * nz))
                b["norm"].append(_v3_norm((nx / max(rx, 0.05), ny / max(ry, 0.05), nz / max(rz, 0.05))))
                b["uv"].append((u * 2.0 / uv_scale, v * 2.0 / uv_scale))
        stride = segs + 1
        for r in range(rings):
            for s in range(segs):
                a = base + r * stride + s
                b0, c, d = a + 1, a + stride, a + stride + 1
                if r > 0:
                    b["idx"].extend([a, c, b0])
                if r < rings - 1:
                    b["idx"].extend([b0, c, d])

    def add_arch_opening(
        self,
        mat_wall: str,
        mat_trim: str,
        cx: float,
        cz: float,
        y_base: float,
        bay_w: float,
        bay_h: float,
        depth: float,
        axis: str = "z",
        arch_segs: int = 4,
    ) -> None:
        pier_w = max(0.38, bay_w * 0.16)
        open_w = bay_w - 2.0 * pier_w
        r_arch = open_w * 0.5
        spring_y = y_base + max(1.2, bay_h - r_arch - 0.35)
        top_y = y_base + bay_h

        def place_box(mk: str, u0: float, u1: float, yy0: float, yy1: float, w0: float, w1: float) -> None:
            if axis == "z":
                self.add_box(mk, cx + u0, cx + u1, yy0, yy1, cz + w0, cz + w1, skip_bottom=True)
            else:
                self.add_box(mk, cz + w0, cz + w1, yy0, yy1, cx + u0, cx + u1, skip_bottom=True)

        hw = bay_w * 0.5
        hd = depth * 0.5
        for sgn in (-1.0, 1.0):
            u_a = sgn * (hw - pier_w) if sgn > 0 else -hw
            u_b = sgn * hw if sgn > 0 else -(hw - pier_w)
            place_box(mat_wall, u_a, u_b, y_base, spring_y, -hd, hd)
            place_box(mat_trim, u_a - 0.04, u_b + 0.04, y_base, y_base + 0.20, -hd - 0.04, hd + 0.04)
            place_box(mat_trim, u_a - 0.05, u_b + 0.05, spring_y - 0.12, spring_y, -hd - 0.05, hd + 0.05)

        for i in range(arch_segs):
            a0 = math.pi * (1.0 - i / arch_segs)
            a1 = math.pi * (1.0 - (i + 1) / arch_segs)
            u0, v0 = r_arch * math.cos(a0), spring_y + r_arch * math.sin(a0)
            u1, v1 = r_arch * math.cos(a1), spring_y + r_arch * math.sin(a1)

            def pt(uu: float, vv: float, ww: float) -> tuple[float, float, float]:
                return (cx + uu, vv, cz + ww) if axis == "z" else (cz + ww, vv, cx + uu)

            f0, f1, f2, f3 = pt(u0, v0, hd), pt(u1, v1, hd), pt(u1, top_y, hd), pt(u0, top_y, hd)
            b0, b1, b2, b3 = pt(u0, v0, -hd), pt(u1, v1, -hd), pt(u1, top_y, -hd), pt(u0, top_y, -hd)
            exp_f = (0, 0, 1) if axis == "z" else (1, 0, 0)
            exp_b = (0, 0, -1) if axis == "z" else (-1, 0, 0)
            self.add_quad_auto(mat_wall, f0, f1, f2, f3, exp_f)
            self.add_quad_auto(mat_wall, b1, b0, b3, b2, exp_b)
            self.add_quad_auto(mat_trim, b0, b1, f1, f0, (0, -1, 0))
            self.add_quad_auto(mat_wall, f3, f2, b2, b3, (0, 1, 0))

        for sgn in (-1.0, 1.0):
            u_a = sgn * (hw - pier_w) if sgn > 0 else -hw
            u_b = sgn * hw if sgn > 0 else -(hw - pier_w)
            place_box(mat_wall, u_a, u_b, spring_y, top_y, -hd, hd)

    def add_hip_roof(
        self,
        mat_roof: str,
        mat_trim: str,
        cx: float,
        cz: float,
        w: float,
        d: float,
        y_base: float,
        h_roof: float,
        overhang: float = 0.70,
        thick: float = 0.45,
        ridge_ratio: float | None = None,
    ) -> None:
        rw, rd = w * 0.5 + overhang, d * 0.5 + overhang
        if ridge_ratio is None:
            rx, rz = (max(0.4, rw - rd * 0.92), 0.08) if rw >= rd else (0.08, max(0.4, rd - rw * 0.92))
        else:
            rx = rw * ridge_ratio if rw >= rd else 0.08
            rz = rd * ridge_ratio if rd > rw else 0.08

        top_y, bot_y = y_base + h_roof, y_base
        outer = [(cx - rw, bot_y + thick, cz + rd), (cx + rw, bot_y + thick, cz + rd), (cx + rw, bot_y + thick, cz - rd), (cx - rw, bot_y + thick, cz - rd)]
        under = [(cx - rw, bot_y, cz + rd), (cx + rw, bot_y, cz + rd), (cx + rw, bot_y, cz - rd), (cx - rw, bot_y, cz - rd)]
        peak_t = [(cx - rx, top_y, cz + rz), (cx + rx, top_y, cz + rz), (cx + rx, top_y, cz - rz), (cx - rx, top_y, cz - rz)]
        peak_b = [(cx - rx, top_y - thick * 0.85, cz + rz), (cx + rx, top_y - thick * 0.85, cz + rz), (cx + rx, top_y - thick * 0.85, cz - rz), (cx - rx, top_y - thick * 0.85, cz - rz)]
        dirs = [(0, 0.6, 0.8), (0.8, 0.6, 0), (0, 0.6, -0.8), (-0.8, 0.6, 0)]
        fdirs = [(0, 0, 1), (1, 0, 0), (0, 0, -1), (-1, 0, 0)]
        for i in range(4):
            j = (i + 1) % 4
            self.add_quad_auto(mat_roof, outer[i], outer[j], peak_t[j], peak_t[i], dirs[i], uv_scale=2.4)
            self.add_quad_auto(mat_trim, under[i], under[j], outer[j], outer[i], fdirs[i], uv_scale=2.5)
            self.add_quad_auto(mat_trim, under[j], under[i], peak_b[i], peak_b[j], (0, -1, 0), uv_scale=2.5)
        self.add_quad_auto(mat_trim, peak_t[0], peak_t[1], peak_t[2], peak_t[3], (0, 1, 0), uv_scale=2.4)
        self.add_box(mat_trim, cx - rx - 0.15, cx + rx + 0.15, top_y - 0.05, top_y + 0.22, cz - rz - 0.14, cz + rz + 0.14)

    def add_gable_roof(
        self,
        mat_roof: str,
        mat_gable_wall: str,
        mat_trim: str,
        cx: float,
        cz: float,
        w: float,
        d: float,
        y_base: float,
        h_roof: float,
        axis: str = "x",
        overhang: float = 0.68,
        thick: float = 0.42,
    ) -> None:
        hw, hd = w * 0.5, d * 0.5
        if axis == "x":
            x0, x1 = cx - hw - overhang, cx + hw + overhang
            z0, z1 = cz - hd - overhang, cz + hd + overhang
            top_y = y_base + h_roof
            for sgn, z_eave, n_up in [(1, z1, (0, 0.7, 0.7)), (-1, z0, (0, 0.7, -0.7))]:
                p0, p1, p2, p3 = (x0, y_base + thick, z_eave), (x1, y_base + thick, z_eave), (x1, top_y, cz), (x0, top_y, cz)
                b0, b1, b2, b3 = (x0, y_base, z_eave), (x1, y_base, z_eave), (x1, top_y - thick, cz), (x0, top_y - thick, cz)
                self.add_quad_auto(mat_roof, p0, p1, p2, p3, n_up, uv_scale=2.4)
                self.add_quad_auto(mat_trim, b1, b0, b3, b2, (0, -0.7, -sgn * 0.7), uv_scale=2.4)
                self.add_quad_auto(mat_trim, b0, b1, p1, p0, (0, 0, sgn), uv_scale=2.4)
                self.add_quad_auto(mat_trim, b0, p0, p3, b3, (-1, 0, 0), uv_scale=2.4)
                self.add_quad_auto(mat_trim, p1, b1, b2, p2, (1, 0, 0), uv_scale=2.4)
            for sgn, x_wall in [(-1, cx - hw), (1, cx + hw)]:
                self.add_tri_auto(mat_gable_wall, (x_wall, y_base, cz - hd), (x_wall, y_base, cz + hd), (x_wall, top_y - thick * 0.5, cz), (sgn, 0, 0))
        else:
            x0, x1 = cx - hw - overhang, cx + hw + overhang
            z0, z1 = cz - hd - overhang, cz + hd + overhang
            top_y = y_base + h_roof
            for sgn, x_eave, n_up in [(1, x1, (0.7, 0.7, 0)), (-1, x0, (-0.7, 0.7, 0))]:
                p0, p1, p2, p3 = (x_eave, y_base + thick, z0), (x_eave, y_base + thick, z1), (cx, top_y, z1), (cx, top_y, z0)
                b0, b1, b2, b3 = (x_eave, y_base, z0), (x_eave, y_base, z1), (cx, top_y - thick, z1), (cx, top_y - thick, z0)
                self.add_quad_auto(mat_roof, p0, p1, p2, p3, n_up, uv_scale=2.4)
                self.add_quad_auto(mat_trim, b1, b0, b3, b2, (-sgn * 0.7, -0.7, 0), uv_scale=2.4)
                self.add_quad_auto(mat_trim, b0, b1, p1, p0, (sgn, 0, 0), uv_scale=2.4)
                self.add_quad_auto(mat_trim, b0, p0, p3, b3, (0, 0, -1), uv_scale=2.4)
                self.add_quad_auto(mat_trim, p1, b1, b2, p2, (0, 0, 1), uv_scale=2.4)
            for sgn, z_wall in [(-1, cz - hd), (1, cz + hd)]:
                self.add_tri_auto(mat_gable_wall, (cx - hw, y_base, z_wall), (cx + hw, y_base, z_wall), (cx, top_y - thick * 0.5, z_wall), (0, 0, sgn))

    def add_mansard_roof(
        self,
        mat_slate: str,
        mat_trim: str,
        cx: float,
        cz: float,
        w: float,
        d: float,
        y_base: float,
        h_mansard: float = 3.2,
        inset: float = 1.8,
        overhang: float = 0.45,
    ) -> None:
        rw, rd = w * 0.5 + overhang, d * 0.5 + overhang
        tw, td = max(1.2, rw - inset), max(1.2, rd - inset)
        y_mid, y_top = y_base + h_mansard * 0.78, y_base + h_mansard
        bot = [(cx - rw, y_base, cz + rd), (cx + rw, y_base, cz + rd), (cx + rw, y_base, cz - rd), (cx - rw, y_base, cz - rd)]
        mid = [(cx - tw, y_mid, cz + td), (cx + tw, y_mid, cz + td), (cx + tw, y_mid, cz - td), (cx - tw, y_mid, cz - td)]
        dirs = [(0, 0.3, 1), (1, 0.3, 0), (0, 0.3, -1), (-1, 0.3, 0)]
        for i in range(4):
            j = (i + 1) % 4
            self.add_quad_auto(mat_slate, bot[i], bot[j], mid[j], mid[i], dirs[i], uv_scale=2.2)
            self.add_quad_auto(mat_trim, bot[j], bot[i], (bot[i][0], y_base - 0.18, bot[i][2]), (bot[j][0], y_base - 0.18, bot[j][2]), (0, -1, 0))
        self.add_box(mat_trim, cx - tw - 0.16, cx + tw + 0.16, y_mid - 0.08, y_mid + 0.14, cz - td - 0.16, cz + td + 0.16)
        top_pt = [(cx - tw * 0.65, y_top, cz + td * 0.65), (cx + tw * 0.65, y_top, cz + td * 0.65), (cx + tw * 0.65, y_top, cz - td * 0.65), (cx - tw * 0.65, y_top, cz - td * 0.65)]
        for i in range(4):
            j = (i + 1) % 4
            self.add_quad_auto(mat_slate, mid[i], mid[j], top_pt[j], top_pt[i], (0, 1, 0), uv_scale=2.4)
        self.add_quad_auto(mat_trim, top_pt[0], top_pt[1], top_pt[2], top_pt[3], (0, 1, 0), uv_scale=2.4)

    def add_dormer(
        self,
        mat_wall: str,
        mat_roof: str,
        mat_trim: str,
        cx: float,
        cy: float,
        cz: float,
        facing: str,
        w: float = 1.35,
        h: float = 1.55,
        proj: float = 1.3,
        lit: bool = True,
    ) -> None:
        mat_glass = "warm_window_2700k" if lit else "glass_reflective"
        hw = w * 0.5
        if facing in ("+z", "-z"):
            sgn = 1.0 if facing == "+z" else -1.0
            z_front, z_back = cz + sgn * proj * 0.5, cz - sgn * proj * 0.5
            z0, z1 = min(z_front, z_back), max(z_front, z_back)
            self.add_box(mat_wall, cx - hw, cx + hw, cy, cy + h, z0, z1, skip_bottom=True)
            zf_g = z_front + sgn * 0.02
            self.add_quad_auto(
                mat_glass,
                (cx - hw * 0.62, cy + 0.22, zf_g) if sgn > 0 else (cx + hw * 0.62, cy + 0.22, zf_g),
                (cx + hw * 0.62, cy + 0.22, zf_g) if sgn > 0 else (cx - hw * 0.62, cy + 0.22, zf_g),
                (cx + hw * 0.62, cy + h - 0.20, zf_g) if sgn > 0 else (cx - hw * 0.62, cy + h - 0.20, zf_g),
                (cx - hw * 0.62, cy + h - 0.20, zf_g) if sgn > 0 else (cx + hw * 0.62, cy + h - 0.20, zf_g),
                (0, 0, sgn),
            )
            self.add_gable_roof(mat_roof, mat_wall, mat_trim, cx, cz, w + 0.15, proj + 0.2, cy + h, 0.65, axis="z", overhang=0.12, thick=0.14)
        else:
            sgn = 1.0 if facing == "+x" else -1.0
            x_front, x_back = cx + sgn * proj * 0.5, cx - sgn * proj * 0.5
            x0, x1 = min(x_front, x_back), max(x_front, x_back)
            self.add_box(mat_wall, x0, x1, cy, cy + h, cz - hw, cz + hw, skip_bottom=True)
            xf_g = x_front + sgn * 0.02
            self.add_quad_auto(
                mat_glass,
                (xf_g, cy + 0.22, cz + hw * 0.62) if sgn > 0 else (xf_g, cy + 0.22, cz - hw * 0.62),
                (xf_g, cy + 0.22, cz - hw * 0.62) if sgn > 0 else (xf_g, cy + 0.22, cz + hw * 0.62),
                (xf_g, cy + h - 0.20, cz - hw * 0.62) if sgn > 0 else (xf_g, cy + h - 0.20, cz + hw * 0.62),
                (xf_g, cy + h - 0.20, cz + hw * 0.62) if sgn > 0 else (xf_g, cy + h - 0.20, cz - hw * 0.62),
                (sgn, 0, 0),
            )
            self.add_gable_roof(mat_roof, mat_wall, mat_trim, cx, cz, proj + 0.2, w + 0.15, cy + h, 0.65, axis="x", overhang=0.12, thick=0.14)

    def add_chimney(self, cx: float, cz: float, y0: float, y1: float, w: float = 0.85, d: float = 0.85) -> None:
        self.add_box("clay_brick_chimney", cx - w * 0.5, cx + w * 0.5, y0, y1, cz - d * 0.5, cz + d * 0.5)
        self.add_box("cornice_stone", cx - w * 0.62, cx + w * 0.62, y1, y1 + 0.18, cz - d * 0.62, cz + d * 0.62)
        self.add_box("clay_brick_chimney", cx - w * 0.28, cx + w * 0.28, y1 + 0.18, y1 + 0.42, cz - d * 0.28, cz + d * 0.28)

    def add_balcony_3d(
        self,
        cx: float,
        y_floor: float,
        cz: float,
        bw: float,
        depth: float = 0.85,
        facing: str = "+z",
        with_flower_pot: bool = False,
        mat_slab: str = "cornice_stone",
        mat_iron: str = "wrought_iron_balconies_3d",
        baluster_step: float = 0.72,
    ) -> None:
        rail_h = 0.92
        hw = bw * 0.5
        if facing in ("+z", "-z"):
            sgn = 1.0 if facing == "+z" else -1.0
            back_face = {"-z"} if sgn > 0 else {"+z"}
            z0 = cz if sgn > 0 else cz - depth
            z1 = cz + depth if sgn > 0 else cz
            z_edge = z1 if sgn > 0 else z0
            self.add_box(mat_slab, cx - hw, cx + hw, y_floor - 0.16, y_floor + 0.04, z0, z1, skip_bottom=False, skip_faces=back_face)
            for bx in (cx - hw * 0.72, cx + hw * 0.72):
                self.add_box(mat_slab, bx - 0.10, bx + 0.10, y_floor - 0.44, y_floor - 0.16, min(cz, cz + sgn * depth * 0.76), max(cz, cz + sgn * depth * 0.76), skip_top=True, skip_bottom=False, skip_faces=back_face)
            self.add_box(mat_iron, cx - hw, cx + hw, y_floor + rail_h - 0.05, y_floor + rail_h, z_edge - 0.03, z_edge + 0.03, skip_bottom=False)
            self.add_box(mat_iron, cx - hw, cx + hw, y_floor + 0.08, y_floor + 0.12, z_edge - 0.02, z_edge + 0.02, skip_bottom=False)
            for sx in (cx - hw + 0.02, cx + hw - 0.02):
                self.add_box(mat_iron, sx - 0.025, sx + 0.025, y_floor + rail_h - 0.05, y_floor + rail_h, z0, z1, skip_faces=back_face)
                self.add_box(mat_iron, sx - 0.025, sx + 0.025, y_floor + 0.04, y_floor + rail_h, z_edge - 0.03, z_edge + 0.03, skip_top=True)
            n_bars = max(3, int(bw / baluster_step))
            for k in range(1, n_bars):
                bx = (cx - hw) + bw * (k / n_bars)
                self.add_box(mat_iron, bx - 0.02, bx + 0.02, y_floor + 0.04, y_floor + rail_h - 0.04, z_edge - 0.02, z_edge + 0.02, skip_top=True)
            if with_flower_pot:
                self.add_box("clay_brick_chimney", cx - bw * 0.20, cx + bw * 0.20, y_floor + 0.04, y_floor + 0.24, z_edge - 0.18, z_edge - 0.03)
                self.add_sphere_cluster("hydrangea_bloom", cx, y_floor + 0.34, z_edge - 0.10, bw * 0.18, 0.14, 0.13, rings=3, segs=4)
        else:
            sgn = 1.0 if facing == "+x" else -1.0
            back_face = {"-x"} if sgn > 0 else {"+x"}
            x0 = cx if sgn > 0 else cx - depth
            x1 = cx + depth if sgn > 0 else cx
            x_edge = x1 if sgn > 0 else x0
            self.add_box(mat_slab, x0, x1, y_floor - 0.16, y_floor + 0.04, cz - hw, cz + hw, skip_bottom=False, skip_faces=back_face)
            for bz in (cz - hw * 0.72, cz + hw * 0.72):
                self.add_box(mat_slab, min(cx, cx + sgn * depth * 0.76), max(cx, cx + sgn * depth * 0.76), y_floor - 0.44, y_floor - 0.16, bz - 0.10, bz + 0.10, skip_top=True, skip_bottom=False, skip_faces=back_face)
            self.add_box(mat_iron, x_edge - 0.03, x_edge + 0.03, y_floor + rail_h - 0.05, y_floor + rail_h, cz - hw, cz + hw, skip_bottom=False)
            self.add_box(mat_iron, x_edge - 0.02, x_edge + 0.02, y_floor + 0.08, y_floor + 0.12, cz - hw, cz + hw, skip_bottom=False)
            for sz in (cz - hw + 0.02, cz + hw - 0.02):
                self.add_box(mat_iron, x0, x1, y_floor + rail_h - 0.05, y_floor + rail_h, sz - 0.025, sz + 0.025, skip_faces=back_face)
                self.add_box(mat_iron, x_edge - 0.03, x_edge + 0.03, y_floor + 0.04, y_floor + rail_h, sz - 0.025, sz + 0.025, skip_top=True)
            n_bars = max(3, int(bw / baluster_step))
            for k in range(1, n_bars):
                bz = (cz - hw) + bw * (k / n_bars)
                self.add_box(mat_iron, x_edge - 0.02, x_edge + 0.02, y_floor + 0.04, y_floor + rail_h - 0.04, bz - 0.02, bz + 0.02, skip_top=True)
            if with_flower_pot:
                self.add_box("clay_brick_chimney", x_edge - 0.18, x_edge - 0.03, y_floor + 0.04, y_floor + 0.24, cz - bw * 0.20, cz + bw * 0.20)
                self.add_sphere_cluster("hydrangea_bloom", x_edge - 0.10, y_floor + 0.34, cz, 0.13, 0.14, bw * 0.18, rings=3, segs=4)

    def add_facade_grid_box(
        self,
        mat_wall: str,
        mat_trim: str,
        mat_shutter: str,
        cx: float,
        cz: float,
        w: float,
        d: float,
        y_base: float,
        floor_heights: list[float],
        bay_w_target: float = 5.4,
        recess_m: float = 0.22,
        with_shutters: bool = True,
        with_pilasters: bool = True,
        lit_ratio: float = 0.58,
        balcony_floors: set[int] | None = None,
        balcony_sides: set[str] | None = None,
        balcony_flower: bool = False,
        skip_sides: set[str] | None = None,
        max_bays: int = 7,
    ) -> None:
        total_h = sum(floor_heights)
        hw, hd = w * 0.5, d * 0.5
        skip_sides = skip_sides or set()
        balcony_floors = balcony_floors or set()
        balcony_sides = balcony_sides or {"+z"}

        # Lõi đặc kín lùi 0.22m
        self.add_box(
            mat_wall,
            cx - hw + recess_m, cx + hw - recess_m,
            y_base, y_base + total_h,
            cz - hd + recess_m, cz + hd - recess_m,
            skip_bottom=True,
        )
        cw = max(0.55, recess_m + 0.30)
        for sx in (-1, 1):
            for sz in (-1, 1):
                x0 = cx + sx * hw - (cw if sx > 0 else 0.0)
                x1 = cx + sx * hw + (0.0 if sx > 0 else cw)
                z0 = cz + sz * hd - (cw if sz > 0 else 0.0)
                z1 = cz + sz * hd + (0.0 if sz > 0 else cw)
                self.add_box(mat_wall, x0, x1, y_base, y_base + total_h, z0, z1, skip_bottom=True)

        # Gờ phào phân tầng & diềm mái
        y_cur = y_base
        for fi, fh in enumerate(floor_heights):
            if fi > 0:
                self.add_box(mat_trim, cx - hw - 0.12, cx + hw + 0.12, y_cur - 0.10, y_cur + 0.08, cz - hd - 0.12, cz + hd + 0.12)
            y_cur += fh
        self.add_box(mat_trim, cx - hw - 0.18, cx + hw + 0.18, y_base + total_h - 0.22, y_base + total_h + 0.04, cz - hd - 0.18, cz + hd + 0.18)

        sides = [
            ("+z", w - 2.0 * cw, cz + hd, 1.0, "z", {"-z"}),
            ("-z", w - 2.0 * cw, cz - hd, -1.0, "z", {"+z"}),
            ("+x", d - 2.0 * cw, cx + hw, 1.0, "x", {"-x"}),
            ("-x", d - 2.0 * cw, cx - hw, -1.0, "x", {"+x"}),
        ]

        for side_name, span, face_coord, sgn, axis, back_sf in sides:
            if span < 1.2:
                continue
            if side_name in skip_sides:
                if axis == "z":
                    z0, z1 = (face_coord - recess_m, face_coord) if sgn > 0 else (face_coord, face_coord + recess_m)
                    self.add_box(mat_wall, cx - hw + cw, cx + hw - cw, y_base, y_base + total_h, z0, z1, skip_faces=back_sf)
                else:
                    x0, x1 = (face_coord - recess_m, face_coord) if sgn > 0 else (face_coord, face_coord + recess_m)
                    self.add_box(mat_wall, x0, x1, y_base, y_base + total_h, cz - hd + cw, cz + hd - cw, skip_faces=back_sf)
                continue

            n_bays = max(1, min(max_bays, int(round(span / bay_w_target))))
            bay_w = span / n_bays
            win_w = min(bay_w * 0.54, 2.15)
            pier_half = (bay_w - win_w) * 0.5

            y_cur = y_base
            for fi, fh in enumerate(floor_heights):
                sill_h = 0.85 if fi > 0 else 0.78
                head_h = 0.55 if fh >= 3.2 else 0.42
                win_h = max(1.1, fh - sill_h - head_h)
                y_sill = y_cur + sill_h
                y_head = y_sill + win_h

                u_min = (cx if axis == "z" else cz) - span * 0.5
                u_max = u_min + span
                if axis == "z":
                    z0, z1 = (face_coord - recess_m, face_coord) if sgn > 0 else (face_coord, face_coord + recess_m)
                    self.add_box(mat_wall, u_min, u_max, y_cur, y_sill, z0, z1, skip_bottom=True, skip_faces=back_sf)
                    self.add_box(mat_wall, u_min, u_max, y_head, y_cur + fh, z0, z1, skip_bottom=False, skip_top=True, skip_faces=back_sf)
                    # Gờ bậu đá & lanh-tô chạy liền theo tầng (tiết kiệm 80% tris so với từng ô rời mà sắc nét hơn!)
                    z_s0, z_s1 = (face_coord - 0.01, face_coord + 0.09) if sgn > 0 else (face_coord - 0.09, face_coord + 0.01)
                    self.add_box(mat_trim, u_min, u_max, y_sill - 0.09, y_sill + 0.01, z_s0, z_s1, skip_bottom=False, skip_faces=back_sf)
                else:
                    x0, x1 = (face_coord - recess_m, face_coord) if sgn > 0 else (face_coord, face_coord + recess_m)
                    self.add_box(mat_wall, x0, x1, y_cur, y_sill, u_min, u_max, skip_bottom=True, skip_faces=back_sf)
                    self.add_box(mat_wall, x0, x1, y_head, y_cur + fh, u_min, u_max, skip_bottom=False, skip_top=True, skip_faces=back_sf)
                    x_s0, x_s1 = (face_coord - 0.01, face_coord + 0.09) if sgn > 0 else (face_coord - 0.09, face_coord + 0.01)
                    self.add_box(mat_trim, x_s0, x_s1, y_sill - 0.09, y_sill + 0.01, u_min, u_max, skip_bottom=False, skip_faces=back_sf)

                for bi in range(n_bays):
                    u_bay_0 = u_min + bi * bay_w
                    u_bay_1 = u_bay_0 + bay_w
                    u_win_0 = u_bay_0 + pier_half
                    u_win_1 = u_bay_1 - pier_half
                    u_mid = 0.5 * (u_bay_0 + u_bay_1)

                    if axis == "z":
                        self.add_box(mat_wall, u_bay_0, u_win_0, y_sill, y_head, z0, z1, skip_bottom=True, skip_top=True, skip_faces=back_sf)
                        self.add_box(mat_wall, u_win_1, u_bay_1, y_sill, y_head, z0, z1, skip_bottom=True, skip_top=True, skip_faces=back_sf)
                        if with_pilasters and bi > 0 and n_bays >= 3 and (bi % 2 == 0):
                            self.add_box(mat_trim, u_bay_0 - 0.14, u_bay_0 + 0.14, y_cur, y_cur + fh, face_coord if sgn > 0 else face_coord - 0.08, face_coord + 0.08 if sgn > 0 else face_coord, skip_faces=back_sf)
                        z_gl = face_coord - sgn * (recess_m - 0.025)
                        mat_gl = "warm_window_2700k" if self.rng.random() < lit_ratio else "glass_reflective"
                        self.add_quad_auto(
                            mat_gl,
                            (u_win_0, y_sill, z_gl) if sgn > 0 else (u_win_1, y_sill, z_gl),
                            (u_win_1, y_sill, z_gl) if sgn > 0 else (u_win_0, y_sill, z_gl),
                            (u_win_1, y_head, z_gl) if sgn > 0 else (u_win_0, y_head, z_gl),
                            (u_win_0, y_head, z_gl) if sgn > 0 else (u_win_1, y_head, z_gl),
                            (0, 0, sgn),
                            uv_scale=1.6,
                        )
                        z_m0, z_m1 = (z_gl, z_gl + 0.04) if sgn > 0 else (z_gl - 0.04, z_gl)
                        self.add_box("window_recess", u_mid - 0.03, u_mid + 0.03, y_sill + 0.02, y_head - 0.02, z_m0, z_m1, skip_bottom=True, skip_top=True, skip_faces=back_sf)
                        # Gờ lanh-tô trên cửa
                        self.add_box(mat_trim, u_win_0 - 0.08, u_win_1 + 0.08, y_head, y_head + 0.10, z_s0, z_s1, skip_bottom=False, skip_faces=back_sf)
                        if with_shutters and pier_half >= 0.38:
                            sh_w = min(win_w * 0.34, pier_half - 0.06)
                            z_sh0, z_sh1 = (face_coord, face_coord + 0.05) if sgn > 0 else (face_coord - 0.05, face_coord)
                            self.add_box(mat_shutter, u_win_0 - sh_w - 0.02, u_win_0 - 0.02, y_sill + 0.04, y_head - 0.04, z_sh0, z_sh1, skip_bottom=True, skip_faces=back_sf)
                            self.add_box(mat_shutter, u_win_1 + 0.02, u_win_1 + sh_w + 0.02, y_sill + 0.04, y_head - 0.04, z_sh0, z_sh1, skip_bottom=True, skip_faces=back_sf)
                        if fi in balcony_floors and side_name in balcony_sides and (bi % 2 == 0):
                            self.add_balcony_3d(u_mid, y_cur + 0.12, face_coord, min(bay_w * 0.68, win_w + 0.60), 0.85, side_name, with_flower_pot=balcony_flower)
                    else:
                        self.add_box(mat_wall, x0, x1, y_sill, y_head, u_bay_0, u_win_0, skip_bottom=True, skip_top=True, skip_faces=back_sf)
                        self.add_box(mat_wall, x0, x1, y_sill, y_head, u_win_1, u_bay_1, skip_bottom=True, skip_top=True, skip_faces=back_sf)
                        if with_pilasters and bi > 0 and n_bays >= 3 and (bi % 2 == 0):
                            self.add_box(mat_trim, face_coord if sgn > 0 else face_coord - 0.08, face_coord + 0.08 if sgn > 0 else face_coord, y_cur, y_cur + fh, u_bay_0 - 0.14, u_bay_0 + 0.14, skip_faces=back_sf)
                        x_gl = face_coord - sgn * (recess_m - 0.025)
                        mat_gl = "warm_window_2700k" if self.rng.random() < lit_ratio else "glass_reflective"
                        self.add_quad_auto(
                            mat_gl,
                            (x_gl, y_sill, u_win_1) if sgn > 0 else (x_gl, y_sill, u_win_0),
                            (x_gl, y_sill, u_win_0) if sgn > 0 else (x_gl, y_sill, u_win_1),
                            (x_gl, y_head, u_win_0) if sgn > 0 else (x_gl, y_head, u_win_1),
                            (x_gl, y_head, u_win_1) if sgn > 0 else (x_gl, y_head, u_win_0),
                            (sgn, 0, 0),
                            uv_scale=1.6,
                        )
                        x_m0, x_m1 = (x_gl, x_gl + 0.04) if sgn > 0 else (x_gl - 0.04, x_gl)
                        self.add_box("window_recess", x_m0, x_m1, y_sill + 0.02, y_head - 0.02, u_mid - 0.03, u_mid + 0.03, skip_bottom=True, skip_top=True, skip_faces=back_sf)
                        self.add_box(mat_trim, x_s0, x_s1, y_head, y_head + 0.10, u_win_0 - 0.08, u_win_1 + 0.08, skip_bottom=False, skip_faces=back_sf)
                        if with_shutters and pier_half >= 0.38:
                            sh_w = min(win_w * 0.34, pier_half - 0.06)
                            x_sh0, x_sh1 = (face_coord, face_coord + 0.05) if sgn > 0 else (face_coord - 0.05, face_coord)
                            self.add_box(mat_shutter, x_sh0, x_sh1, y_sill + 0.04, y_head - 0.04, u_win_0 - sh_w - 0.02, u_win_0 - 0.02, skip_bottom=True, skip_faces=back_sf)
                            self.add_box(mat_shutter, x_sh0, x_sh1, y_sill + 0.04, y_head - 0.04, u_win_1 + 0.02, u_win_1 + sh_w + 0.02, skip_bottom=True, skip_faces=back_sf)
                        if fi in balcony_floors and side_name in balcony_sides and (bi % 2 == 0):
                            self.add_balcony_3d(face_coord, y_cur + 0.12, u_mid, min(bay_w * 0.68, win_w + 0.60), 0.85, side_name, with_flower_pot=balcony_flower)

                y_cur += fh

    def add_porte_cochere(
        self,
        cx: float,
        z_wall: float,
        y_ground: float,
        w: float = 8.4,
        depth: float = 3.6,
        h: float = 4.2,
        mat_wall: str = "stucco_facade",
        mat_trim: str = "cornice_stone",
        facing_sgn: float = 1.0,
    ) -> None:
        z_out = z_wall + facing_sgn * depth
        z0, z1 = min(z_wall, z_out), max(z_wall, z_out)
        hw = w * 0.5
        self.add_box("granite_foundation", cx - hw - 0.6, cx + hw + 0.6, -3.5, y_ground - 0.32, z0 - 0.6, z1 + 0.6)
        self.add_box("granite_foundation", cx - hw - 0.25, cx + hw + 0.25, y_ground - 0.32, y_ground - 0.16, z0 - 0.3, z1 + 0.3)
        self.add_box("granite_foundation", cx - hw, cx + hw, y_ground - 0.16, y_ground, z0, z1)
        z_col = z_out - facing_sgn * 0.55
        for sx in (-1.0, 1.0):
            for dx in (-0.42, 0.42):
                px = cx + sx * (hw - 0.9) + dx
                self.add_box(mat_trim, px - 0.26, px + 0.26, y_ground, y_ground + 0.32, z_col - 0.26, z_col + 0.26)
                self.add_cylinder(mat_trim, px, z_col, y_ground + 0.32, y_ground + h - 0.52, 0.22, 0.19, segs=8)
                self.add_box(mat_trim, px - 0.28, px + 0.28, y_ground + h - 0.52, y_ground + h - 0.32, z_col - 0.28, z_col + 0.28)
        self.add_box(mat_wall, cx - hw - 0.15, cx + hw + 0.15, y_ground + h - 0.32, y_ground + h + 0.25, z0, z1 + (0.25 if facing_sgn > 0 else 0.0))
        self.add_box(mat_trim, cx - hw - 0.25, cx + hw + 0.25, y_ground + h + 0.18, y_ground + h + 0.35, z0 - 0.15, z1 + 0.15)
        self.add_box("window_recess", cx - 1.8, cx + 1.8, y_ground, y_ground + 3.2, z_wall - 0.25, z_wall + 0.25)
        self.add_box("warm_window_2700k", cx - 1.55, cx + 1.55, y_ground + 0.1, y_ground + 3.0, z_wall - 0.16, z_wall + 0.16)
        self.add_balcony_3d(cx, y_ground + h + 0.35, z_wall + facing_sgn * (depth * 0.5), w * 0.82, depth * 0.45, "+z" if facing_sgn > 0 else "-z", with_flower_pot=True)

    def pack_glb(self, out_path: pathlib.Path, generator: str = "Dalat3D-Hero-v2.9") -> dict[str, Any]:
        new_bin = bytearray()
        bvs: list[dict[str, Any]] = []
        accs: list[dict[str, Any]] = []
        materials: list[dict[str, Any]] = []
        prims: list[dict[str, Any]] = []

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

        for mat_key, data in self.buckets.items():
            if not data["pos"] or not data["idx"]:
                continue
            pos = np.nan_to_num(np.asarray(data["pos"], dtype="<f4"), nan=0.0, posinf=0.0, neginf=0.0)
            nrm = np.nan_to_num(np.asarray(data["norm"], dtype="<f4"), nan=0.0, posinf=0.0, neginf=0.0)
            uv = np.nan_to_num(np.asarray(data["uv"], dtype="<f4"), nan=0.0, posinf=0.0, neginf=0.0)
            if len(pos) <= 65535:
                idx = np.asarray(data["idx"], dtype="<u2")
                idx_ctype = 5123
            else:
                idx = np.asarray(data["idx"], dtype="<u4")
                idx_ctype = 5125

            spec = self.mat_overrides.get(mat_key) or DEFAULT_MAT_SPECS.get(mat_key, DEFAULT_MAT_SPECS["stucco_facade"])
            mat_obj: dict[str, Any] = {
                "name": mat_key,
                "pbrMetallicRoughness": {
                    "baseColorFactor": spec["baseColorFactor"],
                    "roughnessFactor": float(spec.get("roughnessFactor", 0.8)),
                    "metallicFactor": float(spec.get("metallicFactor", 0.05)),
                },
            }
            if "emissiveFactor" in spec:
                mat_obj["emissiveFactor"] = spec["emissiveFactor"]

            mat_idx = len(materials)
            materials.append(mat_obj)

            p_i = _add_buf(pos, 34962, "VEC3", 5126, with_bounds=True)
            n_i = _add_buf(nrm, 34962, "VEC3", 5126)
            u_i = _add_buf(uv, 34962, "VEC2", 5126)
            i_i = _add_buf(idx, 34963, "SCALAR", idx_ctype)
            prims.append({
                "attributes": {"POSITION": p_i, "NORMAL": n_i, "TEXCOORD_0": u_i},
                "indices": i_i,
                "material": mat_idx,
            })

        g_out = {
            "asset": {"version": "2.0", "generator": generator},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"name": out_path.stem, "mesh": 0}],
            "meshes": [{"name": out_path.stem, "primitives": prims}],
            "materials": materials,
            "buffers": [{"byteLength": len(new_bin)}],
            "bufferViews": bvs,
            "accessors": accs,
        }
        glb_toolkit.write_glb_raw(out_path, g_out, bytes(new_bin))
        return glb_toolkit.validate_glb_file(out_path)


def build_neoclassical_hotel(cfg: dict[str, Any]) -> ArchMeshBuilder:
    b = ArchMeshBuilder(seed=cfg["seed"])
    wall_mat = cfg.get("wall_mat", "stucco_facade")
    if "wall_rgba" in cfg:
        b.set_material_color(wall_mat, cfg["wall_rgba"], "stucco_facade")
    shutter_mat = cfg.get("shutter_mat", "wood_shutter")
    roof_style = cfg["roof"]
    shape = cfg["shape"]
    w, d = cfg["w"], cfg["d"]
    floors = cfg["floors"]
    y0 = 0.65

    plinth_pad = 1.4
    b.add_box("granite_foundation", -w * 0.5 - plinth_pad, w * 0.5 + plinth_pad, -3.5, y0, -d * 0.5 - plinth_pad, d * 0.5 + plinth_pad)
    b.add_box("cornice_stone", -w * 0.5 - 0.32, w * 0.5 + 0.32, y0 - 0.15, y0 + 0.08, -d * 0.5 - 0.32, d * 0.5 + 0.32)

    wings: list[tuple[float, float, float, float, set[str], set[str], int]] = []
    if shape == "U":
        main_d, wing_w, wing_d = d * 0.42, w * 0.28, d * 0.58
        wings.append((0.0, -d * 0.5 + main_d * 0.5, w, main_d, set(), {"+z", "-z"}, 0))
        wings.append((-w * 0.5 + wing_w * 0.5, d * 0.5 - wing_d * 0.5, wing_w, wing_d, {"-z"}, {"-x"}, 1))
        wings.append((w * 0.5 - wing_w * 0.5, d * 0.5 - wing_d * 0.5, wing_w, wing_d, {"-z"}, {"+x"}, 1))
        b.add_box("terracotta_courtyard_paver", -w * 0.44, w * 0.44, y0 - 0.04, y0 + 0.06, -d * 0.08, d * 0.50)
        porte_z, porte_dir = -d * 0.5, -1.0
    elif shape == "L":
        main_d, wing_w, wing_d = d * 0.52, w * 0.40, d * 0.48
        wings.append((0.0, -d * 0.5 + main_d * 0.5, w, main_d, set(), {"+z", "-z"}, 0))
        wings.append((-w * 0.5 + wing_w * 0.5, d * 0.5 - wing_d * 0.5, wing_w, wing_d, {"-z"}, {"+z", "-x"}, 1))
        porte_z, porte_dir = -d * 0.5, -1.0
    else:
        wings.append((0.0, 0.0, w, d, set(), {"+z", "-z"}, 0))
        porte_z, porte_dir = d * 0.5, 1.0

    bay_w = 6.8 if shape == "U" else (5.8 if shape == "L" else 4.8)
    max_b = 5 if shape == "U" else 6
    b_floors = {1, 2} if (shape == "I" and len(floors) >= 4) else {1}
    for cx, cz, ww, dd, skip_s, bal_s, fl_delta in wings:
        fls = floors[:-1] if (fl_delta > 0 and len(floors) >= 4) else floors
        h_sum = sum(fls)
        b.add_facade_grid_box(
            wall_mat, "cornice_stone", shutter_mat,
            cx, cz, ww, dd, y0, fls,
            bay_w_target=bay_w,
            with_shutters=(shape != "U" and fl_delta == 0),
            with_pilasters=True,
            lit_ratio=0.60,
            balcony_floors=b_floors,
            balcony_sides=bal_s,
            balcony_flower=True,
            skip_sides=skip_s,
            max_bays=max_b,
        )
        y_roof = y0 + h_sum
        if roof_style == "mansard":
            b.add_mansard_roof("mansard_slate", "cornice_stone", cx, cz, ww, dd, y_roof, h_mansard=3.2, inset=min(1.9, ww * 0.12, dd * 0.12))
            n_d = max(2, min(3, int(ww / 12.0)))
            for k in range(n_d):
                dx = -ww * 0.30 + (ww * 0.60) * (k / max(1, n_d - 1)) if n_d > 1 else 0.0
                b.add_dormer(wall_mat, "mansard_slate", "cornice_stone", cx + dx, y_roof + 0.35, cz + dd * 0.5 - 0.55, "+z", lit=(k % 2 == 0))
                if fl_delta == 0:
                    b.add_dormer(wall_mat, "mansard_slate", "cornice_stone", cx + dx, y_roof + 0.35, cz - dd * 0.5 + 0.55, "-z", lit=(k % 2 == 1))
            b.add_chimney(cx - ww * 0.28, cz, y_roof + 2.6, y_roof + 4.3)
            b.add_chimney(cx + ww * 0.28, cz, y_roof + 2.6, y_roof + 4.3)
        else:
            h_r = min(4.6, max(3.0, min(ww, dd) * 0.22))
            b.add_hip_roof("marseille_corrugated_roof_tiles", "cornice_stone", cx, cz, ww, dd, y_roof, h_r, overhang=0.72, thick=0.45)
            n_d = max(2, min(3, int(ww / 12.0)))
            for k in range(n_d):
                dx = -ww * 0.30 + (ww * 0.60) * (k / max(1, n_d - 1)) if n_d > 1 else 0.0
                b.add_dormer(wall_mat, "marseille_corrugated_roof_tiles", "cornice_stone", cx + dx, y_roof + 0.55, cz + dd * 0.5 - 1.3, "+z", w=1.25, h=1.35, lit=(k % 2 == 0))
            b.add_chimney(cx - ww * 0.24, cz, y_roof + h_r * 0.65, y_roof + h_r + 1.1)
            b.add_chimney(cx + ww * 0.24, cz, y_roof + h_r * 0.65, y_roof + h_r + 1.1)

    if cfg.get("castle_turret"):
        tx, tz = w * 0.44, -d * 0.44 if porte_dir < 0 else d * 0.44
        th = y0 + sum(floors) + 2.8
        b.add_cylinder(wall_mat, tx, tz, y0, th, 2.6, 2.6, segs=12)
        b.add_cylinder("cornice_stone", tx, tz, th - 0.2, th + 0.15, 2.85, 2.85, segs=12)
        b.add_cylinder("mansard_slate", tx, tz, th + 0.15, th + 5.6, 2.95, 0.08, segs=12)

    b.add_porte_cochere(0.0, porte_z, y0, w=min(9.0, w * 0.28), depth=3.4, h=min(4.2, floors[0] + 0.3), mat_wall=wall_mat, facing_sgn=porte_dir)
    return b


def build_school_or_hospital(cfg: dict[str, Any]) -> ArchMeshBuilder:
    b = ArchMeshBuilder(seed=cfg["seed"])
    is_featured_117 = cfg.get("featured_117", False)
    wall_mat = "stucco_facade_warm" if is_featured_117 else cfg.get("wall_mat", "stucco_facade")
    if "wall_rgba" in cfg:
        b.set_material_color(wall_mat, cfg["wall_rgba"], "stucco_facade")
    shutter_mat = "wood_shutter"
    w, d = cfg["w"], cfg["d"]
    floors = cfg["floors"]
    y0 = 0.75
    shape = cfg["shape"]
    bay_w = 6.8 if shape == "U" else 5.6

    b.add_box("granite_foundation", -w * 0.5 - 1.8, w * 0.5 + 1.8, -3.5, y0, -d * 0.5 - 1.8, d * 0.5 + 1.8)
    b.add_box("terracotta_courtyard_paver", -w * 0.44, w * 0.44, y0 - 0.02, y0 + 0.08, -d * 0.15, d * 0.5 + 1.2)

    main_d, wing_w, wing_d = d * 0.34, w * 0.26, d * 0.64
    cz_main = -d * 0.5 + main_d * 0.5
    b.add_facade_grid_box(
        wall_mat, "cornice_stone", shutter_mat,
        0.0, cz_main, w, main_d, y0, floors,
        bay_w_target=bay_w, with_shutters=True, with_pilasters=True,
        lit_ratio=0.52, balcony_floors=set(), skip_sides=set(), max_bays=6,
    )

    arc_z = cz_main + main_d * 0.5 + 1.3
    arc_span = w - 2 * wing_w - 0.6 if shape == "U" else w - wing_w - 1.0
    arc_cx = 0.0 if shape == "U" else wing_w * 0.5
    n_arc = max(4, min(6, int(arc_span / 4.8)))
    arc_bw = arc_span / n_arc
    y_cur = y0
    for fi, fh in enumerate(floors):
        b.add_box("cornice_stone", arc_cx - arc_span * 0.5, arc_cx + arc_span * 0.5, y_cur - 0.12, y_cur + 0.06, cz_main + main_d * 0.5, arc_z + 0.35)
        for ai in range(n_arc):
            ax = arc_cx - arc_span * 0.5 + (ai + 0.5) * arc_bw
            b.add_arch_opening(wall_mat, "cornice_stone", ax, arc_z, y_cur + 0.06, arc_bw, fh - 0.12, 0.42, axis="z", arch_segs=4)
            if fi >= 1:
                b.add_balcony_3d(ax, y_cur + 0.06, arc_z + 0.15, arc_bw * 0.90, 0.14, "+z", mat_slab="cornice_stone", mat_iron="cornice_stone", baluster_step=0.85)
        y_cur += fh

    b.add_hip_roof("marseille_corrugated_roof_tiles", "cornice_stone", 0.0, cz_main, w, main_d + 1.5, y0 + sum(floors), 3.8, overhang=0.72, thick=0.45)

    wing_specs = [(-w * 0.5 + wing_w * 0.5, d * 0.5 - wing_d * 0.5, "+x")]
    if shape == "U":
        wing_specs.append((w * 0.5 - wing_w * 0.5, d * 0.5 - wing_d * 0.5, "-x"))

    for wx, wz, inner_dir in wing_specs:
        b.add_facade_grid_box(
            wall_mat, "cornice_stone", shutter_mat,
            wx, wz, wing_w, wing_d, y0, floors,
            bay_w_target=bay_w, with_shutters=False, with_pilasters=True,
            lit_ratio=0.50, balcony_floors={1} if len(floors) >= 2 else set(),
            balcony_sides={inner_dir}, skip_sides={"-z"}, max_bays=4,
        )
        b.add_hip_roof("marseille_corrugated_roof_tiles", "cornice_stone", wx, wz, wing_w, wing_d, y0 + sum(floors), 3.2, overhang=0.70, thick=0.45)

    b.add_porte_cochere(0.0, cz_main - main_d * 0.5, y0, w=6.8, depth=2.8, h=3.6, mat_wall=wall_mat, facing_sgn=-1.0)
    flag_z = d * 0.34
    b.add_box("granite_foundation", -1.4, 1.4, y0, y0 + 0.55, flag_z - 1.4, flag_z + 1.4)
    b.add_cylinder("wrought_iron_balconies_3d", 0.0, flag_z, y0 + 0.55, y0 + 9.2, 0.11, 0.06, segs=8)
    b.add_box("glazed_crimson_roof", 0.08, 1.85, y0 + 7.9, y0 + 9.0, flag_z - 0.03, flag_z + 0.03)
    for bx in (-w * 0.18, w * 0.18):
        b.add_box("granite_foundation", bx - 2.4, bx + 2.4, y0, y0 + 0.36, flag_z - 1.2, flag_z + 1.2)
        b.add_sphere_cluster("foliage_canopy_park", bx, y0 + 0.55, flag_z, 2.0, 0.38, 0.9, rings=4, segs=7)
        for ox, mat_fl in [(-1.0, "hydrangea_bloom"), (0.0, "hydrangea_bloom_pink"), (1.0, "hydrangea_bloom")]:
            b.add_sphere_cluster(mat_fl, bx + ox, y0 + 0.85, flag_z, 0.45, 0.32, 0.42, rings=3, segs=5)

    if is_featured_117:
        b.add_box(wall_mat, -2.6, 2.6, y0 + sum(floors), y0 + sum(floors) + 3.4, cz_main - 1.8, cz_main + 1.8)
        b.add_hip_roof("marseille_corrugated_roof_tiles", "cornice_stone", 0.0, cz_main, 5.4, 4.0, y0 + sum(floors) + 3.4, 2.4, overhang=0.5, thick=0.35)
        b.add_cylinder("warm_window_2700k", 0.0, cz_main + 1.85, y0 + sum(floors) + 1.1, y0 + sum(floors) + 2.4, 0.75, 0.75, segs=12)
        b.add_cylinder("warm_window_2700k", 0.0, cz_main - 1.85, y0 + sum(floors) + 1.1, y0 + sum(floors) + 2.4, 0.75, 0.75, segs=12)
    return b


def build_church_or_convent(cfg: dict[str, Any]) -> ArchMeshBuilder:
    b = ArchMeshBuilder(seed=cfg["seed"])
    wall_mat = cfg.get("wall_mat", "stucco_facade_rose")
    if "wall_rgba" in cfg:
        b.set_material_color(wall_mat, cfg["wall_rgba"], "stucco_facade")
    w, d = cfg["w"], cfg["d"]
    is_cloister = cfg.get("cloister", False)
    y0 = 0.85

    b.add_box("granite_foundation", -w * 0.5 - 1.8, w * 0.5 + 1.8, -3.5, y0, -d * 0.5 - 1.8, d * 0.5 + 1.8)
    for i in range(3):
        yy0 = y0 - (3 - i) * 0.22
        b.add_box("granite_foundation", -5.2 - (2 - i) * 0.5, 5.2 + (2 - i) * 0.5, yy0, yy0 + 0.22, d * 0.5, d * 0.5 + 1.2 + (2 - i) * 0.5)

    nave_w = min(w * 0.44, 14.5)
    nave_d = d * 0.82
    nave_h = 10.4 if not is_cloister else 8.6
    b.add_facade_grid_box(
        wall_mat, "cornice_stone", "wood_shutter_brown",
        0.0, -d * 0.04, nave_w, nave_d, y0, [nave_h * 0.48, nave_h * 0.52],
        bay_w_target=4.2, with_shutters=False, with_pilasters=True, lit_ratio=0.72,
    )
    roof_mat = cfg.get("roof_mat", "marseille_corrugated_roof_tiles")
    b.add_gable_roof(roof_mat, wall_mat, "cornice_stone", 0.0, -d * 0.04, nave_w, nave_d, y0 + nave_h, 5.2, axis="z", overhang=0.65, thick=0.45)

    n_but = max(4, int(nave_d / 4.4))
    for k in range(n_but):
        bz = -d * 0.04 - nave_d * 0.42 + (nave_d * 0.84) * (k / max(1, n_but - 1))
        for sgn in (-1.0, 1.0):
            bx0 = sgn * (nave_w * 0.5)
            bx1 = bx0 + sgn * 1.15
            b.add_box("cornice_stone", min(bx0, bx1), max(bx0, bx1), y0, y0 + nave_h * 0.52, bz - 0.38, bz + 0.38)
            b.add_box("cornice_stone", min(bx0, bx0 + sgn * 0.72), max(bx0, bx0 + sgn * 0.72), y0 + nave_h * 0.52, y0 + nave_h * 0.88, bz - 0.30, bz + 0.30)

    if is_cloister:
        wing_w = (w - nave_w) * 0.48
        wing_d = d * 0.50
        for sgn in (-1.0, 1.0):
            wx = sgn * (nave_w * 0.5 + wing_w * 0.5 - 0.2)
            b.add_facade_grid_box(
                wall_mat, "cornice_stone", "wood_shutter_brown",
                wx, 0.0, wing_w, wing_d, y0, [3.8, 3.6],
                bay_w_target=4.8, with_shutters=True, with_pilasters=True, lit_ratio=0.55, max_bays=4,
            )
            b.add_hip_roof(roof_mat, "cornice_stone", wx, 0.0, wing_w, wing_d, y0 + 7.4, 3.0, overhang=0.65, thick=0.42)
    else:
        for sgn in (-1.0, 1.0):
            for ai in range(4):
                az = -9.5 + ai * 5.2
                b.add_arch_opening(wall_mat, "cornice_stone", sgn * (nave_w * 0.5 + 1.4), az, y0, 4.6, 4.5, 0.45, axis="x", arch_segs=5)
                b.add_hip_roof(roof_mat, "cornice_stone", sgn * (nave_w * 0.5 + 0.9), az, 1.8, 4.8, y0 + 4.5, 1.1, overhang=0.25, thick=0.25)
        for lx in (-7.5, 7.5):
            b.add_box("granite_foundation", lx - 2.0, lx + 2.0, y0 - 0.1, y0 + 0.35, d * 0.42 - 1.2, d * 0.42 + 1.2)
            b.add_sphere_cluster("foliage_canopy_park", lx, y0 + 0.65, d * 0.42, 1.6, 0.45, 0.9, rings=4, segs=7)
            b.add_sphere_cluster("hydrangea_bloom", lx, y0 + 1.0, d * 0.42, 0.8, 0.4, 0.6, rings=3, segs=6)

    tz = d * 0.40
    tw = 4.8
    th_1 = y0 + nave_h + 2.5
    th_2 = th_1 + 5.6
    b.add_facade_grid_box(wall_mat, "cornice_stone", "wood_shutter_brown", 0.0, tz, tw, tw, y0, [5.0, 4.8, 3.3], bay_w_target=3.5, with_shutters=False, lit_ratio=0.65)
    b.add_box(wall_mat, -tw * 0.44, tw * 0.44, th_1, th_2, tz - tw * 0.44, tz + tw * 0.44)
    b.add_box("cornice_stone", -tw * 0.52, tw * 0.52, th_1 - 0.15, th_1 + 0.15, tz - tw * 0.52, tz + tw * 0.52)
    b.add_box("cornice_stone", -tw * 0.52, tw * 0.52, th_2 - 0.15, th_2 + 0.15, tz - tw * 0.52, tz + tw * 0.52)
    for d_off in (-1.0, 1.0):
        b.add_box("wood_shutter_brown", -1.1, 1.1, th_1 + 0.8, th_2 - 0.7, tz + d_off * (tw * 0.45) - 0.08, tz + d_off * (tw * 0.45) + 0.08)
        b.add_box("wood_shutter_brown", d_off * (tw * 0.45) - 0.08, d_off * (tw * 0.45) + 0.08, th_1 + 0.8, th_2 - 0.7, tz - 1.1, tz + 1.1)
    b.add_cylinder("mansard_slate", 0.0, tz, th_2 + 0.15, th_2 + 8.8, tw * 0.52, 0.10, segs=4)
    b.add_box("gold_accent_stupa", -0.09, 0.09, th_2 + 8.6, th_2 + 11.2, tz - 0.09, tz + 0.09)
    b.add_box("gold_accent_stupa", -0.85, 0.85, th_2 + 10.1, th_2 + 10.32, tz - 0.08, tz + 0.08)

    rose_y = y0 + 7.2
    rose_z = tz + tw * 0.5 + 0.08
    b.add_cylinder("cornice_stone", 0.0, rose_z, rose_y - 1.4, rose_y + 1.4, 1.55, 1.55, segs=12)
    b.add_box("warm_window_2700k", -1.1, 1.1, rose_y - 1.1, rose_y + 1.1, rose_z + 0.02, rose_z + 0.12)
    return b


def build_pagoda_temple(cfg: dict[str, Any]) -> ArchMeshBuilder:
    b = ArchMeshBuilder(seed=cfg["seed"])
    wall_mat = "stucco_facade_warm"
    roof_mat = cfg.get("roof_mat", "glazed_crimson_roof")
    w, d = cfg["w"], cfg["d"]
    y0 = 1.05

    b.add_box("granite_foundation", -w * 0.5 - 1.2, w * 0.5 + 1.2, -3.5, y0 - 0.4, -d * 0.5 - 1.2, d * 0.5 + 1.2)
    b.add_box("granite_foundation", -w * 0.46, w * 0.46, y0 - 0.4, y0, -d * 0.46, d * 0.46)
    b.add_box("terracotta_courtyard_paver", -w * 0.42, w * 0.42, y0, y0 + 0.08, -d * 0.42, d * 0.42)
    for si in range(4):
        yy = y0 - (4 - si) * 0.22
        b.add_box("granite_foundation", -3.8 - (3 - si) * 0.35, 3.8 + (3 - si) * 0.35, yy, yy + 0.22, d * 0.46, d * 0.46 + 0.7 + (3 - si) * 0.45)

    for sx in (-1.0, 1.0):
        b.add_balcony_3d(sx * w * 0.44, y0 + 0.06, 0.0, d * 0.76, 0.24, "+x" if sx > 0 else "-x", mat_slab="cornice_stone", mat_iron="cornice_stone", baluster_step=0.52)
    for bx in (-w * 0.26, w * 0.26):
        b.add_balcony_3d(bx, y0 + 0.06, d * 0.44, w * 0.30, 0.24, "+z", mat_slab="cornice_stone", mat_iron="cornice_stone", baluster_step=0.52)

    hw, hd = min(w * 0.56, 17.5) * 0.5, min(d * 0.48, 14.0) * 0.5
    cz_main = -d * 0.08
    h_floor = 4.6
    b.add_facade_grid_box(wall_mat, "cornice_stone", "wood_shutter_brown", 0.0, cz_main, hw * 2.0, hd * 2.0, y0 + 0.08, [h_floor], bay_w_target=3.4, with_shutters=True, lit_ratio=0.78)
    for px in (-hw - 1.1, -hw * 0.48, 0.0, hw * 0.48, hw + 1.1):
        for pz in (cz_main - hd - 1.1, cz_main + hd + 1.1):
            b.add_cylinder("glazed_crimson_roof", px, pz, y0 + 0.08, y0 + h_floor, 0.24, 0.22, segs=12)

    y_r1 = y0 + h_floor
    b.add_hip_roof(roof_mat, "gold_accent_stupa", 0.0, cz_main, hw * 2.0 + 2.8, hd * 2.0 + 2.8, y_r1, 2.8, overhang=0.95, thick=0.38, ridge_ratio=0.52)
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            ex, ez = sx * (hw + 2.35), cz_main + sz * (hd + 2.35)
            b.add_oriented_box("gold_accent_stupa", ex, y_r1 + 0.48, ez, 1.35, 0.32, 0.55, yaw_rad=math.atan2(sz, sx))
            b.add_oriented_box("gold_accent_stupa", ex + sx * 0.4, y_r1 + 0.72, ez + sz * 0.4, 0.65, 0.24, 0.35, yaw_rad=math.atan2(sz, sx))

    b.add_facade_grid_box(wall_mat, "gold_accent_stupa", "wood_shutter_brown", 0.0, cz_main, hw * 1.25, hd * 1.25, y_r1 + 1.8, [2.8], bay_w_target=2.8, with_shutters=False, lit_ratio=0.85)
    y_r2 = y_r1 + 4.6
    b.add_hip_roof(roof_mat, "gold_accent_stupa", 0.0, cz_main, hw * 1.25 + 1.8, hd * 1.25 + 1.8, y_r2, 2.6, overhang=0.85, thick=0.32)

    gz = d * 0.36
    for gx in (-3.8, -1.3, 1.3, 3.8):
        b.add_box(wall_mat, gx - 0.38, gx + 0.38, y0, y0 + 4.4, gz - 0.42, gz + 0.42)
        b.add_box("cornice_stone", gx - 0.48, gx + 0.48, y0, y0 + 0.45, gz - 0.52, gz + 0.52)
    b.add_hip_roof(roof_mat, "gold_accent_stupa", 0.0, gz, 8.8, 2.6, y0 + 4.4, 1.8, overhang=0.65, thick=0.3)
    b.add_hip_roof(roof_mat, "gold_accent_stupa", 0.0, gz, 4.6, 2.2, y0 + 5.8, 1.4, overhang=0.55, thick=0.25)

    for lx in (-5.8, 5.8):
        b.add_cylinder("granite_foundation", lx, gz - 3.2, y0, y0 + 2.2, 0.45, 0.28, segs=8)
        b.add_box("warm_window_2700k", lx - 0.32, lx + 0.32, y0 + 2.2, y0 + 2.85, gz - 3.52, gz - 2.88)
        b.add_cylinder(roof_mat, lx, gz - 3.2, y0 + 2.85, y0 + 3.45, 0.72, 0.08, segs=6)
        b.add_box("granite_foundation", lx - 1.8, lx + 1.8, y0, y0 + 0.36, gz - 6.8, gz - 4.6)
        b.add_sphere_cluster("foliage_canopy_park", lx, y0 + 0.55, gz - 5.7, 1.4, 0.35, 0.9, rings=4, segs=7)
        b.add_sphere_cluster("hydrangea_bloom_pink", lx, y0 + 0.85, gz - 5.7, 0.75, 0.35, 0.55, rings=4, segs=6)

    n_tiers = 7 if cfg.get("gold_stupa_7") else 4
    stupa_x = hw + 3.8 if cfg.get("gold_stupa_7") else hw + 3.2
    stupa_z = cz_main - 1.5
    stupa_mat = "gold_accent_stupa" if cfg.get("gold_stupa_7") else wall_mat
    sy = y0 + 0.08
    b.add_box("granite_foundation", stupa_x - 2.6, stupa_x + 2.6, y0, sy + 0.9, stupa_z - 2.6, stupa_z + 2.6)
    sy += 0.9
    for ti in range(n_tiers):
        scale = 1.0 - ti * 0.085
        tw = 3.2 * scale
        th = 2.05 * (0.95 ** ti)
        b.add_cylinder(stupa_mat, stupa_x, stupa_z, sy, sy + th, tw * 0.56, tw * 0.52, segs=12)
        b.add_box("warm_window_2700k", stupa_x - tw * 0.18, stupa_x + tw * 0.18, sy + 0.35, sy + th - 0.35, stupa_z - tw * 0.54, stupa_z + tw * 0.54)
        b.add_cylinder(roof_mat if not cfg.get("gold_stupa_7") else "gold_accent_stupa", stupa_x, stupa_z, sy + th, sy + th + 0.58, tw * 0.85, tw * 0.48, segs=12)
        sy += th + 0.42
    b.add_cylinder("gold_accent_stupa", stupa_x, stupa_z, sy, sy + 2.4, 0.35, 0.04, segs=10)
    return b


def build_yersin_park_monument(cfg: dict[str, Any]) -> ArchMeshBuilder:
    b = ArchMeshBuilder(seed=52)
    y0 = 0.45
    b.add_box("granite_foundation", -31.0, 31.0, -3.5, y0 - 0.15, -26.0, 26.0)
    b.add_box("lush_grass_park", -29.8, 29.8, y0 - 0.15, y0 - 0.02, -24.8, 24.8)
    b.add_cylinder("granite_foundation", 0.0, 0.0, y0 - 0.04, y0 + 0.08, 17.5, 17.5, segs=32)
    b.add_cylinder("terracotta_courtyard_paver", 0.0, 0.0, y0 + 0.04, y0 + 0.10, 12.2, 12.2, segs=32)
    b.add_box("granite_foundation", -3.2, 3.2, y0 - 0.03, y0 + 0.06, -26.0, 26.0)
    b.add_box("granite_foundation", -31.0, 31.0, y0 - 0.03, y0 + 0.06, -3.0, 3.0)

    b.add_cylinder("granite_foundation", 0.0, -1.5, y0 + 0.08, y0 + 0.45, 5.2, 4.9, segs=16)
    b.add_cylinder("granite_foundation", 0.0, -1.5, y0 + 0.45, y0 + 0.82, 4.2, 3.9, segs=16)
    b.add_cylinder("granite_foundation", 0.0, -1.5, y0 + 0.82, y0 + 1.18, 3.2, 3.0, segs=16)
    b.add_box("cornice_stone", -1.45, 1.45, y0 + 1.18, y0 + 3.65, -2.95, -0.05)
    b.add_box("bronze_patina", -1.1, 1.1, y0 + 2.0, y0 + 2.9, -0.08, 0.02)
    b.add_cylinder("bronze_patina", 0.0, -1.5, y0 + 3.65, y0 + 4.15, 0.95, 0.85, segs=16)
    b.add_cylinder("bronze_patina", 0.0, -1.5, y0 + 4.15, y0 + 6.45, 0.72, 0.56, segs=16)
    b.add_sphere_cluster("bronze_patina", 0.0, y0 + 6.35, -1.5, 0.78, 0.36, 0.48, rings=6, segs=12)
    b.add_sphere_cluster("bronze_patina", 0.0, y0 + 7.10, -1.5, 0.36, 0.44, 0.38, rings=6, segs=12)

    for lx in (-22.0, -11.0, 11.0, 22.0):
        b.add_balcony_3d(lx, y0 + 0.06, -24.8, 9.8, 0.25, "-z", mat_slab="granite_foundation", mat_iron="wrought_iron_balconies_3d", baluster_step=0.65)

    for gx, gz in [(-19.5, -14.5), (19.5, -14.5)]:
        b.add_cylinder("granite_foundation", gx, gz, y0 - 0.05, y0 + 0.36, 4.1, 3.9, segs=6)
        for k in range(6):
            ang = k * math.pi / 3.0
            cx_p, cz_p = gx + math.cos(ang) * 3.3, gz + math.sin(ang) * 3.3
            b.add_cylinder("wood_shutter_brown", cx_p, cz_p, y0 + 0.36, y0 + 3.45, 0.16, 0.14, segs=8)
        b.add_cylinder("marseille_corrugated_roof_tiles", gx, gz, y0 + 3.40, y0 + 5.65, 4.65, 0.18, segs=6)
        b.add_cylinder("gold_accent_stupa", gx, gz, y0 + 5.60, y0 + 6.35, 0.22, 0.04, segs=6)
        b.add_cylinder("wood_shutter_brown", gx, gz, y0 + 0.36, y0 + 0.82, 2.2, 2.2, segs=6)

    for ang_deg in (30, 60, 120, 150, 210, 240, 300, 330):
        ang = math.radians(ang_deg)
        bx, bz = math.cos(ang) * 14.5, math.sin(ang) * 14.5
        b.add_oriented_box("wood_shutter_brown", bx, y0 + 0.48, bz, 2.1, 0.12, 0.65, yaw_rad=-ang + math.pi * 0.5)
        b.add_oriented_box("wrought_iron_balconies_3d", bx - math.cos(ang) * 0.2, y0 + 0.82, bz - math.sin(ang) * 0.2, 2.1, 0.52, 0.08, yaw_rad=-ang + math.pi * 0.5)
    for lx, lz in [(-14, 3.6), (14, 3.6), (-14, -3.6), (14, -3.6), (-7, 3.6), (7, 3.6), (-3.8, 13.5), (3.8, 13.5), (-3.8, -13.5), (3.8, -13.5)]:
        b.add_cylinder("wrought_iron_balconies_3d", lx, lz, y0, y0 + 3.6, 0.16, 0.08, segs=8)
        b.add_sphere_cluster("warm_window_2700k", lx, y0 + 3.85, lz, 0.28, 0.32, 0.28, rings=4, segs=8)

    flower_beds = [
        (-18.5, 13.5, 5.2, 3.6), (18.5, 13.5, 5.2, 3.6),
        (-9.5, 18.0, 4.4, 2.8), (9.5, 18.0, 4.4, 2.8),
        (-22.0, -5.5, 4.0, 3.2), (22.0, -5.5, 4.0, 3.2),
        (-11.0, -18.5, 4.6, 2.8), (11.0, -18.5, 4.6, 2.8),
    ]
    for fx, fz, fw, fd in flower_beds:
        b.add_box("granite_foundation", fx - fw * 0.5, fx + fw * 0.5, y0 - 0.05, y0 + 0.32, fz - fd * 0.5, fz + fd * 0.5)
        b.add_sphere_cluster("foliage_canopy_park", fx, y0 + 0.52, fz, fw * 0.44, 0.42, fd * 0.44, rings=5, segs=10)
        for ox, oz, mfl in [
            (-fw * 0.22, -fd * 0.14, "hydrangea_bloom"),
            (fw * 0.22, -fd * 0.14, "hydrangea_bloom_pink"),
            (0.0, fd * 0.16, "hydrangea_bloom"),
            (-fw * 0.15, fd * 0.12, "hydrangea_bloom_pink"),
            (fw * 0.15, fd * 0.12, "hydrangea_bloom"),
        ]:
            b.add_sphere_cluster(mfl, fx + ox, y0 + 0.88, fz + oz, 0.62, 0.44, 0.58, rings=4, segs=7)

    for tx, tz in [(-24.5, -20.5), (24.5, -20.5), (-25.0, 19.5), (25.0, 19.5), (-26.0, 8.0), (26.0, 8.0)]:
        b.add_cylinder("wood_shutter_brown", tx, tz, y0, y0 + 3.4, 0.28, 0.20, segs=8)
        b.add_sphere_cluster("foliage_canopy_park", tx, y0 + 4.4, tz, 2.2, 1.7, 2.2, rings=5, segs=10)
        b.add_sphere_cluster("foliage_canopy_park", tx + 0.8, y0 + 5.2, tz - 0.5, 1.5, 1.2, 1.5, rings=5, segs=8)
        b.add_sphere_cluster("hydrangea_bloom_pink", tx - 0.6, y0 + 4.8, tz + 0.6, 1.3, 1.0, 1.3, rings=4, segs=8)

    return b


HERO_CONFIGS: dict[str, dict[str, Any]] = {
    "ultra_lm_64":  {"kind": "hotel", "seed": 64,  "shape": "U", "roof": "mansard",   "w": 56.0, "d": 32.0, "floors": [4.2, 3.6, 3.5], "wall_rgba": [0.96, 0.94, 0.89, 1.0]},
    "ultra_lm_96":  {"kind": "hotel", "seed": 96,  "shape": "L", "roof": "mansard",   "w": 46.0, "d": 30.0, "floors": [4.0, 3.5, 3.5], "wall_rgba": [0.94, 0.88, 0.72, 1.0], "castle_turret": True},
    "ultra_lm_108": {"kind": "hotel", "seed": 108, "shape": "U", "roof": "marseille", "w": 52.0, "d": 32.0, "floors": [4.2, 3.6, 3.5, 3.4], "wall_rgba": [0.95, 0.92, 0.84, 1.0]},
    "ultra_lm_116": {"kind": "hotel", "seed": 116, "shape": "U", "roof": "mansard",   "w": 58.0, "d": 35.0, "floors": [4.3, 3.6, 3.6, 3.5], "wall_rgba": [0.96, 0.95, 0.91, 1.0]},
    "ultra_lm_120": {"kind": "hotel", "seed": 120, "shape": "L", "roof": "mansard",   "w": 48.0, "d": 32.0, "floors": [4.2, 3.5, 3.5], "wall_rgba": [0.92, 0.89, 0.83, 1.0]},
    "ultra_lm_128": {"kind": "hotel", "seed": 128, "shape": "L", "roof": "mansard",   "w": 34.0, "d": 24.0, "floors": [4.0, 3.4, 3.4, 3.4], "wall_rgba": [0.95, 0.92, 0.85, 1.0]},
    "ultra_lm_132": {"kind": "hotel", "seed": 132, "shape": "U", "roof": "marseille", "w": 42.0, "d": 28.0, "floors": [4.0, 3.5, 3.5], "wall_rgba": [0.94, 0.86, 0.68, 1.0]},
    "ultra_lm_136": {"kind": "hotel", "seed": 136, "shape": "I", "roof": "mansard",   "w": 28.0, "d": 21.0, "floors": [3.9, 3.4, 3.4, 3.4], "wall_rgba": [0.95, 0.90, 0.82, 1.0]},
    "ultra_lm_148": {"kind": "hotel", "seed": 148, "shape": "I", "roof": "mansard",   "w": 22.0, "d": 24.0, "floors": [3.8, 3.4, 3.4, 3.4], "wall_rgba": [0.93, 0.84, 0.64, 1.0]},
    "ultra_lm_152": {"kind": "hotel", "seed": 152, "shape": "L", "roof": "mansard",   "w": 38.0, "d": 28.0, "floors": [4.0, 3.5, 3.5], "wall_rgba": [0.96, 0.94, 0.89, 1.0]},
    "ultra_lm_156": {"kind": "hotel", "seed": 156, "shape": "L", "roof": "mansard",   "w": 36.0, "d": 26.0, "floors": [4.0, 3.5, 3.4], "wall_rgba": [0.96, 0.95, 0.92, 1.0]},
    "ultra_lm_160": {"kind": "hotel", "seed": 160, "shape": "U", "roof": "marseille", "w": 44.0, "d": 30.0, "floors": [4.1, 3.5, 3.5], "wall_rgba": [0.95, 0.90, 0.78, 1.0]},
    "ultra_lm_164": {"kind": "hotel", "seed": 164, "shape": "I", "roof": "mansard",   "w": 34.0, "d": 24.0, "floors": [4.0, 3.4, 3.4, 3.4], "wall_rgba": [0.93, 0.85, 0.70, 1.0]},
    "ultra_lm_180": {"kind": "hotel", "seed": 180, "shape": "L", "roof": "mansard",   "w": 32.0, "d": 24.0, "floors": [3.9, 3.4, 3.4, 3.4], "wall_rgba": [0.94, 0.91, 0.86, 1.0]},

    "ultra_lm_63":  {"kind": "school", "seed": 63,  "shape": "U", "w": 60.0, "d": 38.0, "floors": [3.8, 3.6, 3.6], "wall_rgba": [0.96, 0.95, 0.90, 1.0]},
    "ultra_lm_65":  {"kind": "school", "seed": 65,  "shape": "U", "w": 52.0, "d": 34.0, "floors": [3.7, 3.5], "wall_rgba": [0.94, 0.86, 0.65, 1.0]},
    "ultra_lm_69":  {"kind": "school", "seed": 69,  "shape": "U", "w": 56.0, "d": 36.0, "floors": [3.8, 3.6, 3.4], "wall_rgba": [0.94, 0.85, 0.62, 1.0]},
    "ultra_lm_73":  {"kind": "school", "seed": 73,  "shape": "L", "w": 54.0, "d": 35.0, "floors": [3.8, 3.6, 3.5], "wall_rgba": [0.95, 0.91, 0.80, 1.0]},
    "ultra_lm_77":  {"kind": "school", "seed": 77,  "shape": "U", "w": 58.0, "d": 38.0, "floors": [3.8, 3.6], "wall_rgba": [0.95, 0.89, 0.72, 1.0]},
    "ultra_lm_81":  {"kind": "school", "seed": 81,  "shape": "L", "w": 48.0, "d": 32.0, "floors": [3.7, 3.5], "wall_rgba": [0.94, 0.87, 0.66, 1.0]},
    "ultra_lm_85":  {"kind": "school", "seed": 85,  "shape": "L", "w": 48.0, "d": 32.0, "floors": [3.7, 3.5, 3.5], "wall_rgba": [0.95, 0.90, 0.76, 1.0]},
    "ultra_lm_105": {"kind": "school", "seed": 105, "shape": "L", "w": 44.0, "d": 30.0, "floors": [3.7, 3.5], "wall_rgba": [0.94, 0.88, 0.68, 1.0]},
    "ultra_lm_117": {"kind": "school", "seed": 117, "shape": "U", "w": 46.0, "d": 34.0, "floors": [3.8, 3.6], "wall_rgba": [0.95, 0.88, 0.66, 1.0], "featured_117": True},

    "ultra_lm_98":  {"kind": "church", "seed": 98,  "w": 52.0, "d": 32.0, "cloister": True,  "roof_mat": "marseille_corrugated_roof_tiles", "wall_rgba": [0.94, 0.85, 0.66, 1.0]},
    "ultra_lm_102": {"kind": "church", "seed": 102, "w": 28.0, "d": 32.0, "cloister": False, "roof_mat": "mansard_slate", "wall_rgba": [0.95, 0.93, 0.88, 1.0]},
    "ultra_lm_82":  {"kind": "church", "seed": 82,  "w": 36.0, "d": 34.0, "cloister": True,  "roof_mat": "marseille_corrugated_roof_tiles", "wall_rgba": [0.92, 0.82, 0.76, 1.0]},
    "ultra_lm_174": {"kind": "church", "seed": 174, "w": 40.0, "d": 30.0, "cloister": True,  "roof_mat": "marseille_corrugated_roof_tiles", "wall_rgba": [0.95, 0.91, 0.82, 1.0]},
    "ultra_lm_190": {"kind": "church", "seed": 190, "w": 36.0, "d": 28.0, "cloister": True,  "roof_mat": "mansard_slate", "wall_rgba": [0.93, 0.86, 0.74, 1.0]},
    "ultra_lm_210": {"kind": "church", "seed": 210, "w": 42.0, "d": 31.0, "cloister": True,  "roof_mat": "marseille_corrugated_roof_tiles", "wall_rgba": [0.95, 0.92, 0.86, 1.0]},

    "ultra_lm_75":  {"kind": "pagoda", "seed": 75,  "w": 28.0, "d": 30.0, "gold_stupa_7": True,  "roof_mat": "glazed_crimson_roof"},
    "ultra_lm_99":  {"kind": "pagoda", "seed": 99,  "w": 30.0, "d": 32.0, "gold_stupa_7": False, "roof_mat": "glazed_crimson_roof"},
    "ultra_lm_207": {"kind": "pagoda", "seed": 207, "w": 30.0, "d": 30.0, "gold_stupa_7": False, "roof_mat": "marseille_corrugated_roof_tiles"},
    "ultra_lm_211": {"kind": "pagoda", "seed": 211, "w": 28.0, "d": 28.0, "gold_stupa_7": False, "roof_mat": "glazed_crimson_roof"},

    "ultra_lm_52":  {"kind": "yersin_park", "seed": 52},
}


def main() -> int:
    hm = json.loads(HERO_MANIFEST.read_text(encoding="utf-8"))
    landmarks = hm.get("landmarks_ultra", [])
    results: list[dict[str, Any]] = []

    for entry in landmarks:
        hid = entry.get("id", "")
        if hid == "ultra_lm_52_nha_tho_ka_don_don_duong":
            continue
        matched_key = None
        for k in HERO_CONFIGS:
            if hid.startswith(k + "_") or hid == k:
                matched_key = k
                break
        if not matched_key:
            continue

        cfg = HERO_CONFIGS[matched_key]
        kind = cfg["kind"]
        if kind == "hotel":
            builder = build_neoclassical_hotel(cfg)
        elif kind == "school":
            builder = build_school_or_hospital(cfg)
        elif kind == "church":
            builder = build_church_or_convent(cfg)
        elif kind == "pagoda":
            builder = build_pagoda_temple(cfg)
        elif kind == "yersin_park":
            builder = build_yersin_park_monument(cfg)
        else:
            raise ValueError(f"Kind không hợp lệ: {kind}")

        out_path = HERO_DIR / pathlib.Path(entry["glb_path"]).name
        old_size = out_path.stat().st_size if out_path.exists() else 0
        old_tris = entry.get("qa", {}).get("triangles", 0)
        st = builder.pack_glb(out_path, generator="Dalat3D-Hero-v2.9")

        entry["sha256"] = st["sha256"]
        qa = entry.setdefault("qa", {})
        qa.update({
            "file_name": st["file_name"],
            "size_bytes": st["size_bytes"],
            "triangles": st["triangles"],
            "vertices": st["vertices"],
            "meshes_count": st["meshes_count"],
            "materials_count": st["materials_count"],
            "embedded_textures": 0,
            "embedded_jpeg_textures": 0,
            "nan_inf_count": 0,
            "khr_materials_transmission": False,
            "bbox_min_m": st["bbox_min_m"],
            "bbox_max_m": st["bbox_max_m"],
            "dimensions_xyz_m": st["dimensions_xyz_m"],
            "sha256": st["sha256"],
        })
        results.append({
            "id": matched_key,
            "file": out_path.name,
            "old_size": old_size,
            "new_size": st["size_bytes"],
            "old_tris": old_tris,
            "new_tris": st["triangles"],
            "dim": st["dimensions_xyz_m"],
        })

    hm["updated_at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    sm = hm.setdefault("summary_metrics", {})
    sm["cumulative_total_triangles"] = sum(int(e.get("qa", {}).get("triangles", 0)) for e in landmarks)
    sm["cumulative_total_vertices"] = sum(int(e.get("qa", {}).get("vertices", 0)) for e in landmarks)
    sm["khr_materials_transmission_count"] = 0
    sm["nan_inf_errors"] = 0
    HERO_MANIFEST.write_text(json.dumps(hm, ensure_ascii=False, indent=2), encoding="utf-8")

    for r in results:
        print(f"{r['id']:13s} | tris={r['new_tris']:6d} | size={r['new_size']/1024:6.1f} KB | dim={r['dim']}")
    print("Total rebuilt:", len(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
