# Issue #6 — Real Fixed-Map Pilot Log (`pilot_2020_1080p`, Historical 2020)

Date: `2026-12-29`
Branch: `v5/photoreal-hybrid` (at `d9e32a3`; `main` `972c128` untouched)
Runtime: Google Colab Tesla T4 (`14.6 GB` VRAM / `15,360 MB`), `pycolmap==3.13.0` CPU SfM + fixed-map PnP RANSAC (`4.0 px` threshold)

> **Privacy & Labelling:** Aggregate metrics only. No source video, extracted frames, COLMAP DBs, point clouds, camera poses, or private Drive links are stored or published. Footage is **historical 2020** (`1920×1080`), **not** present-day 2026 or a surveyed model.

## Offline LiDAR Tile Verification
- Source tile: `PNOA_2024_BAL_354-4318_H31_NPC03.laz` (`80 MB`, kept private/gitignored)
- SHA-256: `e0dcea1617e91935a62e38e7c56f277771497d030e4f466bb93e3d6a881e6b67` — **exact match (`source_verified: true`)**
- CRS / Datum: `EPSG:25831` / `EGM08` (`2024` acquisition, CC-BY 4.0 `scne.es`)
- Stage 1 ground holdout status: **`FAIL/HOLD`** preserved (`261/4,354` = `6.0%`)

## First Real Fixed-Map PnP Pilot (First 30s, `60` Frames at `2 fps`, `50` Train / `10` Held-Out)

| Model | Registered | 3D Points | Mean Reproj (px) | Classification | Held-Out Localized | Min Unique Inliers | Median Inlier Ratio | Median RMSE (px) | Map Immutable |
|---|---:|---:|---:|---|---|---:|---:|---:|---|
| `0` | **10** | **12,932** | `0.5897` | `private_sparse_geometry_validate_before_use` | `2 / 10` (`frame_00048`, `frame_00054`) | `306` | `0.1272` | `2.2981` | `true` |
| `1` | **8** | **1,300** | `0.4603` | `private_sparse_geometry_validate_before_use` | `1 / 10` (`frame_00012`) | `678` | `0.6766` | `2.0458` | `true` |
| `2` | `5` | `220` | `0.3247` | **`degenerate_or_tiny_withheld`** | `1 / 10` (`frame_00018`) | `62` | `1.0000` | `0.7422` | `true` |

### Key Takeaways & Gate Status (**HOLD — Not Promoted**)
- **Strongest sparse seed so far:** Model `0` alone recovered **`12,932` real `1080p` sparse 3D points** (~5s continuous segment) — exceeding all prior 480p/2018 historical pilot segments combined.
- **Immutability verified:** Every model passed before/after directory hashing (`map_immutable_verified: true`).
- **Degenerate guard worked on real data:** Model `2` was withheld (`< 8` images) despite its low `0.3247 px` residual.
- **Fix landed:** `d9e32a3` updated `localize_heldout_fixed_map` to use `pycolmap 3.13` `pc.Database.open(str(db_path))` (`36/36` unit tests passing).
- **Why overall promotion remains `HOLD`:**
  1. Historical `2020` video (not current `2026` appearance).
  2. The blind `0–30 s` window crossed multiple cuts/fades (`frame_00001`: `189` SIFT features; `frame_00047`: `4` SIFT features), producing whole-clip held-out rates of `2/10`, `1/10`, `1/10` instead of single-shot `>= 75%`.
  3. Model `0` median held-out inlier ratio (`0.1272`) is below the `0.50` threshold.
  4. Zero measured non-collinear rigid control points or independent check distances exist yet (no alignment/merge/scale permitted).
