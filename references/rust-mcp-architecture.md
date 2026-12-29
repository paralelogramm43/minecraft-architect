# Rust Agent-Native Engine & MCP Server (Forma-Style 5-Tool Protocol)

Native Rust CLI and stdio JSON-RPC 2.0 MCP server for Claude Code, Cursor, Qoder, and in-game bots.

## Build

```bash
unzip mc-architect-rust-engine.zip
cd rust-engine
cargo build --release
```

## MCP Server Configuration

```json
{
  "mcpServers": {
    "mc-architect": {
      "command": "/path/to/mc-architect",
      "args": ["--mcp"]
    }
  }
}
```

## Exposed Agent-Native Tools

- `palette`: Synthesize a color-theory Minecraft palette (Hue Shifting + 60-30-10 + Value Contrast).
- `eval`: Compile Blueprint DSL JSON into voxel geometry with 3-layer framing, roofs, and BFS lighting.
- `inspect`: Return structured scene-graph telemetry (bounds, 60-30-10 balance, value contrast, lighting, block-state validation).
- `tx`: Apply atomic edits (`add_detail`, `patch_volume`, `set_palette`, `undo`).
- `export`: Export `.litematic`, `.schem`, `.nbt`, or `.mcfunction`.
