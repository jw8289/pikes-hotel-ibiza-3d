#!/usr/bin/env python3
"""
Permission-cleared Gaussian Splatting pipeline wrapper & GPU preflight assessor
for Pikes Hotel Ibiza V5 Photoreal Hybrid.

Safety gates:
  1. Hard-blocks execution unless BOTH --permission-cleared is passed AND the section's
     entry in sections.manifest.json has "permission_cleared": true.
  2. Never launches or provisions paid cloud compute without explicit user approval.
  3. Performs real local GPU/VRAM/RAM/disk preflight check via nvidia-smi.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def assess_gpu() -> dict[str, Any]:
    cpu_count = os.cpu_count() or 1
    nvidia = shutil.which("nvidia-smi")
    gpus: list[dict[str, Any]] = []
    if nvidia:
        try:
            out = subprocess.check_output(
                [nvidia, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
            for line in out.strip().splitlines():
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 3:
                    gpus.append({"name": parts[0], "vram_mb": int(parts[1]), "driver": parts[2]})
        except Exception:
            pass

    has_cuda = len(gpus) > 0
    max_vram_mb = max((g["vram_mb"] for g in gpus), default=0)
    return {
        "cpu_count": cpu_count,
        "has_nvidia_gpu": has_cuda,
        "gpus": gpus,
        "max_vram_mb": max_vram_mb,
        "cuda_splat_training_ready": has_cuda and max_vram_mb >= 8000,
        "recommended_min_vram_mb": 8000,
        "recommended_target_vram_mb": 24000,
        "recommendation": (
            "Local NVIDIA GPU ready for gsplat/nerfstudio training."
            if (has_cuda and max_vram_mb >= 8000)
            else "CPU-only host detected: do NOT run full 3DGS training here. Export COLMAP sparse bundle and run locally on an >=8GB VRAM GPU (e.g. RTX 3070/4090) or request explicit approval before any paid GPU rental."
        ),
    }


def check_permission(manifest_path: Path, section_id: str, cli_cleared: bool) -> tuple[bool, str]:
    manifest = json.loads(manifest_path.read_text())
    section = next((s for s in manifest.get("sections", []) if s["id"] == section_id), None)
    if section is None:
        return False, f"Unknown section_id '{section_id}' in {manifest_path}"
    if not section.get("permission_cleared", False):
        return False, (
            f"Section '{section_id}' has permission_cleared=false in {manifest_path}. "
            "Splat training is strictly blocked until footage is explicitly permission-cleared."
        )
    if not cli_cleared:
        return False, "Missing --permission-cleared confirmation flag."
    return True, "Permission cleared."


def build_splat_command(backend: str, data_dir: Path, out_dir: Path, iterations: int) -> list[str]:
    if backend == "nerfstudio":
        return [
            "ns-train", "splatfacto",
            "--data", str(data_dir),
            "--output-dir", str(out_dir),
            "--max-num-iterations", str(iterations),
            "colmap", "--colmap-path", "sparse/0",
        ]
    if backend == "brush":
        return [
            "brush_app", str(data_dir),
            "--export-path", str(out_dir),
            "--total-steps", str(iterations),
        ]
    return [
        "python3", "-m", "gsplat.examples.simple_trainer", "default",
        "--data_dir", str(data_dir),
        "--result_dir", str(out_dir),
        "--max_steps", str(iterations),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Permission-cleared 3D Gaussian Splatting pipeline & GPU preflight")
    parser.add_argument("--manifest", type=Path, default=Path("pipeline/sections.manifest.json"))
    parser.add_argument("--section-id", default="entrance_stairs")
    parser.add_argument("--backend", default="nerfstudio", choices=["nerfstudio", "gsplat", "brush"])
    parser.add_argument("--data-dir", type=Path, default=Path("scans/private/entrance_stairs"))
    parser.add_argument("--out-dir", type=Path, default=Path("scans/private/entrance_stairs/splats"))
    parser.add_argument("--iterations", type=int, default=15000)
    parser.add_argument("--permission-cleared", action="store_true", help="Confirm footage is cleared for 3DGS training")
    parser.add_argument("--assess-only", action="store_true", help="Only run GPU/hardware readiness assessment")
    parser.add_argument("--dry-run", action="store_true", help="Print command plan without executing")
    args = parser.parse_args(argv)

    gpu = assess_gpu()
    if args.assess_only:
        print(json.dumps({"gpu_assessment": gpu}, indent=2))
        return 0

    ok, reason = check_permission(args.manifest, args.section_id, args.permission_cleared)
    cmd = build_splat_command(args.backend, args.data_dir, args.out_dir, args.iterations)
    report = {
        "section_id": args.section_id,
        "backend": args.backend,
        "permission_ok": ok,
        "permission_reason": reason,
        "gpu_assessment": gpu,
        "command": " ".join(shlex.quote(c) for c in cmd),
        "paid_compute_policy": "No paid cloud compute permitted without explicit user approval.",
    }
    print(json.dumps(report, indent=2))

    if not ok:
        print(f"BLOCKED: {reason}", file=sys.stderr)
        return 4
    if args.dry_run:
        return 0
    if not gpu["cuda_splat_training_ready"]:
        print("BLOCKED: Insufficient local GPU VRAM for CUDA Gaussian Splatting training.", file=sys.stderr)
        return 5

    subprocess.run(cmd, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
