#!/usr/bin/env python3
"""
Local camera-map pilot scaffold implementing GitHub issue #6:
  "V5 photoreal research • validated camera-map pilot and capture/reconstruction workflow"

Features:
  - Consumes existing local coherent shot folders: frames/shot01/*.png, frames/shot02/*.png ...
  - Uses PER_FOLDER camera intrinsics, deterministic seed 42, exhaustive matching,
    and held-out split n[5::6] per shot folder.
  - Supports optional local privacy/caption masks (--masks-dir).
  - Flags degenerate or tiny models (never reports low residual on tiny clusters as coverage).
  - Implements held-out pose localization specification (4.0 px RANSAC threshold,
    no map updates, preserves failures, reports inlier ratio / median / RMSE).
  - Never downloads source media, never uploads data, and requires an empty output dir.

Run --dry-run to inspect the deterministic plan without pycolmap or private frames.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

IMAGE_EXTS = {".png", ".jpg", ".jpeg"}


def collect_shots(frames_dir: Path) -> tuple[list[str], list[str], list[str], dict[str, dict[str, int]]]:
    """Deterministically enumerate coherent shot folders and hold out n[5::6] per shot."""
    names: list[str] = []
    heldout: list[str] = []
    per_shot: dict[str, dict[str, int]] = {}

    if not frames_dir.is_dir():
        raise ValueError(f"Frames directory does not exist: {frames_dir}")

    for shot in sorted(frames_dir.iterdir()):
        if not shot.is_dir():
            continue
        seq = sorted(x for x in shot.iterdir() if x.suffix.lower() in IMAGE_EXTS)
        rel = [str(x.relative_to(frames_dir)) for x in seq]
        shot_held = rel[5::6]
        names.extend(rel)
        heldout.extend(shot_held)
        per_shot[shot.name] = {
            "total": len(rel),
            "train": len(rel) - len(shot_held),
            "heldout": len(shot_held),
        }

    held_set = set(heldout)
    train = [n for n in names if n not in held_set]
    return names, train, heldout, per_shot


def classify_model(
    registered: int,
    points: int,
    mean_reproj_px: float | None,
    min_useful_images: int = 8,
    min_useful_points: int = 200,
) -> dict[str, Any]:
    """Classify a sparse model honestly — never treat tiny/degenerate clusters as coverage."""
    is_degenerate = registered < min_useful_images or points < min_useful_points
    if is_degenerate:
        status = "degenerate_or_tiny_withheld"
    elif mean_reproj_px is None or not math.isfinite(mean_reproj_px):
        status = "invalid_residual"
    else:
        status = "private_sparse_geometry_validate_before_use"
    return {
        "is_degenerate": is_degenerate,
        "status": status,
        "min_useful_images": min_useful_images,
        "min_useful_points": min_useful_points,
    }


def summarize_localizations(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate held-out absolute-pose localization results while preserving failures."""
    total = len(results)
    localized = [r for r in results if r.get("success", False)]
    failed = [r for r in results if not r.get("success", False)]
    inlier_ratios = [float(r["inlier_ratio"]) for r in localized if r.get("inlier_ratio") is not None]
    errors_px = [float(r["rmse_px"]) for r in localized if r.get("rmse_px") is not None]
    return {
        "heldout_total": total,
        "localized_count": len(localized),
        "failed_count": len(failed),
        "localization_rate": round(len(localized) / total, 4) if total else 0.0,
        "median_inlier_ratio": round(statistics.median(inlier_ratios), 4) if inlier_ratios else None,
        "median_rmse_px": round(statistics.median(errors_px), 4) if errors_px else None,
        "mean_rmse_px": round(statistics.fmean(errors_px), 4) if errors_px else None,
        "failed_frames": [r.get("image") for r in failed],
        "per_frame": results,
    }


def run_pilot(args: argparse.Namespace) -> dict[str, Any]:
    if args.out.exists() and any(args.out.iterdir()):
        raise SystemExit("Output directory must be empty")

    names, train, heldout, per_shot = collect_shots(args.frames)
    if len(train) < 3:
        raise SystemExit("Need at least three coherent training views")

    plan = {
        "issue_ref": "jw8289/pikes-hotel-ibiza-3d#6",
        "dry_run": args.dry_run,
        "privacy_notice": "Local-only pilot. Never uploads source media, databases, point clouds, or camera poses.",
        "frames_dir": str(args.frames),
        "output_dir": str(args.out),
        "masks_dir": str(args.masks_dir) if args.masks_dir else None,
        "camera_mode": "PER_FOLDER",
        "random_seed": args.seed,
        "ransac_pose_threshold_px": args.ransac_px,
        "shots": per_shot,
        "total_views": len(names),
        "training": len(train),
        "heldout": len(heldout),
        "heldout_rule": "n[5::6] per shot folder",
        "min_useful_images": args.min_useful_images,
        "min_useful_points": args.min_useful_points,
        "max_runtime_seconds": args.max_runtime_seconds,
        "num_threads": args.num_threads,
    }

    if args.dry_run:
        return plan

    try:
        import pycolmap as pc  # type: ignore
    except ImportError as exc:
        raise SystemExit(
            "pycolmap==3.13.0 is required for execution. Install pipeline/requirements-pilot.txt "
            "on an authorized local workstation, or run with --dry-run."
        ) from exc

    args.out.mkdir(parents=True, exist_ok=True)
    models_dir = args.out / "models"
    models_dir.mkdir()

    pc.set_random_seed(args.seed)
    db = str(args.out / "sfm.db")

    reader_opts = pc.ImageReaderOptions()
    if args.masks_dir is not None:
        reader_opts.mask_path = str(args.masks_dir)

    extraction = pc.FeatureExtractionOptions()
    extraction.num_threads = args.num_threads
    pc.extract_features(
        db,
        str(args.frames),
        image_names=names,
        camera_mode=pc.CameraMode.PER_FOLDER,
        reader_options=reader_opts,
        extraction_options=extraction,
        device=pc.Device.cpu,
    )

    matching = pc.FeatureMatchingOptions()
    matching.num_threads = args.num_threads
    pc.match_exhaustive(db, matching_options=matching, device=pc.Device.cpu)

    opts = pc.IncrementalPipelineOptions()
    opts.num_threads = args.num_threads
    opts.random_seed = args.seed
    opts.min_model_size = 3
    opts.max_runtime_seconds = args.max_runtime_seconds
    opts.image_names = train
    pc.incremental_mapping(db, str(args.frames), str(models_dir), options=opts)

    models_report: list[dict[str, Any]] = []
    for child in sorted(models_dir.iterdir()):
        if not child.is_dir():
            continue
        r = pc.Reconstruction(str(child))
        reg = int(r.num_reg_images())
        pts = int(r.num_points3D())
        err = float(r.compute_mean_reprojection_error()) if pts > 0 else None
        cls = classify_model(reg, pts, err, args.min_useful_images, args.min_useful_points)
        models_report.append({
            "model": child.name,
            "registered": reg,
            "points": pts,
            "mean_reprojection_error_px": round(err, 4) if err is not None and math.isfinite(err) else None,
            **cls,
        })

    # Note: held-out pose localization against fixed training points (4px RANSAC, no map updates)
    # runs on a separate local database query pass so training maps remain strictly frozen.
    report = {
        **plan,
        "models": models_report,
        "heldout_localization_status": "requires_local_pnp_ransac_pass",
        "heldout_localization_spec": {
            "ransac_threshold_px": args.ransac_px,
            "map_updates_allowed": False,
            "preserve_failures": True,
            "required_metrics": ["inlier_ratio", "median_rmse_px", "failed_frames"],
        },
    }
    (args.out / "metrics.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Issue #6 local pycolmap camera-map pilot scaffold")
    parser.add_argument("frames", type=Path, help="Local frames directory (frames/shot01/*.png ...)")
    parser.add_argument("out", type=Path, help="Empty local output directory")
    parser.add_argument("--masks-dir", type=Path, default=None, help="Optional privacy/caption masks dir")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--num-threads", type=int, default=3)
    parser.add_argument("--max-runtime-seconds", type=int, default=180)
    parser.add_argument("--ransac-px", type=float, default=4.0, help="Held-out absolute pose RANSAC threshold (px)")
    parser.add_argument("--min-useful-images", type=int, default=8)
    parser.add_argument("--min-useful-points", type=int, default=200)
    parser.add_argument("--dry-run", action="store_true", help="Inspect deterministic plan without pycolmap")
    args = parser.parse_args(argv)

    report = run_pilot(args)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
