"""Shape primitives for procedural structures: a voxel Model and the castle vocabulary as functions over it.

The ice castle's proven primitives (ice_castle/an earlier castle generator) are
PORTED here off that file's globals (M, P, W, D, H, X, Z) onto a Model.

Rules every primitive keeps
- Blocks come in as arguments - a state string "ns:block[k=v,...]", a palette index, a Mix, or an index array -
  and parameters named *_stair / *_slab take a block id that vox turns into the base state it needs. Palettes live
  in the castle grammar.
- Stairs, walls, fences, bars and panes are written in a BASE state (stairs straight, sides none/false). Their
  connection states are computed later by connect.py (T6); vox never computes them.
- A write outside the model, or outside Model.bounds while it is set, raises OutOfBounds: nothing is dropped.
- weather() outputs only full solid blocks, never air (T5's rule, applied at generation time).

    m = Model((40, 60, 40))
    outer, inner = cylinder(m, 20, 20, 13, 0, 30, "minecraft:polished_blackstone_bricks", wall=2)
    cone(m, 20, 20, 30, 6.5, "minecraft:red_nether_bricks", eave=1, underlay_slab="minecraft:nether_brick_slab")
"""
from __future__ import annotations

import math
import random
import sys
from contextlib import contextmanager
from pathlib import Path

import numpy as np

_VENDOR = Path(__file__).resolve().parent.parent / "vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))
from structure_writer import AIR, OMIT, Palette  # noqa: E402

DIRV = {"east": (1, 0), "west": (-1, 0), "south": (0, 1), "north": (0, -1)}     # the earlier generator's DIRV (its order)
OPP = {"north": "south", "south": "north", "east": "west", "west": "east"}
NAME_OF = {v: k for k, v in DIRV.items()}
SQ3 = math.sqrt(3)


class OutOfBounds(ValueError):
    """A primitive tried to write outside the model, or outside Model.bounds."""


# ---------------------------------------------------------------- base states (connect.py computes the connections)
def stair(name, facing, half="bottom"):
    return f"{name}[facing={facing},half={half},shape=straight,waterlogged=false]"


def slab(name, type="bottom"):
    return f"{name}[type={type},waterlogged=false]"


def wall_state(name):
    return f"{name}[east=none,north=none,south=none,up=true,waterlogged=false,west=none]"


def fence(name):
    return f"{name}[east=false,north=false,south=false,waterlogged=false,west=false]"


def bars(name="minecraft:iron_bars"):
    return f"{name}[east=false,north=false,south=false,waterlogged=false,west=false]"


def split_state(state):
    """'ns:block[a=b,c=d]' -> ('ns:block', {a: b, c: d})."""
    if "[" not in state:
        return state, {}
    name, rest = state.split("[", 1)
    return name, dict(kv.split("=", 1) for kv in rest.rstrip("]").split(",") if kv)


# ---------------------------------------------------------------- the position hash and per-block variance
def noise(x, y, z, salt=0):
    """from an earlier castle generator: noise (salt 0 is the source exactly). A stable hash of a cell in [0, 1]."""
    h = ((x * 73856093) ^ (y * 19349663) ^ (z * 83492791) ^ (0x5bd1e995 ^ salt)) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 0x5bd1e995) & 0xFFFFFFFF
    return ((h ^ (h >> 15)) & 0xFFFF) / 65535.0


def noise_v(xs, ys, zs, salt=0):
    """noise() over arrays of non-negative cells (uint64 arithmetic gives the same bits as Python's ints there)."""
    x, y, z = (np.asarray(a).astype(np.uint64) for a in (xs, ys, zs))
    m32 = np.uint64(0xFFFFFFFF)
    h = ((x * np.uint64(73856093)) ^ (y * np.uint64(19349663)) ^ (z * np.uint64(83492791)) ^
         np.uint64(0x5bd1e995 ^ salt)) & m32
    h = ((h ^ (h >> np.uint64(13))) * np.uint64(0x5bd1e995)) & m32
    return ((h ^ (h >> np.uint64(15))) & np.uint64(0xFFFF)).astype(np.float64) / 65535.0


class Mix:
    """Per-block variance by the position hash - the earlier generator's stone's method (r < .6 -> a, < .8 -> b ...)
    with the states as arguments: [(state, weight), ...]. The same cell always draws the same block; salt varies the
    draw between uses."""

    def __init__(self, pairs, salt=0):
        if not pairs:
            raise ValueError("a Mix needs at least one state")
        tot = float(sum(w for _, w in pairs))
        self.states = [s for s, _ in pairs]
        self.cum = np.cumsum([w / tot for _, w in pairs])
        self.salt = salt

    def pick(self, xs, ys, zs):
        """The index into self.states for each cell."""
        r = noise_v(xs, ys, zs, self.salt)
        return np.minimum(np.searchsorted(self.cum, r, side="right"), len(self.states) - 1)


# ---------------------------------------------------------------- the model
class Model:
    """A voxel model B[x, y, z] of structure_writer.Palette indices (OMIT 0 = left alone, AIR 1), with the block
    entities (be {(x, y, z): nbt}) and entities ([(pos, blockPos, nbt)] in model coordinates) pack_template takes.
    notes collects what later passes read: windows and doors (weathering stains, the cavity check), corbel stairs,
    spirals and their failures, murder holes."""

    def __init__(self, size, pal=None):
        W, H, D = (int(v) for v in size)
        self.pal = pal if pal is not None else Palette()
        self.B = np.zeros((W, H, D), np.uint16)
        self.be = {}
        self.entities = []
        self.bounds = None                      # (x0, y0, z0, x1, y1, z1), half open
        self.notes = {"windows": [], "doors": [], "decor_stairs": [], "spirals": [], "spiral_fail": [], "holes": []}
        self.X, self.Z = np.meshgrid(np.arange(W), np.arange(D), indexing="ij")
        self._cache = {}

    W = property(lambda self: self.B.shape[0])
    H = property(lambda self: self.B.shape[1])
    D = property(lambda self: self.B.shape[2])

    def idx(self, state):
        """The palette index of a state string (an int passes through)."""
        if isinstance(state, (int, np.integer)):
            return int(state)
        if state not in self._cache:
            name, props = split_state(state)
            self._cache[state] = self.pal.state(name, **props)
        return self._cache[state]

    def name(self, i):
        return self.pal.name(int(i))

    def string(self, i):
        return self.pal.string(int(i))

    def inside(self, x, z):
        return 0 <= x < self.W and 0 <= z < self.D

    def get(self, x, y, z):
        """The cell's index; OMIT outside the model (the world beyond it is not ours)."""
        if 0 <= x < self.W and 0 <= y < self.H and 0 <= z < self.D:
            return int(self.B[x, y, z])
        return OMIT

    @contextmanager
    def limit(self, x0, y0, z0, x1, y1, z1):
        """While open, any write outside the box raises OutOfBounds (a slot's volume, a primitive's envelope)."""
        old, self.bounds = self.bounds, (x0, y0, z0, x1, y1, z1)
        try:
            yield self
        finally:
            self.bounds = old

    def ids(self, mat, xs, ys, zs):
        if isinstance(mat, Mix):
            return np.array([self.idx(s) for s in mat.states], np.uint16)[mat.pick(xs, ys, zs)]
        if isinstance(mat, np.ndarray):
            return mat.astype(np.uint16)
        return np.full(len(xs), self.idx(mat), np.uint16)

    def write(self, xs, ys, zs, mat, where=None):
        """The one writer every primitive goes through. where: None (always), "empty" (OMIT or AIR), "solid" (> AIR),
        "omit", or a function of the current indices. A cell outside the model counts as OMIT when `where` is read;
        writing it raises. Returns the number of cells written."""
        xs, ys, zs = np.broadcast_arrays(*(np.atleast_1d(np.asarray(a, np.int64)) for a in (xs, ys, zs)))
        xs, ys, zs = xs.ravel(), ys.ravel(), zs.ravel()
        if isinstance(mat, np.ndarray) and len(mat) != len(xs):
            raise ValueError(f"{len(mat)} values for {len(xs)} cells")
        if not len(xs):
            return 0
        inm = (xs >= 0) & (xs < self.W) & (ys >= 0) & (ys < self.H) & (zs >= 0) & (zs < self.D)
        cur = np.full(len(xs), OMIT, np.int64)
        cur[inm] = self.B[xs[inm], ys[inm], zs[inm]]
        if where is None:
            keep = np.ones(len(xs), bool)
        elif where == "empty":
            keep = cur <= AIR
        elif where == "solid":
            keep = cur > AIR
        elif where == "omit":
            keep = cur == OMIT
        elif callable(where):
            keep = np.asarray(where(cur), bool)
        else:
            raise ValueError(f"where={where!r}")
        if not keep.all():
            xs, ys, zs, inm = xs[keep], ys[keep], zs[keep], inm[keep]
            if isinstance(mat, np.ndarray):
                mat = mat[keep]
        if not inm.all():
            bad = np.argwhere(~inm)[0][0]
            raise OutOfBounds(f"write at {(int(xs[bad]), int(ys[bad]), int(zs[bad]))} is outside the model "
                              f"{self.B.shape}")
        if self.bounds is not None:
            x0, y0, z0, x1, y1, z1 = self.bounds
            out = ~((xs >= x0) & (xs < x1) & (ys >= y0) & (ys < y1) & (zs >= z0) & (zs < z1))
            if out.any():
                bad = np.argwhere(out)[0][0]
                raise OutOfBounds(f"write at {(int(xs[bad]), int(ys[bad]), int(zs[bad]))} is outside the bounds "
                                  f"{self.bounds}")
        if len(xs):
            self.B[xs, ys, zs] = self.ids(mat, xs, ys, zs)
        return int(len(xs))

    def put(self, x, y, z, mat, where=None):
        return self.write(x, y, z, mat, where)

    def layer(self, y, mask2d, mat, where=None):
        """mat on every cell of a (W, D) mask at row y."""
        xs, zs = np.nonzero(mask2d)
        return self.write(xs, np.full(len(xs), y), zs, mat, where)

    def column(self, mask2d, y0, y1, mat, where=None):
        """mat on the mask's cells for rows y0..y1-1 (the earlier generator's fill_wall with the block as a mat)."""
        return sum(self.layer(y, mask2d, mat, where) for y in range(y0, y1))

    def box(self, x0, y0, z0, x1, y1, z1, mat, where=None):
        xs, ys, zs = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1), np.arange(z0, z1), indexing="ij")
        return self.write(xs, ys, zs, mat, where)


fill_wall = Model.column          # from an earlier castle generator: fill_wall (m, mask2d, y0, y1, mat)


# ---------------------------------------------------------------- 2-D masks (W, D) over a model's columns
def rect(m, x0, x1, z0, z1):
    """from an earlier castle generator: rect."""
    return (m.X >= x0) & (m.X < x1) & (m.Z >= z0) & (m.Z < z1)


def octagon(m, cx, cz, r):
    """from an earlier castle generator: octagon."""
    ax, az = np.abs(m.X - cx), np.abs(m.Z - cz)
    return np.maximum(np.maximum(ax, az), (ax + az) / 1.41421) <= r


def erode(mask, r=1):
    """from an earlier castle generator: erode (4-neighbour; a cell on the array's edge keeps its outer side)."""
    inner = mask.copy()
    for _ in range(r):
        sh = inner.copy()
        sh[1:, :] &= inner[:-1, :]
        sh[:-1, :] &= inner[1:, :]
        sh[:, 1:] &= inner[:, :-1]
        sh[:, :-1] &= inner[:, 1:]
        inner = sh
    return inner


def ring(mask, r=1):
    """from an earlier castle generator: ring."""
    return mask & ~erode(mask, r)


def dilate(mask, r):
    """from an earlier castle generator: dilate (4-neighbour)."""
    out = mask.copy()
    for _ in range(r):
        sh = out.copy()
        sh[1:, :] |= out[:-1, :]
        sh[:-1, :] |= out[1:, :]
        sh[:, 1:] |= out[:, :-1]
        sh[:, :-1] |= out[:, 1:]
        out = sh
    return out


def dilate8(mask, r):
    """from an earlier castle generator: dilate8 (Chebyshev; W, D from the mask)."""
    W, D = mask.shape
    out = mask.copy()
    for _ in range(r):
        sh = out.copy()
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                if dx or dz:
                    sh[max(dx, 0):W + min(dx, 0), max(dz, 0):D + min(dz, 0)] |= \
                        out[max(-dx, 0):W + min(-dx, 0), max(-dz, 0):D + min(-dz, 0)]
        out = sh
    return out


def disk_box(m, x0, z0, w, d=None):
    """The disk inscribed in the w x d box at (x0, z0): (lx + 0.5 - w/2)^2 + (lz + 0.5 - d/2)^2 <= (w/2)^2 - the same
    rule, in the same arithmetic, as contract.Slot.disk, so a round room and its shell agree cell for cell."""
    d = w if d is None else d
    lx, lz = m.X - x0, m.Z - z0
    r = w / 2
    return (lx >= 0) & (lx < w) & (lz >= 0) & (lz < d) & ((lx + 0.5 - w / 2) ** 2 + (lz + 0.5 - d / 2) ** 2 <= r * r)


def disk(m, cx, cz, diam):
    """A pixel disk `diam` wide on column (cx, cz): centred on that cell when diam is odd, on its north-west corner
    when even (the box starts at cx - diam // 2). disk(13) minus disk(9) is a 2-thick tower wall."""
    return disk_box(m, cx - diam // 2, cz - diam // 2, diam)


def _d2(m, cx, cz, odd=True):
    """Squared distance of every column from the axis that disk(cx, cz, an odd / even diam) is centred on."""
    fx, fz = (cx, cz) if odd else (cx - 0.5, cz - 0.5)
    return (m.X - fx) ** 2 + (m.Z - fz) ** 2


def outward(mask2d, x, z):
    """from an earlier castle generator: outward. The cardinal direction from a wall cell to the outside of its mass."""
    W, D = mask2d.shape
    for d, (dx, dz) in DIRV.items():
        nx, nz = x + dx, z + dz
        if not (0 <= nx < W and 0 <= nz < D) or not mask2d[nx, nz]:
            return d
    return None


def _tan(face):
    """The unit step along a wall whose outside is `face`, and the names of its two ends (-, +)."""
    return ((0, 1), ("north", "south")) if face in ("east", "west") else ((1, 0), ("west", "east"))


# ---------------------------------------------------------------- shells and round roofs
def cylinder(m, cx, cz, diam, y0, y1, mat, wall=None, inside=AIR, where=None):
    """A round tower shell rows y0..y1-1: disk(diam) minus disk(diam - 2 wall) of mat, the inner disk `inside`
    (AIR: the shell writes its cavities as air, contract T13; None: left alone). wall=None: solid. Returns
    (outer, inner) masks."""
    outer = disk(m, cx, cz, diam)
    inner = disk(m, cx, cz, diam - 2 * wall) if wall else np.zeros_like(outer)
    m.column(outer & ~inner, y0, y1, mat, where)
    if wall and inside is not None:
        m.column(inner, y0, y1, inside, where)
    return outer, inner


def revolve(m, cx, cz, y0, radii, mat, thick=1.0, inside=AIR, odd=True, solid=False, where=None):
    """A solid of revolution about the axis of disk(cx, cz, an odd / even diam): row y0 + k is the disk of radius
    radii[k] (radius d/2 is exactly disk(d)). Hollow unless solid: each row keeps a band at least `thick` wide and at
    least as wide as the step in to the next row, so no ray passes the shell, and the core is `inside` (None: left
    alone). Returns the last row written (None if none)."""
    d2 = _d2(m, cx, cz, odd)
    radii = [float(r) for r in radii]
    top = None
    for k, r in enumerate(radii):
        nxt = radii[k + 1] if k + 1 < len(radii) else 0.0
        full = d2 <= r * r
        if not full.any():
            continue
        t = max(thick, r - nxt)
        core = (d2 <= (r - t) ** 2) if (r - t) > 0 and not solid else np.zeros_like(full)
        m.layer(y0 + k, full & ~core, mat, where)
        if core.any() and inside is not None:
            m.layer(y0 + k, core, inside, where)
        top = y0 + k
    return top


def profile_cone(R, pitch=2.0):
    """Radii of a pitch:1 cone over base radius R: H = round(pitch R) rows, r(k) = R (1 - k/H). 2:1 is the research's
    63-degree cone, 3:1 its spire. The thin top rows are kept: on an odd (cell-centred) axis any radius is at least
    the centre cell - the tip; on an even axis revolve() skips the rows that hold no cell."""
    H = max(1, int(round(pitch * R)))
    return [R * (1 - k / H) for k in range(H)]


def profile_spire(R):
    return profile_cone(R, 3.0)


def profile_tiered(R, tiers=3, pitch=3.0, setback=1.0, drum=2):
    """A tiered spire: `tiers` stages, each a pitch:1 frustum that stops `setback` short of the next
    stage's radius (the ledge), then a vertical drum of `drum` rows; the last stage a full cone."""
    out, r = [], float(R)
    for i in range(tiers):
        if i == tiers - 1:
            out += profile_cone(r, pitch)
            break
        r_next = R * (tiers - i - 1) / tiers
        drop = r - (r_next + setback)
        n = max(1, int(round(pitch * drop)))
        out += [r - drop * k / n for k in range(n)]
        out += [r_next] * drum
        r = r_next
    return out


def profile_helm(R, pitch=2.5):
    """A bell-cast helm: r = R (1 - (3t^2 - 2t^3)) over H = round(pitch R) rows - upright at the eave, concave to a
    needle at the tip (an ogee in section)."""
    H = max(2, int(round(pitch * R)))
    return [R * (1 - (3 * (k / H) ** 2 - 2 * (k / H) ** 3)) for k in range(H)]


def _stack(m, x, y, z, items):
    """A finial or pinnacle: one mat or a list stacked upward from row y."""
    for j, it in enumerate(items if isinstance(items, (list, tuple)) else [items]):
        m.put(x, y + j, z, it)


def cone(m, cx, cz, y0, r_wall, mat, pitch=2.0, eave=1, underlay_slab=None, profile=None, inside=AIR, finial=None,
         odd=True, where=None):
    """A round roof from row y0 on a tower of outer radius r_wall (diameter / 2): `profile` (radii per row) or a
    pitch:1 cone over r_wall + eave. The eave overhangs the wall by `eave`; underlay_slab puts top slabs under the
    overhang (row y0 - 1), the research's slab underlay that closes the gap under the lip. finial: a mat or a list
    stacked on the tip. Returns the top row written (the finial's, when there is one)."""
    R = r_wall + eave
    radii = profile_cone(R, pitch) if profile is None else list(profile)
    top = revolve(m, cx, cz, y0, radii, mat, inside=inside, odd=odd, where=where)
    if underlay_slab is not None and eave > 0:
        d2 = _d2(m, cx, cz, odd)
        m.layer(y0 - 1, (d2 > r_wall * r_wall) & (d2 <= R * R), slab(underlay_slab, "top"), where="empty")
    if finial is not None and top is not None:
        _stack(m, cx, top + 1, cz, finial)
        top += len(finial) if isinstance(finial, (list, tuple)) else 1
    return top


def eave(m, mass, y, mat, underlay_slab=None):
    """A 1-block eave round any mass at row y (the 8-neighbour ring, so square corners close), with top slabs under
    it at y - 1 given underlay_slab. Writes only empty cells."""
    lip = dilate8(mass, 1) & ~mass
    m.layer(y, lip, mat, where="empty")
    if underlay_slab is not None:
        m.layer(y - 1, lip, slab(underlay_slab, "top"), where="empty")
    return lip


def platform_cone(m, cx, cz, y_deck, diam, deck, parapet_mat, roof, setback=2, pitch=2.0, merlon=None, cap=None,
                  finial=None):
    """A cap that stands back behind a crenellated platform: the deck (row y_deck - 1) across disk(diam), a parapet
    on its rim (row y_deck; merlon 1 / crenel 1 at y_deck + 1), AIR inside, and a cone over radius diam/2 - setback
    rising from the deck, leaving a walk between them. Returns the top row."""
    odd = diam % 2 == 1
    outer = disk(m, cx, cz, diam)
    rim = ring(outer, 1)
    m.layer(y_deck - 1, outer, deck)
    m.column(outer & ~rim, y_deck, y_deck + 3, AIR)
    m.layer(y_deck, rim, parapet_mat)
    crenels(m, outer, y_deck + 1, parapet_mat if merlon is None else merlon, cap=cap)
    return cone(m, cx, cz, y_deck, diam / 2 - setback, roof, pitch=pitch, eave=0, finial=finial, odd=odd)


def gable_rows(m, x0, x1, z0, z1, y0, axis="x", pitch=2.0, eave=1):
    """The rows of gable(): [(row, cover, core, room)], 2-D masks. cover: every cell the roof writes on that row; core:
    the cells inside its skin; room: the part of core within the walls and clear of the two end walls (the roof space,
    item 4)."""
    if axis == "x":
        A, U, a0, a1, lo, hi = m.X, m.Z, x0, x1, z0, z1
    elif axis == "z":
        A, U, a0, a1, lo, hi = m.Z, m.X, z0, z1, x0, x1
    else:
        raise ValueError(f"axis {axis!r}")
    uc, half = (lo + hi - 1) / 2, (hi - lo) / 2
    du = np.abs(U - uc)
    along = (A >= a0 - eave) & (A < a1 + eave)
    within = (A >= a0) & (A < a1)
    ends = (A == a0) | (A == a1 - 1)
    t = max(1.0, 1.0 / pitch)
    out, k = [], 0
    while True:
        h = half + eave - k / pitch
        if h < 0.5:
            return out
        cover = along & (du <= h - 0.5)
        core = cover & (du <= h - 0.5 - t)
        out.append((y0 + k, cover, core, core & within & ~ends))
        k += 1


def gable(m, x0, x1, z0, z1, y0, mat, axis="x", pitch=2.0, eave=1, ridge=None, end=None, underlay_slab=None,
          inside=AIR):
    """A steep ridged gable roof over the walls [x0, x1) x [z0, z1) from row y0, the ridge along `axis`. Row k covers
    |u - centre| <= half + eave - k / pitch - 0.5 across the span (pitch 2 = 63 degrees), along [a0 - eave, a1 + eave);
    hollow - a band max(1, 1 / pitch) wide, so it is closed - with `inside` within the walls and `end` (default mat)
    filling the two gable triangles over the end walls. ridge: on the top row (always over a roof block: T11's
    wart-block rule). underlay_slab: top slabs under the eave at y0 - 1. Returns the top row written."""
    rows = gable_rows(m, x0, x1, z0, z1, y0, axis, pitch, eave)
    end = mat if end is None else end
    if axis == "x":
        A, U, a0, a1, lo, hi = m.X, m.Z, x0, x1, z0, z1
    else:
        A, U, a0, a1, lo, hi = m.Z, m.X, z0, z1, x0, x1
    uc, half = (lo + hi - 1) / 2, (hi - lo) / 2
    du = np.abs(U - uc)
    along = (A >= a0 - eave) & (A < a1 + eave)
    within = (A >= a0) & (A < a1)
    if underlay_slab is not None and eave > 0:
        m.layer(y0 - 1, along & (du > half - 0.5) & (du <= half + eave - 0.5), slab(underlay_slab, "top"),
                where="empty")
    top = None
    for y, cover, core, room in rows:
        m.layer(y, cover & ~core, mat)
        m.layer(y, core & within & ~room, end)
        if inside is not None:
            m.layer(y, room, inside)
        top = y
    if ridge is not None and top is not None:
        crest_ = along & (du <= 0.5) & (m.B[:, top, :] > AIR)
        m.layer(top + 1, crest_, ridge)
        top += 1
    return top


def roof_space(m, x0, x1, z0, z1, y0, axis="x", pitch=2.0, eave=1):
    """item 4: gable()'s hollow written AIR: every roof-space cell still OMIT (what another part built through
    the roof stays), so a roof's inside holds no rock of the world's. Returns the 3-D mask of the cells written."""
    out = np.zeros(m.B.shape, bool)
    for y, _, _, room in gable_rows(m, x0, x1, z0, z1, y0, axis, pitch, eave):
        cells = room & (m.B[:, y, :] == OMIT)
        out[:, y, :] = cells
        m.layer(y, cells, AIR)
    return out


def gable_face(m, x0, x1, z0, z1, y0, axis="x", pitch=2.0, eave=1):
    """The slope as a surface a pattern can be laid on: [(x, y, z, a, v, side)], every skin cell of gable(), a its place
    along the ridge, v its row counted from the eave, side +1 or -1 by slope (item 2)."""
    if axis == "x":
        A, U, lo, hi = m.X, m.Z, z0, z1
    else:
        A, U, lo, hi = m.Z, m.X, x0, x1
    uc = (lo + hi - 1) / 2
    out = []
    for k, (y, cover, core, _) in enumerate(gable_rows(m, x0, x1, z0, z1, y0, axis, pitch, eave)):
        for x, z in np.argwhere(cover & ~core):
            x, z = int(x), int(z)
            out.append((x, y, z, int(A[x, z]), k, 1 if U[x, z] > uc else -1))
    return out


def dormer(m, at, a, side, y, u_out, frame, glaze, cap_stair, head, ridge=None):
    """item 2: a real dormer on a gable's slope: a two-row window glazed with `glaze`, the cells behind it open to
    the roof space, cheeks closing them on both sides, a small roof over them. at(a, u) -> (x, z); `a` the column along
    the ridge, side +1 or -1 the slope, y the window's lower row, u_out the outermost u to scan from (past the eave).
    Returns (uf, opened): the u of its front and the cells it opened [(x, y, z)], or None, nothing written, when the slope
    has no skin there, another part stands where the dormer goes, or no roof space lies behind the window. castle.roof_open
    proves the closure."""
    def cell(u, row, s=0):
        x, z = at(a + s, u)
        return x, row, z

    def skin(row):
        for k in range(40):
            if m.get(*cell(u_out - side * k, row)) > AIR:
                return u_out - side * k
        return None

    def depth(row):
        return side * (uf - skin_[row])

    skin_ = {r: skin(r) for r in (y, y + 1, y + 2)}
    if None in skin_.values():
        return None
    uf = skin_[y]
    if m.get(*cell(uf - side, y)) != AIR:         # the cell behind the glaze must be the roof space itself
        return None
    plan, opened = [], []
    for r in (y, y + 1):
        for i in range(depth(r) + 1):
            u = uf - side * i
            outside = i < depth(r)                # clear of the slope: nothing may stand here
            for s in (-1, 1):
                c = cell(u, r, s)
                if outside and m.get(*c) > AIR:
                    return None
                if i == 0 or m.get(*c) <= AIR:
                    plan.append((*c, frame))
            c = cell(u, r)
            if i == 0:
                plan.append((*c, glaze))
            else:
                if outside and m.get(*c) > AIR:
                    return None
                plan.append((*c, AIR))
                opened.append(c)
    r = y + 2
    for i in range(depth(r) + 1):
        u = uf - side * i
        outside = i < depth(r)
        for s in (-1, 1):
            c = cell(u, r, s)
            if outside and m.get(*c) > AIR:
                return None
            if i == 0 or m.get(*c) <= AIR:
                x0, z0 = at(a + s, u)
                x1, z1 = at(a, u)
                plan.append((*c, stair(cap_stair, NAME_OF[(x1 - x0, z1 - z0)])))
        plan.append((*cell(u, r), head))
        if ridge is not None and m.get(*cell(u, r + 1)) <= AIR:
            plan.append((*cell(u, r + 1), ridge))
    for x, row, z, st in plan:
        m.put(x, row, z, st)
    return uf, opened


def chimney(m, cells, y0, y1, stack, band, cap, fire=None, keep=None):
    """item 2: a stack over the 2-D `cells` [(x, z)] from row y0 up to row y1: `stack`, a `band` course under the
    cap, `cap` on the rim and `fire` (a lit campfire: it smokes) on the middle cell. Never writes a cell of the 3-D mask
    `keep` (the roof space under it). Returns the cells written."""
    n = 0
    xs, zs = zip(*cells)
    mid = (sorted(xs)[len(xs) // 2], sorted(zs)[len(zs) // 2])
    for x, z in cells:
        for y in range(y0, y1 + 1):
            if keep is None or not keep[x, y, z]:
                n += m.put(x, y, z, band if y == y1 else stack)
        n += m.put(x, y1 + 1, z, fire if fire is not None and (x, z) == mid else cap)
    return n


def crest(m, cells, y, post, pin, every=4):
    """item 2: ridge cresting along the ridge's cells [(x, z)] in order, on row y: `post` on every cell with a
    block under it, `pin` (a list stacked over the post) every `every` cells, both ends included. Returns the pins."""
    n = 0
    last = len(cells) - 1
    for i, (x, z) in enumerate(cells):
        if m.get(x, y - 1, z) <= AIR:
            continue
        m.put(x, y, z, post)
        if i % every == 0 or i == last:
            for k, st in enumerate(pin):
                m.put(x, y + 1 + k, z, st)
            n += 1
    return n


def porch(m, x, z, y0, face, post, beam, roof_stair, ridge, w=5, depth=3, h=4):
    """item 3: a gabled porch before the door whose wall-face cell is (x, z): posts on the outer corners, a beam
    over them and two courses of stairs running back to the wall. Written only into empty cells, so it never touches a
    wall or a buttress, and the door's lane (the middle w - 2 cells) stays open to its full height h. Returns the posts."""
    fx, fz = DIRV[face]
    (tx, tz), _ = _tan(face)
    side = w // 2
    posts = []

    def at(a, d):
        return x + tx * a + fx * d, z + tz * a + fz * d
    for s in (-side, side):
        px, pz = at(s, depth)
        m.column(_one(m, px, pz), y0, y0 + h, post, where="empty")
        posts.append((px, pz))
    for d in range(1, depth + 1):
        for a in range(-side, side + 1):
            ax, az = at(a, d)
            if abs(a) == side or d == depth:
                m.put(ax, y0 + h, az, beam, where="empty")
            if a:
                inward = NAME_OF[(-tx if a > 0 else tx, -tz if a > 0 else tz)]
                m.put(ax, y0 + h + side - abs(a), az, stair(roof_stair, inward), where="empty")
            else:
                m.put(ax, y0 + h + side - 1, az, beam, where="empty")
                m.put(ax, y0 + h + side, az, ridge, where="empty")
    return posts


# ---------------------------------------------------------------- wall-heads (ported) and machicolation (new)
def string_course(m, mass, y, block, ledge_stair=None):
    """from an earlier castle generator: string_course. A course in the wall face and a corbelled ledge outside it: an
    upside-down ledge_stair, its back on the wall (None: the course only)."""
    W, D = mass.shape
    for x, z in np.argwhere(ring(mass, 1)):
        x, z = int(x), int(z)
        d = outward(mass, x, z)
        if d is None:
            continue
        m.put(x, y, z, block)
        if ledge_stair is None:
            continue
        dx, dz = DIRV[d]
        if 0 <= x + dx < W and 0 <= z + dz < D and m.get(x + dx, y, z + dz) in (OMIT, AIR):
            m.put(x + dx, y, z + dz, stair(ledge_stair, OPP[d], "top"))
            m.notes["decor_stairs"].append((x + dx, y, z + dz, -dx, -dz, m.get(x + dx, y, z + dz)))


def crenels(m, mass, y, merlon, cap=None, gap=None, lantern=None):
    """from an earlier castle generator: crenels. Battlements on a mass's outer ring at row y, merlon 1 / crenel 1: a
    merlon (cap on it) on every other cell. gap None leaves each crenel open (the Nether castle); a mat, or a pair
    (a, b) by turns, walls it as the ice fortress's does, with `lantern` on every third walled gap."""
    for x, z in np.argwhere(ring(mass, 1)):
        x, z = int(x), int(z)
        if (x + z) % 2 == 0:
            m.put(x, y, z, merlon)
            if cap is not None:
                m.put(x, y + 1, z, cap)
        elif gap is not None and m.get(x, y, z) in (OMIT, AIR):
            a, b = gap if isinstance(gap, tuple) else (gap, gap)
            m.put(x, y, z, a if (x + z) % 4 == 1 else b)
            if lantern is not None and (x + 3 * z) % 6 == 1 and m.get(x, y + 1, z) in (OMIT, AIR):
                m.put(x, y + 1, z, lantern)


def parapet(m, mass, y_walk, corbel_stair, wall, merlon=None, cap=None):
    """from an earlier castle generator: parapet. A parapet pushed out one cell on a corbel table round a mass at walk row
    y_walk: a corbel (upside-down stair, back on the wall) under two cells in three, the third a machicolation slot;
    `wall` rows y_walk..y_walk+2; a `merlon` (default wall) on every other cell at y_walk+3 with `cap` on it."""
    W, D = mass.shape
    merlon = wall if merlon is None else merlon
    for x, z, d in [(int(x_), int(z_), d_) for x_, z_ in np.argwhere(ring(mass, 1)) for d_, (ex, ez) in DIRV.items()
                    if 0 <= x_ + ex < W and 0 <= z_ + ez < D and not mass[x_ + ex, z_ + ez]]:
        dx, dz = DIRV[d]
        if (x + 2 * z) % 3:
            m.put(x + dx, y_walk - 1, z + dz, stair(corbel_stair, OPP[d], "top"))
            m.notes["decor_stairs"].append((x + dx, y_walk - 1, z + dz, -dx, -dz, m.get(x + dx, y_walk - 1, z + dz)))
        for y in (y_walk, y_walk + 1, y_walk + 2):
            m.put(x + dx, y, z + dz, wall)
        if (x + z) % 2 == 0:
            m.put(x + dx, y_walk + 3, z + dz, merlon)
            if cap is not None:
                m.put(x + dx, y_walk + 4, z + dz, cap)


def machicolate(m, mass, y_walk, corbel_slab, corbel_stair, floor, wall, merlon=None, cap=None, height=2, holes=True):
    """Machicolation round a mass whose wall-walk air starts at row y_walk: a gallery one cell out (the 8-neighbour
    ring, so square corners close) carried on three corbel courses under every other cell - a top slab (y_walk - 3),
    an upside-down stair with its back on the wall (y_walk - 2) and a `floor` block (y_walk - 1). Between corbels the
    gallery floor is open AIR: the murder holes (holes=False floors them). On the gallery a parapet `height` rows of
    `wall`, then merlon 1 / crenel 1 with the merlons over the corbels. The wall-walk itself (the mass's own top) is
    the caller's. Returns {"corbels": n, "holes": [(x, y, z)]}."""
    W, D = mass.shape
    merlon = wall if merlon is None else merlon
    out = {"corbels": 0, "holes": []}
    for x, z in np.argwhere(dilate8(mass, 1) & ~mass):
        x, z = int(x), int(z)
        toward = next((d for d, (dx, dz) in DIRV.items() if 0 <= x + dx < W and 0 <= z + dz < D and mass[x + dx, z + dz]),
                      None)
        corner = toward is None
        if corner:                                        # a square corner: only a diagonal touches the wall
            toward = "west" if any(0 < x and 0 <= z + dz < D and mass[x - 1, z + dz] for dz in (-1, 1)) else "east"
        if corner or not holes or (x + z) % 2 == 0:
            m.put(x, y_walk - 3, z, slab(corbel_slab, "top"), where="empty")
            m.put(x, y_walk - 2, z, stair(corbel_stair, toward, "top"), where="empty")
            m.put(x, y_walk - 1, z, floor)
            out["corbels"] += 1
        else:
            m.put(x, y_walk - 1, z, AIR)
            out["holes"].append((x, y_walk - 1, z))
        for y in range(y_walk, y_walk + height):
            m.put(x, y, z, wall)
        if (x + z) % 2 == 0:
            m.put(x, y_walk + height, z, merlon)
            if cap is not None:
                m.put(x, y_walk + height + 1, z, cap)
    m.notes["holes"] += out["holes"]
    return out


# ---------------------------------------------------------------- spires and stairs (ported)
def spire(m, cx, cz, base, r0, height, face, rib, band, crown, finial=None, glaze=None):
    """from an earlier castle generator: spire. An octagonal spire: `face` shell, `rib` on the arrises, `band` every 7th
    row, AIR inside, openwork `glaze` low on the faces (None: none), `crown` on the last row and `finial` over it.
    Returns the crown's row."""
    top = base
    ax, az = np.abs(m.X - cx), np.abs(m.Z - cz)          # hoisted out of the loop (the source recomputes it per row)
    oc = np.maximum(np.maximum(ax, az), (ax + az) / 1.41421)
    for k in range(height):
        r = r0 * (1 - k / height)
        if r < 0.6:
            break
        y = base + k
        if y >= m.H - 2:
            break
        shell = (oc <= r + 0.5) & (oc > r - 0.9)
        m.layer(y, shell, band if k % 7 == 0 else face)
        m.layer(y, shell & ((np.abs(ax - az) < 0.7) | (ax < 0.6) | (az < 0.6)), rib)
        m.layer(y, oc <= r - 0.9, AIR)
        if glaze is not None and 2 <= k <= height // 3 and k % 7 in (2, 3, 4):
            m.layer(y, shell & ((ax < 0.6) | (az < 0.6)) & (oc > r - 0.2), glaze)
        top = y
    ix, iz = int(round(cx)), int(round(cz))
    m.put(ix, top, iz, crown)
    if finial is not None:
        m.put(ix, top + 1, iz, finial)
    return top


def dark_spire(m, cx, cz, base, r0, height, body_a, body_b, band, rib, crown, finial=None, hexagonal=False,
               solid=False):
    """from an earlier castle generator: dark_spire. Octagonal (or hexagonal) spire: the body drawn per cell between
    body_a (60%) and body_b by the source's seeded draw, `band` every fifth row, `rib` on the arrises, hollow unless
    solid, `crown` and `finial` on the tip. Returns the crown's row."""
    top = base
    ax, az = np.abs(m.X - cx), np.abs(m.Z - cz)
    if hexagonal:
        oc = np.maximum(ax * 2 / SQ3, az + ax / SQ3)
        ang = np.degrees(np.arctan2(m.Z - cz, m.X - cx))
        arris = np.min(np.stack([np.abs(((ang - a + 180) % 360) - 180) for a in (-90, -30, 30, 90, 150, -150)]),
                       axis=0) < 7
    else:
        oc = np.maximum(np.maximum(ax, az), (ax + az) / 1.41421)
        arris = (np.abs(ax - az) < 0.7) | (ax < 0.6) | (az < 0.6)
    a_i, b_i = m.idx(body_a), m.idx(body_b)
    for k in range(height):
        r = r0 * (1 - k / height)
        y = base + k
        if r < 0.6 or y >= m.H - 2:
            break
        shell = (oc <= r + 0.5) & ((oc > r - 0.9) if not solid else (oc >= 0))
        body = np.where(np.random.default_rng(int(cx * 131 + cz * 7 + k)).random((m.W, m.D)) < .6, a_i, b_i)
        if k % 5 == 4:
            m.layer(y, shell, band)
        else:
            m.layer(y, shell, body[shell])
        m.layer(y, shell & arris & (oc > r - 0.9), rib)
        if not solid:
            m.layer(y, oc <= r - 0.9, AIR)
        top = y
    ix, iz = int(round(cx)), int(round(cz))
    m.put(ix, top, iz, crown)
    if finial is not None:
        m.put(ix, top + 1, iz, finial)
    return top


def spiral(m, cx, cz, y0, y_top, slab_name, stair_name, newel):
    """from an earlier castle generator: spiral. The castle's half-slab spiral in a 5x5 well round a 1-cell newel: step k
    is the k-th cell of the outer lane, half a block above step k-1; the inner lane copies the outer cell beyond it,
    and a full-block rise between two inner cells is taken by a stair - one no stair can take is a failure, returned
    and kept in m.notes["spiral_fail"]. It runs from the floor at y0 - 1 until a step is flush with the floor at
    y_top; the well is cleared (AIR) to y_top + 2."""
    ring_, core = 2, 0
    fail = []
    for dx in range(-ring_, ring_ + 1):
        for dz in range(-ring_, ring_ + 1):
            for y in range(y0, min(y_top + 3, m.H)):
                m.put(cx + dx, y, cz + dz, (newel if y <= y_top else AIR) if (dx == 0 and dz == 0) else AIR)
    lane = [(ring_, z) for z in range(-ring_ + 1, ring_ + 1)] + [(x, ring_) for x in range(ring_ - 1, -ring_ - 1, -1)] + \
           [(-ring_, z) for z in range(ring_ - 1, -ring_ - 1, -1)] + [(x, -ring_) for x in range(-ring_ + 1, ring_ + 1)]
    outer_of = {}
    for dx in range(-ring_, ring_ + 1):
        for dz in range(-ring_, ring_ + 1):
            m_ = max(abs(dx), abs(dz))
            if core < m_:
                ox_ = dx + (ring_ - m_) * (1 if dx > 0 else -1) if abs(dx) == m_ else dx
                oz_ = dz + (ring_ - m_) * (1 if dz > 0 else -1) if abs(dz) == m_ else dz
                outer_of.setdefault((ox_, oz_), []).append((dx, dz))
    k = 0
    inner = []
    while True:
        h2 = 2 * y0 + k + 1                               # the walk surface of step k, in half blocks
        y, top = (h2 - 1) // 2, h2 % 2 == 0
        for dx, dz in outer_of[lane[k % len(lane)]]:
            m.put(cx + dx, y, cz + dz, slab(slab_name, "top" if top else "bottom"))
            if max(abs(dx), abs(dz)) < ring_:
                inner.append((k, (dx, dz), h2))
        if h2 >= 2 * y_top + 2:
            break
        k += 1
    inner.sort()
    stair_at = {}
    step_dir = {(1, 0): "east", (-1, 0): "west", (0, 1): "south", (0, -1): "north"}
    for i, ((ka, ca, ha), (kb, cb, hb)) in enumerate(zip(inner, inner[1:])):
        if hb - ha != 2:
            continue
        f = step_dir.get((cb[0] - ca[0], cb[1] - ca[1]))
        if f and ha % 2 == 1 and (ka, ca) not in stair_at:
            stair_at[(ka, ca)] = ((ha - 1) // 2, f)
        elif f and hb % 2 == 0 and (kb, cb) not in stair_at:
            # Deliberate departure from gen_fortress.spiral: the stair on cb faces the way the lane LEAVES cb (the next
            # tread up), not the way it was entered. On a straight side the two agree; at a corner the source's faced a
            # wall. The top stair has no next tread and keeps f.
            nxt = inner[i + 2] if i + 2 < len(inner) else None
            out = step_dir.get((nxt[1][0] - cb[0], nxt[1][1] - cb[1])) if nxt and nxt[2] - hb == 2 else None
            stair_at[(kb, cb)] = ((hb - 1) // 2, out or f)
        else:
            fail.append(f"spiral at {cx},{cz}: an inner-lane rise of a full block no stair can take ({ca} -> {cb})")
    for (kk, (dx, dz)), (yy, f) in stair_at.items():
        m.put(cx + dx, yy, cz + dz, stair(stair_name, f))
    m.notes["spirals"].append((cx, cz, y0, y_top))
    m.notes["spiral_fail"] += fail
    return fail


def talus(m, mass, y0, mat, rows=6, width=2):
    """from an earlier castle generator: talus. A battered base outside a mass: `width` cells at row y0 tapering to none
    over `rows` rows; empty cells only."""
    for k in range(rows):
        w_ = width - (k * (width + 1)) // rows
        if w_ <= 0:
            continue
        m.layer(y0 + k, dilate(mass, w_) & ~mass, mat, where="empty")


# ---------------------------------------------------------------- openings
def _glazy_name(n):
    return n.endswith(("_pane", "_fence", "iron_bars"))


def _wallish(m, i):
    """from an earlier castle generator: _wallish. A solid wall block (not air, glazing, a stair or a slab)."""
    n = m.name(i)
    return i > AIR and not _glazy_name(n) and not n.endswith(("_stairs", "_slab"))


def _slit_sound(m, mass, x, z, dx, dz, t_end, tp, y0, h):
    """from an earlier castle generator: _slit_sound. Before the glazing (t < tp) the channel must not open sideways into
    the structure's air, after it (t > tp) not onto the outside - or the glazing is bypassed."""
    W, D = mass.shape
    for t in range(t_end):
        cx_, cz_ = x - dx * t, z - dz * t
        for sx, sz in ((dz, dx), (-dz, -dx)):
            a, b = cx_ + sx, cz_ + sz
            if not (0 <= a < W and 0 <= b < D):
                return False
            if t > tp and not mass[a, b]:
                return False
            if t < tp and mass[a, b] and any(not _wallish(m, m.get(a, y0 + k, b)) for k in range(h)):
                return False
    return True


def slits(m, mass, y0, h, every=4, thick=3, exclude=None, glaze=None, shape="plain", splay=False, glaze_t=None):
    """from an earlier castle generator: slits. Arrow loops through a mass's outer wall: AIR on both faces, `glaze` in the
    middle layer (None: open), or in layer glaze_t when given (0 = the face, the wall's own lancets' layer: a grille
    beside a slot's cavity joins by whatever room is drawn, kit T6). Only where the wall is exactly `thick` (+2) deep
    with air behind. New here: shape "cross" (a 3-wide arm at mid height) or "fishtail" (a 3-wide foot), both in the
    face layer only, cut after every loop, each with `_wallish` wall behind it and no opening beside it, so an arm is a
    notch and never a way round any loop's glazing; splay widens the innermost layer to 3 (the embrasure;
    open loops only). The source's court-stair columns are the caller's `exclude`. Returns the number cut."""
    if shape not in ("plain", "cross", "fishtail"):
        raise ValueError(f"slit shape {shape!r}")
    if splay and glaze is not None:
        raise ValueError("a splayed embrasure beside the glazing would bypass it")
    W, D = mass.shape
    n_cut = 0
    notches = []
    for x, z in np.argwhere(ring(mass, 1) & (~exclude if exclude is not None else True)):
        x, z = int(x), int(z)
        if (x + 2 * z) % every:
            continue
        outs = [d_ for d_, (ex, ez) in DIRV.items() if not (0 <= x + ex < W and 0 <= z + ez < D) or not mass[x + ex, z + ez]]
        cut = None
        for d_ in outs:
            dx, dz = DIRV[d_]
            if any(not (0 <= x - dx * t < W and 0 <= z - dz * t < D) or m.get(x - dx * t, y0 + k, z - dz * t) in (OMIT, AIR)
                   or _glazy_name(m.name(m.get(x - dx * t, y0 + k, z - dz * t))) for t in range(thick) for k in range(h)):
                continue                                  # not a full wall here (a door, a corner, another slit)
            if not (0 <= x + dx < W and 0 <= z + dz < D) or any(m.get(x + dx, y0 + k, z + dz) not in (OMIT, AIR)
                                                                for k in range(h)):
                continue                                  # it must open onto air on BOTH faces
            t_end = next((t for t in range(thick, thick + 3)
                          if 0 <= x - dx * t < W and 0 <= z - dz * t < D and
                          all(m.get(x - dx * t, y0 + k, z - dz * t) in (OMIT, AIR) for k in range(h))), None)
            if t_end is None or any(_glazy_name(m.name(m.get(x - dx * t, y0 + k, z - dz * t))) or
                                    not _wallish(m, m.get(x - dx * t, y0 + k, z - dz * t))
                                    for t in range(thick, t_end) for k in range(h)):
                continue                                  # the extra depth must be wall - never a stair, never half open
            if _slit_sound(m, mass, x, z, dx, dz, t_end, thick // 2 if glaze_t is None else glaze_t, y0, h):
                cut = (dx, dz, t_end, d_)
                break
        if cut is None:
            continue
        dx, dz, t_end, d_ = cut
        gt = thick // 2 if glaze_t is None else glaze_t
        for t in range(t_end):
            for y in range(y0, y0 + h):
                m.put(x - dx * t, y, z - dz * t, glaze if (glaze is not None and t == gt) else AIR)
        sx, sz = (0, 1) if dx else (1, 0)
        rows = {"cross": [y0 + h // 2], "fishtail": [y0], "plain": []}[shape]
        notches += [(x + sx * s, y, z + sz * s, x, z, dx, dz) for y in rows for s in (-1, 1)]
        if splay and t_end >= 2:
            for y in range(y0, y0 + h):
                for s in (-1, 1):
                    a, b = x - dx * (t_end - 1) + sx * s, z - dz * (t_end - 1) + sz * s
                    if _wallish(m, m.get(a, y, b)):
                        m.put(a, y, b, AIR)
        m.notes["windows"].append({"kind": "slit", "x": x, "z": z, "y0": y0, "h": h, "w": 1, "face": d_,
                                   "cols": [(x, z)]})
        n_cut += 1
    for a, y, b, x, z, dx, dz in notches:                 # after every loop, so each sees them all
        beside = [(a + ex, b + ez) for ex, ez in DIRV.values() if (a + ex, b + ez) != (x, z)]
        if _wallish(m, m.get(a, y, b)) and _wallish(m, m.get(a - dx, y, b - dz)) and \
                all(not (0 <= p < W and 0 <= q < D and mass[p, q]) or _wallish(m, m.get(p, y, q)) for p, q in beside):
            m.put(a, y, b, AIR)
    return n_cut


def lancet_through(m, x, z, y0, h, face, glaze, mullion, frame, head):
    """from an earlier castle generator: lancet_through. The ice fortress's 3-wide lancet cut through the whole wall:
    `glaze` in the face layer with a `mullion` (rows below h - 3), the reveal AIR behind it, a `frame` (the s = +-2
    columns and the sill row) and a `head` over the middle. Returns False where it does not fit (nothing written)."""
    if h < 3:
        return False
    dx, dz = DIRV[face]
    fx_, fz_ = x + dx, z + dz
    if m.inside(fx_, fz_) and any(m.get(fx_ + (s if dz else 0), y0 + k, fz_ + (0 if dz else s)) not in (OMIT, AIR)
                                  for s in (-1, 0, 1) for k in (0, h // 2, h - 1)):
        return False
    for depth in (0, 1):
        for s in (-1, 0, 1):
            cx_, cz_ = (x - dx * depth + s, z - dz * depth) if dz else (x - dx * depth, z - dz * depth + s)
            if not m.inside(cx_, cz_) or any(m.get(cx_, y0 + k, cz_) in (OMIT, AIR) for k in (0, h - 1)):
                return False
    panes = []
    for depth in range(0, 4):
        px, pz = x - dx * depth, z - dz * depth
        if not m.inside(px, pz):
            break
        if depth and m.get(px, y0, pz) in (OMIT, AIR):
            break
        for dy in range(h):
            for s in (-1, 0, 1):
                if dy == h - 1 and s != 0:
                    continue
                cx_, cz_ = (px + s, pz) if dz else (px, pz + s)
                if depth == 0:
                    if s == 0 and dy < h - 3:
                        m.put(cx_, y0 + dy, cz_, mullion)
                    else:
                        m.put(cx_, y0 + dy, cz_, glaze)
                        panes.append((cx_, y0 + dy, cz_))
                else:
                    m.put(cx_, y0 + dy, cz_, AIR)
    for s in (-2, -1, 0, 1, 2):
        cx_, cz_ = (x + s, z) if dz else (x, z + s)
        if m.get(cx_, y0 - 1, cz_) not in (OMIT, AIR):
            m.put(cx_, y0 - 1, cz_, frame)
        if abs(s) == 2:
            for dy in range(h):
                if m.get(cx_, y0 + dy, cz_) not in (OMIT, AIR):
                    m.put(cx_, y0 + dy, cz_, frame)
    if m.get(x, y0 + h, z) not in (OMIT, AIR):
        m.put(x, y0 + h, z, head)
    if panes:
        cols = [(x + s, z) if dz else (x, z + s) for s in (-1, 0, 1)]
        m.notes["windows"].append({"kind": "lancet3", "x": x, "z": z, "y0": y0, "h": h, "w": 3, "face": face,
                                   "cols": cols})
    return True


def lancet(m, x, z, y0, face, glaze, w=1, h=3, frame=None, head=None, head_stair=None, light=None, sill=None,
           max_depth=4):
    """A lancet window centred on the wall-face cell (x, z) of a wall whose outside is `face`: w x h (1 x 3 and 2 x 5
    in the design; any w >= 1, h >= 3), columns -(w // 2) .. w - 1 - w // 2 along the wall, rows y0..y0+h-1. It is
    cut THROUGH the wall: `glaze` in the face layer (a fence - the Nether fortress's own window; its posts are the
    mullions), AIR behind it to the inside. A 2+ wide lancet is pointed by two upside-down head_stairs in its top row
    (their low steps on the jamb side). `light` (shroomlight) goes in the reveal: each jamb one layer behind the face
    at mid height, lighting the opening and hidden from outside. `frame` rings the opening on the face (the lighter
    ring round each arch), `head` sits over it, `sill` under it. Refused - False, nothing written - unless the cells
    in front are clear, the wall is solid round the opening two layers deep and the cut reaches air within
    max_depth (never a blind window: the ice fortress's )."""
    if w < 1 or h < 3:
        raise ValueError(f"a lancet is at least 1 x 3 (got {w} x {h})")
    fdx, fdz = DIRV[face]
    (tx, tz), (neg, pos) = _tan(face)
    s0 = -(w // 2)
    cols = list(range(s0, s0 + w))

    def at(s, t):                                         # t 0 = the face layer, t > 0 into the wall, t -1 in front
        return x + tx * s - fdx * t, z + tz * s - fdz * t

    for s in range(s0 - 1, s0 + w + 1):
        a, b = at(s, -1)
        if any(m.get(a, y0 + k, b) > AIR for k in range(h)):
            return False
        for t in (0, 1):
            a, b = at(s, t)
            if any(m.get(a, y0 + k, b) <= AIR for k in range(-1 if t == 0 else 0, h + (1 if t == 0 else 0))):
                return False
    t_in = next((t for t in range(1, max_depth + 1)
                 if all(m.get(*_xz(at(s, t), y0 + k)) <= AIR for s in cols for k in range(h))), None)
    if t_in is None:
        return False
    for s in cols:
        for dy in range(h):
            a, b = at(s, 0)
            if head_stair is not None and w >= 2 and dy == h - 1 and s in (s0, s0 + w - 1):
                m.put(a, y0 + dy, b, stair(head_stair, neg if s == s0 else pos, "top"))
            else:
                m.put(a, y0 + dy, b, glaze)
            for t in range(1, t_in):
                a, b = at(s, t)
                m.put(a, y0 + dy, b, AIR)
    if frame is not None:
        for s in range(s0 - 1, s0 + w + 1):
            for dy in range(-1, h + 1):
                if s in cols and 0 <= dy < h:
                    continue
                if s in cols and ((dy == -1 and sill is not None) or (dy == h and head is not None)):
                    continue
                a, b = at(s, 0)
                m.put(a, y0 + dy, b, frame, where="solid")
    for s in cols:
        a, b = at(s, 0)
        if head is not None:
            m.put(a, y0 + h, b, head, where="solid")
        if sill is not None:
            m.put(a, y0 - 1, b, sill, where="solid")
    if light is not None:
        for s in (s0 - 1, s0 + w):
            a, b = at(s, 1)
            m.put(a, y0 + h // 2, b, light, where="solid")
    m.notes["windows"].append({"kind": "lancet", "x": x, "z": z, "y0": y0, "h": h, "w": w, "face": face,
                               "cols": [at(s, 0) for s in cols], "depth": t_in})
    return True


def _xz(ab, y):
    return ab[0], y, ab[1]


def arch_cells(w, h):
    """The open cells (i, dy) of a pointed (equilateral) arch w wide and h high, i 0..w-1 across, dy 0..h-1 up: two
    arcs of radius w struck from the springing points, straight jambs below them. Raises unless the opening is at
    least 2 rows high at full width (a doorway one can walk through)."""
    R2, uL, uR = float(w * w), -0.5, w - 0.5
    arch = []
    while True:
        vv = len(arch) + 0.5
        row = [i for i in range(w) if (i - uL) ** 2 + vv * vv <= R2 and (i - uR) ** 2 + vv * vv <= R2]
        if not row:
            break
        arch.append(row)
    jamb = h - len(arch)
    full = jamb + sum(1 for row in arch if len(row) == w)
    if jamb < 0 or full < 2:
        raise ValueError(f"a {w}-wide pointed arch needs h >= {len(arch) + max(0, 2 - (full - jamb))} (got {h})")
    cells = {(i, dy) for i in range(w) for dy in range(jamb)}
    cells |= {(i, jamb + v) for v, row in enumerate(arch) for i in row}
    return cells


def arch_door(m, x, z, y0, face, w=3, h=5, depth=2, frame=None, fill=AIR):
    """A pointed-arch doorway centred on the wall-face cell (x, z) (columns as lancet()), rows y0..y0+h-1, cut `depth`
    layers into the wall with `fill` (AIR); `frame` on the face cells round the arch (the voussoirs, where solid).
    Returns the open cells (s, dy)."""
    fdx, fdz = DIRV[face]
    (tx, tz), _ = _tan(face)
    s0 = -(w // 2)
    cells = {(s0 + i, dy) for i, dy in arch_cells(w, h)}
    for t in range(depth):
        for s, dy in cells:
            m.put(x + tx * s - fdx * t, y0 + dy, z + tz * s - fdz * t, fill)
    if frame is not None:
        ring_ = {(s + a, dy + b) for s, dy in cells for a in (-1, 0, 1) for b in (-1, 0, 1)} - cells
        for s, dy in sorted(ring_):
            if dy >= 0:
                m.put(x + tx * s, y0 + dy, z + tz * s, frame, where="solid")
    m.notes["doors"].append({"x": x, "z": z, "y0": y0, "face": face, "w": w, "h": h, "depth": depth})
    return sorted(cells)


def portcullis(m, x, z, y0, face, w=3, h=5, t=1, bars_name="minecraft:iron_bars", lift=0):
    """An iron-bar portcullis across the arch of arch_door(x, z, y0, face, w, h) at layer t, its lowest `lift` rows
    left open (drawn up); bars only in AIR (the passage). Returns the number of bars."""
    fdx, fdz = DIRV[face]
    (tx, tz), _ = _tan(face)
    s0 = -(w // 2)
    n = 0
    for i, dy in sorted(arch_cells(w, h)):
        if dy >= lift:
            n += m.put(x + tx * (s0 + i) - fdx * t, y0 + dy, z + tz * (s0 + i) - fdz * t, bars(bars_name),
                       where=lambda cur: cur == AIR)
    return n


def murder_holes(m, x0, x1, z0, z1, y, slab_name=None, every=2, style="slab"):
    """Murder holes in the floor (row y) over a passage [x0, x1) x [z0, z1): every `every`-th cell each way, offset to
    the middle. style "slab": a top slab - walkable from above, a half-block hole seen from the passage; "open": AIR.
    Solid floor cells only. Returns the cells."""
    if style not in ("slab", "open"):
        raise ValueError(f"style {style!r}")
    if style == "slab" and slab_name is None:
        raise ValueError("a slab hole needs slab_name")
    mat = slab(slab_name, "top") if style == "slab" else AIR
    cells = [(xx, y, zz) for xx in range(x0, x1) for zz in range(z0, z1)
             if (xx - x0) % every == every // 2 and (zz - z0) % every == every // 2 and m.get(xx, y, zz) > AIR]
    for c in cells:
        m.put(*c, mat)
    m.notes["holes"] += cells
    return cells


# ---------------------------------------------------------------- towers' small kin, and buttresses
def bartizan(m, cx, cz, y0, h, diam, wall, floor, corbel, corbel_stair, roof, pitch=2.0, eave=0, door=None,
             loops=True, finial=None):
    """A turret on corbels: an inverted cone of `corbel` under row y0 (each row's rim upside-down corbel_stairs with
    the low step toward the axis), the `floor` (row y0), a one-thick round `wall` rows y0+1..y0+h with AIR inside, a
    2-high doorway on the `door` side (toward the wall-walk) and loops on the other cardinal sides (rows y0+2..y0+3),
    and a pitch:1 cone of `roof`. Returns the top row."""
    odd = diam % 2 == 1
    R = diam / 2
    fx, fz = (cx, cz) if odd else (cx - 0.5, cz - 0.5)
    d2 = _d2(m, cx, cz, odd)
    steps = max(2, diam // 2)
    for k in range(1, steps + 1):
        r = R * (1 - k / (steps + 1))
        disc = d2 <= r * r
        if not disc.any():
            break
        rim = ring(disc, 1)
        m.layer(y0 - k, disc & ~rim, corbel)
        for x, z in np.argwhere(rim):
            ex, ez = fx - x, fz - z
            if ex == 0 and ez == 0:
                m.put(int(x), y0 - k, int(z), corbel)
                continue
            f = ("east" if ex > 0 else "west") if abs(ex) >= abs(ez) else ("south" if ez > 0 else "north")
            m.put(int(x), y0 - k, int(z), stair(corbel_stair, f, "top"))
    outer = d2 <= R * R
    rim = ring(outer, 1)
    m.layer(y0, outer, floor)
    m.column(rim, y0 + 1, y0 + h + 1, wall)
    m.column(outer & ~rim, y0 + 1, y0 + h + 1, AIR)
    for d, (dx, dz) in DIRV.items():
        k = 0
        while outer[cx + dx * (k + 1), cz + dz * (k + 1)] if m.inside(cx + dx * (k + 1), cz + dz * (k + 1)) else False:
            k += 1
        a, b = cx + dx * k, cz + dz * k
        if d == door:
            m.column(_one(m, a, b), y0 + 1, y0 + 3, AIR)
        elif loops and h >= 4:
            m.column(_one(m, a, b), y0 + 2, y0 + 4, AIR)
    return cone(m, cx, cz, y0 + h + 1, R, roof, pitch=pitch, eave=eave, odd=odd, finial=finial)


def _one(m, x, z):
    mk = np.zeros((m.W, m.D), bool)
    mk[x, z] = True
    return mk


def _stages(y0, y1, n):
    return [y0 + (i * (y1 - y0)) // n for i in range(n + 1)]


def buttress(m, x, z, face, y0, y1, mat, depth=2, width=1, cap_stair=None, pinnacle=None):
    """A set-off buttress on the wall-face cell (x, z), projecting toward `face`: `width` cells along the wall (centred
    as lancet()), `depth` out at the foot and one less at each of `depth` equal stages of rows y0..y1-1; the
    outermost cell of each stage's top row is a cap_stair sloping off the wall (bottom half, back to the wall).
    pinnacle: a mat or a list stacked on the last stage from row y1. Writes only cells 1..depth out."""
    fdx, fdz = DIRV[face]
    (tx, tz), _ = _tan(face)
    cols = range(-(width // 2), width - width // 2)
    cuts = _stages(y0, y1, depth)
    for i in range(depth):
        d = depth - i
        for y in range(cuts[i], cuts[i + 1]):
            for o in range(1, d + 1):
                for s in cols:
                    capped = cap_stair is not None and o == d and y == cuts[i + 1] - 1
                    m.put(x + fdx * o + tx * s, y, z + fdz * o + tz * s,
                          stair(cap_stair, OPP[face]) if capped else mat)
    if pinnacle is not None:
        for s in cols:
            _stack(m, x + fdx + tx * s, y1, z + fdz + tz * s, pinnacle)


def _corner_signs(corner):
    if corner not in ("ne", "nw", "se", "sw"):
        raise ValueError(f"corner {corner!r}")
    return (1 if corner[1] == "e" else -1), (1 if corner[0] == "s" else -1)


def clasping_buttress(m, mass, x, z, corner, y0, y1, mat, depth=2, back=1, cap_stair=None):
    """A clasping buttress: a square pier that encases the mass's corner cell (x, z) ("ne", "nw", "se", "sw"),
    `depth` out past the corner each way and `back` cells back along both faces, one cell less at each of `depth`
    stages; the outer cells of each stage's top row are cap_stairs sloping off. Never writes into the mass."""
    sx, sz = _corner_signs(corner)
    cuts = _stages(y0, y1, depth)
    for i in range(depth):
        d = depth - i
        for y in range(cuts[i], cuts[i + 1]):
            top = y == cuts[i + 1] - 1
            for a in range(-back, d + 1):
                for b in range(-back, d + 1):
                    px, pz = x + a * sx, z + b * sz
                    if not m.inside(px, pz) or mass[px, pz]:
                        continue
                    if top and cap_stair is not None and max(a, b) == d:
                        f = NAME_OF[(-sx, 0)] if a == d else NAME_OF[(0, -sz)]
                        m.put(px, y, pz, stair(cap_stair, f))
                    else:
                        m.put(px, y, pz, mat)


def diagonal_buttress(m, x, z, corner, y0, y1, mat, depth=3, cap_stair=None):
    """A diagonal buttress off the mass's corner cell (x, z) at 45 degrees: a stepped pair of cells per step out (so
    it stays 4-connected to the wall), one step shorter at each of `depth` stages, cap_stairs on each stage's tip."""
    sx, sz = _corner_signs(corner)
    cuts = _stages(y0, y1, depth)
    for i in range(depth):
        d = depth - i
        for y in range(cuts[i], cuts[i + 1]):
            top = y == cuts[i + 1] - 1
            for o in range(1, d + 1):
                for px, pz in ((x + o * sx, z + o * sz), (x + o * sx, z + (o - 1) * sz)):
                    if top and cap_stair is not None and o == d:
                        m.put(px, y, pz, stair(cap_stair, NAME_OF[(-sx, 0)]))
                    else:
                        m.put(px, y, pz, mat)


def flying_buttress(m, x, z, face, y_wall, span, y0, mat, y_pier=None, thick=2, width=1, pinnacle=None):
    """A flyer from a free-standing pier `span` cells out from the wall-face cell (x, z) to the wall at row y_wall:
    the pier rows y0..y_pier, the flyer's top running straight from the pier head (offset span) up to the wall
    (offset 0), `thick` rows deep, its underside open; pinnacle stacked on the pier. Writes only offsets 1..span."""
    if span < 2:
        raise ValueError("a flyer needs a span of at least 2")
    y_pier = y_wall - max(2, span // 2) if y_pier is None else y_pier
    fdx, fdz = DIRV[face]
    (tx, tz), _ = _tan(face)
    cols = range(-(width // 2), width - width // 2)
    for s in cols:
        px, pz = x + fdx * span + tx * s, z + fdz * span + tz * s
        m.column(_one(m, px, pz), y0, y_pier + 1, mat)
        for o in range(1, span):
            yt = int(round(y_wall + (y_pier - y_wall) * o / span))
            for j in range(thick):
                m.put(x + fdx * o + tx * s, yt - j, z + fdz * o + tz * s, mat)
        if pinnacle is not None:
            _stack(m, px, y_pier + 1, pz, pinnacle)


# ---------------------------------------------------------------- rhythm
def repeat_split(length, bay=4, pier=1, min_bay=1):
    """CGA's repeat split, for a bay rhythm that fits any wall length: pier | bay | pier | ... | pier, the bays as near
    `bay` as the length allows and the widths spread so the rhythm is mirror-symmetric (an odd cell goes to the
    middle bay, or to the middle pier when the bays are even in number). Returns [(kind, start, width)] covering
    0..length-1 exactly; a wall too short for two piers and a bay is one bay."""
    if length <= 0:
        return []
    if length < 2 * pier + min_bay:
        return [("bay", 0, length)]
    n = max(1, int(round((length - pier) / (bay + pier))))
    while n > 1 and length - (n + 1) * pier < n * min_bay:
        n -= 1
    base, extra = divmod(length - (n + 1) * pier, n)
    bays, piers = [base] * n, [pier] * (n + 1)
    if extra % 2:
        if n % 2:
            bays[n // 2] += 1
        else:
            piers[n // 2] += 1
        extra -= 1
    for i in range(n // 2 - 1, n // 2 - 1 - extra // 2, -1):     # pairs, from the middle outward
        bays[i] += 1
        bays[n - 1 - i] += 1
    out, pos = [], 0
    for i in range(n):
        out += [("pier", pos, piers[i]), ("bay", pos + piers[i], bays[i])]
        pos += piers[i] + bays[i]
    out.append(("pier", pos, piers[n]))
    assert pos + piers[n] == length
    return out


# ---------------------------------------------------------------- weathering (generation time; the game's processors are kit's)
NOT_FULL = ("air", "_stairs", "_slab", "_wall", "fence", "_pane", "_bars", "door", "button", "pressure_plate", "carpet",
            "sign", "banner", "torch", "lantern", "chain", "_rod", "skull", "head", "candle", "_bed", "ladder", "vine",
            "lava", "water", "fire", "jigsaw", "structure_void", "chest", "barrel", "spawner", "vault", "rail", "lever",
            "redstone", "repeater", "comparator", "scaffolding", "glass", "leaves", "web")


def full_solid(state):
    """True for a full, solid, plain block (a conservative name test: anything shaped, see-through, fluid, air or with
    a block entity is not)."""
    n = split_state(state)[0].split(":")[-1]
    return not any(k in n for k in NOT_FULL)


def _solid_ix(m, state, what):
    if isinstance(state, (int, np.integer)):
        state = m.string(state)
    if not full_solid(state):
        raise ValueError(f"weathering {what} {state!r} is not a full solid block (T5: never air, never a shape)")
    return m.idx(state)


def weather(m, ladder, seeds, radius=(2.0, 5.0), seed=0, jitter=1.0, stain=None, stain_rows=(2, 4), windows=None,
            exposed_only=True):
    """Generation-time weathering by the Westeroscraft / Conquest method (castle_research.md, 'Gradients'): damage in
    clusters round seed points, not uniform noise. Each seed gets a radius R drawn from `radius`; a cell's damage is
    1 - d / R roughened by the position hash (`jitter`), the most over all seeds; a cell whose block is a `ladder` key
    takes the variant for its damage level ({state: [light .. heavy]}). exposed_only keeps it to cells with air or
    the outside beside them (what shows; and T11 keeps natural stone off buried cells). Then a dark strip under every
    window (`windows`, default m.notes["windows"]): stain {state: dark state} on the face below the sill, 2-4 rows
    (stain_rows), its last row only the middle. Every key and output must be a full solid block - ValueError
    otherwise. Deterministic for a seed. Returns {"seeds", "weathered", "stained"}."""
    rng = random.Random(seed)
    lad = {_solid_ix(m, k, "key"): [_solid_ix(m, v, "output") for v in vs] for k, vs in ladder.items()}
    st = {_solid_ix(m, k, "key"): _solid_ix(m, v, "output") for k, v in (stain or {}).items()}
    snap = m.B.copy()
    expo = np.ones(snap.shape, bool)
    if exposed_only:
        e = snap <= AIR
        expo = np.zeros(snap.shape, bool)
        for ax in range(3):
            for sh in (1, -1):
                rolled = np.roll(e, sh, axis=ax)
                edge = [slice(None)] * 3
                edge[ax] = 0 if sh == 1 else -1
                rolled[tuple(edge)] = True                # the model's edge faces the outside
                expo |= rolled
    strength = np.zeros(snap.shape, np.float32)
    n_seeds = 0
    for sx, sy, sz in seeds:
        R = rng.uniform(*radius)
        r = int(math.ceil(R))
        x0, x1 = max(0, sx - r), min(m.W, sx + r + 1)
        y0, y1 = max(0, sy - r), min(m.H, sy + r + 1)
        z0, z1 = max(0, sz - r), min(m.D, sz + r + 1)
        if x0 >= x1 or y0 >= y1 or z0 >= z1:
            continue
        n_seeds += 1
        xs, ys, zs = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1), np.arange(z0, z1), indexing="ij")
        d = np.sqrt((xs - sx) ** 2 + (ys - sy) ** 2 + (zs - sz) ** 2)
        s = 1 - d / R + (noise_v(xs, ys, zs, seed & 0xFFFF) - 0.5) * jitter * 0.5
        sub = strength[x0:x1, y0:y1, z0:z1]
        np.maximum(sub, s.astype(np.float32), out=sub)
    weathered = 0
    for k, vs in lad.items():
        cells = (snap == k) & (strength > 0) & expo
        if not cells.any():
            continue
        lvl = np.minimum((strength[cells] * (len(vs) + 1)).astype(np.int64), len(vs))
        ok = lvl >= 1
        coords = tuple(c[ok] for c in np.nonzero(cells))
        m.B[coords] = np.array(vs, np.uint16)[lvl[ok] - 1]
        weathered += int(ok.sum())
    stained = 0
    if st:
        for win in (m.notes["windows"] if windows is None else windows):
            n = rng.randint(*stain_rows)
            cols = win["cols"]
            mid = cols[(len(cols) - 1) // 2: len(cols) // 2 + 1]
            for j in range(n):
                y = win["y0"] - 2 - j
                for a, b in (mid if j == n - 1 and len(cols) > 2 else cols):
                    if m.inside(a, b) and 0 <= y < m.H and int(snap[a, y, b]) in st:
                        m.B[a, y, b] = st[int(snap[a, y, b])]
                        stained += 1
    return {"seeds": n_seeds, "weathered": weathered, "stained": stained}


def damage_points(m, mass, rng, base_y, eave_y, n=12, windows=None):
    """Seed points for weather() where damage gathers on a mass (castle_research.md; DESIGN.md section 3): its window
    sills, its eave line, its corners and its base - n // 4 of each where there are that many. rng: random.Random.
    Returns [(x, y, z)]."""
    W, D = mass.shape
    rim = [(int(x), int(z)) for x, z in np.argwhere(ring(mass, 1))]
    corners = [(x, z) for x, z in rim if sum(not (0 <= x + dx < W and 0 <= z + dz < D) or not mass[x + dx, z + dz]
                                             for dx, dz in DIRV.values()) >= 2]
    near = dilate8(mass, 1)
    wins = [w for w in (m.notes["windows"] if windows is None else windows) if all(near[c] for c in w["cols"])]
    pools = [[(w["cols"][0][0], w["y0"] - 1, w["cols"][0][1]) for w in wins],
             [(x, eave_y, z) for x, z in rim],
             [(x, rng.randint(base_y, eave_y), z) for x, z in corners],
             [(x, base_y + rng.randint(0, 2), z) for x, z in rim]]
    each = max(1, n // 4)
    out = []
    for pool in pools:
        if pool:
            out += rng.sample(pool, min(each, len(pool)))
    return out
