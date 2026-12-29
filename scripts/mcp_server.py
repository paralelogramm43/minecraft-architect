#!/usr/bin/env python3
"""
mcp_server.py — Zero-API-Cost Python MCP (stdio) Server for minecraft-architect (v12).

Inspired by:
  - joshdevous/minecraft-builder-claude-mcp-server (direct JSON + large-structure file-based JSON to .schem)
  - Lucas-Buckley/mcp-worldedit-craftscript (CraftScript generation & local stdio entry point)

Runs over standard JSON-RPC 2.0 stdio (works with Claude Desktop, Claude Code, Cursor, Gemini CLI, Codex).
No external MCP SDK required for basic stdio framing — zero extra install friction!
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import v12_pro_suite as pro  # noqa: E402

TOOLS = [
    {
        "name": "create_minecraft_structure",
        "description": "Compile a JSON structure (direct blocks array or json_file_path for 300+ block builds) with automatic block-state connections, grass-under-plants rules, MA-code static audit, interactive 3D HTML preview, and WorldEdit CraftScript (.js).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "blocks": {"type": "array", "items": {"type": "object"}},
                "json_file_path": {"type": "string"},
                "out_dir": {"type": "string"},
                "night_preview": {"type": "boolean"},
            },
            "required": ["name", "out_dir"],
        },
    },
    {
        "name": "audit_minecraft_site",
        "description": "Read real terrain and existing player blocks from a Minecraft Java 1.21+ save folder around (x, z).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "world_dir": {"type": "string"},
                "x": {"type": "integer"},
                "z": {"type": "integer"},
                "chunk_radius": {"type": "integer"},
            },
            "required": ["world_dir"],
        },
    },
    {
        "name": "doctor_and_selftest",
        "description": "Run environment health checks and an end-to-end offline self-test of minecraft-architect v12.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _blocks_to_voxels(blocks: List[Dict[str, Any]]) -> Dict[Tuple[int, int, int], str]:
    vox: Dict[Tuple[int, int, int], str] = {}
    for b in blocks:
        x, y, z = int(b["x"]), int(b["y"]), int(b["z"])
        bt = str(b.get("block_type") or b.get("block") or "minecraft:stone").strip()
        if not bt.startswith("minecraft:"):
            bt = f"minecraft:{bt}"
        vox[(x, y, z)] = bt
    return vox


def handle_tool_call(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "create_minecraft_structure":
        struct_name = args["name"]
        out_dir = Path(args["out_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        if args.get("json_file_path"):
            payload = json.loads(Path(args["json_file_path"]).read_text(encoding="utf-8"))
            raw_blocks = payload.get("blocks", [])
        else:
            raw_blocks = args.get("blocks", [])
        vox = pro.update_block_states(_blocks_to_voxels(raw_blocks))
        audit = pro.static_analyze(vox)
        cs = pro.export_craftscript(vox, str(out_dir / f"{struct_name}.js"), struct_name)
        prev = pro.export_interactive_html_preview(
            vox, str(out_dir / f"{struct_name}_preview.html"),
            title=struct_name, night_mode=bool(args.get("night_preview", False)),
        )
        return {"audit": audit, "craftscript": cs, "preview": prev}

    if name == "audit_minecraft_site":
        return pro.read_mca_site_summary(
            args["world_dir"],
            int(args.get("x", 0)),
            int(args.get("z", 0)),
            int(args.get("chunk_radius", 1)),
        )

    if name == "doctor_and_selftest":
        root = SCRIPT_DIR.parent
        return {
            "doctor": pro.run_doctor(root),
            "selftest": pro.run_selftest(Path("/tmp/mc_architect_selftest")),
        }

    raise ValueError(f"Unknown tool: {name}")


def main() -> None:
    """Minimal JSON-RPC 2.0 MCP stdio loop."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            rid = req.get("id")
            method = req.get("method", "")
            params = req.get("params") or {}
            if method == "initialize":
                result = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "minecraft-architect-mcp", "version": "12.0.0"},
                }
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                out = handle_tool_call(params["name"], params.get("arguments") or {})
                result = {"content": [{"type": "text", "text": json.dumps(out, indent=2)}]}
            else:
                result = {}
            if rid is not None:
                sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": rid, "result": result}) + "\n")
                sys.stdout.flush()
        except Exception as exc:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": str(exc)}}) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
