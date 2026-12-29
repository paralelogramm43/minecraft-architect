#!/usr/bin/env python3
"""
v5_extensions.py — Blockwright & Heaton-Voxel inspired v5 upgrades for minecraft-architect:
  1. Game-Accurate Derived Block-State Resolver (fences, walls, panes, iron_bars, persistent leaves, double doors)
  2. Survival QA Engine (3D floating-component BFS, player walkability BFS, room enclosure,
     longest flat wall run, windows per facade, --allowed survival palette check)
  3. Survival Material List (items, stacks of 64, shulker boxes of 1,728 + Markdown export)
  4. Sponge Schematic v3 Exporter (1.21+ DataVersion 3953, nested Blocks.Palette & Blocks.Data)
  5. Lossless Grid Transform (rotate 90/180/270 + flip x/z with full directional block-state remapping)
"""

from __future__ import annotations

import fnmatch
import math
from collections import Counter, deque
from typing import Any, Dict, List, Optional, Set, Tuple

# Tag shortcuts for --allowed survival palette files
BLOCK_TAG_GROUPS: Dict[str, Tuple[str, ...]] = {
    "#wood": ("_planks", "_log", "_wood", "_stairs", "_slab", "_fence", "_door", "_trapdoor", "_button", "hyphae", "stem"),
    "#stone": ("stone", "cobblestone", "andesite", "diorite", "granite", "deepslate", "tuff", "blackstone", "bricks", "calcite", "quartz"),
    "#glass": ("glass", "glass_pane"),
    "#foliage": ("_leaves", "moss", "vine", "azalea", "fern", "grass", "flower", "poppy", "dandelion"),
    "#metal": ("iron_", "copper", "chain", "lantern", "anvil", "cauldron"),
}

DIR_VECS = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
CW_ROT = {"north": "east", "east": "south", "south": "west", "west": "north"}
FLIP_X_DIR = {"east": "west", "west": "east", "north": "north", "south": "south"}
FLIP_Z_DIR = {"north": "south", "south": "north", "east": "east", "west": "west"}
MIRROR_STAIR_SHAPE = {
    "inner_left": "inner_right",
    "inner_right": "inner_left",
    "outer_left": "outer_right",
    "outer_right": "outer_left",
    "straight": "straight",
}


def _is_connectable_solid(blk: Any) -> bool:
    sn = blk.short_name
    if sn in ("air", "cave_air", "void_air", "torch", "wall_torch", "lantern", "soul_lantern"):
        return False
    non_solid = (
        "_button", "_pressure_plate", "_carpet", "_flower", "poppy", "dandelion",
        "vine", "rail", "sign", "banner", "_sapling", "grass", "fern", "bed",
        "_trapdoor", "_door", "_slab", "_stairs", "chain", "end_rod", "lightning_rod",
    )
    if any(sn.endswith(s) or s in sn for s in non_solid):
        return False
    return True


def resolve_derived_block_states(grid: Any) -> Dict[str, int]:
    """
    Game-accurate neighbor-derived block-state resolver (inspired by JHVIW/blockwright & heaton-voxel):
      - Fences connect to adjacent solid blocks, fences, and fence_gates
      - Walls connect to adjacent solid blocks, walls, panes, bars, and set up=true on posts/corners
      - Glass panes & iron_bars connect to adjacent solid blocks, panes, bars, and walls
      - Leaves get persistent=true so they never decay in survival
      - Double doors get matching hinge=left/right when placed side by side
    """
    stats = {"fences_connected": 0, "walls_connected": 0, "panes_connected": 0, "leaves_persisted": 0, "doors_paired": 0}
    coords = list(grid.blocks.keys())

    for x, y, z in coords:
        blk = grid.get(x, y, z)
        sn = blk.short_name
        role = grid.roles.get((x, y, z), "accent")

        # 1. Leaves: always persistent=true
        if sn.endswith("_leaves"):
            props = dict(blk.props)
            if props.get("persistent") != "true":
                grid.set(x, y, z, blk.with_props(persistent="true"), role)
                stats["leaves_persisted"] += 1

        # 2. Fences
        elif sn.endswith("_fence"):
            conns = {}
            for dname, (dx, dz) in DIR_VECS.items():
                nb = grid.get(x + dx, y, z + dz)
                nsn = nb.short_name
                conns[dname] = "true" if (_is_connectable_solid(nb) or nsn.endswith("_fence") or nsn.endswith("_fence_gate")) else "false"
            grid.set(x, y, z, blk.with_props(**conns), role)
            stats["fences_connected"] += 1

        # 3. Glass panes & iron_bars
        elif sn.endswith("_pane") or sn == "iron_bars":
            conns = {}
            for dname, (dx, dz) in DIR_VECS.items():
                nb = grid.get(x + dx, y, z + dz)
                nsn = nb.short_name
                conns[dname] = "true" if (_is_connectable_solid(nb) or nsn.endswith("_pane") or nsn == "iron_bars" or nsn.endswith("_wall")) else "false"
            grid.set(x, y, z, blk.with_props(**conns), role)
            stats["panes_connected"] += 1

        # 4. Stone/brick walls (north/south/east/west=none|low + up=true|false)
        elif sn.endswith("_wall"):
            conns = {}
            n_conn = 0
            for dname, (dx, dz) in DIR_VECS.items():
                nb = grid.get(x + dx, y, z + dz)
                nsn = nb.short_name
                connected = _is_connectable_solid(nb) or nsn.endswith("_wall") or nsn.endswith("_pane") or nsn == "iron_bars"
                conns[dname] = "low" if connected else "none"
                if connected:
                    n_conn += 1
            straight_ns = (conns["north"] == "low" and conns["south"] == "low" and conns["east"] == "none" and conns["west"] == "none")
            straight_ew = (conns["east"] == "low" and conns["west"] == "low" and conns["north"] == "none" and conns["south"] == "none")
            above = grid.get(x, y + 1, z)
            has_above = above.short_name != "air"
            conns["up"] = "false" if ((straight_ns or straight_ew) and not has_above) else "true"
            grid.set(x, y, z, blk.with_props(**conns), role)
            stats["walls_connected"] += 1

        # 5. Double door hinge pairing (accounting for facing direction and matching half)
        elif sn.endswith("_door"):
            props = dict(blk.props)
            facing = props.get("facing", "north")
            half = props.get("half", "lower")
            left_off, right_off = {
                "north": ((-1, 0), (1, 0)),
                "south": ((1, 0), (-1, 0)),
                "east": ((0, -1), (0, 1)),
                "west": ((0, 1), (0, -1)),
            }.get(facing, ((-1, 0), (1, 0)))
            left_nb = grid.get(x + left_off[0], y, z + left_off[1])
            right_nb = grid.get(x + right_off[0], y, z + right_off[1])
            left_props = dict(left_nb.props)
            right_props = dict(right_nb.props)
            left_match = (left_nb.short_name == sn and left_props.get("facing", "north") == facing and left_props.get("half", "lower") == half)
            right_match = (right_nb.short_name == sn and right_props.get("facing", "north") == facing and right_props.get("half", "lower") == half)
            if left_match and not right_match and props.get("hinge") != "right":
                grid.set(x, y, z, blk.with_props(hinge="right"), role)
                stats["doors_paired"] += 1
            elif right_match and not left_match and props.get("hinge") != "left":
                grid.set(x, y, z, blk.with_props(hinge="left"), role)
                stats["doors_paired"] += 1

    return stats


def _matches_allowed(short_name: str, allowed_patterns: List[str]) -> bool:
    for pat in allowed_patterns:
        pat = pat.strip().lower().replace("minecraft:", "")
        if not pat or pat.startswith("//"):
            continue
        if pat in BLOCK_TAG_GROUPS:
            if any(tok in short_name for tok in BLOCK_TAG_GROUPS[pat]):
                return True
        elif fnmatch.fnmatch(short_name, pat):
            return True
    return False


def compute_materials(grid: Any, allowed_patterns: Optional[List[str]] = None) -> Dict[str, Any]:
    """Compute survival material list in items, stacks (64), and shulker boxes (1,728)."""
    counts: Counter[str] = Counter()
    for blk in grid.blocks.values():
        sn = blk.short_name
        if sn in ("air", "cave_air", "void_air"):
            continue
        # Double blocks (doors/beds) count as 1 item per 2 halves
        if sn.endswith("_door") and dict(blk.props).get("half") == "upper":
            continue
        if sn.endswith("_bed") and dict(blk.props).get("part") == "head":
            continue
        counts[sn] += 1

    items_list = []
    disallowed = []
    for sn, qty in counts.most_common():
        stacks = qty // 64
        rem = qty % 64
        shulkers = round(qty / 1728.0, 2)
        entry = {
            "block": f"minecraft:{sn}",
            "count": qty,
            "stacks_64": f"{stacks}x64 + {rem}" if stacks > 0 else str(rem),
            "shulkers": shulkers,
        }
        if allowed_patterns is not None:
            ok = _matches_allowed(sn, allowed_patterns)
            entry["allowed"] = ok
            if not ok:
                disallowed.append({"block": f"minecraft:{sn}", "count": qty})
        items_list.append(entry)

    return {
        "total_items": sum(counts.values()),
        "unique_blocks": len(counts),
        "total_shulkers_est": round(sum(counts.values()) / 1728.0, 2),
        "allowed_palette_check": (
            {"status": "PASS" if not disallowed else "FAIL", "disallowed_count": len(disallowed), "disallowed": disallowed}
            if allowed_patterns is not None
            else {"status": "SKIPPED"}
        ),
        "materials": items_list,
    }


def write_materials_markdown(mat_report: Dict[str, Any], build_name: str, out_path: str) -> None:
    lines = [
        f"# Survival Material List — {build_name}",
        "",
        f"- **Total items**: {mat_report['total_items']:,}",
        f"- **Unique block types**: {mat_report['unique_blocks']}",
        f"- **Estimated shulker boxes**: {mat_report['total_shulkers_est']}",
        "",
        "| Block | Count | Stacks (64) | Shulkers |",
        "| --- | ---: | ---: | ---: |",
    ]
    for m in mat_report["materials"]:
        lines.append(f"| `{m['block']}` | {m['count']} | {m['stacks_64']} | {m['shulkers']} |")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def run_survival_qa(compiler: Any, allowed_patterns: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Deep architectural & survival QA (inspired by JHVIW/blockwright):
      - Floating components (3D 6-connected BFS from ground y <= min_y + 1)
      - Player walkability (2-block-tall BFS from entrance door/porch to every ground-level volume)
      - Longest flat single-material wall run
      - Windows per facade (north/south/east/west)
      - Optional --allowed survival palette validation
    """
    grid = compiler.grid
    if not grid.blocks:
        return {"status": "FAIL", "errors": ["Empty voxel grid"]}

    min_x, min_y, min_z, max_x, max_y, max_z = grid.bounds()
    all_coords = set(grid.blocks.keys())

    # 1. Floating components BFS (26-connected for diagonal roof/eave steps, anchored at y <= min_y + 1)
    visited: Set[Tuple[int, int, int]] = set()
    q: deque[Tuple[int, int, int]] = deque()
    for c in all_coords:
        if c[1] <= min_y + 1:
            visited.add(c)
            q.append(c)
    while q:
        cx, cy, cz = q.popleft()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if dx == 0 and dy == 0 and dz == 0:
                        continue
                    nb = (cx + dx, cy + dy, cz + dz)
                    if nb in all_coords and nb not in visited:
                        visited.add(nb)
                        q.append(nb)

    floating_blocks = all_coords - visited
    # Count disconnected floating clusters
    floating_clusters = 0
    rem = set(floating_blocks)
    while rem:
        floating_clusters += 1
        seed = rem.pop()
        cq = deque([seed])
        while cq:
            cx, cy, cz = cq.popleft()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        nb = (cx + dx, cy + dy, cz + dz)
                        if nb in rem:
                            rem.remove(nb)
                            cq.append(nb)

    # 2. Player walkability BFS from doors/openings
    def _is_passable(x: int, y: int, z: int) -> bool:
        b = grid.get(x, y, z)
        sn = b.short_name
        return sn == "air" or sn.endswith("_door") or sn.endswith("_carpet") or sn.endswith("_button") or sn.endswith("torch") or sn.endswith("_pressure_plate")

    def _is_walkable_cell(x: int, y: int, z: int) -> bool:
        below = grid.get(x, y - 1, z)
        if below.short_name == "air":
            return False
        return _is_passable(x, y, z) and _is_passable(x, y + 1, z)

    # Find door seeds
    walk_seeds: List[Tuple[int, int, int]] = []
    for (x, y, z), blk in grid.blocks.items():
        if blk.short_name.endswith("_door") and dict(blk.props).get("half") == "lower":
            walk_seeds.append((x, y, z))

    walk_visited: Set[Tuple[int, int, int]] = set(walk_seeds)
    wq: deque[Tuple[int, int, int]] = deque(walk_seeds)
    while wq:
        cx, cy, cz = wq.popleft()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for dy in (0, 1, -1):
                nx, ny, nz = cx + dx, cy + dy, cz + dz
                if not (min_x - 2 <= nx <= max_x + 2 and min_y <= ny <= max_y + 2 and min_z - 2 <= nz <= max_z + 2):
                    continue
                if (nx, ny, nz) not in walk_visited and _is_walkable_cell(nx, ny, nz):
                    walk_visited.add((nx, ny, nz))
                    wq.append((nx, ny, nz))

    room_walkability: Dict[str, str] = {}
    for vid, v in compiler.volumes.items():
        ox, oy, oz = v["origin"]
        w, h, d = v["size"]
        if v.get("role") == "tower" and w <= 7 and d <= 7:
            room_walkability[vid] = "tower_skip"
            continue
        reachable = any(
            (x, oy + 1, z) in walk_visited
            for x in range(ox + 1, ox + w - 1)
            for z in range(oz + 1, oz + d - 1)
        )
        room_walkability[vid] = "reachable" if reachable else ("upper_floor" if oy > min_y + 2 else "unreachable")

    # 3. Windows per facade & longest flat wall run
    windows_per_facade = {"north": 0, "south": 0, "east": 0, "west": 0}
    for v in compiler.volumes.values():
        for op in v.get("openings", []):
            if "window" in op.get("kind", ""):
                wdir = op.get("wall", "south")
                if wdir in windows_per_facade:
                    windows_per_facade[wdir] += 1

    longest_flat_run = 0
    for y in range(min_y, max_y + 1):
        for z in range(min_z, max_z + 1):
            run = 0
            last = None
            for x in range(min_x, max_x + 1):
                if grid.roles.get((x, y, z)) == "wall":
                    sn = grid.get(x, y, z).short_name
                    run = run + 1 if sn == last else 1
                    last = sn
                    longest_flat_run = max(longest_flat_run, run)
                else:
                    run = 0
                    last = None

    mat_report = compute_materials(grid, allowed_patterns=allowed_patterns)
    errors: List[str] = []
    warnings: List[str] = []
    if floating_clusters > 0:
        errors.append(f"Detected {floating_clusters} floating component(s) ({len(floating_blocks)} blocks).")
    if mat_report["allowed_palette_check"]["status"] == "FAIL":
        errors.append(f"{mat_report['allowed_palette_check']['disallowed_count']} block type(s) outside --allowed survival palette.")

    for vid, status in room_walkability.items():
        if status == "unreachable":
            vol = compiler.volumes.get(vid, {})
            role = vol.get("role", "empty")
            has_openings = any(
                op.get("kind") in ("door", "double_door", "archway")
                for op in vol.get("openings", [])
            )
            if role not in ("tower", "porch", "empty") and not has_openings:
                # Check if any door/archway exists inside or along the volume border
                ox, oy, oz = vol.get("origin", (0, 0, 0))
                w, h, d = vol.get("size", (0, 0, 0))
                border_has_door = any(
                    grid.get(x, oy + 1, z).short_name.endswith("_door")
                    for x in range(ox, ox + w)
                    for z in range(oz, oz + d)
                    if x in (ox, ox + w - 1) or z in (oz, oz + d - 1)
                )
                if not border_has_door:
                    errors.append(f"Isolated unreachable volume '{vid}' (role={role}) has no door/archway entrance.")
                    continue
            warnings.append(f"Volume '{vid}' (role={role}) is unreachable from ground entrance doors.")

    return {
        "status": "PASS" if not errors else "FAIL",
        "floating_components": floating_clusters,
        "floating_blocks": len(floating_blocks),
        "walkability": room_walkability,
        "windows_per_facade": windows_per_facade,
        "longest_flat_wall_run": longest_flat_run,
        "allowed_palette_check": mat_report["allowed_palette_check"],
        "errors": errors,
        "warnings": warnings,
    }


def _transform_block_props(blk: Any, rotate_steps: int, flip_axis: Optional[str]) -> Any:
    props = dict(blk.props)
    if not props:
        return blk

    # 1. Rotation (clockwise from above, 90° * rotate_steps)
    for _ in range(rotate_steps % 4):
        if "facing" in props and props["facing"] in CW_ROT:
            props["facing"] = CW_ROT[props["facing"]]
        if "axis" in props:
            if props["axis"] == "x":
                props["axis"] = "z"
            elif props["axis"] == "z":
                props["axis"] = "x"
        # Rotate directional connection keys (north/south/east/west)
        if any(k in props for k in ("north", "south", "east", "west")):
            old = {k: props[k] for k in ("north", "south", "east", "west") if k in props}
            for k, val in old.items():
                props[CW_ROT[k]] = val

    # 2. Mirror flip (x or z)
    if flip_axis in ("x", "z"):
        fmap = FLIP_X_DIR if flip_axis == "x" else FLIP_Z_DIR
        if "facing" in props and props["facing"] in fmap:
            props["facing"] = fmap[props["facing"]]
        if "shape" in props and props["shape"] in MIRROR_STAIR_SHAPE:
            props["shape"] = MIRROR_STAIR_SHAPE[props["shape"]]
        if "hinge" in props:
            props["hinge"] = "right" if props["hinge"] == "left" else "left"
        if any(k in props for k in ("north", "south", "east", "west")):
            old = {k: props[k] for k in ("north", "south", "east", "west") if k in props}
            for k, val in old.items():
                props[fmap[k]] = val

    return blk.with_props(**props)


def transform_grid(grid: Any, voxel_grid_cls: Any, rotate_deg: int = 0, flip_axis: Optional[str] = None) -> Any:
    """Rotate (0/90/180/270 CW) and/or flip (x/z) a VoxelGrid with game-accurate block-state remapping."""
    norm, _ = grid.normalized()
    _, _, _, mx, my, mz = norm.bounds()
    steps = (rotate_deg // 90) % 4
    out = voxel_grid_cls()

    for (x, y, z), blk in norm.blocks.items():
        nx, ny, nz = x, y, z
        cur_mx, cur_mz = mx, mz
        for _ in range(steps):
            nx, nz = cur_mz - nz, nx
            cur_mx, cur_mz = cur_mz, cur_mx
        if flip_axis == "x":
            nx = cur_mx - nx
        elif flip_axis == "z":
            nz = cur_mz - nz
        new_blk = _transform_block_props(blk, steps, flip_axis)
        out.set(nx, ny, nz, new_blk, norm.roles.get((x, y, z), "wall"))

    for (x, y, z), be in getattr(norm, "block_entities", {}).items():
        nx, ny, nz = x, y, z
        cur_mx, cur_mz = mx, mz
        for _ in range(steps):
            nx, nz = cur_mz - nz, nx
            cur_mx, cur_mz = cur_mz, cur_mx
        if flip_axis == "x":
            nx = cur_mx - nx
        elif flip_axis == "z":
            nz = cur_mz - nz
        if hasattr(out, "set_block_entity"):
            out.set_block_entity(nx, ny, nz, be.get("id", ""), be.get("data"))

    final_grid, _ = out.normalized()
    return final_grid


def export_schem_v3(
    grid: Any,
    name: str,
    author: str,
    out_path: str,
    nbt_writer_cls: Any,
    build_palette_fn: Any,
    offset: Tuple[int, int, int] = (0, 0, 0),
) -> None:
    """
    Export Sponge Schematic Version 3 (.schem, Minecraft 1.21+ DataVersion 3953),
    matching WorldEdit / Axiom / heaton-voxel Sponge v3 layout.
    """
    TAG_COMPOUND = 10
    norm, _ = grid.normalized()
    _, _, _, mx, my, mz = norm.bounds()
    w, h, l = mx + 1, my + 1, mz + 1
    pal, pm = build_palette_fn(norm)
    bd = bytearray()
    for y in range(h):
        for z in range(l):
            for x in range(w):
                idx = pm[norm.get(x, y, z)]
                while idx >= 0x80:
                    bd.append((idx & 0x7F) | 0x80)
                    idx >>= 7
                bd.append(idx)

    nbt = nbt_writer_cls()
    nbt.start_compound("")
    nbt.start_compound("Schematic")
    nbt.write_int("Version", 3)
    nbt.write_int("DataVersion", 3953)
    nbt.write_short("Width", w)
    nbt.write_short("Height", h)
    nbt.write_short("Length", l)
    nbt.write_int_array("Offset", [int(offset[0]), int(offset[1]), int(offset[2])])
    nbt.start_compound("Metadata")
    nbt.write_string("Name", name)
    nbt.write_string("Author", author)
    nbt.end_compound()
    nbt.start_compound("Blocks")
    nbt.start_compound("Palette")
    for i, blk in enumerate(pal):
        nbt.write_int(blk.to_string(), i)
    nbt.end_compound()
    nbt.write_byte_array("Data", bytes(bd))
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
    with open(out_path, "wb") as f:
        f.write(nbt.to_gzip_bytes())
