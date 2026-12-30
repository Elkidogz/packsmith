# Worldgen techniques worth using (26.3)

Thirteen recipes that the skill's feature-type table does not teach. They come from studying the datapack creator
kanokarob's worldgen videos and packs.

**Those packs carry no licence.** Every JSON below was written fresh, from vanilla 26.3 shapes, for the `example`
namespace. Use the method, never the files.

**Proof.** Every JSON block below was loaded on a headless vanilla 26.3 server as one test pack: it loads with no registry errors. That proves the shapes parse and the references
bind. It does not prove how anything looks in a world; check that in the game. Blocks marked **26.4** were
not part of that run.

Replace `example:` with the pack's namespace. A `<!-- file: ... -->` line names the path the block was loaded from.

---

## 1. Full-chunk ground cover with `cuboid`

One position becomes a box of positions. `xz_size 15, y_size 1` covers all 256 columns of the chunk, and the
`heightmap` after it snaps each one to the ground. In 26.3 each axis counts `0..size` inclusive and the minimum
size is 1, so `y_size 1` is **2 layers**: 512 positions, each column tried twice. The second try fails the air
filter (the first already placed), so the cover looks right; it only costs time. There is no 1-layer cuboid in
26.3 (measured in the jar). One feature lays an even cover with no bald spots, in place of
three to five patch features.

<!-- file: data/example/worldgen/placed_feature/ground_cover.json -->
```json
{"feature": "minecraft:grass",
 "placement": [
  {"type": "minecraft:cuboid", "xz_size": 15, "y_size": 1, "include_edges": true, "include_interior": true},
  {"type": "minecraft:heightmap", "heightmap": "MOTION_BLOCKING_NO_LEAVES"},
  {"type": "minecraft:biome"},
  {"type": "minecraft:block_predicate_filter", "predicate": {"type": "minecraft:all_of", "predicates": [
    {"type": "minecraft:matching_block_tag", "tag": "minecraft:air"},
    {"type": "minecraft:matching_block_tag", "tag": "minecraft:supports_vegetation", "offset": [0, -1, 0]}]}}]}
```

- Skip `in_square` after `cuboid`: the box already covers the chunk.
- `MOTION_BLOCKING_NO_LEAVES` puts the cover under tree canopies; `WORLD_SURFACE_WG` lands it on the leaves.
- 512 checks per chunk (256 in 26.4) is cheap only when the first filter fails fast. Keep the cheapest test first.
- `include_edges: false` on a 3-4 box gives a cube with its edges cut off: a rounded boulder from one block.
- **26.4:** sizes count the real size. `xz_size 15` covers 0..15 in 26.3; in 26.4 write `16`.
  `y_size 1` is then one layer, 256 checks.

## 2. Spread first, then `heightmap`

The order of the `placement` list is the design. Scatter in x/z first, then snap to the surface, so each attempt
finds its own ground on a slope. Vanilla's habit (heightmap, then a y offset) floats or buries plants on hills.
`random_offset` is gone in 26.3: use `offset` with int providers.

<!-- file: data/example/worldgen/placed_feature/scattered_bushes.json -->
```json
{"feature": "minecraft:oak",
 "placement": [
  {"type": "minecraft:count", "count": 6},
  {"type": "minecraft:in_square"},
  {"type": "minecraft:offset",
   "x": {"type": "minecraft:uniform", "min_inclusive": -3, "max_inclusive": 3},
   "y": 0,
   "z": {"type": "minecraft:uniform", "min_inclusive": -3, "max_inclusive": 3}},
  {"type": "minecraft:heightmap", "heightmap": "WORLD_SURFACE_WG"},
  {"type": "minecraft:biome"},
  {"type": "minecraft:block_predicate_filter", "predicate": {"type": "minecraft:would_survive", "state": {"id": "minecraft:oak_sapling"}}}]}
```

A cluster is two stages of the same idea: `count` + `offset` for the clump centres, then `count` + a narrow
`offset` for the plants in each clump, then `heightmap`, then the filter.

## 3. Composite decor with `sequence` and `overlay`

`sequence` places its placed features in order and **stops at the first one that fails**: the pond comes first, and
the shore, reeds and trees only happen if it did. `overlay` (new in 26.3) **tries every step** whatever happens.
Steps can be placed-feature ids or inline `{"feature", "placement"}` objects.

<!-- file: data/example/worldgen/feature/pond_set.json -->
```json
{"type": "minecraft:sequence",
 "features": [
  {"feature": "minecraft:lake_lava", "placement": []},
  {"feature": "example:shore_disk", "placement": []},
  "example:scattered_bushes"]}
```

<!-- file: data/example/worldgen/feature/shore_disk.json -->
```json
{"type": "minecraft:disk", "half_height": 1,
 "radius": {"type": "minecraft:uniform", "min_inclusive": 3, "max_inclusive": 5},
 "state_provider": {"id": "minecraft:sand"},
 "target": {"type": "minecraft:matching_blocks", "blocks": ["minecraft:dirt", "minecraft:grass_block"]}}
```

(The lava lake only stands in for a pack's own lake feature; vanilla has no water `lake` feature file.)

This replaces the old marker-block chain (a block in the sky that each `vegetation_patch` swaps for the next step).

## 4. Tree clearance: `would_survive` + `volume_match`

`would_survive` (the sapling test) keeps a tree off blocks it could not grow on. A `volume_match` box above the root
asks for open air, so there are no stunted trees and no two trees grown into each other.

<!-- file: data/example/worldgen/placed_feature/clear_oak.json -->
```json
{"feature": "minecraft:oak",
 "placement": [
  {"type": "minecraft:block_predicate_filter", "predicate": {"type": "minecraft:all_of", "predicates": [
    {"type": "minecraft:would_survive", "state": {"id": "minecraft:oak_sapling"}},
    {"type": "minecraft:volume_match", "min": [-2, 1, -2], "max": [2, 6, 2],
     "match": {"type": "minecraft:matching_block_tag", "tag": "minecraft:air"}}]}}]}
```

- Size the box to the tree: the trunk height and the canopy radius.
- `volume_match` also asks "is the ground under a structure solid": vanilla's desert well checks a 5x5 box below
  itself for non-air.

## 5. Lights that never clump

Trees carry no lights unless they are meant to be magical. When they are: a rule-based foliage provider whose fallback is mostly leaves and
rarely a light block, with a rule that turns the light back to leaves if a light is already beside it. The result is
single scattered lights.

<!-- file: data/example/worldgen/block_state_provider/glow_leaves.json -->
```json
{"type": "minecraft:rule_based",
 "fallback": {"type": "minecraft:weighted", "entries": [
   {"weight": 50, "data": {"id": "minecraft:azalea_leaves", "properties": {"distance": "7", "persistent": "false", "waterlogged": "false"}}},
   {"weight": 1, "data": {"id": "minecraft:verdant_froglight", "properties": {"axis": "y"}}}]},
 "rules": [
  {"if_true": {"type": "minecraft:any_of", "predicates": [
     {"type": "minecraft:matching_blocks", "blocks": "minecraft:verdant_froglight", "offset": [1, 0, 0]},
     {"type": "minecraft:matching_blocks", "blocks": "minecraft:verdant_froglight", "offset": [-1, 0, 0]},
     {"type": "minecraft:matching_blocks", "blocks": "minecraft:verdant_froglight", "offset": [0, 1, 0]},
     {"type": "minecraft:matching_blocks", "blocks": "minecraft:verdant_froglight", "offset": [0, -1, 0]},
     {"type": "minecraft:matching_blocks", "blocks": "minecraft:verdant_froglight", "offset": [0, 0, 1]},
     {"type": "minecraft:matching_blocks", "blocks": "minecraft:verdant_froglight", "offset": [0, 0, -1]}]},
   "then": {"id": "minecraft:azalea_leaves", "properties": {"distance": "7", "persistent": "false", "waterlogged": "false"}}}]}
```

Use it as a tree's `foliage_provider` by id (`"foliage_provider": "example:glow_leaves"`). Named `block_state_provider`
files are a 26.3 registry: one per faction palette is shared by disks, columns and trees.

## 6. Loot budgets and placeholder spawners in processors

- `capped` wraps a processor and applies it to at most `limit` blocks of the piece: "at most one treasure dig per
  room", not "a 5% chance on every block".
- `append_loot` as a `block_entity_modifier` sets the loot table of the block it places (suspicious sand and gravel,
  chests, barrels, pots).
- `append_static` writes block-entity data: build with a placeholder block (black wool), and the processor turns it
  into a spawner with its own mob and light rules. No command blocks, no functions.

<!-- file: data/example/worldgen/processor_list/ruin_dressing.json -->
```json
{"processors": [
  {"processor_type": "minecraft:capped", "limit": 1,
   "delegate": {"processor_type": "minecraft:rule", "rules": [{
     "location_predicate": {"predicate_type": "minecraft:always_true"},
     "input_predicate": {"predicate_type": "minecraft:block_match", "block": "minecraft:sand"},
     "output_state": {"id": "minecraft:suspicious_sand"},
     "block_entity_modifier": {"type": "minecraft:append_loot", "loot_table": "minecraft:archaeology/desert_well"}}]}},
  {"processor_type": "minecraft:rule", "rules": [{
     "location_predicate": {"predicate_type": "minecraft:always_true"},
     "input_predicate": {"predicate_type": "minecraft:block_match", "block": "minecraft:black_wool"},
     "output_state": {"id": "minecraft:spawner"},
     "block_entity_modifier": {"type": "minecraft:append_static", "data": {
       "id": "minecraft:mob_spawner",
       "SpawnPotentials": [{"weight": 1, "data": {"entity": {"id": "minecraft:spider"},
         "custom_spawn_rules": {"block_light_limit": {"min_inclusive": 0, "max_inclusive": 7},
                                "sky_light_limit": {"min_inclusive": 0, "max_inclusive": 7}}}}]}}}]}]}
```

A `capped` rule that turns extra chests or spawners to air also caps them: a piece never ends up with six spawners.

## 7. One layout, many palettes: `direct` pool aliases

A structure's `pool_aliases` swaps one pool id for another for that structure only. A list of `direct` aliases
re-dresses the same jigsaw layout in another wood or stone: write the layout once, and one small structure file per
faction palette points its pools at that faction's pieces.

<!-- file: data/example/worldgen/structure/keep_birch.json -->
```json
{"type": "minecraft:jigsaw",
 "biomes": "#minecraft:is_forest",
 "step": "surface_structures",
 "spawn_overrides": {},
 "terrain_adaptation": "beard_thin",
 "start_pool": "example:keep/start",
 "size": 4,
 "start_height": {"absolute": 0},
 "project_start_to_heightmap": "WORLD_SURFACE_WG",
 "max_distance_from_center": 80,
 "use_expansion_hack": false,
 "pool_aliases": [
  {"type": "minecraft:direct", "alias": "example:keep/walls_oak", "target": "example:keep/walls_birch"}]}
```

`random` (one of several targets per structure) and `random_group` (aliases bound together, such as one mob theme per
copy) and `exclusion_zone` between structure sets are already in `jigsaw_patterns.md` and
`jigsaw_builder_reference.md`.

## 8. `corner_constraint` (26.4 only)

New in 26.4: a pool element can carry a `corner_constraint`, a list of checks. Each check samples a density
function at the corners of the piece's bounding box, and the piece is placed only if enough corners read inside
`acceptable_density`. Use it for underground halls, mazes and stairs that must never break the surface
or hang out of a cliff. With the overworld's terrain shape function, "density ≥ 0" means "inside solid terrain".

Measured on a 26.4 server:

```json
{
 "fallback": "minecraft:empty",
 "elements": [
  {
   "weight": 1,
   "element": {
    "element_type": "minecraft:single_pool_element",
    "location": "minecraft:village/plains/houses/plains_small_house_1",
    "processors": "minecraft:empty",
    "projection": "rigid",
    "corner_constraint": [
     {
      "density_function": "minecraft:overworld/sloped_cheese",
      "acceptable_density": {"min_inclusive": 0.0, "max_inclusive": 1000000.0},
      "padding": 0,
      "corners": "all",
      "required_corners": 8
     }
    ]
   }
  }
 ]
}
```

| Field | What it does |
|---|---|
| `density_function` | The function sampled at each corner. A vanilla id or one in your pack. `minecraft:overworld/sloped_cheese` is the overworld's terrain shape (positive = solid ground). |
| `acceptable_density` | The range a corner must read to count. `min 0.0` = inside terrain. A higher min (0.3) demands deeper burial. |
| `padding` | Grows the box by this many blocks before sampling. Padding 4 refused a spot that padding 2 allowed, so padding keeps a skin of rock around the piece. |
| `corners` | `all` (8 corners), `top` or `bottom` (4 each). Any other value is refused at load. |
| `required_corners` | How many sampled corners must pass: an int 1..8 for `all`, 1..4 for `top`/`bottom` (the game also takes a `{min_inclusive, max_inclusive}` range). |

What a refusal does (measured): a **start piece** that fails makes the whole structure fail ("Failed to place
structure"). A shallow start (6 blocks under the surface) failed at all nine test spots, where the unconstrained
structure broke the surface at all nine. A child piece that fails is dropped. Whether the jigsaw then tries the
pool's other elements or its fallback was not measured, so give a constrained pool a plain alternative or accept
the gap.

Use it so: bury the start piece deep enough to pass, constrain the outer pieces (halls, stairs, rooms near the
top), and leave deep inner pieces (a maze core) unconstrained so the layout does not thin out. Never use the field in a 26.3 pack: 26.3 has no such check, so it gives no protection there.

## 9. A level prop on a slope: light disc, `fossil` + `gravity`, clear disc

A `fossil` feature places a base template plus an overlay template, each with its own processor list, and can place
entities. Its own placement sinks it, so a `gravity` processor snaps each column to a heightmap. On a slope that
breaks the prop apart, because each column drops on its own. The fix is a `sequence`:

1. a `disk` of `light[level=0]` laid flat in the air,
2. the `fossil` with `gravity` on `WORLD_SURFACE`, which sees the disc as the ground and lands level,
3. a second `disk` that turns the light blocks back to air.

<!-- file: data/example/worldgen/feature/well/light_disc.json -->
```json
{"type": "minecraft:disk", "half_height": 0, "radius": 4,
 "state_provider": {"id": "minecraft:light", "properties": {"level": "0", "waterlogged": "false"}},
 "target": {"type": "minecraft:matching_block_tag", "tag": "minecraft:air"}}
```

<!-- file: data/example/worldgen/feature/well/fossil.json -->
```json
{"type": "minecraft:fossil",
 "fossil_structures": ["example:well/base"],
 "overlay_structures": ["example:well/overlay"],
 "fossil_processors": "example:well_drop",
 "overlay_processors": "minecraft:empty",
 "max_empty_corners_allowed": 4}
```

<!-- file: data/example/worldgen/processor_list/well_drop.json -->
```json
{"processors": [{"processor_type": "minecraft:gravity", "heightmap": "WORLD_SURFACE", "offset": 0}]}
```

<!-- file: data/example/worldgen/feature/well/clear_disc.json -->
```json
{"type": "minecraft:disk", "half_height": 1, "radius": 4,
 "state_provider": {"id": "minecraft:air"},
 "target": {"type": "minecraft:matching_blocks", "blocks": "minecraft:light"}}
```

<!-- file: data/example/worldgen/feature/well.json -->
```json
{"type": "minecraft:sequence", "features": [
  {"feature": "example:well/light_disc", "placement": [{"type": "minecraft:offset", "x": 0, "y": 1, "z": 0}]},
  {"feature": "example:well/fossil", "placement": []},
  {"feature": "example:well/clear_disc", "placement": [{"type": "minecraft:offset", "x": 0, "y": 1, "z": 0}]}]}
```

- `fossil_structures` and `overlay_structures` must have the same length: entry n of each is placed together.
- Use `template` (a 26.3 feature) instead when the prop needs a jigsaw or must be found by `/locate`.
- Check that every id the sequence names exists.

## 10. Exactly one special room

To get exactly one portal room, throne room or vault per structure without raising its weight:

- Split the pools into a **main path** and **side paths**. Each main-path complex has exactly one jigsaw that can
  reach the special room's pool; side paths cannot reach it at all.
- Give the jigsaw that must win a higher `selection_priority`, and point it at a pool with a single entry.
- Give **every pool a `fallback`** (an end cap). Without one, a branch cut off by the size or step limit just stops,
  and the special room can be lost.
- Set `final_state` on every jigsaw explicitly (the default leaves odd blocks at joins).

<!-- file: data/example/worldgen/template_pool/keep/start.json -->
```json
{"fallback": "example:keep/end_cap",
 "elements": [{"weight": 1, "element": {"element_type": "minecraft:single_pool_element",
   "location": "example:keep/hall", "processors": "minecraft:empty", "projection": "rigid"}}]}
```

<!-- file: data/example/worldgen/template_pool/keep/end_cap.json -->
```json
{"fallback": "minecraft:empty",
 "elements": [{"weight": 1, "element": {"element_type": "minecraft:single_pool_element",
   "location": "example:keep/wall_cap", "processors": "minecraft:empty", "projection": "rigid"}}]}
```

<!-- file: data/example/worldgen/template_pool/keep/walls_oak.json -->
```json
{"fallback": "example:keep/end_cap",
 "elements": [{"weight": 1, "element": {"element_type": "minecraft:single_pool_element",
   "location": "example:keep/walls_oak", "processors": "minecraft:empty", "projection": "rigid"}}]}
```

<!-- file: data/example/worldgen/template_pool/keep/walls_birch.json -->
```json
{"fallback": "example:keep/end_cap",
 "elements": [{"weight": 1, "element": {"element_type": "minecraft:single_pool_element",
   "location": "example:keep/walls_birch", "processors": "minecraft:empty", "projection": "rigid"}}]}
```

The jigsaw blocks themselves (`selection_priority`, `placement_priority`, `joint`, `final_state`) live in the
templates; the jigsaw-builder's kit writes them.

## 11. Boulders from `geode`, ground repaints from `disk`

A geode is a noise-warped sphere in layers. With every layer the same block and no crack, it is a boulder. A geode
allowed to replace only lava is an eraser (lava to water once per chunk). A `disk` repaints the ground in place of a
surface rule, so it works on top of terrain packs and in vanilla biomes; it is also cheaper than a geode.

<!-- file: data/example/worldgen/feature/boulder_tuff.json -->
```json
{"type": "minecraft:geode",
 "blocks": {
  "filling_provider": {"id": "minecraft:tuff"},
  "inner_layer_provider": {"id": "minecraft:tuff"},
  "alternate_inner_layer_provider": {"id": "minecraft:tuff"},
  "middle_layer_provider": {"id": "minecraft:tuff"},
  "outer_layer_provider": {"id": "minecraft:tuff"},
  "inner_placements": [{"id": "minecraft:tuff"}],
  "cannot_replace": "#minecraft:features_cannot_replace",
  "invalid_blocks": "#minecraft:geode_invalid_blocks"},
 "layers": {"filling": 0.7, "inner_layer": 1.2, "middle_layer": 2.2, "outer_layer": 3.2},
 "crack": {"generate_crack_chance": 0.0, "base_crack_size": 0.0, "crack_point_offset": 0},
 "distribution_points": {"type": "minecraft:uniform", "min_inclusive": 3, "max_inclusive": 4},
 "outer_wall_distance": {"type": "minecraft:uniform", "min_inclusive": 2, "max_inclusive": 4},
 "point_offset": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2},
 "min_gen_offset": -16, "max_gen_offset": 16, "noise_multiplier": 0.05, "invalid_blocks_threshold": 300,
 "use_alternate_layer0_chance": 0.0, "use_potential_placements_chance": 0.0,
 "placements_require_layer0_alternate": true}
```

<!-- file: data/example/worldgen/feature/ground_ash.json -->
```json
{"type": "minecraft:disk", "half_height": 1,
 "radius": {"type": "minecraft:uniform", "min_inclusive": 3, "max_inclusive": 6},
 "state_provider": {"id": "minecraft:coarse_dirt"},
 "target": {"type": "minecraft:matching_blocks", "blocks": ["minecraft:grass_block", "minecraft:dirt"]}}
```

- Placed for a boulder: `heightmap`, then an `offset` of about -2 in y so it sits half buried.
- The SKILL.md rule stands: rocks, geodes and disks are never in step 9 (vegetal decoration) or later, and keep
  them away from builds (they cut walls).

## 12. Faction bone-meal flora

The block tag `#minecraft:supports_vegetation` and its siblings decide what vanilla features accept as ground; add a
pack's ground blocks to them. The **feature** tag `#minecraft:can_spawn_from_bone_meal` decides which of a biome's
flower features bone meal on grass can grow. Add the faction's flower feature to it, and list that feature in the
pack's own biome (a placed feature with `count` 0 is enough), so bone meal there grows that faction's flowers.

<!-- file: data/minecraft/tags/worldgen/feature/can_spawn_from_bone_meal.json -->
```json
{"replace": false, "values": ["example:faction_flowers"]}
```

<!-- file: data/example/worldgen/feature/faction_flowers.json -->
```json
{"type": "minecraft:simple_block",
 "to_place": {"type": "minecraft:weighted", "entries": [
   {"weight": 3, "data": {"id": "minecraft:cornflower"}},
   {"weight": 1, "data": {"id": "minecraft:lily_of_the_valley"}}]}}
```

<!-- file: data/example/worldgen/placed_feature/faction_flowers.json -->
```json
{"feature": "example:faction_flowers",
 "placement": [
  {"type": "minecraft:count", "count": 0},
  {"type": "minecraft:in_square"},
  {"type": "minecraft:heightmap", "heightmap": "MOTION_BLOCKING"},
  {"type": "minecraft:biome"}]}
```

Vanilla's own flower features are the same shape: a `simple_block` whose `to_place` is a (named) provider; the
spread comes from the placed feature (`count` + `offset` + an air filter), as in `placed_feature/flower_plains.json`.

- Only in a biome the pack owns: a vanilla biome cannot gain the feature without an override (see SKILL.md).
- Tags merge (`"replace": false`), so this does not fight other packs.

---

## 13. Crevasses: open gorges with ore in the walls (26.4 only)

26.4 adds the feature type `minecraft:crevasse`. Vanilla uses it once, `ice_crevasse` in the `ice_caves` biome (step
7): a water channel under a lid of brittle ice. A pack can point it at any rock and cut its own gorges.
Everything below was **measured on a 26.4 server**; the JSON
loads with no errors.

**What the fields really do** (measured, not what the names suggest):

| field | what happens |
|---|---|
| `carvable_blocks` | a block predicate; only these blocks are cut. Vanilla's tag is ice-cave rock only, so give your own tag (rock, band blocks, gravel, sand, snow, ice, soil). |
| `surface_block` | put back as a **lid at the old surface** (vanilla's brittle ice over the water). Any solid block seals the gorge shut. Use `air` for an open gorge. |
| `fill_block`, `fill_depth` | the fill rose to about 4 blocks below the old surface whatever `fill_depth` said. A gravel fill leaves a shallow trough; `air` leaves the whole cut open. |
| `carve_depth` | 10-18 gave open gorges about 9-18 deep. |
| `max_length` | must be **4..16** (24 refused: "Value must be within range [4;16]"). |
| `max_width`, `min_footprint`, `tapering`, `turn_factor`, `twistiness` | vanilla's values (5 wide used, 10, 0.6, 0.05, 4.0) give a winding gorge up to about 60 columns. |
| `column_surface_search_range`, `cursor_surface_search_range` | the cut wanders up to about 8 blocks from the origin looking for the surface, and runs up to 16 along: **the gorge is not at the origin.** |

**The recipe: ore first, rift second, in one `sequence`.** Lay the ore veins through the rock around the origin, then
let the crevasse cut through that ground: its walls show the ore, and veins that stay buried make the area rich too.

<!-- file: data/example/worldgen/feature/ore_rift.json (the iron line repeats per ore; counts are tries per rift) -->
```json
{"type": "minecraft:sequence", "features": [
  {"feature": "minecraft:ore_iron", "placement": [
    {"type": "minecraft:count", "count": 24},
    {"type": "minecraft:offset",
     "x": {"type": "minecraft:uniform", "min_inclusive": -8, "max_inclusive": 8},
     "y": {"type": "minecraft:uniform", "min_inclusive": -14, "max_inclusive": 0},
     "z": {"type": "minecraft:uniform", "min_inclusive": -8, "max_inclusive": 8}}]},
  {"feature": {"type": "minecraft:crevasse",
     "acceptable_barrier": {"type": "minecraft:matching_block_tag", "tag": "minecraft:blocks_fluid_flow"},
     "carvable_blocks": {"type": "minecraft:matching_block_tag", "tag": "example:rift_rock"},
     "carve_depth": {"type": "minecraft:uniform", "min_inclusive": 10, "max_inclusive": 18},
     "column_surface_search_range": 8, "cursor_surface_search_range": 8,
     "fill_block": {"id": "minecraft:air"},
     "fill_depth": {"type": "minecraft:uniform", "min_inclusive": 1, "max_inclusive": 2},
     "max_length": 16, "max_width": 5, "min_footprint": 10,
     "surface_block": {"id": "minecraft:air"},
     "tapering": 0.6, "turn_factor": 0.05, "twistiness": 4.0},
   "placement": []}]}
```

<!-- file: data/example/worldgen/placed_feature/ore_rift.json -->
```json
{"feature": "example:ore_rift", "placement": [
  {"type": "minecraft:rarity_filter", "chance": 20},
  {"type": "minecraft:in_square"},
  {"type": "minecraft:heightmap", "heightmap": "MOTION_BLOCKING_NO_LEAVES"},
  {"type": "minecraft:offset", "x": 0, "y": -1, "z": 0},
  {"type": "minecraft:block_predicate_filter",
   "predicate": {"type": "minecraft:matching_block_tag", "tag": "example:rift_rock"}},
  {"type": "minecraft:biome"}]}
```

Wire it at the end of `features[7]` (where vanilla's crevasse sits) in the biomes that should have gorges only,
for example jagged_peaks, frozen_peaks, stony_peaks and snowy_slopes. Result on one 257-chunk mountain patch:
7 gorges 9-18 deep, 615 ore blocks within 2 of their air against 85 before, every ore kind including diamond.

**Traps met on the way (each cost a build):**

1. **Aiming veins at a gorge already cut fails.** The gorge lies up to 16 blocks from the origin, so `count` +
   `offset` + a "next to air" filter, or a scan down to the gorge floor, placed nothing. Ore first, gorge second.
2. **`sequence` stops at the first step that places nothing** (recipe 3). With ore steps before the gorge, a step
   that finds no rock ends it: no gorge, buried ore only. Keep each ore step's tries high (it places if any vein
   lands), or use `overlay` if every step must run.
3. **Placement `offset` reaches 16 at most** ("Value provider too low: -16") and a feature may only touch its own and
   the next chunks: an ore spread of 12 logged "Detected unsafe terrain read ... distance: 2". Keep the spread at 8.
4. **Renamed shapes:** `random_offset` is gone (since 26.3, recipe 2): use `minecraft:offset` with `x`, `y`, `z`.
   A `random_selector` entry, and its `default`, must be a placed feature: an inline
   `{"feature": "<configured id>", "placement": []}` works, a bare configured id gives "Unbound values".
5. **Vanilla ice crevasses are rare under custom terrain.** Under one pack's mountains, 136 ice-cave chunks held two
   or three small ones: do not plan on vanilla's crevasses being there; place your own.

**Measuring a gorge:** compare two probe runs of the same patch (with and without the feature) by the **ground
surface** only (rock, soil, sand, gravel, snow and ice blocks, ore). Trees and cave decoration differ between builds
when the feature order changes and read as false gorges.
