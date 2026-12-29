#!/usr/bin/env python3
"""
Minecraft Architect v4 - Agent-Native Voxel Engine (Forma-style CLI):
  palette  : Color-theory palette synthesizer (Hue Shifting + 60-30-10 + Value Contrast)
  eval     : Compile Blueprint DSL JSON into detailed voxel scene
  inspect  : Full multi-modal visibility (overview.png + elevations.png + cutaways.png + inspect.json)
  tx       : Atomic transactional blueprint edits (add_detail, patch_volume, set_palette, undo)
  export   : Export .litematic, .schem, .nbt, .mcfunction
  build    : One-shot eval + inspect + export
  scan     : Convert existing .litematic or .nbt into starter blueprint.json
"""

import argparse
import os as _os, sys as _sys
_SCRIPT_DIR = _os.path.dirname(_os.path.abspath(__file__))
if _SCRIPT_DIR not in _sys.path:
    _sys.path.insert(0, _SCRIPT_DIR)
import v5_extensions as v5
import v14_architecture_engine as v14
import v15_vision_engine as v15
import dataset_hub as dhub
import colorsys
import gzip
import hashlib
import io
import json
import math
import os
import shutil
import struct
import tempfile
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 1. Block State & Color-Theory Material Catalog
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Block:
    name: str
    props: Tuple[Tuple[str, str], ...] = ()

    @staticmethod
    def parse(spec: str) -> "Block":
        spec = spec.strip()
        if "[" in spec and spec.endswith("]"):
            base, rest = spec.split("[", 1)
            rest = rest[:-1]
            pairs = []
            for item in rest.split(","):
                if "=" in item:
                    k, v = item.split("=", 1)
                    pairs.append((k.strip(), v.strip()))
            pairs.sort()
            name = base if ":" in base else f"minecraft:{base}"
            return Block(name, tuple(pairs))
        name = spec if ":" in spec else f"minecraft:{spec}"
        return Block(name, ())

    def with_props(self, **kwargs: str) -> "Block":
        d = dict(self.props)
        for k, v in kwargs.items():
            d[k] = str(v)
        return Block(self.name, tuple(sorted(d.items())))

    def to_string(self) -> str:
        if not self.props:
            return self.name
        return f"{self.name}[" + ",".join(f"{k}={v}" for k, v in self.props) + "]"

    @property
    def short_name(self) -> str:
        return self.name.split(":", 1)[-1]


AIR = Block("minecraft:air")

LIGHT_EMISSION = {
    "lantern": 15, "soul_lantern": 10, "sea_lantern": 15, "glowstone": 15,
    "shroomlight": 15, "campfire": 15, "soul_campfire": 10, "lava": 15,
    "torch": 14, "wall_torch": 14, "end_rod": 14, "ochre_froglight": 15,
    "blast_furnace": 13, "furnace": 13, "redstone_lamp": 15, "candle": 9,
}

# Rich RGB catalog for color-theory math & rendering
BLOCK_COLORS: Dict[str, Tuple[int, int, int]] = {
    "water": (56, 118, 198),
    "chiseled_bookshelf": (162, 126, 78),
    "decorated_pot": (152, 92, 72),
    "scaffolding": (204, 174, 108),
    "candle": (236, 224, 186),
    "purple_candle": (132, 54, 178),
    "red_candle": (176, 46, 42),
    "cake": (244, 236, 228),
    "sea_pickle": (98, 122, 62),
    "smithing_table": (68, 72, 84),
    "stonecutter": (134, 134, 134),
    "ender_chest": (36, 58, 62),
    "soul_sand": (82, 64, 52),
    "nether_wart": (146, 36, 44),
    "composter": (118, 82, 48),
    "beehive": (172, 138, 86),
    "copper_bulb": (198, 126, 78),
    "end_rod": (242, 236, 226),
    "enchanting_table": (105, 38, 125),
    "brewing_stand": (185, 165, 95),
    "purple_carpet": (122, 42, 168),
    "magenta_carpet": (178, 68, 162),
    "cyan_carpet": (36, 134, 148),
    "gray_carpet": (74, 78, 84),
    "amethyst_cluster": (166, 108, 224),
    "chiseled_deepslate": (64, 66, 74),
    "purple_stained_glass_pane": (140, 74, 198),
    "ochre_froglight": (244, 226, 148),
    "red_bed": (168, 36, 36),
    # Dark stones & slates
    "black_concrete": (26, 28, 32), "polished_blackstone": (48, 44, 52),
    "polished_blackstone_bricks": (52, 48, 56), "polished_blackstone_brick_stairs": (48, 44, 52),
    "polished_blackstone_brick_slab": (48, 44, 52), "polished_blackstone_wall": (50, 46, 54),
    "deepslate_tiles": (56, 56, 62), "deepslate_tile_stairs": (56, 56, 62),
    "deepslate_tile_slab": (56, 56, 62), "deepslate_bricks": (70, 70, 76),
    "deepslate_brick_stairs": (66, 66, 72), "deepslate_brick_slab": (66, 66, 72),
    "deepslate_brick_wall": (68, 68, 74), "cobbled_deepslate": (74, 74, 80),
    "polished_deepslate": (78, 78, 84), "polished_deepslate_stairs": (78, 78, 84),
    "polished_deepslate_slab": (78, 78, 84), "basalt": (82, 82, 88),
    "gray_concrete": (64, 68, 72), "tuff": (108, 110, 102), "tuff_bricks": (102, 106, 98),
    "tuff_brick_stairs": (102, 106, 98), "tuff_brick_slab": (102, 106, 98),
    "tuff_brick_wall": (102, 106, 98),
    # Mid & light stones
    "cobblestone": (128, 128, 128), "cobblestone_stairs": (128, 128, 128),
    "cobblestone_slab": (128, 128, 128), "cobblestone_wall": (128, 128, 128),
    "mossy_cobblestone": (108, 124, 102), "stone_bricks": (124, 124, 124),
    "stone_brick_stairs": (124, 124, 124), "stone_brick_slab": (124, 124, 124),
    "stone_brick_wall": (124, 124, 124), "mossy_stone_bricks": (110, 126, 104),
    "andesite": (136, 136, 138), "polished_andesite": (142, 144, 144),
    "smooth_stone": (162, 162, 162), "smooth_stone_slab": (162, 162, 162),
    "light_gray_concrete": (134, 134, 128), "diorite": (196, 196, 198),
    "calcite": (224, 224, 218), "smooth_quartz": (238, 234, 226),
    "smooth_quartz_stairs": (238, 234, 226), "smooth_quartz_slab": (238, 234, 226),
    "white_concrete": (214, 218, 220), "white_concrete_powder": (224, 226, 226),
    "white_wool": (236, 236, 236), "bone_block": (228, 224, 204),
    # Warm clays, bricks, sandstones, terracottas
    "nether_bricks": (48, 26, 30), "red_nether_bricks": (74, 16, 20),
    "bricks": (150, 92, 78), "brick_stairs": (150, 92, 78), "brick_slab": (150, 92, 78),
    "granite": (154, 108, 92), "polished_granite": (158, 110, 94),
    "terracotta": (152, 94, 68), "red_terracotta": (146, 66, 52),
    "orange_terracotta": (162, 84, 38), "yellow_terracotta": (186, 134, 38),
    "white_terracotta": (208, 178, 162), "cyan_terracotta": (88, 92, 94),
    "mud_bricks": (136, 104, 80), "mud_brick_stairs": (136, 104, 80),
    "mud_brick_slab": (136, 104, 80), "mud_brick_wall": (136, 104, 80),
    "packed_mud": (144, 108, 82), "dripstone_block": (134, 108, 92),
    "sandstone": (218, 206, 162), "smooth_sandstone": (224, 214, 170),
    "sandstone_stairs": (218, 206, 162), "sandstone_slab": (218, 206, 162),
    "sandstone_wall": (218, 206, 162), "red_sandstone": (182, 98, 36),
    "red_sandstone_stairs": (182, 98, 36), "red_sandstone_slab": (182, 98, 36),
    # Woods
    "dark_oak_log": (54, 40, 26), "stripped_dark_oak_log": (74, 54, 34),
    "dark_oak_planks": (68, 46, 24), "dark_oak_stairs": (64, 44, 24),
    "dark_oak_slab": (64, 44, 24), "dark_oak_trapdoor": (60, 40, 22),
    "dark_oak_door": (62, 42, 22), "dark_oak_fence": (64, 44, 24), "dark_oak_button": (60, 40, 22),
    "spruce_log": (66, 46, 28), "stripped_spruce_log": (116, 90, 56),
    "spruce_planks": (114, 84, 52), "spruce_stairs": (110, 80, 48),
    "spruce_slab": (110, 80, 48), "spruce_trapdoor": (96, 68, 42),
    "spruce_door": (98, 70, 44), "spruce_fence": (106, 78, 48), "spruce_button": (104, 76, 46),
    "oak_log": (110, 86, 56), "stripped_oak_log": (176, 144, 92),
    "oak_planks": (166, 134, 82), "oak_stairs": (166, 134, 82),
    "oak_slab": (166, 134, 82), "oak_fence": (156, 124, 76),
    "oak_trapdoor": (148, 114, 68), "oak_door": (142, 108, 62), "oak_button": (152, 120, 74),
    "birch_planks": (198, 182, 128), "stripped_birch_log": (196, 178, 122),
    "birch_door": (208, 194, 146), "stripped_jungle_log": (170, 132, 92),
    "mangrove_planks": (118, 54, 48), "mangrove_stairs": (118, 54, 48), "mangrove_slab": (118, 54, 48),
    "cherry_planks": (228, 178, 174), "cherry_stairs": (228, 178, 174), "cherry_slab": (228, 178, 174),
    "cherry_log": (56, 34, 42), "bamboo_planks": (198, 174, 84),
    "warped_planks": (44, 108, 104), "warped_stairs": (44, 108, 104), "warped_slab": (44, 108, 104),
    "crimson_planks": (102, 48, 70), "crimson_stairs": (102, 48, 70), "crimson_slab": (102, 48, 70),
    # Metals, copper, prismarine
    "copper_block": (194, 108, 78), "cut_copper_slab": (190, 106, 76),
    "exposed_copper": (158, 122, 102), "weathered_copper": (104, 152, 114),
    "oxidized_copper": (82, 162, 132), "oxidized_cut_copper": (78, 156, 128),
    "oxidized_cut_copper_stairs": (74, 152, 124), "oxidized_cut_copper_slab": (74, 152, 124),
    "weathered_cut_copper": (104, 152, 114), "weathered_cut_copper_stairs": (104, 152, 114),
    "weathered_cut_copper_slab": (104, 152, 114),
    "granite_stairs": (152, 106, 88), "granite_slab": (152, 106, 88),
    "andesite_stairs": (134, 134, 136), "andesite_slab": (134, 134, 136),
    "cobblestone_stairs": (122, 122, 122), "cobblestone_slab": (122, 122, 122),
    "prismarine_bricks": (98, 172, 158), "prismarine_brick_stairs": (98, 172, 158),
    "prismarine_brick_slab": (98, 172, 158), "dark_prismarine": (52, 92, 76),
    "dark_prismarine_stairs": (52, 92, 76), "dark_prismarine_slab": (52, 92, 76),
    "lightning_rod": (206, 122, 86), "iron_block": (212, 212, 214), "iron_bars": (132, 136, 138),
    "iron_trapdoor": (204, 204, 206), "iron_door": (204, 204, 206), "chain": (62, 66, 74),
    "cyan_concrete": (34, 132, 148), "teal_wool": (24, 136, 144),
    # Glass, wools, lights, props, foliage
    "glass_pane": (166, 212, 228), "white_stained_glass_pane": (222, 232, 238),
    "orange_stained_glass_pane": (224, 158, 84), "light_blue_stained_glass_pane": (128, 194, 236),
    "light_gray_stained_glass_pane": (172, 180, 184), "magenta_stained_glass_pane": (208, 86, 196),
    "cyan_stained_glass_pane": (76, 152, 176), "yellow_stained_glass_pane": (232, 212, 82),
    "red_wool": (162, 40, 34), "orange_wool": (238, 118, 28), "yellow_wool": (246, 198, 42),
    "cyan_wool": (24, 138, 146), "blue_wool": (54, 62, 156), "green_wool": (84, 110, 28),
    "lantern": (250, 202, 86), "soul_lantern": (98, 224, 232), "sea_lantern": (184, 236, 228),
    "glowstone": (244, 210, 118), "ochre_froglight": (248, 236, 176), "torch": (252, 214, 96),
    "campfire": (244, 136, 48), "lava": (236, 102, 24), "barrel": (134, 98, 62),
    "chest": (166, 118, 52), "crafting_table": (144, 102, 62), "blast_furnace": (96, 98, 102),
    "furnace": (118, 118, 118), "anvil": (68, 68, 72), "cauldron": (64, 64, 68),
    "grindstone": (138, 138, 138), "bookshelf": (152, 118, 72), "red_bed": (182, 48, 44),
    "red_carpet": (168, 44, 40), "brown_carpet": (114, 74, 44), "white_carpet": (236, 236, 236),
    "hay_block": (184, 152, 44), "dirt": (134, 96, 68), "grass_block": (112, 158, 74),
    "dirt_path": (154, 132, 84), "poppy": (214, 52, 48), "dandelion": (242, 214, 62),
    "oak_leaves": (74, 126, 52), "spruce_leaves": (58, 92, 60), "azalea_leaves": (92, 138, 62),
    "flowering_azalea_leaves": (108, 148, 86), "cherry_leaves": (236, 174, 198),
    "warped_wart_block": (28, 124, 122), "amethyst_block": (138, 98, 196),
    "stone_button": (130, 130, 130), "polished_blackstone_button": (50, 46, 54),
    "moss_block": (98, 134, 52), "moss_carpet": (104, 142, 56),
    "coarse_dirt": (118, 84, 58), "gravel": (132, 130, 130),
    "smoker": (104, 102, 100), "lectern": (158, 122, 74), "flower_pot": (132, 72, 56),
    "potted_poppy": (176, 62, 52), "potted_fern": (76, 126, 64), "potted_azalea_bush": (92, 142, 68),
    "potted_cornflower": (76, 114, 178), "potted_allium": (162, 102, 184),
    "spruce_fence_gate": (106, 78, 48), "oak_fence_gate": (156, 124, 76),
    "dark_oak_fence_gate": (64, 44, 24), "cobbled_deepslate_stairs": (74, 74, 80),
    "cobbled_deepslate_slab": (74, 74, 80), "cobbled_deepslate_wall": (74, 74, 80),
    "polished_diorite": (204, 204, 206), "birch_log": (212, 208, 200),
    # 26.3 Pale Oak, Acacia, Bamboo, Mossy & Banner entries
    "pale_oak_planks": (222, 214, 206), "stripped_pale_oak_log": (212, 204, 194),
    "pale_oak_log": (90, 82, 78), "pale_oak_stairs": (222, 214, 206),
    "pale_oak_slab": (222, 214, 206), "pale_oak_trapdoor": (214, 204, 194),
    "pale_oak_fence": (212, 204, 194), "pale_oak_fence_gate": (212, 204, 194),
    "pale_oak_button": (214, 204, 194), "pale_oak_door": (218, 210, 200),
    "acacia_planks": (168, 90, 50), "acacia_stairs": (168, 90, 50),
    "acacia_slab": (168, 90, 50), "acacia_fence_gate": (168, 90, 50),
    "bamboo_stairs": (198, 174, 84), "bamboo_slab": (198, 174, 84),
    "bamboo_fence_gate": (198, 174, 84),
    "red_nether_brick_stairs": (74, 16, 20), "red_nether_brick_slab": (74, 16, 20),
    "red_nether_brick_wall": (74, 16, 20),
    "mossy_cobblestone_stairs": (108, 124, 102), "mossy_cobblestone_slab": (108, 124, 102),
    "mossy_stone_brick_stairs": (110, 126, 104), "mossy_stone_brick_slab": (110, 126, 104),
    "birch_fence_gate": (198, 182, 128), "cherry_fence_gate": (228, 178, 174),
    "mangrove_fence_gate": (118, 54, 48), "warped_fence_gate": (44, 108, 104),
    "crimson_fence_gate": (102, 48, 70),
    "red_wall_banner": (162, 40, 34), "white_wall_banner": (236, 236, 236),
    "cyan_wall_banner": (28, 134, 148), "purple_wall_banner": (122, 42, 168),
    "brown_wall_banner": (114, 74, 44), "blue_wall_banner": (54, 62, 156),
    "orange_wall_banner": (238, 118, 28), "green_wall_banner": (84, 110, 28),
    "black_wall_banner": (28, 30, 34), "red_banner": (162, 40, 34),
    "white_banner": (236, 236, 236), "cyan_banner": (28, 134, 148),
    "purple_banner": (122, 42, 168), "brown_banner": (114, 74, 44),
    "blue_banner": (54, 62, 156), "glass": (166, 212, 228),
    "light_blue_stained_glass": (128, 194, 236), "orange_stained_glass": (224, 158, 84),
    "white_stained_glass": (222, 232, 238), "cyan_stained_glass": (76, 152, 176),
    "magenta_stained_glass": (208, 86, 196), "purple_stained_glass": (140, 74, 198),
    "cracked_deepslate_bricks": (64, 64, 70), "polished_deepslate_wall": (62, 62, 68),
    "water_cauldron": (58, 92, 148), "spruce_wall_sign": (114, 84, 52),
    "spruce_sign": (114, 84, 52), "dark_oak_wall_sign": (64, 44, 24),
    "cornflower": (72, 108, 206), "allium": (176, 118, 204),
    "azure_bluet": (222, 224, 214), "oxeye_daisy": (232, 232, 218),
    "blue_orchid": (62, 184, 212),
}

WALL_POOL = [
    "deepslate_bricks", "cobbled_deepslate", "tuff_bricks", "stone_bricks", "andesite", "smooth_stone", "diorite", "calcite",
    "smooth_quartz", "white_concrete", "bone_block", "bricks", "granite", "terracotta", "red_terracotta",
    "orange_terracotta", "white_terracotta", "mud_bricks", "packed_mud", "dripstone_block", "moss_block",
    "sandstone", "smooth_sandstone", "red_sandstone", "spruce_planks", "oak_planks", "birch_planks", "pale_oak_planks",
    "stripped_pale_oak_log", "acacia_planks", "bamboo_planks", "red_nether_bricks",
    "cherry_planks", "warped_planks", "crimson_planks", "prismarine_bricks", "dark_prismarine",
    "oxidized_cut_copper", "cyan_terracotta", "gray_concrete", "light_gray_concrete",
]

FRAME_POOL = [
    ("dark_oak_log", "stripped_dark_oak_log", "dark_oak_trapdoor", "dark_oak_fence", "dark_oak_button", "dark_oak_door"),
    ("spruce_log", "stripped_spruce_log", "spruce_trapdoor", "spruce_fence", "spruce_button", "spruce_door"),
    ("oak_log", "stripped_oak_log", "oak_trapdoor", "oak_fence", "oak_button", "oak_door"),
    ("pale_oak_log", "stripped_pale_oak_log", "pale_oak_trapdoor", "pale_oak_fence", "pale_oak_button", "pale_oak_door"),
    ("cherry_log", "stripped_birch_log", "oak_trapdoor", "oak_fence", "oak_button", "birch_door"),
    ("cobbled_deepslate", "deepslate_bricks", "dark_oak_trapdoor", "cobbled_deepslate_wall", "polished_blackstone_button", "dark_oak_door"),
    ("deepslate_bricks", "polished_deepslate", "iron_trapdoor", "cobblestone_wall", "polished_blackstone_button", "iron_door"),
    ("polished_blackstone_bricks", "polished_blackstone", "iron_trapdoor", "polished_blackstone_wall", "polished_blackstone_button", "iron_door"),
    ("iron_block", "polished_deepslate", "iron_trapdoor", "iron_bars", "stone_button", "iron_door"),
]

ROOF_POOL = [
    ("deepslate_tile_stairs", "deepslate_tile_slab", "deepslate_tiles"),
    ("cobbled_deepslate_stairs", "cobbled_deepslate_slab", "cobbled_deepslate"),
    ("deepslate_brick_stairs", "deepslate_brick_slab", "deepslate_bricks"),
    ("polished_blackstone_brick_stairs", "polished_blackstone_brick_slab", "polished_blackstone_bricks"),
    ("red_nether_brick_stairs", "red_nether_brick_slab", "red_nether_bricks"),
    ("spruce_stairs", "spruce_slab", "spruce_planks"),
    ("dark_oak_stairs", "dark_oak_slab", "dark_oak_planks"),
    ("pale_oak_stairs", "pale_oak_slab", "pale_oak_planks"),
    ("acacia_stairs", "acacia_slab", "acacia_planks"),
    ("bamboo_stairs", "bamboo_slab", "bamboo_planks"),
    ("oxidized_cut_copper_stairs", "oxidized_cut_copper_slab", "oxidized_cut_copper"),
    ("prismarine_brick_stairs", "prismarine_brick_slab", "prismarine_bricks"),
    ("dark_prismarine_stairs", "dark_prismarine_slab", "dark_prismarine"),
    ("warped_stairs", "warped_slab", "warped_planks"),
    ("crimson_stairs", "crimson_slab", "crimson_planks"),
    ("brick_stairs", "brick_slab", "bricks"),
    ("mud_brick_stairs", "mud_brick_slab", "mud_bricks"),
    ("mangrove_stairs", "mangrove_slab", "mangrove_planks"),
    ("red_sandstone_stairs", "red_sandstone_slab", "red_sandstone"),
    ("sandstone_stairs", "sandstone_slab", "sandstone"),
    ("tuff_brick_stairs", "tuff_brick_slab", "tuff_bricks"),
    ("stone_brick_stairs", "stone_brick_slab", "stone_bricks"),
    ("cherry_stairs", "cherry_slab", "cherry_planks"),
]


def rgb_to_hsv(rgb: Tuple[int, int, int]) -> Tuple[float, float, float]:
    return colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)


def block_hsv(name: str) -> Tuple[float, float, float]:
    sn = name.split(":", 1)[-1]
    return rgb_to_hsv(BLOCK_COLORS.get(sn, (150, 150, 150)))


def hue_dist(h1: float, h2: float) -> float:
    d = abs(h1 - h2)
    return min(d, 1.0 - d)


_ROOF_FAMILY_MAP: Dict[str, str] = {
    "deepslate_tiles": "deepslate",
    "deepslate_tile_stairs": "deepslate",
    "deepslate_bricks": "deepslate",
    "deepslate_brick_stairs": "deepslate",
    "cracked_deepslate_bricks": "deepslate",
    "cobbled_deepslate": "deepslate",
    "cobbled_deepslate_stairs": "deepslate",
    "polished_deepslate": "deepslate",
    "polished_deepslate_stairs": "deepslate",
    "spruce_planks": "spruce_dark_oak",
    "spruce_stairs": "spruce_dark_oak",
    "dark_oak_planks": "spruce_dark_oak",
    "dark_oak_stairs": "spruce_dark_oak",
    "oak_planks": "warm_wood",
    "oak_stairs": "warm_wood",
    "oxidized_cut_copper": "copper",
    "oxidized_cut_copper_stairs": "copper",
    "oxidized_copper": "copper",
    "weathered_cut_copper": "copper",
    "weathered_cut_copper_stairs": "copper",
    "weathered_copper": "copper",
    "bricks": "brick_clay",
    "brick_stairs": "brick_clay",
    "granite": "brick_clay",
    "granite_stairs": "brick_clay",
    "terracotta": "brick_clay",
    "mud_bricks": "brick_clay",
    "mud_brick_stairs": "brick_clay",
    "stone_bricks": "stone",
    "stone_brick_stairs": "stone",
    "mossy_stone_bricks": "stone",
    "mossy_stone_brick_stairs": "stone",
    "cobblestone": "stone",
    "cobblestone_stairs": "stone",
    "andesite": "stone",
    "andesite_stairs": "stone",
    "tuff_bricks": "stone",
    "tuff_brick_stairs": "stone",
    "polished_blackstone_bricks": "blackstone",
    "polished_blackstone_brick_stairs": "blackstone",
    "blackstone": "blackstone",
    "polished_blackstone": "blackstone",
    "dark_prismarine": "prismarine",
    "dark_prismarine_stairs": "prismarine",
    "prismarine_bricks": "prismarine",
    "prismarine_brick_stairs": "prismarine",
    "warped_planks": "warped",
    "warped_stairs": "warped",
    "crimson_planks": "crimson_wood",
    "crimson_stairs": "crimson_wood",
    "mangrove_planks": "crimson_wood",
    "mangrove_stairs": "crimson_wood",
    "cherry_planks": "crimson_wood",
    "cherry_stairs": "crimson_wood",
    "red_nether_bricks": "nether_red",
    "red_nether_brick_stairs": "nether_red",
    "nether_bricks": "nether_red",
    "nether_brick_stairs": "nether_red",
    "pale_oak_planks": "pale_wood",
    "pale_oak_stairs": "pale_wood",
    "birch_planks": "pale_wood",
    "birch_stairs": "pale_wood",
    "sandstone": "sandstone",
    "sandstone_stairs": "sandstone",
    "red_sandstone": "red_sandstone",
    "red_sandstone_stairs": "red_sandstone",
    "acacia_planks": "red_sandstone",
    "acacia_stairs": "red_sandstone",
    "bamboo_planks": "sandstone",
    "bamboo_stairs": "sandstone",
}


def _roof_families_compatible(blk_a: str, blk_b: str) -> bool:
    """Return True strictly when two roof materials belong to the same cohesive material family."""
    a = (blk_a or "").split(":", 1)[-1]
    b = (blk_b or "").split(":", 1)[-1]
    if not a or not b:
        return False
    if a == b:
        return True
    fa = _ROOF_FAMILY_MAP.get(a)
    fb = _ROOF_FAMILY_MAP.get(b)
    if fa is None or fb is None:
        return False
    return fa == fb


def _roof_texture_pair(roof_stair: str, roof_block: str, pal: Optional[Dict[str, Any]] = None) -> Tuple[str, str, str, str, str]:
    """Return (alt_stair, alt_slab, alt_block, moss_stair, moss_block) strictly within ONE material family."""
    sn = (roof_block or "").split(":", 1)[-1]
    if pal and pal.get("roof_alt") and pal.get("roof_alt_block"):
        alt_st = pal["roof_alt"].split(":", 1)[-1]
        alt_blk = pal["roof_alt_block"].split(":", 1)[-1]
        # Reject incompatible cross-family pairs (e.g. deepslate_tiles + dark_prismarine)!
        if _roof_families_compatible(sn, alt_blk) and _roof_families_compatible(roof_stair, alt_st):
            alt_sl = alt_st.replace("_stairs", "_slab") if alt_st.endswith("_stairs") else pal.get("roof_slab", "deepslate_tile_slab")
            is_stone = any(k in sn for k in ("stone", "deepslate", "brick", "tuff", "slate", "copper"))
            return (alt_st, alt_sl, alt_blk, "mossy_cobblestone_stairs" if is_stone else alt_st, "moss_block")
    pairs = {
        "deepslate_tiles": ("cobbled_deepslate_stairs", "cobbled_deepslate_slab", "cobbled_deepslate", "mossy_cobblestone_stairs", "moss_block"),
        "deepslate_bricks": ("deepslate_tile_stairs", "deepslate_tile_slab", "deepslate_tiles", "mossy_stone_brick_stairs", "moss_block"),
        "cobbled_deepslate": ("deepslate_tile_stairs", "deepslate_tile_slab", "deepslate_tiles", "mossy_cobblestone_stairs", "moss_block"),
        "polished_blackstone_bricks": ("deepslate_tile_stairs", "deepslate_tile_slab", "deepslate_tiles", "deepslate_tile_stairs", "moss_block"),
        "spruce_planks": ("dark_oak_stairs", "dark_oak_slab", "dark_oak_planks", "dark_oak_stairs", "moss_block"),
        "dark_oak_planks": ("spruce_stairs", "spruce_slab", "spruce_planks", "spruce_stairs", "moss_block"),
        "oak_planks": ("spruce_stairs", "spruce_slab", "spruce_planks", "spruce_stairs", "moss_block"),
        "pale_oak_planks": ("birch_stairs" if "birch_stairs" in BLOCK_COLORS else "sandstone_stairs", "sandstone_slab", "birch_planks", "pale_oak_stairs", "moss_block"),
        "stone_bricks": ("cobblestone_stairs", "cobblestone_slab", "cobblestone", "mossy_stone_brick_stairs", "moss_block"),
        "tuff_bricks": ("stone_brick_stairs", "stone_brick_slab", "stone_bricks", "mossy_cobblestone_stairs", "moss_block"),
        "bricks": ("granite_stairs", "granite_slab", "granite", "mud_brick_stairs", "moss_block"),
        "mud_bricks": ("brick_stairs", "brick_slab", "bricks", "mud_brick_stairs", "moss_block"),
        "red_nether_bricks": ("nether_brick_stairs" if "nether_brick_stairs" in BLOCK_COLORS else "crimson_stairs", "crimson_slab", "nether_bricks", "crimson_stairs", "red_nether_bricks"),
        "oxidized_cut_copper": ("weathered_cut_copper_stairs", "weathered_cut_copper_slab", "weathered_cut_copper", "weathered_cut_copper_stairs", "moss_block"),
        "oxidized_copper": ("weathered_cut_copper_stairs", "weathered_cut_copper_slab", "weathered_cut_copper", "weathered_cut_copper_stairs", "moss_block"),
        "weathered_cut_copper": ("oxidized_cut_copper_stairs", "oxidized_cut_copper_slab", "oxidized_cut_copper", "oxidized_cut_copper_stairs", "moss_block"),
        "dark_prismarine": ("prismarine_brick_stairs", "prismarine_brick_slab", "prismarine_bricks", "prismarine_brick_stairs", "moss_block"),
        "prismarine_bricks": ("dark_prismarine_stairs", "dark_prismarine_slab", "dark_prismarine", "dark_prismarine_stairs", "moss_block"),
        "warped_planks": ("warped_stairs", "warped_slab", "warped_planks", "warped_stairs", "moss_block"),
        "crimson_planks": ("mangrove_stairs", "mangrove_slab", "mangrove_planks", "mangrove_stairs", "moss_block"),
        "mangrove_planks": ("crimson_stairs", "crimson_slab", "crimson_planks", "crimson_stairs", "moss_block"),
        "acacia_planks": ("red_sandstone_stairs", "red_sandstone_slab", "red_sandstone", "red_sandstone_stairs", "moss_block"),
        "bamboo_planks": ("sandstone_stairs", "sandstone_slab", "sandstone", "sandstone_stairs", "moss_block"),
        "sandstone": ("mud_brick_stairs", "mud_brick_slab", "mud_bricks", "sandstone_stairs", "moss_block"),
        "red_sandstone": ("acacia_stairs", "acacia_slab", "acacia_planks", "acacia_stairs", "moss_block"),
        "cherry_planks": ("mangrove_stairs", "mangrove_slab", "mangrove_planks", "mangrove_stairs", "moss_block"),
    }
    if sn in pairs:
        return pairs[sn]
    is_stone = any(k in sn for k in ("stone", "deepslate", "brick", "tuff", "slate", "copper"))
    if is_stone:
        return ("cobbled_deepslate_stairs", "cobbled_deepslate_slab", "cobbled_deepslate", "mossy_cobblestone_stairs", "moss_block")
    st_sn = (roof_stair or "spruce_stairs").split(":", 1)[-1]
    sl_sn = st_sn.replace("_stairs", "_slab") if st_sn.endswith("_stairs") else "spruce_slab"
    return (st_sn, sl_sn, sn or "spruce_planks", st_sn, "moss_block")


def synthesize_palette(base_block: str = "terracotta", harmony: str = "split_complementary", contrast: str = "high", tone: str = "neutral") -> Dict[str, Any]:
    """Synthesize a complete, style-agnostic Minecraft palette via Color Theory (Hue Shifting + 60-30-10 + Dark-Roof Invariant + neutral/pastel/loud tones)."""
    bh, bs, bv = block_hsv(base_block)
    base_sn = base_block.split(":", 1)[-1]
    tone_mode = (tone or "neutral").lower().strip()
    if tone_mode not in ("neutral", "pastel", "loud"):
        tone_mode = "neutral"

    # 1. Hue-shifted 3-step wall gradient (cooler/darker shadow -> base -> warmer/lighter highlight)
    def pick_closest_wall(target_h: float, target_v: float, exclude: set) -> str:
        best, best_score = base_sn, 1e9
        for cand in WALL_POOL:
            if cand in exclude:
                continue
            ch, cs, cv = block_hsv(cand)
            sat_pen = cs * 0.85 if tone_mode == "neutral" else (max(0.0, cs - 0.38) * 1.4 if tone_mode == "pastel" else abs(cs - min(0.85, bs + 0.25)) * 0.5)
            score = abs(cv - target_v) * 2.2 + hue_dist(ch, target_h) * 1.4 + abs(cs - bs) * 0.4 + sat_pen * 0.35
            if score < best_score:
                best, best_score = cand, score
        return best

    # Shift shadow slightly cooler (toward blue 0.62) & darker; highlight warmer (toward yellow 0.13) & lighter
    sh_h = (bh * 0.75 + 0.62 * 0.25) % 1.0
    hi_h = (bh * 0.75 + 0.13 * 0.25) % 1.0
    mid_wall = base_sn if base_sn in BLOCK_COLORS else pick_closest_wall(bh, bv, set())
    dark_wall = pick_closest_wall(sh_h, max(0.22, bv - 0.16), {mid_wall})
    light_wall = pick_closest_wall(hi_h, min(0.92, bv + 0.14), {mid_wall, dark_wall})
    wall_gradient = [dark_wall, mid_wall, light_wall]

    # 2. Foundation (darker grounded stone)
    found_dark = pick_closest_wall(sh_h, max(0.18, bv - 0.30), set())
    found_mid = pick_closest_wall(sh_h, max(0.24, bv - 0.20), {found_dark})
    foundation = [found_dark, found_mid, dark_wall]

    # 3. Structural Frame with guaranteed Value Contrast (>= 0.25 from wall mid)
    target_frame_v = 0.24 if bv > 0.50 else 0.76
    best_frame = min(
        FRAME_POOL,
        key=lambda f: abs(block_hsv(f[0])[2] - target_frame_v) * 2.5 + hue_dist(block_hsv(f[0])[0], bh) * 0.4,
    )
    frame_blk, beam_blk, shutter_blk, fence_blk, button_blk, door_blk = best_frame

    # 4. Roof Field via selected Color Harmony & tone (neutral / pastel / loud)
    offsets = {
        "complementary": [0.50],
        "split_complementary": [0.42, 0.58],
        "analogous": [0.08, -0.08],
        "triadic": [0.33, 0.67],
        "monochromatic_value": [0.0],
    }.get(harmony, [0.42, 0.58])

    target_roof_h = (bh + offsets[0]) % 1.0
    if tone_mode == "pastel":
        target_roof_v = min(0.68, max(0.32, bv - 0.18))
    elif tone_mode == "loud":
        target_roof_v = 0.46 if (contrast == "high" and bv > 0.55) else 0.62
    else:
        target_roof_v = 0.34 if (contrast == "high" and bv >= 0.45) else 0.46

    def _roof_score(r: Tuple[str, str, str]) -> float:
        rh, rs, rv_c = block_hsv(r[0])
        sat_term = rs * 0.9 if tone_mode == "neutral" else (max(0.0, rs - 0.42) * 1.5 if tone_mode == "pastel" else (1.0 - rs) * 0.9)
        return (
            hue_dist(rh, target_roof_h) * (0.3 if harmony == "monochromatic_value" else 2.2)
            + abs(rv_c - target_roof_v) * 1.5
            + sat_term * 0.45
        )

    # Filter out aquatic prismarine roofs for rustic timber/stone/clay bases
    _rustic_base = any(k in base_sn for k in ("planks", "log", "terracotta", "brick", "stone", "cobble", "calcite", "diorite", "mud", "sandstone"))
    eligible_roofs = [
        r for r in ROOF_POOL
        if not (_rustic_base and any(x in r[2] for x in ("prismarine", "warped")))
    ] or ROOF_POOL
    roof_field, roof_slab, roof_block = min(eligible_roofs, key=_roof_score)

    # Contrasting Roof Trim (always dark/crisp edge framing the roof field)
    rv = block_hsv(roof_field)[2]
    trim_target_v = 0.22 if rv > 0.38 else min(0.62, max(0.18, bv - 0.20))
    roof_trim, roof_trim_slab, _ = min(
        eligible_roofs,
        key=lambda r: abs(block_hsv(r[0])[2] - trim_target_v) * 2.5 + (5.0 if r[0] == roof_field else 0.0),
    )

    # Zeeno Dark-Roof Invariant: min(V(roof_field), V(roof_trim)) <= V(wall) - 0.16
    mid_v = block_hsv(mid_wall)[2]
    max_dark_v = mid_v - 0.16
    if min(block_hsv(roof_field)[2], block_hsv(roof_trim)[2]) > max_dark_v:
        dark_cands = [r for r in eligible_roofs if r[0] != roof_field and block_hsv(r[0])[2] <= max_dark_v]
        if not dark_cands:
            dark_cands = [r for r in eligible_roofs if r[0] != roof_field]
        roof_trim, roof_trim_slab, _ = min(
            dark_cands,
            key=lambda r: (block_hsv(r[0])[2], hue_dist(block_hsv(r[0])[0], target_roof_h) * 0.3),
        )
    tv = block_hsv(roof_trim)[2]
    dark_roof_ok = min(rv, tv) <= max_dark_v + 1e-6
    alt_st, _, alt_blk, _, _ = _roof_texture_pair(roof_field, roof_block)

    # 5. Accent (10% budget), Glass, Light, Foliage
    warm_glass = "orange_stained_glass_pane" if bh < 0.20 or bh > 0.85 else "light_blue_stained_glass_pane"
    if tone_mode == "neutral":
        accent_alt = "brown_wool" if "brown_wool" in BLOCK_COLORS else "terracotta"
    elif tone_mode == "pastel":
        accent_alt = "cherry_planks" if bh < 0.25 else "light_blue_stained_glass_pane"
    elif harmony in ("complementary", "split_complementary"):
        accent_alt = "cyan_wool" if bh < 0.25 else "red_wool"
    else:
        accent_alt = "yellow_wool" if bv < 0.55 else "orange_wool"

    return {
        "foundation": foundation,
        "wall_gradient": wall_gradient,
        "upper_wall_gradient": [mid_wall, light_wall, "calcite" if bv > 0.45 else light_wall],
        "frame": frame_blk,
        "beam": beam_blk,
        "floor": "spruce_planks" if bv > 0.55 else "oak_planks",
        "roof_field": roof_field,
        "roof_slab": roof_slab,
        "roof_block": roof_block,
        "roof_alt": alt_st,
        "roof_alt_block": alt_blk,
        "roof_trim": roof_trim,
        "roof_trim_slab": roof_trim_slab,
        "glass": warm_glass,
        "shutter": shutter_blk,
        "sill": roof_trim_slab,
        "corbel": roof_trim,
        "button": button_blk,
        "wall_trim": "deepslate_brick_wall" if bv > 0.5 else "stone_brick_wall",
        "fence": fence_blk,
        "light": "lantern",
        "accent": "white_wool",
        "accent_alt": accent_alt,
        "door": door_blk,
        "chimney": found_dark,
        "leaves": "flowering_azalea_leaves" if harmony in ("analogous", "triadic") else "azalea_leaves",
        "_theory_summary": {
            "base": base_sn,
            "harmony": harmony,
            "tone": tone_mode,
            "wall_value": round(mid_v, 2),
            "frame_value": round(block_hsv(frame_blk)[2], 2),
            "roof_value": round(rv, 2),
            "roof_trim_value": round(tv, 2),
            "dark_roof_invariant_ok": dark_roof_ok,
            "wall_frame_contrast": round(abs(mid_v - block_hsv(frame_blk)[2]), 2),
        },
    }


_CYBERPUNK_PALETTE = {
    "foundation": ["blackstone", "polished_deepslate", "deepslate_bricks"],
    "wall_gradient": ["blackstone", "polished_deepslate", "gray_concrete"],
    "upper_wall_gradient": ["gray_concrete", "cyan_terracotta", "black_concrete"],
    "frame": "polished_blackstone_bricks",
    "beam": "deepslate_tiles",
    "floor": "polished_deepslate",
    "roof_field": "dark_prismarine_stairs",
    "roof_slab": "dark_prismarine_slab",
    "roof_block": "dark_prismarine",
    "roof_trim": "polished_blackstone_brick_stairs",
    "roof_trim_slab": "polished_blackstone_brick_slab",
    "glass": "cyan_stained_glass_pane",
    "shutter": "iron_trapdoor",
    "sill": "polished_blackstone_slab",
    "corbel": "polished_blackstone_stairs",
    "button": "polished_blackstone_button",
    "wall_trim": "polished_blackstone_brick_wall",
    "fence": "iron_bars",
    "light": "sea_lantern",
    "accent": "cyan_stained_glass",
    "accent_alt": "magenta_stained_glass",
    "door": "iron_door",
    "chimney": "deepslate_bricks",
    "leaves": "warped_wart_block",
    "_theory_summary": {"base": "polished_deepslate", "harmony": "cyberpunk_neon", "wall_value": 0.24, "frame_value": 0.16, "roof_value": 0.34, "wall_frame_contrast": 0.08},
}

_EXPRESSIONIST_PALETTE = {
    "foundation": ["deepslate_bricks", "polished_deepslate", "gray_concrete"],
    "wall_gradient": ["polished_deepslate", "gray_concrete", "light_gray_concrete"],
    "upper_wall_gradient": ["light_gray_concrete", "white_concrete", "quartz_block"],
    "frame": "polished_blackstone_bricks",
    "beam": "polished_deepslate",
    "floor": "smooth_stone",
    "roof_field": "oxidized_cut_copper_stairs",
    "roof_slab": "oxidized_cut_copper_slab",
    "roof_block": "oxidized_cut_copper",
    "roof_trim": "deepslate_tile_stairs",
    "roof_trim_slab": "deepslate_tile_slab",
    "glass": "light_blue_stained_glass_pane",
    "shutter": "iron_trapdoor",
    "sill": "smooth_stone_slab",
    "corbel": "polished_deepslate_stairs",
    "button": "stone_button",
    "wall_trim": "deepslate_tile_wall",
    "fence": "iron_bars",
    "light": "sea_lantern",
    "accent": "cyan_stained_glass",
    "accent_alt": "orange_stained_glass",
    "door": "iron_door",
    "chimney": "polished_deepslate",
    "leaves": "azalea_leaves",
    "_theory_summary": {"base": "white_concrete", "harmony": "expressionist_sculptural", "wall_value": 0.72, "frame_value": 0.18, "roof_value": 0.48, "wall_frame_contrast": 0.54},
}

_MEDIEVAL_PALETTE: Dict[str, Any] = {
    "foundation": ["cobbled_deepslate", "deepslate_bricks", "tuff"],
    "wall_gradient": ["diorite", "calcite", "smooth_quartz"],
    "upper_wall_gradient": ["calcite", "smooth_quartz", "diorite"],
    "frame": "dark_oak_log",
    "beam": "stripped_spruce_log",
    "floor": "spruce_planks",
    "roof_field": "deepslate_tile_stairs",
    "roof_slab": "deepslate_tile_slab",
    "roof_block": "deepslate_tiles",
    "roof_alt": "deepslate_brick_stairs",
    "roof_alt_block": "cracked_deepslate_bricks",
    "roof_trim": "spruce_stairs",
    "roof_trim_slab": "spruce_slab",
    "glass": "orange_stained_glass_pane",
    "shutter": "spruce_trapdoor",
    "sill": "spruce_slab",
    "corbel": "spruce_stairs",
    "button": "spruce_button",
    "wall_trim": "deepslate_brick_wall",
    "fence": "spruce_fence",
    "light": "lantern",
    "accent": "white_wool",
    "accent_alt": "brown_wool",
    "door": "spruce_door",
    "chimney": "deepslate_bricks",
    "leaves": "azalea_leaves",
    "_theory_summary": {
        "base": "calcite",
        "harmony": "medieval_spruce_deepslate",
        "tone": "neutral",
        "wall_value": 0.88,
        "frame_value": 0.21,
        "roof_value": 0.24,
        "roof_trim_value": 0.43,
        "dark_roof_invariant_ok": True,
        "wall_frame_contrast": 0.67,
    },
}

_FANTASY_PALETTE: Dict[str, Any] = {
    "foundation": ["cobbled_deepslate", "deepslate_bricks", "tuff"],
    "wall_gradient": ["diorite", "calcite", "smooth_quartz"],
    "upper_wall_gradient": ["calcite", "smooth_quartz", "diorite"],
    "frame": "dark_oak_log",
    "beam": "stripped_spruce_log",
    "floor": "spruce_planks",
    "roof_field": "deepslate_tile_stairs",
    "roof_slab": "deepslate_tile_slab",
    "roof_block": "deepslate_tiles",
    "roof_alt": "deepslate_brick_stairs",
    "roof_alt_block": "cracked_deepslate_bricks",
    "roof_trim": "spruce_stairs",
    "roof_trim_slab": "spruce_slab",
    "glass": "orange_stained_glass_pane",
    "shutter": "spruce_trapdoor",
    "sill": "spruce_slab",
    "corbel": "spruce_stairs",
    "button": "spruce_button",
    "wall_trim": "polished_deepslate_wall",
    "fence": "spruce_fence",
    "light": "lantern",
    "accent": "white_wool",
    "accent_alt": "brown_wool",
    "door": "spruce_door",
    "chimney": "deepslate_bricks",
    "leaves": "flowering_azalea_leaves",
    "_theory_summary": {
        "base": "calcite",
        "harmony": "fantasy_spruce_deepslate",
        "tone": "neutral",
        "wall_value": 0.88,
        "frame_value": 0.21,
        "roof_value": 0.24,
        "roof_trim_value": 0.43,
        "dark_roof_invariant_ok": True,
        "wall_frame_contrast": 0.67,
    },
}

_TUDOR_PALETTE: Dict[str, Any] = {
    "foundation": ["cobbled_deepslate", "deepslate_bricks", "tuff"],
    "wall_gradient": ["diorite", "calcite", "smooth_quartz"],
    "upper_wall_gradient": ["calcite", "smooth_quartz", "diorite"],
    "frame": "dark_oak_log",
    "beam": "stripped_spruce_log",
    "floor": "dark_oak_planks",
    "roof_field": "deepslate_brick_stairs",
    "roof_slab": "deepslate_brick_slab",
    "roof_block": "deepslate_bricks",
    "roof_alt": "deepslate_tile_stairs",
    "roof_alt_block": "deepslate_tiles",
    "roof_trim": "spruce_stairs",
    "roof_trim_slab": "spruce_slab",
    "glass": "orange_stained_glass_pane",
    "shutter": "spruce_trapdoor",
    "sill": "spruce_slab",
    "corbel": "spruce_stairs",
    "button": "spruce_button",
    "wall_trim": "deepslate_brick_wall",
    "fence": "spruce_fence",
    "light": "lantern",
    "accent": "white_wool",
    "accent_alt": "brown_wool",
    "door": "spruce_door",
    "chimney": "deepslate_bricks",
    "leaves": "azalea_leaves",
    "_theory_summary": {
        "base": "calcite",
        "harmony": "tudor_spruce_deepslate",
        "tone": "neutral",
        "wall_value": 0.88,
        "frame_value": 0.21,
        "roof_value": 0.30,
        "roof_trim_value": 0.43,
        "dark_roof_invariant_ok": True,
        "wall_frame_contrast": 0.67,
    },
}

_NORDIC_PALETTE: Dict[str, Any] = {
    "foundation": ["cobbled_deepslate", "deepslate_bricks", "mossy_cobblestone"],
    "wall_gradient": ["spruce_planks", "stripped_oak_log", "oak_planks"],
    "upper_wall_gradient": ["calcite", "diorite", "smooth_quartz"],
    "frame": "dark_oak_log",
    "beam": "stripped_spruce_log",
    "floor": "spruce_planks",
    "roof_field": "deepslate_tile_stairs",
    "roof_slab": "deepslate_tile_slab",
    "roof_block": "deepslate_tiles",
    "roof_alt": "cobbled_deepslate_stairs",
    "roof_alt_block": "cobbled_deepslate",
    "roof_trim": "spruce_stairs",
    "roof_trim_slab": "spruce_slab",
    "glass": "yellow_stained_glass_pane",
    "shutter": "dark_oak_trapdoor",
    "sill": "spruce_slab",
    "corbel": "dark_oak_stairs",
    "button": "dark_oak_button",
    "wall_trim": "cobbled_deepslate_wall",
    "fence": "spruce_fence",
    "light": "lantern",
    "accent": "white_wool",
    "accent_alt": "cyan_wool",
    "door": "spruce_door",
    "chimney": "deepslate_bricks",
    "leaves": "spruce_leaves",
    "_theory_summary": {
        "base": "stripped_oak_log",
        "harmony": "nordic_timber_deepslate",
        "tone": "neutral",
        "wall_value": 0.69,
        "frame_value": 0.21,
        "roof_value": 0.24,
        "roof_trim_value": 0.43,
        "dark_roof_invariant_ok": True,
        "wall_frame_contrast": 0.48,
    },
}

DEFAULT_PRESETS = {
    "steampunk": synthesize_palette("bricks", "complementary", "high"),
    "medieval": _MEDIEVAL_PALETTE,
    "tudor": _TUDOR_PALETTE,
    "japanese": synthesize_palette("calcite", "monochromatic_value", "high"),
    "cyberpunk": _CYBERPUNK_PALETTE,
    "expressionist": _EXPRESSIONIST_PALETTE,
    "scifi": _CYBERPUNK_PALETTE,
    "nordic": _NORDIC_PALETTE,
    "fantasy": _FANTASY_PALETTE,
    "modern": _EXPRESSIONIST_PALETTE,
}

# Renly-style negative space / breathing room profile per architectural style
STYLE_DETAIL_PROFILE: Dict[str, Dict[str, Any]] = {
    "minimalist":    {"shutters": False, "beam_buttons": False, "flowerbox": False, "negative_space": "high"},
    "brutalist":     {"shutters": False, "beam_buttons": False, "flowerbox": False, "negative_space": "high"},
    "modern":        {"shutters": False, "beam_buttons": False, "flowerbox": False, "negative_space": "high"},
    "scifi":         {"shutters": False, "beam_buttons": False, "flowerbox": False, "negative_space": "high"},
    "cyberpunk":     {"shutters": False, "beam_buttons": False, "flowerbox": False, "negative_space": "high"},
    "expressionist": {"shutters": False, "beam_buttons": False, "flowerbox": False, "negative_space": "high"},
    "japanese":      {"shutters": False, "beam_buttons": False, "flowerbox": False, "negative_space": "medium"},
    "medieval":      {"shutters": True,  "beam_buttons": False, "flowerbox": True,  "negative_space": "medium"},
    "tudor":         {"shutters": True,  "beam_buttons": False, "flowerbox": True,  "negative_space": "medium"},
    "fantasy":       {"shutters": True,  "beam_buttons": False, "flowerbox": True,  "negative_space": "medium"},
    "cottage":       {"shutters": True,  "beam_buttons": False, "flowerbox": True,  "negative_space": "low"},
    "nordic":        {"shutters": True,  "beam_buttons": False, "flowerbox": False, "negative_space": "medium"},
    "steampunk":     {"shutters": True,  "beam_buttons": True,  "flowerbox": False, "negative_space": "low"},
}


def deterministic_hash(x: int, y: int, z: int, seed: int) -> float:
    h = hashlib.blake2b(f"{x},{y},{z},{seed}".encode(), digest_size=4).digest()
    return int.from_bytes(h, "big") / 4294967295.0


def _hash3i(ix: int, iy: int, iz: int, seed: int) -> float:
    n = (ix * 374761393 + iy * 668265263 + iz * 2147483647 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFFFF) / 16777216.0


def value_noise_3d(x: float, y: float, z: float, scale: float = 4.0, seed: int = 0) -> float:
    """Fast deterministic pure-Python 3D trilinear smoothstep value noise in [0.0, 1.0]."""
    inv = 1.0 / max(1e-6, scale)
    sx, sy, sz = x * inv, y * inv, z * inv
    ix, iy, iz = math.floor(sx), math.floor(sy), math.floor(sz)
    fx, fy, fz = sx - ix, sy - iy, sz - iz
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    uz = fz * fz * (3.0 - 2.0 * fz)

    c000 = _hash3i(ix, iy, iz, seed)
    c100 = _hash3i(ix + 1, iy, iz, seed)
    c010 = _hash3i(ix, iy + 1, iz, seed)
    c110 = _hash3i(ix + 1, iy + 1, iz, seed)
    c001 = _hash3i(ix, iy, iz + 1, seed)
    c101 = _hash3i(ix + 1, iy, iz + 1, seed)
    c011 = _hash3i(ix, iy + 1, iz + 1, seed)
    c111 = _hash3i(ix + 1, iy + 1, iz + 1, seed)

    x00 = c000 + (c100 - c000) * ux
    x10 = c010 + (c110 - c010) * ux
    x01 = c001 + (c101 - c001) * ux
    x11 = c011 + (c111 - c011) * ux
    y0 = x00 + (x10 - x00) * uy
    y1 = x01 + (x11 - x01) * uy
    return y0 + (y1 - y0) * uz


def fbm_3d(x: float, y: float, z: float, seed: int = 0, octaves: int = 3, base_scale: float = 4.0) -> float:
    """Normalized 3D fractal Brownian motion producing spatially coherent 3-5 block blotches in [0.0, 1.0]."""
    amp = 0.55
    scale = base_scale
    total = 0.0
    norm = 0.0
    for i in range(max(1, octaves)):
        total += value_noise_3d(x, y, z, scale=scale, seed=seed + i * 97) * amp
        norm += amp
        scale *= 0.5
        amp *= 0.52
    return total / norm if norm > 0.0 else 0.5


# ---------------------------------------------------------------------------
# 2. Voxel Grid
# ---------------------------------------------------------------------------

POTTED_PLANTS: Tuple[str, ...] = (
    "potted_poppy",
    "potted_fern",
    "potted_azalea_bush",
    "potted_cornflower",
    "potted_allium",
)


def _pick_potted_plant(x: int, y: int, z: int, seed: int = 0, style: str = "") -> str:
    st = (style or "").lower()
    if st in ("taiga", "nordic", "swamp"):
        pool = ("potted_fern", "potted_azalea_bush", "potted_cornflower")
    elif st in ("japanese", "elven", "cherry"):
        pool = ("potted_azalea_bush", "potted_allium", "potted_poppy")
    else:
        pool = POTTED_PLANTS
    idx = int(abs(hash((x * 73856093) ^ (y * 19349663) ^ (z * 83492791) ^ seed))) % len(pool)
    return pool[idx]


def _biome_profile(biome: str) -> Dict[str, Any]:
    b = (biome or "plains").lower().strip().replace("minecraft:", "")
    if b in ("taiga", "spruce", "old_growth_taiga", "old_growth_spruce_taiga", "pine"):
        return {
            "base": "grass_block", "alt": "podzol", "patch": "coarse_dirt", "rock": "cobblestone",
            "bush": "spruce_leaves", "bush_alt": "spruce_leaves",
            "flowers": ("fern", "poppy", "dandelion"), "path": "coarse_dirt",
        }
    if b in ("snowy", "snowy_plains", "snowy_taiga", "ice_spikes", "tundra", "grove", "snowy_slopes"):
        return {
            "base": "snow_block", "alt": "powder_snow", "patch": "packed_ice", "rock": "cobblestone",
            "bush": "spruce_leaves", "bush_alt": "spruce_leaves",
            "flowers": ("fern",), "path": "gravel",
        }
    if b in ("desert", "badlands", "arid", "mesa"):
        return {
            "base": "sand", "alt": "sandstone", "patch": "smooth_sandstone", "rock": "sandstone",
            "bush": "dead_bush", "bush_alt": "sandstone_wall",
            "flowers": ("dead_bush",), "path": "cut_sandstone",
        }
    if b in ("swamp", "mangrove_swamp", "marsh"):
        return {
            "base": "mud", "alt": "moss_block", "patch": "grass_block", "rock": "mossy_cobblestone",
            "bush": "oak_leaves", "bush_alt": "mangrove_leaves",
            "flowers": ("blue_orchid", "fern"), "path": "packed_mud",
        }
    if b in ("cherry_grove", "cherry", "blossom"):
        return {
            "base": "grass_block", "alt": "moss_block", "patch": "grass_block", "rock": "calcite",
            "bush": "cherry_leaves", "bush_alt": "flowering_azalea_leaves",
            "flowers": ("pink_petals", "peony", "allium"), "path": "dirt_path",
        }
    return {
        "base": "grass_block", "alt": "moss_block", "patch": "coarse_dirt", "rock": "cobblestone",
        "bush": "azalea_leaves", "bush_alt": "flowering_azalea_leaves",
        "flowers": ("poppy", "dandelion", "cornflower"), "path": "dirt_path",
    }


class VoxelGrid:
    def __init__(self) -> None:
        self.blocks: Dict[Tuple[int, int, int], Block] = {}
        self.roles: Dict[Tuple[int, int, int], str] = {}  # wall | frame_roof | accent
        self.block_entities: Dict[Tuple[int, int, int], Dict[str, Any]] = {}

    def set(self, x: int, y: int, z: int, block: Block, role: str = "wall") -> None:
        if block.name == "minecraft:air":
            self.blocks.pop((x, y, z), None)
            self.roles.pop((x, y, z), None)
            self.block_entities.pop((x, y, z), None)
        else:
            self.blocks[(x, y, z)] = block
            self.roles[(x, y, z)] = role

    def set_block_entity(
        self,
        x: int,
        y: int,
        z: int,
        entity_id: Any,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        if isinstance(entity_id, dict):
            raw = dict(entity_id)
            eid_str = str(raw.pop("id", raw.pop("Id", "minecraft:chest")))
            raw.pop("x", None)
            raw.pop("y", None)
            raw.pop("z", None)
            merged = dict(raw.get("data", raw) if isinstance(raw.get("data"), dict) and len(raw) == 1 else raw)
            if data:
                merged.update(data)
            data = merged
        else:
            eid_str = str(entity_id)
        eid = eid_str if ":" in eid_str else f"minecraft:{eid_str}"
        self.block_entities[(x, y, z)] = {"id": eid, "data": dict(data) if data else {}}

    def get(self, x: int, y: int, z: int) -> Block:
        return self.blocks.get((x, y, z), AIR)

    def has(self, x: int, y: int, z: int) -> bool:
        return (x, y, z) in self.blocks

    def bounds(self) -> Tuple[int, int, int, int, int, int]:
        if not self.blocks:
            return (0, 0, 0, 0, 0, 0)
        xs = [p[0] for p in self.blocks]
        ys = [p[1] for p in self.blocks]
        zs = [p[2] for p in self.blocks]
        return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))

    def normalized(self) -> Tuple["VoxelGrid", Tuple[int, int, int]]:
        min_x, min_y, min_z, _, _, _ = self.bounds()
        out = VoxelGrid()
        for (x, y, z), blk in self.blocks.items():
            out.blocks[(x - min_x, y - min_y, z - min_z)] = blk
            out.roles[(x - min_x, y - min_y, z - min_z)] = self.roles.get((x, y, z), "wall")
        for (x, y, z), be in self.block_entities.items():
            out.block_entities[(x - min_x, y - min_y, z - min_z)] = {
                "id": be.get("id", ""),
                "data": dict(be.get("data", {})),
            }
        return out, (min_x, min_y, min_z)


# ---------------------------------------------------------------------------
# 3. Style-Agnostic Architectural & Micro-Detailing Compiler
# ---------------------------------------------------------------------------

class ArchitectCompiler:
    def __init__(self, blueprint: Dict[str, Any]) -> None:
        self.bp = blueprint
        self.seed = int(blueprint.get("seed", 42))

        # Resolve palette: palette_gen -> style preset -> explicit palette overrides
        style_name = str(blueprint.get("style", "custom")).lower().strip()
        self.detail_profile: Dict[str, Any] = dict(
            STYLE_DETAIL_PROFILE.get(style_name, {"shutters": True, "beam_buttons": False, "flowerbox": False, "negative_space": "medium"})
        )
        if blueprint.get("palette_gen"):
            pg = blueprint["palette_gen"]
            self.pal = synthesize_palette(
                pg.get("base", "terracotta"),
                pg.get("harmony", "split_complementary"),
                pg.get("contrast", "high"),
                pg.get("tone", "neutral"),
            )
        else:
            self.pal = dict(DEFAULT_PRESETS.get(style_name, synthesize_palette("stone_bricks", "analogous")))

        for key in ("palette", "palette_override"):
            for k, v in (blueprint.get(key) or {}).items():
                self.pal[k] = v

        # Sanitize incompatible cross-family roof_alt pairs (e.g. deepslate_tiles + dark_prismarine)
        if self.pal.get("roof_field") and self.pal.get("roof_block"):
            _ast, _asl, _ablk, _, _ = _roof_texture_pair(self.pal["roof_field"], self.pal["roof_block"], self.pal)
            self.pal["roof_alt"] = _ast
            self.pal["roof_alt_block"] = _ablk

        self.grid = VoxelGrid()
        self.volumes: Dict[str, Dict[str, Any]] = {}
        self.protected_walkways: set = set()
        self.protected_zones: set = set()
        self.passage_air_zones: set = set()
        self.stair_treads: set = set()
        self.stair_headroom: set = set()
        self.passage_stats: Dict[str, int] = {"passages_carved": 0, "air_cells_cleared": 0}
        self.stair_stats: Dict[str, int] = {"staircases_built": 0, "straight_stairs": 0, "l_stairs": 0, "spiral_verified": 0}
        self.light_map: Dict[Tuple[int, int, int], int] = {}
        self.dark_spots_fixed: int = 0
        self.roof_peaks: Dict[str, int] = {}
        self._roof_placed_cells: List[Tuple[int, int, int, str]] = []
        self._stilt_support_cells: Dict[Tuple[int, int], int] = {}
        self._pending_moored_boats: List[Dict[str, Any]] = []
        self._raw_waterline_y: int = int(blueprint.get("waterline_y") or 0)
        self._is_water_mode: bool = (self._raw_waterline_y > 0) or bool(blueprint.get("stilt_foundation", False))
        self.waterline_y: int = (self._raw_waterline_y if self._raw_waterline_y > 0 else 4) if self._is_water_mode else 0
        self.skirt_applied: int = 0
        self.paste_anchor_y: int = 0
        self.schem_offset: List[int] = [0, 0, 0]
        self.underwater_air_count: Optional[int] = None
        self.seabed_blocks: Optional[int] = None
        self.loot_spots: List[Dict[str, Any]] = []
        self.validation_stats: Dict[str, Any] = {"errors_fixed": 0, "floating_removed": 0, "status": "CLEAN"}

    def _pick_gradient(
        self,
        choices: List[str],
        x: int,
        y: int,
        z: int,
        y_min: int,
        y_max: int,
        ao_bias: float = 0.0,
        moisture_bias: float = 0.0,
    ) -> Block:
        if not choices:
            return Block.parse("stone_bricks")
        if len(choices) == 1:
            return Block.parse(choices[0])
        span = max(1, y_max - y_min)
        t = (y - y_min) / span
        # Coherent 3-5 block blotches via 3D FBM + vertical weathering streaks + subtle micro-grain (<= +-0.12)
        blotch = (fbm_3d(x, y, z, seed=self.seed, octaves=3, base_scale=4.0) - 0.5) * 0.44
        streak = (value_noise_3d(x, y * 0.28, z, scale=2.2, seed=self.seed + 71) - 0.5) * 0.26
        micro = (deterministic_hash(x, y, z, self.seed + 13) - 0.5) * 0.24  # strictly within [-0.12, +0.12]
        val = max(0.0, min(0.999, t + blotch + streak + micro - ao_bias - moisture_bias))
        return Block.parse(choices[int(val * len(choices))])

    def compile(self) -> VoxelGrid:
        vols = [dict(v, origin=list(v["origin"]), size=list(v["size"])) for v in self.bp.get("volumes", [])]
        for v in vols:
            self.volumes[v["id"]] = v
        self._stilt_support_cells = {}
        self._pending_moored_boats = []

        for v in vols:
            if not v14.build_shaped_volume_shell(self, v, Block, AIR):
                self._build_volume_shell(v)
        for v in vols:
            if v.get("shape", "box") not in ("octagonal", "circular"):
                self._build_volume_frame(v)
        for v in vols:
            self._build_openings(v)

        roof_vols = sorted(vols, key=lambda v: v["origin"][1] + v["size"][1], reverse=True)
        self._roof_placed_cells = []
        for v in roof_vols:
            self._build_roof(v)
        # Post-roof cleanup: guarantee zero roof blocks remain inside any other volume's interior
        for (rx, ry, rz, rvid) in self._roof_placed_cells:
            if self._inside_other_volume_interior(rx, ry, rz, rvid):
                is_other_floor = any(
                    ov["id"] != rvid
                    and ov["origin"][0] < rx < ov["origin"][0] + ov["size"][0] - 1
                    and ov["origin"][2] < rz < ov["origin"][2] + ov["size"][2] - 1
                    and ry == ov["origin"][1]
                    for ov in self.volumes.values()
                )
                if not is_other_floor:
                    self.grid.set(rx, ry, rz, AIR)
        self._solve_stair_shapes()
        self.csg_stats = v14.cleanup_csg_intersections(self, AIR)

        resolved_details = self._resolve_chimney_conflicts(self.bp.get("details", []))
        self._chimney_obstacles = self._collect_chimney_obstacles(resolved_details)
        for detail in resolved_details:
            self._build_detail(detail)
        self.override_count = v14.apply_voxel_overrides(self, Block)

        for v in vols:
            self._polish_house_exterior(v)

        self._register_door_protected_zones()
        self.passage_stats = self._carve_inter_volume_passages()
        self.stair_stats = self._ensure_vertical_staircases()

        if self.bp.get("auto_interior", True):
            for v in vols:
                self._furnish_volume(v)
        if self.bp.get("auto_lighting", True):
            self._solve_lighting()
        else:
            self.light_map = self._compute_light_bfs()
        self._solve_stair_shapes()
        if self.bp.get("prune_floating", True):
            self.pruned_debris = v14.prune_floating_debris(self, AIR)
        self._enforce_protected_zones()
        self.headroom_cleared = v14.enforce_walkway_headroom(self, AIR)
        self._validate_and_fix_block_states()
        self.derived_state_stats = v5.resolve_derived_block_states(self.grid)
        if self._is_water_mode:
            self._apply_waterline_and_stilts(vols)
            self.derived_state_stats = v5.resolve_derived_block_states(self.grid)
        else:
            skirt_req = int(self.bp.get("skirt") or 0)
            if skirt_req > 0:
                self._apply_skirt(skirt_req)
        self._sync_block_entities()
        self.loot_spots = self._extract_loot_spots()
        return self.grid

    _SEABED_NAMES: Set[str] = {
        "dirt", "coarse_dirt", "rooted_dirt", "grass_block", "podzol", "mycelium",
        "mud", "clay", "sand", "red_sand", "gravel", "stone", "cobblestone",
        "mossy_cobblestone", "deepslate", "cobbled_deepslate", "deepslate_bricks",
        "andesite", "granite", "diorite", "tuff", "prismarine", "dark_prismarine",
        "sandstone", "red_sandstone", "bedrock", "moss_block",
    }

    _NON_FOUNDATION_NAMES: Set[str] = {
        "air", "cave_air", "void_air", "water", "lava",
        "short_grass", "tall_grass", "fern", "large_fern", "dead_bush",
        "poppy", "dandelion", "cornflower", "oxeye_daisy", "azure_bluet", "allium",
        "rose_bush", "peony", "lilac", "sunflower", "vine", "cobweb", "snow",
        "torch", "wall_torch", "soul_torch", "lantern", "soul_lantern",
        "campfire", "soul_campfire", "ladder", "candle", "flower_pot",
        "oak_leaves", "spruce_leaves", "birch_leaves", "acacia_leaves", "dark_oak_leaves",
        "mangrove_leaves", "azalea_leaves", "flowering_azalea_leaves",
    }

    _AUTO_BLOCK_ENTITY_IDS: Dict[str, str] = {
        "chest": "minecraft:chest",
        "trapped_chest": "minecraft:trapped_chest",
        "barrel": "minecraft:barrel",
        "furnace": "minecraft:furnace",
        "smoker": "minecraft:smoker",
        "blast_furnace": "minecraft:blast_furnace",
        "lectern": "minecraft:lectern",
        "campfire": "minecraft:campfire",
        "soul_campfire": "minecraft:soul_campfire",
        "brewing_stand": "minecraft:brewing_stand",
        "bell": "minecraft:bell",
        "decorated_pot": "minecraft:decorated_pot",
    }

    def _shift_grid_y(self, dy: int) -> None:
        if dy == 0:
            return
        old_blocks = dict(self.grid.blocks)
        old_roles = dict(self.grid.roles)
        old_bes = {k: {"id": val.get("id", ""), "data": dict(val.get("data") or {})} for k, val in self.grid.block_entities.items()}
        self.grid.blocks.clear()
        self.grid.roles.clear()
        self.grid.block_entities.clear()
        for (x, y, z), blk in old_blocks.items():
            self.grid.blocks[(x, y + dy, z)] = blk
            self.grid.roles[(x, y + dy, z)] = old_roles.get((x, y, z), "wall")
        for (x, y, z), be in old_bes.items():
            self.grid.block_entities[(x, y + dy, z)] = be
        for v in self.volumes.values():
            v["origin"][1] = int(v["origin"][1]) + dy
        self.light_map = {(x, y + dy, z): lv for (x, y, z), lv in self.light_map.items()}
        self.protected_walkways = {(x, y + dy, z) for (x, y, z) in self.protected_walkways}
        self.protected_zones = {(x, y + dy, z) for (x, y, z) in self.protected_zones}
        self.passage_air_zones = {(x, y + dy, z) for (x, y, z) in self.passage_air_zones}
        self.stair_treads = {(x, y + dy, z) for (x, y, z) in self.stair_treads}
        self.stair_headroom = {(x, y + dy, z) for (x, y, z) in self.stair_headroom}
        self.roof_peaks = {k: int(val) + dy for k, val in self.roof_peaks.items()}
        self._stilt_support_cells = {xz: sy + dy for xz, sy in self._stilt_support_cells.items()}

    def _build_moored_boat(self, detail: Dict[str, Any], force_y: Optional[int] = None) -> None:
        pos = detail.get("pos", [0, 0, 0])
        bx, by, bz = int(pos[0]), (int(force_y) if force_y is not None else int(pos[1])), int(pos[2])
        facing = str(detail.get("facing", "south")).lower().strip()
        if facing not in ("north", "south", "east", "west"):
            facing = "south"

        floor_sn = str(self.pal.get("floor", "spruce_planks")).replace("minecraft:", "")
        main_wood = floor_sn[:-7] if floor_sn.endswith("_planks") else "spruce"
        if main_wood not in ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "bamboo"):
            main_wood = "spruce"
        trim_wood = "dark_oak" if main_wood != "dark_oak" else "spruce"
        planks_a = f"{main_wood}_planks"
        fence_sn = f"{main_wood}_fence"

        # Map local (u in {-1, 0, +1}, v in {0..5}) to world (x, z) and local cardinal directions
        if facing == "south":
            def _to_w(u: int, v_i: int) -> Tuple[int, int]:
                return (bx + u, bz + v_i)
            bow_dir, stern_dir, in_left, in_right = "south", "north", "east", "west"
        elif facing == "north":
            def _to_w(u: int, v_i: int) -> Tuple[int, int]:
                return (bx - u, bz - v_i)
            bow_dir, stern_dir, in_left, in_right = "north", "south", "west", "east"
        elif facing == "east":
            def _to_w(u: int, v_i: int) -> Tuple[int, int]:
                return (bx + v_i, bz - u)
            bow_dir, stern_dir, in_left, in_right = "east", "west", "south", "north"
        else:  # west
            def _to_w(u: int, v_i: int) -> Tuple[int, int]:
                return (bx - v_i, bz + u)
            bow_dir, stern_dir, in_left, in_right = "west", "east", "north", "south"

        for v_i in range(1, 5):
            wx, wz = _to_w(0, v_i)
            self.grid.set(wx, by, wz, Block.parse(planks_a), "accent")
        wx0, wz0 = _to_w(0, 0)
        self.grid.set(wx0, by, wz0, Block.parse(f"{trim_wood}_stairs[facing={bow_dir},half=bottom]"), "accent")
        wx5, wz5 = _to_w(0, 5)
        self.grid.set(wx5, by, wz5, Block.parse(f"{trim_wood}_stairs[facing={stern_dir},half=bottom]"), "accent")
        for v_i in range(1, 5):
            lx, lz = _to_w(-1, v_i)
            rx, rz = _to_w(1, v_i)
            self.grid.set(lx, by, lz, Block.parse(f"{main_wood}_stairs[facing={in_left},half=bottom]"), "accent")
            self.grid.set(rx, by, rz, Block.parse(f"{main_wood}_stairs[facing={in_right},half=bottom]"), "accent")
        for u in (-1, 1):
            for v_i in (1, 4):
                sx, sz = _to_w(u, v_i)
                self.grid.set(sx, by + 1, sz, Block.parse(f"{main_wood}_slab[type=bottom]"), "accent")
        cx_b, cz_b = _to_w(0, 2)
        self.grid.set(cx_b, by + 1, cz_b, Block.parse("barrel[facing=up]"), "accent")
        self.grid.set_block_entity(cx_b, by + 1, cz_b, "minecraft:barrel", {})
        lx_p, lz_p = _to_w(0, 4)
        self.grid.set(lx_p, by + 1, lz_p, Block.parse(fence_sn), "frame_roof")
        self.grid.set(lx_p, by + 2, lz_p, Block.parse("lantern[hanging=false]"), "accent")

    def _apply_waterline_and_stilts(self, vols: List[Dict[str, Any]]) -> None:
        wl = max(1, int(self.waterline_y))
        if not vols or not self.grid.blocks:
            return
        min_vol_oy = min(int(v["origin"][1]) for v in vols)
        dy = (wl + 1) - min_vol_oy
        self._shift_grid_y(dy)

        # Strip any submerged foundation aprons or stray seabed blocks at y <= wl
        for coord in list(self.grid.blocks.keys()):
            x, y, z = coord
            if y < 0 or y <= wl:
                self.grid.blocks.pop(coord, None)
                self.grid.roles.pop(coord, None)
                self.grid.block_entities.pop(coord, None)

        # Wooden pilings under volume corners + every 3 blocks grid, and under stilt_deck / porch
        piling_targets: Dict[Tuple[int, int], Tuple[int, bool]] = {}
        for v in self.volumes.values():
            ox, oy, oz = int(v["origin"][0]), int(v["origin"][1]), int(v["origin"][2])
            w, _h, d = int(v["size"][0]), int(v["size"][1]), int(v["size"][2])
            xs = sorted({ox, ox + w - 1} | set(range(ox, ox + w, 3)))
            zs = sorted({oz, oz + d - 1} | set(range(oz, oz + d, 3)))
            corners = {(ox, oz), (ox + w - 1, oz), (ox, oz + d - 1), (ox + w - 1, oz + d - 1)}
            for px in xs:
                for pz in zs:
                    is_edge = px in (ox, ox + w - 1) or pz in (oz, oz + d - 1)
                    is_corner = (px, pz) in corners
                    if is_corner or (is_edge and ((px - ox) % 3 == 0 or (pz - oz) % 3 == 0)) or ((px - ox) % 3 == 0 and (pz - oz) % 3 == 0):
                        prev = piling_targets.get((px, pz))
                        if prev is None or oy > prev[0]:
                            piling_targets[(px, pz)] = (oy, is_corner or bool(prev and prev[1]))

        if self._stilt_support_cells:
            dx_vals = sorted({x for x, _z in self._stilt_support_cells})
            dz_vals = sorted({z for _x, z in self._stilt_support_cells})
            d_min_x, d_max_x = dx_vals[0], dx_vals[-1]
            d_min_z, d_max_z = dz_vals[0], dz_vals[-1]
            for (sx, sz), sy in self._stilt_support_cells.items():
                nb_count = sum(1 for ddx, ddz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (sx + ddx, sz + ddz) in self._stilt_support_cells)
                is_deck_corner = nb_count <= 2
                on_grid = ((sx - d_min_x) % 3 == 0) and ((sz - d_min_z) % 3 == 0)
                on_border = (sx in (d_min_x, d_max_x) and (sz - d_min_z) % 3 == 0) or (sz in (d_min_z, d_max_z) and (sx - d_min_x) % 3 == 0)
                if is_deck_corner or on_grid or on_border:
                    prev = piling_targets.get((sx, sz))
                    if prev is None or sy > prev[0]:
                        piling_targets[(sx, sz)] = (sy, is_deck_corner or bool(prev and prev[1]))

        log_corner = Block.parse("dark_oak_log[axis=y]")
        log_grid = Block.parse("stripped_spruce_log[axis=y]")
        for (px, pz), (top_y, is_corner) in sorted(piling_targets.items()):
            piling_blk = log_corner if is_corner else log_grid
            for py in range(0, max(wl + 1, top_y)):
                self.grid.set(px, py, pz, piling_blk, "frame_roof")

        # Place deferred moored boats right on the water surface (y = wl)
        for boat_detail in self._pending_moored_boats:
            self._build_moored_boat(boat_detail, force_y=wl)

        # Fill all air at y = 0..wl (with pad = 2 around contour) with pure water[level=0]
        x0, _y0, z0, x1, _y1, z1 = self.grid.bounds()
        pad = 2
        water_blk = Block.parse("water[level=0]")
        for y in range(0, wl + 1):
            for x in range(x0 - pad, x1 + pad + 1):
                for z in range(z0 - pad, z1 + pad + 1):
                    cur = self.grid.blocks.get((x, y, z))
                    if cur is None or cur.short_name in ("air", "cave_air", "void_air"):
                        self.grid.set(x, y, z, water_blk, "water")

        # Audit underwater integrity across full bounds
        bx0, _by0, bz0, bx1, _by1, bz1 = self.grid.bounds()
        ua = 0
        for y in range(0, wl + 1):
            for x in range(bx0, bx1 + 1):
                for z in range(bz0, bz1 + 1):
                    cur = self.grid.blocks.get((x, y, z))
                    if cur is None or cur.short_name in ("air", "cave_air", "void_air"):
                        ua += 1
        sb = sum(
            1 for (_x, y, _z), blk in self.grid.blocks.items()
            if y <= wl and blk.short_name in self._SEABED_NAMES
        )
        self.waterline_y = wl
        self.paste_anchor_y = wl
        self.schem_offset = [0, -wl, 0]
        self.underwater_air_count = ua
        self.seabed_blocks = sb

    def _apply_skirt(self, skirt: int) -> None:
        if skirt <= 0 or not self.grid.blocks:
            return
        _x0, min_y, _z0, _x1, _y1, _z1 = self.grid.bounds()
        dy = skirt - min_y
        self._shift_grid_y(dy)

        support_xz: Set[Tuple[int, int]] = set()
        for (x, y, z), blk in self.grid.blocks.items():
            if y != skirt:
                continue
            sn = blk.short_name
            if (
                sn in self._NON_FOUNDATION_NAMES
                or sn.endswith(("_carpet", "_button", "_pressure_plate", "_banner", "_sign"))
                or sn.startswith("potted_")
            ):
                continue
            support_xz.add((x, z))
        if not support_xz:
            for (x, y, z), blk in self.grid.blocks.items():
                if skirt <= y <= skirt + 1 and blk.short_name not in self._NON_FOUNDATION_NAMES:
                    support_xz.add((x, z))

        pal_hi = ["cobbled_deepslate", "deepslate_bricks", "stone_bricks", "andesite"]
        pal_lo = ["cobbled_deepslate", "deepslate", "deepslate_bricks"]
        for (x, z) in sorted(support_xz):
            for y in range(0, skirt):
                choices = pal_lo if y < max(1, skirt // 2) else pal_hi
                blk = Block.parse(choices[int(deterministic_hash(x, y, z, self.seed + 1901) * len(choices)) % len(choices)])
                self.grid.set(x, y, z, blk, "frame_roof")

        self.skirt_applied = skirt
        self.paste_anchor_y = skirt
        self.schem_offset = [0, -skirt, 0]

    def _sync_block_entities(self) -> None:
        for (x, y, z), blk in self.grid.blocks.items():
            eid = self._AUTO_BLOCK_ENTITY_IDS.get(blk.short_name)
            if eid and (x, y, z) not in self.grid.block_entities:
                self.grid.set_block_entity(x, y, z, eid, {})

    def _extract_loot_spots(self) -> List[Dict[str, Any]]:
        spots: List[Dict[str, Any]] = []
        for (x, y, z), blk in sorted(self.grid.blocks.items()):
            sn = blk.short_name
            if sn not in ("chest", "trapped_chest", "barrel"):
                continue
            rel_y = y - self.paste_anchor_y
            zone = "upper" if rel_y >= 4 else "ground"
            tier = 2 if (zone == "upper" and "chest" in sn) else 1
            spots.append({"pos": [x, y, z], "block": sn, "tier": tier, "zone": zone})
        return spots

    def _volume_interior_cells(self, v: Dict[str, Any]) -> Set[Tuple[int, int]]:
        """Return strictly interior walkable (x, z) cells for box, octagonal, or circular volumes."""
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        shape = v.get("shape", "box")
        if shape not in ("octagonal", "circular"):
            return {(x, z) for x in range(ox + 1, ox + w - 1) for z in range(oz + 1, oz + d - 1)}
        cx = ox + (w - 1) / 2.0
        cz = oz + (d - 1) / 2.0
        rx = max(2.5, (w - 1) / 2.0)
        rz = max(2.5, (d - 1) / 2.0)
        chamfer = max(1, min(w, d) // 3)
        shell: Set[Tuple[int, int]] = set()
        for x in range(ox, ox + w):
            for z in range(oz, oz + d):
                if shape == "octagonal":
                    dx_e = min(x - ox, (ox + w - 1) - x)
                    dz_e = min(z - oz, (oz + d - 1) - z)
                    if dx_e + dz_e < chamfer:
                        continue
                    shell.add((x, z))
                else:
                    if math.sqrt(((x - cx) / rx) ** 2 + ((z - cz) / rz) ** 2) <= 1.04:
                        shell.add((x, z))
        return {
            (x, z) for (x, z) in shell
            if all((x + dx, z + dz) in shell for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        }

    def _stair_material_name(self) -> str:
        fl = str(self.pal.get("floor", "spruce_planks")).replace("minecraft:", "")
        if fl.endswith("_planks"):
            cand = fl.replace("_planks", "_stairs")
            if cand in ("oak_stairs", "spruce_stairs", "birch_stairs", "jungle_stairs", "acacia_stairs", "dark_oak_stairs", "mangrove_stairs", "cherry_stairs", "bamboo_stairs", "crimson_stairs", "warped_stairs"):
                return cand
        corb = str(self.pal.get("corbel", "spruce_stairs")).replace("minecraft:", "")
        return corb if corb.endswith("_stairs") else "spruce_stairs"

    def _fence_material_name(self) -> str:
        fl = str(self.pal.get("floor", "spruce_planks")).replace("minecraft:", "")
        if fl.endswith("_planks"):
            cand = fl.replace("_planks", "_fence")
            if cand in ("oak_fence", "spruce_fence", "birch_fence", "jungle_fence", "acacia_fence", "dark_oak_fence", "mangrove_fence", "cherry_fence", "bamboo_fence", "crimson_fence", "warped_fence"):
                return cand
        fc = str(self.pal.get("fence", "spruce_fence")).replace("minecraft:", "")
        return fc if fc.endswith("_fence") else "spruce_fence"

    @staticmethod
    def _is_walk_passable_block(blk: Block) -> bool:
        sn = blk.short_name
        if sn in ("air", "cave_air", "void_air", "short_grass", "tall_grass", "fern", "poppy", "dandelion", "cornflower", "azure_bluet", "torch", "wall_torch", "candle", "red_candle", "purple_candle", "white_candle", "sea_pickle", "lever", "tripwire", "rail", "snow", "vine", "cave_vines", "glow_lichen"):
            return True
        if sn.endswith(("_door", "_fence_gate", "_carpet", "_pressure_plate", "_button", "_sign", "_wall_sign", "_banner", "_wall_banner", "_sapling", "_tulip", "_flower")):
            return True
        if sn.endswith("_trapdoor") and dict(blk.props).get("open") == "true":
            return True
        return False

    @staticmethod
    def _walk_support_height(blk: Block) -> Optional[float]:
        sn = blk.short_name
        if ArchitectCompiler._is_walk_passable_block(blk):
            return None
        if sn in ("water", "lava"):
            return None
        if sn.endswith("_slab"):
            tp = dict(blk.props).get("type", "bottom")
            return 0.5 if tp == "bottom" else 1.0
        if sn.endswith("_stairs"):
            return 0.5 if dict(blk.props).get("half", "bottom") == "bottom" else 1.0
        if sn.endswith(("_fence", "_wall", "_pane")) or sn == "iron_bars":
            return None
        return 1.0

    def _walk_bfs_from(
        self,
        seeds: List[Tuple[int, int, int]],
        bounds: Tuple[int, int, int, int, int, int],
    ) -> Set[Tuple[int, int, int]]:
        from collections import deque as _deque
        x0, y0, z0, x1, y1, z1 = bounds
        visited: Set[Tuple[int, int, int]] = set()
        q: Any = _deque()
        for sx, sy, sz in seeds:
            if not (x0 <= sx <= x1 and y0 <= sy <= y1 and z0 <= sz <= z1):
                continue
            sup = self._walk_support_height(self.grid.get(sx, sy - 1, sz))
            if sup is None:
                continue
            if self._is_walk_passable_block(self.grid.get(sx, sy, sz)) and self._is_walk_passable_block(self.grid.get(sx, sy + 1, sz)):
                if (sx, sy, sz) not in visited:
                    visited.add((sx, sy, sz))
                    q.append((sx, sy, sz))
        while q:
            cx, cy, cz = q.popleft()
            sup0 = self._walk_support_height(self.grid.get(cx, cy - 1, cz))
            if sup0 is None:
                continue
            s0 = (cy - 1) + sup0
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, nz = cx + dx, cz + dz
                if not (x0 <= nx <= x1 and z0 <= nz <= z1):
                    continue
                for dy in (-1, 0, 1):
                    ny = cy + dy
                    if not (y0 <= ny <= y1) or (nx, ny, nz) in visited:
                        continue
                    sup1 = self._walk_support_height(self.grid.get(nx, ny - 1, nz))
                    if sup1 is None:
                        continue
                    s1 = (ny - 1) + sup1
                    if s1 - s0 > 1.01 or s0 - s1 > 1.51:
                        continue
                    if not (self._is_walk_passable_block(self.grid.get(nx, ny, nz)) and self._is_walk_passable_block(self.grid.get(nx, ny + 1, nz))):
                        continue
                    visited.add((nx, ny, nz))
                    q.append((nx, ny, nz))
        return visited

    def _register_door_protected_zones(self) -> None:
        """Protect all exterior doors and their inward/outward 2-block vestibules from furniture/blocking props."""
        dvec = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
        for (x, y, z), blk in list(self.grid.blocks.items()):
            sn = blk.short_name
            if not sn.endswith("_door") or dict(blk.props).get("half", "lower") != "lower":
                continue
            facing = dict(blk.props).get("facing", "south")
            dx, dz = dvec.get(facing, (0, 1))
            for step in (-2, -1, 0, 1, 2):
                px, pz = x + dx * step, z + dz * step
                for hy in (0, 1, 2):
                    pos = (px, y + hy, pz)
                    self.protected_zones.add(pos)
                    self.protected_walkways.add(pos)
                    if step != 0:
                        self.passage_air_zones.add(pos)

    def _carve_inter_volume_passages(self) -> Dict[str, int]:
        """
        Root-cause fix: carve clean arched passages (width 2 or 1 for narrow wings, height 3)
        between EVERY pair of touching/overlapping volumes sharing a floor level (plus tall towers
        whose height spans an adjacent upper floor).
        """
        vols = list(self.volumes.values())
        if len(vols) < 2:
            return {"passages_carved": 0, "air_cells_cleared": 0}
        passages_carved = 0
        air_cleared = 0
        floor_blk = Block.parse(self.pal.get("floor", "spruce_planks"))
        frame_blk = Block.parse(self.pal.get("frame", "spruce_log"))
        if "log" in frame_blk.short_name:
            frame_blk = frame_blk.with_props(axis="y")
        beam_blk = Block.parse(self.pal.get("beam", "stripped_spruce_log"))

        interiors = {v["id"]: self._volume_interior_cells(v) for v in vols}

        for i in range(len(vols)):
            va = vols[i]
            if va.get("role") == "porch":
                continue
            oxa, oya, oza = va["origin"]
            wa, ha, da = va["size"]
            ia = interiors[va["id"]]
            if not ia:
                continue
            for j in range(i + 1, len(vols)):
                vb = vols[j]
                if vb.get("role") == "porch":
                    continue
                oxb, oyb, ozb = vb["origin"]
                wb, hb, db = vb["size"]
                ib = interiors[vb["id"]]
                if not ib:
                    continue

                # Determine shared floor level:
                # 1) same floor (|oya - oyb| <= 1)
                # 2) tall multi-story volume (e.g. attached_tower) spanning the other volume's floor
                floor_ys: List[int] = []
                if abs(oya - oyb) <= 1:
                    floor_ys.append(max(oya, oyb))
                else:
                    if oya < oyb < oya + ha - 2:
                        floor_ys.append(oyb)
                    if oyb < oya < oyb + hb - 2:
                        floor_ys.append(oya)
                if not floor_ys:
                    continue

                ax0, ax1 = oxa, oxa + wa - 1
                az0, az1 = oza, oza + da - 1
                bx0, bx1 = oxb, oxb + wb - 1
                bz0, bz1 = ozb, ozb + db - 1
                ix0, ix1 = max(ax0, bx0), min(ax1, bx1)
                iz0, iz1 = max(az0, bz0), min(az1, bz1)

                # Candidate seam along X (passage moves E-W) or along Z (passage moves N-S)
                cand_axes: List[Tuple[int, str, List[int]]] = []
                # Along X: boxes overlap or touch in X, share >= 1 interior Z row in BOTH volumes
                if ix0 <= ix1 + 1 and iz1 - iz0 >= 2:
                    shared_z = [z for z in range(iz0 + 1, iz1) if any((x, z) in ia for x in range(ax0 + 1, ax1)) and any((x, z) in ib for x in range(bx0 + 1, bx1))]
                    if shared_z:
                        cand_axes.append((len(shared_z), "x", sorted(shared_z)))
                # Along Z: boxes overlap or touch in Z, share >= 1 interior X col in BOTH volumes
                if iz0 <= iz1 + 1 and ix1 - ix0 >= 2:
                    shared_x = [x for x in range(ix0 + 1, ix1) if any((x, z) in ia for z in range(az0 + 1, az1)) and any((x, z) in ib for z in range(bz0 + 1, bz1))]
                    if shared_x:
                        cand_axes.append((len(shared_x), "z", sorted(shared_x)))
                if not cand_axes:
                    continue

                cand_axes.sort(key=lambda t: t[0], reverse=True)
                _, axis, shared_coords = cand_axes[0]

                # Choose contiguous middle band of shared_coords (width 2 if >= 4 available, else 1)
                # Prefer coords whose interior cells sit closest to the seam!
                if axis == "x":
                    # Find center Z that actually has an interior cell in both volumes within 2..4 blocks of the seam
                    a_left = (ax0 + wa / 2.0) < (bx0 + wb / 2.0)
                    valid_z = []
                    for z in shared_coords:
                        xa_edge = max((x for (x, zz) in ia if zz == z), default=None) if a_left else min((x for (x, zz) in ia if zz == z), default=None)
                        xb_edge = min((x for (x, zz) in ib if zz == z), default=None) if a_left else max((x for (x, zz) in ib if zz == z), default=None)
                        if xa_edge is not None and xb_edge is not None and abs(xb_edge - xa_edge) <= 5:
                            valid_z.append((z, xa_edge, xb_edge))
                    if not valid_z:
                        continue
                    valid_z.sort(key=lambda item: item[0])
                    mid_idx = len(valid_z) // 2
                    if len(valid_z) >= 4 and mid_idx > 0 and valid_z[mid_idx][0] - valid_z[mid_idx - 1][0] == 1:
                        band = [valid_z[mid_idx - 1], valid_z[mid_idx]]
                    else:
                        band = [valid_z[mid_idx]]
                else:
                    a_north = (az0 + da / 2.0) < (bz0 + db / 2.0)
                    valid_x = []
                    for x in shared_coords:
                        za_edge = max((z for (xx, z) in ia if xx == x), default=None) if a_north else min((z for (xx, z) in ia if xx == x), default=None)
                        zb_edge = min((z for (xx, z) in ib if xx == x), default=None) if a_north else max((z for (xx, z) in ib if xx == x), default=None)
                        if za_edge is not None and zb_edge is not None and abs(zb_edge - za_edge) <= 5:
                            valid_x.append((x, za_edge, zb_edge))
                    if not valid_x:
                        continue
                    valid_x.sort(key=lambda item: item[0])
                    mid_idx = len(valid_x) // 2
                    if len(valid_x) >= 4 and mid_idx > 0 and valid_x[mid_idx][0] - valid_x[mid_idx - 1][0] == 1:
                        band = [valid_x[mid_idx - 1], valid_x[mid_idx]]
                    else:
                        band = [valid_x[mid_idx]]

                for floor_y in floor_ys:
                    for coord, ea, eb in band:
                        step_dir = 1 if eb >= ea else -1
                        # Extend 1-2 blocks inward into BOTH rooms (clamped strictly to each interior!)
                        lo_ext, hi_ext = min(ea, eb), max(ea, eb)
                        in_a_extra = 0
                        in_b_extra = 0
                        for k in (1, 2):
                            pa = ea - step_dir * k
                            if (axis == "x" and (pa, coord) in ia) or (axis == "z" and (coord, pa) in ia):
                                in_a_extra = k
                        for k in (1, 2):
                            pb = eb + step_dir * k
                            if (axis == "x" and (pb, coord) in ib) or (axis == "z" and (coord, pb) in ib):
                                in_b_extra = k
                        if step_dir == 1:
                            c_start, c_end = lo_ext - in_a_extra, hi_ext + in_b_extra
                        else:
                            c_start, c_end = lo_ext - in_b_extra, hi_ext + in_a_extra
                        beam_b = beam_blk.with_props(axis="z" if axis == "x" else "x") if "log" in beam_blk.short_name else beam_blk
                        for c_pos in range(c_start, c_end + 1):
                            px, pz = (c_pos, coord) if axis == "x" else (coord, c_pos)
                            is_inward_ext = not (lo_ext <= c_pos <= hi_ext)
                            is_tower_pair = (va.get("role") == "tower" or vb.get("role") == "tower")
                            # Avoid chewing through a tower's central spiral-stair pillar or slab treads during inward extension
                            if is_inward_ext and is_tower_pair:
                                if (axis == "x" and (px, coord) not in ia and (px, coord) not in ib):
                                    continue
                                has_stair_here = any(
                                    ("stairs" in self.grid.get(px, floor_y + hy, pz).short_name or "slab" in self.grid.get(px, floor_y + hy, pz).short_name)
                                    for hy in (1, 2, 3)
                                )
                                if has_stair_here:
                                    continue
                            # Guarantee solid floor under the entire passage
                            cur_fl = self.grid.get(px, floor_y, pz)
                            if self._walk_support_height(cur_fl) is None or cur_fl.short_name.endswith("_slab") or cur_fl.short_name.endswith("_stairs"):
                                if (px, floor_y, pz) not in self.stair_treads:
                                    self.grid.set(px, floor_y, pz, floor_blk, "wall")
                            # Carve clean 3-block air passage (floor_y + 1 .. floor_y + 3)
                            for hy in (1, 2, 3):
                                p_air = (px, floor_y + hy, pz)
                                if p_air in self.stair_treads:
                                    continue
                                cur_sn = self.grid.get(*p_air).short_name
                                if is_inward_ext and (cur_sn.endswith("_slab") or cur_sn.endswith("_stairs")):
                                    continue
                                if self.grid.get(*p_air) != AIR:
                                    self.grid.set(*p_air, AIR)
                                    air_cleared += 1
                                self.protected_zones.add(p_air)
                                self.protected_walkways.add(p_air)
                                self.passage_air_zones.add(p_air)
                            # Frame beam header at floor_y + 4 on seam blocks where ceiling/wall exists
                            if lo_ext <= c_pos <= hi_ext and self.grid.has(px, floor_y + 4, pz):
                                h_sn = self.grid.get(px, floor_y + 4, pz).short_name
                                if "stairs" not in h_sn and "door" not in h_sn and (px, floor_y + 4, pz) not in self.stair_headroom:
                                    self.grid.set(px, floor_y + 4, pz, beam_b, "frame_roof")
                    # Decorative flanking timber jambs outside the band at the seam center
                    if band:
                        mid_ea = band[0][1]
                        mid_eb = band[0][2]
                        seam_mid = (mid_ea + mid_eb) // 2
                        b_lo = band[0][0] - 1
                        b_hi = band[-1][0] + 1
                        for jamb_c in (b_lo, b_hi):
                            jx, jz = (seam_mid, jamb_c) if axis == "x" else (jamb_c, seam_mid)
                            if (jx, floor_y + 1, jz) in self.protected_zones:
                                continue
                            if self.grid.has(jx, floor_y + 1, jz) and "door" not in self.grid.get(jx, floor_y + 1, jz).short_name:
                                for hy in (1, 2, 3, 4):
                                    if (jx, floor_y + hy, jz) not in self.passage_air_zones and (jx, floor_y + hy, jz) not in self.stair_headroom and self.grid.has(jx, floor_y + hy, jz):
                                        self.grid.set(jx, floor_y + hy, jz, frame_blk, "frame_roof")
                    passages_carved += 1
        return {"passages_carved": passages_carved, "air_cells_cleared": air_cleared}

    def _ensure_vertical_staircases(self) -> Dict[str, int]:
        """
        Root-cause fix: guarantee EVERY upper volume U (oy_u >= oy_l + 4) overlapping a lower volume L
        is cardinally reachable via a real walkable staircase (straight or L-shaped fallback) with
        full 3-block headroom, ceiling/floor cutout, upper-floor safety railings, and protected landings.
        """
        vols = list(self.volumes.values())
        stats = {
            "staircases_built": 0,
            "straight_stairs": 0,
            "l_stairs": 0,
            "spiral_verified": 0,
            "underside_stairs": 0,
        }
        if len(vols) < 2:
            return stats

        stair_blk = Block.parse(self._stair_material_name())
        fence_blk = Block.parse(self._fence_material_name())
        floor_blk = Block.parse(self.pal.get("floor", "spruce_planks"))
        opp_dir = {"east": "west", "west": "east", "south": "north", "north": "south"}

        # Compute full building search bounds once
        min_x, min_y, min_z, max_x, max_y, max_z = self.grid.bounds()
        full_bounds = (min_x - 1, min_y, min_z - 1, max_x + 1, max_y + 2, max_z + 1)

        upper_vols = sorted(
            [v for v in vols if v.get("role") not in ("empty", "porch")],
            key=lambda v: v["origin"][1],
        )

        dvecs = {"east": (1, 0), "west": (-1, 0), "south": (0, 1), "north": (0, -1)}

        for uv in upper_vols:
            oxu, oyu, ozu = uv["origin"]
            wu, hu, du = uv["size"]
            iu = self._volume_interior_cells(uv)
            if not iu:
                continue

            # Find overlapping lower volume L with oyu >= oyl + 4
            best_lv: Optional[Dict[str, Any]] = None
            best_area = 0
            best_overlap: Optional[Tuple[int, int, int, int]] = None
            for lv in vols:
                if lv["id"] == uv["id"] or lv.get("role") in ("empty", "porch"):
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
                    best_overlap = (ix0, iz0, ix1, iz1)
            if best_lv is None or best_overlap is None:
                continue

            oxl, oyl, ozl = best_lv["origin"]
            il = self._volume_interior_cells(best_lv)
            lower_seeds = [(x, oyl + 1, z) for (x, z) in il]
            reach = self._walk_bfs_from(lower_seeds, full_bounds)
            if any((x, oyu + 1, z) in reach for (x, z) in iu):
                stats["spiral_verified"] += 1
                continue

            rise = oyu - oyl
            if rise < 3 or rise > 10:
                continue
            ix0, iz0, ix1, iz1 = best_overlap

            # Hard-blocked 2D cells: exterior doors, carved inter-volume passages, existing stairs
            hard_2d: Set[Tuple[int, int]] = set()
            for (px, py, pz) in self.protected_zones:
                if oyl <= py <= oyu + 3:
                    hard_2d.add((px, pz))
            for x in range(ix0 - 1, ix1 + 2):
                for z in range(iz0 - 1, iz1 + 2):
                    for yy in (oyl + 1, oyl + 2, oyu + 1):
                        sn = self.grid.get(x, yy, z).short_name
                        if "door" in sn:
                            for ddx in (-1, 0, 1):
                                for ddz in (-1, 0, 1):
                                    hard_2d.add((x + ddx, z + ddz))

            max_ceil_y = oyu + hu - 1
            floor_short = floor_blk.short_name

            def _cell_collision_penalty(cx_p: int, cy_p: int, cz_p: int, allow_floor_cut: bool = False) -> Tuple[int, float]:
                blk = self.grid.get(cx_p, cy_p, cz_p)
                sn = blk.short_name
                if sn in ("air", "cave_air", "void_air") or sn.endswith("_carpet"):
                    return (0, 0.0)
                if allow_floor_cut and (sn == floor_short or sn.endswith("_planks") or sn.endswith("_slab")):
                    return (0, 0.0)
                if any(k in sn for k in ("door", "campfire", "furnace", "smoker", "glass_pane", "glass")):
                    return (1, 28.0)
                if any(k in sn for k in ("bricks", "cobblestone", "cobbled_deepslate", "deepslate_bricks")):
                    return (1, 24.0)
                if any(k in sn for k in (
                    "bookshelf", "chest", "barrel", "bed", "crafting_table", "lectern",
                    "cauldron", "enchanting_table", "brewing_stand", "anvil", "smithing_table",
                    "lantern", "candle", "flower_pot", "potted_", "decorated_pot",
                )):
                    return (1, 15.0)
                return (1, 10.0)

            def _score_plan(
                entry: Tuple[int, int],
                treads: List[Tuple[int, int, int, str]],
                landing: Optional[Tuple[int, int, int]],
                exit_cell: Tuple[int, int],
            ) -> Optional[Tuple[int, int, float, Dict[str, Any]]]:
                all_xz = [entry, exit_cell] + [(t[0], t[1]) for t in treads]
                if landing is not None:
                    all_xz.append((landing[0], landing[1]))
                if len(set(all_xz)) != len(all_xz):
                    return None
                for (px, pz) in all_xz:
                    if not (ix0 <= px <= ix1 and iz0 <= pz <= iz1):
                        return None
                    if (px, pz) not in il or (px, pz) not in iu:
                        return None
                    if (px, pz) in hard_2d:
                        return None

                # Count collisions with existing blocks (fireplaces, chimneys, windows, doors, furniture)
                seen_coll: Set[Tuple[int, int, int]] = set()
                seen_adj: Set[Tuple[int, int, int]] = set()
                direct_coll = 0
                adj_coll = 0
                coll_pen = 0.0

                def _check_direct(cx_p: int, cy_p: int, cz_p: int, allow_floor_cut: bool = False) -> None:
                    nonlocal direct_coll, coll_pen
                    pos = (cx_p, cy_p, cz_p)
                    if pos in seen_coll:
                        return
                    seen_coll.add(pos)
                    c_cnt, c_pen = _cell_collision_penalty(cx_p, cy_p, cz_p, allow_floor_cut=allow_floor_cut)
                    direct_coll += c_cnt
                    coll_pen += c_pen

                def _check_adj(cx_p: int, cy_p: int, cz_p: int) -> None:
                    nonlocal adj_coll, coll_pen
                    for adx, adz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx_a, nz_a = cx_p + adx, cz_p + adz
                        pos = (nx_a, cy_p, nz_a)
                        if pos in seen_coll or pos in seen_adj:
                            continue
                        seen_adj.add(pos)
                        asn = self.grid.get(nx_a, cy_p, nz_a).short_name
                        if any(k in asn for k in ("glass_pane", "glass", "door", "campfire", "furnace", "smoker")):
                            adj_coll += 1
                            coll_pen += 8.0

                for hy in (1, 2, 3):
                    if oyl + hy < max_ceil_y:
                        _check_direct(entry[0], oyl + hy, entry[1], allow_floor_cut=(oyl + hy == oyu))
                    if oyu + hy < max_ceil_y:
                        _check_direct(exit_cell[0], oyu + hy, exit_cell[1], allow_floor_cut=False)
                for step_idx, (tx, tz, ty, _tf) in enumerate(treads):
                    if ty <= oyu:
                        _check_direct(tx, ty, tz, allow_floor_cut=(ty == oyu))
                    if step_idx >= 1 and ty <= oyu and ty - 1 > oyl:
                        _check_direct(tx, ty - 1, tz, allow_floor_cut=False)
                    for hy in (1, 2, 3):
                        if ty + hy < max_ceil_y:
                            _check_direct(tx, ty + hy, tz, allow_floor_cut=(ty + hy == oyu))
                    for ay in range(ty, min(max_ceil_y, ty + 3)):
                        _check_adj(tx, ay, tz)
                if landing is not None:
                    lx_p, lz_p, ly_p = landing
                    _check_direct(lx_p, ly_p, lz_p, allow_floor_cut=(ly_p == oyu))
                    for hy in (1, 2, 3):
                        if ly_p + hy < max_ceil_y:
                            _check_direct(lx_p, ly_p + hy, lz_p, allow_floor_cut=(ly_p + hy == oyu))

                # Score: strictly prefer wall-hugging straight runs, far from doors/passages, minimal collisions!
                wall_touches = sum(
                    1 for (px, pz) in all_xz
                    if px in (ix0, ix1) or pz in (iz0, iz1)
                )
                center_intrusion = sum(
                    1 for (px, pz) in all_xz
                    if min(px - ix0, ix1 - px, pz - iz0, iz1 - pz) >= 2
                )
                if hard_2d:
                    min_hd = min(math.hypot(px - hx, pz - hz) for (px, pz) in all_xz for (hx, hz) in hard_2d)
                else:
                    min_hd = 5.0
                exit_margin = min(exit_cell[0] - ix0, ix1 - exit_cell[0], exit_cell[1] - iz0, iz1 - exit_cell[1])
                is_straight_run = (landing is None)
                score = (
                    wall_touches * 4.5
                    + (10.0 if is_straight_run else 0.0)
                    - center_intrusion * 18.0
                    + min(min_hd, 5.0) * 1.5
                    + (1.0 if exit_margin >= 1 else 0.0)
                    - coll_pen
                )
                return (direct_coll, adj_coll, score, {"entry": entry, "treads": treads, "landing": landing, "exit": exit_cell})

            def _is_better(cand: Tuple[int, int, float, Dict[str, Any]], best_key: Optional[Tuple[int, int, float]]) -> bool:
                if best_key is None:
                    return True
                return (cand[0], cand[1], -cand[2]) < (best_key[0], best_key[1], -best_key[2])

            best_plan: Optional[Dict[str, Any]] = None
            best_key: Optional[Tuple[int, int, float]] = None
            best_kind = "straight"

            # 1) Try straight staircase hugging interior walls (or 1 block inset as fallback)
            # Needs rise + 2 cells: [entry] + [rise stairs at y=oyl+1..oyu] + [exit]
            rows_order = sorted(set([iz0, iz1, iz0 + 1, iz1 - 1] + list(range(iz0, iz1 + 1))))
            cols_order = sorted(set([ix0, ix1, ix0 + 1, ix1 - 1] + list(range(ix0, ix1 + 1))))
            for rz in rows_order:
                for f_name in ("east", "west"):
                    dx = dvecs[f_name][0]
                    for sx in range(ix0, ix1 + 1):
                        entry = (sx, rz)
                        treads = [(sx + (i + 1) * dx, rz, oyl + 1 + i, f_name) for i in range(rise)]
                        exit_c = (sx + (rise + 1) * dx, rz)
                        res = _score_plan(entry, treads, None, exit_c)
                        if res and _is_better(res, best_key):
                            best_key, best_plan, best_kind = (res[0], res[1], res[2]), res[3], "straight"
            for cx_s in cols_order:
                for f_name in ("south", "north"):
                    dz = dvecs[f_name][1]
                    for sz in range(iz0, iz1 + 1):
                        entry = (cx_s, sz)
                        treads = [(cx_s, sz + (i + 1) * dz, oyl + 1 + i, f_name) for i in range(rise)]
                        exit_c = (cx_s, sz + (rise + 1) * dz)
                        res = _score_plan(entry, treads, None, exit_c)
                        if res and _is_better(res, best_key):
                            best_key, best_plan, best_kind = (res[0], res[1], res[2]), res[3], "straight"

            # 2) Fallback: L-shaped staircase when no straight flight exists OR straight flights collide!
            if best_plan is None or (best_key is not None and (best_key[0] > 0 or best_key[1] > 0)):
                turns = {
                    "east": ("south", "north"),
                    "west": ("south", "north"),
                    "south": ("east", "west"),
                    "north": ("east", "west"),
                }
                for leg1 in range(1, rise):
                    leg2 = rise - leg1
                    for sx in range(ix0, ix1 + 1):
                        for sz in range(iz0, iz1 + 1):
                            for f1, (f2a, f2b) in turns.items():
                                dx1, dz1 = dvecs[f1]
                                entry = (sx, sz)
                                treads1 = [(sx + (i + 1) * dx1, sz + (i + 1) * dz1, oyl + 1 + i, f1) for i in range(leg1)]
                                lx = sx + (leg1 + 1) * dx1
                                lz = sz + (leg1 + 1) * dz1
                                land_y = oyl + leg1
                                for f2 in (f2a, f2b):
                                    dx2, dz2 = dvecs[f2]
                                    treads2 = [(lx + (j + 1) * dx2, lz + (j + 1) * dz2, land_y + 1 + j, f2) for j in range(leg2)]
                                    exit_c = (lx + (leg2 + 1) * dx2, lz + (leg2 + 1) * dz2)
                                    res = _score_plan(entry, treads1 + treads2, (lx, lz, land_y), exit_c)
                                    if res and _is_better(res, best_key):
                                        best_key, best_plan, best_kind = (res[0], res[1], res[2]), res[3], "l_stairs"

            # Last resort: relax hard_2d to strictly exclude only door cells directly (radius 0)
            if best_plan is None:
                strict_doors: Set[Tuple[int, int]] = set()
                for x in range(ix0 - 1, ix1 + 2):
                    for z in range(iz0 - 1, iz1 + 2):
                        if "door" in self.grid.get(x, oyl + 1, z).short_name:
                            strict_doors.add((x, z))
                hard_2d = strict_doors
                for leg1 in range(1, rise):
                    leg2 = rise - leg1
                    for sx in range(ix0, ix1 + 1):
                        for sz in range(iz0, iz1 + 1):
                            for f1, f2s in (("east", ("south", "north")), ("west", ("south", "north")), ("south", ("east", "west")), ("north", ("east", "west"))):
                                dx1, dz1 = dvecs[f1]
                                entry = (sx, sz)
                                treads1 = [(sx + (i + 1) * dx1, sz + (i + 1) * dz1, oyl + 1 + i, f1) for i in range(leg1)]
                                lx, lz, land_y = sx + (leg1 + 1) * dx1, sz + (leg1 + 1) * dz1, oyl + leg1
                                for f2 in f2s:
                                    dx2, dz2 = dvecs[f2]
                                    treads2 = [(lx + (j + 1) * dx2, lz + (j + 1) * dz2, land_y + 1 + j, f2) for j in range(leg2)]
                                    exit_c = (lx + (leg2 + 1) * dx2, lz + (leg2 + 1) * dz2)
                                    res = _score_plan(entry, treads1 + treads2, (lx, lz, land_y), exit_c)
                                    if res and _is_better(res, best_key):
                                        best_key, best_plan, best_kind = (res[0], res[1], res[2]), res[3], "l_stairs"

            if best_plan is None:
                continue

            entry = best_plan["entry"]
            treads = best_plan["treads"]
            landing = best_plan["landing"]
            exit_c = best_plan["exit"]

            # 1) Clear entry floor + protect entire lower 2x2x3 entry landing against furnishing!
            max_ceil_y = oyu + hu - 1
            first_tread_xz = (treads[0][0], treads[0][1])
            entry_apron: Set[Tuple[int, int]] = {entry}
            for dxa in (0, 1, -1):
                for dza in (0, 1, -1):
                    if len(entry_apron) >= 4:
                        break
                    ax, az = entry[0] + dxa, entry[1] + dza
                    if (ax, az) in il and (ax, az) != first_tread_xz:
                        entry_apron.add((ax, az))
            for (ax, az) in entry_apron:
                if (ax, oyl, az) not in self.stair_headroom:
                    self.grid.set(ax, oyl, az, floor_blk, "wall")
                self.stair_treads.add((ax, oyl, az))
                for hy in (1, 2, 3):
                    if oyl + hy >= max_ceil_y:
                        continue
                    pe = (ax, oyl + hy, az)
                    if pe not in self.stair_treads:
                        self.grid.set(*pe, AIR)
                        self.stair_headroom.add(pe)
                        self.protected_zones.add(pe)
                        self.protected_walkways.add(pe)
                        self.passage_air_zones.add(pe)

            # 2) Place stair treads + cut ceiling/floor hole + 3-block headroom above EVERY tread (never cutting top ceiling!)
            hole_cells: Set[Tuple[int, int]] = set()
            for (tx, tz, ty, tface) in treads:
                if ty > oyu:
                    continue
                self.grid.set(tx, ty, tz, stair_blk.with_props(facing=tface, half="bottom"), "frame_roof")
                self.stair_treads.add((tx, ty, tz))
                self.stair_headroom.discard((tx, ty, tz))
                self.protected_zones.add((tx, ty, tz))
                self.protected_walkways.add((tx, ty, tz))
                for hy in (1, 2, 3):
                    if ty + hy >= max_ceil_y:
                        continue
                    ph = (tx, ty + hy, tz)
                    if ph not in self.stair_treads:
                        self.grid.set(*ph, AIR)
                        self.stair_headroom.add(ph)
                        self.protected_zones.add(ph)
                        self.protected_walkways.add(ph)
                    if ty + hy == oyu:
                        hole_cells.add((tx, tz))
                # Ensure floor block at oyu directly over lower treads is opened if within headroom
                if ty < oyu and (tx, tz) in hole_cells:
                    self.grid.set(tx, oyu, tz, AIR)
                    self.stair_headroom.add((tx, oyu, tz))

            # 3) Place corner landing (if L-stair) + 3-block headroom (capped below upper ceiling)
            if landing is not None:
                lx, lz, ly = landing
                self.grid.set(lx, ly, lz, floor_blk, "frame_roof")
                self.stair_treads.add((lx, ly, lz))
                self.stair_headroom.discard((lx, ly, lz))
                self.protected_zones.add((lx, ly, lz))
                self.protected_walkways.add((lx, ly, lz))
                for hy in (1, 2, 3):
                    if ly + hy >= max_ceil_y:
                        continue
                    ph = (lx, ly + hy, lz)
                    if ph not in self.stair_treads:
                        self.grid.set(*ph, AIR)
                        self.stair_headroom.add(ph)
                        self.protected_zones.add(ph)
                        self.protected_walkways.add(ph)
                    if ly + hy == oyu:
                        hole_cells.add((lx, lz))

            # 4) Ensure solid exit landing + clean 2x2x3 exit apron on upper floor!
            ex, ez = exit_c
            self.grid.set(ex, oyu, ez, floor_blk, "wall")
            self.stair_treads.add((ex, oyu, ez))
            self.stair_headroom.discard((ex, oyu, ez))
            top_tread_xz = (treads[-1][0], treads[-1][1])
            exit_apron: Set[Tuple[int, int]] = {(ex, ez)}
            # Expand exit apron to a clean 2x2 inside U's interior without overwriting stair hole
            for dxa in (0, 1, -1):
                for dza in (0, 1, -1):
                    if len(exit_apron) >= 4:
                        break
                    ax, az = ex + dxa, ez + dza
                    if (ax, az) in iu and (ax, az) not in hole_cells and (ax, az) != top_tread_xz:
                        exit_apron.add((ax, az))
            for (ax, az) in exit_apron:
                if (ax, oyu, az) not in self.stair_headroom and not self.grid.has(ax, oyu, az):
                    self.grid.set(ax, oyu, az, floor_blk, "wall")
                self.stair_treads.add((ax, oyu, az))
                for hy in (1, 2, 3):
                    if oyu + hy >= max_ceil_y:
                        continue
                    pe = (ax, oyu + hy, az)
                    if pe not in self.stair_treads:
                        self.grid.set(*pe, AIR)
                        self.stair_headroom.add(pe)
                        self.protected_zones.add(pe)
                        self.protected_walkways.add(pe)
                        self.passage_air_zones.add(pe)

            # 4b) Solid underside soffit: inverted opposite stair beneath every overhanging tread (step_idx >= 1)
            for step_idx, (tx, tz, ty, tface) in enumerate(treads):
                if step_idx >= 1 and ty <= oyu and ty - 1 > oyl:
                    under_pos = (tx, ty - 1, tz)
                    if self.grid.get(*under_pos) == AIR and under_pos not in self.stair_treads:
                        self.grid.set(
                            tx, ty - 1, tz,
                            stair_blk.with_props(facing=opp_dir.get(tface, "west"), half="top"),
                            "frame_roof",
                        )
                        self.stair_treads.add(under_pos)
                        self.stair_headroom.discard(under_pos)
                        self.protected_zones.add(under_pos)
                        stats["underside_stairs"] += 1

            # Verify a solid ceiling/roof slab remains above the stairwell opening (never open to the sky!)
            cap_y = oyu + hu
            for (hx, hz) in set(hole_cells) | exit_apron:
                if self.grid.get(hx, cap_y, hz) == AIR:
                    self.grid.set(hx, cap_y, hz, floor_blk, "frame_roof")

            # 5) Upper-floor protective fence railings around the stairwell hole (never blocking exit!)
            for (hx, hz) in hole_cells:
                # Protect hole perimeter at upper floor from furniture
                self.protected_zones.add((hx, oyu + 1, hz))
                for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, nz = hx + dx, hz + dz
                    if (nx, nz) in hole_cells or (nx, nz) == top_tread_xz or (nx, nz) in exit_apron:
                        continue
                    if (nx, nz) not in iu:
                        continue
                    if (nx, oyu + 1, nz) in self.stair_headroom or (nx, oyu + 1, nz) in self.protected_zones:
                        continue
                    if self._walk_support_height(self.grid.get(nx, oyu, nz)) == 1.0 and self.grid.get(nx, oyu + 1, nz) == AIR:
                        self.grid.set(nx, oyu + 1, nz, fence_blk, "frame_roof")

            stats["staircases_built"] += 1
            if best_kind == "straight":
                stats["straight_stairs"] += 1
            else:
                stats["l_stairs"] += 1

        return stats

    def _enforce_protected_zones(self) -> int:
        """Re-clear passage & stair headroom air cells after furnishing/lighting without deleting treads/doors/floors."""
        cleared = 0
        for pos in list(self.passage_air_zones):
            if pos in self.stair_treads:
                continue
            blk = self.grid.get(*pos)
            sn = blk.short_name
            if sn == "air" or sn.endswith("_door") or sn.endswith("_carpet") or sn.endswith("_stairs") or sn.endswith("_slab"):
                continue
            self.grid.set(*pos, AIR)
            cleared += 1
        return cleared

    def _inside_other_volume(self, x: int, y: int, z: int, ignore_id: str) -> bool:
        for vid, ov in self.volumes.items():
            if vid == ignore_id:
                continue
            ox, oy, oz = ov["origin"]
            w, h, d = ov["size"]
            if ox <= x < ox + w and oy <= y < oy + h and oz <= z < oz + d:
                return True
        return False

    def _inside_other_volume_interior(self, x: int, y: int, z: int, self_vid: str) -> bool:
        """Return True if (x, y, z) lies strictly inside the horizontal interior of any other volume."""
        for vid, ov in self.volumes.items():
            if vid == self_vid:
                continue
            vx, vy, vz = ov["origin"]
            vw, vh, vd = ov["size"]
            if vx < x < vx + vw - 1 and vz < z < vz + vd - 1 and vy <= y < vy + vh:
                return True
        return False

    def _wall_inside_same_floor_interior(self, x: int, y: int, z: int, v: Dict[str, Any]) -> bool:
        """Shape-aware check: is wall cell (x, y, z) strictly inside another same-floor volume's interior?"""
        ox_v, oy_v, oz_v = v["origin"]
        w_v, h_v, d_v = v["size"]
        if not (oy_v < y < oy_v + h_v - 1):
            return False
        for vid, ov in self.volumes.items():
            if vid == v["id"]:
                continue
            ox_o, oy_o, oz_o = ov["origin"]
            w_o, h_o, d_o = ov["size"]
            if abs(oy_v - oy_o) > 1 or not (oy_o <= y < oy_o + h_o):
                continue
            if not (ox_o < x < ox_o + w_o - 1 and oz_o < z < oz_o + d_o - 1):
                continue
            shp = ov.get("shape", "box")
            if shp in ("octagonal", "circular"):
                cx_o = ox_o + (w_o - 1) / 2.0
                cz_o = oz_o + (d_o - 1) / 2.0
                rx_o = max(1.0, (w_o - 1) / 2.0)
                rz_o = max(1.0, (d_o - 1) / 2.0)
                nx = abs(x - cx_o) / rx_o
                nz = abs(z - cz_o) / rz_o
                if shp == "octagonal":
                    if not ((nx + nz) < 1.25 and nx < 0.95 and nz < 0.95):
                        continue
                elif not ((nx * nx + nz * nz) < 0.82):
                    continue
            return True
        return False

    def _build_volume_shell(self, v: Dict[str, Any]) -> None:
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        fh = int(v.get("foundation_height", 1))
        wall_grad = self.pal["upper_wall_gradient"] if v.get("use_upper_wall") else self.pal["wall_gradient"]
        found_grad = self.pal["foundation"]
        floor_blk = Block.parse(self.pal["floor"])

        for x in range(ox, ox + w):
            for z in range(oz, oz + d):
                is_edge_x = (x == ox or x == ox + w - 1)
                is_edge_z = (z == oz or z == oz + d - 1)
                is_wall = is_edge_x or is_edge_z
                is_corner = is_edge_x and is_edge_z
                if is_wall and fh > 0:
                    self.grid.set(x, oy, z, self._pick_gradient(found_grad, x, oy, z, oy, oy + max(1, fh)), "frame_roof")
                else:
                    self.grid.set(x, oy, z, floor_blk, "wall")
                for y in range(oy + 1, oy + h):
                    if is_wall:
                        # Skip redundant interior stub walls strictly inside another same-floor volume (keep floor & top beam!)
                        if self._wall_inside_same_floor_interior(x, y, z, v):
                            if not self.grid.has(x, y, z):
                                self.grid.set(x, y, z, AIR)
                            continue
                        if y < oy + fh:
                            self.grid.set(x, y, z, self._pick_gradient(found_grad, x, y, z, oy, oy + fh, moisture_bias=0.14), "frame_roof")
                        else:
                            # Vertical moisture rising damp on bottom 2 rows above foundation
                            moisture = 0.0
                            if y <= oy + fh + 1:
                                streak_m = value_noise_3d(x, y * 0.3, z, scale=2.0, seed=self.seed + 131)
                                base_m = 0.28 if y == oy + fh else 0.16
                                moisture = base_m * (0.65 + 0.7 * streak_m)
                            # Overhang AO under eaves, jetties, and corners
                            has_roof = bool(v.get("roof") and v["roof"].get("type", "none") != "none")
                            roof_ov = int(v.get("roof", {}).get("overhang", 1)) if has_roof else 0
                            overhang_ao = 0.0
                            if y == oy + h - 1:
                                overhang_ao = 0.26 if (has_roof and roof_ov > 0) or v.get("jetty", False) else 0.20
                            elif y == oy + h - 2 and has_roof and roof_ov > 0:
                                overhang_ao = 0.14
                            elif is_corner:
                                overhang_ao = 0.20
                            if v.get("jetty", False) and y == oy + fh:
                                overhang_ao = max(overhang_ao, 0.16)
                            self.grid.set(
                                x, y, z,
                                self._pick_gradient(wall_grad, x, y, z, oy + fh, oy + h - 1, ao_bias=overhang_ao, moisture_bias=moisture),
                                "wall",
                            )
                    elif not self.grid.has(x, y, z):
                        self.grid.set(x, y, z, AIR)
                if not is_wall:
                    self.grid.set(x, oy + h, z, floor_blk, "wall")

        if v.get("beam_ceiling", False) and h >= 5:
            spacing = max(3, int(v.get("bay_spacing", 4)))
            beam_blk = Block.parse(self.pal["beam"])
            if w >= d:
                bz = beam_blk.with_props(axis="z") if "log" in beam_blk.short_name else beam_blk
                for bx in range(ox + spacing, ox + w - 2, spacing):
                    for z in range(oz + 1, oz + d - 1):
                        self.grid.set(bx, oy + h - 1, z, bz, "frame_roof")
            else:
                bx_b = beam_blk.with_props(axis="x") if "log" in beam_blk.short_name else beam_blk
                for bz_c in range(oz + spacing, oz + d - 2, spacing):
                    for x in range(ox + 1, ox + w - 1):
                        self.grid.set(x, oy + h - 1, bz_c, bx_b, "frame_roof")

    def _compute_opening_masks(self, v: Dict[str, Any]) -> Tuple[Dict[str, Set[int]], Set[Tuple[int, int, int]]]:
        """Return (blocked_u_by_wall, opening_xyz) so intermediate pillars and timber bracing never clip openings."""
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        blocked_u: Dict[str, Set[int]] = {"north": set(), "south": set(), "west": set(), "east": set()}
        opening_xyz: Set[Tuple[int, int, int]] = set()
        for op in v.get("openings", []):
            kind = op["kind"]
            wall = op["wall"]
            if wall not in blocked_u:
                continue
            offset = int(op.get("offset", 0))
            y_off = int(op.get("y_offset", 2))
            ow = int(op.get("width", 1))
            oh = int(op.get("height", 2))
            if wall in ("north", "south"):
                center = ox + w // 2 + offset
                fixed_z = oz if wall == "north" else oz + d - 1
                out_dz = -1 if wall == "north" else 1
                lo_lim, hi_lim = ox + 2, ox + w - 3
            else:
                center = oz + d // 2 + offset
                fixed_x = ox if wall == "west" else ox + w - 1
                out_dx = -1 if wall == "west" else 1
                lo_lim, hi_lim = oz + 2, oz + d - 3

            def _mark_span(u0: int, u1: int, y0: int, y1: int, pad: int) -> None:
                for u in range(u0 - pad, u1 + pad + 1):
                    blocked_u[wall].add(u)
                    for yy in range(y0, y1 + 1):
                        for dp in (0, 1):
                            if wall in ("north", "south"):
                                opening_xyz.add((u, yy, fixed_z + dp * out_dz))
                            else:
                                opening_xyz.add((fixed_x + dp * out_dx, yy, u))

            if kind in ("door", "double_door"):
                dw = 2 if kind == "double_door" else 1
                su = center - (1 if dw == 2 else 0)
                _mark_span(su, su + dw - 1, oy + y_off, oy + y_off + 2, pad=1)
            elif kind == "window_row":
                step = max(3, int(op.get("spacing", 3)))
                for wc in range(lo_lim, hi_lim + 1, step):
                    su = wc - ow // 2
                    _mark_span(su, su + ow - 1, oy + y_off, oy + y_off + oh - 1, pad=0)
            else:
                su = center - ow // 2
                _mark_span(su, su + ow - 1, oy + y_off, oy + y_off + oh - 1, pad=0)
        return blocked_u, opening_xyz

    def _build_volume_frame(self, v: Dict[str, Any]) -> None:
        if not v.get("external_frame", True):
            return
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        min_oy = min((ov["origin"][1] for ov in self.volumes.values()), default=0)
        is_elevated = (oy > min_oy)
        spacing = max(3, int(v.get("bay_spacing", 4)))
        frame_blk = Block.parse(self.pal["frame"])
        if "log" in frame_blk.short_name:
            frame_blk = frame_blk.with_props(axis="y")
        beam_x = Block.parse(self.pal["beam"])
        beam_z = Block.parse(self.pal["beam"])
        if "log" in beam_x.short_name:
            beam_x = beam_x.with_props(axis="x")
            beam_z = beam_z.with_props(axis="z")
        found_blk = Block.parse(self.pal["foundation"][0])
        corbel_base = Block.parse(self.pal["corbel"])
        btn_blk = Block.parse(self.pal.get("button", "spruce_button"))
        add_btns = bool(v.get("beam_buttons", self.detail_profile.get("beam_buttons", False)))
        blocked_u, opening_xyz = self._compute_opening_masks(v)

        x_pillars = sorted(set([ox, ox + w - 1] + [ox + i for i in range(spacing, w - 2, spacing)]))
        z_pillars = sorted(set([oz, oz + d - 1] + [oz + i for i in range(spacing, d - 2, spacing)]))

        def _has_support_at(sx: int, sy: int, sz: int) -> bool:
            blk = self.grid.get(sx, sy, sz)
            return blk != AIR and self._is_solid_full_block(blk)

        for px in x_pillars:
            is_corner_x = px in (ox, ox + w - 1)
            for wall_name, side_z, out_z, facing, out_dir in [
                ("north", oz, oz - 1, "south", "north"),
                ("south", oz + d - 1, oz + d, "north", "south"),
            ]:
                if self._inside_other_volume(px, oy + 2, out_z, v["id"]):
                    continue
                # Never place an intermediate pillar directly in front of a window or door
                if (not is_corner_x) and (px in blocked_u[wall_name]):
                    continue
                target_z = out_z
                btn_z = out_z + (-1 if out_dir == "north" else 1)
                if is_elevated or v.get("jetty", False):
                    if _has_support_at(px, oy - 1, out_z):
                        target_z = out_z
                    elif is_elevated and _has_support_at(px, oy - 1, side_z):
                        # Lower-floor wall is 1 block away: support protruding pillar with inverted stair corbel
                        self.grid.set(px, oy - 1, out_z, corbel_base.with_props(facing=facing, half="top"), "frame_roof")
                        target_z = out_z
                    elif is_elevated:
                        # Lower-floor wall is >1 block away: do NOT push pillar out into void
                        if not is_corner_x:
                            continue
                        target_z = side_z
                        btn_z = out_z
                for y in range(oy, oy + h + 1):
                    blk = found_blk if (y == oy and v.get("foundation_height", 1) > 0) else frame_blk
                    self.grid.set(px, y, target_z, blk, "frame_roof")
                # Micro-detail: beam-end button on top joint of external pillars (disabled by default for medieval/fantasy)
                if add_btns and not self._inside_other_volume(px, oy + h, btn_z, v["id"]) and (px, oy + h, btn_z) not in opening_xyz:
                    self.grid.set(px, oy + h, btn_z, btn_blk.with_props(face="wall", facing=out_dir), "accent")

        for pz in z_pillars:
            is_corner_z = pz in (oz, oz + d - 1)
            for wall_name, side_x, out_x, facing, out_dir in [
                ("west", ox, ox - 1, "east", "west"),
                ("east", ox + w - 1, ox + w, "west", "east"),
            ]:
                if self._inside_other_volume(out_x, oy + 2, pz, v["id"]):
                    continue
                if (not is_corner_z) and (pz in blocked_u[wall_name]):
                    continue
                target_x = out_x
                btn_x = out_x + (-1 if out_dir == "west" else 1)
                if is_elevated or v.get("jetty", False):
                    if _has_support_at(out_x, oy - 1, pz):
                        target_x = out_x
                    elif is_elevated and _has_support_at(side_x, oy - 1, pz):
                        self.grid.set(out_x, oy - 1, pz, corbel_base.with_props(facing=facing, half="top"), "frame_roof")
                        target_x = out_x
                    elif is_elevated:
                        if not is_corner_z:
                            continue
                        target_x = side_x
                        btn_x = out_x
                for y in range(oy, oy + h + 1):
                    blk = found_blk if (y == oy and v.get("foundation_height", 1) > 0) else frame_blk
                    self.grid.set(target_x, y, pz, blk, "frame_roof")
                if add_btns and not self._inside_other_volume(btn_x, oy + h, pz, v["id"]) and (btn_x, oy + h, pz) not in opening_xyz:
                    self.grid.set(btn_x, oy + h, pz, btn_blk.with_props(face="wall", facing=out_dir), "accent")

        for x in range(ox, ox + w):
            if not self._inside_other_volume(x, oy + h, oz - 1, v["id"]):
                self.grid.set(x, oy + h, oz, beam_x, "frame_roof")
            if not self._inside_other_volume(x, oy + h, oz + d, v["id"]):
                self.grid.set(x, oy + h, oz + d - 1, beam_x, "frame_roof")
        for z in range(oz, oz + d):
            if not self._inside_other_volume(ox - 1, oy + h, z, v["id"]):
                self.grid.set(ox, oy + h, z, beam_z, "frame_roof")
            if not self._inside_other_volume(ox + w, oy + h, z, v["id"]):
                self.grid.set(ox + w - 1, oy + h, z, beam_z, "frame_roof")

        # Pro-builder timber knee-braces under beams & jetties (never blocking windows or doors)
        if v.get("timber_bracing", False):
            brace_st = Block.parse(self.pal.get("roof_trim", "spruce_stairs"))
            for px in x_pillars:
                for wall_name, side_z, out_z in [("north", oz, oz - 1), ("south", oz + d - 1, oz + d)]:
                    if self._inside_other_volume(px, oy + h - 1, out_z, v["id"]):
                        continue
                    if not self.grid.has(px, oy + h - 1, out_z):
                        continue
                    for dx, f_dir in [(-1, "east"), (1, "west")]:
                        bx = px + dx
                        if ox < bx < ox + w - 1 and bx not in blocked_u[wall_name] and (bx, oy + h - 1, out_z) not in opening_xyz and not self.grid.has(bx, oy + h - 1, out_z):
                            self.grid.set(bx, oy + h - 1, out_z, brace_st.with_props(facing=f_dir, half="top"), "frame_roof")
            for pz in z_pillars:
                for wall_name, side_x, out_x in [("west", ox, ox - 1), ("east", ox + w - 1, ox + w)]:
                    if self._inside_other_volume(out_x, oy + h - 1, pz, v["id"]):
                        continue
                    if not self.grid.has(out_x, oy + h - 1, pz):
                        continue
                    for dz, f_dir in [(-1, "south"), (1, "north")]:
                        bz = pz + dz
                        if oz < bz < oz + d - 1 and bz not in blocked_u[wall_name] and (out_x, oy + h - 1, bz) not in opening_xyz and not self.grid.has(out_x, oy + h - 1, bz):
                            self.grid.set(out_x, oy + h - 1, bz, brace_st.with_props(facing=f_dir, half="top"), "frame_roof")

    def _near_door_below(self, v: Dict[str, Any], wall: str, u: int, y_abs: int) -> bool:
        """Return True if a door sits directly below or horizontally adjacent below (u, y_abs) on the same wall."""
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        min_oy = min((ov["origin"][1] for ov in self.volumes.values()), default=0)
        fixed_z = oz if wall == "north" else oz + d - 1
        fixed_x = ox if wall == "west" else ox + w - 1
        for du in (-1, 0, 1):
            for yy in range(max(min_oy, oy - 6), y_abs):
                px, pz = (u + du, fixed_z) if wall in ("north", "south") else (fixed_x, u + du)
                if "door" in self.grid.get(px, yy, pz).short_name:
                    return True
        for op in v.get("openings", []):
            if op.get("wall") != wall or op.get("kind") not in ("door", "double_door"):
                continue
            center = (ox + w // 2 if wall in ("north", "south") else oz + d // 2) + int(op.get("offset", 0))
            dw = 2 if op["kind"] == "double_door" else 1
            su = center - (1 if dw == 2 else 0)
            op_y = oy + int(op.get("y_offset", 1))
            if op_y < y_abs and (su - 1) <= u <= (su + dw):
                return True
        return False

    def _build_openings(self, v: Dict[str, Any]) -> None:
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        glass_blk = Block.parse(self.pal["glass"])
        sill_blk = Block.parse(self.pal["sill"]).with_props(type="top")
        shutter_blk = Block.parse(self.pal["shutter"])
        door_blk = Block.parse(self.pal["door"])
        corbel_blk = Block.parse(self.pal["corbel"])

        for op in v.get("openings", []):
            kind = op["kind"]
            wall = op["wall"]
            offset = int(op.get("offset", 0))
            y_off = int(op.get("y_offset", 2))
            ow = int(op.get("width", 1))
            oh = int(op.get("height", 2))
            flowerbox = bool(op.get("flowerbox", False))
            shutters = bool(op.get("shutters", self.detail_profile.get("shutters", True)))

            if wall in ("north", "south"):
                center = ox + w // 2 + offset
                fixed_z = oz if wall == "north" else oz + d - 1
                out_dz = -1 if wall == "north" else 1
                out_dir, in_dir = wall, ("south" if wall == "north" else "north")
            else:
                center = oz + d // 2 + offset
                fixed_x = ox if wall == "west" else ox + w - 1
                out_dx = -1 if wall == "west" else 1
                out_dir, in_dir = wall, ("east" if wall == "west" else "west")

            def coord(u: int, y: int, depth: int = 0) -> Tuple[int, int, int]:
                if wall in ("north", "south"):
                    return (u, y, fixed_z + depth * out_dz)
                return (fixed_x + depth * out_dx, y, u)

            if kind in ("door", "double_door"):
                dw = 2 if kind == "double_door" else 1
                start_u = center - (1 if dw == 2 else 0)
                has_wall_canopy = any(
                    d.get("kind") in ("porch", "awning")
                    and d.get("volume_id") == v["id"]
                    and d.get("wall") == wall
                    for d in self.bp.get("details", [])
                )
                is_classic = self._is_classic_style()
                for i in range(dw):
                    u = start_u + i
                    hinge = "left" if i == 0 else "right"
                    for dy in (0, 1):
                        px, py, pz = coord(u, oy + y_off + dy, 0)
                        self.grid.set(px, py, pz, door_blk.with_props(facing=in_dir, half="lower" if dy == 0 else "upper", hinge=hinge, open="false"), "accent")
                        self.grid.set(*coord(u, oy + y_off + dy, 1), AIR)
                        ixp, iyp, izp = coord(u, oy + y_off + dy, -1)
                        self.grid.set(ixp, iyp, izp, AIR)
                        self.protected_walkways.add((ixp, oy + 1, izp))
                for i in range(dw):
                    self.grid.set(*coord(start_u + i, oy + y_off + 2, 1), corbel_blk.with_props(facing=in_dir, half="top"), "frame_roof")
                # Clean entrance canopy & flanking lanterns (classic/medieval/fantasy styles only)
                if is_classic and not has_wall_canopy:
                    canopy_slab = Block.parse(self.pal.get("sill", "spruce_slab")).with_props(type="top")
                    canopy_trap = shutter_blk.with_props(facing=out_dir, half="top", open="false")
                    for side_u in (start_u - 1, start_u + dw):
                        sx_c, sy_c, sz_c = coord(side_u, oy + y_off + 2, 1)
                        if not self.grid.has(sx_c, sy_c, sz_c) and not self._inside_other_volume(sx_c, sy_c, sz_c, v["id"]):
                            self.grid.set(sx_c, sy_c, sz_c, canopy_slab, "frame_roof")
                    for i in range(dw):
                        tx_c, ty_c, tz_c = coord(start_u + i, oy + y_off + 2, 2)
                        if not self.grid.has(tx_c, ty_c, tz_c) and not self._inside_other_volume(tx_c, ty_c, tz_c, v["id"]):
                            self.grid.set(tx_c, ty_c, tz_c, canopy_trap, "accent")
                if is_classic:
                    fence_blk = Block.parse(self.pal.get("fence", "spruce_fence"))
                    lantern_hang = Block.parse(self.pal.get("light", "lantern")).with_props(hanging="true")
                    u_lo = ox if wall in ("north", "south") else oz
                    u_hi = (ox + w - 1) if wall in ("north", "south") else (oz + d - 1)
                    for side_u in (start_u - 1, start_u + dw):
                        if not (u_lo <= side_u <= u_hi):
                            continue
                        # Hang bracket lantern cleanly on side jamb (depth=1) or off an exterior pillar (depth=2)
                        for b_depth in (1, 2):
                            bx_f, by_f, bz_f = coord(side_u, oy + y_off + 2, b_depth)
                            lx_f, ly_f, lz_f = coord(side_u, oy + y_off + 1, b_depth)
                            attach_blk = self.grid.get(*coord(side_u, oy + y_off + 2, b_depth - 1))
                            can_attach = attach_blk != AIR and "door" not in attach_blk.short_name and "glass" not in attach_blk.short_name
                            if b_depth == 2 and not can_attach:
                                continue
                            if (
                                can_attach
                                and (not self.grid.has(bx_f, by_f, bz_f) or (b_depth == 1 and self.grid.get(bx_f, by_f, bz_f).short_name.endswith("_slab")))
                                and not self.grid.has(lx_f, ly_f, lz_f)
                                and not self._inside_other_volume(bx_f, by_f, bz_f, v["id"])
                                and not self._inside_other_volume(lx_f, ly_f, lz_f, v["id"])
                                and not (b_depth == 1 and has_wall_canopy)
                            ):
                                self.grid.set(bx_f, by_f, bz_f, fence_blk, "frame_roof")
                                self.grid.set(lx_f, ly_f, lz_f, lantern_hang, "accent")
                                break

            elif kind == "archway":
                start_u = center - ow // 2
                for i in range(ow):
                    for dy in range(oh):
                        for dp in (-1, 0, 1):
                            px, py, pz = coord(start_u + i, oy + y_off + dy, dp)
                            self.grid.set(px, py, pz, AIR)
                            if dy == 0:
                                self.protected_walkways.add((px, oy + 1, pz))

            elif kind == "arched_window":
                start_u = center - ow // 2
                # v18: Skip window if its exterior face collides with an adjacent volume/tower!
                if any(self._inside_other_volume(*coord(start_u + i, oy + y_off, 1), v["id"]) or self._inside_other_volume(*coord(start_u + i, oy + y_off, 0), v["id"]) for i in range(ow)):
                    continue
                can_flowerbox = (
                    flowerbox
                    and y_off >= 2
                    and not any(self._near_door_below(v, wall, start_u + i, oy + y_off) for i in range(ow))
                )
                left_f = "west" if wall in ("north", "south") else "north"
                right_f = "east" if wall in ("north", "south") else "south"
                box_soil = Block.parse("moss_block" if ow >= 2 else "grass_block")
                flowers_placed = 0
                for i in range(ow):
                    u = start_u + i
                    for dy in range(oh):
                        self.grid.set(*coord(u, oy + y_off + dy, 0), glass_blk, "accent")
                    sx, sy, sz = coord(u, oy + y_off - 1, 1)
                    if can_flowerbox and not self.grid.has(sx, sy, sz):
                        self.grid.set(sx, sy, sz, box_soil, "accent")
                        if flowers_placed < 2 and (ow <= 2 or i in (0, ow - 1)) and not self.grid.has(sx, sy + 1, sz):
                            self.grid.set(sx, sy + 1, sz, Block.parse("poppy" if i % 2 == 0 else "cornflower"), "accent")
                            flowers_placed += 1
                    elif not self.grid.has(sx, sy, sz):
                        self.grid.set(sx, sy, sz, sill_blk, "frame_roof")
                if can_flowerbox:
                    for side_u, f_side in ((start_u - 1, right_f), (start_u + ow, left_f)):
                        tx, ty, tz = coord(side_u, oy + y_off - 1, 1)
                        if not self.grid.has(tx, ty, tz) and not self._inside_other_volume(tx, ty, tz, v["id"]):
                            self.grid.set(tx, ty, tz, shutter_blk.with_props(facing=f_side, half="bottom", open="true"), "accent")
                # Sculpted arch header
                self.grid.set(*coord(start_u, oy + y_off + oh, 1), corbel_blk.with_props(facing=right_f, half="top"), "frame_roof")
                self.grid.set(*coord(start_u + ow - 1, oy + y_off + oh, 1), corbel_blk.with_props(facing=left_f, half="top"), "frame_roof")
                for i in range(1, ow - 1):
                    self.grid.set(*coord(start_u + i, oy + y_off + oh, 1), sill_blk.with_props(type="top"), "frame_roof")
                if shutters:
                    fence = Block.parse(self.pal.get("fence", "spruce_fence"))
                    for side_u in (start_u - 1, start_u + ow):
                        for dy in range(oh):
                            shx, shy, shz = coord(side_u, oy + y_off + dy, 1)
                            if not self.grid.has(shx, shy, shz) and not self._inside_other_volume(shx, shy, shz, v["id"]):
                                self.grid.set(shx, shy, shz, shutter_blk.with_props(facing=out_dir, half="bottom", open="true") if dy % 2 == 0 else fence, "accent")

            elif kind in ("window", "window_row"):
                if kind == "window_row":
                    step = max(3, int(op.get("spacing", 3)))
                    min_u = (ox if wall in ("north", "south") else oz) + 2
                    max_u = (ox + w if wall in ("north", "south") else oz + d) - 3
                    win_centers = [c for c in range(min_u, max_u + 1, step)
                                   if "door" not in self.grid.get(*coord(c, oy + 1, 0)).short_name]
                else:
                    win_centers = [center]

                wall_lo = (ox if wall in ("north", "south") else oz) + 1
                wall_hi = (ox + w if wall in ("north", "south") else oz + d) - 2
                left_f = "west" if wall in ("north", "south") else "north"
                right_f = "east" if wall in ("north", "south") else "south"
                for wc in win_centers:
                    start_u = wc - ow // 2
                    # v18: Prevent windows from clipping corners, merging into adjacent windows, or punching into adjacent towers!
                    if start_u < wall_lo or (start_u + ow - 1) > wall_hi:
                        continue
                    if any(
                        self._inside_other_volume(*coord(start_u + i, oy + y_off, 1), v["id"])
                        or self._inside_other_volume(*coord(start_u + i, oy + y_off, 0), v["id"])
                        or "glass" in self.grid.get(*coord(start_u + i, oy + y_off, 0)).short_name
                        for i in range(ow)
                    ):
                        continue
                    # Also ensure at least 1 solid pillar block between adjacent windows so shutters never collide
                    if "glass" in self.grid.get(*coord(start_u - 1, oy + y_off, 0)).short_name or "glass" in self.grid.get(*coord(start_u + ow, oy + y_off, 0)).short_name:
                        continue
                    can_flowerbox = (
                        flowerbox
                        and y_off >= 2
                        and not any(self._near_door_below(v, wall, start_u + i, oy + y_off) for i in range(ow))
                    )
                    flowers_placed = 0
                    for i in range(ow):
                        u = start_u + i
                        for dy in range(oh):
                            self.grid.set(*coord(u, oy + y_off + dy, 0), glass_blk, "accent")
                        sx, sy, sz = coord(u, oy + y_off - 1, 1)
                        if can_flowerbox and not self.grid.has(sx, sy, sz):
                            self.grid.set(sx, sy, sz, Block.parse("moss_block" if ow >= 2 else "grass_block"), "accent")
                            if flowers_placed < 2 and not self.grid.has(sx, sy + 1, sz):
                                self.grid.set(sx, sy + 1, sz, Block.parse("poppy" if u % 2 == 0 else "dandelion"), "accent")
                                flowers_placed += 1
                        elif not self.grid.has(sx, sy, sz):
                            self.grid.set(sx, sy, sz, sill_blk, "frame_roof")
                        hx, hy, hz = coord(u, oy + y_off + oh, 1)
                        if not self.grid.has(hx, hy, hz):
                            if self._is_classic_style():
                                self.grid.set(hx, hy, hz, corbel_blk.with_props(facing=in_dir, half="top"), "frame_roof")
                            else:
                                self.grid.set(hx, hy, hz, sill_blk.with_props(type="bottom"), "frame_roof")
                    if can_flowerbox:
                        for side_u, f_side in ((start_u - 1, right_f), (start_u + ow, left_f)):
                            tx, ty, tz = coord(side_u, oy + y_off - 1, 1)
                            if not self.grid.has(tx, ty, tz) and not self._inside_other_volume(tx, ty, tz, v["id"]):
                                self.grid.set(tx, ty, tz, shutter_blk.with_props(facing=f_side, half="bottom", open="true"), "accent")
                    if shutters:
                        for side_u in (start_u - 1, start_u + ow):
                            for dy in range(oh):
                                shx, shy, shz = coord(side_u, oy + y_off + dy, 1)
                                if not self.grid.has(shx, shy, shz) and not self._inside_other_volume(shx, shy, shz, v["id"]):
                                    self.grid.set(shx, shy, shz, shutter_blk.with_props(facing=out_dir, half="bottom", open="true"), "accent")

    def _build_roof(self, v: Dict[str, Any]) -> None:
        roof = v.get("roof")
        if not roof or roof.get("type", "none") == "none":
            return
        compiler_ref = self
        orig_grid = self.grid
        vid = v["id"]

        class _RoofGridGuard:
            def set(self, x: int, y: int, z: int, block: Block, role: str = "frame_roof") -> None:
                if compiler_ref._inside_other_volume_interior(x, y, z, vid):
                    return
                orig_grid.set(x, y, z, block, role)
                compiler_ref._roof_placed_cells.append((x, y, z, vid))

            def get(self, x: int, y: int, z: int) -> Block:
                return orig_grid.get(x, y, z)

            def has(self, x: int, y: int, z: int) -> bool:
                return orig_grid.has(x, y, z)

            def __getattr__(self, name: str) -> Any:
                return getattr(orig_grid, name)

        self.grid = _RoofGridGuard()  # type: ignore[assignment]
        try:
            self._build_roof_impl(v)
        finally:
            self.grid = orig_grid

    def _build_roof_impl(self, v: Dict[str, Any]) -> None:
        roof = v.get("roof")
        if not roof or roof.get("type", "none") == "none":
            return
        rtype = roof["type"]
        axis = roof.get("axis", "x")
        overhang = int(roof.get("overhang", 1))
        use_trim = bool(roof.get("trim", True))
        ridge_detail = roof.get("ridge_detail", "alternating")
        ridge_style = str(roof.get("ridge_style", "")).lower().strip()
        soffit_style = str(roof.get("soffit_style", "stairs")).lower().strip()
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        base_y = oy + h
        field_stair = Block.parse(self.pal["roof_field"])
        field_slab = Block.parse(self.pal["roof_slab"])
        field_blk = Block.parse(self.pal["roof_block"])
        alt_st_sn, alt_sl_sn, alt_blk_sn, moss_st_sn, moss_blk_sn = _roof_texture_pair(
            self.pal["roof_field"], self.pal["roof_block"], self.pal
        )
        roof_alt_st = Block.parse(alt_st_sn)
        roof_alt_sl = Block.parse(alt_sl_sn)
        roof_alt_blk = Block.parse(alt_blk_sn)
        moss_st = Block.parse(moss_st_sn)
        moss_blk = Block.parse(moss_blk_sn)
        shutter_blk = Block.parse(self.pal.get("shutter", "spruce_trapdoor"))
        wall_trim_b = Block.parse(self.pal.get("wall_trim", "deepslate_brick_wall"))
        fence_b = Block.parse(self.pal.get("fence", "spruce_fence"))
        trim_stair = Block.parse(self.pal["roof_trim"]) if use_trim else field_stair
        trim_slab = Block.parse(self.pal["roof_trim_slab"]) if use_trim else field_slab
        wall_grad = self.pal["upper_wall_gradient"] if v.get("use_upper_wall") else self.pal["wall_gradient"]
        is_modern = str(self.bp.get("style", "")).lower().strip() in ("cyberpunk", "scifi", "sci-fi", "modern", "brutalist", "minimalist", "expressionist")

        def _gate_blk() -> Block:
            ref = f"{self.pal.get('fence', '')} {self.pal.get('shutter', '')} {self.pal.get('frame', '')}".lower()
            for wood in ("dark_oak", "pale_oak", "spruce", "cherry", "mangrove", "crimson", "warped", "acacia", "bamboo", "birch", "oak"):
                if wood in ref:
                    return Block.parse(f"{wood}_fence_gate")
            return Block.parse("spruce_fence_gate")

        gate_b = _gate_blk()

        def pick_cluster_st(x: int, y: int, z: int, is_edge: bool) -> Block:
            if is_edge:
                return trim_stair
            if not is_modern and fbm_3d(x, y, z, seed=self.seed + 193, octaves=2, base_scale=3.8) > 0.78:
                return moss_st
            if fbm_3d(x, y, z, seed=self.seed + 53, octaves=3, base_scale=4.2) > 0.62:
                return roof_alt_st
            return field_stair

        def pick_cluster_sl(x: int, y: int, z: int, is_edge: bool) -> Block:
            if is_edge:
                return trim_slab
            if fbm_3d(x, y, z, seed=self.seed + 53, octaves=3, base_scale=4.2) > 0.62:
                return roof_alt_sl
            return field_slab

        def pick_cluster_blk(x: int, y: int, z: int, allow_moss: bool = True) -> Block:
            if allow_moss and not is_modern and fbm_3d(x, y, z, seed=self.seed + 193, octaves=2, base_scale=3.8) > 0.78:
                return moss_blk
            if fbm_3d(x, y, z, seed=self.seed + 53, octaves=3, base_scale=4.2) > 0.62:
                return roof_alt_blk
            return field_blk

        def apply_soffit(sx: int, sy: int, sz: int, in_dir: str, out_dir: str) -> None:
            if overhang < 1 or self.grid.has(sx, sy, sz) or self._inside_other_volume(sx, sy, sz, v["id"]):
                return
            if soffit_style == "fence_gates":
                self.grid.set(sx, sy, sz, gate_b.with_props(facing=out_dir, open="true"), "frame_roof")
            elif soffit_style == "trapdoors":
                self.grid.set(sx, sy, sz, shutter_blk.with_props(facing=out_dir, half="top", open="false"), "frame_roof")
            else:
                self.grid.set(sx, sy, sz, trim_stair.with_props(facing=in_dir, half="top"), "frame_roof")

        def apply_ridge_ends(r_axis: str, r_fixed: int, r_lo: int, r_hi: int, r_y: int) -> int:
            peak = r_y + 1
            eff = ridge_style or ("simple" if ridge_detail != "spiked" else "gothic_hook")
            if eff == "none":
                return peak
            if eff == "shelf_cap":
                if r_axis == "x":
                    for end_x, out_d, in_d in ((r_lo - 1, "west", "east"), (r_hi + 1, "east", "west")):
                        if not self._inside_other_volume(end_x, r_y, r_fixed, v["id"]):
                            self.grid.set(end_x, r_y, r_fixed, trim_stair.with_props(facing=in_d, half="top"), "frame_roof")
                            self.grid.set(end_x, r_y + 1, r_fixed, trim_slab.with_props(type="bottom"), "frame_roof")
                        for ez_off in (-1, 1):
                            if not self._inside_other_volume(r_lo if out_d == "west" else r_hi, r_y, r_fixed + ez_off, v["id"]):
                                self.grid.set(r_lo if out_d == "west" else r_hi, r_y + 1, r_fixed + ez_off, trim_slab.with_props(type="bottom"), "frame_roof")
                else:
                    for end_z, out_d, in_d in ((r_lo - 1, "north", "south"), (r_hi + 1, "south", "north")):
                        if not self._inside_other_volume(r_fixed, r_y, end_z, v["id"]):
                            self.grid.set(r_fixed, r_y, end_z, trim_stair.with_props(facing=in_d, half="top"), "frame_roof")
                            self.grid.set(r_fixed, r_y + 1, end_z, trim_slab.with_props(type="bottom"), "frame_roof")
                        for ex_off in (-1, 1):
                            if not self._inside_other_volume(r_fixed + ex_off, r_y, r_lo if out_d == "north" else r_hi, v["id"]):
                                self.grid.set(r_fixed + ex_off, r_y + 1, r_lo if out_d == "north" else r_hi, trim_slab.with_props(type="bottom"), "frame_roof")
                peak = max(peak, r_y + 2)
            elif eff == "gothic_hook":
                if r_axis == "x":
                    for end_x, tip_x, in_d in ((r_lo, r_lo - 1, "east"), (r_hi, r_hi + 1, "west")):
                        if not self._inside_other_volume(end_x, r_y + 1, r_fixed, v["id"]):
                            self.grid.set(end_x, r_y + 1, r_fixed, wall_trim_b, "frame_roof")
                            self.grid.set(end_x, r_y + 2, r_fixed, trim_stair.with_props(facing=in_d, half="bottom"), "frame_roof")
                        if not self._inside_other_volume(tip_x, r_y + 2, r_fixed, v["id"]):
                            self.grid.set(tip_x, r_y + 2, r_fixed, trim_stair.with_props(facing=in_d, half="top"), "frame_roof")
                            if not self.grid.has(tip_x, r_y + 1, r_fixed):
                                self.grid.set(tip_x, r_y + 1, r_fixed, Block.parse("chain"), "accent")
                            if not self.grid.has(tip_x, r_y, r_fixed):
                                self.grid.set(tip_x, r_y, r_fixed, Block.parse("lantern").with_props(hanging="true"), "accent")
                else:
                    for end_z, tip_z, in_d in ((r_lo, r_lo - 1, "south"), (r_hi, r_hi + 1, "north")):
                        if not self._inside_other_volume(r_fixed, r_y + 1, end_z, v["id"]):
                            self.grid.set(r_fixed, r_y + 1, end_z, wall_trim_b, "frame_roof")
                            self.grid.set(r_fixed, r_y + 2, end_z, trim_stair.with_props(facing=in_d, half="bottom"), "frame_roof")
                        if not self._inside_other_volume(r_fixed, r_y + 2, tip_z, v["id"]):
                            self.grid.set(r_fixed, r_y + 2, tip_z, trim_stair.with_props(facing=in_d, half="top"), "frame_roof")
                            if not self.grid.has(r_fixed, r_y + 1, tip_z):
                                self.grid.set(r_fixed, r_y + 1, tip_z, Block.parse("chain"), "accent")
                            if not self.grid.has(r_fixed, r_y, tip_z):
                                self.grid.set(r_fixed, r_y, tip_z, Block.parse("lantern").with_props(hanging="true"), "accent")
                peak = max(peak, r_y + 3)
            return peak

        x0, x1 = ox - overhang, ox + w - 1 + overhang
        z0, z1 = oz - overhang, oz + d - 1 + overhang

        if rtype in ("wave_roof", "parabolic_shell"):
            # v20 Expressionist / Cyberpunk sweeping curved wave or parabolic cantilevered shell (zero slits!)
            amp = float(roof.get("amplitude", 2.8))
            cx_w = (x0 + x1) / 2.0
            cz_w = (z0 + z1) / 2.0
            rx_w = max(1.0, (x1 - x0) / 2.0)
            rz_w = max(1.0, (z1 - z0) / 2.0)
            max_wy = base_y + int(math.ceil(amp)) + 3
            self.roof_peaks[v["id"]] = max_wy
            trim_blk = Block.parse(self.pal.get("frame", "polished_blackstone_bricks"))
            height_map: Dict[Tuple[int, int], int] = {}
            for x in range(x0, x1 + 1):
                for z in range(z0, z1 + 1):
                    ux = (x - cx_w) / rx_w  # -1..1
                    uz = (z - cz_w) / rz_w  # -1..1
                    if axis == "x":
                        # Sweeping S-wave along X + parabolic arch across Z
                        wave = math.sin(ux * math.pi * 0.85) * (amp * 0.65) + (1.0 - uz * uz) * (amp * 0.85)
                    else:
                        wave = math.sin(uz * math.pi * 0.85) * (amp * 0.65) + (1.0 - ux * ux) * (amp * 0.85)
                    wy = base_y + max(0, int(round(wave + amp * 0.45)))
                    height_map[(x, z)] = wy
            for (x, z), wy in height_map.items():
                is_border = (x in (x0, x1) or z in (z0, z1))
                shell_b = trim_blk if is_border else field_blk
                self.grid.set(x, wy, z, shell_b, "frame_roof")
                self.grid.set(x, wy + 1, z, (trim_slab if is_border else field_slab).with_props(type="bottom"), "frame_roof")
                # Continuous vertical stitching to lower neighbors so zero horizontal slits ever appear
                min_nb = wy
                for nx, nz in ((x - 1, z), (x + 1, z), (x, z - 1), (x, z + 1)):
                    if (nx, nz) in height_map:
                        min_nb = min(min_nb, height_map[(nx, nz)])
                for fy in range(min_nb, wy):
                    self.grid.set(x, fy, z, shell_b, "frame_roof")
                # Close perimeter spandrel walls between volume top (base_y) and wave shell
                if (x in (ox, ox + w - 1) and oz <= z <= oz + d - 1) or (z in (oz, oz + d - 1) and ox <= x <= ox + w - 1):
                    for gy in range(base_y, wy):
                        if not self.grid.has(x, gy, z):
                            self.grid.set(x, gy, z, self._pick_gradient(wall_grad, x, gy, z, base_y, max_wy), "wall")

        elif rtype in ("elven", "magical", "curved_ridge"):
            # v20: On octagonal/circular towers, build a clean tapered concave/pointed octagonal spire (zero disconnected horns!)
            if v.get("shape", "box") in ("octagonal", "circular"):
                cx_t = ox + (w - 1) / 2.0
                cz_t = oz + (d - 1) / 2.0
                max_r = max(w, d) / 2.0 + overhang
                spire_h = max(6, int(round(max_r * (2.2 if rtype == "magical" else 1.8))))
                self.roof_peaks[v["id"]] = base_y + spire_h + 2
                wall_trim_b = Block.parse(self.pal.get("wall_trim", "deepslate_brick_wall"))
                prev_r = max_r
                for dy in range(spire_h + 1):
                    t = dy / max(1, spire_h)
                    # Concave witch/magical flare vs pointed elven arch
                    rad = max_r * ((1.0 - t) ** (1.45 if rtype == "magical" else 1.15))
                    y_cur = base_y + dy
                    for x in range(x0, x1 + 1):
                        for z in range(z0, z1 + 1):
                            dist = math.hypot(x - cx_t, z - cz_t)
                            if dist <= max(0.75, rad) and (dist >= max(0.0, rad - 1.35) or dy == spire_h):
                                is_rim = (dy == 0 or dist >= rad - 0.6)
                                self.grid.set(x, y_cur, z, field_blk if (dy < spire_h and not is_rim) else (trim_slab.with_props(type="bottom") if dy == 0 and dist > max_r - 0.8 else field_blk), "frame_roof")
                    prev_r = rad
                # Crisp central finial spire
                icx, icz = int(round(cx_t)), int(round(cz_t))
                self.grid.set(icx, base_y + spire_h + 1, icz, wall_trim_b, "frame_roof")
                self.grid.set(icx, base_y + spire_h + 2, icz, Block.parse(self.pal.get("fence", "iron_bars")), "frame_roof")
                return

            # v19/v20 Fantasy Roof Profiles (Elven / Magical / Saddle Curved-Ridge with sag-step vertical stitching)
            span_len = (z1 - z0 + 1) if axis == "x" else (x1 - x0 + 1)
            half_span = max(2, span_len // 2)
            ridge_len = (x1 - x0 + 1) if axis == "x" else (z1 - z0 + 1)
            self.roof_peaks[v["id"]] = base_y + half_span + 4

            def _profile_y(step: int) -> int:
                t = step / max(1, half_span)
                if rtype == "elven":
                    # Tall pointed Gothic/Elven arch: steep lower rise, graceful apex
                    return base_y + int(round(step * 1.45 + (0.6 if step >= 2 else 0)))
                if rtype == "magical":
                    # Concave witch/fantasy curve: flared eaves sweeping into steep peak
                    return base_y + int(round((t ** 1.45) * (half_span * 1.55)))
                # curved_ridge: classic gable base; saddle sag is applied along ridge axis
                return base_y + step

            def _ridge_sag(idx: int) -> int:
                if rtype != "curved_ridge" or ridge_len < 5:
                    return 0
                u = (idx / max(1, ridge_len - 1)) * 2.0 - 1.0  # -1 at ends, 0 at center
                return int(round((u * u) * 2.2))  # +2 upturned horns at gable ends, 0 in middle

            if axis == "x":
                for step in range(half_span + 1):
                    y_base_step = _profile_y(step)
                    y_prev = _profile_y(step - 1) if step > 0 else base_y - 1
                    za, zb = z0 + step, z1 - step
                    for xi, x in enumerate(range(x0, x1 + 1)):
                        is_edge = (x == x0 or x == x1)
                        sag = _ridge_sag(xi)
                        y_cur = y_base_step + sag
                        # v20: check adjacent sag to seal any 1-block horizontal slit along curved_ridge!
                        adj_min_sag = sag
                        if xi > 0:
                            adj_min_sag = min(adj_min_sag, _ridge_sag(xi - 1))
                        if xi < ridge_len - 1:
                            adj_min_sag = min(adj_min_sag, _ridge_sag(xi + 1))
                        st = trim_stair if is_edge else field_stair
                        sl = trim_slab if is_edge else field_slab
                        blk_f = field_blk
                        if za == zb:
                            self.grid.set(x, y_cur, za, blk_f, "frame_roof")
                            self.grid.set(x, y_cur + 1, za, sl.with_props(type="bottom"), "frame_roof")
                            for fy in range(y_base_step + adj_min_sag, y_cur):
                                self.grid.set(x, fy, za, blk_f, "frame_roof")
                            if is_edge and rtype in ("magical", "curved_ridge"):
                                self.grid.set(x, y_cur + 2, za, Block.parse(self.pal.get("wall_trim", "deepslate_brick_wall")), "frame_roof")
                        else:
                            self.grid.set(x, y_cur, za, st.with_props(facing="south", half="bottom"), "frame_roof")
                            self.grid.set(x, y_cur, zb, st.with_props(facing="north", half="bottom"), "frame_roof")
                            # Fill vertical gaps on steep elven/magical rises AND curved_ridge sag transitions
                            fill_lo = min(y_prev + sag + 1, y_base_step + adj_min_sag)
                            for fy in range(fill_lo, y_cur):
                                self.grid.set(x, fy, za, blk_f, "frame_roof")
                                self.grid.set(x, fy, zb, blk_f, "frame_roof")
                            if step == 0:
                                apply_soffit(x, y_cur - 1, za, "south", "north")
                                apply_soffit(x, y_cur - 1, zb, "north", "south")
                                if overhang >= 1 and not is_edge:
                                    if not self.grid.has(x, y_cur - 1, oz - 1) and oz - 1 >= z0:
                                        self.grid.set(x, y_cur - 1, oz - 1, trim_stair.with_props(facing="south", half="top"), "frame_roof")
                                    if not self.grid.has(x, y_cur - 1, oz + d) and oz + d <= z1:
                                        self.grid.set(x, y_cur - 1, oz + d, trim_stair.with_props(facing="north", half="top"), "frame_roof")
                                    if overhang >= 2 and (x - x0) % 2 == 0:
                                        if not self.grid.has(x, y_cur - 1, oz - 2) and oz - 2 >= z0:
                                            self.grid.set(x, y_cur - 1, oz - 2, trim_slab.with_props(type="top"), "frame_roof")
                                        if not self.grid.has(x, y_cur - 1, oz + d + 1) and oz + d + 1 <= z1:
                                            self.grid.set(x, y_cur - 1, oz + d + 1, trim_slab.with_props(type="top"), "frame_roof")
                            elif is_edge:
                                self.grid.set(x, y_cur - 1, za, st.with_props(facing="north", half="top"), "frame_roof")
                                self.grid.set(x, y_cur - 1, zb, st.with_props(facing="south", half="top"), "frame_roof")
                                if not self.grid.has(x, y_cur - 2, za):
                                    self.grid.set(x, y_cur - 2, za, trim_slab.with_props(type="top"), "frame_roof")
                                if not self.grid.has(x, y_cur - 2, zb):
                                    self.grid.set(x, y_cur - 2, zb, trim_slab.with_props(type="top"), "frame_roof")
                    for gx in (ox, ox + w - 1):
                        g_sag = _ridge_sag(0 if gx == ox else ridge_len - 1)
                        out_x = gx - 1 if gx == ox else gx + 1
                        in_fx = "east" if gx == ox else "west"
                        for gz in range(max(oz, za + 1), min(oz + d - 1, zb - 1) + 1):
                            for gy in range(base_y, y_base_step + g_sag):
                                if not self.grid.has(gx, gy, gz):
                                    self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, base_y + half_span + 3), "wall")
                        # Clean bargeboard bracket at base of gable rake
                        if step == 0 and overhang >= 1 and not self._inside_other_volume(out_x, base_y - 1, oz, v["id"]):
                            if not self.grid.has(out_x, base_y - 1, oz):
                                self.grid.set(out_x, base_y - 1, oz, trim_stair.with_props(facing=in_fx, half="top"), "frame_roof")
                            if not self.grid.has(out_x, base_y - 1, oz + d - 1):
                                self.grid.set(out_x, base_y - 1, oz + d - 1, trim_stair.with_props(facing=in_fx, half="top"), "frame_roof")
            else:
                for step in range(half_span + 1):
                    y_base_step = _profile_y(step)
                    y_prev = _profile_y(step - 1) if step > 0 else base_y - 1
                    xa, xb = x0 + step, x1 - step
                    for zi, z in enumerate(range(z0, z1 + 1)):
                        is_edge = (z == z0 or z == z1)
                        sag = _ridge_sag(zi)
                        y_cur = y_base_step + sag
                        adj_min_sag = sag
                        if zi > 0:
                            adj_min_sag = min(adj_min_sag, _ridge_sag(zi - 1))
                        if zi < ridge_len - 1:
                            adj_min_sag = min(adj_min_sag, _ridge_sag(zi + 1))
                        st = trim_stair if is_edge else field_stair
                        sl = trim_slab if is_edge else field_slab
                        blk_f = field_blk
                        if xa == xb:
                            self.grid.set(xa, y_cur, z, blk_f, "frame_roof")
                            self.grid.set(xa, y_cur + 1, z, sl.with_props(type="bottom"), "frame_roof")
                            for fy in range(y_base_step + adj_min_sag, y_cur):
                                self.grid.set(xa, fy, z, blk_f, "frame_roof")
                            if is_edge and rtype in ("magical", "curved_ridge"):
                                self.grid.set(xa, y_cur + 2, z, Block.parse(self.pal.get("wall_trim", "deepslate_brick_wall")), "frame_roof")
                        else:
                            self.grid.set(xa, y_cur, z, st.with_props(facing="east", half="bottom"), "frame_roof")
                            self.grid.set(xb, y_cur, z, st.with_props(facing="west", half="bottom"), "frame_roof")
                            fill_lo = min(y_prev + sag + 1, y_base_step + adj_min_sag)
                            for fy in range(fill_lo, y_cur):
                                self.grid.set(xa, fy, z, blk_f, "frame_roof")
                                self.grid.set(xb, fy, z, blk_f, "frame_roof")
                            if step == 0:
                                apply_soffit(xa, y_cur - 1, z, "east", "west")
                                apply_soffit(xb, y_cur - 1, z, "west", "east")
                                if overhang >= 1 and not is_edge:
                                    if not self.grid.has(ox - 1, y_cur - 1, z) and ox - 1 >= x0:
                                        self.grid.set(ox - 1, y_cur - 1, z, trim_stair.with_props(facing="east", half="top"), "frame_roof")
                                    if not self.grid.has(ox + w, y_cur - 1, z) and ox + w <= x1:
                                        self.grid.set(ox + w, y_cur - 1, z, trim_stair.with_props(facing="west", half="top"), "frame_roof")
                                    if overhang >= 2 and (z - z0) % 2 == 0:
                                        if not self.grid.has(ox - 2, y_cur - 1, z) and ox - 2 >= x0:
                                            self.grid.set(ox - 2, y_cur - 1, z, trim_slab.with_props(type="top"), "frame_roof")
                                        if not self.grid.has(ox + w + 1, y_cur - 1, z) and ox + w + 1 <= x1:
                                            self.grid.set(ox + w + 1, y_cur - 1, z, trim_slab.with_props(type="top"), "frame_roof")
                            elif is_edge:
                                self.grid.set(xa, y_cur - 1, z, st.with_props(facing="west", half="top"), "frame_roof")
                                self.grid.set(xb, y_cur - 1, z, st.with_props(facing="east", half="top"), "frame_roof")
                                if not self.grid.has(xa, y_cur - 2, z):
                                    self.grid.set(xa, y_cur - 2, z, trim_slab.with_props(type="top"), "frame_roof")
                                if not self.grid.has(xb, y_cur - 2, z):
                                    self.grid.set(xb, y_cur - 2, z, trim_slab.with_props(type="top"), "frame_roof")
                    for gz in (oz, oz + d - 1):
                        g_sag = _ridge_sag(0 if gz == oz else ridge_len - 1)
                        out_z = gz - 1 if gz == oz else gz + 1
                        in_fz = "south" if gz == oz else "north"
                        for gx in range(max(ox, xa + 1), min(ox + w - 1, xb - 1) + 1):
                            for gy in range(base_y, y_base_step + g_sag):
                                if not self.grid.has(gx, gy, gz):
                                    self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, base_y + half_span + 3), "wall")
                        if step == 0 and overhang >= 1 and not self._inside_other_volume(ox, base_y - 1, out_z, v["id"]):
                            if not self.grid.has(ox, base_y - 1, out_z):
                                self.grid.set(ox, base_y - 1, out_z, trim_stair.with_props(facing=in_fz, half="top"), "frame_roof")
                            if not self.grid.has(ox + w - 1, base_y - 1, out_z):
                                self.grid.set(ox + w - 1, base_y - 1, out_z, trim_stair.with_props(facing=in_fz, half="top"), "frame_roof")

        elif rtype in ("gable", "gambrel", "barn"):
            max_pk = base_y + 1
            if axis == "x":
                half_span = (z1 - z0 + 1) // 2
                ss = max(2, half_span // 2)
                ridge_y_last = base_y
                for step in range(half_span + 1):
                    if rtype in ("gambrel", "barn") and step < ss:
                        y_cur, extra_wall = base_y + step * 2, True
                    elif rtype in ("gambrel", "barn"):
                        y_cur, extra_wall = base_y + ss * 2 + (step - ss), False
                    else:
                        y_cur, extra_wall = base_y + step, False
                    ridge_y_last = y_cur
                    max_pk = max(max_pk, y_cur + 2)
                    za, zb = z0 + step, z1 - step
                    for x in range(x0, x1 + 1):
                        is_edge = (x == x0 or x == x1)
                        if za == zb:
                            self.grid.set(x, y_cur - 1, za, pick_cluster_blk(x, y_cur - 1, za), "frame_roof")
                            self.grid.set(x, y_cur, za, pick_cluster_blk(x, y_cur, za), "frame_roof")
                            self.grid.set(x, y_cur + 1, za, pick_cluster_sl(x, y_cur + 1, za, is_edge).with_props(type="bottom"), "frame_roof")
                        else:
                            self.grid.set(x, y_cur, za, pick_cluster_st(x, y_cur, za, is_edge).with_props(facing="south", half="bottom"), "frame_roof")
                            self.grid.set(x, y_cur, zb, pick_cluster_st(x, y_cur, zb, is_edge).with_props(facing="north", half="bottom"), "frame_roof")
                            if step == 0:
                                apply_soffit(x, y_cur - 1, za, "south", "north")
                                apply_soffit(x, y_cur - 1, zb, "north", "south")
                                # Under-eave timber corbel brackets every 3 blocks along gable eaves
                                if overhang >= 1 and not is_edge and (x - x0) % 2 == 0:
                                    if not self.grid.has(x, y_cur - 1, oz - 1) and oz - 1 >= z0:
                                        self.grid.set(x, y_cur - 1, oz - 1, trim_stair.with_props(facing="south", half="top"), "frame_roof")
                                    if not self.grid.has(x, y_cur - 1, oz + d) and oz + d <= z1:
                                        self.grid.set(x, y_cur - 1, oz + d, trim_stair.with_props(facing="north", half="top"), "frame_roof")
                            elif is_edge:
                                self.grid.set(x, y_cur - 1, za, trim_stair.with_props(facing="north", half="top"), "frame_roof")
                                self.grid.set(x, y_cur - 1, zb, trim_stair.with_props(facing="south", half="top"), "frame_roof")
                                # Clean projecting bargeboard cornice slab under gable rake overhang
                                if not self.grid.has(x, y_cur - 2, za):
                                    self.grid.set(x, y_cur - 2, za, trim_slab.with_props(type="top"), "frame_roof")
                                if not self.grid.has(x, y_cur - 2, zb):
                                    self.grid.set(x, y_cur - 2, zb, trim_slab.with_props(type="top"), "frame_roof")
                            else:
                                self.grid.set(x, y_cur - 1, za, pick_cluster_blk(x, y_cur - 1, za), "frame_roof")
                                self.grid.set(x, y_cur - 1, zb, pick_cluster_blk(x, y_cur - 1, zb), "frame_roof")
                            if extra_wall:
                                self.grid.set(x, y_cur + 1, za, pick_cluster_blk(x, y_cur + 1, za), "frame_roof")
                                self.grid.set(x, y_cur + 1, zb, pick_cluster_blk(x, y_cur + 1, zb), "frame_roof")
                    for gx in (ox, ox + w - 1):
                        for gz in range(max(oz, za + 1), min(oz + d - 1, zb - 1) + 1):
                            for gy in range(base_y, y_cur + (1 if extra_wall else 0)):
                                if not self.grid.has(gx, gy, gz):
                                    self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, max_pk), "wall")
                max_pk = max(max_pk, apply_ridge_ends("x", (z0 + z1) // 2, x0, x1, ridge_y_last))
            else:
                half_span = (x1 - x0 + 1) // 2
                ss = max(2, half_span // 2)
                ridge_y_last = base_y
                for step in range(half_span + 1):
                    # Fixed: gambrel/barn steep double lower slope works symmetrically on axis == "z"
                    if rtype in ("gambrel", "barn") and step < ss:
                        y_cur, extra_wall = base_y + step * 2, True
                    elif rtype in ("gambrel", "barn"):
                        y_cur, extra_wall = base_y + ss * 2 + (step - ss), False
                    else:
                        y_cur, extra_wall = base_y + step, False
                    ridge_y_last = y_cur
                    max_pk = max(max_pk, y_cur + 2)
                    xa, xb = x0 + step, x1 - step
                    for z in range(z0, z1 + 1):
                        is_edge = (z == z0 or z == z1)
                        if xa == xb:
                            self.grid.set(xa, y_cur - 1, z, pick_cluster_blk(xa, y_cur - 1, z), "frame_roof")
                            self.grid.set(xa, y_cur, z, pick_cluster_blk(xa, y_cur, z), "frame_roof")
                            self.grid.set(xa, y_cur + 1, z, pick_cluster_sl(xa, y_cur + 1, z, is_edge).with_props(type="bottom"), "frame_roof")
                        else:
                            self.grid.set(xa, y_cur, z, pick_cluster_st(xa, y_cur, z, is_edge).with_props(facing="east", half="bottom"), "frame_roof")
                            self.grid.set(xb, y_cur, z, pick_cluster_st(xb, y_cur, z, is_edge).with_props(facing="west", half="bottom"), "frame_roof")
                            if step == 0:
                                apply_soffit(xa, y_cur - 1, z, "east", "west")
                                apply_soffit(xb, y_cur - 1, z, "west", "east")
                                if overhang >= 1 and not is_edge:
                                    if not self.grid.has(ox - 1, y_cur - 1, z) and ox - 1 >= x0:
                                        self.grid.set(ox - 1, y_cur - 1, z, trim_stair.with_props(facing="east", half="top"), "frame_roof")
                                    if not self.grid.has(ox + w, y_cur - 1, z) and ox + w <= x1:
                                        self.grid.set(ox + w, y_cur - 1, z, trim_stair.with_props(facing="west", half="top"), "frame_roof")
                                    if overhang >= 2 and (z - z0) % 2 == 0:
                                        if not self.grid.has(ox - 2, y_cur - 1, z) and ox - 2 >= x0:
                                            self.grid.set(ox - 2, y_cur - 1, z, trim_slab.with_props(type="top"), "frame_roof")
                                        if not self.grid.has(ox + w + 1, y_cur - 1, z) and ox + w + 1 <= x1:
                                            self.grid.set(ox + w + 1, y_cur - 1, z, trim_slab.with_props(type="top"), "frame_roof")
                            elif is_edge:
                                self.grid.set(xa, y_cur - 1, z, trim_stair.with_props(facing="west", half="top"), "frame_roof")
                                self.grid.set(xb, y_cur - 1, z, trim_stair.with_props(facing="east", half="top"), "frame_roof")
                                if not self.grid.has(xa, y_cur - 2, z):
                                    self.grid.set(xa, y_cur - 2, z, trim_slab.with_props(type="top"), "frame_roof")
                                if not self.grid.has(xb, y_cur - 2, z):
                                    self.grid.set(xb, y_cur - 2, z, trim_slab.with_props(type="top"), "frame_roof")
                            else:
                                self.grid.set(xa, y_cur - 1, z, pick_cluster_blk(xa, y_cur - 1, z), "frame_roof")
                                self.grid.set(xb, y_cur - 1, z, pick_cluster_blk(xb, y_cur - 1, z), "frame_roof")
                            if extra_wall:
                                self.grid.set(xa, y_cur + 1, z, pick_cluster_blk(xa, y_cur + 1, z), "frame_roof")
                                self.grid.set(xb, y_cur + 1, z, pick_cluster_blk(xb, y_cur + 1, z), "frame_roof")
                    for gz in (oz, oz + d - 1):
                        for gx in range(max(ox, xa + 1), min(ox + w - 1, xb - 1) + 1):
                            for gy in range(base_y, y_cur + (1 if extra_wall else 0)):
                                if not self.grid.has(gx, gy, gz):
                                    self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, max_pk), "wall")
                max_pk = max(max_pk, apply_ridge_ends("z", (x0 + x1) // 2, z0, z1, ridge_y_last))
            self.roof_peaks[v["id"]] = max_pk

        elif rtype == "half_slope":
            # Gentle low-pitched slab roof (dy = 0.5 per horizontal step)
            max_pk = base_y + 1
            if axis == "x":
                half_span = (z1 - z0 + 1) // 2
                ridge_y_last = base_y
                for step in range(half_span + 1):
                    y_cur = base_y + step // 2
                    sl_type = "bottom" if (step % 2 == 0) else "top"
                    ridge_y_last = y_cur + (1 if sl_type == "top" else 0)
                    max_pk = max(max_pk, ridge_y_last + 1)
                    za, zb = z0 + step, z1 - step
                    for x in range(x0, x1 + 1):
                        is_edge = (x == x0 or x == x1)
                        sl_b = pick_cluster_sl(x, y_cur, za, is_edge).with_props(type=sl_type)
                        self.grid.set(x, y_cur, za, sl_b, "frame_roof")
                        if za != zb:
                            self.grid.set(x, y_cur, zb, pick_cluster_sl(x, y_cur, zb, is_edge).with_props(type=sl_type), "frame_roof")
                            if step == 0:
                                apply_soffit(x, y_cur - 1, za, "south", "north")
                                apply_soffit(x, y_cur - 1, zb, "north", "south")
                    for gx in (ox, ox + w - 1):
                        for gz in range(max(oz, za + 1), min(oz + d - 1, zb - 1) + 1):
                            for gy in range(base_y, y_cur + (1 if sl_type == "top" else 0)):
                                if not self.grid.has(gx, gy, gz):
                                    self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, max_pk), "wall")
                max_pk = max(max_pk, apply_ridge_ends("x", (z0 + z1) // 2, x0, x1, ridge_y_last - 1))
            else:
                half_span = (x1 - x0 + 1) // 2
                ridge_y_last = base_y
                for step in range(half_span + 1):
                    y_cur = base_y + step // 2
                    sl_type = "bottom" if (step % 2 == 0) else "top"
                    ridge_y_last = y_cur + (1 if sl_type == "top" else 0)
                    max_pk = max(max_pk, ridge_y_last + 1)
                    xa, xb = x0 + step, x1 - step
                    for z in range(z0, z1 + 1):
                        is_edge = (z == z0 or z == z1)
                        self.grid.set(xa, y_cur, z, pick_cluster_sl(xa, y_cur, z, is_edge).with_props(type=sl_type), "frame_roof")
                        if xa != xb:
                            self.grid.set(xb, y_cur, z, pick_cluster_sl(xb, y_cur, z, is_edge).with_props(type=sl_type), "frame_roof")
                            if step == 0:
                                apply_soffit(xa, y_cur - 1, z, "east", "west")
                                apply_soffit(xb, y_cur - 1, z, "west", "east")
                    for gz in (oz, oz + d - 1):
                        for gx in range(max(ox, xa + 1), min(ox + w - 1, xb - 1) + 1):
                            for gy in range(base_y, y_cur + (1 if sl_type == "top" else 0)):
                                if not self.grid.has(gx, gy, gz):
                                    self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, max_pk), "wall")
                max_pk = max(max_pk, apply_ridge_ends("z", (x0 + x1) // 2, z0, z1, ridge_y_last - 1))
            self.roof_peaks[v["id"]] = max_pk

        elif rtype in ("double_slope", "a_frame"):
            # Steep dramatic A-frame (stair -> full_block -> stair, dy=2 per step)
            max_pk = base_y + 2
            if axis == "x":
                half_span = (z1 - z0 + 1) // 2
                ridge_y_last = base_y
                for step in range(half_span + 1):
                    y_cur = base_y + step * 2
                    ridge_y_last = y_cur
                    max_pk = max(max_pk, y_cur + 2)
                    za, zb = z0 + step, z1 - step
                    for x in range(x0, x1 + 1):
                        is_edge = (x == x0 or x == x1)
                        if za == zb:
                            self.grid.set(x, y_cur - 2, za, pick_cluster_blk(x, y_cur - 2, za), "frame_roof")
                            self.grid.set(x, y_cur - 1, za, pick_cluster_blk(x, y_cur - 1, za), "frame_roof")
                            self.grid.set(x, y_cur, za, pick_cluster_blk(x, y_cur, za), "frame_roof")
                            self.grid.set(x, y_cur + 1, za, pick_cluster_sl(x, y_cur + 1, za, is_edge).with_props(type="bottom"), "frame_roof")
                        else:
                            if step > 0:
                                self.grid.set(x, y_cur - 2, za, pick_cluster_blk(x, y_cur - 2, za), "frame_roof")
                                self.grid.set(x, y_cur - 1, za, trim_stair.with_props(facing="north", half="top") if is_edge else pick_cluster_blk(x, y_cur - 1, za), "frame_roof")
                                self.grid.set(x, y_cur - 2, zb, pick_cluster_blk(x, y_cur - 2, zb), "frame_roof")
                                self.grid.set(x, y_cur - 1, zb, trim_stair.with_props(facing="south", half="top") if is_edge else pick_cluster_blk(x, y_cur - 1, zb), "frame_roof")
                            else:
                                apply_soffit(x, y_cur - 1, za, "south", "north")
                                apply_soffit(x, y_cur - 1, zb, "north", "south")
                            self.grid.set(x, y_cur, za, pick_cluster_st(x, y_cur, za, is_edge).with_props(facing="south", half="bottom"), "frame_roof")
                            self.grid.set(x, y_cur, zb, pick_cluster_st(x, y_cur, zb, is_edge).with_props(facing="north", half="bottom"), "frame_roof")
                    for gx in (ox, ox + w - 1):
                        for gz in range(max(oz, za + 1), min(oz + d - 1, zb - 1) + 1):
                            for gy in range(base_y, y_cur):
                                if not self.grid.has(gx, gy, gz):
                                    self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, max_pk), "wall")
                max_pk = max(max_pk, apply_ridge_ends("x", (z0 + z1) // 2, x0, x1, ridge_y_last))
            else:
                half_span = (x1 - x0 + 1) // 2
                ridge_y_last = base_y
                for step in range(half_span + 1):
                    y_cur = base_y + step * 2
                    ridge_y_last = y_cur
                    max_pk = max(max_pk, y_cur + 2)
                    xa, xb = x0 + step, x1 - step
                    for z in range(z0, z1 + 1):
                        is_edge = (z == z0 or z == z1)
                        if xa == xb:
                            self.grid.set(xa, y_cur - 2, z, pick_cluster_blk(xa, y_cur - 2, z), "frame_roof")
                            self.grid.set(xa, y_cur - 1, z, pick_cluster_blk(xa, y_cur - 1, z), "frame_roof")
                            self.grid.set(xa, y_cur, z, pick_cluster_blk(xa, y_cur, z), "frame_roof")
                            self.grid.set(xa, y_cur + 1, z, pick_cluster_sl(xa, y_cur + 1, z, is_edge).with_props(type="bottom"), "frame_roof")
                        else:
                            if step > 0:
                                self.grid.set(xa, y_cur - 2, z, pick_cluster_blk(xa, y_cur - 2, z), "frame_roof")
                                self.grid.set(xa, y_cur - 1, z, trim_stair.with_props(facing="west", half="top") if is_edge else pick_cluster_blk(xa, y_cur - 1, z), "frame_roof")
                                self.grid.set(xb, y_cur - 2, z, pick_cluster_blk(xb, y_cur - 2, z), "frame_roof")
                                self.grid.set(xb, y_cur - 1, z, trim_stair.with_props(facing="east", half="top") if is_edge else pick_cluster_blk(xb, y_cur - 1, z), "frame_roof")
                            else:
                                apply_soffit(xa, y_cur - 1, z, "east", "west")
                                apply_soffit(xb, y_cur - 1, z, "west", "east")
                            self.grid.set(xa, y_cur, z, pick_cluster_st(xa, y_cur, z, is_edge).with_props(facing="east", half="bottom"), "frame_roof")
                            self.grid.set(xb, y_cur, z, pick_cluster_st(xb, y_cur, z, is_edge).with_props(facing="west", half="bottom"), "frame_roof")
                    for gz in (oz, oz + d - 1):
                        for gx in range(max(ox, xa + 1), min(ox + w - 1, xb - 1) + 1):
                            for gy in range(base_y, y_cur):
                                if not self.grid.has(gx, gy, gz):
                                    self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, max_pk), "wall")
                max_pk = max(max_pk, apply_ridge_ends("z", (x0 + x1) // 2, z0, z1, ridge_y_last))
            self.roof_peaks[v["id"]] = max_pk

        elif rtype == "shed":
            # Single-slope lean-to roof for annexes & porches
            slope_dir = str(roof.get("slope_dir", "south" if axis == "x" else "east")).lower()
            use_half = bool(roof.get("half_slope", False))
            opp = {"south": "north", "north": "south", "east": "west", "west": "east"}.get(slope_dir, "north")
            max_pk = base_y + 1
            if slope_dir in ("south", "north"):
                span = z1 - z0 + 1
                for i in range(span):
                    z = (z1 - i) if slope_dir == "south" else (z0 + i)
                    y_cur = base_y + (i // 2 if use_half else i)
                    max_pk = max(max_pk, y_cur + 1)
                    for x in range(x0, x1 + 1):
                        is_edge = (x == x0 or x == x1)
                        if use_half:
                            st_t = "bottom" if i % 2 == 0 else "top"
                            self.grid.set(x, y_cur, z, pick_cluster_sl(x, y_cur, z, is_edge).with_props(type=st_t), "frame_roof")
                        else:
                            self.grid.set(x, y_cur, z, pick_cluster_st(x, y_cur, z, is_edge).with_props(facing=opp, half="bottom"), "frame_roof")
                            if i == 0:
                                apply_soffit(x, y_cur - 1, z, opp, slope_dir)
                            else:
                                self.grid.set(x, y_cur - 1, z, pick_cluster_blk(x, y_cur - 1, z), "frame_roof")
                    # Side triangular walls & high back wall
                    if oz <= z <= oz + d - 1:
                        for gx in (ox, ox + w - 1):
                            for gy in range(base_y, y_cur):
                                if not self.grid.has(gx, gy, z):
                                    self.grid.set(gx, gy, z, self._pick_gradient(wall_grad, gx, gy, z, base_y, max_pk), "wall")
                        if i == span - 1 or (slope_dir == "south" and z == oz) or (slope_dir == "north" and z == oz + d - 1):
                            for gx in range(ox, ox + w):
                                for gy in range(base_y, y_cur):
                                    if not self.grid.has(gx, gy, z):
                                        self.grid.set(gx, gy, z, self._pick_gradient(wall_grad, gx, gy, z, base_y, max_pk), "wall")
            else:
                span = x1 - x0 + 1
                for i in range(span):
                    x = (x1 - i) if slope_dir == "east" else (x0 + i)
                    y_cur = base_y + (i // 2 if use_half else i)
                    max_pk = max(max_pk, y_cur + 1)
                    for z in range(z0, z1 + 1):
                        is_edge = (z == z0 or z == z1)
                        if use_half:
                            st_t = "bottom" if i % 2 == 0 else "top"
                            self.grid.set(x, y_cur, z, pick_cluster_sl(x, y_cur, z, is_edge).with_props(type=st_t), "frame_roof")
                        else:
                            self.grid.set(x, y_cur, z, pick_cluster_st(x, y_cur, z, is_edge).with_props(facing=opp, half="bottom"), "frame_roof")
                            if i == 0:
                                apply_soffit(x, y_cur - 1, z, opp, slope_dir)
                            else:
                                self.grid.set(x, y_cur - 1, z, pick_cluster_blk(x, y_cur - 1, z), "frame_roof")
                    if ox <= x <= ox + w - 1:
                        for gz in (oz, oz + d - 1):
                            for gy in range(base_y, y_cur):
                                if not self.grid.has(x, gy, gz):
                                    self.grid.set(x, gy, gz, self._pick_gradient(wall_grad, x, gy, gz, base_y, max_pk), "wall")
                        if i == span - 1 or (slope_dir == "east" and x == ox) or (slope_dir == "west" and x == ox + w - 1):
                            for gz in range(oz, oz + d):
                                for gy in range(base_y, y_cur):
                                    if not self.grid.has(x, gy, gz):
                                        self.grid.set(x, gy, gz, self._pick_gradient(wall_grad, x, gy, gz, base_y, max_pk), "wall")
            self.roof_peaks[v["id"]] = max_pk

        elif rtype == "mansard":
            # Steep lower skirt (dy=2) + flat textured upper deck bordered with parapet
            skirt_steps = min(2, max(1, min(x1 - x0, z1 - z0) // 4))
            top_y = base_y + skirt_steps * 2
            for s in range(skirt_steps):
                y_cur = base_y + s * 2
                lx0, lx1, lz0, lz1 = x0 + s, x1 - s, z0 + s, z1 - s
                if lx0 >= lx1 or lz0 >= lz1:
                    top_y = y_cur
                    break
                for x in range(lx0, lx1 + 1):
                    is_c = (x in (lx0, lx1))
                    if s > 0:
                        self.grid.set(x, y_cur - 2, lz0, pick_cluster_blk(x, y_cur - 2, lz0), "frame_roof")
                        self.grid.set(x, y_cur - 1, lz0, pick_cluster_blk(x, y_cur - 1, lz0), "frame_roof")
                        self.grid.set(x, y_cur - 2, lz1, pick_cluster_blk(x, y_cur - 2, lz1), "frame_roof")
                        self.grid.set(x, y_cur - 1, lz1, pick_cluster_blk(x, y_cur - 1, lz1), "frame_roof")
                    else:
                        apply_soffit(x, y_cur - 1, lz0, "south", "north")
                        apply_soffit(x, y_cur - 1, lz1, "north", "south")
                    self.grid.set(x, y_cur, lz0, pick_cluster_st(x, y_cur, lz0, is_c).with_props(facing="south", half="bottom"), "frame_roof")
                    self.grid.set(x, y_cur, lz1, pick_cluster_st(x, y_cur, lz1, is_c).with_props(facing="north", half="bottom"), "frame_roof")
                for z in range(lz0 + 1, lz1):
                    if s > 0:
                        self.grid.set(lx0, y_cur - 2, z, pick_cluster_blk(lx0, y_cur - 2, z), "frame_roof")
                        self.grid.set(lx0, y_cur - 1, z, pick_cluster_blk(lx0, y_cur - 1, z), "frame_roof")
                        self.grid.set(lx1, y_cur - 2, z, pick_cluster_blk(lx1, y_cur - 2, z), "frame_roof")
                        self.grid.set(lx1, y_cur - 1, z, pick_cluster_blk(lx1, y_cur - 1, z), "frame_roof")
                    else:
                        apply_soffit(lx0, y_cur - 1, z, "east", "west")
                        apply_soffit(lx1, y_cur - 1, z, "west", "east")
                    self.grid.set(lx0, y_cur, z, pick_cluster_st(lx0, y_cur, z, False).with_props(facing="east", half="bottom"), "frame_roof")
                    self.grid.set(lx1, y_cur, z, pick_cluster_st(lx1, y_cur, z, False).with_props(facing="west", half="bottom"), "frame_roof")
            fx0, fx1 = x0 + skirt_steps, x1 - skirt_steps
            fz0, fz1 = z0 + skirt_steps, z1 - skirt_steps
            for x in range(fx0, fx1 + 1):
                for z in range(fz0, fz1 + 1):
                    if x in (fx0, fx1) or z in (fz0, fz1):
                        self.grid.set(x, top_y - 2, z, pick_cluster_blk(x, top_y - 2, z), "frame_roof")
                        self.grid.set(x, top_y, z, trim_slab.with_props(type="bottom"), "frame_roof")
                    self.grid.set(x, top_y - 1, z, pick_cluster_blk(x, top_y - 1, z), "frame_roof")
            self.roof_peaks[v["id"]] = top_y

        elif rtype in ("hip", "pagoda"):
            steps = min((x1 - x0) // 2, (z1 - z0) // 2) + 1
            for s in range(steps):
                y_cur = base_y + s
                lx0, lx1, lz0, lz1 = x0 + s, x1 - s, z0 + s, z1 - s
                if lx0 > lx1 or lz0 > lz1:
                    break
                for x in range(lx0, lx1 + 1):
                    is_tr = (s == 0 or x in (lx0, lx1))
                    self.grid.set(x, y_cur, lz0, pick_cluster_st(x, y_cur, lz0, is_tr).with_props(facing="south", half="bottom"), "frame_roof")
                    self.grid.set(x, y_cur, lz1, pick_cluster_st(x, y_cur, lz1, is_tr).with_props(facing="north", half="bottom"), "frame_roof")
                    if s == 0:
                        apply_soffit(x, y_cur - 1, lz0, "south", "north")
                        apply_soffit(x, y_cur - 1, lz1, "north", "south")
                    else:
                        self.grid.set(x, y_cur - 1, lz0, pick_cluster_blk(x, y_cur - 1, lz0), "frame_roof")
                        self.grid.set(x, y_cur - 1, lz1, pick_cluster_blk(x, y_cur - 1, lz1), "frame_roof")
                for z in range(lz0 + 1, lz1):
                    self.grid.set(lx0, y_cur, z, pick_cluster_st(lx0, y_cur, z, s == 0).with_props(facing="east", half="bottom"), "frame_roof")
                    self.grid.set(lx1, y_cur, z, pick_cluster_st(lx1, y_cur, z, s == 0).with_props(facing="west", half="bottom"), "frame_roof")
                    if s == 0:
                        apply_soffit(lx0, y_cur - 1, z, "east", "west")
                        apply_soffit(lx1, y_cur - 1, z, "west", "east")
                    else:
                        self.grid.set(lx0, y_cur - 1, z, pick_cluster_blk(lx0, y_cur - 1, z), "frame_roof")
                        self.grid.set(lx1, y_cur - 1, z, pick_cluster_blk(lx1, y_cur - 1, z), "frame_roof")
                if rtype == "pagoda" and s == 0:
                    for cx, cz in [(x0 - 1, z0 - 1), (x1 + 1, z0 - 1), (x0 - 1, z1 + 1), (x1 + 1, z1 + 1)]:
                        self.grid.set(cx, y_cur + 1, cz, trim_slab.with_props(type="bottom"), "frame_roof")
            top_y = base_y + steps
            for x in range(x0 + steps - 1, x1 - steps + 2):
                for z in range(z0 + steps - 1, z1 - steps + 2):
                    if x0 <= x <= x1 and z0 <= z <= z1:
                        self.grid.set(x, top_y - 1, z, pick_cluster_blk(x, top_y - 1, z), "frame_roof")
                        self.grid.set(x, top_y, z, trim_slab.with_props(type="bottom"), "frame_roof")
            self.roof_peaks[v["id"]] = top_y
        elif rtype == "dome":
            cx, cz = ox + (w - 1) / 2.0, oz + (d - 1) / 2.0
            rx, rz, ry = w / 2.0, d / 2.0, max(3.0, min(w / 2.0, d / 2.0))
            for y in range(base_y, base_y + int(math.ceil(ry)) + 1):
                for x in range(ox, ox + w):
                    for z in range(oz, oz + d):
                        dist = math.sqrt(((x - cx) / max(1.0, rx)) ** 2 + ((y - base_y) / ry) ** 2 + ((z - cz) / max(1.0, rz)) ** 2)
                        if 0.78 <= dist <= 1.05:
                            self.grid.set(x, y, z, field_blk if dist > 0.9 else field_slab, "frame_roof")
        elif rtype in ("swoop_gable", "steep_gothic", "curved_fantasy"):
            # Pro-builder concave swooping roof with upturned gable tips (catenary ridge) & mixed shingle texture!
            max_peak_y = base_y
            wall_trim = Block.parse(self.pal.get("wall_trim", "deepslate_brick_wall"))
            fence_blk = Block.parse(self.pal.get("fence", "spruce_fence"))
            beam_x = Block.parse(self.pal["beam"]).with_props(axis="x") if "log" in self.pal["beam"] else Block.parse(self.pal["beam"])
            beam_z = Block.parse(self.pal["beam"]).with_props(axis="z") if "log" in self.pal["beam"] else Block.parse(self.pal["beam"])
            frame_y = Block.parse(self.pal["frame"]).with_props(axis="y") if "log" in self.pal["frame"] else Block.parse(self.pal["frame"])

            def pick_roof_st(x: int, y: int, z: int, is_edge: bool) -> Block:
                if is_edge:
                    return trim_stair
                return roof_alt_st if deterministic_hash(x, y, z, self.seed + 31) > 0.62 else field_stair

            def pick_roof_blk(x: int, y: int, z: int) -> Block:
                return roof_alt_blk if deterministic_hash(x, y, z, self.seed + 37) > 0.62 else field_blk

            if axis == "x":
                half_span = (z1 - z0 + 1) // 2
                for step in range(half_span + 1):
                    if rtype == "steep_gothic":
                        y_step, rise = step * 2, 2
                    elif rtype == "swoop_gable":
                        # Flared gentle eave -> smooth concave steepening toward dramatic peak
                        if step == 0:
                            y_step, rise = 0, 1
                        elif step == 1:
                            y_step, rise = 1, 1
                        else:
                            y_step, rise = 1 + (step - 1) * 2, 2
                    else:
                        y_step = step if step <= 2 else 2 + (step - 2) * 2
                        rise = 1 if step <= 2 else 2

                    za, zb = z0 + step, z1 - step
                    for x in range(x0, x1 + 1):
                        dist_end = min(x - x0, x1 - x)
                        # Catenary swoop: gable ends lift up gracefully (+2 at tip, +1 at 1 block in)
                        lift = (2 if dist_end == 0 else (1 if dist_end == 1 else 0)) if rtype == "swoop_gable" else 0
                        y_cur = base_y + y_step + lift
                        max_peak_y = max(max_peak_y, y_cur + 2)
                        is_edge = (x == x0 or x == x1)
                        st = pick_roof_st(x, y_cur, za, is_edge)
                        st_b = pick_roof_st(x, y_cur, zb, is_edge)
                        sl = trim_slab if is_edge else field_slab

                        if za == zb:
                            self.grid.set(x, y_cur, za, pick_roof_blk(x, y_cur, za), "frame_roof")
                            if is_edge and rtype == "swoop_gable":
                                # Dramatic upturned gable finial
                                self.grid.set(x, y_cur + 1, za, trim_stair.with_props(facing="east" if x == x0 else "west", half="bottom"), "frame_roof")
                                self.grid.set(x, y_cur - 1, za, trim_stair.with_props(facing="west" if x == x0 else "east", half="top"), "frame_roof")
                            elif ridge_detail == "alternating":
                                if (x - x0) % 2 == 0:
                                    self.grid.set(x, y_cur + 1, za, sl.with_props(type="bottom"), "frame_roof")
                                else:
                                    self.grid.set(x, y_cur + 1, za, pick_roof_blk(x, y_cur + 1, za), "frame_roof")
                                    self.grid.set(x, y_cur + 2, za, sl.with_props(type="bottom"), "frame_roof")
                            elif ridge_detail == "spiked" and is_edge:
                                self.grid.set(x, y_cur + 1, za, wall_trim, "frame_roof")
                                self.grid.set(x, y_cur + 2, za, fence_blk, "frame_roof")
                            elif ridge_detail != "none":
                                self.grid.set(x, y_cur + 1, za, sl.with_props(type="bottom"), "frame_roof")
                        else:
                            if step == 0 and rtype in ("swoop_gable", "curved_fantasy"):
                                # Flared eave lip
                                self.grid.set(x, y_cur, za, sl.with_props(type="top") if not is_edge else st.with_props(facing="south", half="bottom"), "frame_roof")
                                self.grid.set(x, y_cur, zb, sl.with_props(type="top") if not is_edge else st_b.with_props(facing="north", half="bottom"), "frame_roof")
                                if is_edge:
                                    self.grid.set(x, y_cur - 1, za, trim_stair.with_props(facing="north", half="top"), "frame_roof")
                                    self.grid.set(x, y_cur - 1, zb, trim_stair.with_props(facing="south", half="top"), "frame_roof")
                            else:
                                self.grid.set(x, y_cur, za, st.with_props(facing="south", half="bottom"), "frame_roof")
                                self.grid.set(x, y_cur, zb, st_b.with_props(facing="north", half="bottom"), "frame_roof")
                                if rise == 2:
                                    self.grid.set(x, y_cur - 1, za, st.with_props(facing="north", half="top"), "frame_roof")
                                    self.grid.set(x, y_cur - 1, zb, st_b.with_props(facing="south", half="top"), "frame_roof")
                                    if za + 1 <= zb - 1:
                                        self.grid.set(x, y_cur, za + 1, pick_roof_blk(x, y_cur, za + 1), "frame_roof")
                                        self.grid.set(x, y_cur, zb - 1, pick_roof_blk(x, y_cur, zb - 1), "frame_roof")
                                        self.grid.set(x, y_cur + 1, za + 1, pick_roof_blk(x, y_cur + 1, za + 1), "frame_roof")
                                        self.grid.set(x, y_cur + 1, zb - 1, pick_roof_blk(x, y_cur + 1, zb - 1), "frame_roof")
                                elif is_edge and step > 0:
                                    self.grid.set(x, y_cur - 1, za, trim_stair.with_props(facing="north", half="top"), "frame_roof")
                                    self.grid.set(x, y_cur - 1, zb, trim_stair.with_props(facing="south", half="top"), "frame_roof")

                    # Gable wall infill with center timber king-post & cross-beam
                    z_mid = (oz + oz + d - 1) // 2
                    for gx in (ox, ox + w - 1):
                        if self._inside_other_volume(gx, base_y + 2, z_mid, v["id"]):
                            continue
                        for gz in range(max(oz, za + 1), min(oz + d - 1, zb - 1) + 1):
                            for gy in range(base_y, base_y + y_step + rise):
                                if not self.grid.has(gx, gy, gz):
                                    if gz == z_mid:
                                        self.grid.set(gx, gy, gz, frame_y, "frame_roof")
                                    elif gy == base_y + 3:
                                        self.grid.set(gx, gy, gz, beam_z, "frame_roof")
                                    else:
                                        self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, max_peak_y), "wall")
            else:
                half_span = (x1 - x0 + 1) // 2
                for step in range(half_span + 1):
                    if rtype == "steep_gothic":
                        y_step, rise = step * 2, 2
                    elif rtype == "swoop_gable":
                        if step == 0:
                            y_step, rise = 0, 1
                        elif step == 1:
                            y_step, rise = 1, 1
                        else:
                            y_step, rise = 1 + (step - 1) * 2, 2
                    else:
                        y_step = step if step <= 2 else 2 + (step - 2) * 2
                        rise = 1 if step <= 2 else 2

                    xa, xb = x0 + step, x1 - step
                    for z in range(z0, z1 + 1):
                        dist_end = min(z - z0, z1 - z)
                        lift = (2 if dist_end == 0 else (1 if dist_end == 1 else 0)) if rtype == "swoop_gable" else 0
                        y_cur = base_y + y_step + lift
                        max_peak_y = max(max_peak_y, y_cur + 2)
                        is_edge = (z == z0 or z == z1)
                        st = pick_roof_st(xa, y_cur, z, is_edge)
                        st_b = pick_roof_st(xb, y_cur, z, is_edge)
                        sl = trim_slab if is_edge else field_slab

                        if xa == xb:
                            self.grid.set(xa, y_cur, z, pick_roof_blk(xa, y_cur, z), "frame_roof")
                            if is_edge and rtype == "swoop_gable":
                                self.grid.set(xa, y_cur + 1, z, trim_stair.with_props(facing="south" if z == z0 else "north", half="bottom"), "frame_roof")
                                self.grid.set(xa, y_cur - 1, z, trim_stair.with_props(facing="north" if z == z0 else "south", half="top"), "frame_roof")
                            elif ridge_detail == "alternating" and (z - z0) % 2 == 1:
                                self.grid.set(xa, y_cur + 1, z, pick_roof_blk(xa, y_cur + 1, z), "frame_roof")
                                self.grid.set(xa, y_cur + 2, z, sl.with_props(type="bottom"), "frame_roof")
                            elif ridge_detail != "none":
                                self.grid.set(xa, y_cur + 1, z, sl.with_props(type="bottom"), "frame_roof")
                        else:
                            if step == 0 and rtype in ("swoop_gable", "curved_fantasy"):
                                self.grid.set(xa, y_cur, z, sl.with_props(type="top") if not is_edge else st.with_props(facing="east", half="bottom"), "frame_roof")
                                self.grid.set(xb, y_cur, z, sl.with_props(type="top") if not is_edge else st_b.with_props(facing="west", half="bottom"), "frame_roof")
                            else:
                                self.grid.set(xa, y_cur, z, st.with_props(facing="east", half="bottom"), "frame_roof")
                                self.grid.set(xb, y_cur, z, st_b.with_props(facing="west", half="bottom"), "frame_roof")
                                if rise == 2:
                                    self.grid.set(xa, y_cur - 1, z, st.with_props(facing="west", half="top"), "frame_roof")
                                    self.grid.set(xb, y_cur - 1, z, st_b.with_props(facing="east", half="top"), "frame_roof")
                                    if xa + 1 <= xb - 1:
                                        self.grid.set(xa + 1, y_cur, z, pick_roof_blk(xa + 1, y_cur, z), "frame_roof")
                                        self.grid.set(xb - 1, y_cur, z, pick_roof_blk(xb - 1, y_cur, z), "frame_roof")
                                        self.grid.set(xa + 1, y_cur + 1, z, pick_roof_blk(xa + 1, y_cur + 1, z), "frame_roof")
                                        self.grid.set(xb - 1, y_cur + 1, z, pick_roof_blk(xb - 1, y_cur + 1, z), "frame_roof")
                                elif is_edge and step > 0:
                                    self.grid.set(xa, y_cur - 1, z, trim_stair.with_props(facing="west", half="top"), "frame_roof")
                                    self.grid.set(xb, y_cur - 1, z, trim_stair.with_props(facing="east", half="top"), "frame_roof")

                    x_mid = (ox + ox + w - 1) // 2
                    for gz in (oz, oz + d - 1):
                        if self._inside_other_volume(x_mid, base_y + 2, gz, v["id"]):
                            continue
                        for gx in range(max(ox, xa + 1), min(ox + w - 1, xb - 1) + 1):
                            for gy in range(base_y, base_y + y_step + rise):
                                if not self.grid.has(gx, gy, gz):
                                    if gx == x_mid:
                                        self.grid.set(gx, gy, gz, frame_y, "frame_roof")
                                    elif gy == base_y + 3:
                                        self.grid.set(gx, gy, gz, beam_x, "frame_roof")
                                    else:
                                        self.grid.set(gx, gy, gz, self._pick_gradient(wall_grad, gx, gy, gz, base_y, max_peak_y), "wall")
            self.roof_peaks[v["id"]] = max_peak_y

        elif rtype in ("spire_cone", "curved_spire"):
            cx, cz = ox + (w - 1) / 2.0, oz + (d - 1) / 2.0
            base_r = max(w, d) / 2.0 + overhang * 0.85
            is_curved = (rtype == "curved_spire")
            spire_h = max(11, int(round(max(w, d) * 1.9))) if is_curved else max(7, int(round(max(w, d) * 1.45)))
            exp_pow = 1.45 if is_curved else 0.85
            for dy in range(spire_h):
                t = dy / max(1, spire_h - 1)
                r_cur = max(0.45, base_r * ((1.0 - t) ** exp_pow))
                y_cur = base_y + dy
                for x in range(x0 - 2, x1 + 3):
                    for z in range(z0 - 2, z1 + 3):
                        dist = math.sqrt((x - cx) ** 2 + (z - cz) ** 2)
                        if dist <= r_cur and (dy == 0 or dist >= max(0.0, r_cur - 1.35)):
                            if dy == 0 and dist > r_cur - 1.0:
                                dx_c, dz_c = x - cx, z - cz
                                f_dir = ("west" if dx_c > 0 else "east") if abs(dx_c) >= abs(dz_c) else ("north" if dz_c > 0 else "south")
                                self.grid.set(x, y_cur, z, trim_stair.with_props(facing=f_dir, half="bottom"), "frame_roof")
                                if not self.grid.has(x, y_cur - 1, z) and not self._inside_other_volume(x, y_cur - 1, z, v["id"]):
                                    self.grid.set(x, y_cur - 1, z, trim_stair.with_props(facing=f_dir, half="top"), "frame_roof")
                            else:
                                blk = roof_alt_blk if fbm_3d(x, y_cur, z, seed=self.seed + 53, octaves=2, base_scale=3.8) > 0.62 else field_blk
                                self.grid.set(x, y_cur, z, blk, "frame_roof")
            ix, iz = int(round(cx)), int(round(cz))
            top_y = base_y + spire_h
            self.grid.set(ix, top_y, iz, Block.parse(self.pal.get("wall_trim", "deepslate_brick_wall")), "frame_roof")
            self.grid.set(ix, top_y + 1, iz, Block.parse(self.pal.get("wall_trim", "deepslate_brick_wall")), "frame_roof")
            self.grid.set(ix, top_y + 2, iz, Block.parse(self.pal.get("fence", "spruce_fence")), "frame_roof")
            self.grid.set(ix, top_y + 3, iz, Block.parse("lightning_rod").with_props(facing="up"), "accent")
            self.roof_peaks[v["id"]] = top_y + 3

        elif rtype == "flat_parapet":
            accent = Block.parse(self.pal["roof_trim_slab"])
            for x in range(ox, ox + w):
                for z in range(oz, oz + d):
                    if x in (ox, ox + w - 1) or z in (oz, oz + d - 1):
                        self.grid.set(x, base_y + 1, z, accent, "frame_roof")
                    else:
                        self.grid.set(x, base_y, z, field_blk, "frame_roof")
            self.roof_peaks[v["id"]] = base_y + 1

    def _solve_stair_shapes(self) -> None:
        dir_vec = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
        left_of = {"north": "west", "south": "east", "east": "north", "west": "south"}
        right_of = {"north": "east", "south": "west", "east": "south", "west": "north"}
        updates = {}
        for (x, y, z), blk in self.grid.blocks.items():
            if not blk.short_name.endswith("_stairs"):
                continue
            props = dict(blk.props)
            facing, half = props.get("facing"), props.get("half", "bottom")
            if facing not in dir_vec:
                continue
            dx, dz = dir_vec[facing]
            shape = "straight"
            front = self.grid.get(x + dx, y, z + dz)
            if front.short_name.endswith("_stairs") and dict(front.props).get("half", "bottom") == half:
                if dict(front.props).get("facing") == left_of[facing]:
                    shape = "outer_left"
                elif dict(front.props).get("facing") == right_of[facing]:
                    shape = "outer_right"
            if shape == "straight":
                back = self.grid.get(x - dx, y, z - dz)
                if back.short_name.endswith("_stairs") and dict(back.props).get("half", "bottom") == half:
                    if dict(back.props).get("facing") == left_of[facing]:
                        shape = "inner_left"
                    elif dict(back.props).get("facing") == right_of[facing]:
                        shape = "inner_right"
            updates[(x, y, z)] = blk.with_props(shape=shape)
        self.grid.blocks.update(updates)

    def _is_classic_style(self) -> bool:
        st = str(self.bp.get("style", "")).lower().strip()
        return st not in ("minimalist", "brutalist", "modern", "scifi", "cyberpunk", "expressionist", "japanese")

    def _detail_2d_bbox(self, detail: Dict[str, Any]) -> Optional[Tuple[str, str, int, int, int, int]]:
        """Return (volume_id, wall, x0, z0, x1, z1) horizontal world footprint of a wall/chimney detail."""
        kind = str(detail.get("kind", ""))
        vid = str(detail.get("volume_id", ""))
        v = self.volumes.get(vid)
        if kind == "chimney":
            if "pos" not in detail:
                return None
            px, _py, pz = [int(c) for c in detail["pos"]]
            fp = str(detail.get("footprint", "1x1")).lower().strip()
            ch_axis = str(detail.get("axis", "x")).lower().strip()
            if fp == "2x2":
                x0, z0, x1, z1 = px, pz, px + 1, pz + 1
            elif fp == "3x2":
                fw, fd = (3, 2) if ch_axis == "x" else (2, 3)
                x0, z0, x1, z1 = px, pz, px + fw - 1, pz + fd - 1
            else:
                is_taper = bool(detail.get("tapered", "footprint" not in detail))
                x0, z0, x1, z1 = px, pz, px + (1 if is_taper else 0), pz
            wall = str(detail.get("wall", ""))
            if not wall and v:
                ox, _oy, oz = v["origin"]
                w, _h, d = v["size"]
                dists = {"north": abs(pz - oz), "south": abs(pz - (oz + d - 1)), "west": abs(px - ox), "east": abs(px - (ox + w - 1))}
                wall = min(dists, key=dists.get)
            return (vid, wall, x0, z0, x1, z1)
        if not v:
            return None
        ox, _oy, oz = v["origin"]
        w, _h, d = v["size"]
        wall = str(detail.get("wall", "south"))
        offset = int(detail.get("offset", 0))
        if kind == "balcony":
            bw = max(3, int(detail.get("width", 5)))
            if bw % 2 == 0:
                bw += 1
            bd = max(2, int(detail.get("depth", 3)))
            half = bw // 2
            u_lo, u_hi, d_lo, d_hi = -half, half, 0, bd
        elif kind == "porch":
            pw = int(detail.get("width", 5))
            pd = int(detail.get("depth", 3))
            half = pw // 2
            u_lo, u_hi, d_lo, d_hi = -half, half, 1, pd
        elif kind == "bay_window":
            bw = max(3, int(detail.get("width", 5)))
            if bw % 2 == 0:
                bw += 1
            half = bw // 2
            u_lo, u_hi, d_lo, d_hi = -half, half, 0, 2
        elif kind in ("fireplace", "sculpted_chimney"):
            u_lo, u_hi, d_lo, d_hi = -1, 1, 0, 2
        else:
            return None
        if wall == "north":
            cx_b = ox + w // 2 + offset
            return (vid, wall, cx_b + u_lo, oz - d_hi, cx_b + u_hi, oz - d_lo)
        if wall == "south":
            cx_b = ox + w // 2 + offset
            return (vid, wall, cx_b + u_lo, oz + d - 1 + d_lo, cx_b + u_hi, oz + d - 1 + d_hi)
        if wall == "west":
            cz_b = oz + d // 2 + offset
            return (vid, wall, ox - d_hi, cz_b + u_lo, ox - d_lo, cz_b + u_hi)
        cz_b = oz + d // 2 + offset
        return (vid, wall, ox + w - 1 + d_lo, cz_b + u_lo, ox + w - 1 + d_hi, cz_b + u_hi)

    def _collect_chimney_obstacles(self, details: List[Dict[str, Any]]) -> List[Tuple[str, str, int, int, int, int]]:
        obs: List[Tuple[str, str, int, int, int, int]] = []
        for d in details:
            if d.get("kind") in ("balcony", "porch", "bay_window"):
                bb = self._detail_2d_bbox(d)
                if bb is not None:
                    obs.append(bb)
        return obs

    def _box_conflicts_obstacles(
        self,
        vid: str,
        wall: str,
        x0: int,
        z0: int,
        x1: int,
        z1: int,
        obstacles: List[Tuple[str, str, int, int, int, int]],
        pad: int = 2,
    ) -> bool:
        v = self.volumes.get(vid)
        for ovid, owall, ox0, oz0, ox1, oz1 in obstacles:
            if (ox0 - pad <= x1 and x0 <= ox1 + pad) and (oz0 - pad <= z1 and z0 <= oz1 + pad):
                return True
            if wall and owall == wall:
                if ovid == vid:
                    return True
                ov = self.volumes.get(ovid)
                if v and ov:
                    vx0, _, vz0 = v["origin"]
                    vw, _, vd = v["size"]
                    vx1, vz1 = vx0 + vw - 1, vz0 + vd - 1
                    ovx0, _, ovz0 = ov["origin"]
                    ovw, _, ovd = ov["size"]
                    ovx1, ovz1 = ovx0 + ovw - 1, ovz0 + ovd - 1
                    if wall in ("north", "south"):
                        same_face = abs((vz0 if wall == "north" else vz1) - (ovz0 if wall == "north" else ovz1)) <= 1
                        x_ov = (ovx0 - pad <= vx1 and vx0 <= ovx1 + pad)
                        if same_face and x_ov:
                            return True
                    else:
                        same_face = abs((vx0 if wall == "west" else vx1) - (ovx0 if wall == "west" else ovx1)) <= 1
                        z_ov = (ovz0 - pad <= vz1 and vz0 <= ovz1 + pad)
                        if same_face and z_ov:
                            return True
        return False

    def _wall_has_door(self, vid: str, wall: str) -> bool:
        v = self.volumes.get(vid)
        if not v:
            return False
        for op in v.get("openings", []):
            if op.get("wall") == wall and op.get("kind") in ("door", "double_door", "archway"):
                return True
        return False

    def _resolve_chimney_conflicts(self, details: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Ensure chimney/fireplace/sculpted_chimney NEVER pierce a balcony, porch, or bay_window."""
        obstacles = self._collect_chimney_obstacles(details)
        self.chimney_relocations: List[Dict[str, Any]] = []
        if not obstacles:
            return list(details)
        opp_map = {"south": "north", "north": "south", "east": "west", "west": "east"}
        resolved: List[Dict[str, Any]] = []
        for raw in details:
            d = dict(raw)
            kind = d.get("kind")
            if kind in ("chimney", "fireplace", "sculpted_chimney"):
                bb = self._detail_2d_bbox(d)
                if bb is not None:
                    vid, wall, x0, z0, x1, z1 = bb
                    if self._box_conflicts_obstacles(vid, wall, x0, z0, x1, z1, obstacles, pad=2):
                        v = self.volumes.get(vid)
                        if v is None and self.volumes:
                            vid = sorted(self.volumes.keys())[0]
                            v = self.volumes[vid]
                        if v is not None:
                            ox, oy, oz = v["origin"]
                            w, _h, depth_z = v["size"]
                            cur_wall = wall or "north"
                            cand_walls = [opp_map.get(cur_wall, "north")] + [
                                cw for cw in ("north", "east", "west", "south")
                                if cw != cur_wall and cw != opp_map.get(cur_wall)
                            ]
                            placed = False
                            # Prefer non-door walls clear of adjacent volumes and >=3 blocks from obstacles
                            for allow_door in (False, True):
                                if placed:
                                    break
                                for cw in cand_walls:
                                    if not allow_door and self._wall_has_door(vid, cw):
                                        continue
                                    if kind in ("fireplace", "sculpted_chimney"):
                                        for off in (0, -2, 2, -3, 3):
                                            trial = dict(d, volume_id=vid, wall=cw, offset=off)
                                            tbb = self._detail_2d_bbox(trial)
                                            if tbb is None:
                                                continue
                                            tx0, tz0, tx1, tz1 = tbb[2], tbb[3], tbb[4], tbb[5]
                                            cx_t, cz_t = (tx0 + tx1) // 2, (tz0 + tz1) // 2
                                            if self._inside_other_volume(cx_t, oy + 2, cz_t, vid):
                                                continue
                                            if not self._box_conflicts_obstacles(vid, cw, tx0, tz0, tx1, tz1, obstacles, pad=2):
                                                self.chimney_relocations.append({"kind": kind, "from_wall": cur_wall, "to_wall": cw, "offset": off, "volume_id": vid})
                                                d = trial
                                                placed = True
                                                break
                                    else:
                                        _px, py, _pz = [int(c) for c in d["pos"]]
                                        if cw == "north":
                                            npos = [ox + w // 2, py, oz - 1]
                                        elif cw == "south":
                                            npos = [ox + w // 2, py, oz + depth_z]
                                        elif cw == "west":
                                            npos = [ox - 1, py, oz + depth_z // 2]
                                        else:
                                            npos = [ox + w, py, oz + depth_z // 2]
                                        trial = dict(d, volume_id=vid, wall=cw, pos=npos)
                                        tbb = self._detail_2d_bbox(trial)
                                        if tbb is None:
                                            continue
                                        tx0, tz0, tx1, tz1 = tbb[2], tbb[3], tbb[4], tbb[5]
                                        if self._inside_other_volume((tx0 + tx1) // 2, oy + 2, (tz0 + tz1) // 2, vid):
                                            continue
                                        if not self._box_conflicts_obstacles(vid, cw, tx0, tz0, tx1, tz1, obstacles, pad=2):
                                            self.chimney_relocations.append({"kind": kind, "from_wall": cur_wall, "to_wall": cw, "pos": npos, "volume_id": vid})
                                            d = trial
                                            placed = True
                                            break
                                    if placed:
                                        break
            resolved.append(d)
        return resolved

    def _polish_house_exterior(self, v: Dict[str, Any]) -> None:
        """Add clean ground-floor plinth apron (slabs/stairs, door-safe) and alternating corner stone quoins."""
        if not self._is_classic_style():
            return
        if v.get("shape", "box") != "box" or v.get("role") in ("empty", "porch", "tower"):
            return
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        min_oy = min((ov["origin"][1] for ov in self.volumes.values()), default=0)
        fh = int(v.get("foundation_height", 1))
        if w < 5 or d < 5:
            return

        # Collect doorway approach coordinates to keep steps & paths 100% clear
        door_clear: Set[Tuple[int, int]] = set()
        for op in v.get("openings", []):
            if op.get("kind") not in ("door", "double_door", "archway"):
                continue
            wall = op["wall"]
            off = int(op.get("offset", 0))
            dw = 2 if op["kind"] == "double_door" else max(1, int(op.get("width", 1)))
            if wall in ("north", "south"):
                c = ox + w // 2 + off
                fz = oz if wall == "north" else oz + d - 1
                dz = -1 if wall == "north" else 1
                su = c - (1 if dw == 2 else 0)
                for u in range(su - 1, su + dw + 1):
                    for dp in (0, 1, 2):
                        door_clear.add((u, fz + dp * dz))
            else:
                c = oz + d // 2 + off
                fx = ox if wall == "west" else ox + w - 1
                dx = -1 if wall == "west" else 1
                su = c - (1 if dw == 2 else 0)
                for u in range(su - 1, su + dw + 1):
                    for dp in (0, 1, 2):
                        door_clear.add((fx + dp * dx, u))

        sides = (
            [(x, oz - 1, "south") for x in range(ox, ox + w)]
            + [(x, oz + d, "north") for x in range(ox, ox + w)]
            + [(ox - 1, z, "east") for z in range(oz, oz + d)]
            + [(ox + w, z, "west") for z in range(oz, oz + d)]
        )

        # Upper-story belt/eave frieze corbels for crisp multi-story relief (clear of openings & roofs)
        if oy != min_oy:
            corbel_blk = Block.parse(self.pal.get("corbel", self.pal.get("roof_trim", "dark_oak_stairs")))
            shutter_blk = Block.parse(self.pal.get("shutter", "spruce_trapdoor"))
            belt_y = oy + h - 1
            if h >= 4:
                for ax, az, face_in in sides:
                    if (ax, az) in door_clear or self.grid.has(ax, belt_y, az) or self._inside_other_volume(ax, belt_y, az, v["id"]):
                        continue
                    if (ax + az) % 2 == 0:
                        self.grid.set(ax, belt_y, az, corbel_blk.with_props(facing=face_in, half="top"), "frame_roof")
                    else:
                        self.grid.set(ax, belt_y, az, shutter_blk.with_props(facing={"north": "south", "south": "north", "east": "west", "west": "east"}[face_in], half="top", open="false"), "frame_roof")
            return

        if fh < 1:
            return

        # 1. Decorative corner stone quoins on 1st floor (alternating deepslate_bricks / polished_deepslate)
        quoin_a = Block.parse("deepslate_bricks")
        quoin_b = Block.parse("polished_deepslate")
        quoin_top = oy + min(h - 1, 5)
        for cx, cz in ((ox, oz), (ox + w - 1, oz), (ox, oz + d - 1), (ox + w - 1, oz + d - 1)):
            for yy in range(oy, quoin_top):
                cur = self.grid.get(cx, yy, cz)
                if cur == AIR or any(k in cur.short_name for k in ("door", "glass", "campfire")):
                    continue
                if self._wall_inside_same_floor_interior(cx, yy, cz, v):
                    continue
                self.grid.set(cx, yy, cz, quoin_a if (yy - oy) % 2 == 0 else quoin_b, "frame_roof")

        # 2. Plinth apron / stepped base skirt around exterior foundation (never blocking doors!)
        found0 = str(self.pal.get("foundation", ["deepslate_bricks"])[0]).lower()
        use_ds = ("deepslate" in found0) or ("tuff" in found0) or ("blackstone" in found0)
        apron_slab = Block.parse("deepslate_brick_slab" if use_ds else "stone_brick_slab").with_props(type="bottom")
        apron_stair_base = Block.parse("deepslate_brick_stairs" if use_ds else "stone_brick_stairs")
        for ax, az, face_in in sides:
            if (ax, az) in door_clear:
                continue
            if self.grid.has(ax, oy, az) or self.grid.has(ax, oy + 1, az):
                continue
            if self._inside_other_volume(ax, oy, az, v["id"]) or self._inside_other_volume(ax, oy + 1, az, v["id"]):
                continue
            # Use stairs on alternating piers/corners and slabs between for crisp grounded relief
            blk_ap = apron_stair_base.with_props(facing=face_in, half="bottom") if ((ax + az) % 2 == 0) else apron_slab
            self.grid.set(ax, oy, az, blk_ap, "frame_roof")

        # 3. Crisp under-eave / top-belt frieze corbels & wall-trim pilasters along ground-floor facade
        corbel_blk = Block.parse(self.pal.get("corbel", self.pal.get("roof_trim", "dark_oak_stairs")))
        shutter_blk = Block.parse(self.pal.get("shutter", "spruce_trapdoor"))
        belt_y = oy + h - 1
        if h >= 5:
            for ax, az, face_in in sides:
                if (ax, az) in door_clear:
                    continue
                if self.grid.has(ax, belt_y, az) or self._inside_other_volume(ax, belt_y, az, v["id"]):
                    continue
                if (ax + az) % 2 == 0:
                    self.grid.set(ax, belt_y, az, corbel_blk.with_props(facing=face_in, half="top"), "frame_roof")
                else:
                    self.grid.set(ax, belt_y, az, shutter_blk.with_props(facing={"north": "south", "south": "north", "east": "west", "west": "east"}[face_in], half="top", open="false"), "frame_roof")

    def _build_detail(self, detail: Dict[str, Any]) -> None:
        if v14.build_v14_detail(self, detail, Block, AIR):
            return
        kind = detail["kind"]
        v = self.volumes.get(detail.get("volume_id", ""))

        if kind == "chimney":
            # Upgraded Zeeno-style chimney: 1x1 / 2x2 / 3x2 footprints, stair notches, optional cap, pot or campfire flue
            px, py, pz = detail["pos"]
            ch_h = int(detail.get("height", 12))
            footprint = str(detail.get("footprint", "1x1")).lower().strip()
            ch_axis = str(detail.get("axis", "x")).lower().strip()
            capped = bool(detail.get("capped", False))
            flue = str(detail.get("flue", "campfire")).lower().strip()
            smoke = bool(detail.get("smoke", flue == "campfire"))
            base_mat = detail.get("material", self.pal["chimney"])
            grad = [base_mat, "stone_bricks", "cobblestone", "andesite"] if "brick" in base_mat or "deepslate" in base_mat else [base_mat, "bricks", "granite"]
            wall_trim = Block.parse(self.pal.get("wall_trim", "deepslate_brick_wall"))
            st_trim = Block.parse(self.pal.get("roof_trim", "deepslate_brick_stairs"))
            sl_trim = Block.parse(self.pal.get("roof_trim_slab", "deepslate_brick_slab"))
            fence_c = Block.parse(self.pal.get("fence", "spruce_fence"))
            notch_st = Block.parse("cobblestone_stairs" if "stone" in base_mat or "brick" in base_mat else self.pal.get("roof_trim", "deepslate_brick_stairs"))
            taper_y = py + max(3, int(ch_h * 0.65))

            if footprint == "2x2":
                cells = [(px, pz), (px + 1, pz), (px, pz + 1), (px + 1, pz + 1)]
                for y in range(py, py + ch_h):
                    for cx_c, cz_c in cells:
                        b = self._pick_gradient(grad, cx_c, y, cz_c, py, py + ch_h)
                        if py + 2 <= y < py + ch_h - 2 and deterministic_hash(cx_c, y, cz_c, self.seed + 311) > 0.87:
                            f_d = "west" if cx_c == px else "east"
                            self.grid.set(cx_c, y, cz_c, notch_st.with_props(facing=f_d, half="bottom"), "frame_roof")
                        elif y == py + ch_h - 1:
                            self.grid.set(cx_c, y, cz_c, wall_trim, "frame_roof")
                        else:
                            self.grid.set(cx_c, y, cz_c, b, "frame_roof")
                top_y = py + ch_h
                flue_cells = [(px, pz)]
                if flue == "pot":
                    self.grid.set(px, top_y, pz, Block.parse("decorated_pot"), "accent")
                    self.grid.set(px + 1, top_y, pz + 1, Block.parse("decorated_pot"), "accent")
                elif smoke:
                    self.grid.set(px, top_y, pz, Block.parse("campfire").with_props(lit="true"), "accent")
                if capped:
                    for cx_c, cz_c in cells:
                        if not self.grid.has(cx_c, top_y, cz_c):
                            self.grid.set(cx_c, top_y, cz_c, fence_c, "frame_roof")
                        self.grid.set(cx_c, top_y + 1, cz_c, sl_trim.with_props(type="bottom"), "frame_roof")
                    # Ensure flue pots/fire are flanked properly by solid/fence posts
                    self.grid.set(px + 1, top_y, pz, fence_c, "frame_roof")
                    self.grid.set(px, top_y, pz + 1, fence_c, "frame_roof")
            elif footprint == "3x2":
                fw, fd = (3, 2) if ch_axis == "x" else (2, 3)
                base_cells = [(px + dx, pz + dz) for dx in range(fw) for dz in range(fd)]
                crown_cells = ([(px, pz), (px + 1, pz), (px + 2, pz)] if ch_axis == "x" else [(px, pz), (px, pz + 1), (px, pz + 2)])
                for y in range(py, py + ch_h):
                    if y < taper_y:
                        for cx_c, cz_c in base_cells:
                            if py + 2 <= y < taper_y - 1 and deterministic_hash(cx_c, y, cz_c, self.seed + 313) > 0.88:
                                f_d = "north" if cz_c == pz else "south"
                                self.grid.set(cx_c, y, cz_c, notch_st.with_props(facing=f_d, half="bottom"), "frame_roof")
                            else:
                                self.grid.set(cx_c, y, cz_c, self._pick_gradient(grad, cx_c, y, cz_c, py, py + ch_h), "frame_roof")
                    elif y == taper_y:
                        for cx_c, cz_c in base_cells:
                            if (cx_c, cz_c) in crown_cells:
                                self.grid.set(cx_c, y, cz_c, self._pick_gradient(grad, cx_c, y, cz_c, py, py + ch_h), "frame_roof")
                            else:
                                f_d = "north" if ch_axis == "x" else "west"
                                self.grid.set(cx_c, y, cz_c, st_trim.with_props(facing=f_d, half="bottom"), "frame_roof")
                    elif y == py + ch_h - 1:
                        for cx_c, cz_c in crown_cells:
                            self.grid.set(cx_c, y, cz_c, wall_trim, "frame_roof")
                    else:
                        for cx_c, cz_c in crown_cells:
                            self.grid.set(cx_c, y, cz_c, self._pick_gradient(grad, cx_c, y, cz_c, py, py + ch_h), "frame_roof")
                top_y = py + ch_h
                if flue == "pot":
                    self.grid.set(crown_cells[0][0], top_y, crown_cells[0][1], Block.parse("decorated_pot"), "accent")
                    self.grid.set(crown_cells[-1][0], top_y, crown_cells[-1][1], Block.parse("decorated_pot"), "accent")
                elif smoke:
                    mid_c = crown_cells[len(crown_cells) // 2]
                    self.grid.set(mid_c[0], top_y, mid_c[1], Block.parse("campfire").with_props(lit="true"), "accent")
                if capped:
                    for cx_c, cz_c in crown_cells:
                        if not self.grid.has(cx_c, top_y, cz_c):
                            self.grid.set(cx_c, top_y, cz_c, fence_c, "frame_roof")
                        self.grid.set(cx_c, top_y + 1, cz_c, sl_trim.with_props(type="bottom"), "frame_roof")
            else:
                # Default 1x1 chimney (optional taper when legacy blueprints omit footprint or request tapered)
                is_taper = bool(detail.get("tapered", "footprint" not in detail))
                for y in range(py, py + ch_h):
                    b1 = self._pick_gradient(grad, px, y, pz, py, py + ch_h)
                    if py + 2 <= y < py + ch_h - 2 and deterministic_hash(px, y, pz, self.seed + 317) > 0.86:
                        self.grid.set(px, y, pz, notch_st.with_props(facing="west", half="bottom"), "frame_roof")
                    elif y == py + ch_h - 1:
                        self.grid.set(px, y, pz, wall_trim, "frame_roof")
                    else:
                        self.grid.set(px, y, pz, b1, "frame_roof")
                    if is_taper:
                        if y < taper_y:
                            self.grid.set(px + 1, y, pz, self._pick_gradient(grad, px + 1, y, pz, py, py + ch_h), "frame_roof")
                        elif y == taper_y:
                            self.grid.set(px + 1, y, pz, st_trim.with_props(facing="west", half="bottom"), "frame_roof")
                top_y = py + ch_h
                if flue == "pot":
                    self.grid.set(px, top_y, pz, Block.parse("decorated_pot"), "accent")
                elif smoke:
                    self.grid.set(px, top_y, pz, Block.parse("campfire").with_props(lit="true"), "accent")
                    if not capped:
                        sh = Block.parse(self.pal["shutter"])
                        for dx, dz, f in [(0, -1, "north"), (0, 1, "south"), (-1, 0, "west"), (1, 0, "east")]:
                            self.grid.set(px + dx, top_y, pz + dz, sh.with_props(facing=f, open="true"), "accent")
                if is_taper:
                    self.grid.set(px + 1, taper_y + 1, pz, Block.parse(_pick_potted_plant(px + 1, taper_y + 1, pz, self.seed, self.bp.get("style", ""))), "accent")
                if capped:
                    # 6-connected collared cap over 1x1 flue
                    for dx, dz in ((1, 0), (-1, 0)):
                        self.grid.set(px + dx, top_y - 1, pz, sl_trim.with_props(type="top"), "frame_roof")
                        self.grid.set(px + dx, top_y, pz, fence_c, "frame_roof")
                        self.grid.set(px + dx, top_y + 1, pz, sl_trim.with_props(type="bottom"), "frame_roof")
                    self.grid.set(px, top_y + 1, pz, sl_trim.with_props(type="bottom"), "frame_roof")

        elif kind == "awning" and v:
            # Striped market/cafe/bakery awning with fence supports (all 4 walls)!
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            wall = detail.get("wall", "south")
            aw_w = int(detail.get("width", min((w if wall in ("north", "south") else d) - 2, 7)))
            aw_d = int(detail.get("depth", 2))
            y_top = oy + int(detail.get("y_offset", 4))
            cols = detail.get("colors") or [self.pal.get("accent", "white_wool"), self.pal.get("accent_alt", "red_wool")]
            c0, c1 = Block.parse(cols[0]), Block.parse(cols[1 % len(cols)])
            fence = Block.parse(self.pal.get("fence", "oak_fence"))
            if wall in ("south", "north"):
                cx = ox + w // 2 + int(detail.get("offset", 0))
                x0, x1 = cx - aw_w // 2, cx + aw_w // 2
                z_wall = (oz + d - 1) if wall == "south" else oz
                dz_out = 1 if wall == "south" else -1
                for i, x in enumerate(range(x0, x1 + 1)):
                    blk = c0 if i % 2 == 0 else c1
                    for step in range(1, aw_d + 1):
                        self.grid.set(x, y_top - (step - 1), z_wall + step * dz_out, blk, "accent")
                for px in (x0, x1):
                    for y in range(oy + 1, y_top - aw_d + 1):
                        self.grid.set(px, y, z_wall + aw_d * dz_out, fence, "frame_roof")
            elif wall in ("east", "west"):
                cz = oz + d // 2 + int(detail.get("offset", 0))
                z0, z1 = cz - aw_w // 2, cz + aw_w // 2
                x_wall = (ox + w - 1) if wall == "east" else ox
                dx_out = 1 if wall == "east" else -1
                for i, z in enumerate(range(z0, z1 + 1)):
                    blk = c0 if i % 2 == 0 else c1
                    for step in range(1, aw_d + 1):
                        self.grid.set(x_wall + step * dx_out, y_top - (step - 1), z, blk, "accent")
                for pz in (z0, z1):
                    for y in range(oy + 1, y_top - aw_d + 1):
                        self.grid.set(x_wall + aw_d * dx_out, y, pz, fence, "frame_roof")

        elif kind == "buttress" and v:
            # Stepped stone wall + inverted stair + slab buttresses along exterior wall (all 4 walls)
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            wall = detail.get("wall", "west")
            wall_blk = Block.parse(detail.get("material", self.pal.get("wall_trim", "stone_brick_wall")))
            stair_blk = Block.parse(self.pal["corbel"])
            found_blk = Block.parse(self.pal["foundation"][0])
            top_y = oy + max(3, h - 1)
            if wall in ("west", "east"):
                bx = ox - 2 if wall == "west" else ox + w + 1
                f_in = "east" if wall == "west" else "west"
                for pz in (oz + 1, oz + d - 2):
                    self.grid.set(bx, oy, pz, found_blk, "frame_roof")
                    for y in range(oy + 1, top_y):
                        self.grid.set(bx, y, pz, wall_blk, "frame_roof")
                    self.grid.set(bx, top_y, pz, stair_blk.with_props(facing=f_in, half="bottom"), "frame_roof")
            elif wall in ("north", "south"):
                bz = oz - 2 if wall == "north" else oz + d + 1
                f_in = "south" if wall == "north" else "north"
                for px in (ox + 1, ox + w - 2):
                    self.grid.set(px, oy, bz, found_blk, "frame_roof")
                    for y in range(oy + 1, top_y):
                        self.grid.set(px, y, bz, wall_blk, "frame_roof")
                    self.grid.set(px, top_y, bz, stair_blk.with_props(facing=f_in, half="bottom"), "frame_roof")

        elif kind == "lamp_post":
            px, py, pz = detail["pos"]
            wall_blk = Block.parse(self.pal.get("wall_trim", "stone_brick_wall"))
            fence = Block.parse(self.pal.get("fence", "oak_fence"))
            lantern = Block.parse(self.pal["light"]).with_props(hanging="true")
            self.grid.set(px, py, pz, wall_blk, "frame_roof")
            for y in range(py + 1, py + 4):
                self.grid.set(px, y, pz, fence, "frame_roof")
            self.grid.set(px + 1, py + 3, pz, fence, "frame_roof")
            self.grid.set(px + 1, py + 2, pz, lantern, "accent")

        elif kind == "vines_drape" and v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            leaves = Block.parse(self.pal["leaves"]).with_props(persistent="true")
            for cx, cz in [(ox - 1, oz - 1), (ox + w, oz - 1), (ox - 1, oz + d), (ox + w, oz + d)]:
                drape_len = 2 + int(deterministic_hash(cx, oy, cz, self.seed) * 3)
                for dy in range(drape_len):
                    yy = oy + h - dy
                    if not self.grid.has(cx, yy, cz):
                        self.grid.set(cx, yy, cz, leaves, "accent")

        elif kind == "crate_stack":
            px, py, pz = detail["pos"]
            self.grid.set(px, py, pz, Block.parse("barrel").with_props(facing="up"), "accent")
            self.grid.set(px + 1, py, pz, Block.parse("hay_block"), "accent")
            self.grid.set(px, py + 1, pz, Block.parse("barrel").with_props(facing="south"), "accent")
            self.grid.set(px + 1, py + 1, pz, Block.parse("lantern"), "accent")

        elif kind == "log_pile":
            px, py, pz = detail["pos"]
            log = Block.parse(self.pal["frame"]).with_props(axis="x")
            for dx in range(3):
                self.grid.set(px + dx, py, pz, log, "accent")
                self.grid.set(px + dx, py, pz + 1, log, "accent")
                if dx < 2:
                    self.grid.set(px + dx, py + 1, pz, log, "accent")

        elif kind == "chandelier" and v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            cx, cz = ox + w // 2, oz + d // 2
            self.grid.set(cx, oy + h - 1, cz, Block.parse("chain"), "accent")
            self.grid.set(cx, oy + h - 2, cz, Block.parse(self.pal["light"]).with_props(hanging="true"), "accent")

        elif kind == "porch" and v:
            # v17 High-clearance porch canopy (3 full blocks walk-in height, all 4 walls!)
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            wall = detail.get("wall", "south")
            pw, pd = int(detail.get("width", 5)), int(detail.get("depth", 3))
            offset = int(detail.get("offset", 0))
            half_pw = pw // 2
            floor_blk = Block.parse(self.pal["floor"])
            fence_blk = Block.parse(self.pal.get("fence", "spruce_fence"))
            roof_slab = Block.parse(self.pal["roof_trim_slab"])
            stair_blk = Block.parse(self.pal["roof_field"])
            lantern_up = Block.parse(self.pal["light"]).with_props(hanging="false")
            in_dir = {"south": "north", "north": "south", "east": "west", "west": "east"}.get(wall, "north")

            def _pcoord(u: int, yy: int, depth: int) -> Tuple[int, int, int]:
                if wall == "south":
                    return (ox + w // 2 + offset + u, yy, oz + d + depth)
                if wall == "north":
                    return (ox + w // 2 + offset + u, yy, oz - 1 - depth)
                if wall == "east":
                    return (ox + w + depth, yy, oz + d // 2 + offset + u)
                return (ox - 1 - depth, yy, oz + d // 2 + offset + u)

            for u in range(-half_pw, half_pw + 1):
                for depth in range(pd):
                    px, py, pz = _pcoord(u, oy, depth)
                    self.grid.set(px, py, pz, floor_blk, "wall")
                    self._stilt_support_cells[(px, pz)] = max(self._stilt_support_cells.get((px, pz), py), py)
                    for hy in (1, 2, 3):
                        if -half_pw < u < half_pw or depth < pd - 1:
                            hx, hy_p, hz = _pcoord(u, oy + hy, depth)
                            self.grid.set(hx, hy_p, hz, AIR)
                            self.stair_headroom.add((hx, hy_p, hz))
                            self.protected_walkways.add((hx, hy_p, hz))
                    canopy_y = oy + 5 - depth // 2
                    cx_r, cy_r, cz_r = _pcoord(u, canopy_y, depth)
                    self.grid.set(cx_r, cy_r, cz_r, roof_slab.with_props(type="bottom"), "frame_roof")
            for pu in (-half_pw, half_pw):
                for hy in range(1, 4):
                    self.grid.set(*_pcoord(pu, oy + hy, pd - 1), fence_blk, "frame_roof")
                if pd >= 2:
                    self.grid.set(*_pcoord(pu, oy + 1, pd - 2), fence_blk, "frame_roof")
                    self.grid.set(*_pcoord(pu, oy + 2, pd - 2), lantern_up, "accent")
            for u in range(-1, 2):
                sx, sy, sz = _pcoord(u, oy, pd)
                if not self.grid.has(sx, sy, sz):
                    self.grid.set(sx, sy, sz, stair_blk.with_props(facing=in_dir, half="bottom"), "frame_roof")

        elif kind in ("pipes", "copper_pipes") and v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            wall = detail.get("wall", "north")
            p0 = Block.parse(detail.get("material", "copper_block"))
            p1 = Block.parse("weathered_copper" if p0.short_name == "copper_block" else p0.short_name)
            rod = Block.parse("lightning_rod")
            if wall in ("north", "south"):
                pz = (oz - 1) if wall == "north" else (oz + d)
                for x in range(ox + 1, ox + w - 1):
                    self.grid.set(x, oy + 2, pz, p0 if x % 2 == 0 else p1, "accent")
                for y in range(oy + 2, oy + h + 3):
                    self.grid.set(ox + 2, y, pz, p0 if y % 2 == 0 else p1, "accent")
                self.grid.set(ox + 2, oy + h + 3, pz, rod.with_props(facing="up"), "accent")
            elif wall in ("west", "east"):
                px = (ox - 1) if wall == "west" else (ox + w)
                for z in range(oz + 1, oz + d - 1):
                    self.grid.set(px, oy + 3, z, p0 if z % 2 == 0 else p1, "accent")
                for y in range(oy + 1, oy + h + 2):
                    self.grid.set(px, y, oz + 2, p0 if y % 2 == 0 else p1, "accent")
                self.grid.set(px, oy + h + 2, oz + 2, rod.with_props(facing="up"), "accent")

        elif kind == "interior_stairs":
            px, py, pz = detail["pos"]
            facing = detail.get("facing", detail.get("wall", "east"))
            st_h = int(detail.get("height", 6))
            dvec = {"east": (1, 0), "west": (-1, 0), "south": (0, 1), "north": (0, -1)}
            dx, dz = dvec.get(facing, (1, 0))
            st = Block.parse(self._stair_material_name())
            floor_blk = Block.parse(self.pal.get("floor", "spruce_planks"))
            # Strictly clamp top step to target upper floor (never into ceiling or sky!)
            owner_v = next(
                (ov for ov in self.volumes.values()
                 if ov["origin"][0] <= px < ov["origin"][0] + ov["size"][0]
                 and ov["origin"][2] <= pz < ov["origin"][2] + ov["size"][2]
                 and ov["origin"][1] <= py < ov["origin"][1] + ov["size"][1]),
                None,
            )
            target_floor_y = None
            max_ceil_y = py + st_h + 2
            cap_y = None
            if owner_v is not None:
                o_oy = owner_v["origin"][1]
                o_h = owner_v["size"][1]
                upper_cands = [
                    ov for ov in self.volumes.values()
                    if ov["id"] != owner_v["id"]
                    and ov["origin"][1] > o_oy
                    and ov["origin"][1] <= o_oy + o_h + 2
                    and ov["origin"][0] < px + st_h * abs(dx) + 2
                    and ov["origin"][0] + ov["size"][0] > px - st_h * abs(dx) - 1
                    and ov["origin"][2] < pz + st_h * abs(dz) + 2
                    and ov["origin"][2] + ov["size"][2] > pz - st_h * abs(dz) - 1
                ]
                if upper_cands:
                    uv = min(upper_cands, key=lambda u: u["origin"][1])
                    target_floor_y = uv["origin"][1]
                    max_ceil_y = uv["origin"][1] + uv["size"][1] - 1
                    cap_y = uv["origin"][1] + uv["size"][1]
                    st_h = max(1, min(st_h, target_floor_y - py + 1))
                else:
                    target_floor_y = o_oy + o_h - 3
                    max_ceil_y = o_oy + o_h - 1
                    cap_y = o_oy + o_h
                    st_h = max(1, min(st_h, target_floor_y - py + 1))
            placed_treads: List[Tuple[int, int, int, str]] = []
            for i in range(st_h):
                sx, sy, sz = px + i * dx, py + i, pz + i * dz
                if target_floor_y is not None and sy > target_floor_y:
                    break
                self.grid.set(sx, sy, sz, st.with_props(facing=facing, half="bottom"), "frame_roof")
                placed_treads.append((sx, sy, sz, facing))
                self.stair_treads.add((sx, sy, sz))
                self.stair_headroom.discard((sx, sy, sz))
                self.protected_walkways.add((sx, sy, sz))
                self.protected_zones.add((sx, sy, sz))
                for hy in range(1, 4):
                    if sy + hy >= max_ceil_y:
                        continue
                    ph = (sx, sy + hy, sz)
                    if ph not in self.stair_treads:
                        self.grid.set(*ph, AIR)
                        self.stair_headroom.add(ph)
                        self.protected_zones.add(ph)
                        self.protected_walkways.add(ph)
                if cap_y is not None and self.grid.get(sx, cap_y, sz) == AIR:
                    self.grid.set(sx, cap_y, sz, floor_blk, "frame_roof")

            # Solid underside soffit: inverted opposite stair under each overhanging step (step_idx >= 1)
            opp_dir_i = {"east": "west", "west": "east", "south": "north", "north": "south"}
            floor_min_y = owner_v["origin"][1] if owner_v is not None else (py - 1)
            for step_idx, (sx, sy, sz, sface) in enumerate(placed_treads):
                if step_idx >= 1 and sy - 1 > floor_min_y:
                    under_pos = (sx, sy - 1, sz)
                    if self.grid.get(*under_pos) == AIR and under_pos not in self.stair_treads:
                        self.grid.set(
                            sx, sy - 1, sz,
                            st.with_props(facing=opp_dir_i.get(sface, "west"), half="top"),
                            "frame_roof",
                        )
                        self.stair_treads.add(under_pos)
                        self.stair_headroom.discard(under_pos)
                        self.protected_zones.add(under_pos)

        elif kind == "landscaping" and v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            bp_info = _biome_profile(self.bp.get("biome", "plains"))
            bush_b = Block.parse(bp_info["bush"])
            if bush_b.short_name.endswith("_leaves"):
                bush_b = bush_b.with_props(persistent="true")
            path = Block.parse(bp_info["path"])
            for bx, bz in [(ox - 2, oz - 1), (ox - 2, oz), (ox - 1, oz - 2), (ox + w + 1, oz + d), (ox - 2, oz + d - 1)]:
                if not self.grid.has(bx, oy, bz):
                    self.grid.set(bx, oy, bz, bush_b, "accent")
                    if bp_info["bush"].endswith("_leaves") and deterministic_hash(bx, oy, bz, self.seed) > 0.4:
                        self.grid.set(bx, oy + 1, bz, bush_b, "accent")
            cx = ox + w // 2
            for z in range(oz + d + 2, oz + d + 7):
                for x in range(cx - 1, cx + 2):
                    if not self.grid.has(x, oy, z):
                        self.grid.set(x, oy, z, path, "accent")

        elif kind in ("fireplace", "sculpted_chimney") and v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            wall = detail.get("wall", "north")
            ch_h = int(detail.get("height", h + 12))
            stone_grad = detail.get("stone_gradient") or ["cobblestone", "andesite", "stone_bricks"]
            wall_trim = Block.parse("cobblestone_wall")
            st_blk = Block.parse("cobblestone_stairs")
            offset = int(detail.get("offset", 0))
            in_dir = {"north": "south", "south": "north", "west": "east", "east": "west"}.get(wall, "south")

            def _fcoord(u: int, yy: int, depth_out: int) -> Tuple[int, int, int]:
                if wall == "north":
                    return (ox + w // 2 + offset + u, yy, oz - depth_out)
                if wall == "south":
                    return (ox + w // 2 + offset + u, yy, oz + d - 1 + depth_out)
                if wall == "west":
                    return (ox - depth_out, yy, oz + d // 2 + offset + u)
                return (ox + w - 1 + depth_out, yy, oz + d // 2 + offset + u)

            # Broad 3x2 stone base tapering to 2x2 shaft
            for du in (-1, 0, 1):
                for yy in range(oy, oy + 5):
                    p1 = _fcoord(du, yy, 1)
                    b = self._pick_gradient(stone_grad, p1[0], p1[1], p1[2], oy, oy + ch_h)
                    self.grid.set(*p1, b, "frame_roof")
                    if yy < oy + 3:
                        self.grid.set(*_fcoord(du, yy, 2), b, "frame_roof")
                    if abs(du) == 1 or yy == oy + 3 or yy == oy:
                        self.grid.set(*_fcoord(du, yy, 0), b, "frame_roof")
                        self.grid.set(*_fcoord(du, yy, -1), b, "frame_roof")
            # Stepped shoulder stairs
            for du in (-1, 0, 1):
                self.grid.set(*_fcoord(du, oy + 3, 2), st_blk.with_props(facing=in_dir, half="bottom"), "frame_roof")
            # Firebox
            self.grid.set(*_fcoord(0, oy + 1, 0), Block.parse("campfire").with_props(lit="true"), "accent")
            self.grid.set(*_fcoord(0, oy + 2, 0), AIR)
            self.grid.set(*_fcoord(0, oy + 1, -1), Block.parse("iron_bars"), "accent")
            self.grid.set(*_fcoord(0, oy + 2, -1), AIR)
            self.protected_walkways.add(_fcoord(0, oy + 1, -2))
            # Tall textured 2x2 chimney shaft
            for yy in range(oy + 5, oy + ch_h):
                for du in (0, 1):
                    for d_out in (1, 2):
                        pp = _fcoord(du, yy, d_out)
                        b = self._pick_gradient(stone_grad, pp[0], pp[1], pp[2], oy, oy + ch_h)
                        self.grid.set(*pp, b, "frame_roof")
            # Sculpted crown + lit campfire
            top_y = oy + ch_h
            for du, d_out in [(0, 1), (1, 1), (0, 2), (1, 2)]:
                self.grid.set(*_fcoord(du, top_y, d_out), wall_trim, "frame_roof")
            if detail.get("smoke", True):
                self.grid.set(*_fcoord(0, top_y, 1), Block.parse("campfire").with_props(lit="true"), "accent")

        elif kind == "pergola" and v:
            # Side wooden pergola/trellis with hanging lanterns, barrels & lush leaves (like Mossveil Cottage!)
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            wall = detail.get("wall", "west")
            pw = int(detail.get("width", 5))
            pd = int(detail.get("depth", 4))
            fence = Block.parse(self.pal.get("fence", "spruce_fence"))
            slab = Block.parse(self.pal.get("roof_trim_slab", "spruce_slab"))
            trap = Block.parse(self.pal.get("shutter", "spruce_trapdoor")).with_props(half="top", open="false")
            leaves = Block.parse(self.pal.get("leaves", "azalea_leaves")).with_props(persistent="true")
            lantern = Block.parse(self.pal["light"]).with_props(hanging="true")
            if wall in ("west", "east"):
                cz = oz + d // 2
                z0, z1 = cz - pw // 2, cz + pw // 2
                x_start = ox - pd - 1 if wall == "west" else ox + w + 1
                x_end = ox - 1 if wall == "west" else ox + w + pd + 1
                col_x = x_start if wall == "west" else x_end - 1
                for pz in (z0, z1):
                    for yy in range(oy, oy + 4):
                        self.grid.set(col_x, yy, pz, fence, "frame_roof")
                for xx in range(x_start, x_end):
                    for zz in range(z0, z1 + 1):
                        if (xx - x_start) % 2 == 0 or zz in (z0, z1):
                            self.grid.set(xx, oy + 4, zz, slab.with_props(type="bottom"), "frame_roof")
                        else:
                            self.grid.set(xx, oy + 4, zz, trap, "frame_roof")
                        if deterministic_hash(xx, oy + 5, zz, self.seed + 41) > 0.58:
                            self.grid.set(xx, oy + 5, zz, leaves, "accent")
                self.grid.set(col_x, oy + 3, cz, lantern, "accent")
                self.grid.set(col_x + (1 if wall == "west" else -1), oy + 1, z0 + 1, Block.parse("barrel").with_props(facing="up"), "accent")
                self.grid.set(col_x + (1 if wall == "west" else -1), oy + 1, z0 + 2, Block.parse("hay_block"), "accent")

        elif kind == "multi_chandelier" and v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            cx, cz = ox + w // 2, oz + d // 2
            fence = Block.parse(self.pal.get("fence", "spruce_fence"))
            lantern = Block.parse(self.pal["light"]).with_props(hanging="true")
            hub_y = oy + h - 2 if h >= 6 else oy + h - 1
            if h >= 6:
                self.grid.set(cx, oy + h - 1, cz, Block.parse("chain"), "accent")
            self.grid.set(cx, hub_y, cz, fence, "accent")
            for dx, dz in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
                self.grid.set(cx + dx, hub_y, cz + dz, fence, "accent")
                self.grid.set(cx + dx, hub_y - 1, cz + dz, lantern, "accent")

        elif kind in ("roof_moss", "cascading_foliage"):
            # Lush organic moss & azalea waterfalls draping across roofs and spilling over eaves!
            moss = Block.parse("moss_block")
            moss_c = Block.parse("moss_carpet")
            azalea = Block.parse("azalea_leaves").with_props(persistent="true")
            flow_az = Block.parse("flowering_azalea_leaves").with_props(persistent="true")
            oak_l = Block.parse("oak_leaves").with_props(persistent="true")
            min_x, min_y, min_z, max_x, max_y, max_z = self.grid.bounds()
            # Find exposed top roof blocks
            exposed = []
            def _is_inside_any_room(xx: int, yy: int, zz: int) -> bool:
                for ov in self.volumes.values():
                    vox, voy, voz = ov["origin"]
                    vw, vh, vd = ov["size"]
                    if vox < xx < vox + vw - 1 and voy <= yy < voy + vh and voz < zz < voz + vd - 1:
                        return True
                return False

            for (x, y, z), blk in list(self.grid.blocks.items()):
                if y < min_y + 7 or self.grid.has(x, y + 1, z):
                    continue
                if not any(k in blk.short_name for k in ("stairs", "slab", "tiles", "bricks")):
                    continue
                if (x, y, z) in self.protected_walkways or (x, y + 1, z) in self.protected_walkways:
                    continue
                if _is_inside_any_room(x, y, z) or _is_inside_any_room(x, y + 1, z):
                    continue
                # Must be truly sky-exposed (no solid roof above within 6 blocks)
                if any(self.grid.has(x, y + dy, z) for dy in range(1, 7)):
                    continue
                exposed.append((x, y, z))
            for (x, y, z) in exposed:
                # Broad coherent organic patches (3x3 cluster)
                cl = deterministic_hash(x // 3, y // 4, z // 3, self.seed + 77)
                fn = deterministic_hash(x, y, z, self.seed + 91)
                if cl > 0.69 and fn > 0.30:
                    cur = self.grid.get(x, y, z)
                    leaf_pick = flow_az if fn > 0.85 else (azalea if fn > 0.50 else oak_l)
                    if not ("stairs" in cur.short_name or "slab" in cur.short_name):
                        self.grid.set(x, y, z, moss, "accent")
                        if fn > 0.55:
                            self.grid.set(x, y + 1, z, leaf_pick, "accent")
                    else:
                        self.grid.set(x, y + 1, z, moss_c if fn < 0.62 else leaf_pick, "accent")
                    # Cascade down over eaves!
                    if kind == "cascading_foliage" and fn > 0.72:
                        for dx, dz in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
                            if not self.grid.has(x + dx, y, z + dz) and not self.grid.has(x + dx, y - 1, z + dz):
                                drop = 2 + int(fn * 4)
                                for dy in range(drop):
                                    if y - dy > min_y + 1 and not self.grid.has(x + dx, y - dy, z + dz):
                                        self.grid.set(x + dx, y - dy, z + dz, leaf_pick, "accent")
                                break

        elif kind == "terrain_base":
            # Organic rounded showcase plinth adapted to blueprint biome
            min_x, min_y, min_z, max_x, max_y, max_z = self.grid.bounds()
            cx, cz = (min_x + max_x) / 2.0, (min_z + max_z) / 2.0
            rx, rz = (max_x - min_x) / 2.0 + 3.8, (max_z - min_z) / 2.0 + 3.8
            bp_info = _biome_profile(self.bp.get("biome", "plains"))
            base_b = Block.parse(bp_info["base"])
            alt_b = Block.parse(bp_info["alt"])
            patch_b = Block.parse(bp_info["patch"])
            rock_b = Block.parse(bp_info["rock"])
            bush_b = Block.parse(bp_info["bush"])
            if bush_b.short_name.endswith("_leaves"):
                bush_b = bush_b.with_props(persistent="true")
            bush_alt_b = Block.parse(bp_info["bush_alt"])
            if bush_alt_b.short_name.endswith("_leaves"):
                bush_alt_b = bush_alt_b.with_props(persistent="true")
            flowers = [Block.parse(fl) for fl in bp_info["flowers"]]
            for x in range(min_x - 4, max_x + 5):
                for z in range(min_z - 4, max_z + 5):
                    n = (deterministic_hash(x // 2, 0, z // 2, self.seed + 5) - 0.5) * 0.25
                    d_norm = math.sqrt(((x - cx) / rx) ** 2 + ((z - cz) / rz) ** 2) + n
                    if d_norm <= 1.0:
                        if not self.grid.has(x, min_y, z):
                            hv = deterministic_hash(x, min_y, z, self.seed + 11)
                            blk = alt_b if hv > 0.76 else (patch_b if hv < 0.14 else base_b)
                            self.grid.set(x, min_y, z, blk, "wall")
                        # Lush edge bushes & biome flora
                        if 0.76 < d_norm <= 0.96 and not self.grid.has(x, min_y + 1, z):
                            bh = deterministic_hash(x, min_y + 1, z, self.seed + 23)
                            if bh > 0.80:
                                self.grid.set(x, min_y + 1, z, bush_alt_b if bh > 0.90 else bush_b, "accent")
                                if bh > 0.92 and bp_info["bush"].endswith("_leaves"):
                                    self.grid.set(x, min_y + 2, z, bush_b, "accent")
                            elif bh < 0.08:
                                self.grid.set(x, min_y + 1, z, rock_b, "accent")
                            elif 0.45 < bh < 0.54 and flowers:
                                self.grid.set(x, min_y + 1, z, flowers[(x + z) % len(flowers)], "accent")

        elif kind == "stone_path" and v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            cx = ox + w // 2
            path_pool = ["dirt_path", "coarse_dirt", "cobblestone", "gravel"]
            leaves = Block.parse(self.pal.get("leaves", "azalea_leaves")).with_props(persistent="true")
            pebble = Block.parse("stone_button").with_props(face="floor", facing="north")
            start_z = oz + d + 2
            for i in range(7):
                z = start_z + i
                curve = int(round(math.sin(i * 0.55) * 1.1))
                for dx in (-1, 0, 1):
                    x = cx + curve + dx
                    hv = deterministic_hash(x, oy, z, self.seed + 13)
                    blk = Block.parse(path_pool[int(hv * len(path_pool)) % len(path_pool)])
                    self.grid.set(x, oy, z, blk, "accent")
                    if blk.short_name in ("cobblestone", "coarse_dirt", "gravel") and hv > 0.82 and not self.grid.has(x, oy + 1, z):
                        self.grid.set(x, oy + 1, z, pebble, "accent")
                for side_dx in (-2, 2):
                    ex = cx + curve + side_dx
                    eh = deterministic_hash(ex, oy, z, self.seed + 55)
                    if eh > 0.65 and not self.grid.has(ex, oy + 1, z):
                        if not self.grid.has(ex, oy, z):
                            self.grid.set(ex, oy, z, Block.parse("grass_block"), "accent")
                        self.grid.set(ex, oy + 1, z, leaves if eh > 0.82 else Block.parse("poppy" if i % 2 == 0 else "dandelion"), "accent")

        elif kind == "exterior_stairs" and v:
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            wall = detail.get("wall", "east")
            st = Block.parse(self.pal["roof_field"])
            wall_blk = Block.parse(self.pal.get("wall_trim", "stone_brick_wall"))
            steps_n = min(5, h)
            if wall == "east":
                sx = ox + w + 1
                for i in range(steps_n):
                    self.grid.set(sx, oy + i, oz + 1 + i, st.with_props(facing="south", half="bottom"), "frame_roof")
                    self.grid.set(sx + 1, oy + i, oz + 1 + i, wall_blk, "frame_roof")
            elif wall == "west":
                sx = ox - 2
                for i in range(steps_n):
                    self.grid.set(sx, oy + i, oz + 1 + i, st.with_props(facing="south", half="bottom"), "frame_roof")
                    self.grid.set(sx - 1, oy + i, oz + 1 + i, wall_blk, "frame_roof")
            elif wall == "south":
                sz = oz + d + 1
                for i in range(steps_n):
                    self.grid.set(ox + 1 + i, oy + i, sz, st.with_props(facing="east", half="bottom"), "frame_roof")
                    self.grid.set(ox + 1 + i, oy + i, sz + 1, wall_blk, "frame_roof")
            elif wall == "north":
                sz = oz - 2
                for i in range(steps_n):
                    self.grid.set(ox + 1 + i, oy + i, sz, st.with_props(facing="east", half="bottom"), "frame_roof")
                    self.grid.set(ox + 1 + i, oy + i, sz - 1, wall_blk, "frame_roof")

        elif kind == "stilt_deck":
            px, py, pz = [int(c) for c in detail.get("pos", [0, 0, 0])]
            dw = max(2, int(detail.get("width", 6)))
            dd = max(2, int(detail.get("depth", 4)))
            railing = bool(detail.get("railing", True))
            lanterns = bool(detail.get("lanterns", True))
            floor_sn = str(self.pal.get("floor", "spruce_planks")).replace("minecraft:", "")
            main_wood = floor_sn[:-7] if floor_sn.endswith("_planks") else "spruce"
            if main_wood not in ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "bamboo"):
                main_wood = "spruce"
            trim_wood = "dark_oak" if main_wood != "dark_oak" else "spruce"
            deck_a = Block.parse(f"{main_wood}_planks")
            deck_b = Block.parse(f"{trim_wood}_planks")
            fence_blk = Block.parse(f"{main_wood}_fence")
            post_blk = Block.parse(f"stripped_{main_wood}_log[axis=y]")
            lantern_blk = Block.parse("lantern[hanging=false]")

            def _adjacent_to_volume(xx: int, zz: int) -> bool:
                for ov in self.volumes.values():
                    vx0, _vy0, vz0 = int(ov["origin"][0]), int(ov["origin"][1]), int(ov["origin"][2])
                    vw, _vh, vd = int(ov["size"][0]), int(ov["size"][1]), int(ov["size"][2])
                    for ddx, ddz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        if vx0 <= xx + ddx < vx0 + vw and vz0 <= zz + ddz < vz0 + vd:
                            return True
                return False

            x0, x1 = px, px + dw - 1
            z0, z1 = pz, pz + dd - 1
            for x in range(x0, x1 + 1):
                for z in range(z0, z1 + 1):
                    on_edge = x in (x0, x1) or z in (z0, z1)
                    self.grid.set(x, py, z, deck_b if on_edge else deck_a, "frame_roof" if on_edge else "wall")
                    self._stilt_support_cells[(x, z)] = max(self._stilt_support_cells.get((x, z), py), py)
                    for hy in (1, 2, 3):
                        if not on_edge:
                            self.grid.set(x, py + hy, z, AIR)
                            self.stair_headroom.add((x, py + hy, z))
                    self.protected_walkways.add((x, py + 1, z))

            # Keep outer corners as mooring posts; add bolted wooden fascia trapdoors along outer pier rim
            fascia_blk = Block.parse(f"{trim_wood}_trapdoor")
            for x in range(x0, x1 + 1):
                for (rz, fdir) in ((z0 - 1, "north"), (z1 + 1, "south")):
                    if not self.grid.has(x, py, rz) and not _adjacent_to_volume(x, rz) and (x, rz) not in self._stilt_support_cells:
                        self.grid.set(x, py, rz, fascia_blk.with_props(facing=fdir, half="top", open="true"), "frame_roof")
            for z in range(z0, z1 + 1):
                for (rx, fdir) in ((x0 - 1, "west"), (x1 + 1, "east")):
                    if not self.grid.has(rx, py, z) and not _adjacent_to_volume(rx, z) and (rx, z) not in self._stilt_support_cells:
                        self.grid.set(rx, py, z, fascia_blk.with_props(facing=fdir, half="top", open="true"), "frame_roof")
            outer_corners = [(x0, z0), (x1, z0), (x0, z1), (x1, z1)]
            if railing:
                mid_x = (x0 + x1) // 2
                mid_z = (z0 + z1) // 2
                for x in range(x0, x1 + 1):
                    for z in range(z0, z1 + 1):
                        if not (x in (x0, x1) or z in (z0, z1)):
                            continue
                        if _adjacent_to_volume(x, z):
                            continue
                        # Leave a small boarding opening on the outer edge midpoint if deck is wide enough
                        if (x, z) not in outer_corners and (
                            (dw >= 5 and z == z1 and x == mid_x) or (dd >= 5 and x == x1 and z == mid_z)
                        ):
                            continue
                        self.grid.set(x, py + 1, z, fence_blk, "frame_roof")
                        if not self.grid.has(x, py + 2, z) and (x, z) not in outer_corners:
                            self.grid.set(x, py + 2, z, Block.parse(f"{main_wood}_trapdoor[half=bottom,open=false]"), "frame_roof")

            for (cx_p, cz_p) in outer_corners:
                if _adjacent_to_volume(cx_p, cz_p):
                    continue
                if lanterns:
                    self.grid.set(cx_p, py + 1, cz_p, post_blk, "frame_roof")
                    self.grid.set(cx_p, py + 2, cz_p, post_blk, "frame_roof")
                    self.grid.set(cx_p, py + 3, cz_p, lantern_blk, "accent")

            if not self._is_water_mode and py > 0:
                for (cx_p, cz_p) in outer_corners:
                    for sy in range(0, py):
                        self.grid.set(cx_p, sy, cz_p, post_blk, "frame_roof")

        elif kind == "moored_boat":
            if self._is_water_mode:
                self._pending_moored_boats.append(dict(detail))
            else:
                self._build_moored_boat(detail)

    def _furnish_volume(self, v: Dict[str, Any]) -> None:
        if v14.furnish_volume_smart(self, v, Block, AIR):
            return
        role = v.get("role", "empty")
        if role in ("empty", "porch"):
            return
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        y, cx, cz = oy + 1, ox + w // 2, oz + d // 2
        for x in range(ox + 2, ox + w - 2):
            self.protected_walkways.add((x, y, cz))
        for z in range(oz + 2, oz + d - 2):
            self.protected_walkways.add((cx, y, z))

        def place(x: int, yy: int, z: int, blk: Block) -> None:
            if (x, y, z) not in self.protected_walkways and not self.grid.has(x, yy, z):
                self.grid.set(x, yy, z, blk, "accent")

        if role in ("tavern", "bakery", "shop", "main_hall"):
            for x in range(ox + 2, ox + w - 2):
                place(x, y, oz + 1, Block.parse("barrel").with_props(facing="south"))
                place(x, y + 1, oz + 1, Block.parse("oak_slab").with_props(type="bottom"))
            place(ox + 2, y, oz + d - 3, Block.parse("oak_fence"))
            place(ox + 2, y + 1, oz + d - 3, Block.parse("white_carpet"))
        elif role == "forge":
            place(ox + 2, y, oz + 1, Block.parse("blast_furnace").with_props(facing="south", lit="true"))
            place(ox + 3, y, oz + 1, Block.parse("blast_furnace").with_props(facing="south", lit="true"))
            place(ox + w - 2, y, oz + 2, Block.parse("anvil").with_props(facing="west"))
        elif role == "living_room":
            sofa = Block.parse("spruce_stairs")
            for sx in range(ox + 2, min(ox + 5, ox + w - 2)):
                place(sx, y, oz + d - 2, sofa.with_props(facing="south", half="bottom"))
            for sz in range(oz + d - 4, oz + d - 1):
                place(ox + 2, y, sz, sofa.with_props(facing="west", half="bottom"))
            for rx in range(cx - 1, cx + 2):
                for rz in range(cz - 1, cz + 2):
                    if not self.grid.has(rx, y, rz):
                        self.grid.set(rx, y, rz, Block.parse("red_carpet" if (rx == cx and rz == cz) else "brown_carpet"), "accent")
            for bx in range(ox + w - 4, ox + w - 1):
                place(bx, y, oz + 1, Block.parse("bookshelf"))
                place(bx, y + 1, oz + 1, Block.parse("bookshelf"))
        elif role == "library":
            for bx in range(ox + 2, ox + w - 2):
                if abs(bx - cx) > 1:
                    place(bx, y, oz + 1, Block.parse("bookshelf"))
                    place(bx, y + 1, oz + 1, Block.parse("bookshelf"))
                    if h >= 5:
                        place(bx, y + 2, oz + 1, Block.parse("bookshelf"))
            place(cx, y, cz, Block.parse("lectern").with_props(facing="south"))
            for rx in range(cx - 2, cx + 3):
                for rz in range(cz - 1, cz + 2):
                    if not self.grid.has(rx, y, rz):
                        self.grid.set(rx, y, rz, Block.parse("red_carpet"), "accent")
        elif role == "kitchen":
            place(ox + 2, y, oz + 1, Block.parse("smoker").with_props(facing="south", lit="true"))
            place(ox + 3, y, oz + 1, Block.parse("furnace").with_props(facing="south", lit="true"))
            place(ox + 4, y, oz + 1, Block.parse("cauldron"))
            for bx in range(ox + 5, min(ox + 8, ox + w - 2)):
                place(bx, y, oz + 1, Block.parse("barrel").with_props(facing="up"))
        elif role == "storage":
            for bx in range(ox + 2, ox + w - 2):
                place(bx, y, oz + 1, Block.parse("barrel").with_props(facing="south"))
                place(bx, y + 1, oz + 1, Block.parse("barrel").with_props(facing="south"))
        elif role == "tower":
            place(ox + 1, y, oz + 1, Block.parse("barrel").with_props(facing="up"))
            place(ox + w - 2, y, oz + 1, Block.parse("crafting_table"))
        elif role == "bedroom":
            place(ox + 2, y, oz + 1, Block.parse("red_bed").with_props(facing="north", part="head"))
            place(ox + 2, y, oz + 2, Block.parse("red_bed").with_props(facing="north", part="foot"))
            for rx in range(cx - 1, cx + 2):
                for rz in range(cz - 1, cz + 2):
                    if not self.grid.has(rx, y, rz):
                        self.grid.set(rx, y, rz, Block.parse("red_carpet"), "accent")

    def _compute_light_bfs(self) -> Dict[Tuple[int, int, int], int]:
        min_x, min_y, min_z, max_x, max_y, max_z = self.grid.bounds()
        light: Dict[Tuple[int, int, int], int] = {}
        q: deque = deque()
        for pos, blk in self.grid.blocks.items():
            lvl = LIGHT_EMISSION.get(blk.short_name, 0)
            if lvl > 0:
                light[pos] = lvl
                q.append((pos[0], pos[1], pos[2], lvl))
        while q:
            x, y, z, lvl = q.popleft()
            if lvl <= 1:
                continue
            nl = lvl - 1
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nx, ny, nz = x + dx, y + dy, z + dz
                if not (min_x <= nx <= max_x and min_y <= ny <= max_y and min_z <= nz <= max_z):
                    continue
                if light.get((nx, ny, nz), 0) >= nl:
                    continue
                nb = self.grid.get(nx, ny, nz)
                sn = nb.short_name
                if nb != AIR and not any(k in sn for k in ("glass", "carpet", "lantern", "torch", "fence", "slab", "stairs", "door", "rod", "chain", "button")):
                    continue
                light[(nx, ny, nz)] = nl
                q.append((nx, ny, nz, nl))
        return light

    def _solve_lighting(self) -> None:
        """2-Phase Architectural Lighting: (1) edge/corner detail candles & lanterns, (2) symmetric ceiling or under-carpet base light."""
        style_low = str(self.bp.get("style", "")).lower().strip()
        is_modern = style_low in ("cyberpunk", "scifi", "sci-fi", "expressionist", "modern", "brutalist", "minimalist")
        soul_roles = {"alchemy_lab", "wizard_parlor", "enchanting_study"}

        def _light_blk(role: str, hanging: bool) -> Block:
            if is_modern:
                return Block.parse(self.pal.get("light", "sea_lantern"))
            if role in soul_roles and bool(self.bp.get("soul_magic_lights", True)):
                return Block.parse("soul_lantern").with_props(hanging="true" if hanging else "false")
            base = Block.parse(self.pal.get("light", "lantern"))
            if base.short_name in ("lantern", "soul_lantern"):
                return base.with_props(hanging="true" if hanging else "false")
            return base

        # Phase 1: Detail lighting (respect existing emitters; add 1-4 grounded candles/lanterns along edges/corners)
        self.light_map = self._compute_light_bfs()
        for v in self.volumes.values():
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            role = str(v.get("role", "empty")).lower().strip()
            if role in ("empty", "porch"):
                continue
            y_fl = oy + 1
            dark_cells = [
                (x, z) for x in range(ox + 1, ox + w - 1) for z in range(oz + 1, oz + d - 1)
                if (not self.grid.has(x, y_fl, z) or "carpet" in self.grid.get(x, y_fl, z).short_name)
                and self.light_map.get((x, y_fl, z), 0) < 8
            ]
            if not dark_cells:
                continue
            # Prefer corners and perimeter shelves/barrels so walkways stay clear
            corners = [
                (ox + 1, oz + 1), (ox + w - 2, oz + 1),
                (ox + 1, oz + d - 2), (ox + w - 2, oz + d - 2),
                (ox + 2, oz + 1), (ox + w - 3, oz + 1),
                (ox + 2, oz + d - 2), (ox + w - 3, oz + d - 2),
            ]
            added_p1 = 0
            for cx_l, cz_l in corners:
                if added_p1 >= 4:
                    break
                if (cx_l, y_fl, cz_l) in self.protected_walkways:
                    continue
                if self.light_map.get((cx_l, y_fl, cz_l), 0) >= 8:
                    continue
                if not self.grid.has(cx_l, y_fl, cz_l) and self._is_solid_full_block(self.grid.get(cx_l, oy, cz_l)):
                    use_candle = (not is_modern) and (added_p1 % 2 == 1) and role not in soul_roles
                    blk = Block.parse("candle").with_props(candles="2", lit="true") if use_candle else _light_blk(role, hanging=False)
                    self.grid.set(cx_l, y_fl, cz_l, blk, "accent")
                    self.dark_spots_fixed += 1
                    added_p1 += 1
                elif self.grid.has(cx_l, y_fl, cz_l) and not self.grid.has(cx_l, y_fl + 1, cz_l):
                    top_sn = self.grid.get(cx_l, y_fl, cz_l).short_name
                    if any(k in top_sn for k in ("barrel", "slab", "bookshelf", "crafting_table", "chest")):
                        self.grid.set(cx_l, y_fl + 1, cz_l, _light_blk(role, hanging=False), "accent")
                        self.dark_spots_fixed += 1
                        added_p1 += 1
            if added_p1 > 0:
                self.light_map = self._compute_light_bfs()

        # Phase 2: Base symmetric lighting (hidden froglight under carpets first, then symmetric ceiling anchors)
        self.light_map = self._compute_light_bfs()
        for v in self.volumes.values():
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            role = str(v.get("role", "empty")).lower().strip()
            if role in ("empty", "porch"):
                continue
            y_fl = oy + 1
            ceil_y = oy + h - 1
            # 2a. Tuck hidden ochre_froglight / sea_lantern under existing carpets in dark spots
            for x in range(ox + 1, ox + w - 1):
                for z in range(oz + 1, oz + d - 1):
                    if self.light_map.get((x, y_fl, z), 0) < 8 and self.grid.get(x, y_fl, z).short_name.endswith("_carpet"):
                        hl = Block.parse("sea_lantern" if is_modern else "ochre_froglight")
                        if self.grid.get(x, oy, z).short_name != hl.short_name:
                            self.grid.set(x, oy, z, hl, "accent")
                            self.dark_spots_fixed += 1
            self.light_map = self._compute_light_bfs()
            still_dark = [
                (x, z) for x in range(ox + 1, ox + w - 1) for z in range(oz + 1, oz + d - 1)
                if (not self.grid.has(x, y_fl, z) or "carpet" in self.grid.get(x, y_fl, z).short_name)
                and self.light_map.get((x, y_fl, z), 0) < 8
            ]
            if not still_dark:
                continue
            # 2b. Symmetric ceiling anchors (1 centered, or 2 symmetric quarter-points for long spans >= 11)
            cx_v, cz_v = ox + w // 2, oz + d // 2
            if w >= 11 and w >= d:
                anchors = [(ox + w // 3, cz_v), (ox + (2 * w) // 3, cz_v)]
            elif d >= 11:
                anchors = [(cx_v, oz + d // 3), (cx_v, oz + (2 * d) // 3)]
            else:
                anchors = [(cx_v, cz_v)]
            for ax, az in anchors:
                if (ax, ceil_y, az) in self.stair_headroom or (ax, ceil_y - 1, az) in self.stair_headroom:
                    continue
                target_y = (ceil_y - 1) if h >= 6 else ceil_y
                if target_y < ceil_y and not self.grid.has(ax, ceil_y, az):
                    self.grid.set(ax, ceil_y, az, Block.parse("chain"), "accent")
                if not self.grid.has(ax, target_y, az):
                    self.grid.set(ax, target_y, az, _light_blk(role, hanging=True), "accent")
                    self.dark_spots_fixed += 1
            self.light_map = self._compute_light_bfs()
            # 2c. Final sweep for any stubborn recessed alcove behind partitions: grounded corner lantern (max 4 per volume)
            rem_added = 0
            for _ in range(4):
                worst_pt, worst_lv = None, 8
                for x in range(ox + 1, ox + w - 1):
                    for z in range(oz + 1, oz + d - 1):
                        if (x, y_fl, z) in self.protected_walkways:
                            continue
                        if self.grid.has(x, y_fl, z):
                            continue
                        if not self._is_solid_full_block(self.grid.get(x, oy, z)):
                            continue
                        lv = self.light_map.get((x, y_fl, z), 0)
                        if lv < worst_lv:
                            worst_lv, worst_pt = lv, (x, z)
                if worst_pt is None:
                    break
                wx, wz = worst_pt
                self.grid.set(wx, y_fl, wz, _light_blk(role, hanging=False), "accent")
                self.dark_spots_fixed += 1
                rem_added += 1
                self.light_map = self._compute_light_bfs()
            if rem_added == 0:
                continue
        self.light_map = self._compute_light_bfs()


    def _is_solid_full_block(self, blk: Block) -> bool:
        if blk == AIR:
            return False
        sn = blk.short_name
        non_full = (
            "_button", "_carpet", "lantern", "torch", "poppy", "dandelion", "_pane",
            "iron_bars", "chain", "_fence", "_wall", "_door", "_trapdoor", "_stairs",
            "_slab", "campfire", "lightning_rod", "_bed", "flower_pot", "potted_", "dirt_path",
            "lectern", "anvil", "grindstone", "banner", "fence_gate", "decorated_pot", "candle",
        )
        return not any(tok in sn for tok in non_full)

    def _validate_and_fix_block_states(self) -> None:
        """Pass 9: Strict BlockStateValidator - zero inverted buttons, floating props, or broken multi-block states."""
        dir_vec = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
        fixed = 0
        removed = 0
        for (x, y, z), blk in list(self.grid.blocks.items()):
            sn = blk.short_name
            props = dict(blk.props)
            if sn.endswith("_button"):
                face = props.get("face", "wall")
                if face == "wall":
                    facing = props.get("facing", "north")
                    dx, dz = dir_vec.get(facing, (0, -1))
                    if not self._is_solid_full_block(self.grid.get(x - dx, y, z - dz)):
                        reoriented = False
                        for cand_f, (cdx, cdz) in dir_vec.items():
                            if self._is_solid_full_block(self.grid.get(x - cdx, y, z - cdz)):
                                self.grid.set(x, y, z, blk.with_props(face="wall", facing=cand_f), "accent")
                                fixed += 1
                                reoriented = True
                                break
                        if not reoriented:
                            self.grid.set(x, y, z, AIR)
                            removed += 1
                elif face == "floor":
                    if not self._is_solid_full_block(self.grid.get(x, y - 1, z)):
                        self.grid.set(x, y, z, AIR)
                        removed += 1
                elif face == "ceiling":
                    if not self._is_solid_full_block(self.grid.get(x, y + 1, z)):
                        self.grid.set(x, y, z, AIR)
                        removed += 1
            elif sn in ("lantern", "soul_lantern"):
                hanging = props.get("hanging", "false") == "true"
                above, below = self.grid.get(x, y + 1, z), self.grid.get(x, y - 1, z)
                if hanging:
                    if above == AIR or "button" in above.short_name or "carpet" in above.short_name:
                        if below != AIR and "carpet" not in below.short_name and "button" not in below.short_name:
                            self.grid.set(x, y, z, blk.with_props(hanging="false"), "accent")
                            fixed += 1
                        else:
                            self.grid.set(x, y, z, AIR)
                            removed += 1
                else:
                    if below == AIR or "button" in below.short_name or "carpet" in below.short_name:
                        if above != AIR and "carpet" not in above.short_name:
                            self.grid.set(x, y, z, blk.with_props(hanging="true"), "accent")
                            fixed += 1
                        else:
                            self.grid.set(x, y, z, AIR)
                            removed += 1
            elif sn.endswith("_carpet"):
                below = self.grid.get(x, y - 1, z)
                if below == AIR or any(k in below.short_name for k in ("carpet", "button", "poppy", "dandelion")):
                    self.grid.set(x, y, z, AIR)
                    removed += 1
            elif sn in ("poppy", "dandelion", "cornflower", "allium", "azure_bluet", "oxeye_daisy", "blue_orchid"):
                if self.grid.get(x, y - 1, z).short_name not in ("dirt", "grass_block", "coarse_dirt", "moss_block", "podzol"):
                    self.grid.set(x, y, z, AIR)
                    removed += 1
            elif sn.endswith("_door"):
                half = props.get("half", "lower")
                if half == "lower":
                    if not self._is_solid_full_block(self.grid.get(x, y - 1, z)):
                        self.grid.set(x, y - 1, z, Block.parse(self.pal["floor"]), "wall")
                        fixed += 1
                    above = self.grid.get(x, y + 1, z)
                    if not (above.short_name == sn and dict(above.props).get("half") == "upper"):
                        self.grid.set(x, y + 1, z, blk.with_props(half="upper"), "accent")
                        fixed += 1
                elif half == "upper":
                    below = self.grid.get(x, y - 1, z)
                    if not (below.short_name == sn and dict(below.props).get("half") == "lower"):
                        self.grid.set(x, y, z, AIR)
                        removed += 1
            elif sn.endswith("_bed"):
                part, facing = props.get("part", "foot"), props.get("facing", "north")
                dx, dz = dir_vec.get(facing, (0, -1))
                px, pz = (x + dx, z + dz) if part == "foot" else (x - dx, z - dz)
                partner = self.grid.get(px, y, pz)
                if not (partner.short_name == sn and dict(partner.props).get("part") == ("head" if part == "foot" else "foot")):
                    self.grid.set(x, y, z, AIR)
                    removed += 1
        self.validation_stats = {"errors_fixed": fixed, "floating_removed": removed, "status": "CLEAN"}

    def compute_indoor_walkability(self) -> Dict[str, Any]:
        """Real 3D 2-block-tall BFS from exterior doors across all ground-floor & upper-floor rooms."""
        if not self.grid.blocks:
            return {"indoor_walkability_pct": 0.0, "reachable_rooms": 0, "total_rooms": 0, "rooms": {}}
        min_x, min_y, min_z, max_x, max_y, max_z = self.grid.bounds()
        full_bounds = (min_x - 1, min_y, min_z - 1, max_x + 1, max_y + 2, max_z + 1)
        door_seeds: List[Tuple[int, int, int]] = []
        dvec = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
        for (x, y, z), blk in self.grid.blocks.items():
            if blk.short_name.endswith("_door") and dict(blk.props).get("half", "lower") == "lower":
                door_seeds.append((x, y, z))
                fx, fz = dvec.get(dict(blk.props).get("facing", "south"), (0, 1))
                door_seeds.append((x + fx, y, z + fz))
                door_seeds.append((x - fx, y, z - fz))
        # Use lowest-level doors as primary exterior entry seeds; fallback to all doors
        if door_seeds:
            min_door_y = min(p[1] for p in door_seeds)
            entry_seeds = [p for p in door_seeds if p[1] <= min_door_y + 1]
        else:
            entry_seeds = []
        visited = self._walk_bfs_from(entry_seeds, full_bounds)
        rooms_status: Dict[str, str] = {}
        ok_cnt = 0
        tot_cnt = 0
        for vid, v in self.volumes.items():
            if v.get("role") in ("empty", "porch"):
                continue
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            tot_cnt += 1
            interior_pts = self._volume_interior_cells(v)
            reached = any((x, oy + 1, z) in visited for (x, z) in interior_pts)
            if not reached and v.get("role") == "tower":
                reached = any(
                    (x, yy, z) in visited
                    for (x, z) in interior_pts
                    for yy in range(oy + 1, min(oy + h, oy + 8))
                )
            rooms_status[vid] = "reachable" if reached else "unreachable"
            if reached:
                ok_cnt += 1
        pct = round(100.0 * ok_cnt / max(1, tot_cnt), 1)
        return {
            "indoor_walkability_pct": pct,
            "reachable_rooms": ok_cnt,
            "total_rooms": tot_cnt,
            "rooms": rooms_status,
        }

    def audit(self, allowed_patterns: Optional[List[str]] = None) -> Dict[str, Any]:
        """Compute Forma-style quantitative scene telemetry (60-30-10 balance, value contrast, lighting)."""
        norm, offset = self.grid.normalized()
        _, _, _, mx, my, mz = norm.bounds()
        total = max(1, len(norm.blocks))
        rc = {"wall": 0, "frame_roof": 0, "accent": 0}
        for r in norm.roles.values():
            rc[r] = rc.get(r, 0) + 1
        wall_pct = round(100.0 * rc["wall"] / total, 1)
        fr_pct = round(100.0 * rc["frame_roof"] / total, 1)
        acc_pct = round(100.0 * rc["accent"] / total, 1)

        wall_v = block_hsv(self.pal["wall_gradient"][len(self.pal["wall_gradient"]) // 2])[2]
        frame_v = block_hsv(self.pal["frame"])[2]
        roof_v = block_hsv(self.pal["roof_field"])[2]
        c_wf = round(abs(wall_v - frame_v), 2)
        c_wr = round(abs(wall_v - roof_v), 2)
        walk_report = self.compute_indoor_walkability()

        min_light = 15
        dark_rem = 0
        for v in self.volumes.values():
            ox, oy, oz = v["origin"]
            w, h, d = v["size"]
            for x in range(ox + 1, ox + w - 1):
                for z in range(oz + 1, oz + d - 1):
                    if not self.grid.has(x, oy + 1, z):
                        lv = self.light_map.get((x, oy + 1, z), 0)
                        min_light = min(min_light, lv)
                        if lv < 8:
                            dark_rem += 1

        warnings = []
        if c_wf < 0.22:
            warnings.append(f"Low wall-to-frame value contrast ({c_wf} < 0.22): darken frame or lighten walls.")
        if c_wr < 0.15:
            warnings.append(f"Low wall-to-roof value contrast ({c_wr} < 0.15): pick a more distinct roof tone.")
        if acc_pct > 25.0:
            warnings.append(f"High accent ratio ({acc_pct}%): consider simplifying micro-details for cleaner readability.")
        if dark_rem > 0:
            warnings.append(f"{dark_rem} interior floor tiles remain below light_level 8.")

        return {
            "name": self.bp.get("name"),
            "dimensions": [mx + 1, my + 1, mz + 1],
            "world_origin_offset": list(offset),
            "total_blocks": len(norm.blocks),
            "volumes": len(self.volumes),
            "color_balance_60_30_10": {"wall_pct": wall_pct, "frame_and_roof_pct": fr_pct, "accent_pct": acc_pct},
            "value_contrast": {"wall_vs_frame": c_wf, "wall_vs_roof": c_wr},
            "lighting_audit": {"min_interior_light": min_light, "dark_spots_remaining": dark_rem, "auto_lights_added": self.dark_spots_fixed},
            "block_state_validation": self.validation_stats,
            "derived_block_states": getattr(self, "derived_state_stats", {}),
            "indoor_walkability_pct": walk_report["indoor_walkability_pct"],
            "indoor_walkability": walk_report,
            "survival_qa": v5.run_survival_qa(self, allowed_patterns=allowed_patterns),
            "warnings": warnings,
        }


# ---------------------------------------------------------------------------
# 4. Pure-Python NBT Writer/Reader + Exporters (.litematic, .schem, .nbt, .mcfunction)
# ---------------------------------------------------------------------------

TAG_END, TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG = 0, 1, 2, 3, 4
TAG_FLOAT, TAG_DOUBLE, TAG_BYTE_ARRAY, TAG_STRING = 5, 6, 7, 8
TAG_LIST, TAG_COMPOUND, TAG_INT_ARRAY, TAG_LONG_ARRAY = 9, 10, 11, 12


class NBTWriter:
    def __init__(self) -> None:
        self.buf = io.BytesIO()

    def _str(self, s: str) -> None:
        b = s.encode("utf-8")
        self.buf.write(struct.pack(">H", len(b)))
        self.buf.write(b)

    def _hdr(self, t: int, name: Optional[str]) -> None:
        if name is not None:
            self.buf.write(struct.pack(">B", t))
            self._str(name)

    def write_byte(self, name: Optional[str], v: int) -> None:
        self._hdr(TAG_BYTE, name); self.buf.write(struct.pack(">b", v))

    def write_short(self, name: Optional[str], v: int) -> None:
        self._hdr(TAG_SHORT, name); self.buf.write(struct.pack(">h", v))

    def write_int(self, name: Optional[str], v: int) -> None:
        self._hdr(TAG_INT, name); self.buf.write(struct.pack(">i", v))

    def write_long(self, name: Optional[str], v: int) -> None:
        self._hdr(TAG_LONG, name); self.buf.write(struct.pack(">q", v))

    def write_float(self, name: Optional[str], v: float) -> None:
        self._hdr(TAG_FLOAT, name); self.buf.write(struct.pack(">f", v))

    def write_double(self, name: Optional[str], v: float) -> None:
        self._hdr(TAG_DOUBLE, name); self.buf.write(struct.pack(">d", v))

    def write_string(self, name: Optional[str], v: str) -> None:
        self._hdr(TAG_STRING, name); self._str(v)

    def write_byte_array(self, name: Optional[str], data: bytes) -> None:
        self._hdr(TAG_BYTE_ARRAY, name); self.buf.write(struct.pack(">i", len(data))); self.buf.write(data)

    def write_int_array(self, name: Optional[str], vals: List[int]) -> None:
        self._hdr(TAG_INT_ARRAY, name); self.buf.write(struct.pack(">i", len(vals)))
        for v in vals:
            self.buf.write(struct.pack(">i", int(v)))

    def write_long_array(self, name: Optional[str], longs: List[int]) -> None:
        self._hdr(TAG_LONG_ARRAY, name); self.buf.write(struct.pack(">i", len(longs)))
        for v in longs:
            if v >= (1 << 63):
                v -= (1 << 64)
            self.buf.write(struct.pack(">q", v))

    def write_any(self, name: Optional[str], val: Any) -> None:
        if isinstance(val, bool):
            self.write_byte(name, 1 if val else 0)
        elif isinstance(val, int):
            if -2147483648 <= val <= 2147483647:
                self.write_int(name, val)
            else:
                self.write_long(name, val)
        elif isinstance(val, float):
            self.write_double(name, val)
        elif isinstance(val, str):
            self.write_string(name, val)
        elif isinstance(val, (bytes, bytearray)):
            self.write_byte_array(name, bytes(val))
        elif isinstance(val, dict):
            self.start_compound(name)
            for k, v in val.items():
                self.write_any(str(k), v)
            self.end_compound()
        elif isinstance(val, (list, tuple)):
            if not val:
                self.start_list(name, TAG_END, 0)
                return
            first = val[0]
            if isinstance(first, bool):
                et = TAG_BYTE
            elif isinstance(first, int):
                et = TAG_INT
            elif isinstance(first, float):
                et = TAG_DOUBLE
            elif isinstance(first, str):
                et = TAG_STRING
            elif isinstance(first, dict):
                et = TAG_COMPOUND
            elif isinstance(first, (list, tuple)):
                et = TAG_LIST
            else:
                et = TAG_STRING
            self.start_list(name, et, len(val))
            for item in val:
                if et == TAG_STRING and not isinstance(item, str):
                    self.write_any(None, str(item))
                else:
                    self.write_any(None, item)
        else:
            self.write_string(name, str(val))

    def start_compound(self, name: Optional[str]) -> None:
        self._hdr(TAG_COMPOUND, name)

    def end_compound(self) -> None:
        self.buf.write(b"\x00")

    def start_list(self, name: Optional[str], et: int, length: int) -> None:
        self._hdr(TAG_LIST, name); self.buf.write(struct.pack(">Bi", et, length))

    def to_gzip_bytes(self) -> bytes:
        return gzip.compress(self.buf.getvalue())


class NBTReader:
    def __init__(self, data: bytes) -> None:
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        self.buf = io.BytesIO(data)

    def _str(self) -> str:
        n = struct.unpack(">H", self.buf.read(2))[0]
        return self.buf.read(n).decode("utf-8", errors="replace")

    def read_root(self) -> Tuple[str, Dict[str, Any]]:
        t = struct.unpack(">B", self.buf.read(1))[0]
        assert t == TAG_COMPOUND
        return self._str(), self._read_payload(TAG_COMPOUND)

    def _read_payload(self, t: int) -> Any:
        if t == TAG_BYTE: return struct.unpack(">b", self.buf.read(1))[0]
        if t == TAG_SHORT: return struct.unpack(">h", self.buf.read(2))[0]
        if t == TAG_INT: return struct.unpack(">i", self.buf.read(4))[0]
        if t == TAG_LONG: return struct.unpack(">q", self.buf.read(8))[0]
        if t == TAG_FLOAT: return struct.unpack(">f", self.buf.read(4))[0]
        if t == TAG_DOUBLE: return struct.unpack(">d", self.buf.read(8))[0]
        if t == TAG_BYTE_ARRAY: return self.buf.read(struct.unpack(">i", self.buf.read(4))[0])
        if t == TAG_STRING: return self._str()
        if t == TAG_LIST:
            et, n = struct.unpack(">Bi", self.buf.read(5))
            return [self._read_payload(et) for _ in range(n)]
        if t == TAG_COMPOUND:
            out = {}
            while True:
                ct = struct.unpack(">B", self.buf.read(1))[0]
                if ct == TAG_END: break
                k = self._str()
                out[k] = self._read_payload(ct)
            return out
        if t == TAG_INT_ARRAY:
            n = struct.unpack(">i", self.buf.read(4))[0]
            return list(struct.unpack(f">{n}i", self.buf.read(4 * n)))
        if t == TAG_LONG_ARRAY:
            n = struct.unpack(">i", self.buf.read(4))[0]
            return list(struct.unpack(f">{n}q", self.buf.read(8 * n)))
        raise ValueError(t)


def _build_palette(grid: VoxelGrid) -> Tuple[List[Block], Dict[Block, int]]:
    pal, pm = [AIR], {AIR: 0}
    for blk in grid.blocks.values():
        if blk not in pm:
            pm[blk] = len(pal); pal.append(blk)
    return pal, pm


def export_litematic(grid: VoxelGrid, name: str, author: str, out_path: str) -> None:
    norm, _ = grid.normalized()
    _, _, _, mx, my, mz = norm.bounds()
    w, h, l = mx + 1, my + 1, mz + 1
    pal, pm = _build_palette(norm)
    bits = max(2, (len(pal) - 1).bit_length())
    longs = [0] * ((w * h * l * bits + 63) // 64)
    mask = (1 << bits) - 1
    for y in range(h):
        for z in range(l):
            for x in range(w):
                idx = pm[norm.get(x, y, z)]
                if idx == 0: continue
                bp = ((y * l + z) * w + x) * bits
                li, bo = bp >> 6, bp & 63
                longs[li] |= ((idx & mask) << bo) & ((1 << 64) - 1)
                if bo + bits > 64:
                    longs[li + 1] |= (idx & mask) >> (64 - bo)
    now_ms = int(time.time() * 1000)
    nbt = NBTWriter()
    nbt.start_compound("")
    nbt.write_int("MinecraftDataVersion", 3953); nbt.write_int("Version", 6); nbt.write_int("SubVersion", 1)
    nbt.start_compound("Metadata")
    nbt.write_string("Author", author); nbt.write_string("Description", "Minecraft Architect v4")
    nbt.start_compound("EnclosingSize"); nbt.write_int("x", w); nbt.write_int("y", h); nbt.write_int("z", l); nbt.end_compound()
    nbt.write_string("Name", name); nbt.write_int("RegionCount", 1); nbt.write_long("TimeCreated", now_ms)
    nbt.write_long("TimeModified", now_ms); nbt.write_int("TotalBlocks", len(norm.blocks)); nbt.write_int("TotalVolume", w * h * l)
    nbt.end_compound()
    nbt.start_compound("Regions"); nbt.start_compound(name)
    nbt.start_compound("Position"); nbt.write_int("x", 0); nbt.write_int("y", 0); nbt.write_int("z", 0); nbt.end_compound()
    nbt.start_compound("Size"); nbt.write_int("x", w); nbt.write_int("y", h); nbt.write_int("z", l); nbt.end_compound()
    nbt.start_list("BlockStatePalette", TAG_COMPOUND, len(pal))
    for blk in pal:
        nbt.write_string("Name", blk.name)
        if blk.props:
            nbt.start_compound("Properties")
            for k, val in blk.props: nbt.write_string(k, val)
            nbt.end_compound()
        nbt.end_compound()
    nbt.write_long_array("BlockStates", longs)
    nbt.start_list("Entities", TAG_COMPOUND, 0)
    be_items = sorted(getattr(norm, "block_entities", {}).items())
    nbt.start_list("TileEntities", TAG_COMPOUND, len(be_items))
    for (bx, by, bz), be in be_items:
        nbt.write_string("id", be.get("id", ""))
        nbt.write_int("x", bx)
        nbt.write_int("y", by)
        nbt.write_int("z", bz)
        for dk, dv in (be.get("data") or {}).items():
            if dk not in ("id", "x", "y", "z"):
                nbt.write_any(str(dk), dv)
        nbt.end_compound()
    for empty_list in ("PendingBlockTicks", "PendingFluidTicks"):
        nbt.start_list(empty_list, TAG_COMPOUND, 0)
    nbt.end_compound(); nbt.end_compound(); nbt.end_compound()
    with open(out_path, "wb") as f: f.write(nbt.to_gzip_bytes())


def export_schem(
    grid: VoxelGrid,
    name: str,
    author: str,
    out_path: str,
    version: int = 3,
    offset: Tuple[int, int, int] = (0, 0, 0),
) -> None:
    ox, oy, oz = int(offset[0]), int(offset[1]), int(offset[2])
    if version == 3:
        v5.export_schem_v3(grid, name, author, out_path, NBTWriter, _build_palette, offset=(ox, oy, oz))
        return
    norm, _ = grid.normalized()
    _, _, _, mx, my, mz = norm.bounds()
    w, h, l = mx + 1, my + 1, mz + 1
    pal, pm = _build_palette(norm)
    bd = bytearray()
    for y in range(h):
        for z in range(l):
            for x in range(w):
                idx = pm[norm.get(x, y, z)]
                while idx >= 0x80:
                    bd.append((idx & 0x7F) | 0x80); idx >>= 7
                bd.append(idx)
    nbt = NBTWriter()
    nbt.start_compound("Schematic")
    nbt.write_int("Version", 2); nbt.write_int("DataVersion", 3953)
    nbt.write_short("Width", w); nbt.write_short("Height", h); nbt.write_short("Length", l); nbt.write_int("PaletteMax", len(pal))
    nbt.write_int_array("Offset", [ox, oy, oz])
    nbt.start_compound("Metadata"); nbt.write_string("Name", name); nbt.write_string("Author", author)
    nbt.write_int("WEOffsetX", ox); nbt.write_int("WEOffsetY", oy); nbt.write_int("WEOffsetZ", oz); nbt.end_compound()
    nbt.start_compound("Palette")
    for i, blk in enumerate(pal): nbt.write_int(blk.to_string(), i)
    nbt.end_compound()
    nbt.write_byte_array("BlockData", bytes(bd))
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
    with open(out_path, "wb") as f: f.write(nbt.to_gzip_bytes())


def export_structure_nbt(grid: VoxelGrid, out_path: str, use_structure_void: bool = False) -> None:
    norm, _ = grid.normalized()
    _, _, _, mx, my, mz = norm.bounds()
    w, h, l = mx + 1, my + 1, mz + 1
    pal, pm = _build_palette(norm)
    be_map = getattr(norm, "block_entities", {})
    nbt = NBTWriter()
    nbt.start_compound(""); nbt.write_int("DataVersion", 3953)
    nbt.start_list("size", TAG_INT, 3); nbt.write_int(None, w); nbt.write_int(None, h); nbt.write_int(None, l)
    if use_structure_void:
        from collections import deque
        sv_blk = Block("minecraft:structure_void")
        if sv_blk not in pm:
            pm[sv_blk] = len(pal)
            pal.append(sv_blk)
        air_names = ("air", "cave_air", "void_air")

        def _is_empty(px: int, py: int, pz: int) -> bool:
            b = norm.blocks.get((px, py, pz))
            return b is None or b.short_name in air_names

        exterior_air = set()
        q = deque()
        for y in range(h):
            for z in range(l):
                for x in range(w):
                    if x in (0, w - 1) or y in (0, h - 1) or z in (0, l - 1):
                        if _is_empty(x, y, z):
                            pos = (x, y, z)
                            if pos not in exterior_air:
                                exterior_air.add(pos)
                                q.append(pos)
        while q:
            cx, cy, cz = q.popleft()
            for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                nx, ny, nz = cx + dx, cy + dy, cz + dz
                if 0 <= nx < w and 0 <= ny < h and 0 <= nz < l:
                    npos = (nx, ny, nz)
                    if npos not in exterior_air and _is_empty(nx, ny, nz):
                        exterior_air.add(npos)
                        q.append(npos)

        nbt.start_list("palette", TAG_COMPOUND, len(pal))
        for blk in pal:
            nbt.write_string("Name", blk.name)
            if blk.props:
                nbt.start_compound("Properties")
                for k, val in blk.props: nbt.write_string(k, val)
                nbt.end_compound()
            nbt.end_compound()

        sv_idx = pm[sv_blk]
        air_idx = pm[AIR]
        nbt.start_list("blocks", TAG_COMPOUND, w * h * l)
        for y in range(h):
            for z in range(l):
                for x in range(w):
                    pos = (x, y, z)
                    blk = norm.blocks.get(pos)
                    if blk is not None and blk.short_name not in air_names:
                        state = pm[blk]
                        be = be_map.get(pos)
                    elif pos in exterior_air:
                        state = sv_idx
                        be = None
                    else:
                        state = air_idx
                        be = None
                    nbt.start_list("pos", TAG_INT, 3); nbt.write_int(None, x); nbt.write_int(None, y); nbt.write_int(None, z)
                    nbt.write_int("state", state)
                    if be:
                        nbt.start_compound("nbt")
                        nbt.write_string("id", be.get("id", ""))
                        for dk, dv in (be.get("data") or {}).items():
                            if dk != "id":
                                nbt.write_any(str(dk), dv)
                        nbt.end_compound()
                    nbt.end_compound()
        nbt.start_list("entities", TAG_COMPOUND, 0); nbt.end_compound()
        with open(out_path, "wb") as f: f.write(nbt.to_gzip_bytes())
        return

    nbt.start_list("palette", TAG_COMPOUND, len(pal))
    for blk in pal:
        nbt.write_string("Name", blk.name)
        if blk.props:
            nbt.start_compound("Properties")
            for k, val in blk.props: nbt.write_string(k, val)
            nbt.end_compound()
        nbt.end_compound()
    items = sorted(norm.blocks.items())
    nbt.start_list("blocks", TAG_COMPOUND, len(items))
    for (x, y, z), blk in items:
        nbt.start_list("pos", TAG_INT, 3); nbt.write_int(None, x); nbt.write_int(None, y); nbt.write_int(None, z)
        nbt.write_int("state", pm[blk])
        be = be_map.get((x, y, z))
        if be:
            nbt.start_compound("nbt")
            nbt.write_string("id", be.get("id", ""))
            for dk, dv in (be.get("data") or {}).items():
                if dk != "id":
                    nbt.write_any(str(dk), dv)
            nbt.end_compound()
        nbt.end_compound()
    nbt.start_list("entities", TAG_COMPOUND, 0); nbt.end_compound()
    with open(out_path, "wb") as f: f.write(nbt.to_gzip_bytes())


def export_mcfunction(grid: VoxelGrid, out_path: str) -> None:
    norm, _ = grid.normalized()
    lines = ["# Generated by Minecraft Architect v4"]
    for (x, y, z), blk in sorted(norm.blocks.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][0])):
        lines.append(f"setblock ~{x} ~{y} ~{z} {blk.to_string()}")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# 5. Full-Visibility Visual Inspection Suite (Overview + 4 Orthographic Elevations + Cutaways)
# ---------------------------------------------------------------------------

def _block_rgb(blk: Block) -> Tuple[int, int, int]:
    sn = blk.short_name
    if sn in BLOCK_COLORS:
        return BLOCK_COLORS[sn]
    for key, col in BLOCK_COLORS.items():
        if key in sn:
            return col
    return (160, 150, 140)


def _shade(rgb: Tuple[int, int, int], f: float) -> Tuple[int, int, int]:
    return (max(0, min(255, int(rgb[0] * f))), max(0, min(255, int(rgb[1] * f))), max(0, min(255, int(rgb[2] * f))))


def _load_font(size: int, bold: bool = False):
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


def _load_fonts():
    return _load_font(21, bold=True), _load_font(14, bold=True), _load_font(12, bold=False)


def render_inspection_suite(compiler: ArchitectCompiler, out_dir: str, prefix: str) -> Dict[str, str]:
    """Render 3 inspection sheets so the AI agent sees EVERY angle, facade, and floorplan."""
    from PIL import Image, ImageDraw
    os.makedirs(out_dir, exist_ok=True)
    norm, (ox_w, oy_w, oz_w) = compiler.grid.normalized()
    _, _, _, mx, my, mz = norm.bounds()
    w, h, l = mx + 1, my + 1, mz + 1
    audit = compiler.audit()
    ft, fs, fm = _load_fonts()

    # --- Sheet 1: 4-Angle Isometric Overview + Telemetry ---
    ov_path = os.path.join(out_dir, f"{prefix}_overview.png")
    img = Image.new("RGB", (1600, 1140), (22, 26, 34))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 1600, 52], fill=(14, 18, 25))
    cb = audit["color_balance_60_30_10"]
    vc = audit["value_contrast"]
    draw.text((20, 14), f"{compiler.bp.get('name', 'Build')}  |  {w}x{h}x{l} ({len(norm.blocks):,} blks)  |  60-30-10: {cb['wall_pct']}/{cb['frame_and_roof_pct']}/{cb['accent_pct']}%  |  Contrast W/F: {vc['wall_vs_frame']}", fill=(238, 242, 248), font=ft)

    views = [
        ("SE View (Front-Right)", 0, (16, 66, 788, 588)),
        ("SW View (Front-Left)", 1, (812, 66, 1584, 588)),
        ("NW View (Back-Left)", 2, (16, 604, 788, 1124)),
        ("NE View (Back-Right)", 3, (812, 604, 1584, 1124)),
    ]
    for label, rot, (bx0, by0, bx1, by1) in views:
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=10, fill=(30, 36, 46), outline=(56, 66, 84), width=1)
        draw.text((bx0 + 14, by0 + 10), label, fill=(200, 214, 232), font=fs)
        rotated = []
        for (x, y, z), blk in norm.blocks.items():
            rx, rz = (x, z) if rot == 0 else ((z, w - 1 - x) if rot == 1 else ((w - 1 - x, l - 1 - z) if rot == 2 else (l - 1 - z, x)))
            rotated.append((rx + rz, y, rx, rz, blk))
        if not rotated: continue
        rotated.sort(key=lambda t: (t[0], t[1]))
        ux = [t[2] - t[3] for t in rotated]
        uy = [(t[2] + t[3]) * 0.55 - t[1] * 0.92 for t in rotated]
        tile_w = max(3.5, min(14.0, ((bx1 - bx0) - 48) / max(1.0, max(ux) - min(ux) + 2.5), ((by1 - by0) - 62) / max(1.0, max(uy) - min(uy) + 2.8)))
        tile_h, cube_h = tile_w * 0.55, tile_w * 0.92
        cx = (bx0 + bx1) * 0.5 - ((min(ux) - 1.0) + (max(ux) + 1.0)) * 0.5 * tile_w
        cy = (by0 + 36 + by1 - 10) * 0.5 - ((min(uy) - 0.6) + (max(uy) + 1.5)) * 0.5 * tile_w
        def draw_prism(sx_c: float, sy_b: float, rx_w: float, rz_w: float, h_p: float, rgb_c: Tuple[int, int, int], lit_f: float, outline_f: float = 0.52) -> None:
            # Draw a shaded isometric prism centered at (sx_c, sy_b) rising up by h_p
            tw_x, th_x = rx_w * tile_w, rx_w * tile_h
            tw_z, th_z = rz_w * tile_w, rz_w * tile_h
            top_y = sy_b - h_p
            p_top = (sx_c, top_y - (th_x + th_z) * 0.5)
            p_right = (sx_c + tw_x, top_y + (th_x - th_z) * 0.5)
            p_front = (sx_c + (tw_x - tw_z), top_y + (th_x + th_z) * 0.5)
            p_left = (sx_c - tw_z, top_y + (th_z - th_x) * 0.5)
            # Simpler symmetric box helper
            p_t = (sx_c, top_y - tile_h * ((rx_w + rz_w) * 0.5))
            p_r = (sx_c + tile_w * rx_w, top_y)
            p_f = (sx_c, top_y + tile_h * ((rx_w + rz_w) * 0.5))
            p_l = (sx_c - tile_w * rz_w, top_y)
            oc = _shade(rgb_c, outline_f * lit_f)
            draw.polygon([p_l, p_f, (p_f[0], p_f[1] + h_p), (p_l[0], p_l[1] + h_p)], fill=_shade(rgb_c, 0.80 * lit_f), outline=oc)
            draw.polygon([p_r, p_f, (p_f[0], p_f[1] + h_p), (p_r[0], p_r[1] + h_p)], fill=_shade(rgb_c, 0.62 * lit_f), outline=oc)
            draw.polygon([p_t, p_r, p_f, p_l], fill=_shade(rgb_c, 1.04 * lit_f), outline=oc)

        # Precompute original (x,y,z) -> norm.has for fast ambient occlusion
        for _, y, rx, rz, blk in rotated:
            # Recover original coords for AO check
            if rot == 0: ox_a, oz_a = rx, rz
            elif rot == 1: ox_a, oz_a = w - 1 - rz, rx
            elif rot == 2: ox_a, oz_a = w - 1 - rx, l - 1 - rz
            else: ox_a, oz_a = rz, l - 1 - rx

            sx = cx + (rx - rz) * tile_w
            sy_bot = cy + (rx + rz) * tile_h - y * cube_h + cube_h
            rgb = _block_rgb(blk)
            sn = blk.short_name
            props = dict(blk.props)

            # Soft neighbor Ambient Occlusion
            occ = 0
            for adx, adz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if norm.has(ox_a + adx, y + 1, oz_a + adz):
                    occ += 1
            ao_f = max(0.76, 1.0 - occ * 0.055)
            hb = (1.30 if sn in LIGHT_EMISSION else (0.90 + 0.14 * (y / max(1, h)))) * ao_f

            if sn.endswith("_button"):
                draw_prism(sx, sy_bot - cube_h * 0.35, 0.28, 0.28, cube_h * 0.16, rgb, hb, 0.45)
            elif sn.endswith("_carpet"):
                draw_prism(sx, sy_bot, 0.96, 0.96, cube_h * 0.12, rgb, hb, 0.55)
            elif sn in ("poppy", "dandelion"):
                draw_prism(sx, sy_bot, 0.32, 0.32, cube_h * 0.48, rgb, hb * 1.08, 0.45)
            elif sn in ("lantern", "soul_lantern"):
                # Glowing hanging lantern + warm halo
                draw_prism(sx, sy_bot - cube_h * 0.20, 0.42, 0.42, cube_h * 0.55, (255, 224, 118) if sn == "lantern" else (120, 240, 248), 1.25, 0.65)
            elif sn in ("chain", "lightning_rod", "iron_bars"):
                draw_prism(sx, sy_bot, 0.22, 0.22, cube_h * 0.98, rgb, hb, 0.45)
            elif sn.endswith("_fence") or sn.endswith("_fence_gate"):
                draw_prism(sx, sy_bot, 0.32, 0.32, cube_h * 0.95, rgb, hb, 0.45)
            elif sn.endswith("_wall"):
                draw_prism(sx, sy_bot, 0.52, 0.52, cube_h * 0.96, rgb, hb, 0.48)
            elif sn.endswith("_pane"):
                # Warm glowing stained glass window pane!
                warm_glass_rgb = (min(255, int(rgb[0] * 0.65 + 95)), min(255, int(rgb[1] * 0.65 + 78)), min(255, int(rgb[2] * 0.55 + 40)))
                draw_prism(sx, sy_bot, 0.45, 0.45, cube_h * 0.98, warm_glass_rgb, 1.15, 0.55)
            elif sn.endswith("_trapdoor"):
                if props.get("open") == "true":
                    draw_prism(sx, sy_bot, 0.35, 0.92, cube_h * 0.92, rgb, hb, 0.45)
                else:
                    y_off_td = cube_h * 0.80 if props.get("half") == "top" else 0.0
                    draw_prism(sx, sy_bot - y_off_td, 0.96, 0.96, cube_h * 0.20, rgb, hb, 0.45)
            elif sn.endswith("_slab"):
                y_off_sl = cube_h * 0.50 if props.get("type") == "top" else 0.0
                draw_prism(sx, sy_bot - y_off_sl, 1.0, 1.0, cube_h * 0.50, rgb, hb, 0.48)
            elif sn.endswith("_stairs"):
                # True 2-stepped isometric stair geometry!
                if props.get("half") == "top":
                    draw_prism(sx, sy_bot - cube_h * 0.50, 1.0, 1.0, cube_h * 0.50, rgb, hb, 0.48)
                    draw_prism(sx, sy_bot, 0.58, 0.58, cube_h * 0.50, rgb, hb * 0.92, 0.45)
                else:
                    draw_prism(sx, sy_bot, 1.0, 1.0, cube_h * 0.50, rgb, hb, 0.48)
                    draw_prism(sx, sy_bot - cube_h * 0.50, 0.62, 0.62, cube_h * 0.48, rgb, hb * 1.02, 0.48)
            else:
                draw_prism(sx, sy_bot, 1.0, 1.0, cube_h, rgb, hb, 0.48)
    img.save(ov_path, "PNG")

    # --- Sheet 2: 4 Orthographic Facade Elevations (N / S / E / W) with X/Y/Z Rulers ---
    el_path = os.path.join(out_dir, f"{prefix}_elevations.png")
    eimg = Image.new("RGB", (1600, 1020), (22, 26, 34))
    edraw = ImageDraw.Draw(eimg)
    edraw.rectangle([0, 0, 1600, 48], fill=(14, 18, 25))
    edraw.text((20, 13), f"Orthographic Facade Elevations (Exact Block Coordinates)  |  {compiler.bp.get('name', 'Build')}", fill=(238, 242, 248), font=ft)

    el_specs = [
        ("SOUTH Facade (Front, looking North -> +X right)", "south", w, (16, 62, 788, 524)),
        ("NORTH Facade (Back, looking South -> -X right)", "north", w, (812, 62, 1584, 524)),
        ("EAST Facade (Right Side, looking West -> -Z right)", "east", l, (16, 540, 788, 1004)),
        ("WEST Facade (Left Side, looking East -> +Z right)", "west", l, (812, 540, 1584, 1004)),
    ]
    for label, side, span_u, (bx0, by0, bx1, by1) in el_specs:
        edraw.rounded_rectangle([bx0, by0, bx1, by1], radius=10, fill=(30, 36, 46), outline=(56, 66, 84), width=1)
        edraw.text((bx0 + 14, by0 + 10), label, fill=(200, 214, 232), font=fs)
        cell = max(6, min(18, int(min((bx1 - bx0 - 70) / max(1, span_u), (by1 - by0 - 76) / max(1, h)))))
        ox_p = bx0 + 38 + ((bx1 - bx0 - 54) - span_u * cell) // 2
        oy_p = by1 - 30 - h * cell
        # Raycast nearest visible block per (u, y) with depth shading
        for u in range(span_u):
            for y in range(h):
                found_blk, found_d = None, 0
                depth_range = range(l - 1, -1, -1) if side == "south" else (range(l) if side == "north" else (range(w - 1, -1, -1) if side == "east" else range(w)))
                for d_idx, dp in enumerate(depth_range):
                    if side == "south": bx, bz = u, dp
                    elif side == "north": bx, bz = (w - 1 - u), dp
                    elif side == "east": bx, bz = dp, (l - 1 - u)
                    else: bx, bz = dp, u
                    blk = norm.get(bx, y, bz)
                    if blk != AIR:
                        found_blk, found_d = blk, d_idx
                        break
                if found_blk is not None:
                    # Depth fog makes 3-layer facade depth pop immediately!
                    depth_shade = max(0.55, 1.05 - found_d * 0.035)
                    col = _shade(_block_rgb(found_blk), depth_shade)
                    px0 = ox_p + u * cell
                    py0 = oy_p + (h - 1 - y) * cell
                    edraw.rectangle([px0, py0, px0 + cell - 1, py0 + cell - 1], fill=col, outline=_shade(col, 0.65))
        # Coordinate ticks every 4 blocks
        for u in range(0, span_u, 4):
            world_u = (ox_w + u) if side in ("south", "north") else (oz_w + u)
            edraw.text((ox_p + u * cell, by1 - 22), str(world_u), fill=(150, 166, 188), font=fm)
        for y in range(0, h, 4):
            edraw.text((bx0 + 10, oy_p + (h - 1 - y) * cell), f"Y{oy_w + y}", fill=(150, 166, 188), font=fm)
    eimg.save(el_path, "PNG")

    # --- Sheet 3: Floor Cutaways + Light-Level Heatmap + Audit ---
    cu_path = os.path.join(out_dir, f"{prefix}_cutaways.png")
    cimg = Image.new("RGB", (1500, 560), (22, 26, 34))
    cdraw = ImageDraw.Draw(cimg)
    cdraw.rectangle([0, 0, 1500, 48], fill=(14, 18, 25))
    cdraw.text((20, 13), f"Floorplan Cutaways & Lighting Audit (Magenta = Dark Spot < 8)  |  {compiler.bp.get('name', 'Build')}", fill=(238, 242, 248), font=ft)

    slices = [("Ground Floor (Y=1)", 1, (16, 62, 490, 544)), ("Upper Floor (Y=7)", min(7, max(2, h // 2)), (506, 62, 980, 544))]
    for label, sy, (bx0, by0, bx1, by1) in slices:
        cdraw.rounded_rectangle([bx0, by0, bx1, by1], radius=10, fill=(30, 36, 46), outline=(56, 66, 84), width=1)
        cdraw.text((bx0 + 14, by0 + 10), label, fill=(200, 214, 232), font=fs)
        cell = max(6, min(18, int(min((bx1 - bx0 - 40) / max(1, w), (by1 - by0 - 54) / max(1, l)))))
        ox_p = bx0 + ((bx1 - bx0) - w * cell) // 2
        oz_p = by0 + 36 + ((by1 - by0 - 44) - l * cell) // 2
        for x in range(w):
            for z in range(l):
                blk = norm.get(x, sy, z)
                if blk == AIR:
                    below = norm.get(x, max(0, sy - 1), z)
                    lvl = compiler.light_map.get((x + ox_w, sy + oy_w, z + oz_w), 0)
                    wx, wy, wz = x + ox_w, sy + oy_w, z + oz_w
                    in_vol = any(
                        ov["origin"][0] < wx < ov["origin"][0] + ov["size"][0] - 1
                        and ov["origin"][1] < wy < ov["origin"][1] + ov["size"][1]
                        and ov["origin"][2] < wz < ov["origin"][2] + ov["size"][2] - 1
                        for ov in compiler.volumes.values()
                    )
                    if in_vol and below != AIR and lvl < 8:
                        col = (196, 42, 132)  # Dark spot highlight
                    else:
                        col = _shade(_block_rgb(below), 0.58) if below != AIR else (22, 26, 34)
                else:
                    col = _block_rgb(blk)
                cdraw.rectangle([ox_p + x * cell, oz_p + z * cell, ox_p + (x + 1) * cell - 1, oz_p + (z + 1) * cell - 1], fill=col)

    # Audit card
    ax0, ay0, ax1, ay1 = 996, 62, 1484, 544
    cdraw.rounded_rectangle([ax0, ay0, ax1, ay1], radius=10, fill=(30, 36, 46), outline=(56, 66, 84), width=1)
    cdraw.text((ax0 + 16, ay0 + 14), "Agent-Native Quality Audit", fill=(134, 212, 250), font=fs)
    lines = [
        f"Dimensions: {w}W x {h}H x {l}L",
        f"Total Blocks: {len(norm.blocks):,}",
        f"60-30-10 Balance: {cb['wall_pct']}% wall / {cb['frame_and_roof_pct']}% frame+roof / {cb['accent_pct']}% accent",
        f"Value Contrast (Wall vs Frame): {vc['wall_vs_frame']}",
        f"Value Contrast (Wall vs Roof): {vc['wall_vs_roof']}",
        f"Min Interior Light: {audit['lighting_audit']['min_interior_light']} (Auto-lights: {audit['lighting_audit']['auto_lights_added']})",
        f"BlockState Validator: {audit['block_state_validation']['status']} (fixed: {audit['block_state_validation']['errors_fixed']}, pruned: {audit['block_state_validation']['floating_removed']})",
        "",
        "Diagnostics:",
    ] + (audit["warnings"] or ["PASS: All color contrast, depth & lighting checks passed!"])
    yy = ay0 + 48
    for ln in lines:
        col = (250, 140, 120) if "Low " in ln or "remain" in ln else ((120, 232, 160) if ln.startswith("PASS") else (216, 224, 234))
        cdraw.text((ax0 + 16, yy), ln[:68], fill=col, font=fm)
        yy += 24
    cimg.save(cu_path, "PNG")

    json_path = os.path.join(out_dir, f"{prefix}_inspect.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, indent=2)

    return {"overview_png": ov_path, "elevations_png": el_path, "cutaways_png": cu_path, "inspect_json": json_path}


# ---------------------------------------------------------------------------
# 6. Atomic Transactions (`tx`) with Undo History + Scanner
# ---------------------------------------------------------------------------

def apply_tx(bp_path: str, op: str, payload_json: Optional[str], target_id: Optional[str]) -> Dict[str, Any]:
    hist_dir = os.path.join(os.path.dirname(os.path.abspath(bp_path)), ".mc_history")
    os.makedirs(hist_dir, exist_ok=True)
    base = os.path.basename(bp_path)
    snaps = sorted([f for f in os.listdir(hist_dir) if f.startswith(base + ".")])

    if op == "undo":
        if not snaps:
            return {"status": "error", "message": "No history snapshots to undo."}
        last = os.path.join(hist_dir, snaps[-1])
        shutil.copyfile(last, bp_path)
        os.remove(last)
        return {"status": "ok", "op": "undo", "restored_from": snaps[-1]}

    # Save snapshot before mutating
    snap_name = f"{base}.{int(time.time() * 1000)}.bak"
    shutil.copyfile(bp_path, os.path.join(hist_dir, snap_name))

    with open(bp_path, "r", encoding="utf-8") as f:
        bp = json.load(f)
    payload = json.loads(payload_json) if payload_json else {}

    if op == "add_detail":
        bp.setdefault("details", []).append(payload)
    elif op == "add_volume":
        bp.setdefault("volumes", []).append(payload)
    elif op == "patch_volume":
        found = False
        for v in bp.get("volumes", []):
            if v.get("id") == target_id:
                v.update(payload)
                found = True
                break
        if not found:
            return {"status": "error", "message": f"Volume id '{target_id}' not found."}
    elif op == "set_palette":
        bp.setdefault("palette", {}).update(payload)
    elif op == "set_palette_gen":
        bp["palette_gen"] = payload
    else:
        return {"status": "error", "message": f"Unknown tx op: {op}"}

    with open(bp_path, "w", encoding="utf-8") as f:
        json.dump(bp, f, indent=2)
    return {"status": "ok", "op": op, "snapshot": snap_name}


def scan_schematic(in_path: str) -> Dict[str, Any]:
    if in_path.lower().endswith(".schematic"):
        raise ValueError("Legacy pre-1.13 .schematic files use numeric IDs without modern block states and are refused. Use .litematic, Sponge .schem (v2/v3), .nbt, or 'dataset convert-hack337'.")
    with open(in_path, "rb") as f:
        raw = f.read()
    _, root = NBTReader(raw).read_root()
    coords = []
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
                        if val < len(pal) and pal[val]["Name"] != "minecraft:air":
                            coords.append((x, y, z))
    elif "blocks" in root and "palette" in root:
        pal = root["palette"]
        for entry in root["blocks"]:
            if pal[entry["state"]]["Name"] != "minecraft:air":
                coords.append(tuple(entry["pos"]))
    if not coords:
        raise ValueError("Empty schematic.")
    xs, ys, zs = [c[0] for c in coords], [c[1] for c in coords], [c[2] for c in coords]
    w, h, d = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1, max(zs) - min(zs) + 1
    return {
        "name": f"Restyled {os.path.splitext(os.path.basename(in_path))[0]}",
        "palette_gen": {"base": "terracotta", "harmony": "split_complementary", "contrast": "high"},
        "volumes": [{"id": "scanned_core", "role": "main_hall", "origin": [4, 0, 4], "size": [max(5, w), min(max(4, h), 7), max(5, d)], "roof": {"type": "gable", "axis": "x" if w >= d else "z"}}],
        "details": [],
        "auto_interior": True, "auto_lighting": True,
    }


# ---------------------------------------------------------------------------
# 7. CLI Entrypoint (Forma-style: palette, eval, inspect, tx, export, build, scan)
# ---------------------------------------------------------------------------

def _load_allowed_file(path: Optional[str]) -> Optional[List[str]]:
    if not path:
        return None
    with open(path, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip() and not line.strip().startswith("#//")]


def main() -> None:
    if len(_sys.argv) >= 2 and _sys.argv[1] in ("doctor", "selftest", "site", "quest", "analyze", "preview", "craftscript"):
        from pathlib import Path
        import v12_pro_suite as pro
        subcmd = _sys.argv[1]
        if subcmd == "doctor":
            print(json.dumps(pro.run_doctor(Path(__file__).resolve().parent.parent), indent=2))
            return
        if subcmd == "selftest":
            print(json.dumps(pro.run_selftest(Path(os.path.join(tempfile.gettempdir(), "mc_architect_selftest"))), indent=2))
            return
        if subcmd == "site":
            rest = _sys.argv[2:]
            is_site_json = any(a.lower().endswith(".json") for a in rest if not a.startswith("-")) or any(
                a in ("-o", "--out", "--out-dir", "--schem-version") for a in rest
            )
            if is_site_json:
                ap = argparse.ArgumentParser(prog="mc_architect.py site")
                ap.add_argument("blueprint", help="Path to site masterplan JSON")
                ap.add_argument("-o", "--out", "--out-dir", dest="out", default="site_out", help="Output directory")
                ap.add_argument("--schem-version", type=int, default=3, choices=[2, 3], help="Sponge .schem format version")
                sa = ap.parse_args(rest)
                from site_architect import build_site_cli
                res = build_site_cli(sa.blueprint, sa.out, schem_version=sa.schem_version)
                if res is not None:
                    print(json.dumps(res, indent=2, ensure_ascii=False))
                return
            ap = argparse.ArgumentParser(prog="mc_architect.py site")
            ap.add_argument("world_dir")
            ap.add_argument("--x", type=int, default=0)
            ap.add_argument("--z", type=int, default=0)
            ap.add_argument("--radius", type=int, default=1)
            sa = ap.parse_args(rest)
            print(json.dumps(pro.read_mca_site_summary(sa.world_dir, sa.x, sa.z, sa.radius), indent=2))
            return
        if subcmd == "quest":
            ap = argparse.ArgumentParser(prog="mc_architect.py quest")
            ap.add_argument("--name", default="Crownfall Chronicles")
            ap.add_argument("--spec", help="Path to quests JSON list")
            ap.add_argument("--namespace", default="mc_quest")
            ap.add_argument("-o", "--out-dir", default="quest_datapack")
            qa = ap.parse_args(_sys.argv[2:])
            quests = json.loads(Path(qa.spec).read_text(encoding="utf-8")) if qa.spec else [
                {"title": "The Shattered Crown", "npc": "Warden Aldric", "dialogue": "Seek the relic inside the citadel keep.", "reward_item": "minecraft:golden_apple"}
            ]
            print(json.dumps(pro.export_rpg_quest_datapack(qa.name, quests, qa.out_dir, qa.namespace), indent=2))
            return
        # Blueprint-based commands: analyze, preview, craftscript
        ap = argparse.ArgumentParser(prog=f"mc_architect.py {subcmd}")
        ap.add_argument("blueprint")
        ap.add_argument("-o", "--out-dir", default="build_out")
        ap.add_argument("--night", action="store_true")
        ba = ap.parse_args(_sys.argv[2:])
        bp = json.loads(Path(ba.blueprint).read_text(encoding="utf-8"))
        grid = ArchitectCompiler(bp).compile()
        vox = pro.update_block_states(dict(grid.blocks))
        slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in bp.get("name", "build").lower()).strip("_") or "build"
        if subcmd == "analyze":
            print(json.dumps(pro.static_analyze(vox), indent=2))
        elif subcmd == "preview":
            print(json.dumps(pro.export_interactive_html_preview(vox, os.path.join(ba.out_dir, f"{slug}_preview.html"), bp.get("name", slug), night_mode=ba.night), indent=2))
        elif subcmd == "craftscript":
            print(json.dumps(pro.export_craftscript(vox, os.path.join(ba.out_dir, f"{slug}.js"), slug), indent=2))
        return

    if len(_sys.argv) >= 2 and _sys.argv[1] == "vision":
        ap = argparse.ArgumentParser(prog="mc_architect.py vision")
        ap.add_argument("blueprint")
        ap.add_argument("-o", "--out-dir", default="build_out")
        va = ap.parse_args(_sys.argv[2:])
        bp = json.loads(open(va.blueprint, "r", encoding="utf-8").read())
        os.makedirs(va.out_dir, exist_ok=True)
        compiler = ArchitectCompiler(bp)
        compiler.compile()
        slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in bp.get("name", "build").lower()).strip("_") or "build"
        res = v15.render_room_vision_sheet(compiler, os.path.join(va.out_dir, f"{slug}_room_vision.png"), _block_rgb)
        print(json.dumps(res, indent=2))
        return

    if len(_sys.argv) >= 2 and _sys.argv[1] == "motif":
        ap = argparse.ArgumentParser(prog="mc_architect.py motif")
        msub = ap.add_subparsers(dest="mcmd", required=True)
        msub.add_parser("list", help="List available reusable voxel motifs")
        mp_sr = msub.add_parser("search", help="Search reusable voxel motifs by keyword, category, or socket")
        mp_sr.add_argument("query", help="Search keywords (e.g. 'lamp', 'fountain', 'cyber', 'bed')")
        mp_sr.add_argument("--limit", type=int, default=8, help="Max results to return")
        mp_ex = msub.add_parser("extract", help="Extract a motif from a .schem, .litematic, or .nbt file")
        mp_ex.add_argument("input", help="Path to .schem, .litematic, or .nbt")
        mp_ex.add_argument("--name", required=True, help="Unique motif identifier")
        mp_ex.add_argument("--category", default="custom")
        mp_ex.add_argument("--facing", default="south", choices=["north", "south", "east", "west"])
        mp_ex.add_argument("--socket", default="floor_center")
        mp_ex.add_argument("--region", nargs=6, type=int, default=None, metavar=("X0", "Y0", "Z0", "X1", "Y1", "Z1"))
        mp_ex.add_argument("--auto-tokenize", action="store_true", help="Convert structural blocks to @palette tokens")
        ma = ap.parse_args(_sys.argv[2:])
        if ma.mcmd == "list":
            lib = v14.load_motif_library()
            summary = {
                k: {"category": m.get("category"), "socket": m.get("socket"), "facing": m.get("facing"), "size": m.get("size"), "voxels": len(m.get("voxels", [])), "description": m.get("description", "")}
                for k, m in lib.get("motifs", {}).items()
            }
            print(json.dumps({"version": lib.get("version", "1.0"), "count": len(summary), "motifs": summary}, indent=2, ensure_ascii=False))
        elif ma.mcmd == "search":
            res = v14.search_motifs(ma.query, limit=ma.limit)
            print(json.dumps({"query": ma.query, "count": len(res), "matches": res}, indent=2, ensure_ascii=False))
        elif ma.mcmd == "extract":
            reg = tuple(ma.region) if ma.region else None
            res = v14.extract_motif_from_schem(
                ma.input, region=reg, name=ma.name, category=ma.category,
                facing=ma.facing, socket=ma.socket, auto_tokenize=ma.auto_tokenize, NBTReader=NBTReader
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
        return

    if len(_sys.argv) >= 2 and _sys.argv[1] == "structure":
        import structure_catalog as scat
        ap = argparse.ArgumentParser(prog="mc_architect.py structure")
        ap.add_argument("archetype", help="Archetype name or 'list'")
        ap.add_argument("-o", "--out", "--out-dir", dest="out", default="structure_out", help="Output directory")
        ap.add_argument("--seed", type=int, default=42)
        ap.add_argument("--style", default="default")
        ap.add_argument("--variant", default=None)
        ap.add_argument("--biome", default="default", choices=["default", "desert", "taiga", "swamp", "snowy"])
        ap.add_argument("--ruined", type=float, default=0.0, help="Weathering/ruin intensity (0.0..0.45)")
        ap.add_argument("--skirt", type=int, default=0, help="Foundation skirt depth below ground for land structures")
        ap.add_argument("--nbt", action="store_true", help="Also export .nbt structure template with minecraft:structure_void")
        ap.add_argument("--schem-version", type=int, default=3, choices=[2, 3])
        sa_args = ap.parse_args(_sys.argv[2:])
        if sa_args.archetype.lower() == "list":
            print(json.dumps({"count": len(scat.ARCHETYPES), "archetypes": scat.ARCHETYPES}, indent=2, ensure_ascii=False))
            return
        res = scat.export_structure_cli(
            sa_args.archetype, sa_args.out, seed=sa_args.seed,
            schem_version=sa_args.schem_version, style=sa_args.style, variant=sa_args.variant,
            biome=sa_args.biome, ruined=sa_args.ruined, skirt=sa_args.skirt, export_nbt=sa_args.nbt,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return

    if len(_sys.argv) >= 2 and _sys.argv[1] == "pack":
        import structure_catalog as scat
        ap = argparse.ArgumentParser(prog="mc_architect.py pack")
        ap.add_argument("-o", "--out", "--out-dir", dest="out", default="pack_out", help="Output directory")
        ap.add_argument("--count", type=int, default=12)
        ap.add_argument("--seed", type=int, default=42)
        ap.add_argument("--biome", default="default", choices=["default", "desert", "taiga", "swamp", "snowy"])
        ap.add_argument("--ruined-ratio", type=float, default=0.25)
        ap.add_argument("--skirt", type=int, default=4)
        ap.add_argument("--nbt", action="store_true", help="Also export .nbt templates with minecraft:structure_void")
        ap.add_argument("--schem-version", type=int, default=3, choices=[2, 3])
        pk_args = ap.parse_args(_sys.argv[2:])
        res = scat.pack_structures(
            pk_args.out, count=pk_args.count, seed=pk_args.seed,
            biome=pk_args.biome, ruined_ratio=pk_args.ruined_ratio,
            skirt=pk_args.skirt, export_nbt=pk_args.nbt, schem_version=pk_args.schem_version,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return

    if len(_sys.argv) >= 2 and _sys.argv[1] == "scatter":
        import structure_catalog as scat
        ap = argparse.ArgumentParser(prog="mc_architect.py scatter")
        ap.add_argument("spec", help="Path to scatter JSON spec")
        ap.add_argument("-o", "--out", "--out-dir", dest="out", default="scatter_out", help="Output directory")
        ap.add_argument("--schem-version", type=int, default=3, choices=[2, 3])
        sc_args = ap.parse_args(_sys.argv[2:])
        with open(sc_args.spec, "r", encoding="utf-8-sig") as f:
            spec_data = json.load(f)
        res = scat.scatter_world(spec_data, sc_args.out, schem_version=sc_args.schem_version)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return

    if len(_sys.argv) >= 2 and _sys.argv[1] == "world":
        import world_architect as warch
        _sys.argv = ["world_architect.py"] + _sys.argv[2:]
        warch.main()
        return
    if len(_sys.argv) >= 2 and _sys.argv[1] == "dataset":
        _sys.argv = ["dataset_hub.py"] + _sys.argv[2:]
        dhub.main()
        return
    p = argparse.ArgumentParser(description="Minecraft Architect v5 - Agent-Native Voxel Engine (Blockwright + Heaton-Voxel + Open Datasets)")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_pal = sub.add_parser("palette", help="Synthesize a color-theory Minecraft palette")
    p_pal.add_argument("--base", default="terracotta", help="Seed block (e.g. sandstone, calcite, bricks, tuff_bricks)")
    p_pal.add_argument("--harmony", default="split_complementary", choices=["complementary", "split_complementary", "analogous", "triadic", "monochromatic_value"])
    p_pal.add_argument("--contrast", default="high", choices=["medium", "high"])

    p_tx = sub.add_parser("tx", help="Atomic transactional patch or undo on blueprint.json")
    p_tx.add_argument("blueprint")
    p_tx.add_argument("--op", required=True, choices=["add_detail", "add_volume", "patch_volume", "set_palette", "set_palette_gen", "undo"])
    p_tx.add_argument("--id", dest="target_id", default=None)
    p_tx.add_argument("--json", dest="payload", default=None)

    for name in ("eval", "inspect", "export", "build", "qa", "materials", "transform"):
        sp = sub.add_parser(name, help=f"Run {name} on blueprint.json")
        sp.add_argument("blueprint")
        sp.add_argument("-o", "--out-dir", default="out")
        sp.add_argument("--formats", default="litematic,schem,nbt,mcfunction,png")
        sp.add_argument("--allowed", default=None, help="Path to survival allowed-blocks file (globs & #wood/#stone/#glass supported)")
        sp.add_argument("--rotate", type=int, default=0, choices=[0, 90, 180, 270], help="Rotate build CW before export")
        sp.add_argument("--flip", default=None, choices=["x", "z"], help="Mirror-flip build along x or z before export")
        sp.add_argument("--schem-version", type=int, default=3, choices=[2, 3], help="Sponge .schem format version (default: 3)")
        if name == "build":
            sp.add_argument("--nbt", action="store_true", help="Export <name>.nbt using exterior minecraft:structure_void")
            sp.add_argument("--skirt", type=int, default=None, help="Add underground stone/deepslate skirt (overrides blueprint skirt)")

    p_scan = sub.add_parser("scan", help="Scan .litematic or .nbt into starter blueprint.json")
    p_scan.add_argument("input")
    p_scan.add_argument("-o", "--output", default="scanned_blueprint.json")

    p_ds = sub.add_parser("dataset", help="Query/fetch open datasets (Hack337, team109, CasualMinecraft, terrain heightmaps)")
    p_ds.add_argument("ds_args", nargs=argparse.REMAINDER)

    p_w = sub.add_parser("world", help="Generate a 1000x1000+ Island/World (terrain, rivers, caves, mineshafts, villages, datapack, WorldPainter)")
    p_w.add_argument("w_args", nargs=argparse.REMAINDER)

    args = p.parse_args()

    if args.cmd == "dataset":
        _sys.argv = ["dataset_hub.py"] + args.ds_args
        dhub.main()
        return

    if args.cmd == "world":
        import world_architect as warch
        _sys.argv = ["world_architect.py"] + args.w_args
        warch.main()
        return

    if args.cmd == "palette":
        print(json.dumps(synthesize_palette(args.base, args.harmony, args.contrast), indent=2))
        return

    if args.cmd == "tx":
        print(json.dumps(apply_tx(args.blueprint, args.op, args.payload, args.target_id), indent=2))
        return

    if args.cmd == "scan":
        bp = scan_schematic(args.input)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(bp, f, indent=2)
        print(json.dumps({"status": "ok", "output": args.output}, indent=2))
        return

    with open(args.blueprint, "r", encoding="utf-8") as f:
        bp = json.load(f)
    if args.cmd == "build" and getattr(args, "skirt", None) is not None and args.skirt > 0:
        bp["skirt"] = int(args.skirt)
    allowed = _load_allowed_file(args.allowed)
    os.makedirs(args.out_dir, exist_ok=True)
    compiler = ArchitectCompiler(bp)
    grid = compiler.compile()
    slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in bp.get("name", "build").lower()).strip("_")
    name, author = bp.get("name", "AI Build"), bp.get("author", "Minecraft Architect AI")

    audit_data = compiler.audit(allowed_patterns=allowed)
    if args.rotate or args.flip:
        grid = v5.transform_grid(grid, VoxelGrid, rotate_deg=args.rotate, flip_axis=args.flip)
        compiler.grid = grid
        audit_data["derived_block_states"] = v5.resolve_derived_block_states(grid)
        compiler.loot_spots = compiler._extract_loot_spots()
        suffix = (f"_rot{args.rotate}" if args.rotate else "") + (f"_flip{args.flip}" if args.flip else "")
        slug = f"{slug}{suffix}"
        _, _, _, rmx, rmy, rmz = grid.bounds()
        audit_data["transformed_dimensions"] = [rmx + 1, rmy + 1, rmz + 1]
    elif args.cmd == "build":
        audit_data["derived_block_states"] = v5.resolve_derived_block_states(grid)
    mat_data = v5.compute_materials(grid, allowed_patterns=allowed)

    if args.cmd == "qa":
        print(json.dumps({"status": audit_data["survival_qa"]["status"], "audit": audit_data}, indent=2))
        return

    if args.cmd == "materials":
        md_path = os.path.join(args.out_dir, f"{slug}_materials.md")
        v5.write_materials_markdown(mat_data, name, md_path)
        print(json.dumps({"status": "ok", "materials_md": md_path, "summary": {k: v for k, v in mat_data.items() if k != "materials"}, "top_10": mat_data["materials"][:10]}, indent=2))
        return

    out: Dict[str, Any] = {"status": "ok", "audit": audit_data, "materials_summary": {k: v for k, v in mat_data.items() if k != "materials"}, "outputs": {}}
    if args.cmd in ("inspect", "build"):
        out["outputs"].update(render_inspection_suite(compiler, args.out_dir, slug))
        if args.cmd == "inspect" or bp.get("auto_interior", True) is not False:
            _vres = v15.render_room_vision_sheet(compiler, os.path.join(args.out_dir, f"{slug}_room_vision.png"), _block_rgb)
            out["outputs"]["room_vision_png"] = _vres["room_vision_png"]
            out["interior_vision_critique"] = _vres["critique"]
            out["interior_vision_score"] = _vres["critique"]["average_interior_score"]
        else:
            out["interior_vision_score"] = None
    if args.cmd == "build":
        disc_panes = sum(
            1 for blk in grid.blocks.values()
            if (blk.short_name.endswith("_pane") or blk.short_name == "iron_bars")
            and not any(dict(blk.props).get(d) == "true" for d in ("north", "south", "east", "west"))
        )
        out["paste_anchor_y"] = compiler.paste_anchor_y
        out["schem_offset"] = list(compiler.schem_offset)
        out["loot_spots_count"] = len(compiler.loot_spots)
        out["block_entity_count"] = len(grid.block_entities)
        out["disconnected_panes_count"] = disc_panes
        out["indoor_walkability_pct"] = audit_data.get("indoor_walkability_pct", 0.0)
        if compiler._is_water_mode:
            out["underwater_air_count"] = compiler.underwater_air_count
            out["seabed_blocks"] = compiler.seabed_blocks
        else:
            out["underwater_air_count"] = None
    if args.cmd in ("export", "build", "transform"):
        md_path = os.path.join(args.out_dir, f"{slug}_materials.md")
        v5.write_materials_markdown(mat_data, name, md_path)
        out["outputs"]["materials_md"] = md_path
        fmts = {s.strip().lower() for s in args.formats.split(",")}
        use_sv_nbt = bool(getattr(args, "nbt", False))
        if "litematic" in fmts:
            fp = os.path.join(args.out_dir, f"{slug}.litematic"); export_litematic(grid, name, author, fp); out["outputs"]["litematic"] = fp
        if "schem" in fmts:
            fp = os.path.join(args.out_dir, f"{slug}.schem"); export_schem(grid, name, author, fp, version=args.schem_version, offset=tuple(compiler.schem_offset)); out["outputs"]["schem"] = fp
        if "nbt" in fmts or use_sv_nbt:
            fp = os.path.join(args.out_dir, f"{slug}.nbt"); export_structure_nbt(grid, fp, use_structure_void=use_sv_nbt); out["outputs"]["nbt"] = fp
        if "mcfunction" in fmts:
            fp = os.path.join(args.out_dir, f"{slug}.mcfunction"); export_mcfunction(grid, fp); out["outputs"]["mcfunction"] = fp
        import v12_pro_suite as _pro
        _vox = _pro.update_block_states(dict(grid.blocks))
        out["v12_static_analysis"] = _pro.static_analyze(_vox)
        if "craftscript" in fmts or args.cmd == "build":
            _cs = _pro.export_craftscript(_vox, os.path.join(args.out_dir, f"{slug}.js"), slug)
            out["outputs"]["craftscript_js"] = _cs["craftscript_js"]
        if "preview" in fmts or args.cmd == "build":
            _pv = _pro.export_interactive_html_preview(_vox, os.path.join(args.out_dir, f"{slug}_preview.html"), name)
            out["outputs"]["preview_html"] = _pv["preview_html"]

    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
