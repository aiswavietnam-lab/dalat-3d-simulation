#!/usr/bin/env python3
"""
qa_v28_full_audit.py — Kiểm định Kép Toàn diện v2.8 (UI Desktop/Mobile + 3D Modelfix/GFX + Hero Landmarks)
===========================================================================================================
1. Kiểm tra UI Desktop (1440x900 & 1280x720):
   - Đo bounding box .hud-brand & .top-quick-bar: overlap = 0 px, nút không cắt chữ, #cinema-mode-btn hiển thị.
   - Test #minimap-collapse-btn, #quick-help-btn / #quick-help-popover, #control-panel & #atlas-search-modal không tràn.
   - Chụp ui_01_desktop_1440x900.jpg & ui_02_desktop_1280x720.jpg.
2. Kiểm tra UI Mobile (375x812 & 390x844):
   - scrollWidth <= innerWidth, dock đáy 1 hàng (height <= 70px), header <= 60px, Minimap tự ẩn.
   - Chụp ui_03_mobile_375x812.jpg, ui_04_mobile_390x844.jpg, ui_05_mobile_375_sheet.jpg.
3. Kiểm tra 3D & Đồ họa v2.8 (FPS >= 50, 0 pageerror, 0 console error, 0 HTTP >= 400, 0 WebGL error, _rtAllocCount delta = 0):
   - 2 biệt thự Pháp v2.7 (fv_ysn9e_09, fv_dd3_06) dùng gltf_position + ScopedTerrainSampler + ~45m.
   - Thác Cam Ly & Thác Datanla mới dựng tự nhiên.
   - Hồ Xuân Hương (góc thấp Trần Quốc Toản sạch bóng mờ trắng + góc cao Water V7 hết sọc moiré).
   - Đêm phố núi (mountain_night 20:00) tại Ngã 5 Đại Học & Hòa Bình.
   - Đồi Robin tc_02 & Samten Hills (ultra_lm_48).
   - 4 công trình Hero mới v2.8 (ultra_lm_43, ultra_lm_45, ultra_lm_52, ultra_lm_108).
4. Ghép 3 Contact Sheet Q95 4:4:4 (<= 2400px) & chép sang thư mục review của Coordinator và Worker.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import pathlib
import shutil
import sys
import threading
from typing import Any

from PIL import Image, ImageDraw

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24
import qa_playwright_gate

ROOT = qa_playwright_gate.ROOT
OUT_DIR = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\qa_v28_audit")
COORD_REVIEW_DIR = pathlib.Path(r"C:\Users\Admin\.gemini\antigravity\brain\b2693af0-e57c-4165-8e06-00ceb03f791e\review")
WORKER_REVIEW_DIR = pathlib.Path(r"C:\Users\Admin\.gemini\antigravity\brain\d4c2739b-9df5-4492-865b-dd3a236179f2\review")

CHROME_GPU_ARGS = [
    "--headless=new",
    "--use-angle=d3d11",
    "--enable-webgl",
    "--ignore-gpu-blocklist",
    "--no-sandbox",
    "--disable-gpu-sandbox",
    "--window-position=-32000,-32000",
]


def _close_server_safe(srv: Any, timeout: float = 1.5) -> None:
    t = threading.Thread(target=srv.shutdown, daemon=True)
    t.start()
    t.join(timeout=timeout)
    try:
        srv.server_close()
    except Exception:
        pass


def _wait_ready_all(page: Any, timeout_ms: int = 35000) -> None:
    page.wait_for_function(
        """() => {
            const eng = window.dalatEngine;
            if (!eng || !eng._coreReady) return false;
            const s = eng.streamer;
            if (s) {
                if (typeof s.flushPendingCommits === 'function') s.flushPendingCommits(Infinity, 999);
                const active = s._activeStreams || 0;
                const q = (s._streamQueue && s._streamQueue.length) || 0;
                const pc = (s._pendingCommits && s._pendingCommits.length) || 0;
                if (active > 0 || q > 0 || pc > 0) return false;
            }
            const ts = eng.trafficStreamer;
            if (ts && ts._streetTreesTargetCount > 0 && ts._streetTreesReadyCount < ts._streetTreesTargetCount) {
                return false;
            }
            return true;
        }""",
        timeout=timeout_ms,
    )


def _measure_perf(page: Any) -> dict[str, Any]:
    return page.evaluate(
        """() => new Promise((resolve) => {
            const eng = window.dalatEngine;
            const info = eng && eng.renderer ? eng.renderer.info : null;
            const gl = eng && eng.renderer ? eng.renderer.getContext() : null;
            let frames = 0;
            const t0 = performance.now();
            function step() {
                frames++;
                const dt = performance.now() - t0;
                if (dt >= 850) {
                    const fps = Math.round((frames * 1000) / dt);
                    const rt = eng && eng.realtime ? eng.realtime : null;
                    resolve({
                        fps_measured: fps,
                        fps_hud: rt ? rt.currentFps : fps,
                        dpr: rt ? rt.currentDpr : (window.devicePixelRatio || 1),
                        draw_calls: rt && rt._lastSceneCalls ? rt._lastSceneCalls : (info ? info.render.calls : -1),
                        triangles: rt && rt._lastSceneTriangles ? rt._lastSceneTriangles : (info ? info.render.triangles : -1),
                        gl_error: gl ? gl.getError() : 0,
                        rt_alloc_count: rt ? (rt._rtAllocCount || 0) : 0,
                    });
                } else {
                    requestAnimationFrame(step);
                }
            }
            requestAnimationFrame(step);
        })"""
    )


def _capture_jpg(page: Any, out_path: pathlib.Path) -> pathlib.Path:
    png = page.screenshot(type="png")
    im = Image.open(io.BytesIO(png)).convert("RGB")
    qa_playwright_gate.save_jpg_444(im, out_path, quality=95)
    return out_path


def _load_manifests() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    fv_path = ROOT / "assets" / "french_villas" / "french_villas_manifest.json"
    hm_path = ROOT / "assets" / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
    fv_doc = json.loads(fv_path.read_text(encoding="utf-8"))
    hm_doc = json.loads(hm_path.read_text(encoding="utf-8"))
    fv_map = {str(v.get("id")): v for v in fv_doc.get("villas", []) if v.get("id")}
    hm_map = {str(h.get("id")): h for h in hm_doc.get("landmarks_ultra", []) if h.get("id")}
    return fv_map, hm_map


def build_v28_3d_shots() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    fv_map, hm_map = _load_manifests()
    tiles_needed = ["T_E00_N00", "T_W01_N00", "T_E01_N00", "T_E00_N01", "T_E00_S01"]
    sampler = v24.ScopedTerrainSampler(tile_ids=tiles_needed, pad_rings=0)

    def _dem(x: float, z: float) -> float:
        return sampler.sample(x, z)

    def _villa_shot(shot_id: str, villa_id: str, title_vi: str) -> dict[str, Any]:
        meta = fv_map[villa_id]
        gx, gy, gz = [float(v) for v in meta["gltf_position"]]
        # Khoảng cách nhìn ~45m ngang (dx=32, dz=32 => hypot=45.25m) và dùng ScopedTerrainSampler
        ex, ez = gx + 32.0, gz + 32.0
        dem_eye = _dem(ex, ez)
        dem_tgt = _dem(gx, gz)
        eye_y = round(max(dem_eye, gy) + 14.5, 2)
        tgt_y = round(max(dem_tgt, gy) + 6.5, 2)
        return {
            "id": shot_id,
            "title_vi": title_vi,
            "position": [round(ex, 2), eye_y, round(ez, 2)],
            "target": [round(gx, 2), tgt_y, round(gz, 2)],
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        }

    modelfix_gfx_shots: list[dict[str, Any]] = [
        _villa_shot(
            "3d_01_villa_yersin_34_savoy",
            "fv_ysn9e_09_yersin_34_savoy_292m2_14m_frontage_chalet",
            "34 Yersin Savoy (292m2): Tach 5 PBR + UV 2.8m + dich khoi duong (45m)",
        ),
        _villa_shot(
            "3d_02_villa_dong_da_52_normandy",
            "fv_dd3_06_dong_da_52_normandy_727m2_turret_villa",
            "52 Dong Da Normandy (727m2): Tach 5 PBR + UV 2.8m + thap tron (45m)",
        ),
        {
            "id": "3d_03_thac_cam_ly",
            "title_vi": "Thac Cam Ly: Vach da bazan/granit phan tang, reu xanh & bot nuoc tu nhien",
            "position": [-3145.0, 44.0, -865.0],
            "target": [-3222.0, 18.0, -912.0],
            "climate": "highland_noon",
            "fog_pct": 80,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "3d_04_thac_datanla",
            "title_vi": "Thac Datanla: Vach da tu nhien phan tang & giu nguyen nha ga/coaster",
            "position": [395.0, -42.0, 4285.0],
            "target": [497.0, -88.0, 4160.0],
            "climate": "highland_noon",
            "fog_pct": 80,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "3d_05_hxh_tran_quoc_toan_low",
            "title_vi": "Ho Xuan Huong (goc thap Tran Quoc Toan): Sach bong mo trang & thuyen vit sat mat nuoc",
            "position": [-555.0, round(_dem(-555.0, -182.0) + 10.5, 2), -182.0],
            "target": [-485.0, round(_dem(-485.0, -172.0) + 3.0, 2), -172.0],
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "3d_06_hxh_overview_water_v7",
            "title_vi": "Ho Xuan Huong (goc cao toan canh): Water V7 het soc moire",
            "position": [-620.0, 320.0, 740.0],
            "target": [20.0, 4.0, -100.0],
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "3d_07_nga_5_dai_hoc_night",
            "title_vi": "Nga 5 Dai Hoc (20:00): Phuong tim het phat neon gat",
            "position": [-248.0, round(_dem(-248.0, -1518.0) + 17.5, 2), -1518.0],
            "target": [-308.0, round(_dem(-308.0, -1558.0) + 4.0, 2), -1558.0],
            "climate": "mountain_night",
            "solar_hour": 20.0,
            "fog_pct": 90,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "3d_08_hoa_binh_night",
            "title_vi": "Khu Hoa Binh (20:00): Anh sang dem pho nui am ap",
            "position": [-602.0, round(_dem(-602.0, -242.0) + 11.5, 2), -242.0],
            "target": [-534.0, round(_dem(-534.0, -212.0) + 4.5, 2), -212.0],
            "climate": "mountain_night",
            "solar_hour": 20.0,
            "fog_pct": 90,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "3d_09_doi_robin_tc02",
            "title_vi": "Doi Robin tc_02: Lam diu Bougainvillea & bo mang phang suon doi",
            "position": [-48.0, round(_dem(-48.0, 1810.0) + 75.0, 2), 1810.0],
            "target": [-165.0, round(_dem(-165.0, 1890.0) + 15.0, 2), 1890.0],
            "climate": "highland_noon",
            "fog_pct": 80,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
    ]

    samten = hm_map["ultra_lm_48_samten_hills_kinh_luan_dran"]
    sx, sy, sz = [float(v) for v in samten["gltf_position"]]
    modelfix_gfx_shots.append(
        {
            "id": "3d_10_samten_hills_dran",
            "title_vi": "Samten Hills (ultra_lm_48): Bo sung NORMAL 11/11, diu mau & ke da xanh",
            "position": [round(sx + 95.0, 2), round(sy + 48.0, 2), round(sz + 115.0, 2)],
            "target": [round(sx, 2), round(sy + 14.0, 2), round(sz, 2)],
            "climate": "highland_noon",
            "fog_pct": 70,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        }
    )

    hero_specs = [
        ("hero_01_thap_buu_dien", "ultra_lm_43_thap_vien_thong_buu_dien_dalat", "Thap Vien Thong Buu Dien Da Lat (ultra_lm_43)"),
        ("hero_02_tt_hanh_chinh_tinh", "ultra_lm_45_trung_tam_hanh_chinh_tinh_lam_dong", "Trung Tam Hanh Chinh Tinh Lam Dong (ultra_lm_45)"),
        ("hero_03_tuong_dai_yersin", "ultra_lm_52_cong_vien_tuong_dai_yersin_bo_ho_xuan_huong", "Cong Vien Tuong Dai Yersin Bo Ho (ultra_lm_52)"),
        ("hero_04_muong_thanh_holiday", "ultra_lm_108_muong_thanh_holiday_dalat_hotel_phan_boi_chau", "Muong Thanh Holiday Dalat Hotel (ultra_lm_108)"),
    ]
    hero_shots: list[dict[str, Any]] = []
    for shot_id, lm_id, label in hero_specs:
        meta = hm_map[lm_id]
        preset = meta.get("camera_preset") or {}
        eye = preset.get("eye_gltf")
        tgt = preset.get("target_gltf")
        if not eye or not tgt:
            gx, gy, gz = [float(v) for v in meta["gltf_position"]]
            eye = [round(gx + 65.0, 2), round(gy + 42.0, 2), round(gz + 75.0, 2)]
            tgt = [round(gx, 2), round(gy + 10.0, 2), round(gz, 2)]
        hero_shots.append(
            {
                "id": shot_id,
                "title_vi": label,
                "position": [round(float(v), 2) for v in eye],
                "target": [round(float(v), 2) for v in tgt],
                "climate": "highland_noon",
                "fog_pct": 85,
                "quality": "ultra",
                "width": 1440,
                "height": 900,
            }
        )

    return modelfix_gfx_shots, hero_shots


def _run_desktop_ui_audit(page: Any, vw: int, vh: int, shot_path: pathlib.Path) -> dict[str, Any]:
    page.wait_for_timeout(800)
    _capture_jpg(page, shot_path)

    layout = page.evaluate(
        """() => {
            const brand = document.querySelector('.hud-brand');
            const bar = document.querySelector('.top-quick-bar');
            const cinemaBtn = document.getElementById('cinema-mode-btn');
            const bRect = brand ? brand.getBoundingClientRect() : null;
            const tRect = bar ? bar.getBoundingClientRect() : null;
            let overlapX = 0, overlapY = 0, overlapArea = 0;
            if (bRect && tRect) {
                overlapX = Math.max(0, Math.min(bRect.right, tRect.right) - Math.max(bRect.left, tRect.left));
                overlapY = Math.max(0, Math.min(bRect.bottom, tRect.bottom) - Math.max(bRect.top, tRect.top));
                overlapArea = overlapX * overlapY;
            }
            const clippedBtns = [];
            const overflowBtns = [];
            if (bar) {
                for (const btn of bar.querySelectorAll('button')) {
                    const cs = getComputedStyle(btn);
                    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                    const r = btn.getBoundingClientRect();
                    if (r.width <= 0 || r.height <= 0) {
                        clippedBtns.push({ id: btn.id, reason: 'zero_size' });
                    }
                    if (btn.scrollWidth > btn.clientWidth + 2) {
                        clippedBtns.push({ id: btn.id, scrollW: btn.scrollWidth, clientW: btn.clientWidth });
                    }
                    if (r.right > window.innerWidth + 1 || r.left < -1) {
                        overflowBtns.push({ id: btn.id, left: r.left, right: r.right, winW: window.innerWidth });
                    }
                }
            }
            const cCs = cinemaBtn ? getComputedStyle(cinemaBtn) : null;
            const cRect = cinemaBtn ? cinemaBtn.getBoundingClientRect() : null;
            const cinemaVisible = Boolean(
                cinemaBtn && cCs && cCs.display !== 'none' && cCs.visibility !== 'hidden' &&
                cRect && cRect.width > 0 && cRect.height > 0 && cRect.right <= window.innerWidth + 1
            );
            const panel = document.getElementById('control-panel');
            const pRect = panel ? panel.getBoundingClientRect() : null;
            const panelFitsViewport = Boolean(
                panel && pRect && pRect.left >= -1 && pRect.right <= window.innerWidth + 1 &&
                pRect.top >= -1 && pRect.bottom <= window.innerHeight + 2
            );
            const modeBadge = document.getElementById('mode-badge');
            const modeBadgeClipped = modeBadge ? (modeBadge.scrollWidth > modeBadge.clientWidth + 1) : true;
            const msq = document.getElementById('mobile-sheet-quick');
            const msqCs = msq ? getComputedStyle(msq) : null;
            const msqRect = msq ? msq.getBoundingClientRect() : null;
            const mobileSheetQuickHidden = Boolean(
                !msq || (msqCs && msqCs.display === 'none') || (msqRect && (msqRect.width === 0 || msqRect.height === 0))
            );
            return {
                viewport: [window.innerWidth, window.innerHeight],
                brand_rect: bRect ? { left: Math.round(bRect.left), top: Math.round(bRect.top), right: Math.round(bRect.right), bottom: Math.round(bRect.bottom), width: Math.round(bRect.width), height: Math.round(bRect.height) } : null,
                topbar_rect: tRect ? { left: Math.round(tRect.left), top: Math.round(tRect.top), right: Math.round(tRect.right), bottom: Math.round(tRect.bottom), width: Math.round(tRect.width), height: Math.round(tRect.height) } : null,
                overlap_px: Math.round(overlapArea),
                overlap_x: Math.round(overlapX),
                overlap_y: Math.round(overlapY),
                clipped_buttons: clippedBtns,
                overflow_buttons: overflowBtns,
                cinema_btn_visible: cinemaVisible,
                mode_badge_text: modeBadge ? modeBadge.textContent : '',
                mode_badge_clipped: modeBadgeClipped,
                mobile_sheet_quick_hidden: mobileSheetQuickHidden,
                panel_fits_viewport: panelFitsViewport,
                panel_scroll_ok: panel ? (panel.scrollHeight >= panel.clientHeight) : false,
                doc_overflow_x: document.documentElement.scrollWidth > window.innerWidth,
            };
        }"""
    )

    # Test thu gọn Radar Minimap (#minimap-collapse-btn)
    page.locator("#minimap-collapse-btn").click()
    page.wait_for_timeout(150)
    mm_collapsed = bool(page.evaluate("() => document.getElementById('minimap-panel').classList.contains('is-collapsed')"))
    page.locator("#minimap-collapse-btn").click()
    page.wait_for_timeout(150)
    mm_expanded = not bool(page.evaluate("() => document.getElementById('minimap-panel').classList.contains('is-collapsed')"))

    # Test nút ? (#quick-help-btn / #quick-help-popover)
    page.locator("#quick-help-btn").click()
    page.wait_for_timeout(150)
    help_info = page.evaluate(
        """() => {
            const pop = document.getElementById('quick-help-popover');
            const r = pop ? pop.getBoundingClientRect() : null;
            return {
                open: Boolean(pop && !pop.classList.contains('hidden')),
                fits: Boolean(r && r.width > 0 && r.height > 0 && r.right <= window.innerWidth + 1 && r.bottom <= window.innerHeight + 1),
            };
        }"""
    )
    page.locator("#quick-help-close-btn").click()
    page.wait_for_timeout(120)
    help_closed = bool(page.evaluate("() => document.getElementById('quick-help-popover').classList.contains('hidden')"))

    # Test mở #atlas-search-modal & kiểm tra thanh cuộn không tràn
    page.locator("#open-atlas-search-btn").click()
    page.wait_for_selector("#atlas-search-modal:not(.hidden)", timeout=6000)
    page.wait_for_timeout(250)
    atlas_info = page.evaluate(
        """() => {
            const modal = document.getElementById('atlas-search-modal');
            const card = modal ? modal.querySelector('.atlas-modal-card') : null;
            const res = document.getElementById('atlas-search-results');
            const cRect = card ? card.getBoundingClientRect() : null;
            const rRect = res ? res.getBoundingClientRect() : null;
            return {
                open: Boolean(modal && !modal.classList.contains('hidden')),
                results_count: res ? res.children.length : 0,
                card_fits: Boolean(cRect && cRect.left >= 0 && cRect.right <= window.innerWidth + 1 && cRect.top >= 0 && cRect.bottom <= window.innerHeight + 1),
                results_no_x_overflow: Boolean(res && res.scrollWidth <= res.clientWidth + 2),
                results_height_ok: Boolean(rRect && rRect.height > 40),
            };
        }"""
    )
    page.locator("#atlas-search-close").click()
    page.wait_for_timeout(150)

    # Test toggle #control-panel
    page.locator("#toggle-panel-btn").click()
    page.wait_for_timeout(200)
    panel_collapsed = bool(page.evaluate("() => document.getElementById('control-panel').classList.contains('collapsed')"))
    page.locator("#toggle-panel-btn").click()
    page.wait_for_timeout(200)
    panel_reopened = not bool(page.evaluate("() => document.getElementById('control-panel').classList.contains('collapsed')"))

    checks = {
        "brand_topbar_no_overlap": layout["overlap_px"] == 0,
        "no_clipped_buttons": len(layout["clipped_buttons"]) == 0,
        "no_overflow_buttons": len(layout["overflow_buttons"]) == 0,
        "cinema_btn_visible": layout["cinema_btn_visible"],
        "mode_badge_not_clipped": not layout["mode_badge_clipped"],
        "mobile_sheet_quick_hidden": layout["mobile_sheet_quick_hidden"],
        "panel_fits_viewport": layout["panel_fits_viewport"],
        "no_horizontal_scroll": not layout["doc_overflow_x"],
        "minimap_collapse_toggle_ok": mm_collapsed and mm_expanded,
        "quick_help_popover_ok": help_info["open"] and help_info["fits"] and help_closed,
        "atlas_modal_ok": atlas_info["open"] and atlas_info["results_count"] > 0 and atlas_info["card_fits"] and atlas_info["results_no_x_overflow"],
        "control_panel_toggle_ok": panel_collapsed and panel_reopened,
    }
    return {
        "viewport": f"{vw}x{vh}",
        "passed": all(checks.values()),
        "checks": checks,
        "layout": layout,
        "minimap": {"collapsed": mm_collapsed, "expanded": mm_expanded},
        "quick_help": {**help_info, "closed": help_closed},
        "atlas_modal": atlas_info,
        "screenshot": str(shot_path),
    }


def _run_mobile_ui_audit(
    page: Any,
    vw: int,
    vh: int,
    shot_default: pathlib.Path,
    shot_sheet: pathlib.Path | None = None,
) -> dict[str, Any]:
    # Đóng control-panel ở trạng thái mặc định nếu chưa collapsed trên mobile
    page.evaluate(
        """() => {
            const p = document.getElementById('control-panel');
            if (p && !p.classList.contains('collapsed')) p.classList.add('collapsed');
        }"""
    )
    page.wait_for_timeout(700)
    _capture_jpg(page, shot_default)

    info = page.evaluate(
        """() => {
            const header = document.querySelector('.hud-brand');
            const bar = document.querySelector('.top-quick-bar');
            const mm = document.getElementById('minimap-panel');
            const hRect = header ? header.getBoundingClientRect() : null;
            const bRect = bar ? bar.getBoundingClientRect() : null;
            const mmCs = mm ? getComputedStyle(mm) : null;
            const mmRect = mm ? mm.getBoundingClientRect() : null;
            const btnTops = [];
            const clippedBtns = [];
            if (bar) {
                for (const btn of bar.querySelectorAll('button')) {
                    const cs = getComputedStyle(btn);
                    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                    const r = btn.getBoundingClientRect();
                    btnTops.push(Math.round(r.top));
                    if (r.width <= 0 || r.height <= 0 || r.right > window.innerWidth + 1) {
                        clippedBtns.push(btn.id);
                    }
                }
            }
            const singleRow = btnTops.length > 0 && (Math.max(...btnTops) - Math.min(...btnTops) <= 4);
            return {
                scrollWidth: document.documentElement.scrollWidth,
                innerWidth: window.innerWidth,
                no_horizontal_overflow: document.documentElement.scrollWidth <= window.innerWidth,
                header_height: hRect ? Math.round(hRect.height) : -1,
                dock_height: bRect ? Math.round(bRect.height) : -1,
                dock_single_row: singleRow,
                dock_buttons_visible: btnTops.length,
                dock_clipped_buttons: clippedBtns,
                minimap_hidden: Boolean(mm && (mmCs.display === 'none' || mmRect.width === 0 || mmRect.height === 0)),
            };
        }"""
    )

    sheet_ok = True
    sheet_info: dict[str, Any] = {}
    if shot_sheet is not None:
        page.locator("#toggle-panel-btn").click()
        page.wait_for_timeout(450)
        sheet_info = page.evaluate(
            """() => {
                const p = document.getElementById('control-panel');
                const r = p ? p.getBoundingClientRect() : null;
                return {
                    opened: Boolean(p && !p.classList.contains('collapsed')),
                    width: r ? Math.round(r.width) : 0,
                    height: r ? Math.round(r.height) : 0,
                    fits_x: Boolean(r && r.left >= 0 && r.right <= window.innerWidth + 1),
                    fits_y: Boolean(r && r.top >= 0 && r.bottom <= window.innerHeight + 1),
                    scroll_ok: Boolean(p && p.scrollHeight >= p.clientHeight),
                };
            }"""
        )
        _capture_jpg(page, shot_sheet)
        sheet_ok = bool(sheet_info.get("opened") and sheet_info.get("fits_x") and sheet_info.get("height", 0) > 120)

    checks = {
        "no_horizontal_overflow": info["no_horizontal_overflow"],
        "dock_single_row": info["dock_single_row"],
        "dock_height_le_70": 0 < info["dock_height"] <= 70,
        "header_height_le_60": 0 < info["header_height"] <= 60,
        "minimap_hidden": info["minimap_hidden"],
        "no_dock_clipped_buttons": len(info["dock_clipped_buttons"]) == 0,
        "bottom_sheet_ok": sheet_ok,
    }
    return {
        "viewport": f"{vw}x{vh}",
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": info,
        "bottom_sheet": sheet_info,
        "screenshot_default": str(shot_default),
        "screenshot_sheet": str(shot_sheet) if shot_sheet else None,
    }


def _build_ui_desktop_mobile_sheet(
    desktop_items: list[tuple[str, pathlib.Path]],
    mobile_items: list[tuple[str, pathlib.Path]],
    out_path: pathlib.Path,
    target_w: int = 2100,
) -> None:
    """Ghép hàng 1 (2 ảnh Desktop) + hàng 2 (3 ảnh Mobile) giữ nguyên tỷ lệ sắc nét, <= 2400px."""
    header_h = 34
    pad = 14
    d_cols = max(1, len(desktop_items))
    m_cols = max(1, len(mobile_items))
    d_cell_w = (target_w - pad * (d_cols + 1)) // d_cols
    d_cell_h = int(round(d_cell_w * 900 / 1440))
    m_cell_w = (target_w - pad * (m_cols + 1)) // m_cols
    m_cell_h = int(round(m_cell_w * 812 / 375))
    # Giới hạn chiều cao hàng mobile cho cân đối (~920px)
    if m_cell_h > 920:
        m_cell_h = 920
    total_h = pad + (header_h + d_cell_h) + pad + (header_h + m_cell_h) + pad
    sheet = Image.new("RGB", (target_w, total_h), (12, 17, 26))
    draw = ImageDraw.Draw(sheet)

    def _paste_row(items: list[tuple[str, pathlib.Path]], y_top: int, cell_w: int, cell_h: int) -> None:
        for idx, (label, p) in enumerate(items):
            if not p.exists():
                continue
            im = Image.open(p).convert("RGB")
            x0 = pad + idx * (cell_w + pad)
            draw.rectangle([x0, y_top, x0 + cell_w - 1, y_top + header_h - 1], fill=(22, 31, 46))
            draw.text((x0 + 10, y_top + 9), label[:80], fill=(235, 242, 250))
            iw, ih = im.size
            scale = min(cell_w / max(1, iw), cell_h / max(1, ih))
            rw, rh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
            resized = im.resize((rw, rh), Image.Resampling.LANCZOS)
            ox = x0 + (cell_w - rw) // 2
            oy = y_top + header_h + (cell_h - rh) // 2
            sheet.paste(resized, (ox, oy))

    _paste_row(desktop_items, pad, d_cell_w, d_cell_h)
    _paste_row(mobile_items, pad + header_h + d_cell_h + pad, m_cell_w, m_cell_h)
    qa_playwright_gate.save_jpg_444(sheet, out_path, quality=95)


def run_v28_audit(out_dir: pathlib.Path) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    modelfix_shots, hero_shots = build_v28_3d_shots()

    srv, port = qa_playwright_gate.start_static_server(ROOT)
    base_url = f"http://127.0.0.1:{port}/index.html"

    page_errors: list[str] = []
    console_errors: list[str] = []
    http_errors: list[dict[str, Any]] = []
    ui_results: list[dict[str, Any]] = []
    shots_3d_results: list[dict[str, Any]] = []
    modelfix_sheet_items: list[tuple[str, pathlib.Path]] = []
    hero_sheet_items: list[tuple[str, pathlib.Path]] = []
    rt_alloc_summary: dict[str, Any] = {}

    def _attach(pg: Any, tag: str) -> None:
        pg.on("pageerror", lambda err: page_errors.append(f"[{tag}] {err}"))
        pg.on("console", lambda m: console_errors.append(f"[{tag}] {m.text}") if m.type == "error" else None)
        pg.on(
            "response",
            lambda r: http_errors.append({"tag": tag, "status": r.status, "url": r.url})
            if r.status >= 400 and r.url.startswith(f"http://127.0.0.1:{port}")
            else None,
        )

    ui_01 = out_dir / "ui_01_desktop_1440x900.jpg"
    ui_02 = out_dir / "ui_02_desktop_1280x720.jpg"
    ui_03 = out_dir / "ui_03_mobile_375x812.jpg"
    ui_04 = out_dir / "ui_04_mobile_390x844.jpg"
    ui_05 = out_dir / "ui_05_mobile_375_sheet.jpg"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=qa_playwright_gate.CHROME_PATH,
                headless=True,
                args=CHROME_GPU_ARGS,
            )
            try:
                # 1. Desktop 1280x720 UI check
                ctx_1280 = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
                p1280 = ctx_1280.new_page()
                _attach(p1280, "ui_1280x720")
                p1280.goto(base_url, wait_until="domcontentloaded", timeout=35000)
                p1280.wait_for_function("() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)", timeout=45000)
                _wait_ready_all(p1280, timeout_ms=35000)
                ui_results.append(_run_desktop_ui_audit(p1280, 1280, 720, ui_02))
                ctx_1280.close()

                # 2. Mobile 375x812 UI check (default + bottom sheet)
                ctx_375 = browser.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True, has_touch=True)
                p375 = ctx_375.new_page()
                _attach(p375, "ui_375x812")
                p375.goto(base_url, wait_until="domcontentloaded", timeout=35000)
                p375.wait_for_function("() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)", timeout=45000)
                _wait_ready_all(p375, timeout_ms=30000)
                ui_results.append(_run_mobile_ui_audit(p375, 375, 812, ui_03, ui_05))
                ctx_375.close()

                # 3. Mobile 390x844 UI check
                ctx_390 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
                p390 = ctx_390.new_page()
                _attach(p390, "ui_390x844")
                p390.goto(base_url, wait_until="domcontentloaded", timeout=35000)
                p390.wait_for_function("() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)", timeout=45000)
                _wait_ready_all(p390, timeout_ms=30000)
                ui_results.append(_run_mobile_ui_audit(p390, 390, 844, ui_04, None))
                ctx_390.close()

                # 4. Desktop 1440x900: UI audit + _rtAllocCount zero-realloc + 14 góc 3D v2.8
                ctx_1440 = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
                page = ctx_1440.new_page()
                _attach(page, "1440x900")
                page.goto(base_url, wait_until="domcontentloaded", timeout=35000)
                page.wait_for_function("() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)", timeout=45000)
                _wait_ready_all(page, timeout_ms=35000)
                ui_results.insert(0, _run_desktop_ui_audit(page, 1440, 900, ui_01))

                # Đặt preset Ultra 1 lần giữ nguyên hành vi mặc định như qa_v25
                page.evaluate(
                    """() => {
                        const eng = window.dalatEngine;
                        if (eng.setQualityPreset) eng.setQualityPreset('ultra');
                        const panel = document.getElementById('control-panel');
                        if (panel) panel.classList.add('collapsed');
                    }"""
                )
                _wait_ready_all(page, timeout_ms=25000)
                page.wait_for_timeout(600)

                rt_before_interact = int(page.evaluate("() => window.dalatEngine.realtime._rtAllocCount || 0"))
                page.mouse.move(720, 450)
                page.mouse.down(button="left")
                for sx_pt, sy_pt in [(760, 435), (810, 420), (845, 410)]:
                    page.mouse.move(sx_pt, sy_pt, steps=4)
                page.mouse.up(button="left")
                page.mouse.wheel(0, -180)
                page.wait_for_timeout(450)
                rt_after_interact = int(page.evaluate("() => window.dalatEngine.realtime._rtAllocCount || 0"))

                # Chạy các góc trung tâm trước khi bay 27km ra Samten Hills (để không ép tái nạp RING_0)
                all_3d = (
                    [(s, modelfix_sheet_items) for s in modelfix_shots[:-1]]
                    + [(s, hero_sheet_items) for s in hero_shots]
                    + [(modelfix_shots[-1], modelfix_sheet_items)]
                )
                for s, target_list in all_3d:
                    page.evaluate(
                        """(cfg) => {
                            const eng = window.dalatEngine;
                            if (eng.walkMode) eng.setWalkMode(false, true);
                            if (eng.sketchup && eng.sketchup.isSketchupMode()) eng.sketchup.setMode('default', true);
                            if (eng.minimapHud && typeof eng.minimapHud.hideLandmarkPopup === 'function') eng.minimapHud.hideLandmarkPopup();
                            if (cfg.climate) eng.applyClimate(cfg.climate);
                            if (cfg.solar_hour != null) eng.setSolarHour(cfg.solar_hour);
                            if (cfg.fog_pct != null) eng.setFogDensityPercent(cfg.fog_pct);
                            eng.camera.position.fromArray(cfg.position);
                            eng.target.fromArray(cfg.target);
                            eng.camera.lookAt(eng.target);
                            eng.flightAnim = null;
                            eng.streamer.updateCameraLod(eng.camera.position);
                            if (eng.realtime) eng.realtime.markShadowDirty();
                            const panel = document.getElementById('control-panel');
                            if (panel) panel.classList.add('collapsed');
                        }""",
                        s,
                    )
                    _wait_ready_all(page, timeout_ms=30000)
                    page.wait_for_timeout(1200)
                    page.evaluate(
                        """() => new Promise((resolve) => {
                            let n = 0;
                            function tick() {
                                if (++n >= 24) resolve();
                                else requestAnimationFrame(tick);
                            }
                            requestAnimationFrame(tick);
                        })"""
                    )
                    perf = _measure_perf(page)
                    out_jpg = out_dir / f"{s['id']}.jpg"
                    _capture_jpg(page, out_jpg)
                    target_list.append((f"{s['id']} | {perf['fps_measured']}fps | {perf['draw_calls']}dc", out_jpg))
                    shots_3d_results.append({"id": s["id"], "title_vi": s["title_vi"], **perf, "jpg": str(out_jpg)})

                rt_after_3d = int(page.evaluate("() => window.dalatEngine.realtime._rtAllocCount || 0"))
                rt_alloc_summary = {
                    "baseline": rt_before_interact,
                    "after_interact": rt_after_interact,
                    "after_3d_shots": rt_after_3d,
                    "interact_delta": rt_after_interact - rt_before_interact,
                    "total_delta": rt_after_3d - rt_before_interact,
                }
                ctx_1440.close()
            finally:
                browser.close()
    finally:
        _close_server_safe(srv)

    sheet_ui = out_dir / "contact_sheet_v28_ui_desktop_mobile.jpg"
    sheet_3d = out_dir / "contact_sheet_v28_3d_modelfix_gfx.jpg"
    sheet_heroes = out_dir / "contact_sheet_v28_new_heroes.jpg"

    _build_ui_desktop_mobile_sheet(
        [("Desktop 1440x900", ui_01), ("Desktop 1280x720", ui_02)],
        [("Mobile 375x812", ui_03), ("Mobile 390x844", ui_04), ("Mobile 375 Bottom Sheet", ui_05)],
        sheet_ui,
        target_w=2100,
    )
    qa_playwright_gate.build_contact_sheet(modelfix_sheet_items, sheet_3d, cols=2, target_w=2000)
    qa_playwright_gate.build_contact_sheet(hero_sheet_items, sheet_heroes, cols=2, target_w=2000)

    # Chép sang BOTH thư mục review/ (Coordinator & Worker)
    copy_files = [sheet_ui, sheet_3d, sheet_heroes, ui_01, ui_03, ui_04]
    copied_review: dict[str, list[str]] = {"coordinator": [], "worker": []}
    for dest_key, dest_dir in [("coordinator", COORD_REVIEW_DIR), ("worker", WORKER_REVIEW_DIR)]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        for src in copy_files:
            if src.exists():
                dst = dest_dir / src.name
                shutil.copy2(src, dst)
                copied_review[dest_key].append(str(dst))

    fps_vals = [r["fps_measured"] for r in shots_3d_results]
    gl_errs = [r["gl_error"] for r in shots_3d_results if r["gl_error"] != 0]
    ui_all_ok = all(bool(u.get("passed")) for u in ui_results)
    rt_ok = (rt_alloc_summary.get("interact_delta", 1) == 0) and (rt_alloc_summary.get("total_delta", 1) == 0)

    passed = (
        len(page_errors) == 0
        and len(console_errors) == 0
        and len(http_errors) == 0
        and len(gl_errs) == 0
        and ui_all_ok
        and rt_ok
        and len(shots_3d_results) == (len(modelfix_shots) + len(hero_shots))
        and (min(fps_vals) >= 50 if fps_vals else False)
    )

    report = {
        "passed": passed,
        "ui_passed": ui_all_ok,
        "rt_alloc": rt_alloc_summary,
        "fps_min": min(fps_vals) if fps_vals else 0,
        "fps_max": max(fps_vals) if fps_vals else 0,
        "page_errors": page_errors,
        "console_errors": console_errors,
        "http_errors": http_errors,
        "gl_errors": gl_errs,
        "ui_audits": ui_results,
        "shots_3d": shots_3d_results,
        "contact_sheets": {
            "ui_desktop_mobile": str(sheet_ui),
            "3d_modelfix_gfx": str(sheet_3d),
            "new_heroes": str(sheet_heroes),
        },
        "copied_review": copied_review,
    }
    report_path = out_dir / "qa_report_v28.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Kiểm định kép v2.8 Playwright GPU")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    args = ap.parse_args()
    if args.dry_run:
        m_shots, h_shots = build_v28_3d_shots()
        print(f"DRY_RUN OK: {len(m_shots)} modelfix/gfx shots + {len(h_shots)} new hero shots")
        for s in m_shots + h_shots:
            print(" ", s["id"], s["position"], "->", s["target"])
        return 0
    rep = run_v28_audit(pathlib.Path(args.out_dir))
    return 0 if rep.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
