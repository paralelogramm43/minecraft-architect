# Minecraft Architect v12 — Unified Ecosystem, MCP, WorldEdit & Chunker Architecture

This reference consolidates engineering patterns integrated from 7 open-source Minecraft agent/worldgen repositories.

## 1. Multi-Domain Task Router (`AIKUSAN/minecraft-agent-skills-bundle`)

Route complex Minecraft engineering requests cleanly across domains without losing safety gates:

| Domain | Scope | Built-In Tool / Pattern |
|---|---|---|
| **Structures & Sites** | `.litematic`, `.schem`, `.nbt`, CraftScript `.js`, real terrain alignment | `mc_architect.py build / inspect / site / preview / craftscript` |
| **Playable Worlds (1.21+)** | Dense BR islands, orthogonal cities, rivers, loot chests, Anvil `.mca` | `mc_architect.py world --export-world` (always 1.21.1+ `DataVersion 3955`) |
| **Datapacks & Quests** | Functions, loot tables, advancements, predicates, RPG branching dialogue | `mc_architect.py quest`, `pack_format: 48` (`supported_formats: 48..121`) |
| **Commands & RCON** | Scoreboards, selectors, NBT paths, JSON `tellraw`, `.mcfunction` linting | `MA0610` static command-tree linter before shipping |
| **Live Server WorldEdit** | Running `/cs` CraftScripts & `//undo` as a real online player | `scripts/mcp_server.py` + `weditmcpbridge` Actor pattern |
| **High-Speed Offline WorldGen** | Bit-exact 1,500–2,000+ chunks/s pre-generation in Rust | `chunker-worldgen` (`0.2.1`) parallel JobSpec + resumable checkpoints |
| **Bot QA & Verification** | Static `MA####` checks, PackTest / GameTest, headless verification | `mc_architect.py analyze / selftest / doctor` |

## 2. Named Static Diagnostic Codes (`stellarfeline/delvewright` + `yimeng-YM/minecraft-build-design`)

Every structure or datapack MUST pass static analysis (`mc_architect.py analyze`) before delivery:
- **`MA0101`** (Error): Invalid or malformed Minecraft block ID.
- **`MA0210`** (Warning): Dark reachable interior floor (`light == 0`, mob-spawnable) — add lanterns, torches, or campfires.
- **`MA0310`** (Warning): Floating structural blocks disconnected from the ground plane (BFS support check).
- **`MA0510`** (Warning): Overwrite of existing player-built blocks when aligning to a real save (`site` mode).
- **`MA0610`** (Error): Invalid `.mcfunction` command syntax (leading `/`, unknown 1.21+ command, unbalanced `{}`/`[]`).
- **`MA0710`** (Error): Floating or lid-blocked loot chest.

## 3. WorldEdit CraftScript & Live Server Bridge (`Lucas-Buckley/mcp-worldedit-craftscript`)

- **Why RCON alone cannot run `//` or `/cs`**: WorldEdit intercepts `//` commands and `/cs` via its own chat hook outside vanilla's Brigadier command tree. Even `execute as <player>` over RCON cannot reach WorldEdit commands.
- **Correct Live Bridge Pattern**: Pair a lightweight server-side bridge mod (`weditmcpbridge` on `127.0.0.1:25577`, never exposed publicly) that wraps `ServerPlayer` into a WorldEdit `Actor` and dispatches a `CommandEvent` on WorldEdit's event bus — preserving the player's live selection and `//undo` history.
- **Local vs. Remote MCP Security**:
  - Same machine: use `scripts/mcp_server.py` over **stdio** (zero network exposure).
  - Remote multi-user server: require TLS on port 443 + OAuth 2.1 / in-game whispered one-time login code verification (`online-mode=true`) and verify the player is currently online on every mutating call.

## 4. Large-Structure MCP Pattern (`joshdevous/minecraft-builder-claude-mcp-server`)

- For small/medium builds (`< 300` blocks), pass the JSON `blocks` array directly to `create_minecraft_structure`.
- For large structures (`300+` blocks), **write the JSON blueprint to a file first** and pass `json_file_path` so LLM tool outputs never truncate.

## 5. High-Speed Rust Pre-Generation (`mochensky/chunker-worldgen`)

When scaling beyond Python's ~1,000 chunks/s Anvil export (e.g. `4096×4096+` worlds or bit-exact vanilla terrain + custom POI stamping):
1. Pre-generate base Overworld terrain offline in Rust using `chunker-worldgen = "0.2.1"` (`World` + `JobSpec`, parallel workers, resumable checkpoints, external chunk support).
2. Stamp custom `minecraft-architect` cities, orthogonal road networks, pro-builder interiors, and grounded `LootTable` chests into the generated `region/r.*.*.mca` files using `scripts/anvil_exporter.py` (always keeping 1.21.1+ `DataVersion 3955` for clean auto-conversion in newer Minecraft releases).
