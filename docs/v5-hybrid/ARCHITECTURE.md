# V5 Photoreal Hybrid — Architecture

## Goal
Layer real, permission-cleared photogrammetry and Gaussian Splat reconstructions onto the preserved V4 architectural baseline without inventing unscanned geometry, leaking private footage, or altering `main` / GitHub Pages prior to review.

## Branch & Baseline Isolation
- **Preserved baseline (`main`):** `sculta/pikes_hotel_ibiza_v3.sculta`, `exports/pikes_hotel_ibiza.glb`, `web/`, and `.github/workflows/sculta-build.yml` are untouched.
- **Isolated development branch (`v5/photoreal-hybrid`):** All V5 Hybrid code lives under new paths:
  - `pipeline/` — COLMAP orchestration, pure-Python `Sim(3)` GCP alignment, sparse TXT validation, permission-gated 3DGS wrapper, and section manifest.
  - `viewer-hybrid/` — Hybrid Three.js viewer supporting `Arch`, `Point Cloud`, `Gaussian Splat`, and `Hybrid` modes, ground-level walkthrough, and mobile touch controls.
  - `tests/` — Stdlib `unittest` suite verifying math, validation thresholds, privacy rules, dry-runs, and hard blocks.
  - `docs/v5-hybrid/` — Architecture, GPU assessment, and recorded test evidence.

## Disconnected Sections Model
Real-world footage is captured in separate passes that may not yet share visual overlap. `pipeline/sections.manifest.json` tracks each section independently:

| Section ID | Status | Permission Cleared | Policy |
|---|---|---|---|
| `entrance_stairs` | `sparse_ready` | `false` | `do_not_invent` |
| `pool_club_tropicana` | `awaiting_capture` | `false` | `do_not_invent` |
| `room_39` | `awaiting_capture` | `false` | `do_not_invent` |

Missing sections are explicitly marked with wireframe coverage bounds in `viewer-hybrid/index.html` rather than filled with invented geometry.

## Coordinate Conventions & Alignment
- **Sculta / OSM / GCP Frame:** `EPSG:25831` local tangent meters centered at `38.99100° N, 1.32015° E` (`+X` east, `+Y` north, `+Z` up).
- **COLMAP Local Frame:** Arbitrary similarity gauge (`scale`, `rotation`, `translation` unconstrained until aligned).
- **Alignment (`align_sections.py`):** Closed-form Horn quaternion `Sim(3)` fit on measured `train` GCPs (`>= 4` required), validated on independent `held_out` GCPs (`>= 2` required).
- **Three.js Viewer Frame (glTF Y-up):** `toThree(sx, sy, sz) = (sx, sz, -sy)`.

## Privacy & Governance Gates
1. **Gitignore boundary:** Raw video, extracted frames, COLMAP SQLite databases, and private point/splat exports are blocked at repository level.
2. **Synthetic labeling:** `viewer-hybrid/data/test_synthetic_cloud.json` carries `"synthetic_test_data": true` and is used solely to test viewer rendering pipelines—never represented as real footage.
3. **Permission gate:** `splat_pipeline.py` requires dual confirmation (manifest flag + CLI flag) before producing a runnable command.
4. **Local-only client loading:** `viewer-hybrid/index.html` supports drag/file-picker loading of local `.json`, `.ply`, or `.splat` files directly in browser memory without uploading footage.
