# V5 Photoreal Hybrid — Test Evidence

Recorded on isolated branch `v5/photoreal-hybrid` (branched from preserved baseline `main` commit `972c128`).

## 1. Hardware & Environment Probe
- **CPU:** 4 vCPUs
- **RAM:** 15 GiB total (~14 GiB free at baseline)
- **Disk:** ~85 GiB free
- **GPU:** None (`has_nvidia_gpu: false`, `cuda_splat_training_ready: false`)
- **Missing external binaries:** `ffmpeg: false`, `colmap: false`
- **Available runtime:** Python 3.12 stdlib (`/opt/pyenv/versions/3.12.16/bin/python3`), Node.js

## 2. Unit & Integration Test Suite (`tests/test_v5_hybrid.py`)
Command:
```bash
python3 -m unittest discover -s tests -v
```
Result: **14/14 tests passed in 0.201s (`OK`).**
- `TestAlignSections.test_sim3_recovers_known_transform` — **ok** (Horn quaternion `Sim(3)` recovers scale, rotation, translation; held-out error `< 1e-4 m`)
- `TestAlignSections.test_align_gcp_file_with_held_out_validation` — **ok** (4 train + 2 held-out GCPs)
- `TestAlignSections.test_template_blocks_null_measurements` — **ok** (raises `ValueError` on `pipeline/gcp.template.json`)
- `TestColmapPipeline.test_dry_run_emits_all_six_stages` — **ok**
- `TestColmapPipeline.test_split_frames_deterministic` — **ok** (12 frames → 10 train / 2 held-out at stride 5)
- `TestValidateReconstruction.test_valid_sparse_dir_passes` — **ok** (mean/median/P95 reprojection error, track length, registration ratio)
- `TestValidateReconstruction.test_high_reprojection_error_fails` — **ok**
- `TestSplatPipeline.test_assess_only_reports_hardware` — **ok**
- `TestSplatPipeline.test_permission_gate_allows_entrance_stairs_dry_run_with_cli_flag` — **ok** (exit `0`, `permission_ok: true`)
- `TestSplatPipeline.test_permission_gate_blocks_entrance_stairs_without_cli_flag` — **ok** (exit `4`)
- `TestSplatPipeline.test_permission_gate_blocks_uncaptured_pool_section` — **ok** (exit `4`)
- `TestSplatPipeline.test_permission_gate_requires_cli_flag_even_when_manifest_cleared` — **ok**
- `TestManifestAndPrivacy.test_sections_manifest_integrity` — **ok** (`entrance_stairs: permission_cleared=true`; `pool_club_tropicana` and `room_39` remain `false`)
- `TestManifestAndPrivacy.test_gitignore_blocks_private_media` — **ok**

## 3. CLI Dry-Runs & Safety Gates
- `python3 pipeline/colmap_pipeline.py --dry-run --section-id entrance_stairs` → exit `0`, emitted all 6 stages (`extract_frames`, `segment_and_split`, `feature_extractor`, `feature_matcher`, `sparse_mapper`, `export_txt_model`), flagged `tools_available: {"ffmpeg": false, "colmap": false}`.
- `python3 pipeline/splat_pipeline.py --assess-only` → exit `0`, `has_nvidia_gpu: false`, `cuda_splat_training_ready: false`, `recommended_min_vram_mb: 8000`, `recommended_target_vram_mb: 24000`.
- `python3 pipeline/splat_pipeline.py --section-id entrance_stairs --permission-cleared --dry-run` → exit **`0`** (`permission_ok: true`, prints `ns-train splatfacto ...` plan).
- `python3 pipeline/splat_pipeline.py --section-id entrance_stairs --permission-cleared` → exit **`5`** (`BLOCKED: Insufficient local GPU VRAM for CUDA Gaussian Splatting training.`).
- `python3 pipeline/splat_pipeline.py --section-id pool_club_tropicana --permission-cleared --dry-run` → exit **`4`** (`permission_cleared=false`).
- `python3 pipeline/align_sections.py --gcp pipeline/gcp.template.json` → exit **`3`** (`ALIGNMENT BLOCKED: Section 'entrance_stairs': only 0 measured train GCPs (minimum 4 required). Do not invent measurements.`).

## 4. Hybrid Viewer Verification (`viewer-hybrid/`)
Served locally via `python3 -m http.server 8129` and verified in headless browser at desktop (`1280×720`) and mobile (`390×844`):
- **Console errors:** `0`
- **Main document HTTP status:** `200 OK`
- **Baseline rendering:** Pikes Hotel GLB + 2024 PNOA aerial ground plane load and render cleanly.
- **Disconnected sections panel:**
  - `Entrance & Staircase` — `SPARSE READY` (`Permission: Pending · Align: awaiting_measured_gcps`)
  - `Club Tropicana Pool & Bar` — `AWAITING CAPTURE` (`Permission: Pending · Align: not_captured`)
  - `Room 39 Restaurant & Terrace` — `AWAITING CAPTURE` (`Permission: Pending · Align: not_captured`)
  - Footer explicitly flags: `Loaded 370 SYNTHETIC test points around Entrance Portico (not real Pikes footage).`
- **Mode switches:** `Arch`, `Point Cloud`, `Gaussian Splat` (honest empty/awaiting state), and `Hybrid` all toggle cleanly.
- **Walkthrough & Touch Pad:** `Walkthrough` toggles ground-level `1.65 m` eye-height mode (`WASD`/Arrows + drag to look); `Touch Pad` toggles virtual joystick and `Drag screen to look` pill.
- **Mobile (`390×844`):** Zero horizontal overflow or clipping; top pill bars, Disconnected Scan Sections card, and bottom Touch Pad sit cleanly without overlap. (Known minor UI polish on desktop `1280×720`: virtual joystick overlaps bottom of the Disconnected Scan Sections card if both are left expanded simultaneously.)

## 5. Actual Scan Coverage & Open Blockers
- **Entrance & Staircase (`entrance_stairs`):** Sparse reconstruction exists privately off-repo; **not aligned** (awaiting measured `scan_local_xyz` GCPs) and **not permission-cleared** for 3DGS training or publishing.
- **Club Tropicana Pool & Bar (`pool_club_tropicana`):** Not yet captured. Requires separate overlapping pass (`>= 65%` overlap + loop closure).
- **Room 39 Restaurant & Terrace (`room_39`):** Not yet captured. Requires separate overlapping pass (`>= 65%` overlap + loop closure).
- **Real footage registration / reprojection error:** Cannot be executed inside this VM because private footage is not stored here and `colmap`/`ffmpeg` are absent; validation parser (`validate_reconstruction.py`) is tested against synthetic COLMAP TXT fixtures and ready to run on the real `sparse/0_txt` export.
- **Gaussian splat training:** Blocked pending (1) permission clearance and (2) access to an `>= 8 GB` VRAM NVIDIA GPU (or explicit approval for paid cloud compute).
