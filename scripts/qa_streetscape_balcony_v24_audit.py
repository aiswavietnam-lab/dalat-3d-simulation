#!/usr/bin/env python3
"""
qa_streetscape_balcony_v24_audit.py — Script Kiểm Định Thị Giác Đường Phố & Ban Công Đà Lạt 3D (v2.4)
====================================================================================================
Thiết kế 12 góc máy cận cảnh & cửa ngõ kiểm định sâu v2.4 bằng `dalat_v24_shared.ScopedTerrainSampler`,
tuân thủ chuẩn API `qa_playwright_gate.run_visual_qa(tag="qa_streetscape_balcony_v24", out_dir=OUT_DIR, shots=SHOTS)`.

Hệ tọa độ Three.js / glTF Y-Up:
  - X = x_m (Đông dương, Tây âm)
  - Y = y_three = elev_msl - 1478.0
  - Z = z_three = -y_north_m (Nam dương, Bắc âm)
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

import dalat_v24_shared as v24
import qa_playwright_gate

TAG = "qa_streetscape_balcony_v24"
OUT_DIR = Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\qa_streetscape_balcony_v24")
MIN_DEM_CLEARANCE_M = 4.0

# Danh sách đặc tả 12 góc máy (tọa độ X/Z thực địa + độ cao tương đối theo mặt DEM)
_SHOT_SPECS: list[dict[str, Any]] = [
    {
        "id": "01_hoa_binh_cho_balcony_day",
        "title_vi": "Chợ Đà Lạt & Khu Hòa Bình — 4 kiểu lan can, bồn hoa 2 lớp, vỉa hè & đèn tín hiệu (Ban ngày)",
        "tile_id": "T_E00_N00",
        "pos_xz": (-765.0, 26.0),
        "pos_offset_y": 14.0,
        "tgt_xz": (-845.0, -58.0),
        "tgt_offset_y": 6.5,
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "02_tran_phu_con_ga_crosswalk_day",
        "title_vi": "Phố Trần Phú / Nhà thờ Con Gà — Vạch ngựa vằn 2 đầu, bó vỉa đỏ-trắng, biển báo & ban công (Ban ngày)",
        "tile_id": "T_E00_N00",
        "pos_xz": (-714.0, 392.0),
        "pos_offset_y": 13.5,
        "tgt_xz": (-782.0, 418.0),
        "tgt_offset_y": 4.5,
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "03_phan_dinh_phung_street_trees",
        "title_vi": "Phố dốc Phan Đình Phùng / Hai Bà Trưng — Hàng cây, bồn cây, 6 phong cách & công-xôn ban công (Ban ngày)",
        "tile_id": "T_W01_N00",
        "pos_xz": (-1140.0, -520.0),
        "pos_offset_y": 12.5,
        "tgt_xz": (-1106.0, -640.0),
        "tgt_offset_y": 4.5,
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "04_tran_quoc_toan_ven_ho_day",
        "title_vi": "Đường Trần Quốc Toản ven Hồ Xuân Hương — Phượng tím, ghế công viên, bollard & vỉa hè lát đá (Ban ngày)",
        "tile_id": "T_E00_N00",
        "pos_xz": (-555.0, -182.0),
        "pos_offset_y": 10.5,
        "tgt_xz": (-485.0, -172.0),
        "tgt_offset_y": 3.0,
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "05_tran_hung_dao_french_villas",
        "title_vi": "Trục Biệt Thự Pháp Trần Hưng Đạo — Cận tay vịn 3D, chậu hoa ban công sắt rèn & đường 3D (Ban ngày)",
        "tile_id": "T_E00_N00",
        "pos_xz": (815.0, 422.0),
        "pos_offset_y": 11.5,
        "tgt_xz": (851.5, 461.2),
        "tgt_offset_y": 4.5,
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "06_quang_trung_balcony_sunset",
        "title_vi": "Phố Quang Trung — Nắng xiên hoàng hôn trên ban công gỗ/kính, giàn lam Pergola & cây vỉa hè",
        "tile_id": "T_E01_N00",
        "pos_xz": (1372.0, -658.0),
        "pos_offset_y": 13.5,
        "tgt_xz": (1414.0, -622.0),
        "tgt_offset_y": 8.0,
        "climate": "sunset_lake",
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "07_hoa_binh_traffic_signals_night",
        "title_vi": "Ngã ba Khu Hòa Bình / Trần Quốc Toản (Đêm) — Đèn tín hiệu sáng rõ, đèn đường & cửa sổ ấm",
        "tile_id": "T_E00_N00",
        "pos_xz": (-602.0, -242.0),
        "pos_offset_y": 11.5,
        "tgt_xz": (-534.0, -212.0),
        "tgt_offset_y": 4.5,
        "climate": "mountain_night",
        "solar_hour": 20.0,
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "08_nga_5_dai_hoc_night",
        "title_vi": "Ngã 5 Đại Học (Đêm) — Vạch kẻ đường, nút giao 5 nhánh, biển báo, đèn đường & lan can nhà phố",
        "tile_id": "T_E00_N01",
        "pos_xz": (-248.0, -1518.0),
        "pos_offset_y": 17.5,
        "tgt_xz": (-308.0, -1558.0),
        "tgt_offset_y": 4.0,
        "climate": "mountain_night",
        "solar_hour": 20.0,
        "fog_pct": 100,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "09_lac_duong_gateway_T_E00_N04",
        "title_vi": "Cửa ngõ Lạc Dương (T_E00_N04) — Toàn cảnh xiên +42m đường mới & cụm nhà dân nâng cấp ban công",
        "tile_id": "T_E00_N04",
        "pos_xz": (-665.0, -8640.0),
        "pos_offset_y": 42.0,
        "tgt_xz": (-790.0, -8740.0),
        "tgt_offset_y": 4.0,
        "climate": "highland_noon",
        "fog_pct": 85,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "10_ta_nung_gateway_T_W04_N01",
        "title_vi": "Cửa ngõ đèo Tà Nung (T_W04_N01) — Đường đèo mới, taluy dốc & cụm nhà vườn",
        "tile_id": "T_W04_N01",
        "pos_xz": (-7055.0, -2475.0),
        "pos_offset_y": 42.0,
        "tgt_xz": (-7185.0, -2587.0),
        "tgt_offset_y": 4.0,
        "climate": "sunset_lake",
        "fog_pct": 75,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "11_trai_mat_cau_dat_T_E05_S03",
        "title_vi": "Cửa ngõ Trại Mát – Cầu Đất (T_E05_S03) — Đường mới, nhà kính & nhà dân vùng ven",
        "tile_id": "T_E05_S03",
        "pos_xz": (9890.0, 6480.0),
        "pos_offset_y": 42.0,
        "tgt_xz": (9768.0, 6596.0),
        "tgt_offset_y": 4.0,
        "climate": "highland_noon",
        "fog_pct": 85,
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "12_mobile_cho_dalat_streetscape",
        "title_vi": "Giả lập Mobile (390x844) Khu Hòa Bình — Kiểm tra UI/Touch Pad & FPS màn hình dọc",
        "tile_id": "T_E00_N00",
        "pos_xz": (-818.0, -185.0),
        "pos_offset_y": 14.0,
        "tgt_xz": (-912.0, -230.0),
        "tgt_offset_y": 6.5,
        "climate": "highland_noon",
        "fog_pct": 100,
        "quality": "balanced",
        "width": 390,
        "height": 844,
    },
]


def _create_scoped_sampler() -> v24.ScopedTerrainSampler:
    """Khởi tạo bộ lấy mẫu DEM cục bộ chỉ nạp đúng 7 ô tile mục tiêu."""
    tile_ids = sorted({str(spec["tile_id"]) for spec in _SHOT_SPECS})
    return v24.ScopedTerrainSampler(tile_ids=tile_ids, pad_rings=0)


def build_shots(sampler: v24.ScopedTerrainSampler | None = None) -> list[dict[str, Any]]:
    """Tính chính xác cao độ `y` tại `position` và `target` dựa trên bề mặt DEM thực tế."""
    active_sampler = sampler or _create_scoped_sampler()
    shots: list[dict[str, Any]] = []
    for spec in _SHOT_SPECS:
        px, pz = float(spec["pos_xz"][0]), float(spec["pos_xz"][1])
        tx, tz = float(spec["tgt_xz"][0]), float(spec["tgt_xz"][1])
        dem_pos = active_sampler.sample(px, pz)
        dem_tgt = active_sampler.sample(tx, tz)

        shot: dict[str, Any] = {
            "id": spec["id"],
            "title_vi": spec["title_vi"],
            "tile_id": spec["tile_id"],
            "position": [px, round(dem_pos + float(spec["pos_offset_y"]), 2), pz],
            "target": [tx, round(dem_tgt + float(spec["tgt_offset_y"]), 2), tz],
            "climate": spec["climate"],
            "fog_pct": spec["fog_pct"],
            "quality": spec["quality"],
            "width": spec["width"],
            "height": spec["height"],
        }
        if "solar_hour" in spec:
            shot["solar_hour"] = spec["solar_hour"]
        shots.append(shot)
    return shots


def validate_shots_with_dem(
    shots: list[dict[str, Any]],
    sampler: v24.ScopedTerrainSampler | None = None,
) -> tuple[bool, list[dict[str, Any]]]:
    """
    Xác minh mọi góc máy có `position.y > sampler.sample(px, pz) + 4.0` và tia nhìn không chạm địa hình.
    """
    active_sampler = sampler or _create_scoped_sampler()
    checks: list[dict[str, Any]] = []
    all_ok = True

    for shot in shots:
        px, py, pz = (float(v) for v in shot["position"])
        tx, ty, tz = (float(v) for v in shot["target"])
        dem_pos = active_sampler.sample(px, pz)
        dem_tgt = active_sampler.sample(tx, tz)
        clearance = py - dem_pos

        min_los = float("inf")
        steps = 24
        for step in range(1, steps):
            frac = step / float(steps)
            lx = px + (tx - px) * frac
            ly = py + (ty - py) * frac
            lz = pz + (tz - pz) * frac
            min_los = min(min_los, ly - active_sampler.sample(lx, lz))

        passed = (clearance > MIN_DEM_CLEARANCE_M) and (min_los > 0.5)
        if not passed:
            all_ok = False

        checks.append(
            {
                "id": shot["id"],
                "tile_id": shot["tile_id"],
                "dem_pos_y": round(dem_pos, 2),
                "dem_tgt_y": round(dem_tgt, 2),
                "clearance_m": round(clearance, 2),
                "los_min_clearance_m": round(min_los, 2),
                "passed": passed,
            }
        )
    return all_ok, checks


_DEFAULT_SAMPLER = _create_scoped_sampler()
SHOTS: list[dict[str, Any]] = build_shots(_DEFAULT_SAMPLER)


def run_audit(out_dir: Path = OUT_DIR) -> dict[str, Any]:
    """Chạy kiểm định thị giác Playwright cho toàn bộ 12 góc máy đường phố & ban công Đà Lạt v2.4."""
    dem_ok, checks = validate_shots_with_dem(SHOTS, _DEFAULT_SAMPLER)
    if not dem_ok:
        failed = [c for c in checks if not c["passed"]]
        raise ValueError(f"Phát hiện góc máy có cao độ dưới ngưỡng DEM +4.0m: {failed}")
    return qa_playwright_gate.run_visual_qa(
        tag=TAG,
        out_dir=out_dir,
        shots=SHOTS,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Kiểm định thị giác đường phố & ban công Đà Lạt 3D v2.4")
    parser.add_argument("--dry-run", action="store_true", help="Kiểm tra DEM và in cấu hình 12 góc máy, không mở Playwright")
    parser.add_argument("--out-dir", default=str(OUT_DIR), help="Thư mục lưu ảnh và báo cáo QA")
    args = parser.parse_args()

    if args.dry_run:
        dem_ok, checks = validate_shots_with_dem(SHOTS, _DEFAULT_SAMPLER)
        payload = {
            "tag": TAG,
            "out_dir": str(Path(args.out_dir)),
            "shots_count": len(SHOTS),
            "dem_validation_passed": dem_ok,
            "min_clearance_threshold_m": MIN_DEM_CLEARANCE_M,
            "dem_checks": checks,
            "shots": SHOTS,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0 if dem_ok else 1

    summary = run_audit(Path(args.out_dir))
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary.get("passed", False) else 1


if __name__ == "__main__":
    raise SystemExit(main())
