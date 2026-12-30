# jigsaw-builder reference: capture and the procedural kit

**Paths.** `${CLAUDE_PLUGIN_ROOT}` below is NOT substituted in this file (only in the agent's own prompt): it means
the folder that holds this `references/` folder. Put that absolute path in every command; never type the
placeholder into a shell.

The jigsaw-builder agent reads the section for its route before it starts.

## Capture first
If the user has already built the structure in a world, capture it block for block rather than imitating it.
1. **Copy the region read-only.** Copy the dimension's `region/` and `entities/` folders (only the `r.X.Z.mca`
   files the build sits in) to a scratch folder outside every git tree and any synced folder. Never read the live world, never while the game or a server has it open, and never
   write into the copy. The script never connects to a server. Ask the user for the corners if the brief has none.
2. **Capture.** Give a box a few blocks bigger than the build on every side:
   `python "${CLAUDE_PLUGIN_ROOT}/scripts/capture_build.py" --world <copy> --box X0 Y0 Z0 X1 Y1 Z1 --out <staging>/capture [--replace OLD=NEW] [--loot-table minecraft:chest=ns:table] [--keep-items]`
   - It keeps the largest 26-connected cluster, refuses a box that clips the build, records the DataVersion
     (and refuses a box of mixed versions), the build's own air, the ground pad and the block entities.
   - Container contents are stripped unless `--keep-items`; a loot table comes only from `--loot-table` (never
     invent one; the loot-builder agent writes the tables).
3. **Show the user, and wait for their yes on what was left out.** Show `front.png` and `top.png`, and from
   `capture.json`: `clusters.near` (every cluster left out within 8 blocks needs their decision: re-run with
   `--keep-cluster ID` or `--exclude-cluster ID`, so it is recorded; the read-back refuses an undecided cluster inside
   the box), `technical_blocks` and `structure_void_cells`, `entities_not_placed` (mobs, frames and stands are listed,
   never placed), `items_stripped`, and `replace`. Say that each copy turns at random (vanilla). Chests stay empty
   with no loot table until the loot tables exist; never invent one.
4. **Generate.** `python "${CLAUDE_PLUGIN_ROOT}/scripts/jigsaw_new.py" --name <name> --ns <ns> --out <staging>/gen --from-capture <staging>/capture [--nether --start-y N] [--contain minecraft:polished_blackstone_bricks]`,
   then `python <staging>/gen/gen_<name>.py`. It writes the build with the capture's DataVersion, air inside and an
   air pocket around it, containment under and beside every fluid, a structure_void skin with a sealing processor
   list (lava and water outside cannot pour in), and joins tiles at any y. With `--nether` it refuses a top block above
   y 122 (model y 0 lands at START_Y - 1) and keeps 12 chunks from fortresses and bastions. A Nether capture defaults
   to the ancient-city terrain setup: `terrain_adaptation: beard_box` (it clears the cavern round the build) and no
   explicit air pocket (`--pocket` writes one), and to the biomes nether_wastes, crimson_forest and warped_forest
   (basalt deltas build basalt through it; soul sand valleys put fossils in it). The read-back scores one castle per
   allowed biome.
5. **Gates** (step 4 of the agent's Steps), then **the read-back**:
   `python "${CLAUDE_PLUGIN_ROOT}/scripts/capture_readback.py" --capture <staging>/capture --gen <staging>/gen`
   It places the structure on throwaway servers (one at a time) and scores every cell, air included, against
   the SOURCE capture; checks the build's own fluids stay put, and that a lava sea round it stays out; compares block
   entities path by path; and for a Nether structure scores one generated naturally (nothing may enter the build's
   own air). Report its PASS/FAIL/SKIPPED lines as they are; never loosen a check.

## Procedural and varied: the kit
Use this when the brief asks for an original structure whose layout, rooms, mazes, puzzles and mobs change from copy
to copy. Variety comes from the game itself (vanilla's methods): a start pool of weighted blueprints, room pools inside
each tile, empty-weighted add-on pools, and a `random_group` alias that binds one mob theme per copy. No functions
and no per-copy state.

**Read the worked example first:** `${CLAUDE_PLUGIN_ROOT}/examples/nether_castle/` - `DESIGN.md` (section 10 is the
review conditions T1-T22 every build is held to), `contract.py`, `castle.py` (shell grammar), `rooms.py`,
`mazes.py`, `assets.py`, `build.py` and `preview.py`.

**The parts, and who owns which number.**
| part | file in the example | gives the kit |
|---|---|---|
| contract | `contract.py` | every number both sides share (T13): namespace, tile 32, grid 4, START_Y, roof, each slot kind's size, openings and round/square, connector names, mob roles and themes, loot tiers. Nothing else repeats them. |
| shell | `castle.py` | `kit.Blueprint(name, model, be, slots=[kit.Placed(kind, origin, front)], weight)`, one per (plan type, seed); 2 seeds x 4 plan types there |
| rooms | `rooms.py` | `{kind: [kit.Variant(name, model, be, weight, slots=[...])]}`; child slots are add-ons and `kit.mob(alias, x, z)` |
| maze | `mazes.py` over `scripts/proc/maze.py` | half-maze variants whose BFS joins every opening the contract gives (T17) |
| puzzles | `scripts/proc/puzzles.py` (the puzzle-builder agent's area) | settled redstone rooms, `settled=True` (T7) |
| assets | `assets.py` | loot tables, trial configs (`scaffold_trial`), 1x2x1 mob pieces per theme and role, `POOL_ALIASES` |

**Frames (contract.py, binding).** A room template's box IS its slot volume; local y 0 is the first air layer above
the shell floor; local north (z 0) is the room's front. The shell's slot jigsaw is the floor cell under the room's
anchor, facing `up_<front>`; the room's connector is at its anchor facing `down_north`; the joint is `aligned`, so a
room turns with its TILE (not with the world; measured 8 of 8 relative to the tile, 4 of 8 in world terms).
Model y 0 lands at START_Y - 1.

### Steps
1. **Stage.** Copy `${CLAUDE_PLUGIN_ROOT}/examples/nether_castle/` into `<staging>/<name>/` and set the `SCRIPTS =`
   line in each copied file to the plugin's absolute `scripts` folder, so the kit, maze and puzzles are imported
   from the plugin and never copied. Change the contract first, and only there.
2. **Shell.** Build every blueprint on a `proc/vox.py` Model (ported ice castle primitives plus the castle
   vocabulary; stairs, walls, fences, bars and panes go in base state, connect computes them). Keep:
   - every slot volume AIR in the shell (a round slot's disk), and nothing else written there (T13);
   - every slot, cap included, inside ONE 32-tile, and slot boxes pairwise disjoint in a tile (T3);
   - the 1-cell margin OMIT and the model 4x4 tiles; the lake's outer rim is the kit's rim marker (T14);
   - no blackstone, basalt or netherrack unless the cell faces guaranteed air, no lava-spring rock, no nether wart
     block over air (T11); the top written cell at or under y 122;
   - no shell fence, wall, pane or bar beside a slot cavity (the room's blocks would join it in one copy and not
     another; the kit refuses it).
3. **Rooms.** Each variant is exactly its slot's size, writes only inside the cavity (T2), keeps every opening and
   the cell inside it air at y 0..1, carries no processor, skin or marker, holds any fluid on its own cells below and
   on 4 sides and 2 cells clear of an opening (T8), and puts a LootTable on every container. Split each type's weight
   across its variants and print each type's share; give add-on pools an empty element (50-70%). Nothing that
   stands or hangs may sit on a jigsaw cell (the kit's `place` check). Mob slots are a PEDESTAL cell with 2 air above;
   none in a maze or a plate-path room (T15).
4. **Mazes and puzzles.** Mazes: `proc/maze.py` (`carve_labyrinth` over the vendored `labyrinth.tile_maze`,
   `walk_check` with every add-on footprint solid, slots only in dead ends left after braiding). Puzzles: use the
   puzzle-builder agent's benched variants (`proc/puzzles.py`); never hand-settle redstone. `puzzles.py` reads the
   castle's own `contract.py` (the 21 x 7 x 17 keep_puzzle frame, packsmith_nc LOOT and PEDESTAL, and `check()` holds
   chests to that LOOT): for another namespace or slot, have the puzzle-builder stage a copy against your contract
   and bench it there.
5. **Build one blueprint end to end first (T22),** then all of them:
   `python "<staging>/<name>/build.py" <staging>/build --only <plan>_<seed>` and then without `--only`.
   It calls `kit.from_contract(...)` and `kit.build(spec, out)`, which writes `out/pack/`, `out/<name>.zip` and
   `out/kit/kit.json` (every slot's box, tile, jigsaw cell and pool) only when every check passes; otherwise it
   prints `[kit] FAIL: N problem(s), nothing written` with each one. Fix the model; never weaken a check.
   A NETHER build passes `step="fluid_springs"` (the kit's default is the capture generator's `strongholds`): at `strongholds` a
   `nether_fossil` wrote bone blocks into a 4x4 castle's air; at `fluid_springs` the castle writes over it.

   What the kit refuses (each has a unit test in `tests/test_kit.py` and a mutant that shows it fires):
   | check | refuses |
   |---|---|
   | T1 | `size` other than the deepest pool chain (tile -> room -> add-on -> mob) + 1, or over 20 |
   | T2 | any room, add-on, cap or mob variant cell outside its cavity, for every placement |
   | T3 | overlapping slot boxes in a tile or a room; a slot across a tile seam |
   | T5 | a wear rule outside the closed list, an output that is not a full solid block, wear on a room |
   | T6 | a connectable cell left unjoined after the connect pass (shell, and each room against its cavity's walls) |
   | T8 | a fluid not held below and on 4 sides, or within 2 cells of an opening |
   | T10 | an exclusion zone too small for the reach (it prints the frequency cost: 14 chunks, 1.81x rarer) |
   | T11 | base stone off guaranteed air, lava-spring rock, a vine or fungus root facing air |
   | T13 | shell blocks over a round cavity; add-ons on a doorway lane |
   | T14 | a written margin, a model larger than the grid, a bad rim |
   | T15 | `spawn_overrides` monster/piece not `[]` |
   | also | the roof (122), jigsaws on air, fluid, a block entity or a turning block, any loot table or trial config a block entity or table names that does not resolve |
6. **Gates.** As step 4 of the agent's Steps (the static check, the jigsaw graph, the load test). MCJIG `simulate` (optional tool) is ADVISORY for a kit build: it
   counts an add-on inside a room against the tile's box, so it reports thousands of "no space" rejections for
   pieces the game places.
7. **Read-back (T4, T9, T12).** One server at a time; it boots the shared test server.
   `python "${CLAUDE_PLUGIN_ROOT}/scripts/capture_readback.py" --proc --zip <zip> --structure <ns>:<id> --runs nether-place --copies 8 --key-loot <ns>:keys/<key>`
   then `--runs natural,settle --dim the_nether` (one castle per allowed biome), `--runs immersed` and
   `--runs ab --dim the_nether` (the same seed with every non-tile pool emptied: the bare shell must still be sealed). It finds each piece from the saved structure start
   (or rebuilds it from the jigsaw graph after `/place`), scores every cell modulo the wear rules, counts every
   required piece (each slot's room, both maze halves, the key chest, every mob slot, every cap), compares block
   entities, checks connections, fluids and themes, and reports variety. Report every copy's line as printed.
   - `/place` is not natural generation: it runs block updates while a piece is half placed, so redstone and
     terrain lava can differ there. Natural generation runs none. Never excuse a difference by loosening the judge;
     say which run it is in, and let the natural and settle runs decide.
8. **Preview (when the brief asks).** `python "<staging>/<name>/preview.py" --zip <zip> --dest <saves>/<World Name> --work <staging>/preview`
   builds a NEW world (it refuses an existing `--dest`) with one copy per blueprint side by side on a lava sea,
   repairs what `/place` left half-updated, reads every copy back, and writes `copies.txt` in the world. Write into a
   scratch saves folder unless the brief names the user's profile.
9. **Report.** The kit's per-blueprint lines (tiles, depth, slots, written cells, top y), `size`, the template count
   per family, the zip size (T20), the gate lines, every read-back copy line with its verdict, and what is still open.
