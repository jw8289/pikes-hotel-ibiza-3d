"""Unit tests for headless Blender HQ render script and workflow safety gates."""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "pipeline"))

import blender_render_hq  # noqa: E402


class TestBlenderPipeline(unittest.TestCase):
    def test_extract_blender_args_after_double_dash(self) -> None:
        raw = ["blender", "--background", "--python", "script.py", "--", "--input", "a.glb", "--samples", "16"]
        self.assertEqual(
            blender_render_hq.extract_blender_args(raw),
            ["--input", "a.glb", "--samples", "16"],
        )

    def test_parse_args_defaults_and_flags(self) -> None:
        args = blender_render_hq.parse_args(["--input", "model.glb", "--save-blend", "--turntable-frames", "12"])
        self.assertEqual(args.input, "model.glb")
        self.assertEqual(args.width, 1280)
        self.assertEqual(args.height, 720)
        self.assertEqual(args.samples, 32)
        self.assertEqual(args.turntable_frames, 12)
        self.assertTrue(args.save_blend)

    def test_compute_camera_pose_distance_and_elevation(self) -> None:
        loc, tgt = blender_render_hq.compute_camera_pose(
            (-10.0, -10.0, 0.0), (10.0, 10.0, 8.0), az_deg=0.0, el_deg=30.0, dist_mult=1.5
        )
        self.assertAlmostEqual(tgt[0], 0.0)
        self.assertAlmostEqual(tgt[1], 0.0)
        self.assertAlmostEqual(tgt[2], 4.0)
        dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(loc, tgt)))
        self.assertAlmostEqual(dist, 30.0, places=5)
        self.assertGreater(loc[2], tgt[2])

    def test_render_manifest_classification_honest(self) -> None:
        m = blender_render_hq.build_render_manifest(
            input_path=Path("web/pikes_hotel_ibiza.glb"),
            input_sha256="abc123",
            width=1280,
            height=720,
            samples=32,
            object_count=15,
            rendered_files=["estate_hero.png"],
            saved_blend="scene.blend",
            blender_version="4.0.2",
        )
        self.assertEqual(m["model_classification"], "architectural_reference_not_photogrammetry")
        self.assertEqual(m["engine"], "CYCLES_CPU")
        self.assertEqual(m["saved_blend"], "scene.blend")

    def test_workflow_is_manual_dispatch_only_and_read_only(self) -> None:
        wf_path = REPO_ROOT / ".github" / "workflows" / "blender-hq-render.yml"
        self.assertTrue(wf_path.is_file(), "blender-hq-render.yml missing")
        text = wf_path.read_text()
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("contents: read", text)
        self.assertNotIn("\n  push:", text)
        self.assertNotIn("\n  pull_request:", text)
        self.assertNotIn("\n  schedule:", text)
        self.assertNotIn("pages:", text)
        self.assertNotIn("git push", text)


if __name__ == "__main__":
    unittest.main()
