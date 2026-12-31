---
name: dp-design
description: "The design phase for a Minecraft datapack, before any builder runs - documented research in the pack's research/ folder (saved images and documents, findings.md), a 'what is special?' gate that sends a generic plan back to research, a features pass, the palette and feel, sketches, renders, and a closing 'what am I missing that I could add?'. Use when starting any new pack, structure, village, dungeon or biome, when a pack reads plain or generic, and before a release."
---

# dp-design: no generic packs

Test gates check that a pack works, not that it has character. This phase is where the character comes from, and it runs
**before any builder agent**, in the order below. The story, if there is one, comes first and is the user's. At the release
level `dp_test.py` checks that each step left its file.

## 1. Research, documented

Read `${CLAUDE_PLUGIN_ROOT}/references/build_lessons.md` first. When the design puts structures into terrain, its section 14
(place by design, not by slot) is part of this phase: footprints measured, sites surveyed, a to-scale plan drawn first.

Everything lives in `<pack>/research/`. It is private reference material and **never ships**.

- **Look at real images: research means looking.** If you have a browser, open real buildings, art and builds, look at about 20,
  and keep the best in `research/refs/` with their source in `SOURCES.md`. Search titles and snippets alone are not research.
- Dispatch `inspiration-researcher` with the brief. It returns links, ideas and a **save list**. Show the user the list, and
  once they agree to the download, write it to `research/refs.json` and run
  `python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/save_refs.py" research/refs.json <pack>`.
  It saves images and PDFs only (https, size-capped, signatures checked) and writes `research/refs/SOURCES.md`.
- Write `research/findings.md`: what the references show (silhouettes, materials, room shapes, light, set pieces), what this pack
  takes from each, and what it deliberately does not. Credit each.

## 2. The plan, then the question: what is special?

Once the plan is written (theme, exterior, interiors, bosses, loot), answer in `design/SPECIAL.md`:

- **What is special about this place?** One thing a player will remember and describe to someone else. Not "it has towers" but "a
  keep cut into a glacier whose great hall is a frozen waterfall".
- **Is it loud, not generic?** Compare it with the vanilla structure nearest to it. If it could be that with a palette swap, it is
  generic.
- End with one line: `Verdict: special` or `Verdict: generic`.

**Generic goes back to research.** Write what is missing, dig deeper (other cultures' buildings, real places, ruins, art), and
answer again. Do not build a generic plan. Show the user `SPECIAL.md` with the plan.

## 3. Features

Read the dp-worldgen skill. List in `design/FEATURES.md` what grows, lies or forms in and around the place, and why: hay and pumpkins
at farms, its own trees, geodes near mines, rock outcrops, mushrooms, dripstone. `worldgen-builder` writes them. Also list the other
levers: custom mobs, music, books and lore objects, puzzles, trial keys, a boss, light. Custom crafting materials are possible too
(`${CLAUDE_PLUGIN_ROOT}/references/item_patterns.md`).

## 4. Palette, feel and look

`design/PALETTE.md`: the main, accent and detail blocks with the weathering mix; light sources and how light changes through the
place; the feel in a few words, and how each block choice serves it.

The same palette as data, `design/palette.json`, so it can be checked: roles (primary wall, secondary, trim, roof, accent, detail,
light, ground; 20 blocks or more), `allowed` utility blocks (chests, doors, redstone), `banned` blocks, and `colours`, a few named
swatches (`"tarred timber": "#3b2a1c"`). One file per faction or structure set, each with `templates` globs. Builders build only from
it, and once anything is built:

    python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/palette_census.py" check PACK.zip --palette design/palette.json

It FAILs on every block the palette does not name (templates, jigsaw final states, processor outputs), every template no palette
covers, and every main block whose colour is far from every swatch (that last check needs the `block_colours` setting). It does not
read blocks that functions or features place: look at those yourself. `palette_census.py init PACK.zip` starts a declaration from an
existing pack, and `show` lists every block and its share.

## 5. Sketches

`design/sketches/`: at least a plan, an elevation and a section, as SVG or PNG, at block scale with labelled rooms and heights. They
are for thinking about the shape before any template exists. Show them to the user.

## 6. Renders and the building gate

Save images of every build in `design/renders/`: the first template, then the assembled structure. Offer the user
MCVIEW, the 3D viewer made for this: they open https://elkonia.com/mcview/, drop the zip or the `.nbt` files on it (nothing is uploaded),
walk the build and save pictures from its menu. The preview images the scripts write and screenshots from the test world do too.

Every building file also goes through `python -I -X utf8 "${CLAUDE_PLUGIN_ROOT}/scripts/build_check.py" FILE ...` before the user sees
it: a way in, landings, stairs two wide, every storey reached, no low lanterns, no bare rooms, no unrailed drops. Run `set_compare.py`
on a set of buildings, so it is not one building recoloured. Fix a finding or waive it with a reason.

**Judge it from the ground.** Renders from above flatter a build. Look at it from 1.62 blocks up: the approach from each side, the
foot of each face, the main rooms. Walk one copy in the test world before you call a set done.

## 7. Before release: what am I missing that I could add?

`design/MISSING.md`: walk the place and list what could still be added, a set piece, a hidden room, a view, sound, a book, an interior
that is still plain. Do the worthwhile items and mark the rest as later.

## The record

| step | file | release row |
|---|---|---|
| 1 | `research/refs/` (3 or more files, named in `SOURCES.md`); `research/findings.md` | 16.research, 16.findings |
| 2 | `design/SPECIAL.md` with `Verdict: special` | 16.special |
| 4 | `design/PALETTE.md` | 16.palette |
| 5 | `design/sketches/` | 16.sketches |
| 6 | `design/renders/` | 16.renders |
| 7 | `design/MISSING.md` | 16.missing |
| the user | `design/APPROVAL.md`: their words on the design, `<name>, YYYY-MM-DD: "..."` | 16.approval |

The files prove the steps ran. Whether the result is any good is the user's call. Never write an approval they did not give.
