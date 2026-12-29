#!/usr/bin/env python3
"""
Pure-Python shot-boundary, fade exclusion, and coherent-shot held-out splitting
helper for Pikes Hotel Ibiza V5 Photoreal Hybrid (GitHub issue #6).

Works offline on frame feature/brightness logs (zero external dependencies) so
transition/fade frames are excluded BEFORE SfM mapping and held-out frames are
reserved strictly inside each coherent shot (preventing cross-cut contamination).
"""
from __future__ import annotations

import json
import argparse
from pathlib import Path
from typing import Any


def detect_fade_and_cut_indices(
    frame_records: list[dict[str, Any]],
    *,
    min_sift_features: int = 400,
    min_brightness: float | None = 12.0,
) -> dict[str, Any]:
    """
    Identify transition/fade frames and partition remaining frames into coherent shots.

    Each frame record should contain:
      - name (str)
      - index (int, optional; defaults to list position)
      - sift_features (int, optional)
      - mean_luma (float, optional)
      - is_cut_after (bool, optional)
    """
    excluded: list[dict[str, Any]] = []
    shots: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []

    for pos, rec in enumerate(frame_records):
        idx = int(rec.get("index", pos))
        name = str(rec.get("name", f"frame_{idx:05d}.jpg"))
        feats = rec.get("sift_features")
        luma = rec.get("mean_luma")

        reasons: list[str] = []
        if feats is not None and int(feats) < min_sift_features:
            reasons.append(f"low_sift_features:{int(feats)}<{min_sift_features}")
        if min_brightness is not None and luma is not None and float(luma) < min_brightness:
            reasons.append(f"dark_fade_luma:{float(luma):.1f}<{min_brightness}")

        if reasons:
            excluded.append({"index": idx, "name": name, "reasons": reasons})
            if current:
                shots.append(current)
                current = []
            continue

        current.append({**rec, "index": idx, "name": name})
        if rec.get("is_cut_after", False):
            shots.append(current)
            current = []

    if current:
        shots.append(current)

    return {
        "excluded_transition_frames": excluded,
        "excluded_count": len(excluded),
        "coherent_shot_count": len(shots),
        "shots": [
            {
                "shot_id": f"shot_{si + 1:02d}",
                "frame_count": len(shot),
                "start_frame": shot[0]["name"],
                "end_frame": shot[-1]["name"],
                "frames": [f["name"] for f in shot],
            }
            for si, shot in enumerate(shots)
        ],
    }


def reserve_heldout_within_shot(
    frame_names: list[str],
    *,
    stride: int = 5,
    offset: int = 2,
    min_heldout: int = 3,
    min_train: int = 8,
) -> dict[str, Any]:
    """
    Deterministically reserve held-out frames strictly INSIDE one coherent shot.
    Never moves frames across shot boundaries.
    """
    if stride < 2:
        raise ValueError("stride must be >= 2")
    n = len(frame_names)
    heldout = [name for i, name in enumerate(frame_names) if (i >= offset and (i - offset) % stride == 0)]
    held_set = set(heldout)
    train = [name for name in frame_names if name not in held_set]
    eligible = len(heldout) >= min_heldout and len(train) >= min_train
    return {
        "total": n,
        "train": train,
        "heldout": heldout,
        "train_count": len(train),
        "heldout_count": len(heldout),
        "stride": stride,
        "offset": offset,
        "eligible_for_pnp_gate": eligible,
        "reason": "ok" if eligible else f"insufficient_shot_frames(train={len(train)},heldout={len(heldout)})",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Detect fades/cuts and split coherent shots for Issue #6")
    parser.add_argument("--records", type=Path, required=True, help="JSON list of frame records")
    parser.add_argument("--min-sift", type=int, default=400)
    parser.add_argument("--stride", type=int, default=5)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    records = json.loads(args.records.read_text())
    seg = detect_fade_and_cut_indices(records, min_sift_features=args.min_sift)
    for shot in seg["shots"]:
        shot["split"] = reserve_heldout_within_shot(shot["frames"], stride=args.stride)
    text = json.dumps(seg, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
