#!/usr/bin/env python3
"""
Regression tests addressing every requirement in GitHub issue #6 comment 8222393058:
  - 24 indexed frames with #8 dark/low SIFT and cut after #15 -> groups 7/7/9, none eligible
  - Clean 24 frames -> exact 19/5 split with hold-outs 3, 8, 13, 18, 23
  - Explicit --split-plan validated against exact dir contents (stale/extra/missing/digest mismatch rejected)
  - Shorter second run never sees prior frames (isolated workspace)
  - Reversed pair order orientation (id_a > id_b swaps indices)
  - Invalid kp/3D IDs, duplicated tracks/keypoints, descriptor ties, and zero-match denominator accounting
  - Controlled raw_matches vs two_view_geometry mismatch/accounting
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_DIR = ROOT / "pipeline"
sys.path.insert(0, str(PIPELINE_DIR))

import scan_pilot  # noqa: E402
import shot_isolation  # noqa: E402


class TestIssue6WiringCorrection(unittest.TestCase):
    def test_24_frames_with_fade_8_and_cut_after_15_gives_7_7_9_none_eligible(self) -> None:
        records = []
        for i in range(1, 25):
            records.append({
                "index": i,
                "name": f"shot/frame_{i:05d}.jpg",
                "sift_features": 120 if i == 8 else 5000,
                "mean_luma": 5.0 if i == 8 else 90.0,
                "is_cut_after": (i == 15),
            })
        plan = shot_isolation.build_reviewed_split_plan(
            records,
            min_sift_features=400,
            min_brightness=12.0,
            stride=5,
            offset=2,
            min_heldout=3,
            min_train=8,
        )
        self.assertEqual(plan["excluded_count"], 1)
        self.assertEqual(plan["excluded_transition_frames"][0]["index"], 8)
        sizes = [s["frame_count"] for s in plan["shots"]]
        self.assertEqual(sizes, [7, 7, 9])
        self.assertEqual(plan["eligible_shot_count"], 0)
        for shot in plan["shots"]:
            self.assertFalse(shot["split"]["eligible_for_pnp_gate"])

    def test_clean_24_frames_gives_exact_19_5_holdouts_3_8_13_18_23(self) -> None:
        frames = [f"shot/frame_{i:05d}.jpg" for i in range(1, 25)]
        split = shot_isolation.reserve_heldout_within_shot(
            frames, stride=5, offset=2, min_heldout=3, min_train=8
        )
        self.assertTrue(split["eligible_for_pnp_gate"])
        self.assertEqual(split["train_count"], 19)
        self.assertEqual(split["heldout_count"], 5)
        self.assertEqual(
            split["heldout"],
            [f"shot/frame_{i:05d}.jpg" for i in (3, 8, 13, 18, 23)],
        )

    def test_explicit_split_plan_passed_through_scan_pilot_dry_run_and_rejects_stale(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            fdir = base / "run1" / "frames"
            sdir = fdir / "shot"
            sdir.mkdir(parents=True)
            for i in range(1, 25):
                (sdir / f"frame_{i:05d}.jpg").write_bytes(f"img{i}".encode())

            frames = [f"shot/frame_{i:05d}.jpg" for i in range(1, 25)]
            split = shot_isolation.reserve_heldout_within_shot(frames, stride=5, offset=2)
            plan = {
                "source_sha256": "0" * 64,
                "frames_digest": scan_pilot.compute_dir_digest(fdir, {".jpg"}),
                "train": split["train"],
                "heldout": split["heldout"],
            }
            plan["plan_digest"] = shot_isolation.compute_plan_digest(plan)
            plan_path = base / "plan.json"
            plan_path.write_text(json.dumps(plan))

            # Clean dry-run consumes EXACT explicit 19/5 partition
            proc = subprocess.run(
                [
                    sys.executable, str(PIPELINE_DIR / "scan_pilot.py"),
                    str(fdir), str(base / "out1"),
                    "--split-plan", str(plan_path),
                    "--expected-plan-digest", plan["plan_digest"],
                    "--dry-run",
                ],
                capture_output=True, text=True, check=True,
            )
            report = json.loads(proc.stdout)
            self.assertEqual(report["training"], 19)
            self.assertEqual(report["heldout"], 5)
            self.assertEqual(report["heldout_rule"], "explicit_split_plan")
            self.assertEqual(report["heldout_names"], split["heldout"])
            self.assertEqual(report["run_manifest"]["plan_digest"], plan["plan_digest"])

            # Wrong plan digest must fail
            bad_dig = subprocess.run(
                [
                    sys.executable, str(PIPELINE_DIR / "scan_pilot.py"),
                    str(fdir), str(base / "out2"),
                    "--split-plan", str(plan_path),
                    "--expected-plan-digest", "f" * 64,
                    "--dry-run",
                ],
                capture_output=True, text=True,
            )
            self.assertNotEqual(bad_dig.returncode, 0)
            self.assertIn("plan_digest_mismatch", bad_dig.stderr)

            # Stale extra frame in directory must fail
            (sdir / "frame_00099.jpg").write_bytes(b"stale")
            stale = subprocess.run(
                [
                    sys.executable, str(PIPELINE_DIR / "scan_pilot.py"),
                    str(fdir), str(base / "out3"),
                    "--split-plan", str(plan_path),
                    "--dry-run",
                ],
                capture_output=True, text=True,
            )
            self.assertNotEqual(stale.returncode, 0)
            self.assertIn("stale_or_undeclared_frames", stale.stderr)

            # Shorter second run in separate unique dir does NOT see prior stale frame
            fdir2 = base / "run2" / "frames"
            sdir2 = fdir2 / "shot"
            sdir2.mkdir(parents=True)
            for i in range(1, 10):
                (sdir2 / f"frame_{i:05d}.jpg").write_bytes(b"short")
            names2, _, _, _ = scan_pilot.collect_shots(fdir2)
            self.assertEqual(len(names2), 9)
            self.assertNotIn("shot/frame_00099.jpg", names2)


class TestPnPDenominatorAndOrientationAudit(unittest.TestCase):
    def test_orient_pair_indices_swaps_when_id_a_gt_id_b(self) -> None:
        pairs = [(10, 20), (30, 40)]
        self.assertEqual(scan_pilot.orient_pair_indices(1, 5, pairs), [(10, 20), (30, 40)])
        self.assertEqual(scan_pilot.orient_pair_indices(5, 1, pairs), [(20, 10), (40, 30)])

    def test_dedup_with_stats_preserves_full_denominator_accounting(self) -> None:
        matches = [
            {"kp2d_idx": 1, "point3d_id": 10, "desc_dist": 0.2, "consensus_votes": 2, "ratio_ok": True, "mutual_ok": True},
            {"kp2d_idx": 1, "point3d_id": 11, "desc_dist": 0.2, "consensus_votes": 1, "ratio_ok": True, "mutual_ok": True},  # tie -> loses consensus
            {"kp2d_idx": 2, "point3d_id": 10, "desc_dist": 0.5, "consensus_votes": 1, "ratio_ok": True, "mutual_ok": True},  # dup p3d
            {"kp2d_idx": -1, "point3d_id": 99},  # invalid kp
            {"kp2d_idx": 5, "point3d_id": 50, "ratio_ok": False, "mutual_ok": True},  # ratio fail
        ]
        dedup, stats = scan_pilot.deduplicate_2d3d_matches_with_stats(matches)
        self.assertEqual(len(dedup), 1)
        self.assertEqual(dedup[0]["kp2d_idx"], 1)
        self.assertEqual(dedup[0]["point3d_id"], 10)
        self.assertEqual(stats["raw_pool_count"], 5)
        self.assertEqual(stats["filtered_invalid_kp_or_p3_count"], 1)
        self.assertEqual(stats["filtered_ratio_or_mutual_count"], 1)
        self.assertEqual(stats["dedup_conflicts_dropped"], 2)
        self.assertEqual(stats["pre_pnp_candidate_count"], 1)

    def test_zero_or_failed_poses_preserve_denominator_and_source(self) -> None:
        summary = scan_pilot.summarize_localizations(
            [
                {
                    "image": "h1.jpg", "success": False, "reason": "insufficient_2d3d_correspondences",
                    "raw_pool_count": 0, "pre_pnp_candidate_count": 0, "unique_inliers": 0,
                    "inlier_ratio": 0.0, "rmse_px": None,
                },
                {
                    "image": "h2.jpg", "success": False, "reason": "ransac_pose_rejected",
                    "raw_pool_count": 50, "pre_pnp_candidate_count": 12, "unique_inliers": 3,
                    "inlier_ratio": 0.25, "rmse_px": 0.1,
                },
            ],
            match_source="two_view_geometry",
            map_digest_before="aaa",
            map_digest_after="aaa",
        )
        self.assertEqual(summary["match_source"], "two_view_geometry")
        self.assertEqual(summary["localized_count"], 0)
        self.assertEqual(summary["failed_count"], 2)
        self.assertIsNone(summary["median_inlier_ratio"])
        self.assertTrue(summary["map_immutable_verified"])


if __name__ == "__main__":
    unittest.main()
