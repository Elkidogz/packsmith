"""Puzzle rooms for the keep's F2 puzzle half: slot keep_puzzle, 21 x 7 x 17 (DESIGN.md section 6; review conditions
T7, T8, T15, T18). Redstone only, so every copy carries its own state and needs no functions.

Four builders, each a family of seeded variants, every one written in its SETTLED state: natural generation runs no
block updates (X4, reproduced), so a template must already hold what the game computes after them. `settle()` computes
that state with vanilla's rules for the parts used here (wire shape and power, wall torch, lever, stone plate, iron
door, dispenser); puzzle_bench.py proves it in a 26.3 world: each variant is placed WITH updates from its unsettled
`raw` form, ticked, read back and compared cell for cell (T7.1), then placed as natural generation does (`place
template ... strict`, measured: no updates), updated by force next to every part and fluid, solved, given wrong
inputs (T7.2), and placed twice side by side (T7.3).

Frame (contract.py keep_puzzle): local north (z 0) is the seam. Arrival = the turret door (9, 16); exit = the seam
door (3, 0); (17, 0) is walled by the shell on F2 but kept walkable here (contract rule 2), and it lies BEHIND the
gate in every type, so an open doorway there would not bypass it. Every type gates the exit (T18):
  lever_lock    20  6 levers, 3 correct (C(6, 3)); torch AND with wrong-lever inhibit; iron door inside the volume;
                    the hint is gilded plaques above the correct levers
  hidden_lever  12  one real lever under one of 4 banners (4 spots x 3 decoy layouts); iron door
  lava_parkour  16  a generated pillar route over contained lava; strict reach (gap <= 3, rise <= 1, headroom in the
                    7-high room, no magma on the route); with the pillars gone the exit is unreachable. It reads as a
                    puzzle: the route's caps are gilded and no decoy
                    is, a pad marks the landing, and a lit portal frames the exit door over a notch in the platform
  plate_path    12  a 9 x 6 plate field; wrong plates feed a hidden wire network that fires wall dispensers loaded
                    with fire charges; the safe path is random-monotone over worn (cracked) bricks; no mob slot (T15)
Pool weights are divided across each type's variants: every type totals 240.

    v = lever_lock(7)                 # Variant: model, pal, bes, weight, meta (solution, gate, slots)
    vs = variants()                   # all 60 in pool order
    check(v)                          # [] or the problems
    evaluate(v, {(6, 1, 6): True})    # the offline circuit: {"door_open", "triggered"}
"""
from __future__ import annotations

import importlib.util
import itertools
import math
import random
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

_HERE = Path(__file__).resolve().parent
_VENDOR = _HERE.parent / "vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))
from structure_writer import AIR, OMIT, Byte, Palette  # noqa: E402

_CONTRACT = _HERE.parents[1] / "examples" / "nether_castle" / "contract.py"
_C = None


def contract():
    """The castle's slot contract (examples/nether_castle/contract.py), loaded by path: the frame, LOOT, PEDESTAL."""
    global _C
    if _C is None:
        spec = importlib.util.spec_from_file_location("packsmith_nc_contract", _CONTRACT)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod                  # dataclasses resolve their module through sys.modules
        spec.loader.exec_module(mod)
        _C = mod
    return _C


# ------------------------------------------------------------------ states (every property written: canonical text)
A = "minecraft:air"
WALL = "minecraft:polished_blackstone_bricks"
TRIM = "minecraft:polished_blackstone"
CHIS = "minecraft:chiseled_polished_blackstone"
CRACK = "minecraft:cracked_polished_blackstone_bricks"
GILD = "minecraft:gilded_blackstone"
SHROOM = "minecraft:shroomlight"
SBAS = "minecraft:smooth_basalt"
PBAS = "minecraft:polished_basalt[axis=y]"
MAGMA = "minecraft:magma_block"
LAVA = "minecraft:lava[level=0]"
LANTERN = "minecraft:lantern[hanging=false,waterlogged=false]"
WIRE_N = "minecraft:redstone_wire"
PLATE_N = "minecraft:polished_blackstone_pressure_plate"
WTORCH_N = "minecraft:redstone_wall_torch"
LEVER_N = "minecraft:lever"
DOOR_N = "minecraft:iron_door"
DISP_N = "minecraft:dispenser"
BANNER_N = "minecraft:red_wall_banner"
CHEST_N = "minecraft:chest"
WIRE0 = WIRE_N + "[east=none,north=none,power=0,south=none,west=none]"      # a dot: what a raw template carries
PLATE0 = PLATE_N + "[powered=false]"
FIRE_CHARGES = 16


def lever(facing, on=False):
    return f"{LEVER_N}[face=wall,facing={facing},powered={'true' if on else 'false'}]"


def wtorch(facing, lit=True):
    return f"{WTORCH_N}[facing={facing},lit={'true' if lit else 'false'}]"


def door(half, facing="north", hinge="left", opened=False):
    o = "true" if opened else "false"
    return f"{DOOR_N}[facing={facing},half={half},hinge={hinge},open={o},powered={o}]"


def dispenser(facing):
    return f"{DISP_N}[facing={facing},triggered=false]"


def chest(facing):
    return f"{CHEST_N}[facing={facing},type=single,waterlogged=false]"


def stairs(facing, block="polished_blackstone_brick"):
    return f"minecraft:{block}_stairs[facing={facing},half=bottom,shape=straight,waterlogged=false]"


def banner(facing):
    return f"{BANNER_N}[facing={facing}]"


def split(s: str):
    """'ns:id[a=b,...]' -> ('ns:id', {a: b})."""
    if "[" not in s:
        return s, {}
    n, rest = s[:-1].split("[", 1)
    return n, dict(kv.split("=", 1) for kv in rest.split(",") if kv)


def join(name, props):
    return name + ("[" + ",".join(f"{k}={v}" for k, v in sorted(props.items())) + "]" if props else "")


def name_of(s: str) -> str:
    return s.split("[", 1)[0]


# full opaque cubes in this module's palette (plus the shell): redstone conductors, wire supports, standing blocks
CONDUCTORS = {WALL, TRIM, CHIS, CRACK, GILD, SHROOM, SBAS, "minecraft:polished_basalt", MAGMA, DISP_N,
              "minecraft:crimson_planks", "minecraft:warped_planks", "minecraft:red_nether_bricks",
              "minecraft:nether_bricks", "minecraft:deepslate_tiles"}
SOURCES = {WTORCH_N, "minecraft:redstone_torch", LEVER_N, PLATE_N, "minecraft:redstone_block"}
REDSTONE = {WIRE_N, WTORCH_N, LEVER_N, PLATE_N, DOOR_N, DISP_N}
FLUIDS = {"minecraft:lava", "minecraft:water"}
# no body collision: a player walks through these (and stands on the block under them)
PASS = {A, WIRE_N, PLATE_N, LEVER_N, WTORCH_N, BANNER_N}
# T11: base_stone_nether (ancient debris replaces it), spring_lava's stones, wart blocks (weeping vines root there)
FORBIDDEN = {"minecraft:netherrack", "minecraft:basalt", "minecraft:blackstone", "minecraft:deepslate",
             "minecraft:tuff", "minecraft:calcite", "minecraft:stone", "minecraft:nether_wart_block",
             "minecraft:warped_wart_block"}
DIRS = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
OPP = {"north": "south", "south": "north", "east": "west", "west": "east"}
SIX = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


# ------------------------------------------------------------------ the frame
@dataclass(frozen=True)
class Frame:
    """The slot volume the layouts are drawn for. Only the keep_puzzle geometry is supported (refused otherwise)."""
    size: tuple = (21, 7, 17)
    arrival: tuple = (9, 16)          # turret door (x, z)
    exit: tuple = (3, 0)              # seam door behind the gate
    others: tuple = ((17, 0),)        # further openings, kept walkable (rule 2) and behind the gate
    anchor: tuple = (10, 0, 8)

    @property
    def openings(self):
        return (self.exit,) + tuple(self.others) + (self.arrival,)

    def inside(self, o):
        """The cell just inside an opening (rule 2 keeps it walkable too)."""
        x, z = o
        W, _, D = self.size
        return (x + (1 if x == 0 else -1 if x == W - 1 else 0), z + (1 if z == 0 else -1 if z == D - 1 else 0))


def keep_frame() -> Frame:
    """The keep_puzzle frame read from contract.py (refused if the contract has moved away from these layouts)."""
    s = contract().SLOTS["keep_puzzle"]
    f = Frame()
    if tuple(s.size) != f.size or set(map(tuple, s.openings)) != set(f.openings) or tuple(s.anchor) != f.anchor:
        raise ValueError(f"contract keep_puzzle {s.size} {s.openings} anchor {s.anchor} no longer matches the puzzle "
                         f"layouts {f.size} {f.openings} {f.anchor}")
    return f


# ------------------------------------------------------------------ the variant
@dataclass
class Variant:
    type: str
    index: int
    name: str                          # template path below the pool, e.g. lever_lock_07
    slot: str
    model: np.ndarray                  # uint16 [x, y, z]; no OMIT (the room writes its whole volume)
    pal: Palette
    bes: dict                          # {(x, y, z): nbt} in structure_writer.p_value types (Byte for Slot)
    weight: int
    meta: dict = field(default_factory=dict)
    states: np.ndarray = None          # object [x, y, z]: the settled state strings (== pal.string(model))
    raw: np.ndarray = None             # object [x, y, z]: the same build UNSETTLED (dots, lit torches), for T7.1

    def location(self, ns=None):
        return f"{ns or contract().NS}:rooms/{self.slot}/{self.name}"


class _G:
    """A room under construction: state strings [x, y, z], all air."""

    def __init__(self, size):
        self.a = np.full(size, A, object)
        self.bes = {}

    def __setitem__(self, p, s):
        x, y, z = p
        if not (0 <= x < self.a.shape[0] and 0 <= y < self.a.shape[1] and 0 <= z < self.a.shape[2]):
            raise ValueError(f"cell {p} is outside the {self.a.shape} volume (rule 1)")
        self.a[x, y, z] = s

    def __getitem__(self, p):
        return self.a[p]

    def box(self, xs, ys, zs, s):
        for x in range(xs[0], xs[1] + 1):
            for y in range(ys[0], ys[1] + 1):
                for z in range(zs[0], zs[1] + 1):
                    self[x, y, z] = s


# ------------------------------------------------------------------ the settle: vanilla's rules for these parts
class _Sim:
    """Cells outside the volume read as the shell (a solid conductor). Mirrors RedStoneWireBlock (getConnectingSide,
    getConnectionState, calculateTargetStrength, getSignal), RedstoneTorchBlock, LeverBlock, BasePressurePlateBlock,
    DoorBlock.neighborChanged and DispenserBlock (with quasi-connectivity), for the parts used here."""
    SHELL = WALL

    def __init__(self, a, inputs=None):
        self.a = a.copy()
        self.W, self.H, self.D = a.shape
        for p, on in (inputs or {}).items():
            n, pr = split(self.a[p])
            if n == LEVER_N or n == PLATE_N:
                pr["powered"] = "true" if on else "false"
                self.a[p] = join(n, pr)
            else:
                raise ValueError(f"input {p} is {self.a[p]}, not a lever or a plate")
        self.wires = [tuple(int(v) for v in c) for c in np.argwhere(np.vectorize(name_of)(self.a) == WIRE_N)]
        self.shape = {w: self.wire_shape(w) for w in self.wires}
        self.P = {w: 0 for w in self.wires}

    def s(self, p):
        x, y, z = p
        if 0 <= x < self.W and 0 <= y < self.H and 0 <= z < self.D:
            return self.a[x, y, z]
        return self.SHELL

    def n(self, p):
        return name_of(self.s(p))

    def cond(self, p):
        return self.n(p) in CONDUCTORS

    def on(self, p):
        st = self.s(p)
        n = name_of(st)
        if n == WTORCH_N or n == "minecraft:redstone_torch":
            return "lit=true" in st
        if n in (LEVER_N, PLATE_N):
            return "powered=true" in st
        return n == "minecraft:redstone_block"

    def attach(self, p):
        """The block a wall torch or a wall lever hangs on."""
        _, pr = split(self.s(p))
        dx, dz = DIRS[pr["facing"]]
        return (p[0] - dx, p[1], p[2] - dz)

    def wire_shape(self, p):
        x, y, z = p
        climb = not self.cond((x, y + 1, z))
        side = {}
        for d, (dx, dz) in DIRS.items():
            q = (x + dx, y, z + dz)
            v = "none"
            if climb and self.cond(q) and self.n((x + dx, y + 1, z + dz)) == WIRE_N:
                v = "up"
            elif self.n(q) == WIRE_N or self.n(q) in SOURCES or \
                    (not self.cond(q) and self.n((x + dx, y - 1, z + dz)) == WIRE_N):
                v = "side"
            side[d] = v
        ns = side["north"] != "none" or side["south"] != "none"
        ew = side["east"] != "none" or side["west"] != "none"
        if not ns and not ew:
            raise ValueError(f"wire {p} joins nothing: it would stay a dot and power nothing")
        if not ns:
            side["east"] = side["east"] if side["east"] != "none" else "side"
            side["west"] = side["west"] if side["west"] != "none" else "side"
        if not ew:
            side["north"] = side["north"] if side["north"] != "none" else "side"
            side["south"] = side["south"] if side["south"] != "none" else "side"
        return side

    def wire_nbrs(self, p):
        x, y, z = p
        up_cond = self.cond((x, y + 1, z))
        for dx, dz in DIRS.values():
            q = (x + dx, y, z + dz)
            if self.n(q) == WIRE_N:
                yield q
            if self.cond(q):
                if not up_cond and self.n((x + dx, y + 1, z + dz)) == WIRE_N:
                    yield (x + dx, y + 1, z + dz)
            elif self.n((x + dx, y - 1, z + dz)) == WIRE_N:
                yield (x + dx, y - 1, z + dz)

    def strong(self, b):
        """Direct (non-wire) power into conductor b: a lit torch under it, a powered lever on it, a pressed plate on it."""
        if not self.cond(b):
            return False
        x, y, z = b
        below, above = (x, y - 1, z), (x, y + 1, z)
        if self.n(below) in (WTORCH_N, "minecraft:redstone_torch") and self.on(below):
            return True
        if self.n(above) == PLATE_N and self.on(above):
            return True
        for dx, dy, dz in SIX:
            q = (x + dx, y + dy, z + dz)
            if self.n(q) == LEVER_N and self.on(q):
                _, pr = split(self.s(q))
                face = pr["face"]
                if (face == "wall" and self.attach(q) == b) or (face == "floor" and q == above) or \
                        (face == "ceiling" and q == below):
                    return True
        return False

    def wire_src(self, w):
        x, y, z = w
        for dx, dy, dz in SIX:
            q = (x + dx, y + dy, z + dz)
            n = self.n(q)
            if n in SOURCES and self.on(q):
                return 15
            if n in CONDUCTORS and self.strong(q):
                return 15
        return 0

    def power(self):
        src = {w: self.wire_src(w) for w in self.wires}
        P = dict(src)
        nb = {w: list(self.wire_nbrs(w)) for w in self.wires}
        changed = True
        while changed:
            changed = False
            for w in self.wires:
                best = max([src[w]] + [P[v] - 1 for v in nb[w]])
                if best > P[w]:
                    P[w] = best
                    changed = True
        self.P = P

    def wire_into(self, q, p):
        """Does wire q (powered) point into cell p? (it powers the block under it and the sides it is joined to)"""
        if self.P.get(q, 0) <= 0:
            return False
        if p == (q[0], q[1] - 1, q[2]):
            return True
        if p[1] != q[1]:
            return False
        d = next(k for k, (dx, dz) in DIRS.items() if (q[0] + dx, q[2] + dz) == (p[0], p[2]))
        return self.shape[q][d] != "none"

    def powered(self, b):
        """A conductor holding any signal (strong, or a wire pointing into it)."""
        if not self.cond(b):
            return False
        if self.strong(b):
            return True
        x, y, z = b
        return any(self.n(q) == WIRE_N and self.wire_into(q, b)
                   for q in ((x + dx, y + dy, z + dz) for dx, dy, dz in SIX))

    def emits_into(self, q, p):
        n = self.n(q)
        if n in (WTORCH_N, "minecraft:redstone_torch"):
            return self.on(q) and (n != WTORCH_N or self.attach(q) != p) and \
                (n != "minecraft:redstone_torch" or p != (q[0], q[1] - 1, q[2]))
        if n in (LEVER_N, PLATE_N, "minecraft:redstone_block"):
            return self.on(q)
        if n == WIRE_N:
            return self.wire_into(q, p)
        if n in CONDUCTORS:
            return self.powered(q)
        return False

    def has_signal(self, p):
        x, y, z = p
        return any(self.emits_into((x + dx, y + dy, z + dz), p) for dx, dy, dz in SIX)

    def run(self):
        torches = [tuple(int(v) for v in c) for c in np.argwhere(np.vectorize(name_of)(self.a) == WTORCH_N)]
        for t in torches:                                       # start lit, as the raw template does
            self.a[t] = join(WTORCH_N, dict(split(self.a[t])[1], lit="true"))
        for _ in range(64):
            self.power()
            flip = [t for t in torches if self.on(t) == self.powered(self.attach(t))]
            if not flip:
                break
            for t in flip:
                lit = not self.powered(self.attach(t))
                self.a[t] = join(WTORCH_N, dict(split(self.a[t])[1], lit="true" if lit else "false"))
        else:
            raise ValueError("the circuit does not settle (a torch clock)")
        out = self.a.copy()
        for w in self.wires:
            out[w] = join(WIRE_N, dict(self.shape[w], power=str(self.P[w])))
        rep = {"door_open": {}, "triggered": set()}
        for c in np.argwhere(np.vectorize(name_of)(self.a) == DOOR_N):
            c = tuple(int(v) for v in c)
            n, pr = split(self.a[c])
            other = (c[0], c[1] + (1 if pr["half"] == "lower" else -1), c[2])
            o = self.has_signal(c) or self.has_signal(other)
            out[c] = join(n, dict(pr, open=str(o).lower(), powered=str(o).lower()))
            if pr["half"] == "lower":
                rep["door_open"][c] = o
        for c in np.argwhere(np.vectorize(name_of)(self.a) == DISP_N):
            c = tuple(int(v) for v in c)
            n, pr = split(self.a[c])
            t = self.has_signal(c) or self.has_signal((c[0], c[1] + 1, c[2]))
            out[c] = join(n, dict(pr, triggered=str(t).lower()))
            if t:
                rep["triggered"].add(c)
        return out, rep


def settle(a, inputs=None):
    """(settled state strings, {"door_open": {lower cell: bool}, "triggered": {dispenser cells}}) for the inputs
    ({lever or plate cell: on}); every other lever and plate keeps its written state."""
    return _Sim(a, inputs).run()


def live_fragile(a):
    """Wires a LIVE `/place` leaves dark: [(wire, settled power, power through safe sources only)]. /place sets the
    blocks one by one (template order, chunk by chunk) with their on-place effects and no neighbour updates: a wire
    reads its neighbours once, when it is set; a torch set later updates the neighbours of its six neighbours (so a
    wire beside the brick above it re-reads) but not the wire beside the torch itself; a lever, plate or redstone block
    updates nothing. So a resting wire's power must come through a brick a lit torch stands under. Wire to wire is
    safe either way (a wire set beside another makes it re-read). Measured: fix/live_place.py, 81 of 240 lever copies
    dark before this rule, verify e: 5 of 5 hidden levers."""
    sim = _Sim(a)
    sim.power()
    safe = {}
    for w in sim.wires:
        x, y, z = w
        safe[w] = 0
        for dx, dy, dz in SIX:
            q = (x + dx, y + dy, z + dz)
            below = (q[0], q[1] - 1, q[2])
            if sim.cond(q) and sim.n(below) in (WTORCH_N, "minecraft:redstone_torch") and sim.on(below):
                safe[w] = 15
    nb = {w: list(sim.wire_nbrs(w)) for w in sim.wires}
    changed = True
    while changed:
        changed = False
        for w in sim.wires:
            best = max([safe[w]] + [safe[v] - 1 for v in nb[w]])
            if best > safe[w]:
                safe[w] = best
                changed = True
    return [(w, sim.P[w], safe[w]) for w in sim.wires if safe[w] < sim.P[w]]


def unsettle(a):
    """The raw form the bench places WITH updates (T7.1): wires as dots at power 0, torches lit, doors shut, and
    dispensers marked triggered - a triggered dispenser fires only after it has seen no power, so the settling
    transient (a lit T2 for a tick) spends no charge (measured: idle ones fired once). Everything else as built."""
    out = a.copy()
    for c in np.argwhere(np.vectorize(name_of)(a) != ""):
        c = tuple(int(v) for v in c)
        n, pr = split(a[c])
        if n == WIRE_N:
            out[c] = WIRE0
        elif n == WTORCH_N:
            out[c] = join(n, dict(pr, lit="true"))
        elif n == DOOR_N:
            out[c] = join(n, dict(pr, open="false", powered="false"))
        elif n == DISP_N:
            out[c] = join(n, dict(pr, triggered="true"))
    return out


# ------------------------------------------------------------------ walking and jumping (T18 reach / bypass)
def _walk(a, starts, goals, jumps=0, rise_gap=3, diag=False, no_magma=False, solid=(), passable=(), unstandable=()):
    """BFS over standing positions (x, feet y, z): support under, two passable cells (check_reach's standing rule,
    ice castle tooling/check_reach.py). Steps: 4-neighbour, up 1 with 3 cells of head room at the start, down <= 3.
    jumps > 0: straight gaps of 1..jumps (up 1 only over <= rise_gap), the arc needing feet..feet+2 clear over the
    gap and 3 clear cells over the take-off, counted inside the room's 7-high volume (its y 7 is the shell ceiling).
    diag: also any jump within jumps + 1 cells in any direction (the generous bypass model). Out of the volume is
    shell: solid, except y -1 (the floor) supports. Returns True when a goal is reached."""
    W, H, D = a.shape
    solid, passable, unstandable = set(solid), set(passable), set(unstandable)

    def pas(p):
        x, y, z = p
        if not (0 <= x < W and 0 <= y < H and 0 <= z < D) or p in solid:
            return False
        return p in passable or name_of(a[p]) in PASS

    def sup(p):
        x, y, z = p
        if y == -1:
            return 0 <= x < W and 0 <= z < D
        if not (0 <= x < W and 0 <= y < H and 0 <= z < D) or pas(p):
            return False
        n = name_of(a[p])
        return n not in FLUIDS and not (no_magma and n == MAGMA)

    def stand(p):
        x, y, z = p
        return (x, y, z) not in unstandable and sup((x, y - 1, z)) and pas(p) and pas((x, y + 1, z))

    def clear(x, z, lo, hi):
        return all(pas((x, y, z)) for y in range(lo, hi + 1))

    seen = {s for s in starts if stand(s)}
    dq = deque(seen)
    goals = set(goals)
    while dq:
        x, y, z = dq.popleft()
        if (x, y, z) in goals:
            return True
        head3 = clear(x, z, y, y + 2)
        nxt = []
        for dx, dz in DIRS.values():
            for yt in range(y + 1, y - 4, -1):
                t = (x + dx, yt, z + dz)
                if not stand(t):
                    continue
                if yt > y and not (head3 and clear(t[0], t[2], yt, yt + 1)):
                    continue
                if yt <= y and not clear(t[0], t[2], yt, y + 1):
                    continue
                nxt.append(t)
                break
            if jumps and head3:
                for g in range(1, jumps + 1):
                    for yt in range(y + 1, y - 4, -1):
                        if yt > y and g > rise_gap:
                            continue
                        t = (x + (g + 1) * dx, yt, z + (g + 1) * dz)
                        if not stand(t):
                            continue
                        lo, hi = min(y, yt), max(y, yt) + 2
                        if all(clear(x + k * dx, z + k * dz, lo, hi) for k in range(1, g + 1)) and \
                                clear(t[0], t[2], yt, hi):
                            nxt.append(t)
        if diag and jumps and head3:
            R = jumps + 1
            for dx in range(-R, R + 1):
                for dz in range(-R, R + 1):
                    if dx * dz == 0 or dx * dx + dz * dz > (R + 0.5) ** 2:
                        continue
                    for yt in range(y + 1, y - 4, -1):
                        t = (x + dx, yt, z + dz)
                        if not stand(t):
                            continue
                        lo, hi = min(y, yt), max(y, yt) + 2
                        steps = 4 * max(abs(dx), abs(dz))
                        cols = {(math.floor(x + 0.5 + dx * k / steps), math.floor(z + 0.5 + dz * k / steps))
                                for k in range(1, steps)}
                        if all(clear(cx, cz, lo, hi) for cx, cz in cols):
                            nxt.append(t)
        for t in nxt:
            if t not in seen:
                seen.add(t)
                dq.append(t)
    return False


# ------------------------------------------------------------------ shared pieces
LOCK_X = (6, 8, 10, 12, 14, 16)            # lever lock: the six levers on the partition face
BANNER_X = (6, 9, 12, 15)                  # hidden lever: the four banner spots
COMBOS = list(itertools.combinations(range(6), 3))      # 20 = C(6, 3), lexicographic
DOOR = ((3, 1, 2), (3, 2, 2))              # the gate: an iron door on the alcove's sill, 2 cells in from the exit
TOUT = (4, 2, 2)                           # the output torch beside the door's upper half (lit = open)
LINE_Y = 2                                 # L runs at y 2 on the y 1 bricks: an inverter feeds it through the brick
#                                            above the torch, never from beside it (live /place, see live_fragile)


def _partition(g, line_to):
    """The gate wall across the room (z 2..5, full height): a 3-deep alcove at x 3 whose floor is a one-block sill (the
    room's own block, so the door does not stand on the shell), the iron door at its back, the output torch T_out on
    block X (4, 2, 3) beside the door's upper half, and the signal line L along z 3 at y 2 from x 5 (pointing into X)
    to `line_to`. L powered -> X powered -> T_out off -> the door shut. An inverter torch at (x, 1, 4) powers the brick
    (x, 2, 4) above it and so L's wire at (x, 2, 3): a wire lit straight from a torch beside it stays dark after a live
    /place (measured: verify e, 5 of 5 hidden levers; fix/live_place.py, 81 of 240 lever copies). Redstone stays at
    y 1..2, off every edge cell."""
    g.box((0, 20), (0, 6), (2, 5), WALL)
    for x in range(21):
        g[x, 6, 5] = TRIM                                      # string course on the room face
    for z in (3, 4, 5):
        g[3, 1, z] = A
        g[3, 2, z] = A
    g[3, 3, 5] = CHIS                                          # alcove lintel
    g[DOOR[0]] = door("lower")
    g[DOOR[1]] = door("upper")
    g[TOUT] = wtorch("north", True)
    for x in range(5, line_to + 1):
        g[x, LINE_Y, 3] = WIRE0
    g[10, 3, 2] = g[16, 3, 2] = SHROOM                        # light for the strip behind the gate


def _post(g, x, z):
    g[x, 0, z] = CHIS
    g[x, 1, z] = LANTERN


def _reward(g, tier, loot):
    """The reward chest in the strip behind the gate (rule 5: a LootTable from LOOT; air above it)."""
    g[1, 0, 0] = chest("south")
    g.bes[(1, 0, 0)] = {"id": "minecraft:chest", "LootTable": loot[tier]}
    return {"cell": [1, 0, 0], "tier": tier, "table": loot[tier]}


def _finish(g, typ, i, weight, meta, pal, frame):
    states, rep = settle(g.a)
    pal = pal if pal is not None else Palette()
    W, H, D = frame.size
    M = np.zeros((W, H, D), np.uint16)
    for x in range(W):
        for y in range(H):
            for z in range(D):
                n, pr = split(states[x, y, z])
                M[x, y, z] = pal.state(n, **pr)
    names = np.vectorize(name_of)(states)
    meta = dict(meta)
    meta.update({
        "arrival": [frame.arrival[0], 0, frame.arrival[1]], "exit": [frame.exit[0], 0, frame.exit[1]],
        "anchor": list(frame.anchor), "anchor_state": states[frame.anchor],
        "redstone": [[int(v) for v in c] for c in np.argwhere(np.isin(names, list(REDSTONE)))],
        "fluids": [[int(v) for v in c] for c in np.argwhere(np.isin(names, list(FLUIDS)))],
        "settled": {"door_open": {str(k): v for k, v in rep["door_open"].items()},
                    "triggered": sorted(map(list, rep["triggered"]))},
    })
    meta.setdefault("mob_slots", [])
    v = Variant(type=typ, index=i, name=f"{typ}_{i:02d}", slot="keep_puzzle", model=M, pal=pal, bes=dict(g.bes),
                weight=weight, meta=meta, states=states, raw=unsettle(states))
    return v


def _loot(loot):
    return loot if loot is not None else contract().LOOT


# ------------------------------------------------------------------ 1. lever lock (20)
def lever_lock(i, pal=None, frame=None, loot=None):
    """Combination i of C(6, 3): torch AND (an inverter behind each correct lever feeds L) with a wrong-lever inhibit
    (a wire behind each wrong lever climbs to L through a cavity above it); L unpowered only when the three correct
    levers are on and the three wrong ones off. The hint: gilded plaques above the correct levers, chiseled above the
    rest (the cavities are inside the wall, out of sight)."""
    frame = frame or keep_frame()
    correct = COMBOS[i]
    g = _G(frame.size)
    _partition(g, LOCK_X[-1])
    for k, x in enumerate(LOCK_X):
        g[x, 1, 6] = lever("south")
        g[x, 1, 4] = wtorch("north") if k in correct else WIRE0
        if k not in correct:
            g[x, LINE_Y, 4] = A                                # the wrong wire climbs to L (a brick would stop it)
        g[x, 3, 5] = GILD if k in correct else CHIS
    for x in range(5, 18, 2):
        g[x, 4, 5] = SHROOM
    for x, z in ((1, 7), (19, 7), (1, 14), (19, 14)):
        _post(g, x, z)
    g[15, 0, 12] = contract().PEDESTAL
    levers = [[x, 1, 6] for x in LOCK_X]
    sol = sorted(correct)
    neigh = [sorted(set(sol) - {k}) for k in sol] + [sorted(set(sol) | {k}) for k in range(6) if k not in sol]
    wrong = sorted(set(range(6)) - set(sol))                  # every wrong lever on, every correct one off
    meta = {"solution": {"levers": levers, "correct": sol, "one_lever_neighbours": neigh, "wrong_set": wrong},
            "gate": {"kind": "iron_door", "cells": [list(DOOR[0]), list(DOOR[1])], "indicator": list(TOUT)},
            "hint": {"gilded": [[LOCK_X[k], 3, 5] for k in sol]}, "mob_slots": [[15, 0, 12]], "loot": None}
    return _finish(g, "lever_lock", i, 240 // len(COMBOS), meta, pal, frame)


# ------------------------------------------------------------------ 2. hidden lever (12)
def hidden_lever(i, pal=None, frame=None, loot=None):
    """Spot i % 4 (which banner hides the real lever) x layout i // 4 (where the decoys are: the partition face,
    four columns, or wall pilasters). The real lever feeds the same gate as the lever lock through one inverter:
    on -> L unpowered -> the door opens. Decoys are wired to nothing. Its plaque is the only gilded one."""
    frame = frame or keep_frame()
    loot = _loot(loot)
    spot, layout = i % 4, i // 4
    real = BANNER_X[spot]
    g = _G(frame.size)
    _partition(g, real)
    g[real, 1, 4] = wtorch("north")
    g[real, 1, 6] = lever("south")
    for x in BANNER_X:
        g[x, 2, 6] = banner("south")
        g.bes[(x, 2, 6)] = {"id": "minecraft:banner"}
        g[x, 3, 5] = GILD if x == real else CHIS
    for x in (7, 10, 13, 16):
        g[x, 4, 5] = SHROOM
    decoys = []
    if layout == 0:                                            # on the partition face, between the banners
        for x in (8, 11, 14, 17):
            g[x, 1, 6] = lever("south")
            decoys.append([x, 1, 6])
    elif layout == 1:                                          # four free-standing columns
        for x, z in ((5, 9), (15, 9), (5, 13), (15, 13)):
            g.box((x, x), (0, 4), (z, z), WALL)
            g[x, 5, z] = LANTERN
            g[x, 1, z + 1] = lever("south")
            decoys.append([x, 1, z + 1])
    else:                                                      # wall pilasters
        for x, z, f, lx in ((1, 8, "east", 2), (1, 12, "east", 2), (19, 8, "west", 18), (19, 12, "west", 18)):
            g.box((x, x), (0, 5), (z, z), WALL)
            g[x, 4, z] = SHROOM
            g[lx, 1, z] = lever(f)
            decoys.append([lx, 1, z])
    if layout != 1:
        for x, z in ((1, 14), (19, 14)):
            _post(g, x, z)
    g[12, 0, 15] = contract().PEDESTAL
    meta = {"solution": {"real": [real, 1, 6], "decoys": decoys, "spot": spot, "layout": layout},
            "gate": {"kind": "iron_door", "cells": [list(DOOR[0]), list(DOOR[1])], "indicator": list(TOUT)},
            "hint": {"banners": [[x, 2, 6] for x in BANNER_X], "gilded": [[real, 3, 5]]},
            "mob_slots": [[12, 0, 15]], "loot": _reward(g, "armory", loot)}
    return _finish(g, "hidden_lever", i, 240 // 12, meta, pal, frame)


# ------------------------------------------------------------------ 3. lava parkour (16)
FIELD_X, FIELD_Z = (1, 19), (4, 12)        # lava at y 1 over a basin at y 0
KERB_Z, PLAT_Z = 13, 3                      # arrival kerb and exit platform rows (stand at y 2)
PK_STAND = (2, 3)                          # route standing heights: 4+ air cells above for a jump (7-high room)


def _pk_route(rng):
    """A pillar route from the kerb (z 13) to the exit platform (z 3): straight jumps over gaps of 1..3 lava cells,
    up 1 only over gaps <= 2, standing at y 2 or 3; no route pillar 4-adjacent to another, the kerb or the platform."""
    x, z, h = rng.randint(4, 16), KERB_Z, 2
    start = (x, z, h)
    pillars = []
    for _ in range(14):
        if pillars and 1 <= z - PLAT_Z - 1 <= 3 and rng.random() < 0.75:
            return start, pillars, (x, PLAT_Z, 2)
        opts = []
        for g in (1, 2, 3):
            moves = [(0, -(g + 1))] + ([(g + 1, 0), (-(g + 1), 0)] if pillars else [])
            for dx, dz in moves:
                nx, nz = x + dx, z + dz
                if not (2 <= nx <= 18 and 5 <= nz <= 11):
                    continue
                if any(abs(nx - px) + abs(nz - pz) <= 1 for px, pz, _ in pillars):
                    continue
                for nh in PK_STAND:
                    if nh - h > 1 or (nh > h and g > 2):
                        continue
                    w = (3 if dz else 1) * (3 if g == 2 else 2 if g == 1 else 1)
                    opts.append((w, (nx, nz, nh)))
        if not opts:
            return None
        tot = sum(w for w, _ in opts)
        r = rng.random() * tot
        for w, p in opts:
            r -= w
            if r <= 0:
                break
        pillars.append(p)
        x, z, h = p
    return None


def _pk_routes():
    """The first 16 distinct routes of the seeded sequence (variety is a property of the family, )."""
    out, seen, s = [], set(), 0
    while len(out) < 16:
        rng = random.Random(f"packsmith/puzzles/lava_parkour/{s}")
        s += 1
        r = _pk_route(rng)
        if r is None or len(r[1]) < 3:
            continue
        key = tuple(r[1])
        if key in seen:
            continue
        seen.add(key)
        out.append((s - 1, r))
    return out


_PK = None


def lava_parkour(i, pal=None, frame=None, loot=None):
    """Route i: basalt pillars with gilded caps over a contained lava floor (lava at y 1 over the room's own basin,
    walls at x 0 and 20 full height, the kerb and the platform hold its ends: T8). Decoys: taller pillars and
    magma-capped stumps out of the route's reach pattern, never gilded (magma never on the required route: T18). The gold
    is the mark: it starts on the kerb at the route's first step and ends on a pad at its landing, and the exit door
    behind the platform stands in a portal seen across the lava, reached down a notch."""
    global _PK
    frame = frame or keep_frame()
    loot = _loot(loot)
    if _PK is None:
        _PK = _pk_routes()
    seed, (start, route, land) = _PK[i]
    rng = random.Random(f"packsmith/puzzles/lava_parkour/decor/{seed}")
    g = _G(frame.size)
    g.box((0, 0), (0, 6), (2, KERB_Z), WALL)
    g.box((20, 20), (0, 6), (2, KERB_Z), WALL)
    g.box((1, 19), (0, 1), (2, PLAT_Z), WALL)                  # exit platform (z 2..3)
    g.box((1, 19), (0, 1), (KERB_Z, KERB_Z), WALL)             # arrival kerb
    for x in range(5, 16):
        g[x, 0, KERB_Z + 1] = stairs("north")
    g.box(FIELD_X, (0, 0), FIELD_Z, WALL)
    g.box(FIELD_X, (1, 1), FIELD_Z, LAVA)
    pillars = []
    for k, (x, z, h) in enumerate(route):
        top = h - 1                                            # the cap's y; stand on it at y h
        for y in range(1, top):
            g[x, y, z] = PBAS
        g[x, top, z] = GILD
        pillars.append((x, z))
    decoys = []
    near = {(px + dx, pz + dz) for px, pz in pillars for dx in (-1, 0, 1) for dz in (-1, 0, 1)}
    want = rng.randint(4, 6)
    for _ in range(60):
        if len(decoys) >= want:
            break
        x, z = rng.randint(2, 18), rng.randint(6, 10)
        if (x, z) in near or any(abs(x - a) + abs(z - b) <= 1 for a, b, _ in decoys):
            continue
        top = rng.choice((1, 1, 2, 3))
        for y in range(1, top):
            g[x, y, z] = PBAS
        cap = MAGMA if rng.random() < 0.5 else SBAS
        g[x, top, z] = cap
        decoys.append((x, z, top))
        near |= {(x + dx, z + dz) for dx in (-1, 0, 1) for dz in (-1, 0, 1)}
    for x, z in ((1, KERB_Z), (19, KERB_Z), (1, PLAT_Z - 1), (19, PLAT_Z - 1)):
        g[x, 2, z] = LANTERN
    g[start[0], 1, KERB_Z] = GILD                              # the mark starts here
    for dx in (-1, 0, 1):                                      # the landing's pad
        g[land[0] + dx, 1, PLAT_Z] = GILD if dx == 0 else CHIS
    ex = frame.exit[0]
    for dx in (-1, 0, 1):                                      # the notch down to the door, and the portal round it
        g[ex + dx, 1, PLAT_Z - 1] = A
        g[ex + dx, 0, PLAT_Z - 1] = stairs("south")
    for y in range(0, 4):
        g[ex - 1, y, 0] = CHIS
        g[ex + 1, y, 0] = CHIS
    g[ex, 3, 0] = GILD
    for dx in (-1, 1):
        g[ex + dx, 4, 0] = LANTERN
    g[ex, 4, 0] = SHROOM
    g[18, 0, 15] = contract().PEDESTAL
    meta = {"solution": {"start": [start[0], start[2], start[1]], "route": [[x, h, z] for x, z, h in route],
                         "landing": [land[0], land[2], land[1]], "seed": seed},
            "pillars": [[x, z] for x, z in pillars] + [[x, z] for x, z, _ in decoys],
            "decoys": [[x, top, z] for x, z, top in decoys],
            "gate": {"kind": "route", "jump": {"gap": 3, "rise": 1, "rise_gap_built": 2, "headroom": 7}},
            "mob_slots": [[18, 0, 15]], "loot": _reward(g, "treasury", loot)}
    return _finish(g, "lava_parkour", i, 240 // 16, meta, pal, frame)


# ------------------------------------------------------------------ 4. plate path (12)
PP_X, PP_Z = (6, 14), (5, 10)              # the plate field: 9 columns x 6 rows; plates at y 3 on bases at y 2
TOWER_Z = {"west": 7, "east": 8}


def _pp_route(rng):
    """A random monotone safe path from the south row (z 10) to the north row (z 5): north steps and a run of 0..2
    cells per row in one direction, never in the edge columns (so the wrong cells left and right of it each touch
    their side's wall bank, and no safe plate is next to a dispenser)."""
    c, d = rng.randint(7, 13), rng.choice((1, -1))
    cells = []
    for z in range(PP_Z[1], PP_Z[0] - 1, -1):
        cells.append((c, z))
        for _ in range(rng.choice((0, 0, 1, 1, 2))):
            if not 7 <= c + d <= 13:
                break
            c += d
            cells.append((c, z))
    return cells


def _pp_routes():
    # the route crosses the room's connector cell (anchor x, z), so a block, never a wire, stands on the jigsaw: a
    # jigsaw is a block-entity cell, placed after every other block, and under /place the wire above it popped while
    # its support was still the shell's air (a read-back in game: plate_path_03, _04, _11, same cell)
    ax, _, az = keep_frame().anchor
    out, seen, s = [], set(), 0
    while len(out) < 12:
        r = _pp_route(random.Random(f"packsmith/puzzles/plate_path/{s}"))
        s += 1
        if tuple(r) in seen or (ax, az) not in r:
            continue
        seen.add(tuple(r))
        out.append((s - 1, r))
    return out


_PP = None


def _tower(g, side):
    """A wall bank: a spur from the field's wire network into X0, two inverters (T1 on X0, T2 on X1 above T1), X2
    over T2 under the bus, the bus along the bank's back (y 4), and the six dispensers (y 3, feet height) it powers.
    Network on -> T1 off -> T2 on -> X2 -> bus -> every dispenser of the bank fires along its row."""
    s = 1 if side == "west" else -1
    edge = PP_X[0] if side == "west" else PP_X[1]
    z0 = TOWER_Z[side]
    x1, x2, x3 = edge - s, edge - 2 * s, edge - 3 * s          # bank face, X0/T2/X2/bus column, T1/X1 column
    g[x1, 1, z0] = WIRE0                                      # spur
    g[x3, 1, z0] = wtorch("west" if side == "west" else "east")     # T1 on X0 (x2, 1, z0)
    g[x2, 2, z0] = wtorch("east" if side == "west" else "west")     # T2 on X1 (x3, 2, z0)
    disp = []
    for z in range(PP_Z[0], PP_Z[1] + 1):
        g[x2, 4, z] = WIRE0                                    # bus on (x2, 3, z)
        g[x1, 3, z] = dispenser("east" if side == "west" else "west")
        g.bes[(x1, 3, z)] = {"id": "minecraft:dispenser",
                             "Items": [{"Slot": Byte(0), "id": "minecraft:fire_charge", "count": FIRE_CHARGES}]}
        disp.append([x1, 3, z])
    for z in (6, 9):
        g[x1, 5, z] = SHROOM
    return disp


def plate_path(i, pal=None, frame=None, loot=None):
    """Path i. y 0 the room's floor, y 1 the network (a wire under every wrong cell, a block under every safe one),
    y 2 the bases (polished bricks; the safe path cracked: the hint), y 3 the plates, walking at y 3 (head room 4).
    A wrong plate powers its base, the wire under it, its side's network and bank. A safe plate's base touches no
    wire and no dispenser, so a walk along the path fires nothing. No mob slot (T15)."""
    global _PP
    frame = frame or keep_frame()
    loot = _loot(loot)
    if _PP is None:
        _PP = _pp_routes()
    seed, path = _PP[i]
    safe = set(path)
    g = _G(frame.size)
    g.box((0, 5), (0, 6), (4, 11), WALL)                       # west band
    g.box((15, 20), (0, 6), (4, 11), WALL)                     # east band
    g.box(PP_X, (0, 0), PP_Z, WALL)
    for x in range(PP_X[0], PP_X[1] + 1):
        for z in range(PP_Z[0], PP_Z[1] + 1):
            g[x, 1, z] = WALL if (x, z) in safe else WIRE0
            g[x, 2, z] = CRACK if (x, z) in safe else WALL
            g[x, 3, z] = PLATE0
    g.box(PP_X, (0, 2), (4, 4), WALL)                          # exit landing, then down to the strip
    g.box(PP_X, (0, 1), (3, 3), WALL)
    g.box(PP_X, (0, 0), (2, 2), WALL)
    g.box(PP_X, (0, 1), (11, 11), WALL)                        # arrival stairs up to the field
    g.box(PP_X, (0, 0), (12, 12), WALL)
    for x in range(PP_X[0], PP_X[1] + 1):
        g[x, 2, 11] = stairs("north")
        g[x, 1, 12] = stairs("north")
        g[x, 0, 13] = stairs("north")
    banks = {s: _tower(g, s) for s in ("west", "east")}
    for x, z in ((2, 14), (18, 14), (1, 3), (19, 3)):
        _post(g, x, z)
    wrong = sorted((x, z) for x in range(PP_X[0], PP_X[1] + 1) for z in range(PP_Z[0], PP_Z[1] + 1)
                   if (x, z) not in safe)
    left = {(x, z) for x, z in wrong if x < min(px for px, pz in path if pz == z)}
    meta = {"solution": {"safe": [[x, 3, z] for x, z in path], "seed": seed},
            "plates": {"wrong_west": sorted([x, 3, z] for x, z in left),
                       "wrong_east": sorted([x, 3, z] for x, z in wrong if (x, z) not in left)},
            "dispensers": banks, "gate": {"kind": "route"},
            "hint": {"worn": [[x, 2, z] for x, z in path]}, "mob_slots": [], "loot": _reward(g, "armory", loot)}
    return _finish(g, "plate_path", i, 240 // 12, meta, pal, frame)


# ------------------------------------------------------------------ the family
TYPES = {"lever_lock": (lever_lock, 20), "hidden_lever": (hidden_lever, 12), "lava_parkour": (lava_parkour, 16),
         "plate_path": (plate_path, 12)}


def variants(pal=None, frame=None, loot=None):
    """Every variant of every type (60), in pool order. Pass one Palette to share it across the templates."""
    return [b(i, pal=pal, frame=frame, loot=loot) for b, n in TYPES.values() for i in range(n)]


def evaluate(v, inputs):
    """The offline circuit for the given inputs ({lever or plate cell: on}): {"door_open": bool or None,
    "triggered": set of dispenser cells}."""
    _, rep = settle(v.states, {tuple(k): on for k, on in inputs.items()})
    doors = list(rep["door_open"].values())
    return {"door_open": doors[0] if doors else None, "triggered": rep["triggered"]}


def check(v, frame=None):
    """Everything this module promises about a variant, as a list of problems ([] = clean)."""
    frame = frame or keep_frame()
    C = contract()
    out = []
    a = v.states
    W, H, D = frame.size
    if v.model.shape != (W, H, D):
        out.append(f"size {v.model.shape} != slot {frame.size} (rule 1)")
        return out
    if (v.model == OMIT).any():
        out.append("OMIT cells: the room must write its whole volume")
    if any(v.pal.string(int(v.model[c])) != a[c] for c in np.ndindex(a.shape)):
        out.append("model and states disagree")
    names = np.vectorize(name_of)(a)
    for o in frame.openings:
        for (x, z) in (o, frame.inside(o)):
            for y in (0, 1):
                if a[x, y, z] != A:
                    out.append(f"opening cell {(x, y, z)} is {a[x, y, z]}, not air (rule 2)")
    margin = {c for o in frame.openings for c in (o, frame.inside(o))}
    for c in np.argwhere(np.isin(names, list(FLUIDS))):
        x, y, z = (int(t) for t in c)
        if y == 0 or not (0 < x < W - 1 and 0 < z < D - 1):
            out.append(f"fluid {(x, y, z)} touches the shell: held by the room's own cells only (rule 4)")
            continue
        if name_of(a[x, y - 1, z]) not in CONDUCTORS:
            out.append(f"fluid {(x, y, z)} has {a[x, y - 1, z]} below (T8)")
        for dx, dz in DIRS.values():
            n = name_of(a[x + dx, y, z + dz])
            if n not in FLUIDS and n not in CONDUCTORS:
                out.append(f"fluid {(x, y, z)} is open to {a[x + dx, y, z + dz]} at {(x + dx, y, z + dz)} (T8)")
        if y <= 2 and any(max(abs(x - mx), abs(z - mz)) <= 1 for mx, mz in margin):
            out.append(f"fluid {(x, y, z)} is next to a doorway's margin (T8)")
    loots = set(C.LOOT.values()) | {C.KEY_LOOT}
    for c, nbt in v.bes.items():
        n = names[c]
        if n == CHEST_N:
            if nbt.get("LootTable") not in loots:
                out.append(f"chest {c} LootTable {nbt.get('LootTable')} is not one of contract LOOT (rule 5)")
            if a[c[0], c[1] + 1, c[2]] != A:
                out.append(f"chest {c} has no air above it")
        if nbt.get("id", "").split(":")[-1] not in n.split(":")[-1]:
            out.append(f"block entity {nbt.get('id')} at {c} sits on {n}")
    anc = a[frame.anchor]
    if anc != A and (name_of(anc) not in CONDUCTORS or "[" in anc or tuple(frame.anchor) in v.bes):
        out.append(f"anchor {frame.anchor} is {anc}: the room's jigsaw needs air or a plain block there")
    for c in np.argwhere(np.isin(names, list(REDSTONE))):
        x, y, z = (int(t) for t in c)
        if x in (0, W - 1) or z in (0, D - 1) or y in (0, H - 1):
            out.append(f"redstone {a[x, y, z]} at {(x, y, z)} is on an edge cell that touches the shell")
    bad = sorted(set(names.ravel()) & FORBIDDEN)
    if bad:
        out.append(f"T11 forbidden blocks {bad}")
    again, _ = settle(a)
    diff = [tuple(int(t) for t in c) for c in np.argwhere(again != a)]
    if diff:
        out.append(f"not settled: {len(diff)} cells change, e.g. {diff[0]} {a[diff[0]]} -> {again[diff[0]]}")
    dark = live_fragile(a)
    if dark:
        out.append(f"live /place leaves {len(dark)} resting wires dark (power only from a source beside them, not "
                   f"through a brick over a torch), e.g. {dark[0][0]} power {dark[0][1]} -> {dark[0][2]}")
    for m in v.meta.get("mob_slots", []):
        x, y, z = m
        if a[x, y, z] != C.PEDESTAL or a[x, 1, z] != A or a[x, 2, z] != A:
            out.append(f"mob slot {m}: pedestal and two air cells above expected")
    if v.type == "plate_path" and v.meta.get("mob_slots"):
        out.append("plate path carries a mob slot (T15)")
    mob_solid = [(x, y, z) for x, _, z in v.meta.get("mob_slots", []) for y in (1, 2)]
    out += _type_checks(v, mob_solid)
    return out


def _type_checks(v, mob_solid):
    out = []
    a, m = v.states, v.meta
    arr, ext = [tuple(m["arrival"])], [tuple(m["exit"])]
    if v.type in ("lever_lock", "hidden_lever"):
        door_cells = [tuple(c) for c in m["gate"]["cells"]]
        if _walk(a, arr, ext, solid=door_cells + mob_solid):
            out.append("the exit is reachable with the door shut (T18)")
        if not _walk(a, arr, ext, passable=door_cells, solid=mob_solid):
            out.append("the exit is not reachable through the open door")
        if v.type == "lever_lock":
            levers = [tuple(c) for c in m["solution"]["levers"]]
            for bits in itertools.product((False, True), repeat=6):
                got = evaluate(v, dict(zip(levers, bits)))["door_open"]
                want = {k for k in range(6) if bits[k]} == set(m["solution"]["correct"])
                if got != want:
                    out.append(f"levers {[int(b) for b in bits]}: door open {got}, want {want}")
        else:
            real = tuple(m["solution"]["real"])
            decoys = [tuple(c) for c in m["solution"]["decoys"]]
            for bits in itertools.product((False, True), repeat=1 + len(decoys)):
                got = evaluate(v, dict(zip([real] + decoys, bits)))["door_open"]
                if got != bits[0]:
                    out.append(f"real {bits[0]} decoys {bits[1:]}: door open {got}")
    elif v.type == "lava_parkour":
        if not _walk(a, arr, ext, jumps=3, rise_gap=3, no_magma=True, solid=mob_solid):
            out.append("no strict route (gap <= 3, rise <= 1, head room, no magma) reaches the exit")
        route = [tuple(c) for c in m["solution"]["route"]]
        for x, h, z in route:
            if name_of(a[x, h - 1, z]) == MAGMA:
                out.append(f"magma on the required route at {(x, h - 1, z)} (T18)")
        bare = a.copy()
        for x, z in m["pillars"]:
            for y in range(1, 7):
                bare[x, y, z] = LAVA if y == 1 else A
        if _walk(bare, arr, ext, jumps=4, rise_gap=4, diag=True):
            out.append("with the pillars gone the exit is still reachable (generous model): the route is not the gate")
    elif v.type == "plate_path":
        plates = [(x, 3, z) for x in range(PP_X[0], PP_X[1] + 1) for z in range(PP_Z[0], PP_Z[1] + 1)]
        safe = {tuple(c) for c in m["solution"]["safe"]}
        if _walk(a, arr, ext, unstandable=plates, jumps=3, rise_gap=3, diag=True):
            out.append("the exit is reachable without stepping on the field (generous model)")
        if not _walk(a, arr, ext, unstandable=[p for p in plates if p not in safe]):
            out.append("the safe path does not walk from the arrival to the exit")
        west = {tuple(c) for c in m["dispensers"]["west"]}
        east = {tuple(c) for c in m["dispensers"]["east"]}
        ww = {tuple(c) for c in m["plates"]["wrong_west"]}
        for p in plates:
            got = evaluate(v, {p: True})["triggered"]
            want = set() if p in safe else (west if p in ww else east)
            if got != want:
                out.append(f"plate {p}: fired {sorted(got)}, want {sorted(want)}")
        got = evaluate(v, {p: True for p in safe})["triggered"]
        if got:
            out.append(f"the whole safe path pressed fires {sorted(got)}")
        xs = [c[0] for c in safe]
        if min(xs) <= PP_X[0] or max(xs) >= PP_X[1]:
            out.append("the safe path touches an edge column (it would sit next to a dispenser)")
    return out
