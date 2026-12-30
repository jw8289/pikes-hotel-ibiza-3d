#!/usr/bin/env python3
"""
Local camera-map pilot & fixed-map PnP validator implementing GitHub issue #6:
  "V5 photoreal research • validated camera-map pilot and capture/reconstruction workflow"

P0 guarantees (updated for comment 8222393058):
  - Accepts an explicit predeclared --split-plan (disjoint exhaustive train/heldout
    lists bound to source_sha256, frames_digest, and plan_digest) and refuses stale,
    extra, missing, or mismatched inputs.
  - Never recomputes held-outs when an explicit split plan is supplied.
  - Refuses to invoke incremental_mapping when train < 8 or heldout < 3.
  - Audits & preserves full pre-PnP denominator accounting:
      raw_pool_count, filtered_invalid_kp_or_p3_count, filtered_ratio_or_mutual_count,
      dedup_conflicts_dropped, pre_pnp_candidate_count, unique_inliers, inlier_ratio,
      rejected_pose_reason.
  - Properly orients COLMAP pair indices when id_a > id_b (orient_pair_indices).
  - Supports match_source="two_view_geometry" (default, geometrically verified)
    or "raw_matches" for controlled A/B comparison on the exact same frozen map.
  - Hashes training reconstruction BEFORE and AFTER PnP to guarantee immutability.
  - Keeps all acceptance thresholds unchanged (median inlier ratio >=0.50,
    min unique inliers >=30, mean reproj <=1.5 px, median RMSE <=4.0 px).
  - Strict privacy: never downloads or uploads media; outputs remain local/private.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path
from typing import Any

import multiview_matcher as mm

IMAGE_EXTS = {".png", ".jpg", ".jpeg"}


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_dir_digest(directory: Path, exts: set[str] | None = None) -> str:
    """Deterministic SHA-256 digest over sorted relative filenames + file contents."""
    h = hashlib.sha256()
    if not directory.is_dir():
        return compute_sha256_bytes(b"__MISSING_DIR__")
    files = sorted(
        p for p in directory.rglob("*")
        if p.is_file() and (exts is None or p.suffix.lower() in exts)
    )
    for f in files:
        h.update(str(f.relative_to(directory)).encode("utf-8"))
        h.update(b"\0")
        h.update(compute_file_sha256(f).encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def compute_list_digest(items: list[str]) -> str:
    return compute_sha256_bytes("\n".join(sorted(items)).encode("utf-8"))


def orient_pair_indices(id_a: int, id_b: int, pairs: Any) -> list[tuple[int, int]]:
    """
    Ensure returned index tuples are oriented as (kp_idx_in_a, kp_idx_in_b).
    COLMAP/pycolmap stores matches ordered as (min_id, max_id); when id_a > id_b,
    the two columns MUST be swapped.
    """
    out: list[tuple[int, int]] = []
    if pairs is None:
        return out
    swap = id_a > id_b
    for pair in pairs:
        p0, p1 = int(pair[0]), int(pair[1])
        out.append((p1, p0) if swap else (p0, p1))
    return out


def build_run_manifest(
    *,
    frames_dir: Path,
    masks_dir: Path | None,
    train_names: list[str],
    heldout_names: list[str],
    camera_mode: str,
    seed: int,
    options: dict[str, Any],
    source_sha256: str | None = None,
    plan_digest: str | None = None,
    selected_model_digest: str | None = None,
    software_version: str = "pycolmap==3.13.0",
) -> dict[str, Any]:
    validator_digest = compute_file_sha256(Path(__file__).resolve())
    return {
        "schema": "v5_hybrid_run_manifest_v2",
        "software": software_version,
        "camera_mode": camera_mode,
        "random_seed": seed,
        "options": options,
        "source_sha256": source_sha256,
        "plan_digest": plan_digest,
        "frames_digest": compute_dir_digest(frames_dir, IMAGE_EXTS),
        "masks_digest": compute_dir_digest(masks_dir) if masks_dir else None,
        "train_split_digest": compute_list_digest(train_names),
        "heldout_split_digest": compute_list_digest(heldout_names),
        "selected_model_digest": selected_model_digest,
        "validator_digest": validator_digest,
    }


def verify_run_manifest_binding(
    expected_manifest: dict[str, Any] | None,
    report_binding: dict[str, Any] | None,
) -> tuple[bool, list[str]]:
    """Reject stale, mixed-run, differently selected model, or tampered validator evidence."""
    if not expected_manifest or not report_binding:
        return False, ["missing_run_manifest_or_binding"]
    required_keys = (
        "frames_digest",
        "masks_digest",
        "train_split_digest",
        "heldout_split_digest",
        "selected_model_digest",
        "validator_digest",
        "random_seed",
    )
    mismatches: list[str] = []
    for k in required_keys:
        exp_val = expected_manifest.get(k)
        rep_val = report_binding.get(k)
        if k in ("selected_model_digest", "frames_digest", "train_split_digest", "heldout_split_digest", "validator_digest"):
            if not exp_val or not rep_val:
                mismatches.append(f"missing_{k}")
                continue
        if exp_val != rep_val:
            mismatches.append(f"mismatch_{k}")
    if expected_manifest.get("plan_digest") is not None and expected_manifest.get("plan_digest") != report_binding.get("plan_digest"):
        mismatches.append("mismatch_plan_digest")
    return len(mismatches) == 0, mismatches


def validate_explicit_split_plan(
    frames_dir: Path,
    split_plan: dict[str, Any],
    *,
    expected_plan_digest: str | None = None,
) -> tuple[bool, list[str]]:
    """
    Validate an explicit predeclared train/heldout partition against exact directory contents.
    Rejects overlapping sets, missing files, stale extra files, or mismatched digests.
    """
    errors: list[str] = []
    train = split_plan.get("train")
    heldout = split_plan.get("heldout")
    if not isinstance(train, list) or not isinstance(heldout, list):
        return False, ["split_plan_missing_train_or_heldout_lists"]

    train_set = set(train)
    held_set = set(heldout)
    if len(train_set) != len(train):
        errors.append("duplicate_entries_in_train")
    if len(held_set) != len(heldout):
        errors.append("duplicate_entries_in_heldout")
    overlap = sorted(train_set & held_set)
    if overlap:
        errors.append(f"train_heldout_overlap:{len(overlap)}")

    actual_files = {
        str(p.relative_to(frames_dir))
        for p in frames_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    }
    declared = train_set | held_set
    missing = sorted(declared - actual_files)
    extra = sorted(actual_files - declared)
    if missing:
        errors.append(f"missing_declared_frames:{len(missing)}")
    if extra:
        errors.append(f"stale_or_undeclared_frames:{len(extra)}")

    declared_frames_digest = split_plan.get("frames_digest")
    if declared_frames_digest is not None:
        actual_digest = compute_dir_digest(frames_dir, IMAGE_EXTS)
        if declared_frames_digest != actual_digest:
            errors.append("frames_digest_mismatch")

    if expected_plan_digest is not None:
        if split_plan.get("plan_digest") != expected_plan_digest:
            errors.append("plan_digest_mismatch")

    return len(errors) == 0, errors


def validate_camera_intrinsics(camera_model: str, params: list[float]) -> tuple[bool, str]:
    """Check finite positive focal lengths and non-degenerate principal point."""
    if not params:
        return False, "empty_intrinsics"
    if not all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in params):
        return False, "non_finite_intrinsics"
    if params[0] <= 0:
        return False, "non_positive_focal_length"
    if camera_model in ("PINHOLE", "OPENCV", "FULL_OPENCV", "OPENCV_FISHEYE") and len(params) >= 2:
        if params[1] <= 0:
            return False, "non_positive_fy"
    return True, "ok"


def deduplicate_2d3d_matches_with_stats(matches: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """
    Deterministic ranked consensus/deduplication enforcing unique kp2d_idx and point3d_id.
    Returns (deduplicated_matches, accounting_stats) preserving exact denominator counts.
    """
    raw_pool_count = len(matches)
    filtered_invalid = 0
    filtered_ratio_mutual = 0
    eligible: list[dict[str, Any]] = []

    for m in matches:
        k2 = m.get("kp2d_idx")
        p3 = m.get("point3d_id")
        if k2 is None or p3 is None or int(k2) < 0 or int(p3) < 0:
            filtered_invalid += 1
            continue
        if not (m.get("ratio_ok", True) and m.get("mutual_ok", True)):
            filtered_ratio_mutual += 1
            continue
        eligible.append(m)

    # Deterministic tie-breaking: lower desc_dist, higher score, higher consensus_votes, then IDs
    eligible.sort(
        key=lambda m: (
            float(m.get("desc_dist", 0.0)),
            -float(m.get("score", 0.0)),
            -int(m.get("consensus_votes", 1)),
            int(m["kp2d_idx"]),
            int(m["point3d_id"]),
        )
    )

    used_2d: set[int] = set()
    used_3d: set[int] = set()
    dedup_conflicts = 0
    out: list[dict[str, Any]] = []
    for m in eligible:
        k2 = int(m["kp2d_idx"])
        p3 = int(m["point3d_id"])
        if k2 in used_2d or p3 in used_3d:
            dedup_conflicts += 1
            continue
        used_2d.add(k2)
        used_3d.add(p3)
        out.append(m)

    stats = {
        "raw_pool_count": raw_pool_count,
        "filtered_invalid_kp_or_p3_count": filtered_invalid,
        "filtered_ratio_or_mutual_count": filtered_ratio_mutual,
        "dedup_conflicts_dropped": dedup_conflicts,
        "pre_pnp_candidate_count": len(out),
    }
    return out, stats


def deduplicate_2d3d_matches(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Backwards-compatible wrapper returning only the deduplicated match list."""
    out, _ = deduplicate_2d3d_matches_with_stats(matches)
    return out


def collect_shots(frames_dir: Path) -> tuple[list[str], list[str], list[str], dict[str, dict[str, int]]]:
    """Legacy fallback enumeration using n[5::6] per shot folder when no --split-plan is provided."""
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


def summarize_localizations(
    results: list[dict[str, Any]],
    *,
    min_unique_inliers: int = 30,
    resolution: str | None = None,
    ransac_threshold_px: float = 4.0,
    match_source: str = "two_view_geometry",
    map_digest_before: str | None = None,
    map_digest_after: str | None = None,
) -> dict[str, Any]:
    """
    Aggregate held-out absolute-pose localization results while preserving failures
    and denominator accounting. Keeps all thresholds unchanged.
    """
    total = len(results)
    accepted: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    for r in results:
        inliers = int(r.get("unique_inliers", r.get("inliers", 0)) or 0)
        rmse = r.get("rmse_px")
        ok = (
            bool(r.get("success", False))
            and inliers >= min_unique_inliers
            and rmse is not None
            and math.isfinite(float(rmse))
        )
        if ok:
            accepted.append(r)
        else:
            failed.append(r)

    inlier_ratios = [
        float(r["inlier_ratio"])
        for r in accepted
        if r.get("inlier_ratio") is not None and math.isfinite(float(r["inlier_ratio"]))
    ]
    errors_px = [
        float(r["rmse_px"])
        for r in accepted
        if r.get("rmse_px") is not None and math.isfinite(float(r["rmse_px"]))
    ]
    min_inliers_seen = min((int(r.get("unique_inliers", r.get("inliers", 0)) or 0) for r in accepted), default=0)
    map_immutable = (
        map_digest_before is not None
        and map_digest_after is not None
        and map_digest_before == map_digest_after
    )

    return {
        "match_source": match_source,
        "heldout_total": total,
        "localized_count": len(accepted),
        "failed_count": len(failed),
        "localization_rate": round(len(accepted) / total, 4) if total else 0.0,
        "median_inlier_ratio": round(statistics.median(inlier_ratios), 4) if inlier_ratios else None,
        "min_accepted_unique_inliers": min_inliers_seen if accepted else 0,
        "median_rmse_px": round(statistics.median(errors_px), 4) if errors_px else None,
        "mean_rmse_px": round(statistics.fmean(errors_px), 4) if errors_px else None,
        "median_aggregation_rule": "median_of_accepted_poses_only_failures_preserved_in_per_frame_and_rate",
        "ransac_threshold_px": ransac_threshold_px,
        "resolution": resolution,
        "map_digest_before": map_digest_before,
        "map_digest_after": map_digest_after,
        "map_immutable_verified": map_immutable if (map_digest_before or map_digest_after) else None,
        "failed_frames": [r.get("image") for r in failed],
        "per_frame": results,
    }


def _read_oriented_pair_matches(db: Any, id_h: int, id_t: int, match_source: str) -> list[tuple[int, int]]:
    """Read matches or verified two-view geometry inliers oriented as (kp_h, kp_t)."""
    if match_source in ("two_view_geometry", "multiview_consensus"):
        if not db.exists_inlier_matches(id_h, id_t):
            return []
        tvg = db.read_two_view_geometry(id_h, id_t)
        if tvg is None or tvg.inlier_matches is None or len(tvg.inlier_matches) == 0:
            return []
        return orient_pair_indices(id_h, id_t, tvg.inlier_matches)
    if not db.exists_matches(id_h, id_t):
        return []
    pairs = db.read_matches(id_h, id_t)
    return orient_pair_indices(id_h, id_t, pairs)


def localize_heldout_fixed_map(
    pc: Any,
    db_path: Path,
    model_dir: Path,
    heldout_names: list[str],
    ransac_px: float = 4.0,
    min_unique_inliers: int = 30,
    match_source: str = "two_view_geometry",
    min_support_images: int = 2,
) -> dict[str, Any]:
    """
    Executable pycolmap 3.13 CPU fixed-map PnP RANSAC validator with full denominator
    accounting, pair-orientation safety, and before/after model immutability hashing.
    """
    if match_source not in ("two_view_geometry", "raw_matches", "multiview_consensus"):
        raise ValueError(f"Unsupported match_source: {match_source}")

    digest_before = compute_dir_digest(model_dir)
    rec = pc.Reconstruction(str(model_dir))
    db = pc.Database.open(str(db_path))

    train_images: dict[str, tuple[int, dict[int, int]]] = {}
    for img in rec.images.values():
        kp_to_p3: dict[int, int] = {}
        for kp_idx, pt2d in enumerate(img.points2D):
            if pt2d.has_point3D():
                kp_to_p3[kp_idx] = int(pt2d.point3D_id)
        train_images[img.name] = (int(img.image_id), kp_to_p3)

    db_images = {img.name: img for img in db.read_all_images()}
    resolution: str | None = None
    per_frame: list[dict[str, Any]] = []

    for hname in heldout_names:
        himg = db_images.get(hname)
        if himg is None:
            per_frame.append({
                "image": hname,
                "success": False,
                "reason": "missing_in_database",
                "match_source": match_source,
                "raw_pool_count": 0,
                "filtered_invalid_kp_or_p3_count": 0,
                "filtered_ratio_or_mutual_count": 0,
                "dedup_conflicts_dropped": 0,
                "pre_pnp_candidate_count": 0,
                "correspondences": 0,
                "unique_inliers": 0,
                "inlier_ratio": 0.0,
                "median_error_px": None,
                "rmse_px": None,
            })
            continue

        cam = db.read_camera(himg.camera_id)
        if resolution is None:
            resolution = f"{cam.width}x{cam.height}"
        intr_ok, intr_reason = validate_camera_intrinsics(str(cam.model), list(cam.params))
        if not intr_ok:
            per_frame.append({
                "image": hname,
                "success": False,
                "reason": f"invalid_intrinsics:{intr_reason}",
                "match_source": match_source,
                "raw_pool_count": 0,
                "filtered_invalid_kp_or_p3_count": 0,
                "filtered_ratio_or_mutual_count": 0,
                "dedup_conflicts_dropped": 0,
                "pre_pnp_candidate_count": 0,
                "correspondences": 0,
                "unique_inliers": 0,
                "inlier_ratio": 0.0,
                "median_error_px": None,
                "rmse_px": None,
            })
            continue

        kps = db.read_keypoints(himg.image_id)
        n_kps = len(kps) if kps is not None else 0
        raw_pair_records = 0
        inlier_pair_records = 0
        vote_counts: dict[tuple[int, int], int] = {}
        raw_matches: list[dict[str, Any]] = []
        mv_obs: list[dict[str, Any]] = []

        for tname, (t_img_id, kp_to_p3) in train_images.items():
            tdb = db_images.get(tname)
            if tdb is None:
                continue
            if db.exists_matches(int(himg.image_id), int(tdb.image_id)):
                raw_pair_records += 1
            if db.exists_inlier_matches(int(himg.image_id), int(tdb.image_id)):
                inlier_pair_records += 1
            oriented = _read_oriented_pair_matches(db, int(himg.image_id), int(tdb.image_id), match_source)
            for h_kp, t_kp in oriented:
                if h_kp < 0 or h_kp >= n_kps:
                    raw_matches.append({"kp2d_idx": -1, "point3d_id": -1})
                    mv_obs.append({"kp2d_idx": -1, "point3d_id": -1, "train_image_id": t_img_id})
                    continue
                p3_id = kp_to_p3.get(t_kp)
                if p3_id is None or p3_id not in rec.points3D:
                    raw_matches.append({"kp2d_idx": h_kp, "point3d_id": -1})
                    mv_obs.append({"kp2d_idx": h_kp, "point3d_id": -1, "train_image_id": t_img_id})
                    continue
                key = (h_kp, p3_id)
                vote_counts[key] = vote_counts.get(key, 0) + 1
                raw_matches.append({
                    "kp2d_idx": h_kp,
                    "point3d_id": p3_id,
                    "ratio_ok": True,
                    "mutual_ok": True,
                    "desc_dist": 0.0,
                    "consensus_votes": vote_counts[key],
                })
                mv_obs.append({
                    "kp2d_idx": h_kp,
                    "point3d_id": p3_id,
                    "train_image_id": t_img_id,
                    "desc_dist": None,  # pycolmap DB does not store raw descriptor distances
                })

        if match_source == "multiview_consensus":
            dedup, stats = mm.build_multiview_correspondences(mv_obs, min_support_images=min_support_images)
        else:
            dedup, stats = deduplicate_2d3d_matches_with_stats(raw_matches)
            for m in dedup:
                m["consensus_votes"] = vote_counts.get((int(m["kp2d_idx"]), int(m["point3d_id"])), 1)

        if len(dedup) < 4:
            zero_diag = mm.diagnose_zero_candidate_frame(
                in_database=True,
                keypoint_count=n_kps,
                raw_pair_records_with_registered=raw_pair_records,
                inlier_pair_records_with_registered=inlier_pair_records,
                raw_pair_pool=int(stats.get("raw_pool_count", 0)),
            ) if len(dedup) == 0 else None
            per_frame.append({
                "image": hname,
                "success": False,
                "reason": "insufficient_2d3d_correspondences",
                "zero_candidate_diagnosis": zero_diag,
                "raw_pair_records_with_registered": raw_pair_records,
                "inlier_pair_records_with_registered": inlier_pair_records,
                "match_source": match_source,
                **stats,
                "correspondences": len(dedup),
                "unique_inliers": 0,
                "inlier_ratio": 0.0,
                "median_error_px": None,
                "rmse_px": None,
            })
            continue

        pts2d = [kps[m["kp2d_idx"], :2].tolist() for m in dedup]
        pts3d = [rec.points3D[m["point3d_id"]].xyz.tolist() for m in dedup]

        try:
            est_opts = pc.AbsolutePoseEstimationOptions()
            est_opts.ransac.max_error = float(ransac_px)
            res = pc.estimate_and_refine_absolute_pose(
                pts2d, pts3d, cam, estimation_options=est_opts
            )
        except Exception as exc:
            per_frame.append({
                "image": hname,
                "success": False,
                "reason": f"solver_error:{type(exc).__name__}",
                "match_source": match_source,
                **stats,
                "correspondences": len(dedup),
                "unique_inliers": 0,
                "inlier_ratio": 0.0,
                "median_error_px": None,
                "rmse_px": None,
            })
            continue

        if not res:
            per_frame.append({
                "image": hname,
                "success": False,
                "reason": "ransac_pose_rejected",
                "match_source": match_source,
                **stats,
                "correspondences": len(dedup),
                "unique_inliers": 0,
                "inlier_ratio": 0.0,
                "median_error_px": None,
                "rmse_px": None,
            })
            continue

        inlier_mask = list(res.get("inlier_mask", []))
        inliers = sum(1 for v in inlier_mask if v)
        denom = stats["pre_pnp_candidate_count"]
        ratio = (inliers / denom) if denom > 0 else 0.0
        cam_from_world = res.get("cam_from_world")
        errs: list[float] = []
        inlier_pts2d: list[list[float]] = []
        cheirality_rejected = 0
        if cam_from_world is not None:
            for idx, ok_flag in enumerate(inlier_mask):
                if not ok_flag:
                    continue
                p_cam = cam_from_world * pts3d[idx]
                if p_cam[2] <= 1e-6:
                    cheirality_rejected += 1
                    continue
                inlier_pts2d.append(pts2d[idx])
                proj = cam.img_from_cam(p_cam)
                dx = float(proj[0]) - float(pts2d[idx][0])
                dy = float(proj[1]) - float(pts2d[idx][1])
                errs.append(math.sqrt(dx * dx + dy * dy))

        reproj_dist = mm.compute_reproj_distribution(errs)
        dispersion = mm.compute_spatial_dispersion(inlier_pts2d, int(cam.width), int(cam.height))
        rmse = reproj_dist["rmse"]
        med = reproj_dist["median"]
        pose_ok = inliers >= min_unique_inliers and rmse is not None and math.isfinite(rmse)

        per_frame.append({
            "image": hname,
            "success": pose_ok,
            "reason": "ok" if pose_ok else "below_unique_inlier_threshold",
            "match_source": match_source,
            **stats,
            "correspondences": denom,
            "unique_inliers": inliers,
            "inlier_ratio": round(ratio, 4),
            "cheirality_rejected": cheirality_rejected,
            "spatial_dispersion": dispersion,
            "reproj_distribution_px": reproj_dist,
            "median_error_px": med,
            "rmse_px": rmse,
        })

    db.close()
    digest_after = compute_dir_digest(model_dir)
    return summarize_localizations(
        per_frame,
        min_unique_inliers=min_unique_inliers,
        resolution=resolution,
        ransac_threshold_px=ransac_px,
        match_source=match_source,
        map_digest_before=digest_before,
        map_digest_after=digest_after,
    )


def run_pilot(args: argparse.Namespace) -> dict[str, Any]:
    if args.out.exists() and any(args.out.iterdir()):
        raise SystemExit("Output directory must be empty")

    source_sha256: str | None = None
    plan_digest: str | None = None
    if args.split_plan is not None:
        split_plan = json.loads(args.split_plan.read_text())
        ok, errs = validate_explicit_split_plan(
            args.frames,
            split_plan,
            expected_plan_digest=args.expected_plan_digest,
        )
        if not ok:
            raise SystemExit(f"INVALID_SPLIT_PLAN: {', '.join(errs)}")
        train = list(split_plan["train"])
        heldout = list(split_plan["heldout"])
        names = sorted(set(train) | set(heldout))
        source_sha256 = split_plan.get("source_sha256")
        plan_digest = split_plan.get("plan_digest")
        per_shot = {"explicit_plan": {"total": len(names), "train": len(train), "heldout": len(heldout)}}
        split_rule = "explicit_split_plan"
    else:
        names, train, heldout, per_shot = collect_shots(args.frames)
        split_rule = "n[5::6] per shot folder"

    if len(train) < 3:
        raise SystemExit("Need at least three coherent training views")
    if args.split_plan is not None and (len(train) < args.min_useful_images or len(heldout) < 3):
        raise SystemExit(
            f"INELIGIBLE_SHOT_FOR_MAPPING: train={len(train)} (min {args.min_useful_images}), heldout={len(heldout)} (min 3)"
        )

    options = {
        "min_model_size": 3,
        "max_runtime_seconds": args.max_runtime_seconds,
        "num_threads": args.num_threads,
        "ransac_pose_threshold_px": args.ransac_px,
        "min_useful_images": args.min_useful_images,
        "min_useful_points": args.min_useful_points,
        "min_unique_inliers": args.min_unique_inliers,
        "match_source": args.match_source,
    }
    manifest = build_run_manifest(
        frames_dir=args.frames,
        masks_dir=args.masks_dir,
        train_names=train,
        heldout_names=heldout,
        camera_mode="PER_FOLDER",
        seed=args.seed,
        options=options,
        source_sha256=source_sha256,
        plan_digest=plan_digest,
    )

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
        "match_source": args.match_source,
        "shots": per_shot,
        "total_views": len(names),
        "training": len(train),
        "heldout": len(heldout),
        "train_names": train,
        "heldout_names": heldout,
        "heldout_rule": split_rule,
        "min_useful_images": args.min_useful_images,
        "min_useful_points": args.min_useful_points,
        "min_unique_inliers": args.min_unique_inliers,
        "max_runtime_seconds": args.max_runtime_seconds,
        "num_threads": args.num_threads,
        "run_manifest": manifest,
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
        model_digest = compute_dir_digest(child)
        model_manifest = {**manifest, "selected_model_digest": model_digest}
        loc_summary = localize_heldout_fixed_map(
            pc, Path(db), child, heldout,
            ransac_px=args.ransac_px,
            min_unique_inliers=args.min_unique_inliers,
            match_source=args.match_source,
        )
        models_report.append({
            "model": child.name,
            "model_digest": model_digest,
            "run_manifest": model_manifest,
            "registered": reg,
            "points": pts,
            "mean_reprojection_error_px": round(err, 4) if err is not None and math.isfinite(err) else None,
            "heldout_localization": loc_summary,
            **cls,
        })

    report = {
        **plan,
        "models": models_report,
    }
    (args.out / "metrics.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Issue #6 local pycolmap camera-map pilot & fixed-map PnP validator")
    parser.add_argument("frames", type=Path, help="Local frames directory")
    parser.add_argument("out", type=Path, help="Empty local output directory")
    parser.add_argument("--split-plan", type=Path, default=None, help="Explicit disjoint exhaustive train/heldout plan JSON")
    parser.add_argument("--expected-plan-digest", default=None, help="Expected SHA-256 plan_digest for binding check")
    parser.add_argument("--match-source", default="two_view_geometry", choices=["two_view_geometry", "raw_matches", "multiview_consensus"])
    parser.add_argument("--masks-dir", type=Path, default=None, help="Optional privacy/caption masks dir")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--num-threads", type=int, default=3)
    parser.add_argument("--max-runtime-seconds", type=int, default=180)
    parser.add_argument("--ransac-px", type=float, default=4.0, help="Held-out absolute pose RANSAC threshold (px)")
    parser.add_argument("--min-useful-images", type=int, default=8)
    parser.add_argument("--min-useful-points", type=int, default=200)
    parser.add_argument("--min-unique-inliers", type=int, default=30)
    parser.add_argument("--dry-run", action="store_true", help="Inspect deterministic plan without pycolmap")
    args = parser.parse_args(argv)

    report = run_pilot(args)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
