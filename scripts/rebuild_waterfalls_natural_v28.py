#!/usr/bin/env python3
"""
rebuild_waterfalls_natural_v28.py — Hạng mục 2c (v2.8 - Faceted Basalt Edition):
Đại tu 4 Thác nước Đà Lạt (`cliff_thac_{cam_ly,datanla,prenn,voi}_*.glb` + chỉnh sắc mặt nước hồ chân thác):
- Thay hoàn toàn đá bo tròn bằng hệ vách đá bazan/granit góc cạnh sắc nét (flat-shaded faceted rock blocks),
  chia nhiều tầng kích thước gồ ghề bất đối xứng, rãnh khe tối sâu giữa các vách, thảm rêu bám từng tầng.
- Dòng nước trắng chia nhiều nhánh chảy tầng bậc đổ xuống vũng hồ chân thác xanh lục-ngọc trầm
  có viền đá bazan góc cạnh bao quanh và dải bọt trắng gọn tự nhiên.
- Chân vách cắm sâu -4.5m dưới bề mặt địa hình Copernicus DEM, đủ NORMAL & TEXCOORD_0.
"""

from __future__ import annotations

import hashlib
import json
import math
import pathlib
import sys
from typing import Any

import numpy as np
import trimesh

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24  # noqa: E402
import glb_toolkit  # noqa: E402
import sync_curated_heroes_v28 as v28  # noqa: E402

REPO_ROOT = v24.REPO_ROOT
NW_DIR = REPO_ROOT / "assets" / "natural_wonders_pbr"
WATER_DIR = REPO_ROOT / "assets" / "water_bodies"
NW_MANIFEST = NW_DIR / "natural_wonders_manifest.json"


def _hash_rng(seed_str: str) -> np.random.Generator:
    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    seed_int = int.from_bytes(digest[:8], "little")
    return np.random.default_rng(seed_int)


def _make_faceted_rock_chunk(
    center: tuple[float, float, float],
    scale_xyz: tuple[float, float, float],
    yaw_rad: float,
    seed_str: str,
    y_bot_clamp: float | None = None,
    stepped_top: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Sinh một khối đá bazan/granit góc cạnh sắc nét (faceted prism & cleaved planes),
    KHÔNG bo tròn mượt: đa giác đáy 5-7 cạnh bất đối xứng, 3 tầng giật bậc, cắt vát góc nhọn.
    """
    rng = _hash_rng(seed_str)
    n_sides = int(rng.integers(5, 8))
    angles = np.sort(np.linspace(0.0, 2.0 * math.pi, n_sides, endpoint=False) + rng.uniform(-0.22, 0.22, n_sides))
    radii_base = rng.uniform(0.68, 1.18, n_sides)

    # Tạo 3 vòng cao độ (đáy -1.0, giữa -0.1..0.2, đỉnh +0.6..1.0) với độ thu hẹp bất đối xứng
    ring_scales = [1.05, float(rng.uniform(0.84, 0.98)), float(rng.uniform(0.55, 0.85))]
    ring_y_offsets = [-1.0, float(rng.uniform(-0.15, 0.20)), float(rng.uniform(0.65, 1.0))]
    tilt_x = float(rng.uniform(-0.28, 0.28))
    tilt_z = float(rng.uniform(-0.28, 0.28))

    verts = []
    for r_idx, (rs, ry) in enumerate(zip(ring_scales, ring_y_offsets)):
        jit_r = radii_base * rng.uniform(0.84, 1.16, n_sides)
        ox = float(rng.uniform(-0.14, 0.14)) if r_idx > 0 else 0.0
        oz = float(rng.uniform(-0.14, 0.14)) if r_idx > 0 else 0.0
        for a, r in zip(angles, jit_r):
            lx = math.cos(a) * r * rs + ox
            lz = math.sin(a) * r * rs + oz
            ly = ry + (lx * tilt_x + lz * tilt_z if r_idx == 2 else 0.0)
            if stepped_top and r_idx == 2 and rng.random() > 0.45:
                ly -= float(rng.uniform(0.12, 0.35))
            verts.append([lx, ly, lz])

    # Tâm đáy & tâm đỉnh
    bot_center_idx = len(verts)
    verts.append([0.0, -1.0, 0.0])
    top_center_idx = len(verts)
    verts.append([float(rng.uniform(-0.1, 0.1)), ring_y_offsets[2] + float(rng.uniform(-0.08, 0.12)), float(rng.uniform(-0.1, 0.1))])

    faces = []
    # Nối thành bên giữa 3 vòng (gấp khúc theo từng cạnh phẳng)
    for r_idx in range(2):
        b0 = r_idx * n_sides
        b1 = (r_idx + 1) * n_sides
        for i in range(n_sides):
            ni = (i + 1) % n_sides
            faces.append([b0 + i, b0 + ni, b1 + ni])
            faces.append([b0 + i, b1 + ni, b1 + i])
    # Đáy & đỉnh
    top_base = 2 * n_sides
    for i in range(n_sides):
        ni = (i + 1) % n_sides
        faces.append([bot_center_idx, ni, i])
        faces.append([top_center_idx, top_base + i, top_base + ni])

    v = np.asarray(verts, dtype=np.float64)
    f = np.asarray(faces, dtype=np.int64)

    sx, sy, sz = scale_xyz
    v[:, 0] *= sx
    v[:, 1] *= sy
    v[:, 2] *= sz

    cy, syaw = math.cos(yaw_rad), math.sin(yaw_rad)
    vx = v[:, 0] * cy + v[:, 2] * syaw
    vz = -v[:, 0] * syaw + v[:, 2] * cy
    v[:, 0] = vx + center[0]
    v[:, 1] += center[1]
    v[:, 2] = vz + center[2]

    if y_bot_clamp is not None:
        bot_m = v[:, 1] < y_bot_clamp
        if np.any(bot_m):
            v[bot_m, 1] = y_bot_clamp
    return v, f


def _make_faceted_cliff_band(
    pts_xz: list[tuple[float, float]],
    y_tops: list[float],
    y_bot: float,
    thickness: float,
    seed_str: str,
) -> tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]]:
    """
    Thay cho dải cong mượt cũ: dựng dãy vách đá bazan đa tầng bằng các khối cột/tảng đá góc cạnh
    xếp khít lồng vào nhau theo bậc thang gãy khúc, kèm các khối khe nứt tối xen kẽ.
    """
    rng = _hash_rng(seed_str)
    rock_parts: list[tuple[np.ndarray, np.ndarray]] = []
    crevice_parts: list[tuple[np.ndarray, np.ndarray]] = []

    for i in range(len(pts_xz) - 1):
        x0, z0 = pts_xz[i]
        x1, z1 = pts_xz[i + 1]
        yt0, yt1 = y_tops[i], y_tops[i + 1]
        seg_len = max(1.0, math.hypot(x1 - x0, z1 - z0))
        dx, dz = (x1 - x0) / seg_len, (z1 - z0) / seg_len
        nx, nz = -dz, dx
        n_sub = max(2, int(round(seg_len / max(3.5, thickness * 0.45))))

        for s in range(n_sub):
            t = (s + 0.5) / float(n_sub)
            px = x0 + (x1 - x0) * t + float(rng.uniform(-0.22, 0.22)) * thickness
            pz = z0 + (z1 - z0) * t + float(rng.uniform(-0.22, 0.22)) * thickness
            yt = yt0 + (yt1 - yt0) * t + float(rng.uniform(-1.6, 1.4))
            h_tot = max(2.5, yt - y_bot)

            # Tầng chính phía sau (cao nhất)
            cy_main = 0.5 * (y_bot + yt)
            w_along = (seg_len / n_sub) * float(rng.uniform(0.68, 0.96))
            d_thick = thickness * float(rng.uniform(0.45, 0.72))
            rock_parts.append(
                _make_faceted_rock_chunk(
                    (px - nx * thickness * 0.15, cy_main, pz - nz * thickness * 0.15),
                    (w_along, h_tot * 0.52, d_thick),
                    math.atan2(dx, dz) + float(rng.uniform(-0.35, 0.35)),
                    f"{seed_str}_m_{i}_{s}",
                    y_bot_clamp=y_bot,
                    stepped_top=True,
                )
            )
            # Tầng bậc trung phía trước (thấp hơn 22-45%, nhô ra tạo gờ bậc đá)
            yt_front = y_bot + h_tot * float(rng.uniform(0.55, 0.78))
            cy_front = 0.5 * (y_bot + yt_front)
            rock_parts.append(
                _make_faceted_rock_chunk(
                    (px + nx * thickness * float(rng.uniform(0.22, 0.42)), cy_front, pz + nz * thickness * float(rng.uniform(0.22, 0.42))),
                    (w_along * float(rng.uniform(0.75, 1.1)), (yt_front - y_bot) * 0.52, d_thick * 0.75),
                    math.atan2(dx, dz) + float(rng.uniform(-0.45, 0.45)),
                    f"{seed_str}_f_{i}_{s}",
                    y_bot_clamp=y_bot,
                    stepped_top=True,
                )
            )
            # Rãnh khe tối cắt sâu xen giữa mỗi 2 khoang đá
            if (i + s) % 2 == 0:
                yt_cr = y_bot + h_tot * float(rng.uniform(0.70, 0.90))
                crevice_parts.append(
                    _make_faceted_rock_chunk(
                        (px + nx * thickness * 0.08, 0.5 * (y_bot + yt_cr), pz + nz * thickness * 0.08),
                        (w_along * 0.42, (yt_cr - y_bot) * 0.50, d_thick * 0.55),
                        math.atan2(dx, dz) + float(rng.uniform(-0.2, 0.2)),
                        f"{seed_str}_cr_{i}_{s}",
                        y_bot_clamp=y_bot,
                        stepped_top=False,
                    )
                )
    return rock_parts, crevice_parts


def _make_cascade_stream(
    top_center: tuple[float, float, float],
    flow_xz: tuple[float, float],
    width_top: float,
    width_bot: float,
    drop_y: float,
    forward_len: float,
    seed_str: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Sinh một nhánh thác nước cong parabol phân tầng có dải sọc nước xé nổi."""
    rng = _hash_rng(seed_str)
    ln = max(1e-6, math.hypot(flow_xz[0], flow_xz[1]))
    fx, fz = flow_xz[0] / ln, flow_xz[1] / ln
    rx, rz = -fz, fx

    nu, nv = 10, 14
    verts = []
    faces = []
    phase = float(rng.uniform(0.0, 6.28))

    for j in range(nv):
        tv = j / float(nv - 1)
        w = width_top + (width_bot - width_top) * (tv ** 0.75)
        fwd = forward_len * (tv ** 0.80)
        y_drop = drop_y * (0.25 * tv + 0.75 * (tv ** 1.40))
        sway = 0.65 * math.sin(tv * 5.0 + phase) * tv
        for i in range(nu):
            tu = (i / float(nu - 1)) - 0.5
            ripple = 0.26 * math.sin(tu * 15.0 + tv * 9.0 + phase) + 0.14 * (1.0 - 4.0 * tu * tu)
            px = top_center[0] + fx * (fwd + ripple * 0.45) + rx * (tu * w + sway)
            pz = top_center[2] + fz * (fwd + ripple * 0.45) + rz * (tu * w + sway)
            py = top_center[1] - y_drop + ripple * 0.22
            verts.append([px, py, pz])

    for j in range(nv - 1):
        for i in range(nu - 1):
            a = j * nu + i
            b = a + 1
            c = a + nu
            d = c + 1
            faces.append([a, c, d])
            faces.append([a, d, b])
    return np.asarray(verts, dtype=np.float64), np.asarray(faces, dtype=np.int64)


def _make_pool_disc(
    center_xz: tuple[float, float],
    y_water: float,
    rad_x: float,
    rad_z: float,
    yaw_rad: float,
    seed_str: str,
    dome_y: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Sinh mặt vũng nước chân thác hoặc dải bọt thu gọn dạng đa giác bất đối xứng."""
    rng = _hash_rng(seed_str)
    n_rings = 4
    n_ang = 20
    verts: list[list[float]] = [[center_xz[0], y_water + dome_y, center_xz[1]]]
    faces: list[list[int]] = []
    cy, sy = math.cos(yaw_rad), math.sin(yaw_rad)

    for r_i in range(1, n_rings + 1):
        tr = r_i / float(n_rings)
        for a_i in range(n_ang):
            ang = 2.0 * math.pi * a_i / float(n_ang)
            wob = 1.0 + 0.18 * math.sin(ang * 5.0 + r_i * 1.3) + float(rng.uniform(-0.07, 0.07))
            lx = math.cos(ang) * rad_x * tr * wob
            lz = math.sin(ang) * rad_z * tr * wob
            wx = center_xz[0] + lx * cy + lz * sy
            wz = center_xz[1] - lx * sy + lz * cy
            wy = y_water + dome_y * (1.0 - tr * 0.85) + (0.06 * math.sin(ang * 6.0 + tr * 5.0) if dome_y > 0 else 0.0)
            verts.append([wx, wy, wz])

    for a_i in range(n_ang):
        a_next = (a_i + 1) % n_ang
        faces.append([0, 1 + a_next, 1 + a_i])
    for r_i in range(1, n_rings):
        base0 = 1 + (r_i - 1) * n_ang
        base1 = 1 + r_i * n_ang
        for a_i in range(n_ang):
            a_next = (a_i + 1) % n_ang
            faces.append([base0 + a_i, base0 + a_next, base1 + a_next])
            faces.append([base0 + a_i, base1 + a_next, base1 + a_i])

    return np.asarray(verts, dtype=np.float64), np.asarray(faces, dtype=np.int64)


def _merge_parts(parts: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    vs, fs = [], []
    off = 0
    for v, f in parts:
        if len(v) == 0 or len(f) == 0:
            continue
        vs.append(v)
        fs.append(f + off)
        off += len(v)
    if not vs:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int64)
    return np.vstack(vs), np.vstack(fs)


def _finalize_mesh_uv_norm(
    verts: np.ndarray,
    faces: np.ndarray,
    uv_scale_m: float = 2.6,
    flat_faceted: bool = True,
) -> dict[str, Any]:
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    if flat_faceted:
        # 100% flat-shaded face normals: đá bazan góc cạnh sắc nét tuyệt đối
        fn = np.asarray(tm.face_normals, dtype=np.float64).copy()
        bad = (~np.all(np.isfinite(fn), axis=1)) | (np.linalg.norm(fn, axis=1) < 1e-6)
        if np.any(bad):
            fn[bad] = np.array([0.0, 1.0, 0.0])
        tri_v = faces.reshape(-1)
        out_pos = verts[tri_v].astype(np.float32)
        out_nrm = np.repeat(fn, 3, axis=0).astype(np.float32)
        out_uv = v28._compute_triplanar_uv(out_pos, out_nrm, uv_scale_m=uv_scale_m)
        out_idx = np.arange(len(out_pos), dtype=np.uint32)
    else:
        v_norm = np.asarray(tm.vertex_normals, dtype=np.float64).copy()
        bad = (~np.all(np.isfinite(v_norm), axis=1)) | (np.linalg.norm(v_norm, axis=1) < 1e-6)
        if np.any(bad):
            v_norm[bad] = np.array([0.0, 1.0, 0.0])
        out_pos = verts.astype(np.float32)
        out_nrm = v_norm.astype(np.float32)
        out_uv = v28._compute_triplanar_uv(out_pos, out_nrm, uv_scale_m=uv_scale_m)
        out_idx = faces.reshape(-1).astype(np.uint32)
    return {"pos": out_pos, "norm": out_nrm, "uv": out_uv, "idx": out_idx}


def _extract_preserved_meshes(
    path: pathlib.Path,
    drop_mesh_substrings: tuple[str, ...],
) -> tuple[list[tuple[str, dict[str, Any], dict[str, Any]]], list[tuple[bytes, str]]]:
    g, b = glb_toolkit.read_glb_raw(path)
    mats = g.get("materials", [])
    imgs = g.get("images", [])
    bvs = g.get("bufferViews", [])
    img_bytes_list = []
    for im in imgs:
        if "bufferView" in im:
            bv = bvs[im["bufferView"]]
            img_bytes_list.append((b[int(bv.get("byteOffset", 0)) : int(bv.get("byteOffset", 0)) + int(bv.get("byteLength", 0))], im.get("mimeType", "image/jpeg")))

    kept: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    v28_generated = ("stratified_cliff", "dark_crevices", "wet_moss", "cascading_streams", "plunge_foam_apron", "plunge_emerald_pool")
    for m in g.get("meshes", []):
        mname = m.get("name", "")
        low = mname.lower()
        if any(k in low for k in drop_mesh_substrings) or any(k in low for k in v28_generated):
            continue
        pr = m["primitives"][0]
        attrs = pr["attributes"]
        pos = v28._read_attr(g, b, attrs["POSITION"], "<f4", 3)
        idx = v28._read_indices(g, b, pr["indices"]) if "indices" in pr else np.arange(len(pos), dtype=np.uint32)
        if "NORMAL" in attrs:
            nrm = v28._read_attr(g, b, attrs["NORMAL"], "<f4", 3)
        else:
            tm = trimesh.Trimesh(vertices=pos.astype(np.float64), faces=idx.reshape(-1, 3), process=False)
            nrm = np.asarray(tm.vertex_normals, dtype=np.float32).copy()
        uv = v28._read_attr(g, b, attrs["TEXCOORD_0"], "<f4", 2) if "TEXCOORD_0" in attrs else v28._compute_triplanar_uv(pos, nrm, 2.5)
        mat_obj = dict(mats[pr.get("material", 0)])
        if "extensions" in mat_obj:
            mat_obj["extensions"].pop("KHR_materials_transmission", None)
            if not mat_obj["extensions"]:
                del mat_obj["extensions"]
        kept.append((mname, {"pos": pos, "norm": nrm, "uv": uv, "idx": idx}, mat_obj))
    return kept, img_bytes_list


def _write_waterfall_glb(
    out_path: pathlib.Path,
    items: list[tuple[str, dict[str, Any], dict[str, Any]]],
    images: list[tuple[bytes, str]],
    generator: str,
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

    for im_bytes, mime in images:
        _pad4()
        off = len(new_bin)
        new_bin.extend(im_bytes)
        bv_idx = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(im_bytes)})
        im_idx = len(imgs_out)
        imgs_out.append({"bufferView": bv_idx, "mimeType": mime})
        texs_out.append({"source": im_idx})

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

    for name, geom, mat_obj in items:
        if len(geom["pos"]) == 0 or len(geom["idx"]) == 0:
            continue
        mat_idx = len(mats_out)
        mats_out.append(mat_obj)
        p_i = _add_buf(np.nan_to_num(geom["pos"]).astype("<f4"), 34962, "VEC3", 5126, with_bounds=True)
        n_i = _add_buf(np.nan_to_num(geom["norm"]).astype("<f4"), 34962, "VEC3", 5126)
        u_i = _add_buf(np.nan_to_num(geom["uv"]).astype("<f4"), 34962, "VEC2", 5126)
        i_i = _add_buf(geom["idx"].astype("<u4"), 34963, "SCALAR", 5125)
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

    tmp_p = out_path.with_suffix(".tmp_wf.glb")
    glb_toolkit.write_glb_raw(tmp_p, g_out, bytes(new_bin))
    stats = glb_toolkit.optimize_glb_textures_and_pack(tmp_p, out_path, max_dim=512, jpeg_quality=84)
    if tmp_p.exists():
        tmp_p.unlink()
    return stats


def _std_rock_materials(prefix: str) -> dict[str, dict[str, Any]]:
    return {
        "rock": {
            "name": f"Mat_{prefix}_Faceted_Basalt_PBR",
            "pbrMetallicRoughness": {"baseColorFactor": [0.19, 0.20, 0.19, 1.0], "roughnessFactor": 0.90, "metallicFactor": 0.04},
        },
        "crevice": {
            "name": f"Mat_{prefix}_Dark_Crevice_Basalt_PBR",
            "pbrMetallicRoughness": {"baseColorFactor": [0.075, 0.085, 0.08, 1.0], "roughnessFactor": 0.95, "metallicFactor": 0.02},
        },
        "moss": {
            "name": f"Mat_{prefix}_Wet_Moss_Ledge_PBR",
            "pbrMetallicRoughness": {"baseColorFactor": [0.11, 0.21, 0.09, 1.0], "roughnessFactor": 0.92, "metallicFactor": 0.02},
        },
        "pool": {
            "name": f"Mat_{prefix}_Emerald_Plunge_Pool_PBR",
            "alphaMode": "BLEND",
            "doubleSided": True,
            "pbrMetallicRoughness": {"baseColorFactor": [0.035, 0.145, 0.155, 0.90], "roughnessFactor": 0.16, "metallicFactor": 0.15},
        },
        "cascade": {
            "name": f"Mat_{prefix}_Cascading_Stream_PBR",
            "alphaMode": "BLEND",
            "doubleSided": True,
            "pbrMetallicRoughness": {"baseColorFactor": [0.78, 0.91, 0.96, 0.84], "roughnessFactor": 0.18, "metallicFactor": 0.05},
        },
        "foam": {
            "name": f"Mat_{prefix}_Plunge_White_Foam_PBR",
            "alphaMode": "BLEND",
            "doubleSided": True,
            "pbrMetallicRoughness": {"baseColorFactor": [0.88, 0.95, 0.98, 0.82], "roughnessFactor": 0.30, "metallicFactor": 0.02},
        },
    }


def _build_waterfall_scene(
    *,
    key: str,
    prefix: str,
    out_path: pathlib.Path,
    drop_substrings: tuple[str, ...],
    sampler: v24.ScopedTerrainSampler,
    cliff_bands: list[dict[str, Any]],
    crevice_rocks: list[dict[str, Any]],
    outcrop_rocks: list[dict[str, Any]],
    moss_rocks: list[dict[str, Any]],
    pools: list[dict[str, Any]],
    streams: list[dict[str, Any]],
    foams: list[dict[str, Any]],
) -> dict[str, Any]:
    kept_items, imgs = _extract_preserved_meshes(out_path, drop_substrings)

    rock_parts: list[tuple[np.ndarray, np.ndarray]] = []
    crev_parts: list[tuple[np.ndarray, np.ndarray]] = []
    for bi, band in enumerate(cliff_bands):
        pts = band["pts"]
        y_base = min(sampler.sample(px, pz) for px, pz in pts) - 4.5
        rp, cp = _make_faceted_cliff_band(pts, band["y_tops"], y_base, band["thickness"], f"{key}_band_{bi}")
        rock_parts.extend(rp)
        crev_parts.extend(cp)

    for oi, oc in enumerate(outcrop_rocks):
        gx, gz = oc["c"][0], oc["c"][2]
        y_clamp = sampler.sample(gx, gz) - 4.5
        rock_parts.append(_make_faceted_rock_chunk(oc["c"], oc["s"], oc["yaw"], f"{key}_oc_{oi}", y_bot_clamp=y_clamp, stepped_top=True))

    for ci, cr in enumerate(crevice_rocks):
        gx, gz = cr["c"][0], cr["c"][2]
        y_clamp = sampler.sample(gx, gz) - 4.5
        crev_parts.append(_make_faceted_rock_chunk(cr["c"], cr["s"], cr["yaw"], f"{key}_cr_{ci}", y_bot_clamp=y_clamp, stepped_top=False))

    moss_parts: list[tuple[np.ndarray, np.ndarray]] = []
    for mi, mr in enumerate(moss_rocks):
        gx, gz = mr["c"][0], mr["c"][2]
        y_clamp = sampler.sample(gx, gz) - 4.5
        moss_parts.append(_make_faceted_rock_chunk(mr["c"], mr["s"], mr["yaw"], f"{key}_ms_{mi}", y_bot_clamp=y_clamp, stepped_top=True))

    pool_parts = [
        _make_pool_disc(pl["xz"], pl["y"], pl["rx"], pl["rz"], pl["yaw"], f"{key}_pl_{pi}", dome_y=0.0)
        for pi, pl in enumerate(pools)
    ]
    stream_parts = [
        _make_cascade_stream(st["top"], st["dir"], st["w0"], st["w1"], st["drop"], st["fwd"], f"{key}_st_{si}")
        for si, st in enumerate(streams)
    ]
    foam_parts = [
        _make_pool_disc(fm["xz"], fm["y"], fm["rx"], fm["rz"], fm["yaw"], f"{key}_fm_{fi}", dome_y=0.22)
        for fi, fm in enumerate(foams)
    ]

    mats = _std_rock_materials(prefix)
    new_items: list[tuple[str, dict[str, Any], dict[str, Any]]] = list(kept_items)

    rv, rf = _merge_parts(rock_parts)
    if len(rf):
        new_items.append((f"{prefix}_Stratified_Cliff_And_Boulders", _finalize_mesh_uv_norm(rv, rf, 2.5, flat_faceted=True), mats["rock"]))
    cv, cf = _merge_parts(crev_parts)
    if len(cf):
        new_items.append((f"{prefix}_Dark_Crevices_And_Fissures", _finalize_mesh_uv_norm(cv, cf, 2.3, flat_faceted=True), mats["crevice"]))
    mv, mf = _merge_parts(moss_parts)
    if len(mf):
        new_items.append((f"{prefix}_Wet_Moss_Hummocks", _finalize_mesh_uv_norm(mv, mf, 2.2, flat_faceted=True), mats["moss"]))
    pv, pf = _merge_parts(pool_parts)
    if len(pf):
        new_items.append((f"{prefix}_Plunge_Emerald_Pool", _finalize_mesh_uv_norm(pv, pf, 3.2, flat_faceted=False), mats["pool"]))
    sv, sf = _merge_parts(stream_parts)
    if len(sf):
        new_items.append((f"{prefix}_Cascading_Streams", _finalize_mesh_uv_norm(sv, sf, 3.0, flat_faceted=False), mats["cascade"]))
    fv, ff = _merge_parts(foam_parts)
    if len(ff):
        new_items.append((f"{prefix}_Plunge_Foam_Apron", _finalize_mesh_uv_norm(fv, ff, 2.6, flat_faceted=False), mats["foam"]))

    st = _write_waterfall_glb(out_path, new_items, imgs, generator="Dalat3D-Waterfall-Faceted-v2.8")
    return {"file": out_path.name, "kept_parts": len(kept_items), "stats": st}


def _refine_water_bodies_waterfall_tone() -> list[dict[str, Any]]:
    """Làm trầm sắc độ xanh lục-ngọc tự nhiên cho mặt hồ chân thác trong water_bodies & thu gọn mảng sáng Cam Ly."""
    reps = []
    for fn in ("water_thac_cam_ly_phuong_5.glb", "water_thac_datanla.glb", "water_thac_prenn.glb", "water_thac_voi_lam_ha.glb"):
        wp = WATER_DIR / fn
        if not wp.exists():
            continue
        g, b = glb_toolkit.read_glb_raw(wp)
        changed = False
        for mt in g.get("materials", []):
            mn = (mt.get("name") or "").lower()
            pbr = mt.setdefault("pbrMetallicRoughness", {})
            if "foam" in mn:
                pbr["baseColorFactor"] = [0.042, 0.165, 0.175, 0.86]
                pbr["roughnessFactor"] = 0.22
                pbr["metallicFactor"] = 0.08
                changed = True
            elif "water" in mn:
                pbr["baseColorFactor"] = [0.015, 0.115, 0.135, 0.90]
                pbr["roughnessFactor"] = 0.18
                pbr["metallicFactor"] = 0.14
                changed = True
        if changed:
            glb_toolkit.write_glb_raw(wp, g, b)
        reps.append({"file": fn, "stats": glb_toolkit.validate_glb_file(wp)})
    return reps


def rebuild_cam_ly(sampler: v24.ScopedTerrainSampler) -> dict[str, Any]:
    p = NW_DIR / "cliff_thac_cam_ly_heritage_gorge.glb"
    rng = _hash_rng("cam_ly_faceted_v28")

    cliff_bands = [
        {
            "pts": [(-3266, -895), (-3256, -906), (-3245, -918), (-3234, -928), (-3220, -934), (-3205, -930), (-3194, -918)],
            "y_tops": [21.8, 23.4, 25.0, 25.6, 24.8, 23.0, 20.6],
            "thickness": 9.0,
        },
        {
            "pts": [(-3246, -904), (-3235, -913), (-3223, -918), (-3212, -914)],
            "y_tops": [20.0, 20.8, 20.6, 19.4],
            "thickness": 7.0,
        },
        # Vách đá bao quanh viền vũng hồ chân thác Cam Ly để thu gọn mặt hồ
        {
            "pts": [(-3244, -885), (-3224, -882), (-3202, -888), (-3190, -902)],
            "y_tops": [19.5, 18.6, 18.2, 18.8],
            "thickness": 7.5,
        },
    ]

    outcrop_rocks = []
    crevice_rocks = []
    moss_rocks = []

    anchors = [
        (-3254, 17.8, -894, 4.8, 4.2, 3.8), (-3243, 18.2, -898, 4.4, 3.8, 4.5),
        (-3232, 17.0, -888, 5.0, 3.8, 3.9), (-3216, 16.8, -886, 4.6, 3.4, 4.2),
        (-3240, 19.8, -914, 4.0, 4.5, 3.5), (-3227, 20.0, -922, 3.8, 4.6, 3.4),
        (-3213, 19.4, -924, 4.6, 4.4, 4.0), (-3201, 18.0, -916, 4.8, 4.0, 4.2),
        (-3194, 17.2, -904, 4.5, 3.6, 3.8), (-3208, 16.6, -894, 3.5, 2.8, 3.2),
        (-3224, 16.6, -896, 3.2, 2.5, 3.3), (-3236, 17.4, -906, 3.4, 3.0, 2.9),
    ]
    for cx, cy, cz, sx, sy, sz in anchors:
        outcrop_rocks.append({"c": (cx, cy, cz), "s": (sx, sy, sz), "yaw": float(rng.uniform(0, 6.28))})

    for kx, ky, kz in [(-3240, 19.2, -920), (-3225, 19.6, -921), (-3216, 18.8, -918), (-3230, 17.6, -912), (-3218, 17.2, -906)]:
        crevice_rocks.append({"c": (kx, ky, kz), "s": (3.2, 3.8, 2.8), "yaw": float(rng.uniform(0, 6.28))})

    for mx, my, mz in [
        (-3242, 18.4, -902), (-3231, 17.4, -895), (-3217, 17.0, -891),
        (-3204, 16.8, -909), (-3214, 17.8, -915), (-3228, 18.8, -913),
        (-3238, 20.6, -917), (-3221, 20.8, -919),
    ]:
        moss_rocks.append({"c": (mx, my, mz), "s": (float(rng.uniform(2.0, 3.4)), float(rng.uniform(1.3, 2.2)), float(rng.uniform(2.0, 3.2))), "yaw": float(rng.uniform(0, 6.28))})

    # Vũng hồ chân thác gọn đẹp sắc xanh lục-ngọc trầm nằm trên mặt water_thac_cam_ly (+0.15m)
    pools = [
        {"xz": (-3214.0, -903.0), "y": 16.95, "rx": 18.0, "rz": 13.5, "yaw": 0.48},
    ]
    streams = [
        {"top": (-3239.0, 23.4, -920.0), "dir": (0.82, 0.57), "w0": 5.2, "w1": 6.8, "drop": 3.8, "fwd": 9.5},
        {"top": (-3225.0, 23.2, -924.0), "dir": (0.76, 0.65), "w0": 4.6, "w1": 6.4, "drop": 4.0, "fwd": 10.0},
        {"top": (-3231.0, 19.8, -912.0), "dir": (0.84, 0.54), "w0": 6.0, "w1": 8.2, "drop": 3.2, "fwd": 12.0},
        {"top": (-3217.0, 19.4, -914.0), "dir": (0.78, 0.62), "w0": 4.8, "w1": 7.2, "drop": 3.0, "fwd": 11.0},
    ]
    foams = [
        {"xz": (-3217.0, -904.5), "y": 17.08, "rx": 5.2, "rz": 3.8, "yaw": 0.55},
        {"xz": (-3208.0, -908.5), "y": 17.08, "rx": 4.2, "rz": 3.2, "yaw": 0.45},
    ]

    return _build_waterfall_scene(
        key="camly",
        prefix="CamLy",
        out_path=p,
        drop_substrings=("granite_cliff", "mossy_rock", "plunge_foam"),
        sampler=sampler,
        cliff_bands=cliff_bands,
        crevice_rocks=crevice_rocks,
        outcrop_rocks=outcrop_rocks,
        moss_rocks=moss_rocks,
        pools=pools,
        streams=streams,
        foams=foams,
    )


def rebuild_datanla(sampler: v24.ScopedTerrainSampler) -> dict[str, Any]:
    p = NW_DIR / "cliff_thac_datanla_alpine_coaster.glb"
    rng = _hash_rng("datanla_faceted_v28")

    cliff_bands = [
        {
            "pts": [(440, 4118), (470, 4108), (506, 4112), (542, 4126), (574, 4152), (594, 4186)],
            "y_tops": [-74.0, -72.5, -73.0, -75.5, -78.0, -81.5],
            "thickness": 17.0,
        },
        {
            "pts": [(455, 4140), (484, 4135), (515, 4142), (544, 4162)],
            "y_tops": [-83.0, -82.5, -84.0, -86.5],
            "thickness": 13.0,
        },
        {
            "pts": [(474, 4166), (502, 4164), (532, 4178)],
            "y_tops": [-93.5, -93.0, -95.5],
            "thickness": 11.5,
        },
        {
            "pts": [(406, 4102), (424, 4138), (440, 4175), (455, 4212)],
            "y_tops": [-76.0, -82.0, -88.0, -94.0],
            "thickness": 14.0,
        },
        {
            "pts": [(548, 4195), (578, 4228), (612, 4265), (645, 4302)],
            "y_tops": [-88.0, -94.0, -100.0, -105.0],
            "thickness": 14.0,
        },
    ]

    outcrop_rocks = []
    crevice_rocks = []
    moss_rocks = []

    rock_seeds = [
        (368, -76, 4035, 10.0, 9.5, 8.5), (402, -79, 4065, 11.0, 10.0, 9.5),
        (434, -81, 4096, 9.5, 9.0, 10.0), (465, -79, 4122, 8.5, 11.0, 8.5),
        (524, -81, 4132, 9.0, 10.5, 9.0), (562, -84, 4168, 10.5, 10.0, 9.5),
        (450, -89, 4158, 8.5, 8.5, 7.8), (536, -90, 4176, 8.0, 8.0, 8.5),
        (470, -97, 4190, 8.8, 8.0, 8.0), (528, -98, 4208, 8.5, 8.0, 8.5),
        (568, -102, 4246, 10.0, 8.5, 9.5), (620, -106, 4296, 11.0, 9.0, 10.0),
        (670, -109, 4345, 10.5, 8.5, 9.5), (496, -86, 4148, 6.2, 6.2, 6.0),
        (508, -95, 4172, 6.0, 5.8, 5.8), (484, -101, 4185, 5.8, 5.2, 5.5),
    ]
    for cx, cy, cz, sx, sy, sz in rock_seeds:
        outcrop_rocks.append({"c": (cx, cy, cz), "s": (sx, sy, sz), "yaw": float(rng.uniform(0, 6.28))})

    for kx, ky, kz in [
        (482, -77, 4118), (508, -78, 4122), (495, -86, 4142),
        (516, -88, 4152), (488, -95, 4166), (512, -96, 4174),
    ]:
        crevice_rocks.append({"c": (kx, ky, kz), "s": (5.2, 7.5, 4.8), "yaw": float(rng.uniform(0, 6.28))})

    for mx, my, mz in [
        (468, -83, 4132), (518, -84, 4144), (476, -91, 4156), (524, -92, 4168),
        (484, -98, 4176), (516, -99, 4186), (460, -96, 4178), (540, -96, 4192),
    ]:
        moss_rocks.append({"c": (mx, my, mz), "s": (float(rng.uniform(4.0, 6.2)), float(rng.uniform(2.5, 4.0)), float(rng.uniform(3.8, 5.8))), "yaw": float(rng.uniform(0, 6.28))})

    pools = [
        {"xz": (494.0, 4192.0), "y": -103.3, "rx": 24.0, "rz": 18.0, "yaw": -0.25},
    ]
    streams = [
        {"top": (486.0, -75.0, 4120.0), "dir": (-0.25, 0.97), "w0": 7.2, "w1": 9.8, "drop": 9.5, "fwd": 18.0},
        {"top": (510.0, -76.0, 4126.0), "dir": (-0.10, 0.99), "w0": 6.2, "w1": 8.8, "drop": 10.0, "fwd": 19.0},
        {"top": (482.0, -84.0, 4142.0), "dir": (-0.30, 0.95), "w0": 7.6, "w1": 11.0, "drop": 10.5, "fwd": 20.0},
        {"top": (508.0, -85.0, 4148.0), "dir": (-0.18, 0.98), "w0": 6.6, "w1": 10.0, "drop": 11.0, "fwd": 22.0},
        {"top": (495.0, -94.0, 4168.0), "dir": (-0.22, 0.97), "w0": 9.0, "w1": 13.0, "drop": 10.0, "fwd": 21.0},
    ]
    foams = [
        {"xz": (492.0, 4188.0), "y": -103.1, "rx": 9.0, "rz": 6.5, "yaw": -0.25},
        {"xz": (478.0, 4162.0), "y": -94.0, "rx": 6.5, "rz": 5.0, "yaw": -0.2},
    ]

    return _build_waterfall_scene(
        key="datanla",
        prefix="Datanla",
        out_path=p,
        drop_substrings=("columnar_basalt", "mossy_canyon", "plunge_water_foam"),
        sampler=sampler,
        cliff_bands=cliff_bands,
        crevice_rocks=crevice_rocks,
        outcrop_rocks=outcrop_rocks,
        moss_rocks=moss_rocks,
        pools=pools,
        streams=streams,
        foams=foams,
    )


def rebuild_prenn(sampler: v24.ScopedTerrainSampler) -> dict[str, Any]:
    p = NW_DIR / "cliff_thac_prenn_curtain_grotto.glb"
    rng = _hash_rng("prenn_faceted_v28")

    cliff_bands = [
        {
            "pts": [(1220, 6822), (1242, 6815), (1264, 6814), (1286, 6818), (1305, 6828)],
            "y_tops": [-234.0, -231.0, -230.5, -232.0, -236.0],
            "thickness": 13.0,
        },
        {
            "pts": [(1145, 6685), (1185, 6735), (1215, 6785), (1235, 6835)],
            "y_tops": [-222.0, -226.0, -232.0, -238.0],
            "thickness": 16.0,
        },
        {
            "pts": [(1355, 6845), (1395, 6910), (1435, 6990), (1468, 7095)],
            "y_tops": [-228.0, -234.0, -242.0, -248.0],
            "thickness": 16.0,
        },
    ]

    outcrop_rocks = []
    crevice_rocks = []
    moss_rocks = []

    rock_pts = [
        (1224, -245, 6826, 8.0, 11.0, 7.5), (1296, -246, 6826, 8.0, 11.0, 7.5),
        (1212, -252, 6848, 8.5, 9.5, 8.0), (1314, -252, 6848, 8.5, 9.5, 8.0),
        (1245, -258, 6865, 7.0, 6.0, 6.5), (1282, -258, 6872, 6.5, 5.5, 6.2),
        (1348, -248, 6885, 9.0, 8.0, 8.5), (1375, -255, 6945, 10.0, 9.0, 9.5),
        (1170, -240, 6710, 11.0, 10.0, 10.0), (1425, -258, 7035, 11.0, 9.5, 10.0),
    ]
    for cx, cy, cz, sx, sy, sz in rock_pts:
        outcrop_rocks.append({"c": (cx, cy, cz), "s": (sx, sy, sz), "yaw": float(rng.uniform(0, 6.28))})

    for kx, ky, kz in [(1248, -242, 6820), (1276, -242, 6821), (1232, -249, 6824), (1290, -249, 6826)]:
        crevice_rocks.append({"c": (kx, ky, kz), "s": (4.8, 8.0, 4.4), "yaw": float(rng.uniform(0, 6.28))})

    for mx, my, mz in [(1236, -256, 6854), (1288, -256, 6858), (1262, -258, 6868), (1302, -250, 6840), (1224, -250, 6838)]:
        moss_rocks.append({"c": (mx, my, mz), "s": (4.8, 3.0, 4.5), "yaw": float(rng.uniform(0, 6.28))})

    pools = [
        {"xz": (1262.0, 6858.0), "y": -253.2, "rx": 28.0, "rz": 18.0, "yaw": 0.05},
    ]
    streams = [
        {"top": (1244.0, -236.0, 6835.0), "dir": (0.0, 1.0), "w0": 8.5, "w1": 10.5, "drop": 17.5, "fwd": 17.0},
        {"top": (1262.0, -235.5, 6834.5), "dir": (0.02, 1.0), "w0": 9.5, "w1": 12.0, "drop": 18.0, "fwd": 18.0},
        {"top": (1280.0, -236.5, 6835.5), "dir": (0.05, 0.99), "w0": 8.0, "w1": 10.5, "drop": 17.5, "fwd": 17.5},
    ]
    foams = [
        {"xz": (1262.0, 6853.0), "y": -253.0, "rx": 14.0, "rz": 6.0, "yaw": 0.05},
    ]

    return _build_waterfall_scene(
        key="prenn",
        prefix="Prenn",
        out_path=p,
        drop_substrings=("horseshoe_columnar", "mossy_valley_flanks", "plunge_pool_white_foam"),
        sampler=sampler,
        cliff_bands=cliff_bands,
        crevice_rocks=crevice_rocks,
        outcrop_rocks=outcrop_rocks,
        moss_rocks=moss_rocks,
        pools=pools,
        streams=streams,
        foams=foams,
    )


def rebuild_voi(sampler: v24.ScopedTerrainSampler) -> dict[str, Any]:
    p = NW_DIR / "cliff_thac_voi_lieng_rowoa_canyon.glb"
    rng = _hash_rng("voi_faceted_v28")

    cliff_bands = [
        {
            "pts": [(-12182, 12862), (-12162, 12856), (-12142, 12855), (-12122, 12859), (-12108, 12868)],
            "y_tops": [-536.0, -533.5, -533.0, -535.0, -538.5],
            "thickness": 13.0,
        },
        {
            "pts": [(-12174, 12872), (-12154, 12869), (-12132, 12870), (-12116, 12876)],
            "y_tops": [-543.0, -542.0, -542.5, -545.0],
            "thickness": 9.5,
        },
    ]

    outcrop_rocks = []
    crevice_rocks = []
    moss_rocks = []

    boulders = [
        (-12168, -547, 12892, 8.0, 6.2, 7.2), (-12154, -551, 12904, 8.8, 6.5, 7.6),
        (-12138, -550, 12908, 9.2, 6.8, 8.0), (-12124, -548, 12898, 7.8, 5.8, 7.2),
        (-12162, -554, 12920, 9.8, 6.0, 8.2), (-12132, -554, 12924, 9.5, 6.2, 8.4),
        (-12176, -544, 12876, 7.2, 7.0, 6.8), (-12114, -545, 12880, 7.4, 7.2, 7.0),
    ]
    for cx, cy, cz, sx, sy, sz in boulders:
        outcrop_rocks.append({"c": (cx, cy, cz), "s": (sx, sy, sz), "yaw": float(rng.uniform(0, 6.28))})

    for kx, ky, kz in [(-12158, -540, 12863), (-12142, -539, 12862), (-12128, -541, 12865)]:
        crevice_rocks.append({"c": (kx, ky, kz), "s": (4.8, 8.5, 4.4), "yaw": float(rng.uniform(0, 6.28))})

    for mx, my, mz in [(-12156, -548, 12898), (-12142, -548, 12902), (-12129, -547, 12894), (-12165, -550, 12912), (-12136, -551, 12918)]:
        moss_rocks.append({"c": (mx, my, mz), "s": (5.4, 3.6, 4.8), "yaw": float(rng.uniform(0, 6.28))})

    pools = [
        {"xz": (-12146.0, 12892.0), "y": -556.2, "rx": 24.0, "rz": 14.0, "yaw": 0.0},
    ]
    streams = [
        {"top": (-12156.0, -539.5, 12868.0), "dir": (-0.08, 0.99), "w0": 9.0, "w1": 13.0, "drop": 17.5, "fwd": 20.0},
        {"top": (-12136.0, -539.0, 12868.5), "dir": (0.10, 0.99), "w0": 8.5, "w1": 12.5, "drop": 18.0, "fwd": 20.5},
        {"top": (-12146.0, -542.5, 12873.0), "dir": (0.0, 1.0), "w0": 7.0, "w1": 11.0, "drop": 14.5, "fwd": 17.5},
    ]
    foams = [
        {"xz": (-12146.0, 12889.0), "y": -556.0, "rx": 13.0, "rz": 5.5, "yaw": 0.0},
    ]

    return _build_waterfall_scene(
        key="voi",
        prefix="ThacVoi",
        out_path=p,
        drop_substrings=("basalt_columns", "elephant_boulders", "plunge_foam"),
        sampler=sampler,
        cliff_bands=cliff_bands,
        crevice_rocks=crevice_rocks,
        outcrop_rocks=outcrop_rocks,
        moss_rocks=moss_rocks,
        pools=pools,
        streams=streams,
        foams=foams,
    )


def main() -> int:
    sampler = v24.ScopedTerrainSampler(["T_W02_N00", "T_E00_S02", "T_E01_S03", "T_W06_S06"], pad_rings=0)
    water_reps = _refine_water_bodies_waterfall_tone()
    reps = [
        rebuild_cam_ly(sampler),
        rebuild_datanla(sampler),
        rebuild_prenn(sampler),
        rebuild_voi(sampler),
    ]

    if NW_MANIFEST.exists():
        doc = json.loads(NW_MANIFEST.read_text(encoding="utf-8"))
        by_fn = {r["file"]: r["stats"] for r in reps}
        for mod in doc.get("models", []):
            fn = pathlib.Path(mod.get("path", "")).name
            if fn in by_fn:
                st = by_fn[fn]
                mod["size_bytes"] = st["size_bytes"]
                mod["sha256"] = st["sha256"]
                mod["triangles"] = st["triangles"]
                mod["bbox_gltf_m"] = {"min": st["bbox_min_m"], "max": st["bbox_max_m"]}
                mod["has_forbidden_transmission"] = False
        NW_MANIFEST.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"waterfalls_rebuilt": reps, "water_bodies_toned": water_reps}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
