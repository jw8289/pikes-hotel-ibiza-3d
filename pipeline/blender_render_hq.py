#!/usr/bin/env python3
"""
Headless Blender HQ renderer for Pikes Hotel Ibiza (.glb -> Cycles stills + .blend).

Usage (via Blender CLI):
    blender --background --python pipeline/blender_render_hq.py -- \
        --input web/pikes_hotel_ibiza.glb \
        --output-dir exports/blender_hq \
        --width 1280 --height 720 --samples 32 \
        --save-blend

Design guarantees:
  - Strictly offline / local inputs: never fetches private footage or pushes assets.
  - Pure-Python arg parsing, bounding-box framing math, and manifest generation
    so unit tests run without requiring bpy.
  - Uses Blender Cycles CPU with Nishita Balearic golden-hour sky & AgX/Filmic
    color management (falls back cleanly across Blender 3.x / 4.x).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any


DEFAULT_VIEWS: list[dict[str, Any]] = [
    {"name": "estate_hero", "az_deg": 38.0, "el_deg": 28.0, "dist_mult": 1.45},
    {"name": "pool_overview", "az_deg": 122.0, "el_deg": 24.0, "dist_mult": 1.15},
    {"name": "top_plan", "az_deg": 0.0, "el_deg": 86.0, "dist_mult": 1.65},
]


def extract_blender_args(argv: list[str]) -> list[str]:
    """Return CLI args after `--` when invoked via Blender, else argv[1:]."""
    if "--" in argv:
        return argv[argv.index("--") + 1 :]
    return argv[1:]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render HQ Cycles stills and optional .blend from a .glb model."
    )
    parser.add_argument("--input", required=True, help="Path to input .glb file.")
    parser.add_argument(
        "--output-dir", default="exports/blender_hq", help="Directory for renders and manifest."
    )
    parser.add_argument("--width", type=int, default=1280, help="Output image width (px).")
    parser.add_argument("--height", type=int, default=720, help="Output image height (px).")
    parser.add_argument("--samples", type=int, default=32, help="Cycles CPU sample count.")
    parser.add_argument(
        "--turntable-frames",
        type=int,
        default=0,
        help="Optional number of turntable frames around the estate (0 disables).",
    )
    parser.add_argument(
        "--save-blend",
        action="store_true",
        help="Save editable scene.blend alongside rendered PNGs.",
    )
    return parser.parse_args(argv)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_camera_pose(
    bbox_min: tuple[float, float, float],
    bbox_max: tuple[float, float, float],
    az_deg: float,
    el_deg: float,
    dist_mult: float = 1.45,
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Compute Blender Z-up camera location and look-at target from scene bounds."""
    cx = 0.5 * (bbox_min[0] + bbox_max[0])
    cy = 0.5 * (bbox_min[1] + bbox_max[1])
    cz = 0.5 * (bbox_min[2] + bbox_max[2])
    span = max(
        bbox_max[0] - bbox_min[0],
        bbox_max[1] - bbox_min[1],
        bbox_max[2] - bbox_min[2],
        1.0,
    )
    dist = span * max(0.5, float(dist_mult))
    az = math.radians(az_deg)
    el = math.radians(max(2.0, min(89.0, el_deg)))
    cam_x = cx + dist * math.cos(el) * math.cos(az)
    cam_y = cy + dist * math.cos(el) * math.sin(az)
    cam_z = cz + dist * math.sin(el)
    return (cam_x, cam_y, cam_z), (cx, cy, cz)


def build_render_manifest(
    *,
    input_path: Path,
    input_sha256: str,
    width: int,
    height: int,
    samples: int,
    object_count: int,
    rendered_files: list[str],
    saved_blend: str | None,
    blender_version: str,
) -> dict[str, Any]:
    return {
        "pipeline": "pikes-blender-hq-cpu",
        "model_classification": "architectural_reference_not_photogrammetry",
        "input_file": input_path.name,
        "input_sha256": input_sha256,
        "blender_version": blender_version,
        "engine": "CYCLES_CPU",
        "resolution": f"{width}x{height}",
        "samples": samples,
        "object_count": object_count,
        "rendered_files": rendered_files,
        "saved_blend": saved_blend,
    }


def _run_in_blender(args: argparse.Namespace) -> None:
    import bpy  # type: ignore
    from mathutils import Vector  # type: ignore

    input_path = Path(args.input).resolve()
    if not input_path.is_file():
        raise FileNotFoundError(f"Input .glb not found: {input_path}")
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Clear default scene
    bpy.ops.wm.read_factory_settings(use_empty=True)

    # Import GLB
    bpy.ops.import_scene.gltf(filepath=str(input_path))
    mesh_objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not mesh_objs:
        raise RuntimeError(f"No mesh objects found after importing {input_path}")

    # Compute world-space bounding box across all mesh objects
    corners: list[Vector] = []
    for obj in mesh_objs:
        for c in obj.bound_box:
            corners.append(obj.matrix_world @ Vector(c))
    bbox_min = (
        min(c.x for c in corners),
        min(c.y for c in corners),
        min(c.z for c in corners),
    )
    bbox_max = (
        max(c.x for c in corners),
        max(c.y for c in corners),
        max(c.z for c in corners),
    )

    # World: Balearic golden-hour Nishita sky
    scene = bpy.context.scene
    world = bpy.data.worlds.new("Ibiza_Sky")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out_node = nt.nodes.new("ShaderNodeOutputWorld")
    bg_node = nt.nodes.new("ShaderNodeBackground")
    bg_node.inputs["Strength"].default_value = 0.55
    sky_node = nt.nodes.new("ShaderNodeTexSky")
    valid_sky_types = {e.identifier for e in sky_node.bl_rna.properties["sky_type"].enum_items}
    for candidate in ("NISHITA", "MULTIPLE_SCATTERING", "SINGLE_SCATTERING", "PREETHAM"):
        if candidate in valid_sky_types:
            sky_node.sky_type = candidate
            break
    sky_node.sun_disc = True
    sky_node.sun_elevation = math.radians(32.0)
    sky_node.sun_rotation = math.radians(142.0)
    if "Altitude" in sky_node.inputs:
        sky_node.inputs["Altitude"].default_value = 60.0
    nt.links.new(sky_node.outputs["Color"], bg_node.inputs["Color"])
    nt.links.new(bg_node.outputs["Background"], out_node.inputs["Surface"])

    # Camera
    cam_data = bpy.data.cameras.new("HQ_Camera")
    cam_data.lens = 35.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 2000.0
    cam_obj = bpy.data.objects.new("HQ_Camera", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    def aim_camera(loc: tuple[float, float, float], target: tuple[float, float, float]) -> None:
        cam_obj.location = Vector(loc)
        direction = Vector(target) - cam_obj.location
        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    # Cycles CPU setup
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = max(1, int(args.samples))
    scene.cycles.use_denoising = True
    scene.cycles.use_adaptive_sampling = True
    scene.render.resolution_x = int(args.width)
    scene.render.resolution_y = int(args.height)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    # Prefer AgX on Blender 4.x, fall back to Filmic on 3.x
    try:
        scene.view_settings.view_transform = "AgX"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    scene.view_settings.exposure = -0.35

    rendered: list[str] = []
    for view in DEFAULT_VIEWS:
        loc, tgt = compute_camera_pose(
            bbox_min, bbox_max, view["az_deg"], view["el_deg"], view["dist_mult"]
        )
        aim_camera(loc, tgt)
        out_png = out_dir / f"{view['name']}.png"
        scene.render.filepath = str(out_png)
        bpy.ops.render.render(write_still=True)
        rendered.append(out_png.name)

    # Optional turntable frames
    n_turn = max(0, int(args.turntable_frames))
    for i in range(n_turn):
        az = (360.0 * i) / n_turn
        loc, tgt = compute_camera_pose(bbox_min, bbox_max, az, 26.0, 1.45)
        aim_camera(loc, tgt)
        out_png = out_dir / f"turntable_{i:03d}.png"
        scene.render.filepath = str(out_png)
        bpy.ops.render.render(write_still=True)
        rendered.append(out_png.name)

    # Save editable .blend if requested
    saved_blend: str | None = None
    if args.save_blend:
        loc, tgt = compute_camera_pose(bbox_min, bbox_max, 38.0, 28.0, 1.45)
        aim_camera(loc, tgt)
        blend_path = out_dir / "scene.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
        saved_blend = blend_path.name

    manifest = build_render_manifest(
        input_path=input_path,
        input_sha256=sha256_file(input_path),
        width=int(args.width),
        height=int(args.height),
        samples=int(args.samples),
        object_count=len(mesh_objs),
        rendered_files=rendered,
        saved_blend=saved_blend,
        blender_version=".".join(str(x) for x in bpy.app.version),
    )
    (out_dir / "render_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Blender HQ render complete: {len(rendered)} images -> {out_dir}")


def main() -> int:
    args = parse_args(extract_blender_args(sys.argv))
    _run_in_blender(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
