# Pikes Hotel Ibiza — V5 Photoreal Hybrid Pipeline

Zero-dependency Python 3 orchestrators for the isolated `v5/photoreal-hybrid` branch.
Existing V4 baseline files on `main` (`sculta/`, `exports/`, `web/`) remain untouched.

## Privacy & Safety Rules
- **Private footage stays out of Git.** `.gitignore` blocks `scans/raw/`, `scans/private/`, `scans/frames/`, `scans/**/images/`, `database.db*`, video files (`*.mp4`, `*.mov`, etc.), and raw 3D outputs (`*.ply`, `*.splat`, `*.spz`, `*.ksplat`).
- **No fabricated measurements.** `pipeline/gcp.template.json` uses `null` placeholders for `scan_local_xyz`; `align_sections.py` hard-blocks (exit `3`) until real measured values are provided.
- **No unauthorized 3DGS training.** `splat_pipeline.py` hard-blocks (exit `4`) unless both `sections.manifest.json` has `"permission_cleared": true` **and** `--permission-cleared` is passed.
- **No paid compute without approval.** Never launch cloud GPUs without explicit user sign-off.

## 1. Sparse Reconstruction (`colmap_pipeline.py`)

Stages: `extract_frames` (`ffmpeg`) → `segment_and_split` (deterministic held-out stride) → `feature_extractor` (SIFT) → `feature_matcher` (`sequential` or `exhaustive`) → `sparse_mapper` (incremental SfM) → `export_txt_model` (`TXT`).

Inspect the reproducible plan without binaries or private footage:
```bash
python3 pipeline/colmap_pipeline.py --dry-run --section-id entrance_stairs
```

Run on a workstation with `ffmpeg` and `colmap` installed:
```bash
python3 pipeline/colmap_pipeline.py \
  --section-id entrance_stairs \
  --video scans/private/entrance_stairs/capture.mp4 \
  --workspace scans/private/entrance_stairs \
  --fps 2.0 \
  --held-out-stride 5 \
  --matcher sequential \
  --overlap 12 \
  --manifest-out scans/private/entrance_stairs/run_manifest.json
```

Use `--matcher exhaustive` for multi-pass loop-heavy captures such as the pool or Room 39.

## 2. Validate Sparse Reconstruction (`validate_reconstruction.py`)

Parses `cameras.txt`, `images.txt`, and `points3D.txt` and checks registration ratio, point count, track length, spatial bounding box, and mean/median/P95 reprojection error (px):
```bash
python3 pipeline/validate_reconstruction.py \
  --sparse-txt scans/private/entrance_stairs/sparse/0_txt \
  --total-train-frames 120 \
  --max-reproj-px 1.5 \
  --min-reg-ratio 0.80 \
  --out scans/private/entrance_stairs/validation_report.json
```

## 3. Align Disconnected Sections (`align_sections.py`)

Fits a closed-form Horn quaternion `Sim(3)` transform (scale, rotation, translation) in pure Python 3 from measured train GCPs and evaluates independent held-out GCP RMSE:
```bash
# Expected to exit 3 on the unmeasured template:
python3 pipeline/align_sections.py --gcp pipeline/gcp.template.json

# Once real scan_local_xyz measurements are recorded in a private copy:
python3 pipeline/align_sections.py \
  --gcp scans/private/entrance_stairs/gcp_measured.json \
  --out scans/private/entrance_stairs/alignment_report.json
```

Minimum requirements: `>= 4` measured `train` GCPs and `>= 2` measured `held_out` GCPs.

## 4. Gaussian Splatting Preflight & Training (`splat_pipeline.py`)

Check local GPU/VRAM readiness:
```bash
python3 pipeline/splat_pipeline.py --assess-only
```

Dry-run or execute (requires `permission_cleared: true` in `pipeline/sections.manifest.json` **and** `--permission-cleared`, plus `>= 8 GB` NVIDIA VRAM for local training):
```bash
python3 pipeline/splat_pipeline.py \
  --section-id entrance_stairs \
  --backend nerfstudio \
  --data-dir scans/private/entrance_stairs \
  --out-dir scans/private/entrance_stairs/splats \
  --iterations 15000 \
  --dry-run
```

## Capture Protocol for Remaining Disconnected Sections

### `pool_club_tropicana` (Club Tropicana Pool & Bar)
- **Overlap:** `>= 65%` consecutive frame overlap; walk at slow steady pace (`<= 1 m/s`), avoiding whip pans.
- **Coverage:** Full 360° perimeter loop around pool coping, blue DJ booth (turf roof + red crocodile), masonry bar (3 orange life rings + blue piers), 10-step stair, curved terracotta shower screen, and daybed terrace.
- **Loop closure:** Return to starting corner and re-walk at least 4–5 m of already-covered coping.
- **Lighting:** Consistent diffuse/golden-hour or shaded morning pass; avoid harsh specular noon glare on water where possible.
- **GCPs:** Record at least 6 unambiguous rigid corners (`pool_coping`, `dj_booth_base`, `pool_bar_masonry`, `bar_stair_s0`) with measured distances to the existing baseline.

### `room_39` (Room 39 Restaurant & Terrace)
- **Overlap:** `>= 65%` overlap along facade sweeps plus stepped elevation passes (ground-level colonnade + upper 1F terrace sightline).
- **Coverage:** Cobalt-blue GF colonnade, 3 turquoise sheep ledge, yellow 1F terrace, and transition doorway toward Pamela's courtyard stone arch.
- **Loop closure:** Tie both ends of the colonnade sweep back into the courtyard arch path.
- **GCPs:** Record at least 6 rigid architectural corners (`room39_gf_base`, `room39_blue_cols`, `pamelas_stone_arch`).
