# Structure Catalog & World Scatter Guide

`scripts/structure_catalog.py` adds **14 parametric, strictly orthogonal, walkable Minecraft 26.3 / 1.21+ structure archetypes** plus a collision-free **world scatter engine** that exports individual `.schem` assets (for Axiom / WorldEdit stamping), a combined world `.schem` (Sponge v3 default), a top-down scatter map, a multi-angle isometric overview, and a JSON manifest.

## CLI Commands

```bash
# List all 13 archetypes with category, placement, and approx_size
python3 scripts/mc_architect.py structure list

# Export a single structure (.schem + _overview.png + _meta.json)
python3 scripts/mc_architect.py structure ship -o out/ship --seed 42 --schem-version 3
python3 scripts/mc_architect.py structure khrushchyovka -o out/panelka --variant brick
python3 scripts/mc_architect.py structure palace -o out/palace --variant prismarine

# Scatter multiple structures across generated terrain (flat | rolling | coastal)
python3 scripts/mc_architect.py scatter assets/examples_locations/world_scatter_showcase.json -o out/scatter --schem-version 3
```

## 13 Archetypes

| Archetype | Category | Placement | Approx Size (W×H×L) | Key Features |
| :--- | :--- | :--- | :--- | :--- |
| `tent` | `camp` | `land` | 9×6×9 | Wool A-frame tent, spruce poles, carpet, bed, barrel, chest, lantern |
| `raft` | `maritime` | `water` | 7×10×13 | Log + unlit campfire raft, mast & striped sail, rudder, cargo, lantern |
| `camp` | `camp` | `land` | 23×8×21 | 3 tents around central campfire & benches, supply cart, weapon rack, banner |
| `ship` | `maritime` | `water` | 11×22×31 | Curved dark-oak/spruce hull, stern cabin, 2 masts, billowing sails, crow's nest, bowsprit |
| `outpost` | `military` | `land` | 25×19×23 | Spruce palisade, gatehouse, watchtower with ladder, tent, banners |
| `watchtower` | `military` | `land` | 11×25×11 | Deepslate plinth, arrow slits, full interior ladder under roof, battlements, spire |
| `warehouse` | `civic` | `land` | 15×17×21 | Double cart doors, timber loft, protruding crane & hanging barrel, cargo stacks |
| `church` | `civic` | `land` | 17×31×27 | Cruciform nave, belfry with hanging `bell`, stained glass, pews, altar |
| `manor` | `residential` | `land` | 28×23×26 | Compiled via `ArchitectCompiler` (`grand_manor`) + walled garden & fountain |
| `castle` | `military` | `land` | 37×30×37 | Curtain wall, 4 corner bastions, portcullis gatehouse, well, central keep |
| `palace` | `civic` | `land` | 43×28×31 | Symmetrical `smooth_quartz`/`calcite` colonnade, wings, dome, throne room, forecourt |
| `citadel` | `military` | `land` | 35×42×35 | Tiered deepslate/blackstone fortress, buttresses, spires, vaulted throne hall |
| `khrushchyovka` | `modern` | `land` | 29×22×15 | 5-story Soviet panelka, 2 entrances & canopies, half-floor stairwell windows, balconies, roof vents/antennas, walkable stairs |
| `fishing_hut` | `maritime` | `water` | 18×16×18 | Stilt fishing hut over **pure `minecraft:water[level=0]` from `y=0..waterline_y`** (`underwater_air_count == 0`, `seabed_blocks == 0`), pier, net rack, skiff boat, dormer, chimney |

## Mandatory Water & Asset Placement Rules

- **Clean flat-world asset**: Perimeter edges converge to one flat height (`edge_blend_flat: true`, unified `base_y`, dry seam).
- **Elevated / uneven-terrain asset**: Include a **2–3 layer stepped plinth pedestal** beneath the main floor (`foundation_height >= 2`, slab/stair base apron clear of doors) so the build sits grounded rather than as a flat box.
- **Clean water asset (`fishing_hut`, optional `fill_underwater=True` on `ship`/`raft`)**: Fill **ALL air from `y = 0` to `waterline_y` (inclusive) with pure `minecraft:water[level=0]`** (`underwater_air_count == 0`, zero air pockets underwater) and keep **`seabed_blocks == 0`** (no dirt/sand/stone/gravel seabed below pilings or hull). `audit_structure()` validates and reports both `underwater_air_count` and `seabed_blocks`.
- **No chimneys through balconies**: Never place `chimney`/`fireplace`/`sculpted_chimney` on the same wall or within 2 blocks horizontally (X/Z) of `balcony`/`porch`/`bay_window`.
- **Spotty grass/tall grass noise on open turf**: Use clustered FBM noise (~20–28% coverage) of `short_grass`, `fern`, 2-block `tall_grass`, and rare wildflowers rather than solid bone-meal spam.

## Scatter JSON Spec

```json
{
  "name": "Coastal Haven Scatter Showcase",
  "size": [180, 180],
  "terrain": "coastal",
  "edge_blend_flat": true,
  "seed": 2026,
  "min_spacing": 6,
  "paths": true,
  "trees": true,
  "export_individual": true,
  "export_combined": true,
  "structures": [
    { "archetype": "manor", "count": 1, "seed": 101 },
    { "archetype": "ship", "count": 1, "seed": 201, "variant": "red" },
    { "archetype": "outpost", "pos": [40, 40], "rotate": 90, "seed": 103 }
  ]
}
```

- `terrain`: `"flat"`, `"rolling"`, or `"coastal"` (creates dry land + southern sea so `raft` and `ship` seat cleanly at `water_y`).
- `edge_blend_flat`: smoothstep-blends outer perimeter to `base_y` for seamless pasting onto flat worlds.
- Outputs: `structures/<id>.schem`, `<slug>.schem`, `<slug>_scatter_map.png`, `<slug>_overview.png`, and `<slug>_manifest.json` (`collisions == 0`).
