# Build techniques worth reusing

Techniques that were measured in finished builds, collected so the next build does not have to find them again.
Builders read this before designing a structure.

Each entry says what the technique is, where it is proven, and how to use it. Add an entry when the user points at a
technique or a measurement settles one. Never add an entry from a guess.

---

## Lighting

### Cove light: a hidden source in the wall, light through a cornice slot
- **What it does:** the top of the wall glows and only a little light comes into the room.
- **How it is built:** in a 13-high hall the light sits INSIDE the wall at y 9, a waxed copper bulb with lit=true.
  - Directly in front of it, toward the room, is a full block in the wall face.
  - Above it is an upside-down stair (`half=top`), facing away from the room, in the wall face's cornice row.
  - The stair's open lower half faces the room. Light leaves only through that slot under the cornice, so the top of
    the wall glows softly and the source can't be seen.
  - In a 10-high hall the same bulbs sit at y 6 under a top-stair cornice.
- **Use it for:** hall and room lighting where the user wants mood, or "only so much light". Pair it with the copper
  states below to set how bright each pool is.
- **Check:** the light reaching the floor comes through the stair. Measure it with the server's light engine in a
  read-back; a block-distance estimate can't model the slot.

### Copper lights in mixed oxidation states, chosen by a processor
- **Vanilla model:** processor list `minecraft:trial_chambers_copper_bulb_degradation` in the 26.3 jar. Trial
  chambers use it to age their bulbs.
- **Light levels:** copper bulb (lit=true) gives 15 plain, 12 exposed, 8 weathered, 4 oxidized. Copper lanterns come
  in the same four states.
  - Use the `waxed_` variants so the state holds after placement.
  - Unwaxed copper keeps oxidizing in the world, so lights dim over time. That is a choice to make on purpose, not by
    accident.
- **Ids (26.3):** `copper_bulb`, `exposed_`, `weathered_`, `oxidized_` and `waxed_*`; `copper_lantern` and its
  variants; `copper_torch`. Read the ids from the game's own `reports/blocks.json`.
- **How it is used:** template light cells hold one placeholder light, and a rule processor swaps it for a random
  state. Weight toward weathered or oxidized when the build should be dark.

---

## Decoration

### Accent layers
- Accent materials (26.3 cinnabar, sulfur, quartz and resin families) go in as thin horizontal bands or strata courses
  in walls, inlaid bands in floors and ceilings - never as the bulk of a surface and never as scattered single cells.
  A budget of 3% of a floor's blocks is plenty.

## Nether placement (measured)
- **No ground height:** the Nether has no usable surface heightmap. Heightmap projection reads down from the top of
  the noise column and returns the bedrock ceiling. Every Nether structure in this plugin, and vanilla's, uses a fixed
  start height: bastion_remnant is absolute 33 with no terrain adaptation, and the fortress is hard-coded.
- **Terrain adaptation (26.3 bytecode):** each structure gets ONE adaptation.
  - `bury` fills at most 6 to the side and 12 up from each piece's base.
  - `encapsulate` adds solid up to 12 around each box, including over the top, so it buries an entrance.
  - `beard_box` carves above each piece's minY+1, which below the lava sea (y 31) becomes a lava moat.
- **`/place` skips terrain adaptation.** Any preview built with `/place structure` misrepresents natural placement.
  Judge placement only from naturally generated copies.
- **Pillars to the ground without a heightmap:** an UP jigsaw leads to a feature element using `block_column`.

## Basalt deltas protection (measured from the 26.3 jar)
- **Basalt columns** (`stepped_column_cluster`) cannot stand on `#minecraft:cannot_place_basalt_pillar_on`: lava,
  bedrock, magma_block, soul_sand, nether_bricks, nether_brick_fence, nether_brick_stairs, nether_wart, chest,
  spawner. They replace air, and lava at or below sea level.
- **Deltas** (`DeltaFeature.CANNOT_REPLACE`): bedrock, nether_bricks, nether_brick_fence, nether_brick_stairs,
  nether_wart, chest, spawner. Magma and soul sand do NOT stop deltas.
  - A 1x1 air pocket walled on 4 sides with a floor and air above counts as "clear" and gets lava or magma.
- **Chunk borders:** features bleed across chunk borders, so changing the generation step does not help. Only
  materials protect.
- Decide per pack: use materials a delta cannot replace, or accept some damage in deltas copies.

## Test hygiene
- **Test server temp folder:** under Git Bash, `TMPDIR` overrides `TMP`/`TEMP`. The kit's `test_server` then falls
  back to the SHARED `%TEMP%\packsmith_datapack_server` and wipes it at boot.
  - Set all three separately (not `TMP=x TEMP="$TMP"` on one line).
  - Before any boot, check that `tempfile.gettempdir()` is your own folder.
- **One world per pack:** never hand the user a new world per build. Swap the zip in the pack's one save.
