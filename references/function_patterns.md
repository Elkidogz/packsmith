# Function patterns

Each rule here came from a real failure.
## Syntax

- **One command per line.** An `.mcfunction` has no line continuation. A setblock with NBT spread over nine lines
  parses as nine broken commands.
- **`tp` takes exactly one destination entity.** `tp @s @e[tag=x]` needs `limit=1`. The server refuses
  the function otherwise.
- **`execute ... run return run function X`** ends the caller after X. Use it for a guard ("if missing, withdraw and
  stop") so that no later line in the tick reads half-torn-down state.
- **A biome tag is one bare `"#ns:tag"` string, never a list entry.** The 26.3 server refuses `["#minecraft:is_nether"]`,
  and static checkers have passed it.

## State that has to survive chunk unloads

- **Scores and storage persist. Entities in unloaded chunks are invisible to selectors.** Teardown by selector misses
  copies sitting in unloaded chunks. Remember that a fight ended in a fake-player score (`#gone`),
  not by killing what you can see. `scripts/scaffold_boss.py` writes this pattern (`boss/vanish`, `anchor/tick`).
- **Death is not absence.** Count a boss dead only where its last position is loaded (`at <pos> if loaded ~ ~ ~`) and
  nothing of its fight stands there. Otherwise count it as lost, and withdraw with no loot after a grace period.
- **Tag entities by fight id, not by radius.** A radius kills the neighbouring fight. Each fight gets
  `#next`→`fid`, and every entity of the fight carries the same `fid`.
- **`PortalCooldown:2147483647`** on bosses and adds stops them leaving through a portal and orphaning the fight.

## Time

- **Day count:** `time query minecraft:day repetition`. In 26.3 `time query day` is the tick within the day. The moon
  phase is the day count mod 8, and 0 is a full moon. Read it `in minecraft:overworld`.
  Status: not yet observed in game.
- **`schedule function X 10t`** for slow scans (the altar call checks every 10 ticks), not a per-tick `@e` scan.

## Cost

- **A per-tick `@e` scan with no type or tag** can stall a server: it shows up in Paper watchdog thread dumps. Always select with `type=` and a tag, and do slow work on a schedule.

## Rules for anything new

- A mechanic that has only been read about (bytecode, a wiki) gets probed in game with a control that must change,
  before it is encoded.
- Use the loaded-only death test and the fight-id pattern above for any entity whose disappearance pays out.
