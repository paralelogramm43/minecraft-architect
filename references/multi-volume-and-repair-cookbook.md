# Multi-Volume Architecture & Self-Repair Cookbook (Distilled from 4,400 Verified Builds)

Practical patterns extracted from our QA-verified blueprint corpus and 400 multi-turn self-repair traces so any frontier LLM can design complex 3–4 volume structures and fix QA/Vision findings on the first retry.

---

## 1. Multi-Volume Silhouette Archetypes (3–4 Volumes)

Avoid single-box footprints whenever the user asks for a manor, guildhall, villa, castle, temple, or sci-fi complex. Combine 3–4 intersecting/adjacent volumes with staggered roof heights (`±3` to `±8` blocks):

1. **Tri-Wing Courtyard Manor (`3–4` volumes)**: central 2-story hall (`11×11×9`) + protruding left/right wings (`7×9×6`, `7×9×6`) + entry gate/porch or fountain courtyard between wings.
2. **Keep + Flanking Twin Towers + Wing (`4` volumes)**: tall central keep (`11×11×11`) + two octagonal/square corner towers (`7×7×16` and `7×7×13`, `spiral_stairs` with `height` omitted) + low side hall (`9×7×6`).
3. **Hillside Stepped Compound (`3` volumes + `hillside_terrace` + `bridge`)**: upper sanctum/villa at `y=4`, mid-level gallery at `y=0`, lower dock/gatehouse across a water channel connected by a solid-soffit arch `bridge`.
4. **Cantilevered Sci-Fi / Cyberpunk Complex (`3–4` volumes)**: dark podium (`13×11×6`, `server_room`) + offset upper cantilevered lab (`11×9×7`, `cyber_lab`, `wave_roof` or `parabolic_shell`) + tall beacon/antenna spire (`7×7×16`, `flat_parapet`, vertical `neon_strip` + `holo_billboard`).
5. **Temple / Pagoda Precinct (`3` volumes)**: tiered main pagoda (`11×11×14`, `pagoda` roof) + flanking tea pavilion (`7×7×6`, `curved_ridge`) + entry torii/gatehouse linked by stepping stones and `cherry` `custom_tree`s.

---

## 2. Strict Style-Isolation Matrix (Zero Cross-Style Leaks)

| Style Family | Allowed Styles | Recommended Roofs | Native Room Roles | Allowed Exterior Details | STRICTLY FORBIDDEN |
|---|---|---|---|---|---|
| **Fantasy / Medieval / Cottage** | `fantasy`, `medieval`, `tudor`, `cottagecore` | `elven`, `magical`, `curved_ridge`, `barn`, `gambrel`, `hip`, `spire_cone` | `tavern`, `library`, `wizard_parlor`, `enchanting_study`, `kitchen`, `bedroom`, `forge`, `storage` | `dormer`, `balcony`, `porch`, `chimney`, `bridge`, `custom_tree`, `hanging_lantern`, `flower_box`, `barrel` | `neon_strip`, `holo_billboard`, `cyber_lab`, `server_room`, `neon_lounge`, `wave_roof` |
| **World Traditional** | `japanese`, `nordic`, `steampunk` | `pagoda`, `curved_ridge`, `elven`, `gambrel`, `hip` | `tea_room`, `library`, `forge`, `workshop`, `dining`, `bedroom`, `storage` | `custom_tree` (`cherry`/`spruce`/`oak`), `bridge`, `balcony`, `lantern`, `chimney` | `neon_strip`, `holo_billboard`, `cyber_lab`, `server_room`, `neon_lounge` |
| **Cyberpunk / Expressionist / Modern** | `cyberpunk`, `expressionist`, `modern`, `scifi` | `wave_roof`, `parabolic_shell`, `flat_parapet` | `cyber_lab`, `server_room`, `neon_lounge`, `gallery`, `observatory` | `neon_strip`, `holo_billboard`, `balcony` (`formal`), `bridge`, `water_channel` | `barrel`, `campfire`, `hay_bale`, `flower_pot`, `hanging_lantern`, `banner`, `elven`/`magical`/`barn` roofs |

---

## 3. Instant Self-Repair Lookup Table (`mc_architect.py` QA & Vision → Fix)

| QA / Vision Finding | Root Cause | Exact Blueprint JSON Fix |
|---|---|---|
| `AUDIT: interior floor tiles below light_level 8` | Missing room role or dark room without lit rug/lanterns | Assign a non-empty `role` to every room, ensure ceiling `h >= 4`, add `lantern`/`wall_sconce` (traditional) or `neon_strip` (sci-fi) |
| `VISION <room> (<70/100): Room has role=empty` | Volume room left unpopulated | Replace `"role": "empty"` with a style-matching role (`library`, `tavern`, `cyber_lab`, `server_room`, etc.) |
| `VISION <room>: Bare wall runs > 6 blocks` | Long unbroken wall without windows/decor | Add `windows` (`spacing: 3` or `4`) and interior/exterior wall details (`dormer`, `balcony`, `neon_strip`, `wall_shelf`) |
| `VISION <room>: Empty 3x3 floor patch` | Room footprint too open without centerpiece | Ensure room role matches size (`>= 7×7` for halls) so `lay_lit_carpet()` + focal table/island populates the center |
| `MA0920: exposed ochre_froglight without carpet cover` | Hidden under-floor light exposed to air | Keep `lay_lit_carpet()` away from staircases/doorways, or replace exposed tile with solid floor + ceiling lantern |
| `SURVIVAL_QA: spiral_stairs truncated / blocked headroom` | Explicit `height` set too short on tall tower (`h >= 10`) | **Omit `height`** on `spiral_stairs` so the engine auto-climbs `h - 4` and carves 2×3 exits at every floor |
| `Style leak detected` | Rustic prop in sci-fi build or sci-fi prop in traditional build | Check the Style-Isolation Matrix above and strip offending `details` / `rooms` |
