# Testing rulebook

Every session, agent and skill that tests a pack follows this. The scenarios are listed in `build_scenarios.md`. The runner is
`scripts/dp_test.py`, and the `pack-tester` agent runs it. The aim is good tests at a small cost: test what changed, with
checks that already exist, on the cheapest agent that can run them.

## R1. The static check is the first test, every time

- The static checker is MCDDD (`scripts/get_tools.py` gets it, once the user agrees). Its errors stop the round before any server boots. It runs on the WHOLE
  pack at every level: it reports a dangling reference at the unchanged file that names the renamed or deleted one.
- Without it the row prints SKIP, and with a part of its data missing WARN; both say NOT VALIDATED, and neither is a pass: the
  server load is then the only validity check.
- A static check proves the files are valid (syntax, schemas, ids, commands). A server test never repeats that. It does
  not see everything: broken processor lists and trial spawner configs have passed one. The server load is the backstop.

## R2. The server is for evaluating the build

- A server run exists to judge what the game actually generated: the structure in a natural copy, read back from the
  saved world. Liquids where none belong, a room no one can walk into, a chest that can't open, a dark room where mobs spawn.
- Each server test is a scenario in `build_scenarios.md`, chosen by **build type** and by **what changed**.
- Natural copies, never `/place`: it skips biome siting, terrain fitting and structure starts.

## R3. A round tests the change, not everything

| level | when | what runs |
|---|---|---|
| **round** (default) | after every edit | the static check; the world scenarios only if a structure-related file changed (worldgen, templates, pools, processors, tags, loot, trial configs); the probes only if a function, loot or trial file changed. A file type the runner cannot map, or a changed dependency zip, makes it a full build. The base is the last zip whose run passed everything in scope. Each changed template must appear in a copy read, or the row is NOTRUN |
| **full** | a full rebuild, or a change to shared machinery | the static check plus every scenario for the pack's build types |
| **release** | before publishing | full, plus the leak check and the design checks. A skipped required check makes the result NOT PASSED |

A full regression outside a full build or a release needs a reason.

## R4. The cheap agent runs it

- Dispatch `pack-tester` with the test file and the level. It returns `summary.txt` word for word with its sha256, so the
  copy can be checked, and never writes code.
- A census count is INFO until a person writes a reviewed `expect`. An unreviewed number never gates a round.
- Read `run.log` only for a FAIL, NOTRUN or ERROR row. `pack-validator` digs into a FAIL; the main session does not.

## R5. No new harnesses

- A check no scenario covers goes into the pack's test file as a probe: a command and the reply it must match.
- A check that has to be written as Python is a scenario the catalogue lacks. Add it there and to the runner, once.

## R6. When unsure, measure one case

Before widening a fix or a test, measure ONE case and see whether the result means what it seems to mean.

## R7. Every test can fail, and must show it can

- Each scenario carries a planted defect it must catch: a fixture, or a wrong id planted in the run.
- A probe list needs at least one negative probe.
- A scenario that cannot fail is removed, not kept as a PASS.

## R8. A player decides what only a player can see

A headless server has no player: a key opening a vault, music, a player's kill, how the build looks at eye level. These are
MANUAL rows with what to look at and where to `/tp`. They are never PASS.

## R9. One test world per pack

`--install` swaps the zip into the pack's one named world. It never makes a new world, refuses while Minecraft has it open,
and backs up what it removes.
