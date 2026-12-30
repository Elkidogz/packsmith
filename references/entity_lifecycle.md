# Entity lifecycle - counting deaths, stamping mobs, paying rewards

Every rule here was a real bug in a shipped pack, measured on a 26.2 or 26.3 server or read out of the jar.

## Counting a death

| You want to count | Use | Why the obvious one is wrong |
|---|---|---|
| deaths a PLAYER struck | the `minecraft.killed:<type>` statistic, read per player | It is awarded by `Player.killedEntity`, which `LivingEntity.die` calls on `damageSource.getEntity()` - the killing blow's own source (read from the 26.3 bytecode, not measured with a player: a player's arrow has the shooter as its source; a mob the player owns is its own source). |
| deaths NO player struck (fire, lava, fall, drowning, `/kill`, another mob) | a token from the mob's death loot table under the condition **`inverted entity_properties {entity: "attacker", predicate: {"minecraft:entity_type": "minecraft:player"}}`** | Inverted **`killed_by_player`** is NOT the complement: it is true for 100 ticks after any player hit, so a mob that "walked into fire while fighting" a player has statistic 0 AND killed_by_player true - counted by neither path. |
| every death, any cause | the death loot table (it rolls on every death: `shouldDropLoot` = not a baby and the `mob_drops` rule) | A per-player advancement (`player_killed_entity`) fires on the kill credit only. `/kill` IS a death (`generic_kill`): the table rolls (see Rewards for keeping it from paying). Removal by Peaceful and despawning are NOT deaths: no loot rolls. |

- `DeathLootTable` set on summon or later with `data modify` is saved, read back and **replaces** the vanilla table, so
  pool 1 must re-add the vanilla one: `{"type": "minecraft:loot_table", "value": "minecraft:entities/<type>"}`. The nested
  table gets the same context (looting, the slime's size test, the creeper's music-disc test, the evoker's totem) (measured).
- A boss whose disappearance pays loot must refuse Peaceful and withdraw on Peaceful BEFORE the death test: the game
  removes hostile mobs there without a death (scaffold_boss does it).

## Death tokens

- **Unstackable**: `"minecraft:max_stack_size": 1` on the token. Identical item entities merge, and a reader that
  handles one entity at a time counts two deaths as one.
- **Fire- and explosion-proof** if the death can be in lava: `damage_resistant` with a damage-type tag holding
  `#minecraft:is_fire` and `#minecraft:is_explosion`.
- **A spent guard**: `execute as @a ... as @e[...]` forks every executor's search BEFORE any call runs, so two
  players (or two markers) reach one token in the same tick. Tag it spent and return if tagged, BEFORE you kill it
  (without the guard, one token counted twice).
- **Read inside the pickup delay**: a death drop has a 10-tick pickup delay; a 4-tick clock reads it first.

## Stamping mobs once (a latch)

- **Latch on a score, not a tag.** A slime's split children and a converted mob (skeleton to stray, husk to zombie,
  zombie to drowned) inherit the parent's TAGS but not its `DeathLootTable` or its scores - `ConversionType.convertCommon`
  copies tags and team. A tag latch therefore skips the new mob for ever (62/62 split children and
  30/30 strays tagged with no table). A score belongs to one UUID, and the scoreboard clears a removed entity's
  scores, so nothing piles up.
- **`NoAI:1b` stops conversions** (Skeleton.tick converts only with AI) - box a test mob in barriers instead.
- A fix applied at SPAWN needs an upgrade for the entities already in the world where the defect was measured:
  stamp them from the clock, `unless data entity @s DeathLootTable`.
- Never put entity NBT into a trial spawner's potentials to do this: any key besides `id` skips finalizeSpawn and the
  mob loses its gear. Stamp it from the clock after it spawns.
- A mob that dies before the first clock pass (within 4 ticks of spawning) is not stamped - say so in the report.

## Clocks and reach

- **Source a structure's clock from its loaded markers**, not from players, when the work belongs to the structure:
  it then runs exactly where the structure is loaded, with or without a player near.
- **Measure a reach, do not guess it**: the farthest piece cell from its nearest marker, over many layouts (`scripts/marker_reach.py`).
  One village's houses sat 143 blocks from the nearest marker, not within the 128 first guessed.
- A distance from markers is a SPHERE: it admits the open land around the structure as well. Tie a reward to
  a player action (`killed_by_player`) when the sphere would otherwise pay an AFK farm.

## Rewards

- **A reward moved from the actor to the place of the event lands in the hazard that caused the event**: coins dropped where a priest died in lava burned. Make the currency fire-proof (`damage_resistant
  #minecraft:is_fire` on the coin) - trades still accept it, because `ItemCost` compares only the components it lists.
  Old coins in existing saves will not stack with the new ones; say so.
- **The pack's own cleanup is not a kill.** `/kill` deals `generic_kill`, which is in `#minecraft:bypasses_invulnerability`
  (26.2 and 26.3: `out_of_world`, `generic_kill`). A pool with `damage_source_properties {tags: [{id:
  "minecraft:bypasses_invulnerability", expected: false}]}` never pays for an arena wipe, whoever hit the mob before.
- **Common mobs pay on a player's kill** (`killed_by_player`), the vanilla convention for valuable drops; otherwise a
  fall or suffocation farm mints currency.

## Testing these on a headless server

A headless server has no player. Everything above that depends on a player - a player's kill, looting, a reward
landing at the killer - can only be shown NOT to happen headless; that it DOES happen is the user's in-game test.
List it that way. A failing row is first suspected as a test bug: `limit=1` picks whichever item is first, and NoAI
mobs never convert.
