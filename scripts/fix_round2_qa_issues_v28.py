#!/usr/bin/env python3
"""
fix_round2_qa_issues_v28.py — Sửa dứt điểm các lỗi QA từ vòng duyệt mắt Contact Sheet v2.8:
(a) ultra_lm_43_thap_vien_thong_buu_dien_dalat.glb: tách mái tòa nhà 4 tầng ra khỏi vật liệu sọc đỏ-trắng
    của tháp ăng-ten -> dùng mái đá slate xám cao nguyên, tường kem hài hòa, làm dịu nền sân gạch.
(c) tc_02_cap_treo_doi_robin_truc_lam.glb: bổ sung tường kè đá granite & trụ đỡ kéo sâu xuống -6.5m
    ngay dưới phần sàn/mái ga cáp treo nhô ra bên mép dốc để bám khít sườn đồi.
(d) Rút gọn name_vi của 32 Hero mới trong hero_landmarks_manifest.json (<= 32 ký tự) để nhãn 3D không bị cắt '...'.
"""

from __future__ import annotations

import json
import pathlib
import sys
from typing import Any

import numpy as np
import trimesh
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit  # noqa: E402
import sync_curated_heroes_v28 as v28  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "assets"
HERO_MANIFEST = ASSETS_DIR / "hero_landmarks_ultra" / "hero_landmarks_manifest.json"
TC_MANIFEST = ASSETS_DIR / "tourism_complexes" / "tourism_complexes_manifest.json"
P43 = ASSETS_DIR / "hero_landmarks_ultra" / "ultra_lm_43_thap_vien_thong_buu_dien_dalat.glb"
PTC02 = ASSETS_DIR / "tourism_complexes" / "tc_02_cap_treo_doi_robin_truc_lam.glb"

# Bảng tên rút gọn <= 32 ký tự cho toàn bộ 32 Hero mới đồng bộ trong v2.8
SHORT_NAMES_32: dict[str, str] = {
    "ultra_lm_52_cong_vien_tuong_dai_yersin_bo_ho_xuan_huong": "Công viên Yersin",
    "ultra_lm_43_thap_vien_thong_buu_dien_dalat": "Tháp Viễn thông Trần Phú",
    "ultra_lm_47_nha_thieu_nhi_lam_dong_khan_dai_trang": "Nhà Thiếu Nhi Lâm Đồng",
    "ultra_lm_45_trung_tam_hanh_chinh_tinh_lam_dong": "TT Hành chính Lâm Đồng",
    "ultra_lm_41_vien_nghien_cuu_hat_nhan_dalat": "Viện Nghiên cứu Hạt nhân",
    "ultra_lm_98_toa_giam_muc_giao_phan_dalat_nguyen_thai_hoc": "Tòa Giám mục Đà Lạt",
    "ultra_lm_190_tu_vien_hoi_dong_men_thanh_gia_tran_quoc_toan_dalat": "Tu viện Mến Thánh Giá",
    "ultra_lm_75_chua_tam_an_bao_thap_vang_dinh_tien_hoang": "Chùa Tâm Ấn",
    "ultra_lm_82_nha_tho_hoc_vien_don_bosco_bui_thi_xuan_dalat": "Học viện Don Bosco",
    "ultra_lm_128_kings_hotel_dalat_bui_thi_xuan_phuong_2": "KS Kings Hotel Đà Lạt",
    "ultra_lm_136_iris_dalat_hotel_phan_nhu_thach_phuong_1": "KS Iris Dalat Hotel",
    "ultra_lm_108_muong_thanh_holiday_dalat_hotel_phan_boi_chau": "KS Mường Thanh Holiday",
    "ultra_lm_160_ttc_hotel_golf_3_nguyen_thi_minh_khai_dalat": "KS TTC Hotel Đà Lạt",
    "ultra_lm_148_khach_san_rum_vang_ii_le_dai_hanh_phuong_3_dalat": "KS Rùm Vàng II",
    "ultra_lm_99_chua_tu_thuyen_co_loa_phuong_2_dalat": "Chùa Từ Thuyền",
    "ultra_lm_69_truong_thpt_bui_thi_xuan_1952_dalat": "THPT Bùi Thị Xuân",
    "ultra_lm_73_truong_thpt_chuyen_thang_long_tran_phu": "THPT Chuyên Thăng Long",
    "ultra_lm_120_hotel_colline_phan_boi_chau_dalat": "Hôtel Colline Đà Lạt",
    "ultra_lm_102_nha_tho_tin_lanh_da_lat_nguyen_van_troi": "Nhà thờ Tin Lành Đà Lạt",
    "ultra_lm_85_truong_thcs_thpt_tay_son_nha_chung_dalat": "THCS & THPT Tây Sơn",
    "ultra_lm_105_truong_tieu_hoc_doan_thi_diem_nam_ky_khoi_nghia_dalat": "Tiểu học Đoàn Thị Điểm",
    "ultra_lm_117_truong_tieu_hoc_phan_nhu_thach_quang_trung_dalat": "Tiểu học Phan Như Thạch",
    "ultra_lm_132_saigon_dalat_hotel_hoang_van_thu_ba_thang_hai": "KS Sài Gòn – Đà Lạt",
    "ultra_lm_96_saphir_dalat_hotel_french_castle_phan_nhu_thach": "KS Saphir Dalat",
    "ultra_lm_156_sandals_flora_hotel_nguyen_thi_minh_khai_dalat": "KS Sandals Flora",
    "ultra_lm_180_sandals_lily_hotel_tang_bat_ho_phuong_1_dalat": "KS Sandals Lily",
    "ultra_lm_174_tu_vien_dong_thanh_phaolo_thanh_chartres_tran_phu_dalat": "Tu viện Thánh Phaolô",
    "ultra_lm_164_marigold_hotel_dalat_bui_thi_xuan_phuong_2": "KS Marigold Đà Lạt",
    "ultra_lm_116_merperle_dalat_hotel_hung_vuong_phuong_10": "KS MerPerle Dalat",
    "ultra_lm_152_la_sapinette_hotel_phan_chu_trinh_phuong_9_dalat": "KS La Sapinette",
    "ultra_lm_77_truong_thpt_tran_phu_tran_quy_cap_dalat": "THPT Trần Phú",
    "ultra_lm_81_truong_thcs_quang_trung_nha_chung_dalat": "THCS Quang Trung",
}


def fix_ultra_lm_43() -> dict[str, Any]:
    """Tách mái tòa nhà Bưu điện ra khỏi vật liệu sọc đỏ-trắng tháp ăng-ten, chuyển sang mái slate xám."""
    g, b = glb_toolkit.read_glb_raw(P43)
    mats = [dict(mt) for mt in g.get("materials", [])]
    imgs = g.get("images", [])
    bvs = g.get("bufferViews", [])
    img_bytes = []
    for im in imgs:
        bv = bvs[im["bufferView"]]
        img_bytes.append((b[int(bv.get("byteOffset", 0)) : int(bv.get("byteOffset", 0)) + int(bv.get("byteLength", 0))], im.get("mimeType", "image/jpeg")))

    # Làm dịu sắc tường & nền sân gạch cho hài hòa
    if len(mats) >= 4:
        mats[0]["pbrMetallicRoughness"]["baseColorFactor"] = [0.88, 0.85, 0.78, 1.0]
        mats[0]["pbrMetallicRoughness"]["roughnessFactor"] = 0.82
        mats[3]["pbrMetallicRoughness"]["baseColorFactor"] = [0.68, 0.67, 0.65, 1.0]
        mats[3]["pbrMetallicRoughness"]["roughnessFactor"] = 0.88

    slate_mat_idx = len(mats)
    mats.append({
        "name": "vnpt_post_office_slate_roof",
        "pbrMetallicRoughness": {
            "baseColorFactor": [0.24, 0.27, 0.31, 1.0],
            "roughnessFactor": 0.76,
            "metallicFactor": 0.08,
        },
    })

    mesh0 = g["meshes"][0]
    new_prims_data: list[dict[str, Any]] = []
    for pi, pr in enumerate(mesh0["primitives"]):
        attrs = pr["attributes"]
        pos = v28._read_attr(g, b, attrs["POSITION"], "<f4", 3)
        nrm = v28._read_attr(g, b, attrs["NORMAL"], "<f4", 3)
        uv = v28._read_attr(g, b, attrs["TEXCOORD_0"], "<f4", 2)
        idx = v28._read_indices(g, b, pr["indices"]).reshape(-1, 3)
        mat_i = int(pr.get("material", 0))

        if pi == 1:
            # Tách tam giác không thuộc cột tháp ăng-ten (x < 3.0 và y > 5.0 -> mái tòa nhà Bưu điện)
            tri_c = pos[idx].mean(axis=1)
            is_building_roof = (tri_c[:, 0] < 3.0) & (tri_c[:, 1] > 5.0)
            is_tower = ~is_building_roof
            for mask, m_target in ((is_tower, mat_i), (is_building_roof, slate_mat_idx)):
                sub_f = idx[mask]
                if len(sub_f) == 0:
                    continue
                uv_s = uv.copy()
                if m_target == slate_mat_idx:
                    uv_s = v28._compute_triplanar_uv(pos, nrm, uv_scale_m=2.8)
                uniq_v, inv_f = np.unique(sub_f.reshape(-1), return_inverse=True)
                new_prims_data.append({
                    "pos": pos[uniq_v],
                    "norm": nrm[uniq_v],
                    "uv": uv_s[uniq_v],
                    "idx": inv_f.astype(np.uint32),
                    "mat": m_target,
                })
        else:
            new_prims_data.append({
                "pos": pos,
                "norm": nrm,
                "uv": uv,
                "idx": idx.reshape(-1).astype(np.uint32),
                "mat": mat_i,
            })

    # Đóng gói lại GLB giữ nguyên cấu trúc 1 mesh đa primitive + images/textures
    new_bin = bytearray()
    out_bvs: list[dict[str, Any]] = []
    out_accs: list[dict[str, Any]] = []
    out_imgs: list[dict[str, Any]] = []
    out_texs: list[dict[str, Any]] = []

    def _pad4() -> None:
        while len(new_bin) % 4 != 0:
            new_bin.append(0)

    for im_b, mime in img_bytes:
        _pad4()
        off = len(new_bin)
        new_bin.extend(im_b)
        bv_i = len(out_bvs)
        out_bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(im_b)})
        im_i = len(out_imgs)
        out_imgs.append({"bufferView": bv_i, "mimeType": mime})
        out_texs.append({"source": im_i})

    def _add_buf(arr: np.ndarray, target: int, acc_type: str, comp_type: int, with_bounds: bool = False) -> int:
        _pad4()
        off = len(new_bin)
        raw = np.ascontiguousarray(arr).tobytes()
        new_bin.extend(raw)
        bv_i = len(out_bvs)
        out_bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw), "target": target})
        acc: dict[str, Any] = {
            "bufferView": bv_i,
            "byteOffset": 0,
            "componentType": comp_type,
            "count": int(len(arr)),
            "type": acc_type,
        }
        if with_bounds and len(arr) > 0:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        out_accs.append(acc)
        return len(out_accs) - 1

    out_prims = []
    for pdata in new_prims_data:
        p_i = _add_buf(pdata["pos"].astype("<f4"), 34962, "VEC3", 5126, with_bounds=True)
        n_i = _add_buf(pdata["norm"].astype("<f4"), 34962, "VEC3", 5126)
        u_i = _add_buf(pdata["uv"].astype("<f4"), 34962, "VEC2", 5126)
        i_i = _add_buf(pdata["idx"].astype("<u4"), 34963, "SCALAR", 5125)
        out_prims.append({
            "attributes": {"POSITION": p_i, "NORMAL": n_i, "TEXCOORD_0": u_i},
            "indices": i_i,
            "material": pdata["mat"],
        })

    g_out: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "Dalat3D-VNPT-v2.8"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "vnpt_tower_post_office", "mesh": 0}],
        "meshes": [{"name": "vnpt_tower_post_office", "primitives": out_prims}],
        "materials": mats,
        "buffers": [{"byteLength": len(new_bin)}],
        "bufferViews": out_bvs,
        "accessors": out_accs,
    }
    if out_imgs:
        g_out["images"] = out_imgs
        g_out["textures"] = out_texs
    glb_toolkit.write_glb_raw(P43, g_out, bytes(new_bin))
    st = glb_toolkit.validate_glb_file(P43)
    return {"file": P43.name, "prims": len(out_prims), "roof_split_tris": int(len(new_prims_data[2]["idx"]) // 3) if len(new_prims_data) > 2 else 0, "stats": st}


def _make_retaining_box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float, uv_scale: float = 2.6) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    box = trimesh.creation.box(bounds=[[x0, y0, z0], [x1, y1, z1]])
    v = np.asarray(box.vertices, dtype=np.float64)
    f = np.asarray(box.faces, dtype=np.int64)
    fn = np.asarray(box.face_normals, dtype=np.float64)
    tri_v = f.reshape(-1)
    pos = v[tri_v].astype(np.float32)
    nrm = np.repeat(fn, 3, axis=0).astype(np.float32)
    uv = v28._compute_triplanar_uv(pos, nrm, uv_scale_m=uv_scale)
    idx = np.arange(len(pos), dtype=np.uint32)
    return pos, nrm, uv, idx


def fix_tc02_retaining_skirt() -> dict[str, Any]:
    """Bổ sung chân tường kè đá / bệ trụ kéo sâu xuống -6.5m dưới sàn & mái ga Đồi Robin nhô ra mép dốc."""
    import fix_hxh_robin_samten_v28 as f28

    g, b = glb_toolkit.read_glb_raw(PTC02)
    mats = g.get("materials", [])
    items = []
    for m in g.get("meshes", []):
        mname = m.get("name", "")
        if mname == "Robin_Hillside_Deep_Retaining_Wall":
            continue
        pr = m["primitives"][0]
        mat_obj = dict(mats[pr.get("material", 0)])
        pos = v28._read_attr(g, b, pr["attributes"]["POSITION"], "<f4", 3)
        nrm = v28._read_attr(g, b, pr["attributes"]["NORMAL"], "<f4", 3)
        uv = v28._read_attr(g, b, pr["attributes"]["TEXCOORD_0"], "<f4", 2)
        idx = v28._read_indices(g, b, pr["indices"])
        # Nếu là Split_Granite_Skirt cũ, kéo các đỉnh đáy xuống -6.5m
        if "split_granite_skirt" in mname.lower():
            low_m = pos[:, 1] <= -3.2
            if np.any(low_m):
                pos = pos.copy()
                pos[low_m, 1] = -6.5
        items.append((mname, pos, nrm, uv, idx, mat_obj))

    # Tạo tường kè đá & hệ trụ chống kéo sâu -6.5m ôm khít dưới sàn vươn (-24..24, -26..26)
    parts = [
        _make_retaining_box(-23.5, 23.5, -6.5, 0.35, -25.5, 25.5),
        # 4 trụ kè góc phía sườn dốc hỗ trợ mái/sàn nhô ra ngoài
        _make_retaining_box(-33.5, -22.5, -6.5, 0.5, -24.0, 22.0),
        _make_retaining_box(22.5, 33.0, -6.5, 0.5, -24.0, 22.0),
    ]
    all_p = np.vstack([p[0] for p in parts])
    all_n = np.vstack([p[1] for p in parts])
    all_u = np.vstack([p[2] for p in parts])
    all_i = []
    off = 0
    for p in parts:
        all_i.append(p[3] + off)
        off += len(p[0])
    items.append((
        "Robin_Hillside_Deep_Retaining_Wall",
        all_p, all_n, all_u, np.concatenate(all_i),
        {
            "name": "Robin_Hillside_Deep_Retaining_Wall",
            "pbrMetallicRoughness": {"baseColorFactor": [0.24, 0.25, 0.27, 1.0], "roughnessFactor": 0.90, "metallicFactor": 0.04},
        },
    ))

    st = f28._pack_simple_meshes(PTC02, items, generator="Dalat3D-RobinRetaining-v2.8")
    if TC_MANIFEST.exists():
        tcd = json.loads(TC_MANIFEST.read_text(encoding="utf-8"))
        for c in tcd.get("complexes", []):
            if c.get("id") == "tc_02_cap_treo_doi_robin_truc_lam":
                c["sha256"] = st["sha256"]
                c["size_bytes"] = st["size_bytes"]
                c["triangles"] = st["triangles"]
                c["foundation_skirt_m"] = -6.5
                c["bbox_min_m"] = st["bbox_min_m"]
                c["bbox_max_m"] = st["bbox_max_m"]
        TC_MANIFEST.write_text(json.dumps(tcd, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"file": PTC02.name, "stats": st}


def shorten_32_hero_names() -> dict[str, Any]:
    doc = json.loads(HERO_MANIFEST.read_text(encoding="utf-8"))
    updated = 0
    for e in doc.get("landmarks_ultra", []):
        eid = e.get("id", "")
        if eid in SHORT_NAMES_32:
            short_n = SHORT_NAMES_32[eid]
            assert len(short_n) <= 34, f"Tên vượt 34 ký tự: {short_n}"
            e["name_vi"] = short_n
            if "name" in e:
                e["name"] = short_n
            updated += 1
        elif eid == "ultra_lm_43_thap_vien_thong_buu_dien_dalat":
            pass
        if eid == "ultra_lm_43_thap_vien_thong_buu_dien_dalat":
            st43 = glb_toolkit.validate_glb_file(P43)
            e["sha256"] = st43["sha256"]
            e["size_bytes"] = st43["size_bytes"]
            e["triangles"] = st43["triangles"]
            e["vertices"] = st43["vertices"]
    HERO_MANIFEST.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"updated_short_names": updated}


def main() -> int:
    r_43 = fix_ultra_lm_43()
    r_tc = fix_tc02_retaining_skirt()
    r_nm = shorten_32_hero_names()
    print(json.dumps({"ultra_lm_43": r_43, "tc_02": r_tc, "hero_names": r_nm}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
