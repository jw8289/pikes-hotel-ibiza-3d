#!/usr/bin/env python3
"""
Reproducible COLMAP video-to-3D sparse reconstruction pipeline for Pikes Hotel Ibiza V5 Hybrid.

Stages:
  1. extract    : ffmpeg frame extraction at configurable FPS
  2. segment    : deterministic train / held-out frame split (for validation)
  3. features   : colmap feature_extractor (SIFT, single/multiple camera model)
  4. match      : colmap sequential_matcher (video) or exhaustive_matcher (multi-pass)
  5. map        : colmap mapper -> sparse/0 + export to TXT (cameras/images/points3D)

Use --dry-run to emit the complete reproducible command plan & manifest JSON
without requiring ffmpeg/colmap binaries or touching private footage.
"""
from __future__ import annotations

import argparse
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def build_stages(args: argparse.Namespace) -> list[dict[str, Any]]:
    workspace = Path(args.workspace).resolve()
    frames_dir = workspace / "frames"
    train_dir = workspace / "images_train"
    held_out_dir = workspace / "images_held_out"
    db_path = workspace / "database.db"
    sparse_dir = workspace / "sparse"
    sparse_txt_dir = sparse_dir / "0_txt"

    stages: list[dict[str, Any]] = [
        {
            "name": "extract_frames",
            "tool": "ffmpeg",
            "description": f"Extract frames from video at {args.fps} fps into {frames_dir}",
            "cmd": [
                "ffmpeg", "-y", "-i", str(args.video),
                "-vf", f"fps={args.fps}",
                "-qscale:v", "2",
                str(frames_dir / "frame_%05d.jpg"),
            ],
        },
        {
            "name": "segment_and_split",
            "tool": "python3",
            "description": (
                f"Assign every {args.held_out_stride}th frame to held-out validation set "
                f"and keep remaining frames for sparse registration (scene section: {args.section_id})."
            ),
            "cmd": [
                sys.executable, __file__, "--internal-split",
                "--frames-dir", str(frames_dir),
                "--train-dir", str(train_dir),
                "--held-out-dir", str(held_out_dir),
                "--held-out-stride", str(args.held_out_stride),
            ],
        },
        {
            "name": "feature_extractor",
            "tool": "colmap",
            "description": "Extract SIFT keypoints & descriptors from training frames",
            "cmd": [
                "colmap", "feature_extractor",
                "--database_path", str(db_path),
                "--image_path", str(train_dir),
                "--ImageReader.camera_model", args.camera_model,
                "--ImageReader.single_camera", "1" if args.single_camera else "0",
                "--SiftExtraction.use_gpu", "1" if args.use_gpu else "0",
                "--SiftExtraction.max_image_size", str(args.max_image_size),
            ],
        },
    ]

    if args.matcher == "sequential":
        match_cmd = [
            "colmap", "sequential_matcher",
            "--database_path", str(db_path),
            "--SequentialMatching.overlap", str(args.overlap),
            "--SequentialMatching.quadratic_overlap", "1",
            "--SiftMatching.use_gpu", "1" if args.use_gpu else "0",
        ]
    else:
        match_cmd = [
            "colmap", "exhaustive_matcher",
            "--database_path", str(db_path),
            "--SiftMatching.use_gpu", "1" if args.use_gpu else "0",
        ]

    stages.extend([
        {
            "name": "feature_matcher",
            "tool": "colmap",
            "description": f"Match SIFT features using {args.matcher}_matcher",
            "cmd": match_cmd,
        },
        {
            "name": "sparse_mapper",
            "tool": "colmap",
            "description": "Run incremental SfM camera registration & bundle adjustment",
            "cmd": [
                "colmap", "mapper",
                "--database_path", str(db_path),
                "--image_path", str(train_dir),
                "--output_path", str(sparse_dir),
                "--Mapper.ba_refine_principal_point", "0",
                "--Mapper.min_num_matches", "15",
            ],
        },
        {
            "name": "export_txt_model",
            "tool": "colmap",
            "description": "Export sparse/0 reconstruction to TXT for reproducible validation & GCP picking",
            "cmd": [
                "colmap", "model_converter",
                "--input_path", str(sparse_dir / "0"),
                "--output_path", str(sparse_txt_dir),
                "--output_type", "TXT",
            ],
        },
    ])
    return stages


def split_frames(frames_dir: Path, train_dir: Path, held_out_dir: Path, stride: int) -> dict[str, int]:
    """Deterministically partition extracted frames into train & held-out validation sets."""
    if stride < 2:
        raise ValueError("held_out_stride must be >= 2")
    frames = sorted(p for p in frames_dir.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    train_dir.mkdir(parents=True, exist_ok=True)
    held_out_dir.mkdir(parents=True, exist_ok=True)
    train_count = 0
    held_count = 0
    for idx, frame in enumerate(frames):
        target_dir = held_out_dir if (idx % stride == 0 and idx > 0) else train_dir
        dest = target_dir / frame.name
        if not dest.exists():
            shutil.copy2(frame, dest)
        if target_dir == held_out_dir:
            held_count += 1
        else:
            train_count += 1
    return {"total": len(frames), "train": train_count, "held_out": held_count}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reproducible COLMAP video-to-3D pipeline")
    parser.add_argument("--internal-split", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--frames-dir", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--train-dir", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--held-out-dir", type=Path, help=argparse.SUPPRESS)

    parser.add_argument("--section-id", default="entrance_stairs", help="Disconnected scan section ID")
    parser.add_argument("--video", default="scans/private/entrance_stairs/capture.mp4", help="Input video path")
    parser.add_argument("--workspace", default="scans/private/entrance_stairs", help="Working output directory")
    parser.add_argument("--fps", type=float, default=2.0, help="Frame extraction rate (fps)")
    parser.add_argument("--held-out-stride", type=int, default=5, help="Hold out every Nth frame for validation")
    parser.add_argument("--camera-model", default="OPENCV", choices=["SIMPLE_RADIAL", "RADIAL", "PINHOLE", "OPENCV"])
    parser.add_argument("--single-camera", action="store_true", default=True)
    parser.add_argument("--matcher", default="sequential", choices=["sequential", "exhaustive"])
    parser.add_argument("--overlap", type=int, default=12, help="Sequential matcher frame overlap")
    parser.add_argument("--max-image-size", type=int, default=1600)
    parser.add_argument("--use-gpu", action="store_true", help="Enable CUDA inside COLMAP (requires NVIDIA GPU)")
    parser.add_argument("--dry-run", action="store_true", help="Print plan & write manifest without executing")
    parser.add_argument("--manifest-out", type=Path, default=None, help="Optional JSON path for run manifest")
    args = parser.parse_args(argv)

    if args.internal_split:
        counts = split_frames(args.frames_dir, args.train_dir, args.held_out_dir, args.held_out_stride)
        print(json.dumps(counts))
        return 0

    if args.held_out_stride < 2:
        parser.error("--held-out-stride must be >= 2")
    if args.fps <= 0:
        parser.error("--fps must be > 0")

    stages = build_stages(args)
    tools_available = {
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "colmap": shutil.which("colmap") is not None,
    }

    manifest = {
        "section_id": args.section_id,
        "dry_run": args.dry_run,
        "tools_available": tools_available,
        "privacy_note": "Private raw video, frames, and database.db are gitignored and must not be published.",
        "stages": [
            {
                "name": s["name"],
                "tool": s["tool"],
                "description": s["description"],
                "command": " ".join(shlex.quote(c) for c in s["cmd"]),
            }
            for s in stages
        ],
    }

    if args.manifest_out:
        args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
        args.manifest_out.write_text(json.dumps(manifest, indent=2) + "\n")

    if args.dry_run:
        print(json.dumps(manifest, indent=2))
        return 0

    missing = [k for k, ok in tools_available.items() if not ok]
    if missing:
        print(f"ERROR: Missing required binaries: {', '.join(missing)}. Run with --dry-run to inspect plan.", file=sys.stderr)
        return 2

    workspace = Path(args.workspace).resolve()
    (workspace / "frames").mkdir(parents=True, exist_ok=True)
    (workspace / "sparse" / "0_txt").mkdir(parents=True, exist_ok=True)

    for s in stages:
        print(f"==> [{s['name']}] {s['description']}")
        subprocess.run(s["cmd"], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
