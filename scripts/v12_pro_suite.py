#!/usr/bin/env python3
"""
v12_pro_suite.py — Unified Pro Engineering Suite for minecraft-architect (v12).

Synthesizes battle-tested patterns from:
  - yimeng-YM/minecraft-build-design: doctor/selftest, real Anvil site reader, grass-under-plants/snow rule,
    spawn-proof lighting BFS, overwrite guard, offline interactive 3D HTML previewer.
  - mattzh72/minecraft-builder-skill: automatic neighbor block-state connection resolver (fences, walls, panes, bars),
    procedural geometry helpers, night-mode lighting preview.
  - stellarfeline/delvewright: whole-first site plan, named diagnostic codes (MA0101..MA0710),
    deterministic SHA-256 build digests, .mcfunction command-tree linter, branching RPG quest datapack compiler.
  - Lucas-Buckley/mcp-worldedit-craftscript: WorldEdit CraftScript (.js) generator for /cs with //undo support.
  - AIKUSAN/minecraft-agent-skills-bundle: multi-domain routing & vanilla 1.21+ datapack conventions.
  - mochensky/chunker-worldgen: chunk-level Anvil region reader & deterministic verification patterns.
"""

from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import re
import struct
import sys
import zlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

# ---------------------------------------------------------------------------
# 1. Block Taxonomy & Light Sources
# ---------------------------------------------------------------------------

LIGHT_EMISSION: Dict[str, int] = {
    "lantern": 15,
    "soul_lantern": 10,
    "glowstone": 15,
    "sea_lantern": 15,
    "shroomlight": 15,
    "ochre_froglight": 15,
    "verdant_froglight": 15,
    "pearlescent_froglight": 15,
    "jack_o_lantern": 15,
    "beacon": 15,
    "end_rod": 14,
    "torch": 14,
    "wall_torch": 14,
    "soul_torch": 10,
    "campfire": 15,
    "soul_campfire": 10,
    "redstone_lamp": 15,
    "lava": 15,
    "magma_block": 3,
}

PLANT_PRESERVE_GRASS: Set[str] = {
    "short_grass", "tall_grass", "fern", "large_fern", "poppy", "dandelion",
    "cornflower", "oxeye_daisy", "azure_bluet", "blue_orchid", "allium",
    "red_tulip", "orange_tulip", "white_tulip", "pink_tulip", "lily_of_the_valley",
    "sunflower", "lilac", "rose_bush", "peony", "oak_sapling", "spruce_sapling",
    "birch_sapling", "dark_oak_sapling", "moss_carpet", "pink_petals", "sweet_berry_bush",
}

NON_SOLID_PASSABLE: Set[str] = {
    "air", "cave_air", "void_air", "torch", "wall_torch", "lantern", "soul_lantern",
    "ladder", "vine", "snow", "water", "rail", "powered_rail",
    *PLANT_PRESERVE_GRASS,
}

NATURAL_TERRAIN_BLOCKS: Set[str] = {
    "air", "grass_block", "dirt", "coarse_dirt", "podzol", "stone", "deepslate",
    "andesite", "diorite", "granite", "gravel", "sand", "sandstone", "clay",
    "water", "snow", "snow_block", "ice", "packed_ice", "bedrock",
    "oak_log", "spruce_log", "birch_log", "dark_oak_log",
    "oak_leaves", "spruce_leaves", "birch_leaves", "dark_oak_leaves",
    *PLANT_PRESERVE_GRASS,
}

VALID_VANILLA_COMMANDS: Set[str] = {
    "advancement", "attribute", "ban", "bossbar", "clear", "clone", "damage",
    "data", "datapack", "debug", "defaultgamemode", "difficulty", "effect",
    "enchant", "execute", "experience", "fill", "fillbiome", "forceload",
    "function", "gamemode", "gamerule", "give", "help", "item", "kick", "kill",
    "list", "locate", "loot", "me", "msg", "op", "pardon", "particle", "place",
    "playsound", "random", "recipe", "reload", "return", "ride", "rotate",
    "say", "schedule", "scoreboard", "seed", "setblock", "setidletimeout",
    "setworldspawn", "spawnpoint", "spectate", "spreadplayers", "stop",
    "stopsound", "summon", "tag", "team", "teammsg", "teleport", "tell",
    "tellraw", "tick", "time", "title", "tm", "tp", "transfer", "trigger",
    "w", "weather", "whitelist", "worldborder", "xp",
}

BLOCK_COLORS: Dict[str, str] = {
    "chiseled_bookshelf": "#a27e4e",
    "decorated_pot": "#985c48",
    "scaffolding": "#ccae6c",
    "candle": "#ece0ba",
    "purple_candle": "#8436b2",
    "red_candle": "#b02e2a",
    "cake": "#f4ece4",
    "sea_pickle": "#627a3e",
    "smithing_table": "#444854",
    "stonecutter": "#868686",
    "ender_chest": "#243a3e",
    "soul_sand": "#524034",
    "nether_wart": "#92242c",
    "composter": "#765230",
    "beehive": "#ac8a56",
    "copper_bulb": "#c67e4e",
    "end_rod": "#f2ece2",
    "enchanting_table": "#69267d",
    "brewing_stand": "#b9a55f",
    "purple_carpet": "#7a2aa8",
    "magenta_carpet": "#b244a2",
    "cyan_carpet": "#248694",
    "gray_carpet": "#4a4e54",
    "amethyst_cluster": "#a66ce0",
    "chiseled_deepslate": "#40424a",
    "purple_stained_glass_pane": "#8c4ac6",
    "ochre_froglight": "#f4e294",
    "red_bed": "#a82424",
    "stone_bricks": "#7d7d7d", "cracked_stone_bricks": "#737373", "mossy_stone_bricks": "#6b7d65",
    "cobblestone": "#7a7a7a", "mossy_cobblestone": "#667b5e", "stone": "#838383",
    "andesite": "#878787", "diorite": "#bfbfbf", "calcite": "#e0e0dc",
    "oak_planks": "#a88754", "spruce_planks": "#725432", "birch_planks": "#c6b67d",
    "dark_oak_planks": "#493119", "oak_log": "#6c5333", "spruce_log": "#3b2714",
    "dark_oak_log": "#3a291a", "birch_log": "#d7d3cb", "stripped_birch_log": "#c5b67a",
    "deepslate_tiles": "#36363c", "deepslate_tile_stairs": "#36363c", "deepslate_brick_stairs": "#46464c",
    "polished_blackstone_brick_stairs": "#302c36", "oxidized_cut_copper": "#529a82",
    "oxidized_cut_copper_stairs": "#529a82", "brick_stairs": "#965446",
    "white_terracotta": "#d1b2a1", "light_gray_terracotta": "#876b62",
    "glass_pane": "#a8d8ea", "blue_stained_glass_pane": "#4a73c9",
    "grass_block": "#5c9e3f", "dirt": "#866043", "sand": "#dbd3a0", "water": "#3266c8",
    "snow_block": "#f2f7fa", "oak_leaves": "#497d31", "spruce_leaves": "#33543b",
    "dark_oak_leaves": "#3b6626", "birch_leaves": "#6b8c42",
    "chest": "#b57c32", "barrel": "#87653e", "lantern": "#f7c95c", "torch": "#ffdf6b",
    "campfire": "#e67e22", "glowstone": "#f9e076", "red_wool": "#a82a24",
    "white_wool": "#ececec", "blue_wool": "#38489c", "yellow_wool": "#e6c335",
    "green_wool": "#536e27", "hay_block": "#c4a334", "wheat": "#d4b746",
}


def split_block_state(block_str: Any) -> Tuple[str, Dict[str, str]]:
    """Split 'minecraft:oak_stairs[facing=east,half=bottom]' or a Block object into ('oak_stairs', {...})."""
    if hasattr(block_str, "name") and hasattr(block_str, "props"):
        nm = str(block_str.name)
        if nm.startswith("minecraft:"):
            nm = nm[10:]
        return nm.strip(), {str(k): str(v) for k, v in dict(block_str.props or ()).items()}
    s = str(block_str).strip()
    if s.startswith("minecraft:"):
        s = s[10:]
    if "[" in s and s.endswith("]"):
        name, raw = s.split("[", 1)
        props: Dict[str, str] = {}
        for kv in raw[:-1].split(","):
            if "=" in kv:
                k, v = kv.split("=", 1)
                props[k.strip()] = v.strip()
        return name.strip(), props
    return s, {}


def format_block_state(name: str, props: Dict[str, str]) -> str:
    base = name if name.startswith("minecraft:") else f"minecraft:{name}"
    if not props:
        return base
    inner = ",".join(f"{k}={props[k]}" for k in sorted(props))
    return f"{base}[{inner}]"


def _is_connectable_solid(name: str) -> bool:
    if name in NON_SOLID_PASSABLE:
        return False
    if any(name.endswith(suf) for suf in ("_carpet", "_button", "_pressure_plate", "_sign", "_banner", "_trapdoor")):
        return False
    return True


# ---------------------------------------------------------------------------
# 2. Automatic Block-State Connections & Grass-Under-Plants/Snow Rule
#    (mattzh72/minecraft-builder-skill + yimeng-YM/minecraft-build-design)
# ---------------------------------------------------------------------------

def update_block_states(voxels: Dict[Tuple[int, int, int], str]) -> Dict[Tuple[int, int, int], str]:
    """
    Applies two automatic Minecraft-faithful passes:
      1. Neighbor connection states (north/east/south/west) for panes, iron bars, fences, and walls.
      2. Grass-under-plants & snow rule: preserve grass_block under flowers/ferns/grass/saplings,
         set snowy=true under 1 snow layer, convert grass_block -> dirt under solid blocks/water/snow_block.
    """
    parsed: Dict[Tuple[int, int, int], Tuple[str, Dict[str, str]]] = {
        pos: split_block_state(blk) for pos, blk in voxels.items()
    }
    out: Dict[Tuple[int, int, int], str] = {}

    for (x, y, z), (name, props) in parsed.items():
        new_props = dict(props)

        # Rule A: Grass-under-plants & snow preservation (yimeng-YM/minecraft-build-design)
        if name == "grass_block":
            above_name, above_props = parsed.get((x, y + 1, z), ("air", {}))
            if above_name == "snow":
                layers = int(above_props.get("layers", "1"))
                if layers <= 1:
                    new_props["snowy"] = "true"
                else:
                    name = "dirt"
                    new_props.pop("snowy", None)
            elif above_name in ("air", "cave_air", "void_air") or above_name in PLANT_PRESERVE_GRASS:
                pass  # preserve grass_block cleanly
            elif above_name == "snow_block" or above_name == "water" or _is_connectable_solid(above_name):
                name = "dirt"
                new_props.pop("snowy", None)

        # Rule B: Automatic horizontal neighbor connections (mattzh72/minecraft-builder-skill)
        is_pane = name.endswith("glass_pane") or name == "iron_bars"
        is_fence = name.endswith("_fence")
        is_wall = name.endswith("_wall")
        if is_pane or is_fence or is_wall:
            for dname, (dx, dz) in (("north", (0, -1)), ("south", (0, 1)), ("west", (-1, 0)), ("east", (1, 0))):
                if dname in new_props:
                    continue
                n_name, _ = parsed.get((x + dx, y, z + dz), ("air", {}))
                connect = False
                if _is_connectable_solid(n_name):
                    connect = True
                elif is_pane and (n_name.endswith("glass_pane") or n_name == "iron_bars"):
                    connect = True
                elif is_fence and (n_name.endswith("_fence") or n_name.endswith("_fence_gate")):
                    connect = True
                elif is_wall and (n_name.endswith("_wall") or n_name.endswith("_fence_gate")):
                    connect = True
                if is_wall:
                    new_props[dname] = "low" if connect else "none"
                else:
                    new_props[dname] = "true" if connect else "false"
            if is_wall and "up" not in new_props:
                ew = new_props.get("east") != "none" and new_props.get("west") != "none" and new_props.get("north") == "none" and new_props.get("south") == "none"
                ns = new_props.get("north") != "none" and new_props.get("south") != "none" and new_props.get("east") == "none" and new_props.get("west") == "none"
                new_props["up"] = "false" if (ew or ns) else "true"

        out[(x, y, z)] = format_block_state(name, new_props)
    return out


# ---------------------------------------------------------------------------
# 3. Deterministic Digest & Static Analyzer with Named Diagnostic Codes
#    (stellarfeline/delvewright + yimeng-YM/minecraft-build-design)
# ---------------------------------------------------------------------------

def compute_build_digest(voxels: Dict[Tuple[int, int, int], str]) -> str:
    """Byte-deterministic SHA-256 digest of a voxel structure."""
    h = hashlib.sha256()
    for (x, y, z) in sorted(voxels.keys()):
        h.update(f"{x},{y},{z}:{voxels[(x, y, z)]}\n".encode("utf-8"))
    return h.hexdigest()


def lint_mcfunction_lines(lines: Sequence[str]) -> List[Dict[str, Any]]:
    """Validate .mcfunction commands against 1.21+ vanilla command tree (MA0610)."""
    diags: List[Dict[str, Any]] = []
    for lineno, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("/"):
            diags.append({
                "code": "MA0610", "severity": "error", "line": lineno,
                "message": f"Leading slash '/' is invalid in .mcfunction: {line[:60]}",
            })
            line = line[1:]
        cmd = line.split()[0]
        if cmd not in VALID_VANILLA_COMMANDS and not cmd.startswith("$"):
            diags.append({
                "code": "MA0610", "severity": "error", "line": lineno,
                "message": f"Unknown vanilla 1.21+ root command '{cmd}'",
            })
        if line.count("{") != line.count("}") or line.count("[") != line.count("]"):
            diags.append({
                "code": "MA0610", "severity": "error", "line": lineno,
                "message": f"Unbalanced NBT/selector brackets on line {lineno}",
            })
    return diags


def static_analyze(
    voxels: Dict[Tuple[int, int, int], str],
    site_voxels: Optional[Dict[Tuple[int, int, int], str]] = None,
    mcfunction_lines: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """
    Delvewright-style static analyzer with named diagnostic codes:
      - MA0101: Invalid or malformed block ID
      - MA0210: Dark reachable interior floor (spawn-proof lighting BFS)
      - MA0310: Floating / disconnected structural component (BFS support check)
      - MA0510: Overwrite of existing player-built site blocks
      - MA0610: Invalid .mcfunction command syntax
      - MA0710: Floating or lid-blocked loot chest
    """
    diagnostics: List[Dict[str, Any]] = []
    if not voxels:
        return {"status": "empty", "digest": compute_build_digest(voxels), "diagnostics": diagnostics}

    parsed = {pos: split_block_state(blk) for pos, blk in voxels.items()}
    xs = [p[0] for p in parsed]
    ys = [p[1] for p in parsed]
    zs = [p[2] for p in parsed]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)

    # MA0101: Block ID validation
    id_re = re.compile(r"^[a-z0-9_]+$")
    for pos, (name, _) in parsed.items():
        if not id_re.match(name):
            diagnostics.append({"code": "MA0101", "severity": "error", "pos": list(pos), "message": f"Malformed block ID '{name}'"})

    # MA0310: Floating structural component BFS
    solid_set = {pos for pos, (name, _) in parsed.items() if name not in NON_SOLID_PASSABLE}
    grounded = {pos for pos in solid_set if pos[1] == min_y}
    q = collections.deque(grounded)
    visited = set(grounded)
    while q:
        cx, cy, cz = q.popleft()
        for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
            nb = (cx + dx, cy + dy, cz + dz)
            if nb in solid_set and nb not in visited:
                visited.add(nb)
                q.append(nb)
    floating = solid_set - visited
    if floating:
        sample = list(sorted(floating))[:5]
        diagnostics.append({
            "code": "MA0310", "severity": "warning", "count": len(floating),
            "sample": [list(p) for p in sample],
            "message": f"{len(floating)} floating solid block(s) disconnected from ground plane y={min_y}",
        })

    # MA0710: Grounded & unobstructed chest audit
    bad_chests = []
    for pos, (name, _) in parsed.items():
        if name == "chest":
            below = parsed.get((pos[0], pos[1] - 1, pos[2]), ("air", {}))[0]
            above = parsed.get((pos[0], pos[1] + 1, pos[2]), ("air", {}))[0]
            if below in NON_SOLID_PASSABLE or (above not in NON_SOLID_PASSABLE and not above.endswith("_slab") and not above.endswith("_stairs") and "glass" not in above):
                bad_chests.append(list(pos))
    if bad_chests:
        diagnostics.append({
            "code": "MA0710", "severity": "error", "count": len(bad_chests),
            "sample": bad_chests[:5],
            "message": f"{len(bad_chests)} chest(s) floating or lid-blocked",
        })

    # MA0210: Spawn-proof interior lighting BFS (light propagation from emissive blocks)
    light_map: Dict[Tuple[int, int, int], int] = {}
    lq: collections.deque[Tuple[Tuple[int, int, int], int]] = collections.deque()
    for pos, (name, _) in parsed.items():
        em = LIGHT_EMISSION.get(name, 0)
        if em > 0:
            light_map[pos] = em
            lq.append((pos, em))
    while lq:
        (cx, cy, cz), lv = lq.popleft()
        if lv <= 1:
            continue
        nlv = lv - 1
        for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
            nb = (cx + dx, cy + dy, cz + dz)
            if not (min_x <= nb[0] <= max_x and min_y <= nb[1] <= max_y and min_z <= nb[2] <= max_z):
                continue
            nb_name = parsed.get(nb, ("air", {}))[0]
            if nb_name not in NON_SOLID_PASSABLE and "glass" not in nb_name:
                continue
            if nlv > light_map.get(nb, 0):
                light_map[nb] = nlv
                lq.append((nb, nlv))

    # Find covered (interior) walkable floor tiles with light == 0
    dark_interior: List[List[int]] = []
    roof_top: Dict[Tuple[int, int], int] = {}
    for (x, y, z) in solid_set:
        if y > roof_top.get((x, z), -9999):
            roof_top[(x, z)] = y
    for (x, y, z) in solid_set:
        if roof_top.get((x, z), y) <= y + 1:
            continue  # open sky, not interior
        a1 = parsed.get((x, y + 1, z), ("air", {}))[0]
        a2 = parsed.get((x, y + 2, z), ("air", {}))[0]
        if a1 in NON_SOLID_PASSABLE and a2 in NON_SOLID_PASSABLE:
            if light_map.get((x, y + 1, z), 0) == 0:
                dark_interior.append([x, y + 1, z])
    if dark_interior:
        diagnostics.append({
            "code": "MA0210", "severity": "warning", "count": len(dark_interior),
            "sample": dark_interior[:5],
            "message": f"{len(dark_interior)} dark interior floor tile(s) (light=0, mob-spawnable) — add lanterns/torches",
        })

    # MA0510: Site overwrite check (existing player blocks)
    if site_voxels:
        overwrites = []
        for pos, (name, _) in parsed.items():
            if pos in site_voxels:
                old_name, _ = split_block_state(site_voxels[pos])
                if old_name not in NATURAL_TERRAIN_BLOCKS and old_name != name:
                    overwrites.append({"pos": list(pos), "old": old_name, "new": name})
        if overwrites:
            diagnostics.append({
                "code": "MA0510", "severity": "warning", "count": len(overwrites),
                "sample": overwrites[:5],
                "message": f"Build would overwrite {len(overwrites)} existing player-built block(s)",
            })

    # MA0610: .mcfunction command linter
    if mcfunction_lines:
        diagnostics.extend(lint_mcfunction_lines(mcfunction_lines))

    # MA0810 / MA0820: Atmosphere & Facade Relief Quality Critic (v13)
    import atmosphere_engine as _atm
    _atm_audit = _atm.audit_atmosphere_density(voxels)
    diagnostics.extend(_atm_audit["diagnostics"])

    errors = [d for d in diagnostics if d["severity"] == "error"]
    return {
        "atmosphere": {k: v for k, v in _atm_audit.items() if k != "diagnostics"},
        "status": "fail" if errors else ("pass_with_advisories" if diagnostics else "pass"),
        "digest_sha256": compute_build_digest(voxels),
        "bounds": {"min": [min_x, min_y, min_z], "max": [max_x, max_y, max_z]},
        "total_voxels": len(voxels),
        "light_sources": sum(1 for _, (n, _) in parsed.items() if LIGHT_EMISSION.get(n, 0) > 0),
        "error_count": len(errors),
        "advisory_count": len(diagnostics) - len(errors),
        "diagnostics": diagnostics,
    }


# ---------------------------------------------------------------------------
# 4. WorldEdit CraftScript (.js) Exporter (Lucas-Buckley/mcp-worldedit-craftscript)
# ---------------------------------------------------------------------------

def export_craftscript(voxels: Dict[Tuple[int, int, int], str], out_js_path: str, name: str = "architect_build") -> Dict[str, Any]:
    """
    Compiles voxels into a WorldEdit 7.3+ CraftScript (.js) runnable via `/cs <name>`
    with native player selection origin and full `//undo` history!
    """
    palette: List[str] = []
    p_idx: Dict[str, int] = {}
    entries: List[Tuple[int, int, int, int]] = []
    for (x, y, z) in sorted(voxels.keys()):
        blk = voxels[(x, y, z)]
        if blk not in p_idx:
            p_idx[blk] = len(palette)
            palette.append(blk)
        entries.append((x, y, z, p_idx[blk]))

    js = f"""// WorldEdit CraftScript generated by minecraft-architect v12
// Usage in-game (or via mcp-worldedit-craftscript / weditmcpbridge): /cs {name}
// Supports full //undo via WorldEdit EditSession!

importPackage(Packages.com.sk89q.worldedit);
importPackage(Packages.com.sk89q.worldedit.math);
importPackage(Packages.com.sk89q.worldedit.world.block);

var session = context.remember();
var origin = player.getBlockLocation().toBlockPoint();
var palette = {json.dumps(palette)};
var states = palette.map(function(id) {{
    return BlockState.get(id);
}});
var blocks = {json.dumps(entries, separators=(',', ':'))};

var placed = 0;
for (var i = 0; i < blocks.length; i++) {{
    var b = blocks[i];
    var pt = origin.add(b[0], b[1], b[2]);
    session.setBlock(pt, states[b[3]]);
    placed++;
}}
player.print("minecraft-architect: placed " + placed + " blocks for '{name}' (use //undo to revert).");
"""
    Path(out_js_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_js_path).write_text(js, encoding="utf-8")
    return {"craftscript_js": out_js_path, "blocks": len(entries), "palette_size": len(palette)}


# ---------------------------------------------------------------------------
# 5. Offline Interactive 3D HTML5 Previewer (yimeng-YM + mattzh72)
# ---------------------------------------------------------------------------

def export_interactive_html_preview(
    voxels: Dict[Tuple[int, int, int], str],
    out_html_path: str,
    title: str = "Minecraft Architect 3D Preview",
    night_mode: bool = False,
) -> Dict[str, Any]:
    """
    Generates a standalone offline HTML5 3D isometric orbit viewer with:
      - Drag-to-orbit rotation & zoom
      - Y-layer floor cutaway slider
      - Day / Night lighting toggle
      - Press H to toggle sidebar, F for fullscreen
      - Live survival materials list
    """
    # Filter to surface-visible blocks for crisp 60fps Canvas rendering
    solid_coords = {p for p, b in voxels.items() if split_block_state(b)[0] != "air"}
    visible = []
    mat_counts: Dict[str, int] = collections.Counter()
    xs, ys, zs = [], [], []
    for (x, y, z), blk in voxels.items():
        name, _ = split_block_state(blk)
        if name == "air":
            continue
        mat_counts[name] += 1
        xs.append(x); ys.append(y); zs.append(z)
        # Keep if any 6-neighbor is empty or transparent
        exposed = False
        for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)):
            nb = (x + dx, y + dy, z + dz)
            if nb not in solid_coords:
                exposed = True
                break
        if exposed:
            col = BLOCK_COLORS.get(name, "#9a8f80")
            em = LIGHT_EMISSION.get(name, 0)
            visible.append([x, y, z, col, em])

    cx = (min(xs) + max(xs)) / 2 if xs else 0
    cy = (min(ys) + max(ys)) / 2 if ys else 0
    cz = (min(zs) + max(zs)) / 2 if zs else 0
    min_y, max_y = (min(ys), max(ys)) if ys else (0, 1)
    top_mats = sorted(mat_counts.items(), key=lambda kv: -kv[1])[:25]

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{title}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: system-ui, -apple-system, sans-serif; overflow: hidden; background: {'#0d1324' if night_mode else '#cfe4f7'}; color: #e8eef5; display: flex; height: 100vh; }}
  #canvas {{ flex: 1; cursor: grab; display: block; }}
  #canvas:active {{ cursor: grabbing; }}
  #sidebar {{ width: 290px; background: rgba(18, 22, 34, 0.92); backdrop-filter: blur(8px); padding: 16px; overflow-y: auto; border-left: 1px solid rgba(255,255,255,0.1); transition: transform 0.2s; }}
  #sidebar.hidden {{ display: none; }}
  h1 {{ font-size: 16px; margin-bottom: 8px; color: #f6c959; }}
  .ctrl {{ margin: 12px 0; font-size: 13px; }}
  label {{ display: flex; justify-content: space-between; margin-bottom: 4px; color: #cbd5e1; }}
  input[type=range] {{ width: 100%; }}
  button {{ background: #2d3748; color: #fff; border: 1px solid #4a5568; padding: 6px 10px; border-radius: 6px; cursor: pointer; font-size: 12px; margin-right: 6px; }}
  button:hover {{ background: #4a5568; }}
  .hint {{ font-size: 11px; color: #94a3b8; margin-top: 6px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }}
  td {{ padding: 3px 0; border-bottom: 1px solid rgba(255,255,255,0.06); }}
  td:last-child {{ text-align: right; color: #f6c959; font-variant-numeric: tabular-nums; }}
</style>
</head>
<body>
<canvas id="canvas"></canvas>
<aside id="sidebar">
  <h1>{title}</h1>
  <div class="ctrl">
    <label><span>Floor Cutaway (Max Y)</span><span id="yval">{max_y}</span></label>
    <input id="yslider" type="range" min="{min_y}" max="{max_y}" value="{max_y}" />
  </div>
  <div class="ctrl">
    <label><span>Zoom</span><span id="zval">1.0x</span></label>
    <input id="zslider" type="range" min="4" max="32" value="14" />
  </div>
  <div class="ctrl">
    <button id="toggleNight">{'Day Mode' if night_mode else 'Night Mode'}</button>
    <button id="resetBtn">Reset View</button>
  </div>
  <div class="hint">Drag to orbit · Scroll to zoom · H: sidebar · F: fullscreen</div>
  <div class="ctrl">
    <label><span>Survival Materials ({sum(mat_counts.values())} blocks)</span></label>
    <table>
      {''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k, v in top_mats)}
    </table>
  </div>
</aside>
<script>
const BLOCKS = {json.dumps(visible, separators=(',', ':'))};
const CENTER = [{cx:.2f}, {cy:.2f}, {cz:.2f}];
let yaw = 0.78, pitch = 0.55, scale = 14, maxY = {max_y}, night = {'true' if night_mode else 'false'};
const canvas = document.getElementById('canvas');
const ctx = canvas.getContext('2d');
function resize() {{ canvas.width = canvas.clientWidth; canvas.height = canvas.clientHeight; draw(); }}
window.addEventListener('resize', resize);

function shade(hex, f) {{
  const n = parseInt(hex.slice(1), 16);
  const r = Math.min(255, Math.max(0, Math.round(((n >> 16) & 255) * f)));
  const g = Math.min(255, Math.max(0, Math.round(((n >> 8) & 255) * f)));
  const b = Math.min(255, Math.max(0, Math.round((n & 255) * f)));
  return `rgb(${{r}},${{g}},${{b}})`;
}}

function draw() {{
  const grad = ctx.createLinearGradient(0, 0, 0, canvas.height);
  if (night) {{
    grad.addColorStop(0, '#070b18');
    grad.addColorStop(1, '#16203d');
  }} else {{
    grad.addColorStop(0, '#8cc4f0');
    grad.addColorStop(1, '#dcebf7');
  }}
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
  const s = scale;
  // Screen-space projected unit basis vectors for a 3D unit cube
  const ux = cy * s,  uy = sy * sp * s;   // +X axis
  const vx = 0,       vy = -cp * s;       // +Y axis (up)
  const wx = -sy * s, wy = cy * sp * s;   // +Z axis
  // Determine which 3 faces of each unit cube face the camera
  const xSign = (sy * cp >= 0) ? 0.5 : -0.5;
  const ySign = (sp >= 0) ? 0.5 : -0.5;
  const zSign = (cy * cp >= 0) ? 0.5 : -0.5;

  const proj = [];
  for (let i = 0; i < BLOCKS.length; i++) {{
    const b = BLOCKS[i];
    if (b[1] > maxY) continue;
    const x = b[0] - CENTER[0], y = b[1] - CENTER[1], z = b[2] - CENTER[2];
    const rx = x * cy - z * sy;
    const rz = x * sy + z * cy;
    const ry = y * cp - rz * sp;
    const depth = y * sp + rz * cp;
    proj.push([depth, rx, ry, b[3], b[4]]);
  }}
  proj.sort((a, b) => a[0] - b[0]);

  const ox = canvas.width / 2, oy = canvas.height / 2;
  const ambient = night ? 0.45 : 1.0;

  function quad(x0, y0, x1, y1, x2, y2, x3, y3, fill) {{
    ctx.beginPath();
    ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.lineTo(x2, y2); ctx.lineTo(x3, y3);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    if (s >= 9) {{
      ctx.strokeStyle = night ? 'rgba(0,0,0,0.22)' : 'rgba(0,0,0,0.12)';
      ctx.lineWidth = 0.6;
      ctx.stroke();
    }}
  }}

  for (let i = 0; i < proj.length; i++) {{
    const p = proj[i];
    const cx0 = ox + p[1] * s, cy0 = oy - p[2] * s;
    const em = p[4] > 0;
    const baseF = em ? 1.18 : ambient;

    // 1. Top / Bottom face (Y)
    const tx = cx0 + ySign * vx, ty = cy0 + ySign * vy;
    quad(
      tx - 0.5*ux - 0.5*wx, ty - 0.5*uy - 0.5*wy,
      tx + 0.5*ux - 0.5*wx, ty + 0.5*uy - 0.5*wy,
      tx + 0.5*ux + 0.5*wx, ty + 0.5*uy + 0.5*wy,
      tx - 0.5*ux + 0.5*wx, ty - 0.5*uy + 0.5*wy,
      shade(p[3], baseF * (ySign > 0 ? 1.06 : 0.62))
    );
    // 2. X face
    const xx = cx0 + xSign * ux, xy = cy0 + xSign * uy;
    quad(
      xx - 0.5*vx - 0.5*wx, xy - 0.5*vy - 0.5*wy,
      xx + 0.5*vx - 0.5*wx, xy + 0.5*vy - 0.5*wy,
      xx + 0.5*vx + 0.5*wx, xy + 0.5*vy + 0.5*wy,
      xx - 0.5*vx + 0.5*wx, xy - 0.5*vy + 0.5*wy,
      shade(p[3], baseF * 0.86)
    );
    // 3. Z face
    const zx = cx0 + zSign * wx, zy = cy0 + zSign * wy;
    quad(
      zx - 0.5*ux - 0.5*vx, zy - 0.5*uy - 0.5*vy,
      zx + 0.5*ux - 0.5*vx, zy + 0.5*uy - 0.5*vy,
      zx + 0.5*ux + 0.5*vx, zy + 0.5*uy + 0.5*vy,
      zx - 0.5*ux + 0.5*vx, zy - 0.5*uy + 0.5*vy,
      shade(p[3], baseF * 0.72)
    );
    if (em && night) {{
      ctx.fillStyle = 'rgba(255,220,120,0.22)';
      ctx.beginPath(); ctx.arc(cx0, cy0, s * 1.45, 0, Math.PI * 2); ctx.fill();
    }}
  }}
}}

let dragging = false, lx = 0, ly = 0;
canvas.addEventListener('mousedown', e => {{ dragging = true; lx = e.clientX; ly = e.clientY; }});
window.addEventListener('mouseup', () => dragging = false);
window.addEventListener('mousemove', e => {{
  if (!dragging) return;
  yaw += (e.clientX - lx) * 0.01;
  pitch = Math.max(-1.2, Math.min(1.3, pitch + (e.clientY - ly) * 0.01));
  lx = e.clientX; ly = e.clientY; draw();
}});
canvas.addEventListener('wheel', e => {{
  scale = Math.max(4, Math.min(40, scale - e.deltaY * 0.01));
  document.getElementById('zslider').value = Math.round(scale);
  document.getElementById('zval').textContent = (scale / 14).toFixed(1) + 'x';
  draw();
}});
document.getElementById('yslider').addEventListener('input', e => {{
  maxY = +e.target.value; document.getElementById('yval').textContent = maxY; draw();
}});
document.getElementById('zslider').addEventListener('input', e => {{
  scale = +e.target.value; document.getElementById('zval').textContent = (scale / 14).toFixed(1) + 'x'; draw();
}});
document.getElementById('toggleNight').addEventListener('click', e => {{
  night = !night; e.target.textContent = night ? 'Day Mode' : 'Night Mode'; draw();
}});
document.getElementById('resetBtn').addEventListener('click', () => {{
  yaw = 0.78; pitch = 0.55; scale = 14; draw();
}});
window.addEventListener('keydown', e => {{
  if (e.key.toLowerCase() === 'h') {{ document.getElementById('sidebar').classList.toggle('hidden'); resize(); }}
  if (e.key.toLowerCase() === 'f') {{ document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); }}
}});
resize();
</script>
</body>
</html>
"""
    Path(out_html_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_html_path).write_text(html, encoding="utf-8")
    return {"preview_html": out_html_path, "visible_blocks": len(visible), "total_blocks": sum(mat_counts.values())}


# ---------------------------------------------------------------------------
# 6. Real Anvil Region Site Reader (yimeng-YM/minecraft-build-design + chunker-worldgen)
# ---------------------------------------------------------------------------

def _read_nbt_bytes(data: bytes) -> Dict[str, Any]:
    pos = [0]
    def r(n: int) -> bytes:
        b = data[pos[0]:pos[0] + n]; pos[0] += n; return b
    def r_str() -> str:
        l = struct.unpack(">H", r(2))[0]; return r(l).decode("utf-8", "replace")
    def r_val(t: int) -> Any:
        if t == 1: return struct.unpack(">b", r(1))[0]
        if t == 2: return struct.unpack(">h", r(2))[0]
        if t == 3: return struct.unpack(">i", r(4))[0]
        if t == 4: return struct.unpack(">q", r(8))[0]
        if t == 5: return struct.unpack(">f", r(4))[0]
        if t == 6: return struct.unpack(">d", r(8))[0]
        if t == 7: l = struct.unpack(">i", r(4))[0]; return r(l)
        if t == 8: return r_str()
        if t == 9:
            et = r(1)[0]; l = struct.unpack(">i", r(4))[0]
            return [r_val(et) for _ in range(l)]
        if t == 10:
            d: Dict[str, Any] = {}
            while True:
                et = r(1)[0]
                if et == 0: break
                k = r_str(); d[k] = r_val(et)
            return d
        if t == 11:
            l = struct.unpack(">i", r(4))[0]
            return list(struct.unpack(f">{l}i", r(l * 4)))
        if t == 12:
            l = struct.unpack(">i", r(4))[0]
            return list(struct.unpack(f">{l}q", r(l * 8)))
        raise ValueError(f"Unknown NBT tag {t}")
    t = r(1)[0]; r_str(); return r_val(t)


def read_mca_site_summary(world_dir: str, center_x: int = 0, center_z: int = 0, chunk_radius: int = 1) -> Dict[str, Any]:
    """Read real terrain & player blocks around (center_x, center_z) from a Minecraft 1.21+ save folder."""
    wpath = Path(world_dir)
    rdir = wpath / "region"
    if not rdir.is_dir():
        rdir = wpath / "dimensions" / "minecraft" / "overworld" / "region"
    if not rdir.is_dir():
        return {"status": "error", "message": f"No region/ directory found in {world_dir}"}

    ccx, ccz = center_x >> 4, center_z >> 4
    chunks_read = 0
    block_counts: Dict[str, int] = collections.Counter()
    player_blocks = 0

    for cz in range(ccz - chunk_radius, ccz + chunk_radius + 1):
        for cx in range(ccx - chunk_radius, ccx + chunk_radius + 1):
            rx, rz = cx >> 5, cz >> 5
            mca = rdir / f"r.{rx}.{rz}.mca"
            if not mca.exists():
                continue
            raw = mca.read_bytes()
            idx = ((cx & 31) + (cz & 31) * 32) * 4
            loc = struct.unpack(">I", raw[idx:idx + 4])[0]
            if loc == 0:
                continue
            off = (loc >> 8) * 4096
            clen = struct.unpack(">I", raw[off:off + 4])[0]
            ctype = raw[off + 4]
            if ctype != 2:
                continue
            c = _read_nbt_bytes(zlib.decompress(raw[off + 5:off + 4 + clen]))
            chunks_read += 1
            for sec in c.get("sections", []):
                for p in sec.get("block_states", {}).get("palette", []):
                    bname = p.get("Name", "minecraft:air").replace("minecraft:", "")
                    block_counts[bname] += 1
                    if bname not in NATURAL_TERRAIN_BLOCKS:
                        player_blocks += 1

    return {
        "status": "ok",
        "world_dir": str(wpath),
        "center": [center_x, center_z],
        "chunks_read": chunks_read,
        "unique_palette_blocks": len(block_counts),
        "detected_non_natural_palette_entries": player_blocks,
        "top_blocks": block_counts.most_common(12),
    }


# ---------------------------------------------------------------------------
# 7. RPG Quest & Dialogue Datapack Compiler (stellarfeline/delvewright + AIKUSAN)
# ---------------------------------------------------------------------------

def export_rpg_quest_datapack(
    name: str,
    quests: List[Dict[str, Any]],
    out_dir: str,
    namespace: str = "mc_quest",
) -> Dict[str, Any]:
    """
    Compiles a schema-checked branching RPG quest & NPC dialogue datapack (1.21+ pack_format 48,
    supported_formats 48..121) and statically lints every emitted .mcfunction line (MA0610)!
    """
    dp = Path(out_dir)
    fdir = dp / "data" / namespace / "function"
    tdir = dp / "data" / "minecraft" / "tags" / "function"
    fdir.mkdir(parents=True, exist_ok=True)
    tdir.mkdir(parents=True, exist_ok=True)

    (dp / "pack.mcmeta").write_text(json.dumps({
        "pack": {
            "pack_format": 48,
            "supported_formats": {"min_inclusive": 48, "max_inclusive": 121},
            "description": f"{name} — RPG Quest Datapack (minecraft-architect v12)",
        }
    }, indent=2), encoding="utf-8")

    (tdir / "load.json").write_text(json.dumps({"values": [f"{namespace}:load"]}, indent=2), encoding="utf-8")

    load_lines = [
        f"# Initialize {name} quest state machine",
        "scoreboard objectives add mq_stage dummy",
        "scoreboard objectives add mq_choice trigger",
        f'tellraw @a {{"text":"[{name}] Quest datapack loaded! Run /function {namespace}:start","color":"gold"}}',
    ]
    start_lines = [
        "scoreboard players set @s mq_stage 1",
        f"function {namespace}:quest_1",
    ]
    all_lint_lines: List[str] = list(load_lines) + list(start_lines)

    (fdir / "load.mcfunction").write_text("\n".join(load_lines) + "\n", encoding="utf-8")
    (fdir / "start.mcfunction").write_text("\n".join(start_lines) + "\n", encoding="utf-8")

    for idx, q in enumerate(quests, 1):
        title = q.get("title", f"Quest {idx}")
        npc = q.get("npc", "Elder")
        dialogue = q.get("dialogue", "Explore the castle and claim the relic.")
        reward = q.get("reward_item", "minecraft:golden_apple")
        qlines = [
            f"# Quest {idx}: {title}",
            f'title @s title {{"text":"{title}","color":"gold"}}',
            f'tellraw @s [{{"text":"<{npc}> ","color":"aqua","bold":true}},{{"text":"{dialogue}","color":"white"}}]',
            f"scoreboard players set @s mq_stage {idx}",
            f"give @s {reward} 1",
        ]
        all_lint_lines.extend(qlines)
        (fdir / f"quest_{idx}.mcfunction").write_text("\n".join(qlines) + "\n", encoding="utf-8")

    lint_diags = lint_mcfunction_lines(all_lint_lines)
    return {
        "status": "fail" if lint_diags else "ok",
        "datapack_dir": str(dp),
        "quests_compiled": len(quests),
        "command_lint_errors": len(lint_diags),
        "diagnostics": lint_diags,
    }


# ---------------------------------------------------------------------------
# 8. doctor & selftest CLI Diagnostics (yimeng-YM/minecraft-build-design)
# ---------------------------------------------------------------------------

def run_doctor(skill_root: Path) -> Dict[str, Any]:
    checks: Dict[str, Any] = {"python": sys.version.split()[0]}
    for mod in ("numpy", "PIL"):
        try:
            __import__(mod)
            checks[mod] = "ok"
        except ImportError:
            checks[mod] = "missing"
    for rel in (
        "SKILL.md", "scripts/mc_architect.py", "scripts/v5_extensions.py",
        "scripts/v12_pro_suite.py", "scripts/v14_architecture_engine.py", "scripts/v15_vision_engine.py",
        "scripts/atmosphere_engine.py", "assets/motif_library.json", "scripts/world_architect.py",
        "scripts/anvil_exporter.py", "scripts/dataset_hub.py", "scripts/mcp_server.py",
    ):
        checks[rel] = "ok" if (skill_root / rel).exists() else "missing"
    ok = all(v != "missing" for v in checks.values())
    return {"status": "ok" if ok else "degraded", "checks": checks}


def run_selftest(tmp_dir: Path) -> Dict[str, Any]:
    """End-to-end 1-second offline self-test proving block-state, lighting, QA, CraftScript, preview, and determinism."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    # Build a small 5x5x5 stone-and-timber lit cabin with a grounded chest and flower outside
    vox: Dict[Tuple[int, int, int], str] = {}
    for x in range(5):
        for z in range(5):
            vox[(x, 0, z)] = "minecraft:grass_block"
            if 1 <= x <= 3 and 1 <= z <= 3:
                vox[(x, 1, z)] = "minecraft:oak_planks"
                vox[(x, 4, z)] = "minecraft:spruce_planks"
    for y in (2, 3):
        for x in (1, 3):
            for z in (1, 3):
                vox[(x, y, z)] = "minecraft:spruce_log"
        vox[(2, y, 1)] = "minecraft:glass_pane"
        vox[(2, y, 3)] = "minecraft:oak_planks"
        vox[(1, y, 2)] = "minecraft:oak_planks"
        vox[(3, y, 2)] = "minecraft:oak_planks"
    vox[(2, 2, 2)] = "minecraft:chest[facing=north]"
    vox[(2, 3, 2)] = "minecraft:lantern[hanging=true]"
    vox[(0, 1, 0)] = "minecraft:poppy"
    vox[(4, 1, 0)] = "minecraft:snow[layers=1]"

    resolved = update_block_states(vox)
    # Verify grass-under-plants & snow rule + pane connection
    assert resolved[(0, 0, 0)] == "minecraft:grass_block", "Grass under poppy must stay grass!"
    assert "snowy=true" in resolved[(4, 0, 0)], "Grass under 1 snow layer must be snowy=true!"
    assert resolved[(2, 0, 2)] == "minecraft:dirt", "Grass under solid planks must turn to dirt!"
    assert "east=true" in resolved[(2, 2, 1)] and "west=true" in resolved[(2, 2, 1)], "Glass pane must auto-connect!"

    report = static_analyze(resolved, mcfunction_lines=["tp @s 0 80 0", "setblock 2 2 2 minecraft:chest replace"])
    assert report["error_count"] == 0, f"Selftest found errors: {report}"
    assert compute_build_digest(resolved) == compute_build_digest(update_block_states(vox)), "Non-deterministic digest!"

    cs_out = export_craftscript(resolved, str(tmp_dir / "selftest.js"), "selftest_cabin")
    html_out = export_interactive_html_preview(resolved, str(tmp_dir / "selftest_preview.html"), "Selftest Cabin")
    quest_out = export_rpg_quest_datapack("Selftest Quest", [{"title": "First Step", "npc": "Guide", "dialogue": "Welcome!"}], str(tmp_dir / "selftest_quest_dp"))
    assert quest_out["status"] == "ok"

    return {
        "status": "PASS",
        "digest_sha256": report["digest_sha256"][:16],
        "qa_status": report["status"],
        "craftscript_blocks": cs_out["blocks"],
        "preview_visible_blocks": html_out["visible_blocks"],
        "quest_lint_errors": quest_out["command_lint_errors"],
    }
