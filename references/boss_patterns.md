# Boss patterns

Three ways of building a boss that have shipped and held up. `scripts/scaffold_boss.py` writes the second one.

## 1. An altar-called engine for several bosses

**Wiring.**
- `load` creates every objective, the fake-player clocks and constants, and the **bossbars, once** (`bossbar add`, `set max`).
- `tick` lists the boss tick, the cleanup and the altar gate.

**Lifecycle.**
1. Altar gate: a 10-tick throttle, then the scan.
2. Scan: one line per relic for each holder type (item, item_frame, glow_item_frame). It matches **custom_data, never the
   name**: `execute as @e[type=item,nbt={Item:{components:{"minecraft:custom_data":{<ns>_call:"<relic>"}}}}] at @s if block
   ~ ~-1 ~ minecraft:respawn_anchor[charges=0] run function <ns>:boss/call_<b>`
3. Call: refuses outside the structure (a `location_check` predicate on the structure's tag), when the boss already
   exists, or when a ritual marker is within 128. Otherwise it consumes the relic and summons a ritual marker.
4. Ritual: 80 ticks of sound and particles, then the summon, closing the arena, and `kill @s`.
5. Summon: tags `<ns>_boss` and `<ns>_boss_<b>`, and shows a title within 40 blocks.
6. Tick: bars, `mark_fighters` (tags players within 24) and a tick function per boss.
7. Per-boss tick: per-entity cooldowns on scores, and HP thresholds at about 2/3 and 1/3 that call shared stage
   functions (tags, infinite effects, a title).
8. Bars: `execute as <boss> store result bossbar <id> value run data get entity @s Health`, then
   `bossbar set <id> players @a[distance=..64]`.
9. **Cleanup runs unconditionally every tick**, because teardown cannot run from the boss's own tick once it is dead. It
   hides the bar, kills the adds, stops the music, opens the arena and untags.
10. **Death:** an advancement (`player_killed_entity`, matched on Tags) runs the drop function, which gives to the
    fighters and then revokes the advancement so it can fire again.

## 2. A standalone boss with an anchor state machine (what the scaffold writes)

- **Load and tick.** `load` adds the objectives, a team and the bossbar. `tick` drives the anchors and hides the bar when
  no fight is loaded.
- **Spawn.** One entry point. It refuses if the chunk isn't loaded or a boss or anchor exists, summons an **anchor
  marker** and runs `anchor/init`.
- **anchor/init** takes a fight id from storage, sets state 1, summons the boss (a mob, or a mannequin with a skin from the
  resource pack) and a `pos` marker, and greets the player.
- **anchor/tick, in order:** stale fight id: withdraw. State 2 and 1200 idle ticks: withdraw. Lost for 200 ticks: withdraw.
  State 1 awakens, state 2 fights. Death test: the pos marker is loaded and no boss is within 16. In state 1 that is a
  withdraw with no loot; in state 2 it is the end of the fight.
- **Phases.** A check reads Health; at a threshold it calls the phase function once (a tag, a new bar colour, a title).
- **Death.** `loot spawn ~ ~1 ~ loot <ns>:entities/<boss>` at the last loaded position.
- **AI.** A mannequin has no AI of its own: movement and attacks are functions.

## 3. Phases and rituals

- **Phases:** a guard wave (the bar counts the guards); awaken (grow, turn off invulnerability); melee; ranged at 33% HP; a
  last stand at 5% that spawns guards once.
- **Candle ritual.** A lit soul campfire plus 8 lit candles (a block tag with `[lit=true]`) begins the summon.
- **Proof of kill.** A chest set at the boss position with a `LootTable`.

## Version notes

| | loot | mob syntax |
|---|---|---|
| 26.2 | `"functions":[{"function":…}]` | |
| 26.3+ | `"modifier":…` with `"type"`; pool `condition` (singular) | `attributes:[{id:"minecraft:max_health",base:…}]`, `Health:…f`, `equipment:{mainhand:{id,count,components}}`, `drop_chances:{mainhand:0.0f}`, `CustomName:{text,color}`, `PersistenceRequired:1b`; scale at runtime via `attribute @s minecraft:scale base set` |

## Moon phase

The day count is `time query minecraft:day repetition`. In 26.3, `time query day` returns the tick within the day.
Phase = day mod 8, and 0 is a full moon. This was read, not watched in a game: check it before you depend on it.
