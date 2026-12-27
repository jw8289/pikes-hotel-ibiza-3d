#!/usr/bin/env python3
"""
Generate exact 1:1 GPS-surveyed Pikes Hotel Ibiza v2 model in Sculta-Pipe
directly from OpenStreetMap polygons (/tmp/pikes_osm.json).
Origin: 38.99100° N, 1.32015° E  |  Units: meters (m)  |  Up: +Z
"""
import json, math

with open("/tmp/pikes_osm.json") as f:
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
    # Ensure CCW winding for clean Sculta extrude2d normals
    area = 0.5 * sum(pts[i][0]*pts[(i+1)%len(pts)][1] - pts[(i+1)%len(pts)][0]*pts[i][1] for i in range(len(pts)))
    if area < 0:
        pts.reverse()
    return pts

def fmt_pts(pts):
    return "[" + ", ".join(f"({x:.2f},{y:.2f})" for x, y in pts) + "]"

def centroid(pts):
    return (sum(x for x,_ in pts)/len(pts), sum(y for _,y in pts)/len(pts))

# Exact tennis court local frame from way/321367720
tc_pts = poly_xy(321367720)
tc_cx, tc_cy = centroid(tc_pts)
# Compute long axis angle of tennis court
# Edges: find longest edge
edges = []
for i in range(len(tc_pts)):
    x1, y1 = tc_pts[i]
    x2, y2 = tc_pts[(i+1)%len(tc_pts)]
    edges.append((math.hypot(x2-x1, y2-y1), x2-x1, y2-y1))
edges.sort(reverse=True)
_, dx, dy = edges[0]
tc_angle_deg = math.degrees(math.atan2(dy, dx))

# Exact pool centroid from way/321367721
pool_pts = poly_xy(321367721)
pool_cx, pool_cy = centroid(pool_pts)

# Compute scaled inner court polygon (keep same orientation & exact OSM center)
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

out = []
out.append("# =============================================================================")
out.append("# PIKES HOTEL IBIZA v2 — 1:1 GPS-SURVEYED SCULTA-PIPE MODEL")
out.append("# Source: OpenStreetMap polygons (38.99100 N, 1.32015 E) · Camí de sa Vorera 30")
out.append("# Split cleanly into level_gf/, level_1f/, level_2f/, landscape/")
out.append("# =============================================================================")
out.append("")

# --- 1. TERRAIN & ESTATE BOUNDARY ---
out.append("# --- 1. TERRAIN, ESTATE BOUNDARY & PARKING ---")
out.append("campo_base = box(136, 152, 2.6, z0=-2.6) | bevel(\"top_rim\", 0.5, segs=1) | mat(\"ibiza_earth\", color=(0.74,0.61,0.47), roughness=0.95) | group(\"landscape/terrain\")")
out.append(f"estate_ground = extrude2d({fmt_pts(poly_xy(511047952))}, 0.0, 0.35) | mat(\"garden_ground\", color=(0.81,0.75,0.64), roughness=0.90) | group(\"landscape/terrain\")")
out.append(f"parking_lot = extrude2d({fmt_pts(poly_xy(511047002))}, 0.0, 0.42) | mat(\"gravel_parking\", color=(0.72,0.68,0.62), roughness=0.94) | group(\"landscape/terrain\")")

# Subtle upper hillside terrace backing the north/east perimeter
out.append("hill_north_ridge = box(136, 26, 4.8, at=(0, 68, -0.6)) | bevel(\"top_rim\", 1.6, segs=2) | mat(\"ibiza_hill\", color=(0.66,0.55,0.42), roughness=0.96) | group(\"landscape/terrain\")")

# Dry-stone estate lawn patches around the south garden & pool terrace
out.append(f"pool_deck = extrude2d({fmt_pts(scale_poly(pool_pts, 2.25, 2.15, 0))}, 0.35, 0.65) | mat(\"sandstone_terrace\", color=(0.87,0.79,0.68), roughness=0.84) | group(\"landscape/terrain\")")
out.append("south_lawn = extrude2d([(-28,-44), (-6,-44), (-2,-12), (-28,-4)], 0.35, 0.44) | mat(\"garden_turf\", color=(0.40,0.50,0.29), roughness=0.92) | group(\"landscape/terrain\")")

# --- 2. GROUND FLOOR (level_gf) ---
out.append("")
out.append("# --- 2. GROUND FLOOR (level_gf) — 1:1 OSM FOOTPRINTS ---")
GF_BASE = 0.45
GF_TOP = 3.85

# Exact OSM buildings — Ground Floor shells
out.append(f"main_finca_gf = extrude2d({fmt_pts(poly_xy(511047005))}, {GF_BASE}, {GF_TOP}) | mat(\"stucco_white\", color=(0.955,0.935,0.895), roughness=0.87) | group(\"level_gf/main_finca\")")
out.append(f"north_wing_gf = extrude2d({fmt_pts(poly_xy(321367722))}, {GF_BASE}, {GF_TOP}) | mat(\"stucco_white\", color=(0.955,0.935,0.895), roughness=0.87) | group(\"level_gf/north_wing\")")
out.append(f"east_wing_gf = extrude2d({fmt_pts(poly_xy(321367987))}, {GF_BASE}, {GF_TOP}) | mat(\"stucco_white\", color=(0.955,0.935,0.895), roughness=0.87) | group(\"level_gf/east_wing\")")
out.append(f"north_out_gf = extrude2d({fmt_pts(poly_xy(321367724))}, {GF_BASE}, {GF_TOP-0.4}) | mat(\"stucco_white\", color=(0.95,0.925,0.88), roughness=0.88) | group(\"level_gf/north_out\")")
out.append(f"sw_wing_gf = extrude2d({fmt_pts(poly_xy(511047003))}, {GF_BASE}, {GF_TOP-0.3}) | mat(\"stucco_white\", color=(0.955,0.935,0.895), roughness=0.87) | group(\"level_gf/garden_suites\")")
out.append(f"se_bldg_gf = extrude2d({fmt_pts(poly_xy(321367725))}, {GF_BASE}, {GF_TOP-0.3}) | mat(\"stucco_white\", color=(0.955,0.935,0.895), roughness=0.87) | group(\"level_gf/se_building\")")
out.append(f"south_gate_bldg = extrude2d({fmt_pts(poly_xy(511047004))}, {GF_BASE}, {GF_TOP-0.4}) | mat(\"stucco_white\", color=(0.95,0.925,0.88), roughness=0.88) | group(\"level_gf/entrance\")")
out.append(f"nw_out_gf = extrude2d({fmt_pts(poly_xy(511047006))}, {GF_BASE}, {GF_TOP-0.5}) | mat(\"stucco_white\", color=(0.95,0.925,0.88), roughness=0.88) | group(\"level_gf/nw_out\")")

# Pamela's iconic candy-pink courtyard wall nestled right inside Main Finca's real U-notch!
out.append("pamelas_courtyard_wall = box(9.8, 0.55, 3.3) | rot(0,0,12) | move(-16.2, 22.8, 2.1) | mat(\"pamelas_pink\", color=(0.92,0.38,0.58), roughness=0.80) | group(\"level_gf/pamelas\")")
out.append("pamelas_floor = box(10.5, 9.2, 0.14) | rot(0,0,12) | move(-15.8, 17.5, 0.56) | mat(\"terracotta_paving\", color=(0.82,0.56,0.44), roughness=0.86) | group(\"level_gf/pamelas\")")

# Glowing Freddies neon sign on the courtyard-facing wall
out.append("freddies_sign = text3d(\"FREDDIES\", height=0.52, depth=0.14) | rot(90,0,12) | move(-19.5, 22.35, 3.05) | mat(\"club_magenta\", color=(0.98,0.18,0.68), emissive=(0.96,0.12,0.58), roughness=0.25) | group(\"level_gf/freddies\")")
out.append("freddies_disco = sphere(0.55, segs=20, rings=12, at=(-16.0, 26.2, 3.15)) | mat(\"disco_mirror\", color=(0.96,0.97,1.0), metallic=1.0, roughness=0.05, emissive=(0.28,0.12,0.32)) | group(\"level_gf/freddies\")")

# Club Tropicana Pool (exact OSM polygon!)
pool_outer = scale_poly(pool_pts, 1.16, 1.16, 0)
pool_water_poly = scale_poly(pool_pts, 0.96, 0.96, 0)
out.append(f"pool_coping = extrude2d({fmt_pts(pool_outer)}, 0.62, 0.92) | cut(extrude2d({fmt_pts(pool_pts)}, 0.50, 1.10)) | mat(\"pool_coping\", color=(0.94,0.90,0.84), roughness=0.66) | group(\"level_gf/pool\")")
out.append(f"pool_basin = extrude2d({fmt_pts(pool_pts)}, 0.45, 0.72) | mat(\"pool_tile\", color=(0.12,0.66,0.78), roughness=0.30) | group(\"level_gf/pool\")")
out.append(f"pool_water = extrude2d({fmt_pts(pool_water_poly)}, 0.66, 0.84) | mat(\"pool_water\", color=(0.10,0.80,0.88), metallic=0.12, roughness=0.06, emissive=(0.02,0.14,0.18)) | group(\"level_gf/pool\")")

# Iconic Giant Red Crocodile sculpture beside the pool!
out.append("red_crocodile = box(2.8, 0.72, 0.45, at=(0,0,0.22)) | add(box(1.1, 0.52, 0.36, at=(1.8,0,0.20))) | add(cone(0.32, 0.06, 1.8, segs=8) | rot(0,-90,0) | move(-1.35,0,0.18)) | rot(0,0,-28) | move(5.8, 12.6, 0.65) | mat(\"croc_red\", color=(0.86,0.14,0.16), roughness=0.38) | group(\"level_gf/pool_props\")")

# Pink flamingo float inside the real pool!
out.append(f"flamingo_float = torus(0.52, 0.17, segs=18, rings=10, at=(0,0,0)) | add(cyl(0.10, 0.55, segs=10, at=(0.52,0,0.30))) | add(sphere(0.15, segs=10, rings=8, at=(0.55,0,0.60))) | move({pool_cx:.2f}, {pool_cy:.2f}, 0.88) | mat(\"flamingo_pink\", color=(0.98,0.36,0.62), roughness=0.35) | group(\"level_gf/pool_props\")")

# Poolside Bar & Cabana (between Pool & East Wing)
out.append("pool_bar = box(2.4, 5.6, 1.08) | rot(0,0,12) | move(7.2, 16.5, 1.19) | mat(\"stucco_white\", color=(0.955,0.935,0.895), roughness=0.84) | group(\"level_gf/pool_bar\")")
out.append("pool_bar_top = box(2.7, 5.9, 0.12) | rot(0,0,12) | move(7.2, 16.5, 1.79) | mat(\"sabina_wood\", color=(0.42,0.27,0.16), roughness=0.58) | group(\"level_gf/pool_bar\")")
out.append("pool_bar_thatch = box(3.2, 6.4, 0.20) | rot(0,0,12) | move(7.2, 16.5, 3.65) | mat(\"thatch_roof\", color=(0.76,0.62,0.38), roughness=0.92) | group(\"level_gf/pool_bar\")")
out.append("pool_bar_neon = box(0.08, 3.6, 0.20) | rot(0,0,12) | move(5.65, 16.5, 3.45) | mat(\"pikes_pink_neon\", color=(0.98,0.22,0.56), emissive=(0.92,0.14,0.46), roughness=0.30) | group(\"level_gf/pool_bar\")")

# Poolside loungers & pink striped parasols
_lounger = "_lounger = box(0.76, 1.98, 0.26, at=(0,0,0.18)) | add(box(0.72, 1.90, 0.08, at=(0,0,0.35))) | mat(\"lounge_white\", color=(0.96,0.95,0.92), roughness=0.78)"
out.append(_lounger)
out.append("pool_loungers = inst(_lounger, at=[(0.4,8.0,0.65),(2.0,8.4,0.65),(3.6,8.8,0.65),(5.2,9.2,0.65),(-4.8,7.0,0.65),(-3.2,7.4,0.65)], rot=[(0,0,12),(0,0,12),(0,0,12),(0,0,12),(0,0,12),(0,0,12)], group=\"level_gf/pool_props\", name=\"lounger\")")

out.append("_parasol = cyl(0.04, 2.25, segs=8, z0=0) | add(cone(1.18, 0.05, 0.52, segs=12, z0=1.95)) | mat(\"parasol_pink\", color=(0.93,0.44,0.63), roughness=0.80)")
out.append("pool_parasols = inst(_parasol, at=[(1.2,8.2,0.65),(4.4,9.0,0.65),(-4.0,7.2,0.65)], group=\"level_gf/pool_props\", name=\"parasol\")")

# Exact Hot Pink & Lime Green Tennis Court (way/321367720)!!
tc_outer = scale_poly(tc_pts, 1.18, 1.10, tc_angle_deg)
tc_inner = scale_poly(tc_pts, 0.78, 0.80, tc_angle_deg)
out.append(f"tennis_lime_surround = extrude2d({fmt_pts(tc_outer)}, 0.35, 0.52) | mat(\"tennis_lime\", color=(0.44,0.76,0.30), roughness=0.80) | group(\"level_gf/tennis\")")
out.append(f"tennis_hot_pink = extrude2d({fmt_pts(tc_inner)}, 0.38, 0.56) | mat(\"tennis_hot_pink\", color=(0.90,0.22,0.54), roughness=0.76) | group(\"level_gf/tennis\")")
out.append(f"tennis_net = box(0.06, 10.6, 1.00) | rot(0,0,{tc_angle_deg:.2f}) | move({tc_cx:.2f}, {tc_cy:.2f}, 1.04) | mat(\"court_white\", color=(0.98,0.98,0.98), roughness=0.60) | group(\"level_gf/tennis\")")
# White court markings group
lines_local = (
    "box(18.6, 0.14, 0.04, at=(0,-4.4,0.58))"
    " | add(box(18.6, 0.14, 0.04, at=(0,4.4,0.58)))"
    " | add(box(0.14, 8.9, 0.04, at=(-9.2,0,0.58)))"
    " | add(box(0.14, 8.9, 0.04, at=(9.2,0,0.58)))"
    " | add(box(18.6, 0.10, 0.04, at=(0,-3.3,0.58)))"
    " | add(box(18.6, 0.10, 0.04, at=(0,3.3,0.58)))"
    " | add(box(0.10, 6.6, 0.04, at=(-4.6,0,0.58)))"
    " | add(box(0.10, 6.6, 0.04, at=(4.6,0,0.58)))"
    " | add(box(9.2, 0.10, 0.04, at=(0,0,0.58)))"
)
out.append(f"tennis_lines = {lines_local} | rot(0,0,{tc_angle_deg:.2f}) | move({tc_cx:.2f}, {tc_cy:.2f}, 0) | mat(\"court_white\", color=(0.99,0.99,0.99), roughness=0.52) | group(\"level_gf/tennis\")")

# Rockovery white tensioned canopy right beside the tennis court (between court & SE Bldg)
out.append("rockovery_deck = box(6.8, 5.4, 0.18) | rot(0,0,12) | move(10.5, -5.0, 0.50) | mat(\"sabina_wood\", color=(0.56,0.40,0.26), roughness=0.80) | group(\"level_gf/rockovery\")")
out.append("rockovery_canopy = cone(4.2, 0.25, 1.4, segs=4) | rot(0,0,57) | move(10.5, -5.0, 2.85) | mat(\"lounge_white\", color=(0.97,0.96,0.94), roughness=0.72) | group(\"level_gf/rockovery\")")

# Entrance PIKES sign near parking/south arrival
out.append("entrance_sign = text3d(\"PIKES\", height=0.85, depth=0.18) | rot(90,0,14) | move(-6.0, -48.5, 4.0) | mat(\"pikes_pink_neon\", color=(0.98,0.22,0.56), emissive=(0.92,0.14,0.46), roughness=0.30) | group(\"level_gf/entrance\")")

# --- 3. FIRST FLOOR (level_1f) ---
out.append("")
out.append("# --- 3. FIRST FLOOR (level_1f) — SUITES, BALCONIES & YELLOW WING ---")
F1_BASE = 3.85
F1_TOP = 7.15

out.append(f"main_finca_1f = extrude2d({fmt_pts(poly_xy(511047005))}, {F1_BASE}, {F1_TOP}) | mat(\"stucco_white\", color=(0.96,0.94,0.90), roughness=0.86) | group(\"level_1f/main_finca\")")
out.append(f"north_wing_1f = extrude2d({fmt_pts(poly_xy(321367722))}, {F1_BASE}, {F1_TOP}) | mat(\"stucco_yellow\", color=(0.93,0.84,0.58), roughness=0.85) | group(\"level_1f/room_20_yellow\")")
out.append(f"east_wing_1f = extrude2d({fmt_pts(poly_xy(321367987))}, {F1_BASE}, {F1_TOP}) | mat(\"stucco_white\", color=(0.96,0.94,0.90), roughness=0.86) | group(\"level_1f/east_wing\")")

# Balcony railings along Room 21/24 overlooking the pool
out.append("balcony_rail_21 = box(8.4, 0.10, 0.95) | rot(0,0,12) | move(0.5, 27.6, 4.35) | mat(\"wrought_iron\", color=(0.14,0.14,0.16), metallic=0.82, roughness=0.40) | group(\"level_1f/balconies\")")
out.append("balcony_rail_24 = box(8.2, 0.10, 0.95) | rot(0,0,12) | move(17.2, 13.8, 4.35) | mat(\"wrought_iron\", color=(0.14,0.14,0.16), metallic=0.82, roughness=0.40) | group(\"level_1f/balconies\")")

# --- 4. SECOND FLOOR & ROOFTOPS (level_2f) ---
out.append("")
out.append("# --- 4. SECOND FLOOR / ROOFTOPS (level_2f) — TERRACES, ROOFS & CHIMNEYS ---")
R_BASE = 7.15

# Terracotta hipped/parapet roof caps conforming 1:1 to OSM footprints!
out.append(f"main_finca_roof = extrude2d({fmt_pts(poly_xy(511047005))}, {R_BASE}, {R_BASE+0.55}) | mat(\"terracotta_roof\", color=(0.74,0.36,0.23), roughness=0.84) | group(\"level_2f/roofs\")")
out.append(f"north_wing_roof = extrude2d({fmt_pts(poly_xy(321367722))}, {R_BASE}, {R_BASE+0.45}) | mat(\"sandstone_terrace\", color=(0.88,0.80,0.68), roughness=0.82) | group(\"level_2f/rooftop_terrace\")")
out.append(f"east_wing_roof = extrude2d({fmt_pts(poly_xy(321367987))}, {R_BASE}, {R_BASE+0.50}) | mat(\"terracotta_roof\", color=(0.74,0.36,0.23), roughness=0.84) | group(\"level_2f/roofs\")")
out.append(f"sw_wing_roof = extrude2d({fmt_pts(poly_xy(511047003))}, {GF_TOP-0.3}, {GF_TOP+0.25}) | mat(\"terracotta_roof\", color=(0.74,0.36,0.23), roughness=0.84) | group(\"level_2f/roofs\")")
out.append(f"se_bldg_roof = extrude2d({fmt_pts(poly_xy(321367725))}, {GF_TOP-0.3}, {GF_TOP+0.25}) | mat(\"terracotta_roof\", color=(0.74,0.36,0.23), roughness=0.84) | group(\"level_2f/roofs\")")
out.append(f"south_gate_roof = extrude2d({fmt_pts(poly_xy(511047004))}, {GF_TOP-0.4}, {GF_TOP+0.10}) | mat(\"terracotta_roof\", color=(0.74,0.36,0.23), roughness=0.84) | group(\"level_2f/roofs\")")

# Pikes Rooftop Terrace pergola above pool-facing North Wing!
out.append("rooftop_pergola = box(9.5, 5.2, 0.14) | rot(0,0,12) | move(4.2, 33.0, 9.85) | mat(\"sabina_wood\", color=(0.45,0.30,0.18), roughness=0.80) | group(\"level_2f/rooftop_terrace\")")
out.append("_rt_post = cyl(0.08, 2.25, segs=8, z0=7.6) | mat(\"sabina_wood\", color=(0.38,0.25,0.16), roughness=0.80)")
out.append("rooftop_posts = inst(_rt_post, at=[(0.4,30.8,0),(8.0,32.4,0),(-0.4,34.4,0),(7.2,36.0,0)], group=\"level_2f/rooftop_terrace\", name=\"rt_post\")")

# Traditional whitewashed Ibizan chimney stacks
out.append("_chimney = box(0.95, 0.95, 2.1, z0=0) | add(box(1.18, 1.18, 0.18, at=(0,0,2.1))) | mat(\"stucco_white\", color=(0.96,0.94,0.90), roughness=0.86)")
out.append("chimneys = inst(_chimney, at=[(-22.0,38.0,7.7),(-12.0,34.0,7.7),(18.0,21.0,7.65),(-26.0,-16.0,3.8)], group=\"level_2f/roofs\", name=\"chimney\")")

# Sculptural rooftop sheep (famous Pikes Ibiza quirk!)
out.append("_sheep = box(0.9, 0.55, 0.5, z0=0.35) | add(sphere(0.22, segs=8, rings=6, at=(0.55,0,0.65))) | mat(\"lounge_white\", color=(0.97,0.96,0.94), roughness=0.90)")
out.append("rooftop_sheep = inst(_sheep, at=[(-9.5,31.0,7.7),(-10.8,29.5,7.7)], rot=[(0,0,25),(0,0,-40)], group=\"level_2f/roofs\", name=\"sheep\")")

# --- 5. MEDITERRANEAN FLORA ---
out.append("")
out.append("# --- 5. MEDITERRANEAN FLORA (PALMS, CYPRESSES, OLIVES, BOUGAINVILLEA) ---")
out.append("_palm_trunk = cone(0.30, 0.16, 6.8, segs=10, z0=0) | mat(\"palm_trunk\", color=(0.48,0.35,0.23), roughness=0.90)")
out.append("_palm_fronds = add([cone(1.25, 0.06, 0.45, segs=6, at=(1.45*cos(k*pi/4),1.45*sin(k*pi/4),6.55)) | rot(28*sin(k*pi/4),-28*cos(k*pi/4),k*45) for k in range(8)]) | mat(\"palm_leaf\", color=(0.24,0.48,0.22), roughness=0.76)")
palm_pts = [
    (-9.5, 6.0, 0.45), (8.2, 6.5, 0.45), (12.0, 12.2, 0.45),
    (-12.5, -5.0, 0.45), (2.5, -16.5, 0.45), (26.0, 16.5, 0.45),
    (33.5, -16.0, 0.35), (-35.0, 12.0, 0.35), (-18.0, -43.0, 0.35),
    (28.0, -24.0, 0.35)
]
out.append(f"palm_trunks = inst(_palm_trunk, at={palm_pts}, group=\"landscape/flora\", name=\"palm_t\")")
out.append(f"palm_crowns = inst(_palm_fronds, at={palm_pts}, group=\"landscape/flora\", name=\"palm_c\")")

out.append("_cypress = cone(0.75, 0.08, 8.2, segs=10, z0=0.8) | add(cyl(0.18, 0.9, segs=8, z0=0)) | mat(\"cypress_green\", color=(0.15,0.33,0.17), roughness=0.85)")
cyp_pts = [
    (-35.0, 42.0, 0.35), (-32.0, 32.0, 0.35), (-36.0, 0.0, 0.35),
    (-33.0, -32.0, 0.35), (14.0, 36.0, 0.35), (28.0, 26.0, 0.35),
    (35.0, 8.0, 0.35), (34.0, -6.0, 0.35), (26.0, -48.0, 0.35)
]
out.append(f"cypresses = inst(_cypress, at={cyp_pts}, group=\"landscape/flora\", name=\"cypress\")")

out.append("_olive = icosphere(2.3, subdiv=1) | scale(1.2, 1.0, 0.7) | move(0,0,3.6) | add(cyl(0.28, 3.2, segs=8, z0=0)) | mat(\"olive_green\", color=(0.30,0.44,0.24), roughness=0.88)")
olive_pts = [
    (-40.0, 24.0, 0.35), (-42.0, -18.0, 0.35), (12.0, 48.0, 0.35),
    (38.0, -28.0, 0.35), (-14.0, -20.0, 0.44), (40.0, 24.0, 0.35)
]
out.append(f"olives = inst(_olive, at={olive_pts}, group=\"landscape/flora\", name=\"olive\")")

out.append("_boug = icosphere(1.0, subdiv=1) | scale(1.2, 0.85, 0.75) | mat(\"bougainvillea\", color=(0.86,0.16,0.46), roughness=0.80)")
out.append("bougainvillea = inst(_boug, at=[(-13.5,22.2,3.4),(-18.5,22.8,3.6),(6.2,13.6,3.5),(-20.2,-34.5,3.5)], group=\"landscape/flora\", name=\"boug\")")

out_path = "/home/antigravity/pikes-hotel-ibiza-3d/sculta/pikes_hotel_ibiza_v2.sculta"
with open(out_path, "w") as f:
    f.write("\n".join(out) + "\n")
print("Generated", out_path, f"({len(out)} lines)")
