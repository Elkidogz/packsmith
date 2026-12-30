# Worldgen on 26.3: what moved, measured

Measured from the vanilla 26.2 and 26.3 server jars, every file under `data/minecraft/`.
Copy shapes from the jar, never from memory or from a pre-26.3 tutorial.

## Read vanilla data from the jar

```
python -I -X utf8 ${CLAUDE_PLUGIN_ROOT}/scripts/vanilla_data.py registries                  # folders and counts
python -I -X utf8 ${CLAUDE_PLUGIN_ROOT}/scripts/vanilla_data.py list worldgen/feature
python -I -X utf8 ${CLAUDE_PLUGIN_ROOT}/scripts/vanilla_data.py show worldgen/noise_settings overworld
python -I -X utf8 ${CLAUDE_PLUGIN_ROOT}/scripts/vanilla_data.py fill PACK/.cache/vanilla/26.3-data
```

`fill` writes a folder of vanilla data for a pack's own scripts: every worldgen registry, `dimension_type`, `tags/worldgen` and `dimension/<id>.json` (taken from the `normal` world preset:
vanilla has no `dimension/` folder). It never overwrites a file that differs. The game's data generator (see the README)
also writes `reports/blocks.json` and `reports/biome_parameters`.

## Folders

| 26.2 | 26.3 | vanilla 26.3 count |
|---|---|---|
| `worldgen/configured_feature/` | `worldgen/feature/` | 240 |
| `worldgen/configured_carver/` | `worldgen/carver/` | 4 |
| `tags/worldgen/configured_feature/` | `tags/worldgen/feature/` | 1 |
| none | `worldgen/material_rule/` (surface rules as a registry) | 42 |
| none | `worldgen/material_condition/` (named surface conditions) | 8 |
| none | `worldgen/block_state_provider/` (named state providers) | 8 |
| unchanged | `worldgen/placed_feature`, `biome`, `noise`, `noise_settings`, `density_function`, `structure`, `structure_set`, `template_pool`, `processor_list`, `world_preset`, `multi_noise_biome_source_parameter_list`, `flat_level_generator_preset`; `dimension_type` | |

A pack's own dimension goes in `data/<ns>/dimension/`; vanilla's three live in `world_preset/normal`.

## Shapes

| file | 26.2 | 26.3 |
|---|---|---|
| configured feature, carver | `{"type", "config": {...}}` | **no `config`**: the fields sit beside `type` |
| block state (features, rules, providers) | `{"Name": "minecraft:x", "Properties": {...}}` | `"minecraft:x"`, or `{"id": "minecraft:x", "properties": {...}}` |
| noise_settings | `surface_rule`, `aquifers_enabled`, `ore_veins_enabled` | `material_rule` (an id such as `minecraft:overworld`, or inline), `aquifers` object (`barrier`, `exclusion`, `fluid_level_floodedness`, `fluid_level_spread`, `lava`, `surface_level`), `debug_functions` |
| noise_router | 15 fields incl. `preliminary_surface_level`, `vein_*`, aquifer fields | 8: `chunk_surface_level`, `continents`, `depth`, `erosion`, `final_density`, `ridges`, `temperature`, `vegetation`; ore veins are material rules (`minecraft:overworld/copper_ore_vein`) |
| noise | `firstOctave`, `amplitudes` | `base_octave`, `octave_count`, `base_amplitude`, `amplitude_modifiers` |
| density function | `argument1`/`argument2`, `from_y`/`to_y` | `left`/`right`, `from_coordinate`/`to_coordinate` + `axis` |
| biome | `spawners`, `spawn_costs`, `creature_spawn_probability` | `attributes."minecraft:gameplay/natural_mob_spawns"` (`spawns_by_category`, `spawn_costs`) and `"minecraft:gameplay/creature_world_gen_spawn_probability"` |
| placed_feature, structure, structure_set, template_pool, world_preset, dimension_type | | top-level keys unchanged |

Type registries renamed in `reports/registries.json` (you write these ids in `type` fields; the names did not change,
only the registry's name): `worldgen/feature` became `feature_type`, `carver` became `carver_type`, `material_rule` became `material_rule_type`,
`material_condition` became `material_condition_type`.

Surface rules: a material rule is `minecraft:sequence`, `minecraft:condition` (`if_true`, `then_run`) or
`minecraft:block` (`result_state`); a condition is an id (`minecraft:on_floor`, `minecraft:under_floor`,
`minecraft:not_underwater`, ...) or inline (`{"type": "minecraft:biome", "biome_is": "<id>" or [...]}`,
`minecraft:y_above`, `minecraft:above_preliminary_surface`). Vanilla's overworld rule is
`bedrock_floor`, the two ore veins, `overworld/surface` above the preliminary surface, then `overworld/underground`.

## What the gates catch (measured on a staging dimension)

| planted fault | MCDDD 26.3 | 26.3 server load |
|---|---|---|
| `configured_feature/` or `configured_carver/` folder | MCD214 warning (+ schema errors) | not load-tested |
| `config` wrapper on a feature | MCD602 / MCD608 | |
| `{Name: ...}` block state | MCD601 error | |
| `surface_rule` in noise_settings | MCD602 / MCD608 | |
| `aquifers_enabled` / `ore_veins_enabled` | MCD608 warning | loads (ignored) |
| biome `spawners` / `spawn_costs` | MCD608 warning | |
| biome lists a missing placed feature | MCD322 error | |
| noise_settings `material_rule` names a missing rule | **passes** | aborts: Unbound values in registry worldgen/material_rule |
| dimension lists a biome that does not exist | **passes** | aborts: Errors in registry minecraft:dimension |

For the last two **the server load is the only gate for a
dimension's references**: never ship a dimension that has not been loaded.
