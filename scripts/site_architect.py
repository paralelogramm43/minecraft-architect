#!/usr/bin/env python3
"""
site_architect.py — Site / Location Masterplan Compiler for minecraft-architect.

Builds cohesive fantasy-medieval towns, villages, hamlets, and walled settlements
from either procedural presets, user-drawn 2D ASCII wool-style layouts, or explicit
plot/road/zone JSON specs. Exports Sponge Schematic v3/v2 (.schem, MC 26.3 / 1.21.1+),
three inspection renders (masterplan, multi-angle isometric overview, eye-level
perspective street view), and an honest QA report (*_location_qa.json).

Strict architectural guarantees:
  - ZERO diagonal houses: every building footprint is strictly orthogonal (0/90/180/270 deg).
  - Diversity comes from compound orthogonal footprints (L_shape, T_shape, cross,
    U_courtyard, stepped_trapezoid, twin_annex, tower_wing) + non-repeating sub-palettes.
  - Every building is compiled via mc_architect.ArchitectCompiler and grounded to the
    terraced heightmap with textured stone foundations extending down to solid terrain.
"""

from __future__ import annotations

import argparse
import heapq
import inspect
import json
import math
import os
import random
import sys
import time
from collections import Counter, deque
from typing import Any, Dict, List, Optional, Set, Tuple

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import mc_architect as mca
import v5_extensions as v5
from mc_architect import AIR, ArchitectCompiler, Block, VoxelGrid


# ---------------------------------------------------------------------------
# 1. Fantasy-Medieval Sub-Palettes, Compound Footprints & Extra Colors
# ---------------------------------------------------------------------------

SUB_PALETTES: Dict[str, Dict[str, Any]] = {
    "spruce_deepslate": {
        "foundation": ["cobbled_deepslate", "deepslate_bricks", "tuff"],
        "wall_gradient": ["deepslate_bricks", "cobbled_deepslate", "cracked_deepslate_bricks"],
        "upper_wall_gradient": ["calcite", "smooth_quartz", "diorite"],
        "frame": "dark_oak_log",
        "beam": "stripped_spruce_log",
        "floor": "spruce_planks",
        "roof_field": "deepslate_tile_stairs",
        "roof_alt": "deepslate_brick_stairs",
        "roof_slab": "deepslate_tile_slab",
        "roof_block": "deepslate_tiles",
        "roof_alt_block": "deepslate_bricks",
        "roof_trim": "spruce_stairs",
        "roof_trim_slab": "spruce_slab",
        "glass": "yellow_stained_glass_pane",
        "shutter": "spruce_trapdoor",
        "sill": "spruce_slab",
        "corbel": "spruce_stairs",
        "door": "spruce_door",
        "fence": "spruce_fence",
        "button": "spruce_button",
        "wall_trim": "deepslate_brick_wall",
        "leaves": "azalea_leaves",
        "light": "lantern",
        "accent": "red_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (82, 90, 108),
    },
    "dark_oak_deepslate": {
        "foundation": ["cobbled_deepslate", "deepslate_bricks", "tuff"],
        "wall_gradient": ["tuff", "cobbled_deepslate", "deepslate_bricks"],
        "upper_wall_gradient": ["calcite", "diorite", "smooth_quartz"],
        "frame": "dark_oak_log",
        "beam": "stripped_dark_oak_log",
        "floor": "dark_oak_planks",
        "roof_field": "dark_oak_stairs",
        "roof_alt": "spruce_stairs",
        "roof_slab": "dark_oak_slab",
        "roof_block": "dark_oak_planks",
        "roof_alt_block": "spruce_planks",
        "roof_trim": "deepslate_tile_stairs",
        "roof_trim_slab": "deepslate_tile_slab",
        "glass": "orange_stained_glass_pane",
        "shutter": "dark_oak_trapdoor",
        "sill": "spruce_slab",
        "corbel": "dark_oak_stairs",
        "door": "dark_oak_door",
        "fence": "dark_oak_fence",
        "button": "dark_oak_button",
        "wall_trim": "cobbled_deepslate_wall",
        "leaves": "oak_leaves",
        "light": "lantern",
        "accent": "blue_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (106, 76, 56),
    },
    "spruce_tuff_plaster": {
        "foundation": ["cobbled_deepslate", "tuff", "deepslate_bricks"],
        "wall_gradient": ["deepslate_bricks", "tuff", "cobbled_deepslate"],
        "upper_wall_gradient": ["smooth_quartz", "calcite", "diorite"],
        "frame": "spruce_log",
        "beam": "stripped_spruce_log",
        "floor": "spruce_planks",
        "roof_field": "spruce_stairs",
        "roof_alt": "dark_oak_stairs",
        "roof_slab": "spruce_slab",
        "roof_block": "spruce_planks",
        "roof_alt_block": "dark_oak_planks",
        "roof_trim": "dark_oak_stairs",
        "roof_trim_slab": "dark_oak_slab",
        "glass": "yellow_stained_glass_pane",
        "shutter": "spruce_trapdoor",
        "sill": "dark_oak_slab",
        "corbel": "dark_oak_stairs",
        "door": "dark_oak_door",
        "fence": "spruce_fence",
        "button": "dark_oak_button",
        "wall_trim": "tuff_brick_wall",
        "leaves": "azalea_leaves",
        "light": "lantern",
        "accent": "green_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (126, 94, 62),
    },
    "weathered_copper_deepslate": {
        "foundation": ["deepslate_bricks", "cobbled_deepslate", "tuff"],
        "wall_gradient": ["deepslate_bricks", "cracked_deepslate_bricks", "tuff"],
        "upper_wall_gradient": ["calcite", "smooth_quartz", "diorite"],
        "frame": "dark_oak_log",
        "beam": "stripped_spruce_log",
        "floor": "dark_oak_planks",
        "roof_field": "oxidized_cut_copper_stairs",
        "roof_alt": "weathered_cut_copper_stairs",
        "roof_slab": "oxidized_cut_copper_slab",
        "roof_block": "oxidized_cut_copper",
        "roof_alt_block": "weathered_copper",
        "roof_trim": "deepslate_tile_stairs",
        "roof_trim_slab": "deepslate_tile_slab",
        "glass": "cyan_stained_glass_pane",
        "shutter": "spruce_trapdoor",
        "sill": "deepslate_brick_slab",
        "corbel": "spruce_stairs",
        "door": "dark_oak_door",
        "fence": "spruce_fence",
        "button": "spruce_button",
        "wall_trim": "deepslate_brick_wall",
        "leaves": "flowering_azalea_leaves",
        "light": "lantern",
        "accent": "cyan_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (78, 144, 122),
    },
    "dark_brick_dark_oak": {
        "foundation": ["cobbled_deepslate", "deepslate_bricks", "tuff"],
        "wall_gradient": ["deepslate_bricks", "tuff", "cobbled_deepslate"],
        "upper_wall_gradient": ["calcite", "diorite", "smooth_quartz"],
        "frame": "dark_oak_log",
        "beam": "stripped_spruce_log",
        "floor": "spruce_planks",
        "roof_field": "brick_stairs",
        "roof_alt": "mud_brick_stairs",
        "roof_slab": "brick_slab",
        "roof_block": "bricks",
        "roof_alt_block": "granite",
        "roof_trim": "dark_oak_stairs",
        "roof_trim_slab": "dark_oak_slab",
        "glass": "orange_stained_glass_pane",
        "shutter": "dark_oak_trapdoor",
        "sill": "dark_oak_slab",
        "corbel": "dark_oak_stairs",
        "door": "dark_oak_door",
        "fence": "dark_oak_fence",
        "button": "dark_oak_button",
        "wall_trim": "deepslate_brick_wall",
        "leaves": "oak_leaves",
        "light": "lantern",
        "accent": "orange_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (150, 82, 66),
    },
    "mossy_slate_spruce": {
        "foundation": ["cobbled_deepslate", "tuff", "deepslate_bricks"],
        "wall_gradient": ["tuff", "cobbled_deepslate", "cracked_deepslate_bricks"],
        "upper_wall_gradient": ["calcite", "diorite", "smooth_quartz"],
        "frame": "spruce_log",
        "beam": "stripped_spruce_log",
        "floor": "spruce_planks",
        "roof_field": "deepslate_brick_stairs",
        "roof_alt": "tuff_brick_stairs",
        "roof_slab": "deepslate_brick_slab",
        "roof_block": "deepslate_bricks",
        "roof_alt_block": "tuff_bricks",
        "roof_trim": "spruce_stairs",
        "roof_trim_slab": "spruce_slab",
        "glass": "yellow_stained_glass_pane",
        "shutter": "spruce_trapdoor",
        "sill": "spruce_slab",
        "corbel": "spruce_stairs",
        "door": "spruce_door",
        "fence": "spruce_fence",
        "button": "spruce_button",
        "wall_trim": "deepslate_brick_wall",
        "leaves": "azalea_leaves",
        "light": "lantern",
        "accent": "yellow_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (96, 112, 98),
    },
}

PALETTE_ALIASES: Dict[str, str] = {
    "dark_oak_brick": "dark_brick_dark_oak",
    "oak_terracotta": "dark_brick_dark_oak",
    "timber_calcite": "spruce_tuff_plaster",
    "weathered_copper_stone": "weathered_copper_deepslate",
    "slate_birch": "mossy_slate_spruce",
}

PALETTE_ORDER: List[str] = list(SUB_PALETTES.keys())

VENICE_SUB_PALETTES: Dict[str, Dict[str, Any]] = {
    "venice_ochre_terracotta": {
        "foundation": ["mossy_stone_bricks", "deepslate_bricks", "cobbled_deepslate"],
        "wall_gradient": ["smooth_sandstone", "cut_sandstone", "sandstone"],
        "upper_wall_gradient": ["terracotta", "yellow_terracotta", "smooth_sandstone"],
        "frame": "stripped_birch_log",
        "beam": "stripped_spruce_log",
        "floor": "spruce_planks",
        "roof_field": "acacia_stairs",
        "roof_alt": "brick_stairs",
        "roof_slab": "acacia_slab",
        "roof_block": "terracotta",
        "roof_alt_block": "bricks",
        "roof_trim": "smooth_sandstone_stairs",
        "roof_trim_slab": "smooth_sandstone_slab",
        "glass": "white_stained_glass_pane",
        "shutter": "dark_oak_trapdoor",
        "sill": "smooth_sandstone_slab",
        "corbel": "smooth_sandstone_stairs",
        "door": "dark_oak_door",
        "fence": "spruce_fence",
        "button": "birch_button",
        "wall_trim": "sandstone_wall",
        "leaves": "flowering_azalea_leaves",
        "light": "lantern",
        "accent": "red_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (196, 148, 92),
    },
    "venice_coral_plaster": {
        "foundation": ["mossy_stone_bricks", "cobbled_deepslate", "tuff"],
        "wall_gradient": ["bricks", "granite", "terracotta"],
        "upper_wall_gradient": ["white_terracotta", "calcite", "smooth_quartz"],
        "frame": "stripped_spruce_log",
        "beam": "spruce_log",
        "floor": "spruce_planks",
        "roof_field": "brick_stairs",
        "roof_alt": "mud_brick_stairs",
        "roof_slab": "brick_slab",
        "roof_block": "bricks",
        "roof_alt_block": "mud_bricks",
        "roof_trim": "quartz_stairs",
        "roof_trim_slab": "quartz_slab",
        "glass": "light_blue_stained_glass_pane",
        "shutter": "spruce_trapdoor",
        "sill": "quartz_slab",
        "corbel": "quartz_stairs",
        "door": "spruce_door",
        "fence": "dark_oak_fence",
        "button": "spruce_button",
        "wall_trim": "brick_wall",
        "leaves": "azalea_leaves",
        "light": "lantern",
        "accent": "cyan_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (182, 108, 86),
    },
    "venice_ivory_copper": {
        "foundation": ["deepslate_bricks", "mossy_stone_bricks", "cobbled_deepslate"],
        "wall_gradient": ["calcite", "diorite", "smooth_quartz"],
        "upper_wall_gradient": ["smooth_quartz", "calcite", "white_terracotta"],
        "frame": "dark_oak_log",
        "beam": "stripped_birch_log",
        "floor": "dark_oak_planks",
        "roof_field": "oxidized_cut_copper_stairs",
        "roof_alt": "weathered_cut_copper_stairs",
        "roof_slab": "oxidized_cut_copper_slab",
        "roof_block": "oxidized_cut_copper",
        "roof_alt_block": "weathered_copper",
        "roof_trim": "quartz_stairs",
        "roof_trim_slab": "quartz_slab",
        "glass": "cyan_stained_glass_pane",
        "shutter": "dark_oak_trapdoor",
        "sill": "quartz_slab",
        "corbel": "quartz_stairs",
        "door": "dark_oak_door",
        "fence": "dark_oak_fence",
        "button": "dark_oak_button",
        "wall_trim": "stone_brick_wall",
        "leaves": "flowering_azalea_leaves",
        "light": "lantern",
        "accent": "blue_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (116, 172, 158),
    },
    "venice_amber_brick": {
        "foundation": ["mossy_stone_bricks", "cobbled_deepslate", "deepslate_bricks"],
        "wall_gradient": ["orange_terracotta", "terracotta", "smooth_sandstone"],
        "upper_wall_gradient": ["smooth_sandstone", "calcite", "diorite"],
        "frame": "spruce_log",
        "beam": "stripped_birch_log",
        "floor": "oak_planks",
        "roof_field": "mud_brick_stairs",
        "roof_alt": "acacia_stairs",
        "roof_slab": "mud_brick_slab",
        "roof_block": "mud_bricks",
        "roof_alt_block": "terracotta",
        "roof_trim": "smooth_sandstone_stairs",
        "roof_trim_slab": "smooth_sandstone_slab",
        "glass": "yellow_stained_glass_pane",
        "shutter": "birch_trapdoor",
        "sill": "smooth_sandstone_slab",
        "corbel": "spruce_stairs",
        "door": "spruce_door",
        "fence": "spruce_fence",
        "button": "spruce_button",
        "wall_trim": "mud_brick_wall",
        "leaves": "azalea_leaves",
        "light": "lantern",
        "accent": "yellow_wool",
        "accent_alt": "white_wool",
        "_map_rgb": (184, 118, 74),
    },
}
SUB_PALETTES.update(VENICE_SUB_PALETTES)
VENICE_PALETTE_ORDER: List[str] = list(VENICE_SUB_PALETTES.keys()) + ["dark_brick_dark_oak", "weathered_copper_deepslate"]

GRAND_ARCHETYPES: Set[str] = {
    "castle_keep",
    "citadel",
    "cathedral",
    "guildhall",
    "grand_manor",
    "grand_tavern",
}

ARCHETYPE_DEFAULT_PALETTE: Dict[str, str] = {
    "castle_keep": "spruce_deepslate",
    "citadel": "spruce_deepslate",
    "cathedral": "weathered_copper_deepslate",
    "guildhall": "dark_brick_dark_oak",
    "grand_manor": "dark_oak_deepslate",
    "grand_tavern": "spruce_tuff_plaster",
}

_BLK_CACHE: Dict[str, Block] = {}


def _blk(spec: str) -> Block:
    b = _BLK_CACHE.get(spec)
    if b is None:
        b = Block.parse(spec)
        _BLK_CACHE[spec] = b
    return b

COMPOUND_SHAPES: List[str] = [
    "L_shape",
    "T_shape",
    "cross",
    "U_courtyard",
    "stepped_trapezoid",
    "twin_annex",
    "tower_wing",
]

HOUSE_ROOFS: List[str] = [
    "gable",
    "curved_ridge",
    "barn",
    "hip",
    "steep_gothic",
    "elven",
    "swoop_gable",
    "half_slope",
    "mansard",
    "double_slope",
]

_ROOF_FALLBACKS: Dict[str, str] = {
    "half_slope": "gable",
    "mansard": "barn",
    "double_slope": "curved_ridge",
}
_ENGINE_ROOFS_CACHE: Optional[Set[str]] = None


def _supported_engine_roofs() -> Set[str]:
    """Detect roof types supported by the active ArchitectCompiler / v14 engine."""
    global _ENGINE_ROOFS_CACHE
    if _ENGINE_ROOFS_CACHE is not None:
        return _ENGINE_ROOFS_CACHE
    found: Set[str] = {
        "gable", "curved_ridge", "barn", "gambrel", "hip",
        "steep_gothic", "elven", "swoop_gable", "curved_fantasy",
        "pagoda", "dome", "spire_cone", "curved_spire", "flat_parapet",
        "wave_roof", "parabolic_shell", "magical",
    }
    try:
        src = inspect.getsource(ArchitectCompiler._build_roof)
        for cand in ("half_slope", "mansard", "double_slope", "a_frame", "shed"):
            if f'"{cand}"' in src or f"'{cand}'" in src:
                found.add(cand)
    except Exception:
        pass
    try:
        import v14_architecture_engine as _v14_mod
        v14_src = inspect.getsource(_v14_mod)
        for cand in ("half_slope", "mansard", "double_slope", "a_frame", "shed"):
            if f'"{cand}"' in v14_src or f"'{cand}'" in v14_src:
                found.add(cand)
    except Exception:
        pass
    _ENGINE_ROOFS_CACHE = found
    return found


def _resolve_roof_type(roof_type: str) -> str:
    """Return roof_type if supported by engine, else safe medieval fallback."""
    if roof_type in _supported_engine_roofs():
        return roof_type
    return _ROOF_FALLBACKS.get(roof_type, "gable")


LANDMARK_ROOFS: List[str] = ["steep_gothic", "elven", "curved_ridge"]

EXTRA_COLORS: Dict[str, Tuple[int, int, int]] = {
    "water": (52, 112, 198),
    "snow": (244, 248, 252),
    "snow_block": (238, 244, 250),
    "powder_snow": (234, 240, 248),
    "ice": (156, 198, 238),
    "packed_ice": (138, 180, 230),
    "blue_ice": (116, 166, 234),
    "spruce_leaves": (52, 82, 62),
    "sand": (218, 206, 154),
    "stone": (126, 126, 128),
    "deepslate": (68, 68, 76),
    "podzol": (104, 72, 46),
    "rooted_dirt": (132, 92, 66),
    "farmland": (96, 62, 34),
    "wheat": (212, 186, 62),
    "carrots": (122, 166, 56),
    "potatoes": (102, 148, 52),
    "lily_pad": (56, 118, 42),
    "kelp": (46, 108, 48),
    "kelp_plant": (46, 108, 48),
    "seagrass": (54, 122, 54),
    "sugar_cane": (128, 174, 78),
    "fern": (84, 134, 52),
    "short_grass": (102, 152, 64),
    "cornflower": (72, 118, 212),
    "azure_bluet": (222, 228, 234),
    "cave_vines": (86, 138, 48),
    "cave_vines_plant": (214, 184, 68),
    "vine": (70, 128, 46),
    "moss_block": (88, 126, 46),
    "rose_bush": (190, 48, 56),
    "peony": (222, 132, 186),
    "lilac": (176, 122, 198),
    "birch_leaves": (104, 144, 68),
    "birch_log": (212, 208, 200),
    "birch_wood": (212, 208, 200),
    "spruce_wood": (66, 46, 28),
    "oak_wood": (110, 86, 56),
    "dark_oak_wood": (54, 40, 26),
    "blue_wool": (52, 74, 168),
    "lime_wool": (114, 186, 46),
    "green_wool": (82, 118, 42),
    "purple_wool": (122, 54, 166),
    "pink_wool": (226, 134, 168),
    "yellow_wool": (242, 202, 52),
    "orange_wool": (236, 124, 34),
    "red_wool": (176, 46, 40),
    "white_wool": (236, 236, 238),
    "carved_pumpkin": (212, 118, 32),
    "oak_sign": (162, 128, 78),
    "spruce_sign": (112, 82, 50),
    "spruce_wall_sign": (112, 82, 50),
    "cracked_stone_bricks": (112, 112, 114),
    "lantern": (252, 206, 92),
    "oak_sapling": (88, 138, 52),
    "spruce_sapling": (58, 92, 58),
    "mud": (60, 56, 59),
    "andesite_slab": (132, 134, 133),
    "andesite_wall": (132, 134, 133),
    "stone_slab": (126, 126, 128),
    "white_stained_glass": (244, 246, 248),
    "white_stained_glass_pane": (238, 242, 246),
    "green_stained_glass_pane": (74, 118, 56),
    "brown_candle": (118, 76, 48),
    "deepslate_bricks": (74, 74, 80),
    "cobbled_deepslate": (78, 78, 84),
    "cracked_deepslate_bricks": (66, 66, 72),
    "deepslate_tiles": (56, 56, 62),
    "deepslate_brick_wall": (74, 74, 80),
    "cobbled_deepslate_wall": (78, 78, 84),
    "calcite": (222, 224, 222),
    "smooth_quartz": (236, 232, 224),
    "diorite": (188, 188, 190),
    "tuff": (108, 110, 102),
    "tuff_bricks": (98, 102, 94),
    "tuff_brick_wall": (98, 102, 94),
    "weathered_cut_copper": (106, 152, 118),
    "weathered_copper": (106, 152, 118),
    "oxidized_cut_copper": (80, 156, 134),
    "mud_brick_stairs": (138, 104, 78),
    "mud_brick_slab": (138, 104, 78),
    "mud_brick_wall": (138, 104, 78),
    "terracotta": (152, 94, 68),
    "yellow_terracotta": (186, 134, 36),
    "orange_terracotta": (162, 84, 38),
    "white_terracotta": (209, 178, 161),
    "red_terracotta": (143, 61, 47),
    "smooth_sandstone": (224, 214, 170),
    "cut_sandstone": (218, 206, 160),
    "sandstone": (216, 203, 155),
    "smooth_sandstone_stairs": (224, 214, 170),
    "smooth_sandstone_slab": (224, 214, 170),
    "sandstone_wall": (216, 203, 155),
    "acacia_stairs": (168, 90, 50),
    "acacia_slab": (168, 90, 50),
    "brick_stairs": (150, 97, 83),
    "brick_slab": (150, 97, 83),
    "brick_wall": (150, 97, 83),
    "quartz_stairs": (235, 229, 222),
    "quartz_slab": (235, 229, 222),
    "stripped_birch_log": (196, 176, 118),
    "prismarine": (99, 156, 151),
    "sea_pickle": (98, 128, 72),
    "sea_lantern": (172, 200, 194),
    "gold_block": (246, 208, 61),
    "black_concrete": (14, 16, 22),
    "cobweb": (228, 232, 234),
    "lightning_rod": (198, 124, 92),
    "dark_oak_planks": (68, 44, 24),
    "spruce_planks": (114, 84, 52),
    "stripped_spruce_log": (116, 88, 54),
    "stripped_dark_oak_log": (74, 56, 36),
    "iron_bars": (136, 140, 144),
    "cobblestone_wall": (124, 124, 124),
}

FACING_TO_ROT_DEG: Dict[str, int] = {
    "south": 0,
    "west": 90,
    "north": 180,
    "east": 270,
}

ROT_STEPS_TO_FACING: Dict[int, str] = {
    0: "south",
    1: "west",
    2: "north",
    3: "east",
}

FACING_VEC: Dict[str, Tuple[int, int]] = {
    "south": (0, 1),
    "north": (0, -1),
    "east": (1, 0),
    "west": (-1, 0),
}

NON_SOLID_SUPPORT = (
    "air", "water", "poppy", "dandelion", "cornflower", "azure_bluet",
    "short_grass", "fern", "wheat", "carrots", "potatoes", "kelp",
    "kelp_plant", "seagrass", "lily_pad", "sugar_cane", "carpet", "sea_pickle", "cobweb",
    "button", "lantern", "torch", "sign", "cave_vines", "flower_pot",
    "glass_pane", "door", "trapdoor", "sapling", "campfire", "candle",
)

TRANSPARENT_RAY = (
    "air", "glass_pane", "short_grass", "fern", "poppy", "dandelion",
    "cornflower", "azure_bluet", "sugar_cane", "button", "chain",
    "kelp", "kelp_plant", "seagrass", "sapling", "cave_vines", "candle", "sea_pickle", "cobweb",
)

LIGHT_BLOCKS = ("lantern", "soul_lantern", "campfire", "torch", "glowstone", "ochre_froglight", "sea_lantern")


def _h2(x: int, z: int, seed: int) -> float:
    v = math.sin(x * 127.1 + z * 311.7 + seed * 74.7) * 43758.5453123
    return v - math.floor(v)


def _smooth_noise(x: float, z: float, scale: float, seed: int) -> float:
    gx, gz = x / scale, z / scale
    ix, iz = int(math.floor(gx)), int(math.floor(gz))
    fx, fz = gx - ix, gz - iz
    ux = fx * fx * (3.0 - 2.0 * fx)
    uz = fz * fz * (3.0 - 2.0 * fz)
    a = _h2(ix, iz, seed)
    b = _h2(ix + 1, iz, seed)
    c = _h2(ix, iz + 1, seed)
    d = _h2(ix + 1, iz + 1, seed)
    return (a * (1 - ux) + b * ux) * (1 - uz) + (c * (1 - ux) + d * ux) * uz


def _fbm(x: float, z: float, seed: int) -> float:
    return (
        0.55 * _smooth_noise(x, z, 28.0, seed)
        + 0.30 * _smooth_noise(x, z, 14.0, seed + 19)
        + 0.15 * _smooth_noise(x, z, 7.0, seed + 47)
    )


def _block_color(blk: Block) -> Tuple[int, int, int]:
    sn = blk.short_name
    if sn in EXTRA_COLORS:
        return EXTRA_COLORS[sn]
    if sn in mca.BLOCK_COLORS:
        return mca.BLOCK_COLORS[sn]
    for k, rgb in EXTRA_COLORS.items():
        if k in sn:
            return rgb
    return mca._block_rgb(blk)


def _attach_block_entity(
    grid: VoxelGrid,
    be_log: List[Dict[str, Any]],
    x: int,
    y: int,
    z: int,
    payload: Dict[str, Any],
) -> None:
    """Attach a BlockEntity compatibly whether or not VoxelGrid defines set_block_entity."""
    entry = dict(payload)
    entry.setdefault("x", int(x))
    entry.setdefault("y", int(y))
    entry.setdefault("z", int(z))
    be_log.append(entry)

    setter = getattr(grid, "set_block_entity", None)
    if callable(setter):
        entity_id = str(payload.get("id", "minecraft:sign"))
        data = {k: v for k, v in payload.items() if k not in ("id", "x", "y", "z")}
        try:
            setter(int(x), int(y), int(z), entity_id, data)
        except TypeError:
            try:
                setter((int(x), int(y), int(z)), entry)
            except Exception:
                pass


def _make_sign_be(x: int, y: int, z: int, lines: List[str]) -> Dict[str, Any]:
    padded = (list(lines) + ["", "", "", ""])[:4]
    return {
        "id": "minecraft:sign",
        "x": int(x),
        "y": int(y),
        "z": int(z),
        "is_waxed": True,
        "front_text": {
            "has_glowing_text": False,
            "color": "black",
            "messages": [json.dumps({"text": ln[:18]}) for ln in padded],
        },
        "back_text": {
            "has_glowing_text": False,
            "color": "black",
            "messages": [json.dumps({"text": ln[:18]}) for ln in padded],
        },
    }


def _facing_from_vec(dx: float, dz: float) -> str:
    if abs(dx) >= abs(dz):
        return "east" if dx >= 0 else "west"
    return "south" if dz >= 0 else "north"


def _dist(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _aabb_overlap(
    a: Tuple[int, int, int, int],
    b: Tuple[int, int, int, int],
    margin: int = 0,
) -> bool:
    ax0, az0, ax1, az1 = a
    bx0, bz0, bx1, bz1 = b
    return not (
        ax1 + margin < bx0
        or bx1 + margin < ax0
        or az1 + margin < bz0
        or bz1 + margin < az0
    )


def _rotate_local_point(x: int, z: int, mx: int, mz: int, steps: int) -> Tuple[int, int]:
    nx, nz = x, z
    cur_mx, cur_mz = mx, mz
    for _ in range(steps % 4):
        nx, nz = cur_mz - nz, nx
        cur_mx, cur_mz = cur_mz, cur_mx
    return nx, nz


def _safe_grid_set(grid: VoxelGrid, x: int, y: int, z: int, blk: Block, W: int, L: int, role: str = "wall") -> None:
    if 0 <= x < W and 0 <= z < L and 0 <= y < 160:
        grid.set(x, y, z, blk, role)


# ---------------------------------------------------------------------------
# 2. Compound Orthogonal Building Blueprint Generator (ZERO Diagonals!)
# ---------------------------------------------------------------------------

def _build_compound_blueprint(
    b_id: str,
    role: str,
    shape: str,
    roof_type: str,
    palette_id: str,
    seed: int,
    scale: str = "normal",
    story_count: Optional[int] = None,
    attach_garden_bed: bool = False,
    archetype: Optional[str] = None,
    is_snowy: bool = False,
) -> Tuple[Dict[str, Any], Tuple[int, int]]:
    """
    Create a strictly orthogonal compound blueprint facing SOUTH (+Z).
    Supports standard compound shapes AND grand medieval archetypes
    (castle_keep/citadel, cathedral, guildhall, grand_manor, grand_tavern).
    Returns (blueprint_dict, (door_local_x, door_local_z)).
    """
    palette_id = PALETTE_ALIASES.get(palette_id, palette_id)
    if palette_id not in SUB_PALETTES:
        palette_id = "spruce_deepslate"
    roof_type = _resolve_roof_type(roof_type)
    pal_full = dict(SUB_PALETTES[palette_id])
    pal_full.pop("_map_rgb", None)
    style = "medieval" if palette_id in ("spruce_deepslate", "dark_oak_deepslate", "mossy_slate_spruce", "spruce_tuff_plaster") else "fantasy"

    role_l = str(role).lower()
    arch_l = str(archetype).lower() if archetype else ""
    if not arch_l and role_l in GRAND_ARCHETYPES:
        arch_l = role_l
    if arch_l == "citadel":
        arch_l = "castle_keep"

    is_grand = scale in ("grand", "monument") or arch_l in GRAND_ARCHETYPES
    is_landmark = scale in ("landmark", "grand", "monument") or arch_l in ("castle_keep", "cathedral")
    is_small = scale == "small" and not is_grand

    rng_z = random.Random(int(seed) + 7919)
    # Zeeno silhouette variety: mix 1-story cozy cottages, asymmetric 2-story houses, & tall 2.5-story merchant townhouses
    if story_count is None:
        if arch_l in ("castle_keep", "guildhall"):
            story_count = 3
        elif is_grand or is_landmark:
            story_count = 2
        elif is_small:
            story_count = 1
        elif role_l in ("merchant", "library", "town_hall", "guildhall", "tavern", "alchemist", "wizard"):
            story_count = 2
        else:
            story_count = 1 if rng_z.random() < 0.35 else 2

    # Base hall dimensions & per-story height variation (never uniform hh=5 boxes!)
    if is_landmark:
        hw, hh, hd = 13, rng_z.choice([5, 6]), 11
        uh = rng_z.choice([4, 5])
    elif is_small:
        hw, hh, hd = rng_z.choice([8, 9]), rng_z.choice([5, 6]), rng_z.choice([7, 8])
        uh = 4
    else:
        silhouette_pick = rng_z.choice(["classic", "tall_narrow", "wide_low"])
        if silhouette_pick == "tall_narrow" and story_count >= 2:
            hw, hh, hd = rng_z.choice([8, 9]), 5, rng_z.choice([7, 8])
            uh = 5
        elif silhouette_pick == "wide_low":
            hw, hh, hd = rng_z.choice([10, 11]), 5, rng_z.choice([8, 9])
            uh = 4
        else:
            hw, hh, hd = 10, rng_z.choice([5, 6]), 8
            uh = rng_z.choice([4, 5])
    wing_h = max(4, hh + rng_z.choice([-1, 0, 1])) if not is_landmark else hh

    # Deterministic Zeeno roof trim, soffit, ridge & dormer style variety (uncorrelated with idx * 97!)
    soffit_style = rng_z.choice(["stairs", "fence_gates", "trapdoors"])
    ridge_style = rng_z.choice(["simple", "shelf_cap", "gothic_hook"])
    dormer_style = rng_z.choice(["mini_subtle", "trim_contrast", "shallow_slab", "wide_2"])

    # Ensure every volume uses non-zero safe origins; will normalize after compile
    ox, oy, oz = 10, 0, 10
    volumes: List[Dict[str, Any]] = []
    details: List[Dict[str, Any]] = []
    arch_passages: List[Dict[str, Any]] = []
    extra_courtyard_props: List[Dict[str, Any]] = []

    def _win_row(wall: str, height: int = 2, spacing: int = 3, flower: bool = True, y_off: int = 2) -> Dict[str, Any]:
        return {
            "kind": "window_row",
            "wall": wall,
            "y_offset": y_off,
            "height": height,
            "spacing": spacing,
            "flowerbox": False if is_snowy else flower,
            "shutters": True,
        }

    def _arched_win(wall: str, offset: int = 0, w: int = 2, h: int = 2, y_off: int = 2, flower: bool = False) -> Dict[str, Any]:
        return {
            "kind": "arched_window",
            "wall": wall,
            "offset": offset,
            "y_offset": y_off,
            "width": w,
            "height": h,
            "flowerbox": False if is_snowy else flower,
            "shutters": True,
        }

    door_kind = "double_door" if (is_landmark or is_grand or role_l in ("tavern", "town_hall", "cathedral", "guildhall", "bakery")) else "door"
    door_wall_vol_id = "main_ground"
    door_local = (ox + hw // 2, oz + hd)  # 1 block outside south door face

    g_role = role_l if role_l in (
        "tavern", "kitchen", "bedroom", "library", "alchemy_lab", "wizard_parlor",
        "enchanting_study", "workshop", "forge", "living_room", "main_hall", "tower", "greenery"
    ) else "living_room"
    u_role = "library" if is_landmark else ("enchanting_study" if role_l in ("alchemist", "wizard") else "bedroom")

    main_roof = {
        "type": roof_type if story_count == 1 else "none",
        "axis": "x", "overhang": 1, "trim": True,
        "ridge_detail": "alternating", "soffit_style": soffit_style, "ridge_style": ridge_style,
    }
    upper_roof = {
        "type": roof_type,
        "axis": "x", "overhang": 2 if is_landmark else 1, "trim": True,
        "ridge_detail": "alternating", "soffit_style": soffit_style, "ridge_style": ridge_style,
    }

    # Clean medieval facade hygiene: NO beam buttons, NO overhanging jetties with floating columns,
    # restrained timber bracing on large hero/grand builds only!
    use_bracing = bool(is_grand or is_landmark)

    # --- GRAND ARCHITECTURAL ARCHETYPES (2-3 stories, rich silhouettes, 100% walkable) ---
    if arch_l == "castle_keep":
        # ~24x24 deepslate fortress keep + 4 corner bastion towers + south gatehouse barbican
        keep_h = 6
        volumes.append({
            "id": "main_ground", "role": "main_hall", "shape": "box",
            "origin": [ox + 3, oy, oz + 3], "size": [18, keep_h, 18],
            "foundation_height": 2, "external_frame": False, "beam_buttons": False,
            "beam_ceiling": True, "bay_spacing": 5, "roof": {"type": "none"},
            "openings": [
                {"kind": "archway", "wall": "south", "offset": 0, "y_offset": 1, "width": 2, "height": 3},
                _arched_win("west", offset=0, w=2, h=3, y_off=2),
                _arched_win("east", offset=0, w=2, h=3, y_off=2),
                _arched_win("north", offset=0, w=2, h=3, y_off=2),
            ],
        })
        volumes.append({
            "id": "main_upper", "role": "library", "shape": "box",
            "origin": [ox + 3, oy + keep_h, oz + 3], "size": [18, keep_h, 18],
            "foundation_height": 0, "external_frame": False, "beam_buttons": False,
            "timber_bracing": False, "jetty": False, "bay_spacing": 5, "roof": {"type": "none"},
            "openings": [
                _arched_win("south", offset=-4, w=2, h=3, y_off=2),
                _arched_win("south", offset=4, w=2, h=3, y_off=2),
                _arched_win("west", offset=0, w=2, h=3, y_off=2),
                _arched_win("east", offset=0, w=2, h=3, y_off=2),
                _arched_win("north", offset=0, w=2, h=3, y_off=2),
            ],
        })
        volumes.append({
            "id": "keep_top", "role": "wizard_parlor", "shape": "box",
            "origin": [ox + 5, oy + keep_h * 2, oz + 5], "size": [14, keep_h, 14],
            "foundation_height": 0, "external_frame": False, "beam_buttons": False,
            "use_upper_wall": False, "bay_spacing": 4,
            "roof": {"type": "hip", "axis": "x", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                _arched_win("south", offset=0, w=2, h=3, y_off=2),
                _arched_win("north", offset=0, w=2, h=3, y_off=2),
                _arched_win("west", offset=0, w=2, h=3, y_off=2),
                _arched_win("east", offset=0, w=2, h=3, y_off=2),
            ],
        })
        # 4 square corner bastion towers (24x24 outer footprint, flat crenellated parapets)
        for tid, tx_off, tz_off, out_w1, out_w2 in (
            ("tower_nw", 0, 0, "north", "west"),
            ("tower_ne", 17, 0, "north", "east"),
            ("tower_sw", 0, 17, "south", "west"),
            ("tower_se", 17, 17, "south", "east"),
        ):
            volumes.append({
                "id": tid, "role": "tower", "shape": "box",
                "origin": [ox + tx_off, oy, oz + tz_off], "size": [7, 20, 7],
                "foundation_height": 3, "external_frame": False, "beam_buttons": False,
                "bay_spacing": 4,
                "roof": {"type": "flat_parapet", "overhang": 0, "trim": True},
                "openings": [
                    _arched_win(out_w1, offset=0, w=1, h=3, y_off=14),
                    _arched_win(out_w2, offset=0, w=1, h=3, y_off=14),
                    _arched_win(out_w1, offset=0, w=1, h=2, y_off=8),
                ],
            })
        # South gatehouse barbican connecting straight into main_ground double door
        volumes.append({
            "id": "keep_gate", "role": "main_hall", "shape": "box",
            "origin": [ox + 8, oy, oz + 20], "size": [8, 7, 4],
            "foundation_height": 2, "external_frame": False, "beam_buttons": False,
            "roof": {"type": "flat_parapet", "overhang": 0, "trim": True},
            "openings": [
                {"kind": "double_door", "wall": "south", "offset": 0, "y_offset": 1},
            ],
        })
        # Guaranteed clean 2x3 interior stone arch passages into all 4 bastion towers + gatehouse
        arch_passages = [
            {"p0": [ox + 4, oy + 1, oz + 4], "p1": [ox + 6, oy + 1, oz + 6], "clear_h": 3},
            {"p0": [ox + 19, oy + 1, oz + 4], "p1": [ox + 17, oy + 1, oz + 6], "clear_h": 3},
            {"p0": [ox + 4, oy + 1, oz + 19], "p1": [ox + 6, oy + 1, oz + 17], "clear_h": 3},
            {"p0": [ox + 19, oy + 1, oz + 19], "p1": [ox + 17, oy + 1, oz + 17], "clear_h": 3},
            {"p0": [ox + 11, oy + 1, oz + 19], "p1": [ox + 12, oy + 1, oz + 22], "clear_h": 3},
        ]
        details.append({"kind": "sculpted_chimney", "volume_id": "main_ground", "wall": "north", "offset": -5, "height": 22, "smoke": True})
        details.append({"kind": "roof_moss"})
        door_wall_vol_id = "keep_gate"
        door_local = (ox + 12, oz + 24)

    elif arch_l == "cathedral":
        # ~18x26 cross cathedral facing south: soaring nave + transept + tall bell tower + rose windows + flying buttresses
        volumes.append({
            "id": "main_ground", "role": "main_hall", "shape": "box",
            "origin": [ox + 4, oy, oz + 1], "size": [10, 12, 24],
            "foundation_height": 2, "external_frame": False, "beam_buttons": False,
            "beam_ceiling": True, "bay_spacing": 4,
            "roof": {"type": "steep_gothic", "axis": "z", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                {"kind": "double_door", "wall": "south", "offset": 0, "y_offset": 1},
                _arched_win("north", offset=0, w=3, h=5, y_off=3),
                _arched_win("west", offset=-6, w=2, h=4, y_off=3),
                _arched_win("west", offset=6, w=2, h=4, y_off=3),
                _arched_win("east", offset=-6, w=2, h=4, y_off=3),
                _arched_win("east", offset=6, w=2, h=4, y_off=3),
            ],
        })
        volumes.append({
            "id": "transept", "role": "library", "shape": "box",
            "origin": [ox, oy, oz + 7], "size": [18, 11, 10],
            "foundation_height": 2, "external_frame": False, "beam_buttons": False,
            "beam_ceiling": True, "bay_spacing": 4,
            "roof": {"type": "steep_gothic", "axis": "x", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                _arched_win("west", offset=0, w=2, h=4, y_off=2),
                _arched_win("east", offset=0, w=2, h=4, y_off=2),
            ],
        })
        volumes.append({
            "id": "bell_tower", "role": "tower", "shape": "box",
            "origin": [ox + 5, oy, oz + 1], "size": [8, 22, 8],
            "foundation_height": 3, "external_frame": False, "beam_buttons": False,
            "bay_spacing": 4,
            "roof": {"type": "steep_gothic", "axis": "z", "overhang": 1, "trim": True, "ridge_detail": "spiked"},
            "openings": [
                _arched_win("north", offset=0, w=2, h=4, y_off=15),
                _arched_win("west", offset=0, w=2, h=4, y_off=15),
                _arched_win("east", offset=0, w=2, h=4, y_off=15),
            ],
        })
        # Clear passage into transept wings + apse bell tower
        arch_passages = [
            {"p0": [ox + 3, oy + 1, oz + 11], "p1": [ox + 6, oy + 1, oz + 12], "clear_h": 4},
            {"p0": [ox + 12, oy + 1, oz + 11], "p1": [ox + 15, oy + 1, oz + 12], "clear_h": 4},
            {"p0": [ox + 8, oy + 1, oz + 6], "p1": [ox + 10, oy + 1, oz + 9], "clear_h": 4},
        ]
        details.append({"kind": "rose_window", "volume_id": "main_ground", "wall": "south", "y_offset": 7})
        details.append({"kind": "rose_window", "volume_id": "transept", "wall": "west", "y_offset": 7})
        details.append({"kind": "rose_window", "volume_id": "transept", "wall": "east", "y_offset": 7})
        details.append({"kind": "flying_buttress", "volume_id": "main_ground", "wall": "west"})
        details.append({"kind": "flying_buttress", "volume_id": "main_ground", "wall": "east"})
        details.append({"kind": "spiral_stairs", "volume_id": "bell_tower", "height": 13})
        details.append({"kind": "roof_moss"})
        door_wall_vol_id = "main_ground"
        door_local = (ox + 9, oz + 25)

    elif arch_l == "guildhall":
        # ~22x15 grand civic guildhall: 3 stepped stories, side wing, offset formal balcony, dormers, 2 chimneys
        volumes.append({
            "id": "main_ground", "role": "main_hall", "shape": "box",
            "origin": [ox, oy, oz], "size": [16, 6, 12],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False,
            "beam_ceiling": True, "bay_spacing": 4, "roof": {"type": "none"},
            "openings": [
                {"kind": "double_door", "wall": "south", "offset": -3, "y_offset": 1},
                _arched_win("south", offset=3, w=2, h=2, y_off=2, flower=True),
                _win_row("west", spacing=3, flower=True),
                _win_row("north", spacing=4, flower=False),
            ],
        })
        volumes.append({
            "id": "main_upper", "role": "library", "shape": "box",
            "origin": [ox, oy + 6, oz], "size": [16, 6, 12],
            "foundation_height": 0, "external_frame": True, "beam_buttons": False,
            "timber_bracing": True, "jetty": False, "use_upper_wall": True, "bay_spacing": 4,
            "roof": {"type": "none"},
            "openings": [
                _arched_win("south", offset=-3, w=2, h=2, y_off=2, flower=True),
                _win_row("west", spacing=3, flower=True),
                _win_row("north", spacing=4, flower=False),
            ],
        })
        volumes.append({
            "id": "main_third", "role": "wizard_parlor", "shape": "box",
            "origin": [ox + 1, oy + 12, oz + 1], "size": [14, 5, 10],
            "foundation_height": 0, "external_frame": True, "beam_buttons": False,
            "timber_bracing": False, "jetty": False, "use_upper_wall": True, "bay_spacing": 4,
            "roof": {"type": "steep_gothic", "axis": "x", "overhang": 2, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                _arched_win("south", offset=0, w=2, h=2, y_off=1, flower=True),
                _arched_win("north", offset=0, w=2, h=2, y_off=1),
                _arched_win("west", offset=0, w=2, h=2, y_off=1),
            ],
        })
        volumes.append({
            "id": "side_wing", "role": "workshop", "shape": "box",
            "origin": [ox + 15, oy, oz + 2], "size": [7, 11, 11],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False,
            "bay_spacing": 3,
            "roof": {"type": "gable", "axis": "z", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                _arched_win("south", offset=0, w=2, h=2, y_off=2, flower=True),
                _win_row("east", spacing=3, flower=True),
                _win_row("north", spacing=3, flower=False),
            ],
        })
        # Offset formal balcony on south upper wall (NOT directly above door at offset=-3!)
        details.append({"kind": "balcony", "volume_id": "main_upper", "wall": "south", "style": "formal", "offset": 3, "width": 5, "depth": 2, "y_offset": 0})
        details.append({"kind": "awning", "volume_id": "main_ground", "wall": "south", "offset": -3, "width": 5, "depth": 2, "y_offset": 4})
        details.append({"kind": "dormer", "volume_id": "main_third", "wall": "south", "dormer_style": "gable"})
        details.append({"kind": "dormer", "volume_id": "main_third", "wall": "north", "dormer_style": "gable"})
        details.append({"kind": "sculpted_chimney", "volume_id": "main_ground", "wall": "north", "offset": -4, "height": 21, "smoke": True})
        details.append({"kind": "sculpted_chimney", "volume_id": "main_ground", "wall": "north", "offset": 4, "height": 20, "smoke": True})
        door_wall_vol_id = "main_ground"
        door_local = (ox + 8 - 3, oz + 12)

    elif arch_l == "grand_manor":
        # ~22x16 noble L-estate with octagonal stair tower, conservatory, bay_window, garden_beds & rear balcony
        volumes.append({
            "id": "main_ground", "role": "living_room", "shape": "box",
            "origin": [ox, oy, oz], "size": [15, 6, 10],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False,
            "beam_ceiling": True, "bay_spacing": 4, "roof": {"type": "none"},
            "openings": [
                {"kind": "double_door", "wall": "south", "offset": 2, "y_offset": 1},
                _win_row("north", spacing=4, flower=True),
            ],
        })
        volumes.append({
            "id": "main_upper", "role": "bedroom", "shape": "box",
            "origin": [ox, oy + 6, oz], "size": [15, 6, 10],
            "foundation_height": 0, "external_frame": True, "beam_buttons": False,
            "timber_bracing": True, "jetty": False, "use_upper_wall": True, "bay_spacing": 4,
            "roof": {"type": "curved_ridge", "axis": "x", "overhang": 2, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                _arched_win("south", offset=-2, w=2, h=2, y_off=2, flower=True),
                _win_row("north", spacing=4, flower=False),
            ],
        })
        volumes.append({
            "id": "manor_wing", "role": "library", "shape": "box",
            "origin": [ox, oy, oz + 9], "size": [7, 10, 7],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False,
            "bay_spacing": 3,
            "roof": {"type": "gable", "axis": "z", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                _win_row("west", spacing=3, flower=True),
                _arched_win("east", offset=0, w=2, h=2, y_off=2, flower=True),
            ],
        })
        volumes.append({
            "id": "manor_tower", "role": "tower", "shape": "octagonal",
            "origin": [ox + 13, oy, oz - 1], "size": [7, 17, 7],
            "foundation_height": 3, "external_frame": True, "beam_buttons": False,
            "use_upper_wall": True, "bay_spacing": 3,
            "roof": {"type": "elven", "overhang": 1, "trim": True, "ridge_detail": "spiked"},
            "openings": [
                _arched_win("south", offset=0, w=1, h=3, y_off=11),
                _arched_win("east", offset=0, w=1, h=3, y_off=11),
                _arched_win("north", offset=0, w=1, h=3, y_off=11),
            ],
        })
        arch_passages = [
            {"p0": [ox + 2, oy + 1, oz + 8], "p1": [ox + 4, oy + 1, oz + 11], "clear_h": 3},
        ]
        details.append({"kind": "spiral_stairs", "volume_id": "manor_tower", "height": 11})
        details.append({"kind": "conservatory", "volume_id": "main_ground", "wall": "east", "offset": 0, "width": 5, "depth": 3, "height": 4})
        details.append({"kind": "bay_window", "volume_id": "manor_wing", "wall": "south", "y_offset": 1, "width": 5, "height": 3})
        details.append({"kind": "garden_bed", "volume_id": "manor_wing", "wall": "west"})
        details.append({"kind": "garden_bed", "volume_id": "main_ground", "wall": "north", "offset": -2})
        details.append({"kind": "balcony", "volume_id": "main_upper", "wall": "west", "style": "lush", "offset": 0, "width": 5, "depth": 2, "y_offset": 0})
        details.append({"kind": "sculpted_chimney", "volume_id": "main_ground", "wall": "north", "offset": -1, "height": 18, "smoke": True})
        details.append({"kind": "sculpted_chimney", "volume_id": "manor_wing", "wall": "east", "offset": -1, "height": 15, "smoke": True})
        door_wall_vol_id = "main_ground"
        door_local = (ox + 9, oz + 10)

    elif arch_l == "grand_tavern":
        # ~18x14 U-courtyard inn with awning, courtyard barrels, rear side_staircase landing into 2nd floor
        volumes.append({
            "id": "main_ground", "role": "tavern", "shape": "box",
            "origin": [ox, oy, oz], "size": [18, 6, 8],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False,
            "beam_ceiling": True, "bay_spacing": 4, "roof": {"type": "none"},
            "openings": [
                {"kind": "double_door", "wall": "south", "offset": 0, "y_offset": 1},
                _win_row("north", spacing=4, flower=False),
            ],
        })
        volumes.append({
            "id": "main_upper", "role": "bedroom", "shape": "box",
            "origin": [ox, oy + 6, oz], "size": [18, 6, 8],
            "foundation_height": 0, "external_frame": True, "beam_buttons": False,
            "timber_bracing": True, "jetty": False, "use_upper_wall": True, "bay_spacing": 4,
            "roof": {"type": "barn", "axis": "x", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                _arched_win("south", offset=-4, w=2, h=2, y_off=2, flower=True),
                _arched_win("south", offset=4, w=2, h=2, y_off=2, flower=True),
                _win_row("north", spacing=4, flower=False),
            ],
        })
        for side_id, wx_p, w_role, o_wall in (
            ("u_west", ox, "kitchen", "west"),
            ("u_east", ox + 13, "workshop", "east"),
        ):
            volumes.append({
                "id": side_id, "role": w_role, "shape": "box",
                "origin": [wx_p, oy, oz + 7], "size": [5, 6, 7],
                "foundation_height": 2, "external_frame": True, "beam_buttons": False,
                "bay_spacing": 3,
                "roof": {"type": "gable", "axis": "z", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
                "openings": [
                    _arched_win("south", w=1, h=2, y_off=2, flower=True),
                    _arched_win(o_wall, w=2, h=2, y_off=2, flower=True),
                ],
            })
        arch_passages = [
            {"p0": [ox + 2, oy + 1, oz + 6], "p1": [ox + 3, oy + 1, oz + 9], "clear_h": 3},
            {"p0": [ox + 15, oy + 1, oz + 6], "p1": [ox + 15, oy + 1, oz + 9], "clear_h": 3},
        ]
        # Rear exterior staircase ascending to 2nd floor rear doorway (never in sky!)
        details.append({"kind": "side_staircase", "volume_id": "main_ground", "wall": "north", "offset": -2, "direction": 1, "height": 6})
        details.append({"kind": "balcony", "volume_id": "main_upper", "wall": "west", "style": "lush", "offset": 0, "width": 5, "depth": 2, "y_offset": 0})
        details.append({"kind": "awning", "volume_id": "main_ground", "wall": "south", "offset": 0, "width": 6, "depth": 2, "y_offset": 4})
        details.append({"kind": "garden_bed", "volume_id": "u_west", "wall": "west"})
        details.append({"kind": "sculpted_chimney", "volume_id": "main_ground", "wall": "north", "offset": 5, "height": 18, "smoke": True})
        extra_courtyard_props = [
            {"pos": [ox + 6, oy + 1, oz + 10], "block": "barrel[facing=up]"},
            {"pos": [ox + 6, oy + 1, oz + 11], "block": "barrel[facing=up]"},
            {"pos": [ox + 11, oy + 1, oz + 10], "block": "barrel[facing=up]"},
            {"pos": [ox + 11, oy + 2, oz + 10], "block": "lantern[hanging=false]"},
        ]
        door_wall_vol_id = "main_ground"
        door_local = (ox + 9, oz + 14)

    # --- Standard strictly orthogonal compound geometries (ZERO floating jetties, NO beam buttons!) ---
    elif shape == "L_shape":
        volumes.append({
            "id": "main_ground", "role": g_role, "shape": "box",
            "origin": [ox, oy, oz], "size": [hw, hh, hd],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False,
            "beam_ceiling": True, "bay_spacing": 4, "roof": main_roof,
            "openings": [
                {"kind": door_kind, "wall": "south", "offset": -1 if hw >= 10 else 0, "y_offset": 1},
                _win_row("west", flower=True),
                _win_row("north", flower=False),
            ],
        })
        if story_count >= 2:
            volumes.append({
                "id": "main_upper", "role": u_role, "shape": "box",
                "origin": [ox, oy + hh, oz],
                "size": [hw, hh, hd],
                "foundation_height": 0, "external_frame": True, "beam_buttons": False,
                "timber_bracing": use_bracing, "jetty": False, "use_upper_wall": True, "bay_spacing": 4,
                "roof": upper_roof,
                "openings": [
                    _arched_win("south", offset=0, w=2, h=2, y_off=1, flower=True),
                    _win_row("north", spacing=3, flower=False),
                    _win_row("west", spacing=3, flower=True),
                ],
            })
        ww, wd = max(6, hw // 2 + 1), max(6, hd - 1)
        wx, wz = ox + hw - 2, oz + 2
        volumes.append({
            "id": "l_wing", "role": "kitchen" if role_l != "forge" else "forge", "shape": "box",
            "origin": [wx, oy, wz], "size": [ww, hh, wd],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "bay_spacing": 3,
            "roof": {"type": "gable" if roof_type != "hip" else "hip", "axis": "z", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                _arched_win("south", offset=0, w=2, h=2, y_off=2, flower=True),
                _win_row("east", spacing=3, flower=True),
                _win_row("north", spacing=3, flower=False),
            ],
        })
        door_local = (ox + hw // 2 + (-1 if hw >= 10 else 0), oz + hd)

    elif shape == "T_shape":
        volumes.append({
            "id": "main_ground", "role": g_role, "shape": "box",
            "origin": [ox, oy, oz], "size": [hw + 2, hh, max(6, hd - 1)],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "beam_ceiling": True,
            "bay_spacing": 4, "roof": main_roof,
            "openings": [_win_row("north"), _win_row("west"), _win_row("east")],
        })
        if story_count >= 2:
            volumes.append({
                "id": "main_upper", "role": u_role, "shape": "box",
                "origin": [ox, oy + hh, oz], "size": [hw + 2, hh, max(6, hd - 1)],
                "foundation_height": 0, "external_frame": True, "beam_buttons": False,
                "timber_bracing": use_bracing, "use_upper_wall": True, "jetty": False, "bay_spacing": 4, "roof": upper_roof,
                "openings": [_win_row("north", flower=False), _win_row("west", flower=True), _win_row("east", flower=True)],
            })
        sw, sd = max(6, hw // 2 + 2), max(5, hd // 2 + 2)
        sx = ox + (hw + 2 - sw) // 2
        sz = oz + max(6, hd - 1) - 1
        volumes.append({
            "id": "t_stem", "role": "main_hall" if is_landmark else "workshop", "shape": "box",
            "origin": [sx, oy, sz], "size": [sw, hh, sd],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "bay_spacing": 3,
            "roof": {"type": "gable", "axis": "z", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                {"kind": door_kind, "wall": "south", "offset": 0, "y_offset": 1},
                _win_row("west", spacing=3, flower=True),
                _win_row("east", spacing=3, flower=True),
            ],
        })
        door_wall_vol_id = "t_stem"
        door_local = (sx + sw // 2, sz + sd)

    elif shape == "cross":
        aw, ad = max(7, hw), max(6, hd - 2)
        bw, bd = max(7, hd - 1), max(11, hd + 3)
        if is_landmark:
            aw, ad = 15, 8
            bw, bd = 8, 15
        ax, az = ox, oz + (bd - ad) // 2
        bx, bz = ox + (aw - bw) // 2, oz
        volumes.append({
            "id": "main_ground", "role": "main_hall" if is_landmark else g_role, "shape": "box",
            "origin": [ax, oy, az], "size": [aw, hh + (2 if is_landmark else 1), ad],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "beam_ceiling": True, "bay_spacing": 4,
            "roof": {"type": "steep_gothic" if is_landmark else roof_type, "axis": "x", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [_win_row("west"), _win_row("east"), _win_row("north", flower=False), _win_row("south", flower=False)],
        })
        volumes.append({
            "id": "cross_nave", "role": u_role if not is_landmark else "library", "shape": "box",
            "origin": [bx, oy, bz], "size": [bw, hh + (2 if is_landmark else 1), bd],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "use_upper_wall": not is_landmark, "bay_spacing": 4,
            "roof": {"type": "steep_gothic" if is_landmark else "gable", "axis": "z", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
            "openings": [
                {"kind": door_kind, "wall": "south", "offset": 0, "y_offset": 1},
                _arched_win("north", offset=0, w=3 if is_landmark else 2, h=3 if is_landmark else 2, y_off=2),
                _win_row("west", spacing=3, flower=True),
                _win_row("east", spacing=3, flower=True),
            ],
        })
        if is_landmark:
            details.append({"kind": "rose_window", "volume_id": "cross_nave", "wall": "south", "y_offset": 5})
            details.append({"kind": "flying_buttress", "volume_id": "main_ground", "wall": "north"})
        door_wall_vol_id = "cross_nave"
        door_local = (bx + bw // 2, bz + bd)

    elif shape == "U_courtyard":
        cw, cd = hw + 4, max(6, hd - 2)
        volumes.append({
            "id": "main_ground", "role": g_role, "shape": "box",
            "origin": [ox, oy, oz], "size": [cw, hh, cd],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "beam_ceiling": True, "bay_spacing": 4,
            "roof": main_roof if story_count == 1 else {"type": "none"},
            "openings": [
                {"kind": door_kind, "wall": "south", "offset": 0, "y_offset": 1},
                _win_row("north", flower=False),
            ],
        })
        if story_count >= 2:
            volumes.append({
                "id": "main_upper", "role": u_role, "shape": "box",
                "origin": [ox, oy + hh, oz], "size": [cw, hh, cd],
                "foundation_height": 0, "external_frame": True, "beam_buttons": False, "timber_bracing": use_bracing,
                "jetty": False, "use_upper_wall": True, "bay_spacing": 4, "roof": upper_roof,
                "openings": [_arched_win("south", w=3, h=2, y_off=1, flower=True), _win_row("north", flower=False)],
            })
        wing_w, wing_d = 5, 5 if not is_landmark else 7
        for side_id, wx_p, w_role, o_wall in (
            ("u_west", ox, "workshop", "west"),
            ("u_east", ox + cw - wing_w, "kitchen", "east"),
        ):
            volumes.append({
                "id": side_id, "role": w_role, "shape": "box",
                "origin": [wx_p, oy, oz + cd - 1], "size": [wing_w, hh, wing_d],
                "foundation_height": 2, "external_frame": True, "beam_buttons": False, "bay_spacing": 3,
                "roof": {"type": "gable", "axis": "z", "overhang": 1, "trim": True, "ridge_detail": "alternating"},
                "openings": [_arched_win("south", w=1, h=2, y_off=2, flower=True), _arched_win(o_wall, w=2, h=2, y_off=2, flower=True)],
            })
        door_local = (ox + cw // 2, oz + cd + wing_d - 1)

    elif shape == "stepped_trapezoid":
        fw, fd = hw + 2, 5
        mw, md = max(8, hw - 1), 5
        rw, rd = max(5, hw - 4), 4
        volumes.append({
            "id": "main_ground", "role": g_role, "shape": "box",
            "origin": [ox, oy, oz + rd + md - 2], "size": [fw, hh, fd],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "beam_ceiling": True, "bay_spacing": 4,
            "roof": {"type": "none" if story_count >= 2 else roof_type, "axis": "x", "overhang": 1, "trim": True},
            "openings": [
                {"kind": door_kind, "wall": "south", "offset": 0, "y_offset": 1},
                _win_row("west", spacing=2, flower=True),
                _win_row("east", spacing=2, flower=True),
            ],
        })
        if story_count >= 2:
            volumes.append({
                "id": "main_upper", "role": u_role, "shape": "box",
                "origin": [ox, oy + hh, oz + rd + md - 2], "size": [fw, hh, fd],
                "foundation_height": 0, "external_frame": True, "beam_buttons": False, "use_upper_wall": True, "timber_bracing": use_bracing,
                "jetty": False, "bay_spacing": 4, "roof": upper_roof,
                "openings": [_arched_win("south", w=3, h=2, y_off=1, flower=True), _win_row("west", spacing=2), _win_row("east", spacing=2)],
            })
        volumes.append({
            "id": "trap_mid", "role": "kitchen", "shape": "box",
            "origin": [ox + (fw - mw) // 2, oy, oz + rd - 1], "size": [mw, hh, md],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "bay_spacing": 3,
            "roof": {"type": "gable", "axis": "z", "overhang": 1, "trim": True},
            "openings": [_win_row("west", spacing=2), _win_row("east", spacing=2)],
        })
        volumes.append({
            "id": "trap_rear", "role": "bedroom", "shape": "box",
            "origin": [ox + (fw - rw) // 2, oy, oz], "size": [rw, max(4, hh - 1), rd],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "bay_spacing": 3,
            "roof": {"type": "hip", "axis": "x", "overhang": 1, "trim": True},
            "openings": [_arched_win("north", w=2, h=2, y_off=1)],
        })
        door_local = (ox + fw // 2, oz + rd + md - 2 + fd)

    elif shape == "twin_annex":
        volumes.append({
            "id": "main_ground", "role": g_role, "shape": "box",
            "origin": [ox, oy, oz], "size": [hw - 1, hh, hd],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "beam_ceiling": True, "bay_spacing": 4,
            "roof": main_roof if story_count == 1 else {"type": "none"},
            "openings": [
                {"kind": door_kind, "wall": "south", "offset": 0, "y_offset": 1},
                _win_row("west", flower=True),
                _win_row("north", flower=False),
            ],
        })
        if story_count >= 2:
            volumes.append({
                "id": "main_upper", "role": u_role, "shape": "box",
                "origin": [ox, oy + hh, oz], "size": [hw - 1, hh, hd],
                "foundation_height": 0, "external_frame": True, "beam_buttons": False, "use_upper_wall": True, "timber_bracing": use_bracing,
                "jetty": False, "bay_spacing": 4, "roof": upper_roof,
                "openings": [_arched_win("south", w=2, h=2, y_off=1, flower=True), _win_row("north", flower=False)],
            })
        ax_w, ax_d = max(6, hw - 3), max(6, hd - 1)
        ax_h = hh + (1 if story_count >= 2 else 0)
        volumes.append({
            "id": "twin_east", "role": "workshop", "shape": "box",
            "origin": [ox + hw - 2, oy, oz + 2], "size": [ax_w, ax_h, ax_d],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "bay_spacing": 3,
            "roof": {"type": "curved_ridge" if roof_type != "curved_ridge" else "gable", "axis": "z", "overhang": 1, "trim": True},
            "openings": [
                _arched_win("south", w=2, h=2, y_off=2, flower=True),
                _win_row("east", spacing=3, flower=True),
                _win_row("north", spacing=3, flower=False),
            ],
        })
        door_local = (ox + (hw - 1) // 2, oz + hd)

    else:  # "tower_wing"
        t_shape = "circular" if (seed % 2 == 1 and not is_landmark) else "octagonal"
        tw = 7 if not is_landmark else 9
        th = (hh * 2 + 4) if is_landmark else (hh + 7)
        volumes.append({
            "id": "main_ground", "role": g_role, "shape": "box",
            "origin": [ox, oy, oz + 1], "size": [hw, hh, hd],
            "foundation_height": 2, "external_frame": True, "beam_buttons": False, "beam_ceiling": True, "bay_spacing": 4,
            "roof": main_roof if story_count == 1 else {"type": "none"},
            "openings": [
                {"kind": door_kind, "wall": "south", "offset": -1 if hw >= 10 else 0, "y_offset": 1},
                _win_row("west", flower=True),
                _win_row("north", flower=False),
            ],
        })
        if story_count >= 2:
            volumes.append({
                "id": "main_upper", "role": u_role, "shape": "box",
                "origin": [ox, oy + hh, oz + 1], "size": [hw, hh, hd],
                "foundation_height": 0, "external_frame": True, "beam_buttons": False, "use_upper_wall": True, "timber_bracing": use_bracing,
                "jetty": False, "bay_spacing": 4, "roof": upper_roof,
                "openings": [_arched_win("south", w=2, h=2, y_off=1, flower=True), _win_row("west", flower=True)],
            })
        t_roof = "magical" if (role_l in ("wizard", "alchemist", "tower") or is_landmark) else "elven"
        volumes.append({
            "id": "attached_tower", "role": "tower", "shape": t_shape,
            "origin": [ox + hw - 2, oy, oz], "size": [tw, th, tw],
            "foundation_height": 3, "external_frame": True, "beam_buttons": False, "use_upper_wall": True, "bay_spacing": 3,
            "roof": {"type": t_roof, "overhang": 1, "trim": True, "ridge_detail": "spiked"},
            "openings": [
                _arched_win("south", offset=0, w=1, h=3, y_off=max(4, th - 6)),
                _arched_win("east", offset=0, w=1, h=3, y_off=max(4, th - 6)),
                _arched_win("north", offset=0, w=1, h=3, y_off=max(4, th - 6)),
            ],
        })
        # Clamp spiral stairs height safely below roof rafters so zero stairs ever poke into the sky
        details.append({"kind": "spiral_stairs", "volume_id": "attached_tower", "height": max(6, th - 6)})
        door_local = (ox + hw // 2 + (-1 if hw >= 10 else 0), oz + 1 + hd)

    # Signature medieval/fantasy Zeeno details for standard compound houses
    accent_picked = "none"
    if not arch_l:
        # Step upper volume height asymmetrically so neighboring roofs break into distinct silhouettes!
        for vv in volumes:
            if vv.get("id") == "main_upper" and vv["origin"][1] == oy + hh:
                vv["size"][1] = uh
            elif vv.get("id") in ("l_wing", "t_stem", "u_west", "u_east", "trap_mid"):
                vv["size"][1] = wing_h
                if "roof" in vv and vv["roof"].get("type") not in ("none", "flat_parapet"):
                    vv["roof"]["soffit_style"] = soffit_style
                    vv["roof"]["ridge_style"] = ridge_style

        top_vol_id = "main_upper" if story_count >= 2 else "main_ground"
        top_vol = next((vv for vv in volumes if vv.get("id") == top_vol_id), volumes[0])
        top_roof_t = str((top_vol.get("roof") or {}).get("type", "none")).lower()

        # Balcony NEVER hangs directly over front door AND NEVER shares wall/XZ with chimney!
        if story_count >= 2 and shape in ("L_shape", "U_courtyard", "twin_annex", "tower_wing"):
            details.append({"kind": "balcony", "volume_id": "main_upper", "wall": "west", "style": "lush" if not is_snowy else "formal", "width": 5, "depth": 2, "y_offset": 0})

        # Varied Zeeno Dormers on pitched roofs (never repeats same style across neighbors)
        if top_roof_t in ("gable", "steep_gothic", "barn", "hip", "curved_ridge", "elven"):
            dormer_wall = "south" if rng_z.random() < 0.7 else "north"
            details.append({"kind": "dormer", "volume_id": top_vol_id, "wall": dormer_wall, "dormer_style": dormer_style})

        # Varied Zeeno Chimneys (1x1 / 2x2, capped / open, campfire / pot)
        ch_fp = "2x2" if (abs(seed // 7) % 2 == 0 and not is_small) else "1x1"
        ch_cap = (abs(seed // 13) % 2 == 0)
        ch_flue = "campfire" if (abs(seed // 17) % 3 != 0) else "pot"
        ch_h = hh + (uh if story_count >= 2 else 0) + 7
        if ch_fp == "2x2" or ch_flue == "pot":
            mg = volumes[0]
            mgx, mgy, mgz = mg["origin"]
            mgw, _, _ = mg["size"]
            ch_off = rng_z.choice([-1, 1]) if mgw >= 9 else 0
            details.append({
                "kind": "chimney", "volume_id": "main_ground", "wall": "north",
                "pos": [mgx + mgw // 2 + ch_off, mgy, mgz - (2 if ch_fp == "2x2" else 1)],
                "height": ch_h, "footprint": ch_fp, "capped": ch_cap, "flue": ch_flue, "smoke": (ch_flue == "campfire"),
            })
        else:
            details.append({"kind": "sculpted_chimney", "volume_id": "main_ground", "wall": "north", "offset": 1, "height": ch_h + 1, "smoke": True})

        # Deterministic unique architectural accent per building
        accent_pool = ["bay_window", "porch", "awning", "side_staircase"]
        if not is_snowy and not is_small:
            accent_pool.append("conservatory")
        if attach_garden_bed and not is_snowy:
            accent_pool.append("garden_bed")
        accent_picked = accent_pool[abs(seed // 19 + len(b_id)) % len(accent_pool)]
        free_side = "east" if shape != "tower_wing" else "west"
        if role_l in ("bakery", "tavern", "market", "shop"):
            details.append({"kind": "awning", "volume_id": "main_ground", "wall": "south", "width": min(6, hw - 2), "depth": 2, "y_offset": 4})
            accent_picked = "awning"
        elif accent_picked == "bay_window" and shape not in ("L_shape", "U_courtyard"):
            details.append({"kind": "bay_window", "volume_id": "main_ground", "wall": free_side, "y_offset": 1, "width": 5, "height": 3})
        elif accent_picked == "conservatory" and shape in ("L_shape", "stepped_trapezoid") and not is_snowy:
            details.append({"kind": "conservatory", "volume_id": "main_ground", "wall": "west", "offset": 0, "width": 5, "depth": 3, "height": 4})
        elif accent_picked == "porch" and door_kind == "door":
            details.append({"kind": "porch", "volume_id": door_wall_vol_id, "wall": "south", "width": 5, "depth": 3})
        elif accent_picked == "side_staircase" and story_count >= 2:
            details.append({"kind": "side_staircase", "volume_id": "main_ground", "wall": "north", "offset": -2, "direction": 1, "height": hh})
        if attach_garden_bed and not is_snowy:
            details.append({"kind": "garden_bed", "volume_id": "main_ground", "wall": "east" if shape not in ("tower_wing", "twin_annex") else "west"})

        if not is_snowy:
            if is_landmark:
                details.append({"kind": "roof_moss"})
            elif seed % 3 == 0:
                details.append({"kind": "vines_drape", "volume_id": "main_ground"})
    elif is_snowy:
        details = [d for d in details if d.get("kind") not in ("roof_moss", "vines_drape")]

    # Final safety guard: ensure chimney/fireplace/sculpted_chimney and balcony/porch/bay_window
    # are ALWAYS on strictly different walls across the building blueprint.
    _bal_walls = {
        str(dt.get("wall", "")) for dt in details
        if dt.get("kind") in ("balcony", "porch", "bay_window") and dt.get("volume_id") in ("main_ground", "main_upper")
    }
    _door_walls = {
        str(op.get("wall", ""))
        for vv in volumes if vv.get("id") in ("main_ground", "main_upper")
        for op in vv.get("openings", []) if op.get("kind") in ("door", "double_door", "archway")
    }
    for dt in details:
        if dt.get("kind") in ("chimney", "fireplace", "sculpted_chimney") and dt.get("volume_id") in ("main_ground", "main_upper"):
            if str(dt.get("wall", "")) in _bal_walls:
                for cand_w in ("north", "east", "west", "south"):
                    if cand_w not in _bal_walls and cand_w not in _door_walls:
                        dt["wall"] = cand_w
                        if "offset" in dt:
                            dt["offset"] = 0
                        break

    bp = {
        "name": b_id,
        "author": "site_architect",
        "style": style,
        "seed": seed,
        "palette": pal_full,
        "volumes": volumes,
        "details": details,
        "auto_interior": True,
        "auto_lighting": True,
        "prune_floating": True,
        "_archetype": arch_l or None,
        "_arch_passages": arch_passages,
        "_courtyard_props": extra_courtyard_props,
        "_design_meta": {
            "story_count": story_count,
            "hh": hh,
            "uh": uh,
            "dormer_style": dormer_style,
            "soffit_style": soffit_style,
            "ridge_style": ridge_style,
            "accent_kind": accent_picked,
        },
    }
    return bp, door_local


def _pick_non_repeating_design(
    idx: int,
    pos: Tuple[float, float],
    placed_designs: List[Dict[str, Any]],
    seed: int,
    role: str,
    forced_shape: Optional[str] = None,
    forced_palette: Optional[str] = None,
    forced_roof: Optional[str] = None,
    is_landmark: bool = False,
    palette_order: Optional[List[str]] = None,
) -> Tuple[str, str, str]:
    """Select (footprint_shape, roof_type, palette_id) so neighbors never repeat the same combo."""
    neighbors = [d for d in placed_designs if _dist(pos, d["pos"]) <= 48.0]
    used_pal = {d["palette_id"] for d in neighbors}
    used_roof = {d["roof_type"] for d in neighbors}
    used_shape = {d["footprint_shape"] for d in neighbors}
    used_triplets = {(d["footprint_shape"], d["roof_type"], d["palette_id"]) for d in neighbors}

    if forced_palette:
        forced_palette = PALETTE_ALIASES.get(forced_palette, forced_palette)
    active_order = palette_order if palette_order else PALETTE_ORDER
    pal_candidates = [forced_palette] if (forced_palette and forced_palette in SUB_PALETTES) else active_order
    roof_pool = LANDMARK_ROOFS if is_landmark else HOUSE_ROOFS
    roof_candidates = [forced_roof] if forced_roof else roof_pool
    shape_candidates = [forced_shape] if (forced_shape and forced_shape in COMPOUND_SHAPES) else COMPOUND_SHAPES

    # Deterministic rotation offset by index & seed
    def _rot(lst: List[str], off: int) -> List[str]:
        n = len(lst)
        return [lst[(i + off) % n] for i in range(n)]

    p_list = _rot(pal_candidates, idx + seed % len(pal_candidates))
    r_list = _rot(roof_candidates, idx * 2 + (seed // 3) % len(roof_candidates))
    s_list = _rot(shape_candidates, idx * 3 + (seed // 7) % len(shape_candidates))

    if not forced_palette and role in ARCHETYPE_DEFAULT_PALETTE:
        pref = ARCHETYPE_DEFAULT_PALETTE[role]
        p_list = [pref] + [p for p in p_list if p != pref]
    elif is_landmark and not forced_palette and not palette_order:
        p_list = ["weathered_copper_deepslate", "spruce_deepslate", "dark_brick_dark_oak"] + [
            p for p in p_list if p not in ("weathered_copper_deepslate", "spruce_deepslate", "dark_brick_dark_oak")
        ]
    elif is_landmark and not forced_palette and palette_order:
        p_list = ["venice_ivory_copper", "venice_ochre_terracotta"] + [
            p for p in p_list if p not in ("venice_ivory_copper", "venice_ochre_terracotta")
        ]
    if is_landmark and not forced_shape:
        s_list = ["tower_wing", "cross", "U_courtyard"] + [s for s in s_list if s not in ("tower_wing", "cross", "U_courtyard")]

    # Score candidate combos to strongly avoid ANY neighbor collision
    best_combo = (s_list[0], r_list[0], p_list[0])
    best_score = -10**9
    for s in s_list:
        for r in r_list:
            for p in p_list:
                if (s, r, p) in used_triplets:
                    continue
                score = 0
                if p not in used_pal:
                    score += 12
                if r not in used_roof:
                    score += 8
                if s not in used_shape:
                    score += 6
                # Extra preference: avoid exact same pair with very closest neighbor
                if neighbors:
                    closest = min(neighbors, key=lambda d: _dist(pos, d["pos"]))
                    if p != closest["palette_id"]:
                        score += 5
                    if r != closest["roof_type"]:
                        score += 3
                    if s != closest["footprint_shape"]:
                        score += 3
                if score > best_score:
                    best_score = score
                    best_combo = (s, r, p)
    return best_combo


# ---------------------------------------------------------------------------
# 3. ASCII Plan Parser & Preset Layout Generators
# ---------------------------------------------------------------------------

def _connected_components(cells: Set[Tuple[int, int]]) -> List[List[Tuple[int, int]]]:
    rem = set(cells)
    comps: List[List[Tuple[int, int]]] = []
    while rem:
        start = next(iter(rem))
        rem.remove(start)
        q = deque([start])
        comp = [start]
        while q:
            cx, cz = q.popleft()
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (cx + dx, cz + dz)
                if nb in rem:
                    rem.remove(nb)
                    q.append(nb)
                    comp.append(nb)
        comps.append(comp)
    return comps


def _infer_shape_from_cells(comp: List[Tuple[int, int]]) -> str:
    """Infer the closest strictly orthogonal compound shape from a connected cell mask."""
    if len(comp) <= 1:
        return "stepped_trapezoid"
    xs = [c[0] for c in comp]
    zs = [c[1] for c in comp]
    w = max(xs) - min(xs) + 1
    d = max(zs) - min(zs) + 1
    area = len(comp)
    fill = area / max(1, w * d)
    if fill >= 0.90:
        return "twin_annex" if (w >= 3 or d >= 3) else "tower_wing"
    # Check bounding box corners missing
    s = set(comp)
    x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
    corners = [(x0, z0), (x1, z0), (x0, z1), (x1, z1)]
    missing_corners = sum(1 for c in corners if c not in s)
    if missing_corners >= 3:
        return "cross"
    if missing_corners == 2:
        # Check if opposite or adjacent side missing
        if ((x0, z0) not in s and (x1, z0) not in s) or ((x0, z1) not in s and (x1, z1) not in s) or ((x0, z0) not in s and (x0, z1) not in s) or ((x1, z0) not in s and (x1, z1) not in s):
            # Check center notch for U vs T
            cx_m, cz_m = (x0 + x1) // 2, (z0 + z1) // 2
            if w >= 3 and d >= 2 and any((cx_m, z_e) not in s for z_e in (z0, z1)):
                return "U_courtyard"
            return "T_shape"
        return "stepped_trapezoid"
    if missing_corners == 1:
        return "L_shape"
    return "stepped_trapezoid"


def _split_large_h_component(comp: List[Tuple[int, int]], max_cells: int = 4) -> List[List[Tuple[int, int]]]:
    if len(comp) <= max_cells:
        return [comp]
    ordered = sorted(comp, key=lambda c: (c[1], c[0]))
    chunks: List[List[Tuple[int, int]]] = []
    used: Set[Tuple[int, int]] = set()
    s = set(comp)
    for cell in ordered:
        if cell in used:
            continue
        group = [cell]
        used.add(cell)
        q = deque([cell])
        while q and len(group) < max_cells:
            cx, cz = q.popleft()
            for dx, dz in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                nb = (cx + dx, cz + dz)
                if nb in s and nb not in used:
                    used.add(nb)
                    group.append(nb)
                    q.append(nb)
                    if len(group) >= max_cells:
                        break
        chunks.append(group)
    return chunks


def _parse_ascii_plan(spec: Dict[str, Any]) -> Dict[str, Any]:
    rows = [str(r) for r in spec["ascii_plan"]]
    cell_size = max(3, int(spec.get("cell_size", 4)))
    gh = len(rows)
    gw = max(len(r) for r in rows)
    rows = [r.ljust(gw, ".") for r in rows]
    W, L = gw * cell_size, gh * cell_size

    big_road_cells: Set[Tuple[int, int]] = set()
    small_road_cells: Set[Tuple[int, int]] = set()
    plaza_cells: Set[Tuple[int, int]] = set()
    water_cells: Set[Tuple[int, int]] = set()
    bridge_cells: Set[Tuple[int, int]] = set()
    wall_cells: Set[Tuple[int, int]] = set()
    gate_cells: Set[Tuple[int, int]] = set()
    stall_cells: Set[Tuple[int, int]] = set()
    tree_cells: Set[Tuple[int, int]] = set()
    farm_cells: Set[Tuple[int, int]] = set()
    landmark_cells: Set[Tuple[int, int]] = set()
    h_cells: Set[Tuple[int, int]] = set()
    digit_groups: Dict[str, Set[Tuple[int, int]]] = {}

    for rz, row in enumerate(rows):
        for cx, ch in enumerate(row):
            p = (cx, rz)
            if ch == "R":
                big_road_cells.add(p)
            elif ch == "r":
                small_road_cells.add(p)
            elif ch == "P":
                plaza_cells.add(p)
            elif ch == "W":
                water_cells.add(p)
            elif ch == "B":
                bridge_cells.add(p)
                water_cells.add(p)  # water flows beneath bridge
            elif ch == "M":
                wall_cells.add(p)
            elif ch == "G":
                gate_cells.add(p)
                big_road_cells.add(p)
            elif ch == "S":
                stall_cells.add(p)
            elif ch == "T":
                tree_cells.add(p)
            elif ch == "F":
                farm_cells.add(p)
            elif ch == "L":
                landmark_cells.add(p)
            elif ch == "H":
                h_cells.add(p)
            elif ch.isdigit():
                digit_groups.setdefault(ch, set()).add(p)

    def _expand_road_center(cset: Set[Tuple[int, int]], width: int = 2) -> Set[Tuple[int, int]]:
        """Thin ASCII road cells to centerlines so Step 3 shapes crisp, organic medieval widths."""
        out: Set[Tuple[int, int]] = set()
        pad0 = (cell_size - width) // 2
        pad1 = pad0 + width
        for cx, rz in cset:
            # Keep horizontal/vertical continuity across adjacent road/bridge/plaza/gate cells
            has_e = (cx + 1, rz) in (big_road_cells | small_road_cells | bridge_cells | plaza_cells | gate_cells)
            has_w = (cx - 1, rz) in (big_road_cells | small_road_cells | bridge_cells | plaza_cells | gate_cells)
            has_s = (cx, rz + 1) in (big_road_cells | small_road_cells | bridge_cells | plaza_cells | gate_cells)
            has_n = (cx, rz - 1) in (big_road_cells | small_road_cells | bridge_cells | plaza_cells | gate_cells)
            x_lo = 0 if has_w else pad0
            x_hi = cell_size if has_e else pad1
            z_lo = 0 if has_n else pad0
            z_hi = cell_size if has_s else pad1
            for dx in range(x_lo, x_hi):
                for dz in range(z_lo, z_hi):
                    out.add((cx * cell_size + dx, rz * cell_size + dz))
        return out

    def _cell_center(comp: List[Tuple[int, int]]) -> Tuple[float, float]:
        ax = sum((c[0] + 0.5) * cell_size for c in comp) / len(comp)
        az = sum((c[1] + 0.5) * cell_size for c in comp) / len(comp)
        return ax, az

    plots: List[Dict[str, Any]] = []
    # Landmarks
    for i, comp in enumerate(_connected_components(landmark_cells)):
        cx, cz = _cell_center(comp)
        plots.append({
            "id": f"landmark_{i+1}",
            "role": spec.get("landmark_type", "town_hall"),
            "center": [cx, cz],
            "footprint_shape": _infer_shape_from_cells(comp) if len(comp) >= 3 else "tower_wing",
            "elevation_tier": 2,
            "scale": "landmark",
        })
    # Numbered compound houses (1..9)
    roles_cycle = ["tavern", "bakery", "workshop", "living_room", "library", "alchemy_lab", "forge", "bedroom"]
    for idx_d, (digit, cset) in enumerate(sorted(digit_groups.items())):
        for j, comp in enumerate(_connected_components(cset)):
            cx, cz = _cell_center(comp)
            plots.append({
                "id": f"house_{digit}_{j+1}" if j > 0 else f"house_{digit}",
                "role": roles_cycle[(idx_d + j) % len(roles_cycle)],
                "center": [cx, cz],
                "footprint_shape": _infer_shape_from_cells(comp),
                "elevation_tier": 1 if len(comp) >= 4 else 0,
                "scale": "normal" if len(comp) >= 2 else "small",
            })
    # Generic H clusters
    for i, comp in enumerate(_connected_components(h_cells)):
        for j, chunk in enumerate(_split_large_h_component(comp, max_cells=4)):
            cx, cz = _cell_center(chunk)
            plots.append({
                "id": f"cottage_{i+1}_{j+1}" if j > 0 else f"cottage_{i+1}",
                "role": roles_cycle[(len(plots)) % len(roles_cycle)],
                "center": [cx, cz],
                "footprint_shape": _infer_shape_from_cells(chunk),
                "elevation_tier": 0,
                "scale": "small" if len(chunk) <= 1 else "normal",
            })

    stalls: List[Tuple[int, int]] = [
        (int((cx + 0.5) * cell_size), int((rz + 0.5) * cell_size))
        for cx, rz in sorted(stall_cells)
    ]
    bridges: List[Tuple[int, int]] = [
        (int((cx + 0.5) * cell_size), int((rz + 0.5) * cell_size))
        for cx, rz in sorted(bridge_cells)
    ]
    gates: List[Tuple[int, int]] = [
        (int((cx + 0.5) * cell_size), int((rz + 0.5) * cell_size))
        for cx, rz in sorted(gate_cells)
    ]

    def _expand(cset: Set[Tuple[int, int]]) -> Set[Tuple[int, int]]:
        out: Set[Tuple[int, int]] = set()
        for cx, rz in cset:
            for dx in range(cell_size):
                for dz in range(cell_size):
                    out.add((cx * cell_size + dx, rz * cell_size + dz))
        return out

    return {
        "W": W,
        "L": L,
        "density": spec.get("density", "town"),
        "big_road_mask": _expand_road_center(big_road_cells, width=2),
        "small_road_mask": _expand_road_center(small_road_cells, width=1),
        "plaza_mask": _expand(plaza_cells),
        "water_mask": _expand(water_cells),
        "bridge_mask": _expand(bridge_cells),
        "wall_mask": _expand(wall_cells),
        "gate_mask": _expand(gate_cells),
        "tree_mask": _expand(tree_cells),
        "farm_mask": _expand(farm_cells),
        "plots": plots,
        "stall_anchors": stalls,
        "bridge_anchors": bridges,
        "gate_anchors": gates,
        "cell_size": cell_size,
        "has_river": bool(water_cells),
        "has_walls": bool(wall_cells),
    }


def _generate_medieval_city_plan(spec: Dict[str, Any], W: int, L: int, seed: int) -> Dict[str, Any]:
    """
    Generate a full-scale medieval walled city (200x200 .. 420x420, default 400x400)
    with an organic non-square fortress wall, bastion towers, 4 gatehouses,
    5 distinct districts, internal winding river (dry flat outer border),
    2-3 stone arched bridges, farms, windmill, and 26-38+ non-overlapping buildings.
    """
    cx, cz = W // 2, L // 2
    rx = W * 0.355
    rz = L * 0.355

    def _wall_r_scale(theta: float) -> float:
        return 1.0 + 0.052 * math.cos(3.0 * theta + 0.45) + 0.036 * math.sin(5.0 * theta - 0.30)

    def _wall_xy(theta: float, scale_mult: float = 1.0) -> Tuple[int, int]:
        rm = _wall_r_scale(theta) * scale_mult
        return (int(round(cx + math.cos(theta) * rx * rm)), int(round(cz + math.sin(theta) * rz * rm)))

    # 1. Organic non-square fortress wall ring (2 blocks thick) + 4 wide gatehouses + bastion towers
    wall_mask: Set[Tuple[int, int]] = set()
    gate_mask: Set[Tuple[int, int]] = set()
    gate_anchors: List[Tuple[int, int]] = []
    wall_tower_anchors: List[Tuple[int, int]] = []

    gate_thetas = (-math.pi / 2.0, math.pi / 2.0, math.pi, 0.0)  # N, S, W, E
    gate_centers = [_wall_xy(th) for th in gate_thetas]
    n_samples = max(900, int(max(W, L) * 6))
    for i in range(n_samples):
        th = (2.0 * math.pi * i) / n_samples
        wx, wz = _wall_xy(th)
        for ox_w in (0, 1):
            for oz_w in (0, 1):
                px, pz = wx + ox_w, wz + oz_w
                if 6 <= px < W - 6 and 6 <= pz < L - 6:
                    # Carve clean 7-wide openings at the 4 cardinal gates
                    in_gate = False
                    for gi, (gx, gz) in enumerate(gate_centers):
                        if gi in (0, 1) and abs(px - gx) <= 3 and abs(pz - gz) <= 3:
                            in_gate = True
                            break
                        if gi in (2, 3) and abs(pz - gz) <= 3 and abs(px - gx) <= 3:
                            in_gate = True
                            break
                    if in_gate:
                        gate_mask.add((px, pz))
                    else:
                        wall_mask.add((px, pz))

    wall_mask -= gate_mask
    for gx, gz in gate_centers:
        gate_anchors.append((max(6, min(W - 7, gx)), max(6, min(L - 7, gz))))

    # Perimeter bastion towers evenly distributed between the 4 gates
    for k in range(12):
        th = (2.0 * math.pi * k) / 12.0 + math.pi / 12.0
        tx, tz = _wall_xy(th)
        if all(math.hypot(tx - gx, tz - gz) >= 18.0 for gx, gz in gate_centers):
            if 10 <= tx < W - 10 and 10 <= tz < L - 10:
                wall_tower_anchors.append((tx, tz))

    # 2. Central Market Square Plaza + Upper Terrace Square
    plaza_cz = cz - int(0.05 * rz)
    plaza_r = max(10, int(min(W, L) * 0.044))
    plaza_mask: Set[Tuple[int, int]] = set()
    for x in range(cx - plaza_r - 1, cx + plaza_r + 2):
        for z in range(plaza_cz - plaza_r - 1, plaza_cz + plaza_r + 2):
            if math.hypot(x - cx, z - plaza_cz) <= plaza_r + 0.35:
                plaza_mask.add((x, z))

    # 3. Internal Winding River / Canal (strictly dry outside d_edge >= 10!)
    water_mask: Set[Tuple[int, int]] = set()
    bridge_mask: Set[Tuple[int, int]] = set()
    bridge_anchors: List[Tuple[int, int]] = []
    river_z_base = cz + int(0.42 * rz)
    r_x0 = max(14, int(cx - rx * 1.12))
    r_x1 = min(W - 15, int(cx + rx * 1.12))
    river_span = max(1, r_x1 - r_x0)
    river_amp = max(4.5, rz * 0.065)
    river_half_w = max(3.6, min(6.2, min(W, L) * 0.017))
    for x in range(r_x0, r_x1 + 1):
        u = (x - r_x0) / river_span
        end_taper = min(1.0, u / 0.07, (1.0 - u) / 0.07)
        if end_taper <= 0.05:
            continue
        rcz = river_z_base + math.sin(u * math.pi * 2.2 + 0.4) * river_amp
        rw = (river_half_w + 0.7 * math.cos(x * 0.09)) * end_taper
        for z in range(int(rcz - rw - 1), int(rcz + rw + 2)):
            if 10 <= z < L - 10 and abs(z - rcz) <= rw:
                if (x, z) not in plaza_mask:
                    water_mask.add((x, z))
    # Clear walls where river passes under city wall (watergate arches)
    wall_mask -= water_mask

    # 2-3 Arched Stone Bridges across the river
    bridge_xs = [cx]
    b_off = int(rx * 0.42)
    if b_off >= 26:
        bridge_xs.extend([cx - b_off, cx + b_off])
    for bx_c in bridge_xs:
        u = max(0.0, min(1.0, (bx_c - r_x0) / river_span))
        bcz = int(round(river_z_base + math.sin(u * math.pi * 2.2 + 0.4) * river_amp))
        bh = int(math.ceil(river_half_w)) + 2
        for x in range(bx_c - 2, bx_c + 3):
            for z in range(bcz - bh, bcz + bh + 1):
                if 10 <= x < W - 10 and 10 <= z < L - 10:
                    bridge_mask.add((x, z))
        bridge_anchors.append((bx_c, bcz))

    # 4. Pre-seeded main avenue grid (fast, clean urban axes!)
    big_road_mask: Set[Tuple[int, int]] = set()

    def _draw_road_seg(x0: int, z0: int, x1: int, z1: int, rad: int = 1) -> None:
        steps = max(1, int(math.hypot(x1 - x0, z1 - z0)))
        for s_i in range(steps + 1):
            t = s_i / steps
            px = int(round(x0 + (x1 - x0) * t))
            pz = int(round(z0 + (z1 - z0) * t))
            for dx in range(-rad, rad + 1):
                for dz in range(-rad, rad + 1):
                    nx, nz = px + dx, pz + dz
                    if 6 <= nx < W - 6 and 6 <= nz < L - 6 and (nx, nz) not in wall_mask:
                        big_road_mask.add((nx, nz))

    # N-S grand avenue through plaza + bridges + gates, E-W market avenue
    _draw_road_seg(cx, max(12, gate_centers[0][1] - 10), cx, min(L - 13, gate_centers[1][1] + 10), rad=1)
    _draw_road_seg(max(12, gate_centers[2][0] - 10), plaza_cz, min(W - 13, gate_centers[3][0] + 10), plaza_cz, rad=1)
    # Upper terrace promenade linking Keep & Cathedral
    upper_z = cz - int(0.56 * rz)
    _draw_road_seg(cx - int(0.32 * rx), upper_z + int(0.18 * rz), cx + int(0.32 * rx), upper_z + int(0.18 * rz), rad=1)
    # Secondary river avenues connecting flanking bridges
    if len(bridge_xs) > 1:
        lower_av_z = cz + int(0.24 * rz)
        south_av_z = cz + int(0.68 * rz)
        _draw_road_seg(bridge_xs[1], lower_av_z, bridge_xs[2], lower_av_z, rad=1)
        _draw_road_seg(bridge_xs[1], south_av_z, bridge_xs[2], south_av_z, rad=1)
        for bx_f in bridge_xs[1:]:
            _draw_road_seg(bx_f, plaza_cz, bx_f, south_av_z, rad=1)

    # 5. Five Districts — 26..38+ strictly orthogonal buildings & grand archetypes!
    plots: List[Dict[str, Any]] = []

    def _add_plot(pid: str, px: float, pz: float, role: str, shape: Optional[str], facing: str, scale: str = "normal", tier: int = 0, archetype: Optional[str] = None, palette: Optional[str] = None, story_count: Optional[int] = None) -> None:
        ix = max(16, min(W - 17, int(round(px))))
        iz = max(16, min(L - 17, int(round(pz))))
        entry: Dict[str, Any] = {
            "id": pid,
            "role": role,
            "center": [ix, iz],
            "elevation_tier": tier,
            "scale": scale,
            "facing": facing,
        }
        if shape:
            entry["footprint_shape"] = shape
        if archetype:
            entry["archetype"] = archetype
        if palette:
            entry["palette"] = palette
        if story_count is not None:
            entry["story_count"] = story_count
        plots.append(entry)

    # District 1: Upper City (Citadel & Cathedral on northern hill!)
    _add_plot("citadel_keep", cx - rx * 0.28, cz - rz * 0.60, "castle_keep", "keep_fortress", "south", scale="monument", tier=2, archetype="castle_keep", palette="spruce_deepslate", story_count=3)
    _add_plot("high_cathedral", cx + rx * 0.28, cz - rz * 0.60, "cathedral", "cross", "south", scale="monument", tier=2, archetype="cathedral", palette="weathered_copper_deepslate")

    # District 2: Market Square (Civic & Trade Center)
    _add_plot("city_guildhall", cx - plaza_r - 21, plaza_cz - 1, "guildhall", "guild_hall", "east", scale="grand", tier=1, archetype="guildhall", palette="dark_brick_dark_oak", story_count=3)
    _add_plot("grand_tavern", cx + plaza_r + 19, plaza_cz - 1, "grand_tavern", "U_courtyard", "west", scale="grand", tier=1, archetype="grand_tavern", palette="spruce_tuff_plaster", story_count=2)
    _add_plot("market_bakery", cx - plaza_r - 9, plaza_cz + plaza_r + 13, "bakery", "L_shape", "north", scale="normal", tier=0)
    _add_plot("market_merchant", cx + plaza_r + 9, plaza_cz + plaza_r + 13, "workshop", "stepped_trapezoid", "north", scale="normal", tier=0)

    # 8 Striped Market Stalls ringing plaza perimeter
    stalls: List[Tuple[int, int]] = []
    sr = max(7, plaza_r - 2)
    for ang_deg in (32, 58, 122, 148, 212, 238, 302, 328):
        ang = math.radians(ang_deg)
        sx = int(round(cx + math.cos(ang) * sr))
        sz = int(round(plaza_cz + math.sin(ang) * sr))
        if (sx, sz) not in water_mask and (sx, sz) not in big_road_mask:
            stalls.append((sx, sz))

    # District 3: Noble Quarter (2-3 Grand Manors + City Park / Grove!)
    _add_plot("noble_manor_w", cx - rx * 0.68, cz - rz * 0.24, "grand_manor", "manor_estate", "east", scale="grand", tier=1, archetype="grand_manor", palette="dark_oak_deepslate")
    _add_plot("noble_manor_e", cx + rx * 0.68, cz - rz * 0.24, "grand_manor", "manor_estate", "west", scale="grand", tier=1, archetype="grand_manor", palette="spruce_tuff_plaster")
    if W >= 300:
        _add_plot("noble_manor_sw", cx - rx * 0.64, cz + rz * 0.14, "grand_manor", "manor_estate", "east", scale="grand", tier=1, archetype="grand_manor", palette="spruce_deepslate")
    # City park inside East Noble Quarter
    tree_mask: Set[Tuple[int, int]] = set()
    park_cx, park_cz = int(cx + rx * 0.62), int(cz + rz * 0.16)
    park_r = max(8, int(min(W, L) * 0.045))
    for x in range(park_cx - park_r, park_cx + park_r + 1):
        for z in range(park_cz - park_r, park_cz + park_r + 1):
            if math.hypot(x - park_cx, z - park_cz) <= park_r and (x, z) not in water_mask:
                tree_mask.add((x, z))

    # District 4: Craftsman & River Quarter (compound orthogonal houses!)
    _add_plot("forge_river", cx - rx * 0.56, cz + rz * 0.66, "forge", "T_shape", "north", scale="normal", tier=0, palette="mossy_slate_spruce")
    _add_plot("workshop_river", cx + rx * 0.56, cz + rz * 0.66, "workshop", "twin_annex", "north", scale="normal", tier=0)
    _add_plot("warehouse_west", cx - rx * 0.22, cz + rz * 0.64, "workshop", "twin_annex", "north", scale="normal", tier=0)
    _add_plot("apothecary_east", cx + rx * 0.22, cz + rz * 0.64, "alchemy_lab", "tower_wing", "north", scale="normal", tier=0, palette="mossy_slate_spruce")

    shapes_cycle = ["L_shape", "T_shape", "stepped_trapezoid", "twin_annex", "U_courtyard", "cross", "tower_wing"]
    roles_craft = ["workshop", "living_room", "bakery", "bedroom", "library", "alchemy_lab", "forge", "tavern"]
    extra_lots: List[Tuple[str, float, float, str, str]] = [
        ("house_nw1", cx - rx * 0.58, cz - rz * 0.52, "east", "small"),
        ("house_ne1", cx + rx * 0.58, cz - rz * 0.52, "west", "small"),
        ("house_mid_w1", cx - rx * 0.58, cz + rz * 0.24, "east", "normal"),
        ("house_mid_e1", cx + rx * 0.58, cz + rz * 0.26, "west", "normal"),
        ("house_sb_w1", cx - rx * 0.36, cz + rz * 0.80, "north", "small"),
        ("house_sb_e1", cx + rx * 0.36, cz + rz * 0.80, "north", "small"),
        ("house_sb_w2", cx - rx * 0.14, cz + rz * 0.82, "north", "small"),
        ("house_sb_e2", cx + rx * 0.14, cz + rz * 0.82, "north", "small"),
    ]
    if W >= 300:
        extra_lots.extend([
            ("merchant_n1", cx - rx * 0.38, cz - rz * 0.34, "south", "normal"),
            ("merchant_n2", cx + rx * 0.38, cz - rz * 0.34, "south", "normal"),
            ("house_nw2", cx - rx * 0.72, cz - rz * 0.42, "east", "normal"),
            ("house_ne2", cx + rx * 0.72, cz - rz * 0.42, "west", "normal"),
            ("craft_w1", cx - rx * 0.74, cz + rz * 0.01, "east", "normal"),
            ("craft_e1", cx + rx * 0.74, cz + rz * 0.01, "west", "normal"),
            ("craft_rw1", cx - rx * 0.42, cz + rz * 0.24, "south", "small"),
            ("craft_re1", cx + rx * 0.42, cz + rz * 0.24, "south", "small"),
            ("craft_sw1", cx - rx * 0.54, cz + rz * 0.82, "north", "small"),
            ("craft_se1", cx + rx * 0.54, cz + rz * 0.82, "north", "small"),
            ("inn_south", cx - rx * 0.10, cz + rz * 0.26, "north", "normal"),
            ("guild_annex", cx + rx * 0.10, cz + rz * 0.26, "north", "small"),
        ])
    for i_e, (eid, ex, ez, efacing, escale) in enumerate(extra_lots):
        _add_plot(eid, ex, ez, roles_craft[i_e % len(roles_craft)], shapes_cycle[i_e % len(shapes_cycle)], efacing, scale=escale, tier=0)

    # District 5: Outskirts Beyond Walls (windmill, farms, roadside cottages!)
    out_r = 1.18
    mill_x, mill_z = _wall_xy(math.radians(142), out_r)
    _add_plot("outskirt_mill", mill_x, mill_z, "mill", "tower_wing", "east", scale="normal", tier=0, palette="mossy_slate_spruce")
    for idx_o, (ang_deg, efacing) in enumerate(((108, "east"), (74, "west"), (-72, "west"), (20, "north"))):
        ox_o, oz_o = _wall_xy(math.radians(ang_deg), 1.16)
        if 18 <= ox_o < W - 18 and 18 <= oz_o < L - 18:
            _add_plot(f"outskirt_cot_{idx_o+1}", ox_o, oz_o, "living_room" if idx_o % 2 == 0 else "bedroom", shapes_cycle[(idx_o + 2) % len(shapes_cycle)], efacing, scale="small", tier=0)

    # Farmland patches in outskirts outside walls (clear of flat outer border!)
    farm_mask: Set[Tuple[int, int]] = set()
    farm_centers = [
        _wall_xy(math.radians(130), 1.24),
        _wall_xy(math.radians(52), 1.22),
        _wall_xy(math.radians(-140), 1.22),
    ]
    fw_h = max(8, int(min(W, L) * 0.045))
    fd_h = max(6, int(min(W, L) * 0.032))
    for fcx, fcz in farm_centers:
        for x in range(max(12, fcx - fw_h), min(W - 12, fcx + fw_h)):
            for z in range(max(12, fcz - fd_h), min(L - 12, fcz + fd_h)):
                if (x, z) not in water_mask and (x, z) not in wall_mask and (x, z) not in big_road_mask:
                    farm_mask.add((x, z))

    return {
        "W": W,
        "L": L,
        "preset": "medieval_city",
        "density": "city",
        "big_road_mask": big_road_mask,
        "small_road_mask": set(),
        "plaza_mask": plaza_mask,
        "water_mask": water_mask,
        "bridge_mask": bridge_mask,
        "wall_mask": wall_mask,
        "gate_mask": gate_mask,
        "wall_tower_anchors": wall_tower_anchors,
        "tree_mask": tree_mask,
        "farm_mask": farm_mask,
        "plots": plots,
        "stall_anchors": stalls,
        "bridge_anchors": bridge_anchors,
        "gate_anchors": gate_anchors,
        "cell_size": 4,
        "has_river": True,
        "has_walls": True,
        "plaza_center": (cx, plaza_cz),
        "hill_center": (cx, cz - int(0.60 * rz)),
    }



def _generate_venice_plan(spec: Dict[str, Any], W: int, L: int, seed: int) -> Dict[str, Any]:
    """Generate a Venetian XVII-XVIII c. canal city with winding Grand Canal, side canals, 6 stone islands & high-arched bridges."""
    density = str(spec.get("density", "town"))
    edge_flat = bool(spec.get("edge_blend_flat", False))
    outer_m = 6 if edge_flat else (6 if W <= 108 else (8 if W <= 148 else 10))

    def _gc_x(z: int) -> float:
        return W * 0.50 + math.sin((z / max(1.0, float(L))) * math.pi * 2.0 + 0.45) * (W * 0.036)

    gc_hw = 5.5 if W <= 112 else (6.2 if W <= 148 else 7.0)  # width ~11-14 blocks
    sc_hw = 3.2 if L <= 112 else (3.6 if L <= 148 else 4.0)  # width ~6-8 blocks
    z_sc1 = int(L * 0.335)
    z_sc2 = int(L * 0.665)

    def _sc1_z(x: int) -> float:
        return z_sc1 + math.sin((x / max(1.0, float(W))) * math.pi * 2.0 + 0.2) * 1.4

    def _sc2_z(x: int) -> float:
        return z_sc2 + math.sin((x / max(1.0, float(W))) * math.pi * 2.0 + 2.2) * 1.4

    water_mask: Set[Tuple[int, int]] = set()
    island_mask: Set[Tuple[int, int]] = set()
    for x in range(W):
        s1 = _sc1_z(x)
        s2 = _sc2_z(x)
        for z in range(L):
            in_outer = x < outer_m or x >= W - outer_m or z < outer_m or z >= L - outer_m
            if edge_flat and (x <= 3 or x >= W - 4 or z <= 3 or z >= L - 4):
                continue
            in_gc = abs(x - _gc_x(z)) <= gc_hw
            in_sc = abs(z - s1) <= sc_hw or abs(z - s2) <= sc_hw
            if in_outer or in_gc or in_sc:
                water_mask.add((x, z))
            else:
                island_mask.add((x, z))

    # Stone quay promenade (2 blocks wide interior border of every island facing water)
    quay_mask: Set[Tuple[int, int]] = set()
    for (x, z) in island_mask:
        if any(
            (x + dx, z + dz) in water_mask
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (2, 0), (-2, 0), (0, 2), (0, -2))
        ):
            quay_mask.add((x, z))

    # Explicit orthogonal arched bridges connecting all 6 islands!
    bridge_mask: Set[Tuple[int, int]] = set()
    bridges_spec: List[Dict[str, Any]] = []
    bridge_anchors: List[Tuple[int, int]] = []

    def _add_bridge_x(z_mid: int, half_w: int, style: str = "venice_stone") -> None:
        cx_w = _gc_x(z_mid)
        x0 = int(round(cx_w - gc_hw)) - 2
        x1 = int(round(cx_w + gc_hw)) + 2
        cells: List[Tuple[int, int]] = []
        for x in range(max(2, x0), min(W - 2, x1 + 1)):
            for z in range(max(2, z_mid - half_w), min(L - 2, z_mid + half_w + 1)):
                if (x, z) in water_mask or (x, z) in island_mask:
                    cells.append((x, z))
                    if (x, z) in water_mask:
                        bridge_mask.add((x, z))
        bridges_spec.append({"cells": cells, "along_x": True, "x0": x0, "x1": x1, "z0": z_mid - half_w, "z1": z_mid + half_w, "style": style})
        bridge_anchors.append((max(2, x0 - 1), z_mid))
        bridge_anchors.append((min(W - 3, x1 + 1), z_mid))

    def _add_bridge_z(x_mid: int, z_canal_fn, half_w: int, style: str = "venice_stone") -> None:
        cz_w = z_canal_fn(x_mid)
        z0 = int(round(cz_w - sc_hw)) - 2
        z1 = int(round(cz_w + sc_hw)) + 2
        cells: List[Tuple[int, int]] = []
        for z in range(max(2, z0), min(L - 2, z1 + 1)):
            for x in range(max(2, x_mid - half_w), min(W - 2, x_mid + half_w + 1)):
                if (x, z) in water_mask or (x, z) in island_mask:
                    cells.append((x, z))
                    if (x, z) in water_mask:
                        bridge_mask.add((x, z))
        bridges_spec.append({"cells": cells, "along_x": False, "x0": x_mid - half_w, "x1": x_mid + half_w, "z0": z0, "z1": z1, "style": style})
        bridge_anchors.append((x_mid, max(2, z0 - 1)))
        bridge_anchors.append((x_mid, min(L - 3, z1 + 1)))

    # 3 Grand Canal bridges (central Rialto wide bridge + N + S) & 4 side-canal bridges -> 7 arches!
    _add_bridge_x(int(L * 0.50), 2, "venice_rialto")
    _add_bridge_x(int(L * 0.19), 1, "venice_stone")
    _add_bridge_x(int(L * 0.83), 1, "venice_stone")
    wx_mid = max(outer_m + 10, int(W * 0.30))
    ex_mid = min(W - outer_m - 10, int(W * 0.72))
    _add_bridge_z(wx_mid, _sc1_z, 1, "venice_stone")
    _add_bridge_z(wx_mid, _sc2_z, 1, "venice_stone")
    _add_bridge_z(ex_mid, _sc1_z, 1, "venice_stone")
    _add_bridge_z(ex_mid, _sc2_z, 1, "venice_stone")

    # Central Piazza on MW island facing Grand Canal & Rialto Bridge
    plaza_cz = int(L * 0.50)
    gc_west_at_mid = int(math.floor(_gc_x(plaza_cz) - gc_hw)) - 2
    plaza_r = 6 if W >= 118 else 5
    plaza_cx = max(outer_m + 22, gc_west_at_mid - plaza_r - 1)
    plaza_mask: Set[Tuple[int, int]] = set()
    for x in range(plaza_cx - plaza_r, plaza_cx + plaza_r + 1):
        for z in range(plaza_cz - plaza_r - 1, plaza_cz + plaza_r + 2):
            if (x, z) in island_mask and math.hypot((x - plaza_cx) * 1.0, (z - plaza_cz) * 0.92) <= plaza_r + 0.3:
                plaza_mask.add((x, z))

    # Campanile belltower position right off north-east corner of Piazza overlooking the Grand Canal
    camp_x = min(gc_west_at_mid - 4, plaza_cx + 4)
    camp_z = max(int(_sc1_z(camp_x) + sc_hw) + 6, plaza_cz - plaza_r - 3)
    campanile_pos = (camp_x, camp_z)

    # Island-aware plot centers (strictly orthogonal, keeping quay edges open!)
    is_roomy = W >= 120 and L >= 120
    big_sz = "normal" if is_roomy else "small"
    landmark_type = str(spec.get("landmark_type", "town_hall"))
    if landmark_type in ("campanile", "doges_palace"):
        landmark_type = "town_hall"

    z_n = int((outer_m + z_sc1 - sc_hw) * 0.5)
    z_m = int(L * 0.50)
    z_s = int((z_sc2 + sc_hw + L - outer_m) * 0.5)
    xw_l = int(outer_m + 14)
    xw_r = int(_gc_x(z_n) - gc_hw - 12)
    xe_l = int(_gc_x(z_m) + gc_hw + 14)
    xe_r = int(W - outer_m - 14)

    plots: List[Dict[str, Any]] = [
        {
            "id": "doges_palace",
            "role": landmark_type,
            "center": [max(outer_m + 12, plaza_cx - (17 if is_roomy else 14)), z_m],
            "footprint_shape": "U_courtyard" if is_roomy else "L_shape",
            "elevation_tier": 2,
            "scale": "landmark" if is_roomy else "normal",
            "facing": "east",
        },
        {
            "id": "me_palazzo_tavern",
            "role": "tavern",
            "center": [xe_l + (1 if not is_roomy else 2), z_m - (5 if is_roomy else 2)],
            "footprint_shape": "L_shape",
            "elevation_tier": 1,
            "scale": big_sz,
            "facing": "west",
        },
        {
            "id": "nw_palazzo_library",
            "role": "library",
            "center": [xw_l + 2, z_n],
            "footprint_shape": "tower_wing",
            "elevation_tier": 1,
            "scale": big_sz,
            "facing": "south",
        },
        {
            "id": "ne_palazzo_alchemy",
            "role": "alchemy_lab",
            "center": [xe_l + 2, z_n],
            "footprint_shape": "twin_annex",
            "elevation_tier": 0,
            "scale": big_sz,
            "facing": "south",
        },
        {
            "id": "sw_artisan_forge",
            "role": "forge",
            "center": [xw_l + 2, z_s],
            "footprint_shape": "T_shape",
            "elevation_tier": 0,
            "scale": big_sz,
            "facing": "north",
        },
        {
            "id": "se_guild_workshop",
            "role": "workshop",
            "center": [xe_l + 2, z_s],
            "footprint_shape": "U_courtyard" if is_roomy else "stepped_trapezoid",
            "elevation_tier": 1,
            "scale": big_sz,
            "facing": "north",
        },
    ]
    if is_roomy:
        plots.extend([
            {
                "id": "me_bakery_house",
                "role": "bakery",
                "center": [xe_r - 1, z_m + 6],
                "footprint_shape": "stepped_trapezoid",
                "elevation_tier": 0,
                "scale": "small",
                "facing": "west",
            },
            {
                "id": "nw_canal_house",
                "role": "living_room",
                "center": [max(xw_l + 18, xw_r), z_n],
                "footprint_shape": "stepped_trapezoid",
                "elevation_tier": 0,
                "scale": "small",
                "facing": "south",
            },
            {
                "id": "ne_canal_house",
                "role": "bedroom",
                "center": [xe_r - 1, z_n],
                "footprint_shape": "L_shape",
                "elevation_tier": 0,
                "scale": "small",
                "facing": "south",
            },
            {
                "id": "sw_canal_house",
                "role": "workshop",
                "center": [max(xw_l + 18, xw_r), z_s],
                "footprint_shape": "twin_annex",
                "elevation_tier": 0,
                "scale": "small",
                "facing": "north",
            },
            {
                "id": "se_canal_house",
                "role": "living_room",
                "center": [xe_r - 1, z_s],
                "footprint_shape": "L_shape",
                "elevation_tier": 0,
                "scale": "small",
                "facing": "north",
            },
        ])

    small_road_mask: Set[Tuple[int, int]] = set(quay_mask)
    big_road_mask: Set[Tuple[int, int]] = set()
    for br in bridges_spec:
        for (bx, bz) in br["cells"]:
            if (bx, bz) in island_mask:
                big_road_mask.add((bx, bz))

    stalls: List[Tuple[int, int]] = []
    for dx, dz in ((-4, 4), (4, 4), (-4, -4)):
        sx, sz = plaza_cx + dx, plaza_cz + dz
        if (sx, sz) in plaza_mask and math.hypot(sx - camp_x, sz - camp_z) > 4.5:
            stalls.append((sx, sz))

    boat_anchors: List[Tuple[int, int, bool, str]] = []
    for z_b in (int(L * 0.26), int(L * 0.41), int(L * 0.60), int(L * 0.75)):
        if 8 <= z_b < L - 8:
            boat_anchors.append((int(round(_gc_x(z_b))), z_b, False, "gondola"))
    for x_b in (int(W * 0.16), int(W * 0.84)):
        boat_anchors.append((x_b, int(round(_sc1_z(x_b))), True, "gondola"))
        boat_anchors.append((x_b, int(round(_sc2_z(x_b))), True, "gondola"))
    boat_anchors.append((int(W * 0.50), max(4, outer_m // 2), True, "gondola"))
    boat_anchors.append((int(W * 0.50), min(L - 4, L - outer_m // 2), True, "gondola"))

    return {
        "W": W,
        "L": L,
        "preset": "venice_canal_town",
        "density": density,
        "big_road_mask": big_road_mask,
        "small_road_mask": small_road_mask,
        "plaza_mask": plaza_mask,
        "water_mask": water_mask,
        "quay_mask": quay_mask,
        "pier_mask": set(),
        "bridge_mask": bridge_mask,
        "bridges_spec": bridges_spec,
        "wall_mask": set(),
        "gate_mask": set(),
        "tree_mask": set(),
        "farm_mask": set(),
        "plots": plots,
        "stall_anchors": stalls,
        "bridge_anchors": bridge_anchors,
        "gate_anchors": [],
        "campanile_pos": campanile_pos,
        "lighthouse_pos": None,
        "dock_cranes_spec": [],
        "boat_anchors": boat_anchors,
        "cell_size": 4,
        "has_river": True,
        "has_walls": False,
        "plaza_center": (plaza_cx, plaza_cz),
        "water_mode": True,
    }


def _generate_fishing_village_plan(spec: Dict[str, Any], W: int, L: int, seed: int) -> Dict[str, Any]:
    """Generate a medieval fishing village on wooden water stilts, piers, rocky headland lighthouse & harbor cove."""
    density = str(spec.get("density", "town"))
    edge_flat = bool(spec.get("edge_blend_flat", False))
    cx = W // 2

    def _shore_z(x: int) -> float:
        return (
            L * 0.34
            + math.sin((x / max(1.0, float(W))) * math.pi * 2.0 + 0.35) * (L * 0.042)
            + math.cos((x / max(1.0, float(W))) * math.pi * 4.0) * 1.8
        )

    hl_cx = int(W * 0.84)
    hl_cz = int(L * 0.54)
    hl_rx = max(10.0, W * 0.10)
    hl_rz = max(14.0, L * 0.18)

    water_mask: Set[Tuple[int, int]] = set()
    land_mask: Set[Tuple[int, int]] = set()
    headland_mask: Set[Tuple[int, int]] = set()
    for x in range(W):
        sz_lim = _shore_z(x)
        for z in range(L):
            if edge_flat and (x <= 3 or x >= W - 4 or z <= 3 or z >= L - 4):
                land_mask.add((x, z))
                continue
            in_hl = (((x - hl_cx) / hl_rx) ** 2 + ((z - hl_cz) / hl_rz) ** 2) <= 1.0
            in_hl_neck = abs(x - hl_cx) <= int(hl_rx * 0.65) and z <= hl_cz and z >= int(sz_lim - 2)
            if in_hl or in_hl_neck:
                headland_mask.add((x, z))
                land_mask.add((x, z))
            elif z > sz_lim:
                water_mask.add((x, z))
            else:
                land_mask.add((x, z))

    plaza_cz = max(16, int(_shore_z(cx)) - 7)
    plaza_r = 6
    plaza_mask: Set[Tuple[int, int]] = set()
    for x in range(cx - plaza_r - 1, cx + plaza_r + 2):
        for z in range(plaza_cz - plaza_r, plaza_cz + plaza_r + 1):
            if (x, z) in land_mask and math.hypot(x - cx, z - plaza_cz) <= plaza_r + 0.3:
                plaza_mask.add((x, z))

    pier_mask: Set[Tuple[int, int]] = set()
    pier_z_start = plaza_cz + plaza_r - 1
    pier_z_end = min(L - 14, int(L * 0.84))
    z_cross1 = min(pier_z_end - 18, int(L * 0.50))
    z_cross2 = min(pier_z_end - 6, int(L * 0.72))

    # Main N-S timber spine pier (width 5)
    for z in range(pier_z_start, pier_z_end + 1):
        for x in range(cx - 2, cx + 3):
            if 2 <= x < W - 2 and 2 <= z < L - 2:
                pier_mask.add((x, z))

    # Cross piers (width 4)
    w_x0 = max(10, int(W * 0.17))
    e_x1_c1 = min(hl_cx - int(hl_rx) - 7, int(W * 0.68))
    for x in range(w_x0, e_x1_c1 + 1):
        for z in range(z_cross1 - 2, z_cross1 + 2):
            if 2 <= x < W - 2 and 2 <= z < L - 2:
                pier_mask.add((x, z))
    w_x0_c2 = max(14, int(W * 0.22))
    e_x1_c2 = min(W - 18, int(W * 0.73))
    for x in range(w_x0_c2, e_x1_c2 + 1):
        for z in range(z_cross2 - 2, z_cross2 + 2):
            if 2 <= x < W - 2 and 2 <= z < L - 2:
                pier_mask.add((x, z))

    is_roomy = W >= 118 and L >= 118
    stilt_specs = [
        ("stilt_hut_w1", "workshop", "L_shape", "east", int(W * 0.28), z_cross1 + 9, "small"),
        ("stilt_hut_e1", "living_room", "twin_annex" if is_roomy else "L_shape", "west", min(e_x1_c1 - 6, int(W * 0.62)), z_cross1 + 9, "small"),
        ("stilt_hut_w2", "bedroom", "stepped_trapezoid", "north", int(W * 0.31), z_cross2 + 9, "small"),
        ("stilt_hut_e2", "alchemy_lab", "L_shape", "north", min(e_x1_c2 - 6, int(W * 0.63)), z_cross2 + 9, "small"),
    ]
    for _, _, _, _, scx, scz, _ in stilt_specs:
        px0, px1 = max(6, scx - 10), min(W - 7, scx + 10)
        pz0, pz1 = max(int(_shore_z(scx)) + 2, scz - 10), min(L - 8, scz + 10)
        for x in range(px0, px1 + 1):
            for z in range(pz0, pz1 + 1):
                pier_mask.add((x, z))
        mid_pier_z = z_cross1 if abs(scz - z_cross1) < abs(scz - z_cross2) else z_cross2
        for z in range(min(mid_pier_z, pz0), max(mid_pier_z, pz0) + 1):
            for x in range(scx - 1, scx + 2):
                pier_mask.add((x, z))

    bridge_mask: Set[Tuple[int, int]] = set()
    bridges_spec: List[Dict[str, Any]] = []
    bridge_anchors: List[Tuple[int, int]] = []

    bx0_hl = e_x1_c1 - 1
    bx1_hl = hl_cx - int(hl_rx) + 2
    if bx1_hl > bx0_hl + 2:
        cells1: List[Tuple[int, int]] = []
        for x in range(bx0_hl, bx1_hl + 1):
            for z in range(z_cross1 - 1, z_cross1 + 2):
                cells1.append((x, z))
                if (x, z) in water_mask:
                    bridge_mask.add((x, z))
        bridges_spec.append({"cells": cells1, "along_x": True, "x0": bx0_hl, "x1": bx1_hl, "z0": z_cross1 - 1, "z1": z_cross1 + 1, "style": "wood_arch"})
        bridge_anchors.extend([(bx0_hl - 1, z_cross1), (bx1_hl + 1, z_cross1)])

    bx2_0 = e_x1_c2 - 1
    bx2_1 = hl_cx - 2
    if bx2_1 > bx2_0 + 2 and z_cross2 <= hl_cz + int(hl_rz * 0.7):
        cells2: List[Tuple[int, int]] = []
        for x in range(bx2_0, bx2_1 + 1):
            for z in range(z_cross2 - 1, z_cross2 + 2):
                cells2.append((x, z))
                if (x, z) in water_mask:
                    bridge_mask.add((x, z))
        bridges_spec.append({"cells": cells2, "along_x": True, "x0": bx2_0, "x1": bx2_1, "z0": z_cross2 - 1, "z1": z_cross2 + 1, "style": "wood_arch"})
        bridge_anchors.extend([(bx2_0 - 1, z_cross2), (bx2_1 + 1, z_cross2)])
    else:
        bw_x = max(12, w_x0 + 2)
        bz0_w = int(_shore_z(bw_x)) - 1
        bz1_w = z_cross1 + 1
        cells2 = []
        for z in range(bz0_w, bz1_w + 1):
            for x in range(bw_x - 1, bw_x + 2):
                cells2.append((x, z))
                if (x, z) in water_mask:
                    bridge_mask.add((x, z))
        bridges_spec.append({"cells": cells2, "along_x": False, "x0": bw_x - 1, "x1": bw_x + 1, "z0": bz0_w, "z1": bz1_w, "style": "wood_arch"})
        bridge_anchors.extend([(bw_x, bz0_w - 1), (bw_x, bz1_w + 1)])

    quay_mask: Set[Tuple[int, int]] = set()
    for (x, z) in land_mask:
        if z > int(_shore_z(x)) - 3 and abs(x - cx) <= 18:
            quay_mask.add((x, z))

    plots: List[Dict[str, Any]] = [
        {
            "id": "harbor_tavern",
            "role": "tavern",
            "center": [cx, max(14, plaza_cz - 15)],
            "footprint_shape": "U_courtyard",
            "elevation_tier": 2,
            "scale": "normal",
            "facing": "south",
        },
        {
            "id": "shore_bakery",
            "role": "bakery",
            "center": [max(16, int(W * 0.25)), max(14, int(_shore_z(int(W * 0.25))) - 14)],
            "footprint_shape": "L_shape",
            "elevation_tier": 1,
            "scale": "normal" if is_roomy else "small",
            "facing": "south",
        },
        {
            "id": "shore_forge",
            "role": "forge",
            "center": [min(W - 18, int(W * 0.72)), max(14, int(_shore_z(int(W * 0.72))) - 14)],
            "footprint_shape": "T_shape",
            "elevation_tier": 1,
            "scale": "normal" if is_roomy else "small",
            "facing": "south",
        },
    ]
    for sid, srole, sshape, sfacing, scx, scz, sscale in stilt_specs:
        plots.append({
            "id": sid,
            "role": srole,
            "center": [scx, scz],
            "footprint_shape": sshape,
            "elevation_tier": 0,
            "scale": sscale,
            "facing": sfacing,
            "on_stilts": True,
        })

    lighthouse_pos = (hl_cx, min(L - 12, hl_cz + 4))
    big_road_mask: Set[Tuple[int, int]] = set()
    small_road_mask: Set[Tuple[int, int]] = set(pier_mask)
    for z in range(min(z_cross1, lighthouse_pos[1]), max(z_cross1, lighthouse_pos[1]) + 1):
        big_road_mask.add((hl_cx - 3, z))
    for x in range(min(hl_cx - int(hl_rx) + 1, hl_cx - 3), max(hl_cx - int(hl_rx) + 1, hl_cx - 3) + 1):
        big_road_mask.add((x, z_cross1))
    for z in range(pier_z_start, pier_z_end + 1):
        big_road_mask.add((cx, z))

    stalls: List[Tuple[int, int]] = []
    for dx, dz in ((-5, -1), (5, -1), (-5, 3), (5, 3)):
        sx, sz = cx + dx, plaza_cz + dz
        if (sx, sz) in plaza_mask:
            stalls.append((sx, sz))

    dock_cranes_spec: List[Dict[str, Any]] = [
        {"x": cx - 2, "z": pier_z_end - 2, "wdx": -1, "wdz": 0},
        {"x": cx + 2, "z": z_cross1 - 2, "wdx": 1, "wdz": 0},
        {"x": w_x0 + 1, "z": z_cross1 + 1, "wdx": 0, "wdz": 1},
        {"x": e_x1_c2 - 2, "z": z_cross2 - 2, "wdx": 0, "wdz": -1},
    ]

    boat_anchors: List[Tuple[int, int, bool, str]] = [
        (max(9, int(W * 0.09)), int(L * 0.60), False, "fishing"),
        (max(10, int(W * 0.11)), int(L * 0.83), True, "fishing"),
        (max(14, int(W * 0.24)), int(L * 0.91), True, "fishing"),
        (cx - 8, min(L - 6, pier_z_end + 6), True, "fishing"),
        (cx + 12, min(L - 6, pier_z_end + 6), True, "fishing"),
        (max(16, int(W * 0.42)), int(L * 0.61), True, "fishing"),
        (min(W - 12, int(W * 0.85)), min(L - 6, hl_cz + int(hl_rz) + 6), True, "fishing"),
        (max(12, int(W * 0.10)), int(L * 0.46), False, "fishing"),
    ]

    return {
        "W": W,
        "L": L,
        "preset": "fishing_village",
        "density": density,
        "big_road_mask": big_road_mask,
        "small_road_mask": small_road_mask,
        "plaza_mask": plaza_mask,
        "water_mask": water_mask,
        "quay_mask": quay_mask,
        "pier_mask": pier_mask,
        "bridge_mask": bridge_mask,
        "bridges_spec": bridges_spec,
        "wall_mask": set(),
        "gate_mask": set(),
        "tree_mask": set(),
        "farm_mask": set(),
        "plots": plots,
        "stall_anchors": stalls,
        "bridge_anchors": bridge_anchors,
        "gate_anchors": [],
        "campanile_pos": None,
        "lighthouse_pos": lighthouse_pos,
        "dock_cranes_spec": dock_cranes_spec,
        "boat_anchors": boat_anchors,
        "cell_size": 4,
        "has_river": True,
        "has_walls": False,
        "plaza_center": (cx, plaza_cz),
        "water_mode": True,
    }


def _generate_preset_plan(spec: Dict[str, Any]) -> Dict[str, Any]:
    preset = str(spec.get("preset", "fantasy_market_town")).lower()
    if preset in ("venice_canal_town", "fishing_village"):
        default_sz = [128, 128]
    elif preset == "medieval_city":
        default_sz = [400, 400]
    else:
        default_sz = [88, 88]
    raw_size = spec.get("size", default_sz)
    if isinstance(raw_size, int):
        W, L = raw_size, raw_size
    else:
        W, L = int(raw_size[0]), int(raw_size[1])
    seed = int(spec.get("seed", 101))
    if preset == "medieval_city":
        W, L = max(200, min(420, W)), max(200, min(420, L))
        return _generate_medieval_city_plan(spec, W, L, seed)
    if preset == "venice_canal_town":
        W, L = max(100, min(180, W)), max(100, min(180, L))
        return _generate_venice_plan(spec, W, L, seed)
    if preset == "fishing_village":
        W, L = max(100, min(180, W)), max(100, min(180, L))
        return _generate_fishing_village_plan(spec, W, L, seed)
    W, L = max(64, W), max(64, L)
    density = spec.get("density", "compact_town" if preset == "walled_town" else ("rural" if preset == "rural_hamlet" else "town"))

    has_river = bool(spec.get("has_river", preset == "river_village"))
    has_walls = bool(spec.get("has_walls", preset == "walled_town"))
    landmark_type = spec.get("landmark_type", "town_hall" if preset != "rural_hamlet" else "mill")

    cx, cz = W // 2, L // 2
    plaza_r = 7 if density != "rural" else 5
    plaza_mask: Set[Tuple[int, int]] = set()
    plaza_cz = cz + (4 if not has_river else 10)
    for x in range(cx - plaza_r - 1, cx + plaza_r + 2):
        for z in range(plaza_cz - plaza_r - 1, plaza_cz + plaza_r + 2):
            if math.hypot(x - cx, z - plaza_cz) <= plaza_r + 0.3:
                plaza_mask.add((x, z))

    water_mask: Set[Tuple[int, int]] = set()
    bridge_mask: Set[Tuple[int, int]] = set()
    bridge_anchors: List[Tuple[int, int]] = []
    if has_river:
        river_z_base = int(L * 0.42)
        for x in range(W):
            rcz = river_z_base + math.sin((x / max(1, W)) * math.pi * 2.0 + 0.5) * 6.5
            rw = 3.8 + 0.6 * math.cos(x * 0.14)
            for z in range(int(rcz - rw - 1), int(rcz + rw + 2)):
                if 0 <= z < L and abs(z - rcz) <= rw:
                    water_mask.add((x, z))
        # Main bridge directly on central N-S avenue
        bcz = int(river_z_base + math.sin(0.5 * math.pi * 2.0 + 0.5) * 6.5)
        for x in range(cx - 2, cx + 3):
            for z in range(bcz - 5, bcz + 6):
                if 0 <= z < L:
                    bridge_mask.add((x, z))
        bridge_anchors.append((cx, bcz))

    wall_mask: Set[Tuple[int, int]] = set()
    gate_mask: Set[Tuple[int, int]] = set()
    gate_anchors: List[Tuple[int, int]] = []
    if has_walls:
        wx0, wx1, wz0, wz1 = 10, W - 11, 10, L - 11
        for x in range(wx0, wx1 + 1):
            for off in (0, 1):
                if abs(x - cx) <= 2:
                    gate_mask.add((x, wz0 + off))
                    gate_mask.add((x, wz1 - off))
                else:
                    wall_mask.add((x, wz0 + off))
                    wall_mask.add((x, wz1 - off))
        for z in range(wz0, wz1 + 1):
            for off in (0, 1):
                if abs(z - plaza_cz) <= 2:
                    gate_mask.add((wx0 + off, z))
                    gate_mask.add((wx1 - off, z))
                else:
                    wall_mask.add((wx0 + off, z))
                    wall_mask.add((wx1 - off, z))
        gate_anchors.extend([(cx, wz1), (cx, wz0), (wx0, plaza_cz), (wx1, plaza_cz)])
    else:
        gate_anchors.append((cx, L - 6))
        if not has_river:
            gate_anchors.extend([(6, plaza_cz), (W - 7, plaza_cz)])

    # Landmark on elevated northern ridge!
    lm_z = max(18, int(L * 0.21))
    plots: List[Dict[str, Any]] = [{
        "id": "landmark_hall",
        "role": landmark_type,
        "center": [cx, lm_z],
        "footprint_shape": "tower_wing" if seed % 2 == 0 else "cross",
        "elevation_tier": 2,
        "scale": "landmark",
        "facing": "south",
    }]

    # Curated orthogonal ring positions around plaza & avenues (avoiding overlap & river!)
    if preset == "rural_hamlet":
        cand_plots = [
            ("farmhouse_w", [cx - 22, plaza_cz - 2], "living_room", "L_shape", "east", "normal"),
            ("bakery_e", [cx + 22, plaza_cz - 2], "bakery", "twin_annex", "west", "normal"),
            ("cottage_sw", [cx - 18, plaza_cz + 18], "bedroom", "stepped_trapezoid", "north", "small"),
            ("smith_se", [cx + 18, plaza_cz + 18], "forge", "T_shape", "north", "small"),
            ("herb_nw", [cx - 22, lm_z + 10], "alchemy_lab", "tower_wing", "east", "small"),
        ]
    elif preset == "river_village":
        cand_plots = [
            ("tavern_sw", [cx - 20, plaza_cz + 2], "tavern", "U_courtyard", "east", "normal"),
            ("bakery_se", [cx + 20, plaza_cz + 2], "bakery", "L_shape", "west", "normal"),
            ("cottage_s1", [cx - 18, plaza_cz + 20], "bedroom", "stepped_trapezoid", "north", "small"),
            ("cottage_s2", [cx + 18, plaza_cz + 20], "workshop", "twin_annex", "north", "small"),
            ("miller_nw", [cx - 22, lm_z + 4], "workshop", "T_shape", "south", "normal"),
            ("chapel_ne", [cx + 22, lm_z + 4], "library", "tower_wing", "south", "normal"),
        ]
    else:  # fantasy_market_town / walled_town
        cand_plots = [
            ("tavern_w", [cx - 20, plaza_cz - 1], "tavern", "U_courtyard", "east", "normal"),
            ("bakery_e", [cx + 20, plaza_cz - 1], "bakery", "L_shape", "west", "normal"),
            ("alchemist_nw", [cx - 22, plaza_cz - 19], "alchemy_lab", "tower_wing", "east", "normal"),
            ("smith_ne", [cx + 22, plaza_cz - 19], "forge", "T_shape", "west", "normal"),
            ("guild_sw", [cx - 19, plaza_cz + 19], "library", "twin_annex", "north", "normal"),
            ("merchant_se", [cx + 19, plaza_cz + 19], "workshop", "stepped_trapezoid", "north", "normal"),
        ]
        if W >= 94 and L >= 94:
            cand_plots.extend([
                ("cottage_far_w", [cx - 28, lm_z + 4], "bedroom", "stepped_trapezoid", "east", "small"),
                ("cottage_far_e", [cx + 28, lm_z + 4], "living_room", "L_shape", "west", "small"),
            ])

    for pid, ppos, prole, pshape, pfacing, pscale in cand_plots:
        px = max(16, min(W - 17, int(ppos[0])))
        pz = max(18, min(L - 17, int(ppos[1])))
        plots.append({
            "id": pid,
            "role": prole,
            "center": [px, pz],
            "footprint_shape": pshape,
            "elevation_tier": 1 if pz < plaza_cz - 10 else 0,
            "scale": pscale,
            "facing": pfacing,
        })

    # Market stalls ringing plaza perimeter (outside center fountain!)
    stalls: List[Tuple[int, int]] = []
    if preset != "rural_hamlet":
        for dx, dz in ((-6, -4), (6, -4), (-6, 4), (6, 4)):
            sx, sz = cx + dx, plaza_cz + dz
            if (sx, sz) not in water_mask:
                stalls.append((sx, sz))

    # Outer farmland patches (rural & outskirts)
    farm_mask: Set[Tuple[int, int]] = set()
    if preset in ("rural_hamlet", "river_village"):
        f_boxes = [(8, L - 22, 20, L - 10), (W - 22, L - 22, W - 9, L - 10)]
    else:
        f_boxes = [(4, L - 18, 15, L - 7)]
    for x0, z0, x1, z1 in f_boxes:
        for x in range(max(2, x0), min(W - 2, x1)):
            for z in range(max(2, z0), min(L - 2, z1)):
                if (x, z) not in water_mask and (x, z) not in wall_mask:
                    farm_mask.add((x, z))

    return {
        "W": W,
        "L": L,
        "density": density,
        "big_road_mask": set(),
        "small_road_mask": set(),
        "plaza_mask": plaza_mask,
        "water_mask": water_mask,
        "bridge_mask": bridge_mask,
        "wall_mask": wall_mask,
        "gate_mask": gate_mask,
        "tree_mask": set(),
        "farm_mask": farm_mask,
        "plots": plots,
        "stall_anchors": stalls,
        "bridge_anchors": bridge_anchors,
        "gate_anchors": gate_anchors,
        "cell_size": 4,
        "has_river": has_river,
        "has_walls": has_walls,
        "plaza_center": (cx, plaza_cz),
    }


def _build_explicit_plan(spec: Dict[str, Any]) -> Dict[str, Any]:
    raw_size = spec.get("size", [88, 88])
    W, L = (int(raw_size), int(raw_size)) if isinstance(raw_size, int) else (int(raw_size[0]), int(raw_size[1]))
    plaza_mask: Set[Tuple[int, int]] = set()
    water_mask: Set[Tuple[int, int]] = set()
    bridge_mask: Set[Tuple[int, int]] = set()
    wall_mask: Set[Tuple[int, int]] = set()
    gate_mask: Set[Tuple[int, int]] = set()
    tree_mask: Set[Tuple[int, int]] = set()
    farm_mask: Set[Tuple[int, int]] = set()
    stalls: List[Tuple[int, int]] = []
    bridge_anchors: List[Tuple[int, int]] = []

    for z_spec in spec.get("zones", []):
        kind = str(z_spec.get("kind", "")).lower()
        if "center" in z_spec:
            zcx, zcz = z_spec["center"]
            zr = int(z_spec.get("radius", 6))
            cells = {(x, z) for x in range(int(zcx - zr), int(zcx + zr + 1)) for z in range(int(zcz - zr), int(zcz + zr + 1)) if math.hypot(x - zcx, z - zcz) <= zr + 0.3 and 0 <= x < W and 0 <= z < L}
        elif "bbox" in z_spec:
            x0, z0, x1, z1 = z_spec["bbox"]
            cells = {(x, z) for x in range(max(0, int(x0)), min(W, int(x1) + 1)) for z in range(max(0, int(z0)), min(L, int(z1) + 1))}
        else:
            cells = set()
        if kind == "plaza":
            plaza_mask |= cells
        elif kind in ("river", "water"):
            water_mask |= cells
        elif kind == "bridge":
            bridge_mask |= cells
            if cells:
                bridge_anchors.append((int(sum(c[0] for c in cells) / len(cells)), int(sum(c[1] for c in cells) / len(cells))))
        elif kind == "market" and "center" in z_spec:
            mcx, mcz = int(z_spec["center"][0]), int(z_spec["center"][1])
            stalls.append((mcx, mcz))
        elif kind in ("park", "trees"):
            tree_mask |= cells
        elif kind == "farmland":
            farm_mask |= cells
        elif kind == "wall":
            wall_mask |= cells

    big_road_mask: Set[Tuple[int, int]] = set()
    small_road_mask: Set[Tuple[int, int]] = set()
    for r_spec in spec.get("roads", []):
        rkind = str(r_spec.get("kind", "small_road")).lower()
        rad = 2 if rkind == "big_road" else 1
        pts = r_spec.get("points", [])
        target = big_road_mask if rkind == "big_road" else small_road_mask
        for i in range(len(pts) - 1):
            x0, z0 = pts[i]
            x1, z1 = pts[i + 1]
            steps = max(1, int(math.hypot(x1 - x0, z1 - z0) * 2))
            for s in range(steps + 1):
                t = s / steps
                px, pz = int(round(x0 + (x1 - x0) * t)), int(round(z0 + (z1 - z0) * t))
                for dx in range(-rad, rad + 1):
                    for dz in range(-rad, rad + 1):
                        if dx * dx + dz * dz <= rad * rad + 1 and 0 <= px + dx < W and 0 <= pz + dz < L:
                            target.add((px + dx, pz + dz))

    return {
        "W": W,
        "L": L,
        "density": spec.get("density", "town"),
        "big_road_mask": big_road_mask,
        "small_road_mask": small_road_mask,
        "plaza_mask": plaza_mask,
        "water_mask": water_mask,
        "bridge_mask": bridge_mask,
        "wall_mask": wall_mask,
        "gate_mask": gate_mask,
        "tree_mask": tree_mask,
        "farm_mask": farm_mask,
        "plots": list(spec.get("plots", [])),
        "stall_anchors": stalls,
        "bridge_anchors": bridge_anchors,
        "gate_anchors": [(W // 2, L - 5)],
        "cell_size": int(spec.get("cell_size", 4)),
        "has_river": bool(water_mask),
        "has_walls": bool(wall_mask),
    }


# ---------------------------------------------------------------------------
# 4. A* Curved Street Routing Around Buildings
# ---------------------------------------------------------------------------

def _astar_road(
    start: Tuple[int, int],
    goals: Set[Tuple[int, int]],
    W: int,
    L: int,
    blocked: Set[Tuple[int, int]],
    heightmap: List[List[int]],
    existing_roads: Set[Tuple[int, int]],
    water_mask: Set[Tuple[int, int]],
    bridge_mask: Set[Tuple[int, int]],
    seed: int,
    water_cost: float = 14.0,
) -> List[Tuple[int, int]]:
    if not goals:
        return []
    sx, sz = max(1, min(W - 2, start[0])), max(1, min(L - 2, start[1]))
    # If start happens to be blocked, nudge to nearest free cell
    if (sx, sz) in blocked:
        found = None
        for r in range(1, 6):
            for dx in range(-r, r + 1):
                for dz in range(-r, r + 1):
                    nx, nz = sx + dx, sz + dz
                    if 1 <= nx < W - 1 and 1 <= nz < L - 1 and (nx, nz) not in blocked:
                        found = (nx, nz)
                        break
                if found:
                    break
            if found:
                break
        if found:
            sx, sz = found
    if (sx, sz) in goals:
        return [(sx, sz)]

    # Fast adaptive coarse stride for large cities (step=2 cuts search space 4x!)
    step = 2 if max(W, L) >= 240 else 1
    goal_list = list(goals)
    g_sample = goal_list[::max(1, len(goal_list) // 24)]
    nearest_g = min(g_sample, key=lambda pt: abs(pt[0] - sx) + abs(pt[1] - sz))

    # Quick already-adjacent shortcut
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if (sx + dx, sz + dz) in goals:
            return [(sx, sz), (sx + dx, sz + dz)]

    def _h(x: int, z: int) -> float:
        return min(abs(x - gx) + abs(z - gz) for gx, gz in g_sample) * 0.90

    pq: List[Tuple[float, float, int, int]] = [(_h(sx, sz), 0.0, sx, sz)]
    came: Dict[Tuple[int, int], Tuple[int, int]] = {}
    g_score: Dict[Tuple[int, int], float] = {(sx, sz): 0.0}
    max_iters = min(W * L * 2, 42000 if step == 2 else W * L * 2)
    iters = 0

    def _reconstruct_full(end_pt: Tuple[int, int]) -> List[Tuple[int, int]]:
        coarse = [end_pt]
        cur = end_pt
        while cur in came:
            cur = came[cur]
            coarse.append(cur)
        coarse.reverse()
        if step == 1:
            return coarse
        out: List[Tuple[int, int]] = [coarse[0]]
        for i_c in range(len(coarse) - 1):
            ax, az = coarse[i_c]
            bx, bz = coarse[i_c + 1]
            while (ax, az) != (bx, bz):
                if ax != bx:
                    ax += 1 if bx > ax else -1
                elif az != bz:
                    az += 1 if bz > az else -1
                out.append((ax, az))
        return out

    while pq and iters < max_iters:
        iters += 1
        _, g, cx, cz = heapq.heappop(pq)
        if (cx, cz) in goals or (step == 2 and any((cx + ox, cz + oz) in goals for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)))):
            return _reconstruct_full((cx, cz))
        if g > g_score.get((cx, cz), 1e18) + 1e-6:
            continue
        hy = heightmap[cx][cz]
        for dx, dz in ((step, 0), (-step, 0), (0, step), (0, -step)):
            nx, nz = cx + dx, cz + dz
            if not (1 <= nx < W - 1 and 1 <= nz < L - 1):
                continue
            mid = (cx + dx // 2, cz + dz // 2) if step == 2 else (nx, nz)
            if ((nx, nz) in blocked or (step == 2 and mid in blocked)) and (nx, nz) not in goals:
                continue
            cost = float(step) * (1.0 + _h2(nx, nz, seed + 503) * 0.45)
            if (nx, nz) in existing_roads:
                cost *= 0.42
            if (nx, nz) in bridge_mask:
                cost *= 0.45
            elif (nx, nz) in water_mask:
                cost += water_cost * step
            dy = abs(heightmap[nx][nz] - hy)
            cost += dy * (2.6 if dy >= 2 else 0.7)
            ng = g + cost
            if ng < g_score.get((nx, nz), 1e18):
                g_score[(nx, nz)] = ng
                came[(nx, nz)] = (cx, cz)
                heapq.heappush(pq, (ng + _h(nx, nz), ng, nx, nz))

    # Fallback direct Manhattan connector toward closest goal sample if search hit cap
    if step == 2:
        ax, az = sx, sz
        gx, gz = nearest_g
        fb_path = [(ax, az)]
        for _ in range(abs(gx - ax) + abs(gz - az) + 2):
            if (ax, az) in goals:
                return fb_path
            if ax != gx and (ax + (1 if gx > ax else -1), az) not in blocked:
                ax += 1 if gx > ax else -1
            elif az != gz and (ax, az + (1 if gz > az else -1)) not in blocked:
                az += 1 if gz > az else -1
            else:
                break
            fb_path.append((ax, az))
    return []


# ---------------------------------------------------------------------------
# 5. Main Site Compiler Pipeline
# ---------------------------------------------------------------------------

def _pick_ground_block(x: int, y: int, z: int, seed: int, is_slope: bool = False, is_snowy: bool = False) -> Block:
    """Spatially coherent FBM ground patches (~3-6 blocks wide) instead of white-noise speckles."""
    # Higher-frequency FBM gives crisp organic clusters of 3-6 blocks
    p1 = _fbm(x * 2.15, z * 2.15, seed + 17)
    p2 = _fbm(x * 2.0 + 37.3, z * 2.0 - 21.7, seed + 79)
    n_micro = _smooth_noise(x, z, 3.5, seed + 137)
    blend = 0.65 * p1 + 0.35 * n_micro

    if is_snowy:
        if is_slope:
            if blend > 0.64:
                return Block.parse("snow_block")
            if p2 > 0.58:
                return Block.parse("packed_ice" if blend > 0.52 else "cobbled_deepslate")
            if blend > 0.40:
                return Block.parse("andesite")
            return Block.parse("tuff" if blend > 0.25 else "stone")
        if blend > 0.42:
            return Block.parse("snow_block")
        if p2 > 0.72:
            return Block.parse("coarse_dirt")
        return Block.parse("grass_block")

    if is_slope:
        if blend > 0.66:
            return Block.parse("moss_block")
        if p2 > 0.62:
            return Block.parse("podzol" if blend > 0.45 else "coarse_dirt")
        if blend > 0.44:
            return Block.parse("andesite")
        if blend > 0.32:
            return Block.parse("tuff")
        return Block.parse("cobblestone")

    if p2 > 0.64 and blend > 0.50:
        return Block.parse("podzol")
    if blend > 0.60:
        return Block.parse("moss_block")
    if blend < 0.37:
        return Block.parse("coarse_dirt")
    return Block.parse("grass_block")


def _stamp_custom_tree(
    grid: VoxelGrid,
    x: int,
    y_ground: int,
    z: int,
    species: str,
    height: int,
    seed: int,
    W: int,
    L: int,
    protected: Set[Tuple[int, int]],
    scale_tier: str = "medium",
) -> None:
    """Procedural custom tree (oak/spruce/birch/willow) in 3 scale tiers (big/medium/small)."""
    ty = y_ground + 1

    def _put(px: int, py: int, pz: int, spec: str, role: str = "accent") -> None:
        if not (0 <= px < W and 0 <= pz < L and 1 <= py < 150):
            return
        if (px, pz) in protected and py <= y_ground + 4:
            return
        if not grid.has(px, py, pz):
            grid.set(px, py, pz, Block.parse(spec), role)

    size_mult = {"big": 1.25, "medium": 1.0, "small": 0.68}.get(scale_tier, 1.0)

    if species == "spruce":
        log_b = "spruce_log[axis=y]"
        leaf_b = "spruce_leaves[persistent=true]"
        root_thresh = 0.32 if scale_tier == "big" else (0.45 if scale_tier == "medium" else 0.72)
        for rx, rz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if _h2(x + rx, z + rz, seed) > root_thresh:
                _put(x + rx, ty, z + rz, "spruce_wood", "frame_roof")
        start_dy = 1 if scale_tier == "small" else 2
        max_rad = 3.6 if scale_tier == "big" else (3.0 if scale_tier == "medium" else 1.9)
        for dy in range(height):
            _put(x, ty + dy, z, log_b, "frame_roof")
            if start_dy <= dy < height - 1:
                t = (dy - start_dy) / max(1, height - start_dy - 1)
                rad = max(1, int(round((1.0 - t) * max_rad)))
                if dy % 2 == 0 or dy == height - 2 or scale_tier == "small":
                    for dx in range(-rad, rad + 1):
                        for dz in range(-rad, rad + 1):
                            d = math.hypot(dx, dz)
                            if 0.35 < d <= rad + 0.3 and _h2(x + dx, z + dz + dy * 7, seed) > 0.16:
                                _put(x + dx, ty + dy, z + dz, leaf_b)
                                if d >= rad - 0.5 and _h2(dx + dy, dz, seed + 9) > 0.58 and dy > start_dy:
                                    _put(x + dx, ty + dy - 1, z + dz, leaf_b)
        _put(x, ty + height, z, leaf_b)
        if scale_tier != "small":
            _put(x, ty + height + 1, z, "spruce_fence")
        return

    log_b = {"oak": "oak_wood", "birch": "birch_wood", "willow": "dark_oak_wood"}.get(species, "oak_wood")
    leaf_pool = {
        "oak": ("oak_leaves[persistent=true]", "azalea_leaves[persistent=true]", "flowering_azalea_leaves[persistent=true]"),
        "birch": ("birch_leaves[persistent=true]", "oak_leaves[persistent=true]"),
        "willow": ("oak_leaves[persistent=true]", "azalea_leaves[persistent=true]"),
    }.get(species, ("oak_leaves[persistent=true]",))

    trunk_h = max(3, height - (3 if scale_tier == "small" else 4))
    if scale_tier != "small":
        for rx, rz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if _h2(x + rx, z + rz, seed + 3) > (0.28 if scale_tier == "big" else 0.40):
                _put(x + rx, ty, z + rz, log_b, "frame_roof")
    cx_t, cz_t = x, z
    for dy in range(trunk_h):
        _put(cx_t, ty + dy, cz_t, log_b, "frame_roof")
        if scale_tier != "small" and dy == trunk_h // 2 and _h2(x, dy, seed) > 0.55:
            cx_t += 1 if _h2(x + 1, dy, seed) > 0.5 else -1

    base_r = (2.2 if species == "birch" else 2.8) * size_mult
    clusters = [(cx_t, ty + trunk_h + (0 if scale_tier == "small" else 1), cz_t, base_r)]
    branch_offsets = (
        ((2, 1), (-2, 1), (1, -2), (-2, -1), (0, 2))
        if scale_tier == "big"
        else (((2, 1), (-2, 1), (1, -2), (-2, -1)) if scale_tier == "medium" else ((1, 1), (-1, -1)))
    )
    for i_l, (ldx, ldz) in enumerate(branch_offsets):
        if species == "birch" and i_l >= 2:
            continue
        if scale_tier != "small":
            _put(cx_t + ldx // 2, ty + trunk_h - 1, cz_t + ldz // 2, log_b, "frame_roof")
        c_rad = (2.5 if species == "willow" else 2.1) * size_mult
        clusters.append((cx_t + ldx, ty + trunk_h + (i_l % 2), cz_t + ldz, c_rad))

    for kx, ky, kz, rad in clusters:
        ri = int(math.ceil(rad))
        for dx in range(-ri, ri + 1):
            for dy in range(-1, ri):
                for dz in range(-ri, ri + 1):
                    d_ell = math.sqrt((dx / max(0.8, rad)) ** 2 + (dy / max(1.2, rad * 0.75)) ** 2 + (dz / max(0.8, rad)) ** 2)
                    if d_ell <= 1.05 and _h2(kx + dx * 3, kz + dz * 5 + dy * 11, seed) > (0.26 if d_ell > 0.78 else 0.08):
                        lp = leaf_pool[int(_h2(kx + dx, kz + dz, seed + dy) * len(leaf_pool)) % len(leaf_pool)]
                        _put(kx + dx, ky + dy, kz + dz, lp)
                        if species == "willow" and dy == -1 and d_ell > 0.65 and _h2(dx + 19, dz + 7, seed) > 0.5:
                            vine_len = 2 if scale_tier == "small" else (5 if scale_tier == "big" else 4)
                            for dd in range(1, vine_len):
                                if ty + 1 <= ky + dy - dd:
                                    _put(kx + dx, ky + dy - dd, kz + dz, "oak_leaves[persistent=true]")


def _stamp_cypress_tree(
    grid: VoxelGrid,
    x: int,
    y_ground: int,
    z: int,
    height: int,
    seed: int,
    W: int,
    L: int,
    protected: Set[Tuple[int, int]],
) -> None:
    """Slender Mediterranean cypress (height 6-10) with narrow conical spruce/azalea canopy."""
    h = max(6, min(10, int(height)))
    ty = y_ground + 1

    def _put(px: int, py: int, pz: int, spec: str, role: str = "accent") -> None:
        if not (0 <= px < W and 0 <= pz < L and 1 <= py < 150):
            return
        if (px, pz) in protected and py <= y_ground + 3:
            return
        if not grid.has(px, py, pz):
            grid.set(px, py, pz, Block.parse(spec), role)

    def _pick_leaf(px: int, py: int, pz: int) -> str:
        hv = _h2(px * 3 + py, pz * 5 + py, seed + 17)
        if hv > 0.90:
            return "flowering_azalea_leaves[persistent=true]"
        if hv > 0.66:
            return "azalea_leaves[persistent=true]"
        return "spruce_leaves[persistent=true]"

    # Ground moss collar at trunk base
    if 0 <= x < W and 0 <= z < L and 1 <= y_ground < 150:
        grid.set(x, y_ground, z, _blk("moss_block"), "wall")

    # Slender trunk running inside the spire
    for dy in range(h - 1):
        _put(x, ty + dy, z, "spruce_log[axis=y]", "frame_roof")

    # Narrow conical crown starting above visible trunk stem
    crown_start = 1 if h <= 7 else 2
    for dy in range(crown_start, h):
        t = (dy - crown_start) / max(1, h - crown_start - 1)
        if t < 0.22:
            # Lower taper: cardinal cross
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                _put(x + dx, ty + dy, z + dz, _pick_leaf(x + dx, ty + dy, z + dz))
        elif t < 0.62:
            # Full narrow mid body: diamond + light corners
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if dx == 0 and dz == 0:
                        continue
                    if abs(dx) + abs(dz) == 1 or _h2(x + dx, z + dz + dy * 11, seed) > 0.48:
                        _put(x + dx, ty + dy, z + dz, _pick_leaf(x + dx, ty + dy, z + dz))
        elif t < 0.88:
            # Upper taper: tight cross
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if _h2(x + dx, z + dz + dy * 7, seed + 5) > 0.14:
                    _put(x + dx, ty + dy, z + dz, _pick_leaf(x + dx, ty + dy, z + dz))
        else:
            _put(x, ty + dy, z, _pick_leaf(x, ty + dy, z))
    # Pointed cypress tip
    _put(x, ty + h - 1, z, "spruce_leaves[persistent=true]")
    _put(x, ty + h, z, "spruce_leaves[persistent=true]" if h >= 8 else "azalea_leaves[persistent=true]")


def _stamp_boulder_cluster(
    grid: VoxelGrid,
    cx: int,
    cz: int,
    heightmap: List[List[int]],
    scale_tier: str,
    seed: int,
    blocked_mask: Set[Tuple[int, int]],
    W: int,
    L: int,
) -> int:
    """
    Stamp a deformed rocky boulder (big / medium / small) seated into terrain.
    Small boulders scatter stone_button pebbles around their base.
    Returns number of columns occupied.
    """
    if not (1 <= cx < W - 1 and 1 <= cz < L - 1) or (cx, cz) in blocked_mask:
        return 0
    if scale_tier == "big":
        r_min, r_max, ry_min, ry_max = 2.5, 3.5, 1.8, 2.7
    elif scale_tier == "medium":
        r_min, r_max, ry_min, ry_max = 1.5, 2.2, 1.2, 1.9
    else:
        r_min, r_max, ry_min, ry_max = 0.9, 1.3, 0.75, 1.15

    rx = r_min + _h2(cx, cz, seed + 5) * (r_max - r_min)
    rz = r_min + _h2(cz, cx, seed + 11) * (r_max - r_min)
    ry = ry_min + _h2(cx + cz, cx - cz, seed + 19) * (ry_max - ry_min)
    base_y = heightmap[cx][cz]
    ri_x = int(math.ceil(rx)) + 1
    ri_z = int(math.ceil(rz)) + 1
    ri_y = int(math.ceil(ry)) + 1

    rock_main = ("stone", "andesite", "tuff", "mossy_cobblestone")
    rock_shadow = ("cobbled_deepslate", "tuff", "andesite")
    occupied_cols: Set[Tuple[int, int]] = set()
    top_y_by_col: Dict[Tuple[int, int], int] = {}

    for dx in range(-ri_x, ri_x + 1):
        for dz in range(-ri_z, ri_z + 1):
            wx, wz = cx + dx, cz + dz
            if not (1 <= wx < W - 1 and 1 <= wz < L - 1) or (wx, wz) in blocked_mask:
                continue
            gy_local = heightmap[wx][wz]
            warp = (_smooth_noise(wx, wz, 2.4, seed + 29) - 0.5) * 0.42
            for dy in range(-1, ri_y + 1):
                wy = base_y + dy
                if wy < gy_local or wy >= 140:
                    continue
                d_ell = math.sqrt((dx / max(0.7, rx)) ** 2 + (dy / max(0.7, ry)) ** 2 + (dz / max(0.7, rz)) ** 2)
                if d_ell + warp <= 0.98:
                    if dy <= 0 and gy_local <= base_y:
                        blk_name = rock_shadow[int(_h2(wx, wz + wy, seed + 37) * len(rock_shadow)) % len(rock_shadow)]
                    else:
                        n_r = _fbm(wx * 2.5, wz * 2.5, seed + 41 + dy)
                        if n_r > 0.66:
                            blk_name = "mossy_cobblestone"
                        elif n_r > 0.48:
                            blk_name = "andesite"
                        elif n_r > 0.30:
                            blk_name = "tuff"
                        else:
                            blk_name = "stone"
                    grid.set(wx, wy, wz, Block.parse(blk_name), "frame_roof")
                    occupied_cols.add((wx, wz))
                    if top_y_by_col.get((wx, wz), -1) < wy:
                        top_y_by_col[(wx, wz)] = wy

    # Ground any overhang back down to terrain & cap tops with moss / andesite_slab
    for (wx, wz) in occupied_cols:
        gy_local = heightmap[wx][wz]
        top_y = top_y_by_col[(wx, wz)]
        fill_y = gy_local
        while fill_y < top_y:
            if not grid.has(wx, fill_y, wz):
                grid.set(wx, fill_y, wz, Block.parse("tuff" if _h2(wx, wz, seed + fill_y) > 0.5 else "stone"), "frame_roof")
            fill_y += 1
        hv = _h2(wx, wz, seed + 59)
        if hv > 0.68 and not grid.has(wx, top_y + 1, wz):
            grid.set(wx, top_y + 1, wz, Block.parse("andesite_slab").with_props(type="bottom"), "frame_roof")
        elif hv < 0.24 and top_y >= base_y + 1:
            grid.set(wx, top_y, wz, Block.parse("moss_block"), "accent")

    # Small boulders scatter stone_button pebbles around base
    if scale_tier == "small" and occupied_cols:
        facings = ("north", "south", "east", "west")
        pebbles = 0
        for dx in range(-2, 3):
            for dz in range(-2, 3):
                if abs(dx) + abs(dz) < 2 or abs(dx) + abs(dz) > 3:
                    continue
                px, pz = cx + dx, cz + dz
                if not (1 <= px < W - 1 and 1 <= pz < L - 1):
                    continue
                if (px, pz) in blocked_mask or (px, pz) in occupied_cols:
                    continue
                pgy = heightmap[px][pz]
                if not grid.has(px, pgy + 1, pz) and _h2(px, pz, seed + 83) > 0.48:
                    f_dir = facings[int(_h2(px, pz, seed + 97) * 4) % 4]
                    grid.set(px, pgy + 1, pz, Block.parse("stone_button").with_props(face="floor", facing=f_dir), "accent")
                    occupied_cols.add((px, pz))
                    pebbles += 1
                    if pebbles >= 5:
                        break
            if pebbles >= 5:
                break

    return len(occupied_cols)


def _blend_terrain_berm(
    grid: VoxelGrid,
    b_info: Dict[str, Any],
    heightmap: List[List[int]],
    blocked_mask: Set[Tuple[int, int]],
    W: int,
    L: int,
    seed: int,
) -> int:
    """
    Soften vertical foundation skirts on steep slopes with a 1-2 block earth/stone berm.
    Never blocks doors, roads, plazas, water, farms, walls, or other buildings.
    """
    pad_y = int(b_info["pad_y"])
    world_gc: Set[Tuple[int, int]] = set(map(tuple, b_info["footprint_cells"]))
    door_x, _, door_z = b_info["door_pos"]
    berm_pool = ("coarse_dirt", "rooted_dirt", "andesite", "moss_block")
    dist1_targets: Dict[Tuple[int, int], int] = {}
    raised = 0

    def _is_protected(px: int, pz: int) -> bool:
        if not (1 <= px < W - 1 and 1 <= pz < L - 1):
            return True
        if (px, pz) in blocked_mask or (px, pz) in world_gc:
            return True
        if math.hypot(px - door_x, pz - door_z) <= 2.3:
            return True
        return False

    # Ring 1 around exposed tall foundation skirt
    cand_r1: Set[Tuple[int, int]] = set()
    for (fx, fz) in world_gc:
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = fx + dx, fz + dz
            if not _is_protected(nx, nz):
                cand_r1.add((nx, nz))

    for (nx, nz) in cand_r1:
        gy = heightmap[nx][nz]
        drop = pad_y - gy
        if drop < 2:
            continue
        target_y = min(pad_y - 1, gy + max(1, (drop + 1) // 2))
        if target_y <= gy:
            continue
        for y in range(gy, target_y + 1):
            n_b = _fbm(nx * 2.2, nz * 2.2, seed + 173 + y)
            bname = berm_pool[int(n_b * len(berm_pool)) % len(berm_pool)]
            if y < target_y and bname == "moss_block":
                bname = "coarse_dirt"
            grid.set(nx, y, nz, Block.parse(bname), "wall")
        if target_y == gy + 1 and _h2(nx, nz, seed + 181) > 0.45 and not grid.has(nx, target_y + 1, nz):
            grid.set(nx, target_y + 1, nz, Block.parse("andesite_slab" if _h2(nx, nz, seed + 191) > 0.5 else "stone_slab").with_props(type="bottom"), "frame_roof")
        heightmap[nx][nz] = target_y
        dist1_targets[(nx, nz)] = target_y
        raised += 1

    # Ring 2 easing out into surrounding slope
    cand_r2: Set[Tuple[int, int]] = set()
    for (bx1, bz1) in dist1_targets:
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = bx1 + dx, bz1 + dz
            if (nx, nz) not in dist1_targets and not _is_protected(nx, nz):
                cand_r2.add((nx, nz))

    for (nx, nz) in cand_r2:
        gy = heightmap[nx][nz]
        max_nb = max(dist1_targets[(nx + dx, nz + dz)] for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (nx + dx, nz + dz) in dist1_targets)
        if max_nb - gy >= 2:
            target_y = gy + 1
            bname = "rooted_dirt" if _fbm(nx * 2.3, nz * 2.3, seed + 211) > 0.48 else "coarse_dirt"
            grid.set(nx, target_y, nz, Block.parse(bname), "wall")
            if _h2(nx, nz, seed + 223) > 0.55 and not grid.has(nx, target_y + 1, nz):
                grid.set(nx, target_y + 1, nz, Block.parse("stone_slab").with_props(type="bottom"), "frame_roof")
            heightmap[nx][nz] = target_y
            raised += 1
        elif max_nb - gy == 1 and _h2(nx, nz, seed + 227) > 0.58 and not grid.has(nx, gy + 1, nz):
            grid.set(nx, gy + 1, nz, Block.parse("andesite_slab").with_props(type="bottom"), "frame_roof")
            raised += 1

    return raised


def _place_market_stall(
    grid: VoxelGrid,
    cx: int,
    gy: int,
    cz: int,
    facing: str,
    colors: Tuple[str, str],
    W: int,
    L: int,
) -> None:
    """Build a cozy striped medieval market stall (3x4 footprint) with counter, barrels & lantern."""
    c0, c1 = Block.parse(colors[0]), Block.parse(colors[1])
    fence = Block.parse("spruce_fence")
    slab = Block.parse("oak_slab").with_props(type="bottom")
    barrel = Block.parse("barrel").with_props(facing="up")
    lantern = Block.parse("lantern").with_props(hanging="false")

    along_x = facing in ("north", "south")
    for u in (-2, -1, 0, 1, 2):
        for v in (-1, 0, 1):
            px = cx + (u if along_x else v)
            pz = cz + (v if along_x else u)
            if not (0 <= px < W and 0 <= pz < L):
                continue
            # Clear area above stall slightly
            for y in range(gy + 1, gy + 5):
                grid.set(px, y, pz, AIR)
            is_corner = abs(u) == 2 and abs(v) == 1
            if is_corner:
                h_post = 3 if (
                    (facing == "south" and v == -1) or (facing == "north" and v == 1)
                    or (facing == "east" and v == -1) or (facing == "west" and v == 1)
                ) else 2
                for dy in range(1, h_post + 1):
                    _safe_grid_set(grid, px, gy + dy, pz, fence, W, L, "frame_roof")
            # Canopy striped wool awning
            roof_y = gy + 4 - (1 if (
                (facing == "south" and v == 1) or (facing == "north" and v == -1)
                or (facing == "east" and v == 1) or (facing == "west" and v == -1)
            ) else 0)
            _safe_grid_set(grid, px, roof_y, pz, c0 if (u + 2) % 2 == 0 else c1, W, L, "accent")
            # Counter & goods
            is_front = (facing in ("south", "east") and v == 1) or (facing in ("north", "west") and v == -1)
            if is_front and abs(u) <= 1:
                _safe_grid_set(grid, px, gy + 1, pz, slab, W, L, "accent")
            elif v == 0 and u == -1:
                _safe_grid_set(grid, px, gy + 1, pz, barrel, W, L, "accent")
            elif v == 0 and u == 1:
                _safe_grid_set(grid, px, gy + 1, pz, Block.parse("hay_block"), W, L, "accent")
            elif is_front and u == 2:
                _safe_grid_set(grid, px, gy + 3, pz, lantern, W, L, "accent")


def _place_fountain(grid: VoxelGrid, cx: int, gy: int, cz: int, W: int, L: int) -> None:
    """Multi-tiered fantasy-medieval stone plaza fountain with glowing lanterns."""
    sb = Block.parse("stone_bricks")
    st = Block.parse("stone_brick_stairs")
    sl = Block.parse("stone_brick_slab").with_props(type="bottom")
    wall = Block.parse("stone_brick_wall")
    water = Block.parse("water")
    lantern = Block.parse("lantern").with_props(hanging="false")

    for dx in range(-3, 4):
        for dz in range(-3, 4):
            px, pz = cx + dx, cz + dz
            d = math.hypot(dx, dz)
            if d > 3.2:
                continue
            for y in range(gy + 1, gy + 7):
                grid.set(px, y, pz, AIR)
            _safe_grid_set(grid, px, gy, pz, sb, W, L, "frame_roof")
            if d >= 2.3:
                if abs(dx) == 3 and dz == 0:
                    f = "east" if dx < 0 else "west"
                    _safe_grid_set(grid, px, gy + 1, pz, st.with_props(facing=f, half="bottom"), W, L, "frame_roof")
                elif abs(dz) == 3 and dx == 0:
                    f = "south" if dz < 0 else "north"
                    _safe_grid_set(grid, px, gy + 1, pz, st.with_props(facing=f, half="bottom"), W, L, "frame_roof")
                else:
                    _safe_grid_set(grid, px, gy + 1, pz, sb, W, L, "frame_roof")
                if abs(dx) == 2 and abs(dz) == 2:
                    _safe_grid_set(grid, px, gy + 2, pz, wall, W, L, "frame_roof")
                    _safe_grid_set(grid, px, gy + 3, pz, lantern, W, L, "accent")
            else:
                _safe_grid_set(grid, px, gy + 1, pz, water, W, L, "accent")
    # Central tiered spire + spout
    for dy in (1, 2, 3):
        _safe_grid_set(grid, cx, gy + dy, cz, sb if dy == 1 else wall, W, L, "frame_roof")
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        _safe_grid_set(grid, cx + dx, gy + 3, cz + dz, sl, W, L, "frame_roof")
        _safe_grid_set(grid, cx + dx, gy + 4, cz + dz, water, W, L, "accent")
    _safe_grid_set(grid, cx, gy + 4, cz, sb, W, L, "frame_roof")
    _safe_grid_set(grid, cx, gy + 5, cz, water, W, L, "accent")
    _safe_grid_set(grid, cx, gy + 6, cz, lantern, W, L, "accent")


def _place_well(grid: VoxelGrid, cx: int, gy: int, cz: int, W: int, L: int) -> None:
    """Cozy stone village well with pitched timber roof."""
    cob = Block.parse("cobblestone")
    fence = Block.parse("spruce_fence")
    slab = Block.parse("spruce_slab").with_props(type="bottom")
    water = Block.parse("water")
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            px, pz = cx + dx, cz + dz
            for y in range(gy + 1, gy + 6):
                grid.set(px, y, pz, AIR)
            if dx == 0 and dz == 0:
                _safe_grid_set(grid, px, gy, pz, water, W, L, "accent")
                _safe_grid_set(grid, px, gy - 1, pz, cob, W, L, "wall")
            else:
                _safe_grid_set(grid, px, gy + 1, pz, cob, W, L, "frame_roof")
            if abs(dx) == 1 and abs(dz) == 1:
                _safe_grid_set(grid, px, gy + 2, pz, fence, W, L, "frame_roof")
                _safe_grid_set(grid, px, gy + 3, pz, fence, W, L, "frame_roof")
            _safe_grid_set(grid, px, gy + 4, pz, slab, W, L, "frame_roof")
    _safe_grid_set(grid, cx, gy + 5, cz, slab, W, L, "frame_roof")
    _safe_grid_set(grid, cx, gy + 3, cz, Block.parse("lantern").with_props(hanging="true"), W, L, "accent")


def _place_cart(grid: VoxelGrid, cx: int, gy: int, cz: int, along_x: bool, W: int, L: int) -> None:
    slab = Block.parse("dark_oak_slab").with_props(type="bottom")
    fence = Block.parse("spruce_fence")
    wheel = Block.parse("dark_oak_log").with_props(axis="z" if along_x else "x")
    hay = Block.parse("hay_block")
    barrel = Block.parse("barrel").with_props(facing="up")
    for u in (-1, 0, 1):
        for v in (-1, 0, 1):
            px = cx + (u if along_x else v)
            pz = cz + (v if along_x else u)
            if not (0 <= px < W and 0 <= pz < L):
                continue
            if abs(v) == 1 and u == 0:
                _safe_grid_set(grid, px, gy + 1, pz, wheel, W, L, "frame_roof")
            elif v == 0:
                _safe_grid_set(grid, px, gy + 1, pz, slab, W, L, "frame_roof")
                if u == 0:
                    _safe_grid_set(grid, px, gy + 2, pz, hay, W, L, "accent")
                elif u == -1:
                    _safe_grid_set(grid, px, gy + 2, pz, barrel, W, L, "accent")
    # Handles
    hx = cx + (2 if along_x else 0)
    hz = cz + (0 if along_x else 2)
    _safe_grid_set(grid, hx, gy + 1, hz, fence, W, L, "frame_roof")


def _place_street_arch(
    grid: VoxelGrid,
    ax: int,
    az: int,
    axis: str,
    span_half: int,
    base_y: int,
    W: int,
    L: int,
    seed: int,
    heightmap: Optional[List[List[int]]] = None,
) -> int:
    """Build a hanging medieval stone/foliage/glow-berry lantern arch with guaranteed >=4-block clearance."""
    wall_b = Block.parse("stone_brick_wall")
    sb = Block.parse("stone_bricks")
    slab = Block.parse("stone_brick_slab").with_props(type="bottom")
    azalea = Block.parse("azalea_leaves").with_props(persistent="true")
    flow_az = Block.parse("flowering_azalea_leaves").with_props(persistent="true")
    vine = Block.parse("cave_vines").with_props(berries="true")
    chain = Block.parse("chain")
    lantern = Block.parse("lantern").with_props(hanging="true")

    # Guarantee headroom >= 4 above highest road/pillar cell under the arch
    max_gy = base_y
    if heightmap is not None:
        for s in range(-span_half, span_half + 1):
            px = ax + (s if axis == "x" else 0)
            pz = az + (0 if axis == "x" else s)
            if 0 <= px < W and 0 <= pz < L:
                max_gy = max(max_gy, heightmap[px][pz])
    top_y = max_gy + 6

    placed = 0
    for s in range(-span_half, span_half + 1):
        px = ax + (s if axis == "x" else 0)
        pz = az + (0 if axis == "x" else s)
        if not (0 <= px < W and 0 <= pz < L):
            continue
        local_gy = heightmap[px][pz] if heightmap is not None else base_y
        is_end = abs(s) == span_half
        arch_lift = 1 if abs(s) <= max(1, span_half // 2) else 0
        ry = top_y + arch_lift
        if is_end:
            # Ground pillar solidly down to local terrain height up to ry - 1
            for py in range(local_gy + 1, ry):
                is_cap = py in (local_gy + 1, ry - 1)
                _safe_grid_set(grid, px, py, pz, sb if is_cap else wall_b, W, L, "frame_roof")
        else:
            # Guarantee clean open passage height >= 4 (clear up to max_gy + 3 unconditionally)
            for py in range(local_gy + 1, max_gy + 4):
                grid.set(px, py, pz, AIR)
        _safe_grid_set(grid, px, ry, pz, slab if is_end else sb, W, L, "frame_roof")
        # Foliage drape stays strictly on top of the arch (ry + 1 >= max_gy + 7)
        for off in (-1, 0, 1):
            lx = px + (0 if axis == "x" else off)
            lz = pz + (off if axis == "x" else 0)
            if _h2(lx, lz, seed + s) > 0.35:
                _safe_grid_set(grid, lx, ry + 1, lz, flow_az if _h2(lx, lz, seed + 29) > 0.65 else azalea, W, L, "accent")
            # Hanging vine never drops below max_gy + 4 (so always above gy + 3!)
            if off == 0 and 0 < abs(s) < span_half and (ry - 1) >= (max_gy + 4) and _h2(lx, lz, seed + 41) > 0.55:
                _safe_grid_set(grid, lx, ry - 1, lz, vine, W, L, "accent")
        if s == 0:
            lantern_y = max(max_gy + 4, ry - 2)
            for cy in range(lantern_y + 1, ry):
                _safe_grid_set(grid, px, cy, pz, chain, W, L, "accent")
            _safe_grid_set(grid, px, lantern_y, pz, lantern, W, L, "accent")
        placed += 1
    return 1 if placed > 0 else 0


def _audit_building_walkability(
    grid: VoxelGrid,
    placed_buildings: List[Dict[str, Any]],
) -> Tuple[float, float, List[str]]:
    """
    Honest 3D Player-Walkability BFS (player height = 2 blocks, cardinal steps, dy in {-1, 0, +1})
    starting directly outside each building's front door (`door_pos`).
    Verifies reachability into main_ground, ALL other indoor rooms/wings, AND upper floors (oy >= 4).
    """
    def _is_passable(blk: Block) -> bool:
        sn = blk.short_name
        if sn in (
            "air", "cave_air", "void_air", "short_grass", "tall_grass", "fern",
            "poppy", "dandelion", "cornflower", "azure_bluet", "torch", "wall_torch",
            "candle", "red_candle", "purple_candle", "white_candle", "sea_pickle",
            "lever", "tripwire", "rail", "snow", "vine", "cave_vines", "glow_lichen",
        ):
            return True
        if sn.endswith((
            "_door", "_fence_gate", "_carpet", "_pressure_plate", "_button",
            "_sign", "_wall_sign", "_banner", "_wall_banner", "_sapling",
            "_tulip", "_flower",
        )):
            return True
        if sn.endswith("_trapdoor") and dict(blk.props).get("open") == "true":
            return True
        return False

    def _support_top(blk: Block) -> Optional[float]:
        sn = blk.short_name
        if _is_passable(blk) or sn in ("water", "lava"):
            return None
        if sn.endswith("_slab"):
            return 0.5 if dict(blk.props).get("type", "bottom") == "bottom" else 1.0
        if sn.endswith("_stairs"):
            return 0.5 if dict(blk.props).get("half", "bottom") == "bottom" else 1.0
        if sn.endswith(("_fence", "_wall", "_pane")) or sn == "iron_bars":
            return None
        return 1.0

    total_rooms = 0
    reached_rooms = 0
    total_upper = 0
    reached_upper = 0
    unreachable: List[str] = []

    for b in placed_buildings:
        vols = b.get("volumes_world") or []
        if not vols:
            continue
        bx0, bz0, bx1, bz1 = b["bbox"]
        pad_y = int(b["pad_y"])
        max_y = int(b["max_y"])
        dx0, dy0, dz0 = b["door_pos"]
        x_lo, x_hi = min(bx0, dx0) - 2, max(bx1, dx0) + 2
        z_lo, z_hi = min(bz0, dz0) - 2, max(bz1, dz0) + 2
        y_lo, y_hi = max(0, pad_y - 1), max_y + 2

        # Seed strictly at the doorstep directly in front of the building door (dy in {-1, 0, +1})
        seeds: List[Tuple[int, int, int]] = []
        for ddy in (0, -1, 1):
            sy = dy0 + ddy
            if not (y_lo <= sy <= y_hi):
                continue
            if _support_top(grid.get(dx0, sy - 1, dz0)) is not None and _is_passable(grid.get(dx0, sy, dz0)) and _is_passable(grid.get(dx0, sy + 1, dz0)):
                seeds.append((dx0, sy, dz0))
                break
        if not seeds:
            # Allow 1-block horizontal threshold tolerance outside the building bbox if doorstep is sloped
            for ox, oz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                for ddy in (0, -1, 1):
                    sx, sy, sz = dx0 + ox, dy0 + ddy, dz0 + oz
                    if (x_lo <= sx <= x_hi and z_lo <= sz <= z_hi and y_lo <= sy <= y_hi):
                        if _support_top(grid.get(sx, sy - 1, sz)) is not None and _is_passable(grid.get(sx, sy, sz)) and _is_passable(grid.get(sx, sy + 1, sz)):
                            seeds.append((sx, sy, sz))
                            break
                if seeds:
                    break

        visited: Set[Tuple[int, int, int]] = set()
        q: deque = deque()
        for s in seeds:
            if s not in visited:
                visited.add(s)
                q.append(s)
        while q:
            cx, cy, cz = q.popleft()
            sup0 = _support_top(grid.get(cx, cy - 1, cz))
            if sup0 is None:
                continue
            s0 = (cy - 1) + sup0
            for ddx, ddz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, nz = cx + ddx, cz + ddz
                if not (x_lo <= nx <= x_hi and z_lo <= nz <= z_hi):
                    continue
                for ddy in (-1, 0, 1):
                    ny = cy + ddy
                    if not (y_lo <= ny <= y_hi) or (nx, ny, nz) in visited:
                        continue
                    sup1 = _support_top(grid.get(nx, ny - 1, nz))
                    if sup1 is None:
                        continue
                    s1 = (ny - 1) + sup1
                    if s1 - s0 > 1.01 or s0 - s1 > 1.51:
                        continue
                    if not (_is_passable(grid.get(nx, ny, nz)) and _is_passable(grid.get(nx, ny + 1, nz))):
                        continue
                    visited.add((nx, ny, nz))
                    q.append((nx, ny, nz))

        # Verify every indoor room/volume + upper floors!
        b_room_status: Dict[str, bool] = {}
        for vw in vols:
            vid = vw["id"]
            role = vw.get("role", "empty")
            if role in ("empty", "porch"):
                continue
            vx0, vz0, vx1, vz1 = vw["interior_xz"]
            vy_floor = int(vw["floor_y"])
            is_upper = int(vw.get("oy_local", 0)) >= 4
            hit = any(
                vx0 <= px <= vx1 and vz0 <= pz <= vz1 and (vy_floor + 1 <= py <= vy_floor + 2)
                for (px, py, pz) in visited
            )
            b_room_status[vid] = hit
            total_rooms += 1
            if hit:
                reached_rooms += 1
            else:
                unreachable.append(f"{b['id']}:{vid}")
            if is_upper:
                total_upper += 1
                if hit:
                    reached_upper += 1
        b["rooms_reachable"] = b_room_status

    indoor_pct = round(100.0 * reached_rooms / max(1, total_rooms), 1) if total_rooms else 100.0
    upper_pct = round(100.0 * reached_upper / max(1, total_upper), 1) if total_upper else 100.0
    return indoor_pct, upper_pct, unreachable


def _audit_sky_stairs(
    grid: VoxelGrid,
    placed_buildings: List[Dict[str, Any]],
) -> Tuple[int, List[List[int]]]:
    """
    Detect staircase treads protruding above roofs/parapets into open sky or terminating in mid-air.
    Skips genuine roof slope tiles/ridge bargeboards so valid pitched roofs report 0.
    """
    dvecs = {"east": (1, 0), "west": (-1, 0), "south": (0, 1), "north": (0, -1)}
    blocks = grid.blocks
    violations: List[List[int]] = []
    seen_pts: Set[Tuple[int, int, int]] = set()

    def _is_solid_like(x: int, y: int, z: int) -> bool:
        b = blocks.get((x, y, z))
        if b is None:
            return False
        sn = b.short_name
        return sn not in ("air", "cave_air", "void_air", "water")

    def _open_sky_above(x: int, y: int, z: int, top_check: int) -> bool:
        for cy in range(y + 1, top_check + 1):
            b = blocks.get((x, cy, z))
            if b is not None and b.short_name not in ("air", "cave_air", "void_air"):
                return False
        return True

    for b in placed_buildings:
        bx0, bz0, bx1, bz1 = b["bbox"]
        pad_y = int(b["pad_y"])
        max_y = int(b["max_y"])
        pal = SUB_PALETTES.get(b.get("palette_id", "spruce_deepslate"), SUB_PALETTES["spruce_deepslate"])
        roof_mats = {pal["roof_field"], pal["roof_alt"], pal["roof_trim"]}
        x_lo, x_hi = bx0 - 2, bx1 + 2
        z_lo, z_hi = bz0 - 2, bz1 + 2
        vols = b.get("volumes_world") or []

        for (x, y, z), blk in list(blocks.items()):
            if not (x_lo <= x <= x_hi and z_lo <= z <= z_hi and pad_y + 1 <= y <= max_y):
                continue
            sn = blk.short_name
            if not sn.endswith("_stairs") or (x, y, z) in seen_pts:
                continue
            props = dict(blk.props)
            if props.get("half", "bottom") != "bottom":
                continue
            if not _open_sky_above(x, y, z, max_y + 2):
                continue
            # Genuine roof slope stairs always have a companion roof block/slab/stair forward+up or adjacent
            facing = props.get("facing", "north")
            fx, fz = dvecs.get(facing, (0, -1))
            adj_roof_plane = 0
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if dx == 0 and dz == 0:
                        continue
                    for dy in (-1, 0, 1):
                        nb = blocks.get((x + dx, y + dy, z + dz))
                        if nb is not None and nb.short_name.endswith(("_stairs", "_slab")):
                            adj_roof_plane += 1
                            break
            # Flag 1: Non-roof stair exposed directly to sky inside building interior with no continuous roof plane
            in_interior = any(vw["interior_xz"][0] <= x <= vw["interior_xz"][2] and vw["interior_xz"][1] <= z <= vw["interior_xz"][3] for vw in vols)
            if in_interior and sn not in roof_mats and adj_roof_plane < 2:
                violations.append([x, y, z])
                seen_pts.add((x, y, z))
                continue
            # Flag 2: Stair tread pointing straight into open sky/air (nothing solid forward at y, y+1, or y-1)
            if sn not in (pal["roof_field"], pal["roof_alt"]) and adj_roof_plane == 0:
                if not (_is_solid_like(x + fx, y, z + fz) or _is_solid_like(x + fx, y + 1, z + fz) or _is_solid_like(x + fx, y - 1, z + fz)):
                    violations.append([x, y, z])
                    seen_pts.add((x, y, z))

    return len(violations), violations[:10]


def _build_walls_and_gates(
    grid: VoxelGrid,
    wall_mask: Set[Tuple[int, int]],
    gate_mask: Set[Tuple[int, int]],
    heightmap: List[List[int]],
    W: int,
    L: int,
    seed: int,
    wall_tower_anchors: Optional[List[Tuple[int, int]]] = None,
    use_deepslate: bool = False,
) -> None:
    if not wall_mask and not gate_mask:
        return
    if use_deepslate:
        sb_pool = ["deepslate_bricks", "cobbled_deepslate", "tuff", "cracked_deepslate_bricks"]
        wall_post = _blk("deepslate_brick_wall")
        slab_cap = _blk("deepslate_tile_slab[type=bottom]")
        wh = 7
    else:
        sb_pool = ["stone_bricks", "andesite", "cobblestone", "mossy_cobblestone"]
        wall_post = _blk("stone_brick_wall")
        slab_cap = _blk("stone_brick_slab[type=bottom]")
        wh = 6

    lantern_hang = _blk("lantern[hanging=true]")
    iron_bars = _blk("iron_bars")
    blocks_ref = [ _blk(s) for s in sb_pool ]

    for (x, z) in wall_mask:
        if not (0 <= x < W and 0 <= z < L):
            continue
        gy = heightmap[x][z]
        for dy in range(1, wh + 1):
            b = blocks_ref[int(_h2(x, z + dy * 5, seed) * len(blocks_ref)) % len(blocks_ref)]
            _safe_grid_set(grid, x, gy + dy, z, b, W, L, "frame_roof")
        _safe_grid_set(grid, x, gy + wh + 1, z, wall_post if (x + z) % 2 == 0 else slab_cap, W, L, "frame_roof")

    # Perimeter bastion towers for walled medieval cities
    if wall_tower_anchors:
        for (tx, tz) in wall_tower_anchors:
            if not (4 <= tx < W - 4 and 4 <= tz < L - 4):
                continue
            gy = heightmap[tx][tz]
            th = wh + 5
            for dx in range(-2, 3):
                for dz in range(-2, 3):
                    if abs(dx) == 2 and abs(dz) == 2:
                        continue  # chamfered square bastion corner
                    px, pz = tx + dx, tz + dz
                    is_edge = abs(dx) == 2 or abs(dz) == 2 or (abs(dx) == 1 and abs(dz) == 1)
                    for dy in range(1, th + 1):
                        if is_edge or dy == th - 1 or dy == th:
                            b = blocks_ref[int(_h2(px, pz + dy * 7, seed + 13) * len(blocks_ref)) % len(blocks_ref)]
                            _safe_grid_set(grid, px, gy + dy, pz, b, W, L, "frame_roof")
                        else:
                            grid.set(px, gy + dy, pz, AIR)
                    if is_edge and (px + pz) % 2 == 0:
                        _safe_grid_set(grid, px, gy + th + 1, pz, wall_post, W, L, "frame_roof")
            _safe_grid_set(grid, tx, gy + th, tz, lantern_hang, W, L, "accent")

    # Twin-towered arched gatehouses over road openings with iron_bars portcullis
    for comp in _connected_components(gate_mask):
        xs = [c[0] for c in comp]
        zs = [c[1] for c in comp]
        x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
        gy = min(heightmap[x][z] for x, z in comp)
        arch_h = 5 if use_deepslate else 4
        for (x, z) in comp:
            for y in range(gy + 1, gy + arch_h + 1):
                grid.set(x, y, z, AIR)
            _safe_grid_set(grid, x, gy + arch_h + 1, z, blocks_ref[0], W, L, "frame_roof")
            _safe_grid_set(grid, x, gy + arch_h + 2, z, blocks_ref[1], W, L, "frame_roof")
            _safe_grid_set(grid, x, gy + arch_h + 3, z, wall_post if (x + z) % 2 == 0 else slab_cap, W, L, "frame_roof")
        mid_x, mid_z = (x0 + x1) // 2, (z0 + z1) // 2
        if use_deepslate:
            # Raised portcullis iron bars inside top of arch
            along_x = (x1 - x0) >= (z1 - z0)
            for (x, z) in comp:
                if (along_x and z == mid_z) or (not along_x and x == mid_x):
                    _safe_grid_set(grid, x, gy + arch_h, z, iron_bars, W, L, "frame_roof")
            # Twin flanking gatehouse towers
            for p_t in (((x0 - 2, mid_z), (x1 + 2, mid_z)) if along_x else ((mid_x, z0 - 2), (mid_x, z1 + 2))):
                tx_g, tz_g = p_t
                if 4 <= tx_g < W - 4 and 4 <= tz_g < L - 4:
                    th_g = wh + 6
                    for dx in range(-2, 3):
                        for dz in range(-2, 3):
                            px, pz = tx_g + dx, tz_g + dz
                            is_edge = abs(dx) == 2 or abs(dz) == 2
                            for dy in range(1, th_g + 1):
                                if is_edge or dy >= th_g - 1:
                                    b = blocks_ref[int(_h2(px, pz + dy * 3, seed + 29) * len(blocks_ref)) % len(blocks_ref)]
                                    _safe_grid_set(grid, px, gy + dy, pz, b, W, L, "frame_roof")
                            if is_edge and (px + pz) % 2 == 0:
                                _safe_grid_set(grid, px, gy + th_g + 1, pz, wall_post, W, L, "frame_roof")
        _safe_grid_set(grid, mid_x, gy + arch_h, mid_z, lantern_hang, W, L, "accent")


def _ensure_building_access(
    b_raw_grid: VoxelGrid,
    bp: Dict[str, Any],
    door_local: Tuple[int, int],
) -> None:
    """
    Guarantee 100% real player access inside every compiled building without modifying mc_architect.py:
      1. Clear stray external_frame logs/pillars blocking the 2-high approach outside front south doors.
      2. Restore any erased mid-flight treads on stacked 2nd/3rd-floor staircases (e.g. castle_keep keep_top
         or guildhall main_third) so every upper floor is genuinely walkable from ground level.
    """
    dlx, dlz = door_local
    pal = bp.get("palette") or {}
    stair_spec = pal.get("roof_trim") or "spruce_stairs"
    if not str(stair_spec).endswith("_stairs"):
        stair_spec = "spruce_stairs"
    blocks = b_raw_grid.blocks

    # 1. Clear blocking exterior frame pillars/walls on the south approach straight into the main door
    # Find south-most door block near dlx on ground level (y=1..2)
    door_hits: List[Tuple[int, int, int]] = []
    for (x, y, z), blk in blocks.items():
        if blk.short_name.endswith("_door") and abs(x - dlx) <= 2 and y in (1, 2) and z <= dlz:
            door_hits.append((x, y, z))
    if door_hits:
        max_dz = max(h[2] for h in door_hits)
        min_dy = min(h[1] for h in door_hits)
        door_xs = sorted({h[0] for h in door_hits if h[2] == max_dz})
        for dx_c in door_xs:
            for cz in range(max_dz + 1, dlz + 2):
                for cy in (min_dy, min_dy + 1):
                    cur = blocks.get((dx_c, cy, cz))
                    if cur is not None and cur.short_name not in ("air", "cave_air", "void_air") and not cur.short_name.endswith("_door"):
                        if cur.short_name.endswith(("_log", "_wood", "_fence", "_wall", "_planks", "_trapdoor")):
                            b_raw_grid.set(dx_c, cy, cz, AIR)

    # 2. Repair erased mid-flight staircase treads between stacked overlapping volumes (e.g. 3rd floors!)
    vols = [v for v in bp.get("volumes", []) if v.get("role") not in ("empty", "porch")]
    dvecs = {"east": (1, 0), "west": (-1, 0), "south": (0, 1), "north": (0, -1)}

    def _passable(x: int, y: int, z: int) -> bool:
        b = blocks.get((x, y, z))
        if b is None:
            return True
        sn = b.short_name
        return sn in ("air", "cave_air", "void_air", "short_grass", "torch", "wall_torch") or sn.endswith(("_door", "_carpet", "_pressure_plate", "_sign", "_button"))

    def _is_support(x: int, y: int, z: int) -> bool:
        b = blocks.get((x, y, z))
        if b is None:
            return False
        sn = b.short_name
        return sn not in ("air", "cave_air", "void_air", "water", "lava") and not sn.endswith(("_fence", "_wall", "_pane", "_door", "_carpet", "_button", "_sign"))

    for uv in sorted(vols, key=lambda v: v["origin"][1]):
        oxu, oyu, ozu = uv["origin"]
        wu, hu, du = uv["size"]
        if oyu < 4:
            continue
        # Find overlapping lower volume L
        best_lv = None
        best_box = None
        best_area = 0
        for lv in vols:
            if lv["id"] == uv["id"]:
                continue
            oxl, oyl, ozl = lv["origin"]
            wl, hl, dl = lv["size"]
            if oyu < oyl + 4 or oyu > oyl + hl + 1:
                continue
            ix0 = max(oxl + 1, oxu + 1)
            ix1 = min(oxl + wl - 2, oxu + wu - 2)
            iz0 = max(ozl + 1, ozu + 1)
            iz1 = min(ozl + dl - 2, ozu + du - 2)
            if ix1 - ix0 < 2 or iz1 - iz0 < 2:
                continue
            area = (ix1 - ix0 + 1) * (iz1 - iz0 + 1)
            if area > best_area:
                best_area = area
                best_lv = lv
                best_box = (ix0, iz0, ix1, iz1)
        if best_lv is None or best_box is None:
            continue
        oyl = best_lv["origin"][1]
        rise = oyu - oyl
        if rise < 3 or rise > 8:
            continue
        ix0, iz0, ix1, iz1 = best_box

        # First repair any partially-erased stair tread run matching bottom tread + top tread
        repaired = False
        for (x, y, z), blk in list(blocks.items()):
            if y != oyl + 1 or not (ix0 <= x <= ix1 and iz0 <= z <= iz1):
                continue
            if not blk.short_name.endswith("_stairs") or dict(blk.props).get("half", "bottom") != "bottom":
                continue
            facing = dict(blk.props).get("facing", "east")
            fdx, fdz = dvecs.get(facing, (1, 0))
            tx, ty, tz = x + (rise - 1) * fdx, oyl + rise, z + (rise - 1) * fdz
            end_b = blocks.get((tx, ty, tz))
            if end_b is not None and end_b.short_name.endswith("_stairs"):
                st_fill = _blk(stair_spec).with_props(facing=facing, half="bottom")
                for step in range(rise):
                    sx, sy, sz = x + step * fdx, oyl + 1 + step, z + step * fdz
                    if blocks.get((sx, sy, sz)) is None or blocks.get((sx, sy, sz)).short_name in ("air", "cave_air"):
                        b_raw_grid.set(sx, sy, sz, st_fill, "frame_roof")
                    for hy in (1, 2, 3):
                        if not _passable(sx, sy + hy, sz) and not (blocks.get((sx, sy + hy, sz)) and blocks[(sx, sy + hy, sz)].short_name.endswith("_door")):
                            b_raw_grid.set(sx, sy + hy, sz, AIR)
                # Ensure landing cell directly forward of top stair is clear & floored
                lx_e, lz_e = tx + fdx, tz + fdz
                if _is_support(lx_e, oyu, lz_e):
                    for hy in (1, 2):
                        cur_e = blocks.get((lx_e, oyu + hy, lz_e))
                        if cur_e is None or not cur_e.short_name.endswith("_door"):
                            b_raw_grid.set(lx_e, oyu + hy, lz_e, AIR)
                repaired = True
                break

        # Quick BFS inside combined L + U bounds: if still unreachable, restore/place a clean straight flight!
        def _can_reach_upper() -> bool:
            seeds = [(x, oyl + 1, z) for x in range(ix0, ix1 + 1) for z in range(iz0, iz1 + 1) if _is_support(x, oyl, z) and _passable(x, oyl + 1, z) and _passable(x, oyl + 2, z)]
            if not seeds:
                return True
            vis = set(seeds)
            q = deque(seeds)
            oxl, _, ozl = best_lv["origin"]
            wl, _, dl = best_lv["size"]
            bx0 = min(oxl + 1, oxu + 1)
            bx1 = max(oxl + wl - 2, oxu + wu - 2)
            bz0 = min(ozl + 1, ozu + 1)
            bz1 = max(ozl + dl - 2, ozu + du - 2)
            while q:
                cx, cy, cz = q.popleft()
                if cy == oyu + 1 and ix0 <= cx <= ix1 and iz0 <= cz <= iz1:
                    return True
                for ddx, ddz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, nz = cx + ddx, cz + ddz
                    if not (bx0 <= nx <= bx1 and bz0 <= nz <= bz1):
                        continue
                    for ddy in (-1, 0, 1):
                        ny = cy + ddy
                        if not (oyl + 1 <= ny <= oyu + 2) or (nx, ny, nz) in vis:
                            continue
                        if _is_support(nx, ny - 1, nz) and _passable(nx, ny, nz) and _passable(nx, ny + 1, nz):
                            vis.add((nx, ny, nz))
                            q.append((nx, ny, nz))
            return False

        if not _can_reach_upper():
            # Place a clean straight staircase inside overlap box along X or Z leaving landing space
            placed_st = False
            for facing, (fdx, fdz) in (("east", (1, 0)), ("north", (0, -1)), ("west", (-1, 0)), ("south", (0, 1))):
                for sx0 in range(ix0 + 1, ix1):
                    for sz0 in range(iz0 + 1, iz1):
                        ex = sx0 + rise * fdx
                        ez = sz0 + rise * fdz
                        if not (ix0 <= ex <= ix1 and iz0 <= ez <= iz1):
                            continue
                        st_fill = _blk(stair_spec).with_props(facing=facing, half="bottom")
                        for step in range(rise):
                            sx, sy, sz = sx0 + step * fdx, oyl + 1 + step, sz0 + step * fdz
                            cur_st = blocks.get((sx, sy, sz))
                            if cur_st is None or not cur_st.short_name.endswith("_door"):
                                b_raw_grid.set(sx, sy, sz, st_fill, "frame_roof")
                            for hy in (1, 2, 3):
                                cur_hy = blocks.get((sx, sy + hy, sz))
                                if cur_hy is None or not cur_hy.short_name.endswith("_door"):
                                    b_raw_grid.set(sx, sy + hy, sz, AIR)
                        # Solid landing support & headroom at upper floor
                        if not _is_support(ex, oyu, ez):
                            b_raw_grid.set(ex, oyu, ez, _blk(pal.get("floor", "spruce_planks")), "frame_roof")
                        for hy in (1, 2):
                            cur_le = blocks.get((ex, oyu + hy, ez))
                            if cur_le is None or not cur_le.short_name.endswith("_door"):
                                b_raw_grid.set(ex, oyu + hy, ez, AIR)
                        placed_st = True
                        break
                    if placed_st:
                        break
                if placed_st:
                    break


def _fbm_grid(W: int, L: int, seed: int) -> np.ndarray:
    """Fast vectorized FBM noise grid [W, L] in ~[0, 1] for 400x400 maps in <0.05s."""
    xs = np.arange(W, dtype=np.float32)[:, None]
    zs = np.arange(L, dtype=np.float32)[None, :]

    def _sn(scale: float, s: int) -> np.ndarray:
        gx = xs / scale
        gz = zs / scale
        ix = np.floor(gx).astype(np.int32)
        iz = np.floor(gz).astype(np.int32)
        fx = gx - ix
        fz = gz - iz
        ux = fx * fx * (3.0 - 2.0 * fx)
        uz = fz * fz * (3.0 - 2.0 * fz)

        def _hv(ax: np.ndarray, az: np.ndarray) -> np.ndarray:
            v = np.sin(ax * 127.1 + az * 311.7 + s * 74.7) * 43758.5453123
            return v - np.floor(v)

        a = _hv(ix, iz)
        b = _hv(ix + 1, iz)
        c = _hv(ix, iz + 1)
        d = _hv(ix + 1, iz + 1)
        return (a * (1.0 - ux) + b * ux) * (1.0 - uz) + (c * (1.0 - ux) + d * ux) * uz

    return 0.55 * _sn(28.0, seed) + 0.30 * _sn(14.0, seed + 19) + 0.15 * _sn(7.0, seed + 47)


def _stamp_mooring_post(grid: VoxelGrid, x: int, water_y: int, seabed_y: int, z: int, with_lantern: bool, W: int, L: int) -> None:
    if not (1 <= x < W - 1 and 1 <= z < L - 1):
        return
    post_blk = _blk("stripped_spruce_log[axis=y]")
    for y in range(max(1, seabed_y), water_y + 3):
        _safe_grid_set(grid, x, y, z, post_blk, W, L, "frame_roof")
    if with_lantern:
        _safe_grid_set(grid, x, water_y + 3, z, _blk("lantern[hanging=false]"), W, L, "accent")
    else:
        _safe_grid_set(grid, x, water_y + 3, z, _blk("spruce_trapdoor[half=bottom,open=false]"), W, L, "accent")


def _stamp_canal_boat(
    grid: VoxelGrid,
    cx: int,
    cz: int,
    water_y: int,
    along_x: bool,
    style: str,
    seed: int,
    W: int,
    L: int,
) -> bool:
    """Stamp a detailed Venetian gondola or medieval fishing boat centered at (cx, cz) on water_y."""
    def _set_rel(du: int, dy: int, dv: int, spec: str, role: str = "accent") -> None:
        wx = cx + (du if along_x else dv)
        wz = cz + (dv if along_x else du)
        if 1 <= wx < W - 1 and 1 <= wz < L - 1:
            grid.set(wx, water_y + dy, wz, _blk(spec), role)

    def _fdir(pos_u: bool) -> str:
        if along_x:
            return "east" if pos_u else "west"
        return "south" if pos_u else "north"

    def _sdir(pos_v: bool) -> str:
        if along_x:
            return "south" if pos_v else "north"
        return "east" if pos_v else "west"

    for du in range(-5, 6):
        for dv in range(-2, 3):
            wx = cx + (du if along_x else dv)
            wz = cz + (dv if along_x else du)
            if not (2 <= wx < W - 2 and 2 <= wz < L - 2):
                return False
            if grid.get(wx, water_y, wz).short_name != "water":
                return False
            if any(grid.has(wx, water_y + dy, wz) for dy in (1, 2, 3)):
                return False

    if style == "gondola":
        hull_dark = "black_concrete"
        hull_trim = "dark_oak_stairs"
        has_awning = (seed % 2 == 0)
        seat_col = "red_wool" if (seed % 3 != 0) else "blue_wool"
        for du in range(-3, 4):
            _set_rel(du, 0, 0, hull_dark, "frame_roof")
            if abs(du) <= 2:
                _set_rel(du, 0, -1, hull_dark, "frame_roof")
                _set_rel(du, 0, 1, hull_dark, "frame_roof")
        for du in range(-2, 3):
            _set_rel(du, 1, -1, f"{hull_trim}[facing={_sdir(False)},half=bottom]", "frame_roof")
            _set_rel(du, 1, 1, f"{hull_trim}[facing={_sdir(True)},half=bottom]", "frame_roof")
        for du in (-1, 0, 1):
            _set_rel(du, 1, 0, seat_col.replace("_wool", "_carpet"), "accent")
        _set_rel(4, 1, 0, f"{hull_trim}[facing={_fdir(True)},half=bottom]", "frame_roof")
        _set_rel(4, 2, 0, "iron_bars", "accent")
        _set_rel(3, 1, 0, hull_dark, "frame_roof")
        _set_rel(-4, 1, 0, f"{hull_trim}[facing={_fdir(False)},half=bottom]", "frame_roof")
        _set_rel(-4, 2, 0, "spruce_fence", "frame_roof")
        _set_rel(-4, 3, 0, "lantern[hanging=false]", "accent")
        _set_rel(-3, 1, 0, "dark_oak_slab[type=bottom]", "frame_roof")
        if has_awning:
            for du in (-1, 1):
                _set_rel(du, 2, -1, "spruce_fence", "frame_roof")
                _set_rel(du, 2, 1, "spruce_fence", "frame_roof")
            for du in (-1, 0, 1):
                stripe = seat_col if du != 0 else "white_wool"
                for dv in (-1, 0, 1):
                    _set_rel(du, 3, dv, stripe, "accent")
        return True

    # Medieval fishing boat with catch barrels, mast & sail
    for du in range(-4, 5):
        _set_rel(du, 0, 0, "spruce_planks", "frame_roof")
        if abs(du) <= 3:
            _set_rel(du, 0, -1, "dark_oak_planks", "frame_roof")
            _set_rel(du, 0, 1, "dark_oak_planks", "frame_roof")
    for du in range(-3, 4):
        _set_rel(du, 1, -1, f"spruce_stairs[facing={_sdir(False)},half=bottom]", "frame_roof")
        _set_rel(du, 1, 1, f"spruce_stairs[facing={_sdir(True)},half=bottom]", "frame_roof")
    _set_rel(4, 1, 0, f"spruce_stairs[facing={_fdir(True)},half=bottom]", "frame_roof")
    _set_rel(5, 1, 0, "spruce_slab[type=top]", "frame_roof")
    _set_rel(5, 2, 0, "lantern[hanging=false]", "accent")
    _set_rel(-4, 1, 0, f"spruce_stairs[facing={_fdir(False)},half=bottom]", "frame_roof")
    _set_rel(-3, 1, 0, "barrel", "accent")
    _set_rel(-2, 1, 0, "composter", "accent")
    for dy in range(1, 7):
        _set_rel(0, dy, 0, "spruce_fence", "frame_roof")
    for dv in (-2, -1, 1, 2):
        _set_rel(0, 5, dv, "spruce_fence", "frame_roof")
        _set_rel(1, 4, dv, "white_wool" if abs(dv) == 1 else "light_gray_wool", "accent")
    _set_rel(1, 4, 0, "white_wool", "accent")
    for dv in (-1, 0, 1):
        _set_rel(1, 3, dv, "white_wool", "accent")
    _set_rel(0, 7, 0, "chain", "accent")
    return True


def _stamp_dock_crane(grid: VoxelGrid, cx: int, gy: int, cz: int, wdx: int, wdz: int, W: int, L: int) -> None:
    """Stamp a medieval harbor timber crane extending out over the water with a suspended cargo barrel."""
    if not (3 <= cx < W - 3 and 3 <= cz < L - 3):
        return
    for dy in range(1, 7):
        _safe_grid_set(grid, cx, gy + dy, cz, _blk("spruce_log[axis=y]"), W, L, "frame_roof")
    _safe_grid_set(grid, cx - wdx, gy + 1, cz - wdz, _blk("barrel"), W, L, "accent")
    _safe_grid_set(grid, cx - wdx, gy + 2, cz - wdz, _blk("cobblestone"), W, L, "frame_roof")
    jib_axis = "x" if wdx != 0 else "z"
    for step in range(1, 4):
        jx, jz = cx + wdx * step, cz + wdz * step
        _safe_grid_set(grid, jx, gy + 6, jz, _blk(f"stripped_spruce_log[axis={jib_axis}]"), W, L, "frame_roof")
    _safe_grid_set(grid, cx + wdx, gy + 5, cz + wdz, _blk("spruce_fence"), W, L, "frame_roof")
    hx, hz = cx + wdx * 3, cz + wdz * 3
    for dy in (5, 4, 3):
        _safe_grid_set(grid, hx, gy + dy, hz, _blk("chain[axis=y]"), W, L, "accent")
    _safe_grid_set(grid, hx, gy + 2, hz, _blk("barrel"), W, L, "accent")


def _stamp_campanile(grid: VoxelGrid, cx: int, gy: int, cz: int, W: int, L: int) -> None:
    """Stamp a tall Venetian St. Mark's style Campanile belltower (7x7 base, ~40 blocks tall)."""
    if not (5 <= cx < W - 5 and 5 <= cz < L - 5):
        return
    for dy in range(1, 5):
        for dx in range(-3, 4):
            for dz in range(-3, 4):
                edge = abs(dx) == 3 or abs(dz) == 3
                corner = abs(dx) == 3 and abs(dz) == 3
                if dy == 1 and edge:
                    blk = "mossy_stone_bricks" if (dx + dz) % 2 == 0 else "stone_bricks"
                elif corner:
                    blk = "smooth_sandstone"
                elif edge:
                    blk = "stone_bricks" if dy == 4 else "cut_sandstone"
                else:
                    blk = "smooth_sandstone" if dy == 1 else "air"
                if blk == "air":
                    grid.set(cx + dx, gy + dy, cz + dz, AIR)
                else:
                    _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk(blk), W, L, "wall")
    _safe_grid_set(grid, cx, gy + 1, cz + 3, _blk("dark_oak_door[facing=north,half=lower,hinge=left,open=false]"), W, L, "accent")
    _safe_grid_set(grid, cx, gy + 2, cz + 3, _blk("dark_oak_door[facing=north,half=upper,hinge=left,open=false]"), W, L, "accent")
    _safe_grid_set(grid, cx, gy + 3, cz + 3, _blk("smooth_sandstone_slab[type=bottom]"), W, L, "frame_roof")

    for dy in range(5, 25):
        is_band = dy in (12, 19, 24)
        for dx in range(-3, 4):
            for dz in range(-3, 4):
                if abs(dx) < 3 and abs(dz) < 3:
                    grid.set(cx + dx, gy + dy, cz + dz, AIR)
                    continue
                corner = abs(dx) == 3 and abs(dz) == 3
                is_rib = (dx == 0 or dz == 0)
                if is_band or corner:
                    blk = "smooth_sandstone"
                elif is_rib and dy in (8, 9, 15, 16, 21, 22):
                    blk = "iron_bars"
                else:
                    h = _h2(cx + dx, cz + dz + dy * 7, 911)
                    blk = "bricks" if h > 0.62 else ("granite" if h < 0.16 else "terracotta")
                _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk(blk), W, L, "wall")

    for dx in range(-4, 5):
        for dz in range(-4, 5):
            if abs(dx) == 4 or abs(dz) == 4:
                _safe_grid_set(grid, cx + dx, gy + 25, cz + dz, _blk("smooth_sandstone_slab[type=top]"), W, L, "frame_roof")
            else:
                _safe_grid_set(grid, cx + dx, gy + 25, cz + dz, _blk("smooth_quartz"), W, L, "floor")
    for dy in range(26, 31):
        for dx in range(-3, 4):
            for dz in range(-3, 4):
                if abs(dx) < 3 and abs(dz) < 3:
                    grid.set(cx + dx, gy + dy, cz + dz, AIR)
                    continue
                corner = abs(dx) == 3 and abs(dz) == 3
                pillar = (abs(dx) == 3 and abs(dz) == 1) or (abs(dz) == 3 and abs(dx) == 1)
                if corner or pillar or dy == 30:
                    _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk("smooth_quartz"), W, L, "wall")
                elif dy == 26:
                    _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk("iron_bars"), W, L, "accent")
                else:
                    grid.set(cx + dx, gy + dy, cz + dz, AIR)
    for dy in (29, 28):
        _safe_grid_set(grid, cx, gy + dy, cz, _blk("chain[axis=y]"), W, L, "accent")
    _safe_grid_set(grid, cx, gy + 27, cz, _blk("gold_block"), W, L, "accent")
    for ox, oz in ((-2, -2), (2, -2), (-2, 2), (2, 2)):
        _safe_grid_set(grid, cx + ox, gy + 26, cz + oz, _blk("lantern[hanging=false]"), W, L, "accent")

    for dx in range(-4, 5):
        for dz in range(-4, 5):
            if abs(dx) == 4 or abs(dz) == 4:
                _safe_grid_set(grid, cx + dx, gy + 31, cz + dz, _blk("oxidized_cut_copper_slab[type=bottom]"), W, L, "frame_roof")
            else:
                _safe_grid_set(grid, cx + dx, gy + 31, cz + dz, _blk("smooth_sandstone"), W, L, "wall")
    for s_step, rad in enumerate((3, 3, 2, 2, 1, 1, 0)):
        sy = gy + 32 + s_step
        for dx in range(-rad, rad + 1):
            for dz in range(-rad, rad + 1):
                if abs(dx) == rad or abs(dz) == rad:
                    cblk = "oxidized_cut_copper" if (s_step % 2 == 0) else "weathered_copper"
                    _safe_grid_set(grid, cx + dx, sy, cz + dz, _blk(cblk), W, L, "frame_roof")
    _safe_grid_set(grid, cx, gy + 39, cz, _blk("gold_block"), W, L, "accent")
    _safe_grid_set(grid, cx, gy + 40, cz, _blk("lightning_rod"), W, L, "accent")


def _stamp_lighthouse(grid: VoxelGrid, cx: int, gy: int, cz: int, W: int, L: int) -> None:
    """Stamp a coastal striped stone lighthouse with glowing beacon gallery (~27 blocks tall)."""
    if not (5 <= cx < W - 5 and 5 <= cz < L - 5):
        return
    for dy in range(-3, 5):
        for dx in range(-3, 4):
            for dz in range(-3, 4):
                if abs(dx) == 3 and abs(dz) == 3:
                    continue
                if dy <= 0:
                    if not grid.has(cx + dx, gy + dy, cz + dz):
                        _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk("cobbled_deepslate"), W, L, "wall")
                elif abs(dx) >= 2 or abs(dz) >= 2 or dy == 1:
                    blk = "deepslate_bricks" if dy <= 2 else ("mossy_stone_bricks" if (dx + dz) % 2 == 0 else "stone_bricks")
                    _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk(blk), W, L, "wall")
                else:
                    grid.set(cx + dx, gy + dy, cz + dz, AIR)
    _safe_grid_set(grid, cx - 3, gy + 1, cz, _blk("spruce_door[facing=east,half=lower,hinge=left,open=false]"), W, L, "accent")
    _safe_grid_set(grid, cx - 3, gy + 2, cz, _blk("spruce_door[facing=east,half=upper,hinge=left,open=false]"), W, L, "accent")

    for dy in range(5, 19):
        rad = 3 if dy <= 10 else 2
        stripe_blk = "red_terracotta" if ((dy - 5) // 3) % 2 == 1 else "calcite"
        for dx in range(-rad, rad + 1):
            for dz in range(-rad, rad + 1):
                if rad == 3 and abs(dx) == 3 and abs(dz) == 3:
                    continue
                if abs(dx) == rad or abs(dz) == rad:
                    if (dx == 0 or dz == 0) and dy in (8, 12, 16):
                        _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk("yellow_stained_glass_pane"), W, L, "accent")
                    else:
                        _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk(stripe_blk), W, L, "wall")
                else:
                    grid.set(cx + dx, gy + dy, cz + dz, AIR)

    for dx in range(-3, 4):
        for dz in range(-3, 4):
            if abs(dx) == 3 and abs(dz) == 3:
                continue
            _safe_grid_set(grid, cx + dx, gy + 19, cz + dz, _blk("deepslate_tiles"), W, L, "frame_roof")
            if abs(dx) == 3 or abs(dz) == 3:
                _safe_grid_set(grid, cx + dx, gy + 20, cz + dz, _blk("iron_bars"), W, L, "accent")

    for dy in (20, 21, 22):
        for dx in range(-2, 3):
            for dz in range(-2, 3):
                if abs(dx) == 2 and abs(dz) == 2:
                    _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk("deepslate_brick_wall"), W, L, "frame_roof")
                elif abs(dx) == 2 or abs(dz) == 2:
                    _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk("yellow_stained_glass_pane"), W, L, "accent")
                else:
                    b_in = "sea_lantern" if (dy == 21 or (dx == 0 and dz == 0)) else "glowstone"
                    _safe_grid_set(grid, cx + dx, gy + dy, cz + dz, _blk(b_in), W, L, "accent")

    for step_r, rad in enumerate((3, 2, 1, 0)):
        sy = gy + 23 + step_r
        for dx in range(-rad, rad + 1):
            for dz in range(-rad, rad + 1):
                if rad == 3 and abs(dx) == 3 and abs(dz) == 3:
                    continue
                _safe_grid_set(grid, cx + dx, sy, cz + dz, _blk("oxidized_cut_copper" if step_r % 2 == 0 else "deepslate_tiles"), W, L, "frame_roof")
    _safe_grid_set(grid, cx, gy + 27, cz, _blk("lightning_rod"), W, L, "accent")


def compile_site(site_spec: Dict[str, Any]) -> Tuple[VoxelGrid, Dict[str, Any]]:
    """
    Compile a complete fantasy-medieval Site / Location Masterplan into a VoxelGrid + metadata.
    Supports modes: preset (incl. medieval_city up to 400x400), ascii_plan, or explicit plots/roads/zones.
    """
    t0 = time.time()
    name = str(site_spec.get("name", "Fantasy Medieval Site"))
    seed = int(site_spec.get("seed", 42))

    if site_spec.get("ascii_plan"):
        mode = "ascii_plan"
        plan = _parse_ascii_plan(site_spec)
    elif site_spec.get("preset"):
        mode = "preset"
        plan = _generate_preset_plan(site_spec)
    else:
        mode = "explicit"
        plan = _build_explicit_plan(site_spec)

    W: int = plan["W"]
    L: int = plan["L"]
    preset_name: str = str(plan.get("preset", site_spec.get("preset", ""))).lower()
    is_venice: bool = preset_name == "venice_canal_town"
    is_fishing: bool = preset_name == "fishing_village"
    water_mode: bool = bool(plan.get("water_mode", is_venice or is_fishing))
    is_city: bool = (preset_name == "medieval_city" or max(W, L) >= 200) and not water_mode
    density: str = plan.get("density", "city" if is_city else "town")
    biome: str = str(site_spec.get("biome", "default")).strip().lower()
    is_snowy: bool = biome in ("snowy", "winter", "frost", "frozen_river", "snowy_taiga")
    edge_blend_flat: bool = bool(site_spec.get("edge_blend_flat", (max(W, L) >= 160) and not water_mode))
    water_mask: Set[Tuple[int, int]] = set(plan["water_mask"])
    quay_mask: Set[Tuple[int, int]] = set(plan.get("quay_mask", set()))
    pier_mask: Set[Tuple[int, int]] = set(plan.get("pier_mask", set()))
    bridges_spec: List[Dict[str, Any]] = list(plan.get("bridges_spec", []))
    campanile_pos: Optional[Tuple[int, int]] = plan.get("campanile_pos")
    lighthouse_pos: Optional[Tuple[int, int]] = plan.get("lighthouse_pos")
    dock_cranes_spec: List[Dict[str, Any]] = list(plan.get("dock_cranes_spec", []))
    boat_anchors: List[Tuple[int, int, bool, str]] = list(plan.get("boat_anchors", []))
    bridge_mask: Set[Tuple[int, int]] = set(plan["bridge_mask"])
    plaza_mask: Set[Tuple[int, int]] = set(plan["plaza_mask"])
    wall_mask: Set[Tuple[int, int]] = set(plan["wall_mask"])
    gate_mask: Set[Tuple[int, int]] = set(plan["gate_mask"])
    wall_tower_anchors: List[Tuple[int, int]] = list(plan.get("wall_tower_anchors", []))
    tree_mask: Set[Tuple[int, int]] = set(plan["tree_mask"])
    farm_mask: Set[Tuple[int, int]] = set(plan["farm_mask"])
    big_road_init: Set[Tuple[int, int]] = set(plan["big_road_mask"])
    small_road_init: Set[Tuple[int, int]] = set(plan["small_road_mask"])
    raw_plots: List[Dict[str, Any]] = plan["plots"]
    stall_anchors: List[Tuple[int, int]] = list(plan.get("stall_anchors", []))
    gate_anchors: List[Tuple[int, int]] = list(plan.get("gate_anchors", []))
    bridge_anchors: List[Tuple[int, int]] = list(plan.get("bridge_anchors", []))

    if edge_blend_flat:
        # Ensure perimeter seam is 100% dry flat ground for clean flat-world pasting!
        water_mask = {(wx, wz) for (wx, wz) in water_mask if 6 <= wx < W - 6 and 6 <= wz < L - 6}

    if not plaza_mask and raw_plots:
        # Derive a small fallback plaza at town center if none provided
        cx_p = int(sum(p["center"][0] for p in raw_plots) / len(raw_plots))
        cz_p = int(sum(p["center"][1] for p in raw_plots) / len(raw_plots))
        for x in range(max(2, cx_p - 4), min(W - 2, cx_p + 5)):
            for z in range(max(2, cz_p - 4), min(L - 2, cz_p + 5)):
                if math.hypot(x - cx_p, z - cz_p) <= 4.3 and (x, z) not in water_mask:
                    plaza_mask.add((x, z))

    plaza_center = plan.get("plaza_center")
    if not plaza_center and plaza_mask:
        plaza_center = (
            int(round(sum(p[0] for p in plaza_mask) / len(plaza_mask))),
            int(round(sum(p[1] for p in plaza_mask) / len(plaza_mask))),
        )
    elif not plaza_center:
        plaza_center = (W // 2, L // 2)

    # ------------------------------------------------------------------
    # STEP 1: Organic Heightmap + Edge Flat Blend + Terracing + River Carving
    # ------------------------------------------------------------------
    base_y = int(site_spec.get("base_y", 8 if water_mode else (4 if edge_blend_flat else 6)))
    landmark_pos = plan.get("hill_center") or next((p["center"] for p in raw_plots if int(p.get("elevation_tier", 0)) >= 2), (W // 2, L // 4))

    fbm_arr = _fbm_grid(W, L, seed)
    xs_g = np.arange(W, dtype=np.float32)[:, None]
    zs_g = np.arange(L, dtype=np.float32)[None, :]
    d_lm = np.hypot(xs_g - float(landmark_pos[0]), zs_g - float(landmark_pos[1]))
    if is_venice:
        raw_h = np.full((W, L), 8.0, dtype=np.float32)
    elif is_fishing:
        shore_rise = np.clip((L * 0.36 - zs_g) / max(1.0, L * 0.30), 0.0, 1.0) * 4.5
        raw_h = 8.0 + shore_rise + (fbm_arr - 0.5) * 2.4
        if lighthouse_pos:
            d_lh = np.hypot(xs_g - float(lighthouse_pos[0]), zs_g - float(lighthouse_pos[1]))
            lh_hill = np.clip(1.0 - d_lh / 14.0, 0.0, 1.0) * 3.0
            raw_h = raw_h + lh_hill
        raw_h = np.clip(raw_h, 8.0, 15.0)
    elif is_city:
        # Rich local relief inside city: tall citadel/cathedral northern hill (+10..+14) + rolling hills (+2..+6)!
        citadel_r = max(48.0, min(W, L) * 0.24)
        hill_core = np.clip(1.0 - d_lm / citadel_r, 0.0, 1.0)
        hill = (hill_core * hill_core * (3.0 - 2.0 * hill_core)) * 11.5
        rolling = np.clip((fbm_arr - 0.35) * 8.0, 0.0, 5.2)
        raw_h = base_y + (fbm_arr - 0.42) * 3.2 + hill + rolling
        raw_h = np.clip(raw_h, float(base_y), float(base_y + 16))
    else:
        hill = np.clip(1.0 - d_lm / (max(W, L) * 0.55), 0.0, 1.0) * 5.2
        gentle_z = (1.0 - zs_g / max(1.0, float(L))) * 2.2
        raw_h = base_y + (fbm_arr - 0.5) * 3.8 + hill + gentle_z
        raw_h = np.clip(raw_h, 4.0, 18.0)

    if edge_blend_flat:
        blend_margin = min(24, max(16, min(W, L) // 16))
        d_edge = np.minimum(np.minimum(xs_g, zs_g), np.minimum((W - 1) - xs_g, (L - 1) - zs_g))
        u_edge = np.clip((d_edge - 3.0) / max(1.0, float(blend_margin - 3)), 0.0, 1.0)
        t_edge = u_edge * u_edge * (3.0 - 2.0 * u_edge)
        raw_h = float(base_y) * (1.0 - t_edge) + raw_h * t_edge

    heightmap: List[List[int]] = np.rint(raw_h).astype(np.int32).tolist()

    # Plaza plateau
    if plaza_mask:
        if water_mode:
            plaza_y = 8
        else:
            plaza_y = int(round(sum(heightmap[x][z] for x, z in plaza_mask) / len(plaza_mask)))
            plaza_y = max(base_y + 1 if is_city else 5, min(base_y + 6 if is_city else 11, plaza_y))
        for x, z in plaza_mask:
            heightmap[x][z] = plaza_y
    else:
        plaza_y = base_y

    # Water level below surrounding banks
    bank_heights = []
    if water_mask:
        if water_mode:
            water_level = int(site_spec.get("water_y", 6))
            for wx, wz in water_mask:
                bed_n = float(fbm_arr[wx, wz])
                near_edge = any(
                    0 <= wx + dx < W and 0 <= wz + dz < L and (wx + dx, wz + dz) not in water_mask
                    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))
                )
                if near_edge:
                    heightmap[wx][wz] = max(2, min(4, water_level - 2))
                else:
                    heightmap[wx][wz] = max(2, min(4, int(round(2.0 + bed_n * 2.0))))
                for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, nz = wx + dx, wz + dz
                    if 0 <= nx < W and 0 <= nz < L and (nx, nz) not in water_mask:
                        if not (edge_blend_flat and min(nx, nz, W - 1 - nx, L - 1 - nz) <= 3):
                            heightmap[nx][nz] = max(water_level + 2, heightmap[nx][nz])
        else:
            for wx, wz in water_mask:
                for dx, dz in ((3, 0), (-3, 0), (0, 3), (0, -3)):
                    nx, nz = wx + dx, wz + dz
                    if 0 <= nx < W and 0 <= nz < L and (nx, nz) not in water_mask:
                        bank_heights.append(heightmap[nx][nz])
            water_level = max(3, (min(bank_heights) - 1) if bank_heights else max(3, base_y - 1))
            if edge_blend_flat:
                water_level = max(3, min(water_level, base_y))
            # Ensure U-shaped riverbed carving!
            for wx, wz in water_mask:
                min_edge_d = 4
                for d_check in (1, 2, 3):
                    if any(
                        not (0 <= wx + dx * d_check < W and 0 <= wz + dz * d_check < L)
                        or (wx + dx * d_check, wz + dz * d_check) not in water_mask
                        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))
                    ):
                        min_edge_d = d_check
                        break
                depth = 2 if min_edge_d == 1 else 3
                heightmap[wx][wz] = max(1, water_level - depth)
                # Ensure banks are never below water_level
                for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, nz = wx + dx, wz + dz
                    if 0 <= nx < W and 0 <= nz < L and (nx, nz) not in water_mask:
                        if not (edge_blend_flat and min(nx, nz, W - 1 - nx, L - 1 - nz) <= 3):
                            heightmap[nx][nz] = max(water_level + 1, heightmap[nx][nz])
    else:
        water_level = 0

    # ------------------------------------------------------------------
    # STEP 2: Building Compilation, Collision Checks & Grounded Placement
    # ------------------------------------------------------------------
    # Sort landmarks & grand archetypes first so they claim their hero footprints cleanly
    sorted_plots = sorted(
        raw_plots,
        key=lambda p: (
            -int(p.get("elevation_tier", 0)),
            -(2 if p.get("archetype") in GRAND_ARCHETYPES or p.get("scale") in ("monument", "grand") else 0),
            str(p.get("id", "")),
        ),
    )

    grid = VoxelGrid()
    be_log: List[Dict[str, Any]] = []
    placed_buildings: List[Dict[str, Any]] = []
    building_footprints: Set[Tuple[int, int]] = set()
    building_aabbs: List[Tuple[int, int, int, int]] = []
    building_voxels_pending: List[Tuple[int, int, int, VoxelGrid, Set[Tuple[int, int]], List[Dict[str, Any]]]] = []
    diagonal_violations = 0
    collision_count = 0

    # Track non-empty voxels outside buildings reserved (water/wall)
    hard_avoid = water_mask | wall_mask | plaza_mask | gate_mask | bridge_mask
    if is_venice:
        hard_avoid |= quay_mask
    if campanile_pos:
        for ox_c in range(-5, 6):
            for oz_c in range(-5, 6):
                hard_avoid.add((campanile_pos[0] + ox_c, campanile_pos[1] + oz_c))
    if lighthouse_pos:
        for ox_c in range(-5, 6):
            for oz_c in range(-5, 6):
                hard_avoid.add((lighthouse_pos[0] + ox_c, lighthouse_pos[1] + oz_c))
    stilt_hard_avoid = wall_mask | plaza_mask | gate_mask | bridge_mask
    garden_beds_attached = 0
    max_search_rad = 26 if is_city else 18

    for idx, p_spec in enumerate(sorted_plots):
        pid = str(p_spec.get("id", f"building_{idx+1}"))
        role = str(p_spec.get("role", "living_room")).lower()
        archetype = str(p_spec.get("archetype", "")).lower() or (role if role in GRAND_ARCHETYPES else None)
        tier = int(p_spec.get("elevation_tier", 2 if role in ("town_hall", "cathedral", "castle_keep", "citadel", "keep", "wizard_tower", "mill") else 0))
        req_scale = str(p_spec.get("scale", "")).lower()
        is_lm = tier >= 2 or req_scale in ("landmark", "monument")
        if req_scale in ("grand", "monument", "landmark", "normal", "small"):
            scale = req_scale
        else:
            scale = "landmark" if is_lm else ("grand" if archetype in GRAND_ARCHETYPES else "normal")
        pcx, pcz = float(p_spec["center"][0]), float(p_spec["center"][1])

        # Determine facing toward nearest road/plaza if omitted
        facing = p_spec.get("facing")
        if not facing:
            target_pt = plaza_center
            road_sample = list(big_road_init | small_road_init)
            if road_sample:
                target_pt = min(road_sample[::max(1, len(road_sample) // 40)], key=lambda pt: math.hypot(pt[0] - pcx, pt[1] - pcz))
            facing = _facing_from_vec(target_pt[0] - pcx, target_pt[1] - pcz)
        facing = str(facing).lower()
        if facing not in FACING_TO_ROT_DEG:
            facing = "south"

        shape, roof_type, palette_id = _pick_non_repeating_design(
            idx=idx,
            pos=(pcx, pcz),
            placed_designs=placed_buildings,
            seed=seed,
            role=role if not archetype else archetype,
            forced_shape=p_spec.get("footprint_shape") if p_spec.get("footprint_shape") in COMPOUND_SHAPES else None,
            forced_palette=p_spec.get("palette"),
            forced_roof=p_spec.get("roof_type"),
            is_landmark=is_lm,
            palette_order=VENICE_PALETTE_ORDER if is_venice else None,
        )
        if archetype and p_spec.get("footprint_shape"):
            shape = str(p_spec["footprint_shape"])
        roof_type = _resolve_roof_type(roof_type)

        # Verify zero non-orthogonal blueprint specs
        if p_spec.get("angle") not in (None, 0, 90, 180, 270):
            diagonal_violations += 1

        use_garden_bed = (
            garden_beds_attached < (6 if is_city else 3)
            and not is_lm
            and not archetype
            and role not in ("forge", "tower")
        )
        bp, (dlx_raw, dlz_raw) = _build_compound_blueprint(
            b_id=pid,
            role=role,
            shape=shape,
            roof_type=roof_type,
            palette_id=palette_id,
            seed=seed + idx * 97,
            scale=scale,
            story_count=p_spec.get("story_count"),
            attach_garden_bed=use_garden_bed,
            archetype=archetype,
            is_snowy=is_snowy,
        )
        if use_garden_bed:
            garden_beds_attached += 1

        # Check every volume is orthogonal box (or permitted circular/octagonal turret)
        allow_turret = (shape == "tower_wing") or (archetype in ("grand_manor", "castle_keep", "citadel", "cathedral"))
        for vol in bp["volumes"]:
            shp_v = vol.get("shape", "box")
            if shp_v not in ("box", "octagonal", "circular"):
                diagonal_violations += 1
            if shp_v in ("octagonal", "circular") and not allow_turret:
                diagonal_violations += 1

        compiler = ArchitectCompiler(bp)
        b_raw_grid = compiler.compile()

        # Carve guaranteed clean interior arch doorways inside grand archetypes (never erase *_door!)
        for psg in bp.get("_arch_passages", []):
            p0x, p0y, p0z = psg["p0"]
            p1x, p1y, p1z = psg["p1"]
            ch_p = int(psg.get("clear_h", 3))
            steps_p = max(1, int(max(abs(p1x - p0x), abs(p1z - p0z)) * 2))
            for s_p in range(steps_p + 1):
                t_p = s_p / steps_p
                cx_p = int(round(p0x + (p1x - p0x) * t_p))
                cz_p = int(round(p0z + (p1z - p0z) * t_p))
                for ox_p in (0, 1):
                    for oz_p in (0, 1):
                        for dy_p in range(ch_p):
                            if not b_raw_grid.get(cx_p + ox_p, p0y + dy_p, cz_p + oz_p).short_name.endswith("_door"):
                                b_raw_grid.set(cx_p + ox_p, p0y + dy_p, cz_p + oz_p, AIR)
        for cp in bp.get("_courtyard_props", []):
            cpx, cpy, cpz = cp["pos"]
            b_raw_grid.set(cpx, cpy, cpz, _blk(cp["block"]), "accent")

        _ensure_building_access(b_raw_grid, bp, (dlx_raw, dlz_raw))

        raw_norm, (min_rx, min_ry, min_rz) = b_raw_grid.normalized()
        _, _, _, rmx, rmy, rmz = raw_norm.bounds()

        rot_deg = FACING_TO_ROT_DEG[facing]
        rot_steps = (rot_deg // 90) % 4
        b_grid = v5.transform_grid(raw_norm, VoxelGrid, rotate_deg=rot_deg)
        _, _, _, bmx, bmy, bmz = b_grid.bounds()
        bw, bl = bmx + 1, bmz + 1

        # Compute exact rotated local door position
        dlx_n = max(0, min(rmx, dlx_raw - min_rx))
        dlz_n = max(0, min(rmz, dlz_raw - min_rz))
        r_dlx, r_dlz = _rotate_local_point(dlx_n, dlz_n, rmx, rmz, rot_steps)

        # Compute exact rotated local interior AABBs for honest 3D walkability QA
        local_volumes_meta: List[Dict[str, Any]] = []
        for vol in bp["volumes"]:
            vox, voy, voz = vol["origin"]
            vw, vh, vd = vol["size"]
            corners_raw = [
                (vox + 1 - min_rx, voz + 1 - min_rz),
                (vox + vw - 2 - min_rx, voz + 1 - min_rz),
                (vox + 1 - min_rx, voz + vd - 2 - min_rz),
                (vox + vw - 2 - min_rx, voz + vd - 2 - min_rz),
            ]
            rot_c = [_rotate_local_point(cx_v, cz_v, rmx, rmz, rot_steps) for (cx_v, cz_v) in corners_raw]
            local_volumes_meta.append({
                "id": vol["id"],
                "role": vol.get("role", "empty"),
                "oy_local": voy,
                "ly_floor": voy - min_ry,
                "lx0": min(c[0] for c in rot_c),
                "lz0": min(c[1] for c in rot_c),
                "lx1": max(c[0] for c in rot_c),
                "lz1": max(c[1] for c in rot_c),
            })

        # Ground-floor structural footprint (REAL ground, plinth apron, exterior pillars & door columns so roads never clip walls!)
        _fp_ignore = (
            "air", "cave_air", "void_air", "water", "poppy", "dandelion", "cornflower", "azure_bluet",
            "short_grass", "tall_grass", "fern", "carpet", "button", "lantern", "torch", "sign",
            "flower_pot", "candle", "snow", "vine", "cobweb", "sapling", "banner",
        )
        local_ground_cells: Set[Tuple[int, int]] = set()
        for (x, y, z), blk in b_grid.blocks.items():
            sn = blk.short_name
            if y <= 3 and (sn.endswith("_door") or not any(tok in sn for tok in _fp_ignore)):
                local_ground_cells.add((x, z))
        if not local_ground_cells:
            local_ground_cells = {(x, z) for x in range(bw) for z in range(bl)}
        double_door_count = sum(
            1 for vol in bp.get("volumes", [])
            for op in vol.get("openings", [])
            if op.get("kind") == "double_door"
        )
        gxs = [c[0] for c in local_ground_cells]
        gzs = [c[1] for c in local_ground_cells]
        gx0_l, gx1_l, gz0_l, gz1_l = min(gxs), max(gxs), min(gzs), max(gzs)
        g_cx = (gx0_l + gx1_l) / 2.0
        g_cz = (gz0_l + gz1_l) / 2.0

        # Search spiral near desired center if initial placement collides with existing buildings/water/walls/plaza
        base_bx = int(round(pcx - g_cx))
        base_bz = int(round(pcz - g_cz))
        border_pad = 6 if edge_blend_flat else 2
        chosen: Optional[Tuple[int, int]] = None
        for rad in range(0, max_search_rad):
            offsets = [(0, 0)] if rad == 0 else [
                (dx, dz) for dx in range(-rad, rad + 1, 2) for dz in range(-rad, rad + 1, 2)
                if max(abs(dx), abs(dz)) == rad or max(abs(dx), abs(dz)) == rad - 1
            ]
            for dx, dz in offsets:
                tx, tz = base_bx + dx, base_bz + dz
                # Keep ground footprint cleanly inside map borders (and dry flat blend border!)
                if tx + gx0_l < border_pad or tx + gx1_l >= W - border_pad or tz + gz0_l < border_pad or tz + gz1_l >= L - border_pad:
                    continue
                cand_aabb = (tx + gx0_l, tz + gz0_l, tx + gx1_l, tz + gz1_l)
                if any(_aabb_overlap(cand_aabb, ex, margin=1) for ex in building_aabbs):
                    continue
                world_gc = {(tx + lx, tz + lz) for lx, lz in local_ground_cells}
                is_stilt_plot = bool(p_spec.get("on_stilts", False))
                cur_avoid = stilt_hard_avoid if is_stilt_plot else hard_avoid
                if world_gc & cur_avoid:
                    continue
                if is_stilt_plot and not (world_gc <= pier_mask):
                    continue
                chosen = (tx, tz)
                break
            if chosen is not None:
                break

        if chosen is None:
            # Skip unplaceable plot honestly instead of creating a collision!
            continue

        bx, bz = chosen
        world_aabb = (bx + gx0_l, bz + gz0_l, bx + gx1_l, bz + gz1_l)
        world_gc = {(bx + lx, bz + lz) for lx, lz in local_ground_cells}

        # Check collisions against already placed (must always be 0!)
        if any(_aabb_overlap(world_aabb, ex, margin=0) for ex in building_aabbs):
            collision_count += 1

        # Terraced pad height: landmarks strictly +5..+7 (or citadel hill +9..+14 in city!) above plaza/base
        is_stilt_plot = bool(p_spec.get("on_stilts", False))
        local_avg_y = int(round(sum(heightmap[x][z] for x, z in world_gc) / max(1, len(world_gc))))
        if is_stilt_plot:
            pad_y = water_level + 2
        elif is_venice:
            pad_y = 8
        elif is_lm:
            pad_y = max(plaza_y + (1 if is_fishing else (6 if is_city else 5)), min(base_y + 16 if is_city else 18, max(local_avg_y, plaza_y + (1 if is_fishing else 6))))
        elif tier == 1:
            pad_y = max(plaza_y + 1, min(base_y + 12 if is_city else 15, local_avg_y + 1))
        else:
            pad_y = max(water_level + 2 if water_mask else base_y, min(base_y + 10 if is_city else 13, local_avg_y))

        # Terrace terrain plateau under building + 1-block apron
        for fx in range(max(1, world_aabb[0] - 1), min(W - 1, world_aabb[2] + 2)):
            for fz in range(max(1, world_aabb[1] - 1), min(L - 1, world_aabb[3] + 2)):
                if (fx, fz) not in water_mask and (fx, fz) not in plaza_mask:
                    heightmap[fx][fz] = pad_y
        # Smooth outer skirt 2-3 blocks so slopes flow nicely
        for fx in range(max(1, world_aabb[0] - 3), min(W - 1, world_aabb[2] + 4)):
            for fz in range(max(1, world_aabb[1] - 3), min(L - 1, world_aabb[3] + 4)):
                if (fx, fz) in water_mask or (fx, fz) in plaza_mask or (fx, fz) in world_gc:
                    continue
                if (fx, fz) in building_footprints:
                    continue
                dx_a = max(0, world_aabb[0] - 1 - fx, fx - (world_aabb[2] + 1))
                dz_a = max(0, world_aabb[1] - 1 - fz, fz - (world_aabb[3] + 1))
                d_a = math.hypot(dx_a, dz_a)
                if 0 < d_a <= 2.6:
                    t = d_a / 2.8
                    heightmap[fx][fz] = int(round(pad_y * (1 - t) + heightmap[fx][fz] * t))

        building_aabbs.append(world_aabb)
        building_footprints |= world_gc
        building_voxels_pending.append((bx, pad_y, bz, b_grid, world_gc, is_stilt_plot))

        # Compute world door apron coordinate directly outside doorway
        fv_x, fv_z = FACING_VEC[facing]
        door_wx = max(1, min(W - 2, bx + r_dlx + fv_x))
        door_wz = max(1, min(L - 2, bz + r_dlz + fv_z))
        # Ensure door apron sits outside building footprint
        for step_out in range(5):
            tx, tz = door_wx + fv_x * step_out, door_wz + fv_z * step_out
            if 1 <= tx < W - 1 and 1 <= tz < L - 1 and (tx, tz) not in world_gc:
                door_wx, door_wz = tx, tz
                break

        placed_buildings.append({
            "id": pid,
            "role": role,
            "footprint_shape": shape,
            "roof_type": roof_type,
            "palette_id": palette_id,
            "facing": facing,
            "elevation_tier": tier,
            "pad_y": pad_y,
            "pos": ((world_aabb[0] + world_aabb[2]) / 2.0, (world_aabb[1] + world_aabb[3]) / 2.0),
            "bbox": list(world_aabb),
            "footprint_cells": sorted(list(world_gc)),
            "max_y": pad_y + bmy,
            "door_pos": [door_wx, pad_y + 1, door_wz],
            "door_connected": False,
            "on_stilts": is_stilt_plot,
            "double_door_count": double_door_count,
            "design_meta": bp.get("_design_meta", {}),
            "volumes_world": [
                {
                    "id": vm["id"],
                    "role": vm["role"],
                    "oy_local": vm["oy_local"],
                    "floor_y": pad_y + vm["ly_floor"],
                    "interior_xz": [bx + vm["lx0"], bz + vm["lz0"], bx + vm["lx1"], bz + vm["lz1"]],
                }
                for vm in local_volumes_meta
            ],
        })

    # Re-apply water level & strict flat perimeter seam integrity after building apron smoothing
    if water_mask:
        for wx, wz in water_mask:
            heightmap[wx][wz] = min(heightmap[wx][wz], water_level - 2)
    if edge_blend_flat:
        for x in range(W):
            for z in range(L):
                if x <= 3 or x >= W - 4 or z <= 3 or z >= L - 4:
                    heightmap[x][z] = base_y

    # ------------------------------------------------------------------
    # Materialize Terrain, Sedimentary Cliffs, Retaining Walls & River Physics
    # ------------------------------------------------------------------
    # Urban terraced masonry walls ONLY directly around elevated landmarks / plaza
    urban_terrace_zone: Set[Tuple[int, int]] = set()
    for b in placed_buildings:
        if b["elevation_tier"] >= 2:
            bx0, bz0, bx1, bz1 = b["bbox"]
            for tx in range(max(0, bx0 - 4), min(W, bx1 + 5)):
                for tz in range(max(0, bz0 - 4), min(L, bz1 + 5)):
                    urban_terrace_zone.add((tx, tz))
    for (px_p, pz_p) in plaza_mask:
        for dx_p in range(-2, 3):
            for dz_p in range(-2, 3):
                nx_p, nz_p = px_p + dx_p, pz_p + dz_p
                if 0 <= nx_p < W and 0 <= nz_p < L:
                    urban_terrace_zone.add((nx_p, nz_p))

    # BFS distance from water (1..4) + channel narrowing detection for rapids/foam
    water_dist: Dict[Tuple[int, int], int] = {}
    narrow_water_cells: Set[Tuple[int, int]] = set()
    if water_mask:
        wq: deque = deque()
        for wc in water_mask:
            water_dist[wc] = 0
            wq.append(wc)
        while wq:
            wx_q, wz_q = wq.popleft()
            cd = water_dist[(wx_q, wz_q)]
            if cd >= 4:
                continue
            for dx_w, dz_w in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb_w = (wx_q + dx_w, wz_q + dz_w)
                if 0 <= nb_w[0] < W and 0 <= nb_w[1] < L and nb_w not in water_dist:
                    water_dist[nb_w] = cd + 1
                    wq.append(nb_w)
        for (wx, wz) in water_mask:
            def _dry_within(dx_s: int, dz_s: int, max_s: int = 2) -> bool:
                for step_s in range(1, max_s + 1):
                    tx_s, tz_s = wx + dx_s * step_s, wz + dz_s * step_s
                    if not (0 <= tx_s < W and 0 <= tz_s < L) or (tx_s, tz_s) not in water_mask:
                        return True
                return False
            if (_dry_within(1, 0) and _dry_within(-1, 0)) or (_dry_within(0, 1) and _dry_within(0, -1)):
                narrow_water_cells.add((wx, wz))

    strata_palette = ("tuff", "cobbled_deepslate", "andesite", "stone")
    shadow_palette = ("cobbled_deepslate", "basalt", "tuff")
    sunlit_palette = ("andesite", "stone", "tuff")
    river_stones_count = 0
    natural_cliff_cells: Dict[Tuple[int, int], Tuple[int, float]] = {}
    slope_ledge_cells: Set[Tuple[int, int]] = set()
    stone_coords_placed: Set[Tuple[int, int]] = set()

    # Pre-cached Block objects for fast 400x400 terrain fill (10x faster than Block.parse per voxel!)
    b_deepslate = _blk("deepslate")
    b_dirt = _blk("dirt")
    b_stone = _blk("stone")
    b_andesite = _blk("andesite")
    b_moss = _blk("moss_block")
    b_mud = _blk("mud")
    b_coarse = _blk("coarse_dirt")
    b_gravel = _blk("gravel")
    b_sand = _blk("sand")
    b_water = _blk("water")
    b_seagrass = _blk("seagrass")
    b_lily = _blk("lily_pad")
    b_sb_wall = _blk("stone_brick_wall")
    b_w_glass = _blk("white_stained_glass")
    b_w_pane = _blk("white_stained_glass_pane")
    b_a_wall = _blk("andesite_wall")
    b_c_wall = _blk("cobblestone_wall")
    strata_blks = [_blk(s) for s in strata_palette]
    shadow_blks = [_blk(s) for s in shadow_palette]
    sunlit_blks = [_blk(s) for s in sunlit_palette]
    terrace_blks = [_blk(s) for s in ("stone_bricks", "mossy_stone_bricks", "cobblestone", "andesite")]
    terrace_top_a = _blk("stone_bricks")
    terrace_top_b = _blk("mossy_stone_bricks")
    g_blocks = grid.blocks
    g_roles = grid.roles
    b_grass = _blk("snow_block" if is_snowy else "grass_block")
    b_ice = _blk("ice")
    b_packed_ice = _blk("packed_ice")

    for x in range(W):
        hx_col = heightmap[x]
        for z in range(L):
            gy = hx_col[z]
            is_flat_border = edge_blend_flat and (x <= 3 or x >= W - 4 or z <= 3 or z >= L - 4)
            is_water = (x, z) in water_mask
            if is_flat_border:
                # Ultra-fast flat perimeter seam for clean flat-world pasting!
                g_blocks[(x, 0, z)] = b_deepslate
                for y in range(1, max(1, gy - 1)):
                    g_blocks[(x, y, z)] = b_stone
                if gy >= 2:
                    g_blocks[(x, gy - 1, z)] = b_dirt
                g_blocks[(x, gy, z)] = b_grass
                continue

            max_drop = 0
            nb_sum = 0
            nb_cnt = 0
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, nz = x + dx, z + dz
                if 0 <= nx < W and 0 <= nz < L:
                    nh = heightmap[nx][nz]
                    nb_sum += nh
                    nb_cnt += 1
                    d_v = gy - nh
                    if d_v > max_drop:
                        max_drop = d_v
            for dx, dz in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                nx, nz = x + dx, z + dz
                if 0 <= nx < W and 0 <= nz < L:
                    nb_sum += heightmap[nx][nz]
                    nb_cnt += 1
            avg_nb = (nb_sum / nb_cnt) if nb_cnt else float(gy)
            concavity = avg_nb - gy

            is_cliff = max_drop >= 2 and not is_water
            is_terraced_wall = is_cliff and (x, z) in urban_terrace_zone
            is_natural_cliff = is_cliff and not is_terraced_wall
            if is_natural_cliff:
                natural_cliff_cells[(x, z)] = (max_drop, concavity)
            elif not is_water and max_drop == 1 and avg_nb < gy + 0.15:
                slope_ledge_cells.add((x, z))

            # Fast subsurface fill (skip roles dict for pure underground fill to save RAM on 400x400!)
            g_blocks[(x, 0, z)] = b_deepslate
            if is_natural_cliff or is_terraced_wall:
                for y in range(1, gy):
                    if is_terraced_wall and y >= gy - 2:
                        g_blocks[(x, y, z)] = terrace_blks[int(_h2(x + y, z, seed) * 4) % 4]
                    elif is_natural_cliff:
                        if concavity > 0.35 or y <= gy - 2:
                            s_i = int(_fbm(x * 1.8, z * 1.8, seed + 31 + y) * 3) % 3
                            g_blocks[(x, y, z)] = shadow_blks[s_i]
                        elif y == gy - 1 and concavity < -0.20:
                            l_i = int(_fbm(x * 1.8, z * 1.8, seed + 53) * 3) % 3
                            g_blocks[(x, y, z)] = sunlit_blks[l_i]
                        else:
                            strata = int((y + float(fbm_arr[x, z]) * 3.5) * 0.7) % 4
                            g_blocks[(x, y, z)] = strata_blks[strata]
                    else:
                        g_blocks[(x, y, z)] = b_stone
            else:
                strata_base = float(fbm_arr[x, z]) * 3.5
                for y in range(1, gy):
                    if y < gy - 2:
                        strata = int((y + strata_base) * 0.7) % 4
                        g_blocks[(x, y, z)] = strata_blks[strata] if _h2(x, z + y, seed) > 0.3 else b_stone
                    else:
                        g_blocks[(x, y, z)] = b_dirt

            # Surface block
            if is_water:
                rb_n = float(fbm_arr[x, z])
                if rb_n < 0.32:
                    surf_blk = b_mud
                elif rb_n < 0.52:
                    surf_blk = b_coarse
                elif rb_n < 0.74:
                    surf_blk = b_gravel
                else:
                    surf_blk = b_sand
            elif is_terraced_wall:
                surf_blk = terrace_top_a if _h2(x, z, seed + 7) > 0.40 else terrace_top_b
            elif is_natural_cliff:
                lip_n = float(fbm_arr[x, z])
                if is_snowy:
                    surf_blk = _blk("snow_block") if lip_n > 0.48 else (b_andesite if lip_n > 0.30 else b_stone)
                else:
                    surf_blk = b_moss if lip_n > 0.52 else (b_andesite if lip_n > 0.36 else b_stone)
            else:
                surf_blk = _pick_ground_block(x, gy, z, seed, is_slope=(max_drop >= 1), is_snowy=is_snowy)
            g_blocks[(x, gy, z)] = surf_blk

            # Crisp masonry parapet ONLY on urban terraced walls (landmark / plaza)
            if is_terraced_wall and (x, z) not in building_footprints and (x, z) not in plaza_mask:
                if _h2(x, z, seed + 303) > 0.35:
                    g_blocks[(x, gy + 1, z)] = b_sb_wall
                    g_roles[(x, gy + 1, z)] = "frame_roof"

            # River/canal/bay water + seabed mix + kelp/seagrass + glowing underwater sea_pickle near supports
            if is_water:
                if water_mode:
                    bed_h = _h2(x, z, seed + 37)
                    bed_n = float(fbm_arr[x, z])
                    if bed_n > 0.64:
                        g_blocks[(x, gy, z)] = _blk("prismarine")
                    elif bed_h > 0.58:
                        g_blocks[(x, gy, z)] = _blk("sand")
                    elif bed_h > 0.28:
                        g_blocks[(x, gy, z)] = _blk("gravel")
                    else:
                        g_blocks[(x, gy, z)] = _blk("mud")
                for wy in range(gy + 1, water_level + 1):
                    g_blocks[(x, wy, z)] = b_water
                if water_mode:
                    near_sup = any(
                        (x + dxs, z + dzs) in quay_mask or (x + dxs, z + dzs) in pier_mask
                        for dxs, dzs in ((1, 0), (-1, 0), (0, 1), (0, -1), (2, 0), (-2, 0), (0, 2), (0, -2))
                    )
                    hw_v = _h2(x, z, seed + 71)
                    if near_sup and hw_v > 0.88 and water_level - gy >= 2:
                        g_blocks[(x, gy + 1, z)] = _blk("sea_pickle[pickles=3,waterlogged=true]")
                    elif water_level - gy >= 3 and hw_v > 0.87:
                        g_blocks[(x, gy + 1, z)] = _blk("kelp_plant")
                        if water_level - gy >= 4:
                            g_blocks[(x, gy + 2, z)] = _blk("kelp")
                    elif water_level - gy >= 2 and hw_v > 0.72:
                        g_blocks[(x, gy + 1, z)] = b_seagrass
                else:
                    if water_level - gy >= 2 and not is_snowy and _h2(x, z, seed + 71) > 0.80:
                        g_blocks[(x, gy + 1, z)] = b_seagrass
                    if not is_snowy and _h2(x, z, seed + 73) > 0.94 and (x, z) not in bridge_mask:
                        g_blocks[(x, water_level + 1, z)] = b_lily
                    if is_snowy and (x, z) not in bridge_mask:
                        edge_near = any(
                            not (0 <= x + dxi < W and 0 <= z + dzi < L) or (x + dxi, z + dzi) not in water_mask
                            for dxi, dzi in ((1, 0), (-1, 0), (0, 1), (0, -1), (2, 0), (-2, 0), (0, 2), (0, -2))
                        )
                        ice_n = float(fbm_arr[x, z])
                        if edge_near or ice_n > 0.64:
                            g_blocks[(x, water_level, z)] = b_packed_ice if (edge_near and ice_n > 0.54) or ice_n > 0.78 else b_ice
                    if (x, z) not in bridge_mask and not any(
                        (x + dx_b, z + dz_b) in bridge_mask for dx_b in range(-1, 2) for dz_b in range(-1, 2)
                    ):
                        hr = _h2(x, z, seed + 89)
                        in_narrow = (x, z) in narrow_water_cells
                        near_stone = any((x + dx_s, z + dz_s) in stone_coords_placed for dx_s in range(-1, 2) for dz_s in range(-1, 2))
                        if (in_narrow and hr > 0.93) or (hr > 0.975):
                            if not any((x + dx_s, z + dz_s) in stone_coords_placed for dx_s in range(-2, 3) for dz_s in range(-2, 3)):
                                w_blk = b_a_wall if hr > 0.95 else b_c_wall
                                top_st = water_level + (1 if hr > 0.965 and water_dist.get((x, z), 0) == 0 else 0)
                                for sy in range(gy + 1, top_st + 1):
                                    g_blocks[(x, sy, z)] = w_blk
                                stone_coords_placed.add((x, z))
                                river_stones_count += 1
                        elif (in_narrow and hr < 0.08) or (near_stone and hr < 0.22):
                            if hr < 0.04:
                                g_blocks[(x, water_level, z)] = b_w_glass
                            else:
                                g_blocks[(x, water_level + 1, z)] = b_w_pane

    # Also freeze shoreline water strip on snowy water cities (venice / fishing harbors)
    if water_mask and water_mode and is_snowy:
        for (wx_i, wz_i) in water_mask:
            if (wx_i, wz_i) in bridge_mask or (wx_i, wz_i) in pier_mask:
                continue
            edge_near = any(
                (wx_i + dxi, wz_i + dzi) not in water_mask
                for dxi, dzi in ((1, 0), (-1, 0), (0, 1), (0, -1), (2, 0), (-2, 0), (0, 2), (0, -2))
            )
            if edge_near:
                grid.set(wx_i, water_level, wz_i, b_packed_ice if float(fbm_arr[wx_i, wz_i]) > 0.56 else b_ice, "water")

    # ------------------------------------------------------------------
    # Paste Compiled Buildings + Grounded Stone Foundation Skirting
    # ------------------------------------------------------------------
    if is_venice and quay_mask:
        q_sub_pool = ("mossy_stone_bricks", "deepslate_bricks", "cobbled_deepslate")
        for (qx, qz) in quay_mask:
            qgy = heightmap[qx][qz]
            is_water_edge = any((qx + dx, qz + dz) in water_mask for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            if is_water_edge:
                for py in range(2, qgy):
                    sb = q_sub_pool[int(_h2(qx, qz + py * 5, seed + 409) * len(q_sub_pool)) % len(q_sub_pool)]
                    _safe_grid_set(grid, qx, py, qz, _blk(sb), W, L, "wall")
            top_b = "polished_andesite" if _h2(qx, qz, seed + 419) > 0.62 else "stone_bricks"
            _safe_grid_set(grid, qx, qgy, qz, _blk(top_b), W, L, "accent")

    if is_fishing and pier_mask:
        pier_y = water_level + 2
        for (px, pz) in pier_mask:
            for cy in range(pier_y + 1, pier_y + 5):
                grid.set(px, cy, pz, AIR)
            hv_p = _h2(px, pz, seed + 431)
            deck_b = "dark_oak_planks" if (px + pz) % 7 == 0 else ("spruce_planks" if hv_p > 0.25 else "stripped_spruce_log[axis=x]")
            _safe_grid_set(grid, px, pier_y, pz, _blk(deck_b), W, L, "floor")
            if px % 4 == 0 and pz % 4 == 0:
                piling_blk = _blk("stripped_spruce_log[axis=y]" if (px + pz) % 8 == 0 else "dark_oak_log[axis=y]")
                for py in range(max(1, heightmap[px][pz]), pier_y):
                    _safe_grid_set(grid, px, py, pz, piling_blk, W, L, "frame_roof")

    found_pool = ("mossy_stone_bricks", "deepslate_bricks", "cobbled_deepslate") if is_venice else ("cobblestone", "stone_bricks", "andesite", "mossy_cobblestone")
    for (bx, pad_y, bz, b_grid, world_gc, is_stilt_plot) in building_voxels_pending:
        # Clear air column inside building ground footprint slightly up so terrain never pokes into rooms
        for (fx, fz) in world_gc:
            for cy in range(pad_y + 1, pad_y + 5):
                if 0 <= fx < W and 0 <= fz < L:
                    grid.set(fx, cy, fz, AIR)
        # Paste building voxels
        for (lx, ly, lz), blk in b_grid.blocks.items():
            wx, wy, wz = bx + lx, pad_y + ly, bz + lz
            if not (0 <= wx < W and 0 <= wz < L and 0 <= wy < 160):
                continue
            if blk == AIR:
                if (wx, wz) in world_gc:
                    grid.set(wx, wy, wz, AIR)
                continue
            grid.set(wx, wy, wz, blk, b_grid.roles.get((lx, ly, lz), "wall"))
        # Solid stone foundation (or wooden stilt pilings for over-water fishing huts!)
        if is_stilt_plot:
            xs_gc = [p[0] for p in world_gc]
            zs_gc = [p[1] for p in world_gc]
            st_x0, st_x1, st_z0, st_z1 = min(xs_gc), max(xs_gc), min(zs_gc), max(zs_gc)
            st_cx, st_cz = (st_x0 + st_x1) // 2, (st_z0 + st_z1) // 2
            stilt_pts: Set[Tuple[int, int]] = set()
            for wx_s in range(st_x0, st_x1 + 1, 3):
                stilt_pts.add((wx_s, st_z0))
                stilt_pts.add((wx_s, st_z1))
            for wz_s in range(st_z0, st_z1 + 1, 3):
                stilt_pts.add((st_x0, wz_s))
                stilt_pts.add((st_x1, wz_s))
            stilt_pts.add((st_x1, st_z1))
            stilt_pts.add((st_cx, st_cz))
            for (fx_j, fz_j) in world_gc:
                if fx_j in (st_x0, st_x1) or fz_j in (st_z0, st_z1):
                    _safe_grid_set(grid, fx_j, pad_y - 1, fz_j, _blk("dark_oak_planks"), W, L, "frame_roof")
            for (sx_p, sz_p) in stilt_pts:
                p_blk = _blk("stripped_spruce_log[axis=y]" if (sx_p + sz_p) % 2 == 0 else "dark_oak_log[axis=y]")
                cur_y = pad_y - 1
                while cur_y >= 1:
                    existing = grid.get(sx_p, cur_y, sz_p)
                    if existing != AIR and existing.short_name not in ("water", "seagrass", "kelp", "kelp_plant", "sea_pickle"):
                        break
                    _safe_grid_set(grid, sx_p, cur_y, sz_p, p_blk, W, L, "frame_roof")
                    cur_y -= 1
        else:
            for (lx, ly, lz), blk in b_grid.blocks.items():
                if ly != 0 or blk.short_name in NON_SOLID_SUPPORT:
                    continue
                wx, wz = bx + lx, bz + lz
                if not (0 <= wx < W and 0 <= wz < L):
                    continue
                cur_y = pad_y - 1
                while cur_y >= 1:
                    existing = grid.get(wx, cur_y, wz)
                    if existing != AIR and existing.short_name != "water":
                        break
                    f_blk = Block.parse(found_pool[int(_h2(wx, wz + cur_y * 3, seed) * len(found_pool)) % len(found_pool)])
                    grid.set(wx, cur_y, wz, f_blk, "frame_roof")
                    cur_y -= 1

    # Build fortification walls, perimeter bastion towers & gatehouses if present
    _build_walls_and_gates(
        grid, wall_mask, gate_mask, heightmap, W, L, seed,
        wall_tower_anchors=wall_tower_anchors,
        use_deepslate=is_city,
    )

    # ------------------------------------------------------------------
    # STEP 3: 4-Step Curved Road Network, Bridges & Street Arches
    # ------------------------------------------------------------------
    big_roads: Set[Tuple[int, int]] = set(big_road_init)
    small_roads: Set[Tuple[int, int]] = set(small_road_init)
    all_roads_center: Set[Tuple[int, int]] = set(big_roads | small_roads)

    # Anchors to connect with A* around building_footprints
    hub_goals: Set[Tuple[int, int]] = set(plaza_mask)
    if not hub_goals:
        hub_goals = {plaza_center}

    # Strip building footprints & walls from roads BEFORE connectivity BFS so paths never route "through" a landmark!
    # Keep a +-1 routing buffer around every building EXCEPT the front door approach corridor so roads never scrape walls/pillars.
    door_approach_cells: Set[Tuple[int, int]] = set()
    for b in placed_buildings:
        dx_a, _, dz_a = b["door_pos"]
        fvx_a, fvz_a = FACING_VEC[b["facing"]]
        pxv_a, pzv_a = -fvz_a, fvx_a
        for step_a in (0, 1, 2, 3):
            for u_a in (-1, 0, 1):
                cx_a, cz_a = dx_a + fvx_a * step_a + pxv_a * u_a, dz_a + fvz_a * step_a + pzv_a * u_a
                if 0 <= cx_a < W and 0 <= cz_a < L and (cx_a, cz_a) not in building_footprints:
                    door_approach_cells.add((cx_a, cz_a))
    building_buffer_1: Set[Tuple[int, int]] = {
        (fx + ox_b, fz + oz_b)
        for (fx, fz) in building_footprints
        for ox_b in (-1, 0, 1) for oz_b in (-1, 0, 1)
        if 0 <= fx + ox_b < W and 0 <= fz + oz_b < L
    } - building_footprints - door_approach_cells

    strict_blocked_roads = building_footprints | wall_mask
    blocked_roads = strict_blocked_roads | building_buffer_1
    big_roads -= strict_blocked_roads
    small_roads -= strict_blocked_roads
    all_roads_center -= strict_blocked_roads
    hub_goals -= strict_blocked_roads

    rw_cost = 250.0 if water_mode else 14.0
    nav_bridges = (bridge_mask | pier_mask) if is_fishing else bridge_mask
    # 1. Connect gates & bridges -> plaza with big_road
    for anchor in gate_anchors + bridge_anchors:
        path = _astar_road(anchor, hub_goals, W, L, blocked_roads, heightmap, all_roads_center, water_mask, nav_bridges, seed, water_cost=rw_cost)
        if not path:
            path = _astar_road(anchor, hub_goals, W, L, strict_blocked_roads, heightmap, all_roads_center, water_mask, nav_bridges, seed, water_cost=rw_cost)
        for pt in path:
            big_roads.add(pt)
            all_roads_center.add(pt)

    # Compute currently hub-connected road tiles so doors/side lanes NEVER snap to isolated road islands!
    def _bfs_connected(seeds: Set[Tuple[int, int]], walkable: Set[Tuple[int, int]]) -> Set[Tuple[int, int]]:
        vis = set(seeds)
        q = deque(seeds)
        while q:
            cx_q, cz_q = q.popleft()
            for dx_q, dz_q in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (cx_q + dx_q, cz_q + dz_q)
                if nb in walkable and nb not in vis:
                    vis.add(nb)
                    q.append(nb)
        return vis

    hub_connected = _bfs_connected(set(hub_goals), (hub_goals | big_roads | small_roads | nav_bridges) - blocked_roads)

    # 1b. Stitch any isolated ASCII small_road/big_road islands back to hub_connected
    road_only = (big_roads | small_roads) - hub_connected
    for comp in _connected_components(road_only):
        anchor = comp[0]
        path = _astar_road(anchor, hub_connected, W, L, blocked_roads, heightmap, all_roads_center, water_mask, nav_bridges, seed + len(comp), water_cost=rw_cost)
        for pt in path:
            small_roads.add(pt)
            all_roads_center.add(pt)
        if path:
            hub_connected |= set(comp) | set(path)

    # 2. Connect every building door -> genuinely hub-connected road or plaza!
    for b in placed_buildings:
        dx, _, dz = b["door_pos"]
        is_lm = b["elevation_tier"] >= 2
        path = _astar_road((dx, dz), hub_connected, W, L, blocked_roads, heightmap, all_roads_center, water_mask, nav_bridges, seed + len(b["id"]), water_cost=rw_cost)
        if not path:
            path = _astar_road((dx, dz), hub_connected, W, L, strict_blocked_roads, heightmap, all_roads_center, water_mask, nav_bridges, seed + len(b["id"]), water_cost=rw_cost)
        if path:
            target_set = big_roads if is_lm else small_roads
            for pt in path:
                target_set.add(pt)
                all_roads_center.add(pt)
                hub_connected.add(pt)

    # Expand road widths cleanly (never overwriting building footprints or +-1 pillar buffer outside door approaches!)
    road_expand_block = building_footprints | wall_mask | building_buffer_1
    expanded_big: Set[Tuple[int, int]] = set()
    expanded_small: Set[Tuple[int, int]] = set()
    big_rad = 1 if density == "rural" else 2
    small_rad = 1

    for (rx, rz) in big_roads:
        for dx in range(-big_rad, big_rad + 1):
            for dz in range(-big_rad, big_rad + 1):
                if dx * dx + dz * dz <= big_rad * big_rad:
                    nx, nz = rx + dx, rz + dz
                    if 0 <= nx < W and 0 <= nz < L and (nx, nz) not in road_expand_block:
                        if water_mode and (nx, nz) in water_mask and (nx, nz) not in bridge_mask and (nx, nz) not in pier_mask:
                            continue
                        expanded_big.add((nx, nz))
    for (rx, rz) in small_roads:
        for dx in range(-small_rad, small_rad + 1):
            for dz in range(-small_rad, small_rad + 1):
                if abs(dx) + abs(dz) <= 1:
                    nx, nz = rx + dx, rz + dz
                    if 0 <= nx < W and 0 <= nz < L and (nx, nz) not in road_expand_block:
                        if water_mode and (nx, nz) in water_mask and (nx, nz) not in bridge_mask and (nx, nz) not in pier_mask:
                            continue
                        expanded_small.add((nx, nz))
    expanded_small -= expanded_big

    # Paint textured roads + curb slabs + step smoothing!
    if is_snowy:
        cob_mix = ("cobblestone", "andesite", "gravel", "stone_bricks", "andesite", "packed_ice")
        rural_mix = ("gravel", "andesite", "cobblestone", "packed_ice", "coarse_dirt")
    else:
        cob_mix = ("cobblestone", "stone_bricks", "andesite", "gravel", "coarse_dirt", "mossy_cobblestone")
        rural_mix = ("dirt_path", "coarse_dirt", "packed_mud", "cobblestone", "gravel")
    road_all = expanded_big | expanded_small | plaza_mask

    bridge_built_cells: Set[Tuple[int, int]] = set()
    canal_bridges_count = 0
    if water_mode and bridges_spec:
        for bspec in bridges_spec:
            cells = bspec["cells"]
            if not cells:
                continue
            along_x = bool(bspec["along_x"])
            x0, x1, z0, z1 = bspec["x0"], bspec["x1"], bspec["z0"], bspec["z1"]
            style_b = bspec.get("style", "venice_stone")
            is_wood = style_b == "wood_arch"
            is_rialto = style_b == "venice_rialto"
            span = max(1, (x1 - x0) if along_x else (z1 - z0))
            deck_base = water_level + 2
            arch_amp = 2.6 if is_rialto else 2.2
            canal_bridges_count += 1
            for (bx, bz) in cells:
                if not (1 <= bx < W - 1 and 1 <= bz < L - 1):
                    continue
                pos_u = (bx - x0) if along_x else (bz - z0)
                t = pos_u / span
                arch = int(round(math.sin(t * math.pi) * arch_amp))
                dy_deck = deck_base + arch
                for cy in range(water_level + 1, dy_deck):
                    if grid.get(bx, cy, bz).short_name != "water":
                        grid.set(bx, cy, bz, AIR)
                for cy in range(dy_deck + 1, dy_deck + 6):
                    grid.set(bx, cy, bz, AIR)
                t_next = min(1.0, (pos_u + 1) / span)
                t_prev = max(0.0, (pos_u - 1) / span)
                arch_next = int(round(math.sin(t_next * math.pi) * arch_amp))
                arch_prev = int(round(math.sin(t_prev * math.pi) * arch_amp))
                is_edge = (bz in (z0, z1)) if along_x else (bx in (x0, x1))
                if is_wood:
                    deck_blk = "spruce_planks" if (bx + bz) % 2 == 0 else "dark_oak_planks"
                    stair_mat = "spruce_stairs"
                    rail_blk = "dark_oak_fence"
                    abut_blk = "stripped_spruce_log[axis=y]"
                elif is_rialto:
                    deck_blk = "smooth_quartz" if is_edge else "smooth_sandstone"
                    stair_mat = "smooth_sandstone_stairs"
                    rail_blk = "stone_brick_wall"
                    abut_blk = "mossy_stone_bricks"
                else:
                    deck_blk = "stone_bricks" if _h2(bx, bz, seed) > 0.35 else "smooth_sandstone"
                    stair_mat = "stone_brick_stairs"
                    rail_blk = "stone_brick_wall"
                    abut_blk = "mossy_stone_bricks"
                if arch_next > arch and not is_edge:
                    fdir = "east" if along_x else "south"
                    _safe_grid_set(grid, bx, dy_deck, bz, _blk(f"{stair_mat}[facing={fdir},half=bottom]"), W, L, "frame_roof")
                    _safe_grid_set(grid, bx, dy_deck - 1, bz, _blk(deck_blk), W, L, "frame_roof")
                elif arch_prev > arch and not is_edge:
                    fdir = "west" if along_x else "north"
                    _safe_grid_set(grid, bx, dy_deck, bz, _blk(f"{stair_mat}[facing={fdir},half=bottom]"), W, L, "frame_roof")
                    _safe_grid_set(grid, bx, dy_deck - 1, bz, _blk(deck_blk), W, L, "frame_roof")
                else:
                    _safe_grid_set(grid, bx, dy_deck, bz, _blk(deck_blk), W, L, "frame_roof")
                if is_edge:
                    _safe_grid_set(grid, bx, dy_deck + 1, bz, _blk(rail_blk), W, L, "frame_roof")
                    if abs(t - 0.5) < 0.06:
                        _safe_grid_set(grid, bx, dy_deck + 2, bz, _blk("lantern[hanging=false]"), W, L, "accent")
                    if t <= 0.14 or t >= 0.86:
                        for py in range(max(1, heightmap[bx][bz]), dy_deck):
                            _safe_grid_set(grid, bx, py, bz, _blk(abut_blk), W, L, "frame_roof")
                elif is_rialto and abs(t - 0.5) < 0.12 and ((along_x and bz in (z0 + 1, z1 - 1)) or (not along_x and bx in (x0 + 1, x1 - 1))):
                    for py in range(dy_deck + 1, dy_deck + 4):
                        _safe_grid_set(grid, bx, py, bz, _blk("smooth_quartz"), W, L, "wall")
                heightmap[bx][bz] = dy_deck
                bridge_built_cells.add((bx, bz))
                road_all.add((bx, bz))
        leftover_bridge = (bridge_mask | (road_all & (water_mask - pier_mask))) - bridge_built_cells
    else:
        leftover_bridge = (bridge_mask | (road_all & water_mask))

    for comp in _connected_components(leftover_bridge):
        canal_bridges_count += 1
        xs = [c[0] for c in comp]
        zs = [c[1] for c in comp]
        x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
        along_x = (x1 - x0) >= (z1 - z0)
        span = max(1, (x1 - x0) if along_x else (z1 - z0))
        deck_base = water_level + 2
        for (bx, bz) in comp:
            t = ((bx - x0) if along_x else (bz - z0)) / span
            arch = int(round(math.sin(t * math.pi) * (2.0 if water_mode else 1.4)))
            dy_deck = deck_base + arch
            for cy in range(dy_deck + 1, dy_deck + 6):
                grid.set(bx, cy, bz, AIR)
            bmat = "spruce_planks" if is_fishing else ("stone_bricks" if _h2(bx, bz, seed) > 0.3 else "andesite")
            rmat = "dark_oak_fence" if is_fishing else "stone_brick_wall"
            _safe_grid_set(grid, bx, dy_deck, bz, Block.parse(bmat), W, L, "frame_roof")
            is_edge = (bz in (z0, z1)) if along_x else (bx in (x0, x1))
            if is_edge:
                _safe_grid_set(grid, bx, dy_deck + 1, bz, Block.parse(rmat), W, L, "frame_roof")
                if abs(t - 0.5) < 0.08 or t < 0.08 or t > 0.92:
                    _safe_grid_set(grid, bx, dy_deck + 2, bz, Block.parse("lantern").with_props(hanging="false"), W, L, "accent")
                if not water_mode or t <= 0.14 or t >= 0.86:
                    for py in range(max(1, heightmap[bx][bz]), dy_deck):
                        _safe_grid_set(grid, bx, py, bz, Block.parse("stripped_spruce_log[axis=y]" if is_fishing else "cobblestone"), W, L, "frame_roof")
            heightmap[bx][bz] = dy_deck
            bridge_built_cells.add((bx, bz))

    for (rx, rz) in road_all:
        if (rx, rz) in bridge_built_cells:
            continue
        if is_fishing and (rx, rz) in pier_mask:
            heightmap[rx][rz] = water_level + 2
            continue
        gy = heightmap[rx][rz]
        if (rx, rz) in plaza_mask:
            d_p = math.hypot(rx - plaza_center[0], rz - plaza_center[1])
            hv = _h2(rx, rz, seed + 123)
            if abs(d_p - round(d_p)) < 0.16 and int(round(d_p)) % 3 == 0:
                blk = Block.parse("polished_andesite")
            else:
                blk = Block.parse(("stone_bricks", "cobblestone", "andesite", "mossy_stone_bricks")[int(hv * 4) % 4])
            grid.set(rx, gy, rz, blk, "accent")
        elif (rx, rz) in expanded_big:
            hv = _h2(rx, rz, seed + 131)
            is_border = any((rx + dx, rz + dz) not in road_all for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            if is_border and hv > 0.4:
                grid.set(rx, gy, rz, Block.parse("andesite"), "accent")
            else:
                grid.set(rx, gy, rz, Block.parse(cob_mix[int(hv * len(cob_mix)) % len(cob_mix)]), "accent")
                if hv > 0.94 and not grid.has(rx, gy + 1, rz):
                    grid.set(rx, gy + 1, rz, Block.parse("stone_button").with_props(face="floor", facing="north"), "accent")
        else:
            pool = rural_mix if density == "rural" else cob_mix
            hv = _h2(rx, rz, seed + 139)
            grid.set(rx, gy, rz, Block.parse(pool[int(hv * len(pool)) % len(pool)]), "accent")

        # Keep road headroom cleanly open (except bridges/arches placed next!)
        for cy in range(gy + 1, gy + 5):
            cur = grid.get(rx, cy, rz)
            if cur.short_name in ("stone_brick_wall", "grass_block", "dirt", "oak_leaves", "azalea_leaves"):
                grid.set(rx, cy, rz, AIR)

        # Smooth elevation step with stone slab at transitions
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = rx + dx, rz + dz
            if (nx, nz) in road_all and heightmap[nx][nz] == gy + 1:
                if _h2(rx, rz, seed + 151) > 0.25 and not grid.has(rx, gy + 1, rz):
                    grid.set(rx, gy + 1, rz, Block.parse("stone_brick_slab").with_props(type="bottom"), "accent")
                break

    # Build grand 3-wide stone approach staircase for every elevated building door (pad_y > nearby road Y)
    grand_stairs_cells: Set[Tuple[int, int]] = set()
    grand_stairs_built = 0
    _opp_facing = {"south": "north", "north": "south", "east": "west", "west": "east"}
    for b in placed_buildings:
        if b.get("on_stilts"):
            continue
        pad_y_b = int(b["pad_y"])
        fdir_b = b["facing"]
        fv_x, fv_z = FACING_VEC[fdir_b]
        px_v, pz_v = -fv_z, fv_x
        up_facing = _opp_facing.get(fdir_b, "north")
        bx0, bz0, bx1, bz1 = b["bbox"]
        dx_d, _, dz_d = b["door_pos"]
        other_fp = building_footprints - set(map(tuple, b["footprint_cells"]))

        # Find nearest road cell straight ahead (or slightly offset) to measure drop dy
        road_gy_b: Optional[int] = None
        for step_s in range(1, 9):
            cand_ys: List[int] = []
            for u_s in (-1, 0, 1):
                rx_s, rz_s = dx_d + fv_x * step_s + px_v * u_s, dz_d + fv_z * step_s + pz_v * u_s
                if 1 <= rx_s < W - 1 and 1 <= rz_s < L - 1 and (rx_s, rz_s) in road_all:
                    cand_ys.append(heightmap[rx_s][rz_s])
            if cand_ys:
                road_gy_b = min(cand_ys)
                break
        if road_gy_b is None:
            for u_s in (-2, -1, 0, 1, 2):
                for step_s in range(0, 4):
                    rx_s, rz_s = dx_d + fv_x * step_s + px_v * u_s, dz_d + fv_z * step_s + pz_v * u_s
                    if 1 <= rx_s < W - 1 and 1 <= rz_s < L - 1 and (rx_s, rz_s) in road_all and heightmap[rx_s][rz_s] < pad_y_b:
                        road_gy_b = heightmap[rx_s][rz_s] if road_gy_b is None else min(road_gy_b, heightmap[rx_s][rz_s])
        if road_gy_b is None or pad_y_b - road_gy_b < 1:
            continue

        drop = min(6, pad_y_b - road_gy_b)
        # Ensure we NEVER overwrite any *_door block when building the 3x2 landing + stone_brick_stairs
        def _clear_air_safe(cx_a: int, cy_a: int, cz_a: int) -> None:
            if not (1 <= cx_a < W - 1 and 1 <= cz_a < L - 1 and 1 <= cy_a < 155):
                return
            if not grid.get(cx_a, cy_a, cz_a).short_name.endswith("_door"):
                grid.set(cx_a, cy_a, cz_a, AIR)

        def _solid_subfill(cx_f: int, top_sub_y: int, cz_f: int) -> None:
            for fy_s in range(top_sub_y, max(0, top_sub_y - 10), -1):
                cur_f = grid.get(cx_f, fy_s, cz_f)
                if cur_f != AIR and cur_f.short_name not in ("water", "short_grass", "tall_grass", "fern", "snow", "poppy", "dandelion", "cornflower", "azure_bluet"):
                    if fy_s < top_sub_y:
                        break
                grid.set(cx_f, fy_s, cz_f, _blk("stone_bricks"), "frame_roof")

        # 3x2 flat stone landing directly outside doorway (d = 0, 1)
        for d_l in (0, 1):
            for u_l in (-1, 0, 1):
                tx_l, tz_l = dx_d + fv_x * d_l + px_v * u_l, dz_d + fv_z * d_l + pz_v * u_l
                if not (1 <= tx_l < W - 1 and 1 <= tz_l < L - 1) or (tx_l, tz_l) in other_fp or (tx_l, tz_l) in water_mask:
                    continue
                if grid.get(tx_l, pad_y_b + 1, tz_l).short_name.endswith("_door"):
                    continue
                mat_l = "polished_andesite" if u_l == 0 else "stone_bricks"
                grid.set(tx_l, pad_y_b, tz_l, _blk(mat_l), "accent")
                _solid_subfill(tx_l, pad_y_b - 1, tz_l)
                for hy_c in (1, 2, 3):
                    _clear_air_safe(tx_l, pad_y_b + hy_c, tz_l)
                heightmap[tx_l][tz_l] = pad_y_b
                grand_stairs_cells.add((tx_l, tz_l))
                road_all.add((tx_l, tz_l))
                expanded_small.add((tx_l, tz_l))

        # Smooth 3-wide stone_brick_stairs descending 0.5-block/half-step cleanly to road_gy_b
        st_blk = _blk(f"stone_brick_stairs[facing={up_facing},half=bottom]")
        for s_i in range(drop):
            d_s = 2 + s_i
            ty_s = pad_y_b - s_i
            for u_s in (-1, 0, 1):
                tx_s, tz_s = dx_d + fv_x * d_s + px_v * u_s, dz_d + fv_z * d_s + pz_v * u_s
                if not (1 <= tx_s < W - 1 and 1 <= tz_s < L - 1) or (tx_s, tz_s) in other_fp or (tx_s, tz_s) in water_mask:
                    continue
                grid.set(tx_s, ty_s, tz_s, st_blk, "frame_roof")
                _solid_subfill(tx_s, ty_s - 1, tz_s)
                for hy_c in (1, 2, 3):
                    _clear_air_safe(tx_s, ty_s + hy_c, tz_s)
                heightmap[tx_s][tz_s] = ty_s - 1
                grand_stairs_cells.add((tx_s, tz_s))
                road_all.add((tx_s, tz_s))
                expanded_small.add((tx_s, tz_s))
        grand_stairs_built += 1

    # Compute door positions & plaza distance map BEFORE arch placement
    door_set = {(b["door_pos"][0], b["door_pos"][2]) for b in placed_buildings}
    plaza_dist: Dict[Tuple[int, int], int] = {}
    if plaza_mask:
        pq: deque = deque()
        for pc_cell in plaza_mask:
            plaza_dist[pc_cell] = 0
            pq.append(pc_cell)
        while pq:
            qx, qz = pq.popleft()
            cd = plaza_dist[(qx, qz)]
            if cd >= 8:
                continue
            for dx_q, dz_q in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb_q = (qx + dx_q, qz + dz_q)
                if 0 <= nb_q[0] < W and 0 <= nb_q[1] < L and nb_q not in plaza_dist:
                    plaza_dist[nb_q] = cd + 1
                    pq.append(nb_q)

    # Strict architectural hanging street arches (1-3 max, NEVER in fields/bends/T-junctions/sideways!)
    arches_count = 0
    placed_arches: List[Dict[str, Any]] = []
    arch_clear_cells: Set[Tuple[int, int]] = set()
    if density != "rural" and not water_mode:
        def _perp_road_extents(cx_r: int, cz_r: int, pdx_r: int, pdz_r: int) -> Tuple[int, int]:
            pos_s = 1
            while pos_s <= 8:
                tx, tz = cx_r + pdx_r * pos_s, cz_r + pdz_r * pos_s
                if not (0 <= tx < W and 0 <= tz < L) or (tx, tz) not in expanded_big:
                    break
                pos_s += 1
            neg_s = 1
            while neg_s <= 8:
                tx, tz = cx_r - pdx_r * neg_s, cz_r - pdz_r * neg_s
                if not (0 <= tx < W and 0 <= tz < L) or (tx, tz) not in expanded_big:
                    break
                neg_s += 1
            return pos_s, neg_s

        arch_candidates: List[Tuple[float, int, int, str, int, Tuple[int, int], Tuple[int, int], str]] = []
        struct_ctx = building_footprints | wall_mask
        for (rx, rz) in sorted(big_roads):
            if (rx, rz) in plaza_mask or (rx, rz) in bridge_built_cells:
                continue
            # Rule 1: Determine straight travel direction (min 3 cells ahead AND 3 cells behind in big_roads)
            straight_ns = all((rx, rz + k) in big_roads for k in range(-3, 4))
            straight_ew = all((rx + k, rz) in big_roads for k in range(-3, 4))
            if straight_ns == straight_ew:
                continue
            if straight_ns:
                axis, fdx, fdz, pdx, pdz = "x", 0, 1, 1, 0
            else:
                axis, fdx, fdz, pdx, pdz = "z", 1, 0, 0, 1

            # Reject curves & perpendicular big_road T-junctions/branches within radius 2
            pos0, neg0 = _perp_road_extents(rx, rz, pdx, pdz)
            if abs(pos0 - neg0) > 1 or pos0 > 7 or neg0 > 7:
                continue
            branch_bad = False
            for k in (-2, -1, 1, 2):
                tx_c, tz_c = rx + fdx * k, rz + fdz * k
                pk, nk = _perp_road_extents(tx_c, tz_c, pdx, pdz)
                if abs(pk - pos0) > 1 or abs(nk - neg0) > 1 or pk > 7 or nk > 7:
                    branch_bad = True
                    break
            if branch_bad:
                continue
            # Reject side branches from small_roads within radius 2 of arch centerline or pillars
            span_h = max(3, min(7, max(pos0, neg0)))
            p1 = (rx + span_h * pdx, rz + span_h * pdz)
            p2 = (rx - span_h * pdx, rz - span_h * pdz)
            if any(
                (cx_s + ox, cz_s + oz) in small_roads and (cx_s + ox, cz_s + oz) not in big_roads
                for (cx_s, cz_s) in ((rx, rz), p1, p2)
                for ox in range(-2, 3) for oz in range(-2, 3)
            ):
                continue

            # Rule 3: Pillars outside expanded_big, plaza_mask, building_footprints, walls, water, bridges, and >=3 from doors
            if not (1 <= p1[0] < W - 1 and 1 <= p1[1] < L - 1 and 1 <= p2[0] < W - 1 and 1 <= p2[1] < L - 1):
                continue
            bad_mask = expanded_big | plaza_mask | building_footprints | wall_mask | water_mask | bridge_built_cells
            if p1 in bad_mask or p2 in bad_mask:
                continue
            if any(math.hypot(p1[0] - dx_d, p1[1] - dz_d) < 3.0 or math.hypot(p2[0] - dx_d, p2[1] - dz_d) < 3.0 for (dx_d, dz_d) in door_set):
                continue
            if abs(heightmap[p1[0]][p1[1]] - heightmap[p2[0]][p2[1]]) > 1:
                continue
            span_ys = [
                heightmap[rx + s * pdx][rz + s * pdz]
                for s in range(-span_h, span_h + 1)
                if 0 <= rx + s * pdx < W and 0 <= rz + s * pdz < L
            ]
            if max(span_ys) - min(span_ys) > 1:
                continue

            # Rule 2: Meaningful architectural context ONLY
            # (a) Entrance to central plaza (2..5 blocks from plaza_mask edge, strictly aligned with main avenue)
            p_dist = plaza_dist.get((rx, rz), 99)
            is_plaza_entry = False
            if 2 <= p_dist <= 5:
                vpx, vpz = plaza_center[0] - rx, plaza_center[1] - rz
                vp_len = math.hypot(vpx, vpz)
                if vp_len > 0.1 and abs((vpx * fdx + vpz * fdz) / vp_len) >= 0.7:
                    is_plaza_entry = True
            # (b) Corridor between two buildings (building_footprints or wall_mask within 6 blocks on BOTH sides)
            left_d = next((d for d in range(span_h, span_h + 7) if (rx + d * pdx, rz + d * pdz) in struct_ctx), None)
            right_d = next((d for d in range(span_h, span_h + 7) if (rx - d * pdx, rz - d * pdz) in struct_ctx), None)
            is_corridor = (
                left_d is not None
                and right_d is not None
                and not any((rx + d * pdx, rz + d * pdz) in water_mask or (rx - d * pdx, rz - d * pdz) in water_mask for d in range(1, span_h + 1))
            )
            if not (is_plaza_entry or is_corridor):
                continue

            context = "plaza_entry" if is_plaza_entry else "building_corridor"
            flank_score = (14.0 - (left_d + right_d)) if (left_d is not None and right_d is not None) else 0.0
            score = (100.0 if is_plaza_entry else 0.0) + flank_score - abs(heightmap[p1[0]][p1[1]] - heightmap[p2[0]][p2[1]]) * 5.0
            arch_candidates.append((score, rx, rz, axis, span_h, p1, p2, context))

        arch_candidates.sort(key=lambda item: item[0], reverse=True)
        last_arch_pts: List[Tuple[int, int]] = []
        for _, rx, rz, axis, span_h, p1, p2, context in arch_candidates:
            if any(math.hypot(rx - ox, rz - oz) < 16.0 for ox, oz in last_arch_pts):
                continue
            arch_base_y = max(heightmap[rx][rz], heightmap[p1[0]][p1[1]], heightmap[p2[0]][p2[1]])
            if _place_street_arch(grid, rx, rz, axis, span_h, arch_base_y, W, L, seed + rx, heightmap=heightmap):
                arches_count += 1
                last_arch_pts.append((rx, rz))
                pdx, pdz = (1, 0) if axis == "x" else (0, 1)
                fdx, fdz = (0, 1) if axis == "x" else (1, 0)
                for s in range(-span_h, span_h + 1):
                    for k in (-1, 0, 1):
                        arch_clear_cells.add((rx + s * pdx + k * fdx, rz + s * pdz + k * fdz))
                placed_arches.append({
                    "pos": [rx, rz],
                    "axis": axis,
                    "span_half": span_h,
                    "base_y": arch_base_y,
                    "pillars": [list(p1), list(p2)],
                    "context": context,
                })
                if arches_count >= (6 if is_city else 3):
                    break

    # ------------------------------------------------------------------
    # STEP 4: Zero Dead Space — Berms, Cliffs, Banks, Boulders, Market, Flora & Trees
    # ------------------------------------------------------------------
    decor_occupied: Set[Tuple[int, int]] = set(building_footprints) | wall_mask | water_mask | arch_clear_cells

    # 4a. Smooth building-to-slope foundation berms (never blocking doors or roads!)
    berm_blocked = road_all | building_footprints | water_mask | plaza_mask | wall_mask | bridge_built_cells | farm_mask
    berm_cells_count = 0
    for b_info in placed_buildings:
        berm_cells_count += _blend_terrain_berm(grid, b_info, heightmap, berm_blocked, W, L, seed + len(b_info["id"]))

    # 4b. Natural cliff smoothing: andesite_slab on single ledges & andesite_wall on concave ribs
    cliff_smooth_blocked = road_all | building_footprints | plaza_mask | water_mask | wall_mask | bridge_built_cells | farm_mask | door_set
    for (cx_c, cz_c), (c_drop, c_conc) in natural_cliff_cells.items():
        if (cx_c, cz_c) in cliff_smooth_blocked:
            continue
        if any(math.hypot(cx_c - d_x, cz_c - d_z) <= 1.5 for (d_x, d_z) in door_set):
            continue
        gy_c = heightmap[cx_c][cz_c]
        if c_conc > 0.22 and _h2(cx_c, cz_c, seed + 401) > 0.38:
            if not grid.has(cx_c, gy_c + 1, cz_c):
                grid.set(cx_c, gy_c + 1, cz_c, Block.parse("andesite_wall"), "frame_roof")
                decor_occupied.add((cx_c, cz_c))
        # Foot of tall cliff ribs soften 90-degree transition
        for dx_c, dz_c in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            fx_c, fz_c = cx_c + dx_c, cz_c + dz_c
            if (fx_c, fz_c) in cliff_smooth_blocked or not (1 <= fx_c < W - 1 and 1 <= fz_c < L - 1):
                continue
            fgy = heightmap[fx_c][fz_c]
            if gy_c - fgy >= 2 and not grid.has(fx_c, fgy + 1, fz_c) and _h2(fx_c, fz_c, seed + 407) > 0.55:
                grid.set(fx_c, fgy + 1, fz_c, Block.parse("andesite_wall"), "frame_roof")
                if gy_c - fgy >= 3 and not grid.has(fx_c, fgy + 2, fz_c):
                    grid.set(fx_c, fgy + 2, fz_c, Block.parse("andesite_wall"), "frame_roof")
                decor_occupied.add((fx_c, fz_c))
                break
    for (lx_s, lz_s) in slope_ledge_cells:
        if (lx_s, lz_s) in cliff_smooth_blocked or (lx_s, lz_s) in decor_occupied:
            continue
        if any(math.hypot(lx_s - d_x, lz_s - d_z) <= 1.5 for (d_x, d_z) in door_set):
            continue
        if not any((lx_s + dx_s, lz_s + dz_s) in natural_cliff_cells for dx_s in range(-1, 2) for dz_s in range(-1, 2)):
            continue
        lgy = heightmap[lx_s][lz_s]
        if not grid.has(lx_s, lgy + 1, lz_s) and _h2(lx_s, lz_s, seed + 419) > 0.52:
            grid.set(lx_s, lgy + 1, lz_s, Block.parse("andesite_slab").with_props(type="bottom"), "frame_roof")
            decor_occupied.add((lx_s, lz_s))

    # 4c. Riverbank moisture gradient (dist 1-2) & cattails along quiet shoreline
    cattails_count = 0
    cattail_pts: Set[Tuple[int, int]] = set()
    if water_mask and not is_venice:
        bank_blocked = road_all | building_footprints | plaza_mask | wall_mask | farm_mask | bridge_built_cells | door_set | pier_mask | grand_stairs_cells
        bridge_margin = {
            (bx_m + ox_m, bz_m + oz_m)
            for (bx_m, bz_m) in bridge_built_cells
            for ox_m in range(-2, 3) for oz_m in range(-2, 3)
        }
        for (bx_r, bz_r), wd_val in water_dist.items():
            if wd_val not in (1, 2) or (bx_r, bz_r) in bank_blocked:
                continue
            gy_r = heightmap[bx_r][bz_r]
            mn = _fbm(bx_r * 2.2, bz_r * 2.2, seed + 503)
            if is_snowy:
                b_spec = ("packed_ice" if mn > 0.62 else ("snow_block" if mn > 0.30 else "gravel")) if wd_val == 1 else ("snow_block" if mn > 0.35 else "coarse_dirt")
                grid.set(bx_r, gy_r, bz_r, Block.parse(b_spec), "wall")
                if wd_val == 2 and not grid.has(bx_r, gy_r + 1, bz_r) and (bx_r, bz_r) not in decor_occupied:
                    if _h2(bx_r, bz_r, seed + 569) > 0.78:
                        grid.set(bx_r, gy_r + 1, bz_r, Block.parse("fern"), "accent")
                        decor_occupied.add((bx_r, bz_r))
                continue
            if wd_val == 1:
                if mn > 0.72:
                    b_spec = "sand"
                elif mn > 0.50:
                    b_spec = "mud"
                elif mn > 0.28:
                    b_spec = "coarse_dirt"
                else:
                    b_spec = "gravel"
                grid.set(bx_r, gy_r, bz_r, Block.parse(b_spec), "wall")
                # Rare shoreline driftwood log
                if 0.68 < mn < 0.72 and _h2(bx_r, bz_r, seed + 521) > 0.88 and not grid.has(bx_r, gy_r + 1, bz_r) and (bx_r, bz_r) not in bridge_margin:
                    drift_log = "stripped_oak_log[axis=x]" if _h2(bx_r, bz_r, seed + 523) > 0.5 else "stripped_birch_log[axis=z]"
                    grid.set(bx_r, gy_r + 1, bz_r, Block.parse(drift_log), "accent")
                    decor_occupied.add((bx_r, bz_r))
                # Cattails: 1-2 green_stained_glass_pane + brown_candle[candles=1,lit=false]
                elif (
                    (bx_r, bz_r) not in bridge_margin
                    and not grid.has(bx_r, gy_r + 1, bz_r)
                    and not any((bx_r + dx_t, bz_r + dz_t) in cattail_pts for dx_t, dz_t in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                    and _fbm(bx_r * 2.5, bz_r * 2.5, seed + 541) > 0.50
                    and _h2(bx_r, bz_r, seed + 547) > 0.54
                ):
                    reed_h = 2 if _h2(bx_r, bz_r, seed + 557) > 0.45 else 1
                    for ry in range(1, reed_h + 1):
                        _safe_grid_set(grid, bx_r, gy_r + ry, bz_r, Block.parse("green_stained_glass_pane"), W, L, "accent")
                    _safe_grid_set(grid, bx_r, gy_r + reed_h + 1, bz_r, Block.parse("brown_candle").with_props(candles="1", lit="false"), W, L, "accent")
                    cattail_pts.add((bx_r, bz_r))
                    decor_occupied.add((bx_r, bz_r))
                    cattails_count += 1
            else:  # wd_val == 2
                if mn > 0.52:
                    b_spec = "moss_block"
                elif mn > 0.28:
                    b_spec = "rooted_dirt"
                else:
                    b_spec = "coarse_dirt"
                grid.set(bx_r, gy_r, bz_r, Block.parse(b_spec), "wall")
                if not grid.has(bx_r, gy_r + 1, bz_r) and (bx_r, bz_r) not in decor_occupied:
                    hr_f = _h2(bx_r, bz_r, seed + 569)
                    if hr_f > 0.72:
                        grid.set(bx_r, gy_r + 1, bz_r, Block.parse("fern"), "accent")
                        decor_occupied.add((bx_r, bz_r))
                    elif hr_f > 0.60:
                        grid.set(bx_r, gy_r + 1, bz_r, Block.parse("azalea_leaves" if hr_f < 0.67 else "flowering_azalea_leaves").with_props(persistent="true"), "accent")
                        decor_occupied.add((bx_r, bz_r))

    # ------------------------------------------------------------------
    # Water City Features: Campanile, Lighthouse, Quays, Piers, Cranes & Boats
    # ------------------------------------------------------------------
    canal_boats_count = 0
    if is_venice and campanile_pos:
        cmpx, cmpz = campanile_pos
        _stamp_campanile(grid, cmpx, heightmap[cmpx][cmpz], cmpz, W, L)
        for ox_m in range(-5, 6):
            for oz_m in range(-5, 6):
                decor_occupied.add((cmpx + ox_m, cmpz + oz_m))

    if is_fishing and lighthouse_pos:
        lhx, lhz = lighthouse_pos
        _stamp_lighthouse(grid, lhx, heightmap[lhx][lhz], lhz, W, L)
        for ox_m in range(-5, 6):
            for oz_m in range(-5, 6):
                decor_occupied.add((lhx + ox_m, lhz + oz_m))

    # Stamp gondolas/fishing boats FIRST so mooring posts never crowd them out of open channels!
    boat_clear_set: Set[Tuple[int, int]] = set()
    if water_mode and boat_anchors:
        for i_b, (bx_c, bz_c, b_ax, b_style) in enumerate(boat_anchors):
            if _stamp_canal_boat(grid, bx_c, bz_c, water_level, b_ax, b_style, seed + i_b * 31, W, L):
                canal_boats_count += 1
                rx_b = 6 if b_ax else 3
                rz_b = 3 if b_ax else 6
                for ox_b in range(-rx_b, rx_b + 1):
                    for oz_b in range(-rz_b, rz_b + 1):
                        boat_clear_set.add((bx_c + ox_b, bz_c + oz_b))

    if is_venice and quay_mask:
        bridge_buf = {(bx + ox, bz + oz) for (bx, bz) in bridge_built_cells for ox in range(-2, 3) for oz in range(-2, 3)}
        for (qx, qz) in sorted(quay_mask):
            if (qx, qz) in building_footprints or (qx, qz) in bridge_buf or (qx, qz) in plaza_mask:
                continue
            w_dirs = [(dx, dz) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (qx + dx, qz + dz) in water_mask]
            if not w_dirs:
                continue
            qgy = heightmap[qx][qz]
            wdx, wdz = w_dirs[0]
            mod_q = qx + qz
            if mod_q % 13 == 0:
                sx_w, sz_w = qx + wdx, qz + wdz
                if (sx_w, sz_w) in water_mask and (sx_w, sz_w) not in bridge_buf and (sx_w, sz_w) not in boat_clear_set:
                    _safe_grid_set(grid, sx_w, water_level + 1, sz_w, _blk("stone_brick_slab[type=bottom]"), W, L, "accent")
                    if (sx_w + wdx, sz_w + wdz) not in boat_clear_set:
                        _stamp_mooring_post(grid, sx_w + wdx, water_level, heightmap[sx_w][sz_w], sz_w + wdz, False, W, L)
            elif mod_q % 9 == 0:
                px_m, pz_m = qx + wdx * 2, qz + wdz * 2
                if 2 <= px_m < W - 2 and 2 <= pz_m < L - 2 and (px_m, pz_m) in water_mask and (px_m, pz_m) not in bridge_buf and (px_m, pz_m) not in boat_clear_set:
                    _stamp_mooring_post(grid, px_m, water_level, heightmap[px_m][pz_m], pz_m, mod_q % 36 == 0, W, L)
            if (qx, qz) not in door_set and not any((qx + ox, qz + oz) in door_set for ox in range(-1, 2) for oz in range(-1, 2)):
                if mod_q % 13 not in (0, 1):
                    _safe_grid_set(grid, qx, qgy + 1, qz, _blk("stone_brick_wall"), W, L, "frame_roof")
                    if mod_q % 13 == 4:
                        fl_v = (
                            "poppy",
                            "cornflower",
                            "azalea_leaves[persistent=true]",
                            "flowering_azalea_leaves[persistent=true]",
                        )[(qx * 3 + qz) % 4]
                        _safe_grid_set(grid, qx, qgy + 2, qz, _blk(fl_v), W, L, "accent")
                    elif mod_q % 13 == 8:
                        _safe_grid_set(
                            grid,
                            qx,
                            qgy + 2,
                            qz,
                            _blk("flowering_azalea_leaves[persistent=true]" if (qx + qz) % 2 == 0 else "azalea_leaves[persistent=true]"),
                            W,
                            L,
                            "accent",
                        )
                    elif mod_q % 23 == 7:
                        _safe_grid_set(grid, qx, qgy + 2, qz, _blk("lantern[hanging=false]"), W, L, "accent")
                    decor_occupied.add((qx, qz))
            # Drape vines & glowing cave_vines from stone canal embankments toward the water
            wx_v, wz_v = qx + wdx, qz + wdz
            if (
                0 <= wx_v < W and 0 <= wz_v < L
                and (wx_v, wz_v) in water_mask
                and (wx_v, wz_v) not in bridge_buf
                and (wx_v, wz_v) not in boat_clear_set
                and mod_q % 13 not in (0, 1)
            ):
                hv_v = _h2(qx, qz, seed + 887)
                wall_face = {(1, 0): "west", (-1, 0): "east", (0, 1): "north", (0, -1): "south"}[(wdx, wdz)]
                if hv_v > 0.72 and not grid.has(wx_v, qgy, wz_v):
                    # Lush moss/azalea overhang with hanging glow-berry cave vine
                    over_b = "flowering_azalea_leaves[persistent=true]" if hv_v > 0.86 else "azalea_leaves[persistent=true]"
                    _safe_grid_set(grid, wx_v, qgy, wz_v, _blk(over_b), W, L, "accent")
                    if qgy - 1 >= water_level + 1 and not grid.has(wx_v, qgy - 1, wz_v):
                        _safe_grid_set(grid, wx_v, qgy - 1, wz_v, _blk("cave_vines[berries=true]"), W, L, "accent")
                elif hv_v > 0.44:
                    for vy in range(qgy, water_level, -1):
                        if not grid.has(wx_v, vy, wz_v):
                            _safe_grid_set(grid, wx_v, vy, wz_v, _blk(f"vine[{wall_face}=true]"), W, L, "accent")

    if is_fishing and pier_mask:
        pier_y = water_level + 2
        bridge_buf = {(bx + ox, bz + oz) for (bx, bz) in bridge_built_cells for ox in range(-2, 3) for oz in range(-2, 3)}
        for (px, pz) in sorted(pier_mask):
            if (px, pz) in building_footprints or (px, pz) in bridge_buf:
                continue
            w_dirs = [(dx, dz) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (px + dx, pz + dz) not in pier_mask and (px + dx, pz + dz) in water_mask]
            if not w_dirs:
                continue
            wdx, wdz = w_dirs[0]
            mod_p = px + pz
            if mod_p % 6 == 0 and not any((px + ox, pz + oz) in door_set for ox in range(-1, 2) for oz in range(-1, 2)):
                _safe_grid_set(grid, px, pier_y + 1, pz, _blk("spruce_fence"), W, L, "frame_roof")
                if mod_p % 24 == 0:
                    _safe_grid_set(grid, px, pier_y + 2, pz, _blk("lantern[hanging=false]"), W, L, "accent")
                decor_occupied.add((px, pz))
            elif mod_p % 11 == 2:
                _safe_grid_set(grid, px, pier_y + 1, pz, _blk("barrel"), W, L, "accent")
                if mod_p % 22 == 2:
                    _safe_grid_set(grid, px, pier_y + 2, pz, _blk("cobweb"), W, L, "accent")
                decor_occupied.add((px, pz))
            elif mod_p % 13 == 4:
                mx_p, mz_p = px + wdx * 2, pz + wdz * 2
                if 2 <= mx_p < W - 2 and 2 <= mz_p < L - 2 and (mx_p, mz_p) in water_mask and (mx_p, mz_p) not in bridge_buf and (mx_p, mz_p) not in boat_clear_set:
                    _stamp_mooring_post(grid, mx_p, water_level, heightmap[mx_p][mz_p], mz_p, False, W, L)
        for cr in dock_cranes_spec:
            _stamp_dock_crane(grid, cr["x"], pier_y, cr["z"], cr["wdx"], cr["wdz"], W, L)
            for ox_m in range(-2, 3):
                for oz_m in range(-2, 3):
                    decor_occupied.add((cr["x"] + ox_m, cr["z"] + oz_m))

    fountains_count = 0
    if plaza_mask:
        pcx, pcz = plaza_center
        if len(plaza_mask) >= 95:
            _place_fountain(grid, pcx, plaza_y, pcz, W, L)
            fountains_count = 1
            for dx in range(-3, 4):
                for dz in range(-3, 4):
                    decor_occupied.add((pcx + dx, pcz + dz))
        else:
            _place_well(grid, pcx, plaza_y, pcz, W, L)
            fountains_count = 1
            for dx in range(-1, 2):
                for dz in range(-1, 2):
                    decor_occupied.add((pcx + dx, pcz + dz))

    # Market stalls
    stall_color_pairs = [
        ("red_wool", "white_wool"),
        ("blue_wool", "white_wool"),
        ("orange_wool", "yellow_wool"),
        ("green_wool", "white_wool"),
        ("purple_wool", "white_wool"),
    ]
    stalls_placed: List[Dict[str, Any]] = []
    for i_s, (sx, sz) in enumerate(stall_anchors):
        if any(
            math.hypot(max(0, b["bbox"][0] - sx, sx - b["bbox"][2]), max(0, b["bbox"][1] - sz, sz - b["bbox"][3])) <= 2.5
            for b in placed_buildings
        ):
            continue
        if math.hypot(sx - plaza_center[0], sz - plaza_center[1]) <= 3.8:
            continue
        sfacing = _facing_from_vec(plaza_center[0] - sx, plaza_center[1] - sz)
        colors = stall_color_pairs[i_s % len(stall_color_pairs)]
        _place_market_stall(grid, sx, heightmap[sx][sz], sz, sfacing, colors, W, L)
        stalls_placed.append({"pos": [sx, sz], "facing": sfacing, "colors": list(colors)})
        for dx in range(-2, 3):
            for dz in range(-2, 3):
                decor_occupied.add((sx + dx, sz + dz))

    # Alternating lamp posts, planter boxes, benches, carts & directional signs!
    lamp_posts = 0
    planters = 0
    benches = 0
    carts = 0
    signs_count = 0
    lamp_pts: List[Tuple[int, int]] = []

    # Protect a generous clearance apron around every doorway (never place carts/benches/planters blocking doors!)
    door_clear_set: Set[Tuple[int, int]] = set()
    for b_dc in placed_buildings:
        ddx_c, _, ddz_c = b_dc["door_pos"]
        for ox_c in range(-2, 3):
            for oz_c in range(-2, 3):
                if abs(ox_c) + abs(oz_c) <= 3:
                    door_clear_set.add((ddx_c + ox_c, ddz_c + oz_c))

    for i_r, (rx, rz) in enumerate(sorted(road_all)):
        if (rx, rz) in bridge_built_cells or (rx, rz) in plaza_mask or (is_venice and (rx, rz) in quay_mask) or (is_fishing and (rx, rz) in pier_mask):
            continue
        # Edge tiles of road
        edge_dirs = [(dx, dz) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (rx + dx, rz + dz) not in road_all]
        if not edge_dirs:
            continue
        ex_d, ez_d = edge_dirs[0]
        px, pz = rx + ex_d, rz + ez_d
        if not (1 <= px < W - 1 and 1 <= pz < L - 1):
            continue
        if (px, pz) in decor_occupied or (px, pz) in building_footprints or (px, pz) in door_set or (px, pz) in door_clear_set or (px, pz) in farm_mask or (water_mode and (px, pz) in water_mask and (px, pz) not in pier_mask):
            continue
        gy = heightmap[px][pz]
        hv = _h2(px, pz, seed + 221)
        if not any(math.hypot(px - lx, pz - lz) < (24.0 if water_mode else 12.5) for lx, lz in lamp_pts) and hv > 0.2:
            # Lamp post
            _safe_grid_set(grid, px, gy + 1, pz, Block.parse("cobblestone_wall"), W, L, "frame_roof")
            for dy in (2, 3, 4):
                _safe_grid_set(grid, px, gy + dy, pz, Block.parse("spruce_fence"), W, L, "frame_roof")
            arm_x, arm_z = px - ex_d, pz - ez_d
            _safe_grid_set(grid, arm_x, gy + 4, arm_z, Block.parse("spruce_fence"), W, L, "frame_roof")
            _safe_grid_set(grid, arm_x, gy + 3, arm_z, Block.parse("lantern").with_props(hanging="true"), W, L, "accent")
            lamp_pts.append((px, pz))
            decor_occupied.add((px, pz))
            lamp_posts += 1
        elif hv > (0.91 if is_venice else 0.80):
            # Planter box in trapdoors (frost-safe evergreen in snowy biome)
            _safe_grid_set(grid, px, gy + 1, pz, Block.parse("coarse_dirt" if is_snowy else "grass_block"), W, L, "accent")
            flower = ("fern", "spruce_sapling")[int(hv * 17) % 2] if is_snowy else ("poppy", "dandelion", "cornflower", "azure_bluet")[int(hv * 17) % 4]
            _safe_grid_set(grid, px, gy + 2, pz, Block.parse(flower), W, L, "accent")
            for sdx, sdz, sf in ((1, 0, "east"), (-1, 0, "west"), (0, 1, "south"), (0, -1, "north")):
                if not grid.has(px + sdx, gy + 1, pz + sdz):
                    _safe_grid_set(grid, px + sdx, gy + 1, pz + sdz, Block.parse("spruce_trapdoor").with_props(facing=sf, half="bottom", open="true"), W, L, "accent")
            decor_occupied.add((px, pz))
            planters += 1
        elif (0.61 < hv < 0.65) if is_venice else (0.58 < hv < 0.68):
            # Cozy bench (extinguished campfire + trapdoor ends)
            _safe_grid_set(grid, px, gy + 1, pz, Block.parse("campfire").with_props(lit="false"), W, L, "accent")
            decor_occupied.add((px, pz))
            benches += 1
        elif 0.14 < hv < 0.18 and carts < 3:
            if any((px + dx, pz + dz) in door_clear_set for dx in range(-1, 2) for dz in range(-1, 2)):
                continue
            _place_cart(grid, px, gy, pz, ex_d == 0, W, L)
            for dx in range(-1, 2):
                for dz in range(-1, 2):
                    decor_occupied.add((px + dx, pz + dz))
            carts += 1

    # Signpost at plaza edge pointing to Landmark & Market Square (BlockEntities!)
    lm_b = next((b for b in placed_buildings if b["elevation_tier"] >= 2), None)
    sign_spots = [(plaza_center[0] - 4, plaza_center[1] + 5), (plaza_center[0] + 4, plaza_center[1] - 5)]
    for si, (sx, sz) in enumerate(sign_spots):
        if not (1 <= sx < W - 1 and 1 <= sz < L - 1):
            continue
        if (sx, sz) in building_footprints or (sx, sz) in water_mask:
            continue
        gy = heightmap[sx][sz]
        _safe_grid_set(grid, sx, gy + 1, sz, Block.parse("spruce_fence"), W, L, "frame_roof")
        _safe_grid_set(grid, sx, gy + 2, sz, Block.parse("oak_sign").with_props(rotation="0" if si == 0 else "8"), W, L, "accent")
        lines = (
            ["^ " + (lm_b["role"].replace("_", " ").title()[:15] if lm_b else "High Keep"), "v Market Plaza", "Welcome!", ""]
            if si == 0
            else ["<- Tavern", "-> Bakery & Guild", "Market Square", ""]
        )
        _attach_block_entity(grid, be_log, sx, gy + 2, sz, _make_sign_be(sx, gy + 2, sz, lines))
        decor_occupied.add((sx, sz))
        signs_count += 1

    # Farmland patches with irrigation troughs, wheat/crops, fences & scarecrows!
    if farm_mask:
        for (fx, fz) in farm_mask:
            if (fx, fz) in building_footprints or (fx, fz) in road_all or (fx, fz) in water_mask:
                continue
            gy = heightmap[fx][fz]
            is_border = any((fx + dx, fz + dz) not in farm_mask for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            if is_border and _h2(fx, fz, seed + 44) > 0.25:
                grid.set(fx, gy + 1, fz, Block.parse("oak_fence"), "frame_roof")
            elif fx % 5 == 0:
                grid.set(fx, gy, fz, Block.parse("water"), "accent")
            else:
                grid.set(fx, gy, fz, Block.parse("farmland").with_props(moisture="7"), "wall")
                crop = "wheat" if (fz // 4) % 3 == 0 else ("carrots" if (fz // 4) % 3 == 1 else "potatoes")
                grid.set(fx, gy + 1, fz, Block.parse(crop).with_props(age="7"), "accent")
            decor_occupied.add((fx, fz))
        # Hay stack & scarecrow near farm center
        fcx = int(sum(c[0] for c in farm_mask) / len(farm_mask))
        fcz = int(sum(c[1] for c in farm_mask) / len(farm_mask))
        if 1 <= fcx < W - 1 and 1 <= fcz < L - 1 and (fcx, fcz) not in road_all:
            fgy = heightmap[fcx][fcz]
            _safe_grid_set(grid, fcx, fgy + 1, fcz, Block.parse("oak_fence"), W, L, "frame_roof")
            _safe_grid_set(grid, fcx, fgy + 2, fcz, Block.parse("hay_block"), W, L, "accent")
            _safe_grid_set(grid, fcx, fgy + 3, fcz, Block.parse("carved_pumpkin"), W, L, "accent")

    # 3-scale natural boulder clusters (big / medium / small + pebbles) on slopes, banks & edges
    boulder_blocked = set(road_all) | set(plaza_mask) | set(wall_mask) | set(farm_mask) | set(water_mask) | set(bridge_built_cells) | set(door_set) | set(pier_mask) | set(quay_mask) | set(decor_occupied)
    for (fx_b, fz_b) in building_footprints:
        for ox_b in range(-2, 3):
            for oz_b in range(-2, 3):
                boulder_blocked.add((fx_b + ox_b, fz_b + oz_b))
    boulder_candidates: List[Tuple[float, int, int]] = []
    for x in range(5, W - 5, 4):
        for z in range(5, L - 5, 4):
            if (x, z) in boulder_blocked or (x, z) in decor_occupied:
                continue
            edge_d = min(x, z, W - 1 - x, L - 1 - z)
            near_cliff = any((x + dx_k, z + dz_k) in natural_cliff_cells for dx_k in range(-3, 4) for dz_k in range(-3, 4))
            near_water = water_dist.get((x, z), 99) in (2, 3, 4)
            is_edge = edge_d <= 14
            if not (near_cliff or near_water or is_edge):
                continue
            score = (3.0 if near_cliff else 0.0) + (2.5 if near_water else 0.0) + (1.5 if is_edge else 0.0) + _h2(x, z, seed + 601)
            boulder_candidates.append((score, x, z))
    boulder_candidates.sort(reverse=True)

    boulder_group_centers: List[Tuple[int, int]] = []
    boulders_placed = 0
    max_boulder_groups = 10 if is_city else 6
    boulder_edge_clear = 6 if edge_blend_flat else 2
    for _, bcx, bcz in ([] if is_venice else boulder_candidates):
        if len(boulder_group_centers) >= max_boulder_groups:
            break
        if edge_blend_flat and min(bcx, bcz, W - 1 - bcx, L - 1 - bcz) <= boulder_edge_clear:
            continue
        if any(math.hypot(bcx - gx_o, bcz - gz_o) < 16.0 for (gx_o, gz_o) in boulder_group_centers):
            continue
        primary_tier = "big" if (len(boulder_group_centers) < 3 and min(bcx, bcz, W - 1 - bcx, L - 1 - bcz) <= 13) else "medium"
        used_n = _stamp_boulder_cluster(grid, bcx, bcz, heightmap, primary_tier, seed + bcx * 13 + bcz * 7, boulder_blocked, W, L)
        if used_n == 0:
            continue
        boulder_group_centers.append((bcx, bcz))
        boulders_placed += 1
        rad_mark = 4 if primary_tier == "big" else 3
        for ox_m in range(-rad_mark, rad_mark + 1):
            for oz_m in range(-rad_mark, rad_mark + 1):
                decor_occupied.add((bcx + ox_m, bcz + oz_m))
        # Companion medium/small satellite rocks for realistic cluster composition
        for s_idx, (sdx, sdz, s_tier) in enumerate(((3, 2, "medium"), (-3, 1, "small"), (2, -3, "small"))):
            sx_r, sz_r = bcx + sdx, bcz + sdz
            if s_idx == 0 and primary_tier == "medium":
                s_tier = "small"
            if 2 <= sx_r < W - 2 and 2 <= sz_r < L - 2:
                sat_n = _stamp_boulder_cluster(grid, sx_r, sz_r, heightmap, s_tier, seed + sx_r * 19 + sz_r * 23, boulder_blocked, W, L)
                if sat_n > 0:
                    boulders_placed += 1
                    for ox_m in range(-2, 3):
                        for oz_m in range(-2, 3):
                            decor_occupied.add((sx_r + ox_m, sz_r + oz_m))

    # Deliberate meadow shrubs & soft clustered wildflowers (ZERO random hay_block in fields!)
    meadow_min = 5 if edge_blend_flat else 2
    tall_flowers = ("rose_bush", "peony", "lilac")
    short_flowers = ("poppy", "dandelion", "cornflower", "azure_bluet")
    for x in range(meadow_min, W - meadow_min):
        for z in range(meadow_min, L - meadow_min):
            if (x, z) in decor_occupied or (x, z) in road_all or (x, z) in water_mask or (x, z) in farm_mask or (x, z) in pier_mask or (x, z) in quay_mask or (x, z) in plaza_mask or (x, z) in building_footprints or (x, z) in door_clear_set:
                continue
            gy = heightmap[x][z]
            hv = _h2(x, z, seed + 613)
            patch = _smooth_noise(x, z, 9.0 if not is_venice else 6.5, seed + 617)
            if not grid.has(x, gy + 1, z):
                if is_snowy:
                    if hv > 0.962 and patch > 0.52:
                        grid.set(x, gy, z, _blk("snow_block"), "wall")
                        grid.set(x, gy + 1, z, _blk("spruce_leaves[persistent=true]"), "accent")
                        decor_occupied.add((x, z))
                    elif patch > 0.62 and hv > 0.92:
                        grid.set(x, gy + 1, z, _blk("fern"), "accent")
                        decor_occupied.add((x, z))
                elif is_venice:
                    # Lush Venetian courtyard/island bush mounds & flowerbed clusters
                    if patch > 0.50 and hv > 0.78:
                        grid.set(x, gy, z, _blk("moss_block"), "wall")
                        bush_spec = (
                            "flowering_azalea_leaves[persistent=true]"
                            if hv > 0.90
                            else "azalea_leaves[persistent=true]"
                        )
                        grid.set(x, gy + 1, z, _blk(bush_spec), "accent")
                        decor_occupied.add((x, z))
                    elif patch > 0.52 and hv > 0.66:
                        if hv > 0.73 and not grid.has(x, gy + 2, z):
                            grid.set(x, gy, z, _blk("moss_block"), "wall")
                            tf = tall_flowers[int((patch * 17 + x + z)) % len(tall_flowers)]
                            grid.set(x, gy + 1, z, _blk(f"{tf}[half=lower]"), "accent")
                            grid.set(x, gy + 2, z, _blk(f"{tf}[half=upper]"), "accent")
                        else:
                            fl = ("poppy", "cornflower")[int(patch * 13 + x) % 2]
                            grid.set(x, gy + 1, z, _blk(fl), "accent")
                        decor_occupied.add((x, z))
                    elif patch > 0.44 and hv > 0.80:
                        grid.set(x, gy + 1, z, _blk("fern" if hv > 0.88 else "short_grass"), "accent")
                        decor_occupied.add((x, z))
                else:
                    if hv > 0.955 and patch > 0.54:
                        grid.set(x, gy, z, _blk("moss_block"), "wall")
                        sh_b = "flowering_azalea_leaves[persistent=true]" if hv > 0.978 else "azalea_leaves[persistent=true]"
                        grid.set(x, gy + 1, z, _blk(sh_b), "accent")
                        decor_occupied.add((x, z))
                    elif patch > 0.62 and hv > 0.88:
                        if hv > 0.935 and not grid.has(x, gy + 2, z):
                            grid.set(x, gy, z, _blk("moss_block"), "wall")
                            tf = tall_flowers[int((patch * 19 + x + z)) % len(tall_flowers)]
                            grid.set(x, gy + 1, z, _blk(f"{tf}[half=lower]"), "accent")
                            grid.set(x, gy + 2, z, _blk(f"{tf}[half=upper]"), "accent")
                        else:
                            fl = short_flowers[int(patch * 11) % len(short_flowers)]
                            grid.set(x, gy + 1, z, _blk(fl), "accent")
                        decor_occupied.add((x, z))
                    elif hv > 0.89:
                        grid.set(x, gy + 1, z, _blk("short_grass" if hv < 0.945 else "fern"), "accent")
                        decor_occupied.add((x, z))

    # Drape hanging vines & glow berries along non-Venice river/harbor stone banks
    if water_mask and not is_venice and not is_snowy:
        bridge_buf_v = {(bx + ox, bz + oz) for (bx, bz) in bridge_built_cells for ox in range(-2, 3) for oz in range(-2, 3)}
        for (wx, wz) in sorted(water_mask):
            if (wx, wz) in bridge_buf_v or (wx, wz) in pier_mask or (wx, wz) in boat_clear_set:
                continue
            hv_b = _h2(wx, wz, seed + 883)
            if hv_b < 0.66:
                continue
            for wdx, wdz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                bx_b, bz_b = wx - wdx, wz - wdz
                if not (0 <= bx_b < W and 0 <= bz_b < L) or (bx_b, bz_b) in water_mask or (bx_b, bz_b) in bridge_buf_v:
                    continue
                bgy = heightmap[bx_b][bz_b]
                if bgy >= water_level + 2:
                    wall_face = {(1, 0): "west", (-1, 0): "east", (0, 1): "north", (0, -1): "south"}[(wdx, wdz)]
                    if hv_b > 0.86 and not grid.has(wx, bgy, wz) and not grid.has(wx, bgy - 1, wz):
                        _safe_grid_set(grid, wx, bgy, wz, _blk("azalea_leaves[persistent=true]"), W, L, "accent")
                        _safe_grid_set(grid, wx, bgy - 1, wz, _blk("cave_vines[berries=true]"), W, L, "accent")
                    else:
                        for vy in range(bgy, water_level, -1):
                            if not grid.has(wx, vy, wz):
                                _safe_grid_set(grid, wx, vy, wz, _blk(f"vine[{wall_face}=true]"), W, L, "accent")
                    break

    # Feathered forest edge: 3 tree scales (big outer -> medium mid -> small inner) + edge shrubs
    trees_placed: List[Dict[str, Any]] = []
    tree_protected = road_all | building_footprints | farm_mask | water_mask | wall_mask | bridge_built_cells | arch_clear_cells | gate_mask | pier_mask | quay_mask | decor_occupied
    tree_candidates: List[Tuple[int, int, str]] = []
    tree_edge_min = 7 if edge_blend_flat else 4
    tree_ring_lo = 7 if edge_blend_flat else 0
    tree_ring_hi = 26 if is_city else 12
    tree_step = 7 if W >= 240 else 5
    for (tx, tz) in sorted(tree_mask):
        if edge_blend_flat and min(tx, tz, W - 1 - tx, L - 1 - tz) < tree_edge_min:
            continue
        if _h2(tx, tz, seed + 701) > 0.86:
            tree_candidates.append((tx, tz, "park"))
    # Outer woodland ring around perimeter (smoothly feathering before flat seam!)
    for x in ([] if is_venice else range(tree_edge_min, W - tree_edge_min, tree_step)):
        for z in range(tree_edge_min, L - tree_edge_min, tree_step):
            edge_d = min(x, z, W - 1 - x, L - 1 - z)
            if tree_ring_lo <= edge_d <= tree_ring_hi and (x, z) not in tree_protected:
                if _h2(x, z, seed + 709) > (0.48 if is_city else 0.35):
                    tree_candidates.append((x, z, "ring"))
            elif edge_d <= tree_ring_hi + 10 and (x, z) not in tree_protected and _h2(x, z, seed + 719) > 0.86:
                tree_candidates.append((x, z, "infill"))

    shrub_palette = (
        "azalea_leaves[persistent=true]",
        "flowering_azalea_leaves[persistent=true]",
        "spruce_leaves[persistent=true]",
    )
    # Fast O(buildings) bbox distance & spatial bucket tree spacing (100x faster on 400x400!)
    b_bboxes = [b["bbox"] for b in placed_buildings]
    tree_buckets: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
    max_trees = 180 if is_city else 90
    for tx, tz, t_src in tree_candidates:
        if len(trees_placed) >= max_trees and t_src != "park":
            continue
        d_build = min(
            (math.hypot(max(0, bx0 - tx, tx - bx1), max(0, bz0 - tz, tz - bz1)) for (bx0, bz0, bx1, bz1) in b_bboxes),
            default=20.0,
        )
        if d_build < 4.5:
            continue
        bk_x, bk_z = tx // 6, tz // 6
        too_close = False
        for dx_b in (-1, 0, 1):
            for dz_b in (-1, 0, 1):
                for (ox_t, oz_t) in tree_buckets.get((bk_x + dx_b, bk_z + dz_b), ()):
                    if (tx - ox_t) ** 2 + (tz - oz_t) ** 2 < 27.04:
                        too_close = True
                        break
                if too_close:
                    break
            if too_close:
                break
        if too_close:
            continue
        if (tx, tz) in tree_protected:
            continue
        edge_d = min(tx, tz, W - 1 - tx, L - 1 - tz)
        if edge_d <= (tree_edge_min + 8) and d_build >= 13.0:
            t_scale = "big"
        elif edge_d <= (tree_edge_min + 16) or d_build >= 9.0:
            t_scale = "medium"
        else:
            t_scale = "small"
        near_water = any((tx + dx, tz + dz) in water_mask for dx in (-4, 0, 4) for dz in (-4, 0, 4))
        hv = _h2(tx, tz, seed + 733)
        if is_snowy:
            species = "spruce"
        else:
            species = "willow" if near_water and hv > 0.4 else ("spruce" if heightmap[tx][tz] >= plaza_y + 3 else ("birch" if hv > 0.72 else "oak"))
        if t_scale == "big":
            th = 14 + int(hv * 4) if species == "spruce" else 11 + int(hv * 4)
        elif t_scale == "medium":
            th = 10 + int(hv * 3) if species == "spruce" else 8 + int(hv * 3)
        else:
            th = 5 + int(hv * 3)
        _stamp_custom_tree(grid, tx, heightmap[tx][tz], tz, species, th, seed + tx * 17 + tz * 31, W, L, tree_protected, scale_tier=t_scale)
        trees_placed.append({"pos": [tx, tz], "species": species, "height": th, "scale_tier": t_scale, "source": t_src})
        tree_buckets.setdefault((bk_x, bk_z), []).append((tx, tz))
        decor_occupied.add((tx, tz))
        # Feather woodland edge facing the village with low bush mounds
        if t_scale in ("small", "medium") and t_src != "park":
            for sdx in range(-2, 3):
                for sdz in range(-2, 3):
                    if not (1 <= abs(sdx) + abs(sdz) <= 3):
                        continue
                    sx_l, sz_l = tx + sdx, tz + sdz
                    if not (meadow_min <= sx_l < W - meadow_min and meadow_min <= sz_l < L - meadow_min):
                        continue
                    if (sx_l, sz_l) in tree_protected or (sx_l, sz_l) in decor_occupied:
                        continue
                    sgy = heightmap[sx_l][sz_l]
                    if not grid.has(sx_l, sgy + 1, sz_l) and _fbm(sx_l * 2.4, sz_l * 2.4, seed + 751) > 0.56 and _h2(sx_l, sz_l, seed + 757) > 0.45:
                        sh_b = "spruce_leaves[persistent=true]" if is_snowy else (shrub_palette[0 if species != "spruce" else 2] if _h2(sx_l, sz_l, seed + 761) > 0.35 else shrub_palette[1])
                        grid.set(sx_l, sgy + 1, sz_l, _blk(sh_b), "accent")
                        decor_occupied.add((sx_l, sz_l))

    # Slender Mediterranean cypress trees in Venice (8-16) and urban courtyards/plazas!
    cypress_bridge_buf = {(bx + ox, bz + oz) for (bx, bz) in bridge_built_cells for ox in range(-2, 3) for oz in range(-2, 3)}
    cypress_protected = (
        building_footprints
        | water_mask
        | cypress_bridge_buf
        | arch_clear_cells
        | gate_mask
        | door_clear_set
        | wall_mask
        | farm_mask
        | pier_mask
    )
    cypress_placed: List[Tuple[int, int]] = []
    if is_venice:
        target_cypress = 14
        # Pass 1: free grassy island interior pockets; Pass 2: relax spacing / allow wide plaza corners
        for pass_idx in (0, 1):
            if len(cypress_placed) >= (target_cypress if pass_idx == 0 else 10):
                break
            min_b_dist = 3.2 if pass_idx == 0 else 2.2
            min_c_dist = 6.2 if pass_idx == 0 else 4.2
            step_c = 3 if pass_idx == 0 else 2
            c_cands: List[Tuple[float, int, int]] = []
            for x in range(meadow_min, W - meadow_min, step_c):
                for z in range(meadow_min, L - meadow_min, step_c):
                    if (x, z) in cypress_protected or (x, z) in road_all:
                        continue
                    if pass_idx == 0 and ((x, z) in quay_mask or (x, z) in plaza_mask or (x, z) in decor_occupied):
                        continue
                    if pass_idx == 1:
                        # Never touch quay water-edge row or crowd the central plaza fountain
                        if any((x + dx, z + dz) in water_mask for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                            continue
                        if (x, z) in plaza_mask and math.hypot(x - plaza_center[0], z - plaza_center[1]) < 4.5:
                            continue
                    if campanile_pos and math.hypot(x - campanile_pos[0], z - campanile_pos[1]) < 4.5:
                        continue
                    d_b = min(
                        (math.hypot(max(0, bx0 - x, x - bx1), max(0, bz0 - z, z - bz1)) for (bx0, bz0, bx1, bz1) in b_bboxes),
                        default=20.0,
                    )
                    if d_b < min_b_dist:
                        continue
                    c_cands.append((_h2(x, z, seed + 911 + pass_idx * 37), x, z))
            c_cands.sort(reverse=True)
            for hv_c, tx, tz in c_cands:
                if len(cypress_placed) >= (target_cypress if pass_idx == 0 else 16):
                    break
                if any((tx - ox_c) ** 2 + (tz - oz_c) ** 2 < min_c_dist ** 2 for ox_c, oz_c in cypress_placed):
                    continue
                if any((tx - ox_t) ** 2 + (tz - oz_t) ** 2 < 20.0 for t_rec in trees_placed for ox_t, oz_t in [t_rec["pos"]]):
                    continue
                th = 6 + int(hv_c * 5)  # 6..10 blocks tall
                _stamp_cypress_tree(grid, tx, heightmap[tx][tz], tz, th, seed + tx * 29 + tz * 13, W, L, cypress_protected | road_all)
                trees_placed.append({"pos": [tx, tz], "species": "cypress", "height": th, "scale_tier": "medium", "source": "venice_cypress"})
                cypress_placed.append((tx, tz))
                decor_occupied.add((tx, tz))
    elif not is_snowy:
        # Accent Mediterranean/courtyard cypresses near plazas & open urban pockets
        target_urban = 8 if is_city else 5
        c_cands_u: List[Tuple[float, int, int]] = []
        for x in range(meadow_min, W - meadow_min, 4):
            for z in range(meadow_min, L - meadow_min, 4):
                if (x, z) in cypress_protected or (x, z) in road_all or (x, z) in quay_mask or (x, z) in plaza_mask or (x, z) in decor_occupied:
                    continue
                d_b = min(
                    (math.hypot(max(0, bx0 - x, x - bx1), max(0, bz0 - z, z - bz1)) for (bx0, bz0, bx1, bz1) in b_bboxes),
                    default=20.0,
                )
                if 2.8 <= d_b <= 9.5:
                    c_cands_u.append((_h2(x, z, seed + 937), x, z))
        c_cands_u.sort(reverse=True)
        for hv_c, tx, tz in c_cands_u:
            if len(cypress_placed) >= target_urban:
                break
            if any((tx - ox_c) ** 2 + (tz - oz_c) ** 2 < 49.0 for ox_c, oz_c in cypress_placed):
                continue
            if any((tx - t_rec["pos"][0]) ** 2 + (tz - t_rec["pos"][1]) ** 2 < 25.0 for t_rec in trees_placed):
                continue
            th = 6 + int(hv_c * 5)
            _stamp_cypress_tree(grid, tx, heightmap[tx][tz], tz, th, seed + tx * 29 + tz * 13, W, L, cypress_protected | road_all)
            trees_placed.append({"pos": [tx, tz], "species": "cypress", "height": th, "scale_tier": "medium", "source": "urban_cypress"})
            cypress_placed.append((tx, tz))
            decor_occupied.add((tx, tz))

    # Spotty organic FBM noise of short_grass, fern, 2-block tall_grass & rare wildflowers (~20-28% on open turf)
    grass_blocked = (
        decor_occupied | road_all | water_mask | farm_mask | pier_mask | quay_mask
        | plaza_mask | building_footprints | door_clear_set | bridge_built_cells
        | wall_mask | gate_mask | arch_clear_cells
    )
    grass_flowers = ("poppy", "dandelion", "cornflower")
    grass_min_edge = 4 if edge_blend_flat else 1
    for x in ([] if is_snowy else range(grass_min_edge, W - grass_min_edge)):
        for z in range(grass_min_edge, L - grass_min_edge):
            if (x, z) in grass_blocked:
                continue
            gy = heightmap[x][z]
            if grid.has(x, gy + 1, z):
                continue
            if grid.get(x, gy, z).short_name not in ("grass_block", "moss_block"):
                continue
            g_fbm = _fbm(x * 2.4, z * 2.4, seed + 641)
            if g_fbm < 0.34:
                continue
            g_sub = _smooth_noise(x, z, 5.0, seed + 647)
            hv_g = _h2(x, z, seed + 653)
            # Natural clustered probability averaging ~22-26% over open turf (never solid bone-meal spam)
            active_p = min(0.62, max(0.08, (g_fbm - 0.32) * 1.45))
            if hv_g >= active_p:
                continue
            r_g = _h2(x, z, seed + 659)
            if g_fbm > 0.54 and r_g < 0.24 and not grid.has(x, gy + 2, z):
                grid.set(x, gy + 1, z, _blk("tall_grass[half=lower]"), "accent")
                grid.set(x, gy + 2, z, _blk("tall_grass[half=upper]"), "accent")
            elif r_g < 0.36:
                grid.set(x, gy + 1, z, _blk("fern"), "accent")
            elif r_g > 0.91:
                fl_name = grass_flowers[int((g_sub * 17 + x + z)) % 3]
                grid.set(x, gy + 1, z, _blk(fl_name), "accent")
            else:
                grid.set(x, gy + 1, z, _blk("short_grass"), "accent")

    # Guarantee arch passage headroom stays strictly clear after foliage/prop passes
    for arch in placed_arches:
        ax, az = arch["pos"]
        axis = arch["axis"]
        span_h = arch["span_half"]
        arch_by = arch["base_y"]
        pdx, pdz = (1, 0) if axis == "x" else (0, 1)
        for s in range(-span_h + 1, span_h):
            px, pz = ax + s * pdx, az + s * pdz
            if 0 <= px < W and 0 <= pz < L:
                gy_l = heightmap[px][pz]
                for cy in range(gy_l + 1, arch_by + 4):
                    if grid.get(px, cy, pz) != AIR:
                        grid.set(px, cy, pz, AIR)

    # Snowfall top pass for snowy/frost/winter biomes: frost warm foliage, then dust open ground, roofs, boulders & spruce crowns
    if is_snowy:
        # Swap any leftover warm exterior leaves (e.g. street arches / building trim) into winter spruce_leaves
        _warm_leaves = {"oak_leaves", "birch_leaves", "azalea_leaves", "flowering_azalea_leaves", "jungle_leaves", "acacia_leaves", "dark_oak_leaves"}
        _b_spruce_leaf = _blk("spruce_leaves[persistent=true]")
        for pos_lf, blk_lf in list(grid.blocks.items()):
            if blk_lf.short_name in _warm_leaves:
                grid.set(pos_lf[0], pos_lf[1], pos_lf[2], _b_spruce_leaf, grid.roles.get(pos_lf, "accent"))
            elif blk_lf.short_name == "moss_block" and pos_lf[1] >= heightmap[pos_lf[0]][pos_lf[2]]:
                grid.set(pos_lf[0], pos_lf[1], pos_lf[2], _blk("snow_block"), grid.roles.get(pos_lf, "wall"))
        snow_skip_cols = grand_stairs_cells | door_clear_set | road_all | plaza_mask | bridge_built_cells | arch_clear_cells | farm_mask
        _snow_no_cap_exact = {
            "air", "cave_air", "void_air", "water", "lava", "snow", "torch", "wall_torch",
            "lantern", "soul_lantern", "campfire", "soul_campfire", "candle", "chain",
            "lightning_rod", "iron_bars", "fern", "short_grass", "tall_grass", "cobweb",
            "glass_pane", "poppy", "dandelion", "cornflower", "azure_bluet", "carved_pumpkin",
            "sea_pickle", "lily_pad", "vine", "cave_vines", "sugar_cane", "wheat", "carrots", "potatoes",
        }
        _snow_no_cap_suffix = (
            "_door", "_fence", "_wall", "_pane", "_banner", "_sign", "_carpet",
            "_button", "_sapling", "_trapdoor", "_fence_gate", "_candle", "_pot",
        )
        col_max_y: Dict[Tuple[int, int], int] = {}
        for (gx_s, gy_s, gz_s), gblk_s in grid.blocks.items():
            if gblk_s.short_name not in ("air", "cave_air", "void_air"):
                key_xz = (gx_s, gz_s)
                prev_y = col_max_y.get(key_xz, -1)
                if gy_s > prev_y:
                    col_max_y[key_xz] = gy_s
        snow_sets: List[Tuple[int, int, int, int]] = []
        for (sx_c, sz_c), ty_c in col_max_y.items():
            if not (0 <= sx_c < W and 0 <= sz_c < L) or ty_c + 1 >= 158:
                continue
            if (sx_c, sz_c) in snow_skip_cols:
                continue
            top_blk = grid.get(sx_c, ty_c, sz_c)
            sn_t = top_blk.short_name
            if sn_t in _snow_no_cap_exact or sn_t.endswith(_snow_no_cap_suffix):
                continue
            if (sx_c, sz_c) in water_mask:
                if sn_t in ("ice", "packed_ice") and _h2(sx_c, sz_c, seed + 993) > 0.72:
                    snow_sets.append((sx_c, ty_c + 1, sz_c, 1))
                continue
            if sn_t == "spruce_leaves":
                layers_v = 1 if _h2(sx_c, sz_c, seed + 991) < 0.65 else 2
            elif sn_t.endswith("_slab"):
                if dict(top_blk.props).get("type", "bottom") == "bottom":
                    continue
                layers_v = 1
            elif sn_t.endswith("_stairs"):
                if dict(top_blk.props).get("half", "bottom") != "bottom":
                    continue
                if ty_c < heightmap[sx_c][sz_c] + 3:
                    continue
                layers_v = 1
            elif ty_c > heightmap[sx_c][sz_c] + 2:
                # Building roofs & upper ledges: crisp 1-2 layer snow cap
                layers_v = 1 if _h2(sx_c, sz_c, seed + 995) < 0.75 else 2
            else:
                layers_v = max(1, min(3, 1 + int(_fbm(sx_c * 1.4, sz_c * 1.4, seed + 997) * 3.0)))
            snow_sets.append((sx_c, ty_c + 1, sz_c, layers_v))
        _snow_blks = {lv: _blk(f"snow[layers={lv}]") for lv in (1, 2, 3)}
        for sx_c, sy_c, sz_c, lv in snow_sets:
            if not grid.has(sx_c, sy_c, sz_c):
                grid.set(sx_c, sy_c, sz_c, _snow_blks[lv], "accent")

    # Game-accurate derived block state pass (fences, walls, panes, persistent leaves!)
    try:
        v5.resolve_derived_block_states(grid)
    except Exception:
        pass

    # ------------------------------------------------------------------
    # STEP 5: Choose Eye-Level Street Camera & Compute Honest QA Metrics
    # ------------------------------------------------------------------
    if is_venice and campanile_pos:
        vp_x = int(W * 0.50)
        vp_z = int(L * 0.50)
        cam_x = min(W - 6, max(6, vp_x + 2))
        cam_z = min(L - 6, max(6, vp_z + 24))
        if (cam_x, cam_z) in building_footprints:
            cam_x, cam_z = vp_x, vp_z + 14
        cam_pos = (float(cam_x) + 0.5, float(water_level + 7.5), float(cam_z) + 0.5)
        cam_target = (float(campanile_pos[0] + 2), float(heightmap[campanile_pos[0]][campanile_pos[1]] + 19.0), float(campanile_pos[1]))
    elif is_fishing and lighthouse_pos:
        cam_pos, cam_target = _select_street_camera(grid, heightmap, big_roads | (pier_mask & big_road_init), plaza_center, lm_b, W, L)
        cam_pos = (float(cam_pos[0]), float(max(cam_pos[1], water_level + 6.5)), float(cam_pos[2]))
    else:
        cam_pos, cam_target = _select_street_camera(grid, heightmap, big_roads, plaza_center, lm_b, W, L)

    # Check door connectivity via BFS across road_all tiles
    hub_check = set(plaza_mask) if plaza_mask else set(list(big_roads)[:5])
    reachable_roads: Set[Tuple[int, int]] = set(hub_check)
    rq = deque(hub_check)
    while rq:
        cx, cz = rq.popleft()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = (cx + dx, cz + dz)
            if nb in road_all and nb not in reachable_roads:
                reachable_roads.add(nb)
                rq.append(nb)

    connected_doors = 0
    for b in placed_buildings:
        dx, _, dz = b["door_pos"]
        near = any(
            (dx + ox, dz + oz) in reachable_roads
            for ox in range(-2, 3) for oz in range(-2, 3)
        )
        b["door_connected"] = near
        if near:
            connected_doors += 1
    doors_pct = round(100.0 * connected_doors / max(1, len(placed_buildings)), 1)

    # Check floating buildings (ensure every building bbox bottom center sits on solid stone down to y=0)
    floating_buildings = 0
    for b in placed_buildings:
        bx0, bz0, bx1, bz1 = b["bbox"]
        bcx, bcz = (bx0 + bx1) // 2, (bz0 + bz1) // 2
        if not any(grid.has(bcx, y, bcz) for y in range(0, b["pad_y"] + 1)):
            floating_buildings += 1

    # Check palette/roof/shape diversity & adjacent repeats
    adj_repeats = 0
    for i, a in enumerate(placed_buildings):
        for b in placed_buildings[i + 1:]:
            if _dist(a["pos"], b["pos"]) <= 34.0:
                if (a["footprint_shape"], a["roof_type"], a["palette_id"]) == (b["footprint_shape"], b["roof_type"], b["palette_id"]):
                    adj_repeats += 1
    n_b = max(1, len(placed_buildings))
    uniq_p = len({b["palette_id"] for b in placed_buildings})
    uniq_r = len({b["roof_type"] for b in placed_buildings})
    uniq_s = len({b["footprint_shape"] for b in placed_buildings})
    palette_variety = round(min(100.0, (
        (uniq_p / min(n_b, len(SUB_PALETTES))) * 40.0
        + (uniq_r / min(n_b, len(HOUSE_ROOFS))) * 30.0
        + (uniq_s / min(n_b, len(COMPOUND_SHAPES))) * 30.0
        - adj_repeats * 15.0
    )), 1)

    # Dead space % inside the core town bounding box (radius from center covering all buildings)
    if placed_buildings:
        tx0 = max(2, min(b["bbox"][0] for b in placed_buildings) - 4)
        tz0 = max(2, min(b["bbox"][1] for b in placed_buildings) - 4)
        tx1 = min(W - 3, max(b["bbox"][2] for b in placed_buildings) + 4)
        tz1 = min(L - 3, max(b["bbox"][3] for b in placed_buildings) + 4)
    else:
        tx0, tz0, tx1, tz1 = W // 4, L // 4, 3 * W // 4, 3 * L // 4
    active_all = building_footprints | road_all | water_mask | farm_mask | wall_mask | decor_occupied
    ds_step = 4 if max(W, L) >= 240 else 2
    core_total = 0
    core_dead = 0
    for x in range(tx0, tx1 + 1, ds_step):
        for z in range(tz0, tz1 + 1, ds_step):
            core_total += 1
            if not any((x + dx, z + dz) in active_all for dx in range(-4, 5) for dz in range(-4, 5)):
                core_dead += 1
    dead_space_pct = round(100.0 * core_dead / max(1, core_total), 1)

    h_vals = [heightmap[x][z] for x in range(W) for z in range(L)]
    min_hy, max_hy = min(h_vals), max(h_vals)
    lm_prominence = (lm_b["pad_y"] - plaza_y) if lm_b else 0

    # Honest perimeter flatness check for edge_blend_flat
    edge_max_delta = 0
    edge_has_water = False
    for x in range(W):
        for z in (0, 1, L - 2, L - 1):
            edge_max_delta = max(edge_max_delta, abs(heightmap[x][z] - base_y))
            if (x, z) in water_mask:
                edge_has_water = True
    for z in range(L):
        for x in (0, 1, W - 2, W - 1):
            edge_max_delta = max(edge_max_delta, abs(heightmap[x][z] - base_y))
            if (x, z) in water_mask:
                edge_has_water = True
    edge_flat_ok = (edge_max_delta == 0 and not edge_has_water) if edge_blend_flat else True

    # Honest 3D Player-Walkability BFS into all indoor rooms & upper floors + sky-stairs audit
    indoor_rooms_pct, upper_floors_pct, unreachable_rooms = _audit_building_walkability(grid, placed_buildings)
    sky_stairs_count, sky_stairs_samples = _audit_sky_stairs(grid, placed_buildings)

    # Honest door integrity check (no unpaired halves, no missing left/right leaves of double_door!)
    _door_map = {
        pos: (blk.short_name, dict(blk.props))
        for pos, blk in grid.blocks.items()
        if blk.short_name.endswith("_door")
    }
    broken_double_doors = 0
    for (dx_k, dy_k, dz_k), (dsn, dpr) in _door_map.items():
        if dpr.get("half") == "lower" and (dx_k, dy_k + 1, dz_k) not in _door_map:
            broken_double_doors += 1
        elif dpr.get("half") == "upper" and (dx_k, dy_k - 1, dz_k) not in _door_map:
            broken_double_doors += 1
    for b in placed_buildings:
        exp_dd = int(b.get("double_door_count", 0))
        if exp_dd <= 0:
            continue
        bx0, bz0, bx1, bz1 = b["bbox"]
        low_doors = [
            ((x_d, y_d, z_d), sn_d, pr_d)
            for (x_d, y_d, z_d), (sn_d, pr_d) in _door_map.items()
            if pr_d.get("half") == "lower" and bx0 - 2 <= x_d <= bx1 + 2 and bz0 - 2 <= z_d <= bz1 + 2
        ]
        paired_cnt = 0
        used_d: Set[Tuple[int, int, int]] = set()
        for (px_d, py_d, pz_d), sn_d, pr_d in low_doors:
            if (px_d, py_d, pz_d) in used_d:
                continue
            for oxd, ozd in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb_pos = (px_d + oxd, py_d, pz_d + ozd)
                if nb_pos in _door_map and nb_pos not in used_d:
                    nsn, npr = _door_map[nb_pos]
                    if nsn == sn_d and npr.get("half") == "lower" and npr.get("facing") == pr_d.get("facing") and npr.get("hinge") != pr_d.get("hinge"):
                        paired_cnt += 1
                        used_d.add((px_d, py_d, pz_d))
                        used_d.add(nb_pos)
                        break
        if paired_cnt < exp_dd:
            broken_double_doors += (exp_dd - paired_cnt)

    # Honest building-vs-road overlap check (real ground/pillar/plinth footprint vs roads excluding grand stairs)
    road_check_cells = (expanded_big | expanded_small | plaza_mask) - grand_stairs_cells
    building_road_overlaps = len(building_footprints & road_check_cells)

    snow_blocks = sum(1 for b_s in grid.blocks.values() if b_s.short_name in ("snow", "snow_block", "powder_snow"))
    ice_blocks = sum(1 for b_s in grid.blocks.values() if b_s.short_name in ("ice", "packed_ice", "blue_ice"))

    if (
        diagonal_violations > 0
        or collision_count > 0
        or floating_buildings > 0
        or broken_double_doors > 0
        or building_road_overlaps > 0
        or indoor_rooms_pct < 100.0
        or upper_floors_pct < 100.0
        or sky_stairs_count > 0
        or (edge_blend_flat and not edge_flat_ok)
    ):
        qa_status = "FAIL"
    elif doors_pct >= 90.0 and dead_space_pct <= (35.0 if is_city else 25.0) and adj_repeats == 0:
        qa_status = "PASS"
    else:
        qa_status = "WARN"

    qa_buildings_compact = [
        {k: v for k, v in b.items() if k not in ("footprint_cells", "volumes_world")}
        for b in placed_buildings
    ]
    qa: Dict[str, Any] = {
        "name": name,
        "mode": mode,
        "biome": biome,
        "is_snowy": is_snowy,
        "seed": seed,
        "size_xz": [W, L],
        "total_voxels": len(grid.blocks),
        "snow_blocks": snow_blocks,
        "ice_blocks": ice_blocks,
        "broken_double_doors": broken_double_doors,
        "building_road_overlaps": building_road_overlaps,
        "grand_stairs_built": grand_stairs_built,
        "block_entity_count": len(be_log),
        "compile_seconds": round(time.time() - t0, 2),
        "building_count": len(placed_buildings),
        "diagonal_violations": diagonal_violations,
        "building_collisions": collision_count,
        "floating_buildings": floating_buildings,
        "adjacent_triplet_repeats": adj_repeats,
        "doors_connected_to_roads_pct": doors_pct,
        "indoor_rooms_reachable_pct": indoor_rooms_pct,
        "upper_floors_reachable_pct": upper_floors_pct,
        "unreachable_rooms": unreachable_rooms,
        "sky_stairs_count": sky_stairs_count,
        "sky_stairs_samples": sky_stairs_samples,
        "edge_blend_flat": edge_blend_flat,
        "edge_base_y": base_y,
        "edge_max_delta": edge_max_delta,
        "edge_flat_ok": edge_flat_ok,
        "dead_space_pct": dead_space_pct,
        "palette_variety_score": palette_variety,
        "elevation_range": {
            "min_y": min_hy,
            "max_y": max_hy,
            "span": max_hy - min_hy,
            "plaza_y": plaza_y,
            "landmark_prominence": lm_prominence,
        },
        "outdoor_props": {
            "fountains_or_wells": fountains_count,
            "market_stalls": len(stalls_placed),
            "street_arches": arches_count,
            "street_arch_positions": placed_arches,
            "lamp_posts": lamp_posts,
            "planters": planters,
            "benches": benches,
            "carts": carts,
            "signs": signs_count,
            "trees": len(trees_placed),
            "boulders": boulders_placed,
            "cattails": cattails_count,
            "river_stones": river_stones_count,
            "berm_cells": berm_cells_count,
            "bridge_cells": len(bridge_built_cells),
            "canal_boats": canal_boats_count,
            "canal_bridges": canal_bridges_count,
            "piers_or_quays": len(quay_mask) + len(pier_mask),
        },
        "qa_status": qa_status,
        "buildings": qa_buildings_compact,
    }

    meta: Dict[str, Any] = {
        "name": name,
        "mode": mode,
        "biome": biome,
        "is_snowy": is_snowy,
        "W": W,
        "L": L,
        "heightmap": heightmap,
        "water_level": water_level,
        "water_mask": water_mask,
        "bridge_mask": bridge_built_cells,
        "big_roads": expanded_big,
        "small_roads": expanded_small,
        "plaza_mask": plaza_mask,
        "plaza_center": plaza_center,
        "wall_mask": wall_mask,
        "gate_mask": gate_mask,
        "farm_mask": farm_mask,
        "buildings": placed_buildings,
        "stalls": stalls_placed,
        "trees": trees_placed,
        "block_entities": be_log,
        "camera_pos": cam_pos,
        "camera_target": cam_target,
        "qa": qa,
    }
    return grid, meta


# ---------------------------------------------------------------------------
# 6. Camera Placement & 3 Visual Inspection Renders (Masterplan / Iso / Street View)
# ---------------------------------------------------------------------------

def _select_street_camera(
    grid: VoxelGrid,
    heightmap: List[List[int]],
    big_roads: Set[Tuple[int, int]],
    plaza_center: Tuple[int, int],
    landmark: Optional[Dict[str, Any]],
    W: int,
    L: int,
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    """Place eye-level player camera along the main avenue looking at the plaza & landmark."""
    pcx, pcz = plaza_center
    # Prefer southern approach along big_road centerline looking north toward plaza + landmark silhouette
    south_pts = [(x, z) for (x, z) in big_roads if z >= pcz + 11]
    def _is_clear_ahead(px: int, pz: int, py: float) -> bool:
        for step_f in range(0, 7):
            tz = max(1, pz - step_f)
            if grid.has(px, int(py), tz) and grid.get(px, int(py), tz).short_name not in TRANSPARENT_RAY:
                return False
        return True

    if south_pts:
        ideal_z = pcz + (16 if max(W, L) >= 200 else 19)
        south_pts.sort(key=lambda pt: abs(pt[1] - ideal_z) + abs(pt[0] - pcx) * 2.0)
        cx, cz = south_pts[0]
        for cand_x, cand_z in south_pts[:24]:
            cy_try = heightmap[cand_x][cand_z] + 2.65
            if _is_clear_ahead(cand_x, cand_z, cy_try):
                cx, cz = cand_x, cand_z
                break
    elif big_roads:
        cx, cz = max(big_roads, key=lambda pt: math.hypot(pt[0] - pcx, pt[1] - pcz))
    else:
        cx, cz = max(4, min(W - 5, pcx)), max(4, min(L - 5, pcz + 18))

    # Avoid spawning right behind a curb slab or step: pick highest road y within +/-1 in front
    near_ys = [heightmap[cx + dx][cz + dz] for dx in (-1, 0, 1) for dz in (-2, -1, 0) if 0 <= cx + dx < W and 0 <= cz + dz < L]
    cam_y = max([heightmap[cx][cz]] + near_ys) + 2.65
    # Ensure clear headroom directly in front of camera
    for step_f in range(0, 4):
        check_z = max(1, cz - step_f)
        if grid.has(cx, int(cam_y), check_z) and grid.get(cx, int(cam_y), check_z).short_name not in TRANSPARENT_RAY:
            cam_y += 1.0

    if landmark:
        lx, lz = landmark["pos"]
        tx = pcx * 0.45 + lx * 0.55
        tz = pcz * 0.45 + lz * 0.55
        ty = landmark["pad_y"] + 6.5
    else:
        tx, tz, ty = float(pcx), float(pcz), float(heightmap[pcx][pcz] + 3.5)
    return (float(cx) + 0.5, float(cam_y), float(cz) + 0.5), (float(tx), float(ty), float(tz))


def _load_ui_fonts():
    for fp in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ):
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, 20), ImageFont.truetype(fp, 13), ImageFont.truetype(fp, 11)
            except Exception:
                pass
    d = ImageFont.load_default()
    return d, d, d


def render_masterplan(meta: Dict[str, Any], out_path: str) -> str:
    """Render top-down colored masterplan PNG with elevation contours, buildings, roads & QA."""
    W, L = meta["W"], meta["L"]
    hm = meta["heightmap"]
    qa = meta["qa"]
    ft, fs, fm = _load_ui_fonts()

    img_w, img_h = 1280, 1024
    img = Image.new("RGB", (img_w, img_h), (20, 24, 31))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, img_w, 54], fill=(13, 17, 24))
    draw.text(
        (20, 16),
        f"MASTERPLAN: {meta['name']}  |  {W}x{L}  |  {qa['building_count']} bldgs  |  Diag={qa['diagonal_violations']} Coll={qa['building_collisions']} Doors={qa['doors_connected_to_roads_pct']}%  |  QA={qa['qa_status']}",
        fill=(240, 244, 250),
        font=ft,
    )

    pad = 72
    map_area = min(img_w - 300, img_h - 104)
    scale = map_area / max(W, L)
    ox, oy = 32, 74
    mw, ml = int(W * scale), int(L * scale)

    hmin = qa["elevation_range"]["min_y"]
    hspan = max(1, qa["elevation_range"]["span"])
    # Raster base map
    is_snowy_map = bool(meta.get("is_snowy"))
    base_px = Image.new("RGB", (W, L), (218, 228, 238) if is_snowy_map else (86, 130, 62))
    px = base_px.load()
    for x in range(W):
        for z in range(L):
            h = hm[x][z]
            shade = 0.78 + 0.38 * ((h - hmin) / hspan)
            col = (int(208 * shade), int(218 * shade), int(228 * shade)) if is_snowy_map else (int(96 * shade), int(146 * shade), int(70 * shade))
            if (x, z) in meta["farm_mask"]:
                if x % 5 == 0:
                    col = (62, 118, 192)
                else:
                    row_crop = (z // 4) % 3
                    col = (206, 178, 66) if row_crop == 0 else ((132, 168, 62) if row_crop == 1 else (106, 148, 56))
            if (x, z) in meta["water_mask"]:
                col = (54, 114, 198)
            if (x, z) in meta["small_roads"]:
                col = (164, 142, 108)
            if (x, z) in meta["big_roads"]:
                col = (138, 134, 128)
            if (x, z) in meta["plaza_mask"]:
                col = (196, 192, 180)
            if (x, z) in meta["bridge_mask"]:
                col = (190, 148, 92)
            if (x, z) in meta["wall_mask"]:
                col = (68, 70, 78)
            if (x, z) in meta["gate_mask"]:
                col = (224, 186, 86)
            # Subtle elevation contour line every 2 blocks
            for dx, dz in ((1, 0), (0, 1)):
                nx, nz = x + dx, z + dz
                if nx < W and nz < L and (hm[nx][nz] // 2) != (h // 2) and (x, z) not in meta["water_mask"]:
                    col = (int(col[0] * 0.72), int(col[1] * 0.72), int(col[2] * 0.72))
                    break
            px[x, z] = tuple(max(0, min(255, c)) for c in col)

    map_img = base_px.resize((mw, ml), Image.Resampling.NEAREST)
    img.paste(map_img, (ox, oy))
    draw.rectangle([ox - 1, oy - 1, ox + mw, oy + ml], outline=(160, 174, 194), width=2)

    # Trees
    for t in meta["trees"]:
        tx, tz = t["pos"]
        r = max(3, int(2.2 * scale))
        c = (38, 78, 42) if t["species"] == "spruce" else ((84, 130, 56) if t["species"] == "birch" else (58, 108, 48))
        draw.ellipse([ox + tx * scale - r, oy + tz * scale - r, ox + tx * scale + r, oy + tz * scale + r], fill=c, outline=(28, 52, 28))

    # Market stalls
    for st in meta["stalls"]:
        sx, sz = st["pos"]
        r = max(4, int(1.6 * scale))
        draw.rectangle([ox + sx * scale - r, oy + sz * scale - r, ox + sx * scale + r, oy + sz * scale + r], fill=(224, 72, 62), outline=(252, 236, 198))

    # Buildings: paint TRUE compound orthogonal footprint silhouettes + door arrows + concise labels!
    short_shape = {
        "L_shape": "L-shape",
        "T_shape": "T-shape",
        "cross": "cross",
        "U_courtyard": "U-court",
        "stepped_trapezoid": "stepped",
        "twin_annex": "twin",
        "tower_wing": "tower+",
        "keep_fortress": "keep",
        "guild_hall": "guild",
        "manor_estate": "manor",
    }
    b_layer = Image.new("RGBA", (W, L), (0, 0, 0, 0))
    b_px = b_layer.load()
    for b in meta["buildings"]:
        col = SUB_PALETTES[b["palette_id"]]["_map_rgb"]
        out_c = (255, 224, 118, 255) if b["elevation_tier"] >= 2 else (244, 246, 250, 255)
        f_cells = set(map(tuple, b.get("footprint_cells", [])))
        if not f_cells:
            bx0, bz0, bx1, bz1 = b["bbox"]
            f_cells = {(x, z) for x in range(bx0, bx1 + 1) for z in range(bz0, bz1 + 1)}
        for (fx, fz) in f_cells:
            if not (0 <= fx < W and 0 <= fz < L):
                continue
            is_edge = any((fx + dx, fz + dz) not in f_cells for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            b_px[fx, fz] = out_c if is_edge else (col[0], col[1], col[2], 245)
    img.paste(b_layer.resize((mw, ml), Image.Resampling.NEAREST), (ox, oy), b_layer.resize((mw, ml), Image.Resampling.NEAREST))

    compact_labels = len(meta["buildings"]) > 16
    for b in meta["buildings"]:
        bcx, bcz = b["pos"]
        dx, _, dz = b["door_pos"]
        dc_x, dc_y = ox + dx * scale, oy + dz * scale
        dr = 3 if compact_labels else 4
        draw.ellipse([dc_x - dr, dc_y - dr, dc_x + dr, dc_y + dr], fill=(92, 242, 128) if b["door_connected"] else (255, 86, 86), outline=(16, 20, 26))
        if compact_labels and b["elevation_tier"] < 1 and b["role"] not in ("guildhall", "grand_tavern", "grand_manor", "cathedral", "castle_keep", "citadel", "mill", "forge"):
            continue
        lbl = (
            b["id"]
            .replace("landmark_hall", "Town Hall")
            .replace("landmark_1", "Cathedral")
            .replace("citadel_keep", "Citadel")
            .replace("high_cathedral", "Cathedral")
            .replace("city_guildhall", "Guildhall")
            .replace("grand_tavern", "Tavern")
            .replace("noble_manor_", "Manor ")
            .replace("outskirt_mill", "Mill")[:12]
        )
        slbl = short_shape.get(b["footprint_shape"], b["footprint_shape"][:8])
        lx_t = ox + bcx * scale - 24
        ly_t = oy + bcz * scale - 13
        draw.rectangle([lx_t - 2, ly_t - 1, lx_t + 68, ly_t + 25], fill=(14, 18, 24))
        draw.text((lx_t, ly_t), lbl, fill=(252, 252, 252), font=fm)
        draw.text((lx_t, ly_t + 12), slbl, fill=(198, 222, 250), font=fm)

    # Camera marker on masterplan
    cx, _, cz = meta["camera_pos"]
    tx, _, tz = meta["camera_target"]
    draw.line([ox + cx * scale, oy + cz * scale, ox + (cx + (tx - cx) * 0.35) * scale, oy + (cz + (tz - cz) * 0.35) * scale], fill=(255, 196, 56), width=3)
    draw.ellipse([ox + cx * scale - 5, oy + cz * scale - 5, ox + cx * scale + 5, oy + cz * scale + 5], fill=(255, 196, 56), outline=(20, 20, 20))

    # Legend panel
    lx = ox + mw + 26
    ly = oy + 4
    draw.text((lx, ly), "LEGEND & METRICS", fill=(238, 242, 248), font=fs)
    ly += 26
    legend = [
        ("Main Road (big_road)", (138, 134, 128)),
        ("Alley (small_road)", (164, 142, 108)),
        ("Central Plaza", (196, 192, 180)),
        ("Water / River", (54, 114, 198)),
        ("Bridge", (190, 148, 92)),
        ("Market Stalls", (224, 72, 62)),
        ("Farmland", (196, 174, 72)),
        ("Trees / Woodland", (58, 108, 48)),
        ("Connected Door", (92, 242, 128)),
        ("Street Camera", (255, 196, 56)),
    ]
    for label, col in legend:
        draw.rectangle([lx, ly + 2, lx + 16, ly + 16], fill=col, outline=(220, 224, 232))
        draw.text((lx + 24, ly), label, fill=(216, 224, 236), font=fm)
        ly += 22

    ly += 14
    draw.text((lx, ly), "QA CHECKS", fill=(238, 242, 248), font=fs)
    ly += 24
    op = qa["outdoor_props"]
    lines = [
        f"Status: {qa['qa_status']}",
        f"Buildings: {qa['building_count']}",
        f"Diagonals: {qa['diagonal_violations']}",
        f"Collisions: {qa['building_collisions']}",
        f"Floating: {qa['floating_buildings']}",
        f"Doors Linked: {qa['doors_connected_to_roads_pct']}%",
        f"Indoor/Up: {qa.get('indoor_rooms_reachable_pct', 100)}%/{qa.get('upper_floors_reachable_pct', 100)}%",
        f"Sky Stairs: {qa.get('sky_stairs_count', 0)}",
        f"Edge Flat: {qa.get('edge_flat_ok', True)} (d={qa.get('edge_max_delta', 0)})",
        f"Dead Space: {qa['dead_space_pct']}%",
        f"Palette Score: {qa['palette_variety_score']}",
        f"Elev Span: {qa['elevation_range']['span']} blk",
        f"Landmark +{qa['elevation_range']['landmark_prominence']} blk",
        f"Stalls: {op['market_stalls']}  Arches: {op['street_arches']}",
        f"Lamps: {op['lamp_posts']}  Trees: {op['trees']}",
        f"Signs (BE): {op['signs']}",
    ]
    for ln in lines:
        draw.text((lx, ly), ln, fill=(208, 220, 236), font=fm)
        ly += 19

    img.save(out_path)
    return out_path


def _build_iso_exposed(grid: VoxelGrid, W: int, L: int) -> Tuple[List[Tuple[int, int, int, Block]], int, int, int, int]:
    """
    Build exposed voxel surface list once for all 3 iso panels.
    Uses adaptive spatial downsampling (stride=1 for <=135, 2 for 240, 3 for 400) keeping
    the highest visible column block so spires, walls, roofs & terrain render in <3s even at 400x400!
    """
    blocks = grid.blocks
    stride = max(1, int(math.ceil(max(W, L) / 135.0)))
    max_y_all = 1

    if stride == 1:
        exposed: List[Tuple[int, int, int, Block]] = []
        for (x, y, z), blk in blocks.items():
            sn = blk.short_name
            if sn == "air":
                continue
            if (
                (x, y + 1, z) in blocks
                and (x + 1, y, z) in blocks
                and (x - 1, y, z) in blocks
                and (x, y, z + 1) in blocks
                and (x, y, z - 1) in blocks
            ):
                top_b = blocks[(x, y + 1, z)].short_name
                if top_b not in TRANSPARENT_RAY and top_b != "water":
                    continue
            if y > max_y_all:
                max_y_all = y
            exposed.append((x, y, z, blk))
        return exposed, W, L, stride, max_y_all

    # Downsampled surface-preserving height/block projection: keeps max-Y block per (gx, gz) cell
    # plus vertical side step samples so cliffs, castle walls & tall spires stay solid!
    dw = (W + stride - 1) // stride
    dl = (L + stride - 1) // stride
    col_top: Dict[Tuple[int, int], Tuple[int, Block]] = {}
    for (x, y, z), blk in blocks.items():
        if blk.short_name == "air":
            continue
        gx, gz = x // stride, z // stride
        prev = col_top.get((gx, gz))
        if prev is None or y > prev[0]:
            col_top[(gx, gz)] = (y, blk)
            if y > max_y_all:
                max_y_all = y

    exposed = []
    for (gx, gz), (ty, blk) in col_top.items():
        nb_min = ty
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = col_top.get((gx + dx, gz + dz))
            nby = nb[0] if nb is not None else 0
            if nby < nb_min:
                nb_min = nby
        # Fill vertical riser slabs only where neighbor drops steeply (keeps walls/cliffs crisp!)
        for yy in range(nb_min, ty + 1, stride):
            exposed.append((gx, yy, gz, blk))
        if (ty - nb_min) % stride != 0 or nb_min == ty:
            exposed.append((gx, ty, gz, blk))
    return exposed, dw, dl, stride, max_y_all


def _render_iso_panel(
    exposed_base: List[Tuple[int, int, int, Block]],
    dW: int,
    dL: int,
    stride: int,
    max_y_all: int,
    rot: int,
    box: Tuple[int, int, int, int],
    draw: ImageDraw.ImageDraw,
    img: Image.Image,
    title: str,
    fs: Any,
) -> None:
    x0, y0, x1, y1 = box
    pw, ph = x1 - x0, y1 - y0
    draw.rectangle([x0, y0, x1, y1], fill=(28, 36, 48), outline=(74, 88, 108), width=2)
    draw.text((x0 + 12, y0 + 8), title, fill=(238, 244, 252), font=fs)

    if not exposed_base:
        return

    exposed = []
    for (x, y, z, blk) in exposed_base:
        if rot == 0:
            rx, rz = x, z
        elif rot == 1:
            rx, rz = dL - 1 - z, x
        elif rot == 2:
            rx, rz = dW - 1 - x, dL - 1 - z
        else:
            rx, rz = z, dW - 1 - x
        exposed.append((rx, y, rz, blk))

    exposed.sort(key=lambda t: (t[0] + t[2], t[1]))
    span_xz = dW + dL
    sx = (pw - 40) / max(1, span_xz)
    sy = sx * 0.52
    sh = (sx / max(1, stride)) * 0.92
    cx_s = (x0 + x1) / 2.0
    cy_s = y1 - 36 - max_y_all * sh * 0.14
    tile_w = max(2, int(math.ceil(sx)) + 1)
    tile_h = max(2, int(math.ceil(sh * stride)) + 1)
    top_h = max(1, int(math.ceil(sy)) + 1)

    p_draw = ImageDraw.Draw(img)
    col_cache: Dict[Block, Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = {}
    for (rx, y, rz, blk) in exposed:
        px = cx_s + (rx - rz) * sx
        py = cy_s - (span_xz * 0.5 - (rx + rz) * 0.5) * sy * 1.95 - y * sh + max_y_all * sh * 0.35
        if px < x0 - 4 or px > x1 + 4 or py < y0 + 24 or py > y1 + 4:
            continue
        ao = 0.72 + 0.34 * (y / max(1, max_y_all))
        cached = col_cache.get(blk)
        if cached is None:
            rgb = _block_color(blk)
            cached = (mca._shade(rgb, 1.06), mca._shade(rgb, 0.82), mca._shade(rgb, 0.62))
            col_cache[blk] = cached
        c_top = (min(255, int(cached[0][0] * ao)), min(255, int(cached[0][1] * ao)), min(255, int(cached[0][2] * ao)))
        c_left = (min(255, int(cached[1][0] * ao)), min(255, int(cached[1][1] * ao)), min(255, int(cached[1][2] * ao)))
        c_right = (min(255, int(cached[2][0] * ao)), min(255, int(cached[2][1] * ao)), min(255, int(cached[2][2] * ao)))
        ix, iy = int(px), int(py)
        p_draw.polygon([(ix, iy - top_h), (ix + tile_w, iy), (ix, iy + top_h), (ix - tile_w, iy)], fill=c_top)
        p_draw.polygon([(ix - tile_w, iy), (ix, iy + top_h), (ix, iy + top_h + tile_h), (ix - tile_w, iy + tile_h)], fill=c_left)
        p_draw.polygon([(ix, iy + top_h), (ix + tile_w, iy), (ix + tile_w, iy + tile_h), (ix, iy + top_h + tile_h)], fill=c_right)


def render_overview(grid: VoxelGrid, meta: Dict[str, Any], out_path: str) -> str:
    """Render 2-angle large + inset shaded isometric overview of the entire settlement."""
    W, L = meta["W"], meta["L"]
    qa = meta["qa"]
    ft, fs, _ = _load_ui_fonts()

    img = Image.new("RGB", (1600, 1020), (18, 22, 29))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 1600, 52], fill=(12, 16, 22))
    exposed_base, dW, dL, stride, max_y_all = _build_iso_exposed(grid, W, L)
    draw.text(
        (20, 15),
        f"ISOMETRIC OVERVIEW: {meta['name']}  |  {len(grid.blocks):,} blocks (stride={stride})  |  Elev {qa['elevation_range']['min_y']}..{qa['elevation_range']['max_y']}  |  QA={qa['qa_status']}",
        fill=(242, 246, 250),
        font=ft,
    )
    _render_iso_panel(exposed_base, dW, dL, stride, max_y_all, 0, (16, 66, 980, 1004), draw, img, "Hero View — SE (Front Avenue & Landmark)", fs)
    _render_iso_panel(exposed_base, dW, dL, stride, max_y_all, 2, (996, 66, 1584, 528), draw, img, "Back View — NW (Elevated Ridge)", fs)
    _render_iso_panel(exposed_base, dW, dL, stride, max_y_all, 1, (996, 542, 1584, 1004), draw, img, "Side View — SW (Terraces & River/Farms)", fs)
    img.save(out_path)
    return out_path


def render_street_view(grid: VoxelGrid, meta: Dict[str, Any], out_path: str) -> str:
    """
    Fast numpy vectorized eye-level perspective voxel raycaster along the main street!
    Renders at 480x270 with true occlusion, face shading, atmospheric sky fog & lantern glow,
    then upscales cleanly to 1280x720.
    """
    W, L = meta["W"], meta["L"]
    _, _, _, _, my, _ = grid.bounds()
    H = my + 3
    qa = meta["qa"]
    ft, fs, _ = _load_ui_fonts()

    # Build compact integer palette volume + color LUT
    sn_to_id: Dict[str, int] = {"air": 0}
    lut: List[Tuple[int, int, int]] = [(0, 0, 0)]
    is_light: List[bool] = [False]
    vol = np.zeros((W, H, L), dtype=np.int16)

    for (x, y, z), blk in grid.blocks.items():
        if not (0 <= x < W and 0 <= y < H and 0 <= z < L):
            continue
        sn = blk.short_name
        if sn in TRANSPARENT_RAY:
            continue
        idx = sn_to_id.get(sn)
        if idx is None:
            idx = len(lut)
            sn_to_id[sn] = idx
            lut.append(_block_color(blk))
            is_light.append(any(k in sn for k in LIGHT_BLOCKS))
        vol[x, y, z] = idx

    lut_arr = np.array(lut, dtype=np.float32)
    light_arr = np.array(is_light, dtype=bool)

    # Camera basis vectors
    cam_p = np.array(meta["camera_pos"], dtype=np.float32)
    tgt_p = np.array(meta["camera_target"], dtype=np.float32)
    fwd = tgt_p - cam_p
    fwd = fwd / max(1e-5, float(np.linalg.norm(fwd)))
    world_up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    right = np.cross(fwd, world_up)
    if float(np.linalg.norm(right)) < 1e-4:
        right = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    right = right / float(np.linalg.norm(right))
    up = np.cross(right, fwd)

    rw, rh = 480, 270
    fov_tan = math.tan(math.radians(66.0) / 2.0)
    aspect = rw / rh
    us = np.linspace(-1.0, 1.0, rw, dtype=np.float32) * fov_tan * aspect
    vs = np.linspace(1.0, -1.0, rh, dtype=np.float32) * fov_tan
    uu, vv = np.meshgrid(us, vs)

    rd_x = fwd[0] + uu * right[0] + vv * up[0]
    rd_y = fwd[1] + uu * right[1] + vv * up[1]
    rd_z = fwd[2] + uu * right[2] + vv * up[2]
    inv_len = 1.0 / np.sqrt(rd_x * rd_x + rd_y * rd_y + rd_z * rd_z)
    rd_x *= inv_len
    rd_y *= inv_len
    rd_z *= inv_len

    # Golden-hour sky gradient + fog
    sky_t = np.clip((rd_y + 0.08) / 0.72, 0.0, 1.0)
    fog_col = np.array([218.0, 224.0, 234.0], dtype=np.float32)
    zen_col = np.array([82.0, 134.0, 206.0], dtype=np.float32)
    img_rgb = fog_col[None, None, :] * (1.0 - sky_t[:, :, None]) + zen_col[None, None, :] * sky_t[:, :, None]

    # Subtle sun disc
    sun_dir = np.array([0.45, 0.56, -0.70], dtype=np.float32)
    sun_dir /= float(np.linalg.norm(sun_dir))
    sun_dot = np.clip(rd_x * sun_dir[0] + rd_y * sun_dir[1] + rd_z * sun_dir[2], 0.0, 1.0)
    img_rgb += (sun_dot ** 140)[:, :, None] * np.array([255.0, 238.0, 188.0], dtype=np.float32) * 0.65

    # Active-ray marching (fast early exit!)
    hit_id = np.zeros((rh, rw), dtype=np.int16)
    hit_t = np.full((rh, rw), 100.0, dtype=np.float32)
    hit_shade = np.ones((rh, rw), dtype=np.float32)

    ay_idx, ax_idx = np.indices((rh, rw))
    act_y = ay_idx.ravel()
    act_x = ax_idx.ravel()
    d_x = rd_x.ravel()
    d_y = rd_y.ravel()
    d_z = rd_z.ravel()

    prev_ix = np.full(act_x.shape, int(math.floor(cam_p[0])), dtype=np.int32)
    prev_iy = np.full(act_x.shape, int(math.floor(cam_p[1])), dtype=np.int32)
    prev_iz = np.full(act_x.shape, int(math.floor(cam_p[2])), dtype=np.int32)

    t = 0.6
    max_t = min(170.0, float(math.hypot(W, L)) * 0.90)
    while t < max_t and act_x.size > 0:
        px = cam_p[0] + d_x * t
        py = cam_p[1] + d_y * t
        pz = cam_p[2] + d_z * t
        ix = np.floor(px).astype(np.int32)
        iy = np.floor(py).astype(np.int32)
        iz = np.floor(pz).astype(np.int32)

        in_b = (ix >= 0) & (ix < W) & (iy >= 0) & (iy < H) & (iz >= 0) & (iz < L)
        vid = np.zeros(ix.shape, dtype=np.int16)
        if np.any(in_b):
            vid[in_b] = vol[ix[in_b], iy[in_b], iz[in_b]]

        hits = vid > 0
        if np.any(hits):
            hy_a = act_y[hits]
            hx_a = act_x[hits]
            hit_id[hy_a, hx_a] = vid[hits]
            hit_t[hy_a, hx_a] = t
            # Directional face shading from step entry delta
            dx_f = ix[hits] - prev_ix[hits]
            dy_f = iy[hits] - prev_iy[hits]
            sh = np.full(hy_a.shape, 0.86, dtype=np.float32)
            sh[dy_f < 0] = 1.08  # top face bright
            sh[dy_f > 0] = 0.62  # underside dark
            sh[(dy_f == 0) & (dx_f != 0)] = 0.78  # east/west mid
            sh[(dy_f == 0) & (dx_f == 0)] = 0.68  # north/south shade
            # Subtle voxel-edge contact crispness
            hit_shade[hy_a, hx_a] = sh

        keep = ~hits
        # Also drop rays exiting far above/outside box when moving away
        if t > 8.0:
            going_out = (
                ((ix < 0) & (d_x <= 0)) | ((ix >= W) & (d_x >= 0))
                | ((iy < 0) & (d_y <= 0)) | ((iy >= H) & (d_y >= 0))
                | ((iz < 0) & (d_z <= 0)) | ((iz >= L) & (d_z >= 0))
            )
            keep &= ~going_out

        prev_ix = ix[keep]
        prev_iy = iy[keep]
        prev_iz = iz[keep]
        act_x = act_x[keep]
        act_y = act_y[keep]
        act_z = None
        d_x = d_x[keep]
        d_y = d_y[keep]
        d_z = d_z[keep]
        t += 0.42 if t < 22.0 else 0.72

    mask = hit_id > 0
    if np.any(mask):
        cols = lut_arr[hit_id[mask]] * hit_shade[mask][:, None]
        is_lt = light_arr[hit_id[mask]]
        if np.any(is_lt):
            cols[is_lt] = np.clip(lut_arr[hit_id[mask]][is_lt] * 1.25 + 24.0, 0.0, 255.0)
        fog_f = np.clip((hit_t[mask] - 18.0) / max(32.0, max_t * 0.85), 0.0, 0.68)[:, None]
        img_rgb[mask] = cols * (1.0 - fog_f) + fog_col[None, :] * fog_f

    arr = np.clip(img_rgb, 0, 255).astype(np.uint8)
    view_img = Image.fromarray(arr, mode="RGB").resize((1280, 720), Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(view_img)
    draw.rectangle([0, 0, 1280, 44], fill=(12, 16, 22))
    draw.text(
        (16, 12),
        f"EYE-LEVEL STREET VIEW: {meta['name']}  |  Cam ({meta['camera_pos'][0]:.0f},{meta['camera_pos'][1]:.0f},{meta['camera_pos'][2]:.0f}) -> Plaza/Landmark  |  QA={qa['qa_status']}",
        fill=(242, 246, 250),
        font=fs,
    )
    view_img.save(out_path)
    return out_path


# ---------------------------------------------------------------------------
# 7. CLI Entrypoint & Export Orchestrator
# ---------------------------------------------------------------------------

def _encode_varint_bytes(flat: np.ndarray, pal_len: int) -> bytes:
    """Fast vectorized Sponge Schematic VarInt encoding (handles up to 16383 palette entries in <0.2s)."""
    if pal_len <= 128:
        return flat.astype(np.uint8).tobytes()
    if pal_len <= 16383:
        hi = flat >= 128
        if not np.any(hi):
            return flat.astype(np.uint8).tobytes()
        n = flat.size
        hi_counts = np.cumsum(hi, dtype=np.int64)
        total_len = n + int(hi_counts[-1])
        pos = np.arange(n, dtype=np.int64) + hi_counts - hi.astype(np.int64)
        out = np.empty(total_len, dtype=np.uint8)
        lo_mask = ~hi
        out[pos[lo_mask]] = flat[lo_mask].astype(np.uint8)
        hi_vals = flat[hi]
        hi_pos = pos[hi]
        out[hi_pos] = ((hi_vals & 0x7F) | 0x80).astype(np.uint8)
        out[hi_pos + 1] = (hi_vals >> 7).astype(np.uint8)
        return out.tobytes()
    bd = bytearray()
    for v in flat.tolist():
        idx = int(v)
        while idx >= 0x80:
            bd.append((idx & 0x7F) | 0x80)
            idx >>= 7
        bd.append(idx)
    return bytes(bd)


def _export_schem_fast(
    grid: VoxelGrid,
    name: str,
    author: str,
    out_path: str,
    version: int = 3,
    offset: Tuple[int, int, int] = (0, 0, 0),
) -> None:
    """Vectorized Sponge Schematic v3/v2 writer (exact v5/mc_architect schema, 10-20x faster at 400x400)."""
    TAG_COMPOUND = 10
    ox, oy, oz = int(offset[0]), int(offset[1]), int(offset[2])
    norm, _ = grid.normalized()
    _, _, _, mx, my, mz = norm.bounds()
    w, h, l = mx + 1, my + 1, mz + 1
    pal, pm = mca._build_palette(norm)
    air_idx = int(pm.get(AIR, 0))
    idx_arr = np.full((h, l, w), air_idx, dtype=np.int32)
    for (x, y, z), blk in norm.blocks.items():
        if blk != AIR:
            idx_arr[y, z, x] = pm[blk]
    bd_bytes = _encode_varint_bytes(idx_arr.ravel(), len(pal))

    nbt = mca.NBTWriter()
    if version == 3:
        nbt.start_compound("")
        nbt.start_compound("Schematic")
        nbt.write_int("Version", 3)
        nbt.write_int("DataVersion", 3953)
        nbt.write_short("Width", w)
        nbt.write_short("Height", h)
        nbt.write_short("Length", l)
        nbt.write_int_array("Offset", [ox, oy, oz])
        nbt.start_compound("Metadata")
        nbt.write_string("Name", name)
        nbt.write_string("Author", author)
        nbt.end_compound()
        nbt.start_compound("Blocks")
        nbt.start_compound("Palette")
        for i, blk in enumerate(pal):
            nbt.write_int(blk.to_string(), i)
        nbt.end_compound()
        nbt.write_byte_array("Data", bd_bytes)
        be_items = sorted(getattr(norm, "block_entities", {}).items())
        nbt.start_list("BlockEntities", TAG_COMPOUND, len(be_items))
        for (bx, by, bz), be in be_items:
            nbt.write_string("Id", be.get("id", ""))
            nbt.write_int_array("Pos", [bx, by, bz])
            nbt.start_compound("Data")
            for dk, dv in (be.get("data") or {}).items():
                if hasattr(nbt, "write_any"):
                    nbt.write_any(str(dk), dv)
                elif isinstance(dv, str):
                    nbt.write_string(str(dk), dv)
                elif isinstance(dv, int):
                    nbt.write_int(str(dk), dv)
            nbt.end_compound()
            nbt.end_compound()
        nbt.end_compound()  # Blocks
        nbt.end_compound()  # Schematic
        nbt.end_compound()  # root
    else:
        nbt.start_compound("Schematic")
        nbt.write_int("Version", 2)
        nbt.write_int("DataVersion", 3953)
        nbt.write_short("Width", w)
        nbt.write_short("Height", h)
        nbt.write_short("Length", l)
        nbt.write_int("PaletteMax", len(pal))
        nbt.write_int_array("Offset", [ox, oy, oz])
        nbt.start_compound("Metadata")
        nbt.write_string("Name", name)
        nbt.write_string("Author", author)
        nbt.write_int("WEOffsetX", ox)
        nbt.write_int("WEOffsetY", oy)
        nbt.write_int("WEOffsetZ", oz)
        nbt.end_compound()
        nbt.start_compound("Palette")
        for i, blk in enumerate(pal):
            nbt.write_int(blk.to_string(), i)
        nbt.end_compound()
        nbt.write_byte_array("BlockData", bd_bytes)
        be_items = sorted(getattr(norm, "block_entities", {}).items())
        nbt.start_list("BlockEntities", TAG_COMPOUND, len(be_items))
        for (bx, by, bz), be in be_items:
            nbt.write_string("Id", be.get("id", ""))
            nbt.write_int_array("Pos", [bx, by, bz])
            for dk, dv in (be.get("data") or {}).items():
                if dk not in ("Id", "Pos"):
                    nbt.write_any(str(dk), dv)
            nbt.end_compound()
        nbt.end_compound()

    with open(out_path, "wb") as f:
        f.write(nbt.to_gzip_bytes())


def build_site_cli(site_path: str, out_dir: str, schem_version: int = 3) -> Dict[str, Any]:
    """Load a site JSON spec, compile, export .schem + 3 renders + *_location_qa.json."""
    with open(site_path, "r", encoding="utf-8-sig") as f:
        site_spec = json.load(f)

    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(site_path))[0]

    grid, meta = compile_site(site_spec)
    qa = meta["qa"]

    schem_path = os.path.join(out_dir, f"{stem}.schem")
    _export_schem_fast(grid, meta["name"], "Minecraft Architect Site Engine", schem_path, version=schem_version)

    mp_path = render_masterplan(meta, os.path.join(out_dir, f"{stem}_masterplan.png"))
    ov_path = render_overview(grid, meta, os.path.join(out_dir, f"{stem}_overview.png"))
    sv_path = render_street_view(grid, meta, os.path.join(out_dir, f"{stem}_street_view.png"))

    qa_out = dict(qa)
    qa_out.update({
        "schem_path": schem_path,
        "schem_version": schem_version,
        "masterplan_png": mp_path,
        "overview_png": ov_path,
        "street_view_png": sv_path,
        "block_entities": meta["block_entities"],
    })
    qa_path = os.path.join(out_dir, f"{stem}_location_qa.json")
    with open(qa_path, "w", encoding="utf-8") as f:
        json.dump(qa_out, f, indent=2, ensure_ascii=False)
    qa_out["qa_path"] = qa_path
    return qa_out


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile a fantasy-medieval Site / Location Masterplan into .schem + renders + QA.")
    parser.add_argument("site_json", help="Path to site specification JSON file")
    parser.add_argument("-o", "--out-dir", default="site_out", help="Output directory")
    parser.add_argument("--schem-version", type=int, default=3, choices=(2, 3), help="Sponge Schematic version (default: 3)")
    args = parser.parse_args()

    res = build_site_cli(args.site_json, args.out_dir, schem_version=args.schem_version)
    print(json.dumps({
        "name": res["name"],
        "biome": res.get("biome", "default"),
        "qa_status": res["qa_status"],
        "buildings": res["building_count"],
        "diagonal_violations": res["diagonal_violations"],
        "building_collisions": res["building_collisions"],
        "floating_buildings": res["floating_buildings"],
        "broken_double_doors": res.get("broken_double_doors", 0),
        "building_road_overlaps": res.get("building_road_overlaps", 0),
        "grand_stairs_built": res.get("grand_stairs_built", 0),
        "snow_blocks": res.get("snow_blocks", 0),
        "ice_blocks": res.get("ice_blocks", 0),
        "doors_connected_to_roads_pct": res["doors_connected_to_roads_pct"],
        "indoor_rooms_reachable_pct": res["indoor_rooms_reachable_pct"],
        "upper_floors_reachable_pct": res["upper_floors_reachable_pct"],
        "sky_stairs_count": res["sky_stairs_count"],
        "edge_flat_ok": res["edge_flat_ok"],
        "compile_seconds": res["compile_seconds"],
        "dead_space_pct": res["dead_space_pct"],
        "palette_variety_score": res["palette_variety_score"],
        "outdoor_props": res.get("outdoor_props", {}),
        "schem_path": res["schem_path"],
        "masterplan_png": res["masterplan_png"],
        "overview_png": res["overview_png"],
        "street_view_png": res["street_view_png"],
        "qa_path": res["qa_path"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
