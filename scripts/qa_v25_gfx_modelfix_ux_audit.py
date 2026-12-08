#!/usr/bin/env python3
"""
qa_v25_gfx_modelfix_ux_audit.py — Kiểm định Tổng hợp v2.5 (Thao tác UX + Đồ họa Realtime + Sửa lỗi Mô hình 3D)
===============================================================================================================
Phần A: Kiểm thử thao tác tự động bằng Playwright WebGL (Zero-Realloc Interaction, Double-Click,
        Tốc độ thích nghi & Chống chui đất 2 miền đồi/thung lũng, Dạo bộ V +1.75m, Nhãn L, La bàn, SketchUp).
Phần B: Chụp 10 góc cận cảnh kiểm chứng chất lượng trước/sau + ghép contact_sheet_v25.jpg (Q95 4:4:4).
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import pathlib
import sys
import threading
import time
from typing import Any

from PIL import Image

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24
import qa_playwright_gate

OUT_DIR = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\qa_v25_audit")
ROOT = qa_playwright_gate.ROOT


def _close_server_safe(srv: Any, timeout: float = 1.5) -> None:
    t = threading.Thread(target=srv.shutdown, daemon=True)
    t.start()
    t.join(timeout=timeout)
    try:
        srv.server_close()
    except Exception:
        pass


def _wait_ready_all(page: Any, timeout_ms: int = 30000) -> None:
    page.wait_for_function(
        """() => {
            const eng = window.dalatEngine;
            if (!eng || !eng._coreReady) return false;
            const s = eng.streamer;
            if (s && ((s._activeStreams || 0) > 0 || ((s._streamQueue && s._streamQueue.length) || 0) > 0)) {
                return false;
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


def _load_villa_pos(villa_id: str, fallback: tuple[float, float, float]) -> tuple[float, float, float]:
    mf = ROOT / "assets" / "french_villas" / "french_villas_manifest.json"
    if mf.exists():
        doc = json.loads(mf.read_text(encoding="utf-8"))
        for v in doc.get("villas", []):
            if v.get("id") == villa_id and isinstance(v.get("gltf_position"), list) and len(v["gltf_position"]) >= 3:
                gp = v["gltf_position"]
                return float(gp[0]), float(gp[1]), float(gp[2])
    return fallback


def build_v25_shots() -> list[dict[str, Any]]:
    tiles_needed = ["T_E00_N00", "T_W01_N00", "T_E01_N00", "T_E00_N01"]
    sampler = v24.ScopedTerrainSampler(tile_ids=tiles_needed, pad_rings=0)

    def _dem(x: float, z: float) -> float:
        return sampler.sample(x, z)

    du_parc_x, du_parc_y, du_parc_z = _load_villa_pos("fv_tp_01_hotel_du_parc_heritage_annex_1932", (-645.0, 14.0, 395.0))

    specs: list[dict[str, Any]] = [
        {
            "id": "01_con_ga_fixed_no_white_block",
            "title_vi": "Nhà thờ Con Gà: Đã tách biệt sạch sẽ khỏi khối trắng xám (v2.5)",
            "position": [-722.0, round(_dem(-722.0, 398.0) + 16.5, 2), 398.0],
            "target": [-828.0, round(_dem(-828.0, 458.0) + 12.0, 2), 458.0],
            "climate": "highland_noon",
            "fog_pct": 100,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "02_hotel_du_parc_new_loc_pbr",
            "title_vi": "Hotel Du Parc 15 Trần Phú tại vị trí mới + Tách đa vật liệu PBR mái/tường/đá chẻ",
            "position": [round(du_parc_x - 42.0, 2), round(du_parc_y + 20.0, 2), round(du_parc_z - 38.0, 2)],
            "target": [round(du_parc_x, 2), round(du_parc_y + 6.5, 2), round(du_parc_z, 2)],
            "climate": "highland_noon",
            "fog_pct": 100,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "03_phan_dinh_phung_real_pbr_trees",
            "title_vi": "Phan Đình Phùng: Cây vỉa hè chuyển 100% sang GLB PBR (Phượng tím / Mai anh đào / Thông)",
            "position": [-1140.0, round(_dem(-1140.0, -520.0) + 11.5, 2), -520.0],
            "target": [-1106.0, round(_dem(-1106.0, -640.0) + 4.5, 2), -640.0],
            "climate": "highland_noon",
            "fog_pct": 100,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "04_tran_quoc_toan_no_bubbles_water_v6",
            "title_vi": "Trần Quốc Toản ven hồ ban ngày: Sạch bong bóng, lọc trùng cột đèn, nước v6 & bó vỉa sạch",
            "position": [-555.0, round(_dem(-555.0, -182.0) + 10.5, 2), -182.0],
            "target": [-485.0, round(_dem(-485.0, -172.0) + 3.0, 2), -172.0],
            "climate": "highland_noon",
            "fog_pct": 100,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "05_tran_hung_dao_villas_lighting",
            "title_vi": "Trần Hưng Đạo: Chân đế biệt thự sườn dốc, tương phản nắng & SSAO 12-tap dưới gầm ban công",
            "position": [812.0, round(_dem(812.0, 420.0) + 12.5, 2), 420.0],
            "target": [851.5, round(_dem(851.5, 461.2) + 4.5, 2), 461.2],
            "climate": "highland_noon",
            "fog_pct": 100,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "06_hoa_binh_night_lamp_halos",
            "title_vi": "Phố đêm Hòa Bình & Ven hồ: Quầng sáng đèn đường vàng ấm 2700K & hoa đăng gọn tinh tế",
            "position": [-602.0, round(_dem(-602.0, -242.0) + 11.5, 2), -242.0],
            "target": [-534.0, round(_dem(-534.0, -212.0) + 4.5, 2), -212.0],
            "climate": "mountain_night",
            "solar_hour": 20.0,
            "fog_pct": 100,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "07_nga_5_dai_hoc_night_pbr_trees",
            "title_vi": "Ngã 5 Đại Học ban đêm: Cây vỉa hè PBR thật & quầng sáng đèn đường",
            "position": [-248.0, round(_dem(-248.0, -1518.0) + 17.5, 2), -1518.0],
            "target": [-308.0, round(_dem(-308.0, -1558.0) + 4.0, 2), -1558.0],
            "climate": "mountain_night",
            "solar_hour": 20.0,
            "fog_pct": 100,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "08_thac_cam_ly_refined_rock",
            "title_vi": "Thác Cam Ly: Hẻm đá granite rêu cao nguyên giàu chi tiết & thác nước bọt trắng",
            "position": [-3145.0, 44.0, -865.0],
            "target": [-3222.0, 18.0, -912.0],
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "09_thac_datanla_refined_basalt",
            "title_vi": "Thác Datanla: Trụ đá bazan rêu ẩm hữu cơ biến thiên đa tầng",
            "position": [395.0, -42.0, 4285.0],
            "target": [497.0, -88.0, 4160.0],
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "width": 1440,
            "height": 900,
        },
        {
            "id": "10_mobile_390x844_clean_labels",
            "title_vi": "Mobile (390x844): Nhãn không cắt chữ, không che màn hình, La bàn & Dạo bộ",
            "position": [-590.0, 145.0, 620.0],
            "target": [-240.0, 12.0, 140.0],
            "climate": "highland_noon",
            "fog_pct": 100,
            "quality": "balanced",
            "width": 390,
            "height": 844,
        },
    ]
    return specs


def run_ux_interactive_tests(page: Any) -> dict[str, Any]:
    """Phần A: Kiểm thử toàn bộ thao tác UX mới bằng chuột/bàn phím thực tế."""
    ux: dict[str, Any] = {"passed": False}

    # Đảm bảo đang ở chế độ Mặc định & tắt flypad/panel cản chuột
    page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            if (eng.sketchup && eng.sketchup.isSketchupMode()) eng.sketchup.setMode('default', true);
            const panel = document.getElementById('control-panel');
            if (panel) panel.classList.add('collapsed');
            eng.applyClimate('highland_noon');
            eng.camera.position.set(-660, 130, 560);
            eng.target.set(-828, 32, 458);
            eng.camera.lookAt(eng.target);
        }"""
    )
    _wait_ready_all(page, timeout_ms=25000)
    page.wait_for_timeout(500)

    # 1. Orbit chuột trái + kiểm tra Zero-Realloc RenderTarget
    rt_before = int(page.evaluate("() => window.dalatEngine.realtime._rtAllocCount || 0"))
    page.mouse.move(720, 450)
    page.mouse.down(button="left")
    for step_x, step_y in [(760, 435), (810, 420), (850, 410)]:
        page.mouse.move(step_x, step_y, steps=4)
    page.mouse.up(button="left")
    page.wait_for_timeout(350)
    rt_after_orbit = int(page.evaluate("() => window.dalatEngine.realtime._rtAllocCount || 0"))
    ux["orbit_rt_realloc_delta"] = rt_after_orbit - rt_before

    # 2. Wheel Zoom-to-Cursor
    cam_before_wheel = page.evaluate("() => window.dalatEngine.camera.position.toArray()")
    page.mouse.move(720, 450)
    page.mouse.wheel(0, -240)
    page.wait_for_timeout(350)
    page.mouse.wheel(0, -240)
    page.wait_for_timeout(500)
    cam_after_wheel = page.evaluate("() => window.dalatEngine.camera.position.toArray()")
    rt_after_wheel = int(page.evaluate("() => window.dalatEngine.realtime._rtAllocCount || 0"))
    wheel_moved = math.hypot(
        cam_after_wheel[0] - cam_before_wheel[0],
        cam_after_wheel[1] - cam_before_wheel[1],
        cam_after_wheel[2] - cam_before_wheel[2],
    )
    ux["wheel_moved_m"] = round(wheel_moved, 2)
    ux["total_interact_rt_realloc_delta"] = rt_after_wheel - rt_before

    # 3. Double-Click bay tới điểm click trên canvas
    page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            eng.camera.position.set(-640, 140, 560);
            eng.target.set(-828, 30, 458);
            eng.camera.lookAt(eng.target);
        }"""
    )
    page.wait_for_timeout(300)
    dist_before_dbl = float(page.evaluate("() => window.dalatEngine.camera.position.distanceTo(window.dalatEngine.target)"))
    page.mouse.dblclick(720, 450)
    page.wait_for_timeout(900)
    dist_after_dbl = float(page.evaluate("() => window.dalatEngine.camera.position.distanceTo(window.dalatEngine.target)"))
    ux["dblclick_dist_before"] = round(dist_before_dbl, 2)
    ux["dblclick_dist_after"] = round(dist_after_dbl, 2)

    # 4. Flycam tốc độ thích nghi độ cao + Chống chui đất (trên đồi Con Gà & thung lũng Tuyền Lâm)
    # 4a. Thấp (~14m trên mặt đất)
    page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            const gx = -830, gz = 380;
            const gy = eng.sampleGroundY(gx, gz, true);
            eng.camera.position.set(gx, gy + 14.0, gz);
            eng.target.set(gx, gy + 14.0, gz - 50.0);
            eng.camera.lookAt(eng.target);
        }"""
    )
    page.wait_for_timeout(120)
    p0_low = page.evaluate("() => window.dalatEngine.camera.position.toArray()")
    page.keyboard.down("KeyW")
    page.wait_for_timeout(350)
    page.keyboard.up("KeyW")
    page.wait_for_timeout(200)
    p1_low = page.evaluate("() => window.dalatEngine.camera.position.toArray()")
    low_dist = math.hypot(p1_low[0] - p0_low[0], p1_low[1] - p0_low[1], p1_low[2] - p0_low[2])

    # 4b. Cao (~550m trên mặt đất)
    page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            const gx = -200, gz = 100;
            const gy = eng.sampleGroundY(gx, gz, true);
            eng.camera.position.set(gx, gy + 550.0, gz);
            eng.target.set(gx, gy + 540.0, gz - 120.0);
            eng.camera.lookAt(eng.target);
        }"""
    )
    page.wait_for_timeout(150)
    p0_high = page.evaluate("() => window.dalatEngine.camera.position.toArray()")
    page.keyboard.down("KeyW")
    page.wait_for_timeout(350)
    page.keyboard.up("KeyW")
    page.wait_for_timeout(250)
    p1_high = page.evaluate("() => window.dalatEngine.camera.position.toArray()")
    high_dist = math.hypot(p1_high[0] - p0_high[0], p1_high[1] - p0_high[1], p1_high[2] - p0_high[2])
    ux["fly_low_dist_m"] = round(low_dist, 2)
    ux["fly_high_dist_m"] = round(high_dist, 2)

    # 4c. Chống chui đất trên đồi cao Nhà thờ Con Gà (giữ Q)
    page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            const gx = -830, gz = 410;
            const gy = eng.sampleGroundY(gx, gz, true);
            eng.camera.position.set(gx, gy + 5.0, gz);
            eng.target.set(gx, gy + 5.0, gz - 40.0);
            eng.camera.lookAt(eng.target);
        }"""
    )
    page.keyboard.down("KeyQ")
    page.wait_for_timeout(450)
    page.keyboard.up("KeyQ")
    page.wait_for_timeout(150)
    hill_check = page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            const gy = eng.sampleGroundY(eng.camera.position.x, eng.camera.position.z, true);
            return { camY: eng.camera.position.y, groundY: gy, clearance: eng.camera.position.y - gy };
        }"""
    )
    ux["hill_ground_check"] = {k: round(float(v), 2) for k, v in hill_check.items()}

    # 4d. Cho phép hạ xuống thung lũng y < 0 tại Hồ Tuyền Lâm / Datanla (giữ Q)
    page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            eng.camera.position.set(-510, 10.0, 4716.0);
            eng.target.set(-510, -40.0, 4660.0);
            eng.camera.lookAt(eng.target);
            eng.streamer.updateCameraLod(eng.camera.position);
        }"""
    )
    _wait_ready_all(page, timeout_ms=20000)
    page.evaluate("() => { window.dalatEngine.camera.position.y = -25.0; window.dalatEngine.clampCameraAboveGround(1.65); }")
    valley_y = float(page.evaluate("() => window.dalatEngine.camera.position.y"))
    ux["valley_below_zero_y"] = round(valley_y, 2)

    # 5. Chế độ Dạo bộ V (+1.75m), Nhãn L, La bàn Bắc–Nam
    page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            eng.camera.position.set(-555, 20, -182);
            eng.target.set(-485, 5, -172);
            eng.camera.lookAt(eng.target);
        }"""
    )
    page.wait_for_timeout(150)
    page.keyboard.press("KeyV")
    page.wait_for_timeout(650)
    walk_on = page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            const gy = eng.sampleGroundY(eng.camera.position.x, eng.camera.position.z, true);
            return { walkMode: eng.walkMode, eyeDelta: eng.camera.position.y - gy };
        }"""
    )
    page.keyboard.down("KeyW")
    page.wait_for_timeout(280)
    page.keyboard.up("KeyW")
    page.wait_for_timeout(120)
    walk_after_move = page.evaluate(
        """() => {
            const eng = window.dalatEngine;
            const gy = eng.sampleGroundY(eng.camera.position.x, eng.camera.position.z, true);
            return { eyeDelta: eng.camera.position.y - gy };
        }"""
    )
    page.keyboard.press("KeyV")
    page.wait_for_timeout(150)
    walk_off = bool(page.evaluate("() => window.dalatEngine.walkMode"))
    ux["walk_mode"] = {
        "enabled_ok": bool(walk_on["walkMode"]),
        "eye_delta_m": round(float(walk_on["eyeDelta"]), 2),
        "after_walk_delta_m": round(float(walk_after_move["eyeDelta"]), 2),
        "disabled_ok": not walk_off,
    }

    # Toggle nhãn L
    lbl_init = bool(page.evaluate("() => window.dalatEngine.streamer.labelsVisible"))
    page.keyboard.press("KeyL")
    lbl_toggled = bool(page.evaluate("() => window.dalatEngine.streamer.labelsVisible"))
    page.keyboard.press("KeyL")
    lbl_restored = bool(page.evaluate("() => window.dalatEngine.streamer.labelsVisible"))
    ux["label_toggle_ok"] = lbl_init and (not lbl_toggled) and lbl_restored

    # Click La bàn quay về Bắc
    page.locator("#compass-widget").click()
    page.wait_for_timeout(680)
    az_after = float(
        page.evaluate(
            """() => {
                const d = new THREE.Vector3();
                window.dalatEngine.camera.getWorldDirection(d);
                return Math.abs(Math.atan2(d.x, -d.z));
            }"""
        )
    )
    ux["compass_north_azim_rad"] = round(az_after, 4)

    # 6. Chuyển SketchUp -> MMB Orbit + Ctrl+1 + F4 + F2 -> quay lại default
    page.evaluate("() => window.dalatEngine.sketchup.setMode('sketchup', true)")
    page.wait_for_timeout(200)
    su_mode = bool(page.evaluate("() => window.dalatEngine.sketchup.isSketchupMode()"))
    page.mouse.move(720, 450)
    page.mouse.down(button="middle")
    page.mouse.move(790, 430, steps=4)
    page.mouse.up(button="middle")
    page.keyboard.press("F4")
    page.wait_for_timeout(120)
    su_style_f4 = page.evaluate("() => window.dalatEngine.sketchup.faceStyle")
    page.keyboard.press("F2")
    page.wait_for_timeout(120)
    page.keyboard.press("Control+1")
    page.wait_for_timeout(550)
    page.evaluate("() => window.dalatEngine.sketchup.setMode('default', true)")
    cam_up_y = float(page.evaluate("() => window.dalatEngine.camera.up.y"))
    ux["cam_up_y_after_top_view"] = round(cam_up_y, 4)
    ux["sketchup_ok"] = su_mode and su_style_f4 == "monochrome"

    # Kiểm tra các assertions UX
    checks = {
        "zero_realloc_during_interact": ux["total_interact_rt_realloc_delta"] == 0,
        "wheel_zoomed": ux["wheel_moved_m"] > 2.0,
        "dblclick_moved_closer": ux["dblclick_dist_after"] < ux["dblclick_dist_before"] * 0.75,
        "adaptive_fly_speed": ux["fly_high_dist_m"] > ux["fly_low_dist_m"] * 2.5,
        "no_ground_clip_hill": ux["hill_ground_check"]["clearance"] >= 1.5,
        "allow_below_zero_valley": ux["valley_below_zero_y"] < 0.0,
        "walk_mode_ok": ux["walk_mode"]["enabled_ok"] and ux["walk_mode"]["disabled_ok"] and (1.3 <= ux["walk_mode"]["eye_delta_m"] <= 2.2),
        "label_toggle_ok": ux["label_toggle_ok"],
        "compass_north_ok": ux["compass_north_azim_rad"] < 0.08,
        "sketchup_ok": ux["sketchup_ok"],
        "camera_up_restored_after_top_view": abs(cam_up_y - 1.0) < 0.01,
    }
    ux["checks"] = checks
    ux["passed"] = all(checks.values())
    return ux


def run_v25_audit(out_dir: pathlib.Path) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    shots = build_v25_shots()

    srv, port = qa_playwright_gate.start_static_server(ROOT)
    base_url = f"http://127.0.0.1:{port}/index.html"

    page_errors: list[str] = []
    console_errors: list[str] = []
    http_errors: list[dict[str, Any]] = []
    shot_results: list[dict[str, Any]] = []
    captured_sheet: list[tuple[str, pathlib.Path]] = []
    ux_result: dict[str, Any] = {}

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=qa_playwright_gate.CHROME_PATH,
                headless=True,
                args=[
                    "--headless=new",
                    "--use-angle=d3d11",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                    "--no-sandbox",
                    "--disable-gpu-sandbox",
                    "--window-position=-32000,-32000",
                ],
            )
            try:
                # 1. Desktop context (1440x900) — UX tests + 9 desktop shots
                ctx_d = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
                page = ctx_d.new_page()

                def _attach(pg: Any, tag: str) -> None:
                    pg.on("pageerror", lambda err: page_errors.append(f"[{tag}] {err}"))
                    pg.on("console", lambda m: console_errors.append(f"[{tag}] {m.text}") if m.type == "error" else None)
                    pg.on("response", lambda r: http_errors.append({"tag": tag, "status": r.status, "url": r.url}) if r.status >= 400 and r.url.startswith(f"http://127.0.0.1:{port}") else None)

                _attach(page, "1440x900")
                page.goto(base_url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_function("() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)", timeout=45000)
                _wait_ready_all(page, timeout_ms=30000)
                page.wait_for_timeout(900)

                ux_result = run_ux_interactive_tests(page)

                for s in [x for x in shots if x["width"] > 480]:
                    page.evaluate(
                        """(cfg) => {
                            const eng = window.dalatEngine;
                            if (eng.walkMode) eng.setWalkMode(false, true);
                            if (eng.sketchup && eng.sketchup.isSketchupMode()) eng.sketchup.setMode('default', true);
                            if (eng.minimapHud && typeof eng.minimapHud.hideLandmarkPopup === 'function') eng.minimapHud.hideLandmarkPopup();
                            if (cfg.quality) eng.setQualityPreset(cfg.quality);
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
                    _wait_ready_all(page, timeout_ms=25000)
                    page.wait_for_timeout(1100)
                    perf = _measure_perf(page)
                    png = page.screenshot(type="png")
                    im = Image.open(io.BytesIO(png)).convert("RGB")
                    out_jpg = out_dir / f"{s['id']}.jpg"
                    qa_playwright_gate.save_jpg_444(im, out_jpg, quality=95)
                    captured_sheet.append((f"{s['id']} | {perf['fps_measured']}fps | {perf['draw_calls']}dc", out_jpg))
                    shot_results.append({"id": s["id"], "width": s["width"], "height": s["height"], **perf, "jpg": str(out_jpg)})
                ctx_d.close()

                # 2. Mobile context (390x844)
                for s in [x for x in shots if x["width"] <= 480]:
                    ctx_m = browser.new_context(viewport={"width": s["width"], "height": s["height"]}, device_scale_factor=2, is_mobile=True, has_touch=True)
                    pm = ctx_m.new_page()
                    _attach(pm, f"{s['width']}x{s['height']}")
                    pm.goto(base_url, wait_until="domcontentloaded", timeout=30000)
                    pm.wait_for_function("() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)", timeout=45000)
                    _wait_ready_all(pm, timeout_ms=28000)
                    pm.evaluate(
                        """(cfg) => {
                            const eng = window.dalatEngine;
                            if (cfg.quality) eng.setQualityPreset(cfg.quality);
                            if (cfg.climate) eng.applyClimate(cfg.climate);
                            if (cfg.fog_pct != null) eng.setFogDensityPercent(cfg.fog_pct);
                            eng.camera.position.fromArray(cfg.position);
                            eng.target.fromArray(cfg.target);
                            eng.camera.lookAt(eng.target);
                            eng.streamer.updateCameraLod(eng.camera.position);
                            if (eng.realtime) eng.realtime.markShadowDirty();
                        }""",
                        s,
                    )
                    _wait_ready_all(pm, timeout_ms=22000)
                    pm.wait_for_timeout(1100)
                    perf = _measure_perf(pm)
                    png = pm.screenshot(type="png")
                    im = Image.open(io.BytesIO(png)).convert("RGB")
                    out_jpg = out_dir / f"{s['id']}.jpg"
                    qa_playwright_gate.save_jpg_444(im, out_jpg, quality=95)
                    captured_sheet.append((f"{s['id']} | {perf['fps_measured']}fps | {perf['draw_calls']}dc", out_jpg))
                    shot_results.append({"id": s["id"], "width": s["width"], "height": s["height"], **perf, "jpg": str(out_jpg)})
                    ctx_m.close()
            finally:
                browser.close()
    finally:
        _close_server_safe(srv)

    sheet_path = out_dir / "contact_sheet_v25.jpg"
    qa_playwright_gate.build_contact_sheet(captured_sheet, sheet_path, cols=2, target_w=1920)

    fps_vals = [r["fps_measured"] for r in shot_results]
    gl_errs = [r["gl_error"] for r in shot_results if r["gl_error"] != 0]
    passed = (
        len(page_errors) == 0
        and len(console_errors) == 0
        and len(http_errors) == 0
        and len(gl_errs) == 0
        and bool(ux_result.get("passed"))
        and len(shot_results) == len(shots)
        and (min(fps_vals) >= 45 if fps_vals else False)
    )
    report = {
        "passed": passed,
        "ux_tests": ux_result,
        "fps_min": min(fps_vals) if fps_vals else 0,
        "fps_max": max(fps_vals) if fps_vals else 0,
        "page_errors": page_errors,
        "console_errors": console_errors,
        "http_errors": http_errors,
        "gl_errors": gl_errs,
        "shots": shot_results,
        "contact_sheet": str(sheet_path),
    }
    report_path = out_dir / "qa_report_v25.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    args = ap.parse_args()
    if args.dry_run:
        shots = build_v25_shots()
        print(f"DRY_RUN OK: {len(shots)} shots ready.")
        for s in shots:
            print(" ", s["id"], s["position"], "->", s["target"])
        return 0
    rep = run_v25_audit(pathlib.Path(args.out_dir))
    return 0 if rep.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
