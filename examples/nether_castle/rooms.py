"""The Nether castle's ROOM catalogue (DESIGN sections 4 and 7; T2, T3, T6, T8, T11, T13, T15, ): seeded variants
for every contract slot kind except keep_maze (mazes.py) and keep_puzzle (proc/puzzles.py), the add-on pieces the
rooms carry, and the tower caps. Everything is a kit.Variant on ONE shared Palette, so kit.build() takes it as is.

    cat = catalogue(pal)                          # {kind: [kit.Variant]} - rooms, caps, add-ons
    spec = kit.from_contract(C, pal=pal, blueprints=..., variants={**cat, **other}, mobs=...,
                             extra_slots=EXTRA_SLOTS, empty=EMPTY)
    catalogue(pal, split=True)                    # + tower<n>_top and keep_hall_dais / keep_hall_feast (SPLIT_SLOTS)

What every room keeps (contract rules 1-5; kit refuses the build otherwise, and check() repeats the room-side rules)
- it clears its own volume (AIR over the slot box, or over the disk of a round slot; OMIT outside the disk), so it
  writes only inside the cavity (T2), and every child box (add-on, mob) is AIR in it;
- every opening and the cell inside it stay AIR at y 0..1, and planned aisles join every opening to every other (a
  walk check with every add-on and mob box solid, as T17 does for the maze); add-ons stay off those lanes (T13);
- furniture is Nether material: crimson and warped wood, the blackstone sets, nether bricks, quartz, bone, chains,
  lanterns, candles, banners; no blackstone / basalt / netherrack (ancient debris and springs take them, T11), no
  fire that spreads (soul fire stands on soul soil; braziers are campfires), no bed (beds explode in the Nether);
- light: lanterns and shroomlight where people live, soul lanterns / soul fire / soul campfires in the crypt, the
  ossuary, the shrine and the chapels (DESIGN 3); counted by check();
- containers carry LootTable from contract.LOOT by room type (LOOT_TIER); a brewing stand, a furnace or a chiseled
  bookshelf carries real Items (never an empty container), with its block state matching them;
- 0-2 mob slots on PEDESTAL cells; the elite role only in keep_upper and the tower<n>_top kinds (none in the plain
  tower pools); fluids only where T8 holds them (the forge's channel, the stable's troughs), with no flammable block in
  a room that holds lava;
- caps write inside the cap disk only; nether wart block ridges never sit over air (weeping vines, T11); every cap
  keeps cap_exit() clear: the head of the tower's last flight and a lane to the tower's axis;
Pool weights are divided across a type's variants: TYPE_SHARE gives each type's share of its pool;
`shares()` prints the effective share of every type. Add-on pools carry an empty element of 50-70% (EMPTY).

The shell must keep the contract's AIR cavity; rooms do not rely on the shell's windows or doors beyond the openings.

    python rooms.py OUTDIR [--render]   counts, shares and check() over the catalogue; contact sheets with --render
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from collections import Counter, deque
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "scripts"
for _p in (HERE, SCRIPTS, SCRIPTS / "vendor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import contract as C  # noqa: E402
import structure_writer as SW  # noqa: E402
from proc import connect as CN  # noqa: E402
from proc import kit  # noqa: E402
from proc import vox as V  # noqa: E402

TAG = "[nether_castle.rooms]"
AIR, OMIT, Byte = SW.AIR, SW.OMIT, SW.Byte
MC = "minecraft:"
DIRS = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
OPP = CN.OPP
CW, CCW = CN.CW, CN.CCW
YAW = {"south": 0.0, "west": 90.0, "north": 180.0, "east": -90.0}   # gen_fortress.py:YAW@d4d57da (armour stands)
ROT16 = {"south": 0, "west": 4, "north": 8, "east": 12}               # standing skull / banner rotation facing d


class RoomError(ValueError):
    """A write that would break a room rule (outside the cavity, on a lane, on a child box)."""


# ---------------------------------------------------------------- states (complete, as 26.3's blocks.json lists them)
def s(name, **p):
    n = name if ":" in name else MC + name
    return n + ("[" + ",".join(f"{k}={v}" for k, v in sorted(p.items())) + "]" if p else "")


def stairs(name, f, half="bottom"):
    return V.stair(MC + name, f, half)


def slab(name, t="top"):
    return V.slab(MC + name, t)


def trapdoor(wood, f, half="bottom", open_=True):
    return s(f"{wood}_trapdoor", facing=f, half=half, open=str(open_).lower(), powered="false", waterlogged="false")


def gate(wood, f):
    return s(f"{wood}_fence_gate", facing=f, in_wall="false", open="false", powered="false")


def lantern(soul=False, hanging=False):
    return s("soul_lantern" if soul else "lantern", hanging=str(hanging).lower(), waterlogged="false")


def candle(color, n=3):
    return s(f"{color}_candle" if color else "candle", candles=str(n), lit="true", waterlogged="false")


def carpet(c):
    return s(f"{c}_carpet")


def campfire(soul=False, f="north"):
    return s("soul_campfire" if soul else "campfire", facing=f, lit="true", signal_fire="false", waterlogged="false")


def chest(f):
    return s("chest", facing=f, type="single", waterlogged="false")


def barrel(f="up"):
    return s("barrel", facing=f, open="false")


def axis(name, a="y"):
    return s(name, axis=a)


CHAIN = s("iron_chain", axis="y", waterlogged="false")
BARS = V.bars()
PB, PBB = MC + "polished_blackstone", MC + "polished_blackstone_bricks"
CHIS, GILD = MC + "chiseled_polished_blackstone", MC + "gilded_blackstone"
NB, RNB, CNB = MC + "nether_bricks", MC + "red_nether_bricks", MC + "chiseled_nether_bricks"
QB, QC = MC + "quartz_bricks", MC + "chiseled_quartz_block"
CRY, SOUL_SOIL, SOUL_FIRE = MC + "crying_obsidian", MC + "soul_soil", MC + "soul_fire"
SHROOM, WART, GOLD, RAW_GOLD = MC + "shroomlight", MC + "nether_wart_block", MC + "gold_block", MC + "raw_gold_block"
SMOOTH_BASALT, BONE = MC + "smooth_basalt", MC + "bone_block"
COBWEB = MC + "cobweb"
WOODS = ("crimson", "warped")
CLOTH = ("red", "black", "purple", "orange", "gray", "brown", "magenta", "cyan")
SOUL_CLOTH = ("black", "purple", "gray", "cyan", "blue")
CANDLES = ("", "red", "black", "purple", "orange", "yellow", "white")
BANNER_PATTERNS = ("border", "piglin", "skull", "stripe_bottom", "stripe_top", "triangle_top", "rhombus", "cross",
                   "half_horizontal", "curly_border", "bricks", "gradient", "circle")   # 26.3 banner_pattern ids
# light at maximum (interior-builder: count each source at its maximum)
LIGHT = {"lantern": 15, "soul_lantern": 10, "campfire": 15, "soul_campfire": 10, "shroomlight": 15, "lava": 15,
         "lava_cauldron": 15, "glowstone": 15, "soul_fire": 10, "crying_obsidian": 10, "respawn_anchor": 15,
         "enchanting_table": 7, "magma_block": 3, "end_rod": 14, "brewing_stand": 1}
SOUL_SOURCES = {"soul_lantern", "soul_fire", "soul_campfire", "crying_obsidian"}
# blocks that lava's random tick sets alight: none of them in a room that holds lava
FLAMMABLE = ("_carpet", "_wool", "_banner", "bookshelf", "barrel", "lectern", "ladder", "scaffolding", "_table",
             "oak_", "spruce_", "birch_", "hay_block")
FORBIDDEN = {MC + n for n in ("netherrack", "basalt", "blackstone", "fire", "stone", "deepslate", "tuff", "calcite",
                              "dirt", "water", "warped_nylium", "crimson_nylium", "spawner", "trial_spawner", "jigsaw",
                              "structure_void", "barrier")} | {MC + b + "_bed" for b in CLOTH}
PASSABLE = ("_carpet", "pressure_plate")                 # walkable at floor level (y 0)

# ---------------------------------------------------------------- add-on slots (room-internal; kit extra_slots)
DECOR = kit.SlotType("decor", (1, 1, 1))                  # one thing on a table, a counter or a sill
ALTAR = kit.SlotType("altar", (1, 1, 1))                  # soul light on an altar or a tomb
CACHE_COMMON = kit.SlotType("cache_common", (3, 1, 1))    # a 3-long ledge: a chest (common) and its clutter
CACHE_ARMORY = kit.SlotType("cache_armory", (3, 1, 1))    # the same with the armory tier
ADDON_SLOTS = (DECOR, ALTAR, CACHE_COMMON, CACHE_ARMORY)
EMPTY = {"decor": 30, "altar": 16, "cache_common": 12, "cache_armory": 12}   # 58%, 57%, 60%, 60% empty (shares())
# split=True: the top floor of each tower and the two halves of the hall get their own pool (same volume and door
# as the contract's kind), so lookouts and elites sit on top floors and every hall has one dais and one feast half
SPLIT_SLOTS = tuple(kit.SlotType(f"{k}_top", C.SLOTS[k].size, C.SLOTS[k].openings, True)
                    for k in ("tower7", "tower9", "tower11")) + tuple(
    kit.SlotType(f"keep_hall_{h}", C.SLOTS["keep_hall"].size, C.SLOTS["keep_hall"].openings) for h in ("dais", "feast"))
EXTRA_SLOTS = ADDON_SLOTS
SLOT_TYPES = {**C.SLOTS, **{t.kind: t for t in ADDON_SLOTS + SPLIT_SLOTS}}
MINE = ("tower7", "tower9", "tower11", "keep_hall", "keep_ante", "keep_upper", "keep_crypt", "wing_s", "wing_l",
        "guardroom", "cap11", "cap13", "cap15", "drum_room", "drum_lookout")
ELITE_KINDS = {"keep_upper", "tower7_top", "tower9_top", "tower11_top"}
LOOT_TIER = {"barracks": "common", "storeroom": "common", "kitchen": "common", "crypt": "common", "ossuary": "common",
             "ante": "common", "feast": "common", "brewing": "common", "library": "common", "cells": "common",
             "lookout": "common", "armory": "armory", "guardroom": "armory", "forge": "armory", "dais": "armory",
             "treasury": "treasury"}
LIT_SOUL = {"crypt", "ossuary", "shrine", "chapel", "cells"}


def tier_cache(rtype):
    return "cache_armory" if LOOT_TIER.get(rtype) in ("armory", "treasury") else "cache_common"


# ---------------------------------------------------------------- the room canvas
class Room:
    """One room variant being built: the slot volume as a vox Model on the shared palette, cleared to AIR over its
    cavity; `keep` cells stay walkable (y 0..1), `hold` cells (child boxes) stay AIR."""

    def __init__(self, kind, rtype, seed, pal):
        self.kind, self.rtype, self.seed = kind, rtype, seed
        self.st = SLOT_TYPES[kind]
        self.W, self.H, self.D = W, H, D = self.st.size
        self.m = V.Model(self.st.size, pal)
        self.pal = pal
        self.rng = random.Random(seed)
        self.dk = kit.disk(self.st.size) if self.st.round else np.ones((W, D), bool)
        self.m.B[np.broadcast_to(self.dk[:, None, :], self.m.B.shape)] = AIR
        self.lanes = {(x, z) for o in self.st.openings for (x, z) in (tuple(o), kit._inward(o, W, D))}
        self.keep = set(self.lanes)
        self.hold = set()
        self.slots, self.be, self.ents = [], {}, []
        self.wood = self.rng.choice(WOODS)
        self.cloth = self.rng.choice(SOUL_CLOTH if rtype in LIT_SOUL else CLOTH)
        self.cloth2 = self.rng.choice([c for c in CLOTH if c != self.cloth])
        self.info = Counter()
        self.c = ((W - 1) / 2, (D - 1) / 2)

    # geometry
    def inside(self, x, y, z):
        return 0 <= x < self.W and 0 <= y < self.H and 0 <= z < self.D and bool(self.dk[x, z])

    def get(self, x, y, z):
        return int(self.m.B[x, y, z]) if 0 <= x < self.W and 0 <= y < self.H and 0 <= z < self.D else OMIT

    def wall_dirs(self, x, z):
        return [d for d, (dx, dz) in DIRS.items() if not (0 <= x + dx < self.W and 0 <= z + dz < self.D)
                or not self.dk[x + dx, z + dz]]

    def inward(self, x, z):
        """The direction from a wall-side cell into the room (None off the wall)."""
        ws = self.wall_dirs(x, z)
        if not ws:
            return None
        vx, vz = self.c[0] - x, self.c[1] - z
        return max((OPP[d] for d in ws), key=lambda f: DIRS[f][0] * vx + DIRS[f][1] * vz)

    def ring(self):
        """Wall-side cells clockwise from the first opening, as (x, z, inward)."""
        cells = [(int(x), int(z)) for x, z in np.argwhere(self.dk) if self.wall_dirs(int(x), int(z))]
        o = self.st.openings[0] if self.st.openings else (self.W // 2, 0)
        a0 = math.atan2(o[1] - self.c[1], o[0] - self.c[0])
        cells.sort(key=lambda p: (math.atan2(p[1] - self.c[1], p[0] - self.c[0]) - a0) % (2 * math.pi))
        return [(x, z, self.inward(x, z)) for x, z in cells]

    def near_door(self, x, z, r=1):
        return any(max(abs(x - o[0]), abs(z - o[1])) <= r for o in self.st.openings)

    # writes
    def free(self, cells, floor=True):
        """Every (x, y, z) inside, AIR, not held, and (for y < 2 when floor) not a kept cell."""
        for x, y, z in cells:
            if not self.inside(x, y, z) or self.m.B[x, y, z] != AIR or (x, y, z) in self.hold:
                return False
            if floor and y < 2 and (x, z) in self.keep:
                return False
        return True

    def put(self, x, y, z, state, be=None):
        if not self.inside(x, y, z):
            raise RoomError(f"{self.kind}: write at {(x, y, z)} is outside the cavity")
        if (x, y, z) in self.hold:
            raise RoomError(f"{self.kind}: write at {(x, y, z)} on a child box")
        if y < 2 and (x, z) in self.keep and not any(k in state for k in PASSABLE) and state != MC + "air":
            raise RoomError(f"{self.kind}: {state} at {(x, y, z)} on a kept walk cell")
        self.m.put(x, y, z, state)
        if be is not None:
            self.be[(x, y, z)] = be
        elif (x, y, z) in self.be:
            del self.be[(x, y, z)]
        return True

    def mob(self, role, x, z):
        """A mob slot: PEDESTAL on the floor cell, the piece's two cells AIR above it (contract)."""
        if role == "elite" and self.kind not in ELITE_KINDS:
            raise RoomError(f"{self.kind}: an elite slot outside keep_upper and the top floors")
        if not self.free([(x, 0, z), (x, 1, z), (x, 2, z)]):
            return False
        # item 9: nothing hangs onto the spawner. Refused under a chain or a lantern, because hall, ante, upper and
        # crypt call this after their lights; a cove or a banner over the ring is no fault (refusing every
        # non-air cell emptied the hall). The air above is held, so no light comes later.
        above = [(x, y, z) for y in range(3, self.H)]
        if any(k in self.m.name(self.get(*c)) for c in above for k in ("chain", "lantern")):
            return False
        self.put(x, 0, z, C.PEDESTAL)
        self.hold |= {(x, 1, z), (x, 2, z)} | {c for c in above if self.get(*c) == AIR}
        self.slots.append(kit.mob(C.mob_alias(role), x, z))
        self.info[f"mob_{role}"] += 1
        return True

    def addon(self, kind, x, z, y, front, support=None):
        """An add-on slot whose box starts at row y with its anchor over (x, z): `support` (a non-turning solid) under
        the whole box at y - 1 unless the room already put one there."""
        st = SLOT_TYPES[kind]
        w, h, d = st.size
        fw, fd = (w, d) if front in ("north", "south") else (d, w)
        ax, az = (w // 2, d // 2) if front in ("north", "south") else (d // 2, w // 2)
        ox, oz = x - ax, z - az
        p = kit.Placed(kind, (ox, y, oz), front)
        lo, hi = kit.box(p, st.size)
        cells = [(i, j, k) for i in range(lo[0], hi[0]) for j in range(lo[1], hi[1]) for k in range(lo[2], hi[2])]
        if not self.free(cells, floor=False) or any((i, k) in self.keep and j < 2 for i, j, k in cells):
            return False
        fc = kit.floor_cell(p, st)
        under = [(i, y - 1, k) for i in range(lo[0], hi[0]) for k in range(lo[2], hi[2])]
        for c in under:
            if self.get(*c) in (AIR, OMIT):
                if support is None or not self.free([c]):
                    return False
        for c in under:
            if self.get(*c) in (AIR, OMIT):
                self.put(*c, support)
        name, props = self.pal.entry(self.get(*fc))
        if fc in self.be or CN._seg(name) in ("chest", "barrel") or set(props) & {"facing", "axis", "rotation", "shape"}:
            return False
        self.hold |= set(cells)
        self.slots.append(p)
        self.info[f"addon_{kind}"] += 1
        return True

    def stand(self, x, z, f, kit_):
        """An armour stand (template entity) on the floor cell (x, z), facing f; the cell stays AIR."""
        if not self.free([(x, 0, z), (x, 1, z)]):
            return False
        self.hold |= {(x, 0, z), (x, 1, z)}
        nbt = {"id": "minecraft:armor_stand", "ShowArms": True, "Rotation": [YAW[f], 0.0],
               "equipment": {k: {"id": v, "count": 1} for k, v in kit_.items()}}
        self.ents.append(([x + 0.5, 0.0, z + 0.5], [x, 0, z], nbt))
        self.info["armour_stand"] += 1
        return True

    def variant(self, name, weight):
        return kit.Variant(name, self.m.B.copy(), be=dict(self.be), weight=weight, slots=list(self.slots),
                           entities=list(self.ents) or None)


# ---------------------------------------------------------------- furniture vocabulary (each returns True if placed)
def banner_be(rng, base):
    pats = rng.sample(BANNER_PATTERNS, rng.randint(1, 3))
    cols = [c for c in CLOTH + ("white", "yellow") if c != base]
    return {"id": "minecraft:banner", "patterns": [{"pattern": MC + p, "color": rng.choice(cols)} for p in pats]}


def wall_banner(r, x, y, z, f, color=None):
    color = color or r.cloth
    if not r.free([(x, y, z), (x, y - 1, z)], floor=False):
        return False
    r.put(x, y, z, s(f"{color}_wall_banner", facing=f), banner_be(r.rng, color))
    r.info["banner"] += 1
    return True


def hang(r, x, z, soul=None, drop=0):
    """A lantern hung from the ceiling, on `drop` chain links."""
    soul = r.rtype in LIT_SOUL if soul is None else soul
    top = r.H - 1
    cells = [(x, top - k, z) for k in range(drop + 1)]
    if not r.free(cells, floor=False) or top - drop < 2:
        return False
    for k in range(drop):
        r.put(x, top - k, z, CHAIN)
    r.put(x, top - drop, z, lantern(soul, hanging=True))
    r.info["lantern"] += 1
    return True


def chandelier(r, x, z, arms=1, drop=2, soul=None):
    """Chains from the ceiling to a hub, fence arms (connected by the T6 pass) with lanterns under them and lit
    candles on them."""
    soul = r.rtype in LIT_SOUL if soul is None else soul
    top = r.H - 1
    hub = top - drop
    arm = [(x + dx * k, z + dz * k) for dx, dz in DIRS.values() for k in range(1, arms + 1)]
    cells = [(x, top - k, z) for k in range(drop + 1)] + [(a, hub, b) for a, b in arm] + \
            [(a, hub - 1, b) for a, b in arm if abs(a - x) + abs(b - z) == arms] + \
            [(a, hub + 1, b) for a, b in arm if abs(a - x) + abs(b - z) == arms]
    if hub - 1 < 2 or not r.free(cells, floor=False):
        return False
    for k in range(drop):
        r.put(x, top - k, z, CHAIN)
    r.put(x, hub, z, CHIS if not soul else PB)
    fence = V.fence(MC + ("nether_brick_fence" if r.rng.random() < .5 else f"{r.wood}_fence"))
    col = r.rng.choice(CANDLES)
    for a, b in arm:
        r.put(a, hub, b, fence)
        if abs(a - x) + abs(b - z) == arms:
            r.put(a, hub - 1, b, lantern(soul, hanging=True))
            r.put(a, hub + 1, b, candle(col, r.rng.randint(1, 3)))
    r.info["chandelier"] += 1
    return True


def table(r, cells, mat=None, decor=0.6, kind="decor"):
    """A table of top slabs over the cells, decor add-ons on some of them."""
    mat = mat or f"{r.wood}_slab"
    if not r.free([(x, 0, z) for x, z in cells] + [(x, 1, z) for x, z in cells]):
        return False
    for x, z in cells:
        r.put(x, 0, z, slab(mat))
    for x, z in cells:
        if r.rng.random() < decor:
            r.addon(kind, x, z, 1, "north")
    r.info["table"] += 1
    return True


def chair(r, x, z, look, arms=False):
    """A stair seat whose sitter looks `look` (backrest on the other side), trapdoor arms if asked."""
    if not r.free([(x, 0, z)]):
        return False
    r.put(x, 0, z, stairs(f"{r.wood}_stairs", OPP[look]))
    if arms:
        for d in (CW[look], CCW[look]):
            dx, dz = DIRS[d]
            if r.free([(x + dx, 0, z + dz)]):
                r.put(x + dx, 0, z + dz, trapdoor(r.wood, d))
    return True


def bunk(r, x, z, f):
    """A two-tier bunk on one wall cell: slab frames, carpet mattresses (no bed: beds explode in the Nether)."""
    cells = [(x, y, z) for y in range(4)]
    if not r.free(cells):
        return False
    r.put(x, 0, z, slab(f"{r.wood}_slab"))
    r.put(x, 1, z, carpet(r.cloth))
    r.put(x, 2, z, slab(f"{r.wood}_slab"))
    r.put(x, 3, z, carpet(r.cloth2 if r.rng.random() < .3 else r.cloth))
    r.info["bunk"] += 1
    return True


def locker(r, x, z, f, tier):
    if not r.free([(x, 0, z), (x, 1, z)]):
        return False
    r.put(x, 0, z, barrel(r.rng.choice(("up", f))), {"id": "minecraft:barrel", "LootTable": C.LOOT[tier]})
    r.info["container"] += 1
    return True


def loot_chest(r, x, z, f, tier):
    if not r.free([(x, 0, z), (x, 1, z)]):
        return False
    r.put(x, 0, z, chest(f), {"id": "minecraft:chest", "LootTable": C.LOOT[tier]})
    r.info["container"] += 1
    return True


def shelf(r, x, z, f, h=3):
    """A bookcase: bookshelves and chiseled bookshelves (books in Items, the slot states matching), a slab cap."""
    h = min(h, r.H - 1)
    if not r.free([(x, y, z) for y in range(h + 1)]):
        return False
    for y in range(h):
        if r.rng.random() < .35:
            slots = sorted(r.rng.sample(range(6), r.rng.randint(1, 5)))
            st = s("chiseled_bookshelf", facing=f, **{f"slot_{k}_occupied": str(k in slots).lower() for k in range(6)})
            r.put(x, y, z, st, {"id": "minecraft:chiseled_bookshelf", "last_interacted_slot": -1,
                                "Items": [{"Slot": Byte(k), "id": r.rng.choice(("minecraft:book",
                                                                                "minecraft:writable_book")),
                                           "count": 1} for k in slots]})
        else:
            r.put(x, y, z, MC + "bookshelf")
    if h < r.H - 1:
        r.put(x, h, z, slab(f"{r.wood}_slab", "bottom"))
    r.info["shelf"] += 1
    return True


def crates(r, x, z, f, h=None):
    """Stacked stores: planks, stripped stems, wart sacks, a shroomlight among them; the top may hold a candle."""
    h = h or r.rng.randint(1, 3)
    h = min(h, r.H - 2)
    if not r.free([(x, y, z) for y in range(h + 1)]):
        return False
    pick = [f"{r.wood}_planks", f"stripped_{r.wood}_stem", WART, f"{r.wood}_hyphae", SHROOM, MC + "smithing_table"]
    for y in range(h):
        b = r.rng.choice(pick)
        b = b if ":" in b else MC + b
        if b.endswith(("_stem", "_hyphae")):
            b = axis(b, r.rng.choice("xz"))
        r.put(x, y, z, b)
    if r.rng.random() < .3:
        r.put(x, h, z, candle(r.rng.choice(CANDLES), r.rng.randint(1, 4)))
    r.info["crates"] += 1
    return True


def bench(r, x, z, f):
    return chair(r, x, z, f)


def planter(r, x, z, f):
    """Nether wart in soul sand, the brewer's crop."""
    if not r.free([(x, 0, z), (x, 1, z)]):
        return False
    r.put(x, 0, z, MC + "soul_sand")
    r.put(x, 1, z, s("nether_wart", age=str(r.rng.randint(1, 3))))
    r.info["planter"] += 1
    return True


def brew_stand(r, x, z, f):
    """A brewing stand on a counter, its bottles real (awkward / thick / mundane potions) and its states matching."""
    if not r.free([(x, 0, z), (x, 1, z)]):
        return False
    r.put(x, 0, z, slab(r.rng.choice((f"{r.wood}_slab", "polished_blackstone_slab"))))
    bottles = sorted(r.rng.sample(range(3), r.rng.randint(1, 3)))
    items = [{"Slot": Byte(k), "id": "minecraft:potion", "count": 1,
              "components": {"minecraft:potion_contents": {"potion": MC + r.rng.choice(("awkward", "thick",
                                                                                         "mundane"))}}}
             for k in bottles] + [{"Slot": Byte(4), "id": "minecraft:blaze_powder", "count": r.rng.randint(1, 4)}]
    r.put(x, 1, z, s("brewing_stand", **{f"has_bottle_{k}": str(k in bottles).lower() for k in range(3)}),
          {"id": "minecraft:brewing_stand", "Items": items})
    r.info["brewing_stand"] += 1
    return True


def furnace(r, x, z, f, kind="blast_furnace"):
    """A furnace-type block with fuel in it (never an empty container), unlit (it would go out at once)."""
    if not r.free([(x, 0, z)]):
        return False
    r.put(x, 0, z, s(kind, facing=f, lit="false"),
          {"id": MC + kind, "Items": [{"Slot": Byte(1), "id": r.rng.choice(("minecraft:coal", "minecraft:blaze_rod",
                                                                            "minecraft:charcoal")),
                                      "count": r.rng.randint(2, 8)}]})
    r.info["furnace"] += 1
    return True


def single(r, x, z, state, y=0, be=None, count=None):
    if not r.free([(x, y, z)]):
        return False
    r.put(x, y, z, state, be)
    if count:
        r.info[count] += 1
    return True


def brazier(r, x, z, soul=None):
    """Soul fire on soul soil, or a campfire on a blackstone plinth (fire that never spreads)."""
    soul = r.rtype in LIT_SOUL if soul is None else soul
    if not r.free([(x, 0, z), (x, 1, z)]):
        return False
    if soul and r.rng.random() < .6:
        r.put(x, 0, z, SOUL_SOIL)
        r.put(x, 1, z, SOUL_FIRE)
    else:
        r.put(x, 0, z, r.rng.choice((CHIS, PB, PBB)))
        r.put(x, 1, z, campfire(soul, r.rng.choice(list(DIRS))))
    r.info["brazier"] += 1
    return True


def pillar(r, x, z, mat=None, h=None):
    h = r.H if h is None else h
    mat = mat or r.rng.choice((axis(MC + "polished_basalt"), axis(MC + "quartz_pillar"), CHIS, PBB))
    if not r.free([(x, y, z) for y in range(h)]):
        return False
    for y in range(h):
        r.put(x, y, z, mat)
    return True


def cobwebs(r, n):
    cells = [(int(x), y, int(z)) for x, z in np.argwhere(r.dk) for y in (r.H - 1,) if r.wall_dirs(int(x), int(z))]
    r.rng.shuffle(cells)
    k = 0
    for c in cells:
        if k >= n:
            break
        if r.free([c], floor=False):
            r.put(*c, COBWEB)
            k += 1
    r.info["cobweb"] += k


def runner(r, cells, color=None):
    """item 6: a carpet runner on an aisle's cells: it stops 2 cells short of every door, and a room that holds lava
    gets none (carpet burns beside it)."""
    if any(r.m.name(i) == MC + "lava" for i in np.unique(r.m.B)):
        return
    rug(r, [(x, z) for x, z in cells if not r.near_door(x, z, 2)], color)


# item 7: a room's palette widened at generation, by position hash, not by a processor (T5: rooms get none): what
# the user sees widens without touching a puzzle hint or a maze wall. Full plain blocks only, and never a cell with a child.
WIDEN = {PBB: [(PBB, 74), (MC + "cracked_polished_blackstone_bricks", 12), (MC + "polished_deepslate", 8),
               (MC + "deepslate_bricks", 6)],
         NB: [(NB, 74), (MC + "cracked_nether_bricks", 14), (CNB, 12)],
         RNB: [(RNB, 80), (CNB, 12), (NB, 8)],
         CHIS: [(CHIS, 86), (PB, 14)],
         QB: [(QB, 88), (QC, 12)]}


def widen(r, salt):
    """Rewrite a built room's plain masonry through WIDEN's mixes. Mob pedestals are PB, which is not widened; a cell a
    child stands on keeps its block (its jigsaw's final_state), and a block entity cell is never a plain block."""
    kept = {kit.floor_cell(c, kit.MOB_SLOT if c.kind == "mob" else SLOT_TYPES[c.kind]) for c in r.slots}
    n = 0
    for state, pairs in WIDEN.items():
        i = r.m.idx(state)
        mix = V.Mix(pairs, salt=salt)
        cells = np.argwhere(r.m.B == i)
        for x, y, z in cells:
            c = (int(x), int(y), int(z))
            if c in kept or c in r.be:
                continue
            j = int(r.m.ids(mix, [x], [y], [z])[0])
            if j != i:
                r.m.B[c] = j
                n += 1
    r.info["widened"] = n
    return n


def rug(r, cells, color=None):
    """Carpet on the floor cells that are free; never on a doorway or the cell inside it (contract rule 2: AIR)."""
    color = color or r.cloth
    for x, z in cells:
        if r.inside(x, 0, z) and r.get(x, 0, z) == AIR and (x, 0, z) not in r.hold and (x, z) not in r.lanes:
            r.put(x, 0, z, carpet(color))


def coving(r, mat=None):
    """Upside-down stairs round the top row, backs to the walls (only above 6 high: castle_research)."""
    mat = mat or "polished_blackstone_brick_stairs"
    y = r.H - 1
    n = 0
    for x, z, f in r.ring():
        if r.free([(x, y, z)], floor=False):
            r.put(x, y, z, stairs(mat, OPP[f], "top"))
            n += 1
    r.info["coving"] = n


STAND_KITS = (
    {"head": MC + "golden_helmet", "chest": MC + "golden_chestplate", "mainhand": MC + "golden_sword"},
    {"head": MC + "chainmail_helmet", "chest": MC + "chainmail_chestplate", "legs": MC + "chainmail_leggings",
     "mainhand": MC + "crossbow"},
    {"head": MC + "iron_helmet", "chest": MC + "golden_chestplate", "legs": MC + "iron_leggings",
     "feet": MC + "golden_boots", "mainhand": MC + "golden_axe"},
    {"chest": MC + "chainmail_chestplate", "mainhand": MC + "iron_sword", "offhand": MC + "shield"},
)


# ---------------------------------------------------------------- tower floors (round 7 / 9 / 11, 5 high, door north)
def _tower_common(r):
    """Door approach and the walk to the centre kept; the centre column kept clear in the small tower."""
    cx = r.W // 2
    for z in range(0, r.D // 2 + 1):
        r.keep.add((cx, z))
    if r.kind.startswith("drum"):                  # the far door's column, from the seam to the turret
        r.keep |= {(cx, z) for z in range(r.D)}
    if r.W == 7:
        r.keep |= {(cx, cx), (cx - 1, cx), (cx + 1, cx)}
    for x, z, _ in r.ring():
        if r.near_door(x, z):
            r.keep.add((x, z))


def _tower_light(r, soul=None):
    cx = r.W // 2
    if r.W >= 11 and r.rng.random() < .6:
        chandelier(r, cx, cx, arms=1, drop=0, soul=soul)
    elif r.W >= 9:
        for dx, dz in r.rng.sample([(-2, -2), (2, 2), (-2, 2), (2, -2)], 2):
            hang(r, cx + dx, cx + dz, soul)
    elif r.kind.startswith("drum"):
        for x in (1, r.W - 2):
            hang(r, x, r.D // 2, soul)
    hang(r, cx, cx, soul, drop=0)


def _segments(r):
    """Runs of 2+ consecutive wall cells sharing an inward direction: (cells, inward)."""
    out, cur = [], []
    for x, z, f in r.ring():
        if r.near_door(x, z, 1):
            if len(cur) >= 2:
                out.append(cur)
            cur = []
            continue
        if cur and (f != cur[-1][2] or abs(x - cur[-1][0]) + abs(z - cur[-1][1]) != 1):
            if len(cur) >= 2:
                out.append(cur)
            cur = []
        cur.append((x, z, f))
    if len(cur) >= 2:
        out.append(cur)
    return [([(x, z) for x, z, _ in c], c[0][2]) for c in out]


def _ledge(r, kind=None, mat=None):
    """A 3-long stone ledge on a straight wall run with a cache add-on on it (or decor when there is no run)."""
    kind = kind or tier_cache(r.rtype)
    runs = [(c, f) for c, f in _segments(r) if len(c) >= 3]
    r.rng.shuffle(runs)
    for cells, f in runs:
        i = r.rng.randint(0, len(cells) - 3)
        mid = cells[i + 1]
        under = cells[i:i + 3]
        if not r.free([(x, 0, z) for x, z in under] + [(x, y, z) for x, z in under for y in (1, 2)]):
            continue
        sup = r.rng.choice((slab("polished_blackstone_slab"), PBB, slab(f"{r.wood}_slab"), CHIS))
        for x, z in under:
            r.put(x, 0, z, sup)
        if r.addon(kind, mid[0], mid[1], 1, OPP[f]):
            for x, z in under:                       # the chest's lid opens: air above the ledge's add-on row
                r.hold.add((x, 2, z))
            return True
    return False


def _mobs(r, roles, cells):
    cells = [c for c in cells if not r.near_door(c[0], c[1], 1)]
    r.rng.shuffle(cells)
    for role in roles:
        for x, z, *_ in cells:
            if r.mob(role, x, z):
                cells = [c for c in cells if max(abs(c[0] - x), abs(c[1] - z)) > 1]
                break


def _mob_roles(r, top=False):
    n = r.rng.choice((0, 1, 1, 2))
    pool = ("guard", "patrol", "elite") if top else ("guard", "patrol")
    roles = [r.rng.choice(pool) for _ in range(n)]
    if top and "elite" not in roles:
        roles = (["elite"] + roles)[:2]
    return roles


def tower_room(r, top=False):
    """Every tower type: the wall ring furnished by type, the centre by size, light, mobs, add-ons."""
    _tower_common(r)
    t = r.rtype
    ring = [(x, z, f) for x, z, f in r.ring() if (x, z) not in r.keep]
    k = r.rng.randrange(len(ring))
    ring = ring[k:] + ring[:k]
    cx = r.W // 2
    soul = t in LIT_SOUL
    if t in ("storeroom", "armory", "barracks", "brewing", "library") and r.rng.random() < .75:
        _ledge(r)
    _mobs(r, _mob_roles(r, top), [(x, z) for x, z, _ in ring])
    tier = LOOT_TIER.get(t, "common")
    containers = 0
    for i, (x, z, f) in enumerate(ring):
        if not r.free([(x, 0, z)]):
            continue
        roll = r.rng.random()
        if t == "barracks":
            if i % 3 == 2 and containers < 2:
                containers += locker(r, x, z, f, tier)
            elif roll < .7:
                bunk(r, x, z, f)
            elif roll < .85:
                r.stand(x, z, f, r.rng.choice(STAND_KITS))
            else:
                wall_banner(r, x, 3, z, f) or crates(r, x, z, f)
        elif t == "armory":
            if i % 4 == 0 and containers < 2:
                containers += loot_chest(r, x, z, f, tier)
            elif roll < .45:
                r.stand(x, z, f, r.rng.choice(STAND_KITS))
            elif roll < .6:
                single(r, x, z, s(r.rng.choice(("anvil", "chipped_anvil", "damaged_anvil")), facing=CW[f]))
            elif roll < .7:
                single(r, x, z, s("grindstone", face="floor", facing=f))
            elif roll < .8:
                single(r, x, z, MC + "smithing_table")
            else:
                if single(r, x, z, PBB):
                    wall_banner(r, x, 3, z, f, r.cloth)
        elif t == "storeroom":
            if roll < .25 and containers < 3:
                containers += locker(r, x, z, f, tier)
            elif roll < .85:
                crates(r, x, z, f)
            else:
                single(r, x, z, MC + "cauldron")
        elif t == "brewing":
            if roll < .35:
                brew_stand(r, x, z, f)
            elif roll < .55:
                planter(r, x, z, f)
            elif roll < .7:
                single(r, x, z, MC + r.rng.choice(("cauldron", "cauldron", "lava_cauldron")), count="cauldron")
            elif roll < .85:
                shelf(r, x, z, f, 2)
            else:
                if single(r, x, z, slab(f"{r.wood}_slab")):
                    r.addon("decor", x, z, 1, "north")
        elif t == "library":
            if roll < .7:
                shelf(r, x, z, f, r.rng.randint(2, 4))
            elif roll < .85:
                single(r, x, z, s("lectern", facing=f, has_book="false", powered="false"), count="lectern")
            else:
                wall_banner(r, x, 3, z, f) or bench(r, x, z, f)
        elif t == "cells":
            pass                                  # cells are laid out below
        elif t == "shrine":
            pass
        elif t == "lookout":
            if roll < .4:
                bench(r, x, z, OPP[f])            # looking out of the window behind
            elif roll < .55:
                r.stand(x, z, f, {"head": MC + "golden_helmet", "mainhand": MC + "spyglass"})
            elif roll < .7:
                brazier(r, x, z, soul=False)
            elif roll < .85 and containers < 1:
                containers += locker(r, x, z, f, tier)
            else:
                wall_banner(r, x, 3, z, f)
    if t == "cells":
        _cells(r, ring)
    if t == "shrine":
        _shrine(r, ring)
    # the centre
    if r.W >= 9 and t in ("barracks", "library", "lookout", "armory", "brewing"):
        cc = [(cx, cx)] if r.W == 9 else [(cx, cx), (cx + 1, cx)] if r.rng.random() < .5 else [(cx, cx), (cx, cx + 1)]
        mat = None
        if t == "lookout":
            single(r, cx, cx, MC + "cartography_table")
            for d in r.rng.sample(list(DIRS), 2):
                dx, dz = DIRS[d]
                chair(r, cx + dx, cx + dz, OPP[d])
        else:
            if t == "armory":
                mat = "polished_blackstone_slab"
            if table(r, cc, mat):
                for x, z in cc:
                    for d, (dx, dz) in DIRS.items():
                        if (x + dx, z + dz) not in cc and r.rng.random() < .5:
                            chair(r, x + dx, z + dz, OPP[d])
    if r.W >= 9:
        diag = [(cx - 3, cx - 3), (cx + 3, cx - 3), (cx - 3, cx + 3), (cx + 3, cx + 3)] if r.W >= 11 else \
            r.rng.sample([(cx - 2, cx + 2), (cx + 2, cx + 2)], 1)
        for x, z in diag:
            _inner(r, t, x, z)
    if t in ("barracks", "library", "lookout") and r.W >= 9:
        rug(r, [(x, z) for x in range(cx - 1, cx + 2) for z in range(cx - 1, cx + 2)], r.cloth2)
    _tower_light(r, soul)
    if r.info["lantern"] + r.info["chandelier"] == 0:
        hang(r, cx, cx, soul)


def _inner(r, t, x, z):
    """One freestanding piece on an inner diagonal of a larger tower floor, by type."""
    f = "south" if z < r.D // 2 else "north"
    if t == "storeroom":
        crates(r, x, z, f, r.rng.randint(2, 3))
    elif t == "library":
        shelf(r, x, z, f, 3)
    elif t in ("armory", "lookout"):
        r.stand(x, z, f, r.rng.choice(STAND_KITS))
    elif t == "barracks":
        _candelabra(r, x, z)
    elif t == "brewing":
        single(r, x, z, MC + r.rng.choice(("cauldron", "lava_cauldron")), count="cauldron")
    elif t == "shrine":
        brazier(r, x, z, soul=True)
    elif t == "cells":
        if r.free([(x, r.H - 1, z), (x, r.H - 2, z)], floor=False):
            r.put(x, r.H - 1, z, CHAIN)
            r.put(x, r.H - 2, z, CHAIN)


def _cells(r, ring):
    """Prison cells: iron-bar screens split the wall ring into bays (the T6 pass joins the bars), chains, a slab bunk,
    remains; soul light."""
    cx = r.W // 2
    bays = []
    cur = []
    for x, z, f in ring:
        cur.append((x, z, f))
        if len(cur) == (2 if r.W == 7 else 3):
            bays.append(cur)
            cur = []
    for bay in bays:
        for x, z, f in bay:
            dx, dz = DIRS[f]
            fx, fz = x + dx, z + dz                       # the screen cell in front of the bay
            if (fx, fz) not in r.keep and r.free([(fx, y, fz) for y in range(r.H)]):
                for y in range(r.H):
                    r.put(fx, y, fz, BARS)
                r.info["bars"] += 1
                break
        x, z, f = bay[-1]
        roll = r.rng.random()
        if roll < .4:
            single(r, x, z, slab(f"{r.wood}_slab"), count="bunk")
        elif roll < .7:
            single(r, x, z, s("skeleton_skull", powered="false", rotation=str(ROT16[f])), count="remains")
        else:
            single(r, x, z, axis(BONE, r.rng.choice("xz")), count="remains")
        x, z, f = bay[0]
        if r.free([(x, r.H - 1, z), (x, r.H - 2, z)], floor=False):
            r.put(x, r.H - 1, z, CHAIN)
            r.put(x, r.H - 2, z, CHAIN)
    cobwebs(r, r.rng.randint(1, 3))
    for dx, dz in ((-2, -2), (2, 2), (-2, 2), (2, -2)) if r.W >= 11 else ():
        hang(r, cx + dx, cx + dz, True)
    if r.free([(cx, 0, cx + 1)]) and r.W >= 9:
        chair(r, cx, cx + 1, "north")


def _shrine(r, ring):
    """An altar opposite the door: chiseled base, crying obsidian and gilded reredos, soul light, kneelers."""
    cx = r.W // 2
    far = r.D - 1
    alt = [(x, z) for x, z, f in ring if z == far or (z == far - 1 and abs(x - cx) <= 1)]
    ax_, az_ = cx, far
    if r.free([(ax_, y, az_) for y in range(4)]):
        r.put(ax_, 0, az_, CHIS)
        r.addon("altar", ax_, az_, 1, "north")
        if r.free([(ax_, 2, az_)], floor=False):
            r.put(ax_, 2, az_, CRY)
        if r.free([(ax_, 3, az_)], floor=False):
            r.put(ax_, 3, az_, GILD if r.rng.random() < .5 else CHIS)
    for dx in (-1, 1):
        x = ax_ + dx
        if r.free([(x, 0, far)]):
            r.put(x, 0, far, slab("polished_blackstone_slab"))
            if r.rng.random() < .7:
                r.put(x, 1, far, candle(r.rng.choice(("black", "purple", "white", "")), r.rng.randint(2, 4)))
    for x, z, f in ring:
        if (x, z) in alt:
            continue
        roll = r.rng.random()
        if roll < .3:
            brazier(r, x, z, soul=True)
        elif roll < .5:
            if r.free([(x, 0, z)]):
                wall_banner(r, x, 3, z, f, r.cloth)
        elif roll < .7:
            single(r, x, z, s("skeleton_skull", powered="false", rotation=str(ROT16[f])))
    for dx in (-1, 0, 1) if r.W >= 9 else (0,):
        x, z = cx + dx, far - 2
        if (x, z) not in r.keep and r.free([(x, 0, z)]):
            r.put(x, 0, z, stairs("polished_blackstone_stairs", "north"))  # kneel facing the altar


TOWER_TYPES = ("barracks", "armory", "storeroom", "brewing", "library", "cells", "shrine", "lookout")


# ---------------------------------------------------------------- the drum's lookout (8 x 5 x 5; seam at z 0)
def lookout_room(r):
    """the top storey of the keep's drum, one half: the shell's windows stand all round it (local rows 1..3), so
    everything here stays low and the walls stay free. Seats under the windows, the watch's spyglass stand and its
    chest, a chart table with a stool, a rug, lanterns overhead."""
    _tower_common(r)
    rng = r.rng
    ring = [(x, z, f) for x, z, f in r.ring() if (x, z) not in r.keep]
    rng.shuffle(ring)
    tx = rng.choice((2, r.W - 3))                      # the chart table, clear of the door column
    if single(r, tx, 2, MC + "cartography_table"):
        chair(r, tx, 3, "north")
    rug(r, [(x, z) for x in range(1, r.W - 1) for z in range(1, r.D - 1)], r.cloth)
    _mobs(r, _mob_roles(r), [(x, z) for x, z, _ in ring])
    stood = chest_ = False
    for x, z, f in ring:
        if not r.free([(x, 0, z)]):
            continue
        if not chest_:
            chest_ = locker(r, x, z, f, "common")
        elif not stood:
            stood = r.stand(x, z, f, {"head": MC + "golden_helmet", "mainhand": MC + "spyglass"})
        elif rng.random() < .55:
            bench(r, x, z, OPP[f])                     # looking out of the window behind
    _tower_light(r, False)


# ---------------------------------------------------------------- the keep halves (21 x H x 17; seam at z 0)
def _keep_common(r, hall=False):
    """Aisles joining every opening: the row behind the seam (z 1), the turret aisle (x 8..10), and the hall's cross
    aisle (z 7..9) to its two side doors."""
    for x in range(1, r.W - 1):
        r.keep.add((x, 1))
    for z in range(0, r.D):
        for x in (8, 9, 10):
            r.keep.add((x, z))
    if hall:
        for x in range(0, r.W):
            for z in (7, 8, 9):
                r.keep.add((x, z))
        for z in range(0, 3):
            r.keep.add((10, z))


def _wall_lights(r, soul=None, step=4, y=None):
    """Lanterns on short chains along the walls (wall sconces have no block of their own)."""
    y_drop = 0 if r.H <= 6 else 1
    for x, z, f in r.ring():
        if (x + z) % step == 0 and not r.near_door(x, z, 1):
            dx, dz = DIRS[f]
            hang(r, x + dx, z + dz, soul, drop=y_drop)


def _pilasters(r, every=5, mat=None):
    """Wall shafts up to the cove, one cell into the room, skipping the doors."""
    mat = mat or r.rng.choice((CHIS, axis(MC + "polished_basalt"), axis(MC + "quartz_pillar")))
    n = 0
    for x, z, f in r.ring():
        on = (z in (0, r.D - 1) and x % every == 2) or (x in (0, r.W - 1) and z % every == 2)
        if on and not r.near_door(x, z, 1) and (x, z) not in r.keep:
            if pillar(r, x, z, mat, r.H - 1):
                n += 1
    r.info["pilaster"] = n


def hall_room(r, half):
    """F0, 12 high. dais: the high table and the throne on a dais by the end wall, a hearth; feast: long tables with
    benches. Both: coving, pilasters, chandeliers, banners, a runner on the aisles."""
    _keep_common(r, hall=True)
    rng = r.rng
    if half == "dais":                                 # the dais holds the south-east: the hearth goes west
        hx, hz = 0, rng.choice((3, 4, 12, 13))
    else:
        hx, hz = rng.choice((0, r.W - 1)), rng.choice((3, 4, 12, 13))
    hearth(r, hx, hz)
    _pilasters(r, every=rng.choice((4, 5)))
    coving(r, rng.choice(("polished_blackstone_brick_stairs", "nether_brick_stairs", f"{r.wood}_stairs")))
    rug(r, [(x, z) for x in (9,) for z in range(1, r.D)], r.cloth)
    rug(r, [(x, 8) for x in range(1, r.W - 1)], r.cloth)
    if half == "dais":
        _dais(r)
        if hz > 8:
            _solar(r, 1, 6, 2, 6)
        else:
            _solar(r, 1, 6, 11, 15)
        for x in range(12, 16):                       # a sideboard of plate against the arcade piers
            if r.free([(x, 0, 0), (x, 1, 0)]):
                r.put(x, 0, 0, slab(f"{r.wood}_slab"))
                if rng.random() < .6:
                    r.addon("decor", x, 0, 1, "north")
        for z in (3, 5):
            r.stand(19, z, "west", rng.choice(STAND_KITS))
        _candelabra(r, 18, 2)
    else:
        _feast(r)
        for x in (0, r.W - 1):                        # sideboards along the end walls, clear of the hearth
            for z in list(range(2, 6)) + list(range(11, 15)):
                if abs(z - hz) > 1 or x != hx:
                    if r.free([(x, 0, z), (x, 1, z)]) and rng.random() < .55:
                        r.put(x, 0, z, slab(rng.choice((f"{r.wood}_slab", "polished_blackstone_slab"))))
                        r.addon("decor", x, z, 1, "north")
        for x, z in ((1, 1), (19, 1), (1, 15), (19, 15)):
            _candelabra(r, x, z + (1 if z == 1 else 0))
    if hx == 0 and half == "dais":                    # benches drawn up to the fire
        for dz in (-1, 0, 1):
            chair(r, 3, hz + dz, "west")
    for x, z in ((4, 4), (15, 4), (4, 12)) if half == "feast" else ((4, 4), (15, 4)):
        chandelier(r, x, z, arms=1, drop=rng.randint(2, 4))
    chandelier(r, 9, 8, arms=rng.choice((1, 2)), drop=rng.randint(3, 5))
    for x, z, f in r.ring():
        if (x + 2 * z) % 6 == 1 and not r.near_door(x, z, 2):
            wall_banner(r, x, rng.choice((6, 7)), z, f, rng.choice((r.cloth, r.cloth2)))
    n = rng.choice((0, 1, 2))
    _mobs(r, ["guard"] * n, [(x, z) for x, z, f in r.ring() if (x, z) not in r.keep])


def _dais(r):
    """The dais: x 12..19, z 11..16 (clear of the turret aisle), stepped from the hall."""
    rng = r.rng
    x0, x1, z0, z1 = 12, 19, 11, 16
    top = slab("polished_blackstone_slab", "double") if rng.random() < .5 else PBB
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            if (x, z) not in r.keep:
                r.put(x, 0, z, top)
    for x in range(x0, x1 + 1):                       # steps up onto the dais from the hall and the aisle
        r.put(x, 0, z0 - 1, stairs("polished_blackstone_stairs", "south"))
    for z in range(z0, z1 + 1):
        r.put(x0 - 1, 0, z, stairs("polished_blackstone_stairs", "east"))
    # the high table (on the dais: y 1) and the throne behind it
    for x in range(x0 + 1, x1):
        r.put(x, 1, 13, slab(f"{r.wood}_slab"))
        if rng.random() < .5:
            r.addon("decor", x, 13, 2, "north")
    tx = rng.choice((15, 16))
    for x in range(x0 + 1, x1):
        if x != tx and rng.random() < .8:
            r.put(x, 1, 14, stairs(f"{r.wood}_stairs", "south"))
    r.put(tx, 1, 14, stairs(rng.choice(("polished_blackstone_stairs", f"{r.wood}_stairs")), "south"))
    for d in ("east", "west"):
        dx = DIRS[d][0]
        r.put(tx + dx, 1, 14, trapdoor(r.wood, d))
    back = rng.choice((GILD, CHIS, GOLD))
    for y in (1, 2, 3):
        r.put(tx, y, 15, back if y < 3 else CHIS)
    r.put(tx, 4, 15, stairs("polished_blackstone_stairs", "south", "top"))
    for x in (tx - 1, tx + 1):
        r.put(x, 4, 15, stairs("polished_blackstone_stairs", "south", "top"))
    wall_banner(r, tx, 6, 16, "north", r.cloth)
    for x in (tx - 2, tx + 2):
        if x0 <= x <= x1:
            wall_banner(r, x, 5, 16, "north", r.cloth2)
    for x in (x0, x1):
        if r.free([(x, 1, 15), (x, 2, 15)], floor=False):
            r.put(x, 1, 15, PB)
            r.put(x, 2, 15, lantern())
    for x, z in ((x0, 12), (x1, 12)):                 # guards of honour at the dais ends (stand on the dais)
        if r.free([(x, 1, z), (x, 2, z)], floor=False):
            r.hold |= {(x, 1, z), (x, 2, z)}
            r.ents.append(([x + 0.5, 1.0, z + 0.5], [x, 1, z], {
                "id": "minecraft:armor_stand", "ShowArms": True, "Rotation": [YAW["north"], 0.0],
                "equipment": {k: {"id": v, "count": 1} for k, v in rng.choice(STAND_KITS).items()}}))
            r.info["armour_stand"] += 1
    _ledge_square(r, [(x, 16) for x in range(1, 7)], "north", "cache_armory")


def hearth(r, xw, zc):
    """A hooded fireplace on the end wall x = xw: the chimney breast up to the cove, nether-brick cheeks, a campfire
    (fire that never spreads) under a hood of upside-down stairs, a mantel with candles."""
    inn = "east" if xw == 0 else "west"
    xi = xw + (1 if xw == 0 else -1)
    zs = (zc - 1, zc, zc + 1)
    if not r.free([(xw, y, z) for y in range(r.H - 1) for z in zs] + [(xi, y, z) for y in range(4) for z in zs]):
        return False
    for y in range(r.H - 1):
        for z in zs:
            r.put(xw, y, z, NB)
    r.put(xi, 0, zc, campfire(False, inn))
    for z in (zc - 1, zc + 1):
        r.put(xi, 0, z, NB)
        r.put(xi, 1, z, NB)
    for z in zs:
        r.put(xi, 2, z, stairs("nether_brick_stairs", OPP[inn], "top"))
        r.put(xi, 3, z, NB if z == zc else slab("nether_brick_slab", "bottom"))
    if r.free([(xi, 4, zc)], floor=False):
        r.put(xi, 4, zc, candle(r.rng.choice(CANDLES), 3))
    r.info["hearth"] += 1
    return True


def _candelabra(r, x, z):
    """A standing candelabrum: a blackstone wall post with lit candles on it."""
    if not r.free([(x, y, z) for y in range(3)]):
        return False
    r.put(x, 0, z, V.wall_state(MC + "polished_blackstone_wall"))
    r.put(x, 1, z, V.fence(MC + "nether_brick_fence"))
    r.put(x, 2, z, candle(r.rng.choice(CANDLES), 4))
    r.info["candelabra"] += 1
    return True


def _solar(r, x0, x1, z0, z1):
    """A sitting corner of the hall: a rug, a low table with its decor, two armchairs, a bookcase, a candelabrum."""
    tx, tz = (x0 + x1) // 2, (z0 + z1) // 2
    rug(r, [(x, z) for x in range(tx - 2, tx + 3) for z in range(tz - 1, tz + 2)], r.cloth2)
    if table(r, [(tx, tz)], decor=1.0):
        chair(r, tx - 1, tz, "east", arms=True)
        chair(r, tx + 1, tz, "west", arms=True)
    for z in range(z0, z1 + 1):
        if z % 2 == 0 and x0 >= 1:
            shelf(r, x0 - 1, z, "east", 3)
    _candelabra(r, x1, z0)


def _feast(r):
    """Two long tables with benches, a sideboard, barrels from the kitchen."""
    rng = r.rng
    for tx, runs in ((4, ((2, 6), (10, 15))), (15, ((2, 6), (10, 15)))):
        for z0, z1 in runs:
            cells = [(tx, z) for z in range(z0, z1 + 1)]
            if not table(r, cells, decor=.45):
                continue
            for z in range(z0, z1 + 1):
                if rng.random() < .85:
                    chair(r, tx - 1, z, "east")
                if rng.random() < .85:
                    chair(r, tx + 1, z, "west")
            if rng.random() < .6:
                chair(r, tx, z1 + 1, "north", arms=True)
    for x in (12, 13, 14, 16, 17, 18):
        if r.free([(x, 0, 16)]) and rng.random() < .3:
            locker(r, x, 16, "north", "common")
    _ledge_square(r, [(x, 16) for x in range(1, 7)], "north", "cache_common")
    for z in (3, 13):
        if r.free([(0, 0, z), (0, 1, z)]):
            r.put(0, 0, z, PBB)
            r.put(0, 1, z, lantern())


def _ledge_square(r, run, f_wall, kind):
    """A cache ledge along a straight wall run of a square room."""
    cand = [run[i:i + 3] for i in range(len(run) - 2)]
    r.rng.shuffle(cand)
    for under in cand:
        if not r.free([(x, y, z) for x, z in under for y in (0, 1, 2)]):
            continue
        sup = r.rng.choice((PBB, slab("polished_blackstone_slab"), CHIS, slab(f"{r.wood}_slab")))
        for x, z in under:
            r.put(x, 0, z, sup)
        if r.addon(kind, under[1][0], under[1][1], 1, f_wall):
            for x, z in under:
                r.hold.add((x, 2, z))
            return True
    return False


def ante_room(r):
    """F2 west half: the antechamber before the F3 stair - benches along the walls, columns, a lectern, a guard."""
    _keep_common(r)
    rng = r.rng
    rug(r, [(9, z) for z in range(1, r.D)], r.cloth)
    cols = [(5, 5), (13, 5), (5, 12), (14, 12)]
    mat = rng.choice((axis(MC + "polished_basalt"), axis(MC + "quartz_pillar"), CHIS))
    for x, z in cols:
        pillar(r, x, z, mat)
    for x, z, f in r.ring():
        if (x, z) in r.keep or r.near_door(x, z, 1):
            continue
        roll = rng.random()
        if roll < .35 and z not in (0,):
            bench(r, x, z, f)
        elif roll < .45:
            r.stand(x, z, f, rng.choice(STAND_KITS))
        elif roll < .55:
            single(r, x, z, s("potted_" + rng.choice(("crimson_fungus", "warped_fungus", "crimson_roots",
                                                       "warped_roots"))))
        if (x * 3 + z) % 7 == 0:
            wall_banner(r, x, rng.choice((3, 4)), z, f)
    single(r, 14, 9, s("lectern", facing="west", has_book="false", powered="false"), count="lectern")
    table(r, [(15, 3), (16, 3)], decor=.7)
    _ledge_square(r, [(x, 16) for x in range(12, 20)], "north", "cache_common")
    chandelier(r, 9, 8, arms=1, drop=rng.randint(1, 2), soul=False)
    for x, z in ((4, 8), (15, 8), (9, 3), (9, 13), (4, 3), (15, 14)):
        hang(r, x, z, False, drop=rng.randint(0, 2))
    _mobs(r, ["guard"] if rng.random() < .6 else [], [(x, z) for x, z, f in r.ring() if (x, z) not in r.keep])


def upper_room(r, half):
    """F3: the treasury (scaffold_trial's vaults on plinths, gold, an elite trial spawner) or the chapel (an altar of
    crying obsidian and gilded blackstone, pews, soul fire)."""
    _keep_common(r)
    rng = r.rng
    if half == "treasury":
        bes = _bes()
        import assets as A
        vaults = [("treasury", 3), ("treasury", 6), ("elite", 15)] if rng.random() < .5 else \
                 [("elite", 3), ("treasury", 14), ("treasury", 17)]
        for name, x in vaults:
            if r.free([(x, 0, 16), (x, 1, 16)]):
                st, nbt = A.vault(name, "north", bes)
                r.put(x, 0, 16, st, nbt)
                r.info[f"vault_{name}"] += 1
                for dx in (-1, 1):
                    if r.free([(x + dx, 0, 16)]):
                        r.put(x + dx, 0, 16, GILD if rng.random() < .5 else CHIS)
                        if rng.random() < .6:
                            r.put(x + dx, 1, 16, candle(rng.choice(("yellow", "orange", "")), rng.randint(1, 4)))
        heaps = [(rng.randint(2, 5), rng.randint(3, 6)), (rng.randint(14, 18), rng.randint(3, 7)),
                 (rng.randint(14, 17), rng.randint(9, 12))]
        for hx_, hz_ in heaps:                          # heaps: tallest at the centre, spilling outward
            for dx in range(-2, 3):
                for dz in range(-2, 3):
                    x, z = hx_ + dx, hz_ + dz
                    d = max(abs(dx), abs(dz))
                    h = (3 - d) if rng.random() < .8 else max(0, 2 - d)
                    if h <= 0 or not r.free([(x, y, z) for y in range(h)] + [(x, h, z)]):
                        continue
                    for y in range(h):
                        r.put(x, y, z, rng.choice((GOLD, RAW_GOLD, GILD, GILD, GOLD)))
                    if rng.random() < .25:
                        r.put(x, h, z, candle("yellow", rng.randint(1, 3)))
        dais = [(x, z) for x in (3, 4, 5) for z in (10, 11, 12)]
        if r.free([(x, y, z) for x, z in dais for y in (0, 1, 2)]):
            for x, z in dais:
                r.put(x, 0, z, GILD if (x + z) % 2 else CHIS)
            r.hold |= {(4, 1, 11), (4, 2, 11)}
            r.ents.append(([4.5, 1.0, 11.5], [4, 1, 11], {
                "id": "minecraft:armor_stand", "ShowArms": True, "Rotation": [YAW["north"], 0.0],
                "equipment": {"head": {"id": MC + "golden_helmet", "count": 1},
                              "chest": {"id": MC + "golden_chestplate", "count": 1},
                              "mainhand": {"id": MC + "golden_sword", "count": 1}}}))
            r.info["armour_stand"] += 1
            for x, z in ((3, 10), (5, 12)):
                r.put(x, 1, z, lantern())
        if rng.random() < .6:
            loot_chest(r, rng.choice((2, 18)), 4, "south", "treasury")
        for x, z in ((4, 8), (15, 8)):
            chandelier(r, x, z, arms=1, drop=rng.randint(1, 2), soul=False)
        _mobs(r, ["elite"] + (["guard"] if rng.random() < .5 else []),
              [(x, z) for x in (5, 6, 13, 14) for z in (10, 11, 12)])
        runner(r, [(9, z) for z in range(1, r.D)], r.cloth)
        r.info["treasury"] += 1
    else:
        for x in range(12, 19):
            for z in (15,):
                r.put(x, 0, z, CHIS if x in (12, 18) else PBB)
        ax_ = 15
        r.put(ax_, 0, 16, CHIS)
        for y in (1, 2, 3, 4):
            r.put(ax_, y, 16, CRY if y in (1, 3) else GILD)
        r.put(ax_, 5, 16, stairs("polished_blackstone_stairs", "north", "top"))
        for x in (13, 14, 16, 17):
            r.addon("altar", x, 15, 1, "north")
        for x in (12, 18):
            if r.free([(x, 1, 15), (x, 2, 15)], floor=False):
                r.put(x, 1, 15, SOUL_SOIL)
                r.put(x, 2, 15, SOUL_FIRE)
        for z in range(5, 13, 2):
            for x in range(12, 19):
                if x != 15 and r.free([(x, 0, z)]) and rng.random() < .9:
                    r.put(x, 0, z, stairs(f"{r.wood}_stairs", "north"))
        col = rng.choice((axis(MC + "quartz_pillar"), axis(MC + "polished_basalt"), CHIS))
        for x in (7, 11):                              # the nave arcade either side of the aisle
            for z in (3, 7, 11):
                pillar(r, x, z, col)
        for x in range(2, 6):                          # the side altar in the west aisle, pews facing it
            r.put(x, 0, 15, CHIS if x in (2, 5) else PBB)
            if x in (3, 4):
                r.addon("altar", x, 15, 1, "north")
        for y in (1, 2, 3):
            if r.free([(3, y, 16), (4, y, 16)], floor=False):
                r.put(3, y, 16, CRY if y == 2 else GILD)
                r.put(4, y, 16, CRY if y == 2 else GILD)
        for z in range(5, 13, 2):
            for x in range(2, 7):
                if x != 4 and r.free([(x, 0, z)]) and rng.random() < .85:
                    r.put(x, 0, z, stairs(f"{r.wood}_stairs", "north"))
        for z in (4, 8, 12):
            brazier(r, 1, z, soul=True)
        if r.free([(6, 0, 14)]):
            r.put(6, 0, 14, s("respawn_anchor", charges=str(rng.randint(1, 3))))
            r.info["respawn_anchor"] += 1
        for x, z, f in r.ring():
            if (x + z) % 5 == 0 and not r.near_door(x, z, 1) and (x, z) not in r.keep:
                wall_banner(r, x, rng.choice((4, 5)), z, f, rng.choice(("black", "purple")))
        for x, z in ((15, 4), (15, 11), (4, 8), (4, 3), (4, 13), (9, 8)):
            hang(r, x, z, True, drop=rng.randint(1, 3))
        _mobs(r, [rng.choice(("guard", "elite"))] if rng.random() < .7 else [],
              [(x, z) for x in (12, 18) for z in (4, 13)])
        runner(r, [(9, z) for z in range(1, r.D)], r.cloth)
        r.info["chapel"] += 1


def crypt_room(r, half):
    """Under the ward floor, 5 high, soul-lit. crypt: tombs in rows with effigy skulls, grave goods; ossuary: walls of
    bone with skull niches, a charnel pillar."""
    _keep_common(r)
    rng = r.rng
    if half == "crypt":
        lid = rng.choice(("polished_blackstone_slab", "polished_blackstone_brick_slab", "nether_brick_slab"))
        stone = V.Mix([(PBB, 70), (MC + "cracked_polished_blackstone_bricks", 20), (PB, 10)], salt=rng.randint(0, 99))
        for x, z, f in r.ring():                       # loculi: the walls stacked with stone, a niche every few
            if (x, z) in r.keep or r.near_door(x, z, 1):
                continue
            for y in range(r.H):
                if not r.free([(x, y, z)], floor=False):
                    continue
                if y in (1, 3) and (x + z + y) % 3 == 0:
                    r.put(x, y, z, s(rng.choice(("skeleton_skull", "skeleton_skull", "wither_skeleton_skull")),
                                     powered="false", rotation=str(ROT16[f])) if rng.random() < .7 else
                          lantern(True))
                else:
                    r.put(x, y, z, r.pal.string(int(r.m.ids(stone, [x], [y], [z])[0])))
        for x0 in (2, 5, 12, 15):                      # rows of tombs, an aisle between each pair of rows
            for z in range(3, r.D - 2, 2):
                if rng.random() < .8:
                    _tomb(r, x0, z, lid)
        if rng.random() < .7:
            loot_chest(r, rng.choice((1, 19)), rng.choice((6, 12)), rng.choice(("east", "west")), "common")
        cobwebs(r, rng.randint(3, 7))
    else:
        for x, z, f in r.ring():
            if (x, z) in r.keep or r.near_door(x, z, 1):
                continue
            for y in range(r.H):
                if not r.free([(x, y, z)], floor=False):
                    continue
                if y in (1, 3) and rng.random() < .35:
                    if rng.random() < .3:
                        r.put(x, y, z, lantern(True))
                    else:
                        skull = rng.choice(("skeleton_skull", "skeleton_skull", "wither_skeleton_skull"))
                        r.put(x, y, z, s(skull, powered="false", rotation=str(ROT16[f])))
                else:
                    r.put(x, y, z, axis(BONE, rng.choice("xyz")))
        for x, z in ((5, 5), (14, 5), (5, 12), (14, 12)):
            pillar(r, x, z, axis(BONE, "y"))
        for cx_, cz_ in ((3, 9), (16, 9), (4, 3), (15, 14)):     # charnel heaps: bone stacks with skulls on top
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    x, z = cx_ + dx, cz_ + dz
                    h = 2 if (dx, dz) == (0, 0) else int(rng.random() < .6)
                    if h and r.free([(x, y, z) for y in range(h + 1)]):
                        for y in range(h):
                            r.put(x, y, z, axis(BONE, rng.choice("xyz")))
                        if rng.random() < .5:
                            r.put(x, h, z, s(rng.choice(("skeleton_skull", "wither_skeleton_skull")), powered="false",
                                             rotation=str(rng.randint(0, 15))))
        if rng.random() < .7:
            loot_chest(r, rng.choice((3, 16)), 3, "south", "common")
        cobwebs(r, rng.randint(1, 4))
    for x, z in ((4, 8), (15, 8), (9, 4), (9, 12), (4, 2), (15, 2), (4, 14), (15, 14), (1, 8), (19, 8)):
        hang(r, x, z, True, drop=1 if x in (1, 19) else 0)
    for x, z in ((2, 1), (18, 1)):
        if rng.random() < .5:
            brazier(r, x, z + 1, soul=True)
    _mobs(r, rng.sample(("guard", "patrol"), rng.choice((0, 1, 2))),
          [(x, z) for x in (6, 7, 12, 13) for z in (3, 9, 14)])
    runner(r, [(9, z) for z in range(1, r.D)], r.cloth)


def _tomb(r, x, z, lid):
    cells = [(x, 0, z), (x + 1, 0, z), (x, 1, z), (x + 1, 1, z)]
    if not r.free(cells):
        return False
    base = r.rng.choice((PBB, CHIS, NB))
    r.put(x, 0, z, base)
    r.put(x + 1, 0, z, base)
    r.put(x, 1, z, slab(lid, "bottom"))
    r.put(x + 1, 1, z, slab(lid, "bottom") if r.rng.random() < .5 else
          s(r.rng.choice(("skeleton_skull", "wither_skeleton_skull")), powered="false", rotation=str(r.rng.choice(
              (4, 12)))))
    if r.rng.random() < .35 and r.get(x, 1, z) != AIR:      # a soul light on the lid
        r.addon("altar", x, z, 2, "north")
    r.info["tomb"] += 1
    return True


# ---------------------------------------------------------------- wings and the gatehouse room (door at (c, 0))
def _wing_common(r, z_end):
    """The wing's aisle: the door column (3 wide in the large wing) from the door to z_end, and the cross aisle between
    the side doors, 3 wide as they are (item 3: on the doors' row, not D // 2, which is a pier in wing_l)."""
    cx = r.W // 2
    for z in range(z_end):
        for x in (cx - 1, cx, cx + 1) if r.W >= 11 else (cx,):
            r.keep.add((x, z))
    zs = C.WING_SIDE_Z[r.kind]
    for x in range(r.W):
        for z in (zs - 1, zs, zs + 1):
            r.keep.add((x, z))


LAVA = s("lava", level="0")


def wing_room(r, kind):
    """kitchen, forge (a lava channel held by its own kerbs, T8), strider stable (template striders in lava troughs
    behind a rail), chapel. The door is at (cx, 0); the working end is the far wall."""
    rng = r.rng
    W, H, D = r.W, r.H, r.D
    cx = W // 2
    if kind == "kitchen":
        _wing_common(r, D - 1)
        z = D - 1                                      # the hearth: campfires under a hood, the chimney breast over it
        for x in range(1, W - 1):
            r.put(x, 0, z, campfire(False, "north") if x % 2 else NB)
        for x in range(W):
            r.put(x, 2, z, stairs("nether_brick_stairs", "south", "top"))
            for y in range(3, H):
                r.put(x, y, z, NB)
        for x in (0, W - 1):
            r.put(x, 0, z, NB)
            r.put(x, 1, z, NB)
            furnace(r, x, D - 2, "east" if x == 0 else "west", "smoker")
        for x, f in ((0, "east"), (W - 1, "west")):    # counters, stores and pots along the side walls
            for z in range(2, D - 3):
                roll = rng.random()
                if roll < .45:
                    if single(r, x, z, slab(rng.choice((f"{r.wood}_slab", "polished_blackstone_slab")))):
                        r.addon("decor", x, z, 1, "north")
                elif roll < .65:
                    locker(r, x, z, f, "common")
                elif roll < .8:
                    single(r, x, z, MC + rng.choice(("cauldron", "lava_cauldron")))
                else:
                    crates(r, x, z, f, 2)
        if W >= 11:
            zs = C.WING_SIDE_Z[r.kind]
            table(r, [(cx + 2, z) for z in range(4, zs - 1)], decor=.5)
            table(r, [(cx + 2, z) for z in range(zs + 2, D - 4)], decor=.5)
        for z in range(3, D - 2, 4):
            hang(r, cx, z, False, drop=rng.randint(0, 1))
        runner(r, [(cx, z) for z in range(D - 1)], r.cloth)
    elif kind == "forge":
        z0 = D - 3                                     # the channel row; kerbs at z0 - 1 and z0 + 1
        _wing_common(r, z0 - 1)
        for x in range(W):
            r.put(x, 0, z0 - 1, PBB)
            r.put(x, 0, z0 + 1, PBB)
            r.put(x, 0, z0, LAVA if 0 < x < W - 1 else PBB)
            r.put(x, 0, z0 + 2, PBB)
            r.put(x, 1, z0 + 1, BARS if x % 2 else NB)
            r.put(x, 2, z0 + 1, stairs("nether_brick_stairs", "south", "top"))
            for y in range(1, H):
                if y > 2:
                    r.put(x, y, z0 + 1, NB)
                r.put(x, y, z0 + 2, NB)
        side = [(0, z, "east") for z in range(2, z0 - 1)] + [(W - 1, z, "west") for z in range(2, z0 - 1)]
        rng.shuffle(side)
        n_chest = 0
        for x, z, f in side:
            roll = rng.random()
            if roll < .2:
                furnace(r, x, z, f, "blast_furnace")
            elif roll < .35:
                single(r, x, z, s(rng.choice(("anvil", "chipped_anvil")), facing=CW[f]))
            elif roll < .5:
                single(r, x, z, MC + "lava_cauldron")
            elif roll < .6:
                single(r, x, z, MC + "cauldron")
            elif roll < .7:
                single(r, x, z, s("grindstone", face="floor", facing=f))
            elif roll < .8 and n_chest < 1:
                n_chest += loot_chest(r, x, z, f, "armory")
            elif roll < .9:
                r.stand(x, z, f, rng.choice(STAND_KITS))
            else:
                single(r, x, z, s("damaged_anvil", facing=CW[f]))
        if n_chest == 0:
            for x, z, f in side:
                if loot_chest(r, x, z, f, "armory"):
                    break
        if W >= 11:
            single(r, cx + 2, z0 - 3, s("anvil", facing="east"))
        for z in range(2, z0 - 1, 3):
            hang(r, cx, z, False, drop=1)
    elif kind == "stable":
        _wing_common(r, D)
        zs = C.WING_SIDE_Z[r.kind]
        for z0 in range(3, D - 2, 3):                  # stalls: kerb, a 2-long lava trough, a railed kerb in front
            if z0 - 1 <= zs + 1 and z0 + 2 >= zs - 1:  # item 3: only a bay touching the cross aisle is left out
                continue
            for side in (-1, 1):
                back, trough, rail = (0, 1, 2) if side < 0 else (W - 1, W - 2, W - 3)
                for z in (z0 - 1, z0, z0 + 1, z0 + 2):
                    r.put(back, 0, z, PBB)
                for z in (z0, z0 + 1):
                    r.put(trough, 0, z, LAVA)
                    r.put(rail, 0, z, PBB)
                    r.put(rail, 1, z, V.fence(MC + f"{r.wood}_fence"))
                for z in (z0 - 1, z0 + 2):
                    if r.get(trough, 0, z) == AIR:
                        r.put(trough, 0, z, PBB)
                        r.put(trough, 1, z, V.fence(MC + f"{r.wood}_fence"))
                    if r.get(rail, 0, z) == AIR:
                        r.put(rail, 0, z, PBB)
                        r.put(rail, 1, z, V.fence(MC + f"{r.wood}_fence"))
                if rng.random() < .8:
                    r.ents.append(([trough + 0.5, 0.0, z0 + 1.0], [trough, 0, z0], {
                        "id": "minecraft:strider", "PersistenceRequired": True,
                        "Rotation": [YAW["east" if side < 0 else "west"], 0.0]}))
                    r.info["strider"] += 1
        for z in range(2, D - 1, 4):
            hang(r, cx, z, False, drop=0)
        for x, z in ((cx - 2, D - 1), (cx + 2, D - 1)):
            single(r, x, z, s("potted_warped_fungus"))
    elif kind == "chapel":
        z_alt = D - 2
        _wing_common(r, z_alt - 1)
        r.put(cx, 0, z_alt, CHIS)
        r.addon("altar", cx, z_alt, 1, "north")
        for y in range(4):
            r.put(cx, y, D - 1, CRY if y in (1, 3) else GILD)
        r.put(cx, 4, D - 1, stairs("polished_blackstone_stairs", "north", "top"))
        for dx in (-2, -1, 1, 2):
            x = cx + dx
            if 0 <= x < W and r.free([(x, 0, z_alt)]):
                r.put(x, 0, z_alt, slab("polished_blackstone_slab"))
                if abs(dx) == 1:
                    r.addon("altar", x, z_alt, 1, "north")
                else:
                    r.put(x, 1, z_alt, candle(rng.choice(("black", "purple", "white")), rng.randint(2, 4)))
        for z in range(2, z_alt - 1, 2):              # pews facing the altar
            for x in range(W):
                if (x, z) not in r.keep and rng.random() < .9:
                    single(r, x, z, stairs(f"{r.wood}_stairs", "north"))
        for x in (0, W - 1):
            for z in (1, D - 2):
                brazier(r, x, z, soul=True)
        for x, z, f in r.ring():
            if (x + z) % 4 == 0 and not r.near_door(x, z, 1):
                wall_banner(r, x, H - 2, z, f, rng.choice(("black", "purple", "gray")))
        for z in range(3, D - 2, 4):
            hang(r, cx, z, True, drop=rng.randint(0, 2))
    n = rng.choice((0, 1, 1, 2)) if kind != "stable" else rng.choice((0, 1))
    _mobs(r, [rng.choice(("guard", "patrol")) for _ in range(n)],
          [(x, z) for x, z, f in r.ring() if (x, z) not in r.keep and z < D - 3])
    if kind == "chapel":
        runner(r, [(cx, z) for z in range(D - 3)], r.cloth)


def guard_room(r):
    """Over the gate passage: the centre strip (over the murder holes) stays open; a table, weapon stands, the
    portcullis winch, a brazier, the armory chest."""
    rng = r.rng
    W, H, D = r.W, r.H, r.D
    for x in (3, 4, 5):
        for z in range(D):
            r.keep.add((x, z))
    tz = rng.choice((2, 3))
    table(r, [(1, tz), (1, tz + 1)], decor=.7)
    chair(r, 2, tz, "west")
    chair(r, 0, tz + 2, "north")
    for z in (1, 3, 5):
        if rng.random() < .7:
            r.stand(W - 1, z, "west", rng.choice(STAND_KITS))
    # the winch: a grindstone drum with chains up to the ceiling (the portcullis below hangs from them)
    wx = rng.choice((6, 7))
    if r.free([(wx, 0, D - 1)] + [(wx, y, D - 1) for y in range(1, H)]):
        r.put(wx, 0, D - 1, s("grindstone", face="floor", facing="north"))
        for y in range(1, H):
            r.put(wx, y, D - 1, CHAIN)
        r.info["winch"] += 1
    loot_chest(r, rng.choice((0, 1)), D - 1, "north", "armory")
    if rng.random() < .6:
        single(r, W - 2, D - 1, s("lantern", hanging="false", waterlogged="false"))
    hang(r, 4, 3, False, drop=rng.randint(0, 1))
    if rng.random() < .5:
        hang(r, 1, 5, False, drop=0)
    for x, z, f in r.ring():
        if (x + z) % 4 == 1 and not r.near_door(x, z, 1) and (x, z) not in r.keep:
            wall_banner(r, x, 3, z, f)
    _mobs(r, ["guard"] if rng.random() < .7 else [], [(x, z) for x in (0, W - 1) for z in (2, 4)])
    runner(r, [(x, z) for x in (3, 4, 5) for z in range(1, D - 1)], r.cloth)


# ---------------------------------------------------------------- caps (round, one door toward the turret, air round them)
CAP_TYPES = ("cone", "spire", "platform", "helm", "tiered")
ROOF_MIX = (
    [(RNB, 85), (NB, 15)], [(NB, 80), (RNB, 20)], [(RNB, 60), (NB, 30), (CNB, 10)], [(RNB, 92), (MC + "cracked_nether_bricks", 8)],
)


def cap_head(W):
    """The (x, z) columns of the tower's last flight's head that lie in a cap of width W (the turret's door side, local
    north: the stair's two lanes and the top of the tower's wall). Rows 0 and 1 are clear, row 2 is the cap's lid over
    them: it meets the shell's lid on the turret. kit.disk() bounds it: the corners fall outside."""
    c = W // 2
    return sorted((x, z) for x in range(c - 2, c + 3) for z in range(3))


def cap_cheeks(W):
    """The columns either side of cap_head (the shell's lid stops at the cap's disk, so a fall
    ran off the lid, down these two columns and into the head, while open_wells saw a closed lid). Solid at rows 0-2."""
    c = W // 2
    return [(x, z) for x in (c - 3, c + 3) for z in range(3)]


def cap_exit(W):
    """the columns of a cap that stay walkable at rows 0 and 1 (contract rule 2 asks two cells; this is what the
    walk needs): cap_head and a lane from it to the tower's axis, the side exit onto the deck."""
    c = W // 2
    return sorted(set(cap_head(W)) | {(c, z) for z in range(c + 1)})


def cap_room(kind, ctype, i, pal):
    """A tower cap: on the tower wall's top course (row 0) a roof of `ctype`, eave 1 with a slab underlay where the
    roof oversails the wall, wart ribs only over solid cells (T11), a finial; all inside the cap's disk."""
    st = SLOT_TYPES[kind]
    S_, Hc, _ = st.size
    rng = random.Random(zlib_crc(f"{kind}/{ctype}/{i}"))
    m = V.Model(st.size, pal)
    c = S_ // 2
    Dt = S_ - 4                                      # the tower's outer diameter (cap11 sits on an outer-11 tower)
    rw = Dt / 2
    mix = V.Mix(rng.choice(ROOF_MIX), salt=rng.randint(0, 999))
    under = MC + rng.choice(("nether_brick_slab", "red_nether_brick_slab", "polished_blackstone_brick_slab"))
    plate = V.Mix([(PBB, 80), (CHIS, 10), (PB, 10)], salt=rng.randint(0, 999))
    fin = rng.choice([
        [V.fence(MC + "nether_brick_fence"), lantern()],
        [CHAIN, lantern(True)],
        [s("end_rod", facing="up")],
        [GILD, s("lightning_rod", facing="up", powered="false", waterlogged="false")],
        [V.fence(MC + "nether_brick_fence")],
    ])
    outer = V.disk(m, c, c, Dt)
    wallring = outer & ~V.disk(m, c, c, Dt - 4)
    info = Counter()
    if ctype == "platform":
        mach = rng.random() < .5 and Dt + 2 <= S_
        if mach:
            m.column(wallring, 0, 3, plate)
            m.column(outer & ~wallring, 0, 2, AIR)
            m.layer(2, outer, PB)                       # the leads, one up
            out = V.machicolate(m, outer, 3, under, MC + ("nether_brick_stairs" if rng.random() < .5 else
                                "polished_blackstone_brick_stairs"), PB, plate, cap=V.slab(under, "bottom"), height=1)
            info["corbels"], info["holes"] = out["corbels"], len(out["holes"])
            y_deck = 3
        else:
            m.layer(0, wallring, plate)
            m.layer(0, outer & ~wallring, AIR)
            y_deck = 1
            V.crenels(m, outer, 1, plate, cap=V.slab(under, "bottom"))
        R = rw - rng.choice((2.0, 2.5))
        top = V.cone(m, c, c, y_deck, R - 1, mix, pitch=rng.choice((2.0, 2.5)), eave=1, underlay_slab=under, finial=fin)
        if rng.random() < .6:                          # a brazier on the walk
            bx = c + int(round(rw - 1.5))
            if m.get(bx, y_deck, c) == AIR and m.get(bx, y_deck - 1, c) > AIR:
                m.put(bx, y_deck, c, campfire(rng.random() < .3, "west"))
                info["brazier"] += 1
    else:
        m.layer(0, wallring, plate)
        m.layer(0, outer & ~wallring, AIR)
        R = rw + 1
        prof = {"cone": V.profile_cone(R, 2.0), "spire": V.profile_spire(R),
                "helm": V.profile_helm(R, rng.choice((2.5, 3.0))),
                "tiered": V.profile_tiered(R, tiers=rng.choice((2, 3)), pitch=3.0, setback=1.0,
                                           drum=rng.choice((1, 2)))}[ctype]
        room = Hc - 1 - len(fin)
        if len(prof) > room:                           # never above the cap box: drop finial links, then trim
            fin = fin[:max(1, Hc - 1 - len(prof))]
            prof = prof[:Hc - 1 - len(fin)]
        top = V.cone(m, c, c, 1, rw, mix, eave=1, underlay_slab=under, profile=prof, finial=fin)
    disk_ = kit.disk(st.size)
    for x, z in cap_exit(S_):                          # before the ribs, which then never stand on the cut
        if disk_[x, z]:
            m.box(x, 0, z, x + 1, 3, z + 1, AIR)
    for x, z in cap_head(S_):
        if disk_[x, z]:
            m.put(x, 2, z, plate)
    for x, z in cap_cheeks(S_):
        if disk_[x, z]:
            m.box(x, 0, z, x + 1, 3, z + 1, plate)
    # wart ribs on the four arrises: a wart block only where the cell below is solid (weeping vines, T11)
    if rng.random() < .65:
        d2 = (m.X - c) ** 2 + (m.Z - c) ** 2
        ribs = ((m.X == c) | (m.Z == c)) if rng.random() < .5 else (np.abs(m.X - c) == np.abs(m.Z - c))
        for y in range(2, m.H):
            row = m.B[:, y, :]
            cand = ribs & (row > AIR) & np.isin(row, [m.idx(s_) for s_ in mix.states])
            for x, z in np.argwhere(cand):
                if m.B[x, y - 1, z] > AIR and CN.full(*SW_entry(pal, m.B[x, y - 1, z])) and _outer(m, x, y, z):
                    m.put(int(x), y, int(z), WART)
                    info["wart"] += 1
    # dormer lights: a fence pane in the roof face on two or four sides, a lantern hung inside the apex
    if ctype in ("cone", "spire", "helm") and rng.random() < .6:
        y = 1 + max(2, (top - 1) // 3)
        for d in rng.sample(list(DIRS), rng.choice((2, 4))):
            dx, dz = DIRS[d]
            for k in range(S_ // 2, 0, -1):
                x, z = c + dx * k, c + dz * k
                if m.get(x, y, z) > AIR and m.get(x - dx, y, z - dz) == AIR:
                    m.put(x, y, z, V.fence(MC + "nether_brick_fence"))
                    info["dormer"] += 1
                    break
    info["top"] = int(top)
    B = m.B
    dk = kit.disk(st.size)
    if (B[~np.broadcast_to(dk[:, None, :], B.shape)] != OMIT).any():
        raise RoomError(f"{kind}/{ctype}/{i}: wrote outside the cap disk")
    return kit.Variant(f"{ctype}_{i}", B.copy(), weight=1), info


def _outer(m, x, y, z):
    """The cell shows on the roof's outside: a neighbour outward (away from the axis) is not solid."""
    c = m.W // 2
    for d, (dx, dz) in DIRS.items():
        if (x - c) * dx + (z - c) * dz > 0 and m.get(int(x) + dx, y, int(z) + dz) <= AIR:
            return True
    return m.get(int(x), y + 1, int(z)) <= AIR


def SW_entry(pal, i):
    return pal.entry(int(i))


def zlib_crc(text):
    import zlib
    return zlib.crc32(text.encode("utf-8"))


# ---------------------------------------------------------------- add-on pieces
def addon_variants(pal):
    """{kind: [kit.Variant]}: decor on tables and counters, soul altar lights, and the two cache ledges."""
    out = {k.kind: [] for k in ADDON_SLOTS}

    def one(kind, name, state, w=2):
        B = np.full(SLOT_TYPES[kind].size, OMIT, np.uint16)
        B[0, 0, 0] = V.Model((1, 1, 1), pal).idx(state)
        out[kind].append(kit.Variant(name, B, weight=w))
    for i, c in enumerate(("", "red", "orange", "yellow")):
        one("decor", f"candles_{c or 'plain'}", candle(c, 1 + (i % 4)))
    one("decor", "lantern", lantern())
    one("decor", "lantern_soul", lantern(True))
    for p in ("crimson_fungus", "warped_fungus", "crimson_roots", "warped_roots"):
        one("decor", f"pot_{p}", s("potted_" + p))
    one("decor", "candles_four", candle("black", 4))
    for c in ("black", "purple", "white", "gray"):
        one("altar", f"candles_{c}", candle(c, 3 if c in ("black", "purple") else 4))
    one("altar", "soul_lantern", lantern(True))
    one("altar", "wither_rose", s("potted_wither_rose"))
    for tier, kind in (("common", "cache_common"), ("armory", "cache_armory")):
        for j, (left, right) in enumerate(((chest("south"), candle("", 2)), (lantern(), chest("south")),
                                           (chest("south"), chest("south")), (s("skeleton_skull", powered="false",
                                                                                rotation="0"), chest("south")))):
            m = V.Model(SLOT_TYPES[kind].size, pal)
            m.put(0, 0, 0, left)
            m.put(2, 0, 0, right)
            mid = (candle("orange", 1), AIR, lantern(), AIR)[j]
            if mid != AIR:
                m.put(1, 0, 0, mid)
            be = {}
            for x in (0, 2):
                if m.name(m.get(x, 0, 0)) == MC + "chest":
                    be[(x, 0, 0)] = {"id": "minecraft:chest", "LootTable": C.LOOT[tier]}
            out[kind].append(kit.Variant(f"ledge_{j}", m.B.copy(), be=be, weight=2))
    return out


# ---------------------------------------------------------------- the catalogue and its weights
# a type's share of its pool; split over the type's variants. Shares divide by the variant counts below.
TYPE_SHARE = {
    "tower": {"barracks": 15, "armory": 12, "storeroom": 15, "brewing": 9, "library": 9, "cells": 9, "shrine": 9,
              "lookout": 3},
    "tower_top": {"lookout": 30, "barracks": 9, "armory": 9, "shrine": 9},
    "keep_hall": {"dais": 20, "feast": 20}, "keep_hall_dais": {"dais": 20}, "keep_hall_feast": {"feast": 20},
    "keep_ante": {"ante": 20}, "keep_upper": {"treasury": 20, "chapel": 20}, "keep_crypt": {"crypt": 18, "ossuary": 18},
    "wing": {"kitchen": 12, "forge": 12, "stable": 12, "chapel": 12}, "guardroom": {"guardroom": 20},
    "cap": {t: 12 for t in CAP_TYPES},
    "drum_room": {"barracks": 12, "armory": 12, "storeroom": 12, "library": 12, "brewing": 12},
    "drum_lookout": {"lookout": 24},
}
N_VAR = {"tower": 3, "tower_top": 3, "keep_hall": 4, "keep_ante": 4, "keep_upper": 4, "keep_crypt": 3, "wing": 3,
         "guardroom": 4, "cap": 2, "drum_room": 3, "drum_lookout": 6}


def _family(kind):
    if kind.startswith("tower"):
        return "tower_top" if kind.endswith("_top") else "tower"
    if kind.startswith("wing"):
        return "wing"
    if kind.startswith("cap"):
        return "cap"
    return kind


def _weight(fam, rtype):
    n = N_VAR[fam if not fam.startswith("keep_hall") else "keep_hall"]
    w = TYPE_SHARE[fam][rtype] // n
    assert w * n == TYPE_SHARE[fam][rtype], (fam, rtype)
    return w


def _build(kind, rtype, i, pal):
    seed = zlib_crc(f"{kind}/{rtype}/{i}")
    base = kind.replace("_top", "") if kind.startswith("tower") else kind
    r = Room(kind, rtype, seed, pal)
    if base.startswith("tower"):
        tower_room(r, top=kind.endswith("_top"))
    elif kind.startswith("keep_hall"):
        hall_room(r, rtype)
    elif kind == "keep_ante":
        ante_room(r)
    elif kind == "keep_upper":
        upper_room(r, rtype)
    elif kind == "keep_crypt":
        crypt_room(r, rtype)
    elif kind.startswith("wing"):
        wing_room(r, rtype)
    elif kind == "guardroom":
        guard_room(r)
    elif kind == "drum_room":
        tower_room(r)
    elif kind == "drum_lookout":
        lookout_room(r)
    else:
        raise KeyError(kind)
    widen(r, seed % 997)
    v = r.variant(f"{rtype}_{i}", _weight(_family(kind), rtype))
    v.rtype, v.info = rtype, dict(r.info)
    return v


_BES = None


def _bes():
    """scaffold_trial's block entities (vaults), built once (assets.trial_build refuses a bad spec)."""
    global _BES
    if _BES is None:
        import assets as A
        _BES = A.trial_build()[1]
    return _BES


def kinds(split=False):
    out = list(MINE)
    if split:
        out += [t.kind for t in SPLIT_SLOTS]
    return out


def catalogue(pal, split=False) -> dict:
    """{kind: [kit.Variant]} for every kind in MINE (+ SPLIT_SLOTS when split), and the add-on kinds. Each variant
    carries .rtype (its room type) and .info (what it holds)."""
    out = {}
    for kind in kinds(split):
        fam = _family(kind)
        vs = []
        if fam == "cap":
            for ct in CAP_TYPES:
                for i in range(N_VAR["cap"]):
                    v, info = cap_room(kind, ct, i, pal)
                    v.weight = _weight("cap", ct)
                    v.rtype, v.info = ct, dict(info)
                    vs.append(v)
        else:
            for rtype in TYPE_SHARE[fam]:
                for i in range(N_VAR[fam if not fam.startswith("keep_hall") else "keep_hall"]):
                    vs.append(_build(kind, rtype, i, pal))
        out[kind] = vs
    out.update(addon_variants(pal))
    return out


def shares(cat) -> dict:
    """{kind: {type or 'empty': percent of the pool}} - each type's effective share."""
    out = {}
    for kind, vs in cat.items():
        tot = Counter()
        for v in vs:
            tot[getattr(v, "rtype", v.name)] += v.weight
        if kind in EMPTY:
            tot["empty"] = EMPTY[kind]
        s_ = sum(tot.values())
        out[kind] = {k: round(100 * w / s_, 1) for k, w in tot.items()}
    return out


# ---------------------------------------------------------------- checks the room side owns (kit checks the rest)
_BLOCKS = None


def blocks_report():
    """26.3's blocks.json (the vanilla_reports setting), or None when it is not set."""
    global _BLOCKS
    if _BLOCKS is None:
        import _config
        f = (_config.path("vanilla_reports", "26.3") or Path("not-set")) / "reports" / "blocks.json"
        _BLOCKS = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return _BLOCKS or None


def state_errors(pal, ids) -> list:
    """Every palette state that 26.3 does not have: an unknown block, an unknown property or value, a missing one."""
    rep = blocks_report()
    if rep is None:
        return []
    errs = []
    for i in sorted(set(int(i) for i in ids) - {OMIT, AIR}):
        name, props = pal.entry(i)
        b = rep.get(name)
        if b is None:
            errs.append(f"{pal.string(i)}: no block {name} in 26.3")
            continue
        want = b.get("properties", {})
        for k, v in props.items():
            if k not in want or v not in want[k]:
                errs.append(f"{pal.string(i)}: property {k}={v} not in {name}'s {want.get(k)}")
        for k in want:
            if k not in props:
                errs.append(f"{pal.string(i)}: property {k} missing")
    return errs


def _walk(B, pal, st, held):
    """Cells a player can stand in, reached from the openings: level 0 stands on the shell floor (y 0, 1 clear),
    level 1 on a block at y 0 (y 1, 2 clear); a step up or down is one level. held: child-box cells (solid)."""
    W, H, D = B.shape
    names = [pal.name(i) for i in range(len(pal))]

    def clear(x, y, z):
        if y >= H:
            return True
        i = int(B[x, y, z])
        if (x, y, z) in held:
            return False
        return i == AIR or (y == 0 and any(k in names[i] for k in PASSABLE))

    def stand0(x, z):
        return clear(x, 0, z) and clear(x, 1, z)

    def stand1(x, z):
        i = int(B[x, 0, z])
        n = names[i]
        return i > AIR and (x, 0, z) not in held and not any(k in n for k in PASSABLE) and not JCfluid(n) and \
            not CN.is_fence(n) and not CN.is_wall(n) and not CN.is_pane(n) and "fire" not in n and \
            "campfire" not in n and clear(x, 1, z) and clear(x, 2, z)
    start = [(o[0], o[1], 0) for o in st.openings[:1] if stand0(o[0], o[1])]   # ONE door: the rest must be reached
    seen, q = set(start), deque(start)
    while q:
        x, z, lv = q.popleft()
        for dx, dz in DIRS.values():
            nx, nz = x + dx, z + dz
            if not (0 <= nx < W and 0 <= nz < D):
                continue
            for nl in (0, 1):
                if abs(nl - lv) > 1 or (nx, nz, nl) in seen:
                    continue
                if (nl == 0 and stand0(nx, nz)) or (nl == 1 and stand1(nx, nz)):
                    seen.add((nx, nz, nl))
                    q.append((nx, nz, nl))
    return seen


def JCfluid(name):
    return name in (MC + "lava", MC + "water")


def light_levels(B, pal):
    """Block light over the room (sources at their maximum, -1 per step through non-full cells); OMIT is wall."""
    W, H, D = B.shape
    L = np.zeros(B.shape, np.int8)
    opaque = np.zeros(len(pal), bool)
    src = np.zeros(len(pal), np.int8)
    for i in range(2, len(pal)):
        n, p = pal.entry(i)
        seg = CN._seg(n)
        opaque[i] = CN.full(n, p) and seg not in ("shroomlight", "glowstone")
        if seg in LIGHT:
            lv = LIGHT[seg]
            if seg == "respawn_anchor":
                lv = (0, 3, 7, 11, 15)[int(p.get("charges", "0"))]
            if seg.endswith("candle"):
                lv = 3 * int(p.get("candles", "1"))
            src[i] = lv
        elif seg.endswith("candle") and p.get("lit") == "true":
            src[i] = 3 * int(p.get("candles", "1"))
    op = opaque[B] | (B == OMIT)
    L = src[B].astype(np.int8)
    q = deque(map(tuple, np.argwhere(L > 1)))
    while q:
        x, y, z = q.popleft()
        lv = L[x, y, z] - 1
        for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            n = (x + d[0], y + d[1], z + d[2])
            if all(0 <= n[k] < B.shape[k] for k in range(3)) and not op[n] and L[n] < lv:
                L[n] = lv
                q.append(n)
    return L, src


def check(kind, v, pal) -> list:
    """Every room-side rule this module promises for variant v of `kind` (empty = OK). kit.build checks T2, T3, T6,
    T8, T11, T13, the openings, anchors and loot references; this checks walkability, light, containers and tiers,
    mob roles, flammables beside lava, forbidden blocks, child boxes and the 26.3 states."""
    st = SLOT_TYPES[kind]
    B = np.asarray(v.model)
    errs = []
    if tuple(B.shape) != tuple(st.size):
        return [f"shape {B.shape} != {st.size}"]
    dk = kit.disk(st.size) if st.round else np.ones((st.size[0], st.size[2]), bool)
    if (B[~np.broadcast_to(dk[:, None, :], B.shape)] != OMIT).any():
        errs.append("writes outside the round slot's disk")
    if (B[np.broadcast_to(dk[:, None, :], B.shape)] == OMIT).any() and not kind.startswith("cap") and \
            kind not in EMPTY:
        errs.append("leaves OMIT inside its cavity (a room clears its own volume)")
    names = {pal.name(int(i)) for i in np.unique(B) if int(i) > AIR}
    bad = names & FORBIDDEN
    if bad:
        errs.append(f"forbidden blocks {sorted(bad)}")
    errs += state_errors(pal, np.unique(B))
    held = set()
    for c in v.slots:
        cst = SLOT_TYPES.get(c.kind) or kit.MOB_SLOT
        if c.kind == "mob":
            cst = kit.MOB_SLOT
            role = c.pool.rsplit("/", 1)[-1]
            if role == "elite" and kind not in ELITE_KINDS:
                errs.append(f"elite mob slot at {c.origin} in {kind} (elite only in {sorted(ELITE_KINDS)})")
            fx, fy, fz = c.origin[0], c.origin[1] - 1, c.origin[2]
            if pal.string(int(B[fx, fy, fz])) != C.PEDESTAL:
                errs.append(f"mob slot at {c.origin}: floor cell is {pal.string(int(B[fx, fy, fz]))}, not PEDESTAL")
        lo, hi = kit.box(c, cst.size)
        for x in range(lo[0], hi[0]):
            for y in range(lo[1], hi[1]):
                for z in range(lo[2], hi[2]):
                    held.add((x, y, z))
                    if B[x, y, z] != AIR:
                        errs.append(f"child {c.kind} box cell {(x, y, z)} is not AIR")
    mobs = [c for c in v.slots if c.kind == "mob"]
    if len(mobs) > 2:
        errs.append(f"{len(mobs)} mob slots (0-2 per room)")
    if kind.startswith("cap"):
        for x, z in cap_exit(st.size[0]):              # the stair's head and the lane to the axis, walkable
            if dk[x, z] and (B[x, 0, z] > AIR or B[x, 1, z] > AIR):
                errs.append(f"cap exit: {pal.string(int(B[x, 0, z]))} / {pal.string(int(B[x, 1, z]))} at {(x, z)}")
        for x, z in cap_head(st.size[0]):              # and lidded, or a fall runs down the stair
            if dk[x, z] and B[x, 2, z] <= AIR:
                errs.append(f"cap lid: nothing over the stair's head at {(x, z)}")
        for x, z in cap_cheeks(st.size[0]):            # the sides of the head, the real guard
            if dk[x, z] and (B[x, :3, z] <= AIR).any():
                errs.append(f"cap cheek: an open column beside the stair's head at {(x, z)}")
    if kind.startswith("cap") or kind in EMPTY:
        return errs
    W, H, D = st.size
    for o in st.openings:                              # contract rule 2: the doorway and its inner cell AIR, 2 high
        for x, z in (tuple(o), kit._inward(o, W, D)):
            for y in (0, 1):
                if B[x, y, z] != AIR:
                    errs.append(f"opening {tuple(o)}: {pal.string(int(B[x, y, z]))} at {(x, y, z)} (rule 2: AIR)")
    # walkability: every opening reaches every other with every child box solid (T13 / T17's rule for rooms)
    reach = _walk(B, pal, st, held)
    lv0 = {(x, z) for x, z, lv in reach}
    for o in st.openings:
        if tuple(o) not in lv0:
            errs.append(f"opening {tuple(o)} is not reached from the others (walk check)")
    # containers: a LootTable of this room type's tier; Items (never empty) on the rest; reachable; air over a chest
    tier = LOOT_TIER.get(getattr(v, "rtype", ""), None)
    for (x, y, z), nbt in v.be.items():
        n = pal.name(int(B[x, y, z]))
        seg = CN._seg(n)
        if seg in ("chest", "barrel", "trapped_chest"):
            lt = nbt.get("LootTable")
            if lt not in C.LOOT.values():
                errs.append(f"{seg} at {(x, y, z)}: LootTable {lt!r} is not a LOOT tier (contract rule 5)")
            elif tier and lt != C.LOOT[tier]:
                errs.append(f"{seg} at {(x, y, z)}: {lt} but a {v.rtype} uses {C.LOOT[tier]}")
            if seg == "chest" and y + 1 < B.shape[1] and B[x, y + 1, z] != AIR:
                errs.append(f"chest at {(x, y, z)}: no air above it (it would not open)")
            if not any((x + dx, z + dz) in lv0 for dx, dz in DIRS.values()):
                errs.append(f"{seg} at {(x, y, z)}: no walkable cell beside it")
        elif seg in ("brewing_stand", "blast_furnace", "smoker", "furnace", "chiseled_bookshelf"):
            if not nbt.get("Items"):
                errs.append(f"{seg} at {(x, y, z)}: an empty container")
            if seg == "chiseled_bookshelf":
                p = pal.entry(int(B[x, y, z]))[1]
                have = {int(it["Slot"]) for it in nbt["Items"]}
                for k in range(6):
                    if (p[f"slot_{k}_occupied"] == "true") != (k in have):
                        errs.append(f"chiseled bookshelf at {(x, y, z)}: slot {k} state contradicts its Items")
            if seg == "brewing_stand":
                p = pal.entry(int(B[x, y, z]))[1]
                have = {int(it["Slot"]) for it in nbt["Items"]}
                for k in range(3):
                    if (p[f"has_bottle_{k}"] == "true") != (k in have):
                        errs.append(f"brewing stand at {(x, y, z)}: bottle {k} state contradicts its Items")
        elif seg == "vault" and kind != "keep_upper":
            errs.append(f"vault at {(x, y, z)} outside the treasury")
    for (x, y, z), nbt in v.be.items():
        if B[x, y, z] in (OMIT, AIR):
            errs.append(f"block entity at {(x, y, z)} is not on a block")
    # flammables beside lava (lava's random tick lights them)
    if MC + "lava" in names:
        fl = sorted(n for n in names if any(k in n for k in FLAMMABLE))
        if fl:
            errs.append(f"flammable {fl} in a room that holds lava")
    # light: a source, the right zone, and the floor lit
    L, src = light_levels(B, pal)
    srcs = {CN._seg(pal.name(int(i))) for i in np.unique(B) if src[int(i)] > 0}
    if not srcs - {"brewing_stand", "magma_block"}:
        errs.append("unlit (no lantern, shroomlight, fire or soul light)")
    rtype = getattr(v, "rtype", "")
    if rtype in LIT_SOUL | {"chapel"} and not (srcs & SOUL_SOURCES):
        errs.append(f"a {rtype} without soul light")
    head = [L[x, lv + 1, z] for x, z, lv in reach if lv + 1 < B.shape[1]]
    if head and float(np.mean(head)) < 4:
        errs.append(f"dim: mean light {np.mean(head):.1f} at head height over the walkable floor")
    v.light = (round(float(np.mean(head)), 1) if head else 0.0, int(min(head)) if head else 0)
    return errs


def digest(v) -> str:
    h = hashlib.sha256(np.ascontiguousarray(v.model).tobytes())
    h.update(json.dumps(sorted((list(k), json.dumps(b, sort_keys=True, default=int)) for k, b in v.be.items()))
             .encode())
    h.update(json.dumps([(c.kind, list(c.origin), c.front, c.pool) for c in v.slots]).encode())
    h.update(json.dumps(v.entities or [], default=float).encode())
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- evidence
def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(__doc__)
        return 2
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    pal = SW.Palette()
    cat = catalogue(pal, split=True)
    bad = 0
    lines = []
    for kind, vs in cat.items():
        types = Counter(getattr(v, "rtype", v.name) for v in vs)
        distinct = len({digest(v) for v in vs})
        lines.append(f"{kind}: {len(vs)} variants, {distinct} distinct; " + ", ".join(f"{t} {n}" for t, n in
                                                                                    types.items()))
        for v in vs:
            errs = check(kind, v, pal)
            if errs:
                bad += 1
                lines.append(f"  FAIL {kind}/{v.name}: " + "; ".join(errs[:6]))
    sh = shares(cat)
    for kind, d in sh.items():
        lines.append(f"share {kind}: " + ", ".join(f"{k} {p}%" for k, p in d.items()))
    print("\n".join(lines))
    print(f"{TAG} {sum(len(v) for v in cat.values())} variants in {len(cat)} kinds; {bad} refused by check()")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
