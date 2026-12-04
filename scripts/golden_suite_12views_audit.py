#!/usr/bin/env python3
"""Bộ kiểm định 16 góc nhìn chuẩn vàng (15 Desktop + 1 Mobile) + smoke UI Atlas (Ctrl+K, Cinema, Mobile Bottom Sheet) và đối chiếu 1-1 với Baseline 1417282."""

from __future__ import annotations

import io
import json
import os
import pathlib
import shutil
import sys
import threading
from typing import Any

from PIL import Image

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import qa_playwright_gate

RELEASE_PACK_DIR = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\OUTPUT\01_SAN_PHAM_TRUC_QUAN\DALAT_3D_RELEASE_PACK")
OUT_VIEWS_DIR = RELEASE_PACK_DIR / "01_GOLDEN_12_VIEWS"
BASELINE_DIR = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\OUTPUT\01_SAN_PHAM_TRUC_QUAN\dalat_24x7_qa\baseline")

GOLDEN_16_SHOTS = [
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
    # 3 góc kiểm định thủy văn & thác nước mới (v2.1)
    {
        "id": "14_thac_datanla_waterfall",
        "position": [395.0, -42.0, 4285.0],
        "target": [497.0, -88.0, 4160.0],
        "climate": "highland_noon",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "15_ho_tuyen_lam_islands",
        "position": [-1214.3, 68.0, 4648.9],
        "target": [-1764.3, -98.5, 4028.9],
        "climate": "highland_noon",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
    {
        "id": "16_thac_cam_ly_gorge",
        "position": [-3145.0, 44.0, -865.0],
        "target": [-3222.0, 18.0, -912.0],
        "climate": "early_mist",
        "quality": "ultra",
        "width": 1440,
        "height": 900,
    },
]

# Alias tương thích ngược nếu script ngoài có tham chiếu tên cũ
GOLDEN_13_SHOTS = GOLDEN_16_SHOTS


def _close_server_safe(srv: Any, timeout: float = 1.5) -> None:
    """Đóng máy chủ HTTP cục bộ không bị treo shutdown trên Windows."""
    t = threading.Thread(target=srv.shutdown, daemon=True)
    t.start()
    t.join(timeout=timeout)
    try:
        srv.server_close()
    except Exception:
        pass


def _wait_streamer_idle(page: Any, timeout_ms: int = 20000) -> None:
    try:
        page.wait_for_function(
            """() => {
                const s = window.dalatEngine && window.dalatEngine.streamer;
                if (!s) return true;
                const active = s._activeStreams || 0;
                const q = (s._streamQueue && s._streamQueue.length) || 0;
                return active === 0 && q === 0;
            }""",
            timeout=timeout_ms,
        )
    except Exception:
        pass


def run_atlas_ui_smoke_and_captures(out_dir: pathlib.Path) -> dict[str, Any]:
    """Kiểm định tương tác UI Atlas (Ctrl+K tìm địa danh, Cinema Mode, Mobile Bottom Sheet) và chụp 2 ảnh kiểm chứng Q95 4:4:4."""
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    srv, port = qa_playwright_gate.start_static_server(qa_playwright_gate.ROOT)
    base_url = f"http://127.0.0.1:{port}/index.html"

    page_errors: list[str] = []
    console_errors: list[str] = []
    http_errors: list[dict[str, Any]] = []
    smoke_errors: list[str] = []

    shot_17_path = out_dir / "17_atlas_ctrl_k_desktop.jpg"
    shot_18_path = out_dir / "18_mobile_bottom_sheet.jpg"

    result: dict[str, Any] = {
        "passed": False,
        "ctrl_k_opened": False,
        "search_query": "nha tho con ga",
        "search_results_count": 0,
        "enter_closed_modal": False,
        "enter_camera_flew": False,
        "enter_flight_detail": {},
        "cinema_mode_toggle_ok": False,
        "cinema_state": {},
        "mobile_bottom_sheet_opened": False,
        "captures": {
            "desktop_ctrl_k": str(shot_17_path),
            "mobile_bottom_sheet": str(shot_18_path),
        },
        "page_errors": page_errors,
        "console_errors": console_errors,
        "http_errors": http_errors,
        "smoke_errors": smoke_errors,
    }

    def attach_listeners(page: Any, scope: str) -> None:
        def on_pageerror(err: Any) -> None:
            page_errors.append(f"[{scope}] {err}")

        def on_console(msg: Any) -> None:
            if msg.type == "error":
                console_errors.append(f"[{scope}] {msg.text}")

        def on_response(resp: Any) -> None:
            if resp.status >= 400 and resp.url.startswith(f"http://127.0.0.1:{port}"):
                http_errors.append({"scope": scope, "status": resp.status, "url": resp.url})

        page.on("pageerror", on_pageerror)
        page.on("console", on_console)
        page.on("response", on_response)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=qa_playwright_gate.CHROME_PATH,
                headless=True,
                args=[
                    "--headless=new",
                    "--window-position=-32000,-32000",
                    "--use-angle=d3d11",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                    "--no-sandbox",
                    "--disable-gpu-sandbox",
                ],
            )
            try:
                # 1. Desktop 1440x900: Ctrl+K Atlas Search + Enter bay + Cinema Mode
                desktop_ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
                page = desktop_ctx.new_page()
                attach_listeners(page, "atlas_desktop_1440x900")
                try:
                    page.goto(base_url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_function(
                        "() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)",
                        timeout=45000,
                    )
                    _wait_streamer_idle(page, timeout_ms=20000)
                    page.wait_for_timeout(800)

                    # Mở tìm kiếm nhanh bằng Ctrl+K
                    page.keyboard.press("Control+k")
                    page.wait_for_selector("#atlas-search-modal", state="visible", timeout=6000)
                    result["ctrl_k_opened"] = True

                    # Gõ "nha tho con ga" vào #atlas-search-input và kiểm tra kết quả > 0
                    search_input = page.locator("#atlas-search-input")
                    search_input.wait_for(state="visible", timeout=5000)
                    search_input.fill("")
                    search_input.type("nha tho con ga", delay=20)
                    page.wait_for_function(
                        """() => {
                            const el = document.querySelector('#atlas-search-results');
                            return Boolean(el && el.children.length > 0);
                        }""",
                        timeout=6000,
                    )
                    res_count = int(
                        page.eval_on_selector("#atlas-search-results", "el => el.children.length")
                    )
                    result["search_results_count"] = res_count
                    page.wait_for_timeout(250)

                    png_17 = page.screenshot(type="png")
                    im_17 = Image.open(io.BytesIO(png_17)).convert("RGB")
                    qa_playwright_gate.save_jpg_444(im_17, shot_17_path, quality=95)

                    # Nhấn Enter để đóng modal & kích hoạt bay camera tới địa danh
                    cam_before = page.evaluate(
                        "() => window.dalatEngine && window.dalatEngine.camera ? window.dalatEngine.camera.position.toArray() : null"
                    )
                    search_input.press("Enter")
                    page.wait_for_selector("#atlas-search-modal", state="hidden", timeout=5000)
                    result["enter_closed_modal"] = True
                    page.wait_for_timeout(450)
                    fly_detail = page.evaluate(
                        """(before) => {
                            const eng = window.dalatEngine;
                            if (!eng || !eng.camera) return { moved: false, has_flight: false, distance_m: 0 };
                            const cur = eng.camera.position.toArray();
                            let dist = 0;
                            if (Array.isArray(before) && before.length === 3) {
                                dist = Math.hypot(cur[0] - before[0], cur[1] - before[1], cur[2] - before[2]);
                            }
                            return {
                                moved: dist > 0.01,
                                has_flight: Boolean(eng.flightAnim),
                                distance_m: Math.round(dist * 100) / 100,
                            };
                        }""",
                        cam_before,
                    )
                    result["enter_flight_detail"] = fly_detail
                    result["enter_camera_flew"] = bool(fly_detail.get("moved") or fly_detail.get("has_flight"))

                    # Kiểm tra bật/tắt Cinema Mode qua #cinema-mode-btn
                    def read_cinema_state() -> dict[str, Any]:
                        return page.evaluate(
                            """() => {
                                const onBody = document.body.classList.contains('cinema-mode');
                                const onRoot = document.documentElement.classList.contains('cinema-mode');
                                const anyEl = document.querySelector('.cinema-mode');
                                return {
                                    active: onBody || onRoot || Boolean(anyEl),
                                    on_body: onBody,
                                    on_root: onRoot,
                                    matched_tag: anyEl ? anyEl.tagName.toLowerCase() : null,
                                };
                            }"""
                        )

                    cinema_btn = page.locator("#cinema-mode-btn")
                    cinema_btn.wait_for(state="visible", timeout=5000)
                    before_cinema = read_cinema_state()
                    cinema_btn.click(timeout=5000)
                    page.wait_for_timeout(250)
                    on_cinema = read_cinema_state()
                    exit_cinema_btn = page.locator("#exit-cinema-btn")
                    exit_cinema_btn.wait_for(state="visible", timeout=5000)
                    exit_cinema_btn.click(timeout=5000)
                    page.wait_for_timeout(250)
                    off_cinema = read_cinema_state()
                    result["cinema_state"] = {
                        "before": before_cinema,
                        "after_on": on_cinema,
                        "after_off": off_cinema,
                    }
                    result["cinema_mode_toggle_ok"] = bool(
                        (not before_cinema["active"])
                        and on_cinema["active"]
                        and (not off_cinema["active"])
                    )
                except Exception as exc:
                    smoke_errors.append(f"[atlas_desktop_1440x900] {exc}")
                finally:
                    desktop_ctx.close()

                # 2. Mobile 390x844: click #toggle-panel-btn mở Bottom Sheet #control-panel
                mobile_ctx = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    device_scale_factor=2,
                    is_mobile=True,
                    has_touch=True,
                )
                mob_page = mobile_ctx.new_page()
                attach_listeners(mob_page, "atlas_mobile_390x844")
                try:
                    mob_page.goto(base_url, wait_until="domcontentloaded", timeout=30000)
                    mob_page.wait_for_function(
                        "() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)",
                        timeout=45000,
                    )
                    _wait_streamer_idle(mob_page, timeout_ms=20000)
                    mob_page.wait_for_timeout(900)

                    toggle_btn = mob_page.locator("#toggle-panel-btn")
                    toggle_btn.wait_for(state="visible", timeout=5000)
                    toggle_btn.click(timeout=5000)
                    mob_page.wait_for_function(
                        """() => {
                            const p = document.getElementById('control-panel');
                            if (!p) return false;
                            const cs = getComputedStyle(p);
                            return !p.classList.contains('collapsed')
                                && cs.display !== 'none'
                                && parseFloat(cs.opacity || '1') > 0.5;
                        }""",
                        timeout=5000,
                    )
                    mob_page.wait_for_timeout(400)
                    result["mobile_bottom_sheet_opened"] = True

                    png_18 = mob_page.screenshot(type="png")
                    im_18 = Image.open(io.BytesIO(png_18)).convert("RGB")
                    qa_playwright_gate.save_jpg_444(im_18, shot_18_path, quality=95)
                except Exception as exc:
                    smoke_errors.append(f"[atlas_mobile_390x844] {exc}")
                finally:
                    mobile_ctx.close()
            finally:
                browser.close()
    finally:
        _close_server_safe(srv)

    shots_ok = (
        shot_17_path.exists()
        and shot_17_path.stat().st_size > 0
        and shot_18_path.exists()
        and shot_18_path.stat().st_size > 0
    )
    result["passed"] = bool(
        result["ctrl_k_opened"]
        and result["search_results_count"] > 0
        and result["enter_closed_modal"]
        and result["cinema_mode_toggle_ok"]
        and result["mobile_bottom_sheet_opened"]
        and shots_ok
        and len(page_errors) == 0
        and len(console_errors) == 0
        and len(http_errors) == 0
        and len(smoke_errors) == 0
    )
    return result


def main() -> int:
    OUT_VIEWS_DIR.mkdir(parents=True, exist_ok=True)
    report = qa_playwright_gate.run_visual_qa(
        tag="golden_12views",
        out_dir=OUT_VIEWS_DIR,
        shots=GOLDEN_16_SHOTS,
        compare_before_dir=BASELINE_DIR if BASELINE_DIR.exists() else None,
    )

    cs_path = pathlib.Path(report.get("contact_sheet", ""))
    target_cs = OUT_VIEWS_DIR / "contact_sheet_golden_12views.jpg"
    if cs_path.exists() and cs_path.resolve() != target_cs.resolve():
        shutil.copy2(cs_path, target_cs)

    atlas_ui_qa = run_atlas_ui_smoke_and_captures(OUT_VIEWS_DIR)
    report["visual_qa_passed"] = bool(report.get("passed"))
    report["atlas_ui_qa"] = atlas_ui_qa
    report["passed"] = bool(report.get("visual_qa_passed")) and bool(atlas_ui_qa.get("passed"))

    report_path = OUT_VIEWS_DIR / "qa_report_golden_12views.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    summary = {
        "passed": report.get("passed"),
        "visual_qa_passed": report.get("visual_qa_passed"),
        "atlas_ui_qa_passed": atlas_ui_qa.get("passed"),
        "page_errors": len(report.get("page_errors", [])) + len(atlas_ui_qa.get("page_errors", [])),
        "console_errors": len(report.get("console_errors", [])) + len(atlas_ui_qa.get("console_errors", [])),
        "http_errors": len(report.get("http_errors", [])) + len(atlas_ui_qa.get("http_errors", [])),
        "gl_errors": len(report.get("gl_errors", [])),
        "shots_count": len(report.get("shots", [])),
        "atlas_search_results": atlas_ui_qa.get("search_results_count", 0),
        "cinema_mode_toggle_ok": atlas_ui_qa.get("cinema_mode_toggle_ok", False),
        "mobile_bottom_sheet_opened": atlas_ui_qa.get("mobile_bottom_sheet_opened", False),
        "contact_sheet": str(target_cs),
        "report_json": str(report_path),
        "fps_range": [
            min(s.get("fps_measured", 0) for s in report.get("shots", []) or [{"fps_measured": 0}]),
            max(s.get("fps_measured", 0) for s in report.get("shots", []) or [{"fps_measured": 0}]),
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0 if report.get("passed") else 2


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
