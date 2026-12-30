# Custom items: stripped spawn eggs

Source: Kieyocks Datapacks, "Datapacks will NEVER be the same" (youtube BBVUTwtOpnc), seen in Clay Right's
Matcha Flavored pack.

## The problem
A datapack cannot add items. Our custom items are vanilla items with `custom_data`, and **a recipe ingredient matches
the item id only**: on 26.3 an ingredient is an id, a `#tag` or a list of them. An ingredient written with
`components` does not load (measured: "List is too short: 0"). So a recipe that should take "the fire sigil" also
takes any plain item of that id, and a custom item can never be a distinct crafting material.

## The trick
Take a spawn egg (about 87 ids) and remove its mob data with `!minecraft:entity_data`. It spawns nothing, and its id
is one no player crafts with, so it works as a new material. Dress it with a name, a model and `custom_data` (so
functions can still tell items apart).

Recipe result (26.3, loads and crafts):
```json
"result": {"id": "minecraft:enderman_spawn_egg", "count": 1, "components": {
  "!minecraft:entity_data": {},
  "minecraft:custom_data": {"packsmith_item": "pink_gem"},
  "minecraft:item_model": "<ns>:pink_gem",
  "minecraft:item_name": {"text": "Pink Gem"}}}
```
A recipe that uses it: `"key": {"E": "minecraft:enderman_spawn_egg"}`.
Commands: `give @s minecraft:enderman_spawn_egg[!entity_data,custom_data={packsmith_item:"pink_gem"},item_name="Pink Gem"]`.
Loot tables: `set_components` with `"!minecraft:entity_data": {}`.

## Measured (26.3; enderman and sheep eggs only)

- A crafter crafted the gem from the recipe above, with every component kept.
- A crafter crafted a sword from two stripped enderman eggs and a stick. **Two real enderman eggs crafted it too.**
- A stripped sheep egg in a powered dispenser spawned no sheep; the egg was spat out.
- A stripped egg kept its components through a hopper into a chest. `item replace ... [!entity_data]` parses.
- **One bad recipe stops the whole server from starting** (recipes load as a registry on 26.3): a misspelt
  component in any recipe is fatal, not a skipped file. Load-test every recipe change.
- Not measured headless (check in the game): right-click on a block, a spawner, a player's crafting grid.

## Uses
- New crafting materials, and tools and armour on a material no vanilla item shares.
- Boss drops, keys and quest tokens that later recipes take as ingredients.
- Tokens a function detects (by `custom_data`) to place an entity or a structure.

## Caveats
- Right-click on a spawn egg is hard-coded: `consumable` and `blocks_attacks` do nothing on these. Not for food or
  shields.
- A real egg of the same id fits the same recipe (measured). Survival players cannot get spawn eggs, so this is a
  creative-mode gap only. Never use an egg whose real version a survival player can obtain in the pack.
- The look needs a resource-pack model for `item_model`. A model that does not exist shows the missing texture, and
  with no `item_model` the item looks like the spawn egg.
- A stripped egg does not stack with a real one (different components).

## Keep a list of the eggs you use
One egg id should be one item across all your packs, or two packs installed together share a recipe ingredient. Keep a
small table (egg id, pack, item) and check it before using an egg. Another author's pack can still use the same egg.
