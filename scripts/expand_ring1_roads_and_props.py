#!/usr/bin/env python3
"""
expand_ring1_roads_and_props.py — Mở rộng Đường Nhựa PBR 3D Chuẩn OSM & Giao Thông Ring 1 (W4_T2)
- Tải dữ liệu đường & đường sắt từ Official OSM API v0.6 (cache vào dalat_real_cache/osm_ring1/)
  cho 16 ô RING_1 huyết mạch (Đèo Prenn, Mimosa, Tuyền Lâm, Vạn Thành, Tà Nung, Thái Phiên, Trại Mát, Xuân Thọ, Langbiang).
- Dựng 16 tệp `assets/osm_true_roads_hydro/osm_real_roads_<tid>.glb` với đúng 8 vật liệu PBR, vạch kẻ,
  ngựa vằn & taluy bám khít mặt `terrain_real_<tid>.glb` (Copernicus GLO-30 DEM) và lọc ngập mặt hồ.
- Bổ sung tuyến xe chạy (`api/road-traffic-routes.json`) & trụ đèn 5 bóng (`api/road-sidewalk-props.json`) ra RING_1.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict

import numpy as np

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from glb_toolkit import CACHE_DIR, REPO_ROOT, Z0_MSL, backup_to_drive, sync_lock, validate_glb_file
from rebuild_real_dalat_core import (
    LAT0,
    LON0,
    MLAT,
    MLON,
    ROAD_CLASS_SPECS,
    CopernicusGlo30Mosaic,
    MeshBatcher,
    densify_xy,
    format_tile_id,
    tile_bounds,
)
from sync_from_drive import _build_terrain_sampler, _find_terrain_glb_for_tile, _load_lake_tris_xz, _point_in_lake_tris
from upgrade_roads_traffic_props import add_crosswalk_at, add_dashed_strip, build_embedded_road_textures, write_road_glb_repeat

ASSETS = REPO_ROOT / "assets"
API_DIR = REPO_ROOT / "api"
OSM_CACHE_DIR = CACHE_DIR / "osm_ring1"
OSM_CACHE_DIR.mkdir(parents=True, exist_ok=True)

RING1_TARGET_TILES = [
    ("T_E00_S02", 0, -2),
    ("T_E00_S03", 0, -3),
    ("T_E01_S02", 1, -2),
    ("T_W01_S02", -1, -2),
    ("T_W02_N00", -2, 0),
    ("T_W02_N01", -2, 1),
    ("T_W02_S01", -2, -1),
    ("T_W03_N00", -3, 0),
    ("T_E02_N00", 2, 0),
    ("T_E02_N01", 2, 1),
    ("T_E03_N00", 3, 0),
    ("T_E04_N00", 4, 0),
    ("T_E00_N02", 0, 2),
    ("T_E01_N02", 1, 2),
    ("T_W01_N02", -1, 2),
    ("T_E00_N03", 0, 3),
]


def fetch_osm_ways_for_tile(tid: str, ix: int, iy: int) -> tuple[list[dict], list[dict]]:
    cache_fp = OSM_CACHE_DIR / f"{tid}.json"
    if cache_fp.exists():
        doc = json.loads(cache_fp.read_text(encoding="utf-8"))
        return doc.get("roads", []), doc.get("railways", [])

    min_x, max_x, min_y, max_y = tile_bounds(ix, iy)
    # Nở thêm 80m để lấy nối mép liên thông giữa các ô
    pad = 80.0
    south = LAT0 + (min_y - pad) / MLAT
    north = LAT0 + (max_y + pad) / MLAT
    west = LON0 + (min_x - pad) / MLON
    east = LON0 + (max_x + pad) / MLON
    url = f"https://api.openstreetmap.org/api/0.6/map?bbox={west:.6f},{south:.6f},{east:.6f},{north:.6f}"
    req = urllib.request.Request(url, headers={"User-Agent": "DALAT_3D_SIMULATION_AUTO/1.0"})
    raw = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=35) as r:
                raw = r.read()
            break
        except Exception as exc:
            if attempt == 2:
                print(f"[OSM WARN] Không tải được {tid}: {exc}", flush=True)
                return [], []
            time.sleep(1.5)

    root = ET.fromstring(raw)
    nodes = {}
    for nd in root.findall("node"):
        nid = nd.attrib["id"]
        lat = float(nd.attrib["lat"])
        lon = float(nd.attrib["lon"])
        xm = (lon - LON0) * MLON
        ym = (lat - LAT0) * MLAT
        nodes[nid] = (xm, ym)

    roads = []
    railways = []
    for way in root.findall("way"):
        tags = {t.attrib["k"]: t.attrib["v"] for t in way.findall("tag")}
        pts = [nodes[ref.attrib["ref"]] for ref in way.findall("nd") if ref.attrib.get("ref") in nodes]
        if len(pts) < 2:
            continue
        hw = tags.get("highway")
        rw = tags.get("railway")
        if hw in ROAD_CLASS_SPECS:
            lanes_v = 0
            try:
                lanes_v = int(str(tags.get("lanes", "0")).split(";")[0])
            except ValueError:
                lanes_v = 0
            roads.append({
                "id": way.attrib["id"],
                "highway": hw,
                "name": tags.get("name", ""),
                "bridge": tags.get("bridge") == "yes",
                "tunnel": tags.get("tunnel", ""),
                "area": tags.get("area", ""),
                "lanes": lanes_v,
                "pts": [[round(p[0], 2), round(p[1], 2)] for p in pts],
            })
        elif rw in ("rail", "narrow_gauge"):
            railways.append({
                "id": way.attrib["id"],
                "name": tags.get("name", ""),
                "pts": [[round(p[0], 2), round(p[1], 2)] for p in pts],
            })

    cache_fp.write_text(json.dumps({"roads": roads, "railways": railways}, ensure_ascii=False), encoding="utf-8")
    return roads, railways


def main() -> int:
    cop = CopernicusGlo30Mosaic(CACHE_DIR / "copernicus")
    lake_data = _load_lake_tris_xz()
    textures = build_embedded_road_textures()

    road_materials = [
        {
            "name": "Mat_Asphalt_HotMix_Arterial",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "baseColorFactor": [0.92, 0.94, 0.98, 1.0], "roughnessFactor": 0.76, "metallicFactor": 0.04},
            "normalTexture": {"index": 1, "scale": 1.1},
            "doubleSided": True,
        },
        {
            "name": "Mat_Asphalt_Hillside_Street",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "baseColorFactor": [0.98, 0.98, 1.0, 1.0], "roughnessFactor": 0.82, "metallicFactor": 0.03},
            "normalTexture": {"index": 1, "scale": 0.9},
            "doubleSided": True,
        },
        {
            "name": "Mat_Granite_Curbstone",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": 6}, "baseColorFactor": [0.76, 0.78, 0.82, 1.0], "roughnessFactor": 0.72, "metallicFactor": 0.04},
            "normalTexture": {"index": 3, "scale": 0.75},
            "doubleSided": True,
        },
        {
            "name": "Mat_Sidewalk_Terrazzo_Paver",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": 2}, "baseColorFactor": [0.80, 0.78, 0.75, 1.0], "roughnessFactor": 0.78, "metallicFactor": 0.02},
            "normalTexture": {"index": 3, "scale": 0.95},
            "doubleSided": True,
        },
        {
            "name": "Mat_Dalat_SplitGranite_Taluy",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": 4}, "baseColorFactor": [0.85, 0.86, 0.88, 1.0], "roughnessFactor": 0.88, "metallicFactor": 0.03},
            "normalTexture": {"index": 5, "scale": 1.15},
            "doubleSided": True,
        },
        {
            "name": "Mat_Thermoplastic_Yellow",
            "pbrMetallicRoughness": {"baseColorFactor": [0.98, 0.68, 0.04, 1.0], "roughnessFactor": 0.44, "metallicFactor": 0.02},
            "doubleSided": True,
        },
        {
            "name": "Mat_Thermoplastic_White",
            "pbrMetallicRoughness": {"baseColorFactor": [0.92, 0.94, 0.96, 1.0], "roughnessFactor": 0.46, "metallicFactor": 0.02},
            "doubleSided": True,
        },
        {
            "name": "Mat_Bridge_Concrete_Deck",
            "pbrMetallicRoughness": {"baseColorTexture": {"index": 6}, "baseColorFactor": [0.78, 0.80, 0.83, 1.0], "roughnessFactor": 0.76, "metallicFactor": 0.05},
            "doubleSided": True,
        },
    ]
    mat_names = [
        "asphalt_primary", "asphalt_local", "granite_curb", "sidewalk_paver",
        "taluy_embankment", "marking_yellow", "marking_white", "bridge_concrete",
    ]

    updated_files: list[pathlib.Path] = []
    extra_traffic_routes: list[dict] = []
    extra_lamp_props: list[dict] = []

    for tid, ix, iy in RING1_TARGET_TILES:
        roads, railways = fetch_osm_ways_for_tile(tid, ix, iy)
        if not roads and not railways:
            continue

        ter_glb = _find_terrain_glb_for_tile(tid)
        ter_sampler = _build_terrain_sampler(ter_glb) if ter_glb else None

        def sample_y(xs: np.ndarray, yns: np.ndarray) -> np.ndarray:
            if ter_sampler is not None:
                return ter_sampler(xs, -yns)
            return cop.sample_msl_np(xs, yns) - Z0_MSL

        min_x, max_x, min_y, max_y = tile_bounds(ix, iy)
        node_degree = defaultdict(int)
        for rd in roads:
            hw = rd["highway"]
            if hw not in ROAD_CLASS_SPECS or rd.get("tunnel") in ("yes", "building_passage") or rd.get("area") == "yes":
                continue
            if ROAD_CLASS_SPECS[hw][0] <= 2:
                for p in rd["pts"]:
                    node_degree[(round(p[0], 1), round(p[1], 1))] += 1
        major_junctions = {k for k, v in node_degree.items() if v >= 3}

        batches = [MeshBatcher() for _ in range(8)]
        way_cnt = 0

        for rd in roads:
            hw = rd["highway"]
            if hw not in ROAD_CLASS_SPECS or rd.get("tunnel") in ("yes", "building_passage") or rd.get("area") == "yes":
                continue
            tier, base_w, sw_w, has_yellow, has_white = ROAD_CLASS_SPECS[hw]
            raw_pts = [(p[0], p[1]) for p in rd["pts"]]
            if len(raw_pts) < 2:
                continue
            mid_x = 0.5 * (min(p[0] for p in raw_pts) + max(p[0] for p in raw_pts))
            mid_y = 0.5 * (min(p[1] for p in raw_pts) + max(p[1] for p in raw_pts))
            if not (min_x - 60 <= mid_x <= max_x + 60 and min_y - 60 <= mid_y <= max_y + 60):
                continue
            length = sum(math.hypot(raw_pts[i][0] - raw_pts[i - 1][0], raw_pts[i][1] - raw_pts[i - 1][1]) for i in range(1, len(raw_pts)))
            if tier >= 4 and length < 45.0:
                continue

            is_bridge = bool(rd.get("bridge"))
            if not is_bridge and lake_data is not None:
                in_w = sum(1 for p in raw_pts if _point_in_lake_tris(p[0], -p[1], lake_data))
                if in_w >= max(2, int(0.45 * len(raw_pts))):
                    continue

            lanes = rd.get("lanes") or 0
            width_m = max(base_w, float(lanes) * 3.3) if lanes else base_w
            hw_half = width_m * 0.5
            pts_2d = densify_xy(raw_pts, max_step_m=9.0)
            n = len(pts_2d)
            if n < 2:
                continue

            right_xy = []
            for i in range(n):
                p0, p1 = pts_2d[max(0, i - 1)], pts_2d[min(n - 1, i + 1)]
                dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                ln = math.hypot(dx, dy) + 1e-8
                right_xy.append((dy / ln, -dx / ln))

            xs_c = np.array([p[0] for p in pts_2d], dtype=np.float64)
            ys_c = np.array([p[1] for p in pts_2d], dtype=np.float64)
            rxs = np.array([r[0] for r in right_xy], dtype=np.float64)
            rys = np.array([r[1] for r in right_xy], dtype=np.float64)

            zc = sample_y(xs_c, ys_c)
            zl = sample_y(xs_c - rxs * hw_half, ys_c - rys * hw_half)
            zr = sample_y(xs_c + rxs * hw_half, ys_c + rys * hw_half)
            tier_lift = {1: 0.28, 2: 0.22, 3: 0.17, 4: 0.14}[tier]
            z_surf = np.maximum(zc, 0.5 * (zc + np.maximum(zl, zr))) + tier_lift

            if n >= 4 and not is_bridge:
                z_sm = z_surf.copy()
                z_sm[1:-1] = 0.25 * z_surf[:-2] + 0.50 * z_surf[1:-1] + 0.25 * z_surf[2:]
                z_surf = np.maximum(z_sm, zc + tier_lift * 0.75)

            center_xyz = [(float(xs_c[i]), float(z_surf[i]), float(ys_c[i])) for i in range(n)]

            if tier == 4:
                batches[3].add_ribbon(center_xyz, right_xy, [(-hw_half, 0.0, 0.0), (hw_half, 0.0, 1.0)], uv_u_scale=3.2)
            else:
                asphalt_mat = 0 if tier == 1 else 1
                batches[asphalt_mat].add_ribbon(
                    center_xyz, right_xy,
                    [(-hw_half, 0.0, 0.0), (0.0, 0.05, 0.5), (hw_half, 0.0, 1.0)],
                    uv_u_scale=4.5,
                )
                if not is_bridge:
                    if tier == 1 and width_m >= 9.0:
                        add_dashed_strip(batches[5], center_xyz, right_xy, half_w=0.12, dy=0.085, dash_m=3.6, gap_m=3.6)
                        ew = hw_half - 0.5
                        batches[6].add_ribbon(center_xyz, right_xy, [(-ew - 0.12, 0.055, 0.0), (-ew, 0.055, 1.0)], uv_u_scale=4.0)
                        batches[6].add_ribbon(center_xyz, right_xy, [(ew, 0.055, 0.0), (ew + 0.12, 0.055, 1.0)], uv_u_scale=4.0)
                    elif tier <= 2 and width_m >= 5.6:
                        add_dashed_strip(batches[5 if has_yellow else 6], center_xyz, right_xy, half_w=0.10, dy=0.082, dash_m=2.8, gap_m=4.2)

                    if tier <= 2 and width_m >= 6.8 and length >= 30.0:
                        sk = (round(raw_pts[0][0], 1), round(raw_pts[0][1], 1))
                        if sk in major_junctions and n >= 3:
                            p0, p1 = center_xyz[0], center_xyz[1]
                            dx, dyn = p1[0] - p0[0], p1[2] - p0[2]
                            ln = math.hypot(dx, dyn) + 1e-8
                            add_crosswalk_at(batches[6], (p0[0] + dx / ln * 4.5, p0[1], p0[2] + dyn / ln * 4.5), (dx / ln, dyn / ln), hw_half, dy=0.084)

                # Bó vỉa + taluy ôm dốc đèo không hở mép
                outer_e = hw_half
                if sw_w > 0 and tier <= 2:
                    curb_w = 0.24
                    batches[2].add_ribbon(center_xyz, right_xy, [(-hw_half - curb_w, 0.16, 0.0), (-hw_half, 0.16, 0.5), (-hw_half, 0.0, 1.0)], uv_u_scale=2.5)
                    batches[2].add_ribbon(center_xyz, right_xy, [(hw_half, 0.0, 0.0), (hw_half, 0.16, 0.5), (hw_half + curb_w, 0.16, 1.0)], uv_u_scale=2.5)
                    outer_e = hw_half + curb_w + sw_w * 0.7
                    batches[3].add_ribbon(center_xyz, right_xy, [(-outer_e, 0.14, 0.0), (-hw_half - curb_w, 0.16, 1.0)], uv_u_scale=3.0)
                    batches[3].add_ribbon(center_xyz, right_xy, [(hw_half + curb_w, 0.16, 0.0), (outer_e, 0.14, 1.0)], uv_u_scale=3.0)
                skirt_drop = -3.8 if tier == 1 else -2.8
                batches[4].add_ribbon(center_xyz, right_xy, [(-outer_e - 1.4, skirt_drop, 0.0), (-outer_e, 0.10, 1.0)], uv_u_scale=3.5)
                batches[4].add_ribbon(center_xyz, right_xy, [(outer_e, 0.10, 0.0), (outer_e + 1.4, skirt_drop, 1.0)], uv_u_scale=3.5)

            # Lưu tuyến đường chính (>= 180m) cho DalatTrafficStreamer & đèn 5 bóng
            if hw in ("trunk", "primary", "secondary") and length >= 180.0 and len(extra_traffic_routes) < 42:
                pts_route = [[round(float(xs_c[i]), 2), round(float(z_surf[i]) + 0.08, 2), round(float(-ys_c[i]), 2)] for i in range(0, n, max(1, n // 28))]
                if len(pts_route) >= 4:
                    extra_traffic_routes.append({
                        "id": f"ring1_{tid}_{rd['id']}",
                        "name": rd["name"] or f"Tuyến {tid}",
                        "highway": hw,
                        "tile_id": tid,
                        "length_m": round(length, 1),
                        "points_gltf": pts_route,
                    })
                # Thêm 1 trụ đèn mỗi 90m dọc tuyến chính
                for k_l in range(0, n, 10):
                    if len(extra_lamp_props) >= 160:
                        break
                    side = 1 if (k_l // 10) % 2 == 0 else -1
                    lx = xs_c[k_l] + rxs[k_l] * side * (hw_half + 0.8)
                    ly = ys_c[k_l] + rys[k_l] * side * (hw_half + 0.8)
                    lz = z_surf[k_l] + 0.12
                    extra_lamp_props.append({
                        "type": "lamp_5globe",
                        "tile_id": tid,
                        "position_gltf": [round(float(lx), 2), round(float(lz), 2), round(float(-ly), 2)],
                        "rot_y": round(math.atan2(rys[k_l] * side, rxs[k_l] * side), 3),
                    })
            way_cnt += 1

        # Đường sắt răng cưa Đà Lạt - Trại Mát bám Copernicus DEM
        for rw in railways:
            raw_pts = [(p[0], p[1]) for p in rw["pts"]]
            if len(raw_pts) < 2:
                continue
            pts_2d = densify_xy(raw_pts, max_step_m=9.0)
            n = len(pts_2d)
            right_xy = []
            for i in range(n):
                p0, p1 = pts_2d[max(0, i - 1)], pts_2d[min(n - 1, i + 1)]
                dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                ln = math.hypot(dx, dy) + 1e-8
                right_xy.append((dy / ln, -dx / ln))
            xs_c = np.array([p[0] for p in pts_2d], dtype=np.float64)
            ys_c = np.array([p[1] for p in pts_2d], dtype=np.float64)
            zc = sample_y(xs_c, ys_c) + 0.25
            center_xyz = [(float(xs_c[i]), float(zc[i]), float(ys_c[i])) for i in range(n)]
            batches[4].add_ribbon(center_xyz, right_xy, [(-2.4, -1.6, 0.0), (-1.6, 0.0, 0.3), (1.6, 0.0, 0.7), (2.4, -1.6, 1.0)], uv_u_scale=3.5)
            batches[7].add_ribbon(center_xyz, right_xy, [(-0.60, 0.14, 0.0), (-0.46, 0.14, 1.0)], uv_u_scale=2.0)
            batches[7].add_ribbon(center_xyz, right_xy, [(0.46, 0.14, 0.0), (0.60, 0.14, 1.0)], uv_u_scale=2.0)

        nodes = []
        for mi, b in enumerate(batches):
            fin = b.finalize()
            if fin:
                nodes.append({
                    "name": f"OSM_Roads_{tid}_{mat_names[mi]}",
                    "positions": fin[0], "normals": fin[1], "uvs": fin[2], "indices": fin[3], "material": mi,
                })
        if nodes:
            out_fp = ASSETS / "osm_true_roads_hydro" / f"osm_real_roads_{tid}.glb"
            sz = write_road_glb_repeat(out_fp, nodes, road_materials, textures)
            validate_glb_file(out_fp)
            updated_files.append(out_fp)
            print(f"[RING1 ROAD OK] {out_fp.name}: {way_cnt} ways, {sz//1024}KB", flush=True)

    # Mở rộng api/road-traffic-routes.json & api/road-sidewalk-props.json (giữ 100% dữ liệu CORE9 cũ, ghép thêm RING1)
    tr_fp = API_DIR / "road-traffic-routes.json"
    if tr_fp.exists() and extra_traffic_routes:
        tr_doc = json.loads(tr_fp.read_text(encoding="utf-8"))
        routes = tr_doc if isinstance(tr_doc, list) else tr_doc.get("routes", [])
        base_routes = [r for r in routes if not str(r.get("id", "")).startswith("ring1_")]
        merged = base_routes + extra_traffic_routes
        if isinstance(tr_doc, list):
            tr_fp.write_text(json.dumps(merged, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        else:
            tr_doc["routes"] = merged
            tr_doc["total_routes"] = len(merged)
            tr_fp.write_text(json.dumps(tr_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        updated_files.append(tr_fp)
        print(f"[TRAFFIC ROUTES] Tổng {len(merged)} tuyến (+{len(extra_traffic_routes)} RING_1)", flush=True)

    lp_fp = API_DIR / "road-sidewalk-props.json"
    if lp_fp.exists() and extra_lamp_props:
        lp_doc = json.loads(lp_fp.read_text(encoding="utf-8"))
        if isinstance(lp_doc, dict) and "props" in lp_doc:
            base_p = [p for p in lp_doc["props"] if p.get("tile_id") in (None, "T_E00_N00", "T_E01_N00", "T_W01_N00", "T_E00_N01", "T_E00_S01", "T_E01_N01", "T_E01_S01", "T_W01_N01", "T_W01_S01")]
            lp_doc["props"] = base_p + extra_lamp_props
            lp_fp.write_text(json.dumps(lp_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            updated_files.append(lp_fp)
            print(f"[SIDEWALK PROPS] Tổng {len(lp_doc['props'])} đèn/tiện ích (+{len(extra_lamp_props)} RING_1)", flush=True)

    with sync_lock():
        copied = backup_to_drive(updated_files)
        print(f"[BACKUP] Đã sao lưu {copied} tệp đường & giao thông lên Google Drive.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
