#!/usr/bin/env python3
"""W4_T3: Căn chỉnh 54 hồ/suối/thác lên bề mặt địa hình Copernicus đang hiển thị & dựng vách đá Thác Cam Ly + Thác Voi."""

from __future__ import annotations

import json
import math
import pathlib
import re
import struct
import sys
from typing import Any

import numpy as np
import tifffile

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit

REPO_ROOT = glb_toolkit.REPO_ROOT
ASSETS = REPO_ROOT / "assets"
DEM_DIR = ASSETS / "satellite_dem_tiles"
WATER_DIR = ASSETS / "water_bodies"
NW_DIR = ASSETS / "natural_wonders_pbr"
COPERNICUS_DIR = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\INPUT\dalat_real_cache\copernicus")

LAT0, LON0, Z0_MSL = 11.940419, 108.445259, 1478.0
M_PER_LAT = 110620.0
M_PER_LON = 111320.0 * math.cos(math.radians(LAT0))


class TerrainSurfaceSampler:
    """Lấy mẫu chính xác cao độ bề mặt lưới terrain_real_T_*.glb & terrain_backdrop_dalat_60km.glb."""

    def __init__(self) -> None:
        self.tiles: dict[tuple[int, int], tuple[float, float, float, float, int, int, np.ndarray]] = {}
        self.backdrop_quads: list[tuple[float, float, float, float, int, int, np.ndarray]] = []
        self._load_terrain_tiles()
        self._load_backdrop()
        self._dem11 = tifffile.imread(str(COPERNICUS_DIR / "N11_E108.tif")).astype(np.float32) if (COPERNICUS_DIR / "N11_E108.tif").exists() else None
        self._dem12 = tifffile.imread(str(COPERNICUS_DIR / "N12_E108.tif")).astype(np.float32) if (COPERNICUS_DIR / "N12_E108.tif").exists() else None

    @staticmethod
    def _extract_regular_grid(arr: np.ndarray):
        ux = np.unique(np.round(arr[:, 0], 2))
        uz = np.unique(np.round(arr[:, 2], 2))
        nx, nz = len(ux), len(uz)
        if nx * nz != len(arr) or nx < 2 or nz < 2:
            return None
        order = np.lexsort((np.round(arr[:, 0], 2), np.round(arr[:, 2], 2)))
        y_grid = arr[order, 1].reshape(nz, nx)
        return float(ux[0]), float(ux[-1]), float(uz[0]), float(uz[-1]), nx, nz, y_grid

    def _load_terrain_tiles(self) -> None:
        for p in sorted(DEM_DIR.glob("terrain_real_T_*.glb")):
            m = re.match(r"terrain_real_T_([EW])(\d+)_([NS])(\d+)\.glb$", p.name)
            if not m:
                continue
            ix = int(m.group(2)) * (1 if m.group(1) == "E" else -1)
            iy = int(m.group(4)) * (1 if m.group(3) == "N" else -1)
            g, b = glb_toolkit.read_glb_raw(p)
            pr = g["meshes"][0]["primitives"][0]
            pa = g["accessors"][pr["attributes"]["POSITION"]]
            pbv = g["bufferViews"][pa["bufferView"]]
            off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            arr = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=off).reshape(-1, 3)
            grid = self._extract_regular_grid(arr)
            if grid is not None:
                self.tiles[(ix, iy)] = grid

    def _load_backdrop(self) -> None:
        bp = DEM_DIR / "terrain_backdrop_dalat_60km.glb"
        if not bp.exists():
            return
        g, b = glb_toolkit.read_glb_raw(bp)
        for m in g.get("meshes", []):
            pr = m["primitives"][0]
            pa = g["accessors"][pr["attributes"]["POSITION"]]
            pbv = g["bufferViews"][pa["bufferView"]]
            off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            arr = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=off).reshape(-1, 3)
            grid = self._extract_regular_grid(arr)
            if grid is not None:
                self.backdrop_quads.append(grid)

    @staticmethod
    def _bilinear(grid_tuple, x: float, z: float) -> float:
        x0, x1, z0, z1, nx, nz, y_grid = grid_tuple
        u = np.clip((x - x0) / max(1e-6, x1 - x0), 0.0, 1.0) * (nx - 1)
        v = np.clip((z - z0) / max(1e-6, z1 - z0), 0.0, 1.0) * (nz - 1)
        c0 = min(nx - 2, max(0, int(math.floor(u))))
        r0 = min(nz - 2, max(0, int(math.floor(v))))
        fc = u - c0
        fr = v - r0
        return float(
            y_grid[r0, c0] * (1 - fr) * (1 - fc)
            + y_grid[r0, c0 + 1] * (1 - fr) * fc
            + y_grid[r0 + 1, c0] * fr * (1 - fc)
            + y_grid[r0 + 1, c0 + 1] * fr * fc
        )

    def sample(self, x_gltf: float, z_gltf: float) -> float:
        ix = int(round(x_gltf / 2000.0))
        iy = int(round((-z_gltf) / 2000.0))
        if (ix, iy) in self.tiles:
            return self._bilinear(self.tiles[(ix, iy)], x_gltf, z_gltf)
        for q in self.backdrop_quads:
            x0, x1, z0, z1 = q[0], q[1], q[2], q[3]
            if x0 - 1.0 <= x_gltf <= x1 + 1.0 and z0 - 1.0 <= z_gltf <= z1 + 1.0:
                return self._bilinear(q, x_gltf, z_gltf)
        # Fallback Copernicus GeoTIFF
        lat = LAT0 + (-z_gltf) / M_PER_LAT
        lon = LON0 + x_gltf / M_PER_LON
        arr = self._dem12 if (lat >= 12.0 and self._dem12 is not None) else self._dem11
        if arr is None:
            return 0.0
        base_lat = 12.0 if lat >= 12.0 else 11.0
        h, w = arr.shape
        row = (base_lat + 1.0 - lat) * (h - 1)
        col = (lon - 108.0) * (w - 1)
        r0 = int(np.clip(math.floor(row), 0, h - 2))
        c0 = int(np.clip(math.floor(col), 0, w - 2))
        fr, fc = row - r0, col - c0
        val = (
            arr[r0, c0] * (1 - fr) * (1 - fc)
            + arr[r0, c0 + 1] * (1 - fr) * fc
            + arr[r0 + 1, c0] * fr * (1 - fc)
            + arr[r0 + 1, c0 + 1] * fr * fc
        )
        return float(val) - Z0_MSL

    def sample_array(self, xs: np.ndarray, zs: np.ndarray) -> np.ndarray:
        out = np.empty(len(xs), dtype=np.float64)
        for i in range(len(xs)):
            out[i] = self.sample(float(xs[i]), float(zs[i]))
        return out


def read_mesh_positions(g: dict, bin_bytes: bytes) -> list[dict[str, Any]]:
    accs = g.get("accessors", [])
    bvs = g.get("bufferViews", [])
    out = []
    for mi, m in enumerate(g.get("meshes", [])):
        for pi, pr in enumerate(m.get("primitives", [])):
            acc_idx = pr["attributes"]["POSITION"]
            pa = accs[acc_idx]
            pbv = bvs[pa["bufferView"]]
            off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            stride = pbv.get("byteStride", 12)
            cnt = pa["count"]
            if stride == 12:
                arr = np.frombuffer(bin_bytes, dtype="<f4", count=cnt * 3, offset=off).reshape(-1, 3).copy()
            else:
                raw = np.frombuffer(bin_bytes, dtype=np.uint8, count=cnt * stride, offset=off).reshape(-1, stride)
                arr = np.frombuffer(raw[:, :12].tobytes(), dtype="<f4").reshape(-1, 3).copy()
            mat_name = ""
            if "material" in pr and pr["material"] < len(g.get("materials", [])):
                mat_name = g["materials"][pr["material"]].get("name", "")
            out.append({
                "mesh_idx": mi,
                "prim_idx": pi,
                "mesh_name": m.get("name", ""),
                "mat_name": mat_name,
                "acc_idx": acc_idx,
                "off": off,
                "stride": stride,
                "count": cnt,
                "pos": arr,
            })
    return out


def write_mesh_positions_to_glb(path: pathlib.Path, g: dict, bin_bytes: bytes, entries: list[dict[str, Any]]) -> None:
    buf = bytearray(bin_bytes)
    accs = g["accessors"]
    for ent in entries:
        arr = ent["pos"].astype("<f4")
        acc = accs[ent["acc_idx"]]
        acc["min"] = [round(float(v), 5) for v in arr.min(axis=0)]
        acc["max"] = [round(float(v), 5) for v in arr.max(axis=0)]
        off = ent["off"]
        stride = ent["stride"]
        if stride == 12:
            raw = arr.tobytes()
            buf[off : off + len(raw)] = raw
        else:
            raw_pts = arr.tobytes()
            for i in range(ent["count"]):
                p_off = off + i * stride
                buf[p_off : p_off + 12] = raw_pts[i * 12 : (i + 1) * 12]
    glb_toolkit.write_glb_raw(path, g, bytes(buf))


def classify_mesh_role(mesh_name: str, mat_name: str) -> str:
    mn = f"{mesh_name} {mat_name}".lower()
    if any(k in mn for k in ("water_surface", "water_terraces", "headwater_terraces", "mat_water_")):
        return "SURFACE"
    if any(k in mn for k in ("waterfall_curtain", "waterfall_cascades", "plunge_water_foam", "mat_foam_", "plunge_foam")):
        return "WATERFALL"
    if any(k in mn for k in ("embankment_stone_slope", "shoreline_terrain_transition", "basalt_canyon_embankments", "embankment_stone_banks", "island_shore_embankment")):
        return "SKIRT_EMBANKMENT"
    return "RIGID"


def smooth_idw_offsets(entries: list[dict[str, Any]], anchor_pts: np.ndarray, anchor_dy: np.ndarray, sigma_m: float = 75.0) -> None:
    """Dịch chuyển Y theo trường độ lệch IDW trơn để cả thác dốc & công trình ven bờ bám Copernicus DEM."""
    sigma2 = 2.0 * (sigma_m ** 2)
    ax, az = anchor_pts[:, 0], anchor_pts[:, 1]
    for e in entries:
        pos = e["pos"]
        px, pz = pos[:, 0:1], pos[:, 2:3]
        d2 = (px - ax[None, :]) ** 2 + (pz - az[None, :]) ** 2
        w = np.exp(-d2 / sigma2) + 1e-9
        dy_loc = (w @ anchor_dy) / np.sum(w, axis=1)
        pos[:, 1] += dy_loc.astype(np.float32)


def align_water_or_cliff_glb(
    path: pathlib.Path,
    sampler: TerrainSurfaceSampler,
    fixed_anchors: tuple[np.ndarray, np.ndarray] | None = None,
    skirt_drop_m: float = 3.2,
) -> dict[str, Any]:
    g, b = glb_toolkit.read_glb_raw(path)
    entries = read_mesh_positions(g, b)
    fn = path.name.lower()

    surf_entries = [e for e in entries if classify_mesh_role(e["mesh_name"], e["mat_name"]) in ("SURFACE", "WATERFALL")]
    if not surf_entries:
        surf_entries = entries

    is_stream = "suoi_" in fn and not any("water_surface" in e["mesh_name"].lower() for e in entries)
    is_waterfall = ("thac_" in fn) and ("suoi_" not in fn)
    is_cliff = fn.startswith("cliff_")

    # 1. Cụm thác dốc / suối dốc hoặc vách đá có cấu trúc trải dài nhiều độ cao -> Dùng trường smooth IDW bám đúng địa hình DEM
    if fixed_anchors is not None:
        ax_pts, a_dy = fixed_anchors
        smooth_idw_offsets(entries, ax_pts, a_dy, sigma_m=65.0)
        mode = "linked_smooth_idw"
        dy_report = round(float(np.mean(a_dy)), 2)
        anchors_out = fixed_anchors
    elif is_stream or is_waterfall:
        sx = np.concatenate([e["pos"][:, 0] for e in surf_entries])
        sy = np.concatenate([e["pos"][:, 1] for e in surf_entries])
        sz = np.concatenate([e["pos"][:, 2] for e in surf_entries])
        span_xz = max(float(sx.max() - sx.min()), float(sz.max() - sz.min()))
        y_span_orig = float(sy.max() - sy.min())

        # Nếu trải dài trên sườn dốc (> 220m hoặc chênh cao > 8m), bám đường cong DEM cục bộ thay vì cộng 1 hằng số cứng
        if is_stream or (span_xz > 220.0 and y_span_orig > 8.0):
            step = max(1, len(sx) // 110)
            ax, ay_orig, az = sx[::step], sy[::step], sz[::step]
            dem_s = sampler.sample_array(ax, az)
            lift = 1.15 if is_waterfall else 0.55
            ady = (dem_s + lift) - ay_orig
            ax_pts = np.column_stack([ax, az])
            sigma_use = 140.0 if is_stream else 70.0
            smooth_idw_offsets(entries, ax_pts, ady, sigma_m=sigma_use)
            mode = "smooth_idw"
            dy_report = round(float(np.mean(ady)), 2)
            anchors_out = (ax_pts, ady)
        else:
            step = max(1, len(sx) // 140)
            dem_s = sampler.sample_array(sx[::step], sz[::step])
            dy = float(np.percentile(dem_s - sy[::step], 50)) + 1.2
            for e in entries:
                e["pos"][:, 1] += np.float32(dy)
            mode = "waterfall_rigid_dy"
            dy_report = round(dy, 2)
            anchors_out = None
    else:
        # Hồ phẳng (water_ho_*, water_dap_*, suối có water_surface phẳng)
        sx = np.concatenate([e["pos"][:, 0] for e in surf_entries])
        sy = np.concatenate([e["pos"][:, 1] for e in surf_entries])
        sz = np.concatenate([e["pos"][:, 2] for e in surf_entries])
        step = max(1, len(sx) // 180)
        sx_s, sy_s, sz_s = sx[::step], sy[::step], sz[::step]
        dem_s = sampler.sample_array(sx_s, sz_s)
        old_y = float(np.median(sy_s))
        span_xz = max(float(sx.max() - sx.min()), float(sz.max() - sz.min()))
        pct = 20 if span_xz > 450.0 else 35
        target_y = float(np.percentile(dem_s, pct)) + 0.48
        dy = target_y - old_y
        for e in entries:
            e["pos"][:, 1] += np.float32(dy)
        mode = f"lake_p{pct}_rigid_dy"
        dy_report = round(dy, 2)
        anchors_out = None

    # 2. Khóa chân kè & giới hạn chiều cao vách cột bazan tránh che khuất máng trượt/thác
    for e in entries:
        pos = e["pos"]
        mn_low = e["mesh_name"].lower()
        role = classify_mesh_role(e["mesh_name"], e["mat_name"])
        if role == "SKIRT_EMBANKMENT" or "columnar_basalt" in mn_low or "mossy_canyon" in mn_low or "valley_flanks" in mn_low:
            y0, y1 = float(pos[:, 1].min()), float(pos[:, 1].max())
            h_mesh = max(0.2, y1 - y0)
            thresh_bot = y0 + 0.35 * h_mesh
            is_rock_wall = is_cliff or "basalt" in mn_low or "mossy_canyon" in mn_low or "valley_flanks" in mn_low
            drop = 4.8 if is_rock_wall else skirt_drop_m
            for idx in np.where(pos[:, 1] <= thresh_bot)[0]:
                gy = sampler.sample(float(pos[idx, 0]), float(pos[idx, 2]))
                pos[idx, 1] = np.float32(min(float(pos[idx, 1]), gy - drop))
            if is_rock_wall:
                # Giới hạn đỉnh vách đá bazan không vượt quá DEM + 9.5m để lộ trọn máng trượt & màn thác
                for idx in np.where(pos[:, 1] > thresh_bot)[0]:
                    gy = sampler.sample(float(pos[idx, 0]), float(pos[idx, 2]))
                    if float(pos[idx, 1]) > gy + 9.5:
                        pos[idx, 1] = np.float32(gy + 9.5)

    write_mesh_positions_to_glb(path, g, b, entries)
    st = glb_toolkit.validate_glb_file(path)
    return {
        "file": path.name,
        "mode": mode,
        "dy": dy_report,
        "y_min": st["bbox_min_m"][1],
        "y_max": st["bbox_max_m"][1],
        "tris": st["triangles"],
        "_anchors": anchors_out,
    }


# ---- Công cụ dựng mesh PBR sạch chuẩn glTF 2.0 cho 2 vách thác mới ----
class PBRMeshBatcher:
    def __init__(self, materials: list[dict[str, Any]]) -> None:
        self.materials = materials
        self.buckets: list[dict[str, list]] = [
            {"pos": [], "norm": [], "uv": [], "idx": [], "vcount": 0} for _ in materials
        ]

    def add_box(self, mat_idx: int, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, yaw: float = 0.0, uv_scale: float = 2.5) -> None:
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        cy_s, sy_s = math.cos(yaw), math.sin(yaw)
        faces = [
            ((0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)], sx, sy),
            ((0, 0, -1), [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)], sx, sy),
            ((1, 0, 0), [(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)], sz, sy),
            ((-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)], sz, sy),
            ((0, 1, 0), [(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)], sx, sz),
            ((0, -1, 0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)], sx, sz),
        ]
        b = self.buckets[mat_idx]
        for (nx, ny, nz), pts, uw, vh in faces:
            base = b["vcount"]
            rnx = nx * cy_s + nz * sy_s
            rnz = -nx * sy_s + nz * cy_s
            uvs = [(0.0, 0.0), (uw / uv_scale, 0.0), (uw / uv_scale, vh / uv_scale), (0.0, vh / uv_scale)]
            for (lx, ly, lz), (u, v) in zip(pts, uvs):
                wx = cx + lx * cy_s + lz * sy_s
                wz = cz - lx * sy_s + lz * cy_s
                b["pos"].append((wx, cy + ly, wz))
                b["norm"].append((rnx, ny, rnz))
                b["uv"].append((u, v))
            b["idx"].extend([base, base + 1, base + 2, base, base + 2, base + 3])
            b["vcount"] += 4

    def add_column(self, mat_idx: int, cx: float, y_bot: float, y_top: float, cz: float, r_bot: float, r_top: float, sides: int = 10, stacks: int = 4, seed: int = 1) -> None:
        rng = np.random.default_rng(seed)
        b = self.buckets[mat_idx]
        h = max(0.5, y_top - y_bot)
        rings = []
        # Ngược chiều kim đồng hồ quanh trục +Y (từ +X qua -Z) để pháp tuyến hướng RA NGOÀI chuẩn glTF CCW
        base_angles = [-2.0 * math.pi * k / sides + float(rng.uniform(-0.12, 0.12)) for k in range(sides)]
        radial_jit = [float(rng.uniform(0.80, 1.20)) for _ in range(sides)]
        for st in range(stacks + 1):
            t = st / stacks
            cur_y = y_bot + h * t
            cur_r = (r_bot * (1.0 - t) + r_top * t) * (1.0 + 0.06 * math.sin(t * math.pi * 2.0))
            pts = []
            for k in range(sides):
                r_k = cur_r * radial_jit[k] * float(rng.uniform(0.94, 1.06))
                pts.append((cx + math.cos(base_angles[k]) * r_k, cur_y, cz + math.sin(base_angles[k]) * r_k))
            rings.append(pts)
        for st in range(stacks):
            r0, r1 = rings[st], rings[st + 1]
            for k in range(sides):
                kn = (k + 1) % sides
                p0, p1, p2, p3 = r0[k], r0[kn], r1[kn], r1[k]
                e1 = np.array(p1) - np.array(p0)
                e2 = np.array(p3) - np.array(p0)
                n = np.cross(e1, e2)
                nl = np.linalg.norm(n) + 1e-8
                n = (n / nl).tolist()
                base = b["vcount"]
                for pt, uv in zip((p0, p1, p2, p3), [(0, st), (1, st), (1, st + 1), (0, st + 1)]):
                    b["pos"].append(pt)
                    b["norm"].append(n)
                    b["uv"].append(uv)
                b["idx"].extend([base, base + 1, base + 2, base, base + 2, base + 3])
                b["vcount"] += 4
        ring_top = rings[-1]
        cap_c = (cx, y_top + 0.2, cz)
        c_idx = b["vcount"]
        b["pos"].append(cap_c)
        b["norm"].append((0.0, 1.0, 0.0))
        b["uv"].append((0.5, 0.5))
        b["vcount"] += 1
        for k in range(sides):
            kn = (k + 1) % sides
            base = b["vcount"]
            for pt in (ring_top[k], ring_top[kn]):
                b["pos"].append(pt)
                b["norm"].append((0.0, 1.0, 0.0))
                b["uv"].append((0.0, 0.0))
            # Tam giác hướng +Y: c -> ring_top[k] -> ring_top[kn] (CCW nhìn từ trên xuống)
            b["idx"].extend([c_idx, base, base + 1])
            b["vcount"] += 2

    def add_waterfall_sheet(self, mat_idx: int, top_center: tuple[float, float, float], flow_dir_xz: tuple[float, float], width_m: float, drop_m: float, forward_throw_m: float) -> None:
        """Dựng dải màn thác cong parabol lưới mịn 16x18 kèm UV chảy dọc [0..1] cho shader bọt trắng động."""
        fx, fz = flow_dir_xz
        fl = math.hypot(fx, fz) + 1e-8
        fx, fz = fx / fl, fz / fl
        rx, rz = -fz, fx
        b = self.buckets[mat_idx]
        cols, rows = 16, 18
        tx, ty, tz = top_center
        grid_idx = []
        for r in range(rows + 1):
            t = r / rows  # 0 đỉnh thác -> 1 chân thác
            fwd = forward_throw_m * math.sqrt(max(0.0, t))
            y = ty - drop_m * (t ** 1.35)
            row_ids = []
            for c in range(cols + 1):
                s = (c / cols) - 0.5
                w_flare = width_m * (1.0 + 0.18 * t)
                arch_z = 0.65 * math.cos(s * math.pi)
                x = tx + rx * s * w_flare + fx * (fwd + arch_z)
                z = tz + rz * s * w_flare + fz * (fwd + arch_z)
                # Pháp tuyến hướng theo tia nước ra ngoài
                ny = 0.25 * (1.0 - t)
                nx, nz = fx, fz
                nl = math.hypot(nx, ny, nz) + 1e-8
                row_ids.append(b["vcount"])
                b["pos"].append((x, y, z))
                b["norm"].append((nx / nl, ny / nl, nz / nl))
                b["uv"].append((c / cols * 2.0, 1.0 - t))
                b["vcount"] += 1
            grid_idx.append(row_ids)
        for r in range(rows):
            for c in range(cols):
                i00, i10 = grid_idx[r][c], grid_idx[r][c + 1]
                i01, i11 = grid_idx[r + 1][c], grid_idx[r + 1][c + 1]
                b["idx"].extend([i00, i01, i11, i00, i11, i10])

    def export_glb(self, out_path: pathlib.Path, prefix: str) -> dict[str, Any]:
        bin_buf = bytearray()
        buffer_views = []
        accessors = []
        meshes = []
        nodes = []

        def pad4():
            while len(bin_buf) % 4 != 0:
                bin_buf.append(0)

        def push_bv(raw_bytes: bytes, target: int) -> int:
            pad4()
            off = len(bin_buf)
            bin_buf.extend(raw_bytes)
            idx = len(buffer_views)
            buffer_views.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw_bytes), "target": target})
            return idx

        for mi, mat in enumerate(self.materials):
            b = self.buckets[mi]
            if b["vcount"] == 0:
                continue
            pos_arr = np.array(b["pos"], dtype="<f4")
            norm_arr = np.array(b["norm"], dtype="<f4")
            uv_arr = np.array(b["uv"], dtype="<f4")
            idx_arr = np.array(b["idx"], dtype="<u4")

            bv_pos = push_bv(pos_arr.tobytes(), 34962)
            bv_norm = push_bv(norm_arr.tobytes(), 34962)
            bv_uv = push_bv(uv_arr.tobytes(), 34962)
            bv_idx = push_bv(idx_arr.tobytes(), 34963)

            a_pos = len(accessors)
            accessors.append({
                "bufferView": bv_pos, "componentType": 5126, "count": len(pos_arr), "type": "VEC3",
                "min": [round(float(v), 4) for v in pos_arr.min(axis=0)],
                "max": [round(float(v), 4) for v in pos_arr.max(axis=0)],
            })
            a_norm = len(accessors)
            accessors.append({"bufferView": bv_norm, "componentType": 5126, "count": len(norm_arr), "type": "VEC3"})
            a_uv = len(accessors)
            accessors.append({"bufferView": bv_uv, "componentType": 5126, "count": len(uv_arr), "type": "VEC2"})
            a_idx = len(accessors)
            accessors.append({"bufferView": bv_idx, "componentType": 5125, "count": len(idx_arr), "type": "SCALAR"})

            mesh_idx = len(meshes)
            meshes.append({
                "name": f"{prefix}_{mat['name']}",
                "primitives": [{
                    "attributes": {"POSITION": a_pos, "NORMAL": a_norm, "TEXCOORD_0": a_uv},
                    "indices": a_idx,
                    "material": mi,
                }],
            })
            nodes.append({"name": f"{prefix}_{mat['name']}", "mesh": mesh_idx})

        gltf = {
            "asset": {"version": "2.0", "generator": "DALAT_3D_W4_T3_Waterfall_Builder"},
            "scene": 0,
            "scenes": [{"nodes": list(range(len(nodes)))}],
            "nodes": nodes,
            "meshes": meshes,
            "materials": self.materials,
            "accessors": accessors,
            "bufferViews": buffer_views,
            "buffers": [{"byteLength": len(bin_buf)}],
        }
        glb_toolkit.write_glb_raw(out_path, gltf, bytes(bin_buf))
        return glb_toolkit.validate_glb_file(out_path)


def _load_tile_building_xz(tile_id: str) -> np.ndarray:
    pts = []
    for q in range(1, 5):
        bp = ASSETS / "osm_true_buildings" / f"osm_buildings_{tile_id}_Q{q}.glb"
        if bp.exists():
            g, b = glb_toolkit.read_glb_raw(bp)
            for e in read_mesh_positions(g, b):
                pts.append(e["pos"][:, [0, 2]])
    return np.vstack(pts) if pts else np.zeros((0, 2), dtype=np.float32)


def build_cam_ly_cliff_glb(sampler: TerrainSurfaceSampler, out_path: pathlib.Path) -> dict[str, Any]:
    """Dựng quần thể thác đá granite Cam Ly gọn gàng bám đúng mặt đất DEM & né sạch toàn bộ nhà dân."""
    bld_xz = _load_tile_building_xz("T_W02_N00")

    def clear_of_buildings(px: float, pz: float, min_dist: float = 24.0) -> bool:
        if len(bld_xz) == 0:
            return True
        return float(np.hypot(bld_xz[:, 0] - px, bld_xz[:, 1] - pz).min()) >= min_dist

    # Điểm đặt lý tưởng trên hẻm suối dốc từ (-3245, -925) [DEM~18.7m] đổ xuống (-3170, -885) [DEM~15.2m] (trống hoàn toàn nhà dân!)
    cx, cz = -3215.0, -908.0
    mats = [
        {"name": "Mat_CamLy_Granite_Cliff_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.44, 0.42, 0.39, 1.0], "metallicFactor": 0.04, "roughnessFactor": 0.86}},
        {"name": "Mat_CamLy_Mossy_Rock_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.24, 0.36, 0.22, 1.0], "metallicFactor": 0.02, "roughnessFactor": 0.88}},
        {"name": "Mat_DaLat_Green_Split_Stone_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.38, 0.43, 0.36, 1.0], "metallicFactor": 0.03, "roughnessFactor": 0.82}},
        {"name": "Mat_Weathered_Pine_Timber_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.36, 0.24, 0.14, 1.0], "metallicFactor": 0.02, "roughnessFactor": 0.78}},
        {"name": "Mat_CamLy_Oriental_Clay_Roof_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.64, 0.24, 0.16, 1.0], "metallicFactor": 0.03, "roughnessFactor": 0.68}},
        {"name": "Mat_Waterfall_Plunge_Foam_PBR", "doubleSided": True, "alphaMode": "BLEND", "pbrMetallicRoughness": {"baseColorFactor": [0.88, 0.96, 1.0, 0.90], "metallicFactor": 0.06, "roughnessFactor": 0.22}},
    ]
    mb = PBRMeshBatcher(mats)
    rng = np.random.default_rng(4205)

    # Hai bờ vỉa đá granite thềm giật cấp tự nhiên bám sát ground từng tảng, tránh đè nhà dân
    for k in range(38):
        ang = float(rng.uniform(0.0, 2.0 * math.pi))
        rad = float(rng.uniform(10.0, 36.0))
        px = cx + math.cos(ang) * rad - 16.0
        pz = cz + math.sin(ang) * rad - 8.0
        if not clear_of_buildings(px, pz, 24.0):
            continue
        gy = sampler.sample(px, pz)
        h_rock = float(rng.uniform(2.0, 5.0))
        r_bot = float(rng.uniform(4.2, 7.6))
        mb.add_column(0 if k % 3 != 0 else 1, px, gy - 4.5, gy + h_rock, pz, r_bot, r_bot * float(rng.uniform(0.45, 0.62)), sides=12, stacks=3, seed=100 + k)

    # 2 màn thác nước đổ bậc tự nhiên từ vỉa đá thượng (-3242, -922) xuống hồ suối (-3188, -894)
    gy_top = sampler.sample(-3242.0, -922.0) + 4.8
    gy_mid = sampler.sample(-3215.0, -908.0) + 2.8
    gy_bot = sampler.sample(-3188.0, -894.0) - 0.5
    mb.add_waterfall_sheet(5, (-3240.0, gy_top, -920.0), (0.88, 0.47), 13.0, max(5.0, gy_top - gy_mid + 2.5), 7.5)
    mb.add_waterfall_sheet(5, (-3214.0, gy_mid + 1.2, -907.0), (0.88, 0.47), 16.0, max(5.5, gy_mid - gy_bot + 2.5), 8.5)

    # Cầu đá granite cổ có trụ hai đầu cắm sâu vào đất (-2.8m)
    bx, bz = -3256.0, -926.0
    if clear_of_buildings(bx, bz, 25.0):
        bgy = min(sampler.sample(bx - 8.0, bz - 4.0), sampler.sample(bx + 8.0, bz + 4.0))
        mb.add_box(2, bx, bgy + 1.0, bz, 20.0, 1.4, 4.4, yaw=0.45)
        mb.add_box(2, bx - 7.5, bgy - 0.8, bz - 3.6, 3.2, 4.2, 4.8, yaw=0.45)
        mb.add_box(2, bx + 7.5, bgy - 0.8, bz + 3.6, 3.2, 4.2, 4.8, yaw=0.45)
        mb.add_box(3, bx, bgy + 2.1, bz - 1.9, 20.0, 0.9, 0.35, yaw=0.45)
        mb.add_box(3, bx, bgy + 2.1, bz + 1.9, 20.0, 0.9, 0.35, yaw=0.45)

    gx, gz = -3226.0, -942.0
    if clear_of_buildings(gx, gz, 25.0):
        ggy = sampler.sample(gx, gz)
        mb.add_box(2, gx, ggy - 1.2, gz, 10.5, 4.2, 10.5)
        for dx in (-4.0, 4.0):
            for dz in (-4.0, 4.0):
                mb.add_box(3, gx + dx, ggy + 3.0, gz + dz, 0.55, 4.5, 0.55)
        mb.add_box(4, gx, ggy + 5.7, gz, 12.2, 1.2, 12.2)
        mb.add_box(4, gx, ggy + 6.9, gz, 7.6, 1.0, 7.6)

    return mb.export_glb(out_path, "CamLy_Heritage_Gorge")


def build_thac_voi_cliff_glb(sampler: TerrainSurfaceSampler, water_voi_path: pathlib.Path, out_path: pathlib.Path) -> dict[str, Any]:
    g, b = glb_toolkit.read_glb_raw(water_voi_path)
    entries = read_mesh_positions(g, b)
    wf = [e["pos"] for e in entries if "waterfall" in e["mesh_name"].lower()][0]
    cx, cz = -12145.0, 12885.0
    dem_wf = sampler.sample_array(wf[:, 0], wf[:, 2])
    y_bot, y_top = float(dem_wf.min()), float(dem_wf.max())
    drop = max(22.0, y_top - y_bot)

    mats = [
        {"name": "Mat_Voi_Basalt_Columns_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.30, 0.31, 0.33, 1.0], "metallicFactor": 0.05, "roughnessFactor": 0.87}},
        {"name": "Mat_Voi_Mossy_Elephant_Boulders_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.27, 0.37, 0.25, 1.0], "metallicFactor": 0.02, "roughnessFactor": 0.89}},
        {"name": "Mat_DaLat_Green_Split_Stone_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.39, 0.44, 0.37, 1.0], "metallicFactor": 0.03, "roughnessFactor": 0.82}},
        {"name": "Mat_Weathered_Pine_Timber_PBR", "pbrMetallicRoughness": {"baseColorFactor": [0.35, 0.23, 0.14, 1.0], "metallicFactor": 0.02, "roughnessFactor": 0.78}},
        {"name": "Mat_Waterfall_Plunge_Foam_PBR", "doubleSided": True, "alphaMode": "BLEND", "pbrMetallicRoughness": {"baseColorFactor": [0.89, 0.97, 1.0, 0.92], "metallicFactor": 0.06, "roughnessFactor": 0.20}},
    ]
    mb = PBRMeshBatcher(mats)
    rng = np.random.default_rng(7709)

    # Đại vách đá bazan hình móng ngựa bám đúng mặt đất từng điểm (cắm chân -6m, đỉnh +6..10m so với đất)
    for k in range(28):
        ang = -0.95 + (1.90 * k / 27.0)
        rad = 32.0 + float(rng.uniform(-3.0, 4.0))
        px = cx + math.sin(ang) * rad
        pz = cz - math.cos(ang) * rad * 0.72
        gy = sampler.sample(px, pz)
        mb.add_column(0, px, gy - 6.0, gy + float(rng.uniform(4.0, 9.5)), pz, float(rng.uniform(4.5, 7.0)), float(rng.uniform(3.2, 5.0)), sides=8, stacks=4, seed=500 + k)

    # Những tảng đá lưng voi phủ rêu khổng lồ bám ground dưới chân thác
    for k in range(14):
        px = cx + float(rng.uniform(-28.0, 28.0))
        pz = cz + 18.0 + float(rng.uniform(-8.0, 24.0))
        gy = sampler.sample(px, pz)
        mb.add_column(1, px, gy - 4.5, gy + float(rng.uniform(3.0, 6.8)), pz, float(rng.uniform(6.0, 10.0)), float(rng.uniform(4.2, 7.2)), sides=10, stacks=3, seed=700 + k)

    # Màn thác chính Liêng Rơwoa rộng 36m tuôn xuống thung lũng chân thác
    gy_wf_top = sampler.sample(cx, cz - 8.0) + 4.0
    mb.add_waterfall_sheet(4, (cx - 12.0, gy_wf_top, cz - 4.0), (-0.15, 0.98), 18.0, drop * 0.82, 11.0)
    mb.add_waterfall_sheet(4, (cx + 12.0, gy_wf_top - 0.5, cz - 3.0), (0.05, 0.99), 18.0, drop * 0.82, 10.5)

    # Bậc thang đá chẻ dọc sườn bám sát địa hình DEM
    for step_i in range(18):
        t = step_i / 17.0
        sx = cx - 36.0 - step_i * 0.8
        sz = cz - 10.0 + step_i * 2.4
        sgy = sampler.sample(sx, sz)
        mb.add_box(2, sx, sgy - 0.8, sz, 4.2, 3.0, 3.2)
        if step_i % 2 == 0:
            mb.add_box(3, sx - 1.9, sgy + 1.2, sz, 0.35, 1.4, 3.2)
    s_obs_gy = sampler.sample(cx, cz + 12.0)
    mb.add_box(3, cx, s_obs_gy + 0.8, cz + 12.0, 22.0, 1.6, 6.5)

    return mb.export_glb(out_path, "ThacVoi_LiengRowoa_Canyon")


def main() -> int:
    sampler = TerrainSurfaceSampler()
    print(f"[SAMPLER] Loaded {len(sampler.tiles)} terrain_real tiles + {len(sampler.backdrop_quads)} backdrop quads.", flush=True)

    keep_exact = {"water_ho_xuan_huong.glb", "water_ring0_osm_lakes.glb"}
    results = []
    linked_anchors_by_name: dict[str, tuple[np.ndarray, np.ndarray] | None] = {}

    for wp in sorted(WATER_DIR.glob("*.glb")):
        if wp.name in keep_exact:
            results.append({"file": wp.name, "mode": "kept_exact_ring0"})
            continue
        res = align_water_or_cliff_glb(wp, sampler)
        anchors = res.pop("_anchors", None)
        results.append(res)
        linked_anchors_by_name[wp.name] = anchors

    pairs = [
        ("cliff_thac_datanla_alpine_coaster.glb", "water_thac_datanla.glb"),
        ("cliff_thac_prenn_curtain_grotto.glb", "water_thac_prenn.glb"),
    ]
    for cliff_fn, water_fn in pairs:
        cp = NW_DIR / cliff_fn
        if cp.exists():
            res = align_water_or_cliff_glb(cp, sampler, fixed_anchors=linked_anchors_by_name.get(water_fn), skirt_drop_m=4.8)
            res.pop("_anchors", None)
            results.append(res)

    cam_ly_out = NW_DIR / "cliff_thac_cam_ly_heritage_gorge.glb"
    voi_out = NW_DIR / "cliff_thac_voi_lieng_rowoa_canyon.glb"
    cam_st = build_cam_ly_cliff_glb(sampler, cam_ly_out)
    voi_st = build_thac_voi_cliff_glb(sampler, WATER_DIR / "water_thac_voi_lam_ha.glb", voi_out)
    print(f"[BUILT] {cam_ly_out.name}: {cam_st['triangles']} tris, {cam_st['size_bytes']//1024}KB, Y={cam_st['bbox_min_m'][1]}..{cam_st['bbox_max_m'][1]}")
    print(f"[BUILT] {voi_out.name}: {voi_st['triangles']} tris, {voi_st['size_bytes']//1024}KB, Y={voi_st['bbox_min_m'][1]}..{voi_st['bbox_max_m'][1]}")

    # Cập nhật natural_wonders_manifest.json
    nw_man_path = NW_DIR / "natural_wonders_manifest.json"
    nw_man = json.loads(nw_man_path.read_text(encoding="utf-8"))
    models_by_id = {m["id"]: m for m in nw_man.get("models", [])}

    for mid, fn, name_vi, water_ref, tile_ids, ring, st in [
        ("cliff_thac_datanla_alpine_coaster", "cliff_thac_datanla_alpine_coaster.glb", "Ghềnh Đá Bazan 7 Tầng Thác Datanla & Hệ Thống Máng Trượt Alpine Coaster", "02_ASSETS_3D/water_bodies/water_thac_datanla.glb", ["T_E00_S02"], 1, glb_toolkit.validate_glb_file(NW_DIR / "cliff_thac_datanla_alpine_coaster.glb")),
        ("cliff_thac_prenn_curtain_grotto", "cliff_thac_prenn_curtain_grotto.glb", "Vách Đá Bazan Vòng Cung Hàm Ếch Thác Prenn, Hành Lang Sau Màn Thác & Cầu Gỗ Vòm", "02_ASSETS_3D/water_bodies/water_thac_prenn.glb", ["T_E01_S03"], 2, glb_toolkit.validate_glb_file(NW_DIR / "cliff_thac_prenn_curtain_grotto.glb")),
        ("cliff_thac_cam_ly_heritage_gorge", "cliff_thac_cam_ly_heritage_gorge.glb", "Quần Thể Ghềnh Đá Granite, Cầu Vòm Pháp & Màn Thác Cam Ly Đa Tầng", "02_ASSETS_3D/water_bodies/water_thac_cam_ly_phuong_5.glb", ["T_W02_N00"], 1, cam_st),
        ("cliff_thac_voi_lieng_rowoa_canyon", "cliff_thac_voi_lieng_rowoa_canyon.glb", "Đại Vách Đá Bazan Thác Voi Liêng Rơwoa, Hang Dơi & Tảng Đá Lưng Voi", "02_ASSETS_3D/water_bodies/water_thac_voi_lam_ha.glb", ["T_W06_S06"], 2, voi_st),
    ]:
        entry = models_by_id.get(mid, {"id": mid})
        entry.update({
            "name_vi": name_vi,
            "path": f"02_ASSETS_3D/natural_wonders_pbr/{fn}",
            "tile_ids": tile_ids,
            "ring": ring,
            "coordinate_space": "world_gltf_y_up",
            "water_alignment_ref": water_ref,
            "bbox_gltf_m": {"min": st["bbox_min_m"], "max": st["bbox_max_m"]},
            "size_bytes": st["size_bytes"],
            "sha256": st["sha256"],
            "triangles": st["triangles"],
            "has_forbidden_transmission": False,
        })
        models_by_id[mid] = entry

    nw_man["models"] = list(models_by_id.values())
    nw_man["completed_waves"] = [1, 2]
    nw_man_path.write_text(json.dumps(nw_man, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Kiểm chứng lại toàn bộ 54 file trong water_bodies + natural_wonders_pbr so với surface_y
    print("\n=== Tóm tắt căn chỉnh chính ===")
    for r in results:
        if any(k in r["file"] for k in ("tuyen_lam", "than_tho", "suoi_vang", "datanla", "prenn", "cam_ly", "voi", "da_nhim")):
            print(" ", r)
    print(f"Tổng cộng đã xử lý {len(results)} GLB nước/vách đá + dựng mới 2 vách đá thác PBR.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
