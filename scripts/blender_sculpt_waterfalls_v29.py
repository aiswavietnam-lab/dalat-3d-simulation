#!/usr/bin/env python3
"""
blender_sculpt_waterfalls_v29.py — Chiến dịch v2.9:
Điêu khắc lại cả 4 thác nước Đà Lạt (Datanla, Cam Ly, Prenn, Thác Voi) bằng Blender 5.3 thật:
  1. Import GLB gốc, bảo toàn 100% mesh kiến trúc/công trình (Alpine Coaster, nhà ga, cầu gỗ, lan can, trà quán)
     và chỉ xóa các mesh đá/suối thô cũ (*_Stratified_Cliff_*, *_Dark_Crevices_*, *_Wet_Moss_*, *_Plunge_*, *_Cascading_*).
  2. Điêu khắc ghềnh đá bazan/granit liền khối nhiều tầng giật cấp + cụm tảng đá lớn-vừa-nhỏ bằng
     Subdivision + Multi-Scale Procedural Noise / Voronoi Displacement + phân tầng địa chất ngang,
     Smooth Shading + Edge Split (~38°), tô Vertex Color (COLOR_0) kết hợp AO khe tối ẩm & rêu xanh (normal.y > 0.45),
     tạo TEXCOORD_0 chuẩn mét, cắm chân vách xuống sâu -5.0m dưới đáy cũ & DEM.
  3. Tạo lưới thác chính & nhánh phụ bám sát bề mặt đá điêu khắc qua BVHTree raycast (UV V chạy dọc từ đỉnh
     xuống chân thác, vật liệu chứa waterfall_foam / cascade_water), lưới sủi bọt tiếp nước & vũng hồ ngọc bích trầm.
  4. Cập nhật đồng bộ assets/water_bodies/water_thac_*.glb để xóa hộp thô cũ và cắt bỏ tấm nước cắt ngang vùng thác.
  5. Export glTF 2.0 (export_yup=True, normals, texcoords, COLOR_0), 0 KHR_materials_transmission, 0 NaN/Inf,
     kiểm soát dung lượng 0.6 - 2.2 MB/file và cập nhật natural_wonders_manifest.json.

Chạy qua:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --background --factory-startup --python scripts/blender_sculpt_waterfalls_v29.py
"""

from __future__ import annotations

import hashlib
import json
import math
import pathlib
import re
import struct
from typing import Any

import bpy
import bmesh
import numpy as np
from mathutils import Vector, noise
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "assets"
NW_DIR = ASSETS_DIR / "natural_wonders_pbr"
WATER_DIR = ASSETS_DIR / "water_bodies"
DEM_DIR = ASSETS_DIR / "satellite_dem_tiles"
NW_MANIFEST = NW_DIR / "natural_wonders_manifest.json"

DROP_PATTERNS = (
    "_stratified_cliff_",
    "_dark_crevices_",
    "_wet_moss_",
    "_plunge_",
    "_cascading_",
    "_basalt_cliff_",
    "_waterfall_cascades",
)


# ---------------------------------------------------------------------------
# 1. Bộ đọc DEM Copernicus trực tiếp từ GLB
# ---------------------------------------------------------------------------
class BlenderDEMSampler:
    """Đọc cao độ mặt đất Copernicus DEM (glTF Y-up) từ các tile terrain_real_T_*.glb."""

    def __init__(self, tile_names: list[str]) -> None:
        self.tiles: dict[tuple[int, int], tuple[float, float, float, float, int, int, np.ndarray]] = {}
        self.backdrop: list[tuple[float, float, float, float, int, int, np.ndarray]] = []
        for tname in tile_names:
            p = DEM_DIR / f"terrain_real_{tname}.glb"
            if p.exists():
                m = re.match(r"terrain_real_T_([EW])(\d+)_([NS])(\d+)\.glb$", p.name)
                if m:
                    ix = int(m.group(2)) * (1 if m.group(1) == "E" else -1)
                    iy = int(m.group(4)) * (1 if m.group(3) == "N" else -1)
                    grid = self._load_grid(p)
                    if grid is not None:
                        self.tiles[(ix, iy)] = grid
        bp = DEM_DIR / "terrain_backdrop_dalat_60km.glb"
        if bp.exists():
            self._load_backdrop(bp)

    @staticmethod
    def _read_glb(path: pathlib.Path) -> tuple[dict[str, Any], bytes]:
        raw = path.read_bytes()
        jlen, _ = struct.unpack_from("<II", raw, 12)
        g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
        boff = 20 + jlen
        blen, _ = struct.unpack_from("<II", raw, boff)
        return g, raw[boff + 8 : boff + 8 + blen]

    @staticmethod
    def _extract_grid(arr: np.ndarray):
        ux = np.unique(np.round(arr[:, 0], 2))
        uz = np.unique(np.round(arr[:, 2], 2))
        nx, nz = len(ux), len(uz)
        if nx * nz != len(arr) or nx < 2 or nz < 2:
            return None
        order = np.lexsort((np.round(arr[:, 0], 2), np.round(arr[:, 2], 2)))
        y_grid = arr[order, 1].reshape(nz, nx)
        return float(ux[0]), float(ux[-1]), float(uz[0]), float(uz[-1]), nx, nz, y_grid

    def _load_grid(self, path: pathlib.Path):
        g, b = self._read_glb(path)
        pr = g["meshes"][0]["primitives"][0]
        pa = g["accessors"][pr["attributes"]["POSITION"]]
        pbv = g["bufferViews"][pa["bufferView"]]
        off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
        arr = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=off).reshape(-1, 3)
        return self._extract_grid(arr)

    def _load_backdrop(self, path: pathlib.Path) -> None:
        g, b = self._read_glb(path)
        for m in g.get("meshes", []):
            pr = m["primitives"][0]
            pa = g["accessors"][pr["attributes"]["POSITION"]]
            pbv = g["bufferViews"][pa["bufferView"]]
            off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            arr = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=off).reshape(-1, 3)
            grid = self._extract_grid(arr)
            if grid is not None:
                self.backdrop.append(grid)

    @staticmethod
    def _bilinear(grid, x: float, z: float) -> float:
        x0, x1, z0, z1, nx, nz, y_grid = grid
        u = float(np.clip((x - x0) / max(1e-6, x1 - x0), 0.0, 1.0)) * (nx - 1)
        v = float(np.clip((z - z0) / max(1e-6, z1 - z0), 0.0, 1.0)) * (nz - 1)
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
        for q in self.backdrop:
            if q[0] - 1.0 <= x_gltf <= q[1] + 1.0 and q[2] - 1.0 <= z_gltf <= q[3] + 1.0:
                return self._bilinear(q, x_gltf, z_gltf)
        return 0.0


# ---------------------------------------------------------------------------
# 2. Tiện ích hệ tọa độ glTF <-> Blender & Hàm toán học
# ---------------------------------------------------------------------------
def gltf_to_bl(x: float, y: float, z: float) -> Vector:
    return Vector((float(x), float(-z), float(y)))


def bl_to_gltf(v: Vector) -> tuple[float, float, float]:
    return (float(v.x), float(v.z), float(-v.y))


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / max(1e-6, edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def hash_rng(seed_str: str) -> np.random.Generator:
    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    return np.random.default_rng(int.from_bytes(digest[:8], "little"))


def voronoi_crevice_factor(p: Vector, scale: float) -> tuple[float, float]:
    res = noise.voronoi(p * scale, distance_metric="DISTANCE")
    dists = res[0]
    d1 = dists[0]
    d2 = dists[1]
    diff = max(0.0, d2 - d1)
    edge_crevice = 1.0 - smoothstep(0.0, 0.25, diff)
    ridge_val = smoothstep(0.0, 0.58, d1)
    return ridge_val, edge_crevice


# ---------------------------------------------------------------------------
# 3. Sinh Texture Đá Bazan / Granit Tự Nhiên (512x512 sớ mịn) & Vật Liệu
# ---------------------------------------------------------------------------
def _periodic_value_noise(size: int, grid_n: int, rng: np.random.Generator) -> np.ndarray:
    """Tạo nhiễu giá trị tuần hoàn (seamless) nội suy mịn bậc ba cho bề mặt đá tự nhiên."""
    base = rng.uniform(0.0, 1.0, (grid_n, grid_n)).astype(np.float32)
    coords = np.linspace(0.0, float(grid_n), size, endpoint=False, dtype=np.float32)
    ix = np.floor(coords).astype(np.int32)
    fx = coords - ix
    # Smoothstep hermite
    ux = fx * fx * (3.0 - 2.0 * fx)
    ix0 = ix % grid_n
    ix1 = (ix + 1) % grid_n

    # Nội suy theo hàng và cột
    row_interp = (
        base[ix0[:, None], ix0[None, :]] * (1.0 - ux[:, None]) * (1.0 - ux[None, :])
        + base[ix0[:, None], ix1[None, :]] * (1.0 - ux[:, None]) * ux[None, :]
        + base[ix1[:, None], ix0[None, :]] * ux[:, None] * (1.0 - ux[None, :])
        + base[ix1[:, None], ix1[None, :]] * ux[:, None] * ux[None, :]
    )
    return row_interp


def build_rock_textures(prefix: str, rock_style: str = "basalt") -> tuple[bpy.types.Image, bpy.types.Image]:
    """
    Tạo cặp Albedo + Normal Map 512x512 liền mạch (seamless) bằng fBm Value Noise đa tầng,
    hoàn toàn không có sọc lưới sin/cos, giữ độ sáng trung tính để nhân cùng COLOR_0.
    """
    size = 512
    rng = hash_rng(f"tex512_fbm_{prefix}_{rock_style}")
    h = np.zeros((size, size), dtype=np.float32)
    for grid_n, amp in [(8, 0.36), (16, 0.26), (32, 0.18), (64, 0.12), (128, 0.08)]:
        h += amp * _periodic_value_noise(size, grid_n, rng)

    grain = rng.normal(0.0, 0.035, (size, size)).astype(np.float32)
    h = (h - h.min()) / max(1e-5, float(h.max() - h.min()))
    h = np.clip(h + grain, 0.0, 1.0)

    if rock_style == "granite":
        base = 0.78 + 0.20 * h
        r = np.clip(base * 1.03, 0.0, 1.0)
        g = np.clip(base * 1.00, 0.0, 1.0)
        b = np.clip(base * 0.96, 0.0, 1.0)
    else:
        base = 0.75 + 0.22 * h
        r = np.clip(base * 0.98, 0.0, 1.0)
        g = np.clip(base * 1.00, 0.0, 1.0)
        b = np.clip(base * 0.99, 0.0, 1.0)

    alb_rgba = np.stack([r, g, b, np.ones_like(r)], axis=-1).astype(np.float32)
    alb_img = bpy.data.images.new(f"Tex_{prefix}_Rock_Albedo", width=size, height=size)
    alb_img.pixels.foreach_set(alb_rgba.ravel())
    alb_img.pack()

    dx = np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)
    dy = np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)
    strength = 2.8
    nx = -dx * strength
    ny = -dy * strength
    nz = np.ones_like(h)
    norm_len = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    nx = 0.5 + 0.5 * (nx / norm_len)
    ny = 0.5 + 0.5 * (ny / norm_len)
    nz = 0.5 + 0.5 * (nz / norm_len)
    nrm_rgba = np.stack([nx, ny, nz, np.ones_like(h)], axis=-1).astype(np.float32)
    nrm_img = bpy.data.images.new(f"Tex_{prefix}_Rock_Normal", width=size, height=size)
    nrm_img.colorspace_settings.name = "Non-Color"
    nrm_img.pixels.foreach_set(nrm_rgba.ravel())
    nrm_img.pack()

    return alb_img, nrm_img


def create_rock_material(prefix: str, rock_style: str = "basalt") -> bpy.types.Material:
    alb_img, nrm_img = build_rock_textures(prefix, rock_style)
    mat = bpy.data.materials.new(f"Mat_{prefix}_basalt_wet_cliff")
    # Giữ backface culling tắt để vách đá dày dặn không bị hở góc nghiêng khi nhìn sát khe đá
    mat.use_backface_culling = False
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.86 if rock_style == "basalt" else 0.82
    if "Metallic" in bsdf.inputs:
        bsdf.inputs["Metallic"].default_value = 0.04

    tex_alb = nt.nodes.new("ShaderNodeTexImage")
    tex_alb.image = alb_img

    attr_vc = nt.nodes.new("ShaderNodeVertexColor")
    attr_vc.layer_name = "COLOR_0"

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    tex_nrm = nt.nodes.new("ShaderNodeTexImage")
    tex_nrm.image = nrm_img

    nrm_map = nt.nodes.new("ShaderNodeNormalMap")
    nrm_map.inputs["Strength"].default_value = 0.70

    nt.links.new(tex_alb.outputs["Color"], mix.inputs["A"])
    nt.links.new(attr_vc.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    nt.links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])
    nt.links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_water_materials(prefix: str) -> dict[str, bpy.types.Material]:
    def _make_simple_pbr(name: str, rgba: tuple[float, float, float, float], rough: float, metal: float, blend: bool) -> bpy.types.Material:
        mat = bpy.data.materials.new(name)
        mat.use_backface_culling = False
        if blend and hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = (rgba[0], rgba[1], rgba[2], 1.0)
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if blend and "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = rgba[3]
        if "Transmission Weight" in bsdf.inputs:
            bsdf.inputs["Transmission Weight"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    return {
        "waterfall": _make_simple_pbr(
            f"Mat_{prefix}_waterfall_foam_cascade_water",
            (0.84, 0.95, 0.98, 0.88),
            rough=0.22,
            metal=0.06,
            blend=True,
        ),
        "foam": _make_simple_pbr(
            f"Mat_{prefix}_plunge_foam_waterfall",
            (0.92, 0.97, 1.00, 0.86),
            rough=0.28,
            metal=0.02,
            blend=True,
        ),
        "pool": _make_simple_pbr(
            f"Mat_{prefix}_water_emerald_plunge_pool",
            (0.022, 0.118, 0.128, 0.90),
            rough=0.14,
            metal=0.18,
            blend=True,
        ),
    }


# ---------------------------------------------------------------------------
# 4. KDTree bảo vệ công trình kiến trúc giữ lại
# ---------------------------------------------------------------------------
def build_kept_kdtree(kept_objs: list[bpy.types.Object]) -> tuple[KDTree | None, list[Vector]]:
    pts: list[Vector] = []
    for obj in kept_objs:
        if obj.type != "MESH":
            continue
        mw = obj.matrix_world
        me = obj.data
        verts = me.vertices
        for poly in me.polygons:
            c = mw @ poly.center
            pts.append(c)
            for li in poly.loop_indices:
                v = mw @ verts[me.loops[li].vertex_index].co
                pts.append(v)
                pts.append(0.5 * (v + c))
    if not pts:
        return None, []
    kd = KDTree(len(pts))
    for i, p in enumerate(pts):
        kd.insert(p, i)
    kd.balance()
    return kd, pts


def apply_structure_clearance(
    bm: bmesh.types.BMesh,
    kd: KDTree | None,
    pts: list[Vector],
    clearance_xy: float = 2.6,
    headroom_m: float = 3.8,
) -> None:
    if kd is None:
        return
    kd2 = KDTree(len(pts))
    for i, p in enumerate(pts):
        kd2.insert(Vector((p.x, p.y, 0.0)), i)
    kd2.balance()

    for v in bm.verts:
        q2 = Vector((v.co.x, v.co.y, 0.0))
        hits = kd2.find_range(q2, clearance_xy)
        if not hits:
            continue
        min_dist = clearance_xy
        push_target_z = None
        for _, idx, dist in hits:
            sp = pts[idx]
            if sp.z - 0.35 <= v.co.z <= sp.z + headroom_m:
                cand_z = sp.z - 0.65
                if push_target_z is None or cand_z < push_target_z:
                    push_target_z = cand_z
                if dist < min_dist:
                    min_dist = dist
        if push_target_z is not None and v.co.z > push_target_z:
            w = 1.0 - smoothstep(0.45 * clearance_xy, clearance_xy, min_dist)
            v.co.z = v.co.z * (1.0 - w) + push_target_z * w


# ---------------------------------------------------------------------------
# 5. Điêu khắc Vách Đá Hẻm Thác Phân Tầng (pháp tuyến chuẩn + kín đáy -5.0m)
# ---------------------------------------------------------------------------
def _eval_band_spine(pts_xz: list[tuple[float, float]], y_tops: list[float], t: float) -> tuple[float, float, float, float, float]:
    n_seg = len(pts_xz) - 1
    u = max(0.0, min(float(n_seg) - 1e-6, t * n_seg))
    idx = int(math.floor(u))
    lt = u - idx
    x0, z0 = pts_xz[idx]
    x1, z1 = pts_xz[idx + 1]
    xm = x0 + (x1 - x0) * lt
    zm = z0 + (z1 - z0) * lt
    ym = y_tops[idx] + (y_tops[idx + 1] - y_tops[idx]) * lt
    dx = x1 - x0
    dz = z1 - z0
    ln = max(1e-6, math.hypot(dx, dz))
    tx, tz = dx / ln, dz / ln
    nx, nz = -tz, tx
    return xm, zm, ym, nx, nz


def sculpt_cliff_band_bmesh(
    bm: bmesh.types.BMesh,
    sampler: BlenderDEMSampler,
    pts_xz: list[tuple[float, float]],
    y_tops: list[float],
    y_bot_global: float,
    front_reach: float,
    back_depth: float,
    n_steps: int,
    overhang_profile: list[float] | None,
    seed_str: str,
    nu: int = 56,
    nv: int = 24,
    noise_amp: float = 2.4,
    strata_amp: float = 0.85,
) -> tuple[dict[int, float], dict[int, float]]:
    """
    Điêu khắc một dải vách đá hẻm thác nhiều tầng giật cấp liên tục.
    Khắc phục triệt để lỗi lật pháp tuyến: tự tính chiều winding chuẩn hướng ra mặt trước (+nx, -nz) và hướng lên (+Z).
    """
    rng = hash_rng(seed_str)
    seed_off = Vector((float(rng.uniform(-50, 50)), float(rng.uniform(-50, 50)), float(rng.uniform(-50, 50))))

    grid_verts: list[list[bmesh.types.BMVert]] = []
    crevice_local: dict[int, float] = {}
    ao_local: dict[int, float] = {}
    expected_out_dirs: list[list[Vector]] = []

    for j in range(nv):
        tv = j / float(nv - 1)
        row_v: list[bmesh.types.BMVert] = []
        row_dirs: list[Vector] = []
        for i in range(nu):
            tu = i / float(nu - 1)
            xm, zm, y_top, nx, nz = _eval_band_spine(pts_xz, y_tops, tu)
            dem_here = sampler.sample(xm, zm)
            y_deep = min(y_bot_global, dem_here) - 5.0

            if tv <= 0.20:
                bk = (0.20 - tv) / 0.20
                fwd = -back_depth * bk
                y_nom = y_top - bk * max(5.0, (y_top - dem_here) + 5.0)
                ao_base = 0.74
                strata_w = 0.30
                out_dir = Vector((0.0, 0.0, 1.0))
            else:
                tf = (tv - 0.20) / 0.80
                if n_steps >= 2:
                    step_phase = tf * n_steps
                    s_idx = int(math.floor(step_phase))
                    s_frac = step_phase - s_idx
                    smooth_step = s_idx + smoothstep(0.15, 0.90, s_frac) * 0.96
                    y_frac = min(1.0, smooth_step / float(n_steps))
                    ledge_fwd = (s_idx + smoothstep(0.0, 0.38, s_frac) * 0.45) / float(n_steps)
                else:
                    y_frac = tf
                    ledge_fwd = tf ** 0.75

                if overhang_profile is not None:
                    p_f = tf * (len(overhang_profile) - 1)
                    i0 = min(len(overhang_profile) - 1, int(math.floor(p_f)))
                    i1 = min(len(overhang_profile) - 1, i0 + 1)
                    fr = p_f - i0
                    fwd = (overhang_profile[i0] * (1.0 - fr) + overhang_profile[i1] * fr) * front_reach
                else:
                    fwd = ledge_fwd * front_reach

                y_nom = y_top + (y_deep - y_top) * y_frac
                if j == nv - 1:
                    y_nom = min(y_bot_global, sampler.sample(xm + nx * fwd, zm + nz * fwd)) - 5.2
                ao_base = 0.84 - 0.32 * tf
                strata_w = 1.0
                out_dir = Vector((nx, -nz, 0.35)).normalized()

            end_taper = smoothstep(0.0, 0.10, tu) * (1.0 - smoothstep(0.90, 1.0, tu))
            if end_taper < 0.99:
                y_nom = y_nom * end_taper + (min(y_bot_global, dem_here) - 5.0) * (1.0 - end_taper)

            wx_g = xm + nx * fwd
            wz_g = zm + nz * fwd
            wy_g = y_nom
            p_bl = gltf_to_bl(wx_g, wy_g, wz_g)

            if j not in (0, nv - 1):
                p_n = (p_bl + seed_off) * 0.055
                n_macro = noise.multi_fractal(p_n, 1.0, 2.0, 3)
                n_detail = noise.turbulence_vector(p_bl * 0.16 + seed_off, 3, False)
                ridge_v, crev_v = voronoi_crevice_factor(p_bl + seed_off * 0.4, 0.14)

                strata = math.sin(p_bl.z * 1.40 + n_macro * 1.4) * strata_amp * strata_w
                disp_out = (n_macro - 0.45) * noise_amp + (ridge_v - 0.35) * (noise_amp * 0.78) - crev_v * (noise_amp * 0.75) + strata
                disp_out *= (0.35 + 0.65 * end_taper)

                p_bl.x += nx * disp_out + n_detail.x * (noise_amp * 0.28)
                p_bl.y += (-nz) * disp_out + n_detail.y * (noise_amp * 0.28)
                p_bl.z += n_detail.z * (noise_amp * 0.36) + strata * 0.35
            else:
                crev_v = 0.65

            v_bm = bm.verts.new(p_bl)
            bm.verts.ensure_lookup_table()
            row_v.append(v_bm)
            row_dirs.append(out_dir)
            vid = len(bm.verts) - 1
            crevice_local[vid] = float(crev_v)
            ao_local[vid] = float(max(0.22, ao_base * (1.0 - 0.55 * crev_v)))
        grid_verts.append(row_v)
        expected_out_dirs.append(row_dirs)

    band_faces: list[bmesh.types.BMFace] = []
    for j in range(nv - 1):
        for i in range(nu - 1):
            v00 = grid_verts[j][i]
            v10 = grid_verts[j][i + 1]
            v01 = grid_verts[j + 1][i]
            v11 = grid_verts[j + 1][i + 1]
            # Triangulate quad mượt mà theo đường chéo thay vì quad thô để tạo nếp đá chéo tự nhiên
            f1 = bm.faces.new((v00, v10, v11))
            f2 = bm.faces.new((v00, v11, v01))
            f1.normal_update()
            f2.normal_update()
            exp_d = expected_out_dirs[j][i]
            if f1.normal.dot(exp_d) < 0.0:
                f1.normal_flip()
            if f2.normal.dot(exp_d) < 0.0:
                f2.normal_flip()
            band_faces.extend((f1, f2))

    # Kiểm tra thống nhất hướng mặt trong từng dải vách
    bmesh.ops.recalc_face_normals(bm, faces=band_faces)
    # Bảo đảm hướng trung bình của dải vách hướng ra phía trước/trên
    mid_f = band_faces[len(band_faces) // 2]
    mid_f.normal_update()
    mid_exp = expected_out_dirs[nv // 2][nu // 2]
    if mid_f.normal.dot(mid_exp) < 0.0:
        bmesh.ops.reverse_faces(bm, faces=band_faces)

    return crevice_local, ao_local


def add_sculpted_boulder(
    bm: bmesh.types.BMesh,
    center_gltf: tuple[float, float, float],
    scale_xyz: tuple[float, float, float],
    yaw_rad: float,
    seed_str: str,
    y_clamp_bot: float,
    subdiv: int = 3,
    is_elephant_rock: bool = False,
) -> tuple[dict[int, float], dict[int, float]]:
    """
    Điêu khắc tảng đá bazan/granit tự nhiên (Icosphere subdiv 2-3 -> Voronoi Cleaving + Noise),
    đảm bảo chân tảng đá cắm sâu xuống đáy (không bao giờ treo lơ lửng).
    """
    rng = hash_rng(seed_str)
    temp_bm = bmesh.new()
    bmesh.ops.create_icosphere(temp_bm, subdivisions=subdiv, radius=1.0)

    seed_off = Vector((float(rng.uniform(-40, 40)), float(rng.uniform(-40, 40)), float(rng.uniform(-40, 40))))
    sx, sy, sz = scale_xyz
    cy, s_y = math.cos(yaw_rad), math.sin(yaw_rad)
    c_bl = gltf_to_bl(*center_gltf)

    cleave_n1 = Vector((float(rng.uniform(-0.8, 0.8)), float(rng.uniform(-0.8, 0.8)), float(rng.uniform(0.3, 0.9)))).normalized()
    cleave_d1 = float(rng.uniform(0.48, 0.76))
    cleave_n2 = Vector((float(rng.uniform(-0.9, 0.9)), float(rng.uniform(-0.9, 0.9)), float(rng.uniform(0.1, 0.6)))).normalized()
    cleave_d2 = float(rng.uniform(0.52, 0.80))
    cleave_n3 = Vector((float(rng.uniform(-0.9, 0.9)), float(rng.uniform(-0.9, 0.9)), float(rng.uniform(-0.2, 0.5)))).normalized()
    cleave_d3 = float(rng.uniform(0.55, 0.82))

    crev_map: dict[int, float] = {}
    ao_map: dict[int, float] = {}

    fac_amp = 0.28 if is_elephant_rock else 0.45
    noise_amp = 0.20 if is_elephant_rock else 0.34

    new_verts: list[bmesh.types.BMVert] = []
    base_idx = len(bm.verts)

    for tv in temp_bm.verts:
        p = tv.co.copy()
        d1 = p.dot(cleave_n1)
        if d1 > cleave_d1:
            p -= cleave_n1 * (d1 - cleave_d1) * 0.78
        d2 = p.dot(cleave_n2)
        if d2 > cleave_d2:
            p -= cleave_n2 * (d2 - cleave_d2) * 0.72
        d3 = p.dot(cleave_n3)
        if d3 > cleave_d3:
            p -= cleave_n3 * (d3 - cleave_d3) * 0.68

        if p.z > 0.52:
            p.z = 0.52 + (p.z - 0.52) * 0.48

        ridge, crev = voronoi_crevice_factor(p + seed_off * 0.15, 2.35)
        n_m = noise.multi_fractal(p * 1.95 + seed_off, 1.0, 2.0, 3)
        strata = math.sin(p.z * 8.5 + n_m * 1.8) * 0.08

        radial = 1.0 + (ridge - 0.42) * fac_amp + (n_m - 0.45) * noise_amp - crev * 0.24 + strata
        p *= max(0.52, radial)

        lx = p.x * sx
        ly = p.y * sz
        lz = p.z * sy

        # Kéo chân đế các đỉnh nửa dưới cắm xuống sâu tới y_clamp_bot để không bao giờ lơ lửng
        if p.z < -0.35:
            skirt_t = 1.0 - smoothstep(-0.92, -0.35, p.z)
            # Hơi loe chân đá 10% khi cắm vào đất
            lx *= (1.0 + 0.10 * skirt_t)
            ly *= (1.0 + 0.10 * skirt_t)
            lz_world = c_bl.z + lz
            lz = (lz_world * (1.0 - skirt_t) + y_clamp_bot * skirt_t) - c_bl.z

        rx = lx * cy - ly * s_y
        ry = lx * s_y + ly * cy
        wp = Vector((c_bl.x + rx, c_bl.y + ry, c_bl.z + lz))
        if wp.z < y_clamp_bot:
            wp.z = y_clamp_bot

        nv = bm.verts.new(wp)
        new_verts.append(nv)
        vid = base_idx + len(new_verts) - 1
        crev_map[vid] = float(crev)
        h_norm = smoothstep(-0.85, 0.55, p.z)
        ao_map[vid] = float(max(0.24, (0.42 + 0.52 * h_norm) * (1.0 - 0.45 * crev)))

    temp_bm.verts.ensure_lookup_table()
    b_faces = []
    for tf in temp_bm.faces:
        nf = bm.faces.new([new_verts[tv.index] for tv in tf.verts])
        b_faces.append(nf)
    bmesh.ops.recalc_face_normals(bm, faces=b_faces)
    temp_bm.free()
    bm.verts.ensure_lookup_table()
    return crev_map, ao_map


# ---------------------------------------------------------------------------
# 6. Hoàn thiện Mesh Đá: Edge Split (~38°) + UV + COLOR_0
# ---------------------------------------------------------------------------
def finalize_rock_object(
    name: str,
    bm: bmesh.types.BMesh,
    mat: bpy.types.Material,
    crevice_by_pos: KDTree,
    crevice_vals: list[tuple[float, float]],
    water_level_bl: float,
    rock_style: str,
    seed_str: str,
) -> bpy.types.Object:
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.04)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    for poly in mesh.polygons:
        poly.use_smooth = True

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)

    # Edge Split ~34-38 độ tạo sớ đá tự nhiên sắc nét (tránh tròn mịn thạch cao)
    mod = obj.modifiers.new(name="BasaltEdgeSplit", type="EDGE_SPLIT")
    mod.split_angle = math.radians(36.0)
    mod.use_edge_angle = True
    with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
        bpy.ops.object.modifier_apply(modifier=mod.name)

    mesh = obj.data
    mesh.update()

    uv_layer = mesh.uv_layers.get("UVMap") or mesh.uv_layers.new(name="UVMap")
    inv_scale = 1.0 / 2.8
    verts = mesh.vertices
    loops = mesh.loops
    for poly in mesh.polygons:
        pn = poly.normal
        ax, ay, az = abs(pn.x), abs(pn.y), abs(pn.z)
        for li in poly.loop_indices:
            co = verts[loops[li].vertex_index].co
            if az >= ax and az >= ay:
                uv_layer.data[li].uv = (co.x * inv_scale, co.y * inv_scale)
            elif ax >= ay and ax >= az:
                uv_layer.data[li].uv = (co.y * inv_scale, co.z * inv_scale)
            else:
                uv_layer.data[li].uv = (co.x * inv_scale, co.z * inv_scale)

    ca = mesh.color_attributes.get("COLOR_0")
    if ca is None:
        ca = mesh.color_attributes.new(name="COLOR_0", type="BYTE_COLOR", domain="CORNER")

    rng = hash_rng(f"vc_{seed_str}")
    vc_off = Vector((float(rng.uniform(-20, 20)), float(rng.uniform(-20, 20)), float(rng.uniform(-20, 20))))

    # Linear RGB chuẩn bazan ướt sẫm Đà Lạt (khử bạc trắng đá vôi)
    if rock_style == "granite":
        rock_dry = (0.085, 0.085, 0.088)
        rock_wet = (0.028, 0.030, 0.034)
    else:
        rock_dry = (0.075, 0.080, 0.090)
        rock_wet = (0.025, 0.028, 0.032)
    crevice_col = (0.020, 0.022, 0.026)
    moss_col = (0.040, 0.135, 0.045)

    for poly in mesh.polygons:
        pn = poly.normal
        up_n = pn.z  # normal_gltf.y == pn.z trong Blender
        moss_slope = smoothstep(0.45, 0.72, up_n)
        for li in poly.loop_indices:
            v = verts[loops[li].vertex_index]
            co = v.co
            _, idx, _ = crevice_by_pos.find(co)
            crev_v, ao_v = crevice_vals[idx]

            mn = 0.5 + 0.5 * noise.noise((co + vc_off) * 0.26)
            mn_fine = 0.5 + 0.5 * noise.noise((co - vc_off) * 0.78)
            moss_mask = moss_slope * smoothstep(0.30, 0.68, mn * 0.65 + mn_fine * 0.35)

            h_above = co.z - water_level_bl
            wet_mask = 1.0 - smoothstep(-0.4, 2.8, h_above)
            submerged = 1.0 - smoothstep(-0.6, 0.4, h_above)
            moss_mask *= (1.0 - 0.85 * submerged)

            base_r = rock_dry[0] * (1.0 - wet_mask) + rock_wet[0] * wet_mask
            base_g = rock_dry[1] * (1.0 - wet_mask) + rock_wet[1] * wet_mask
            base_b = rock_dry[2] * (1.0 - wet_mask) + rock_wet[2] * wet_mask

            # Pha tối khe nứt theo crevice_col (0.02, 0.022, 0.026)
            crev_mix = smoothstep(0.35, 0.85, crev_v) * 0.85 + (1.0 - ao_v) * 0.35
            crev_mix = max(0.0, min(0.90, crev_mix))
            base_r = base_r * (1.0 - crev_mix) + crevice_col[0] * crev_mix
            base_g = base_g * (1.0 - crev_mix) + crevice_col[1] * crev_mix
            base_b = base_b * (1.0 - crev_mix) + crevice_col[2] * crev_mix

            # Trộn mảng rêu xanh đậm (0.04, 0.135, 0.045) lên mặt hướng lên (normal.y > 0.45)
            mr = moss_col[0] * (0.88 + 0.24 * mn_fine)
            mg = moss_col[1] * (0.88 + 0.24 * mn_fine)
            mb = moss_col[2] * (0.88 + 0.24 * mn_fine)
            r = base_r * (1.0 - moss_mask) + mr * moss_mask
            g = base_g * (1.0 - moss_mask) + mg * moss_mask
            b = base_b * (1.0 - moss_mask) + mb * moss_mask

            var_shade = 0.88 + 0.22 * mn
            ca.data[li].color = (
                max(0.015, min(0.35, r * var_shade)),
                max(0.015, min(0.35, g * var_shade)),
                max(0.015, min(0.35, b * var_shade)),
                1.0,
            )

    return obj


# ---------------------------------------------------------------------------
# 7. Sinh Thác Đổ Đứng Bám Vách Đá (BVHTree Raycast), Bọt Trắng & Vũng Hồ
# ---------------------------------------------------------------------------
def build_conforming_waterfall_object(
    name: str,
    streams_spec: list[dict[str, Any]],
    rock_obj: bpy.types.Object,
    mat: bpy.types.Material,
    seed_str: str,
) -> bpy.types.Object:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    bvh = BVHTree.FromObject(rock_obj, depsgraph)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    rng = hash_rng(f"wf_{seed_str}")

    for si, st in enumerate(streams_spec):
        top_bl = gltf_to_bl(*st["top"])
        dx, dz = st["dir"]
        ln = max(1e-6, math.hypot(dx, dz))
        dir_xy = Vector((dx / ln, -dz / ln, 0.0))
        right_xy = Vector((-dir_xy.y, dir_xy.x, 0.0))

        w0 = float(st["w0"])
        w1 = float(st["w1"])
        drop_h = float(st["drop"])
        fwd_len = float(st["fwd"])
        min_clear = float(st.get("min_clear", 0.35))
        conform = bool(st.get("conform", True))
        nu = int(st.get("nu", 14))
        nv = int(st.get("nv", 28))
        phase = float(rng.uniform(0.0, 6.28))

        grid: list[list[bmesh.types.BMVert]] = []
        v_coords: list[list[tuple[float, float]]] = []

        cum_len = [0.0] * nv
        prev_c = None
        for j in range(nv):
            tv = j / float(nv - 1)
            fwd = fwd_len * (0.28 * tv + 0.72 * (tv ** 0.85))
            ydrop = drop_h * (0.18 * tv + 0.82 * (tv ** 1.38))
            c = top_bl + dir_xy * fwd + Vector((0.0, 0.0, -ydrop))
            if prev_c is not None:
                cum_len[j] = cum_len[j - 1] + (c - prev_c).length
            prev_c = c

        for j in range(nv):
            tv = j / float(nv - 1)
            w = w0 + (w1 - w0) * (tv ** 0.65)
            # Làm mép thác lượn nhấp nhô tự nhiên (không phẳng hình chữ nhật)
            edge_wob = 1.0 + 0.12 * math.sin(tv * 11.0 + phase)
            w *= edge_wob
            fwd = fwd_len * (0.28 * tv + 0.72 * (tv ** 0.85))
            ydrop = drop_h * (0.18 * tv + 0.82 * (tv ** 1.38))
            sway = 0.38 * math.sin(tv * 5.0 + phase) * tv
            row: list[bmesh.types.BMVert] = []
            uv_row: list[tuple[float, float]] = []

            for i in range(nu):
                tu = (i / float(nu - 1)) - 0.5
                edge_taper = 1.0 - 3.6 * (tu * tu)
                ripple = 0.28 * math.sin(tu * 15.0 + tv * 9.0 + phase) * max(0.0, edge_taper)
                p = top_bl + dir_xy * (fwd + max(0.0, edge_taper) * 0.32 + ripple) + right_xy * (tu * w + sway) + Vector((0.0, 0.0, -ydrop))

                if conform:
                    ray_orig = p + dir_xy * 7.0 + Vector((0.0, 0.0, 0.6))
                    ray_dir = (-dir_xy * 0.90 + Vector((0.0, 0.0, -0.43))).normalized()
                    hit_loc, _, _, hit_d = bvh.ray_cast(ray_orig, ray_dir, 16.0)
                    if hit_loc is not None and hit_d < 14.0:
                        p_rock = hit_loc + dir_xy * (min_clear + max(0.0, edge_taper) * 0.25) + Vector((0.0, 0.0, 0.16))
                        signed_ahead = (p - hit_loc).dot(dir_xy)
                        if signed_ahead < min_clear:
                            p = p_rock
                        elif signed_ahead > 2.0:
                            p = hit_loc + dir_xy * 1.9 + Vector((0.0, 0.0, (p.z - hit_loc.z) * 0.25))
                    else:
                        near_loc, near_n, _, _ = bvh.find_nearest(p, 1.5)
                        if near_loc is not None and near_n is not None:
                            if (p - near_loc).dot(near_n) < min_clear:
                                p = near_loc + near_n * min_clear

                row.append(bm.verts.new(p))
                uv_row.append((i / float(nu - 1), cum_len[j] / 4.0))
            grid.append(row)
            v_coords.append(uv_row)

        for j in range(nv - 1):
            for i in range(nu - 1):
                v00, v10 = grid[j][i], grid[j][i + 1]
                v01, v11 = grid[j + 1][i], grid[j + 1][i + 1]
                f1 = bm.faces.new((v00, v01, v11))
                f2 = bm.faces.new((v00, v11, v10))
                f1.smooth = True
                f2.smooth = True
                f1.loops[0][uv_layer].uv = v_coords[j][i]
                f1.loops[1][uv_layer].uv = v_coords[j + 1][i]
                f1.loops[2][uv_layer].uv = v_coords[j + 1][i + 1]
                f2.loops[0][uv_layer].uv = v_coords[j][i]
                f2.loops[1][uv_layer].uv = v_coords[j + 1][i + 1]
                f2.loops[2][uv_layer].uv = v_coords[j][i + 1]

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def build_pool_or_foam_object(
    name: str,
    discs_spec: list[dict[str, Any]],
    mat: bpy.types.Material,
    seed_str: str,
    rock_obj: bpy.types.Object | None = None,
    is_foam: bool = False,
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    rng = hash_rng(f"pool_{seed_str}")

    bvh = None
    if rock_obj is not None and not is_foam:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        bvh = BVHTree.FromObject(rock_obj, depsgraph)

    for di, spec in enumerate(discs_spec):
        cx, cz = spec["xz"]
        y_w = float(spec["y"])
        rx = float(spec["rx"])
        rz = float(spec["rz"])
        yaw = float(spec.get("yaw", 0.0))
        dome_y = float(spec.get("dome_y", 0.0))
        cy, sy = math.cos(yaw), math.sin(yaw)

        n_rings = 8 if not is_foam else 6
        n_ang = 32 if not is_foam else 28

        c_bl = gltf_to_bl(cx, y_w + dome_y, cz)
        vc = bm.verts.new(c_bl)
        rings: list[list[bmesh.types.BMVert]] = []

        for r_i in range(1, n_rings + 1):
            tr = r_i / float(n_rings)
            ring_v: list[bmesh.types.BMVert] = []
            for a_i in range(n_ang):
                ang = 2.0 * math.pi * a_i / float(n_ang)
                wob = 1.0 + 0.14 * math.sin(ang * 5.0 + r_i * 1.4 + di) + float(rng.uniform(-0.04, 0.04))
                lx = math.cos(ang) * rx * tr * wob
                lz = math.sin(ang) * rz * tr * wob
                wx = cx + lx * cy + lz * sy
                wz = cz - lx * sy + lz * cy
                wy = y_w + dome_y * (1.0 - tr * 0.88) + (0.07 * math.sin(ang * 7.0 + tr * 6.0) if is_foam else 0.0)
                p = gltf_to_bl(wx, wy, wz)

                if bvh is not None and tr > 0.60:
                    dir_out = Vector((p.x - c_bl.x, p.y - c_bl.y, 0.0))
                    dist_out = dir_out.length
                    if dist_out > 0.5:
                        hit_loc, _, _, hit_d = bvh.ray_cast(Vector((c_bl.x, c_bl.y, c_bl.z + 0.15)), dir_out.normalized(), dist_out + 1.5)
                        if hit_loc is not None and hit_d < dist_out + 0.6:
                            safe_d = min(dist_out, hit_d + 0.85)
                            p = Vector((c_bl.x, c_bl.y, p.z)) + dir_out.normalized() * safe_d

                ring_v.append(bm.verts.new(p))
            rings.append(ring_v)

        for a_i in range(n_ang):
            an = (a_i + 1) % n_ang
            f = bm.faces.new((vc, rings[0][a_i], rings[0][an]))
            f.smooth = True
            for lp in f.loops:
                co = lp.vert.co
                lp[uv_layer].uv = (co.x / 4.0, co.y / 4.0)

        for r_i in range(1, n_rings):
            r0 = rings[r_i - 1]
            r1 = rings[r_i]
            for a_i in range(n_ang):
                an = (a_i + 1) % n_ang
                f = bm.faces.new((r0[a_i], r1[a_i], r1[an], r0[an]))
                f.smooth = True
                for lp in f.loops:
                    co = lp.vert.co
                    lp[uv_layer].uv = (co.x / 4.0, co.y / 4.0)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


# ---------------------------------------------------------------------------
# 8. Cập nhật đồng bộ assets/water_bodies/water_thac_*.glb
# ---------------------------------------------------------------------------
def sync_water_body_glb(
    water_path: pathlib.Path,
    clip_box_gltf: tuple[float, float, float, float],
    drop_legacy_boxes: tuple[str, ...],
) -> dict[str, Any]:
    if not water_path.exists():
        return {"file": water_path.name, "skipped": True}

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(water_path))

    xmin, xmax, zmin, zmax = clip_box_gltf
    to_delete = []
    for obj in list(bpy.data.objects):
        if obj.type != "MESH":
            continue
        low = obj.name.lower()
        if any(k in low for k in drop_legacy_boxes):
            to_delete.append(obj)
            continue

        me = obj.data
        mw = obj.matrix_world
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.faces.ensure_lookup_table()
        del_faces = []
        is_curtain = "waterfall_curtain" in low or "basalt_canyon" in low or "canyon_walkway" in low
        for f in bm.faces:
            c_bl = mw @ f.calc_center_median()
            xg, _, zg = bl_to_gltf(c_bl)
            pad = 24.0 if is_curtain else 6.0
            if (xmin - pad) <= xg <= (xmax + pad) and (zmin - pad) <= zg <= (zmax + pad):
                del_faces.append(f)

        if del_faces:
            bmesh.ops.delete(bm, geom=del_faces, context="FACES")
            bm.verts.ensure_lookup_table()
            loose_v = [v for v in bm.verts if not v.link_faces]
            if loose_v:
                bmesh.ops.delete(bm, geom=loose_v, context="VERTS")

        if len(bm.faces) == 0:
            bm.free()
            to_delete.append(obj)
            continue

        bm.to_mesh(me)
        bm.free()
        me.update()

        if not me.uv_layers:
            uv_l = me.uv_layers.new(name="UVMap")
            for poly in me.polygons:
                for li in poly.loop_indices:
                    co = me.vertices[me.loops[li].vertex_index].co
                    uv_l.data[li].uv = (co.x * 0.25, co.y * 0.25)

    for obj in to_delete:
        bpy.data.objects.remove(obj, do_unlink=True)

    for mat in bpy.data.materials:
        mn = mat.name.lower()
        if mat.node_tree:
            for node in mat.node_tree.nodes:
                if node.type == "BSDF_PRINCIPLED":
                    if "Transmission Weight" in node.inputs:
                        node.inputs["Transmission Weight"].default_value = 0.0
                    if "foam" in mn:
                        node.inputs["Base Color"].default_value = (0.042, 0.165, 0.175, 1.0)
                        node.inputs["Roughness"].default_value = 0.22
                    elif "water" in mn:
                        node.inputs["Base Color"].default_value = (0.015, 0.115, 0.135, 1.0)
                        node.inputs["Roughness"].default_value = 0.16

    bpy.ops.outliner.orphans_purge(do_recursive=True)
    bpy.ops.export_scene.gltf(
        filepath=str(water_path),
        export_format="GLB",
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
        export_materials="EXPORT",
        export_apply=True,
    )
    return {"file": water_path.name, "size_bytes": water_path.stat().st_size, "deleted_objs": len(to_delete)}


# ---------------------------------------------------------------------------
# 9. Cấu hình điêu khắc chi tiết cho 4 thác nước Đà Lạt
# ---------------------------------------------------------------------------
def build_waterfall_asset(cfg: dict[str, Any], sampler: BlenderDEMSampler) -> dict[str, Any]:
    glb_path: pathlib.Path = cfg["path"]
    prefix: str = cfg["prefix"]
    key: str = cfg["key"]
    rock_style: str = cfg["rock_style"]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))

    kept_objs: list[bpy.types.Object] = []
    removed_names: list[str] = []
    old_min_y_gltf = 1e9

    for obj in list(bpy.data.objects):
        if obj.type != "MESH":
            continue
        low = obj.name.lower()
        is_drop = any(pat in low for pat in DROP_PATTERNS) or any(extra in low for extra in cfg.get("extra_drops", ()))
        if is_drop:
            mw = obj.matrix_world
            for v in obj.data.vertices:
                _, yg, _ = bl_to_gltf(mw @ v.co)
                if yg < old_min_y_gltf:
                    old_min_y_gltf = yg
            removed_names.append(obj.name)
            bpy.data.objects.remove(obj, do_unlink=True)
        else:
            for mat in obj.data.materials:
                if mat and mat.node_tree:
                    for nd in mat.node_tree.nodes:
                        if nd.type == "BSDF_PRINCIPLED" and "Transmission Weight" in nd.inputs:
                            nd.inputs["Transmission Weight"].default_value = 0.0
            kept_objs.append(obj)

    # Xóa sạch mesh data cũ trước khi tạo tên mới (không sinh .001)
    bpy.ops.outliner.orphans_purge(do_recursive=True)

    if old_min_y_gltf > 1e8:
        old_min_y_gltf = cfg["fallback_bot_y"]

    kept_kd, kept_pts = build_kept_kdtree(kept_objs)

    bm = bmesh.new()
    all_crev: dict[int, float] = {}
    all_ao: dict[int, float] = {}

    for bi, band in enumerate(cfg["bands"]):
        c_loc, a_loc = sculpt_cliff_band_bmesh(
            bm=bm,
            sampler=sampler,
            pts_xz=band["pts"],
            y_tops=band["y_tops"],
            y_bot_global=old_min_y_gltf,
            front_reach=band["front_reach"],
            back_depth=band["back_depth"],
            n_steps=band.get("n_steps", 3),
            overhang_profile=band.get("overhang_profile"),
            seed_str=f"{key}_band_{bi}",
            nu=band.get("nu", 56),
            nv=band.get("nv", 24),
            noise_amp=band.get("noise_amp", 2.4),
            strata_amp=band.get("strata_amp", 0.85),
        )
        all_crev.update(c_loc)
        all_ao.update(a_loc)

    for oi, bd in enumerate(cfg["boulders"]):
        gx, gy, gz = bd["c"]
        dem_here = sampler.sample(gx, gz)
        y_clamp = min(old_min_y_gltf, dem_here) - 5.0
        c_loc, a_loc = add_sculpted_boulder(
            bm=bm,
            center_gltf=(gx, gy, gz),
            scale_xyz=bd["s"],
            yaw_rad=bd["yaw"],
            seed_str=f"{key}_boulder_{oi}",
            y_clamp_bot=y_clamp,
            subdiv=bd.get("subdiv", 3),
            is_elephant_rock=bd.get("elephant", False),
        )
        all_crev.update(c_loc)
        all_ao.update(a_loc)

    apply_structure_clearance(bm, kept_kd, kept_pts, clearance_xy=cfg.get("clearance_xy", 2.5), headroom_m=cfg.get("headroom_m", 3.8))

    bm.verts.ensure_lookup_table()
    crev_kd = KDTree(len(bm.verts))
    crev_vals: list[tuple[float, float]] = []
    for idx, v in enumerate(bm.verts):
        crev_kd.insert(v.co.copy(), idx)
        crev_vals.append((all_crev.get(idx, 0.2), all_ao.get(idx, 0.75)))
    crev_kd.balance()

    rock_mat = create_rock_material(prefix, rock_style=rock_style)
    water_mats = create_water_materials(prefix)

    pool_y_bl = float(cfg["pools"][0]["y"])
    rock_obj = finalize_rock_object(
        name=f"{prefix}_Basalt_Cliff_And_Boulders",
        bm=bm,
        mat=rock_mat,
        crevice_by_pos=crev_kd,
        crevice_vals=crev_vals,
        water_level_bl=pool_y_bl,
        rock_style=rock_style,
        seed_str=key,
    )

    waterfall_obj = build_conforming_waterfall_object(
        name=f"{prefix}_Waterfall_Cascades",
        streams_spec=cfg["streams"],
        rock_obj=rock_obj,
        mat=water_mats["waterfall"],
        seed_str=key,
    )

    foam_obj = build_pool_or_foam_object(
        name=f"{prefix}_Plunge_Foam_Apron",
        discs_spec=cfg["foams"],
        mat=water_mats["foam"],
        seed_str=f"{key}_foam",
        rock_obj=None,
        is_foam=True,
    )
    pool_obj = build_pool_or_foam_object(
        name=f"{prefix}_Plunge_Emerald_Pool",
        discs_spec=cfg["pools"],
        mat=water_mats["pool"],
        seed_str=f"{key}_pool",
        rock_obj=rock_obj,
        is_foam=False,
    )

    bpy.ops.outliner.orphans_purge(do_recursive=True)

    bpy.ops.export_scene.gltf(
        filepath=str(glb_path),
        export_format="GLB",
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="MATERIAL",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=80,
        export_apply=True,
    )

    total_tris = 0
    for o in bpy.data.objects:
        if o.type == "MESH":
            for p in o.data.polygons:
                total_tris += max(1, len(p.vertices) - 2)

    return {
        "file": glb_path.name,
        "kept_objects": [o.name for o in kept_objs],
        "removed_objects": removed_names,
        "sculpted_tris_total": total_tris,
        "size_bytes": glb_path.stat().st_size,
        "rock_tris": sum(max(1, len(p.vertices) - 2) for p in rock_obj.data.polygons),
        "waterfall_tris": sum(max(1, len(p.vertices) - 2) for p in waterfall_obj.data.polygons),
        "pool_tris": sum(max(1, len(p.vertices) - 2) for p in pool_obj.data.polygons),
        "foam_tris": sum(max(1, len(p.vertices) - 2) for p in foam_obj.data.polygons),
    }


def _cluster_boulders(anchors: list[tuple[float, float, float, float, float, float, bool]], seed_str: str, subdiv_main: int = 3) -> list[dict[str, Any]]:
    """Sinh cụm tảng đá lớn - vừa - nhỏ tự nhiên bố trí dọc chân vách, bờ hồ & lòng suối."""
    rng = hash_rng(seed_str)
    out: list[dict[str, Any]] = []
    for cx, cy, cz, sx, sy, sz, is_ele in anchors:
        out.append({
            "c": (cx, cy, cz),
            "s": (sx, sy, sz),
            "yaw": float(rng.uniform(0, 6.28)),
            "subdiv": subdiv_main,
            "elephant": is_ele,
        })
        for k in range(3):
            ang = float(rng.uniform(0, 6.28))
            dist = (0.58 + 0.28 * k) * max(sx, sz)
            sc = 0.58 - 0.13 * k
            out.append({
                "c": (cx + math.cos(ang) * dist, cy - sy * (0.28 + 0.14 * k), cz + math.sin(ang) * dist),
                "s": (sx * sc * float(rng.uniform(0.85, 1.15)), sy * sc * float(rng.uniform(0.75, 1.05)), sz * sc * float(rng.uniform(0.85, 1.15))),
                "yaw": float(rng.uniform(0, 6.28)),
                "subdiv": 2,
                "elephant": is_ele,
            })
    return out


def get_configs() -> list[dict[str, Any]]:
    # 1. THÁC DATANLA (Góc QA: [395, -42, 4285] -> [497, -88, 4160])
    # Gom thác tập trung chảy tầng liên hoàn qua lòng khe suối trung tâm (x=482..506), dốc đứng hơn, tránh băng ngang cầu gỗ
    datanla_anchors = [
        (444, -93, 4128, 8.8, 6.8, 8.0, False),
        (536, -93, 4132, 9.0, 7.0, 8.2, False),
        (450, -102.0, 4176, 7.4, 3.2, 7.0, False),
        (532, -102.0, 4178, 7.6, 3.2, 7.2, False),
        (468, -103.5, 4196, 6.4, 2.2, 6.0, False),
        (522, -103.5, 4198, 6.6, 2.4, 6.2, False),
        (482, -104.2, 4212, 5.4, 1.8, 5.0, False),
        (510, -104.2, 4214, 5.6, 1.9, 5.2, False),
        (476, -94.0, 4136, 4.8, 3.2, 4.6, False),
        (516, -94.0, 4140, 4.8, 3.2, 4.6, False),
        (404, -90, 4080, 9.2, 6.0, 8.5, False),
        (578, -102, 4246, 9.2, 6.0, 8.5, False),
        (632, -106, 4300, 9.5, 6.2, 8.8, False),
    ]
    datanla_cfg = {
        "key": "datanla",
        "prefix": "Datanla",
        "rock_style": "basalt",
        "path": NW_DIR / "cliff_thac_datanla_alpine_coaster.glb",
        "water_path": WATER_DIR / "water_thac_datanla.glb",
        "water_clip_box": (418.0, 585.0, 4095.0, 4225.0),
        "water_drop_boxes": ("basalt_canyon_embankments",),
        "fallback_bot_y": -129.3,
        "extra_drops": ("columnar_basalt", "mossy_canyon", "plunge_water_foam"),
        "clearance_xy": 2.4,
        "headroom_m": 3.6,
        "bands": [
            # Vách chính 7 tầng dốc đứng hơn (front_reach=24m), tạo hẻm khe thác rõ ở trung tâm (x=482..506)
            {
                "pts": [(430, 4116), (464, 4106), (496, 4108), (536, 4118), (566, 4144), (586, 4180)],
                "y_tops": [-74.5, -72.8, -73.8, -74.5, -77.5, -81.0],
                "front_reach": 24.0,
                "back_depth": 18.0,
                "n_steps": 5,
                "nu": 72,
                "nv": 28,
                "noise_amp": 2.4,
                "strata_amp": 0.92,
            },
            # Cánh hẻm bờ Tây mở thoáng góc nhìn QA
            {
                "pts": [(434, 4196), (416, 4160), (402, 4125), (388, 4092)],
                "y_tops": [-98.5, -92.5, -85.5, -78.5],
                "front_reach": 12.0,
                "back_depth": 12.0,
                "n_steps": 2,
                "nu": 40,
                "nv": 18,
                "noise_amp": 1.8,
                "strata_amp": 0.60,
            },
            # Cánh hẻm bờ Đông
            {
                "pts": [(554, 4192), (584, 4228), (618, 4268), (650, 4305)],
                "y_tops": [-89.0, -95.0, -100.0, -105.0],
                "front_reach": 16.0,
                "back_depth": 14.0,
                "n_steps": 2,
                "nu": 40,
                "nv": 20,
                "noise_amp": 2.0,
                "strata_amp": 0.68,
            },
        ],
        "boulders": _cluster_boulders(datanla_anchors, "datanla_boulders_v29", subdiv_main=3),
        "pools": [
            {"xz": (494.0, 4190.0), "y": -103.5, "rx": 24.0, "rz": 18.0, "yaw": -0.22},
            {"xz": (494.0, 4158.0), "y": -103.3, "rx": 14.0, "rz": 11.0, "yaw": -0.18},
        ],
        "streams": [
            # Thác tầng liên hoàn tập trung theo khe suối trung tâm (tầng trên -> tầng giữa -> hồ đệm sau cầu -> luồn cầu ra hồ chính)
            {"top": (493.0, -75.2, 4114.0), "dir": (-0.06, 0.99), "w0": 5.2, "w1": 8.4, "drop": 14.8, "fwd": 15.0, "nu": 14, "nv": 26, "min_clear": 0.36},
            {"top": (486.0, -88.2, 4126.0), "dir": (-0.05, 0.99), "w0": 4.2, "w1": 6.8, "drop": 15.2, "fwd": 20.0, "nu": 12, "nv": 26, "min_clear": 0.36},
            {"top": (501.0, -88.4, 4127.0), "dir": (-0.02, 1.0), "w0": 4.5, "w1": 7.2, "drop": 15.0, "fwd": 21.0, "nu": 12, "nv": 26, "min_clear": 0.36},
            # Dòng xả tràn qua bậc đá dưới gầm cầu ra mặt hồ trước cầu (conform=False để không trèo lên sàn cầu)
            {"top": (494.0, -102.8, 4156.0), "dir": (-0.08, 0.99), "w0": 5.2, "w1": 7.4, "drop": 1.0, "fwd": 19.0, "nu": 12, "nv": 18, "conform": False},
        ],
        "foams": [
            {"xz": (494.0, 4147.0), "y": -103.0, "rx": 10.5, "rz": 6.0, "yaw": -0.15, "dome_y": 0.24},
            {"xz": (493.0, 4176.0), "y": -103.25, "rx": 8.5, "rz": 5.5, "yaw": -0.18, "dome_y": 0.22},
        ],
    }

    # 2. THÁC CAM LY (Góc QA: [-3145, 44, -865] -> [-3222, 18, -912])
    # Đá granit góc cạnh gồ ghề hơn, nâng mặt hồ y=18.30m nổi trên DEM, dòng thác chính tập trung đổ qua vách trung tâm
    camly_anchors = [
        (-3252, 18.4, -892, 4.6, 3.4, 4.0, False),
        (-3240, 18.6, -895, 4.2, 3.2, 4.2, False),
        (-3228, 18.2, -886, 4.8, 3.0, 4.0, False),
        (-3208, 18.2, -885, 4.6, 3.0, 4.2, False),
        (-3194, 18.4, -902, 4.5, 3.2, 3.8, False),
        (-3201, 18.8, -916, 4.5, 3.4, 4.0, False),
        (-3216, 18.3, -894, 3.0, 2.0, 2.8, False),
        (-3226, 18.3, -902, 2.8, 1.8, 2.6, False),
        (-3246, 19.2, -914, 3.8, 3.0, 3.4, False),
        (-3212, 19.0, -918, 3.6, 2.8, 3.4, False),
    ]
    camly_cfg = {
        "key": "camly",
        "prefix": "CamLy",
        "rock_style": "granite",
        "path": NW_DIR / "cliff_thac_cam_ly_heritage_gorge.glb",
        "water_path": WATER_DIR / "water_thac_cam_ly_phuong_5.glb",
        "water_clip_box": (-3285.0, -3170.0, -962.0, -868.0),
        "water_drop_boxes": ("basalt_canyon_embankments",),
        "fallback_bot_y": 12.6,
        "extra_drops": ("granite_cliff", "mossy_rock", "plunge_foam"),
        "clearance_xy": 2.4,
        "headroom_m": 3.8,
        "bands": [
            {
                "pts": [(-3262, -895), (-3250, -908), (-3236, -922), (-3220, -928), (-3205, -924), (-3192, -912)],
                "y_tops": [22.2, 24.0, 25.6, 25.2, 23.4, 21.0],
                "front_reach": 16.5,
                "back_depth": 11.0,
                "n_steps": 4,
                "nu": 84,
                "nv": 30,
                "noise_amp": 1.65,
                "strata_amp": 0.58,
            },
            {
                "pts": [(-3244, -885), (-3224, -882), (-3202, -888), (-3190, -902)],
                "y_tops": [20.2, 19.6, 19.4, 19.8],
                "front_reach": 7.5,
                "back_depth": 8.5,
                "n_steps": 2,
                "nu": 56,
                "nv": 22,
                "noise_amp": 1.35,
                "strata_amp": 0.42,
            },
        ],
        "boulders": _cluster_boulders(camly_anchors, "camly_boulders_v29", subdiv_main=3),
        "pools": [
            {"xz": (-3214.0, -903.0), "y": 18.30, "rx": 19.5, "rz": 14.5, "yaw": 0.48},
        ],
        "streams": [
            # Dòng thác chính tập trung đổ qua vách đá granit trung tâm Cam Ly
            {"top": (-3233.0, 24.2, -921.0), "dir": (0.74, 0.67), "w0": 5.2, "w1": 8.2, "drop": 6.0, "fwd": 16.5, "nu": 14, "nv": 28, "min_clear": 0.32},
            {"top": (-3224.0, 24.0, -923.0), "dir": (0.68, 0.73), "w0": 5.6, "w1": 8.8, "drop": 5.8, "fwd": 17.5, "nu": 14, "nv": 28, "min_clear": 0.32},
            {"top": (-3216.0, 23.2, -921.5), "dir": (0.60, 0.80), "w0": 3.8, "w1": 6.2, "drop": 5.0, "fwd": 15.0, "nu": 12, "nv": 24, "min_clear": 0.30},
        ],
        "foams": [
            {"xz": (-3220.0, -907.5), "y": 18.46, "rx": 7.2, "rz": 5.0, "yaw": 0.55, "dome_y": 0.18},
            {"xz": (-3212.0, -909.5), "y": 18.46, "rx": 5.4, "rz": 3.8, "yaw": 0.45, "dome_y": 0.16},
        ],
    }

    # 3. THÁC PRENN (Vách vòng cung hàm ếch, giữ thông thoáng hành lang sau thác)
    prenn_anchors = [
        (1218, -246, 6828, 8.5, 10.5, 7.8, False),
        (1304, -246, 6828, 8.5, 10.5, 7.8, False),
        (1214, -252, 6852, 8.2, 8.5, 7.6, False),
        (1312, -252, 6852, 8.2, 8.5, 7.6, False),
        (1238, -254, 6872, 6.8, 5.2, 6.2, False),
        (1288, -254, 6876, 6.8, 5.2, 6.2, False),
        (1172, -240, 6715, 10.5, 9.5, 9.5, False),
        (1425, -256, 7035, 10.5, 9.5, 9.5, False),
    ]
    prenn_cfg = {
        "key": "prenn",
        "prefix": "Prenn",
        "rock_style": "basalt",
        "path": NW_DIR / "cliff_thac_prenn_curtain_grotto.glb",
        "water_path": WATER_DIR / "water_thac_prenn.glb",
        "water_clip_box": (1205.0, 1325.0, 6805.0, 6885.0),
        "water_drop_boxes": (
            "basalt_canyon_embankments",
            "prenn_arch_basalt_waterfall_ledge",
            "prenn_behind_waterfall_promenade_walk",
            "prenn_plunge_pool_wooden_arch_bridge",
            "prenn_lakeside_wooden_boat_pavilion",
        ),
        "fallback_bot_y": -312.6,
        "extra_drops": ("horseshoe_columnar", "mossy_valley_flanks", "plunge_pool_white_foam"),
        "clearance_xy": 2.5,
        "headroom_m": 4.2,
        "bands": [
            {
                "pts": [(1216, 6824), (1240, 6815), (1262, 6813), (1284, 6816), (1306, 6826)],
                "y_tops": [-234.5, -231.0, -230.2, -231.8, -235.5],
                "front_reach": 16.5,
                "back_depth": 15.0,
                "n_steps": 3,
                "overhang_profile": [0.0, 0.35, 0.92, 0.88, 0.55, 0.22, 0.25, 0.45, 0.65],
                "nu": 72,
                "nv": 28,
                "noise_amp": 2.1,
                "strata_amp": 0.78,
            },
            {
                "pts": [(1232, 6835), (1212, 6785), (1182, 6735), (1145, 6685)],
                "y_tops": [-238.0, -232.0, -226.0, -222.0],
                "front_reach": 15.0,
                "back_depth": 14.0,
                "n_steps": 2,
                "nu": 46,
                "nv": 20,
                "noise_amp": 2.1,
                "strata_amp": 0.65,
            },
            {
                "pts": [(1355, 6848), (1395, 6912), (1435, 6990), (1468, 7095)],
                "y_tops": [-228.0, -234.0, -242.0, -248.0],
                "front_reach": 15.0,
                "back_depth": 14.0,
                "n_steps": 2,
                "nu": 46,
                "nv": 20,
                "noise_amp": 2.1,
                "strata_amp": 0.65,
            },
        ],
        "boulders": _cluster_boulders(prenn_anchors, "prenn_boulders_v29", subdiv_main=3),
        "pools": [
            {"xz": (1262.0, 6860.0), "y": -253.2, "rx": 28.0, "rz": 18.0, "yaw": 0.04},
        ],
        "streams": [
            # Rèm thác cong vồng gồm nhiều dải rẽ nhánh tự nhiên (thay cho 3 tấm phẳng đều)
            {"top": (1238.0, -235.2, 6833.0), "dir": (-0.06, 0.99), "w0": 4.8, "w1": 6.8, "drop": 18.4, "fwd": 22.0, "nu": 12, "nv": 26, "conform": False},
            {"top": (1251.0, -234.4, 6831.5), "dir": (-0.01, 1.0), "w0": 7.5, "w1": 9.8, "drop": 19.0, "fwd": 23.5, "nu": 14, "nv": 28, "conform": False},
            {"top": (1266.0, -234.0, 6831.0), "dir": (0.02, 1.0), "w0": 8.8, "w1": 11.2, "drop": 19.4, "fwd": 24.5, "nu": 14, "nv": 28, "conform": False},
            {"top": (1281.0, -234.8, 6832.2), "dir": (0.06, 0.99), "w0": 5.6, "w1": 7.8, "drop": 18.6, "fwd": 22.8, "nu": 12, "nv": 26, "conform": False},
            {"top": (1292.0, -236.0, 6834.0), "dir": (0.10, 0.99), "w0": 3.4, "w1": 5.2, "drop": 17.5, "fwd": 20.5, "nu": 10, "nv": 24, "conform": False},
        ],
        "foams": [
            {"xz": (1262.0, 6855.0), "y": -252.95, "rx": 16.5, "rz": 6.8, "yaw": 0.04, "dome_y": 0.25},
        ],
    }

    # 4. THÁC VOI LIÊNG RƠWOA (Đại vách đá bazan & Tảng đá Lưng Voi, tránh sàn cầu gỗ ở z=12895)
    voi_anchors = [
        (-12160, -553, 12904, 8.8, 5.2, 7.6, True),
        (-12138, -552, 12908, 9.4, 5.6, 8.2, True),
        (-12168, -554, 12920, 9.4, 5.0, 8.0, True),
        (-12126, -554, 12922, 9.0, 5.2, 7.8, True),
        (-12174, -546, 12872, 7.4, 6.8, 7.0, False),
        (-12114, -546, 12874, 7.6, 7.0, 7.2, False),
        (-12122, -550, 12890, 7.2, 5.2, 6.8, False),
        (-12164, -551, 12876, 5.2, 3.8, 5.0, False),
        (-12130, -551, 12876, 5.4, 3.8, 5.2, False),
    ]
    voi_cfg = {
        "key": "voi",
        "prefix": "ThacVoi",
        "rock_style": "basalt",
        "path": NW_DIR / "cliff_thac_voi_lieng_rowoa_canyon.glb",
        "water_path": WATER_DIR / "water_thac_voi_lam_ha.glb",
        "water_clip_box": (-12192.0, -12102.0, 12842.0, 12932.0),
        "water_drop_boxes": (
            "basalt_canyon_embankments",
            "thac_voi_main_basalt_cliff_wall",
            "elephant_rock_boulder",
            "thac_voi_bat_cave_wooden_walkway",
            "thac_voi_canyon_observation_bridge",
        ),
        "fallback_bot_y": -560.2,
        "extra_drops": ("basalt_columns", "elephant_boulders", "plunge_foam"),
        "clearance_xy": 2.5,
        "headroom_m": 4.0,
        "bands": [
            {
                "pts": [(-12182, 12854), (-12162, 12848), (-12144, 12847), (-12124, 12850), (-12106, 12860)],
                "y_tops": [-535.0, -532.5, -532.0, -534.0, -537.5],
                "front_reach": 18.0,
                "back_depth": 14.0,
                "n_steps": 3,
                "nu": 76,
                "nv": 28,
                "noise_amp": 2.2,
                "strata_amp": 0.85,
            },
            # Ghềnh đá ôm bờ Đông-Nam hồ Thác Voi
            {
                "pts": [(-12118, 12872), (-12110, 12895), (-12120, 12918)],
                "y_tops": [-544.0, -547.0, -550.0],
                "front_reach": 10.0,
                "back_depth": 10.0,
                "n_steps": 2,
                "nu": 42,
                "nv": 18,
                "noise_amp": 1.6,
                "strata_amp": 0.55,
            },
        ],
        "boulders": _cluster_boulders(voi_anchors, "voi_boulders_v29", subdiv_main=3),
        "pools": [
            {"xz": (-12146.0, 12886.0), "y": -556.2, "rx": 24.5, "rz": 16.0, "yaw": 0.0},
        ],
        "streams": [
            {"top": (-12156.0, -537.2, 12856.0), "dir": (-0.04, 0.99), "w0": 8.0, "w1": 11.5, "drop": 19.3, "fwd": 22.0, "nu": 14, "nv": 28, "min_clear": 0.35},
            {"top": (-12136.0, -537.0, 12856.5), "dir": (0.06, 0.99), "w0": 7.8, "w1": 11.2, "drop": 19.5, "fwd": 22.5, "nu": 14, "nv": 28, "min_clear": 0.35},
            {"top": (-12146.0, -539.5, 12862.0), "dir": (0.0, 1.0), "w0": 6.5, "w1": 9.8, "drop": 17.0, "fwd": 18.0, "nu": 12, "nv": 24, "min_clear": 0.35},
        ],
        "foams": [
            {"xz": (-12146.0, 12880.0), "y": -555.95, "rx": 14.5, "rz": 6.2, "yaw": 0.0, "dome_y": 0.25},
        ],
    }

    return [datanla_cfg, camly_cfg, prenn_cfg, voi_cfg]


def update_manifest(results: list[dict[str, Any]]) -> None:
    if not NW_MANIFEST.exists():
        return
    doc = json.loads(NW_MANIFEST.read_text(encoding="utf-8"))
    by_fn = {r["file"]: r for r in results}
    for mod in doc.get("models", []):
        fn = pathlib.Path(mod.get("path", "")).name
        if fn in by_fn:
            p = NW_DIR / fn
            raw = p.read_bytes()
            clen, _ = struct.unpack_from("<II", raw, 12)
            g = json.loads(raw[20 : 20 + clen].decode("utf-8"))
            accs = g.get("accessors", [])
            mins = [1e18, 1e18, 1e18]
            maxs = [-1e18, -1e18, -1e18]
            tris = 0
            for m in g.get("meshes", []):
                for pr in m.get("primitives", []):
                    if "indices" in pr:
                        tris += accs[pr["indices"]]["count"] // 3
                    pi = pr.get("attributes", {}).get("POSITION")
                    if pi is not None and "min" in accs[pi] and "max" in accs[pi]:
                        for k in range(3):
                            mins[k] = min(mins[k], float(accs[pi]["min"][k]))
                            maxs[k] = max(maxs[k], float(accs[pi]["max"][k]))
            mod["size_bytes"] = len(raw)
            mod["sha256"] = hashlib.sha256(raw).hexdigest()
            mod["triangles"] = int(tris)
            mod["nodes"] = len(g.get("nodes", []))
            mod["materials"] = len(g.get("materials", []))
            mod["embedded_textures"] = len(g.get("images", []))
            mod["bbox_gltf_m"] = {"min": [round(x, 3) for x in mins], "max": [round(x, 3) for x in maxs]}
            mod["has_forbidden_transmission"] = False
    NW_MANIFEST.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    sampler = BlenderDEMSampler(["T_W02_N00", "T_E00_S02", "T_E01_S03", "T_W06_S06"])
    configs = get_configs()
    waterfall_reps = []
    water_body_reps = []

    for cfg in configs:
        rep = build_waterfall_asset(cfg, sampler)
        waterfall_reps.append(rep)
        wrep = sync_water_body_glb(
            cfg["water_path"],
            cfg["water_clip_box"],
            cfg["water_drop_boxes"],
        )
        water_body_reps.append(wrep)

    update_manifest(waterfall_reps)
    print("SCULPT_V29_DONE:", json.dumps({"waterfalls": waterfall_reps, "water_bodies": water_body_reps}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
