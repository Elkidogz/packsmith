# Castle research, as used by the Nether castle generator

Gathered by the `inspiration-researcher` agent. It returned links only and nothing was downloaded. Each entry is tagged by how far it was checked:
- **[read]**: the agent opened and read the page.
- **[snippet]**: the agent saw only a search snippet.

Each number is tagged by where it came from:
- **[S]**: a source states it.
- **[D]**: derived or proposed, and to be tested in the game.

There is a gap: free sources almost never give tower height-to-diameter ratios or tower spacing. The next places
to look are Cadw guidebooks, the French Base Mérimée and Viollet-le-Duc's *Dictionnaire raisonné*.

## Composition, with image references

The pages below all carry photographs and plans and serve as the visual reference board.

| source | taken |
|---|---|
| [Concentric castle](https://en.wikipedia.org/wiki/Concentric_castle) [read] | The outer ring is lower than the inner, so the inner can shoot over it. Gates are offset. |
| [Beaumaris](https://worldhistory.org/Beaumaris_Castle) [snippet] and the [Cadw listing](https://cadwpublic-api.azurewebsites.net/reports/listedbuilding/FullReport?id=5574) [snippet] | Round corner towers plus 2–3 D-towers per side; a ward of about 18 m between the rings; an inner wall about 11 m high [S, secondary] |
| [Pierrefonds](https://fr.wikipedia.org/wiki/Château_de_Pierrefonds) [read] | An irregular quadrilateral with 8 towers. The donjon towers are 15.5–16 across, the others 10–12. A two-tier wall-walk joins the tower tops, and logis wings line the inner faces [S]. |
| [Neuschwanstein](https://en.wikipedia.org/wiki/Neuschwanstein_Castle) [read] | Towers of 45 and 65 m against a planned keep of 90 m, giving the 0.5–0.7 secondary-tower ratio [S] |
| [Chambord](https://en.wikipedia.org/wiki/Château_de_Chambord) [read] | A symmetric plan with an asymmetric roofscape: 11 tower-cap types and 3 chimney types, with a lantern at the peak [S] |
| [Hohenzollern](https://en.wikipedia.org/wiki/Hohenzollern_Castle) [read] | A drawbridged gate leads into a zwinger with four turns, then an upper gate [S] |
| [Eltz](https://en.wikipedia.org/wiki/Eltz_Castle) [read] | Towers of up to 8 storeys at 4–5 m each, packed densely [S] |
| [Motte-and-bailey](https://en.wikipedia.org/wiki/Motte-and-bailey_castle) [read] | The keep stands on a raised mound, with the bailey courtyard beside it |
| [Barbican](https://en.wikipedia.org/wiki/Barbican) and [Gatehouse](https://en.wikipedia.org/wiki/Gatehouse) [read] | The approach runs bridge, barbican, neck, gatehouse. The gatehouse has a portcullis, murder holes and flanking towers. |
| [Castell Coch](https://cadw.gov.wales/more-about-castell-coch) [snippet] | Conical roofs are partly a 19th-century invention, used for drama |
| [Glenbuchat](https://historicenvironment.scot/visit-a-place/places/glenbuchat-castle) [snippet] | A Z-plan: corner towers sit at diagonally opposite corners |

## Detail vocabulary

The sources for the detail rules are:
- [Machicolation](https://en.wikipedia.org/wiki/Machicolation)
- [Corbel](https://en.wikipedia.org/wiki/Corbel)
- [Bartizan](https://en.wikipedia.org/wiki/Bartizan)
- [Arrow loop](https://en.wikipedia.org/wiki/Arrow_loop)
- [Buttress](https://en.wikipedia.org/wiki/Buttress)
- [Gothic architecture](https://en.wikipedia.org/wiki/Gothic_architecture)
- [Conical roof](https://en.wikipedia.org/wiki/Conical_roof)
- [Curtain wall](https://en.wikipedia.org/wiki/Curtain_wall_(fortification))

All of these were read.

The rules taken from them:
- **Machicolation.** It runs the full wall-head in France, but in England only over gates. The corbel table has
  3–4 courses.
- **Slits and bartizans.** Slits have a splayed inner embrasure. Bartizans sit on stepped corbels at the
  corners.
- **Buttresses.** Clasping buttresses go at joins and diagonal ones at corners. Flyers are for the hall and the
  chapel only.
- **Bays.** A bay is a lancet between pinnacled buttresses, with a rose window on the gable end.
- **Cones.** A cone either sits on the wall with an eave, or stands back behind a crenellated platform.

## Minecraft build technique

The sources are a set of Minecraft wiki tutorials and three building guides:
- [Roof construction](https://wiki.ronlab.site/content/minecraftwiki_en_all_maxi_2025-11/Tutorial%3ARoof_construction_guidelines)
- [Curved and helm roofs](https://minecraft.wiki/w/Tutorial:Curved_roofs)
- [Shapes](https://minecraft.wiki/w/Tutorial:Creating_shapes), snippet only
- [Adding beauty](https://minecraft.wiki/w/Tutorial:Adding_beauty_to_constructions)
- [Walls and buttresses](https://minecraft.wiki/w/Tutorial:Walls_and_buttresses)
- [Westeroscraft gradients](https://westeroscraft.com/docs/building/fundamentals/gradients) and its
  [exteriors](https://westeroscraft.com/docs/building/fundamentals/exteriors) and
  [interiors](https://westeroscraft.com/docs/building/fundamentals/interiors)
- [Conquest Reforged gradients](https://www.conquestreforged.com/guides/gradients)

The rules taken from them:
- **Pitch.** 2:1 gives 63.4° (stairs give 45°). A section's rise should stay within 5–7. A slab underlay under
  stair rings avoids gaps.
- **Room sizes.** A hall is 10–12 high or more, corridors 3 wide by 4 high, chambers 4–5 high and solars 5–6.
  Coving is used only above 6.
- **Wall features.** Use 1–4 per room and keep them consistent. Keep the darker tone below the band.
- **Depth.** Depth must come from structure: a buttress, a corbel or a sill. Every roof needs an eave.
  Foundations go down to the ground or the lava.
- **Gradients.** Use clustered gradients around damage seeds, not uniform noise. Put a stain strip under each
  window and a lighter ring round each arch.
- **Lighting.** Torches only as braziers. Lanterns and fireplaces light the rooms.

## Nether adaptation

The sources are the Minecraft wiki pages for the
[Bastion remnant](https://minecraft.wiki/w/Bastion_Remnant), the
[Nether fortress](https://minecraft.wiki/w/Nether_Fortress), [Light](https://minecraft.wiki/w/Light) and
[Blackstone](https://minecraft.wiki/w/Blackstone). All were read.

The rules taken from them:
- **The bastion's palette.** The base is blackstone and the field polished blackstone bricks. Basalt, cracked,
  chiseled and gilded blocks are accents at 2–4%. Lanterns are used throughout.
- **The fortress's windows.** These are 1×2 with nether-brick fences as panes, which makes them the cheapest
  lancet.
- **Light levels.**
  - Lantern, shroomlight and glowstone: 15.
  - Soul lantern, soul fire and crying obsidian: 10.
  - Magma: 3.
  - Candles: 3, 6, 9 or 12, by count.

  The 5-level gap is why soul light reads as dim. That gap is the basis of the two zones: warm in the lived-in
  parts, soul in the crypt, the chapel and the maze.

## Procedural method

The sources:
- Müller et al. 2006, *CGA shape* ([pdf](https://course.ccs.neu.edu/cs5150f13/readings/muller_buildings.pdf),
  snippet only)
- [Instant Architecture](https://www.cg.tuwien.ac.at/research/vr/instantarchitecture/instant_architecture.pdf),
  snippet only
- [SIGI](https://arxiv.org/abs/2109.10217v1), abstract only
- [WaveFunctionCollapse](https://github.com/mxgmn/WaveFunctionCollapse), read
- [marian42 WFC city](https://marian42.de/article/wfc/), read
- [Townscaper](https://gamedeveloper.com/blogs/how-townscaper-works-a-story-four-games-in-the-making), read
- [Trinity WFC-for-Minecraft thesis](https://digitalcommons.trinity.edu/compsci_honors/69), read
- [GDMC](https://ar5iv.arxiv.org/html/1803.09853), read

What was taken from them:
- **Pass order.** Build the mass first, then storeys, bays and trim. Decoration runs as a separate pass after
  the structure (Townscaper).
- **Repeat-split.** This gives a window and buttress rhythm that fits any wall length.
- **WFC.** WFC is too slow and fails too often to be the top-level generator for Minecraft, so use it only
  locally.
- **Growth.** L-system growth does not suit buildings.
- **History.** Make history visible: older parts lower and cruder.
- **Module count.** Cap the number of modules, or the castle stops reading as a castle (the
  [Blender castle generator](https://vimeo.com/391945236) is the warning example).

## Mood only, never recreated

The [Slade gothic cathedral](https://thomas-slade.squarespace.com/other-work/2017/4/11/minecraft-architecture-gothic-cathedral)
and the [Sportskeeda cathedral roundup](https://www.sportskeeda.com/minecraft/best-minecraft-cathedral-builds) are
used for verticality and silhouette only.
