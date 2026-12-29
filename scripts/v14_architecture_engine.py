#!/usr/bin/env python3
"""
v14_architecture_engine.py — Pro-Builder Geometry, CSG Cleanup, Smart Interior Planner & Motif Library (v14).

Upgrades minecraft-architect beyond rectangular AABB boxes and hardcoded interiors:
  1. Octagonal & Circular Towers (shape="octagonal" | "circular") with chamfered ribs, lancet windows & spires
  2. CSG Volume Intersection Cleanup (removes redundant overlapping interior walls & floating eave fragments)
  3. 3D Architectural Details: Bay Windows (bay_window), Gothic Rose Windows (rose_window),
     Flying Buttresses (flying_buttress), Spiral Staircases (spiral_stairs), L-Stairs (l_stairs)
  4. Smart Spatial Interior Planner (2D occupancy & door/window clearance mask + thematic room sets:
     enchanting_study, alchemy_lab, wizard_parlor, grand_library, living_room, bedroom, kitchen)
  5. Architectural Lighting Pass (hidden under-carpet light + wall/corner lanterns — zero floating chain clutter)
  6. Reusable Voxel Motif Library (semantic @token palette recoloring, 90° rotation, & schematic slice extractor)
  7. Blueprint `voxel_overrides` layer for hand-crafted focal accents (crystals, runes, arches, statues)
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

DIR_CW = {"north": "east", "east": "south", "south": "west", "west": "north"}
FACING_STEPS = {"south": 0, "west": 1, "north": 2, "east": 3}


def _rot_dir(d: str, steps: int) -> str:
    cur = d
    for _ in range(steps % 4):
        cur = DIR_CW.get(cur, cur)
    return cur


_POTTED_PLANTS = (
    "potted_poppy",
    "potted_fern",
    "potted_azalea_bush",
    "potted_cornflower",
    "potted_allium",
)


def _pick_potted(x: int, y: int, z: int, seed: int = 0, style: str = "") -> str:
    st = (style or "").lower()
    if st in ("taiga", "nordic", "swamp"):
        pool = ("potted_fern", "potted_azalea_bush", "potted_cornflower")
    elif st in ("japanese", "elven", "cherry"):
        pool = ("potted_azalea_bush", "potted_allium", "potted_poppy")
    else:
        pool = _POTTED_PLANTS
    idx = int(abs(hash((x * 73856093) ^ (y * 19349663) ^ (z * 83492791) ^ seed))) % len(pool)
    return pool[idx]


def _glass_pair(glass_spec: str) -> Tuple[str, str]:
    """Return (full_glass_block, glass_pane) from any glass/pane palette entry."""
    sn = (glass_spec or "glass_pane").split("[", 1)[0].split(":", 1)[-1]
    if sn.endswith("_pane"):
        return (sn[:-5], sn)
    if "glass" in sn:
        return (sn, f"{sn}_pane")
    return ("glass", "glass_pane")


def _matching_fence_gate(pal: Dict[str, Any]) -> str:
    ref = f"{pal.get('fence', '')} {pal.get('shutter', '')} {pal.get('frame', '')}".lower()
    for wood in ("dark_oak", "pale_oak", "spruce", "cherry", "mangrove", "crimson", "warped", "acacia", "bamboo", "birch", "oak"):
        if wood in ref:
            return f"{wood}_fence_gate"
    return "spruce_fence_gate"


def _block_value(compiler: Any, block_name: str) -> float:
    """Resolve HSV Value V in [0, 1] via mc_architect.block_hsv without circular imports."""
    import sys as _sys
    sn = (block_name or "oak_planks").split("[", 1)[0].split(":", 1)[-1]
    mod = _sys.modules.get(getattr(compiler.__class__, "__module__", ""))
    fn = getattr(mod, "block_hsv", None) if mod is not None else None
    if callable(fn):
        return float(fn(sn)[2])
    fallback = {
        "deepslate_tiles": 0.24, "chiseled_deepslate": 0.29, "polished_blackstone": 0.22,
        "polished_deepslate": 0.33, "dark_oak_planks": 0.27, "spruce_planks": 0.45,
        "oak_planks": 0.65, "birch_planks": 0.78, "pale_oak_planks": 0.87,
        "calcite": 0.88, "white_concrete": 0.86, "white_terracotta": 0.82,
        "stone_bricks": 0.49, "smooth_stone": 0.64, "diorite": 0.78,
    }
    return fallback.get(sn, 0.55)


def _wood_stone_palette(compiler: Any) -> Dict[str, str]:
    """Return palette-locked wood & stone tokens (strictly spruce + dark_oak + deepslate for medieval/fantasy/tudor)."""
    style = str(compiler.bp.get("style", "")).lower().strip()
    pal = compiler.pal or {}
    if style in ("medieval", "fantasy", "tudor", "cottage", "nordic", ""):
        return {
            "planks": "spruce_planks",
            "dark_planks": "dark_oak_planks",
            "stairs": "spruce_stairs",
            "slab": "spruce_slab",
            "trapdoor": "spruce_trapdoor",
            "fence": "spruce_fence",
            "sign": "spruce_wall_sign",
            "log": "stripped_spruce_log",
            "dark_log": "dark_oak_log",
            "stone": "deepslate_bricks",
            "stone_alt": "cobbled_deepslate",
            "stone_stairs": "deepslate_brick_stairs",
            "stone_slab": "deepslate_brick_slab",
            "stone_wall": "deepslate_brick_wall",
            "floor": "spruce_planks",
        }
    ref = f"{pal.get('floor', '')} {pal.get('shutter', '')} {pal.get('fence', '')} {pal.get('frame', '')}".lower()
    wood = "spruce"
    for cand in ("dark_oak", "spruce", "pale_oak", "cherry", "mangrove", "crimson", "warped", "bamboo", "acacia", "birch", "oak"):
        if cand in ref:
            wood = cand
            break
    dark_wood = "dark_oak" if wood in ("spruce", "oak", "birch", "dark_oak") else wood
    return {
        "planks": f"{wood}_planks",
        "dark_planks": f"{dark_wood}_planks",
        "stairs": f"{wood}_stairs",
        "slab": f"{wood}_slab",
        "trapdoor": f"{wood}_trapdoor",
        "fence": f"{wood}_fence",
        "sign": f"{wood}_wall_sign",
        "log": f"stripped_{wood}_log",
        "dark_log": f"{dark_wood}_log",
        "stone": "deepslate_bricks",
        "stone_alt": "cobbled_deepslate",
        "stone_stairs": "deepslate_brick_stairs",
        "stone_slab": "deepslate_brick_slab",
        "stone_wall": pal.get("wall_trim", "deepslate_brick_wall"),
        "floor": pal.get("floor", f"{wood}_planks"),
    }


def _find_owner_volume(compiler: Any, x: int, y: int, z: int, hint: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    if hint is not None:
        return hint
    for ov in compiler.volumes.values():
        ox, oy, oz = ov["origin"]
        w, h, d = ov["size"]
        if ox <= x < ox + w and oy <= y < oy + h and oz <= z < oz + d:
            return ov
    return None


def _highest_connected_floor_y(compiler: Any, owner_v: Dict[str, Any]) -> Optional[int]:
    """Return the highest floor origin Y of any other volume overlapping or touching owner_v horizontally."""
    ox, oy, oz = owner_v["origin"]
    w, h, d = owner_v["size"]
    floors: List[int] = []
    for vid, ov in compiler.volumes.items():
        if vid == owner_v["id"] or ov.get("role") in ("empty", "porch"):
            continue
        vx, vy, vz = ov["origin"]
        vw, vh, vd = ov["size"]
        if vy <= oy or vy >= oy + h - 2:
            continue
        if vx - 1 <= ox + w - 1 and vx + vw >= ox and vz - 1 <= oz + d - 1 and vz + vd >= oz:
            floors.append(vy)
    return max(floors) if floors else None


# ---------------------------------------------------------------------------
# 1. Octagonal / Circular Tower Shell Builder
# ---------------------------------------------------------------------------

def build_shaped_volume_shell(compiler: Any, v: Dict[str, Any], Block: Any, AIR: Any) -> bool:
    """
    Build non-rectangular volume shells when v.get('shape') in ('octagonal', 'circular').
    Returns True if handled, False to fall back to standard rectangular shell.
    """
    shape = v.get("shape", "box")
    if shape not in ("octagonal", "circular"):
        return False

    ox, oy, oz = v["origin"]
    w, h, d = v["size"]
    fh = int(v.get("foundation_height", 2))
    wall_grad = compiler.pal["upper_wall_gradient"] if v.get("use_upper_wall") else compiler.pal["wall_gradient"]
    found_grad = compiler.pal["foundation"]
    floor_blk = Block.parse(compiler.pal["floor"])
    frame_y = Block.parse(compiler.pal["frame"])
    if "log" in frame_y.short_name:
        frame_y = frame_y.with_props(axis="y")
    beam_x = Block.parse(compiler.pal["beam"])
    beam_z = Block.parse(compiler.pal["beam"])
    if "log" in beam_x.short_name:
        beam_x = beam_x.with_props(axis="x")
        beam_z = beam_z.with_props(axis="z")

    cx = ox + (w - 1) / 2.0
    cz = oz + (d - 1) / 2.0
    rx = max(2.5, (w - 1) / 2.0)
    rz = max(2.5, (d - 1) / 2.0)
    chamfer = max(1, min(w, d) // 3)

    inside_cells: Set[Tuple[int, int]] = set()
    for x in range(ox, ox + w):
        for z in range(oz, oz + d):
            if shape == "octagonal":
                dx_edge = min(x - ox, (ox + w - 1) - x)
                dz_edge = min(z - oz, (oz + d - 1) - z)
                if dx_edge + dz_edge < chamfer:
                    continue
                inside_cells.add((x, z))
            else:
                dist = math.sqrt(((x - cx) / rx) ** 2 + ((z - cz) / rz) ** 2)
                if dist <= 1.04:
                    inside_cells.add((x, z))

    wall_cells: Set[Tuple[int, int]] = set()
    for (x, z) in inside_cells:
        if any((x + dx, z + dz) not in inside_cells for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            wall_cells.add((x, z))

    # Build floor, walls, intermediate floor slabs every 6 blocks, and chamfer ribs
    for (x, z) in inside_cells:
        is_wall = (x, z) in wall_cells
        # Corner/chamfer transition columns get protruding vertical timber ribs
        n_out = sum(1 for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (x + dx, z + dz) not in inside_cells)
        is_rib = is_wall and ((x in (ox, ox + w - 1) and z in (oz + chamfer, oz + d - 1 - chamfer)) or (z in (oz, oz + d - 1) and x in (ox + chamfer, ox + w - 1 - chamfer)))

        if is_wall and fh > 0:
            compiler.grid.set(x, oy, z, compiler._pick_gradient(found_grad, x, oy, z, oy, oy + max(1, fh)), "frame_roof")
        else:
            compiler.grid.set(x, oy, z, floor_blk, "wall")

        for y in range(oy + 1, oy + h):
            if is_wall:
                if is_rib and y >= oy + fh:
                    compiler.grid.set(x, y, z, frame_y, "frame_roof")
                elif y < oy + fh:
                    compiler.grid.set(x, y, z, compiler._pick_gradient(found_grad, x, y, z, oy, oy + fh), "frame_roof")
                elif (y - oy) % 6 == 0 and y < oy + h - 1:
                    compiler.grid.set(x, y, z, beam_x if abs(z - cz) >= abs(x - cx) else beam_z, "frame_roof")
                else:
                    compiler.grid.set(x, y, z, compiler._pick_gradient(wall_grad, x, y, z, oy + fh, oy + h - 1), "wall")
            else:
                if (y - oy) % 6 == 0 and y < oy + h - 2:
                    compiler.grid.set(x, y, z, floor_blk, "wall")
                elif not compiler.grid.has(x, y, z):
                    compiler.grid.set(x, y, z, AIR)

        # Top deck / beam ring
        compiler.grid.set(x, oy + h, z, frame_y if is_wall else floor_blk, "frame_roof" if is_wall else "wall")

    # External buttress plinths around base of octagonal/circular tower
    wall_trim = Block.parse(compiler.pal.get("wall_trim", "deepslate_brick_wall"))
    corbel = Block.parse(compiler.pal.get("corbel", "dark_oak_stairs"))
    for (x, z) in wall_cells:
        n_out = sum(1 for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (x + dx, z + dz) not in inside_cells)
        if n_out >= 2:
            for dx, dz, f_in in ((1, 0, "west"), (-1, 0, "east"), (0, 1, "north"), (0, -1, "south")):
                nx, nz = x + dx, z + dz
                if (nx, nz) not in inside_cells and not compiler._inside_other_volume(nx, oy + 2, nz, v["id"]):
                    compiler.grid.set(nx, oy, nz, Block.parse(found_grad[0]), "frame_roof")
                    for by in range(oy + 1, oy + min(fh, 3)):
                        compiler.grid.set(nx, by, nz, wall_trim, "frame_roof")
                    compiler.grid.set(nx, oy + min(fh, 3), nz, corbel.with_props(facing=f_in, half="bottom"), "frame_roof")
                    # Top eave corbel bracket
                    compiler.grid.set(nx, oy + h - 1, nz, corbel.with_props(facing=f_in, half="top"), "frame_roof")
                    break

    return True


# ---------------------------------------------------------------------------
# 2. CSG Volume Intersection Cleanup (Zero Interior Wall Collisions & Zero Floating Debris)
# ---------------------------------------------------------------------------

def cleanup_csg_intersections(compiler: Any, AIR: Any) -> Dict[str, int]:
    """
    Carves out redundant interior wall/roof blocks where two same-level or overlapping
    volumes intersect, so rooms flow together cleanly instead of colliding.
    """
    vols = list(compiler.volumes.values())
    carved = 0
    if len(vols) < 2:
        return {"csg_blocks_carved": 0}

    # Build strict interior AABB for every volume (excluding floor oy and ceiling oy+h)
    interiors = []
    for v in vols:
        if v.get("shape", "box") in ("octagonal", "circular"):
            continue
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        interiors.append((v["id"], ox + 1, oy + 1, oz + 1, ox + w - 2, oy + h - 1, oz + d - 2))

    # Any wall/roof block sitting strictly inside ANOTHER volume's interior (when both share floor level) is carved out
    for i, v1 in enumerate(vols):
        ox1, oy1, oz1 = v1["origin"]
        w1, h1, d1 = v1["size"]
        for j, v2 in enumerate(vols):
            if i == j:
                continue
            ox2, oy2, oz2 = v2["origin"]
            w2, h2, d2 = v2["size"]
            # Check if v1 and v2 overlap horizontally and share the same floor level (within 1 block)
            if abs(oy1 - oy2) > 1:
                continue
            ix0, ix1 = max(ox1, ox2), min(ox1 + w1 - 1, ox2 + w2 - 1)
            iz0, iz1 = max(oz1, oz2), min(oz1 + d1 - 1, oz2 + d2 - 1)
            if ix0 >= ix1 or iz0 >= iz1:
                continue
            y_lo = max(oy1, oy2) + 1
            y_hi = min(oy1 + h1, oy2 + h2) - 1
            for x in range(ix0, ix1 + 1):
                for z in range(iz0, iz1 + 1):
                    # v18: Shape-aware strict interior test so octagonal/circular clipped corners NEVER open sky slits!
                    def _strictly_inside(vol, px, pz):
                        vox, voy, voz = vol["origin"]
                        vw, vh, vd = vol["size"]
                        if not (vox < px < vox + vw - 1 and voz < pz < voz + vd - 1):
                            return False
                        shp = vol.get("shape", "box")
                        if shp in ("octagonal", "circular"):
                            cx_v = vox + (vw - 1) / 2.0
                            cz_v = voz + (vd - 1) / 2.0
                            rx_v = max(1.0, (vw - 1) / 2.0)
                            rz_v = max(1.0, (vd - 1) / 2.0)
                            nx = abs(px - cx_v) / rx_v
                            nz = abs(pz - cz_v) / rz_v
                            if shp == "octagonal":
                                return (nx + nz) < 1.25 and nx < 0.95 and nz < 0.95
                            return (nx * nx + nz * nz) < 0.82
                        return True
                    in_v1 = _strictly_inside(v1, x, z)
                    in_v2 = _strictly_inside(v2, x, z)
                    if not (in_v1 and in_v2):
                        # Only carve wall if the point is genuinely enclosed by BOTH volumes (prevents exterior sky slits!)
                        if not ((in_v1 and (ox2 <= x <= ox2 + w2 - 1 and oz2 <= z <= oz2 + d2 - 1) and v2.get("shape", "box") == "box") or (in_v2 and (ox1 <= x <= ox1 + w1 - 1 and oz1 <= z <= oz1 + d1 - 1) and v1.get("shape", "box") == "box")):
                            continue
                    for y in range(y_lo, y_hi):
                        blk = compiler.grid.get(x, y, z)
                        if blk != AIR and "stairs" not in blk.short_name and "door" not in blk.short_name:
                            if y < y_hi - 1:
                                compiler.grid.set(x, y, z, AIR)
                                carved += 1

    return {"csg_blocks_carved": carved}


def prune_floating_debris(compiler: Any, AIR: Any) -> int:
    """Remove small disconnected floating clusters (e.g. overhanging leaf/roof fragments) via 6-connected BFS."""
    from collections import deque
    coords = set(compiler.grid.blocks.keys())
    if not coords:
        return 0
    min_y = min(c[1] for c in coords)
    grounded = {c for c in coords if c[1] <= min_y + 1}
    visited = set(grounded)
    q = deque(grounded)
    while q:
        cx, cy, cz = q.popleft()
        for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
            nb = (cx + dx, cy + dy, cz + dz)
            if nb in coords and nb not in visited:
                visited.add(nb)
                q.append(nb)
    floating = coords - visited
    pruned = 0
    for pos in floating:
        # Only prune small debris (leaves, carpets, stray slabs/stairs) not intentionally placed crystals
        sn = compiler.grid.get(*pos).short_name
        if "amethyst" in sn or "sea_lantern" in sn or "beacon" in sn:
            continue
        compiler.grid.set(*pos, AIR)
        pruned += 1
    return pruned


def enforce_walkway_headroom(compiler: Any, AIR: Any) -> int:
    """v17: Unconditionally clear stair_headroom (beams, roof tiles, planks, walls) + strip foliage on walkways."""
    cleared = 0
    stair_hr = getattr(compiler, "stair_headroom", set())
    for (hx, hy, hz) in list(stair_hr):
        blk = compiler.grid.get(hx, hy, hz)
        if blk.short_name != "air":
            compiler.grid.set(hx, hy, hz, AIR)
            cleared += 1
    for (wx, wy, wz) in list(compiler.protected_walkways):
        blk = compiler.grid.get(wx, wy, wz)
        sn = blk.short_name
        if sn == "air":
            continue
        # Never delete actual stair treads, slabs, doors, carpets, or floor planks — only obstructions!
        if any(k in sn for k in ("leaves", "moss_carpet", "moss_block", "vine", "cobweb", "flower_pot", "potted_")):
            compiler.grid.set(wx, wy, wz, AIR)
            cleared += 1
    return cleared


# ---------------------------------------------------------------------------
# 3. Advanced 3D Details: Bay Window, Rose Window, Spiral/L Stairs, Flying Buttress
# ---------------------------------------------------------------------------

def build_v14_detail(compiler: Any, detail: Dict[str, Any], Block: Any, AIR: Any) -> bool:
    """Handle v14 architectural details. Returns True if handled."""
    kind = detail.get("kind", "")
    v = compiler.volumes.get(detail.get("volume_id", ""))

    if kind == "bay_window" and v:
        # Zeeno-style visually rounded 3D bay window:
        #   corners = wall post + glass_pane, center = full_block + full glass block
        #   both interior and exterior windowsills + potted plants!
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        wall = detail.get("wall", "south")
        bw = max(3, int(detail.get("width", 5)))
        if bw % 2 == 0:
            bw += 1
        y_base = oy + int(detail.get("y_offset", 1))
        bh = int(detail.get("height", 3))
        offset = int(detail.get("offset", 0))
        half = bw // 2

        glass_full_sn, glass_pane_sn = _glass_pair(compiler.pal.get("glass", "glass_pane"))
        glass_full = Block.parse(glass_full_sn)
        glass_pane = Block.parse(glass_pane_sn)
        wall_post = Block.parse(compiler.pal.get("wall_trim", "stone_brick_wall"))
        corbel = Block.parse(compiler.pal["corbel"])
        roof_st = Block.parse(compiler.pal["roof_trim"])
        roof_sl = Block.parse(compiler.pal["roof_trim_slab"])
        floor_blk = Block.parse(compiler.pal["floor"])
        wall_blk = Block.parse(compiler.pal.get("upper_wall_gradient", compiler.pal["wall_gradient"])[1])
        style_s = compiler.bp.get("style", "")

        def _bw_coord(u: int, yy: int, dp: int) -> Tuple[int, int, int]:
            if wall in ("south", "north"):
                cx_b = ox + w // 2 + offset
                zw = (oz + d - 1) if wall == "south" else oz
                dz_b = 1 if wall == "south" else -1
                return (cx_b + u, yy, zw + dp * dz_b)
            cz_b = oz + d // 2 + offset
            xw = (ox + w - 1) if wall == "east" else ox
            dx_b = 1 if wall == "east" else -1
            return (xw + dp * dx_b, yy, cz_b + u)

        in_dir = {"south": "north", "north": "south", "east": "west", "west": "east"}.get(wall, "north")
        for u in range(-half, half + 1):
            is_corner = abs(u) == half
            is_subcorner = (half >= 2 and abs(u) == half - 1)
            for dy in range(bh):
                if not is_corner:
                    compiler.grid.set(*_bw_coord(u, y_base + dy, 0), AIR)
            compiler.grid.set(*_bw_coord(u, y_base - 1, 1), corbel.with_props(facing=in_dir, half="top"), "frame_roof")
            compiler.grid.set(*_bw_coord(u, y_base - 1, 2), roof_sl.with_props(type="top"), "frame_roof")
            compiler.grid.set(*_bw_coord(u, y_base, 1), floor_blk, "wall")
            for dy in range(bh):
                yy = y_base + dy
                if is_corner:
                    compiler.grid.set(*_bw_coord(u, yy, 1), wall_post if dy == 0 else glass_pane, "frame_roof" if dy == 0 else "accent")
                    compiler.grid.set(*_bw_coord(u, yy, 2), wall_post, "frame_roof")
                elif is_subcorner:
                    compiler.grid.set(*_bw_coord(u, yy, 1), AIR)
                    compiler.grid.set(*_bw_coord(u, yy, 2), wall_blk if dy == 0 else glass_pane, "wall" if dy == 0 else "accent")
                else:
                    compiler.grid.set(*_bw_coord(u, yy, 1), AIR)
                    compiler.grid.set(*_bw_coord(u, yy, 2), wall_blk if dy == 0 else glass_full, "wall" if dy == 0 else "accent")
            ext_sill = _bw_coord(u, y_base, 3)
            if not is_corner:
                compiler.grid.set(*ext_sill, roof_sl.with_props(type="top"), "frame_roof")
                if u == 0 or (half >= 2 and abs(u) == half - 1):
                    compiler.grid.set(*_bw_coord(u, y_base + 1, 3), Block.parse(_pick_potted(*ext_sill, compiler.seed, style_s)), "accent")
            compiler.grid.set(*_bw_coord(u, y_base + bh, 2), roof_st.with_props(facing=in_dir, half="bottom"), "frame_roof")
            compiler.grid.set(*_bw_coord(u, y_base + bh + 1, 1), roof_sl.with_props(type="bottom"), "frame_roof")
        for u in range(-half + 1, half):
            compiler.grid.set(*_bw_coord(u, y_base, 1), roof_sl.with_props(type="bottom"), "accent")
            if u == -half + 1:
                sp = _bw_coord(u, y_base + 1, 1)
                compiler.grid.set(*sp, Block.parse(_pick_potted(*sp, compiler.seed + 7, style_s)), "accent")
        return True

    if kind == "rose_window" and v:
        # 5x5 Gothic circular rose stained-glass window with stone/stair tracery!
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        wall = detail.get("wall", "south")
        y_c = oy + int(detail.get("y_offset", max(3, h - 2)))
        offset = int(detail.get("offset", 0))
        glass = Block.parse(detail.get("glass", compiler.pal["glass"]))
        accent_glass = Block.parse(detail.get("accent_glass", "purple_stained_glass_pane"))
        trim = Block.parse(compiler.pal.get("wall_trim", "deepslate_brick_wall"))
        st = Block.parse(compiler.pal["corbel"])

        pattern = [
            (-1, 2, "t"), (0, 2, "g"), (1, 2, "t"),
            (-2, 1, "t"), (-1, 1, "g"), (0, 1, "a"), (1, 1, "g"), (2, 1, "t"),
            (-2, 0, "g"), (-1, 0, "a"), (0, 0, "c"), (1, 0, "a"), (2, 0, "g"),
            (-2, -1, "t"), (-1, -1, "g"), (0, -1, "a"), (1, -1, "g"), (2, -1, "t"),
            (-1, -2, "t"), (0, -2, "g"), (1, -2, "t"),
        ]
        for du, dv, code in pattern:
            blk = trim if code == "t" else (Block.parse("sea_lantern") if code == "c" else (accent_glass if code == "a" else glass))
            if wall in ("south", "north"):
                cx = ox + w // 2 + offset
                zz = (oz + d - 1) if wall == "south" else oz
                compiler.grid.set(cx + du, y_c + dv, zz, blk, "accent")
            else:
                cz = oz + d // 2 + offset
                xx = (ox + w - 1) if wall == "east" else ox
                compiler.grid.set(xx, y_c + dv, cz + du, blk, "accent")
        return True

    if kind == "spiral_stairs":
        # Winding 3x3 spiral staircase around a central pillar — strictly capped below roof/sky!
        if detail.get("pos"):
            cx, y0, cz = detail["pos"]
        elif v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            cx, y0, cz = ox + w // 2, oy + 1, oz + d // 2
        else:
            return True
        owner_v = _find_owner_volume(compiler, cx, y0, cz, v)
        wp = _wood_stone_palette(compiler)
        if owner_v is not None:
            o_oy = owner_v["origin"][1]
            o_h = owner_v["size"][1]
            max_ceil_y = o_oy + o_h - 1
            hi_floor = _highest_connected_floor_y(compiler, owner_v)
            if hi_floor is not None:
                max_top_y = min(o_oy + o_h - 3, hi_floor + 1)
            else:
                max_top_y = o_oy + max(2, o_h - 4)
            default_h = max(2, max_top_y - y0)
            requested_h = int(detail.get("height", default_h))
            height = max(2, min(requested_h, max_top_y - y0))
        else:
            max_ceil_y = y0 + int(detail.get("height", 6)) + 3
            height = max(2, int(detail.get("height", 6)))

        pillar = Block.parse(compiler.pal.get("frame", wp["dark_log"]))
        if "log" in pillar.short_name:
            pillar = pillar.with_props(axis="y")
        slab = Block.parse(wp["slab"])
        fence = Block.parse(wp["fence"])
        floor_b = Block.parse(wp["floor"])
        ring = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]

        stair_hr = getattr(compiler, "stair_headroom", set())
        tread_cells = set()
        top_y = y0 + height
        pillar_top_dy = max(0, min(height + 2, (max_ceil_y - 1) - y0))
        for dy in range(pillar_top_dy + 1):
            compiler.grid.set(cx, y0 + dy, cz, pillar, "frame_roof")
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if not (dx == 0 and dz == 0) and (y0 + dy) < max_ceil_y:
                        compiler.grid.set(cx + dx, y0 + dy, cz + dz, AIR)
                        compiler.protected_walkways.add((cx + dx, y0 + dy, cz + dz))
                        stair_hr.add((cx + dx, y0 + dy, cz + dz))
        # Place ascending spiral half-slabs (2 steps per vertical block for smooth walking)
        for step_i in range(height * 2):
            dx, dz = ring[step_i % len(ring)]
            wy = y0 + (step_i // 2)
            if wy > top_y or wy >= max_ceil_y:
                break
            stype = "bottom" if (step_i % 2 == 0) else "top"
            compiler.grid.set(cx + dx, wy, cz + dz, slab.with_props(type=stype), "frame_roof")
            tread_cells.add((cx + dx, wy, cz + dz))
            stair_hr.discard((cx + dx, wy, cz + dz))
        # Clear top landing headroom strictly BELOW tower ceiling/roof (never cut a hole to the sky!)
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if not (dx == 0 and dz == 0):
                    for hy in range(0, 4):
                        cy_h = top_y + hy
                        if cy_h >= max_ceil_y:
                            continue
                        pos_h = (cx + dx, cy_h, cz + dz)
                        if pos_h not in tread_cells:
                            compiler.grid.set(*pos_h, AIR)
                            compiler.protected_walkways.add(pos_h)
                            stair_hr.add(pos_h)
        # Ensure solid ceiling/roof cap remains above the stairwell so the tower never opens into the sky
        if owner_v is not None:
            cap_y = owner_v["origin"][1] + owner_v["size"][1]
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if compiler.grid.get(cx + dx, cap_y, cz + dz) == AIR:
                        compiler.grid.set(cx + dx, cap_y, cz + dz, floor_b, "frame_roof")
        # Auto-carve clean 2x3 doorway exits at ground floor + every connected floor level <= top_y
        check_levels = {y0, top_y}
        for fl in range(5, height, 6):
            check_levels.add(y0 + fl)
        for ov in compiler.volumes.values():
            if owner_v and ov["id"] == owner_v["id"]:
                continue
            ov_floor = ov["origin"][1] + 1
            if y0 <= ov_floor <= top_y + 1:
                check_levels.add(ov_floor)
        for lvl_y in sorted(check_levels):
            for ex, ez in ((2, 0), (-2, 0), (0, 2), (0, -2)):
                tx, tz = cx + ex, cz + ez
                for ov in compiler.volumes.values():
                    if owner_v and ov["id"] == owner_v["id"]:
                        continue
                    vox, voy, voz = ov["origin"]
                    vw, vh, vd = ov["size"]
                    if vox <= tx < vox + vw and voz <= tz < voz + vd and voy <= lvl_y <= voy + 2:
                        mx, mz = cx + (ex // 2), cz + (ez // 2)
                        for hy in range(0, 3):
                            cy_e = voy + 1 + hy
                            if cy_e >= voy + vh - 1:
                                continue
                            for ax, az in ((mx, mz), (tx, tz)):
                                pos_e = (ax, cy_e, az)
                                compiler.grid.set(*pos_e, AIR)
                                compiler.protected_walkways.add(pos_e)
                                stair_hr.add(pos_e)
                                if hasattr(compiler, "protected_zones"):
                                    compiler.protected_zones.add(pos_e)
                        break
        # Add safety fence railing around top landing where no exit was carved
        for dx, dz in [(-1, -1), (0, -1), (1, -1), (-1, 0)]:
            if top_y < max_ceil_y and (cx + dx, top_y, cz + dz) not in stair_hr and not compiler.grid.has(cx + dx, top_y, cz + dz):
                compiler.grid.set(cx + dx, top_y, cz + dz, fence, "frame_roof")
        return True

    if kind == "l_stairs":
        # v17 L-shaped staircase strictly clamped to target_floor_y and below top ceiling
        px, py, pz = detail["pos"]
        h_total = int(detail.get("height", 5))
        owner_v = _find_owner_volume(compiler, px, py, pz, v)
        wp = _wood_stone_palette(compiler)
        max_ceil_y = py + h_total + 4
        cap_y = None
        if owner_v is not None:
            o_oy, o_h = owner_v["origin"][1], owner_v["size"][1]
            hi_floor = _highest_connected_floor_y(compiler, owner_v)
            if hi_floor is not None:
                target_floor_y = hi_floor
                uv = max(
                    (ov for ov in compiler.volumes.values() if ov["origin"][1] == hi_floor and ov["id"] != owner_v["id"]),
                    key=lambda u: u["size"][1],
                    default=owner_v,
                )
                max_ceil_y = uv["origin"][1] + uv["size"][1] - 1
                cap_y = uv["origin"][1] + uv["size"][1]
            else:
                target_floor_y = o_oy + o_h - 3
                max_ceil_y = o_oy + o_h - 1
                cap_y = o_oy + o_h
            h_total = max(2, min(h_total, target_floor_y - py + 1))
        leg1 = max(1, h_total // 2)
        leg2 = max(1, h_total - leg1)
        facing1 = detail.get("facing", detail.get("wall", "east")).lower()
        dvecs = {"east": (1, 0), "west": (-1, 0), "south": (0, 1), "north": (0, -1)}
        if facing1 not in dvecs:
            facing1 = "east"
        turn_dir = detail.get("turn", "right").lower()
        facing2 = _rot_dir(facing1, 1 if turn_dir != "left" else 3)
        dx1, dz1 = dvecs[facing1]
        dx2, dz2 = dvecs[facing2]
        st = Block.parse(wp["stairs"])
        floor_b = Block.parse(wp["floor"])
        stair_hr = getattr(compiler, "stair_headroom", set())
        touched_xz: Set[Tuple[int, int]] = set()
        for i in range(leg1):
            sx, sy, sz = px + i * dx1, py + i, pz + i * dz1
            compiler.grid.set(sx, sy, sz, st.with_props(facing=facing1, half="bottom"), "frame_roof")
            touched_xz.add((sx, sz))
            stair_hr.discard((sx, sy, sz))
            for hy in range(1, 4):
                if sy + hy >= max_ceil_y:
                    continue
                pos_h = (sx, sy + hy, sz)
                compiler.grid.set(*pos_h, AIR)
                compiler.protected_walkways.add(pos_h)
                stair_hr.add(pos_h)
            compiler.protected_walkways.add((sx, sy, sz))
        lx, ly, lz = px + leg1 * dx1, py + leg1 - 1, pz + leg1 * dz1
        compiler.grid.set(lx, ly, lz, floor_b, "frame_roof")
        touched_xz.add((lx, lz))
        stair_hr.discard((lx, ly, lz))
        for hy in range(1, 4):
            if ly + hy >= max_ceil_y:
                continue
            pos_h = (lx, ly + hy, lz)
            compiler.grid.set(*pos_h, AIR)
            compiler.protected_walkways.add(pos_h)
            stair_hr.add(pos_h)
        for j in range(1, leg2 + 1):
            sx, sy, sz = lx + j * dx2, ly + j, lz + j * dz2
            if sy >= max_ceil_y:
                break
            compiler.grid.set(sx, sy, sz, st.with_props(facing=facing2, half="bottom"), "frame_roof")
            touched_xz.add((sx, sz))
            stair_hr.discard((sx, sy, sz))
            for hy in range(1, 4):
                if sy + hy >= max_ceil_y:
                    continue
                pos_h = (sx, sy + hy, sz)
                compiler.grid.set(*pos_h, AIR)
                compiler.protected_walkways.add(pos_h)
                stair_hr.add(pos_h)
            compiler.protected_walkways.add((sx, sy, sz))
        # Ensure clean landing floor & capped headroom at top exit
        ex, ey, ez = lx + (leg2 + 1) * dx2, min(ly + leg2, max_ceil_y - 2), lz + (leg2 + 1) * dz2
        if not compiler.grid.has(ex, ey, ez):
            compiler.grid.set(ex, ey, ez, floor_b, "wall")
        for extra in (0, 1):
            touched_xz.add((ex + extra * dx2, ez + extra * dz2))
            for hy in range(1, 4):
                if ey + hy >= max_ceil_y:
                    continue
                pos_e = (ex + extra * dx2, ey + hy, ez + extra * dz2)
                compiler.grid.set(*pos_e, AIR)
                compiler.protected_walkways.add(pos_e)
                stair_hr.add(pos_e)
        if cap_y is not None:
            for (cx_t, cz_t) in touched_xz:
                if compiler.grid.get(cx_t, cap_y, cz_t) == AIR:
                    compiler.grid.set(cx_t, cap_y, cz_t, floor_b, "frame_roof")
        return True

    if kind == "flying_buttress" and v:
        # Gothic stepped stone arch buttress (all 4 walls: north, south, east, west)
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        wall = detail.get("wall", "west")
        wall_blk = Block.parse(compiler.pal.get("wall_trim", "deepslate_brick_wall"))
        found_blk = Block.parse(compiler.pal["foundation"][0])
        st = Block.parse(compiler.pal["corbel"])
        if wall in ("west", "east"):
            dx_out = -1 if wall == "west" else 1
            x_base = ox if wall == "west" else (ox + w - 1)
            f_in = "east" if wall == "west" else "west"
            for pz in (oz + 2, oz + d - 3):
                px = x_base + dx_out * 3
                for y in range(oy, oy + h - 1):
                    compiler.grid.set(px, y, pz, found_blk if y < oy + 3 else wall_blk, "frame_roof")
                compiler.grid.set(px, oy + h - 1, pz, st.with_props(facing=f_in, half="bottom"), "frame_roof")
                compiler.grid.set(x_base + dx_out * 2, oy + h - 2, pz, st.with_props(facing=f_in, half="top"), "frame_roof")
                compiler.grid.set(x_base + dx_out * 1, oy + h - 1, pz, st.with_props(facing=f_in, half="top"), "frame_roof")
        elif wall in ("north", "south"):
            dz_out = -1 if wall == "north" else 1
            z_base = oz if wall == "north" else (oz + d - 1)
            f_in = "south" if wall == "north" else "north"
            for px in (ox + 2, ox + w - 3):
                pz = z_base + dz_out * 3
                for y in range(oy, oy + h - 1):
                    compiler.grid.set(px, y, pz, found_blk if y < oy + 3 else wall_blk, "frame_roof")
                compiler.grid.set(px, oy + h - 1, pz, st.with_props(facing=f_in, half="bottom"), "frame_roof")
                compiler.grid.set(px, oy + h - 2, z_base + dz_out * 2, st.with_props(facing=f_in, half="top"), "frame_roof")
                compiler.grid.set(px, oy + h - 1, z_base + dz_out * 1, st.with_props(facing=f_in, half="top"), "frame_roof")
        return True

    if kind == "bridge":
        # v17+ Style-aware Arch Bridge: linear y0->y1 interpolation + parabolic arch, tapered piers & stair ramps!
        x0, y0, z0 = detail.get("from", [0, 0, 0])
        x1, y1, z1 = detail.get("to", [10, 0, 0])
        bw = max(3, int(detail.get("width", 5)))
        half_w = bw // 2
        along_x = abs(x1 - x0) >= abs(z1 - z0)
        span = max(4, abs(x1 - x0) if along_x else abs(z1 - z0))
        arch_h = max(1, int(detail.get("arch_height", max(1, span // 5))))
        ramp_drop = int(detail.get("ramp_drop", 3))
        st_name = str(compiler.bp.get("style", "")).lower().strip()
        if st_name in ("cyberpunk", "scifi", "sci-fi", "futuristic", "expressionist", "modern", "brutalist"):
            stone_g = ["polished_blackstone_bricks", "polished_deepslate", "deepslate_tiles"]
            wall_b = Block.parse(compiler.pal.get("wall_trim", "polished_blackstone_wall"))
            gate_b = Block.parse("iron_bars")
            plank_b = Block.parse(compiler.pal.get("floor", "deepslate_tiles"))
            log_b = Block.parse("polished_deepslate")
            under_deck_b = Block.parse("polished_blackstone_bricks")
            arch_st = Block.parse("polished_blackstone_brick_stairs")
            ramp_st = Block.parse("polished_blackstone_stairs")
            bridge_light = "end_rod[facing=up]"
            use_gate_props = False
        elif st_name in ("desert", "sandstone", "arabian", "egyptian"):
            stone_g = ["sandstone", "cut_sandstone", "smooth_sandstone"]
            wall_b = Block.parse("sandstone_wall")
            gate_b = Block.parse("acacia_fence_gate")
            plank_b = Block.parse(compiler.pal.get("floor", "smooth_sandstone"))
            log_b = Block.parse("cut_sandstone")
            under_deck_b = Block.parse("sandstone")
            arch_st = Block.parse("sandstone_stairs")
            ramp_st = Block.parse("sandstone_stairs")
            bridge_light = "lantern[hanging=false]"
            use_gate_props = True
        elif st_name in ("japanese", "cherry", "eastern"):
            stone_g = ["stone_bricks", "andesite", "cobbled_deepslate"]
            wall_b = Block.parse("stone_brick_wall")
            gate_b = Block.parse("dark_oak_fence_gate")
            plank_b = Block.parse(compiler.pal.get("floor", "dark_oak_planks"))
            log_b = Block.parse("stripped_dark_oak_log").with_props(axis="z" if along_x else "x")
            under_deck_b = Block.parse("dark_oak_planks")
            arch_st = Block.parse("stone_brick_stairs")
            ramp_st = Block.parse("dark_oak_stairs")
            bridge_light = "lantern[hanging=false]"
            use_gate_props = True
        else:
            stone_g = ["stone_bricks", "cobblestone", "andesite", "mossy_stone_bricks"]
            wall_b = Block.parse(compiler.pal.get("wall_trim", "stone_brick_wall"))
            gate_b = Block.parse("spruce_fence_gate")
            plank_b = Block.parse(compiler.pal.get("floor", "spruce_planks"))
            log_b = Block.parse("stripped_spruce_log").with_props(axis="z" if along_x else "x")
            under_deck_b = plank_b
            arch_st = Block.parse("stone_brick_stairs")
            ramp_st = Block.parse(compiler.pal.get("roof_field", "spruce_stairs"))
            bridge_light = "lantern[hanging=false]"
            use_gate_props = True

        stair_hr = getattr(compiler, "stair_headroom", set())
        min_x, min_z = min(x0, x1), min(z0, z1)
        # Keep endpoint y aligned with x0->x1 (or z0->z1) travel direction
        start_y = y0 if ((along_x and x0 <= x1) or (not along_x and z0 <= z1)) else y1
        end_y = y1 if start_y == y0 else y0
        pier_bottom_y = min(y0, y1) - max(4, ramp_drop + 1)

        def _near_volume(px: int, pz: int) -> bool:
            for ov in compiler.volumes.values():
                vox, voy, voz = ov["origin"]
                vw, vh, vd = ov["size"]
                if vox - 3 <= px <= vox + vw + 2 and voz - 3 <= pz <= voz + vd + 2:
                    return True
            return False

        for i in range(span + 1):
            t = i / max(1, span)
            base_y = start_y + (end_y - start_y) * t
            dy = int(round(4.0 * t * (1.0 - t) * arch_h))
            yc = int(round(base_y)) + dy
            for w_off in range(-half_w, half_w + 1):
                xx = (min_x + i) if along_x else (x0 + w_off)
                zz = (z0 + w_off) if along_x else (min_z + i)
                is_edge = abs(w_off) == half_w
                if is_edge:
                    deck = Block.parse(stone_g[(xx + zz) % len(stone_g)])
                else:
                    deck = log_b if (i % 3 == 0 and abs(w_off) < half_w) else plank_b
                compiler.grid.set(xx, yc, zz, deck, "frame_roof")
                under_b = Block.parse(stone_g[(xx + yc) % len(stone_g)]) if is_edge else under_deck_b
                compiler.grid.set(xx, yc - 1, zz, under_b, "frame_roof")
                if dy > 0:
                    compiler.grid.set(xx, yc - 2, zz, Block.parse(stone_g[(xx + zz) % len(stone_g)]), "frame_roof")
                if not is_edge:
                    for hy in (1, 2, 3):
                        compiler.grid.set(xx, yc + hy, zz, AIR)
                        compiler.protected_walkways.add((xx, yc + hy, zz))
                        stair_hr.add((xx, yc + hy, zz))
                if is_edge:
                    if 1 <= i <= span - 1:
                        arch_dir = ("east" if i < span / 2 else "west") if along_x else ("south" if i < span / 2 else "north")
                        compiler.grid.set(xx, yc - 2, zz, arch_st.with_props(facing=arch_dir, half="top"), "frame_roof")
                    if i in (0, span) or (span >= 10 and i == span // 2):
                        for py in range(pier_bottom_y, yc):
                            compiler.grid.set(xx, py, zz, Block.parse(stone_g[(xx + py) % len(stone_g)]), "frame_roof")
                    if i % 2 == 0:
                        compiler.grid.set(xx, yc + 1, zz, wall_b, "frame_roof")
                        if i in (0, span // 2, span):
                            compiler.grid.set(xx, yc + 2, zz, Block.parse(bridge_light), "accent")
                    else:
                        if use_gate_props:
                            g_dir = "north" if along_x else "east"
                            compiler.grid.set(xx, yc + 1, zz, gate_b.with_props(facing=g_dir, open="false"), "accent")
                        else:
                            compiler.grid.set(xx, yc + 1, zz, gate_b, "accent")

        # Smooth stair ramps descending to ground on any outer end NOT attached to a building/porch
        for end_idx, step_sign, end_y_val in ((0, -1, start_y), (span, 1, end_y)):
            ex_check = (min_x + end_idx + step_sign) if along_x else x0
            ez_check = z0 if along_x else (min_z + end_idx + step_sign)
            if _near_volume(ex_check, ez_check):
                continue
            st_face = ("east" if step_sign < 0 else "west") if along_x else ("south" if step_sign < 0 else "north")
            for r_step in range(1, ramp_drop + 1):
                ry = end_y_val - r_step
                for w_off in range(-half_w, half_w + 1):
                    rx_p = (min_x + end_idx + step_sign * r_step) if along_x else (x0 + w_off)
                    rz_p = (z0 + w_off) if along_x else (min_z + end_idx + step_sign * r_step)
                    is_edge = abs(w_off) == half_w
                    for sy in range(end_y_val - ramp_drop - 1, ry):
                        compiler.grid.set(rx_p, sy, rz_p, Block.parse(stone_g[(rx_p + sy) % len(stone_g)]), "frame_roof")
                    if is_edge:
                        compiler.grid.set(rx_p, ry, rz_p, Block.parse(stone_g[0]), "frame_roof")
                        compiler.grid.set(rx_p, ry + 1, rz_p, wall_b, "frame_roof")
                    else:
                        compiler.grid.set(rx_p, ry, rz_p, ramp_st.with_props(facing=st_face, half="bottom"), "frame_roof")
                        for hy in (1, 2, 3):
                            compiler.grid.set(rx_p, ry + hy, rz_p, AIR)
                            stair_hr.add((rx_p, ry + hy, rz_p))
        return True

    if kind == "hillside_terrace":
        # v17 Organic Noisy Stratified Hillside: SOLID foundation under all volumes (zero hollow underbelly!) + boulders & shrubs!
        cx, cy, cz = detail.get("center", [12, 0, 12])
        rx = int(detail.get("rx", 16))
        rz = int(detail.get("rz", 14))
        max_drop = int(detail.get("depth", 5))
        stair_hr = getattr(compiler, "stair_headroom", set())
        base_y = cy - max_drop

        # 1. Guarantee solid stone/deepslate sub-foundation ONLY beneath ground-level volumes (never inside lower stories!)
        for ov in compiler.volumes.values():
            vox, voy, voz = ov["origin"]
            vw, vh, vd = ov["size"]
            top_fill = min(voy, cy)
            if top_fill > base_y:
                for fx in range(vox, vox + vw):
                    for fz in range(voz, voz + vd):
                        for fy in range(base_y, top_fill):
                            # Never fill inside another lower-story volume!
                            in_lower_room = any(
                                o2["origin"][0] <= fx < o2["origin"][0] + o2["size"][0]
                                and o2["origin"][1] <= fy < o2["origin"][1] + o2["size"][1]
                                and o2["origin"][2] <= fz < o2["origin"][2] + o2["size"][2]
                                for o2 in compiler.volumes.values()
                            )
                            if not in_lower_room and not compiler.grid.has(fx, fy, fz):
                                fblk = "cobbled_deepslate" if fy <= base_y + 1 else ("stone_bricks" if (fx + fz + fy) % 3 == 0 else "cobblestone")
                                compiler.grid.set(fx, fy, fz, Block.parse(fblk), "wall")

        # 2. Organic multi-octave noisy hillside contour around the buildings
        for dx in range(-rx - 2, rx + 3):
            for dz in range(-rz - 2, rz + 3):
                x, z = cx + dx, cz + dz
                # Deterministic multi-frequency organic noise breaks up artificial oval symmetry
                noise = (
                    0.15 * math.sin(x * 0.21 + z * 0.17)
                    + 0.10 * math.cos(x * 0.37 - z * 0.29)
                    + 0.06 * math.sin((x - z) * 0.53)
                )
                nd = math.sqrt((dx / max(1, rx)) ** 2 + (dz / max(1, rz)) ** 2) + noise
                if nd > 1.05:
                    continue
                edge_drop = int(max(0.0, (nd - 0.48) / 0.57) * max_drop)
                top_y = cy - edge_drop
                # Inside a building footprint: never overwrite interior above floor
                in_vol = any(
                    ov["origin"][0] <= x < ov["origin"][0] + ov["size"][0]
                    and ov["origin"][2] <= z < ov["origin"][2] + ov["size"][2]
                    for ov in compiler.volumes.values()
                )
                if in_vol:
                    continue
                for y in range(base_y, top_y + 1):
                    if y == top_y:
                        hval = (x * 73 + z * 37) % 11
                        blk = "moss_block" if hval in (0, 1) else ("coarse_dirt" if hval == 2 else "grass_block")
                    elif y == top_y - 1:
                        blk = "dirt" if edge_drop == 0 else ("tuff" if (x + z) % 2 == 0 else "andesite")
                    elif y >= top_y - 3:
                        blk = "stone" if (x + z) % 2 == 0 else "cobblestone"
                    else:
                        blk = "cobbled_deepslate"
                    if not compiler.grid.has(x, y, z) and (x, y, z) not in stair_hr:
                        compiler.grid.set(x, y, z, Block.parse(blk), "wall")
                # 3. Organic surface micro-detailing (boulders, shrubs, ferns, wildflowers) away from walkways
                if not compiler.grid.has(x, top_y + 1, z) and (x, top_y + 1, z) not in stair_hr and (x, top_y + 1, z) not in compiler.protected_walkways:
                    # Stay at least 2 blocks away from building walls & bridge centerlines
                    near_bldg = any(
                        ov["origin"][0] - 2 <= x <= ov["origin"][0] + ov["size"][0] + 1
                        and ov["origin"][2] - 2 <= z <= ov["origin"][2] + ov["size"][2] + 1
                        for ov in compiler.volumes.values()
                    )
                    if not near_bldg and nd > 0.55:
                        h2 = abs((x * 131 + z * 97) % 47)
                        if h2 == 0:
                            compiler.grid.set(x, top_y + 1, z, Block.parse("cobblestone_slab[type=bottom]"), "accent")
                        elif h2 == 1:
                            compiler.grid.set(x, top_y + 1, z, Block.parse("mossy_cobblestone_wall"), "accent")
                        elif h2 == 2:
                            compiler.grid.set(x, top_y + 1, z, Block.parse("flowering_azalea_leaves[persistent=true]"), "accent")
                        elif h2 == 3:
                            compiler.grid.set(x, top_y + 1, z, Block.parse("azalea_leaves[persistent=true]"), "accent")
                        elif h2 in (4, 5, 6):
                            compiler.grid.set(x, top_y + 1, z, Block.parse("short_grass"), "accent")
                        elif h2 == 7:
                            compiler.grid.set(x, top_y + 1, z, Block.parse("fern"), "accent")
                        elif h2 == 8:
                            compiler.grid.set(x, top_y + 1, z, Block.parse("poppy" if (x + z) % 2 == 0 else "cornflower"), "accent")
        return True

    if kind == "balcony" and v:
        # v18 Lush (foliage/flower-draped) or Formal (stone-balustrade) cantilevered balcony with doorway!
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        wall = detail.get("wall", "south")
        b_style = detail.get("style", "lush")
        bw = max(3, int(detail.get("width", 5)))
        if bw % 2 == 0:
            bw += 1
        bd = max(2, int(detail.get("depth", 3)))
        y_base = oy + int(detail.get("y_offset", 0))
        offset = int(detail.get("offset", 0))
        half = bw // 2
        stair_hr = getattr(compiler, "stair_headroom", set())

        floor_blk = Block.parse(compiler.pal["floor"] if b_style == "lush" else "stone_bricks")
        corbel_blk = Block.parse(compiler.pal["corbel"] if b_style == "lush" else "stone_brick_stairs")
        rail_blk = Block.parse(compiler.pal.get("fence", "spruce_fence") if b_style == "lush" else compiler.pal.get("wall_trim", "stone_brick_wall"))
        pillar_blk = Block.parse(compiler.pal["frame"] if b_style == "lush" else "stone_brick_wall")
        if "log" in pillar_blk.short_name:
            pillar_blk = pillar_blk.with_props(axis="y")
        shutter_blk = Block.parse(compiler.pal.get("shutter", "spruce_trapdoor"))
        lantern_up = Block.parse(compiler.pal.get("light", "lantern")).with_props(hanging="false")

        def bcoord(u: int, y_c: int, depth: int) -> Tuple[int, int, int]:
            if wall in ("south", "north"):
                cx_b = ox + w // 2 + offset
                z_w = (oz + d - 1) if wall == "south" else oz
                dz_o = 1 if wall == "south" else -1
                return (cx_b + u, y_c, z_w + depth * dz_o)
            cz_b = oz + d // 2 + offset
            x_w = (ox + w - 1) if wall == "east" else ox
            dx_o = 1 if wall == "east" else -1
            return (x_w + depth * dx_o, y_c, cz_b + u)

        in_dir = {"south": "north", "north": "south", "east": "west", "west": "east"}[wall]
        out_dir = wall

        # 1. Carve clean 2-high doorway onto the balcony (center u=0, plus u=-1 if bw>=5)
        door_us = [0]
        for du in door_us:
            for dy in (1, 2):
                for dp in (-1, 0, 1):
                    p = bcoord(du, y_base + dy, dp)
                    compiler.grid.set(*p, AIR)
                    compiler.protected_walkways.add(p)
                    stair_hr.add(p)
        # Arch header over balcony doorway
        compiler.grid.set(*bcoord(0, y_base + 3, 1), corbel_blk.with_props(facing=in_dir, half="top"), "frame_roof")

        # 2. Cantilevered deck, corbel brackets & clear headroom
        for du in range(-half, half + 1):
            for dp in range(1, bd + 1):
                compiler.grid.set(*bcoord(du, y_base, dp), floor_blk, "frame_roof")
                # Clear 3-block headroom above deck
                for hy in (1, 2, 3):
                    p_air = bcoord(du, y_base + hy, dp)
                    if abs(du) < half and dp < bd:
                        compiler.grid.set(*p_air, AIR)
                        stair_hr.add(p_air)
                # Underside corbels
                if dp == 1 or (dp == bd and abs(du) == half):
                    compiler.grid.set(*bcoord(du, y_base - 1, dp), corbel_blk.with_props(facing=in_dir, half="top"), "frame_roof")
                # Perimeter railing
                is_perim = (abs(du) == half) or (dp == bd)
                is_corner = (abs(du) == half) and (dp == bd)
                if is_perim:
                    compiler.grid.set(*bcoord(du, y_base + 1, dp), pillar_blk if is_corner else rail_blk, "frame_roof")
                    if is_corner:
                        compiler.grid.set(*bcoord(du, y_base + 2, dp), lantern_up, "accent")

        # 3. Style-specific lush foliage vs formal stone detailing
        if b_style == "lush":
            # Exterior flower boxes along front edge + cascading azalea vines draping down corners!
            for du in range(-half + 1, half):
                compiler.grid.set(*bcoord(du, y_base, bd + 1), Block.parse("dirt"), "accent")
                compiler.grid.set(*bcoord(du, y_base, bd + 2), shutter_blk.with_props(facing=out_dir, half="bottom", open="true"), "accent")
                plant = "flowering_azalea_leaves[persistent=true]" if du == 0 else ("poppy" if du % 2 == 0 else "cornflower")
                compiler.grid.set(*bcoord(du, y_base + 1, bd + 1), Block.parse(plant), "accent")
            for side_u in (-half, half):
                for drop_y in range(0, 3):
                    lf = "flowering_azalea_leaves[persistent=true]" if drop_y % 2 == 0 else "azalea_leaves[persistent=true]"
                    compiler.grid.set(*bcoord(side_u, y_base - drop_y, bd + 1), Block.parse(lf), "accent")
        else:
            # Formal architectural balcony: underside stone arch & decorative corner plinths
            for du in range(-half + 1, half):
                compiler.grid.set(*bcoord(du, y_base - 1, bd), Block.parse("stone_brick_slab[type=top]"), "frame_roof")
        # 4. v19 Cozy balcony bistro seating on wide deep balconies (KeKe Builds / GORILLO)
        if bw >= 5 and bd >= 3:
            seat_dp = bd - 1
            t_pos = bcoord(0, y_base + 1, seat_dp)
            t_top = bcoord(0, y_base + 2, seat_dp)
            if not compiler.grid.has(*t_pos):
                compiler.grid.set(*t_pos, Block.parse("spruce_fence"), "accent")
                compiler.grid.set(*t_top, Block.parse("white_carpet" if b_style == "formal" else "candle[candles=2,lit=true]"), "accent")
                # Two facing chairs on left/right of bistro table (away from center doorway)
                c_left_f = "west" if wall in ("south", "north") else "north"
                c_right_f = "east" if wall in ("south", "north") else "south"
                for cu, cf in ((-1, c_left_f), (1, c_right_f)):
                    cp = bcoord(cu, y_base + 1, seat_dp)
                    if not compiler.grid.has(*cp) and cp not in stair_hr:
                        compiler.grid.set(*cp, Block.parse(f"spruce_stairs[facing={cf},half=bottom]"), "accent")
        return True

    if kind == "dormer" and v:
        # 5 Dormer Archetypes: mini_subtle | trim_contrast | shallow_slab | wide_2 | extension_5w
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        wall = detail.get("wall", "south")
        offset = int(detail.get("offset", 0))
        y_base = oy + h + int(detail.get("y_offset", 1))
        style_low = str(compiler.bp.get("style", "")).lower().strip()
        wall_span = w if wall in ("south", "north") else d
        dstyle = str(detail.get("dormer_style", "")).lower().strip()
        if dstyle not in ("mini_subtle", "trim_contrast", "shallow_slab", "wide_2", "extension_5w"):
            if style_low in ("japanese", "nordic", "modern", "minimalist"):
                dstyle = "shallow_slab"
            elif wall_span < 8:
                dstyle = "mini_subtle"
            else:
                dstyle = "trim_contrast"

        glass_full_sn, glass_pane_sn = _glass_pair(compiler.pal.get("glass", "glass_pane"))
        glass = Block.parse(glass_pane_sn)
        glass_full = Block.parse(glass_full_sn)
        frame = Block.parse(compiler.pal["frame"])
        if "log" in frame.short_name:
            frame = frame.with_props(axis="y")
        wall_b = Block.parse(compiler.pal.get("upper_wall_gradient", compiler.pal["wall_gradient"])[1])
        rf_st = Block.parse(compiler.pal["roof_field"])
        rf_sl = Block.parse(compiler.pal["roof_slab"])
        rf_blk = Block.parse(compiler.pal["roof_block"])
        tr_st = Block.parse(compiler.pal["roof_trim"])
        tr_sl = Block.parse(compiler.pal["roof_trim_slab"])
        shutter = Block.parse(compiler.pal.get("shutter", "spruce_trapdoor"))
        fence = Block.parse(compiler.pal.get("fence", "spruce_fence"))
        gate = Block.parse(_matching_fence_gate(compiler.pal))

        def dcoord(u: int, yy: int, dp: int) -> Tuple[int, int, int]:
            if wall in ("south", "north"):
                cx_d = ox + w // 2 + offset
                z_w = (oz + d - 2) if wall == "south" else (oz + 1)
                dz_o = 1 if wall == "south" else -1
                return (cx_d + u, yy, z_w + dp * dz_o)
            cz_d = oz + d // 2 + offset
            x_w = (ox + w - 2) if wall == "east" else (ox + 1)
            dx_o = 1 if wall == "east" else -1
            return (x_w + dp * dx_o, yy, cz_d + u)

        left_f = "west" if wall in ("south", "north") else "north"
        right_f = "east" if wall in ("south", "north") else "south"
        in_f = {"south": "north", "north": "south", "east": "west", "west": "east"}.get(wall, "north")

        if dstyle == "mini_subtle":
            for dp in range(-2, 2):
                for du in (-1, 0, 1):
                    for dy in (0, 1, 2):
                        if dp == 1:
                            if du == 0 and dy == 0:
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), glass, "accent")
                            else:
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), rf_blk, "frame_roof")
                        elif abs(du) == 1:
                            compiler.grid.set(*dcoord(du, y_base + dy, dp), rf_blk, "frame_roof")
                        elif dy < 2:
                            compiler.grid.set(*dcoord(du, y_base + dy, dp), AIR)
                compiler.grid.set(*dcoord(-1, y_base + 2, dp), rf_st.with_props(facing=right_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(1, y_base + 2, dp), rf_st.with_props(facing=left_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(0, y_base + 2, dp), rf_blk, "frame_roof")
                compiler.grid.set(*dcoord(0, y_base + 3, dp), rf_sl.with_props(type="bottom"), "frame_roof")
            compiler.grid.set(*dcoord(0, y_base - 1, 2), rf_sl.with_props(type="top"), "frame_roof")

        elif dstyle == "shallow_slab":
            for dp in range(-2, 2):
                for du in (-1, 0, 1):
                    for dy in (0, 1):
                        if dp == 1:
                            compiler.grid.set(*dcoord(du, y_base + dy, dp), glass if du == 0 else frame, "accent" if du == 0 else "frame_roof")
                        elif abs(du) == 1:
                            compiler.grid.set(*dcoord(du, y_base + dy, dp), wall_b, "wall")
                        else:
                            compiler.grid.set(*dcoord(du, y_base + dy, dp), AIR)
                for du in (-2, -1, 0, 1, 2):
                    if dp == 1:
                        roof_b = shutter.with_props(facing=wall, half="bottom", open="false")
                    elif dp == 0:
                        roof_b = tr_sl.with_props(type="bottom") if abs(du) == 2 else rf_sl.with_props(type="bottom")
                    else:
                        roof_b = rf_blk if abs(du) <= 1 else tr_sl.with_props(type="top")
                    compiler.grid.set(*dcoord(du, y_base + 2, dp), roof_b, "frame_roof")
            compiler.grid.set(*dcoord(0, y_base - 1, 2), tr_sl.with_props(type="top"), "frame_roof")

        elif dstyle == "wide_2":
            for dp in range(-2, 2):
                for du in (-1, 0, 1, 2):
                    for dy in (0, 1, 2):
                        if dp == 1:
                            if du in (0, 1) and dy in (0, 1):
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), glass, "accent")
                            elif du in (0, 1) and dy == 2:
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), wall_b, "wall")
                            else:
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), frame, "frame_roof")
                        elif du in (-1, 2):
                            compiler.grid.set(*dcoord(du, y_base + dy, dp), wall_b, "wall")
                        elif dy < 2:
                            compiler.grid.set(*dcoord(du, y_base + dy, dp), AIR)
                compiler.grid.set(*dcoord(-2, y_base + 1, dp), tr_st.with_props(facing=right_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(-1, y_base + 2, dp), tr_st.with_props(facing=right_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(0, y_base + 3, dp), tr_st.with_props(facing=right_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(1, y_base + 3, dp), tr_st.with_props(facing=left_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(2, y_base + 2, dp), tr_st.with_props(facing=left_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(3, y_base + 1, dp), tr_st.with_props(facing=left_f, half="bottom"), "frame_roof")
            for du in (0, 1):
                compiler.grid.set(*dcoord(du, y_base - 1, 2), tr_sl.with_props(type="top"), "frame_roof")
            compiler.grid.set(*dcoord(0, y_base + 2, 2), Block.parse("lantern[hanging=true]"), "accent")

        elif dstyle == "extension_5w":
            for dp in range(-3, 3):
                for du in (-2, -1, 0, 1, 2):
                    for dy in (0, 1, 2, 3):
                        if dp == 2:
                            if abs(du) <= 1 and dy in (0, 1):
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), glass_full if du == 0 else glass, "accent")
                            elif abs(du) == 2 and dy <= 2:
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), frame, "frame_roof")
                            elif dy == 2 or (dy == 3 and abs(du) <= 1):
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), wall_b, "wall")
                        elif abs(du) == 2 and dy <= 2:
                            compiler.grid.set(*dcoord(du, y_base + dy, dp), wall_b, "wall")
                        elif abs(du) <= 1 and dy < 3:
                            compiler.grid.set(*dcoord(du, y_base + dy, dp), AIR)
                is_edge_dp = (dp == 2)
                st_u = tr_st if is_edge_dp else rf_st
                compiler.grid.set(*dcoord(-3, y_base + 1, dp), tr_st.with_props(facing=right_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(-2, y_base + 2, dp), st_u.with_props(facing=right_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(-1, y_base + 3, dp), st_u.with_props(facing=right_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(0, y_base + 3, dp), rf_blk, "frame_roof")
                compiler.grid.set(*dcoord(0, y_base + 4, dp), tr_sl.with_props(type="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(1, y_base + 3, dp), st_u.with_props(facing=left_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(2, y_base + 2, dp), st_u.with_props(facing=left_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(3, y_base + 1, dp), tr_st.with_props(facing=left_f, half="bottom"), "frame_roof")
            for du in (-1, 0, 1):
                compiler.grid.set(*dcoord(du, y_base - 1, 3), tr_sl.with_props(type="top"), "frame_roof")
            compiler.grid.set(*dcoord(0, y_base + 2, 3), Block.parse("lantern[hanging=true]"), "accent")

        else:
            # trim_contrast: contrasting trim + flanking fence posts + open fence_gate accent hood + lantern
            for dp in range(-2, 2):
                for du in (-1, 0, 1):
                    for dy in (0, 1, 2):
                        if dp == 1:
                            if du == 0 and dy in (0, 1):
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), glass, "accent")
                            elif dy == 2 and du == 0:
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), wall_b, "wall")
                            else:
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), frame, "frame_roof")
                        else:
                            if abs(du) == 1:
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), wall_b, "wall")
                            elif dy < 2:
                                compiler.grid.set(*dcoord(du, y_base + dy, dp), AIR)
                compiler.grid.set(*dcoord(-2, y_base + 1, dp), tr_st.with_props(facing=right_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(-1, y_base + 2, dp), tr_st.with_props(facing=right_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(1, y_base + 2, dp), tr_st.with_props(facing=left_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(2, y_base + 1, dp), tr_st.with_props(facing=left_f, half="bottom"), "frame_roof")
                compiler.grid.set(*dcoord(0, y_base + 3, dp), tr_sl.with_props(type="bottom"), "frame_roof")
            compiler.grid.set(*dcoord(-1, y_base, 2), fence, "accent")
            compiler.grid.set(*dcoord(1, y_base, 2), fence, "accent")
            compiler.grid.set(*dcoord(0, y_base + 1, 2), gate.with_props(facing=in_f, open="true"), "accent")
            compiler.grid.set(*dcoord(0, y_base - 1, 2), tr_sl.with_props(type="top"), "frame_roof")
            compiler.grid.set(*dcoord(0, y_base + 2, 2), Block.parse("lantern[hanging=true]"), "accent")
        return True

    if kind == "neon_strip" and v:
        # v20 Cyberpunk / Expressionist glowing neon accent strip (horizontal or vertical)
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        wall = detail.get("wall", "south")
        orient = detail.get("orientation", "horizontal").lower()
        color = detail.get("color", "cyan").lower()
        glass_map = {
            "cyan": "cyan_stained_glass", "magenta": "magenta_stained_glass",
            "purple": "purple_stained_glass", "pink": "pink_stained_glass",
            "lime": "lime_stained_glass", "blue": "light_blue_stained_glass",
            "orange": "orange_stained_glass", "red": "red_stained_glass",
        }
        g_blk = Block.parse(glass_map.get(color, "cyan_stained_glass"))
        core_blk = Block.parse("sea_lantern")
        rod_blk = Block.parse("iron_bars")
        y_off = int(detail.get("y_offset", max(2, h - 2)))
        offset = int(detail.get("offset", 0))
        length = int(detail.get("length", (w - 4) if wall in ("south", "north") else (d - 4)))
        length = max(3, length)
        if wall in ("south", "north"):
            z_out = (oz + d) if wall == "south" else (oz - 1)
            z_in = (oz + d - 1) if wall == "south" else oz
            if orient == "vertical":
                x_pos = ox + w // 2 + offset
                for dy in range(1, min(h - 1, 1 + length)):
                    compiler.grid.set(x_pos, oy + dy, z_in, core_blk, "accent")
                    compiler.grid.set(x_pos, oy + dy, z_out, g_blk, "accent")
                compiler.grid.set(x_pos, oy + 1, z_out, rod_blk, "accent")
            else:
                x_start = ox + max(2, (w - length) // 2 + offset)
                x_end = min(ox + w - 3, x_start + length - 1)
                for x in range(x_start, x_end + 1):
                    compiler.grid.set(x, oy + y_off, z_in, core_blk, "accent")
                    compiler.grid.set(x, oy + y_off, z_out, g_blk, "accent")
                compiler.grid.set(x_start - 1, oy + y_off, z_out, rod_blk, "accent")
                compiler.grid.set(x_end + 1, oy + y_off, z_out, rod_blk, "accent")
        else:
            x_out = (ox + w) if wall == "east" else (ox - 1)
            x_in = (ox + w - 1) if wall == "east" else ox
            if orient == "vertical":
                z_pos = oz + d // 2 + offset
                for dy in range(1, min(h - 1, 1 + length)):
                    compiler.grid.set(x_in, oy + dy, z_pos, core_blk, "accent")
                    compiler.grid.set(x_out, oy + dy, z_pos, g_blk, "accent")
                compiler.grid.set(x_out, oy + 1, z_pos, rod_blk, "accent")
            else:
                z_start = oz + max(2, (d - length) // 2 + offset)
                z_end = min(oz + d - 3, z_start + length - 1)
                for z in range(z_start, z_end + 1):
                    compiler.grid.set(x_in, oy + y_off, z, core_blk, "accent")
                    compiler.grid.set(x_out, oy + y_off, z, g_blk, "accent")
                compiler.grid.set(x_out, oy + y_off, z_start - 1, rod_blk, "accent")
                compiler.grid.set(x_out, oy + y_off, z_end + 1, rod_blk, "accent")
        return True

    if kind == "holo_billboard" and v:
        # v20 Cantilevered Cyberpunk Holographic Billboard mounted on facade or roofline
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        wall = detail.get("wall", "south")
        bw = max(3, int(detail.get("width", 5)))
        bh = max(2, int(detail.get("height", 3)))
        y_base = oy + int(detail.get("y_offset", max(2, h - bh)))
        offset = int(detail.get("offset", 0))
        color = detail.get("color", "magenta").lower()
        alt_color = detail.get("alt_color", "cyan").lower()
        gmap = {
            "cyan": "cyan_stained_glass", "magenta": "magenta_stained_glass",
            "purple": "purple_stained_glass", "pink": "pink_stained_glass",
            "lime": "lime_stained_glass", "orange": "orange_stained_glass",
            "blue": "light_blue_stained_glass",
        }
        g1 = Block.parse(gmap.get(color, "magenta_stained_glass"))
        g2 = Block.parse(gmap.get(alt_color, "cyan_stained_glass"))
        strut = Block.parse("iron_bars")
        frame_b = Block.parse("polished_blackstone_slab[type=bottom]")
        core_l = Block.parse("sea_lantern")
        if wall in ("south", "north"):
            dz = 1 if wall == "south" else -1
            z_wall = (oz + d - 1) if wall == "south" else oz
            z_strut = z_wall + dz
            z_panel = z_wall + 2 * dz
            cx_b = ox + w // 2 + offset
            x0_b = cx_b - bw // 2
            x1_b = x0_b + bw - 1
            for dy in range(bh):
                for x in range(x0_b, x1_b + 1):
                    is_core = (dy == bh // 2 and x in (cx_b - 1, cx_b, cx_b + 1))
                    if is_core:
                        compiler.grid.set(x, y_base + dy, z_strut, core_l, "accent")
                    compiler.grid.set(x, y_base + dy, z_panel, g1 if (x + dy) % 2 == 0 else g2, "accent")
            for sx in (x0_b, x1_b):
                compiler.grid.set(sx, y_base, z_strut, strut, "accent")
                compiler.grid.set(sx, y_base + bh - 1, z_strut, strut, "accent")
                compiler.grid.set(sx, y_base - 1, z_panel, frame_b, "accent")
        else:
            dx = 1 if wall == "east" else -1
            x_wall = (ox + w - 1) if wall == "east" else ox
            x_strut = x_wall + dx
            x_panel = x_wall + 2 * dx
            cz_b = oz + d // 2 + offset
            z0_b = cz_b - bw // 2
            z1_b = z0_b + bw - 1
            for dy in range(bh):
                for z in range(z0_b, z1_b + 1):
                    is_core = (dy == bh // 2 and z in (cz_b - 1, cz_b, cz_b + 1))
                    if is_core:
                        compiler.grid.set(x_strut, y_base + dy, z, core_l, "accent")
                    compiler.grid.set(x_panel, y_base + dy, z, g1 if (z + dy) % 2 == 0 else g2, "accent")
            for sz in (z0_b, z1_b):
                compiler.grid.set(x_strut, y_base, sz, strut, "accent")
                compiler.grid.set(x_strut, y_base + bh - 1, sz, strut, "accent")
                compiler.grid.set(x_panel, y_base - 1, sz, frame_b, "accent")
        return True

    if kind == "external_motif":
        # v20 Dynamic external .schem / .nbt mini-asset stamper (import custom props on the fly)
        fpath = detail.get("file") or detail.get("path")
        pos = detail.get("pos", [0, 0, 0])
        facing = detail.get("facing", "south")
        if fpath and Path(fpath).exists():
            try:
                import mc_architect as _mca
                res = extract_motif_from_schem(
                    fpath, region=None, name="__tmp_ext__", category="external",
                    facing="south", socket="floor_center", auto_tokenize=False,
                    NBTReader=_mca.NBTReader, save_to_library=False
                )
                voxels = res.get("voxels", [])
                sx, sy, sz = res.get("size", [1, 1, 1])
                steps = FACING_STEPS.get(facing, 0) % 4
                ox_e, oy_e, oz_e = int(pos[0]), int(pos[1]), int(pos[2])
                for entry in voxels:
                    ex, ey, ez = entry["pos"]
                    rx, rz = ex, ez
                    cx_s, cz_s = sx - 1, sz - 1
                    for _ in range(steps):
                        rx, rz = cz_s - rz, rx
                        cx_s, cz_s = cz_s, cx_s
                    blk = Block.parse(entry["block"])
                    if steps and blk.props and "facing" in blk.props:
                        props = dict(blk.props)
                        props["facing"] = _rot_dir(props["facing"], steps)
                        blk = blk.with_props(**props)
                    compiler.grid.set(ox_e + rx, oy_e + ey, oz_e + rz, blk, "accent")
                return True
            except Exception:
                return False
        return False

    if kind == "custom_tree":
        # v19 Pro-Builder Procedural Custom Trees (oak, spruce/SaroxMC, willow/shovel241, cherry, autumn)
        tx, ty, tz = detail.get("pos", [0, 0, 0])
        species = detail.get("species", "oak").lower()
        height = max(7, int(detail.get("height", 13 if species == "spruce" else 10)))
        tseed = int(detail.get("seed", compiler.seed + tx * 17 + tz * 31))
        stair_hr = getattr(compiler, "stair_headroom", set())

        def _tset(px: int, py: int, pz: int, spec: str, cat: str = "accent") -> None:
            if (px, py, pz) in stair_hr or (px, py, pz) in compiler.protected_walkways:
                return
            if not compiler.grid.has(px, py, pz):
                compiler.grid.set(px, py, pz, Block.parse(spec), cat)

        def _h(a: int, b: int, c: int) -> float:
            val = math.sin(a * 12.9898 + b * 78.233 + c * 37.719 + tseed) * 43758.5453
            return val - math.floor(val)

        if species == "spruce":
            log_b, leaf_b = "spruce_log[axis=y]", "spruce_leaves[persistent=true]"
            # Flared root buttresses
            for rx, rz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                _tset(tx + rx, ty, tz + rz, "spruce_wood", "frame_roof")
                if _h(rx, 0, rz) > 0.4:
                    _tset(tx + rx, ty + 1, tz + rz, "spruce_fence", "frame_roof")
            # Tall tapered trunk + tiered asymmetrical drooping boughs (SaroxMC style)
            for dy in range(height):
                _tset(tx, ty + dy, tz, log_b, "frame_roof")
                if dy >= 3 and dy < height - 1:
                    t_norm = (dy - 3) / max(1, height - 4)
                    rad = max(1, int(round((1.0 - t_norm) * 3.2)))
                    if dy % 2 == 1:
                        for dx in range(-rad, rad + 1):
                            for dz in range(-rad, rad + 1):
                                dist = math.sqrt(dx * dx + dz * dz)
                                if 0.5 < dist <= rad + 0.35 and _h(dx, dy, dz) > 0.18:
                                    _tset(tx + dx, ty + dy, tz + dz, leaf_b)
                                    # Occasional drooping bough tip
                                    if dist >= rad - 0.5 and _h(dx, dy + 7, dz) > 0.55:
                                        _tset(tx + dx, ty + dy - 1, tz + dz, leaf_b)
                    else:
                        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            if _h(dx, dy, dz) > 0.25:
                                _tset(tx + dx, ty + dy, tz + dz, leaf_b)
            # Needle tip spire
            _tset(tx, ty + height, tz, leaf_b)
            _tset(tx, ty + height + 1, tz, "spruce_fence")
            return True

        # Broad-canopy trees: oak, willow, cherry, autumn
        log_map = {
            "oak": "oak_wood",
            "willow": "dark_oak_wood",
            "cherry": "cherry_wood",
            "autumn": "dark_oak_wood",
        }
        leaf_pal = {
            "oak": ["oak_leaves[persistent=true]", "azalea_leaves[persistent=true]", "flowering_azalea_leaves[persistent=true]"],
            "willow": ["oak_leaves[persistent=true]", "mangrove_leaves[persistent=true]", "azalea_leaves[persistent=true]"],
            "cherry": ["cherry_leaves[persistent=true]", "cherry_leaves[persistent=true]", "pink_stained_glass"],
            "autumn": ["orange_terracotta", "yellow_terracotta", "red_terracotta", "mangrove_leaves[persistent=true]", "oak_leaves[persistent=true]"],
        }
        w_blk = log_map.get(species, "oak_wood")
        l_choices = leaf_pal.get(species, leaf_pal["oak"])

        # 1. Gnarled flared roots (3x3 footprint)
        for rx, rz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1)):
            if _h(rx, 1, rz) > 0.25:
                _tset(tx + rx, ty, tz + rz, w_blk, "frame_roof")
                if abs(rx) + abs(rz) == 1:
                    _tset(tx + rx, ty + 1, tz + rz, w_blk, "frame_roof")
                    _tset(tx + rx * 2, ty, tz + rz * 2, "spruce_slab[type=bottom]" if species != "cherry" else "cherry_slab[type=bottom]", "frame_roof")

        # 2. Gently curving trunk + 3–4 main limbs
        cx_t, cz_t = tx, tz
        trunk_h = max(4, height - 4)
        for dy in range(trunk_h):
            _tset(cx_t, ty + dy, cz_t, w_blk, "frame_roof")
            if dy < 2:
                _tset(cx_t + 1, ty + dy, cz_t, w_blk, "frame_roof")
            if dy == trunk_h // 2 and _h(tx, dy, tz) > 0.35:
                cx_t += 1 if _h(1, dy, 0) > 0.5 else -1

        # Canopy cluster centers (main crown + 3–4 asymmetrical limbs)
        clusters = [(cx_t, ty + trunk_h + 1, cz_t, 3.2)]
        limb_dirs = [(2, 1), (-2, 1), (1, -2), (-2, -1)]
        for i_l, (ldx, ldz) in enumerate(limb_dirs):
            lx, ly, lz = cx_t + ldx, ty + trunk_h - (i_l % 2), cz_t + ldz
            # Connect limb to trunk
            _tset(cx_t + (1 if ldx > 0 else -1), ly - 1, cz_t + (1 if ldz > 0 else -1), w_blk, "frame_roof")
            _tset(lx, ly, lz, w_blk, "frame_roof")
            clusters.append((lx, ly + 1, lz, 2.5 if species != "willow" else 2.8))

        # 3. Layered organic foliage clusters with natural air pockets
        for (kx, ky, kz, rad) in clusters:
            ri = int(math.ceil(rad))
            for dx in range(-ri, ri + 1):
                for dy in range(-1, ri):
                    for dz in range(-ri, ri + 1):
                        d_ell = math.sqrt((dx / rad) ** 2 + (dy / max(1.5, rad * 0.72)) ** 2 + (dz / rad) ** 2)
                        if d_ell <= 1.05 and _h(kx + dx, ky + dy, kz + dz) > (0.28 if d_ell > 0.78 else 0.08):
                            l_blk = l_choices[int(_h(kx + dx * 3, ky + dy * 5, kz + dz * 7) * len(l_choices)) % len(l_choices)]
                            _tset(kx + dx, ky + dy, kz + dz, l_blk)
                            # Weeping willow hanging curtains (3–5 blocks down!)
                            if species == "willow" and dy == -1 and d_ell > 0.65 and _h(kx + dx, 99, kz + dz) > 0.45:
                                drop_len = 2 + int(_h(dx, 13, dz) * 4)
                                for dd in range(1, drop_len + 1):
                                    if ty + 1 <= ky + dy - dd:
                                        _tset(kx + dx, ky + dy - dd, kz + dz, "oak_leaves[persistent=true]" if dd % 2 == 1 else "azalea_leaves[persistent=true]")
        return True

    if kind == "garden_bed":
        # Stone plinth + wall corners + trapdoor curb + coarse_dirt/moss_block fill + 50/50 greenery & flowers
        found_b = Block.parse((compiler.pal.get("foundation") or ["cobblestone"])[0])
        wall_post = Block.parse(compiler.pal.get("wall_trim", "stone_brick_wall"))
        trap_b = Block.parse(compiler.pal.get("shutter", "spruce_trapdoor"))
        gw = max(3, int(detail.get("width", 5)))
        gd = max(3, int(detail.get("depth", 3)))
        half_u = gw // 2
        if v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            wall = detail.get("wall", "south")
            offset = int(detail.get("offset", 0))
            y0 = oy + int(detail.get("y_offset", 0))

            def gcoord(u: int, yy: int, dp: int) -> Tuple[int, int, int]:
                if wall in ("south", "north"):
                    cu = ox + w // 2 + offset
                    zw = (oz + d - 1) if wall == "south" else oz
                    dz_g = 1 if wall == "south" else -1
                    return (cu + u, yy, zw + dp * dz_g)
                cu = oz + d // 2 + offset
                xw = (ox + w - 1) if wall == "east" else ox
                dx_g = 1 if wall == "east" else -1
                return (xw + dp * dx_g, yy, cu + u)
            out_f = wall
            in_f = {"south": "north", "north": "south", "east": "west", "west": "east"}.get(wall, "north")
            left_f = "west" if wall in ("south", "north") else "north"
            right_f = "east" if wall in ("south", "north") else "south"
        else:
            px, py, pz = detail["pos"]
            y0 = py

            def gcoord(u: int, yy: int, dp: int) -> Tuple[int, int, int]:
                return (px + u, yy, pz + dp - 1)
            out_f, in_f, left_f, right_f = "south", "north", "west", "east"

        greenery = ("fern", "azalea_leaves[persistent=true]", "flowering_azalea_leaves[persistent=true]")
        flowers = ("poppy", "dandelion", "cornflower", "allium")
        for u in range(-half_u, half_u + 1):
            for dp in range(1, gd + 1):
                is_edge_u = (abs(u) == half_u)
                is_edge_d = (dp in (1, gd))
                p_base = gcoord(u, y0, dp)
                p_top = gcoord(u, y0 + 1, dp)
                p_fl = gcoord(u, y0 + 2, dp)
                hval = ((p_base[0] * 73856093) ^ (p_base[2] * 19349663) ^ compiler.seed) & 0xFFFF
                if is_edge_u and is_edge_d:
                    compiler.grid.set(*p_base, found_b, "frame_roof")
                    compiler.grid.set(*p_top, wall_post, "frame_roof")
                elif is_edge_u or is_edge_d:
                    compiler.grid.set(*p_base, found_b, "frame_roof")
                    f_dir = out_f if dp == gd else (in_f if dp == 1 else (left_f if u == -half_u else right_f))
                    compiler.grid.set(*p_top, trap_b.with_props(facing=f_dir, half="bottom", open="true"), "accent")
                else:
                    compiler.grid.set(*p_base, found_b, "frame_roof")
                    soil = "moss_block" if (hval % 3 == 0) else "coarse_dirt"
                    compiler.grid.set(*p_top, Block.parse(soil), "accent")
                    if (hval & 1) == 0:
                        compiler.grid.set(*p_fl, Block.parse(greenery[hval % len(greenery)]), "accent")
                    else:
                        compiler.grid.set(*p_fl, Block.parse(flowers[hval % len(flowers)]), "accent")
        return True

    if kind == "conservatory" and v:
        # Attached glasshouse: stone plinth, wall corners, alternating glass / glass_pane walls, translucent glass roof
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        wall = detail.get("wall", "east")
        cw = max(5, int(detail.get("width", 5)))
        if cw % 2 == 0:
            cw += 1
        cd = max(3, int(detail.get("depth", 4)))
        ch = max(4, int(detail.get("height", 4)))
        offset = int(detail.get("offset", 0))
        half_u = cw // 2
        found_b = Block.parse((compiler.pal.get("foundation") or ["stone_bricks"])[0])
        wall_post = Block.parse(compiler.pal.get("wall_trim", "stone_brick_wall"))
        glass_full_sn, glass_pane_sn = _glass_pair(detail.get("glass", compiler.pal.get("glass", "light_blue_stained_glass_pane")))
        g_full = Block.parse(glass_full_sn)
        g_pane = Block.parse(glass_pane_sn)
        tr_sl = Block.parse(compiler.pal.get("roof_trim_slab", "spruce_slab"))

        def ccoord(u: int, yy: int, dp: int) -> Tuple[int, int, int]:
            if wall in ("south", "north"):
                cu = ox + w // 2 + offset
                zw = (oz + d - 1) if wall == "south" else oz
                dz_c = 1 if wall == "south" else -1
                return (cu + u, yy, zw + dp * dz_c)
            cu = oz + d // 2 + offset
            xw = (ox + w - 1) if wall == "east" else ox
            dx_c = 1 if wall == "east" else -1
            return (xw + dp * dx_c, yy, cu + u)

        for dy in (1, 2):
            compiler.grid.set(*ccoord(0, oy + dy, 0), AIR)
            compiler.protected_walkways.add(ccoord(0, oy + 1, 0))
            compiler.protected_walkways.add(ccoord(0, oy + 1, 1))
        for u in range(-half_u, half_u + 1):
            for dp in range(1, cd + 1):
                is_edge_u = (abs(u) == half_u)
                is_front = (dp == cd)
                is_corner = is_edge_u and (dp in (1, cd))
                if is_edge_u or is_front:
                    compiler.grid.set(*ccoord(u, oy, dp), found_b, "frame_roof")
                else:
                    compiler.grid.set(*ccoord(u, oy, dp), Block.parse("moss_block" if (u + dp) % 2 == 0 else "cobblestone"), "wall")
                for dy in range(1, ch):
                    if is_corner:
                        compiler.grid.set(*ccoord(u, oy + dy, dp), wall_post, "frame_roof")
                    elif is_edge_u or is_front:
                        is_alt = ((u + dp) % 2 == 0)
                        compiler.grid.set(*ccoord(u, oy + dy, dp), g_full if is_alt else g_pane, "accent")
                    else:
                        compiler.grid.set(*ccoord(u, oy + dy, dp), AIR)
                roof_y = oy + ch + (1 if abs(u) < half_u and 1 < dp < cd else 0)
                if is_edge_u and is_front:
                    compiler.grid.set(*ccoord(u, oy + ch, dp), tr_sl.with_props(type="bottom"), "frame_roof")
                else:
                    compiler.grid.set(*ccoord(u, roof_y, dp), g_full, "accent")
                    if roof_y > oy + ch:
                        compiler.grid.set(*ccoord(u, oy + ch, dp), AIR)
        compiler.grid.set(*ccoord(-half_u + 1, oy + 1, cd - 1), Block.parse("decorated_pot"), "accent")
        compiler.grid.set(*ccoord(-half_u + 1, oy + 2, cd - 1), Block.parse("flowering_azalea_leaves[persistent=true]"), "accent")
        compiler.grid.set(*ccoord(half_u - 1, oy + 1, cd - 1), Block.parse("composter"), "accent")
        compiler.grid.set(*ccoord(half_u - 1, oy + 2, cd - 1), Block.parse("azalea_leaves[persistent=true]"), "accent")
        compiler.grid.set(*ccoord(0, oy + ch - 1, max(2, cd - 1)), Block.parse("lantern[hanging=true]"), "accent")
        return True

    if kind == "side_staircase" and v:
        # Exterior staircase ascending to 2nd floor — strictly capped below roof level
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        wall = detail.get("wall", "east")
        wp = _wood_stone_palette(compiler)
        hi_floor = _highest_connected_floor_y(compiler, v)
        max_rise = (hi_floor - oy) if hi_floor is not None else max(3, h - 1)
        rise_h = max(3, min(int(detail.get("height", min(h, 6))), max_rise))
        offset = int(detail.get("offset", 0))
        direction = int(detail.get("direction", 1))
        found_b = Block.parse((compiler.pal.get("foundation") or [wp["stone"]])[0])
        stair_b = Block.parse(wp["stairs"])
        slab_b = Block.parse(wp["slab"])
        fence_b = Block.parse(wp["fence"])
        trap_b = Block.parse(wp["trapdoor"])
        wall_span = w if wall in ("south", "north") else d
        start_u = -(min(rise_h, wall_span - 2) // 2) + offset

        def scoord(u: int, yy: int, dp: int) -> Tuple[int, int, int]:
            if wall in ("south", "north"):
                cu = ox + w // 2 + u
                zw = (oz + d - 1) if wall == "south" else oz
                dz_s = 1 if wall == "south" else -1
                return (cu, yy, zw + dp * dz_s)
            cu = oz + d // 2 + u
            xw = (ox + w - 1) if wall == "east" else ox
            dx_s = 1 if wall == "east" else -1
            return (xw + dp * dx_s, yy, cu)

        up_dir = ("east" if direction >= 0 else "west") if wall in ("south", "north") else ("south" if direction >= 0 else "north")
        for step in range(rise_h):
            u = start_u + step * direction
            sy = oy + 1 + step
            compiler.grid.set(*scoord(u, oy, 1), found_b, "frame_roof")
            compiler.grid.set(*scoord(u, sy, 1), stair_b.with_props(facing=up_dir, half="bottom"), "frame_roof")
            for hy in (1, 2):
                compiler.grid.set(*scoord(u, sy + hy, 1), AIR)
            compiler.grid.set(*scoord(u, oy, 2), found_b, "frame_roof")
            if step == 0 or step == rise_h - 1 or step % 2 == 0:
                compiler.grid.set(*scoord(u, sy, 2), slab_b.with_props(type="top") if step > 0 else found_b, "frame_roof")
                compiler.grid.set(*scoord(u, sy + 1, 2), fence_b, "frame_roof")
            else:
                compiler.grid.set(*scoord(u, sy, 2), trap_b.with_props(facing=wall, half="top", open="true"), "accent")
            if step >= 2:
                if step == rise_h - 1:
                    for py_u in range(oy + 1, sy):
                        compiler.grid.set(*scoord(u, py_u, 1), found_b, "frame_roof")
                elif step % 2 == 0:
                    compiler.grid.set(*scoord(u, oy + 1, 1), Block.parse("barrel[facing=up]"), "accent")
                else:
                    compiler.grid.set(*scoord(u, oy + 1, 1), Block.parse(f"chest[facing={wall}]"), "accent")
        lu = start_u + rise_h * direction
        top_y = oy + rise_h
        for dp_l in (1, 2):
            compiler.grid.set(*scoord(lu, top_y, dp_l), Block.parse(compiler.pal.get("floor", "spruce_planks")), "frame_roof")
            for py_u in range(oy, top_y):
                if dp_l == 2 or py_u == oy:
                    compiler.grid.set(*scoord(lu, py_u, dp_l), found_b, "frame_roof")
        compiler.grid.set(*scoord(lu, top_y + 1, 2), fence_b, "frame_roof")
        compiler.grid.set(*scoord(lu, top_y + 2, 2), Block.parse("lantern[hanging=false]"), "accent")
        if rise_h >= 4:
            compiler.grid.set(*scoord(lu, top_y + 1, 0), AIR)
            compiler.grid.set(*scoord(lu, top_y + 2, 0), AIR)
            compiler.protected_walkways.add(scoord(lu, top_y + 1, 0))
            compiler.protected_walkways.add(scoord(lu, top_y + 1, 1))
        return True

    if kind == "motif":
        stamp_motif(
            compiler,
            motif_name=detail["motif"],
            origin=tuple(detail["pos"]),
            facing=detail.get("facing", "south"),
            Block=Block,
        )
        return True

    return False


# ---------------------------------------------------------------------------
# 4. Smart Spatial Interior Planner & Thematic Room Sets (Zero Door/Window Collisions)
# ---------------------------------------------------------------------------

_SCIFI_STYLES = {"cyberpunk", "scifi", "sci-fi", "futuristic", "expressionist", "modern", "brutalist"}
_SCIFI_ROLES = {"cyber_lab", "server_room", "neon_lounge"}


def is_scifi_style(compiler: Any, v: Optional[Dict[str, Any]] = None) -> bool:
    """Strictly True ONLY for cyberpunk/sci-fi/expressionist/modern builds or sci-fi roles; zero impact on fantasy/medieval."""
    st = str(compiler.bp.get("style", "")).lower().strip()
    if st in _SCIFI_STYLES:
        return True
    if v and str(v.get("role", "")).lower().strip() in _SCIFI_ROLES:
        return True
    return False


def _apply_floor_pattern(compiler: Any, v: Dict[str, Any], Block: Any) -> None:
    """Apply Zeeno-style contrasting patterned flooring (parquet wood or checkered stone) at y=oy."""
    ox, oy, oz = v["origin"]
    w, h, d = v["size"]
    role = v.get("role", "empty")
    stair_hr = getattr(compiler, "stair_headroom", set())
    stair_treads = getattr(compiler, "stair_treads", set())

    def _skip_floor_cell(x: int, z: int, cur_blk: Any) -> bool:
        if (x, oy, z) in stair_hr or (x, oy, z) in stair_treads:
            return True
        sn = cur_blk.short_name
        return sn in ("ochre_froglight", "sea_lantern", "glowstone") or sn.endswith(("_stairs", "_slab", "_door"))

    if is_scifi_style(compiler, v):
        b1 = Block.parse("polished_deepslate")
        b2 = Block.parse("polished_blackstone")
        accent_f = Block.parse("cyan_terracotta")
        for x in range(ox + 1, ox + w - 1):
            for z in range(oz + 1, oz + d - 1):
                cur = compiler.grid.get(x, oy, z)
                if not _skip_floor_cell(x, z, cur):
                    if x in (ox + 1, ox + w - 2) or z in (oz + 1, oz + d - 2):
                        compiler.grid.set(x, oy, z, b2, "wall")
                    elif ((x - ox) % 3 == 0 and (z - oz) % 3 == 0):
                        compiler.grid.set(x, oy, z, accent_f, "wall")
                    else:
                        compiler.grid.set(x, oy, z, b1 if ((x + z) % 2 == 0) else b2, "wall")
        return
    if role in ("alchemy_lab", "kitchen", "workshop", "forge"):
        b1 = Block.parse("deepslate_tiles")
        b2 = Block.parse("chiseled_deepslate")
        for x in range(ox + 1, ox + w - 1):
            for z in range(oz + 1, oz + d - 1):
                cur = compiler.grid.get(x, oy, z)
                if not _skip_floor_cell(x, z, cur):
                    compiler.grid.set(x, oy, z, b1 if ((x + z) % 2 == 0) else b2, "wall")
    else:
        wp = _wood_stone_palette(compiler)
        floor_sn = wp["floor"] if str(compiler.bp.get("style", "")).lower().strip() in ("medieval", "fantasy", "tudor", "cottage", "nordic") else compiler.pal.get("floor", "spruce_planks")
        wall_grad = compiler.pal.get("upper_wall_gradient", compiler.pal["wall_gradient"]) if v.get("use_upper_wall") else compiler.pal["wall_gradient"]
        wall_mid_sn = wall_grad[len(wall_grad) // 2] if wall_grad else "calcite"
        v_floor = _block_value(compiler, floor_sn)
        v_wall = _block_value(compiler, wall_mid_sn)
        # Floor/Wall contrast invariant: |V(floor) - V(wall)| >= 0.16 (never fall back to birch/oak on medieval/fantasy!)
        if abs(v_floor - v_wall) < 0.16:
            cands = ("dark_oak_planks", "spruce_planks", "deepslate_tiles") if v_wall >= 0.42 else ("spruce_planks", "tuff", "smooth_stone")
            best = max(cands, key=lambda c: abs(_block_value(compiler, c) - v_wall))
            floor_sn = best
        alt_sn = (
            "stripped_dark_oak_log[axis=x]" if "dark_oak" in floor_sn else (
                "stripped_spruce_log[axis=x]" if "spruce" in floor_sn else (
                    "chiseled_deepslate" if "deepslate" in floor_sn else f"{wp['log']}[axis=x]"
                )
            )
        )
        b1 = Block.parse(floor_sn)
        b2 = Block.parse(alt_sn)
        for x in range(ox + 1, ox + w - 1):
            for z in range(oz + 1, oz + d - 1):
                cur = compiler.grid.get(x, oy, z)
                if not _skip_floor_cell(x, z, cur):
                    is_stripe = ((z - oz) % 2 == 0) and (((x - ox) // 2) % 2 == 0)
                    compiler.grid.set(x, oy, z, b2 if is_stripe else b1, "wall")


def _apply_ceiling_beams(compiler: Any, v: Dict[str, Any], Block: Any) -> None:
    """v17+ Pro Ceiling: exposed joists, coffered grid, or octagonal tower rib ring (skipping stair_headroom)."""
    ox, oy, oz = v["origin"]
    w, h, d = v["size"]
    if h < 4:
        return
    y_ceil = oy + h - 1
    wp = _wood_stone_palette(compiler)
    beam_sn = wp["log"] if str(compiler.bp.get("style", "")).lower().strip() in ("medieval", "fantasy", "tudor", "cottage", "nordic") else compiler.pal.get("beam", wp["log"])
    corbel_sn = wp["stairs"] if str(compiler.bp.get("style", "")).lower().strip() in ("medieval", "fantasy", "tudor", "cottage", "nordic") else compiler.pal.get("corbel", wp["stairs"])
    sill_sn = wp["slab"] if str(compiler.bp.get("style", "")).lower().strip() in ("medieval", "fantasy", "tudor", "cottage", "nordic") else compiler.pal.get("sill", wp["slab"])
    shut_sn = wp["trapdoor"] if str(compiler.bp.get("style", "")).lower().strip() in ("medieval", "fantasy", "tudor", "cottage", "nordic") else compiler.pal.get("shutter", wp["trapdoor"])
    beam_blk = Block.parse(beam_sn)
    corbel_blk = Block.parse(corbel_sn)
    coffer_slab = Block.parse(sill_sn).with_props(type="top")
    coffer_trap = Block.parse(shut_sn).with_props(half="top", open="false")
    stair_hr = getattr(compiler, "stair_headroom", set())

    def _near_stair(px: int, py: int, pz: int) -> bool:
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if (px + dx, py + dy, pz + dz) in stair_hr:
                        return True
        return False

    if v.get("shape", "box") in ("octagonal", "circular"):
        cx_t, cz_t = ox + w // 2, oz + d // 2
        bx_b = beam_blk.with_props(axis="x") if "log" in beam_blk.short_name else beam_blk
        bz_b = beam_blk.with_props(axis="z") if "log" in beam_blk.short_name else beam_blk
        for x in range(ox + 1, ox + w - 1):
            for z in range(oz + 1, oz + d - 1):
                if compiler.grid.has(x, y_ceil, z) or (x, y_ceil, z) in stair_hr:
                    continue
                if z == cz_t:
                    compiler.grid.set(x, y_ceil, z, bx_b, "frame_roof")
                elif x == cx_t:
                    compiler.grid.set(x, y_ceil, z, bz_b, "frame_roof")
                elif abs(x - cx_t) <= 2 and abs(z - cz_t) <= 2:
                    compiler.grid.set(x, y_ceil, z, coffer_slab if (x + z) % 2 == 0 else coffer_trap, "frame_roof")
        if not compiler.grid.has(cx_t + 1, y_ceil - 1, cz_t + 1) and (cx_t + 1, y_ceil - 1, cz_t + 1) not in stair_hr:
            compiler.grid.set(cx_t + 1, y_ceil - 1, cz_t + 1, Block.parse("lantern[hanging=true]"), "accent")
        return

    is_coffered = bool(v.get("coffered", w >= 8 and d >= 8 and h >= 5)) and not is_scifi_style(compiler, v)
    if is_coffered:
        bz = beam_blk.with_props(axis="z") if "log" in beam_blk.short_name else beam_blk
        bx_b = beam_blk.with_props(axis="x") if "log" in beam_blk.short_name else beam_blk
        step_x = 3 if w <= 12 else 4
        step_z = 3 if d <= 12 else 4
        x_lines = set(range(ox + step_x, ox + w - 2, step_x))
        z_lines = set(range(oz + step_z, oz + d - 2, step_z))
        for x in range(ox + 1, ox + w - 1):
            for z in range(oz + 1, oz + d - 1):
                if compiler.grid.has(x, y_ceil, z) or _near_stair(x, y_ceil, z):
                    continue
                if x in x_lines:
                    compiler.grid.set(x, y_ceil, z, bz, "frame_roof")
                elif z in z_lines:
                    compiler.grid.set(x, y_ceil, z, bx_b, "frame_roof")
                elif ((x - ox) + (z - oz)) % 2 == 0:
                    compiler.grid.set(x, y_ceil, z, coffer_slab, "frame_roof")
                else:
                    compiler.grid.set(x, y_ceil, z, coffer_trap, "frame_roof")
        for bx in x_lines:
            if not compiler.grid.has(bx, y_ceil - 1, oz + 1) and not _near_stair(bx, y_ceil - 1, oz + 1):
                compiler.grid.set(bx, y_ceil - 1, oz + 1, corbel_blk.with_props(facing="north", half="top"), "frame_roof")
            if not compiler.grid.has(bx, y_ceil - 1, oz + d - 2) and not _near_stair(bx, y_ceil - 1, oz + d - 2):
                compiler.grid.set(bx, y_ceil - 1, oz + d - 2, corbel_blk.with_props(facing="south", half="top"), "frame_roof")
        return

    if w >= d:
        bz = beam_blk.with_props(axis="z") if "log" in beam_blk.short_name else beam_blk
        for bx in range(ox + 2, ox + w - 2, 3):
            for z in range(oz + 1, oz + d - 1):
                if not compiler.grid.has(bx, y_ceil, z) and not _near_stair(bx, y_ceil, z):
                    compiler.grid.set(bx, y_ceil, z, bz, "frame_roof")
            if h >= 5:
                if not compiler.grid.has(bx, y_ceil - 1, oz + 1) and not _near_stair(bx, y_ceil - 1, oz + 1):
                    compiler.grid.set(bx, y_ceil - 1, oz + 1, corbel_blk.with_props(facing="north", half="top"), "frame_roof")
                if not compiler.grid.has(bx, y_ceil - 1, oz + d - 2) and not _near_stair(bx, y_ceil - 1, oz + d - 2):
                    compiler.grid.set(bx, y_ceil - 1, oz + d - 2, corbel_blk.with_props(facing="south", half="top"), "frame_roof")
    else:
        bx_b = beam_blk.with_props(axis="x") if "log" in beam_blk.short_name else beam_blk
        for bz_c in range(oz + 2, oz + d - 2, 3):
            for x in range(ox + 1, ox + w - 1):
                if not compiler.grid.has(x, y_ceil, bz_c) and not _near_stair(x, y_ceil, bz_c):
                    compiler.grid.set(x, y_ceil, bz_c, bx_b, "frame_roof")
            if h >= 5:
                if not compiler.grid.has(ox + 1, y_ceil - 1, bz_c) and not _near_stair(ox + 1, y_ceil - 1, bz_c):
                    compiler.grid.set(ox + 1, y_ceil - 1, bz_c, corbel_blk.with_props(facing="west", half="top"), "frame_roof")
                if not compiler.grid.has(ox + w - 2, y_ceil - 1, bz_c) and not _near_stair(ox + w - 2, y_ceil - 1, bz_c):
                    compiler.grid.set(ox + w - 2, y_ceil - 1, bz_c, corbel_blk.with_props(facing="east", half="top"), "frame_roof")


def chair_facing_towards(cx: int, cz: int, tx: int, tz: int) -> str:
    """
    Minecraft stairs rule: the high backrest sits on the `facing` side!
    So a chair at (cx, cz) facing TOWARDS a table/hearth at (tx, tz) MUST have its
    backrest AWAY from the table:
      cx < tx (west of table)  -> backrest on west  -> facing="west"
      cx > tx (east of table)  -> backrest on east  -> facing="east"
      cz < tz (north of table) -> backrest on north -> facing="north"
      cz > tz (south of table) -> backrest on south -> facing="south"
    """
    dx = tx - cx
    dz = tz - cz
    if abs(dx) >= abs(dz):
        return "west" if dx > 0 else "east"
    return "north" if dz > 0 else "south"


def furnish_volume_smart(compiler: Any, v: Dict[str, Any], Block: Any, AIR: Any) -> bool:
    """
    v16 Pinterest & Pro-Builder Interior Planner (CloseeDBr, Tolkien Tavern, iBrew, iForge, Zeeno, Onuma, Uncle Cublay):
      - Contrasting patterned floors (parquet wood / checkered deepslate) + ONE cohesive bordered rug
      - Hidden ochre_froglight ONLY directly underneath a placed carpet tile (zero exposed glowing floor holes!)
      - Mathematically verified chair/sofa orientation via `chair_facing_towards()` (never facing away from tables!)
      - Built-in floor-to-ceiling hearths, framed bookshelf alcoves, bar counters, kitchen hoods, and greenery
      - Roles: tavern, wizard_parlor, living_room, main_hall, kitchen, enchanting_study, library,
               alchemy_lab, bedroom, workshop, forge, greenery, tower
    """
    role = v.get("role", "empty")
    if role in ("empty", "porch"):
        return True

    ox, oy, oz = v["origin"]
    w, h, d = v["size"]
    y = oy + 1
    cx, cz = ox + w // 2, oz + d // 2
    wp = _wood_stone_palette(compiler)
    stair_hr_global = getattr(compiler, "stair_headroom", set())

    # 1. Floor pattern & ceiling depth passes
    _apply_floor_pattern(compiler, v, Block)
    _apply_ceiling_beams(compiler, v, Block)

    # 2. Build 2D blocked mask (radius +-1 for center furniture) + strict_blocked (radius 0 for wall-hugging decor)
    blocked: Set[Tuple[int, int]] = set()
    strict_blocked: Set[Tuple[int, int]] = set()
    prot_zones = getattr(compiler, "protected_zones", set())
    for (px, py, pz) in compiler.protected_walkways:
        if oy <= py <= oy + 3:
            strict_blocked.add((px, pz))
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    blocked.add((px + dx, pz + dz))
    for (px, py, pz) in prot_zones:
        if oy - 1 <= py <= oy + 4:
            strict_blocked.add((px, pz))
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    blocked.add((px + dx, pz + dz))
    for (px, py, pz) in stair_hr_global:
        if oy <= py <= oy + 2:
            strict_blocked.add((px, pz))
    for x in range(ox, ox + w):
        for z in range(oz, oz + d):
            b0 = compiler.grid.get(x, y, z)
            if "door" in b0.short_name:
                for dx in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        blocked.add((x + dx, z + dz))
                strict_blocked.add((x, z))
                for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    strict_blocked.add((x + dx, z + dz))
            elif "campfire" in b0.short_name or "stairs" in b0.short_name:
                for dx in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        blocked.add((x + dx, z + dz))
                strict_blocked.add((x, z))

    def can_place(x: int, z: int, check_walk: bool = True) -> bool:
        if not (ox + 1 <= x <= ox + w - 2 and oz + 1 <= z <= oz + d - 2):
            return False
        if check_walk and (x, z) in blocked:
            return False
        return not compiler.grid.has(x, y, z)

    def put(x: int, yy: int, z: int, spec: str, check_walk: bool = True) -> bool:
        if yy == y and not can_place(x, z, check_walk=check_walk):
            return False
        if not (ox + 1 <= x <= ox + w - 2 and oz + 1 <= z <= oz + d - 2):
            return False
        if not compiler.grid.has(x, yy, z):
            compiler.grid.set(x, yy, z, Block.parse(spec), "accent")
            return True
        return False

    def lay_lit_carpet(x0: int, z0: int, x1: int, z1: int, primary: str = "red_carpet", border: str = "brown_carpet") -> None:
        """v18: Lay ONE neat, complete bordered rectangular rug (never 1-wide strips, jagged cuts, or stairwell hugs!)."""
        stair_hr = getattr(compiler, "stair_headroom", set())
        rx_lo, rx_hi = max(ox + 2, x0), min(ox + w - 3, x1)
        rz_lo, rz_hi = max(oz + 2, z0), min(oz + d - 3, z1)
        if rx_hi - rx_lo < 1 or rz_hi - rz_lo < 1:
            return

        def cell_ok(cx_k: int, cz_k: int) -> bool:
            if compiler.grid.has(cx_k, y, cz_k) or (cx_k, cz_k) in blocked:
                return False
            # Never lay carpet right next to a stairwell opening
            for dx_s in (-1, 0, 1):
                for dz_s in (-1, 0, 1):
                    if (cx_k + dx_s, y, cz_k + dz_s) in stair_hr or (cx_k + dx_s, y - 1, cz_k + dz_s) in stair_hr:
                        return False
            return True

        def _find_best_rug(x_lo: int, z_lo: int, x_hi: int, z_hi: int) -> Optional[Tuple[int, int, int, int]]:
            best_r = None
            best_a = 0
            for ax0 in range(x_lo, x_hi + 1):
                for az0 in range(z_lo, z_hi + 1):
                    for ax1 in range(ax0 + 1, x_hi + 1):
                        for az1 in range(az0 + 1, z_hi + 1):
                            rw, rd = ax1 - ax0 + 1, az1 - az0 + 1
                            area = rw * rd
                            if area <= best_a or rw < 2 or rd < 2 or (rw == 2 and rd == 2):
                                continue
                            if all(cell_ok(tx, tz) for tx in range(ax0, ax1 + 1) for tz in range(az0, az1 + 1)):
                                best_a = area
                                best_r = (ax0, az0, ax1, az1)
            return best_r

        # Prefer requested centered zone; if blocked by stair/balcony door, fall back to full room!
        best = _find_best_rug(rx_lo, rz_lo, rx_hi, rz_hi)
        if not best:
            best = _find_best_rug(ox + 2, oz + 2, ox + w - 3, oz + d - 3)
        if not best:
            return
        bx0, bz0, bx1, bz1 = best
        mx, mz = (bx0 + bx1) // 2, (bz0 + bz1) // 2
        for rx in range(bx0, bx1 + 1):
            for rz in range(bz0, bz1 + 1):
                is_edge = (rx in (bx0, bx1) or rz in (bz0, bz1))
                compiler.grid.set(rx, y, rz, Block.parse(border if is_edge else primary), "accent")
                if (rx == mx and rz == mz) or ((rx - mx) % 3 == 0 and (rz - mz) % 3 == 0):
                    compiler.grid.set(rx, oy, rz, Block.parse("sea_lantern" if is_scifi_style(compiler, v) else "ochre_froglight"), "accent")

    def add_tall_plant(x: int, z: int, pot: str = "decorated_pot", leaf: str = "flowering_azalea_leaves[persistent=true]") -> bool:
        if put(x, y, z, pot):
            put(x, y + 1, z, leaf, check_walk=False)
            return True
        return False

    def add_wall_shelf(x: int, z: int, top_item: str, wall_x: int, wall_z: int) -> None:
        if h < 4:
            return
        is_win = "glass" in compiler.grid.get(wall_x, y + 1, wall_z).short_name
        shelf_blk = f"{compiler.pal.get('shutter', 'spruce_trapdoor')}[half=top,open=false]" if is_win else f"{compiler.pal.get('sill', 'spruce_slab')}[type=top]"
        if put(x, y + 2, z, shelf_blk, check_walk=False):
            if h >= 5 and top_item:
                put(x, y + 3, z, top_item, check_walk=False)

    def add_balanced_shelf(cells: List[Tuple[int, int, int, int]], center_item: str = "decorated_pot", side_item: str = "candle[candles=2,lit=true]") -> None:
        """Balanced 3-wide wall shelf: larger focal item at center OR symmetric items at edges."""
        if h < 5 or len(cells) < 3:
            return
        sill_top = f"{compiler.pal.get('sill', 'spruce_slab')}[type=top]"
        valid = [(ix, iz, wx, wz) for (ix, iz, wx, wz) in cells[:3] if not compiler.grid.has(ix, y + 2, iz) and "glass" not in compiler.grid.get(wx, y + 1, wz).short_name]
        if len(valid) < 3:
            return
        for idx, (ix, iz, _, _) in enumerate(valid):
            put(ix, y + 2, iz, sill_top, check_walk=False)
            if idx == 1:
                put(ix, y + 3, iz, center_item, check_walk=False)
            else:
                put(ix, y + 3, iz, side_item, check_walk=False)

    def add_royal_chair(rx: int, rz: int, face_dir: str = "south") -> bool:
        """Stately armchair: bottom slab seat + double open trapdoors forming high backrest."""
        if not can_place(rx, rz):
            return False
        slab_sn = wp["slab"]
        shut_sn = wp["trapdoor"]
        opp_dir = {"north": "south", "south": "north", "east": "west", "west": "east"}.get(face_dir, "north")
        if not put(rx, y, rz, f"{slab_sn}[type=bottom]"):
            return False
        put(rx, y + 1, rz, f"{shut_sn}[facing={opp_dir},half=bottom,open=true]", check_walk=False)
        if h >= 4:
            put(rx, y + 2, rz, f"{shut_sn}[facing={opp_dir},half=top,open=true]", check_walk=False)
        return True

    def add_sofa(cells: List[Tuple[int, int]], face_dir: str) -> None:
        """Place spruce_stairs sofa row with spruce_wall_sign armrests at ends."""
        if not cells:
            return
        left_arm = _rot_dir(face_dir, 3)
        right_arm = _rot_dir(face_dir, 1)
        placed: List[Tuple[int, int]] = []
        for (sx, sz) in cells:
            if put(sx, y, sz, f"{wp['stairs']}[facing={face_dir},half=bottom]"):
                placed.append((sx, sz))
        if placed:
            for (ex, ez), arm_dir in ((placed[0], left_arm), (placed[-1], right_arm)):
                adx, adz = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}.get(arm_dir, (1, 0))
                ax, az = ex + adx, ez + adz
                if can_place(ax, az, check_walk=False) and (ax, y, az) not in stair_hr_global:
                    put(ax, y, az, f"{wp['sign']}[facing={arm_dir}]", check_walk=False)

    def add_chandelier() -> None:
        """Warm chain + spruce_fence + hanging lantern chandelier in spacious rooms."""
        if h < 5 or (cx, oy + h - 2, cz) in stair_hr_global or (cx, oy + h - 3, cz) in stair_hr_global:
            return
        if put(cx, oy + h - 1, cz, "chain", check_walk=False):
            put(cx, oy + h - 2, cz, wp["fence"], check_walk=False)
            if w >= 9 and d >= 9:
                for ldx, ldz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    if (cx + ldx, oy + h - 2, cz + ldz) not in stair_hr_global and (cx + ldx, oy + h - 3, cz + ldz) not in stair_hr_global:
                        if put(cx + ldx, oy + h - 2, cz + ldz, wp["fence"], check_walk=False):
                            put(cx + ldx, oy + h - 3, cz + ldz, "lantern[hanging=true]", check_walk=False)
            else:
                put(cx, oy + h - 3, cz, "lantern[hanging=true]", check_walk=False)

    def add_cabinet_wall_row(cells: List[Tuple[int, int, int, int, str]], base_items: List[str], overhead: bool = True) -> None:
        """Continuous built-in kitchen/storage/craft/alchemy counter + overhead hanging cabinets."""
        style_s = compiler.bp.get("style", "")
        for idx, (ix, iz, wx, wz, face) in enumerate(cells):
            if (ix, iz) in blocked or (ix, y, iz) in stair_hr_global:
                continue
            item = base_items[idx % len(base_items)].replace("{face}", face)
            if put(ix, y, iz, item):
                sn_b = item.split("[", 1)[0]
                if sn_b.endswith("_slab") or sn_b in ("barrel", "crafting_table", "smithing_table", "chest", "furnace", "smoker", "blast_furnace"):
                    top_deco = (
                        "brewing_stand" if (role == "alchemy_lab" and idx % 3 == 1) else
                        ("cake" if (role in ("kitchen", "bakery") and idx == 1) else
                         ("candle[candles=2,lit=true]" if idx % 3 == 0 else
                          ("lantern[hanging=false]" if idx % 3 == 1 else _pick_potted(ix, y + 1, iz, compiler.seed, style_s))))
                    )
                    if sn_b not in ("furnace", "smoker", "blast_furnace") or idx == 0:
                        put(ix, y + 1, iz, top_deco, check_walk=False)
            if overhead and h >= 5 and "glass" not in compiler.grid.get(wx, y + 1, wz).short_name and "glass" not in compiler.grid.get(wx, y + 2, wz).short_name:
                if (ix, y + 2, iz) in stair_hr_global:
                    continue
                cab_blk = (
                    f"{wp['trapdoor']}[facing={face},half=top,open=false]" if idx % 3 == 0 else
                    (f"barrel[facing={face}]" if idx % 3 == 1 else f"{wp['slab']}[type=top]")
                )
                if put(ix, y + 2, iz, cab_blk, check_walk=False):
                    if h >= 6 and idx % 2 == 0:
                        ov_deco = "lantern[hanging=false]" if idx % 4 == 0 else (_pick_potted(ix, y + 3, iz, compiler.seed, style_s) if idx % 4 == 2 else "candle[candles=2,lit=true]")
                        put(ix, y + 3, iz, ov_deco, check_walk=False)

    def add_window_curtains() -> None:
        """Add hanging banner curtains beside interior wall windows (recording banner block entities when supported)."""
        if is_scifi_style(compiler, v) or h < 4:
            return
        banner_color = "red" if role in ("tavern", "living_room", "main_hall", "bedroom") else ("purple" if role in ("enchanting_study", "library") else "cyan")
        banner_sn = f"{banner_color}_wall_banner"
        stair_hr = getattr(compiler, "stair_headroom", set())
        walls_scan = [
            ([(x, oz + 1, x, oz, "south") for x in range(ox + 2, ox + w - 2)]),
            ([(x, oz + d - 2, x, oz + d - 1, "north") for x in range(ox + 2, ox + w - 2)]),
            ([(ox + 1, z, ox, z, "east") for z in range(oz + 2, oz + d - 2)]),
            ([(ox + w - 2, z, ox + w - 1, z, "west") for z in range(oz + 2, oz + d - 2)]),
        ]
        placed_b = 0
        for row in walls_scan:
            for idx, (ix, iz, wx, wz, in_face) in enumerate(row):
                if placed_b >= 6:
                    return
                if "glass" not in compiler.grid.get(wx, y + 1, wz).short_name:
                    continue
                for nb_i in (idx - 1, idx + 1):
                    if not (0 <= nb_i < len(row)):
                        continue
                    nx, nz, nwx, nwz, _ = row[nb_i]
                    wsn = compiler.grid.get(nwx, y + 1, nwz).short_name
                    if "glass" in wsn or "door" in wsn or not compiler.grid.has(nwx, y + 1, nwz):
                        continue
                    if (nx, y + 1, nz) in stair_hr or compiler.grid.has(nx, y + 1, nz):
                        continue
                    compiler.grid.set(nx, y + 1, nz, Block.parse(f"{banner_sn}[facing={in_face}]"), "accent")
                    if hasattr(compiler.grid, "set_block_entity"):
                        compiler.grid.set_block_entity(
                            nx, y + 1, nz, "minecraft:banner",
                            {"patterns": [{"pattern": "minecraft:gradient", "color": "white"}]},
                        )
                    placed_b += 1

    def build_internal_partition() -> None:
        """Onuma + Zeeno interior room partition for large upper floors (oy>=4, w>=10, d>=9)."""
        if oy < 4 or w < 10 or d < 9 or v.get("shape", "box") != "box":
            return
        if role not in ("bedroom", "living_room", "main_hall"):
            return
        stair_hr = getattr(compiler, "stair_headroom", set())
        prot_zones_p = getattr(compiler, "protected_zones", set())
        px = ox + w - 4
        for cand_x in (ox + w - 4, ox + w - 5, ox + 4):
            if not (ox + 3 <= cand_x <= ox + w - 3):
                continue
            bad = False
            for z in range(oz + 1, oz + d - 1):
                if (
                    (cand_x, z) in blocked
                    or (cand_x, y, z) in stair_hr
                    or (cand_x, y + 1, z) in stair_hr
                    or (cand_x, y, z) in prot_zones_p
                    or (cand_x, y + 1, z) in prot_zones_p
                ):
                    bad = True
                    break
                if "door" in compiler.grid.get(cand_x, y, oz).short_name or "door" in compiler.grid.get(cand_x, y, oz + d - 1).short_name:
                    bad = True
                    break
            if not bad:
                px = cand_x
                break
        else:
            return

        wall_light = Block.parse((compiler.pal.get("upper_wall_gradient") or compiler.pal.get("wall_gradient") or ["calcite"])[-1])
        frame_b = Block.parse(compiler.pal.get("frame", "dark_oak_log"))
        if "log" in frame_b.short_name:
            frame_b = frame_b.with_props(axis="y")
        beam_b = Block.parse(compiler.pal.get("beam", "stripped_dark_oak_log"))
        if "log" in beam_b.short_name:
            beam_b = beam_b.with_props(axis="z")
        door_z = oz + d // 2
        for z in range(oz + 1, oz + d - 1):
            is_door = (z in (door_z, door_z - 1))
            for yy in range(y, oy + h - 1):
                if is_door and yy <= y + 1:
                    compiler.grid.set(px, yy, z, AIR)
                    if yy == y:
                        blocked.add((px, z))
                        blocked.add((px - 1, z))
                        blocked.add((px + 1, z))
                        compiler.protected_walkways.add((px, y, z))
                        compiler.protected_walkways.add((px - 1, y, z))
                        compiler.protected_walkways.add((px + 1, y, z))
                elif is_door and yy == y + 2:
                    compiler.grid.set(px, yy, z, beam_b, "frame_roof")
                elif z in (oz + 1, oz + d - 2, door_z - 2, door_z + 1):
                    compiler.grid.set(px, yy, z, frame_b, "frame_roof")
                else:
                    compiler.grid.set(px, yy, z, wall_light, "wall")
            if not is_door:
                blocked.add((px, z))
        side_x = (ox + w - 2) if px >= ox + w // 2 else (ox + 1)
        if not compiler.grid.has(side_x, y, oz + 2):
            put(side_x, y, oz + 2, "bookshelf", check_walk=False)
            put(side_x, y + 1, oz + 2, "lantern[hanging=false]", check_walk=False)
        if not compiler.grid.has(side_x, y, oz + d - 3):
            put(side_x, y, oz + d - 3, "barrel[facing=up]", check_walk=False)

    def add_dining_set(tx: int, tz: int, chair_mat: Optional[str] = None) -> None:
        """Place a centered table with chairs strictly facing TOWARDS the table (zero backwards chairs!)."""
        cmat = chair_mat or wp["stairs"]
        if not can_place(tx, tz, check_walk=False):
            return
        if put(tx, y, tz, f"{wp['slab']}[type=top]", check_walk=False):
            put(tx, y + 1, tz, "candle[candles=3,lit=true]", check_walk=False)
            for cx_c, cz_c in ((tx - 1, tz), (tx + 1, tz)):
                if can_place(cx_c, cz_c):
                    f = chair_facing_towards(cx_c, cz_c, tx, tz)
                    put(cx_c, y, cz_c, f"{cmat}[facing={f},half=bottom]")

    def add_full_hearth(hx: int, hz: int, wall_dir: str = "north") -> bool:
        """Built-in floor-to-ceiling deepslate fireplace with campfire, iron grate, spruce mantle & side cabinets."""
        if not can_place(hx, hz):
            return False
        in_face = {"north": "south", "south": "north", "west": "east", "east": "west"}.get(wall_dir, "south")
        along_x = wall_dir in ("north", "south")
        step_x, step_z = (1, 0) if along_x else (0, 1)
        left_f = "east" if along_x else "south"
        right_f = "west" if along_x else "north"
        lx, lz = hx - step_x, hz - step_z
        rx, rz = hx + step_x, hz + step_z
        if not (can_place(lx, lz) and can_place(rx, rz)):
            return False
        put(lx, y, lz, wp["stone"])
        put(rx, y, rz, wp["stone"])
        put(hx, y, hz, "campfire[lit=true]")
        put(lx, y + 1, lz, f"{wp['stone_stairs']}[facing={left_f},half=top]", check_walk=False)
        put(rx, y + 1, rz, f"{wp['stone_stairs']}[facing={right_f},half=top]", check_walk=False)
        put(hx, y + 1, hz, "iron_bars", check_walk=False)
        # Spruce slab mantle with potted plant, candle & lantern
        put(hx, y + 2, hz, f"{wp['slab']}[type=top]", check_walk=False)
        put(lx, y + 2, lz, f"{wp['slab']}[type=top]", check_walk=False)
        put(rx, y + 2, rz, f"{wp['slab']}[type=top]", check_walk=False)
        if h >= 5:
            put(lx, y + 3, lz, "candle[candles=2,lit=true]", check_walk=False)
            put(rx, y + 3, rz, _pick_potted(rx, y + 3, rz, compiler.seed, compiler.bp.get("style", "")), check_walk=False)
        for cy_h in range(y + 3, oy + h):
            put(hx, cy_h, hz, wp["stone_alt"] if cy_h % 2 == 0 else wp["stone"], check_walk=False)
        # Built-in flanking cabinets (bookshelf / chiseled_bookshelf / barrel) up to ceiling
        for side_s in (-2, 2):
            cx_s, cz_s = hx + side_s * step_x, hz + side_s * step_z
            if not can_place(cx_s, cz_s):
                continue
            wx_s = cx_s + (0 if along_x else (-1 if wall_dir == "west" else 1))
            wz_s = cz_s + ((-1 if wall_dir == "north" else 1) if along_x else 0)
            if "glass" in compiler.grid.get(wx_s, y + 1, wz_s).short_name or "door" in compiler.grid.get(wx_s, y, wz_s).short_name:
                continue
            for cy_c in range(y, min(oy + h - 1, y + 4)):
                blk_c = (
                    f"barrel[facing={in_face}]" if cy_c == y else
                    (f"chiseled_bookshelf[facing={in_face}]" if cy_c == y + 2 else "bookshelf")
                )
                put(cx_s, cy_c, cz_s, blk_c, check_walk=False)
        return True

    def find_and_build_hearth(preferred: Tuple[str, ...] = ("north", "east", "west", "south")) -> bool:
        """Pick the cleanest free 3-wide solid wall span and build a deepslate fireplace + side cabinets."""
        if v.get("shape", "box") in ("octagonal", "circular"):
            return False
        for wd in preferred:
            along_x = wd in ("north", "south")
            if along_x:
                iz = oz + 1 if wd == "north" else oz + d - 2
                wz = oz if wd == "north" else oz + d - 1
                cands = sorted(range(ox + 2, ox + w - 2), key=lambda c: abs(c - cx))
                for hx in cands:
                    if any(
                        "glass" in compiler.grid.get(hx + dd, y + 1, wz).short_name
                        or "door" in compiler.grid.get(hx + dd, y, wz).short_name
                        or (hx + dd, iz) in blocked
                        or compiler.grid.has(hx + dd, y, iz)
                        for dd in (-1, 0, 1)
                    ):
                        continue
                    if add_full_hearth(hx, iz, wd):
                        return True
            else:
                ix = ox + 1 if wd == "west" else ox + w - 2
                wx = ox if wd == "west" else ox + w - 1
                cands = sorted(range(oz + 2, oz + d - 2), key=lambda c: abs(c - cz))
                for hz in cands:
                    if any(
                        "glass" in compiler.grid.get(wx, y + 1, hz + dd).short_name
                        or "door" in compiler.grid.get(wx, y, hz + dd).short_name
                        or (ix, hz + dd) in blocked
                        or compiler.grid.has(ix, y, hz + dd)
                        for dd in (-1, 0, 1)
                    ):
                        continue
                    if add_full_hearth(ix, hz, wd):
                        return True
        return False

    def fill_large_voids() -> None:
        """Ensure spacious rooms never leave an awkward empty 3x3 patch (respecting blocked/stair zones)."""
        if v.get("shape", "box") in ("octagonal", "circular") or w < 8 or d < 8:
            return
        style_s = compiler.bp.get("style", "")
        for vx in range(ox + 2, ox + w - 2):
            for vz in range(oz + 2, oz + d - 2):
                empty_3 = True
                for dx_v in (-1, 0, 1):
                    for dz_v in (-1, 0, 1):
                        if (vx + dx_v, vz + dz_v) in blocked or compiler.grid.has(vx + dx_v, y, vz + dz_v):
                            empty_3 = False
                            break
                        if (vx + dx_v, y, vz + dz_v) in stair_hr_global or (vx + dx_v, y - 1, vz + dz_v) in stair_hr_global:
                            empty_3 = False
                            break
                    if not empty_3:
                        break
                if empty_3:
                    lay_lit_carpet(vx - 1, vz - 1, vx + 1, vz + 1, "brown_carpet", "gray_carpet")
                    if put(vx, y, vz, f"{wp['slab']}[type=top]", check_walk=False):
                        put(vx, y + 1, vz, _pick_potted(vx, y + 1, vz, compiler.seed, style_s) if (vx + vz) % 2 == 0 else "candle[candles=2,lit=true]", check_walk=False)

    def polish_bare_walls() -> None:
        """Break up any 3+ block bare inner wall runs with built-in barrels, bookshelves, shelves, candles, or plants."""
        if v.get("shape", "box") in ("octagonal", "circular"):
            return
        if is_scifi_style(compiler, v):
            props = [
                ("polished_blackstone_bricks", "cyan_stained_glass"),
                ("observer[facing=south]", "iron_trapdoor[half=bottom,open=false]"),
                ("polished_deepslate", "sea_lantern"),
                ("deepslate_tiles", "magenta_stained_glass"),
            ]
        else:
            props = [
                ("barrel[facing=south]", "candle[candles=2,lit=true]"),
                ("chiseled_bookshelf[facing=south]", _pick_potted(ox + 1, y + 1, oz + 1, compiler.seed, compiler.bp.get("style", ""))),
                ("bookshelf", "lantern[hanging=false]"),
                ("decorated_pot", "flowering_azalea_leaves[persistent=true]"),
            ]
        p_idx = 0
        run_limit = 3 if is_scifi_style(compiler, v) else 2
        walls_spec = [
            ([(x, oz + 1, x, oz, "south") for x in range(ox + 2, ox + w - 2)]),
            ([(x, oz + d - 2, x, oz + d - 1, "north") for x in range(ox + 2, ox + w - 2)]),
            ([(ox + 1, z, ox, z, "east") for z in range(oz + 2, oz + d - 2)]),
            ([(ox + w - 2, z, ox + w - 1, z, "west") for z in range(oz + 2, oz + d - 2)]),
        ]
        for cells in walls_spec:
            run = 0
            for (ix, iz, wx, wz, face) in cells:
                if compiler.grid.has(ix, y, iz) or (ix, iz) in strict_blocked or (ix, y, iz) in stair_hr_global or "glass" in compiler.grid.get(wx, y + 1, wz).short_name or "door" in compiler.grid.get(wx, y, wz).short_name:
                    run = 0
                    continue
                run += 1
                if run >= run_limit:
                    base_p, top_p = props[p_idx % len(props)]
                    base_p = base_p.replace("facing=south", f"facing={face}")
                    if put(ix, y, iz, base_p, check_walk=False):
                        put(ix, y + 1, iz, top_p, check_walk=False)
                        shelf_top = ("end_rod[facing=up]" if p_idx % 2 == 0 else "iron_bars") if is_scifi_style(compiler, v) else ("candle[candles=2,lit=true]" if p_idx % 2 == 0 else _pick_potted(ix, y + 1, iz, compiler.seed, compiler.bp.get("style", "")))
                        add_wall_shelf(ix, iz, shelf_top, wx, wz)
                        p_idx += 1
                        run = 0

    # --- 0. v20 Cyberpunk / Sci-Fi / Expressionist Rooms (strictly isolated — zero impact on fantasy/medieval!) ---
    if is_scifi_style(compiler, v):
        scifi_role = role
        if scifi_role in ("main_hall", "living_room", "tavern"):
            scifi_role = "neon_lounge"
        elif scifi_role in ("enchanting_study", "alchemy_lab", "library", "workshop", "forge"):
            scifi_role = "cyber_lab"

        if scifi_role == "cyber_lab":
            # Holographic central console + observer workstation bays + glowing floor conduits
            if put(cx, y, cz, "sea_lantern", check_walk=False):
                put(cx, y + 1, cz, "cyan_stained_glass", check_walk=False)
                if h >= 5:
                    put(cx, y + 2, cz, "end_rod[facing=up]", check_walk=False)
            for sx_c, sz_c in ((cx - 2, cz), (cx + 2, cz)):
                if can_place(sx_c, sz_c):
                    f = chair_facing_towards(sx_c, sz_c, cx, cz)
                    put(sx_c, y, sz_c, f"polished_blackstone_stairs[facing={f},half=bottom]")
            # North & West tech consoles (observers + slabs + cyan/magenta glass monitors)
            for tx in range(ox + 2, min(ox + w - 2, ox + 7)):
                if put(tx, y, oz + 1, "polished_blackstone_slab[type=top]"):
                    put(tx, y + 1, oz + 1, "observer[facing=south]" if tx % 2 == 0 else "cyan_stained_glass_pane", check_walk=False)
            for tz in range(oz + 2, min(oz + d - 2, oz + 6)):
                if put(ox + 1, y, tz, "polished_deepslate"):
                    put(ox + 1, y + 1, tz, "crafter" if tz % 2 == 0 else "magenta_stained_glass", check_walk=False)
                    if h >= 5:
                        put(ox + 1, y + 2, tz, "iron_bars", check_walk=False)
            # East reagent / containment tubes
            for tz in range(oz + 2, min(oz + d - 2, oz + 6), 2):
                if put(ox + w - 2, y, tz, "sea_lantern"):
                    put(ox + w - 2, y + 1, tz, "cyan_stained_glass", check_walk=False)
                    if h >= 5:
                        put(ox + w - 2, y + 2, tz, "polished_blackstone_slab[type=bottom]", check_walk=False)
            lay_lit_carpet(cx - 2, cz - 1, cx + 2, cz + 2, "cyan_carpet", "black_carpet")
            polish_bare_walls()
            return True

        if scifi_role == "server_room":
            # Twin floor-to-ceiling blackstone/deepslate server racks with observer/lamp fronts
            for rx in (ox + 1, ox + w - 2):
                face_r = "east" if rx == ox + 1 else "west"
                for rz in range(oz + 2, oz + d - 2):
                    if rz % 3 == 0:
                        continue
                    if put(rx, y, rz, "polished_blackstone_bricks"):
                        put(rx, y + 1, rz, f"observer[facing={face_r}]", check_walk=False)
                        if h >= 5:
                            put(rx, y + 2, rz, "sea_lantern" if rz % 2 == 0 else "deepslate_tiles", check_walk=False)
                        if h >= 6:
                            put(rx, y + 3, rz, "iron_bars", check_walk=False)
            # Central diagnostic terminal
            if put(cx, y, oz + 2, "polished_blackstone_slab[type=top]"):
                put(cx, y + 1, oz + 2, "light_blue_stained_glass_pane", check_walk=False)
            lay_lit_carpet(cx - 1, cz - 2, cx + 1, cz + 2, "light_blue_carpet", "gray_carpet")
            polish_bare_walls()
            return True

        if scifi_role == "neon_lounge":
            # Sleek cyberpunk lounge: glowing low table, L-sofa, neon bar counter, zero rustic wood/campfires!
            if put(cx, y, cz, "sea_lantern", check_walk=False):
                put(cx, y + 1, cz, "cyan_carpet", check_walk=False)
            for sx_c, sz_c in ((cx - 1, cz - 1), (cx, cz - 1), (cx + 1, cz - 1)):
                if can_place(sx_c, sz_c):
                    put(sx_c, y, sz_c, "polished_blackstone_stairs[facing=north,half=bottom]")
            for sx_c, sz_c in ((cx - 1, cz + 1), (cx + 1, cz + 1)):
                if can_place(sx_c, sz_c):
                    put(sx_c, y, sz_c, "polished_blackstone_stairs[facing=south,half=bottom]")
            # West neon bar counter
            for bz in range(oz + 2, min(oz + d - 2, oz + 7)):
                if put(ox + 2, y, bz, "polished_blackstone_slab[type=top]"):
                    if bz % 2 == 0:
                        put(ox + 2, y + 1, bz, "end_rod[facing=up]" if bz == oz + 2 else "magenta_stained_glass_pane", check_walk=False)
            # East holographic display wall
            for bz in range(oz + 2, min(oz + d - 2, oz + 6)):
                if put(ox + w - 2, y, bz, "polished_deepslate"):
                    put(ox + w - 2, y + 1, bz, "cyan_stained_glass" if bz % 2 == 0 else "sea_lantern", check_walk=False)
                    if h >= 5:
                        put(ox + w - 2, y + 2, bz, "iron_bars", check_walk=False)
            lay_lit_carpet(cx - 2, cz - 2, cx + 2, cz + 2, "magenta_carpet", "black_carpet")
            polish_bare_walls()
            return True

        if scifi_role == "tower":
            # Sleek vertical cyber spire chambers (zero barrels, flower pots, or wooden logs)
            for floor_dy in range(0, h - 2, 6):
                fy = oy + 1 + floor_dy
                if not compiler.grid.has(cx, fy, cz) and (cx, cz) not in blocked:
                    compiler.grid.set(cx, fy - 1, cz, Block.parse("sea_lantern"), "accent")
                    compiler.grid.set(cx, fy, cz, Block.parse("cyan_carpet"), "accent")
                put(ox + 2, fy, oz + 2, "polished_blackstone_bricks", check_walk=False)
                put(ox + 2, fy + 1, oz + 2, "cyan_stained_glass", check_walk=False)
                put(ox + w - 3, fy, oz + 2, "observer[facing=south]", check_walk=False)
                put(ox + w - 3, fy + 1, oz + 2, "end_rod[facing=up]", check_walk=False)
                put(ox + 2, fy, oz + d - 3, "polished_deepslate", check_walk=False)
                put(ox + 2, fy + 1, oz + d - 3, "magenta_stained_glass", check_walk=False)
            return True

        if scifi_role == "bedroom":
            # Modern cyber capsule suite
            if can_place(ox + 2, oz + 1) and can_place(ox + 2, oz + 2):
                compiler.grid.set(ox + 2, y, oz + 1, Block.parse("cyan_bed[facing=north,part=head]"), "accent")
                compiler.grid.set(ox + 2, y, oz + 2, Block.parse("cyan_bed[facing=north,part=foot]"), "accent")
                if put(ox + 3, y, oz + 1, "polished_blackstone_slab[type=top]"):
                    put(ox + 3, y + 1, oz + 1, "end_rod[facing=up]", check_walk=False)
            for bz in range(oz + 2, min(oz + d - 2, oz + 5)):
                if put(ox + w - 2, y, bz, "polished_deepslate"):
                    put(ox + w - 2, y + 1, bz, "light_blue_stained_glass_pane", check_walk=False)
            lay_lit_carpet(cx - 1, cz - 1, cx + 1, cz + 1, "cyan_carpet", "black_carpet")
            polish_bare_walls()
            return True

    # --- 1. Tavern (Tolkien Tavern + CloseeDBr — spruce + dark_oak + deepslate) ---
    if role == "tavern":
        sill_top = f"{wp['slab']}[type=top]"
        find_and_build_hearth(("north", "east", "west"))
        # West bar counter: barrels + top slabs + brewing stand + sea_pickle mugs
        for i, bz in enumerate(range(oz + 2, min(oz + 7, oz + d - 2))):
            if i in (0, 4):
                if put(ox + 2, y, bz, "barrel[facing=up]"):
                    put(ox + 2, y + 1, bz, "lantern[hanging=false]" if i == 0 else "sea_pickle[pickles=2,waterlogged=false]", check_walk=False)
            else:
                if put(ox + 2, y, bz, sill_top):
                    put(ox + 2, y + 1, bz, "brewing_stand" if i == 2 else _pick_potted(ox + 2, y + 1, bz, compiler.seed, compiler.bp.get("style", "")), check_walk=False)
        add_cabinet_wall_row(
            [(ox + 1, bz, ox, bz, "east") for bz in range(oz + 2, min(oz + 7, oz + d - 2))],
            ["barrel[facing={face}]", "chest[facing={face}]", "smoker[facing={face},lit=true]", "water_cauldron[level=3]", "crafting_table"],
        )
        add_dining_set(cx, cz + 1, wp["stairs"])
        if w >= 12:
            add_dining_set(ox + w - 4, oz + d - 3, wp["stairs"])
        lay_lit_carpet(cx - 2, cz - 1, cx + 2, cz + 2, "red_carpet", "brown_carpet")
        # East bookshelf & barrel wainscot + upper shelf
        add_cabinet_wall_row(
            [(ox + w - 2, bz, ox + w - 1, bz, "west") for bz in range(oz + 2, min(oz + 7, oz + d - 2))],
            ["bookshelf", "chiseled_bookshelf[facing={face}]", "barrel[facing={face}]", "bookshelf"],
        )
        for wx_b, wz_b in ((ox + w - 3, oz + 1), (ox + 1, oz + d - 2)):
            if put(wx_b, y, wz_b, "barrel[facing=south]"):
                put(wx_b, y + 1, wz_b, "barrel[facing=up]", check_walk=False)
                put(wx_b, y + 2, wz_b, "candle[candles=2,lit=true]", check_walk=False)
        add_sofa([(ox + 3, oz + d - 2), (ox + 4, oz + d - 2)], "north")
        add_chandelier()
        add_window_curtains()
        add_tall_plant(ox + w - 2, oz + d - 2, "decorated_pot", "flowering_azalea_leaves[persistent=true]")
        add_tall_plant(ox + 1, oz + 1, "composter", "azalea_leaves[persistent=true]")
        polish_bare_walls()
        fill_large_voids()
        return True

    # --- 2. Wizard Parlor / Living Room (CloseeDBr Living Room — built-in fireplace + adaptive sofa island) ---
    if role in ("wizard_parlor", "living_room", "main_hall"):
        build_internal_partition()
        find_and_build_hearth(("north", "east", "west", "south"))
        lay_lit_carpet(cx - 2, cz - 2, cx + 2, cz + 2, "red_carpet", "brown_carpet")
        # Adaptively place cozy seating island on the clearest zone (so balcony/stair never leaves room empty!)
        seated = False
        for odx, odz in ((0, 0), (2, 0), (-2, 0), (0, -1), (0, 1), (3, -1), (-3, 0)):
            scx, scz = cx + odx, cz + odz
            if not (ox + 3 <= scx <= ox + w - 4 and oz + 3 <= scz <= oz + d - 4):
                continue
            if all(can_place(scx + dx_t, scz + dz_t) for dx_t, dz_t in ((0, 0), (-1, 1), (0, 1), (1, 1))):
                add_sofa([(scx - 1, scz + 1), (scx, scz + 1), (scx + 1, scz + 1)], "north")
                if put(scx, y, scz, f"{wp['slab']}[type=top]"):
                    put(scx, y + 1, scz, "cake" if role == "main_hall" else "candle[candles=3,lit=true]", check_walk=False)
                if can_place(scx + 1, scz) and put(scx + 1, y, scz, f"{wp['slab']}[type=top]"):
                    put(scx + 1, y + 1, scz, _pick_potted(scx + 1, y + 1, scz, compiler.seed, compiler.bp.get("style", "")), check_walk=False)
                if w >= 9 and d >= 7 and can_place(scx - 2, scz):
                    add_royal_chair(scx - 2, scz, "east")
                seated = True
                break
        if not seated:
            add_sofa([(cx - 1, cz + 2), (cx, cz + 2), (cx + 1, cz + 2)], "north")
            if put(cx, y, cz, f"{wp['slab']}[type=top]", check_walk=False):
                put(cx, y + 1, cz, "candle[candles=3,lit=true]", check_walk=False)
        # Secondary side reading/display bench + rug on large rooms
        if w >= 10:
            lay_lit_carpet(ox + w - 5, oz + 2, ox + w - 2, oz + d - 3, "brown_carpet", "gray_carpet")
            for dx_r, dz_r in ((2, 0), (3, -1), (2, 1), (3, 1)):
                if can_place(cx + dx_r, cz + dz_r):
                    if put(cx + dx_r, y, cz + dz_r, f"{wp['slab']}[type=top]"):
                        put(cx + dx_r, y + 1, cz + dz_r, _pick_potted(cx + dx_r, y + 1, cz + dz_r, compiler.seed, compiler.bp.get("style", "")), check_walk=False)
                        if can_place(cx + dx_r - 1, cz + dz_r):
                            put(cx + dx_r - 1, y, cz + dz_r, f"{wp['stairs']}[facing=east,half=bottom]")
                        break
        # Framed library/cabinet alcove along free east & west & south walls
        east_row = [(ox + w - 2, bz, ox + w - 1, bz, "west") for bz in range(oz + 2, oz + d - 2)]
        for idx, (ix, iz, wx, wz, face) in enumerate(east_row):
            if (ix, iz) in strict_blocked or (ix, y, iz) in stair_hr_global or "glass" in compiler.grid.get(wx, y + 1, wz).short_name:
                continue
            if idx % 3 == 0:
                for py_l in range(y, min(oy + h - 1, y + 4)):
                    put(ix, py_l, iz, f"{wp['log']}[axis=y]", check_walk=False)
            elif put(ix, y, iz, "chiseled_bookshelf[facing=west]" if idx % 2 == 1 else "bookshelf", check_walk=False):
                put(ix, y + 1, iz, "bookshelf" if idx % 2 == 1 else "chiseled_bookshelf[facing=west]", check_walk=False)
                if h >= 5:
                    put(ix, y + 2, iz, "lantern[hanging=false]" if idx % 2 == 1 else _pick_potted(ix, y + 2, iz, compiler.seed, compiler.bp.get("style", "")), check_walk=False)
        add_cabinet_wall_row(
            [(ox + 1, bz, ox, bz, "east") for bz in range(oz + 2, oz + d - 2)],
            ["barrel[facing={face}]", "chiseled_bookshelf[facing={face}]", "bookshelf", "chest[facing={face}]"],
        )
        add_tall_plant(ox + 1, oz + 1, "decorated_pot", "flowering_azalea_leaves[persistent=true]")
        add_tall_plant(ox + w - 2, oz + 1, "composter", "azalea_leaves[persistent=true]")
        add_window_curtains()
        add_chandelier()
        polish_bare_walls()
        fill_large_voids()
        return True

    # --- 3. Enchanting Study / Ornate Library ---
    if role in ("enchanting_study", "library", "grand_library"):
        find_and_build_hearth(("east", "north", "west", "south"))
        put(cx, y, cz, "enchanting_table" if role == "enchanting_study" else "lectern[facing=south]", check_walk=False)
        lay_lit_carpet(cx - 2, cz - 2, cx + 2, cz + 2, "red_carpet" if role != "enchanting_study" else "purple_carpet", "brown_carpet")
        # Rows of bookshelves & chiseled_bookshelves framed by stripped_spruce_log pillars
        for idx, bx in enumerate(range(ox + 2, ox + w - 2)):
            if (bx, oz + 1) not in blocked and "glass" not in compiler.grid.get(bx, y + 1, oz).short_name:
                if idx % 4 == 0:
                    for py_l in range(y, min(oy + h - 1, y + 4)):
                        put(bx, py_l, oz + 1, f"{wp['log']}[axis=y]", check_walk=False)
                else:
                    btype = "chiseled_bookshelf[facing=south]" if idx % 2 == 1 else "bookshelf"
                    if put(bx, y, oz + 1, btype):
                        put(bx, y + 1, oz + 1, "bookshelf" if idx % 2 == 1 else "chiseled_bookshelf[facing=south]", check_walk=False)
                        if h >= 5:
                            put(bx, y + 2, oz + 1, "candle[candles=3,lit=true]" if idx % 3 == 0 else "bookshelf", check_walk=False)
        add_cabinet_wall_row(
            [(ox + 1, bz, ox, bz, "east") for bz in range(oz + 2, oz + d - 2)],
            ["bookshelf", "chiseled_bookshelf[facing={face}]", "barrel[facing={face}]", "chest[facing={face}]"],
        )
        add_cabinet_wall_row(
            [(ox + w - 2, bz, ox + w - 1, bz, "west") for bz in range(oz + 2, oz + d - 2)],
            ["chiseled_bookshelf[facing={face}]", "bookshelf", "barrel[facing={face}]"],
        )
        put(ox + 1, y, oz + 4, "lectern[facing=east]")
        put(ox + w - 2, y + 1, oz + 2, "amethyst_cluster[facing=up]", check_walk=False)
        if role in ("library", "grand_library"):
            add_sofa([(cx - 1, cz + 2), (cx + 1, cz + 2)], "north")
        add_tall_plant(ox + w - 2, oz + d - 2, "decorated_pot", "flowering_azalea_leaves[persistent=true]")
        add_window_curtains()
        add_chandelier()
        polish_bare_walls()
        fill_large_voids()
        return True

    # --- 4. Alchemy Lab (Dense apothecary wall units + island + hanging cabinets) ---
    if role == "alchemy_lab":
        add_cabinet_wall_row(
            [(bx, oz + 1, bx, oz, "south") for bx in range(ox + 2, ox + w - 2)],
            ["barrel[facing={face}]", f"{wp['slab']}[type=top]", "water_cauldron[level=3]", "chest[facing={face}]", "smoker[facing={face},lit=true]", "crafting_table"],
        )
        add_cabinet_wall_row(
            [(ox + w - 2, bz, ox + w - 1, bz, "west") for bz in range(oz + 2, ox + d - 2)],
            ["chiseled_bookshelf[facing={face}]", "barrel[facing={face}]", "crafting_table", f"{wp['slab']}[type=top]"],
        )
        add_cabinet_wall_row(
            [(ox + 1, bz, ox, bz, "east") for bz in range(oz + 2, ox + d - 2)],
            ["soul_sand", "chest[facing={face}]", "barrel[facing={face}]", "ender_chest[facing={face}]"],
        )
        for bz_nw in (oz + 2, oz + 3):
            if compiler.grid.get(ox + 1, y, bz_nw).short_name == "soul_sand":
                put(ox + 1, y + 1, bz_nw, "nether_wart[age=3]", check_walk=False)
        # Central apothecary work island + bordered rug (adaptively shifted around stairs/doors)
        lay_lit_carpet(cx - 2, cz - 2, cx + 2, cz + 2, "brown_carpet", "gray_carpet")
        for odx, odz in ((0, 0), (2, 0), (-2, 0), (0, 2), (0, -2), (-3, 0), (3, 0)):
            icx, icz = cx + odx, cz + odz
            if can_place(icx, icz) and put(icx, y, icz, f"{wp['slab']}[type=top]"):
                put(icx, y + 1, icz, "brewing_stand", check_walk=False)
                if can_place(icx + 1, icz) and put(icx + 1, y, icz, f"{wp['slab']}[type=top]"):
                    put(icx + 1, y + 1, icz, "candle[candles=3,lit=true]", check_walk=False)
                if can_place(icx - 1, icz) and put(icx - 1, y, icz, "barrel[facing=up]"):
                    put(icx - 1, y + 1, icz, "lantern[hanging=false]", check_walk=False)
                break
        put(cx, y, cz + 2, "lectern[facing=north]")
        add_tall_plant(ox + w - 2, oz + d - 2, "composter", "azalea_leaves[persistent=true]")
        add_tall_plant(ox + 1, oz + d - 2, "decorated_pot", "flowering_azalea_leaves[persistent=true]")
        add_window_curtains()
        add_chandelier()
        polish_bare_walls()
        fill_large_voids()
        return True

    # --- 5. Kitchen (Compact continuous wall counters + hanging cabinets + deepslate hood) ---
    if role == "kitchen":
        add_cabinet_wall_row(
            [(bx, oz + 1, bx, oz, "south") for bx in range(ox + 2, ox + w - 2)],
            ["water_cauldron[level=3]", "barrel[facing={face}]", "smoker[facing={face},lit=true]", "furnace[facing={face},lit=true]", "crafting_table", "chest[facing={face}]", "composter"],
        )
        # Deepslate chimney hood over smoker
        for hx in range(ox + 2, ox + w - 2):
            if compiler.grid.get(hx, y, oz + 1).short_name == "smoker":
                put(hx, y + 1, oz + 1, "iron_trapdoor[half=bottom,open=false]", check_walk=False)
                for cy_h in range(y + 2, oy + h):
                    put(hx, cy_h, oz + 1, wp["stone_wall"], check_walk=False)
                break
        add_cabinet_wall_row(
            [(ox + w - 2, bz, ox + w - 1, bz, "west") for bz in range(oz + 2, ox + d - 2)],
            ["barrel[facing={face}]", "chiseled_bookshelf[facing={face}]", "chest[facing={face}]"],
        )
        add_tall_plant(ox + 1, oz + d - 2, "decorated_pot", "azalea_leaves[persistent=true]")
        add_dining_set(cx, cz + 1, wp["stairs"])
        lay_lit_carpet(cx - 2, cz - 1, cx + 2, cz + 2, "brown_carpet", "gray_carpet")
        add_window_curtains()
        add_chandelier()
        polish_bare_walls()
        fill_large_voids()
        return True

    # --- 6. Bedroom (Spruce headboard bed + nightstands + rug + wardrobe + writing desk + hearth) ---
    if role == "bedroom":
        build_internal_partition()
        if can_place(ox + 2, oz + 1) and can_place(ox + 2, oz + 2):
            compiler.grid.set(ox + 2, y, oz + 1, Block.parse("red_bed[facing=north,part=head]"), "accent")
            compiler.grid.set(ox + 2, y, oz + 2, Block.parse("red_bed[facing=north,part=foot]"), "accent")
            put(ox + 2, y + 1, oz + 1, f"{wp['trapdoor']}[facing=south,half=bottom,open=true]", check_walk=False)
            if put(ox + 3, y, oz + 1, "barrel[facing=up]"):
                put(ox + 3, y + 1, oz + 1, "lantern[hanging=false]", check_walk=False)
            if put(ox + 1, y, oz + 1, "barrel[facing=up]"):
                put(ox + 1, y + 1, oz + 1, "candle[candles=2,lit=true]", check_walk=False)
        find_and_build_hearth(("east", "south", "west"))
        # Wardrobe (barrel + chest + spruce_trapdoor doors) & writing desk
        if put(ox + w - 2, y, oz + 1, "barrel[facing=west]"):
            put(ox + w - 2, y + 1, oz + 1, "barrel[facing=west]", check_walk=False)
            put(ox + w - 2, y + 2, oz + 1, f"{wp['trapdoor']}[facing=west,half=top,open=false]", check_walk=False)
        put(ox + w - 2, y, oz + 2, "chest[facing=west]")
        if put(ox + w - 2, y, oz + 4, f"{wp['slab']}[type=top]"):
            put(ox + w - 2, y + 1, oz + 4, "lantern[hanging=false]", check_walk=False)
        put(ox + w - 3, y, oz + 4, f"{wp['stairs']}[facing=east,half=bottom]")
        put(ox + w - 2, y, oz + 3, "lectern[facing=west]")
        add_tall_plant(ox + w - 2, oz + d - 2, "decorated_pot", "flowering_azalea_leaves[persistent=true]")
        add_window_curtains()
        add_chandelier()
        lay_lit_carpet(cx - 2, cz - 1, cx + 2, cz + 2, "red_carpet", "brown_carpet")
        polish_bare_walls()
        fill_large_voids()
        return True

    # --- 7. Workshop / Forge (Large deepslate forge + anvil/grindstone/cauldron + coal barrels & banners) ---
    if role in ("workshop", "forge"):
        find_and_build_hearth(("north", "west", "east"))
        add_cabinet_wall_row(
            [(bx, oz + 1, bx, oz, "south") for bx in range(ox + 2, ox + w - 2)],
            ["blast_furnace[facing={face},lit=true]", "furnace[facing={face},lit=true]", "smithing_table", "crafting_table", "water_cauldron[level=3]", "barrel[facing={face}]"],
        )
        add_cabinet_wall_row(
            [(ox + w - 2, bz, ox + w - 1, bz, "west") for bz in range(oz + 2, ox + d - 2)],
            ["anvil", "grindstone", "stonecutter", "barrel[facing={face}]", "chest[facing={face}]"],
        )
        add_cabinet_wall_row(
            [(ox + 1, bz, ox, bz, "east") for bz in range(oz + 2, ox + d - 2)],
            ["barrel[facing={face}]", "chest[facing={face}]", wp["stone"], "campfire[lit=true]"],
        )
        lay_lit_carpet(cx - 1, cz - 1, cx + 1, cz + 1, "gray_carpet", "brown_carpet")
        add_tall_plant(ox + 1, oz + d - 2, "composter", "azalea_leaves[persistent=true]")
        add_window_curtains()
        add_chandelier()
        polish_bare_walls()
        fill_large_voids()
        return True

    # --- 8. Greenery / Conservatory (Shera_nom Greenery Room) ---
    if role == "greenery":
        for bx in range(ox + 2, ox + w - 2):
            if put(bx, y, oz + 1, "moss_block"):
                put(bx, y + 1, oz + 1, "flowering_azalea_leaves[persistent=true]" if bx % 2 == 0 else "poppy", check_walk=False)
        for bz in range(oz + 2, oz + d - 2):
            if put(ox + w - 2, y, bz, "barrel[facing=up]"):
                put(ox + w - 2, y + 1, bz, _pick_potted(ox + w - 2, y + 1, bz, compiler.seed, compiler.bp.get("style", "")) if bz % 2 == 0 else "lantern[hanging=false]", check_walk=False)
        add_tall_plant(ox + 1, oz + 1, "decorated_pot", "flowering_azalea_leaves[persistent=true]")
        add_tall_plant(ox + 1, oz + d - 2, "composter", "azalea_leaves[persistent=true]")
        lay_lit_carpet(cx - 1, cz - 1, cx + 1, cz + 1, "moss_carpet", "moss_carpet")
        polish_bare_walls()
        return True

    # --- 9. Tower Chambers (Floor platforms + cozy spruce/deepslate outer-ring decor around spiral stair) ---
    if role == "tower":
        hi_floor = _highest_connected_floor_y(compiler, v)
        max_furn_dy = (hi_floor - oy) if hi_floor is not None else max(0, h - 7)
        for floor_dy in range(0, min(h - 4, max_furn_dy + 1), 6):
            fy = oy + 1 + floor_dy
            # Ensure solid floor ring under upper tower chambers (skipping central 3x3 spiral stairwell!)
            if floor_dy > 0:
                for fx in range(ox + 1, ox + w - 1):
                    for fz in range(oz + 1, oz + d - 1):
                        if abs(fx - cx) <= 1 and abs(fz - cz) <= 1:
                            continue
                        if not compiler.grid.has(fx, fy - 1, fz) and (fx, fy - 1, fz) not in stair_hr_global:
                            compiler.grid.set(fx, fy - 1, fz, Block.parse(wp["floor"]), "wall")
            # Perimeter rugs around stairwell
            for rdx, rdz in ((2, 0), (-2, 0), (0, 2), (0, -2)):
                rx, rz = cx + rdx, cz + rdz
                if (rx, fy, rz) not in stair_hr_global and not compiler.grid.has(rx, fy, rz):
                    compiler.grid.set(rx, fy - 1, rz, Block.parse("ochre_froglight"), "accent")
                    compiler.grid.set(rx, fy, rz, Block.parse("red_carpet" if floor_dy == 0 else "brown_carpet"), "accent")
            # Actual walkable outer-ring niches outside the 3x3 spiral shaft (never skipped on 7x7 octagonal towers!)
            outer_spots = [
                (ox + 1, oz + 2, "barrel[facing=east]", _pick_potted(ox + 1, fy + 1, oz + 2, compiler.seed, compiler.bp.get("style", ""))),
                (ox + 1, oz + d - 3, "decorated_pot", "flowering_azalea_leaves[persistent=true]"),
                (ox + 2, oz + 1, "chiseled_bookshelf[facing=south]", "candle[candles=2,lit=true]"),
                (ox + w - 3, oz + 1, "crafting_table" if floor_dy == 0 else "lectern[facing=south]", "lantern[hanging=false]"),
                (ox + 2, oz + d - 2, "bookshelf", "candle[candles=3,lit=true]"),
                (ox + w - 3, oz + d - 2, "barrel[facing=north]", _pick_potted(ox + w - 3, fy + 1, oz + d - 2, compiler.seed, compiler.bp.get("style", ""))),
                (ox + w - 2, oz + 2, "barrel[facing=west]", "soul_lantern[hanging=false]"),
                (ox + w - 2, oz + d - 3, "composter", "azalea_leaves[persistent=true]"),
            ]
            for sx, sz, base_s, top_s in outer_spots:
                if (sx, fy, sz) in stair_hr_global or (sx, sz) in strict_blocked:
                    continue
                if not compiler.grid.has(sx, fy, sz) and compiler.grid.get(sx, fy - 1, sz) != AIR:
                    compiler.grid.set(sx, fy, sz, Block.parse(base_s), "accent")
                    if (sx, fy + 1, sz) not in stair_hr_global and not compiler.grid.has(sx, fy + 1, sz):
                        compiler.grid.set(sx, fy + 1, sz, Block.parse(top_s), "accent")
            # Wall banners on outer ring
            for bx, bz, bf in ((cx, oz + 1, "south"), (cx, oz + d - 2, "north")):
                if (bx, fy + 1, bz) not in stair_hr_global and not compiler.grid.has(bx, fy + 1, bz):
                    wsn = compiler.grid.get(bx, fy + 1, bz - 1 if bf == "south" else bz + 1).short_name
                    if "glass" not in wsn and "door" not in wsn and wsn != "air":
                        compiler.grid.set(bx, fy + 1, bz, Block.parse(f"red_wall_banner[facing={bf}]"), "accent")
        return True

    # --- 10. Bakery ---
    if role == "bakery":
        sill_top = f"{wp['slab']}[type=top]"
        add_cabinet_wall_row(
            [(bx, oz + 1, bx, oz, "south") for bx in range(ox + 2, ox + w - 2)],
            [wp["stone"], "smoker[facing={face},lit=true]", "furnace[facing={face},lit=true]", "barrel[facing={face}]", "crafting_table"],
        )
        for hx in range(ox + 2, ox + w - 2):
            if compiler.grid.get(hx, y, oz + 1).short_name == "smoker":
                put(hx, y + 1, oz + 1, "iron_trapdoor[half=bottom,open=false]", check_walk=False)
                for cy_h in range(y + 2, oy + h):
                    put(hx, cy_h, oz + 1, wp["stone_wall"] if cy_h % 2 == 0 else wp["stone"], check_walk=False)
                break
        for i, bz in enumerate(range(oz + 2, min(oz + 7, oz + d - 2))):
            if put(ox + 2, y, bz, sill_top if i % 2 == 1 else "barrel[facing=up]"):
                top_item = "cake" if i == 1 else ("candle[candles=2,lit=true]" if i == 2 else _pick_potted(ox + 2, y + 1, bz, compiler.seed, compiler.bp.get("style", "")))
                put(ox + 2, y + 1, bz, top_item, check_walk=False)
        for bz in range(oz + 2, min(oz + 6, oz + d - 2)):
            if put(ox + w - 2, y, bz, "hay_block" if bz % 2 == 0 else "barrel[facing=west]"):
                put(ox + w - 2, y + 1, bz, "lantern[hanging=false]" if bz == oz + 2 else "candle[candles=3,lit=true]", check_walk=False)
        add_dining_set(cx + 1 if w >= 10 else cx, cz + 1, wp["stairs"])
        lay_lit_carpet(cx - 2, cz - 1, cx + 2, cz + 2, "brown_carpet", "gray_carpet")
        add_tall_plant(ox + 1, oz + d - 2, "decorated_pot", "flowering_azalea_leaves[persistent=true]")
        add_tall_plant(ox + w - 2, oz + d - 2, "composter", "azalea_leaves[persistent=true]")
        add_chandelier()
        polish_bare_walls()
        fill_large_voids()
        return True

    # --- 11. Storage / Pantry / Warehouse ---
    if role == "storage":
        add_cabinet_wall_row(
            [(ox + 1, bz, ox, bz, "east") for bz in range(oz + 2, oz + d - 2)],
            ["barrel[facing={face}]", "chest[facing={face}]", "barrel[facing=up]"],
        )
        add_cabinet_wall_row(
            [(ox + w - 2, bz, ox + w - 1, bz, "west") for bz in range(oz + 2, oz + d - 2)],
            ["chest[facing={face}]", "barrel[facing={face}]", "barrel[facing=up]"],
        )
        add_cabinet_wall_row(
            [(bx, oz + 1, bx, oz, "south") for bx in range(ox + 2, ox + w - 2)],
            ["crafting_table", "barrel[facing={face}]", "chest[facing={face}]", "lectern[facing=south]"],
        )
        if w >= 8 and d >= 7:
            put(cx - 1, y, oz + d - 2, "hay_block")
            put(cx + 1, y, oz + d - 2, "barrel[facing=up]")
            put(cx + 1, y + 1, oz + d - 2, "candle[candles=3,lit=true]", check_walk=False)
        lay_lit_carpet(cx - 1, oz + 2, cx + 1, oz + d - 3, "brown_carpet", "gray_carpet")
        add_tall_plant(ox + 2, oz + d - 2, "decorated_pot", "azalea_leaves[persistent=true]")
        add_chandelier()
        polish_bare_walls()
        fill_large_voids()
        return True

    return False


# ---------------------------------------------------------------------------
# 5. Voxel Motif Library Loader, Stamper & Schematic Slicer
# ---------------------------------------------------------------------------

def _motif_library_path() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "motif_library.json"


def load_motif_library() -> Dict[str, Any]:
    p = _motif_library_path()
    if not p.exists():
        return {"version": "1.0", "motifs": {}}
    return json.loads(p.read_text(encoding="utf-8"))


def search_motifs(query: str, limit: int = 8) -> List[Dict[str, Any]]:
    """v20: Keyword search across motif names, categories, sockets, and descriptions (RAG-friendly for agents & small LLMs)."""
    lib = load_motif_library().get("motifs", {})
    terms = [t.strip().lower() for t in query.replace(",", " ").split() if t.strip()]
    scored: List[Tuple[int, str, Dict[str, Any]]] = []
    for name, m in lib.items():
        haystack = " ".join([
            name.lower(),
            str(m.get("category", "")).lower(),
            str(m.get("socket", "")).lower(),
            str(m.get("description", "")).lower(),
        ])
        score = 0
        for t in terms:
            if t in name.lower():
                score += 4
            if t in str(m.get("category", "")).lower():
                score += 3
            if t in haystack:
                score += 1
        if score > 0 or not terms:
            scored.append((score, name, {
                "name": name,
                "category": m.get("category"),
                "socket": m.get("socket"),
                "facing": m.get("facing"),
                "size": m.get("size"),
                "voxels": len(m.get("voxels", [])),
                "description": m.get("description", ""),
            }))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored[:max(1, limit)]]


def _resolve_motif_token(block_spec: str, pal: Dict[str, Any]) -> str:
    if not block_spec.startswith("@"):
        return block_spec
    rest = ""
    tok = block_spec
    if "[" in block_spec:
        tok, rest = block_spec.split("[", 1)
        rest = "[" + rest
    key = tok[1:]
    mapping = {
        "wall": pal.get("wall_gradient", ["stone_bricks"])[1 % len(pal.get("wall_gradient", ["stone_bricks"]))],
        "frame": pal.get("frame", "dark_oak_log"),
        "beam": pal.get("beam", "stripped_dark_oak_log"),
        "floor": pal.get("floor", "spruce_planks"),
        "roof_stair": pal.get("roof_field", "deepslate_tile_stairs"),
        "roof_slab": pal.get("roof_slab", "deepslate_tile_slab"),
        "glass": pal.get("glass", "glass_pane"),
        "light": pal.get("light", "lantern"),
        "fence": pal.get("fence", "dark_oak_fence"),
        "sill": pal.get("sill", "dark_oak_slab"),
        "corbel": pal.get("corbel", "dark_oak_stairs"),
        "shutter": pal.get("shutter", "dark_oak_trapdoor"),
        "wall_trim": pal.get("wall_trim", "deepslate_brick_wall"),
    }
    return mapping.get(key, "stone_bricks") + rest


def stamp_motif(
    compiler: Any,
    motif_name: str,
    origin: Tuple[int, int, int],
    facing: str,
    Block: Any,
) -> int:
    lib = load_motif_library().get("motifs", {})
    m = lib.get(motif_name)
    if not m:
        return 0
    steps = (FACING_STEPS.get(facing, 0) - FACING_STEPS.get(m.get("facing", "south"), 0)) % 4
    sx, sy, sz = m.get("size", [1, 1, 1])
    ox, oy, oz = origin
    placed = 0
    for entry in m.get("voxels", []):
        x, y, z = entry["pos"]
        rx, rz = x, z
        cx_s, cz_s = sx - 1, sz - 1
        for _ in range(steps):
            rx, rz = cz_s - rz, rx
            cx_s, cz_s = cz_s, cx_s
        resolved = _resolve_motif_token(entry["block"], compiler.pal)
        blk = Block.parse(resolved)
        if steps and blk.props:
            props = dict(blk.props)
            if "facing" in props:
                props["facing"] = _rot_dir(props["facing"], steps)
            blk = blk.with_props(**props)
        compiler.grid.set(ox + rx, oy + y, oz + rz, blk, "accent")
        placed += 1
    return placed


def apply_voxel_overrides(compiler: Any, Block: Any) -> int:
    """Apply explicit hand-crafted voxel accents from blueprint['voxel_overrides']."""
    count = 0
    for ov in compiler.bp.get("voxel_overrides", []):
        if "pos" in ov and "block" in ov:
            x, y, z = ov["pos"]
            compiler.grid.set(int(x), int(y), int(z), Block.parse(ov["block"]), "accent")
            count += 1
        elif "box" in ov and "block" in ov:
            x0, y0, z0, x1, y1, z1 = ov["box"]
            blk = Block.parse(ov["block"])
            for x in range(int(x0), int(x1) + 1):
                for y in range(int(y0), int(y1) + 1):
                    for z in range(int(z0), int(z1) + 1):
                        compiler.grid.set(x, y, z, blk, "accent")
                        count += 1
    return count


def _decode_varints(data: bytes) -> List[int]:
    out: List[int] = []
    i = 0
    n = len(data)
    while i < n:
        val = 0
        shift = 0
        while i < n:
            b = data[i]
            i += 1
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        out.append(val)
    return out


def _auto_tokenize_block(block_spec: str) -> str:
    """Convert common structural blocks into semantic @tokens so extracted motifs recolor to any palette."""
    base = block_spec.split("[", 1)[0]
    rest = ("[" + block_spec.split("[", 1)[1]) if "[" in block_spec else ""
    if base in ("stone_bricks", "cobblestone", "andesite", "calcite", "white_concrete", "terracotta", "bricks"):
        return "@wall" + rest
    if base.endswith("_log") and not base.startswith("stripped_"):
        return "@frame" + rest
    if base.startswith("stripped_") and base.endswith("_log"):
        return "@beam" + rest
    if base.endswith("_planks"):
        return "@floor" + rest
    if base.endswith("_fence"):
        return "@fence" + rest
    if base.endswith("_trapdoor"):
        return "@shutter" + rest
    if base.endswith("_glass_pane") or base == "glass_pane":
        return "@glass" + rest
    if base in ("deepslate_tile_stairs", "spruce_stairs", "dark_oak_stairs", "brick_stairs", "stone_brick_stairs"):
        return "@corbel" + rest
    if base in ("deepslate_tile_slab", "spruce_slab", "dark_oak_slab", "stone_brick_slab"):
        return "@sill" + rest
    return block_spec


def extract_motif_from_schem(
    schem_path: str,
    region: Optional[Tuple[int, int, int, int, int, int]] = None,
    name: str = "custom_motif",
    category: str = "custom",
    facing: str = "south",
    socket: str = "floor_center",
    auto_tokenize: bool = False,
    NBTReader: Any = None,
) -> Dict[str, Any]:
    """
    Slice a sub-region (or the entire schematic if region is None) from any
    Sponge .schem (v2 or v3), .litematic, or vanilla .nbt structure file
    and append it to assets/motif_library.json for reuse in future builds.
    """
    import gzip
    with open(schem_path, "rb") as f:
        raw = f.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    _, root = NBTReader(raw).read_root()
    raw_voxels: List[Tuple[int, int, int, str]] = []

    def _norm_spec(spec: str) -> str:
        s = spec.replace("minecraft:", "")
        return _auto_tokenize_block(s) if auto_tokenize else s

    # Case A: Litematica (.litematic)
    if "Regions" in root:
        for _, reg in root["Regions"].items():
            sx, sy, sz = abs(reg["Size"]["x"]), abs(reg["Size"]["y"]), abs(reg["Size"]["z"])
            pal, longs = reg["BlockStatePalette"], reg["BlockStates"]
            bits = max(2, (len(pal) - 1).bit_length())
            mask = (1 << bits) - 1
            for y in range(sy):
                for z in range(sz):
                    for x in range(sx):
                        bp = ((y * sz + z) * sx + x) * bits
                        li, bo = bp >> 6, bp & 63
                        val = ((longs[li] & ((1 << 64) - 1)) >> bo) & mask
                        if bo + bits > 64 and li + 1 < len(longs):
                            val |= ((longs[li + 1] & ((1 << 64) - 1)) << (64 - bo)) & mask
                        if val < len(pal):
                            entry = pal[val]
                            nm = entry["Name"].replace("minecraft:", "")
                            if nm != "air":
                                props = entry.get("Properties") or {}
                                pstr = ("[" + ",".join(f"{k}={v}" for k, v in sorted(props.items())) + "]") if props else ""
                                raw_voxels.append((x, y, z, _norm_spec(nm + pstr)))

    # Case B: Sponge .schem v3 (root["Schematic"]["Blocks"]) or v2 (root["Palette"] + root["BlockData"])
    elif "Schematic" in root or ("Palette" in root and "BlockData" in root):
        sc = root["Schematic"] if "Schematic" in root else root
        sx, sy, sz = int(sc["Width"]), int(sc["Height"]), int(sc["Length"])
        if "Blocks" in sc and isinstance(sc["Blocks"], dict):
            pal_map = sc["Blocks"]["Palette"]
            bdata = sc["Blocks"]["Data"]
        else:
            pal_map = sc["Palette"]
            bdata = sc["BlockData"]
        inv_pal = {int(v): k for k, v in pal_map.items()}
        if isinstance(bdata, (list, tuple)):
            raw_bytes = bytes((b & 0xFF) for b in bdata)
        else:
            raw_bytes = bytes(bdata)
        ids = _decode_varints(raw_bytes)
        idx_i = 0
        for y in range(sy):
            for z in range(sz):
                for x in range(sx):
                    if idx_i < len(ids):
                        spec = inv_pal.get(ids[idx_i], "minecraft:air")
                        if not spec.endswith(":air") and spec != "air":
                            raw_voxels.append((x, y, z, _norm_spec(spec)))
                    idx_i += 1

    # Case C: Vanilla Structure .nbt
    elif "blocks" in root and "palette" in root:
        pal = root["palette"]
        for b in root["blocks"]:
            bx, by, bz = b["pos"]
            entry = pal[b["state"]]
            nm = entry["Name"].replace("minecraft:", "")
            if nm != "air":
                props = entry.get("Properties") or {}
                pstr = ("[" + ",".join(f"{k}={v}" for k, v in sorted(props.items())) + "]") if props else ""
                raw_voxels.append((bx, by, bz, _norm_spec(nm + pstr)))

    if not raw_voxels:
        return {"status": "error", "message": "No non-air voxels found in schematic."}

    if region is None:
        x0 = min(v[0] for v in raw_voxels); x1 = max(v[0] for v in raw_voxels)
        y0 = min(v[1] for v in raw_voxels); y1 = max(v[1] for v in raw_voxels)
        z0 = min(v[2] for v in raw_voxels); z1 = max(v[2] for v in raw_voxels)
    else:
        x0, y0, z0, x1, y1, z1 = region

    voxels = [
        {"pos": [x - x0, y - y0, z - z0], "block": blk}
        for (x, y, z, blk) in raw_voxels
        if x0 <= x <= x1 and y0 <= y <= y1 and z0 <= z <= z1
    ]

    lib = load_motif_library()
    lib.setdefault("motifs", {})[name] = {
        "category": category,
        "socket": socket,
        "facing": facing,
        "size": [x1 - x0 + 1, y1 - y0 + 1, z1 - z0 + 1],
        "description": f"Extracted from {os.path.basename(schem_path)}" + (" (auto-tokenized)" if auto_tokenize else ""),
        "voxels": voxels,
    }
    _motif_library_path().write_text(json.dumps(lib, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "status": "ok",
        "motif": name,
        "size": [x1 - x0 + 1, y1 - y0 + 1, z1 - z0 + 1],
        "voxels_extracted": len(voxels),
        "auto_tokenized": auto_tokenize,
        "library_path": str(_motif_library_path()),
    }
