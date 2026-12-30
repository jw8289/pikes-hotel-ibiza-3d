#!/usr/bin/env python3
"""
Multiview-track consistency matcher & spatial/cheirality diagnostics for
Pikes Hotel Ibiza V5 Photoreal Hybrid (GitHub issue #6, comment 8223189667).

Pure Python 3 stdlib (zero external dependencies).

Guarantees:
  - Collapses repeated observations within each registered training image so
    repeated matches from a single image CANNOT inflate track support.
  - Treats absent or flat/identical descriptor distances as unavailable
    (NEVER as passing Lowe-ratio or mutual-check evidence).
  - Counts distinct supporting registered training images and requires
    >= min_support_images (default 2) independent views; separately reports
    one-view unsupported rejects.
  - Rejects disagreeing 3D track identities on the same query keypoint as
    ambiguity (deterministic rule, never conditioned on PnP pose).
  - Enforces strict one-to-one query kp2d <-> map point3D bijection before PnP.
  - Preserves the complete pre-PnP attrition chain and disjoint zero-candidate
    failure diagnosis (including explicit 'unknown' fallback).
"""
from __future__ import annotations

import math
import statistics
from typing import Any


def classify_descriptor_availability(observations: list[dict[str, Any]]) -> str:
    """
    Determine whether real, non-trivial descriptor distances are available.
    Returns 'available', 'unavailable_missing', or 'unavailable_flat'.
    """
    vals: list[float] = []
    for obs in observations:
        d = obs.get("desc_dist")
        if d is None or isinstance(d, bool):
            continue
        if isinstance(d, (int, float)) and math.isfinite(float(d)):
            vals.append(float(d))
    if not vals:
        return "unavailable_missing"
    if len(set(round(v, 9) for v in vals)) <= 1:
        return "unavailable_flat"
    return "available"


def build_multiview_correspondences(
    observations: list[dict[str, Any]],
    *,
    min_support_images: int = 2,
    lowe_ratio_thresh: float = 0.80,
    require_mutual_when_available: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Construct deterministic, one-to-one query kp2d <-> map point3D correspondences
    from raw oriented observations across registered training images.

    Each observation dict:
      - kp2d_idx (int)
      - point3d_id (int)
      - train_image_id (int)
      - desc_dist (float | None, optional)
      - second_best_dist (float | None, optional)
      - mutual_ok (bool | None, optional)
    """
    raw_pair_pool = len(observations)
    invalid_indices_dropped = 0
    descriptor_rejects = 0

    desc_status = classify_descriptor_availability(observations)
    descriptors_usable = desc_status == "available"

    # Map: kp2d_idx -> point3d_id -> {train_image_id: best_desc_dist_or_none}
    grouped: dict[int, dict[int, dict[int, float | None]]] = {}
    unique_valid_pairs: set[tuple[int, int]] = set()

    for obs in observations:
        k2 = obs.get("kp2d_idx")
        p3 = obs.get("point3d_id")
        tid = obs.get("train_image_id")
        if (
            k2 is None or p3 is None or tid is None
            or isinstance(k2, bool) or isinstance(p3, bool) or isinstance(tid, bool)
            or int(k2) < 0 or int(p3) < 0 or int(tid) < 0
        ):
            invalid_indices_dropped += 1
            continue

        k2i, p3i, tidi = int(k2), int(p3), int(tid)
        unique_valid_pairs.add((k2i, p3i))

        d_val = obs.get("desc_dist")
        d_float: float | None = (
            float(d_val)
            if (descriptors_usable and isinstance(d_val, (int, float)) and not isinstance(d_val, bool) and math.isfinite(float(d_val)))
            else None
        )

        # Apply ratio/mutual checks only when real descriptor/mutual info is present
        if descriptors_usable and d_float is not None:
            sb = obs.get("second_best_dist")
            if isinstance(sb, (int, float)) and not isinstance(sb, bool) and math.isfinite(float(sb)) and float(sb) > 1e-12:
                if (d_float / float(sb)) > lowe_ratio_thresh:
                    descriptor_rejects += 1
                    continue
        if require_mutual_when_available and obs.get("mutual_ok") is False:
            descriptor_rejects += 1
            continue

        # Collapse repeated observations within the SAME registered training image
        by_p3 = grouped.setdefault(k2i, {})
        by_img = by_p3.setdefault(p3i, {})
        prev = by_img.get(tidi)
        if tidi not in by_img:
            by_img[tidi] = d_float
        elif d_float is not None and (prev is None or d_float < prev):
            by_img[tidi] = d_float

    # Build support histogram across distinct supporting training images
    support_hist: dict[str, int] = {}
    one_view_unsupported_rejects = 0
    ambiguity_rejects = 0
    kp_winners: list[dict[str, Any]] = []

    for k2i in sorted(grouped.keys()):
        by_p3 = grouped[k2i]
        # Track consensus per candidate 3D point (distinct supporting training images)
        candidates: list[dict[str, Any]] = []
        for p3i, img_map in sorted(by_p3.items()):
            sup = len(img_map)
            hist_key = str(sup)
            support_hist[hist_key] = support_hist.get(hist_key, 0) + 1
            valid_dists = [v for v in img_map.values() if v is not None]
            best_d = min(valid_dists) if valid_dists else None
            candidates.append({
                "kp2d_idx": k2i,
                "point3d_id": p3i,
                "support_images": sup,
                "best_desc_dist": best_d,
            })

        # Keep only candidates meeting min_support_images
        supported = [c for c in candidates if c["support_images"] >= min_support_images]
        one_view_unsupported_rejects += sum(1 for c in candidates if c["support_images"] < min_support_images)
        if not supported:
            continue

        # Disagreement over 3D track identity on the same query keypoint -> ambiguity reject
        if len(supported) > 1:
            ambiguity_rejects += len(supported)
            continue

        kp_winners.append(supported[0])

    # Enforce strict one-to-one on point3d_id deterministically
    kp_winners.sort(
        key=lambda c: (
            -int(c["support_images"]),
            float(c["best_desc_dist"]) if c["best_desc_dist"] is not None else float("inf"),
            int(c["kp2d_idx"]),
            int(c["point3d_id"]),
        )
    )
    used_3d: set[int] = set()
    one_to_one_conflicts = 0
    final_matches: list[dict[str, Any]] = []
    for c in kp_winners:
        p3i = int(c["point3d_id"])
        if p3i in used_3d:
            one_to_one_conflicts += 1
            continue
        used_3d.add(p3i)
        final_matches.append(c)

    stats: dict[str, Any] = {
        "raw_pair_pool": raw_pair_pool,
        "invalid_indices_dropped": invalid_indices_dropped,
        "unique_valid_track_kp_candidates": len(unique_valid_pairs),
        "descriptor_status": desc_status,
        "descriptor_ratio_or_mutual_rejects": descriptor_rejects,
        "one_view_unsupported_rejects": one_view_unsupported_rejects,
        "ambiguity_rejects": ambiguity_rejects,
        "one_to_one_conflicts_dropped": one_to_one_conflicts,
        "pre_pnp_candidate_count": len(final_matches),
        "support_image_count_histogram": dict(sorted(support_hist.items(), key=lambda kv: int(kv[0]))),
        "min_support_images": min_support_images,
        # Aliases matching existing scan_pilot accounting keys
        "raw_pool_count": raw_pair_pool,
        "filtered_invalid_kp_or_p3_count": invalid_indices_dropped,
        "filtered_ratio_or_mutual_count": descriptor_rejects,
        "dedup_conflicts_dropped": one_to_one_conflicts + ambiguity_rejects + one_view_unsupported_rejects,
    }
    return final_matches, stats


def compute_spatial_dispersion(
    pts2d: list[list[float]] | list[tuple[float, float]],
    width: int,
    height: int,
    grid_n: int = 4,
) -> dict[str, Any]:
    """Measure normalized bounding-box area fraction & 4x4 grid occupancy of 2D inliers."""
    if not pts2d or width <= 0 or height <= 0:
        return {"count": 0, "bbox_area_frac": 0.0, "grid_occupied": 0, "grid_total": grid_n * grid_n}
    xs = [float(p[0]) for p in pts2d]
    ys = [float(p[1]) for p in pts2d]
    bbox_area = max(0.0, max(xs) - min(xs)) * max(0.0, max(ys) - min(ys))
    frac = min(1.0, bbox_area / float(width * height))
    cells: set[tuple[int, int]] = set()
    for x, y in zip(xs, ys):
        gx = max(0, min(grid_n - 1, int((x / width) * grid_n)))
        gy = max(0, min(grid_n - 1, int((y / height) * grid_n)))
        cells.add((gx, gy))
    return {
        "count": len(pts2d),
        "bbox_area_frac": round(frac, 4),
        "grid_occupied": len(cells),
        "grid_total": grid_n * grid_n,
    }


def compute_reproj_distribution(errors_px: list[float]) -> dict[str, float | None]:
    if not errors_px:
        return {"min": None, "median": None, "p95": None, "max": None, "rmse": None}
    s = sorted(float(e) for e in errors_px)
    n = len(s)
    idx95 = (n - 1) * 0.95
    lo, hi = math.floor(idx95), math.ceil(idx95)
    p95 = s[lo] if lo == hi else s[lo] * (1.0 - (idx95 - lo)) + s[hi] * (idx95 - lo)
    rmse = math.sqrt(sum(e * e for e in s) / n)
    return {
        "min": round(s[0], 4),
        "median": round(statistics.median(s), 4),
        "p95": round(p95, 4),
        "max": round(s[-1], 4),
        "rmse": round(rmse, 4),
    }


def diagnose_zero_candidate_frame(
    *,
    in_database: bool,
    keypoint_count: int,
    raw_pair_records_with_registered: int,
    inlier_pair_records_with_registered: int,
    raw_pair_pool: int,
) -> str:
    """Return a single disjoint failure category for a zero-candidate held-out frame."""
    if not in_database:
        return "missing_in_database"
    if keypoint_count <= 0:
        return "feature_extraction_empty"
    if raw_pair_records_with_registered <= 0:
        return "no_registered_pair_records"
    if inlier_pair_records_with_registered <= 0:
        return "no_two_view_inlier_geometry"
    if raw_pair_pool > 0:
        return "all_matches_invalid_or_filtered"
    return "unknown"
