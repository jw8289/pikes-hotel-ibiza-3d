# Issue #6 — Controlled Multiview-Track Consistency A/B Diagnostic (`run_1798637961_0325e5`)

Date: `2026-12-30`
Branch: `v5/photoreal-hybrid` (`6a6c657` code; `main` `972c128` untouched)
Runtime: Google Colab, `pycolmap==3.13.0` CPU fixed-map PnP (`4.0 px` RANSAC, `1920×1080`), **frozen `Model 0`**

> **Privacy & Labelling:** Aggregate metrics only. No source video, extracted frames, COLMAP DBs, point clouds, camera poses, or private Drive paths/links are stored or published. Historical `2020` footage (`1920×1080`) — **not** present-day `2026` or a surveyed model.

## Identical Frozen Baseline & Digests
- `source_sha256`: `c08ed625893a2b4af69e7b2030d205a31e2bb345eedbed4e46bed391e63cb9be`
- `frames_digest`: `44f97bb86bd87d17f4b5f873083ce71a92306cb0c520853be211a5682f5d0b7b`
- `plan_digest`: `50f3bf4da2dcc37d17811665699f1a7388a5c073525e838a965a6078578e245d`
- `model_digest` (`Model 0`, pre & post both arms): `00079dbd5935674662e081b5a849f1eb4ed119cb8b0d207b9406a896db90b9b2`
- `map_immutable_verified`: **`true`** (both arms)
- `median_aggregation_rule`: `median_of_accepted_poses_only_failures_preserved_in_per_frame_and_rate`

## Controlled A/B Summary (Same Frozen Map, All 5 Held-Out Frames, Thresholds Unchanged)

| Arm | Localized | Min Unique Inliers | Median Inlier Ratio | Median RMSE (px) | Mean RMSE (px) | Cheirality Rejected | Map Immutable | Gate |
|---|---|---:|---:|---:|---:|---:|---|---|
| `two_view_geometry` | **`4/5` (`0.80`)** | `707` | `0.1035` | `2.3832` | `2.4193` | `0` | `true` | **HOLD** |
| **`multiview_consensus`** (`min_support=2`) | **`4/5` (`0.80`)** | `704` | **`0.1142`** | `2.3909` | `2.4060` | `0` | `true` | **HOLD** |

## Per-Frame Attrition Chain (`multiview_consensus`, `descriptor_status: "unavailable_missing"`)

| Frame | Raw Pool | Invalid kp/p3 | Unique Valid `(kp,p3)` | 1-View Drops | Ambiguity Drops | 1:1 Drops | Pre-PnP | Inliers | Ratio | Grid (`4×4`) | BBox Area | Med / P95 / Max (px) | RMSE (px) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---:|
| `frame_00003` | `46,102` | `2,500` | `5,369` | `239` | `34` | `47` | `5,049` | `745` | `0.1476` | `6/16` | `0.4098` | `1.996 / 3.817 / 4.769` | `2.3113` |
| `frame_00008` | `58,653` | `4,611` | `9,872` | `3,597` | `40` | `102` | `6,133` | `704` | `0.1148` | `4/16` | `0.3600` | `2.019 / 3.870 / 4.686` | `2.3635` |
| `frame_00013` | `82,986` | `17,085` | `31,074` | `22,531` | `38` | `91` | `8,414` | `956` | `0.1136` | `4/16` | `0.4831` | `2.072 / 3.934 / 13.776` | `2.5308` |
| `frame_00018` | `83,944` | `21,635` | `50,038` | **`42,800`** | `56` | `35` | `7,147` | `778` | **`0.1089`** | `4/16` | `0.4153` | `2.168 / 3.902 / 4.847` | `2.4183` |
| `frame_00023` | `0` | `0` | `0` | `0` | `0` | `0` | `0` | `0` | `0.0000` | — | — | `null` | `null` |

*Support-image histograms (`multiview_consensus`):*
- `frame_00003`: `{"1":239,"2":314,"3":328,"4":381,"5":361,"6":343,"7":340,"8":354,"9":377,"10":403,"11":418,"12":512,"13":999}`
- `frame_00008`: `{"1":3597,"2":379,"3":432,"4":460,"5":484,"6":446,"7":472,"8":456,"9":475,"10":554,"11":717,"12":1399,"13":1}`
- `frame_00013`: `{"1":22531,"2":1003,"3":1059,"4":1120,"5":1237,"6":1416,"7":2638,"8":70}`
- `frame_00018`: `{"1":42800,"2":2345,"3":4754,"4":138,"5":1}`

## Key Diagnostic Findings (**Verdict Remains `HOLD`**)
1. **Multiview consensus improved `frame_00018` ratio by `+48%` relative** (`0.0736` → `0.1089`, filtering `42,800` one-view unsupported candidates!) and raised overall median ratio from `0.1035` → **`0.1142`** — still well below the unchanged **`>= 0.50`** gate.
2. **Real root cause of low ratio is NOT just match pooling:**
   - Every accepted frame has `cheirality_rejected: 0`, `704–956` real unique inliers, **tight `4/16`–`6/16` grid dispersion** (`36–48%` bbox area), and **`p95 = 3.82–3.93 px`** hugging the `4.0 px` RANSAC ceiling (with `max` up to `13.78 px`).
   - `descriptor_status` is explicitly **`unavailable_missing`** because `pycolmap`'s DB stores matched index pairs rather than raw descriptor distances (no Lowe ratio / mutual check could run on DB pairs).
   - That points to **descriptor-level mismatching / foliage & repetitive texture / uncalibrated `SIMPLE_RADIAL` distortion or rolling shutter** on historical `2020` `1080p` video rather than simple match-table pooling.
3. **`frame_00023` disjoint failure observation:** reported `raw_pair_records_with_registered: 13`, `inlier_pair_records_with_registered: 13`, yet `raw_pair_pool: 0` (`zero_candidate_diagnosis: "unknown"`). In COLMAP/pycolmap, `exists_inlier_matches()` is true when a `two_view_geometries` DB row exists even with zero `inlier_matches` rows (`config == INVALID/UNCALIBRATED`). Next code check should inspect `tvg.config` directly so that case gets its own explicit diagnosis label.

## Preserved Boundaries
- **No threshold lowered (`0.50` ratio, `30` unique inliers, `4.0 px` RANSAC unchanged).**
- `main` (`972c128`) and live Pages untouched; no PR, CI, merge, deploy, or paid compute.
- Accepted inventory (`27,531` pts in `10` detached clusters) and Stage 1 LiDAR strict coverage (`261/4,354` = `6.0%`) remain **`HOLD`**.
