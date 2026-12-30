# Build scenarios

What can go wrong with a generated build, and how each fault is caught. `test_rulebook.md` says when to run what. Almost every
row was a real defect in a finished pack.

**Built in dp_test.py:**
- `fluid`: the asbuilt fluid check;
- `lids`;
- `markers`: leftover jigsaw, structure, barrier, command and light blocks;
- `census`: counts, reported as INFO;
- `features`: the blocks each worldgen feature placed around its feature_pool_element pieces in a natural copy;
- `biomes`: every pack biome located, read back from the saved chunk, its own features counted;
- `probes`: the pack's own commands and the replies they must match.

Each one plants its own defect in the copy and must see it. The others print as one MANUAL "not built yet" row, so nothing
reads as tested when it was not.

**Where each scenario runs**
- **world**: a natural copy on the headless server, read back from the saved chunks. Each saved piece carries its template
  (`pool_element.location`), position and rotation, so the result is compared with what the template meant.
- **model**: the templates and pools in the zip, no server.
- **player**: MANUAL. Someone looks.

**Build types:** castle, dungeon, village, house, ship, station, tower, underground, nether, end, all.

## The scenarios

| id | catches | build types | where | pass rule |
|---|---|---|---|---|
| **asbuilt** (fluid built) | water or lava where the piece's template holds air or a non-fluid block. Later: template blocks left as air (breaches), terrain in template air (intrusion) | all | world, per piece | fluid: 0 cells. Not judged: structure_void cells, the template's own fluid, terrain_matching pieces |
| **reach** | rooms, storeys, wall-walks or undercroft a player cannot walk to from outside | castle, dungeon, ship, station, village, house | world | every one reached; a full build reads several copies and reports the worst |
| **stairs** | a stairwell a player cannot climb | castle, tower, dungeon | model, then world | every flight walked bottom to top |
| **entryways** | doorways blocked by furniture; a door opening into a filled cell | castle, house, village, dungeon | model | every room enterable; door cells clear |
| **sealed** | rooms the outside air never reaches | castle, dungeon, ship | model | 0 sealed open cells |
| **standing** | decorations, furniture or pieces that float | all | model or world | 0 unsupported decoration blocks |
| **terrain** | streets on leaves, pieces buried or sheared, low builds sunk in stone | village, surface, castle | world | streets on ground; buried share within what was declared |
| **encase** | underground pieces with faces open to caves; waterlogged states | underground, dungeon | model, plus a static liquid_settings rule | 0 open faces; 0 waterlogged |
| **dark** | rooms and streets dark enough for mobs to spawn | castle, village, dungeon | world: the game's SAVED BlockLight. A model flood was wrong: 0 dark surfaces against 80 in the world | lit floor share as declared |
| **lids** (built) | chests under a full block, which cannot open (barrels open regardless); a vanilla structure's chest is INFO | all | world | 0 |
| **spawners** | trial spawners unconfigured or with the wrong config; mobs that cannot fit where the spawner puts them | dungeon, castle, ship | static, then world | every spawner has the pack's config; the mob's box fits |
| **vaults** | vaults that won't take the pack's key, or have no eject table | dungeon | world (opening one: player) | key_item and table match; `trial_readback.py` |
| **residents** | villagers that don't appear, wander off, lose their workstation, or offer trades the game can't decode | village | world | expected residents at their workstations |
| **containment** | a boss leaving its arena; a stabled mob unable to get out | dungeon, castle | model flood for the mob's body size | per declared arena or stall |
| **siting** | structures generating in oceans or other wrong biomes | all | static plus world locate | only declared biomes |
| **spacing** | builds too close together, or overlapping other packs' builds | ship, station | world | declared minimum distances |
| **composition** | a village or procedural build missing the parts it should hold | village, castle | world structure start | declared counts |
| **boss** | a boss that won't summon in a natural copy, wrong health or bar, a death that drops nothing | dungeon, castle | world probe | declared values |
| **puzzle** | a puzzle that won't solve, or solves for the wrong input | dungeon | world | solved and wrong-input cases; `proc/puzzle_bench.py` |
| **persist** | bosses, armies or markers lost when chunks unload | dungeon | world, unload and reload | entity and score survive |
| **dimension** | beds in the End or Nether; a start under the End's floor | end, nether | world | 0 beds; start at or above the floor |
| **eaves** | house roofs flush with their walls | house, village | model | every roof overhangs its walls |
| **markers** (built) | jigsaw, structure, structure_void and command blocks left in the build (light and barrier blocks can be deliberate) | all | world | 0 |
| **eyeline** | how it looks: textures, blocks that don't belong. A pack can pass every other gate and still look bad | all | player | MANUAL, with `/tp` lines |

## Which scenarios a build type gets

| build type | scenarios |
|---|---|
| castle | asbuilt, reach, stairs, entryways, sealed, standing, terrain, dark, lids, spawners, containment, siting, boss, eyeline |
| dungeon | asbuilt, reach, encase, sealed, standing, dark, lids, spawners, vaults, containment, boss, puzzle, persist, siting, eyeline |
| village | asbuilt, reach, entryways, standing, terrain, dark, lids, residents, composition, siting, eaves, eyeline |
| house | asbuilt, entryways, standing, terrain, eaves, lids, eyeline |
| ship / station | asbuilt, reach, sealed, standing, lids, spawners, spacing, dimension, eyeline |
| underground | asbuilt, encase, reach, dark, standing |
| nether / end | each type's list plus dimension; asbuilt checks lava first |

A pack declares its build types in `tests/dp_test.json` (`build_types`). A `skip` entry needs a scenario and a reason, and
prints as a SKIP row. A skip without a reason is refused.

## Adding a scenario

1. Add a row here: what it catches, the build types, where it runs, the pass rule.
2. Add it to the runner with a planted defect it must catch.
3. Then it serves every later build.
