#!/usr/bin/env python3
"""
build_dalat_greenhouse_valleys.py — Giải cứu & Mở rộng Thung lũng Nhà Kính Nông Nghiệp Đà Lạt (Wave 3)
1. Tái kẹp 4 tệp agri_w1_*.glb (Đa Thiện, Thái Phiên Bắc/Trung/Nam) đang bị chìm sâu -18m..-28m
   lên đúng mặt địa hình ESA Copernicus GLO-30 DEM (terrain_real_T_*.glb).
2. Tự động phát hiện các vùng mái nhà kính trắng sáng trên ảnh vệ tinh Z16/Z17 nhúng trong
   terrain_real_T_*.glb (né 100% mặt hồ, lòng đường OSM, nhà dân PBR & landmark) để sinh mới
   các cụm mái vòm nhà kính 3D (Dalat_P2_Greenhouse_Poly_Blend80 + Night_GrowLight_2700K_Core)
   cho Trại Mát, Xuân Thọ (--region east) và Vạn Thành, Tà Nung (--region west).
"""
from __future__ import annotations

import argparse
import io
import json
import math
import pathlib
import struct
import sys
from collections import defaultdict

import numpy as np
from PIL import Image, ImageDraw

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from glb_toolkit import REPO_ROOT, backup_to_drive, pad4, read_glb_raw, sync_lock, validate_glb_file, write_glb_raw
from sync_from_drive import _build_terrain_sampler, _load_lake_tris_xz

ASSETS = REPO_ROOT / "assets"
AGRI_DIR = ASSETS / "agri_landscapes"

EXISTING_AGRI_TILES = [
    ("agri_w1_da_thien_valley_T_E01_N02.glb", "T_E01_N02"),
    ("agri_w1_thai_phien_central_T_E02_N01.glb", "T_E02_N01"),
    ("agri_w1_thai_phien_north_T_E02_N01.glb", "T_E02_N01"),
    ("agri_w1_thai_phien_south_view_T_E02_N00.glb", "T_E02_N00"),
]

REGION_TILES = {
    "east": ["T_E02_N00", "T_E02_N01", "T_E03_N00", "T_E03_N01", "T_E04_N00"],
    "west": ["T_W02_N00", "T_W02_N01", "T_W03_N00"],
}


def reclamp_existing_agri_glb(ap: pathlib.Path, ter_glb: pathlib.Path) -> tuple[int, int]:
    """Đưa từng cụm nhà kính trong agri_w1_*.glb trồi lên bám khít Copernicus DEM & chuẩn taluy."""
    sampler = _build_terrain_sampler(ter_glb)
    if sampler is None:
        return (0, 0)

    raw = bytearray(ap.read_bytes())
    jlen = struct.unpack_from("<I", raw, 12)[0]
    g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    bo = 28 + jlen

    mesh_records = []
    offsets = []
    tot_v = 0
    for m in g.get("meshes", []):
        mn = m.get("name", "")
        for pr in m.get("primitives", []):
            pi = pr.get("attributes", {}).get("POSITION")
            if pi is None:
                continue
            pa = g["accessors"][pi]
            pbv = g["bufferViews"][pa["bufferView"]]
            poff = bo + pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            pos = np.frombuffer(raw, dtype="<f4", count=pa["count"] * 3, offset=poff).reshape(-1, 3).copy()
            tris = None
            if "indices" in pr:
                ia = g["accessors"][pr["indices"]]
                ibv = g["bufferViews"][ia["bufferView"]]
                ioff = bo + ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
                dt = "<u4" if ia["componentType"] == 5125 else "<u2"
                tris = np.frombuffer(raw, dtype=dt, count=ia["count"], offset=ioff).reshape(-1, 3)
            offsets.append(tot_v)
            tot_v += len(pos)
            mesh_records.append((len(mesh_records), mn, pa, poff, pos, tris))

    if not mesh_records:
        return (0, 0)

    parent = list(range(tot_v))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    xyz_buckets = {}
    for ir, mn, pa, poff, pos, tris in mesh_records:
        off = offsets[ir]
        if tris is not None:
            for a, b, c in tris:
                union(off + int(a), off + int(b))
                union(off + int(b), off + int(c))
        q = np.round(pos * 8.0).astype(np.int64)
        for i in range(len(pos)):
            k = (int(q[i, 0]), int(q[i, 1]), int(q[i, 2]))
            gi = off + i
            if k in xyz_buckets:
                union(gi, xyz_buckets[k])
            else:
                xyz_buckets[k] = gi

    comps = defaultdict(list)
    for ir, mn, pa, poff, pos, tris in mesh_records:
        off = offsets[ir]
        is_shell = any(k in mn.lower() for k in ("greenhouse", "arches", "growlight", "beds", "shed", "deck"))
        is_taluy = "taluy" in mn.lower() or "soil" in mn.lower()
        for i in range(len(pos)):
            comps[find(off + i)].append((ir, i, is_shell, is_taluy))

    # Kẹp theo cụm liên thông; nếu cả toàn bộ mesh nối dính với terrace soil thì dùng lưới điểm cục bộ trên mặt đất
    shifted = 0
    for root, items in comps.items():
        pts = np.array([mesh_records[ir][4][vi] for ir, vi, _, _ in items])
        w_span = float(pts[:, 0].max() - pts[:, 0].min())
        d_span = float(pts[:, 2].max() - pts[:, 2].min())
        if max(w_span, d_span) < 120.0:
            shell_pts = np.array([mesh_records[ir][4][vi] for ir, vi, sh, _ in items if sh])
            ref_pts = shell_pts if len(shell_pts) > 0 else pts
            gy = sampler(ref_pts[:, 0], ref_pts[:, 2])
            # Đặt chân nhà kính sát mặt đất tại đỉnh dốc của ô đó (không chìm dưới mặt địa hình)
            cur_base = float(np.percentile(ref_pts[:, 1], 12))
            target_base = float(np.percentile(gy, 65) + 0.15)
            dy = target_base - cur_base
            for ir, vi, _, is_taluy in items:
                mesh_records[ir][4][vi, 1] += dy
                shifted += 1
        else:
            # Nếu là tấm nền/khung lớn hợp nhất toàn thung lũng -> dịch từng đỉnh theo chênh lệch DEM tại chính (x, z) đó!
            gy_all = sampler(pts[:, 0], pts[:, 2])
            # Nhóm theo ô 16m để mỗi nhà kính giữ nguyên hình khối vòm nhưng bám đúng cao độ thung lũng!
            gx_cell = np.floor(pts[:, 0] / 18.0).astype(np.int64)
            gz_cell = np.floor(pts[:, 2] / 18.0).astype(np.int64)
            cell_dy: dict[tuple[int, int], float] = {}
            for idx_p in range(len(pts)):
                ck = (int(gx_cell[idx_p]), int(gz_cell[idx_p]))
                if ck not in cell_dy:
                    m_c = (gx_cell == ck[0]) & (gz_cell == ck[1])
                    cur_low = float(np.percentile(pts[m_c, 1], 15))
                    tgt_low = float(np.median(gy_all[m_c]) + 0.12)
                    cell_dy[ck] = tgt_low - cur_low
                ir, vi, _, _ = items[idx_p]
                mesh_records[ir][4][vi, 1] += cell_dy[ck]
                shifted += 1

    # Tăng độ rực sáng ban đêm cho Night_GrowLight & Greenhouse_PE_Film (sắc vàng cam ấm bão hòa không bị Filmic tẩy trắng)
    for mat in g.get("materials", []):
        mn = (mat.get("name") or "").lower()
        if "growlight" in mn:
            mat["emissiveFactor"] = [1.0, 0.42, 0.03]
        elif "greenhouse" in mn or "pe_film" in mn:
            mat["emissiveFactor"] = [0.95, 0.38, 0.03]

    for ir, mn, pa, poff, pos, tris in mesh_records:
        pa["min"] = [float(v) for v in pos.min(axis=0)]
        pa["max"] = [float(v) for v in pos.max(axis=0)]
        raw[poff : poff + pos.size * 4] = pos.tobytes()

    bin_part = bytes(raw[bo:])
    new_j = pad4(json.dumps(g, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(new_j) + 8 + len(bin_part)
    out = (
        struct.pack("<4sII", b"glTF", 2, total_len)
        + struct.pack("<II", len(new_j), 0x4E4F534A)
        + new_j
        + struct.pack("<II", len(bin_part), 0x004E4942)
        + bin_part
    )
    ap.write_bytes(out)
    return (len(comps), shifted)


def rasterize_exclusion_mask(tid: str, x0: float, z0: float, grid_n: int, span_m: float, lake_data) -> np.ndarray:
    """Tạo mặt nạ các ô không được đặt nhà kính mới: hồ nước, đường OSM, nhà PBR hiện có, agri_w1 hiện có."""
    blocked = np.zeros((grid_n, grid_n), dtype=bool)
    cell_m = span_m / grid_n

    # 1. Hồ nước
    if lake_data is not None:
        tris_arr, bboxes = lake_data
        for t in tris_arr:
            minx, maxx = float(t[:, 0].min()), float(t[:, 0].max())
            minz, maxz = float(t[:, 1].min()), float(t[:, 1].max())
            if maxx < x0 or minx > x0 + span_m or maxz < z0 or minz > z0 + span_m:
                continue
            ix0 = max(0, int((minx - x0) / cell_m) - 1)
            ix1 = min(grid_n - 1, int((maxx - x0) / cell_m) + 1)
            iz0 = max(0, int((minz - z0) / cell_m) - 1)
            iz1 = min(grid_n - 1, int((maxz - z0) / cell_m) + 1)
            blocked[iz0 : iz1 + 1, ix0 : ix1 + 1] = True

    # 2. Đường OSM, nhà PBR hiện có & agri_w1 hiện có
    glb_checks: list[pathlib.Path] = []
    road_p = ASSETS / f"osm_true_roads_hydro/osm_real_roads_{tid}.glb"
    if road_p.exists():
        glb_checks.append(road_p)
    for q in ("Q1", "Q2", "Q3", "Q4"):
        bp = ASSETS / f"osm_true_buildings/osm_buildings_{tid}_{q}.glb"
        if bp.exists():
            glb_checks.append(bp)

    for gp in glb_checks:
        g, b = read_glb_raw(gp)
        accs, bvs = g.get("accessors", []), g.get("bufferViews", [])
        for m in g.get("meshes", []):
            for pr in m.get("primitives", []):
                pi = pr.get("attributes", {}).get("POSITION")
                if pi is None:
                    continue
                pa = accs[pi]
                pbv = bvs[pa["bufferView"]]
                arr = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)).reshape(-1, 3)
                # Sample nhanh mọi điểm để tô blocked
                step = 1 if "road" in gp.name else 3
                pts = arr[::step]
                ix = np.floor((pts[:, 0] - x0) / cell_m).astype(np.int32)
                iz = np.floor((pts[:, 2] - z0) / cell_m).astype(np.int32)
                ok = (ix >= 0) & (ix < grid_n) & (iz >= 0) & (iz < grid_n)
                blocked[iz[ok], ix[ok]] = True

    # Nở nhẹ 1 ô (6–8m) để chừa khoảng lùi khỏi mép đường & nhà
    p = np.pad(blocked, 1, mode="constant", constant_values=False)
    blocked = (
        p[:-2, :-2] | p[:-2, 1:-1] | p[:-2, 2:]
        | p[1:-1, :-2] | p[1:-1, 1:-1] | p[1:-1, 2:]
        | p[2:, :-2] | p[2:, 1:-1] | p[2:, 2:]
    )

    # Với agri_w1 hiện có, chỉ chặn đúng ô đã có mái nhà kính (không nở rộng 18m xung quanh)
    for fn, atid in EXISTING_AGRI_TILES:
        ap = AGRI_DIR / fn
        if atid == tid and ap.exists():
            g, b = read_glb_raw(ap)
            accs, bvs = g.get("accessors", []), g.get("bufferViews", [])
            for m in g.get("meshes", []):
                if "greenhouse" not in m.get("name", "").lower():
                    continue
                for pr in m.get("primitives", []):
                    pi = pr.get("attributes", {}).get("POSITION")
                    if pi is None:
                        continue
                    pa = accs[pi]
                    pbv = bvs[pa["bufferView"]]
                    arr = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)).reshape(-1, 3)
                    pts = arr[::4]
                    ix = np.floor((pts[:, 0] - x0) / cell_m).astype(np.int32)
                    iz = np.floor((pts[:, 2] - z0) / cell_m).astype(np.int32)
                    ok = (ix >= 0) & (ix < grid_n) & (iz >= 0) & (iz < grid_n)
                    blocked[iz[ok], ix[ok]] = True
    return blocked


def detect_greenhouse_cells_from_satellite(tid: str, ter_glb: pathlib.Path, blocked: np.ndarray, grid_n: int) -> list[tuple[int, int, float]]:
    """Quét ảnh vệ tinh nhúng trong terrain_real_T_*.glb tìm các ô thực sự là mái nhà kính trắng sáng."""
    g, b = read_glb_raw(ter_glb)
    imgs = g.get("images", [])
    if not imgs:
        return []
    bv = g["bufferViews"][imgs[0]["bufferView"]]
    blob = b[bv.get("byteOffset", 0) : bv.get("byteOffset", 0) + bv["byteLength"]]
    pil = Image.open(io.BytesIO(blob)).convert("RGB")
    arr = np.asarray(pil, dtype=np.int16)

    # Thu về đúng độ phân giải grid_n x grid_n
    im_s = Image.fromarray(arr.astype(np.uint8)).resize((grid_n, grid_n), Image.Resampling.BILINEAR)
    s_arr = np.asarray(im_s, dtype=np.int16)
    luma = s_arr.mean(axis=2)
    chroma = s_arr.max(axis=2) - s_arr.min(axis=2)
    # Nhà kính mái PE trắng/xám sáng đặc trưng Đà Lạt: luma > 144 và ít ám xanh rừng cây
    is_gh = (luma > 144) & (chroma < 54) & (~blocked)

    # Giữ các ô có ít nhất 1 ô lân cận cũng sáng (lọc nhiễu điểm đơn lẻ)
    p = np.pad(is_gh.astype(np.int32), 1, mode="constant", constant_values=0)
    nbrs = p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]
    is_gh = is_gh & (nbrs >= 1)

    pts = []
    ys, xs = np.where(is_gh)
    for iz, ix in zip(ys, xs):
        pts.append((int(ix), int(iz), float(luma[iz, ix])))
    return pts


def build_greenhouse_tile_glb(tid: str, ter_glb: pathlib.Path, lake_data, out_glb: pathlib.Path, max_greenhouses: int = 380) -> dict | None:
    sampler = _build_terrain_sampler(ter_glb)
    if sampler is None:
        return None

    m = __import__("re").match(r"T_([EW])(\d{2})_([NS])(\d{2})", tid)
    ix_t = int(m.group(2)) * (-1 if m.group(1) == "W" else 1)
    iy_t = int(m.group(4)) * (-1 if m.group(3) == "S" else 1)
    x0 = ix_t * 2000.0 - 1000.0
    z0 = -iy_t * 2000.0 - 1000.0  # Chú ý: UV v=0 (hàng 0 ảnh) ứng phía Bắc (-iy_t*2000 - 1000)

    # Kiểm tra trực tiếp hướng Z của terrain GLB để ánh xạ pixel (ix, iz) chính xác 100%
    g_t, b_t = read_glb_raw(ter_glb)
    pa_t = g_t["accessors"][0]
    pbv_t = g_t["bufferViews"][pa_t["bufferView"]]
    t_verts = np.frombuffer(b_t, dtype="<f4", count=pa_t["count"] * 3, offset=pbv_t.get("byteOffset", 0) + pa_t.get("byteOffset", 0)).reshape(-1, 3)
    x0 = float(t_verts[:, 0].min())
    z0 = float(t_verts[:, 2].min())

    span_m = 2000.0
    grid_n = 110  # mỗi ô ~18.18m x 18.18m, vừa vặn một cụm 2 nhịp nhà kính 15m x 16m
    cell_m = span_m / grid_n

    blocked = rasterize_exclusion_mask(tid, x0, z0, grid_n, span_m, lake_data)
    cands = detect_greenhouse_cells_from_satellite(tid, ter_glb, blocked, grid_n)
    if not cands:
        print(f"[GREENHOUSE {tid}] Không phát hiện thêm vùng nhà kính trống ngoài vùng đã có.", flush=True)
        return None

    # Chọn tối đa max_greenhouses ô sáng rõ nhất, không đặt lên sườn dốc đứng > 38 độ
    cands.sort(key=lambda c: c[2], reverse=True)

    # Tạo geometry 3 batch: 0=taluy foundation, 1=greenhouse poly dome, 2=night growlight core
    verts_list: list[list[np.ndarray]] = [[], [], []]
    norms_list: list[list[np.ndarray]] = [[], [], []]
    tris_list: list[list[np.ndarray]] = [[], [], []]
    v_counts = [0, 0, 0]

    def add_mesh_chunk(bucket: int, v: np.ndarray, n: np.ndarray, f: np.ndarray):
        base = v_counts[bucket]
        verts_list[bucket].append(v.astype(np.float32))
        norms_list[bucket].append(n.astype(np.float32))
        tris_list[bucket].append((f + base).astype(np.uint32))
        v_counts[bucket] += len(v)

    placed = 0
    for c_ix, c_iz, _ in cands:
        if placed >= max_greenhouses:
            break
        cx = x0 + (c_ix + 0.5) * cell_m
        cz = z0 + (c_iz + 0.5) * cell_m

        # Kiểm tra độ dốc cục bộ trong ô 14x14m
        hw, hd = 7.4, 7.8
        corners_x = np.array([cx - hw, cx + hw, cx - hw, cx + hw, cx])
        corners_z = np.array([cz - hd, cz - hd, cz + hd, cz + hd, cz])
        gy_c = sampler(corners_x, corners_z)
        y_min = float(gy_c.min())
        y_max = float(gy_c.max())
        if y_max - y_min > 8.5:
            continue

        placed += 1
        y_top = y_max + 0.10
        y_bot = y_min - 2.6

        # 1) Bệ taluy đá chẻ ôm kín từ y_bot lên y_top
        bv = np.array([
            [cx - hw, y_bot, cz - hd], [cx + hw, y_bot, cz - hd],
            [cx + hw, y_bot, cz + hd], [cx - hw, y_bot, cz + hd],
            [cx - hw, y_top, cz - hd], [cx + hw, y_top, cz - hd],
            [cx + hw, y_top, cz + hd], [cx - hw, y_top, cz + hd],
        ])
        bf = np.array([
            [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
            [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7],
            [4, 5, 6], [4, 6, 7],
        ])
        bn = np.tile([0.0, 1.0, 0.0], (8, 1))
        add_mesh_chunk(0, bv, bn, bf)

        # 2) Hai nhịp mái vòm cung nhà kính song song dọc trục Z (mỗi nhịp rộng 6.8m, dài 15.2m, cao vách 2.4m + vòm 1.7m)
        arch_prof = [(-3.3, 0.0), (-3.3, 2.3), (-2.1, 3.6), (0.0, 4.15), (2.1, 3.6), (3.3, 2.3), (3.3, 0.0)]
        for offset_x in (-3.6, 3.6):
            ox = cx + offset_x
            ring_f = np.array([[ox + px, y_top + py, cz - 7.5] for px, py in arch_prof])
            ring_b = np.array([[ox + px, y_top + py, cz + 7.5] for px, py in arch_prof])
            gv = np.vstack([ring_f, ring_b])
            m_pts = len(arch_prof)
            gf = []
            for k in range(m_pts - 1):
                gf.append([k, k + 1, m_pts + k + 1])
                gf.append([k, m_pts + k + 1, m_pts + k])
            # Đầu hồi trước & sau
            gf.extend([[0, 1, 5], [1, 2, 4], [2, 3, 4], [0, 5, 6]])
            gf.extend([[m_pts, m_pts + 5, m_pts + 1], [m_pts + 1, m_pts + 4, m_pts + 2], [m_pts + 2, m_pts + 4, m_pts + 3], [m_pts, m_pts + 6, m_pts + 5]])
            gn = np.zeros_like(gv)
            for idx_k, (px, py) in enumerate(arch_prof):
                l = math.hypot(px, max(0.5, py - 1.0))
                nvec = [px / l, max(0.25, (py - 1.0) / l), 0.0]
                gn[idx_k] = nvec
                gn[m_pts + idx_k] = nvec
            add_mesh_chunk(1, gv, gn, np.array(gf))

            # 3) Dải lõi đèn trồng hoa vàng cam ấm 2700K bên trong mỗi nhịp vòm
            lv = np.array([
                [ox - 1.4, y_top + 0.35, cz - 6.6], [ox + 1.4, y_top + 0.35, cz - 6.6],
                [ox + 1.4, y_top + 0.35, cz + 6.6], [ox - 1.4, y_top + 0.35, cz + 6.6],
                [ox - 1.4, y_top + 2.25, cz - 6.6], [ox + 1.4, y_top + 2.25, cz - 6.6],
                [ox + 1.4, y_top + 2.25, cz + 6.6], [ox - 1.4, y_top + 2.25, cz + 6.6],
            ])
            lf = np.array([
                [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
                [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7],
                [4, 5, 6], [4, 6, 7],
            ])
            ln = np.tile([0.0, 1.0, 0.0], (8, 1))
            add_mesh_chunk(2, lv, ln, lf)

    if placed == 0:
        return None

    # Đóng gói GLB 3 mesh sạch sẽ (chỉ 3 draw calls cho cả 380 nhà kính trong ô!)
    mat_specs = [
        ("Agri_Taluy_SplitStone_Foundation", [0.34, 0.33, 0.31, 1.0], 0.88, 0.04, "OPAQUE", False, None),
        ("Dalat_P2_Greenhouse_Poly_Blend80", [0.86, 0.88, 0.90, 0.62], 0.32, 0.05, "BLEND", True, [0.96, 0.38, 0.03]),
        ("Night_GrowLight_2700K_Core", [1.0, 0.62, 0.18, 1.0], 0.35, 0.0, "OPAQUE", False, [1.0, 0.42, 0.03]),
    ]

    bin_chunks = []
    bvs = []
    accs = []
    meshes = []
    nodes = []
    mats = []
    cur_off = 0

    for idx_b, (mname, bc, rough, metal, amode, dsided, em) in enumerate(mat_specs):
        v_all = np.vstack(verts_list[idx_b]).astype("<f4")
        n_all = np.vstack(norms_list[idx_b]).astype("<f4")
        f_all = np.vstack(tris_list[idx_b]).astype("<u4").reshape(-1)

        # V
        vb = v_all.tobytes()
        bv_v = {"buffer": 0, "byteOffset": cur_off, "byteLength": len(vb), "target": 34962}
        bvs.append(bv_v)
        bin_chunks.append(pad4(vb))
        cur_off += len(pad4(vb))
        acc_v = {
            "bufferView": len(bvs) - 1, "componentType": 5126, "count": len(v_all), "type": "VEC3",
            "min": [float(v) for v in v_all.min(axis=0)], "max": [float(v) for v in v_all.max(axis=0)],
        }
        accs.append(acc_v)
        iv = len(accs) - 1

        # N
        nb = n_all.tobytes()
        bv_n = {"buffer": 0, "byteOffset": cur_off, "byteLength": len(nb), "target": 34962}
        bvs.append(bv_n)
        bin_chunks.append(pad4(nb))
        cur_off += len(pad4(nb))
        accs.append({"bufferView": len(bvs) - 1, "componentType": 5126, "count": len(n_all), "type": "VEC3"})
        inrm = len(accs) - 1

        # I
        ib = f_all.tobytes()
        bv_i = {"buffer": 0, "byteOffset": cur_off, "byteLength": len(ib), "target": 34963}
        bvs.append(bv_i)
        bin_chunks.append(pad4(ib))
        cur_off += len(pad4(ib))
        accs.append({"bufferView": len(bvs) - 1, "componentType": 5125, "count": len(f_all), "type": "SCALAR"})
        ii = len(accs) - 1

        mat_d = {
            "name": mname,
            "pbrMetallicRoughness": {"baseColorFactor": bc, "metallicFactor": metal, "roughnessFactor": rough},
            "alphaMode": amode,
            "doubleSided": dsided,
        }
        if em is not None:
            mat_d["emissiveFactor"] = em
        mats.append(mat_d)
        meshes.append({
            "name": mname,
            "primitives": [{"attributes": {"POSITION": iv, "NORMAL": inrm}, "indices": ii, "material": idx_b}],
        })
        nodes.append({"name": mname, "mesh": idx_b})

    g_out = {
        "asset": {"version": "2.0", "generator": "DALAT_3D_GREENHOUSE_BUILDER_W3"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": mats,
        "accessors": accs,
        "bufferViews": bvs,
        "buffers": [{"byteLength": cur_off}],
    }
    write_glb_raw(out_glb, g_out, b"".join(bin_chunks))
    st = validate_glb_file(out_glb)
    print(f"[GREENHOUSE NEW {tid}] placed={placed} greenhouses -> {out_glb.name} ({st['size_bytes']//1024}KB, {st['triangles']} tris)", flush=True)
    return st


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", choices=["east", "west"], required=True)
    args = ap.parse_args()

    lake_data = _load_lake_tris_xz()
    updated_files: list[pathlib.Path] = []

    if args.region == "east":
        # 1. Giải cứu 4 tệp agri_w1_* đang chìm sâu dưới đất Copernicus DEM
        for fn, tid in EXISTING_AGRI_TILES:
            ap_p = AGRI_DIR / fn
            tp_p = ASSETS / f"satellite_dem_tiles/terrain_real_{tid}.glb"
            if ap_p.exists() and tp_p.exists():
                nc, sv = reclamp_existing_agri_glb(ap_p, tp_p)
                validate_glb_file(ap_p)
                updated_files.append(ap_p)
                print(f"[AGRI RESCUED] {fn}: {nc} components, {sv} verts clamped to Copernicus DEM!", flush=True)

    # 2. Sinh cụm nhà kính 3D mới theo ảnh vệ tinh thực cho các ô trong khu vực
    for tid in REGION_TILES[args.region]:
        tp_p = ASSETS / f"satellite_dem_tiles/terrain_real_{tid}.glb"
        if not tp_p.exists():
            continue
        out_p = AGRI_DIR / f"agri_greenhouses_{args.region}_{tid}.glb"
        st = build_greenhouse_tile_glb(tid, tp_p, lake_data, out_p, max_greenhouses=360)
        if st is not None:
            updated_files.append(out_p)

    with sync_lock():
        copied = backup_to_drive(updated_files)
        print(f"[BACKUP] Đã sao lưu {copied} tệp lên Google Drive.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
