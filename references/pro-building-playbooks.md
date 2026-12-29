# Pro-Builder Video Playbooks (Distilled Reference Guide for Agents)

Distilled architectural techniques, block palettes, proportions, and checklists extracted from 7 masterclass tutorials on terraforming, landforms, interiors, bridges, and statues.

---

## 1. Terraforming & Landforms (Shoeler `OdjCUJ1fyQA` + Onuma `2piwvVdQ68M`)

### 5-Step Terraforming Pipeline
1. **Define explicit biome rules before placing blocks** (`03:40–05:40`): e.g., never expose raw dirt sides on grass slopes (cover with `moss_block`), keep cliff materials distinct from building walls (if the house is stone, make the cliff `diorite`/`deepslate`/`tuff` so the building does not blend in).
2. **Build first, terraform around** (`24:20`): adjusting 1 block on terrain is invisible; adjusting 1 block on a building breaks symmetry. Never leave a dead-flat base pad surrounded by torch spam (`22:15`).
3. **Shaping — Smoothing & Tapering** (`11:40–24:10`):
   - **Rivers**: always curve in smooth S-bends (straight water = artificial canal); use a **U-shaped riverbed** tapered in steps (`3 → 2 → 1 → 2 → 3`), never square/triangular trenches or overhangs. Keep surrounding banks strictly higher than water level, taper river islands/deltas at both ends, and give every river a logical **source** (glacier/snowmelt, spring, or lake; use waterfalls for elevation drops).
   - **Cliffs & Erosion** (`14:00–19:40`): harder rock (`stone`, `basalt`, `deepslate`) = sharper/steeper; softer rock (`sandstone`, `terracotta`) or water/wind-worn cliffs = smoother. Smooth steep faces using `andesite_wall` / `stone_slab` as vertical half-steps. Optional grassy overhang: irregular vertical dirt/moss pillars hanging down, topped with ferns/grass.
   - **Onuma's 2 Landform Primitives** (`2piwvVdQ68M`, `00:40–01:50`):
     - *Rocky structures (Matryoshka principle)*: blocky base with gently rounded tops; each lower tier shrinks into single blocks → stairs → slabs until dissolving into ground. Avoid jagged high-frequency noise.
     - *Earthen slopes (Concave flower principle)*: corners step back while the center pushes forward, creating natural convex/concave volume; connect zones with winding S-paths.
   - **Hills & Mountains**: keep hills subtle (not steep piles); mountains = intersecting tapered cliffs meeting at tall narrow peaks.
4. **Texturing — Sedimentary & Lighting-Based Shading** (`26:20–41:50`):
   - **Riverbeds & Shores**: fast current = `stone`, `gravel`, coral, `andesite_wall` protruding from water; slow current = `mud`, `soul_soil`, `soul_sand`, `coarse_dirt` near water → `rooted_dirt` further back; sandy shore = `stripped_oak_log` / `stripped_birch_log` → `sand` + slabs (red sand = `orange_terracotta` + `stripped_acacia_log`); marshy shore = `mud` + `podzol` + `grass_block` + cattails (`green_stained_glass_pane` + `brown_candle`).
   - **Rapids & Waterfall Splash** (`31:20–33:15`): transition water into `white_stained_glass` at core → unconnected `white_stained_glass_pane` outward → `white_candle` at the outer spray edge.
   - **Cliff Texturing**: either **sedimentary strata** (horizontal color bands broken up with diagonal gaps, `mossy_cobblestone` + `tuff` transitioning into top `moss_block`) OR **lighting-based shading** (pretend a spotlight hits protruding faces → `light_gray_wool` / `andesite`; recessed shadows and cliff base → `basalt` / `cobbled_deepslate` / `tuff`, blended with `diorite` near snow).
5. **Decorating — 3-Scale Rule & Vertical Zonation** (`42:55–45:50`, Onuma `02:20–02:50`):
   - Always place rocks and trees in **at least 3 scales** (large → medium → small → pebbles/bushes); forests should feather gradually into meadows.
   - **Altitude zonation**: larger broadleaf trees (`oak`) in lowlands/foothills, smaller conifers (`spruce`) at higher elevations, flowers on flat sunny clearings.
   - **Zero bone-meal spam**: place ferns, short grass, bushes, and custom plants (`bamboo` + `green_candle`, cattails) deliberately.

---

## 2. Interiors, Historical Zoning & Ergonomics (Onuma `0jVSy8QpLck`, Uncle Cublay `b0ko-tXtWwE`, Miha1ych/Kaizen87 `jo3lL1uV7MQ`)

### Functional Floor Hierarchy (Onuma `00:35–04:25`)
- **Ground Floor (Work & Service)**:
  - *Middle-class / Guild*: front shop/counter with shelves → rear storage + kitchen with a **central hearth/chimney rising through upper floors** to heat the house, coal closet next to furnace, and storage tucked under stairs.
  - *Noble / Manor*: grand foyer + butler's alcove + wardrobe at entrance; servant corridor separated from main halls leading to pantry, kitchen, cook's room, laundry, and latrine placed as far as possible from living quarters (noise/odor isolation).
  - *Peasant / Cottage*: single multi-purpose room (hearth, table, sleeping nook) with attic storage and stacked firewood outside.
- **Second Floor (Living & Ceremonial)**:
  - *Middle-class*: enclosed dining room (doors retain warmth), corridor to master bedroom (closest to main stairs) and guest/children's room, seasonal closet + attic ladder at corridor end.
  - *Noble*: waiting parlor (sofa + plants) → master's study (desk, bookshelves, tall candle) → dining hall (hidden service door from pantry) → grand salon (coffee tables, armchairs, greenery).
- **Third Floor & Attic**: private bedrooms (master nearest stairs, nursery with bunk beds + study desk, bath with service access); attic with **hidden/discreet access** for furniture storage and mending bench.

### Ergonomics, Focal Anchors & Micro-Decor (Uncle Cublay `02:05–11:35`)
- **Zone before furnishing**: assign room roles and check that focal pieces fit before detailing walls.
- **Focal Anchor Rule** (`05:45`): every room organizes around ONE centerpiece — hearth (living room), dining table (dining), bed (bedroom), counter/workbench (craft/shop), DJ/console desk (lounge/lab). Never place seating facing away from the focal anchor or blocking exits.
- **Walkability & Clearances** (`06:20–07:10`):
  - Ceiling height **`>= 3` blocks** (ideally `4–5` for beams/chandeliers).
  - Main walkways **`>= 2` blocks wide**; keep `1` block gap between adjacent sofas/armchairs; hang wall cabinets at height `3` (`y_walk + 2`); chandeliers high enough to walk/jump under cleanly.
- **Hidden & Layered Lighting** (`07:20–08:20`):
  - Under carpets (`ochre_froglight` / `sea_lantern`), behind **trapdoors** (trapdoors transmit light!), inside planters (`end_rod` trunk + leaves = lit ficus), or behind wall paintings.
- **Micro-Detail Tricks** (`09:45–11:30`):
  - Mask utility blocks (crafting tables, furnaces) inside pillars with trapdoors; use `barrel` + `trapdoor` as functional cabinets.
  - Place an **item frame horizontally with an item + pressure plate on the same block** to create cutting boards with knives/food or dining plates.
  - Never leave bare walls: repeating identical paintings creates architectural rhythm; banners serve as curtains or mirrors; decorate shelves with irregular shapes (`lantern`, `brewing_stand`, `flower_pot`, `sea_pickle`, `comparator`).
- **Exterior Cohesion (Miha1ych & Kaizen87 `jo3lL1uV7MQ`)**: block out large silhouettes and openings first → apply block palette/gradients → build roof → add contextual surroundings (fishing hut must sit by water with boat/pier; keep one consistent architectural era per district; practice restraint so details enhance rather than clutter).

---

## 3. Bridges & Arches — 5 Progressive Scales (miracleee `KsdIgn241NM`)

1. **Stream Log (`<= 5` blocks wide, `00:25–01:15`)**: simple fallen/hewn log detailed with `spruce_stairs` and `spruce_slab`, framed by foliage; blends into the creek without stealing focus from the main bridge.
2. **Rustic Footbridge (`01:20–02:20`)**: deck of **extinguished `campfire` + `spruce_slab`** supported on `stripped_spruce_log` posts; reinforce riverbanks with `spruce_trapdoor` retaining walls and shore foliage.
3. **Stone Arch Bridge with Living Roof (`02:50–04:30`)**: `stone_bricks` + `andesite` foundation with a central pier for wider rivers, topped with a timber canopy and **overgrown living roof** (leaves, moss, grass, flowers).
4. **Tower Bridge (`05:00–06:45`)**: extend the main bridge piers directly upward into **stone/andesite/brick gate towers** with pitched roofs, brick-wall parapets + spruce fence gates, underside arches carved with stairs + trapdoors, hanging flower balconies under tower windows, and barrel/timber approaches (scales cleanly by lengthening spans and widening tower diameters).
5. **Monumental Wide/Deep Span (`07:20–10:25`)**: `bricks` + `granite` + `red_sandstone` multi-pier viaduct (also works as a railway bridge); elevate with **environmental storytelling** — a wooden construction crane lifting sandstone blocks on top, light cobwebs, hanging lanterns, and a fisherman's camp (campfire + boat) tucked under the arch.

---

## 4. Statues & Organic Sculptures (knighty `aWj2ahsFrpk`)

### 5-Phase Statue Workflow (Survival-Friendly at Any Scale)
1. **Block Out Proportions First (`01:05–02:00`)**: break the figure into simple primitives before any detail — torso = two rotated boxes (chest + hips for contrapposto/twist), limbs = tapered cylinders, head = sphere + neck cylinder. Fix all proportion issues here.
2. **Drapery & Clothing (`02:05–03:30`)**: sculpt flowing S-curved folds as if lightly caught by wind (never stiff tubes); add gentle vertical ridges for fabric wrinkles and thicken overlapping cloth layers.
3. **Wings / Complex Appendages (`03:45–04:55`)**: (a) establish overall wing silhouette, (b) layer feathers from largest outer primaries inward, (c) add structural wing bones connecting back to shoulders. Mirror symmetrically when poses match.
4. **Directional Shading & Texturing (`05:15–06:40`)**:
   - Choose a cohesive sculptural palette (e.g., weathered bronze: base `polished_tuff`, highlights `tuff` + `light_gray_concrete`, deep shadows `dried_kelp_block` for subtle patina).
   - Shade the back and undersides darker; use block texture shifts to suggest micro-wrinkles too small to sculpt in geometry.
5. **Stair-Slabbing & Integrated Base (`06:45–08:50`)**:
   - Refine existing curves with **stairs, slabs, and walls without increasing overall volume** — this is what removes the "blocky Minecraft" look on small and medium statues.
   - Ground the statue on a matching circular pedestal or stepped fountain with water channels in the same shaded palette.
