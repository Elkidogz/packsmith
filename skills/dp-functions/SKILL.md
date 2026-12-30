---
name: dp-functions
description: "Reference for writing Minecraft datapack functions that hold up - one command per line, return-run guards, state that survives chunk unloads, fight ids instead of radii, the day count and moon phase, tick budgets, loot and trial shapes. Use before writing or reviewing any .mcfunction, loot table, recipe, trial spawner or vault for a datapack."
---

# dp-functions

Read the reference that matches the work. Each rule in them comes from a failure someone hit.

| writing | read |
|---|---|
| any `.mcfunction` | `${CLAUDE_PLUGIN_ROOT}/references/function_patterns.md` |
| loot tables, gear sets, keys | `${CLAUDE_PLUGIN_ROOT}/references/loot_patterns.md` |
| trial spawners, vaults, key chains | `${CLAUDE_PLUGIN_ROOT}/references/trial_patterns.md` |
| bosses | `${CLAUDE_PLUGIN_ROOT}/references/boss_patterns.md` |
| jigsaw structures | `${CLAUDE_PLUGIN_ROOT}/references/jigsaw_patterns.md` |
| counting deaths, stamping mobs, rewards, clocks from markers | `${CLAUDE_PLUGIN_ROOT}/references/entity_lifecycle.md` |
| custom items, crafting materials, recipes | `${CLAUDE_PLUGIN_ROOT}/references/item_patterns.md` |

## The rules that bite most often
1. **One command per line.** No line continuation exists.
2. **`tp` takes ONE destination entity:** `limit=1`.
3. **Selectors cannot see unloaded chunks.** Anything that pays out on disappearance needs the loaded-only test, and a score that
   remembers. Teardown by selector misses the copies sitting in unloaded chunks.
4. **Per-copy state for worldgen structures.** A fake-player score exists once per world, so every copy of a structure would share
   it. Keep state in a block in the room, or in storage keyed by the copy.
5. **Shapes are per version.** Build loot through `scripts/_versions.py`.
6. **A load test proves loading, not keeping.** Block entities (trial spawners, vaults) drop bad fields silently. Prove them with a
   read-back (`scripts/trial_readback.py`, `scripts/vendor/test_server.py`).
7. **A mechanic you have only read about** gets probed in the game, against a control that must change, before you rely on it.
8. **Counting deaths and stamping mobs** is where the most bugs are: the kill statistic and `killed_by_player` disagree; death tokens
   must not stack; mark mobs with a score, not a tag; a reward dropped where a mob died lands in the lava that killed it.
9. **A custom item a recipe must tell apart is a stripped spawn egg,** not `custom_data` on a vanilla item: ingredients match the id
   only. One bad recipe stops the server from starting, so load-test every recipe change.

Validate with `scripts/load_test.py`, then the pack-tester agent. Anything that needs a player (a player's kill, looting, a key opening a
vault) is the user's in-game test: a headless server can only show such a thing NOT happening. Report it that way.
