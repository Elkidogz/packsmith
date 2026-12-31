# Jigsaw structure patterns

How to cut a big generated or captured build into a jigsaw structure the game places whole, and what went wrong on the way.
`scripts/jigsaw_new.py` writes a runnable generator on this pattern.

## From a voxel model to a structure

**Model.** One numpy `uint8` grid `B[x,y,z]` of palette indices. Index 0 is OMIT (not written), index 1 is air. It is cut into
32-wide tiles; empty tiles are dropped.

**Chaining.**
- A BFS from the centre tile. Joins sit on seam cells that are solid on both sides; the middle one is used.
- The parent's connector: `pool=t_X_Y`, `target=e_X_Y`. The child's single receiving jigsaw: `name=e_X_Y`,
  `pool=minecraft:empty`. All joints are `aligned`, and `final_state` is the model's block.
- Because each tile has exactly ONE receiving jigsaw, only the identity rotation fits it, so the whole build keeps its shape.
- Vertical joins (basements, mazes) use `down_north` / `up_north`.

**Writer.** `scripts/vendor/structure_writer.py` writes gzipped NBT with `mtime=0`. Palette keys are `{Name, Properties}` up to
26.2 and `{id, properties}` from 26.3.

**Read-back.** After writing, re-read every template from the zip and check the size, that blocks are in bounds, and that
every container has a LootTable.

**Pools.** One pool per tile: `"fallback":"minecraft:empty"`, `"projection":"rigid"`. A pool with no pieces uses an
`empty_pool_element`, never `elements: []` (which logs "Empty or non-existent pool").

**Structure.**
```
"type":"minecraft:jigsaw","biomes":"#ns:tag" or ["ns:id",…],"step":"strongholds","terrain_adaptation":"beard_thin","start_pool":…,
"size":depth+1,"max_distance_from_center":{"horizontal":116,"vertical":256},
"start_height":{"type":"minecraft:constant","value":{"absolute":-(G-1)}},
"project_start_to_heightmap":"WORLD_SURFACE_WG","use_expansion_hack":false,
"liquid_settings":"ignore_waterlogging","spawn_overrides":{"monster":{"bounding_box":"piece","spawns":[…]}}
```

**Structure set.** `random_spread` with spacing, separation and a salt of its own, plus
`exclusion_zone {"other_set":"minecraft:villages","chunk_count":12}`.

**A village.** A wide `terrain_matching` street piece as the start (`start_jigsaw_name`), rigid houses with one receiving
jigsaw each, support piers as `feature_pool_element`s using `block_column` downwards, and villagers from a vanilla villager pool.

**A fortress on broken ground.** `terrain_adaptation: "none"`, self-cut terrain, block_column piers,
`dimension_padding {"top":1}`. Processor chain: `jigsaw_replacement`, `rule`, `block_ignore structure_void`, `protected_blocks`.

**Merging parts into one zip.** One pack.mcmeta, tag files are unioned, and any other file written twice must be byte-identical.

## Gates

1. **In the generator:** stairs climbable, no sealed rooms (flood-fill the air), every place walkable from outside, pinned counts.
2. **The jigsaw graph:** no missing pool, dead connector, piece without a template or unreachable pool.
3. **Placement:** a headless server on a deep flat world runs `forceload`, `place structure`, `save-all flush`; read the
   regions back and score every cell against the model.
4. **A natural world:** `locate structure`, then score each piece.
5. **The load test:** `scripts/load_test.py`.

## Pitfalls

- **Light.** Plain ice melts at block light 11 and up. Soul lanterns (10) are safe; sea lanterns (15) and end rods (14) need no
  plain ice within 4 and 3 blocks. 26.4 icicles fall at light above 4.
- **Foundation depth G at most 4,** or a superflat `/place` (y=-60) drops below -64 and every child is refused.
- **Distance budget.** It is measured from the start box CENTRE: 128 with no terrain adaptation, 116 with one (use 116 for
  `bury` too). Over budget, the pack fails to load. The optional MCJIG tool measures from the piece corner, so it rejects +x/+z
  edge tiles that the game places: trust the read-back.
- **Terrain adaptation on a fortress.** beard_box dug a 20-block pit; encapsulate sealed it in stone; bury left one side
  floating. `none` plus self-cut terrain and piers worked.
- **`step: strongholds`** stops vanilla villages and portals building over the structure.
- **26.3+ shapes.** An `exploration_map` destination is `#tag` (26.2 took it bare). Loot uses `modifier`/`type`, and maps
  use `filled_map`.

## Captured builds (capture_build.py, jigsaw_new --from-capture, capture_readback.py)

- **26-connectivity.** A 6-connected cluster drops blocks joined only at an edge or corner (one castle lost 323 blocks: spire
  tips, a floor, bulbs). Clusters left out within 8 blocks are listed for the user.
- **Air is part of the build.** With OMIT inside, the rooms fill with terrain and a non-air read-back still passes. Enclosed or
  roofed air is AIR; in the Nether add an air pocket over the whole capture box above the ground pad.
- **Stamp the capture's DataVersion,** so the game upgrades old block data. Stamped with the newer version, 31 decorated pots
  lost their sherds with only a WARN in the log.
- **Joins at any y**, never on air, fluid, a block entity or structure_void; and, as a precaution (unmeasured), never on a
  block whose state turns.
- **Fluids** need a containment block on every open face below or beside them, or they pour out where terrain is open.
- **The lava sea pours into an air pocket.** `liquid_settings` does not help (water in the template's own blocks only). The
  measured fix: a structure_void skin round the air plus a processor list (rule: void where the world is lava or water becomes a
  solid block; then block_ignore structure_void).
- **Fortresses build through structures.** A Nether structure set needs `exclusion_zone` {nether_complexes, 12}.
- **Basalt deltas build through structures**, and soul sand valleys put fossils in them: keep a Nether build to nether_wastes,
  crimson_forest and warped_forest, and score one copy per biome; the spawn-nearest copy alone hides it.
- **Ancient-city terrain (beard_box)** clears a cavern round a Nether structure by itself, so no explicit air pocket is needed.
- **Nether roof:** model y 0 lands at START_Y - 1, so the top written cell is START_Y - 2 + height; keep it at or under 122.
- **Nether features land in the pocket** with `step: strongholds`: nether wart, weeping vines, glowstone and lava. Mushrooms
  may grow in a build's own air; any other block there fails the natural read-back.

## Tools

- `scripts/jigsaw_new.py`, `capture_build.py`, `capture_readback.py`, `load_test.py`, `marker_reach.py`.
- **MCJIG** (`scripts/get_tools.py` gets it): `python -m mcjig graph <zip> [--json]` finds missing pools, dead connectors and
  unreachable pools; `simulate <zip> --seeds 8` tries layouts. `dp_test.py` runs both when it is there.
- **MCDDD** (`scripts/get_tools.py` gets it): `python -m mcddd check <pack> --mc <ver>`, the static checker.
- **MCVIEW**: https://elkonia.com/mcview/ shows a dropped zip or `.nbt` in 3D, in the browser.
