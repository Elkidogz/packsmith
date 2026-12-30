# Loot patterns

Build every shape through `scripts/_versions.py` and never by
hand: `target(vid).loot_fn(kind, **fields)` and `target(vid).loot_fns_key()`.

## The version split

| MC | entry key | function id key | example |
|---|---|---|---|
| 26.1.2, 26.2 | `"functions": [ … ]` | `"function": "minecraft:set_components"` | 26.2 and older |
| 26.3, 26.4 | `"modifier": { … }` (one object; a list for several) | `"type": "minecraft:set_components"` | below |

A real 26.3 entry:

```json
{"type": "minecraft:item", "name": "minecraft:leather_boots", "weight": 2,
 "modifier": {"type": "minecraft:set_components", "components": {
   "minecraft:custom_data": {"dune_strider": true},
   "minecraft:dyed_color": 16750106,
   "minecraft:custom_name": {"text": "Dune Strider Boots", "italic": false, "color": "gold"},
   "minecraft:lore": [{"text": "Run faster on sand", "italic": false, "color": "white"}],
   "minecraft:attribute_modifiers": [{"type": "minecraft:armor", "amount": 2, "slot": "feet",
                                      "id": "great_pyramid:dune_strider_armor", "operation": "add_value"}]}}}
```

## The rest of the 26.3 renames

`_versions.py` builds only the `modifier`/`type` shape. 26.3 also changed these:

| 26.2 | 26.3 |
|---|---|
| condition `"condition": X` | `"type": X` |
| a bare list of conditions | an explicit `all_of` |
| `block_state_property` (`block`, `properties`) | `match_block` (`blocks`, `state`) |
| number provider `{min, max}` with no type | `{"type": "minecraft:uniform", min, max}` |
| number provider `sum` (`summands`) | `add` (`inputs`) |
| `set_loot_table` `name` | `loot_table_id` |
| tag entry `name` | `items` |
| `exploration_map` entry item `minecraft:map` | `minecraft:filled_map` |
| a `reference` to a missing item modifier | the pack fails to load |
| an item that does not exist in 26.3 | the WHOLE table is rejected |

**The gate:** `scripts/load_test.py <staging pack>`. The game refuses an old shape at load, so a written table is not done
until the pack loads with no error line.

## Elite gear sets

A set that reads as one:
- **Material:** leather, dyed in the faction's colours.
- **Enchanted:** the item carries enchantments.
- **Attuned:** every piece carries `custom_data` with a set id and its slot, for example
  `{<ns>_set:"frost_elite",slot:"head"}`.
- **Unique ids:** each piece has its own `attribute_modifiers` with a unique namespaced `id` per slot. Two pieces with the
  same id replace each other's modifier instead of stacking.

What attunement means, and what the full-set bonus does, is up to the pack. The usual approach is a slow scan:
`execute as @a if items entity @s armor.head *[custom_data~{<ns>_set:"x"}] ...`, scheduled, never per tick.

## Rules

- **The name** is `custom_name`, with `"italic": false`. Without it the name shows in italics.
- **Lore** is a list of text components, each with `"italic": false`.
- **Boss loot** drops at the boss's last loaded position (`execute at <pos> run loot spawn ~ ~1 ~ loot <ns>:entities/<id>`),
  only on a real death. See `function_patterns.md`.
- **Books in loot** are `set_components` with `minecraft:written_book_content`.
- **Containers** in a structure template need their `LootTable` set. A container with none is a finding, not a detail.
