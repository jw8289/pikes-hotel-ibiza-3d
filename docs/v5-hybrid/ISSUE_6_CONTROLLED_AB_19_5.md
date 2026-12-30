# Issue #6 — Controlled `19/5` Rerun & A/B PnP Audit (`shot_24_30s`, Historical 2020 `1080p`)

Date: `2026-12-30`
Branch: `v5/photoreal-hybrid` (`b777974` code; `main` `972c128` untouched)
Runtime: Google Colab (`Tesla T4`), `pycolmap==3.13.0` CPU SfM + fixed-map PnP (`4.0 px` RANSAC, `1920×1080`)

> **Privacy & Labelling:** Aggregate metrics only. No source video, extracted frames, COLMAP DBs, point clouds, camera poses, or private Drive paths/links are stored or published. Footage is **historical 2020** (`1920×1080`), **not** present-day `2026` or a surveyed model.

## Run Digests (Same Source Bytes & Exact 24 Frames as Prior `20/4` Baseline)
- `source_sha256`: `c08ed625893a2b4af69e7b2030d205a31e2bb345eedbed4e46bed391e63cb9be`
- `frames_digest`: `44f97bb86bd87d17f4b5f873083ce71a92306cb0c520853be211a5682f5d0b7b`
- `plan_digest`: `50f3bf4da2dcc37d17811665699f1a7388a5c073525e838a965a6078578e245d`
- `model_digest` (`Model 0`): `00079dbd5935674662e081b5a849f1eb4ed119cb8b0d207b9406a896db90b9b2`
- Split: **`19` train / `5` held-out** (`frame_00003`, `00008`, `00013`, `00018`, `00023`)

## Controlled Comparison Table

| Run | Split | Match Source | Registered | Points | Mean Reproj (px) | Localized | Min Unique Inliers | Median Inlier Ratio | Median RMSE (px) | Map Immutable | Gate |
|---|---|---|---:|---:|---:|---|---:|---:|---:|---|---|
| Prior (`b9ac754`) | `20/4` (`n[5::6]`) | `raw_matches` | `19/20` | `18,058` | `0.6155` | `3/4` (`0.75`) | `735` | `0.1039` | `2.4587` | `true` | **HOLD** |
| **New (`b777974`)** | **`19/5` (`stride=5, offset=2`)** | **`two_view_geometry`** | `13/19` | `15,283` | **`0.4917`** | **`4/5` (`0.80`)** | **`743`** | **`0.1061`** | **`2.4132`** | **`true`** | **HOLD** |
| **A/B (`b777974`)** | **`19/5` (same frozen map)** | **`raw_matches`** | `13/19` | `15,283` | **`0.4917`** | **`4/5` (`0.80`)** | `739` | `0.1000` | `2.3765` | **`true`** | **HOLD** |

## Per-Frame Denominator Accounting (`two_view_geometry`, Model `0`)

| Frame | OK | Raw Pool | Invalid kp/p3 | Ratio/Mutual Drop | Dedup Conflicts | Pre-PnP Denom | Unique Inliers | Ratio | Median Err (px) | RMSE (px) | Reason |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `frame_00003` | `true` | `46,102` | `2,500` | `0` | `38,351` | `5,251` | **786** | `0.1497` | `2.0809` | `2.4203` | `ok` |
| `frame_00008` | `true` | `58,653` | `4,611` | `0` | `47,466` | `6,576` | **743** | `0.1130` | `2.1122` | `2.4821` | `ok` |
| `frame_00013` | `true` | `82,986` | `17,085` | `0` | `55,450` | `10,451` | **1,037** | `0.0992` | `2.1662` | `2.4004` | `ok` |
| `frame_00018` | `true` | `83,944` | `21,635` | `0` | `51,139` | `11,170` | **847** | `0.0758` | `2.1858` | `2.4061` | `ok` |
| `frame_00023` | **`false`** | `0` | `0` | `0` | `0` | `0` | `0` | `0.0000` | `null` | `null` | `insufficient_2d3d_correspondences` |

## Honest Finding — Hypothesis Tested & Disproved
- Switching from `raw_matches` (`0.1000`) to `two_view_geometry` (`0.1061`) on the **exact same frozen map** (`00079dbd...`) produced nearly identical ratios — so **unverified raw matches alone did NOT explain the `~0.10` median inlier ratio**.
- The accounting shows why: pooling 2D-to-3D pairs across all `13` registered views generates `46,102–83,944` raw pairs (`38,351–55,450` dedup conflicts), leaving `5,251–11,170` unique pre-PnP 2D–3D candidates per frame because pairwise epipolar geometry does not enforce 3D pose consistency across frames, and `consensus_votes` was not summed in a 2-pass ranking before dedup (`desc_dist` flat at `0.0`).
- **Threshold `>= 0.50` remains strictly unchanged** — overall verdict remains **`HOLD`**.

## Remaining Blockers
- Implement 2-pass consensus voting / best-descriptor-distance ranking before dedup (pre-PnP only — no inlier-conditioned pruning) and inspect `frame_00023` (`raw_pool_count: 0`, boundary drop).
- Historical `2020` video (not `2026`), zero measured non-collinear rigid controls or independent check distances, `27,531` accepted sparse points in `10` detached clusters remain separate, and LiDAR strict `1 m` holdout remains **`FAIL/HOLD`** (`261/4,354` = `6.0%`).
