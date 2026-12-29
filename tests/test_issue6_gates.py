#!/usr/bin/env python3
"""Unit tests for GitHub issue #6 scan_pilot.py scaffold and hardened verification_gates.py."""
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
import verification_gates  # noqa: E402


def _good_loc() -> dict:
    frames = [
        {"image": f"h{i}.png", "success": True, "unique_inliers": 45, "inlier_ratio": 0.62, "rmse_px": 1.2}
        for i in range(7)
    ]
    frames.append({"image": "h7.png", "success": False, "unique_inliers": 4, "inlier_ratio": 0.08, "rmse_px": None})
    return scan_pilot.summarize_localizations(
        frames,
        min_unique_inliers=30,
        resolution="1920x1080",
        map_digest_before="abc123",
        map_digest_after="abc123",
    )


def _good_gcp() -> dict:
    return {
        "control_points": [
            {"id": "A", "role": "train", "scan_local_xyz": [0, 0, 0], "model_xyz_m": [0, 0, 0]},
            {"id": "B", "role": "train", "scan_local_xyz": [1, 0, 0], "model_xyz_m": [4, 0, 0]},
            {"id": "C", "role": "train", "scan_local_xyz": [0, 1, 0], "model_xyz_m": [0, 3, 0]},
        ],
        "check_distances": [
            {"id": "CHK1", "between": ["X1", "X2"], "measured_m": 5.0, "predicted_m": 5.02},
            {"id": "CHK2", "between": ["X3", "X4"], "measured_m": 8.0, "predicted_m": 8.05},
        ],
    }


def _good_binding() -> dict:
    return {
        "frames_digest": "f" * 64,
        "masks_digest": None,
        "train_split_digest": "t" * 64,
        "heldout_split_digest": "h" * 64,
        "selected_model_digest": "m" * 64,
        "validator_digest": "v" * 64,
        "random_seed": 42,
    }


class TestScanPilot(unittest.TestCase):
    def test_collect_shots_uses_n_5_stride_6_per_shot(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            frames = Path(td)
            for shot, count in (("shot01", 12), ("shot02", 7)):
                d = frames / shot
                d.mkdir()
                for i in range(count):
                    (d / f"f_{i:04d}.png").write_bytes(b"png")
            names, train, heldout, per_shot = scan_pilot.collect_shots(frames)
        self.assertEqual(len(names), 19)
        self.assertEqual(heldout, ["shot01/f_0005.png", "shot01/f_0011.png", "shot02/f_0005.png"])
        self.assertEqual(len(train), 16)
        self.assertEqual(per_shot["shot01"], {"total": 12, "train": 10, "heldout": 2})
        self.assertEqual(per_shot["shot02"], {"total": 7, "train": 6, "heldout": 1})

    def test_dry_run_emits_issue6_plan_and_refuses_nonempty_output(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            frames = base / "frames"
            shot = frames / "shot01"
            shot.mkdir(parents=True)
            for i in range(6):
                (shot / f"f_{i:04d}.jpg").write_bytes(b"jpg")
            out_dir = base / "out"
            proc = subprocess.run(
                [sys.executable, str(PIPELINE_DIR / "scan_pilot.py"), str(frames), str(out_dir), "--dry-run"],
                capture_output=True,
                text=True,
                check=True,
            )
            plan = json.loads(proc.stdout)
            self.assertEqual(plan["camera_mode"], "PER_FOLDER")
            self.assertEqual(plan["random_seed"], 42)
            self.assertEqual(plan["ransac_pose_threshold_px"], 4.0)
            self.assertEqual(plan["training"], 5)
            self.assertEqual(plan["heldout"], 1)
            self.assertIn("run_manifest", plan)

            out_dir.mkdir()
            (out_dir / "existing.txt").write_text("x")
            proc2 = subprocess.run(
                [sys.executable, str(PIPELINE_DIR / "scan_pilot.py"), str(frames), str(out_dir), "--dry-run"],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc2.returncode, 0)
            self.assertIn("Output directory must be empty", proc2.stderr)

    def test_classify_model_withholds_tiny_or_degenerate_clusters(self) -> None:
        tiny = scan_pilot.classify_model(registered=3, points=2, mean_reproj_px=0.05)
        self.assertTrue(tiny["is_degenerate"])
        self.assertEqual(tiny["status"], "degenerate_or_tiny_withheld")

        good = scan_pilot.classify_model(registered=44, points=4969, mean_reproj_px=0.508)
        self.assertFalse(good["is_degenerate"])
        self.assertEqual(good["status"], "private_sparse_geometry_validate_before_use")

    def test_summarize_localizations_preserves_failures(self) -> None:
        summary = scan_pilot.summarize_localizations([
            {"image": "a.png", "success": True, "unique_inliers": 35, "inlier_ratio": 0.62, "rmse_px": 1.1},
            {"image": "b.png", "success": True, "unique_inliers": 40, "inlier_ratio": 0.50, "rmse_px": 1.9},
            {"image": "c.png", "success": False, "unique_inliers": 3, "inlier_ratio": 0.05, "rmse_px": None},
        ], min_unique_inliers=30)
        self.assertEqual(summary["heldout_total"], 3)
        self.assertEqual(summary["localized_count"], 2)
        self.assertEqual(summary["failed_count"], 1)
        self.assertEqual(summary["failed_frames"], ["c.png"])
        self.assertAlmostEqual(summary["median_rmse_px"], 1.5, places=4)


class TestVerificationGates(unittest.TestCase):
    def test_degenerate_low_residual_model_fails_registration_gate(self) -> None:
        res = verification_gates.evaluate_registration_gate([
            {"model": "0", "registered": 2, "points": 2, "mean_reprojection_error_px": 0.01},
        ])
        self.assertFalse(res["passed"])
        self.assertEqual(res["accepted_count"], 0)
        self.assertEqual(res["withheld_count"], 1)

    def test_collinear_anchors_fail_control_point_gate(self) -> None:
        payload = {
            "control_points": [
                {"id": "A", "scan_local_xyz": [0, 0, 0], "model_xyz_m": [0, 0, 0]},
                {"id": "B", "scan_local_xyz": [1, 0, 0], "model_xyz_m": [5, 0, 0]},
                {"id": "C", "scan_local_xyz": [2, 0, 0], "model_xyz_m": [10, 0, 0]},
            ],
            "check_distances": [
                {"id": "D1", "measured_m": 5.0},
                {"id": "D2", "measured_m": 7.0},
            ],
        }
        res = verification_gates.evaluate_control_point_gate(payload)
        self.assertFalse(res["passed"])
        self.assertFalse(res["target_non_collinear_ok"])

    def test_non_collinear_anchors_with_independent_checks_pass(self) -> None:
        res = verification_gates.evaluate_control_point_gate(_good_gcp())
        self.assertTrue(res["passed"])
        self.assertTrue(res["local_non_collinear_ok"])
        self.assertTrue(res["target_non_collinear_ok"])
        self.assertTrue(res["proper_rotation_ok"])
        self.assertTrue(res["scale_ok"])

    def test_all_gates_block_without_controls_and_pass_when_satisfied(self) -> None:
        models = [{"model": "0", "registered": 44, "points": 4969, "mean_reprojection_error_px": 0.508}]
        loc = _good_loc()
        binding = _good_binding()

        blocked = verification_gates.evaluate_all_gates(
            models=models,
            localization_summary=loc,
            gcp_payload=None,
            permission_cleared=True,
            novel_views_validated=False,
            expected_manifest=binding,
            report_binding=binding,
        )
        self.assertFalse(blocked["ready_for_splat_training"])
        self.assertIn("control_points", blocked["blocked_gates"])

        train_ready = verification_gates.evaluate_all_gates(
            models=models,
            localization_summary=loc,
            gcp_payload=_good_gcp(),
            permission_cleared=True,
            novel_views_validated=False,
            expected_manifest=binding,
            report_binding=binding,
        )
        self.assertTrue(train_ready["ready_for_splat_training"])
        self.assertFalse(train_ready["ready_for_viewer_integration"])

        viewer_ready = verification_gates.evaluate_all_gates(
            models=models,
            localization_summary=loc,
            gcp_payload=_good_gcp(),
            permission_cleared=True,
            novel_views_validated=True,
            expected_manifest=binding,
            report_binding=binding,
        )
        self.assertTrue(viewer_ready["ready_for_viewer_integration"])
        self.assertEqual(viewer_ready["blocked_gates"], [])

    def test_template_gcp_blocks_via_cli_exit_6(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            metrics = Path(td) / "metrics.json"
            metrics.write_text(json.dumps({
                "models": [{"model": "0", "registered": 40, "points": 3307, "mean_reprojection_error_px": 0.536}]
            }))
            proc = subprocess.run(
                [
                    sys.executable, str(PIPELINE_DIR / "verification_gates.py"),
                    "--metrics", str(metrics),
                    "--gcp", str(PIPELINE_DIR / "gcp.template.json"),
                    "--manifest", str(PIPELINE_DIR / "sections.manifest.json"),
                    "--section-id", "entrance_stairs",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 6)
            verdict = json.loads(proc.stdout)
            self.assertFalse(verdict["ready_for_splat_training"])
            self.assertIn("control_points", verdict["blocked_gates"])
            self.assertIn("held_out_localization", verdict["blocked_gates"])
            self.assertIn("manifest_binding", verdict["blocked_gates"])


if __name__ == "__main__":
    unittest.main()
