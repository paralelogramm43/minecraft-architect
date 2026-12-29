# Color Theory, Pro-Builder Grammar, Interiors, Terraforming & Bridges Reference (v16)

Distilled from pro builders (Zeeno, Snarple, Shoeler, Onuma, KAIZEN, Uncle Cublay, miracleee, knighty, CloseeDBr, Shera_nom, Disruptive Builds), 15 full-length YouTube masterclasses, and 62 curated Pinterest interior/detail/exterior references.

## 1. Strict Interior Engineering Rules (Zero Broken Rooms)

1. **Minecraft Chair `facing` Rule (CRITICAL)**: In Minecraft, a stair's **high backrest sits on its `facing` side**. Therefore, a chair facing **TOWARDS** a table at `(tx, tz)` MUST point its `facing` **AWAY** from the table:
   - Chair West of table (`cx < tx`) → `facing=west`
   - Chair East of table (`cx > tx`) → `facing=east`
   - Chair North of table (`cz < tz`) → `facing=north`
   - Chair South of table (`cz > tz`) → `facing=south`
   - Never place two chairs back-to-back facing away from their table!
2. **Staircase Destination & Headroom Rule**:
   - Every `l_stairs` or `spiral_stairs` MUST terminate at the exact floor height `oy` of a real upper room (never into a blank wall, attic void, or roof).
   - Maintain **3 blocks of clear headroom** above every stair tread and landing (`protected_walkways`). Never allow `roof_moss`, leaves, or ceiling beams to intersect stairwells.
3. **One Cohesive Rug & Zero Exposed Floor Lights**:
   - Use **one** unified bordered rug per zone (1 center color + 1 border color) — never overlap two clashing carpets.
   - Place hidden `ochre_froglight` at `y=oy` **ONLY** directly underneath an actual carpet tile (never under a fence/table leg or open air — enforced by `MA0920`).
4. **Functional Floor Hierarchy (Onuma + Uncle Cublay)**:
   - *Ground floor*: public/work zone (`tavern`, `kitchen`, `workshop`, `forge`, `wizard_parlor`, `alchemy_lab`), centered around one clear **focal point** (floor-to-ceiling hearth, bar counter, or central dining table).
   - *Upper floor*: private/noble zone (`bedroom`, `enchanting_study`, `library`, `greenery`), separated by clean doors and a `>= 2`-block walkable corridor.
   - *Ceiling height*: `4` blocks minimum (`5+` for chandeliers and exposed cross-beams).

## 2. Pinterest-Grade Interior Signatures (CloseeDBr, Tolkien Tavern, iBrew, iForge, Shera_nom)

- **Built-in Wall Units & Floor-to-Ceiling Hearths**: Frame `bookshelf` + `chiseled_bookshelf` walls between vertical `log` columns with `trapdoor` side trims and upside-down `stairs` headers; anchor living rooms/taverns with a stone/brick fireplace rising all the way to the ceiling (`tolkien_stone_hearth`).
- **Tavern / Kitchen**: L-shaped `barrel` + `slab[type=top]` bar/counter, `brewing_stand` tap, `sea_pickle` mugs, `cauldron` sink, `smoker` with stone-wall range hood to ceiling, `cake`, `composter` bin, and properly oriented `closeedbr_dining_set` chairs.
- **Greenery / Conservatory**: Stepped stone/moss planters (`moss_block`, `decorated_pot`, `composter`), `flowering_azalea_leaves`, `flower_pot` clusters, and narrow recessed water channels.

## 3. Color Theory: Zeeno's 4-Step Palette + Snarple's HSV

- **4-Step Formula**: (1) Neutral frame/pillars/foundation (`wall_vs_frame >= 0.22`) → (2) Neutral/Pastel walls (2–4 close-tone blocks) → (3) Darker contrasting roof + trim → (4) Sparing Loud accents (`<= 10%` area).
- **HSV Gradients**: Shift shadows cooler/darker (`deepslate_bricks → tuff → andesite`) and highlights warmer/lighter (`terracotta → packed_mud → smooth_sandstone`); avoid sudden desaturated "mud" dips.

## 4. Terraforming, Bridges & Statues (Shoeler, Onuma, miracleee, knighty)

- **Terraforming & Slopes (`hillside_terrace`)**: Build first, terraform around it; taper and smooth slopes using the *matryoshka principle* (large rock masses → medium boulders → slabs/walls/buttons); shade cliffs vertically (`cobbled_deepslate` base → `stone`/`cobblestone` → `tuff`/`andesite` → `moss_block`/`grass_block`) and never leave exposed raw dirt cliff faces. Use deliberate hand-placed ferns/shrubs (never bone-meal spam) and 3 scales of trees/rocks (large, medium, small).
- **Rivers & Shores**: Curved S-bends, U-shaped riverbeds below surrounding terrain, `coarse_dirt` + `rooted_dirt` + reeds/cattails on slow shores, `gravel`/boulders + `white_stained_glass` waterfall splashes on fast rapids.
- **Medieval Bridges (`bridge`)**: Scale to river width (log bridge `<5` blocks → extinguished campfire + slab footbridge → arched stone bridge with central pier, `stone_brick_wall` + `spruce_fence_gate` railings, lanterns, and optional tower/crane).
- **Statues & Organics (knighty)**: Block out proportions first with basic geometric primitives (rotated torso boxes, cylinder limbs, sphere head), sculpt flowing folds, shade with light-to-dark stone/tuff/kelp palette, and finish with **stair-slabbing** (refining curves with stairs/slabs without bloating silhouette).


## 8. Balcony Craft Guide (v18 — Lush vs. Formal)

Use the first-class `balcony` detail on upper floors (`y_offset: 0` on a 2nd/3rd story volume) to break up flat facades and add outdoor depth:
- **Lush Botanical Balcony (`style: "lush"`)**: Ideal for cottages, taverns, alchemist guilds, and wizard towers. Combines cantilevered timber decking on upside-down stair corbels, spruce fence railings, corner lanterns, exterior flower boxes (`dirt` + open `trapdoor` trim + `poppy`/`cornflower`), and cascading `flowering_azalea_leaves` / `azalea_leaves` draping 2–3 blocks down the corners.
- **Formal Architectural Balcony (`style: "formal"`)**: Ideal for castles, manors, cathedrals, and civic halls. Combines cantilevered `stone_bricks` decking, `stone_brick_stairs` corbels, `stone_brick_slab` soffit trim, carved `stone_brick_wall` balustrades with corner pillars, and warm `lantern` finials.
- **Placement Rule**: Always place `balcony` on an exterior wall that does NOT overlap an adjacent tower or wing (`{"kind": "balcony", "volume_id": "upper_study", "wall": "south", "style": "lush", "width": 5, "depth": 3}`). The engine automatically carves the walk-out doorway with 3-block headroom.
