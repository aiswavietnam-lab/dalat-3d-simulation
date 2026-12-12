#!/usr/bin/env python3
"""
Đồng bộ tự động tài nguyên 3D Đà Lạt (GLB, JSON, địa danh, rừng thông, nhà dân, đường phố)
từ Google Drive lên GitHub Pages.
- Hỗ trợ 2 chế độ truy cập Drive:
  1) `gdrive` CLI (mặc định trên Antigravity Cloud VM)
  2) Google Drive API v3 (trên GitHub Actions qua GOOGLE_SERVICE_ACCOUNT_JSON,
     GDRIVE_OAUTH_REFRESH_TOKEN + GDRIVE_CLIENT_ID + GDRIVE_CLIENT_SECRET, hoặc GDRIVE_API_KEY)
- Bảo vệ giao diện điện thoại, bộ vật liệu PBR Poly Haven & bộ render Realtime trên GitHub:
  mặc định KHÔNG ghi đè `index.html`, `css/`, `js/` trừ khi bật `--sync-viewer`.
- Tự động khử trùng lặp các tile đời cũ bị phủ bởi bản mới (`satellite_dem_tiles`,
  `osm_true_buildings`, `vegetation`) và bỏ qua `heightmap_*.json` không dùng trên web để giữ
  dung lượng GitHub Pages tối ưu.
"""
import argparse
import base64
import concurrent.futures
import datetime
import json
import math
import os
import pathlib
import re
import shutil
import struct
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
STATE_FILE = ROOT / "scripts" / "drive_state.json"
TILE_ID_REGEX = re.compile(r"(T_[EW]\d{2}_[NS]\d{2})")
QUARTER_SUFFIX_RE = re.compile(r"_(Q[1-4])(?:\.[^.]+)?$", re.IGNORECASE)

FOLIAGE_PBR_CORE_FILES = {
    "pine_dalat_tall.glb",
    "pine_dalat_tall_lod1.glb",
    "pine_dalat_medium.glb",
    "pine_dalat_medium_lod1.glb",
    "pine_dalat_young.glb",
    "pine_dalat_windswept.glb",
    "mai_anh_dao.glb",
    "da_quy_bush.glb",
    "phuong_tim_dalat.glb",
    "cam_tu_cau_bush.glb",
    "cypress_villa_park_dalat.glb",
    "jacaranda_purple.glb",
    "weeping_willow.glb",
    "forest_fern_clump.glb",
    "tea_bush_row_lod.glb",
    "cypress_heritage.glb",
    "hydrangea_bush.glb",
    "tree_fern.glb",
}

CORE25_TIDS = {
    f"T_{'W' if ix < 0 else 'E'}{abs(ix):02d}_{'S' if iy < 0 else 'N'}{abs(iy):02d}"
    for iy in range(-2, 3)
    for ix in range(-2, 3)
}
RING0_TIDS = {
    f"T_{'W' if ix < 0 else 'E'}{abs(ix):02d}_{'S' if iy < 0 else 'N'}{abs(iy):02d}"
    for iy in (-1, 0, 1)
    for ix in (-1, 0, 1)
}
RING1_TIDS = {
    f"T_{'W' if ix < 0 else 'E'}{abs(ix):02d}_{'S' if iy < 0 else 'N'}{abs(iy):02d}"
    for iy in range(-3, 4)
    for ix in range(-3, 4)
}
# Các ô ngoài CORE25 từng bị lệch cao độ hoặc vỡ địa hình Terrarium đã có bản _Q1.._Q4 chuẩn trên Drive
OUTER_UPGRADED_QUAD_TIDS = {
    "T_W05_S02", "T_E04_S02", "T_W01_N05", "T_E00_N05",
    "T_W04_N03", "T_W04_N04", "T_W04_N05",
    "T_E05_S04", "T_E07_S03", "T_E07_S04", "T_E07_S05",
    # 21 ô osm_true_buildings nâng cấp đồng bộ sang _Q1.._Q4 PBR ở Wave 3
    "T_E00_N03", "T_E00_S03", "T_E01_N03", "T_E02_N03", "T_E03_N00", "T_E03_N01", "T_E03_N02",
    "T_E03_S01", "T_E04_N00", "T_E04_N01", "T_E05_S03", "T_E06_S03", "T_E06_S04", "T_W01_N03",
    "T_W01_S03", "T_W03_N00", "T_W03_N04", "T_W04_N00", "T_W04_S01", "T_W05_N04", "T_W05_S01",
}

DATA_FILES = {
    "data/world_ui_specs/camera_presets_dalat.json": ("1728JaLRrZa2Kbfj8NTPNlfn2-e_a269e", "camera_presets_dalat.json"),
    "data/references/dalat_core_seeds.json": ("1QG08-I2jFXWTZlTfhaASzRP7GXoWWuDX", "dalat_core_seeds.json"),
    "state/TILE_GRID_SPEC.json": ("14D9jOHsfcd7crFzHAjM1D9p_y2MQmnnx", "TILE_GRID_SPEC.json"),
}

ASSET_FOLDERS = [
    ("satellite_dem_tiles", "1bkiDPZCvLzXcA4mGWEN1GJD4lXBz7snw"),
    ("terrain_tiles", "1Mmw2MAvM4zWSD9_pB8_n-xNEWQ0snEVD"),
    ("terrain_tiles_ring1_ext", "1fpxtzfrQ5fqls0qBxEX-Jn2Yo9TVyKsc"),
    ("terrain_tiles_ring2", "1cZJQ4S_m5PLxE3MNmx1z-hvBzNnfrfrW"),
    ("water_bodies", "1p-r7PeKDLPtU8IM3yy_iWM5ODCYNAOxY"),
    ("natural_wonders_pbr", "1O9tp9DRNOYfjx8EI4aAzA4KraRMiP5Kd"),
    ("foliage_pbr_ultra", "17Glyk070DuA7VIkk6m38jsr1BDp_NiR2"),
    ("vegetation", "1HaRb4wLyLkHKjQAnaTVHllWkysgr1kRg"),
    ("vegetation_expanded", "1RYnBkMNngZ-q17uzzLvsDswuDaTbF5fe"),
    ("hero_landmarks_ultra", "1YbzG2s6cijkl2AX-Kh-FbRZT5Ddd1z4A"),
    ("landmarks", "14Ra-AgsC1Ajtao86wx0lvcCCEHm_Fbf-"),
    ("french_villas", "1woX_LL92dQBM68nMoA9VlUhTZZOk1W0p"),
    ("tourism_complexes", "1WA_quOOVBG3mHfyi-4u_vm23m0SeJcWp"),
    ("agri_landscapes", "1Bwv0bDJBaPWFC_8Ft1qsVigQwjzJXTl7"),
    ("ring3_districts_ultra", "1vKSwnoYKAWUveniP-nb5AegV82J-jTOZ"),
    ("osm_true_buildings", "1ES9NV3JXMcXgbjyvIHWkjBRvBew9XbRb"),
    ("building_tiles", "1FiUTNcGW3Wl7IGfuGTw_zO3Oh1cxvPVa"),
    ("urban_wards_tiles", "1fMPnbX4XHalKxba7Af1kvYbm3U10klBZ"),
    ("osm_true_roads_hydro", "1Dl-n2z0j1mH3InryZca8UYN2iWAYZamm"),
    ("infrastructure_buildings", "1wcjuRNhHP2tv8iMyvglrpU9Pnrgz_jSR"),
    ("transport_infra", "1jLBfgW1T0qWs74MXUpI6n8Tu_kpIwGt0"),
    ("urban_life_props", "1E23-McKgvU0lgftjvMqqisLNFnLfGi5H"),
    ("sourced_library/urban_props", "1MVMVQ2hnBzRTZOSHwNK-UgyKT2a_mguI"),
    ("sourced_library/landmarks", "1P8wAefoQejAOMJtii7XUHFWfJk4fWiC2"),
    ("sourced_library/vegetation", "1zk2zhxbW28LJXWdehk0Qa5GFy6eLMHCC"),
    ("scene", "1RJnTMKFXkoiLEVm4ZYVD5HPyAgi8K04c"),
]

WEB_VIEWER_FOLDERS = [
    ("", "1ozm11VMa2dmK99lVvnjKv-HAeQhbjpJD", (".html",)),
    ("css", "1jLKnM9RnDtq6iw165y8GvR-1Dra1I2SF", (".css",)),
    ("js", "1OItlg-st_cgkb464_Emk8_8dWJUVSwbL", (".js",)),
    ("js/vendor", "1uGmnngKr_ls5uaIp4yKEXuiN27M9aPan", (".js",)),
]

# Nhóm ưu tiên khử trùng lặp theo Tile ID (thư mục đứng trước thắng thư mục đứng sau)
DEDUPE_PRIORITY_GROUPS = [
    (["satellite_dem_tiles", "terrain_tiles", "terrain_tiles_ring1_ext", "terrain_tiles_ring2"], (".glb", ".gltf"), None),
    (["osm_true_buildings", "building_tiles", "urban_wards_tiles"], (".glb", ".gltf"), None),
    (["vegetation", "vegetation_expanded"], (".json",), lambda n: n.startswith("instances_")),
]


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


DUPLICATE_SUFFIX_RE = re.compile(r"^(.*)\s+\((\d+)\)(\.[^.]+)$")


def _read_win_drive_id(path: pathlib.Path) -> str:
    try:
        with open(str(path) + ":user.drive.id", "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    except Exception:
        return ""


def _discover_local_drive_root(explicit_root: str = "") -> pathlib.Path | None:
    target_id = "1qOT1FvYmbqJWgwBSKP4Q8zfVMUqnHuvw"
    cands = []
    if explicit_root:
        cands.append(pathlib.Path(explicit_root))
    for drv in ("G:", "I:", "H:", "F:", "E:", "D:"):
        cands.append(pathlib.Path(f"{drv}/My Drive/02 JOB/02 WORKING/VIBE CODE/DALAT_3D_SIMULATION"))
    for c in cands:
        if c.exists() and c.is_dir():
            did = _read_win_drive_id(c)
            if not did or did == target_id:
                return c
    return None


class DriveClient:
    def __init__(self, local_drive_root: str = ""):
        self.mode = None
        self.access_token = None
        self.api_key = None
        self.local_root = None
        self.local_folder_map = {}

        if shutil.which("gdrive"):
            self.mode = "cli"
            return

        sa_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
        if sa_json:
            self.access_token = self._token_from_service_account(json.loads(sa_json))
            self.mode = "api"
            return

        rt = os.environ.get("GDRIVE_OAUTH_REFRESH_TOKEN", "").strip()
        cid = os.environ.get("GDRIVE_CLIENT_ID", "").strip()
        csec = os.environ.get("GDRIVE_CLIENT_SECRET", "").strip()
        if rt and cid and csec:
            self.access_token = self._token_from_refresh(rt, cid, csec)
            self.mode = "api"
            return

        api_key = os.environ.get("GDRIVE_API_KEY", "").strip()
        if api_key:
            self.api_key = api_key
            self.mode = "api"
            return

        local_root = _discover_local_drive_root(local_drive_root)
        if local_root is not None:
            self.local_root = local_root
            self.local_folder_map = self._index_local_folders(local_root)
            self.mode = "local_mount"
            return

        raise RuntimeError(
            "Không tìm thấy `gdrive` CLI, Secret Google Drive, hoặc thư mục Drive mounted cục bộ."
        )

    def _index_local_folders(self, root: pathlib.Path) -> dict:
        fmap = {}
        root_id = _read_win_drive_id(root)
        if root_id:
            fmap[root_id] = root
        for base, dirs, _ in os.walk(root):
            rel = os.path.relpath(base, root)
            depth = 0 if rel == "." else len(rel.split(os.sep))
            if depth >= 3:
                dirs[:] = []
                continue
            for d in list(dirs):
                if d.startswith(".") or d in ("history", "results", "locks", "contact_sheets", "prompts", "neon_boards", "neon_results"):
                    dirs.remove(d)
                    continue
                dp = pathlib.Path(base) / d
                did = _read_win_drive_id(dp)
                if did:
                    fmap[did] = dp
        return fmap

    def _token_from_service_account(self, sa: dict) -> str:
        now = int(time.time())
        header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
        payload = _b64url(
            json.dumps(
                {
                    "iss": sa["client_email"],
                    "scope": "https://www.googleapis.com/auth/drive.readonly",
                    "aud": sa.get("token_uri", "https://oauth2.googleapis.com/token"),
                    "iat": now,
                    "exp": now + 3600,
                },
                separators=(",", ":"),
            ).encode()
        )
        signing_input = f"{header}.{payload}".encode("ascii")
        with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as tf:
            tf.write(sa["private_key"])
            key_path = tf.name
        try:
            sig = subprocess.check_output(
                ["openssl", "dgst", "-sha256", "-sign", key_path],
                input=signing_input,
            )
        finally:
            try:
                os.unlink(key_path)
            except OSError:
                pass
        assertion = f"{header}.{payload}.{_b64url(sig)}"
        body = urllib.parse.urlencode(
            {
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            sa.get("token_uri", "https://oauth2.googleapis.com/token"),
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))["access_token"]

    def _token_from_refresh(self, refresh_token: str, client_id: str, client_secret: str) -> str:
        body = urllib.parse.urlencode(
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://oauth2.googleapis.com/token",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))["access_token"]

    def _api_headers(self):
        return {"Authorization": f"Bearer {self.access_token}"} if self.access_token else {}

    def list_folder(self, fid: str, exts=(".glb", ".gltf", ".json")) -> dict:
        if self.mode == "local_mount":
            folder_path = self.local_folder_map.get(fid)
            if not folder_path or not folder_path.exists():
                return {}
            best = {}
            for entry in os.scandir(folder_path):
                if not entry.is_file():
                    continue
                fn_raw = entry.name
                if fn_raw.startswith("_") or fn_raw == "dalat_master_scene.glb" or fn_raw == "desktop.ini":
                    continue
                m_dup = DUPLICATE_SUFFIX_RE.match(fn_raw)
                fn_logical = f"{m_dup.group(1)}{m_dup.group(3)}" if m_dup else fn_raw
                if not fn_logical.endswith(exts):
                    continue
                st = entry.stat()
                dt_utc = datetime.datetime.fromtimestamp(st.st_mtime, tz=datetime.timezone.utc)
                mod_iso = dt_utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{int(dt_utc.microsecond / 1000):03d}Z"
                did = _read_win_drive_id(pathlib.Path(entry.path)) or entry.path
                item = {
                    "id": did,
                    "local_path": entry.path,
                    "name": fn_logical,
                    "modifiedTime": mod_iso,
                    "size": str(st.st_size),
                    "_mtime": st.st_mtime,
                }
                if fn_logical not in best or st.st_mtime > best[fn_logical]["_mtime"]:
                    best[fn_logical] = item
            for v in best.values():
                v.pop("_mtime", None)
            return best

        if self.mode == "cli":
            out = subprocess.check_output(["gdrive", "readonly", "ls", fid, "--json"], text=True)
            data = json.loads(out)
            items = data.get("files", []) if isinstance(data, dict) else data
        else:
            items = []
            page_token = None
            while True:
                params = {
                    "q": f"'{fid}' in parents and trashed = false",
                    "fields": "nextPageToken,files(id,name,mimeType,modifiedTime,size)",
                    "pageSize": "1000",
                    "supportsAllDrives": "true",
                    "includeItemsFromAllDrives": "true",
                }
                if self.api_key:
                    params["key"] = self.api_key
                if page_token:
                    params["pageToken"] = page_token
                url = "https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode(params)
                req = urllib.request.Request(url, headers=self._api_headers())
                with urllib.request.urlopen(req, timeout=30) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                items.extend(payload.get("files", []))
                page_token = payload.get("nextPageToken")
                if not page_token:
                    break

        best = {}
        for it in items:
            fn = it.get("name", "")
            if it.get("mimeType") == "application/vnd.google-apps.folder":
                continue
            if fn.startswith("_") or fn == "dalat_master_scene.glb":
                continue
            if not fn.endswith(exts):
                continue
            if fn not in best or it.get("modifiedTime", "") > best[fn].get("modifiedTime", ""):
                best[fn] = it
        return best

    def download(self, file_id: str, dest: pathlib.Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        try:
            if self.mode == "local_mount":
                shutil.copy2(file_id, tmp)
            elif self.mode == "cli":
                subprocess.check_call(
                    ["gdrive", "readonly", "download", file_id, "--out", str(tmp)],
                    stdout=subprocess.DEVNULL,
                )
            else:
                params = {"alt": "media", "supportsAllDrives": "true"}
                if self.api_key:
                    params["key"] = self.api_key
                url = f"https://www.googleapis.com/drive/v3/files/{urllib.parse.quote(file_id)}?" + urllib.parse.urlencode(params)
                req = urllib.request.Request(url, headers=self._api_headers())
                with urllib.request.urlopen(req, timeout=180) as resp, tmp.open("wb") as out_f:
                    shutil.copyfileobj(resp, out_f)
            tmp.replace(dest)
        except Exception:
            if tmp.exists():
                tmp.unlink()
            raise


def is_valid_glb(path: pathlib.Path) -> bool:
    if not path.exists() or path.stat().st_size < 20:
        return False
    with path.open("rb") as f:
        head = f.read(12)
    magic, version, length = struct.unpack("<4sII", head)
    return magic == b"glTF" and version == 2 and length <= path.stat().st_size + 4


def is_valid_terrain_glb(path: pathlib.Path) -> bool:
    if not is_valid_glb(path):
        return False
    try:
        raw = path.read_bytes()
        jlen = struct.unpack_from("<I", raw, 12)[0]
        g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
        gen = str(g.get("asset", {}).get("generator", ""))
        if "SLOT20_T20_P2_FIX_W" in gen and ("_14795M_" in gen or "RING1_RING2_RING3" in gen):
            return False
        accs = g.get("accessors", [])
        verts = 0
        ymin, ymax = 1e18, -1e18
        for m in g.get("meshes", []):
            for pr in m.get("primitives", []):
                pi = pr.get("attributes", {}).get("POSITION")
                if pi is None:
                    continue
                pa = accs[pi]
                verts += int(pa.get("count", 0))
                if "min" in pa and "max" in pa:
                    ymin = min(ymin, float(pa["min"][1]))
                    ymax = max(ymax, float(pa["max"][1]))
        if verts < 1000:
            return False
        if "backdrop" not in path.name.lower() and (ymin < -550.0 or ymax > 850.0):
            return False
        imgs = g.get("images", [])
        if imgs and "backdrop" not in path.name.lower():
            import io
            import numpy as np
            from PIL import Image
            bo = 28 + jlen
            bv = g["bufferViews"][imgs[0]["bufferView"]]
            ib = raw[bo + bv.get("byteOffset", 0) : bo + bv.get("byteOffset", 0) + bv["byteLength"]]
            arr = np.asarray(Image.open(io.BytesIO(ib)).convert("RGB").resize((128, 128)), dtype=np.float32)
            dx = float(np.abs(arr[:, 1:] - arr[:, :-1]).mean())
            sat = float((arr.max(axis=2) - arr.min(axis=2)).mean())
            if dx > 22.0 and sat < 18.0:
                return False
        return True
    except Exception:
        return False


def is_valid_pbr_building_glb(path: pathlib.Path) -> bool:
    if not is_valid_glb(path):
        return False
    try:
        raw = path.read_bytes()
        jlen = struct.unpack_from("<I", raw, 12)[0]
        g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
        gen = str(g.get("asset", {}).get("generator", "")).lower()
        # Reject legacy broken N09_W* stretched-wall generators if a quad/building file comes from them
        if "n09_w" in gen and ("pipeline" in gen or "taluy" in gen or "zero-float" in gen):
            return False
        accs = g.get("accessors", [])
        for m in g.get("meshes", []):
            mn = str(m.get("name", "")).lower()
            for pr in m.get("primitives", []):
                pi = pr.get("attributes", {}).get("POSITION")
                if pi is None:
                    continue
                pa = accs[pi]
                if "min" in pa and "max" in pa:
                    ymin, ymax = float(pa["min"][1]), float(pa["max"][1])
                    if ymin < -550.0 or ymax > 850.0:
                        return False
                    if ("wall" in mn or "greenhouse" in mn) and (ymax - ymin) > 650.0:
                        return False
        return True
    except Exception:
        return False


def scan_dir(subdir, exts, name_filter=None):
    d = ASSETS / subdir
    items = []
    if not d.exists():
        return items
    for f in sorted(d.iterdir(), key=lambda p: p.name):
        if not f.is_file() or f.name.startswith("_"):
            continue
        if f.suffix.lower() not in exts:
            continue
        if name_filter and not name_filter(f.name):
            continue
        m = TILE_ID_REGEX.search(f.name)
        items.append({
            "id": f.stem,
            "filename": f.name,
            "ext": f.suffix.lower(),
            "tile_id": m.group(1) if m else None,
            "url": f"./assets/{subdir}/{urllib.parse.quote(f.name)}",
            "size_bytes": f.stat().st_size,
        })
    return items


def _resolve_pbr_building_tids(scope: str) -> set[str] | None:
    if scope == "ring0":
        return set(RING0_TIDS)
    if scope == "core25":
        return set(CORE25_TIDS) | set(OUTER_UPGRADED_QUAD_TIDS)
    if scope == "ring1":
        return set(RING1_TIDS) | set(OUTER_UPGRADED_QUAD_TIDS)
    if scope == "all":
        return None  # None means allow all tiles that have _Q1.._Q4
    return set()


def dedupe_by_tile(items, allow_quadrants: bool = False):
    quad_tids = set()
    if allow_quadrants:
        for it in items:
            tid = it.get("tile_id")
            if tid and QUARTER_SUFFIX_RE.search(it.get("filename", "")):
                quad_tids.add(tid)

    seen = set()
    out = []
    for it in items:
        tid = it.get("tile_id")
        if tid:
            if allow_quadrants and tid in quad_tids:
                qm = QUARTER_SUFFIX_RE.search(it.get("filename", ""))
                if not qm:
                    continue
                key = (tid, qm.group(1).upper())
            else:
                key = (tid, "")
            if key in seen:
                continue
            seen.add(key)
        out.append(it)
    return out


def tile_dist_key(it):
    tid = it.get("tile_id")
    if not tid:
        return (0, 0)
    m = re.match(r"T_([EW])(\d{2})_([NS])(\d{2})", tid)
    if not m:
        return (1, 999)
    ix = int(m.group(2)) * (1 if m.group(1) == "E" else -1)
    iy = int(m.group(4)) * (1 if m.group(3) == "N" else -1)
    return (0, ix * ix + iy * iy)


def compute_shadowed_paths(folder_cache: dict, pbr_buildings_scope: str = "core25") -> set[str]:
    """Xác định các file bị phủ bởi tầng ưu tiên cao hơn hoặc heightmap không dùng trên web."""
    fid_by_sub = dict(ASSET_FOLDERS)
    shadowed = set()
    allowed_pbr_tids = _resolve_pbr_building_tids(pbr_buildings_scope)

    # Xác định trước các tile có bộ PBR _Q1.._Q4 được phép kích hoạt trong osm_true_buildings
    pbr_quad_tids = set()
    osm_fid = fid_by_sub.get("osm_true_buildings")
    if osm_fid and osm_fid in folder_cache and allowed_pbr_tids != set():
        for fn in folder_cache[osm_fid].keys():
            if not fn.lower().endswith((".glb", ".gltf")):
                continue
            m = TILE_ID_REGEX.search(fn)
            if m and QUARTER_SUFFIX_RE.search(fn):
                tid = m.group(1)
                if allowed_pbr_tids is None or tid in allowed_pbr_tids:
                    pbr_quad_tids.add(tid)

    for subdirs, exts, pred in DEDUPE_PRIORITY_GROUPS:
        is_bldg_group = subdirs[0] == "osm_true_buildings"
        is_ter_group = subdirs[0] == "satellite_dem_tiles"
        seen_tids = set()
        for sub in subdirs:
            fid = fid_by_sub.get(sub)
            if not fid or fid not in folder_cache:
                continue
            keys_sorted = (
                sorted(
                    folder_cache[fid].keys(),
                    key=lambda n: (0 if "backdrop" in n.lower() else (1 if n.startswith("terrain_real_") else (2 if n.startswith("terrain_") else 3)), n),
                )
                if is_ter_group
                else sorted(folder_cache[fid].keys())
            )
            for fn in keys_sorted:
                if not fn.lower().endswith(exts):
                    continue
                if pred and not pred(fn):
                    continue
                m = TILE_ID_REGEX.search(fn)
                if not m:
                    continue
                tid = m.group(1)
                if is_bldg_group:
                    qm = QUARTER_SUFFIX_RE.search(fn)
                    if sub == "osm_true_buildings":
                        if tid in pbr_quad_tids:
                            if qm:
                                continue  # Giữ nguyên bộ 4 mảnh _Q1.._Q4 PBR
                            shadowed.add(f"assets/{sub}/{fn}")
                            continue
                        elif qm:
                            # Chặn _Q1.._Q4 ở các ô ngoài vùng scope để giữ gọn GitHub Pages
                            shadowed.add(f"assets/{sub}/{fn}")
                            continue
                    if tid in pbr_quad_tids or tid in seen_tids:
                        shadowed.add(f"assets/{sub}/{fn}")
                    else:
                        seen_tids.add(tid)
                else:
                    if tid in seen_tids:
                        shadowed.add(f"assets/{sub}/{fn}")
                    else:
                        seen_tids.add(tid)

    # heightmap_*.json chỉ dùng trong pipeline Python offline, trình xem WebGL không tải
    for sub in ("satellite_dem_tiles", "terrain_tiles", "terrain_tiles_ring1_ext", "terrain_tiles_ring2"):
        fid = fid_by_sub.get(sub)
        if fid and fid in folder_cache:
            for fn in folder_cache[fid].keys():
                if fn.startswith("heightmap_") and fn.endswith(".json"):
                    shadowed.add(f"assets/{sub}/{fn}")

    # Khóa chống tải ngược các GLB superseded / quarantine đã thay thế trong gói v2.0
    _water_ring0_legacy = {
        "water_ho_chien_thang.glb",
        "water_ho_da_thien.glb",
        "water_ho_van_kiep.glb",
        "water_ho_me_linh.glb",
        "water_ho_hoang_van_thu.glb",
        "water_ho_dai_hoc.glb",
        "water_ho_nha_may_nuoc.glb",
    }
    try:
        _, _replaced_slot4_ids = load_all_placement_manifests()
    except Exception:
        _replaced_slot4_ids = set()
    for sub, fid in fid_by_sub.items():
        if not fid or fid not in folder_cache:
            continue
        sub_norm = sub.replace("\\", "/").strip("/")
        for fn in folder_cache[fid].keys():
            fn_norm = fn.replace("\\", "/").lstrip("/")
            rel_sub = f"{sub_norm}/{fn_norm}"
            if not fn_norm.lower().endswith(".glb"):
                continue
            base = fn_norm.rsplit("/", 1)[-1]
            stem = pathlib.Path(base).stem
            base_lm_id = re.sub(r"_GEOM_FIXED$", "", stem)
            is_shadowed_lm = False
            if sub_norm == "landmarks" and base.startswith("lm_"):
                if not stem.endswith("_GEOM_FIXED"):
                    is_shadowed_lm = True
                elif stem in _replaced_slot4_ids or base_lm_id in _replaced_slot4_ids:
                    is_shadowed_lm = True
            if (
                sub_norm == "transport_infra"
                or sub_norm == "infrastructure_buildings"
                or sub_norm == "sourced_library/landmarks"
                or rel_sub.startswith("sourced_library/landmarks/")
                or is_shadowed_lm
                or (sub_norm == "french_villas" and base == "fv_ch_01_crazy_house_banyan_giraffe_organic_lod0.glb")
                or (sub_norm == "osm_true_roads_hydro" and not base.startswith("osm_real_roads_"))
                or (sub_norm == "tourism_complexes" and not base.startswith("tc_02"))
                or (sub_norm == "water_bodies" and base in _water_ring0_legacy)
                or sub_norm in ("vegetation", "vegetation_expanded")
            ):
                shadowed.add(f"assets/{rel_sub}")

    return shadowed


def prune_shadowed_local_files(shadowed_paths: set[str]) -> int:
    removed = 0
    for rel in sorted(shadowed_paths):
        p = ROOT / rel
        if rel.startswith(("assets/building_tiles/buildings_", "assets/urban_wards_tiles/urban_wards_")):
            m_b = TILE_ID_REGEX.search(p.name)
            if m_b:
                osm_dir_chk = ASSETS / "osm_true_buildings"
                has_local_pbr = bool(osm_dir_chk.exists() and list(osm_dir_chk.glob(f"*{m_b.group(1)}*.glb")))
                if not has_local_pbr:
                    continue
        if p.exists() and p.is_file():
            p.unlink()
            removed += 1

    # Dọn các tệp nhà cũ không chia mảnh trên ổ đĩa nếu ô đó đã có đủ bộ _Q1.._Q4 PBR
    osm_dir = ASSETS / "osm_true_buildings"
    if osm_dir.exists():
        local_quad_tids = set()
        for p in osm_dir.glob("*_Q[1-4].glb"):
            m = TILE_ID_REGEX.search(p.name)
            if m:
                local_quad_tids.add(m.group(1))
        for tid in local_quad_tids:
            for old_p in [
                osm_dir / f"osm_buildings_{tid}.glb",
                ASSETS / "building_tiles" / f"buildings_{tid}.glb",
                ASSETS / "urban_wards_tiles" / f"urban_wards_{tid}.glb",
            ]:
                if old_p.exists() and old_p.is_file():
                    old_p.unlink()
                    removed += 1

    # Dọn thêm heightmap_*.json cũ tồn dư trên ổ đĩa nếu có
    for sub in ("satellite_dem_tiles", "terrain_tiles", "terrain_tiles_ring1_ext", "terrain_tiles_ring2"):
        d = ASSETS / sub
        if d.exists():
            for p in d.glob("heightmap_*.json"):
                p.unlink()
                removed += 1
    return removed


def _pad4_bytes(data: bytes, pad_char: bytes = b" ") -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + pad_char * (4 - rem)


def _find_terrain_glb_for_tile(tid: str) -> pathlib.Path | None:
    for sub in ("satellite_dem_tiles", "terrain_tiles"):
        d = ASSETS / sub
        if not d.exists():
            continue
        for pat in (f"terrain_real_{tid}.glb", f"terrain_*{tid}.glb"):
            matches = sorted(d.glob(pat))
            if matches:
                return matches[0]
    return None


def _build_terrain_sampler(terrain_glb: pathlib.Path):
    import numpy as np

    raw = terrain_glb.read_bytes()
    if len(raw) < 28 or raw[:4] != b"glTF":
        return None
    jlen = struct.unpack_from("<I", raw, 12)[0]
    g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    bo = 28 + jlen
    samplers = []
    fallback_pts = []
    for m in g.get("meshes", []):
        for pr in m.get("primitives", []):
            pi = pr.get("attributes", {}).get("POSITION")
            if pi is None:
                continue
            pa = g["accessors"][pi]
            pbv = g["bufferViews"][pa["bufferView"]]
            poff = bo + pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            arr = np.frombuffer(raw, dtype="<f4", count=pa["count"] * 3, offset=poff).reshape(-1, 3)
            xu = np.unique(np.round(arr[:, 0], 3))
            zu = np.unique(np.round(arr[:, 2], 3))
            if len(xu) >= 2 and len(zu) >= 2 and len(xu) * len(zu) == len(arr):
                grid = np.zeros((len(zu), len(xu)), dtype=np.float64)
                grid[np.searchsorted(zu, np.round(arr[:, 2], 3)), np.searchsorted(xu, np.round(arr[:, 0], 3))] = arr[:, 1]
                samplers.append((float(xu[0]), float(xu[-1]), float(zu[0]), float(zu[-1]), xu, zu, grid))
            else:
                fallback_pts.append(arr)

    if not samplers and not fallback_pts:
        return None

    fb_all = np.vstack(fallback_pts) if fallback_pts else None

    def sample(xq, zq):
        xq = np.asarray(xq, dtype=np.float64)
        zq = np.asarray(zq, dtype=np.float64)
        out = np.zeros(len(xq), dtype=np.float64)
        covered = np.zeros(len(xq), dtype=bool)
        for x0, x1, z0, z1, xu, zu, grid in samplers:
            mask = (xq >= x0 - 1.5) & (xq <= x1 + 1.5) & (zq >= z0 - 1.5) & (zq <= z1 + 1.5)
            if not np.any(mask):
                continue
            fx = np.clip((xq[mask] - x0) / max(x1 - x0, 1e-6) * (len(xu) - 1), 0.0, len(xu) - 1.0001)
            fz = np.clip((zq[mask] - z0) / max(z1 - z0, 1e-6) * (len(zu) - 1), 0.0, len(zu) - 1.0001)
            ix0 = np.floor(fx).astype(int)
            iz0 = np.floor(fz).astype(int)
            tx = fx - ix0
            tz = fz - iz0
            out[mask] = (1 - tz) * ((1 - tx) * grid[iz0, ix0] + tx * grid[iz0, ix0 + 1]) + tz * (
                (1 - tx) * grid[iz0 + 1, ix0] + tx * grid[iz0 + 1, ix0 + 1]
            )
            covered[mask] = True
        if fb_all is not None and not np.all(covered):
            rem = ~covered
            for idx_r in np.where(rem)[0]:
                d2 = (fb_all[:, 0] - xq[idx_r]) ** 2 + (fb_all[:, 2] - zq[idx_r]) ** 2
                out[idx_r] = float(fb_all[int(np.argmin(d2)), 1])
        return out

    return sample


def _load_lake_tris_xz():
    """Extract 2D XZ lake-surface triangles from Ho Xuan Huong & RING_0 OSM lakes GLBs."""
    try:
        import numpy as np
    except ImportError:
        return None

    all_tris = []
    for name in ("water_ho_xuan_huong.glb", "water_ring0_osm_lakes.glb"):
        wp = ASSETS / "water_bodies" / name
        if not wp.exists():
            continue
        try:
            raw = wp.read_bytes()
            jlen = struct.unpack_from("<I", raw, 12)[0]
            g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
            bo = 28 + jlen
            for m in g.get("meshes", []):
                mn = m.get("name", "").lower()
                if "surface" not in mn and "ho_xuan_huong" not in mn:
                    continue
                if "embankment" in mn or "promenade" in mn or "bank" in mn:
                    continue
                for pr in m.get("primitives", []):
                    pi = pr.get("attributes", {}).get("POSITION")
                    ii = pr.get("indices")
                    if pi is None or ii is None:
                        continue
                    pa = g["accessors"][pi]
                    pbv = g["bufferViews"][pa["bufferView"]]
                    pos = np.frombuffer(
                        raw, dtype="<f4", count=pa["count"] * 3, offset=bo + pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
                    ).reshape(-1, 3)
                    ia = g["accessors"][ii]
                    ibv = g["bufferViews"][ia["bufferView"]]
                    dt = "<u4" if ia["componentType"] == 5125 else "<u2"
                    tris = np.frombuffer(
                        raw, dtype=dt, count=ia["count"], offset=bo + ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
                    ).reshape(-1, 3)
                    tri_xz = pos[tris][:, :, [0, 2]].astype(np.float64)
                    all_tris.append(tri_xz)
        except Exception:
            continue
    if not all_tris:
        return None
    tris_arr = np.vstack(all_tris)
    bboxes = np.column_stack([tris_arr.min(axis=1), tris_arr.max(axis=1)])  # minx, minz, maxx, maxz
    return (tris_arr, bboxes)


def _point_in_lake_tris(x: float, z: float, lake_data) -> bool:
    if lake_data is None:
        return False
    import numpy as np

    tris_arr, bboxes = lake_data
    cand = np.where((x >= bboxes[:, 0]) & (x <= bboxes[:, 2]) & (z >= bboxes[:, 1]) & (z <= bboxes[:, 3]))[0]
    if len(cand) == 0:
        return False
    t = tris_arr[cand]
    ax, az = t[:, 0, 0], t[:, 0, 1]
    bx, bz = t[:, 1, 0], t[:, 1, 1]
    cx, cz = t[:, 2, 0], t[:, 2, 1]
    d1 = (x - bx) * (az - bz) - (ax - bx) * (z - bz)
    d2 = (x - cx) * (bz - cz) - (bx - cx) * (z - cz)
    d3 = (x - ax) * (cz - az) - (cx - ax) * (z - az)
    has_neg = (d1 < 0) | (d2 < 0) | (d3 < 0)
    has_pos = (d1 > 0) | (d2 > 0) | (d3 > 0)
    return bool(np.any(~(has_neg & has_pos)))


def reclamp_pbr_building_glb_to_terrain(bldg_path: pathlib.Path, terrain_glb: pathlib.Path, lake_data=None) -> tuple[int, int]:
    """
    Tự động đưa toàn bộ cụm công trình trong _Q1.._Q4.glb bám chuẩn cao độ DEM Copernicus GLO-30
    (0 nhà lơ lửng, 0 nhà chìm đất, kéo dài chân móng taluy trên dốc gắt & loại trừ nhà rơi xuống lòng hồ).
    """
    try:
        import numpy as np
    except ImportError:
        return (0, 0)

    sampler = _build_terrain_sampler(terrain_glb)
    if sampler is None:
        return (0, 0)

    from collections import defaultdict

    raw = bytearray(bldg_path.read_bytes())
    if len(raw) < 28 or raw[:4] != b"glTF":
        return (0, 0)
    jlen = struct.unpack_from("<I", raw, 12)[0]
    g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    bo = 28 + jlen

    mesh_records = []
    offsets = []
    tot_v = 0
    for mi, m in enumerate(g.get("meshes", [])):
        mn = m.get("name", "")
        for pi_idx, pr in enumerate(m.get("primitives", [])):
            pi = pr.get("attributes", {}).get("POSITION")
            if pi is None:
                continue
            pa = g["accessors"][pi]
            pbv = g["bufferViews"][pa["bufferView"]]
            poff = bo + pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
            pos = np.frombuffer(raw, dtype="<f4", count=pa["count"] * 3, offset=poff).reshape(-1, 3).copy()

            tris = None
            ioff = 0
            dt = "<u4"
            if "indices" in pr:
                ia = g["accessors"][pr["indices"]]
                ibv = g["bufferViews"][ia["bufferView"]]
                ioff = bo + ibv.get("byteOffset", 0) + ia.get("byteOffset", 0)
                dt = "<u4" if ia["componentType"] == 5125 else "<u2"
                tris = np.frombuffer(raw, dtype=dt, count=ia["count"], offset=ioff).reshape(-1, 3).copy()

            offsets.append(tot_v)
            tot_v += len(pos)
            mesh_records.append((len(mesh_records), mn, pa, poff, pos, ioff, dt, tris))

    if not mesh_records or tot_v == 0:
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
    for idx_r, mn, pa, poff, pos, ioff, dt, tris in mesh_records:
        off = offsets[idx_r]
        if tris is not None:
            for a, b, c in tris:
                if a == b or b == c:
                    continue
                union(off + int(a), off + int(b))
                union(off + int(b), off + int(c))
        qxyz = np.round(pos * 20.0).astype(np.int64)
        for i in range(len(pos)):
            k = (int(qxyz[i, 0]), int(qxyz[i, 1]), int(qxyz[i, 2]))
            gi = off + i
            if k in xyz_buckets:
                union(gi, xyz_buckets[k])
            else:
                xyz_buckets[k] = gi

    comps = defaultdict(list)
    for idx_r, mn, pa, poff, pos, ioff, dt, tris in mesh_records:
        off = offsets[idx_r]
        mn_l = mn.lower()
        is_wall = ("wall_" in mn_l) or ("greenhouse" in mn_l)
        is_found = "foundation" in mn_l
        for i in range(len(pos)):
            comps[find(off + i)].append((idx_r, i, is_wall, is_found))

    wall_boxes = []
    comp_dy = {}
    comp_wall_bot = {}
    lake_roots = set()

    for root, items in comps.items():
        pts = np.array([mesh_records[ir][4][vi] for ir, vi, _, _ in items])
        wall_pts = np.array([mesh_records[ir][4][vi] for ir, vi, w, _ in items if w])
        if lake_data is not None:
            cx_m, cz_m = float(pts[:, 0].mean()), float(pts[:, 2].mean())
            if _point_in_lake_tris(cx_m, cz_m, lake_data):
                lake_roots.add(root)
        if len(wall_pts) > 0:
            cur_wall_bot = float(wall_pts[:, 1].min())
            gy = sampler(wall_pts[:, 0], wall_pts[:, 2])
            new_wall_bot = float(np.max(gy) + 0.18)
            dy = new_wall_bot - cur_wall_bot
            # Guard: if a wide merged block spans a steep cliff (>20m shift) and base already sits near DEM, do not launch uphill roof into the sky
            if abs(dy) > 20.0:
                gy_bot = sampler(wall_pts[:, 0], wall_pts[:, 2])
                med_dy = float(np.median(gy_bot) + 0.18 - np.median(wall_pts[:, 1]))
                if abs(med_dy) < abs(dy) * 0.5:
                    dy = med_dy
                    new_wall_bot = cur_wall_bot + dy
            comp_dy[root] = dy
            comp_wall_bot[root] = new_wall_bot
            x0, x1 = float(pts[:, 0].min()) - 1.5, float(pts[:, 0].max()) + 1.5
            z0, z1 = float(pts[:, 2].min()) - 1.5, float(pts[:, 2].max()) + 1.5
            y0, y1 = float(pts[:, 1].min()) - 4.0, float(pts[:, 1].max()) + 6.0
            wall_boxes.append((x0, x1, z0, z1, y0, y1, 0.5 * (x0 + x1), 0.5 * (z0 + z1), dy, root))

    for root, items in comps.items():
        if root in comp_dy:
            continue
        pts = np.array([mesh_records[ir][4][vi] for ir, vi, _, _ in items])
        has_found_only = any(f for _, _, _, f in items)
        if not has_found_only:
            cx, cy_m, cz = float(pts[:, 0].mean()), float(pts[:, 1].mean()), float(pts[:, 2].mean())
            best = None
            best_root = None
            best_d = 1e18
            for x0, x1, z0, z1, y0, y1, bx, bz, dy, wroot in wall_boxes:
                if x0 <= cx <= x1 and z0 <= cz <= z1 and y0 <= cy_m <= y1:
                    d = (cx - bx) ** 2 + (cz - bz) ** 2
                    if d < best_d:
                        best_d = d
                        best = dy
                        best_root = wroot
            if best is not None:
                comp_dy[root] = best
                if best_root in lake_roots:
                    lake_roots.add(root)
                continue
        gy = sampler(pts[:, 0], pts[:, 2])
        h_span = float(pts[:, 1].max() - pts[:, 1].min())
        if h_span > 2.0:
            comp_dy[root] = float(np.max(gy) + 0.35 - float(pts[:, 1].max()))
        else:
            comp_dy[root] = float(np.max(gy) - 0.1 - float(pts[:, 1].min()))

    culled_tris = 0
    shifted_verts = 0
    kill_vert = set()
    for root, items in comps.items():
        if root in lake_roots:
            for ir, vi, _, _ in items:
                kill_vert.add((ir, vi))
            continue
        dy = comp_dy[root]
        for ir, vi, _, _ in items:
            mesh_records[ir][4][vi, 1] += dy
            shifted_verts += 1
        found_items = [(ir, vi) for ir, vi, _, f in items if f]
        if found_items:
            wb = comp_wall_bot.get(root)
            fpts = np.array([mesh_records[ir][4][vi] for ir, vi in found_items])
            gy_v = sampler(fpts[:, 0], fpts[:, 2])
            ys_v = fpts[:, 1]
            y_mid = wb - 0.05 if wb is not None else float(ys_v.min() + 0.5 * (ys_v.max() - ys_v.min()))
            for idx_k, (ir, vi) in enumerate(found_items):
                if ys_v[idx_k] < y_mid:
                    mesh_records[ir][4][vi, 1] = float(min(ys_v[idx_k], gy_v[idx_k] - 2.5))

    for idx_r, mn, pa, poff, pos, ioff, dt, tris in mesh_records:
        if lake_roots and tris is not None:
            kill_arr = np.zeros(len(pos), dtype=bool)
            for ir_k, vi_k in kill_vert:
                if ir_k == idx_r:
                    kill_arr[vi_k] = True
            bad_t = kill_arr[tris[:, 0]] | kill_arr[tris[:, 1]] | kill_arr[tris[:, 2]]
            if np.any(bad_t):
                tris[bad_t, 1] = tris[bad_t, 0]
                tris[bad_t, 2] = tris[bad_t, 0]
                culled_tris += int(np.sum(bad_t))
                raw[ioff : ioff + tris.size * (4 if dt == "<u4" else 2)] = tris.tobytes()

        pa["min"] = [float(v) for v in pos.min(axis=0)]
        pa["max"] = [float(v) for v in pos.max(axis=0)]
        raw[poff : poff + pos.size * 4] = pos.tobytes()

    bin_part = bytes(raw[bo:])
    new_j = _pad4_bytes(json.dumps(g, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(new_j) + 8 + len(bin_part)
    out = (
        struct.pack("<4sII", b"glTF", 2, total_len)
        + struct.pack("<II", len(new_j), 0x4E4F534A)
        + new_j
        + struct.pack("<II", len(bin_part), 0x004E4942)
        + bin_part
    )
    bldg_path.write_bytes(out)
    return (shifted_verts, culled_tris)


def read_glb_bbox_center(path: pathlib.Path):
    """Fast glTF 2.0 JSON-chunk bounding-box center reader (world X, Y, Z)."""
    try:
        with path.open("rb") as f:
            hdr = f.read(12)
            if len(hdr) < 12 or hdr[:4] != b"glTF":
                return None
            jlen, _ = struct.unpack("<II", f.read(8))
            j = json.loads(f.read(jlen).decode("utf-8"))
        accs = j.get("accessors", [])
        meshes = j.get("meshes", [])
        nodes = j.get("nodes", [])
        scenes = j.get("scenes", [])
        roots = scenes[j.get("scene", 0)].get("nodes", []) if scenes else list(range(len(nodes)))
        mins = [1e18, 1e18, 1e18]
        maxs = [-1e18, -1e18, -1e18]

        def visit(ni, ox, oy, oz):
            n = nodes[ni]
            if "matrix" in n:
                m = n["matrix"]
                nx, ny, nz = ox + m[12], oy + m[13], oz + m[14]
            else:
                t = n.get("translation", [0.0, 0.0, 0.0])
                nx, ny, nz = ox + t[0], oy + t[1], oz + t[2]
            if "mesh" in n:
                for prim in meshes[n["mesh"]].get("primitives", []):
                    pi = prim.get("attributes", {}).get("POSITION")
                    if pi is not None and "min" in accs[pi] and "max" in accs[pi]:
                        a = accs[pi]
                        for i, o in enumerate((nx, ny, nz)):
                            mins[i] = min(mins[i], o + a["min"][i])
                            maxs[i] = max(maxs[i], o + a["max"][i])
            for c in n.get("children", []):
                visit(c, nx, ny, nz)

        for r in roots:
            visit(r, 0.0, 0.0, 0.0)
        if mins[0] > 1e17:
            return None
        return (
            0.5 * (mins[0] + maxs[0]),
            0.5 * (mins[1] + maxs[1]),
            0.5 * (mins[2] + maxs[2]),
            maxs[0] - mins[0],
            maxs[2] - mins[2],
        )
    except Exception:
        return None


def xy_to_tile_id(x_m: float, y_north_m: float) -> str:
    ix = int(math.floor((x_m + 1000.0) / 2000.0))
    iy = int(math.floor((y_north_m + 1000.0) / 2000.0))
    ew = "W" if ix < 0 else "E"
    ns = "S" if iy < 0 else "N"
    return f"T_{ew}{abs(ix):02d}_{ns}{abs(iy):02d}"


def load_all_placement_manifests():
    """Load placement coordinates & metadata from ALL 4 landmark/villa/complex manifests."""
    catalog = {}
    replaced_slot4_ids = set()
    specs = [
        (ASSETS / "landmarks/landmarks_manifest.json", "landmarks"),
        (ASSETS / "hero_landmarks_ultra/hero_landmarks_manifest.json", "landmarks_ultra"),
        (ASSETS / "french_villas/french_villas_manifest.json", "villas"),
        (ASSETS / "tourism_complexes/tourism_complexes_manifest.json", "complexes"),
    ]
    for fp, list_key in specs:
        if not fp.exists():
            continue
        try:
            doc = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        for entry in doc.get(list_key, []):
            eid = entry.get("id")
            if not eid:
                continue
            gpos = entry.get("gltf_position")
            if not (isinstance(gpos, list) and len(gpos) == 3):
                if entry.get("x_m") is not None and entry.get("y_m") is not None:
                    gpos = [float(entry["x_m"]), float(entry.get("z_local_m", 0.0)), -float(entry["y_m"])]
                elif entry.get("lat") is not None and entry.get("lon") is not None:
                    xm = (float(entry["lon"]) - 108.445259) * 108911.0
                    ym = (float(entry["lat"]) - 11.940419) * 111319.49
                    zl = float(entry.get("elev_msl_m", 1478.0)) - 1478.0
                    gpos = [round(xm, 3), round(zl, 3), round(-ym, 3)]
            tid = entry.get("tile_id")
            if not tid and isinstance(gpos, list) and len(gpos) == 3:
                tid = xy_to_tile_id(float(gpos[0]), -float(gpos[2]))
            catalog[eid] = {
                "id": eid,
                "name_vi": entry.get("name_vi") or eid,
                "name_en": entry.get("name_en") or "",
                "tile_id": tid,
                "gltf_position": gpos,
                "rotation_y_rad": float(entry.get("rotation_y_rad", 0.0) or 0.0),
                "architectural_style": entry.get("architectural_style") or "",
                "year_completed": str(entry.get("year_completed") or ""),
                "description_vi": entry.get("description_vi") or "",
                "replaces_slot4_id": entry.get("replaces_slot4_id"),
                "is_french_villa": list_key == "villas",
            }
            rep = entry.get("replaces_slot4_id")
            if rep:
                replaced_slot4_ids.add(rep)
    return catalog, replaced_slot4_ids


def rebuild_world_index():
    import math as _math
    globals()["math"] = _math

    # 1. Terrain tiles (+ seamless 60km Copernicus GLO-30 horizon backdrop first!)
    sat_scanned = sorted(
        scan_dir("satellite_dem_tiles", {".glb", ".gltf"}),
        key=lambda it: (0 if "backdrop" in it["filename"].lower() else (1 if it["filename"].startswith("terrain_real_") else 2), it["filename"]),
    )
    raw_terrain = dedupe_by_tile(
        sat_scanned
        + scan_dir("terrain_tiles", {".glb", ".gltf"})
        + scan_dir("terrain_tiles_ring1_ext", {".glb", ".gltf"})
        + scan_dir("terrain_tiles_ring2", {".glb", ".gltf"})
    )
    backdrop_items = []
    tiled_terrain = []
    for it in raw_terrain:
        if "backdrop" in it["filename"].lower():
            it["is_backdrop"] = True
            it["tile_id"] = "T_E00_N00"
            backdrop_items.append(it)
        else:
            tiled_terrain.append(it)
    terrain_glb = backdrop_items + sorted(tiled_terrain, key=tile_dist_key)

    terrain_hm = sorted(dedupe_by_tile(
        scan_dir("satellite_dem_tiles", {".json"}, lambda n: n.startswith("heightmap_"))
        + scan_dir("terrain_tiles", {".json"}, lambda n: n.startswith("heightmap_"))
        + scan_dir("terrain_tiles_ring1_ext", {".json"}, lambda n: n.startswith("heightmap_"))
        + scan_dir("terrain_tiles_ring2", {".json"}, lambda n: n.startswith("heightmap_"))
    ), key=tile_dist_key)

    # 2. Water bodies (with exact tile_id from GLB bbox center; drop superseded RING_0 old lake GLBs)
    superseded_ring0_water = {
        "water_ho_chien_thang.glb",
        "water_ho_da_thien.glb",
        "water_ho_van_kiep.glb",
        "water_ho_me_linh.glb",
        "water_ho_hoang_van_thu.glb",
        "water_ho_dai_hoc.glb",
        "water_ho_nha_may_nuoc.glb",
    }
    raw_water = scan_dir("water_bodies", {".glb", ".gltf"}) + scan_dir("natural_wonders_pbr", {".glb", ".gltf"})
    water_glb = []
    for it in raw_water:
        fn = it["filename"]
        if fn in superseded_ring0_water and (ASSETS / "water_bodies" / "water_ring0_osm_lakes.glb").exists():
            continue
        p = ROOT / urllib.parse.unquote(it["url"].lstrip("./"))
        bb = read_glb_bbox_center(p)
        if fn == "water_ho_xuan_huong.glb" or fn == "water_ring0_osm_lakes.glb":
            it["tile_id"] = "T_E00_N00"
        elif bb:
            it["tile_id"] = xy_to_tile_id(bb[0], -bb[2])
        water_glb.append(it)

    raw_veg_models = (
        scan_dir("foliage_pbr_ultra", {".glb", ".gltf"})
        + scan_dir("vegetation", {".glb", ".gltf"})
        + scan_dir("vegetation_expanded", {".glb", ".gltf"})
    )
    veg_models = []
    seen_veg_ids = set()
    for it in raw_veg_models:
        if it["id"] in seen_veg_ids:
            continue
        seen_veg_ids.add(it["id"])
        veg_models.append(it)
    veg_instances = sorted(dedupe_by_tile(
        scan_dir("vegetation", {".json"}, lambda n: n.startswith("instances_"))
        + scan_dir("vegetation_expanded", {".json"}, lambda n: n.startswith("instances_"))
    ), key=tile_dist_key)

    # 3. Landmarks + Hero Ultra + French Villas + Tourism Complexes (ALL 4 manifests merged, deduped, ZERO origin pile-ups!)
    manifest_catalog, replaced_slot4_ids = load_all_placement_manifests()
    raw_landmarks = (
        scan_dir("hero_landmarks_ultra", {".glb", ".gltf"})
        + scan_dir("landmarks", {".glb", ".gltf"})
        + scan_dir("french_villas", {".glb", ".gltf"})
        + scan_dir("tourism_complexes", {".glb", ".gltf"})
        + scan_dir("agri_landscapes", {".glb", ".gltf"})
        + scan_dir("ring3_districts_ultra", {".glb", ".gltf"})
    )
    # Include sourced_library landmarks only if not already replaced by hero_landmarks_ultra
    raw_landmarks += scan_dir("sourced_library/landmarks", {".glb", ".gltf"})

    superseded_tourism_ids = {
        "tc_01_thien_vien_truc_lam_complex",       # superseded by ultra_lm_15_thien_vien_truc_lam
        "tc_03_chua_linh_phuoc_ve_chai_complex",       # superseded by ultra_lm_16_chua_linh_phuoc
        "tc_04_domaine_de_marie_and_cam_ly_churches",  # superseded by ultra_lm_10_domaine_de_marie & ultra_lm_26_nha_tho_cam_ly
        "tc_05_vuon_hoa_tp_and_thung_lung_tinh_yeu",   # superseded by ultra_lm_14_vuon_hoa_tp (fixed OSM coords) & ultra_lm_17_thung_lung_tinh_yeu
        "tc_06_chua_linh_son_linh_phong_va_su_nu",     # superseded by ultra_lm_27 & ultra_lm_50
        "tc_07_thac_datanla_and_cam_ly_scenic",        # superseded by ultra_lm_11 & waterfall meshes
        "tc_08_doi_cu_dalat_palace_golf_clubhouse",    # superseded by ultra_lm_51_doi_cu_golf_clubhouse
        "tc_09_dinh_iii_bao_dai_and_dinh_ii_toan_quyen",  # superseded by ultra_lm_07 & ultra_lm_08
        "tc_10_chua_thien_vuong_co_sat_and_van_thanh_flower_village", # superseded by ultra_lm_40 & flower village
    }
    landmarks_glb = []
    seen_lm_ids = set()
    quarantined_origin = 0
    for it in raw_landmarks:
        lm_id = it["id"]
        base_lm_id = re.sub(r"_GEOM_FIXED$", "", lm_id)
        if lm_id in seen_lm_ids or base_lm_id in seen_lm_ids or lm_id in superseded_tourism_ids:
            continue
        # Skip old Slot-4 landmark when replaced by Ultra-LOD0 hero landmark!
        if (lm_id in replaced_slot4_ids or base_lm_id in replaced_slot4_ids) and not it["url"].startswith("./assets/hero_landmarks_ultra/"):
            continue
        meta = manifest_catalog.get(lm_id) or manifest_catalog.get(base_lm_id)
        p = ROOT / urllib.parse.unquote(it["url"].lstrip("./"))
        bb = read_glb_bbox_center(p)
        is_local_pivot = bb is not None and _math.hypot(bb[0], bb[2]) < 160.0 and max(bb[3], bb[4]) < 450.0

        if meta and isinstance(meta.get("gltf_position"), list) and len(meta["gltf_position"]) == 3:
            gp = meta["gltf_position"]
            # Chỉ dùng world-baked nếu mesh không nằm ở local pivot quanh (0,0,0) và manifest để gltf_position=[0,0,0]
            is_world_baked = (not is_local_pivot) and _math.hypot(float(gp[0]), float(gp[2])) < 1.0
            it["gltf_position"] = [0.0, 0.0, 0.0] if is_world_baked else gp
            it["rotation_y_rad"] = 0.0 if is_world_baked else meta.get("rotation_y_rad", 0.0)
            it["name_vi"] = meta.get("name_vi") or lm_id
            it["name_en"] = meta.get("name_en") or ""
            if is_world_baked and bb:
                it["tile_id"] = xy_to_tile_id(bb[0], -bb[2])
            else:
                it["tile_id"] = meta.get("tile_id") or xy_to_tile_id(float(gp[0]), -float(gp[2]))
            it["is_french_villa"] = bool(meta.get("is_french_villa", False))
            if meta.get("architectural_style"):
                it["architectural_style"] = meta["architectural_style"]
            if meta.get("description_vi"):
                it["description_vi"] = meta["description_vi"]
        elif is_local_pivot:
            # HARD GUARD: never allow an unplaced local-pivot building to dump at (0,0,0) in Ho Xuan Huong!
            quarantined_origin += 1
            continue
        elif bb:
            # Already in world coordinates -> compute exact real tile_id from GLB world center!
            it["tile_id"] = it.get("tile_id") or xy_to_tile_id(bb[0], -bb[2])

        seen_lm_ids.add(lm_id)
        seen_lm_ids.add(base_lm_id)
        landmarks_glb.append(it)

    if quarantined_origin:
        print(f"[WORLD-INDEX] Quarantined {quarantined_origin} unplaced local-origin GLBs (protected Ho Xuan Huong).", flush=True)

    props = []
    curated_props_fp = ROOT / "data" / "world_ui_specs" / "curated_lakeside_pass_props.json"
    if curated_props_fp.exists():
        try:
            curated_doc = json.loads(curated_props_fp.read_text(encoding="utf-8"))
            raw_props = curated_doc if isinstance(curated_doc, list) else curated_doc.get("props", [])
            for p_it in raw_props:
                rel_u = urllib.parse.unquote(str(p_it.get("url", "")).lstrip("./"))
                if rel_u and (ROOT / rel_u).exists():
                    props.append(p_it)
        except Exception as exc:
            print(f"[WORLD-INDEX] Cảnh báo không nạp được curated_lakeside_pass_props.json: {exc}", flush=True)
    if not props and (ASSETS / "sourced_library/urban_props/prop_01_hxh_pedal_duck_boat.glb").exists():
        for i, (gx, gy, gz, ry) in enumerate([
            (-520.0, 0.08, -75.0, 0.6), (-485.0, 0.08, -92.0, 1.9), (-445.0, 0.08, -62.0, -0.8),
            (-110.0, 0.08, 15.0, 2.4), (-65.0, 0.08, 35.0, -1.2), (180.0, 0.08, -30.0, 0.9),
        ], 1):
            props.append({"id": f"hxh_duck_boat_{i}", "url": "./assets/sourced_library/urban_props/prop_01_hxh_pedal_duck_boat.glb", "gltf_position": [gx, gy, gz], "rotation_y_rad": ry})

    # 4. Real OpenStreetMap 3D Roads ONLY (purge legacy fake synthetic/spline roads & misplaced lake overlays!)
    roads_glb = sorted(
        scan_dir("osm_true_roads_hydro", {".glb", ".gltf"}, lambda n: n.startswith("osm_real_roads_")),
        key=tile_dist_key,
    )
    # Toàn bộ 25 ô lõi + RING_1 đã có đường nhựa OpenStreetMap 3D thật (osm_real_roads_T_*.glb) bám sát
    # ESA Copernicus GLO-30 DEM -> ngưng nạp các spline đèo giả lơ lửng cũ trong transport_infra.

    # 5. Buildings (deduplicated by (tile, quadrant), osm_true_buildings wins over legacy building_tiles)
    buildings_glb = sorted(dedupe_by_tile(
        scan_dir("osm_true_buildings", {".glb", ".gltf"})
        + scan_dir("building_tiles", {".glb", ".gltf"})
        + scan_dir("urban_wards_tiles", {".glb", ".gltf"}),
        allow_quadrants=True,
    ), key=tile_dist_key)

    # 6. Tiện ích đường phố & giao thông tĩnh đã hiệu chỉnh Copernicus DEM (đèn 5 bóng, xe buýt, chợ Đêm, vòm hoa, thuyền vịt)
    urban_props_glb = []
    for it in scan_dir("urban_life_props", {".glb", ".gltf"}):
        p = ROOT / urllib.parse.unquote(it["url"].lstrip("./"))
        bb = read_glb_bbox_center(p)
        if bb:
            it["tile_id"] = xy_to_tile_id(bb[0], -bb[2])
        else:
            it["tile_id"] = "T_E00_N00"
        fn_l = it["filename"].lower()
        it["layer_target"] = "roads" if any(k in fn_l for k in ("buses_", "horse_carriages", "5globe_lamps", "lighting_arches", "flower_gates")) else "landmarks"
        urban_props_glb.append(it)
    urban_props_glb.sort(key=tile_dist_key)

    total_glb = len(terrain_glb) + len(water_glb) + len(veg_models) + len(landmarks_glb) + len(roads_glb) + len(buildings_glb) + len(urban_props_glb)
    discovered = sorted({it["tile_id"] for lst in [terrain_glb, terrain_hm, veg_instances, buildings_glb, landmarks_glb, roads_glb, urban_props_glb] for it in lst if it.get("tile_id")})
    world_index = {
        "schema_version": "2.0.0",
        "project": "DALAT_3D_SIMULATION",
        "dem_source": "ESA Copernicus GLO-30 DEM + Official OSM API v0.6 + Esri World Imagery",
        "static_build": True,
        "has_real_assets": total_glb > 0 or len(veg_instances) > 0,
        "total_glb_count": total_glb,
        "discovered_tile_ids": discovered,
        "refs": {
            "master_scene_glb_url": None,
            "camera_presets_url": "./data/world_ui_specs/camera_presets_dalat.json",
            "core_seeds_url": "./data/references/dalat_core_seeds.json",
            "tile_grid_spec_url": "./state/TILE_GRID_SPEC.json",
        },
        "counts": {
            "terrain_tiles": len(terrain_glb),
            "heightmaps": len(terrain_hm),
            "water_bodies": len(water_glb),
            "vegetation_models": len(veg_models),
            "vegetation_instances": len(veg_instances),
            "landmarks": len(landmarks_glb),
            "lakeside_props": len(props),
            "urban_props": len(urban_props_glb),
            "roads_infrastructure": len(roads_glb),
            "building_tiles": len(buildings_glb),
        },
        "layers": {
            "terrain": terrain_glb,
            "heightmaps": terrain_hm,
            "water": water_glb,
            "vegetation_models": veg_models,
            "vegetation_instances": veg_instances,
            "landmarks": landmarks_glb,
            "props": props,
            "urban_props": urban_props_glb,
            "roads": roads_glb,
            "buildings": buildings_glb,
        },
    }
    (ROOT / "api").mkdir(exist_ok=True)
    (ROOT / "api/world-index.json").write_text(json.dumps(world_index, ensure_ascii=False, indent=2), encoding="utf-8")
    return world_index


def append_step_summary(lines: list[str]) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--init-baseline", action="store_true")
    parser.add_argument("--push", action="store_true")
    parser.add_argument("--sync-viewer", action="store_true", help="Cho phép đồng bộ cả web_viewer HTML/CSS/JS từ Drive")
    parser.add_argument("--no-prune", action="store_true", help="Không dọn các tile cũ bị phủ bởi bản mới hơn")
    parser.add_argument("--rebuild-index-only", action="store_true", help="Chỉ xây dựng lại api/world-index.json từ thư mục assets cục bộ")
    parser.add_argument(
        "--pbr-buildings-scope",
        choices=["core25", "ring1", "ring0", "all", "none"],
        default="core25",
        help="Phạm vi đồng bộ nhà PBR 4 mảnh _Q1.._Q4 từ ĐÀ LẠT - 20 (mặc định core25 = 25 ô + các ô ngoài đã hiệu chỉnh)",
    )
    parser.add_argument(
        "--sync-mode",
        choices=["web_curated", "full"],
        default="web_curated",
        help="web_curated (mặc định): cập nhật tệp đang dùng + kéo mới cây PBR & nhà _Q1.._Q4 core25 (an toàn dung lượng GitHub Pages); full: đồng bộ mọi tệp kể cả vành đai ngoài",
    )
    parser.add_argument(
        "--folders",
        default="",
        help="Chỉ đồng bộ danh sách thư mục chỉ định (phân cách bằng dấu phẩy), vd: foliage_pbr_ultra,osm_true_buildings",
    )
    parser.add_argument("--reclamp-pbr-buildings", action="store_true", help="Ép kẹp lại cao độ toàn bộ _Q1.._Q4 hiện có lên DEM Copernicus")
    parser.add_argument("--local-drive-root", default="", help="Đường dẫn thư mục DALAT_3D_SIMULATION gắn cục bộ trên Google Drive for Desktop")
    args = parser.parse_args()

    if args.rebuild_index_only:
        wi = rebuild_world_index()
        print(
            f"[DALAT SYNC] Rebuilt api/world-index.json: {wi['total_glb_count']} GLBs, "
            f"{len(wi['discovered_tile_ids'])} discovered tiles, counts={wi['counts']}",
            flush=True,
        )
        return 0

    try:
        client = DriveClient(local_drive_root=args.local_drive_root)
    except RuntimeError as exc:
        msg = f"[DALAT SYNC] Bỏ qua: {exc}"
        print(msg, flush=True)
        append_step_summary([
            "### Dalat 3D Sync — Chưa cấu hình thông tin xác thực Google Drive",
            f"- {exc}",
            "- Hướng dẫn bật tự động đồng bộ: vào **GitHub Repo -> Settings -> Secrets and variables -> Actions**, thêm `GDRIVE_API_KEY` (hoặc `GOOGLE_SERVICE_ACCOUNT_JSON`).",
        ])
        return 1 if os.environ.get("REQUIRE_DRIVE_AUTH") == "1" else 0

    old_state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}
    new_state = dict(old_state)
    targets = {}
    only_folders = {s.strip() for s in args.folders.split(",") if s.strip()}

    # Bảo vệ các tệp lõi chuẩn đường OSM, mặt hồ, đồ trang trí, PBR & 4 manifest vị trí công trình khỏi bị ghi đè sai lệch;
    # địa hình terrain_real_* & nhà osm_buildings_* được kiểm định bằng Copernicus/height guard khi đồng bộ thay vì khóa cứng bản cũ.
    protected_core_tids = set(CORE25_TIDS)
    ring0_tids = set(RING0_TIDS)
    protected_paths = (
        {"assets/satellite_dem_tiles/terrain_backdrop_dalat_60km.glb"}
        | {"assets/water_bodies/water_ho_xuan_huong.glb", "assets/water_bodies/water_ring0_osm_lakes.glb"}
        | {f"assets/osm_true_roads_hydro/osm_real_roads_{tid}.glb" for tid in ring0_tids}
        | {f"assets/osm_true_roads_hydro/{p.name}" for p in (ASSETS / "osm_true_roads_hydro").glob("osm_real_roads_*.glb")}
        | {f"assets/vegetation/instances_{tid}.json" for tid in ring0_tids}
        | {f"assets/urban_life_props/{p.name}" for p in (ASSETS / "urban_life_props").glob("*.glb")}
        | {f"assets/pbr/{p.name}" for p in (ASSETS / "pbr").glob("*")}
        | {
            "api/road-sidewalk-props.json",
            "api/road-traffic-routes.json",
            "assets/landmarks/landmarks_manifest.json",
            "assets/hero_landmarks_ultra/hero_landmarks_manifest.json",
            "assets/french_villas/french_villas_manifest.json",
            "assets/tourism_complexes/tourism_complexes_manifest.json",
        }
    )

    folder_jobs = {v[0]: (".glb", ".gltf", ".json") for v in DATA_FILES.values()}
    for subdir, fid in ASSET_FOLDERS:
        if only_folders and subdir not in only_folders:
            continue
        folder_jobs[fid] = (".glb", ".gltf", ".json")
    if args.sync_viewer:
        for _, fid, exts in WEB_VIEWER_FOLDERS:
            folder_jobs[fid] = exts

    folder_cache = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = {fid: ex.submit(client.list_folder, fid, exts) for fid, exts in folder_jobs.items()}
        for fid, fut in futs.items():
            folder_cache[fid] = fut.result()

    shadowed = set() if args.no_prune else compute_shadowed_paths(folder_cache, args.pbr_buildings_scope)

    if not only_folders:
        for rel_path, (fid, drive_name) in DATA_FILES.items():
            if drive_name in folder_cache.get(fid, {}):
                targets[rel_path] = folder_cache[fid][drive_name]
    for subdir, fid in ASSET_FOLDERS:
        if only_folders and subdir not in only_folders:
            continue
        for fn, it in folder_cache.get(fid, {}).items():
            if subdir == "foliage_pbr_ultra" and fn not in FOLIAGE_PBR_CORE_FILES:
                continue
            rel = f"assets/{subdir}/{fn}"
            if rel in shadowed or (rel in protected_paths and (ROOT / rel).exists()):
                continue
            if args.sync_mode == "web_curated" and not only_folders:
                is_already_tracked = (rel in old_state) or (ROOT / rel).exists()
                m_sat = TILE_ID_REGEX.search(fn) if subdir == "satellite_dem_tiles" else None
                is_curated_new = (
                    (subdir == "foliage_pbr_ultra" and fn in FOLIAGE_PBR_CORE_FILES)
                    or (subdir == "osm_true_buildings" and bool(QUARTER_SUFFIX_RE.search(fn)))
                    or (
                        subdir == "satellite_dem_tiles"
                        and fn.startswith("terrain_real_")
                        and fn.endswith(".glb")
                        and m_sat is not None
                        and (m_sat.group(1) in RING1_TIDS)
                    )
                )
                if not (is_already_tracked or is_curated_new):
                    continue
            targets[rel] = it
    if args.sync_viewer and not only_folders:
        for subdir, fid, _ in WEB_VIEWER_FOLDERS:
            for fn, it in folder_cache.get(fid, {}).items():
                rel = f"{subdir}/{fn}" if subdir else fn
                targets[rel] = it

    changed = []
    for rel_path, it in sorted(targets.items()):
        sig = {"id": it["id"], "modifiedTime": it.get("modifiedTime", ""), "size": str(it.get("size", ""))}
        old_sig = old_state.get(rel_path)
        local_file = ROOT / rel_path
        is_same_local_mount = False
        if (
            client.mode == "local_mount"
            and isinstance(old_sig, dict)
            and local_file.exists()
            and old_sig.get("id") == sig["id"]
            and str(old_sig.get("size", "")) == sig["size"]
        ):
            try:
                t_old = datetime.datetime.fromisoformat(old_sig["modifiedTime"].replace("Z", "+00:00")).timestamp()
                t_new = datetime.datetime.fromisoformat(sig["modifiedTime"].replace("Z", "+00:00")).timestamp()
                if abs(t_old - t_new) <= 5.0:
                    is_same_local_mount = True
                    sig = old_sig
            except Exception:
                is_same_local_mount = True
                sig = old_sig
        new_state[rel_path] = sig
        if args.init_baseline:
            if not local_file.exists():
                new_state.pop(rel_path, None)
            continue
        if rel_path.startswith("assets/terrain_tiles/") and rel_path.endswith(".glb"):
            m_leg_t = TILE_ID_REGEX.search(rel_path)
            if m_leg_t and (ASSETS / "satellite_dem_tiles" / f"terrain_real_{m_leg_t.group(1)}.glb").exists():
                new_state.pop(rel_path, None)
                continue
        if (not is_same_local_mount and old_sig != sig) or not local_file.exists():
            dl_ref = it.get("local_path") or it["id"]
            changed.append((rel_path, dl_ref))
    for rel_s in shadowed:
        new_state.pop(rel_s, None)

    print(
        f"[DALAT SYNC] Backend={client.mode} | Active targets={len(targets)} (shadowed/skipped={len(shadowed)}) | Changed/new={len(changed)}",
        flush=True,
    )
    for rel_path, _ in changed[:20]:
        print(f"  -> {rel_path}", flush=True)
    if len(changed) > 20:
        print(f"  ... and {len(changed) - 20} more", flush=True)

    applied = []
    skipped = []
    pruned = 0

    if not args.dry_run and changed:
        def dl(item):
            rel_path, fid = item
            dest = ROOT / rel_path
            with tempfile.TemporaryDirectory() as td:
                tmp_path = pathlib.Path(td) / dest.name
                client.download(fid, tmp_path)
                if rel_path.endswith(".glb"):
                    if rel_path.startswith("assets/satellite_dem_tiles/"):
                        if not is_valid_terrain_glb(tmp_path):
                            return (rel_path, False, "invalid or out-of-range terrain glTF 2.0")
                    elif rel_path.startswith("assets/osm_true_buildings/"):
                        if not is_valid_pbr_building_glb(tmp_path):
                            return (rel_path, False, "rejected broken/stretched building glTF 2.0")
                    elif not is_valid_glb(tmp_path):
                        return (rel_path, False, "invalid glTF 2.0 header")
                if rel_path.endswith(".json"):
                    json.loads(tmp_path.read_text(encoding="utf-8"))
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(tmp_path), str(dest))
                return (rel_path, True, "ok")

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            for rel_path, ok, note in ex.map(dl, changed):
                if ok:
                    applied.append(rel_path)
                else:
                    skipped.append((rel_path, note))
                    if rel_path in old_state:
                        new_state[rel_path] = old_state[rel_path]
                    print(f"  [WARN] Skipped {rel_path}: {note}", flush=True)

    if not args.dry_run:
        if not args.no_prune:
            pruned = prune_shadowed_local_files(shadowed)
            if pruned:
                print(f"[DALAT SYNC] Pruned {pruned} shadowed/unused local files.", flush=True)

        # Tự động kẹp lại cao độ chân móng nhà PBR _Q1.._Q4 mới tải lên nền DEM Copernicus GLO-30 + loại nhà lọt hồ
        reclamp_targets = [
            ROOT / rp for rp in applied
            if rp.startswith("assets/osm_true_buildings/") and QUARTER_SUFFIX_RE.search(rp)
        ]
        if args.reclamp_pbr_buildings and (ASSETS / "osm_true_buildings").exists():
            reclamp_targets = sorted((ASSETS / "osm_true_buildings").glob("*_Q[1-4].glb"))
        if reclamp_targets:
            lake_data = _load_lake_tris_xz()
            total_culled = 0
            clamped_cnt = 0
            for bp in reclamp_targets:
                m = TILE_ID_REGEX.search(bp.name)
                if not m:
                    continue
                t_glb = _find_terrain_glb_for_tile(m.group(1))
                if t_glb is None:
                    continue
                sv, ct = reclamp_pbr_building_glb_to_terrain(bp, t_glb, lake_data=lake_data)
                if sv > 0:
                    clamped_cnt += 1
                    total_culled += ct
            if clamped_cnt:
                print(
                    f"[DALAT SYNC] Auto-clamped {clamped_cnt} PBR building quadrants to Copernicus DEM (culled {total_culled} lake tris).",
                    flush=True,
                )

        world_index = rebuild_world_index()
        STATE_FILE.write_text(json.dumps(new_state, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"[DALAT SYNC] Rebuilt api/world-index.json: {world_index['total_glb_count']} GLBs, "
            f"{len(world_index['discovered_tile_ids'])} discovered tiles.",
            flush=True,
        )
        append_step_summary([
            f"### Dalat 3D Simulation — Drive Sync ({datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')})",
            f"- Backend: `{client.mode}` | Applied: **{len(applied)}** | Pruned shadowed: **{pruned}** | Skipped: **{len(skipped)}**",
            f"- World Index: **{world_index['total_glb_count']}** GLB | **{len(world_index['discovered_tile_ids'])}** Tile 3D",
        ])

    if args.push and not args.dry_run:
        st = subprocess.check_output(["git", "status", "--porcelain"], cwd=str(ROOT), text=True).strip()
        if st:
            subprocess.check_call(["git", "add", "-A"], cwd=str(ROOT))
            subprocess.check_call(
                ["git", "commit", "-m", f"chore(sync): update {len(applied)} Dalat 3D assets from Google Drive"],
                cwd=str(ROOT),
            )
            subprocess.check_call(["git", "push", "origin", "main"], cwd=str(ROOT))
            print("[DALAT SYNC] Pushed updates to GitHub Pages.", flush=True)
        else:
            print("[DALAT SYNC] No changes to push.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
