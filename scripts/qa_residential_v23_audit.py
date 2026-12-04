#!/usr/bin/env python3
"""
qa_residential_v23_audit.py — Script Kiểm Định Thị Giác Nâng Cấp Nhà Dân Đà Lạt (v2.3)
======================================================================================
Tạo danh sách 12 góc máy kiểm định (8 góc cận cảnh trung tâm Đà Lạt + 4 góc toàn cảnh cụm nhà
vùng ven thuộc `building_tiles`) và gọi `qa_playwright_gate.run_visual_qa(...)` để agent chính
chạy sau khi toàn bộ 19 shard hoàn tất.

Hệ tọa độ Three.js / glTF Y-Up:
  - X = x_m (Đông dương, Tây âm)
  - Y = y_three = elev_msl - 1478.0
  - Z = z_three = -y_north_m (Nam dương, Bắc âm)

Quy tắc cao độ đã kiểm chứng qua `TerrainSurfaceSampler` & kiểm tra tia nhìn (LOS):
  - Góc cận cảnh đường phố trung tâm: `position` cao hơn DEM tại điểm nhìn ~29–34m, `target` ở mặt đất / giữa tầng (+6.0..+10.0m).
  - Góc toàn cảnh cụm nhà vùng ven (`building_tiles`): `position` cao hơn DEM tại điểm nhìn >= 45m (+61..+92m) và nằm gọn trong bán kính LOD0 (3000m) của ô Tile mục tiêu.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import qa_playwright_gate

OUT_DIR = Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\qa_residential_v23")

SHOTS: list[dict[str, Any]] = [
    # ========================================================================
    # 1. CÁC GÓC CẬN CẢNH TRUNG TÂM ĐÀ LẠT (8 GÓC)
    # ========================================================================
    {
        "id": "01_cho_dalat_hoa_binh_day",
        "title_vi": "Chợ Đà Lạt & Khu Hòa Bình (Ban ngày)",
        "tile_id": "T_E00_N00",
        "position": [-745.0, 28.8, -35.0],
        "target": [-876.2, 8.3, -135.0],
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "02_cho_hoa_binh_sunset",
        "title_vi": "Dãy Shophouse Khu Hòa Bình & Chợ Đà Lạt (Hoàng hôn)",
        "tile_id": "T_E00_N00",
        "position": [-1010.0, 50.2, -235.0],
        "target": [-835.0, 14.5, -175.0],
        "climate": "sunset_lake",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "03_nha_tho_con_ga_slopes_day",
        "title_vi": "Nhà thờ Con Gà & Phố dốc Trần Phú (Ban ngày)",
        "tile_id": "T_E00_N00",
        "position": [-715.0, 42.6, 495.0],
        "target": [-841.8, 21.3, 405.1],
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "04_pho_doc_phan_dinh_phung_6styles",
        "title_vi": "Phố dốc Phan Đình Phùng / Hai Bà Trưng (6 phong cách mặt đứng)",
        "tile_id": "T_W01_N00",
        "position": [-1040.0, 51.5, -610.0],
        "target": [-1160.0, 4.2, -735.0],
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "05_tran_hung_dao_villas_day",
        "title_vi": "Khu Biệt thự Pháp & Dân cư Trần Hưng Đạo (Ban ngày)",
        "tile_id": "T_E00_N00",
        "position": [1010.0, 39.6, 390.0],
        "target": [860.0, -5.7, 495.0],
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "06_quang_trung_shophouse_sunset",
        "title_vi": "Cụm Nhà phố & Biệt thự Đường Quang Trung (Hoàng hôn)",
        "tile_id": "T_E01_N00",
        "position": [1045.0, 66.4, 205.0],
        "target": [1185.0, 38.8, 245.0],
        "climate": "sunset_lake",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "07_hoa_binh_night_emissive",
        "title_vi": "Đêm Phố Núi Khu Hòa Bình — Kiểm tra Emissive Cửa sổ & Shopfront",
        "tile_id": "T_E00_N00",
        "position": [-705.0, 56.9, -355.0],
        "target": [-820.0, 23.3, -270.0],
        "climate": "mountain_night",
        "solar_hour": 20.0,
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "08_pho_doc_night_emissive",
        "title_vi": "Đêm Phố Núi Phố dốc Phan Đình Phùng — Kiểm tra Emissive 6 Phong cách",
        "tile_id": "T_W01_N00",
        "position": [-1055.0, 34.0, -860.0],
        "target": [-1180.0, 4.2, -775.0],
        "climate": "mountain_night",
        "solar_hour": 20.0,
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    # ========================================================================
    # 2. CÁC GÓC TOÀN CẢNH CỤM NHÀ VÙNG VEN THUỘC building_tiles (4 GÓC)
    # ========================================================================
    {
        "id": "09_lac_duong_T_E00_N04",
        "title_vi": "Cụm dân cư Thị trấn Lạc Dương (building_tiles T_E00_N04)",
        "tile_id": "T_E00_N04",
        "position": [305.5, 114.4, -7743.8],
        "target": [215.5, 71.9, -7587.9],
        "climate": "early_mist",
        "fog_pct": 45,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "10_cau_dat_T_E05_S02",
        "title_vi": "Cụm dân cư Cao nguyên Cầu Đất (building_tiles T_E05_S02)",
        "tile_id": "T_E05_S02",
        "position": [9096.1, 36.8, 4338.4],
        "target": [9278.0, -5.7, 4443.4],
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "11_ta_nung_nam_ban_T_W04_N01",
        "title_vi": "Cụm dân cư Triền đồi Tà Nung – Nam Ban (building_tiles T_W04_N01)",
        "tile_id": "T_W04_N01",
        "position": [-8088.1, -9.1, -1876.2],
        "target": [-7939.6, -51.6, -2024.7],
        "climate": "sunset_lake",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "12_duc_trong_T_E00_S06",
        "title_vi": "Cụm dân cư Cửa ngõ Đức Trọng – Liên Khương (building_tiles T_E00_S06)",
        "tile_id": "T_E00_S06",
        "position": [-300.0, -283.0, 12485.9],
        "target": [-195.0, -325.5, 12304.1],
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
]


def run_audit(out_dir: Path = OUT_DIR) -> dict[str, Any]:
    """Chạy kiểm định thị giác Playwright cho toàn bộ 12 góc máy nhà dân Đà Lạt v2.3."""
    return qa_playwright_gate.run_visual_qa(
        tag="qa_residential_v23",
        out_dir=out_dir,
        shots=SHOTS,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Kiểm định thị giác nâng cấp nhà dân Đà Lạt v2.3")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ in cấu hình SHOTS không mở Playwright")
    parser.add_argument("--out-dir", default=str(OUT_DIR), help="Thư mục lưu ảnh và báo cáo QA")
    args = parser.parse_args()

    if args.dry_run:
        payload = {
            "tag": "qa_residential_v23",
            "out_dir": str(Path(args.out_dir)),
            "shots_count": len(SHOTS),
            "shots": SHOTS,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    summary = run_audit(Path(args.out_dir))
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary.get("passed", False) else 1


if __name__ == "__main__":
    raise SystemExit(main())
