#!/usr/bin/env python3
"""
fix_waterfalls_color_and_boxes_v25.py — Chỉnh màu đá rêu Thác Cam Ly & Datanla và loại bỏ hộp 12-tam-giác trùng lặp
"""

from __future__ import annotations

import pathlib
import sys

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import glb_toolkit

ROOT = SCRIPTS_DIR.parent


def update_cliff_materials(rel_path: str, updates: dict[str, dict[str, object]]) -> None:
    p = ROOT / rel_path
    g, bin_data = glb_toolkit.read_glb_raw(p)
    changed = 0
    for mat in g.get("materials", []):
        name = mat.get("name", "")
        if name in updates:
            pbr = mat.setdefault("pbrMetallicRoughness", {})
            for k, v in updates[name].items():
                pbr[k] = v
            changed += 1
    glb_toolkit.write_glb_raw(p, g, bin_data)
    stats = glb_toolkit.validate_glb_file(p)
    print(f"[CLIFF] {rel_path}: updated_mats={changed}, tris={stats.get('triangles')}, bytes={stats.get('size_bytes')}")


def trim_water_box_nodes(rel_path: str, keep_count: int = 4) -> None:
    p = ROOT / rel_path
    g, bin_data = glb_toolkit.read_glb_raw(p)
    orig_nodes = len(g.get("nodes", []))
    orig_meshes = len(g.get("meshes", []))
    nodes = g.get("nodes", [])[:keep_count]
    meshes = g.get("meshes", [])[:keep_count]
    for i, nd in enumerate(nodes):
        if nd.get("mesh") != i or nd.get("children"):
            raise RuntimeError(f"Unexpected node layout in {rel_path} at {i}: {nd}")
    g["nodes"] = nodes
    g["meshes"] = meshes
    for sc in g.get("scenes", []):
        sc["nodes"] = list(range(keep_count))
    glb_toolkit.write_glb_raw(p, g, bin_data)
    stats = glb_toolkit.validate_glb_file(p)
    print(
        f"[WATER] {rel_path}: nodes {orig_nodes}->{len(nodes)}, meshes {orig_meshes}->{len(meshes)}, tris={stats.get('triangles')}, bytes={stats.get('size_bytes')}"
    )


def main() -> int:
    update_cliff_materials(
        "assets/natural_wonders_pbr/cliff_thac_cam_ly_heritage_gorge.glb",
        {
            "Mat_CamLy_Granite_Cliff_PBR": {
                "baseColorFactor": [0.10, 0.11, 0.095, 1.0],
                "roughnessFactor": 0.88,
            },
            "Mat_CamLy_Mossy_Rock_PBR": {
                "baseColorFactor": [0.065, 0.095, 0.055, 1.0],
                "roughnessFactor": 0.90,
            },
            "Mat_DaLat_Green_Split_Stone_PBR": {
                "baseColorFactor": [0.09, 0.11, 0.085, 1.0],
                "roughnessFactor": 0.85,
            },
        },
    )
    update_cliff_materials(
        "assets/natural_wonders_pbr/cliff_thac_datanla_alpine_coaster.glb",
        {
            "Mat_Datanla_Columnar_Basalt_PBR": {
                "baseColorFactor": [0.06, 0.075, 0.062, 1.0],
                "roughnessFactor": 0.88,
            },
        },
    )
    trim_water_box_nodes("assets/water_bodies/water_thac_cam_ly_phuong_5.glb", keep_count=4)
    trim_water_box_nodes("assets/water_bodies/water_thac_datanla.glb", keep_count=4)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
