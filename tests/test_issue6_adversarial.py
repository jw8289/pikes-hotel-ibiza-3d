#!/usr/bin/env python3
"""
Deterministic adversarial test suite for GitHub issue #6 comments 8185624741 & 8188088196:
  - Duplicate 2D/3D matches & duplicate control IDs
  - NaN/Inf/negative distances & invalid intrinsics
  - Local-collinear / target-noncollinear controls
  - Reflection / implausible scale
  - Non-independent fit-anchor check distance & tolerance exceedance
  - Fabricated aggregate-only summary missing per-frame evidence
  - Mismatched model / split / run hash binding
  - Low inliers (<30) & low median inlier ratio (<0.50)
  - Synthetic-to-real promotion denial
  - Stage 1 LiDAR: wrong CRS/datum, wrong SHA, non-finite coords, missing class 2/6,
    explicit nodata, pool/building exclusion buffer, face bridging masked space, HOLD gate
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_DIR = ROOT / "pipeline"
sys.path.insert(0, str(PIPELINE_DIR))

import lidar_exterior_stage1 as lidar  # noqa: E402
import scan_pilot  # noqa: E402
import verification_gates  # noqa: E402


class TestAdversarialPnPAndBinding(unittest.TestCase):
    def test_duplicate_2d3d_matches_enforces_bijection(self) -> None:
        raw = [
            {"kp2d_idx": 1, "point3d_id": 100, "desc_dist": 0.4, "mutual_ok": True},
            {"kp2d_idx": 1, "point3d_id": 101, "desc_dist": 0.2, "mutual_ok": True},
            {"kp2d_idx": 2, "point3d_id": 101, "desc_dist": 0.1, "mutual_ok": True},
            {"kp2d_idx": 3, "point3d_id": 102, "desc_dist": 0.3, "mutual_ok": False},
        ]
        dedup = scan_pilot.deduplicate_2d3d_matches(raw)
        kp_ids = [m["kp2d_idx"] for m in dedup]
        p3_ids = [m["point3d_id"] for m in dedup]
        self.assertEqual(len(kp_ids), len(set(kp_ids)))
        self.assertEqual(len(p3_ids), len(set(p3_ids)))
        self.assertEqual(kp_ids, [2, 1])
        self.assertEqual(p3_ids, [101, 100])

    def test_invalid_intrinsics_rejected(self) -> None:
        self.assertFalse(scan_pilot.validate_camera_intrinsics("OPENCV", [0.0, 1000.0, 500.0, 500.0])[0])
        self.assertFalse(scan_pilot.validate_camera_intrinsics("OPENCV", [1000.0, math.nan, 500.0, 500.0])[0])
        self.assertTrue(scan_pilot.validate_camera_intrinsics("OPENCV", [1200.0, 1200.0, 960.0, 540.0])[0])

    def test_low_inliers_and_low_ratio_fail_heldout_gate(self) -> None:
        low_inliers = scan_pilot.summarize_localizations([
            {"image": "a.png", "success": True, "unique_inliers": 12, "inlier_ratio": 0.70, "rmse_px": 1.0},
            {"image": "b.png", "success": True, "unique_inliers": 15, "inlier_ratio": 0.72, "rmse_px": 1.1},
            {"image": "c.png", "success": True, "unique_inliers": 18, "inlier_ratio": 0.75, "rmse_px": 1.2},
        ], min_unique_inliers=30)
        res = verification_gates.evaluate_heldout_gate(low_inliers)
        self.assertFalse(res["passed"])
        self.assertEqual(low_inliers["localized_count"], 0)

        low_ratio = scan_pilot.summarize_localizations([
            {"image": "a.png", "success": True, "unique_inliers": 40, "inlier_ratio": 0.30, "rmse_px": 1.0},
            {"image": "b.png", "success": True, "unique_inliers": 42, "inlier_ratio": 0.35, "rmse_px": 1.1},
            {"image": "c.png", "success": True, "unique_inliers": 45, "inlier_ratio": 0.40, "rmse_px": 1.2},
        ], min_unique_inliers=30)
        res2 = verification_gates.evaluate_heldout_gate(low_ratio)
        self.assertFalse(res2["passed"])
        self.assertFalse(res2["checks"]["median_inlier_ratio_ok"])

    def test_fabricated_aggregate_summary_rejected(self) -> None:
        fake = {"heldout_total": 8, "localized_count": 8, "localization_rate": 1.0, "median_inlier_ratio": 0.9, "min_accepted_unique_inliers": 50, "median_rmse_px": 0.5}
        res = verification_gates.evaluate_heldout_gate(fake, require_per_frame_evidence=True)
        self.assertFalse(res["passed"])
        self.assertIn("per_frame", res["reason"])

    def test_mismatched_manifest_binding_rejected(self) -> None:
        base = {
            "frames_digest": "a" * 64,
            "masks_digest": None,
            "train_split_digest": "b" * 64,
            "heldout_split_digest": "c" * 64,
            "selected_model_digest": "d" * 64,
            "validator_digest": "e" * 64,
            "random_seed": 42,
        }
        tampered = {**base, "selected_model_digest": "0" * 64}
        ok, errs = scan_pilot.verify_run_manifest_binding(base, tampered)
        self.assertFalse(ok)
        self.assertIn("mismatch_selected_model_digest", errs)

    def test_synthetic_data_cannot_satisfy_real_promotion(self) -> None:
        verdict = verification_gates.evaluate_all_gates(
            models=[{"model": "0", "registered": 44, "points": 4969, "mean_reprojection_error_px": 0.5}],
            localization_summary=None,
            gcp_payload=None,
            permission_cleared=True,
            is_synthetic_data=True,
        )
        self.assertFalse(verdict["ready_for_splat_training"])
        self.assertIn("non_synthetic_evidence", verdict["blocked_gates"])


class TestAdversarialSpatialControls(unittest.TestCase):
    def test_duplicate_control_ids_and_nan_rejected(self) -> None:
        payload = {
            "control_points": [
                {"id": "A", "scan_local_xyz": [0, 0, 0], "model_xyz_m": [0, 0, 0]},
                {"id": "A", "scan_local_xyz": [1, 0, 0], "model_xyz_m": [4, 0, 0]},
                {"id": "B", "scan_local_xyz": [0, math.inf, 0], "model_xyz_m": [0, 3, 0]},
            ],
            "check_distances": [{"id": "C1", "measured_m": -1.0}],
        }
        res = verification_gates.evaluate_control_point_gate(payload)
        self.assertFalse(res["passed"])
        self.assertTrue(any("duplicate_control_id" in e for e in res["errors"]))
        self.assertTrue(any("non_finite_control_coords" in e for e in res["errors"]))
        self.assertTrue(any("invalid_check_distance" in e for e in res["errors"]))

    def test_local_collinear_target_noncollinear_rejected(self) -> None:
        payload = {
            "control_points": [
                {"id": "A", "scan_local_xyz": [0, 0, 0], "model_xyz_m": [0, 0, 0]},
                {"id": "B", "scan_local_xyz": [1, 0, 0], "model_xyz_m": [4, 0, 0]},
                {"id": "C", "scan_local_xyz": [2, 0, 0], "model_xyz_m": [0, 3, 0]},
            ],
            "check_distances": [
                {"id": "D1", "measured_m": 5.0},
                {"id": "D2", "measured_m": 6.0},
            ],
        }
        res = verification_gates.evaluate_control_point_gate(payload)
        self.assertFalse(res["passed"])
        self.assertFalse(res["local_non_collinear_ok"])
        self.assertTrue(res["target_non_collinear_ok"])

    def test_fit_anchor_pair_and_tolerance_exceedance_rejected(self) -> None:
        payload = {
            "control_points": [
                {"id": "A", "role": "train", "scan_local_xyz": [0, 0, 0], "model_xyz_m": [0, 0, 0]},
                {"id": "B", "role": "train", "scan_local_xyz": [1, 0, 0], "model_xyz_m": [4, 0, 0]},
                {"id": "C", "role": "train", "scan_local_xyz": [0, 1, 0], "model_xyz_m": [0, 3, 0]},
            ],
            "check_distances": [
                {"id": "ANCHOR_PAIR", "between": ["A", "B"], "measured_m": 4.0},
                {"id": "BAD_DIST", "between": ["X1", "X2"], "measured_m": 5.0, "predicted_m": 5.45},
            ],
        }
        res = verification_gates.evaluate_control_point_gate(payload)
        self.assertFalse(res["passed"])
        self.assertTrue(any("non_independent_fit_anchor_distance" in e for e in res["errors"]))
        self.assertTrue(any("check_distance_tolerance_exceeded" in e for e in res["errors"]))


class TestStage1Lidar(unittest.TestCase):
    def test_wrong_crs_datum_and_hash_rejected(self) -> None:
        ok, errs = lidar.verify_source_metadata(
            source_sha256="deadbeef",
            crs="EPSG:4326",
            vertical_datum="WGS84",
        )
        self.assertFalse(ok)
        self.assertIn("source_sha256_mismatch", errs)
        self.assertIn("invalid_crs:EPSG:4326", errs)
        self.assertIn("invalid_vertical_datum:WGS84", errs)

    def test_median_grid_masks_pool_and_keeps_nodata_explicit(self) -> None:
        pool_poly = [(2.0, 2.0), (6.0, 2.0), (6.0, 6.0), (2.0, 6.0)]
        returns = [
            {"x": 0.2, "y": 0.2, "z": 40.0, "classification": 2},
            {"x": 0.3, "y": 0.3, "z": 40.2, "classification": 2},
            {"x": 3.0, "y": 3.0, "z": 44.0, "classification": 2},  # inside pool -> excluded
            {"x": 1.0, "y": 1.0, "z": math.nan, "classification": 2},  # nonfinite -> rejected
            {"x": 0.2, "y": 0.2, "z": 50.0, "classification": 6},  # building -> excluded from class 2
        ]
        grid = lidar.build_median_cell_grid(returns, allowed_classes={2}, exclusion_polys=[pool_poly], exclusion_buffer_m=0.30)
        self.assertEqual(grid["supported_cell_count"], 1)
        self.assertEqual(grid["excluded_by_mask_count"], 1)
        self.assertEqual(grid["rejected_nonfinite_count"], 1)
        self.assertAlmostEqual(grid["cells"][0]["z_median"], 40.1, places=4)
        self.assertEqual(grid["nodata_representation"], "omitted_or_null_never_zero")

    def test_triangle_mesh_rejects_masked_bridge_and_long_edges(self) -> None:
        pool_poly = [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)]
        verts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.5, 1.0, 0.0)]
        res = lidar.validate_triangle_mesh(verts, [(0, 1, 2)], exclusion_polys=[pool_poly])
        self.assertFalse(res["valid"])
        self.assertTrue(any("face_bridges_masked_zone" in e for e in res["errors"]))

        long_verts = [(0.0, 0.0, 0.0), (2.5, 0.0, 0.0), (0.0, 1.0, 0.0)]
        res2 = lidar.validate_triangle_mesh(long_verts, [(0, 1, 2)], max_horiz_edge_m=1.25)
        self.assertFalse(res2["valid"])
        self.assertTrue(any("edge_too_long" in e for e in res2["errors"]))

    def test_stage1_holdout_preserves_fail_hold(self) -> None:
        res = lidar.evaluate_ground_holdout_gate(
            supported_points=261,
            total_candidate_points=4354,
            distinct_blocks=132,
            rmse_m=0.0284,
            p95_m=0.0503,
            split_seed=17,
            block_size_m=1.0,
        )
        self.assertFalse(res["passed"])
        self.assertEqual(res["status"], "FAIL/HOLD")
        self.assertFalse(res["checks"]["min_supported_points_ok"])
        self.assertFalse(res["checks"]["min_eligibility_ratio_ok"])
        self.assertTrue(res["checks"]["rmse_ok"])


if __name__ == "__main__":
    unittest.main()
