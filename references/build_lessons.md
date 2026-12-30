# Build lessons: rules every builder follows

Each rule comes from a build that was looked at in the game and sent back, or that landed. Read this before planning or
building any structure, and before handing a build back.

## 1. Score against the architecture rubric
The 18 rules in `references/architecture_rubric.json`: proportions (compound L/T/U shapes, odd spans,
foundation/body/crown, 4-5 block storeys), depth (three planes, framed windows, grounding, bracing), roofs (+1 overhang
and trim, roof/wall contrast, consistent pitch, dormers and chimneys on planes over 7x7), texture (80/20 variation,
60-30-10 with 5-8 families, damp weathering low, 5-10% stair/slab/wall substitution), environment (no bare torches, 2-3
wide curving paths). A pass is 85.
- For buildings, `python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/rubric_score.py" <staging or zip> --top 15` lists the
  lowest-scoring templates to look at in a render first. It is an approximate report on raw templates: no processors, no
  ground (DEPTH_03 is not scored). A score is never "done" on its own (rule 8).

## 2. Never regress an approved design
A rebuild on a new engine can lose the walls and the density of the version the user approved, and nobody notices until
the two are side by side.
- Before any install, render the new build and the last version the user saw from the same angle. Lost walls, buildings,
  density or silhouette: stop and say so; do not install.

## 3. Build from saved templates, never one function-stamped build
- Every structure is saved, reusable templates (wall segment, tower, gate, arch, stair tower, house) placed by the pack's
  jigsaw. A function may place a jigsaw (`place jigsaw`), never stamp a whole town.

## 4. Measure a real build before generating in its style
Hand-made buildings measured for this rule had 11-18% stairs, about 17-33% partial blocks and 30-170 block states; the
first generated ones had 0% stairs and 10-30 states, and read as plain.
- When a piece is "in the style of" something the user built, read that build block by block from a copy of the world
  (`scripts/capture_build.py`), measure stairs %, partial %, states and palette shares, and build to those numbers.

## 5. Briefs carry the standing decisions; special pieces keep their share
- Quote what the user already decided for a faction or area in every brief that touches it.
- A system-wide pass (layouts, modules, roofs) gets a check that each faction's special pieces keep their share.
- New modules are ADDED to the pools as variants; nothing shipped is removed without the user's word.

## 6. Gate the whole output first
- When a defect class appears, write one check over every template, list every hit, fix them all, then one build and one
  test. Not a fix, a build and a test per source file.

## 7. Look near, far, from every side, inside, and beside its neighbours
A keep can be striking from a distance and fail up close; a landmark approved on its own can be absurdly out of scale
beside the houses.
- Picture every .nbt. Judge a landmark at eye level and from inside every floor. Give towns 3 or more tower heights.
- A special build is bigger in USE (a real function, fully furnished), not in scale. Review it rendered with its
  neighbours, and cap its size against the ordinary buildings. Small features (a bridge over a stream) stay small.

## 8. Done means detailed
- Done = built + detailed + looked at. Wall depth (buttresses, insets, string courses, jetties, window reveals), street
  level (kerbs, steps, benches, lamps, carts, stalls, planters, vines), weathering where it really happens, composed set
  pieces and framed views. A build whose checks are all green is not done for that reason.

## 9. Interiors are half the work
- Straight or U/L flights 2-3 wide with a landing at each turn; patterned floors; wall columns and arched ceilings; every
  room furnished for its use.

## 10. What earns top marks
A clear theme, a reference image, a measured real build, and a REVEAL: a small odd gatehouse, then a vast cavern town
behind it. Lit, walkable, with a top a player can reach. Glazed or bright blocks rather than muddy plain terracotta.
- When the user gives detailed points, build every one literally, then push the showpiece further. Design for a moment of
  surprise rather than a bigger box.

## 11. Farms come from the designer's schematic
Rebuilding a complex farm from notes fails far more often than converting its schematic.
- Look for "schematic", "litematic" or "world download" first, check its licence, and ask the user to approve the download
  (name, source, size). Convert block-exact, apply the version's fixes (Count -> count, boat ids, saved redstone state,
  clock kicks), and bench it long.

## 12. Structure finish
- Pillar the ENTIRE perimeter of anything that can float down to the ground, and post-process the pillars.
- Roads bend; a bend need not be 90 degrees.
- Plan post-processing per pack so it looks special; mix in a few mossy bricks, mossy cobblestone, mud bricks, packed mud,
  coarse dirt, rooted dirt and dirt paths.
- Interior and exterior components have variants, so buildings are assembled, not static.

## 13. Test runs touch nothing outside scratch
- Proofs run in a scratch folder only: no browser, no remote repository, and nothing installed into the user's worlds.

## 14. Place by design, not by slot
Before placing anything into terrain:
1. **Measure each structure's real footprint and height.** Jigsaws vary: place 3 seeds on a scratch flat world and read the
   heightmaps.
2. **Survey the land.** Flat areas from the heightmap with their size, height, water, views and approach; hill spots with a
   real drop. A site list is a draft: move sites, don't force them.
3. **Fit the size to the site.** Try the smaller or bigger variant (village or town) before forcing one in.
4. **Use the high ground that is there.** Move a hill castle to a natural crag or terrace; never raise a mound.
5. **Place by meaning.** Castle town at the castle's foot, the threat across the valley, roads between them, sightlines.
6. **Aim the footprint, not the /place point.** A jigsaw does not spread evenly round its start. Its layout is fixed by
   world seed and position: the same point gives the same layout; move the point for another one.
7. **/place structure takes the GENERATOR's height**, not the terrain you built. On a flat world set the flat layers to the
   site's ground for that placement, and strip a pack's overworld and noise overrides and structure_sets first, or new
   chunks grow its terrain.
8. **Draw the plan top-down, footprints to scale, before placing; then walk every edge in game.** A height probe at a few
   points misses overhangs and stilts.
9. **Good enough is good enough.** Learn the method from each attempt; don't chase every flaw.

## 15. What a player finds walking a building
`scripts/build_check.py` runs on every building file before it is pasted or shown. Fix a finding in the model; waive one
only with a count and a reason (`--allow edge:4=open quay`), and tell the user about it. Its docstring lists the kinds:
entry, reach, one_door, stray_door, landing, headroom, narrow, upstairs, lantern, tree, chair, sparse, edge, blocked.

No script sees these. Look at the render for each one:
- **It reads as the culture.** Put the render beside the reference photos before showing it.
- **A variety is a different building.** Change the plan, the height and the roof, not the colour. Run
  `scripts/set_compare.py` on the set first (section 17), then look at its sheet.
- **A capital's buildings are big,** between a village house and the great landmark.
- **Walls have depth:** piers, ledges, a cornice, window boxes.
- **Railings are one material everywhere.** Not bars here and nothing there.
- **Chandeliers, not single hanging lanterns,** in a hall.
- **Water never cuts the floor.** Cover it with a grate or glass, light it from below, put fish in it.
- **Gardens face the centre,** not all the same way.
- **What a capture or a jigsaw left out shows as holes** in floors and doorways: count the air in the ground layers.

## 16. What makes a whole city land
- **One model on the real land.** Copy the coast, hills and bay and lay the city over them, so the roofs climb a real
  slope. Paste it whole: the user walks a city, not a district.
- **A plan with a centre:** a wall, a market in the middle, straight main roads, ring roads.
- **The user's own builds first.** They stand round the centre and repeat through the town; the rest is matched to them.
- **Dense and green:** a garden, trees or a pool on every open lot. No bare ground.
- **Lit at night, and people** with beds near their work.

## 17. Roads, harbours, landmarks, and one sample first

| What goes wrong | Rule |
|---|---|
| Posts, water or trunks in the road | Nothing stands in the walking space, 3 clear above it. A road rises half a block at a time; where the ground climbs a block a block, stairs facing up the road. A canal runs beside a road, never down it |
| Shade cut back with the trunks | Clear only what stands in the way; leaves above head height stay |
| Blank retaining walls | A pad or cut face over 3 high gets piers, recessed panels and a cap |
| No door where the road arrives | A landmark's door faces the road that leads to it. Render it from that road at eye level, not only from the corners |
| A building silently missing | The build prints every stock file it skipped, and why; read that list before pasting |
| A harbour no ship can enter | Water joins the sea to every berth, wide and deep enough for the tallest hull, with no road or wall across it; then sail a boat in and out |
| A door that opens into water | A building beside water keeps a quay or a street door on land |

After a copy into a world, `scripts/world_check.py` looks at the world itself: floating posts, slits, thin ground, water
standing above the sea, roads that end in a step.

**A set is not one building recoloured.** Before the user sees a set of whole buildings:
`python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/set_compare.py" FILE FILE ... --sheet OUT.png`. COPY = the same building
recoloured, turned or scaled; SET TOO ALIKE = one plan with the settings changed. It cannot see roofs or rooms, so look at
the sheet as well.

**One sample first.** A big feature that crosses the view, or repeats along every road, is built ONCE in a test world for
the user to stand under before the rest is made.

**A fix is compared with the version the user approved,** not only with the fault it cures (section 2).
