"""
_blender_decimate_foliage.py — Script chạy trong Blender 5.3 Headless để tối ưu siêu nhẹ
phần thân cành (_Bark_PBR) của 14 mô hình cây trong foliage_pbr_ultra, bảo toàn 100%
tán lá AlphaMask UV và vật liệu PBR gốc.
"""
import json
import os
import pathlib
import sys

import bpy
import bmesh


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def decimate_bark_in_glb(src_glb: str, dst_glb: str, target_bark_tris: int):
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=src_glb)

    mesh_objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for obj in mesh_objs:
        mats = list(obj.data.materials)
        if not mats:
            continue
        bark_indices = {i for i, m in enumerate(mats) if m and "bark" in m.name.lower()}
        if not bark_indices:
            bark_indices = {0}

        # Chọn các mặt thuộc vật liệu bark để tách thành object riêng -> decimate độc lập
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bm = bmesh.from_edit_mesh(obj.data)
        cur_bark_tris = sum(1 for f in bm.faces if f.material_index in bark_indices)
        if cur_bark_tris <= target_bark_tris:
            bpy.ops.object.mode_set(mode="OBJECT")
            continue

        bpy.ops.mesh.select_all(action="DESELECT")
        for f in bm.faces:
            f.select = f.material_index in bark_indices
        bmesh.update_edit_mesh(obj.data)
        bpy.ops.mesh.separate(type="SELECTED")
        bpy.ops.object.mode_set(mode="OBJECT")

        # Tách ra thành obj mới đang được chọn
        bark_objs = [o for o in bpy.context.selected_objects if o != obj and o.type == "MESH"]
        for bo in bark_objs:
            # Xóa material slot thừa trên bark_obj
            bpy.context.view_layer.objects.active = bo
            ratio = max(0.04, min(0.95, float(target_bark_tris) / max(cur_bark_tris, 1)))
            mod = bo.modifiers.new(name="DecimateBark", type="DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = ratio
            mod.use_collapse_triangulate = True
            bpy.ops.object.modifier_apply(modifier=mod.name)

        # Gộp lại về obj gốc
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        for bo in bark_objs:
            bo.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.join()

    # Bảo toàn tên mesh & xuất GLB chuẩn glTF 2.0
    bpy.ops.export_scene.gltf(
        filepath=dst_glb,
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
    )


def main():
    argv = sys.argv
    if "--" not in argv:
        raise RuntimeError("Thiếu tham số JSON job sau `--`")
    cfg_path = pathlib.Path(argv[argv.index("--") + 1])
    jobs = json.loads(cfg_path.read_text(encoding="utf-8"))
    for j in jobs:
        decimate_bark_in_glb(j["src"], j["dst"], int(j["target_bark_tris"]))
        print(f"[BLENDER DECIMATE OK] {pathlib.Path(j['dst']).name}", flush=True)


if __name__ == "__main__":
    main()
