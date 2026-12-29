#!/usr/bin/env python3
"""
structure_catalog.py — Universal Structure Catalog & World Scatter Engine for minecraft-architect.

Provides 14 parametric, strictly orthogonal, walkable Minecraft 26.3 / 1.21+ structure archetypes
(camp/maritime/military/civic/residential/modern) plus a collision-free world scatter engine that
exports individual `.schem` assets (ready for Axiom/WorldEdit), a combined world `.schem` (Sponge v3),
top-down scatter map, multi-angle isometric overview, and JSON placement manifest.
"""

from __future__ import annotations

import json
import math
import os
import random
import re
import sys
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import numpy as np
from PIL import Image, ImageDraw

import mc_architect as mca
import site_architect as sa
import v5_extensions as v5
import v15_vision_engine as v15
from mc_architect import AIR, ArchitectCompiler, Block, VoxelGrid

# ---------------------------------------------------------------------------
# Helpers & Cached Block Factory
# ---------------------------------------------------------------------------

_BCACHE: Dict[str, Block] = {}


def _b(spec: str) -> Block:
    blk = _BCACHE.get(spec)
    if blk is None:
        blk = Block.parse(spec)
        _BCACHE[spec] = blk
    return blk


def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(text).strip().lower()).strip("_")
    return s or "structure"


def _h3(x: int, y: int, z: int, seed: int) -> float:
    n = (x * 374761393 + y * 668265263 + z * 2147483647 + seed * 1274126177) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def _pick(opts: Sequence[str], x: int, y: int, z: int, seed: int) -> Block:
    return _b(opts[int(_h3(x, y, z, seed) * len(opts)) % len(opts)])


def _fill(
    g: VoxelGrid,
    x0: int, y0: int, z0: int,
    x1: int, y1: int, z1: int,
    blk: Block,
    role: str = "wall",
) -> None:
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    if z0 > z1:
        z0, z1 = z1, z0
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                g.set(x, y, z, blk, role)


def _fill_tex(
    g: VoxelGrid,
    x0: int, y0: int, z0: int,
    x1: int, y1: int, z1: int,
    opts: Sequence[str],
    seed: int,
    role: str = "wall",
) -> None:
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    if z0 > z1:
        z0, z1 = z1, z0
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            for z in range(z0, z1 + 1):
                g.set(x, y, z, _pick(opts, x, y, z, seed), role)


def _clear(g: VoxelGrid, x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
    _fill(g, x0, y0, z0, x1, y1, z1, AIR)


def _door(g: VoxelGrid, x: int, y: int, z: int, kind: str = "spruce_door", facing: str = "south", hinge: str = "left") -> None:
    g.set(x, y, z, _b(f"{kind}[facing={facing},half=lower,hinge={hinge},open=false]"), "accent")
    g.set(x, y + 1, z, _b(f"{kind}[facing={facing},half=upper,hinge={hinge},open=false]"), "accent")


def _double_door(g: VoxelGrid, x: int, y: int, z: int, kind: str = "dark_oak_door", facing: str = "south") -> None:
    """Place a symmetric 2-wide double door aligned perpendicular to facing; hinge pairing finalized by v5."""
    if facing in ("north", "south"):
        dx, dz = (1, 0)
    else:
        dx, dz = (0, 1)
    _door(g, x, y, z, kind=kind, facing=facing, hinge="left")
    _door(g, x + dx, y, z + dz, kind=kind, facing=facing, hinge="right")


def _candle(g: VoxelGrid, x: int, y: int, z: int, color: str = "", candles: int = 3, lit: bool = True) -> None:
    name = f"{color}_candle" if color else "candle"
    g.set(x, y, z, _b(f"{name}[candles={max(1, min(4, candles))},lit={'true' if lit else 'false'}]"), "accent")


def _pot(g: VoxelGrid, x: int, y: int, z: int, plant: str = "potted_fern") -> None:
    g.set(x, y, z, _b(plant), "accent")


def _urn_tree(g: VoxelGrid, x: int, y: int, z: int, leaves: str = "spruce_leaves") -> None:
    g.set(x, y, z, _b("decorated_pot"), "accent")
    g.set(x, y + 1, z, _b(f"{leaves}[persistent=true]"), "accent")


def _bed(g: VoxelGrid, x: int, y: int, z: int, color: str = "red", facing: str = "north") -> None:
    dx, dz = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}[facing]
    g.set(x, y, z, _b(f"{color}_bed[facing={facing},part=foot]"), "accent")
    g.set(x + dx, y, z + dz, _b(f"{color}_bed[facing={facing},part=head]"), "accent")


def _chest(g: VoxelGrid, x: int, y: int, z: int, facing: str = "south") -> None:
    g.set(x, y, z, _b(f"chest[facing={facing},type=single]"), "accent")
    g.set_block_entity(x, y, z, "minecraft:chest", {})


def _barrel(g: VoxelGrid, x: int, y: int, z: int, facing: str = "up") -> None:
    g.set(x, y, z, _b(f"barrel[facing={facing},open=false]"), "accent")
    g.set_block_entity(x, y, z, "minecraft:barrel", {})


def _banner(g: VoxelGrid, x: int, y: int, z: int, color: str = "red", wall: bool = False, facing: str = "south") -> None:
    if wall:
        g.set(x, y, z, _b(f"{color}_wall_banner[facing={facing}]"), "accent")
    else:
        rot = {"south": 0, "west": 4, "north": 8, "east": 12}.get(facing, 0)
        g.set(x, y, z, _b(f"{color}_banner[rotation={rot}]"), "accent")
    g.set_block_entity(x, y, z, "minecraft:banner", {})


def _lantern(g: VoxelGrid, x: int, y: int, z: int, hanging: bool = False) -> None:
    g.set(x, y, z, _b(f"lantern[hanging={'true' if hanging else 'false'}]"), "accent")


def _sign_wall(g: VoxelGrid, x: int, y: int, z: int, text: str, kind: str = "oak", facing: str = "south") -> None:
    g.set(x, y, z, _b(f"{kind}_wall_sign[facing={facing}]"), "accent")
    g.set_block_entity(x, y, z, "minecraft:sign", {"front_text": {"messages": [text, "", "", ""]}})


def _ladder_col(g: VoxelGrid, x: int, y0: int, y1: int, z: int, facing: str = "south") -> None:
    blk = _b(f"ladder[facing={facing}]")
    for y in range(y0, y1 + 1):
        g.set(x, y, z, blk, "accent")


def _post_lantern(g: VoxelGrid, x: int, y: int, z: int, h: int = 3, fence: str = "spruce_fence") -> None:
    for dy in range(h):
        g.set(x, y + dy, z, _b(fence), "frame_roof")
    _lantern(g, x, y + h, z, hanging=False)


def _merge_grid(dst: VoxelGrid, src: VoxelGrid, ox: int, oy: int, oz: int, skip_air: bool = True) -> None:
    for (x, y, z), blk in src.blocks.items():
        if skip_air and blk == AIR:
            continue
        dst.set(x + ox, y + oy, z + oz, blk, src.roles.get((x, y, z), "wall"))
    for (x, y, z), be in src.block_entities.items():
        dst.set_block_entity(x + ox, y + oy, z + oz, be.get("id", "minecraft:chest"), be.get("data", {}))


def _meta(
    archetype: str,
    grid: VoxelGrid,
    name: str,
    seed: int,
    style: str,
    variant: Optional[str],
    waterline_y: int = 0,
    door_local: Optional[Tuple[int, int]] = None,
    foundation_palette: Optional[List[str]] = None,
    rooms: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    norm, (mx0, my0, mz0) = grid.normalized()
    _, _, _, mx, my, mz = norm.bounds()
    info = ARCHETYPES[archetype]
    dl = None
    if door_local is not None:
        dl = [door_local[0] - mx0, door_local[1] - mz0]
    norm_rooms: List[Dict[str, Any]] = []
    for rm in (rooms or []):
        ox, oy, oz = rm["origin"]
        norm_rooms.append({
            "id": str(rm["id"]),
            "role": str(rm["role"]),
            "origin": [ox - mx0, oy - my0, oz - mz0],
            "size": [int(rm["size"][0]), int(rm["size"][1]), int(rm["size"][2])],
        })
    return {
        "archetype": archetype,
        "name": name,
        "category": info["category"],
        "placement": info["placement"],
        "seed": seed,
        "style": style,
        "variant": variant or "default",
        "size": [mx + 1, my + 1, mz + 1],
        "block_count": len(norm.blocks),
        "block_entity_count": len(norm.block_entities),
        "waterline_y": max(0, waterline_y - my0) if info["placement"] == "water" else 0,
        "door_local": dl or [(mx + 1) // 2, mz],
        "foundation_palette": foundation_palette or ["cobbled_deepslate", "deepslate_bricks", "andesite"],
        "origin_shift": [mx0, my0, mz0],
        "rooms": norm_rooms,
    }


def _place_crude_tree(g: VoxelGrid, x: int, y: int, z: int, seed: int, species: str = "spruce") -> None:
    rng = random.Random(seed)
    if species == "spruce":
        h = rng.randint(6, 9)
        for dy in range(h):
            g.set(x, y + dy, z, _b("spruce_log[axis=y]"), "frame_roof")
        leaf = _b("spruce_leaves[persistent=true]")
        top = y + h
        g.set(x, top, z, leaf, "accent")
        g.set(x, top + 1, z, leaf, "accent")
        for dy, rad in ((h - 1, 1), (h - 2, 1), (h - 3, 2), (h - 4, 1), (h - 5, 2)):
            if dy < 2:
                continue
            for dx in range(-rad, rad + 1):
                for dz in range(-rad, rad + 1):
                    if dx == 0 and dz == 0:
                        continue
                    if abs(dx) + abs(dz) <= rad + (1 if rad == 2 and (dx * dz == 0) else 0):
                        if abs(dx) == rad and abs(dz) == rad and rng.random() < 0.6:
                            continue
                        if not g.has(x + dx, y + dy, z + dz):
                            g.set(x + dx, y + dy, z + dz, leaf, "accent")
    else:
        h = rng.randint(4, 6)
        log = _b("oak_log[axis=y]")
        leaf = _b("oak_leaves[persistent=true]")
        for dy in range(h):
            g.set(x, y + dy, z, log, "frame_roof")
        for dy in range(h - 2, h + 2):
            rad = 2 if dy <= h else 1
            for dx in range(-rad, rad + 1):
                for dz in range(-rad, rad + 1):
                    if abs(dx) == rad and abs(dz) == rad and rng.random() < 0.55:
                        continue
                    if not g.has(x + dx, y + dy, z + dz):
                        g.set(x + dx, y + dy, z + dz, leaf, "accent")


# ---------------------------------------------------------------------------
# Archetype Registry (13 Archetypes)
# ---------------------------------------------------------------------------

ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "tent": {
        "category": "camp",
        "placement": "land",
        "approx_size": [9, 6, 9],
        "description": "Wool A-frame camp/merchant tent on spruce poles with carpet, bed, barrel, chest, and lantern.",
    },
    "raft": {
        "category": "maritime",
        "placement": "water",
        "approx_size": [7, 10, 13],
        "description": "Floating timber raft with unlit campfire slats, mast & striped sail, rudder, barrel, chest, and lantern.",
    },
    "camp": {
        "category": "camp",
        "placement": "land",
        "approx_size": [23, 8, 21],
        "description": "Field camp with 3 tents around a central campfire & log benches, supply cart, weapon rack, banner, and hitching post.",
    },
    "ship": {
        "category": "maritime",
        "placement": "water",
        "approx_size": [11, 22, 31],
        "description": "Medieval sailing cog/merchant ship with curved dark-oak/spruce hull, walkable stern cabin, 2 masts, billowing sails, crow's nest, rudder, and bowsprit.",
    },
    "outpost": {
        "category": "military",
        "placement": "land",
        "approx_size": [25, 19, 23],
        "description": "Palisaded military outpost with spruce log walls, gatehouse archway, watchtower with ladder, lean-to tent, cargo, and banners.",
    },
    "watchtower": {
        "category": "military",
        "placement": "land",
        "approx_size": [11, 25, 11],
        "description": "Fortified deepslate & spruce watchtower with stepped plinth, recessed arrow slits, full interior ladder under roof, battlements, and spire.",
    },
    "warehouse": {
        "category": "civic",
        "placement": "land",
        "approx_size": [15, 17, 21],
        "description": "Harbor/town warehouse with wide double doors, upper timber loft, protruding cargo crane & hanging barrel, stacked barrels/chests/hay.",
    },
    "church": {
        "category": "civic",
        "placement": "land",
        "approx_size": [17, 31, 27],
        "description": "Cruciform medieval church with towering belfry & hanging bell, stained-glass lancet windows, pews, red carpet aisle, and lit altar.",
    },
    "manor": {
        "category": "residential",
        "placement": "land",
        "approx_size": [28, 23, 26],
        "description": "Grand orthogonal manor compiled via mc_architect.ArchitectCompiler (grand_manor) with walled courtyard garden, fountain, and lantern path.",
    },
    "castle": {
        "category": "military",
        "placement": "land",
        "approx_size": [37, 30, 37],
        "description": "Medieval curtain-wall castle with 4 corner bastion towers, portcullis gatehouse, courtyard well/stables, and towering central keep.",
    },
    "palace": {
        "category": "civic",
        "placement": "land",
        "approx_size": [43, 28, 31],
        "description": "Symmetrical calcite/smooth_quartz palace with grand portico colonnade, flanking wings, central deepslate & gold dome, throne room, and forecourt.",
    },
    "citadel": {
        "category": "military",
        "placement": "land",
        "approx_size": [35, 42, 35],
        "description": "Dark monumental deepslate & blackstone citadel with tiered buttressed bastions, battlements, twin/corner spires, and vaulted throne hall.",
    },
    "khrushchyovka": {
        "category": "modern",
        "placement": "land",
        "approx_size": [29, 22, 15],
        "description": "5-story Soviet khrushchyovka (panelka) apartment block with 2 entrances & canopies, half-floor stairwell windows, balconies, roof penthouses/vents/antennas, and walkable stairs.",
    },
    "fishing_hut": {
        "category": "maritime",
        "placement": "water",
        "approx_size": [18, 16, 18],
        "description": "Cozy orthogonal stilt fishing hut over pure water (zero seabed) with pier deck, net-drying rack, moored fishing boat, steep spruce roof with dormer & smoking chimney, and dense fisherman interior.",
    },
}

# ---------------------------------------------------------------------------
# 1. Tent
# ---------------------------------------------------------------------------

def _build_tent_into(g: VoxelGrid, ox: int, oy: int, oz: int, seed: int, color: Optional[str] = None, w: int = 7, d: int = 7) -> None:
    colors = ["red", "white", "blue", "green", "orange", "light_gray"]
    c1 = color if color in colors else colors[seed % len(colors)]
    c2 = "white" if c1 != "white" else "light_gray"
    wool1 = _b(f"{c1}_wool")
    wool2 = _b(f"{c2}_wool")
    carp = _b(f"{c1}_carpet")
    carp2 = _b(f"{c2}_carpet")

    # Floor pad
    for x in range(w):
        for z in range(d):
            if x == 0 or x == w - 1 or z == 0 or z == d - 1:
                g.set(ox + x, oy, oz + z, _pick(["coarse_dirt", "spruce_planks", "packed_mud"], x, 0, z, seed), "wall")
            else:
                g.set(ox + x, oy, oz + z, _b("spruce_planks"), "wall")
                g.set(ox + x, oy + 1, oz + z, carp if (x + z) % 2 == 0 else carp2, "accent")

    half = w // 2
    peak_y = oy + half + 1

    # Corner guy-posts & ridge beam
    for z in (0, d - 1):
        g.set(ox, oy + 1, oz + z, _b("spruce_fence"), "frame_roof")
        g.set(ox + w - 1, oy + 1, oz + z, _b("spruce_fence"), "frame_roof")
    for z in range(d):
        g.set(ox + half, peak_y, oz + z, _b("spruce_log[axis=z]"), "frame_roof")

    # A-frame wool canopy with stripes
    for z in range(d):
        stripe = wool1 if (z % 2 == 0) else wool2
        for x in range(w):
            dist = abs(x - half)
            h_y = peak_y - dist
            if dist == 0:
                g.set(ox + x, h_y + 1, oz + z, _b("spruce_slab[type=bottom]"), "frame_roof")
            else:
                g.set(ox + x, h_y, oz + z, stripe, "frame_roof")
                # Back wall closed
                if z == 0:
                    for fy in range(oy + 1, h_y):
                        g.set(ox + x, fy, oz + z, wool1, "wall")
                # Front draped flaps leaving wide walkable doorway
                if z == d - 1 and dist >= 2:
                    for fy in range(oy + 1, h_y):
                        g.set(ox + x, fy, oz + z, wool2, "wall")
        # Side low curtain
        g.set(ox, oy + 1, oz + z, _b("spruce_fence"), "frame_roof")
        g.set(ox + w - 1, oy + 1, oz + z, _b("spruce_fence"), "frame_roof")

    # Back center support pole & interior furnishings
    for fy in range(oy + 1, peak_y):
        g.set(ox + half, fy, oz, _b("spruce_fence"), "frame_roof")
        g.set(ox + half, fy, oz + d - 1, AIR)
    _lantern(g, ox + half, peak_y - 1, oz + d - 2, hanging=True)
    _bed(g, ox + 1, oy + 1, oz + 2, color=c1 if c1 not in ("white", "light_gray") else "red", facing="north")
    _chest(g, ox + w - 2, oy + 1, oz + 1, facing="south")
    _barrel(g, ox + w - 2, oy + 1, oz + 2, facing="up")
    g.set(ox + w - 2, oy + 1, oz + 3, _b("crafting_table"), "accent")


def _build_tent(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    _build_tent_into(g, 1, 0, 1, seed, color=variant, w=7, d=7)
    # Exterior tie-downs & warm lantern stump
    g.set(0, 0, 1, _b("spruce_fence"), "frame_roof")
    g.set(8, 0, 1, _b("spruce_fence"), "frame_roof")
    g.set(0, 0, 7, _b("spruce_fence"), "frame_roof")
    g.set(8, 0, 7, _b("spruce_fence"), "frame_roof")
    g.set(8, 0, 8, _b("spruce_log[axis=y]"), "frame_roof")
    _lantern(g, 8, 1, 8, hanging=False)
    _barrel(g, 0, 0, 4, facing="up")
    meta = _meta("tent", g, "Field Tent", seed, style, variant, door_local=(4, 8))
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 2. Raft (water)
# ---------------------------------------------------------------------------

def _build_raft(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    w, l = 7, 13
    for x in range(w):
        z0 = 1 if x in (0, w - 1) else 0
        z1 = l - 2 if x in (0, w - 1) else l - 1
        log_type = "spruce_log[axis=z]" if x % 2 == 0 else "dark_oak_log[axis=z]"
        for z in range(z0, z1 + 1):
            g.set(x, 0, z, _b(log_type), "frame_roof")
            # Cross-lashed planks & unlit campfire slats
            if z in (2, 6, 10):
                g.set(x, 1, z, _b("spruce_slab[type=bottom]"), "wall")
            elif 1 <= x <= w - 2 and 3 <= z <= 9 and (x + z) % 2 == 0:
                g.set(x, 1, z, _b("campfire[facing=north,lit=false]"), "accent")

    # Side rope rails
    for z in (2, 6, 10):
        g.set(0, 1, z, _b("spruce_fence"), "frame_roof")
        g.set(w - 1, 1, z, _b("spruce_fence"), "frame_roof")

    # Rudder oar at stern (z=0)
    g.set(3, 1, 0, _b("dark_oak_fence"), "frame_roof")
    g.set(3, 0, 0, _b("dark_oak_trapdoor[facing=north,half=bottom,open=true]"), "frame_roof")

    # Cargo
    _barrel(g, 1, 1, 4, facing="up")
    _barrel(g, 1, 1, 5, facing="up")
    _chest(g, 5, 1, 4, facing="west")
    g.set(5, 1, 5, _b("hay_block[axis=y]"), "accent")
    g.set(2, 1, 8, _b("crafting_table"), "accent")

    # Mast & billowing striped sail
    stripe_color = variant if variant in ("red", "blue", "green", "orange") else ["red", "blue", "orange"][seed % 3]
    sail_main = _b("white_wool")
    sail_stripe = _b(f"{stripe_color}_wool")
    mx, mz = 3, 7
    for y in range(1, 9):
        g.set(mx, y, mz, _b("spruce_fence" if y >= 7 else "spruce_log[axis=y]"), "frame_roof")
    g.set(mx, 9, mz, _b("spruce_fence"), "frame_roof")
    for x in range(1, 6):
        g.set(x, 8, mz + 1, _b("spruce_fence"), "frame_roof")
        g.set(x, 4, mz + 1, _b("spruce_fence"), "frame_roof")
    for y in range(4, 9):
        bulge = 2 if y in (5, 6, 7) else 1
        for x in range(1, 6):
            blk = sail_stripe if y == 6 else sail_main
            g.set(x, y, mz + bulge, blk, "accent")

    # Bow lantern post
    g.set(5, 1, 10, _b("spruce_fence"), "frame_roof")
    g.set(5, 2, 10, _b("spruce_fence"), "frame_roof")
    g.set(5, 3, 10, _b("spruce_fence"), "frame_roof")
    g.set(5, 3, 11, _b("spruce_fence"), "frame_roof")
    _lantern(g, 5, 2, 11, hanging=True)

    meta = _meta("raft", g, "Timber Raft", seed, style, variant, waterline_y=0, door_local=(3, 12))
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 3. Camp
# ---------------------------------------------------------------------------

def _build_camp(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    W, L = 23, 21
    # Ground clearing patch
    for x in range(W):
        for z in range(L):
            dist = math.hypot((x - W / 2) * 0.9, (z - L / 2) * 1.0)
            if dist <= 10.2:
                if dist <= 3.6:
                    blk = _pick(["coarse_dirt", "gravel", "packed_mud"], x, 0, z, seed)
                elif dist <= 7.8:
                    blk = _pick(["grass_block", "dirt_path", "coarse_dirt", "grass_block"], x, 0, z, seed)
                else:
                    if _h3(x, 0, z, seed + 7) < 0.35:
                        continue
                    blk = _pick(["grass_block", "moss_block", "coarse_dirt"], x, 0, z, seed)
                g.set(x, 0, z, blk, "wall")

    # 3 varied tents facing toward central campfire
    t1 = VoxelGrid()
    _build_tent_into(t1, 0, 0, 0, seed + 1, color="red", w=7, d=7)
    _merge_grid(g, t1, 1, 0, 1)

    t2 = VoxelGrid()
    _build_tent_into(t2, 0, 0, 0, seed + 2, color="white", w=7, d=7)
    t2r = v5.transform_grid(t2, VoxelGrid, rotate_deg=90)
    _merge_grid(g, t2r, 15, 0, 2)

    t3 = VoxelGrid()
    _build_tent_into(t3, 0, 0, 0, seed + 3, color="blue", w=5, d=6)
    t3r = v5.transform_grid(t3, VoxelGrid, rotate_deg=270)
    _merge_grid(g, t3r, 1, 0, 13)

    # Central campfire ring + tripod cooking pot + log benches
    cx, cz = 11, 10
    for dx in range(-2, 3):
        for dz in range(-2, 3):
            if abs(dx) == 1 and abs(dz) == 1:
                g.set(cx + dx, 1, cz + dz, _pick(["cobblestone", "cobbled_deepslate"], dx, 1, dz, seed), "wall")
    g.set(cx, 1, cz, _b("campfire[facing=north,lit=true]"), "accent")
    # Hanging pot
    for dx in (-1, 1):
        g.set(cx + dx, 2, cz, _b("spruce_fence"), "frame_roof")
        g.set(cx + dx, 3, cz, _b("spruce_fence"), "frame_roof")
    g.set(cx, 3, cz, _b("spruce_fence"), "frame_roof")
    g.set(cx, 2, cz, _b("chain[axis=y]"), "frame_roof")
    # Log benches around fire
    for x in (cx - 1, cx, cx + 1):
        g.set(x, 1, cz - 3, _b("spruce_log[axis=x]"), "frame_roof")
        g.set(x, 1, cz + 3, _b("spruce_log[axis=x]"), "frame_roof")
    for z in (cz - 1, cz, cz + 1):
        g.set(cx - 3, 1, z, _b("spruce_log[axis=z]"), "frame_roof")
        g.set(cx + 3, 1, z, _b("spruce_log[axis=z]"), "frame_roof")

    # Supply cart in SE corner
    sx, sz = 14, 13
    for x in range(sx, sx + 5):
        for z in range(sz, sz + 3):
            g.set(x, 1, z, _b("spruce_planks"), "frame_roof")
    # Wheels & rails
    for wx in (sx + 1, sx + 3):
        g.set(wx, 1, sz - 1, _b("dark_oak_trapdoor[facing=north,half=bottom,open=true]"), "frame_roof")
        g.set(wx, 1, sz + 3, _b("dark_oak_trapdoor[facing=south,half=bottom,open=true]"), "frame_roof")
    g.set(sx + 5, 1, sz, _b("spruce_fence"), "frame_roof")
    g.set(sx + 5, 1, sz + 2, _b("spruce_fence"), "frame_roof")
    _barrel(g, sx + 1, 2, sz + 1, facing="up")
    _chest(g, sx + 2, 2, sz + 1, facing="south")
    g.set(sx + 3, 2, sz + 1, _b("hay_block[axis=x]"), "accent")

    # Weapon rack & crafting corner
    g.set(10, 1, 16, _b("anvil[facing=north]"), "accent")
    g.set(11, 1, 16, _b("grindstone[face=floor,facing=north]"), "accent")
    g.set(12, 1, 16, _b("crafting_table"), "accent")
    g.set(13, 1, 16, _b("smithing_table"), "accent")

    # Hitching post & water trough
    g.set(16, 1, 10, _b("spruce_fence"), "frame_roof")
    g.set(17, 1, 10, _b("spruce_fence"), "frame_roof")
    g.set(18, 1, 10, _b("spruce_fence"), "frame_roof")
    g.set(17, 1, 11, _b("cauldron"), "accent")
    g.set(18, 1, 11, _b("hay_block[axis=y]"), "accent")

    # Banners & lantern posts
    for lx, lz in ((8, 18), (14, 18), (9, 2)):
        _post_lantern(g, lx, 1, lz, h=3)
    for bx, bz in ((9, 17), (13, 1)):
        g.set(bx, 1, bz, _b("spruce_fence"), "frame_roof")
        g.set(bx, 2, bz, _b("spruce_fence"), "frame_roof")
        _banner(g, bx, 3, bz, color="red", wall=False, facing="south")

    meta = _meta("camp", g, "Field Camp", seed, style, variant, door_local=(11, 19),
                 foundation_palette=["coarse_dirt", "cobblestone", "cobbled_deepslate"])
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 4. Ship (water)
# ---------------------------------------------------------------------------

def _build_ship(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    L = 29  # z=0 stern, z=28 bow
    cx = 5
    deck_y = 4
    sail_accent = variant if variant in ("red", "blue", "green", "orange") else ["red", "blue", "orange"][seed % 3]
    dark_log = _b("dark_oak_log[axis=z]")
    dark_plank = _b("dark_oak_planks")
    spruce_plank = _b("spruce_planks")
    spruce_strip = _b("stripped_spruce_log[axis=z]")
    spruce_slab_t = _b("spruce_slab[type=top]")
    spruce_slab_b = _b("spruce_slab[type=bottom]")

    def half_beam(z: int) -> float:
        # Rounded medieval cog/galleon hull profile
        t = z / (L - 1)
        if t < 0.14:
            return 3.0 + (t / 0.14) * 1.6
        if t < 0.62:
            return 4.6
        u = (t - 0.62) / 0.38
        return max(0.0, 4.6 * math.cos(u * math.pi * 0.5) ** 0.85)

    # Hull cross-sections: keel y=0, waterline y=2, main deck y=4
    for z in range(2, L - 1):
        hb = half_beam(z)
        hb_int = int(round(hb))
        for y in range(0, deck_y + 2):
            if y == 0:
                rad = max(0, int(round(hb * 0.45)))
            elif y == 1:
                rad = max(0, int(round(hb * 0.72)))
            elif y == 2:
                rad = max(0, int(round(hb * 0.90)))
            elif y == 3:
                rad = hb_int
            elif y == 4:
                rad = hb_int
            else:
                # Bulwark rail
                rad = hb_int
            # Higher forecastle near bow
            if z >= L - 6 and y == deck_y + 1:
                rad = hb_int
            if y == deck_y + 1:
                if rad >= 1:
                    g.set(cx - rad, y, z, spruce_slab_b if z % 2 == 0 else _b("dark_oak_fence"), "frame_roof")
                    g.set(cx + rad, y, z, spruce_slab_b if z % 2 == 0 else _b("dark_oak_fence"), "frame_roof")
                continue
            for dx in range(-rad, rad + 1):
                x = cx + dx
                is_outer = (abs(dx) == rad) or (y == 0)
                if y == deck_y:
                    g.set(x, y, z, spruce_plank if abs(dx) < rad else spruce_strip, "wall")
                elif is_outer:
                    if y <= 2:
                        g.set(x, y, z, dark_plank if abs(dx) < rad else dark_log, "frame_roof")
                    else:
                        g.set(x, y, z, spruce_strip if z % 3 == 0 else dark_plank, "frame_roof")
                elif y == 1:
                    g.set(x, y, z, dark_plank, "wall")

    # Stern transom & rudder blade
    for y in range(1, deck_y + 1):
        rad = 3 if y >= 2 else 2
        for dx in range(-rad, rad + 1):
            g.set(cx + dx, y, 2, dark_plank if y < 3 else spruce_plank, "frame_roof")
    for y in range(0, deck_y + 1):
        g.set(cx, y, 1, dark_log, "frame_roof")
        if y <= 2:
            g.set(cx, y, 0, _b("dark_oak_trapdoor[facing=north,half=bottom,open=true]"), "frame_roof")

    # Bowsprit extending past bow (+Z)
    for i in range(6):
        g.set(cx, deck_y + 1 + i // 2, L - 2 + i, _b("spruce_log[axis=z]"), "frame_roof")
    g.set(cx, deck_y + 3, L + 3, _b("spruce_fence"), "frame_roof")
    _lantern(g, cx, deck_y + 2, L + 3, hanging=True)

    # Walkable stern castle cabin (z=2..9, y=5..8)
    cab_y0 = deck_y + 1
    cab_y1 = cab_y0 + 3
    for z in range(2, 10):
        rad = 4 if z >= 4 else 3
        for dx in range(-rad, rad + 1):
            x = cx + dx
            g.set(x, cab_y1 + 1, z, spruce_plank, "wall")
            if abs(dx) == rad or z == 2 or z == 9:
                for y in range(cab_y0, cab_y1 + 1):
                    is_corner = abs(dx) == rad and z in (2, 9)
                    if is_corner:
                        g.set(x, y, z, _b("dark_oak_log[axis=y]"), "frame_roof")
                    elif z == 9 and dx == 0 and y in (cab_y0, cab_y0 + 1):
                        continue
                    elif y == cab_y0 + 1 and ((z == 2 and abs(dx) in (1, 2)) or (abs(dx) == rad and z in (4, 6, 7)) or (z == 9 and abs(dx) == 2)):
                        g.set(x, y, z, _b("yellow_stained_glass_pane"), "accent")
                    else:
                        g.set(x, y, z, spruce_plank if y != cab_y0 else dark_plank, "wall")
    # Clear cabin interior & solid floor plank deck
    for z in range(2, 10):
        rad = 4 if z >= 4 else 3
        for dx in range(-rad + 1, rad):
            g.set(cx + dx, deck_y, z, _b("spruce_planks" if (cx + dx + z) % 2 == 0 else "dark_oak_planks"), "wall")
            for y in range(cab_y0, cab_y1 + 1):
                if z not in (2, 9):
                    g.set(cx + dx, y, z, AIR)
    # 1-wide cabin door tightly flanked by solid spruce wall jambs & lintel
    g.set(cx - 1, cab_y0, 9, spruce_plank, "wall")
    g.set(cx - 1, cab_y0 + 1, 9, spruce_plank, "wall")
    g.set(cx + 1, cab_y0, 9, spruce_plank, "wall")
    g.set(cx + 1, cab_y0 + 1, 9, spruce_plank, "wall")
    g.set(cx, cab_y0 + 2, 9, spruce_plank, "wall")
    _door(g, cx, cab_y0, 9, kind="spruce_door", facing="south")
    # Rich Captain's Cabin interior
    for x in range(cx - 2, cx + 3):
        for z in range(4, 9):
            g.set(x, cab_y0, z, _b("red_carpet" if (abs(x - cx) <= 1 or z == 6) else "brown_carpet"), "accent")
    # Captain's bunk, navigation chart table, bookshelves, storage, greenery & beams
    _bed(g, cx - 2, cab_y0, 4, color="red", facing="north")
    g.set(cx - 2, cab_y0, 5, _b("barrel[facing=up,open=false]"), "accent")
    g.set_block_entity(cx - 2, cab_y0, 5, "minecraft:barrel", {})
    _candle(g, cx - 2, cab_y0 + 1, 5, candles=2, lit=True)
    g.set(cx, cab_y0, 5, _b("cartography_table"), "accent")
    g.set(cx + 1, cab_y0, 5, _b("spruce_slab[type=top]"), "accent")
    _lantern(g, cx, cab_y0 + 1, 5, hanging=False)
    g.set(cx, cab_y0, 6, _b("spruce_stairs[facing=north,half=bottom]"), "accent")
    _chest(g, cx + 2, cab_y0, 3, facing="south")
    _barrel(g, cx + 3, cab_y0, 5, facing="up")
    _barrel(g, cx + 3, cab_y0, 6, facing="up")
    g.set(cx + 3, cab_y0 + 1, 6, _b("bookshelf"), "accent")
    g.set(cx + 3, cab_y0, 7, _b("chiseled_bookshelf"), "accent")
    g.set(cx - 3, cab_y0, 6, _b("bookshelf"), "accent")
    g.set(cx - 3, cab_y0 + 1, 6, _b("bookshelf"), "accent")
    g.set(cx - 3, cab_y0, 7, _b("crafting_table"), "accent")
    _pot(g, cx - 3, cab_y0, 8, "potted_fern")
    _pot(g, cx + 3, cab_y0, 8, "potted_poppy")
    _banner(g, cx, cab_y0 + 2, 3, color=sail_accent, wall=True, facing="south")
    for bz in (4, 6, 8):
        for bx in range(cx - 3, cx + 4):
            g.set(bx, cab_y1, bz, _b("dark_oak_log[axis=x]"), "frame_roof")
    _lantern(g, cx, cab_y1 - 1, 6, hanging=True)
    # Lower Cargo Hold (accessible via main deck hatch)
    for z in range(11, 18):
        for dx in range(-2, 3):
            g.set(cx + dx, 1, z, spruce_plank, "wall")
            g.set(cx + dx, 2, z, AIR)
            g.set(cx + dx, 3, z, AIR)
    for z in (12, 14, 16):
        _barrel(g, cx - 2, 2, z, facing="up")
        _chest(g, cx + 2, 2, z, facing="west")
        g.set(cx - 2, 3, z, _b("hay_block[axis=y]"), "accent")
    g.set(cx, 2, 17, _b("lantern[hanging=false]"), "accent")
    # Solid backing post behind hold ladder so ladder attaches cleanly
    g.set(cx, 2, 11, spruce_plank, "frame_roof")
    g.set(cx, 3, 11, spruce_plank, "frame_roof")
    g.set(cx, deck_y, 13, AIR)
    _ladder_col(g, cx, 2, deck_y, 12, facing="south")
    # Poop deck railing & stern lanterns
    for z in range(2, 10):
        rad = 4 if z >= 4 else 3
        g.set(cx - rad, cab_y1 + 2, z, _b("spruce_fence"), "frame_roof")
        g.set(cx + rad, cab_y1 + 2, z, _b("spruce_fence"), "frame_roof")
    for dx in range(-3, 4):
        g.set(cx + dx, cab_y1 + 2, 2, _b("spruce_fence"), "frame_roof")
    _lantern(g, cx - 3, cab_y1 + 3, 2, hanging=False)
    _lantern(g, cx + 3, cab_y1 + 3, 2, hanging=False)
    g.set(cx, cab_y1 + 2, 3, _b("dark_oak_fence"), "frame_roof")
    g.set(cx, cab_y1 + 3, 3, _b("spruce_trapdoor[facing=south,half=bottom,open=true]"), "accent")
    # Stairs from main deck to poop deck (on port side)
    for step in range(4):
        g.set(cx - 3, deck_y + 1 + step, 13 - step, _b("spruce_stairs[facing=north,half=bottom]"), "frame_roof")
    g.set(cx - 3, cab_y1 + 2, 9, AIR)

    # Cargo on main deck
    _barrel(g, cx + 3, deck_y + 1, 13, facing="up")
    _barrel(g, cx + 3, deck_y + 1, 14, facing="up")
    _chest(g, cx + 2, deck_y + 1, 14, facing="west")
    g.set(cx, deck_y + 1, 13, spruce_slab_t, "wall")
    g.set(cx, deck_y + 1, 14, _b("dark_oak_trapdoor[facing=south,half=bottom,open=false]"), "accent")

    # Main mast (z=16) + Foremast (z=23)
    def build_mast(mz: int, height: int, sail_hw: int, yard_y0: int, yard_y1: int, crows_nest: bool) -> None:
        for y in range(deck_y + 1, deck_y + height + 1):
            blk = _b("spruce_log[axis=y]") if y < deck_y + height - 2 else _b("spruce_fence")
            g.set(cx, y, mz, blk, "frame_roof")
        if crows_nest:
            cny = deck_y + height - 5
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    g.set(cx + dx, cny, mz + dz, _b("spruce_planks"), "frame_roof")
            for dx, dz in ((-2, -1), (-2, 0), (-2, 1), (2, -1), (2, 0), (2, 1), (-1, -2), (0, -2), (1, -2), (-1, 2), (0, 2), (1, 2)):
                g.set(cx + dx, cny + 1, mz + dz, _b("spruce_fence"), "frame_roof")
            _ladder_col(g, cx, deck_y + 1, cny, mz - 1, facing="north")
        # Yards
        for dx in range(-sail_hw, sail_hw + 1):
            g.set(cx + dx, yard_y1, mz + 1, _b("spruce_log[axis=x]"), "frame_roof")
            g.set(cx + dx, yard_y0, mz + 1, _b("spruce_fence"), "frame_roof")
        # Billowing sail
        mid_y = (yard_y0 + yard_y1) // 2
        for y in range(yard_y0, yard_y1 + 1):
            bulge = 2 if abs(y - mid_y) <= (yard_y1 - yard_y0) // 3 else 1
            for dx in range(-sail_hw, sail_hw + 1):
                b_extra = 1 if abs(dx) <= 1 and bulge == 2 else 0
                is_cross = (dx == 0 or y == mid_y) and sail_hw >= 4
                is_stripe = (y == mid_y) and sail_hw < 4
                if is_cross or is_stripe:
                    blk = _b(f"{sail_accent}_wool")
                else:
                    blk = _b("white_wool" if (y + dx) % 3 != 0 else "light_gray_wool")
                g.set(cx + dx, y, mz + bulge + b_extra, blk, "accent")
        # Pennant at masthead
        for i in range(3):
            g.set(cx, deck_y + height, mz - i, _b(f"{sail_accent}_wool"), "accent")

    build_mast(16, 17, 4, deck_y + 6, deck_y + 13, crows_nest=True)
    build_mast(23, 12, 3, deck_y + 5, deck_y + 10, crows_nest=False)

    # Connected diagonal rigging shrouds from bulwark up toward masthead
    for step in range(1, 10):
        off = max(1, 4 - step // 2)
        g.set(cx - off, deck_y + step, 16, _b("spruce_fence" if step % 2 == 0 else "chain[axis=y]"), "frame_roof")
        g.set(cx + off, deck_y + step, 16, _b("spruce_fence" if step % 2 == 0 else "chain[axis=y]"), "frame_roof")

    ship_rooms = [
        {"id": "captain_cabin", "role": "cabin", "origin": [cx - 4, deck_y, 2], "size": [9, 5, 8]},
    ]
    meta = _meta("ship", g, "Medieval Merchant Ship", seed, style, variant, waterline_y=2, door_local=(cx, 9), rooms=ship_rooms)
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 5. Outpost
# ---------------------------------------------------------------------------

def _build_outpost(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    W, L = 25, 23
    # Courtyard ground
    for x in range(W):
        for z in range(L):
            if 1 <= x <= W - 2 and 1 <= z <= L - 2:
                blk = _pick(["grass_block", "coarse_dirt", "dirt_path", "gravel"], x, 0, z, seed)
            else:
                blk = _pick(["cobbled_deepslate", "cobblestone", "coarse_dirt"], x, 0, z, seed)
            g.set(x, 0, z, blk, "wall")

    # Palisade walls (alternating spruce log heights)
    for x in range(1, W - 1):
        for z in (1, L - 2):
            if z == L - 2 and 10 <= x <= 14:
                continue  # Front gate opening
            h = 4 + (1 if (x + z) % 2 == 0 else 0)
            for y in range(1, h + 1):
                g.set(x, y, z, _b("spruce_log[axis=y]"), "frame_roof")
            g.set(x, h + 1, z, _b("dark_oak_fence"), "frame_roof")
    for z in range(1, L - 1):
        for x in (1, W - 2):
            h = 4 + (1 if (x + z) % 2 == 0 else 0)
            for y in range(1, h + 1):
                g.set(x, y, z, _b("spruce_log[axis=y]"), "frame_roof")
            g.set(x, h + 1, z, _b("dark_oak_fence"), "frame_roof")

    # Reinforced corners with torches/lanterns
    for cx, cz in ((1, 1), (W - 2, 1), (1, L - 2), (W - 2, L - 2)):
        for y in range(1, 7):
            g.set(cx, y, cz, _b("dark_oak_log[axis=y]"), "frame_roof")
        _lantern(g, cx, 7, cz, hanging=False)

    # Gatehouse archway at z=L-2 (x=9..15)
    for gx in (9, 15):
        for y in range(1, 8):
            g.set(gx, y, L - 2, _b("dark_oak_log[axis=y]"), "frame_roof")
    for gx in range(9, 16):
        g.set(gx, 6, L - 2, _b("spruce_log[axis=x]"), "frame_roof")
        g.set(gx, 7, L - 2, _b("spruce_planks"), "frame_roof")
        g.set(gx, 8, L - 2, _b("dark_oak_slab[type=bottom]" if gx % 2 == 0 else "spruce_fence"), "frame_roof")
    g.set(10, 5, L - 2, _b("spruce_stairs[facing=west,half=top]"), "frame_roof")
    g.set(14, 5, L - 2, _b("spruce_stairs[facing=east,half=top]"), "frame_roof")
    _lantern(g, 12, 5, L - 2, hanging=True)
    _banner(g, 10, 7, L - 1, color="red", wall=True, facing="south")
    _banner(g, 14, 7, L - 1, color="red", wall=True, facing="south")

    # Watchtower inside NE quadrant
    tw, _ = _build_watchtower(seed + 11, style, variant, compact=True)
    _merge_grid(g, tw, 13, 1, 3)

    # Supply tent inside NW quadrant
    _build_tent_into(g, 3, 0, 3, seed + 5, color="red", w=7, d=7)

    # Courtyard campfire, barrels, weapon bench & hitching post
    g.set(8, 1, 14, _b("campfire[facing=north,lit=true]"), "accent")
    g.set(7, 1, 14, _b("spruce_log[axis=z]"), "frame_roof")
    g.set(8, 1, 16, _b("spruce_log[axis=x]"), "frame_roof")
    _barrel(g, 4, 1, 17, facing="up")
    _barrel(g, 4, 1, 18, facing="up")
    _chest(g, 5, 1, 18, facing="north")
    g.set(6, 1, 18, _b("hay_block[axis=y]"), "accent")
    g.set(17, 1, 17, _b("anvil[facing=west]"), "accent")
    g.set(18, 1, 17, _b("grindstone[face=floor,facing=west]"), "accent")
    g.set(19, 1, 17, _b("cauldron"), "accent")
    g.set(17, 1, 15, _b("spruce_fence"), "frame_roof")
    g.set(18, 1, 15, _b("spruce_fence"), "frame_roof")
    _post_lantern(g, 14, 1, 14, h=3)

    meta = _meta("outpost", g, "Military Outpost", seed, style, variant, door_local=(12, L - 2),
                 foundation_palette=["cobbled_deepslate", "cobblestone", "andesite"])
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 6. Watchtower
# ---------------------------------------------------------------------------

def _rotate_room_dict(rm: Dict[str, Any], mx: int, mz: int, rot_steps: int) -> Dict[str, Any]:
    ox, oy, oz = [int(v) for v in rm["origin"]]
    sx, sy, sz = [int(v) for v in rm["size"]]
    corners = [
        sa._rotate_local_point(ox, oz, mx, mz, rot_steps),
        sa._rotate_local_point(ox + sx - 1, oz, mx, mz, rot_steps),
        sa._rotate_local_point(ox, oz + sz - 1, mx, mz, rot_steps),
        sa._rotate_local_point(ox + sx - 1, oz + sz - 1, mx, mz, rot_steps),
    ]
    x0, x1 = min(c[0] for c in corners), max(c[0] for c in corners)
    z0, z1 = min(c[1] for c in corners), max(c[1] for c in corners)
    return {
        "id": rm["id"],
        "role": rm["role"],
        "origin": [x0, oy, z0],
        "size": [x1 - x0 + 1, sy, z1 - z0 + 1],
    }


def _flip_x_grid(g: VoxelGrid, width: int) -> VoxelGrid:
    """Mirror a VoxelGrid horizontally along X (swapping east<->west & hinge left<->right)."""
    out = VoxelGrid()
    mx = width - 1
    flip_dir = {"east": "west", "west": "east"}
    flip_hinge = {"left": "right", "right": "left"}
    for (x, y, z), blk in g.blocks.items():
        props = dict(blk.props)
        if "facing" in props and props["facing"] in flip_dir:
            props["facing"] = flip_dir[props["facing"]]
        if "hinge" in props and props["hinge"] in flip_hinge:
            props["hinge"] = flip_hinge[props["hinge"]]
        if "east" in props or "west" in props:
            e_v, w_v = props.get("east"), props.get("west")
            if e_v is not None:
                props["west"] = e_v
            elif "west" in props:
                props.pop("west", None)
            if w_v is not None:
                props["east"] = w_v
            elif "east" in props:
                props.pop("east", None)
        nblk = Block(blk.name, tuple(sorted(props.items()))) if props else Block(blk.name, ())
        out.set(mx - x, y, z, nblk, g.roles.get((x, y, z), "wall"))
    for (x, y, z), be in g.block_entities.items():
        out.set_block_entity(mx - x, y, z, be.get("id", ""), dict(be.get("data", {})))
    return out


def _build_watchtower(seed: int, style: str, variant: Optional[str], compact: bool = False) -> Tuple[VoxelGrid, Dict[str, Any]]:
    rng = random.Random(int(seed))
    g = VoxelGrid()
    size = 7 if compact else rng.choice([7, 9])
    ox, oz = 1, 1
    cx, cz = ox + size // 2, oz + size // 2
    base_h = rng.choice([5, 6])
    upper_h = rng.choice([4, 5])
    mid_h = base_h + upper_h - 1
    top_y = mid_h + 1

    # Seed-parametric themes & silhouettes
    themes = [
        (["cobbled_deepslate", "deepslate_bricks", "tuff"], ["stone_bricks", "cracked_stone_bricks", "andesite", "stone"], "dark_oak", "spruce", "deepslate_tiles", "deepslate_tile", "deepslate_bricks", "deepslate_brick"),
        (["cobblestone", "mossy_cobblestone", "andesite"], ["stone_bricks", "andesite", "stone"], "spruce", "oak", "dark_oak_planks", "dark_oak", "stone_bricks", "stone_brick"),
        (["tuff", "cobbled_deepslate", "tuff_bricks"], ["tuff_bricks", "andesite", "stone_bricks"], "dark_oak", "spruce", "spruce_planks", "spruce", "deepslate_tiles", "deepslate_tile"),
        (["polished_blackstone_bricks", "cobbled_deepslate", "deepslate_bricks"], ["stone_bricks", "deepslate_bricks", "andesite"], "dark_oak", "spruce", "deepslate_tiles", "deepslate_tile", "polished_blackstone_bricks", "polished_blackstone_brick"),
    ]
    stone_base, stone_mid, frame_wood, plank_wood, roof_blk, roof_mat, trim_blk, trim_mat = rng.choice(themes)
    accent_color = rng.choice(["red", "blue", "green", "orange", "purple"])
    crown_style = rng.choice(["canopy", "battlements", "gable", "spire"])
    has_side_balcony = (not compact) and (size >= 9) and (rng.random() < 0.65)
    balcony_side = rng.choice(["west", "east"])
    rot_steps = 0 if compact else rng.choice([0, 1, 2, 3])
    rot_deg = rot_steps * 90

    floor_a = f"{plank_wood}_planks"
    floor_b = f"{frame_wood}_planks"
    frame_log = f"{frame_wood}_log[axis=y]"
    beam_x = f"{frame_wood}_log[axis=x]"
    fence_blk = f"{plank_wood}_fence"
    carpet_blk = f"{accent_color}_carpet"
    roof_slab_b = f"{roof_mat}_slab[type=bottom]"
    roof_stair_name = f"{roof_mat}_stairs"
    trim_slab_b = f"{trim_mat}_slab[type=bottom]"
    trim_stair_name = f"{trim_mat}_stairs"
    wall_slit = "deepslate_brick_wall" if "deepslate" in stone_base[0] else "stone_brick_wall"

    # Ground-level stepped plinth & Floor 1 foundation slab (y = 0, so door sits flush at y = 1!)
    for x in range(ox - 1, ox + size + 1):
        for z in range(oz - 1, oz + size + 1):
            g.set(x, 0, z, _pick(stone_base, x, 0, z, seed), "wall")

    # Main stone shaft (hollow interior, Floor 1 walk y = 1..base_h-1)
    for y in range(1, base_h + 1):
        for x in range(ox, ox + size):
            for z in range(oz, oz + size):
                if x in (ox, ox + size - 1) or z in (oz, oz + size - 1):
                    pal = stone_base if y <= 2 else stone_mid
                    g.set(x, y, z, _pick(pal, x, y, z, seed), "wall")

    # Timber-framed upper shaft (Floor 2 walk y = base_h+1..mid_h)
    for y in range(base_h + 1, mid_h + 1):
        for x in range(ox, ox + size):
            for z in range(oz, oz + size):
                edge_x = x in (ox, ox + size - 1)
                edge_z = z in (oz, oz + size - 1)
                if edge_x and edge_z:
                    g.set(x, y, z, _b(frame_log), "frame_roof")
                elif edge_x or edge_z:
                    g.set(x, y, z, _b(floor_a) if y in (base_h + 1, mid_h) else _pick(stone_mid, x, y, z, seed), "wall")

    # Overhanging watch parapet / machicolations (platform floor at top_y, walk y = top_y + 1)
    for x in range(ox - 1, ox + size + 1):
        for z in range(oz - 1, oz + size + 1):
            edge_x = x in (ox - 1, ox + size)
            edge_z = z in (oz - 1, oz + size)
            g.set(x, top_y, z, _b(floor_a) if not (edge_x or edge_z) else _b(trim_blk), "frame_roof")
            if edge_x or edge_z:
                if edge_x and edge_z:
                    if crown_style == "battlements":
                        g.set(x, top_y + 1, z, _b(trim_blk), "frame_roof")
                        g.set(x, top_y + 2, z, _b(trim_slab_b), "frame_roof")
                        _lantern(g, x, top_y + 3, z, hanging=False)
                    else:
                        # Continuous corner timber roof posts (never overwritten by lanterns)
                        for py in range(top_y + 1, top_y + 4):
                            g.set(x, py, z, _b(frame_log), "frame_roof")
                elif (x + z) % 2 == 0:
                    g.set(x, top_y + 1, z, _b(trim_blk), "frame_roof")
                    g.set(x, top_y + 2, z, _b(trim_slab_b), "frame_roof")
                else:
                    g.set(x, top_y + 1, z, _b(fence_blk), "frame_roof")

    # Interior floor slabs (1x1 hatch carved cleanly AFTER all furnishing & beams!)
    for x in range(ox + 1, ox + size - 1):
        for z in range(oz + 1, oz + size - 1):
            g.set(x, 0, z, _b(floor_a if (x + z) % 2 == 0 else "cobblestone"), "wall")
            g.set(x, base_h, z, _b(floor_a if (x + z) % 2 == 0 else floor_b), "wall")

    # Doorway facing +Z, flush at y = 1 above paste_anchor_y
    _clear(g, cx, 1, oz + size - 1, cx, 2, oz + size)
    _door(g, cx, 1, oz + size - 1, kind=f"{plank_wood}_door", facing="south")
    g.set(cx, 3, oz + size - 1, _b("stone_bricks"), "wall")
    g.set(cx, 0, oz + size, _b("stone_bricks"), "wall")
    g.set(cx - 1, 1, oz + size, _b(fence_blk), "frame_roof")
    g.set(cx + 1, 1, oz + size, _b(fence_blk), "frame_roof")
    g.set(cx - 1, 2, oz + size, _b(fence_blk), "frame_roof")
    g.set(cx + 1, 2, oz + size, _b(fence_blk), "frame_roof")
    _lantern(g, cx, 3, oz + size, hanging=True)

    # Arrow slits (north slits flank cx so solid backing wall behind ladder stays 100% intact)
    for wy, include_south in ((3, False), (4, True), (base_h + 2, True)):
        if wy >= mid_h:
            continue
        g.set(ox, wy, cz, _b(wall_slit), "accent")
        g.set(ox + size - 1, wy, cz, _b(wall_slit), "accent")
        if wy in (3, base_h + 2):
            g.set(cx - 2, wy, oz, _b(wall_slit), "accent")
            g.set(cx + 2, wy, oz, _b(wall_slit), "accent")
        if include_south:
            g.set(cx, wy, oz + size - 1, _b(wall_slit), "accent")

    # Optional cantilevered Floor 2 side lookout balcony
    if has_side_balcony:
        bx_out = (ox - 1) if balcony_side == "west" else (ox + size)
        bx_wall = ox if balcony_side == "west" else (ox + size - 1)
        for dz_b in (-1, 0, 1):
            bz_b = cz + dz_b
            g.set(bx_out, base_h, bz_b, _b(floor_b), "frame_roof")
            g.set(bx_out, base_h + 1, bz_b, _b(fence_blk), "frame_roof")
            if dz_b == 0:
                g.set(bx_out, base_h + 2, bz_b, _b(fence_blk), "frame_roof")
                _lantern(g, bx_out, base_h + 3, bz_b, hanging=False)
                g.set(bx_wall, base_h + 1, bz_b, _b(f"{plank_wood}_stairs[facing={'west' if balcony_side == 'west' else 'east'},half=top]"), "frame_roof")
                g.set(bx_wall, base_h + 2, bz_b, _b(wall_slit), "accent")

    # Exterior facade banner(s)
    _banner(g, cx, base_h + 2, oz + size, color=accent_color, wall=True, facing="south")
    if size >= 9 and rng.random() < 0.7:
        _banner(g, ox - 1, base_h + 2, cz, color=accent_color, wall=True, facing="west")
        _banner(g, ox + size, base_h + 2, cz, color=accent_color, wall=True, facing="east")

    # Furnish Floor 1: Armory (y = 1 walk, y = 1..base_h-1 headroom)
    for x in range(cx - 1, cx + 2):
        for z in range(cz - 1, oz + size - 1):
            g.set(x, 1, z, _b(carpet_blk), "accent")
    _chest(g, ox + 1, 1, oz + 1, facing="south")
    _barrel(g, ox + size - 2, 1, oz + 1, facing="up")
    _barrel(g, ox + size - 2, 2, oz + 1, facing="up")
    g.set(ox + 1, 1, cz, _b("anvil[facing=east]"), "accent")
    g.set(ox + 1, 1, cz + 1, _b("grindstone[face=floor,facing=east]"), "accent")
    g.set(ox + size - 2, 1, cz, _b("crafting_table"), "accent")
    g.set(ox + size - 2, 1, cz + 1, _b("chiseled_bookshelf"), "accent")
    if not compact:
        _pot(g, ox + 1, 1, oz + size - 2, "potted_fern")
        _pot(g, ox + size - 2, 1, oz + size - 2, "potted_poppy")
        g.set(ox + 1, 2, oz + 1, _b("bookshelf"), "accent")
        _barrel(g, ox + 2, 1, oz + 1, facing="up")
        _candle(g, ox + size - 2, 2, cz, candles=2, lit=True)
        _banner(g, ox + 1, 3, oz + 2, color=accent_color, wall=True, facing="east")
        _banner(g, ox + size - 2, 3, oz + 2, color=accent_color, wall=True, facing="west")
        # Floor 1 exposed ceiling beams (south of hatch opening)
        for bx in range(ox + 1, ox + size - 1):
            g.set(bx, base_h - 1, cz + 1, _b(beam_x), "frame_roof")
    _lantern(g, cx, base_h - 1, cz, hanging=True)

    # Furnish Floor 2: Guard Room (base_h floor, gy = base_h + 1 walk)
    gy = base_h + 1
    for x in range(cx - 1, cx + 2):
        for z in range(cz - 1, cz + 2):
            g.set(x, gy, z, _b(carpet_blk), "accent")
    if not compact:
        _bed(g, ox + 1, gy, oz + size - 3, color=accent_color, facing="south")
        _barrel(g, ox + 1, gy, cz - 1, facing="up")
        _candle(g, ox + 1, gy + 1, cz - 1, candles=2, lit=True)
        g.set(ox + size - 2, gy, cz, _b("cartography_table"), "accent")
        g.set(ox + size - 2, gy, cz + 1, _b(f"{plank_wood}_slab[type=top]"), "accent")
        _candle(g, ox + size - 2, gy + 1, cz + 1, candles=3, lit=True)
        g.set(ox + size - 3, gy, cz, _b(f"{plank_wood}_stairs[facing=east,half=bottom]"), "accent")
        _chest(g, ox + size - 2, gy, oz + 1, facing="south")
        g.set(ox + size - 2, gy, oz + 2, _b("bookshelf"), "accent")
        g.set(ox + size - 2, gy + 1, oz + 2, _b("bookshelf"), "accent")
        g.set(ox + size - 2, gy, oz + size - 2, _b("decorated_pot"), "accent")
        g.set(ox + size - 2, gy + 1, oz + size - 2, _b("spruce_leaves[persistent=true]"), "accent")
        _banner(g, ox + 1, gy + 2, cz, color=accent_color, wall=True, facing="east")
        _banner(g, ox + size - 2, gy + 2, cz, color=accent_color, wall=True, facing="west")
        # Floor 2 exposed ceiling beams (south of hatch opening)
        for bx in range(ox + 1, ox + size - 1):
            g.set(bx, mid_h, cz + 1, _b(beam_x), "frame_roof")
    else:
        _bed(g, ox + 1, gy, oz + size - 3, color=accent_color, facing="south")
        _chest(g, ox + size - 2, gy, oz + 1, facing="south")
    _lantern(g, cx, mid_h, cz, hanging=True)

    # Top watch platform: signal brazier + arrow supply + target
    g.set(ox + size - 2, top_y + 1, oz + size - 2, _b("campfire[facing=north,lit=true]"), "accent")
    _chest(g, ox + 1, top_y + 1, oz + size - 2, facing="north")
    _barrel(g, ox + 2, top_y + 1, oz + size - 2, facing="up")
    if not compact:
        g.set(ox + size - 2, top_y + 1, oz + 1, _b("target"), "accent")

    # Seed-varied crown silhouette
    r_y0 = top_y + 4
    span = (size + 2) // 2
    if crown_style == "battlements":
        # Open crenellated tower with a tall corner banner flagpole / turret
        pole_x, pole_z = ox - 1, oz - 1
        for py in range(top_y + 1, top_y + 8):
            g.set(pole_x, py, pole_z, _b(fence_blk), "frame_roof")
        for bz_f in range(1, 4):
            g.set(pole_x, top_y + 7, pole_z + bz_f, _b(f"{accent_color}_wool"), "accent")
            g.set(pole_x, top_y + 6, pole_z + bz_f, _b(f"{accent_color}_wool"), "accent")
        g.set(cx, top_y + 1, oz + size - 2, _b("campfire[facing=north,lit=true]"), "accent")
    elif crown_style == "gable":
        # Pitched gable roof oriented along X above corner posts
        eave_z = span + 1
        for dx in range(-span - 1, span + 2):
            is_trim = abs(dx) == span + 1
            st_n = trim_stair_name if is_trim else roof_stair_name
            sl_n = trim_slab_b if is_trim else roof_slab_b
            for step in range(eave_z + 1):
                y = r_y0 + step
                if step == eave_z:
                    g.set(cx + dx, y, cz, _b(sl_n), "frame_roof")
                    g.set(cx + dx, y - 1, cz, _b(beam_x), "frame_roof")
                else:
                    g.set(cx + dx, y, cz - eave_z + step, _b(f"{st_n}[facing=south,half=bottom]"), "frame_roof")
                    g.set(cx + dx, y, cz + eave_z - step, _b(f"{st_n}[facing=north,half=bottom]"), "frame_roof")
        for gx in (cx - span, cx + span):
            for step in range(1, eave_z):
                for gz in range(cz - eave_z + step + 1, cz + eave_z - step):
                    g.set(gx, r_y0 + step, gz, _b(floor_a), "wall")
        _lantern(g, cx, r_y0 + eave_z + 1, cz, hanging=False)
        for px in (ox, ox + size - 1):
            for pz in (oz, oz + size - 1):
                _lantern(g, px, top_y + 3, pz, hanging=True)
    else:
        # "canopy" or taller stepped "spire"
        eave_rad = span + 1
        for dx in range(-eave_rad, eave_rad + 1):
            for dz in range(-eave_rad, eave_rad + 1):
                if abs(dx) == eave_rad or abs(dz) == eave_rad:
                    g.set(cx + dx, r_y0, cz + dz, _b(roof_slab_b), "frame_roof")
        extra_spire = 2 if crown_style == "spire" else 0
        for layer in range(span + 1):
            rad = span - layer
            y = r_y0 + layer * (1 if layer < span - 1 or extra_spire == 0 else 1)
            for dx in range(-rad, rad + 1):
                for dz in range(-rad, rad + 1):
                    if abs(dx) == rad or abs(dz) == rad or layer == span:
                        g.set(cx + dx, y, cz + dz, _b(roof_blk if layer % 2 == 0 else trim_blk), "frame_roof")
        if extra_spire:
            for sy in range(1, extra_spire + 2):
                g.set(cx, r_y0 + span + sy, cz, _b(fence_blk if sy < extra_spire + 1 else "lightning_rod[facing=up]"), "frame_roof")
            _lantern(g, cx, r_y0 + span + extra_spire + 2, cz, hanging=False)
        else:
            _lantern(g, cx, r_y0 + span + 1, cz, hanging=False)
        for px in (ox, ox + size - 1):
            for pz in (oz, oz + size - 1):
                _lantern(g, px, top_y + 3, pz, hanging=True)

    # FINAL PASS: guaranteed solid ladder backing wall + STRICT 1x1 hatch opening + solid surrounding floors + continuous ladder
    lx, lz = cx, oz + 1
    for y in range(0, top_y + 1):
        g.set(lx, y, oz, _b(trim_blk if y == top_y else "stone_bricks"), "wall")
    for fy in (base_h, top_y):
        # Strictly 1x1 opening at (lx, fy, lz) — zero extra floor holes!
        g.set(lx, fy, lz, AIR)
        g.set(lx, fy + 1, lz, AIR)
        g.set(lx, fy + 2, lz, AIR)
        # Guarantee ALL surrounding floor cells are solid planks with clear 2-block headroom to step off safely
        for sx_p, sz_p in ((lx - 1, lz), (lx, lz + 1), (lx - 1, lz + 1), (lx + 1, lz), (lx + 1, lz + 1)):
            if ox + 1 <= sx_p <= ox + size - 2 and oz + 1 <= sz_p <= oz + size - 2:
                g.set(sx_p, fy, sz_p, _b(floor_a), "wall")
        for sx_p, sz_p in ((lx - 1, lz), (lx, lz + 1), (lx - 1, lz + 1)):
            if ox + 1 <= sx_p <= ox + size - 2 and oz + 1 <= sz_p <= oz + size - 2:
                g.set(sx_p, fy + 1, sz_p, AIR)
                g.set(sx_p, fy + 2, sz_p, AIR)
    # Clear Floor 1 ladder approach and install continuous ladder from y = 1 through top_y
    for hz in (lz, lz + 1):
        g.set(lx, 1, hz, AIR)
        g.set(lx, 2, hz, AIR)
    _ladder_col(g, lx, 1, top_y, lz, facing="south")

    wt_rooms = None if compact else [
        {"id": "armory_floor1", "role": "armory", "origin": [ox, 0, oz], "size": [size, base_h, size]},
        {"id": "guard_room_floor2", "role": "bedroom", "origin": [ox, base_h, oz], "size": [size, top_y - base_h, size]},
    ]
    norm, (min_x, min_y, min_z) = g.normalized()
    door_pt = (cx - min_x, oz + size - min_z)
    adj_rooms = None if wt_rooms is None else [
        {"id": r["id"], "role": r["role"], "origin": [r["origin"][0] - min_x, r["origin"][1] - min_y, r["origin"][2] - min_z], "size": list(r["size"])}
        for r in wt_rooms
    ]
    if rot_steps:
        _, _, _, rmx, _rmy, rmz = norm.bounds()
        norm = v5.transform_grid(norm, VoxelGrid, rotate_deg=rot_deg)
        door_pt = sa._rotate_local_point(door_pt[0], door_pt[1], rmx, rmz, rot_steps)
        if adj_rooms is not None:
            adj_rooms = [_rotate_room_dict(r, rmx, rmz, rot_steps) for r in adj_rooms]

    meta = _meta("watchtower", norm, "Watchtower", seed, style, variant, door_local=door_pt,
                 foundation_palette=stone_base, rooms=adj_rooms)
    meta["watchtower_crown"] = crown_style
    meta["watchtower_size"] = size
    meta["watchtower_door_side"] = sa.ROT_STEPS_TO_FACING[rot_steps]
    meta["watchtower_balcony"] = balcony_side if has_side_balcony else None
    meta["watchtower_floors_y"] = [base_h, top_y]
    return norm, meta


# ---------------------------------------------------------------------------
# 7. Warehouse
# ---------------------------------------------------------------------------

def _build_warehouse(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    W, L = 13, 19  # x=0..12, z=0..18
    ox, oz = 1, 1
    stone = ["cobbled_deepslate", "deepslate_bricks", "andesite"]
    upper = ["calcite", "diorite", "spruce_planks"]

    # Foundation + floor
    for x in range(ox, ox + W):
        for z in range(oz, oz + L):
            g.set(x, 0, z, _pick(stone, x, 0, z, seed), "wall")
            g.set(x, 1, z, _b("spruce_planks") if ox < x < ox + W - 1 and oz < z < oz + L - 1 else _pick(stone, x, 1, z, seed), "wall")

    # Ground floor stone walls (y=2..6)
    for y in range(2, 7):
        for x in range(ox, ox + W):
            for z in range(oz, oz + L):
                ex = x in (ox, ox + W - 1)
                ez = z in (oz, oz + L - 1)
                if ex and ez:
                    g.set(x, y, z, _b("dark_oak_log[axis=y]"), "frame_roof")
                elif ex or ez:
                    g.set(x, y, z, _pick(stone, x, y, z, seed), "wall")

    # Upper timber loft (y=7..11)
    for x in range(ox, ox + W):
        for z in range(oz, oz + L):
            g.set(x, 7, z, _b("spruce_planks"), "wall")
    for y in range(8, 12):
        for x in range(ox, ox + W):
            for z in range(oz, oz + L):
                ex = x in (ox, ox + W - 1)
                ez = z in (oz, oz + L - 1)
                if (ex and ez) or (ex and (z - oz) % 4 == 0) or (ez and (x - ox) % 4 == 0):
                    g.set(x, y, z, _b("dark_oak_log[axis=y]"), "frame_roof")
                elif ex or ez:
                    g.set(x, y, z, _pick(upper, x, y, z, seed) if y != 8 else _b("stripped_spruce_log[axis=x]" if ez else "stripped_spruce_log[axis=z]"), "wall")

    # Gable roof along Z axis
    cx = ox + W // 2
    r0 = 12
    for step in range(W // 2 + 2):
        y = r0 + step
        lx = cx - (W // 2 + 1 - step)
        rx = cx + (W // 2 + 1 - step)
        for z in range(oz - 1, oz + L + 1):
            is_trim = z in (oz - 1, oz + L)
            if lx == rx:
                g.set(lx, y, z, _b("deepslate_tiles"), "frame_roof")
                g.set(lx, y + 1, z, _b("deepslate_tile_slab[type=bottom]"), "frame_roof")
            else:
                g.set(lx, y, z, _b("spruce_stairs[facing=east,half=bottom]" if is_trim else "deepslate_tile_stairs[facing=east,half=bottom]"), "frame_roof")
                g.set(rx, y, z, _b("spruce_stairs[facing=west,half=bottom]" if is_trim else "deepslate_tile_stairs[facing=west,half=bottom]"), "frame_roof")
        # Gable triangles
        for z in (oz, oz + L - 1):
            for x in range(lx + 1, rx):
                if ox <= x <= ox + W - 1:
                    g.set(x, y, z, _pick(upper, x, y, z, seed), "wall")

    # Wide double cart doors on front (+Z)
    for dx in (-1, 0, 1):
        for y in range(2, 5):
            g.set(cx + dx, y, oz + L - 1, AIR)
    g.set(cx - 2, 4, oz + L - 1, _b("spruce_stairs[facing=east,half=top]"), "frame_roof")
    g.set(cx + 2, 4, oz + L - 1, _b("spruce_stairs[facing=west,half=top]"), "frame_roof")
    g.set(cx - 1, 2, oz + L - 1, _b("spruce_fence_gate[facing=south,open=true]"), "frame_roof")
    g.set(cx + 1, 2, oz + L - 1, _b("spruce_fence_gate[facing=south,open=true]"), "frame_roof")
    _lantern(g, cx - 2, 4, oz + L, hanging=True)
    _lantern(g, cx + 2, 4, oz + L, hanging=True)

    # Upper loft loading hatch + protruding wooden crane beam + hanging barrel
    for dx in (-1, 0, 1):
        for y in range(8, 11):
            g.set(cx + dx, y, oz + L - 1, AIR)
    for z in range(oz + L - 1, oz + L + 4):
        g.set(cx, 12, z, _b("spruce_log[axis=z]"), "frame_roof")
    g.set(cx, 11, oz + L + 3, _b("spruce_fence"), "frame_roof")
    for y in range(6, 11):
        g.set(cx, y, oz + L + 3, _b("chain[axis=y]"), "frame_roof")
    _barrel(g, cx, 5, oz + L + 3, facing="up")
    _lantern(g, cx, 10, oz + L, hanging=True)

    # Side windows
    for z in (oz + 3, oz + 7, oz + 11, oz + 15):
        for side_x in (ox, ox + W - 1):
            g.set(side_x, 4, z, _b("iron_bars"), "accent")
            g.set(side_x, 9, z, _b("yellow_stained_glass_pane"), "accent")

    # Striped hardwood floor with central stone cart aisle
    for x in range(ox + 1, ox + W - 1):
        for z in range(oz + 1, oz + L - 1):
            if abs(x - cx) <= 1:
                g.set(x, 1, z, _pick(["cobblestone", "andesite", "polished_andesite"], x, 1, z, seed), "wall")
            else:
                g.set(x, 1, z, _b("spruce_planks" if z % 2 == 0 else "dark_oak_planks"), "wall")
            g.set(x, 7, z, _b("spruce_planks" if x % 2 == 0 else "oak_planks"), "wall")

    # Ground floor cargo stacks, clerk desk, greenery, ceiling beams
    for z in range(oz + 3, oz + L - 5, 2):
        _barrel(g, ox + 2, 2, z, facing="up")
        _barrel(g, ox + 2, 3, z, facing="up")
        _barrel(g, ox + 1, 2, z, facing="up")
        g.set(ox + 1, 3, z, _b("hay_block[axis=y]"), "accent")
        _chest(g, ox + W - 3, 2, z, facing="west")
        g.set(ox + W - 3, 3, z, _b("hay_block[axis=y]"), "accent")
        g.set(ox + W - 2, 2, z, _b("composter"), "accent")
        g.set(ox + W - 2, 3, z, _b("oak_trapdoor[facing=west,half=bottom,open=false]"), "accent")
    # Fill north & south perimeter wall bays with crates, barrels & signage (keeping door & ladder clear)
    for x in range(ox + 3, ox + W - 1):
        _barrel(g, x, 2, oz + 1, facing="up")
        if x % 2 == 0:
            g.set(x, 3, oz + 1, _b("hay_block[axis=y]"), "accent")
        else:
            g.set(x, 3, oz + 1, _b("bookshelf"), "accent")
        g.set(x, 2, oz + 2, _b("brown_carpet"), "accent")
    for x in (ox + 1, ox + 2, ox + 3, ox + W - 4, ox + W - 3, ox + W - 2):
        _barrel(g, x, 2, oz + L - 2, facing="up")
        g.set(x, 3, oz + L - 2, _b("hay_block[axis=x]" if x % 2 == 0 else "oak_trapdoor[facing=north,half=bottom,open=false]"), "accent")
    for z in range(oz + 3, oz + L - 2):
        g.set(ox + 3, 2, z, _b("brown_carpet"), "accent")
        g.set(ox + W - 4, 2, z, _b("brown_carpet"), "accent")
    _banner(g, cx - 3, 5, oz + 1, color="brown", wall=True, facing="south")
    _banner(g, cx + 3, 5, oz + 1, color="brown", wall=True, facing="south")
    # Clerk's corner office near front-east door
    g.set(ox + W - 3, 2, oz + L - 4, _b("lectern[facing=west]"), "accent")
    g.set(ox + W - 2, 2, oz + L - 3, _b("cartography_table"), "accent")
    g.set(ox + W - 3, 2, oz + L - 3, _b("spruce_slab[type=top]"), "accent")
    _candle(g, ox + W - 3, 3, oz + L - 3, candles=2, lit=True)
    g.set(ox + W - 4, 2, oz + L - 3, _b("spruce_stairs[facing=east,half=bottom]"), "accent")
    g.set(ox + W - 2, 2, oz + L - 4, _b("bookshelf"), "accent")
    g.set(ox + W - 2, 3, oz + L - 4, _b("chiseled_bookshelf"), "accent")
    _pot(g, ox + 1, 2, oz + L - 2, "potted_fern")
    _pot(g, ox + W - 2, 2, oz + 2, "potted_fern")
    for z in range(oz + 2, oz + L - 2):
        g.set(cx, 2, z, _b("brown_carpet"), "accent")
        g.set(cx - 1, 2, z, _b("gray_carpet" if z % 2 == 0 else "brown_carpet"), "accent")
        g.set(cx + 1, 2, z, _b("gray_carpet" if z % 2 == 0 else "brown_carpet"), "accent")
    # Ceiling cross-beams on floor 1 (y=6) & loft (y=11)
    for bz in (oz + 4, oz + 8, oz + 12, oz + 16):
        for bx in range(ox + 1, ox + W - 1):
            g.set(bx, 6, bz, _b("dark_oak_log[axis=x]"), "frame_roof")
            g.set(bx, 11, bz, _b("dark_oak_log[axis=x]"), "frame_roof")
    # Clear loft hatch for ladder
    g.set(ox + 2, 7, oz + 1, AIR)
    g.set(ox + 2, 7, oz + 2, AIR)
    _ladder_col(g, ox + 2, 2, 8, oz + 1, facing="south")
    # Upper loft cargo, hoist winch, books & greenery
    for z in range(oz + 3, oz + L - 3, 2):
        g.set(ox + 1, 8, z, _b("hay_block[axis=y]"), "accent")
        g.set(ox + 2, 8, z, _b("hay_block[axis=y]"), "accent")
        g.set(ox + 2, 9, z, _b("hay_block[axis=x]"), "accent")
        _barrel(g, ox + 3, 8, z, facing="up")
        _chest(g, ox + W - 3, 8, z, facing="west")
        _barrel(g, ox + W - 2, 8, z, facing="up")
        g.set(ox + W - 2, 9, z, _b("bookshelf" if z % 2 == 0 else "hay_block[axis=y]"), "accent")
    for x in range(ox + 3, ox + W - 1):
        _barrel(g, x, 8, oz + 1, facing="up")
        g.set(x, 9, oz + 1, _b("hay_block[axis=y]" if x % 2 == 0 else "bookshelf"), "accent")
    for x in (ox + 1, ox + 2, ox + 3, ox + W - 4, ox + W - 3, ox + W - 2):
        g.set(x, 8, oz + L - 2, _b("hay_block[axis=y]" if x % 2 == 0 else "barrel[facing=up,open=false]"), "accent")
        if x % 2 == 1:
            g.set_block_entity(x, 8, oz + L - 2, "minecraft:barrel", {})
    for z in range(oz + 2, oz + L - 2):
        for x in (cx - 1, cx, cx + 1):
            g.set(x, 8, z, _b("brown_carpet"), "accent")
        g.set(ox + 3, 8, z, _b("brown_carpet"), "accent")
        g.set(ox + W - 4, 8, z, _b("brown_carpet"), "accent")
    g.set(cx + 1, 8, oz + L - 3, _b("anvil[facing=west]"), "accent")
    _candle(g, ox + 3, 9, oz + 3, candles=3, lit=True)
    _pot(g, ox + W - 2, 8, oz + L - 2, "potted_fern")
    _pot(g, ox + 1, 8, oz + L - 2, "potted_poppy")
    for z in (oz + 5, oz + 10, oz + 14):
        _lantern(g, cx, 6, z, hanging=True)
        _lantern(g, cx, 11, z, hanging=True)

    # Exterior dockside cargo
    _barrel(g, ox + W, 1, oz + L - 4, facing="up")
    _barrel(g, ox + W, 1, oz + L - 5, facing="up")
    g.set(ox - 1, 1, oz + L - 4, _b("hay_block[axis=x]"), "accent")
    g.set(ox - 1, 1, oz + L - 5, _b("hay_block[axis=y]"), "accent")

    wh_rooms = [
        {"id": "cargo_floor", "role": "storage", "origin": [ox, 1, oz], "size": [W, 6, L]},
        {"id": "storage_loft", "role": "storage", "origin": [ox, 7, oz], "size": [W, 5, L]},
    ]
    meta = _meta("warehouse", g, "Harbor Warehouse", seed, style, variant, door_local=(cx, oz + L - 1),
                 foundation_palette=["cobbled_deepslate", "deepslate_bricks", "andesite"], rooms=wh_rooms)
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 8. Church
# ---------------------------------------------------------------------------

def _build_church(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    cx_l, cx_r = 8, 9  # even width for symmetric double doors
    nave_x0, nave_x1 = 3, 14
    cz_nave0, cz_nave1 = 2, 20
    stone = ["stone_bricks", "andesite", "tuff", "cracked_stone_bricks"]
    base = ["cobbled_deepslate", "deepslate_bricks"]
    roof_mat = "oxidized_copper" if variant == "copper" else "deepslate_tiles"
    roof_st = "oxidized_cut_copper_stairs" if variant == "copper" else "deepslate_tile_stairs"
    glass_cols = ["cyan_stained_glass_pane", "light_blue_stained_glass_pane", "blue_stained_glass_pane", "yellow_stained_glass_pane"]

    # Nave floor & walls (y=0..10)
    for x in range(nave_x0, nave_x1 + 1):
        for z in range(cz_nave0, cz_nave1 + 1):
            is_edge = x in (nave_x0, nave_x1) or z in (cz_nave0, cz_nave1)
            g.set(x, 0, z, _pick(base, x, 0, z, seed), "wall")
            if not is_edge:
                g.set(x, 1, z, _b("polished_andesite" if (x + z) % 2 == 0 else "stone_bricks"), "wall")
                if x in (cx_l, cx_r):
                    g.set(x, 2, z, _b("red_carpet"), "accent")
                elif x in (cx_l - 1, cx_r + 1) and z >= cz_nave0 + 5:
                    g.set(x, 2, z, _b("yellow_carpet"), "accent")
            else:
                for y in range(1, 11):
                    pal = base if y <= 2 else stone
                    g.set(x, y, z, _pick(pal, x, y, z, seed), "wall")

    # Transept arms (x=1..16, z=8..13)
    for x in range(1, 17):
        for z in range(8, 14):
            in_nave = nave_x0 <= x <= nave_x1
            is_edge = x in (1, 16) or z in (8, 13)
            g.set(x, 0, z, _pick(base, x, 0, z, seed), "wall")
            if not in_nave:
                if is_edge:
                    for y in range(1, 10):
                        g.set(x, y, z, _pick(base if y <= 2 else stone, x, y, z, seed), "wall")
                else:
                    g.set(x, 1, z, _b("polished_andesite" if (x + z) % 2 == 0 else "stone_bricks"), "wall")
    # Clear transept openings into nave
    for z in range(9, 13):
        for y in range(2, 8):
            g.set(nave_x0, y, z, AIR)
            g.set(nave_x1, y, z, AIR)

    # Nave gable roof (even span: x=2..15 -> 7 steps)
    for step in range(7):
        y = 11 + step
        lx, rx = nave_x0 - 1 + step, nave_x1 + 1 - step
        for z in range(cz_nave0 - 1, cz_nave1 + 1):
            g.set(lx, y, z, _b(f"{roof_st}[facing=east,half=bottom]"), "frame_roof")
            g.set(rx, y, z, _b(f"{roof_st}[facing=west,half=bottom]"), "frame_roof")
            if lx + 1 == rx:
                g.set(lx, y + 1, z, _b("deepslate_tile_slab[type=bottom]"), "frame_roof")
                g.set(rx, y + 1, z, _b("deepslate_tile_slab[type=bottom]"), "frame_roof")
        for z in (cz_nave0, cz_nave1):
            for x in range(lx + 1, rx):
                if nave_x0 <= x <= nave_x1:
                    g.set(x, y, z, _pick(stone, x, y, z, seed), "wall")

    # Transept gable roofs
    for step in range(4):
        y = 10 + step
        for x in (1, 2, 3, 14, 15, 16):
            g.set(x, y, 7 + step, _b(f"{roof_st}[facing=south,half=bottom]"), "frame_roof")
            g.set(x, y, 14 - step, _b(f"{roof_st}[facing=north,half=bottom]"), "frame_roof")
        for z in range(8 + step, 14 - step):
            g.set(1, y, z, _pick(stone, 1, y, z, seed), "wall")
            g.set(16, y, z, _pick(stone, 16, y, z, seed), "wall")

    # Buttresses & stained-glass lancet windows
    for z in (4, 6, 15, 17, 19):
        for sx in (nave_x0, nave_x1):
            for y in range(4, 9):
                g.set(sx, y, z, _b(glass_cols[(z + y) % len(glass_cols)]), "accent")
    for z in (3, 7, 14, 18):
        for sx, out in ((nave_x0 - 1, -1), (nave_x1 + 1, 1)):
            for y in range(1, 8):
                g.set(sx, y, z, _pick(stone, sx, y, z, seed), "wall")
            g.set(sx, 8, z, _b("stone_brick_stairs[facing=" + ("east" if out < 0 else "west") + ",half=bottom]"), "wall")

    # Rear apse stained glass window + elevated altar
    for x in (cx_l - 1, cx_l, cx_r, cx_r + 1):
        for y in range(4, 9):
            g.set(x, y, cz_nave0, _b(glass_cols[x % len(glass_cols)]), "accent")
    g.set(cx_l, 10, cz_nave0, _b("yellow_stained_glass_pane"), "accent")
    g.set(cx_r, 10, cz_nave0, _b("yellow_stained_glass_pane"), "accent")
    for x in range(cx_l - 3, cx_r + 4):
        for z in range(cz_nave0 + 1, cz_nave0 + 5):
            g.set(x, 1, z, _b("smooth_quartz" if (x + z) % 2 == 0 else "calcite"), "wall")
            g.set(x, 2, z, AIR)
    for x in (cx_l - 1, cx_l, cx_r, cx_r + 1):
        g.set(x, 2, cz_nave0 + 2, _b("quartz_block"), "accent")
    g.set(cx_l, 3, cz_nave0 + 2, _b("gold_block"), "accent")
    g.set(cx_r, 3, cz_nave0 + 2, _b("gold_block"), "accent")
    _candle(g, cx_l - 1, 3, cz_nave0 + 2, color="white", candles=3, lit=True)
    _candle(g, cx_r + 1, 3, cz_nave0 + 2, color="white", candles=3, lit=True)
    _lantern(g, cx_l - 2, 2, cz_nave0 + 2, hanging=False)
    _lantern(g, cx_r + 2, 2, cz_nave0 + 2, hanging=False)
    g.set(cx_l, 2, cz_nave0 + 4, _b("lectern[facing=south]"), "accent")
    _urn_tree(g, nave_x0 + 1, 2, cz_nave0 + 1, "flowering_azalea_leaves")
    _urn_tree(g, nave_x1 - 1, 2, cz_nave0 + 1, "flowering_azalea_leaves")
    _pot(g, cx_l - 2, 2, cz_nave0 + 4, "potted_allium")
    _pot(g, cx_r + 2, 2, cz_nave0 + 4, "potted_cornflower")
    _banner(g, nave_x0 + 1, 6, cz_nave0 + 1, color="red", wall=True, facing="south")
    _banner(g, nave_x1 - 1, 6, cz_nave0 + 1, color="red", wall=True, facing="south")

    # Pews along nave with candle end-posts
    for z in (10, 12, 14, 16, 18):
        for x in (nave_x0 + 1, nave_x0 + 2, nave_x0 + 3, nave_x1 - 3, nave_x1 - 2, nave_x1 - 1):
            g.set(x, 2, z, _b("spruce_stairs[facing=south,half=bottom]"), "accent")
        _candle(g, nave_x0 + 1, 3, z, color="white", candles=2, lit=True)
        _candle(g, nave_x1 - 1, 3, z, color="white", candles=2, lit=True)
    # Choir/Transept bookshelves & floral urns
    for tz in (9, 10, 11, 12):
        g.set(2, 2, tz, _b("bookshelf"), "accent")
        g.set(2, 3, tz, _b("chiseled_bookshelf"), "accent")
        g.set(15, 2, tz, _b("bookshelf"), "accent")
        g.set(15, 3, tz, _b("chiseled_bookshelf"), "accent")
    _urn_tree(g, 2, 2, 12, "spruce_leaves")
    _urn_tree(g, 15, 2, 12, "spruce_leaves")

    # Pipe organ flanking bell-tower arch inside south end (iron_bars connected to solid wood frame)
    for ox in (nave_x0 + 1, nave_x1 - 1):
        g.set(ox, 2, cz_nave1 - 1, _b("note_block"), "accent")
        g.set(ox, 3, cz_nave1 - 1, _b("spruce_planks"), "frame_roof")
        g.set(ox, 4, cz_nave1 - 1, _b("iron_bars"), "accent")
        g.set(ox, 5, cz_nave1 - 1, _b("iron_bars"), "accent")
        g.set(ox, 6, cz_nave1 - 1, _b("gold_block"), "accent")

    # Timber ceiling cross-beams & hanging chandeliers
    for z in (6, 11, 16):
        for bx in range(nave_x0 + 1, nave_x1):
            g.set(bx, 10, z, _b("dark_oak_log[axis=x]"), "frame_roof")
        for y in range(8, 10):
            g.set(cx_l, y, z, _b("chain[axis=y]"), "frame_roof")
            g.set(cx_r, y, z, _b("chain[axis=y]"), "frame_roof")
        _lantern(g, cx_l, 7, z, hanging=True)
        _lantern(g, cx_r, 7, z, hanging=True)

    # Tall Western Bell Tower centered on front (x=5..12, z=19..25)
    tx0, tx1, tz0, tz1 = 5, 12, 19, 25
    for y in range(0, 22):
        for x in range(tx0, tx1 + 1):
            for z in range(tz0, tz1 + 1):
                ex = x in (tx0, tx1)
                ez = z in (tz0, tz1)
                if y == 0:
                    g.set(x, y, z, _pick(base, x, y, z, seed), "wall")
                elif ex or ez:
                    is_belfry = (16 <= y <= 19) and ((x in (cx_l, cx_r)) if ez else (21 <= z <= 23))
                    if is_belfry:
                        continue
                    g.set(x, y, z, _pick(base if y <= 2 else stone, x, y, z, seed), "wall")
                elif y == 1:
                    g.set(x, y, z, _b("polished_andesite"), "wall")
                elif y == 2 and x in (cx_l, cx_r):
                    g.set(x, y, z, _b("red_carpet"), "accent")
                else:
                    g.set(x, y, z, AIR)
    # Clear archway from bell tower into nave
    for x in (cx_l, cx_r):
        for y in range(2, 6):
            g.set(x, y, 20, AIR)
    # Grand symmetric front DOUBLE door flanked tightly by solid deepslate jambs & lintel
    for jx in (cx_l - 1, cx_r + 1):
        for jy in (2, 3, 4):
            g.set(jx, jy, tz1, _b("deepslate_bricks"), "frame_roof")
    for lx in (cx_l, cx_r):
        g.set(lx, 4, tz1, _b("deepslate_bricks"), "frame_roof")
    _clear(g, cx_l, 2, tz1, cx_r, 3, tz1 + 1)
    _double_door(g, cx_l, 2, tz1, kind="dark_oak_door", facing="south")
    _lantern(g, cx_l - 1, 4, tz1 + 1, hanging=False)
    _lantern(g, cx_r + 1, 4, tz1 + 1, hanging=False)

    # Bell hanging inside belfry
    for x in (cx_l, cx_r):
        g.set(x, 20, 22, _b("spruce_log[axis=x]"), "frame_roof")
    g.set(cx_l, 19, 22, _b("chain[axis=y]"), "frame_roof")
    g.set(cx_l, 18, 22, _b("bell[attachment=ceiling,facing=south]"), "accent")
    g.set_block_entity(cx_l, 18, 22, "minecraft:bell", {})

    # Tower spire
    for layer in range(8):
        rad = max(0, 4 - (layer // 2))
        y = 22 + layer
        for dx in range(-rad, rad + 1):
            for dz in range(-rad, rad + 1):
                if abs(dx) == rad or abs(dz) == rad or rad == 0:
                    g.set(cx_l + dx + (1 if dx > 0 else 0), y, 22 + dz, _b(roof_mat), "frame_roof")
                    if dx == 0:
                        g.set(cx_r, y, 22 + dz, _b(roof_mat), "frame_roof")
    # Cross finial
    for dy in range(30, 34):
        g.set(cx_l, dy, 22, _b("gold_block"), "accent")
    g.set(cx_l - 1, 32, 22, _b("gold_block"), "accent")
    g.set(cx_l + 1, 32, 22, _b("gold_block"), "accent")

    church_rooms = [
        {"id": "cathedral_nave", "role": "nave", "origin": [nave_x0, 1, cz_nave0], "size": [nave_x1 - nave_x0 + 1, 10, cz_nave1 - cz_nave0 + 1]},
    ]
    meta = _meta("church", g, "Medieval Church", seed, style, variant, door_local=(cx_l, tz1),
                 foundation_palette=["cobbled_deepslate", "deepslate_bricks", "stone_bricks"], rooms=church_rooms)
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 9. Manor (via mc_architect.ArchitectCompiler / grand_manor)
# ---------------------------------------------------------------------------

def _build_manor(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    pal_id = variant if variant in sa.SUB_PALETTES else "dark_oak_deepslate"
    bp, door_local = sa._build_compound_blueprint(
        b_id="catalog_manor",
        role="noble",
        shape="L_shape",
        roof_type="gable",
        palette_id=pal_id,
        seed=seed,
        scale="grand",
        story_count=2,
        attach_garden_bed=True,
        archetype="grand_manor",
    )
    compiler = ArchitectCompiler(bp)
    raw = compiler.compile()
    norm_raw, (mx0, _, mz0) = raw.normalized()
    _, _, _, rw, _, rl = norm_raw.bounds()
    dlx, dlz = door_local[0] - mx0, door_local[1] - mz0

    # Place inside a neat walled garden court (margin 3 around, 5 in front)
    pad = 3
    front_pad = 5
    g = VoxelGrid()
    tw = rw + 1 + pad * 2
    tl = rl + 1 + pad + front_pad
    for x in range(tw):
        for z in range(tl):
            is_border = x in (0, tw - 1) or z in (0, tl - 1)
            is_path = abs(x - (dlx + pad)) <= 1 and z >= dlz + pad
            if is_path:
                g.set(x, 0, z, _pick(["cobblestone", "stone_bricks", "andesite"], x, 0, z, seed), "wall")
            else:
                g.set(x, 0, z, _pick(["grass_block", "moss_block", "grass_block"], x, 0, z, seed), "wall")
            if is_border and not is_path:
                g.set(x, 1, z, _b("deepslate_brick_wall"), "frame_roof")
                if (x in (0, tw - 1) and z in (0, tl - 1)) or abs(x - (dlx + pad)) == 2 and z == tl - 1:
                    g.set(x, 1, z, _b("deepslate_bricks"), "frame_roof")
                    g.set(x, 2, z, _b("deepslate_tile_slab[type=bottom]"), "frame_roof")
                    _lantern(g, x, 3, z, hanging=False)

    _merge_grid(g, norm_raw, pad, 1, pad)
    # Replace lone chimney iron_bars seated on campfire between stairs with solid stone wall flue
    for (bx, by, bz), blk in list(g.blocks.items()):
        if blk.short_name == "iron_bars" and g.get(bx, by - 1, bz).short_name in ("campfire", "soul_campfire"):
            g.set(bx, by, bz, _b("deepslate_brick_wall"), "frame_roof")

    # Small courtyard hedges & fountain off to side of entry path
    fx = (dlx + pad + 5) if (dlx + pad + 5) < tw - 3 else max(3, dlx + pad - 5)
    fz = tl - 4
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            if dx == 0 and dz == 0:
                g.set(fx, 1, fz, _b("water"), "accent")
            else:
                g.set(fx + dx, 1, fz + dz, _b("stone_brick_slab[type=bottom]"), "wall")
    g.set(fx, 2, fz, _b("andesite_wall"), "frame_roof")
    _lantern(g, fx, 3, fz, hanging=False)

    manor_rooms: List[Dict[str, Any]] = []
    for vid, v in compiler.volumes.items():
        vox_o = v["origin"]
        manor_rooms.append({
            "id": vid,
            "role": v.get("role", "room"),
            "origin": [vox_o[0] - mx0 + pad, vox_o[1] + 1, vox_o[2] - mz0 + pad],
            "size": list(v["size"]),
        })
    meta = _meta("manor", g, "Grand Manor", seed, style, variant, door_local=(dlx + pad, tl - 1),
                 foundation_palette=["cobbled_deepslate", "deepslate_bricks", "tuff"], rooms=manor_rooms)
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 10. Castle
# ---------------------------------------------------------------------------

def _build_castle(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    S = 38  # even width for symmetric double doors
    cx_l, cx_r = 18, 19
    wall_pal = ["stone_bricks", "cracked_stone_bricks", "mossy_stone_bricks", "andesite"]
    base_pal = ["cobbled_deepslate", "deepslate_bricks", "tuff"]

    # Ground courtyard slab
    for x in range(1, S - 1):
        for z in range(1, S - 1):
            is_road = (cx_l - 2 <= x <= cx_r + 2) and z >= 14
            if is_road:
                blk = _pick(["cobblestone", "stone_bricks", "andesite"], x, 0, z, seed)
            else:
                blk = _pick(["grass_block", "coarse_dirt", "cobblestone", "grass_block"], x, 0, z, seed)
            g.set(x, 0, z, blk, "wall")

    # Outer curtain walls (x/z at 3..S-4, 2 blocks thick, height 9)
    w0, w1 = 3, S - 4  # 3..34
    wh = 9
    for i in range(w0, w1 + 1):
        for y in range(1, wh + 1):
            pal = base_pal if y <= 2 else wall_pal
            for off in (0, 1):
                g.set(i, y, w0 + off, _pick(pal, i, y, w0 + off, seed), "wall")
                if not ((cx_l - 1 <= i <= cx_r + 1) and y <= 5):
                    g.set(i, y, w1 - off, _pick(pal, i, y, w1 - off, seed), "wall")
                g.set(w0 + off, y, i, _pick(pal, w0 + off, y, i, seed), "wall")
                g.set(w1 - off, y, i, _pick(pal, w1 - off, y, i, seed), "wall")
        if i % 2 == 0:
            g.set(i, wh + 1, w0, _b("stone_bricks"), "frame_roof")
            g.set(i, wh + 1, w1, _b("stone_bricks"), "frame_roof")
            g.set(w0, wh + 1, i, _b("stone_bricks"), "frame_roof")
            g.set(w1, wh + 1, i, _b("stone_bricks"), "frame_roof")

    # 4 corner bastion towers with conical deepslate roofs
    def corner_tower(tx: int, tz: int, th: int = 15, rad: int = 3) -> None:
        for y in range(0, th + 1):
            pal = base_pal if y <= 3 else wall_pal
            for dx in range(-rad, rad + 1):
                for dz in range(-rad, rad + 1):
                    if abs(dx) == rad and abs(dz) == rad:
                        continue
                    is_edge = abs(dx) == rad or abs(dz) == rad or (abs(dx) == rad - 1 and abs(dz) == rad - 1)
                    if y == 0 or y == th or is_edge:
                        g.set(tx + dx, y, tz + dz, _pick(pal, tx + dx, y, tz + dz, seed), "wall")
                    else:
                        g.set(tx + dx, y, tz + dz, AIR)
        pr = rad + 1
        for dx in range(-pr, pr + 1):
            for dz in range(-pr, pr + 1):
                if abs(dx) == pr and abs(dz) == pr:
                    continue
                if abs(dx) == pr or abs(dz) == pr:
                    g.set(tx + dx, th, tz + dz, _b("deepslate_tiles"), "frame_roof")
                    if (dx + dz) % 2 == 0:
                        g.set(tx + dx, th + 1, tz + dz, _b("deepslate_bricks"), "frame_roof")
        for layer in range(rad + 2):
            rr = rad - layer + 1 if layer <= rad else 0
            y = th + 1 + layer
            for dx in range(-rr, rr + 1):
                for dz in range(-rr, rr + 1):
                    if abs(dx) + abs(dz) <= rr * 2 - 1 or rr == 0:
                        if abs(dx) == rr or abs(dz) == rr or rr == 0:
                            g.set(tx + dx, y, tz + dz, _b("deepslate_tiles"), "frame_roof")
        g.set(tx, th + rad + 3, tz, _b("spruce_fence"), "frame_roof")
        _banner(g, tx, th + rad + 4, tz, color="red", wall=False, facing="south")
        _lantern(g, tx, th - 1, tz + rad + 1, hanging=True)

    for tx, tz in ((w0, w0), (w1, w0), (w0, w1), (w1, w1)):
        corner_tower(tx, tz)

    # Gatehouse Barbican flanking front gate (+Z)
    for gx in (cx_l - 3, cx_r + 3):
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 2):
                for y in range(0, 14):
                    if y in (0, 13) or abs(dx) == 1 or dz in (-1, 2):
                        g.set(gx + dx, y, w1 + dz, _pick(base_pal if y <= 3 else wall_pal, gx + dx, y, w1 + dz, seed), "wall")
                    else:
                        g.set(gx + dx, y, w1 + dz, AIR)
        _banner(g, gx, 9, w1 + 3, color="red", wall=True, facing="south")
        _lantern(g, gx, 6, w1 + 3, hanging=True)
    # Symmetric 4-wide portcullis arch
    for px in range(cx_l - 1, cx_r + 2):
        g.set(px, 5, w1, _b("iron_bars"), "accent")
        g.set(px, 6, w1, _b("deepslate_bricks"), "frame_roof")
        for y in range(7, 12):
            g.set(px, y, w1, _pick(wall_pal, px, y, w1, seed), "wall")
        if px % 2 == 0:
            g.set(px, 12, w1, _b("stone_bricks"), "frame_roof")

    # Central Keep (Donjon) x=11..26 (even width 16), z=9..21, height 22
    kx0, kx1, kz0, kz1, kh = 11, 26, 9, 21, 22
    for y in range(0, kh + 1):
        pal = base_pal if y <= 4 else wall_pal
        for x in range(kx0, kx1 + 1):
            for z in range(kz0, kz1 + 1):
                ex = x in (kx0, kx1)
                ez = z in (kz0, kz1)
                corner = ex and ez
                if corner:
                    g.set(x, y, z, _b("deepslate_bricks"), "frame_roof")
                    if x == kx0:
                        g.set(x - 1, y, z, _b("cobbled_deepslate"), "frame_roof")
                    if x == kx1:
                        g.set(x + 1, y, z, _b("cobbled_deepslate"), "frame_roof")
                elif ex or ez or y in (0, 1, 8, 15, kh):
                    g.set(x, y, z, _pick(pal, x, y, z, seed), "wall")
                else:
                    g.set(x, y, z, AIR)
    # Keep battlements & spires
    for x in range(kx0 - 1, kx1 + 2):
        for z in range(kz0 - 1, kz1 + 2):
            if x in (kx0 - 1, kx1 + 1) or z in (kz0 - 1, kz1 + 1):
                g.set(x, kh, z, _b("deepslate_tiles"), "frame_roof")
                if (x + z) % 2 == 0:
                    g.set(x, kh + 1, z, _b("deepslate_bricks"), "frame_roof")
    for sx, sz in ((kx0, kz0), (kx1, kz0), (kx0, kz1), (kx1, kz1)):
        for y in range(kh + 1, kh + 5):
            g.set(sx, y, sz, _b("deepslate_tiles"), "frame_roof")
        g.set(sx, kh + 5, sz, _b("spruce_fence"), "frame_roof")
        _banner(g, sx, kh + 6, sz, color="red", wall=False, facing="south")

    # Keep entrance: symmetric 2-wide DOUBLE door flanked tightly by solid deepslate jambs & lintel
    for jx in (cx_l - 1, cx_r + 1):
        for jy in (2, 3, 4):
            g.set(jx, jy, kz1, _b("deepslate_bricks"), "frame_roof")
    for lx in (cx_l, cx_r):
        g.set(lx, 4, kz1, _b("deepslate_bricks"), "frame_roof")
    _clear(g, cx_l, 2, kz1, cx_r, 3, kz1)
    _double_door(g, cx_l, 2, kz1, kind="dark_oak_door", facing="south")
    for sx in range(cx_l - 1, cx_r + 2):
        g.set(sx, 1, kz1 + 1, _b("stone_brick_stairs[facing=north,half=bottom]"), "wall")
    _lantern(g, cx_l - 2, 4, kz1 + 1, hanging=False)
    _lantern(g, cx_r + 2, 4, kz1 + 1, hanging=False)

    # Keep windows (solid jambs on both sides)
    for wy in (5, 11, 18):
        for wx in (kx0 + 3, kx1 - 3):
            g.set(wx, wy, kz1, _b("yellow_stained_glass_pane"), "accent")
            g.set(wx, wy + 1, kz1, _b("yellow_stained_glass_pane"), "accent")
        for wx in (kx0 + 3, cx_l, cx_r, kx1 - 3):
            g.set(wx, wy, kz0, _b("yellow_stained_glass_pane"), "accent")
            g.set(wx, wy + 1, kz0, _b("yellow_stained_glass_pane"), "accent")
        for wz in (kz0 + 3, kz0 + 6, kz0 + 9):
            g.set(kx0, wy, wz, _b("yellow_stained_glass_pane"), "accent")
            g.set(kx1, wy, wz, _b("yellow_stained_glass_pane"), "accent")

    # Interior Floor 1 (y=1 floor, y=2..7 walk): Great Feast Hall
    for x in range(kx0 + 1, kx1):
        for z in range(kz0 + 1, kz1):
            g.set(x, 1, z, _b("stone_bricks" if (x + z) % 2 == 0 else "spruce_planks"), "wall")
    for z in range(kz0 + 2, kz1):
        for x in (cx_l - 1, cx_l, cx_r, cx_r + 1):
            g.set(x, 2, z, _b("red_carpet" if x in (cx_l, cx_r) else "yellow_carpet"), "accent")
    for x in range(kx0 + 2, kx1 - 1):
        for z in (kz0 + 4, kz0 + 8):
            if g.get(x, 2, z).short_name == "air":
                g.set(x, 2, z, _b("brown_carpet"), "accent")
    # Raised Lord's throne dais + rich north wall shelving & banners
    _fill(g, cx_l - 2, 2, kz0 + 1, cx_r + 2, 2, kz0 + 2, _b("polished_deepslate"), "wall")
    g.set(cx_l, 3, kz0 + 1, _b("dark_oak_stairs[facing=south,half=bottom]"), "accent")
    g.set(cx_r, 3, kz0 + 1, _b("dark_oak_stairs[facing=south,half=bottom]"), "accent")
    _banner(g, cx_l - 2, 5, kz0 + 1, color="red", wall=True, facing="south")
    _banner(g, cx_r + 2, 5, kz0 + 1, color="red", wall=True, facing="south")
    _candle(g, cx_l - 1, 3, kz0 + 2, color="white", candles=3, lit=True)
    _candle(g, cx_r + 1, 3, kz0 + 2, color="white", candles=3, lit=True)
    for nx in (kx0 + 3, kx0 + 4, kx1 - 3, kx1 - 2, kx1 - 1):
        g.set(nx, 2, kz0 + 1, _b("bookshelf" if nx % 2 == 0 else "barrel[facing=up,open=false]"), "accent")
        g.set(nx, 3, kz0 + 1, _b("chiseled_bookshelf" if nx % 2 == 1 else "bookshelf"), "accent")
    _banner(g, kx0 + 3, 5, kz0 + 1, color="red", wall=True, facing="south")
    _banner(g, kx1 - 2, 5, kz0 + 1, color="red", wall=True, facing="south")
    # South interior wall flanking double doors
    for sx in (kx0 + 2, kx0 + 3, kx0 + 4, kx1 - 4, kx1 - 3, kx1 - 2):
        _barrel(g, sx, 2, kz1 - 1, facing="up")
        _banner(g, sx, 4, kz1 - 1, color="red", wall=True, facing="north")
    # Long banquet tables with benches, cake & candles
    for z in range(kz0 + 5, kz0 + 10):
        g.set(cx_l - 3, 2, z, _b("spruce_slab[type=top]"), "accent")
        g.set(cx_r + 3, 2, z, _b("spruce_slab[type=top]"), "accent")
        g.set(cx_l - 4, 2, z, _b("spruce_stairs[facing=east,half=bottom]"), "accent")
        g.set(cx_r + 4, 2, z, _b("spruce_stairs[facing=west,half=bottom]"), "accent")
    g.set(cx_l - 3, 3, kz0 + 7, _b("cake"), "accent")
    _candle(g, cx_l - 3, 3, kz0 + 6, candles=3, lit=True)
    _candle(g, cx_r + 3, 3, kz0 + 7, candles=3, lit=True)
    _lantern(g, cx_r + 3, 3, kz0 + 5, hanging=False)
    # Grand stone hearth fireplace on west wall + armory corner on east wall
    for fz in (kz0 + 5, kz0 + 6, kz0 + 7):
        g.set(kx0 + 1, 2, fz, _b("brick_stairs" if fz == kz0 + 6 else "stone_bricks"), "frame_roof")
        g.set(kx0 + 1, 3, fz, _b("iron_bars" if fz == kz0 + 6 else "stone_bricks"), "frame_roof")
        g.set(kx0 + 1, 4, fz, _b("stone_bricks"), "frame_roof")
    g.set(kx0 + 1, 2, kz0 + 6, _b("campfire[facing=east,lit=true]"), "accent")
    for z in range(kz0 + 3, kz0 + 11, 2):
        _barrel(g, kx1 - 1, 2, z, facing="up")
    g.set(kx1 - 1, 2, kz0 + 4, _b("anvil[facing=west]"), "accent")
    g.set(kx1 - 1, 2, kz0 + 6, _b("grindstone[face=floor,facing=west]"), "accent")
    g.set(kx1 - 1, 2, kz0 + 8, _b("bookshelf"), "accent")
    g.set(kx1 - 1, 3, kz0 + 8, _b("chiseled_bookshelf"), "accent")
    _urn_tree(g, kx0 + 1, 2, kz1 - 1, "spruce_leaves")
    _urn_tree(g, kx1 - 1, 2, kz1 - 1, "spruce_leaves")
    for bz in (kz0 + 3, kz0 + 6, kz0 + 9):
        for bx in range(kx0 + 1, kx1):
            g.set(bx, 7, bz, _b("dark_oak_log[axis=x]"), "frame_roof")
    _lantern(g, cx_l, 6, kz0 + 6, hanging=True)
    _lantern(g, cx_r, 6, kz0 + 6, hanging=True)

    # Interior Floor 2 (y=8 floor, y=9..14 walk): Lord's Quarters
    for x in range(kx0 + 1, kx1):
        for z in range(kz0 + 1, kz1):
            g.set(x, 8, z, _b("spruce_planks" if (x + z) % 2 == 0 else "dark_oak_planks"), "wall")
    for x in range(cx_l - 3, cx_r + 4):
        for z in range(kz0 + 3, kz1 - 2):
            g.set(x, 9, z, _b("red_carpet"), "accent")
    # Royal canopy double bed
    _bed(g, cx_l, 9, kz0 + 3, color="red", facing="north")
    _bed(g, cx_r, 9, kz0 + 3, color="red", facing="north")
    for px in (cx_l - 1, cx_r + 1):
        for pz in (kz0 + 2, kz0 + 4):
            for py in (9, 10, 11):
                g.set(px, py, pz, _b("dark_oak_fence"), "frame_roof")
    _fill(g, cx_l - 1, 12, kz0 + 2, cx_r + 1, 12, kz0 + 4, _b("red_wool"), "accent")
    _barrel(g, cx_l - 2, 9, kz0 + 2, facing="up")
    _candle(g, cx_l - 2, 10, kz0 + 2, candles=2, lit=True)
    _barrel(g, cx_r + 2, 9, kz0 + 2, facing="up")
    _pot(g, cx_r + 2, 10, kz0 + 2, "potted_poppy")
    # Lord's study desk, library, chests, fireplace & greenery
    g.set(kx1 - 2, 9, kz0 + 6, _b("spruce_slab[type=top]"), "accent")
    g.set(kx1 - 2, 9, kz0 + 7, _b("lectern[facing=west]"), "accent")
    _candle(g, kx1 - 2, 10, kz0 + 6, candles=3, lit=True)
    g.set(kx1 - 3, 9, kz0 + 6, _b("spruce_stairs[facing=east,half=bottom]"), "accent")
    for bz in (kz0 + 4, kz0 + 5, kz0 + 8, kz0 + 9):
        g.set(kx1 - 1, 9, bz, _b("bookshelf"), "accent")
        g.set(kx1 - 1, 10, bz, _b("chiseled_bookshelf" if bz % 2 == 0 else "bookshelf"), "accent")
    _chest(g, kx0 + 2, 9, kz1 - 2, facing="north")
    _chest(g, kx0 + 3, 9, kz1 - 2, facing="north")
    g.set(kx0 + 1, 9, kz0 + 6, _b("campfire[facing=east,lit=true]"), "accent")
    g.set(kx0 + 1, 10, kz0 + 6, _b("iron_bars"), "frame_roof")
    g.set(kx0 + 1, 9, kz0 + 5, _b("stone_bricks"), "frame_roof")
    g.set(kx0 + 1, 9, kz0 + 7, _b("stone_bricks"), "frame_roof")
    g.set(kx0 + 1, 10, kz0 + 5, _b("stone_bricks"), "frame_roof")
    g.set(kx0 + 1, 10, kz0 + 7, _b("stone_bricks"), "frame_roof")
    _urn_tree(g, kx0 + 1, 9, kz1 - 1, "flowering_azalea_leaves")
    _urn_tree(g, kx1 - 1, 9, kz1 - 1, "flowering_azalea_leaves")
    _banner(g, cx_l, 12, kz0 + 1, color="red", wall=True, facing="south")
    _banner(g, cx_r, 12, kz0 + 1, color="red", wall=True, facing="south")
    for bz in (kz0 + 3, kz0 + 6, kz0 + 9):
        for bx in range(kx0 + 1, kx1):
            g.set(bx, 14, bz, _b("dark_oak_log[axis=x]"), "frame_roof")
    _lantern(g, cx_l, 13, kz0 + 7, hanging=True)
    _lantern(g, cx_r, 13, kz0 + 7, hanging=True)

    # Interior Floor 3 (y=15 floor, y=16..21 walk): War Map & Armory Chamber
    for x in range(kx0 + 1, kx1):
        for z in range(kz0 + 1, kz1):
            g.set(x, 15, z, _b("stone_bricks" if (x + z) % 2 == 0 else "deepslate_tiles"), "wall")
    for x in range(cx_l - 5, cx_r + 6):
        for z in range(kz0 + 3, kz1 - 2):
            g.set(x, 16, z, _b("red_carpet" if (abs(x - cx_l) <= 3 and kz0 + 4 <= z <= kz0 + 8) else "gray_carpet"), "accent")
    g.set(cx_l, 16, kz0 + 6, _b("cartography_table"), "accent")
    g.set(cx_r, 16, kz0 + 6, _b("spruce_slab[type=top]"), "accent")
    g.set(cx_l - 1, 16, kz0 + 6, _b("spruce_slab[type=top]"), "accent")
    g.set(cx_l, 16, kz0 + 5, _b("spruce_stairs[facing=south,half=bottom]"), "accent")
    g.set(cx_r, 16, kz0 + 7, _b("spruce_stairs[facing=north,half=bottom]"), "accent")
    _candle(g, cx_r, 17, kz0 + 6, candles=3, lit=True)
    g.set(kx0 + 1, 16, kz0 + 6, _b("anvil[facing=east]"), "accent")
    g.set(kx0 + 1, 16, kz0 + 7, _b("smithing_table"), "accent")
    g.set(kx0 + 1, 16, kz0 + 8, _b("cauldron"), "accent")
    g.set(kx1 - 1, 16, kz0 + 6, _b("grindstone[face=floor,facing=west]"), "accent")
    _chest(g, kx1 - 1, 16, kz0 + 4, facing="west")
    _barrel(g, kx1 - 1, 16, kz0 + 5, facing="up")
    g.set(kx1 - 1, 16, kz0 + 8, _b("bookshelf"), "accent")
    g.set(kx1 - 1, 17, kz0 + 8, _b("bookshelf"), "accent")
    # Armory south & north weapon/supply racks
    for sx in range(kx0 + 2, kx1 - 1):
        _barrel(g, sx, 16, kz1 - 1, facing="up")
        if sx % 2 == 0:
            g.set(sx, 17, kz1 - 1, _b("chiseled_bookshelf"), "accent")
        else:
            _banner(g, sx, 18, kz1 - 1, color="red", wall=True, facing="north")
    for nx in range(kx0 + 4, kx1 - 1, 2):
        g.set(nx, 16, kz0 + 1, _b("bookshelf"), "accent")
        _banner(g, nx, 18, kz0 + 1, color="red", wall=True, facing="south")
    _pot(g, kx0 + 1, 16, kz1 - 1, "potted_fern")
    _pot(g, kx1 - 1, 16, kz1 - 1, "potted_fern")
    for bz in (kz0 + 3, kz0 + 6, kz0 + 9):
        for bx in range(kx0 + 1, kx1):
            g.set(bx, 21, bz, _b("dark_oak_log[axis=x]"), "frame_roof")
    _lantern(g, cx_l, 20, kz0 + 6, hanging=True)
    _lantern(g, cx_r, 20, kz0 + 6, hanging=True)

    # Continuous ladder column in NW corner backed by solid stone wall
    for fy in (8, 15, kh):
        g.set(kx0 + 2, fy, kz0 + 1, AIR)
        g.set(kx0 + 2, fy, kz0 + 2, AIR)
    _ladder_col(g, kx0 + 2, 2, kh, kz0 + 1, facing="south")

    # Courtyard well, blacksmith awning, cart, archery target & lanterns
    wx, wz = 9, 26
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            g.set(wx + dx, 1, wz + dz, _b("water" if (dx == 0 and dz == 0) else "cobblestone"), "wall")
    for dx, dz in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        g.set(wx + dx, 2, wz + dz, _b("spruce_fence"), "frame_roof")
        g.set(wx + dx, 3, wz + dz, _b("spruce_fence"), "frame_roof")
    _fill(g, wx - 1, 4, wz - 1, wx + 1, 4, wz + 1, _b("spruce_slab[type=bottom]"), "frame_roof")
    # Blacksmith forge awning (east courtyard)
    for fx in (26, 29):
        for fz in (24, 27):
            for fy in (1, 2, 3):
                g.set(fx, fy, fz, _b("spruce_fence"), "frame_roof")
    _fill(g, 26, 4, 24, 29, 4, 27, _b("spruce_slab[type=bottom]"), "frame_roof")
    g.set(27, 1, 25, _b("anvil[facing=west]"), "accent")
    g.set(28, 1, 25, _b("blast_furnace[facing=south]"), "accent")
    g.set(27, 1, 26, _b("grindstone[face=floor,facing=south]"), "accent")
    g.set(28, 1, 26, _b("water_cauldron[level=3]"), "accent")
    _barrel(g, 29, 1, 25, facing="up")
    _chest(g, 29, 1, 26, facing="west")
    # Supply cart & hay bales
    _fill(g, 8, 1, 16, 10, 1, 18, _b("spruce_planks"), "frame_roof")
    g.set(8, 2, 16, _b("hay_block[axis=y]"), "accent")
    g.set(9, 2, 17, _b("barrel[facing=up,open=false]"), "accent")
    g.set_block_entity(9, 2, 17, "minecraft:barrel", {})
    g.set(7, 1, 16, _b("dark_oak_trapdoor[facing=west,half=bottom,open=true]"), "frame_roof")
    g.set(7, 1, 18, _b("dark_oak_trapdoor[facing=west,half=bottom,open=true]"), "frame_roof")
    # Archery target
    g.set(30, 1, 16, _b("spruce_fence"), "frame_roof")
    g.set(30, 2, 16, _b("target"), "accent")
    g.set(30, 1, 15, _b("hay_block[axis=y]"), "accent")
    _post_lantern(g, cx_l - 3, 1, 26, h=3)
    _post_lantern(g, cx_r + 3, 1, 26, h=3)

    castle_rooms = [
        {"id": "keep_feast_hall", "role": "dining", "origin": [kx0, 1, kz0], "size": [kx1 - kx0 + 1, 7, kz1 - kz0 + 1]},
        {"id": "keep_lord_quarters", "role": "bedroom", "origin": [kx0, 8, kz0], "size": [kx1 - kx0 + 1, 7, kz1 - kz0 + 1]},
        {"id": "keep_armory", "role": "armory", "origin": [kx0, 15, kz0], "size": [kx1 - kx0 + 1, 7, kz1 - kz0 + 1]},
    ]
    meta = _meta("castle", g, "Medieval Castle", seed, style, variant, door_local=(cx_l, w1 + 2),
                 foundation_palette=["cobbled_deepslate", "deepslate_bricks", "stone_bricks"], rooms=castle_rooms)
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 11. Palace
# ---------------------------------------------------------------------------

def _build_palace(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    W, L = 44, 31  # even width for symmetric double doors & portico bay
    cx_l, cx_r = 21, 22
    main_wall = ["smooth_quartz", "calcite", "quartz_block"]
    roof_dark = "dark_prismarine" if variant == "prismarine" else "deepslate_tiles"
    gold = _b("gold_block")
    pillar = _b("quartz_pillar[axis=y]")

    # Formal forecourt terrace (z=18..30)
    for x in range(W):
        for z in range(L):
            if z >= 18:
                is_axis = (cx_l - 2 <= x <= cx_r + 2)
                dist_axis = min(abs(x - cx_l), abs(x - cx_r))
                if is_axis:
                    blk = _b("smooth_quartz")
                elif dist_axis in (7, 8, 9, 10) and 21 <= z <= 27:
                    blk = _b("water" if 8 <= dist_axis <= 9 and 22 <= z <= 26 else "polished_andesite")
                else:
                    blk = _pick(["grass_block", "moss_block", "grass_block"], x, 0, z, seed)
                g.set(x, 0, z, blk, "wall")
                if dist_axis in (6, 12) and z in (21, 27):
                    g.set(x, 1, z, _b("quartz_pillar[axis=y]"), "frame_roof")
                    _lantern(g, x, 2, z, hanging=False)
            else:
                g.set(x, 0, z, _b("smooth_quartz"), "wall")

    # Helper: rectangular classical wing
    def palace_box(x0: int, x1: int, z0: int, z1: int, y0: int, y1: int, roof_h: int = 3) -> None:
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                for z in range(z0, z1 + 1):
                    ex = x in (x0, x1)
                    ez = z in (z0, z1)
                    if y in (y0, y1):
                        g.set(x, y, z, _b("smooth_quartz" if y == y0 else "polished_deepslate"), "wall")
                    elif ex or ez:
                        is_pilaster = (ex and ez) or (ez and (x - x0) % 4 == 0) or (ex and (z - z0) % 4 == 0)
                        if is_pilaster:
                            g.set(x, y, z, pillar, "frame_roof")
                        elif y % 5 in (2, 3, 4) and ((ez and (x - x0) % 4 == 2) or (ex and (z - z0) % 4 == 2)):
                            g.set(x, y, z, _b("light_blue_stained_glass_pane"), "accent")
                        else:
                            g.set(x, y, z, _pick(main_wall, x, y, z, seed), "wall")
                    else:
                        g.set(x, y, z, AIR)
        for x in range(x0 - 1, x1 + 2):
            for z in range(z0 - 1, z1 + 2):
                if x in (x0 - 1, x1 + 1) or z in (z0 - 1, z1 + 1):
                    g.set(x, y1, z, gold if (x + z) % 4 == 0 else _b("quartz_slab[type=top]"), "accent")
        for s in range(roof_h):
            ry = y1 + 1 + s
            for x in range(x0 + s, x1 - s + 1):
                for z in range(z0 + s, z1 - s + 1):
                    if x in (x0 + s, x1 - s) or z in (z0 + s, z1 - s) or s == roof_h - 1:
                        g.set(x, ry, z, _b(roof_dark), "frame_roof")

    # Podium raised base (y=0..2)
    _fill(g, 2, 0, 2, W - 3, 2, 17, _b("polished_deepslate"), "wall")
    # Grand front staircase (z=18..20)
    for step in range(3):
        for x in range(cx_l - 5, cx_r + 6):
            g.set(x, step, 20 - step, _b("quartz_stairs[facing=north,half=bottom]"), "frame_roof")
            for fy in range(0, step):
                g.set(x, fy, 20 - step, _b("smooth_quartz"), "wall")

    # Central Grand Pavilion (13..30, width 18) & Two Symmetrical Flanking Wings (2..13, 30..41)
    palace_box(13, 30, 3, 16, 2, 14, roof_h=2)
    palace_box(2, 13, 5, 14, 2, 11, roof_h=2)
    palace_box(30, 41, 5, 14, 2, 11, roof_h=2)

    # Clear openings between central pavilion & wings
    for wx in (13, 30):
        for z in range(8, 12):
            for y in range(3, 8):
                g.set(wx, y, z, AIR)

    # Grand Colonnade Portico (+Z, z=18) — unobstructed wide bay centered on double doors
    for px in (15, 18, 25, 28):
        for y in range(3, 12):
            g.set(px, y, 18, pillar, "frame_roof")
    _fill(g, cx_l - 7, 12, 16, cx_r + 7, 12, 19, _b("smooth_quartz"), "frame_roof")
    for step in range(4):
        for x in range(cx_l - 6 + step * 2, cx_r + 7 - step * 2):
            g.set(x, 13 + step, 18, _b("calcite") if step < 3 else gold, "accent")
    g.set(cx_l, 14, 19, gold, "accent")
    g.set(cx_r, 14, 19, gold, "accent")

    # Central Ribbed Dome & golden cupola spire
    dcx, dcz, dy0 = 21.5, 9.5, 16
    for y in range(dy0, dy0 + 10):
        t = (y - dy0) / 9.0
        rad = max(0.0, 6.4 * math.sqrt(max(0.0, 1.0 - t * t)))
        ri = int(round(rad)) + 1
        for x in range(14, 30):
            for z in range(2, 17):
                dx, dz = x - dcx, z - dcz
                d = math.hypot(dx, dz)
                if rad <= 0.8:
                    if abs(dx) <= 0.6 and abs(dz) <= 0.6:
                        g.set(x, y, z, gold, "frame_roof")
                elif abs(d - rad) <= 1.25:
                    is_rib = abs(dx) < 0.7 or abs(dz) < 0.7 or abs(abs(dx) - abs(dz)) < 0.7
                    g.set(x, y, z, gold if (is_rib and y % 2 == 0) else _b(roof_dark), "frame_roof")
    for fx in (cx_l, cx_r):
        g.set(fx, dy0 + 10, 9, gold, "accent")
    g.set(cx_l, dy0 + 11, 9, gold, "accent")
    _lantern(g, cx_l, dy0 + 12, 9, hanging=False)

    # Walkable Opulent Throne Room interior (x=14..29, z=4..15, y=2 floor, y=3..13 walk)
    for x in range(14, 30):
        for z in range(4, 16):
            g.set(x, 2, z, _b("smooth_quartz" if (x + z) % 2 == 0 else "polished_deepslate"), "wall")
    for z in range(5, 16):
        g.set(cx_l - 1, 3, z, _b("yellow_carpet"), "accent")
        g.set(cx_l, 3, z, _b("red_carpet"), "accent")
        g.set(cx_r, 3, z, _b("red_carpet"), "accent")
        g.set(cx_r + 1, 3, z, _b("yellow_carpet"), "accent")

    # Grand symmetric 2-wide DOUBLE portal doors flanked tightly by quartz_pillar jambs & lintel
    for jx in (cx_l - 1, cx_r + 1):
        for jy in (3, 4, 5, 6):
            g.set(jx, jy, 16, pillar, "frame_roof")
    for lx in (cx_l, cx_r):
        g.set(lx, 5, 16, _b("smooth_quartz"), "frame_roof")
        g.set(lx, 6, 16, _b("smooth_quartz"), "frame_roof")
    _clear(g, cx_l, 3, 16, cx_r, 4, 16)
    _double_door(g, cx_l, 3, 16, kind="dark_oak_door", facing="south")
    _lantern(g, cx_l - 2, 5, 17, hanging=False)
    _lantern(g, cx_r + 2, 5, 17, hanging=False)

    # Colonnade, potted royal plants, side benches & multi-tier chandelier
    for z in (7, 11, 14):
        for px in (17, 26):
            for y in range(3, 13):
                g.set(px, y, z, pillar, "frame_roof")
            _urn_tree(g, px + (1 if px < 21 else -1), 3, z, "flowering_azalea_leaves")
    # Grand central chandelier
    for y in (10, 11, 12, 13):
        g.set(cx_l, y, 10, _b("chain[axis=y]"), "frame_roof")
        g.set(cx_r, y, 10, _b("chain[axis=y]"), "frame_roof")
    for dx, dz in ((-1, 0), (2, 0), (0, -1), (1, -1), (0, 1), (1, 1)):
        g.set(cx_l + dx, 9, 10 + dz, _b("quartz_slab[type=top]"), "frame_roof")
        _lantern(g, cx_l + dx, 8, 10 + dz, hanging=True)
    _candle(g, cx_l, 10, 10, color="white", candles=3, lit=True)
    # Coffered ceiling beams (quartz_slab[type=top] ribs for recessed depth!)
    for bz in (6, 9, 12, 14):
        for bx in range(14, 30):
            g.set(bx, 13, bz, _b("quartz_slab[type=top]"), "frame_roof")
    # Perimeter benches, display shelves, banners & side gallery rugs
    for x in (15, 16, 17, 18, 25, 26, 27, 28):
        for z in (6, 9, 12, 14):
            if g.get(x, 3, z).short_name == "air":
                g.set(x, 3, z, _b("yellow_carpet" if (x + z) % 2 == 0 else "white_carpet"), "accent")
    for z in (6, 7, 12, 13):
        g.set(14, 3, z, _b("quartz_stairs[facing=west,half=bottom]"), "accent")
        g.set(29, 3, z, _b("quartz_stairs[facing=east,half=bottom]"), "accent")
        _banner(g, 14, 6, z, color="red", wall=True, facing="east")
        _banner(g, 29, 6, z, color="red", wall=True, facing="west")
    for wz in (8, 9, 10, 11):
        g.set(14, 3, wz, _b("yellow_carpet"), "accent")
        g.set(29, 3, wz, _b("yellow_carpet"), "accent")
    g.set(15, 3, 4, _b("chiseled_bookshelf"), "accent")
    g.set(28, 3, 4, _b("chiseled_bookshelf"), "accent")
    _pot(g, 15, 3, 15, "potted_cornflower")
    _pot(g, 28, 3, 15, "potted_poppy")
    # Raised golden royal throne dais
    _fill(g, cx_l - 3, 3, 4, cx_r + 3, 3, 6, _b("smooth_quartz"), "wall")
    g.set(cx_l, 4, 5, gold, "accent")
    g.set(cx_r, 4, 5, gold, "accent")
    g.set(cx_l, 5, 4, gold, "accent")
    g.set(cx_r, 5, 4, gold, "accent")
    _candle(g, cx_l - 2, 4, 5, color="white", candles=3, lit=True)
    _candle(g, cx_r + 2, 4, 5, color="white", candles=3, lit=True)
    _banner(g, cx_l - 2, 6, 4, color="red", wall=True, facing="south")
    _banner(g, cx_r + 2, 6, 4, color="red", wall=True, facing="south")
    _banner(g, cx_l - 1, 6, 4, color="yellow", wall=True, facing="south")
    _banner(g, cx_r + 1, 6, 4, color="yellow", wall=True, facing="south")

    # Left Wing (x=2..13, z=5..14, y=2..10): Royal Library & Gallery
    for x in range(3, 13):
        for z in range(6, 14):
            g.set(x, 2, z, _b("spruce_planks" if (x + z) % 2 == 0 else "dark_oak_planks"), "wall")
    for x in range(4, 12):
        for z in range(8, 12):
            g.set(x, 3, z, _b("blue_carpet" if (x + z) % 2 == 0 else "red_carpet"), "accent")
    for x in range(3, 12):
        g.set(x, 3, 6, _b("bookshelf"), "accent")
        g.set(x, 4, 6, _b("chiseled_bookshelf" if x % 2 == 0 else "bookshelf"), "accent")
        g.set(x, 5, 6, _b("bookshelf"), "accent")
    for z in range(7, 13):
        g.set(3, 3, z, _b("bookshelf"), "accent")
        g.set(3, 4, z, _b("bookshelf"), "accent")
    g.set(7, 3, 9, _b("dark_oak_slab[type=top]"), "accent")
    g.set(8, 3, 9, _b("dark_oak_slab[type=top]"), "accent")
    g.set(7, 3, 10, _b("dark_oak_stairs[facing=north,half=bottom]"), "accent")
    g.set(8, 3, 10, _b("lectern[facing=south]"), "accent")
    _candle(g, 7, 4, 9, color="white", candles=3, lit=True)
    _lantern(g, 8, 4, 9, hanging=False)
    _pot(g, 4, 3, 13, "potted_fern")
    _pot(g, 11, 3, 13, "potted_cornflower")
    _banner(g, 6, 7, 6, color="blue", wall=True, facing="south")
    for bx in range(3, 13):
        g.set(bx, 10, 8, _b("dark_oak_log[axis=x]"), "frame_roof")
        g.set(bx, 10, 11, _b("dark_oak_log[axis=x]"), "frame_roof")
    _lantern(g, 8, 9, 9, hanging=True)

    # Right Wing (x=30..41, z=5..14, y=2..10): Royal Banquet Hall
    for x in range(31, 41):
        for z in range(6, 14):
            g.set(x, 2, z, _b("smooth_quartz" if (x + z) % 2 == 0 else "calcite"), "wall")
    for x in range(32, 40):
        for z in range(8, 12):
            g.set(x, 3, z, _b("red_carpet"), "accent")
    for x in range(33, 39):
        g.set(x, 3, 9, _b("dark_oak_slab[type=top]"), "accent")
        g.set(x, 3, 10, _b("dark_oak_slab[type=top]"), "accent")
        g.set(x, 3, 8, _b("dark_oak_stairs[facing=south,half=bottom]"), "accent")
        g.set(x, 3, 11, _b("dark_oak_stairs[facing=north,half=bottom]"), "accent")
    g.set(35, 4, 9, _b("cake"), "accent")
    _candle(g, 34, 4, 10, color="white", candles=3, lit=True)
    _candle(g, 37, 4, 9, color="white", candles=3, lit=True)
    _lantern(g, 36, 4, 10, hanging=False)
    for x in (32, 34, 36, 38):
        _barrel(g, x, 3, 6, facing="up")
    _chest(g, 40, 3, 7, facing="west")
    g.set(40, 3, 8, _b("chiseled_bookshelf"), "accent")
    _urn_tree(g, 40, 3, 13, "flowering_azalea_leaves")
    _pot(g, 32, 3, 13, "potted_poppy")
    _banner(g, 36, 7, 6, color="red", wall=True, facing="south")
    for z in (7, 12):
        _barrel(g, 31, 3, z, facing="up")
        _pot(g, 31, 4, z, "potted_fern" if z == 7 else "potted_poppy")
        _banner(g, 31, 6, z, color="red", wall=True, facing="east")
    for z in (8, 9, 10, 11):
        g.set(31, 3, z, _b("yellow_carpet"), "accent")
    for bx in range(31, 41):
        g.set(bx, 10, 8, _b("quartz_slab[type=top]"), "frame_roof")
        g.set(bx, 10, 11, _b("quartz_slab[type=top]"), "frame_roof")
    _lantern(g, 36, 9, 9, hanging=True)

    # Small side hedges
    for x in (4, 5, 6, 37, 38, 39):
        g.set(x, 1, 22, _b("azalea_leaves[persistent=true]"), "accent")
        g.set(x, 1, 26, _b("azalea_leaves[persistent=true]"), "accent")

    palace_rooms = [
        {"id": "throne_hall", "role": "throne_hall", "origin": [13, 2, 3], "size": [18, 12, 14]},
        {"id": "royal_library", "role": "library", "origin": [2, 2, 5], "size": [12, 9, 10]},
        {"id": "royal_banquet", "role": "dining", "origin": [30, 2, 5], "size": [12, 9, 10]},
    ]
    meta = _meta("palace", g, "Grand Palace", seed, style, variant, door_local=(cx_l, 20),
                 foundation_palette=["polished_deepslate", "smooth_quartz", "andesite"], rooms=palace_rooms)
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 12. Citadel
# ---------------------------------------------------------------------------

def _build_citadel(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    S = 35
    cx = cz = S // 2
    dark = ["cobbled_deepslate", "deepslate_bricks", "polished_blackstone_bricks", "cracked_polished_blackstone_bricks"]
    trim = ["polished_basalt", "blackstone", "deepslate_tiles"]
    glow = _b("shroomlight" if variant == "amber" else "sea_lantern")
    lnt = "lantern" if variant == "amber" else "soul_lantern"

    # Tier 0: Battered Fortress Podium (3..31, y=0..9)
    def tier_shell(x0: int, x1: int, z0: int, z1: int, y0: int, y1: int, hollow: bool = True) -> None:
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                for z in range(z0, z1 + 1):
                    ex = x in (x0, x1)
                    ez = z in (z0, z1)
                    if not hollow or ex or ez or y in (y0, y1):
                        if ex and ez:
                            g.set(x, y, z, _pick(trim, x, y, z, seed), "frame_roof")
                        else:
                            g.set(x, y, z, _pick(dark, x, y, z, seed), "wall")
                    else:
                        g.set(x, y, z, AIR)
        # Crenellations around tier crown
        for x in range(x0 - 1, x1 + 2):
            for z in range(z0 - 1, z1 + 2):
                if x in (x0 - 1, x1 + 1) or z in (z0 - 1, z1 + 1):
                    g.set(x, y1, z, _b("deepslate_tiles"), "frame_roof")
                    if (x + z) % 2 == 0:
                        g.set(x, y1 + 1, z, _b("blackstone"), "frame_roof")

    tier_shell(3, S - 4, 3, S - 4, 0, 9)
    # Heavy diagonal-free stepped buttresses on every face
    for offset in (7, 13, 21, 27):
        for bstep in range(3):
            bh = 8 - bstep * 2
            for y in range(0, bh):
                g.set(offset, y, 2 - bstep, _pick(trim, offset, y, 2, seed), "frame_roof")
                g.set(offset, y, S - 3 + bstep, _pick(trim, offset, y, S - 3, seed), "frame_roof")
                g.set(2 - bstep, y, offset, _pick(trim, 2, y, offset, seed), "frame_roof")
                g.set(S - 3 + bstep, y, offset, _pick(trim, S - 3, y, offset, seed), "frame_roof")

    # Tier 1: Mid Keep (8..26, y=10..21)
    tier_shell(8, S - 9, 8, S - 9, 10, 21)
    # Tier 2: Upper Sanctum Crown (12..22, y=22..31)
    tier_shell(12, S - 13, 12, S - 13, 22, 31)

    # Tall glowing vertical slit windows on Tier 1 & 2
    for wy_base, lo, hi in ((12, 8, S - 9), (24, 12, S - 13)):
        for off in (-3, 0, 3):
            for dy in range(6):
                g.set(cx + off, wy_base + dy, hi, glow if dy == 3 else _b("black_stained_glass_pane"), "accent")
                g.set(cx + off, wy_base + dy, lo, glow if dy == 3 else _b("black_stained_glass_pane"), "accent")
                g.set(lo, wy_base + dy, cz + off, glow if dy == 3 else _b("black_stained_glass_pane"), "accent")
                g.set(hi, wy_base + dy, cz + off, glow if dy == 3 else _b("black_stained_glass_pane"), "accent")

    # 4 corner spires rising sharply above Tier 1
    def spire(sx: int, sz: int, y0: int, h: int, base_rad: int = 2) -> None:
        for y in range(y0, y0 + h):
            prog = (y - y0) / max(1, h - 1)
            r = max(0, int(round(base_rad * (1.0 - prog))))
            for dx in range(-r, r + 1):
                for dz in range(-r, r + 1):
                    if abs(dx) == r or abs(dz) == r or r == 0:
                        g.set(sx + dx, y, sz + dz, _pick(trim, sx + dx, y, sz + dz, seed), "frame_roof")
        g.set(sx, y0 + h, sz, _b("polished_blackstone_wall"), "accent")
        g.set(sx, y0 + h + 1, sz, _b(f"{lnt}[hanging=false]"), "accent")

    for sx, sz in ((4, 4), (S - 5, 4), (4, S - 5), (S - 5, S - 5)):
        spire(sx, sz, 10, 12, base_rad=2)
    for sx, sz in ((12, 12), (S - 13, 12), (12, S - 13), (S - 13, S - 13)):
        spire(sx, sz, 32, 9, base_rad=1)
    # Central colossal spire
    spire(cx, cz, 32, 10, base_rad=3)

    # Grand fortress gate (+Z)
    for dx in (-2, -1, 0, 1, 2):
        for y in range(1, 7):
            g.set(cx + dx, y, S - 4, AIR)
        g.set(cx + dx, 6, S - 4, _b("iron_bars"), "accent")
    for dx in (-3, 3):
        g.set(cx + dx, 4, S - 2, _b(f"{lnt}[hanging=false]"), "accent")
        _banner(g, cx + dx, 7, S - 3, color="black", wall=True, facing="south")
    # Walkable entrance ramp
    for x in range(cx - 2, cx + 3):
        for z in range(S - 4, S):
            g.set(x, 0, z, _b("polished_blackstone_bricks"), "wall")

    # === Tier 0: Cavernous Gothic Throne Hall (x=3..31, z=3..31, y=0..9) ===
    carpet_main = "red_carpet" if variant == "amber" else "purple_carpet"
    banner_main = "red" if variant == "amber" else "purple"
    fire_blk = "campfire[facing=north,lit=true]" if variant == "amber" else "soul_campfire[facing=north,lit=true]"
    candle_col = "red" if variant == "amber" else "purple"

    for x in range(4, S - 4):
        for z in range(4, S - 4):
            g.set(x, 0, z, _b("deepslate_tiles" if (x + z) % 2 == 0 else "polished_blackstone_bricks"), "wall")
    for z in range(6, S - 4):
        g.set(cx - 2, 1, z, _b("black_carpet"), "accent")
        for x in range(cx - 1, cx + 2):
            g.set(x, 1, z, _b(carpet_main), "accent")
        g.set(cx + 2, 1, z, _b("black_carpet"), "accent")
    # Colonnade, wall chandeliers & blazing braziers
    for z in (10, 15, 20, 25, 29):
        for px in (cx - 5, cx + 5):
            g.set(px, 1, z, _b("deepslate_brick_wall"), "frame_roof")
            for y in range(2, 9):
                g.set(px, y, z, _b("polished_basalt[axis=y]"), "frame_roof")
            g.set(px + (1 if px < cx else -1), 4, z, _b(f"{lnt}[hanging=false]"), "accent")
        if z in (10, 20, 29):
            for y in (6, 7, 8):
                g.set(cx, y, z, _b("chain[axis=y]"), "frame_roof")
            _lantern(g, cx, 5, z, hanging=True) if variant == "amber" else g.set(cx, 5, z, _b("soul_lantern[hanging=true]"), "accent")
        if z in (15, 25):
            for bx in (cx - 3, cx + 3):
                g.set(bx, 1, z, _b("polished_blackstone_bricks"), "frame_roof")
                g.set(bx, 2, z, _b(fire_blk), "accent")
    # Throne dais & imposing dark throne
    _fill(g, cx - 4, 1, 4, cx + 4, 1, 9, _b("polished_blackstone_bricks"), "wall")
    for x in range(cx - 2, cx + 3):
        g.set(x, 2, 7, _b("black_carpet"), "accent")
    g.set(cx, 2, 6, _b("polished_blackstone_stairs[facing=south,half=bottom]"), "accent")
    g.set(cx - 1, 2, 6, _b("obsidian"), "accent")
    g.set(cx + 1, 2, 6, _b("obsidian"), "accent")
    g.set(cx, 3, 5, _b("gilded_blackstone"), "accent")
    g.set(cx - 1, 3, 5, _b("obsidian"), "accent")
    g.set(cx + 1, 3, 5, _b("obsidian"), "accent")
    _candle(g, cx - 2, 2, 6, color=candle_col, candles=3, lit=True)
    _candle(g, cx + 2, 2, 6, color=candle_col, candles=3, lit=True)
    _banner(g, cx - 3, 5, 4, color=banner_main, wall=True, facing="south")
    _banner(g, cx + 3, 5, 4, color=banner_main, wall=True, facing="south")
    _banner(g, cx - 1, 6, 4, color="black", wall=True, facing="south")
    _banner(g, cx + 1, 6, 4, color="black", wall=True, facing="south")
    # Side alcoves: weapon & armor racks, books, barrels, chests, gothic greenery
    for wz in (8, 12, 16, 20, 24, 28):
        g.set(4, 1, wz, _b("anvil[facing=east]" if wz % 8 == 0 else "smithing_table"), "accent")
        g.set(4, 1, wz + 1, _b("barrel[facing=up,open=false]"), "accent")
        g.set_block_entity(4, 1, wz + 1, "minecraft:barrel", {})
        g.set(5, 1, wz, _b("deepslate_brick_wall"), "frame_roof")
        _banner(g, 4, 4, wz, color=banner_main, wall=True, facing="east")
        g.set(S - 5, 1, wz, _b("chiseled_bookshelf" if wz % 8 == 0 else "bookshelf"), "accent")
        g.set(S - 5, 2, wz, _b("bookshelf"), "accent")
        _chest(g, S - 5, 1, wz + 1, facing="west")
        g.set(S - 6, 1, wz, _b("deepslate_brick_wall"), "frame_roof")
        _banner(g, S - 5, 4, wz, color="black", wall=True, facing="west")
    for wx in (7, 11, 23, 27):
        g.set(wx, 1, 4, _b("bookshelf"), "accent")
        g.set(wx, 2, 4, _b("chiseled_bookshelf"), "accent")
        _urn_tree(g, wx, 1, 29, "spruce_leaves")
    # Fill Throne Hall north & south perimeter bays + side aisle rugs
    for x in range(5, S - 5):
        if abs(x - cx) > 4:
            if g.get(x, 1, 4).short_name == "air":
                g.set(x, 1, 4, _b("bookshelf" if x % 2 == 0 else "barrel[facing=up,open=false]"), "accent")
                if x % 2 == 1:
                    g.set_block_entity(x, 1, 4, "minecraft:barrel", {})
            if g.get(x, 1, 30).short_name == "air":
                g.set(x, 1, 30, _b("deepslate_brick_wall" if x % 3 == 0 else "barrel[facing=up,open=false]"), "accent")
                if x % 3 != 0:
                    g.set_block_entity(x, 1, 30, "minecraft:barrel", {})
            if x % 3 == 0:
                _banner(g, x, 4, 4, color=banner_main, wall=True, facing="south")
                _banner(g, x, 4, 30, color="black", wall=True, facing="north")
    for x in range(6, S - 6):
        for z in range(6, S - 6):
            if (x in (7, 8, 9, 10, 24, 25, 26, 27) and z % 2 == 0) or (z in (12, 18, 24)):
                if g.get(x, 1, z).short_name == "air":
                    g.set(x, 1, z, _b("black_carpet" if (x + z) % 2 == 0 else carpet_main), "accent")
    _urn_tree(g, cx - 4, 2, 8, "spruce_leaves")
    _urn_tree(g, cx + 4, 2, 8, "spruce_leaves")
    # Exposed ceiling beams (y=8)
    for bz in (8, 13, 18, 23, 28):
        for bx in range(4, S - 4):
            g.set(bx, 8, bz, _b("polished_basalt[axis=x]"), "frame_roof")

    # === Tier 1: War Council Chamber (x=8..26, z=8..26, y=10..21) ===
    for x in range(9, S - 9):
        for z in range(9, S - 9):
            g.set(x, 10, z, _b("polished_blackstone_bricks" if (x + z) % 2 == 0 else "spruce_planks"), "wall")
    for x in range(cx - 5, cx + 6):
        for z in range(cz - 4, cz + 5):
            g.set(x, 11, z, _b(carpet_main if (abs(x - cx) <= 3 and abs(z - cz) <= 2) else "black_carpet"), "accent")
    # Tactical map table centerpiece + chairs
    for x in range(cx - 2, cx + 3):
        for z in range(cz - 1, cz + 2):
            g.set(x, 11, z, _b("cartography_table" if (x == cx and z == cz) else "spruce_slab[type=top]"), "accent")
    _candle(g, cx - 1, 12, cz, color=candle_col, candles=3, lit=True)
    g.set(cx + 1, 12, cz, _b(f"{lnt}[hanging=false]"), "accent")
    for x in (cx - 1, cx, cx + 1):
        g.set(x, 11, cz - 2, _b("dark_oak_stairs[facing=south,half=bottom]"), "accent")
        g.set(x, 11, cz + 2, _b("dark_oak_stairs[facing=north,half=bottom]"), "accent")
    # War council bookshelves, chests, braziers & banners
    for wx in (10, 12, 14, 20, 22, 24):
        g.set(wx, 11, 9, _b("bookshelf"), "accent")
        g.set(wx, 12, 9, _b("chiseled_bookshelf"), "accent")
        _barrel(g, wx, 11, S - 10, facing="up")
    for wz in (12, 15, 19, 22):
        _chest(g, 9, 11, wz, facing="east")
        g.set(S - 10, 11, wz, _b("anvil[facing=west]" if wz % 2 == 0 else "grindstone[face=floor,facing=west]"), "accent")
    for bx, bz in ((11, 11), (S - 12, 11), (11, S - 12), (S - 12, S - 12)):
        g.set(bx, 11, bz, _b("polished_blackstone_bricks"), "frame_roof")
        g.set(bx, 12, bz, _b(fire_blk), "accent")
    _urn_tree(g, 9, 11, S - 10, "spruce_leaves")
    _urn_tree(g, S - 10, 11, S - 10, "spruce_leaves")
    _banner(g, cx - 2, 15, 9, color=banner_main, wall=True, facing="south")
    _banner(g, cx + 2, 15, 9, color=banner_main, wall=True, facing="south")
    for bz in (11, 17, 23):
        for bx in range(9, S - 9):
            g.set(bx, 20, bz, _b("polished_basalt[axis=x]"), "frame_roof")
    for y in (17, 18, 19):
        g.set(cx, y, cz, _b("chain[axis=y]"), "frame_roof")
    g.set(cx, 16, cz, _b(f"{lnt}[hanging=true]"), "accent")

    # === Tier 2: Arcane Command Sanctum (x=12..22, z=12..22, y=22..31) ===
    for x in range(13, S - 13):
        for z in range(13, S - 13):
            g.set(x, 22, z, _b("deepslate_tiles" if (x + z) % 2 == 0 else "polished_blackstone_bricks"), "wall")
    for x in range(cx - 3, cx + 4):
        for z in range(cz - 3, cz + 4):
            g.set(x, 23, z, _b(carpet_main if (x + z) % 2 == 0 else "black_carpet"), "accent")
    g.set(cx, 23, cz, _b("enchanting_table"), "accent")
    for dx, dz in ((-2, -1), (-2, 0), (-2, 1), (2, -1), (2, 0), (2, 1), (-1, 2), (0, 2), (1, 2)):
        g.set(cx + dx, 23, cz + dz, _b("bookshelf"), "accent")
        if abs(dx) == 2 and dz == 0:
            g.set(cx + dx, 24, cz + dz, _b("chiseled_bookshelf"), "accent")
    g.set(cx - 4, 23, cz + 3, _b("brewing_stand"), "accent")
    g.set(cx + 4, 23, cz + 3, _b("lectern[facing=north]"), "accent")
    g.set(cx + 4, 23, cz - 3, _b("cauldron"), "accent")
    _candle(g, cx + 3, 23, cz - 3, color=candle_col, candles=3, lit=True)
    _candle(g, cx - 3, 23, cz + 3, color=candle_col, candles=3, lit=True)
    _pot(g, cx - 4, 23, cz - 3, "potted_fern")
    _pot(g, cx + 4, 23, cz - 2, "potted_fern")
    g.set(cx - 3, 23, cz - 3, _b("amethyst_cluster"), "accent")
    _banner(g, cx - 1, 26, 13, color=banner_main, wall=True, facing="south")
    _banner(g, cx + 1, 26, 13, color=banner_main, wall=True, facing="south")
    for bz in (15, 19):
        for bx in range(13, S - 13):
            g.set(bx, 30, bz, _b("deepslate_tile_slab[type=top]"), "frame_roof")
    g.set(cx, 29, cz, _b("chain[axis=y]"), "frame_roof")
    g.set(cx, 28, cz, _b(f"{lnt}[hanging=true]"), "accent")

    # Continuous vertical ladder anchored to solid backing column up all 3 tiers
    lx, lz = cx - 4, 13
    for y in range(1, 22):
        g.set(lx, y, 12, _b("polished_basalt[axis=y]"), "frame_roof")
    for fy in (9, 10, 21, 22, 31):
        g.set(lx, fy, lz, AIR)
        g.set(lx, fy, lz + 1, AIR)
    _ladder_col(g, lx, 1, 31, lz, facing="south")

    citadel_rooms = [
        {"id": "throne_hall", "role": "throne_hall", "origin": [3, 0, 3], "size": [29, 10, 29]},
        {"id": "war_council", "role": "war_council", "origin": [8, 10, 8], "size": [19, 12, 19]},
        {"id": "arcane_sanctum", "role": "library", "origin": [12, 22, 12], "size": [11, 10, 11]},
    ]
    meta = _meta("citadel", g, "Dark Citadel", seed, style, variant, door_local=(cx, S - 1),
                 foundation_palette=["cobbled_deepslate", "blackstone", "polished_blackstone_bricks"], rooms=citadel_rooms)
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 13. Khrushchyovka (Soviet 5-story Panelka)
# ---------------------------------------------------------------------------

def _build_khrushchyovka(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    g = VoxelGrid()
    W = 29  # 2 entrances (*подъезды*), x=0..28
    D = 11  # z=2..12 building footprint (front facing +Z at z=12)
    oz = 2
    z_front = oz + D - 1  # 12
    floors = 5
    fh = 3  # 3 air + 1 slab => 4 blocks per story
    story_h = 4
    top_roof_y = 1 + floors * story_h  # y=21

    is_brick = variant == "brick"
    wall_pal = (
        ["bricks", "granite", "smooth_stone"]
        if is_brick
        else ["light_gray_concrete", "light_gray_concrete", "light_gray_concrete", "light_gray_concrete_powder"]
    )
    seam_blk = _b("smooth_stone")
    socle_pal = ["cobbled_deepslate", "andesite", "tuff"]
    roof_pal = ["gray_concrete", "gray_concrete", "tuff"]
    ent_xs = (7, 21)  # 2 подъезда

    # Asphalt front apron & courtyard ground
    for x in range(W):
        for z in range(oz - 1, z_front + 4):
            if z > z_front:
                g.set(x, 0, z, _pick(["gray_concrete", "andesite", "cobblestone"], x, 0, z, seed), "wall")
            else:
                g.set(x, 0, z, _pick(socle_pal, x, 0, z, seed), "wall")

    # Outer shell + floor slabs
    for y in range(1, top_roof_y + 1):
        is_slab = ((y - 1) % story_h == 0)
        for x in range(W):
            for z in range(oz, z_front + 1):
                ex = x in (0, W - 1)
                ez = z in (oz, z_front)
                if y == top_roof_y:
                    g.set(x, y, z, _pick(roof_pal, x, y, z, seed), "frame_roof")
                elif is_slab:
                    if ex or ez:
                        g.set(x, y, z, seam_blk if y > 1 else _pick(socle_pal, x, y, z, seed), "wall")
                    else:
                        g.set(x, y, z, _b("smooth_stone"), "wall")
                elif ex or ez:
                    if y == 2:
                        g.set(x, y, z, _pick(socle_pal, x, y, z, seed), "wall")
                    else:
                        g.set(x, y, z, _pick(wall_pal, x, y, z, seed), "wall")
                else:
                    g.set(x, y, z, AIR)

    # Interior stairwell shafts, entrance lobbies, mailboxes, radiators & walkable stairs up to roof!
    for idx_e, ex in enumerate(ent_xs):
        # Dividing concrete corridor walls
        for y in range(1, top_roof_y):
            for z in range(oz + 1, z_front):
                g.set(ex - 2, y, z, _b("light_gray_concrete"), "wall")
                g.set(ex + 2, y, z, _b("light_gray_concrete"), "wall")
        # Solid entrance doorway (1-wide dark_oak_door framed tightly by concrete jambs & lintel)
        g.set(ex - 1, 2, z_front, _pick(socle_pal, ex - 1, 2, z_front, seed), "wall")
        g.set(ex - 1, 3, z_front, _pick(wall_pal, ex - 1, 3, z_front, seed), "wall")
        g.set(ex + 1, 2, z_front, _pick(socle_pal, ex + 1, 2, z_front, seed), "wall")
        g.set(ex + 1, 3, z_front, _pick(wall_pal, ex + 1, 3, z_front, seed), "wall")
        g.set(ex, 4, z_front, _pick(wall_pal, ex, 4, z_front, seed), "wall")
        g.set(ex, 2, z_front, AIR)
        g.set(ex, 3, z_front, AIR)
        _door(g, ex, 2, z_front, kind="dark_oak_door", facing="south")

        # Solid concrete stoop landing grounded to y=0 + sturdy canopy with side wing walls (no thin bars!)
        for dx in (-2, -1, 0, 1, 2):
            g.set(ex + dx, 1, z_front + 1, _b("smooth_stone"), "wall")
            g.set(ex + dx, 4, z_front + 1, _b("smooth_stone_slab[type=top]"), "frame_roof")
            g.set(ex + dx, 4, z_front + 2, _b("smooth_stone_slab[type=top]"), "frame_roof")
        for dx in (-1, 0, 1):
            g.set(ex + dx, 1, z_front + 2, _b("smooth_stone_slab[type=bottom]"), "wall")
        for dx in (-2, 2):
            for y in range(1, 4):
                g.set(ex + dx, y, z_front + 1, _b("andesite_wall"), "frame_roof")
                g.set(ex + dx, y, z_front + 2, _b("andesite_wall"), "frame_roof")
        _lantern(g, ex, 3, z_front + 1, hanging=True)
        _sign_wall(g, ex + 1, 3, z_front + 1, f"Pod {idx_e + 1}", kind="spruce", facing="south")

        # Half-floor offset stairwell windows directly above each entrance (3-wide, fully framed)
        for fl in range(1, floors):
            wy = 1 + fl * story_h - 1
            for dx in (-1, 0, 1):
                g.set(ex + dx, wy, z_front, _b("light_gray_stained_glass_pane"), "accent")
                g.set(ex + dx, wy + 1, z_front, _b("light_gray_stained_glass_pane"), "accent")

        # Continuous walkable stairs inside stairwell + Soviet mailboxes & wall radiators
        for fl in range(floors):
            by = 2 + fl * story_h
            # Clear floor slab overhead for staircase climb
            for cz_s in range(oz + 3, oz + 7):
                g.set(ex - 1, by + story_h - 1, cz_s, AIR)
                g.set(ex, by + story_h - 1, cz_s, AIR)
            for s in range(story_h):
                g.set(ex - 1, by + s, oz + 6 - s, _b("smooth_stone_stairs[facing=north,half=bottom]"), "frame_roof")
            # Interior radiator (iron_bars attached to stairwell wall ex+2) & landing light
            g.set(ex + 1, by, oz + 5, _b("iron_bars"), "accent")
            g.set(ex + 1, by, oz + 6, _b("iron_bars"), "accent")
            _lantern(g, ex + 1, by + 2, oz + 4, hanging=False)
            if fl == 0:
                # Entrance mailboxes
                g.set(ex - 1, by + 1, z_front - 1, _b("iron_trapdoor[facing=east,half=bottom,open=true]"), "accent")
                g.set(ex + 1, by, z_front - 1, _b("hopper[facing=north]"), "accent")
                g.set(ex + 1, by + 1, z_front - 1, _b("iron_trapdoor[facing=west,half=bottom,open=true]"), "accent")

        # Rooftop stair exit penthouse (*будка выхода*)
        for y in range(top_roof_y + 1, top_roof_y + 4):
            for dx in (-2, -1, 0, 1, 2):
                for z in range(oz + 2, oz + 7):
                    if y == top_roof_y + 3 or dx in (-2, 2) or z in (oz + 2, oz + 6):
                        g.set(ex + dx, y, z, _pick(wall_pal, ex + dx, y, z, seed), "wall")
                    else:
                        g.set(ex + dx, y, z, AIR)
        _door(g, ex, top_roof_y + 1, oz + 6, kind="iron_door", facing="south")

    # Central partition wall between the 2 center apartments (x=14)
    for y in range(1, top_roof_y):
        for z in range(oz + 1, z_front):
            g.set(14, y, z, _b("light_gray_concrete"), "wall")

    # Full Soviet Apartment Interiors on ALL 5 floors (4 apartments per floor = 20 apartments!)
    # Apt ranges: (outer_x0, outer_x1, door_x, outer_side_x, inner_wall_x, door_facing)
    apt_specs = [
        ("a", 0, 5, 5, 1, 4, "east"),
        ("b", 9, 14, 9, 13, 10, "west"),
        ("c", 14, 19, 19, 15, 18, "east"),
        ("d", 23, 28, 23, 27, 24, "west"),
    ]
    bed_cols = ("red", "cyan", "blue", "green", "orange")
    rug_cols = ("red_carpet", "orange_carpet", "brown_carpet", "red_carpet")
    pots = ("potted_fern", "potted_poppy", "potted_cornflower", "potted_azalea_bush")

    for fl in range(floors):
        yf = 1 + fl * story_h
        yw = yf + 1
        yc = yf + 3
        for idx_a, (tag, ax0, ax1, dx_door, side_x, inner_x, dfacing) in enumerate(apt_specs):
            # Striped Soviet parquet flooring + living room rug
            for x in range(ax0 + 1, ax1):
                for z in range(oz + 1, z_front):
                    g.set(x, yf, z, _b("oak_planks" if (x + z) % 2 == 0 else "spruce_planks"), "wall")
                    if 5 <= z <= 8:
                        g.set(x, yw, z, _b(rug_cols[(fl + idx_a) % len(rug_cols)]), "accent")
            # Ceiling slab trim for depth
            for x in range(ax0 + 1, ax1):
                for z in (oz + 2, oz + 5, oz + 8):
                    g.set(x, yc, z, _b("spruce_slab[type=top]"), "frame_roof")
            # 1-wide entry door from stairwell into apartment (z=10, south landing)
            g.set(dx_door, yw, oz + 8, AIR)
            g.set(dx_door, yw + 1, oz + 8, AIR)
            g.set(dx_door, yw + 2, oz + 8, _b("light_gray_concrete"), "wall")
            _door(g, dx_door, yw, oz + 8, kind="spruce_door", facing=dfacing)

            # --- Kitchen zone (z=3..4, north back window) ---
            g.set(side_x, yw, oz + 1, _b("furnace[facing=south]" if (fl + idx_a) % 2 == 0 else "smoker[facing=south]"), "accent")
            g.set(side_x, yw + 1, oz + 1, _b("iron_trapdoor[facing=south,half=bottom,open=false]"), "accent")
            mid1 = ax0 + 2
            mid2 = ax0 + 3
            sink_x = mid1 if side_x == ax0 + 1 else mid2
            g.set(sink_x, yw, oz + 1, _b("water_cauldron[level=3]"), "accent")
            _barrel(g, sink_x, yw + 2, oz + 1, facing="south")
            tbl_x = inner_x
            g.set(tbl_x, yw, oz + 2, _b("spruce_slab[type=top]"), "accent")
            _pot(g, tbl_x, yw + 1, oz + 2, pots[(fl + idx_a) % len(pots)])
            g.set(tbl_x, yw, oz + 1, _b("spruce_stairs[facing=south,half=bottom]"), "accent")

            # --- Living Room zone (z=5..8): Soviet "стенка" + TV + wall carpet + sofa ---
            # Wall unit ("стенка") & TV against outer/side wall
            g.set(side_x, yw, oz + 4, _b("bookshelf"), "accent")
            g.set(side_x, yw + 1, oz + 4, _b("chiseled_bookshelf"), "accent")
            _barrel(g, side_x, yw, oz + 5, facing="up")
            g.set(side_x, yw + 1, oz + 5, _b("black_concrete"), "accent")  # TV CRT screen
            g.set(side_x, yw + 2, oz + 5, _b("lever[face=floor,facing=north,powered=false]"), "accent")  # TV antenna
            g.set(side_x, yw, oz + 6, _b("bookshelf"), "accent")
            # Sofa facing the TV + coffee table + lamp candle
            sface = "west" if side_x < inner_x else "east"
            g.set(inner_x, yw, oz + 4, _b(f"spruce_stairs[facing={sface},half=bottom]"), "accent")
            g.set(inner_x, yw, oz + 5, _b(f"spruce_stairs[facing={sface},half=bottom]"), "accent")
            g.set(inner_x, yw, oz + 6, _b(f"spruce_stairs[facing={sface},half=bottom]"), "accent")
            # Iconic Soviet wall carpet above sofa!
            bface = "east" if side_x < inner_x else "west"
            _banner(g, inner_x, yw + 2, oz + 5, color="red", wall=True, facing=bface)
            g.set(mid1 if side_x == ax0 + 1 else mid2, yw, oz + 5, _b("dark_oak_slab[type=bottom]"), "accent")
            _candle(g, mid1 if side_x == ax0 + 1 else mid2, yw + 1, oz + 5, candles=2, lit=True)

            # --- Bedroom zone (z=9..11, south window/balcony side) ---
            _bed(g, side_x, yw, oz + 9, color=bed_cols[(fl + idx_a) % len(bed_cols)], facing="north")
            _barrel(g, side_x, yw, oz + 7, facing="up")
            _pot(g, side_x, yw + 1, oz + 7, pots[(fl + idx_a + 1) % len(pots)])
            g.set(inner_x, yw, oz + 9, _b("barrel[facing=up,open=false]"), "accent")
            g.set_block_entity(inner_x, yw, oz + 9, "minecraft:barrel", {})
            g.set(inner_x, yw + 1, oz + 9, _b("bookshelf"), "accent")
            _lantern(g, mid1, yc - 1, oz + 6, hanging=True)

    # Apartment windows (both front +Z and back -Z facades; sills ONLY where no balcony sits!)
    win_xs = (2, 3, 11, 12, 16, 17, 25, 26)
    balc_xs = ((2, 3), (11, 12), (16, 17), (25, 26))
    for fl in range(floors):
        wy = 3 + fl * story_h
        for wx in win_xs:
            # Front window
            g.set(wx, wy, z_front, _b("glass_pane" if (wx + fl) % 3 != 0 else "light_gray_stained_glass_pane"), "accent")
            g.set(wx, wy + 1, z_front, _b("glass_pane"), "accent")
            if fl == 0:
                g.set(wx, wy - 1, z_front + 1, _b("smooth_stone_slab[type=bottom]"), "frame_roof")
            # Back window + continuous sill
            g.set(wx, wy, oz, _b("glass_pane"), "accent")
            g.set(wx, wy + 1, oz, _b("glass_pane"), "accent")
            g.set(wx, wy - 1, oz - 1, _b("smooth_stone_slab[type=bottom]"), "frame_roof")

    # Sturdy protruding Soviet balconies on floors 2..5 (side returns connected to facade, zero floating sills!)
    for fl in range(1, floors):
        by = 1 + fl * story_h
        for bx0, bx1 in balc_xs:
            mode = int(_h3(bx0, fl, z_front, seed + 99) * 3)
            # Continuous solid balcony slab & underside corbel support across bx0..bx1
            for bx in (bx0, bx1):
                g.set(bx, by, z_front + 1, _b("smooth_stone_slab[type=top]"), "frame_roof")
                g.set(bx, by, z_front + 2, _b("smooth_stone_slab[type=top]"), "frame_roof")
            # Solid end wing caps on bx0-1 and bx1+1 so railings & glazing connect seamlessly into wall
            g.set(bx0 - 1, by, z_front + 1, _b("smooth_stone_slab[type=top]"), "frame_roof")
            g.set(bx0 - 1, by, z_front + 2, _b("smooth_stone_slab[type=top]"), "frame_roof")
            g.set(bx1 + 1, by, z_front + 1, _b("smooth_stone_slab[type=top]"), "frame_roof")
            g.set(bx1 + 1, by, z_front + 2, _b("smooth_stone_slab[type=top]"), "frame_roof")
            if mode == 0:
                # Open rusted balcony with connected U-shaped iron_bars railing
                for bx in range(bx0 - 1, bx1 + 2):
                    g.set(bx, by + 1, z_front + 2, _b("iron_bars"), "accent")
                g.set(bx0 - 1, by + 1, z_front + 1, _b("iron_bars"), "accent")
                g.set(bx1 + 1, by + 1, z_front + 1, _b("iron_bars"), "accent")
            elif mode == 1:
                # Glazed white PVC balcony enclosure (fully sealed sides + roof cap)
                for bx in range(bx0 - 1, bx1 + 2):
                    g.set(bx, by + 1, z_front + 2, _b("white_concrete"), "wall")
                    g.set(bx, by + 2, z_front + 2, _b("white_stained_glass_pane"), "accent")
                    g.set(bx, by + 3, z_front + 2, _b("smooth_stone_slab[type=bottom]"), "frame_roof")
                    g.set(bx, by + 3, z_front + 1, _b("smooth_stone_slab[type=bottom]"), "frame_roof")
                for sx in (bx0 - 1, bx1 + 1):
                    g.set(sx, by + 1, z_front + 1, _b("white_concrete"), "wall")
                    g.set(sx, by + 2, z_front + 1, _b("white_stained_glass_pane"), "accent")
            else:
                # Concrete parapet balcony with side cheeks & clutter
                for bx in range(bx0 - 1, bx1 + 2):
                    g.set(bx, by + 1, z_front + 2, _b("light_gray_concrete"), "wall")
                g.set(bx0 - 1, by + 1, z_front + 1, _b("light_gray_concrete"), "wall")
                g.set(bx1 + 1, by + 1, z_front + 1, _b("light_gray_concrete"), "wall")
                if _h3(bx0, fl, 5, seed) > 0.45:
                    g.set(bx0, by + 1, z_front + 1, _b("composter"), "accent")

    # Vertical drainpipes on front corners
    for dx in (0, W - 1):
        for y in range(1, top_roof_y):
            g.set(dx, y, z_front + 1, _b("cobblestone_wall"), "frame_roof")

    # Roof parapet, ventilation shafts & TV antennas (lightning_rod masts, zero loose iron_bars!)
    for x in range(W):
        for z in (oz, z_front):
            g.set(x, top_roof_y + 1, z, _b("light_gray_concrete"), "frame_roof")
            g.set(x, top_roof_y + 2, z, _b("smooth_stone_slab[type=bottom]"), "frame_roof")
    for z in range(oz, z_front + 1):
        for x in (0, W - 1):
            g.set(x, top_roof_y + 1, z, _b("light_gray_concrete"), "frame_roof")
            g.set(x, top_roof_y + 2, z, _b("smooth_stone_slab[type=bottom]"), "frame_roof")
    for vx in (3, 14, 25):
        for dx in (0, 1):
            g.set(vx + dx, top_roof_y + 1, oz + 3, _b("bricks"), "frame_roof")
            g.set(vx + dx, top_roof_y + 2, oz + 3, _b("bricks"), "frame_roof")
            g.set(vx + dx, top_roof_y + 3, oz + 3, _b("smooth_stone_slab[type=bottom]"), "frame_roof")
    for ax in (10, 18):
        g.set(ax, top_roof_y + 1, oz + 8, _b("lightning_rod[facing=up]"), "accent")
        g.set(ax, top_roof_y + 2, oz + 8, _b("lightning_rod[facing=up]"), "accent")
        g.set(ax, top_roof_y + 3, oz + 8, _b("lightning_rod[facing=up]"), "accent")
        g.set(ax - 1, top_roof_y + 2, oz + 8, _b("chain[axis=x]"), "accent")
        g.set(ax + 1, top_roof_y + 2, oz + 8, _b("chain[axis=x]"), "accent")

    # Courtyard bench & waste bin
    for bx in (13, 14, 15):
        g.set(bx, 1, z_front + 2, _b("spruce_stairs[facing=north,half=bottom]"), "accent")
    g.set(17, 1, z_front + 2, _b("cauldron"), "accent")

    # Audit representative apartments across ALL 5 floors
    khr_rooms = [
        {"id": "fl1_apt_a", "role": "apartment", "origin": [0, 1, oz], "size": [6, 4, D]},
        {"id": "fl1_apt_b", "role": "apartment", "origin": [9, 1, oz], "size": [6, 4, D]},
        {"id": "fl1_apt_c", "role": "apartment", "origin": [14, 1, oz], "size": [6, 4, D]},
        {"id": "fl1_apt_d", "role": "apartment", "origin": [23, 1, oz], "size": [6, 4, D]},
        {"id": "fl2_apt_a", "role": "apartment", "origin": [0, 5, oz], "size": [6, 4, D]},
        {"id": "fl3_apt_b", "role": "apartment", "origin": [9, 9, oz], "size": [6, 4, D]},
        {"id": "fl4_apt_c", "role": "apartment", "origin": [14, 13, oz], "size": [6, 4, D]},
        {"id": "fl5_apt_d", "role": "apartment", "origin": [23, 17, oz], "size": [6, 4, D]},
    ]
    meta = _meta("khrushchyovka", g, "Soviet Khrushchyovka", seed, style, variant, door_local=(ent_xs[0], z_front + 2),
                 foundation_palette=["cobbled_deepslate", "andesite", "gray_concrete"], rooms=khr_rooms)
    norm, _ = g.normalized()
    return norm, meta


# ---------------------------------------------------------------------------
# 14. Fishing Hut (pure water layer at y=4 + wooden stilts, ZERO seabed!)
# ---------------------------------------------------------------------------

def _build_fishing_hut(seed: int, style: str, variant: Optional[str]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    rng = random.Random(int(seed))
    g = VoxelGrid()
    extra_w = rng.choice([0, 1, 2])
    extra_d = rng.choice([0, 1])
    W, L = 18 + extra_w, 18 + extra_d
    water_y = 4
    deck_y = 5
    ceil_y = 9
    hx0, hx1 = 2, 11 + extra_w
    hz0, hz1 = 2, 10 + extra_d
    h_cx = (hx0 + hx1) // 2
    roof_type = rng.choice(["gable", "barn", "elven"])
    chimney_side = rng.choice(["west", "east"])
    rot_steps = rng.choice([0, 1, 2, 3])
    rot_deg = rot_steps * 90
    has_awning = rng.random() < 0.65
    accent_theme = rng.choice([
        ("blue", "brown", "blue_wool", "white_wool", "poppy", "cornflower", "spruce", "dark_oak"),
        ("red", "white", "red_wool", "white_wool", "poppy", "dandelion", "spruce", "dark_oak"),
        ("green", "brown", "green_wool", "white_wool", "cornflower", "azure_bluet", "oak", "spruce"),
        ("orange", "yellow", "orange_wool", "yellow_wool", "dandelion", "poppy", "spruce", "dark_oak"),
    ])
    carp_a, carp_b, awn_a, awn_b, fl_a, fl_b, main_wood, trim_wood = accent_theme
    roof_st_sn = f"{main_wood}_stairs"
    roof_sl_sn = f"{main_wood}_slab"
    trim_st_sn = "deepslate_tile_stairs" if main_wood == "spruce" else "dark_oak_stairs"
    trim_sl_sn = "deepslate_tile_slab" if main_wood == "spruce" else "dark_oak_slab"
    planks_a = f"{main_wood}_planks"
    planks_b = f"{trim_wood}_planks"
    trim_log_y = f"{trim_wood}_log[axis=y]"
    trim_log_x = f"{trim_wood}_log[axis=x]"
    trim_log_z = f"{trim_wood}_log[axis=z]"
    fence_sn = f"{main_wood}_fence"
    trap_sn = f"{main_wood}_trapdoor"

    # 1. Pure water surface sheet ONLY at y=4 — zero dirt/sand/stone/gravel/mud seabed below!
    water_blk = _b("water[level=0]")
    for x in range(W):
        for z in range(L):
            g.set(x, water_y, z, water_blk, "water")

    def _stilt(sx: int, sz: int, y_top: int = deck_y - 1, wood: str = f"stripped_{main_wood}_log[axis=y]") -> None:
        blk = _b(wood)
        for yy in range(0, y_top + 1):
            g.set(sx, yy, sz, blk, "frame_roof")

    # 2. Wooden stilt deck & pier (y=5) scaled cleanly with hut width/depth
    deck_cells: Set[Tuple[int, int]] = set()
    for x in range(hx0, hx1 + 1):
        for z in range(hz0, hz1 + 1):
            deck_cells.add((x, z))
    for x in range(hx0 - 1, hx1 + 2):
        for z in range(hz1, hz1 + 3):
            deck_cells.add((x, z))
    for x in range(hx0 - 1, hx0 + 2):
        for z in range(hz1 + 3, hz1 + 5):
            deck_cells.add((x, z))
    pier_x0, pier_x1 = max(hx0 + 2, h_cx - 2), min(hx1 - 2, h_cx + 2)
    for x in range(pier_x0, pier_x1 + 1):
        for z in range(hz1 + 3, hz1 + 7):
            deck_cells.add((x, z))
    for x in range(hx1 + 1, hx1 + 3):
        for z in range(hz0 + 2, hz1 + 1):
            deck_cells.add((x, z))

    for (x, z) in deck_cells:
        g.set(x, deck_y, z, _b(planks_a), "wall")

    stilt_pts = [
        (hx0, hz0), (h_cx, hz0), (hx1, hz0),
        (hx0, (hz0 + hz1) // 2), (hx1, (hz0 + hz1) // 2),
        (hx0 - 1, hz0 + 3),
        (hx0 - 1, hz1), (hx0, hz1), (h_cx, hz1), (hx1, hz1), (hx1 + 1, hz1),
        (hx0 - 1, hz1 + 2), (pier_x0, hz1 + 2), (pier_x1, hz1 + 2), (hx1 + 1, hz1 + 2),
        (hx0 - 1, hz1 + 4), (hx0 + 1, hz1 + 4),
        (pier_x0, hz1 + 6), (pier_x1, hz1 + 6),
        (hx1 + 2, hz0 + 2), (hx1 + 2, (hz0 + hz1) // 2 + 1), (hx1 + 2, hz1),
    ]
    for sx, sz in stilt_pts:
        _stilt(sx, sz, deck_y - 1, trim_log_y if (sx + sz) % 3 == 0 else f"stripped_{main_wood}_log[axis=y]")

    for (x, z) in deck_cells:
        if any((x + dx, z + dz) not in deck_cells for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            if g.get(x, deck_y, z).short_name == planks_a:
                g.set(x, deck_y, z, _b(planks_b), "frame_roof")

    # Interior checkered floor
    for x in range(hx0 + 1, hx1):
        for z in range(hz0 + 1, hz1):
            g.set(x, deck_y, z, _b(planks_a if (x + z) % 2 == 0 else planks_b), "wall")

    # Pier mooring posts with lanterns
    for mx, mz in ((pier_x0, hz1 + 6), (pier_x1, hz1 + 6), (hx1 + 2, hz0 + 2)):
        _stilt(mx, mz, deck_y + 2, f"stripped_{main_wood}_log[axis=y]")
        _lantern(g, mx, deck_y + 3, mz, hanging=False)
    _stilt(hx1 + 1, hz1 + 2, deck_y + 1, trim_log_y)

    # Pier railings (keep front pier mouth open!)
    fence_pts = [
        (pier_x0, hz1 + 3), (pier_x0, hz1 + 4), (pier_x0, hz1 + 5),
        (pier_x1, hz1 + 3), (pier_x1, hz1 + 4), (pier_x1, hz1 + 5),
        (hx0 - 1, hz1 + 1), (hx0 - 1, hz1 + 2),
        (hx1 + 2, hz0 + 3), (hx1 + 2, hz0 + 4), (hx1 + 2, hz1 - 2), (hx1 + 2, hz1 - 1),
    ]
    for fx_r in range(pier_x1 + 1, hx1 + 1):
        fence_pts.append((fx_r, hz1 + 2))
    for fx, fz in fence_pts:
        g.set(fx, deck_y + 1, fz, _b(fence_sn), "frame_roof")

    # Net-drying rack on west apron
    for ry in (deck_y + 1, deck_y + 2, deck_y + 3):
        g.set(hx0 - 1, ry, hz1 + 4, _b(fence_sn), "frame_roof")
        g.set(hx0 + 1, ry, hz1 + 4, _b(fence_sn), "frame_roof")
    g.set(hx0, deck_y + 3, hz1 + 4, _b(fence_sn), "frame_roof")
    g.set(hx0, deck_y + 2, hz1 + 4, _b("cobweb"), "accent")
    g.set(hx0, deck_y + 1, hz1 + 4, _b("cobweb"), "accent")
    _barrel(g, hx0 - 1, deck_y + 1, hz1 + 3, facing="up")
    _barrel(g, hx0 + 1, deck_y + 1, hz1 + 3, facing="up")

    # Pier fish cargo & wash cauldron
    _barrel(g, hx1 + 1, deck_y + 1, hz0 + 3, facing="up")
    _barrel(g, hx1 + 1, deck_y + 1, hz0 + 4, facing="up")
    g.set(hx1 + 1, deck_y + 1, hz0 + 5, _b("water_cauldron[level=3]"), "accent")
    _chest(g, hx1 + 1, deck_y + 1, hz0 + 6, facing="east")
    _barrel(g, pier_x1 + 1, deck_y + 1, hz1 + 1, facing="up")
    g.set(hx1 - 1, deck_y + 1, hz1 + 1, _b("composter[level=4]"), "accent")

    # 3. Moored small fishing boat sitting directly on water
    bx_m = hx1 + 4
    bz0 = hz1
    for z in range(bz0 + 1, bz0 + 5):
        g.set(bx_m, water_y, z, _b(planks_a), "accent")
    g.set(bx_m, water_y, bz0, _b(f"{trim_wood}_stairs[facing=south,half=bottom]"), "accent")
    g.set(bx_m, water_y, bz0 + 5, _b(f"{trim_wood}_stairs[facing=north,half=bottom]"), "accent")
    for z in range(bz0 + 1, bz0 + 5):
        g.set(bx_m - 1, water_y, z, _b(f"{main_wood}_stairs[facing=east,half=bottom]"), "accent")
        g.set(bx_m + 1, water_y, z, _b(f"{main_wood}_stairs[facing=west,half=bottom]"), "accent")
    for sbx in (bx_m - 1, bx_m + 1):
        g.set(sbx, water_y + 1, bz0 + 1, _b(f"{main_wood}_slab[type=bottom]"), "accent")
        g.set(sbx, water_y + 1, bz0 + 4, _b(f"{main_wood}_slab[type=bottom]"), "accent")
    _barrel(g, bx_m, water_y + 1, bz0 + 2, facing="up")
    g.set(bx_m, water_y + 1, bz0 + 4, _b(fence_sn), "frame_roof")
    _lantern(g, bx_m, water_y + 2, bz0 + 4, hanging=False)
    g.set(hx1 + 2, deck_y + 1, bz0 + 2, _b("chain[axis=x]"), "accent")

    # 4. Cozy Orthogonal Fishing Hut Shell
    for cx_p, cz_p in ((hx0, hz0), (hx1, hz0), (hx0, hz1), (hx1, hz1)):
        for y in range(deck_y, ceil_y + 1):
            g.set(cx_p, y, cz_p, _b(trim_log_y), "frame_roof")

    for x in range(hx0 + 1, hx1):
        for z in (hz0, hz1):
            g.set(x, deck_y + 1, z, _b("deepslate_bricks" if z == hz0 else planks_a), "wall")
            for y in (deck_y + 2, deck_y + 3):
                g.set(x, y, z, _pick(("calcite", "calcite", "diorite"), x, y, z, seed + 19), "wall")
            g.set(x, ceil_y, z, _b(trim_log_x), "frame_roof")
    for z in range(hz0 + 1, hz1):
        for x in (hx0, hx1):
            g.set(x, deck_y + 1, z, _b("cobbled_deepslate" if x == hx0 and hz0 + 2 <= z <= hz0 + 4 else planks_a), "wall")
            for y in (deck_y + 2, deck_y + 3):
                g.set(x, y, z, _pick(("calcite", "calcite", "diorite"), x, y, z, seed + 23), "wall")
            g.set(x, ceil_y, z, _b(trim_log_z), "frame_roof")

    # Front door at h_cx facing south — solid jambs & lintel
    g.set(h_cx - 1, deck_y + 1, hz1, _b(f"stripped_{main_wood}_log[axis=y]"), "frame_roof")
    g.set(h_cx - 1, deck_y + 2, hz1, _b(f"stripped_{main_wood}_log[axis=y]"), "frame_roof")
    g.set(h_cx + 1, deck_y + 1, hz1, _b(f"stripped_{main_wood}_log[axis=y]"), "frame_roof")
    g.set(h_cx + 1, deck_y + 2, hz1, _b(f"stripped_{main_wood}_log[axis=y]"), "frame_roof")
    g.set(h_cx, deck_y + 3, hz1, _b(trim_log_x), "frame_roof")
    _door(g, h_cx, deck_y + 1, hz1, kind=f"{main_wood}_door", facing="south", hinge="left")

    # Porch lanterns or striped awning
    if has_awning:
        for ax_c in range(h_cx - 2, h_cx + 3):
            g.set(ax_c, ceil_y - 1, hz1 + 1, _b(awn_a if ax_c % 2 == 0 else awn_b), "accent")
            g.set(ax_c, ceil_y - 1, hz1 + 2, _b(awn_a if ax_c % 2 == 0 else awn_b), "accent")
        g.set(h_cx - 2, ceil_y - 2, hz1 + 2, _b(fence_sn), "frame_roof")
        g.set(h_cx + 2, ceil_y - 2, hz1 + 2, _b(fence_sn), "frame_roof")
        _lantern(g, h_cx, ceil_y - 2, hz1 + 1, hanging=True)
    else:
        g.set(h_cx - 2, ceil_y - 1, hz1 + 1, _b(fence_sn), "frame_roof")
        _lantern(g, h_cx - 2, ceil_y - 2, hz1 + 1, hanging=True)
        g.set(h_cx + 2, ceil_y - 1, hz1 + 1, _b(fence_sn), "frame_roof")
        _lantern(g, h_cx + 2, ceil_y - 2, hz1 + 1, hanging=True)

    # Connected glass_pane windows
    win_pane = _b("glass_pane")
    for wx, wy, wz in (
        (hx0 + 1, deck_y + 2, hz1), (hx0 + 2, deck_y + 2, hz1),
        (hx1 - 2, deck_y + 2, hz1), (hx1 - 1, deck_y + 2, hz1),
        (h_cx + 1, deck_y + 2, hz0), (h_cx + 2, deck_y + 2, hz0),
        (hx1, deck_y + 2, hz0 + 3), (hx1, deck_y + 2, hz0 + 4),
        (hx0, deck_y + 2, hz1 - 2),
    ):
        g.set(wx, wy, wz, win_pane, "accent")

    def _flower_box(fx: int, fy: int, fz: int, trap_face: str, flower: str) -> None:
        g.set(fx, fy, fz, _b("grass_block"), "accent")
        g.set(fx, fy + 1, fz, _b(flower), "accent")
        if trap_face in ("north", "south"):
            off = 1 if trap_face == "south" else -1
            if not g.has(fx, fy, fz + off):
                g.set(fx, fy, fz + off, _b(f"{trap_sn}[facing={trap_face},half=bottom,open=true]"), "accent")
        else:
            off = 1 if trap_face == "east" else -1
            if not g.has(fx + off, fy, fz):
                g.set(fx + off, fy, fz, _b(f"{trap_sn}[facing={trap_face},half=bottom,open=true]"), "accent")

    _flower_box(hx0 + 1, deck_y + 1, hz1 + 1, "south", fl_a)
    _flower_box(hx1 - 1, deck_y + 1, hz1 + 1, "south", fl_b)
    _flower_box(h_cx + 1, deck_y + 1, hz0 - 1, "north", fl_a)
    _flower_box(h_cx + 2, deck_y + 1, hz0 - 1, "north", fl_b)
    _flower_box(hx1 + 1, deck_y + 1, hz0 + 3, "east", fl_a)
    _flower_box(hx1 + 1, deck_y + 1, hz0 + 4, "east", fl_b)

    # 5. Exposed interior ceiling beams
    ridge_z = (hz0 + hz1) // 2
    for x in range(hx0 + 1, hx1):
        for z in range(hz0 + 1, hz1):
            if x in (hx0 + 3, hx1 - 3):
                g.set(x, ceil_y, z, _b(trim_log_z), "frame_roof")
            elif z == ridge_z:
                g.set(x, ceil_y, z, _b(trim_log_x), "frame_roof")
            elif (x + z) % 2 == 0:
                g.set(x, ceil_y, z, _b(f"{roof_sl_sn}[type=top]"), "frame_roof")
            else:
                g.set(x, ceil_y, z, _b(planks_a), "wall")
    _lantern(g, h_cx, ceil_y - 1, ridge_z, hanging=True)

    # 6. Seed-varied roof profile: gable / barn / elven
    half_d = (hz1 - hz0) // 2 + 1
    for x in range(hx0 - 1, hx1 + 2):
        is_trim = x in (hx0 - 1, hx1 + 1)
        st_name = trim_st_sn if is_trim else roof_st_sn
        sl_name = trim_sl_sn if is_trim else roof_sl_sn
        if roof_type == "barn":
            # Steep lower gambrel walls + flatter upper crown
            for side_s, z_dir, f_in, f_out in ((-1, -1, "south", "north"), (1, 1, "north", "south")):
                for step in range(3):
                    ry = ceil_y + step * 2
                    zz = ridge_z + side_s * (half_d - step)
                    g.set(x, ry, zz, _b(f"{st_name}[facing={f_in},half=bottom]"), "frame_roof")
                    if step < 2:
                        g.set(x, ry + 1, zz, _b(trim_log_x if is_trim else planks_b), "frame_roof")
                # Upper shallow slope to ridge
                g.set(x, ceil_y + 4, ridge_z + side_s * max(1, half_d - 3), _b(f"{sl_name}[type=bottom]"), "frame_roof")
                g.set(x, ceil_y + 4, ridge_z + side_s * max(1, half_d - 4), _b(f"{sl_name}[type=top]"), "frame_roof")
            g.set(x, ceil_y + 5, ridge_z, _b(f"{sl_name}[type=bottom]"), "frame_roof")
            g.set(x, ceil_y + 4, ridge_z, _b(trim_log_x), "frame_roof")
        elif roof_type == "elven":
            # Swept concave upturned eaves + dramatic high ridge peak
            for step in range(half_d + 1):
                lift = 0 if step <= 1 else (step - 1) + (1 if step >= half_d - 1 else 0)
                ry = ceil_y + lift
                zn = ridge_z - half_d + step
                zs = ridge_z + half_d - step
                if step == half_d:
                    g.set(x, ry, ridge_z, _b(trim_log_x if is_trim else f"{sl_name}[type=bottom]"), "frame_roof")
                    if is_trim:
                        g.set(x, ry + 1, ridge_z, _b(f"{trim_sl_sn}[type=bottom]"), "frame_roof")
                else:
                    g.set(x, ry, zn, _b(f"{st_name}[facing=south,half=bottom]"), "frame_roof")
                    g.set(x, ry, zs, _b(f"{st_name}[facing=north,half=bottom]"), "frame_roof")
                    if not is_trim and step >= 1:
                        g.set(x, ry - 1, zn, _b(f"{st_name}[facing=north,half=top]"), "frame_roof")
                        g.set(x, ry - 1, zs, _b(f"{st_name}[facing=south,half=top]"), "frame_roof")
        else:
            for step in range(half_d + 1):
                ry = ceil_y + step
                zn = ridge_z - half_d + step
                zs = ridge_z + half_d - step
                if step == half_d:
                    g.set(x, ry, ridge_z, _b(f"{sl_name}[type=bottom]"), "frame_roof")
                    g.set(x, ry - 1, ridge_z, _b(trim_log_x), "frame_roof")
                else:
                    g.set(x, ry, zn, _b(f"{st_name}[facing=south,half=bottom]"), "frame_roof")
                    g.set(x, ry, zs, _b(f"{st_name}[facing=north,half=bottom]"), "frame_roof")
                    if not is_trim and step >= 1:
                        g.set(x, ry - 1, zn, _b(f"{st_name}[facing=north,half=top]"), "frame_roof")
                        g.set(x, ry - 1, zs, _b(f"{st_name}[facing=south,half=top]"), "frame_roof")

    # Fill gable triangles at hx0 and hx1
    for gx in (hx0, hx1):
        for step in range(1, half_d):
            ry = ceil_y + step
            for gz in range(ridge_z - half_d + step + 1, ridge_z + half_d - step):
                g.set(gx, ry, gz, _pick(("calcite", "diorite"), gx, ry, gz, seed + 41), "wall")
        g.set(gx, ceil_y + 2, ridge_z, _b("glass_pane"), "accent")

    # Dormer(s) on south slope
    dormer_xs = [h_cx - 2, h_cx + 2] if extra_w >= 2 else [h_cx + (rng.choice([-1, 0, 1]) if roof_type == "gable" else 0)]
    for dcx in dormer_xs:
        dcx = max(hx0 + 2, min(hx1 - 2, dcx))
        for dx_d in (dcx - 1, dcx + 1):
            for y in (ceil_y + 1, ceil_y + 2):
                for z in (hz1 - 1, hz1):
                    g.set(dx_d, y, z, _b(planks_a), "wall")
        for z in (hz1 - 1, hz1):
            g.set(dcx - 1, ceil_y + 3, z, _b(f"{trim_st_sn}[facing=east,half=bottom]"), "frame_roof")
            g.set(dcx + 1, ceil_y + 3, z, _b(f"{trim_st_sn}[facing=west,half=bottom]"), "frame_roof")
            g.set(dcx, ceil_y + 3, z, _b(f"{trim_sl_sn}[type=bottom]"), "frame_roof")
        g.set(dcx, ceil_y + 1, hz1, _b(planks_a), "wall")
        g.set(dcx, ceil_y + 2, hz1, _b("glass_pane"), "accent")

    # Stone chimney rising on west wall (y=5 up; wooden stilt sits beneath at y=0..4!)
    ch_z = hz0 + 3
    ch_top = ceil_y + half_d + 1
    for y in range(deck_y, ch_top):
        g.set(hx0 - 1, y, ch_z, _pick(("cobbled_deepslate", "deepslate_bricks", "stone_bricks"), hx0 - 1, y, ch_z, seed + 53), "frame_roof")
    g.set(hx0 - 1, ch_top, ch_z, _b("campfire[facing=north,lit=true]"), "accent")
    for dx_t, dz_t, tf in ((1, 0, "east"), (-1, 0, "west"), (0, 1, "south"), (0, -1, "north")):
        tx, tz = hx0 - 1 + dx_t, ch_z + dz_t
        if 0 <= tx < W and 0 <= tz < L:
            g.set(tx, ch_top, tz, _b(f"{trap_sn}[facing={tf},half=bottom,open=true]"), "accent")

    # 7. Dense Atmospheric Fisherman Interior
    for x in range(h_cx - 1, h_cx + 3):
        for z in range(hz0 + 2, hz1 - 2):
            g.set(x, deck_y + 1, z, _b(f"{carp_a}_carpet" if (x + z) % 2 == 0 else f"{carp_b}_carpet"), "accent")

    _barrel(g, hx0 + 1, deck_y + 1, hz0 + 1, facing="up")
    _pot(g, hx0 + 1, deck_y + 2, hz0 + 1, "potted_fern")
    _barrel(g, hx0 + 1, deck_y + 1, hz0 + 2, facing="up")
    g.set(hx0 + 1, deck_y + 1, hz0 + 3, _b("smoker[facing=east,lit=true]"), "accent")
    g.set_block_entity(hx0 + 1, deck_y + 1, hz0 + 3, "minecraft:smoker", {})
    g.set(hx0 + 1, deck_y + 2, hz0 + 3, _b("campfire[facing=east,lit=true]"), "accent")
    g.set(hx0 + 1, deck_y + 3, hz0 + 3, _b("deepslate_brick_slab[type=bottom]"), "frame_roof")
    g.set(hx0 + 1, deck_y + 1, hz0 + 4, _b("furnace[facing=east,lit=true]"), "accent")
    g.set_block_entity(hx0 + 1, deck_y + 1, hz0 + 4, "minecraft:furnace", {})
    _candle(g, hx0 + 1, deck_y + 2, hz0 + 4, color="white", candles=2, lit=True)
    g.set(hx0 + 1, deck_y + 1, hz0 + 5, _b("crafting_table"), "accent")
    g.set(hx0 + 1, deck_y + 1, hz1 - 2, _b(planks_a), "accent")
    _pot(g, hx0 + 1, deck_y + 2, hz1 - 2, "potted_azalea_bush")

    _bed(g, hx0 + 3, deck_y + 1, hz0 + 1, color=carp_a, facing="west")
    g.set(hx0 + 4, deck_y + 1, hz0 + 1, _b("bookshelf"), "accent")
    _lantern(g, hx0 + 4, deck_y + 2, hz0 + 1, hanging=False)
    _chest(g, hx0 + 5, deck_y + 1, hz0 + 1, facing="south")
    _barrel(g, hx0 + 6, deck_y + 1, hz0 + 1, facing="up")
    _pot(g, hx0 + 6, deck_y + 2, hz0 + 1, "potted_cornflower")
    g.set(hx1 - 2, deck_y + 1, hz0 + 1, _b("chiseled_bookshelf[facing=south]"), "accent")
    _urn_tree(g, hx1 - 1, deck_y + 1, hz0 + 1, leaves="flowering_azalea_leaves")

    _barrel(g, hx1 - 1, deck_y + 1, hz0 + 2, facing="up")
    _pot(g, hx1 - 1, deck_y + 2, hz0 + 2, "potted_poppy")
    _chest(g, hx1 - 1, deck_y + 1, hz0 + 3, facing="west")
    g.set(hx1 - 1, deck_y + 1, hz0 + 4, _b("cartography_table"), "accent")
    g.set(hx1 - 1, deck_y + 1, hz0 + 5, _b("water_cauldron[level=3]"), "accent")
    g.set(hx1 - 1, deck_y + 1, hz1 - 2, _b("bookshelf"), "accent")
    _candle(g, hx1 - 1, deck_y + 2, hz1 - 2, color="yellow", candles=3, lit=True)

    _barrel(g, hx0 + 1, deck_y + 1, hz1 - 1, facing="up")
    _lantern(g, hx0 + 1, deck_y + 2, hz1 - 1, hanging=False)
    g.set(hx0 + 2, deck_y + 1, hz1 - 1, _b(f"{roof_st_sn}[facing=north,half=bottom]"), "accent")
    g.set(h_cx + 2, deck_y + 1, hz1 - 1, _b(f"{roof_st_sn}[facing=north,half=bottom]"), "accent")
    _chest(g, hx1 - 2, deck_y + 1, hz1 - 1, facing="north")
    _urn_tree(g, hx1 - 1, deck_y + 1, hz1 - 1, leaves="spruce_leaves")

    g.set(h_cx, deck_y + 1, hz0 + 3, _b("cartography_table"), "accent")
    g.set(h_cx + 1, deck_y + 1, hz0 + 3, _b(f"{roof_sl_sn}[type=top]"), "accent")
    _candle(g, h_cx + 1, deck_y + 2, hz0 + 3, color="orange", candles=3, lit=True)
    g.set(h_cx, deck_y + 1, hz0 + 4, _b(f"{roof_st_sn}[facing=north,half=bottom]"), "accent")
    g.set(h_cx + 1, deck_y + 1, hz0 + 4, _b(f"{roof_st_sn}[facing=north,half=bottom]"), "accent")

    hut_rooms = [
        {"id": "hut_main", "role": "fishing_hut", "origin": [hx0, deck_y, hz0], "size": [hx1 - hx0 + 1, ceil_y - deck_y + 1, hz1 - hz0 + 1]},
    ]
    door_pt = (h_cx, hz1 + 6)
    norm, (min_x, min_y, min_z) = g.normalized()
    door_pt = (door_pt[0] - min_x, door_pt[1] - min_z)
    adj_rooms = [
        {"id": r["id"], "role": r["role"], "origin": [r["origin"][0] - min_x, r["origin"][1] - min_y, r["origin"][2] - min_z], "size": list(r["size"])}
        for r in hut_rooms
    ]
    _, _, _, rmx, _rmy, rmz = norm.bounds()
    if chimney_side == "east":
        norm = _flip_x_grid(norm, rmx + 1)
        door_pt = (rmx - door_pt[0], door_pt[1])
        adj_rooms = [
            {"id": r["id"], "role": r["role"], "origin": [rmx - (r["origin"][0] + r["size"][0] - 1), r["origin"][1], r["origin"][2]], "size": list(r["size"])}
            for r in adj_rooms
        ]
    if rot_steps:
        _, _, _, rmx2, _rmy2, rmz2 = norm.bounds()
        norm = v5.transform_grid(norm, VoxelGrid, rotate_deg=rot_deg)
        door_pt = sa._rotate_local_point(door_pt[0], door_pt[1], rmx2, rmz2, rot_steps)
        adj_rooms = [_rotate_room_dict(r, rmx2, rmz2, rot_steps) for r in adj_rooms]

    meta = _meta(
        "fishing_hut", norm, "Riverside Fishing Hut", seed, style, variant,
        waterline_y=water_y,
        door_local=door_pt,
        foundation_palette=[f"stripped_{main_wood}_log", f"{trim_wood}_log"],
        rooms=adj_rooms,
    )
    meta["hut_roof_type"] = roof_type
    meta["hut_chimney_side"] = chimney_side
    meta["hut_pier_side"] = sa.ROT_STEPS_TO_FACING[rot_steps]
    meta["hut_size_xz"] = [hx1 - hx0 + 1, hz1 - hz0 + 1]
    meta["hut_awning"] = has_awning
    wl_norm = int(meta.get("waterline_y", water_y))
    _fill_underwater_air(norm, wl_norm, w=meta["size"][0], l=meta["size"][2], exterior_only=False)
    meta["block_count"] = len(norm.blocks)
    return norm, meta


# ---------------------------------------------------------------------------
# Public Builder Registry
# ---------------------------------------------------------------------------

_BUILDERS = {
    "tent": _build_tent,
    "raft": _build_raft,
    "camp": _build_camp,
    "ship": _build_ship,
    "outpost": _build_outpost,
    "watchtower": _build_watchtower,
    "warehouse": _build_warehouse,
    "church": _build_church,
    "manor": _build_manor,
    "castle": _build_castle,
    "palace": _build_palace,
    "citadel": _build_citadel,
    "khrushchyovka": _build_khrushchyovka,
    "fishing_hut": _build_fishing_hut,
}


def _make_vision_adapter(grid: VoxelGrid, meta: Dict[str, Any]) -> Any:
    volumes: Dict[str, Dict[str, Any]] = {}
    for rm in meta.get("rooms", []):
        volumes[rm["id"]] = {
            "role": rm["role"],
            "origin": list(rm["origin"]),
            "size": list(rm["size"]),
        }
    return SimpleNamespace(
        grid=grid,
        volumes=volumes,
        bp={"name": meta.get("name", meta.get("archetype", "Structure")), "style": meta.get("style", "medieval")},
    )


def _is_door_jamb_solid(blk: Block, door_short: str) -> bool:
    sn = blk.short_name
    if sn in ("air", "cave_air", "void_air"):
        return False
    if sn == door_short:
        return True
    non_jamb = (
        "_carpet", "_button", "_pressure_plate", "torch", "lantern", "_banner",
        "_sign", "_sapling", "vine", "rail", "poppy", "dandelion", "_flower",
        "grass", "fern", "ladder", "candle", "flower_pot", "potted_",
    )
    if any(tok in sn for tok in non_jamb):
        return False
    return True


_SEABED_BLOCK_NAMES: Set[str] = {
    "dirt", "coarse_dirt", "rooted_dirt", "grass_block", "podzol", "mycelium",
    "mud", "clay", "sand", "red_sand", "gravel", "stone", "cobblestone",
    "mossy_cobblestone", "deepslate", "cobbled_deepslate", "deepslate_bricks",
    "andesite", "granite", "diorite", "tuff", "prismarine", "dark_prismarine",
    "sandstone", "red_sandstone", "bedrock", "moss_block",
}


def _fill_underwater_air(
    grid: VoxelGrid,
    waterline_y: int,
    w: Optional[int] = None,
    l: Optional[int] = None,
    exterior_only: bool = False,
) -> int:
    """Fill air voxels from y=0 to waterline_y (inclusive) with pure minecraft:water[level=0].

    With exterior_only=True (for hollow hulls like ship/raft), BFS flood-fills only
    water reachable from the horizontal perimeter so ship interiors stay dry.
    """
    if waterline_y < 0 or not grid.blocks:
        return 0
    x0, y0, z0, x1, _y1, z1 = grid.bounds()
    lo_x, hi_x = (0, w - 1) if w is not None else (x0, x1)
    lo_z, hi_z = (0, l - 1) if l is not None else (z0, z1)
    lo_y = min(0, y0)
    water_blk = _b("water[level=0]")
    filled = 0

    def _is_air_at(x: int, y: int, z: int) -> bool:
        if not grid.has(x, y, z):
            return True
        return grid.get(x, y, z).short_name in ("air", "cave_air", "void_air")

    if exterior_only:
        from collections import deque
        q: deque = deque()
        visited: Set[Tuple[int, int, int]] = set()
        for y in range(lo_y, waterline_y + 1):
            for x in range(lo_x, hi_x + 1):
                for z in (lo_z, hi_z):
                    if (x, y, z) not in visited and _is_air_at(x, y, z):
                        visited.add((x, y, z))
                        q.append((x, y, z))
            for z in range(lo_z, hi_z + 1):
                for x in (lo_x, hi_x):
                    if (x, y, z) not in visited and _is_air_at(x, y, z):
                        visited.add((x, y, z))
                        q.append((x, y, z))
        while q:
            cx, cy, cz = q.popleft()
            grid.set(cx, cy, cz, water_blk, "water")
            filled += 1
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nx, ny, nz = cx + dx, cy + dy, cz + dz
                if lo_x <= nx <= hi_x and lo_y <= ny <= waterline_y and lo_z <= nz <= hi_z:
                    if (nx, ny, nz) not in visited and _is_air_at(nx, ny, nz):
                        visited.add((nx, ny, nz))
                        q.append((nx, ny, nz))
    else:
        for y in range(lo_y, waterline_y + 1):
            for x in range(lo_x, hi_x + 1):
                for z in range(lo_z, hi_z + 1):
                    if _is_air_at(x, y, z):
                        grid.set(x, y, z, water_blk, "water")
                        filled += 1
    return filled


def _is_player_passable(blk: Block) -> bool:
    sn = blk.short_name
    if sn in ("air", "cave_air", "void_air", "ladder", "vine", "cobweb", "short_grass", "fern", "dead_bush", "snow"):
        return True
    if sn.endswith(("_carpet", "_door", "_banner", "_wall_banner", "_sign", "_wall_sign", "_torch", "_candle", "_button", "_pressure_plate")):
        return True
    if sn.endswith("_trapdoor") and dict(blk.props).get("open") == "true":
        return True
    return False


def _is_player_support(blk: Block) -> bool:
    sn = blk.short_name
    if sn == "ladder":
        return True
    return not _is_player_passable(blk)


def _check_watchtower_reachability(grid: VoxelGrid, meta: Dict[str, Any]) -> Dict[str, Any]:
    """3D BFS verifying a 2-block-tall player can walk/climb from the doorway to every room and the top platform."""
    from collections import deque

    sw, sh, sl = [int(v) for v in meta["size"]]
    anchor_y = int(meta.get("paste_anchor_y", 0))
    dx_door, dz_door = [int(v) for v in meta.get("door_local", [sw // 2, sl - 1])]
    start = (dx_door, anchor_y + 1, dz_door)

    def _valid(x: int, y: int, z: int) -> bool:
        if not (0 <= x < sw and 0 <= y < sh - 1 and 0 <= z < sl):
            return False
        feet = grid.get(x, y, z)
        head = grid.get(x, y + 1, z)
        if not (_is_player_passable(feet) and _is_player_passable(head)):
            return False
        if feet.short_name == "ladder":
            return True
        if y == 0:
            return False
        return _is_player_support(grid.get(x, y - 1, z))

    visited: Set[Tuple[int, int, int]] = set()
    if _valid(*start):
        q: deque = deque([start])
        visited.add(start)
        while q:
            cx, cy, cz = q.popleft()
            cur = grid.get(cx, cy, cz)
            # Horizontal walk + 1-block jump + up to 2-block drop
            for ddx, ddz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, nz = cx + ddx, cz + ddz
                if (nx, cy, nz) not in visited and _valid(nx, cy, nz):
                    visited.add((nx, cy, nz))
                    q.append((nx, cy, nz))
                if cy + 2 < sh and _is_player_passable(grid.get(cx, cy + 2, cz)):
                    if (nx, cy + 1, nz) not in visited and _valid(nx, cy + 1, nz):
                        visited.add((nx, cy + 1, nz))
                        q.append((nx, cy + 1, nz))
                for drop in (1, 2):
                    ny = cy - drop
                    if ny >= 0 and (nx, ny, nz) not in visited and _valid(nx, ny, nz):
                        if all(_is_player_passable(grid.get(nx, yy, nz)) for yy in range(ny, cy + 2)):
                            visited.add((nx, ny, nz))
                            q.append((nx, ny, nz))
            # Vertical ladder climb
            if cur.short_name == "ladder":
                if (cx, cy + 1, cz) not in visited and _valid(cx, cy + 1, cz):
                    visited.add((cx, cy + 1, cz))
                    q.append((cx, cy + 1, cz))
                if (cx, cy - 1, cz) not in visited and _valid(cx, cy - 1, cz):
                    visited.add((cx, cy - 1, cz))
                    q.append((cx, cy - 1, cz))

    rooms = meta.get("rooms", [])
    zones: Dict[str, bool] = {}
    for rm in rooms:
        ox, oy, oz = [int(v) for v in rm["origin"]]
        rx, ry, rz = [int(v) for v in rm["size"]]
        zones[str(rm["id"])] = any(
            (ox + 1 <= x <= ox + rx - 2)
            and (oz + 1 <= z <= oz + rz - 2)
            and (oy + 1 <= y <= oy + ry - 1)
            for (x, y, z) in visited
        )
    if rooms:
        top_floor_y = max(int(rm["origin"][1]) + int(rm["size"][1]) for rm in rooms)
        min_x = min(int(rm["origin"][0]) for rm in rooms)
        max_x = max(int(rm["origin"][0]) + int(rm["size"][0]) - 1 for rm in rooms)
        min_z = min(int(rm["origin"][2]) for rm in rooms)
        max_z = max(int(rm["origin"][2]) + int(rm["size"][2]) - 1 for rm in rooms)
        zones["top_platform"] = any(
            y == top_floor_y + 1 and min_x <= x <= max_x and min_z <= z <= max_z
            for (x, y, z) in visited
        )

    door_at_y1 = False
    for ddx, ddz in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        cand = grid.get(dx_door + ddx, anchor_y + 1, dz_door + ddz)
        if cand.short_name.endswith("_door") and dict(cand.props).get("half") == "lower":
            door_at_y1 = True
            break

    # Verify strictly 1x1 ladder hatch opening on Floor 2 and Top Platform (extra_floor_holes == 0)
    extra_floor_holes = 0
    floor_hole_counts: Dict[str, int] = {}
    for rm in rooms:
        ox, oy, oz = [int(v) for v in rm["origin"]]
        rx, ry, rz = [int(v) for v in rm["size"]]
        fy = oy + ry
        open_cells = 0
        for x in range(ox + 1, ox + rx - 1):
            for z in range(oz + 1, oz + rz - 1):
                blk = grid.get(x, fy, z)
                if blk.short_name == "ladder" or not _is_player_support(blk):
                    open_cells += 1
        floor_hole_counts[f"{rm['id']}_ceiling_y{fy}"] = open_cells
        if open_cells > 1:
            extra_floor_holes += open_cells - 1
    return {
        "ok": bool(zones) and all(zones.values()) and door_at_y1 and extra_floor_holes == 0,
        "start": list(start),
        "door_at_y1": door_at_y1,
        "visited_cells": len(visited),
        "zones": zones,
        "extra_floor_holes": extra_floor_holes,
        "floor_hole_counts": floor_hole_counts,
    }


def audit_structure(grid: VoxelGrid, meta: Dict[str, Any]) -> Dict[str, Any]:
    """Static QA for glass panes/bars connectivity, gapped doors, water integrity, and AI Vision interior score."""
    dirs = ("north", "south", "east", "west")
    disc_panes: List[List[int]] = []
    gapped_doors: List[List[int]] = []

    for (x, y, z), blk in grid.blocks.items():
        sn = blk.short_name
        props = dict(blk.props)
        if sn.endswith("_pane") or sn == "iron_bars":
            if not any(props.get(d) == "true" for d in dirs):
                disc_panes.append([x, y, z])
        elif sn.endswith("_door") and props.get("half") == "lower":
            facing = props.get("facing", "south")
            offs = ((-1, 0), (1, 0)) if facing in ("north", "south") else ((0, -1), (0, 1))
            gap = False
            for dx, dz in offs:
                nb_lo = grid.get(x + dx, y, z + dz)
                nb_hi = grid.get(x + dx, y + 1, z + dz)
                if not _is_door_jamb_solid(nb_lo, sn) or not _is_door_jamb_solid(nb_hi, sn):
                    gap = True
                    break
            if not gap and not _is_door_jamb_solid(grid.get(x, y + 2, z), "__none__"):
                gap = True
            if gap:
                gapped_doors.append([x, y, z])

    underwater_air_count: Optional[int] = None
    seabed_blocks: Optional[int] = None
    if meta.get("placement") == "water":
        wl = int(meta.get("waterline_y", 0))
        sw, _sh, sl = meta["size"]
        ua = 0
        for y in range(0, wl + 1):
            for x in range(0, sw):
                for z in range(0, sl):
                    if not grid.has(x, y, z) or grid.get(x, y, z).short_name in ("air", "cave_air", "void_air"):
                        ua += 1
        sb = sum(
            1 for (x, y, z), blk in grid.blocks.items()
            if y <= wl and blk.short_name in _SEABED_BLOCK_NAMES
        )
        underwater_air_count = ua
        seabed_blocks = sb

    rooms = meta.get("rooms", [])
    critique: Optional[Dict[str, Any]] = None
    iv_score: Optional[float] = None
    iv_grade: Optional[str] = None
    if rooms:
        adapter = _make_vision_adapter(grid, meta)
        critique = v15.critique_interiors(adapter)
        iv_score = float(critique["average_interior_score"])
        iv_grade = str(critique["interior_grade"])

    water_ok = True
    if meta.get("archetype") == "fishing_hut":
        water_ok = (underwater_air_count == 0) and (seabed_blocks == 0)

    reachability: Optional[Dict[str, Any]] = None
    reachability_ok = True
    if meta.get("archetype") == "watchtower" and meta.get("rooms"):
        reachability = _check_watchtower_reachability(grid, meta)
        reachability_ok = bool(reachability["ok"])

    qa_ok = (
        (len(disc_panes) == 0)
        and (len(gapped_doors) == 0)
        and (iv_score is None or iv_score >= 70.0)
        and water_ok
        and reachability_ok
    )
    return {
        "disconnected_panes_count": len(disc_panes),
        "disconnected_panes_sample": disc_panes[:10],
        "gapped_doors_count": len(gapped_doors),
        "gapped_doors_sample": gapped_doors[:10],
        "underwater_air_count": underwater_air_count,
        "seabed_blocks": seabed_blocks,
        "interior_vision_score": iv_score,
        "interior_grade": iv_grade,
        "rooms_evaluated": len(critique["rooms"]) if critique else 0,
        "interior_vision_critique": critique,
        "reachability_ok": reachability_ok,
        "reachability": reachability,
        "qa_status": "PASS" if qa_ok else "FAIL",
    }


_POI_TIER_MAP: Dict[str, str] = {
    "tent": "micro",
    "raft": "micro",
    "camp": "micro",
    "fishing_hut": "micro",
    "watchtower": "micro",
    "outpost": "medium",
    "warehouse": "medium",
    "church": "medium",
    "manor": "medium",
    "ship": "medium",
    "khrushchyovka": "medium",
    "castle": "major",
    "palace": "major",
    "citadel": "major",
}

_DEFAULT_BIOME_TAGS: Dict[str, List[str]] = {
    "tent": ["plains", "forest", "taiga", "savanna"],
    "camp": ["plains", "forest", "taiga"],
    "raft": ["river", "ocean", "coastal", "swamp"],
    "ship": ["ocean", "coastal", "deep_ocean"],
    "fishing_hut": ["river", "coastal", "swamp", "lake"],
    "outpost": ["plains", "forest", "taiga", "hills"],
    "watchtower": ["plains", "forest", "taiga", "hills"],
    "warehouse": ["plains", "coastal", "river", "forest"],
    "church": ["plains", "forest", "taiga"],
    "manor": ["plains", "forest", "meadow"],
    "castle": ["plains", "hills", "taiga", "forest"],
    "palace": ["plains", "meadow", "coastal"],
    "citadel": ["hills", "mountain", "taiga", "basalt"],
    "khrushchyovka": ["plains", "urban", "taiga"],
}

_BIOME_TAG_OVERRIDES: Dict[str, Dict[str, List[str]]] = {
    "desert": {
        "land": ["desert", "badlands", "savanna"],
        "water": ["desert", "river", "coastal"],
    },
    "taiga": {
        "land": ["taiga", "old_growth_taiga", "forest"],
        "water": ["taiga", "river", "coastal"],
    },
    "swamp": {
        "land": ["swamp", "mangrove_swamp", "marsh"],
        "water": ["swamp", "mangrove_swamp", "river"],
    },
    "snowy": {
        "land": ["snowy_plains", "snowy_taiga", "frozen_peaks"],
        "water": ["frozen_river", "cold_ocean", "snowy_beach"],
    },
}

_NON_FOUNDATION_BLOCKS: Set[str] = {
    "air", "cave_air", "void_air", "water", "lava",
    "short_grass", "tall_grass", "fern", "large_fern", "dead_bush",
    "poppy", "dandelion", "cornflower", "oxeye_daisy", "azure_bluet", "allium",
    "rose_bush", "peony", "lilac", "sunflower", "vine", "cobweb", "snow",
    "torch", "wall_torch", "soul_torch", "lantern", "soul_lantern",
    "campfire", "soul_campfire", "ladder", "candle", "flower_pot",
    "oak_sapling", "spruce_sapling", "birch_sapling", "acacia_sapling", "dark_oak_sapling",
    "oak_leaves", "spruce_leaves", "birch_leaves", "acacia_leaves", "dark_oak_leaves",
    "mangrove_leaves", "azalea_leaves", "flowering_azalea_leaves",
}

_WOOD_FAMILY_SUFFIXES: Tuple[str, ...] = (
    "_log", "_wood", "_planks", "_stairs", "_slab", "_fence", "_fence_gate",
    "_door", "_trapdoor", "_button", "_pressure_plate", "_sign", "_wall_sign",
    "_hanging_sign", "_wall_hanging_sign", "_leaves",
)

_RUIN_PROTECTED_SUBSTRINGS: Tuple[str, ...] = (
    "_door", "chest", "barrel", "_bed", "ladder", "bell", "water", "lava",
    "campfire", "lantern", "torch", "_sign", "_banner", "decorated_pot",
    "potted_", "bookshelf", "furnace", "crafting_table", "anvil", "lectern",
    "cauldron", "candle", "flower_pot", "_pane", "iron_bars",
)

_NON_SNOW_SUBSTRINGS: Tuple[str, ...] = (
    "_stairs", "_slab", "_door", "_trapdoor", "_fence", "_wall", "_pane",
    "iron_bars", "ladder", "lantern", "torch", "campfire", "chest", "barrel",
    "_bed", "_sign", "_banner", "_carpet", "_button", "_pressure_plate",
    "glass", "ice", "water", "lava", "candle", "pot", "grass", "fern",
    "poppy", "dandelion", "vine", "cobweb", "snow", "bell", "anvil",
    "chain", "rail", "leaves", "dead_bush", "sapling", "flower",
)


def _biome_tags_for(archetype: str, placement: str, biome: str) -> List[str]:
    if biome in _BIOME_TAG_OVERRIDES:
        return list(_BIOME_TAG_OVERRIDES[biome][placement])
    return list(_DEFAULT_BIOME_TAGS.get(archetype, ["plains", "forest"]))


def _extract_loot_spots(grid: VoxelGrid, meta: Dict[str, Any], paste_anchor_y: int) -> List[Dict[str, Any]]:
    poi_tier = str(meta.get("poi_tier", _POI_TIER_MAP.get(meta.get("archetype", ""), "micro")))
    base_tier = {"micro": 1, "medium": 2, "major": 3}.get(poi_tier, 1)
    h = int(meta["size"][1])
    arch = str(meta.get("archetype", ""))
    spots: List[Dict[str, Any]] = []
    for (x, y, z), blk in sorted(grid.blocks.items()):
        sn = blk.short_name
        if sn not in ("chest", "barrel"):
            continue
        rel_y = y - paste_anchor_y
        if rel_y >= max(8, int(h * 0.58)) or (arch == "watchtower" and rel_y >= 6):
            zone = "tower"
        elif rel_y >= 4:
            zone = "upper"
        else:
            zone = "ground"
        if zone == "tower":
            tier = min(3, base_tier + 1)
        elif zone == "ground" and sn == "barrel" and base_tier > 1:
            tier = base_tier - 1
        elif zone == "upper" and sn == "chest" and base_tier == 1:
            tier = 2
        else:
            tier = base_tier
        spots.append({"pos": [x, y, z], "block": sn, "tier": tier, "zone": zone})
    return spots


def _apply_foundation_skirt(grid: VoxelGrid, meta: Dict[str, Any], skirt: int, seed: int) -> int:
    """Shift a land structure upward by `skirt` blocks and build a solid stone/deepslate skirt beneath its footprint."""
    if skirt <= 0 or meta.get("placement") != "land" or not grid.blocks:
        return 0
    old_blocks = dict(grid.blocks)
    old_roles = dict(grid.roles)
    old_bes = {k: {"id": v.get("id", ""), "data": dict(v.get("data", {}))} for k, v in grid.block_entities.items()}
    grid.blocks.clear()
    grid.roles.clear()
    grid.block_entities.clear()
    for (x, y, z), blk in old_blocks.items():
        grid.blocks[(x, y + skirt, z)] = blk
        grid.roles[(x, y + skirt, z)] = old_roles.get((x, y, z), "wall")
    for (x, y, z), be in old_bes.items():
        grid.block_entities[(x, y + skirt, z)] = be
    for rm in meta.get("rooms", []):
        rm["origin"][1] = int(rm["origin"][1]) + skirt

    support_xz: Set[Tuple[int, int]] = set()
    for (x, y, z), blk in grid.blocks.items():
        if y != skirt:
            continue
        sn = blk.short_name
        if sn in _NON_FOUNDATION_BLOCKS or sn.endswith("_carpet") or sn.endswith("_button") or sn.endswith("_pressure_plate") or sn.endswith("_banner") or sn.endswith("_sign") or sn.startswith("potted_"):
            continue
        support_xz.add((x, z))

    if not support_xz:
        # Fallback: derive footprint from lowest solid blocks near skirt level.
        for (x, y, z), blk in grid.blocks.items():
            if skirt <= y <= skirt + 1 and blk.short_name not in _NON_FOUNDATION_BLOCKS:
                support_xz.add((x, z))

    skirt_pal_hi = ("cobbled_deepslate", "deepslate_bricks", "stone_bricks", "andesite")
    skirt_pal_lo = ("cobbled_deepslate", "deepslate", "deepslate_bricks")
    for (x, z) in support_xz:
        for y in range(0, skirt):
            pal = skirt_pal_lo if y < max(1, skirt // 2) else skirt_pal_hi
            grid.blocks[(x, y, z)] = _pick(pal, x, y, z, seed + 1901)
            grid.roles[(x, y, z)] = "foundation"

    meta["skirt"] = skirt
    _, _, _, mx, my, mz = grid.bounds()
    meta["size"] = [mx + 1, my + 1, mz + 1]
    meta["block_count"] = len(grid.blocks)
    return skirt


def _swap_wood_species(sn: str, src_prefix: str, dst_prefix: str) -> Optional[str]:
    if sn.startswith(f"stripped_{src_prefix}_"):
        rest = sn[len(f"stripped_{src_prefix}"):]
        if rest in _WOOD_FAMILY_SUFFIXES:
            return f"stripped_{dst_prefix}{rest}"
    if sn.startswith(f"{src_prefix}_"):
        rest = sn[len(src_prefix):]
        if rest in _WOOD_FAMILY_SUFFIXES:
            return f"{dst_prefix}{rest}"
    return None


def _apply_biome_skin(grid: VoxelGrid, biome: str, seed: int, paste_anchor_y: int) -> None:
    """Recolor wood/stone/foliage for a target biome while preserving valid block-state properties."""
    b = str(biome or "default").strip().lower()
    if b == "default":
        return
    if b not in ("desert", "taiga", "swamp", "snowy"):
        raise ValueError(f"Unsupported biome '{biome}'. Choose from: default, desert, taiga, swamp, snowy")

    desert_soft = ("sandstone", "smooth_sandstone")
    desert_brick = ("cut_sandstone", "sandstone", "smooth_sandstone")
    taiga_stone = ("deepslate_bricks", "cobbled_deepslate")
    swamp_stone = ("mud_bricks", "mossy_cobblestone", "mossy_stone_bricks")
    snowy_stone = ("deepslate_bricks", "cobbled_deepslate", "deepslate")

    soft_stone = {"stone", "andesite", "cobblestone", "mossy_cobblestone", "gravel", "tuff"}
    brick_stone = {
        "stone_bricks", "chiseled_stone_bricks", "cracked_stone_bricks", "mossy_stone_bricks",
        "deepslate_bricks", "polished_deepslate", "cobbled_deepslate", "deepslate_tiles",
        "deepslate", "polished_blackstone_bricks", "blackstone", "bricks",
    }
    stone_stairs = {
        "stone_brick_stairs", "cobblestone_stairs", "mossy_cobblestone_stairs",
        "deepslate_brick_stairs", "cobbled_deepslate_stairs", "deepslate_tile_stairs",
        "polished_deepslate_stairs", "polished_blackstone_brick_stairs", "andesite_stairs",
    }
    stone_slabs = {
        "stone_brick_slab", "cobblestone_slab", "mossy_cobblestone_slab",
        "deepslate_brick_slab", "cobbled_deepslate_slab", "deepslate_tile_slab",
        "polished_deepslate_slab", "polished_blackstone_brick_slab", "andesite_slab",
    }
    stone_walls = {
        "stone_brick_wall", "cobblestone_wall", "mossy_cobblestone_wall",
        "deepslate_brick_wall", "cobbled_deepslate_wall", "deepslate_tile_wall",
        "polished_deepslate_wall", "polished_blackstone_brick_wall", "andesite_wall",
    }

    updates: Dict[Tuple[int, int, int], Block] = {}
    for (x, y, z), blk in grid.blocks.items():
        sn = blk.short_name
        if sn in ("water", "lava", "air", "chest", "barrel") or sn.endswith("_bed") or sn.endswith("_pane") or sn == "iron_bars":
            continue

        new_blk: Optional[Block] = None
        if b == "desert":
            if sn in soft_stone:
                new_blk = _pick(desert_soft, x, y, z, seed + 17)
            elif sn in ("chiseled_deepslate", "chiseled_polished_blackstone"):
                new_blk = _b("chiseled_sandstone")
            elif sn in brick_stone:
                new_blk = _pick(desert_brick, x, y, z, seed + 23)
            elif sn in stone_stairs:
                new_blk = Block("minecraft:sandstone_stairs", blk.props)
            elif sn in stone_slabs:
                new_blk = Block("minecraft:sandstone_slab", blk.props)
            elif sn in stone_walls:
                new_blk = Block("minecraft:sandstone_wall", blk.props)
            elif sn in ("grass_block", "podzol", "moss_block", "coarse_dirt", "dirt"):
                new_blk = _b("sand")
            elif sn in ("short_grass", "fern"):
                new_blk = _b("dead_bush")
            elif sn in ("tall_grass", "large_fern"):
                new_blk = AIR
            elif sn == "spruce_planks":
                new_blk = Block("minecraft:birch_planks", blk.props)
            else:
                ws = _swap_wood_species(sn, "spruce", "acacia")
                if ws is not None:
                    new_blk = Block(f"minecraft:{ws}", blk.props)

        elif b == "taiga":
            if sn in soft_stone or sn in brick_stone:
                new_blk = _pick(taiga_stone, x, y, z, seed + 31)
            elif sn in stone_stairs:
                new_blk = Block("minecraft:deepslate_brick_stairs", blk.props)
            elif sn in stone_slabs:
                new_blk = Block("minecraft:cobbled_deepslate_slab", blk.props)
            elif sn in stone_walls:
                new_blk = Block("minecraft:deepslate_brick_wall", blk.props)
            elif sn in ("grass_block", "sand", "dirt"):
                new_blk = _b("podzol")
            else:
                for src in ("oak", "birch", "acacia"):
                    ws = _swap_wood_species(sn, src, "spruce")
                    if ws is not None:
                        new_blk = Block(f"minecraft:{ws}", blk.props)
                        break

        elif b == "swamp":
            if sn in ("cobblestone", "cobbled_deepslate", "mossy_cobblestone"):
                new_blk = _pick(("mossy_cobblestone", "mud_bricks"), x, y, z, seed + 41)
            elif sn in soft_stone or sn in brick_stone:
                if y <= paste_anchor_y + 1 and _h3(x, y, z, seed + 43) < 0.22:
                    new_blk = _b("moss_block")
                else:
                    new_blk = _pick(swamp_stone, x, y, z, seed + 47)
            elif sn in stone_stairs:
                new_blk = Block("minecraft:mud_brick_stairs" if "brick" in sn else "minecraft:mossy_cobblestone_stairs", blk.props)
            elif sn in stone_slabs:
                new_blk = Block("minecraft:mud_brick_slab" if "brick" in sn else "minecraft:mossy_cobblestone_slab", blk.props)
            elif sn in stone_walls:
                new_blk = Block("minecraft:mud_brick_wall" if "brick" in sn else "minecraft:mossy_cobblestone_wall", blk.props)
            elif sn == "grass_block":
                new_blk = _pick(("moss_block", "moss_block", "grass_block"), x, y, z, seed + 53)
            else:
                for src, dst in (("spruce", "dark_oak"), ("birch", "dark_oak"), ("oak", "mangrove"), ("acacia", "mangrove")):
                    ws = _swap_wood_species(sn, src, dst)
                    if ws is not None:
                        new_blk = Block(f"minecraft:{ws}", blk.props)
                        break

        elif b == "snowy":
            if sn in soft_stone or sn in brick_stone:
                new_blk = _pick(snowy_stone, x, y, z, seed + 61)
            elif sn in stone_stairs:
                new_blk = Block("minecraft:deepslate_brick_stairs", blk.props)
            elif sn in stone_slabs:
                new_blk = Block("minecraft:cobbled_deepslate_slab", blk.props)
            elif sn in stone_walls:
                new_blk = Block("minecraft:deepslate_brick_wall", blk.props)
            else:
                for src in ("oak", "birch", "acacia"):
                    ws = _swap_wood_species(sn, src, "spruce")
                    if ws is not None:
                        new_blk = Block(f"minecraft:{ws}", blk.props)
                        break

        if new_blk is not None:
            updates[(x, y, z)] = new_blk

    for pos, blk in updates.items():
        if blk == AIR:
            grid.set(pos[0], pos[1], pos[2], AIR)
        else:
            grid.blocks[pos] = blk

    if b == "snowy" and grid.blocks:
        # Collect door coordinates so snow never piles in front of doorways.
        door_clear: Set[Tuple[int, int]] = set()
        for (x, y, z), blk in grid.blocks.items():
            if blk.short_name.endswith("_door"):
                for dx in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        door_clear.add((x + dx, z + dz))
        snow_add: List[Tuple[int, int, int, Block]] = []
        for (x, y, z), blk in grid.blocks.items():
            if (x, y + 1, z) in grid.blocks:
                continue
            if (x, z) in door_clear:
                continue
            sn = blk.short_name
            if any(tok in sn for tok in _NON_SNOW_SUBSTRINGS) or sn.startswith("potted_"):
                continue
            # Require open sky above so snow doesn't spawn inside rooms.
            above_blocked = False
            for cy in range(y + 1, y + 20):
                if (x, cy, z) in grid.blocks:
                    above_blocked = True
                    break
            if above_blocked:
                continue
            layers = 2 if _h3(x, y, z, seed + 79) > 0.72 else 1
            snow_add.append((x, y + 1, z, _b(f"snow[layers={layers}]")))
        for x, y, z, sblk in snow_add:
            grid.set(x, y, z, sblk, "accent")


def _apply_ruined_weathering(grid: VoxelGrid, ruined: float, seed: int, paste_anchor_y: int) -> None:
    """Subtly age and partially breach a structure while protecting doors, jambs, storage, ladders, panes, and water."""
    amt = max(0.0, min(0.45, float(ruined)))
    if amt <= 0.0 or not grid.blocks:
        return
    x0, y0, z0, x1, y1, z1 = grid.bounds()

    # Protected cells against hole-punching and rubble obstruction.
    protected: Set[Tuple[int, int, int]] = set()
    door_no_rubble: Set[Tuple[int, int]] = set()
    for (x, y, z), blk in grid.blocks.items():
        sn = blk.short_name
        if sn.endswith("_door"):
            if dict(blk.props).get("half") == "lower":
                for dx in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for dy in (-1, 0, 1, 2):
                            protected.add((x + dx, y + dy, z + dz))
            for dx in range(-2, 3):
                for dz in range(-2, 3):
                    door_no_rubble.add((x + dx, z + dz))
        elif sn.endswith("_pane") or sn == "iron_bars":
            protected.add((x, y, z))
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                protected.add((x + dx, y + dy, z + dz))
        elif any(tok in sn for tok in _RUIN_PROTECTED_SUBSTRINGS) or (x, y, z) in grid.block_entities:
            protected.add((x, y, z))
            protected.add((x, y - 1, z))

    # 1. Surface weathering (cracked / mossy / cobbled)
    has_sandstone = any("sandstone" in b.short_name for b in grid.blocks.values())
    has_deepslate = any("deepslate" in b.short_name for b in grid.blocks.values())
    for pos, blk in list(grid.blocks.items()):
        x, y, z = pos
        sn = blk.short_name
        if any(tok in sn for tok in _RUIN_PROTECTED_SUBSTRINGS) or pos in grid.block_entities:
            continue
        r = _h3(x, y, z, seed + 307)
        if r >= amt * 1.45:
            continue
        sub_r = _h3(x, y, z, seed + 311)
        new_name: Optional[str] = None
        if sn == "stone_bricks":
            new_name = "cracked_stone_bricks" if sub_r < 0.55 else ("mossy_stone_bricks" if sub_r < 0.85 else "cobblestone")
        elif sn == "deepslate_bricks":
            new_name = "cracked_deepslate_bricks" if sub_r < 0.65 else "cobbled_deepslate"
        elif sn == "deepslate_tiles":
            new_name = "cracked_deepslate_tiles" if sub_r < 0.70 else "cobbled_deepslate"
        elif sn == "polished_deepslate":
            new_name = "cobbled_deepslate"
        elif sn == "polished_blackstone_bricks":
            new_name = "cracked_polished_blackstone_bricks"
        elif sn == "stone":
            new_name = "cobblestone" if sub_r < 0.6 else "mossy_cobblestone"
        elif sn == "cobblestone":
            new_name = "mossy_cobblestone"
        elif sn == "andesite":
            new_name = "cobblestone" if sub_r < 0.5 else "mossy_cobblestone"
        elif sn == "sandstone":
            new_name = "cut_sandstone" if sub_r < 0.45 else ("smooth_sandstone" if sub_r < 0.8 else "chiseled_sandstone")
        elif sn == "cut_sandstone":
            new_name = "sandstone"
        elif sn == "mud_bricks":
            new_name = "mossy_cobblestone" if sub_r < 0.55 else "packed_mud"
        if new_name is not None:
            grid.blocks[pos] = _b(new_name)

    # 2. Small edge/roof/upper-wall breaches (avoid Swiss-cheese holes in 1-thick mid walls!)
    to_carve: List[Tuple[int, int, int]] = []
    breach_tokens = ("_stairs", "_slab", "_bricks", "_tiles", "cobblestone", "deepslate", "stone", "sandstone", "planks", "mud_bricks")
    upper_zone_y = max(paste_anchor_y + 4, y1 - max(6, int((y1 - paste_anchor_y) * 0.28)))
    for (x, y, z), blk in grid.blocks.items():
        if y < paste_anchor_y + 3 or (x, y, z) in protected:
            continue
        sn = blk.short_name
        if not any(tok in sn for tok in breach_tokens):
            continue
        # Don't drop fragile attachments sitting on top
        above = grid.blocks.get((x, y + 1, z))
        if above is not None and any(tok in above.short_name for tok in _RUIN_PROTECTED_SUBSTRINGS):
            continue
        n_air = (x, y, z - 1) not in grid.blocks
        s_air = (x, y, z + 1) not in grid.blocks
        e_air = (x + 1, y, z) not in grid.blocks
        w_air = (x - 1, y, z) not in grid.blocks
        h_air = int(n_air) + int(s_air) + int(e_air) + int(w_air)
        up_air = (x, y + 1, z) not in grid.blocks
        # Only erode exposed roof/crenellation edges, projecting corners (>=3 air), or upper parapet rims.
        is_opposite_wall = (n_air and s_air and not e_air and not w_air) or (e_air and w_air and not n_air and not s_air)
        if not (up_air and h_air >= 1) and h_air < 3:
            if y < upper_zone_y or is_opposite_wall or h_air < 2:
                continue
        if _h3(x, y, z, seed + 409) < amt * 0.36:
            to_carve.append((x, y, z))
    for x, y, z in to_carve:
        grid.set(x, y, z, AIR)

    # 3. Rare vines on exterior vertical walls (skip in arid sandstone builds; grow 1-2 block trails)
    if not has_sandstone:
        vine_dirs = ((1, 0, "east"), (-1, 0, "west"), (0, 1, "south"), (0, -1, "north"))
        vine_adds: List[Tuple[int, int, int, Block]] = []
        solid_wall_exclude = ("water", "lava", "vine", "cobweb", "_pane", "iron_bars", "_fence", "_wall", "_stairs", "_slab", "_door", "_trapdoor", "ladder", "leaves", "snow", "chest", "barrel", "_bed")
        for (x, y, z), blk in grid.blocks.items():
            if y < paste_anchor_y + 2:
                continue
            sn = blk.short_name
            if any(tok in sn for tok in solid_wall_exclude):
                continue
            for dx, dz, face in vine_dirs:
                vx, vz = x - dx, z - dz
                if not (x0 <= vx <= x1 and z0 <= vz <= z1):
                    continue
                if (vx, y, vz) in grid.blocks or (vx, vz) in door_no_rubble:
                    continue
                if _h3(vx, y, vz, seed + 503) < amt * 0.08:
                    vblk = _b(f"vine[{face}=true]")
                    vine_adds.append((vx, y, vz, vblk))
                    if y - 1 >= paste_anchor_y + 1 and (vx, y - 1, vz) not in grid.blocks:
                        vine_adds.append((vx, y - 1, vz, vblk))
        for x, y, z, vblk in vine_adds:
            if (x, y, z) not in grid.blocks:
                grid.set(x, y, z, vblk, "accent")

    # 4. Cobwebs in upper interior ceiling corners
    web_adds: List[Tuple[int, int, int]] = []
    for y in range(paste_anchor_y + 3, y1):
        for z in range(z0 + 1, z1):
            for x in range(x0 + 1, x1):
                if (x, y, z) in grid.blocks:
                    continue
                if (x, y + 1, z) not in grid.blocks:
                    continue
                ns = (x, y, z - 1) in grid.blocks
                ss = (x, y, z + 1) in grid.blocks
                es = (x + 1, y, z) in grid.blocks
                ws = (x - 1, y, z) in grid.blocks
                if (ns or ss) and (es or ws):
                    if _h3(x, y, z, seed + 607) < amt * 0.30:
                        web_adds.append((x, y, z))
    for x, y, z in web_adds:
        grid.set(x, y, z, _b("cobweb"), "accent")

    # 5. Small rubble piles at wall base
    if has_sandstone:
        rubble_opts = ("sandstone_slab[type=bottom]", "sandstone")
    elif has_deepslate:
        rubble_opts = ("cobbled_deepslate_slab[type=bottom]", "cobbled_deepslate")
    else:
        rubble_opts = ("cobblestone_slab[type=bottom]", "mossy_cobblestone")
    rubble_adds: List[Tuple[int, int, int, Block]] = []
    ry = paste_anchor_y + 1 if paste_anchor_y >= y0 and any((x, paste_anchor_y, z) in grid.blocks for x in range(x0, x1 + 1) for z in range(z0, z1 + 1)) else paste_anchor_y
    if ry > y0:
        for z in range(z0, z1 + 1):
            for x in range(x0, x1 + 1):
                if (x, ry, z) in grid.blocks or (x, z) in door_no_rubble:
                    continue
                below = grid.blocks.get((x, ry - 1, z))
                if below is None or any(tok in below.short_name for tok in ("water", "lava", "_slab", "_stairs", "leaves", "grass", "fern", "snow", "vine")):
                    continue
                h_solid = sum(1 for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (x + dx, ry, z + dz) in grid.blocks and grid.blocks[(x + dx, ry, z + dz)].short_name not in ("vine", "cobweb", "short_grass", "dead_bush"))
                if 1 <= h_solid <= 2 and _h3(x, ry, z, seed + 709) < amt * 0.28:
                    rubble_adds.append((x, ry, z, _pick(rubble_opts, x, ry, z, seed + 719)))
    for x, y, z, rblk in rubble_adds:
        grid.set(x, y, z, rblk, "accent")


def build_structure(
    archetype: str,
    seed: int = 42,
    style: str = "default",
    variant: Optional[str] = None,
    fill_underwater: Optional[bool] = None,
    biome: str = "default",
    ruined: float = 0.0,
    skirt: int = 0,
) -> Tuple[VoxelGrid, Dict[str, Any]]:
    key = str(archetype).strip().lower()
    if key not in _BUILDERS:
        raise ValueError(f"Unknown archetype '{archetype}'. Available: {', '.join(sorted(_BUILDERS))}")
    biome_norm = str(biome or "default").strip().lower()
    if biome_norm not in ("default", "desert", "taiga", "swamp", "snowy"):
        raise ValueError(f"Unsupported biome '{biome}'. Choose from: default, desert, taiga, swamp, snowy")
    ruined_val = max(0.0, min(0.45, float(ruined)))
    skirt_val = max(0, int(skirt))

    grid, meta = _BUILDERS[key](int(seed), style, variant)
    placement = str(meta.get("placement", "land"))
    if placement == "water":
        do_fill = (key == "fishing_hut") if fill_underwater is None else bool(fill_underwater)
        if do_fill:
            wl = int(meta.get("waterline_y", 0))
            ext_only = key in ("ship", "raft")
            filled = _fill_underwater_air(grid, wl, w=meta["size"][0], l=meta["size"][2], exterior_only=ext_only)
            meta["fill_underwater"] = True
            meta["underwater_water_filled"] = int(meta.get("underwater_water_filled", 0)) + filled
        paste_anchor_y = int(meta.get("waterline_y", 0))
        applied_skirt = 0
    else:
        applied_skirt = _apply_foundation_skirt(grid, meta, skirt_val, int(seed))
        paste_anchor_y = applied_skirt

    if biome_norm != "default":
        _apply_biome_skin(grid, biome_norm, int(seed), paste_anchor_y)
    if ruined_val > 0.0:
        _apply_ruined_weathering(grid, ruined_val, int(seed), paste_anchor_y)

    state_stats = v5.resolve_derived_block_states(grid)
    _, _, _, mx, my, mz = grid.bounds()
    meta["size"] = [mx + 1, my + 1, mz + 1]
    meta["block_count"] = len(grid.blocks)
    meta["block_entity_count"] = len(grid.block_entities)
    meta["paste_anchor_y"] = paste_anchor_y
    meta["schem_offset"] = [0, -paste_anchor_y, 0]
    meta["placement"] = placement
    meta["poi_tier"] = _POI_TIER_MAP.get(key, "micro")
    meta["biome"] = biome_norm
    meta["biome_tags"] = _biome_tags_for(key, placement, biome_norm)
    meta["ruined"] = round(ruined_val, 4)
    meta["skirt"] = applied_skirt
    meta["loot_spots"] = _extract_loot_spots(grid, meta, paste_anchor_y)
    meta["derived_states"] = state_stats
    return grid, meta


def _render_single_overview(grid: VoxelGrid, meta: Dict[str, Any], out_path: str) -> str:
    w, h, l = meta["size"]
    pad = max(2, max(w, l) // 10)
    sq = max(w, l) + pad * 2
    ox = (sq - w) // 2
    oz = (sq - l) // 2
    view_grid = VoxelGrid()
    _merge_grid(view_grid, grid, ox, 0, oz, skip_air=True)
    ft, fs, _ = sa._load_ui_fonts()
    img = Image.new("RGB", (1400, 900), (18, 22, 29))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 1400, 50], fill=(12, 16, 22))
    exposed, dW, dL, stride, max_y = sa._build_iso_exposed(view_grid, sq, sq)
    draw.text(
        (20, 14),
        f"{meta['archetype'].upper()}: {meta['name']}  |  {w}x{h}x{l}  |  {meta['block_count']:,} blocks  |  BE={meta['block_entity_count']}  |  {meta['placement']}",
        fill=(242, 246, 250),
        font=ft,
    )
    sa._render_iso_panel(exposed, dW, dL, stride, max_y, 0, (16, 62, 860, 884), draw, img, "Hero View — SE", fs)
    sa._render_iso_panel(exposed, dW, dL, stride, max_y, 2, (876, 62, 1384, 466), draw, img, "Back View — NW", fs)
    sa._render_iso_panel(exposed, dW, dL, stride, max_y, 1, (876, 482, 1384, 884), draw, img, "Side View — SW", fs)
    img.save(out_path)
    return out_path


def export_structure_cli(
    archetype: str,
    out_dir: str,
    seed: int = 42,
    schem_version: int = 3,
    style: str = "default",
    variant: Optional[str] = None,
    biome: str = "default",
    ruined: float = 0.0,
    skirt: int = 0,
    export_nbt: bool = False,
) -> Dict[str, Any]:
    os.makedirs(out_dir, exist_ok=True)
    grid, meta = build_structure(
        archetype, seed=seed, style=style, variant=variant,
        biome=biome, ruined=ruined, skirt=skirt,
    )
    stem = _slug(archetype)
    schem_path = os.path.join(out_dir, f"{stem}.schem")
    nbt_path: Optional[str] = None
    ov_path = os.path.join(out_dir, f"{stem}_overview.png")
    meta_path = os.path.join(out_dir, f"{stem}_meta.json")

    schem_offset = (0, -int(meta.get("paste_anchor_y", 0)), 0)
    sa._export_schem_fast(
        grid, meta["name"], "Minecraft Architect Structure Catalog", schem_path,
        version=schem_version, offset=schem_offset,
    )
    if export_nbt:
        nbt_path = os.path.join(out_dir, f"{stem}.nbt")
        mca.export_structure_nbt(grid, nbt_path, use_structure_void=True)
    _render_single_overview(grid, meta, ov_path)

    audit = audit_structure(grid, meta)
    room_vision_png: Optional[str] = None
    if meta.get("rooms"):
        rv_path = os.path.join(out_dir, f"{stem}_room_vision.png")
        adapter = _make_vision_adapter(grid, meta)
        vres = v15.render_room_vision_sheet(adapter, rv_path, mca._block_rgb)
        room_vision_png = vres["room_vision_png"]

    meta_out = dict(meta)
    meta_out.update({
        "schem_path": schem_path,
        "nbt_path": nbt_path,
        "schem_version": schem_version,
        "schem_offset": list(schem_offset),
        "overview_png": ov_path,
        "room_vision_png": room_vision_png,
        "disconnected_panes_count": audit["disconnected_panes_count"],
        "disconnected_panes_sample": audit["disconnected_panes_sample"],
        "gapped_doors_count": audit["gapped_doors_count"],
        "gapped_doors_sample": audit["gapped_doors_sample"],
        "underwater_air_count": audit["underwater_air_count"],
        "seabed_blocks": audit["seabed_blocks"],
        "interior_vision_score": audit["interior_vision_score"],
        "interior_grade": audit["interior_grade"],
        "rooms_evaluated": audit["rooms_evaluated"],
        "interior_vision_critique": audit["interior_vision_critique"],
        "reachability_ok": audit["reachability_ok"],
        "reachability": audit["reachability"],
        "qa_status": audit["qa_status"],
    })
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_out, f, indent=2, ensure_ascii=False)
    meta_out["meta_path"] = meta_path
    return meta_out


def pack_structures(
    out_dir: str,
    count: int = 12,
    seed: int = 42,
    biome: str = "default",
    ruined_ratio: float = 0.25,
    skirt: int = 4,
    export_nbt: bool = True,
    schem_version: int = 3,
) -> Dict[str, Any]:
    """Generate a balanced pool of micro/medium/major structure assets with manifest and optional .nbt structure_void templates."""
    total = max(1, int(count))
    rr = max(0.0, min(1.0, float(ruined_ratio)))
    rng = random.Random(int(seed))
    assets_dir = os.path.join(out_dir, "assets")
    os.makedirs(assets_dir, exist_ok=True)

    micro_pool = [k for k, t in _POI_TIER_MAP.items() if t == "micro"]
    medium_pool = [k for k, t in _POI_TIER_MAP.items() if t == "medium"]
    major_pool = [k for k, t in _POI_TIER_MAP.items() if t == "major"]
    rng.shuffle(micro_pool)
    rng.shuffle(medium_pool)
    rng.shuffle(major_pool)

    n_major = max(1, round(total * 0.20)) if total >= 3 else 0
    n_micro = max(1, round(total * 0.40)) if total >= 2 else total
    n_medium = max(0, total - n_micro - n_major)

    selected: List[str] = []
    for i in range(n_micro):
        selected.append(micro_pool[i % len(micro_pool)])
    for i in range(n_medium):
        selected.append(medium_pool[i % len(medium_pool)])
    for i in range(n_major):
        selected.append(major_pool[i % len(major_pool)])

    n_ruined = int(round(total * rr))
    ruined_indices = set(rng.sample(range(total), n_ruined)) if n_ruined > 0 else set()

    tier_counts = {"micro": 0, "medium": 0, "major": 0}
    manifest_assets: List[Dict[str, Any]] = []
    all_pass = True

    for idx, arch in enumerate(selected):
        item_seed = int(seed) + idx * 101 + 17
        ruined_val = round(rng.uniform(0.18, 0.34), 2) if idx in ruined_indices else 0.0
        suffix = "_ruin" if ruined_val > 0.0 else ""
        asset_id = f"{idx + 1:02d}_{_slug(arch)}{suffix}"
        grid, meta = build_structure(
            arch,
            seed=item_seed,
            biome=biome,
            ruined=ruined_val,
            skirt=skirt,
            fill_underwater=True if ARCHETYPES[arch]["placement"] == "water" else None,
        )
        schem_rel = os.path.join("assets", f"{asset_id}.schem").replace("\\", "/")
        schem_abs = os.path.join(assets_dir, f"{asset_id}.schem")
        schem_offset = (0, -int(meta.get("paste_anchor_y", 0)), 0)
        sa._export_schem_fast(
            grid, meta["name"], "Minecraft Architect Asset Pack", schem_abs,
            version=schem_version, offset=schem_offset,
        )

        nbt_rel: Optional[str] = None
        if export_nbt:
            nbt_rel = os.path.join("assets", f"{asset_id}.nbt").replace("\\", "/")
            nbt_abs = os.path.join(assets_dir, f"{asset_id}.nbt")
            mca.export_structure_nbt(grid, nbt_abs, use_structure_void=True)

        audit = audit_structure(grid, meta)
        if audit["qa_status"] != "PASS":
            all_pass = False

        meta_rel = os.path.join("assets", f"{asset_id}_meta.json").replace("\\", "/")
        meta_abs = os.path.join(assets_dir, f"{asset_id}_meta.json")
        meta_out = dict(meta)
        meta_out.update({
            "id": asset_id,
            "schem_file": schem_rel,
            "nbt_file": nbt_rel,
            "schem_version": schem_version,
            "schem_offset": list(schem_offset),
            "disconnected_panes_count": audit["disconnected_panes_count"],
            "gapped_doors_count": audit["gapped_doors_count"],
            "underwater_air_count": audit["underwater_air_count"],
            "seabed_blocks": audit["seabed_blocks"],
            "interior_vision_score": audit["interior_vision_score"],
            "interior_grade": audit["interior_grade"],
            "rooms_evaluated": audit["rooms_evaluated"],
            "reachability_ok": audit["reachability_ok"],
            "reachability": audit["reachability"],
            "qa_status": audit["qa_status"],
        })
        with open(meta_abs, "w", encoding="utf-8") as f:
            json.dump(meta_out, f, indent=2, ensure_ascii=False)

        tier = str(meta["poi_tier"])
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        manifest_assets.append({
            "id": asset_id,
            "archetype": arch,
            "poi_tier": tier,
            "size": meta["size"],
            "paste_anchor_y": meta["paste_anchor_y"],
            "schem_offset": list(schem_offset),
            "placement": meta["placement"],
            "biome_tags": meta["biome_tags"],
            "ruined": meta["ruined"],
            "skirt": meta["skirt"],
            "loot_spots_count": len(meta["loot_spots"]),
            "schem_file": schem_rel,
            "nbt_file": nbt_rel,
            "meta_file": meta_rel,
            "disconnected_panes_count": audit["disconnected_panes_count"],
            "gapped_doors_count": audit["gapped_doors_count"],
            "underwater_air_count": audit["underwater_air_count"],
            "seabed_blocks": audit["seabed_blocks"],
            "interior_vision_score": audit["interior_vision_score"],
            "qa_status": audit["qa_status"],
        })

    manifest = {
        "pack_name": os.path.basename(os.path.abspath(out_dir)) or "asset_pack",
        "count": len(manifest_assets),
        "seed": int(seed),
        "biome": biome,
        "ruined_ratio": rr,
        "skirt": int(skirt),
        "schem_version": schem_version,
        "export_nbt": bool(export_nbt),
        "tier_counts": tier_counts,
        "all_pass": all_pass,
        "assets": manifest_assets,
    }
    manifest_path = os.path.join(out_dir, "pack_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    manifest["manifest_path"] = manifest_path
    return manifest


# ---------------------------------------------------------------------------
# World Scatter Engine
# ---------------------------------------------------------------------------

def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / max(1e-6, edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _generate_terrain(W: int, L: int, mode: str, seed: int, edge_blend_flat: bool) -> Tuple[np.ndarray, int, int]:
    """Generate heightmap[x, z], base_y, water_y."""
    xs = np.arange(W, dtype=np.float32)[:, None]
    zs = np.arange(L, dtype=np.float32)[None, :]
    p1 = (seed * 0.13) % 100.0
    p2 = (seed * 0.31) % 100.0

    if mode == "flat":
        base_y = 6
        water_y = 4
        hm = np.full((W, L), float(base_y), dtype=np.float32)
    elif mode == "coastal":
        base_y = 8
        water_y = 6
        # Shoreline curving across southern ~35% of map (high Z = sea!)
        shore_z = L * 0.64 + 8.0 * np.sin(xs * 0.045 + p1) + 4.0 * np.cos(xs * 0.095 + p2)
        dist = shore_z - zs  # >0 land, <0 sea
        hills = (
            2.8 * np.sin(xs * 0.042 + p1) * np.cos(zs * 0.041 + p2)
            + 1.6 * np.sin((xs + zs) * 0.065 + p2)
        )
        hm = np.where(
            dist >= 0,
            base_y + np.clip(dist / 16.0, 0.0, 1.0) * (1.8 + np.maximum(0.0, hills)),
            water_y - 0.5 + np.clip(dist / 10.0, -4.5, 0.0),
        )
    else:  # rolling
        base_y = 6
        water_y = 3
        hills = (
            3.2 * np.sin(xs * 0.038 + p1) * np.cos(zs * 0.042 + p2)
            + 1.8 * np.cos(xs * 0.075 - zs * 0.055 + p1)
        )
        hm = base_y + hills + 1.5

    if edge_blend_flat:
        margin = max(12.0, min(W, L) * 0.10)
        dx = np.minimum(xs, (W - 1) - xs)
        dz = np.minimum(zs, (L - 1) - zs)
        d = np.minimum(dx, dz)
        t = np.clip(d / margin, 0.0, 1.0)
        w = t * t * (3.0 - 2.0 * t)
        hm = base_y * (1.0 - w) + hm * w

    return np.rint(hm).astype(np.int32), base_y, water_y


def _aabb_overlaps(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int], pad: int = 0) -> bool:
    return not (
        a[2] + pad <= b[0]
        or b[2] + pad <= a[0]
        or a[3] + pad <= b[1]
        or b[3] + pad <= a[1]
    )


def _render_scatter_map(
    hm: np.ndarray,
    water_y: int,
    placed: List[Dict[str, Any]],
    paths: Set[Tuple[int, int]],
    name: str,
    out_path: str,
    collisions: int,
) -> str:
    W, L = hm.shape
    ft, fs, fm = sa._load_ui_fonts()
    img_w, img_h = 1280, 1020
    img = Image.new("RGB", (img_w, img_h), (18, 22, 29))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, img_w, 54], fill=(12, 16, 22))
    draw.text(
        (20, 16),
        f"SCATTER MAP: {name}  |  {W}x{L}  |  {len(placed)} structures  |  Collisions={collisions}  |  water_y={water_y}",
        fill=(242, 246, 250),
        font=ft,
    )

    map_px = min(img_w - 310, img_h - 104)
    scale = map_px / max(W, L)
    ox, oy = 30, 76

    base = Image.new("RGB", (W, L), (88, 134, 68))
    px = base.load()
    hmin, hmax = int(hm.min()), int(hm.max())
    hspan = max(1, hmax - hmin)
    for x in range(W):
        for z in range(L):
            h = int(hm[x, z])
            if h < water_y:
                depth = min(1.0, (water_y - h) / 4.0)
                col = (int(56 - 20 * depth), int(116 - 30 * depth), int(196 - 26 * depth))
            elif h == water_y:
                col = (196, 184, 132)
            elif (x, z) in paths:
                col = (162, 142, 108)
            else:
                sh = 0.78 + 0.36 * ((h - hmin) / hspan)
                col = (int(92 * sh), int(142 * sh), int(68 * sh))
            px[x, z] = col

    mw, ml = int(W * scale), int(L * scale)
    img.paste(base.resize((mw, ml), Image.Resampling.NEAREST), (ox, oy))

    cat_colors = {
        "camp": (214, 132, 62),
        "maritime": (92, 178, 224),
        "military": (198, 72, 72),
        "civic": (218, 192, 86),
        "residential": (152, 196, 98),
        "modern": (164, 168, 178),
    }

    for p in placed:
        x0, z0, x1, z1 = p["aabb"]
        col = cat_colors.get(p["category"], (220, 220, 220))
        rx0, ry0 = ox + int(x0 * scale), oy + int(z0 * scale)
        rx1, ry1 = ox + int(x1 * scale), oy + int(z1 * scale)
        draw.rectangle([rx0, ry0, rx1, ry1], fill=col, outline=(20, 24, 30), width=2)
        draw.text((rx0 + 4, ry0 + 3), p["archetype"], fill=(16, 18, 22), font=fm)

    # Side legend
    lx = ox + mw + 24
    ly = oy
    draw.text((lx, ly), "Placed Structures", fill=(238, 242, 248), font=fs)
    ly += 24
    for p in placed[:28]:
        col = cat_colors.get(p["category"], (220, 220, 220))
        draw.rectangle([lx, ly + 2, lx + 12, ly + 14], fill=col)
        draw.text(
            (lx + 18, ly),
            f"{p['id']} ({p['pos'][0]},{p['base_y']},{p['pos'][1]})",
            fill=(212, 218, 228),
            font=fm,
        )
        ly += 19

    img.save(out_path)
    return out_path


def scatter_world(spec: Dict[str, Any], out_dir: str, schem_version: int = 3) -> Dict[str, Any]:
    os.makedirs(out_dir, exist_ok=True)
    name = str(spec.get("name", "Scattered World"))
    slug = _slug(name)
    raw_size = spec.get("size", 180)
    if isinstance(raw_size, int):
        W, L = raw_size, raw_size
    else:
        W, L = int(raw_size[0]), int(raw_size[1])
    terrain_mode = str(spec.get("terrain", "rolling")).lower()
    seed = int(spec.get("seed", 42))
    edge_blend_flat = bool(spec.get("edge_blend_flat", True))
    min_spacing = int(spec.get("min_spacing", 6))
    make_paths = bool(spec.get("paths", True))
    make_trees = bool(spec.get("trees", True))
    export_individual = bool(spec.get("export_individual", True))
    export_combined = bool(spec.get("export_combined", True))

    rng = random.Random(seed)
    hm, base_y, water_y = _generate_terrain(W, L, terrain_mode, seed, edge_blend_flat)
    if "water_y" in spec:
        water_y = int(spec["water_y"])

    # Expand requested structures into concrete items
    items: List[Dict[str, Any]] = []
    for idx_entry, entry in enumerate(spec.get("structures", [])):
        arch = str(entry["archetype"]).lower()
        count = int(entry.get("count", 1))
        base_seed = int(entry.get("seed", seed + idx_entry * 97))
        for k in range(count):
            items.append({
                "archetype": arch,
                "seed": base_seed + k * 31,
                "style": str(entry.get("style", "default")),
                "variant": entry.get("variant"),
                "pos": entry.get("pos") if count == 1 else None,
                "rotate": int(entry.get("rotate", 0)),
            })

    # Place larger structures first for cleaner packing
    built_items: List[Tuple[Dict[str, Any], VoxelGrid, Dict[str, Any]]] = []
    for it in items:
        sgrid, smeta = build_structure(it["archetype"], seed=it["seed"], style=it["style"], variant=it["variant"])
        rot = int(it["rotate"]) % 360
        if rot in (90, 180, 270):
            sgrid = v5.transform_grid(sgrid, VoxelGrid, rotate_deg=rot)
            sgrid, _ = sgrid.normalized()
            _, _, _, mx, my, mz = sgrid.bounds()
            smeta["size"] = [mx + 1, my + 1, mz + 1]
        built_items.append((it, sgrid, smeta))
    built_items.sort(key=lambda t: t[2]["size"][0] * t[2]["size"][2], reverse=True)

    placed_records: List[Dict[str, Any]] = []
    placed_aabbs: List[Tuple[int, int, int, int]] = []
    placed_grids: List[Tuple[Dict[str, Any], VoxelGrid, Dict[str, Any]]] = []
    edge_pad = 12 if edge_blend_flat else 4
    ind_dir = os.path.join(out_dir, "structures")
    if export_individual:
        os.makedirs(ind_dir, exist_ok=True)

    arch_counter: Dict[str, int] = {}
    skipped: List[str] = []

    for it, sgrid, smeta in built_items:
        sw, sh, sl = smeta["size"]
        is_water = smeta["placement"] == "water"
        chosen: Optional[Tuple[int, int, int]] = None

        def valid_at(px: int, pz: int) -> Optional[int]:
            if px < edge_pad or pz < edge_pad or px + sw >= W - edge_pad or pz + sl >= L - edge_pad:
                return None
            box = (px, pz, px + sw, pz + sl)
            for other in placed_aabbs:
                if _aabb_overlaps(box, other, pad=min_spacing):
                    return None
            sub = hm[px:px + sw, pz:pz + sl]
            if is_water:
                need_depth = 2 if smeta["archetype"] == "ship" else 1
                if int(sub.max()) > water_y - need_depth:
                    return None
                return water_y - int(smeta.get("waterline_y", 0))
            else:
                if int(sub.min()) <= water_y:
                    return None
                if int(sub.max() - sub.min()) > 7:
                    return None
                return int(np.median(sub))

        if it["pos"] is not None:
            px0, pz0 = int(it["pos"][0]), int(it["pos"][1])
            py = valid_at(px0, pz0)
            if py is None:
                # Try small local jitter around requested position
                for r in range(1, 20):
                    for dx, dz in ((r, 0), (-r, 0), (0, r), (0, -r), (r, r), (-r, r), (r, -r), (-r, -r)):
                        py2 = valid_at(px0 + dx, pz0 + dz)
                        if py2 is not None:
                            chosen = (px0 + dx, py2, pz0 + dz)
                            break
                    if chosen is not None:
                        break
            else:
                chosen = (px0, py, pz0)
        else:
            for _ in range(450):
                px = rng.randint(edge_pad, max(edge_pad, W - edge_pad - sw - 1))
                pz = rng.randint(edge_pad, max(edge_pad, L - edge_pad - sl - 1))
                py = valid_at(px, pz)
                if py is not None:
                    chosen = (px, py, pz)
                    break

        if chosen is None:
            skipped.append(smeta["archetype"])
            continue

        px, py, pz = chosen
        arch_counter[smeta["archetype"]] = arch_counter.get(smeta["archetype"], 0) + 1
        sid = f"{smeta['archetype']}_{arch_counter[smeta['archetype']]:02d}"
        box = (px, pz, px + sw, pz + sl)
        placed_aabbs.append(box)

        ind_path = None
        if export_individual:
            ind_path = os.path.join(ind_dir, f"{sid}.schem")
            sa._export_schem_fast(sgrid, f"{name} - {sid}", "Minecraft Architect Structure Catalog", ind_path, version=schem_version)

        rec = {
            "id": sid,
            "archetype": smeta["archetype"],
            "category": smeta["category"],
            "placement": smeta["placement"],
            "pos": [px, pz],
            "base_y": py,
            "size": [sw, sh, sl],
            "aabb": [box[0], box[1], box[2], box[3]],
            "rotate": int(it["rotate"]),
            "seed": int(it["seed"]),
            "schem_path": ind_path,
        }
        placed_records.append(rec)
        placed_grids.append((rec, sgrid, smeta))

    # Collision verification
    collisions = 0
    for i in range(len(placed_records)):
        for j in range(i + 1, len(placed_records)):
            if _aabb_overlaps(tuple(placed_records[i]["aabb"]), tuple(placed_records[j]["aabb"]), pad=0):
                collisions += 1

    # Build combined voxel world
    world = VoxelGrid()
    for x in range(W):
        for z in range(L):
            h = int(hm[x, z])
            top_y = max(h, water_y)
            floor_y = min(h, 0)
            for y in range(floor_y, h + 1):
                if y == h:
                    if h < water_y:
                        blk = _pick(["sand", "gravel", "coarse_dirt"], x, y, z, seed)
                    elif h == water_y:
                        blk = _pick(["sand", "gravel", "grass_block"], x, y, z, seed)
                    else:
                        blk = _pick(["grass_block", "grass_block", "moss_block"], x, y, z, seed)
                elif y >= h - 2:
                    blk = _b("dirt" if h >= water_y else "sand")
                else:
                    blk = _b("stone")
                world.set(x, y, z, blk, "wall")
            if h < water_y:
                for y in range(h + 1, water_y + 1):
                    world.set(x, y, z, _b("water"), "accent")

    # Simple connecting paths between land structures
    path_cells: Set[Tuple[int, int]] = set()
    land_recs = [r for r in placed_records if r["placement"] == "land"]
    if make_paths and len(land_recs) >= 2:
        centers = [((r["aabb"][0] + r["aabb"][2]) // 2, r["aabb"][3]) for r in land_recs]
        for i in range(len(centers) - 1):
            ax, az = centers[i]
            bx, bz = centers[i + 1]
            curx, curz = ax, az
            steps = 0
            while (curx != bx or curz != bz) and steps < W + L:
                if abs(bx - curx) >= abs(bz - curz) and curx != bx:
                    curx += 1 if bx > curx else -1
                elif curz != bz:
                    curz += 1 if bz > curz else -1
                for dx in (-1, 0):
                    for dz in (-1, 0):
                        px, pz = curx + dx, curz + dz
                        if 0 <= px < W and 0 <= pz < L and int(hm[px, pz]) > water_y:
                            path_cells.add((px, pz))
                            world.set(px, int(hm[px, pz]), pz, _pick(["dirt_path", "gravel", "coarse_dirt"], px, 0, pz, seed), "wall")
                steps += 1

    # Merge structures with solid foundation skirts on land
    for rec, sgrid, smeta in placed_grids:
        px, pz = rec["pos"]
        py = rec["base_y"]
        sw, sh, sl = rec["size"]
        if rec["placement"] == "land":
            fpal = smeta.get("foundation_palette", ["cobbled_deepslate", "deepslate_bricks", "stone_bricks"])
            for x in range(px, px + sw):
                for z in range(pz, pz + sl):
                    th = int(hm[x, z])
                    # Clear terrain bump inside structure footprint up to py-1? No, only above floor if needed
                    if th < py:
                        for y in range(th, py):
                            world.set(x, y, z, _pick(fpal, x, y, z, rec["seed"]), "wall")
                    elif th >= py:
                        for y in range(py, th + 1):
                            world.set(x, y, z, AIR)
        _merge_grid(world, sgrid, px, py, pz, skip_air=True)

    # Scatter modest trees on unused land outside footprints & paths
    if make_trees:
        tree_pts: List[Tuple[int, int]] = []
        target_trees = max(6, (W * L) // 1800)
        for _ in range(target_trees * 12):
            if len(tree_pts) >= target_trees:
                break
            tx = rng.randint(4, W - 5)
            tz = rng.randint(4, L - 5)
            if int(hm[tx, tz]) <= water_y + 1 or (tx, tz) in path_cells:
                continue
            if any(_aabb_overlaps((tx - 3, tz - 3, tx + 3, tz + 3), tuple(r["aabb"]), pad=2) for r in placed_records):
                continue
            if any(math.hypot(tx - ox, tz - oz) < 7 for ox, oz in tree_pts):
                continue
            tree_pts.append((tx, tz))
            _place_crude_tree(world, tx, int(hm[tx, tz]) + 1, tz, seed + tx * 31 + tz, species="spruce" if rng.random() < 0.55 else "oak")

    # Resolve derived block states (panes, iron_bars, fences, walls, persistent leaves, double doors)
    v5.resolve_derived_block_states(world)

    # Export combined .schem + renders + manifest
    comb_schem = None
    if export_combined:
        comb_schem = os.path.join(out_dir, f"{slug}.schem")
        sa._export_schem_fast(world, name, "Minecraft Architect Scatter Engine", comb_schem, version=schem_version)

    map_png = _render_scatter_map(
        hm, water_y, placed_records, path_cells, name,
        os.path.join(out_dir, f"{slug}_scatter_map.png"),
        collisions=collisions,
    )
    ov_meta = {
        "W": W,
        "L": L,
        "name": name,
        "qa": {
            "elevation_range": {"min_y": int(hm.min()), "max_y": int(hm.max()), "span": max(1, int(hm.max() - hm.min()))},
            "qa_status": "PASS" if collisions == 0 else "FAIL",
        },
    }
    ov_png = sa.render_overview(world, ov_meta, os.path.join(out_dir, f"{slug}_overview.png"))

    manifest = {
        "name": name,
        "size": [W, L],
        "terrain": terrain_mode,
        "edge_blend_flat": edge_blend_flat,
        "seed": seed,
        "base_y": base_y,
        "water_y": water_y,
        "placed_count": len(placed_records),
        "skipped": skipped,
        "collisions": collisions,
        "block_count": len(world.blocks),
        "combined_schem": comb_schem,
        "schem_version": schem_version,
        "scatter_map_png": map_png,
        "overview_png": ov_png,
        "structures": placed_records,
    }
    man_path = os.path.join(out_dir, f"{slug}_manifest.json")
    with open(man_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    manifest["manifest_path"] = man_path
    return manifest
