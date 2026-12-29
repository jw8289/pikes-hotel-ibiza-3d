# V5 Photoreal Hybrid — GPU & Compute Assessment

## Current Development VM Hardware Probe
Observed directly on this VM (`v5/photoreal-hybrid` build host):
- **CPU:** 4 vCPUs
- **RAM:** 15 GiB total (~14 GiB available at baseline)
- **Disk:** ~85 GiB free
- **GPU:** `NO_GPU_DETECTED` (`nvidia-smi` absent; CPU-only environment)
- **Binaries:** `python3` and `node` present; `ffmpeg`, `colmap`, `numpy`, and `scipy` are **not** installed.

> **Conclusion:** This VM can run pure-Python pipeline orchestration, `Sim(3)` alignment, validation, unit tests, and headless Three.js verification, **but cannot run CUDA-accelerated COLMAP SIFT or 3D Gaussian Splatting training locally.**

## CUDA VRAM Tiers for 3DGS Training (`nerfstudio` / `gsplat` / `brush`)

| Tier | VRAM | Typical Hardware | Estimated Time (15k–30k steps, ~150–300 frames) | Suitability |
|---|---|---|---|---|
| Below min | `< 8 GB` (or CPU-only) | Current VM / integrated GPU | Hours+ or OOM | **Not supported** (`splat_pipeline.py` exits `5`) |
| Minimum | `8 GB` | RTX 3070 / RTX 4060 | ~15–30 min (lower res / fewer Gaussians) | Entrance/stair single pass |
| Comfortable | `12–16 GB` | RTX 3060 12G / RTX 4070 Ti / T4 | ~10–20 min | Single section at 1600 px |
| Target | `24 GB` | RTX 3090 / RTX 4090 / L4 / A10G | ~4–10 min | Full-res multi-section splats + export compression |

## Compute Options & Cost Policy
1. **Included with Google AI Pro — Google Colab (Ready):**
   - `200` Colab compute units/month included with the user's Google AI Pro plan (no extra billing).
   - Preferred runtime: **L4 (24 GB)** (~`1.94 CU/hr`, fits full target VRAM); fallback: **T4 (16 GB)** (clears `8 GB` minimum).
   - Run via [pikes_v5_3dgs_colab.ipynb](../../pipeline/pikes_v5_3dgs_colab.ipynb), mounting private Google Drive so raw footage and `.ply`/`.splat` outputs never touch Git.
2. **Free / Local Workstation:**
   - Run `colmap_pipeline.py` and `splat_pipeline.py` on an owned local workstation with an NVIDIA GPU (`>= 8 GB` VRAM, ideally `16–24 GB`).
3. **Paid Cloud GPU (Requires Explicit Approval):**
   - **No paid compute has been provisioned or billed.**
   - Separate paid cloud GPUs are unnecessary while Google AI Pro Colab units cover single-section runs.

## Mobile Rendering Budget (`viewer-hybrid/`)
- Keep exported public/cleared splats trimmed and quantized (`.splat` / `.spz` / `.ksplat`) targeting `<= 300k–500k` Gaussians for mobile Safari/Chrome WebGL2 stability.
- Architectural baseline GLB + sparse point-cloud overlay remain lightweight fallbacks when splat data is absent or unloaded.
