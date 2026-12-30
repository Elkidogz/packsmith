"""The labyrinth under the ice castle: maze graphs per basement tile, and the 4x4 cell interiors.

The maze logic is ported from an earlier runtime maze pack: a randomised
backtracker that picks among open directions by reservoir sampling, a straight-run bias, and braiding (a share
of dead ends opened into loops so wall-following fails). Here it runs offline, once per (tile, layout), because
the castle is worldgen: the jigsaw then picks one of each tile's layouts, and one interior per cell, at random.

Connectivity by construction : every layout of a tile is a spanning tree (plus braids) over ALL
of that tile's cells, and the seam openings between tiles are fixed for every layout - so any mix of layouts is
connected whenever the tile graph through those openings is. gen.py checks it anyway.
"""
import random

N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def tile_maze(cells, rooms, seed, straight=0.45, braid=0.15):
    """cells: set of (a, b) cell indices in one tile; rooms: list of sets of cells that are one open room each.
    Returns the set of open internal walls as frozenset({c1, c2}) pairs (walls inside a room are open too)."""
    rng = random.Random(seed)
    node = {}                                    # cell -> node id (a room's cells share one node)
    for i, rm in enumerate(rooms):
        for c in rm:
            node[c] = ("room", i)
    for c in cells:
        node.setdefault(c, c)
    opened = set()
    for rm in rooms:                             # a room is open inside
        for c in rm:
            for dx, dz in N4:
                n = (c[0] + dx, c[1] + dz)
                if n in rm:
                    opened.add(frozenset((c, n)))
    members = {}
    for c, nd in node.items():
        members.setdefault(nd, []).append(c)
    start = min(cells)
    seen = {node[start]}
    stack = [(start, None)]
    while stack:
        cur, last = stack[-1]
        cand, ndir = [], 0
        straight_ok = None
        for c in members[node[cur]]:             # a room grows from any of its cells
            for d in N4:
                n = (c[0] + d[0], c[1] + d[1])
                if n in cells and node[n] not in seen:
                    ndir += 1
                    if rng.random() < 1.0 / ndir:   # reservoir: each open direction equally likely
                        cand = [(c, n, d)]
                    if d == last and c == cur:
                        straight_ok = (c, n, d)
        if not ndir:
            stack.pop()
            continue
        if straight_ok and rng.random() < straight:     # straight-run bias, only onto a still-open direction
            c, n, d = straight_ok
        else:
            c, n, d = cand[0]
        opened.add(frozenset((c, n)))
        seen.add(node[n])
        stack.append((n, d))
    missing = {node[c] for c in cells} - seen
    assert not missing, f"tile maze left {len(missing)} node(s) unreached"
    deg = {c: 0 for c in cells}
    for w in opened:
        for c in w:
            deg[c] += 1
    for c in sorted(cells):                      # braid: open a closed wall at some dead ends
        if deg[c] == 1 and node[c] == c and rng.random() < braid:
            options = [(c[0] + dx, c[1] + dz) for dx, dz in N4]
            options = [n for n in options if n in cells and frozenset((c, n)) not in opened]
            if options:
                n = options[rng.randrange(len(options))]
                opened.add(frozenset((c, n)))
                deg[c] += 1
                deg[n] += 1
    return opened


def dead_ends(cells, rooms, opened):
    inroom = set().union(*rooms) if rooms else set()
    deg = {c: 0 for c in cells}
    for w in opened:
        for c in w:
            if c in deg:
                deg[c] += 1
    return sorted(c for c in cells if deg[c] == 1 and c not in inroom)


# ---------------------------------------------------------------- cell interiors (4 x 4 footprint)
# Local frame of an interior piece: x, z in 0..3 (the cell's interior), y 0..6 = model y MAZE_F-3 .. MAZE_F+3:
# y0..2 under the floor, y3 the floor, y4..6 the 3-high corridor. The jigsaw sits at (0, 4, 0). Keys are block
# names the generator maps to palette ids; AIR cells are written so a variant always clears its own space.
# low corridors; one variant is powdered snow piles with holes hidden in them.
def _air():
    return {(x, y, z): "air" for x in range(4) for z in range(4) for y in (4, 5, 6)}


_TIPS = ((0, 6, 3), (3, 6, 0), (2, 6, 1), (1, 6, 3))


def _variant(fn):
    v = _air()
    fn(v)
    # every interior gets two
    # icicle tips in its top course (above head height), where the variant left the ceiling clear
    n = 0
    for c in _TIPS:
        if n < 2 and v.get(c) == "air":
            v[c] = "icicle_tip"
            n += 1
    return v


VARIANTS = []          # (name, cells, rotations, weights by band 0..4)


def variant(name, rotate, weights):
    def deco(fn):
        VARIANTS.append((name, _variant(fn), rotate, weights))
        return fn
    return deco


@variant("bare", False, (6, 6, 6, 6, 6))
def _bare(v):
    pass


@variant("lantern", False, (8, 5, 3, 1, 0.5))         # light thins out with depth (mazes )
def _lantern(v):
    v[(1, 6, 1)] = "soul_lantern_hanging"


@variant("pillar", False, (2, 2, 2, 2, 2))
def _pillar(v):
    for y in (4, 5, 6):
        v[(1, y, 1)] = v[(2, y, 1)] = v[(1, y, 2)] = v[(2, y, 2)] = "quartz_pillar"


@variant("corner posts", False, (2, 2, 2, 2, 2))
def _posts(v):
    for x, z in ((0, 0), (3, 0), (0, 3), (3, 3)):
        for y in (4, 5, 6):
            v[(x, y, z)] = "quartz_pillar"


@variant("remains", True, (1, 2, 3, 3, 3))
def _remains(v):
    v[(0, 4, 0)] = "bone_block"
    v[(1, 4, 0)] = "skeleton_skull"


@variant("cobwebs", True, (1, 2, 3, 4, 4))
def _cobwebs(v):
    v[(0, 6, 0)] = v[(1, 6, 0)] = v[(0, 6, 1)] = "cobweb"


@variant("icicles", True, (2, 2, 3, 3, 3))
def _icicles(v):
    v[(1, 6, 1)] = v[(2, 6, 2)] = "icicle_tip"


@variant("powder pile", False, (5, 5, 5, 5, 5))   # common
def _pile(v):
    for x, z in ((1, 1), (2, 1), (1, 2), (2, 2)):
        v[(x, 3, z)] = "powder_snow"                  # — see docs/TC/records//tc_record.html: flush - the floor itself, no mound


@variant("powder pile, hidden hole", False, (3, 3, 4, 4, 4))
def _hole(v):
    for x, z in ((1, 1), (2, 1), (1, 2), (2, 2)):
        for y in (3, 2, 1):                           # flush like the one above, but 3 deep
            v[(x, y, z)] = "powder_snow"              # ...but the floor under it is gone, 3 deep


@variant("brittle pit", False, (3, 3, 4, 4, 4))
def _pit(v):
    for x, z in ((1, 1), (2, 1), (1, 2), (2, 2)):
        v[(x, 3, z)] = "brittle"
        # (no snow layer here - some maze cells are lit past snow's melt light; measured by the gate)
        for y in (2, 1):
            v[(x, y, z)] = "powder_snow"


@variant("spike", True, (0.5, 1, 2, 2, 3))
def _spike(v):
    v[(0, 4, 3)] = "spike"


@variant("snow drift", True, (2, 2, 1, 1, 1))
def _drift(v):
    # a mound of snow blocks - snow LAYERS melt at block light 12+ and an interior cannot know whether
    # it lands beside a route lamp (three melted in the test world)
    v[(0, 4, 0)] = v[(0, 4, 1)] = "snow_block"    # (1,4,0) left clear - it covered a dead-end niche's face


@variant("ice crystal", True, (1, 2, 2, 2, 1))
def _crystal(v):
    v[(0, 4, 0)] = v[(0, 5, 0)] = "blue_ice"
    v[(0, 6, 0)] = "soul_lantern_hanging"


def rotate_cells(cells, k):
    """Rotate a variant's cells k quarter turns about the 4x4 centre. The aligned joint gives an interior its
    parent's rotation (the whole castle's), so the variety comes from these pre-rotated copies (comment)."""
    out = {}
    for (x, y, z), b in cells.items():
        for _ in range(k):
            x, z = 3 - z, x
        out[(x, y, z)] = b
    return out


def all_variants():
    """[(id, cells, weights)] with rotated copies; ids are stable template names."""
    out = []
    for name, cells, rot, w in VARIANTS:
        slug = name.replace(", ", "_").replace(" ", "_")
        seen = {}
        for k in (range(4) if rot else (0,)):
            rc = rotate_cells(cells, k)
            if rc in seen.values():              # a symmetric variant's repeat turn is not a variant
                continue
            seen[k] = rc
        # (round 2): the kind's weight is shared by its distinct turns, so a rotating kind is
        # drawn as often as its declared weight says (each copy carried the whole weight: 4x, icicles 2x)
        for k, rc in seen.items():
            out.append((f"{slug}_r{k}" if rot else slug, rc, tuple(x / len(seen) for x in w)))
    return out


# walkability in one cell, for the LOCAL rule: every variant keeps its four side openings joined
WALK_THROUGH = {"air", "cobweb", "powder_snow", "soul_lantern_hanging", "icicle_tip"}


def local_check(cells):
    """True when, with the floor intact except where the variant removes or replaces it, the cells a player can
    stand in (feet y4 and head y5 passable, floor y3 present and not a trap) join all four sides of the 4x4."""
    def blk(x, y, z):
        return cells.get((x, y, z), "floor" if y == 3 else ("air" if y > 3 else "solid"))
    stand = set()
    for x in range(4):
        for z in range(4):
            feet, head, floor = blk(x, 4, z), blk(x, 5, z), blk(x, 3, z)
            if feet == "powder_snow" and blk(x, 3, z) == "powder_snow":
                continue                                          # a hidden hole is a trap, not a path
            if feet in WALK_THROUGH and head in WALK_THROUGH and floor not in ("brittle", "powder_snow", "air"):
                stand.add((x, z))
    if not stand:
        return False
    start = next(iter(stand))
    seen, todo = {start}, [start]
    while todo:
        x, z = todo.pop()
        for dx, dz in N4:
            n = (x + dx, z + dz)
            if n in stand and n not in seen:
                seen.add(n)
                todo.append(n)
    sides = [{(0, z) for z in range(4)}, {(3, z) for z in range(4)}, {(x, 0) for x in range(4)}, {(x, 3) for x in range(4)}]
    return seen == stand and all(s & seen for s in sides)
