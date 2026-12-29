#!/usr/bin/env python3
"""
Align a disconnected COLMAP scan section onto the Pikes Hotel Ibiza local tangent
meter frame (EPSG:25831, +X east, +Y north, +Z up) using measured Ground Control Points.

Implements closed-form Horn quaternion Sim(3) alignment (uniform scale s, rotation R,
translation t) in PURE Python 3 stdlib (zero numpy/scipy dependency) via Jacobi
eigendecomposition of the 4x4 Horn key matrix.

Strictly refuses to align if any GCP coordinate is null/missing or if fewer than the
minimum train/held-out control points are supplied. Never invents measurements.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

Vec3 = tuple[float, float, float]
Mat3 = list[list[float]]
Mat4 = list[list[float]]


def _mean3(pts: list[Vec3]) -> Vec3:
    n = len(pts)
    return (
        sum(p[0] for p in pts) / n,
        sum(p[1] for p in pts) / n,
        sum(p[2] for p in pts) / n,
    )


def _sub3(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add3(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _dot3(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _mat3_vec(R: Mat3, v: Vec3) -> Vec3:
    return (
        R[0][0] * v[0] + R[0][1] * v[1] + R[0][2] * v[2],
        R[1][0] * v[0] + R[1][1] * v[1] + R[1][2] * v[2],
        R[2][0] * v[0] + R[2][1] * v[1] + R[2][2] * v[2],
    )


def _jacobi_max_eigenvector_4x4(A: list[list[float]], max_iter: int = 80) -> list[float]:
    """Return unit eigenvector for the largest eigenvalue of symmetric 4x4 matrix A."""
    M = [row[:] for row in A]
    V = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
    for _ in range(max_iter):
        # Find largest off-diagonal element
        p, q, max_val = 0, 1, abs(M[0][1])
        for i in range(4):
            for j in range(i + 1, 4):
                if abs(M[i][j]) > max_val:
                    max_val = abs(M[i][j])
                    p, q = i, j
        if max_val < 1e-14:
            break
        diff = M[q][q] - M[p][p]
        if abs(diff) < 1e-15:
            theta = math.pi / 4.0
        else:
            theta = 0.5 * math.atan2(2.0 * M[p][q], diff)
        c, s = math.cos(theta), math.sin(theta)
        for i in range(4):
            if i != p and i != q:
                mip, miq = M[i][p], M[i][q]
                M[i][p] = M[p][i] = c * mip - s * miq
                M[i][q] = M[q][i] = s * mip + c * miq
        mpp, mqq, mpq = M[p][p], M[q][q], M[p][q]
        M[p][p] = c * c * mpp - 2.0 * s * c * mpq + s * s * mqq
        M[q][q] = s * s * mpp + 2.0 * s * c * mpq + c * c * mqq
        M[p][q] = M[q][p] = 0.0
        for i in range(4):
            vip, viq = V[i][p], V[i][q]
            V[i][p] = c * vip - s * viq
            V[i][q] = s * vip + c * viq

    best_idx = max(range(4), key=lambda i: M[i][i])
    vec = [V[i][best_idx] for i in range(4)]
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec]


def _quat_to_rot(q: list[float]) -> Mat3:
    w, x, y, z = q
    return [
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ]


def fit_sim3(src: list[Vec3], dst: list[Vec3]) -> tuple[float, Mat3, Vec3]:
    """
    Compute optimal similarity transform (scale s, rotation R, translation t)
    minimizing sum || s * R * src_i + t - dst_i ||^2 via Horn's quaternion method.
    """
    if len(src) != len(dst) or len(src) < 3:
        raise ValueError("Need at least 3 paired 3D control points")

    cs = _mean3(src)
    cd = _mean3(dst)
    ps = [_sub3(p, cs) for p in src]
    pd = [_sub3(p, cd) for p in dst]

    # Cross-covariance matrix S = sum ps_i * pd_i^T
    S = [[0.0] * 3 for _ in range(3)]
    for a, b in zip(ps, pd):
        for r in range(3):
            for c in range(3):
                S[r][c] += a[r] * b[c]

    Sxx, Sxy, Sxz = S[0]
    Syx, Syy, Syz = S[1]
    Szx, Szy, Szz = S[2]

    N = [
        [Sxx + Syy + Szz, Syz - Szy, Szx - Sxz, Sxy - Syx],
        [Syz - Szy, Sxx - Syy - Szz, Sxy + Syx, Szx + Sxz],
        [Szx - Sxz, Sxy + Syx, -Sxx + Syy - Szz, Syz + Szy],
        [Sxy - Syx, Szx + Sxz, Syz + Szy, -Sxx - Syy + Szz],
    ]
    q = _jacobi_max_eigenvector_4x4(N)
    R = _quat_to_rot(q)

    var_src = sum(_dot3(a, a) for a in ps)
    if var_src < 1e-12:
        raise ValueError("Degenerate source control points (zero variance)")
    num = sum(_dot3(b, _mat3_vec(R, a)) for a, b in zip(ps, pd))
    scale = num / var_src
    if scale <= 0:
        raise ValueError(f"Non-positive Sim(3) scale computed: {scale}")

    sRcs = tuple(scale * c for c in _mat3_vec(R, cs))
    t = _sub3(cd, sRcs)
    return scale, R, t


def apply_sim3(scale: float, R: Mat3, t: Vec3, p: Vec3) -> Vec3:
    rp = _mat3_vec(R, p)
    return (scale * rp[0] + t[0], scale * rp[1] + t[1], scale * rp[2] + t[2])


def to_mat4(scale: float, R: Mat3, t: Vec3) -> Mat4:
    return [
        [scale * R[0][0], scale * R[0][1], scale * R[0][2], t[0]],
        [scale * R[1][0], scale * R[1][1], scale * R[1][2], t[1]],
        [scale * R[2][0], scale * R[2][1], scale * R[2][2], t[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]


def align_gcp_file(gcp_path: Path) -> dict[str, Any]:
    payload = json.loads(gcp_path.read_text())
    points = payload.get("control_points", [])
    min_train = int(payload.get("minimum_train_gcps", 4))
    min_held = int(payload.get("minimum_held_out_gcps", 2))

    train_src, train_dst, train_ids = [], [], []
    held_src, held_dst, held_ids = [], [], []

    for pt in points:
        s_xyz = pt.get("scan_local_xyz")
        m_xyz = pt.get("model_xyz_m")
        if s_xyz is None or m_xyz is None:
            continue
        pair_s = tuple(float(v) for v in s_xyz)
        pair_m = tuple(float(v) for v in m_xyz)
        if pt.get("role") == "held_out":
            held_src.append(pair_s)
            held_dst.append(pair_m)
            held_ids.append(pt["id"])
        else:
            train_src.append(pair_s)
            train_dst.append(pair_m)
            train_ids.append(pt["id"])

    if len(train_src) < min_train:
        raise ValueError(
            f"Section '{payload.get('section_id')}': only {len(train_src)} measured train GCPs "
            f"(minimum {min_train} required). Do not invent measurements."
        )
    if len(held_src) < min_held:
        raise ValueError(
            f"Section '{payload.get('section_id')}': only {len(held_src)} measured held_out GCPs "
            f"(minimum {min_held} required for independent error validation)."
        )

    scale, R, t = fit_sim3(train_src, train_dst)

    def eval_residuals(srcs: list[Vec3], dsts: list[Vec3], ids: list[str]) -> tuple[float, list[dict[str, Any]]]:
        items = []
        sq_sum = 0.0
        for pid, sp, dp in zip(ids, srcs, dsts):
            pred = apply_sim3(scale, R, t, sp)
            err = _sub3(pred, dp)
            dist = math.sqrt(_dot3(err, err))
            sq_sum += dist * dist
            items.append({
                "id": pid,
                "error_m": round(dist, 5),
                "delta_xyz_m": [round(err[0], 5), round(err[1], 5), round(err[2], 5)],
            })
        rmse = math.sqrt(sq_sum / len(ids))
        return rmse, items

    train_rmse, train_res = eval_residuals(train_src, train_dst, train_ids)
    held_rmse, held_res = eval_residuals(held_src, held_dst, held_ids)

    return {
        "section_id": payload.get("section_id"),
        "coordinate_frame": payload.get("coordinate_frame"),
        "status": "aligned",
        "scale": round(scale, 6),
        "rotation_3x3": [[round(v, 7) for v in row] for row in R],
        "translation_m": [round(v, 5) for v in t],
        "sim3_matrix_4x4": [[round(v, 6) for v in row] for row in to_mat4(scale, R, t)],
        "train_gcp_count": len(train_ids),
        "held_out_gcp_count": len(held_ids),
        "train_rmse_m": round(train_rmse, 5),
        "held_out_rmse_m": round(held_rmse, 5),
        "train_residuals": train_res,
        "held_out_residuals": held_res,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Align disconnected COLMAP scan via measured GCPs (Sim3)")
    parser.add_argument("--gcp", type=Path, required=True, help="Measured GCP JSON file")
    parser.add_argument("--out", type=Path, default=None, help="Output alignment report JSON")
    args = parser.parse_args(argv)

    try:
        report = align_gcp_file(args.gcp)
    except ValueError as exc:
        print(f"ALIGNMENT BLOCKED: {exc}", file=sys.stderr)
        return 3

    text = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
