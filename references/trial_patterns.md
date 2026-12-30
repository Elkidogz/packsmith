# Trial spawner and vault patterns

Every rule here was read from the 26.3 jar or reproduced on a 26.3 server.

## Two ways to configure a trial spawner

1. **Registry config.** A file `data/<ns>/trial_spawner/<path>.json`, one per state (`normal`, `ominous`). The
   Dungeons and Taverns pack uses this form. The fields:
   - `spawn_potentials`: a list of `{data:{entity:{id}, equipment:{loot_table, slot_drop_chances}}, weight}`. Never put
     `Tags` or `equipment` INSIDE `entity`. Any entity key besides `id` skips finalizeSpawn and the mob
     loses its default gear; vanilla uses only zombie+`IsBaby` and slime+`Size`;
   - `simultaneous_mobs`, `total_mobs`, `simultaneous_mobs_added_per_player`, `total_mobs_added_per_player`,
     `ticks_between_spawn`;
   - `loot_tables_to_eject`: `[{data:"<loot table>", weight}]`;
   - `items_to_drop_when_ominous`: a loot table id.

   The spawner block then names the config by id: `normal_config:"<ns>:<path>/normal"`. **Verified**: vanilla `trial_chambers/spawner/breeze/breeze.nbt` holds `normal_config:"minecraft:trial_chamber/breeze/normal"`,
   and a scratch setblock using a pack id read back unchanged. A MISSING id is only a WARN (`Failed to get element`), and the
   spawner is left with `spawn_data:{entity:{}}`.
2. **Inline block-entity config,** written straight into the setblock. For example:
   ```
   setblock ~ ~ ~ minecraft:trial_spawner[ominous=false]{normal_config:{spawn_range:4,total_mobs:6.0f,simultaneous_mobs:2.0f,ticks_between_spawn:40,spawn_potentials:[{data:{entity:{id:"minecraft:blaze"}},weight:1}],loot_tables_to_eject:[{data:"minecraft:spawners/trial_chamber/consumables",weight:1}]}} replace
   ```
   A `trial_spawner` is not a drop-in `spawner`. It takes
   `normal_config` / `ominous_config`, not `SpawnData` / `Delay` / `MinSpawnDelay`. The setblock must stay on ONE line.

Choose the registry for anything reused (one config, many spawners, editable in one place). Choose inline for a one-off.

## Vaults

- **The block:** `minecraft:vault[ominous=false]` with a `config` holding `key_item` (an item stack, matched against its
  WHOLE component map), `loot_table`, and optionally `activation_range`, `deactivation_range` and
  `override_loot_table_to_display`. `display_loot_table` is **not** a 26.3 field and is dropped silently.
- **activation_range > deactivation_range** makes the game drop the whole config with only a WARN, and the vault reverts
  to a vanilla `trial_key` vault with vanilla loot (reproduced).
- **Each player gets one reward per vault.** The vault remembers rewarded players in `server_data`, so a test needs a
  fresh vault or a fresh player.
- **Key chains:** vault A's loot table holds key B (a `custom_data`-tagged item). Do not let a chain loop back to its own
  key, or one key opens every vault.

## Keys

- A custom key is a base item, usually `minecraft:trial_key` or `minecraft:ominous_trial_key`, plus
  `custom_data={packsmith_key:"<id>"}` and a name.
- The vault matches the key's whole component map. A loot `set_name` without `target` writes `custom_name`, and a vault
  expecting `item_name` then refuses the key (reproduced). Generate the vault's `key_item` and the key's loot modifier
  from ONE definition.

## Ominous

- `ominous_config` is used while the spawner is ominous (Bad Omen → Trial Omen). `items_to_drop_when_ominous` names the
  projectile/potion loot dropped on players.
- An ominous vault does NOT default to `ominous_trial_key`: the vault config defaults are `TRIAL_KEY` and
  `TRIAL_CHAMBERS_REWARD` (read leniently, so a bad value silently becomes them). Vanilla `ominous_vault.nbt` sets its key
  explicitly. Always write `key_item` and `loot_table`.
- A field equal to its default is not written back (`required_player_range` 14, `target_cooldown_length` 36000,
  `activation_range` 4.0, `deactivation_range` 4.5, `loot_table` the vanilla reward). A read-back treats "missing" as kept
  only for exactly those values.

## Gates for any trial build

- Every loot table it names exists in the pack, or is a vanilla table.
- Every field is on the closed allowlist for its layer: the registry config, spawn data, entity, equipment,
  custom_spawn_rules, weighted entries, the spawner block entity, the vault config. Typos are dropped silently, and the
  load test PASSES them (reproduced).
- Ranges: `spawn_range` and `required_player_range` are 1-128; outside that the server refuses EVERY datapack and will not
  start (reproduced).
- The load test passes. That is necessary but proves little here.
- The in-game run executes each setblock, reads the block back with `data get block`, matches the spec field by field,
  and finds zero `Serialization errors` / `Failed to get element` lines. A negative spec with a typo must fail.
