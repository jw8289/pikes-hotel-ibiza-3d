# Issue #6 — Shot-Isolated Uncut Rerun (`shot_24_30s`, Historical 2020 `1080p`)

Date: `2026-12-30`
Branch: `v5/photoreal-hybrid` (`3875c40` code; `main` `972c128` untouched)
Runtime: Google Colab (`Tesla T4`, `14.6 GB` VRAM), `pycolmap==3.13.0` CPU SfM + fixed-map PnP RANSAC (`4.0 px`, `1920×1080`)

> **Privacy & Labelling:** Aggregate metrics only. No source video, extracted frames, COLMAP DBs, point clouds, camera poses, or private Drive paths/links are stored or published. Footage is **historical 2020** (`1920×1080`), **not** present-day `2026` or a surveyed model.

## Run Configuration
- Window: `24.0–30.0 s` (`6.0 s` at `4 fps` = `24` frames; `20` train / `4` held-out via `n[5::6]`)
- Camera mode: `PER_FOLDER` (`SIMPLE_RADIAL`, `1920×1080`), seed `42`, `num_threads=3`, `max_runtime_seconds=180`
- Feature extraction: `2.304 min` (`9,001–14,687` SIFT features per frame)
- Exhaustive matching: `2.186 min` (`233` matched pairs)
- Incremental mapping: `2.900 min` (**1 coherent model**)
- Validator / manifest digests recorded (`map_immutable_verified: true`)

## Aggregate Result (`Model 0`)

| Metric | Value | Gate | Status |
|---|---:|---:|---|
| Registered training views | **19 / 20** | `>= 8` | Pass |
| Triangulated 3D points | **18,058** | `>= 200` | Pass |
| Mean reprojection error | **`0.6155 px`** | `<= 1.5 px` | Pass |
| Model classification | `private_sparse_geometry_validate_before_use` | non-degenerate | Pass |
| Map immutability (hash before == after) | **`true`** | `true` | Pass |
| Held-out poses localized | **3 / 4 (`0.75`)** | `>= 3` & `>= 0.75` | Pass |
| Min unique inliers (accepted poses) | **735** | `>= 30` | Pass |
| Median held-out RMSE | **`2.4587 px`** | `<= 4.0 px` | Pass |
| Median held-out inlier ratio | **`0.1039`** | `>= 0.50` | **HOLD (fail)** |

### Per-Frame Held-Out Breakdown (Failures Preserved)
| Frame | Localized | Correspondences | Unique Inliers | Inlier Ratio | Median Err (px) | RMSE (px) | Reason |
|---|---|---:|---:|---:|---:|---:|---|
| `frame_00006` | `true` | `7,072` | **735** | `0.1039` | `2.1938` | `2.4523` | `ok` |
| `frame_00012` | `true` | `9,574` | **1,006** | `0.1051` | `2.2370` | `2.4587` | `ok` |
| `frame_00018` | `true` | `9,655` | **935** | `0.0968` | `2.4893` | `2.6721` | `ok` |
| `frame_00024` | **`false`** | `85` | `5` | `0.0588` | `0.0999` | `0.1783` | `below_unique_inlier_threshold` |

## Honest Diagnosis & Gate Verdict: **HOLD (Not Promoted)**
- **Strong single-model geometry:** Removing cross-cut frames collapsed the split 3-model result into **1 coherent 19-view / 18,058-point sparse reconstruction** with `735–1,006` unique inliers on the 3 interior held-out poses.
- **Degenerate-failure guard worked:** `frame_00024` had an artificially tiny `0.1783 px` RMSE on only `5` inliers and was properly rejected.
- **Why `median_inlier_ratio` is `0.1039` (< `0.50`):** `scan_pilot.py`'s `localize_heldout_fixed_map` currently reads unverified raw `db.read_matches(...)` across all 19 training views (with zero descriptor-distance ranking), inflating candidate `correspondences` to `7,072–9,655` before PnP RANSAC. Switching to geometrically verified `two_view_geometries` (or ranked mutual consensus) should be tested cleanly **without lowering the `0.50` threshold**.
- **Other blockers remaining:** historical `2020` footage (not `2026`), zero measured non-collinear rigid controls or independent check distances, and Stage 1 LiDAR strict `1 m` block holdout still `FAIL/HOLD` (`261/4,354` = `6.0%`).
