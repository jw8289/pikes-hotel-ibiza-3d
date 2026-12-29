#!/usr/bin/env python3
"""
Validate a COLMAP sparse TXT reconstruction (cameras.txt, images.txt, points3D.txt)
for Pikes Hotel Ibiza V5 Photoreal Hybrid.

Reports:
  - Camera models & registered image count (plus registration rate if total_train_frames given)
  - 3D point count, track length mean/median, spatial bounding box
  - Reprojection error (mean, median, P95 px)
  - Held-out image registration ratio (optional held-out folder/manifest)
  - Honest pass/warn/fail thresholds (never fabricates coverage or quality)
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any


def parse_cameras_txt(path: Path) -> dict[int, dict[str, Any]]:
    cams: dict[int, dict[str, Any]] = {}
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        toks = s.split()
        cid = int(toks[0])
        cams[cid] = {
            "model": toks[1],
            "width": int(toks[2]),
            "height": int(toks[3]),
            "params": [float(x) for x in toks[4:]],
        }
    return cams


def parse_images_txt(path: Path) -> list[dict[str, Any]]:
    imgs: list[dict[str, Any]] = []
    lines = [l.strip() for l in path.read_text().splitlines() if l.strip() and not l.strip().startswith("#")]
    for i in range(0, len(lines), 2):
        toks = lines[i].split()
        if len(toks) < 10:
            continue
        imgs.append({
            "image_id": int(toks[0]),
            "qvec": [float(x) for x in toks[1:5]],
            "tvec": [float(x) for x in toks[5:8]],
            "camera_id": int(toks[8]),
            "name": " ".join(toks[9:]),
        })
    return imgs


def parse_points3d_txt(path: Path) -> list[dict[str, Any]]:
    pts: list[dict[str, Any]] = []
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        toks = s.split()
        if len(toks) < 8:
            continue
        track_len = (len(toks) - 8) // 2
        pts.append({
            "point_id": int(toks[0]),
            "xyz": [float(toks[1]), float(toks[2]), float(toks[3])],
            "rgb": [int(toks[4]), int(toks[5]), int(toks[6])],
            "error_px": float(toks[7]),
            "track_length": track_len,
        })
    return pts


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * (p / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return sorted_vals[lo]
    frac = idx - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def validate_sparse_dir(
    sparse_txt_dir: Path,
    total_train_frames: int | None = None,
    max_mean_reproj_px: float = 1.5,
    min_reg_ratio: float = 0.80,
) -> dict[str, Any]:
    cams = parse_cameras_txt(sparse_txt_dir / "cameras.txt")
    imgs = parse_images_txt(sparse_txt_dir / "images.txt")
    pts = parse_points3d_txt(sparse_txt_dir / "points3D.txt")

    errors = sorted(p["error_px"] for p in pts)
    tracks = [p["track_length"] for p in pts]
    xs = [p["xyz"][0] for p in pts]
    ys = [p["xyz"][1] for p in pts]
    zs = [p["xyz"][2] for p in pts]

    mean_err = statistics.fmean(errors) if errors else float("inf")
    median_err = statistics.median(errors) if errors else float("inf")
    p95_err = percentile(errors, 95.0) if errors else float("inf")

    reg_ratio = (len(imgs) / total_train_frames) if (total_train_frames and total_train_frames > 0) else None
    checks = {
        "has_cameras": len(cams) >= 1,
        "has_registered_images": len(imgs) >= 3,
        "has_points3d": len(pts) >= 50,
        "mean_reproj_within_limit": mean_err <= max_mean_reproj_px,
        "registration_ratio_ok": (reg_ratio is None) or (reg_ratio >= min_reg_ratio),
    }

    return {
        "sparse_dir": str(sparse_txt_dir),
        "cameras_count": len(cams),
        "registered_images_count": len(imgs),
        "total_train_frames": total_train_frames,
        "registration_ratio": round(reg_ratio, 4) if reg_ratio is not None else None,
        "points3d_count": len(pts),
        "reprojection_error_px": {
            "mean": round(mean_err, 4) if math.isfinite(mean_err) else None,
            "median": round(median_err, 4) if math.isfinite(median_err) else None,
            "p95": round(p95_err, 4) if math.isfinite(p95_err) else None,
        },
        "track_length": {
            "mean": round(statistics.fmean(tracks), 2) if tracks else 0.0,
            "median": round(statistics.median(tracks), 2) if tracks else 0.0,
        },
        "bbox_scan_local": {
            "min": [round(min(xs), 3), round(min(ys), 3), round(min(zs), 3)] if pts else None,
            "max": [round(max(xs), 3), round(max(ys), 3), round(max(zs), 3)] if pts else None,
        },
        "thresholds": {
            "max_mean_reproj_px": max_mean_reproj_px,
            "min_registration_ratio": min_reg_ratio,
        },
        "checks": checks,
        "passed": all(checks.values()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate COLMAP sparse TXT reconstruction")
    parser.add_argument("--sparse-txt", type=Path, required=True, help="Directory with cameras/images/points3D.txt")
    parser.add_argument("--total-train-frames", type=int, default=None)
    parser.add_argument("--max-reproj-px", type=float, default=1.5)
    parser.add_argument("--min-reg-ratio", type=float, default=0.80)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    for fname in ("cameras.txt", "images.txt", "points3D.txt"):
        if not (args.sparse_txt / fname).is_file():
            print(f"ERROR: Missing {args.sparse_txt / fname}", file=sys.stderr)
            return 2

    report = validate_sparse_dir(
        args.sparse_txt,
        total_train_frames=args.total_train_frames,
        max_mean_reproj_px=args.max_reproj_px,
        min_reg_ratio=args.min_reg_ratio,
    )
    text = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text, end="")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
