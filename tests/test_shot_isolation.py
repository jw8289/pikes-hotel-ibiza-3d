#!/usr/bin/env python3
"""Unit tests for shot_isolation.py fade exclusion and within-shot held-out reservation."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import shot_isolation  # noqa: E402


class TestShotIsolation(unittest.TestCase):
    def test_excludes_fades_and_splits_coherent_shots(self) -> None:
        records = [
            {"index": 1, "name": "frame_00001.jpg", "sift_features": 189},
            *[{"index": i, "name": f"frame_{i:05d}.jpg", "sift_features": 3500} for i in range(2, 16)],
            {"index": 47, "name": "frame_00047.jpg", "sift_features": 4},
            *[{"index": i, "name": f"frame_{i:05d}.jpg", "sift_features": 9500} for i in range(48, 60)],
        ]
        res = shot_isolation.detect_fade_and_cut_indices(records, min_sift_features=400)
        self.assertEqual(res["excluded_count"], 2)
        self.assertEqual(res["coherent_shot_count"], 2)
        self.assertEqual(
            [e["name"] for e in res["excluded_transition_frames"]],
            ["frame_00001.jpg", "frame_00047.jpg"],
        )
        self.assertEqual(res["shots"][0]["frame_count"], 14)
        self.assertEqual(res["shots"][1]["frame_count"], 12)

    def test_dark_fade_luma_excluded(self) -> None:
        records = [
            {"name": "a.jpg", "sift_features": 2000, "mean_luma": 80.0},
            {"name": "b.jpg", "sift_features": 2000, "mean_luma": 5.0},
            {"name": "c.jpg", "sift_features": 2000, "mean_luma": 75.0},
        ]
        res = shot_isolation.detect_fade_and_cut_indices(records, min_brightness=12.0)
        self.assertEqual(res["excluded_count"], 1)
        self.assertEqual(res["coherent_shot_count"], 2)

    def test_within_shot_heldout_split_is_isolated_and_eligible(self) -> None:
        frames = [f"shot_24_30s/frame_{i:05d}.jpg" for i in range(1, 25)]
        split = shot_isolation.reserve_heldout_within_shot(frames, stride=5, offset=2, min_heldout=3, min_train=8)
        self.assertTrue(split["eligible_for_pnp_gate"])
        self.assertEqual(split["heldout_count"], 5)
        self.assertEqual(split["train_count"], 19)
        self.assertTrue(set(split["train"]).isdisjoint(set(split["heldout"])))

    def test_tiny_shot_marked_ineligible(self) -> None:
        frames = [f"s/f_{i}.jpg" for i in range(6)]
        split = shot_isolation.reserve_heldout_within_shot(frames, stride=5, offset=2, min_heldout=3, min_train=8)
        self.assertFalse(split["eligible_for_pnp_gate"])


if __name__ == "__main__":
    unittest.main()
