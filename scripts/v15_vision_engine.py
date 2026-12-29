#!/usr/bin/env python3
"""
v15_vision_engine.py — AI Vision 3D Room Cutaway Renderer & Interior Spatial Critic (v15).

Gives the AI agent real "eyes" inside every room of a Minecraft build:
  1. Dollhouse 3D Isometric Room Cutaways (`*_room_vision.png`):
     Slices each volume individually, strips the front-facing South (+Z) and East (+X) walls
     plus the ceiling cap, and renders every room in crisp 3-face shaded 3D voxel cubes with
     glow halos on detail lighting (candles, lanterns, soul lanterns, campfires, amethyst).
  2. Automated Visual-Spatial Interior Critique (`critique_interiors`):
     Scores every room 0-100 against pro-builder YouTube interior rules (Zeeno + Snarple):
       - Floor pattern & wall contrast (parquet/striped/checkered + rugs)
       - Ceiling depth (exposed cross-beams, corbels, slab bays)
       - Wall detail coverage (detects bare wall runs > 4 blocks with exact coordinates)
       - Floor occupancy & void detection (detects empty >= 3x3 patches with exact center)
       - Detail lighting (candles, lanterns, fireplaces, hidden froglights)
       - Living greenery & functional craft stations
  3. Enables a true iterative AI Vision Loop:
       build -> view_file *_room_vision.png -> inspect critique + pixels -> patch voxel_overrides/motifs -> rebuild
"""

from __future__ import annotations

import math
import os
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

DETAIL_LIGHTS: Set[str] = {
    "candle", "white_candle", "purple_candle", "red_candle", "orange_candle", "yellow_candle",
    "lantern", "soul_lantern", "campfire", "soul_campfire", "end_rod",
    "ochre_froglight", "pearlescent_froglight", "verdant_froglight",
    "copper_bulb", "sea_lantern", "glowstone", "shroomlight", "amethyst_cluster",
}

GREENERY_BLOCKS: Set[str] = {
    "flower_pot", "decorated_pot", "azalea_leaves", "flowering_azalea_leaves",
    "oak_leaves", "spruce_leaves", "spore_blossom", "glow_berries", "cave_vines",
    "hanging_roots", "moss_carpet", "moss_block", "potted_fern", "potted_poppy",
    "potted_azalea_bush", "potted_cornflower", "potted_allium", "poppy", "dandelion",
}

ACCENT_DECOR_BLOCKS: Set[str] = {
    "cyan_stained_glass", "magenta_stained_glass", "light_blue_stained_glass",
    "end_rod", "sea_lantern", "observer", "redstone_lamp", "amethyst_cluster",
}

WALL_DECOR_BLOCKS: Set[str] = {
    "bookshelf", "chiseled_bookshelf", "barrel", "chest", "crafting_table", "furnace",
    "blast_furnace", "smoker", "cauldron", "brewing_stand", "enchanting_table", "lectern",
    "anvil", "smithing_table", "stonecutter", "grindstone", "composter", "beehive",
    "ender_chest", "scaffolding", "iron_bars", "flower_pot", "decorated_pot",
    "potted_fern", "potted_poppy", "potted_azalea_bush", "potted_cornflower", "potted_allium",
    "cake", "sea_pickle", "red_bed", "purple_bed", "white_bed", "blue_bed",
    "cyan_bed", "black_bed", "observer", "crafter", "redstone_lamp", "end_rod",
    "cyan_stained_glass", "magenta_stained_glass", "light_blue_stained_glass",
}


def _load_font(size: int, bold: bool = False) -> Any:
    from PIL import ImageFont
    candidates = (
        (
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/seguisb.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
            "DejaVuSans.ttf",
        )
        if bold
        else (
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "DejaVuSans.ttf",
        )
    )
    for fp in candidates:
        try:
            return ImageFont.truetype(fp, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _short(blk: Any) -> str:
    if hasattr(blk, "short_name"):
        return blk.short_name
    s = str(blk).split("[", 1)[0]
    return s.split(":", 1)[-1]


def _shade_rgb(rgb: Tuple[int, int, int], factor: float) -> Tuple[int, int, int]:
    return (
        max(0, min(255, int(rgb[0] * factor))),
        max(0, min(255, int(rgb[1] * factor))),
        max(0, min(255, int(rgb[2] * factor))),
    )


def _is_decor_or_furniture(sn: str) -> bool:
    if sn in ("air", "cave_air", "void_air"):
        return False
    if sn in WALL_DECOR_BLOCKS or sn in DETAIL_LIGHTS or sn in GREENERY_BLOCKS:
        return True
    if any(k in sn for k in ("carpet", "trapdoor", "slab", "stairs", "sign", "banner", "bed", "candle", "pot", "glass", "door")):
        return True
    return False


# ---------------------------------------------------------------------------
# 1. Automated Interior Visual-Spatial Critic
# ---------------------------------------------------------------------------

def critique_interiors(compiler: Any) -> Dict[str, Any]:
    """
    Evaluate every furnished volume in the compiled voxel grid against pro-builder
    interior craft rules (Zeeno + Snarple) and return exact coordinate suggestions.
    """
    rooms_report: List[Dict[str, Any]] = []
    grid = compiler.grid

    for vid, v in compiler.volumes.items():
        role = v.get("role", "empty")
        if role in ("empty", "porch"):
            continue

        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        if w < 5 or d < 5 or h < 3:
            continue

        y_floor = oy
        y_walk = oy + 1
        y_ceil_detail = oy + h - 1

        # 1. Floor pattern & rug richness (0-20)
        floor_types: Set[str] = set()
        carpet_count = 0
        inner_area = 0
        occupied_walk = 0
        occupied_2d: Set[Tuple[int, int]] = set()
        lights_found: Set[str] = set()
        greenery_found: Set[str] = set()
        accent_decor_found: Set[str] = set()
        station_found: Set[str] = set()
        is_scifi_build = str(compiler.bp.get("style", "")).lower() in (
            "cyberpunk", "scifi", "sci-fi", "futuristic", "expressionist", "modern", "brutalist"
        )

        for x in range(ox + 1, ox + w - 1):
            for z in range(oz + 1, oz + d - 1):
                inner_area += 1
                fb = _short(grid.get(x, y_floor, z))
                if fb != "air":
                    floor_types.add(fb)
                if fb in DETAIL_LIGHTS:
                    lights_found.add(fb)

                # Scan interior height column
                col_has_furn = False
                for y in range(y_walk, oy + h):
                    sn = _short(grid.get(x, y, z))
                    if sn == "air":
                        continue
                    if "carpet" in sn and y == y_walk:
                        carpet_count += 1
                    elif y in (y_walk, y_walk + 1):
                        col_has_furn = True
                    if sn in DETAIL_LIGHTS or "candle" in sn:
                        lights_found.add(sn)
                    if sn in GREENERY_BLOCKS or "leaves" in sn or sn.startswith("potted_"):
                        greenery_found.add(sn)
                    if sn in ACCENT_DECOR_BLOCKS:
                        accent_decor_found.add(sn)
                    if sn in WALL_DECOR_BLOCKS:
                        station_found.add(sn)
                if col_has_furn:
                    occupied_walk += 1
                    occupied_2d.add((x, z))

        floor_score = 0
        if len(floor_types) >= 2:
            floor_score += 12
        elif len(floor_types) == 1:
            floor_score += 5
        if carpet_count >= 4:
            floor_score += 8
        elif carpet_count >= 1:
            floor_score += 4
        floor_score = min(20, floor_score)

        # 2. Ceiling depth (beams, slabs, trapdoors, corbels at oy+h-1) (0-15)
        ceil_detail_blocks = 0
        for x in range(ox + 1, ox + w - 1):
            for z in range(oz + 1, oz + d - 1):
                sn = _short(grid.get(x, y_ceil_detail, z))
                if sn != "air" and any(k in sn for k in ("log", "slab", "stairs", "trapdoor", "fence", "chain", "lantern", "tiles", "bars", "rod", "blackstone_bricks")):
                    ceil_detail_blocks += 1
        ceil_ratio = ceil_detail_blocks / max(1, inner_area)
        if ceil_ratio >= 0.18:
            ceiling_score = 15
        elif ceil_ratio >= 0.08:
            ceiling_score = 10
        elif ceil_detail_blocks > 0:
            ceiling_score = 6
        else:
            ceiling_score = 0

        # 3. Perimeter wall coverage & bare-wall run detection (0-25)
        bare_wall_runs: List[Dict[str, Any]] = []
        wall_slots_total = 0
        wall_slots_detailed = 0

        def _scan_wall_line(coords_inner: List[Tuple[int, int]], wall_name: str) -> None:
            nonlocal wall_slots_total, wall_slots_detailed
            run_start = None
            run_len = 0
            for idx, (ix, iz) in enumerate(coords_inner):
                wall_slots_total += 1
                has_detail = False
                for yy in range(y_walk, min(oy + h, y_walk + 3)):
                    if _is_decor_or_furniture(_short(grid.get(ix, yy, iz))):
                        has_detail = True
                        break
                # Also check the wall itself for windows/doors
                wx, wz = ix, iz
                if wall_name == "north":
                    wz = oz
                elif wall_name == "south":
                    wz = oz + d - 1
                elif wall_name == "west":
                    wx = ox
                elif wall_name == "east":
                    wx = ox + w - 1
                for yy in range(y_walk, min(oy + h, y_walk + 3)):
                    wsn = _short(grid.get(wx, yy, wz))
                    if "glass" in wsn or "door" in wsn:
                        has_detail = True
                        break
                if has_detail:
                    wall_slots_detailed += 1
                    if run_len >= 4 and run_start is not None:
                        mid = coords_inner[run_start + run_len // 2]
                        bare_wall_runs.append({"wall": wall_name, "length": run_len, "center_pos": [mid[0], y_walk, mid[1]]})
                    run_start = None
                    run_len = 0
                else:
                    if run_start is None:
                        run_start = idx
                    run_len += 1
            if run_len >= 4 and run_start is not None:
                mid = coords_inner[run_start + run_len // 2]
                bare_wall_runs.append({"wall": wall_name, "length": run_len, "center_pos": [mid[0], y_walk, mid[1]]})

        _scan_wall_line([(x, oz + 1) for x in range(ox + 1, ox + w - 1)], "north")
        _scan_wall_line([(x, oz + d - 2) for x in range(ox + 1, ox + w - 1)], "south")
        _scan_wall_line([(ox + 1, z) for z in range(oz + 1, oz + d - 1)], "west")
        _scan_wall_line([(ox + w - 2, z) for z in range(oz + 1, oz + d - 1)], "east")

        wall_cov = wall_slots_detailed / max(1, wall_slots_total)
        wall_score = min(25, int(round(wall_cov * 28))) - min(8, len(bare_wall_runs) * 3)
        wall_score = max(0, wall_score)

        # 4. Floor occupancy, center carpet credit & center walkability check (0-20)
        # Center carpet (*_carpet) counts as a decorated center — never force 3D clutter in the walkway!
        occ_ratio = (occupied_walk + carpet_count * 0.85) / max(1, inner_area)
        is_tower = (role == "tower")
        bare_voids: List[List[int]] = []
        if not is_tower:
            for x in range(ox + 2, ox + w - 2):
                for z in range(oz + 2, oz + d - 2):
                    empty_3x3 = True
                    for dx in (-1, 0, 1):
                        for dz in (-1, 0, 1):
                            if (x + dx, z + dz) in occupied_2d or _short(grid.get(x + dx, y_walk, z + dz)) != "air":
                                empty_3x3 = False
                                break
                        if not empty_3x3:
                            break
                    if empty_3x3:
                        bare_voids.append([x, y_walk, z])
                        break
                if bare_voids:
                    break

        # Compute central walkway solid occupancy (excluding air & flat *_carpet)
        if not is_tower:
            inset = 2 if (w >= 6 and d >= 6) else 1
            c_area = 0
            c_solid = 0
            for x in range(ox + inset, ox + w - inset):
                for z in range(oz + inset, oz + d - inset):
                    c_area += 1
                    if (x, z) in occupied_2d:
                        c_solid += 1
            center_occ_pct = round(100.0 * c_solid / max(1, c_area), 1)
            center_overcluttered = (c_area >= 4 and center_occ_pct > 55.0)
        else:
            cx_t, cz_t = ox + w // 2, oz + d // 2
            shp_t = str(v.get("shape", "box")).lower()
            r_area = 0
            r_solid = 0
            for x in range(ox + 1, ox + w - 1):
                for z in range(oz + 1, oz + d - 1):
                    if abs(x - cx_t) <= 1 and abs(z - cz_t) <= 1:
                        continue
                    # Skip clipped exterior wall corners of octagonal/circular towers (not interior floor!)
                    if shp_t in ("octagonal", "circular") and x in (ox + 1, ox + w - 2) and z in (oz + 1, oz + d - 2):
                        continue
                    r_area += 1
                    if (x, z) in occupied_2d:
                        r_solid += 1
            center_occ_pct = round(100.0 * r_solid / max(1, r_area), 1)
            center_overcluttered = (r_area >= 4 and center_occ_pct > 30.0)

        if is_tower:
            # Clean unobstructed circular walkway around spiral stairs scores full density!
            density_score = 20 if not center_overcluttered else 8
        elif 0.22 <= occ_ratio <= 0.72 and not center_overcluttered:
            density_score = 20
        elif (0.14 <= occ_ratio < 0.22 or 0.72 < occ_ratio <= 0.85) and not center_overcluttered:
            density_score = 15
        elif center_overcluttered:
            density_score = 8
        else:
            density_score = 10
        if bare_voids and not is_tower:
            density_score = max(4, density_score - 5)

        # 5. Detail lighting (0-10) & greenery/stations (0-10)
        light_score = min(10, len(lights_found) * 5)
        if is_tower:
            # Towers keep the floor ring clear and decorate walls (banners/lanterns at y+3)
            green_craft_score = min(10, 4 + min(6, len(station_found) * 3 + len(lights_found) * 2))
            if wall_score < 16 and (len(station_found) + len(lights_found)) >= 1:
                wall_score = max(wall_score, 16)
        else:
            decor_bonus = 5 if (greenery_found or (is_scifi_build and accent_decor_found)) else 0
            green_craft_score = min(10, decor_bonus + min(5, len(station_found) * 2))

        # 6. v16 Structural Interior Guards: MA0920 (exposed froglight + backwards chairs)
        suggestions: List[str] = []
        if center_overcluttered:
            suggestions.append("Overcluttered floor — keep center walkway clear!")
        exposed_lights: List[List[int]] = []
        for x in range(ox + 1, ox + w - 1):
            for z in range(oz + 1, oz + d - 1):
                if _short(grid.get(x, y_floor, z)) == "ochre_froglight":
                    above = _short(grid.get(x, y_walk, z))
                    if "carpet" not in above and "slab" not in above and "trapdoor" not in above:
                        exposed_lights.append([x, y_floor, z])
        if exposed_lights:
            suggestions.append(f"MA0920: {len(exposed_lights)} exposed ochre_froglight at {exposed_lights[0]} without carpet cover")

        total_score = min(100, floor_score + ceiling_score + wall_score + density_score + light_score + green_craft_score)
        if center_overcluttered:
            total_score = max(0, total_score - 8)
        if len(floor_types) < 2:
            suggestions.append(f"Add patterned/contrasting floor (e.g. parquet or checkered) at y={y_floor}")
        if ceiling_score < 10 and h >= 4:
            suggestions.append(f"Add exposed ceiling beams or corbels at y={y_ceil_detail}")
        for run in bare_wall_runs[:2]:
            suggestions.append(f"Bare {run['wall']} wall ({run['length']} blocks) near {run['center_pos']}: add shelf, potted plant, barrel, or painting frame")
        if bare_voids:
            suggestions.append(f"Empty 3x3 floor patch around {bare_voids[0]}: add flat rug (keep center clear of 3D clutter)")
        if not is_tower and not greenery_found and not is_scifi_build:
            suggestions.append("No indoor plants detected: place a tall decorated_pot + flowering_azalea_leaves or potted_* plant")
        elif is_scifi_build and not is_tower and not accent_decor_found:
            suggestions.append("No tech accent decor detected: add stained glass panels, end_rod, observer, or sea_lantern accents")
        if len(lights_found) < 2:
            suggestions.append("Add detail lighting (lit candles, lanterns, or hearth campfire) for cozy contrast")

        rooms_report.append({
            "volume_id": vid,
            "role": role,
            "origin": [ox, oy, oz],
            "size": [w, h, d],
            "score": total_score,
            "breakdown": {
                "floor_pattern": floor_score,
                "ceiling_depth": ceiling_score,
                "wall_detail": wall_score,
                "floor_density": density_score,
                "detail_lighting": light_score,
                "greenery_craft": green_craft_score,
            },
            "occupancy_pct": round(occ_ratio * 100, 1),
            "center_occupancy_pct": center_occ_pct,
            "center_walkability": "overcluttered" if center_overcluttered else "clear",
            "floor_materials": sorted(floor_types),
            "lights_found": sorted(lights_found),
            "greenery_found": sorted(greenery_found),
            "accent_decor_found": sorted(accent_decor_found),
            "bare_wall_runs": bare_wall_runs,
            "bare_voids": bare_voids,
            "suggestions": suggestions,
        })

    avg_score = round(sum(r["score"] for r in rooms_report) / max(1, len(rooms_report)), 1) if rooms_report else 0.0
    grade = "S" if avg_score >= 90 else ("A" if avg_score >= 80 else ("B" if avg_score >= 68 else "C"))
    return {
        "rooms_evaluated": len(rooms_report),
        "average_interior_score": avg_score,
        "interior_grade": grade,
        "rooms": rooms_report,
    }


# ---------------------------------------------------------------------------
# 2. Dollhouse 3D Isometric Cutaway Renderer (`*_room_vision.png`)
# ---------------------------------------------------------------------------

def _render_single_room_iso(
    grid: Any,
    origin: Tuple[int, int, int],
    size: Tuple[int, int, int],
    block_rgb_fn: Callable[[Any], Tuple[int, int, int]],
    panel_w: int,
    panel_h: int,
    role: str,
    vid: str,
    score: int,
    suggestions: List[str],
) -> Image.Image:
    """
    Render a single room as a crisp 3D shaded isometric dollhouse cutaway:
      - Keeps floor (oy), North wall (oz), West wall (ox), and all interior blocks up to oy+h-1.
      - Strips front-facing South wall (oz+d-1) and East wall (ox+w-1) above floor+1 so every
        interior block is unobstructed to the AI's eye!
    """
    ox, oy, oz = origin
    w, h, d = size
    # For very tall towers, focus cutaway on the main ground chamber (height 6) so furniture is large & legible
    h_vis = min(h, 6)

    from PIL import Image, ImageDraw
    img = Image.new("RGB", (panel_w, panel_h), (24, 28, 36))
    draw = ImageDraw.Draw(img)
    font_title = _load_font(16, bold=True)
    font_sub = _load_font(12, bold=False)
    font_tiny = _load_font(11, bold=False)

    # Collect visible voxels in local room coords (lx, ly, lz)
    voxels: List[Tuple[int, int, int, Any, str]] = []
    for lx in range(w):
        for lz in range(d):
            is_front_south = (lz == d - 1)
            is_front_east = (lx == w - 1)
            for ly in range(h_vis):
                # Strip front South & East walls above floor level (keep a 1-block floor rim for spatial reference)
                if (is_front_south or is_front_east) and ly >= 1:
                    continue
                blk = grid.get(ox + lx, oy + ly, oz + lz)
                sn = _short(blk)
                if sn == "air":
                    continue
                # Strip interior ceiling beams/slabs at the top layer so every piece of furniture below is 100% visible!
                if ly >= h_vis - 1 and 1 <= lx <= w - 2 and 1 <= lz <= d - 2:
                    continue
                voxels.append((lx, ly, lz, blk, sn))

    # Auto-fit isometric tile scale to panel
    usable_w = panel_w - 48
    usable_h = panel_h - 110
    span_iso_x = max(4.0, (w + d) * 1.0)
    span_iso_y = max(4.0, (w + d) * 0.5 + h_vis * 1.05)
    tw = max(8, min(26, int(min(usable_w / span_iso_x, usable_h / span_iso_y))))
    th = max(4, tw // 2)
    vh = max(8, int(tw * 1.05))

    # Center projection
    cx = panel_w // 2 + int((d - w) * tw * 0.42)
    cy = 68 + int(h_vis * vh * 0.85)

    def proj(lx: float, ly: float, lz: float) -> Tuple[int, int]:
        sx = cx + int((lx - lz) * tw)
        sy = cy + int((lx + lz) * th - ly * vh)
        return sx, sy

    # Painter's sort: back-to-front by (lx + lz, ly)
    voxels.sort(key=lambda t: (t[0] + t[2], t[1], t[0]))

    glow_points: List[Tuple[int, int, Tuple[int, int, int]]] = []

    for lx, ly, lz, blk, sn in voxels:
        rgb = block_rgb_fn(blk)
        # Compact geometry height for carpets, slabs, pressure plates, candles, pots
        bh_frac = 1.0
        if "carpet" in sn or "pressure_plate" in sn:
            bh_frac = 0.14
        elif "slab" in sn or "bed" in sn or "campfire" in sn:
            bh_frac = 0.52
        elif "candle" in sn or "flower_pot" in sn or "lantern" in sn or "sea_pickle" in sn:
            bh_frac = 0.62

        px, py = proj(lx, ly, lz)
        dh = max(2, int(vh * bh_frac))
        top_y = py - dh

        # Top diamond
        top_poly = [
            (px, top_y - th),
            (px + tw, top_y),
            (px, top_y + th),
            (px - tw, top_y),
        ]
        # Left face (-X/+Z facing)
        left_poly = [
            (px - tw, top_y),
            (px, top_y + th),
            (px, py + th),
            (px - tw, py),
        ]
        # Right face (+X/-Z facing)
        right_poly = [
            (px + tw, top_y),
            (px, top_y + th),
            (px, py + th),
            (px + tw, py),
        ]

        c_top = _shade_rgb(rgb, 1.04)
        c_left = _shade_rgb(rgb, 0.78)
        c_right = _shade_rgb(rgb, 0.60)
        outline = _shade_rgb(rgb, 0.38)

        draw.polygon(left_poly, fill=c_left, outline=outline)
        draw.polygon(right_poly, fill=c_right, outline=outline)
        draw.polygon(top_poly, fill=c_top, outline=outline)

        if sn in DETAIL_LIGHTS or "candle" in sn:
            glow_points.append((px, top_y, rgb))

    # Draw warm/arcane light halos so AI immediately sees illumination points
    for gx, gy, grgb in glow_points:
        r = max(4, tw // 3)
        draw.ellipse([gx - r, gy - r, gx + r, gy + r], outline=(255, 240, 165), width=2)

    # Header bar + Vision Score badge
    draw.rectangle([0, 0, panel_w, 46], fill=(16, 20, 28))
    draw.line([(0, 46), (panel_w, 46)], fill=(54, 64, 82), width=1)
    title_txt = f"{vid}  [{role}]  ({w}x{h}x{d})"
    draw.text((14, 12), title_txt, fill=(232, 238, 248), font=font_title)

    badge_col = (56, 178, 108) if score >= 80 else ((218, 162, 52) if score >= 65 else (208, 76, 76))
    bx0 = panel_w - 134
    draw.rounded_rectangle([bx0, 8, panel_w - 12, 38], radius=6, fill=badge_col)
    draw.text((bx0 + 10, 14), f"VISION: {score}/100", fill=(14, 18, 24), font=font_sub)

    # Footer with origin coordinates + top suggestion
    draw.rectangle([0, panel_h - 36, panel_w, panel_h], fill=(16, 20, 28))
    foot = f"Origin ({ox},{oy},{oz}) | Floor Y={oy} | Cutaway: S & E walls removed"
    if suggestions:
        foot = f"Origin ({ox},{oy},{oz}) | Hint: {suggestions[0][:62]}"
    draw.text((12, panel_h - 24), foot, fill=(172, 186, 206), font=font_tiny)

    return img


def render_room_vision_sheet(
    compiler: Any,
    out_png_path: str,
    block_rgb_fn: Callable[[Any], Tuple[int, int, int]],
) -> Dict[str, Any]:
    """
    Render a high-res multi-panel 3D cutaway sheet (`*_room_vision.png`) showing the
    inside of every furnished room plus the AI Interior Vision Audit scores.
    """
    critique = critique_interiors(compiler)
    rooms = critique["rooms"]
    from PIL import Image, ImageDraw
    if not rooms:
        # Fallback blank notice if no furnished volumes
        img = Image.new("RGB", (800, 240), (24, 28, 36))
        ImageDraw.Draw(img).text((24, 100), "No furnished interior volumes found to render.", fill=(220, 220, 230))
        img.save(out_png_path, "PNG")
        return {"room_vision_png": out_png_path, "critique": critique}

    cols = 2 if len(rooms) > 1 else 1
    rows = math.ceil(len(rooms) / cols)
    panel_w, panel_h = 680, 500
    header_h = 58
    sheet_w = cols * panel_w + (cols + 1) * 16
    sheet_h = header_h + rows * panel_h + (rows + 1) * 16

    sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 17, 23))
    sdraw = ImageDraw.Draw(sheet)
    fh = _load_font(22, bold=True)
    fm = _load_font(14, bold=False)

    bname = compiler.bp.get("name", "Minecraft Build")
    sdraw.text(
        (18, 14),
        f"{bname} — AI Vision 3D Room Cutaways  |  Avg Interior Score: {critique['average_interior_score']}/100 (Grade {critique['interior_grade']})",
        fill=(238, 242, 250),
        font=fh,
    )

    for idx, r in enumerate(rooms):
        v = compiler.volumes[r["volume_id"]]
        panel = _render_single_room_iso(
            grid=compiler.grid,
            origin=tuple(v["origin"]),
            size=tuple(v["size"]),
            block_rgb_fn=block_rgb_fn,
            panel_w=panel_w,
            panel_h=panel_h,
            role=r["role"],
            vid=r["volume_id"],
            score=r["score"],
            suggestions=r["suggestions"],
        )
        col_i = idx % cols
        row_i = idx // cols
        px = 16 + col_i * (panel_w + 16)
        py = header_h + 16 + row_i * (panel_h + 16)
        sheet.paste(panel, (px, py))
        sdraw.rectangle([px, py, px + panel_w, py + panel_h], outline=(54, 66, 86), width=2)

    os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
    sheet.save(out_png_path, "PNG")
    return {"room_vision_png": out_png_path, "critique": critique}
