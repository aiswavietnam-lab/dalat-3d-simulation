#!/usr/bin/env python3
"""Dọn dẹp GLB superseded/quarantine sau khi xác minh sao lưu Google Drive và kiểm định toàn vẹn gói v2.0."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit

REPO_ROOT = glb_toolkit.REPO_ROOT
ASSETS_DIR = REPO_ROOT / "assets"

WATER_RING0_LEGACY = {
    "water_ho_chien_thang.glb",
    "water_ho_da_thien.glb",
    "water_ho_van_kiep.glb",
    "water_ho_me_linh.glb",
    "water_ho_hoang_van_thu.glb",
    "water_ho_dai_hoc.glb",
    "water_ho_nha_may_nuoc.glb",
}


def collect_static_refs() -> set[str]:
    refs: set[str] = set()
    pat = re.compile(r"assets/[A-Za-z0-9_./-]+")
    for folder in ("api", "data", "js", "css"):
        root = REPO_ROOT / folder
        if not root.exists():
            continue
        for f in root.rglob("*"):
            if f.is_file() and f.suffix.lower() in {".json", ".js", ".css"}:
                txt = f.read_text(encoding="utf-8", errors="ignore")
                refs.update(m.rstrip("/") for m in pat.findall(txt))
    idx = REPO_ROOT / "index.html"
    if idx.exists():
        refs.update(m.rstrip("/") for m in pat.findall(idx.read_text(encoding="utf-8", errors="ignore")))
    return refs


def find_superseded_glbs(refs: set[str]) -> list[tuple[pathlib.Path, str]]:
    candidates: list[tuple[pathlib.Path, str]] = []
    for p in sorted(ASSETS_DIR.rglob("*.glb")):
        rel = p.relative_to(REPO_ROOT).as_posix()
        sub = p.relative_to(ASSETS_DIR).as_posix()
        name = p.name
        reason = None
        if sub.startswith("transport_infra/"):
            reason = "transport_infra_legacy"
        elif sub.startswith("landmarks/") and name.startswith("lm_"):
            reason = "landmarks_legacy_replaced_by_ultra"
        elif sub.startswith("sourced_library/landmarks/"):
            reason = "quarantined_origin_000"
        elif sub.startswith("infrastructure_buildings/"):
            reason = "infrastructure_buildings_legacy_roads"
        elif sub.startswith("osm_true_roads_hydro/") and not name.startswith("osm_real_roads_"):
            reason = "osm_true_roads_hydro_non_real_roads"
        elif sub.startswith("tourism_complexes/") and re.match(r"^tc_0[345]", name):
            reason = "tourism_complexes_superseded"
        elif sub.startswith("water_bodies/") and name in WATER_RING0_LEGACY:
            reason = "water_ring0_legacy_split"
        elif (sub.startswith("vegetation/") or sub.startswith("vegetation_expanded/")) and sub.endswith(".glb"):
            reason = "vegetation_legacy_glb_replaced_by_foliage_pbr_ultra"
        if reason:
            if rel in refs:
                raise RuntimeError(f"An toàn chặn xóa: tệp {rel} ({reason}) vẫn đang được tham chiếu trực tiếp!")
            candidates.append((p, reason))
    return candidates


def ensure_drive_backup(paths: list[pathlib.Path]) -> tuple[int, int]:
    if not glb_toolkit.DRIVE_ROOT.exists():
        raise RuntimeError(f"Không tìm thấy thư mục Google Drive cục bộ: {glb_toolkit.DRIVE_ROOT}")
    verified_existing = 0
    copied_new = 0
    for src in paths:
        rel_assets = src.relative_to(ASSETS_DIR)
        dst = glb_toolkit.DRIVE_ROOT / "02_ASSETS_3D" / rel_assets
        if dst.exists() and dst.stat().st_size == src.stat().st_size:
            verified_existing += 1
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied_new += 1
    return verified_existing, copied_new


def run_git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(
        ["git", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} lỗi: {res.stderr or res.stdout}")
    return res


def remove_from_git_and_disk(paths: list[pathlib.Path]) -> tuple[int, int]:
    if not paths:
        return 0, 0
    tracked_out = run_git("ls-files", "assets/").stdout.splitlines()
    tracked_set = set(line.strip() for line in tracked_out if line.strip())

    git_targets: list[str] = []
    untracked_targets: list[pathlib.Path] = []
    for p in paths:
        rel = p.relative_to(REPO_ROOT).as_posix()
        if rel in tracked_set:
            git_targets.append(rel)
        elif p.exists():
            untracked_targets.append(p)

    for i in range(0, len(git_targets), 50):
        chunk = git_targets[i : i + 50]
        run_git("rm", "-f", "--", *chunk)

    for p in untracked_targets:
        p.unlink(missing_ok=True)

    # Dọn các thư mục con rỗng hoàn toàn trong assets/
    for dirpath, dirnames, filenames in os.walk(ASSETS_DIR, topdown=False):
        dp = pathlib.Path(dirpath)
        if dp == ASSETS_DIR:
            continue
        if not any(dp.iterdir()):
            dp.rmdir()

    return len(git_targets), len(untracked_targets)


def verify_repo_integrity() -> dict:
    world_idx_path = REPO_ROOT / "api" / "world-index.json"
    world_txt = world_idx_path.read_text(encoding="utf-8")
    pat = re.compile(r"assets/[A-Za-z0-9_./-]+")
    wi_paths = sorted(set(m.rstrip("/") for m in pat.findall(world_txt)))
    broken = [w for w in wi_paths if not (REPO_ROOT / w).exists()]
    if broken:
        raise RuntimeError(f"Phát hiện {len(broken)} broken URL trong api/world-index.json: {broken[:10]}")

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

    if max_glb_bytes > 25 * 1024 * 1024:
        raise RuntimeError(f"Có GLB vượt ngưỡng 25 MB: {max_glb_rel} ({max_glb_bytes/(1024**2):.2f} MB)")

    # Kiểm tra node --check toàn bộ js/*.js
    js_files = sorted((REPO_ROOT / "js").glob("*.js"))
    for jf in js_files:
        chk = subprocess.run(["node", "--check", str(jf)], capture_output=True, text=True, encoding="utf-8")
        if chk.returncode != 0:
            raise RuntimeError(f"Lỗi cú pháp JS ở {jf.name}: {chk.stderr or chk.stdout}")

    summary = {
        "assets_total_gb": round(total_bytes / (1024**3), 4),
        "assets_total_mb": round(total_bytes / (1024**2), 2),
        "glb_count": glb_count,
        "max_glb_rel": max_glb_rel,
        "max_glb_mb": round(max_glb_bytes / (1024**2), 2),
        "world_index_asset_urls": len(wi_paths),
        "broken_urls": 0,
        "js_checked_count": len(js_files),
        "js_syntax_errors": 0,
    }
    if summary["assets_total_gb"] >= 1.55:
        raise RuntimeError(f"Dung lượng assets ({summary['assets_total_gb']} GB) chưa đạt ngưỡng < 1.55 GB!")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()

    refs = collect_static_refs()
    candidates = find_superseded_glbs(refs)
    paths = [p for p, _ in candidates]
    freed_mb = sum(p.stat().st_size for p in paths) / (1024**2)
    print(f"[PLAN] Đã xác định {len(paths)} GLB superseded/quarantine ({freed_mb:.2f} MB), 0 xung đột tham chiếu.")

    if args.dry_run:
        return 0

    with glb_toolkit.sync_lock():
        existing, copied = ensure_drive_backup(paths)
        print(f"[DRIVE] Đã xác minh trên Google Drive: {existing} sẵn có, {copied} mới sao lưu.")
        rm_git, rm_disk = remove_from_git_and_disk(paths)
        print(f"[CLEAN] Đã gỡ {rm_git} tệp tracked qua git rm và {rm_disk} tệp untracked.")
        glb_toolkit.backup_to_drive([
            REPO_ROOT / "scripts" / "sync_from_drive.py",
            REPO_ROOT / "scripts" / "package_release_clean_and_verify.py",
        ])

    # Chạy sync_from_drive.py bên ngoài sync_lock để tránh lock chồng chính nó
    rebuild = subprocess.run(
        [sys.executable, "-X", "utf8", "scripts/sync_from_drive.py", "--rebuild-index-only"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if rebuild.returncode != 0:
        raise RuntimeError(f"rebuild-index-only thất bại:\n{rebuild.stdout}\n{rebuild.stderr}")
    print("[INDEX] Đã rebuild api/world-index.json sạch sẽ.")

    with glb_toolkit.sync_lock():
        glb_toolkit.backup_to_drive([REPO_ROOT / "api" / "world-index.json"])

    metrics = verify_repo_integrity()
    print("[VERIFY] Kết quả kiểm định toàn vẹn:")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))

    if args.commit:
        run_git("add", "--", "api/world-index.json", "scripts/sync_from_drive.py", "scripts/package_release_clean_and_verify.py")
        staged = run_git("diff", "--cached", "--name-only").stdout.strip()
        if staged:
            run_git("commit", "-m", "perf(assets): prune superseded & quarantined GLBs and lock sync_from_drive filters")
            sha = run_git("rev-parse", "--short", "HEAD").stdout.strip()
            print(f"[GIT] Đã commit sạch sẽ tại {sha}")
        else:
            print("[GIT] Không có thay đổi cần commit.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
