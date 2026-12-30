# How vanilla jigsaw structures get their variety (26.3)

Source: the `vanilla_reports` setting's folder/data/minecraft/worldgen/`. "Chains to" is inferred from pool names,
because the .nbt templates (where the jigsaw targets live) are not in those reports. These are the techniques the
procedural Nether castle copies.

## Layout variety: one start pick decides the whole plan
- **bastion:** `bastion/starts` holds 4 empty "air" start pieces at weight 1. Each one points only into its own pool
  tree (units, hoglin stable, treasure, bridge). Size 6, max_distance 80, a fixed y of 33.
- **ancient city:** `city_center` has 3 variants. `start_jigsaw_name` anchors the start on a named jigsaw. Size 7, max_distance 116.
- **trial chambers:** size 20, max_distance 116. The `hallway` pool holds 8 chambers at weight 150 and about 21 connectors at
  weight 1. Jigsaw tries elements in a shuffled list where each element appears `weight` times, so in practice a
  chamber is tried first and a corridor only when no chamber fits.

## Room variety: a room assembled from parts
Trial chamber rooms are built from 10-21 part slots (centre, slices, quadrants) at weights 1-5, plus 3 fixed centre variants.

## Optional add-ons and decor: empty weight is a feature
- **Add-on pools** leave a slot empty 50-73% of the time (empty weight 8 of 14, 8 of 11, 6 of 12).
- **Decor pools:** empty 22 of 45; the common item at weight 10, rare items at weight 1; colour sets at weight 3 with one rare
  colour at weight 1.

## Weathering: ordered random_block_match rules (first match wins)
- **bastion_generic:**
  - polished_blackstone_bricks to cracked, 0.3;
  - gold_block to cracked, 0.3;
  - gilded_blackstone to blackstone, 0.5;
  - blackstone to gilded, 0.01;
  - blackstone to air, 0.0001.
- **high_wall:** bricks to air 0.01, to cracked 0.5, to blackstone 0.3.
- **roof:** to cracked 0.3, to air 0.15, to blackstone 0.3.
- **high_rampart:** `axis_aligned_linear_pos` (max 0.05 over 100 blocks), so decay grows with distance.
- **Copper bulbs:** the 0.1 / 0.333 / 0.5 chain gives an even 4-way split.
- **ancient city:** block_rot at integrity 0.95, plus the crack and lantern rules.
- **Always add** protected_blocks `#features_cannot_replace`.

## Mobs and spawners: alias pools picked once per structure
- **trial chambers:** spawner connectors target alias pools such as `spawner/contents/<type>` that exist only in
  `pool_aliases`.
  - `random` binds one mob for each type: melee is zombie, husk or spider.
  - `random_group` binds linked aliases together: ranged and slow_ranged are both skeleton, both stray, or both poison
    skeleton. So one chamber complex has one consistent mob theme.
- **bastion mob placeholder pools:**
  - piglin: melee 1, sword 4, crossbow 4, empty 1;
  - hoglin: 2 to 1 empty.

## Loot
- Placeholder pools such as `blocks/gold`: air 3 to gold 1.
- Tiered tables: common, rare, unique, ominous.
- A vault pool and an ominous-vault pool.

## Mazes from jigsaw
The trial chamber hallway graph is the vanilla maze:
- **Branching:** connectors carry several jigsaws, so branches multiply.
- **Junctions:** the heavy-weight chambers become the junction rooms.
- **Dead ends:** when a piece fails to fit, or the depth (20) or distance (116) limit is reached, the fallback pool
  (rubble caps) closes the opening.
- **Random terminators:** empty-weighted add-on pools end branches at random.
