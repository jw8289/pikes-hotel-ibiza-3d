#!/usr/bin/env python3
"""
Pure-Python shot-boundary, fade exclusion, and coherent-shot held-out splitting
helper for Pikes Hotel Ibiza V5 Photoreal Hybrid (GitHub issue #6).

Guarantees:
  - Excludes transition/fade frames BEFORE SfM mapping.
  - Splits coherent shots and reserves held-out frames strictly INSIDE each shot
    (stride=5, offset=2 -> clean 24 frames yields exact 19/5: hold-outs 3,8,13,18,23).
  - Never marks a shot eligible when train < 8 or heldout < 3 (zero mapper calls).
  - Produces a canonical SHA-256 plan_digest binding source, frames, exclusions,
    and explicit train/held-out partitions.
  - CLI defaults to dry-run for review before mapping.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def compute_plan_digest(plan: dict[str, Any]) -> str:
    """Canonical SHA-256 digest of a split plan (excluding the plan_digest field itself)."""
    clean = {k: v for k, v in plan.items() if k != "plan_digest"}
    payload = json.dumps(clean, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def detect_fade_and_cut_indices(
    frame_records: list[dict[str, Any]],
    *,
    min_sift_features: int = 400,
    min_brightness: float | None = 12.0,
) -> dict[str, Any]:
    """
    Identify transition/fade frames and partition remaining frames into coherent shots.

    Each frame record may contain:
      - name (str)
      - index (int, optional; defaults to 1-based position if omitted)
      - sift_features (int, optional)
      - mean_luma (float, optional)
      - is_cut_after (bool, optional)
    """
    excluded: list[dict[str, Any]] = []
    shots: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []

    for pos, rec in enumerate(frame_records):
        idx = int(rec.get("index", pos + 1))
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
    Default stride=5, offset=2 produces exact 19/5 on 24 frames (1-based: 3,8,13,18,23).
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


def build_reviewed_split_plan(
    frame_records: list[dict[str, Any]],
    *,
    source_sha256: str | None = None,
    frames_digest: str | None = None,
    min_sift_features: int = 400,
    min_brightness: float | None = 12.0,
    stride: int = 5,
    offset: int = 2,
    min_heldout: int = 3,
    min_train: int = 8,
) -> dict[str, Any]:
    """Build a canonical, digest-bound segmentation & explicit train/held-out split plan."""
    seg = detect_fade_and_cut_indices(
        frame_records,
        min_sift_features=min_sift_features,
        min_brightness=min_brightness,
    )
    shots_out: list[dict[str, Any]] = []
    eligible_count = 0
    for shot in seg["shots"]:
        split = reserve_heldout_within_shot(
            shot["frames"],
            stride=stride,
            offset=offset,
            min_heldout=min_heldout,
            min_train=min_train,
        )
        if split["eligible_for_pnp_gate"]:
            eligible_count += 1
        shots_out.append({**shot, "split": split})

    plan: dict[str, Any] = {
        "schema": "v5_shot_split_plan_v1",
        "source_sha256": source_sha256,
        "frames_digest": frames_digest,
        "parameters": {
            "min_sift_features": min_sift_features,
            "min_brightness": min_brightness,
            "stride": stride,
            "offset": offset,
            "min_heldout": min_heldout,
            "min_train": min_train,
        },
        "excluded_transition_frames": seg["excluded_transition_frames"],
        "excluded_count": seg["excluded_count"],
        "coherent_shot_count": seg["coherent_shot_count"],
        "eligible_shot_count": eligible_count,
        "shots": shots_out,
    }
    plan["plan_digest"] = compute_plan_digest(plan)
    return plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Detect fades/cuts and emit digest-bound split plan (dry-run by default)")
    parser.add_argument("--records", type=Path, required=True, help="JSON list of frame records")
    parser.add_argument("--source-sha256", default=None)
    parser.add_argument("--frames-digest", default=None)
    parser.add_argument("--min-sift", type=int, default=400)
    parser.add_argument("--min-brightness", type=float, default=12.0)
    parser.add_argument("--stride", type=int, default=5)
    parser.add_argument("--offset", type=int, default=2)
    parser.add_argument("--plan-out", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true", default=True)
    args = parser.parse_args(argv)

    records = json.loads(args.records.read_text())
    plan = build_reviewed_split_plan(
        records,
        source_sha256=args.source_sha256,
        frames_digest=args.frames_digest,
        min_sift_features=args.min_sift,
        min_brightness=args.min_brightness,
        stride=args.stride,
        offset=args.offset,
    )
    text = json.dumps(plan, indent=2) + "\n"
    if args.plan_out:
        args.plan_out.parent.mkdir(parents=True, exist_ok=True)
        args.plan_out.write_text(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
