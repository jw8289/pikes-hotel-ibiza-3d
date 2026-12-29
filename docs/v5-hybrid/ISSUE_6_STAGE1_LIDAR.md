# Issue #6 — Stage 1 Exterior LiDAR & Evidence Gate Summary

Reference:
- [Review comment `8185624741`](https://github.com/jw8289/pikes-hotel-ibiza-3d/issues/6#issuecomment-8185624741) (P0 fixed-map PnP, P0 spatial controls, P1 adversarial tests & capture priority)
- [Stage 1 comment `8188088196`](https://github.com/jw8289/pikes-hotel-ibiza-3d/issues/6#issuecomment-8188088196) (IGN/CNIG PNOA 2024 LiDAR terrain & roof candidates)

> **Privacy & Scope:** Contains **method, specs, and aggregate metrics only**. No LAZ files, raw crops, derived meshes, extracted frames, private point clouds, or camera poses are committed or published. Main V5 (`972c128`) remains untouched as the procedural fallback.

## Official LiDAR Source & Attribution
- **Tile:** `PNOA-2024-BAL-354-4318-H31-NPC03.laz` (83,057,373 B)
- **SHA-256:** `e0dcea1617e91935a62e38e7c56f277771497d030e4f466bb93e3d6a881e6b67`
- **CRS / Datum:** `EPSG:25831` (ETRS89 / UTM31), `EGM08` orthometric heights (`2024` acquisition, not a 2026 onsite survey)
- **Attribution:** *Obra derivada de LiDAR-PNOA-cob3 2022-2025 CC-BY 4.0 scne.es* | OSM provisional footprints © OpenStreetMap contributors / ODbL
- **Model Origin Transform:** `38.99100 N, 1.32015 E` → `E 354516.028277406 / N 4317119.95944967`, `Z_anchor = 39.53 m` (visual parking-fit anchor); Three.js `(X, Z, -Y)`

## Stage 1 Candidate Status (**FAIL/HOLD** Preserved)
- **Strict 1 m spatial block holdout (`seed=17`):** `261 / 4,354` supported (`6.0%`, `132` blocks), `RMSE 0.0284 m`, `p95 0.0503 m` → **FAIL/HOLD** (below predeclared `>= 35%` eligibility and `>= 500` supported points).
- **Supplemental 0.5 m diagnostic (`seed=29`):** `2,486 / 4,399` (`56.5%`), `RMSE 0.02585 m`, `p95 0.05098 m` (interpolation check only; does **not** override strict gate).
- **Roof regional candidates:** `11 / 34` components screened in (`135.81 m²`, `1,686` triangles, `305` conditional held-out obs, `RMSE 0.0538 m`, `p95 0.112 m`).
- **Existing model vs LiDAR sample medians:** parking→tennis nominal rise `0.16 m` vs actual sample medians `+1.49 m` (residual `+1.33 m` when parking is fit and tennis withheld).

## Implemented Entry Points
- [scan_pilot.py](../../pipeline/scan_pilot.py) — executable `pycolmap==3.13.0` CPU fixed-map PnP validator, immutable run manifest binding, 2D–3D deduplication, finite positive intrinsics check, `>= 30` unique inliers per pose.
- [verification_gates.py](../../pipeline/verification_gates.py) — dual-frame non-collinearity, duplicate/`NaN` rejection, reflection/scale checks, `>= 2` independent rigid check distances (`max(0.10 m, 2%)`), manifest binding verification, and synthetic-to-real promotion denial.
- [lidar_exterior_stage1.py](../../pipeline/lidar_exterior_stage1.py) — offline SHA/CRS/datum verification, explicit nodata median grid, polygon exclusion buffers (`0.30 m`), triangle mesh validity checks, and strict Stage 1 holdout gate.

## Capture Priority Sequence (Authorized Access Only)
1. Continuous **reception/stairs → Plaza Mayor → restaurant → pool → return loop** (`2–4 min`)
2. **Arrival → reception** (`1–2 min`)
3. Current **pool/frontage + elevated restaurant return** (`2–3 min`)
4. **Freddies / Pamela's / Sunset Terrace** venue passes (`2–4 min`)
5. **Gardens, exterior paths, and tennis** (`3–5 min`)
- 4K/30fps, normal 1× lens, consistent exposure, no zoom/cuts, 70–80% overlap, pause at rigid shared landmarks, avoid guests/water reflections as anchors, record independent tape/control distances.
