#!/usr/bin/env python3
"""Bộ kiểm định 13 góc nhìn chuẩn vàng (12 Desktop + 1 Mobile) và đối chiếu 1-1 với Baseline 1417282."""

from __future__ import annotations

import json
import pathlib
import sys

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import qa_playwright_gate

RELEASE_PACK_DIR = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\OUTPUT\01_SAN_PHAM_TRUC_QUAN\DALAT_3D_RELEASE_PACK")
OUT_VIEWS_DIR = RELEASE_PACK_DIR / "01_GOLDEN_12_VIEWS"
BASELINE_DIR = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\OUTPUT\01_SAN_PHAM_TRUC_QUAN\dalat_24x7_qa\baseline")

GOLDEN_13_SHOTS = [
    # 6 góc trùng ID với Baseline để xuất 6 cặp 1-1 BEFORE/AFTER chuẩn xác
    *qa_playwright_gate.DEFAULT_BASELINE_SHOTS,
    # 7 góc kiến trúc biểu tượng, đường Ring 1, thung lũng nhà kính đêm & biệt thự Pháp
    {
        "id": "07_nha_tho_con_ga",
        "position": [-655.0, 92.0, 595.0],
        "target": [-830.0, 32.0, 459.0],
        "climate": "highland_noon",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "08_ga_da_lat",
        "position": [895.0, 74.0, -25.0],
        "target": [1061.0, 24.0, -176.0],
        "climate": "sunset_lake",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "09_truong_cdsp",
        "position": [635.0, 98.0, -405.0],
        "target": [823.0, 42.0, -579.0],
        "climate": "early_mist",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "10_tuyen_lam_truc_lam",
        "position": [-265.0, 125.0, 5040.0],
        "target": [-512.0, -50.0, 4716.0],
        "climate": "sunset_lake",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "11_greenhouse_valley_night",
        "position": [3700.0, 145.0, -1080.0],
        "target": [4380.0, 15.0, -1440.0],
        "climate": "mountain_night",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "12_thuy_ta_pedestrian_eye",
        "position": [-235.0, 13.0, 125.0],
        "target": [-355.0, 5.5, 74.5],
        "climate": "sunset_lake",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "13_tran_hung_dao_villas",
        "position": [720.0, 48.0, 625.0],
        "target": [830.5, 4.0, 518.0],
        "climate": "highland_noon",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
]


def main() -> int:
    OUT_VIEWS_DIR.mkdir(parents=True, exist_ok=True)
    report = qa_playwright_gate.run_visual_qa(
        tag="golden_12views",
        out_dir=OUT_VIEWS_DIR,
        shots=GOLDEN_13_SHOTS,
        compare_before_dir=BASELINE_DIR if BASELINE_DIR.exists() else None,
    )

    cs_path = pathlib.Path(report.get("contact_sheet", ""))
    target_cs = OUT_VIEWS_DIR / "contact_sheet_golden_12views.jpg"
    if cs_path.exists() and cs_path.resolve() != target_cs.resolve():
        import shutil
        shutil.copy2(cs_path, target_cs)

    summary = {
        "passed": report.get("passed"),
        "page_errors": len(report.get("page_errors", [])),
        "console_errors": len(report.get("console_errors", [])),
        "http_errors": len(report.get("http_errors", [])),
        "gl_errors": len(report.get("gl_errors", [])),
        "shots_count": len(report.get("shots", [])),
        "contact_sheet": str(target_cs),
        "fps_range": [
            min(s.get("fps_measured", 0) for s in report.get("shots", []) or [{"fps_measured": 0}]),
            max(s.get("fps_measured", 0) for s in report.get("shots", []) or [{"fps_measured": 0}]),
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0 if report.get("passed") else 2


if __name__ == "__main__":
    raise SystemExit(main())
