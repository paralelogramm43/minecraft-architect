#!/usr/bin/env python3
"""
war_ruins_world.py — v13 Atmospheric Post-War Ruined City & Contour-Trench World Generator.

Built on atmosphere_engine.py:
  - Geological terraced terrain (Cathedral Acropolis Hill, terraced mid-town with retaining curbs,
    sunken river gorge, compact NW Artillery Escarpment & SE Lookout Bluff, organic coastline).
  - Organic contour-following 90-degree zigzag frontline/support trenches & timber-roofed dugouts
    (NO artificial ruler-drawn squares!).
  - 5-Layer Pro-Builder Ruined Architecture (sloped plinths, bottom-to-top weathering gradients,
    protruding pilasters & floor stringcourses, recessed windows with sills/lintels, pitched collapsed
    timber roof rafters, interior partition rooms & wooden staircases, wall-hugging rubble cones).
  - Zero-Dead-Space Atmospheric Storytelling (Red-Cross & command canvas tents, sandbag MG nests,
    Czech hedgehogs, leaning telegraph poles with chains/lanterns, 7x5 destroyed armored tank wrecks,
    fortified artillery gun pits, smoking ember craters & flooded shell holes, splintered deadwoods).
  - Stable Minecraft Java 1.21.1+ (DataVersion 3955, region/r.*.*.mca, pack_format 48) centered at (0, 0).
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import random
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import atmosphere_engine as atm  # noqa: E402
from anvil_exporter import (  # noqa: E402
    BlockRegistry,
    DATA_VERSION,
    TAG_BYTE,
    TAG_COMPOUND,
    TAG_INT,
    TAG_LIST,
    TAG_LONG,
    TAG_LONG_ARRAY,
    TAG_STRING,
    _pack_palette_indices as pack_longs,
    encode_nbt_root,
)


class WarRuinsWorldV13:
    def __init__(self, name: str = "Ashfall War Ruins v2", size: int = 1024, seed: int = 1945):
        self.name = name
        self.size = size
        self.seed = seed
        self.sea_level = 62
        self.rng = random.Random(seed)
        self.origin_off = -(size // 2)

        self.height = np.full((size, size), 68, dtype=np.int32)
        self.surface = np.full((size, size), 0, dtype=np.int16)
        self.pois: List[Dict[str, Any]] = []
        self.buildings: List[Dict[str, Any]] = []
        self.chests: List[Dict[str, Any]] = []
        self.craters: List[Tuple[int, int, int, bool]] = []  # (x, z, rad, fresh_embers)
        self.bunkers: List[Tuple[int, int, int, str]] = []
        self.trench_cells: set[Tuple[int, int]] = set()
        self.dugout_cells: set[Tuple[int, int]] = set()
        self.wire_cells: set[Tuple[int, int]] = set()
        self.sandbag_cells: set[Tuple[int, int]] = set()
        self.wrecks: List[Tuple[int, int, str]] = []
        self.tents: List[Tuple[int, int, str, bool]] = []
        self.mg_nests: List[Tuple[int, int, str]] = []
        self.poles: List[Tuple[int, int, bool]] = []
        self.artillery: List[Tuple[int, int]] = []
        self.dead_trees: List[Tuple[int, int, int]] = []

    def generate(self) -> Dict[str, Any]:
        t0 = time.time()
        S = self.size
        cx, cz = S // 2, S // 2

        # 1. Geological Sculpted Terrain (elevated Acropolis, terraced hills, organic coast, NW/SE ridges)
        self.height, ridge_mask, n_det = atm.sculpt_geological_terrain(S, self.seed, self.sea_level, city_radius=168)
        self.surface[:, :] = 0
        self.surface[self.height <= self.sea_level + 1] = 7  # gravel shore
        self.surface[ridge_mask] = 8  # rocky ridge

        # 2. Sunken Muddy River Gorge winding WSW -> ESE below the city
        for t in range(S):
            rx = int(S * 0.10 + t * 0.80)
            rz = int(S * 0.72 + math.sin(t / 52.0) * 42.0 - t * 0.10)
            if not (10 <= rx < S - 10 and 10 <= rz < S - 10):
                continue
            for oz in range(-9, 10):
                for ox in range(-9, 10):
                    d = math.hypot(ox, oz)
                    nx, nz = rx + ox, rz + oz
                    if 0 <= nx < S and 0 <= nz < S and d <= 8.5:
                        if d <= 4.5:
                            self.height[nz, nx] = min(self.height[nz, nx], self.sea_level - 3)
                            self.surface[nz, nx] = 6
                        elif d <= 8.5 and self.height[nz, nx] > self.sea_level:
                            # Slope embankment gently down toward river
                            target = int(self.sea_level + (d - 4.5) * 1.6)
                            self.height[nz, nx] = min(self.height[nz, nx], target)
                            self.surface[nz, nx] = 1

        # 3. No-Man's-Land Organic Mud & Scorched Belt around the terraced city
        yy, xx = np.mgrid[0:S, 0:S]
        r_city = np.sqrt((xx - cx) ** 2 + (yy - cz) ** 2)
        nml = (r_city >= 152) & (r_city <= 355) & (self.height > self.sea_level + 1) & (self.surface != 6)
        self.surface[nml & (n_det > 0.30)] = 1  # mud
        self.surface[nml & (n_det > 0.70)] = 9  # scorched

        # 4. Orthogonal Terraced City Streets & Boulevards (following elevation, NOT flattened!)
        for p in range(cx - 165, cx + 166):
            for w in range(-4, 5):
                self._mark_road(p, cz + w)
                self._mark_road(cx + w, p)
        # 4 outer supply roads cutting out across No-Man's-Land
        for p in range(cx - 335, cx + 336):
            for w in range(-3, 4):
                if self.height[cz + w, p] > self.sea_level + 1:
                    self._mark_road(p, cz + w)
                if self.height[p, cx + w] > self.sea_level + 1:
                    self._mark_road(cx + w, p)
        street_offsets = [-136, -104, -72, -40, 40, 72, 104, 136]
        for off in street_offsets:
            for p in range(cx - 144, cx + 145):
                for w in range(-2, 3):
                    self._mark_road(p, cz + off + w)
                    self._mark_road(cx + off + w, p)

        # Elevated Cathedral Acropolis Plaza (soft terrace around cx, cz)
        for z in range(cz - 34, cz + 35):
            for x in range(cx - 34, cx + 35):
                if math.hypot(x - cx, z - cz) <= 36:
                    self.surface[z, x] = 4

        # 5. Named Tactical POIs
        rx_c, rz_c = int(S * 0.24), int(S * 0.25)
        bx_c, bz_c = int(S * 0.76), int(S * 0.73)
        poi_defs = [
            ("ashfall_cathedral", "St. Michael Cathedral Acropolis", cx, cz, "cathedral"),
            ("north_frontline", "North Ridge Zigzag Trenches", cx, cz - 215, "trenches"),
            ("south_frontline", "South Riverfront Trenches", cx, cz + 195, "trenches"),
            ("east_factory", "Ruined Munitions Works", cx + 118, cz - 56, "industrial"),
            ("west_hospital", "Bombed Quarter & Aid Camp", cx - 118, cz + 56, "urban"),
            ("artillery_ridge", "NW Artillery Escarpment", rx_c, rz_c, "artillery"),
            ("se_bluff", "SE River Lookout Bluff", bx_c, bz_c, "artillery"),
            ("east_trench_line", "East Barbed Wire Front", cx + 225, cz - 12, "trenches"),
            ("west_trench_line", "West Fortress Line", cx - 225, cz + 18, "trenches"),
            ("river_crossing", "Shattered River Gorge Bridge", cx, int(S * 0.67), "bridge"),
            ("supply_depot", "Ruined Rail & Supply Yard", cx + 88, cz + 118, "depot"),
            ("crater_belt", "No-Man's-Land Shell Belt", cx - 265, cz - 140, "craters"),
        ]
        for pid, label, px, pz, ptype in poi_defs:
            self.pois.append({"id": pid, "label": label, "x": px, "y": int(self.height[pz, px]), "z": pz, "type": ptype})

        # 6. Dense 5-Layer Ruined City Blocks (210+ buildings)
        self._place_city_buildings(cx, cz)

        # 7. Organic Contour-Following Curved Zigzag Trench Networks (NO ruler-drawn square!)
        self._carve_organic_trench_arcs(cx, cz)

        # 8. Concrete Pillbox Bunkers & Fortified Artillery Gun Pits
        self._place_bunkers_and_artillery(cx, cz, rx_c, rz_c, bx_c, bz_c)

        # 9. 250+ Multi-Scale Shell Craters (some with glowing fresh embers, some waterlogged!)
        self._carve_shell_craters(cx, cz)

        # 10. Zero-Dead-Space Street Storytelling: Tents, MG Nests, Telegraph Poles, Armored Wrecks
        self._place_storytelling_props(cx, cz)

        # 11. Shattered Dead Forest
        self._place_dead_trees(cx, cz)

        land_px = int(np.sum(self.height > self.sea_level))
        ridge_px = int(np.sum(self.surface == 8))
        return {
            "status": "ok", "name": self.name, "style": "war_ruins_v13", "size": [S, S],
            "seed": self.seed, "min_y": int(self.height.min()), "max_y": int(self.height.max()),
            "land_coverage_pct": round(100.0 * land_px / (S * S), 1),
            "ridge_share_of_land_pct": round(100.0 * ridge_px / max(1, land_px), 1),
            "buildings_count": len(self.buildings), "bunkers_count": len(self.bunkers),
            "trench_cells": len(self.trench_cells), "barbed_wire_cells": len(self.wire_cells),
            "shell_craters": len(self.craters), "field_tents": len(self.tents),
            "mg_nests": len(self.mg_nests), "telegraph_poles": len(self.poles),
            "armored_wrecks": len(self.wrecks), "artillery_pits": len(self.artillery),
            "dead_trees": len(self.dead_trees), "generation_seconds": round(time.time() - t0, 2),
        }

    def _mark_road(self, x: int, z: int) -> None:
        if 4 <= x < self.size - 4 and 4 <= z < self.size - 4 and self.surface[z, x] != 6:
            self.surface[z, x] = 3

    def _place_city_buildings(self, cx: int, cz: int) -> None:
        self.buildings.append({
            "id": "b_cathedral", "type": "ruined_cathedral",
            "x": cx - 13, "z": cz - 18, "w": 26, "d": 36, "h": 24,
            "damage": 0.40, "facing": "south",
        })
        block_ranges = [(-132, -108), (-100, -76), (-68, -44), (-34, -8), (8, 34), (44, 68), (76, 100), (108, 132)]
        bid_num = 1
        for bx0, bx1 in block_ranges:
            for bz0, bz1 in block_ranges:
                if abs((bx0 + bx1) // 2) < 40 and abs((bz0 + bz1) // 2) < 40:
                    continue
                x0, x1, z0, z1 = cx + bx0, cx + bx1, cz + bz0, cz + bz1
                is_factory = (bx0 >= 70 and bz0 <= 0)
                is_depot = (bx0 >= 40 and bz0 >= 70)
                if is_factory and self.rng.random() < 0.55:
                    self.buildings.append({
                        "id": f"b_{bid_num}", "type": "ruined_factory",
                        "x": x0 + 1, "z": z0 + 1, "w": x1 - x0 - 2, "d": z1 - z0 - 2,
                        "h": self.rng.randint(12, 16), "damage": self.rng.uniform(0.32, 0.52),
                        "facing": self.rng.choice(["north", "south", "east", "west"]),
                    })
                    bid_num += 1
                    continue
                mx, mz = (x0 + x1) // 2, (z0 + z1) // 2
                for px, pz, pw, pd in [
                    (x0 + 1, z0 + 1, mx - x0 - 2, mz - z0 - 2),
                    (mx + 1, z0 + 1, x1 - mx - 2, mz - z0 - 2),
                    (x0 + 1, mz + 1, mx - x0 - 2, z1 - mz - 2),
                    (mx + 1, mz + 1, x1 - mx - 2, z1 - mz - 2),
                ]:
                    if pw < 8 or pd < 8 or self.height[pz + pd // 2, px + pw // 2] <= self.sea_level + 1:
                        continue
                    if self.rng.random() < 0.09:
                        # Turn open courtyard into a military camp tent instead of dead space!
                        self.tents.append((px + pw // 2, pz + pd // 2, self.rng.choice(["green_wool", "brown_wool"]), self.rng.random() < 0.35))
                        continue
                    btype = "ruined_warehouse" if is_depot else self.rng.choice([
                        "ruined_apartment", "ruined_apartment", "ruined_brick_block", "ruined_townhouse"
                    ])
                    floors = self.rng.choice([2, 2, 3, 3, 4]) if "apartment" in btype or "brick" in btype else self.rng.choice([2, 2, 3])
                    self.buildings.append({
                        "id": f"b_{bid_num}", "type": btype,
                        "x": px, "z": pz, "w": pw, "d": pd,
                        "h": floors * 4 + 2, "damage": self.rng.uniform(0.28, 0.60),
                        "facing": self.rng.choice(["north", "south", "east", "west"]),
                    })
                    bid_num += 1

    def _carve_organic_trench_arcs(self, cx: int, cz: int) -> None:
        """
        Carve organic, contour-hugging curved defensive trench arcs (Inner Support + Outer Frontline)
        built out of orthogonal 90-degree fire-bays & traverses — ZERO artificial ruler-drawn squares!
        """
        S = self.size
        # Two undulating rings whose radius warps organically with angle & terrain!
        for ring_idx, base_r in enumerate((192.0, 265.0)):
            steps = 720
            prev_pt: Optional[Tuple[int, int]] = None
            for i in range(steps + 1):
                ang = (2.0 * math.pi * i) / steps
                # Organic contour wave + zigzag fire-bay modulation (square-wave orthogonal jogs!)
                contour = 22.0 * math.sin(ang * 3.0 + 0.5 + ring_idx) + 14.0 * math.cos(ang * 5.0 - 0.8)
                zigzag = 4.5 if (int(ang * 28.0) % 2 == 0) else -4.5
                r = base_r + contour + zigzag
                tx = int(round(cx + math.cos(ang) * r))
                tz = int(round(cz + math.sin(ang) * r))
                if not (16 <= tx < S - 16 and 16 <= tz < S - 16):
                    prev_pt = None
                    continue
                if self.height[tz, tx] <= self.sea_level + 3 or self.surface[tz, tx] == 6:
                    prev_pt = None
                    continue
                # Connect to previous point strictly orthogonally (L-step X then Z)
                pts = [(tx, tz)]
                if prev_pt is not None and abs(tx - prev_pt[0]) + abs(tz - prev_pt[1]) < 24:
                    px, pz = prev_pt
                    sx = 1 if tx >= px else -1
                    for xx in range(px, tx + sx, sx):
                        pts.append((xx, pz))
                    sz = 1 if tz >= pz else -1
                    for zz in range(pz, tz + sz, sz):
                        pts.append((tx, zz))
                prev_pt = (tx, tz)

                # Outward normal for sandbags & barbed wire
                fx = 1 if math.cos(ang) > 0.35 else (-1 if math.cos(ang) < -0.35 else 0)
                fz = 1 if math.sin(ang) > 0.35 else (-1 if math.sin(ang) < -0.35 else 0)
                for (ux, uz) in pts:
                    if not (14 <= ux < S - 14 and 14 <= uz < S - 14):
                        continue
                    if self.height[uz, ux] <= self.sea_level + 3 or self.surface[uz, ux] == 6:
                        continue
                    for oz in (-1, 0, 1):
                        for ox in (-1, 0, 1):
                            self.trench_cells.add((ux + ox, uz + oz))
                    # Periodic timber-roofed dugout shelters every ~28 blocks
                    if (i % 24 in (0, 1, 2)):
                        for oz in (-1, 0, 1):
                            for ox in (-1, 0, 1):
                                self.dugout_cells.add((ux + ox, uz + oz))
                    # Sandbags on front/rear parapet
                    for d in (-2, 2):
                        sx2, sz2 = ux + fx * d, uz + fz * d
                        if 10 <= sx2 < S - 10 and 10 <= sz2 < S - 10:
                            self.sandbag_cells.add((sx2, sz2))
                    # Multi-row barbed wire out in No-Man's-Land
                    for wd in (5, 7, 9):
                        wx2, wz2 = ux + fx * wd, uz + fz * wd
                        if 10 <= wx2 < S - 10 and 10 <= wz2 < S - 10 and self.height[wz2, wx2] > self.sea_level + 1:
                            if (wx2 + wz2 + ring_idx) % 2 == 0:
                                self.wire_cells.add((wx2, wz2))

        # 8 Radial Orthogonal Communication Trenches linking city perimeter -> support -> frontline
        for ang_deg in (25, 65, 115, 155, 205, 245, 295, 335):
            ang = math.radians(ang_deg)
            for r in range(152, 285, 2):
                ux = int(round(cx + math.cos(ang) * r))
                uz = int(round(cz + math.sin(ang) * r))
                if 16 <= ux < S - 16 and 16 <= uz < S - 16 and self.height[uz, ux] > self.sea_level + 3 and self.surface[uz, ux] != 6:
                    for oz in (-1, 0, 1):
                        for ox in (-1, 0, 1):
                            self.trench_cells.add((ux + ox, uz + oz))

        self.sandbag_cells -= self.trench_cells
        self.wire_cells -= self.trench_cells
        self.wire_cells -= self.sandbag_cells
        for (tx, tz) in self.trench_cells:
            self.surface[tz, tx] = 5

    def _place_bunkers_and_artillery(self, cx: int, cz: int, rx_c: int, rz_c: int, bx_c: int, bz_c: int) -> None:
        # 20 Concrete Pillbox Bunkers around key trench salients & road approaches
        for ang_deg in range(0, 360, 22):
            ang = math.radians(ang_deg)
            r = 200 if (ang_deg % 44 == 0) else 268
            bx = int(cx + math.cos(ang) * r)
            bz = int(cz + math.sin(ang) * r)
            if 24 <= bx < self.size - 24 and 24 <= bz < self.size - 24:
                by = int(self.height[bz, bx])
                if by > self.sea_level + 3 and self.surface[bz, bx] != 6:
                    facing = "north" if math.sin(ang) < -0.5 else ("south" if math.sin(ang) > 0.5 else ("east" if math.cos(ang) > 0 else "west"))
                    self.bunkers.append((bx, by, bz, facing))
        # 6 Fortified Artillery Gun Pits on NW Artillery Escarpment & SE Lookout Bluff
        for (ax, az) in [
            (rx_c, rz_c), (rx_c - 18, rz_c + 12), (rx_c + 16, rz_c + 16), (rx_c + 4, rz_c - 18),
            (bx_c, bz_c), (bx_c - 16, bz_c - 12),
        ]:
            if 24 <= ax < self.size - 24 and 24 <= az < self.size - 24 and self.height[az, ax] > self.sea_level + 4:
                self.artillery.append((ax, az))

    def _carve_shell_craters(self, cx: int, cz: int) -> None:
        S = self.size
        attempts = 0
        while len(self.craters) < 260 and attempts < 3000:
            attempts += 1
            x, z = self.rng.randint(60, S - 60), self.rng.randint(60, S - 60)
            r_c = math.hypot(x - cx, z - cz)
            if r_c < 148 and self.surface[z, x] != 3:
                continue
            if self.height[z, x] <= self.sea_level + 3 or self.surface[z, x] == 6 or (x, z) in self.trench_cells:
                continue
            rad = self.rng.randint(3, 8) if r_c > 165 else self.rng.randint(2, 4)
            fresh = (self.rng.random() < 0.22)
            self.craters.append((x, z, rad, fresh))
            depth = max(2, rad // 2 + 1)
            for oz in range(-rad - 1, rad + 2):
                for ox in range(-rad - 1, rad + 2):
                    nx, nz = x + ox, z + oz
                    if not (4 <= nx < S - 4 and 4 <= nz < S - 4) or (nx, nz) in self.trench_cells:
                        continue
                    d = math.hypot(ox, oz)
                    if d <= rad:
                        bowl = int(round(depth * (1.0 - (d / rad) ** 2)))
                        self.height[nz, nx] = max(self.sea_level - 2, self.height[nz, nx] - bowl)
                        self.surface[nz, nx] = 2
                    elif d <= rad + 1.2:
                        self.height[nz, nx] += 1

    def _place_storytelling_props(self, cx: int, cz: int) -> None:
        # 1. Cathedral Square Red-Cross Aid Tents, Command Tent & Sandbag Perimeter (ZERO empty plaza!)
        self.tents.extend([
            (cx - 24, cz + 14, "white_wool", True),
            (cx + 24, cz + 14, "green_wool", False),
            (cx - 24, cz - 14, "brown_wool", False),
            (cx + 24, cz - 14, "white_wool", True),
        ])
        # 2. Street-Corner Sandbag MG Nests & Czech Hedgehogs at major intersections
        for ix in (-104, -40, 0, 40, 104):
            for iz in (-104, -40, 40, 104):
                if abs(ix) < 35 and abs(iz) < 35:
                    continue
                if (ix + iz) % 80 == 0:
                    self.mg_nests.append((cx + ix + 5, cz + iz + 5, "north" if iz < 0 else "south"))
        # 3. Leaning Wartime Telegraph Poles along every main boulevard & approach road
        for p in range(-280, 281, 22):
            if abs(p) > 34:
                self.poles.append((cx + p, cz - 6, self.rng.random() < 0.35))
                self.poles.append((cx - 6, cz + p, self.rng.random() < 0.35))
        # 4. Detailed 7x5 Smoking Armored Tank Wrecks along avenues & No-Man's-Land
        for wx, wz, f in [
            (cx, cz + 29, "south"), (cx, cz - 58, "north"), (cx + 62, cz, "east"), (cx - 62, cz, "west"),
            (cx + 120, cz - 104, "east"), (cx - 104, cz - 72, "north"), (cx + 104, cz + 72, "south"),
            (cx + 228, cz - 8, "east"), (cx - 228, cz + 10, "west"), (cx + 10, cz - 230, "north"),
            (cx - 12, cz + 225, "south"), (cx + 205, cz + 150, "south"), (cx - 205, cz - 145, "north"),
            (cx + 165, cz - 175, "east"), (cx - 165, cz + 175, "west"),
        ]:
            if 24 <= wx < self.size - 24 and 24 <= wz < self.size - 24 and self.height[wz, wx] > self.sea_level + 1:
                self.wrecks.append((wx, wz, f))

    def _place_dead_trees(self, cx: int, cz: int) -> None:
        S = self.size
        for _ in range(1800):
            x, z = self.rng.randint(35, S - 35), self.rng.randint(35, S - 35)
            if math.hypot(x - cx, z - cz) < 165:
                continue
            if self.height[z, x] <= self.sea_level + 2 or self.surface[z, x] in (3, 5, 6):
                continue
            if (x, z) in self.trench_cells or (x, z) in self.wire_cells:
                continue
            self.dead_trees.append((x, z, self.rng.randint(4, 10)))


# ---------------------------------------------------------------------------
# 2. 5-Layer Pro-Builder Ruined Architecture (Vertical Gradients, Recessed Windows,
#    Pilasters, Cornices, Collapsed Roof Rafters, Partitioned Rooms & Rubble Cones)
# ---------------------------------------------------------------------------

def stamp_5layer_ruined_building(
    vox: Dict[Tuple[int, int, int], int],
    reg: BlockRegistry,
    b: Dict[str, Any],
    height: np.ndarray,
) -> List[Dict[str, Any]]:
    bx, bz, w, d, h = b["x"], b["z"], b["w"], b["d"], b["h"]
    btype, dmg = b["type"], b["damage"]
    rng = random.Random(atm.pos_hash(bx, 13, bz))
    by = int(height[bz + d // 2, bx + w // 2])

    # Layer 2: Bottom-to-Top Vertical Weathering Gradient
    base_pal = [reg.get("deepslate_bricks"), reg.get("tuff"), reg.get("mossy_cobblestone"), reg.get("cobblestone")]
    if btype == "ruined_cathedral":
        mid_pal = [reg.get("stone_bricks"), reg.get("cracked_stone_bricks"), reg.get("mossy_stone_bricks"), reg.get("andesite")]
        top_pal = [reg.get("andesite"), reg.get("cracked_stone_bricks"), reg.get("cobblestone")]
        trim = reg.get("polished_deepslate")
        cornice = reg.get("stone_brick_slab", {"type": "top"})
        sill_n = reg.get("stone_brick_stairs", {"facing": "south", "half": "top"})
        sill_s = reg.get("stone_brick_stairs", {"facing": "north", "half": "top"})
        floor_blk = reg.get("stone_bricks")
    elif btype in ("ruined_factory", "ruined_brick_block"):
        mid_pal = [reg.get("bricks"), reg.get("bricks"), reg.get("granite"), reg.get("terracotta"), reg.get("cracked_stone_bricks")]
        top_pal = [reg.get("granite"), reg.get("bricks"), reg.get("cobblestone")]
        trim = reg.get("deepslate_bricks")
        cornice = reg.get("deepslate_brick_slab", {"type": "top"})
        sill_n = reg.get("brick_stairs", {"facing": "south", "half": "top"})
        sill_s = reg.get("brick_stairs", {"facing": "north", "half": "top"})
        floor_blk = reg.get("spruce_planks")
    else:
        mid_pal = [reg.get("gray_concrete"), reg.get("light_gray_concrete"), reg.get("stone_bricks"), reg.get("cracked_stone_bricks")]
        top_pal = [reg.get("andesite"), reg.get("light_gray_terracotta"), reg.get("cobblestone")]
        trim = reg.get("stone_bricks")
        cornice = reg.get("stone_brick_slab", {"type": "top"})
        sill_n = reg.get("stone_brick_stairs", {"facing": "south", "half": "top"})
        sill_s = reg.get("stone_brick_stairs", {"facing": "north", "half": "top"})
        floor_blk = reg.get("spruce_planks")

    char_pal = [reg.get("blackstone"), reg.get("basalt"), reg.get("coal_block"), reg.get("deepslate")]
    rubble_pal = [
        reg.get("cobblestone"), reg.get("mossy_cobblestone"), reg.get("gravel"),
        reg.get("andesite"), reg.get("stone_brick_slab", {"type": "bottom"}),
        reg.get("cobblestone_wall"), reg.get("brick_stairs", {"facing": "north", "half": "bottom"}),
    ]
    glass = reg.get("gray_stained_glass_pane")
    bars = reg.get("iron_bars")
    cobweb = reg.get("cobweb")
    rafter_x = reg.get("spruce_log", {"axis": "x"})
    rafter_z = reg.get("spruce_log", {"axis": "z"})
    spruce_slab = reg.get("spruce_slab", {"type": "bottom"})
    lantern = reg.get("lantern", {"hanging": "false"})
    campfire = reg.get("campfire", {"lit": "true"})

    # Blast centers
    blasts = []
    for _ in range(2 if btype == "ruined_cathedral" else 1):
        side = rng.randint(0, 3)
        ex = bx + rng.randint(2, max(2, w - 3)) if side < 2 else (bx + 1 if side == 2 else bx + w - 2)
        ez = (bz + 1 if side == 0 else bz + d - 2) if side < 2 else bz + rng.randint(2, max(2, d - 3))
        blasts.append((ex, by + rng.randint(h // 2, h), ez, rng.uniform(4.5, max(5.5, min(w, d) * 0.52))))

    def is_blasted(wx: int, wy: int, wz: int) -> Tuple[bool, bool]:
        if wy <= by + 1:
            return False, False
        for (ex, ey, ez, er) in blasts:
            dist = math.sqrt((wx - ex) ** 2 + ((wy - ey) * 0.85) ** 2 + (wz - ez) ** 2)
            jit = ((atm.pos_hash(wx, wy, wz) % 100) / 100.0 - 0.5) * 1.6
            if dist + jit < er * (0.72 + dmg * 0.42):
                return True, False
            if dist + jit < er * (0.94 + dmg * 0.42):
                return False, True
        return False, False

    # Layer 1: Deep Sloped Foundation Plinth (adapts to hillside terrain!) + Clear Interior
    for z in range(bz - 1, bz + d + 1):
        for x in range(bx - 1, bx + w + 1):
            in_fp = (bx <= x < bx + w and bz <= z < bz + d)
            if in_fp:
                for fy in range(by - 6, by + 1):
                    vox[(x, fy, z)] = base_pal[atm.pos_hash(x, fy, z) % len(base_pal)] if fy < by else floor_blk
                for cy in range(by + 1, by + h + 6):
                    vox[(x, cy, z)] = reg.AIR

    # Layer 2 & 3: Vertical-Gradient Walls + Protruding Pilasters + Cornice Bands + Recessed Shuttered/Silled Windows
    mid_x, mid_z = bx + w // 2, bz + d // 2
    for dy in range(1, h + 1):
        wy = by + dy
        is_floor = (dy % 4 == 0 and dy < h)
        for z in range(bz, bz + d):
            for x in range(bx, bx + w):
                on_x = (x == bx or x == bx + w - 1)
                on_z = (z == bz or z == bz + d - 1)
                if not (on_x or on_z):
                    # Layer 5: Partitioned Interiors (floor joists + interior room dividing wall + doorway!)
                    if is_floor:
                        dest, _ = is_blasted(x, wy, z)
                        if not dest and (((x - bx) % 2 == 0) or ((atm.pos_hash(x, wy, z) % 10) > 2)):
                            vox[(x, wy, z)] = floor_blk
                    elif w >= 11 and x == mid_x and dy < h - 2 and abs(z - mid_z) > 1:
                        dest, _ = is_blasted(x, wy, z)
                        if not dest:
                            vox[(x, wy, z)] = reg.get("spruce_planks") if (dy % 4 != 0) else rafter_z
                    continue

                dest, scorched = is_blasted(x, wy, z)
                if dest:
                    continue
                if dy >= h - 2 and (atm.pos_hash(x, dy, z) % 100) < int(dmg * 70):
                    continue

                # Corner pilasters + intermediate buttresses protruding +1 block outward!
                is_pilaster = (on_x and on_z) or (on_z and (x - bx) % 5 == 0) or (on_x and (z - bz) % 5 == 0)
                if is_pilaster:
                    vox[(x, wy, z)] = char_pal[atm.pos_hash(x, wy, z) % len(char_pal)] if scorched else trim
                    if dy <= h - 2 and (on_x and on_z):
                        # External buttress relief on corners
                        ox = -1 if x == bx else 1
                        oz = -1 if z == bz else 1
                        if dy <= 2:
                            vox[(x + ox, wy, z)] = base_pal[0]
                            vox[(x, wy, z + oz)] = base_pal[0]
                    continue

                # Arched Ground Doorways
                if dy in (1, 2, 3) and ((on_z and abs(x - mid_x) <= 1) or (on_x and abs(z - mid_z) <= 1)):
                    if dy == 3 and (abs(x - mid_x) == 1 or abs(z - mid_z) == 1):
                        vox[(x, wy, z)] = cornice  # arch corner bracket!
                    continue

                # Horizontal Stringcourse / Cornice Band between floors (external slab overhang!)
                if is_floor:
                    vox[(x, wy, z)] = trim
                    if on_z:
                        oz = -1 if z == bz else 1
                        vox[(x, wy, z + oz)] = cornice
                    elif on_x:
                        ox = -1 if x == bx else 1
                        vox[(x + ox, wy, z)] = cornice
                    continue

                # Recessed Windows with External Sills & Lintels!
                if (dy % 4 in (2, 3)) and dy < h - 1:
                    along = (x - bx) if on_z else (z - bz)
                    span = w if on_z else d
                    if 2 <= along <= span - 3 and (along % 3 == 0):
                        r = atm.pos_hash(x, wy, z) % 10
                        if r < 4:
                            vox[(x, wy, z)] = glass
                        elif r < 6:
                            vox[(x, wy, z)] = bars
                        elif r == 6:
                            vox[(x, wy, z)] = cobweb
                        # External stair sill below lower window pane!
                        if dy % 4 == 2 and on_z:
                            oz = -1 if z == bz else 1
                            vox[(x, wy - 1, z + oz)] = sill_n if oz < 0 else sill_s
                        continue

                # Vertical Weathering Gradient selection
                if scorched and (atm.pos_hash(x, wy, z) % 3 == 0):
                    vox[(x, wy, z)] = char_pal[atm.pos_hash(x, wy, z) % len(char_pal)]
                elif dy <= 2:
                    vox[(x, wy, z)] = base_pal[atm.pos_hash(x, wy, z) % len(base_pal)]
                elif dy >= h - 4:
                    vox[(x, wy, z)] = top_pal[atm.pos_hash(x, wy, z) % len(top_pal)]
                else:
                    vox[(x, wy, z)] = mid_pal[atm.pos_hash(x, wy, z) % len(mid_pal)]

    # Layer 4: Collapsed Pitched Roof Trusses & Exposed Rafters
    for x in range(bx, bx + w, 3):
        for z in range(bz, bz + d):
            dest, _ = is_blasted(x, by + h + 1, z)
            if not dest and (atm.pos_hash(x, h, z) % 10) < 6:
                ry = by + h + 1 + min(z - bz, bz + d - 1 - z) // 2
                if ry < by + h + 5:
                    vox[(x, ry, z)] = rafter_z if (z % 2 == 0) else spruce_slab

    # Special Landmark Silhouettes: Gothic Ruined Cathedral Spire / Factory Smokestack
    if btype == "ruined_cathedral":
        tx0, tz0 = bx + w // 2 - 4, bz + 1
        for dy in range(1, 36):
            wy = by + dy
            for tz in range(tz0, tz0 + 8):
                for tx in range(tx0, tx0 + 8):
                    if tx in (tx0, tx0 + 7) or tz in (tz0, tz0 + 7):
                        if dy > 24 and tx >= tx0 + 4 and (atm.pos_hash(tx, wy, tz) % 10 < 7):
                            continue
                        if dy % 5 in (2, 3) and (tx in (tx0 + 3, tx0 + 4) or tz in (tz0 + 3, tz0 + 4)):
                            vox[(tx, wy, tz)] = bars if dy > 16 else reg.get("blue_stained_glass_pane")
                        else:
                            vox[(tx, wy, tz)] = trim if (tx in (tx0, tx0 + 7) and tz in (tz0, tz0 + 7)) else mid_pal[atm.pos_hash(tx, wy, tz) % len(mid_pal)]
        # Sandbag defensive breastwork inside cathedral entrance
        for sx in range(bx + 3, bx + w - 3):
            if abs(sx - mid_x) > 2:
                vox[(sx, by + 1, bz + d - 2)] = reg.get("smooth_sandstone")
                vox[(sx, by + 2, bz + d - 2)] = reg.get("sandstone_slab", {"type": "bottom"})
    elif btype == "ruined_factory":
        sx0, sz0 = bx + 1, bz + 1
        for dy in range(1, 26):
            wy = by + dy
            for sz in range(sz0, sz0 + 4):
                for sx in range(sx0, sx0 + 4):
                    if sx in (sx0, sx0 + 3) or sz in (sz0, sz0 + 3):
                        if dy > 22 and sx == sx0 + 3:
                            continue
                        vox[(sx, wy, sz)] = reg.get("bricks") if dy < 20 else reg.get("basalt")
        vox[(sx0 + 1, by + 24, sz0 + 1)] = campfire

    # Wall-Hugging Rubble Cones spilling naturally onto streets around blast zones!
    for (ex, ey, ez, er) in blasts:
        rr = int(min(6, er * 0.85))
        for oz in range(-rr, rr + 1):
            for ox in range(-rr, rr + 1):
                dd = math.hypot(ox, oz)
                if dd <= rr:
                    rx, rz = ex + ox, ez + oz
                    if 4 <= rx < height.shape[1] - 4 and 4 <= rz < height.shape[0] - 4:
                        gy = int(height[rz, rx])
                        ph = max(1, int((rr - dd) * 0.72))
                        for py in range(1, ph + 1):
                            if (atm.pos_hash(rx, py, rz) % 10) < 7:
                                vox[(rx, gy + py, rz)] = rubble_pal[atm.pos_hash(rx, gy + py, rz) % len(rubble_pal)]

    # Layer 5: Wooden Staircase + Lived-In Survivor Storytelling + Grounded Loot Chests
    chests_here: List[Dict[str, Any]] = []
    # Interior wooden stair flight connecting floor 1 -> floor 2
    if w >= 9 and d >= 9:
        st_blk = reg.get("spruce_stairs", {"facing": "east", "half": "bottom"})
        for s in range(4):
            vox[(bx + 2 + s, by + 1 + s, bz + 2)] = st_blk
    # Survivor crates, lantern, occasional campfire
    ix, iz = bx + 2, bz + d - 3
    vox[(ix, by + 1, iz)] = reg.get("barrel", {"facing": "up"})
    vox[(ix + 1, by + 1, iz)] = reg.get("crafting_table")
    vox[(ix, by + 2, iz)] = lantern
    if rng.random() < 0.45:
        vox[(mid_x, by + 1, mid_z)] = campfire

    tier = 3 if btype == "ruined_cathedral" else (2 if btype in ("ruined_factory", "ruined_warehouse") else (2 if rng.random() < 0.35 else 1))
    lt = {1: "mc_br_map:chests/tier1_common", 2: "mc_br_map:chests/tier2_rare", 3: "mc_br_map:chests/tier3_epic"}[tier]
    cx_c, cz_c = bx + w - 3, bz + d - 3
    vox[(cx_c, by, cz_c)] = floor_blk
    vox[(cx_c, by + 1, cz_c)] = reg.get("chest", {"facing": "north", "type": "single"})
    vox[(cx_c, by + 2, cz_c)] = reg.AIR
    chests_here.append({"x": cx_c, "y": by + 1, "z": cz_c, "facing": "north", "tier": tier, "loot_table": lt, "building_id": b["id"]})
    return chests_here


def export_war_ruins_world_v13(world: WarRuinsWorldV13, out_dir: str) -> Dict[str, Any]:
    t0 = time.time()
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    wdir = out_p / f"{world.name.replace(' ', '_')}_1.21+"
    rdir = wdir / "region"
    rdir.mkdir(parents=True, exist_ok=True)

    reg = BlockRegistry()
    vox: Dict[Tuple[int, int, int], int] = {}

    # 1. Stamp 5-Layer Pro-Builder Ruined Buildings
    for b in world.buildings:
        world.chests.extend(stamp_5layer_ruined_building(vox, reg, b, world.height))

    # 2. Stamp Organic Contour Trenches, Timber-Roofed Dugouts, Sandbags, Barbed Wire
    S, H = world.size, world.height
    spruce_planks, spruce_slab = reg.get("spruce_planks"), reg.get("spruce_slab", {"type": "bottom"})
    spruce_log, stripped_spruce = reg.get("spruce_log", {"axis": "y"}), reg.get("stripped_spruce_log", {"axis": "y"})
    sandbag, sb_slab = reg.get("smooth_sandstone"), reg.get("sandstone_slab", {"type": "bottom"})
    cobweb, spruce_fence, iron_bars, mud = reg.get("cobweb"), reg.get("spruce_fence"), reg.get("iron_bars"), reg.get("mud")
    lantern = reg.get("lantern", {"hanging": "false"})

    for (tx, tz) in world.trench_cells:
        gy = int(H[tz, tx])
        fy = gy - 3
        is_edge = any((tx + dx, tz + dz) not in world.trench_cells for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        vox[(tx, fy - 1, tz)] = mud
        vox[(tx, fy, tz)] = spruce_planks if is_edge else spruce_slab
        for wy in range(fy + 1, gy + 3):
            vox[(tx, wy, tz)] = reg.AIR
        if is_edge and (tx + tz) % 4 == 0:
            for wy in range(fy, gy + 1):
                vox[(tx, wy, tz)] = spruce_log
            if (tx * 3 + tz * 7) % 16 == 0:
                vox[(tx, gy + 1, tz)] = lantern
        elif is_edge and (tx + tz) % 4 == 2:
            vox[(tx, fy + 1, tz)] = spruce_planks
        # Overhead timber-and-sandbag dugout roofs!
        if (tx, tz) in world.dugout_cells:
            vox[(tx, gy, tz)] = reg.get("spruce_log", {"axis": "x"})
            vox[(tx, gy + 1, tz)] = sandbag

    for (sx, sz) in world.sandbag_cells:
        gy = int(H[sz, sx])
        vox[(sx, gy + 1, sz)] = sandbag
        if (atm.pos_hash(sx, 2, sz) % 3) != 0:
            vox[(sx, gy + 2, sz)] = sb_slab

    for (wx, wz) in world.wire_cells:
        gy = int(H[wz, wx])
        m = (wx + wz) % 3
        if m == 0:
            vox[(wx, gy + 1, wz)] = spruce_fence
            vox[(wx, gy + 2, wz)] = cobweb
        elif m == 1:
            vox[(wx, gy + 1, wz)] = cobweb
        else:
            vox[(wx, gy + 1, wz)] = iron_bars

    # 3. Concrete Pillboxes, Artillery Gun Pits, Tents, MG Nests, Telegraph Poles, Tank Wrecks, Smoking Craters, Dead Trees
    conc = [reg.get("gray_concrete"), reg.get("stone_bricks"), reg.get("cracked_stone_bricks"), reg.get("andesite")]
    for idx, (bx, by, bz, facing) in enumerate(world.bunkers):
        for dz in range(-4, 5):
            for dx in range(-4, 5):
                x, z = bx + dx, bz + dz
                for fy in range(by - 3, by + 1):
                    vox[(x, fy, z)] = reg.get("andesite")
                for dy in range(1, 5):
                    wy = by + dy
                    edge = (abs(dx) == 4 or abs(dz) == 4)
                    if dy == 4:
                        vox[(x, wy, z)] = conc[0]
                        if edge:
                            vox[(x, wy + 1, z)] = sandbag
                    elif edge:
                        if dy == 2 and abs(dx) <= 2 and abs(dz) <= 2:
                            vox[(x, wy, z)] = iron_bars
                        elif dy in (1, 2) and ((facing == "north" and dz == 4 and dx == 0) or (facing == "south" and dz == -4 and dx == 0) or (facing == "east" and dx == -4 and dz == 0) or (facing == "west" and dx == 4 and dz == 0)):
                            vox[(x, wy, z)] = reg.AIR
                        else:
                            vox[(x, wy, z)] = conc[atm.pos_hash(x, wy, z) % len(conc)]
                    else:
                        vox[(x, wy, z)] = reg.AIR
        vox[(bx, by + 3, bz)] = reg.get("lantern", {"hanging": "true"})
        vox[(bx - 2, by + 1, bz - 2)] = reg.get("barrel", {"facing": "up"})
        vox[(bx + 2, by, bz + 2)] = reg.get("andesite")
        vox[(bx + 2, by + 1, bz + 2)] = reg.get("chest", {"facing": "north", "type": "single"})
        vox[(bx + 2, by + 2, bz + 2)] = reg.AIR
        world.chests.append({"x": bx + 2, "y": by + 1, "z": bz + 2, "facing": "north", "tier": 2, "loot_table": "mc_br_map:chests/tier2_rare", "building_id": f"bunker_{idx}"})

    for (ax, az) in world.artillery:
        atm.stamp_ruined_artillery(vox, reg, ax, int(H[az, ax]), az)
    for (tx, tz, col, med) in world.tents:
        atm.stamp_field_tent(vox, reg, tx, int(H[tz, tx]), tz, color=col, medical=med)
    for (mx, mz, f) in world.mg_nests:
        atm.stamp_sandbag_mg_nest(vox, reg, mx, int(H[mz, mx]), mz, facing=f)
    for (px, pz, lean) in world.poles:
        if 12 <= px < S - 12 and 12 <= pz < S - 12 and H[pz, px] > world.sea_level + 1:
            atm.stamp_telegraph_pole(vox, reg, px, int(H[pz, px]), pz, leaning=lean)
    for (wx, wz, f) in world.wrecks:
        atm.stamp_armored_wreck(vox, reg, wx, int(H[wz, wx]), wz, facing=f)
    for (cx_c, cz_c, rad, fresh) in world.craters:
        if rad >= 4:
            atm.stamp_smoking_crater_core(vox, reg, cx_c, int(H[cz_c, cx_c]), cz_c, fresh=fresh)

    dark_log, basalt = reg.get("dark_oak_log", {"axis": "y"}), reg.get("basalt")
    for (tx, tz, th) in world.dead_trees:
        gy = int(H[tz, tx])
        if gy <= world.sea_level + 1:
            continue
        trunk = stripped_spruce if (atm.pos_hash(tx, 1, tz) % 2 == 0) else dark_log
        for dy in range(1, th + 1):
            vox[(tx, gy + dy, tz)] = basalt if (dy == th and (atm.pos_hash(tx, dy, tz) % 3 == 0)) else trunk
        if th >= 5:
            vox[(tx + 1, gy + th - 1, tz)] = trunk
        if th >= 7:
            vox[(tx - 1, gy + th - 2, tz)] = trunk

    # 4. Write 1.21.1+ Anvil .mca Chunks centered at (0, 0)
    off = world.origin_off
    chests_by_chunk: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}
    for c in world.chests:
        chests_by_chunk.setdefault(((int(c["x"]) + off) >> 4, (int(c["z"]) + off) >> 4), []).append(c)
    vox_by_chunk: Dict[Tuple[int, int], Dict[Tuple[int, int, int], int]] = {}
    for (wx, wy, wz), bid in vox.items():
        if 0 <= wx < S and 0 <= wz < S and 0 <= wy < 250:
            wwx, wwz = wx + off, wz + off
            vox_by_chunk.setdefault((wwx >> 4, wwz >> 4), {})[(wwx & 15, wy, wwz & 15)] = bid

    b_bed, b_stone, b_dirt, b_water = reg.get("bedrock"), reg.get("stone"), reg.get("dirt"), reg.get("water")
    b_grass, b_cdirt, b_podzol, b_mud, b_pmud = reg.get("grass_block"), reg.get("coarse_dirt"), reg.get("podzol"), reg.get("mud"), reg.get("packed_mud")
    b_gravel, b_cobble, b_and = reg.get("gravel"), reg.get("cobblestone"), reg.get("andesite")
    b_gconc, b_gwool, b_sbrick, b_cbrick = reg.get("gray_concrete"), reg.get("gray_wool"), reg.get("stone_bricks"), reg.get("cracked_stone_bricks")
    b_basalt, b_blackstone = reg.get("basalt"), reg.get("blackstone")
    b_sgrass, b_fern, b_poppy, b_gcarp, b_mcarp = reg.get("short_grass"), reg.get("fern"), reg.get("poppy"), reg.get("gray_carpet"), reg.get("moss_carpet")

    c_min, c_max = off >> 4, (S + off) >> 4
    r_min, r_max = c_min >> 5, ((c_max - 1) >> 5) + 1
    total_chunks = 0

    for rz in range(r_min, r_max):
        for rx in range(r_min, r_max):
            locs, stamps, body = bytearray(4096), bytearray(4096), bytearray()
            cur_sector, now_ts = 2, int(time.time())
            for lcz in range(32):
                cz = rz * 32 + lcz
                if not (c_min <= cz < c_max): continue
                for lcx in range(32):
                    cx = rx * 32 + lcx
                    if not (c_min <= cx < c_max): continue
                    x0, z0 = cx * 16 - off, cz * 16 - off
                    cvox = vox_by_chunk.get((cx, cz), {})
                    cchests = chests_by_chunk.get((cx, cz), [])
                    max_y = max([int(H[z0:z0 + 16, x0:x0 + 16].max()) + 4] + [y for (_, y, _) in cvox] + [84])
                    num_sec = min(14, (max_y // 16) + 1)
                    sec_blocks = [[reg.AIR] * 4096 for _ in range(num_sec)]

                    for lz in range(16):
                        wz = z0 + lz
                        for lx in range(16):
                            wx = x0 + lx
                            gy, sc = int(H[wz, wx]), int(world.surface[wz, wx])
                            hv = atm.pos_hash(wx, 0, wz)
                            sec_blocks[0][(lz << 4) | lx] = b_bed
                            for y in range(1, max(2, gy - 3)):
                                if (y >> 4) < num_sec: sec_blocks[y >> 4][((y & 15) << 8) | (lz << 4) | lx] = b_stone
                            for y in range(max(1, gy - 3), gy):
                                if (y >> 4) < num_sec: sec_blocks[y >> 4][((y & 15) << 8) | (lz << 4) | lx] = b_mud if sc in (1, 2, 5) else b_dirt
                            top = (
                                (b_grass if (hv % 4) != 0 else b_cdirt) if sc == 0 else
                                (b_mud, b_pmud, b_cdirt, b_podzol, b_gravel)[hv % 5] if sc == 1 else
                                (b_mud, b_gravel, b_cdirt, b_basalt)[hv % 4] if sc == 2 else
                                (b_gconc, b_gconc, b_gwool, b_cobble, b_gravel, b_and)[hv % 6] if sc == 3 else
                                (b_sbrick, b_cbrick, b_and, b_cobble, b_gravel)[hv % 5] if sc == 4 else
                                b_mud if sc == 5 else
                                (b_gravel if (hv % 2 == 0) else b_mud) if sc in (6, 7) else
                                (b_stone, b_and, b_cobble, b_gravel)[hv % 4] if sc == 8 else
                                (b_basalt, b_blackstone, b_cdirt, b_gravel)[hv % 4]
                            )
                            if 0 <= gy < num_sec * 16:
                                sec_blocks[gy >> 4][((gy & 15) << 8) | (lz << 4) | lx] = top
                            if gy < world.sea_level:
                                for wy in range(gy + 1, world.sea_level + 1):
                                    if wy < num_sec * 16: sec_blocks[wy >> 4][((wy & 15) << 8) | (lz << 4) | lx] = b_water
                            elif gy + 1 < num_sec * 16:
                                r = hv % 100
                                if sc == 0 and r < 28:
                                    sec_blocks[(gy + 1) >> 4][(((gy + 1) & 15) << 8) | (lz << 4) | lx] = b_sgrass if r < 18 else (b_fern if r < 25 else b_poppy)
                                elif sc == 1 and r < 8:
                                    sec_blocks[(gy + 1) >> 4][(((gy + 1) & 15) << 8) | (lz << 4) | lx] = b_mcarp if r < 5 else b_poppy
                                elif sc == 3 and r < 10:
                                    sec_blocks[(gy + 1) >> 4][(((gy + 1) & 15) << 8) | (lz << 4) | lx] = b_gcarp

                    for (lx, wy, lz), bid in cvox.items():
                        if 0 <= (wy >> 4) < num_sec:
                            sec_blocks[wy >> 4][((wy & 15) << 8) | (lz << 4) | lx] = bid

                    sections = []
                    for sy in range(num_sec):
                        arr = sec_blocks[sy]
                        uniq = list(dict.fromkeys(arr))
                        pmap = {bid: i for i, bid in enumerate(uniq)}
                        bs: Dict[str, Tuple[int, Any]] = {"palette": (TAG_LIST, (TAG_COMPOUND, [reg.to_nbt(bid) for bid in uniq]))}
                        if len(uniq) > 1:
                            bs["data"] = (TAG_LONG_ARRAY, pack_longs(np.array([pmap[b] for b in arr], dtype=np.int32), len(uniq)))
                        sections.append({"Y": (TAG_BYTE, sy), "block_states": (TAG_COMPOUND, bs), "biomes": (TAG_COMPOUND, {"palette": (TAG_LIST, (TAG_STRING, ["minecraft:plains"]))})})

                    be_list = [{"id": (TAG_STRING, "minecraft:chest"), "x": (TAG_INT, int(c["x"]) + off), "y": (TAG_INT, int(c["y"])), "z": (TAG_INT, int(c["z"]) + off), "keepPacked": (TAG_BYTE, 0), "LootTable": (TAG_STRING, c["loot_table"])} for c in cchests]
                    c_nbt = encode_nbt_root("", {"DataVersion": (TAG_INT, DATA_VERSION), "xPos": (TAG_INT, cx), "zPos": (TAG_INT, cz), "yPos": (TAG_INT, 0), "Status": (TAG_STRING, "minecraft:full"), "LastUpdate": (TAG_LONG, 0), "InhabitedTime": (TAG_LONG, 0), "isLightOn": (TAG_BYTE, 0), "sections": (TAG_LIST, (TAG_COMPOUND, sections)), "block_entities": (TAG_LIST, (TAG_COMPOUND, be_list))})
                    comp = zlib.compress(c_nbt, level=4)
                    payload = struct.pack(">IB", len(comp) + 1, 2) + comp
                    sectors = (len(payload) + 4095) // 4096
                    body += payload + b"\x00" * (sectors * 4096 - len(payload))
                    idx = (lcx + lcz * 32) * 4
                    struct.pack_into(">I", locs, idx, (cur_sector << 8) | (sectors & 0xFF))
                    struct.pack_into(">I", stamps, idx, now_ts)
                    cur_sector += sectors
                    total_chunks += 1
            with open(rdir / f"r.{rx}.{rz}.mca", "wb") as f:
                f.write(locs); f.write(stamps); f.write(body)

    # 5. Write Stable 1.21.1+ level.dat
    flat_layers = [
        {"block": (TAG_STRING, "minecraft:bedrock"), "height": (TAG_INT, 1)},
        {"block": (TAG_STRING, "minecraft:deepslate"), "height": (TAG_INT, 63)},
        {"block": (TAG_STRING, "minecraft:stone"), "height": (TAG_INT, 40)},
        {"block": (TAG_STRING, "minecraft:sand"), "height": (TAG_INT, 3)},
        {"block": (TAG_STRING, "minecraft:water"), "height": (TAG_INT, max(1, world.sea_level - 42))},
    ]
    spawn_y = int(H[S // 2 + 22, S // 2]) + 2
    with gzip.open(wdir / "level.dat", "wb") as f:
        f.write(encode_nbt_root("", {"Data": (TAG_COMPOUND, {
            "version": (TAG_INT, 19133), "DataVersion": (TAG_INT, DATA_VERSION),
            "Version": (TAG_COMPOUND, {"Id": (TAG_INT, DATA_VERSION), "Name": (TAG_STRING, "1.21.1"), "Series": (TAG_STRING, "main"), "Snapshot": (TAG_BYTE, 0)}),
            "LevelName": (TAG_STRING, world.name), "GameType": (TAG_INT, 1), "Difficulty": (TAG_BYTE, 2),
            "allowCommands": (TAG_BYTE, 1), "initialized": (TAG_BYTE, 1),
            "SpawnX": (TAG_INT, 0), "SpawnY": (TAG_INT, spawn_y), "SpawnZ": (TAG_INT, 22),
            "Time": (TAG_LONG, 6000), "DayTime": (TAG_LONG, 12600), "LastPlayed": (TAG_LONG, int(time.time() * 1000)),
            "raining": (TAG_BYTE, 0), "thundering": (TAG_BYTE, 0),
            "GameRules": (TAG_COMPOUND, {"doDaylightCycle": (TAG_STRING, "false"), "doWeatherCycle": (TAG_STRING, "false"), "doMobSpawning": (TAG_STRING, "false")}),
            "DataPacks": (TAG_COMPOUND, {"Enabled": (TAG_LIST, (TAG_STRING, ["vanilla", "file/mc_br_map"])), "Disabled": (TAG_LIST, (TAG_STRING, []))}),
            "WorldGenSettings": (TAG_COMPOUND, {"bonus_chest": (TAG_BYTE, 0), "generate_features": (TAG_BYTE, 0), "seed": (TAG_LONG, int(world.seed)), "dimensions": (TAG_COMPOUND, {"minecraft:overworld": (TAG_COMPOUND, {"type": (TAG_STRING, "minecraft:overworld"), "generator": (TAG_COMPOUND, {"type": (TAG_STRING, "minecraft:flat"), "settings": (TAG_COMPOUND, {"biome": (TAG_STRING, "minecraft:plains"), "features": (TAG_BYTE, 0), "lakes": (TAG_BYTE, 0), "structure_overrides": (TAG_LIST, (TAG_STRING, [])), "layers": (TAG_LIST, (TAG_COMPOUND, flat_layers))})})})})}),
        })}))

    # 6. Datapack (1.21+ pack_format 48, supported_formats 48..121)
    dp = wdir / "datapacks" / "mc_br_map"
    fdir, ltdir = dp / "data" / "mc_br_map" / "function", dp / "data" / "mc_br_map" / "loot_table" / "chests"
    fdir.mkdir(parents=True, exist_ok=True); ltdir.mkdir(parents=True, exist_ok=True)
    (dp / "pack.mcmeta").write_text(json.dumps({"pack": {"pack_format": 48, "supported_formats": {"min_inclusive": 48, "max_inclusive": 121}, "description": f"{world.name} v13"}}, indent=2), encoding="utf-8")
    for fn, items in [
        ("tier1_common.json", ["minecraft:stone_sword", "minecraft:iron_helmet", "minecraft:bread", "minecraft:crossbow", "minecraft:arrow"]),
        ("tier2_rare.json", ["minecraft:iron_sword", "minecraft:iron_chestplate", "minecraft:shield", "minecraft:cooked_beef", "minecraft:tnt"]),
        ("tier3_epic.json", ["minecraft:diamond_sword", "minecraft:diamond_chestplate", "minecraft:golden_apple", "minecraft:totem_of_undying", "minecraft:ender_pearl"]),
    ]:
        (ltdir / fn).write_text(json.dumps({"pools": [{"rolls": {"min": 3, "max": 6}, "entries": [{"type": "minecraft:item", "name": it, "weight": 8} for it in items]}]}, indent=2), encoding="utf-8")
    (fdir / "refill_chests.mcfunction").write_text("\n".join(f'data merge block {int(c["x"]) + off} {int(c["y"])} {int(c["z"]) + off} {{Items:[],LootTable:"{c["loot_table"]}"}}' for c in world.chests) + "\n", encoding="utf-8")
    info = [f'tellraw @a {{"text":"=== {world.name} v13 | {len(world.buildings)} Ruins | {len(world.bunkers)} Bunkers | {len(world.chests)} Chests ===","color":"gold","bold":true}}']
    for p in world.pois:
        px, pz = int(p["x"]) + off, int(p["z"]) + off
        info.append(f'tellraw @a {{"text":" - {p["label"]}: /function mc_br_map:tp_{p["id"]}","color":"aqua"}}')
        (fdir / f"tp_{p['id']}.mcfunction").write_text(f'tp @s {px} {int(p["y"]) + 3} {pz}\ntitle @s title {{"text":"{p["label"]}","color":"gold"}}\n', encoding="utf-8")
    (fdir / "info.mcfunction").write_text("\n".join(info) + "\n", encoding="utf-8")

    # 7. Render Tactical Map + 3D Isometric Preview
    tac_path = str(out_p / "war_ruins_v13_map.png")
    _render_tactical_map(world, tac_path)
    iso_path = str(out_p / "war_ruins_v13_3d.png")
    _render_3d_closeup(world, vox, reg, iso_path)

    return {
        "world_dir": str(wdir), "chunks_written": total_chunks, "working_loot_chests": len(world.chests),
        "tactical_map_png": tac_path, "preview_3d_png": iso_path, "export_seconds": round(time.time() - t0, 2),
    }


def _render_tactical_map(world: WarRuinsWorldV13, out_png: str) -> None:
    S = world.size
    rgb = np.zeros((S, S, 3), dtype=np.uint8)
    pal = {0: (78, 92, 62), 1: (88, 72, 54), 2: (58, 48, 38), 3: (72, 74, 78), 4: (108, 108, 112), 5: (126, 94, 56), 6: (46, 68, 92), 7: (94, 88, 76), 8: (116, 114, 110), 9: (44, 42, 44)}
    for code, col in pal.items():
        rgb[world.surface == code] = col
    rgb[world.height <= world.sea_level] = (34, 54, 82)
    gy, gx = np.gradient(world.height.astype(np.float32))
    shade = np.clip(1.0 + (-gx * 0.7 - gy * 0.7) * 0.11, 0.62, 1.32)
    rgb = np.clip(rgb.astype(np.float32) * shade[:, :, None], 0, 255).astype(np.uint8)
    for b in world.buildings:
        c = (195, 178, 148) if b["type"] == "ruined_cathedral" else ((155, 86, 72) if "brick" in b["type"] or "factory" in b["type"] else (138, 140, 144))
        rgb[b["z"]:b["z"] + b["d"], b["x"]:b["x"] + b["w"]] = c
    for (bx, _, bz, _) in world.bunkers:
        rgb[bz - 4:bz + 5, bx - 4:bx + 5] = (220, 195, 95)
    for (wx, wz) in world.wire_cells:
        rgb[wz, wx] = (205, 205, 210)
    img = Image.fromarray(rgb)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, S, 34], fill=(18, 20, 24))
    draw.text((14, 10), f"{world.name.upper()} (v13 GEOLOGY & ATMOSPHERE) — {len(world.buildings)} 5-Layer Ruins | {len(world.bunkers)} Bunkers | {len(world.craters)} Craters | {len(world.tents)} Tents", fill=(240, 200, 90))
    for p in world.pois:
        px, pz = p["x"], p["z"]
        draw.ellipse([px - 5, pz - 5, px + 5, pz + 5], fill=(235, 75, 55), outline=(255, 255, 255))
        draw.rectangle([px + 7, pz - 7, px + 7 + len(p["label"]) * 6 + 6, pz + 7], fill=(18, 20, 24))
        draw.text((px + 10, pz - 5), p["label"], fill=(245, 245, 245))
    img.save(out_png)


def _render_3d_closeup(world: WarRuinsWorldV13, vox: Dict[Tuple[int, int, int], int], reg: BlockRegistry, out_png: str) -> None:
    W, H_img = 1280, 720
    img = Image.new("RGB", (W, H_img), (48, 54, 64))
    draw = ImageDraw.Draw(img)
    panels = [
        ("v13 CATHEDRAL ACROPOLIS, AID TENTS & 5-LAYER RUINS", world.size // 2, world.size // 2, 48, 0),
        ("v13 CONTOUR TRENCHES, DUGOUTS, BUNKERS & CRATERS", world.size // 2 + 10, world.size // 2 - 210, 44, W // 2),
    ]
    col_map = {
        "stone_bricks": (128, 128, 130), "cracked_stone_bricks": (112, 112, 115), "mossy_stone_bricks": (102, 118, 96),
        "deepslate_bricks": (74, 74, 80), "polished_deepslate": (68, 68, 76), "tuff": (104, 106, 98),
        "cobblestone": (118, 118, 118), "mossy_cobblestone": (98, 116, 92), "andesite": (136, 136, 138),
        "gray_concrete": (88, 92, 98), "light_gray_concrete": (146, 148, 150), "bricks": (148, 86, 72),
        "granite": (152, 106, 92), "spruce_planks": (114, 84, 52), "spruce_slab": (114, 84, 52),
        "spruce_log": (66, 46, 26), "stripped_spruce_log": (118, 92, 60), "dark_oak_log": (56, 40, 26),
        "smooth_sandstone": (212, 198, 152), "sandstone_slab": (204, 190, 144), "cobweb": (222, 226, 230),
        "iron_bars": (96, 102, 108), "spruce_fence": (104, 76, 46), "mud": (66, 58, 56),
        "basalt": (72, 72, 78), "blackstone": (46, 44, 52), "coal_block": (34, 34, 38),
        "oxidized_cut_copper": (82, 148, 128), "campfire": (245, 140, 48), "magma_block": (225, 92, 28),
        "lantern": (245, 204, 96), "chest": (182, 124, 50), "barrel": (132, 98, 62),
        "white_wool": (232, 232, 232), "red_wool": (176, 44, 38), "green_wool": (84, 108, 44), "brown_wool": (112, 76, 48),
        "blue_stained_glass_pane": (74, 114, 196), "gray_stained_glass_pane": (94, 106, 114),
        "stone_brick_slab": (122, 122, 126), "stone_brick_stairs": (122, 122, 126), "chain": (88, 96, 104),
    }
    for title, cx, cz, rad, x_offset in panels:
        pts = []
        base_h = int(world.height[cz, cx])
        for dz in range(-rad, rad + 1):
            for dx in range(-rad, rad + 1):
                wx, wz = cx + dx, cz + dz
                gy = int(world.height[wz, wx])
                sc = int(world.surface[wz, wx])
                base_col = (78, 90, 62) if sc == 0 else ((84, 70, 54) if sc in (1, 2) else ((72, 74, 78) if sc == 3 else (106, 106, 110)))
                if gy <= world.sea_level: base_col = (44, 68, 96)
                pts.append((dx + dz, dx, gy - base_h, dz, base_col))
                for wy in range(gy - 3, gy + 36):
                    bid = vox.get((wx, wy, wz))
                    if bid is not None and bid != reg.AIR:
                        nm = reg.id_to_state[bid][0].replace("minecraft:", "")
                        pts.append((dx + dz + 0.01, dx, wy - base_h, dz, col_map.get(nm, (130, 126, 120))))
        pts.sort(key=lambda t: (t[0], t[2]))
        ox, oy, sc_px = x_offset + W // 4, H_img // 2 + 75, 4.6
        for _, dx, dy, dz, col in pts:
            sx = ox + (dx - dz) * sc_px
            sy = oy + (dx + dz) * sc_px * 0.5 - dy * sc_px * 0.95
            if x_offset <= sx < x_offset + W // 2 and 34 <= sy < H_img:
                draw.rectangle([sx - 3, sy - 3, sx + 3, sy + 3], fill=col)
        draw.rectangle([x_offset, 0, x_offset + W // 2, 34], fill=(18, 20, 24))
        draw.text((x_offset + 14, 10), title, fill=(240, 200, 90))
    draw.line([(W // 2, 0), (W // 2, H_img)], fill=(240, 200, 90), width=2)
    img.save(out_png)


def main() -> None:
    p = argparse.ArgumentParser(description="Generate v13 Atmospheric Post-War Ruined City & Contour-Trench 1.21.1+ World")
    p.add_argument("--name", default="Ashfall War Ruins v2")
    p.add_argument("--size", type=int, default=1024)
    p.add_argument("--seed", type=int, default=1945)
    p.add_argument("-o", "--out-dir", default="war_ruins_v13_out")
    args = p.parse_args()
    world = WarRuinsWorldV13(name=args.name, size=args.size, seed=args.seed)
    tel = world.generate()
    exp = export_war_ruins_world_v13(world, args.out_dir)
    print(json.dumps({"telemetry": tel, "export": exp}, indent=2))


if __name__ == "__main__":
    main()
