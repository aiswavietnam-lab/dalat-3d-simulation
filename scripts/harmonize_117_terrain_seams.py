#!/usr/bin/env python3
"""
harmonize_117_terrain_seams.py — Hòa sắc liền mép 117 tile địa hình terrain_real_T_*.glb.

Quy trình:
1. Quét toàn bộ 117 tệp terrain_real_T_*.glb theo lưới (ix, iy), lập tất cả các cặp biên
   Đông–Tây (EW) và Bắc–Nam (NS).
2. Thực hiện hòa sắc lặp nhẹ (tối đa 3 vòng) cho các cặp biên lệch màu:
   - Tách độ lệch biên thành thành phần tần số thấp làm mượt Gaussian 1D rộng 32px dọc biên
     (hòa trộn trên dải 64px với trọng số cosine 0.5 * (1 + cos(pi * d / 64))) để tránh tạo sọc dọc,
     và thành phần tinh chỉnh sát mép dải hẹp (6px) để khử triệt để vệt nối ở đường cắt pixel.
   - Kẹp biên độ hiệu chỉnh mỗi kênh trong [-22, +22] ở mỗi vòng và tại góc giao nhau.
3. CHỈ thay payload JPEG của images[0] (nén Pillow quality=92, subsampling=0 4:4:4, optimize=True),
   bảo toàn 100% mảng đỉnh POSITION, NORMAL, TEXCOORD_0 và indices.
   Đóng gói lại sạch các bufferView (đệm 4 byte \x00), ghi nguyên tử qua .tmp + os.replace().
4. Kiểm chứng toàn diện: 117/117 JPEG 4:4:4 (SOF0 0x11), validate_glb_file() (< 25 MB),
   bất biến hình học (SHA-256 các bufferView hình học + geom Y gap == 0.0000m),
   max_edge_rgb_diff < 6.0 trên toàn bộ cặp biên, và xuất báo cáo shard_02_report.json.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import pathlib
import re
import struct
import sys
import time
from typing import Any

import numpy as np
from PIL import Image

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit  # noqa: E402

REPO_ROOT = glb_toolkit.REPO_ROOT
SAT_DIR = REPO_ROOT / "assets" / "satellite_dem_tiles"
REPORT_PATH = pathlib.Path(
    r"D:\MAA\OUTPUT\02_NHAT_KY_HE_THONG_AI\dalat_24x7\shards\shard_02_report.json"
)
TILE_RE = re.compile(r"^terrain_real_T_([EW])(\d{2})_([NS])(\d{2})\.glb$")

LOW_BAND_PX = 64
HIGH_BAND_PX = 6
GAUSS_WIDTH_PX = 32
CLIP_DELTA = 22.0
ITER_GAIN = 0.65
MAX_ITERS = 3
THRESH_ITER_0 = 5.5
THRESH_ITER_N = 5.0
JPEG_QUALITY = 92


def parse_tile_coords(filename: str) -> tuple[int, int] | None:
    """Giải mã tọa độ lưới (ix, iy) từ tên tệp terrain_real_T_*.glb."""
    m = TILE_RE.match(filename)
    if not m:
        return None
    ix = -int(m.group(2)) if m.group(1) == "W" else int(m.group(2))
    iy = -int(m.group(4)) if m.group(3) == "S" else int(m.group(4))
    return ix, iy


def check_jpeg_444_sof(jpeg_bytes: bytes) -> tuple[bool, str | None, list[str]]:
    """Kiểm tra marker SOF của luồng JPEG để xác nhận subsampling 4:4:4 (0x11)."""
    i = 2
    n = len(jpeg_bytes)
    while i < n - 1:
        if jpeg_bytes[i] != 0xFF:
            i += 1
            continue
        marker = jpeg_bytes[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            ncomp = jpeg_bytes[i + 9]
            comps = [jpeg_bytes[i + 10 + 3 * c + 1] for c in range(ncomp)]
            is_444 = (marker == 0xC0) and (len(comps) == 3) and all(c == 0x11 for c in comps)
            return is_444, f"0x{marker:02x}", [f"0x{c:02x}" for c in comps]
        if marker in (0xDA, 0xD9):
            break
        if marker == 0x00 or (0xD0 <= marker <= 0xD8):
            i += 2
        else:
            seg_len = struct.unpack(">H", jpeg_bytes[i + 2 : i + 4])[0]
            i += 2 + seg_len
    return False, None, []


def extract_image0_bytes(g: dict[str, Any], bin_bytes: bytes) -> bytes:
    """Trích nguyên vẹn payload nhị phân của images[0] từ GLB."""
    img_bv_idx = g["images"][0]["bufferView"]
    bv = g["bufferViews"][img_bv_idx]
    off = bv.get("byteOffset", 0)
    return bin_bytes[off : off + bv["byteLength"]]


def compute_non_image_bv_hashes(g: dict[str, Any], bin_bytes: bytes) -> list[str]:
    """Tính SHA-256 cho toàn bộ bufferView không phải ảnh (POSITION, NORMAL, TEXCOORD_0, indices)."""
    img_bv_idx = g["images"][0]["bufferView"]
    hashes: list[str] = []
    for idx, bv in enumerate(g.get("bufferViews", [])):
        if idx == img_bv_idx:
            continue
        off = bv.get("byteOffset", 0)
        chunk = bin_bytes[off : off + bv["byteLength"]]
        hashes.append(hashlib.sha256(chunk).hexdigest())
    return hashes


def read_tile_position_grid(g: dict[str, Any], bin_bytes: bytes) -> np.ndarray:
    """Đọc mảng đỉnh POSITION định dạng (N, N, 3) để kiểm tra khe hở hình học."""
    prim = g["meshes"][0]["primitives"][0]
    pa = g["accessors"][prim["attributes"]["POSITION"]]
    pbv = g["bufferViews"][pa["bufferView"]]
    poff = pbv.get("byteOffset", 0) + pa.get("byteOffset", 0)
    arr = np.frombuffer(bin_bytes, dtype="<f4", count=pa["count"] * 3, offset=poff).reshape(-1, 3)
    n = int(round(math.sqrt(len(arr))))
    if n * n != len(arr):
        raise ValueError(f"Lưới đỉnh không vuông: count={len(arr)}")
    return arr.reshape(n, n, 3)


def resample_1d(line: np.ndarray, target_len: int) -> np.ndarray:
    """Nội suy tuyến tính đường biên (L, 3) sang chiều dài target_len khi hai tile khác độ phân giải."""
    if len(line) == target_len:
        return line
    x_old = np.linspace(0.0, 1.0, len(line), dtype=np.float32)
    x_new = np.linspace(0.0, 1.0, target_len, dtype=np.float32)
    out = np.empty((target_len, 3), dtype=np.float32)
    for c in range(3):
        out[:, c] = np.interp(x_new, x_old, line[:, c])
    return out


def gaussian_1d_smooth(arr_2d: np.ndarray, width: int = GAUSS_WIDTH_PX) -> np.ndarray:
    """Làm mượt Gaussian 1D dọc theo đường biên để loại bỏ hiện tượng sọc vuông góc biên."""
    sigma = width / 3.0
    radius = width // 2
    x = np.arange(-radius, radius + 1, dtype=np.float32)
    kernel = np.exp(-0.5 * (x / sigma) ** 2)
    kernel /= kernel.sum()
    padded = np.pad(arr_2d, ((radius, radius), (0, 0)), mode="edge")
    out = np.empty_like(arr_2d)
    for c in range(3):
        out[:, c] = np.convolve(padded[:, c], kernel, mode="valid")
    return out


def build_seam_pairs(coords: set[tuple[int, int]]) -> list[tuple[str, tuple[int, int], tuple[int, int]]]:
    """Liệt kê toàn bộ cặp biên Đông–Tây (EW) và Bắc–Nam (NS) từ tập tọa độ lưới."""
    pairs: list[tuple[str, tuple[int, int], tuple[int, int]]] = []
    for ix, iy in sorted(coords):
        if (ix + 1, iy) in coords:
            pairs.append(("EW", (ix, iy), (ix + 1, iy)))
        if (ix, iy + 1) in coords:
            pairs.append(("NS", (ix, iy), (ix, iy + 1)))
    return pairs


def extract_pair_edges(
    arr_a: np.ndarray, arr_b: np.ndarray, kind: str
) -> tuple[np.ndarray, np.ndarray]:
    """Lấy hai dải pixel mép tương ứng của cặp biên EW hoặc NS (v=0 ở đỉnh ảnh phía Bắc)."""
    if kind == "EW":
        return arr_a[:, -1, :], arr_b[:, 0, :]
    return arr_a[0, :, :], arr_b[-1, :, :]


def compute_pair_diff(arr_a: np.ndarray, arr_b: np.ndarray, kind: str) -> float:
    """Tính mean_abs_rgb_diff giữa hai cạnh kề nhau."""
    edge_a, edge_b = extract_pair_edges(arr_a, arr_b, kind)
    target_len = max(len(edge_a), len(edge_b))
    ea_r = resample_1d(edge_a, target_len)
    wb_r = resample_1d(edge_b, target_len)
    return float(np.mean(np.abs(ea_r - wb_r)))


def measure_all_pairs(
    tile_arrays: dict[tuple[int, int], np.ndarray],
    pairs: list[tuple[str, tuple[int, int], tuple[int, int]]],
) -> list[dict[str, Any]]:
    """Đo độ lệch màu biên trên toàn bộ cặp EW và NS."""
    results: list[dict[str, Any]] = []
    for kind, a_k, b_k in pairs:
        diff = compute_pair_diff(tile_arrays[a_k], tile_arrays[b_k], kind)
        results.append({"kind": kind, "a": list(a_k), "b": list(b_k), "diff": diff})
    return results


def accumulate_edge_adjustment(
    acc_a: np.ndarray,
    acc_b: np.ndarray,
    arr_a: np.ndarray,
    arr_b: np.ndarray,
    kind: str,
    w_low: np.ndarray,
    w_high: np.ndarray,
) -> None:
    """Tính và cộng dồn hiệu chỉnh hòa sắc vào dải rìa 64px của cặp tile (A, B)."""
    edge_a, edge_b = extract_pair_edges(arr_a, arr_b, kind)
    ea_on_b = resample_1d(edge_a, len(edge_b))
    eb_on_a = resample_1d(edge_b, len(edge_a))

    raw_a = np.clip(ITER_GAIN * 0.5 * (eb_on_a - edge_a), -CLIP_DELTA, CLIP_DELTA)
    raw_b = np.clip(ITER_GAIN * 0.5 * (ea_on_b - edge_b), -CLIP_DELTA, CLIP_DELTA)
    low_a = np.clip(gaussian_1d_smooth(raw_a, GAUSS_WIDTH_PX), -CLIP_DELTA, CLIP_DELTA)
    low_b = np.clip(gaussian_1d_smooth(raw_b, GAUSS_WIDTH_PX), -CLIP_DELTA, CLIP_DELTA)
    hi_a = raw_a - low_a
    hi_b = raw_b - low_b

    if kind == "EW":
        acc_a[:, -LOW_BAND_PX:, :] += low_a[:, None, :] * w_low[::-1][None, :, None]
        acc_a[:, -HIGH_BAND_PX:, :] += hi_a[:, None, :] * w_high[::-1][None, :, None]
        acc_b[:, :LOW_BAND_PX, :] += low_b[:, None, :] * w_low[None, :, None]
        acc_b[:, :HIGH_BAND_PX, :] += hi_b[:, None, :] * w_high[None, :, None]
    else:
        acc_a[:LOW_BAND_PX, :, :] += low_a[None, :, :] * w_low[:, None, None]
        acc_a[:HIGH_BAND_PX, :, :] += hi_a[None, :, :] * w_high[:, None, None]
        acc_b[-LOW_BAND_PX:, :, :] += low_b[None, :, :] * w_low[::-1, None, None]
        acc_b[-HIGH_BAND_PX:, :, :] += hi_b[None, :, :] * w_high[::-1, None, None]


def encode_jpeg_444(arr: np.ndarray, quality: int = JPEG_QUALITY) -> bytes:
    """Nén mảng ảnh RGB float32 thành JPEG chuẩn 4:4:4 (subsampling=0, optimize=True)."""
    u8 = np.rint(np.clip(arr, 0.0, 255.0)).astype(np.uint8)
    im = Image.fromarray(u8, mode="RGB")
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality, subsampling=0, optimize=True)
    return buf.getvalue()


def write_glb_image0_atomic(path: pathlib.Path, new_jpeg: bytes) -> int:
    """
    Chỉ thay dữ liệu JPEG của images[0] trong GLB, đóng gói lại sạch các bufferView
    (đệm bội số 4 byte \\x00), cập nhật byteOffset/byteLength/buffers[0].byteLength
    và ghi nguyên tử qua tệp .tmp + os.replace().
    """
    g, bin_old = glb_toolkit.read_glb_raw(path)
    imgs = g.get("images", [])
    if not imgs or "bufferView" not in imgs[0]:
        raise ValueError(f"Tệp không có images[0].bufferView hợp lệ: {path}")
    img_bv_idx = imgs[0]["bufferView"]

    new_chunks: list[bytes] = []
    cur_offset = 0
    for bvi, bv in enumerate(g.get("bufferViews", [])):
        if bvi == img_bv_idx:
            chunk = new_jpeg
        else:
            old_off = bv.get("byteOffset", 0)
            chunk = bin_old[old_off : old_off + bv["byteLength"]]
        bv["byteOffset"] = cur_offset
        bv["byteLength"] = len(chunk)
        padded = glb_toolkit.pad4(chunk, b"\x00")
        new_chunks.append(padded)
        cur_offset += len(padded)

    imgs[0]["mimeType"] = "image/jpeg"
    if g.get("buffers"):
        g["buffers"][0]["byteLength"] = cur_offset

    new_bin = b"".join(new_chunks)
    j_padded = glb_toolkit.pad4(
        json.dumps(g, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), b" "
    )
    total_len = 12 + 8 + len(j_padded) + 8 + len(new_bin)
    glb_bytes = (
        struct.pack("<4sII", b"glTF", 2, total_len)
        + struct.pack("<II", len(j_padded), 0x4E4F534A)
        + j_padded
        + struct.pack("<II", len(new_bin), 0x004E4942)
        + new_bin
    )

    tmp_path = path.with_name(path.name + ".tmp")
    with open(tmp_path, "wb") as f:
        f.write(glb_bytes)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)
    return len(glb_bytes)


def edge_geom_y_gap(pos_a: np.ndarray, pos_b: np.ndarray, kind: str) -> float:
    """Đo sai lệch cao độ Y lớn nhất dọc đường biên chung (hỗ trợ cả hai lưới 257 và 129)."""
    if kind == "EW":
        ya = pos_a[:, -1, 1]
        yb = pos_b[:, 0, 1]
    else:
        ya = pos_a[0, :, 1]
        yb = pos_b[-1, :, 1]
    if len(ya) == len(yb):
        return float(np.max(np.abs(ya - yb)))
    hi, lo = (ya, yb) if len(ya) > len(yb) else (yb, ya)
    step = (len(hi) - 1) // (len(lo) - 1)
    return float(np.max(np.abs(hi[::step] - lo)))


def main() -> int:
    t0 = time.time()
    tile_paths: dict[tuple[int, int], pathlib.Path] = {}
    for p in sorted(SAT_DIR.glob("terrain_real_T_*.glb")):
        coords = parse_tile_coords(p.name)
        if coords is not None:
            tile_paths[coords] = p

    if len(tile_paths) != 117:
        raise RuntimeError(f"Kỳ vọng 117 tile terrain_real_T_*.glb, tìm thấy {len(tile_paths)}")

    pairs = build_seam_pairs(set(tile_paths.keys()))
    ew_count = sum(1 for k, _, _ in pairs if k == "EW")
    ns_count = sum(1 for k, _, _ in pairs if k == "NS")

    orig_geom_hashes: dict[tuple[int, int], list[str]] = {}
    tile_arrays: dict[tuple[int, int], np.ndarray] = {}
    need_444_reencode: set[tuple[int, int]] = set()

    for k, p in tile_paths.items():
        g, b = glb_toolkit.read_glb_raw(p)
        orig_geom_hashes[k] = compute_non_image_bv_hashes(g, b)
        img_bytes = extract_image0_bytes(g, b)
        is_444, _, _ = check_jpeg_444_sof(img_bytes)
        if not is_444:
            need_444_reencode.add(k)
        tile_arrays[k] = np.asarray(Image.open(io.BytesIO(img_bytes)).convert("RGB"), dtype=np.float32)

    before_metrics = measure_all_pairs(tile_arrays, pairs)
    before_vals = [m["diff"] for m in before_metrics]
    max_diff_before = float(max(before_vals))
    mean_diff_before = float(np.mean(before_vals))
    pairs_above_6_before = sum(1 for v in before_vals if v > 6.0)
    pairs_above_65_before = sum(1 for v in before_vals if v > 6.5)

    print(
        f"[BEFORE] tiles={len(tile_paths)}, pairs={len(pairs)} (EW={ew_count}, NS={ns_count}) | "
        f"mean={mean_diff_before:.4f}, max={max_diff_before:.4f}, >6.5={pairs_above_65_before}, >6.0={pairs_above_6_before}",
        flush=True,
    )

    w_low = 0.5 * (1.0 + np.cos(math.pi * np.arange(LOW_BAND_PX, dtype=np.float32) / float(LOW_BAND_PX)))
    w_high = 0.5 * (1.0 + np.cos(math.pi * np.arange(HIGH_BAND_PX, dtype=np.float32) / float(HIGH_BAND_PX)))

    modified_keys: set[tuple[int, int]] = set()
    for it in range(MAX_ITERS):
        thresh = THRESH_ITER_0 if it == 0 else THRESH_ITER_N
        acc = {k: np.zeros_like(v) for k, v in tile_arrays.items()}
        touched: set[tuple[int, int]] = set()

        for kind, a_k, b_k in pairs:
            diff_m = compute_pair_diff(tile_arrays[a_k], tile_arrays[b_k], kind)
            if diff_m > thresh:
                touched.add(a_k)
                touched.add(b_k)
                accumulate_edge_adjustment(
                    acc[a_k], acc[b_k], tile_arrays[a_k], tile_arrays[b_k], kind, w_low, w_high
                )

        if not touched:
            print(f"[ITER {it + 1}] Đã hội tụ (0 cặp vượt ngưỡng {thresh:.1f}).", flush=True)
            break

        for k in touched:
            tile_arrays[k] = np.clip(
                tile_arrays[k] + np.clip(acc[k], -CLIP_DELTA, CLIP_DELTA), 0.0, 255.0
            )
            modified_keys.add(k)

        it_vals = [m["diff"] for m in measure_all_pairs(tile_arrays, pairs)]
        print(
            f"[ITER {it + 1}] thresh>{thresh:.1f}, touched={len(touched)} | "
            f"mean={np.mean(it_vals):.4f}, max={max(it_vals):.4f}",
            flush=True,
        )

    write_keys = modified_keys | need_444_reencode
    for idx, k in enumerate(sorted(write_keys), 1):
        jpg_bytes = encode_jpeg_444(tile_arrays[k], quality=JPEG_QUALITY)
        sz = write_glb_image0_atomic(tile_paths[k], jpg_bytes)
        if idx % 20 == 0 or idx == len(write_keys):
            print(f"  [WRITE {idx:3d}/{len(write_keys)}] {tile_paths[k].name} -> {sz / 1024:.1f} KB", flush=True)

    # Kiểm chứng hậu kỳ độc lập từ các tệp GLB trên đĩa
    verified_arrays: dict[tuple[int, int], np.ndarray] = {}
    verified_pos: dict[tuple[int, int], np.ndarray] = {}
    subsampling_444_count = 0
    validate_pass_count = 0
    geom_unchanged_count = 0
    max_glb_bytes = 0

    for k, p in sorted(tile_paths.items()):
        st = glb_toolkit.validate_glb_file(p)
        validate_pass_count += 1
        max_glb_bytes = max(max_glb_bytes, st["size_bytes"])

        g, b = glb_toolkit.read_glb_raw(p)
        if compute_non_image_bv_hashes(g, b) == orig_geom_hashes[k]:
            geom_unchanged_count += 1

        img_bytes = extract_image0_bytes(g, b)
        is_444, sof_mk, comps = check_jpeg_444_sof(img_bytes)
        if is_444:
            subsampling_444_count += 1
        else:
            raise RuntimeError(f"Tile {p.name} không đạt JPEG 4:4:4 (SOF={sof_mk}, comps={comps})")

        verified_arrays[k] = np.asarray(Image.open(io.BytesIO(img_bytes)).convert("RGB"), dtype=np.float32)
        verified_pos[k] = read_tile_position_grid(g, b)

    max_geom_y_gap = 0.0
    for kind, a_k, b_k in pairs:
        max_geom_y_gap = max(max_geom_y_gap, edge_geom_y_gap(verified_pos[a_k], verified_pos[b_k], kind))

    after_metrics = measure_all_pairs(verified_arrays, pairs)
    after_vals = [m["diff"] for m in after_metrics]
    max_diff_after = float(max(after_vals))
    mean_diff_after = float(np.mean(after_vals))
    pairs_above_6_after = sum(1 for v in after_vals if v > 6.0)

    if subsampling_444_count != 117:
        raise RuntimeError(f"Số tile 4:4:4 không đạt 117: {subsampling_444_count}")
    if validate_pass_count != 117:
        raise RuntimeError(f"Số tile validate_glb_file PASS không đạt 117: {validate_pass_count}")
    if geom_unchanged_count != 117:
        raise RuntimeError(f"Có tile bị biến đổi buffer hình học: {geom_unchanged_count}/117")
    if max_geom_y_gap > 1e-4:
        raise RuntimeError(f"Khe hở hình học Y khác 0: {max_geom_y_gap:.6f}m")
    if max_diff_after >= 6.0:
        raise RuntimeError(f"max_diff_after={max_diff_after:.4f} >= 6.0")

    report = {
        "status": "PASS",
        "tile_count": len(tile_paths),
        "pair_count": len(pairs),
        "ew_pair_count": ew_count,
        "ns_pair_count": ns_count,
        "max_diff_before": round(max_diff_before, 4),
        "max_diff_after": round(max_diff_after, 4),
        "mean_diff_before": round(mean_diff_before, 4),
        "mean_diff_after": round(mean_diff_after, 4),
        "modified_count": len(write_keys),
        "subsampling_444_count": subsampling_444_count,
        "validate_glb_pass_count": validate_pass_count,
        "geometry_hash_unchanged_count": geom_unchanged_count,
        "geom_y_gap_max_m": round(max_geom_y_gap, 6),
        "max_glb_size_mb": round(max_glb_bytes / (1024 * 1024), 4),
        "pairs_above_6_before": pairs_above_6_before,
        "pairs_above_6_after": pairs_above_6_after,
        "top_pairs_before": sorted(before_metrics, key=lambda x: -x["diff"])[:5],
        "top_pairs_after": sorted(after_metrics, key=lambda x: -x["diff"])[:5],
        "elapsed_sec": round(time.time() - t0, 2),
        "script_path": str(pathlib.Path(__file__).resolve()),
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_report = REPORT_PATH.with_name(REPORT_PATH.name + ".tmp")
    with open(tmp_report, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_report, REPORT_PATH)

    print(
        f"[AFTER] PASS 117/117 | modified={len(write_keys)}, 444={subsampling_444_count}/117, "
        f"geom_gap={max_geom_y_gap:.4f}m, mean={mean_diff_after:.4f}, max={max_diff_after:.4f} (<6.0), "
        f"max_glb={report['max_glb_size_mb']:.2f}MB | {report['elapsed_sec']}s",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
