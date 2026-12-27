"""Regenerate docs/site-plan.svg from the V2 Sculta snapshot using Python 3."""
from ast import literal_eval
from math import hypot
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'sculta/pikes_hotel_ibiza_v2.sculta').read_text()
parts = dict(line.split(' = ', 1) for line in source.splitlines() if ' = ' in line)


def ring(name):
    expression = parts[name]
    if not expression.startswith('extrude2d(['):
        raise ValueError(name)
    return literal_eval(expression[10:expression.index(']')+1])


def edges(points):
    return zip(points, points[1:] + points[:1])


def area(points):
    return abs(sum(a*d-b*c for (a,b),(c,d) in edges(points))) / 2


def clearance(points, x, y):
    """Signed distance in metres. Positive inside, negative outside."""
    inside = False
    distance = float('inf')
    for (a,b),(c,d) in edges(points):
        u, v = c-a, d-b
        if (b > y) != (d > y) and x < a + u*(y-b)/v:
            inside = not inside
        t = min(1, max(0, ((x-a)*u + (y-b)*v)/(u*u + v*v)))
        distance = min(distance, hypot(x-a-t*u, y-b-t*v))
    return distance if inside else -distance


buildings = ['main_finca_gf','north_wing_gf','east_wing_gf','north_out_gf',
             'sw_wing_gf','se_bldg_gf','south_gate_bldg','nw_out_gf']
names = ['Finca','North wing','East wing','North outbuilding','Southwest wing',
         'Southeast block','South gate block','Northwest block','Pool basin']
stack = literal_eval(parts['chimneys'].split('at=')[1].split(']')[0]+']')[-1]
gap = clearance(ring('sw_wing_roof'), *stack[:2])
print(f'SW chimney signed centre clearance {gap:.4f} m')
for key in buildings + ['pool_basin']:
    print(key, round(area(ring(key)), 2))

svg = ['''<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="1100" viewBox="0 0 1040 1100">
<title>Pikes Ibiza | V2 model footprint review</title>
<rect width="1040" height="1100" fill="#faf7ef"/>
<g font-family="DejaVu Sans" fill="#153b3d">
<text x="48" y="55" font-size="18" letter-spacing="3">PIKES IBIZA   /   V3 STUDY   01</text>
<text x="45" y="110" font-size="46" font-weight="bold">Existing model footprints</text>
<text x="48" y="150" font-size="20">V2 geometry in metres · Real dimensions remain unverified</text>
<path d="M48 175H990 M48 1010H990" stroke="#789590"/>
<g transform="translate(332 588) scale(6 -6)" stroke-width="0.32">''']
for key, colour in [('estate_ground','#e2ebde'),('parking_lot','#cdc8b9'),
                    ('pool_deck','#f6cea9'),('tennis_hot_pink','#ec9ca6')] + [
                        (k,'#24575a') for k in buildings] + [('pool_basin','#32cbce')]:
    coords = ' '.join(f'{x},{y}' for x,y in ring(key))
    svg.append(f'<polygon points="{coords}" fill="{colour}" stroke="#153b3d"/>')
svg.append(f'<circle cx="{stack[0]}" cy="{stack[1]}" r="1.25" fill="#ff5f32" stroke="white"/></g>')
svg.append('''<path d="M542 258l9 -35 9 35 -9 -6z"/><text x="544" y="214" font-size="18">N</text>
<path d="M430 956h120" stroke="#153b3d" stroke-width="6"/>
<path d="M490 956h60" stroke="#8ca6a3" stroke-width="6"/>
<text x="430" y="985" font-size="16" text-anchor="middle">0</text><text x="490" y="985" font-size="16" text-anchor="middle">10</text><text x="550" y="985" font-size="16" text-anchor="middle">20 m</text>
<text x="644" y="226" font-size="16" letter-spacing="2">MODEL AREAS</text>''')
for i,(key,label) in enumerate(zip(buildings+['pool_basin'], names)):
    y = 270 + 40*i
    svg.append(f'<text x="644" y="{y}" font-size="18">{label}</text>'
               f'<text x="990" y="{y}" text-anchor="end" font-size="18">{area(ring(key)):.1f} m²</text>')
for i,(colour,label) in enumerate([('#24575a','Building shells'),('#32cbce','Basin outline'),
        ('#cdc8b9','Parking'),('#ec9ca6','Court surface · scaled'),('#f6cea9','Pool deck · scaled'),
        ('#ff5f32','SW chimney centre')]):
    y = 666 + i*39
    svg.append(f'<rect x="644" y="{y-16}" width="18" height="18" fill="{colour}"/>'
               f'<text x="678" y="{y}" font-size="18">{label}</text>')
svg.append(f'''<text x="644" y="928" font-size="18">Chimney centre is {abs(gap):.2f} m</text>
<text x="644" y="955" font-size="18">{"outside" if gap < 0 else "inside"} the model roof outline.</text>
<text x="48" y="1052" font-size="16">Map data © OpenStreetMap contributors · openstreetmap.org/copyright · V2 Sculta source</text>
</g></svg>''')
(ROOT / 'docs/site-plan.svg').write_text('\n'.join(svg)+'\n')
