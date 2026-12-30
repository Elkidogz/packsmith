---
name: dp-worldgen
description: "Reference for Minecraft worldgen on 26.3 and 26.4 - features (trees, geodes, hay, pumpkins, melons, crops, rocks, ores, decoration), placed features, decor pools that put features in and around a structure, a pack's own biomes, carvers, terrain, dimensions (scaffolded by dimension_new.py), buildings in a biome and world presets - with file shapes measured from the game's jar. Use before planning or writing any worldgen or a new dimension, and in every structure pack's design phase (dp-design step 3)."
---

# dp-worldgen: features, biomes and dimensions

Hay bales and pumpkins at a farm, a village's own trees, geodes near a mine: these make a place its own. Plan them in the design
phase; the `worldgen-builder` agent writes them. Before placing anything into built terrain, follow section 14 of
`${CLAUDE_PLUGIN_ROOT}/references/build_lessons.md`.

## Where features go: pick the route first

| the structure stands in | route | why |
|---|---|---|
| vanilla biomes (most structure packs) | **decor pools**: `feature_pool_element`s in the structure's own template pools | Vanilla biomes cannot gain features without overriding the biome file, and an override fights every other pack that touches it. |
| the pack's own biomes | the biome's `features` list (by generation step) | The pack owns the file. |
| the pack's own dimension | its biomes, plus its `dimension` and `world_preset` | The preset carries every biome of its dimension. |

Never write `data/minecraft/worldgen/biome/*` to add a feature.

## The decor pool (the vanilla village way)

Each structure piece that should have something around it has a jigsaw pointing at a decor pool:

```json
{"fallback": "minecraft:empty", "elements": [
  {"weight": 2, "element": {"element_type": "minecraft:single_pool_element", "location": "<ns>:village/lamp_1",
                            "processors": "minecraft:empty", "projection": "rigid"}},
  {"weight": 1, "element": {"element_type": "minecraft:feature_pool_element", "feature": "minecraft:pile_hay", "projection": "rigid"}},
  {"weight": 1, "element": {"element_type": "minecraft:feature_pool_element", "feature": "<ns>:village_tree", "projection": "rigid"}},
  {"weight": 3, "element": {"element_type": "minecraft:empty_pool_element"}}]}
```

- `feature` names a **placed feature**: a vanilla one (`minecraft:pile_hay`, `pile_melon`, `pile_pumpkin`, `pile_snow`,
  `flower_plain`, ...; confirm each id with `vanilla_data.py list worldgen/placed_feature`) or the pack's own.
- Empty elements keep it sparse. Weights set the mix.
- Crop fields, gardens and orchards are template pieces; scatter around them comes from decor pools.

## Folders and shapes

The full table, with every shape change, is `${CLAUDE_PLUGIN_ROOT}/references/worldgen_263.md`. In short:

| registry | folder since 26.3 | note |
|---|---|---|
| configured feature | `worldgen/feature/` | was `configured_feature/`; **no `config` wrapper**, the fields sit beside `type` |
| placed feature | `worldgen/placed_feature/` | `feature` + `placement` list |
| carver | `worldgen/carver/` | was `configured_carver/`; no `config` wrapper |
| biome | `worldgen/biome/` | spawns in `attributes."minecraft:gameplay/natural_mob_spawns"`, not `spawners` |
| surface rules | `worldgen/material_rule/` | noise_settings names one with `material_rule` |
| surface conditions | `worldgen/material_condition/` | named conditions (`minecraft:on_floor`, ...) |
| state providers | `worldgen/block_state_provider/` | named providers |

Block states are `"minecraft:x"` or `{"id": ..., "properties": {...}}`, never `{"Name": ...}`. Read vanilla files from the jar with
`python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/vanilla_data.py"` (`list`, `show`, `fill`), not from memory.

A placed feature:

```json
{"feature": "minecraft:dead_bush", "placement": [
  {"type": "minecraft:count", "count": 2}, {"type": "minecraft:in_square"},
  {"type": "minecraft:heightmap", "heightmap": "WORLD_SURFACE_WG"}, {"type": "minecraft:biome"}]}
```

One used from a decor pool needs no `in_square`, `count` or `biome` filter: it is placed at the jigsaw.
- It places **only at jigsaw points the pool tree reaches**. Plan those jigsaws.
- A `heightmap` modifier drops it to the natural surface, which can be below a raised foundation. On a pad use a
  `block_predicate_filter` on the block below instead.
- Files prove the elements exist, not that the features appear. Look at a natural copy.

## Techniques

Thirteen recipes are in `${CLAUDE_PLUGIN_ROOT}/references/worldgen_techniques.md`: full-chunk `cuboid` cover; spread before
`heightmap`; `sequence` and `overlay` decor; tree clearance; lights that never clump; loot budgets and placeholder spawners; one layout
with many palettes (`direct` aliases); `corner_constraint` (26.4); a level prop on a slope; exactly one special room; geode boulders and
disk repaints; bone-meal flora; crevasse gorges (26.4).

## A new dimension

Start from the scaffold, never from a blank folder:

```
python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/dimension_new.py" --ns <ns> --dim <name> --out <staging> \
    --fog "#rrggbb" --sky "#rrggbb" \
    --biome "<biome>=<vanilla base>,top=<block>,under=<block>[,shore=<block>,cliff=<block>],water=#..,grass=#..,foliage=#..,fog=#.." \
    --biome "<biome2>=<vanilla base>,..."
```

It writes, all from the vanilla jar: the `dimension_type`, `noise_settings`, the pack's `material_rule`, one biome per `--biome` copied
from its vanilla base with your colours, a `multi_noise` dimension listing **every** biome (list neighbours are climate neighbours, so put
a mild biome between two extremes), the `#<ns>:has_structure/<dim>` tag, and `enter`/`leave` functions.

Then make it the place's own: the biomes' `features` lists take the pack's placed features; terrain changes go in `noise_settings` and its
density functions (change one thing at a time); caves in `carvers`. A world type needs a `world_preset` listing every biome.

## The dimension rules

`scripts/worldgen_rules.py PACK` checks them: one row per rule (PASS, FAIL, N/A with why, or LOOK when only a map can tell), and exit 1 on
any FAIL of weight 9 or more.

| rule | what it asks |
|---|---|
| TERRAIN_01-04 | horizon anchored at `sea_level`; low plus high frequency noise; flat shelves where buildings go; clamped floor and ceiling. A dimension on vanilla's router meets them: N/A |
| BIOME_01 | biomes spread over at least 3 climate axes, no two identical parameter boxes |
| BIOME_02 | a mid-temperature biome between a cold and a hot one |
| BIOME_03 | each biome 250-400 blocks across or more: LOOK |
| SURF_01 | every pack biome has a top block and a filler |
| SURF_02 | a `minecraft:steep` guard strips the crust off cliffs |
| SURF_03 | waterline or altitude bands |
| FEAT_01 | 11 feature steps; rocks, geodes, disks and lakes never in step 9 or later |
| FEAT_02 | surface jigsaws use `project_start_to_heightmap: WORLD_SURFACE_WG` |
| FEAT_03 | three tiers in every biome: underground, ground cover, trees |
| ATMOS_01 | light 0-1; every biome's water, fog and sky colours set, as `"#RRGGBB"` |
| ATMOS_02 | `min_y` and `height` multiples of 16, `logical_height <= height`, and the gameplay attributes |

## Buildings in a biome

A structure that belongs to a biome names the biome tag, never a list:

```json
{"type": "minecraft:jigsaw", "biomes": "#<ns>:has_structure/<dim>", "step": "surface_structures",
 "start_pool": "<ns>:<dim>/<building>", "size": 1, "start_height": {"absolute": 0},
 "project_start_to_heightmap": "WORLD_SURFACE_WG", "max_distance_from_center": 80, "terrain_adaptation": "beard_thin",
 "spawn_overrides": {}, "use_expansion_hack": false}
```

with a `structure_set` (`random_spread`, a salt of its own). For a building in both a pack biome and vanilla ones, list the vanilla biomes
in the same tag. `jigsaw-builder` builds the pieces; this skill only places them.

## Proving it

1. `worldgen_rules.py <staging>`: no FAIL row.
2. `pack_inventory.py check ZIP`: presets carry their dimension's biomes. `compare OLD NEW` shows anything lost in an update.
3. `load_test.py ZIP`: PASS. The server load is the only gate for a dimension's biome ids and a noise setting's `material_rule`: static
   checkers have passed both wrong.
4. On a server **with structures on** (`test_server.boot(zip, structures=True)`; the default flat world generates none):
   `execute in <ns>:<dim> positioned 0 64 0 run locate biome <id>` for every biome, `locate structure` for every building, and a vanilla biome
   that must not be found. dp_test's `biomes` row does this from a pack's test file.
5. Look at a generated copy: the features must be seen around it, not only exist in the files.

## Pitfalls

1. **A world preset that misses biomes.** One pack shipped a world type with 5 of its 35 biomes.
2. **An update that loses features, biomes or spawns.** Compare with the last release.
3. **Geodes and lakes near structures** cut into the build: keep them away from walls, or filter them.
4. **Trees in a pool** grow from the jigsaw's block. Point it up from grass or dirt, or nothing grows.
5. **Credits:** a feature taken from another pack needs its licence and a credit.
