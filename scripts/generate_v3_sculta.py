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

# Authentic whitewashed lime-stucco buildings (exact OSM footprints)
out.append(f"main_finca_gf = extrude2d({fmt_pts(poly_xy(511047005))}, {GF0}, {GF1}) | mat(\"stucco_white\", color=(0.945,0.928,0.892), roughness=0.88) | group(\"level_gf/main_finca\")")
out.append(f"north_wing_gf = extrude2d({fmt_pts(poly_xy(321367722))}, {GF0}, {GF1}) | mat(\"stucco_white\", color=(0.945,0.928,0.892), roughness=0.88) | group(\"level_gf/north_wing\")")
out.append(f"east_wing_gf = extrude2d({fmt_pts(poly_xy(321367987))}, {GF0}, {GF1}) | mat(\"stucco_cream\", color=(0.92,0.87,0.79), roughness=0.88) | group(\"level_gf/east_wing\")")
out.append(f"north_out_gf = extrude2d({fmt_pts(poly_xy(321367724))}, {GF0}, {GF1-0.4}) | mat(\"stucco_white\", color=(0.94,0.92,0.88), roughness=0.88) | group(\"level_gf/north_out\")")
out.append(f"sw_wing_gf = extrude2d({fmt_pts(sw_pts)}, {GF0}, {GF1-0.25}) | mat(\"stucco_white\", color=(0.95,0.935,0.90), roughness=0.87) | group(\"level_gf/garden_suites\")")
out.append(f"se_bldg_gf = extrude2d({fmt_pts(poly_xy(321367725))}, {GF0}, {GF1-0.35}) | mat(\"stucco_sand\", color=(0.89,0.81,0.70), roughness=0.88) | group(\"level_gf/se_building\")")
out.append(f"south_gate_bldg = extrude2d({fmt_pts(poly_xy(511047004))}, {GF0}, {GF1-0.55}) | mat(\"stucco_white\", color=(0.94,0.92,0.88), roughness=0.88) | group(\"level_gf/entrance\")")
out.append(f"nw_out_gf = extrude2d({fmt_pts(poly_xy(511047006))}, {GF0}, {GF1-0.55}) | mat(\"stucco_white\", color=(0.94,0.92,0.88), roughness=0.88) | group(\"level_gf/nw_out\")")

# Pamela's iconic candy-pink courtyard wall & terracotta paving inside U-notch
out.append("pamelas_wall = box(9.8, 0.55, 3.2) | rot(0,0,12) | move(-16.2, 22.8, 1.85) | mat(\"pamelas_pink\", color=(0.90,0.42,0.58), roughness=0.82) | group(\"level_gf/pamelas\")")
out.append("pamelas_floor = box(10.6, 9.2, 0.12) | rot(0,0,12) | move(-15.8, 17.5, 0.44) | mat(\"terracotta_paving\", color=(0.82,0.62,0.50), roughness=0.88) | group(\"level_gf/pamelas\")")

# Freddies neon & mirror disco ball inside courtyard wing
out.append("freddies_sign = text3d(\"FREDDIES\", height=0.50, depth=0.14) | rot(90,0,12) | move(-19.4, 22.35, 2.85) | mat(\"club_magenta\", color=(0.98,0.18,0.68), emissive=(0.95,0.12,0.58), roughness=0.25) | group(\"level_gf/freddies\")")
out.append("freddies_disco = sphere(0.54, segs=20, rings=12, at=(-16.0, 26.2, 3.05)) | mat(\"disco_mirror\", color=(0.96,0.97,1.0), metallic=1.0, roughness=0.05, emissive=(0.28,0.12,0.32)) | group(\"level_gf/freddies\")")

# Club Tropicana Pool (exact OSM polygon!)
pool_outer = scale_poly(pool_pts, 1.15, 1.15, 0)
pool_water_poly = scale_poly(pool_pts, 0.96, 0.96, 0)
out.append(f"pool_coping = extrude2d({fmt_pts(pool_outer)}, 0.42, 0.68) | cut(extrude2d({fmt_pts(pool_pts)}, 0.30, 0.90)) | mat(\"pool_coping\", color=(0.94,0.91,0.85), roughness=0.68) | group(\"level_gf/pool\")")
out.append(f"pool_basin = extrude2d({fmt_pts(pool_pts)}, 0.22, 0.48) | mat(\"pool_tile\", color=(0.14,0.68,0.80), roughness=0.28) | group(\"level_gf/pool\")")
out.append(f"pool_water = extrude2d({fmt_pts(pool_water_poly)}, 0.46, 0.62) | mat(\"pool_water\", color=(0.14,0.79,0.87), metallic=0.10, roughness=0.08, emissive=(0.02,0.12,0.16)) | group(\"level_gf/pool\")")

# Giant Red Crocodile sculpture + pink flamingo float!
out.append("red_crocodile = box(2.6, 0.68, 0.42, at=(0,0,0.21)) | add(box(1.0, 0.48, 0.34, at=(1.65,0,0.19))) | add(cone(0.28, 0.06, 1.65, segs=8) | rot(0,-90,0) | move(-1.25,0,0.16)) | rot(0,0,-28) | move(5.6, 12.6, 0.42) | mat(\"croc_red\", color=(0.86,0.14,0.16), roughness=0.36) | group(\"level_gf/pool_props\")")
out.append(f"flamingo_float = torus(0.50, 0.16, segs=18, rings=10, at=(0,0,0)) | add(cyl(0.09, 0.52, segs=10, at=(0.50,0,0.28))) | add(sphere(0.14, segs=10, rings=8, at=(0.53,0,0.56))) | move({pool_cx:.2f}, {pool_cy:.2f}, 0.66) | mat(\"flamingo_pink\", color=(0.98,0.36,0.62), roughness=0.35) | group(\"level_gf/pool_props\")")

# Poolside Bar & Cabana
out.append("pool_bar = box(2.4, 5.4, 1.04) | rot(0,0,12) | move(7.4, 16.5, 0.94) | mat(\"stucco_white\", color=(0.95,0.93,0.89), roughness=0.84) | group(\"level_gf/pool_bar\")")
out.append("pool_bar_top = box(2.7, 5.7, 0.12) | rot(0,0,12) | move(7.4, 16.5, 1.52) | mat(\"sabina_wood\", color=(0.42,0.27,0.16), roughness=0.58) | group(\"level_gf/pool_bar\")")
out.append("pool_bar_thatch = box(3.2, 6.2, 0.18) | rot(0,0,12) | move(7.4, 16.5, 3.35) | mat(\"thatch_roof\", color=(0.74,0.60,0.38), roughness=0.92) | group(\"level_gf/pool_bar\")")

# Authentic deep-plum / charcoal parasols seen across the real pool & courtyard in PNOA 2024!
out.append("_lounger = box(0.76, 1.98, 0.24, at=(0,0,0.16)) | add(box(0.72, 1.90, 0.08, at=(0,0,0.32))) | mat(\"lounge_white\", color=(0.96,0.95,0.92), roughness=0.78)")
out.append("pool_loungers = inst(_lounger, at=[(1.2,8.4,0.42),(2.8,8.8,0.42),(4.4,9.2,0.42),(-3.5,6.8,0.42),(-1.9,7.2,0.42),(4.2,4.6,0.42),(5.8,5.0,0.42)], rot=[(0,0,12),(0,0,12),(0,0,12),(0,0,12),(0,0,12),(0,0,12),(0,0,12)], group=\"level_gf/pool_props\", name=\"lounger\")")

out.append("_parasol = cyl(0.04, 2.2, segs=8, z0=0) | add(cone(1.22, 0.05, 0.48, segs=12, z0=1.92)) | mat(\"parasol_plum\", color=(0.30,0.22,0.30), roughness=0.84)")
out.append("pool_parasols = inst(_parasol, at=[(2.0,8.6,0.42),(5.2,9.4,0.42),(-2.7,7.0,0.42),(5.0,4.8,0.42),(-1.0,2.2,0.42),(8.2,1.2,0.22),(6.5,-2.5,0.22),(-6.8,3.2,0.42)], group=\"level_gf/pool_props\", name=\"parasol\")")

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

out.append(f"main_finca_1f = extrude2d({fmt_pts(poly_xy(511047005))}, {F10}, {F11}) | mat(\"stucco_white\", color=(0.955,0.94,0.905), roughness=0.86) | group(\"level_1f/main_finca\")")
out.append(f"north_wing_1f = extrude2d({fmt_pts(poly_xy(321367722))}, {F10}, {F11}) | mat(\"stucco_yellow\", color=(0.93,0.86,0.64), roughness=0.86) | group(\"level_1f/room_20_yellow\")")
out.append(f"east_wing_1f = extrude2d({fmt_pts(poly_xy(321367987))}, {F10}, {F11}) | mat(\"stucco_cream\", color=(0.93,0.88,0.80), roughness=0.86) | group(\"level_1f/east_wing\")")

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

# --- 5. MEDITERRANEAN FLORA (Matched to dark-green canopies in PNOA 2024!) ---
out.append("")
out.append("# --- 5. MEDITERRANEAN FLORA ---")
out.append("_palm_trunk = cone(0.28, 0.15, 6.4, segs=10, z0=0) | mat(\"palm_trunk\", color=(0.46,0.34,0.22), roughness=0.90)")
out.append("_palm_fronds = add([cone(1.22, 0.06, 0.42, segs=6, at=(1.40*cos(k*pi/4),1.40*sin(k*pi/4),6.15)) | rot(28*sin(k*pi/4),-28*cos(k*pi/4),k*45) for k in range(8)]) | mat(\"palm_leaf\", color=(0.24,0.44,0.22), roughness=0.78)")
palm_pts = [
    (-9.5, 6.0, 0.16), (8.2, 6.5, 0.16), (12.0, 12.2, 0.16),
    (-12.5, -5.0, 0.16), (2.5, -16.5, 0.16), (26.0, 16.5, 0.16),
    (34.5, -18.0, 0.16), (-35.0, 12.0, 0.16), (-18.0, -43.0, 0.16),
]
out.append(f"palm_trunks = inst(_palm_trunk, at={palm_pts}, group=\"landscape/flora\", name=\"palm_t\")")
out.append(f"palm_crowns = inst(_palm_fronds, at={palm_pts}, group=\"landscape/flora\", name=\"palm_c\")")

out.append("_pine = icosphere(3.4, subdiv=1) | scale(1.25, 1.15, 0.65) | move(0,0,4.2) | add(cyl(0.32, 3.6, segs=8, z0=0)) | mat(\"pine_green\", color=(0.24,0.32,0.20), roughness=0.90)")
# Dense northern Mediterranean pine ridge matching 2024 orthophoto!
pine_pts = [
    (-28, 53, 0.0), (-20, 56, 0.0), (-11, 55, 0.0), (-2, 56, 0.0),
    (8, 55, 0.0), (16, 52, 0.0), (24, 48, 0.0), (32, 44, 0.0),
    (40, 42, 0.0), (48, 44, 0.0), (20, 40, 0.0), (28, 34, 0.0),
    (-35, 38, 0.0), (-36, 18, 0.0), (54, -22, 0.0), (58, -18, 0.0),
    (-14, -22, 0.16), (10, -34, 0.16)
]
out.append(f"pine_forest = inst(_pine, at={pine_pts}, group=\"landscape/flora\", name=\"pine\")")

out.append("_cypress = cone(0.68, 0.08, 7.8, segs=10, z0=0.8) | add(cyl(0.16, 0.9, segs=8, z0=0)) | mat(\"cypress_green\", color=(0.16,0.28,0.16), roughness=0.86)")
cyp_pts = [(-33, 30, 0.16), (-33, -2, 0.16), (34, 14, 0.16), (36, -6, 0.16), (26, -44, 0.16)]
out.append(f"cypresses = inst(_cypress, at={cyp_pts}, group=\"landscape/flora\", name=\"cypress\")")

out_path = ROOT / "sculta" / "pikes_hotel_ibiza_v3.sculta"
out_path.parent.mkdir(parents=True, exist_ok=True)
with open(out_path, "w") as f:
    f.write("\n".join(out) + "\n")
print("Generated", out_path, f"({len(out)} lines)")
