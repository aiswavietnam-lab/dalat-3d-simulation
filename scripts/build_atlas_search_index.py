#!/usr/bin/env python3
"""W5_T3 Data: Tổng hợp & xây dựng chỉ mục tìm kiếm nhanh 260+ địa danh Đà Lạt (`api/atlas-places.json`).

Nguồn tổng hợp:
- api/world-index.json (đối chiếu ID & danh sách layers.landmarks / layers.water)
- assets/hero_landmarks_ultra/hero_landmarks_manifest.json (52 công trình Ultra-LOD0)
- assets/landmarks/landmarks_manifest.json (mô tả chi tiết & góc camera cho 52 công trình)
- assets/tourism_complexes/tourism_complexes_manifest.json (10 quần thể du lịch)
- assets/french_villas/french_villas_manifest.json (102 biệt thự Pháp cổ)
- assets/water_bodies/water_manifest.json (54 hồ, đập, suối, thác)
- assets/natural_wonders_pbr/natural_wonders_manifest.json (4 kỳ quan vách đá thác PBR)
- assets/ring3_districts_ultra/ring3_districts_manifest.json (20 cụm quận/huyện/đô thị Ring 3)
- assets/agri_landscapes/agri_landscapes_manifest.json (4 thung lũng nhà kính nông nghiệp)
- js/minimap_hud.js (15 chặng Tour bay TOUR_WAYPOINTS)
- data/world_ui_specs/camera_presets_dalat.json (các góc nhìn mở rộng sạch & khử trùng lặp)

Mọi `camera_pos` đều được kiểm định qua `TerrainSurfaceSampler` để đảm bảo
`camera_pos[1] >= sampler.sample(cx, cz) + 22.0`.
"""

from __future__ import annotations

import datetime
import json
import math
import pathlib
import re
import sys
import unicodedata
from typing import Any

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from upgrade_54_water_and_waterfalls import TerrainSurfaceSampler

OUTPUT_INDEX_PATH = REPO_ROOT / "api" / "atlas-places.json"
REPORT_PATH = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\shards\shard_07_report.json")

# Hằng số hệ tọa độ đồng bộ với js/tile_streamer.js (DALAT_COORDS)
LAT0 = 11.940419
LON0 = 108.445259
Z0_MSL = 1478.0
TILE_SIZE_M = 2000.0
HALF_TILE_M = 1000.0
METERS_PER_DEG_LAT = 111319.49
METERS_PER_DEG_LON = 108911.0

VALID_CATEGORIES = ("landmark", "villa", "water", "tour", "district")

STOP_TOKENS = {
    "va", "cua", "tai", "o", "tren", "ben", "duoi", "khu", "cum", "quan", "the",
    "du", "lich", "tp", "da", "lat", "dalat", "xa", "phuong", "thi", "tran",
    "huyen", "ring", "0", "1", "2", "3", "tinh", "toan", "canh", "ho", "suoi",
    "thac", "nui", "deo", "quoc", "gia", "di", "san", "co", "tu", "chua",
    "nha", "tho", "m", "km", "lang", "thung", "lung", "doi", "dong", "tay",
    "nam", "bac", "trung", "tam", "cua", "ngo", "hanh", "trung", "thuy", "loi",
    "cap", "vung", "mien", "rung", "thong", "lo", "duong", "de", "bo", "goc",
    "canh", "cuoi", "cuc", "bien", "hang", "cot", "khoi", "vuong", "vach",
    "dap", "dien", "nong", "nghiep", "cong", "nghe", "cao", "hoa", "rau",
}

# Bảng dịch chuẩn cho 15 chặng Tour bay
TOUR_NAME_EN_MAP = {
    "tour_overview_hxh": "Tour Stop 1/15: Xuan Huong Lake & Cu Hill Panorama",
    "tour_quang_truong_lam_vien": "Tour Stop 2/15: Lam Vien Square (Wild Sunflower & Artichoke Bud)",
    "tour_thuy_ta_cau_ong_dao": "Tour Stop 3/15: Thuy Ta Restaurant & Cau Ong Dao Spillway",
    "tour_cho_da_lat_hoa_binh": "Tour Stop 4/15: Da Lat Market & Hoa Binh Y-Staircase",
    "tour_nha_tho_con_ga": "Tour Stop 5/15: Da Lat Cathedral (Rooster Church)",
    "tour_dinh_bao_dai_2": "Tour Stop 6/15: Bao Dai Palace II Pine Hill (Tran Hung Dao)",
    "tour_ga_da_lat": "Tour Stop 7/15: Da Lat Railway Station (Art Deco Triple-Peak Roof)",
    "tour_truong_cdsp": "Tour Stop 8/15: Da Lat Pedagogical College (Grand Lycee Yersin)",
    "tour_thai_phien_ring1": "Tour Stop 9/15: Thai Phien Flower Village & Than Tho Lake",
    "tour_lac_duong_langbiang_ring2": "Tour Stop 10/15: Lac Duong Town - Foot of Mt. Langbiang",
    "tour_xuan_tho_cau_dat_ring2": "Tour Stop 11/15: Xuan Tho Commune - Cau Dat Tea Hills",
    "tour_ta_nung_tuyen_lam_ring2": "Tour Stop 12/15: Ta Nung - Me Linh Coffee Valley & Tuyen Lam Lake",
    "tour_langbiang_peak_ring2": "Tour Stop 13/15: Langbiang Nui Ba Peak (2167m) & Radar Peak (1929m)",
    "tour_dankia_lonely_pine_ring2": "Tour Stop 14/15: Lonely Pine & Pink Grass Hill (West Dankia Lake)",
    "tour_caudat_1927_wind_turbines_ring2": "Tour Stop 15/15: 1927 Cau Dat Heritage Tea Factory & 15 Wind Turbines",
}

# Bảo vệ tên riêng trước khi chuyển ngữ cụm địa lý
PROTECTED_PROPER_NOUNS = [
    (r"\bCầu Đất\b", "Cau Dat"),
    (r"\bCầu Ông Đạo\b", "Cau Ong Dao"),
    (r"\bCầu Vòm Pháp\b", "French Arch Bridge"),
    (r"\bCầu Gỗ Săn Mây\b", "Cloud-Hunting Wooden Bridge"),
    (r"\bCầu Gỗ Vòm\b", "Arched Wooden Bridge"),
    (r"\bCầu thang chữ Y\b", "Y-Shaped Staircase"),
    (r"\bLưới RING_0\b", "RING_0 Grid"),
    (r"\bĐập đá\b", "Stone Dam"),
    (r"\bĐập tràn\b", "Spillway Dam"),
]

# Bảng chuyển ngữ cụm địa danh Việt -> Anh ngắn gọn, nhất quán
VI_EN_PHRASES = [
    (r"\bChặng\s+(\d+/\d+)\s*:\s*", r"Tour Stop \1: "),
    (r"\bDanh Thắng Quốc Gia\b", "National Scenic"),
    (r"\bDanh thắng Quốc gia\b", "National Scenic"),
    (r"\bDanh thắng\b", "Scenic Spot"),
    (r"\bCảng Hàng Không Quốc Tế\b", "International Airport"),
    (r"\bQuần thể Văn hóa Tâm linh\b", "Spiritual Cultural Complex"),
    (r"\bQuần thể\b", "Complex"),
    (r"\bKhu Du Lịch Sinh Thái\b", "Eco-Tourism Area"),
    (r"\bKhu du lịch sinh thái\b", "Eco-Tourism Area"),
    (r"\bKhu du lịch\b", "Tourism Area"),
    (r"\bKhu bảo tồn thông đỏ\b", "Red Pine Reserve"),
    (r"\bKhu Bảo Tồn Thông Đỏ\b", "Red Pine Reserve"),
    (r"\bVườn Quốc Gia\b", "National Park"),
    (r"\bVườn Quốc gia\b", "National Park"),
    (r"\bVQG\b", "National Park"),
    (r"\bKhu Dự Trữ Sinh Quyển\b", "Biosphere Reserve"),
    (r"\bHồ Thủy Lợi\b", "Irrigation Reservoir"),
    (r"\bHồ Thủy Điện\b", "Hydroelectric Reservoir"),
    (r"\bHồ chứa nước\b", "Water Reservoir"),
    (r"\bHồ chứa\b", "Reservoir"),
    (r"\bHồ & Đập\b", "Lake & Dam"),
    (r"\bHồ và Đập\b", "Lake & Dam"),
    (r"\bSuối & Thác\b", "Stream & Waterfall"),
    (r"\bNhà Máy Thủy Điện\b", "Hydroelectric Plant"),
    (r"\bThủy điện\b", "Hydroelectric"),
    (r"\bThủy Điện\b", "Hydroelectric"),
    (r"\bNhà Máy Chè Cổ\b", "Heritage Tea Factory"),
    (r"\bBảo Tàng Trà\b", "Tea Museum"),
    (r"\bTuabin Điện Gió\b", "Wind Turbines"),
    (r"\bĐiện Gió\b", "Wind Farm"),
    (r"\bCánh Đồng Điện Gió\b", "Wind Farm"),
    (r"\bĐồi Chè Cổ\b", "Heritage Tea Hills"),
    (r"\bĐồi Chè\b", "Tea Hills"),
    (r"\bĐồi Cỏ Hồng\b", "Pink Grass Hill"),
    (r"\bĐồi Cà Phê\b", "Coffee Hills"),
    (r"\bĐồi Thông\b", "Pine Hill"),
    (r"\bĐồi Cù\b", "Cu Hill"),
    (r"\bCây Thông Cô Đơn\b", "Lonely Pine Tree"),
    (r"\bThung Lũng Nhà Kính\b", "Greenhouse Valley"),
    (r"\bThung lũng Nhà kính\b", "Greenhouse Valley"),
    (r"\bThung lũng Cà phê\b", "Coffee Valley"),
    (r"\bThung Lũng Cà Phê\b", "Coffee Valley"),
    (r"\bThung Lũng\b", "Valley"),
    (r"\bThung lũng\b", "Valley"),
    (r"\bLàng Hoa\b", "Flower Village"),
    (r"\bLàng hoa\b", "Flower Village"),
    (r"\bThị Trấn\b", "Town"),
    (r"\bThị trấn\b", "Town"),
    (r"\bThành phố\b", "City"),
    (r"\bThành Phố\b", "City"),
    (r"\bHuyện\b", "District"),
    (r"\bXã\b", "Commune"),
    (r"\bPhường\b", "Ward"),
    (r"\bQuốc Lộ\b", "National Highway"),
    (r"\bQuốc lộ\b", "National Highway"),
    (r"\bCao Tốc\b", "Expressway"),
    (r"\bCao tốc\b", "Expressway"),
    (r"\bNút Giao\b", "Interchange"),
    (r"\bNút giao\b", "Interchange"),
    (r"\bNgã Ba\b", "Junction"),
    (r"\bNgã ba\b", "Junction"),
    (r"\bCửa Ngõ\b", "Gateway"),
    (r"\bCửa ngõ\b", "Gateway"),
    (r"\bHành Lang\b", "Corridor"),
    (r"\bHành lang\b", "Corridor"),
    (r"\bToàn Cảnh\b", "Panorama"),
    (r"\bToàn cảnh\b", "Panorama"),
    (r"\bVịnh & Đầm\b", "Bay & Lagoon"),
    (r"\bVịnh\b", "Bay"),
    (r"\bĐảo\b", "Island"),
    (r"\bĐèo\b", "Pass"),
    (r"\bĐỉnh\b", "Peak"),
    (r"\bNúi\b", "Mt."),
    (r"\bThác\b", "Waterfall"),
    (r"\bSuối\b", "Stream"),
    (r"\bHồ\b", "Lake"),
    (r"\bChùa\b", "Pagoda"),
    (r"\bNhà Thờ\b", "Church"),
    (r"\bNhà thờ\b", "Church"),
    (r"\bThiền Viện\b", "Zen Monastery"),
    (r"\bThiền viện\b", "Zen Monastery"),
    (r"\bRừng Thông\b", "Pine Forest"),
    (r"\bThảo Nguyên\b", "Steppe"),
    (r"\bThảo nguyên\b", "Steppe"),
    (r"\bĐồi\b", "Hill"),
    (r"\bSông\b", "River"),
    (r"\bSân Golf\b", "Golf Course"),
]


def strip_accents(text: str) -> str:
    """Bỏ dấu Tiếng Việt giữ nguyên cấu trúc chữ cái Latin."""
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def clean_display_name(name: str) -> str:
    """Làm gọn tiền tố [RING_x] thừa trong tên hiển thị."""
    s = re.sub(r"^\s*\[RING_\d+\]\s*", "", name.strip())
    return re.sub(r"\s+", " ", s).strip()


def translate_place_name_en(name_vi: str, fallback_en: str = "", entry_id: str = "") -> str:
    """Chuyển ngữ tên địa danh Việt sang Tiếng Anh tự nhiên không dấu."""
    if entry_id in TOUR_NAME_EN_MAP:
        return TOUR_NAME_EN_MAP[entry_id]
    if fallback_en and fallback_en.strip():
        return strip_accents(fallback_en.strip())
    out = clean_display_name(name_vi)
    for pattern, repl in PROTECTED_PROPER_NOUNS:
        out = re.sub(pattern, repl, out)
    for pattern, repl in VI_EN_PHRASES:
        out = re.sub(pattern, repl, out)
    out = re.sub(r"\s*–\s*", " - ", out)
    out = re.sub(r"\s+", " ", out).strip()
    return strip_accents(out)


def tile_id_from_xz(x_gltf: float, z_gltf: float) -> str:
    """Tính tile_id chuẩn DALAT_COORDS từ tọa độ glTF (x, z)."""
    y_north = -z_gltf
    ix = math.floor((x_gltf + HALF_TILE_M) / TILE_SIZE_M)
    iy = math.floor((y_north + HALF_TILE_M) / TILE_SIZE_M)
    ew = "W" if ix < 0 else "E"
    ns = "S" if iy < 0 else "N"
    return f"T_{ew}{abs(ix):02d}_{ns}{abs(iy):02d}"


def ring_from_tile_id(tile_id: str) -> int:
    """Tính chỉ số vành đai (0..3) từ mã tile_id chuẩn DALAT_COORDS."""
    m = re.match(r"^T_([EW])(\d+)_([NS])(\d+)$", str(tile_id or "").strip())
    if not m:
        return 0
    ix = int(m.group(2)) * (-1 if m.group(1) == "W" else 1)
    iy = int(m.group(4)) * (-1 if m.group(3) == "S" else 1)
    d = max(abs(ix), abs(iy))
    if d <= 1:
        return 0
    if d <= 3:
        return 1
    if d <= 7:
        return 2
    return 3


def normalize_ring(raw_ring: Any, tile_id: str) -> int:
    """Chuẩn hóa ring về số nguyên 0..3."""
    if isinstance(raw_ring, int) and 0 <= raw_ring <= 3:
        return raw_ring
    if isinstance(raw_ring, str):
        m = re.search(r"(\d+)", raw_ring)
        if m:
            val = int(m.group(1))
            if 0 <= val <= 3:
                return val
    return ring_from_tile_id(tile_id)


def build_search_key(*parts: str) -> str:
    """Tạo chuỗi tìm kiếm gồm cả Tiếng Việt có dấu viết thường và không dấu viết thường."""
    chunks: list[str] = []
    seen: set[str] = set()
    for part in parts:
        if not part:
            continue
        p_norm = re.sub(r"\s+", " ", part.strip().lower())
        p_ascii = re.sub(r"\s+", " ", strip_accents(p_norm))
        for item in (p_norm, p_ascii):
            if item and item not in seen:
                seen.add(item)
                chunks.append(item)
    return " | ".join(chunks)


def core_name_tokens(name: str) -> set[str]:
    """Trích xuất tập từ khóa đặc trưng của tên địa danh để so khớp trùng lặp."""
    s = strip_accents(name).lower()
    s = re.sub(r"\[ring_\d+\]", " ", s)
    s = re.sub(r"\bt_[ew]\d+_[ns]\d+\b", " ", s)
    s = re.sub(r"ultra-lod0|lod0|chang \d+/\d+", " ", s)
    s = re.sub(r"\([^)]*\)", " ", s)
    tokens = set(re.sub(r"[^a-z0-9\s]", " ", s).split())
    return tokens - STOP_TOKENS


def dist_xz(p1: list[float], p2: list[float]) -> float:
    """Khoảng cách ngang XZ (m) giữa hai tọa độ glTF."""
    return math.hypot(p1[0] - p2[0], p1[2] - p2[2])


def clamp_camera_and_target(
    camera_pos: list[float],
    target_pos: list[float],
    sampler: TerrainSurfaceSampler,
    is_water: bool = False,
) -> tuple[list[float], list[float], float]:
    """Ép camera_pos[1] >= terrain(cx, cz) + 22.0m và kiểm tra target không chui dưới đất."""
    cx, cy, cz = float(camera_pos[0]), float(camera_pos[1]), float(camera_pos[2])
    tx, ty, tz = float(target_pos[0]), float(target_pos[1]), float(target_pos[2])

    cam_ground_y = sampler.sample(cx, cz)
    tgt_ground_y = sampler.sample(tx, tz)

    min_safe_cy = math.ceil((cam_ground_y + 22.0) * 100.0) / 100.0
    safe_cy = max(round(cy, 2), min_safe_cy)
    if is_water:
        safe_ty = max(round(ty, 2), round(tgt_ground_y - 2.0, 2))
    else:
        safe_ty = math.ceil((tgt_ground_y + 2.0) * 100.0) / 100.0 if ty < tgt_ground_y - 2.0 else round(ty, 2)

    return (
        [round(cx, 2), safe_cy, round(cz, 2)],
        [round(tx, 2), safe_ty, round(tz, 2)],
        tgt_ground_y,
    )


def parse_tour_waypoints(js_path: pathlib.Path) -> list[dict[str, Any]]:
    """Trích xuất danh sách TOUR_WAYPOINTS từ `js/minimap_hud.js`."""
    txt = js_path.read_text(encoding="utf-8")
    m = re.search(r"const\s+TOUR_WAYPOINTS\s*=\s*\[(.*?)\];", txt, re.S)
    if not m:
        raise RuntimeError(f"Không tìm thấy TOUR_WAYPOINTS trong {js_path}")
    body = m.group(1)

    waypoints: list[dict[str, Any]] = []
    # Tách từng block {...} cấp 1 trong mảng
    depth = 0
    start = -1
    for idx, ch in enumerate(body):
        if ch == "{":
            if depth == 0:
                start = idx
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                block = body[start : idx + 1]
                waypoints.append(_parse_js_waypoint_block(block))
                start = -1
    return waypoints


def _parse_js_waypoint_block(block: str) -> dict[str, Any]:
    """Parse các trường cần thiết từ một object literal của TOUR_WAYPOINTS."""
    def grab_str(key: str) -> str | None:
        m = re.search(rf"{key}\s*:\s*\n?\s*'((?:\\'|[^'])*)'", block, re.S)
        if m:
            return m.group(1).replace("\\'", "'").strip()
        return None

    def grab_vec3(key: str) -> list[float]:
        m = re.search(rf"{key}\s*:\s*\[([^\]]+)\]", block)
        if not m:
            raise ValueError(f"Thiếu {key} trong waypoint block: {block[:80]}")
        return [float(x.strip()) for x in m.group(1).split(",")[:3]]

    step_m = re.search(r"step\s*:\s*(\d+)", block)
    return {
        "step": int(step_m.group(1)) if step_m else 0,
        "id": grab_str("id") or "",
        "title_vi": grab_str("title_vi") or "",
        "landmark_id": grab_str("landmark_id"),
        "tile_id": grab_str("tile_id") or "T_E00_N00",
        "position_gltf": grab_vec3("position_gltf"),
        "target_gltf": grab_vec3("target_gltf"),
        "caption_vi": grab_str("caption_vi") or "",
    }


def load_json(rel_path: str) -> dict[str, Any]:
    """Đọc tệp JSON UTF-8 từ thư mục gốc dự án."""
    return json.loads((REPO_ROOT / rel_path).read_text(encoding="utf-8"))


def make_entry(
    *,
    entry_id: str,
    name_vi: str,
    name_en: str,
    category: str,
    tile_id: str,
    ring: int,
    elev_msl_m: float,
    description_vi: str,
    camera_pos: list[float],
    target_pos: list[float],
    extra_search_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Khởi tạo bản ghi địa danh chuẩn lược đồ `api/atlas-places.json`."""
    if category not in VALID_CATEGORIES:
        raise ValueError(f"Category không hợp lệ: {category}")
    search_parts = [name_vi, name_en, tile_id]
    if extra_search_terms:
        search_parts.extend(t for t in extra_search_terms if t)
    return {
        "id": entry_id,
        "name_vi": name_vi,
        "name_en": name_en,
        "category": category,
        "tile_id": tile_id,
        "ring": ring,
        "elev_msl_m": round(float(elev_msl_m), 1),
        "description_vi": re.sub(r"\s+", " ", description_vi.strip()),
        "search_key": build_search_key(*search_parts),
        "camera_pos": camera_pos,
        "target_pos": target_pos,
    }


def build_index() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Tổng hợp địa danh từ mọi manifest/preset, khử trùng lặp và kiểm định cao độ."""
    sampler = TerrainSurfaceSampler()

    world_idx = load_json("api/world-index.json")
    ultra_list = load_json("assets/hero_landmarks_ultra/hero_landmarks_manifest.json")["landmarks_ultra"]
    lm_by_id = {x["id"]: x for x in load_json("assets/landmarks/landmarks_manifest.json")["landmarks"]}
    tc_list = load_json("assets/tourism_complexes/tourism_complexes_manifest.json")["complexes"]
    fv_list = load_json("assets/french_villas/french_villas_manifest.json")["villas"]
    water_list = load_json("assets/water_bodies/water_manifest.json")["water_bodies"]
    nw_list = load_json("assets/natural_wonders_pbr/natural_wonders_manifest.json")["models"]
    r3_list = load_json("assets/ring3_districts_ultra/ring3_districts_manifest.json")["districts"]
    agri_list = load_json("assets/agri_landscapes/agri_landscapes_manifest.json")["items"]
    presets_list = load_json("data/world_ui_specs/camera_presets_dalat.json")["camera_presets"]
    tour_waypoints = parse_tour_waypoints(REPO_ROOT / "js/minimap_hud.js")

    # Map world-index để đối chiếu ID chuẩn của Ring 3 và kiểm tra nguồn
    wi_landmarks = {x["id"]: x for x in world_idx["layers"]["landmarks"]}

    # Map 4 natural_wonders PBR vào water_bodies qua tên tệp .glb
    nw_by_water_stem: dict[str, dict[str, Any]] = {}
    for nw in nw_list:
        wref = nw.get("water_alignment_ref", "")
        if wref:
            nw_by_water_stem[pathlib.Path(wref).stem] = nw

    places: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    registered_lm_ids: set[str] = set()
    tour_cam_positions: list[list[float]] = []
    source_counts: dict[str, int] = {}
    lifted_cameras = 0

    def register(entry: dict[str, Any], orig_cy: float, source_tag: str) -> None:
        nonlocal lifted_cameras
        if entry["id"] in seen_ids:
            return
        seen_ids.add(entry["id"])
        places.append(entry)
        source_counts[source_tag] = source_counts.get(source_tag, 0) + 1
        if entry["camera_pos"][1] > orig_cy + 1e-3:
            lifted_cameras += 1

    # 1. 52 Công trình biểu tượng Ultra (ưu tiên cao nhất, kết hợp mô tả từ landmarks_manifest)
    for u in ultra_list:
        uid = u["id"]
        old_id = u.get("replaces_slot4_id", "")
        if old_id:
            registered_lm_ids.add(old_id)
        lm = lm_by_id.get(old_id, {})

        upos = u["gltf_position"]
        lpos = lm.get("gltf_position", upos)
        cp = lm.get("camera_preset", {})
        eye = cp.get("eye_gltf", [upos[0] - 90.0, upos[1] + 45.0, upos[2] + 95.0])
        tgt_old = cp.get("target_gltf", upos)

        # Dịch chuyển góc camera theo tọa độ Ultra mới đã căn vệ tinh
        dx = upos[0] - lpos[0]
        dz = upos[2] - lpos[2]
        dy_tgt = max(4.0, tgt_old[1] - lpos[1])
        dy_cam = max(28.0, eye[1] - lpos[1])

        raw_cam = [eye[0] + dx, upos[1] + dy_cam, eye[2] + dz]
        raw_tgt = [upos[0], upos[1] + dy_tgt, upos[2]]
        safe_cam, safe_tgt, tgt_ground = clamp_camera_and_target(raw_cam, raw_tgt, sampler)

        tile_id = u.get("tile_id") or tile_id_from_xz(safe_tgt[0], safe_tgt[2])
        ring = normalize_ring(u.get("ring"), tile_id)
        elev = u.get("elev_msl_m") or (Z0_MSL + tgt_ground)

        desc = lm.get("description_vi", "")
        arch = lm.get("architect") or u.get("architectural_metadata", {}).get("architect")
        year = lm.get("year_completed") or u.get("architectural_metadata", {}).get("construction_years")
        style = lm.get("architectural_style")
        if not desc:
            desc = f"{u['name_vi']} tại ô {tile_id}, công trình biểu tượng Ultra-LOD0 Đà Lạt."
        elif arch or year:
            extra = ", ".join(x for x in [style, arch, str(year) if year else ""] if x)
            if extra and extra not in desc:
                desc = f"{desc} ({extra})."

        register(
            make_entry(
                entry_id=uid,
                name_vi=u["name_vi"],
                name_en=translate_place_name_en(u["name_vi"], u.get("name_en", "")),
                category="landmark",
                tile_id=tile_id,
                ring=ring,
                elev_msl_m=elev,
                description_vi=desc,
                camera_pos=safe_cam,
                target_pos=safe_tgt,
                extra_search_terms=[u.get("short_label", ""), old_id, style or ""],
            ),
            raw_cam[1],
            "ultra_landmarks",
        )

    # 2. 15 Chặng Tour bay (TOUR_WAYPOINTS từ js/minimap_hud.js)
    for wp in tour_waypoints:
        if wp.get("landmark_id"):
            registered_lm_ids.add(wp["landmark_id"])
        raw_cam = wp["position_gltf"]
        raw_tgt = wp["target_gltf"]
        tour_cam_positions.append(raw_cam)

        safe_cam, safe_tgt, tgt_ground = clamp_camera_and_target(raw_cam, raw_tgt, sampler)
        tile_id = wp.get("tile_id") or tile_id_from_xz(safe_tgt[0], safe_tgt[2])
        ring = ring_from_tile_id(tile_id)
        elev = Z0_MSL + tgt_ground

        register(
            make_entry(
                entry_id=wp["id"],
                name_vi=wp["title_vi"],
                name_en=translate_place_name_en(wp["title_vi"], entry_id=wp["id"]),
                category="tour",
                tile_id=tile_id,
                ring=ring,
                elev_msl_m=elev,
                description_vi=wp["caption_vi"] or wp["title_vi"],
                camera_pos=safe_cam,
                target_pos=safe_tgt,
                extra_search_terms=[f"tour chang {wp['step']}", wp.get("landmark_id") or ""],
            ),
            raw_cam[1],
            "tour_waypoints",
        )

    # 3. Quần thể du lịch (chỉ giữ tc_02 Cáp treo Đồi Robin; loại các tc_* đã có Hero thay thế)
    for tc in tc_list:
        if tc.get("superseded_by_hero_landmark"):
            continue
        gp = tc.get("gltf_position", [0.0, 0.0, 0.0])
        cp = tc.get("camera_preset", {})
        eye = cp.get("eye_gltf", [gp[0] + 95.0, gp[1] + 52.0, gp[2] + 100.0])
        tgt_old = cp.get("target_gltf", gp)
        if math.hypot(gp[0] - tgt_old[0], gp[2] - tgt_old[2]) > 20.0:
            tgt = [gp[0], gp[1] + 10.0, gp[2]]
            eye = [gp[0] + 95.0, gp[1] + 52.0, gp[2] + 100.0]
        else:
            tgt = tgt_old

        tgt_ground = sampler.sample(tgt[0], tgt[2])
        # Một số quần thể dùng elev_msl_m=1478.9 placeholder nên cần neo target về mặt đất thực
        if abs(tgt[1] - tgt_ground) > 65.0 or tgt[1] < tgt_ground - 2.0:
            offset_x = eye[0] - tgt[0]
            offset_z = eye[2] - tgt[2]
            offset_y = max(32.0, min(90.0, eye[1] - tgt[1]))
            raw_tgt = [tgt[0], tgt_ground + 12.0, tgt[2]]
            raw_cam = [tgt[0] + offset_x, raw_tgt[1] + offset_y, tgt[2] + offset_z]
        else:
            raw_cam = eye
            raw_tgt = tgt

        safe_cam, safe_tgt, tgt_ground = clamp_camera_and_target(raw_cam, raw_tgt, sampler)
        tile_id = tc.get("tile_id") or tile_id_from_xz(safe_tgt[0], safe_tgt[2])
        ring = normalize_ring(tc.get("ring"), tile_id)
        raw_elev = tc.get("elev_msl_m")
        elev = (Z0_MSL + tgt_ground) if (not raw_elev or abs(float(raw_elev) - 1478.9) < 0.05) else float(raw_elev)

        desc = tc.get("description_vi") or f"{tc['name_vi']} — Quần thể du lịch 3D LOD0."
        register(
            make_entry(
                entry_id=tc["id"],
                name_vi=tc["name_vi"],
                name_en=translate_place_name_en(tc["name_vi"], tc.get("name_en", "")),
                category="landmark",
                tile_id=tile_id,
                ring=ring,
                elev_msl_m=elev,
                description_vi=desc,
                camera_pos=safe_cam,
                target_pos=safe_tgt,
                extra_search_terms=[tc.get("architectural_style", "")],
            ),
            raw_cam[1],
            "tourism_complexes",
        )

    # 4. 102 Biệt thự Pháp cổ (french_villas_manifest.json)
    for fv in fv_list:
        cp = fv["camera_preset"]
        raw_cam = cp["eye_gltf"]
        raw_tgt = cp["target_gltf"]
        safe_cam, safe_tgt, tgt_ground = clamp_camera_and_target(raw_cam, raw_tgt, sampler)

        tile_id = fv.get("tile_id") or tile_id_from_xz(safe_tgt[0], safe_tgt[2])
        ring = normalize_ring(fv.get("ring"), tile_id)
        elev = fv.get("elev_msl_m") or (Z0_MSL + tgt_ground)

        house_no = fv.get("house_number", "")
        style = fv.get("architectural_style", "Pháp cổ")
        roof = fv.get("roof_type", "").replace("_", " ")
        year = fv.get("year_completed", "")
        desc = (
            f"Biệt thự Pháp cổ tại {house_no}, phong cách {style}"
            + (f", mái {roof}" if roof else "")
            + (f", xây dựng khoảng năm {year}" if year else "")
            + f" (ô {tile_id}, cao độ {float(elev):.1f}m MSL)."
        )

        register(
            make_entry(
                entry_id=fv["id"],
                name_vi=fv["name_vi"],
                name_en=translate_place_name_en(fv["name_vi"], fv.get("name_en", "")),
                category="villa",
                tile_id=tile_id,
                ring=ring,
                elev_msl_m=elev,
                description_vi=desc,
                camera_pos=safe_cam,
                target_pos=safe_tgt,
                extra_search_terms=[house_no, style, "biet thu phap"],
            ),
            raw_cam[1],
            "french_villas",
        )

    # 5. 54 Hồ, Đập, Suối, Thác (water_manifest.json + gộp chi tiết 4 natural_wonders_pbr)
    for w in water_list:
        wid = w["id"]
        cx_loc, cy_loc = w["centroid_local_m"]
        tx, tz = float(cx_loc), -float(cy_loc)
        ty = float(w.get("water_surface_y_gltf_m", sampler.sample(tx, tz)))

        bbox = w.get("bbox_local_m", {})
        span_x = abs(float(bbox.get("x_max", cx_loc + 100)) - float(bbox.get("x_min", cx_loc - 100)))
        span_y = abs(float(bbox.get("y_max", cy_loc + 100)) - float(bbox.get("y_min", cy_loc - 100)))
        span = max(span_x, span_y, 80.0)
        dist = max(130.0, min(520.0, span * 0.65))

        raw_cam = [tx - dist * 0.65, ty + max(48.0, dist * 0.35), tz + dist * 0.75]
        raw_tgt = [tx, ty, tz]
        safe_cam, safe_tgt, _ = clamp_camera_and_target(raw_cam, raw_tgt, sampler, is_water=True)

        tile_id = (w.get("tile_ids") or [tile_id_from_xz(tx, tz)])[0]
        ring = normalize_ring(w.get("ring"), tile_id)
        elev = float(w.get("nominal_elev_msl_m") or (Z0_MSL + ty))

        area = w.get("area_ha", 0.0)
        perim = w.get("perimeter_km", 0.0)
        desc = f"{w['name_vi']} — diện tích mặt nước {area:.2f} ha, chu vi {perim:.2f} km, cao độ chuẩn {elev:.1f}m MSL (ô {tile_id})."

        nw = nw_by_water_stem.get(wid)
        extra_terms = ["ho thuy loi", "thuy van"] if "Hồ" in w["name_vi"] else ["thac nuoc", "suoi"]
        if nw:
            desc += f" Tích hợp cụm ghềnh đá PBR {nw['name_vi']}."
            extra_terms.append(nw["name_vi"])
            extra_terms.append(nw["id"])

        register(
            make_entry(
                entry_id=wid,
                name_vi=w["name_vi"],
                name_en=translate_place_name_en(w["name_vi"], w.get("name_en", "")),
                category="water",
                tile_id=tile_id,
                ring=ring,
                elev_msl_m=elev,
                description_vi=desc,
                camera_pos=safe_cam,
                target_pos=safe_tgt,
                extra_search_terms=extra_terms,
            ),
            raw_cam[1],
            "water_bodies",
        )

    # 6. 20 Cụm Quận/Huyện/Đô thị Vệ tinh Ring 3 (ring3_districts_manifest.json)
    for d in r3_list:
        glb_rel = d.get("glb_path") or d.get("file") or d.get("glb_filename") or d["id"]
        canonical_id = pathlib.Path(glb_rel).stem
        if canonical_id not in wi_landmarks and d["id"] in wi_landmarks:
            canonical_id = d["id"]

        name_vi = d.get("name_vi") or d.get("name") or canonical_id
        gp = d.get("gltf_position")
        if gp:
            tx, ty, tz = float(gp[0]), float(gp[1]), float(gp[2])
        else:
            loc = d["local_origin_m"]
            tx, ty, tz = float(loc["x"]), float(loc["z_local"]), -float(loc["y"])

        tgt_ground = sampler.sample(tx, tz)
        if abs(ty - tgt_ground) > 60.0 or ty < tgt_ground - 2.0:
            ty = tgt_ground + 10.0

        raw_tgt = [tx, ty, tz]
        raw_cam = [tx - 420.0, ty + 190.0, tz + 480.0]
        safe_cam, safe_tgt, tgt_ground = clamp_camera_and_target(raw_cam, raw_tgt, sampler)

        tile_id = d.get("tile_id") or tile_id_from_xz(tx, tz)
        ring = normalize_ring(d.get("ring"), tile_id)
        wgs = d.get("wgs84_center", {})
        elev = d.get("elev_msl_m") or wgs.get("elev_msl") or (Z0_MSL + tgt_ground)

        district_label = d.get("district", "")
        covered = ", ".join(d.get("tiles_covered", [])[:5])
        desc = (
            f"{name_vi}"
            + (f" — thuộc {district_label}" if district_label else "")
            + f", vành đai RING_{ring} (cao độ {float(elev):.1f}m MSL, ô {tile_id}"
            + (f", phủ các ô {covered}" if covered else "")
            + ")."
        )

        register(
            make_entry(
                entry_id=canonical_id,
                name_vi=name_vi,
                name_en=translate_place_name_en(name_vi),
                category="district",
                tile_id=tile_id,
                ring=ring,
                elev_msl_m=elev,
                description_vi=desc,
                camera_pos=safe_cam,
                target_pos=safe_tgt,
                extra_search_terms=[district_label, d.get("iata", ""), d.get("icao", ""), "ring 3"],
            ),
            raw_cam[1],
            "ring3_districts",
        )

    # 7. 4 Thung lũng Nhà kính Nông nghiệp (agri_landscapes_manifest.json)
    for ag in agri_list:
        cp = ag.get("camera_preset", {})
        raw_cam = cp["position_gltf"]
        raw_tgt = cp["target_gltf"]
        safe_cam, safe_tgt, tgt_ground = clamp_camera_and_target(raw_cam, raw_tgt, sampler)

        tile_id = ag.get("tile_id") or tile_id_from_xz(safe_tgt[0], safe_tgt[2])
        ring = normalize_ring(ag.get("ring"), tile_id)
        elev = Z0_MSL + tgt_ground

        gh_cnt = ag.get("greenhouse_complexes", 0)
        bays = ag.get("vaulted_bays", 0)
        desc = (
            f"{ag['name_vi']} gồm {gh_cnt} cụm nhà kính ({bays} vòm mái) phát sáng đèn vàng ấm 2700K "
            f"về đêm tại ô {tile_id}."
        )
        register(
            make_entry(
                entry_id=ag["id"],
                name_vi=ag["name_vi"],
                name_en=translate_place_name_en(ag["name_vi"]),
                category="district",
                tile_id=tile_id,
                ring=ring,
                elev_msl_m=elev,
                description_vi=desc,
                camera_pos=safe_cam,
                target_pos=safe_tgt,
                extra_search_terms=["nha kinh", "den dem 2700k", cp.get("name", "")],
            ),
            raw_cam[1],
            "agri_landscapes",
        )

    # Chuẩn bị danh mục token để khử trùng lặp thông minh với camera_presets_dalat.json
    existing_index_meta = [
        (p["id"], core_name_tokens(p["name_vi"]), p["target_pos"], p["category"])
        for p in places
    ]

    # 8. Các góc nhìn địa danh độc lập từ camera_presets_dalat.json
    dedup_skipped = 0
    milestone_skipped = 0
    explicit_dup_ids = {
        "overview_xuan_huong",
        "tuyen_lam_truc_lam_peninsula",
        "caudat_1927_tea_factory",
        "thac_voi_chua_linh_an_nam_ban",
        "lienkhuong_international_airport_wild_sunflower_terminal",
    }

    for p in presets_list:
        pid = p["id"]
        raw_name = p.get("name_vi", "")
        if (
            pid.startswith("historic_")
            or pid.startswith("supreme_historic_")
            or "_milestone" in pid
            or "Kỷ Niệm" in raw_name
            or "Cán Mốc" in raw_name
            or "Cán mốc" in raw_name
        ):
            milestone_skipped += 1
            continue

        if pid in seen_ids or pid in explicit_dup_ids or p.get("landmark_id") in registered_lm_ids:
            dedup_skipped += 1
            continue

        raw_cam = p.get("position_gltf") or p.get("camera_pos_gltf")
        raw_tgt = p.get("target_gltf") or p.get("look_at_gltf")

        # Khử trùng vị trí camera với 15 chặng TOUR_WAYPOINTS
        if any(dist_xz(raw_cam, tpos) < 80.0 for tpos in tour_cam_positions):
            dedup_skipped += 1
            continue

        # Khử trùng tên + khoảng cách hợp lý với các địa danh đã thêm trước đó
        ptoks = core_name_tokens(raw_name)
        is_dup = False
        for _, etoks, etgt, _ in existing_index_meta:
            d_tgt = dist_xz(raw_tgt, etgt)
            if d_tgt < 150.0 and ptoks and etoks and len(ptoks & etoks) >= 2:
                is_dup = True
                break
            if d_tgt < 3500.0 and ptoks and etoks:
                inter = len(ptoks & etoks)
                jacc = inter / len(ptoks | etoks)
                if jacc >= 0.62 and inter >= 2:
                    is_dup = True
                    break
        if is_dup:
            dedup_skipped += 1
            continue

        raw_cat = (p.get("category") or "none").lower()
        if raw_cat == "lake_panorama":
            cat = "water"
        elif raw_cat in {
            "overview", "nature", "nature_resort", "heritage_highland",
            "mountain_peak", "waterfall_spiritual", "highland_wind_farm",
        }:
            cat = "landmark"
        else:
            cat = "district"

        safe_cam, safe_tgt, tgt_ground = clamp_camera_and_target(
            raw_cam, raw_tgt, sampler, is_water=(cat == "water")
        )
        tile_id = p.get("tile_id") or tile_id_from_xz(safe_tgt[0], safe_tgt[2])
        ring = ring_from_tile_id(tile_id)
        elev = Z0_MSL + tgt_ground

        display_vi = clean_display_name(raw_name)
        desc = p.get("description") or p.get("description_vi") or display_vi

        entry = make_entry(
            entry_id=pid,
            name_vi=display_vi,
            name_en=translate_place_name_en(display_vi),
            category=cat,
            tile_id=tile_id,
            ring=ring,
            elev_msl_m=elev,
            description_vi=desc,
            camera_pos=safe_cam,
            target_pos=safe_tgt,
            extra_search_terms=[raw_cat.replace("_", " ")],
        )
        register(entry, raw_cam[1], "camera_presets")
        existing_index_meta.append((pid, ptoks, safe_tgt, cat))

    # Sắp xếp gọn theo thứ tự ưu tiên category -> ring -> tên
    cat_order = {"tour": 0, "landmark": 1, "water": 2, "district": 3, "villa": 4}
    places.sort(key=lambda item: (cat_order.get(item["category"], 9), item["ring"], item["id"]))

    # Kiểm định độc lập toàn bộ đầu ra
    counts_by_cat = {c: 0 for c in VALID_CATEGORIES}
    counts_by_ring: dict[str, int] = {"0": 0, "1": 0, "2": 0, "3": 0}
    min_clearance = float("inf")
    required_keys = {
        "id", "name_vi", "name_en", "category", "tile_id", "ring",
        "elev_msl_m", "description_vi", "search_key", "camera_pos", "target_pos",
    }

    all_fields_ok = True
    for item in places:
        if not required_keys.issubset(item.keys()):
            all_fields_ok = False
        counts_by_cat[item["category"]] += 1
        rk = str(item["ring"])
        counts_by_ring[rk] = counts_by_ring.get(rk, 0) + 1
        cx, cy, cz = item["camera_pos"]
        clearance = cy - sampler.sample(cx, cz)
        if clearance < min_clearance:
            min_clearance = clearance

    report = {
        "shard_id": "shard_07",
        "task_id": "W5_T3_DATA_ATLAS_SEARCH_INDEX",
        "group_name": "Nhom 07 (W5_T3 Data - Chi muc tim kiem 260+ dia danh)",
        "generated_at_local": datetime.datetime.now(
            datetime.timezone(datetime.timedelta(hours=7))
        ).isoformat(),
        "overall_passed": bool(
            all_fields_ok
            and len(places) >= 250
            and len({p["id"] for p in places}) == len(places)
            and min_clearance >= 22.0
        ),
        "output_file": str(OUTPUT_INDEX_PATH),
        "total_places": len(places),
        "counts_by_category": counts_by_cat,
        "counts_by_ring": counts_by_ring,
        "source_breakdown": source_counts,
        "dedup_stats": {
            "milestones_filtered": milestone_skipped,
            "duplicates_skipped": dedup_skipped,
            "slot4_landmarks_replaced_by_ultra": len(ultra_list),
            "natural_wonders_merged_into_water": len(nw_list),
        },
        "terrain_clearance_checks": {
            "total_checked": len(places),
            "lifted_camera_count": lifted_cameras,
            "min_clearance_above_terrain_m": round(min_clearance, 3),
            "all_cameras_safe_above_22m": min_clearance >= 22.0,
        },
        "validation": {
            "all_required_fields_present": all_fields_ok,
            "unique_ids": len({p["id"] for p in places}) == len(places),
            "valid_categories": all(p["category"] in VALID_CATEGORIES for p in places),
            "min_250_places_met": len(places) >= 250,
        },
    }
    return places, report


def main() -> int:
    places, report = build_index()

    payload = {
        "schema_version": "1.0.0",
        "project": "DALAT_3D_SIMULATION",
        "task_id": "W5_T3_DATA_ATLAS_SEARCH_INDEX",
        "generated_at_local": report["generated_at_local"],
        "coordinate_origin": {
            "name": "Tam_Ho_Xuan_Huong_Da_Lat",
            "lat": LAT0,
            "lon": LON0,
            "elev_msl_m": Z0_MSL,
            "axes_gltf": "+X=East, +Y=Up (elev_msl - 1478.0), +Z=South",
        },
        "total_places": report["total_places"],
        "counts_by_category": report["counts_by_category"],
        "places": places,
    }

    OUTPUT_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_INDEX_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["overall_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
