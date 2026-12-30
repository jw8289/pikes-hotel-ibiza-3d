#!/usr/bin/env python3
"""
Synthetic adversarial checks for descriptor_diagnostic.py
(GitHub issue #6, comment 8223822856).
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import descriptor_diagnostic as dd  # noqa: E402
import multiview_matcher as mm  # noqa: E402


class TestDescriptorDiagnostic(unittest.TestCase):
    def test_descriptor_blob_validation_rejects_mismatch_and_nonfinite(self) -> None:
        self.assertFalse(dd.validate_descriptor_blob(None, 5)["valid"])
        self.assertFalse(dd.validate_descriptor_blob([[0.0] * 128] * 4, expected_rows=5)["valid"])
        self.assertFalse(dd.validate_descriptor_blob([[0.0] * 64] * 5, expected_rows=5)["valid"])
        bad = [[0.0] * 128]
        bad[0][3] = math.nan
        res = dd.validate_descriptor_blob(bad, expected_rows=1)
        self.assertFalse(res["valid"])
        self.assertEqual(res["reason"], "non_finite_descriptor_values")
        self.assertTrue(dd.validate_descriptor_blob([[1.0] * 128] * 2, expected_rows=2)["valid"])

    def test_lowe_ratio_and_mutual_matching_rejects_ties_and_non_mutual(self) -> None:
        q = [[1.0, 0.0], [5.0, 0.0], [10.0, 0.0]]
        t = [[1.05, 0.0], [5.0, 0.0], [10.0, 0.0], [10.0, 0.0]]  # t[2] and t[3] tie for q[2]
        matches, stats = dd.match_descriptors_lowe_mutual_py(q, t, lowe_ratio_thresh=0.80)
        matched_pairs = [(m["kp2d_idx"], m["train_kp_idx"]) for m in matches]
        self.assertEqual(matched_pairs, [(0, 0), (1, 1)])
        self.assertEqual(stats["ratio_or_tie_rejected"], 1)  # tied q[2] rejected

    def test_tvg_record_classification_distinguishes_empty_and_absent(self) -> None:
        self.assertEqual(dd.classify_tvg_record(False, None, 0), "absent_row")
        self.assertEqual(dd.classify_tvg_record(True, "UNCALIBRATED", 0), "empty_inliers:UNCALIBRATED")
        self.assertEqual(dd.classify_tvg_record(True, "CALIBRATED", 45), "valid_inliers:CALIBRATED")

    def test_hard_stop_verdict_withholds_below_0_50(self) -> None:
        low = dd.evaluate_hard_stop_verdict({"localization_rate": 0.80, "median_inlier_ratio": 0.1142})
        self.assertTrue(low["hard_stop_triggered"])
        self.assertEqual(low["status"], "WITHHELD_HARD_STOP")
        self.assertFalse(low["ratio_gate_ok"])
        self.assertTrue(low["rate_gate_ok"])

        good = dd.evaluate_hard_stop_verdict({"localization_rate": 0.80, "median_inlier_ratio": 0.62})
        self.assertFalse(good["hard_stop_triggered"])
        self.assertEqual(good["status"], "CANDIDATE_ELIGIBLE_FOR_NEXT_GATE")

    def test_repeat_support_inflation_blocked_with_real_descriptors(self) -> None:
        obs = [
            {"kp2d_idx": 0, "point3d_id": 1, "train_image_id": 9, "desc_dist": 0.1, "second_best_dist": 0.9, "mutual_ok": True},
            {"kp2d_idx": 0, "point3d_id": 1, "train_image_id": 9, "desc_dist": 0.08, "second_best_dist": 0.9, "mutual_ok": True},
        ]
        m, stats = mm.build_multiview_correspondences(obs, min_support_images=2)
        self.assertEqual(len(m), 0)
        self.assertEqual(stats["one_view_unsupported_rejects"], 1)


if __name__ == "__main__":
    unittest.main()
