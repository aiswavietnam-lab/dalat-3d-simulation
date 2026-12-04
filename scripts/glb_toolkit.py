#!/usr/bin/env python3
"""
glb_toolkit.py — Thư viện dùng chung thao tác glTF 2.0 / GLB, tối ưu texture nhúng,
kiểm định hình học (0 NaN, 0 KHR_materials_transmission, < 25 MB), và đồng bộ khóa file.
Dự án: DALAT_3D_SIMULATION
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import msvcrt
import os
import pathlib
import shutil
import struct
import sys
from contextlib import contextmanager
from typing import Any

import numpy as np
from PIL import Image

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DRIVE_ROOT = pathlib.Path(r"I:\My Drive\02 JOB\02 WORKING\VIBE CODE\DALAT_3D_SIMULATION")
LOCK_FILE = pathlib.Path(r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_auto_sync\sync.lock")
CACHE_DIR = pathlib.Path(os.environ.get("DALAT_CACHE_DIR", r"D:\MAA\DALAT_3D_SIMULATION\INPUT\dalat_real_cache"))

LAT0 = 11.940419
LON0 = 108.445259
Z0_MSL = 1478.0
COP_HXH_DATUM_MSL = 1479.5
MLAT = 111319.49
MLON = 108911.0


@contextmanager
def sync_lock():
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    f = open(LOCK_FILE, "a+b")
    try:
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        except OSError:
            pass
        yield
    finally:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        f.close()


def pad4(data: bytes, fill: bytes = b"\x00") -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + fill * (4 - rem)


def read_glb_raw(path: pathlib.Path) -> tuple[dict[str, Any], bytes]:
    raw = path.read_bytes()
    if len(raw) < 28 or raw[:4] != b"glTF":
        raise ValueError(f"Không phải tệp GLB glTF 2.0 hợp lệ: {path}")
    jlen, jtype = struct.unpack_from("<II", raw, 12)
    if jtype != 0x4E4F534A:
        raise ValueError(f"Chunk JSON không hợp lệ trong {path}")
    g = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    bin_off = 20 + jlen
    bin_bytes = b""
    if bin_off + 8 <= len(raw):
        blen, btype = struct.unpack_from("<II", raw, bin_off)
        if btype == 0x004E4942:
            bin_bytes = raw[bin_off + 8 : bin_off + 8 + blen]
    return g, bin_bytes


def write_glb_raw(path: pathlib.Path, g: dict[str, Any], bin_bytes: bytes) -> int:
    j_padded = pad4(json.dumps(g, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), b" ")
    b_padded = pad4(bin_bytes, b"\x00")
    total_len = 12 + 8 + len(j_padded) + 8 + len(b_padded)
    out = (
        struct.pack("<4sII", b"glTF", 2, total_len)
        + struct.pack("<II", len(j_padded), 0x4E4F534A)
        + j_padded
        + struct.pack("<II", len(b_padded), 0x004E4942)
        + b_padded
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)
    return len(out)


def optimize_glb_textures_and_pack(
    src_path: pathlib.Path,
    dst_path: pathlib.Path,
    max_dim: int = 512,
    jpeg_quality: int = 84,
) -> dict[str, Any]:
    """
    Đóng gói lại GLB từ src_path -> dst_path:
    - Bảo toàn 100% geometry, normal, tangent, UV, material, node hierarchy.
    - Nén/resize các ảnh nhúng lớn quá mức về max_dim (JPEG Q84 4:4:4 cho RGB; PNG tối ưu cho ảnh có alpha thực).
    - Cấm tuyệt đối KHR_materials_transmission và kiểm tra 0 NaN/Inf trên toàn bộ POSITION.
    """
    g, bin_old = read_glb_raw(src_path)

    # Xóa extension KHR_materials_transmission nếu có lọt vào
    if "extensionsUsed" in g:
        g["extensionsUsed"] = [e for e in g["extensionsUsed"] if e != "KHR_materials_transmission"]
        if not g["extensionsUsed"]:
            del g["extensionsUsed"]
    if "extensionsRequired" in g:
        g["extensionsRequired"] = [e for e in g["extensionsRequired"] if e != "KHR_materials_transmission"]
        if not g["extensionsRequired"]:
            del g["extensionsRequired"]
    for mat in g.get("materials", []):
        exts = mat.get("extensions")
        if isinstance(exts, dict) and "KHR_materials_transmission" in exts:
            del exts["KHR_materials_transmission"]
            mat.setdefault("alphaMode", "BLEND")
            pbr = mat.setdefault("pbrMetallicRoughness", {})
            bc = pbr.setdefault("baseColorFactor", [0.85, 0.92, 0.96, 0.85])
            if len(bc) == 4 and bc[3] >= 0.98:
                bc[3] = 0.85
            if not exts:
                del mat["extensions"]

    bvs = g.get("bufferViews", [])
    imgs = g.get("images", [])
    img_bv_indices = {im["bufferView"]: i for i, im in enumerate(imgs) if "bufferView" in im}

    new_bin_parts: list[bytes] = []
    cur_off = 0
    for bv_idx, bv in enumerate(bvs):
        old_off = bv.get("byteOffset", 0)
        old_len = bv.get("byteLength", 0)
        chunk = bin_old[old_off : old_off + old_len]

        if bv_idx in img_bv_indices:
            im = imgs[img_bv_indices[bv_idx]]
            try:
                pil = Image.open(io.BytesIO(chunk))
                has_alpha = False
                if pil.mode in ("RGBA", "LA") or (pil.mode == "P" and "transparency" in pil.info):
                    rgba = pil.convert("RGBA")
                    extrema = rgba.getextrema()
                    if extrema[3][0] < 252:
                        has_alpha = True
                    pil_work = rgba if has_alpha else rgba.convert("RGB")
                else:
                    pil_work = pil.convert("RGB")

                w, h = pil_work.size
                if max(w, h) > max_dim:
                    scale = max_dim / float(max(w, h))
                    nw = max(4, int(round(w * scale)))
                    nh = max(4, int(round(h * scale)))
                    pil_work = pil_work.resize((nw, nh), Image.Resampling.LANCZOS)

                out_io = io.BytesIO()
                if has_alpha:
                    pil_work.save(out_io, format="PNG", optimize=True)
                    im["mimeType"] = "image/png"
                else:
                    pil_work.save(out_io, format="JPEG", quality=jpeg_quality, subsampling=0, optimize=True)
                    im["mimeType"] = "image/jpeg"
                opt_bytes = out_io.getvalue()
                # Chỉ thay nếu nhỏ hơn hoặc đã resize từ ảnh lớn
                if len(opt_bytes) < len(chunk) or max(w, h) > max_dim:
                    chunk = opt_bytes
            except Exception:
                pass

        bv["byteOffset"] = cur_off
        bv["byteLength"] = len(chunk)
        padded = pad4(chunk, b"\x00")
        new_bin_parts.append(padded)
        cur_off += len(padded)

    new_bin = b"".join(new_bin_parts)
    if g.get("buffers"):
        g["buffers"][0]["byteLength"] = len(new_bin)

    size_bytes = write_glb_raw(dst_path, g, new_bin)
    stats = validate_glb_file(dst_path)
    stats["size_bytes"] = size_bytes
    return stats


def validate_glb_file(path: pathlib.Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if len(raw) > 25 * 1024 * 1024:
        raise ValueError(f"GLB vượt quá 25 MB ({len(raw)/(1024*1024):.2f} MB): {path}")
    g, bin_bytes = read_glb_raw(path)
    assert "KHR_materials_transmission" not in g.get("extensionsUsed", [])
    accs = g.get("accessors", [])
    bvs = g.get("bufferViews", [])

    tris = 0
    verts = 0
    nan_inf = 0
    mins = [1e18, 1e18, 1e18]
    maxs = [-1e18, -1e18, -1e18]

    for m in g.get("meshes", []):
        for pr in m.get("primitives", []):
            pi = pr.get("attributes", {}).get("POSITION")
            if pi is not None:
                pa = accs[pi]
                pbv = bvs[pa["bufferView"]]
                poff = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
                stride = pbv.get("byteStride", 12)
                if stride == 12:
                    arr = np.frombuffer(bin_bytes, dtype="<f4", count=pa["count"] * 3, offset=poff).reshape(-1, 3)
                else:
                    raw_sub = np.frombuffer(bin_bytes, dtype=np.uint8, count=pa["count"] * stride, offset=poff).reshape(-1, stride)
                    arr = np.frombuffer(raw_sub[:, :12].tobytes(), dtype="<f4").reshape(-1, 3)
                if not np.all(np.isfinite(arr)):
                    nan_inf += int(np.sum(~np.isfinite(arr)))
                verts += len(arr)
                bmin = arr.min(axis=0)
                bmax = arr.max(axis=0)
                for k in range(3):
                    mins[k] = min(mins[k], float(bmin[k]))
                    maxs[k] = max(maxs[k], float(bmax[k]))
            if "indices" in pr:
                tris += accs[pr["indices"]]["count"] // 3
            elif pi is not None:
                tris += accs[pi]["count"] // 3

    if nan_inf > 0:
        raise ValueError(f"Phát hiện {nan_inf} giá trị NaN/Inf trong {path}")

    sha = hashlib.sha256(raw).hexdigest()
    return {
        "file_name": path.name,
        "size_bytes": len(raw),
        "triangles": int(tris),
        "vertices": int(verts),
        "meshes_count": len(g.get("meshes", [])),
        "materials_count": len(g.get("materials", [])),
        "embedded_textures": len(g.get("images", [])),
        "nan_inf_count": int(nan_inf),
        "khr_materials_transmission": False,
        "bbox_min_m": [round(v, 3) for v in mins],
        "bbox_max_m": [round(v, 3) for v in maxs],
        "dimensions_xyz_m": [round(maxs[i] - mins[i], 2) for i in range(3)],
        "sha256": sha,
    }


def backup_to_drive(rel_asset_or_code_paths: list[pathlib.Path]) -> int:
    """Sao lưu các tệp đã kiểm định trong D:\\dalat-3d-simulation sang thư mục DALAT_3D_SIMULATION trên Google Drive."""
    if not DRIVE_ROOT.exists():
        print("[DRIVE BACKUP] Cảnh báo: không tìm thấy thư mục Google Drive cục bộ.", flush=True)
        return 0
    copied = 0
    for src in rel_asset_or_code_paths:
        if not src.exists():
            continue
        rel = src.resolve().relative_to(REPO_ROOT.resolve())
        parts = rel.parts
        if parts[0] == "assets" and len(parts) >= 2:
            dst = DRIVE_ROOT / "02_ASSETS_3D" / pathlib.Path(*parts[1:])
        elif parts[0] in ("index.html", "css", "js"):
            dst = DRIVE_ROOT / "03_SOURCE_CODE" / "web_viewer" / rel
        elif parts[0] == "scripts":
            dst = DRIVE_ROOT / "03_SOURCE_CODE" / "scripts" / pathlib.Path(*parts[1:])
        elif parts[0] in ("api", "data"):
            dst = DRIVE_ROOT / "03_SOURCE_CODE" / "web_viewer" / rel
        else:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1
    return copied


def try_nonblocking_push() -> bool:
    """Thử đẩy lên origin/main không treo hỏi mật khẩu nếu chưa cấu hình GCM."""
    import subprocess

    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    res = subprocess.run(
        ["git", "push", "origin", "main"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=45,
    )
    if res.returncode == 0:
        print("[GIT PUSH] Thành công đẩy lên origin/main!", flush=True)
        return True
    print(f"[GIT PUSH] Chưa đẩy được (đã commit local + sao lưu Drive): {res.stderr.strip()[:160]}", flush=True)
    return False
