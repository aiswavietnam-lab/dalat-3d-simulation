#!/usr/bin/env python3
"""
build_residential_pbr_textures.py — Sinh bộ texture PBR mặt đứng kiến trúc nhà dân Đà Lạt
chuẩn tỷ lệ mét thực (3 gian x 3 tầng = 9.6m x 9.9m, tầng trệt 9.6m x 3.8m, lan can 2.4m),
lặp liền mạch 100% (seamless wrap), xuất chuẩn JPEG Q92 4:4:4 (subsampling=0) vào assets/pbr/.
"""

from __future__ import annotations

import pathlib
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PBR_DIR = REPO_ROOT / "assets" / "pbr"

WORK_SZ = 2048
OUT_SZ = 1024


def make_tileable_noise(shape: tuple[int, int], scales: list[tuple[int, float]], seed: int = 42) -> np.ndarray:
    """Sinh nhiễu 2D tuần hoàn 100% không lộ đường nối biên ở mọi tần số không gian."""
    rng = np.random.default_rng(seed)
    h, w = shape
    acc = np.zeros((h, w), dtype=np.float32)
    for grid_n, amp in scales:
        g = rng.uniform(-1.0, 1.0, size=(grid_n, grid_n)).astype(np.float32)
        im_g = Image.fromarray(((g * 0.5 + 0.5) * 255.0).astype(np.uint8), mode="L")
        # Pad tuần hoàn bằng cách nhân bản 3x3 rồi crop phần giữa để bilinear/bicubic không lỗi mép
        tiled = Image.new("L", (grid_n * 3, grid_n * 3))
        for ry in range(3):
            for rx in range(3):
                tiled.paste(im_g, (rx * grid_n, ry * grid_n))
        up = tiled.resize((w * 3, h * 3), Image.Resampling.BICUBIC)
        mid = up.crop((w, h, w * 2, h * 2))
        arr = (np.asarray(mid, dtype=np.float32) / 255.0 - 0.5) * 2.0
        acc += arr * amp
    return acc


def height_to_normal_rgb(height: np.ndarray, strength: float = 4.2) -> Image.Image:
    """Chuyển bản đồ độ cao tuần hoàn (float32) sang Normal Map OpenGL (Y+) mượt."""
    dx = 0.5 * (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = 0.5 * (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    # Trong hệ ảnh PIL (trục y hướng xuống), v tăng hướng lên -> đảo dấu dy
    nx = -dx
    ny = dy
    nz = np.ones_like(height, dtype=np.float32)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
    nx /= norm
    ny /= norm
    nz /= norm
    rgb = np.stack([(nx * 0.5 + 0.5), (ny * 0.5 + 0.5), (nz * 0.5 + 0.5)], axis=-1)
    return Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), mode="RGB")


def save_jpg_444(img: Image.Image, path: pathlib.Path, quality: int = 92) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(path, format="JPEG", quality=quality, subsampling=0, optimize=True)


def downscale_rgb(arr_or_img, is_gray: bool = False) -> Image.Image:
    if isinstance(arr_or_img, np.ndarray):
        if is_gray:
            im = Image.fromarray(np.clip(arr_or_img, 0, 255).astype(np.uint8), mode="L")
        else:
            im = Image.fromarray(np.clip(arr_or_img, 0, 255).astype(np.uint8), mode="RGB")
    else:
        im = arr_or_img
    return im.resize((OUT_SZ, OUT_SZ), Image.Resampling.LANCZOS)


def blend_ao_rect(arr: np.ndarray, height: np.ndarray, x0: int, y0: int, x1: int, y1: int, darkness: float = 0.22, pad: int = 16) -> None:
    """Đổ bóng AO mềm nhẹ quanh khung/bậu cửa sổ trên mảng RGB (H,W,3)."""
    h_max, w_max = arr.shape[:2]
    xa = max(0, x0 - pad)
    xb = min(w_max, x1 + pad)
    ya = max(0, y0 - pad)
    yb = min(h_max, y1 + pad)
    if xb <= xa or yb <= ya:
        return
    yy, xx = np.mgrid[ya:yb, xa:xb]
    dx = np.maximum(0, np.maximum(x0 - xx, xx - x1))
    dy = np.maximum(0, np.maximum(y0 - yy, yy - y1))
    dist = np.sqrt(dx * dx + dy * dy)
    factor = 1.0 - darkness * np.exp(-dist / max(3.5, pad * 0.42))
    arr[ya:yb, xa:xb] *= factor[..., None]
    height[ya:yb, xa:xb] -= 0.04 * np.exp(-dist / max(3.5, pad * 0.42))


def paint_window_glass_and_night(
    albedo: np.ndarray,
    rough: np.ndarray,
    height: np.ndarray,
    emissive: np.ndarray,
    gx0: int,
    gy0: int,
    gx1: int,
    gy1: int,
    frame_col: tuple[int, int, int],
    night_lvl: float,
    curtain_seed: int,
    arched: bool = False,
    n_cols: int = 2,
    n_rows: int = 3,
    frame_w: int = 13,
    mullion_w: int = 7,
) -> None:
    """Vẽ ô kính cửa sổ, khung/đố chia kính, độ nhám phản xạ trời và ánh sáng phòng ban đêm."""
    rng = np.random.default_rng(curtain_seed)
    gw = max(16, gx1 - gx0)
    gh = max(16, gy1 - gy0)
    yy, xx = np.mgrid[gy0:gy1, gx0:gx1]
    u = (xx - gx0) / float(gw)
    v = (yy - gy0) / float(gh)

    if arched:
        arch_r = gw * 0.5
        cy_a = gy0 + arch_r * 0.72
        cx_a = gx0 + arch_r
        in_arch = (yy >= cy_a) | (((xx - cx_a) ** 2 + ((yy - cy_a) / 0.72) ** 2) <= (arch_r ** 2))
    else:
        in_arch = np.ones((gh, gw), dtype=bool)

    # Kính phản chiếu bầu trời Đà Lạt xanh xám dịu + nét rèm vải mềm phía trong
    sky_grad = (1.0 - v) * 1.15 + 0.12 * np.sin(u * 3.14159)
    curtain_folds = 0.5 + 0.5 * np.sin(u * (14.0 + rng.uniform(2, 8)) + rng.uniform(0, 6.2))
    has_curtain = rng.random() < 0.62
    glass_rgb = np.zeros((gh, gw, 3), dtype=np.float32)
    glass_rgb[..., 0] = 28.0 + 18.0 * sky_grad
    glass_rgb[..., 1] = 43.0 + 24.0 * sky_grad
    glass_rgb[..., 2] = 58.0 + 30.0 * sky_grad
    if has_curtain:
        c_mask = (u < rng.uniform(0.28, 0.45)) | (u > rng.uniform(0.55, 0.72))
        curtain_col = np.array([156.0, 145.0, 126.0], dtype=np.float32) * (0.58 + 0.14 * curtain_folds[..., None])
        glass_rgb = np.where(c_mask[..., None], glass_rgb * 0.42 + curtain_col * 0.58, glass_rgb)

    # Đường lóe nhẹ kính chéo
    diag = np.exp(-(((u * 0.85 + v * 0.65 - 0.68)) ** 2) / 0.012) * 20.0
    glass_rgb += diag[..., None]

    # Xác định khung ngoài & đố chia kính
    is_outer_frame = (
        (xx < gx0 + frame_w) | (xx >= gx1 - frame_w) | (yy < gy0 + frame_w) | (yy >= gy1 - frame_w)
    )
    if arched:
        arch_r = gw * 0.5
        cy_a = gy0 + arch_r * 0.72
        cx_a = gx0 + arch_r
        dist_a = np.sqrt((xx - cx_a) ** 2 + ((yy - cy_a) / 0.72) ** 2)
        is_outer_frame = is_outer_frame | ((yy < cy_a) & (dist_a >= arch_r - frame_w) & in_arch)

    is_mullion = np.zeros((gh, gw), dtype=bool)
    for ci in range(1, n_cols):
        mx = int(gx0 + gw * ci / float(n_cols))
        is_mullion |= np.abs(xx - mx) <= (mullion_w // 2)
    for ri in range(1, n_rows):
        my = int(gy0 + gh * ri / float(n_rows))
        is_mullion |= np.abs(yy - my) <= (mullion_w // 2)

    is_frame = (is_outer_frame | is_mullion) & in_arch
    is_glass = in_arch & (~is_frame)

    fcol = np.array(frame_col, dtype=np.float32)
    albedo[gy0:gy1, gx0:gx1] = np.where(is_glass[..., None], glass_rgb, albedo[gy0:gy1, gx0:gx1])
    albedo[gy0:gy1, gx0:gx1] = np.where(is_frame[..., None], fcol, albedo[gy0:gy1, gx0:gx1])

    # Kính phản xạ mịn (rough ~ 0.14 = 36/255), khung bán mờ (~ 0.45 = 115/255)
    rough[gy0:gy1, gx0:gx1] = np.where(is_glass, 36.0, rough[gy0:gy1, gx0:gx1])
    rough[gy0:gy1, gx0:gx1] = np.where(is_frame, 115.0, rough[gy0:gy1, gx0:gx1])

    # Độ cao nổi khối: kính thụt sâu vào trong -0.45, khung lồi +0.18
    height[gy0:gy1, gx0:gx1] = np.where(is_glass, -0.45, height[gy0:gy1, gx0:gx1])
    height[gy0:gy1, gx0:gx1] = np.where(is_frame, 0.18, height[gy0:gy1, gx0:gx1])

    # Đèn đêm qua kính: mỗi ô kính bật đèn có gradient từ trên/giữa hắt xuống ấm áp, có bóng rèm & đố
    if night_lvl > 0.02:
        glow_shape = 0.65 + 0.35 * np.exp(-(((u - 0.5) ** 2) / 0.25 + ((v - 0.45) ** 2) / 0.32))
        if has_curtain:
            glow_shape *= 0.85 + 0.15 * curtain_folds
        warm_tint = np.array([255.0, 206.0, 126.0], dtype=np.float32) if (curtain_seed % 3 != 0) else np.array([255.0, 226.0, 168.0], dtype=np.float32)
        em_rgb = warm_tint * (night_lvl * glow_shape[..., None])
        emissive[gy0:gy1, gx0:gx1] = np.where(is_glass[..., None], em_rgb, 0.0)


def paint_louvered_shutter(
    albedo: np.ndarray,
    rough: np.ndarray,
    height: np.ndarray,
    sx0: int,
    sy0: int,
    sx1: int,
    sy1: int,
    shutter_col: tuple[int, int, int],
    border: int = 11,
    slat_pitch: int = 13,
) -> None:
    """Vẽ cánh cửa chớp lá sách gỗ Đà Lạt có thanh nan nổi rõ trong Normal Map."""
    sh = sy1 - sy0
    sw = sx1 - sx0
    if sh <= 4 or sw <= 4:
        return
    yy, xx = np.mgrid[sy0:sy1, sx0:sx1]
    is_border = (xx < sx0 + border) | (xx >= sx1 - border) | (yy < sy0 + border) | (yy >= sy1 - border)
    mid_rail = np.abs(yy - (sy0 + sh // 2)) <= (border // 2)
    is_solid_wood = is_border | mid_rail

    phase = ((yy - sy0) % slat_pitch) / float(slat_pitch)
    slat_shade = 0.72 + 0.36 * np.where(phase < 0.68, 1.0 - phase * 0.45, 0.15)
    slat_h = 0.28 + 0.22 * np.where(phase < 0.68, 1.0 - phase, -0.3)

    base_c = np.array(shutter_col, dtype=np.float32)
    wood_rgb = np.where(is_solid_wood[..., None], base_c * 1.04, base_c * slat_shade[..., None])
    albedo[sy0:sy1, sx0:sx1] = wood_rgb
    rough[sy0:sy1, sx0:sx1] = np.where(is_solid_wood, 138.0, 152.0)
    height[sy0:sy1, sx0:sx1] = np.where(is_solid_wood, 0.42, slat_h)


def build_facade_3x3(variant: str) -> None:
    """Sinh mặt đứng 3 gian x 3 tầng (9.6m x 9.9m) cho 6 phong cách kiến trúc Đà Lạt."""
    sz = WORK_SZ
    seed_map = {"cream": 101, "ochre": 202, "modern": 303, "brick": 407, "rose": 509, "chalet": 613}
    n_micro = make_tileable_noise((sz, sz), [(64, 0.55), (128, 0.32), (256, 0.18)], seed=seed_map.get(variant, 101))
    n_macro = make_tileable_noise((sz, sz), [(6, 0.5), (12, 0.35), (24, 0.25)], seed=seed_map.get(variant, 101) + 300)

    if variant == "cream":
        base_wall = np.array([234.0, 224.0, 200.0], dtype=np.float32)  # #EAE0C8
        cornice_col = np.array([245.0, 239.0, 224.0], dtype=np.float32)
        sill_col = np.array([222.0, 214.0, 196.0], dtype=np.float32)
        frame_col = (244, 240, 230)
        shutter_col = (46, 88, 66)  # Xanh thông lá sách cổ điển
        out_prefix = "dalat_facade_cream_shutters"
        wall_rough = 216.0
        night_grid = [
            [0.92, 0.03, 0.78],
            [0.42, 0.96, 0.03],
            [0.86, 0.52, 0.90],
        ]
    elif variant == "ochre":
        base_wall = np.array([222.0, 197.0, 155.0], dtype=np.float32)  # #DEC59B đá rửa vàng đất Pháp
        cornice_col = np.array([239.0, 229.0, 206.0], dtype=np.float32)
        sill_col = np.array([234.0, 224.0, 200.0], dtype=np.float32)
        frame_col = (242, 236, 220)
        shutter_col = (94, 62, 42)  # Gỗ gụ nâu trầm kiểu biệt thự Pháp
        out_prefix = "dalat_facade_french_ochre"
        wall_rough = 222.0
        night_grid = [
            [0.03, 0.88, 0.56],
            [0.95, 0.45, 0.84],
            [0.64, 0.92, 0.04],
        ]
    elif variant == "brick":
        base_wall = np.array([174.0, 96.0, 72.0], dtype=np.float32)  # Gạch trần đất nung Đà Lạt ấm
        cornice_col = np.array([236.0, 226.0, 208.0], dtype=np.float32)
        sill_col = np.array([218.0, 208.0, 192.0], dtype=np.float32)
        frame_col = (238, 230, 214)
        shutter_col = (68, 46, 34)  # Gỗ sẫm nổi trên nền gạch
        out_prefix = "dalat_facade_terracotta_brick"
        wall_rough = 226.0
        night_grid = [
            [0.84, 0.38, 0.03],
            [0.03, 0.92, 0.68],
            [0.90, 0.72, 0.04],
        ]
    elif variant == "rose":
        base_wall = np.array([228.0, 194.0, 186.0], dtype=np.float32)  # Hồng phấn cổ điển Domaine
        cornice_col = np.array([248.0, 242.0, 232.0], dtype=np.float32)
        sill_col = np.array([238.0, 228.0, 218.0], dtype=np.float32)
        frame_col = (248, 244, 236)
        shutter_col = (54, 82, 74)  # Lá sách xanh rêu dịu
        out_prefix = "dalat_facade_pastel_rose"
        wall_rough = 212.0
        night_grid = [
            [0.65, 0.94, 0.04],
            [0.88, 0.03, 0.82],
            [0.04, 0.78, 0.92],
        ]
    elif variant == "chalet":
        base_wall = np.array([154.0, 108.0, 72.0], dtype=np.float32)  # Ván gỗ thông cao nguyên ấm
        cornice_col = np.array([112.0, 74.0, 44.0], dtype=np.float32)
        sill_col = np.array([124.0, 86.0, 54.0], dtype=np.float32)
        frame_col = (234, 224, 206)
        shutter_col = (72, 48, 30)
        out_prefix = "dalat_facade_pine_chalet"
        wall_rough = 176.0
        night_grid = [
            [0.94, 0.62, 0.88],
            [0.04, 0.92, 0.54],
            [0.82, 0.95, 0.03],
        ]
    else:  # modern shophouse
        base_wall = np.array([240.0, 236.0, 228.0], dtype=np.float32)  # #F0ECE4 trắng ấm hiện đại
        cornice_col = np.array([212.0, 208.0, 200.0], dtype=np.float32)
        sill_col = np.array([175.0, 174.0, 172.0], dtype=np.float32)
        frame_col = (56, 63, 72)  # Khung nhôm xám than thanh mảnh
        shutter_col = (170, 118, 70)  # Lam gỗ thông
        out_prefix = "dalat_facade_shophouse_modern"
        wall_rough = 204.0
        night_grid = [
            [0.88, 0.94, 0.48],
            [0.04, 0.86, 0.92],
            [0.96, 0.03, 0.72],
        ]

    albedo = np.empty((sz, sz, 3), dtype=np.float32)
    albedo[..., 0] = base_wall[0] * (1.0 + 0.045 * n_macro + 0.032 * n_micro)
    albedo[..., 1] = base_wall[1] * (1.0 + 0.042 * n_macro + 0.032 * n_micro)
    albedo[..., 2] = base_wall[2] * (1.0 + 0.038 * n_macro + 0.030 * n_micro)

    height = (0.04 * n_micro + 0.02 * n_macro).astype(np.float32)
    rough = np.full((sz, sz), wall_rough, dtype=np.float32) + n_micro * 16.0
    emissive = np.zeros((sz, sz, 3), dtype=np.float32)

    # Thêm vân gạch nung hoặc ván gỗ ngang tự nhiên cho brick / chalet (tuần hoàn 100%)
    if variant == "brick":
        # Gạch chạy hàng ngang đều với mạch vữa sáng nhẹ
        brick_h = 32
        row_idx = np.arange(sz) // brick_h
        is_mortar_h = (np.arange(sz) % brick_h) < 4
        # Mạch dọc so le theo từng hàng gạch
        col_arr = np.arange(sz)[None, :]
        offset_arr = ((row_idx % 2) * 48)[:, None]
        is_mortar_v = ((col_arr + offset_arr) % 96) < 4
        mortar = is_mortar_h[:, None] | is_mortar_v
        cell_hash = (((row_idx[:, None] * 131 + ((col_arr + offset_arr) // 96) * 197) % 17) - 8) * 2.2
        albedo[..., 0] = np.where(mortar, 212.0, np.clip(albedo[..., 0] + cell_hash, 90, 235))
        albedo[..., 1] = np.where(mortar, 204.0, np.clip(albedo[..., 1] + cell_hash * 0.65, 50, 180))
        albedo[..., 2] = np.where(mortar, 192.0, np.clip(albedo[..., 2] + cell_hash * 0.45, 40, 150))
        height = np.where(mortar, -0.06, height + 0.08)
    elif variant == "chalet":
        # Ván gỗ thông nằm ngang cao nguyên (mỗi tấm ván ~18cm -> ~37 px ở 2K)
        plank_h = 36
        py_mod = np.arange(sz) % plank_h
        plank_idx = np.arange(sz) // plank_h
        groove = py_mod < 4
        plank_tone = (((plank_idx * 47) % 9) - 4) * 3.5
        plank_grad = (1.05 - (py_mod / float(plank_h)) * 0.14)[:, None, None]
        albedo = albedo * plank_grad + plank_tone[:, None, None]
        albedo[groove] *= 0.66
        height[groove, :] = -0.09
        height[~groove, :] += (0.06 * (1.0 - py_mod[~groove] / float(plank_h)))[:, None]

    # Tạo độ chuyển sáng nhẹ theo tầng + gờ chỉ chân tầng lặp tuần hoàn mượt
    for fi in range(3):
        y_top = int(round(fi * sz / 3.0))
        y_bot = int(round((fi + 1) * sz / 3.0))
        fh = y_bot - y_top
        v_f = np.linspace(0.0, 1.0, fh, dtype=np.float32)[:, None, None]
        # Dải bóng râm trần nhẹ trên đỉnh mỗi tầng & ẩm nhẹ sát gờ chân tầng
        shade = 0.94 + 0.08 * np.sin(v_f * np.pi)
        albedo[y_top:y_bot] *= shade

        # Gờ chỉ ngang phân tầng dày ~18cm (ở sát đáy mỗi tầng)
        band_h = 34
        by0 = y_bot - band_h
        albedo[by0:y_bot] = cornice_col[None, None, :] * (0.98 + 0.02 * n_micro[by0:y_bot, :, None])
        albedo[by0 : by0 + 6] *= 1.04
        albedo[y_bot - 6 : y_bot] *= 0.84
        height[by0:y_bot] = 0.24
        rough[by0:y_bot] = 178.0

        # Đổ bóng AO tràn qua biên đáy tầng sang đỉnh tầng tiếp theo (wrap-around)
        for ao_r in range(1, 18):
            ty = (y_bot + ao_r - 1) % sz
            albedo[ty] *= 1.0 - 0.14 * np.exp(-ao_r / 6.0)

        for bj in range(3):
            x_left = int(round(bj * sz / 3.0))
            x_right = int(round((bj + 1) * sz / 3.0))
            xc = (x_left + x_right) // 2
            night_lvl = night_grid[fi][bj]
            seed_win = (fi + 1) * 31 + (bj + 1) * 97 + len(variant) * 13

            if variant == "ochre":
                # Bổ trụ dọc kiến trúc Pháp rất dịu giữa các gian (width 34px wrap)
                pil_w = 18
                for dx in range(-pil_w, pil_w):
                    px = (x_left + dx) % sz
                    albedo[y_top:by0, px] = cornice_col * (0.96 + 0.02 * n_micro[y_top:by0, px, None])
                    height[y_top:by0, px] = 0.12

                # Cửa sổ Pháp chữ nhật/vòm nhẹ + bậu sắt hoa dưới
                ww, wh = 244, 326
                gx0, gx1 = xc - ww // 2, xc + ww // 2
                gy1 = y_bot - 196
                gy0 = gy1 - wh
                blend_ao_rect(albedo, height, gx0 - 12, gy0 - 10, gx1 + 12, gy1 + 26, darkness=0.22, pad=18)

                # Khung phào đá quanh vòm cửa sổ
                albedo[gy0 - 16 : gy1 + 4, gx0 - 16 : gx1 + 16] = cornice_col
                height[gy0 - 16 : gy1 + 4, gx0 - 16 : gx1 + 16] = 0.20

                paint_window_glass_and_night(
                    albedo, rough, height, emissive,
                    gx0, gy0, gx1, gy1, frame_col, night_lvl, seed_win,
                    arched=True, n_cols=2, n_rows=3, frame_w=13, mullion_w=7,
                )
                # Hai cánh lá sách nâu gỗ gụ
                sh_w = 104
                paint_louvered_shutter(albedo, rough, height, gx0 - sh_w - 10, gy0 + 42, gx0 - 10, gy1, shutter_col)
                paint_louvered_shutter(albedo, rough, height, gx1 + 10, gy0 + 42, gx1 + 10 + sh_w, gy1, shutter_col)
                # Bậu cửa đá & song sắt Juliet thanh mảnh
                albedo[gy1 : gy1 + 24, gx0 - 22 : gx1 + 22] = sill_col
                albedo[gy1 + 16 : gy1 + 24, gx0 - 22 : gx1 + 22] *= 0.85
                height[gy1 : gy1 + 24, gx0 - 22 : gx1 + 22] = 0.30
                rough[gy1 : gy1 + 24, gx0 - 22 : gx1 + 22] = 165.0

            elif variant in ("cream", "brick", "rose", "chalet"):
                ww, wh = 250, 316
                gx0, gx1 = xc - ww // 2, xc + ww // 2
                gy1 = y_bot - 196
                gy0 = gy1 - wh
                blend_ao_rect(albedo, height, gx0 - 108, gy0 - 14, gx1 + 108, gy1 + 26, darkness=0.22, pad=18)

                # Lanh-tô trên cửa sổ
                albedo[gy0 - 22 : gy0, gx0 - 18 : gx1 + 18] = cornice_col
                height[gy0 - 22 : gy0, gx0 - 18 : gx1 + 18] = 0.25

                paint_window_glass_and_night(
                    albedo, rough, height, emissive,
                    gx0, gy0, gx1, gy1, frame_col, night_lvl, seed_win,
                    arched=(variant == "rose"), n_cols=2, n_rows=3, frame_w=13, mullion_w=7,
                )
                sh_w = 106
                paint_louvered_shutter(albedo, rough, height, gx0 - sh_w - 4, gy0 + (28 if variant == "rose" else 0), gx0 - 4, gy1, shutter_col)
                paint_louvered_shutter(albedo, rough, height, gx1 + 4, gy0 + (28 if variant == "rose" else 0), gx1 + 4 + sh_w, gy1, shutter_col)
                albedo[gy1 : gy1 + 22, gx0 - 20 : gx1 + 20] = sill_col
                albedo[gy1 + 14 : gy1 + 22, gx0 - 20 : gx1 + 20] *= 0.84
                height[gy1 : gy1 + 22, gx0 - 20 : gx1 + 20] = 0.30
                rough[gy1 : gy1 + 22, gx0 - 20 : gx1 + 20] = 165.0

            else:  # modern shophouse: cửa sổ lớn khung nhôm xám + mảng lam gỗ thông trang trí
                ww, wh = 290, 332
                gx0, gx1 = xc - ww // 2 - 48, xc + ww // 2 - 48
                gy1 = y_bot - 184
                gy0 = gy1 - wh
                # Mảng lam gỗ thông thẳng đứng bên phải mỗi ô cửa
                lx0, lx1 = gx1 + 18, gx1 + 132
                paint_louvered_shutter(albedo, rough, height, lx0, gy0, lx1, gy1, shutter_col, border=8, slat_pitch=14)
                blend_ao_rect(albedo, height, gx0 - 8, gy0 - 10, lx1 + 8, gy1 + 20, darkness=0.20, pad=16)

                paint_window_glass_and_night(
                    albedo, rough, height, emissive,
                    gx0, gy0, gx1, gy1, frame_col, night_lvl, seed_win,
                    arched=False, n_cols=3, n_rows=2, frame_w=10, mullion_w=6,
                )
                albedo[gy1 : gy1 + 18, gx0 - 12 : gx1 + 12] = sill_col
                height[gy1 : gy1 + 18, gx0 - 12 : gx1 + 12] = 0.24
                rough[gy1 : gy1 + 18, gx0 - 12 : gx1 + 12] = 155.0

    # Xuất xuống 1024x1024 chuẩn JPEG 4:4:4
    save_jpg_444(downscale_rgb(albedo), PBR_DIR / f"{out_prefix}_albedo.jpg", quality=92)
    save_jpg_444(downscale_rgb(rough, is_gray=True), PBR_DIR / f"{out_prefix}_rough.jpg", quality=90)
    save_jpg_444(downscale_rgb(emissive), PBR_DIR / f"{out_prefix}_emissive.jpg", quality=90)
    norm_img = height_to_normal_rgb(height, strength=4.6).resize((OUT_SZ, OUT_SZ), Image.Resampling.LANCZOS)
    save_jpg_444(norm_img, PBR_DIR / f"{out_prefix}_normal.jpg", quality=90)


def build_shopfront_ground() -> None:
    """Sinh mặt tiền tầng trệt phố núi (3 gian x 1 tầng = 9.6m x 3.8m)."""
    sz = WORK_SZ
    n_micro = make_tileable_noise((sz, sz), [(64, 0.55), (128, 0.30), (256, 0.20)], seed=777)
    n_stone = make_tileable_noise((sz, sz), [(40, 0.6), (96, 0.3)], seed=888)

    albedo = np.empty((sz, sz, 3), dtype=np.float32)
    wall_c = np.array([232.0, 223.0, 204.0], dtype=np.float32)
    albedo[..., 0] = wall_c[0] * (1.0 + 0.03 * n_micro)
    albedo[..., 1] = wall_c[1] * (1.0 + 0.03 * n_micro)
    albedo[..., 2] = wall_c[2] * (1.0 + 0.03 * n_micro)

    height = (0.04 * n_micro).astype(np.float32)
    rough = np.full((sz, sz), 212.0, dtype=np.float32)
    emissive = np.zeros((sz, sz, 3), dtype=np.float32)

    # 1. Chân tường ốp đá chẻ cao ~0.50m ở đáy (py = sz - 270 .. sz)
    stone_y0 = sz - 270
    albedo[stone_y0:sz, :, 0] = 98.0 + 22.0 * n_stone[stone_y0:sz, :]
    albedo[stone_y0:sz, :, 1] = 102.0 + 21.0 * n_stone[stone_y0:sz, :]
    albedo[stone_y0:sz, :, 2] = 106.0 + 20.0 * n_stone[stone_y0:sz, :]
    height[stone_y0:sz, :] = 0.26 + 0.14 * n_stone[stone_y0:sz, :]
    rough[stone_y0:sz, :] = 205.0
    # Mạch vữa đá ngang nhẹ
    for sy in range(stone_y0, sz, 66):
        albedo[sy : sy + 5, :] *= 0.72
        height[sy : sy + 5, :] -= 0.12

    # 2. Dải chỉ dầm trần trên cùng (py = 0 .. 115)
    albedo[0:115, :] = np.array([240.0, 234.0, 219.0], dtype=np.float32)
    albedo[104:115, :] *= 0.84
    height[0:115, :] = 0.22

    # 3. Ba gian cửa tiệm phố núi (bảng gỗ/đậm + cửa kính khung gỗ rộng mở đón khách)
    sign_palettes = [
        (48, 66, 54),   # Bảng xanh thông cổ điển Đà Lạt
        (92, 54, 34),   # Bảng gỗ nâu ấm cafe Đà Lạt
        (44, 52, 68),   # Bảng xanh dương sẫm
    ]
    for bj in range(3):
        x_left = int(round(bj * sz / 3.0))
        x_right = int(round((bj + 1) * sz / 3.0))
        xc = (x_left + x_right) // 2

        # Cột hai bên gian rộng ~0.48m
        pil_c = np.array([242.0, 236.0, 222.0], dtype=np.float32)
        albedo[115:stone_y0, x_left : x_left + 58] = pil_c
        albedo[115:stone_y0, x_right - 58 : x_right] = pil_c
        height[115:stone_y0, x_left : x_left + 58] = 0.16
        height[115:stone_y0, x_right - 58 : x_right] = 0.16

        # Bảng hiệu phía trên mỗi gian (py = 145 .. 405)
        sx0, sx1 = x_left + 74, x_right - 74
        sy0, sy1 = 155, 410
        blend_ao_rect(albedo, height, sx0, sy0, sx1, sy1, darkness=0.22, pad=18)
        scol = np.array(sign_palettes[bj], dtype=np.float32)
        albedo[sy0:sy1, sx0:sx1] = scol
        albedo[sy0 + 10 : sy1 - 10, sx0 + 10 : sx1 - 10] *= 1.04
        # Đường viền vàng trang trí & chữ trang trí thanh lịch ở giữa biển hiệu
        albedo[sy0 + 16 : sy0 + 22, sx0 + 20 : sx1 - 20] = [232, 198, 134]
        albedo[sy1 - 22 : sy1 - 16, sx0 + 20 : sx1 - 20] = [232, 198, 134]
        # Tạo nhịp chữ bảng hiệu phong cách Đà Lạt tự nhiên (tránh vạch đều giống mã vạch)
        rng_s = np.random.default_rng(1200 + bj)
        cx_t = sx0 + 78
        cy_t = (sy0 + sy1) // 2
        while cx_t < sx1 - 88:
            word_w = int(rng_s.integers(42, 92))
            if cx_t + word_w >= sx1 - 76:
                break
            # Vẽ dải chữ mảnh ngang có các nét dọc ngẫu nhiên tạo cảm giác chữ viết
            albedo[cy_t - 10 : cy_t + 10, cx_t : cx_t + word_w] = [242, 224, 182]
            albedo[cy_t - 22 : cy_t - 12, cx_t + 4 : cx_t + word_w - 4 : 18] = [242, 224, 182]
            cx_t += word_w + int(rng_s.integers(22, 42))
        height[sy0:sy1, sx0:sx1] = 0.30
        rough[sy0:sy1, sx0:sx1] = 140.0
        emissive[sy0 + 80 : sy1 - 80, sx0 + 70 : sx1 - 70] = np.array([110.0, 78.0, 36.0], dtype=np.float32)

        # Vách kính cửa tiệm + cửa chính rộng bên dưới (py = 445 .. sz - 70)
        gx0, gx1 = x_left + 78, x_right - 78
        gy0, gy1 = 450, sz - 60
        blend_ao_rect(albedo, height, gx0, gy0, gx1, gy1, darkness=0.24, pad=18)
        paint_window_glass_and_night(
            albedo, rough, height, emissive,
            gx0, gy0, gx1, gy1,
            frame_col=(72, 48, 34),
            night_lvl=0.92 if bj != 1 else 0.78,
            curtain_seed=910 + bj * 17,
            arched=False,
            n_cols=3,
            n_rows=2,
            frame_w=16,
            mullion_w=9,
        )

    save_jpg_444(downscale_rgb(albedo), PBR_DIR / "dalat_shopfront_ground_albedo.jpg", quality=92)
    save_jpg_444(downscale_rgb(rough, is_gray=True), PBR_DIR / "dalat_shopfront_ground_rough.jpg", quality=90)
    save_jpg_444(downscale_rgb(emissive), PBR_DIR / "dalat_shopfront_ground_emissive.jpg", quality=90)
    norm_img = height_to_normal_rgb(height, strength=4.8).resize((OUT_SZ, OUT_SZ), Image.Resampling.LANCZOS)
    save_jpg_444(norm_img, PBR_DIR / "dalat_shopfront_ground_normal.jpg", quality=90)


def build_balcony_railing() -> None:
    """Sinh texture lan can sắt mỹ thuật & tay vịn gỗ/đá Đà Lạt (2.4m x 0.95m, PNG cắt alphaTest khe hở)."""
    sz = WORK_SZ
    # Kênh alpha RGBA: 0 tại khoảng trống giữa các song sắt (xuyên thấu thật!), 255 ở tay vịn, gờ đá & song sắt
    rgba = np.zeros((sz, sz, 4), dtype=np.float32)
    height = np.full((sz, sz), -0.35, dtype=np.float32)
    rough = np.full((sz, sz), 140.0, dtype=np.float32)

    # Dải tay vịn gỗ thông ấm ở đỉnh (py = 0 .. 185)
    wood_c = np.array([128.0, 82.0, 48.0, 255.0], dtype=np.float32)
    rgba[0:185, :] = wood_c
    rgba[0:38, :, :3] *= 1.12
    rgba[150:185, :, :3] *= 0.80
    height[0:185, :] = 0.42
    rough[0:185, :] = 126.0

    # Thanh ngang sắt đen trên & dưới (py = 240..305 và py = sz - 255 .. sz - 185)
    iron_c = np.array([34.0, 38.0, 44.0, 255.0], dtype=np.float32)
    for y0, y1 in ((240, 305), (sz - 255, sz - 185)):
        rgba[y0:y1, :] = iron_c
        height[y0:y1, :] = 0.25
        rough[y0:y1, :] = 96.0

    # Dải gờ sàn ban công đá sáng ở dưới cùng (py = sz - 185 .. sz)
    rgba[sz - 185 : sz, :] = np.array([204.0, 198.0, 186.0, 255.0], dtype=np.float32)
    rgba[sz - 185 : sz - 150, :, :3] *= 1.05
    height[sz - 185 : sz, :] = 0.36
    rough[sz - 185 : sz, :] = 185.0

    # 12 thanh song sắt đứng đều đặn + trụ góc dày
    for bi in range(12):
        bx = int(round((bi + 0.5) * sz / 12.0))
        bw = 36 if bi in (0, 6) else 22
        rgba[185 : sz - 185, bx - bw : bx + bw] = iron_c
        if bi in (0, 6):
            rgba[185 : sz - 185, bx - bw : bx + bw, :3] *= 1.15
        height[185 : sz - 185, bx - bw : bx + bw] = 0.30 if bi in (0, 6) else 0.24
        rough[185 : sz - 185, bx - bw : bx + bw] = 88.0

    # Xuất bản PNG kích thước 512x512 sắc nét cho alphaTest (rất nhẹ ~20 KB)
    im_rgba = Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), mode="RGBA").resize((512, 512), Image.Resampling.LANCZOS)
    im_rgba.save(PBR_DIR / "dalat_balcony_railing_albedo.png", format="PNG", optimize=True)
    save_jpg_444(downscale_rgb(rough, is_gray=True), PBR_DIR / "dalat_balcony_railing_rough.jpg", quality=90)
    norm_img = height_to_normal_rgb(height, strength=4.5).resize((512, 512), Image.Resampling.LANCZOS)
    save_jpg_444(norm_img, PBR_DIR / "dalat_balcony_railing_normal.jpg", quality=90)
    old_jpg = PBR_DIR / "dalat_balcony_railing_albedo.jpg"
    if old_jpg.exists():
        old_jpg.unlink()


def _save_railing_set(prefix: str, rgba: np.ndarray, height: np.ndarray, rough: np.ndarray, normal_strength: float = 4.6) -> None:
    """Xuất đồng bộ 1 bộ texture lan can (albedo RGBA 512x512, rough JPG, normal JPG)."""
    im_rgba = Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), mode="RGBA").resize((512, 512), Image.Resampling.LANCZOS)
    im_rgba.save(PBR_DIR / f"{prefix}_albedo.png", format="PNG", optimize=True)
    im_rough = Image.fromarray(np.clip(rough, 0, 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
    save_jpg_444(im_rough, PBR_DIR / f"{prefix}_rough.jpg", quality=90)
    norm_img = height_to_normal_rgb(height, strength=normal_strength).resize((512, 512), Image.Resampling.LANCZOS)
    save_jpg_444(norm_img, PBR_DIR / f"{prefix}_normal.jpg", quality=90)


def build_extra_balcony_railings() -> None:
    """Sinh 3 hệ texture lan can PBR bổ sung (con tiện đá cổ điển, nan gỗ thông Đà Lạt, kính cường lực khung thép)."""
    sz = WORK_SZ
    yy, xx = np.mgrid[0:sz, 0:sz]
    stone_noise = make_tileable_noise((sz, sz), [(8, 0.45), (24, 0.30), (72, 0.16)], seed=2401)
    wood_noise = make_tileable_noise((sz, sz), [(6, 0.25), (36, 0.45), (120, 0.30)], seed=2402)

    # 1. Lan can con tiện đá / xi măng giả đá cổ điển Đà Lạt (dalat_railing_balustrade_*)
    rgba = np.zeros((sz, sz, 4), dtype=np.float32)
    height = np.full((sz, sz), -0.40, dtype=np.float32)
    rough = np.full((sz, sz), 192.0, dtype=np.float32)

    cream_base = np.array([224.0, 214.0, 194.0], dtype=np.float32)
    cream_tex = np.clip(cream_base[None, None, :] + stone_noise[..., None] * 14.0, 145.0, 245.0)
    # Tay vịn mũ đá phía trên (py = 0 .. 220)
    rgba[0:220, :, :3] = cream_tex[0:220, :] * 1.04
    rgba[0:48, :, :3] *= 1.07
    rgba[178:220, :, :3] *= 0.78
    rgba[0:220, :, 3] = 255.0
    height[0:220, :] = 0.50 + stone_noise[0:220, :] * 0.05
    rough[0:220, :] = 175.0
    # Đế đá bên dưới (py = sz - 235 .. sz)
    rgba[sz - 235 : sz, :, :3] = cream_tex[sz - 235 : sz, :] * 0.94
    rgba[sz - 235 : sz - 195, :, :3] *= 1.04
    rgba[sz - 235 : sz, :, 3] = 255.0
    height[sz - 235 : sz, :] = 0.46 + stone_noise[sz - 235 : sz, :] * 0.05
    rough[sz - 235 : sz, :] = 198.0

    # 7 con tiện tiện tròn cổ điển có cổ thắt & bầu bụng + 2 trụ vuông hai bên
    centers = [int(round((i + 0.5) * sz / 8.0)) for i in range(8)]
    y_norm = np.clip((yy.astype(np.float32) - 220.0) / max(1.0, (sz - 455.0)), 0.0, 1.0)
    # Biên dạng bán kính con tiện: loe ở 2 đầu, thắt cổ ở y=0.22, phình bầu ở y=0.62
    belly = np.exp(-((y_norm - 0.62) / 0.22) ** 2) * 34.0
    collar = np.exp(-((y_norm - 0.22) / 0.10) ** 2) * 14.0
    cap_flare = np.exp(-((y_norm - 0.03) / 0.07) ** 2) * 28.0 + np.exp(-((y_norm - 0.96) / 0.08) ** 2) * 32.0
    radius_map = 28.0 + belly - collar + cap_flare

    in_body_y = (yy >= 210) & (yy <= sz - 225)
    for idx, cx in enumerate(centers):
        dx = np.abs(xx.astype(np.float32) - float(cx))
        if idx in (0, 4):
            # Trụ vuông chính nặng chắc chắn hơn
            hw = 58.0
            mask = in_body_y & (dx <= hw)
            shade = 1.04 - 0.16 * (dx / hw) ** 2
            rgba[mask, :3] = cream_tex[mask] * shade[mask, None]
            rgba[mask, 3] = 255.0
            height[mask] = 0.45 - 0.08 * (dx[mask] / hw) ** 2
            rough[mask] = 182.0
        else:
            r = radius_map
            mask = in_body_y & (dx <= r)
            rel_m = np.clip(dx[mask] / np.maximum(r[mask], 1.0), 0.0, 1.0)
            cyl_shade = 0.78 + 0.30 * np.sqrt(np.maximum(0.0, 1.0 - rel_m * rel_m))
            rgba[mask, :3] = cream_tex[mask] * cyl_shade[:, None]
            rgba[mask, 3] = 255.0
            height[mask] = 0.42 * np.sqrt(np.maximum(0.0, 1.0 - rel_m * rel_m))
            rough[mask] = 178.0

    _save_railing_set("dalat_railing_balustrade", rgba, height, rough, normal_strength=4.8)

    # 2. Lan can nan gỗ thông Đà Lạt ấm áp & khung sắt đen (dalat_railing_wood_slat_*)
    rgba = np.zeros((sz, sz, 4), dtype=np.float32)
    height = np.full((sz, sz), -0.35, dtype=np.float32)
    rough = np.full((sz, sz), 145.0, dtype=np.float32)

    pine_base = np.array([154.0, 96.0, 52.0], dtype=np.float32)
    # Vân gỗ sọc dọc/ngang nhẹ
    grain = np.sin(xx.astype(np.float32) * 0.08 + wood_noise * 3.5) * 9.0 + wood_noise * 12.0
    pine_tex = np.clip(pine_base[None, None, :] + grain[..., None] * np.array([1.1, 0.85, 0.55]), 75.0, 215.0)
    iron_dark = np.array([38.0, 42.0, 48.0], dtype=np.float32)

    # Tay vịn trên bằng gỗ thông dày & bo cạnh (py = 0 .. 190)
    rgba[0:190, :, :3] = pine_tex[0:190, :] * 1.05
    rgba[0:36, :, :3] *= 1.12
    rgba[155:190, :, :3] *= 0.78
    rgba[0:190, :, 3] = 255.0
    height[0:190, :] = 0.45
    rough[0:190, :] = 122.0

    # Khung sắt hộp dưới đáy (py = sz - 195 .. sz) và thanh giữ trên/dưới
    for y0, y1 in ((220, 265), (sz - 250, sz - 205), (sz - 195, sz)):
        rgba[y0:y1, :, :3] = iron_dark if y1 < sz - 10 else np.array([182.0, 176.0, 166.0], dtype=np.float32)
        rgba[y0:y1, :, 3] = 255.0
        height[y0:y1, :] = 0.30
        rough[y0:y1, :] = 110.0 if y1 < sz - 10 else 186.0

    # 14 nan gỗ đứng đều (rộng 84 px, khe hở ~62 px để xuyên sáng đẹp từ xa)
    for si in range(14):
        sx = int(round((si + 0.5) * sz / 14.0))
        if si in (0, 7):
            # Trụ thép hộp đứng hai đầu & giữa
            rgba[190 : sz - 195, sx - 36 : sx + 36, :3] = iron_dark * 1.12
            rgba[190 : sz - 195, sx - 36 : sx + 36, 3] = 255.0
            height[190 : sz - 195, sx - 36 : sx + 36] = 0.36
            rough[190 : sz - 195, sx - 36 : sx + 36] = 95.0
        else:
            hw = 42
            rgba[250 : sz - 240, sx - hw : sx + hw, :3] = pine_tex[250 : sz - 240, sx - hw : sx + hw]
            rgba[250 : sz - 240, sx - hw : sx - hw + 10, :3] *= 0.85
            rgba[250 : sz - 240, sx + hw - 10 : sx + hw, :3] *= 0.85
            rgba[250 : sz - 240, sx - hw : sx + hw, 3] = 255.0
            height[250 : sz - 240, sx - hw : sx + hw] = 0.38
            rough[250 : sz - 240, sx - hw : sx + hw] = 132.0

    _save_railing_set("dalat_railing_wood_slat", rgba, height, rough, normal_strength=4.4)

    # 3. Lan can kính cường lực khung thép inox hiện đại (dalat_railing_glass_steel_*)
    rgba = np.zeros((sz, sz, 4), dtype=np.float32)
    height = np.full((sz, sz), 0.15, dtype=np.float32)
    rough = np.full((sz, sz), 48.0, dtype=np.float32)

    steel = np.array([178.0, 186.0, 194.0], dtype=np.float32)
    dark_steel = np.array([58.0, 64.0, 72.0], dtype=np.float32)
    # Tay vịn inox sáng mảnh (py = 0 .. 145) + khe hở thoáng bên dưới (145 .. 265)
    rgba[0:145, :, :3] = steel
    rgba[0:32, :, :3] *= 1.15
    rgba[110:145, :, :3] *= 0.72
    rgba[0:145, :, 3] = 255.0
    height[0:145, :] = 0.48
    rough[0:145, :] = 58.0

    # Trụ thép đứng & 4 bát kẹp kính (tại 3 vị trí x)
    post_xs = (110, sz // 2, sz - 110)
    for px in post_xs:
        rgba[145 : sz - 140, px - 28 : px + 28, :3] = dark_steel
        rgba[145 : sz - 140, px - 10 : px + 10, :3] = steel * 0.92
        rgba[145 : sz - 140, px - 28 : px + 28, 3] = 255.0
        height[145 : sz - 140, px - 28 : px + 28] = 0.42
        rough[145 : sz - 140, px - 28 : px + 28] = 68.0
        # 2 kẹp kính inox mỗi trụ
        for cy in (420, sz - 410):
            rgba[cy - 34 : cy + 34, px - 64 : px + 64, :3] = steel
            rgba[cy - 34 : cy + 34, px - 64 : px + 64, 3] = 255.0
            height[cy - 34 : cy + 34, px - 64 : px + 64] = 0.46
            rough[cy - 34 : cy + 34, px - 64 : px + 64] = 52.0

    # Gờ chân sàn bê tông/đá xám dưới cùng (py = sz - 155 .. sz)
    rgba[sz - 155 : sz, :, :3] = np.array([186.0, 184.0, 178.0], dtype=np.float32)
    rgba[sz - 155 : sz, :, 3] = 255.0
    height[sz - 155 : sz, :] = 0.36
    rough[sz - 155 : sz, :] = 175.0

    # Tấm kính cường lực màu xanh ngọc phản quang (py = 265 .. sz - 210):
    # Dùng khung viền kính phản sáng + dải phản xạ bầu trời chéo (alpha=255) và lưới điểm thoáng (alpha=0) giúp nhìn xuyên thấu với alphaTest=0.45
    glass_region = (yy >= 265) & (yy <= sz - 210)
    border_glass = glass_region & ((yy <= 295) | (yy >= sz - 240))
    diag = ((xx.astype(np.float32) * 0.72 + yy.astype(np.float32) * 1.15) % 420.0)
    glint_band = glass_region & ((diag < 78.0) | ((diag > 125.0) & (diag < 155.0)))
    # Dải gân kính kẻ ngang mảnh + chấm micro-dither cách 4px giữ ánh xanh ngọc nhưng vẫn lộ rõ cửa sau kính
    dither_dot = glass_region & ((xx % 4 == 0) & (yy % 4 == 0))
    glass_opaque = border_glass | glint_band | dither_dot
    # Loại phần bị trụ đè
    post_mask = np.zeros((sz, sz), dtype=bool)
    for px in post_xs:
        post_mask |= (np.abs(xx - px) <= 32)
    glass_draw = glass_opaque & (~post_mask)
    glass_col = np.array([154.0, 204.0, 218.0], dtype=np.float32)
    rgba[glass_draw, :3] = glass_col
    rgba[glint_band & (~post_mask), :3] = np.array([196.0, 230.0, 240.0], dtype=np.float32)
    rgba[glass_draw, 3] = 255.0
    height[glass_draw] = 0.24
    rough[glass_draw] = 34.0

    _save_railing_set("dalat_railing_glass_steel", rgba, height, rough, normal_strength=3.6)


def main() -> int:
    PBR_DIR.mkdir(parents=True, exist_ok=True)
    for var in ("cream", "ochre", "modern", "brick", "rose", "chalet"):
        build_facade_3x3(var)
        print(f"[PBR] Sinh xong mặt đứng {var}", flush=True)
    build_shopfront_ground()
    print("[PBR] Sinh xong dalat_shopfront_ground_*", flush=True)
    build_balcony_railing()
    print("[PBR] Sinh xong dalat_balcony_railing_*", flush=True)
    build_extra_balcony_railings()
    print("[PBR] Sinh xong 3 hệ lan can PBR bổ sung (balustrade, wood_slat, glass_steel)", flush=True)
    created = sorted(PBR_DIR.glob("dalat_*"))
    tot_kb = sum(f.stat().st_size for f in created) / 1024.0
    print(f"[DONE] Đã xuất {len(created)} tệp PBR mặt đứng & lan can Đà Lạt ({tot_kb:.1f} KB).", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
