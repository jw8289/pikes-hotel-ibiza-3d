#!/usr/bin/env python3
"""
Generate photo-verified v3 Digital Twin of Pikes Hotel Ibiza in Sculta-Pipe.
Sources:
  1. OpenStreetMap surveyed polygons (/tmp/pikes_osm.json)
  2. Official 2024 PNOA 25cm Aerial Orthophoto (docs/pikes_aerial_pnoa2024.jpg, EPSG:25831)
  3. PR #1 geometry review (docs/site-plan.svg) — SW chimney fixed & S_GATE aligned.
Origin: 38.99100° N, 1.32015° E  |  Units: meters (m)  |  Up: +Z
"""
import json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OSM_PATH = ROOT / "data" / "pikes_osm.json"
with open(OSM_PATH) as f:
    data = json.load(f)

nodes = {e["id"]: (e["lat"], e["lon"]) for e in data["elements"] if e["type"] == "node"}
ways = {e["id"]: e for e in data["elements"] if e["type"] == "way"}

LAT0, LON0 = 38.99100, 1.32015
M_LAT = 111014.0
M_LON = 111320.0 * math.cos(math.radians(LAT0))

def poly_xy(wid):
    pts = []
    for nid in ways[wid]["nodes"]:
        lat, lon = nodes[nid]
        pts.append((round((lon - LON0) * M_LON, 2), round((lat - LAT0) * M_LAT, 2)))
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    area = 0.5 * sum(pts[i][0]*pts[(i+1)%len(pts)][1] - pts[(i+1)%len(pts)][0]*pts[i][1] for i in range(len(pts)))
    if area < 0:
        pts.reverse()
    return pts

def fmt_pts(pts):
    return "[" + ", ".join(f"({x:.2f},{y:.2f})" for x, y in pts) + "]"

def centroid(pts):
    return (sum(x for x,_ in pts)/len(pts), sum(y for _,y in pts)/len(pts))

def scale_poly(pts, sx, sy, angle_deg):
    cx, cy = centroid(pts)
    rad = math.radians(-angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    rad2 = math.radians(angle_deg)
    c2, s2 = math.cos(rad2), math.sin(rad2)
    out = []
    for x, y in pts:
        vx, vy = x - cx, y - cy
        lx, ly = vx * ca - vy * sa, vx * sa + vy * ca
        lx *= sx; ly *= sy
        out.append((round(cx + lx * c2 - ly * s2, 2), round(cy + lx * s2 + ly * c2, 2)))
    return out

def signed_clearance(pts, x, y):
    inside = False
    dist = float("inf")
    n = len(pts)
    for i in range(n):
        a, b = pts[i]
        c, d = pts[(i+1)%n]
        u, v = c-a, d-b
        if (b > y) != (d > y) and x < a + u*(y-b)/v:
            inside = not inside
        t = min(1.0, max(0.0, ((x-a)*u + (y-b)*v)/(u*u+v*v)))
        dist = min(dist, math.hypot(x-a-t*u, y-b-t*v))
    return dist if inside else -dist

# Exact tennis court orientation from OSM
tc_pts = poly_xy(321367720)
tc_cx, tc_cy = centroid(tc_pts)
edges = [(math.hypot(tc_pts[(i+1)%len(tc_pts)][0]-tc_pts[i][0], tc_pts[(i+1)%len(tc_pts)][1]-tc_pts[i][1]),
          tc_pts[(i+1)%len(tc_pts)][0]-tc_pts[i][0],
          tc_pts[(i+1)%len(tc_pts)][1]-tc_pts[i][1]) for i in range(len(tc_pts))]
edges.sort(reverse=True)
_, dx, dy = edges[0]
tc_angle_deg = math.degrees(math.atan2(dy, dx))

pool_pts = poly_xy(321367721)
pool_cx, pool_cy = centroid(pool_pts)

# Verify fixed SW chimney is well inside SW Wing roof!
sw_pts = poly_xy(511047003)
sw_chim_x, sw_chim_y = -28.8, -16.0
sw_clr = signed_clearance(sw_pts, sw_chim_x, sw_chim_y)
print(f"Fixed SW chimney ({sw_chim_x}, {sw_chim_y}) signed clearance: {sw_clr:+.3f} m (positive = inside)")

out = []
out.append("# =============================================================================")
out.append("# PIKES HOTEL IBIZA v3 — PHOTO-VERIFIED 1:1 DIGITAL TWIN (SCULTA-PIPE)")
out.append("# Sources: OSM surveyed polygons + 2024 PNOA 25cm orthophoto (EPSG:25831)")
out.append("# Clean floor separation: level_gf/ | level_1f/ | level_2f/ | landscape/")
out.append("# =============================================================================")
out.append("")

# --- 1. TERRAIN & GROUNDS (Exact 136 x 152 m matching PNOA 2024 orthophoto!) ---
out.append("# --- 1. TERRAIN & GROUNDS ---")
out.append("campo_base = box(136, 152, 2.2, z0=-2.2) | bevel(\"top_rim\", 0.35, segs=1) | mat(\"ibiza_earth\", color=(0.76,0.68,0.56), roughness=0.96) | group(\"landscape/terrain\")")
out.append(f"estate_ground = extrude2d({fmt_pts(poly_xy(511047952))}, 0.0, 0.16) | mat(\"garden_ground\", color=(0.82,0.76,0.66), roughness=0.92) | group(\"landscape/terrain\")")
out.append(f"parking_lot = extrude2d({fmt_pts(poly_xy(511047002))}, 0.0, 0.22) | mat(\"asphalt_light\", color=(0.76,0.74,0.71), roughness=0.94) | group(\"landscape/terrain\")")

# Paving plaza around pool & garden walkways seen in 2024 orthophoto
out.append("pool_terrace_pad = extrude2d([(-14,3), (5,6), (11,16), (-4,22), (-16,12)], 0.16, 0.42) | mat(\"sandstone_terrace\", color=(0.86,0.80,0.70), roughness=0.86) | group(\"landscape/terrain\")")
out.append("south_lawn = extrude2d([(-18,-30), (-5,-30), (-1,-10), (-16,-6)], 0.16, 0.24) | mat(\"garden_turf\", color=(0.38,0.47,0.28), roughness=0.94) | group(\"landscape/terrain\")")

# --- 2. GROUND FLOOR (level_gf) ---
out.append("")
out.append("# --- 2. GROUND FLOOR (level_gf) ---")
GF0 = 0.22
GF1 = 3.55

# Authentic sunlit Ibizan YELLOW/OCHRE finca walls (verified from user photos 1, 6, 8, 9, 10!)
out.append(f"main_finca_gf = extrude2d({fmt_pts(poly_xy(511047005))}, {GF0}, {GF1}) | mat(\"finca_yellow\", color=(0.94,0.80,0.46), roughness=0.87) | group(\"level_gf/main_finca\")")
out.append(f"north_wing_gf = extrude2d({fmt_pts(poly_xy(321367722))}, {GF0}, {GF1}) | mat(\"finca_yellow\", color=(0.93,0.79,0.45), roughness=0.87) | group(\"level_gf/north_wing\")")
out.append(f"east_wing_gf = extrude2d({fmt_pts(poly_xy(321367987))}, {GF0}, {GF1}) | mat(\"stucco_cream\", color=(0.92,0.86,0.75), roughness=0.88) | group(\"level_gf/east_wing\")")
out.append(f"north_out_gf = extrude2d({fmt_pts(poly_xy(321367724))}, {GF0}, {GF1-0.4}) | mat(\"finca_yellow\", color=(0.93,0.79,0.45), roughness=0.88) | group(\"level_gf/north_out\")")
out.append(f"sw_wing_gf = extrude2d({fmt_pts(sw_pts)}, {GF0}, {GF1-0.25}) | mat(\"stucco_white\", color=(0.95,0.935,0.90), roughness=0.87) | group(\"level_gf/garden_suites\")")
out.append(f"se_bldg_gf = extrude2d({fmt_pts(poly_xy(321367725))}, {GF0}, {GF1-0.35}) | mat(\"stucco_sand\", color=(0.89,0.81,0.70), roughness=0.88) | group(\"level_gf/se_building\")")
out.append(f"south_gate_bldg = extrude2d({fmt_pts(poly_xy(511047004))}, {GF0}, {GF1-0.55}) | mat(\"finca_yellow\", color=(0.92,0.78,0.45), roughness=0.88) | group(\"level_gf/entrance\")")
out.append(f"nw_out_gf = extrude2d({fmt_pts(poly_xy(511047006))}, {GF0}, {GF1-0.55}) | mat(\"stucco_white\", color=(0.94,0.92,0.88), roughness=0.88) | group(\"level_gf/nw_out\")")

# --- PHOTO-VERIFIED PAMELA'S PINK COURTYARD, STONE ARCH & HANGING DISCO BALLS (Photos 2, 4, 5, 7) ---
out.append("pamelas_wall = box(10.2, 0.58, 3.35) | rot(0,0,12) | move(-16.2, 22.8, 1.90) | mat(\"pamelas_hot_pink\", color=(0.92,0.24,0.52), roughness=0.82) | group(\"level_gf/pamelas\")")
out.append("pamelas_floor = box(10.8, 9.6, 0.14) | rot(0,0,12) | move(-15.8, 17.4, 0.44) | mat(\"terracotta_paving\", color=(0.78,0.46,0.34), roughness=0.86) | group(\"level_gf/pamelas\")")
# Natural marès stone archway with dark-studded double wooden doors open outward!
out.append("pamelas_stone_arch = box(3.8, 0.85, 3.25) | cut(box(2.1, 1.4, 2.35, at=(0,0,-0.45))) | rot(0,0,12) | move(-17.4, 22.65, 1.85) | mat(\"mares_stone\", color=(0.71,0.59,0.45), roughness=0.92) | group(\"level_gf/pamelas\")")
out.append("pamelas_arch_tile = box(4.2, 1.12, 0.22) | rot(0,0,12) | move(-17.4, 22.65, 3.55) | mat(\"terracotta_muted\", color=(0.76,0.38,0.26), roughness=0.84) | group(\"level_gf/pamelas\")")
out.append("_pam_door = box(0.92, 0.10, 2.30, z0=0) | mat(\"dark_sabina\", color=(0.17,0.12,0.10), roughness=0.76)")
out.append("pamelas_doors = inst(_pam_door, at=[(-18.7,21.9,0.48),(-16.1,22.45,0.48)], rot=[(0,0,-58),(0,0,82)], group=\"level_gf/pamelas\", name=\"pam_door\")")
# Hot-pink dining tables inside Pamela's courtyard
out.append("_pink_tbl = box(1.35, 0.90, 0.08, z0=0.74) | add(box(0.08, 0.08, 0.74, at=(-0.55,-0.34,0))) | add(box(0.08, 0.08, 0.74, at=(0.55,-0.34,0))) | add(box(0.08, 0.08, 0.74, at=(-0.55,0.34,0))) | add(box(0.08, 0.08, 0.74, at=(0.55,0.34,0))) | mat(\"pamelas_hot_pink\", color=(0.94,0.30,0.58), roughness=0.62)")
out.append("pamelas_tables = inst(_pink_tbl, at=[(-17.6,17.2,0.50),(-14.6,17.8,0.50),(-16.4,15.0,0.50)], rot=[(0,0,12),(0,0,12),(0,0,12)], group=\"level_gf/pamelas\", name=\"pink_table\")")
# Staircase with terracotta treads & mosaic-style risers beside pink wall (Photo 7)
for _s in range(5):
    _sz = 0.22 * (_s + 1)
    out.append(f"pam_stair_{_s} = box(1.6, 0.36, {_sz:.2f}) | rot(0,0,12) | move(-12.4, {20.4 + _s*0.36:.2f}, {0.48 + _sz/2:.2f}) | mat(\"terracotta_paving\", color=(0.82,0.44,0.30), roughness=0.80) | group(\"level_gf/pamelas\")")
# Hanging silver mirror disco balls across Pamela's courtyard!
out.append("_disco_ball = sphere(0.32, segs=16, rings=10) | mat(\"disco_mirror\", color=(0.96,0.97,1.0), metallic=1.0, roughness=0.05, emissive=(0.24,0.14,0.28))")
out.append("courtyard_disco_balls = inst(_disco_ball, at=[(-17.8,19.4,3.45),(-15.8,20.2,3.62),(-14.2,18.8,3.38),(-16.6,17.2,3.55),(-14.8,16.4,3.42)], group=\"level_gf/pamelas\", name=\"disco\")")
# Bougainvillea clusters cascading over Pamela's pink wall & stone arch
out.append("_boug_cluster = icosphere(0.95, subdiv=1) | scale(1.3, 0.9, 0.8) | mat(\"bougainvillea\", color=(0.86,0.14,0.44), roughness=0.82)")
out.append("pamelas_boug = inst(_boug_cluster, at=[(-18.6,22.2,3.6),(-15.4,23.0,3.8),(-12.2,22.4,3.5),(-13.2,20.8,3.1)], group=\"level_gf/pamelas\", name=\"boug\")")

# --- PHOTO-VERIFIED TWO-STORY ROOM 39 FACADE: COBALT BLUE GF + 3 TURQUOISE SHEEP (Photos 9 & 10) ---
out.append("room39_gf_base = box(3.4, 7.6, 0.85) | rot(0,0,12) | move(-6.0, 22.8, 0.65) | mat(\"mares_stone\", color=(0.72,0.60,0.47), roughness=0.92) | group(\"level_gf/room39\")")
out.append("_r39_blue_col = box(0.55, 0.55, 2.75, z0=0) | add(box(0.68, 0.68, 0.20, at=(0,0,2.55))) | mat(\"cobalt_blue\", color=(0.18,0.42,0.78), roughness=0.68)")
out.append("room39_blue_cols = inst(_r39_blue_col, at=[(-4.3,19.8,1.05),(-3.8,22.0,1.05),(-3.3,24.2,1.05),(-2.8,26.4,1.05)], rot=[(0,0,12),(0,0,12),(0,0,12),(0,0,12)], group=\"level_gf/room39\", name=\"blue_col\")")
# Three iconic turquoise-blue sheep lined up along the Room 39 GF railing ledge (Photo 10!)
out.append("_blue_sheep = box(0.42, 0.82, 0.42, z0=0.28) | add(sphere(0.18, segs=8, rings=6, at=(0,0.46,0.58))) | mat(\"sheep_cyan\", color=(0.24,0.72,0.92), roughness=0.58)")
out.append("room39_blue_sheep = inst(_blue_sheep, at=[(-4.15,20.8,1.08),(-3.78,22.5,1.08),(-3.40,24.3,1.08)], rot=[(0,0,102),(0,0,102),(0,0,102)], group=\"level_gf/room39\", name=\"blue_sheep\")")

# --- PHOTO-VERIFIED YELLOW ENTRANCE PORTICO WITH TERRACOTTA STEPS & BOUGAINVILLEA (Photo 6) ---
out.append("entrance_portico_floor = box(4.8, 3.6, 0.55) | rot(0,0,14) | move(-6.0, -47.2, 0.45) | mat(\"terracotta_paving\", color=(0.76,0.38,0.28), roughness=0.84) | group(\"level_gf/entrance\")")
out.append("_ent_pillar = box(0.46, 0.46, 2.85, z0=0) | mat(\"finca_yellow\", color=(0.94,0.80,0.44), roughness=0.84)")
out.append("entrance_pillars = inst(_ent_pillar, at=[(-8.0,-46.4,0.68),(-4.2,-47.3,0.68),(-7.2,-49.4,0.68),(-3.4,-50.3,0.68)], rot=[(0,0,14),(0,0,14),(0,0,14),(0,0,14)], group=\"level_gf/entrance\", name=\"ent_pillar\")")
out.append("entrance_portico_roof = box(5.1, 3.9, 0.28) | rot(0,0,14) | move(-5.7, -48.3, 3.55) | mat(\"dark_sabina\", color=(0.30,0.21,0.14), roughness=0.84) | group(\"level_gf/entrance\")")
out.append("entrance_boug = inst(_boug_cluster, at=[(-8.4,-46.2,3.6),(-3.6,-47.2,3.7)], group=\"level_gf/entrance\", name=\"ent_boug\")")

# --- IVY-DRAPED RECEPTION FACADE (Photos 1 & 8) ---
out.append("_ivy_mat = box(1.2, 0.35, 2.6, z0=0) | mat(\"ivy_green\", color=(0.20,0.46,0.18), roughness=0.86)")
out.append("reception_ivy = inst(_ivy_mat, at=[(-21.2,11.6,0.8),(-18.2,12.2,0.8),(-14.6,13.0,1.2)], rot=[(0,0,12),(0,0,12),(0,0,12)], group=\"level_gf/reception\", name=\"ivy\")")

# Freddies neon & mirror disco ball inside courtyard wing
out.append("freddies_sign = text3d(\"FREDDIES\", height=0.50, depth=0.14) | rot(90,0,12) | move(-19.4, 22.35, 2.85) | mat(\"club_magenta\", color=(0.98,0.18,0.68), emissive=(0.95,0.12,0.58), roughness=0.25) | group(\"level_gf/freddies\")")
out.append("freddies_disco = sphere(0.54, segs=20, rings=12, at=(-16.0, 26.2, 3.05)) | mat(\"disco_mirror\", color=(0.96,0.97,1.0), metallic=1.0, roughness=0.05, emissive=(0.28,0.12,0.32)) | group(\"level_gf/freddies\")")

# Club Tropicana Pool (exact OSM polygon!)
pool_outer = scale_poly(pool_pts, 1.15, 1.15, 0)
pool_water_poly = scale_poly(pool_pts, 0.96, 0.96, 0)
out.append(f"pool_coping = extrude2d({fmt_pts(pool_outer)}, 0.42, 0.68) | cut(extrude2d({fmt_pts(pool_pts)}, 0.30, 0.90)) | mat(\"pool_coping\", color=(0.94,0.91,0.85), roughness=0.68) | group(\"level_gf/pool\")")
out.append(f"pool_basin = extrude2d({fmt_pts(pool_pts)}, 0.22, 0.48) | mat(\"pool_tile\", color=(0.14,0.68,0.80), roughness=0.28) | group(\"level_gf/pool\")")
out.append(f"pool_water = extrude2d({fmt_pts(pool_water_poly)}, 0.46, 0.62) | mat(\"pool_water\", color=(0.14,0.79,0.87), metallic=0.10, roughness=0.08, emissive=(0.02,0.12,0.16)) | group(\"level_gf/pool\")")

# --- PR #5 INTEGRATED POOL FRONTAGE, STEPPED BAY & SEPARATE DJ BOOTH ---
# Adapted from origin/study/pool-relief (scripts/pool_study.py) into 1:1 OSM coords

# 1. Separate Blue DJ Booth (west/SW edge of pool) with green turf roof & Giant Red Crocodile ON TOP!
out.append("dj_booth_base = box(1.7, 3.5, 0.94) | rot(0,0,12) | move(-6.8, 12.2, 0.89) | mat(\"dj_blue\", color=(0.10,0.49,0.69), roughness=0.72) | group(\"level_gf/dj_booth\")")
out.append("dj_booth_counter = box(0.38, 3.55, 0.12) | rot(0,0,12) | move(-6.05, 12.35, 1.42) | mat(\"stucco_white\", color=(0.98,0.96,0.90), roughness=0.68) | group(\"level_gf/dj_booth\")")
out.append("_dj_pier = box(0.16, 0.16, 1.46, z0=0) | mat(\"dj_blue\", color=(0.10,0.49,0.69), roughness=0.70)")
out.append("dj_booth_piers = inst(_dj_pier, at=[(-7.45,10.7,1.36),(-6.15,10.95,1.36),(-7.15,13.65,1.36),(-5.85,13.9,1.36)], rot=[(0,0,12),(0,0,12),(0,0,12),(0,0,12)], group=\"level_gf/dj_booth\", name=\"dj_pier\")")
out.append("dj_booth_roof = box(2.0, 3.8, 0.18) | rot(0,0,12) | move(-6.8, 12.2, 2.91) | mat(\"ochre_stucco\", color=(0.93,0.66,0.31), roughness=0.82) | group(\"level_gf/dj_booth\")")
out.append("dj_booth_turf = box(1.84, 3.64, 0.06) | rot(0,0,12) | move(-6.8, 12.2, 3.03) | mat(\"turf_green\", color=(0.47,0.58,0.26), roughness=0.92) | group(\"level_gf/dj_booth\")")
# Giant Red Crocodile perched on the turf roof of the DJ Booth (per PR #5!)
out.append("red_crocodile = box(0.62, 2.35, 0.32, at=(0,0,0.16)) | add(box(0.46, 0.78, 0.26, at=(0,1.45,0.14))) | add(cone(0.24, 0.06, 1.15, segs=8) | rot(90,0,0) | move(0,-1.18,0.12)) | rot(0,0,12) | move(-6.8, 12.2, 3.06) | mat(\"croc_red\", color=(0.90,0.26,0.14), roughness=0.36) | group(\"level_gf/dj_booth\")")

# 2. Iconic Pool Bar Frontage (east/NE of pool): masonry base, blue plinth, 3 orange life rings, blue piers & upper dining terrace!
out.append("pool_bar_masonry = box(3.2, 4.4, 1.95) | rot(0,0,12) | move(6.8, 16.4, 1.40) | mat(\"bar_masonry\", color=(0.77,0.57,0.40), roughness=0.88) | group(\"level_gf/pool_bar\")")
out.append("pool_bar_plinth = box(0.10, 4.42, 0.42) | rot(0,0,12) | move(5.20, 16.05, 0.63) | mat(\"pool_tile_deep\", color=(0.09,0.28,0.51), roughness=0.42) | group(\"level_gf/pool_bar\")")
out.append("pool_bar_counter = box(0.52, 4.6, 0.14) | rot(0,0,12) | move(5.22, 16.05, 2.42) | mat(\"sabina_wood\", color=(0.26,0.18,0.16), roughness=0.62) | group(\"level_gf/pool_bar\")")
out.append("_lifering = torus(0.28, 0.065, segs=16, rings=8) | rot(0,90,12) | mat(\"lifering_orange\", color=(1.0,0.34,0.15), roughness=0.45)")
out.append("pool_bar_liferings = inst(_lifering, at=[(5.12,14.6,1.35),(5.42,16.1,1.35),(5.72,17.6,1.35)], group=\"level_gf/pool_bar\", name=\"lifering\")")
out.append("_bar_blue_pier = box(0.32, 0.32, 1.82, z0=0) | add(box(0.42, 0.42, 0.16, at=(0,0,1.72))) | mat(\"dj_blue\", color=(0.10,0.49,0.69), roughness=0.70)")
out.append("pool_bar_piers = inst(_bar_blue_pier, at=[(5.25,14.4,2.38),(5.62,16.2,2.38),(5.98,18.0,2.38),(8.10,14.9,2.38),(8.45,16.7,2.38),(8.82,18.5,2.38)], rot=[(0,0,12),(0,0,12),(0,0,12),(0,0,12),(0,0,12),(0,0,12)], group=\"level_gf/pool_bar\", name=\"blue_pier\")")
out.append("pool_bar_upper_terrace = box(3.5, 4.6, 0.18) | rot(0,0,12) | move(6.9, 16.5, 4.26) | mat(\"ochre_stucco\", color=(0.93,0.66,0.31), roughness=0.84) | group(\"level_gf/pool_bar\")")
out.append("_bar_upper_rail = box(0.10, 4.5, 0.92, z0=0) | mat(\"sabina_wood\", color=(0.30,0.20,0.16), roughness=0.72)")
out.append("pool_bar_rail = inst(_bar_upper_rail, at=[(5.20,16.1,4.35)], rot=[(0,0,12)], group=\"level_gf/pool_bar\", name=\"upper_rail\")")

# 3. 10-step Exterior Staircase climbing beside the Pool Bar (6 sandstone + 4 terracotta)
for _i in range(6):
    _sy = 11.4 + _i * 0.34
    _sh = 0.17 * (_i + 1)
    out.append(f"bar_stair_s{_i} = box(1.4, 0.34, {_sh:.2f}) | rot(0,0,12) | move(7.4, {_sy:.2f}, {0.42 + _sh/2:.2f}) | mat(\"sandstone_terrace\", color=(0.89,0.74,0.54), roughness=0.85) | group(\"level_gf/pool_bar\")")
for _i in range(6, 10):
    _sy = 11.4 + _i * 0.34
    _sh = 0.17 * (_i + 1)
    out.append(f"bar_stair_t{_i} = box(1.4, 0.34, {_sh:.2f}) | rot(0,0,12) | move(7.4, {_sy:.2f}, {0.42 + _sh/2:.2f}) | mat(\"terracotta_muted\", color=(0.74,0.33,0.23), roughness=0.84) | group(\"level_gf/pool_bar\")")

# 4. Curved terracotta open-air Club Tropicana Pool Shower screen
out.append("_shw_panel = box(0.42, 0.12, 1.85, z0=0) | mat(\"shower_terracotta\", color=(0.74,0.46,0.35), roughness=0.82)")
out.append("pool_shower_screen = inst(_shw_panel, at=[(8.55,12.3,0.42),(8.95,12.55,0.42),(9.25,12.9,0.42),(9.42,13.32,0.42)], rot=[(0,0,-28),(0,0,-52),(0,0,-74),(0,0,-96)], group=\"level_gf/pool_props\", name=\"shower\")")

# 5. Pink flamingo float inside the real pool!
out.append(f"flamingo_float = torus(0.50, 0.16, segs=18, rings=10, at=(0,0,0)) | add(cyl(0.09, 0.52, segs=10, at=(0.50,0,0.28))) | add(sphere(0.14, segs=10, rings=8, at=(0.53,0,0.56))) | move({pool_cx:.2f}, {pool_cy:.2f}, 0.66) | mat(\"flamingo_pink\", color=(0.98,0.36,0.62), roughness=0.35) | group(\"level_gf/pool_props\")")

# 6. Oversized ROUND White Daybeds with Pink Cushions (per PR #5!) + deep-plum parasols
out.append("_round_bed = cyl(0.82, 0.18, segs=20, z0=0) | add(cyl(1.00, 0.19, segs=20, z0=0.18)) | add(box(0.72, 0.40, 0.16, at=(0,0.22,0.45))) | mat(\"lounge_white\", color=(1.0,0.96,0.88), roughness=0.80)")
out.append("pool_daybeds = inst(_round_bed, at=[(1.4,8.3,0.42),(4.0,8.9,0.42),(-2.6,7.0,0.42),(5.2,5.0,0.42)], group=\"level_gf/pool_props\", name=\"round_bed\")")
out.append("_bed_cushion = box(0.74, 0.42, 0.18, z0=0) | mat(\"cushion_pink\", color=(0.94,0.47,0.59), roughness=0.82)")
out.append("pool_cushions = inst(_bed_cushion, at=[(1.4,8.52,0.79),(4.0,9.12,0.79),(-2.6,7.22,0.79),(5.2,5.22,0.79)], group=\"level_gf/pool_props\", name=\"cushion\")")

out.append("_parasol = cyl(0.04, 2.2, segs=8, z0=0) | add(cone(1.22, 0.05, 0.48, segs=12, z0=1.92)) | mat(\"parasol_plum\", color=(0.30,0.22,0.30), roughness=0.84)")
out.append("pool_parasols = inst(_parasol, at=[(2.7,8.6,0.42),(-1.3,7.3,0.42),(5.0,3.5,0.42),(-1.0,2.2,0.42),(8.2,1.2,0.22),(6.5,-2.5,0.22),(-6.8,3.2,0.42)], group=\"level_gf/pool_props\", name=\"parasol\")")

# Exact Hot Pink & Teal-Green Tennis Court (color-matched to PNOA 2024 orthophoto!)
tc_outer = scale_poly(tc_pts, 1.26, 1.14, tc_angle_deg)
tc_inner = scale_poly(tc_pts, 0.80, 0.80, tc_angle_deg)
out.append(f"tennis_teal_surround = extrude2d({fmt_pts(tc_outer)}, 0.16, 0.34) | mat(\"tennis_teal\", color=(0.32,0.64,0.50), roughness=0.82) | group(\"level_gf/tennis\")")
out.append(f"tennis_hot_pink = extrude2d({fmt_pts(tc_inner)}, 0.19, 0.38) | mat(\"tennis_hot_pink\", color=(0.88,0.40,0.58), roughness=0.78) | group(\"level_gf/tennis\")")
out.append(f"tennis_net = box(0.06, 10.6, 1.00) | rot(0,0,{tc_angle_deg:.2f}) | move({tc_cx:.2f}, {tc_cy:.2f}, 0.86) | mat(\"court_white\", color=(0.98,0.98,0.98), roughness=0.60) | group(\"level_gf/tennis\")")
lines_local = (
    "box(18.6, 0.14, 0.04, at=(0,-4.4,0.40))"
    " | add(box(18.6, 0.14, 0.04, at=(0,4.4,0.40)))"
    " | add(box(0.14, 8.9, 0.04, at=(-9.2,0,0.40)))"
    " | add(box(0.14, 8.9, 0.04, at=(9.2,0,0.40)))"
    " | add(box(18.6, 0.10, 0.04, at=(0,-3.3,0.40)))"
    " | add(box(18.6, 0.10, 0.04, at=(0,3.3,0.40)))"
    " | add(box(0.10, 6.6, 0.04, at=(-4.6,0,0.40)))"
    " | add(box(0.10, 6.6, 0.04, at=(4.6,0,0.40)))"
    " | add(box(9.2, 0.10, 0.04, at=(0,0,0.40)))"
)
out.append(f"tennis_lines = {lines_local} | rot(0,0,{tc_angle_deg:.2f}) | move({tc_cx:.2f}, {tc_cy:.2f}, 0) | mat(\"court_white\", color=(0.99,0.99,0.99), roughness=0.52) | group(\"level_gf/tennis\")")

# NEW from 2024 PNOA orthophoto: White Geodesic Event Dome EAST of the tennis court!
out.append("event_dome_pad = box(11.6, 11.4, 0.18) | rot(0,0,12) | move(44.2, -5.8, 0.25) | mat(\"stucco_white\", color=(0.96,0.95,0.93), roughness=0.80) | group(\"level_gf/event_dome\")")
out.append("event_dome = icosphere(4.6, subdiv=2) | scale(1.0, 1.0, 0.68) | cut(box(12, 12, 6, at=(0,0,-3.0))) | move(44.2, -5.8, 0.34) | mat(\"dome_white\", color=(0.97,0.96,0.94), roughness=0.45) | group(\"level_gf/event_dome\")")

# NEW from 2024 PNOA orthophoto: Dark-Green Pavilion north of the white dome!
out.append("east_pavilion = box(9.8, 6.4, 2.9) | rot(0,0,12) | move(37.4, 6.4, 1.67) | mat(\"pavilion_green\", color=(0.24,0.34,0.28), roughness=0.82) | group(\"level_gf/event_dome\")")

# Entrance PIKES neon sign at south arrival
out.append("entrance_sign = text3d(\"PIKES\", height=0.85, depth=0.18) | rot(90,0,14) | move(-6.0, -48.5, 3.6) | mat(\"pikes_pink_neon\", color=(0.98,0.22,0.56), emissive=(0.92,0.14,0.46), roughness=0.30) | group(\"level_gf/entrance\")")

# --- 3. FIRST FLOOR (level_1f) ---
out.append("")
out.append("# --- 3. FIRST FLOOR (level_1f) — SUITES, SAIL SHADES & SOLAR CANOPY ---")
F10 = 3.55
F11 = 6.75

out.append(f"main_finca_1f = extrude2d({fmt_pts(poly_xy(511047005))}, {F10}, {F11}) | mat(\"finca_yellow\", color=(0.94,0.80,0.46), roughness=0.86) | group(\"level_1f/main_finca\")")
out.append(f"north_wing_1f = extrude2d({fmt_pts(poly_xy(321367722))}, {F10}, {F11}) | mat(\"finca_yellow\", color=(0.93,0.81,0.49), roughness=0.86) | group(\"level_1f/room_20_yellow\")")
out.append(f"east_wing_1f = extrude2d({fmt_pts(poly_xy(321367987))}, {F10}, {F11}) | mat(\"stucco_cream\", color=(0.93,0.87,0.77), roughness=0.86) | group(\"level_1f/east_wing\")")

# Room 39 1F Yellow-Pillared Rooftop Terrace & Reed Pergola (Photo 8, 9, 10!)
out.append("room39_1f_parapet = box(0.32, 7.8, 0.92) | rot(0,0,12) | move(-4.35, 22.8, 4.02) | mat(\"finca_yellow\", color=(0.94,0.80,0.44), roughness=0.85) | group(\"level_1f/room39\")")
out.append("room39_1f_drip = box(0.62, 8.0, 0.16) | rot(0,0,12) | move(-4.25, 22.8, 3.55) | mat(\"terracotta_muted\", color=(0.76,0.38,0.26), roughness=0.84) | group(\"level_1f/room39\")")
out.append("room39_1f_pergola = box(4.2, 8.2, 0.14) | rot(0,0,12) | move(-5.8, 22.8, 6.45) | mat(\"reed_thatch\", color=(0.62,0.46,0.29), roughness=0.92) | group(\"level_1f/room39\")")
out.append("_r39_yel_post = box(0.28, 0.28, 2.85, z0=0) | mat(\"finca_yellow\", color=(0.94,0.80,0.44), roughness=0.85)")
out.append("room39_1f_posts = inst(_r39_yel_post, at=[(-4.3,19.6,3.55),(-3.8,22.0,3.55),(-3.3,24.4,3.55),(-2.8,26.6,3.55)], rot=[(0,0,12),(0,0,12),(0,0,12),(0,0,12)], group=\"level_1f/room39\", name=\"yel_post\")")

# NEW from 2024 PNOA orthophoto: Two billowing white courtyard shade sails over Pamela's/Plaza Mayor!
out.append("courtyard_sail_w = box(8.6, 8.8, 0.12) | rot(4, -3, 12) | move(-16.0, 14.8, 4.15) | mat(\"sail_white\", color=(0.98,0.97,0.95), roughness=0.65) | group(\"level_1f/courtyard_sails\")")
# Dark solar / pergola shade deck directly above pool edge!
out.append("pool_solar_canopy = box(7.8, 6.2, 0.16) | rot(0,0,12) | move(-6.6, 17.6, 4.25) | mat(\"solar_dark\", color=(0.24,0.23,0.25), metallic=0.35, roughness=0.45) | group(\"level_1f/courtyard_sails\")")

# Balcony railings overlooking pool & court
out.append("balcony_rail_21 = box(8.2, 0.10, 0.95) | rot(0,0,12) | move(0.5, 27.6, 4.05) | mat(\"wrought_iron\", color=(0.14,0.14,0.16), metallic=0.82, roughness=0.40) | group(\"level_1f/balconies\")")
out.append("balcony_rail_24 = box(8.2, 0.10, 0.95) | rot(0,0,12) | move(17.2, 13.8, 4.05) | mat(\"wrought_iron\", color=(0.14,0.14,0.16), metallic=0.82, roughness=0.40) | group(\"level_1f/balconies\")")

# --- 4. SECOND FLOOR / ROOFTOPS (level_2f) — PHOTO-ACCURATE FLAT IBIZAN ROOFS ---
out.append("")
out.append("# --- 4. SECOND FLOOR / ROOFTOPS (level_2f) ---")
R0 = 6.75

# Flat whitewashed / sandstone parapets matching 2024 PNOA orthophoto (no fake orange terracotta!)
out.append(f"main_finca_roof = extrude2d({fmt_pts(poly_xy(511047005))}, {R0}, {R0+0.42}) | mat(\"roof_white\", color=(0.91,0.89,0.85), roughness=0.88) | group(\"level_2f/roofs\")")
out.append(f"north_wing_roof = extrude2d({fmt_pts(poly_xy(321367722))}, {R0}, {R0+0.38}) | mat(\"roof_green_deck\", color=(0.48,0.58,0.42), roughness=0.88) | group(\"level_2f/rooftop_terrace\")")
out.append(f"east_wing_roof = extrude2d({fmt_pts(poly_xy(321367987))}, {R0}, {R0+0.42}) | mat(\"sandstone_roof\", color=(0.86,0.79,0.68), roughness=0.86) | group(\"level_2f/roofs\")")
out.append(f"sw_wing_roof = extrude2d({fmt_pts(sw_pts)}, {GF1-0.25}, {GF1+0.18}) | mat(\"roof_white\", color=(0.93,0.91,0.87), roughness=0.87) | group(\"level_2f/roofs\")")
out.append(f"se_bldg_roof = extrude2d({fmt_pts(poly_xy(321367725))}, {GF1-0.35}, {GF1+0.12}) | mat(\"terracotta_muted\", color=(0.76,0.56,0.44), roughness=0.86) | group(\"level_2f/roofs\")")
out.append(f"south_gate_roof = extrude2d({fmt_pts(poly_xy(511047004))}, {GF1-0.55}, {GF1-0.15}) | mat(\"roof_sand\", color=(0.84,0.80,0.73), roughness=0.88) | group(\"level_2f/roofs\")")

# Chimneys (FIXED SW chimney seated squarely inside SW roof outline!)
out.append("_chimney = box(0.92, 0.92, 2.0, z0=0) | add(box(1.14, 1.14, 0.18, at=(0,0,2.0))) | mat(\"stucco_white\", color=(0.96,0.94,0.90), roughness=0.86)")
out.append(f"chimneys = inst(_chimney, at=[(-22.0,38.0,{R0+0.42:.2f}),(-12.0,34.0,{R0+0.42:.2f}),(18.0,21.0,{R0+0.42:.2f}),({sw_chim_x:.2f},{sw_chim_y:.2f},{GF1+0.18:.2f})], group=\"level_2f/roofs\", name=\"chimney\")")

# Rooftop sheep quirk!
out.append("_sheep = box(0.9, 0.55, 0.5, z0=0.35) | add(sphere(0.22, segs=8, rings=6, at=(0.55,0,0.65))) | mat(\"lounge_white\", color=(0.97,0.96,0.94), roughness=0.90)")
out.append(f"rooftop_sheep = inst(_sheep, at=[(-9.5,31.0,{R0+0.42:.2f}),(-10.8,29.5,{R0+0.42:.2f})], rot=[(0,0,25),(0,0,-40)], group=\"level_2f/roofs\", name=\"sheep\")")

# --- 4b. ARCHITECTURAL FACADE DETAIL: SHUTTERS, WINDOWS & COURTYARD FESTOONS ---
out.append("_shutter_win = box(1.35, 0.14, 1.55, z0=0) | mat(\"window_glass\", color=(0.14,0.20,0.26), metallic=0.25, roughness=0.14, emissive=(0.16,0.11,0.05))")
out.append("east_wing_windows = inst(_shutter_win, at=[(15.2,12.5,4.2),(18.6,13.3,4.2),(22.0,14.1,4.2),(15.2,12.5,1.2),(22.0,14.1,1.2)], rot=[(0,0,12),(0,0,12),(0,0,12),(0,0,12),(0,0,12)], group=\"level_1f/east_wing\", name=\"ew_win\")")
out.append("sw_wing_windows = inst(_shutter_win, at=[(-26.8,-10.0,1.0),(-26.2,-14.5,1.0),(-25.6,-19.0,1.0),(-25.0,-23.5,1.0),(-23.2,-28.0,1.0),(-21.2,-32.5,1.0)], rot=[(0,0,78),(0,0,78),(0,0,78),(0,0,78),(0,0,78),(0,0,16)], group=\"level_gf/garden_suites\", name=\"sw_win\")")
# Warm glowing festoon bulbs strung over Pamela's courtyard & pool terrace
out.append("_festoon_bulb = sphere(0.11, segs=8, rings=6) | mat(\"festoon_glow\", color=(1.0,0.90,0.68), emissive=(1.0,0.78,0.38), roughness=0.18)")
out.append("festoon_lights = inst(_festoon_bulb, at=[(-19.0,18.2,3.58),(-17.4,18.6,3.46),(-15.8,19.0,3.46),(-14.2,19.4,3.58),(-18.2,15.6,3.56),(-16.6,16.0,3.44),(-15.0,16.4,3.44),(-13.4,16.8,3.56),(-5.2,19.5,3.48),(-4.6,22.0,3.48),(-4.0,24.5,3.48)], group=\"level_gf/pamelas\", name=\"festoon\")")

# --- 5. MEDITERRANEAN FLORA (Two-tier 12-frond palms & dense canopy pines!) ---
out.append("")
out.append("# --- 5. MEDITERRANEAN FLORA ---")
out.append("_palm_trunk = cone(0.28, 0.14, 6.4, segs=12, z0=0) | mat(\"palm_trunk\", color=(0.46,0.34,0.22), roughness=0.92)")
out.append("_palm_fronds = add([cone(1.15, 0.05, 0.34, segs=6, at=(1.38*cos(k*pi/4),1.38*sin(k*pi/4),6.12)) | rot(30*sin(k*pi/4),-30*cos(k*pi/4),k*45) for k in range(8)] + [cone(0.95, 0.05, 0.32, segs=6, at=(0.82*cos(k*pi/3+0.5),0.82*sin(k*pi/3+0.5),6.52)) | rot(16*sin(k*pi/3+0.5),-16*cos(k*pi/3+0.5),k*60+30) for k in range(6)]) | mat(\"palm_leaf\", color=(0.22,0.44,0.20), roughness=0.80)")
palm_pts = [
    (-9.5, 6.0, 0.16), (8.2, 6.5, 0.16), (12.0, 12.2, 0.16),
    (-12.5, -5.0, 0.16), (2.5, -16.5, 0.16), (26.0, 16.5, 0.16),
    (34.5, -18.0, 0.16), (-35.0, 12.0, 0.16), (-18.0, -43.0, 0.16),
]
out.append(f"palm_trunks = inst(_palm_trunk, at={palm_pts}, group=\"landscape/flora\", name=\"palm_t\")")
out.append(f"palm_crowns = inst(_palm_fronds, at={palm_pts}, group=\"landscape/flora\", name=\"palm_c\")")

out.append("_pine = icosphere(3.5, subdiv=2) | scale(1.25, 1.15, 0.62) | move(0,0,4.2) | add(cyl(0.32, 3.6, segs=10, z0=0)) | mat(\"pine_green\", color=(0.23,0.33,0.19), roughness=0.92)")
# Dense northern Mediterranean pine ridge matching 2024 orthophoto!
pine_pts = [
    (-28, 53, 0.0), (-20, 56, 0.0), (-11, 55, 0.0), (-2, 56, 0.0),
    (8, 55, 0.0), (16, 52, 0.0), (24, 48, 0.0), (32, 44, 0.0),
    (40, 42, 0.0), (48, 44, 0.0), (20, 40, 0.0), (28, 34, 0.0),
    (-35, 38, 0.0), (-36, 18, 0.0), (54, -22, 0.0), (58, -18, 0.0),
    (-14, -22, 0.16), (10, -34, 0.16)
]
out.append(f"pine_forest = inst(_pine, at={pine_pts}, group=\"landscape/flora\", name=\"pine\")")

out.append("_cypress = cone(0.68, 0.08, 7.8, segs=12, z0=0.8) | add(cyl(0.16, 0.9, segs=8, z0=0)) | mat(\"cypress_green\", color=(0.15,0.29,0.15), roughness=0.88)")
cyp_pts = [(-33, 30, 0.16), (-33, -2, 0.16), (34, 14, 0.16), (36, -6, 0.16), (26, -44, 0.16)]
out.append(f"cypresses = inst(_cypress, at={cyp_pts}, group=\"landscape/flora\", name=\"cypress\")")

out_path = ROOT / "sculta" / "pikes_hotel_ibiza_v3.sculta"
out_path.parent.mkdir(parents=True, exist_ok=True)
with open(out_path, "w") as f:
    f.write("\n".join(out) + "\n")
print("Generated", out_path, f"({len(out)} lines)")
