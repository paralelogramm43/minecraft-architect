# minecraft-architect

Agent-native **Minecraft 26.3 / 1.21.1+** architecture, location masterplan, water-city, and structure-catalog skill with automated **AI Vision 3D room cutaways**, **3D player-walkability QA**, and **SpongeV3 `.schem`** export (including full `BlockEntities` support for Axiom / WorldEdit).

---

## Key Features

- **Minecraft 26.3 / 1.21.1+ Export**: Exports Sponge Schematic v3/v2 (`.schem`) with valid `BlockEntities` (`minecraft:sign`, `minecraft:barrel`, `minecraft:chest`, `minecraft:banner`, furnaces, etc.), `.litematic`, `.nbt`, `.mcfunction`, CraftScript (`.js`), and interactive 3D HTML5 previews.
- **Strict Non-Diagonal Compound Architecture**: Zero 45° diagonal houses (`diagonal_violations == 0`). Variety comes from compound orthogonal footprints: `L_shape`, `T_shape`, `cross`, `U_courtyard`, `stepped_trapezoid`, `twin_annex`, and `tower_wing`.
- **100% 3D Player-Walkability & Clean Geometry QA**:
  - Automatic inter-volume archways between adjacent rooms on the same floor.
  - Straight or L-shaped staircases with underside inverted stairs (`half=top, facing=opposite`), ceiling/floor cutouts (`>= 3` headroom), railings, and collision avoidance against chimneys, fireplaces, and windows.
  - Built-in 3D BFS walkability check (`indoor_rooms_reachable_pct`, `upper_floors_reachable_pct`, `sky_stairs_count == 0`).
  - `_RoofGridGuard` keeps roofs out of interior rooms; chimney-balcony conflict resolver moves chimneys away from balconies, porches, and bay windows.
  - Automatic `resolve_derived_block_states()` connects all glass panes, iron bars, fences, walls, and double-door hinges (`disconnected_panes_count == 0`, `gapped_doors_count == 0`).
- **AI Vision Room Cutaways & Pro Interiors**: Generates `*_room_vision.png` cutaways and scores interiors (`v15_vision_engine.py`). Classic builds follow a cohesive **spruce + dark oak + deepslate + warm plaster** harmony (`calcite`, `smooth_quartz`, `diorite`) with built-in hearths, kitchen/storage/forge cabinet rows, rugs, curtains, bookshelves, and 2-phase lighting.
- **3D FBM Weathering & Natural Terraforming**: Coherent 3–5 block weathering clusters and vertical moisture/AO streaks (no white-noise confetti), dark-roof invariant (`60-30-10`), sedimentary cliff strata (`tuff`, `cobbled_deepslate`, `andesite`, `stone`), shoreline moisture gradients with cattails, 3-scale boulders, feathered forest edges, cypress trees, and patchy FBM grass/tall-grass scatter.
- **Flat-Edge & Underwater Asset Rules**:
  - Clean standalone / city assets flatten perimeter edges (`edge_blend_flat: true`) for seamless pasting on flat worlds while preserving rich interior relief.
  - Elevated / uneven assets add a 2–3 layer stepped foundation plinth.
  - Pure water assets (`fishing_hut`, or `fill_underwater=True` on `ship`/`raft`) fill `y=0..waterline_y` completely with `minecraft:water[level=0]` (zero underwater air pockets and zero seabed terrain).

---

## Core Engines & CLI Workflows

Run commands using `uv` (automatically provides `pillow`, `numpy`, and `scipy`):

```powershell
# Quick self-test & environment check
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py selftest
```

### 1. Unique Blueprint-First Buildings (`build` & `vision`)

**Always design unique buildings from scratch** using Blueprint DSL JSON (`build` + `vision`), treating `assets/examples/` and `structure_catalog.py` strictly as proportion/palette references (or prop/bulk tools). Supports **23 roof profiles** (`gable`, `elven`, `magical`, `curved_ridge`, `gambrel`, `barn`, `hip`, `pagoda`, `spire_cone`, `half_slope`, `double_slope`, `a_frame`, `shed`, `mansard`, `wave_roof`, `parabolic_shell`, `flat_parapet`, etc.), `soffit_style`, `ridge_style`, **5 dormer styles**, `bay_window`, `garden_bed`, `conservatory`, `side_staircase`, 2-phase lighting, **water/stilt fields** (`waterline_y`, `stilt_foundation`, `stilt_deck`, `moored_boat`), and **foundation skirts** (`skirt` / `--skirt N`).

```powershell
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py build my_unique_house.json -o build_out --nbt --schem-version 3
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py build my_unique_tower.json -o build_out --skirt 4 --nbt --schem-version 3
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py vision my_unique_house.json -o build_out
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py motif search "lamp fountain"
```

`build` automatically runs `resolve_derived_block_states()`, syncs `BlockEntities`, renders `*_room_vision.png` (when `auto_interior` is not `false`), exports Sponge `.schem` with accurate `Offset` (`[0, -waterline_y, 0]` or `[0, -skirt, 0]`), optionally exports exterior-`structure_void` `.nbt` via `--nbt`, and reports `paste_anchor_y`, `schem_offset`, `interior_vision_score`, `underwater_air_count`, `seabed_blocks`, `loot_spots_count`, `block_entity_count`, and `disconnected_panes_count`.

### 2. Location / Site Masterplans (`site`)

Generate complete cohesive locations with terraced terrain, retaining walls, rivers, arch bridges, A* curved roads around buildings, hanging street arches with foliage and lanterns, central fountain plazas, market stalls, farms, cypresses, and eye-level perspective renders (`*_masterplan.png`, `*_overview.png`, `*_street_view.png`, `*_location_qa.json`).

**Supported presets**:
- `fantasy_market_town` — hillside market square town with landmark hall and street arches
- `river_village` — riverside village with meandering river and arch bridge
- `walled_town` — compact fortified medieval settlement
- `rural_hamlet` — spread-out countryside hamlet with farms and woodland
- `medieval_city` — up to `400×400` walled city with 5 districts, `castle_keep`, `cathedral`, `guildhall`, `grand_manor`, `grand_tavern`, river bridges, and `edge_blend_flat: true`
- `venice_canal_town` — Venetian canal city (`100×100…180×180`) with Grand Canal, stone quays, high arch bridges, gondolas, piazza, Doge's Palace, campanile, and cypresses
- `fishing_village` — coastal stilt harbor with wooden piers, cranes, boats, and lighthouse

**Also supports**:
- **Custom 2D ASCII plans** (wool-style grid with `R/r/P/W/B/M/G/L/H/1..9/S/T/F/.` — see `assets/examples_locations/custom_ascii_river_village.json`)
- **Explicit JSON plans** with custom plots, shapes, roles, and elevation tiers

```powershell
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py site assets/examples_locations/fantasy_market_square_town.json -o out_town --schem-version 3
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py site assets/examples_locations/venice_canal_city.json -o out_venice --schem-version 3
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py site assets/examples_locations/custom_ascii_river_village.json -o out_village --schem-version 3
```

### 3. Reference / Small-Prop Structure Catalog (`structure`)

**Use for small reusable props (`tent`, `raft`, `camp`, `ship`), proportion references, or explicit bulk `pack`/`scatter` — NOT as a shortcut for unique building requests (use `build` instead).** Contains **14 parametric structure archetypes** with automatic connected states, interior furnishing, AI Vision room cutaways (`*_room_vision.png`), and QA checks (`disconnected_panes_count == 0`, `gapped_doors_count == 0`, `interior_vision_score >= 70/75+`):

| Archetype | Category | Placement | Description |
| :--- | :--- | :--- | :--- |
| `tent` | `camp` | `land` | A-frame wool tent with bed, barrel, chest, rug, and lantern |
| `raft` | `maritime` | `water` | Log raft with unlit campfire deck, striped sail, rudder, and cargo |
| `camp` | `camp` | `land` | Field camp: 3 tents around campfire, log seats, cart, banner, hitching post |
| `ship` | `maritime` | `water` | Medieval sailing ship with 2 masts, sails, diagonal shrouds, stern cabin, and hold |
| `fishing_hut` | `maritime` | `water` | Stilt fishing hut over pure water (`y=0..4`, zero seabed), pier, net rack, tethered boat |
| `outpost` | `military` | `land` | Palisade outpost with gate, watchtower, tent, campfire, and banners |
| `watchtower` | `military` | `land` | Deepslate & spruce tower with armory, guardroom, beacon top, and full stairs |
| `warehouse` | `civic` | `land` | Port/town warehouse with wide doors, hoist crane, upper loft, and cargo stacks |
| `church` | `civic` | `land` | Cross-plan church with belltower, stained glass, pews, altar, and organ |
| `manor` | `residential` | `land` | Standalone grand manor compiled via `ArchitectCompiler` with fenced courtyard & fountain |
| `castle` | `military` | `land` | Walled castle with 4 corner towers, portcullis gate, courtyard well/forge, and 3-floor keep |
| `palace` | `civic` | `land` | Symmetrical quartz/calcite palace with colonnade, ponds, dome, throne hall, and library |
| `citadel` | `military` | `land` | Monumental deepslate/blackstone citadel with throne hall, war council, and arcane sanctum |
| `khrushchyovka` | `modern` | `land` | 5-story Soviet apartment block: 2 stairwells, balconies, roof vents, 20 furnished apartments |

```powershell
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py structure list
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py structure fishing_hut -o out_single --schem-version 3
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py structure watchtower -o out_single --biome desert --ruined 0.25 --skirt 4 --nbt --schem-version 3
```

Every `*_meta.json` includes universal worldgen metadata (`paste_anchor_y`, `placement`, `poi_tier`, `biome_tags`, `ruined`, `skirt`, and auto-extracted `loot_spots` for chests/barrels). Passing `--nbt` also exports a vanilla structure template `.nbt` using 3D BFS exterior `minecraft:structure_void` so surrounding terrain isn't overwritten while interior room air stays `minecraft:air`.

### 4. Balanced Asset Pool (`pack`)

Generate a balanced pool of `micro` (~40%), `medium` (~40%), and `major` (~20%) structure assets with optional biome skinning, ruin ratio, foundation skirts, and `.nbt` templates (`assets/<id>.schem`, `assets/<id>.nbt`, `assets/<id>_meta.json`, and `pack_manifest.json`).

```powershell
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py pack -o out_pack --count 12 --seed 42 --biome default --ruined-ratio 0.25 --skirt 4 --nbt --schem-version 3
```

### 5. Region Scattering (`scatter`)

Scatter any mix of catalog structures across `flat`, `rolling`, or `coastal` terrain (`edge_blend_flat: true`) with AABB collision checking, automatic water placement for `ship`/`raft`/`fishing_hut`, light connecting paths, and export of **both** individual `structures/*.schem` assets and a combined region `.schem` + `*_scatter_map.png` + `*_overview.png` + `*_manifest.json`.

```powershell
uv run --with pillow --with numpy --with scipy python scripts/mc_architect.py scatter assets/examples_locations/world_scatter_showcase.json -o out_scatter --schem-version 3
```

---

## Installation as an Agent Skill

Copy or clone this repository into your Antigravity skills directory:

- **Global** (available in all conversations):
  `~/.gemini/config/skills/minecraft-architect` (Windows: `%USERPROFILE%\.gemini\config\skills\minecraft-architect`)
- **Workspace-scoped**:
  `<project>/.agents/skills/minecraft-architect`

Requirements:
- Python 3.10+ (or `uv` to run ephemerally with `--with pillow --with numpy --with scipy`)
- Dependencies: `pillow`, `numpy`, `scipy`

---

## Repository Layout

```text
minecraft-architect/
├── SKILL.md                         # Agent skill entrypoint, rules & quality gates
├── README.md
├── scripts/
│   ├── mc_architect.py              # Core Blueprint DSL compiler, roofs, lighting, CLI & exporters
│   ├── site_architect.py            # Location masterplan engine, cities (400×400), Venice & fishing villages
│   ├── structure_catalog.py         # 14-archetype structure catalog, underwater fill & scatter engine
│   ├── v14_architecture_engine.py   # Shaped volumes, dormers, bay windows, smart interiors & trees
│   ├── v15_vision_engine.py         # AI Vision 3D room cutaways & interior critique scoring
│   ├── v5_extensions.py             # Derived block states, survival QA & SpongeV3 exporter
│   ├── v12_pro_suite.py             # Doctor, static analysis & linting utilities
│   ├── atmosphere_engine.py         # Geological terrain & atmosphere helpers
│   ├── anvil_exporter.py            # Anvil region (.mca) export helpers
│   ├── world_architect.py           # Large-scale terrain/POI generator
│   ├── war_ruins_world.py           # War-ruins world generator
│   ├── dataset_hub.py               # Motif/reference dataset utilities
│   └── mcp_server.py                # MCP server wrapper
├── references/
│   ├── location-planning-playbook.md
│   ├── structure-catalog-guide.md
│   ├── blueprint-schema.json
│   ├── pro-building-playbooks.md
│   ├── multi-volume-and-repair-cookbook.md
│   ├── color-theory-and-microdetails.md
│   ├── atmosphere-and-worldcraft.md
│   ├── ecosystem-and-mcp-guide.md
│   └── rust-mcp-architecture.md
└── assets/
    ├── examples/                    # 18 single/multi-volume style gold blueprints
    ├── examples_multivolume/        # 9 4-volume complexes across styles
    ├── examples_locations/          # Location, ASCII, Venice & scatter specs
    ├── moodboards/                  # 9 visual reference contact sheets
    ├── references_raw/              # 102 reference photos
    └── motif_library.json           # 29-motif searchable prop library
```

## License

MIT / Personal Project — feel free to use and adapt for Minecraft building and agent workflows.
