#!/usr/bin/env python3
"""
Verification gates for Pikes Hotel Ibiza V5 photoreal pilot (GitHub issue #6).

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
import sys
from pathlib import Path
from typing import Any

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
        elif err is None or not math.isfinite(float(err)) or float(err) > max_mean_reproj_px:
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
    min_localization_rate: float = 0.75,
    max_median_rmse_px: float = 4.0,
) -> dict[str, Any]:
    """Gate on fixed-map held-out pose localization (4px RANSAC threshold, failures preserved)."""
    if not localization_summary:
        return {
            "gate": "held_out_localization",
            "passed": False,
            "reason": "missing_held_out_localization_report",
        }
    total = int(localization_summary.get("heldout_total", 0))
    rate = float(localization_summary.get("localization_rate", 0.0))
    med_rmse = localization_summary.get("median_rmse_px")
    ok = (
        total >= 3
        and rate >= min_localization_rate
        and med_rmse is not None
        and float(med_rmse) <= max_median_rmse_px
    )
    return {
        "gate": "held_out_localization",
        "passed": ok,
        "heldout_total": total,
        "localization_rate": round(rate, 4),
        "median_rmse_px": med_rmse,
        "failed_count": int(localization_summary.get("failed_count", 0)),
        "thresholds": {
            "min_localization_rate": min_localization_rate,
            "max_median_rmse_px": max_median_rmse_px,
        },
    }


def evaluate_control_point_gate(
    gcp_payload: dict[str, Any] | None,
    min_anchors: int = 3,
    min_area_m2: float = 0.5,
    min_check_distances: int = 1,
) -> dict[str, Any]:
    """
    Issue #6 cross-map alignment gate:
      - Requires >= 3 spatially distributed non-collinear measured rigid anchors.
      - Requires independent check distance measurement(s).
      - Strictly blocks merging/scaling disconnected maps from descriptor matches alone.
    """
    if not gcp_payload:
        return {
            "gate": "control_points",
            "passed": False,
            "reason": "no_measured_spatial_controls_do_not_merge_or_scale",
        }

    measured_model_pts: list[Vec3] = []
    measured_local_pts: list[Vec3] = []
    for pt in gcp_payload.get("control_points", []):
        s_xyz = pt.get("scan_local_xyz")
        m_xyz = pt.get("model_xyz_m")
        if s_xyz is not None and m_xyz is not None:
            measured_local_pts.append((float(s_xyz[0]), float(s_xyz[1]), float(s_xyz[2])))
            measured_model_pts.append((float(m_xyz[0]), float(m_xyz[1]), float(m_xyz[2])))

    non_collinear_ok, max_area_m2 = has_non_collinear_triplet(measured_model_pts, min_area_m2=min_area_m2)
    check_dists = [
        d for d in gcp_payload.get("check_distances", [])
        if d.get("measured_m") is not None
    ]
    passed = (
        len(measured_model_pts) >= min_anchors
        and non_collinear_ok
        and len(check_dists) >= min_check_distances
    )
    return {
        "gate": "control_points",
        "passed": passed,
        "measured_anchor_count": len(measured_model_pts),
        "non_collinear_ok": non_collinear_ok,
        "max_triangle_area_m2": max_area_m2,
        "check_distance_count": len(check_dists),
        "reason": "ok" if passed else "insufficient_non_collinear_controls_or_check_distances",
    }


def evaluate_all_gates(
    *,
    models: list[dict[str, Any]],
    localization_summary: dict[str, Any] | None,
    gcp_payload: dict[str, Any] | None,
    permission_cleared: bool,
    novel_views_validated: bool = False,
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

    ready_for_splat_training = all(g["passed"] for g in (g_reg, g_held, g_gcp, g_perm))
    ready_for_viewer_integration = ready_for_splat_training and g_novel["passed"]
    all_gates = [g_reg, g_held, g_gcp, g_perm, g_novel]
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

    verdict = evaluate_all_gates(
        models=metrics.get("models", []),
        localization_summary=loc,
        gcp_payload=gcp,
        permission_cleared=perm_ok,
        novel_views_validated=args.novel_views_validated,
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
