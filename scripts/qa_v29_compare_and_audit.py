#!/usr/bin/env python3
r"""
qa_v29_compare_and_audit.py — Kiểm Định Đối Chiếu 1-1 (v2.9 vs v2.7/f50ac98) & Cận Cảnh Chi Tiết v2.9
========================================================================================================
Phần A — Chụp 5 cặp đối chiếu 1-1 (v2.7/f50ac98 TRƯỚC vs v2.9/working tree SAU, 0.0 px shift):
  - Dùng Git-Overlay HTTP Server (đọc trực tiếp tree f50ac98 với git diff + 404 cho file mới, hỗ trợ Range & MIME)
    cho bản BEFORE (v2.7), và start_static_server(ROOT) cho bản AFTER (v2.9), chặn sw.js bằng service_workers="block".
  - Xuất 10 ảnh .jpg Q95 4:4:4 (*_1_BEFORE.jpg / *_2_AFTER.jpg) + contact_sheet_5pairs_1to1_v29.jpg (<= 2560 px)
    vào BOTH:
      + D:\MAA\DALAT_3D_SIMULATION\OUTPUT\01_SAN_PHAM_TRUC_QUAN\COMPARE_1TO1_V29_VS_V27\
      + C:\Users\Admin\.gemini\antigravity\brain\b2693af0-e57c-4165-8e06-00ceb03f791e\review\compare_1to1_v29\
Phần B — Chụp 8 góc cận cảnh chi tiết mới v2.9 & ghép contact_sheet_v29_closeups.jpg (<= 2560 px):
  - Lưu vào D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\qa_v29_audit\
  - Chép contact_sheet_v29_closeups.jpg & contact_sheet_5pairs_1to1_v29.jpg sang BOTH:
      + C:\Users\Admin\.gemini\antigravity\brain\b2693af0-e57c-4165-8e06-00ceb03f791e\review\compare_1to1_v29\
      + C:\Users\Admin\.gemini\antigravity\brain\a93a5ed6-90ec-4647-8db1-a79d0eec7ae0\review\
"""

from __future__ import annotations

import argparse
import functools
import http.server
import io
import json
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import urllib.parse
from typing import Any

from PIL import Image, ImageDraw

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dalat_v24_shared as v24
import qa_playwright_gate

ROOT = qa_playwright_gate.ROOT
BASE_COMMIT = "f50ac98"

COMPARE_OUT_DIR = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\OUTPUT\01_SAN_PHAM_TRUC_QUAN\COMPARE_1TO1_V29_VS_V27")
CLOSEUP_OUT_DIR = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\qa_v29_audit")
COORD_COMPARE_REVIEW_DIR = pathlib.Path(
    r"C:\Users\Admin\.gemini\antigravity\brain\b2693af0-e57c-4165-8e06-00ceb03f791e\review\compare_1to1_v29"
)
WORKER_REVIEW_DIR = pathlib.Path(
    r"C:\Users\Admin\.gemini\antigravity\brain\a93a5ed6-90ec-4647-8db1-a79d0eec7ae0\review"
)

CHROME_GPU_ARGS = [
    "--headless=new",
    "--use-angle=d3d11",
    "--enable-webgl",
    "--ignore-gpu-blocklist",
    "--no-sandbox",
    "--disable-gpu-sandbox",
    "--window-position=-32000,-32000",
]


def _close_server_safe(srv: Any, timeout: float = 2.0) -> None:
    t = threading.Thread(target=srv.shutdown, daemon=True)
    t.start()
    t.join(timeout=timeout)
    try:
        srv.server_close()
    except Exception:
        pass


def _build_git_overlay_state(commit: str = BASE_COMMIT) -> tuple[set[str], dict[str, bytes]]:
    """
    Lập chỉ mục sai khác giữa working tree hiện tại và commit gốc:
    - hidden_paths: file thêm mới (status A) hoặc untracked -> trả 404 trên server BEFORE.
    - blob_cache: nội dung byte gốc tại commit cho các file bị sửa/xóa (M/D/R).
    """
    hidden_paths: set[str] = set()
    blob_cache: dict[str, bytes] = {}

    diff_proc = subprocess.run(
        ["git", "diff", "--name-status", commit],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    for raw_line in diff_proc.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split("\t")
        status = parts[0]
        if status.startswith("A"):
            hidden_paths.add(parts[1].replace("\\", "/").lstrip("/"))
        elif status.startswith("M") or status.startswith("D"):
            rel = parts[1].replace("\\", "/").lstrip("/")
            blob_cache[rel] = _git_show_bytes(commit, rel)
        elif status.startswith("R") and len(parts) >= 3:
            old_rel = parts[1].replace("\\", "/").lstrip("/")
            new_rel = parts[2].replace("\\", "/").lstrip("/")
            hidden_paths.add(new_rel)
            blob_cache[old_rel] = _git_show_bytes(commit, old_rel)

    untracked_proc = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    for raw_line in untracked_proc.stdout.splitlines():
        rel = raw_line.strip().replace("\\", "/").lstrip("/")
        if rel:
            hidden_paths.add(rel)

    return hidden_paths, blob_cache


def _git_show_bytes(commit: str, rel_posix: str) -> bytes:
    proc = subprocess.run(
        ["git", "show", f"{commit}:{rel_posix}"],
        cwd=str(ROOT),
        capture_output=True,
        check=True,
    )
    return proc.stdout


class GitOverlayRangeHandler(http.server.BaseHTTPRequestHandler):
    """Phục vụ tĩnh commit gốc (f50ac98) kết hợp overlay từ working tree cho các file không đổi."""

    protocol_version = "HTTP/1.1"

    def __init__(self, *args: Any, root_dir: pathlib.Path, hidden_paths: set[str], blob_cache: dict[str, bytes], **kwargs: Any):
        self.root_dir = root_dir
        self.hidden_paths = hidden_paths
        self.blob_cache = blob_cache
        super().__init__(*args, **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _guess_type(self, rel_posix: str) -> str:
        ext = pathlib.Path(rel_posix).suffix.lower()
        if ext in qa_playwright_gate.MIME_EXTRA:
            return qa_playwright_gate.MIME_EXTRA[ext]
        return "application/octet-stream"

    def _resolve_payload(self, url_path: str) -> tuple[str, bytes | pathlib.Path] | None:
        parsed = urllib.parse.urlsplit(url_path)
        clean = urllib.parse.unquote(parsed.path).lstrip("/")
        if not clean or clean.endswith("/"):
            clean = f"{clean}index.html"
        clean_norm = pathlib.PurePosixPath(clean).as_posix().lstrip("./")
        if ".." in clean_norm.split("/"):
            return None
        if clean_norm in self.blob_cache:
            return clean_norm, self.blob_cache[clean_norm]
        if clean_norm in self.hidden_paths:
            return None
        fp = (self.root_dir / clean_norm).resolve()
        try:
            fp.relative_to(self.root_dir.resolve())
        except ValueError:
            return None
        if fp.is_dir():
            fp = fp / "index.html"
            clean_norm = f"{clean_norm.rstrip('/')}/index.html"
            if clean_norm in self.blob_cache:
                return clean_norm, self.blob_cache[clean_norm]
            if clean_norm in self.hidden_paths:
                return None
        if not fp.exists() or not fp.is_file():
            return None
        return clean_norm, fp

    def do_GET(self) -> None:
        resolved = self._resolve_payload(self.path)
        if resolved is None:
            self.send_error(404, "File not found in base commit")
            return
        rel_posix, source = resolved
        ctype = self._guess_type(rel_posix)
        if isinstance(source, bytes):
            size = len(source)
        else:
            size = source.stat().st_size

        range_hdr = self.headers.get("Range")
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
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.send_header("Content-Length", str(length))
                    self.end_headers()
                    if isinstance(source, bytes):
                        self.wfile.write(source[start : end + 1])
                    else:
                        with open(source, "rb") as f:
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
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        if isinstance(source, bytes):
            self.wfile.write(source)
        else:
            with open(source, "rb") as f:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)


def start_git_overlay_server(commit: str = BASE_COMMIT) -> tuple[qa_playwright_gate.ThreadedTCPServer, int]:
    hidden_paths, blob_cache = _build_git_overlay_state(commit)
    handler = functools.partial(
        GitOverlayRangeHandler,
        root_dir=ROOT,
        hidden_paths=hidden_paths,
        blob_cache=blob_cache,
    )
    srv = qa_playwright_gate.ThreadedTCPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def _load_manifests() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    fv_path = ROOT / "assets" / "french_villas" / "french_villas_manifest.json"
    hm_path = ROOT / "assets" / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
    fv_doc = json.loads(fv_path.read_text(encoding="utf-8"))
    hm_doc = json.loads(hm_path.read_text(encoding="utf-8"))
    fv_map = {str(v.get("id")): v for v in fv_doc.get("villas", []) if v.get("id")}
    hm_map = {str(h.get("id")): h for h in hm_doc.get("landmarks_ultra", []) if h.get("id")}
    return fv_map, hm_map


def build_shots_config() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    fv_map, hm_map = _load_manifests()
    sampler = v24.ScopedTerrainSampler(tile_ids=["T_E00_N00", "T_W01_N00", "T_E01_N00", "T_E00_N01", "T_E00_S01"], pad_rings=0)

    def _dem(x: float, z: float) -> float:
        return sampler.sample(x, z)

    # Góc 04 cặp 1-1: nhìn cận cảnh cụm Mường Thanh (ultra_lm_108) + Iris (ultra_lm_136)
    mt_meta = hm_map["ultra_lm_108_muong_thanh_holiday_dalat_hotel_phan_boi_chau"]
    mt_preset = mt_meta.get("camera_preset") or {}
    mt_eye = [float(v) for v in mt_preset.get("eye_gltf", [-535.21, 61.98, -301.72])]
    mt_tgt = [float(v) for v in mt_preset.get("target_gltf", [-594.545, 27.45, -376.371])]
    # Lệch nhẹ target về giữa Mường Thanh (-594.5, -376.4) và Iris (-628.4, -342.6) để lọt trọn cả 2 tòa
    pair4_eye = [round(mt_eye[0] + 10.0, 2), round(mt_eye[1] - 4.0, 2), round(mt_eye[2] + 12.0, 2)]
    pair4_tgt = [-611.0, 28.0, -360.0]

    compare_5_shots: list[dict[str, Any]] = [
        {
            "id": "01_desktop_overview_lighting_terrain",
            "title_vi": "Toàn cảnh Hồ Xuân Hương & Đồi thông (Nắng xiên + Vi chi tiết 550m)",
            "width": 1440,
            "height": 900,
            "is_mobile": False,
            "climate": "highland_noon",
            "fog_pct": 100,
            "quality": "ultra",
            "position": [-620.0, 320.0, 740.0],
            "target": [20.0, 4.0, -100.0],
        },
        {
            "id": "02_thac_datanla_blender_sculpt",
            "title_vi": "Thác Datanla (Điêu khắc Blender 5.3 + Đá bazan + Dòng bọt)",
            "width": 1440,
            "height": 900,
            "is_mobile": False,
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "position": [395.0, -42.0, 4285.0],
            "target": [497.0, -88.0, 4160.0],
        },
        {
            "id": "03_hoa_binh_night_school_lakeside",
            "title_vi": "Khu Hòa Bình & Trường học ven hồ (20:00 Đèn cửa sổ 2700K)",
            "width": 1440,
            "height": 900,
            "is_mobile": False,
            "climate": "mountain_night",
            "solar_hour": 20.0,
            "fog_pct": 100,
            "quality": "ultra",
            "position": [-602.0, round(_dem(-602.0, -242.0) + 11.5, 2), -242.0],
            "target": [-534.0, round(_dem(-534.0, -212.0) + 4.5, 2), -212.0],
        },
        {
            "id": "04_closeup_heroes_villas_yersin",
            "title_vi": "Cận cảnh Mường Thanh & Iris Hotel (Tân Cổ Điển chi tiết v2.9 vs v2.7)",
            "width": 1440,
            "height": 900,
            "is_mobile": False,
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "position": pair4_eye,
            "target": pair4_tgt,
        },
        {
            "id": "05_mobile_390x844_ui_lighting",
            "title_vi": "Giao diện Mobile 390x844 & Ánh sáng Đà Lạt (v2.9 vs v2.7)",
            "width": 390,
            "height": 844,
            "is_mobile": True,
            "climate": "highland_noon",
            "fog_pct": 100,
            "quality": "balanced",
            "position": [-590.0, 145.0, 620.0],
            "target": [-240.0, 12.0, 140.0],
        },
    ]

    # Helper cho camera_preset từ manifest
    def _preset_cam(lm_id: str, dx: float = 58.0, dy: float = 34.0, dz: float = 68.0) -> tuple[list[float], list[float]]:
        meta = hm_map[lm_id]
        pr = meta.get("camera_preset") or {}
        eye = pr.get("eye_gltf")
        tgt = pr.get("target_gltf")
        if eye and tgt:
            return [round(float(v), 2) for v in eye], [round(float(v), 2) for v in tgt]
        gx, gy, gz = [float(v) for v in meta["gltf_position"]]
        return [round(gx + dx, 2), round(gy + dy, 2), round(gz + dz, 2)], [round(gx, 2), round(gy + 8.0, 2), round(gz, 2)]

    yersin_eye, yersin_tgt = _preset_cam("ultra_lm_52_cong_vien_tuong_dai_yersin_bo_ho_xuan_huong")
    pnt_eye, pnt_tgt = _preset_cam("ultra_lm_117_truong_tieu_hoc_phan_nhu_thach_quang_trung_dalat")

    fv_ysn = fv_map["fv_ysn9e_09_yersin_34_savoy_292m2_14m_frontage_chalet"]
    vx, vy, vz = [float(v) for v in fv_ysn["gltf_position"]]
    v_eye = [round(vx + 30.0, 2), round(max(_dem(vx + 30.0, vz + 30.0), vy) + 13.5, 2), round(vz + 30.0, 2)]
    v_tgt = [round(vx, 2), round(max(_dem(vx, vz), vy) + 6.0, 2), round(vz, 2)]

    closeup_8_shots: list[dict[str, Any]] = [
        {
            "id": "closeup_01_thac_datanla_blender",
            "title_vi": "1. Thác Datanla Blender 5.3 (đá bazan + Alpine Coaster + bọt dòng)",
            "width": 1440,
            "height": 900,
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "position": [395.0, -42.0, 4285.0],
            "target": [497.0, -88.0, 4160.0],
        },
        {
            "id": "closeup_02_thac_cam_ly_blender",
            "title_vi": "2. Thác Cam Ly Blender 5.3 (hẻm đá phân tầng + hồ ngọc trầm)",
            "width": 1440,
            "height": 900,
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "position": [-3145.0, 44.0, -865.0],
            "target": [-3222.0, 18.0, -912.0],
        },
        {
            "id": "closeup_03_cong_vien_yersin",
            "title_vi": "3. Công viên Yersin (tượng đồng bronze_patina, chòi lục giác & kè hồ)",
            "width": 1440,
            "height": 900,
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "position": yersin_eye,
            "target": yersin_tgt,
        },
        {
            "id": "closeup_04_tieu_hoc_phan_nhu_thach",
            "title_vi": "4. Tiểu học Phan Như Thạch (hành lang vòm cuốn, mái ngói Marseille)",
            "width": 1440,
            "height": 900,
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "position": pnt_eye,
            "target": pnt_tgt,
        },
        {
            "id": "closeup_05_ks_muong_thanh_iris",
            "title_vi": "5. Cụm Khách sạn Mường Thanh & Iris (cửa sổ lõm, ban công sắt 3D)",
            "width": 1440,
            "height": 900,
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "position": pair4_eye,
            "target": pair4_tgt,
        },
        {
            "id": "closeup_06_biet_thu_phap_yersin_34",
            "title_vi": "6. Biệt thự Pháp 34 Yersin (chậu hoa ban công, chớp gỗ & ống khói)",
            "width": 1440,
            "height": 900,
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "position": v_eye,
            "target": v_tgt,
        },
        {
            "id": "closeup_07_hxh_ke_da_xich_sat_cam_tu_cau",
            "title_vi": "7. Trần Quốc Toản: Mũ kè granite, lan can xích sắt & Cẩm Tú Cầu",
            "width": 1440,
            "height": 900,
            "climate": "highland_noon",
            "fog_pct": 85,
            "quality": "ultra",
            "position": [-460.0, round(_dem(-460.0, -110.0) + 8.0, 2), -110.0],
            "target": [-390.0, round(_dem(-390.0, -65.0) + 2.0, 2), -65.0],
        },
        {
            "id": "closeup_08_tin_lanh_colline_night_2700k",
            "title_vi": "8. Nhà thờ Tin Lành & KS Colline (20:00 Đèn cửa sổ 2700K)",
            "width": 1440,
            "height": 900,
            "climate": "mountain_night",
            "solar_hour": 20.0,
            "fog_pct": 90,
            "quality": "ultra",
            "position": [-872.0, round(_dem(-872.0, -218.0) + 46.0, 2), -218.0],
            "target": [-962.0, round(_dem(-962.0, -375.0) + 16.0, 2), -375.0],
        },
    ]

    return compare_5_shots, closeup_8_shots


def _wait_ready_all(page: Any, timeout_ms: int = 40000) -> None:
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


def _apply_shot_and_capture(page: Any, shot: dict[str, Any], out_jpg: pathlib.Path) -> dict[str, Any]:
    page.evaluate(
        """(cfg) => {
            const eng = window.dalatEngine;
            if (eng.walkMode && typeof eng.setWalkMode === 'function') eng.setWalkMode(false, true);
            if (eng.sketchup && typeof eng.sketchup.isSketchupMode === 'function' && eng.sketchup.isSketchupMode()) {
                eng.sketchup.setMode('default', true);
            }
            if (eng.minimapHud && typeof eng.minimapHud.hideLandmarkPopup === 'function') {
                eng.minimapHud.hideLandmarkPopup();
            }
            if (cfg.quality && typeof eng.setQualityPreset === 'function') eng.setQualityPreset(cfg.quality);
            if (cfg.climate && typeof eng.applyClimate === 'function') eng.applyClimate(cfg.climate);
            if (cfg.solar_hour != null && typeof eng.setSolarHour === 'function') eng.setSolarHour(cfg.solar_hour);
            if (cfg.fog_pct != null && typeof eng.setFogDensityPercent === 'function') eng.setFogDensityPercent(cfg.fog_pct);
            eng.camera.position.fromArray(cfg.position);
            eng.target.fromArray(cfg.target);
            eng.camera.lookAt(eng.target);
            eng.flightAnim = null;
            if (eng.streamer) eng.streamer.updateCameraLod(eng.camera.position);
            if (eng.realtime) {
                if (typeof eng.realtime.setForceSettled === 'function') eng.realtime.setForceSettled();
                if (typeof eng.realtime.markShadowDirty === 'function') eng.realtime.markShadowDirty(true);
            }
            const panel = document.getElementById('control-panel');
            if (panel) panel.classList.add('collapsed');
        }""",
        shot,
    )
    try:
        _wait_ready_all(page, timeout_ms=30000)
    except Exception:
        pass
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
    png_bytes = page.screenshot(type="png")
    im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    qa_playwright_gate.save_jpg_444(im, out_jpg, quality=95)
    return {
        "id": shot["id"],
        "title_vi": shot["title_vi"],
        "width_px": im.width,
        "height_px": im.height,
        **perf,
        "jpg": str(out_jpg),
    }


def _run_server_shots(
    base_url: str,
    port: int,
    tag_prefix: str,
    shots: list[dict[str, Any]],
    out_paths: dict[str, pathlib.Path],
    ignore_missing_404_on_base: bool = False,
) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    page_errors: list[str] = []
    console_errors: list[str] = []
    http_errors: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []

    def _attach(pg: Any, tag: str) -> None:
        pg.on("pageerror", lambda err: page_errors.append(f"[{tag}] {err}"))
        pg.on("console", lambda m: console_errors.append(f"[{tag}] {m.text}") if m.type == "error" else None)
        pg.on(
            "response",
            lambda r: http_errors.append({"tag": tag, "status": r.status, "url": r.url})
            if (
                r.status >= 400
                and r.url.startswith(f"http://127.0.0.1:{port}")
                and not (ignore_missing_404_on_base and r.status == 404)
            )
            else None,
        )

    # Nhóm theo (width, height, is_mobile) để tách sạch desktop và mobile context
    by_vp: dict[tuple[int, int, bool], list[dict[str, Any]]] = {}
    for s in shots:
        key = (int(s.get("width", 1440)), int(s.get("height", 900)), bool(s.get("is_mobile", False)))
        by_vp.setdefault(key, []).append(s)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=qa_playwright_gate.CHROME_PATH,
            headless=True,
            args=CHROME_GPU_ARGS,
        )
        try:
            for (vw, vh, is_mobile), vp_shots in by_vp.items():
                ctx = browser.new_context(
                    viewport={"width": vw, "height": vh},
                    device_scale_factor=2 if is_mobile else 1,
                    is_mobile=is_mobile,
                    has_touch=is_mobile,
                    service_workers="block",
                )
                page = ctx.new_page()
                _attach(page, f"{tag_prefix}_{vw}x{vh}")
                page.goto(base_url, wait_until="domcontentloaded", timeout=40000)
                page.wait_for_function("() => Boolean(window.dalatEngine && window.dalatEngine._coreReady)", timeout=45000)
                try:
                    _wait_ready_all(page, timeout_ms=35000)
                except Exception:
                    pass
                page.wait_for_timeout(800)

                for s in vp_shots:
                    res = _apply_shot_and_capture(page, s, out_paths[s["id"]])
                    results.append(res)

                ctx.close()
        finally:
            browser.close()

    return {
        "results": results,
        "page_errors": page_errors,
        "console_errors": console_errors,
        "http_errors": http_errors,
    }


def _build_5pairs_compare_sheet(
    pairs: list[tuple[str, pathlib.Path, pathlib.Path]],
    out_path: pathlib.Path,
    target_w: int = 2200,
) -> None:
    """Ghép 5 hàng x 2 cột (Trái = BEFORE v2.7, Phải = AFTER v2.9), giữ nguyên tỷ lệ (letterbox cho Mobile)."""
    pad = 14
    header_h = 34
    col_w = (target_w - pad * 3) // 2
    row_specs: list[tuple[str, Image.Image, Image.Image, int]] = []
    for label, p_b, p_a in pairs:
        im_b = Image.open(p_b).convert("RGB")
        im_a = Image.open(p_a).convert("RGB")
        # Tối đa chiều cao mỗi hàng 660px (đủ rõ cho cả desktop 16:10 lẫn mobile 390x844)
        natural_h = int(round(col_w * im_a.height / max(1, im_a.width)))
        cell_h = min(680, max(320, natural_h))
        row_specs.append((label, im_b, im_a, cell_h))

    total_h = pad + sum(header_h + r[3] + pad for r in row_specs)
    sheet = Image.new("RGB", (target_w, total_h), (12, 17, 26))
    draw = ImageDraw.Draw(sheet)

    y_cur = pad
    for label, im_b, im_a, cell_h in row_specs:
        for c_idx, (tag_lbl, im) in enumerate([("BEFORE (v2.7 f50ac98)", im_b), ("AFTER (v2.9)", im_a)]):
            x0 = pad + c_idx * (col_w + pad)
            draw.rectangle([x0, y_cur, x0 + col_w - 1, y_cur + header_h - 1], fill=(22, 31, 46))
            draw.text((x0 + 10, y_cur + 9), f"{label}  |  {tag_lbl}"[:95], fill=(235, 242, 250))
            iw, ih = im.size
            scale = min(col_w / max(1, iw), cell_h / max(1, ih))
            rw, rh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
            resized = im.resize((rw, rh), Image.Resampling.LANCZOS)
            ox = x0 + (col_w - rw) // 2
            oy = y_cur + header_h + (cell_h - rh) // 2
            sheet.paste(resized, (ox, oy))
        y_cur += header_h + cell_h + pad

    qa_playwright_gate.save_jpg_444(sheet, out_path, quality=95)


def run_v29_compare_and_audit() -> dict[str, Any]:
    COMPARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    CLOSEUP_OUT_DIR.mkdir(parents=True, exist_ok=True)
    COORD_COMPARE_REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    WORKER_REVIEW_DIR.mkdir(parents=True, exist_ok=True)

    compare_shots, closeup_shots = build_shots_config()

    # 1. Chụp BEFORE (v2.7 / f50ac98) qua Git-Overlay Server
    before_paths = {s["id"]: COMPARE_OUT_DIR / f"{s['id']}_1_BEFORE.jpg" for s in compare_shots}
    srv_before, port_before = start_git_overlay_server(BASE_COMMIT)
    try:
        before_run = _run_server_shots(
            base_url=f"http://127.0.0.1:{port_before}/index.html",
            port=port_before,
            tag_prefix="v27_before",
            shots=compare_shots,
            out_paths=before_paths,
            ignore_missing_404_on_base=False,
        )
    finally:
        _close_server_safe(srv_before)

    # 2. Chụp AFTER (v2.9 working tree) cho cả 5 cặp 1-1 và 8 góc closeup trong cùng 1 static server tuần tự
    after_paths: dict[str, pathlib.Path] = {s["id"]: COMPARE_OUT_DIR / f"{s['id']}_2_AFTER.jpg" for s in compare_shots}
    for s in closeup_shots:
        after_paths[s["id"]] = CLOSEUP_OUT_DIR / f"{s['id']}.jpg"

    srv_after, port_after = qa_playwright_gate.start_static_server(ROOT)
    try:
        after_run = _run_server_shots(
            base_url=f"http://127.0.0.1:{port_after}/index.html",
            port=port_after,
            tag_prefix="v29_after",
            shots=compare_shots + closeup_shots,
            out_paths=after_paths,
            ignore_missing_404_on_base=False,
        )
    finally:
        _close_server_safe(srv_after)

    # 3. Kiểm tra 0.0 px sai lệch kích thước và ghép Contact Sheet 5 cặp 1-1
    before_by_id = {r["id"]: r for r in before_run["results"]}
    after_by_id = {r["id"]: r for r in after_run["results"]}
    pair_checks: list[dict[str, Any]] = []
    sheet_pairs_input: list[tuple[str, pathlib.Path, pathlib.Path]] = []
    for s in compare_shots:
        sid = s["id"]
        pb = before_paths[sid]
        pa = after_paths[sid]
        imb = Image.open(pb)
        ima = Image.open(pa)
        same_size = imb.size == ima.size
        rb = before_by_id.get(sid, {})
        ra = after_by_id.get(sid, {})
        pair_checks.append(
            {
                "id": sid,
                "size_before": list(imb.size),
                "size_after": list(ima.size),
                "pixel_size_match": same_size,
                "fps_before": rb.get("fps_measured"),
                "fps_after": ra.get("fps_measured"),
                "dc_before": rb.get("draw_calls"),
                "dc_after": ra.get("draw_calls"),
                "before_jpg": str(pb),
                "after_jpg": str(pa),
            }
        )
        sheet_pairs_input.append((sid, pb, pa))
        # Chép cặp 1-1 sang Coordinator review/compare_1to1_v29
        shutil.copy2(pb, COORD_COMPARE_REVIEW_DIR / pb.name)
        shutil.copy2(pa, COORD_COMPARE_REVIEW_DIR / pa.name)

    sheet_compare = COMPARE_OUT_DIR / "contact_sheet_5pairs_1to1_v29.jpg"
    _build_5pairs_compare_sheet(sheet_pairs_input, sheet_compare, target_w=2200)

    # 4. Ghép Contact Sheet 8 góc closeup (<= 2560px)
    closeup_items: list[tuple[str, pathlib.Path]] = []
    closeup_results: list[dict[str, Any]] = []
    for s in closeup_shots:
        sid = s["id"]
        r = after_by_id.get(sid, {})
        p_jpg = after_paths[sid]
        closeup_items.append((f"{sid} | {r.get('fps_measured')}fps | {r.get('draw_calls')}dc", p_jpg))
        closeup_results.append(r)

    sheet_closeups = CLOSEUP_OUT_DIR / "contact_sheet_v29_closeups.jpg"
    qa_playwright_gate.build_contact_sheet(closeup_items, sheet_closeups, cols=2, target_w=2200)

    # 5. Chép cả 2 Contact Sheet sang review của Coordinator & Worker
    for dst_dir in (COORD_COMPARE_REVIEW_DIR, WORKER_REVIEW_DIR):
        dst_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sheet_compare, dst_dir / sheet_compare.name)
        shutil.copy2(sheet_closeups, dst_dir / sheet_closeups.name)

    gl_errs_before = [r["gl_error"] for r in before_run["results"] if r.get("gl_error", 0) != 0]
    gl_errs_after = [r["gl_error"] for r in after_run["results"] if r.get("gl_error", 0) != 0]
    all_after_fps = [r["fps_measured"] for r in after_run["results"] if r.get("fps_measured") is not None]
    passed = (
        len(before_run["page_errors"]) == 0
        and len(before_run["console_errors"]) == 0
        and len(before_run["http_errors"]) == 0
        and len(gl_errs_before) == 0
        and len(after_run["page_errors"]) == 0
        and len(after_run["console_errors"]) == 0
        and len(after_run["http_errors"]) == 0
        and len(gl_errs_after) == 0
        and all(pc["pixel_size_match"] for pc in pair_checks)
        and len(closeup_results) == len(closeup_shots)
    )

    report = {
        "passed": passed,
        "base_commit": BASE_COMMIT,
        "after_fps_min": min(all_after_fps) if all_after_fps else 0,
        "after_fps_max": max(all_after_fps) if all_after_fps else 0,
        "before_errors": {
            "page_errors": before_run["page_errors"],
            "console_errors": before_run["console_errors"],
            "http_errors": before_run["http_errors"],
            "gl_errors": gl_errs_before,
        },
        "after_errors": {
            "page_errors": after_run["page_errors"],
            "console_errors": after_run["console_errors"],
            "http_errors": after_run["http_errors"],
            "gl_errors": gl_errs_after,
        },
        "compare_5_pairs": pair_checks,
        "closeup_8_shots": closeup_results,
        "contact_sheets": {
            "compare_1to1": str(sheet_compare),
            "closeups_v29": str(sheet_closeups),
            "coord_review_compare": str(COORD_COMPARE_REVIEW_DIR / sheet_compare.name),
            "coord_review_closeups": str(COORD_COMPARE_REVIEW_DIR / sheet_closeups.name),
            "worker_review_compare": str(WORKER_REVIEW_DIR / sheet_compare.name),
            "worker_review_closeups": str(WORKER_REVIEW_DIR / sheet_closeups.name),
        },
    }
    (CLOSEUP_OUT_DIR / "qa_report_v29_compare.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (COMPARE_OUT_DIR / "qa_report_v29_compare.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Đối chiếu 1-1 (v2.9 vs v2.7) & Cận cảnh chi tiết v2.9")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.dry_run:
        c5, c8 = build_shots_config()
        hidden, blobs = _build_git_overlay_state(BASE_COMMIT)
        print(f"DRY_RUN OK: 5 compare pairs + 8 closeup shots | git overlay: {len(hidden)} hidden, {len(blobs)} base blobs")
        for s in c5 + c8:
            print(" ", s["id"], s["position"], "->", s["target"])
        return 0
    rep = run_v29_compare_and_audit()
    return 0 if rep.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
