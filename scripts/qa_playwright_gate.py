#!/usr/bin/env python3
"""
qa_playwright_gate.py — Cổng Kiểm Định Thị Giác Realtime WebGL & GitHub Pages
Dự án: DALAT_3D_SIMULATION
- Chạy Chrome cục bộ ở chế độ headless hoàn toàn (--headless=new, không chiếm chuột/focus)
- Phục vụ tĩnh repo D:\dalat-3d-simulation có hỗ trợ Range & MIME chuẩn .glb/.json
- Kiểm tra 0 pageerror, 0 console.error, 0 HTTP >= 400, 0 WebGL getError, đo FPS / Draw Calls / Triangles
- Chụp ảnh chuẩn JPEG Q95 4:4:4 (subsampling=0), tạo cặp đối chiếu 1-1 (*_1_BEFORE.jpg / *_2_AFTER.jpg) & contact_sheet.jpg
- Kiểm tra trạng thái build GitHub Pages qua token trong Git Credential Manager (không in token ra log)
"""
from __future__ import annotations

import argparse
import functools
import http.server
import io
import json
import mimetypes
import os
import pathlib
import re
import socketserver
import subprocess
import sys
import threading
import time
import urllib.request
from typing import Any

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
DEFAULT_QA_DIR = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\OUTPUT\01_SAN_PHAM_TRUC_QUAN\dalat_24x7_qa")

MIME_EXTRA = {
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
    ".json": "application/json; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}


class QuietRangeHandler(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def guess_type(self, path):
        ext = pathlib.Path(path).suffix.lower()
        if ext in MIME_EXTRA:
            return MIME_EXTRA[ext]
        return super().guess_type(path)

    def log_message(self, format, *args):
        return

    def end_headers(self):
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        path_str = self.translate_path(self.path)
        fp = pathlib.Path(path_str)
        if fp.is_dir():
            fp = fp / "index.html"
        if not fp.exists() or not fp.is_file():
            self.send_error(404, "File not found")
            return
        size = fp.stat().st_size
        range_hdr = self.headers.get("Range")
        ctype = self.guess_type(str(fp))
        if range_hdr and range_hdr.startswith("bytes="):
            m = re.match(r"bytes=(\d+)-(\d*)", range_hdr.strip())
            if m:
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
                end = min(end, size - 1)
                if start <= end and start < size:
                    length = end - start + 1
                    self.send_response(206)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.send_header("Content-Length", str(length))
                    self.end_headers()
                    with open(fp, "rb") as f:
                        f.seek(start)
                        remaining = length
                        while remaining > 0:
                            chunk = f.read(min(65536, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                    return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.end_headers()
        with open(fp, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def start_static_server(root_dir: pathlib.Path):
    handler = functools.partial(QuietRangeHandler, directory=str(root_dir))
    srv = ThreadedTCPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def save_jpg_444(img: Image.Image, out_path: pathlib.Path, quality: int = 95) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="JPEG", quality=quality, subsampling=0, optimize=True)


def build_contact_sheet(image_paths: list[tuple[str, pathlib.Path]], out_path: pathlib.Path, cols: int = 2, target_w: int = 1800) -> None:
    if not image_paths:
        return
    loaded = []
    for label, p in image_paths:
        if p.exists():
            loaded.append((label, Image.open(p).convert("RGB")))
    if not loaded:
        return
    rows = (len(loaded) + cols - 1) // cols
    cell_w = target_w // cols
    sample_w, sample_h = loaded[0][1].size
    cell_h = max(220, int(round(cell_w * sample_h / max(1, sample_w))))
    header_h = 30
    sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + header_h)), (14, 18, 26))
    draw = ImageDraw.Draw(sheet)
    for idx, (label, im) in enumerate(loaded):
        r = idx // cols
        c = idx % cols
        x0 = c * cell_w
        y0 = r * (cell_h + header_h)
        # Giữ đúng tỷ lệ gốc (letterbox) để không bóp méo ảnh Mobile 390x844
        iw, ih = im.size
        scale = min(cell_w / max(1, iw), cell_h / max(1, ih))
        rw, rh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
        resized = im.resize((rw, rh), Image.Resampling.LANCZOS)
        ox = x0 + (cell_w - rw) // 2
        oy = y0 + header_h + (cell_h - rh) // 2
        sheet.paste(resized, (ox, oy))
        draw.rectangle([x0, y0, x0 + cell_w - 1, y0 + header_h - 1], fill=(22, 30, 44))
        draw.text((x0 + 10, y0 + 8), label[:72], fill=(235, 242, 250))
    save_jpg_444(sheet, out_path, quality=95)


def make_1to1_blink_pair(before_path: pathlib.Path, after_path: pathlib.Path, out_dir: pathlib.Path, stem: str) -> tuple[pathlib.Path, pathlib.Path] | None:
    if not before_path.exists() or not after_path.exists():
        return None
    b_im = Image.open(before_path).convert("RGB")
    a_im = Image.open(after_path).convert("RGB")
    if b_im.size != a_im.size:
        b_im = b_im.resize(a_im.size, Image.Resampling.LANCZOS)
    p1 = out_dir / f"{stem}_1_BEFORE.jpg"
    p2 = out_dir / f"{stem}_2_AFTER.jpg"
    save_jpg_444(b_im, p1, quality=95)
    save_jpg_444(a_im, p2, quality=95)
    return p1, p2


def check_github_pages_status() -> dict[str, Any]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    token = ""
    try:
        proc = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\npath=aiswavietnam-lab/dalat-3d-simulation.git\n\n",
            text=True,
            capture_output=True,
            timeout=10,
            env=env,
        )
        for line in proc.stdout.splitlines():
            if line.startswith("password="):
                token = line.split("=", 1)[1].strip()
                break
    except Exception:
        pass
    headers = {"User-Agent": "Dalat3D-QA", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        "https://api.github.com/repos/aiswavietnam-lab/dalat-3d-simulation/pages/builds/latest",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8"))
        return {
            "status": d.get("status"),
            "commit": d.get("commit"),
            "created_at": d.get("created_at"),
            "updated_at": d.get("updated_at"),
            "error": d.get("error"),
        }
    except Exception as exc:
        return {"status": "unknown", "error": str(exc)}


def run_visual_qa(
    tag: str,
    out_dir: pathlib.Path,
    shots: list[dict[str, Any]],
    compare_before_dir: pathlib.Path | None = None,
) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    srv, port = start_static_server(ROOT)
    base_url = f"http://127.0.0.1:{port}/index.html"

    page_errors: list[str] = []
    console_errors: list[str] = []
    http_errors: list[dict[str, Any]] = []
    shot_results: list[dict[str, Any]] = []
    captured_for_sheet: list[tuple[str, pathlib.Path]] = []

    is_windows = os.name == "nt"
    raf_init_script = """
    (() => {
      const origRAF = window.requestAnimationFrame.bind(window);
      window.__QA_PAUSE_RAF = true;
      window.__QA_PAUSED_CBS = [];
      window.requestAnimationFrame = function (cb) {
        if (window.__QA_PAUSE_RAF) {
          window.__QA_PAUSED_CBS.push(cb);
          return 0;
        }
        return origRAF(cb);
      };
      window.__QA_SET_PAUSED = function (paused) {
        window.__QA_PAUSE_RAF = Boolean(paused);
        if (!paused && window.__QA_PAUSED_CBS.length > 0) {
          const q = window.__QA_PAUSED_CBS.splice(0, window.__QA_PAUSED_CBS.length);
          for (const fn of q) origRAF(fn);
        }
      };
      window.__QA_STEP_AND_FINISH = function (syncGpu = true) {
        return new Promise((resolve) => {
          const runBatch = () => {
            window.__QA_PAUSE_RAF = true;
            const cbs = window.__QA_PAUSED_CBS.splice(0, window.__QA_PAUSED_CBS.length);
            const eng = window.dalatEngine;
            const gl = eng && eng.renderer ? eng.renderer.getContext() : null;
            const t0 = performance.now();
            for (const fn of cbs) {
              try { fn(t0); } catch (e) { console.error(e); }
            }
            const tCpuEnd = performance.now();
            if (gl && syncGpu) {
              gl.flush();
              gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
            }
            const tGpuEnd = performance.now();
            resolve({
              cbs_run: cbs.length,
              cpu_submit_ms: Math.round((tCpuEnd - t0) * 10) / 10,
              total_frame_ms: Math.round((tGpuEnd - t0) * 10) / 10,
            });
          };
          if (window.__QA_PAUSED_CBS.length > 0) {
            origRAF(runBatch);
          } else {
            window.__QA_PAUSE_RAF = false;
            origRAF(() => {
              window.__QA_PAUSE_RAF = true;
              setTimeout(() => {
                if (window.__QA_PAUSED_CBS.length > 0) {
                  origRAF(runBatch);
                } else {
                  const eng = window.dalatEngine;
                  const gl = eng && eng.renderer ? eng.renderer.getContext() : null;
                  const t0 = performance.now();
                  if (gl && syncGpu) {
                    gl.flush();
                    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
                  }
                  const t1 = performance.now();
                  resolve({ cbs_run: 0, cpu_submit_ms: 0, total_frame_ms: Math.round((t1 - t0) * 10) / 10 });
                }
              }, 0);
            });
          }
        });
      };
    })();
    """

    try:
        with sync_playwright() as p:
            if is_windows:
                browser = p.chromium.launch(
                    executable_path=CHROME_PATH,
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
            else:
                browser = p.chromium.launch(
                    headless=True,
                    args=[
                        "--use-gl=angle",
                        "--use-angle=swiftshader",
                        "--enable-webgl",
                        "--ignore-gpu-blocklist",
                        "--no-sandbox",
                        "--disable-gpu-sandbox",
                    ],
                )
            try:
                # Nhóm shot theo kích thước viewport để tái sử dụng context hiệu quả
                by_vp: dict[tuple[int, int], list[dict[str, Any]]] = {}
                for s in shots:
                    vp = (int(s.get("width", 1440)), int(s.get("height", 900)))
                    by_vp.setdefault(vp, []).append(s)

                for (vw, vh), vp_shots in by_vp.items():
                    is_mobile = vw <= 480
                    if is_windows:
                        context = browser.new_context(
                            viewport={"width": vw, "height": vh},
                            device_scale_factor=2 if is_mobile else 1,
                            is_mobile=is_mobile,
                            has_touch=is_mobile,
                        )
                    else:
                        context = browser.new_context(
                            viewport={"width": vw, "height": vh},
                            device_scale_factor=2 if is_mobile else 1,
                            is_mobile=is_mobile,
                            has_touch=is_mobile,
                            service_workers="block",
                        )
                        context.add_init_script(raf_init_script)
                    page = context.new_page()

                    def on_pageerror(err):
                        page_errors.append(f"[{vw}x{vh}] {err}")

                    def on_console(msg):
                        if msg.type == "error":
                            txt = msg.text
                            if "shader" in txt.lower() or "webgl" in txt.lower() or "error" in txt.lower():
                                console_errors.append(f"[{vw}x{vh}] {txt}")

                    def on_response(resp):
                        if resp.status >= 400 and resp.url.startswith(f"http://127.0.0.1:{port}"):
                            http_errors.append({"status": resp.status, "url": resp.url})

                    page.on("pageerror", on_pageerror)
                    page.on("console", on_console)
                    page.on("response", on_response)

                    t_nav = time.time()
                    page.goto(base_url, wait_until="domcontentloaded", timeout=60000 if not is_windows else 30000)
                    page.wait_for_function(
                        "() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)",
                        polling="raf" if is_windows else 400,
                        timeout=120000 if not is_windows else 45000,
                    )
                    core_ready_ms = round((time.time() - t_nav) * 1000.0, 1)

                    # Chờ stream queue của RING_0 ổn định
                    page.wait_for_function(
                        """() => {
                            const s = window.dalatEngine && window.dalatEngine.streamer;
                            if (!s) return false;
                            if (typeof s.flushPendingCommits === 'function') s.flushPendingCommits(Infinity, 999);
                            const active = s._activeStreams || 0;
                            const q = (s._streamQueue && s._streamQueue.length) || 0;
                            const pc = (s._pendingCommits && s._pendingCommits.length) || 0;
                            return active === 0 && q === 0 && pc === 0;
                        }""",
                        polling="raf" if is_windows else 300,
                        timeout=60000 if not is_windows else 25000,
                    )
                    if is_windows:
                        page.wait_for_timeout(1200)

                    for s in vp_shots:
                        shot_id = s["id"]
                        climate = s.get("climate", "early_mist")
                        quality = s.get("quality", "balanced")
                        preset_id = s.get("preset_id")
                        cam_pos = s.get("position")
                        cam_tgt = s.get("target")
                        solar_hour = s.get("solar_hour")
                        fog_pct = s.get("fog_pct")
                        hide_panel = s.get("hide_panel", True)

                        page.evaluate(
                            """async (cfg) => {
                                const eng = window.dalatEngine;
                                if (!eng) return;
                                if (cfg.quality && eng.setQualityPreset) eng.setQualityPreset(cfg.quality);
                                if (cfg.climate && eng.applyClimate) eng.applyClimate(cfg.climate);
                                if (cfg.solar_hour != null && typeof eng.setSolarHour === 'function') {
                                    eng.setSolarHour(cfg.solar_hour);
                                }
                                if (cfg.fog_pct != null && typeof eng.setFogDensityPercent === 'function') {
                                    eng.setFogDensityPercent(cfg.fog_pct);
                                }
                                if (cfg.preset_id && Array.isArray(eng.cameraPresets)) {
                                    const pr = eng.cameraPresets.find(x => x.id === cfg.preset_id);
                                    if (pr) {
                                        const p = pr.position_gltf || pr.camera_pos_gltf;
                                        const t = pr.target_gltf || pr.look_at_gltf;
                                        if (p && t) {
                                            eng.camera.position.fromArray(p);
                                            eng.target.fromArray(t);
                                            eng.camera.fov = pr.fov || pr.fov_deg || 48;
                                            eng.camera.updateProjectionMatrix();
                                            eng.camera.lookAt(eng.target);
                                        }
                                    }
                                }
                                if (Array.isArray(cfg.cam_pos) && Array.isArray(cfg.cam_tgt)) {
                                    eng.camera.position.fromArray(cfg.cam_pos);
                                    eng.target.fromArray(cfg.cam_tgt);
                                    eng.camera.lookAt(eng.target);
                                }
                                eng.flightAnim = null;
                                if (eng.streamer) eng.streamer.updateCameraLod(eng.camera.position);
                                if (eng.realtime) {
                                    if (typeof eng.realtime.setForceSettled === 'function') eng.realtime.setForceSettled();
                                    eng.realtime.markShadowDirty(true);
                                }
                                const panel = document.getElementById('control-panel');
                                if (panel) {
                                    panel.classList.toggle('collapsed', Boolean(cfg.hide_panel));
                                }
                            }""",
                            {
                                "climate": climate,
                                "quality": quality,
                                "preset_id": preset_id,
                                "cam_pos": cam_pos,
                                "cam_tgt": cam_tgt,
                                "solar_hour": solar_hour,
                                "fog_pct": fog_pct,
                                "hide_panel": hide_panel,
                            },
                        )

                        # Đợi stream lại nếu bay sang vùng mới + ổn định khung hình
                        try:
                            page.wait_for_function(
                                """() => {
                                    const s = window.dalatEngine && window.dalatEngine.streamer;
                                    if (!s) return true;
                                    if (typeof s.flushPendingCommits === 'function') s.flushPendingCommits(Infinity, 999);
                                    return (s._activeStreams || 0) === 0 && ((s._streamQueue && s._streamQueue.length) || 0) === 0 && ((s._pendingCommits && s._pendingCommits.length) || 0) === 0;
                                }""",
                                polling="raf" if is_windows else 300,
                                timeout=60000 if not is_windows else 22000,
                            )
                        except Exception:
                            pass
                        if is_windows:
                            page.wait_for_timeout(1400)
                            # Đo FPS thực tế trong ~900ms & thông số GPU
                            metrics = page.evaluate(
                                """() => new Promise((resolve) => {
                                    const eng = window.dalatEngine;
                                    const info = eng && eng.renderer ? eng.renderer.info : null;
                                    const gl = eng && eng.renderer ? eng.renderer.getContext() : null;
                                    let frames = 0;
                                    const t0 = performance.now();
                                    function step() {
                                        frames++;
                                        const dt = performance.now() - t0;
                                        if (dt >= 900) {
                                            const fps = Math.round((frames * 1000) / dt);
                                            const glErr = gl ? gl.getError() : 0;
                                            const rt = eng && eng.realtime ? eng.realtime : null;
                                            const calls = rt && rt._lastSceneCalls ? rt._lastSceneCalls : (info ? info.render.calls : -1);
                                            const tris = rt && rt._lastSceneTriangles ? rt._lastSceneTriangles : (info ? info.render.triangles : -1);
                                            resolve({
                                                fps_measured: fps,
                                                fps_hud: rt ? rt.currentFps : fps,
                                                dpr: rt ? rt.currentDpr : (window.devicePixelRatio || 1),
                                                draw_calls: calls,
                                                triangles: tris,
                                                textures: info ? info.memory.textures : -1,
                                                geometries: info ? info.memory.geometries : -1,
                                                gl_error: glErr,
                                            });
                                        } else {
                                            requestAnimationFrame(step);
                                        }
                                    }
                                    requestAnimationFrame(step);
                                })"""
                            )
                            png_bytes = page.screenshot(type="png")
                        else:
                            page.evaluate("() => window.__QA_SET_PAUSED(true)")
                            _ = page.evaluate("() => window.__QA_STEP_AND_FINISH(true)")
                            f1 = page.evaluate("() => window.__QA_STEP_AND_FINISH(true)")
                            metrics = page.evaluate(
                                """(f1) => {
                                    const eng = window.dalatEngine;
                                    const info = eng && eng.renderer ? eng.renderer.info : null;
                                    const gl = eng && eng.renderer ? eng.renderer.getContext() : null;
                                    const rt = eng && eng.realtime ? eng.realtime : null;
                                    const calls = rt && rt._lastSceneCalls ? rt._lastSceneCalls : (info ? info.render.calls : -1);
                                    const tris = rt && rt._lastSceneTriangles ? rt._lastSceneTriangles : (info ? info.render.triangles : -1);
                                    const totalMs = Math.max(1.0, Number(f1 && f1.total_frame_ms) || 1000.0);
                                    const fps = Math.round((1000.0 / totalMs) * 100) / 100;
                                    return {
                                        fps_measured: fps,
                                        cpu_submit_ms: Math.round((Number(f1 && f1.cpu_submit_ms) || 0) * 10) / 10,
                                        avg_frame_ms: Math.round(totalMs * 10) / 10,
                                        fps_hud: rt ? rt.currentFps : fps,
                                        dpr: rt ? rt.currentDpr : (window.devicePixelRatio || 1),
                                        draw_calls: calls,
                                        triangles: tris,
                                        textures: info ? info.memory.textures : -1,
                                        geometries: info ? info.memory.geometries : -1,
                                        gl_error: gl ? gl.getError() : 0,
                                    };
                                }""",
                                f1,
                            )
                            png_bytes = page.screenshot(type="png", timeout=30000)

                        im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
                        out_jpg = out_dir / f"{shot_id}.jpg"
                        save_jpg_444(im, out_jpg, quality=95)
                        captured_for_sheet.append((f"{shot_id} | {metrics['fps_measured']}fps | {metrics['draw_calls']}dc", out_jpg))

                        if compare_before_dir:
                            prev_jpg = compare_before_dir / f"{shot_id}.jpg"
                            if prev_jpg.exists():
                                make_1to1_blink_pair(prev_jpg, out_jpg, out_dir / "compare_1to1", shot_id)

                        shot_results.append(
                            {
                                "id": shot_id,
                                "viewport": f"{vw}x{vh}",
                                "climate": climate,
                                "quality": quality,
                                "core_ready_ms": core_ready_ms,
                                "file": str(out_jpg),
                                **metrics,
                            }
                        )
                    context.close()
            finally:
                browser.close()
    finally:
        srv.shutdown()
        srv.server_close()

    sheet_path = out_dir / f"contact_sheet_{tag}.jpg"
    build_contact_sheet(captured_for_sheet, sheet_path, cols=2, target_w=1800)

    gl_errors = [s["gl_error"] for s in shot_results if s.get("gl_error", 0) != 0]
    passed = (len(page_errors) == 0 and len(console_errors) == 0 and len(http_errors) == 0 and len(gl_errors) == 0)

    summary = {
        "tag": tag,
        "passed": passed,
        "page_errors": page_errors,
        "console_errors": console_errors,
        "http_errors": http_errors,
        "gl_errors": gl_errors,
        "contact_sheet": str(sheet_path),
        "shots": shot_results,
    }
    (out_dir / f"qa_report_{tag}.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


DEFAULT_BASELINE_SHOTS = [
    {"id": "01_overview_early_mist", "preset_id": "overview_xuan_huong", "climate": "early_mist", "quality": "balanced", "width": 1440, "height": 900},
    {"id": "02_lam_vien_noon", "preset_id": "quang_truong_lam_vien", "climate": "highland_noon", "quality": "ultra", "width": 1440, "height": 900},
    {"id": "03_hxh_sunset", "preset_id": "overview_xuan_huong", "climate": "sunset_lake", "quality": "ultra", "width": 1440, "height": 900},
    {"id": "04_lam_vien_night", "preset_id": "quang_truong_lam_vien", "climate": "mountain_night", "quality": "ultra", "width": 1440, "height": 900},
    {"id": "05_cho_dalat_day", "preset_id": "cho_da_lat_hoa_binh", "climate": "highland_noon", "quality": "balanced", "width": 1440, "height": 900},
    {"id": "06_mobile_overview", "preset_id": "overview_xuan_huong", "climate": "early_mist", "quality": "balanced", "width": 390, "height": 844},
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="baseline")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--compare-before-dir", default="")
    ap.add_argument("--shots-json", default="")
    ap.add_argument("--check-pages", action="store_true")
    args = ap.parse_args()

    if args.check_pages:
        res = check_github_pages_status()
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("status") != "errored" else 1

    out_dir = pathlib.Path(args.out_dir) if args.out_dir else DEFAULT_QA_DIR / args.tag
    compare_dir = pathlib.Path(args.compare_before_dir) if args.compare_before_dir else None
    shots = json.loads(pathlib.Path(args.shots_json).read_text(encoding="utf-8")) if args.shots_json else DEFAULT_BASELINE_SHOTS

    summary = run_visual_qa(args.tag, out_dir, shots, compare_before_dir=compare_dir)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
