#!/usr/bin/env python3
"""
dataset_hub.py — Open-Source Minecraft Schematic Dataset Hub for minecraft-architect v5.
Integrates:
  1. Hack337/Minecraft-Schematics (Hugging Face) — 669 curated builds (.litematic, .schem, 3D JSON, EN+RU prompts)
  2. team6013/team109-MC-litematics (Hugging Face) — native .litematic collection
  3. CasualMinecraft/casual-builds (GitHub) — Java 1.21+ categorized .litematic/.schem builds

Zero external dependencies (pure Python stdlib).
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

USER_AGENT = "Mozilla/5.0 (compatible; Google-Agent; +https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"

DATASET_SOURCES: Dict[str, Dict[str, Any]] = {
    "hack337": {
        "name": "Hack337/Minecraft-Schematics",
        "platform": "huggingface",
        "url": "https://huggingface.co/datasets/Hack337/Minecraft-Schematics",
        "api_tree": "https://huggingface.co/api/datasets/Hack337/Minecraft-Schematics/tree/main",
        "raw_base": "https://huggingface.co/datasets/Hack337/Minecraft-Schematics/resolve/main",
        "formats": [".litematic", ".schem", "blueprints/*.json"],
        "notes": "669 curated builds, 946 vanilla 1.18-1.21 blocks, EN+RU queries + <think> logs. Legacy .schematic auto-filtered.",
    },
    "team109": {
        "name": "team6013/team109-MC-litematics",
        "platform": "huggingface",
        "url": "https://huggingface.co/datasets/team6013/team109-MC-litematics",
        "api_tree": "https://huggingface.co/api/datasets/team6013/team109-MC-litematics/tree/main",
        "raw_base": "https://huggingface.co/datasets/team6013/team109-MC-litematics/resolve/main",
        "formats": [".litematic"],
        "notes": "Native .litematic schematics with documentation and screenshots (technical & farm builds).",
    },
    "casual": {
        "name": "CasualMinecraft/casual-builds",
        "platform": "github",
        "url": "https://github.com/CasualMinecraft/casual-builds",
        "api_tree": "https://api.github.com/repos/CasualMinecraft/casual-builds/git/trees/main?recursive=1",
        "raw_base": "https://raw.githubusercontent.com/CasualMinecraft/casual-builds/main",
        "formats": [".litematic", ".schem"],
        "notes": "Java 1.21+ categorized builds: bases, decorative, farms, redstone, utilities + material lists.",
    },
    "world_heightmaps": {
        "name": "novaia/world-heightmaps-360px",
        "platform": "huggingface",
        "url": "https://huggingface.co/datasets/novaia/world-heightmaps-360px",
        "formats": ["PNG heightmap (SRTM 1 Arc-Second)"],
        "notes": "574k real-world Earth SRTM heightmaps for realistic mountains, valleys, and islands (pass via --heightmap to world_architect.py).",
    },
    "passage_dsm": {
        "name": "thalesgroup/passage",
        "platform": "huggingface",
        "url": "https://huggingface.co/datasets/thalesgroup/passage",
        "formats": ["512x512 DSM Parquet"],
        "notes": "512x512 ALOS elevation maps built for terrain pathfinding and road routing.",
    },
    "vanilla_trees_wp": {
        "name": "almic/VanillaTrees",
        "platform": "github",
        "url": "https://github.com/almic/VanillaTrees",
        "formats": ["WorldPainter Custom Layers"],
        "notes": "Pre-made WorldPainter custom tree layers and brushes.",
    },
    "terra_origen": {
        "name": "Rearth/Origen",
        "platform": "github",
        "url": "https://github.com/Rearth/Origen",
        "formats": ["Terra 1.20+ Worldgen Pack"],
        "notes": "Procedural continents, wide navigable & subterranean rivers, custom trees, and biome distributions.",
    },
}


def _http_get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_get_json(url: str, timeout: int = 20) -> Any:
    return json.loads(_http_get(url, timeout=timeout).decode("utf-8"))


def list_sources() -> Dict[str, Any]:
    return {"status": "ok", "sources": DATASET_SOURCES}


def fetch_hack337_index(cache_dir: str = ".mc_dataset_cache") -> List[Dict[str, Any]]:
    """Fetch & cache Hack337/Minecraft-Schematics mapping, filtering out legacy .schematic."""
    os.makedirs(cache_dir, exist_ok=True)
    cache_path = Path(cache_dir) / "hack337_index.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    raw_base = DATASET_SOURCES["hack337"]["raw_base"]
    entries: List[Dict[str, Any]] = []
    try:
        mapping = _http_get_json(f"{raw_base}/schematics_mapping.json")
        if isinstance(mapping, dict):
            for fname, meta in mapping.items():
                low = fname.lower()
                if low.endswith(".schematic"):
                    continue  # Reject legacy pre-1.13 numeric format
                if not (low.endswith(".litematic") or low.endswith(".schem")):
                    continue
                title = meta.get("title", fname) if isinstance(meta, dict) else str(meta)
                desc = meta.get("description", "") if isinstance(meta, dict) else ""
                entries.append({
                    "source": "hack337",
                    "path": f"schematics/{fname}",
                    "format": Path(fname).suffix.lower(),
                    "title": title,
                    "description": desc,
                    "download_url": f"{raw_base}/schematics/{urllib.parse.quote(fname)}",
                })
    except Exception:
        # Fallback to Hugging Face tree API
        tree = _http_get_json(f"{DATASET_SOURCES['hack337']['api_tree']}/schematics")
        for item in tree:
            p = item.get("path", "")
            low = p.lower()
            if low.endswith(".litematic") or low.endswith(".schem"):
                entries.append({
                    "source": "hack337",
                    "path": p,
                    "format": Path(p).suffix.lower(),
                    "title": Path(p).stem,
                    "description": "",
                    "download_url": f"{raw_base}/{urllib.parse.quote(p)}",
                })

    cache_path.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    return entries


def fetch_casual_index(cache_dir: str = ".mc_dataset_cache") -> List[Dict[str, Any]]:
    """Fetch & cache CasualMinecraft/casual-builds 1.21+ .litematic/.schem files."""
    os.makedirs(cache_dir, exist_ok=True)
    cache_path = Path(cache_dir) / "casual_index.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    data = _http_get_json(DATASET_SOURCES["casual"]["api_tree"])
    raw_base = DATASET_SOURCES["casual"]["raw_base"]
    entries: List[Dict[str, Any]] = []
    for item in data.get("tree", []):
        p = item.get("path", "")
        low = p.lower()
        if item.get("type") == "blob" and (low.endswith(".litematic") or low.endswith(".schem")):
            parts = p.split("/")
            category = parts[0] if len(parts) > 1 else "misc"
            entries.append({
                "source": "casual",
                "path": p,
                "category": category,
                "format": Path(p).suffix.lower(),
                "title": Path(p).stem.replace("-", " ").replace("_", " "),
                "description": f"CasualMinecraft 1.21+ ({category})",
                "download_url": f"{raw_base}/{urllib.parse.quote(p)}",
            })
    cache_path.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    return entries


def fetch_team109_index(cache_dir: str = ".mc_dataset_cache") -> List[Dict[str, Any]]:
    """Fetch & cache team6013/team109-MC-litematics .litematic files."""
    os.makedirs(cache_dir, exist_ok=True)
    cache_path = Path(cache_dir) / "team109_index.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    raw_base = DATASET_SOURCES["team109"]["raw_base"]
    tree = _http_get_json(f"{DATASET_SOURCES['team109']['api_tree']}?recursive=true")
    entries: List[Dict[str, Any]] = []
    for item in tree:
        p = item.get("path", "")
        if p.lower().endswith(".litematic"):
            entries.append({
                "source": "team109",
                "path": p,
                "format": ".litematic",
                "title": Path(p).stem,
                "description": f"team109-MC-litematics ({p})",
                "download_url": f"{raw_base}/{urllib.parse.quote(p)}",
            })
    cache_path.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    return entries


def search_datasets(
    query: str,
    sources: Optional[List[str]] = None,
    limit: int = 15,
    cache_dir: str = ".mc_dataset_cache",
) -> Dict[str, Any]:
    """Search across indexed open datasets (Hack337, CasualMinecraft, team109) by EN/RU keywords."""
    target = sources or ["hack337", "casual", "team109"]
    tokens = [t.strip().lower() for t in query.split() if t.strip()]
    all_entries: List[Dict[str, Any]] = []
    errors: Dict[str, str] = {}

    fetchers = {
        "hack337": fetch_hack337_index,
        "casual": fetch_casual_index,
        "team109": fetch_team109_index,
    }
    for src in target:
        fn = fetchers.get(src)
        if not fn:
            continue
        try:
            all_entries.extend(fn(cache_dir=cache_dir))
        except Exception as exc:
            errors[src] = str(exc)

    scored: List[Tuple[int, Dict[str, Any]]] = []
    for e in all_entries:
        hay = f"{e.get('title', '')} {e.get('description', '')} {e.get('path', '')} {e.get('category', '')}".lower()
        if not tokens:
            scored.append((1, e))
        else:
            score = sum(2 if t in e.get("title", "").lower() else (1 if t in hay else 0) for t in tokens)
            if score > 0:
                scored.append((score, e))
    scored.sort(key=lambda x: -x[0])
    return {
        "status": "ok",
        "query": query,
        "total_indexed": len(all_entries),
        "matches": [e for _, e in scored[:limit]],
        "errors": errors,
    }


def download_schematic(source: str, rel_path: str, out_dir: str = "downloaded_schematics") -> Dict[str, Any]:
    """Download a single modern .litematic/.schem/JSON blueprint from a configured dataset."""
    if source not in DATASET_SOURCES:
        raise ValueError(f"Unknown dataset source '{source}'. Choose from: {list(DATASET_SOURCES)}")
    if rel_path.lower().endswith(".schematic"):
        raise ValueError("Refusing legacy pre-1.13 .schematic file (numeric IDs lack modern block states). Use .litematic or .schem.")

    raw_base = DATASET_SOURCES[source]["raw_base"]
    url = f"{raw_base}/{urllib.parse.quote(rel_path)}"
    data = _http_get(url, timeout=30)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, os.path.basename(rel_path))
    with open(out_path, "wb") as f:
        f.write(data)
    return {"status": "ok", "source": source, "url": url, "saved_to": out_path, "bytes": len(data)}


def convert_hack337_blueprint_to_dsl(hack337_json_path: str) -> Dict[str, Any]:
    """
    Convert a Hack337 3D-grid JSON blueprint ({size, palette, layers}) into a starter
    minecraft-architect v5 Blueprint DSL by analyzing footprint, height tiers, and dominant materials.
    """
    with open(hack337_json_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    size = raw.get("size", [11, 8, 11])
    w, h, d = int(size[0]), int(size[1]), int(size[2])
    palette_map: Dict[str, str] = raw.get("palette", {})
    layers: List[List[str]] = raw.get("layers", [])

    counts: Dict[str, int] = {}
    for layer in layers:
        for row in layer:
            for ch in row:
                if ch == ".":
                    continue
                blk = palette_map.get(ch, "")
                if blk and blk != "minecraft:air":
                    short = blk.replace("minecraft:", "").split("[")[0]
                    counts[short] = counts.get(short, 0) + 1

    sorted_blocks = sorted(counts.items(), key=lambda kv: -kv[1])
    dominant = [b for b, _ in sorted_blocks[:12]]

    def _pick(substrs: Tuple[str, ...], default: str) -> str:
        for b in dominant:
            if any(s in b for s in substrs):
                return b
        return default

    wall_blk = _pick(("planks", "terracotta", "concrete", "bricks", "calcite", "quartz", "stone"), "calcite")
    frame_blk = _pick(("log", "wood", "blackstone", "deepslate", "nether_bricks"), "spruce_log")
    roof_blk = _pick(("stairs", "deepslate", "prismarine", "copper", "dark_oak"), "deepslate_tile_stairs")
    if not roof_blk.endswith("_stairs"):
        roof_blk = "deepslate_tile_stairs"

    span_w = max(7, w if w % 2 == 1 else w - 1)
    span_d = max(7, d if d % 2 == 1 else d - 1)
    wall_h = max(4, min(7, h // 2))

    return {
        "name": Path(hack337_json_path).stem.replace("_", " ").title(),
        "author": "Minecraft Architect v5 (from Hack337 Blueprint)",
        "biome": "plains",
        "seed": 101,
        "source_metadata": {
            "origin_dataset": "Hack337/Minecraft-Schematics",
            "original_dimensions": [w, h, d],
            "top_blocks": dominant[:8],
        },
        "palette": {
            "foundation": ["cobblestone", "stone_bricks", "andesite"],
            "wall_gradient": [wall_blk, "diorite", wall_blk],
            "upper_wall_gradient": [wall_blk, "calcite", "white_terracotta"],
            "frame": frame_blk,
            "beam": frame_blk,
            "floor": "spruce_planks",
            "roof_field": roof_blk,
            "roof_slab": roof_blk.replace("_stairs", "_slab"),
            "roof_block": "deepslate_tiles",
            "roof_trim": "spruce_stairs",
            "roof_trim_slab": "spruce_slab",
            "glass": "yellow_stained_glass_pane",
            "shutter": "spruce_trapdoor",
            "sill": "spruce_slab",
            "corbel": "spruce_stairs",
            "door": "spruce_door",
            "fence": "spruce_fence",
            "button": "spruce_button",
            "wall_trim": "cobblestone_wall",
            "leaves": "azalea_leaves",
        },
        "volumes": [
            {
                "id": "main_mass",
                "role": "main_hall",
                "origin": [4, 0, 4],
                "size": [span_w, wall_h, span_d],
                "foundation_height": 1,
                "external_frame": True,
                "beam_buttons": True,
                "beam_ceiling": True,
                "bay_spacing": 4,
                "roof": {"type": "swoop_gable", "axis": "x", "overhang": 2, "trim": True, "ridge_detail": "alternating"},
                "openings": [
                    {"kind": "double_door", "wall": "south", "offset": 0, "y_offset": 1},
                    {"kind": "arched_window", "wall": "west", "offset": 0, "y_offset": 2, "width": 3, "height": 2, "shutters": True},
                    {"kind": "arched_window", "wall": "east", "offset": 0, "y_offset": 2, "width": 3, "height": 2, "shutters": True},
                ],
            }
        ],
        "details": [
            {"kind": "porch", "volume_id": "main_mass", "wall": "south", "width": 5, "depth": 3},
            {"kind": "terrain_base"},
            {"kind": "stone_path", "volume_id": "main_mass"},
        ],
        "auto_interior": True,
        "auto_lighting": True,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Minecraft Architect v5 — Open Dataset Hub (Hack337, team109, CasualMinecraft)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("sources", help="List configured open schematic datasets")

    ps = sub.add_parser("search", help="Search builds across open datasets")
    ps.add_argument("query", nargs="?", default="")
    ps.add_argument("--source", choices=["hack337", "team109", "casual"], action="append", default=None)
    ps.add_argument("--limit", type=int, default=15)

    pf = sub.add_parser("fetch", help="Download a .litematic/.schem file from a dataset")
    pf.add_argument("source", choices=["hack337", "team109", "casual"])
    pf.add_argument("path", help="Relative path inside the dataset repo")
    pf.add_argument("-o", "--out-dir", default="downloaded_schematics")

    pc = sub.add_parser("convert-hack337", help="Convert a Hack337 3D-JSON blueprint to v5 Blueprint DSL")
    pc.add_argument("input_json")
    pc.add_argument("-o", "--output", default="converted_blueprint.json")

    args = p.parse_args()
    if args.cmd == "sources":
        print(json.dumps(list_sources(), indent=2, ensure_ascii=False))
    elif args.cmd == "search":
        print(json.dumps(search_datasets(args.query, args.source, args.limit), indent=2, ensure_ascii=False))
    elif args.cmd == "fetch":
        print(json.dumps(download_schematic(args.source, args.path, args.out_dir), indent=2, ensure_ascii=False))
    elif args.cmd == "convert-hack337":
        dsl = convert_hack337_blueprint_to_dsl(args.input_json)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(dsl, f, indent=2, ensure_ascii=False)
        print(json.dumps({"status": "ok", "output": args.output}, indent=2))


if __name__ == "__main__":
    main()
