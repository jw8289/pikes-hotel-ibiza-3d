# Issue #6 — Final Bounded Descriptor Diagnostic & Hard-Stop Verdict (`WITHHELD_HARD_STOP`)

Date: `2026-12-30`
Branch: `v5/photoreal-hybrid` (`d0a83a3` code; `main` `972c128` untouched)
Runtime: Google Colab, `pycolmap==3.13.0` CPU fixed-map PnP (`4.0 px` RANSAC, `1920×1080`), **frozen `Model 0`**, **real `(N, 128)` `uint8` SQLite descriptor blobs**

> **Privacy & Labelling:** Aggregate metrics only. No source video, extracted frames, COLMAP DBs, point clouds, camera poses, or private Drive paths/links are stored or published. Historical `2020` footage (`1920×1080`) — **not** present-day `2026` or a surveyed model.

## Identical Frozen Digests (Pre & Post Verified)
- `source_sha256`: `c08ed625893a2b4af69e7b2030d205a31e2bb345eedbed4e46bed391e63cb9be`
- `frames_digest`: `44f97bb86bd87d17f4b5f873083ce71a92306cb0c520853be211a5682f5d0b7b`
- `plan_digest`: `50f3bf4da2dcc37d17811665699f1a7388a5c073525e838a965a6078578e245d`
- `model_digest` (`Model 0`): `00079dbd5935674662e081b5a849f1eb4ed119cb8b0d207b9406a896db90b9b2`
- `map_immutable_verified`: **`true`**

## Camera Model & Intrinsics Evidence
- Recorded camera (`#1`): `SIMPLE_RADIAL`, `1920×1080`, **`params: [f=745.4261, cx=960.0, cy=540.0, k1=-0.0637]`**
- Note: initial focal prior during extraction was `2304.0 px`; bundle adjustment shifted `f` down by `~3.1×` to `745.4 px` (ultra-wide ~`104°` HFOV). No calibration refit performed.

## Final Aggregate Result (`descriptor_lowe_mutual_multiview`, `min_support=2`, `lowe=0.80`)
- `localized_count`: **`4 / 5` (`0.80`)** (`rate_gate_ok: true`)
- `min_accepted_unique_inliers`: **`736`**
- `median_inlier_ratio`: **`0.1152`** (`ratio_gate_ok: false` vs unchanged **`>= 0.50`**)
- `median_rmse_px`: **`2.6871 px`** | `mean_rmse_px`: **`2.6205 px`**
- `cheirality_rejected`: **`0`** across all accepted poses
- **`hard_stop_verdict`:** **`WITHHELD_HARD_STOP`** (`hard_stop_triggered: true`)

## Per-Frame Controlled Evidence (All 5 Held-Outs, Failures Preserved)

| Frame | Desc Blob (`uint8`, `128`) | `tvg.config` Histogram | Raw Mutual | Invalid | Unique `(kp,p3)` | 1-View Drop | Ambig / 1:1 | Pre-PnP | Inliers | Ratio | Grid (`4×4`) / BBox | Med / P95 / Max (px) | RMSE (px) |
|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---|---|---:|
| `frame_00003` | `10,565` ✅ | `{valid:3: 13}` | `49,024` | `2,949` | `5,625` | `307` | `54 / 95` | `5,169` | `742` | `0.1435` | `7/16` / `0.388` | `1.92 / 3.94 / 5.27` | `2.3021` |
| `frame_00008` | `9,450` ✅ | `{valid:3: 9, valid:6: 4}` | `61,350` | `4,152` | `6,756` | `262` | `76 / 161` | `6,257` | `736` | `0.1176` | `4/16` / `0.339` | `2.21 / 4.68 / 12.87` | `2.8057` |
| `frame_00013` | `13,755` ✅ | `{valid:3: 4, valid:6: 9}` | `86,970` | `7,364` | `9,705` | `291` | `44 / 202` | `9,168` | `1,035` | `0.1129` | **`3/16` / `0.096`** | `2.07 / 4.82 / 6.63` | `2.6667` |
| `frame_00018` | `13,782` ✅ | `{valid:3: 6, valid:6: 7}` | `87,838` | `7,263` | `9,881` | `271` | `80 / 197` | `9,333` | `899` | `0.0963` | `4/16` / `0.397` | `2.02 / 4.59 / 11.05` | `2.7076` |
| `frame_00023` | `10,351` ✅ | **`{empty:0: 13}`** | `1,026` | `403` | `342` | `221` | `2 / 5` | `114` | **`5`** | `0.0439` | `3/16` / `0.348` | `0.00` (degen) | `0.0000` |

## Definitive Conclusions & Hard Stop
1. **All 5 descriptor blobs validated (`uint8`, `128`, exact row alignment, `descriptor_status: "available"`).** Even with real L2 Lowe-ratio (`0.80`) + reciprocal mutual matching + multiview track consensus (`min_support=2`), the median inlier ratio is **`0.1152`** — far below **`0.50`**.
2. **`frame_00023` definitively explained:** all `13` registered pairs report `tvg.config == 0` (`UNDEFINED`) with **zero** geometric inliers (`empty_inliers:0`), yielding only `5` degenerate PnP inliers (`0.0 px` residual) from `114` real descriptor candidates. It does **not** share usable 3D geometry with `Model 0`.
3. **Geometric/calibration evidence:** `SIMPLE_RADIAL` focal length collapsed `3.1×` (`2304.0` → `745.4 px`), `valid_inliers:6` (`PLANAR_OR_PANORAMIC`) accounts for `4/13`–`9/13` pairs on frames `00008`/`00013`/`00018`, and `frame_00013` packs all `1,035` inliers into **`9.6%` bbox area (`3/16` grid cells)**. *(Rolling shutter remains a hypothesis only.)*
4. **HARD STOP ENFORCED:** No further matcher tuning, calibration refits, threshold relaxation, or reruns on this historical `2020` `1080p` clip. Candidate is **withheld** with all negative evidence preserved.
5. **Preserved state:** `main` (`972c128`) and live Pages untouched; `27,531` accepted detached points in `10` clusters remain separate; Stage 1 LiDAR strict coverage (`261/4,354` = `6.0%`) remains **`HOLD`**.

## Next Priority (Per Issue #6)
Shift away from disconnected historical montage footage. Prioritize a single **permission-cleared continuous daytime capture route** (`reception → Plaza Mayor → restaurant → pool`) with stable exposure, `70–80%` overlap, and **measured non-collinear rigid control landmarks + independent check distances**.
