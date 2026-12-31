---
name: dp-test
description: "Test a Minecraft datapack build (castle, dungeon, village, house, ship, station, dimension) by the testing rulebook - MCDDD's static check first, then the game's own natural copies judged for what only the world shows (liquids flooding in, chests that cannot open, leftover markers, features that never appeared), run by the pack-tester agent. A normal round tests only what changed; a full regression is for full builds and releases. Use after every pack edit, at a full build, and at release."
---

# dp-test: testing a build

**Read the rulebook first:** `${CLAUDE_PLUGIN_ROOT}/references/test_rulebook.md`. The scenarios are in
`${CLAUDE_PLUGIN_ROOT}/references/build_scenarios.md`.

It needs Java and the `server_jar`, `accept_eula` and `vanilla_reports` settings:
`python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/_config.py"` lists what is set. Accepting the Minecraft EULA is the user's to do: ask,
never set it for them.

**The static check is MCDDD, and every level starts with it.** If `_config.py` shows no `mcddd_dir`, ask the user whether to get it, and
MCJIG for jigsaw packs, from the author's site. On a yes: `python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/get_tools.py"`. It downloads
programs that then run on their computer, so never do it unasked. On a no, the rows stay NOT VALIDATED and a release cannot pass.

## Once per pack: the test file

1. `python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/dp_test.py" init <PACK_DIR>` drafts `<PACK_DIR>/tests/dp_test.json` and never
   overwrites one: the structures with their dimension, a summon probe for each boss with a negative that must fail, the install pattern.
2. Fill in `build_types` (it picks the scenarios), `manual` lines for what only a player can see, `install.world` (the pack's ONE test
   world; ask the user) and `expect` counts, but only ones a person has checked. Then delete `"_draft"`. The shape is
   `${CLAUDE_PLUGIN_ROOT}/references/dp_test_template.json`.

## Running it

Dispatch `pack-tester` with the test file and the level, or run it yourself:

```
python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/dp_test.py" run <PACK_DIR>/tests/dp_test.json --level round
```

| level | when | what it does |
|---|---|---|
| `round` (default) | after every edit | the static check on the whole pack; then the world checks if a structure-related file changed, and the probes if a function, loot or trial file changed. A file it cannot map makes it full |
| `full` | a full build | the static check plus every built check on two natural copies of every structure |
| `release` | before publishing | full, plus the zip, leak, design and jigsaw checks. A skipped required check makes the result NOT PASSED |

- **The base** is the last zip whose run passed everything in scope, kept in `packsmith_dp_test/last` under the local app data or temp
  folder. Pass `--base` to choose another. A round with no base is refused.
- **Each changed template must appear** in a copy that was read. Otherwise the row is NOTRUN, and the base stays.
- **SKIP is not a pass.** A row that says NOT VALIDATED means its tool is missing or could not run every check.

What the world rows mean:

| row | it judges |
|---|---|
| `natural` | the copies found, in their own dimension |
| `fluid` | water or lava where the piece's template holds air or a block |
| `lids` | chests under a full block; a vanilla structure's chest is INFO |
| `markers` | leftover jigsaw, structure or command blocks |
| `census` | counts; INFO unless a reviewed `expect` exists |
| `features` | the blocks each worldgen feature placed around its pieces. FAIL when a chosen feature placed none, or when jigsaws aimed at a feature pool never joined (a feature element's jigsaw is named `minecraft:bottom`) |
| `biomes` | every pack biome located, read back from the saved chunk, its own features counted |
| `probes` | the declared command checks |
| `notbuilt` | the catalogue checks these build types need that the runner lacks |
| `manual` | what a player must look at, with `/tp` spots |

Every judge plants its own defect in the first copy and must catch it. If it does not, the row is an ERROR.

## See it: MCVIEW

A run on a pack with structures ends with a `see it in 3D` line. Pass it on: the user opens https://elkonia.com/mcview/ and drops the zip on
it, then walks the build floor by floor in the browser. A dropped pack is not uploaded. It shows the shape, not the game: liquids,
mobs and terrain still need the test world.

## Rules

- Read `run.log` only for a FAIL, NOTRUN or ERROR row.
- A check no scenario covers becomes a probe in the test file: a command, the reply it must match, a wait, and a teardown.
- `--evidence <dir>` keeps the summary and `report.json`. `--keep-world <dir>` keeps the test server's world.
- `--install` swaps the zip into the pack's one test world (needs the `saves` setting). It never creates a world, refuses while Minecraft has
  the save open, and backs up what it removes.
