"""The procedural jigsaw kit: shell blueprints, the slots placed in them, room variants
(with their own add-on and mob slots) and mob themes -> a datapack folder and a fixed-byte zip. The design is
examples/nether_castle/DESIGN.md (section 10 binding); the frames and numbers both sides share are its
contract.py. Every check REFUSES the build (KitError, with every failure listed, before anything is written):

  T1  size = the deepest pool chain (tile -> room -> add-on -> mob) + 1, and at most 20
  T2  every room, add-on, cap and mob variant writes only inside its slot's cavity: the disk of a round slot, the
      parent's AIR cells of the volume otherwise (the game checks a child against its parent's BOX only, X1)
  T3  slot boxes pairwise disjoint within each tile and within each room; every slot inside ONE tile
  T5  wear: a closed rule list on SHELL tiles only, after the seal rule, block_ignore last; every output a full solid
      block; rooms, mazes and puzzles get "minecraft:empty"
  T6  connection states baked over each shell and each room in its cavity (proc/connect.py); one left unjoined fails
  T8  every fluid held below and on 4 sides across the room and the shell, and never within 2 cells of an opening
  T10 the nether_complexes exclusion zone sized for the reach, with the frequency cost printed
  T11 #base_stone_nether only beside guaranteed air; no lava-spring rock; no vine or fungus root facing air
  T13 the parent is AIR over every round cavity; add-ons stay off the doorways
  T14 the model stays GRID x GRID tiles inside its 1-cell margin; the lake's outer rim follows the world; written cells
      per blueprint
  T15 spawn_overrides monster/piece -> []
  T16 the capture generator's containment, skin and writer are jigsaw_capture's (seal_model, structure_json, write_zip, ...)
and: the roof (NETHER_TOP 122); the rules contract.py gives the kit (a room is its slot's size, keeps its openings
walkable, carries no skin, marker or jigsaw); jigsaw anchors never on air, a fluid, a block entity or a turning block
(the capture generator's precaution); every loot table and trial-spawner config a block entity or a loot table names, resolved here (the
game resolves them only on use; a missing nested loot table stops the server).

Frames (contract.py): a Placed slot's origin is the min corner of its box in the PARENT's frame and front is the
parent-frame direction of the child's local north (z 0). The parent's jigsaw is the cell under the child's anchor,
"up_<front>"; the child's connector is at its anchor, "down_north"; joint aligned, so the child turns with its parent.
A child slot's origin y is 1 or more: its jigsaw sits in the parent's own cell below the anchor.

    spec = kit.from_contract(contract, pal=pal, blueprints=[...], variants={kind: [...]}, mobs={theme: {role: [...]}},
                             extra_slots=[kit.SlotType("chest", (1, 1, 1))], empty={"chest": 2}, extra={...})
    report = kit.build(spec, out_dir)        # out_dir/pack/, out_dir/<pack>.zip, out_dir/kit.json
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

_SCRIPTS = Path(__file__).resolve().parents[1]
for _p in (_SCRIPTS / "vendor", _SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import jigsaw_capture as JC  # noqa: E402
from jigsaw_new import CAPTURE_NETHER_BIOMES  # noqa: E402
from structure_writer import AIR, OMIT, Palette, pack_template  # noqa: E402
from proc import connect as CN  # noqa: E402

TAG = "[kit]"
MAX_SIZE = 20                                   # the jigsaw "size" codec's maximum
MAX_WEIGHT = 150                                # a pool element's weight codec: 1..150
RIM = "minecraft:barrier"                       # T14: the lake's outer rim marker; the rim rules never let it survive
FRONTS = ("north", "east", "south", "west")
DIR6 = {"down": (0, -1, 0), "up": (0, 1, 0), "north": (0, 0, -1), "south": (0, 0, 1), "west": (-1, 0, 0),
        "east": (1, 0, 0)}
_OPP6 = {"north": "south", "south": "north", "east": "west", "west": "east", "up": "down", "down": "up"}
# blocks that stand on the block below them (they pop without it)
STANDS = ("redstone_wire", "repeater", "comparator", "_pressure_plate", "_carpet", "rail", "candle", "torch", "_sign",
          "_banner", "flower_pot", "potted_", "_door", "snow", "_sapling", "_fungus", "_roots", "_sprouts",
          "nether_wart", "cake", "sea_pickle", "_coral", "_fan", "kelp")


def support_dir(name: str, props: dict):
    """The side a block hangs or stands on (a key of DIR6), or None when it holds itself up."""
    s = name.split(":")[-1]
    if s in ("lever",) or s.endswith("_button"):
        f = props.get("face")
        return "down" if f == "floor" else "up" if f == "ceiling" else _OPP6.get(props.get("facing"))
    if "wall_" in s or s == "ladder":                                    # wall torch / sign / banner, ladder
        return _OPP6.get(props.get("facing"))
    if s.endswith("lantern") and "hanging" in props:
        return "up" if props["hanging"] == "true" else "down"
    if s.endswith("hanging_sign"):
        return "up"
    return "down" if s.endswith(STANDS) or s.startswith("potted_") else None
NETHER_BIOMES = CAPTURE_NETHER_BIOMES.split(",")   # the three biomes measured clean
# T11 (A5, X7): ancient debris replaces #base_stone_nether unless the cell faces air (discard_chance_on_air_exposure
# 1.0); spring_lava (nether_wastes, from the jar) takes the overworld rock and spring_open/closed take netherrack;
# weeping vines hang from a wart block's underside, twisting vines, fungi, roots and sprouts grow up from these
BASE_STONE_NETHER = {"minecraft:netherrack", "minecraft:basalt", "minecraft:blackstone"}
SPRING_ROCK = {"minecraft:" + b for b in ("stone", "granite", "diorite", "andesite", "deepslate", "tuff", "calcite",
                                          "dirt", "netherrack")}
ROOTS_BELOW = {"minecraft:nether_wart_block"}
ROOTS_ABOVE = {"minecraft:warped_wart_block", "minecraft:warped_nylium", "minecraft:crimson_nylium"}
SPAWN_OVERRIDES = {"monster": {"bounding_box": "piece", "spawns": []}}   # T15: no natural spawns dilute the theme
# T5 (A2): the closed wear list - (block, probability, output); every output a full solid block and never a block a
# later feature takes (T11). One rule processor: the first rule that matches a block wins.
DEFAULT_WEAR = (
    ("minecraft:polished_blackstone_bricks", 0.12, "minecraft:cracked_polished_blackstone_bricks"),
    ("minecraft:polished_blackstone", 0.02, "minecraft:gilded_blackstone"),
    ("minecraft:nether_bricks", 0.12, "minecraft:cracked_nether_bricks"),
    ("minecraft:deepslate_bricks", 0.10, "minecraft:cracked_deepslate_bricks"),
    ("minecraft:deepslate_tiles", 0.10, "minecraft:cracked_deepslate_tiles"),
    ("minecraft:polished_basalt", 0.08, "minecraft:smooth_basalt"),
)
# item 7: the only blocks a wear or mix rule may take or give: full, solid, plain, no light, nothing that falls,
# no block entity. An allow-list, so a new block is a decision, not a default.
WEAR_BLOCKS = frozenset("minecraft:" + b for b in (
    "polished_blackstone_bricks", "cracked_polished_blackstone_bricks", "polished_blackstone", "gilded_blackstone",
    "chiseled_polished_blackstone", "nether_bricks", "cracked_nether_bricks", "chiseled_nether_bricks",
    "red_nether_bricks", "deepslate_bricks", "cracked_deepslate_bricks", "deepslate_tiles", "cracked_deepslate_tiles",
    "polished_deepslate", "chiseled_deepslate", "cobbled_deepslate", "polished_basalt", "smooth_basalt"))
# T10 (A4): the capture generator kept 12 chunks from nether_complexes for a castle reaching 63 blocks from its start (3 x 3 tiles, root
# (1, 1)), so it allowed the other set OTHER_REACH blocks; the kit keeps that and adds its own reach
R10_REACH = 63
OTHER_REACH = 16 * JC.EXCLUSION_CHUNKS - R10_REACH          # 129
COMPLEXES = (27, 4)                                         # vanilla nether_complexes random_spread (spacing, separation)
_NAME = re.compile(r"^[a-z0-9_.-]+$")


class KitError(SystemExit):
    pass


@dataclass(frozen=True)
class SlotType:
    """A slot kind (contract.Slot has the same fields; either may be given)."""
    kind: str
    size: tuple                      # (W local x, H local y, D local z)
    openings: tuple = ()             # ((x, z), ...) doorway cells on the volume's edge, y 0..1
    round: bool = False
    pool: str = ""
    open_air: bool = False           # air stands round the volume, not the shell's wall: a cap, even one with a door

    @property
    def anchor(self):
        W, _, D = self.size
        return (W // 2, 0, D // 2)


MOB_SLOT = SlotType("mob", (1, 2, 1))   # a mob piece: its connector (PEDESTAL_TOP) at room y 1, the spawner at y 2


@dataclass
class Placed:
    """A slot placed in a parent (a blueprint or a room variant), in the parent's frame."""
    kind: str
    origin: tuple
    front: str = "north"
    pool: str | None = None          # default: the kind's pool; a mob slot names its role's alias here


@dataclass
class Variant:
    """One template of a slot kind: its model is the slot volume (local frame, contract.py)."""
    name: str
    model: np.ndarray
    be: dict = field(default_factory=dict)          # {(x, y, z): block entity nbt (structure_writer.p_value types)}
    weight: int = 1
    slots: list = field(default_factory=list)       # child Placed slots (add-ons, mobs), in this variant's frame
    entities: list | None = None                    # template entities [(pos, blockPos, nbt)], local
    settled: bool = False                           # states captured from the game (T7): connect reports, never rewrites


@dataclass
class Blueprint:
    """One shell plan: a GRID x GRID-tile model and the slots placed in it."""
    name: str
    model: np.ndarray
    be: dict = field(default_factory=dict)
    slots: list = field(default_factory=list)
    weight: int = 1


@dataclass
class Spec:
    ns: str
    pal: Palette
    blueprints: list
    variants: dict                                  # kind -> [Variant] (rooms, caps, add-ons)
    slot_types: dict                                # kind -> SlotType or contract.Slot ("mob" is added)
    slot_name: Callable[[str], str]
    room_name: Callable[[str], str]
    data_version: int
    pack_format: list
    keys: tuple
    start_y: int
    spread: dict                                    # {"spacing", "separation", "salt"}
    biomes: object = field(default_factory=lambda: list(NETHER_BIOMES))
    mobs: dict = field(default_factory=dict)        # theme -> role -> [Variant] (1 x 2 x 1 mob pieces)
    mob_alias: Callable[[str], str] | None = None
    mob_roles: tuple = ()
    mob_themes: tuple = ()                          # when given, mobs must hold exactly these themes (in this order)
    mob_theme_weight: dict = field(default_factory=dict)   # theme -> its random_group weight (default 1)
    empty: dict = field(default_factory=dict)       # kind -> weight of its pool's empty element
    pack: str = "castle"
    nether: bool = True
    terrain: str = "beard_box"
    step: str = JC.STEP
    contain: str = "minecraft:polished_blackstone_bricks"
    wear: tuple = DEFAULT_WEAR
    tile: int = 32
    grid: int = 4
    model_h: int = 100
    margin: int = 1
    nether_top: int = JC.NETHER_TOP
    extra: dict = field(default_factory=dict)       # pack-relative path -> dict (JSON) | str | bytes (loot, trial configs)
    description: str = ""
    vanilla_loot: set | None = None                 # default: scaffold_trial.Vanilla for the target, read when needed


def from_contract(C, *, pal, blueprints, variants, mobs=None, extra_slots=(), tgt=None, **kw) -> Spec:
    """A Spec with the contract's namespace, slot kinds, names, frame and mob roles (C is the contract module)."""
    import _versions
    tgt = tgt or _versions.target()
    slot_types = dict(C.SLOTS)
    for s in extra_slots:
        slot_types[s.kind] = s
    kw.setdefault("spread", {"spacing": 40, "separation": 16, "salt": 120230029})   # not the capture generator's salt: no shared spots
    return Spec(ns=C.NS, pal=pal, blueprints=list(blueprints), variants=dict(variants), slot_types=slot_types,
                slot_name=C.slot_name, room_name=C.room_name, data_version=tgt.data_version,
                pack_format=tgt.pack_format, keys=tgt.palette_keys, start_y=C.START_Y, mobs=dict(mobs or {}),
                mob_alias=C.mob_alias, mob_roles=tuple(C.MOB_ROLES),
                mob_themes=tuple(C.MOB_THEMES) if mobs else (), mob_theme_weight=dict(getattr(C, "MOB_THEME_WEIGHT", {})),
                tile=C.TILE, grid=C.GRID, model_h=C.MODEL_H,
                margin=C.MARGIN, nether_top=C.NETHER_TOP, **kw)


# ---------------------------------------------------------------- frames
def mob(alias: str, x: int, z: int) -> Placed:
    """A mob slot on a room's floor cell (x, 0, z): the room writes contract.PEDESTAL there; the piece fills y 1..2."""
    return Placed("mob", (x, 1, z), "north", pool=alias)


def to_parent(p: Placed, size, x, y, z):
    """Child-local cells (arrays allowed) -> the parent's frame (a rotation about y; never a mirror)."""
    W, _, D = size
    ox, oy, oz = p.origin
    f = p.front
    if f == "north":
        px, pz = x, z
    elif f == "south":
        px, pz = W - 1 - x, D - 1 - z
    elif f == "east":
        px, pz = D - 1 - z, x
    else:
        px, pz = z, W - 1 - x
    return ox + px, oy + y, oz + pz


def box(p: Placed, size):
    """The slot's box in the parent's frame: (lo, hi), hi exclusive."""
    W, H, D = size
    fw, fd = (W, D) if p.front in ("north", "south") else (D, W)
    x, y, z = (int(v) for v in p.origin)
    return (x, y, z), (x + fw, y + H, z + fd)


def floor_cell(p: Placed, st):
    ax, ay, az = st.anchor
    x, y, z = to_parent(p, st.size, ax, ay, az)
    return (int(x), int(y) - 1, int(z))


def disk(size):
    """[x, z] cells of a round slot's inscribed disk (contract.Slot.disk's rule)."""
    W, _, D = size
    r = W / 2
    xs, zs = np.meshgrid(np.arange(W), np.arange(D), indexing="ij")
    return (xs + 0.5 - W / 2) ** 2 + (zs + 0.5 - D / 2) ** 2 <= r * r


def _overlap(a, b):
    return all(a[0][i] < b[1][i] and b[0][i] < a[1][i] for i in range(3))


def _inward(o, W, D):
    ox, oz = o
    return ox + (1 if ox == 0 else -1 if ox == W - 1 else 0), oz + (1 if oz == 0 else -1 if oz == D - 1 else 0)


# ---------------------------------------------------------------- T10
def reach(tiles, root, tile=32) -> int:
    """Blocks from the start position to the farthest written column, whatever the copy's rotation."""
    out = 0
    for t in tiles:
        for i in (0, 1):
            lo = (t[i] - root[i]) * tile
            out = max(out, abs(lo), abs(lo + tile - 1))
    return out


def exclusion_chunks(r: int) -> int:
    return math.ceil((r + OTHER_REACH) / 16)


def free_share(c: int, spacing: int = COMPLEXES[0], separation: int = COMPLEXES[1]) -> float:
    """Share of chunks with no nether_complexes candidate within c chunks (Chebyshev, as the exclusion zone counts):
    where a castle start survives. Exact over random_spread's linear offsets, uniform in [0, spacing - separation); the
    zone counts candidates, not built structures, so every region's candidate counts."""
    m = spacing - separation
    span = range(-(c // spacing) - 2, c // spacing + 3)
    p = np.zeros((len(span), spacing))
    for j, k in enumerate(span):
        for r in range(spacing):
            p[j, r] = sum(1 for u in range(m) if abs(r - spacing * k - u) <= c) / m
    tot = 0.0
    for rx in range(spacing):
        for rz in range(spacing):
            tot += float(np.prod(1.0 - np.outer(p[:, rx], p[:, rz])))
    return tot / spacing ** 2


# ---------------------------------------------------------------- the build
class _Build:
    def __init__(self, spec: Spec):
        self.s = spec
        self.pal = spec.pal
        self.fails, self.notes = [], []
        self.st = dict(spec.slot_types)
        self.st.setdefault("mob", MOB_SLOT)
        self.alias_role = {spec.mob_alias(r): r for r in spec.mob_roles} if spec.mob_alias else {}
        self.vm = {}          # (kind, name) -> model copy (connected)
        self.vjig = {}        # (kind, name) -> {(x, y, z): (orientation, nbt)}
        self.shell = {}       # blueprint -> sealed model
        self.sjig = {}        # blueprint -> jigsaws (slots + seams)
        self.tree = {}        # blueprint -> (tiles, depth, root)
        self.places = {}      # kind -> [(parent label, parent model, Placed, level)]
        self.cells = {}       # blueprint -> written-cell figures (T14, T20)

    def fail(self, code, msg):
        m = f"{code} {msg}"
        if m not in self.fails:                     # one line per problem, however many placements show it
            self.fails.append(m)

    def pool_of(self, kind):
        st = self.st[kind]
        return st.pool or f"{self.s.ns}:rooms/{kind}"

    def kinds_variants(self, kind, pool=None):
        """The templates a slot can draw: a kind's variants; a mob slot's are every theme's pieces for its role."""
        if kind == "mob":
            role = self.alias_role.get(pool)
            return [(f"mobs/{t}/{role}", v) for t in sorted(self.s.mobs) for v in self.s.mobs[t].get(role, [])]
        return [(f"rooms/{kind}", v) for v in self.s.variants.get(kind, [])]

    def state(self, i):
        return self.pal.entry(int(i)) if int(i) != OMIT else ("", {})

    def joinable(self, i, be_cells, cell):
        """A cell that may carry a jigsaw: solid, not a fluid, not a block entity, no turning state."""
        name, props = self.state(i)
        if int(i) in (OMIT, AIR) or name in (JC.VOID, RIM, "minecraft:jigsaw"):
            return f"is {name or 'OMIT'}"
        if JC.is_fluid(self.pal.string(int(i))):
            return "is a fluid"
        if JC.ROTATING & set(props):
            return f"turns with the structure ({self.pal.string(int(i))})"
        if cell in be_cells:
            return "holds a block entity"
        return None

    def leaning(self, M, cells):
        """[(block cell, state, support cell)] for every block in M that stands or hangs on one of `cells`: a jigsaw
        or block-entity cell is placed after every other block of its template, and under /place the blocks' own
        updates run before it exists, so a wire on a room's connector popped (a read-back in game)."""
        out = []
        W, H, D = M.shape
        for (x, y, z) in cells:
            for d, (dx, dy, dz) in DIR6.items():
                c = (x - dx, y - dy, z - dz)                          # the block whose support is (x, y, z) if it leans d
                if not all(0 <= c[i] < M.shape[i] for i in range(3)) or int(M[c]) in (OMIT, AIR):
                    continue
                name, props = self.state(M[c])
                if support_dir(name, props) == d:
                    out.append((c, self.pal.string(int(M[c])), (x, y, z)))
        return out

    # ------------------------------------------------------------ spec-level
    def check_spec(self):
        s = self.s
        for k, st in self.st.items():
            if len(st.size) != 3 or min(st.size) < 1:
                self.fail("contract", f"slot kind {k}: size {st.size}")
                continue
            W, H, D = st.size
            for o in st.openings:
                if not (0 <= o[0] < W and 0 <= o[1] < D) or not (o[0] in (0, W - 1) or o[1] in (0, D - 1)):
                    self.fail("contract", f"slot kind {k}: opening {o} is not on the volume's edge")
            if st.round and W != D:
                self.fail("contract", f"slot kind {k}: a round slot is square ({W} x {D})")
        if not _NAME.match(s.pack):
            self.fail("names", f"pack {s.pack!r}")
        # 26.3 takes ONE bare "#ns:tag" string or a non-empty list of biome ids (load test, as gen_<name>.py checks)
        if isinstance(s.biomes, list) and (not s.biomes or any(str(b).startswith("#") for b in s.biomes)):
            self.fail("biomes", f"{s.biomes!r}: give one bare '#ns:tag' string or a non-empty list of biome ids")
        for b in s.blueprints:
            if not _NAME.match(b.name):
                self.fail("names", f"blueprint {b.name!r}")
        if len({b.name for b in s.blueprints}) != len(s.blueprints):
            self.fail("names", "two blueprints share a name")
        for k, vs in s.variants.items():
            if k not in self.st:
                self.fail("contract", f"variants for an unknown slot kind {k!r}")
            names = [v.name for v in vs]
            if len(set(names)) != len(names):
                self.fail("names", f"two {k} variants share a name")
            for n in names:
                if not _NAME.match(n):
                    self.fail("names", f"{k} variant {n!r}")
        for k, w in s.empty.items():
            if not (isinstance(w, int) and 1 <= w <= MAX_WEIGHT):
                self.fail("weights", f"empty weight of {k}: {w!r} (1..{MAX_WEIGHT})")
        for v in self._all_variants():
            if not (isinstance(v[2].weight, int) and 1 <= v[2].weight <= MAX_WEIGHT):
                self.fail("weights", f"{v[0]}/{v[2].name}: weight {v[2].weight!r} (1..{MAX_WEIGHT})")
        for b in s.blueprints:
            if not (isinstance(b.weight, int) and 1 <= b.weight <= MAX_WEIGHT):
                self.fail("weights", f"blueprint {b.name}: weight {b.weight!r}")
        if s.mob_themes and list(s.mobs) != list(s.mob_themes):
            self.fail("mobs", f"themes {list(s.mobs)} are not the contract's {list(s.mob_themes)}")
        if s.mobs:     # every theme binds every role (random_group: one theme per copy, spike 8/8)
            for t, roles in s.mobs.items():
                for r in s.mob_roles:
                    if not roles.get(r):
                        self.fail("mobs", f"theme {t} has no piece for role {r}")
            for t, roles in s.mobs.items():
                for r, vs in roles.items():
                    for v in vs:
                        if tuple(v.model.shape) != MOB_SLOT.size:
                            self.fail("mobs", f"{t}/{r}/{v.name}: shape {tuple(v.model.shape)} != {MOB_SLOT.size}")
        self.check_wear()

    def check_wear(self):
        """T5: every wear output a full solid block a later feature cannot take; inputs full too (a shape never
        changes). item 7: both from WEAR_BLOCKS, and no rule's output is any rule's input (in one rule processor a
        block is matched once, so a chain would only ever read as a bug), and the first rule on a block keeps its rate."""
        outs = {rule[2] for rule in self.s.wear if len(rule) == 3}
        for rule in self.s.wear:
            if len(rule) != 3 or not (0 < float(rule[1]) <= 1):
                self.fail("T5", f"wear rule {rule!r}: (block, probability 0..1, output)")
                continue
            i, _, o = rule
            for what, b in (("input", i), ("output", o)):
                n, p = CN._split(b)
                if not CN.full(n, p) or n in BASE_STONE_NETHER | SPRING_ROCK | ROOTS_BELOW | ROOTS_ABOVE | {RIM} or \
                        "[" in b or any(k in n for k in ("chest", "barrel", "spawner", "vault", "jigsaw")):
                    self.fail("T5", f"wear {what} {b} is not a plain full solid block the later features leave alone")
                elif n not in WEAR_BLOCKS:
                    self.fail("T5", f"wear {what} {b} is not in WEAR_BLOCKS (light, falling blocks and block entities stay out)")
            if i in outs:
                self.fail("T5", f"wear rule {rule!r}: a wear output is never an input")

    def _all_variants(self):
        for k, vs in self.s.variants.items():
            for v in vs:
                yield (f"rooms/{k}", k, v)
        for t, roles in self.s.mobs.items():
            for r, vs in roles.items():
                for v in vs:
                    yield (f"mobs/{t}/{r}", "mob", v)

    # ------------------------------------------------------------ variants
    def check_variants(self):
        pal = self.pal
        for fam, kind, v in self._all_variants():
            key = (fam, v.name)
            st = self.st.get(kind)
            if st is None:
                continue
            label = f"{fam}/{v.name}"
            M = np.asarray(v.model)
            if M.dtype.kind not in "ui" or (M.size and int(M.max()) >= len(pal)):
                self.fail("contract", f"{label}: model is not palette indices of this Palette")
                continue
            M = M.astype(np.uint16).copy()
            if tuple(M.shape) != tuple(st.size):                         # contract rule 1
                self.fail("contract", f"{label}: shape {tuple(M.shape)} != slot {kind} size {tuple(st.size)}")
                continue
            W, H, D = st.size
            dk = disk(st.size) if st.round else np.ones((W, D), bool)
            if st.round and (M[~np.broadcast_to(dk[:, None, :], M.shape)] != OMIT).any():
                self.fail("T2", f"{label}: writes outside its round slot's disk")
            names = {pal.name(int(i)) for i in np.unique(M) if int(i) != OMIT}
            for bad in (JC.VOID, RIM, "minecraft:jigsaw"):                # contract rule 3
                if bad in names:
                    self.fail("contract", f"{label}: carries {bad} (rooms are whole: no skin, marker or jigsaw)")
            for o in st.openings:                                          # contract rule 2
                for (x, z) in (o, _inward(o, W, D)):
                    for y in (0, 1):
                        if y < H and M[x, y, z] not in (AIR, OMIT):
                            self.fail("contract", f"{label}: opening {o} not walkable at ({x}, {y}, {z}): "
                                                  f"{pal.string(int(M[x, y, z]))}")
            be_cells = set()
            for c in v.be:
                c = tuple(int(t) for t in c)
                if not all(0 <= c[i] < M.shape[i] for i in range(3)) or M[c] in (OMIT, AIR):
                    self.fail("contract", f"{label}: block entity at {c} is not on a block")
                be_cells.add(c)
            ax, ay, az = st.anchor
            if M[ax, ay, az] == OMIT:       # pack_template writes non-OMIT cells only: the connector needs a cell (T2
                M[ax, ay, az] = AIR         # then holds it to the cavity, which is AIR there)
            name, props = self.state(M[ax, ay, az])
            if (ax, ay, az) in be_cells or JC.is_fluid(pal.string(int(M[ax, ay, az])) if M[ax, ay, az] else "") or \
                    JC.ROTATING & set(props):
                self.fail("anchor", f"{label}: the connector cell {st.anchor} holds {pal.string(int(M[ax, ay, az]))}")
            jig = {(ax, ay, az): ("down_north", dict(name=self.s.room_name(kind), target="minecraft:empty",
                                                     pool="minecraft:empty", joint="aligned",
                                                     final_state=pal.string(int(M[ax, ay, az]))))}
            # T6: connection states, the room in its cavity's fixed walls
            mode = "wall" if st.openings and not getattr(st, "open_air", False) else "air"
            # a mob slot is always filled (its pools hold no empty element) by two full blocks (PEDESTAL_TOP and the
            # spawner): bars beside it join them in the game (a read-back in game), so join them here
            mob = np.zeros(M.shape, bool)
            for c in v.slots:
                if c.kind == "mob" and c.kind in self.st:
                    lo, hi = box(c, self.st["mob"].size)
                    if min(lo) >= 0 and hi[0] <= W and hi[1] <= H and hi[2] <= D:
                        mob[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]] = M[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]] == AIR
            Mc = M.copy()
            Mc[mob] = pal.state(self.s.contain)
            P, inner = CN.context(Mc, pal, st.openings, st.round, mode, self.s.contain)
            if v.settled:
                diff = CN.unjoined(P, pal, inner)
                if diff:
                    self.notes.append(f"T6 {label} is settled (T7): {len(diff)} cell(s) differ from the computed "
                                      f"states and are kept, e.g. {diff[:2]}")
            else:
                CN.apply(P, pal)
                diff = CN.unjoined(P, pal, inner)
                if diff:
                    self.fail("T6", f"{label}: {len(diff)} connection state(s) unjoined, e.g. {diff[:3]}")
                body = P[1:-1, 1:-1, 1:-1]
                keep = (M != OMIT) & ~mob                                   # the mob cells stay AIR in the room
                M[keep] = body[keep]
            # child slots (T3, T13): inside this volume, disjoint, off the doorways, a jigsaw cell of its own
            boxes = []
            lanes = {(x, y, z) for o in st.openings for (x, z) in (o, _inward(o, W, D)) for y in (0, 1)}
            for c in v.slots:
                cst = self.st.get(c.kind)
                if cst is None or c.front not in FRONTS:
                    self.fail("contract", f"{label}: child slot {c.kind!r} front {c.front!r} unknown")
                    continue
                if c.kind == "mob" and c.pool not in self.alias_role:
                    self.fail("mobs", f"{label}: mob slot pool {c.pool!r} is not a role alias {sorted(self.alias_role)}")
                    continue
                if c.kind != "mob" and c.pool:
                    self.fail("contract", f"{label}: child {c.kind} names pool {c.pool!r} (only a mob slot names one)")
                    continue
                lo, hi = box(c, cst.size)
                if min(lo) < 0 or hi[0] > W or hi[1] > H or hi[2] > D:
                    self.fail("T3", f"{label}: child {c.kind} box {lo}..{hi} leaves the room ({W}, {H}, {D})")
                    continue
                for b in boxes:
                    if _overlap((lo, hi), b[1]):
                        self.fail("T3", f"{label}: child boxes overlap: {c.kind} {lo}..{hi} and {b[0]} {b[1]}")
                boxes.append((c.kind, (lo, hi)))
                hit = [q for q in lanes if all(lo[i] <= q[i] < hi[i] for i in range(3))]
                if hit:
                    self.fail("T13", f"{label}: child {c.kind} box {lo}..{hi} covers a doorway cell {hit[0]}")
                fc = floor_cell(c, cst)
                if fc[1] < 0:
                    self.fail("contract", f"{label}: child {c.kind} at origin y {c.origin[1]}: its jigsaw would sit "
                                          "below the room (child slots start at y 1)")
                    continue
                why = self.joinable(M[fc], be_cells, fc)
                if why:
                    self.fail("anchor", f"{label}: child {c.kind} jigsaw cell {fc} {why}")
                if fc in jig:
                    self.fail("anchor", f"{label}: two jigsaws in {fc}")
                jig[fc] = ("up_" + c.front, dict(name=self.s.slot_name(c.kind), target=self.s.room_name(c.kind),
                                                 pool=c.pool or self.pool_of(c.kind), joint="aligned",
                                                 final_state=pal.string(int(M[fc]))))
                self.places.setdefault((c.kind, c.pool if c.kind == "mob" else None), []).append(
                    (label, M, c, "room"))
            self.vm[key] = M
            self.vjig[key] = jig
            for c, s_, j in self.leaning(M, set(jig)):
                self.fail("place", f"{label}: {s_} at {c} leans on the jigsaw cell {j} (it pops under /place)")
            n_be = len(self.leaning(M, be_cells))
            if n_be:
                self.notes.append(f"place {label}: {n_be} block(s) lean on a block-entity cell (placed last; not "
                                  "measured to pop)")
            for b in be_cells & set(jig):
                self.fail("anchor", f"{label}: a jigsaw on the block entity at {b}")
            # T11
            air = (M == AIR) | ((M == OMIT) & np.broadcast_to(dk[:, None, :], M.shape))
            maybe = np.zeros((W + 2, H + 2, D + 2), bool)
            if mode == "air":
                maybe[:, 1:, :] = True                                     # sky round a cap or an add-on, never below
            maybe[1:-1, 1:-1, 1:-1] = air
            sure = air.copy()
            for _, (lo, hi) in boxes:
                sure[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]] = False       # a child may fill it
            self.t11(label, M, sure, maybe)

    # ------------------------------------------------------------ T11
    def t11(self, label, M, sure_air, maybe_air):
        """sure_air: cells guaranteed air (shape of M); maybe_air: M padded by one, cells that may be air."""
        pal = self.pal
        ids = {}
        for i in np.unique(M):
            ids.setdefault(pal.name(int(i)) if int(i) != OMIT else "", []).append(int(i))
        sp = np.zeros(tuple(n + 2 for n in M.shape), bool)
        sp[1:-1, 1:-1, 1:-1] = sure_air
        for n in sorted(set(ids) & SPRING_ROCK):
            self.fail("T11", f"{label}: {n} x {int(np.isin(M, ids[n]).sum())} (a lava spring takes it)")
        for n in sorted(set(ids) & BASE_STONE_NETHER):
            cells = np.argwhere(np.isin(M, ids[n])) + 1
            ok = np.zeros(len(cells), bool)
            for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                q = cells + d
                ok |= sp[q[:, 0], q[:, 1], q[:, 2]]
            if (~ok).any():
                self.fail("T11", f"{label}: {n} x {int((~ok).sum())} with no face on guaranteed air (ancient debris "
                                 f"takes it), e.g. {(cells[~ok][0] - 1).tolist()}")
        for group, dy, why in ((ROOTS_BELOW, -1, "weeping vines hang from it"),
                               (ROOTS_ABOVE, 1, "vines, fungi and roots grow from it")):
            for n in sorted(set(ids) & group):
                cells = np.argwhere(np.isin(M, ids[n])) + 1
                q = cells + (0, dy, 0)
                bad = maybe_air[q[:, 0], q[:, 1], q[:, 2]]
                if bad.any():
                    self.fail("T11", f"{label}: {n} x {int(bad.sum())} with air {'below' if dy < 0 else 'above'} "
                                     f"({why}), e.g. {(cells[bad][0] - 1).tolist()}")

    # ------------------------------------------------------------ blueprints
    def check_blueprints(self):
        s, pal, T, G = self.s, self.pal, self.s.tile, self.s.grid
        S = T * G
        rim_id = pal.state(RIM)
        for bp in s.blueprints:
            B = np.asarray(bp.model)
            if B.dtype.kind not in "ui" or tuple(B.shape) != (S, s.model_h, S):
                self.fail("T14", f"blueprint {bp.name}: shape {tuple(B.shape)} != ({S}, {s.model_h}, {S}) "
                                 f"({G} x {G} tiles of {T})")
                continue
            if int(B.max()) >= len(pal):
                self.fail("contract", f"blueprint {bp.name}: model is not palette indices of this Palette")
                continue
            B = B.astype(np.uint16).copy()
            m = s.margin
            ring = np.ones((S, S), bool)
            ring[m:S - m, m:S - m] = False
            if (B[ring[:, None, :].repeat(s.model_h, 1)] != OMIT).any():
                self.fail("T14", f"blueprint {bp.name}: the {m}-cell margin round the model is not OMIT")
            names = {pal.name(int(i)) for i in np.unique(B) if int(i) != OMIT}
            for bad in (JC.VOID, RIM, "minecraft:jigsaw"):
                if bad in names:
                    self.fail("contract", f"blueprint {bp.name}: carries {bad} (the kit writes skin, rim and jigsaws)")
            be_cells = {tuple(int(t) for t in c) for c in bp.be}
            for c in be_cells:
                if not all(0 <= c[i] < B.shape[i] for i in range(3)) or B[c] in (OMIT, AIR):
                    self.fail("contract", f"blueprint {bp.name}: block entity at {c} is not on a block")
            # slots (T2 shell side, T3, T13)
            jig, boxes, slotmask, floors = {}, {}, np.zeros(B.shape, bool), []
            for p in bp.slots:
                st = self.st.get(p.kind)
                if st is None or p.front not in FRONTS or p.kind == "mob" or p.pool:
                    self.fail("contract", f"blueprint {bp.name}: slot {p.kind!r} front {p.front!r} pool {p.pool!r} "
                                          "(a known kind, a front, no pool of its own; mobs go in rooms)")
                    continue
                lo, hi = box(p, st.size)
                if min(lo) < 0 or hi[0] > S or hi[1] > s.model_h or hi[2] > S:
                    self.fail("T3", f"blueprint {bp.name}: {p.kind} box {lo}..{hi} leaves the model")
                    continue
                t = (lo[0] // T, lo[2] // T)
                if (hi[0] - 1) // T != t[0] or (hi[2] - 1) // T != t[1]:
                    self.fail("T3", f"blueprint {bp.name}: {p.kind} box {lo}..{hi} crosses a tile seam (every room "
                                    "inside ONE tile)")
                    continue
                for (k2, b2) in boxes.get(t, []):
                    if _overlap((lo, hi), b2):
                        self.fail("T3", f"blueprint {bp.name}: slot boxes overlap in tile {t}: {p.kind} {lo}..{hi} "
                                        f"and {k2} {b2[0]}..{b2[1]}")
                boxes.setdefault(t, []).append((p.kind, (lo, hi)))
                slotmask[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]] = True
                fc = floor_cell(p, st)
                if fc[1] < 0 or (fc[0] // T, fc[2] // T) != t:
                    self.fail("anchor", f"blueprint {bp.name}: {p.kind} jigsaw cell {fc} is outside its tile")
                    continue
                why = self.joinable(B[fc], be_cells, fc)
                if why:
                    self.fail("anchor", f"blueprint {bp.name}: {p.kind} at {p.origin}: its floor cell {fc} {why}")
                if fc in jig:
                    self.fail("anchor", f"blueprint {bp.name}: two slots share the jigsaw cell {fc}")
                floors.append((fc, p))
                jig[fc] = None
                if st.round:     # T13: the shell writes every round cavity as AIR
                    W, H, D = st.size
                    X, Y, Z = np.indices((W, H, D))
                    px, py, pz = to_parent(p, st.size, X, Y, Z)
                    cav = np.broadcast_to(disk(st.size)[:, None, :], (W, H, D))
                    n_bad = int((cav & (B[px, py, pz] != AIR)).sum())
                    if n_bad:
                        self.fail("T13", f"blueprint {bp.name}: {p.kind} at {p.origin}: {n_bad} disk cell(s) of the "
                                         "shell are not AIR")
            # T14: containment, the rim and the skin, inside the fixed box (the capture generator's seal_model, T16)
            Gm, need, skin = JC.seal_model(B, pal, s.contain, None, True, RIM)
            pad = Gm.copy()
            pad[1:-1, 1:-1, 1:-1] = OMIT
            if (pad != OMIT).any():
                q = np.argwhere(pad != OMIT)[0] - 1
                self.fail("T14", f"blueprint {bp.name}: containment or skin would grow the model at {q.tolist()} "
                                 f"({int((pad != OMIT).sum())} cells): keep fluids and air off the model's faces")
            B = Gm[1:-1, 1:-1, 1:-1].copy()
            # T6 over the sealed shell (containment blocks are real neighbours)
            CN.apply(B, pal)
            diff = CN.unjoined(B, pal)
            if diff:
                self.fail("T6", f"blueprint {bp.name}: {len(diff)} connection state(s) unjoined, e.g. {diff[:3]}")
            for fc, p in floors:
                st = self.st[p.kind]
                jig[fc] = ("up_" + p.front, dict(name=s.slot_name(p.kind), target=s.room_name(p.kind),
                                                 pool=p.pool or self.pool_of(p.kind), joint="aligned",
                                                 final_state=pal.string(int(B[fc]))))
                self.places.setdefault((p.kind, None), []).append((f"blueprint {bp.name}", B, p, "shell"))
            # T8 over the shell: the capture generator filled the OMIT faces; an AIR face below or beside a fluid is a leak
            self.fluid_faces(f"blueprint {bp.name}", B)
            # T11 (slot boxes may be filled by a room: not guaranteed air)
            maybe = np.ones(tuple(n + 2 for n in B.shape), bool)
            maybe[1:-1, 1:-1, 1:-1] = np.isin(B, [AIR, OMIT, pal.state(JC.VOID)])
            self.t11(f"blueprint {bp.name}", B, (B == AIR) & ~slotmask, maybe)
            # the roof (NETHER_TOP 122, the ground-level delta counted)
            top = JC.roof_top(B, pal, s.start_y)
            try:
                JC.check_roof(top, s.start_y, s.nether, flag=f"blueprint {bp.name}")
            except SystemExit as e:
                self.fail("roof", str(e))
            # tiles: seams never on a slot's jigsaw, a block entity or the rim
            filled = [(a, b) for a in range(G) for b in range(G)
                      if (B[a * T:(a + 1) * T, :, b * T:(b + 1) * T] != OMIT).any()]
            if not filled:
                self.fail("T14", f"blueprint {bp.name}: empty")
                continue
            c = (G - 1) / 2
            root = min(filled, key=lambda t: ((t[0] - c) ** 2 + (t[1] - c) ** 2, t))
            blocked = set(jig) | be_cells | {tuple(int(v) for v in q) for q in np.argwhere(B == rim_id)}
            try:
                seams, depth, tiles = JC.tile_tree_any_y(B, T, root, pal, f"{s.ns}:{s.pack}", blocked=blocked,
                                                         prefix=f"{bp.name}/")
                JC.check_budget(tiles, T, root, 128 if s.terrain == "none" else 116, s.model_h)
            except SystemExit as e:
                self.fail("tiles", f"blueprint {bp.name}: {e}")
                continue
            jig.update(seams)
            self.shell[bp.name], self.sjig[bp.name], self.tree[bp.name] = B, jig, (tiles, depth, root)
            void_id = pal.state(JC.VOID)
            self.cells[bp.name] = {
                "written": int(((B != OMIT) & (B != void_id)).sum()), "air": int((B == AIR).sum()),
                "fluid": int(np.isin(B, [i for i in range(len(pal)) if i > AIR and JC.is_fluid(pal.string(i))]).sum()),
                "contained": int(need.sum()) - int((B == rim_id).sum()), "rim": int((B == rim_id).sum()),
                "skin": int((B == void_id).sum()), "tiles": len(tiles),
                "depth": max(depth.values()), "root": list(root), "top_y": top, "joins": len(seams) // 2}

    def fluid_faces(self, label, B):
        """T8 over a shell: the capture generator filled its OMIT faces; any other face below or beside a fluid must hold it too."""
        pal = self.pal
        fl = [i for i in range(len(pal)) if i > AIR and JC.is_fluid(pal.string(i))]
        if not fl:
            return
        P = np.full(tuple(n + 2 for n in B.shape), OMIT, np.uint16)
        P[1:-1, 1:-1, 1:-1] = B
        cells = np.argwhere(np.isin(B, fl)) + 1
        fname = np.array([pal.name(int(i)) for i in range(len(pal))], dtype=object)
        bad, n = [], 0
        for d in ((0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
            q = cells + d
            nb = P[q[:, 0], q[:, 1], q[:, 2]]
            me = B[cells[:, 0] - 1, cells[:, 1] - 1, cells[:, 2] - 1]
            for a, b_ in set(zip(me.tolist(), nb.tolist())):
                if CN.holds(*self.state(b_), fname[a]):
                    continue
                hit = np.nonzero((me == a) & (nb == b_))[0]
                n += len(hit)
                bad += [((cells[j] - 1).tolist(), pal.string(b_) if b_ else "OMIT") for j in hit[:2]]
        if bad:
            self.fail("T8", f"{label}: {n} fluid face(s) open below or beside, e.g. {bad[:3]}")

    # ------------------------------------------------------------ cross checks
    def check_cavities(self):
        """T2 for every (placement, variant); T8 for every fluid of every variant in every placement."""
        pal = self.pal
        for (kind, pool), places in self.places.items():
            st = self.st[kind]
            W, H, D = st.size
            X, Y, Z = np.indices((W, H, D))
            cands = self.kinds_variants(kind, pool)
            if not cands:
                where = places[0][0]
                self.fail("contract", f"slot kind {kind}{' ' + pool if pool else ''} is placed ({where}, "
                                      f"{len(places)} place(s)) and has no variants")
                continue
            for (plabel, PM, p, level) in places:
                px, py, pz = to_parent(p, st.size, X, Y, Z)
                pm = PM[px, py, pz]
                if st.round:
                    cav = np.broadcast_to(disk(st.size)[:, None, :], (W, H, D))
                    if level == "room":
                        n_bad = int((cav & (pm != AIR)).sum())
                        if n_bad:
                            self.fail("T13", f"{plabel}: round child {kind}: {n_bad} disk cell(s) of the room not AIR")
                else:
                    cav = pm == AIR
                if level == "shell":
                    self.beside_cavity(plabel, PM, p, st, cav, px, py, pz)
                for fam, v in cands:
                    M = self.vm.get((fam, v.name))
                    if M is None:
                        continue
                    out = (M != OMIT) & ~cav
                    if out.any():
                        q = np.argwhere(out)[0]
                        self.fail("T2", f"{fam}/{v.name} in {plabel} at {p.origin} {p.front}: {int(out.sum())} cell(s) "
                                        f"outside the cavity, e.g. local {q.tolist()} "
                                        f"({pal.string(int(M[tuple(q)]))} over {pal.string(int(pm[tuple(q)])) or 'OMIT'})")
                    self.fluids(fam, v, M, st, PM, p, plabel, level)

    def beside_cavity(self, plabel, PM, p, st, cav, px, py, pz):
        """T6 across pieces: no shell fence, wall, pane or bar beside a slot's cavity. Its join toward the room depends on
        the variant drawn, so no baked state is right for every copy (a read-back in game: wing window
        fences beside kitchen counters and a mob piece stayed unjoined in 6 of 8 copies)."""
        inside = {(int(a), int(b), int(c)) for a, b, c in zip(px[cav], py[cav], pz[cav])}
        hits = []
        for (a, b, c) in inside:
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                q = (a + dx, b, c + dz)
                if q in inside or not (0 <= q[0] < PM.shape[0] and 0 <= q[2] < PM.shape[2]):
                    continue
                n = self.state(PM[q])[0]
                if n and (CN.is_fence(n) or CN.is_wall(n) or CN.is_pane(n)):
                    hits.append((q, n))
        if hits:
            self.fail("T6", f"{plabel}: slot {p.kind} at {p.origin} {p.front}: {len(hits)} shell fence/wall/pane cell(s) "
                            f"beside its cavity (their join depends on the room drawn), e.g. {sorted(set(hits))[:2]}")

    def fluids(self, fam, v, M, st, PM, p, plabel, level):
        pal = self.pal
        fl = [i for i in np.unique(M) if int(i) > AIR and JC.is_fluid(pal.string(int(i)))]
        if not fl:
            return
        W, H, D = st.size
        for x, y, z in np.argwhere(np.isin(M, fl)):
            fname = pal.name(int(M[x, y, z]))
            for o in st.openings:
                if max(abs(int(x) - o[0]), abs(int(z) - o[1])) <= 2:
                    self.fail("T8", f"{fam}/{v.name}: {fname} at ({x}, {y}, {z}) within 2 cells of the opening {o}")
            for dx, dy, dz in ((0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
                n = (int(x) + dx, int(y) + dy, int(z) + dz)
                if all(0 <= n[i] < M.shape[i] for i in range(3)) and M[n] != OMIT:
                    i = int(M[n])
                    src = "itself"
                else:
                    q = tuple(int(t) for t in to_parent(p, st.size, *n))
                    i = int(PM[q]) if all(0 <= q[k] < PM.shape[k] for k in range(3)) else OMIT
                    src = plabel
                    if level == "room" and i == OMIT:
                        self.fail("T8", f"{fam}/{v.name}: {fname} at ({x}, {y}, {z}) is held by nothing its room "
                                        f"writes ({plabel})")
                        continue
                nm, pr = self.state(i)
                if not CN.holds(nm, pr, fname):
                    self.fail("T8", f"{fam}/{v.name}: {fname} at ({x}, {y}, {z}) leaks into {nm or 'OMIT'} at local "
                                    f"{n} ({src}, {p.origin} {p.front})")

    def depth(self):
        """T1: the deepest chain of pieces under every tile; size = its leaf depth (every parent shallower)."""
        memo = {}

        def chain(kind, pool, stack=()):
            k = (kind, pool)
            if k in memo:
                return memo[k]
            if k in stack:
                self.fail("T1", f"slot kind {kind} contains itself: {stack}")
                return 1
            best = 1
            for _, v in self.kinds_variants(kind, pool):
                for c in v.slots:
                    best = max(best, 1 + chain(c.kind, c.pool if c.kind == "mob" else None, stack + (k,)))
            memo[k] = best
            return best
        need = 0
        for bp in self.s.blueprints:
            if bp.name not in self.tree:
                continue
            tiles, depth, root = self.tree[bp.name]
            need = max(need, max(depth.values()) + 1)
            for p in bp.slots:
                if p.kind not in self.st:
                    continue
                lo, _ = box(p, self.st[p.kind].size)
                t = (lo[0] // self.s.tile, lo[2] // self.s.tile)
                need = max(need, depth.get(t, 0) + chain(p.kind, None))
        return need

    def loot(self):
        """Every loot table and trial-spawner config a block entity, a trial config or a loot table names."""
        refs = []

        def walk(v, where):
            if isinstance(v, dict):
                for k, x in v.items():
                    if k in ("LootTable", "loot_table", "override_loot_table_to_display", "items_to_drop_when_ominous") \
                            and isinstance(x, str):
                        refs.append(("loot", where, x))
                    elif k in ("normal_config", "ominous_config") and isinstance(x, str):
                        refs.append(("trial", where, x))
                    elif k == "loot_tables_to_eject" and isinstance(x, list):
                        refs.extend(("loot", where, e["data"]) for e in x if isinstance(e, dict)
                                    and isinstance(e.get("data"), str))
                    elif k == "type" and x == "minecraft:loot_table" and isinstance(v.get("value"), str):
                        refs.append(("loot", where, v["value"]))
                    else:
                        walk(x, where)
            elif isinstance(v, (list, tuple)):
                for x in v:
                    walk(x, where)
        for bp in self.s.blueprints:
            walk(list(bp.be.values()), f"blueprint {bp.name}")
        for fam, _, v in self._all_variants():
            walk(list(v.be.values()), f"{fam}/{v.name}")
        have = {"loot": set(), "trial": set()}
        for rel, content in self.s.extra.items():
            parts = rel.split("/")
            if len(parts) > 3 and parts[0] == "data" and rel.endswith(".json"):
                if parts[2] in ("loot_table", "trial_spawner"):
                    have["loot" if parts[2] == "loot_table" else "trial"].add(f"{parts[1]}:" + "/".join(parts[3:])[:-5])
                obj = content if isinstance(content, dict) else json.loads(content)
                walk(obj, rel)
        vanilla = self.s.vanilla_loot
        if vanilla is None and any(r[2].startswith("minecraft:") for r in refs if r[0] == "loot"):
            try:
                import _versions
                import scaffold_trial
                vanilla = scaffold_trial.Vanilla(_versions.DEFAULT).loot
            except SystemExit as e:
                self.fail("loot", f"vanilla loot tables unreadable ({e}); cannot resolve the minecraft: ones")
                vanilla = set()
        for kind, where, rid in refs:
            if kind == "loot" and rid not in have["loot"] and rid not in (vanilla or set()):
                self.fail("loot", f"{where}: loot table {rid} does not exist (vanilla or this pack)")
            if kind == "trial" and not rid.startswith("minecraft:") and rid not in have["trial"]:
                self.fail("loot", f"{where}: trial spawner config {rid} is not in this pack")
        return len(refs)

    # ------------------------------------------------------------ run
    def check(self):
        self.check_spec()
        self.check_variants()
        self.check_blueprints()
        self.check_cavities()
        self.size = self.depth()
        if self.size > MAX_SIZE:
            self.fail("T1", f"the deepest pool chain needs size {self.size} > {MAX_SIZE}")
        self.loot_refs = self.loot()
        used = {k for k, _ in self.places}
        for k in self.s.variants:
            if k not in used:
                self.notes.append(f"slot kind {k}: {len(self.s.variants[k])} variant(s), never placed")
        if self.fails:
            raise KitError(f"{TAG} FAIL: {len(self.fails)} problem(s), nothing written:\n  " + "\n  ".join(self.fails))


def check_size(size: int, need: int):
    """T1 (A1, X2): a piece at depth == size draws only its fallback, so every parent must sit shallower than size."""
    if size < need:
        raise KitError(f"{TAG} FAIL T1: size {size} < {need}: the deepest pieces would get no children")
    if size > MAX_SIZE:
        raise KitError(f"{TAG} FAIL T1: size {size} > {MAX_SIZE}")


def shell_processors(contain: str, wear) -> dict:
    """T5/T14: the seal rule, the rim rules, the wear rules, then block_ignore last."""
    seal, ignore = JC.seal_processors(contain)["processors"]
    rim = {"processor_type": "minecraft:rule", "rules": [
        {"input_predicate": {"predicate_type": "minecraft:block_match", "block": RIM},
         "location_predicate": {"predicate_type": "minecraft:block_match", "block": "minecraft:lava"},
         "output_state": "minecraft:lava"},
        {"input_predicate": {"predicate_type": "minecraft:block_match", "block": RIM},
         "location_predicate": {"predicate_type": "minecraft:always_true"}, "output_state": contain}]}
    out = [seal, rim]
    if wear:
        out.append({"processor_type": "minecraft:rule", "rules": [
            {"input_predicate": {"predicate_type": "minecraft:random_block_match", "block": i, "probability": p},
             "location_predicate": {"predicate_type": "minecraft:always_true"}, "output_state": o}
            for i, p, o in wear]})
    return {"processors": out + [ignore]}


def _id_path(rid: str, folder: str, ext: str) -> Path:
    ns, path = rid.split(":", 1)
    return Path("data") / ns / folder / f"{path}{ext}"


def build(spec: Spec, out, zip_path=None, quiet: bool = False) -> dict:
    """Check everything, then write out/pack/, the zip (out/<pack>.zip unless zip_path) and out/kit.json."""
    b = _Build(spec)
    b.check()
    s, pal = spec, spec.pal
    size = b.size
    check_size(size, b.depth())
    out = Path(out)
    pk = out / "pack"
    if pk.exists():
        shutil.rmtree(pk)
    pk.mkdir(parents=True)
    T = s.tile
    shell_proc = f"{s.ns}:{s.pack}_shell"
    starts, counts, manifest_bp = [], {}, {}
    for bp in s.blueprints:
        B, jig, (tiles, depth, root) = b.shell[bp.name], b.sjig[bp.name], b.tree[bp.name]
        be = {tuple(int(t) for t in k): v for k, v in bp.be.items()}
        written = 0
        for (a, c) in tiles:
            sub = B[a * T:(a + 1) * T, :, c * T:(c + 1) * T]
            nbt, n = pack_template(sub, pal, (a * T, c * T), lambda x, y, z: jig.get((x, y, z)), be, B.shape[1],
                                   s.data_version, keys=s.keys)
            loc = f"{s.ns}:{s.pack}/{bp.name}/tile_{a}_{c}"
            f = pk / _id_path(loc, "structure", ".nbt")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(nbt)
            written += n
            if (a, c) == root:
                starts.append(JC.pool_element(loc, shell_proc, bp.weight))
            else:
                JC.write_json(pk / _id_path(f"{s.ns}:{s.pack}/{bp.name}/t_{a}_{c}", "worldgen/template_pool", ".json"),
                              JC.pool_json([JC.pool_element(loc, shell_proc)]))
        if written != int((B != OMIT).sum()):
            raise KitError(f"{TAG} FAIL blueprint {bp.name}: wrote {written} of {int((B != OMIT).sum())} model cells")
        counts[f"tiles/{bp.name}"] = len(tiles)
        manifest_bp[bp.name] = dict(b.cells[bp.name], weight=bp.weight, tiles_list=[list(t) for t in tiles],
                                    slots=[{"kind": p.kind, "origin": list(p.origin), "front": p.front,
                                            "box": [list(v) for v in box(p, b.st[p.kind].size)],
                                            "tile": [box(p, b.st[p.kind].size)[0][0] // T,
                                                     box(p, b.st[p.kind].size)[0][2] // T],
                                            "jigsaw": list(floor_cell(p, b.st[p.kind])),
                                            "pool": p.pool or b.pool_of(p.kind)} for p in bp.slots])
    JC.write_json(pk / _id_path(f"{s.ns}:{s.pack}/start", "worldgen/template_pool", ".json"), JC.pool_json(starts))
    # room, cap and add-on pools; mob pools per theme and role
    pools = {}
    for fam, kind, v in b._all_variants():
        M, jig = b.vm[(fam, v.name)], b.vjig[(fam, v.name)]
        be = {tuple(int(t) for t in k): x for k, x in v.be.items()}
        nbt, n = pack_template(M, pal, (0, 0), lambda x, y, z: jig.get((x, y, z)), be, M.shape[1], s.data_version,
                               keys=s.keys, entities=v.entities)
        loc = f"{s.ns}:{s.pack}/{fam}/{v.name}"
        f = pk / _id_path(loc, "structure", ".nbt")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(nbt)
        if kind == "mob":
            _, t, r = fam.split("/")
            pid = f"{s.ns}:mobs/{r}/{t}"
        else:
            pid = b.pool_of(kind)
        pools.setdefault((pid, kind), []).append(JC.pool_element(loc, "minecraft:empty", v.weight))   # T5: no wear
        counts[fam] = counts.get(fam, 0) + 1
    for (pid, kind), els in pools.items():
        if kind != "mob" and s.empty.get(kind):
            els = els + [{"weight": s.empty[kind], "element": {"element_type": "minecraft:empty_pool_element"}}]
        JC.write_json(pk / _id_path(pid, "worldgen/template_pool", ".json"), JC.pool_json(els))
    aliases = None
    if s.mobs:
        for r in s.mob_roles:   # never drawn (the alias replaces it); empty, so a failed bind shows as a missing mob
            JC.write_json(pk / _id_path(s.mob_alias(r), "worldgen/template_pool", ".json"),
                          JC.pool_json([{"weight": 1, "element": {"element_type": "minecraft:empty_pool_element"}}]))
        aliases = [{"type": "minecraft:random_group", "groups": [
            {"weight": s.mob_theme_weight.get(t, 1),
             "data": [{"type": "minecraft:direct", "alias": s.mob_alias(r), "target": f"{s.ns}:mobs/{r}/{t}"}
                                   for r in s.mob_roles]} for t in (s.mob_themes or sorted(s.mobs))]}]
    JC.write_json(pk / _id_path(shell_proc, "worldgen/processor_list", ".json"), shell_processors(s.contain, s.wear))
    budget = 128 if s.terrain == "none" else 116
    structure = JC.structure_json(s.biomes, s.step, s.terrain, f"{s.ns}:{s.pack}/start", size, budget, s.start_y,
                                  s.nether, spawn_overrides=SPAWN_OVERRIDES, pool_aliases=aliases)
    JC.write_json(pk / _id_path(f"{s.ns}:{s.pack}", "worldgen/structure", ".json"), structure)
    r = max(reach(b.tree[n][0], b.tree[n][2], T) for n in b.tree)
    chunks = exclusion_chunks(r) if s.nether else None
    JC.write_json(pk / _id_path(f"{s.ns}:{s.pack}", "worldgen/structure_set", ".json"),
                  JC.structure_set_json(f"{s.ns}:{s.pack}", s.spread, chunks))
    for rel, content in sorted(s.extra.items()):
        f = pk / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, dict):
            JC.write_json(f, content)
        elif isinstance(content, bytes):
            f.write_bytes(content)
        else:
            f.write_text(content)
    JC.write_json(pk / "pack.mcmeta", JC.mcmeta(s.description or f"{s.ns}:{s.pack} (procedural, )",
                                                s.pack_format))
    z = Path(zip_path) if zip_path else out / f"{s.pack}.zip"
    JC.write_zip(pk, z)
    cost = None
    if s.nether:
        f12, fc = free_share(JC.EXCLUSION_CHUNKS), free_share(chunks)
        cost = {"chunks": chunks, "reach": r, "free_share_r10": round(f12, 4), "free_share": round(fc, 4),
                "rarer": round(f12 / fc, 2) if fc else None}
    report = {"zip": str(z), "zip_bytes": z.stat().st_size, "sha256": hashlib.sha256(z.read_bytes()).hexdigest(),
              "size": size, "blueprints": manifest_bp, "templates": counts,
              "templates_total": sum(counts.values()), "slot_kinds": sorted({k for k, _ in b.places}),
              "exclusion": cost, "loot_refs": b.loot_refs, "notes": b.notes,
              "processors": shell_proc, "start_y": s.start_y, "ns": s.ns, "pack": s.pack,
              "variants": {k: [{"name": v.name, "weight": v.weight,
                                "slots": [{"kind": c.kind, "origin": list(c.origin), "front": c.front,
                                           "pool": c.pool or b.pool_of(c.kind)} for c in v.slots]}
                               for v in vs] for k, vs in s.variants.items()},
              "mobs": {t: {r_: [v.name for v in vs] for r_, vs in roles.items()} for t, roles in s.mobs.items()}}
    (out / "kit.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    if not quiet:
        for n, c in manifest_bp.items():
            print(f"{TAG} blueprint {n}: {c['tiles']} tiles, depth {c['depth']}, root {tuple(c['root'])}, "
                  f"{c['joins']} seams, {len(c['slots'])} slots; written {c['written']} (air {c['air']}, fluid {c['fluid']}, "
                  f"contained {c['contained']}, rim {c['rim']}), skin {c['skin']}, top y {c['top_y']}")
        print(f"{TAG} size {size} (deepest chain); templates {report['templates_total']}: "
              + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        if cost:
            print(f"{TAG} T10 exclusion zone {chunks} chunks for a reach of {r} blocks (R10: {JC.EXCLUSION_CHUNKS} for "
                  f"{R10_REACH}): {100 * cost['free_share']:.1f}% of candidate chunks clear of nether_complexes vs "
                  f"{100 * cost['free_share_r10']:.1f}% at {JC.EXCLUSION_CHUNKS}: castles {cost['rarer']}x rarer")
        for n in b.notes:
            print(f"{TAG} note: {n}")
        print(f"{TAG} {report['loot_refs']} loot/config references resolved; zip {report['zip_bytes']} bytes "
              f"sha256 {report['sha256'][:16]} -> {z}")
    return report
