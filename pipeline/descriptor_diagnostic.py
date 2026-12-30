#!/usr/bin/env python3
"""
Final bounded descriptor-validated diagnostic for GitHub issue #6 (comment 8223822856).

Validates actual COLMAP/pycolmap descriptor blobs (dtype, shape, row alignment, finiteness),
computes real L2 Lowe-ratio + reciprocal mutual matches, feeds them into the multiview-track
consistency matcher, inspects actual two_view_geometries configuration enums (especially
zero-candidate frames like frame_00023), logs camera model/intrinsics assumptions, and
applies a strict hard-stop verdict ('withheld_hard_stop' if still below 0.50 ratio gate).

Zero external dependencies for pure-Python validation helpers; uses NumPy only when
running on real (N, 128) descriptor arrays inside Colab/local pycolmap.
"""
from __future__ import annotations

import math
from typing import Any

import multiview_matcher as mm
import scan_pilot


def validate_descriptor_blob(descs: Any, expected_rows: int, expected_dim: int = 128) -> dict[str, Any]:
    """Validate descriptor array dtype, 2D shape, row alignment with keypoints, and finiteness."""
    if descs is None:
        return {"valid": False, "reason": "missing_descriptor_blob", "rows": 0, "dim": 0, "dtype": None}

    # Support numpy arrays or Python list-of-lists
    if hasattr(descs, "shape"):
        shape = tuple(int(x) for x in descs.shape)
        dtype = str(getattr(descs, "dtype", "unknown"))
        if len(shape) != 2:
            return {"valid": False, "reason": f"invalid_ndim:{len(shape)}", "rows": 0, "dim": 0, "dtype": dtype}
        rows, dim = shape
        if rows != expected_rows:
            return {"valid": False, "reason": f"row_count_mismatch:{rows}!={expected_rows}", "rows": rows, "dim": dim, "dtype": dtype}
        if dim != expected_dim:
            return {"valid": False, "reason": f"dim_mismatch:{dim}!={expected_dim}", "rows": rows, "dim": dim, "dtype": dtype}
        if rows == 0:
            return {"valid": False, "reason": "empty_descriptors", "rows": 0, "dim": dim, "dtype": dtype}
        try:
            import numpy as np  # type: ignore
            if not np.all(np.isfinite(descs)):
                return {"valid": False, "reason": "non_finite_descriptor_values", "rows": rows, "dim": dim, "dtype": dtype}
        except Exception:
            pass
        return {"valid": True, "reason": "ok", "rows": rows, "dim": dim, "dtype": dtype}

    # Pure Python list-of-lists fallback
    if not isinstance(descs, (list, tuple)) or len(descs) == 0:
        return {"valid": False, "reason": "empty_or_invalid_descriptors", "rows": 0, "dim": 0, "dtype": type(descs).__name__}
    rows = len(descs)
    if rows != expected_rows:
        return {"valid": False, "reason": f"row_count_mismatch:{rows}!={expected_rows}", "rows": rows, "dim": 0, "dtype": "list"}
    dims = {len(r) for r in descs if isinstance(r, (list, tuple))}
    if len(dims) != 1 or next(iter(dims)) != expected_dim:
        return {"valid": False, "reason": f"dim_mismatch:{sorted(dims)}!=[{expected_dim}]", "rows": rows, "dim": 0, "dtype": "list"}
    for r in descs:
        for v in r:
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(float(v)):
                return {"valid": False, "reason": "non_finite_descriptor_values", "rows": rows, "dim": expected_dim, "dtype": "list"}
    return {"valid": True, "reason": "ok", "rows": rows, "dim": expected_dim, "dtype": "list"}


def _l2_dist(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def match_descriptors_lowe_mutual_py(
    desc_q: list[list[float]],
    desc_t: list[list[float]],
    *,
    lowe_ratio_thresh: float = 0.80,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """
    Pure-Python reference implementation of L2 Lowe-ratio + reciprocal mutual matching.
    Rejects flat/tied nearest distances (d1 == d2 or d2 == 0).
    """
    nq, nt = len(desc_q), len(desc_t)
    if nq == 0 or nt < 2:
        return [], {"query_rows": nq, "train_rows": nt, "mutual_accepted": 0, "ratio_or_tie_rejected": 0, "non_mutual_rejected": 0}

    # Build distance matrix
    dist = [[_l2_dist(desc_q[i], desc_t[j]) for j in range(nt)] for i in range(nq)]

    # Best train index for each query
    q_best: dict[int, tuple[int, float, float]] = {}
    ratio_or_tie_rejected = 0
    for i in range(nq):
        order = sorted(range(nt), key=lambda j: (dist[i][j], j))
        j1, j2 = order[0], order[1]
        d1, d2 = dist[i][j1], dist[i][j2]
        if d2 <= 1e-12 or d1 >= d2 or (d1 / d2) > lowe_ratio_thresh:
            ratio_or_tie_rejected += 1
            continue
        q_best[i] = (j1, d1, d2)

    # Best query index for each train
    t_best: dict[int, int] = {}
    for j in range(nt):
        t_best[j] = min(range(nq), key=lambda i: (dist[i][j], i))

    accepted: list[dict[str, Any]] = []
    non_mutual = 0
    for i, (j1, d1, d2) in q_best.items():
        if t_best.get(j1) != i:
            non_mutual += 1
            continue
        accepted.append({
            "kp2d_idx": i,
            "train_kp_idx": j1,
            "desc_dist": d1,
            "second_best_dist": d2,
            "mutual_ok": True,
        })

    return accepted, {
        "query_rows": nq,
        "train_rows": nt,
        "mutual_accepted": len(accepted),
        "ratio_or_tie_rejected": ratio_or_tie_rejected,
        "non_mutual_rejected": non_mutual,
    }


def classify_tvg_record(exists_row: bool, config_name: str | None, inlier_count: int) -> str:
    """Classify a COLMAP two_view_geometries record unambiguously."""
    if not exists_row:
        return "absent_row"
    if inlier_count > 0:
        return f"valid_inliers:{config_name or 'UNKNOWN'}"
    if config_name:
        return f"empty_inliers:{config_name}"
    return "empty_inliers:UNKNOWN_CONFIG"


def evaluate_hard_stop_verdict(
    robust_summary: dict[str, Any],
    *,
    min_median_ratio: float = 0.50,
    min_localization_rate: float = 0.75,
) -> dict[str, Any]:
    """Apply Issue #6 comment 8223822856 hard-stop rule without loosening thresholds."""
    rate = float(robust_summary.get("localization_rate", 0.0) or 0.0)
    med_ratio = robust_summary.get("median_inlier_ratio")
    ratio_ok = med_ratio is not None and math.isfinite(float(med_ratio)) and float(med_ratio) >= min_median_ratio
    rate_ok = math.isfinite(rate) and rate >= min_localization_rate
    passed = ratio_ok and rate_ok
    return {
        "hard_stop_triggered": not passed,
        "status": "CANDIDATE_ELIGIBLE_FOR_NEXT_GATE" if passed else "WITHHELD_HARD_STOP",
        "median_inlier_ratio": med_ratio,
        "localization_rate": round(rate, 4),
        "ratio_gate_ok": ratio_ok,
        "rate_gate_ok": rate_ok,
        "thresholds": {"min_median_ratio": min_median_ratio, "min_localization_rate": min_localization_rate},
    }


def run_descriptor_diagnostic(
    pc: Any,
    db_path: Any,
    model_dir: Any,
    heldout_names: list[str],
    *,
    ransac_px: float = 4.0,
    min_unique_inliers: int = 30,
    min_support_images: int = 2,
    lowe_ratio_thresh: float = 0.80,
) -> dict[str, Any]:
    """
    Executable pycolmap 3.13 CPU descriptor-validated diagnostic on an already-frozen model.
    Reads real SQLite descriptor blobs, validates shape/dtype/row alignment, computes real
    L2 Lowe-ratio + mutual matches against all registered training views, inspects actual
    tvg.config enum values (especially zero-candidate frames), and verifies map immutability.
    """
    import numpy as np  # type: ignore
    from pathlib import Path

    model_dir = Path(model_dir)
    digest_before = scan_pilot.compute_dir_digest(model_dir)
    rec = pc.Reconstruction(str(model_dir))
    db = pc.Database.open(str(db_path))

    db_images = {img.name: img for img in db.read_all_images()}

    # Summarize camera model/intrinsics recorded in frozen model
    cameras_summary = []
    for cid, c in sorted(rec.cameras.items()):
        cameras_summary.append({
            "camera_id": int(cid),
            "model": str(c.model),
            "width": int(c.width),
            "height": int(c.height),
            "params": [round(float(v), 4) for v in c.params],
        })

    # Load and validate descriptor blobs for all registered training images
    train_data: dict[str, tuple[int, dict[int, int], Any, dict[str, Any]]] = {}
    for img in rec.images.values():
        kp_to_p3 = {idx: int(pt.point3D_id) for idx, pt in enumerate(img.points2D) if pt.has_point3D()}
        tdb = db_images.get(img.name)
        if tdb is None:
            continue
        kps_t = db.read_keypoints(tdb.image_id)
        descs_t = db.read_descriptors(tdb.image_id)
        val = validate_descriptor_blob(descs_t, expected_rows=len(kps_t) if kps_t is not None else 0)
        descs_f = descs_t.astype(np.float32) if val["valid"] else None
        train_data[img.name] = (int(img.image_id), kp_to_p3, descs_f, val)

    per_frame: list[dict[str, Any]] = []
    resolution: str | None = None

    for hname in heldout_names:
        himg = db_images.get(hname)
        if himg is None:
            per_frame.append({"image": hname, "success": False, "reason": "missing_in_database", "unique_inliers": 0, "inlier_ratio": 0.0, "rmse_px": None})
            continue
        cam = db.read_camera(himg.camera_id)
        if resolution is None:
            resolution = f"{cam.width}x{cam.height}"

        kps_h = db.read_keypoints(himg.image_id)
        descs_h = db.read_descriptors(himg.image_id)
        h_val = validate_descriptor_blob(descs_h, expected_rows=len(kps_h) if kps_h is not None else 0)

        # Inspect two_view_geometries config enums for ALL registered training pairs
        tvg_config_hist: dict[str, int] = {}
        for tname, (t_img_id, _kp3, _df, _tv) in train_data.items():
            tdb = db_images.get(tname)
            if tdb is None:
                continue
            has_tvg = bool(db.exists_inlier_matches(int(himg.image_id), int(tdb.image_id)))
            cfg_name = None
            inlier_cnt = 0
            if has_tvg:
                tvg = db.read_two_view_geometry(int(himg.image_id), int(tdb.image_id))
                cfg_name = str(getattr(tvg, "config", "UNKNOWN"))
                inlier_cnt = len(tvg.inlier_matches) if (tvg is not None and tvg.inlier_matches is not None) else 0
            label = classify_tvg_record(has_tvg, cfg_name, inlier_cnt)
            tvg_config_hist[label] = tvg_config_hist.get(label, 0) + 1

        if not h_val["valid"]:
            per_frame.append({
                "image": hname, "success": False, "reason": f"descriptor_unavailable:{h_val['reason']}",
                "descriptor_validation": h_val, "tvg_config_histogram": tvg_config_hist,
                "pre_pnp_candidate_count": 0, "unique_inliers": 0, "inlier_ratio": 0.0, "rmse_px": None,
            })
            continue

        # Vectorized L2 Lowe-ratio + reciprocal mutual matching per registered image (float32)
        dh = descs_h.astype(np.float32)
        dh_norm2 = np.sum(dh * dh, axis=1, keepdims=True)
        mv_obs: list[dict[str, Any]] = []
        raw_mutual_pairs = 0
        train_desc_failures = 0

        for tname, (t_img_id, kp_to_p3, dt, t_val) in train_data.items():
            if dt is None or len(dt) < 2:
                train_desc_failures += 1
                continue
            dt_norm2 = np.sum(dt * dt, axis=1, keepdims=True).T
            # Squared L2 distance matrix (N_q, N_t)
            d2 = np.maximum(dh_norm2 + dt_norm2 - 2.0 * (dh @ dt.T), 0.0)
            # Top-2 per query row
            idx2 = np.argpartition(d2, kth=1, axis=1)[:, :2]
            rows = np.arange(dh.shape[0])
            val2 = d2[rows[:, None], idx2]
            swap = val2[:, 1] < val2[:, 0]
            j1 = np.where(swap, idx2[:, 1], idx2[:, 0])
            j2 = np.where(swap, idx2[:, 0], idx2[:, 1])
            d1_s = np.sqrt(np.where(swap, val2[:, 1], val2[:, 0]))
            d2_s = np.sqrt(np.where(swap, val2[:, 0], val2[:, 1]))
            # Reciprocal mutual: best query per train col
            t_best = np.argmin(d2, axis=0)

            for h_kp in range(dh.shape[0]):
                tj = int(j1[h_kp])
                best_d = float(d1_s[h_kp])
                sec_d = float(d2_s[h_kp])
                if sec_d <= 1e-12 or best_d >= sec_d:
                    continue
                if (best_d / sec_d) > lowe_ratio_thresh:
                    continue
                if int(t_best[tj]) != h_kp:
                    continue
                raw_mutual_pairs += 1
                p3_id = kp_to_p3.get(tj)
                if p3_id is None or p3_id not in rec.points3D:
                    mv_obs.append({"kp2d_idx": h_kp, "point3d_id": -1, "train_image_id": t_img_id, "desc_dist": best_d, "second_best_dist": sec_d, "mutual_ok": True})
                    continue
                mv_obs.append({
                    "kp2d_idx": h_kp,
                    "point3d_id": p3_id,
                    "train_image_id": t_img_id,
                    "desc_dist": best_d,
                    "second_best_dist": sec_d,
                    "mutual_ok": True,
                })

        dedup, stats = mm.build_multiview_correspondences(
            mv_obs, min_support_images=min_support_images, lowe_ratio_thresh=lowe_ratio_thresh
        )
        if len(dedup) < 4:
            per_frame.append({
                "image": hname, "success": False, "reason": "insufficient_2d3d_correspondences",
                "descriptor_validation": h_val, "train_desc_failures": train_desc_failures,
                "tvg_config_histogram": tvg_config_hist, "raw_mutual_pairs": raw_mutual_pairs,
                **stats, "correspondences": len(dedup), "unique_inliers": 0, "inlier_ratio": 0.0,
                "median_error_px": None, "rmse_px": None,
            })
            continue

        pts2d = [kps_h[m["kp2d_idx"], :2].tolist() for m in dedup]
        pts3d = [rec.points3D[m["point3d_id"]].xyz.tolist() for m in dedup]
        est_opts = pc.AbsolutePoseEstimationOptions()
        est_opts.ransac.max_error = float(ransac_px)
        res = pc.estimate_and_refine_absolute_pose(pts2d, pts3d, cam, estimation_options=est_opts)

        if not res:
            per_frame.append({
                "image": hname, "success": False, "reason": "ransac_pose_rejected",
                "descriptor_validation": h_val, "tvg_config_histogram": tvg_config_hist,
                **stats, "correspondences": stats["pre_pnp_candidate_count"],
                "unique_inliers": 0, "inlier_ratio": 0.0, "median_error_px": None, "rmse_px": None,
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
                errs.append(math.hypot(float(proj[0]) - float(pts2d[idx][0]), float(proj[1]) - float(pts2d[idx][1])))

        reproj_dist = mm.compute_reproj_distribution(errs)
        dispersion = mm.compute_spatial_dispersion(inlier_pts2d, int(cam.width), int(cam.height))
        rmse = reproj_dist["rmse"]
        pose_ok = inliers >= min_unique_inliers and rmse is not None and math.isfinite(rmse)

        per_frame.append({
            "image": hname,
            "success": pose_ok,
            "reason": "ok" if pose_ok else "below_unique_inlier_threshold",
            "descriptor_validation": h_val,
            "tvg_config_histogram": tvg_config_hist,
            "raw_mutual_pairs": raw_mutual_pairs,
            **stats,
            "correspondences": denom,
            "unique_inliers": inliers,
            "inlier_ratio": round(ratio, 4),
            "cheirality_rejected": cheirality_rejected,
            "spatial_dispersion": dispersion,
            "reproj_distribution_px": reproj_dist,
            "median_error_px": reproj_dist["median"],
            "rmse_px": rmse,
        })

    db.close()
    digest_after = scan_pilot.compute_dir_digest(model_dir)
    summary = scan_pilot.summarize_localizations(
        per_frame,
        min_unique_inliers=min_unique_inliers,
        resolution=resolution,
        ransac_threshold_px=ransac_px,
        match_source="descriptor_lowe_mutual_multiview",
        map_digest_before=digest_before,
        map_digest_after=digest_after,
    )
    summary["cameras_summary"] = cameras_summary
    summary["hard_stop_verdict"] = evaluate_hard_stop_verdict(summary)
    return summary
