# Pikes Hotel Ibiza — 3D Interactive Model (Sculta)

A fully interactive 3D architectural model of **Pikes Hotel Ibiza** (Camí de Sa Vorera, San Antonio, Ibiza), authored parametrically in **[Sculta](https://github.com/wrong-nebula/sculta)** (formerly **Forma**) v0.5.1 and paired with a browser-based interactive Three.js viewer.

![Pikes Hotel Ibiza Isometric Sculta Render](renders/pikes_iso.png)

## Iconic Areas Modeled

- **Main Finca & Reception** — 500-year-old whitewashed lime-stucco house, arched colonnade porch, Balearic slate shutters, terracotta pitched roofs, chimney stacks, **Room 21** balcony, **Room 24** corner tower, and glowing `PIKES` signage.
- **Club Tropicana Pool & Sun Terrace** — Aquamarine swimming pool with Roman entry steps, pink flamingo float, white loungers, striped pink parasols, four-poster Balearic daybeds, and thatched poolside bar.
- **Plaza Mayor & Room 39 Restaurant** — Multi-level dining courtyard with sabina-wood pergola, glowing festoon lights, dining tables, and **Pamela's Pink Courtyard** wall.
- **Freddies Nightclub** — Cutaway interior view of Freddie Mercury's legendary suite turned intimate club, featuring the DJ booth, dark velvet floor, mirror disco ball, and `FREDDIES` neon sign.
- **Hot Pink Tennis Court** — Pikes' iconic magenta court with raised white regulation lines, net, perimeter fence posts, and umpire chair.
- **Sunset Terrace & Garden Bar** — Circular whitewashed bar with thatched canopy and west-facing lounge seating.
- **Garden Suites (Rooms 1–4) & Rockovery** — Private casita suites with alfresco soaking tubs and the timber-decked Rockovery wellness pavilion.
- **Mediterranean Grounds & Flora** — Stepped hillside plateau, dry-stone *marès* retaining walls, entrance drive & gateway, palms, cypresses, olive trees, terracotta planters, and bougainvillea.

## Quad Orthographic View (Sculta Studio Renderer)

![Pikes Hotel Ibiza Quad View](renders/pikes_quad.png)

## Repository Structure

```text
pikes-hotel-ibiza-3d/
├── sculta/
│   └── pikes_hotel_ibiza.sculta   # Source Sculta-Pipe script (53 watertight parts + 167 instances)
├── exports/
│   ├── pikes_hotel_ibiza.glb      # Web & real-time 3D (glTF 2.0 binary)
│   ├── pikes_hotel_ibiza.stl      # 3D printing / CAD mesh
│   ├── pikes_hotel_ibiza.obj      # Universal mesh exchange
│   └── pikes_hotel_ibiza.usdz     # Apple AR Quick Look
├── renders/
│   ├── pikes_iso.png              # Sculta zero-GPU isometric studio render
│   └── pikes_quad.png             # Sculta zero-GPU quad orthographic render
└── web/
    ├── index.html                 # Interactive Three.js 3D viewer (Midday / Sunset / Freddies Night)
    └── pikes_hotel_ibiza.glb      # Deployed copy of the Sculta-built GLB
```

## Interactive 3D Viewer Features

- **Smooth OrbitControls** (drag to orbit, scroll to zoom, right-click to pan)
- **Camera Fly-To Presets**: Overview, Club Tropicana Pool, Freddies, Pink Tennis, Room 39, Sunset Terrace, Main Finca
- **Time-of-Day Moods**: Midday, Golden Sunset, and **Freddies Night** (animated disco glow, glowing neon signs, warm festoon lights, underwater pool glow)
- **Clickable 3D Labels** with Pikes history cards
- **Wireframe & Auto-Orbit toggles**
- **Direct Downloads** for GLB, STL, USDZ, and `.sculta` source

## Rebuild from Source with Sculta

```bash
# Install Sculta CLI (v0.5.1+)
curl -fsSL https://raw.githubusercontent.com/wrong-nebula/sculta/main/scripts/install.sh | sh

# Strict evaluation & multi-format export
sculta eval --strict --scene --out exports/pikes_hotel_ibiza.glb sculta/pikes_hotel_ibiza.sculta
sculta eval --strict --scene --out exports/pikes_hotel_ibiza.stl sculta/pikes_hotel_ibiza.sculta
sculta convert exports/pikes_hotel_ibiza.glb -o exports/pikes_hotel_ibiza.usdz,exports/pikes_hotel_ibiza.obj

# Studio renders
sculta render --scene --view iso --size 1024 --aa --out renders/pikes_iso.png sculta/pikes_hotel_ibiza.sculta
sculta render --scene --view quad --size 1024 --aa --out renders/pikes_quad.png sculta/pikes_hotel_ibiza.sculta

# Preview interactive viewer locally
python3 -m http.server 8080
# Open http://localhost:8080/web/
```
