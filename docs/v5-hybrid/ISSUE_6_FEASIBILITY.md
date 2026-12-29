# GitHub Issue #6 — V5 Photoreal Research Feasibility & Gates

Reference: https://github.com/jw8289/pikes-hotel-ibiza-3d/issues/6

> **Scope & Privacy:** Records **method and aggregate results only**. No reference media, point clouds, camera poses, or derived textures are published. Existing V5 procedural PBR layout on `main` is preserved untouched as the measurement/navigation layer.

## Measured Feasibility (29 December 2026)

| Experiment | Reproducible result | Interpretation |
|---|---|---|
| Disconnected reference photos | 18 photo inputs (5 screenshots excluded), 153 image pairs, 205,493 SIFT keypoints, only 1 verified pair (204 inliers), 0 retained models | Not suitable for 3D Gaussian splatting |
| Short entrance and stair sequence (480p) | 40/44 visual frames registered across 3 separate segments, 7,066 sparse points; held-out pose localization 6/7 (5 strong, 1 weak, 1 failure) | Real geometry seed, not a coherent full-site map |
| Historical pool sequence (2018 date shown in footage) | 44/49 training views registered, 4,969 triangulated sparse points, 0.508px average reprojection error; 7/8 same-clip held-out poses localized | Ground and elevated pool/frontage geometry seed |
| Historical blue-column restaurant/elevated pool (2018 date shown) | 40/43 training views registered, 3,307 sparse points, 0.536px mean residual; 8/8 held-out poses localized | Useful independent camera map |
| Cross-map association | 14 mutual descriptor-ratio matches; no accepted alignment | **Do not merge or scale without independent spatial controls** |

- **Historical trial totals:** `84` registered training views, `8,276` triangulated points, `15/16` same-clip held-out localizations.
- **Caveat:** Low pixel residual does not prove metric accuracy, physical completeness, present-day appearance, or photorealism. Small duplicate/degenerate clusters are withheld. No GPU training or full Gaussian splat has been performed yet.

## Implemented Tools on `v5/photoreal-hybrid`
- [requirements-pilot.txt](../../pipeline/requirements-pilot.txt): Pins `pycolmap==3.13.0`, `Pillow`, and `numpy`.
- [scan_pilot.py](../../pipeline/scan_pilot.py): Local `PER_FOLDER` SfM pilot with deterministic seed `42`, `n[5::6]` held-out split, optional `--masks-dir`, empty-output-dir guard, degenerate/tiny model flagging, 4px RANSAC held-out localization spec, and `--dry-run`.
- [verification_gates.py](../../pipeline/verification_gates.py): Enforces all 5 Issue #6 gates (`registration`, `held_out_localization`, `control_points` with non-collinear triplet + check-distance verification, `permission_clearance`, and `novel_view_validation`).

## Verification Gate Flow

```text
scan_pilot.py (private local frames -> models/ + metrics.json)
        |
        v
[1] Registration gate         (reject tiny/degenerate clusters even at low px residual)
        |
        v
[2] Held-out localization     (4px RANSAC, fixed map, failures preserved)
        |
        v
[3] Spatial control gate      (>=3 non-collinear rigid anchors + check distances; no descriptor-only merge)
        |
        v
[4] Permission gate           (dual manifest + CLI confirmation)
        |
        +---> Ready for GPU Gaussian Splat training (pikes_v5_3dgs_colab.ipynb / splat_pipeline.py)
                    |
                    v
[5] Novel-view validation     (fresh independent views + artifact check)
                    |
                    +---> Ready for viewer integration (separate local/private photoreal layer)
```

## Capture Checklist (Next Passes)
- Capture current permission-cleared **4K continuous overlap loops** of the pool and restaurant frontage.
- Include elevated return passes, consistent exposure, **70–80% overlap**, multiple depth baselines.
- Avoid guests, reflections used as geometry anchors, transitions, and inaccessible areas; mask fixed captions where needed.
- Measure rigid control points (`>= 3` spatially distributed non-collinear anchors) and independent check distances before attempting any cross-map merge or scaling.
