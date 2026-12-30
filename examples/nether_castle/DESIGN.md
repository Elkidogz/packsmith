# Nether castle: the design

The plugin's worked example. An original castle **generated** by the plugin and **varied** in every copy. It is
not a capture. The research behind it is in `references/castle_research.md`.

The namespace is `packsmith_nc` and the structure is `packsmith_nc:castle`.

## 1. Proven before this was written

A small spike was run on a 26.3 server with 8 copies placed by `/place structure`:

| question | result |
|---|---|
| A room template placed through a floor jigsaw **inside** a tile | yes, in 8 of 8 copies, both tiles |
| A room that would stick out of its tile | refused in 8 of 8 copies: nothing placed (the game checks the TILE box only; a room that fits the tile but not its cavity overwrites the shell; see T2) |
| An `aligned` up/down joint keeps the room's facing | yes, **relative to the tile**: rooms share their tile's rotation in 8 of 8 (world-frame +9 x held in 4 of 8) |
| Rooms differ from copy to copy | yes: copies drew gold/gold, diamond/diamond and mixed pairs |
| A `random_group` pool alias gives every mob slot in one copy the same theme | yes: 4 of 4 slots matched in all 8, and both themes appeared |
| Jigsaw blocks left behind | 0 |

So interiors can be dynamic in the game itself, with no functions and no per-copy state, as long as **every room
lies inside one 32×32 tile**. The generator enforces that rule and stops with an error when a room breaks it.

## 2. Where variety comes from (vanilla's methods, `references/vanilla_variety.md`)

| layer | how | count |
|---|---|---|
| Layout | 8 **blueprints** (seeded plans, 2 for each of 4 plan types). One is picked by the start pool, as the bastion does. | 8 |
| Rooms | Every room slot draws from a weighted pool of room types × variants, with empty-weighted add-on slots inside the rooms. | many (a product of the pool sizes; counts are stated in section 10, T20) |
| Maze | Two half-mazes per copy, each drawn from 24 generated variants. | 576 per blueprint |
| Puzzle floor | One of 4 puzzle types, each with 12–20 variants. | 60 |
| Mobs | A `random_group` alias picks 1 of 8 themes per copy, the 4 Nether ones at weight 2, the 4 others at 1. | 8 |
| Wear | Rule processors with random_block_match (cracks, gilding, moss-free Nether decay) run on every placement. | each copy differs |
| Loot | Random loot tables by tier. | each chest differs |

## 3. The castle (decisions)

**Site.** A 128×128 footprint (4×4 tiles) that carries **its own lava lake**: a lava skirt 10–14 blocks wide
between the tile edge and the outer plinth, 3 deep over a blackstone and basalt basin. The containment and seal
come from an earlier version. The lava surface is at y31, the Nether's lava sea level, so in a lava ocean the skirt meets
the sea (the outer rim is a skin cell that becomes lava where the world holds lava, else the containment block - T14), and on land the castle still sits in lava. Inside the skirt there are 8–14
basalt-and-blackstone **islands**: ovals with a lighter basalt crown, some with magma or shroomlight cores.
Magma speckles the shore. Biomes are nether_wastes, crimson_forest and warped_forest
(measured clean in an earlier version), with beard_box terrain and an exclusion zone recomputed for the 4x4 reach (about 14 chunks; T10).

**Height.** START_Y 24 puts model y0 at y23. The lava surface is model 8 and the ward floor is model 12 (y35).
The roof guard is y122 (the capture generator's NETHER_TOP), so the highest model y is 99. The keep spire is budgeted at 90–98 and the
towers at 0.5–0.7 × the keep (the Neuschwanstein ratio).

**Four plan types** (two seeds each):
1. **Concentric** (Beaumaris): a low outer curtain (0.6-0.75 × inner, a derived ratio [D]), a ward 14–18 wide, a taller inner curtain, and
   the keep in the inner ward. Round corner towers plus 1–2 D-towers per side. The two gatehouses face different
   ways.
2. **Quadrangle** (Pierrefonds): one strong ring as an irregular quadrilateral, with 8 towers ranked donjon
   (outer 15) and ordinary (11–13). Logis wings line the inner faces, and a two-tier wall-walk joins the tower
   tops.
3. **Long axis**: gatehouse, then great-hall range, then keep, in one
   line, with turrets crowding the junctions, a causeway across the lava, and islands in rows.
4. **Keep and bailey** (motte, Hohenzollern approach): the keep stands on a raised basalt motte at one end. A
   bailey courtyard sits below it, and the approach turns twice through a zwinger before the upper gate.

**Massing.** Each plan is a graph of masses: plinth, curtain runs, towers, keep, wings and gatehouse. The
generator snaps every mass so that each room it will hold lies inside one tile. The keep is always **2×1 tiles
straddling a seam**, with an arcade or cross wall on the seam, so each keep floor has two half-rooms.

**Exterior vocabulary.** CGA order: mass, storeys, bays, trim, then a separate decoration pass.
- **Plinth and walls.** A battered (sloped) plinth goes down into the lava. String courses mark every floor.
  Walls taper one block every 12 rows on curtains.
- **Bays.** Bays are a repeat-split along each wall: buttress, lancet, buttress. Lancets are 1×3 or 2×5 with
  nether-brick-fence mullions and a glow behind (shroomlight hidden in the reveal). Arrow loops are 1×3, in
  cross and fishtail shapes, on the lowest tier.
- **Wall-heads.** Machicolation has 3 corbel courses of stairs and slabs on towers and the keep, and sits over
  gates only on low curtains. Crenellation is merlon 1, crenel 1.
- **Towers and roofs.** Bartizans sit on the corners of square masses. Clasping buttresses go at tower joins,
  and flyers only on the keep and the chapel.
- **Roofs.** Cones are 2:1 with a 1-block eave and a slab underlay. Spires are 3:1. The keep gets a **tiered
  spire**. Halls get steep ridged gables. The cap type is drawn by tower rank from a pool of 6
  (cone, spire, platform+cone, helm, bartizan cluster, tiered spire), with 2 chimney types.
- **Gate.** The sequence is causeway or bridge over the lava, then barbican (plan types 1 and 4), then the
  gatehouse. The gatehouse has twin flanking towers, an iron-bar portcullis, murder holes in the floor above the
  passage, and braziers on the parapet.

**Palette.** Nether reds; the stone recipe follows the bastion.
- **Stone.** Blackstone at the base, polished blackstone bricks as the field, polished blackstone and chiseled
  as trim, and basalt and deepslate banding.
- **Accents.** Gilded blackstone at 2% and crying obsidian at 1%, the crying obsidian only in oath and crypt
  zones.
- **Roofs.** Red nether bricks and nether bricks, with nether wart block ridges.
- **Interiors.** Crimson and warped wood.
- **Weathering.** This is done in two passes:
  1. At generation, weathering seeds sit at windows, eaves, corners and the base, with a cluster gradient around
     each and a dark stain strip under every window.
  2. In the game, the per-copy rule processors described in section 2.

**Light.** Lived-in zones use lanterns (level 15) and shroomlight behind trim. The crypt, chapel and maze use soul
lanterns and soul fire (level 10). Torches are not used except as braziers.

## 4. Interiors (room slots; every one inside one tile)

| place | slots | room types (pool) |
|---|---|---|
| Tower floors (5 high, round, interior 7/9/11) | 3–6 per tower | barracks, armory, storeroom, brewing, library, cells, shrine, lookout (top floor only) |
| Keep F0 (12 high) | 2 halves | great hall: dais half and feast half |
| Keep F1 (6 high) | 2 halves | **MAZE** (section 5) |
| Keep F2 (7 high) | 2 halves | **puzzle** (section 6) + antechamber |
| Keep F3 (8 high) | 2 halves | treasury (vaults) + chapel |
| Crypt under the keep (below the ward floor, sealed from the lava) | 2 halves | crypt, ossuary |
| Keep drum, three storeys and the lookout | 2 halves each, 5 high, 8 x 5 | barracks, armory, storeroom, library, brewing; lookout on top |
| Wings | 1 each | kitchen, forge, strider stable (template entities), chapel |
| Gatehouse | 1 | guardroom over the murder holes |

Stairs are part of the **shell**, not the rooms. They run in a stair turret attached to each tower and to the keep,
as real castles do, so rooms stay whole. Each room template carries add-on slots for furniture, decor and a
loot chest, weighted 50–70% empty (vanilla's method), plus 0–2 mob slots.

## 5. The maze (at least one floor; here, keep F1 in every copy)

- Each half is a perfect maze carved by a seeded recursive backtracker on a 2-cell grid. Corridors are 1 wide and
  3 high, and the walls are polished blackstone bricks with cracks.
- 10% braiding adds a few loops so the maze is not a tree. Dead ends carry decor, some carry a loot chest
  (common tier), and some a mob slot.
- **Openings are fixed by the shell.** The stair arrives in the west half and the exit stair is in the east half,
  with two doorways through the seam wall. Every half-maze variant must connect **all** its openings, and a BFS
  check runs on every variant at build time. Any pairing of halves is therefore solvable.
- There are 24 variants per half. Soul lanterns are sparse. The exit landing holds the **trial key** chest that
  opens the F3 vaults.

## 6. Puzzles (redstone only, so each copy carries its own state with no functions)

| type | how it works | variants | guards |
|---|---|---|---|
| Lever lock | 6 levers, 3 correct. A torch AND opens iron doors, and a wrong lever inhibits it. The visual hint is gilded sconces in the same room. | 20 (C(6,3)) | the F3 stair |
| Hidden lever | One real lever among decorative ones, behind a banner. | 12 | an armory chest |
| Lava parkour | A generated path of basalt pillars, magma steps and chains over a lava floor. A reachability check holds every jump to a gap of 3 or less and a rise of 1 or less. | 16 | a treasury chest |
| Plate path | A 6×6 grid of pressure plates. Wrong plates fire dispensers loaded with fire charges. The safe path is a random monotone path, hinted by worn bricks. | 12 | an armory chest |

The keep F2 puzzle half draws from all four, so the type changes from copy to copy. Every puzzle template is
built in its **settled** redstone state: all inputs off, torch states consistent, door closed.

## 7. Mobs and loot

**Themes.** These are bound per copy by `random_group`, with aliases `mobs/guard`, `mobs/elite` and
`mobs/patrol`:
- garrison: wither skeletons and blazes;
- warband: piglin brutes and crossbow piglins;
- brood: magma cubes and blazes;
- soulbound: skeletons and wither skeletons, with soul fire;
- bonewalk: bogged, strays and parched;
- rotkin: zombies and husks;
- webbed: cave spiders and spiders;
- raiders: vindicators and witches, with pillagers on patrol only.

The first four weigh 2 and the last four 1, so a third of castles are non-Nether. No breeze in any theme.

Guard and elite are trial spawners built by `scaffold_trial`. Patrol is a monster spawner. The stable holds
striders.

**Loot tiers by room type.** These reuse the demo tables (common, armory, treasury, elite set):
- common: storeroom, barracks, maze dead ends;
- armory: armory, guardroom, puzzle rewards;
- treasury: F3 vaults and the parkour reward.

## 8. What goes in the plugin, and what goes in the example

**Plugin (generic): `scripts/proc/`**
- `vox.py`: shape primitives (box, cylinder, cone r(y), gable, crenellate, machicolate, corbel, lancet, arch,
  spiral stair, buttress, repeat-split).
- `maze.py`: a perfect maze with braiding and fixed openings, plus the BFS check.
- `puzzles.py`: the four puzzle builders, in their settled state, with solution metadata.
- `kit.py`: model plus slots, to tiles (the capture generator's `tile_tree_any_y`, with slot cells blocked), pools with
  processors, room pools, `pool_aliases`, structure and set. It also runs the checks: every room inside one tile,
  roof guard, and jigsaw depth of 20 or less.
- `capture_readback.py --proc`: places N copies with `/place structure` on the test server and reads each one back. It
  checks that no jigsaw is left, that every shell cell matches, that every placed room is whole, that no fluid sits
  outside the model, and it reports variety statistics. Its puzzle bench checks each variant settled (no state
  change after 40 ticks), solved (door open), and given a wrong input (door shut).

**Agents.**
- `jigsaw-builder` gains the kit workflow.
- A new `puzzle-builder` agent covers the puzzles.

**Example: `examples/nether_castle/`**
- `castle.py` holds the grammar: plan types, palette and room catalogue.
- `build.py` writes the zip.
- `preview.py` builds a preview world with 6 copies.
- The example also carries loot tables and trial configs.

## 9. How it will be tested (running it, no new gates)

The tests are the plugin's standard ones:
- unit tests for `maze`, `puzzles` and `kit`;
- a static check and a server load;
- `capture_readback.py --proc` on 3 seeds × 8 copies;
- the puzzle bench;
- a preview world (`preview.py`), with copies placed side by side so the variety is visible.

## 10. Design review conditions, applied as a task list

Each condition below is a task.
The build must meet it, and the test named against it is what shows it was met.

**T1. Depth**.
- `size` = the deepest pool chain (tile → room → add-on → mob) + 1, and never more than 20. Every piece that must
  have children sits shallower than `size`.
- Mutants: size taken from the tiles only, and size minus 1. Both must fail.

**T2. Cavity**.
- Every room, add-on, mob and cap variant writes only cells inside its slot's cavity: the disk for round slots,
  the AIR cells of the shell volume otherwise. Every other cell stays OMIT.
- kit refuses any violation. Mutant: one oversized room.

**T3. Disjoint**. Slot boxes are pairwise disjoint within each tile, and add-on boxes are disjoint within
each room. Square boxes count, not round cavities. Mutant: two overlapping slots.

**T4. Required pieces are counted**.
- The read-back finds which piece went where from the saved structure start's piece list, not from marker blocks.
- It counts, in every copy:
  - every slot's room;
  - both maze halves;
  - the key chest;
  - every mob slot;
  - every cap.

**T5. Wear**.
- A closed rule list. Every output is a full solid block, never air. The block mix (section 12.1, item 7) joins this same
  list, so it is one rule processor; inputs and outputs come from `kit.WEAR_BLOCKS`, and no output is an input.
- It runs after the seal rule, with block_ignore last.
- Shell tiles only: rooms, mazes and puzzles get no processors.
- A unit test checks every rule's output.

**T6. Connection pass**. Jigsaw placement never recomputes
connection states, so they are baked in.
- Port `connect()` from the ice castle, covering walls, bars, panes,
  fences, stair shapes and wire sides.
- It runs over the shell, and over each room as placed in its cavity, against the cavity's fixed walls.
- Mutant: one fence left unjoined.

**T7. Redstone is settled in the game** (A9, X4; X reproduced `/place` settling what natural generation leaves
unsettled).
1. Each puzzle is placed with updates and ticked 40 or more times, and its settled states are captured back into
   the template.
2. The bench does three things:
   - It compares the template with the settled world, after forcing an update next to every redstone part.
   - It runs the solve: the correct lever set, and each of the 6 one-lever neighbours.
   - It checks a wrong input.
3. Two copies are placed side by side.
4. One natural copy per plan type gets a neighbour update on every redstone and fluid cell, and nothing may
   change.

**T8. Fluid in a room**. the capture generator's containment rule is applied to each room in its cavity:
- solid below and on all 4 sides, across the room plus the shell;
- never next to a doorway's 2-cell margin.

Mutant: lava next to a door.

**T9. Natural tests**.
- Run `/place` in the Nether (`execute in minecraft:the_nether`).
- Run the capture generator's natural mode once per allowed biome, judged by `judge_natural`, plus the immersed run.
- Run one same-seed A/B with the room, add-on and mob pools emptied. It measures the terrain change under
  beard_box, and shows that the bare shell is still sealed and closed.

**T10. Exclusion zone**. Recompute it for the 4×4 reach (about 14 chunks), and report how much rarer castles
become.

**T11. Palette against later features**.
- `#base_stone_nether` blocks (blackstone, basalt) are allowed only on cells next to air, because ancient debris
  replaces them.
- No plain deepslate, tuff, calcite or stone: spring_lava uses them.
- No nether wart block with air below it: weeping vines root there.
- Cores are polished blackstone or smooth basalt.
- kit checks the model against these feature rules.

**T12. Read-back**. Extend `capture_readback` (score, to_world, placed_bes, extent) rather than writing
a new script. Score modulo the wear rules, and report the weathered share.

**T13. Slot contract**. Applied in `contract.py`:
- one volume and its openings for each slot kind;
- the shell writes every cavity as AIR;
- add-ons stay off the door-to-door lanes;
- the maze BFS takes its openings from the shell model;
- one keep size shared by every blueprint.

**T14. Skirt and size**.
- Keep a 1-cell margin, and check the model is still 4×4.
- The outer rim is a skin cell with ordered rules: world lava becomes lava, anything else becomes the containment
  block.
- Print the written-cell totals for each blueprint. Pocket air only inside the castle's massing. A gable roof's whole
  hollow counts as massing and is written AIR (item 4); cones and spires stay hollow OMIT.

**T15. Mobs**.
- Patrol spawners get `custom_spawn_rules` with block_light 0-15, and an entity tag holding only `id`.
- Crossbow piglins get their gear through `scaffold_trial`'s equipment table.
- `spawn_overrides` monster/piece is set to an empty list.
- No mob slot in the plate-path room or in the maze. Magma cubes suffocate in 1-wide corridors.

**T16. Reuse**. the capture generator has to keep passing its own tests (test_capture and its 27 mutants).
- **Factoring.** Factor the capture generator's containment and skin into a function that takes a model. Share one writer for the
  structure, structure set, seal list, roof guard (122), `strongholds` step and fixed-byte zip. *As built:* the
  generated castle uses step `fluid_springs` (measured in the verify run: at `strongholds` a nether_fossil wrote 11 bone
  blocks into a castle's air; at `fluid_springs` the castle writes over it and the natural run passes). the capture generator's captured
  castle keeps `strongholds`.
- **Vendoring.** The ice castle's `labyrinth.py`, `check_reach.py` and `render.py` are in `scripts/vendor/ice/`.
- **Interior-builder rules.** Weights are split per kind, containers carry a LootTable, and rooms are lit.
- **Trial tools.** `scaffold_trial` and `trial_readback` build and check the spawners, vaults and key, and the
  key chest uses the key's loot table. Add `MCJIG graph` to the tests.

**T17. Maze**. The BFS runs with every add-on footprint treated as solid. Slots go only in dead ends left
after braiding, and every chest has air above it. `labyrinth.tile_maze` is used if it fits the fixed openings;
otherwise `maze.py` stays, and the record says why.

The key chest stays in the shell, on the east turret's F1 landing. Shell blocks cannot be
dropped, and T4 counts the chest. Putting it in a half template would put one in each of the two halves.

**T18. Puzzle gate**.
- Every puzzle type guards the F2 seam door, the only way to the F3 stair. For the lever lock and the hidden
  lever, an iron door inside the volume. For parkour and the plate path, the route itself.
- The parkour reach check counts 7 blocks of headroom, and the required route has no magma on it.
- Weights are divided across variants.

**T19. Evidence**. Save the orientation probe and its output, and describe its facing as
"relative to the tile".

**T20. Cost**. State the slot kinds, the template count per family, the zip size and the written cells
for each blueprint, as built.

**T21. Images**. For each plan type, name the image files (Wikimedia Commons), and what each one gives.
Links only; nothing is downloaded.

**T22. Order**. Build one blueprint end to end before all 8.

## 11. What walking a copy changed

`castle.main` fails on `validate` (which holds `roof_leaks`, `open_wells` and, since `roof_open`), `reach`, `breach`,
`t18`, `gates_hold`, `wing_doors` and `wards_open`.
`build.py` runs `validate` only. The stair facing and the forestair are unit tests (`test_vox`), and the cap exit and
lid are `rooms.check`, which the unit tests run on every variant: none of those three stops `main`.

The rule: a player can walk to everything that is built. A room nobody can reach is a defect.

**Breach.** `castle.breach` finds any path from a room to the outside that is not a door. Arrow loops carry a
nether-brick-fence grille in the face layer (one layer in, it would stand beside the room's cavity, which kit T6 refuses)
and an arm is cut only with wall behind it and no opening beside it, after every loop is cut. The loops had been doing a
second job: in quadrangle, a wing's back range closes the north-east ward, and an earlier version reached it through open loops. It is
reached now by the walk and the turret's ward door.

**Stairs.** A bottom stair on a lane faces the next tread up. `vox.spiral` departs from the ice castle's spiral
on purpose at its corners; the ice castle keeps its own. A forestair's top step meets the landing.

**Everything walled in is walked to.** `castle.reach` probes every tower deck, gate deck, the keep's wall-walk,
each drum storey and the drum's top, and judges each walk per connected segment.
- Towers: the last flight climbs to the deck. The head of that flight lies in the cap's volume, so a cap slot has one
  opening, toward the turret, and every cap keeps `rooms.cap_exit`: the stair's head and a lane to the tower's axis.
- Keep: the west turret's stair goes on from F3 to the wall-walk. It is the only way up there, so all of it lies past
  the puzzle. A passage through the roof's west gable joins the walk to the drum's stair turret.
- The passage is a lined tunnel. an earlier version left every hollow roof OMIT, and `/place` leaves the world's rock and lava springs in
  OMIT; item 4 writes the gable roofs AIR, so the lining is now the wall of a passage with a door in it. Cones and
  spires are still OMIT. `castle.roof_leaks` refuses air beside the inside of any roof still hollow; measured in place16
  before the passage was lined. The west turret's stair head is lined the same way.
- A tower's stair head is lidded, the shell's lid over the turret and `rooms.cap_head` over the part in the cap's volume;
  `castle.open_wells` refuses an open one. So the stair head has no view of its own: the exit is onto the deck.
- Drum: storeys at the keep's PITCH, two half rooms on the seam (the drum stands on it), the stair in a turret on the
  west side so the rooms keep the whole drum, the lookout on top with windows on three sides, and the stair's head
  opening onto the drum's top round the spire. The drum's height is a whole number of storeys, so it no longer varies.
- Gates: a wall-walk runs on through a solid flanking tower to the block, and `Gate.link` climbs by stairs to the deck.
- A walk or gallery segment no door serves gets a ladder in a shaft in the wall (`Ring.ladder`): from the ward, or from
  the walk down to a gallery. The flood decides, in `Castle.access`, so no plan carries a list.

**T18 by measurement.** `castle.t18` walls the puzzle's exit, then the maze's seam, and requires everything past each to
fall out of reach. A walk that meets the keep at those rows stays closed there: no door, in any blueprint.
`castle.gates_hold` does the same for each gate passage: wall it, and the keep's rooms must fall out of reach.

**Walking it in the game.** Trial spawners ignore players in creative and spectator mode: to see one wake, walk the
castle in survival.

## 12. Ideas for a richer version

1. **Stairs, not ladders.** Wall spurs and gallery segments get a stair where a flight fits, otherwise a ladder or
   scaffolding. A stair may not open a route past
   the gate or the puzzle. the earlier version's "stairs would take ward space" is what to measure per segment.
2. **Long-house roofs.** Steep gable roofs get dormers, chimneys, ridge cresting, finials and banding, so no roof slope
   runs plain. Dormers are
   real: glazed, with a cell behind them.
3. **Long-house entrances.** A wider doorway with steps or a porch, and doors on both long sides. wing_s and wing_l gain openings in contract.py, and rooms keep them clear.
4. **Roof space.** The dark space under wing and keep roofs becomes walkable crawl space where it fits, reached by a
   stair or ladder. Reach probes it.
5. **North-east ward door.** quadrangle's closed-off ward gets a ground-level door.
6. **Floors.** Shell floors gain borders, inlays, chevrons or checker bands, and worn paths through doorways. Rooms cannot write the shell floor (T2), so this is a shell pass drawn per
   blueprint, plus rugs and runners in rooms. The slot jigsaw's final_state follows the floor cell.
7. **Block mixing.** A second closed processor list that widens the palette:
   every output is a full solid block of similar tone (T5), none trips T11, and it never touches a stair, slab, wall or
   anything with a block entity. It runs on the shell and on rooms. The maze and puzzle pools stay excluded, so the
   walls the BFS proved and the puzzle hints stay exact. The read-back scores it as wear.
8. **Mob themes.** Add non-Nether themes for trial spawners, keeping the
   existing 4. Candidates: skeleton kin (bogged, stray, parched), zombie kin (husk,
   zombie), breeze and vex, spiders, illagers (vindicator, witch; pillagers need block light 8 or less).
9. **Spawn check.** Run every theme in representative rooms. Room.mob reserves up to the ceiling, so a chain cannot hang onto a
   spawner.

