#!/usr/bin/env python3
"""Đóng gói bản phát hành DALAT 3D SIMULATION v2.1, tạo release_manifest.json và đồng bộ sạch sang Google Drive."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile
from typing import Any

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit

REPO_ROOT = glb_toolkit.REPO_ROOT
ASSETS_DIR = REPO_ROOT / "assets"
RELEASE_PACK_DIR = pathlib.Path(r"D:\MAA\DALAT_3D_SIMULATION\OUTPUT\01_SAN_PHAM_TRUC_QUAN\DALAT_3D_RELEASE_PACK")
GOLDEN_VIEWS_DIR = RELEASE_PACK_DIR / "01_GOLDEN_12_VIEWS"
COMPARE_1TO1_DIR = RELEASE_PACK_DIR / "02_COMPARE_BEFORE_AFTER_1TO1"

ZIP_ROOT_FILES = [
    "index.html",
    "RUN_LOCAL_VIEWER.cmd",
    "PUSH_ALL_TO_GITHUB.cmd",
    "RELEASE_NOTES.md",
]
ZIP_DIRS = ["css", "js", "api", "data", "state", "scripts"]
WEB_VIEWER_SYNC_DIRS = ["css", "js", "api", "data", "state"]
EXCLUDED_DIR_NAMES = {"__pycache__", ".git", ".pytest_cache"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}
EXCLUDED_FILE_NAMES = {".DS_Store", "Thumbs.db"}

TARGET_DRIVE_FOLDER_ID = "1qOT1FvYmbqJWgwBSKP4Q8zfVMUqnHuvw"


def _read_win_drive_id(path: pathlib.Path) -> str:
    try:
        with open(str(path) + ":user.drive.id", "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    except Exception:
        return ""


def discover_drive_root() -> pathlib.Path | None:
    """Tự dò thư mục DALAT_3D_SIMULATION trên Google Drive cục bộ."""
    cands: list[pathlib.Path] = [glb_toolkit.DRIVE_ROOT]
    for drv in ("G:", "I:", "H:", "F:", "E:", "D:"):
        cands.append(pathlib.Path(f"{drv}/My Drive/02 JOB/02 WORKING/VIBE CODE/DALAT_3D_SIMULATION"))
    seen: set[str] = set()
    for c in cands:
        key = str(c).lower()
        if key in seen:
            continue
        seen.add(key)
        if c.exists() and c.is_dir():
            did = _read_win_drive_id(c)
            if not did or did == TARGET_DRIVE_FOLDER_ID:
                return c
    return None


def _is_excluded(rel_path: pathlib.Path) -> bool:
    for part in rel_path.parts:
        if part in EXCLUDED_DIR_NAMES:
            return True
    name = rel_path.name
    if name in EXCLUDED_FILE_NAMES or rel_path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    return False


def collect_source_files(dirs: list[str]) -> list[pathlib.Path]:
    """Thu thập danh sách tệp nguồn hợp lệ theo thứ tự sắp xếp, loại trừ __pycache__ và *.pyc."""
    collected: list[pathlib.Path] = []
    for fname in ZIP_ROOT_FILES:
        fp = REPO_ROOT / fname
        if fp.is_file():
            collected.append(fp)
    for dname in dirs:
        dpath = REPO_ROOT / dname
        if not dpath.is_dir():
            continue
        for item in sorted(dpath.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(REPO_ROOT)
            if _is_excluded(rel):
                continue
            collected.append(item)
    # Khử trùng lặp giữ nguyên thứ tự sắp xếp theo relative posix path
    unique_map = {p.relative_to(REPO_ROOT).as_posix(): p for p in collected}
    return [unique_map[k] for k in sorted(unique_map)]


def move_compare_1to1_pairs() -> dict[str, Any]:
    """Di chuyển 01_GOLDEN_12_VIEWS/compare_1to1/* sang 02_COMPARE_BEFORE_AFTER_1TO1/."""
    COMPARE_1TO1_DIR.mkdir(parents=True, exist_ok=True)
    src_cmp = GOLDEN_VIEWS_DIR / "compare_1to1"
    moved_files = 0
    if src_cmp.exists() and src_cmp.is_dir():
        for item in sorted(src_cmp.iterdir()):
            if item.is_file():
                dst = COMPARE_1TO1_DIR / item.name
                if dst.exists():
                    dst.unlink()
                try:
                    item.replace(dst)
                except OSError:
                    shutil.move(str(item), str(dst))
                moved_files += 1
        # Dọn thư mục compare_1to1 sau khi đã chuyển sạch
        if src_cmp.exists() and not any(src_cmp.iterdir()):
            src_cmp.rmdir()

    after_files = sorted(COMPARE_1TO1_DIR.glob("*_2_AFTER.jpg"))
    before_files = sorted(COMPARE_1TO1_DIR.glob("*_1_BEFORE.jpg"))
    return {
        "moved_files": moved_files,
        "after_count": len(after_files),
        "before_count": len(before_files),
        "pairs_count": min(len(after_files), len(before_files)),
    }


def remove_old_release_zips() -> list[str]:
    """Xóa các tệp .zip cũ (như v2.0) trong DALAT_3D_RELEASE_PACK."""
    RELEASE_PACK_DIR.mkdir(parents=True, exist_ok=True)
    removed: list[str] = []
    for old_zip in sorted(RELEASE_PACK_DIR.glob("*.zip")):
        old_zip.unlink()
        removed.append(old_zip.name)
    return removed


def build_source_zip(version: str) -> dict[str, Any]:
    """Nén DALAT_3D_WEB_VIEWER_SRC_<version>.zip gồm mã nguồn viewer, dữ liệu và scripts."""
    required_paths = [
        REPO_ROOT / "index.html",
        REPO_ROOT / "RUN_LOCAL_VIEWER.cmd",
        REPO_ROOT / "PUSH_ALL_TO_GITHUB.cmd",
        REPO_ROOT / "RELEASE_NOTES.md",
        REPO_ROOT / "js" / "atlas_hud.js",
        REPO_ROOT / "api" / "atlas-places.json",
        REPO_ROOT / "api" / "world-index.json",
    ]
    missing = [p.relative_to(REPO_ROOT).as_posix() for p in required_paths if not p.exists()]
    if missing:
        raise FileNotFoundError(f"Thiếu tệp bắt buộc trước khi nén gói {version}: {missing}")

    files = collect_source_files(ZIP_DIRS)
    zip_name = f"DALAT_3D_WEB_VIEWER_SRC_{version}.zip"
    zip_path = RELEASE_PACK_DIR / zip_name

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for fp in files:
            arcname = fp.relative_to(REPO_ROOT).as_posix()
            zf.write(fp, arcname=arcname)

    raw_bytes = zip_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    return {
        "filename": zip_name,
        "path": str(zip_path),
        "size_mb": round(len(raw_bytes) / (1024**2), 2),
        "files_count": len(files),
        "sha256": sha256,
    }


def inspect_assets_and_world_index() -> dict[str, Any]:
    """Đọc thống kê thực từ assets/, api/world-index.json và api/atlas-places.json."""
    if not ASSETS_DIR.exists():
        raise FileNotFoundError(f"Không tìm thấy thư mục assets: {ASSETS_DIR}")

    total_bytes = 0
    glb_count = 0
    max_glb_bytes = 0
    max_glb_rel = ""
    for p in ASSETS_DIR.rglob("*"):
        if p.is_file():
            sz = p.stat().st_size
            total_bytes += sz
            if p.suffix.lower() == ".glb":
                glb_count += 1
                if sz > max_glb_bytes:
                    max_glb_bytes = sz
                    max_glb_rel = p.relative_to(REPO_ROOT).as_posix()

    world_idx_path = REPO_ROOT / "api" / "world-index.json"
    world_txt = world_idx_path.read_text(encoding="utf-8")
    world_data = json.loads(world_txt)
    asset_refs = sorted(set(m.rstrip("/") for m in re.findall(r"assets/[A-Za-z0-9_./-]+", world_txt)))
    broken_urls = [u for u in asset_refs if not (REPO_ROOT / u).exists()]

    atlas_places_count = 0
    atlas_path = REPO_ROOT / "api" / "atlas-places.json"
    if atlas_path.exists():
        atlas_data = json.loads(atlas_path.read_text(encoding="utf-8"))
        if isinstance(atlas_data, list):
            atlas_places_count = len(atlas_data)
        elif isinstance(atlas_data, dict):
            for key in ("places", "items", "landmarks", "features", "data"):
                if isinstance(atlas_data.get(key), list):
                    atlas_places_count = len(atlas_data[key])
                    break

    return {
        "assets_summary": {
            "total_gb": round(total_bytes / (1024**3), 4),
            "total_mb": round(total_bytes / (1024**2), 2),
            "glb_count": glb_count,
            "max_glb_name": max_glb_rel,
            "max_glb_mb": round(max_glb_bytes / (1024**2), 2),
            "world_index_tiles": len(world_data.get("discovered_tile_ids", [])),
            "world_index_asset_urls": len(asset_refs),
            "world_index_counts": world_data.get("counts", {}),
            "broken_urls": len(broken_urls),
        },
        "atlas_summary": {
            "has_atlas_hud": (REPO_ROOT / "js" / "atlas_hud.js").exists(),
            "has_atlas_places": atlas_path.exists(),
            "atlas_places_count": atlas_places_count,
        },
    }


def read_visual_qa_summary(compare_pairs_count: int) -> dict[str, Any]:
    """Đọc thống kê thực từ 01_GOLDEN_12_VIEWS/qa_report_golden_12views.json."""
    qa_path = GOLDEN_VIEWS_DIR / "qa_report_golden_12views.json"
    if not qa_path.exists():
        raise FileNotFoundError(f"Không tìm thấy báo cáo QA: {qa_path}")

    qa_data = json.loads(qa_path.read_text(encoding="utf-8"))
    shots = qa_data.get("shots", [])
    fps_vals = [int(s.get("fps_measured", 0)) for s in shots] if shots else [0]
    atlas_ui = qa_data.get("atlas_ui_qa") or {}

    total_page_errors = len(qa_data.get("page_errors", [])) + len(atlas_ui.get("page_errors", []))
    total_console_errors = len(qa_data.get("console_errors", [])) + len(atlas_ui.get("console_errors", []))
    total_http_errors = len(qa_data.get("http_errors", [])) + len(atlas_ui.get("http_errors", []))
    total_gl_errors = len(qa_data.get("gl_errors", []))

    return {
        "passed": bool(qa_data.get("passed")),
        "shots_count": len(shots),
        "fps_min": min(fps_vals),
        "fps_max": max(fps_vals),
        "page_errors": total_page_errors,
        "console_errors": total_console_errors,
        "http_errors": total_http_errors,
        "gl_errors": total_gl_errors,
        "compare_1to1_pairs": compare_pairs_count,
        "atlas_ui_qa": {
            "passed": bool(atlas_ui.get("passed")),
            "ctrl_k_opened": bool(atlas_ui.get("ctrl_k_opened")),
            "search_results_count": int(atlas_ui.get("search_results_count", 0)),
            "enter_closed_modal": bool(atlas_ui.get("enter_closed_modal")),
            "enter_camera_flew": bool(atlas_ui.get("enter_camera_flew")),
            "cinema_mode_toggle_ok": bool(atlas_ui.get("cinema_mode_toggle_ok")),
            "mobile_bottom_sheet_opened": bool(atlas_ui.get("mobile_bottom_sheet_opened")),
        }
        if atlas_ui
        else None,
    }


def _copy_if_needed(src: pathlib.Path, dst: pathlib.Path) -> bool:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        st_s = src.stat()
        st_d = dst.stat()
        if st_s.st_size == st_d.st_size and int(st_s.st_mtime) == int(st_d.st_mtime):
            return False
    shutil.copy2(src, dst)
    return True


def sync_directory_clean(src_dir: pathlib.Path, dst_dir: pathlib.Path) -> dict[str, int]:
    """Đồng bộ sạch toàn bộ thư mục src_dir -> dst_dir (xóa tệp/thư mục dư ở dst_dir)."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    expected_rels: set[str] = set()
    copied = 0
    skipped = 0

    for src in sorted(src_dir.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(src_dir)
        if _is_excluded(rel):
            continue
        rel_posix = rel.as_posix()
        expected_rels.add(rel_posix)
        if _copy_if_needed(src, dst_dir / rel):
            copied += 1
        else:
            skipped += 1

    removed = 0
    for old in sorted(dst_dir.rglob("*"), reverse=True):
        rel_posix = old.relative_to(dst_dir).as_posix()
        if old.is_file():
            if rel_posix not in expected_rels:
                old.unlink()
                removed += 1
        elif old.is_dir():
            if not any(old.iterdir()):
                old.rmdir()

    return {"copied": copied, "unchanged": skipped, "removed": removed}


def sync_web_viewer_to_drive(drive_root: pathlib.Path) -> dict[str, int]:
    """Đồng bộ sạch bộ mã nguồn Web Viewer hiện hành sang 03_SOURCE_CODE/web_viewer/ và scripts sang 03_SOURCE_CODE/scripts/."""
    web_viewer_dst = drive_root / "03_SOURCE_CODE" / "web_viewer"
    web_viewer_dst.mkdir(parents=True, exist_ok=True)

    # Dọn rác __pycache__ / *.pyc nếu có trong web_viewer trên Drive
    cleaned_cache = 0
    for item in sorted(web_viewer_dst.rglob("*"), reverse=True):
        if item.is_file() and item.suffix.lower() in EXCLUDED_SUFFIXES:
            item.unlink()
            cleaned_cache += 1
        elif item.is_dir() and item.name in EXCLUDED_DIR_NAMES:
            shutil.rmtree(item, ignore_errors=True)
            cleaned_cache += 1

    viewer_files = collect_source_files(WEB_VIEWER_SYNC_DIRS)
    copied_viewer = 0
    for src in viewer_files:
        rel = src.relative_to(REPO_ROOT)
        if _copy_if_needed(src, web_viewer_dst / rel):
            copied_viewer += 1

    scripts_files = [
        p for p in sorted((REPO_ROOT / "scripts").rglob("*"))
        if p.is_file() and not _is_excluded(p.relative_to(REPO_ROOT))
    ]
    copied_scripts = glb_toolkit.backup_to_drive(scripts_files)

    return {
        "viewer_total_files": len(viewer_files),
        "viewer_copied": copied_viewer,
        "scripts_copied": copied_scripts,
        "cleaned_cache_items": cleaned_cache,
    }


def collect_changed_glbs_from_git() -> list[pathlib.Path]:
    """Lấy danh sách các tệp .glb vừa thay đổi hoặc thêm mới từ git status để sao lưu Drive."""
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode != 0:
            return []
    except Exception:
        return []

    changed: list[pathlib.Path] = []
    for line in res.stdout.splitlines():
        if len(line) < 4:
            continue
        rel_str = line[3:].strip().strip('"')
        if " -> " in rel_str:
            rel_str = rel_str.split(" -> ", 1)[1].strip().strip('"')
        if not rel_str.lower().endswith(".glb"):
            continue
        p = REPO_ROOT / rel_str
        if p.is_file():
            changed.append(p)
    return changed


def backup_changed_glbs_safely(drive_root: pathlib.Path, max_total_mb: float = 450.0) -> dict[str, Any]:
    """Sao lưu các tệp GLB mới/sửa lên Google Drive với giới hạn dung lượng an toàn cho cache ổ C:."""
    glbs = collect_changed_glbs_from_git()
    copied = 0
    copied_mb = 0.0
    stopped_reason: str | None = None
    orig_drive_root = glb_toolkit.DRIVE_ROOT
    glb_toolkit.DRIVE_ROOT = drive_root
    try:
        for p in glbs:
            try:
                c_free_gb = shutil.disk_usage("C:/").free / (1024**3)
                if c_free_gb < 5.0:
                    stopped_reason = f"Ổ C: còn {c_free_gb:.2f} GB (< 5.0 GB), dừng sao lưu GLB để bảo vệ cache DriveFS."
                    break
                sz_mb = p.stat().st_size / (1024**2)
                if copied_mb + sz_mb > max_total_mb and copied > 0:
                    stopped_reason = f"Đạt ngưỡng an toàn cache {max_total_mb:.0f} MB cho lượt sao lưu GLB ({copied}/{len(glbs)} tệp)."
                    break
                copied += glb_toolkit.backup_to_drive([p])
                copied_mb += sz_mb
            except OSError as exc:
                stopped_reason = f"Lỗi ghi Google Drive ở {p.name}: {exc}"
                break
    finally:
        glb_toolkit.DRIVE_ROOT = orig_drive_root

    return {
        "changed_glbs_total": len(glbs),
        "glbs_copied": copied,
        "glbs_copied_mb": round(copied_mb, 2),
        "stopped_reason": stopped_reason,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Đóng gói Release Pack v2.1 và đồng bộ Google Drive")
    ap.add_argument("--version", default="v2.1")
    ap.add_argument("--release-date", default="20261204")
    ap.add_argument("--skip-drive", action="store_true", help="Bỏ qua bước đồng bộ Google Drive")
    args = ap.parse_args()

    RELEASE_PACK_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Di chuyển compare_1to1/* sang 02_COMPARE_BEFORE_AFTER_1TO1/
    compare_info = move_compare_1to1_pairs()

    # 2. Xóa các tệp .zip cũ trong DALAT_3D_RELEASE_PACK
    removed_zips = remove_old_release_zips()

    # 3. Nén DALAT_3D_WEB_VIEWER_SRC_v2.1.zip
    zip_info = build_source_zip(args.version)

    # 4. Copy RELEASE_NOTES.md sang DALAT_3D_RELEASE_PACK
    release_notes_src = REPO_ROOT / "RELEASE_NOTES.md"
    release_notes_dst = RELEASE_PACK_DIR / "RELEASE_NOTES.md"
    shutil.copy2(release_notes_src, release_notes_dst)

    # 5. Đọc thống kê thực từ assets/, api/world-index.json, qa_report_golden_12views.json
    repo_stats = inspect_assets_and_world_index()
    qa_summary = read_visual_qa_summary(compare_info["pairs_count"])

    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    released_at = datetime.datetime.now(tz_vn).isoformat(timespec="seconds")

    manifest: dict[str, Any] = {
        "product": "DALAT_3D_SIMULATION",
        "version": args.version,
        "released_at": released_at,
        "origin_coordinates": {
            "lat": glb_toolkit.LAT0,
            "lon": glb_toolkit.LON0,
            "z0_msl_m": glb_toolkit.Z0_MSL,
            "dem": "ESA Copernicus GLO-30",
        },
        "live_url": "https://aiswavietnam-lab.github.io/dalat-3d-simulation/",
        "assets_summary": repo_stats["assets_summary"],
        "atlas_summary": repo_stats["atlas_summary"],
        "visual_qa_golden_16views": qa_summary,
        "artifacts": {
            "source_zip": {
                "filename": zip_info["filename"],
                "size_mb": zip_info["size_mb"],
                "files_count": zip_info["files_count"],
                "sha256": zip_info["sha256"],
            },
            "golden_views_dir": "01_GOLDEN_12_VIEWS/",
            "compare_1to1_dir": "02_COMPARE_BEFORE_AFTER_1TO1/",
            "release_notes": "RELEASE_NOTES.md",
        },
    }

    manifest_path = RELEASE_PACK_DIR / "release_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    # 6. Đồng bộ sạch sang Google Drive (04_RELEASES/v2_1_20261204/ và 03_SOURCE_CODE/web_viewer/)
    drive_sync_result: dict[str, Any] = {"skipped": bool(args.skip_drive)}
    if not args.skip_drive:
        drive_root = discover_drive_root()
        if not drive_root:
            drive_sync_result = {
                "skipped": False,
                "warnings": ["Không tìm thấy thư mục Google Drive DALAT_3D_SIMULATION cục bộ."],
            }
        else:
            version_safe = args.version.replace(".", "_")
            drive_release_dir = drive_root / "04_RELEASES" / f"{version_safe}_{args.release_date}"
            warnings_list: list[str] = []
            rel_sync: dict[str, Any] = {}
            src_sync: dict[str, Any] = {}
            glb_sync: dict[str, Any] = {}
            fallback_copied: list[str] = []

            with glb_toolkit.sync_lock():
                try:
                    rel_sync = sync_directory_clean(RELEASE_PACK_DIR, drive_release_dir)
                except OSError as exc:
                    warnings_list.append(f"Không thể đồng bộ thư mục {drive_release_dir.name} trên Drive: {exc}")
                    releases_root = drive_root / "04_RELEASES"
                    for core_name in (zip_info["filename"], "release_manifest.json", "RELEASE_NOTES.md"):
                        src_core = RELEASE_PACK_DIR / core_name
                        if not src_core.is_file():
                            continue
                        try:
                            shutil.copy2(src_core, releases_root / core_name)
                            fallback_copied.append(core_name)
                        except OSError as exc2:
                            warnings_list.append(f"Fallback copy {core_name} vào 04_RELEASES thất bại: {exc2}")

                try:
                    src_sync = sync_web_viewer_to_drive(drive_root)
                except OSError as exc:
                    warnings_list.append(f"Đồng bộ 03_SOURCE_CODE/web_viewer bị lỗi OSError: {exc}")

                glb_sync = backup_changed_glbs_safely(drive_root)
                if glb_sync.get("stopped_reason"):
                    warnings_list.append(str(glb_sync["stopped_reason"]))

            drive_sync_result = {
                "skipped": False,
                "drive_root": str(drive_root),
                "release_dir": str(drive_release_dir),
                "release_sync": rel_sync,
                "fallback_copied_to_04_releases": fallback_copied,
                "web_viewer_dir": str(drive_root / "03_SOURCE_CODE" / "web_viewer"),
                "source_sync": src_sync,
                "glb_backup": glb_sync,
                "warnings": warnings_list,
            }

    output_summary = {
        "version": args.version,
        "release_pack_dir": str(RELEASE_PACK_DIR),
        "manifest_path": str(manifest_path),
        "removed_old_zips": removed_zips,
        "compare_1to1": compare_info,
        "source_zip": zip_info,
        "assets_summary": repo_stats["assets_summary"],
        "visual_qa_golden_16views": qa_summary,
        "drive_sync": drive_sync_result,
    }
    print(json.dumps(output_summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
