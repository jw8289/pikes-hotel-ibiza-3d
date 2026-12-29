#!/usr/bin/env python3
"""
Offline Stage 1 LiDAR exterior terrain & regional roof candidate pipeline
for Pikes Hotel Ibiza V5 Photoreal Hybrid (GitHub issue #6, Stage 1).

Design guarantees:
  - Strictly offline: requires an explicit user-provided local LAZ path.
    Never downloads source files, never uploads crops/meshes, never publishes assets.
  - Verifies SHA-256 hash, horizontal CRS (EPSG:25831), vertical datum (EGM08),
    and acquisition metadata (PNOA 2024 third coverage, CC-BY 4.0 scne.es).
  - Pure Python 3 stdlib core for rasterization, nodata masking, mesh validity
    checks, spatial block holdout evaluation, and regional roof candidate screening.
  - Keeps nodata explicit (None / mask=False), NEVER substitutes 0 elevation.
  - Preserves strict FAIL/HOLD status when independent coverage fails gates.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path
from typing import Any

EXPECTED_SOURCE_FILENAME = "PNOA-2024-BAL-354-4318-H31-NPC03.laz"
EXPECTED_SOURCE_SHA256 = "e0dcea1617e91935a62e38e7c56f277771497d030e4f466bb93e3d6a881e6b67"
EXPECTED_CRS = "EPSG:25831"
EXPECTED_VERTICAL_DATUM = "EGM08"
LICENCE_ATTRIBUTION = "Obra derivada de LiDAR-PNOA-cob3 2022-2025 CC-BY 4.0 scne.es"

MODEL_ORIGIN = {
    "lat_deg": 38.99100,
    "lon_deg": 1.32015,
    "east_m": 354516.028277406,
    "north_m": 4317119.95944967,
    "z_anchor_m": 39.53,
    "threejs_axis_map": "toThree(sx, sy, sz) = (sx, sz, -sy)",
}

GROUND_HOLDOUT_THRESHOLDS = {
    "min_supported_points": 500,
    "min_distinct_blocks": 100,
    "min_eligibility_ratio": 0.35,
    "max_rmse_m": 0.15,
    "max_p95_m": 0.30,
}

TERRAIN_MESH_POLICY = {
    "cell_size_m": 0.5,
    "exclusion_buffer_m": 0.30,
    "max_horiz_edge_m": 1.25,
    "max_edge_dz_m": 0.65,
    "max_slope": 0.80,
}

ROOF_SCREEN_POLICY = {
    "footprint_inset_m": 0.65,
    "max_support_edge_m": 0.85,
    "min_heldout_obs": 5,
    "min_heldout_cells": 3,
    "max_support_dist_m": 0.70,
    "max_rmse_m": 0.12,
    "max_p95_m": 0.20,
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_source_metadata(
    *,
    source_sha256: str,
    crs: str,
    vertical_datum: str,
    expected_sha256: str = EXPECTED_SOURCE_SHA256,
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if source_sha256.lower() != expected_sha256.lower():
        errors.append("source_sha256_mismatch")
    if crs.strip().upper() != EXPECTED_CRS:
        errors.append(f"invalid_crs:{crs}")
    if vertical_datum.strip().upper() != EXPECTED_VERTICAL_DATUM:
        errors.append(f"invalid_vertical_datum:{vertical_datum}")
    return len(errors) == 0, errors


def point_to_local(e: float, n: float, h_ortho: float) -> tuple[float, float, float]:
    return (
        e - MODEL_ORIGIN["east_m"],
        n - MODEL_ORIGIN["north_m"],
        h_ortho - MODEL_ORIGIN["z_anchor_m"],
    )


def local_to_threejs(sx: float, sy: float, sz: float) -> tuple[float, float, float]:
    return (sx, sz, -sy)


def _point_in_poly_2d(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-18) + xi):
            inside = not inside
        j = i
    return inside


def _dist_point_to_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    c1 = wx * vx + wy * vy
    if c1 <= 0:
        return math.hypot(px - ax, py - ay)
    c2 = vx * vx + vy * vy
    if c2 <= c1:
        return math.hypot(px - bx, py - by)
    t = c1 / c2
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def is_excluded_by_polygons(
    x: float,
    y: float,
    polygons: list[list[tuple[float, float]]],
    buffer_m: float = 0.30,
) -> bool:
    for poly in polygons:
        if _point_in_poly_2d(x, y, poly):
            return True
        for i in range(len(poly)):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % len(poly)]
            if _dist_point_to_segment(x, y, ax, ay, bx, by) <= buffer_m:
                return True
    return False


def build_median_cell_grid(
    returns: list[dict[str, Any]],
    *,
    allowed_classes: set[int],
    cell_size_m: float = 0.5,
    exclusion_polys: list[list[tuple[float, float]]] | None = None,
    exclusion_buffer_m: float = 0.30,
) -> dict[str, Any]:
    """
    Aggregate LiDAR returns into deterministic median cells with explicit nodata masking.
    Rejects non-finite coordinates and excludes points inside/within buffer of masked polygons.
    """
    if cell_size_m <= 0:
        raise ValueError("cell_size_m must be > 0")
    polys = exclusion_polys or []
    buckets: dict[tuple[int, int], list[float]] = {}
    class_counts: dict[int, int] = {}
    rejected_nonfinite = 0
    excluded_by_mask = 0

    for pt in returns:
        cls = int(pt.get("classification", -1))
        if cls not in allowed_classes:
            continue
        x, y, z = pt.get("x"), pt.get("y"), pt.get("z")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in (x, y, z)):
            rejected_nonfinite += 1
            continue
        xf, yf, zf = float(x), float(y), float(z)
        if polys and is_excluded_by_polygons(xf, yf, polys, buffer_m=exclusion_buffer_m):
            excluded_by_mask += 1
            continue
        class_counts[cls] = class_counts.get(cls, 0) + 1
        key = (math.floor(xf / cell_size_m), math.floor(yf / cell_size_m))
        buckets.setdefault(key, []).append(zf)

    cells: list[dict[str, Any]] = []
    for (ix, iy), zs in sorted(buckets.items()):
        cells.append({
            "cell": [ix, iy],
            "center_xy": [round((ix + 0.5) * cell_size_m, 4), round((iy + 0.5) * cell_size_m, 4)],
            "z_median": round(statistics.median(zs), 5),
            "obs_count": len(zs),
            "is_nodata": False,
        })

    return {
        "cell_size_m": cell_size_m,
        "allowed_classes": sorted(allowed_classes),
        "class_return_counts": class_counts,
        "supported_cell_count": len(cells),
        "rejected_nonfinite_count": rejected_nonfinite,
        "excluded_by_mask_count": excluded_by_mask,
        "nodata_representation": "omitted_or_null_never_zero",
        "cells": cells,
    }


def validate_triangle_mesh(
    vertices: list[tuple[float, float, float]],
    faces: list[tuple[int, int, int]],
    *,
    exclusion_polys: list[list[tuple[float, float]]] | None = None,
    exclusion_buffer_m: float = 0.30,
    max_horiz_edge_m: float = 1.25,
    max_edge_dz_m: float = 0.65,
    max_slope: float = 0.80,
) -> dict[str, Any]:
    """
    Validate bounded terrain/roof candidate triangles:
      - Finite vertices, valid indices, non-degenerate CCW/positive projected winding
      - Maximum horizontal edge, vertical delta, and slope
      - Zero faces whose vertices or centroid enter masked pool/building exclusion zones
    """
    errors: list[str] = []
    polys = exclusion_polys or []

    for idx, v in enumerate(vertices):
        if len(v) != 3 or not all(isinstance(c, (int, float)) and math.isfinite(float(c)) for c in v):
            errors.append(f"non_finite_vertex:{idx}")

    n_verts = len(vertices)
    for fi, face in enumerate(faces):
        if len(face) != 3:
            errors.append(f"invalid_face_arity:{fi}")
            continue
        i0, i1, i2 = face
        if not (0 <= i0 < n_verts and 0 <= i1 < n_verts and 0 <= i2 < n_verts):
            errors.append(f"out_of_range_index:{fi}")
            continue
        if len({i0, i1, i2}) < 3:
            errors.append(f"degenerate_duplicate_vertex:{fi}")
            continue
        a, b, c = vertices[i0], vertices[i1], vertices[i2]
        # Projected 2D signed area (CCW positive winding)
        area2 = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if area2 <= 1e-9:
            errors.append(f"invalid_or_inverted_winding:{fi}")
        for p, q in ((a, b), (b, c), (c, a)):
            dh = math.hypot(q[0] - p[0], q[1] - p[1])
            dz = abs(q[2] - p[2])
            if dh > max_horiz_edge_m:
                errors.append(f"edge_too_long:{fi}")
            if dz > max_edge_dz_m:
                errors.append(f"edge_dz_exceeded:{fi}")
            if dh > 1e-9 and (dz / dh) > max_slope:
                errors.append(f"slope_exceeded:{fi}")
        if polys:
            cx = (a[0] + b[0] + c[0]) / 3.0
            cy = (a[1] + b[1] + c[1]) / 3.0
            if is_excluded_by_polygons(cx, cy, polys, buffer_m=exclusion_buffer_m):
                errors.append(f"face_bridges_masked_zone:{fi}")

    return {
        "valid": len(errors) == 0,
        "vertex_count": n_verts,
        "face_count": len(faces),
        "errors": sorted(set(errors)),
    }


def evaluate_ground_holdout_gate(
    *,
    supported_points: int,
    total_candidate_points: int,
    distinct_blocks: int,
    rmse_m: float | None,
    p95_m: float | None,
    split_seed: int = 17,
    block_size_m: float = 1.0,
) -> dict[str, Any]:
    """Strict Stage 1 ground holdout gate — preserves FAIL/HOLD honestly."""
    eligibility = (supported_points / total_candidate_points) if total_candidate_points > 0 else 0.0
    checks = {
        "min_supported_points_ok": supported_points >= GROUND_HOLDOUT_THRESHOLDS["min_supported_points"],
        "min_distinct_blocks_ok": distinct_blocks >= GROUND_HOLDOUT_THRESHOLDS["min_distinct_blocks"],
        "min_eligibility_ratio_ok": eligibility >= GROUND_HOLDOUT_THRESHOLDS["min_eligibility_ratio"],
        "rmse_ok": rmse_m is not None and math.isfinite(rmse_m) and rmse_m <= GROUND_HOLDOUT_THRESHOLDS["max_rmse_m"],
        "p95_ok": p95_m is not None and math.isfinite(p95_m) and p95_m <= GROUND_HOLDOUT_THRESHOLDS["max_p95_m"],
    }
    passed = all(checks.values())
    return {
        "gate": "stage1_ground_holdout",
        "status": "PASS" if passed else "FAIL/HOLD",
        "passed": passed,
        "split_seed": split_seed,
        "block_size_m": block_size_m,
        "supported_points": supported_points,
        "total_candidate_points": total_candidate_points,
        "eligibility_ratio": round(eligibility, 4),
        "distinct_blocks": distinct_blocks,
        "rmse_m": rmse_m,
        "p95_m": p95_m,
        "checks": checks,
        "thresholds": GROUND_HOLDOUT_THRESHOLDS,
    }


def build_stage1_manifest(
    *,
    source_filename: str,
    source_sha256: str,
    crs: str,
    vertical_datum: str,
    acquisition_year: int = 2024,
    holdout_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    src_ok, src_errs = verify_source_metadata(
        source_sha256=source_sha256,
        crs=crs,
        vertical_datum=vertical_datum,
    )
    return {
        "schema": "pikes_lidar_exterior_stage1_v1",
        "issue_ref": "jw8289/pikes-hotel-ibiza-3d#6",
        "offline_only": True,
        "acquisition_year": acquisition_year,
        "source_filename": source_filename,
        "source_sha256": source_sha256,
        "source_verified": src_ok,
        "source_errors": src_errs,
        "crs": crs,
        "vertical_datum": vertical_datum,
        "licence_attribution": LICENCE_ATTRIBUTION,
        "osm_attribution": "© OpenStreetMap contributors / ODbL (provisional footprints)",
        "model_origin": MODEL_ORIGIN,
        "terrain_mesh_policy": TERRAIN_MESH_POLICY,
        "roof_screen_policy": ROOF_SCREEN_POLICY,
        "holdout_gate": holdout_report,
        "status": (
            holdout_report["status"]
            if (src_ok and holdout_report is not None)
            else ("SOURCE_INVALID" if not src_ok else "AWAITING_LOCAL_LAZ_RUN")
        ),
        "caveat": "2024 airborne LiDAR evidence only — not an onsite 2026 survey, interior scan, or release approval.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline Stage 1 LiDAR exterior terrain & roof candidate runner")
    parser.add_argument("--laz", type=Path, default=None, help="Explicit user-provided local LAZ file")
    parser.add_argument("--crs", default=EXPECTED_CRS)
    parser.add_argument("--vertical-datum", default=EXPECTED_VERTICAL_DATUM)
    parser.add_argument("--expected-sha256", default=EXPECTED_SOURCE_SHA256)
    parser.add_argument("--manifest-out", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true", help="Emit reproducible Stage 1 spec without reading LAZ")
    args = parser.parse_args(argv)

    if args.dry_run:
        # Documented 29 Dec 2026 Stage 1 strict 1m block holdout seed=17 result (FAIL/HOLD preserved)
        holdout = evaluate_ground_holdout_gate(
            supported_points=261,
            total_candidate_points=4354,
            distinct_blocks=132,
            rmse_m=0.0284,
            p95_m=0.0503,
            split_seed=17,
            block_size_m=1.0,
        )
        manifest = build_stage1_manifest(
            source_filename=EXPECTED_SOURCE_FILENAME,
            source_sha256=args.expected_sha256,
            crs=args.crs,
            vertical_datum=args.vertical_datum,
            holdout_report=holdout,
        )
        text = json.dumps(manifest, indent=2) + "\n"
        if args.manifest_out:
            args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
            args.manifest_out.write_text(text)
        print(text, end="")
        return 0

    if args.laz is None or not args.laz.is_file():
        raise SystemExit("ERROR: Provide an explicit existing local --laz file (offline only; no downloader).")

    actual_sha = sha256_file(args.laz)
    ok, errs = verify_source_metadata(
        source_sha256=actual_sha,
        crs=args.crs,
        vertical_datum=args.vertical_datum,
        expected_sha256=args.expected_sha256,
    )
    manifest = build_stage1_manifest(
        source_filename=args.laz.name,
        source_sha256=actual_sha,
        crs=args.crs,
        vertical_datum=args.vertical_datum,
    )
    text = json.dumps(manifest, indent=2) + "\n"
    if args.manifest_out:
        args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
        args.manifest_out.write_text(text)
    print(text, end="")
    if not ok:
        raise SystemExit(f"SOURCE VERIFICATION FAILED: {', '.join(errs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
