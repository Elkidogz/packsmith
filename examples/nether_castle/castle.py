"""The Nether castle's SHELL grammar (DESIGN.md section 3; contract.py binding): (plan type, seed) -> a 128 x 100 x 128
shell model and the slots placed in it, for proc/kit.py. Four plan types x two seeds = the 8 blueprints.

Passes, in CGA order (DESIGN section 3), over every part of the plan: plan -> masses -> storeys -> bays -> trim ->
roofs -> (the lake) -> decoration -> weathering -> slots. Shapes are vox's (proc/vox.py: ported ice castle primitives
plus the new vocabulary); the stair is vox.spiral (gen_fortress.py:spiral@d4d57da) turned per flight so its top step
meets the door. Connection states are left base (T6: the kit computes them); wear in the game is the kit's (T5).

Rules this grammar keeps (the kit refuses a blueprint that breaks the first four):
- every slot volume is AIR in the shell (T13): a square slot's box, a round slot's disk (rooms and caps), and nothing
  else is ever written there (checked at the end of every blueprint, not trusted);
- every slot lies inside ONE 32-tile (T3): tower centres are snapped so even the cap box (outer d + 4) fits;
- T11: no #base_stone_nether (blackstone, basalt, netherrack) and no lava-spring rock anywhere in the shell - cores and
  faces are polished blackstone (bricks), smooth / polished basalt and deepslate bricks and tiles; nether wart only on
  a ridge over roof blocks;
- the 1-cell margin is never written (every pass runs inside Model.limit); the lake's outer rim is the kit's (T14);
- pocket air only inside the massing (T14): rooms, wards up to WARD_AIR rows, wall-walks, stair wells, and the gable
  roofs' roof space (item 4), written AIR whole; cones and spires are hollow OMIT, the plinth under the paving is
  OMIT.

Rules main() holds every blueprint to: zero breaches (a path from a room to the outside except a door, breach());
every tower deck, wall-walk segment, gallery segment, gate deck, drum storey and roof space walked to from the bridge
(reach()); every wing door reached from outside (wing_doors()); no roof space open but by its door (roof_open()); the
puzzle and the maze can be neither bypassed nor skipped (t18()). The user's standing rule behind the second: "players
want to be able to crawl all around the insides of the castles to explore it. the more they can the better."

Layouts stay as the user saw them: what decorates a castle draws from a private Random (Castle.decor_rng) and
the plan-time claims for doors and stairs are made after every part is placed (wing_works), so no later part moves.

    bp, cs = blueprint("concentric", 0, pal)       # kit.Blueprint + the Castle (notes, probes, parts)
    bps = blueprints(pal)                           # all 8, in PLANS x SEEDS order
    python -I -X utf8 castle.py OUT [--only NAME ...] [--no-kit] [--no-render]
"""
from __future__ import annotations

import collections
import importlib.util
import json
import random
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "scripts"
for _p in (HERE, SCRIPTS, SCRIPTS / "vendor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import contract as C  # noqa: E402
import structure_writer as SW  # noqa: E402
from proc import kit  # noqa: E402
from proc import vox as V  # noqa: E402

TAG = "[nether_castle.castle]"
OMIT, AIR = SW.OMIT, SW.AIR
SIDE, MH, TILE, GRID = C.SIDE, C.MODEL_H, C.TILE, C.GRID
CAPS = ("cap11", "cap13", "cap15")
WF = C.WARD_FLOOR                         # 12: ward floor blocks; walking air from 13
LAVA_LO = C.LAVA_TOP - C.LAVA_DEPTH + 1   # 6: the skirt's lava rows 6..8
BASIN = LAVA_LO - 1                       # 5: the basin under the lava (and every foundation's foot)
PITCH = 6                                 # tower floor to floor: a 5-high round slot and its floor
WARD_AIR = 4                              # rows of air over a ward's paving (T14: pocket air only in the massing)
DRUM_STOREYS = 4                          # the keep drum: three storeys and the lookout under the spire
PLANS = ("concentric", "quadrangle", "long_axis", "keep_bailey")
SEEDS = (0, 1)
SPIRE = (90, 98)                          # DESIGN section 3: the keep spire's top
RATIO = (0.5, 0.7)                        # towers 0.5-0.7 x the keep, measured above the lava
CAP = {11: "cap11", 13: "cap13", 15: "cap15"}
ROOM = {11: "tower7", 13: "tower9", 15: "tower11"}

# ---------------------------------------------------------------- palette (DESIGN section 3, held to T11)
MC = "minecraft:"
LADDER_BLOCK = MC + "ladder"
PBB, CPBB, PB = MC + "polished_blackstone_bricks", MC + "cracked_polished_blackstone_bricks", MC + "polished_blackstone"
CHIS, GILD = MC + "chiseled_polished_blackstone", MC + "gilded_blackstone"
PBB_ST, PBB_SL, PB_ST, PB_SL = (MC + "polished_blackstone_brick_stairs", MC + "polished_blackstone_brick_slab",
                                MC + "polished_blackstone_stairs", MC + "polished_blackstone_slab")
PBB_WALL = MC + "polished_blackstone_brick_wall"
RNB, NB, CNB = MC + "red_nether_bricks", MC + "nether_bricks", MC + "cracked_nether_bricks"
CNB2 = MC + "chiseled_nether_bricks"
NB_ST, NB_SL, RNB_SL = MC + "nether_brick_stairs", MC + "nether_brick_slab", MC + "red_nether_brick_slab"
RNB_ST = MC + "red_nether_brick_stairs"
WART = MC + "nether_wart_block"
SB, POLB = MC + "smooth_basalt", MC + "polished_basalt[axis=y]"
DT, CDT, DB = MC + "deepslate_tiles", MC + "cracked_deepslate_tiles", MC + "deepslate_bricks"
LAVA, MAGMA, SHROOM = MC + "lava[level=0]", MC + "magma_block", MC + "shroomlight"
CRIMSON, WARPED = MC + "crimson_planks", MC + "warped_planks"
FENCE = V.fence(MC + "nether_brick_fence")
LANTERN = MC + "lantern[hanging=false,waterlogged=false]"
HANGING = MC + "lantern[hanging=true,waterlogged=false]"
BRAZIER = MC + "campfire[facing=north,lit=true,signal_fire=false,waterlogged=false]"
FINIAL = [FENCE, LANTERN]
CHAIN = MC + "iron_chain[axis=y,waterlogged=false]"
PORCH_POST = V.wall_state(PBB_WALL)
WART_SLAB = V.slab(RNB_SL)
# item 7: the shell's second palette, in the game: mix rules joined to the kit's wear in ONE rule processor (two
# lists share a position-seeded random: gilded 0 of 4096 at equal p, design review run3). The first matching rule that
# draws wins, so each rule's rate here is of the blocks the rules before it left. A wear output is never an input.
MIX_RULES = (
    (PBB, 0.05, MC + "polished_deepslate"),
    (PBB, 0.04, MC + "cobbled_deepslate"),
    (PB, 0.06, MC + "polished_deepslate"),
    (PB, 0.03, MC + "cobbled_deepslate"),
    (NB, 0.08, CNB2),
    (RNB, 0.05, CNB),
    (RNB, 0.03, CNB2),
    (DT, 0.08, MC + "chiseled_deepslate"),
    (DB, 0.08, MC + "polished_deepslate"),
)

FIELD = V.Mix([(PBB, 86), (CPBB, 7), (PB, 5), (GILD, 2)], salt=11)          # gilded 2% (DESIGN)
PLINTH = V.Mix([(PB, 50), (CPBB, 22), (SB, 18), (DT, 10)], salt=13)         # T11: no blackstone at the base
BASIN_MIX = V.Mix([(SB, 60), (PB, 40)], salt=17)
ROOF = V.Mix([(RNB, 82), (NB, 18)], salt=19)
ROOF_TILE = NB                                                               # the slope's pattern (item 2)
ROOF_BAND = V.Mix([(CNB2, 70), (NB, 30)], salt=43)
ROOF_RIB = PBB
WORN = V.Mix([(CPBB, 50), (PB, 30), (PBB, 20)], salt=47)                     # worn paths (item 6)
PAVE = V.Mix([(PB, 46), (PBB, 34), (CPBB, 12), (CHIS, 8)], salt=23)
ISLE = V.Mix([(SB, 55), (PB, 30), (DT, 15)], salt=29)
CROWN = V.Mix([(POLB, 70), (SB, 30)], salt=31)
BAND = V.Mix([(POLB, 50), (DT, 50)], salt=37)                               # "basalt and deepslate banding"
MOTTE = V.Mix([(POLB, 55), (SB, 45)], salt=41)                              # "a raised basalt motte" (T11: no basalt)
LADDER = {PBB: [CPBB, CDT], PB: [CPBB, SB], RNB: [NB, CNB], NB: [CNB]}        # weathering: full solids only (T5, T11)
STAIN = {PBB: CDT, PB: CDT, CPBB: CDT}
RENDER_COL = {MC + "cracked_deepslate_tiles": (58, 58, 62), MC + "campfire": (255, 150, 50),
              MC + "nether_brick_fence": (88, 42, 52), MC + "chest": (150, 100, 40)}

OPP = V.OPP
DIRV = V.DIRV


def _load_reach():
    """The vendored ice castle reach check (vendor/ice/check_reach.py, T16); its main() is guarded, so check() loads."""
    spec = importlib.util.spec_from_file_location("ice_check_reach", SCRIPTS / "vendor" / "ice" / "check_reach.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- geometry
def cap_half(d):
    return (d + 4) // 2


def snap(v, d):
    """The column nearest v where a d-wide tower's cap box (d + 4 wide, centred) lies inside ONE tile (T3)."""
    h = cap_half(d)
    best = None
    for a in range(GRID):
        c = min(max(int(v), a * TILE + h), a * TILE + TILE - 1 - h)
        if best is None or abs(c - v) < abs(best - v):
            best = c
    return best


def in_tile(lo, hi):
    """lo, hi: (x, z) inclusive corners -> True when both lie in one tile."""
    return lo[0] // TILE == hi[0] // TILE and lo[1] // TILE == hi[1] // TILE


def seg_dist(X, Z, a, b):
    ax, az = a
    bx, bz = b
    dx, dz = bx - ax, bz - az
    L2 = dx * dx + dz * dz
    t = np.clip(((X - ax) * dx + (Z - az) * dz) / L2, 0, 1) if L2 else 0.0
    return np.hypot(X - (ax + t * dx), Z - (az + t * dz))


def in_poly(X, Z, pts):
    inside = np.zeros(X.shape, bool)
    for i in range(len(pts)):
        (x1, z1), (x2, z2) = pts[i], pts[(i + 1) % len(pts)]
        if z1 == z2:
            continue
        cross = (z1 > Z) != (z2 > Z)
        xi = x1 + (Z - z1) * (x2 - x1) / (z2 - z1)
        inside ^= cross & (X < xi)
    return inside


def nb4(mask):
    """Cells 4-adjacent to the mask (the mask itself excluded)."""
    out = np.zeros_like(mask)
    out[1:, :] |= mask[:-1, :]
    out[:-1, :] |= mask[1:, :]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out & ~mask


def talus(m, mass, y0, mat, rows=6, width=2):
    """vox.talus (gen_fortress.py:talus@d4d57da) kept off the model's 1-cell margin: a battered base that reaches the
    model's edge (a causeway) stops one cell short of it (T14)."""
    inner = np.zeros(mass.shape, bool)
    inner[2:-2, 2:-2] = True
    for k in range(rows):
        w_ = width - (k * (width + 1)) // rows
        if w_ > 0:
            m.layer(y0 + k, V.dilate(mass, w_) & ~mass & inner, mat, where="empty")


def tan(face):
    (tx, tz), _ = V._tan(face)
    return tx, tz


def turn(d, q):
    for _ in range(q % 4):
        d = {"north": "east", "east": "south", "south": "west", "west": "north"}[d]
    return d


def rot(dx, dz, q):
    """q quarter turns clockwise seen from above (north -> east)."""
    for _ in range(q % 4):
        dx, dz = -dz, dx
    return dx, dz


# ---------------------------------------------------------------- the stair: vox.spiral turned per flight
LANE = [(2, -1), (2, 0), (2, 1), (2, 2), (1, 2), (0, 2), (-1, 2), (-2, 2), (-2, 1), (-2, 0), (-2, -1), (-2, -2),
        (-1, -2), (0, -2), (1, -2), (2, -2)]           # vox.spiral's outer lane (ring 2), in its order
MID = {"east": 1, "south": 5, "west": 9, "north": 13}  # the lane cells in the middle of each side


def flight_plan(rise):
    """(K, D): a spiral flight rising `rise` blocks has steps 0..K on LANE[k % 16]; D is the mid-side lane its top meets
    (the top step itself when K = 1 mod 4, else two lanes on, over a landing)."""
    K = 2 * rise - 1
    return K, (K % 16 if K % 4 == 1 else (K + 2) % 16)


def flight(m, cx, cz, f_lo, f_hi, door, newel=PB, head=False, start=None):
    """A spiral flight in the 5 x 5 well at (cx, cz) from the floor at row f_lo to the floor at row f_hi (vox.spiral, the
    ice castle's half-slab stair), turned by quarter turns so its top arrives at the `door` side, with a landing floor at
    f_hi from the top step round to the end of its turn. The well is AIR from f_lo + 1 to f_hi + 2. Returns the flight's
    plan {K, D, q, fails, lanes} (lanes: pre-turn lane index -> world (x, z)).
    an earlier version: head - the top of the stair, no flight goes on from here: the inner lane is floored behind the landing as
    well, so the stairhead has no pit in it. start - the first row written: the flight continues one already built
    below it, whose top rows it must not clear."""
    K, D = flight_plan(f_hi - f_lo)
    q = ((MID[door] - D) // 4) % 4
    sub = V.Model((5, f_hi + 4, 5), m.pal)
    fails = V.spiral(sub, 2, 2, f_lo + 1, f_hi, PBB_SL, PBB_ST, newel)
    for sx in range(5):
        for sz in range(5):
            dx, dz = rot(sx - 2, sz - 2, q)
            for y in range(f_lo + 1 if start is None else start, f_hi + 3):
                i = int(sub.B[sx, y, sz])
                if i == OMIT:
                    continue
                name, props = m.pal.entry(i)
                if "facing" in props:
                    props["facing"] = turn(props["facing"], q)
                    i = m.pal.state(name, **props)
                m.put(cx + dx, y, cz + dz, i)
    lanes = {k: (cx + rot(*LANE[k], q)[0], cz + rot(*LANE[k], q)[1]) for k in range(16)}
    end = 16 * ((K + 1 + 15) // 16)                     # the end of the turn that holds the top step
    land = [(k % 16) for k in range(K + 1, end)] if (K + 1) % 16 else []
    if D < K % 16:
        land += list(range(0, D + 1))
    for k in land:
        x, z = lanes[k]
        if m.get(x, f_hi, z) <= AIR:
            m.put(x, f_hi, z, PB)
    if head:
        for k in land + [D]:
            ix, iz = max(-1, min(1, LANE[k][0])), max(-1, min(1, LANE[k][1]))   # the inner lane beside that step
            x, z = cx + rot(ix, iz, q)[0], cz + rot(ix, iz, q)[1]
            if m.get(x, f_hi, z) <= AIR:
                m.put(x, f_hi, z, PB)
    m.notes.setdefault("flights", []).append({"cx": cx, "cz": cz, "f_lo": f_lo, "f_hi": f_hi, "door": door, "q": q,
                                              "start": f_lo + 1 if start is None else start})
    return {"K": K, "D": D, "q": q, "fails": fails, "lanes": lanes, "landing": land}


# ---------------------------------------------------------------- the castle under construction
# Each blueprint's seed number, chosen because its layout passes every check in main(). Change one and run main() again.
SALT = {"concentric_0": 1, "quadrangle_0": 14, "long_axis_0": 3, "long_axis_1": 20}       # the others are 0


class Castle:
    def __init__(self, plan, seed, pal):
        self.plan, self.seed = plan, seed
        self.name = f"{plan}_{seed}"
        self.rng = random.Random(f"nether_castle {plan} {seed} {SALT.get(self.name, 0)}")
        self.m = V.Model((SIDE, MH, SIDE), pal)
        self.pal = pal
        self.parts = []
        self.slots = []                     # [(kit.Placed, label)]
        self.be = {}
        self.res = np.zeros((SIDE, MH, SIDE), bool)
        self.claim = np.zeros((SIDE, SIDE), np.int16)
        self.owner = {}
        self.probes = {}
        self.notes = []
        self.site = None                    # 2-D: the plinth (paving) footprint
        self.ward = np.zeros((SIDE, SIDE), bool)
        self.ward_floor = np.full((SIDE, SIDE), WF, np.int16)
        self.start = None                   # 2-D: where the reach check starts (the bridge's outer end)
        self.ground = WF + 1                # the start's walking row
        self.keep = None
        self.towers = []
        self.attics = []                    # item 4: [Attic]

    def decor_rng(self, what):
        """A private Random for what decorates a castle, so no draw of self.rng moves and layouts stay as they were."""
        return random.Random(f"nether_castle decor {self.name} {what}")

    # ------------------------------------------------------------ plan-time helpers
    def add(self, part):
        part.cs = self
        part.id = len(self.parts) + 1
        self.parts.append(part)
        if part.foot2d is not None:
            clash = (self.claim != 0) & part.foot2d
            if clash.any() and not part.shares:
                who = sorted({self.owner[int(i)] for i in np.unique(self.claim[clash])})
                raise ValueError(f"{self.name}: {part.label} overlaps {who} at {np.argwhere(clash)[0].tolist()}")
            self.claim[part.foot2d & (self.claim == 0)] = part.id
            self.owner[part.id] = part.label
        if getattr(part, "apron", None) is not None:       # ground kept clear before its doors (never built on)
            self.add(_Apron(part.apron & (self.claim == 0), f"{part.label} apron"))
        return part

    def fits(self, part, clearance=2, extra=None):
        """True when the part's footprint (and extra, e.g. a cap disk) keeps `clearance` from every claimed cell."""
        mk = part.foot2d if extra is None else (part.foot2d | extra)
        return not ((self.claim != 0) & V.dilate8(mk, clearance)).any()

    def free(self, mask, clearance=1):
        """True when the 2-D mask (dilated by clearance) touches no claimed cell and stays inside the ward."""
        d = V.dilate8(mask, clearance) if clearance else mask
        return not (d & (self.claim != 0)).any() and bool((d & ~self.ward).sum() == 0)

    def slot(self, kind, origin, front, label):
        """Place a slot (contract kind) and write its volume AIR (T13): the box, or the disk of a round slot."""
        st = C.SLOTS[kind]
        p = kit.Placed(kind, tuple(int(v) for v in origin), front)
        (x0, y0, z0), (x1, y1, z1) = kit.box(p, st.size)
        if not in_tile((x0, z0), (x1 - 1, z1 - 1)):
            raise ValueError(f"{self.name}: {label} {kind} box {(x0, z0)}..{(x1 - 1, z1 - 1)} crosses a tile seam")
        if st.round:
            dk = kit.disk(st.size)
            vol = np.zeros((x1 - x0, MH, z1 - z0), bool)
            vol[:, y0:y1, :] = dk[:, None, :]
            self.res[x0:x1, :, z0:z1] |= vol
            self.m.B[x0:x1, :, z0:z1][vol] = AIR
        else:
            self.res[x0:x1, y0:y1, z0:z1] = True
            self.m.B[x0:x1, y0:y1, z0:z1] = AIR
        self.slots.append((p, label))
        for ox, oz in st.openings:
            wx, _, wz = kit.to_parent(p, st.size, ox, 0, oz)
            self.probes.setdefault(f"{label}", []).append((int(wx), int(wz), 2 * y0))
        return p

    def guard(self, where):
        """Every reserved cell still AIR (a pass that wrote into a slot volume is a defect, never patched over)."""
        bad = self.res & (self.m.B != AIR)
        if bad.any():
            c = np.argwhere(bad)[0]
            raise ValueError(f"{self.name}: {int(bad.sum())} slot cell(s) written after {where}, e.g. {c.tolist()} = "
                             f"{self.m.string(self.m.B[tuple(c)])}")

    # ------------------------------------------------------------ the passes
    def build(self):
        m = self.m
        with m.limit(1, 0, 1, SIDE - 1, MH, SIDE - 1):     # the 1-cell margin is never written (T14)
            for step in ("mass", "storeys", "bays", "trim", "roofs"):
                for p in self.parts:
                    getattr(p, step)()
                self.guard(step)
            self.lake()
            for p in self.parts:
                p.decor()
            self.guard("decor")
            self.access()
            self.guard("access")
            self.floors()
            self.guard("floors")
            self.weathering()
            self.guard("weathering")
        return self

    def lake(self):
        """The skirt (DESIGN section 3): lava rows 6..8 in every empty cell outside the plinth, a basin under it, magma
        speckling the shore. Written after every mass, so talus and piers took their cells first."""
        m = self.m
        out = np.zeros((SIDE, SIDE), bool)
        out[1:-1, 1:-1] = True
        out &= ~self.site
        for y in range(LAVA_LO, C.LAVA_TOP + 1):
            m.layer(y, out & (m.B[:, y, :] == OMIT), LAVA)
        lava2d = np.isin(m.B[:, LAVA_LO, :], [m.idx(LAVA)])
        m.layer(BASIN, lava2d & (m.B[:, BASIN, :] == OMIT), BASIN_MIX)
        top = m.B[:, C.LAVA_TOP, :]
        lava_top = top == m.idx(LAVA)
        shore = lava_top & nb4(~lava_top & (top > AIR))
        speck = shore & (V.noise_v(m.X, np.full(m.X.shape, 8), m.Z, self.seed + 5) < 0.28)
        m.layer(C.LAVA_TOP, speck, MAGMA)
        self.notes.append(f"lake: {int(lava2d.sum())} lava columns, {int(speck.sum())} magma shore cells")

    def access(self):
        """the user's rule: everything walled in that a player can stand on is walked to. Each gate's deck joins
        the walks that butt on it (Gate.link); then, while a walk or gallery segment is still out of reach, a flight in
        the wall (Ring.stair) gives that one segment a way up, or a ladder where no flight fits (Ring.ladder; the user: "stairs
        unless space is an issue"): the flood itself says which, so no plan carries a list. The walk never meets the
        keep's maze or puzzle rows (T18: t18() proves it); a spur that ends there is reached from the ward. the
        flood also opens a ward closed off at ground level (ward_passes), and says which wing doors lead anywhere."""
        ward_passes(self)
        rings = [p for p in self.parts if isinstance(p, Ring) and p.chan.any()]
        for g in self.parts:
            if isinstance(g, Gate):
                for r in rings:
                    g.link(r)
        while True:
            left, seen = unreached_walks(self)
            if not left:
                break
            if not any(ring.stair(kind, cells, seen) or ring.ladder(kind, cells, seen) for kind, ring, cells in left):
                raise ValueError(f"{self.name}: no way up found for {[(k, r.label) for k, r, _ in left]}")
        for w in self.parts:
            if isinstance(w, Wing):
                w.finish_doors()
        seen = unreached_walks(self)[1]
        for w in self.parts:
            if isinstance(w, Wing):
                w.build_route(seen)

    def floors(self):
        """item 6. Rooms cannot write the shell's floor (T2), so this
        is a shell pass, drawn per blueprint from a private Random. Inlays are chiseled, which wear leaves alone; only plain
        floor stone and planks are rewritten, so a murder hole, a stair or a door's cell is never touched and a slot's
        anchor stays a plain cell (its jigsaw's final_state follows it). keep_maze and keep_puzzle are left as they are:
        their templates own what is walked on."""
        m, B = self.m, self.m.B
        rng = self.decor_rng("floors")
        stone = {m.idx(s_) for mix in (FIELD, PAVE) for s_ in mix.states} | {m.idx(PB)}
        planks = {m.idx(CRIMSON), m.idx(WARPED)}
        lay, wood, ward = rng.choice(("chevron", "checker", "lozenge")), rng.choice(("ring", "cross")), rng.choice((14, 16))
        for p, label in self.slots:
            if p.kind in CAPS or p.kind in ("keep_maze", "keep_puzzle"):
                continue
            st = C.SLOTS[p.kind]
            (x0, y0, z0), (x1, _, z1) = kit.box(p, st.size)
            y = y0 - 1
            mask = V.rect(m, x0, x1, z0, z1)
            if st.round:
                mask[x0:x1, z0:z1] &= kit.disk(st.size)
            rim = V.ring(mask, 1)
            cx, cz = (x0 + x1 - 1) / 2, (z0 + z1 - 1) / 2
            for a, b in np.argwhere(mask):
                a, b = int(a), int(b)
                c = int(B[a, y, b])
                if c in planks:
                    other = WARPED if c == m.idx(CRIMSON) else CRIMSON
                    on = rim[a, b] if wood == "ring" else (abs(a - cx) < 1 or abs(b - cz) < 1)
                    if on:
                        m.put(a, y, b, other)
                elif c in stone:
                    u, v = abs(a - cx), abs(b - cz)
                    if rim[a, b]:
                        m.put(a, y, b, CHIS)
                    elif lay == "chevron" and (u + v) % 4 < 1:
                        m.put(a, y, b, CHIS)
                    elif lay == "checker" and (int(a) // 2 + int(b) // 2) % 2 == 0:
                        m.put(a, y, b, PB)
                    elif lay == "lozenge" and (abs(u - v) + u) % 6 < 1:
                        m.put(a, y, b, CHIS)
            if len(st.openings) > 1:                          # worn lanes from each door to the middle
                worn = []
                for ox, oz in st.openings:
                    wx, _, wz = (int(v) for v in kit.to_parent(p, st.size, ox, 0, oz))
                    ix, _, iz = (int(v) for v in kit.to_parent(p, st.size, *((lambda c: (c[0], 0, c[1]))(
                        kit._inward((ox, oz), st.size[0], st.size[2])))))
                    if B[2 * wx - ix, y0, 2 * wz - iz] > AIR:     # an opening the shell walled: no door, no lane
                        continue
                    cxi, czi = int(cx), int(cz)
                    worn += [(a, wz) for a in range(min(wx, cxi), max(wx, cxi) + 1)]
                    worn += [(cxi, b) for b in range(min(wz, czi), max(wz, czi) + 1)]
                for a, b in worn:
                    if int(B[a, y, b]) in stone | {m.idx(CHIS)}:
                        m.put(a, y, b, WORN)
        self.ward_floors(ward, rng, stone)

    def ward_floors(self, every, rng, stone):
        """The ward's paving: a kerb along the walls, crossing bands of chiseled and deepslate, and worn paths from each
        gate's inner mouth to the keep's doors and the wings' front doors."""
        m = self.m
        ground = ward_ground(self)
        fy = self.ward_floor
        ox, oz = rng.randrange(every), rng.randrange(every)
        kerb = ground & nb4(~ground)
        for a, b in np.argwhere(ground):
            a, b = int(a), int(b)
            y = int(fy[a, b])
            if int(m.B[a, y, b]) not in stone:
                continue
            band = (a + ox) % every < 2 or (b + oz) % every < 2
            if kerb[a, b]:
                m.put(a, y, b, CHIS)
            elif band:
                m.put(a, y, b, CHIS if (a + b) % 2 else DT)
        for src, goals in self.paths(ground):
            prev = {src: None}
            q = collections.deque([src])
            while q:
                c = q.popleft()
                for dx, dz in DIRV.values():
                    n = (c[0] + dx, c[1] + dz)
                    if n not in prev and 0 <= n[0] < SIDE and 0 <= n[1] < SIDE and ground[n]:
                        prev[n] = c
                        q.append(n)
            for g in goals:
                c = g if g in prev else None
                while c is not None:
                    for dx in (-1, 0, 1):
                        for dz in (-1, 0, 1):
                            a, b = c[0] + dx, c[1] + dz
                            if ground[a, b] and int(m.B[a, int(fy[a, b]), b]) in stone | {m.idx(CHIS), m.idx(DT)}:
                                m.put(a, int(fy[a, b]), b, WORN)
                    c = prev[c]

    def paths(self, ground):
        """[(source, [goals])] of ground cells: each gate's inner mouth to the keep's doors and the wings' doors."""
        goals = []
        k = self.keep
        for side in k.doors:
            z = k.z0 - 1 if side == "north" else k.z1 + 1
            goals += [(x, z) for x in (k.S - 10, k.S + 9)]
        for w in self.parts:
            if isinstance(w, Wing):
                (x, z), face, _ = w.door(0)
                fx, fz = DIRV[face]
                goals.append((x + fx, z + fz))
        goals = [g for g in goals if ground[g]]
        out = []
        for g in self.parts:
            if isinstance(g, Gate):
                c = g.at(0, -g.inn - 1 - 3)
                if ground[c]:
                    out.append((c, goals))
        return out

    def weathering(self):
        rng = random.Random(self.rng.random())
        seeds = []
        for p in self.parts:
            if p.weather_mass is not None:
                seeds += V.damage_points(self.m, p.weather_mass, rng, p.weather_y[0], p.weather_y[1], n=p.weather_n)
        r = V.weather(self.m, LADDER, seeds, seed=int(rng.random() * 1e6), stain=STAIN)
        self.notes.append(f"weathering: {r}")


class Part:
    """One mass of the plan. Each pass is a method; the castle runs every part's pass before the next pass."""
    label = "part"
    foot2d = None
    shares = False
    weather_mass = None
    weather_y = (WF, WF + 20)
    weather_n = 8

    def mass(self):
        pass

    def storeys(self):
        pass

    def bays(self):
        pass

    def trim(self):
        pass

    def roofs(self):
        pass

    def decor(self):
        pass


# ---------------------------------------------------------------- the site: plinth, paving, ward air, islands
class Site(Part):
    label = "site"
    shares = True

    def __init__(self, pts, ward_pts, isles=10, rows=False, keepout=None, floor=WF):
        self.pts, self.ward_pts, self.isles, self.rows, self.keepout = pts, ward_pts, isles, rows, keepout
        self.floor = floor

    def bind(self, cs):
        m = cs.m
        X, Z = m.X.astype(float), m.Z.astype(float)
        cs.site = in_poly(X, Z, self.pts)
        cs.ward_floor[cs.site] = self.floor
        self.wardmask = in_poly(X, Z, self.ward_pts) & cs.site
        cs.ward |= self.wardmask
        return self

    def mass(self):
        cs, m = self.cs, self.cs.m
        site, ward = cs.site, self.wardmask
        f = self.floor
        rev = V.ring(site, 3)                                   # the revetment: holds the lake, carries the paving
        m.column(rev, BASIN, f + 1, PLINTH)
        m.column(site & ~rev, f - 1, f + 1, PAVE)
        for y in range(f + 1, f + 1 + WARD_AIR):
            m.layer(y, ward & (m.B[:, y, :] == OMIT), AIR)
        self.weather_mass = site
        self.weather_y = (LAVA_LO + 2, f)

    def trim(self):
        talus(self.cs.m, self.cs.site, LAVA_LO, PLINTH, rows=self.floor - LAVA_LO, width=3)   # the battered plinth

    def roofs(self):
        """Islands in the skirt: basalt ovals, a lighter crown, some magma or shroomlight cores."""
        cs, m, rng = self.cs, self.cs.m, self.cs.rng
        busy = V.dilate8(cs.site | (m.B != OMIT).any(axis=1), 1)   # clear of the plinth, talus, bridge and barbican
        if self.keepout is not None:
            busy |= self.keepout
        busy[:2, :] = busy[-2:, :] = True
        busy[:, :2] = busy[:, -2:] = True
        made, tries = 0, 0
        cores = {"magma": 0, "shroomlight": 0}
        while made < self.isles and tries < 1500:
            tries += 1
            if self.rows and made % 4:                           # long axis: islands in rows beside the castle
                cx = rng.choice(self.rows) + rng.randint(-1, 1)
                cz = rng.randrange(6, SIDE - 6)
            else:
                cx, cz = rng.randrange(4, SIDE - 4), rng.randrange(4, SIDE - 4)
            a, b = rng.uniform(1.3, 4.0), rng.uniform(1.3, 3.0)
            ell = ((m.X - cx) / a) ** 2 + ((m.Z - cz) / b) ** 2 <= 1.0
            if not ell.any() or (V.dilate8(ell, 1) & busy).any():
                continue
            crown = rng.choice((9, 9, 10, 10, 11))
            for y in range(BASIN, crown + 1):
                k = max(0, y - C.LAVA_TOP)
                layer = ((m.X - cx) / max(a - k, 0.8)) ** 2 + ((m.Z - cz) / max(b - k, 0.8)) ** 2 <= 1.0
                m.layer(y, layer, CROWN if y == crown else ISLE)
            core = rng.choice(("magma", "shroomlight", None, None))
            if core:
                m.put(cx, crown, cz, MAGMA if core == "magma" else SHROOM)
                cores[core] += 1
            busy |= V.dilate8(ell, 3)
            made += 1
        cs.notes.append(f"islands: {made} ({cores['magma']} magma cores, {cores['shroomlight']} shroomlight cores)")


# ---------------------------------------------------------------- curtains (rings of wall with a walk)
class Ring(Part):
    """A curtain along the centreline polygon pts (vertices in cells; clockwise or not), half-width r (the wall is
    2r + 1 thick), built on the segments `built` (all when None). The walk's floor is row `walk`, a WALK level (a tower
    landing + 3: there step 5 of the turret's next flight is flush with it, and the turret's walk door opens). gallery:
    the two-tier wall (Pierrefonds) - a covered gallery inside the wall one storey (PITCH) below the walk, with loops
    through the outer face."""
    shares = True

    def __init__(self, label, pts, r, walk, built=None, foot=WF - 1, gallery=False):
        self.label, self.pts, self.r, self.walk, self.foot, self.gallery = label, pts, r, walk, foot, gallery
        self.built = list(range(len(pts))) if built is None else built

    def bind(self, cs):
        self.cs = cs
        self.foot2d = self.geometry()
        return self

    def geometry(self):
        m = self.cs.m
        X, Z = m.X.astype(float), m.Z.astype(float)
        dist = np.full(X.shape, np.inf)
        for i in self.built:
            dist = np.minimum(dist, seg_dist(X, Z, self.pts[i], self.pts[(i + 1) % len(self.pts)]))
        allseg = np.full(X.shape, np.inf)
        for i in range(len(self.pts)):
            allseg = np.minimum(allseg, seg_dist(X, Z, self.pts[i], self.pts[(i + 1) % len(self.pts)]))
        inside = in_poly(X, Z, self.pts) | (allseg <= 0.5)
        band = dist <= self.r + 0.01
        self.dist, self.inside = dist, inside
        return band

    def mass(self):
        cs, m = self.cs, self.cs.m
        band = self.foot2d
        # the walk runs on through a gate's solid flanking tower to the gate block (Gate.link climbs to its deck)
        self.flank = np.zeros_like(band)
        for g in cs.parts:
            if isinstance(g, Gate):
                for _, _, t in g.towers:
                    self.flank |= band & t & ~g.block
        mine = band & ((cs.claim == self.id) | self.flank)
        self.band = mine
        outside = ~self.inside & ~band
        self.face = mine & nb4(outside)
        inner = mine & nb4(self.inside & ~band)
        self.inner_face = inner if self.r >= 2 else np.zeros_like(inner)
        m.column(mine, self.foot, self.walk + 1, FIELD)
        m.layer(self.walk, mine & ~self.face, PB)
        # the taper (DESIGN: one block every 12 rows; these walls stand under 24): a skin outside the outer face up to
        # the set-off, slab-capped, on free ground of the site only
        y = self.foot + 12
        if y < self.walk - 3:
            skin = nb4(mine) & outside & (cs.claim == 0) & cs.site
            m.column(skin, self.foot, y, FIELD, where="empty")
            m.layer(y, skin, V.slab(PBB_SL), where="empty")
        self.weather_mass = mine
        self.weather_y = (WF + 1, self.walk)
        self.weather_n = 10

    def storeys(self):
        m = self.cs.m
        chan = self.band & ~self.face & ~self.inner_face
        self.chan = chan
        m.column(chan, self.walk + 1, self.walk + 4, AIR)
        self.gal = np.zeros_like(chan)
        if self.gallery:
            g = self.walk - PITCH
            depth = np.where(self.inside, self.r + self.dist, self.r - self.dist)
            gal = self.band & (np.abs(depth - (self.r - 0.5)) <= 1.0) & ~self.face
            m.column(gal, g + 1, g + 4, AIR)
            m.layer(g, gal, PB)
            self.gal = gal
            loops = self.face & nb4(gal) & ((m.X + m.Z) % 4 == 0) & ~self.flank
            m.column(loops, g + 1, g + 4, AIR)

    def trim(self):
        m = self.cs.m
        w = self.walk
        face, inner_face = self.face & ~self.flank, self.inner_face & ~self.flank
        m.layer(w + 1, face, FIELD)
        merl = face & ((m.X + m.Z) % 2 == 0)
        m.layer(w + 2, merl, FIELD)
        m.layer(w + 3, merl, V.slab(PBB_SL))
        m.layer(w + 1, inner_face, FIELD)
        m.layer(WF + 1, face, BAND)                            # a course of basalt and deepslate over the ward line

    def stair(self, kind, cells, seen):
        """item 1: a straight flight in the wall's solid lane up to one walk or gallery segment no door serves, from
        where a player can already get to (seen). A walk segment climbs from the ward, by a door through the wall's inner
        side (_ward_door). A gallery segment climbs to the walk above it. No ward ground is used. Returns True when one
        was cut; False, nothing written, when no straight run of the wall holds it (Ring.ladder then)."""
        mx, mz = np.mean(cells, axis=0)
        g = self.walk - PITCH
        for x, z in sorted(cells, key=lambda c: (abs(c[0] - mx) + abs(c[1] - mz), c)):
            for d, (dx, dz) in DIRV.items():
                px, pz = dz, dx                                     # across the lane
                if kind == "gallery":
                    if self._flight_fits(x, z, dx, dz, g + 1, kind, seen, cells):
                        self._flight(x, z, dx, dz, g + 1, d, (), self._sealed(x, z, dx, dz, g + 1, cells))
                        return True
                    continue
                for sx, sz in ((px, pz), (-px, -pz)):
                    door = self._ward_door(x, z, sx, sz, seen)
                    if door and self._flight_fits(x, z, dx, dz, door[0], kind, seen, cells):
                        self._flight(x, z, dx, dz, door[0], d, door[1])
                        return True
        return False

    def _flight_fits(self, x, z, dx, dz, y, kind, seen, segment=None):
        """The flight from the foot (x, z), walking row y, going (dx, dz): n stairs, then the walk. All of it in the wall's
        lane, sealed by solid wall on both sides under the walk (a walk's flight) and leaving a lane of the walk beside
        its head open; a gallery's flight may cut off at most two cells of its segment (_sealed)."""
        m = self.cs.m
        B = m.B
        n = self.walk + 1 - y
        px, pz = dz, dx
        cells = [(x + dx * k, z + dz * k) for k in range(n + 2)]
        if not all(0 <= a < SIDE and 0 <= b < SIDE and self.chan[a, b] for a, b in cells):
            return False
        ex, ez = cells[-1]
        if not (V.full_solid(m.string(B[ex, self.walk, ez])) and all(B[ex, self.walk + r, ez] <= AIR for r in (1, 2, 3))):
            return False
        if kind != "walk" and (ex, ez, 2 * (self.walk + 1)) not in seen:
            return False
        for k, (a, b) in enumerate(cells[:-1]):
            sides = ((a + px, b + pz), (a - px, b - pz))
            if not V.full_solid(m.string(B[a, self.walk, b])):
                return False
            if not all(B[a, self.walk + r, b] <= AIR for r in (1, 2, 3)):
                return False
            if not any(self.chan[c] and V.full_solid(m.string(B[c[0], self.walk, c[1]])) for c in sides):
                return False
            if kind == "walk":
                rows = range(y - 1, self.walk + 1)
                if not all(V.full_solid(m.string(B[a, r, b])) for r in rows):
                    return False
                if not all(self.band[c] and V.full_solid(m.string(B[c[0], r, c[1]])) for c in sides for r in rows):
                    return False
            else:
                if not self.gal[a, b] or not all(B[a, r, b] <= AIR for r in range(y, y + 3)) or not all(
                        V.full_solid(m.string(B[a, r, b])) for r in range(y + 3, self.walk + 1)):
                    return False
        if kind != "walk" and segment is not None and len(self._sealed(x, z, dx, dz, y, segment)) > 2:
            return False
        return True

    def _sealed(self, x, z, dx, dz, y, segment):
        """The gallery cells a flight from the foot (x, z) cuts off, counted after the cut: not the stairs' own cells (they
        are walked on), the rest of the segment no walk from the foot reaches."""
        n = self.walk + 1 - y
        stairs = {(x + dx * k, z + dz * k) for k in range(1, n + 1)}
        left = set(segment) - stairs
        st, got = [(x, z)], {(x, z)}
        while st:
            a, b = st.pop()
            for c in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if c in left and c not in got:
                    got.add(c)
                    st.append(c)
        return sorted(left - got)

    def _flight(self, x, z, dx, dz, y, d, door, sealed=None):
        """Cut what _flight_fits proved: the door 3 high at the foot's row, a stair per row up the lane with 3 rows of head
        room (the last three break the walk's floor, in one lane of it), lit from the wall every sixth step. sealed (a
        gallery's flight): the cells it cuts off, and the air under its ramp, go solid, so no walkable pocket stays (a few 3-cell arrow-loop stems remain, unreachable) that nobody can
        reach and every cell of the gallery is walked on: the ramp's own surface, or the walk over a sealed cell."""
        cs, m = self.cs, self.cs.m
        n = self.walk + 1 - y
        px, pz = dz, dx
        for a, b in list(door) + [(x, z)]:
            m.box(a, y, b, a + 1, y + 3, b + 1, AIR)
        for k in range(1, n + 1):
            a, b, Y = x + dx * k, z + dz * k, y + k - 1
            m.put(a, Y, b, V.stair(PBB_ST, d))
            m.box(a, Y + 1, b, a + 1, Y + 4, b + 1, AIR)
            m.notes.setdefault("straight", []).append((a, Y, b))
            if sealed is not None:
                m.box(a, y, b, a + 1, Y, b + 1, FIELD)
            if k % 6 == 3 and Y + 2 < self.walk:
                for c in ((a + px, b + pz), (a - px, b - pz)):
                    if self.band[c] and V.full_solid(m.string(m.get(c[0], Y + 2, c[1]))):
                        m.put(c[0], Y + 2, c[1], SHROOM)
                        break
        for a, b in sealed or ():
            m.box(a, y, b, a + 1, y + 3, b + 1, FIELD)
        cs.notes.append(f"{self.label}: a flight of {n} stairs from ({x}, {z}), rows {y}..{y + n - 1}, going {d}")

    def ladder(self, kind, cells, seen):
        """a way up to one walk or gallery segment no door serves: a ladder in a shaft in the wall, from where
        a player can already get to (seen: the flood's standing positions). A gallery segment climbs to the walk above
        it. A walk segment climbs from the ward, by a door through the wall's inner side. The cells nearest the segment's
        middle are tried first. Returns True when one was cut."""
        mx, mz = np.mean(cells, axis=0)
        for x, z in sorted(cells, key=lambda c: (abs(c[0] - mx) + abs(c[1] - mz), c)):
            if kind == "gallery":
                if self.chan[x, z] and (x, z, 2 * (self.walk + 1)) in seen and \
                        self._shaft(x, z, self.walk - PITCH + 1, self.walk, ()):
                    return True
            else:
                for dx, dz in DIRV.values():
                    door = self._ward_door(x, z, dx, dz, seen)
                    if door and self._shaft(x, z, door[0], self.walk, door[1]):
                        return True
        return False

    def _ward_door(self, x, z, dx, dz, seen):
        """Going (dx, dz) from the walk cell (x, z): (the ward's walking row, the cells to cut) when the way out is 0-3
        cells of this wall and then paved ground INSIDE the wall that a player already stands on, else None. Inside:
        keep_bailey: on the innermost row the way in is no wall cells at all, and a door refused for that went out
        through the wall's far side, round the upper gate. The ground's own cell is cut too: it may be OMIT (T14)."""
        cs, m = self.cs, self.cs.m
        path = []
        for k in range(1, 5):
            a, b = x + dx * k, z + dz * k
            if self.band[a, b]:
                path.append((a, b))
                continue
            if not self.inside[a, b]:
                return None
            y = int(cs.ward_floor[a, b]) + 1
            free = (a, b, 2 * y) in seen and all(m.get(a, y + r, b) <= AIR for r in range(3))
            return (y, path + [(a, b)]) if free else None
        return None

    def _shaft(self, x, z, y0, y1, door):
        """Ladder rows y0..y1 in column (x, z) on a neighbour that is a full solid over all of them, the door's cells
        cut 3 high at y0. False, nothing written, when the column is not this wall or no side can carry it."""
        cs, m = self.cs, self.cs.m
        cut = {(a, b) for a, b in door}
        for d, (dx, dz) in DIRV.items():
            a, b = x + dx, z + dz
            if (a, b) in cut or not all(m.get(a, y, b) > AIR and V.full_solid(m.string(m.get(a, y, b)))
                                        for y in range(y0, y1 + 1)):
                continue
            for a2, b2 in door:
                m.box(a2, y0, b2, a2 + 1, y0 + 3, b2 + 1, AIR)
            m.box(x, y0, z, x + 1, y1 + 1, z + 1, f"{LADDER_BLOCK}[facing={OPP[d]},waterlogged=false]")
            cs.notes.append(f"{self.label}: a ladder at ({x}, {z}), rows {y0}..{y1}")
            return True
        return False


# ---------------------------------------------------------------- towers with stair turrets and cap slots
class Tower(Part):
    """A round tower of outer diameter d (11/13/15; wall 2) on `floors` round slots (tower7/9/11, PITCH apart from
    `base`), a cap slot (cap11/13/15) over its deck, and an octagonal stair turret at the side `turret` whose door
    passages meet each floor's opening (contract: local (ri, 0), front = the turret side). The turret's flights are
    vox.spiral turned so each top lands on the tower door; its ward door is where the flight's foot leaves free (lane 9
    before the turn), its walk doors open opposite the tower at each level in `walks`."""

    def __init__(self, label, cx, cz, d, floors, turret, base=WF, cap=True, walks=(), rank="ordinary", foot=BASIN):
        self.label, self.cx, self.cz, self.d, self.floors = label, cx, cz, d, floors
        self.turret, self.base, self.cap, self.walks, self.rank, self.foot = turret, base, cap, tuple(walks), rank, foot
        self.ri = (d - 4) // 2
        self.deck = base + PITCH * floors
        dx, dz = DIRV[turret]
        self.tx, self.tz = cx + dx * (self.ri + 5), cz + dz * (self.ri + 5)
        self.door = OPP[turret]

    def bind(self, cs):
        m = cs.m
        self.outer = V.disk(m, self.cx, self.cz, self.d)
        self.oct = V.octagon(m, self.tx, self.tz, 3.6)
        self.capdisk = V.disk(m, self.cx, self.cz, self.d + 4)
        self.foot2d = self.outer | self.oct
        # every flight rises PITCH: its turn q puts the top on the tower door; then lane 9 (before the turn) is free at
        # the foot (the ward door) and lane 5 faces away from the tower (the walk doors, at landing + 3 on step 5)
        K, D = flight_plan(PITCH)
        q = ((MID[self.door] - D) // 4) % 4
        self.ward_dir, self.walk_dir = turn("west", q), turn("south", q)
        assert self.walk_dir == self.turret, (self.label, self.walk_dir, self.turret)
        wx, wz = DIRV[self.ward_dir]
        px, pz = tan(self.ward_dir)
        self.apron = np.zeros_like(self.outer)
        for k in range(4, 7):
            for a in (-1, 0, 1):
                self.apron[self.tx + wx * k + px * a, self.tz + wz * k + pz * a] = True
        return self

    @property
    def top(self):
        return self.deck + C.SLOTS[CAP[self.d]].size[1] if self.cap else self.deck + 8

    def mass(self):
        m = self.cs.m
        m.column(self.outer, self.foot, self.deck + 1, FIELD)
        m.column(self.oct & ~self.outer, self.foot, self.deck + 1, FIELD)
        for i in range(1, self.floors):                    # courses now, while the turret's well is still solid
            V.string_course(m, self.outer, self.base + PITCH * i, PB, ledge_stair=PBB_ST)
        V.string_course(m, self.outer, self.base, BAND)
        self.weather_mass = self.outer
        self.weather_y = (self.base, self.deck)
        self.weather_n = 8

    def storeys(self):
        cs, m = self.cs, self.cs.m
        inner = V.disk(m, self.cx, self.cz, self.d - 4)
        dx, dz = DIRV[self.turret]
        floor_mat = CRIMSON if (self.cx + self.cz) % 2 else WARPED
        for i in range(self.floors):
            yf = self.base + PITCH * i
            m.layer(yf, inner, floor_mat)
            cs.slot(ROOM[self.d], (self.cx - self.ri, yf + 1, self.cz - self.ri), self.turret,
                    f"{self.label} floor {i}")
            for k in (self.ri + 1, self.ri + 2):
                m.column(V._one(m, self.cx + dx * k, self.cz + dz * k), yf + 1, yf + 3, AIR)
        if self.cap:
            h = cap_half(self.d)
            # local north toward the turret: the cap's one opening is the head of the last flight, in its volume
            cs.slot(CAP[self.d], (self.cx - h, self.deck + 1, self.cz - h), self.turret, f"{self.label} cap")
        self.flights = []
        for i in range(self.floors):                       # the last flight climbs to the deck
            f = flight(m, self.tx, self.tz, self.base + PITCH * i, self.base + PITCH * (i + 1), self.door,
                       head=i == self.floors - 1)
            if f["fails"]:
                raise ValueError(f"{cs.name}: {self.label} flight {i}: {f['fails']}")
            self.flights.append(f)
        if self.flights:
            assert self.flights[0]["q"] == ((MID[self.door] - flight_plan(PITCH)[1]) // 4) % 4
        wx, wz = DIRV[self.ward_dir]
        a, b = self.tx + 3 * wx, self.tz + 3 * wz
        y = self.base + 1
        if m.get(a + wx, y, b + wz) == AIR and m.get(a + wx, y + 1, b + wz) == AIR and m.get(a + wx, y - 1, b + wz) > AIR:
            m.column(V._one(m, a, b), y, y + 2, AIR)
            self.ward_door = (a, b)
        else:
            self.ward_door = None
            cs.notes.append(f"{self.label}: no ward door ({self.ward_dir} side is not open ward)")
        top_floor = self.base + PITCH * (self.floors - 1)
        for w in self.walks:                                  # a walk at landing L + 3 meets step 5 of the flight from L
            L = w - 3
            if (L - self.base) % PITCH or not (self.base <= L <= top_floor - PITCH):
                raise ValueError(f"{cs.name}: {self.label} walk floor {w} is not a landing + 3 below its top flight")
            sx, sz = DIRV[self.walk_dir]
            m.column(V._one(m, self.tx + 3 * sx, self.tz + 3 * sz), w + 1, w + 3, AIR)
        # the newel lit every fifth row (lived-in zones: shroomlight, DESIGN light)
        for y in range(self.base + 2, self.deck, 5):
            if m.get(self.tx, y, self.tz) == m.idx(PB):
                m.put(self.tx, y, self.tz, SHROOM)

    def bays(self):
        m, rng = self.cs.m, self.cs.rng
        excl = V.dilate8(self.oct, 2)
        # the grille stops a player walking through. It stands in the face layer, the lancets' layer: one layer in it
        # would sit beside the room's cavity, its join then depending on the room drawn (kit T6 beside_cavity)
        V.slits(m, self.outer, self.base + 1, 3, every=4, thick=2, exclude=excl,
                shape=rng.choice(("cross", "fishtail")), glaze=FENCE, glaze_t=0)
        r = self.d // 2
        for i in range(1, self.floors):
            yf = self.base + PITCH * i
            for face in ("north", "east", "south", "west"):
                if face == self.turret:
                    continue
                fx, fz = DIRV[face]
                V.lancet(m, self.cx + fx * r, self.cz + fz * r, yf + 2, face, FENCE, w=1, h=3, frame=CHIS, head=CHIS,
                         light=SHROOM)

    def trim(self):
        m = self.cs.m
        # a corbel table under the deck: the cap's eave and parapet sit on it (the cap may replace the parapet)
        lip = V.dilate8(self.outer, 1) & ~self.outer & ~self.oct
        for x, z in np.argwhere(lip):
            x, z = int(x), int(z)
            toward = next((d for d, (ex, ez) in DIRV.items() if self.outer[x + ex, z + ez]), None)
            if toward is None:
                toward = ("east" if x < self.cx else "west")
            if (x + z) % 2 == 0:
                m.put(x, self.deck - 2, z, V.slab(PBB_SL, "top"), where="empty")
                m.put(x, self.deck - 1, z, V.stair(PBB_ST, toward, "top"), where="empty")
            m.put(x, self.deck, z, PB, where="empty")
        if not (self.cs.site[self.outer]).all():
            talus(m, self.outer, LAVA_LO, PLINTH, rows=5, width=2)

    def roofs(self):
        m = self.cs.m
        rim = V.ring(self.oct, 1) & ~self.outer
        if self.cap:
            # the flight's head is lidded (a fall down an open well reached floor 0); the head's side toward the
            # tower is the exit onto the deck, in the cap's volume, and the cap lids that part (rooms.cap_head)
            rim &= ~self.capdisk
            m.column(rim, self.deck + 1, self.deck + 3, FIELD)
            m.layer(self.deck + 3, self.oct & ~self.outer & ~self.capdisk, PB)
            m.layer(self.deck + 4, rim & ((m.X + m.Z) % 2 == 0), V.slab(PBB_SL))
        else:
            m.layer(self.deck + 1, rim, FIELD)
            m.layer(self.deck + 2, rim & ((m.X + m.Z) % 2 == 0), V.slab(PBB_SL))
        if not self.cap:                                      # a shell roof when no cap slot fits (none so far)
            V.cone(m, self.cx, self.cz, self.deck + 1, self.d / 2, ROOF, eave=1, underlay_slab=NB_SL, finial=FINIAL)


# ---------------------------------------------------------------- the keep: 2 x 1 tiles across the seam at x = S
class Keep(Part):
    """The keep (contract): halves 21 x 17 either side of the seam wall (x S-1, S), west half front east, east half front
    west; crypt, hall, maze, puzzle/ante, upper; turrets at the ends where each half's local x 9 lands: west F0-F1,
    F2-F3 and F3-wall-walk, east crypt-F0 and F1-F2 (the maze cannot be skipped); the key chest on the east turret's F1
    landing. Over F3: the wall-walk, the gable, the drum's four storeys and its stair turret."""
    label = "keep"
    FLOORS = (("crypt", "keep_crypt", "keep_crypt", 6), ("F0", "keep_hall", "keep_hall", WF),
              ("F1", "keep_maze", "keep_maze", 25), ("F2", "keep_ante", "keep_puzzle", 29),
              ("F3", "keep_upper", "keep_upper", 37))
    DECK = 46

    def __init__(self, S, oz, doors=("south",), free=("south",), spire=94, flyers=False, roof_pitch=1.5):
        self.S, self.oz, self.doors, self.free, self.spire, self.flyers = S, oz, doors, free, spire, flyers
        self.roof_pitch = roof_pitch
        self.x0, self.x1, self.z0, self.z1 = S - 20, S + 19, oz - 2, oz + 22     # inclusive
        self.wt = (S - 23, oz + 9)                         # where the west half's local (9, 16) lands, turret beyond
        self.et = (S + 22, oz + 11)

    def bind(self, cs):
        m = cs.m
        self.rect = V.rect(m, self.x0, self.x1 + 1, self.z0, self.z1 + 1)
        self.woct = V.octagon(m, *self.wt, 3.6)
        self.eoct = V.octagon(m, *self.et, 3.6)
        self.foot2d = self.rect | self.woct | self.eoct
        self.apron = np.zeros_like(self.rect)               # buttresses, flyers and the doors' forecourt
        for side in set(self.free) | set(self.doors):
            z0, z1 = (self.z0 - 7, self.z0) if side == "north" else (self.z1 + 1, self.z1 + 8)
            self.apron |= V.rect(m, self.x0, self.x1 + 1, z0, z1)
        return self

    def mass(self):
        m = self.cs.m
        m.column(self.rect, BASIN, self.DECK + 1, FIELD)
        for o in (self.woct, self.eoct):
            m.column(o & ~self.rect, BASIN, self.DECK + 1, FIELD)
        for y in (25, 29, 37):                             # courses now, while the turrets' wells are still solid
            V.string_course(m, self.rect, y, PB, ledge_stair=PBB_ST)
        V.string_course(m, self.rect, WF, BAND)
        self.weather_mass = self.rect
        self.weather_y = (WF + 1, self.DECK)
        self.weather_n = 20

    def storeys(self):
        cs, m, S, oz = self.cs, self.cs.m, self.S, self.oz
        for label, wkind, ekind, f in self.FLOORS:
            y0 = f + 1
            cs.slot(wkind, (S - 18, y0, oz), "east", f"keep {label} west")
            cs.slot(ekind, (S + 1, y0, oz), "west", f"keep {label} east")
            if label == "F0":                              # the arcade on the seam (contract: doorways 3, 10, 17)
                for zc in (oz + 3, oz + 10, oz + 17):
                    V.arch_door(m, S, zc, y0, "east", w=3, h=7, depth=2, frame=CHIS)
            else:
                h = 2 if label in ("crypt", "F1") else 3
                seam = (oz + 17,) if label == "F2" else (oz + 3, oz + 17)    # T18: the puzzle's exit is the only way
                for zc in seam:
                    m.box(S - 1, y0, zc, S + 1, y0 + h, zc + 1, AIR)
        # turret doors through the end walls (contract: local (9, 16) of each half)
        west = {"F0": 13, "F1": 26, "F2": 30, "F3": 38}
        east = {"crypt": 7, "F0": 13, "F1": 26, "F2": 30}
        for y0 in west.values():                           # 3 high: a flight's first step may rise a block inside
            m.box(S - 20, y0, self.wt[1], S - 18, y0 + 3, self.wt[1] + 1, AIR)
        for y0 in east.values():
            m.box(S + 18, y0, self.et[1], S + 20, y0 + 3, self.et[1] + 1, AIR)
        fw = [flight(m, *self.wt, 12, 25, "east"), flight(m, *self.wt, 29, 37, "east")]
        fe = [flight(m, *self.et, 6, 12, "west"), flight(m, *self.et, 25, 29, "west")]
        for f in fw + fe:
            if f["fails"]:
                raise ValueError(f"{cs.name}: keep flight {f['fails']}")
        self.flights = {"west": fw, "east": fe}
        # the trial key chest on the east turret's F1 landing (T17 deviation; T4 counts it): lane 8, beside the path
        import assets
        f = fe[1]
        kx, kz = f["lanes"][8]
        px, pz = f["lanes"][9]
        face = {(0, -1): "north", (0, 1): "south", (1, 0): "east", (-1, 0): "west"}[(px - kx, pz - kz)]
        m.put(kx, 26, kz, f"{MC}chest[facing={face},type=single,waterlogged=false]")
        cs.be[(kx, 26, kz)] = assets.key_chest_be()
        self.key = (kx, 26, kz)
        cs.probes["key chest landing"] = [(px, pz, 2 * 26)]
        for (cx, cz) in (self.wt, self.et):
            for y in range(8, 45, 5):
                if m.get(cx, y, cz) == m.idx(PB):
                    m.put(cx, y, cz, SHROOM)
        # the hall's ward doors (contract HALL_DOOR, local (0, 8) / (20, 8)): pointed arches where a ward is
        for side in self.doors:
            zf = self.z0 if side == "north" else self.z1
            for x in (S - 10, S + 9):
                V.arch_door(m, x, zf, WF + 1, side, w=3, h=5, depth=2, frame=CHIS)

    def bays(self):
        m, S = self.cs.m, self.S
        for side in self.free:
            zf = self.z0 if side == "north" else self.z1
            doors = {S - 10, S + 9} if side in self.doors else set()
            for kind, s, w in V.repeat_split(self.x1 - self.x0 + 1, bay=5, pier=1):
                x = self.x0 + s
                if kind == "pier":
                    if 0 < s < self.x1 - self.x0:
                        if self.flyers and s % 2:
                            V.flying_buttress(m, x, zf, side, 40, 5, WF + 1, PB, pinnacle=FINIAL)
                        else:
                            V.buttress(m, x, zf, side, WF + 1, 41, PB, depth=2, cap_stair=PBB_ST)
                    continue
                c = x + w // 2
                if not any(abs(c - d) <= 2 for d in doors):
                    V.lancet(m, c, zf, 16, side, FENCE, w=2, h=5, frame=CHIS, head=CHIS, head_stair=PBB_ST,
                             light=SHROOM, sill=V.slab(PBB_SL, "top"))
                V.lancet(m, c, zf, 32, side, FENCE, w=1, h=3, frame=CHIS, head=CHIS, light=SHROOM)
                V.lancet(m, c, zf, 39, side, FENCE, w=2, h=5, frame=CHIS, head=CHIS, head_stair=PBB_ST, light=SHROOM)

    def trim(self):
        m = self.cs.m
        V.machicolate(m, self.rect, self.DECK + 1, PBB_SL, PBB_ST, PB, FIELD, cap=V.slab(PBB_SL), height=2)
        band = self.rect & ~V.erode(self.rect, 2)
        m.column(band, self.DECK + 1, self.DECK + 4, AIR)            # the keep's wall-walk inside its parapet
        for cx, cz in ((self.x0 - 1, self.z0 - 1), (self.x1 + 1, self.z0 - 1), (self.x0 - 1, self.z1 + 1),
                       (self.x1 + 1, self.z1 + 1)):                 # bartizans on the square mass's corners (closed)
            V.bartizan(m, cx, cz, self.DECK + 1, 4, 5, FIELD, PB, PB, PBB_ST, ROOF, pitch=2.0, door=None,
                       finial=FENCE)

    def roofs(self):
        m, S, oz = self.cs.m, self.S, self.oz
        y0 = self.DECK + 1
        self.gable_top = V.gable(m, S - 18, S + 18, oz, oz + 21, y0, ROOF, axis="x", pitch=self.roof_pitch, eave=0,
                                 ridge=WART, end=FIELD, inside=None)
        drum = V.disk(m, S, oz + 11, 14)
        inner = V.disk(m, S, oz + 11, 10)
        # the drum is storeys, so its height is a whole number of them; the earlier version's draw (66-69) stays drawn so every
        # later draw of this blueprint stays what it was
        self.cs.rng.randint(0, 3)
        self.drum_floors = tuple(self.DECK + PITCH * i for i in range(DRUM_STOREYS))
        yd = self.drum_top = self.DECK + PITCH * DRUM_STOREYS
        m.column(drum, y0, yd + 1, FIELD)
        m.layer(yd, inner, PB)
        for y in (y0 + 6, yd - 5):
            V.string_course(m, drum, y, PB, ledge_stair=PBB_ST)
        V.machicolate(m, drum, yd + 1, PBB_SL, PBB_ST, PB, FIELD, cap=V.slab(PBB_SL), height=2)
        rows = self.spire - len(FINIAL) - (yd + 1) + 1
        R = 5.5

        def held(p):                                      # on an even axis a row holds a cell from r = sqrt(.5) up
            return 1 + max(k for k, r in enumerate(p) if r >= 0.71)
        # solve the tiered spire's pitch so its finial tops out at self.spire (DESIGN: 90-98)
        lo, hi = 2.0, 14.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if held(V.profile_tiered(R, tiers=3, pitch=mid)) > rows:
                hi = mid
            else:
                lo = mid
        prof = V.profile_tiered(R, tiers=3, pitch=lo)
        top = V.cone(m, S, oz + 11, yd + 1, R, ROOF, eave=0, profile=prof, inside=None, finial=FINIAL, odd=False)
        self.spire_top = top
        for (cx, cz) in (self.wt, self.et):
            V.cone(m, cx, cz, self.DECK + 1, 3.6, ROOF, pitch=2.4, eave=1, underlay_slab=NB_SL, finial=FINIAL,
                   inside=None)
        # from F3 on to the wall-walk, the only way there (T18: past the puzzle). The spiral carries on from the last
        # flight's landing, so F3's door stays clear; from row 46 it steps out east onto the walk. Built last: the keep's
        # machicolation and the turret's roof stand over this end of the well
        f = flight(m, *self.wt, 36, self.DECK, "south", start=38)
        self.flights["west"].append(f)
        for y in range(8, self.DECK + 1, 5):               # the new flight rewrote the newel's upper rows
            if m.get(*self.wt[:1], y, self.wt[1]) == m.idx(PB):
                m.put(self.wt[0], y, self.wt[1], SHROOM)
        # the stair's head is lined under the hollow roof and closed on its west, as the east side is below (a
        # source in the cone ran down the only stair to F3 in 3 of 3 copies)
        m.column(self.woct, y0, y0 + 3, FIELD, where="omit")
        self.drum_storeys(drum)
        # the turret roofs' eaves leave the walk whole; the gable's south row stands on the band and stays
        m.column(self.rect & ~V.erode(self.rect, 2) & ~V.rect(m, S - 18, S + 18, oz, oz + 22), y0, y0 + 3, AIR)
        # that cut leaves the east turret's hollow roof open on the walk: closed, as the passage below is, so whatever
        # the world holds in a hollow roof stays there (place16: a spring in the keep's roof ran into the earlier version's air)
        m.box(S + 20, y0, self.et[1] - 3, S + 21, y0 + 3, self.et[1] + 4, FIELD)
        self.roof_space()

    def roof_space(self):
        """item 4: the roof space, written AIR round the drum and the passage's lining, entered by a door off the
        passage: so all of it lies past the puzzle (t18 names it under "walk keep"). The roof's skin is tight: eave 0, the
        end walls and the drum close it (roof_open proves it)."""
        cs, m, S, oz = self.cs, self.cs.m, self.S, self.oz
        y0 = self.DECK + 1
        g = (S - 18, S + 18, oz, oz + 21, y0, "x", self.roof_pitch, 0)
        self.attic = Attic("walk keep roof", V.roof_space(m, *g), y0)
        cs.attics.append(self.attic)
        x, z = S - 12, oz + 6                                   # through the passage's north lining
        for r in range(y0, y0 + 3):
            m.put(x, r, z, AIR)
            self.attic.doors.add((x, r, z))
        attic_lamps(cs, self.attic, g, cs.decor_rng("keep roof lamps"))

    def decor(self):
        """item 2: the keep's gable dressed as the wings' are. On long_axis the ridge comes up to row 66, the
        lookout's window row: no cresting there (section 12.1). Chimneys stop under that row on every plan, so they stand on
        the slope, not astride the ridge."""
        cs, S, oz = self.cs, self.S, self.oz
        dress_roof(cs, (S - 18, S + 18, oz, oz + 21), self.DECK + 1, "x", self.roof_pitch, 0, self.gable_top,
                   cs.decor_rng("keep roof"), self.attic, stop=self.drum_floors[-1] + 2, chimneys=(S - 15, S + 13))

    def drum_storeys(self, drum):
        """the keep's drum holds DRUM_STOREYS storeys, each two half rooms on the seam (contract DRUM_*), the top
        one the lookout, its windows all round ("it's a great view"). The stair is a turret on the drum's west side like a
        tower's, so the rooms keep the whole drum; a passage under the roof joins it to the wall-walk, and its head steps
        out onto the drum's top round the spire."""
        cs, m, S, oz = self.cs, self.cs.m, self.S, self.oz
        y0, yd, tz, tx = self.DECK + 1, self.drum_top, oz + 11, S - 10
        zs = oz + 7
        mat = CRIMSON if oz % 2 else WARPED
        turret = self.drum_turret = V.octagon(m, tx, tz, 3.6)
        m.column(turret & ~drum, y0, yd + 4, FIELD)
        for i, f in enumerate(self.drum_floors):
            kind = "drum_lookout" if i == DRUM_STOREYS - 1 else "drum_room"
            m.layer(f, V.rect(m, S - 5, S + 5, zs, zs + C.DRUM_W), mat)
            cs.slot(kind, (S - 5, f + 1, zs), "east", f"drum {i} west")
            cs.slot(kind, (S, f + 1, zs), "west", f"drum {i} east")
            m.box(S - 7, f + 1, tz, S - 5, f + 4, tz + 1, AIR)    # the door through the wall, onto the flight's landing
            fl = flight(m, tx, tz, f, f + PITCH, "east", head=i == DRUM_STOREYS - 1)
            if fl["fails"]:
                raise ValueError(f"{cs.name}: drum flight {i}: {fl['fails']}")
        self.drum_windows(self.drum_floors[-1] + 2)
        for y in range(y0 + 2, yd, 5):
            if m.get(tx, y, tz) == m.idx(PB):
                m.put(tx, y, tz, SHROOM)
        V.cone(m, tx, tz, yd + 4, 3.6, ROOF, pitch=2.4, eave=1, underlay_slab=NB_SL, finial=FINIAL, inside=None)
        # the passage: through the roof's west gable from the wall-walk, under the roof to the turret's foot door. It is
        # a lined tunnel, not a door into the roof space: that is OMIT (T14), and /place leaves the world's rock and its
        # lava springs in it (place16, copy [72, 0]: a spring at model (54, 47, 37) ran along the roof's floor into here)
        m.box(S - 17, y0, tz - 5, tx + 2, y0 + 4, tz - 2, FIELD, where="omit")
        m.box(S - 18, y0, tz - 4, tx + 1, y0 + 3, tz - 3, AIR)
        m.box(tx, y0, tz - 3, tx + 1, y0 + 3, tz - 2, AIR)
        for x in (S - 14, tx - 1):
            m.put(x, y0 + 3, tz - 4, SHROOM)

    def drum_windows(self, y):
        """1 x 3 fence windows on the lookout, rows y..y + 2: straight cuts from the room to the drum's face, fence in the
        face layer (kit T6). vox.lancet wants a flat wall three wide, which a 14-wide drum has only at its four points,
        so these are the plain cut. West is the turret's side; a cell the roof stands in front of gets none."""
        cs, m, S, oz = self.cs, self.cs.m, self.S, self.oz
        cuts = [(x, oz + 3 if face == "north" else oz + 18, face) for face in ("north", "south")
                for x in (S - 3, S - 1, S, S + 2)]
        cuts += [(S + 7, z, "east") for z in (oz + 8, oz + 10, oz + 11, oz + 13)]
        cuts += [(S - 8, z, "west") for z in (oz + 8, oz + 13)]
        for x, z, face in cuts:                                  # (x, z): the first cell clear of the drum's wall
            fx, fz = DIRV[face]
            ax, az = x - fx, z - fz
            if any(m.get(x, y + k, z) > AIR for k in range(2)):   # row y + 2 meets the drum's corbels: no matter
                continue
            while m.get(ax - fx, y, az - fz) > AIR:              # walk in from the face to the room's air
                ax, az = ax - fx, az - fz
            cells = []
            cx, cz = x - fx, z - fz
            while (cx, cz) != (ax - fx, az - fz):
                cells.append((cx, cz))
                cx, cz = cx - fx, cz - fz
            for k in range(3):
                for t, (a, b) in enumerate(cells):
                    m.put(a, y + k, b, FENCE if t == 0 else AIR)
            m.notes["windows"].append({"kind": "light", "x": cells[0][0], "z": cells[0][1], "y0": y, "h": 3, "w": 1,
                                       "face": face, "cols": [cells[0]]})


# ---------------------------------------------------------------- gatehouses
class Gate(Part):
    """A gatehouse astride a curtain: (x, z) the passage's centre on the curtain's centreline, `face` the outward
    side. A 3 x 5 pointed passage through the block, an iron-bar portcullis (drawn up three rows), murder holes in the
    guardroom floor over it, the guardroom slot (contract) over the passage, a forestair from the ward to the
    guardroom's door, machicolation and braziers on the deck, twin flanking towers on the front."""

    def __init__(self, label, x, z, face, out=2, inn=6, wing=5, flank=True, deck=24, stair_side=1, floor=WF):
        self.label, self.x, self.z, self.face = label, x, z, face
        self.out, self.inn, self.wing, self.flank, self.ss = out, inn, wing, flank, stair_side
        self.floor = floor
        self.deck = max(deck, floor + 12)                  # passage 5, floor, guardroom 5 (contract), then the deck
        if out + inn != 8:
            raise ValueError(f"{label}: the block must be 9 deep (out + inn = 8) to hold the 7-deep guardroom")

    def at(self, a, b):
        tx, tz = tan(self.face)
        fx, fz = DIRV[self.face]
        return self.x + tx * a + fx * b, self.z + tz * a + fz * b

    def cells(self, a0, a1, b0, b1):
        m = self.cs.m
        mk = np.zeros((m.W, m.D), bool)
        for a in range(a0, a1 + 1):
            for b in range(b0, b1 + 1):
                x, z = self.at(a, b)
                mk[x, z] = True
        return mk

    def bind(self, cs):
        self.cs = cs
        m = cs.m
        self.block = self.cells(-self.wing, self.wing, -self.inn, self.out)
        self.towers = []
        if self.flank:
            for s in (-1, 1):
                cx, cz = self.at(s * (self.wing + 1), self.out - 2)
                self.towers.append((cx, cz, V.disk(m, cx, cz, 9)))
        lo, hi = 2, 2 + 4
        self.stair = self.cells(*sorted((self.ss * lo, self.ss * (hi + 1))), -self.inn - 1, -self.inn - 1) | \
            self.cells(-1, 1, -self.inn - 1, -self.inn - 1)
        self.foot2d = self.block | self.stair
        for _, _, t in self.towers:
            self.foot2d |= t
        self.apron = self.cells(-2, 2, -self.inn - 4, -self.inn - 1) & ~self.stair    # the passage's inner mouth
        return self

    def mass(self):
        m = self.cs.m
        foot = BASIN if not self.cs.site[self.block].all() else self.floor - 1
        m.column(self.block, foot, self.deck + 1, FIELD)
        for cx, cz, t in self.towers:
            m.column(t & ~self.block, BASIN, self.deck + 5, FIELD)
        V.string_course(m, self.block, self.floor + 6, PB, ledge_stair=PBB_ST)
        for cx, cz, t in self.towers:
            V.string_course(m, t, self.floor + 6, PB, ledge_stair=PBB_ST)
        self.weather_mass = self.block
        self.weather_y = (self.floor + 1, self.deck)

    def storeys(self):
        cs, m = self.cs, self.cs.m
        y0 = self.floor + 1
        fx, fz = self.at(0, self.out)
        V.arch_door(m, fx, fz, y0, self.face, w=3, h=5, depth=self.out + self.inn + 1, frame=CHIS)
        V.portcullis(m, fx, fz, y0, self.face, w=3, h=5, t=1, lift=3)
        # the guardroom: 9 along the wall, 7 across, door toward the ward (contract opening (4, 0))
        corners = [self.at(a, b) for a in (-4, 4) for b in (-self.inn + 1, self.out - 1)]
        ox, oz = min(c[0] for c in corners), min(c[1] for c in corners)
        gy = y0 + 6
        cs.slot("guardroom", (ox, gy, oz), OPP[self.face], f"{self.label} guardroom")
        anchor = kit.floor_cell(kit.Placed("guardroom", (ox, gy, oz), OPP[self.face]), C.SLOTS["guardroom"])
        pts = [self.at(a, b) for a in (-1, 1) for b in (-self.inn + 1, self.out - 1)]
        xs = (min(p[0] for p in pts), max(p[0] for p in pts))
        zs = (min(p[1] for p in pts), max(p[1] for p in pts))
        V.murder_holes(m, xs[0], xs[1] + 1, zs[0], zs[1] + 1, gy - 1, slab_name=PBB_SL, every=2)
        m.put(*anchor, PB)
        dx, dz = self.at(0, -self.inn)
        m.column(V._one(m, dx, dz), gy, gy + 2, AIR)
        # the forestair: a landing over the passage's inner mouth, then steps down along the wall face
        for a in (-1, 0, 1):
            m.put(*self._xyz(a, -self.inn - 1, gy - 1), PB)
        tx, tz = tan(self.face)
        up = {(1, 0): "east", (-1, 0): "west", (0, 1): "south", (0, -1): "north"}[(-tx * self.ss, -tz * self.ss)]
        for k in range(1, gy - y0 + 1):                       # the top step's top is the landing's surface
            a = self.ss * (1 + k)
            x, z = self.at(a, -self.inn - 1)
            y = gy - k
            m.column(V._one(m, x, z), y0, y, FIELD)
            m.put(x, y, z, V.stair(PBB_ST, up))
            m.notes.setdefault("straight", []).append((x, y, z))
            m.column(V._one(m, x, z), y + 1, y + 4, AIR)        # head room (a string course ledge sat here)
        for a in (-1, 0, 1):
            x, z = self.at(a, -self.inn - 1)
            m.column(V._one(m, x, z), gy, gy + 3, AIR)
        # the deck: a walk inside the machicolated parapet
        m.column(V.erode(self.block, 1), self.deck + 1, self.deck + 3, AIR)

    def _xyz(self, a, b, y):
        x, z = self.at(a, b)
        return x, y, z

    def link(self, ring):
        """ring's walk meets this gate's block (past the flanking tower, where the walk ran on through it): the
        block's deck is deck - walk rows above the walk, so that many stairs climb the last cells of the walk, up to the
        deck's own level, through the parapet's corner. Returns the stairs laid."""
        cs, m = self.cs, self.cs.m
        ends = ring.chan & nb4(self.block)
        rise = self.deck - ring.walk
        dist = {(int(x), int(z)): 0 for x, z in np.argwhere(ends)}
        front = list(dist)
        toward = {}
        for x, z in front:
            toward[(x, z)] = next(d for d, (dx, dz) in DIRV.items() if self.block[x + dx, z + dz])
        for d0 in range(1, max(rise, 1)):
            nxt = []
            for x, z in front:
                for d, (dx, dz) in DIRV.items():
                    c = (x - dx, z - dz)
                    if c not in dist and ring.chan[c]:
                        dist[c], toward[c] = d0, d
                        nxt.append(c)
            front = nxt
        for (x, z), d in sorted(dist.items()):
            y = ring.walk + rise - d
            m.column(V._one(m, x, z), ring.walk, y, FIELD)
            m.put(x, y, z, V.stair(PBB_ST, toward[(x, z)]))
            m.box(x, y + 1, z, x + 1, y + 4, z + 1, AIR)
            m.notes.setdefault("straight", []).append((x, y, z))
        for x, z in dist:
            if dist[(x, z)] == 0:
                fx, fz = DIRV[toward[(x, z)]]
                m.box(x + fx, self.deck + 1, z + fz, x + fx + 1, self.deck + 4, z + fz + 1, AIR)
        return len(dist)

    def trim(self):
        m = self.cs.m
        V.machicolate(m, self.block, self.deck + 1, PBB_SL, PBB_ST, PB, FIELD, cap=V.slab(PBB_SL), height=2)
        for cx, cz, t in self.towers:
            if not self.cs.site[t].all():
                talus(m, t, LAVA_LO, PLINTH, rows=5, width=2)

    def roofs(self):
        m = self.cs.m
        for cx, cz, t in self.towers:
            V.platform_cone(m, cx, cz, self.deck + 6, 9, PB, FIELD, ROOF, setback=1, cap=V.slab(PBB_SL),
                            finial=FINIAL)

    def decor(self):
        m = self.cs.m
        for a in (-self.wing + 1, self.wing - 1):
            m.put(*self._xyz(a, self.out - 1, self.deck + 1), BRAZIER)


# ---------------------------------------------------------------- barbican, bridge, causeway
class Barbican(Part):
    """An outer gate court in front of a gatehouse (plan types 1 and 4): two walls running out over the lava on their
    own mole, a front wall with a pointed gate and two small solid turrets."""

    def __init__(self, label, gate, length=8):
        self.label, self.g, self.L = label, gate, length

    def bind(self, cs):
        g = self.g
        b0, b1 = g.out + 3, g.out + self.L
        self.floor = g.cells(-5, 5, g.out + 1, b1) & ~g.foot2d
        self.walls = g.cells(-5, -4, b0, b1) | g.cells(4, 5, b0, b1) | g.cells(-5, 5, b1 - 1, b1)
        self.court = g.cells(-1, 1, g.out + 1, b0 - 1) | g.cells(-3, 3, b0, b1 - 2)
        self.front = g.at(0, b1)
        self.turrets = [g.at(s * 5, b1) for s in (-1, 1)]
        self.foot2d = self.floor
        self.end = b1
        return self

    def mass(self):
        m, g = self.cs.m, self.g
        m.column(self.floor, BASIN, g.floor + 1, PLINTH)
        m.column(self.walls, g.floor + 1, g.floor + 9, FIELD)
        for cx, cz in self.turrets:
            m.column(V.disk(m, cx, cz, 5), BASIN, g.floor + 12, FIELD)
        m.column(self.court, g.floor + 1, g.floor + 1 + WARD_AIR, AIR)
        self.weather_mass = self.walls

    def storeys(self):
        m, g = self.cs.m, self.g
        fx, fz = self.front
        V.arch_door(m, fx, fz, g.floor + 1, g.face, w=3, h=5, depth=2, frame=CHIS)

    def trim(self):
        m, g = self.cs.m, self.g
        top = g.floor + 9
        merl = self.walls & ((m.X + m.Z) % 2 == 0)
        m.layer(top, merl, FIELD)
        m.layer(top + 1, merl, V.slab(PBB_SL))
        talus(m, self.floor, LAVA_LO, PLINTH, rows=g.floor - LAVA_LO, width=2)
        for cx, cz in self.turrets:
            V.cone(m, cx, cz, g.floor + 12, 2.5, ROOF, pitch=2.0, eave=1, finial=FENCE, inside=None)


class Bridge(Part):
    """The way over the lava from (x, z) on `face` (outward) to the model's edge: an arched bridge on piers (or a solid
    causeway with a battered side). Its outer end is where the reach check starts."""

    def __init__(self, label, x, z, face, floor=WF, causeway=False, span=7):
        self.label, self.x, self.z, self.face, self.floor, self.causeway, self.span = label, x, z, face, floor, \
            causeway, span

    def bind(self, cs):
        m = cs.m
        fx, fz = DIRV[self.face]
        tx, tz = tan(self.face)
        n = 0
        cells = []
        while True:
            x, z = self.x + fx * n, self.z + fz * n
            if not (1 <= x <= SIDE - 2 and 1 <= z <= SIDE - 2):
                break
            cells.append((n, x, z))
            n += 1
        self.cells, self.t = cells, (tx, tz)
        mk = np.zeros((m.W, m.D), bool)
        for _, x, z in cells:
            for a in range(-2, 3):
                mk[x + tx * a, z + tz * a] = True
        self.foot2d = mk
        self.n = n
        return self

    def mass(self):
        cs, m = self.cs, self.cs.m
        tx, tz = self.t
        y = self.floor
        for n, x, z in self.cells:
            for a in range(-2, 3):
                cx, cz = x + tx * a, z + tz * a
                if self.causeway:
                    m.column(V._one(m, cx, cz), BASIN, y + 1, PLINTH if abs(a) == 2 else PAVE)
                else:
                    m.column(V._one(m, cx, cz), y - 1, y + 1, PAVE if abs(a) < 2 else FIELD)
                    if n % self.span in (0, 1):
                        m.column(V._one(m, cx, cz), BASIN, y - 1, PLINTH)
                    elif n % self.span in (2, self.span - 1):
                        m.put(cx, y - 2, cz, V.stair(PBB_ST, self.face if n % self.span == self.span - 1
                                                     else OPP[self.face], "top"))
                if abs(a) == 2:
                    m.put(cx, y + 1, cz, V.wall_state(PBB_WALL))
        start = np.zeros((m.W, m.D), bool)
        _, x, z = self.cells[-1]
        for a in (-1, 0, 1):
            start[x + tx * a, z + tz * a] = True
        cs.start = start
        cs.ground = y + 1
        cs.notes.append(f"{self.label}: {self.n} cells to the edge ({'causeway' if self.causeway else 'bridge'})")

    def trim(self):
        if self.causeway:
            talus(self.cs.m, self.foot2d, LAVA_LO, PLINTH, rows=self.floor - LAVA_LO, width=2)


# ---------------------------------------------------------------- ward buildings (wings)
class Attic:
    """item 4: a roof space: mask, the 3-D AIR cells that are its; y0, its walking row; doors, the cells cut in or
    out of it (the only way roof_open allows)."""

    def __init__(self, label, mask, y0):
        self.label, self.mask, self.y0 = label, mask, y0
        self.doors = set()


class Wing(Part):
    """A ward building round a wing slot: walls one thick, a steep ridged gable, buttress bays with fence-glazed
    windows, a pointed door at the slot's opening (contract (W // 2, 0) on the front). back: a solid back range from
    one wall to the curtain (x0, x1, z0, z1 half-open) under the same roof - a logis lining the inner face when the
    slot itself must keep to its tile (T3).
    doors on both long sides where the ground outside is free ward, a porch on each door, a roof space written
    AIR and walked to by a stair up a gable end (or a ladder), and a dressed roof."""

    def __init__(self, label, kind, origin, front, base=WF, back=None):
        self.label, self.kind, self.origin, self.front, self.base, self.back = label, kind, origin, front, base, back
        self.sides, self.route, self.attic = [], None, None

    def bind(self, cs):
        m = cs.m
        st = C.SLOTS[self.kind]
        (x0, _, z0), (x1, _, z1) = kit.box(kit.Placed(self.kind, self.origin, self.front), st.size)
        self.box = (x0, z0, x1, z1)
        self.walls = V.rect(m, x0 - 1, x1 + 1, z0 - 1, z1 + 1)
        self.roof_rect = (x0 - 1, x1 + 1, z0 - 1, z1 + 1)
        self.foot2d = self.walls.copy()
        if self.back is not None:
            self.backm = V.rect(m, *self.back)
            self.foot2d |= self.backm
            r = self.roof_rect
            self.roof_rect = (min(r[0], self.back[0]), max(r[1], self.back[1]), min(r[2], self.back[2]),
                              max(r[3], self.back[3]))
        self.H = st.size[1]
        x0, x1, z0, z1 = self.roof_rect
        self.axis = "x" if (x1 - x0) >= (z1 - z0) else "z"
        self.y0 = self.base + self.H + 2                    # the roof's first row: the roof space's walking row
        return self

    def gable(self):
        """gable()'s rect, row, axis, pitch and eave."""
        return (*self.roof_rect, self.y0, self.axis, 2.0, 1)

    def door(self, i):
        """Opening i: (x, z) of the wall cell, the outward face, the room's edge cell."""
        st = C.SLOTS[self.kind]
        p = kit.Placed(self.kind, self.origin, self.front)
        o = st.openings[i]
        wx, _, wz = (int(v) for v in kit.to_parent(p, st.size, *((o[0], 0, o[1]))))
        ix, iz = kit._inward(o, st.size[0], st.size[2])
        qx, _, qz = (int(v) for v in kit.to_parent(p, st.size, ix, 0, iz))
        fx, fz = wx - qx, wz - qz
        return (wx + fx, wz + fz), V.NAME_OF[(fx, fz)], (wx, wz)

    def mass(self):
        m = self.cs.m
        m.column(self.walls, self.base - 1, self.base + self.H + 2, FIELD)
        if self.back is not None:
            m.column(self.backm, self.base - 1, self.base + self.H + 2, FIELD)
        self.weather_mass = self.walls
        self.weather_y = (self.base + 1, self.base + self.H + 1)

    def storeys(self):
        cs, m = self.cs, self.cs.m
        y0 = self.base + 1
        cs.slot(self.kind, (self.origin[0], y0, self.origin[2]), self.front, self.label)
        (wx, wz), _, _ = self.door(0)
        V.arch_door(m, wx, wz, y0, self.front, w=3, h=4, depth=1, frame=CHIS)
        for d in self.sides:
            (x, z), face = d["wall"], d["face"]
            V.arch_door(m, x, z, y0, face, w=3, h=4, depth=1, frame=CHIS)

    def bays(self):
        m = self.cs.m
        x0, z0, x1, z1 = self.box
        long_x = (x1 - x0) >= (z1 - z0)
        sides = (("north", z0 - 1), ("south", z1)) if long_x else (("west", x0 - 1), ("east", x1))
        lo, n = (x0, x1 - x0) if long_x else (z0, z1 - z0)
        spans = set()                                       # item 3: a door's three cells and its frame carry no window
        for d in self.sides:
            (x, z), face = d["wall"], d["face"]
            tx, tz = tan(face)
            spans |= {(x + tx * a, z + tz * a) for a in range(-2, 3)}
        for face, c in sides:
            fx, fz = DIRV[face]
            for kind, s, w in V.repeat_split(n, bay=4, pier=1):
                u = lo + s
                if kind == "pier":
                    x, z = (u, c) if long_x else (c, u)
                    if m.get(x + fx, self.base + 2, z + fz) <= AIR and m.get(x + fx, self.base, z + fz) > AIR:
                        V.buttress(m, x, z, face, self.base + 1, self.base + self.H, PB, depth=1, cap_stair=PBB_ST)
                else:
                    x, z = (u + w // 2, c) if long_x else (c, u + w // 2)
                    if (x, z) in spans:
                        continue
                    rows = range(self.base + 2, self.base + 5)
                    if all(m.get(x + fx, y, z + fz) <= AIR for y in rows):
                        # the wall is one thick: a fence in it would sit beside the room's cavity, its join then
                        # depending on the room drawn (kit T6 beside_cavity; a read-back in game). The
                        # opening is cut and the fence grille stands one cell out, in front of it.
                        for y in rows:
                            m.put(x, y, z, AIR)
                            m.put(x + fx, y, z + fz, FENCE)
                        m.notes["windows"].append({"kind": "light", "x": x, "z": z, "y0": self.base + 2, "h": 3, "w": 1,
                                                   "face": face, "cols": [(x, z)]})

    def roofs(self):
        cs, m = self.cs, self.cs.m
        x0, x1, z0, z1, y0, axis, pitch, eave = self.gable()
        self.top = V.gable(m, x0, x1, z0, z1, y0, ROOF, axis=axis, pitch=pitch, eave=eave, ridge=WART, end=FIELD,
                           underlay_slab=NB_SL, inside=None)
        self.attic = Attic(f"roof {self.label}", V.roof_space(m, *self.gable()), y0)
        cs.attics.append(self.attic)
        attic_lamps(cs, self.attic, self.gable(), cs.decor_rng(f"{self.label} lamps"))

    def build_route(self, seen):
        """The way into the roof space: outside the gable end, a stair along the wall (or a ladder), a door in the end wall
        at the roof's floor. The stair stands on solid masonry, as the gatehouse's forestair does. No way fits: the roof
        goes back to OMIT, as an earlier version built it, and says so; a wing's roof is not worth a door that goes nowhere."""
        cs, m = self.cs, self.cs.m
        r = self.route = _route(cs, self, seen)
        if r is None:
            m.B[self.attic.mask] = OMIT
            cs.attics.remove(self.attic)
            self.attic = None
            cs.notes.append(f"{self.label}: no way up to the roof space, left OMIT")
            return
        y0, base, (ox, oz) = self.y0, self.base, r["out"]
        (lx, lz), d = r["landing"], r["door"]
        for k in range(3):
            m.put(d[0], y0 + k, d[1], AIR)
            self.attic.doors.add((d[0], y0 + k, d[1]))
        if r["kind"] == "ladder":
            m.box(lx, base + 1, lz, lx + 1, y0, lz + 1, f"{LADDER_BLOCK}[facing={V.NAME_OF[(ox, oz)]},waterlogged=false]")
            m.box(lx, y0, lz, lx + 1, y0 + 3, lz + 1, AIR)
            cs.notes.append(f"{self.label}: a ladder to the roof space at ({lx}, {lz})")
            return
        m.column(V._one(m, lx, lz), base + 1, y0, FIELD)
        m.box(lx, y0, lz, lx + 1, y0 + 3, lz + 1, AIR)
        for (x, z), Y in r["steps"]:
            m.column(V._one(m, x, z), base + 1, Y, FIELD)
            m.put(x, Y, z, V.stair(PBB_ST, r["up"]))
            m.box(x, Y + 1, z, x + 1, Y + 4, z + 1, AIR)
            m.notes.setdefault("straight", []).append((x, Y, z))
        cs.notes.append(f"{self.label}: a stair of {len(r['steps'])} up the {r['end']} gable end to the roof space")

    def decor(self):
        cs = self.cs
        dress_roof(cs, self.roof_rect, self.y0, self.axis, 2.0, 1, self.top, cs.decor_rng(f"{self.label} roof"), self.attic)

    def finish_doors(self):
        """After every way in is cut: a side door a player cannot walk up to from outside is walled again and reported
        (section 12.1); then the porches."""
        cs, m = self.cs, self.cs.m
        y0 = self.base + 1
        live = wing_door_cells(self)
        for d in list(self.sides):
            if d["wall"] not in live:
                (x, z), face = d["wall"], d["face"]
                tx, tz = tan(face)
                for a in (-1, 0, 1):
                    m.box(x + tx * a, y0, z + tz * a, x + tx * a + 1, y0 + 4, z + tz * a + 1, FIELD, where="empty")
                self.sides.remove(d)
                cs.notes.append(f"{self.label}: the {face} door leads nowhere: walled")
        for d in [self.front_door] + self.sides:
            if d["porch"]:
                V.porch(m, *d["wall"], y0, d["face"], PORCH_POST, PB, NB_ST, WART_SLAB)


# ---------------------------------------------------------------- plan types
def _towers_on(cs, specs):
    for t in specs:
        cs.add(t.bind(cs))
        cs.towers.append(t)


def plan_concentric(cs):
    """Plan type 1 (Beaumaris): a low outer curtain with round corner towers and D-towers, a ward 14-18 wide, a taller
    inner enceinte whose one side is the keep (2 x 1 tiles on the seam x 64), gatehouses facing different ways, a
    barbican and a bridge over the lake. Seed 1 turns the plan about the z axis (keep south, gates west / north)."""
    rng, flip = cs.rng, cs.seed % 2 == 1

    def Z(z):
        return SIDE - 1 - z if flip else z

    def F(d):
        return {"north": "south", "south": "north"}.get(d, d) if flip else d

    def X(x):
        return SIDE - 1 - x if flip else x

    def FX(d):
        return {"east": "west", "west": "east"}.get(d, d) if flip else d

    s = rng.randint(12, 13)                                  # skirt: 10-14 of open lava past the talus foot
    sg = 15                                                   # the gate side: room for the barbican and the bridge
    lo, hi = s, SIDE - 1 - s
    # canonical frame: keep north, outer gate east, inner gate south; seed 1 flips z and x
    xo0, xo1, zo0, zo1 = lo + 3, SIDE - 1 - sg - 3, lo + 3, hi - 3
    oz = 43
    cs.keep = Keep(64, oz if not flip else SIDE - 1 - (oz + 20), doors=(F("south"),), free=("north", "south"),
                   spire=rng.randint(*SPIRE), flyers=rng.random() < 0.5)
    k = cs.keep
    site_pts = [(X(lo), Z(lo)), (X(SIDE - 1 - sg), Z(lo)), (X(SIDE - 1 - sg), Z(hi)), (X(lo), Z(hi))]
    outer = [(X(xo0), Z(zo0)), (X(xo1), Z(zo0)), (X(xo1), Z(zo1)), (X(xo0), Z(zo1))]
    ward_pts = [(X(xo0 + 2), Z(zo0 + 2)), (X(xo1 - 2), Z(zo0 + 2)), (X(xo1 - 2), Z(zo1 - 2)), (X(xo0 + 2), Z(zo1 - 2))]
    cs.add(Site(site_pts, ward_pts, isles=rng.randint(8, 12)).bind(cs))
    cs.add(k.bind(cs))
    # inner enceinte: corner towers SW / SE (canonical), the keep closes the north side
    xi0, xi1, zi1 = 42, 85, 87
    t_out = rng.choice((4, 4, 5))
    walk_o, walk_i = WF + 15, WF + 21                       # walk levels: a landing + 3 (outer / inner = 0.71)
    turret_cw = {"N": "east", "E": "south", "S": "west", "W": "north"}

    def tw(label, x, z, d, floors, side, walks):
        t = FX(F(turret_cw[side]))
        return Tower(label, snap(X(x), d), snap(Z(z), d), d, floors, t, walks=walks)

    inner_d = rng.choice((13, 13, 15))
    specs = [tw("inner SW", xi0, zi1, inner_d, 5, "W", (walk_i,)), tw("inner SE", xi1, zi1, inner_d, 5, "S", (walk_i,)),
             tw("outer NW", xo0, zo0, 11, t_out, "N", (walk_o,)), tw("outer NE", xo1, zo0, 11, t_out, "E", (walk_o,)),
             tw("outer SE", xo1, zo1, 11, t_out, "S", (walk_o,)), tw("outer SW", xo0, zo1, 11, t_out, "W", (walk_o,))]
    _towers_on(cs, specs)
    # gates: the outer one east (canonical), the inner one south: they face different ways (DESIGN)
    gz = rng.choice((76, 80, 84))
    g_out = Gate("outer gate", X(xo1), Z(gz), FX("east"), out=2, inn=6, deck=walk_o + 1).bind(cs)
    cs.add(g_out)
    gx = rng.choice((56, 58))
    g_in = Gate("inner gate", X(gx), Z(zi1), F("south"), out=3, inn=5, flank=False, deck=walk_i + 1,
                stair_side=-1).bind(cs)
    cs.add(g_in)
    # D-towers on the outer sides where they fit (N at x 48 or 80, S, W at z 48 or 80; E clear of the gate)
    for side, cands in (("N", [(48, zo0), (80, zo0)]), ("S", [(48, zo1), (80, zo1)]), ("W", [(xo0, 48), (xo0, 80)]),
                        ("E", [(xo1, 48)])):
        rng.shuffle(cands)
        for x, z in cands[:rng.randint(1, 2)]:
            t = tw(f"outer {side} D{len(cs.towers)}", x, z, 11, t_out, side, (walk_o,)).bind(cs)
            if cs.fits(t, 2, t.capdisk | t.apron):
                cs.add(t)
                cs.towers.append(t)
    barb = Barbican("barbican", g_out, length=7).bind(cs)
    cs.add(barb)
    bx, bz = g_out.at(0, barb.end + 1)
    cs.add(Bridge("bridge", bx, bz, FX("east")).bind(cs))
    # curtains
    cs.add(Ring("outer curtain", outer, 1, walk_o, foot=BASIN).bind(cs))
    inner = [(X(xi0), Z(oz + 16)), (X(xi1), Z(oz + 16)), (X(xi1), Z(zi1)), (X(xi0), Z(zi1))]
    cs.add(Ring("inner curtain", inner, 2, walk_i, built=[1, 2, 3]).bind(cs))
    # wings in the outer ward, lying along the outer curtain
    _wings(cs, rng.randint(2, 4))


def _wings(cs, n, kinds=("wing_l", "wing_s", "wing_s", "wing_l"), hug=False, base=WF):
    """Place up to n ward buildings, in the order of `kinds`, each where its box, walls and the ground before its door
    are free ward at floor `base` and the box lies in ONE tile (T3); hug: only along a curtain (logis lining the inner
    faces)."""
    placed, backed = 0, 0
    rings = np.isin(cs.claim, [p.id for p in cs.parts if isinstance(p, Ring)])
    for want in kinds[:n]:
        got = _wing(cs, want, placed, rings if hug else None, base)
        backed += got
        if hug and not got:                                 # no curtain to line here: a free-standing range instead
            got = _wing(cs, want, placed, None, base)
        placed += got
    cs.notes.append(f"wings: {placed} of {n} placed" + (f" ({backed} lining a curtain)" if hug else ""))


def _wing(cs, kind, i, rings=None, base=WF):
    rng, m = cs.rng, cs.m
    cand = [(front, x, z) for front in ("north", "east", "south", "west") for x in range(3, SIDE - 3)
            for z in range(3, SIDE - 3)]
    rng.shuffle(cand)
    for front, x, z in cand:
        st = C.SLOTS[kind]
        p = kit.Placed(kind, (x, base + 1, z), front)
        (x0, _, z0), (x1, _, z1) = kit.box(p, st.size)
        if x0 < 4 or z0 < 4 or x1 > SIDE - 4 or z1 > SIDE - 4 or not in_tile((x0, z0), (x1 - 1, z1 - 1)):
            continue
        sl = (slice(x0 - 2, x1 + 2), slice(z0 - 2, z1 + 2))      # the walls and one cell of clearance
        if (cs.claim[sl] != 0).any() or not cs.ward[sl].all() or (cs.ward_floor[sl] != base).any():
            continue
        back = None
        if rings is not None:                                     # hug: a back range out to the curtain's band
            back = _back_range(cs, rings, (x0 - 1, x1 + 1, z0 - 1, z1 + 1), front)
            if back is None:
                continue
        walls = V.rect(m, x0 - 1, x1 + 1, z0 - 1, z1 + 1)
        ox, oz = st.openings[0]
        wx, _, wz = kit.to_parent(p, st.size, ox, 0, oz)
        fx, fz = DIRV[front]
        tx, tz = tan(front)
        cells = [(int(wx) + fx * k + tx * a, int(wz) + fz * k + tz * a) for k in range(2, 6) for a in (-1, 0, 1)]
        if any(not (2 <= a < SIDE - 2 and 2 <= b < SIDE - 2) for a, b in cells):
            continue
        apron = np.zeros_like(walls)
        for a, b in cells:
            apron[a, b] = True
        if not cs.free(apron, 0) or (apron & walls).any():
            continue
        w = Wing(f"wing {i} {kind}", kind, (x, base + 1, z), front, base=base, back=back).bind(cs)
        cs.add(w)
        cs.add(_Apron(apron, f"wing {i} apron"))
        return 1
    return 0


def wing_works(cs):
    """item 3, plan time, after every part is placed so that no claim moves a part (section 12.1 had these in _wing: a
    claim there can refuse a later wing): each wing's side doors where the ground outside is free ward, and its porches
    where they fit. What is chosen here is claimed, so nothing is built on it. The way up to the roof is _route's."""
    wings = [p for p in cs.parts if isinstance(p, Wing)]
    for w in wings:
        _side_doors(cs, w)
    for w in wings:
        _porches(cs, w)
    return cs


def _ground(cs, w, cells):
    """True when every cell is free ward ground at the wing's floor."""
    return all(2 <= a < SIDE - 2 and 2 <= b < SIDE - 2 and cs.claim[a, b] == 0 and cs.ward[a, b]
               and cs.ward_floor[a, b] == w.base for a, b in cells)


def _claim(cs, cells, label):
    mask = np.zeros((SIDE, SIDE), bool)
    for a, b in cells:
        mask[a, b] = True
    cs.add(_Apron(mask, label))


def _side_doors(cs, w):
    for i in (1, 2):
        wall, face, _ = w.door(i)
        fx, fz = DIRV[face]
        tx, tz = tan(face)
        lane = [(wall[0] + fx * k + tx * a, wall[1] + fz * k + tz * a) for k in (1, 2) for a in (-1, 0, 1)]
        if not w.walls[wall] or not _ground(cs, w, lane):
            cs.notes.append(f"{w.label}: no {face} door: the ground outside is not free ward")
            continue
        _claim(cs, lane, f"{w.label} {face} apron")
        w.sides.append({"i": i, "wall": wall, "face": face, "lane": lane, "porch": False})


def _porches(cs, w):
    """A porch needs room: five wide and four deep of free ground before the door. A court too tight for one keeps the
    plain door: a porch's posts closed one off between two wings (long_axis_1, first run)."""
    wall, face, _ = w.door(0)
    fx, fz = DIRV[face]
    tx, tz = tan(face)
    own = {(wall[0] + fx * k + tx * a, wall[1] + fz * k + tz * a) for k in range(1, 5) for a in (-1, 0, 1)}
    w.front_door = {"wall": wall, "face": face, "lane": sorted(own), "porch": False}
    for d in [w.front_door] + w.sides:
        wall, face = d["wall"], d["face"]
        fx, fz = DIRV[face]
        tx, tz = tan(face)
        own = set(d["lane"])
        cells = [(wall[0] + fx * k + tx * a, wall[1] + fz * k + tz * a) for k in range(1, 5) for a in range(-2, 3)]
        free = [c for c in cells if c not in own]
        if _ground(cs, w, free) and all(cs.ward[c] and cs.ward_floor[c] == w.base for c in cells):
            _claim(cs, free, f"{w.label} {face} porch")
            d["porch"] = True


def _route(cs, w, seen):
    """The way up to the roof space (section 12.1), chosen once the castle stands, so the flood (seen) says the foot can be
    walked to: a pocket behind a buttress cannot. Up a gable end, the end away from the front door first: a straight stair
    against the wall to a landing before a door in the end wall (16 of 19 as built), else a ladder on the wall. None when
    neither fits. Only free ground: claims keep it off door aprons and porches."""
    m = cs.m
    x0, x1, z0, z1, y0, axis, pitch, eave = w.gable()
    if axis == "x":
        ends = (("west", x0, lambda a, u: (a, u)), ("east", x1 - 1, lambda a, u: (a, u)))
        lo, hi = z0, z1
    else:
        ends = (("north", z0, lambda a, u: (u, a)), ("south", z1 - 1, lambda a, u: (u, a)))
        lo, hi = x0, x1
    ends = sorted((e for e in ends if e[0] != w.front), key=lambda e: e[0] != OPP[w.front])
    uc = (lo + hi - 1) // 2
    rise = y0 - (w.base + 1)
    h = 2 * (w.base + 1)

    def free(c, y1):
        """Free ground at (x, z): unclaimed and paved at the wing's floor, nothing from there up to row y1."""
        return cs.claim[c] == 0 and cs.ward[c] and cs.ward_floor[c] == w.base and m.get(c[0], w.base, c[1]) > AIR and \
            all(m.get(c[0], r, c[1]) <= AIR for r in range(w.base + 1, y1 + 1))
    for kind in ("stair", "ladder"):
        for name, a, at in ends:
            out = 1 if name in ("east", "south") else -1
            ox, oz = DIRV[name]
            for s_ in (1, -1):
                for off in (4, 3, 2, 1, 0):
                    ud = uc + s_ * off
                    door, inner, landing = at(a, ud), at(a - out, ud), at(a + out, ud)
                    if not all(w.attic.mask[inner[0], y0 + k, inner[1]] for k in range(3)) or \
                            not all(V.full_solid(m.string(m.get(door[0], y0 + k, door[1]))) for k in range(3)):
                        continue
                    if not free(landing, y0 + 2):
                        continue
                    if kind == "ladder":
                        if (*landing, h) in seen:
                            return {"kind": kind, "out": (ox, oz), "landing": landing, "door": door, "end": name}
                        continue
                    steps = [(at(a + out, ud - s_ * j), y0 - j) for j in range(1, rise + 1)]
                    if not all(free(c, y + 3) for c, y in steps):
                        continue
                    # the foot: on along the wall, or, where a turret stands there, off the first step's side
                    for foot in (at(a + out, ud - s_ * (rise + 1)), at(a + 2 * out, ud - s_ * rise)):
                        if (*foot, h) in seen and free(foot, w.base + 3):
                            up = V.NAME_OF[(at(0, s_)[0] - at(0, 0)[0], at(0, s_)[1] - at(0, 0)[1])]
                            return {"kind": kind, "out": (ox, oz), "landing": landing, "door": door, "end": name,
                                    "steps": steps, "up": up}
    return None


def _back_range(cs, rings, walls, front, reach=12):
    """The rect between a wing's walls (x0, x1, z0, z1 half-open) and a curtain band within `reach` on a side that is
    not its front and runs along it, every cell free ward; None when no side meets a curtain."""
    x0, x1, z0, z1 = walls
    best = None
    for side in ("north", "south", "east", "west"):
        if side == front:
            continue
        dx, dz = DIRV[side]
        for k in range(1, reach + 1):
            if dx:
                c = x1 - 1 + k if dx > 0 else x0 - k
                strip = (slice(c, c + 1), slice(z0, z1))
            else:
                c = z1 - 1 + k if dz > 0 else z0 - k
                strip = (slice(x0, x1), slice(c, c + 1))
            if not (0 < c < SIDE - 1):
                break
            if rings[strip].any():
                if k > 1:
                    if dx:
                        r = (x1, c, z0, z1) if dx > 0 else (c + 1, x0, z0, z1)
                    else:
                        r = (x0, x1, z1, c) if dz > 0 else (x0, x1, c + 1, z0)
                    if best is None or k < best[0]:
                        best = (k, r)
                break
            if (cs.claim[strip] != 0).any() or not cs.site[strip].all():
                break
    return None if best is None else best[1]


# ---------------------------------------------------------------- small masses: blocks, junction turrets, a motte, a zwinger
class Block(Part):
    """A solid rectangular mass [x0, x1) x [z0, z1) from `foot` to row `top`, crenellated (the link between a keep and
    the curtain it backs onto)."""
    shares = True

    def __init__(self, label, x0, x1, z0, z1, top, foot=WF - 1):
        self.label, self.box_, self.top, self.foot = label, (x0, x1, z0, z1), top, foot

    def bind(self, cs):
        self.mask = V.rect(cs.m, *self.box_)
        self.foot2d = self.mask
        return self

    def mass(self):
        m = self.cs.m
        self.mine = self.mask & (self.cs.claim == self.id)
        m.column(self.mine, self.foot, self.top + 1, FIELD)
        self.weather_mass = self.mine
        self.weather_y = (WF + 1, self.top)

    def trim(self):
        m = self.cs.m
        merl = self.mine & V.ring(self.mask, 1) & ((m.X + m.Z) % 2 == 0)
        m.layer(self.top + 1, merl, FIELD)
        m.layer(self.top + 2, merl, V.slab(PBB_SL))


class JTurret(Part):
    """A shell-only turret (no slot) crowding a junction (plan type 3, DESIGN section 3): a solid round shaft with a
    string course and a 2:1 cone on an eave with its slab underlay."""
    shares = True

    def __init__(self, label, cx, cz, top, d=7, foot=WF - 1):
        self.label, self.cx, self.cz, self.top, self.d, self.foot = label, cx, cz, top, d, foot

    def bind(self, cs):
        self.mask = V.disk(cs.m, self.cx, self.cz, self.d)
        self.foot2d = self.mask
        return self

    def mass(self):
        m = self.cs.m
        m.column(self.mask, self.foot, self.top + 1, FIELD)
        V.string_course(m, self.mask, self.top - 6, PB, ledge_stair=PBB_ST)
        self.weather_mass = self.mask
        self.weather_y = (WF + 1, self.top)
        self.weather_n = 4

    def roofs(self):
        m = self.cs.m
        V.cone(m, self.cx, self.cz, self.top + 1, self.d / 2, ROOF, pitch=2.4, eave=1, underlay_slab=NB_SL,
               finial=FINIAL, inside=None)


class Terrace(Part):
    """A raised platform inside the site (plan type 4's motte): solid polished and smooth basalt from the lower ward to
    `floor`, paved, ward air over it, battered down into the lower ward except where another part claims the ground (the
    zwinger runs along its foot)."""
    shares = True

    def __init__(self, label, pts, floor, low):
        self.label, self.pts, self.floor, self.low = label, pts, floor, low

    def bind(self, cs):
        m = cs.m
        self.mask = in_poly(m.X.astype(float), m.Z.astype(float), self.pts)
        cs.ward_floor[self.mask] = self.floor
        return self

    def mass(self):
        m = self.cs.m
        m.column(self.mask, self.low + 1, self.floor + 1, MOTTE)
        m.column(V.erode(self.mask, 2), self.floor - 1, self.floor + 1, PAVE)
        m.column(self.mask, self.floor + 1, self.floor + 1 + WARD_AIR, AIR)
        self.weather_mass = self.mask
        self.weather_y = (self.low + 1, self.floor)

    def trim(self):
        m, cs = self.cs.m, self.cs
        n = self.floor - self.low
        for k in range(n):                                  # the battered revetment, clear of claimed ground
            w = 2 - (k * 3) // n
            if w <= 0:
                continue
            ring = V.dilate(self.mask, w) & ~self.mask & (cs.claim == 0)
            m.layer(self.low + 1 + k, ring, MOTTE, where="empty")


class Zwinger(Part):
    """The plan-4 approach (Hohenzollern): a walled lane along the motte's foot that turns twice - in from the lower ward
    through an arch at its far end, along the motte rising by stairs, then up into the upper gate. Lane cells x from xa
    (the arch end) to xb (the gate end), 3 wide from row z away from the motte (`face`), floor `low` + 1 at each step."""

    def __init__(self, label, xa, xb, z, low, high, steps, face="south"):
        self.label, self.xa, self.xb, self.z, self.low, self.high, self.steps = label, xa, xb, z, low, high, steps
        self.face = face
        self.east = xb > xa

    def h(self, x):
        return self.low + sum(1 for p in self.steps if (x >= p if self.east else x <= p))

    def bind(self, cs):
        m = cs.m
        fz = DIRV[self.face][1]
        lo, hi = sorted((self.xa, self.xb))
        zs = sorted((self.z, self.z + 2 * fz))
        self.lane = V.rect(m, lo, hi + 1, zs[0], zs[1] + 1)
        wz = self.z + 3 * fz
        end = self.xa - (1 if self.east else -1)
        self.wall = V.rect(m, lo - 1, hi + 2, wz, wz + 1) | V.rect(m, end, end + 1, zs[0], zs[1] + 1)
        self.foot2d = self.lane | self.wall
        return self

    def mass(self):
        m = self.cs.m
        top = self.high + 4
        m.column(self.wall, self.low - 1, top + 1, FIELD)
        for x, z in np.argwhere(self.lane):
            hx = self.h(int(x))
            m.column(V._one(m, int(x), int(z)), self.low - 1, hx + 1, PAVE)
            m.column(V._one(m, int(x), int(z)), hx + 1, hx + 4, AIR)
        self.weather_mass = self.wall
        self.weather_y = (self.low + 1, top)

    def storeys(self):
        m = self.cs.m
        up = "east" if self.east else "west"
        for p in self.steps:                                 # a stair on each rise: walked up, not jumped
            for x, z in np.argwhere(self.lane):
                if int(x) == p:
                    m.put(int(x), self.h(p), int(z), V.stair(PBB_ST, up))
                    m.notes.setdefault("straight", []).append((int(x), self.h(p), int(z)))
        fz = DIRV[self.face][1]
        ax = self.xa + (1 if self.east else -1)
        V.arch_door(m, ax, self.z + 3 * fz, self.low + 1, self.face, w=3, h=4, depth=1, frame=CHIS)

    def trim(self):
        m = self.cs.m
        merl = self.wall & ((m.X + m.Z) % 2 == 0)
        m.layer(self.high + 5, merl, FIELD)
        m.layer(self.high + 6, merl, V.slab(PBB_SL))


class Frame:
    """Canonical plan coordinates -> the model. Seed 1 of a plan type turns the plan half a turn (x, z -> 127 - x,
    127 - z): a rotation, so the stairs' handedness and the turrets' clockwise rule hold; the keep is built from its
    slots either way."""

    def __init__(self, flip):
        self.flip = flip

    def x(self, v):
        return SIDE - 1 - v if self.flip else v

    def z(self, v):
        return SIDE - 1 - v if self.flip else v

    def d(self, d):
        return OPP[d] if self.flip else d

    def p(self, pts):
        return [(self.x(a), self.z(b)) for a, b in pts]

    def oz(self, oz):
        return SIDE - 1 - (oz + 20) if self.flip else oz

    def rect(self, x0, x1, z0, z1):
        """A half-open rect [x0, x1) x [z0, z1) in canonical cells -> the model's half-open rect."""
        if not self.flip:
            return x0, x1, z0, z1
        return SIDE - x1, SIDE - x0, SIDE - z1, SIDE - z0


CW_TURRET = {"N": "east", "E": "south", "S": "west", "W": "north"}   # turrets clockwise along the ring: the ward
                                                                     # door (lane 9) then faces the ward


def _tower(f, label, x, z, d, floors, side, walks, base=WF):
    return Tower(label, snap(f.x(x), d), snap(f.z(z), d), d, floors, f.d(CW_TURRET[side]), walks=walks, base=base)


def _try_tower(cs, t, clearance=2):
    t.bind(cs)
    if cs.fits(t, clearance, t.capdisk | t.apron):
        cs.add(t)
        cs.towers.append(t)
        return True
    cs.notes.append(f"{t.label}: no room, left out")
    return False


def plan_quadrangle(cs):
    """Plan type 2 (Pierrefonds): one strong ring as an irregular quadrilateral, 8 towers ranked donjon (outer 15) and
    ordinary (11-13), the keep against the north curtain (a link block), logis wings lining the inner faces, and a
    two-tier wall-walk (a loopholed gallery inside the wall under the open walk) joining the towers' stair turrets."""
    rng = cs.rng
    f = Frame(cs.seed % 2 == 1)
    s = rng.randint(12, 13)
    j = [rng.randint(-2, 2) for _ in range(8)]
    nw, ne = (s + 7 + j[0], 24 + j[1] // 2), (SIDE - 1 - s - 7 + j[2], 24 + j[3] // 2)
    se, sw = (SIDE - 1 - s - 8 + j[4], 105 + j[5] // 2), (s + 8 + j[6], 106 + j[7] // 2)
    oz = 32
    walk, gal = WF + 15, WF + 9                               # the open walk and the gallery: landings + 3
    pts = [nw, ne, se, sw]
    site = [(min(nw[0], sw[0]) - 6, min(nw[1], ne[1]) - 6), (max(ne[0], se[0]) + 6, min(nw[1], ne[1]) - 6),
            (max(ne[0], se[0]) + 6, max(se[1], sw[1]) + 6), (min(nw[0], sw[0]) - 6, max(se[1], sw[1]) + 6)]
    site = [(max(s, min(SIDE - 1 - s, a)), max(s, min(SIDE - 1 - s, b))) for a, b in site]
    ward = [(a + (3 if a < 64 else -3), b + (3 if b < 64 else -3)) for a, b in pts]
    cs.add(Site(f.p(site), f.p(ward), isles=rng.randint(9, 13)).bind(cs))
    cs.keep = Keep(64, f.oz(oz), doors=(f.d("south"),), free=(f.d("south"),), spire=rng.randint(*SPIRE),
                   flyers=rng.random() < 0.6)
    cs.add(cs.keep.bind(cs))
    x0, x1, z0, z1 = f.rect(64 - 20, 64 + 20, 25, oz - 2)          # the link: the keep backs onto the north curtain
    cs.add(Block("keep link", x0, x1, z0, z1, walk).bind(cs))
    big = rng.sample(["SW", "SE"], rng.randint(1, 2))
    floors = 4
    specs = [("NW", nw, 11, "N"), ("NE", ne, 11, "E"), ("SE", se, 15 if "SE" in big else 13, "S"),
             ("SW", sw, 15 if "SW" in big else 13, "W")]
    for name, (x, z), d, side in specs:
        t = _tower(f, f"corner {name}", x, z, d, floors, side, (gal, walk))
        t.rank = "donjon" if d == 15 else "ordinary"
        _try_tower(cs, t, 1)
    # the gate on the south curtain, flanked; the bridge south
    gx = rng.choice((48, 52))
    gz = int(round(sw[1] + (se[1] - sw[1]) * (gx - sw[0]) / (se[0] - sw[0])))
    g = Gate("gate", f.x(gx), f.z(gz), f.d("south"), out=2, inn=6, deck=walk + 1, stair_side=1).bind(cs)
    cs.add(g)
    bx, bz = g.at(0, g.out + 1)
    cs.add(Bridge("bridge", bx, bz, f.d("south")).bind(cs))
    # side towers: two on the west, one on the east, one on the south (8 with the corners)
    for name, (x, z), side in (("W1", (None, 48), "W"), ("W2", (None, 80), "W"), ("E1", (None, 80), "E"),
                               ("S1", (80, None), "S")):
        if x is None:
            a, b = (nw, sw) if side == "W" else (ne, se)
            x = int(round(a[0] + (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1])))
        else:
            z = int(round(sw[1] + (se[1] - sw[1]) * (x - sw[0]) / (se[0] - sw[0])))
        _try_tower(cs, _tower(f, f"side {name}", x, z, 13, floors, side, (gal, walk)), 1)
    cs.add(Ring("curtain", f.p(pts), 2, walk, gallery=True).bind(cs))
    _wings(cs, rng.randint(3, 4), kinds=("wing_l", "wing_l", "wing_s", "wing_s"), hug=True)


def plan_long_axis(cs):
    """Plan type 3: gatehouse, great-hall range and keep in one line along z,
    a narrow bailey, turrets crowding the junctions, a causeway across the lava, and islands in rows either side. The
    plinth follows the long axis, so this plan's lake is a pool: 10-14 at the axis ends, wider along the long sides,
    where the islands stand in rows - a deliberate variation on DESIGN's 10-14 skirt."""
    rng = cs.rng
    f = Frame(cs.seed % 2 == 1)
    oz = 34
    xw, xe, zs = 41, 86, rng.choice((102, 104))
    walk = WF + 15
    site = [(34, 28), (93, 28), (93, zs + 7), (34, zs + 7)]
    ward = [(xw + 2, oz + 15), (xe - 2, oz + 15), (xe - 2, zs - 2), (xw + 2, zs - 2)]
    cs.add(Site(f.p(site), f.p(ward), isles=rng.randint(14, 18), rows=[f.x(v) for v in (12, 22, 105, 115)]).bind(cs))
    cs.keep = Keep(64, f.oz(oz), doors=(f.d("south"),), free=("north", "south"), spire=rng.randint(*SPIRE),
                   flyers=rng.random() < 0.7, roof_pitch=1.8)
    cs.add(cs.keep.bind(cs))
    floors = rng.choice((4, 5))
    for name, (x, z), side in (("W", (xw, 80), "W"), ("E", (xe, 80), "E")):   # the bailey's corners are the gate's
        _try_tower(cs, _tower(f, f"tower {name}", x, z, 13, floors, side, (walk,)), 1)   # flanks and turrets
    gx = rng.choice((56, 58)) if cs.seed % 2 == 0 else rng.choice((69, 71))
    g = Gate("gate", f.x(gx), f.z(zs), f.d("south"), out=2, inn=6, deck=walk + 1,
             stair_side=1 if gx < 64 else -1).bind(cs)
    cs.add(g)
    bx, bz = g.at(0, g.out + 1)
    cs.add(Bridge("causeway", bx, bz, f.d("south"), causeway=True).bind(cs))
    # the great-hall range on the axis between the gate and the keep (front toward the gate)
    hx = 52 if gx >= 64 else 65
    hz = 66 if zs == 104 else 65
    k = C.SLOTS["wing_l"]
    o = (hx, WF + 1, hz)
    if f.flip:
        o = (SIDE - (hx + k.size[0]), WF + 1, SIDE - (hz + k.size[2]))
    cs.add(Wing("great hall", "wing_l", o, f.d("south")).bind(cs))
    cs.add(Ring("curtain", f.p([(xw, oz + 15), (xe, oz + 15), (xe, zs), (xw, zs)]), 2, walk, built=[1, 2, 3]).bind(cs))
    # turrets crowding the junctions: keep and curtain, hall corners
    for name, (x, z), top in (("keep SW", (64 - 21, oz + 24), walk + 10), ("keep SE", (64 + 20, oz + 24), walk + 10),
                              ("bailey SW", (xw, zs), walk + 8), ("bailey SE", (xe, zs), walk + 8),
                              ("hall NW", (hx - 2, hz - 2), WF + 16), ("hall NE", (hx + 12, hz - 2), WF + 16),
                              ("hall SW", (hx - 2, hz + 22), WF + 14), ("hall SE", (hx + 12, hz + 22), WF + 14)):
        cs.add(JTurret(f"turret {name}", f.x(x), f.z(z), top, d=5 if name.startswith("hall") else 7).bind(cs))
    _wings(cs, rng.randint(1, 2), kinds=("wing_s", "wing_s"), hug=True)


def plan_keep_bailey(cs):
    """Plan type 4 (keep and bailey, Hohenzollern approach): the keep on a raised basalt motte at the north end, the
    bailey below it at a lower floor, and an approach that turns twice through a zwinger to the upper gate; a barbican
    and a bridge at the bailey gate."""
    rng = cs.rng
    f = Frame(cs.seed % 2 == 1)
    low = WF - 3                                            # the bailey floor, 1 above the lava's surface
    s, sg = rng.randint(12, 13), 15
    lo, hi, hz = s, SIDE - 1 - s, SIDE - 1 - sg
    oz = 34
    walk_b = low + PITCH + 3                                # the bailey curtain's walk: a landing + 3
    xo0, xo1, zo0, zo1 = lo + 3, hi - 3, lo + 3, hz - 3
    cs.add(Site(f.p([(lo, lo), (hi, lo), (hi, hz), (lo, hz)]),
                f.p([(xo0 + 2, zo0 + 2), (xo1 - 2, zo0 + 2), (xo1 - 2, zo1 - 2), (xo0 + 2, zo1 - 2)]),
                isles=rng.randint(8, 12), floor=low).bind(cs))
    motte = [(34, 24), (93, 24), (97, 30), (97, 72), (93, 76), (34, 76), (30, 72), (30, 30)]
    cs.add(Terrace("motte", f.p(motte), WF, low).bind(cs))
    cs.keep = Keep(64, f.oz(oz), doors=(f.d("south"),), free=(f.d("south"),), spire=rng.randint(*SPIRE),
                   flyers=False)
    cs.add(cs.keep.bind(cs))
    # the upper gate on the motte wall (block 9 deep: the guardroom's 7 inside), its zwinger along the motte's foot
    gx = rng.choice((72, 76))
    gzc = 72
    ug = Gate("upper gate", f.x(gx), f.z(gzc), f.d("south"), out=3, inn=5, flank=False, deck=WF + 12,
              stair_side=-1).bind(cs)
    cs.add(ug)
    zl = gzc + ug.out + 1
    xa = 40
    steps = sorted(rng.sample(range(xa + 6, gx - 3, 2), 3))
    cs.add(Zwinger("zwinger", f.x(xa), f.x(gx + 1), f.z(zl), low, WF, [f.x(p) for p in steps],
                   face=f.d("south")).bind(cs))
    cs.add(Ring("motte wall", f.p([(32, 27), (95, 27), (95, gzc), (32, gzc)]), 1, WF + 9).bind(cs))
    # the bailey: corner towers, side towers, the gate with its barbican and bridge
    floors = 4
    for name, (x, z), side in (("NW", (xo0, zo0), "N"), ("NE", (xo1, zo0), "E"), ("SE", (xo1, zo1), "S"),
                               ("SW", (xo0, zo1), "W"), ("W", (xo0, 84), "W"), ("E", (xo1, 84), "E")):
        _try_tower(cs, _tower(f, f"bailey {name}", x, z, 11, floors, side, (walk_b,), base=low), 1)
    gx2 = rng.choice((48, 52))
    g = Gate("bailey gate", f.x(gx2), f.z(zo1), f.d("south"), out=2, inn=6, deck=walk_b + 1, floor=low,
             stair_side=1).bind(cs)
    cs.add(g)
    barb = Barbican("barbican", g, length=7).bind(cs)
    cs.add(barb)
    bx, bz = g.at(0, barb.end + 1)
    cs.add(Bridge("bridge", bx, bz, f.d("south"), floor=low).bind(cs))
    cs.add(Ring("bailey curtain", f.p([(xo0, zo0), (xo1, zo0), (xo1, zo1), (xo0, zo1)]), 1, walk_b,
                foot=BASIN).bind(cs))
    _wings(cs, rng.randint(2, 3), kinds=("wing_l", "wing_s", "wing_s"), base=low)

class _Apron(Part):
    """Ground kept clear before a door (claimed, never built on)."""
    shares = True

    def __init__(self, mask, label="apron"):
        self.foot2d, self.label = mask, label


PLAN_FN = {"concentric": plan_concentric, "quadrangle": plan_quadrangle, "long_axis": plan_long_axis,
           "keep_bailey": plan_keep_bailey}


# ---------------------------------------------------------------- blueprints
def blueprint(plan, seed, pal):
    cs = Castle(plan, seed, pal)
    PLAN_FN[plan](cs)
    wing_works(cs)
    cs.build()
    bp = kit.Blueprint(cs.name, cs.m.B.copy(), be=dict(cs.be), slots=[p for p, _ in cs.slots])
    return bp, cs


def blueprints(pal, only=None):
    out = []
    for plan in PLANS:
        for seed in SEEDS:
            if plan in PLAN_FN and (only is None or f"{plan}_{seed}" in only):
                out.append(blueprint(plan, seed, pal))
    return out


# ---------------------------------------------------------------- checks the grammar owns (the kit owns the rest)
def validate(cs) -> list:
    """Every reason this shell may not ship, from the grammar's side (empty = OK): slot volumes AIR, slots inside one
    tile and pairwise disjoint per tile, the margin OMIT, the T11 palette, the heights (spire, tower ratio, roof)."""
    B, pal = cs.m.B, cs.pal
    errs = []
    if (B[0] != OMIT).any() or (B[-1] != OMIT).any() or (B[:, :, 0] != OMIT).any() or (B[:, :, -1] != OMIT).any():
        errs.append("T14 the 1-cell margin is written")
    if (cs.res & (B != AIR)).any():
        errs.append(f"T13 {int((cs.res & (B != AIR)).sum())} slot cell(s) not AIR")
    boxes = {}
    for p, label in cs.slots:
        st = C.SLOTS[p.kind]
        lo, hi = kit.box(p, st.size)
        t = (lo[0] // TILE, lo[2] // TILE)
        if ((hi[0] - 1) // TILE, (hi[2] - 1) // TILE) != t:
            errs.append(f"T3 {label} crosses a tile seam")
        for l2, (a, b) in boxes.get(t, []):
            if all(lo[i] < b[i] and a[i] < hi[i] for i in range(3)):
                errs.append(f"T3 {label} overlaps {l2}")
        boxes.setdefault(t, []).append((label, (lo, hi)))
        if hi[1] > MH:
            errs.append(f"roof: {label} box tops out at model y {hi[1] - 1} > {MH - 1}")
    names = {pal.name(int(i)) for i in np.unique(B) if int(i) > AIR}
    for bad in kit.BASE_STONE_NETHER | kit.SPRING_ROCK:
        if bad in names:
            errs.append(f"T11 {bad} in the shell")
    k = cs.keep
    leak = roof_leaks(cs)
    if leak:
        errs.append(f"T14 {len(leak)} air cell(s) open on a hollow roof, e.g. {leak[0]}")
    wells = open_wells(cs)
    if wells:
        errs.append(f"T14 tower stair well(s) open to the sky: {wells}")
    holes = roof_open(cs)
    if holes:
        errs.append(f"roof_open: {len(holes)} open cell(s) beside a roof space, e.g. {holes[:3]}")
    if not (SPIRE[0] <= k.spire_top <= SPIRE[1]):
        errs.append(f"keep spire top {k.spire_top} outside {SPIRE}")
    for t in cs.towers:
        r = (t.top - C.LAVA_TOP) / (k.spire_top - C.LAVA_TOP)
        if not (RATIO[0] - 0.02 <= r <= RATIO[1] + 0.06):
            errs.append(f"{t.label}: height ratio {r:.2f} outside {RATIO}")
    return errs


def attic_lamps(cs, attic, g, rng):
    """Lanterns on chains down the ridge line of a roof space, above head height: it is dark up there."""
    m = cs.m
    x0, x1, z0, z1, y0, axis, pitch, eave = g
    a0, a1, lo, hi = (x0, x1, z0, z1) if axis == "x" else (z0, z1, x0, x1)
    uc = (lo + hi - 1) // 2
    for a in range(a0 + 3 + rng.randrange(3), a1 - 2, 6):
        x, z = (a, uc) if axis == "x" else (uc, a)
        rows = [y for y in range(y0, MH) if attic.mask[x, y, z]]
        if len(rows) < 6 or rows != list(range(rows[0], rows[0] + len(rows))) or m.get(x, rows[-1] + 1, z) <= AIR:
            continue
        for y in rows[3:]:
            m.put(x, y, z, CHAIN)
            attic.mask[x, y, z] = False
        m.put(x, rows[3], z, HANGING)


def dress_roof(cs, rect, y0, axis, pitch, eave, top, rng, attic, stop=None, chimneys=None):
    """item 2: a
    gable so no slope runs plain: a tile pattern over the slope (lozenges, chevrons or scales), a course every few rows,
    ribs over the wall's piers, real dormers in the bays, a chimney, ridge cresting and finials, and a glazed light high
    in each gable end. rng is private (decor_rng); stop: no cresting at or above this row; chimneys: where along the ridge."""
    m = cs.m
    x0, x1, z0, z1 = rect
    a0, a1, lo, hi = (x0, x1, z0, z1) if axis == "x" else (z0, z1, x0, x1)

    def at(a, u):
        return (a, u) if axis == "x" else (u, a)
    splits = V.repeat_split(a1 - a0, bay=4, pier=1)
    piers = {a0 + s for kind, s, w in splits if kind == "pier"}
    bays = [a0 + s + w // 2 for kind, s, w in splits if kind == "bay"]
    style = rng.choice(("lozenge", "chevron", "scale"))
    period = rng.choice((6, 8))
    course = rng.choice((5, 6))
    roof = {m.idx(s) for s in ROOF.states}
    for x, y, z, a, v, side in V.gable_face(m, x0, x1, z0, z1, y0, axis, pitch, eave):
        if int(m.B[x, y, z]) not in roof or v == 0:
            continue
        if a in piers:
            m.put(x, y, z, ROOF_RIB)
        elif v % course == 0:
            m.put(x, y, z, ROOF_BAND)
        elif style == "lozenge" and ((a + v) % period == 0 or (a - v) % period == 0):
            m.put(x, y, z, ROOF_TILE)
        elif style == "chevron" and (abs((a - a0) % period - period / 2) + v) % period < 1:
            m.put(x, y, z, ROOF_TILE)
        elif style == "scale" and (v % 2 == 0) and ((a + v // 2) % 4 == 0):
            m.put(x, y, z, ROOF_TILE)
    if attic is not None:
        _dormers(cs, at, bays, lo, hi, y0, pitch, eave, attic, rng, stop)
        _gable_lights(cs, at, a0, a1, lo, hi, y0, pitch, eave, attic)
    if top is not None:
        uc = (lo + hi - 1) // 2
        ridge = [at(a, u) for a in range(a0 - eave, a1 + eave) for u in {uc, (lo + hi) // 2}
                 if m.name(m.get(*_xz(at(a, u), top))) == WART]     # the ridge's own cells: never a drum standing in it
        ridge.sort()
        if stop is None or top + 1 < stop:
            V.crest(m, ridge, top + 1, FENCE, [FENCE], every=rng.choice((3, 4)))
        for c in (ridge[0], ridge[-1]):
            for k, st in enumerate(FINIAL):
                y = top + 1 + (0 if stop is not None and top + 1 >= stop else 1) + k
                if m.get(*_xz(c, y)) <= AIR:
                    m.put(*_xz(c, y), st)
        _chimney(cs, at, a0, a1, lo, hi, top, attic, rng, chimneys, stop)


def _xz(c, y):
    return c[0], y, c[1]


def _dormers(cs, at, bays, lo, hi, y0, pitch, eave, attic, rng, stop):
    """Dormers over the wall's bays on both slopes: one in every bay low on the roof, and in every other bay a second tier
    higher up, staggered from the far slope's. Each is lit: a lantern hung behind its glaze."""
    m = cs.m
    phase = rng.randrange(2)
    n = 0
    tiers = ((y0 + 2, 1), (y0 + 3, 1), (y0 + int(3.5 * pitch), 2))
    for sgn, u_out in ((1, hi + eave), (-1, lo - eave - 1)):
        for i, a in enumerate(bays):
            done = 0
            for y, every in tiers:
                if done and every == 1:
                    continue
                if every == 2 and (i + phase + (sgn > 0)) % 2:
                    continue
                cut = V.dormer(m, at, a, sgn, y, u_out, CHIS, FENCE, PBB_ST, PB, ridge=V.slab(PBB_SL))
                if cut is None:
                    continue
                done += 1
                n += 1
                for c in cut[1]:
                    attic.mask[c] = True
                x, z = at(a, cut[0] - sgn)
                if m.get(x, y + 1, z) == AIR and m.get(x, y + 2, z) > AIR:
                    m.put(x, y + 1, z, HANGING)
    return n


def _gable_lights(cs, at, a0, a1, lo, hi, y0, pitch, eave, attic):
    """A fence-glazed light high in each gable end, the roof space behind it."""
    m = cs.m
    uc = (lo + hi - 1) // 2
    for a, step in ((a0, 1), (a1 - 1, -1)):
        behind = [y for y in range(y0, MH) if attic.mask[_xz(at(a + step, uc), y)]]
        if len(behind) < 8:
            continue
        for y in (behind[len(behind) // 2], behind[len(behind) // 2] + 1):
            c = _xz(at(a, uc), y)
            if m.get(*c) > AIR and V.full_solid(m.string(m.get(*c))):
                m.put(*c, FENCE)
                for s in (-1, 1):
                    q = _xz(at(a, uc + s), y)
                    if V.full_solid(m.string(m.get(*q))) and m.get(*q) > AIR:
                        m.put(*q, CHIS)


def _chimney(cs, at, a0, a1, lo, hi, top, attic, rng, where, stop=None):
    """A stack astride the ridge, at a quarter of the roof's length unless the caller says where (the keep's drum). With
    stop it stands two cells down the slope instead, its cap and fire under that row."""
    m = cs.m
    uc = (lo + hi - 1) // 2
    a = rng.choice(where or (a0 + (a1 - a0) // 4, a1 - 1 - (a1 - a0) // 4))
    y1 = top + 3
    if stop is not None:
        uc += rng.choice((-2, 2))
        y1 = stop - 2
        top = y1 - 5
    cells = [at(a + i, uc + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
    V.chimney(m, cells, top - 3, y1, DT, CHIS, V.slab(PBB_SL), BRAZIER, keep=attic.mask if attic is not None else None)


def wing_door_cells(w):
    """item 3, one wing's doors judged apart: every door of this wing walled, flood from the bridge: {wall cell} of
    the doors with the ground before them reached. The others open on nothing a player can walk to."""
    cs = w.cs
    B, names = walker_input(cs)
    wall = cs.m.idx(PBB)
    doors = [(*w.door(0)[:2], None)] + [(d["wall"], d["face"], d) for d in w.sides]
    for (x, z), face, _ in doors:
        tx, tz = tan(face)
        for a in (-1, 0, 1):
            B[x + tx * a, w.base + 1:w.base + 5, z + tz * a] = wall
    seen = set()
    _reach_mod().check(B, names, cs.ground, cs.start, {}, seen_out=seen)
    h = 2 * (w.base + 1)
    live = set()
    for (x, z), face, _ in doors:
        fx, fz = DIRV[face]
        if (x + fx, z + fz, h) in seen:
            live.add((x, z))
    return live


def wing_doors(cs):
    """Gate: every door a wing has is reached from outside by itself. [failures]"""
    bad = []
    for w in (p for p in cs.parts if isinstance(p, Wing)):
        live = wing_door_cells(w)
        doors = [w.door(0)[0]] + [d["wall"] for d in w.sides]
        bad += [f"{w.label}: the door at {d} leads nowhere" for d in doors if d not in live]
    return bad


def ward_ground(cs):
    """2-D: the cells of ward ground: paved, a player's two rows clear."""
    B = cs.m.B
    fy = cs.ward_floor
    X, Z = np.indices(fy.shape)
    fine = cs.ward & (B[X, np.minimum(fy, MH - 3), Z] > AIR)
    return fine & (B[X, fy + 1, Z] <= AIR) & (B[X, fy + 2, Z] <= AIR)


def wards_open(cs):
    """Gate (item 5): no ward of 30 cells or more is shut off at ground level by a wing's back range. Only those: a
    motte's rim and the upper ward of keep_bailey are other levels behind a gate. [failures]"""
    comps = segments(ward_ground(cs))
    out = []
    for w in (p for p in cs.parts if isinstance(p, Wing) and p.back is not None):
        beside = nb4(V.rect(cs.m, *w.back))
        out += [f"{w.label}: a ward of {len(c)} cells at {c[0]} is closed off at ground level" for c in comps[1:]
                if len(c) >= 30 and any(beside[q] for q in c)]
    return out


def ward_passes(cs):
    """item 5: a ward cut off at ground level by a wing's back range (reached only down a turret) gets a 3-wide
    pass through the range. The flood decides, no plan names a ward: the 4-connected ground components; a component of
    30 cells or more that no gate opens on, and a straight lane through a back range with it at one end and the main
    ward at the other. Returns the passes cut."""
    m = cs.m
    n = 0
    while True:
        comps = segments(ward_ground(cs))
        if len(comps) < 2:
            return n
        label = {c: i for i, cells in enumerate(comps) for c in cells}
        main = 0
        cut = False
        for w in (p for p in cs.parts if isinstance(p, Wing) and p.back is not None):
            bx0, bx1, bz0, bz1 = w.back
            for axis, c0, c1, e0, e1 in (("x", bx0, bx1, bz0 - 1, bz1), ("z", bz0, bz1, bx0 - 1, bx1)):
                # lanes across the range: axis "x": a lane is a column x = c running along z from e0 to e1
                best = []
                for c in range(c0 + 1, c1 - 1):
                    ends = []
                    for e in (e0, e1):
                        ends.append([label.get((c + a, e) if axis == "x" else (e, c + a)) for a in (-1, 0, 1)])
                    a, b = ends
                    if None in a or None in b or len(set(a)) != 1 or len(set(b)) != 1 or a[0] == b[0]:
                        continue
                    far = a[0] if b[0] == main else b[0] if a[0] == main else None
                    if far is not None and len(comps[far]) >= 30:
                        best.append(c)
                if not best:
                    continue
                c = best[len(best) // 2]
                y = int(cs.ward_floor[(c, e0) if axis == "x" else (e0, c)]) + 1
                span = e1 - e0 - 1
                if axis == "x":
                    V.arch_door(m, c, e1 - 1, y, "south", w=3, h=4, depth=span, frame=CHIS)
                    V.arch_door(m, c, e0 + 1, y, "north", w=3, h=4, depth=1, frame=CHIS)
                else:
                    V.arch_door(m, e1 - 1, c, y, "east", w=3, h=4, depth=span, frame=CHIS)
                    V.arch_door(m, e0 + 1, c, y, "west", w=3, h=4, depth=1, frame=CHIS)
                for k in range(3, span - 2, 5):                      # lit from the wall
                    q = (c - 2, k + e0, y + 2) if axis == "x" else (k + e0, c - 2, y + 2)
                    cell = (q[0], q[2], q[1])
                    if V.full_solid(m.string(m.get(*cell))):
                        m.put(*cell, SHROOM)
                cs.notes.append(f"{w.label}: a pass through the back range at {axis} {c}, {e0}..{e1}, joins a ward of "
                                f"{len(comps[far])} cells")
                n += 1
                cut = True
                break
            if cut:
                break
        if not cut:
            return n


def hollow_roofs(cs):
    """[(2-D footprint, first row, last row)] of every hollow roof the grammar writes: over the walls, so an eave is not
    inside it, and up to its own top, so the sky above the gable is not."""
    k, m = cs.keep, cs.m
    y0 = k.DECK + 1
    out = [(V.rect(m, k.S - 18, k.S + 18, k.oz, k.oz + 22), y0, k.gable_top), (k.woct, y0, MH), (k.eoct, y0, MH),
           (V.disk(m, k.S, k.oz + 11, 10), k.drum_top + 1, MH), (k.drum_turret, k.drum_top + 4, MH)]
    for p in cs.parts:
        if isinstance(p, Wing):
            x0, x1, z0, z1 = p.roof_rect
            out.append((V.rect(m, x0, x1, z0, z1), p.base + p.H + 2, MH))
        elif isinstance(p, JTurret):
            out.append((p.mask, p.top + 1, MH))
        elif isinstance(p, Barbican):
            out += [(V.disk(m, cx, cz, 5), p.g.floor + 12, MH) for cx, cz in p.turrets]
    return out


def roof_leaks(cs):
    """Air beside the OMIT inside ANY hollow roof (hollow_roofs): the world's rock and springs stay in OMIT cells, so
    nothing a player walks in may open on them (the place16 run; the turret cones). An OMIT cell is inside
    a roof when a block stands over it: the sky over a roof's slope is not the roof space. A machicolation's murder hole
    is air nobody walks in. [(x, y, z)] of the air cells."""
    B = cs.m.B
    over = np.logical_or.accumulate((B > AIR)[:, ::-1, :], axis=1)[:, ::-1, :]
    hollow = np.zeros(B.shape, bool)
    for mask, y0, y1 in hollow_roofs(cs):
        hollow[:, y0:y1, :] |= mask[:, None, :] & (B[:, y0:y1, :] == OMIT) & over[:, y0:y1, :]
    holes = {tuple(int(v) for v in h) for h in cs.m.notes["holes"]}
    out = set()
    for x, y, z in np.argwhere(hollow):
        for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, -1, 0)):
            c = (int(x) + dx, int(y) + dy, int(z) + dz)
            if 0 <= c[0] < B.shape[0] and 0 <= c[2] < B.shape[2] and B[c] == AIR and c not in holes:
                out.add(c)
    return sorted(out)


def roof_open(cs):
    """item 4: a roof space is closed but for its door. Any cell beside it that is air or OMIT and not a door is a
    hole in its skin: an unglazed dormer, a gap the world's rock or lava or a ghast comes in by. [(attic, cell)]"""
    B = cs.m.B
    out = []
    for at in cs.attics:
        mask = at.mask & (B == AIR)
        ring = np.zeros(B.shape, bool)
        ring[1:] |= mask[:-1]
        ring[:-1] |= mask[1:]
        ring[:, 1:] |= mask[:, :-1]
        ring[:, :-1] |= mask[:, 1:]
        ring[:, :, 1:] |= mask[:, :, :-1]
        ring[:, :, :-1] |= mask[:, :, 1:]
        ring &= ~mask & (B <= AIR)
        for x, y, z in np.argwhere(ring):
            c = (int(x), int(y), int(z))
            if c not in at.doors:
                out.append((at.label, c))
    return out


def open_wells(cs):
    """a tower's stair well open to the sky: a fall runs down it to floor 0. The head is lidded by the shell over
    the turret and by the cap over the part in the cap's volume (rooms.cap_head). [tower labels]"""
    B = cs.m.B
    return [t.label for t in cs.towers if t.cap and not (B[:, t.deck + 3, :][t.oct & ~t.outer & ~t.capdisk] > AIR).all()]


def walker_input(cs):
    """The model and palette strings the vendored walker reads: lava columns and every OMIT cell under the walking row
    are opened to the model floor, so a step into the lake lands nowhere."""
    B = cs.m.B.copy()
    lava = np.isin(B, [cs.m.idx(LAVA)])
    col = lava.any(axis=1)
    for y in range(0, C.LAVA_TOP + 1):
        B[:, y, :][col] = AIR
    low = B[:, :cs.ground, :]
    low[low == OMIT] = AIR
    return B, [cs.pal.string(i) for i in range(len(cs.pal))]


def segments(mask):
    """4-connected components of a 2-D mask: [[(x, z), ...]], largest first (ties by the first cell)."""
    left = {(int(x), int(z)) for x, z in np.argwhere(mask)}
    out = []
    while left:
        c0 = min(left)
        left.discard(c0)
        st, cl = [c0], [c0]
        while st:
            x, z = st.pop()
            for n in ((x + 1, z), (x - 1, z), (x, z + 1), (x, z - 1)):
                if n in left:
                    left.discard(n)
                    st.append(n)
                    cl.append(n)
        out.append(sorted(cl))
    return sorted(out, key=lambda c: (-len(c), c[0]))


def _standing(cs, cells, y0, y1):
    """(x, z, h) in check_reach's half blocks: per column the lowest surface in rows y0..y1 with 2 passable rows over it
    (a stair laid on a walk, a ladder in it); a column with none keeps y0, which no flood reaches."""
    B = cs.m.B
    ladder = {i for i in np.unique(B) if cs.pal.name(int(i)) == LADDER_BLOCK}
    out = []
    for x, z in cells:
        h = 2 * y0 + 2
        for y in range(y0, y1 + 1):
            if (B[x, y, z] > AIR) and all(B[x, y + k, z] <= AIR or int(B[x, y + k, z]) in ladder for k in (1, 2)):
                h = 2 * y + (1 if CR_low(cs.pal.string(int(B[x, y, z]))) else 2)
                break
        out.append((x, z, h))
    return out


def CR_low(state):
    return _reach_mod().low_top(state)


_CR = None


def _reach_mod():
    global _CR
    if _CR is None:
        _CR = _load_reach()
    return _CR


def walk_regions(cs):
    """Every wall-walk and gallery, one region per connected segment: ("walk" | "gallery", ring, name, cells)."""
    out = []
    for r in cs.parts:
        if not isinstance(r, Ring):
            continue
        for kind, mask in (("walk", r.chan), ("gallery", getattr(r, "gal", None))):
            if mask is None or not mask.any():
                continue
            segs = segments(mask)
            for i, cells in enumerate(segs):
                name = f"{kind} {r.label}" + (f" #{i + 1}" if len(segs) > 1 else "")
                out.append((kind, r, name, cells))
    return out


def walk_probes(cs, kind, r, cells):
    """From under the walk or the gallery's own row up: a flight's stairs are the surface in their cells (item 1)."""
    if kind == "walk":
        return _standing(cs, cells, r.walk - 4, r.walk + 8)
    return _standing(cs, cells, r.walk - PITCH, r.walk)


def regions(cs):
    """Everything main() requires a walk to, as named probe sets in the frame of cs.m: slot openings and the key chest
    (cs.probes), then every wall-walk and gallery per connected segment (reached used to mean any one
    probe of the whole ring), every tower deck, every gate deck, the keep's wall-walk per segment, each drum storey and
    the drum's top. Roofs and caps themselves are exempt."""
    reg = {k: list(v) for k, v in cs.probes.items() if v}
    for kind, r, name, cells in walk_regions(cs):
        reg[name] = walk_probes(cs, kind, r, cells)
    for t in cs.towers:
        reg[f"deck {t.label}"] = [(int(x), int(z), 2 * (t.deck + 1)) for x, z in np.argwhere(t.outer)]
    for g in cs.parts:
        if isinstance(g, Gate):
            reg[f"deck {g.label}"] = [(int(x), int(z), 2 * (g.deck + 1)) for x, z in np.argwhere(V.erode(g.block, 1))]
    k = cs.keep
    B = cs.m.B
    y = k.DECK + 1
    band = k.rect & ~V.erode(k.rect, 2) & (B[:, y, :] <= AIR) & (B[:, y + 1, :] <= AIR)
    segs = segments(band)
    for i, cells in enumerate(segs):
        reg["walk keep" + (f" #{i + 1}" if len(segs) > 1 else "")] = [(x, z, 2 * y) for x, z in cells]
    inner = V.disk(cs.m, k.S, k.oz + 11, 10)
    for i, f in enumerate(getattr(k, "drum_floors", ())):
        reg[f"drum storey {i}"] = [(int(x), int(z), 2 * (f + 1)) for x, z in np.argwhere(inner)]
    drum = V.disk(cs.m, k.S, k.oz + 11, 14)
    y = k.drum_top + 1
    top = drum & (B[:, y, :] <= AIR) & (B[:, y + 1, :] <= AIR)
    reg["drum top"] = [(int(x), int(z), 2 * y) for x, z in np.argwhere(top)]
    for at in getattr(cs, "attics", ()):                  # the walker takes OMIT for passable: each probe proves AIR
        cells = np.argwhere(at.mask[:, at.y0, :] & (B[:, at.y0, :] == AIR) & (B[:, at.y0 + 1, :] == AIR)
                            & (B[:, at.y0 - 1, :] > AIR))
        reg[at.label] = [(int(x), int(z), 2 * at.y0) for x, z in cells]
    return reg


def flood(cs, B, names, reg):
    """The vendored check_reach (T16). reg is in cs.m's frame; it wants cells relative to the model's centre."""
    R = SIDE // 2
    return _reach_mod().check(B, names, cs.ground, cs.start,
                              {k: [(x - R, z - R, h) for x, z, h in v] for k, v in reg.items()})


def reach(cs, reg=None, B=None):
    """Can a player walk from the bridge's outer end to everything regions() names, on the shell with empty rooms?"""
    A, names = walker_input(cs)
    res, ns, nseen, npos = flood(cs, A if B is None else B, names, regions(cs) if reg is None else reg)
    return {"start": ns, "reachable": nseen, "standing": npos,
            "regions": {name: {"reached": got, "probes": tot, "standing": stand} for name, got, tot, stand in res}}


def unreached_walks(cs):
    """([(kind, ring, cells)] of the wall-walk and gallery segments no flood reaches yet, largest first in each ring;
    the flood's standing positions) (Castle.access)."""
    w = walk_regions(cs)
    B, names = walker_input(cs)
    seen = set()
    _reach_mod().check(B, names, cs.ground, cs.start, {}, seen_out=seen)
    left = [(kind, ring, cells) for kind, ring, name, cells in w
            if not any((x, z, h) in seen for x, z, h in walk_probes(cs, kind, ring, cells))]
    return left, {(int(x), int(z), int(h)) for x, z, h in seen}


def t18(cs):
    """T18 and the maze, by the walker: wall the one door a stage hangs on and everything past it must fall out of
    reach. A door, walk or spur that goes round the puzzle or the maze fails here. Returns the failures (empty = held)."""
    k, S, oz = cs.keep, cs.keep.S, cs.keep.oz
    reg = regions(cs)
    past_puzzle = [n for n in reg if n.startswith(("keep F3", "walk keep", "drum "))]
    past_maze = past_puzzle + [n for n in reg if n.startswith(("keep F2", "key chest"))]
    wall = cs.m.idx(PBB)
    errs = []
    for label, doors, must in (("the puzzle's exit", [(S - 1, 30, oz + 17, S + 1, 33, oz + 18)], past_puzzle),
                               ("the maze's seam", [(S - 1, 26, zc, S + 1, 28, zc + 1) for zc in (oz + 3, oz + 17)],
                                past_maze)):
        B, _ = walker_input(cs)
        for x0, y0, z0, x1, y1, z1 in doors:
            B[x0:x1, y0:y1, z0:z1] = wall
        got = reach(cs, reg, B)["regions"]
        leak = [n for n in must if got[n]["reached"]]
        if leak:
            errs.append(f"T18 {label} walled, still reached: {leak}")
    return errs


def gates_hold(cs):
    """every gate is a gate. Wall each passage in turn: the keep's rooms must fall out of reach, so no walk, ladder
    or stair goes round it. Returns the failures (empty = held)."""
    reg = regions(cs)
    keep = [n for n in reg if n.startswith("keep ")]
    wall = cs.m.idx(PBB)
    errs = []
    for g in (p for p in cs.parts if isinstance(p, Gate)):
        B, _ = walker_input(cs)
        for a in (-1, 0, 1):
            x, z = g.at(a, 0)
            B[x, g.floor + 1:g.floor + 6, z] = wall
        got = reach(cs, reg, B)["regions"]
        leak = [n for n in keep if got[n]["reached"]]
        if leak:
            errs.append(f"gate {g.label} walled, the keep still reached: {leak[:4]}")
    return errs


# ---------------------------------------------------------------- no way in but a door
ROOF_MAX = 13                             # a cell is roofed with a solid block within this many rows above it (the hall)


def fill2d_outside(E):
    """2-D cells outside the footprint E, reached from the border through ~E (4-connected)."""
    out = np.zeros_like(E)
    out[0, :] |= ~E[0, :]
    out[-1, :] |= ~E[-1, :]
    out[:, 0] |= ~E[:, 0]
    out[:, -1] |= ~E[:, -1]
    while True:
        g = out.copy()
        g[1:] |= out[:-1]
        g[:-1] |= out[1:]
        g[:, 1:] |= out[:, :-1]
        g[:, :-1] |= out[:, 1:]
        g &= ~E
        if g.sum() == out.sum():
            return out
        out = g


def detect(B, rooms, E2d, barrier, ylo, ymin_out, room_label=None):
    """A breach: a 6-connected path of non-solid cells from a room cavity, through ROOFED cells (ward air, walks and
    crenels are open to the sky by design, so the sky never carries the fill over a wall) inside the footprint, to the
    outside, that passes no intended doorway. A fence or a bar closes an opening (B > AIR is solid).
    B: model; rooms: bool 3-D seed cavities; E2d: 2-D footprint (holes filled); barrier: 3-D intended doorways; ylo: the
    lowest row a seed or fill cell may have; ymin_out: the lowest outside row (above the lava).
    Returns (breaches, owner): one breach per 26-connected cluster of boundary cells: {cells, out, rooms}."""
    solid = B > AIR
    NX, NY, NZ = B.shape
    roofed = np.zeros_like(solid)
    for k in range(1, ROOF_MAX + 1):                     # bounded: unbounded, the air under a tower's corbels is a cavity
        roofed[:, :-k, :] |= solid[:, k:, :]
    ys = np.arange(NY)[None, :, None]
    inside = E2d[:, None, :] & ~solid & roofed & ~barrier & (ys >= ylo)
    outside = ~E2d[:, None, :] & ~solid & (ys >= ymin_out)
    owner = np.full(B.shape, -1, np.int32)
    dq = collections.deque()
    for c in zip(*np.nonzero(rooms & inside)):
        owner[c] = room_label[c] if room_label is not None else 0
        dq.append(c)
    while dq:
        x, y, z = dq.popleft()
        o = owner[x, y, z]
        for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            a, b, c = x + dx, y + dy, z + dz
            if 0 <= a < NX and 0 <= b < NY and 0 <= c < NZ and inside[a, b, c] and owner[a, b, c] < 0:
                owner[a, b, c] = o
                dq.append((a, b, c))
    hit = {}
    for x, y, z in zip(*np.nonzero(owner >= 0)):
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            a, c = x + dx, z + dz
            if 0 <= a < NX and 0 <= c < NZ and outside[a, y, c]:
                hit.setdefault((int(x), int(y), int(z)), []).append((int(a), int(y), int(c)))
    seen, out = set(), []
    for c0 in sorted(hit):
        if c0 in seen:
            continue
        stack, cells = [c0], []
        seen.add(c0)
        while stack:
            c = stack.pop()
            cells.append(c)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        n = (c[0] + dx, c[1] + dy, c[2] + dz)
                        if n in hit and n not in seen:
                            seen.add(n)
                            stack.append(n)
        out.append({"cells": sorted(cells), "out": sorted({o for c in cells for o in hit[c]}),
                    "rooms": sorted({int(owner[c]) for c in cells})})
    return out, owner


def castle_inputs(cs):
    """detect()'s inputs from a built castle: (B, rooms, room_label, slot labels, E2d, barrier, floor0). The footprint
    is every part's claim but the bridges, holes filled; the rooms are the slot volumes but the caps; the barrier is the
    intended doors: slot openings, the turrets' ward and walk doors, the gate passages and the barbicans' arches."""
    B = cs.m.B
    claim = cs.claim.copy()
    for p in cs.parts:
        if isinstance(p, Bridge):
            claim[claim == p.id] = 0
    E2d = ~fill2d_outside(claim != 0)
    rooms = np.zeros(B.shape, bool)
    room_label = np.full(B.shape, -1, np.int32)
    barrier = np.zeros(B.shape, bool)
    labels = []
    for i, (p, label) in enumerate(cs.slots):
        st = C.SLOTS[p.kind]
        (x0, y0, z0), (x1, y1, z1) = kit.box(p, st.size)
        labels.append(label)
        if p.kind in CAPS:
            continue
        vol = np.ones((x1 - x0, y1 - y0, z1 - z0), bool)
        if st.round:
            vol &= kit.disk(st.size)[:, None, :]
        rooms[x0:x1, y0:y1, z0:z1] |= vol
        room_label[x0:x1, y0:y1, z0:z1][vol] = i
        for ox, oz in st.openings:
            wx, _, wz = kit.to_parent(p, st.size, ox, 0, oz)
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                a, c = int(wx) + dx, int(wz) + dz
                if not (x0 <= a < x1 and z0 <= c < z1):
                    barrier[a, y0:y0 + 3, c] = True
    for t in cs.towers:
        if t.ward_door is not None:
            a, b = t.ward_door
            barrier[a - 1:a + 2, t.base + 1:t.base + 4, b - 1:b + 2] = True
        sx, sz = DIRV[t.walk_dir]
        for w in t.walks:
            a, b = t.tx + 3 * sx, t.tz + 3 * sz
            barrier[a - 1:a + 2, w + 1:w + 4, b - 1:b + 2] = True
    for p in cs.parts:
        if isinstance(p, Gate):
            for a in (-1, 0, 1):
                for b in range(-p.inn - 1, p.out + 1):
                    x, z = p.at(a, b)
                    barrier[x, p.floor + 1:p.floor + 6, z] = True
        if isinstance(p, Barbican):
            for a in (-1, 0, 1):
                for b in range(p.end - 2, p.end + 2):
                    x, z = p.g.at(a, b)
                    barrier[x, p.g.floor + 1:p.g.floor + 6, z] = True
    return B, rooms, room_label, labels, E2d, barrier, int(cs.ward_floor[cs.site].min())


def breach(cs):
    """The breaches of a built castle, one row per cluster: {"at": (x0, y0, z0, x1, y1, z1), "cells", "room"}."""
    B, rooms, room_label, labels, E2d, barrier, floor0 = castle_inputs(cs)
    found, _ = detect(B, rooms, E2d, barrier, ylo=floor0, ymin_out=C.LAVA_TOP + 1, room_label=room_label)
    rows = []
    for br in found:
        xs, ys, zs = zip(*br["cells"])
        rows.append({"at": (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)), "cells": len(br["cells"]),
                     "room": [labels[i] for i in br["rooms"]]})
    return rows


def preview(cs):
    """A copy of the shell with stand-in caps drawn into the cap slots (by tower rank), for the renders only: in the
    game every cap is drawn from its cap pool."""
    m = V.Model(cs.m.B.shape, cs.pal)
    m.B = cs.m.B.copy()
    rng = random.Random(cs.name)
    for t in cs.towers:
        if not t.cap:
            continue
        y = t.deck + 1
        r = t.d / 2
        kind = {11: rng.choice(("cone", "platform")), 13: rng.choice(("spire", "helm")), 15: "tiered"}[t.d]
        if kind == "platform":
            V.platform_cone(m, t.cx, t.cz, y + 1, t.d + 2, PB, FIELD, ROOF, setback=2, cap=V.slab(PBB_SL), finial=FINIAL)
        else:
            prof = {"cone": None, "spire": V.profile_spire(r + 1), "helm": V.profile_helm(r + 1),
                    "tiered": V.profile_tiered(r + 1, pitch=2.6)}[kind]
            V.cone(m, t.cx, t.cz, y, r, ROOF, eave=1, underlay_slab=NB_SL, profile=prof, finial=FINIAL, inside=None)
    return m


def render_blueprint(cs, out_dir):
    from proc.render import render
    m = preview(cs)
    out = []
    base = Path(out_dir) / cs.name
    for turn_, tag in ((0, "se"), (2, "nw"), (1, "ne")):
        top, iso = render(m, f"{base}_{tag}", scale=4, turn=turn_, colors=RENDER_COL)
        p = Path(iso).with_name(f"{cs.name}_iso_{tag}.png")
        Path(iso).replace(p)
        out.append(str(p))
        if tag == "se":
            q = Path(top).with_name(f"{cs.name}_plan.png")
            Path(top).replace(q)
            out.append(str(q))
        else:
            Path(top).unlink()
    return out


def stats(cs):
    from collections import Counter
    B = cs.m.B
    kinds = Counter(p.kind for p, _ in cs.slots)
    k = cs.keep
    return {"name": cs.name, "written": int((B != OMIT).sum()), "air": int((B == AIR).sum()),
            "solid": int((B > AIR).sum()), "towers": len(cs.towers),
            "tower_heights": {t.label: {"d": t.d, "floors": t.floors, "deck": t.deck, "top": t.top,
                                        "ratio": round((t.top - C.LAVA_TOP) / (k.spire_top - C.LAVA_TOP), 2)}
                              for t in cs.towers},
            "keep_spire_top": k.spire_top, "keep_drum_top": k.drum_top, "slots": dict(sorted(kinds.items())),
            "slot_total": len(cs.slots), "notes": cs.notes}


# ---------------------------------------------------------------- the kit check with stand-in rooms
def standins(pal):
    """Variants for every slot kind so the kit can check the shells: real mazes and puzzles (their mob slots left out:
    the shell is under test), an AIR volume for every other room kind (it fails T2 wherever the shell is not AIR), and a
    vox cone for each cap kind (inside its disk)."""
    import mazes
    import rooms
    from proc import puzzles as P
    var = {}
    for k, st in C.SLOTS.items():
        R = np.full(st.size, AIR, np.uint16)
        if st.round:
            R[~np.broadcast_to(kit.disk(st.size)[:, None, :], R.shape)] = OMIT
        var[k] = [kit.Variant("standin", R)]
    var["keep_maze"] = [kit.Variant(r["name"].split("/")[-1], r["B"], be=r["be"]) for r in mazes.variants(pal)]
    var["keep_puzzle"] = [kit.Variant(v.name, v.model, be=v.bes, weight=v.weight) for v in P.variants(pal)]
    for kind in ("cap11", "cap13", "cap15"):
        st = C.SLOTS[kind]
        m = V.Model(st.size, pal)
        W = st.size[0]
        V.cone(m, W // 2, W // 2, 1, (W - 4) / 2, ROOF, eave=1, underlay_slab=NB_SL, finial=[FENCE])
        for x, z in rooms.cap_exit(W):                     # the exit every cap keeps
            if kit.disk(st.size)[x, z]:
                m.box(x, 0, z, x + 1, 3, z + 1, AIR)
        var[kind].append(kit.Variant("cone", m.B.copy()))
    return var


def kit_check(bps, pal, out_dir):
    import assets
    extra = {rel: data for rel, data in assets.data_files().items() if rel.startswith("data/")}
    spec = kit.from_contract(C, pal=pal, blueprints=[b for b, _ in bps], variants=standins(pal), extra=extra,
                             pack="castle", wear=kit.DEFAULT_WEAR + MIX_RULES)
    return kit.build(spec, out_dir, quiet=False)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--no-kit", action="store_true")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--kit-out", default=None, help="where the kit writes its pack (default OUT/kit)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pal = SW.Palette()
    t0 = time.time()
    bps = blueprints(pal, a.only)
    print(f"{TAG} built {len(bps)} blueprint(s) in {time.time() - t0:.1f}s")
    report = {}
    bad = 0
    for bp, cs in bps:
        st = stats(cs)
        errs = validate(cs)
        rch = reach(cs)
        unreached = [k for k, v in rch["regions"].items() if v["reached"] == 0]
        holes = breach(cs)
        gate = t18(cs) + gates_hold(cs) + wing_doors(cs) + wards_open(cs)
        st["validate"] = errs
        st["reach"] = {"start": rch["start"], "reachable": rch["reachable"], "regions": len(rch["regions"]),
                       "unreached": unreached}
        st["breaches"] = holes
        st["t18"] = gate
        bad += len(errs) + len(unreached) + len(holes) + len(gate)
        print(f"{TAG} {cs.name}: written {st['written']} (solid {st['solid']}, air {st['air']}); towers {st['towers']}; "
              f"keep spire {st['keep_spire_top']}; slots {st['slot_total']} {st['slots']}")
        for t, h in st["tower_heights"].items():
            print(f"    {t}: d {h['d']} floors {h['floors']} deck {h['deck']} top {h['top']} ratio {h['ratio']}")
        print(f"    reach: {rch['reachable']} of {rch['standing']} standing positions from {rch['start']} start cells; "
              f"{len(rch['regions'])} regions, unreached: {unreached or 'none'}")
        print(f"    breaches: {len(holes)}; T18 and the gates: {gate or 'held'}")
        for h in holes:
            print(f"    FAIL breach at {h['at']}: {h['cells']} cell(s), {h['room']}")
        for n in cs.notes:
            print(f"    note: {n}")
        for e in errs:
            print(f"    FAIL {e}")
        if not a.no_render:
            st["renders"] = [Path(p).name for p in render_blueprint(cs, out)]
            print(f"    rendered {st['renders']}")
        report[cs.name] = st
    if not a.no_kit:
        rep = kit_check(bps, pal, Path(a.kit_out) if a.kit_out else out / "kit")
        report["kit"] = {k: rep[k] for k in ("size", "zip_bytes", "sha256", "templates_total", "slot_kinds",
                                             "exclusion", "loot_refs")}
        report["kit"]["blueprints"] = {n: {k: v for k, v in b.items() if k != "slots" and k != "tiles_list"}
                                       for n, b in rep["blueprints"].items()}
    (out / "castle_report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(f"{TAG} {'FAIL' if bad else 'OK'}: {bad} problem(s); report {out / 'castle_report.json'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
