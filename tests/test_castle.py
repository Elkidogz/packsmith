"""Tests for the Nether castle's shell grammar: examples/nether_castle/castle.py - the 8 blueprints (4
plan types x 2 seeds), the slot contract on the shell side (T3, T13, contract.py's keep frame), T11's palette, T14's
margin, the heights (DESIGN section 3), the turned spiral flights, the key chest (T17 deviation), the walk from the
bridge to every room (the vendored ice castle reach check, T16), and the kit's own checks on a shell (T2, T3, T6, T8,
T11, T13, T14). Every refusal has a case that must be refused. Stdlib unittest + numpy; offline (no server).
"""
import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
EXAMPLE = HERE.parent / "examples" / "nether_castle"
for _p in (EXAMPLE, SCRIPTS, SCRIPTS / "vendor"):
    sys.path.insert(0, str(_p))

import _config  # noqa: E402
import castle as K  # noqa: E402
import contract as C  # noqa: E402
import structure_writer as SW  # noqa: E402
from proc import kit  # noqa: E402
from proc import vox as V  # noqa: E402

OMIT, AIR = SW.OMIT, SW.AIR


def strings(cs):
    """The model as state strings (palette-independent), for comparing builds."""
    lut = np.array([cs.pal.string(i) for i in range(len(cs.pal))], dtype=object)
    return lut[cs.m.B]


class Built:
    """All 8 blueprints, built once for the module."""
    pal = None
    bps = None
    reach = {}

    @classmethod
    def get(cls):
        if cls.bps is None:
            cls.pal = SW.Palette()
            cls.bps = K.blueprints(cls.pal)
        return cls.bps

    @classmethod
    def reach_of(cls, cs):
        if cs.name not in cls.reach:
            cls.reach[cs.name] = K.reach(cs)
        return cls.reach[cs.name]


# ---------------------------------------------------------------- the 8 blueprints
class TestBlueprints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bps = Built.get()

    def test_eight_blueprints_four_plans_two_seeds(self):
        names = [cs.name for _, cs in self.bps]
        self.assertEqual(names, [f"{p}_{s}" for p in K.PLANS for s in K.SEEDS])
        self.assertEqual(len({hashlib.sha256(bp.model.tobytes()).hexdigest() for bp, _ in self.bps}), 8)
        for bp, cs in self.bps:
            self.assertEqual(bp.model.shape, (C.SIDE, C.MODEL_H, C.SIDE))
            self.assertEqual(bp.name, cs.name)

    def test_the_grammar_validates_every_blueprint(self):
        for _, cs in self.bps:
            self.assertEqual(K.validate(cs), [], cs.name)

    def test_deterministic_per_seed(self):
        """The same (plan type, seed) gives the same shell whatever the palette holds already."""
        _, a = K.blueprint("keep_bailey", 1, SW.Palette())
        b = [cs for _, cs in self.bps if cs.name == "keep_bailey_1"][0]
        self.assertTrue((strings(a) == strings(b)).all())
        self.assertEqual([(p.kind, p.origin, p.front) for p, _ in a.slots], [(p.kind, p.origin, p.front)
                                                                           for p, _ in b.slots])

    def test_every_slot_volume_is_air_and_nothing_else_is_reserved(self):
        """T13: the shell writes every slot volume as AIR - the box of a square slot, the disk of a round one."""
        for _, cs in self.bps:
            want = np.zeros(cs.m.B.shape, bool)
            for p, _ in cs.slots:
                st = C.SLOTS[p.kind]
                (x0, y0, z0), (x1, y1, z1) = kit.box(p, st.size)
                if st.round:
                    want[x0:x1, y0:y1, z0:z1] |= kit.disk(st.size)[:, None, :]
                else:
                    want[x0:x1, y0:y1, z0:z1] = True
            self.assertTrue((want == cs.res).all(), cs.name)
            self.assertTrue((cs.m.B[want] == AIR).all(), cs.name)

    def test_slots_inside_one_tile_and_disjoint(self):
        """T3: every slot box inside ONE 32-tile, and the boxes of one tile pairwise disjoint."""
        for _, cs in self.bps:
            boxes = {}
            for p, label in cs.slots:
                lo, hi = kit.box(p, C.SLOTS[p.kind].size)
                t = (lo[0] // C.TILE, lo[2] // C.TILE)
                self.assertEqual(((hi[0] - 1) // C.TILE, (hi[2] - 1) // C.TILE), t, f"{cs.name} {label}")
                for l2, (a, b) in boxes.get(t, []):
                    self.assertFalse(all(lo[i] < b[i] and a[i] < hi[i] for i in range(3)), f"{cs.name}: {label} / {l2}")
                boxes.setdefault(t, []).append((label, (lo, hi)))

    def test_slot_mix(self):
        """The keep's ten halves in every blueprint; every tower its floors and one cap; at least one guardroom."""
        for _, cs in self.bps:
            kinds = [p.kind for p, _ in cs.slots]
            for k, n in (("keep_crypt", 2), ("keep_hall", 2), ("keep_maze", 2), ("keep_ante", 1), ("keep_puzzle", 1),
                         ("keep_upper", 2)):
                self.assertEqual(kinds.count(k), n, f"{cs.name} {k}")
            self.assertGreaterEqual(kinds.count("guardroom"), 1, cs.name)
            for t in cs.towers:
                own = [p.kind for p, label in cs.slots if label.startswith(t.label + " ")]
                self.assertEqual(own.count(K.ROOM[t.d]), t.floors, t.label)
                self.assertEqual(own.count(K.CAP[t.d]), 1, t.label)
                self.assertTrue(3 <= t.floors <= 6, t.label)

    def test_t11_palette_and_wart(self):
        """T11: no #base_stone_nether and no lava-spring rock anywhere; a nether wart block always over a roof block."""
        for _, cs in self.bps:
            B, pal = cs.m.B, cs.pal
            names = {pal.name(int(i)) for i in np.unique(B) if int(i) > AIR}
            self.assertFalse(names & (kit.BASE_STONE_NETHER | kit.SPRING_ROCK), cs.name)
            wart = [i for i in range(len(pal)) if pal.name(i) == "minecraft:nether_wart_block"]
            cells = np.argwhere(np.isin(B, wart))
            below = B[cells[:, 0], cells[:, 1] - 1, cells[:, 2]]
            # the roof's dress (item 2) puts courses and ribs under the ridge: still solid roof, never air
            self.assertTrue(all(V.full_solid(pal.string(int(i))) for i in below), cs.name)

    def test_t14_margin_and_the_roof(self):
        for _, cs in self.bps:
            B = cs.m.B
            for edge in (B[0], B[-1], B[:, :, 0], B[:, :, -1]):
                self.assertTrue((edge == OMIT).all(), cs.name)
            top = int(np.nonzero((B != OMIT).any(axis=(0, 2)))[0].max())
            self.assertLessEqual(top + C.Y0, C.NETHER_TOP, cs.name)

    def test_heights(self):
        """DESIGN section 3: keep spire 90-98; towers 0.5-0.7 x the keep above the lava (a cap box's top is the bound
        used, so a little over 0.7 is the box, not the cap)."""
        for _, cs in self.bps:
            k = cs.keep
            self.assertTrue(K.SPIRE[0] <= k.spire_top <= K.SPIRE[1], (cs.name, k.spire_top))
            for t in cs.towers:
                r = (t.top - C.LAVA_TOP) / (k.spire_top - C.LAVA_TOP)
                self.assertTrue(0.5 <= r <= 0.76, (cs.name, t.label, r))
                self.assertLessEqual(t.top, C.MODEL_H, t.label)

    def test_lake(self):
        """The skirt: lava at model rows 6..8 (LAVA_TOP 8 = world y 31) over a solid basin, islands, magma at the shore."""
        for _, cs in self.bps:
            B, m = cs.m.B, cs.m
            lava = B == m.idx(K.LAVA)
            ys = np.nonzero(lava.any(axis=(0, 2)))[0]
            self.assertEqual((int(ys.min()), int(ys.max())), (K.LAVA_LO, C.LAVA_TOP), cs.name)
            cols = lava[:, K.LAVA_LO, :]
            self.assertTrue((B[:, K.BASIN, :][cols] > AIR).all(), cs.name)
            self.assertGreater(int((B == m.idx(K.MAGMA)).sum()), 50, cs.name)
            self.assertTrue(any(n.startswith("islands: ") and not n.startswith("islands: 0") for n in cs.notes))

    def test_weathering_outputs_are_full_solids(self):
        """T5 at generation time: every ladder and stain output a full solid block that is not base stone (T11)."""
        outs = [o for vs in K.LADDER.values() for o in vs] + list(K.STAIN.values())
        for o in outs:
            self.assertTrue(V.full_solid(o), o)
            self.assertNotIn(o, kit.BASE_STONE_NETHER)


# ---------------------------------------------------------------- the keep against the contract
class TestKeep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bps = Built.get()

    def test_turret_doors_land_where_the_halves_open(self):
        """contract: each half's turret door (local (9, 16)) has a passage through the end wall on every floor the
        turret serves (west F0-F3, east crypt-F2), and is walled where it does not (east F3, west crypt)."""
        serve = {"west": {"F0", "F1", "F2", "F3"}, "east": {"crypt", "F0", "F1", "F2"}}
        for _, cs in self.bps:
            k = cs.keep
            for p, label in cs.slots:
                if not label.startswith("keep "):
                    continue
                _, floor, half = label.split()
                st = C.SLOTS[p.kind]
                (ox, oz), = st.openings[len(C.SEAM_DOORS) + (1 if p.kind == "keep_hall" else 0):][:1]
                wx, wy, wz = (int(v) for v in kit.to_parent(p, st.size, ox, 0, oz))
                step = -1 if half == "west" else 1
                wall = [(wx + step, wz), (wx + 2 * step, wz)]
                y0 = p.origin[1]
                open_ = all(cs.m.B[x, y, z] == AIR for x, z in wall for y in (y0, y0 + 1))
                self.assertEqual(open_, floor in serve[half], f"{cs.name} {label} turret door {wall}")
                tz = k.wt[1] if half == "west" else k.et[1]
                self.assertEqual(wz, tz, label)

    def test_puzzle_exit_is_the_only_seam_door_on_f2(self):
        """T18: the puzzle half's exit (local (3, 0)) is the only way through the seam on F2; its other seam door
        (local (17, 0)) is walled by the shell. Elsewhere both seam doors are open."""
        for _, cs in self.bps:
            k = cs.keep
            for p, label in cs.slots:
                if not label.startswith("keep ") or not label.endswith("east"):
                    continue
                st = C.SLOTS[p.kind]
                for (ox, oz) in C.SEAM_DOORS:
                    wx, _, wz = (int(v) for v in kit.to_parent(p, st.size, ox, 0, oz))
                    y0 = p.origin[1]
                    seam = [cs.m.B[x, y, wz] for x in (k.S - 1, k.S) for y in (y0, y0 + 1)]
                    is_open = all(v == AIR for v in seam)
                    want = not (p.kind == "keep_puzzle" and ox == 17)
                    self.assertEqual(is_open, want, f"{cs.name} {label} seam door {(ox, oz)}")

    def test_the_key_chest(self):
        """T17 deviation: one chest with the key's own table on the east turret's F1 landing, air above it."""
        for _, cs in self.bps:
            keys = [(c, b) for c, b in cs.be.items() if b.get("LootTable") == C.KEY_LOOT]
            self.assertEqual(len(keys), 1, cs.name)
            (x, y, z), _ = keys[0]
            self.assertEqual(cs.m.name(cs.m.B[x, y, z]), "minecraft:chest")
            self.assertEqual(cs.m.B[x, y + 1, z], AIR)
            self.assertEqual(y, 26)                     # the F1 floor is row 25
            self.assertTrue(cs.keep.eoct[x, z], "the chest is in the east turret")

    def test_flight_plans(self):
        """The turned flights: K and the door lane D for every rise the castle uses."""
        self.assertEqual(K.flight_plan(6), (11, 13))
        self.assertEqual(K.flight_plan(13), (25, 9))
        self.assertEqual(K.flight_plan(8), (15, 1))
        self.assertEqual(K.flight_plan(4), (7, 9))
        for rise in range(2, 16):
            K_, D = K.flight_plan(rise)
            self.assertEqual(D % 4, 1, rise)            # always a mid-side lane: a straight door through the wall

    def test_a_flight_tops_out_at_its_door(self):
        """Each door direction: the step or landing beside the door is flush with the upper floor."""
        for rise in (4, 6, 8, 13):
            for door in ("north", "east", "south", "west"):
                m = V.Model((9, 40, 9))
                f = K.flight(m, 4, 4, 2, 2 + rise, door)
                self.assertEqual(f["fails"], [])
                dx, dz = V.DIRV[door]
                inside = (4 + 2 * dx, 2 + rise, 4 + 2 * dz)     # the well cell inside the door, at the upper floor row
                name, props = m.pal.entry(int(m.B[inside]))
                self.assertTrue(name == K.PB or (name == K.PBB_SL and props.get("type") == "top"),
                                (rise, door, m.string(m.B[inside])))
                self.assertEqual(m.B[4 + 2 * dx, 3 + rise, 4 + 2 * dz], AIR)


# ---------------------------------------------------------------- the walk from the bridge (vendored reach check)
class TestReach(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bps = Built.get()

    def test_everything_is_reachable(self):
        """every slot opening, the key chest, every tower deck, gate deck, keep walk, drum storey and the drum's
        top, every wall-walk and gallery segment. There is no excuse list: main() fails on any of them."""
        for _, cs in self.bps:
            r = Built.reach_of(cs)
            self.assertGreater(r["start"], 0, cs.name)
            bad = [n for n, v in r["regions"].items() if v["reached"] == 0]
            self.assertEqual(bad, [], cs.name)
            self.assertIn("key chest landing", r["regions"])

    def test_the_new_probes_exist(self):
        """the probes were the gap, so their presence is tested: a deck per tower and gate, the walks by segment."""
        for _, cs in self.bps:
            reg = Built.reach_of(cs)["regions"]
            for t in cs.towers:
                self.assertIn(f"deck {t.label}", reg)
            for g in cs.parts:
                if isinstance(g, K.Gate):
                    self.assertIn(f"deck {g.label}", reg)
            for i in range(K.DRUM_STOREYS):
                self.assertIn(f"drum storey {i}", reg)
            self.assertIn("drum top", reg)
            self.assertTrue(any(n.startswith("walk keep") for n in reg))
            for kind, r, name, cells in K.walk_regions(cs):
                self.assertIn(name, reg)
                self.assertEqual(reg[name]["probes"], len(cells))
                self.assertEqual(reg[name]["standing"], len(cells), f"{cs.name} {name}: a probe no player can stand on")

    def test_a_walk_is_judged_per_connected_segment(self):
        """'reached' meant any one probe of a whole ring. segments() splits on a gap, and one unreached segment of
        a ring is one failing region, whatever its siblings do."""
        m = np.zeros((10, 10), bool)
        m[1:4, 2] = True
        m[6:9, 2] = True
        m[6, 3] = True
        self.assertEqual([len(s) for s in K.segments(m)], [4, 3])
        _, cs = [b for b in self.bps if b[1].name == "quadrangle_0"][0]
        saved = cs.m.B.copy()
        try:
            w = [x for x in K.walk_regions(cs) if x[0] == "walk"]
            kind, ring, name, cells = w[-1]
            for x, z in cells:                                 # cut one segment's every approach: fill it to the head
                cs.m.B[x, ring.walk + 1, z] = cs.m.idx(K.PBB)
            r = K.reach(cs)["regions"]
        finally:
            cs.m.B[:] = saved
        self.assertEqual(r[name]["reached"], 0)

    def test_negative_each_new_probe_can_fail(self):
        """NEGATIVE: wall the top of a tower's last flight, the wall-walk's stair, a gate link, the drum's door: each
        loses exactly what hangs on it."""
        _, cs = [b for b in self.bps if b[1].name == "concentric_0"][0]
        m, k = cs.m, cs.keep
        t = cs.towers[0]
        g = next(p for p in cs.parts if isinstance(p, K.Gate))
        ring = next(p for p in cs.parts if isinstance(p, K.Ring))
        wall = m.idx(K.PBB)
        fx, fz = K.DIRV[t.door]
        tz = k.oz + 11
        rim = g.block & ~V.erode(g.block, 1)
        for what, cut, gone in (
                ("deck", lambda: m.box(t.tx + 2 * fx - 2 * abs(fz), t.deck + 1, t.tz + 2 * fz - 2 * abs(fx),
                                       t.tx + 2 * fx + 3 * abs(fz) + 1 * abs(fx), t.deck + 3,
                                       t.tz + 2 * fz + 3 * abs(fx) + 1 * abs(fz), wall), f"deck {t.label}"),
                ("keep walk", lambda: m.box(k.x0, k.DECK + 1, k.wt[1] - 4, k.x0 + 2, k.DECK + 3, k.wt[1] + 5, wall),
                 "walk keep"),
                ("drum door", lambda: m.box(k.S - 7, 47, tz, k.S - 5, 50, tz + 1, wall), "drum storey 0"),
                ("gate deck", lambda: m.column(rim, g.deck + 1, g.deck + 3, wall), f"deck {g.label}")):
            saved = m.B.copy()
            try:
                cut()
                r = K.reach(cs)["regions"]
            finally:
                m.B[:] = saved
            self.assertEqual(r[gone]["reached"], 0, what)

    def test_negative_a_walled_turret_door_cuts_off_the_upper_keep(self):
        """NEGATIVE: wall the west turret's F0 door and nothing above the hall can be reached."""
        _, cs = [b for b in self.bps if b[1].name == "concentric_0"][0]
        k = cs.keep
        saved = cs.m.B.copy()
        try:
            cs.m.B[k.S - 20:k.S - 18, 13:16, k.wt[1]] = cs.m.idx(K.PBB)
            r = K.reach(cs)
        finally:
            cs.m.B[:] = saved
        cut = {n for n, v in r["regions"].items() if v["reached"] == 0}
        self.assertTrue({"keep F1 west", "keep F1 east", "keep F2 west", "keep F3 west", "key chest landing"} <= cut,
                        cut)
        self.assertNotIn("keep F0 west", cut)


# ---------------------------------------------------------------- T18: nothing goes round the puzzle or the maze
class TestT18(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bps = Built.get()

    def test_the_puzzle_and_the_maze_cannot_be_bypassed(self):
        """the earlier hard limit: wall the puzzle's exit and F3, the keep's walk and the drum all fall out of reach; wall the
        maze's seam and F2 does too. A walk, a spur or a ladder that goes round either fails here, on all 8."""
        for _, cs in self.bps:
            self.assertEqual(K.t18(cs), [], cs.name)

    def test_every_gate_is_a_gate(self):
        """wall a gate's passage and the keep's rooms fall out of reach, on all 8."""
        for _, cs in self.bps:
            self.assertEqual(K.gates_hold(cs), [], cs.name)

    def test_negative_a_door_out_through_the_wall_is_caught(self):
        """NEGATIVE, defect: a ladder whose door leaves through the wall's OUTER side goes round the upper
        gate. Cut one on the motte wall by hand and gates_hold() names it. _ward_door now refuses that far cell."""
        _, cs = [b for b in self.bps if b[1].name == "keep_bailey_0"][0]
        r = next(p for p in cs.parts if isinstance(p, K.Ring) and p.label == "motte wall")
        self.assertEqual(r._ward_door(*next((int(x), int(z), dx, dz, {(int(x) + 3 * dx, int(z) + 3 * dz, 2 * 13)})
                                            for x, z in np.argwhere(r.chan) for dx, dz in K.DIRV.values()
                                            if not r.band[int(x) + 3 * dx, int(z) + 3 * dz]
                                            and not r.inside[int(x) + 3 * dx, int(z) + 3 * dz])), None)
        B0 = cs.m.B.copy()
        try:
            a = next(n for n in cs.notes if n.startswith(("motte wall: a ladder", "motte wall: a flight")))
            x, z = (int(v) for v in a.split("(")[1].split(")")[0].split(", "))
            d = (0, -1) if r.inside[x, z + 3] else (0, 1)            # outward, away from the motte
            for k in range(1, 4):
                cs.m.box(x + d[0] * k, r.foot + 1, z + d[1] * k, x + d[0] * k + 1, r.foot + 8, z + d[1] * k + 1, K.AIR)
            cs.m.box(x, r.foot + 1, z, x + 1, r.walk + 1, z + 1, K.LADDER_BLOCK + "[facing=east,waterlogged=false]")
            self.assertTrue(K.gates_hold(cs))
        finally:
            cs.m.B[:] = B0

    def test_negative_a_door_from_a_spur_into_the_puzzle_row_is_caught(self):
        """NEGATIVE: the door an earlier version must not cut. The inner curtain's walk (row 33) meets the keep at the puzzle's rows;
        open the keep's wall there and the check names the bypass."""
        _, cs = [b for b in self.bps if b[1].name == "concentric_0"][0]
        m, k = cs.m, cs.keep
        saved = m.B.copy()
        try:                                                    # through the keep's end wall into F2's west half
            ring = next(p for p in cs.parts if isinstance(p, K.Ring) and p.label == "inner curtain")
            x, z = next((int(a), int(b)) for a, b in np.argwhere(ring.chan) if a < k.x0 and b < k.oz + 20)
            m.box(x, 34, z, k.S - 17, 37, z + 1, K.AIR)
            errs = K.t18(cs)
        finally:
            m.B[:] = saved
        self.assertTrue(errs and errs[0].startswith("T18"), errs)


# ---------------------------------------------------------------- no way in but a door
def toy(hole=False, door_out=False):
    """30 x 16 x 30: plinth floor row 2; a curtain ring 6..23 rows 3..10 (2 thick); a room box 8..14 x 8..14 rows 3..7
    against the west curtain, roofed at row 8, with its intended door at (11, 3..4, 15) onto the open ward.
    hole: a 1 x 3 open loop through the curtain beside the room (the positive control). door_out: the room's door moved
    to face the outside through the curtain, marked as an intended opening (must NOT fire)."""
    B = np.full((30, 16, 30), OMIT, np.uint16)
    B[:, 2, :] = 5
    ring = np.zeros((30, 30), bool)
    ring[6:24, 6:24] = True
    ring[8:22, 8:22] = False
    B[:, 3:11, :][np.broadcast_to(ring[:, None, :], (30, 8, 30))] = 5
    B[8:22, 3:11, 8:22][np.broadcast_to(~ring[8:22, None, 8:22], (14, 8, 14))] = AIR    # the ward (open sky)
    B[8:16, 3:9, 8:16] = 5                                   # the room's walls (room cells 9..14 x 3..7) + roof row 8
    B[9:15, 3:8, 9:15] = AIR
    rooms = np.zeros(B.shape, bool)
    rooms[9:15, 3:8, 9:15] = True
    B[11, 3:5, 15] = AIR                                     # the door onto the ward
    barrier = np.zeros(B.shape, bool)
    barrier[11, 3:6, 15] = True
    if hole:
        B[6:9, 3:6, 11] = AIR                                # open loop: curtain (6, 7) and the room wall (8)
    if door_out:
        B[6:9, 3:5, 12] = AIR
        barrier[6:9, 3:6, 12] = True
    E2d = np.zeros((30, 30), bool)
    E2d[6:24, 6:24] = True
    return K.detect(B, rooms, E2d, barrier, ylo=3, ymin_out=3)[0]


class TestBreach(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bps = Built.get()

    def test_toy_controls(self):
        """The detector itself: sealed passes, an intended door passes, a hole fires."""
        self.assertEqual(toy(), [])
        self.assertEqual(toy(door_out=True), [])
        self.assertEqual(len(toy(hole=True)), 1)

    def test_no_breach_on_any_blueprint(self):
        for _, cs in self.bps:
            self.assertEqual(K.breach(cs), [], cs.name)

    def test_negative_a_grille_taken_out_is_a_breach(self):
        """NEGATIVE: the defect itself. Take the grille out of one loop of a real tower: walk-through again."""
        _, cs = [b for b in self.bps if b[1].name == "quadrangle_0"][0]
        m = cs.m
        loops = [w for w in m.notes["windows"] if w["kind"] == "slit"]
        self.assertGreater(len(loops), 20)
        hit = 0
        saved = m.B.copy()
        try:
            for w in loops:
                (x, z) = w["cols"][0]
                m.B[x, w["y0"]:w["y0"] + w["h"], z] = AIR
            hit = len(K.breach(cs))
        finally:
            m.B[:] = saved
        self.assertGreater(hit, 10)

    def test_every_loop_is_glazed_in_the_face_layer(self):
        """and kit T6: the fence stands in the face, never beside a room's cavity."""
        for _, cs in self.bps:
            for w in (w for w in cs.m.notes["windows"] if w["kind"] == "slit"):
                (x, z) = w["cols"][0]
                self.assertEqual(cs.m.pal.name(int(cs.m.B[x, w["y0"], z])), K.FENCE.split("[")[0], (cs.name, x, z))


# ---------------------------------------------------------------- the caps
class TestD12Forestair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bps = Built.get()

    def test_the_forestair_meets_its_landing(self):
        """the top step's high side is the landing's surface, on all 12 forestairs; the stairs run down to the
        ward. NEGATIVE-shaped: the earlier version's top step stood one row lower, which this row test refuses."""
        n = 0
        for _, cs in self.bps:
            m = cs.m
            for g in (p for p in cs.parts if isinstance(p, K.Gate)):
                gy = g.floor + 7
                x, y, z = g._xyz(g.ss * 2, -g.inn - 1, gy - 1)
                self.assertEqual(m.pal.name(int(m.B[x, y, z])), K.PBB_ST, (cs.name, g.label))   # the top step
                self.assertEqual(m.string(m.B[g._xyz(g.ss, -g.inn - 1, gy - 1)]), K.PB, (cs.name, g.label))
                self.assertEqual(m.B[x, y + 1, z], AIR)
                x, y, z = g._xyz(g.ss * 7, -g.inn - 1, g.floor + 1)
                self.assertEqual(m.pal.name(int(m.B[x, y, z])), K.PBB_ST, (cs.name, g.label))   # the foot, on the ward
                n += 1
        self.assertEqual(n, 12)


class TestD10Drum(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bps = Built.get()

    def test_the_drum_is_storeys_and_furnished_slots(self):
        for _, cs in self.bps:
            k = cs.keep
            kinds = [p.kind for p, _ in cs.slots]
            self.assertEqual(kinds.count("drum_room"), 2 * (K.DRUM_STOREYS - 1), cs.name)
            self.assertEqual(kinds.count("drum_lookout"), 2, cs.name)
            self.assertEqual(k.drum_floors, tuple(k.DECK + K.PITCH * i for i in range(K.DRUM_STOREYS)))
            self.assertEqual(k.drum_top, k.drum_floors[-1] + K.PITCH)
            inner = V.disk(cs.m, k.S, k.oz + 11, 10)
            for y in k.drum_floors[1:] + (k.drum_top,):
                self.assertTrue((cs.m.B[:, y, :][inner] > AIR).all(), (cs.name, y))     # a floor under every storey

    def test_the_drum_has_no_hollow_shaft(self):
        """NEGATIVE-shaped: the earlier version's inner column was OMIT over 19-21 rows. No drum cell is OMIT now."""
        for _, cs in self.bps:
            k = cs.keep
            inner = V.disk(cs.m, k.S, k.oz + 11, 10)
            for y in range(k.DECK + 1, k.drum_top + 1):
                self.assertFalse((cs.m.B[:, y, :][inner] == OMIT).any(), (cs.name, y))

    def test_the_lookout_has_windows_all_round(self):
        """'it's a great view': fence windows on at least three sides of the top storey, and from the room's air a
        straight line out through each one."""
        for _, cs in self.bps:
            k = cs.keep
            y = k.drum_floors[-1] + 2
            fence = cs.m.idx(K.FENCE)
            drum = V.disk(cs.m, k.S, k.oz + 11, 14)
            cells = np.argwhere(np.isin(cs.m.B[:, y, :], [fence]) & drum)
            self.assertGreaterEqual(len(cells), 10, cs.name)
            sides = {("n" if z < k.oz + 7 else "s" if z > k.oz + 14 else "w" if x < k.S else "e") for x, z in cells}
            self.assertGreaterEqual(len(sides), 3, (cs.name, sides))
            self.assertTrue((cs.m.B[cells[:, 0], y + 2, cells[:, 1]] == fence).all(), cs.name)   # 3 high

    def test_nothing_walked_opens_on_the_hollow_roof(self):
        """measured in place16: the roof space is OMIT, so /place leaves the world's rock and springs in it. The
        passage is lined. NEGATIVE: take one lining block out and validate() refuses the blueprint."""
        _, cs = [b for b in self.bps if b[1].name == "long_axis_0"][0]
        k = cs.keep
        self.assertEqual(K.roof_leaks(cs), [])
        for x, y, z in ((k.S - 13, k.DECK + 1, k.oz + 6),      # the passage's north lining
                        (k.wt[0], k.DECK + 3, k.wt[1]),        # the lining over the west turret's stair head
                        (k.wt[0] - 3, k.DECK + 1, k.wt[1])):   # its closed west side
            saved = cs.m.B[x, y, z]
            self.assertGreater(saved, AIR, (x, y, z))
            try:
                cs.m.B[x, y, z] = OMIT
                self.assertTrue(any(e.startswith("T14") and "hollow roof" in e for e in K.validate(cs)), (x, y, z))
            finally:
                cs.m.B[x, y, z] = saved

    def test_a_tower_well_is_lidded_with_an_exit_onto_the_deck(self):
        """a fall down an open-topped well reached floor 0. NEGATIVE: lift the lid and validate() refuses it."""
        for _, cs in self.bps:
            self.assertEqual(K.open_wells(cs), [], cs.name)
            self.assertEqual([n for n, v in Built.reach_of(cs)["regions"].items() if v["reached"] == 0], [], cs.name)
        _, cs = self.bps[0]
        t = cs.towers[0]
        x, z = next((int(a), int(b)) for a, b in np.argwhere(t.oct & ~t.outer & ~t.capdisk))
        saved = cs.m.B[x, t.deck + 3, z]
        try:
            cs.m.B[x, t.deck + 3, z] = OMIT
            self.assertTrue(any("open to the sky" in e for e in K.validate(cs)))
        finally:
            cs.m.B[x, t.deck + 3, z] = saved

    def test_the_stair_reaches_every_storey_and_the_top(self):
        for _, cs in self.bps:
            r = Built.reach_of(cs)["regions"]
            for i in range(K.DRUM_STOREYS):
                self.assertGreater(r[f"drum {i} west"]["reached"], 0, cs.name)
                self.assertGreater(r[f"drum {i} east"]["reached"], 0, cs.name)   # through the seam
            self.assertGreater(r["drum top"]["reached"], 0, cs.name)


class TestCapExit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bps = Built.get()

    def test_a_cap_opens_toward_its_turret(self):
        """the cap's opening is the head of the tower's last flight, a floored cell in the cap's volume."""
        for _, cs in self.bps:
            for t in cs.towers:
                (p, _), = [(p, lb) for p, lb in cs.slots if lb == f"{t.label} cap"]
                self.assertEqual(p.front, t.turret, (cs.name, t.label))
                st = C.SLOTS[p.kind]
                (ox, oz), = st.openings
                x, y, z = (int(v) for v in kit.to_parent(p, st.size, ox, 0, oz))
                self.assertEqual(y, t.deck + 1)
                self.assertGreater(cs.m.B[x, t.deck, z], AIR, (cs.name, t.label))       # a floor under the opening
                self.assertEqual(cs.m.B[x, y, z], AIR)
                self.assertLessEqual(max(abs(x - t.tx), abs(z - t.tz)), 2, (cs.name, t.label))   # in the stair's well


# ---------------------------------------------------------------- refusals the grammar raises
class TestRefusals(unittest.TestCase):
    def test_a_slot_across_a_tile_seam_is_refused(self):
        cs = K.Castle("concentric", 0, SW.Palette())
        with self.assertRaises(ValueError) as e:
            cs.slot("tower7", (30, 13, 40), "north", "probe")     # x 30..36 crosses the seam at 32
        self.assertIn("crosses a tile seam", str(e.exception))

    def test_a_write_into_a_slot_volume_is_refused(self):
        cs = K.Castle("concentric", 0, SW.Palette())
        cs.slot("wing_s", (36, 13, 36), "north", "probe")
        cs.guard("clean")
        cs.m.put(40, 15, 40, K.PBB)
        with self.assertRaises(ValueError) as e:
            cs.guard("a test pass")
        self.assertIn("slot cell(s) written after a test pass", str(e.exception))

    def test_a_walk_off_the_landing_rhythm_is_refused(self):
        cs = K.Castle("concentric", 0, SW.Palette())
        K.plan_concentric(cs)
        t = cs.towers[0]
        t.walks = (t.walks[0] + 1,)
        with self.assertRaises(ValueError) as e:
            cs.build()
        self.assertIn("is not a landing + 3", str(e.exception))

    def test_a_gate_too_shallow_for_its_guardroom_is_refused(self):
        with self.assertRaises(ValueError):
            K.Gate("g", 50, 50, "south", out=2, inn=4)

    def test_validate_catches_the_margin_and_a_filled_slot(self):
        _, cs = K.blueprint("long_axis", 0, SW.Palette())
        self.assertEqual(K.validate(cs), [])
        cs.m.B[0, 20, 20] = cs.m.idx(K.PBB)
        p, _ = cs.slots[0]
        lo, _ = kit.box(p, C.SLOTS[p.kind].size)
        cs.m.B[lo[0] + 1, lo[1], lo[2] + 1] = cs.m.idx(K.PBB)
        errs = K.validate(cs)
        self.assertTrue(any(e.startswith("T14") for e in errs), errs)
        self.assertTrue(any(e.startswith("T13") for e in errs), errs)


# ---------------------------------------------------------------- the kit's checks on a shell
@unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
class TestKit(unittest.TestCase):
    """The kit (proc/kit.py) on one blueprint with stand-in rooms (castle.standins): real mazes and puzzles, AIR
    volumes for the other kinds (they fail T2 wherever the shell is not AIR), cones for the caps."""

    @classmethod
    def setUpClass(cls):
        import assets
        cls.pal = SW.Palette()
        cls.bp, cls.cs = K.blueprint("quadrangle", 0, cls.pal)
        cls.var = K.standins(cls.pal)
        cls.extra = {rel: d for rel, d in assets.data_files().items() if rel.startswith("data/")}

    def spec(self, model=None, slots=None):
        bp = kit.Blueprint(self.bp.name, self.bp.model if model is None else model, be=dict(self.bp.be),
                           slots=list(self.bp.slots if slots is None else slots))
        return kit.from_contract(C, pal=self.pal, blueprints=[bp], variants=self.var, extra=self.extra, pack="castle")

    def test_the_kit_accepts_the_shell(self):
        with tempfile.TemporaryDirectory() as td:
            rep = kit.build(self.spec(), td, quiet=True)
        b = rep["blueprints"][self.bp.name]
        self.assertEqual(b["tiles"], 16)
        self.assertEqual(b["contained"], 0)              # the lake is held by the shell itself (T14: rim only)
        self.assertLessEqual(rep["size"], kit.MAX_SIZE)

    def test_negative_a_block_in_a_cap_disk(self):
        """NEGATIVE T13: the shell must be AIR over every round cavity."""
        p = next(p for p, _ in self.cs.slots if p.kind.startswith("cap"))
        B = self.bp.model.copy()
        lo, _ = kit.box(p, C.SLOTS[p.kind].size)
        h = C.SLOTS[p.kind].size[0] // 2
        B[lo[0] + h, lo[1] + 3, lo[2] + h] = self.pal.state(K.PBB)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(kit.KitError) as e:
                kit.build(self.spec(model=B), td, quiet=True)
        self.assertIn("T13", str(e.exception))

    def test_negative_a_slot_moved_across_a_seam(self):
        """NEGATIVE T3: a wing slot shifted onto a tile seam is refused by the kit too."""
        slots = list(self.bp.slots)
        i = next(i for i, p in enumerate(slots) if p.kind.startswith("wing"))
        p = slots[i]
        st = C.SLOTS[p.kind]
        lo, hi = kit.box(p, st.size)
        shift = C.TILE - (lo[0] % C.TILE) - (hi[0] - lo[0]) // 2
        slots[i] = kit.Placed(p.kind, (p.origin[0] + shift, p.origin[1], p.origin[2]), p.front)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(kit.KitError) as e:
                kit.build(self.spec(slots=slots), td, quiet=True)
        self.assertIn("crosses a tile seam", str(e.exception))


# ---------------------------------------------------------------- vendor/ice/check_reach.py
if __name__ == "__main__":
    unittest.main()
