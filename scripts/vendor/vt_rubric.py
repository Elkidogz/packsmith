"""The architecture rubric scorer (references/architecture_rubric.json).

The build's gates prove a building WORKS (walkable, lit, roofed, fits its slot). Nothing proved it is GOOD, so plain
boxes passed as done. This scores every building template the build holds before it writes (house pieces, landmarks,
modular shells composed with their roofs and facade strips; roads, decor, farms, wells, piers and footings skipped)
against each rubric rule it can measure from the voxel model, and the street templates against ENV_02.

    score = sum(weight of satisfied rules) / sum(weight of applicable rules) * 100      (pass >= 85)

A rule is N/A only when it cannot apply (the ROOF rules on an unroofed piece; ENV_02 on a building); a rule whose
condition never arises (no glass pane to frame, no plane over 7x7) is satisfied. A modular shell is scored once per
roof style of its footprint (facade slots filled in turn from the strip pool, its empty element included) and reports
the mean; a rule is failed when it fails in more than half of those copies.

Processor swaps happen at placement, so TEX_01 / TEX_03 count the template's own processor list: each rule a -> b
with probability p (chained in list order, first match wins, as minecraft:rule does), and a "low" rule's
axis_aligned_linear_pos ramp (chance 1 at piece y 0 to 0 at y 7).

Block lightness (CIE L*) comes from a block colour table (the block_colours setting: the mean
of every face colour of a block's first model); a block it lacks gets L* 50.

Used two ways: build.py calls report() before it writes (a REPORT unless --rubric-gate), and
    python -I -X utf8 vt_rubric.py --dump dump.pkl [--report OUT.json] [--only NAME] [--rules]
re-scores the subjects a build saved with VT_RUBRIC_DUMP=<path>, without building.
"""
import collections
import json
import math
import pathlib
import pickle
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve()
RUBRIC_PATH = HERE.parents[2] / "references" / "architecture_rubric.json"
COLOUR_LIB = None        # rubric_score sets it
OMIT, AIR = 0, 1
FL, WALK = 1, 2
DIRS = {"east": (1, 0), "south": (0, 1), "west": (-1, 0), "north": (0, -1)}
DEFAULT_REPORT = "rubric_report.json"

# what the scorer skips: not buildings (the brief: roads, decor props, footings, ships)
SKIP_KINDS = {"decor", "farm", "well", "pier", "dock", "lanes", "ship", "road", "footing", "support", "plaza",
              "garden", "field", "pen", "stall", "boat", "raft", "bridge", "wall", "statue", "fountain"}
TOWER_KINDS = ("tower", "drum", "silo", "spire", "minaret", "observatory", "lighthouse", "belfry", "turret", "keep")

_SHAPE_SUF = ("_wall_hanging_sign", "_hanging_sign", "_wall_sign", "_sign", "_pressure_plate", "_fence_gate", "_trapdoor",
              "_stairs", "_slab", "_fence", "_wall", "_door", "_button")
_FAM_PRE = ("waxed_", "mossy_", "cracked_", "chiseled_", "polished_", "smooth_", "cut_", "stripped_", "exposed_",
            "weathered_", "oxidized_", "infested_", "cobbled_")
_ACCENT = ("lantern", "chain", "copper", "leaves", "vine", "banner", "flower", "potted", "candle", "glowstone", "froglight",
           "shroomlight", "sea_lantern", "bell", "azalea", "lichen", "torch", "campfire", "lightning_rod", "end_rod",
           "amethyst", "gold_block", "sign", "bush", "fern", "short_grass", "tall_grass", "moss_carpet", "decorated_pot",
           "rose", "tulip", "dandelion", "poppy", "allium", "orchid", "lily", "daisy", "bluet", "cornflower", "berry",
           "petals", "wildflowers", "head", "skull", "pumpkin", "lapis", "emerald", "diamond", "crying_obsidian")
_TRIM_SUB = ("_stairs", "_slab", "_wall", "_fence", "_trapdoor", "_door", "_button", "_log", "_wood", "_stem", "_hyphae",
             "pillar", "iron_bars", "_bars", "chiseled_", "_rod")
_DAMP = ("mossy_", "mud", "moss_block", "moss_carpet", "muddy_", "wet_", "mangrove_roots", "pale_moss")
_STONEY = ("brick", "stone", "cobble", "deepslate", "tuff", "blackstone", "sandstone", "andesite", "granite", "diorite",
           "prismarine", "quartz", "basalt", "purpur", "calcite", "tile", "nether_brick", "end_stone")
_OPEN = ("_carpet", "ladder", "lichen", "lantern", "chain", "torch", "short_grass", "tall_grass", "fern", "flower",
         "bush", "vine", "snow", "button", "lever", "rail", "_sign", "banner", "petals", "wildflowers", "rose", "tulip",
         "dandelion", "poppy", "allium", "orchid", "daisy", "bluet", "cornflower", "lily_of", "sapling", "dead_bush",
         "leaf_litter", "cobweb", "string", "tripwire", "redstone_wire", "glow_berries", "cave_vines", "pressure_plate")
_THIN = ("_stairs", "_slab", "_fence", "_wall", "_pane", "_door", "_bed", "_carpet", "lantern", "_chain", "_trapdoor",
         "campfire", "bell", "lichen", "cauldron", "anvil", "grindstone", "brewing_stand", "lectern", "_gate", "_banner",
         "candle", "rod", "farmland", "water", "wheat", "carrots", "potatoes", "beetroots", "composter", "jigsaw",
         "stonecutter", "pumpkin", "ladder", "flower_pot", "_button", "_shelf")   # engine._THIN (engine.full's test)
TORCHES = {"torch", "wall_torch", "soul_torch", "soul_wall_torch"}


# ------------------------------------------------------------------ colour
def _srgb_lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lab_l(rgb):
    """CIE L* (0..100) of an sRGB colour."""
    y = 0.2126 * _srgb_lin(rgb[0]) + 0.7152 * _srgb_lin(rgb[1]) + 0.0722 * _srgb_lin(rgb[2])
    return 116 * y ** (1 / 3) - 16 if y > 0.008856 else 903.3 * y


def hue_sat(rgb):
    r, g, b = (v / 255.0 for v in rgb)
    mx, mn = max(r, g, b), min(r, g, b)
    if mx == mn:
        return 0.0, 0.0
    d = mx - mn
    if mx == r:
        h = ((g - b) / d) % 6
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    return 60 * h, d / mx


_COLOURS = None


def colours():
    """{block name without namespace: (L*, hue, saturation)} from the block colour table."""
    global _COLOURS
    if _COLOURS is not None:
        return _COLOURS
    out = {}
    try:
        lib = json.loads(pathlib.Path(COLOUR_LIB).read_text(encoding="utf-8"))
        geoms = lib["geoms"]
        for name, (_kind, variants) in lib["blocks"].items():
            g = None
            for _props, gid in variants:
                g = geoms.get(gid)
                if g:
                    break
            if not g:
                continue
            cols = [f for el in g[0] for f in (el[1] or []) if f and len(f) >= 3 and (len(f) < 4 or f[3] > 0)]
            if not cols:
                continue
            m = [sum(c[k] for c in cols) / len(cols) for k in range(3)]
            h, s = hue_sat(m)
            out[name.split(":", 1)[1]] = (lab_l(m), h, s)
    except (OSError, ValueError, KeyError, TypeError):
        out = {}
    _COLOURS = out
    return out


# ------------------------------------------------------------------ names
def material(n):
    """A block's material: its shape suffix dropped and the plural folded (stone_brick_stairs and stone_bricks ->
    stone_brick; oak_stairs and oak_planks -> oak); weathering prefixes (mossy_, cracked_) kept."""
    if n.startswith("waxed_"):
        n = n[6:]
    for s in _SHAPE_SUF:
        if n.endswith(s):
            n = n[:-len(s)]
            break
    if n.endswith("_planks"):
        n = n[:-7]
    elif n.endswith(("bricks", "tiles")):
        n = n[:-1]
    elif n.endswith("_block") and n not in ("hay_block", "moss_block", "snow_block"):
        n = n[:-6]
    elif n.endswith("_wood"):
        n = n[:-5] + "_log"
    return n


def family(n):
    """A block's family for the palette count: its material with the weathering / finish prefixes dropped and logs
    folded into their tree (mossy_stone_bricks, cracked_stone_brick_stairs -> stone_brick; stripped_oak_log -> oak)."""
    m = material(n)
    changed = True
    while changed:
        changed = False
        for p in _FAM_PRE:
            if m.startswith(p) and len(m) > len(p):
                m, changed = m[len(p):], True
    for s in ("_log", "_stem", "_hyphae"):
        if m.endswith(s):
            m = m[:-len(s)]
    return m


class Tables:
    """Per palette id lookups (built once from the engine's palette entries)."""

    def __init__(self, entries):
        cols = colours()
        n = len(entries) + 1
        self.n = n
        self.name = [""] * n
        self.props = [{}] * n
        for i, e in enumerate(entries):
            if i > AIR and e:
                self.name[i] = e[0].split(":", 1)[1]
                self.props[i] = dict(e[1])
        nm = self.name
        z = lambda: np.zeros(n, bool)                       # noqa: E731
        self.empty, self.open, self.glass, self.door, self.trap = z(), z(), z(), z(), z()
        self.stair, self.slab, self.wallb, self.full, self.torch = z(), z(), z(), z(), z()
        self.accent, self.trim, self.damp, self.stoney, self.log = z(), z(), z(), z(), z()
        self.slab_bottom, self.stair_bottom, self.fence = z(), z(), z()
        self.L = np.full(n, 50.0)
        self.H = np.zeros(n)
        self.S = np.zeros(n)
        self.mat, self.fam = [""] * n, [""] * n
        mats, fams = {}, {}
        self.mat_id = np.zeros(n, np.int32)
        self.fam_id = np.zeros(n, np.int32)
        for i in range(n):
            if i <= AIR or not nm[i]:
                self.empty[i] = self.open[i] = True
                continue
            b, pr = nm[i], self.props[i]
            if b in ("air", "cave_air", "void_air", "structure_void", "jigsaw"):
                self.empty[i] = self.open[i] = True
                continue
            self.glass[i] = "glass" in b
            self.door[i] = b.endswith("_door")
            self.trap[i] = b.endswith("_trapdoor")
            self.stair[i] = b.endswith("_stairs")
            self.slab[i] = b.endswith("_slab")
            self.wallb[i] = b.endswith("_wall")
            self.fence[i] = b.endswith(("_fence", "_fence_gate"))
            self.slab_bottom[i] = self.slab[i] and pr.get("type") == "bottom"
            self.stair_bottom[i] = self.stair[i] and pr.get("half", "bottom") == "bottom"
            self.full[i] = not any(t in b for t in _THIN) and "glass" not in b
            self.torch[i] = b in TORCHES
            self.open[i] = any(t in b for t in _OPEN) and not self.door[i]
            self.accent[i] = any(t in b for t in _ACCENT)
            self.trim[i] = any(t in b for t in _TRIM_SUB)
            self.log[i] = b.endswith(("_log", "_wood", "_stem", "_hyphae")) or "pillar" in b
            self.damp[i] = any(b.startswith(t) or b == t.rstrip("_") for t in _DAMP) or b in ("mud", "packed_mud")
            m = material(b)
            f = family(b)
            self.mat[i], self.fam[i] = m, f
            self.mat_id[i] = mats.setdefault(m, len(mats) + 1)
            self.fam_id[i] = fams.setdefault(f, len(fams) + 1)
            self.stoney[i] = any(t in m for t in _STONEY) and not self.log[i]
            c = cols.get(b) or cols.get(m) or cols.get(m + "s")
            if c:
                self.L[i], self.H[i], self.S[i] = c
        self.mats = {v: k for k, v in mats.items()}

    def lid(self, name):
        """L* of a block named without namespace (for processor outputs)."""
        c = colours().get(name)
        return c[0] if c else 50.0


# ------------------------------------------------------------------ geometry helpers
def perimeter(mask):
    pad = np.pad(mask, 1)
    return mask & ~(pad[2:, 1:-1] & pad[:-2, 1:-1] & pad[1:-1, 2:] & pad[1:-1, :-2])


def dilate(mask):
    pad = np.pad(mask, 1)
    out = mask.copy()
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            out |= pad[1 + dx:1 + dx + mask.shape[0], 1 + dz:1 + dz + mask.shape[1]]
    return out


def exterior_air(M, T):
    """Cells of open air reachable from outside the template's box (sides and top, rows WALK and up)."""
    op = T.open[M].copy()
    op[:, :WALK, :] = False
    ext = np.zeros_like(op)
    ext[0], ext[-1] = op[0], op[-1]
    ext[:, :, 0] |= op[:, :, 0]
    ext[:, :, -1] |= op[:, :, -1]
    ext[:, -1, :] |= op[:, -1, :]
    while True:
        n = ext.copy()
        n[1:] |= ext[:-1]
        n[:-1] |= ext[1:]
        n[:, 1:] |= ext[:, :-1]
        n[:, :-1] |= ext[:, 1:]
        n[:, :, 1:] |= ext[:, :, :-1]
        n[:, :, :-1] |= ext[:, :, 1:]
        n &= op
        if (n == ext).all():
            return ext
        ext = n


def exposed_cells(M, T, ext):
    """Non-empty cells (rows FL and up) with a face on exterior air."""
    nb = np.zeros_like(ext)
    nb[1:] |= ext[:-1]
    nb[:-1] |= ext[1:]
    nb[:, 1:] |= ext[:, :-1]
    nb[:, :-1] |= ext[:, 1:]
    nb[:, :, 1:] |= ext[:, :, :-1]
    nb[:, :, :-1] |= ext[:, :, 1:]
    out = nb & ~T.empty[M]
    out[:, :FL, :] = False
    return out


def runs(values):
    """Contiguous integer runs of a sorted list: [(start, end)]."""
    out = []
    for v in values:
        if out and v == out[-1][1] + 1:
            out[-1][1] = v
        else:
            out.append([v, v])
    return [tuple(r) for r in out]


def proc_chance(rules, name, y):
    """The chance a block `name` at piece row y is swapped by the processor list (minecraft:rule: first match wins),
    and {output: chance}."""
    left, outs = 1.0, {}
    for r in rules:
        a, p, b = r[0], float(r[1]), r[2]
        if a != name:
            continue
        ch = p
        if len(r) > 3 and r[3] == "low":
            ch *= max(0.0, 1.0 - y / 7.0)
        got = left * ch
        if got > 0:
            outs[b] = outs.get(b, 0.0) + got
            left -= got
    return 1.0 - left, outs


def is_low(rules, name, out):
    return any(r[0] == name and r[2] == out and len(r) > 3 and r[3] == "low" for r in rules)


# ------------------------------------------------------------------ subjects
class Subject:
    """One building copy to score: its cells M (palette ids), part (0 own, 1 roof module, 2 facade strip), its walls'
    footprint, the roof row, the support columns and the processor rules of each part."""

    def __init__(self, faction, name, kind, M, foot, yb, roofed, supports, rules, part=None, variant="", modular=False,
                 on_wall=False, footed=False):
        self.faction, self.name, self.kind, self.M, self.foot = faction, name, kind, M, foot
        self.footed = footed      # grounded by the build's footings (opt-in: h.rubric_footings)
        self.yb, self.roofed, self.supports, self.rules = int(yb), bool(roofed), [tuple(s) for s in supports], rules
        self.part = part if part is not None else np.zeros(M.shape, np.uint8)
        self.variant, self.modular, self.on_wall = variant, modular, on_wall


def _facade_cells(s):
    dx, dz = DIRS[s["out"]]
    mx, mz = s["x"] + dx, s["z"] + dz
    r = s["width"] // 2
    return [(mx + t * abs(dz), mz + t * abs(dx)) for t in range(-r, r + 1)]


def compose(h, roofs, facades):
    """The copies of a modular shell to score: one per roof style of its footprint, with its facade slots filled from
    the strip pool in turn (slot i of copy v takes member (i + v) mod (strips + 1); the last is the pool's empty
    element). Returns [(label, M, part)]."""
    M0 = h.M
    X, Y, Z = M0.shape
    rl = roofs.get(h.roof_slot["footprint"], []) if h.roof_slot else []
    nv = max(1, len(rl))
    out = []
    for v in range(nv):
        M = M0.copy()
        part = np.zeros(M.shape, np.uint8)
        label = []
        if rl:
            T, _j = rl[v]
            ay = h.roof_slot["y"] + 1
            for x, y, z in np.argwhere(T != OMIT):
                yy = ay + int(y)
                if 0 <= x < X and yy < Y and 0 <= z < Z:
                    M[x, yy, z] = T[x, y, z]
                    part[x, yy, z] = 1
            label.append(f"roof{v}")
        for i, s in enumerate(h.facade_slots):
            opts = list(facades.get(s["width"], [])) + [None]
            F = opts[(i + v) % len(opts)]
            if F is None:
                continue
            r = s["width"] // 2
            for t, (cx, cz) in zip(range(-r, r + 1), _facade_cells(s)):
                lx = t + r if s["out"] in ("north", "east") else r - t
                for ly in range(F.shape[1]):
                    b = F[lx, ly, 0]
                    if b != OMIT and 0 <= cx < X and 0 <= cz < Z and WALK + ly < Y:
                        M[cx, WALK + ly, cz] = b
                        part[cx, WALK + ly, cz] = 2
        out.append(("+".join(label) or "bare", M, part))
    return out


# ------------------------------------------------------------------ the rules
class Geo:
    """What every rule needs about one subject."""

    def __init__(self, s, T):
        self.s, self.T = s, T
        M = s.M
        self.M = M
        X, Y, Z = M.shape
        self.X, self.Y, self.Z = X, Y, Z
        foot = np.asarray(s.foot, bool)
        self.wtop = min(s.yb - 1, Y - 1)
        rows = list(range(WALK, self.wtop + 1))
        per = perimeter(foot)
        if rows and per.any():
            filled = np.mean([not T.empty[M[x, y, z]] for x, z in np.argwhere(per) for y in rows[:3]])
        else:
            filled = 0
        if filled < 0.5:                       # the plot is not the walls: take the walls from the body rows
            occ = np.zeros((X, Z), bool)
            for y in range(WALK, min(Y, WALK + 3)):
                occ |= T.full[M[:, y, :]] | T.glass[M[:, y, :]] | T.door[M[:, y, :]]
            if occ.any():
                outside = np.zeros((X + 2, Z + 2), bool)
                pad = np.pad(occ, 1)
                outside[0, :] = outside[-1, :] = True
                outside[:, 0] = outside[:, -1] = True
                outside &= ~pad
                while True:
                    n = outside.copy()
                    n[1:] |= outside[:-1]
                    n[:-1] |= outside[1:]
                    n[:, 1:] |= outside[:, :-1]
                    n[:, :-1] |= outside[:, 1:]
                    n &= ~pad
                    if (n == outside).all():
                        break
                    outside = n
                foot = ~outside[1:-1, 1:-1]
                per = perimeter(foot)
        self.foot, self.per, self.inner = foot, per, foot & ~per
        self.rows = rows
        fx, fz = np.nonzero(foot)
        self.fbox = (int(fx.min()), int(fz.min()), int(fx.max()), int(fz.max())) if fx.size else (0, 0, X - 1, Z - 1)
        self.facecols = []                     # (x, z, d): a wall column with its outside on side d
        for x, z in np.argwhere(per):
            x, z = int(x), int(z)
            for d, (dx, dz) in DIRS.items():
                q = (x + dx, z + dz)
                if not (0 <= q[0] < X and 0 <= q[1] < Z) or not foot[q]:
                    self.facecols.append((x, z, d))
        self.ext = exterior_air(M, T)
        self.exp = exposed_cells(M, T, self.ext)
        self._roof()

    def _roof(self):
        """The roof surface: per column the top-most non-empty block at or above the roof row."""
        M, T, s = self.M, self.T, self.s
        X, Y, Z = self.X, self.Y, self.Z
        top = np.full((X, Z), -1)
        nonempty = ~T.empty[M]
        for x in range(X):
            for z in range(Z):
                ys = np.nonzero(nonempty[x, :, z])[0]
                if ys.size:
                    top[x, z] = int(ys.max())
        self.top = top
        self.roofcol = (top >= s.yb) & s.roofed
        # half-block height of the top surface
        hh = np.full((X, Z), -1)
        for x, z in np.argwhere(self.roofcol):
            i = M[x, top[x, z], z]
            hh[x, z] = 2 * top[x, z] + (1 if T.slab_bottom[i] else 2)
        self.hh = hh

    def cell(self, x, y, z):
        if 0 <= x < self.X and 0 <= y < self.Y and 0 <= z < self.Z:
            return int(self.M[x, y, z])
        return OMIT


def r_prop_01(g):
    s, T = g.s, g.T
    x0, z0, x1, z1 = g.fbox
    w, d = x1 - x0 + 1, z1 - z0 + 1
    box = np.zeros_like(g.foot)
    box[x0:x1 + 1, z0:z1 + 1] = True
    rect = bool((g.foot == box).all())
    height = max(0, g.wtop - WALK + 1)                 # the walls' height (a tall roof or chimney is not a tower)
    tower = any(k in s.kind for k in TOWER_KINDS) or any(k in s.name for k in TOWER_KINDS) or \
        height >= 1.5 * max(w, d)
    if tower:
        return True, {"exempt": "tower/silo by kind or aspect", "wall_height": height, "footprint": [w, d]}
    return (not rect), {"footprint": [w, d], "single_rectangle": rect, "fill": round(float(g.foot.sum()) / (w * d), 2)}


def _outline_runs(foot):
    X, Z = foot.shape
    out = []
    for d, (dx, dz) in DIRS.items():
        cells = collections.defaultdict(list)
        for x, z in np.argwhere(foot):
            x, z = int(x), int(z)
            q = (x + dx, z + dz)
            if not (0 <= q[0] < X and 0 <= q[1] < Z) or not foot[q]:
                if dz:
                    cells[z].append(x)
                else:
                    cells[x].append(z)
        for _k, vs in cells.items():
            for a, b in runs(sorted(vs)):
                out.append(b - a + 1)
    return out


def r_prop_02(g):
    x0, z0, x1, z1 = g.fbox
    w, d = x1 - x0 + 1, z1 - z0 + 1
    fill = float(g.foot.sum()) / (w * d)
    rl = _outline_runs(g.foot)
    if fill < 0.92 and abs(w - d) <= 1 and (max(rl) if rl else 0) < 0.6 * max(w, d):
        ok = w % 2 == 1 and d % 2 == 1
        return ok, {"round": True, "diameter": [w, d]}
    main = [r for r in rl if r >= 5] or [r for r in rl if r >= 3]
    even = sorted(r for r in main if r % 2 == 0)
    return (not even), {"spans": sorted(set(main)), "even": sorted(set(even))}


def _dominant(g, counter):
    """The most common material of a zone, its framing (logs, pillars) set aside unless the zone is all frame."""
    T = g.T
    rep = {}
    for i in range(T.n):
        rep.setdefault(T.mat_id[i], i)
    body = [(n, m) for m, n in counter.items() if not T.log[rep[m]]]
    return max(body)[1] if body else counter.most_common(1)[0][0]


def r_prop_03(g):
    T, M = g.T, g.M
    found, body = collections.Counter(), collections.Counter()
    for x, z, _d in g.facecols:
        for y in range(FL, g.wtop + 1):
            i = M[x, y, z]
            if T.empty[i] or T.glass[i] or T.door[i] or T.trap[i] or T.open[i]:
                continue
            (found if y <= WALK else body)[T.mat_id[i]] += 1
    if not found or not body:
        return False, {"why": "no foundation or body rows"}
    fm, bm = _dominant(g, found), _dominant(g, body)   # the zones' materials, not their framing
    fl, bl = _mat_colour(g, fm)[0], _mat_colour(g, bm)[0]
    return fl <= bl - 4, {"foundation": f"{T.mats[fm]} L*{fl:.0f}", "body": f"{T.mats[bm]} L*{bl:.0f}"}


def r_prop_04(g):
    T, M = g.T, g.M
    per_storey = collections.defaultdict(list)
    ceil_y = collections.defaultdict(list)
    for x, z in np.argwhere(g.inner):
        x, z = int(x), int(z)
        col = M[x, :, z]
        y, k = WALK, 0
        while y < g.Y and k < 6:
            if T.full[col[y - 1]] or T.slab[col[y - 1]] or T.stair[col[y - 1]] or T.trap[col[y - 1]]:
                yy = y
                while yy < g.Y and not (T.full[col[yy]] or T.slab[col[yy]] or T.stair[col[yy]]):
                    yy += 1
                if yy >= g.Y:
                    break                              # open to the sky: no ceiling
                c = yy - y
                if c >= 2 and (y - 1) < g.s.yb:
                    per_storey[k].append(c)
                    ceil_y[k].append(yy)
                    k += 1
                y = yy + 1
            else:
                y += 1
    if not per_storey:
        return True, {"why": "no interior storey"}
    det, ok = {}, True
    for k in sorted(per_storey):
        if len(per_storey[k]) < 0.25 * max(1, int(g.inner.sum())) and k > 0:
            continue
        c = collections.Counter(per_storey[k]).most_common(1)[0][0]
        cy = collections.Counter(ceil_y[k]).most_common(1)[0][0]
        vault = cy >= g.s.yb
        rafters = False
        if c >= 6 and not vault:
            for x, z in np.argwhere(g.inner):
                for yy in (cy - 2, cy - 1):
                    i = M[int(x), yy, int(z)]
                    if T.log[i] or T.fence[i] or T.slab[i] or T.stair[i] or T.trap[i]:
                        rafters = True
        good = 4 <= c <= 5 or (c >= 6 and (vault or rafters))
        det[f"storey{k + 1}"] = c if good else f"{c} (want 4-5)"
        ok &= good
    return ok, det


def _face_groups(g):
    by = collections.defaultdict(list)
    for x, z, d in g.facecols:
        by[d].append((x, z))
    return by


def _is_corner(g, x, z, d):
    dx, dz = DIRS[d]
    for e, (ex, ez) in DIRS.items():
        if (ex, ez) in ((dx, dz), (-dx, -dz)):
            continue
        q = (x + ex, z + ez)
        if not (0 <= q[0] < g.X and 0 <= q[1] < g.Z) or not g.foot[q]:
            return True
    return False


def _plane(g, x, y, z, d):
    """Depth plane of a wall cell seen from side d: +1 something solid in front, 0 the wall, -1 recessed, None glass /
    door / empty all through."""
    T, M = g.T, g.M
    dx, dz = DIRS[d]
    f = g.cell(x + dx, y, z + dz)
    if not T.empty[f] and not T.open[f] and not T.glass[f]:
        return 1
    i = M[x, y, z]
    if T.glass[i] or T.door[i]:
        return None
    if not T.empty[i] and not T.open[i]:
        return 0
    b = g.cell(x - dx, y, z - dz)
    return -1 if not T.empty[b] and not T.glass[b] else None


def r_depth_01(g):
    T, M = g.T, g.M
    faces = _face_groups(g)
    det, npass, nfaces = {}, 0, 0
    for d, cols in sorted(faces.items()):
        if len(cols) < 3 or not g.rows:
            continue
        nfaces += 1
        frame, infill = [], []
        for x, z in cols:
            ps = [p for p in (_plane(g, x, y, z, d) for y in g.rows) if p is not None]
            if not ps:
                continue
            mean = sum(ps) / len(ps)
            logs = sum(1 for y in g.rows if T.log[M[x, y, z]]) >= 0.6 * len(g.rows)
            (frame if _is_corner(g, x, z, d) or logs else infill).append(mean)
        if not frame or not infill:
            det[d] = "no frame columns"
            continue
        fm, im = float(np.mean(frame)), float(np.median(infill))
        ok = fm >= im + 0.5
        det[d] = f"frame {fm:+.1f} infill {im:+.1f}"
        npass += ok
    if not nfaces:
        return False, {"why": "no wall faces"}
    return npass >= 0.75 * nfaces, {"faces_pass": f"{npass}/{nfaces}", **det}


def r_depth_02(g):
    T = g.T
    wins, framed = 0, 0
    bad = []
    for x, z, d in g.facecols:
        dx, dz = DIRS[d]
        ax, az = abs(dz), abs(dx)
        gl = [y for y in range(WALK, g.wtop + 1) if T.glass[g.M[x, y, z]]]
        for y0, y1 in runs(gl):
            if not any(g.ext[x + dx, y, z + dz] if 0 <= x + dx < g.X and 0 <= z + dz < g.Z else True
                       for y in range(y0, y1 + 1)):
                continue                                         # not on the outside
            wins += 1
            shut = any(T.trap[g.cell(x + t * ax + o * dx, y, z + t * az + o * dz)]
                       for t in (-1, 1) for o in (0, 1) for y in range(y0, y1 + 1))
            # sill: a slab / stair / trapdoor in front of the row below the pane, or a stair / slab in the wall there
            sill = any(T.slab[i] or T.stair[i] or T.trap[i] for i in (g.cell(x + dx, y0 - 1, z + dz),)) or \
                any(T.slab[i] or T.stair[i] for i in (g.cell(x, y0 - 1, z),))
            # lintel: the same above the top pane
            lint = any(T.slab[i] or T.stair[i] or T.trap[i] for i in (g.cell(x + dx, y1 + 1, z + dz),)) or \
                any(T.slab[i] or T.stair[i] or T.trap[i] for i in (g.cell(x, y1 + 1, z),))
            if shut + sill + lint >= 2:
                framed += 1
            elif len(bad) < 3:
                bad.append([x, y0, z, d])
    if not wins:
        return True, {"why": "no exterior glass"}
    return framed == wins, {"framed": f"{framed}/{wins}", "e.g. unframed": bad}


def r_depth_03(g):
    s = g.s
    # the build's FOOTINGS (layouts.footings: every bottom-row outline cell carried down to the ground by a column of its
    # own base block - no support columns, so DEPTH_03's support-spacing test cannot apply) passes when that
    # outline is solid all round (nothing floats); opt-in, so every other piece scores exactly as before
    if getattr(s, "footed", False):
        T = g.T
        row = s.M[:, 0, :]
        solid = (row != OMIT) & (row != AIR)
        per = perimeter(solid)
        bare = int((per & ~solid).sum())
        n = int(per.sum())
        return n > 0 and bare == 0, {"footings": f"{n} outline cells carried to the ground by the build's footings"}
    deck = s.M[:, 0, :] != OMIT
    for sx, sz in s.supports:
        if 0 <= sx < g.X and 0 <= sz < g.Z:
            deck[sx, sz] = True
    per = [(int(x), int(z)) for x, z in np.argwhere(perimeter(deck))]
    if not per:
        return True, {"why": "no deck"}
    if not s.supports:
        return False, {"supports": 0, "perimeter": len(per)}
    far = max(min(max(abs(x - a), abs(z - b)) for a, b in s.supports) for x, z in per)
    near = sum(1 for x, z in per if min(max(abs(x - a), abs(z - b)) for a, b in s.supports) <= 2)
    return far <= 2, {"supports": len(s.supports), "perimeter": len(per), "within_2": f"{near}/{len(per)}",
                      "max_gap_dist": far}


def r_depth_04(g):
    T = g.T
    faces = _face_groups(g)
    ends, braced = 0, 0
    if not g.rows:
        return True, {"why": "no wall rows"}
    for d, cols in faces.items():
        dx, dz = DIRS[d]
        line = collections.defaultdict(list)
        for x, z in cols:
            if dz:
                line[z].append(x)
            else:
                line[x].append(z)
        for k, vs in line.items():
            for a, b in runs(sorted(vs)):
                if b - a + 1 < 5:
                    continue
                for e, sgn in ((a, 1), (b, -1)):
                    ends += 1
                    hit = False
                    for off in (1, 2):
                        u = e + sgn * off
                        x, z = (u, k) if dz else (k, u)
                        for y in (g.wtop - 1, g.wtop, g.wtop + 1):
                            for o in (0, 1):
                                i = g.cell(x + o * dx, y, z + o * dz)
                                if T.stair[i] and T.props[i].get("half") == "top" or (T.slab[i] and o == 1):
                                    hit = True
                    braced += hit
    if not ends:
        return True, {"why": "no span of 5+"}
    return braced >= 0.75 * ends, {"braced_corners": f"{braced}/{ends}"}


def r_roof_01(g):
    if not g.roofcol.any():
        return False, {"why": "no roof above the walls"}
    rx, rz = np.nonzero(g.roofcol)
    x0, z0, x1, z1 = g.fbox
    oh = {"west": x0 - int(rx.min()), "east": int(rx.max()) - x1, "north": z0 - int(rz.min()), "south": int(rz.max()) - z1}
    return min(oh.values()) >= 1, {"overhang": oh}


def _roof_material(g):
    T, M = g.T, g.M
    c = collections.Counter()
    for x, z in np.argwhere(g.roofcol):
        i = M[x, g.top[x, z], z]
        if T.stair[i] or T.slab[i] or T.full[i]:
            c[T.mat_id[i]] += 1
    return c


def _wall_material(g):
    T, M = g.T, g.M
    c = collections.Counter()
    for x, z, _d in g.facecols:
        for y in g.rows:
            i = M[x, y, z]
            if not (T.empty[i] or T.glass[i] or T.door[i] or T.open[i] or T.trap[i]):
                c[T.mat_id[i]] += 1
    return c


def _mat_colour(g, mid):
    T = g.T
    ids = [i for i in range(T.n) if T.mat_id[i] == mid and T.full[i]] or [i for i in range(T.n) if T.mat_id[i] == mid]
    i = ids[0]
    return T.L[i], T.H[i], T.S[i]


def r_roof_02(g):
    rc, wc = _roof_material(g), _wall_material(g)
    if not rc or not wc:
        return False, {"why": "no roof or wall surface"}
    rm, wm = rc.most_common(1)[0][0], _dominant(g, wc)
    lr, hr, sr = _mat_colour(g, rm)
    lw, hw, sw = _mat_colour(g, wm)
    dh = min(abs(hr - hw), 360 - abs(hr - hw)) if min(sr, sw) >= 0.15 else 0
    ok = rm != wm and (abs(lr - lw) >= 8 or dh >= 30)
    return ok, {"roof": g.T.mats[rm], "wall": g.T.mats[wm], "dL": round(abs(lr - lw), 1), "dhue": round(dh)}


def r_roof_03(g):
    hh, rc = g.hh, g.roofcol
    if not rc.any():
        return False, {"why": "no roof"}
    x0, z0, x1, z1 = g.fbox
    steps = collections.Counter()
    X, Z = hh.shape
    for x, z in np.argwhere(rc):
        x, z = int(x), int(z)
        for dx, dz in ((1, 0), (0, 1)):
            q = (x + dx, z + dz)
            if q[0] >= X or q[1] >= Z or not rc[q]:
                continue
            if not (x0 <= x <= x1 and z0 <= z <= z1 and x0 <= q[0] <= x1 and z0 <= q[1] <= z1):
                continue                                   # the eave ring (kicks and bell-casts) is trim, not pitch
            dd = abs(int(hh[x, z]) - int(hh[q]))
            if 0 < dd <= 8:
                steps[dd] += 1
    if not steps:
        return True, {"pitch": "flat"}
    top, n = steps.most_common(1)[0]
    share = n / sum(steps.values())
    pitch = {1: "1:2 slab", 2: "1:1", 4: "2:1", 3: "3:2", 6: "3:1"}.get(top, f"{top / 2:g}:1")
    return share >= 0.6, {"pitch": pitch, "share": round(share, 2), "steps": dict(sorted(steps.items()))}


def r_roof_04(g):
    T, M = g.T, g.M
    rc = g.roofcol
    if not rc.any():
        return False, {"why": "no roof"}
    face = {}
    for x, z in np.argwhere(rc):
        i = M[x, g.top[x, z], z]
        if T.stair[i] and T.stair_bottom[i]:
            face[(int(x), int(z))] = T.props[i].get("facing")
    seen, big = set(), []
    for c0, f in face.items():
        if c0 in seen:
            continue
        comp, st = [c0], [c0]
        seen.add(c0)
        while st:
            x, z = st.pop()
            for dx, dz in DIRS.values():
                q = (x + dx, z + dz)
                if q in face and q not in seen and face[q] == f:
                    seen.add(q)
                    comp.append(q)
                    st.append(q)
        xs, zs = [c[0] for c in comp], [c[1] for c in comp]
        dims = (max(xs) - min(xs) + 1, max(zs) - min(zs) + 1)
        if len(comp) > 49 and min(dims) >= 7:
            big.append(dims)
    if not big:
        return True, {"why": "no roof plane over 7x7"}
    rmat = _roof_material(g)
    rm = rmat.most_common(1)[0][0] if rmat else -1
    ridge = max((int(g.top[x, z]) for x, z in np.argwhere(rc) if T.mat_id[M[x, g.top[x, z], z]] == rm), default=-1)
    chim = False
    for x, z in np.argwhere(rc):
        i = M[x, g.top[x, z], z]
        if g.top[x, z] >= ridge + 2 and (T.mat_id[i] != rm or "campfire" in T.name[i]):
            chim = True
    dormer = bool(np.any(T.glass[M[:, g.s.yb:, :]] & rc[:, None, :]))
    return chim or dormer, {"planes_over_7x7": big, "chimney_2_above_ridge": chim, "dormer": dormer}


def _surfaces(g):
    """The large surfaces: each wall face's cells (side d), and the roof surface. [(label, [(x, y, z, along, plane)])]"""
    T, M = g.T, g.M
    out = []
    for d, cols in sorted(_face_groups(g).items()):
        cells = []
        for x, z in cols:
            along, plane = (x, z) if DIRS[d][1] else (z, x)
            for y in g.rows:
                i = M[x, y, z]
                if not (T.empty[i] or T.glass[i] or T.door[i] or T.open[i] or T.trap[i]):
                    cells.append((x, y, z, along, plane))
        if len(cells) >= 20:
            out.append((d, cells))
    rc = [(int(x), int(g.top[x, z]), int(z), int(x), int(z)) for x, z in np.argwhere(g.roofcol)]
    if len(rc) >= 20:
        out.append(("roof", rc))
    return out


def _hue_ok(T, i, bh, bs):
    if T.S[i] < 0.15 and bs < 0.15:
        return True
    if min(T.S[i], bs) < 0.15:
        return False
    d = abs(T.H[i] - bh)
    return min(d, 360 - d) <= 20


def r_tex_01(g):
    T, M, s = g.T, g.M, g.s
    det, area, good = {}, 0, 0
    for lab, cells in _surfaces(g):
        mats = collections.Counter(T.mat_id[M[x, y, z]] for x, y, z, _a, _p in cells)
        base = _dominant(g, mats) if lab != "roof" else mats.most_common(1)[0][0]
        lb, bh, bs = _mat_colour(g, base)
        bfam = None
        for i in range(T.n):
            if T.mat_id[i] == base:
                bfam = T.fam_id[i]
                break
        infill, var, pvar, plow = [], set(), 0.0, 0.0
        for x, y, z, a, p in cells:
            i = M[x, y, z]
            m = T.mat_id[i]
            if m == base:
                infill.append((x, y, z))
                ch, outs = proc_chance(s.rules.get(int(s.part[x, y, z]), ()), T.name[i], y)
                pvar += ch
                plow += sum(v for o, v in outs.items() if is_low(s.rules.get(int(s.part[x, y, z]), ()), T.name[i], o))
            elif T.fam_id[i] == bfam or (T.full[i] and not T.log[i] and not T.trim[i] and abs(T.L[i] - lb) <= 8
                                         and _hue_ok(T, i, bh, bs)):
                infill.append((x, y, z))                   # a noisy variant: its family, or a like-coloured block
                var.add((a, y, p))
        n = len(infill)
        if n < 20:
            continue
        nv = len(var) + pvar
        v = nv / n
        clustered = 0.0
        if len(var) >= 4:
            q = len(var) / n
            exp_ = 1 - (1 - q) ** 4
            obs = sum(1 for (a, y, p) in var if any(c in var for c in ((a + 1, y, p), (a - 1, y, p), (a, y + 1, p),
                                                                       (a, y - 1, p)))) / len(var)
            if obs >= min(0.9, exp_ + 0.15):
                clustered += len(var)
        elif var:
            clustered += 0
        clustered += plow
        cshare = clustered / nv if nv else 0.0
        ok = 0.10 <= v <= 0.35 and cshare >= 0.5
        det[lab] = f"variants {v:.0%} (explicit {len(var)}, processor {pvar:.1f}), clustered {cshare:.0%}"
        area += n
        good += n if ok else 0
    if not area:
        return True, {"why": "no large surface"}
    return good >= 0.75 * area, det


def r_tex_02(g):
    T, M = g.T, g.M
    ids = M[g.exp]
    ids = ids[~T.glass[ids] & ~T.empty[ids]]
    if ids.size == 0:
        return False, {"why": "nothing exposed"}
    fam = collections.Counter(T.fam_id[ids].tolist())
    fams = sorted(T.fam[int(ids[np.nonzero(T.fam_id[ids] == f)[0][0]])] for f, c in fam.items() if c >= 2)
    acc = float(T.accent[ids].mean())
    trim = float((T.trim[ids] & ~T.accent[ids]).mean())
    prim = 1.0 - acc - trim
    ok = 5 <= len(fams) <= 8 and 0.45 <= prim <= 0.75 and 0.15 <= trim <= 0.45 and 0.03 <= acc <= 0.20
    return ok, {"families": len(fams), "ratio": f"{prim:.0%}/{trim:.0%}/{acc:.0%}", "list": fams[:12]}


def r_tex_03(g):
    T, M, s = g.T, g.M, g.s
    bottom, total = 0.0, 0.0
    for x, z, _d in g.facecols:
        for y in g.rows:
            i = M[x, y, z]
            if T.empty[i] or T.glass[i]:
                continue
            w = 1.0 if T.damp[i] else 0.0
            rules = s.rules.get(int(s.part[x, y, z]), ())
            for r in rules:
                if r[0] == T.name[i] and (any(r[2].startswith(t) or r[2] == t.rstrip("_") for t in _DAMP)
                                          or (len(r) > 3 and r[3] == "low")):
                    w += proc_chance([r], T.name[i], y)[0]
            total += w
            if y <= WALK + 2:
                bottom += w
    if total < 0.5:
        return False, {"why": "no damp or bottom-weighted weathering on the walls"}
    share = bottom / total
    return share > 0.7, {"bottom_3_rows": f"{share:.0%}", "weathered_cells": round(total, 1)}


def r_tex_04(g):
    T, M = g.T, g.M
    det, area, good = {}, 0, 0
    for lab, cells in _surfaces(g):
        if lab == "roof":
            continue
        mats = collections.Counter(T.mat_id[M[x, y, z]] for x, y, z, _a, _p in cells)
        base = mats.most_common(1)[0][0]
        rep = next(i for i in range(T.n) if T.mat_id[i] == base)
        if not T.stoney[rep]:
            continue
        n = mats[base]
        sub = sum(1 for x, y, z, _a, _p in cells if T.mat_id[M[x, y, z]] == base and
                  (T.stair[M[x, y, z]] or T.slab[M[x, y, z]] or T.wallb[M[x, y, z]]))
        share = sub / n if n else 0
        ok = 0.045 <= share <= 0.105
        det[lab] = f"{T.mats[base]} {share:.0%}"
        area += n
        good += n if ok else 0
    if not area:
        return True, {"why": "no stone or brick wall"}
    return good >= 0.75 * area, det


def r_env_01(g):
    T, M, s = g.T, g.M, g.s
    n = int(T.torch[M].sum())
    outs = sorted({r[2] for rs in s.rules.values() for r in rs if r[2] in TORCHES})
    return n == 0 and not outs, {"torches": n, "processor_torches": outs}


RULE_FNS = {"PROP_01": r_prop_01, "PROP_02": r_prop_02, "PROP_03": r_prop_03, "PROP_04": r_prop_04,
            "DEPTH_01": r_depth_01, "DEPTH_02": r_depth_02, "DEPTH_03": r_depth_03, "DEPTH_04": r_depth_04,
            "ROOF_01": r_roof_01, "ROOF_02": r_roof_02, "ROOF_03": r_roof_03, "ROOF_04": r_roof_04,
            "TEX_01": r_tex_01, "TEX_02": r_tex_02, "TEX_03": r_tex_03, "TEX_04": r_tex_04, "ENV_01": r_env_01}


def load_rubric(path=RUBRIC_PATH):
    d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    rules = {r["id"]: r for ph in d["execution_pipeline"] for r in ph["rules"]}
    return rules, d["self_correction_scoring"]["pass_threshold"]


def score_subject(s, T, rules):
    g = Geo(s, T)
    res = {}
    for rid, fn in RULE_FNS.items():
        if rid.startswith("ROOF_") and not s.roofed:
            res[rid] = ("na", {"why": "unroofed piece"})
            continue
        try:
            ok, det = fn(g)
        except Exception as e:                            # a scorer bug must not stop a build: report it
            ok, det = False, {"error": f"{type(e).__name__}: {e}"}
        res[rid] = ("pass" if ok else "fail", det)
    res["ENV_02"] = ("na", {"why": "a building (ENV_02 scores the streets)"})
    return res


def total(res, rules):
    app = sum(rules[r]["weight"] for r, (st, _d) in res.items() if st != "na")
    got = sum(rules[r]["weight"] for r, (st, _d) in res.items() if st == "pass")
    return 100.0 * got / app if app else 0.0


def score_template(subs, T, rules):
    """A template's copies (one, or one per roof of a shell): mean score; a rule fails when it fails in more than half
    of the copies."""
    per = [(s.variant, score_subject(s, T, rules)) for s in subs]
    scores = [total(r, rules) for _v, r in per]
    merged = {}
    for rid in rules:
        sts = [r[rid][0] for _v, r in per]
        if all(x == "na" for x in sts):
            merged[rid] = ("na", per[0][1][rid][1])
            continue
        nf = sum(1 for x in sts if x == "fail")
        st = "fail" if nf * 2 > len(sts) else "pass"
        det = dict(next((r[rid][1] for _v, r in per if r[rid][0] == st), per[0][1][rid][1]))   # a copy showing it
        if len(sts) > 1:
            det["copies_failing"] = f"{nf}/{len(sts)}"
        merged[rid] = (st, det)
    return float(np.mean(scores)), merged, {v: round(sc, 1) for (v, _r), sc in zip(per, scores)}


# ------------------------------------------------------------------ streets (ENV_02)
def score_street(B, T):
    """ENV_02 on a street template's floor row: no 1-wide straight cardinal path (a 1-wide run 5+ long), and the
    paths' median width 2-3 or more."""
    X, _Y, Z = B.shape
    pav = (B[:, FL, :] != OMIT) & ((B[:, WALK, :] == OMIT) | (B[:, WALK, :] == AIR))
    if not pav.any():
        return False, {"why": "no paving"}
    rx = np.zeros((X, Z), int)
    rz = np.zeros((X, Z), int)
    for z in range(Z):
        for a, b in runs([int(x) for x in np.nonzero(pav[:, z])[0]]):
            rx[a:b + 1, z] = b - a + 1
    for x in range(X):
        for a, b in runs([int(z) for z in np.nonzero(pav[x, :])[0]]):
            rz[x, a:b + 1] = b - a + 1
    width = np.minimum(rx, rz)[pav]
    one = ((rx == 1) & (rz >= 5) | (rz == 1) & (rx >= 5)) & pav
    share1 = float(one.sum()) / float(pav.sum())
    med = float(np.median(width))
    ok = share1 < 0.02 and med >= 2
    return ok, {"paved": int(pav.sum()), "median_width": med, "one_wide_straight": f"{share1:.1%}"}


# ------------------------------------------------------------------ build hook
def run(subjects, streets, T, report_path=None, gate=False, out=print, rubric_path=RUBRIC_PATH):
    rules, thr = load_rubric(rubric_path)
    recs = []
    for key, name, kind, subs in subjects:
        sc, merged, per = score_template(subs, T, rules)
        failed = [r for r, (st, _d) in merged.items() if st == "fail"]
        recs.append({"faction": key, "name": name, "kind": kind, "score": round(sc, 1),
                     "satisfied": [r for r, (st, _d) in merged.items() if st == "pass"], "failed": failed,
                     "na": [r for r, (st, _d) in merged.items() if st == "na"],
                     "worst": [{"rule": r, "weight": rules[r]["weight"], "name": rules[r]["name"],
                                "detail": merged[r][1]} for r in sorted(failed, key=lambda r: -rules[r]["weight"])[:3]],
                     "copies": per, "rules": {r: {"status": st, "detail": d} for r, (st, d) in merged.items()}})
    srecs = []
    for key, name, B in streets:
        ok, det = score_street(B, T)
        srecs.append({"faction": key, "name": name, "ENV_02": "pass" if ok else "fail", "detail": det})
    facs = collections.OrderedDict()
    for r in recs:
        facs.setdefault(r["faction"], []).append(r)
    summary = {}
    out(f"RUBRIC (docs/architecture_rubric.json, pass {thr}; {'GATE' if gate else 'REPORT only'}): "
        f"{len(recs)} building templates, {len(srecs)} streets")
    for key, rs in facs.items():
        mean = float(np.mean([r["score"] for r in rs]))
        below = [r for r in rs if r["score"] < thr]
        worst = sorted(rs, key=lambda r: (r["score"], r["name"]))[:5]
        st_ = [s for s in srecs if s["faction"] == key]
        summary[key] = {"mean": round(mean, 1), "templates": len(rs), "below": len(below),
                        "streets_env02_pass": f"{sum(s['ENV_02'] == 'pass' for s in st_)}/{len(st_)}",
                        "worst": [{"name": r["name"], "score": r["score"], "failed": r["failed"]} for r in worst]}
        out(f"  rubric {key:10s} mean {mean:5.1f}  {len(below):3d}/{len(rs):3d} < {thr}  streets ENV_02 "
            f"{summary[key]['streets_env02_pass']}  worst: " +
            "; ".join(f"{r['name']} {r['score']:.0f} [{','.join(r['failed'])}]" for r in worst))
    fails = collections.Counter(f for r in recs for f in r["failed"])
    out("  rubric rules failed most: " + ", ".join(f"{k} {v}/{len(recs)}" for k, v in fails.most_common()))
    rep = {"rubric": str(rubric_path), "pass_threshold": thr, "gate": gate,
           "scoring": "satisfied weight / applicable weight * 100; ENV_02 scored on streets only; ROOF_* N/A on "
                      "unroofed pieces; a shell is the mean over its roof styles (facade slots filled in turn)",
           "factions": summary, "rule_fail_counts": dict(fails.most_common()), "streets": srecs, "templates": recs}
    if report_path:
        p = pathlib.Path(report_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(rep, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)),
                     encoding="utf-8")
        out(f"  rubric report {p}")
    gate_fail = [f"{r['faction']}/{r['name']}: rubric {r['score']:.0f} < {thr} (failed {','.join(r['failed'])})"
                 for r in recs if r["score"] < thr] if gate else []
    return rep, gate_fail
