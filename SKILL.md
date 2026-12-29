---
name: minecraft-architect
description: Pro-builder Minecraft architecture, interior AI Vision, terraforming, bridges, statues, custom trees, fantasy & expressionist roofs, style-isolated sci-fi/cyberpunk rooms, balconies, and playable 1.21+ world engine (v23). Bundled with 30 QA-verified multi-style & 4-volume JSON blueprints (`assets/examples/`, `assets/examples_multivolume/`), 9 visual moodboards + 102 full-res reference photos (`assets/moodboards/`, `assets/references_raw/`), distilled masterclass playbooks from 7 pro-builder guides (`references/pro-building-playbooks.md`, `references/multi-volume-and-repair-cookbook.md`), 5-layer roofs (`elven`, `magical`, `curved_ridge`, `barn`, `wave_roof`, `dormer`), procedural `custom_tree`, lush/formal `balcony`, strict sci-fi/fantasy interior isolation, AI Vision cutaways (`vision`), 29-motif library + `motif search`, static QA, 3D HTML5 previews, CraftScript, MCP tools, and 1.21.1+ worlds.
---
# minecraft-architect (v23 — Pro-Builder Skill with 30 Blueprints, 7 Video Playbooks, 9 Moodboards, 102 Visual Refs & Self-Repair)

Agent-native Minecraft worldcraft, architecture, terraforming, interior vision, bridges, statues, custom flora, datapack, and MCP engine built to run directly with any frontier multimodal LLM. **Atmosphere, architectural craft, and walkable, lived-in interiors are the primary quality gates**: fantasy/medieval builds keep warm craft with zero regressions, while cyberpunk/modern/expressionist builds get dedicated dark-tech palettes, curved shells, neon details, and sci-fi interiors with zero rustic wood/barrel leaks.

## RULE #1 — ALWAYS DESIGN UNIQUE BUILDINGS (Blueprint DSL `build` + `vision`)

- For **ANY** request to build a building or POI (fishing hut, watchtower, manor, tavern, church, fort, khrushchyovka, BR POI, etc.), the agent **MUST** design a **unique Blueprint DSL JSON from scratch** (custom non-diagonal compound `volumes`, story count, roof profile, dormers, bay windows/piers, palette, and `details[]`) and compile it via `mc_architect.py build` + `vision`!
- **FORBIDDEN**: Simply running `mc_architect.py structure <archetype>` as the final deliverable for a unique building request. `structure_catalog.py` and `assets/examples/` are **proportion/palette references** and tools ONLY for **small reusable props** (`tent`, `raft`, `camp`, `ship`) or when the user explicitly requests a bulk `pack` or `scatter` run.

## RULE #2 — MANDATORY LIVED-IN INTERIORS & PLAYABILITY

- Every enclosed building **MUST** set `auto_interior: true`, include rich lived-in interior furnishing (**AI Vision >= 80/100**), guarantee **100% walkability** across all rooms and floors (open central clearance for movement/PvP, furniture along walls, stairs with inverted opposite underside soffit stairs), and provide **>= 2 exits** for medium/large gameplay buildings.

### Material Logic Checklist (Логика материалов)

- **Vertical Zoning**: Foundation / pilings (heavy stone `cobbled_deepslate`/`deepslate_bricks`, or dark logs `dark_oak_log`/`stripped_spruce_log` in water) → Walls (clear contrast vs. frame: **`W/F >= 0.35`** — e.g. `spruce_planks`/`stripped_oak_log` or `calcite`/`diorite`/`smooth_quartz` against `dark_oak_log`) → Roof (**ONE material family per house**; NO `dark_prismarine` on timber/village houses! Compatible pairs: `deepslate_tiles ↔ cobbled_deepslate/deepslate_bricks`, `spruce ↔ dark_oak`, `oxidized_cut_copper ↔ weathered_cut_copper`, `bricks ↔ granite/mud_bricks`, `stone_bricks ↔ cobblestone/andesite`).
- **Walkable Perimeter Interiors**: Place ALL 3D furniture strictly **along perimeter walls** (1–2 blocks from walls) + flat bordered carpets (`*_carpet` with hidden `ochre_froglight`) in the center; keep a **central walkway `>= 2` blocks wide** always clear (internal partitions only in halls `>= 14×12`; towers with `spiral_stairs` keep a 100% clear circular ring with wall decor only at `y + 3`).

## Standard Agent Loop (Visual Grounding + Playbooks + Self-Repair)

1. **Ground in visual references, playbooks & a matching JSON blueprint**:
   - Open 1 relevant contact sheet in `assets/moodboards/` (`moodboard_exterior_1/2.jpg`, `moodboard_interior_1/2.jpg`, `moodboard_details.jpg`, `moodboard_screenshots_1/2/3.jpg`) — or inspect full-res originals in `assets/references_raw/` when available.
   - Consult `references/pro-building-playbooks.md` when sculpting **terraforming/cliffs/rivers**, **historical room zoning & micro-decor**, **5-scale bridges**, or **organic statues**.
   - Consult `references/multi-volume-and-repair-cookbook.md` and read 1 closest blueprint from `assets/examples/` (1–3 volumes) or `assets/examples_multivolume/` (9 QA-verified 4-volume complexes across all styles) **strictly as proportion/palette reference**.
2. **Draft a unique multi-volume Blueprint DSL JSON**: Combine 2–4 intersecting/adjacent orthogonal volumes with staggered roof heights, run `python3 scripts/mc_architect.py motif search "<keywords>"` for props, and strictly isolate styles. For water/stilt builds, use `"waterline_y": 4`, `"stilt_foundation": true`, `"kind": "stilt_deck"`, and `"kind": "moored_boat"`; for elevated/terrain-pasted land builds, use `"skirt": 4` (or CLI `--skirt 4`).
3. **Compile, visually inspect, and self-repair**: Run `build` (with `--nbt` when exporting vanilla `structure_void` `.nbt`, and `--skirt N` for land foundation skirts) and inspect both `*_overview.png` and `*_room_vision.png`; apply instant fixes from `references/multi-volume-and-repair-cookbook.md` until `QA: PASS`, `disconnected_panes_count == 0`, `underwater_air_count == 0` (water builds), and furnished rooms score **≥80/100**.

### Water, Stilt, Skirt & Build Export Extensions (Blueprint DSL)

- **Top-level fields**:
  - `"waterline_y": int` (e.g. `4`) + `"stilt_foundation": true` — shifts the build so the ground-floor volume (`min_vol_oy`) sits strictly at `waterline_y + 1`, strips submerged foundation aprons/seabed blocks, drives **wooden pilings** (`dark_oak_log` corners + `stripped_spruce_log` every 3 blocks) down to `y = 0` under all volumes, `stilt_deck`, and `porch`, fills **all air at `y = 0..waterline_y` (`pad = 2`)** with pure `minecraft:water[level=0]` (`underwater_air_count == 0`, `seabed_blocks == 0`), and sets `paste_anchor_y = waterline_y` with Sponge `.schem` `Offset = [0, -waterline_y, 0]`.
  - `"skirt": int` (e.g. `4`, or CLI `--skirt 4` on `build`) — non-water builds only: shifts the grid upward so `min_y == 0` with a solid stone/deepslate underground foundation skirt underneath, sets `paste_anchor_y = skirt`, and writes `Offset = [0, -skirt, 0]`.
- **Maritime `details[]` kinds**:
  - `{"kind": "stilt_deck", "pos": [x, y, z], "width": 8, "depth": 5, "railing": true, "lanterns": true}` — wooden pier/deck adjacent to the house with pilings down to `y = 0` (in water mode), auto-open wall-adjacent edges, outer railings, and lantern mooring posts.
  - `{"kind": "moored_boat", "pos": [x, y, z], "facing": "north"|"south"|"east"|"west"}` — fishing skiff placed directly on water (`y = waterline_y` in water mode) with pointed bow/stern stairs, barrel (`BlockEntity`), and stern lantern post.
- **`build` CLI flags & telemetry**: `--nbt` exports `<slug>.nbt` with 3D BFS exterior `minecraft:structure_void`, `--skirt <N>` overrides blueprint `skirt`, `resolve_derived_block_states()` is guaranteed (0 disconnected panes / 0 unpaired double doors), `*_room_vision.png` renders automatically (when `auto_interior` is not `false`), `BlockEntities` are auto-synced, and JSON output reports `paste_anchor_y`, `schem_offset`, `interior_vision_score`, `underwater_air_count`, `seabed_blocks`, `loot_spots_count`, `block_entity_count`, and `disconnected_panes_count`.

## Bundled Knowledge, Visual References & 30 QA-Verified Blueprints

- **Pro-Builder Playbooks (`references/`)**:
  - `pro-building-playbooks.md` — distilled rules, palettes, proportions & timestamps from 7 masterclass videos (Shoeler & Onuma terraforming/landforms, Onuma historical floor zoning, Uncle Cublay interior ergonomics/hidden lighting/micro-decor, Miha1ych & Kaizen87 composition, miracleee 5-scale bridges, knighty 5-phase statues).
  - `multi-volume-and-repair-cookbook.md` — 5 multi-volume silhouette archetypes, 10-style isolation matrix, and instant `AUDIT`/`SURVIVAL_QA`/`VISION`/`MA0920` repair lookup table.
  - `blueprint-schema.json`, `color-theory-and-microdetails.md`, `atmosphere-and-worldcraft.md`, `ecosystem-and-mcp-guide.md`, `rust-mcp-architecture.md`.
- **9 Labeled Moodboards (`assets/moodboards/`) & 102 Originals (`assets/references_raw/`)**: exterior, interior, details, and screenshot references.
- **30 QA-Verified Reference Blueprints**:
  - *Starter Trio (`assets/`)*: `example-overgrown-manor.json`, `example-japanese-pagoda.json`, `example-hightech-observatory.json`.
  - *18 Hand-Crafted Style Golds (`assets/examples/`)*: 6 Fantasy/Medieval (`witch_cottage`, `alpine_timber_tavern`, `elven_woodland_manor`, `lakeside_wizard_tower`, `hillside_alchemist_villa`, `medieval_bakery_guildhall`), 6 Cyberpunk/Expressionist/Modern (`neotokyo_cyber_clinic`, `cantilevered_art_pavilion`, `brutalist_lakeside_villa`, `cyberpunk_server_spire`, `synthwave_observatory`, `wave_roof_gallery`), 6 World Styles (`jp_cherry_tea_house`, `jp_pagoda_temple`, `nordic_fjord_longhouse`, `nordic_timber_watchtower`, `sp_brass_observatory`, `sp_clockwork_workshop`).
  - *9 Verified 4-Volume Complexes (`assets/examples_multivolume/`)*: 1 complex per style (`cyberpunk`, `expressionist`, `fantasy`, `japanese`, `medieval`, `modern`, `nordic`, `steampunk`, `tudor`).

## Mandatory 7 Pillars of Craft, Vision & Zero-Defect Builds

1. **Fantasy & Expressionist Roofs, Weathering & Dormers (`mc_architect.py` + `v14_architecture_engine.py`)**:
   - **Fantasy/Medieval**: `gable`, `half_slope`, `double_slope`, `a_frame`, `shed`, `mansard`, `elven`, `magical` (auto-tapers on octagonal/circular towers), `curved_ridge`, `barn`/`gambrel`, `hip`, `pagoda`, `spire_cone` with eave soffit trim (`soffit_style`), `ridge_style`, and **5 pitched `dormer` styles** (`dormer_style`).
   - **3D FBM Material Weathering & 60-30-10 Dark-Roof Invariant**: Coherent 3D FBM gradients and vertical drip/streaking across walls, plinths, and roofs paired with strict dark-roof value contrast (60% calm primary walls / 30% rich dark framing & roof / 10% warm accents).
   - **Cyberpunk/Expressionist/Modern**: `wave_roof` / `parabolic_shell` (watertight S-wave/arch) and `flat_parapet`.
   - **Pro Exterior Details**: `garden_bed`, `conservatory`, `side_staircase`, sculpted chimneys (`capped`, `flue`), `footprint` compound overrides.
2. **Strict Style Isolation**: Fantasy/medieval/nordic/japanese/steampunk stay warm timber/stone; `cyberpunk`/`expressionist`/`scifi`/`modern` use dark-tech palettes, `cyber_lab`/`server_room`/`neon_lounge`, `neon_strip`, and `holo_billboard` with zero barrels/campfires/rustic wood.
3. **Procedural Custom Trees, 29-Motif Search & External Motifs**: 2–4 `custom_tree`s (`oak`, `spruce`, `willow`, `cherry`, `autumn`), `motif search "<keywords>"`, and `external_motif`.
4. **AI Vision 3D Room Cutaways (`v15_vision_engine.py`)**: Always inspect `*_overview.png` + `*_room_vision.png` and refine until furnished rooms hit **≥80/100**.
5. **Full-Height Tower Stairs, Collision-Free Routing & Solid Underside Soffits**: Omit `height` on `spiral_stairs` in tall towers (`h >= 10`) for full-height auto-climb; keep `porch` 3-block clearance. `_ensure_vertical_staircases()` scores candidate straight/L-shaped runs for minimum collisions against existing fireplaces, chimneys, `glass_pane` windows, doors, furnaces, and bookshelves, and both `_ensure_vertical_staircases()` and `interior_stairs` fill solid underside soffits with inverted opposite stairs (`half=top, facing=opposite`) beneath every overhanging tread (`step_idx >= 1`).
6. **Balconies, Arch Bridges & Solid Hillsides**: `balcony` (`lush` | `formal`), gap-free arch `bridge`, and solid `hillside_terrace`.
7. **2-Phase Lighting, Room Partitions & 1.21.1+ Playable Export (`DataVersion 3955`)**: Interior room partitions with 2-phase lighting (structural functional light fixtures + ambient hidden floor glow under bordered `lay_lit_carpet()` rugs); export `.schem` (Sponge v3/v2), `.litematic`, `.nbt`, `.mcfunction`, CraftScript (`.js`), 3D HTML5 preview, and `region/r.*.*.mca` worlds.

## Mandatory Asset Placement, Water & Polish Rules (Non-Negotiable)

1. **Clean single asset for pasting onto flat terrain**: Outer perimeter edges MUST converge to one flat height (`edge_blend_flat: true` / unified `base_y`) with a dry seam (`edge_max_delta == 0`, `edge_flat_ok: true`).
2. **Uneven surface / elevated asset**: Always add a **2–3 layer stepped plinth pedestal** beneath the main floor (`foundation_height >= 2`, slab/stair base apron clear of doors) so the structure reads as naturally grounded rather than a flat box.
3. **Clean water asset (`fishing_hut` & maritime builds)**: Fill **ALL air from `y = 0` to `waterline_y` (inclusive) with pure `minecraft:water[level=0]`** (`underwater_air_count == 0` — zero air pockets underwater) and keep **`seabed_blocks == 0`** (zero dirt/sand/stone/gravel seabed below pilings or hulls).
4. **No chimneys piercing balconies**: `chimney` / `fireplace` / `sculpted_chimney` MUST NEVER share the same wall or sit within 2 blocks horizontally (X/Z) of `balcony` / `porch` / `bay_window` — `ArchitectCompiler` and `site_architect` auto-relocate conflicting chimneys to the opposite or a free side wall.
5. **Spotty FBM grass & tall grass on open turf**: Open `grass_block` / `moss_block` cells outside roads, plazas, doorways, foundations, and bridges receive organic clustered FBM scatter (~20–28% coverage) of `short_grass`, `fern`, 2-block `tall_grass` (only when 2 blocks of air exist above), and rare `poppy`/`dandelion`/`cornflower` — never solid bone-meal spam.

## Location / Site Masterplan (`site`)

Multi-building **fantasy-medieval** locations (hamlets, crossroads inns, guild courtyards, fortified manors, harbor wards) are compiled through the `site` masterplan workflow, documented in `references/location-planning-playbook.md` with starter layouts in `assets/examples_locations/`.

- **3 supported input modes**:
  1. **Preset** — generate from a named fantasy-medieval settlement template.
  2. **User 2D ASCII plan** — translate a top-down grid sketch (roads, plaza, lots, river, wall) directly into Site JSON.
  3. **Site JSON** — author or edit explicit lots, building footprints, paths, bridges, props, and biome directly.
  - **Snowy / winter / frost locations**: Always explicitly set `"biome": "snowy"` in the Site JSON (also accepts `"winter"`, `"frost"`, `"frozen_river"`, `"snowy_taiga"`). Snowy sites automatically apply `snow_block` + `snow[layers=1..3]` ground drifts and roof/spruce caps (clear of roads, doors, and grand entrance stairs), frozen `ice`/`packed_ice` river margins, spruce-only trees, cold cobblestone/andesite/packed_ice roads, and zero summer wildflowers/vines.
  - **Door integrity, grand stairs & road clearance**: Double doors (`hinge=left`/`right`, `half=lower`/`upper`) are strictly protected (`broken_double_doors == 0`), elevated building entrances automatically receive a clean 3-wide stone landing & `stone_brick_stairs` down to road level, and real ground/plinth/pillar footprints carry a `±1` routing buffer (clear of door approaches) so `building_road_overlaps == 0`.
  - **Zeeno house variety**: `_build_compound_blueprint()` deterministically varies story count (1-story cottages, asymmetric 2-story houses, tall 2.5-story townhouses), per-story & wing heights, `dormer_style`, `soffit_style`, `ridge_style`, chimney footprint/cap/flue, and accents (`bay_window`, `conservatory`, `porch`, `awning`, `side_staircase`, `garden_bed`).
- **Natural Terraforming, Sedimentary Cliffs, Rivers & Feathered Forests (`site_architect.py`)**:
  - **FBM Ground Clusters**: Coherent 3–6 block patches (`grass_block`, `moss_block`, `coarse_dirt`, `podzol`) with live slope classification (`is_slope=(max_drop >= 1)`) and zero random field hay bales.
  - **Dual-Mode Cliffs (Urban vs. Natural)**: Crisp masonry retaining walls (`terraced_wall`) strictly around elevated landmarks/plazas; natural cliffs use wavy sedimentary strata (`tuff`, `cobbled_deepslate`, `andesite`, `stone`), concavity AO/sun shading (`basalt` crevices, sunlit `andesite`/`moss_block` rims), and `andesite_slab`/`andesite_wall` edge smoothing clear of roads/doors.
  - **River Physics & Shoreline Gradient**: FBM riverbed (`mud`, `coarse_dirt`, `gravel`, `sand`), emergent river stones + whitewater foam at narrowings, dist 1–2 bank moisture gradient (`mud`/`coarse_dirt`/`gravel`/`sand` -> `rooted_dirt`/`moss_block` + lush ferns), and `green_stained_glass_pane` + `brown_candle` cattails.
  - **3-Scale Boulders, Feathered Woodland Edge & Foundation Berms**: `_stamp_boulder_cluster()` (`big`/`medium`/`small` + `stone_button` pebbles), 3-tier outer-to-inner trees (`big` -> `medium` -> `small`) feathered with low shrub mounds, and `_blend_terrain_berm()` earth/stone batters softening building skirts on slopes.
- **Strict ban on diagonal houses**: Never rotate or angle buildings diagonally across the voxel grid. Achieve organic medieval variety strictly with **compound orthogonal footprints**: `L_shape`, `T_shape`, `cross`, `U_courtyard`, `stepped_trapezoid`, `twin_annex`, and `tower_wing` (plus grand archetypes).
- **Harmonious Medieval Palettes & Clean Facades**: Default medieval palette pairs **spruce + dark oak + deepslate** (`spruce_planks`, `stripped_spruce_log`, `dark_oak_log/planks`, `deepslate_bricks`, `cobbled_deepslate`, `deepslate_tiles`, `tuff`) with crisp upper plaster (`calcite`, `smooth_quartz`, `diorite`) — no pink `white_terracotta` + yellow `birch_planks` clashes. Accent/hero palettes use color-theory pairings (oxidized copper + deepslate for cathedrals/civic halls, dark brick/granite + dark oak for guildhalls/taverns, mossy tuff/deepslate + spruce for forges/alchemists). Stacked upper floors align cleanly (`jetty: false`, `beam_buttons: false`, no floating columns, balconies never placed directly above front doors).
- **Grand Medieval Archetypes (`scale: "grand" | "monument"` or `archetype` / `role`)**: `castle_keep` / `citadel` (~24×24, 3 floors + 4 corner bastions + gatehouse barbican), `cathedral` (~18×26 cross, soaring nave + bell tower + `rose_window` + `flying_buttress`), `guildhall` (~22×15, 3 stepped floors + side wing + dormers + 2 chimneys + offset balcony), `grand_manor` (~22×16, L-estate + octagonal stair tower + `conservatory` + `bay_window` + `garden_bed`), `grand_tavern` (~18×14, U-courtyard inn + awning + courtyard barrels + rear `side_staircase`).
- **Full-Scale `medieval_city` Preset (up to 400×400) with `edge_blend_flat: true`**: Scales from `200×200` to `420×420` (default `400×400`). Smoothstep-blends the outer perimeter (16–24 blocks) cleanly to `base_y` (`y=4`, dry seam, `edge_flat_ok: true`) for gap-free pasting on flat terrain while preserving rich internal local relief (citadel/cathedral hill `+10..+15`, rolling `+2..+6` hills, internal winding river with 2–3 arched stone bridges). Includes an organic non-square fortress wall with perimeter bastion towers + 4 portcullis gatehouses, 5 districts (Upper City, Market Square with 8 stalls & arches, Noble Quarter + park, Craftsman/River Quarter, Outskirts mill/farms/cottages), and 26–38+ varied buildings with vectorized Sponge v3 `.schem` export and fast downsampled isometric overviews.
- **Water Settlement Presets (`venice_canal_town` & `fishing_village`, `100×100…180×180`, default `128×128`)**: Both build a living water basin (`water_y=6`, FBM seabed `y=2..4` of `sand`/`gravel`/`mud`/`prismarine`, `kelp`/`seagrass`, underwater `sea_pickle`), high-arched boat-passable bridges, moored boats/gondolas (`canal_boats`), mooring posts, lush embankment greenery (`vine` & overhanging `azalea_leaves` + `cave_vines[berries=true]` glow berries draped toward the water), flowering bush clusters (`moss_block`, `rose_bush`, `peony`, `lilac`, `poppy`, `cornflower`), and slender Mediterranean cypress trees (`_stamp_cypress_tree`, `8–16` across Venice islands/courtyards + urban accents), with `edge_blend_flat: false` by default. **`venice_canal_town`** carves a sinuous Grand Canal (10–14 wide) + 2 side canals dividing 6 stone quay islands (`pad_y=8`, submerged `mossy_stone_bricks`/`deepslate_bricks` plinth, landing steps, parapets & flower planters), warm Venetian palettes (`venice_ochre_terracotta`, `venice_coral_plaster`, `venice_ivory_copper`, `venice_amber_brick`), Piazza with fountain & stalls, Doge's Palace, towering oxidized-copper **Campanile** belltower, 7 arched bridges (incl. Rialto), and gondolas (starter: `assets/examples_locations/venice_canal_city.json`). **`fishing_village`** carves a coastal cove with rocky headland **Lighthouse**, timber **stilt piers & over-water houses** (`stripped_spruce_log`/`dark_oak_log` pilings down to seabed), arched wooden bridges, dock cranes with suspended cargo barrels, drying nets, fish market stalls, and wooden fishing boats.
- **Honest QA Gates (`*_location_qa.json`)**: `diagonal_violations == 0`, `building_collisions == 0`, `floating_buildings == 0`, `indoor_rooms_reachable_pct == 100.0`, `upper_floors_reachable_pct == 100.0`, `sky_stairs_count == 0`, and `edge_flat_ok == true` (when `edge_blend_flat` is enabled).
- **Minecraft 26.3 `.schem` with `BlockEntities`**: Exports Sponge Schematic v3 (`--schem-version 3`, default) and v2 preserving `BlockEntities` (chests, signs, barrels, furnaces, lecterns, etc.) across normalization, rotation/flip, `.schem`, `.litematic`, and `.nbt`.

## Structure Catalog, Asset Packs & World Scatter Engine (`structure` / `pack` / `scatter`)

Beyond individual houses and full `site` towns, `scripts/structure_catalog.py` provides **14 parametric, strictly orthogonal, walkable archetypes**, universal worldgen/biome/ruin post-processors, a balanced **asset pack generator (`pack`)**, and a collision-free **world scatter engine (`scatter`)** (detailed in `references/structure-catalog-guide.md`, showcase spec in `assets/examples_locations/world_scatter_showcase.json`).

| Archetype | Category | Placement | Highlights |
| :--- | :--- | :--- | :--- |
| `tent` | `camp` | `land` | Wool A-frame tent, spruce poles, bed, barrel, chest, lantern |
| `raft` | `maritime` | `water` | Log + unlit campfire raft, mast & striped sail, rudder, cargo |
| `camp` | `camp` | `land` | 3 tents around campfire & benches, cart, weapon rack, banner |
| `ship` | `maritime` | `water` | Curved medieval cog hull, stern cabin, 2 masts, sails, crow's nest, bowsprit |
| `outpost` | `military` | `land` | Spruce palisade, gatehouse, watchtower, tent, banners |
| `watchtower` | `military` | `land` | Deepslate/spruce tower, arrow slits, full ladder, battlements, spire |
| `warehouse` | `civic` | `land` | Wide double doors, loft, protruding crane & hanging barrel, cargo |
| `church` | `civic` | `land` | Cruciform nave, belfry with `bell`, stained glass, pews, altar |
| `manor` | `residential` | `land` | Compiled `grand_manor` via `ArchitectCompiler` + walled garden & fountain |
| `castle` | `military` | `land` | Curtain wall, 4 corner towers, portcullis gatehouse, central keep |
| `palace` | `civic` | `land` | Symmetrical `smooth_quartz`/`calcite` colonnade, wings, dome, throne room |
| `citadel` | `military` | `land` | Tiered deepslate/blackstone bastion, buttresses, spires, throne hall |
| `khrushchyovka` | `modern` | `land` | 5-story Soviet panelka, 2 entrances & canopies, stairwell windows, balconies, roof penthouses/vents/antennas, walkable stairs, 20 furnished Soviet apartments |
| `fishing_hut` | `maritime` | `water` | Stilt fishing hut (`18×16×18`) over **pure `minecraft:water[level=0]` from `y=0..4` (`underwater_air_count == 0`, zero seabed/ground)** ready to paste straight into rivers/lakes, wooden pier, net-drying rack, moored skiff boat, steep spruce roof with dormer & smoking chimney, dense fisherman interior (AI Vision ≥80/100) |

> **Reference / Props / Bulk Only (`structure` / `pack` / `scatter`)**: Per **RULE #1**, NEVER use `structure <archetype>` as the final output for a unique building request — design a custom Blueprint DSL JSON and compile via `build` instead. Use `structure_catalog.py` only for small reusable props (`tent`, `raft`, `camp`, `ship`), proportion reference, or explicit bulk `pack` / `scatter` jobs. Every `structure` and `pack` export runs `v5_extensions.resolve_derived_block_states(grid)` (connecting all `glass_pane`, `*_stained_glass_pane`, `iron_bars`, `*_fence`, `*_wall`, and pairing double `*_door` hinges), checks `disconnected_panes_count == 0` and `gapped_doors_count == 0`, enforces strict `1×1` ladder hatches on `watchtower` (`extra_floor_holes == 0`, `reachability_ok == True`), and evaluates furnished interiors via `v15_vision_engine` (`<archetype>_room_vision.png` on single exports). Every `*_meta.json` always includes universal worldgen fields: `paste_anchor_y`, `placement`, `poi_tier` (`micro`/`medium`/`major`), `biome_tags`, `ruined`, `skirt`, and auto-extracted `loot_spots` (`chest`/`barrel` coordinates, tier, and zone — no hardcoded game loot).

- **Universal Structure Flags (`structure`)**: `--biome default|desert|taiga|swamp|snowy` (property-preserving wood/stone/foliage skins + open-sky `snow[layers=1..2]` caps clear of doorways), `--ruined 0.0..0.45` (cracked/mossy aging, safe upper edge breaches, rare vines, corner cobwebs, and base rubble without breaking doors/jambs/ladders/storage/panes/water), `--skirt N` (solid stone/deepslate foundation skirt under land footprints with `paste_anchor_y = N`), and `--nbt` (exports `<id>.nbt` with 3D BFS exterior `minecraft:structure_void` while keeping interior room air as `minecraft:air`).
- **Balanced Asset Pool (`pack`)**: Generates `count` diverse structures (`micro` ~40%, `medium` ~40%, `major` ~20%) with configurable `--biome`, `--ruined-ratio`, `--skirt`, and `--nbt` into `<out_dir>/assets/<id>.{schem,nbt,_meta.json}` plus `<out_dir>/pack_manifest.json`.
- **World Scatter (`scatter`)**: Generates `flat`, `rolling`, or `coastal` terrain with `edge_blend_flat: true`, seats `raft`/`ship`/`fishing_hut` strictly at `water_y` and land structures with solid foundation skirts, guarantees `collisions == 0`, resolves derived block states before export, and exports individual `structures/<id>.schem` assets plus combined `.schem` (Sponge v3), `*_scatter_map.png`, `*_overview.png`, and `*_manifest.json`.

## Core Workflows

```bash
python3 scripts/mc_architect.py doctor && python3 scripts/mc_architect.py selftest
python3 scripts/mc_architect.py build blueprint.json -o build_out --nbt --schem-version 3
python3 scripts/mc_architect.py build blueprint.json -o build_out --skirt 4 --nbt --schem-version 3
python3 scripts/mc_architect.py site site_plan.json -o site_out --schem-version 3
python3 scripts/mc_architect.py structure list
python3 scripts/mc_architect.py structure camp -o prop_out --biome desert --ruined 0.25 --skirt 2 --nbt --schem-version 3
python3 scripts/mc_architect.py pack -o pack_out --count 12 --biome default --ruined-ratio 0.25 --skirt 4 --nbt --schem-version 3
python3 scripts/mc_architect.py scatter assets/examples_locations/world_scatter_showcase.json -o scatter_out --schem-version 3
python3 scripts/mc_architect.py vision blueprint.json -o build_out
python3 scripts/mc_architect.py motif search "lamp fountain"
python3 scripts/mc_architect.py analyze blueprint.json
```
