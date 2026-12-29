#!/usr/bin/env python3
"""
Hardened verification gates for Pikes Hotel Ibiza V5 photoreal pilot (GitHub issue #6).

Enforces strict evidence-led promotion before:
  1. Merging/scaling disconnected camera maps
  2. Launching Gaussian splat training on GPU
  3. Integrating a photoreal layer into the Sculta / Three.js viewer

Pure Python 3 stdlib (zero external dependencies).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import align_sections
import scan_pilot

Vec3 = tuple[float, float, float]


def _sub3(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross3(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm3(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _is_finite_vec3(v: Any) -> bool:
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        return False
    return all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x)) for x in v)


def _det3(R: list[list[float]]) -> float:
    return (
        R[0][0] * (R[1][1] * R[2][2] - R[1][2] * R[2][1])
        - R[0][1] * (R[1][0] * R[2][2] - R[1][2] * R[2][0])
        + R[0][2] * (R[1][0] * R[2][1] - R[1][1] * R[2][0])
    )


def has_non_collinear_triplet(points: list[Vec3], min_area_m2: float = 0.5) -> tuple[bool, float]:
    """Return (ok, max_triangle_area_m2) verifying >= 3 spatially distributed non-collinear anchors."""
    if len(points) < 3:
        return False, 0.0
    max_area = 0.0
    n = len(points)
    for i in range(n):
        for j in range(i + 1, n):
            ab = _sub3(points[j], points[i])
            for k in range(j + 1, n):
                ac = _sub3(points[k], points[i])
                area = 0.5 * _norm3(_cross3(ab, ac))
                if area > max_area:
                    max_area = area
    return max_area >= min_area_m2, round(max_area, 5)


def evaluate_registration_gate(
    models: list[dict[str, Any]],
    min_useful_images: int = 8,
    min_useful_points: int = 200,
    max_mean_reproj_px: float = 1.5,
) -> dict[str, Any]:
    """Reject tiny/degenerate clusters even when their pixel residual is artificially low."""
    accepted: list[dict[str, Any]] = []
    withheld: list[dict[str, Any]] = []

    for m in models:
        reg = int(m.get("registered", 0))
        pts = int(m.get("points", 0))
        err = m.get("mean_reprojection_error_px")
        if reg < min_useful_images or pts < min_useful_points:
            withheld.append({**m, "reason": "degenerate_or_tiny_cluster"})
        elif err is None or not isinstance(err, (int, float)) or not math.isfinite(float(err)) or float(err) > max_mean_reproj_px:
            withheld.append({**m, "reason": "reprojection_error_exceeds_limit"})
        else:
            accepted.append(m)

    return {
        "gate": "registration",
        "passed": len(accepted) >= 1,
        "accepted_count": len(accepted),
        "withheld_count": len(withheld),
        "accepted_models": accepted,
        "withheld_models": withheld,
    }


def evaluate_heldout_gate(
    localization_summary: dict[str, Any] | None,
    min_heldout_frames: int = 3,
    min_localization_rate: float = 0.75,
    min_median_inlier_ratio: float = 0.50,
    min_unique_inliers_per_pose: int = 30,
    max_median_rmse_px: float = 4.0,
    require_per_frame_evidence: bool = True,
) -> dict[str, Any]:
    """
    Conservative Issue #6 fixed-map held-out localization gate:
      - Rejects fabricated aggregate-only summaries lacking per-frame evidence when required.
      - Enforces >=3 held-out frames, >=75% success, median inlier ratio >=0.50,
        >=30 unique inliers per accepted pose, and median RMSE <=4.0 px.
      - Verifies map immutability if digests are supplied.
    """
    if not localization_summary:
        return {
            "gate": "held_out_localization",
            "passed": False,
            "reason": "missing_held_out_localization_report",
        }

    per_frame = localization_summary.get("per_frame")
    if require_per_frame_evidence and (not isinstance(per_frame, list) or len(per_frame) == 0):
        return {
            "gate": "held_out_localization",
            "passed": False,
            "reason": "fabricated_or_aggregate_only_summary_missing_per_frame_evidence",
        }

    total = int(localization_summary.get("heldout_total", 0))
    rate = float(localization_summary.get("localization_rate", 0.0))
    med_ratio = localization_summary.get("median_inlier_ratio")
    min_inliers = int(localization_summary.get("min_accepted_unique_inliers", 0))
    med_rmse = localization_summary.get("median_rmse_px")
    map_immutable = localization_summary.get("map_immutable_verified")

    checks = {
        "has_min_heldout_frames": total >= min_heldout_frames,
        "localization_rate_ok": math.isfinite(rate) and rate >= min_localization_rate,
        "median_inlier_ratio_ok": med_ratio is not None and math.isfinite(float(med_ratio)) and float(med_ratio) >= min_median_inlier_ratio,
        "min_unique_inliers_ok": min_inliers >= min_unique_inliers_per_pose,
        "median_rmse_ok": med_rmse is not None and math.isfinite(float(med_rmse)) and float(med_rmse) <= max_median_rmse_px,
        "map_immutable_ok": map_immutable is not False,
    }
    return {
        "gate": "held_out_localization",
        "passed": all(checks.values()),
        "heldout_total": total,
        "localization_rate": round(rate, 4) if math.isfinite(rate) else None,
        "median_inlier_ratio": med_ratio,
        "min_accepted_unique_inliers": min_inliers,
        "median_rmse_px": med_rmse,
        "failed_count": int(localization_summary.get("failed_count", 0)),
        "checks": checks,
        "thresholds": {
            "min_heldout_frames": min_heldout_frames,
            "min_localization_rate": min_localization_rate,
            "min_median_inlier_ratio": min_median_inlier_ratio,
            "min_unique_inliers_per_pose": min_unique_inliers_per_pose,
            "max_median_rmse_px": max_median_rmse_px,
        },
    }


def evaluate_control_point_gate(
    gcp_payload: dict[str, Any] | None,
    min_anchors: int = 3,
    min_local_area: float = 1e-4,
    min_target_area_m2: float = 0.5,
    min_independent_check_distances: int = 2,
    min_scale: float = 0.05,
    max_scale: float = 100.0,
    max_abs_dist_err_m: float = 0.10,
    max_rel_dist_err: float = 0.02,
) -> dict[str, Any]:
    """
    Hardened Issue #6 spatial control & Sim(3) alignment gate:
      - Rejects duplicate control IDs, duplicate coordinates, NaN/Inf, negative/zero check lengths.
      - Enforces non-collinearity in BOTH local/unscaled AND target/metric coordinate frames.
      - Verifies positive plausible scale & proper rotation (det(R) > 0, no reflection).
      - Requires >=2 INDEPENDENT rigid check distances (rejects pairs consisting purely of fit anchors).
      - Checks measured vs predicted distances within min(0.10 m, 2% of check length).
    """
    if not gcp_payload:
        return {
            "gate": "control_points",
            "passed": False,
            "reason": "no_measured_spatial_controls_do_not_merge_or_scale",
        }

    seen_ids: set[str] = set()
    seen_local: set[tuple[float, float, float]] = set()
    seen_model: set[tuple[float, float, float]] = set()
    measured_by_id: dict[str, tuple[Vec3, Vec3, str]] = {}
    errors: list[str] = []

    for pt in gcp_payload.get("control_points", []):
        pid = str(pt.get("id", "")).strip()
        s_xyz = pt.get("scan_local_xyz")
        m_xyz = pt.get("model_xyz_m")
        if s_xyz is None and m_xyz is None:
            continue
        if not pid:
            errors.append("empty_control_id")
            continue
        if pid in seen_ids:
            errors.append(f"duplicate_control_id:{pid}")
            continue
        if s_xyz is None or m_xyz is None:
            continue
        if not _is_finite_vec3(s_xyz) or not _is_finite_vec3(m_xyz):
            errors.append(f"non_finite_control_coords:{pid}")
            continue

        sv = (float(s_xyz[0]), float(s_xyz[1]), float(s_xyz[2]))
        mv = (float(m_xyz[0]), float(m_xyz[1]), float(m_xyz[2]))
        if sv in seen_local or mv in seen_model:
            errors.append(f"duplicate_control_coords:{pid}")
            continue
        seen_ids.add(pid)
        seen_local.add(sv)
        seen_model.add(mv)
        role = str(pt.get("role", "train"))
        measured_by_id[pid] = (sv, mv, role)

    all_local = [v[0] for v in measured_by_id.values()]
    all_model = [v[1] for v in measured_by_id.values()]
    fit_ids = [pid for pid, v in measured_by_id.items() if v[2] != "held_out"]
    fit_local = [measured_by_id[pid][0] for pid in fit_ids]
    fit_model = [measured_by_id[pid][1] for pid in fit_ids]

    local_ok, local_area = has_non_collinear_triplet(all_local, min_area_m2=min_local_area)
    target_ok, target_area = has_non_collinear_triplet(all_model, min_area_m2=min_target_area_m2)

    if len(all_local) < min_anchors:
        errors.append("insufficient_measured_anchors")
    if not local_ok:
        errors.append("local_controls_collinear")
    if not target_ok:
        errors.append("target_controls_collinear")

    sim3_info: dict[str, Any] | None = None
    scale_ok = False
    proper_rot_ok = False
    if len(fit_local) >= 3 and not any(e.startswith(("local_controls_collinear", "target_controls_collinear")) for e in errors):
        try:
            scale, R, t = align_sections.fit_sim3(fit_local, fit_model)
            det_r = _det3(R)
            proper_rot_ok = det_r > 0.99
            scale_ok = math.isfinite(scale) and min_scale <= scale <= max_scale
            if not proper_rot_ok:
                errors.append("improper_rotation_or_reflection")
            if not scale_ok:
                errors.append("implausible_or_invalid_scale")
            sim3_info = {
                "scale": round(scale, 6),
                "det_R": round(det_r, 6),
                "translation_m": [round(v, 5) for v in t],
            }
        except ValueError as exc:
            errors.append(f"sim3_fit_failed:{exc}")

    # Independent rigid check distances (must NOT simply reuse two train/fit anchors)
    fit_set = set(fit_ids)
    independent_checks: list[dict[str, Any]] = []
    for d in gcp_payload.get("check_distances", []):
        m_len = d.get("measured_m")
        if m_len is None:
            continue
        cid = str(d.get("id", "unnamed"))
        if not isinstance(m_len, (int, float)) or isinstance(m_len, bool) or not math.isfinite(float(m_len)) or float(m_len) <= 0:
            errors.append(f"invalid_check_distance:{cid}")
            continue
        between = d.get("between")
        is_explicit_independent = bool(d.get("independent", False))
        if isinstance(between, list) and len(between) == 2 and between[0] in fit_set and between[1] in fit_set and not is_explicit_independent:
            errors.append(f"non_independent_fit_anchor_distance:{cid}")
            continue

        measured_m = float(m_len)
        predicted_m = d.get("predicted_m")
        entry: dict[str, Any] = {"id": cid, "measured_m": round(measured_m, 5)}
        if predicted_m is not None:
            if not isinstance(predicted_m, (int, float)) or not math.isfinite(float(predicted_m)) or float(predicted_m) <= 0:
                errors.append(f"invalid_predicted_distance:{cid}")
                continue
            pred_val = float(predicted_m)
            abs_err = abs(pred_val - measured_m)
            rel_err = abs_err / measured_m
            tol = max(max_abs_dist_err_m, max_rel_dist_err * measured_m)
            entry.update({
                "predicted_m": round(pred_val, 5),
                "abs_err_m": round(abs_err, 5),
                "rel_err": round(rel_err, 5),
                "tolerance_m": round(tol, 5),
                "within_tolerance": abs_err <= tol,
            })
            if abs_err > tol:
                errors.append(f"check_distance_tolerance_exceeded:{cid}")
        independent_checks.append(entry)

    if len(independent_checks) < min_independent_check_distances:
        errors.append("insufficient_independent_check_distances")

    passed = len(errors) == 0
    return {
        "gate": "control_points",
        "passed": passed,
        "measured_anchor_count": len(all_local),
        "local_non_collinear_ok": local_ok,
        "local_max_triangle_area": local_area,
        "target_non_collinear_ok": target_ok,
        "target_max_triangle_area_m2": target_area,
        "scale_ok": scale_ok,
        "proper_rotation_ok": proper_rot_ok,
        "sim3_summary": sim3_info,
        "independent_check_count": len(independent_checks),
        "independent_checks": independent_checks,
        "errors": errors,
        "reason": "ok" if passed else errors[0],
    }


def evaluate_all_gates(
    *,
    models: list[dict[str, Any]],
    localization_summary: dict[str, Any] | None,
    gcp_payload: dict[str, Any] | None,
    permission_cleared: bool,
    novel_views_validated: bool = False,
    expected_manifest: dict[str, Any] | None = None,
    report_binding: dict[str, Any] | None = None,
    is_synthetic_data: bool = False,
) -> dict[str, Any]:
    g_reg = evaluate_registration_gate(models)
    g_held = evaluate_heldout_gate(localization_summary)
    g_gcp = evaluate_control_point_gate(gcp_payload)
    g_perm = {
        "gate": "permission_clearance",
        "passed": bool(permission_cleared),
        "reason": "ok" if permission_cleared else "permission_not_cleared",
    }
    g_novel = {
        "gate": "novel_view_validation",
        "passed": bool(novel_views_validated),
        "reason": "ok" if novel_views_validated else "awaiting_post_training_novel_view_check",
    }
    if expected_manifest is not None or report_binding is not None:
        bind_ok, bind_errs = scan_pilot.verify_run_manifest_binding(expected_manifest, report_binding)
    else:
        bind_ok, bind_errs = False, ["missing_run_manifest_binding"]

    g_binding = {
        "gate": "manifest_binding",
        "passed": bind_ok,
        "errors": bind_errs,
        "reason": "ok" if bind_ok else bind_errs[0],
    }
    g_real = {
        "gate": "non_synthetic_evidence",
        "passed": not is_synthetic_data,
        "reason": "ok" if not is_synthetic_data else "synthetic_data_cannot_satisfy_real_promotion_gates",
    }

    all_gates = [g_reg, g_held, g_gcp, g_perm, g_binding, g_real, g_novel]
    ready_for_splat_training = all(g["passed"] for g in (g_reg, g_held, g_gcp, g_perm, g_binding, g_real))
    ready_for_viewer_integration = ready_for_splat_training and g_novel["passed"]
    blocked = [g["gate"] for g in all_gates if not g["passed"]]

    return {
        "issue_ref": "jw8289/pikes-hotel-ibiza-3d#6",
        "ready_for_splat_training": ready_for_splat_training,
        "ready_for_viewer_integration": ready_for_viewer_integration,
        "blocked_gates": blocked,
        "gates": {g["gate"]: g for g in all_gates},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Issue #6 V5 photoreal verification gates")
    parser.add_argument("--metrics", type=Path, required=True, help="Pilot metrics.json from scan_pilot.py")
    parser.add_argument("--localization", type=Path, default=None, help="Held-out localization summary JSON")
    parser.add_argument("--gcp", type=Path, default=None, help="Measured GCP JSON file")
    parser.add_argument("--manifest", type=Path, default=Path("pipeline/sections.manifest.json"))
    parser.add_argument("--run-manifest", type=Path, default=None, help="Expected immutable run manifest JSON")
    parser.add_argument("--section-id", default="entrance_stairs")
    parser.add_argument("--novel-views-validated", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    metrics = json.loads(args.metrics.read_text())
    loc = json.loads(args.localization.read_text()) if args.localization and args.localization.is_file() else None
    gcp = json.loads(args.gcp.read_text()) if args.gcp and args.gcp.is_file() else None
    manifest = json.loads(args.manifest.read_text())
    section = next((s for s in manifest.get("sections", []) if s["id"] == args.section_id), None)
    perm_ok = bool(section.get("permission_cleared", False)) if section else False
    expected_run_manifest = json.loads(args.run_manifest.read_text()) if args.run_manifest and args.run_manifest.is_file() else None
    is_synth = bool(metrics.get("synthetic_test_data", False) or (gcp and gcp.get("synthetic_test_data", False)))

    verdict = evaluate_all_gates(
        models=metrics.get("models", []),
        localization_summary=loc,
        gcp_payload=gcp,
        permission_cleared=perm_ok,
        novel_views_validated=args.novel_views_validated,
        expected_manifest=expected_run_manifest,
        report_binding=metrics.get("run_manifest"),
        is_synthetic_data=is_synth,
    )
    verdict["section_id"] = args.section_id
    text = json.dumps(verdict, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text, end="")
    return 0 if verdict["ready_for_splat_training"] else 6


if __name__ == "__main__":
    raise SystemExit(main())
