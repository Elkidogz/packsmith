"""The building gate: the faults a player finds walking a building, checked first.

Run it on every building file before it is pasted or handed over.

    python -I -X utf8 build_check.py FILE [FILE ...]          .litematic, .schem or structure .nbt
        --ground-y N        layer of the ground outside, printed with the result; default: the best fit of 0, 1 and -1
                            (a piece with a cellar needs it: the row of its street jigsaw)
        --piece             one room or a jigsaw piece: the rules that need a whole building are SKIPPED
        --nowalk A,B        block names never walked on (domes: --nowalk oxidized)
        --plain A,B [--plain-max 0.62]    taste: share of the outside that may be these bare blocks
        --banners A,B       taste: enough banners for the size, only in these colours
        --allow KIND:N=REASON    accept up to N findings of one kind; each is still printed as WAIVED
        --detail  --json

From a build script: fails, info = check(cells, size) with cells {(x, y, z): "minecraft:id[props]"}, size (w, h, d);
write no file for a model with a finding.

  empty       no floor under a roof that anyone can get to (a sealed hut, a shell, a misread file)
  reach       a door or a bed nobody can walk to from outside, on any floor or in a cellar (a pot before the door, a block
              over the ladder, a door onto water)
  entry       ground-floor rooms not reachable on foot from outside ("doesn't have an entrance")
  one_door    a big building with a single way in ("one shitty door into a whole area")
  stray_door  a door with no floor on one side ("a door that I don't even know what it's doing")
  landing     a flight whose top or bottom step has no floor beyond it ("landing that isn't there")
  headroom    a step with a block in the 2 cells over it
  narrow      a flight 1 block wide in a big building ("need to be two across. Not just one block")
  upstairs    a storey no stair, ladder or ramp reaches ("no way to the second floor")
  lantern     one on a chain with under 3 clear blocks below it ("chains ... going down too low"), one on a ceiling
              with under 2, or one standing in the middle of the floor ("copper lantern on the ground")
  tree        a tree's leaves or trunk under a roof ("tree branches and leaves inside of areas")
  chair       a stair seat with its back to the table ("stairs backwards around tables")
  sparse      a room with much floor and almost nothing in it ("this section here doesn't have anything")
  edge        a walkway beside a drop of 3+ with no railing ("a walkway that literally just ends")
  blocked     furniture in the way of a doorway or arch ("chairs that are blocking the walkway")
What no script sees (does it read as the culture, is it a real variety, have the walls depth): references/build_lessons.md.

Exit: 0 every file passes, 1 findings, 2 a file that cannot be read or bad options, 3 passed only with waivers."""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

DIRV = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
SIDES = ((1, 0), (-1, 0), (0, 1), (0, -1))
BIG = 150                                       # ground-floor cells from which a building needs 2 ways in and wide stairs
WHOLE = ("reach", "entry", "one_door", "upstairs", "edge", "narrow")               # rules that need a whole building
KINDS = ("empty", "reach", "entry", "one_door", "stray_door", "landing", "headroom", "narrow", "upstairs", "lantern", "tree",
         "chair", "sparse", "edge", "blocked", "plain", "banners")

PASS = ("_door", "carpet", "button", "_banner", "torch", "lantern", "chain", "flower", "short_grass", "tall_grass",
        "_sign", "fern", "_pressure_plate", "rail", "vine", "lever", "candle", "sapling", "dead_bush", "snow",
        "ladder", "scaffolding")
FURN = ("bed", "barrel", "chest", "pot", "carpet", "crafting", "furnace", "smoker", "loom", "fletching", "cauldron",
        "hay", "lectern", "bookshelf", "campfire", "lantern", "anvil", "stonecutter", "grindstone", "table", "scaffold",
        "terracotta", "azalea", "_stairs", "_slab", "fence", "banner", "candle", "composter", "brewing", "enchanting",
        "jukebox", "note_block", "armor", "barrier", "shelf", "beehive", "bell", "cake")
WOODS = ("oak", "spruce", "birch", "jungle", "acacia", "mangrove", "cherry", "bamboo", "crimson", "warped")
MOVABLE = ("bed", "barrel", "chest", "pot", "crafting", "furnace", "smoker", "loom", "fletching", "cauldron", "hay",
           "lectern", "campfire", "anvil", "stonecutter", "grindstone", "smithing", "composter", "brewing", "candle",
           "armor") + tuple(w + s for w in WOODS for s in ("_stairs", "_slab"))
NOT_WALKWAY = ("leaves", "_log", "_wood", "bookshelf", "cocoa")           # crowns, trunks and shelves are not floors
LADDERS = ("ladder", "scaffolding", "vine")


def nm(st):
    return st.split("[")[0].split(":")[-1] if st else ""


def prop(st, key):
    if st and "[" in st:
        for p in st.split("[", 1)[1].rstrip("]").split(","):
            k, _, v = p.partition("=")
            if k == key:
                return v
    return None


def passable(st):
    if st is None:
        return True
    n = nm(st)
    if n.endswith("_trapdoor"):
        return prop(st, "open") == "true"
    if n.endswith("_door") or n.endswith("fence_gate"):
        return True
    return any(k in n for k in PASS) and "_wall" not in n.replace("_wall_banner", "").replace("_wall_torch", "")


def solid(st):
    return st is not None and not passable(st) and nm(st) not in ("water", "lava", "bubble_column")


class Building:
    def __init__(self, cells, size, ground_y, nowalk=()):
        self.b, (self.W, self.H, self.D), self.g = cells, size, ground_y
        self.nowalk = NOT_WALKWAY + tuple(nowalk)
        self.earth = self._earth()

    def _earth(self):
        """open cells at or under the street that touch the outside: ground, not a cellar."""
        out = {(x, y, z) for y in range(self.g + 1) for x in range(self.W) for z in range(self.D)
               if (x in (0, self.W - 1) or z in (0, self.D - 1)) and (x, y, z) not in self.b}
        q = list(out)
        while q:
            x, y, z = q.pop()
            for n in ((x + 1, y, z), (x - 1, y, z), (x, y, z + 1), (x, y, z - 1), (x, y - 1, z)):
                if n not in out and n not in self.b and 0 <= n[0] < self.W and 0 <= n[2] < self.D and n[1] >= 0:
                    out.add(n)
                    q.append(n)
        return out

    def get(self, x, y, z):
        if (x, y, z) in self.earth:
            return "minecraft:grass_block"
        if 0 <= x < self.W and 0 <= z < self.D:
            return self.b.get((x, y, z))
        return "minecraft:grass_block" if y <= self.g else None

    def standable(self, st):
        if st is None:
            return False
        n = nm(st)
        if n.startswith("stripped_") and n not in self.nowalk:   # stripped wood is laid as floor; bark is a trunk
            return True
        if any(k in n for k in self.nowalk) or n.endswith(("_wall", "_fence")) or "bars" in n:
            return False
        return solid(st) or "carpet" in n

    def feet_ok(self, x, y, z):
        """a player can stand with feet at (x, y, z)."""
        below = self.get(x, y - 1, z)
        if below is not None and "carpet" in nm(below) and not self.standable(self.get(x, y - 2, z)):
            return False                                        # a carpet is a floor only on a floor
        return passable(self.get(x, y, z)) and passable(self.get(x, y + 1, z)) and self.standable(below)

    def roofed(self, x, y, z, reach=14):
        return any(solid(self.get(x, yy, z)) for yy in range(y + 2, min(self.H, y + 2 + reach)))

    def walk(self, everywhere=False):
        """flood fill of the feet cells reached from outside the box, a step of 1 up or down at a time."""
        q = collections.deque()
        if everywhere:
            return {(x, y, z) for x in range(self.W) for z in range(self.D) for y in range(self.g + 1, self.H)
                    if self.feet_ok(x, y, z)}
        for x in range(-1, self.W + 1):
            for z in range(-1, self.D + 1):
                if (x in (-1, self.W) or z in (-1, self.D)) and self.feet_ok(x, self.g + 1, z):
                    q.append((x, self.g + 1, z))
        seen = set(q)
        while q:
            x, y, z = q.popleft()
            for dx, dz in SIDES:
                nx, nz = x + dx, z + dz
                if not (-1 <= nx <= self.W and -1 <= nz <= self.D):
                    continue
                for dy in (0, 1, -1):
                    n = (nx, y + dy, nz)
                    hatch = (dy == 0 and any(k in nm(self.get(nx, y - 1, nz)) for k in LADDERS)      # onto a ladder's top
                             and passable(self.get(*n)) and passable(self.get(nx, y + 1, nz)))
                    if n in seen or not (hatch or self.feet_ok(*n)):
                        continue
                    if dy == 1 and not passable(self.get(x, y + 2, z)):
                        continue
                    if dy == -1 and not passable(self.get(nx, y + 1, nz)):
                        continue
                    seen.add(n)
                    q.append(n)
            for dy in (1, -1):                                  # ladders, scaffolding, vines
                n = (x, y + dy, z)
                on = nm(self.get(x, y if dy == 1 else y - 1, z))
                if n not in seen and any(k in on for k in LADDERS) and passable(self.get(*n)) \
                        and passable(self.get(x, y + dy + 1, z)):
                    seen.add(n)
                    q.append(n)
        return seen


def _groups(cells, steps):
    left, out = set(cells), []
    while left:
        st = [left.pop()]
        grp = list(st)
        while st:
            x, y, z = st.pop()
            for dx, dy, dz in steps:
                q = (x + dx, y + dy, z + dz)
                if q in left:
                    left.discard(q)
                    st.append(q)
                    grp.append(q)
        out.append(grp)
    return out


FLAT = tuple((dx, dy, dz) for dx, dz in SIDES for dy in (-1, 0, 1))
NEAR = tuple((dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1) if (dx, dy, dz) != (0, 0, 0))


def _levels(c, reached):
    """roofed floor cells, storey by storey: [(lowest y, cells)], floors 1 apart (slabs, steps) taken as one."""
    by_y = collections.defaultdict(set)
    for x in range(c.W):
        for z in range(c.D):
            for y in range(c.g + 1, c.H - 1):
                if c.feet_ok(x, y, z) and c.roofed(x, y, z) and not nm(c.get(x, y - 1, z)).endswith("_stairs"):
                    by_y[y].add((x, y, z))
    out = []
    for y in sorted(by_y):                                      # a floor has depth both ways; a ledge does not
        st = by_y[y]
        keep = [(x, y, z) for (x, _, z) in st if ((x + 1, y, z) in st or (x - 1, y, z) in st)
                and ((x, y, z + 1) in st or (x, y, z - 1) in st)]
        if out and y - out[-1][1] <= 1:
            out[-1][1] = y
            out[-1][2].extend(keep)
        else:
            out.append([y, y, keep])
    return [(lo, cells) for lo, _, cells in out if len(cells) >= 12]


def _furnished(c, cells):
    n = 0
    for (x, y, z) in cells:
        if any(any(k in nm(c.get(x, yy, z)) for k in FURN) for yy in (y - 1, y, y + 1)):
            n += 1
        elif any(any(k in nm(s) for k in FURN) and not passable(s) and not nm(s).endswith(("_stairs", "_slab"))
                 for s in (c.get(x + dx, y, z + dz) for dx, dz in SIDES)):
            n += 1
    return n


def _flights(c, reached):
    """stair blocks that climb as flights: {cell: (up neighbour is a step, down neighbour is a step)}, and the flights
    as cell groups. A pitched roof is built of the same blocks: a group counts only if someone can stand on a step of
    it or beside its foot, or it stands under a roof with an open step."""
    st = {p: prop(s, "facing") for p, s in c.b.items()
          if nm(s).endswith("_stairs") and prop(s, "half") != "top" and prop(s, "facing") in DIRV}
    run = {}
    for (x, y, z), f in st.items():
        dx, dz = DIRV[f]
        up, dn = st.get((x + dx, y + 1, z + dz)) == f, st.get((x - dx, y - 1, z - dz)) == f
        if up or dn:
            run[(x, y, z)] = (up, dn)
    flights, left = [], set(run)
    while left:
        first = left.pop()
        dx, dz = DIRV[st[first]]
        grp, todo = [first], [first]
        while todo:
            x, y, z = todo.pop()
            for q in ((x + dx, y + 1, z + dz), (x - dx, y - 1, z - dz), (x + dz, y, z + dx), (x - dz, y, z - dx)):
                if q in left and st[q] == st[first]:
                    left.discard(q)
                    todo.append(q)
                    grp.append(q)
        used = any((x, y + 1, z) in reached or any((x + a, y + b, z + e) in reached for a, e in SIDES for b in (0, 1))
                   for (x, y, z) in grp)
        inside = any(c.roofed(x, y + 1, z) and passable(c.get(x, y + 1, z)) and passable(c.get(x, y + 2, z))
                     for (x, y, z) in grp)
        if used or inside:
            flights.append(grp)
    return st, run, flights


def _trees(c):
    """cells of a tree (a trunk or branches joined to 8+ leaves) that stand under a building's roof."""
    leaf = {p for p, s in c.b.items() if nm(s).endswith("_leaves")}
    if len(leaf) < 8:
        return []
    wood = {p for p, s in c.b.items() if nm(s).endswith(("_log", "_wood")) and "stripped" not in nm(s)}
    bad = []
    for grp in _groups(leaf, NEAR):
        near = {(x + a, y + b, z + e) for (x, y, z) in grp for a, b, e in NEAR} & wood
        if len(grp) < 8 or not near:
            continue
        under = [p for p in grp if any(
            solid(s) and not nm(s).endswith(("_leaves", "_log", "_wood", "_fence"))
            for s in (c.b.get((p[0], yy, p[2])) for yy in range(p[1] + 1, c.H)))]
        bad += [(p, "leaves under a roof") for p in under]
    return bad


def _per_block(c, reached, out):
    st, run, flights = _flights(c, reached)
    on_flight = {p for grp in flights for p in grp}
    for p, why in _trees(c):
        out.append(("tree", p, why))
    for (x, y, z), s in c.b.items():
        n = nm(s)
        if n.endswith("_door") and prop(s, "half") == "lower" and prop(s, "facing") in DIRV:
            dx, dz = DIRV[prop(s, "facing")]
            for k in (1, -1):
                if not any(c.feet_ok(x + dx * k, y + dy, z + dz * k) for dy in (0, -1, 1)):
                    out.append(("stray_door", (x, y, z), f"no floor on the {'in' if k == 1 else 'out'}side"))
                    break
        elif n.endswith("lantern") and prop(s, "hanging") == "true":
            f = y - 1
            while f > 0 and not (c.standable(c.get(x, f, z)) and "carpet" not in nm(c.get(x, f, z))):
                f -= 1
            chained = "chain" in nm(c.get(x, y + 1, z))          # a lantern on a low ceiling cannot go higher
            if y - f - 1 < (3 if chained else 2):
                out.append(("lantern", (x, y, z), f"{y - f - 1} clear above the floor{', on a chain' if chained else ''}"))
        elif n.endswith("lantern"):
            sup = c.get(x, y - 1, z)
            if c.standable(sup) and c.roofed(x, y, z) and sum(c.feet_ok(x + dx, y, z + dz) for dx, dz in SIDES) >= 3:
                out.append(("lantern", (x, y, z), f"standing in the walkway ({nm(sup)})"))
        if (x, y, z) in st and (x, y, z) not in run:
            dx, dz = DIRV[st[(x, y, z)]]
            tb = c.get(x + dx, y, z + dz)
            if tb is not None and (nm(tb).endswith("_slab") and prop(tb, "type") == "top" and any(w in nm(tb) for w in WOODS)
                                   or nm(tb).endswith("_fence") or "pressure" in nm(tb)):
                out.append(("chair", (x, y, z), f"back against the table at {(x + dx, y, z + dz)}"))
        if (x, y, z) in on_flight:
            dx, dz = DIRV[st[(x, y, z)]]
            up, dn = run[(x, y, z)]
            if not passable(c.get(x, y + 1, z)) or not passable(c.get(x, y + 2, z)):
                over = [nm(c.get(x, y + k, z)) or "air" for k in (1, 2)]
                out.append(("headroom", (x, y, z), f"{over[0]}/{over[1]} over the step"))
            if not up and not c.feet_ok(x + dx, y + 1, z + dz):
                out.append(("landing", (x, y, z), f"top step: beyond it is {nm(c.get(x + dx, y, z + dz)) or 'air'}, "
                                                  f"no place to step off"))
            if not dn and not c.feet_ok(x - dx, y, z - dz) and not c.feet_ok(x - dx, y + 1, z - dz):
                out.append(("landing", (x, y, z), f"bottom step: no floor in front ({nm(c.get(x - dx, y, z - dz)) or 'air'})"))
    return flights


def _narrow(flights, out):
    for grp in flights:
        rows = collections.Counter(y for _, y, _ in grp)
        if len(rows) >= 3 and sorted(rows.values())[len(rows) // 2] == 1:
            out.append(("narrow", min(grp, key=lambda p: p[1]), f"a flight of {len(rows)} steps, 1 block wide"))


def _edges(c, reached, out):
    edges = set()
    for (x, y, z) in reached:
        if any(k in nm(c.get(x, yy, z)) for yy in (y, y - 1) for k in LADDERS):     # on the ladder, not a walkway
            continue
        for dx, dz in SIDES:
            nx, nz = x + dx, z + dz
            if not (0 <= nx < c.W and 0 <= nz < c.D) or c.get(nx, y, nz) is not None or c.get(nx, y + 1, nz) is not None:
                continue
            yy = y - 1
            while yy > c.g and c.get(nx, yy, nz) is None:
                yy -= 1
            if y - 1 - yy >= 3:
                edges.add((nx, y, nz))
    out += [("edge", e, "open drop beside a walkway, no railing") for e in sorted(edges)]


def _blocked(c, reached, out):
    seen = set()
    for (x, y, z) in reached:
        if not (0 <= x < c.W and 0 <= z < c.D) or not solid(c.get(x, y + 2, z)) and not solid(c.get(x, y + 3, z)):
            continue
        for (ax, az), (px, pz) in (((1, 0), (0, 1)), ((0, 1), (1, 0))):        # narrow along a, open along p
            lo = next((k for k in (1, 2, 3) if solid(c.get(x - ax * k, y + 1, z - az * k))), None)
            hi = next((k for k in (1, 2, 3) if solid(c.get(x + ax * k, y + 1, z + az * k))), None)
            if lo is None or hi is None or lo + hi > 4 or any(    # a gap between two cupboards is not a doorway
                    m in nm(c.get(x + ax * k, y + 1, z + az * k)) for k in (-lo, hi) for m in MOVABLE):
                continue
            if not (passable(c.get(x + px, y + 1, z + pz)) and passable(c.get(x - px, y + 1, z - pz))):
                continue
            for k in (1, -1):
                p = (x + px * k, y, z + pz * k)
                s = c.get(*p)
                if p not in seen and s is not None and not passable(s) and any(m in nm(s) for m in MOVABLE):
                    seen.add(p)
                    out.append(("blocked", p, f"{nm(s)} in the way of the opening at {(x, y, z)}"))


def _reach(c, reached, out):
    """every door and every bed is walked to from outside."""
    for (x, y, z), s in sorted(c.b.items()):
        n = nm(s)
        if n.endswith("_door") and prop(s, "half") == "lower" and (x, y, z) not in reached:
            out.append(("reach", (x, y, z), f"{n} not reached on foot from outside"))
        elif n.endswith("_bed") and prop(s, "part") == "head" and not any(
                (x + dx, y + dy, z + dz) in reached for dx, dy, dz in FLAT):
            out.append(("reach", (x, y, z), f"{n} not reached on foot from outside"))


def _hull(c):
    """what is seen from outside: the first solid block along every level ray."""
    hull = collections.Counter()
    for y in range(c.H):
        rays = [[(a, y, z) for z in r] for a in range(c.W) for r in (range(c.D), range(c.D - 1, -1, -1))]
        rays += [[(x, y, a) for x in r] for a in range(c.D) for r in (range(c.W), range(c.W - 1, -1, -1))]
        for ray in rays:
            s = next((s for s in map(c.b.get, ray) if solid(s)), None)
            if s:
                hull[nm(s)] += 1
    return hull


def _best_ground(cells, size, nowalk):
    """the layer (0, 1, or -1: the file has no ground of its own) at which the way in, the storeys and the feet of the
    stairs make most sense. A real fault shows at every layer, so the choice cannot hide one."""
    def cost(g):
        found, _ = check(cells, size, g, nowalk=nowalk)
        return sum({"empty": 1000, "entry": 100, "reach": 10, "upstairs": 10, "landing": 1}.get(k, 0) for k, _, _ in found)
    return min((0, 1, -1), key=cost)


def check(cells, size, ground_y=None, piece=False, nowalk=(), plain=(), plain_max=0.62, banners=()):
    """-> (findings [(kind, where, detail)], info). cells holds no air."""
    if ground_y is None:
        ground_y = -1 if piece else _best_ground(cells, size, nowalk)
    c = Building(cells, size, ground_y, nowalk)
    out, skipped = [], [k for k, on in (("plain", plain), ("banners", banners)) if not on]
    reached = c.walk(everywhere=piece)
    levels = _levels(c, reached)
    if not levels and not any(0 <= x < c.W and 0 <= z < c.D and c.roofed(x, y, z) for (x, y, z) in reached):
        out.append(("empty", None, "no floor under a roof that anyone can get to"))
    ground = len(levels[0][1]) if levels else 0
    for i, (y, cells_) in enumerate(levels):
        got = sum(1 for p in cells_ if p in reached)
        if not piece and i == 0 and got < 0.9 * len(cells_):
            out.append(("entry", ("y", y), f"{got}/{len(cells_)} ground-floor cells reached on foot"))
        elif not piece and i and got < 0.5 * len(cells_):
            out.append(("upstairs", ("y", y), f"{got}/{len(cells_)} cells of this storey reached on foot"))
        for grp in _groups([p for p in cells_ if c.roofed(*p, reach=8)], FLAT):     # rooms, not porches under a tower
            n = _furnished(c, grp) if len(grp) >= 30 else len(grp)
            if n * 6 < len(grp):
                out.append(("sparse", min(grp), f"room of {len(grp)} floor cells, {n} beside furnishings"))
    ways = None
    if not piece:
        _reach(c, reached, out)
        doorsteps = [(x, y, z) for (x, y, z) in reached if 0 <= x < c.W and 0 <= z < c.D and c.roofed(x, y, z, 6)
                     and any((x + dx, y + dy, z + dz) in reached and not c.roofed(x + dx, y + dy, z + dz, 6)
                             for dx, dy, dz in FLAT)]
        ways = len(_groups(doorsteps, NEAR))
        if ground > BIG and ways < 2:
            out.append(("one_door", None, f"{ways} way(s) in for {ground} ground-floor cells"))
        _edges(c, reached, out)
    else:
        skipped = list(WHOLE) + skipped
    flights = _per_block(c, reached, out)
    if not piece:
        if ground > BIG:
            _narrow(flights, out)
        else:
            skipped.append("narrow")
    _blocked(c, reached, out)
    if plain:
        hull = _hull(c)
        share = sum(v for k, v in hull.items() if k in plain) / max(1, sum(hull.values()))
        if share > plain_max:
            out.append(("plain", None, f"{100 * share:.0f}% of the outside is bare (max {100 * plain_max:.0f}%)"))
    if banners:
        ban = collections.Counter(nm(s).replace("_wall_banner", "").replace("_banner", "")
                                  for s in cells.values() if nm(s).endswith("_banner"))
        need = max(2, (c.W + c.D) // 12)
        if sum(ban.values()) < need:
            out.append(("banners", None, f"{sum(ban.values())} banners, want {need}+"))
        off = sorted(set(ban) - set(banners))
        if off:
            out.append(("banners", None, f"banner colours outside the palette: {', '.join(off)}"))
    return out, {"ground_y": ground_y, "reached": len(reached), "ways_in": ways, "levels": [y for y, _ in levels],
                 "flights": len(flights), "skipped": skipped}


def waivers(args, kinds=KINDS):
    out = {}
    for a in args:
        head, eq, why = a.partition("=")
        kind, _, n = head.partition(":")
        if not eq or not why.strip() or kind not in kinds or not n.isdigit():
            raise ValueError(f"--allow {a!r}: write KIND:COUNT=REASON with a kind from {', '.join(kinds)}")
        out[kind] = (int(n), why.strip())
    return out


def judge(fails, allow):
    """-> (open findings, waived findings). A kind with more findings than its waiver counts is open in full."""
    n = collections.Counter(k for k, _, _ in fails)
    ok = {k for k, (most, _) in allow.items() if n[k] <= most}
    return [f for f in fails if f[0] not in ok], [f for f in fails if f[0] in ok]


def main(argv=None):
    ap = argparse.ArgumentParser(description="The building gate (see the top of this file).")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--ground-y", type=int)
    ap.add_argument("--piece", action="store_true")
    for k in ("--nowalk", "--plain", "--banners"):
        ap.add_argument(k, default="", type=lambda s: tuple(v for v in s.split(",") if v))
    ap.add_argument("--plain-max", type=float, default=0.62)
    ap.add_argument("--allow", action="append", default=[], metavar="KIND:N=REASON")
    ap.add_argument("--detail", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    from block_files import BlockFileError, load
    try:
        allow = waivers(a.allow)
    except ValueError as e:
        print(f"build_check: {e}", file=sys.stderr)
        return 2
    worst, rows = set(), []
    for f in a.files:
        try:
            b = load(f)
        except BlockFileError as e:
            worst.add(2)
            rows.append({"file": f, "result": "UNREADABLE", "error": str(e)})
            if not a.json:
                print(f"UNREADABLE  {e}")
            continue
        fails, info = check(b.cells(), b.size, a.ground_y, a.piece, a.nowalk, a.plain, a.plain_max, a.banners)
        bad, waived = judge(fails, allow)
        res = "FAIL" if bad else "WAIVED" if waived else "PASS"
        worst.add({"FAIL": 1, "WAIVED": 3, "PASS": 0}[res])
        rows.append({"file": f, "result": res, "findings": bad, "waived": waived, **info})
        if a.json:
            continue
        print(f"{res:7s} {Path(f).name}  {dict(collections.Counter(k for k, _, _ in bad)) or ''}  ground_y {info['ground_y']}, "
              f"{info['ways_in']} ways in, storeys at {info['levels']}, {info['flights']} flights"
              + (f"; SKIPPED {', '.join(info['skipped'])}" if info["skipped"] else ""))
        for k, w, d in (bad if a.detail else []):
            print(f"    {k:10s} {w}: {d}")
        for k, w, d in waived:
            print(f"    WAIVED {k} {w}: {d} - {allow[k][1]}")
    if a.json:
        print(json.dumps(rows, indent=1))
    return next((k for k in (2, 1, 3) if k in worst), 0)


if __name__ == "__main__":
    sys.exit(main())
