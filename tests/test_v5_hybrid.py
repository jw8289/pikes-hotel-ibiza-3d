#!/usr/bin/env python3
"""Stdlib unit & integration tests for Pikes Hotel Ibiza V5 Photoreal Hybrid pipeline."""
from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_DIR = ROOT / "pipeline"
sys.path.insert(0, str(PIPELINE_DIR))

import align_sections  # noqa: E402
import colmap_pipeline  # noqa: E402
import splat_pipeline  # noqa: E402
import validate_reconstruction  # noqa: E402


def _rot_z(deg: float) -> list[list[float]]:
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    return [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]


def _rot_x(deg: float) -> list[list[float]]:
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    return [[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]]


def _mat3_mul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [
        [sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)]
        for i in range(3)
    ]


class TestAlignSections(unittest.TestCase):
    def test_sim3_recovers_known_transform(self) -> None:
        true_s = 2.35
        true_R = _mat3_mul(_rot_z(37.0), _rot_x(-14.0))
        true_t = (-6.2, -48.5, 1.15)

        src = [
            (0.0, 0.0, 0.0),
            (1.5, 0.2, 0.1),
            (-0.4, 2.1, 0.3),
            (1.2, 1.8, -0.5),
            (-1.1, -0.7, 1.4),
            (0.8, -1.3, 0.9),
        ]
        dst = [align_sections.apply_sim3(true_s, true_R, true_t, p) for p in src]

        est_s, est_R, est_t = align_sections.fit_sim3(src[:4], dst[:4])
        self.assertAlmostEqual(est_s, true_s, places=5)
        for i in range(3):
            self.assertAlmostEqual(est_t[i], true_t[i], places=4)
            for j in range(3):
                self.assertAlmostEqual(est_R[i][j], true_R[i][j], places=5)

        # Verify held-out points
        for sp, dp in zip(src[4:], dst[4:]):
            pred = align_sections.apply_sim3(est_s, est_R, est_t, sp)
            err = math.sqrt(sum((pred[k] - dp[k]) ** 2 for k in range(3)))
            self.assertLess(err, 1e-4)

    def test_align_gcp_file_with_held_out_validation(self) -> None:
        true_s = 1.8
        true_R = _rot_z(-22.5)
        true_t = (3.0, -12.0, 0.7)
        local_pts = [
            (0.0, 0.0, 0.0),
            (2.0, 0.0, 0.0),
            (0.0, 2.0, 0.0),
            (2.0, 2.0, 1.0),
            (1.0, 1.0, 0.0),
            (0.5, 1.5, 1.2),
        ]
        payload = {
            "section_id": "synthetic_test",
            "coordinate_frame": "EPSG:25831 local tangent",
            "minimum_train_gcps": 4,
            "minimum_held_out_gcps": 2,
            "control_points": [
                {
                    "id": f"GCP_{i}",
                    "role": "train" if i < 4 else "held_out",
                    "scan_local_xyz": list(p),
                    "model_xyz_m": list(align_sections.apply_sim3(true_s, true_R, true_t, p)),
                }
                for i, p in enumerate(local_pts)
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "gcp.json"
            p.write_text(json.dumps(payload))
            report = align_sections.align_gcp_file(p)
        self.assertEqual(report["status"], "aligned")
        self.assertEqual(report["train_gcp_count"], 4)
        self.assertEqual(report["held_out_gcp_count"], 2)
        self.assertLess(report["train_rmse_m"], 1e-4)
        self.assertLess(report["held_out_rmse_m"], 1e-4)

    def test_template_blocks_null_measurements(self) -> None:
        template = PIPELINE_DIR / "gcp.template.json"
        with self.assertRaises(ValueError) as ctx:
            align_sections.align_gcp_file(template)
        self.assertIn("Do not invent measurements", str(ctx.exception))


class TestValidateReconstruction(unittest.TestCase):
    def _write_sparse_fixture(self, target: Path, n_pts: int = 60, reproj_err: float = 0.7) -> None:
        target.mkdir(parents=True, exist_ok=True)
        (target / "cameras.txt").write_text(
            "# Camera list\n1 OPENCV 1920 1080 1200 1200 960 540 0.01 -0.02 0 0\n"
        )
        img_lines = ["# Image list"]
        for i in range(1, 5):
            img_lines.append(f"{i} 1 0 0 0 {i * 0.5} 0 0 1 frame_{i:05d}.jpg")
            img_lines.append("10 20 1 30 40 2")
        (target / "images.txt").write_text("\n".join(img_lines) + "\n")
        pt_lines = ["# 3D point list"]
        for i in range(1, n_pts + 1):
            err = reproj_err + (i % 5) * 0.05
            pt_lines.append(f"{i} {i * 0.1:.3f} {(i % 10) * 0.2:.3f} 1.500 200 180 140 {err:.3f} 1 0 2 1 3 2")
        (target / "points3D.txt").write_text("\n".join(pt_lines) + "\n")

    def test_valid_sparse_dir_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sparse = Path(td) / "0_txt"
            self._write_sparse_fixture(sparse, n_pts=60, reproj_err=0.6)
            report = validate_reconstruction.validate_sparse_dir(sparse, total_train_frames=5)
        self.assertTrue(report["passed"])
        self.assertEqual(report["cameras_count"], 1)
        self.assertEqual(report["registered_images_count"], 4)
        self.assertEqual(report["points3d_count"], 60)
        self.assertAlmostEqual(report["registration_ratio"], 0.8, places=4)
        self.assertEqual(report["track_length"]["mean"], 3.0)
        self.assertLess(report["reprojection_error_px"]["mean"], 1.5)
        self.assertGreaterEqual(
            report["reprojection_error_px"]["p95"],
            report["reprojection_error_px"]["median"],
        )

    def test_high_reprojection_error_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sparse = Path(td) / "0_txt"
            self._write_sparse_fixture(sparse, n_pts=60, reproj_err=2.8)
            report = validate_reconstruction.validate_sparse_dir(sparse, total_train_frames=4, max_mean_reproj_px=1.5)
        self.assertFalse(report["passed"])
        self.assertFalse(report["checks"]["mean_reproj_within_limit"])


class TestColmapPipeline(unittest.TestCase):
    def test_dry_run_emits_all_six_stages(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(PIPELINE_DIR / "colmap_pipeline.py"), "--dry-run", "--section-id", "entrance_stairs"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["section_id"], "entrance_stairs")
        self.assertTrue(data["dry_run"])
        names = [s["name"] for s in data["stages"]]
        self.assertEqual(
            names,
            [
                "extract_frames",
                "segment_and_split",
                "feature_extractor",
                "feature_matcher",
                "sparse_mapper",
                "export_txt_model",
            ],
        )

    def test_split_frames_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            frames = base / "frames"
            frames.mkdir()
            for i in range(12):
                (frames / f"frame_{i:05d}.jpg").write_bytes(b"jpg")
            counts = colmap_pipeline.split_frames(frames, base / "train", base / "held", stride=5)
            self.assertEqual(counts, {"total": 12, "train": 10, "held_out": 2})
            self.assertEqual(len(list((base / "held").glob("*.jpg"))), 2)
            self.assertEqual(sorted(p.name for p in (base / "held").glob("*.jpg")), ["frame_00005.jpg", "frame_00010.jpg"])


class TestSplatPipeline(unittest.TestCase):
    def test_assess_only_reports_hardware(self) -> None:
        gpu = splat_pipeline.assess_gpu()
        self.assertIn("cpu_count", gpu)
        self.assertIn("has_nvidia_gpu", gpu)
        self.assertIn("cuda_splat_training_ready", gpu)
        self.assertEqual(gpu["recommended_min_vram_mb"], 8000)

    def test_permission_gate_blocks_entrance_stairs_without_cli_flag(self) -> None:
        proc = subprocess.run(
            [
                sys.executable, str(PIPELINE_DIR / "splat_pipeline.py"),
                "--manifest", str(PIPELINE_DIR / "sections.manifest.json"),
                "--section-id", "entrance_stairs",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 4)
        self.assertIn("Missing --permission-cleared", proc.stderr)

    def test_permission_gate_allows_entrance_stairs_dry_run_with_cli_flag(self) -> None:
        proc = subprocess.run(
            [
                sys.executable, str(PIPELINE_DIR / "splat_pipeline.py"),
                "--manifest", str(PIPELINE_DIR / "sections.manifest.json"),
                "--section-id", "entrance_stairs",
                "--permission-cleared",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn('"permission_ok": true', proc.stdout)

    def test_permission_gate_blocks_uncaptured_pool_section(self) -> None:
        proc = subprocess.run(
            [
                sys.executable, str(PIPELINE_DIR / "splat_pipeline.py"),
                "--manifest", str(PIPELINE_DIR / "sections.manifest.json"),
                "--section-id", "pool_club_tropicana",
                "--permission-cleared",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 4)
        self.assertIn("BLOCKED", proc.stderr)

    def test_permission_gate_requires_cli_flag_even_when_manifest_cleared(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            m = Path(td) / "manifest.json"
            m.write_text(json.dumps({"sections": [{"id": "s1", "permission_cleared": True}]}))
            ok, reason = splat_pipeline.check_permission(m, "s1", cli_cleared=False)
            self.assertFalse(ok)
            self.assertIn("--permission-cleared", reason)
            ok2, _ = splat_pipeline.check_permission(m, "s1", cli_cleared=True)
            self.assertTrue(ok2)


class TestManifestAndPrivacy(unittest.TestCase):
    def test_sections_manifest_integrity(self) -> None:
        manifest = json.loads((PIPELINE_DIR / "sections.manifest.json").read_text())
        self.assertEqual(manifest["architectural_baseline"]["branch_ref"], "main")
        self.assertFalse(manifest["privacy_policy"]["allow_private_footage_publish"])
        self.assertTrue(manifest["privacy_policy"]["splat_training_requires_permission_clearance"])
        by_id = {s["id"]: s for s in manifest["sections"]}
        self.assertEqual(set(by_id.keys()), {"entrance_stairs", "pool_club_tropicana", "room_39"})
        for sec in manifest["sections"]:
            self.assertEqual(sec["missing_geometry_policy"], "do_not_invent")
        self.assertTrue(by_id["entrance_stairs"]["permission_cleared"])
        self.assertFalse(by_id["pool_club_tropicana"]["permission_cleared"])
        self.assertFalse(by_id["room_39"]["permission_cleared"])

    def test_gitignore_blocks_private_media(self) -> None:
        gi = (ROOT / ".gitignore").read_text()
        for pat in ("scans/private/", "scans/raw/", "database.db", "*.mp4", "*.ply", "*.splat"):
            self.assertIn(pat, gi)


if __name__ == "__main__":
    unittest.main()
