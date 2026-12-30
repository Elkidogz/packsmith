# Procedural jigsaw patterns: the kit, and what the reviews found

The worked example is `examples/nether_castle/` (its DESIGN.md section 10 holds the review conditions T1-T22). Everything marked "measured" was run on 26.3.

## The shape: a shell, slots in it, and pools of rooms

- **Blueprints.** Each (plan type, seed) is one shell model, cut into 32-tiles by the capture generator's `tile_tree_any_y`, each
  blueprint under its own name prefix. ONE start pool holds every blueprint's root tile, weighted (the bastion's
  method). The castle has 8 (4 plan types x 2 seeds).
- **Slots.** A slot is a kind (contract.py: size, openings, round or square) placed in a parent at an origin with a
  front. The parent's jigsaw is the floor cell under the child's anchor, `up_<front>`, final_state the floor block;
  the child's connector is at its anchor, `down_north`; the joint is `aligned`. So a room turns with its TILE
  (spike, 8 of 8), not with the world (4 of 8 held in world terms).
- **The shell writes every slot volume as AIR.** A refused or empty room then leaves an empty, sealed room, never a
  hole into the lava.
- **Every room lies inside ONE tile.** The game refuses a room that sticks out of its tile (8 of 8 measured), but
  checks nothing finer (see X1 below).
- **Variety without functions.** Room pools per slot kind; add-on pools inside rooms with a 50-70% empty element;
  a `random_group` pool alias (`mobs/guard`, `mobs/elite`, `mobs/patrol`) binds one mob theme for the whole copy
  (spike: 4 of 4 slots matched in 8 of 8 copies); wear rule processors on the shell. The alias-named pools hold only
  an empty element, so an alias that fails to bind shows up as a missing mob in the read-back, not as a silent
  default theme.
- **Settled templates.** Anything with block updates (redstone, fluids, connection states) is written in the state
  the game would reach, because jigsaw placement in natural generation runs no updates.
- **Weights.** Split across a type's variants and print each type's share; 150 is the codec's maximum.
- **Depth.** `size` = the deepest pool chain + 1 (tile -> room -> add-on -> mob), at most 20.

As built for the castle (T20): 405 templates (tiles 128, puzzles 60, maze halves 24, each tower kind 24, mobs 12),
a 3,574,562-byte zip, 20 slot kinds, 160k-263k written cells and 23-80 slots per blueprint, `size` 6.

## The library (`scripts/proc/`)

| module | what it gives |
|---|---|
| `vox.py` | a voxel `Model` and the castle vocabulary. Primitives: rect, octagon, string course, crenels, spire, spiral, talus, slits, parapet, lancet; plus disks, round roofs from r(y), gables, machicolation, bartizans, buttresses, portcullis, murder holes, repeat-split, weathering. Connectable blocks go in base state. A write outside the model raises. |
| `connect.py` | the connection states the game would compute after an update (T6): fences, bars, wall heights and posts, stair shapes and wire sides. `apply`, `unjoined`, `context` (a room padded with its cavity's walls). Power is never touched. |
| `maze.py` | mazes on a 2-cell pitch with fixed border openings; `carve_labyrinth` uses the vendored `labyrinth.tile_maze` (it fits fixed openings: a spanning tree over every cell); `walk_check` is the model-level BFS; `build` refuses an unsolvable variant. |
| `puzzles.py` | four settled puzzle families for a 21 x 7 x 17 slot (60 variants) with an offline `settle`, `evaluate` and `check`; see below. |
| `puzzle_bench.py` | the in-game proof of every puzzle variant (T7). |
| `kit.py` | blueprints + slots + variants + mob themes -> pack folder, fixed-byte zip and `kit.json`; every check refuses the build (T1-T16, below). |
| `render.py` | plan and isometric previews with a per-pixel depth test. |

The capture generator and the kit share containment and skin (`jigsaw_capture.seal_model()`), the roof guard, the
structure and structure-set writers, pools, mcmeta and the fixed-byte zip.

## What the kit refuses

| check | rule |
|---|---|
| T1 | `size` is the deepest chain + 1 and at most 20; a size from the tiles alone, or one less, is refused |
| T2 | every room, add-on, cap and mob variant writes only inside its cavity, for every placement |
| T3 | slot boxes pairwise disjoint in each tile and each room; every slot inside one tile |
| T5 | wear is a closed rule list on shell tiles only, ordered seal, rim, wear, block_ignore; every output a full solid block no later feature replaces; rooms get `minecraft:empty` |
| T6 | after the connect pass over each shell and each room in its cavity, no cell is left unjoined; no shell fence, wall, pane or bar beside a slot cavity |
| T8 | every fluid held below and on 4 sides across room and shell, never within 2 cells of an opening |
| T10 | the nether_complexes exclusion zone sized for the reach: 14 chunks for 95 blocks (12 for 63); castles 1.81x rarer (16.3% of candidate chunks clear against 29.5%) |
| T11 | blackstone and basalt only with a face on guaranteed air; no lava-spring rock; no vine or fungus root facing air |
| T13 | the shell is air over every round cavity; add-ons off the doorway lanes |
| T14 | the 1-cell margin stays OMIT, the model stays 4 x 4 tiles, the rim marker becomes lava where the world is lava and the containment block elsewhere; written cells printed per blueprint |
| T15 | `spawn_overrides` monster/piece is `[]` |
| place | nothing that stands or hangs (wire, plate, torch, lever, lantern, door, ...) sits on a jigsaw cell |
| also | the roof (y 122); jigsaws never on air, a fluid, a block entity or a turning block; every loot table and trial config a block entity or a table names resolves, nested ones included |

## Pitfalls the design reviews found (each is now a check, a test and a mutant)

- **X1 - the game checks a child against its parent's BOX, not its cavity.** An oversized room overwrote 200 of
  240 shell wall cells in 6 of 6 copies. The cavity check is the kit's (T2).
- **X2 - overlapping sibling slots drop a room** (1 of 2, in 6 of 6 copies), and **the capture generator's size formula dropped the
  children of the deepest rooms** (0 of 6 placed). Disjoint boxes (T3), size from the deepest chain (T1), and the
  read-back counts every required piece from the structure start's piece list, never from marker blocks (T4).
- **X3 - jigsaw placement never recomputes connection states.** Bars and fences stayed unjoined in 6 of 6 copies.
  Bake them (connect.py, T6).
- **X4 - `/place` runs block updates that natural generation never runs.** It settled redstone and ran lava that a
  natural copy kept as written. Settle templates in the game and test natural placement plus forced updates (T7).
- **X5 - lava in a room is not contained by anything but the room.** It leaked from 1 cell to 10. Containment
  across room and shell, 2 cells clear of a doorway (T8).
- **X7 (from the jar) - later features eat the palette.** spring_lava accepts plain deepslate (and stone, tuff,
  calcite...); weeping vines root under nether wart blocks; ancient debris replaces #base_stone_nether unless the
  cell faces air (T11).
- **A2 - a wear rule that outputs air** breaches the lava seal and the maze walls and erases puzzle hints. Solid
  outputs only, shell only (T5).
- **A4 - an exclusion zone sized for a 3 x 3 castle** lets a fortress build through a 4 x 4 one (T10).
- **A8 / X10 - containment growth at the model's edge** pushes the model to 5 x 5 tiles and draws a brick outline
  in the lava sea. A 1-cell margin and a rim cell that follows the world (T14).
- **A10 / X6 - Nether monster spawners run at light 15 against the Nether's limit of 7, and natural spawns are not
  light-gated,** so they dilute the copy's mob theme and trip pressure plates. `custom_spawn_rules` and
  `spawn_overrides` monster/piece `[]` (T15). Measured since: block_light 0-15 is the default and is omitted on save,
  so a saved spawner with `custom_spawn_rules: {}` is right, not dropped.
- **X9 - magma cubes suffocate in 1-wide corridors,** and a maze BFS that ignores per-copy add-ons can be cut. No mob
  slot in a maze; BFS with every add-on footprint solid; chests only in dead ends left after braiding (T17).
- **X11 / A13 - "the room keeps its facing" is true relative to the tile only.** Save the orientation probe (T19).

## Found while building an earlier version (each fixed, unless it says open)

- **Trial spawners and vaults change state by themselves** after placement (`trial_spawner_state`, `vault_state`;
  also `age`, and unwaxed copper oxidises). The first read-back counted 30-54 required pieces missing per copy from
  this alone; the read-back now treats those values as volatile.
- **A monster spawner's block entity id is `minecraft:mob_spawner`,** not `minecraft:spawner` (the block id).
- **A wire on the room connector cell** pops when the jigsaw is replaced; the plate-path routes now run through the
  anchor so a block stands there, and the kit refuses anything standing or hanging on a jigsaw cell.
- **A shell fence beside a slot cavity** joins whatever room lands in that copy and stays unjoined in the next (19
  hits on the wing slots). The wing windows now stand their grille one cell outside; the kit refuses the pattern.
- **Mob slot cells are solid for joins:** bars beside a mob slot get the side true (the pedestal is always there).
- **`/place` copies differ where natural copies do not.** `/place` runs every block's updates while a piece is still
  half placed: a lit torch beside an unpowered wire left a puzzle door open, wires read power 0, one shell fence
  joined the netherrack. `/place` also keeps the terrain's lava springs above the castle, which natural
  generation's beard_box carves away. `preview.py` repairs the redstone after placing; the read-back excuses world
  fluid that fell in only when every source is unwritten and above every filled cell, and never when it merges with
  the castle's own lake. Judge by the natural and settle runs.
- **MCJIG `simulate` is advisory for nested slots:** it counts an add-on inside a room against the tile's box and
  reported 10,004 and 7,068 "no space" rejections for pieces the game placed. `graph` is exact.
- **Natural generation, puzzle facts (measured, puzzle bench M):** `place template ... strict` runs no updates
  (natural generation's behaviour) and the default placement runs them; an RCON `setblock` of a powered lever does
  not reach the torch behind its block (re-placing that block does); an armor stand presses and releases a stone
  plate; the traps' fire ages only within `fire_spread_radius_around_player` of a player (age 0 after 600 ticks
  with none).
- **A 4 x 4 castle reaches across biome borders,** so a later structure in a neighbouring chunk can still reach
  it: at step `strongholds` a `minecraft:nether_fossil` wrote 11 bone blocks into a castle's air. Generate a Nether
  castle at `fluid_springs` (after underground_decoration, before vegetal_decoration) so it writes over them.
- **An emptied pool needs one `empty_pool_element`,** never `elements: []` (the game logs "Empty or non-existent
  pool" per jigsaw).
- **Read the zip into memory** in a read-back: on Windows the server keeps its file handle (WinError 32).
- **A read-back may excuse world fluid only in cells the template leaves enterable** (air, plants, torches...):
  lava or gravel cannot push a written block out, so fluid in a cell that should be solid is a missing block, never
  an intrusion. Judge each cluster of filled cells by its own feeders: two falls that meet in the
  lava below are one body but two falls .

## Puzzles (scripts/proc/puzzles.py, puzzle_bench.py; the puzzle-builder agent)

- Four families, every variant written SETTLED: lever lock 20 (6 levers, 3 correct, a torch AND with wrong-lever
  inhibit, an iron door; gilded plaques hint), hidden lever 12 (one real lever under one of 4 banners), lava
  parkour 16 (a pillar route over contained lava; no route without the pillars), plate path 12 (a plate field over
  a hidden wire network that fires wall dispensers of fire charges; the safe path is worn bricks). Each type totals
  weight 240.
- Every type gates the exit, the only way on (T18). No mob slot in the plate path (T15).
- `settle()` mirrors vanilla's rules for the parts used (wire, wall torch, lever, stone plate, iron door,
  dispenser); `check(v)` refuses an unsettled variant. The bench then proves it: settle with updates and compare,
  place strict and force updates, solve with the correct set and each one-input neighbour, two copies across a
  seam, and the negatives (a raw template placed naturally, a leaky kerb, a wired safe plate) caught. As built:
  0 failed checks in 146 s.
- The zip's puzzle templates equal the bench's variants, jigsaws aside.

## The read-back for a kit build (`capture_readback.py --proc`)

Runs: `read` (a world you give), `nether-place` (N copies by `/place` in the Nether), `natural` (+ `settle`: one
castle per allowed biome, then a neighbour update on every redstone and fluid cell), `immersed` (a lava sea),
`ab` (the same seed with every non-tile pool emptied). Per copy it prints pieces, cells matched modulo wear and the
weathered share, required pieces, missing, overwrites, block entities, key chests, bad connection sides, open fluid
sides, world intrusion and themes, then a verdict; and the variety (blueprints, themes, distinct pieces per kind).

## Tools

- The static check, the jigsaw graph (exact), `simulate` (advisory here) and `load_test.py`: as in
  jigsaw_patterns.md.
- `examples/nether_castle/build.py OUT [--only plan_seed ...]`: the castle through the kit (refuses an OUT inside a
  pack folder); `preview.py --zip ... --dest NEW_WORLD`: a preview world, refuses an existing destination.
