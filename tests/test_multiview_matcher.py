#!/usr/bin/env python3
"""
Deterministic synthetic & adversarial regressions for multiview_matcher.py
(GitHub issue #6, comment 8223189667).
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import multiview_matcher as mm  # noqa: E402
import scan_pilot  # noqa: E402


class TestMultiviewMatcher(unittest.TestCase):
    def test_repeated_observations_same_image_do_not_inflate_support(self) -> None:
        obs = [
            {"kp2d_idx": 1, "point3d_id": 100, "train_image_id": 7, "desc_dist": 0.2},
            {"kp2d_idx": 1, "point3d_id": 100, "train_image_id": 7, "desc_dist": 0.15},
            {"kp2d_idx": 1, "point3d_id": 100, "train_image_id": 7, "desc_dist": 0.10},
        ]
        matches, stats = mm.build_multiview_correspondences(obs, min_support_images=2)
        self.assertEqual(len(matches), 0)
        self.assertEqual(stats["one_view_unsupported_rejects"], 1)
        self.assertEqual(stats["support_image_count_histogram"], {"1": 1})

    def test_disagreeing_track_ids_rejected_as_ambiguity(self) -> None:
        obs = [
            {"kp2d_idx": 5, "point3d_id": 200, "train_image_id": 1, "desc_dist": 0.2},
            {"kp2d_idx": 5, "point3d_id": 200, "train_image_id": 2, "desc_dist": 0.25},
            {"kp2d_idx": 5, "point3d_id": 201, "train_image_id": 3, "desc_dist": 0.22},
            {"kp2d_idx": 5, "point3d_id": 201, "train_image_id": 4, "desc_dist": 0.21},
        ]
        matches, stats = mm.build_multiview_correspondences(obs, min_support_images=2)
        self.assertEqual(len(matches), 0)
        self.assertEqual(stats["ambiguity_rejects"], 2)

    def test_duplicate_keypoints_and_3d_tracks_enforce_one_to_one(self) -> None:
        obs = [
            {"kp2d_idx": 1, "point3d_id": 50, "train_image_id": 1, "desc_dist": 0.1},
            {"kp2d_idx": 1, "point3d_id": 50, "train_image_id": 2, "desc_dist": 0.2},
            {"kp2d_idx": 1, "point3d_id": 50, "train_image_id": 3, "desc_dist": 0.3},
            {"kp2d_idx": 2, "point3d_id": 50, "train_image_id": 4, "desc_dist": 0.1},
            {"kp2d_idx": 2, "point3d_id": 50, "train_image_id": 5, "desc_dist": 0.2},
        ]
        matches, stats = mm.build_multiview_correspondences(obs, min_support_images=2)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["kp2d_idx"], 1)  # 3 supporting images beats 2
        self.assertEqual(stats["one_to_one_conflicts_dropped"], 1)

    def test_flat_and_missing_descriptors_marked_unavailable(self) -> None:
        flat = [{"kp2d_idx": 1, "point3d_id": 10, "train_image_id": 1, "desc_dist": 0.0},
                {"kp2d_idx": 1, "point3d_id": 10, "train_image_id": 2, "desc_dist": 0.0}]
        self.assertEqual(mm.classify_descriptor_availability(flat), "unavailable_flat")

        missing = [{"kp2d_idx": 1, "point3d_id": 10, "train_image_id": 1}]
        self.assertEqual(mm.classify_descriptor_availability(missing), "unavailable_missing")

        avail = [{"kp2d_idx": 1, "point3d_id": 10, "train_image_id": 1, "desc_dist": 0.1},
                 {"kp2d_idx": 1, "point3d_id": 10, "train_image_id": 2, "desc_dist": 0.4}]
        self.assertEqual(mm.classify_descriptor_availability(avail), "available")

    def test_lowe_ratio_and_mutual_rejection_when_available(self) -> None:
        obs = [
            {"kp2d_idx": 1, "point3d_id": 10, "train_image_id": 1, "desc_dist": 0.1, "second_best_dist": 0.5, "mutual_ok": True},
            {"kp2d_idx": 1, "point3d_id": 10, "train_image_id": 2, "desc_dist": 0.45, "second_best_dist": 0.5, "mutual_ok": True},  # ratio 0.9 > 0.8
            {"kp2d_idx": 1, "point3d_id": 10, "train_image_id": 3, "desc_dist": 0.2, "second_best_dist": 0.5, "mutual_ok": False},  # non-mutual
        ]
        matches, stats = mm.build_multiview_correspondences(obs, min_support_images=2)
        self.assertEqual(len(matches), 0)
        self.assertEqual(stats["descriptor_status"], "available")
        self.assertEqual(stats["descriptor_ratio_or_mutual_rejects"], 2)
        self.assertEqual(stats["one_view_unsupported_rejects"], 1)

    def test_zero_candidate_disjoint_diagnosis(self) -> None:
        self.assertEqual(
            mm.diagnose_zero_candidate_frame(in_database=False, keypoint_count=0, raw_pair_records_with_registered=0, inlier_pair_records_with_registered=0, raw_pair_pool=0),
            "missing_in_database",
        )
        self.assertEqual(
            mm.diagnose_zero_candidate_frame(in_database=True, keypoint_count=0, raw_pair_records_with_registered=0, inlier_pair_records_with_registered=0, raw_pair_pool=0),
            "feature_extraction_empty",
        )
        self.assertEqual(
            mm.diagnose_zero_candidate_frame(in_database=True, keypoint_count=5000, raw_pair_records_with_registered=0, inlier_pair_records_with_registered=0, raw_pair_pool=0),
            "no_registered_pair_records",
        )
        self.assertEqual(
            mm.diagnose_zero_candidate_frame(in_database=True, keypoint_count=5000, raw_pair_records_with_registered=5, inlier_pair_records_with_registered=0, raw_pair_pool=0),
            "no_two_view_inlier_geometry",
        )
        self.assertEqual(
            mm.diagnose_zero_candidate_frame(in_database=True, keypoint_count=5000, raw_pair_records_with_registered=5, inlier_pair_records_with_registered=2, raw_pair_pool=12),
            "all_matches_invalid_or_filtered",
        )
        self.assertEqual(
            mm.diagnose_zero_candidate_frame(in_database=True, keypoint_count=5000, raw_pair_records_with_registered=5, inlier_pair_records_with_registered=2, raw_pair_pool=0),
            "unknown",
        )

    def test_spatial_dispersion_distinguishes_patch_vs_spread(self) -> None:
        patch = mm.compute_spatial_dispersion([[10, 10], [20, 20], [30, 15]], 1920, 1080)
        spread = mm.compute_spatial_dispersion([[100, 100], [1800, 100], [100, 1000], [1800, 1000]], 1920, 1080)
        self.assertEqual(patch["grid_occupied"], 1)
        self.assertLess(patch["bbox_area_frac"], 0.01)
        self.assertEqual(spread["grid_occupied"], 4)
        self.assertGreater(spread["bbox_area_frac"], 0.70)

    def test_reproj_distribution(self) -> None:
        d = mm.compute_reproj_distribution([0.5, 1.0, 1.5, 2.0, 3.0])
        self.assertEqual(d["min"], 0.5)
        self.assertEqual(d["median"], 1.5)
        self.assertEqual(d["max"], 3.0)
        self.assertGreater(d["p95"], d["median"])

    def test_reversed_pair_orientation_and_fail_closed_digest(self) -> None:
        self.assertEqual(scan_pilot.orient_pair_indices(10, 2, [(1, 9)]), [(9, 1)])
        m1 = {"frames_digest": "a" * 64, "masks_digest": None, "train_split_digest": "b" * 64,
              "heldout_split_digest": "c" * 64, "selected_model_digest": "d" * 64,
              "validator_digest": "e" * 64, "random_seed": 42, "plan_digest": "p" * 64}
        m2 = {**m1, "plan_digest": "q" * 64}
        ok, errs = scan_pilot.verify_run_manifest_binding(m1, m2)
        self.assertFalse(ok)
        self.assertIn("mismatch_plan_digest", errs)


if __name__ == "__main__":
    unittest.main()
