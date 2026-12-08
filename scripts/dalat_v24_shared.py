#!/usr/bin/env python3
"""
dalat_v24_shared.py — Thư viện dùng chung cho chiến dịch Đà Lạt 3D v2.4:
- Giới hạn thread BLAS/OMP để chạy an toàn 20 subagent song song
- Định nghĩa hệ tọa độ DALAT_COORDS, 33 ô đường bộ, bảng chia 20 shards
- Bộ lấy mẫu địa hình cục bộ ScopedTerrainSampler (< 100 MB RAM/worker)
- Trình resolve cache & pre-fetch dữ liệu OSM cho đủ 33 ô đường bộ
"""

from __future__ import annotations

import os

for _env_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_env_k, "1")

import argparse
import json
import math
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request
from typing import Any

import numpy as np

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit  # noqa: E402

ASSETS_DIR = REPO_ROOT / "assets"
API_DIR = REPO_ROOT / "api"
DEM_DIR = ASSETS_DIR / "satellite_dem_tiles"
OSM_BLDG_DIR = ASSETS_DIR / "osm_true_buildings"
LEGACY_BT_DIR = ASSETS_DIR / "building_tiles"
ROADS_DIR = ASSETS_DIR / "osm_true_roads_hydro"
VILLAS_DIR = ASSETS_DIR / "french_villas"
WATER_DIR = ASSETS_DIR / "water_bodies"

DALAT_24X7_DIR = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7")
SHARDS_V24_DIR = DALAT_24X7_DIR / "shards_v24"
OSM_V24_CACHE_DIR = DALAT_24X7_DIR / "osm_cache"

LAT0, LON0, Z0_MSL = 11.940419, 108.445259, 1478.0
M_PER_LAT = 110620.0
M_PER_LON = 111320.0 * math.cos(math.radians(LAT0))

RING_0_TILES = [
    "T_W01_S01", "T_E00_S01", "T_E01_S01",
    "T_W01_N00", "T_E00_N00", "T_E01_N00",
    "T_W01_N01", "T_E00_N01", "T_E01_N01",
]
RING_1_TILES = [
    "T_E00_N02", "T_E00_N03", "T_E00_S02", "T_E00_S03",
    "T_E01_N02", "T_E01_S02", "T_E02_N00", "T_E02_N01",
    "T_E03_N00", "T_E04_N00", "T_W01_N02", "T_W01_S02",
    "T_W02_N00", "T_W02_N01", "T_W02_S01", "T_W03_N00",
]
GATEWAY_8_TILES = [
    "T_E00_N04", "T_E04_S02", "T_E05_S03", "T_E06_S03",
    "T_E07_S03", "T_W03_S01", "T_W04_N00", "T_W04_N01",
]
ALL_33_ROAD_TILES = RING_0_TILES + RING_1_TILES + GATEWAY_8_TILES


def resolve_cache_dir() -> pathlib.Path:
    """Dò tìm thư mục cache Copernicus/OSM thật trên đĩa theo thứ tự ưu tiên."""
    candidates = []
    if os.environ.get("DALAT_CACHE_DIR"):
        candidates.append(pathlib.Path(os.environ["DALAT_CACHE_DIR"]))
    candidates.extend([
        pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\INPUT\dalat_real_cache"),
        pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\Root_Diagnostics_Archive\DALAT_3D_SIMULATION\INPUT\dalat_real_cache"),
    ])
    for c in candidates:
        if c.exists() and ((c / "copernicus").exists() or (c / "osm_ring1").exists()):
            return c
    return candidates[-1]


def parse_tile_id(tid: str) -> tuple[int, int]:
    m = re.search(r"T_([EW])(\d+)_([NS])(\d+)", tid)
    if not m:
        raise ValueError(f"Tile ID không hợp lệ: {tid}")
    ix = int(m.group(2)) * (1 if m.group(1) == "E" else -1)
    iy = int(m.group(4)) * (1 if m.group(3) == "N" else -1)
    return ix, iy


def format_tile_id(ix: int, iy: int) -> str:
    ew = f"E{ix:02d}" if ix >= 0 else f"W{-ix:02d}"
    ns = f"N{iy:02d}" if iy >= 0 else f"S{-iy:02d}"
    return f"T_{ew}_{ns}"


def tile_bounds_m(ix: int, iy: int) -> tuple[float, float, float, float]:
    """Trả về (xmin, xmax, ymin, ymax) theo hệ mét địa phương (x Đông, y Bắc)."""
    cx = ix * 2000.0
    cy = iy * 2000.0
    return cx - 1000.0, cx + 1000.0, cy - 1000.0, cy + 1000.0


def ring_dist(ix: int, iy: int) -> int:
    return max(abs(ix), abs(iy))


def xy_to_latlon(x_m: float, y_m: float) -> tuple[float, float]:
    return LAT0 + y_m / M_PER_LAT, LON0 + x_m / M_PER_LON


def latlon_to_xy(lat: float, lon: float) -> tuple[float, float]:
    return (lon - LON0) * M_PER_LON, (lat - LAT0) * M_PER_LAT


def get_all_57_osm_tids() -> list[str]:
    tids = set()
    for p in OSM_BLDG_DIR.glob("*.glb"):
        m = re.search(r"(T_[EW]\d+_[NS]\d+)", p.name)
        if m:
            tids.add(m.group(1))
    return sorted(tids)


def get_all_133_bt_files() -> list[str]:
    return sorted(p.name for p in LEGACY_BT_DIR.glob("*.glb"))


def _chunk_list(items: list[str], counts: list[int]) -> list[list[str]]:
    res = []
    idx = 0
    for c in counts:
        res.append(items[idx : idx + c])
        idx += c
    if idx < len(items):
        res[-1].extend(items[idx:])
    return res


def get_shard_spec(shard_id: int) -> dict[str, Any]:
    """Trả về danh sách tác vụ chuẩn xác cho shard 1..20."""
    if 1 <= shard_id <= 9:
        tids = get_all_57_osm_tids()
        # 57 ô chia 9 nhóm: 7,7,7,6,6,6,6,6,6
        base = len(tids) // 9
        rem = len(tids) % 9
        counts = [base + (1 if i < rem else 0) for i in range(9)]
        chunks = _chunk_list(tids, counts)
        return {"shard_id": shard_id, "kind": "osm_buildings", "items": chunks[shard_id - 1]}
    if 10 <= shard_id <= 14:
        files = get_all_133_bt_files()
        base = len(files) // 5
        rem = len(files) % 5
        counts = [base + (1 if i < rem else 0) for i in range(5)]
        chunks = _chunk_list(files, counts)
        return {"shard_id": shard_id, "kind": "legacy_building_tiles", "items": chunks[shard_id - 10]}
    if shard_id == 15:
        villas = sorted(p.name for p in VILLAS_DIR.glob("fv_*.glb"))
        return {"shard_id": 15, "kind": "french_villas", "items": villas}
    if 16 <= shard_id <= 18:
        base = len(ALL_33_ROAD_TILES) // 3
        rem = len(ALL_33_ROAD_TILES) % 3
        counts = [base + (1 if i < rem else 0) for i in range(3)]
        chunks = _chunk_list(ALL_33_ROAD_TILES, counts)
        return {"shard_id": shard_id, "kind": "roads_33", "items": chunks[shard_id - 16]}
    if shard_id == 19:
        return {"shard_id": 19, "kind": "traffic_streamer_js", "items": ["js/traffic_streamer.js"]}
    if shard_id == 20:
        return {"shard_id": 20, "kind": "qa_script_v24", "items": ["scripts/qa_streetscape_balcony_v24_audit.py"]}
    raise ValueError(f"Shard ID không hợp lệ: {shard_id}")


class ScopedTerrainSampler:
    """
    Bộ lấy mẫu cao độ Copernicus GLO-30 & terrain_real_T_*.glb theo đúng phạm vi ô,
    giữ mức tiêu thụ RAM mỗi tiến trình con dưới ~100 MB khi chạy 20 subagent song song.
    """

    def __init__(self, tile_ids: list[str] | None = None, pad_rings: int = 1) -> None:
        self.tiles: dict[tuple[int, int], tuple[float, float, float, float, int, int, np.ndarray]] = {}
        self._cache_dir = resolve_cache_dir()
        self._dem11: np.ndarray | None = None
        self._dem12: np.ndarray | None = None
        self._geotiff_tried = False

        load_coords: set[tuple[int, int]] = set()
        if tile_ids:
            for tid in tile_ids:
                ix, iy = parse_tile_id(tid)
                for dx in range(-pad_rings, pad_rings + 1):
                    for dy in range(-pad_rings, pad_rings + 1):
                        load_coords.add((ix + dx, iy + dy))
        else:
            for tid in RING_0_TILES:
                load_coords.add(parse_tile_id(tid))

        for ix, iy in sorted(load_coords):
            self._load_single_tile(ix, iy)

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

    def _load_single_tile(self, ix: int, iy: int) -> bool:
        if (ix, iy) in self.tiles:
            return True
        tid = format_tile_id(ix, iy)
        p = DEM_DIR / f"terrain_real_{tid}.glb"
        if not p.exists():
            return False
        try:
            g, b = glb_toolkit.read_glb_raw(p)
            pr = g["meshes"][0]["primitives"][0]
            pa = g["accessors"][pr["attributes"]["POSITION"]]
            pbv = g["bufferViews"][pa["bufferView"]]
            off = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            arr = np.frombuffer(b, dtype="<f4", count=pa["count"] * 3, offset=off).reshape(-1, 3)
            grid = self._extract_regular_grid(arr)
            if grid is not None:
                self.tiles[(ix, iy)] = grid
                return True
        except Exception:
            return False
        return False

    def _ensure_geotiff(self) -> None:
        if self._geotiff_tried:
            return
        self._geotiff_tried = True
        try:
            import tifffile
            cop = self._cache_dir / "copernicus"
            p11 = cop / "N11_E108.tif"
            p12 = cop / "N12_E108.tif"
            if p11.exists():
                self._dem11 = tifffile.imread(str(p11)).astype(np.float32)
            if p12.exists():
                self._dem12 = tifffile.imread(str(p12)).astype(np.float32)
        except Exception:
            pass

    @staticmethod
    def _bilinear(grid_tuple, x: float, z: float) -> float:
        x0, x1, z0, z1, nx, nz, y_grid = grid_tuple
        u = float(np.clip((x - x0) / max(1e-6, x1 - x0), 0.0, 1.0)) * (nx - 1)
        v = float(np.clip((z - z0) / max(1e-6, z1 - z0), 0.0, 1.0)) * (nz - 1)
        c0 = min(nx - 2, max(0, int(math.floor(u))))
        r0 = min(nz - 2, max(0, int(math.floor(v))))
        fc = u - c0
        fr = v - r0
        return float(
            y_grid[r0, c0] * (1.0 - fr) * (1.0 - fc)
            + y_grid[r0, c0 + 1] * (1.0 - fr) * fc
            + y_grid[r0 + 1, c0] * fr * (1.0 - fc)
            + y_grid[r0 + 1, c0 + 1] * fr * fc
        )

    def sample(self, x_gltf: float, z_gltf: float) -> float:
        ix = int(round(x_gltf / 2000.0))
        iy = int(round((-z_gltf) / 2000.0))
        if (ix, iy) not in self.tiles:
            self._load_single_tile(ix, iy)
        if (ix, iy) in self.tiles:
            return self._bilinear(self.tiles[(ix, iy)], x_gltf, z_gltf)

        self._ensure_geotiff()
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
            arr[r0, c0] * (1.0 - fr) * (1.0 - fc)
            + arr[r0, c0 + 1] * (1.0 - fr) * fc
            + arr[r0 + 1, c0] * fr * (1.0 - fc)
            + arr[r0 + 1, c0 + 1] * fr * fc
        )
        return float(val - Z0_MSL)

    def sample_xy(self, x_m: float, y_m: float) -> float:
        return self.sample(x_m, -y_m)


def resolve_osm_tile_path(tid: str) -> pathlib.Path | None:
    p_local = OSM_V24_CACHE_DIR / f"{tid}.json"
    if p_local.exists() and p_local.stat().st_size > 20:
        return p_local
    p_ring1 = resolve_cache_dir() / "osm_ring1" / f"{tid}.json"
    if p_ring1.exists() and p_ring1.stat().st_size > 20:
        return p_ring1
    return None


def _parse_overpass_elements(elements: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    nodes: dict[int, tuple[float, float]] = {}
    for el in elements:
        if el.get("type") == "node":
            lat = el.get("lat")
            lon = el.get("lon")
            if lat is not None and lon is not None:
                nodes[int(el["id"])] = latlon_to_xy(float(lat), float(lon))

    roads: list[dict[str, Any]] = []
    railways: list[dict[str, Any]] = []
    for el in elements:
        if el.get("type") != "way":
            continue
        tags = el.get("tags") or {}
        pts: list[list[float]] = []
        if "geometry" in el and isinstance(el["geometry"], list):
            for g in el["geometry"]:
                x_m, y_m = latlon_to_xy(float(g["lat"]), float(g["lon"]))
                pts.append([round(x_m, 2), round(y_m, 2)])
        elif "nodes" in el and isinstance(el["nodes"], list):
            for nid in el["nodes"]:
                xy = nodes.get(int(nid))
                if xy is not None:
                    pts.append([round(xy[0], 2), round(xy[1], 2)])
        if len(pts) < 2:
            continue

        hw = tags.get("highway", "")
        rw = tags.get("railway", "")
        try:
            lanes = int(str(tags.get("lanes", "0")).split(";")[0].strip() or "0")
        except Exception:
            lanes = 0

        item = {
            "id": str(el.get("id", "")),
            "highway": hw,
            "name": tags.get("name", ""),
            "bridge": str(tags.get("bridge", "")).lower() in ("yes", "viaduct", "true", "1"),
            "tunnel": str(tags.get("tunnel", "")),
            "area": str(tags.get("area", "")),
            "lanes": lanes,
            "oneway": str(tags.get("oneway", "")),
            "pts": pts,
        }
        if hw:
            roads.append(item)
        elif rw:
            item["railway"] = rw
            railways.append(item)

    return {"roads": roads, "railways": railways}


def _fetch_osm_overpass(xmin: float, xmax: float, ymin: float, ymax: float) -> dict[str, list[dict[str, Any]]] | None:
    s_lat, w_lon = xy_to_latlon(xmin - 120.0, ymin - 120.0)
    n_lat, e_lon = xy_to_latlon(xmax + 120.0, ymax + 120.0)
    query = (
        f"[out:json][timeout:45];("
        f'way["highway"]({s_lat:.6f},{w_lon:.6f},{n_lat:.6f},{e_lon:.6f});'
        f'way["railway"]({s_lat:.6f},{w_lon:.6f},{n_lat:.6f},{e_lon:.6f});'
        f");out body;>;out skel qt;"
    )
    endpoints = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
        "https://lz4.overpass-api.de/api/interpreter",
    ]
    data_bytes = urllib.parse.urlencode({"data": query}).encode("utf-8")
    for url in endpoints:
        try:
            req = urllib.request.Request(
                url,
                data=data_bytes,
                headers={"User-Agent": "Dalat3DSimulation-v24/1.0"},
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            elements = raw.get("elements") or []
            if elements:
                return _parse_overpass_elements(elements)
        except Exception:
            continue

    # Fallback chính thức OSM API 0.6 chia lưới 2x2 (tránh giới hạn bbox)
    all_elements: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, int]] = set()
    xm = 0.5 * (xmin + xmax)
    ym = 0.5 * (ymin + ymax)
    subs = [
        (xmin - 80, xm + 40, ymin - 80, ym + 40),
        (xm - 40, xmax + 80, ymin - 80, ym + 40),
        (xmin - 80, xm + 40, ym - 40, ymax + 80),
        (xm - 40, xmax + 80, ym - 40, ymax + 80),
    ]
    ok_subs = 0
    for sx0, sx1, sy0, sy1 in subs:
        slat, wlon = xy_to_latlon(sx0, sy0)
        nlat, elon = xy_to_latlon(sx1, sy1)
        url_06 = f"https://api.openstreetmap.org/api/0.6/map.json?bbox={wlon:.6f},{slat:.6f},{elon:.6f},{nlat:.6f}"
        try:
            req = urllib.request.Request(url_06, headers={"User-Agent": "Dalat3DSimulation-v24/1.0"})
            with urllib.request.urlopen(req, timeout=40) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            for el in raw.get("elements") or []:
                k = (str(el.get("type")), int(el.get("id", 0)))
                if k not in seen_keys:
                    seen_keys.add(k)
                    all_elements.append(el)
            ok_subs += 1
        except Exception:
            continue
    if ok_subs > 0 and all_elements:
        return _parse_overpass_elements(all_elements)
    return None


def prefetch_osm_33_tiles(force: bool = False) -> dict[str, Any]:
    """Đảm bảo đủ 33 tệp cache OSM cho 9 ô RING_0 + 16 ô RING_1 + 8 ô cửa ngõ."""
    OSM_V24_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {"ok": 0, "failed": [], "details": {}}
    for tid in ALL_33_ROAD_TILES:
        existing = resolve_osm_tile_path(tid)
        if existing is not None and not force:
            try:
                data = json.loads(existing.read_text(encoding="utf-8"))
                n_r = len(data.get("roads") or [])
                if n_r > 0:
                    results["ok"] += 1
                    results["details"][tid] = {"source": str(existing), "roads": n_r}
                    continue
            except Exception:
                pass

        ix, iy = parse_tile_id(tid)
        xmin, xmax, ymin, ymax = tile_bounds_m(ix, iy)
        fetched = None
        for attempt in range(3):
            fetched = _fetch_osm_overpass(xmin, xmax, ymin, ymax)
            if fetched is not None and len(fetched.get("roads") or []) > 0:
                break
            time.sleep(1.5 + attempt * 1.5)

        out_p = OSM_V24_CACHE_DIR / f"{tid}.json"
        if fetched is not None:
            out_p.write_text(json.dumps(fetched, ensure_ascii=False), encoding="utf-8")
            n_r = len(fetched.get("roads") or [])
            results["ok"] += 1
            results["details"][tid] = {"source": "overpass/osm06", "roads": n_r}
            print(f"[OSM] {tid}: {n_r} roads -> {out_p.name}", flush=True)
        else:
            results["failed"].append(tid)
            print(f"[OSM][WARN] Không tải được {tid}", flush=True)
        time.sleep(0.4)

    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="Quản lý cache & chia shard Đà Lạt 3D v2.4")
    ap.add_argument("--prefetch-osm", action="store_true", help="Tải bổ sung OSM cache cho đủ 33 ô đường bộ")
    ap.add_argument("--force", action="store_true", help="Tải lại kể cả khi đã có cache")
    ap.add_argument("--print-shards", action="store_true", help="In bảng chia 20 shards")
    args = ap.parse_args()

    if args.print_shards:
        for sid in range(1, 21):
            sp = get_shard_spec(sid)
            print(f"Shard {sid:02d} [{sp['kind']}]: {len(sp['items'])} items -> {sp['items'][:2]}")
    if args.prefetch_osm:
        res = prefetch_osm_33_tiles(force=args.force)
        print(json.dumps({"ok": res["ok"], "failed": res["failed"]}, ensure_ascii=False, indent=2))
        if res["failed"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
