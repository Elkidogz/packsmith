# Packsmith

A Claude Code plugin for building Minecraft Java datapacks (26.3 and 26.4) that hold up in the game: structures with real variety,
worldgen, bosses, loot, trial chambers, puzzles and trees, each checked by loading it on a real server and reading the world back.

Everything it does runs through plain Python scripts, so you can also use them from a command line, or from another AI tool.

## What is in it

| agent | builds |
|---|---|
| jigsaw-builder | jigsaw structures: captured from your own world, authored, or varied from copy to copy |
| interior-builder | rooms, furniture and wall sets as weighted pools |
| puzzle-builder | redstone puzzle rooms, tested solved and unsolved on a server |
| tree-builder | custom trees, from saplings to 200-block giants |
| worldgen-builder | features, decor pools, biomes, dimensions |
| boss-builder, loot-builder, trial-builder | boss fights; loot and gear; trial spawners, vaults and key chains |
| inspiration-researcher | reference images and ideas, with credit |
| pack-tester, pack-validator | run the standard tests; dig into a failure |

| skill | use it to |
|---|---|
| dp-new | start a pack: folder, build script, test file, git |
| dp-design | give it a character of its own before anything is built |
| dp-functions | write functions, loot and recipes that do not bite later |
| dp-worldgen | put features, biomes and dimensions in the right files and shapes |
| dp-test | test a round, a full build or a release |

`examples/nether_castle` is a worked example: a Nether castle generated from eight blueprints with mazes, puzzle rooms and themed mobs.

The agents write to a staging folder, never into your pack, and never commit. Adopting the files is your step.

## Install

1. In Claude Code (2.1.275 or later):

   ```
   /plugin install packsmith --marketplace Elkidogz/packsmith
   ```

   On an older version, run these two:

   ```
   /plugin marketplace add Elkidogz/packsmith
   /plugin install packsmith@packsmith
   ```

2. To try it for one session, or to work on it: `git clone https://github.com/Elkidogz/packsmith`, then `claude --plugin-dir packsmith`.
3. `pip install numpy pillow` (and `pytest pyyaml` if you want to run the tests).
4. `python scripts/get_tools.py` gets the two checkers the tests use. See the next section first.

## The checker and the viewer

Packsmith works with three free tools by the same author, at [elkonia.com](https://elkonia.com/mcdatapack/):

| tool | what for | how |
|---|---|---|
| [MCDDD](https://elkonia.com/mcddd/) | finds what makes Minecraft skip a file or refuse a pack. The first test of every run | `get_tools.py` |
| [MCJIG](https://elkonia.com/mcjig/) | finds broken jigsaw pools and connectors | `get_tools.py` |
| [MCVIEW](https://elkonia.com/mcview/) | shows your structures in 3D: walk through them, floor by floor | open the page and drop your zip on it |

- **`get_tools.py` downloads programs, and Packsmith then runs them on your computer.** They come over https from elkonia.com and nowhere else;
  that address is the only thing that vouches for them. It keeps the date and the SHA-256 of what it got in `~/.packsmith/tools`. Nothing
  downloads unless you run it. Run it again to update; `--status` shows what you have.
- **Without MCDDD a release cannot pass**, and every other run says NOT VALIDATED.
- **Privacy.** The downloaded checkers send nothing. MCVIEW opens a dropped pack in your browser and does not upload it; the site counts
  the build. If you use the MCDDD web page instead, your files stay in the browser too, but the site records the pack's description and result and
  lists its name among the last checked packs. A Modrinth link you paste on either page is recorded by name.

## Requirements

- Python 3.12 or later, with numpy and Pillow. Git.
- For anything that touches the game: the Java version your Minecraft version needs, and the server jar from
  [minecraft.net](https://www.minecraft.net/en-us/download/server). The jar is not included.

## Settings

Put them in `~/.packsmith/config.json`, or in environment variables named `PACKSMITH_<SETTING>`. Nothing has a built-in path: a script that
needs a missing setting says which one.

```json
{
  "server_jar": "/path/to/server-26.4.jar",
  "accept_eula": "true",
  "vanilla_reports": "/path/to/reports-{mc}",
  "packs_root": "/path/to/my/packs",
  "saves": "/path/to/.minecraft/saves"
}
```

| setting | needed for |
|---|---|
| `server_jar` | load tests, world tests, reading vanilla files |
| `accept_eula` | the same. Set it to `"true"` only once you have read and accept the [Minecraft EULA](https://aka.ms/MinecraftEULA) |
| `vanilla_reports` | trial chambers, block defaults and some world checks. `{mc}` becomes the version |
| `packs_root` | where dp-new puts new packs |
| `saves` | `dp_test.py --install`, which puts a build into its one test world |
| `block_colours` | optional: a block colour table, for the colour and lightness checks |
| `mcddd_dir`, `mcjig_dir` | only if you keep MCDDD or MCJIG somewhere else than `get_tools.py` puts them |
| `leak_names` | names that must never appear in a zip you ship |

Make the reports with the server jar, in the folder you point the setting at:

```
java -DbundlerMainClass=net.minecraft.data.Main -jar server-26.4.jar --all --output reports-26.4
```

`python scripts/_config.py` lists every setting and where it came from.

**A check that could not run is never a pass.** Without its tool a row reads SKIP, NOT VALIDATED, and a release-level run that skipped a
required check ends in NOT PASSED.

## Without Claude

Every script is a normal command line with `--help`. The most useful ones:

```
python scripts/get_tools.py --status
python scripts/dp_new.py my_pack --title "My Pack" --root packs
python scripts/load_test.py my_pack.zip
python scripts/dp_test.py run my_pack/tests/dp_test.json --level round
python scripts/tree_builder.py build --out staging --forest taiga --name redwood_a --method conifer --species spruce --height 52 --width 5
python scripts/dimension_new.py --help
python scripts/build_check.py house.nbt
python scripts/pack_inventory.py compare old.zip new.zip
python scripts/leak_check.py my_pack.zip
```

The guides in `references/` are plain Markdown and useful on their own.

## What it does not promise

The tests show that files load, that placed blocks read back as written, and that generated copies are whole. How a place looks, how a fight feels,
and anything that needs a player's hand (a key opening a vault) is for you to try in the game.

## Working on the plugin

```
python tools/run_tests.py            # all tests, side by side; those that need a missing setting are skipped and counted
python tools/leak_gate.py            # nothing private may be published; needs your own _private/denylist.txt
```

MIT licence: see `LICENSE`. Where the vendored files came from is in `docs/ORIGINS.md`. Not affiliated with Mojang or Microsoft.
