"""Tests for proc/vox.py (shape primitives) and proc/render.py (previews). Stdlib unittest + numpy; offline.

Each primitive: sizes, symmetry, no write outside its envelope (Model.limit raises on one), and the shape rule it
claims (cone pitch, a closed shell, corbel facing, bay symmetry).
"""
import ast
import hashlib
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS / "proc"))
sys.path.insert(0, str(SCRIPTS / "vendor"))
sys.path.insert(0, str(HERE.parent / "examples" / "nether_castle"))

import contract  # noqa: E402
import render as R  # noqa: E402
import vox as V  # noqa: E402
from structure_writer import AIR, OMIT, Palette  # noqa: E402

MC = "minecraft:"
STONE = MC + "polished_blackstone_bricks"
TRIM = MC + "chiseled_polished_blackstone"
ST = MC + "polished_blackstone_brick_stairs"
SL = MC + "polished_blackstone_brick_slab"
FENCE = V.fence(MC + "nether_brick_fence")


def names(m, mask3=None):
    """The block names of the model's cells (an object array) - for comparing across palettes."""
    lut = np.array([m.pal.string(i) for i in range(len(m.pal))], object)
    return lut[m.B] if mask3 is None else lut[m.B[mask3]]


def written(before, m):
    """Cells the call changed."""
    return np.argwhere(m.B != before)


def wall_box(m, x0, x1, y0, y1, z0, z1, mat=STONE):
    m.box(x0, y0, z0, x1, y1, z1, mat)


class TestModel(unittest.TestCase):
    def test_write_outside_the_model_raises_and_nothing_is_dropped(self):
        m = V.Model((8, 8, 8))
        for c in ((-1, 0, 0), (8, 0, 0), (0, 8, 0), (0, 0, -1)):
            with self.assertRaises(V.OutOfBounds, msg=c):
                m.put(*c, STONE)
        self.assertEqual(m.put(-1, 0, 0, STONE, where="solid"), 0)   # outside reads as OMIT: nothing to write
        self.assertFalse((m.B != OMIT).any())

    def test_limit_raises_outside_and_is_restored(self):
        m = V.Model((10, 10, 10))
        with m.limit(2, 2, 2, 5, 5, 5):
            m.put(2, 2, 2, STONE)
            with self.assertRaises(V.OutOfBounds):
                m.box(1, 2, 2, 4, 4, 4, STONE)
        self.assertIsNone(m.bounds)
        m.put(9, 9, 9, STONE)

    def test_states_parse_and_cache(self):
        m = V.Model((2, 2, 2))
        a = m.idx(V.stair(ST, "north", "top"))
        self.assertEqual(m.pal.entry(a), (ST, {"facing": "north", "half": "top", "shape": "straight",
                                               "waterlogged": "false"}))
        self.assertEqual(m.idx(V.stair(ST, "north", "top")), a)
        self.assertEqual(m.idx(MC + "air"), AIR)

    def test_noise_v_is_noise(self):
        rng = np.random.default_rng(1)
        pts = rng.integers(0, 4000, (500, 3))
        for salt in (0, 77):
            v = V.noise_v(pts[:, 0], pts[:, 1], pts[:, 2], salt)
            self.assertTrue(all(abs(V.noise(int(x), int(y), int(z), salt) - v[i]) < 1e-12
                                for i, (x, y, z) in enumerate(pts)))

    def test_where_filters(self):
        m = V.Model((4, 1, 1))
        m.put(0, 0, 0, STONE)
        m.put(1, 0, 0, MC + "air")
        self.assertEqual(m.box(0, 0, 0, 4, 1, 1, TRIM, where="empty"), 3)
        self.assertEqual(m.name(m.B[0, 0, 0]), STONE)
        self.assertEqual(m.box(0, 0, 0, 4, 1, 1, MC + "basalt", where="solid"), 4)


class TestMasks(unittest.TestCase):
    def test_disk_is_the_contract_slot_disk(self):
        """A round room (contract.Slot.disk) and the shell's cavity (vox.disk) must agree cell for cell (T2, T13)."""
        m = V.Model((40, 1, 40))
        for kind in ("tower7", "tower9", "tower11", "cap11", "cap13", "cap15"):
            s = contract.SLOTS[kind]
            W, _, D = s.size
            x0, z0 = 5, 7
            got = {(int(x) - x0, int(z) - z0) for x, z in np.argwhere(V.disk_box(m, x0, z0, W, D))}
            self.assertEqual(got, s.disk(), kind)
        for d_out in (11, 13, 15):                       # the tower's own cavity is the slot's disk at its corner
            d_in = d_out - 4
            cav = V.disk(m, 20, 20, d_in)
            got = {(int(x) - (20 - d_in // 2), int(z) - (20 - d_in // 2)) for x, z in np.argwhere(cav)}
            self.assertEqual(got, contract.SLOTS[f"tower{d_in}"].disk())

    def test_disk_symmetry_odd_and_even(self):
        m = V.Model((30, 1, 30))
        for d in (5, 6, 9, 12, 13):
            k = V.disk(m, 15, 15, d)
            xs, zs = np.nonzero(k)
            self.assertEqual(xs.max() - xs.min() + 1, d)
            self.assertEqual(zs.max() - zs.min() + 1, d)
            box = k[xs.min():xs.max() + 1, zs.min():zs.max() + 1]
            self.assertTrue((box == box[::-1, :]).all() and (box == box[:, ::-1]).all() and (box == box.T).all(), d)

    def test_ring_wall_has_no_leak(self):
        """disk(d) - disk(d - 4) is closed: no 4-neighbour of the cavity lies outside the outer disk."""
        m = V.Model((30, 1, 30))
        for d in (11, 13, 15):
            outer, inner = V.disk(m, 15, 15, d), V.disk(m, 15, 15, d - 4)
            self.assertFalse((V.dilate(inner, 1) & ~outer).any(), d)
            self.assertTrue((V.erode(outer, 2) | ~inner).all(), d)

    def test_mask_ops(self):
        m = V.Model((10, 1, 10))
        sq = V.rect(m, 2, 7, 2, 7)
        self.assertEqual(int(V.ring(sq, 1).sum()), 16)
        self.assertEqual(int(V.dilate(sq, 1).sum()), 25 + 20)
        self.assertEqual(int(V.dilate8(sq, 1).sum()), 49)
        self.assertEqual(int(V.erode(sq, 2).sum()), 1)


class TestShells(unittest.TestCase):
    def test_cylinder(self):
        m = V.Model((30, 12, 30))
        with m.limit(9, 2, 9, 22, 10, 22):                 # disk(13) round (15, 15): x 9..21
            outer, inner = V.cylinder(m, 15, 15, 13, 2, 10, STONE, wall=2)
        self.assertEqual(int((m.B == AIR).sum()), int(inner.sum()) * 8)
        self.assertEqual(int((m.B > AIR).sum()), int((outer & ~inner).sum()) * 8)

    def _closed(self, m, y0):
        """Every AIR cell of a round roof has a roof block somewhere above it, and no AIR cell touches the outside."""
        air = m.B == AIR
        for x, y, z in np.argwhere(air):
            if not (m.B[x, y + 1:, z] > AIR).any():
                return f"open above {x, y, z}"
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if m.B[x + dx, y, z + dz] == OMIT:
                    return f"open beside {x, y, z}"
        return None

    def test_profiles_are_closed_monotone_and_pitched(self):
        for label, prof, pitch in (("cone", V.profile_cone(7.5, 2.0), 2.0), ("spire", V.profile_spire(7.5), 3.0),
                                   ("tiered", V.profile_tiered(7.5), None), ("helm", V.profile_helm(7.5), None)):
            m = V.Model((24, 40, 24))
            top = V.revolve(m, 11, 11, 0, prof, STONE)
            self.assertIsNone(self._closed(m, 0), label)
            self.assertTrue(all(a >= b for a, b in zip(prof, prof[1:])), label)
            if pitch:
                base = np.argwhere(m.B[:, 0, :] > AIR)
                R = np.abs(base[:, 0] - 11).max() + 0.5
                rows = top + 1
                self.assertAlmostEqual(rows / R, pitch, delta=0.15, msg=f"{label}: {rows} rows over radius {R}")

    def test_tiered_has_ledges(self):
        prof = V.profile_tiered(7.5, tiers=3)
        steps = [a - b for a, b in zip(prof, prof[1:])]
        self.assertGreaterEqual(sum(1 for s in steps if s >= 0.99), 2)     # two set-backs onto drums
        self.assertGreaterEqual(sum(1 for s in steps if s == 0), 2)        # the drums are upright

    def test_cone_symmetry_eave_and_underlay(self):
        m = V.Model((24, 30, 24))
        V.cylinder(m, 11, 11, 13, 0, 10, STONE, wall=2)
        before = m.B.copy()
        with m.limit(11 - 7, 9, 11 - 7, 11 + 8, 30, 11 + 8):               # radius 7.5 = disk(15), rows 9..
            top = V.cone(m, 11, 11, 10, 6.5, MC + "red_nether_bricks", eave=1, underlay_slab=MC + "nether_brick_slab",
                         finial=[FENCE, MC + "lantern"])
        roof = m.B[11 - 8:11 + 9, 10:top - 1, 11 - 8:11 + 9] > AIR      # centred on the axis
        self.assertTrue((roof == roof[::-1, :, :]).all() and (roof == roof[:, :, ::-1]).all())
        self.assertTrue((roof == np.transpose(roof, (2, 1, 0))).all())
        under = np.argwhere(m.B[:, 9, :] != before[:, 9, :])
        d2 = (under[:, 0] - 11) ** 2 + (under[:, 1] - 11) ** 2
        self.assertTrue(len(under) and (d2 > 6.5 ** 2).all() and (d2 <= 7.5 ** 2).all())
        self.assertEqual({m.string(m.B[x, 9, z]) for x, z in under}, {V.slab(MC + "nether_brick_slab", "top")})
        self.assertEqual(m.name(m.B[11, top, 11]), MC + "lantern")

    def test_every_cap_profile_fits_its_contract_slot(self):
        """A cap template is its slot box (contract cap11/13/15, outer d = W - 4): every profile with a 1-block eave,
        its underlay at local y 0 and a 1-block finial must write only inside the box."""
        for kind in ("cap11", "cap13", "cap15"):
            W, H, D = contract.SLOTS[kind].size
            r_wall = (W - 4) / 2
            for label, prof in (("cone", V.profile_cone(r_wall + 1)), ("spire", V.profile_spire(r_wall + 1)),
                                ("tiered", V.profile_tiered(r_wall + 1)), ("helm", V.profile_helm(r_wall + 1))):
                m = V.Model((W, H, D))
                with m.limit(0, 0, 0, W, H, D):
                    V.cone(m, W // 2, D // 2, 1, r_wall, MC + "red_nether_bricks", eave=1, profile=prof,
                           underlay_slab=MC + "nether_brick_slab", finial=FENCE)
                cells = {(int(x), int(z)) for x, z in np.argwhere((m.B > AIR).any(1))}
                self.assertTrue(cells <= contract.SLOTS[kind].disk(), f"{kind} {label} leaves the round cavity")

    def test_platform_cone(self):
        m = V.Model((20, 30, 20))
        with m.limit(3, 0, 3, 16, 30, 16):
            top = V.platform_cone(m, 9, 9, 5, 13, MC + "polished_blackstone", STONE, MC + "red_nether_bricks",
                                  setback=2)
        self.assertEqual(m.B[9, 4, 9], m.idx(MC + "polished_blackstone"))        # deck
        self.assertEqual(m.name(m.B[9 + 4, 5, 9]), MC + "red_nether_bricks")      # the cone, radius 6.5 - 2
        self.assertEqual(m.B[9 + 5, 5, 9], AIR)                                   # the walk between cone and parapet
        self.assertEqual(m.name(m.B[9 + 6, 5, 9]), STONE)                         # parapet on the rim
        self.assertGreater(top, 10)


class TestGable(unittest.TestCase):
    def test_gable_shape(self):
        m = V.Model((30, 30, 20))
        x0, x1, z0, z1 = 4, 24, 5, 14
        m.column(V.ring(V.rect(m, x0, x1, z0, z1), 1), 0, 6, STONE)
        before = m.B.copy()
        with m.limit(x0 - 1, 5, z0 - 1, x1 + 1, 30, z1 + 1):
            top = V.gable(m, x0, x1, z0, z1, 6, MC + "red_nether_bricks", pitch=2.0, eave=1,
                          ridge=MC + "nether_wart_block", end=STONE, underlay_slab=MC + "nether_brick_slab")
        for x, y, z in np.argwhere(m.B[:, 6:, :] != before[:, 6:, :]):   # mirror across the ridge: z0 + z1 - 1 - z
            zz = z0 + z1 - 1 - z
            self.assertEqual(m.name(m.B[x, y + 6, z]), m.name(m.B[x, y + 6, zz]), (x, y + 6, z))
        rows = top - 6                                   # less the ridge row
        self.assertAlmostEqual(rows / ((z1 - z0) / 2 + 1), 2.0, delta=0.25)
        ridge = np.argwhere(m.B == m.idx(MC + "nether_wart_block"))
        self.assertEqual(len(ridge), (x1 - x0) + 2)      # the whole ridge, eave to eave
        self.assertTrue(all(m.B[x, y - 1, z] > AIR and m.name(m.B[x, y - 1, z]) != MC + "nether_wart_block"
                            for x, y, z in ridge), "a wart block with air below it (T11)")
        air = np.argwhere(m.B[:, 6:, :] == AIR)          # closed: every roof-space air cell has roof above it
        self.assertTrue(len(air) and all((m.B[x, y + 7:, z] > AIR).any() for x, y, z in air))
        ends = m.B[x0, 7, z0 + 1:z1 - 1]
        self.assertTrue((ends > AIR).all(), "the gable end is not closed")

    def test_gable_axis_z_is_the_same_roof_turned(self):
        a, b = V.Model((20, 20, 20)), V.Model((20, 20, 20))
        V.gable(a, 3, 12, 2, 17, 2, STONE, axis="z")
        V.gable(b, 2, 17, 3, 12, 2, STONE, axis="x")
        self.assertTrue(((a.B > AIR) == np.transpose(b.B > AIR, (2, 1, 0))).all())


class TestWallHeads(unittest.TestCase):
    def tower(self):
        m = V.Model((30, 30, 30))
        mass = V.disk(m, 15, 15, 13)
        m.column(mass, 0, 20, STONE)
        return m, mass

    def test_machicolation(self):
        m, mass = self.tower()
        gal = V.dilate8(mass, 1) & ~mass
        before = m.B.copy()
        with m.limit(0, 17, 0, 30, 23, 30):
            out = V.machicolate(m, mass, 20, SL, ST, MC + "polished_blackstone", STONE, cap=None, height=2)
        ch = written(before, m)
        self.assertTrue(all(gal[x, z] for x, _, z in ch), "a write off the gallery ring")
        self.assertEqual(out["corbels"] + len(out["holes"]), int(gal.sum()))
        self.assertGreater(len(out["holes"]), 8)
        for x, y, z in out["holes"]:
            self.assertEqual(m.B[x, y, z], AIR)
        for x, z in np.argwhere(gal):
            x, z = int(x), int(z)
            if (x, 19, z) in out["holes"]:
                continue
            self.assertEqual(m.string(m.B[x, 17, z]), V.slab(SL, "top"))
            name, props = V.split_state(m.string(m.B[x, 18, z]))
            self.assertEqual((name, props["half"], props["shape"]), (ST, "top", "straight"))
            dx, dz = V.DIRV[props["facing"]]
            self.assertTrue(mass[x + dx, z + dz] or (mass[x + dx, z - 1] or mass[x + dx, z + 1]),
                            "the corbel's back is not on the wall")
            self.assertGreater(m.B[x, 19, z], AIR)
        self.assertTrue(all((m.B[:, y, :][gal] > AIR).all() for y in (20, 21)), "the parapet is not continuous")
        merl = m.B[:, 22, :][gal] > AIR
        self.assertTrue(0.3 < merl.mean() < 0.7, "merlon 1 / crenel 1")

    def test_machicolation_closes_square_corners(self):
        m = V.Model((20, 20, 20))
        mass = V.rect(m, 5, 15, 5, 15)
        m.column(mass, 0, 10, STONE)
        V.machicolate(m, mass, 10, SL, ST, STONE, STONE)
        for x, z in ((4, 4), (15, 4), (4, 15), (15, 15)):
            self.assertGreater(m.B[x, 9, z], AIR, (x, z))
            self.assertGreater(m.B[x, 10, z], AIR, (x, z))

    def test_string_course_ledges_lean_on_the_wall(self):
        m, mass = self.tower()
        V.string_course(m, mass, 10, TRIM, ledge_stair=ST)
        self.assertTrue(m.notes["decor_stairs"])
        for x, y, z, bx, bz, _ in m.notes["decor_stairs"]:
            self.assertTrue(mass[x + bx, z + bz])
            props = V.split_state(m.string(m.B[x, y, z]))[1]
            self.assertEqual(V.DIRV[props["facing"]], (bx, bz))
            self.assertEqual(props["half"], "top")

    def test_crenels_open_gaps(self):
        m, mass = self.tower()
        V.crenels(m, mass, 20, STONE, cap=V.slab(SL))
        rim = V.ring(mass, 1)
        on = m.B[:, 20, :][rim] > AIR
        self.assertTrue(0.3 < on.mean() < 0.7)
        self.assertFalse((m.B[:, 20, :][~rim] > AIR).any())

    def test_talus_battered(self):
        m, mass = self.tower()
        V.talus(m, mass, 0, MC + "blackstone", rows=6, width=2)
        widths = []
        for y in range(6):
            band = (m.B[:, y, :] == m.idx(MC + "blackstone")) & ~mass
            widths.append(int(band.sum()))
            self.assertFalse((band & ~V.dilate(mass, 2)).any())
        self.assertEqual(widths, sorted(widths, reverse=True))
        self.assertGreater(widths[0], widths[-1])


class TestOpenings(unittest.TestCase):
    def wall(self, thick=2):
        """A wall along x with its outside to the south (face cells z = 10), `thick` deep, AIR behind it."""
        m = V.Model((30, 20, 20))
        wall_box(m, 2, 28, 0, 15, 11 - thick, 11)
        m.box(2, 0, 11 - thick - 3, 28, 15, 11 - thick, MC + "air")
        return m

    def test_lancets_1x3_and_2x5(self):
        for w, h in ((1, 3), (2, 5)):
            m = self.wall()
            before = m.B.copy()
            with m.limit(15 - 2, 3, 8, 15 + 2, 4 + h + 1, 11):
                ok = V.lancet(m, 15, 10, 4, "south", FENCE, w=w, h=h, frame=TRIM, head=TRIM, head_stair=ST,
                              light=MC + "shroomlight", sill=V.slab(SL, "top"))
            self.assertTrue(ok)
            cols = [15 + s for s in range(-(w // 2), -(w // 2) + w)]
            fences = sum(1 for x in cols for y in range(4, 4 + h) if m.name(m.B[x, y, 10]) == MC + "nether_brick_fence")
            self.assertEqual(fences, w * h - (2 if w >= 2 else 0))
            self.assertTrue(all(m.B[x, y, 9] == AIR for x in cols for y in range(4, 4 + h)), "not cut through")
            lights = [(x, z) for x, z in np.argwhere((m.B == m.idx(MC + "shroomlight")).any(1))]
            self.assertEqual(sorted((int(x), int(z)) for x, z in lights), [(cols[0] - 1, 9), (cols[-1] + 1, 9)])
            self.assertFalse(any(m.B[x, y, 10] == m.idx(MC + "shroomlight") for x in range(30) for y in range(20)),
                             "the light shows on the face")
            win = m.notes["windows"][-1]
            self.assertEqual((win["w"], win["h"], win["depth"]), (w, h, 2))
            if w == 2:
                f = [V.split_state(m.string(m.B[x, 4 + h - 1, 10]))[1]["facing"] for x in cols]
                self.assertEqual(f, ["west", "east"], "the head stairs' low steps are not on the jambs")
            self.assertTrue(all(c[2] in (9, 10) for c in written(before, m)))

    def test_lancet_refused_where_it_cannot_be_a_window(self):
        """NEGATIVE: a one-thick wall, something in front, and a solid mass with no inside are all refused, and
        nothing is written."""
        cases = []
        m = self.wall(thick=1)
        cases.append(("one thick", m))
        m = self.wall()
        m.put(15, 5, 11, STONE)
        cases.append(("blocked in front", m))
        m = V.Model((30, 20, 20))
        wall_box(m, 2, 28, 0, 15, 2, 11)
        cases.append(("blind (no air within 4)", m))
        for label, m in cases:
            before = m.B.copy()
            self.assertFalse(V.lancet(m, 15, 10, 4, "south", FENCE, w=2, h=5, frame=TRIM, light=MC + "shroomlight"),
                             label)
            self.assertTrue((m.B == before).all(), label)
        with self.assertRaises(ValueError):
            V.lancet(V.Model((5, 5, 5)), 2, 2, 1, "south", FENCE, w=1, h=2)

    def test_arch_cells(self):
        c = V.arch_cells(3, 5)
        self.assertEqual(sorted(c), sorted({(i, dy) for i in range(3) for dy in range(4)} | {(1, 4)}))
        for w in (1, 2, 3, 4, 5, 7):
            for h in range(2, 9):
                try:
                    cells = V.arch_cells(w, h)
                except ValueError:
                    continue
                self.assertEqual(cells, {(w - 1 - i, dy) for i, dy in cells}, (w, h))    # symmetric
                self.assertTrue(all((i, dy) in cells for i in range(w) for dy in (0, 1)), (w, h))   # walkable 2 high
                self.assertEqual(max(dy for _, dy in cells), h - 1)
        for w, h in ((5, 3), (1, 1), (2, 1)):          # NEGATIVE: no 2-high doorway at full width
            with self.assertRaises(ValueError, msg=(w, h)):
                V.arch_cells(w, h)

    def test_arch_door_portcullis_and_murder_holes(self):
        m = V.Model((20, 14, 16))
        wall_box(m, 2, 18, 0, 12, 4, 12)
        cells = V.arch_door(m, 10, 11, 1, "south", w=3, h=6, depth=8, frame=TRIM)
        for s, dy in cells:
            for z in range(4, 12):
                self.assertEqual(m.B[10 + s, 1 + dy, z], AIR)
        self.assertEqual(m.name(m.B[8, 1, 11]), TRIM)                 # the voussoir ring
        self.assertEqual(m.name(m.B[10, 7, 11]), TRIM)
        n = V.portcullis(m, 10, 11, 1, "south", w=3, h=6, t=2, lift=2)
        self.assertEqual(n, len([c for c in cells if c[1] >= 2]))
        self.assertTrue(all(m.B[10 + s, 1 + dy, 9] == AIR for s, dy in cells if dy < 2), "the drawn-up rows are shut")
        self.assertEqual(V.split_state(m.string(m.B[10, 4, 9]))[1]["north"], "false")
        holes = V.murder_holes(m, 9, 12, 5, 11, 8, slab_name=SL)
        self.assertEqual(holes, [(10, 8, 6), (10, 8, 8), (10, 8, 10)])
        self.assertTrue(all(m.string(m.B[c]) == V.slab(SL, "top") for c in holes))

    def test_slits_cross_and_negative(self):
        m = V.Model((30, 12, 30))
        V.cylinder(m, 15, 15, 13, 0, 10, STONE, wall=2)
        mass = V.disk(m, 15, 15, 13)
        before = m.B.copy()
        n = V.slits(m, mass, 3, 3, every=3, thick=2, shape="cross")
        self.assertGreater(n, 0)
        arms = 0
        loops = {(w["cols"][0][0] - V.DIRV[w["face"]][0] * t, w["cols"][0][1] - V.DIRV[w["face"]][1] * t)
                 for w in m.notes["windows"] for t in range(2)}
        for w in m.notes["windows"]:
            x, z = w["cols"][0]
            dx, dz = V.DIRV[w["face"]]
            self.assertTrue(all(m.B[x - dx * t, y, z - dz * t] == AIR for t in range(2) for y in range(3, 6)))
            sx, sz = (0, 1) if dx else (1, 0)
            for s in (-1, 1):                                  # an arm is a notch, or it is not cut
                a, b = x + sx * s, z + sz * s
                if m.B[a, 4, b] <= AIR and mass[a, b] and (a, b) not in loops:
                    arms += 1
                    self.assertGreater(m.B[a - dx, 4, b - dz], AIR, "an arm with no wall behind it")
        self.assertGreater(arms, 0)
        self.assertTrue(all(v == AIR for v in m.B[tuple(written(before, m).T)]))
        solid = V.Model((30, 12, 30))                  # NEGATIVE: no air behind the wall - never a blind slit
        V.cylinder(solid, 15, 15, 13, 0, 10, STONE)
        before = solid.B.copy()
        self.assertEqual(V.slits(solid, mass, 3, 3, every=3, thick=2), 0)
        self.assertTrue((solid.B == before).all())
        with self.assertRaises(ValueError):
            V.slits(m, mass, 3, 3, glaze=FENCE, splay=True)

    @staticmethod
    def leaks(m, mass, y):
        """Row y of a tower: can the air inside it reach the air outside it, 4-connected, through non-solid cells?"""
        inner = V.erode(mass, 2)
        seen = {(int(a), int(b)) for a, b in np.argwhere(inner)}
        st = list(seen)
        while st:
            a, b = st.pop()
            for p, q in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if not (0 <= p < m.W and 0 <= q < m.D) or (p, q) in seen or m.B[p, y, q] > AIR:
                    continue
                if not mass[p, q]:
                    return True
                seen.add((p, q))
                st.append((p, q))
        return False

    def test_a_glazed_loop_cannot_be_walked_round(self):
        """shapes cross and fishtail in the face-layer glaze the castle uses: no row of the wall lets the room's air
        out. NEGATIVE: cut one arm's wall, or take one grille out, and the row leaks."""
        for shape, row in (("cross", 4), ("fishtail", 3)):
            m = V.Model((30, 12, 30))
            V.cylinder(m, 15, 15, 13, 0, 10, STONE, wall=2)
            mass = V.disk(m, 15, 15, 13)
            n = V.slits(m, mass, 3, 3, every=4, thick=2, shape=shape, glaze=FENCE, glaze_t=0)
            self.assertGreater(n, 0)
            for y in (3, 4, 5):
                self.assertFalse(self.leaks(m, mass, y), (shape, y))
            w = m.notes["windows"][0]
            x, z = w["cols"][0]
            self.assertEqual(m.name(m.B[x, row, z]), MC + "nether_brick_fence")   # the grille is in the face layer
            saved = m.B[x, row, z]
            m.B[x, row, z] = AIR
            self.assertTrue(self.leaks(m, mass, row), "a loop with no grille must leak")
            m.B[x, row, z] = saved
            dx, dz = V.DIRV[w["face"]]
            sx, sz = (0, 1) if dx else (1, 0)
            cuts = [(x + sx * s, z + sz * s) for s in (-1, 1) if m.B[x + sx * s, row, z + sz * s] <= AIR]
            self.assertTrue(cuts, "no arm to test")
            a, b = cuts[0]
            m.B[a - dx, row, b - dz] = AIR                     # the wall behind the arm: the shipped an earlier version arm's bypass
            self.assertTrue(self.leaks(m, mass, row), "an arm with no wall behind it must leak")

    def test_a_later_loop_cannot_open_behind_an_earlier_arm(self):
        """arms are cut after every loop, so an arm is never left beside a neighbouring loop's open inner cell."""
        m = V.Model((30, 12, 30))
        V.cylinder(m, 15, 15, 13, 0, 10, STONE, wall=2)
        mass = V.disk(m, 15, 15, 13)
        V.slits(m, mass, 3, 3, every=2, thick=2, shape="cross", glaze=FENCE, glaze_t=0)
        self.assertFalse(self.leaks(m, mass, 4))


class TestButtresses(unittest.TestCase):
    def test_buttress_sets_off(self):
        m = V.Model((20, 20, 20))
        wall_box(m, 2, 18, 0, 16, 5, 8)
        before = m.B.copy()
        with m.limit(10, 0, 8, 11, 16, 11):
            V.buttress(m, 10, 7, "south", 0, 15, STONE, depth=3, cap_stair=ST)
        depth = [max((o for o in (1, 2, 3) if m.B[10, y, 7 + o] > AIR), default=0) for y in range(15)]
        self.assertEqual(depth, sorted(depth, reverse=True))
        self.assertEqual((depth[0], depth[-1]), (3, 1))
        caps = [(x, y, z) for x, y, z in written(before, m) if m.name(m.B[x, y, z]) == ST]
        self.assertEqual(len(caps), 3)
        for c in caps:
            p = V.split_state(m.string(m.B[tuple(c)]))[1]
            self.assertEqual((p["facing"], p["half"]), ("north", "bottom"))

    def test_clasping_and_diagonal(self):
        m = V.Model((20, 12, 20))
        mass = V.rect(m, 4, 12, 4, 12)
        m.column(mass, 0, 10, STONE)
        before = m.B.copy()
        V.clasping_buttress(m, mass, 11, 11, "se", 0, 8, TRIM, depth=2, back=1, cap_stair=ST)
        ch = written(before, m)
        self.assertFalse(any(mass[x, z] for x, _, z in ch), "a clasping buttress wrote into the mass")
        self.assertEqual({(int(x), int(z)) for x, y, z in ch if y == 0},
                         {(a, b) for a in range(10, 14) for b in range(10, 14)} - {(a, b) for a in (10, 11) for b in (10, 11)})
        m2 = V.Model((20, 12, 20))
        m2.column(mass, 0, 10, STONE)
        V.diagonal_buttress(m2, 11, 4, "ne", 0, 9, TRIM, depth=3)
        row = {(int(x), int(z)) for x, z in np.argwhere(m2.B[:, 0, :] == m2.idx(TRIM))}
        self.assertEqual(row, {(12, 3), (12, 4), (13, 2), (13, 3), (14, 1), (14, 2)})

    def test_flying_buttress_stays_between_wall_and_pier(self):
        m = V.Model((20, 24, 20))
        wall_box(m, 2, 18, 0, 20, 5, 8)
        with m.limit(9, 0, 8, 12, 24, 15):
            V.flying_buttress(m, 10, 7, "south", 18, 6, 0, STONE, width=1, pinnacle=[FENCE])
        tops = [max(y for y in range(24) if m.B[10, y, 7 + o] > AIR) for o in range(1, 7)]
        self.assertEqual(tops[:-1], sorted(tops[:-1], reverse=True))
        self.assertTrue((m.B[10, 0:16, 13] > AIR).all(), "the pier is not whole")
        self.assertEqual(m.name(m.B[10, tops[-1], 13]), MC + "nether_brick_fence")

    def test_bartizan(self):
        m = V.Model((20, 30, 20))
        before = m.B.copy()
        with m.limit(7, 0, 7, 12, 30, 12):            # disk(5) round (9, 9): x 7..11
            top = V.bartizan(m, 9, 9, 6, 4, 5, STONE, MC + "polished_blackstone", STONE, ST, MC + "red_nether_bricks",
                             door="north")
        corbel = [int((m.B[:, y, :] > AIR).sum()) for y in (3, 4, 5)]
        self.assertEqual(corbel, sorted(corbel), "the corbels do not widen upward")
        self.assertTrue(any(m.name(m.B[x, y, z]) == ST for x, y, z in written(before, m) if y < 6))
        self.assertEqual(m.B[9, 7, 9], AIR)
        self.assertEqual((m.B[9, 7, 7], m.B[9, 8, 7]), (AIR, AIR))         # the door, north
        self.assertEqual((m.B[11, 8, 9], m.B[11, 9, 9]), (AIR, AIR))       # a loop, east
        self.assertGreater(m.B[11, 7, 9], AIR)
        self.assertGreater(top, 12)


class TestRepeatSplit(unittest.TestCase):
    def test_covers_and_mirrors_every_length(self):
        for bay, pier in ((4, 1), (5, 1), (6, 2), (3, 1)):
            for L in range(1, 201):
                segs = V.repeat_split(L, bay=bay, pier=pier)
                pos = 0
                for kind, s, w in segs:
                    self.assertEqual(s, pos, (L, segs))
                    self.assertGreater(w, 0)
                    pos += w
                self.assertEqual(pos, L)
                widths = [w for _, _, w in segs]
                self.assertEqual(widths, widths[::-1], (L, bay, pier, segs))
                bays = [w for k, _, w in segs if k == "bay"]
                piers = [w for k, _, w in segs if k == "pier"]
                if piers:
                    self.assertLessEqual(max(bays) - min(bays), 1)
                    self.assertTrue(all(p == pier for i, p in enumerate(piers) if i != len(piers) // 2))
                    self.assertIn(piers[len(piers) // 2], (pier, pier + 1))
                    self.assertEqual(segs[0][0], "pier")
                    self.assertEqual(segs[-1][0], "pier")

    def test_known_split(self):
        self.assertEqual(V.repeat_split(30, bay=5, pier=1),
                         [("pier", 0, 1), ("bay", 1, 5), ("pier", 6, 1), ("bay", 7, 5), ("pier", 12, 1), ("bay", 13, 4),
                          ("pier", 17, 1), ("bay", 18, 5), ("pier", 23, 1), ("bay", 24, 5), ("pier", 29, 1)])
        self.assertEqual(V.repeat_split(2, bay=4, pier=1), [("bay", 0, 2)])


class TestWeather(unittest.TestCase):
    LADDER = {STONE: [MC + "cracked_polished_blackstone_bricks", MC + "blackstone"]}

    def build(self):
        m = V.Model((24, 20, 24))
        V.cylinder(m, 11, 11, 13, 0, 18, STONE, wall=2)
        m.column(V.disk(m, 11, 11, 9), 0, 1, MC + "polished_blackstone")
        V.lancet(m, 11, 17, 8, "south", FENCE, w=2, h=5, frame=TRIM)
        return m

    def test_only_ladder_keys_change_to_ladder_values_and_never_air(self):
        m = self.build()
        before = m.B.copy()
        seeds = V.damage_points(m, V.disk(m, 11, 11, 13), random.Random(3), 1, 17, n=16)
        self.assertGreaterEqual(len(seeds), 12)
        st = V.weather(m, self.LADDER, seeds, seed=5, stain={STONE: MC + "blackstone"})
        self.assertGreater(st["weathered"], 0)
        self.assertGreater(st["stained"], 0)
        ch = written(before, m)
        self.assertTrue(0 < len(ch) <= st["weathered"] + st["stained"])      # a stained cell may be weathered first
        self.assertTrue(all(m.name(before[tuple(c)]) == STONE for c in ch))
        self.assertTrue(all(m.name(m.B[tuple(c)]) in (MC + "cracked_polished_blackstone_bricks", MC + "blackstone")
                            for c in ch))
        self.assertEqual(int((m.B <= AIR).sum()), int((before <= AIR).sum()), "weathering made or filled air")

    def test_exposed_only_keeps_buried_cells(self):
        m = V.Model((12, 12, 12))
        m.box(0, 0, 0, 12, 12, 12, STONE)
        before = m.B.copy()
        V.weather(m, self.LADDER, [(6, 6, 6)], radius=(5.0, 5.0), seed=1)
        self.assertTrue((m.B == before).all(), "a buried cell was weathered")
        V.weather(m, self.LADDER, [(6, 6, 6)], radius=(5.0, 5.0), seed=1, exposed_only=False)
        self.assertFalse((m.B == before).all())

    def test_stain_strip_under_each_window(self):
        m = self.build()
        before = m.B.copy()
        V.weather(m, {}, [], seed=2, stain={STONE: MC + "basalt"}, stain_rows=(3, 3))
        win = m.notes["windows"][0]
        for x, z in win["cols"]:
            self.assertEqual([m.name(m.B[x, y, z]) for y in (win["y0"] - 2, win["y0"] - 3, win["y0"] - 4)],
                             [MC + "basalt"] * 3)
            self.assertEqual(m.B[x, win["y0"] - 5, z], before[x, win["y0"] - 5, z])

    def test_deterministic_and_seeded(self):
        a, b, c = self.build(), self.build(), self.build()
        pts = [(5, 4, 11), (17, 12, 11), (11, 9, 17)]
        for mm, s in ((a, 7), (b, 7), (c, 8)):
            V.weather(mm, self.LADDER, pts, seed=s)
        self.assertTrue((a.B == b.B).all())
        self.assertFalse((a.B == c.B).all())

    def test_refuses_air_and_shaped_outputs(self):
        """NEGATIVE (T5): an output that is air or not a full block is refused before anything is written."""
        for bad in ({STONE: [MC + "air"]}, {STONE: [MC + "cave_air"]}, {STONE: [ST]}, {ST: [STONE]},
                    {STONE: [MC + "lava"]}, {STONE: [V.slab(SL)]}):
            m = self.build()
            before = m.B.copy()
            with self.assertRaises(ValueError, msg=bad):
                V.weather(m, bad, [(11, 9, 17)], seed=1)
            self.assertTrue((m.B == before).all())
        with self.assertRaises(ValueError):
            V.weather(self.build(), {}, [], stain={STONE: MC + "air"})


class TestBaseStates(unittest.TestCase):
    def test_connections_are_left_for_connect(self):
        """T6: vox writes base states only; connect.py computes stair shapes and wall / fence / bar sides."""
        m = V.Model((40, 40, 30))
        mass = V.disk(m, 12, 12, 13)
        V.cylinder(m, 12, 12, 13, 0, 20, STONE, wall=2)
        V.string_course(m, mass, 6, TRIM, ledge_stair=ST)
        V.machicolate(m, mass, 20, SL, ST, STONE, STONE)
        V.lancet(m, 12, 18, 8, "south", FENCE, w=2, h=5, head_stair=ST)
        V.crenels(m, V.rect(m, 25, 38, 5, 9), 10, STONE, gap=(V.wall_state(MC + "polished_blackstone_brick_wall"),
                                                                V.wall_state(MC + "polished_blackstone_brick_wall")))
        wall_box(m, 27, 36, 0, 8, 5, 9)
        V.arch_door(m, 31, 8, 1, "south", w=3, h=5, depth=4)
        self.assertGreater(V.portcullis(m, 31, 8, 1, "south", w=3, h=5, t=1), 0)
        V.spiral(m, 31, 20, 1, 9, SL, ST, STONE)
        seen = set()
        for i in np.unique(m.B):
            name, props = V.split_state(m.string(i))
            if name.endswith("_stairs"):
                self.assertEqual(props["shape"], "straight", m.string(i))
                seen.add("stairs")
            if name.endswith("_wall"):
                self.assertEqual({props[d] for d in ("east", "north", "south", "west")}, {"none"})
                seen.add("wall")
            if name.endswith(("_fence", "iron_bars")):
                self.assertEqual({props[d] for d in ("east", "north", "south", "west")}, {"false"})
                seen.add(name)
        self.assertEqual(seen, {"stairs", "wall", MC + "nether_brick_fence", MC + "iron_bars"})


# ---------------------------------------------------------------- a bottom stair on a lane faces the next tread up
def tread(state, y):
    """(lo, hi) walk surface of a tread block at row y, or None."""
    n, p = V.split_state(state or "")
    if n.endswith("_slab"):
        return (y + 0.5, y + 0.5) if p.get("type", "bottom") == "bottom" else (y + 1.0, y + 1.0)
    if n.endswith("_stairs"):
        return (y + 0.5, y + 1.0) if p.get("half") == "bottom" else (y + 1.0, y + 1.0)
    return None


def lane_faults(get, cx, cz, y0, y_top):
    """Both lanes of the well at (cx, cz), rows y0..y_top: (stairs seen, [every stair not facing its next tread]).
    get(x, y, z) -> a state string. The lanes are read in climbing order, so the walker's blind spot (it treats a stair
    as a full block) does not matter here."""
    n, bad = 0, []
    for ring in (1, 2):
        tr = []
        for dx in range(-ring, ring + 1):
            for dz in range(-ring, ring + 1):
                if max(abs(dx), abs(dz)) != ring:
                    continue
                for y in range(y0, y_top + 1):
                    t = tread(get(cx + dx, y, cz + dz), y)
                    if t is not None:
                        tr.append((t[0], t[1], dx, dz, y))
        tr.sort()
        for i, (lo, hi, dx, dz, y) in enumerate(tr):
            s = get(cx + dx, y, cz + dz)
            if not V.split_state(s)[0].endswith("_stairs"):
                continue
            n += 1
            if i + 1 == len(tr):
                continue                                       # the top stair has no next tread
            nx, nz = tr[i + 1][2], tr[i + 1][3]
            want = V.NAME_OF.get((nx - dx, nz - dz))
            if want is None or V.split_state(s)[1]["facing"] != want or V.split_state(s)[1]["half"] != "bottom":
                bad.append((cx + dx, y, cz + dz, s, want))
    return n, bad


def straight_fault(get, x, y, z):
    """None when the bottom stair at (x, y, z) climbs: in front of it a bottom stair one row up, or a full block in its
    own row with air over it (it meets that surface flush). Else why not."""
    n, p = V.split_state(get(x, y, z))
    if not n.endswith("_stairs") or p.get("half") != "bottom":
        return f"not a bottom stair: {get(x, y, z)}"
    fx, fz = V.DIRV[p["facing"]]
    up = V.split_state(get(x + fx, y + 1, z + fz) or "")
    if up[0].endswith("_stairs") and up[1].get("half") == "bottom" and up[1]["facing"] == p["facing"]:
        return None
    level = get(x + fx, y, z + fz)
    if level and tread(level, y) is None and V.full_solid(level) and tread(get(x + fx, y + 1, z + fz), y + 1) is None \
            and V.split_state(get(x + fx, y + 1, z + fz) or "")[0] in ("", MC + "air"):
        return None
    return f"faces {p['facing']} at {get(x + fx, y, z + fz)!r} under {get(x + fx, y + 1, z + fz)!r}"


class TestStairFacing(unittest.TestCase):
    """. 'Wrong' is a criterion: the walker cannot tell the two facings apart, so the user's eye is the last
    gate; this holds what was measured, over every spiral and straight flight the castle builds."""

    @classmethod
    def setUpClass(cls):
        import castle as K
        from structure_writer import Palette as Pal
        cls.K = K
        cls.pal = Pal()
        cls.bps = K.blueprints(cls.pal)

    @staticmethod
    def getter(B, pal):
        return lambda x, y, z: pal.string(int(B[x, y, z])) if 0 <= y < B.shape[1] else ""

    def test_a_bare_spiral_at_every_rise(self):
        for y0, y_top in ((1, 5), (1, 7), (1, 8), (1, 9), (1, 13), (4, 21)):
            m = V.Model((12, 30, 12))
            V.spiral(m, 6, 6, y0, y_top, SL, ST, STONE)
            n, bad = lane_faults(lambda x, y, z: m.string(m.B[x, y, z]), 6, 6, y0, y_top)
            self.assertGreater(n, 0)
            self.assertEqual(bad, [], (y0, y_top))

    def test_every_flight_of_every_blueprint(self):
        total = 0
        for _, cs in self.bps:
            get = self.getter(cs.m.B, cs.pal)
            fl = cs.m.notes["flights"]
            self.assertGreaterEqual(len(fl), 9, cs.name)
            for f in fl:
                n, bad = lane_faults(get, f["cx"], f["cz"], f["start"], f["f_hi"])
                total += n
                self.assertEqual(bad, [], (cs.name, f))
        self.assertGreater(total, 1000)

    def test_every_straight_flight_of_every_blueprint(self):
        total = 0
        for _, cs in self.bps:
            get = self.getter(cs.m.B, cs.pal)
            for x, y, z in cs.m.notes["straight"]:
                self.assertIsNone(straight_fault(get, x, y, z), (cs.name, x, y, z))
                total += 1
        self.assertGreater(total, 150)

    def test_negative_a_turned_stair_is_found(self):
        """NEGATIVE: the shipped an earlier version corner (a tread facing the way it was entered), and a straight stair turned back."""
        m = V.Model((12, 30, 12))
        V.spiral(m, 6, 6, 1, 7, SL, ST, STONE)
        get = lambda x, y, z: m.string(m.B[x, y, z])
        corners = [(x, y, z) for x, y, z in np.argwhere(m.B > AIR) if get(x, y, z).startswith(ST)
                   and abs(x - 6) == 1 and abs(z - 6) == 1]
        self.assertTrue(corners)
        x, y, z = (int(v) for v in corners[0])
        n, p = V.split_state(get(x, y, z))
        for f in V.DIRV:
            if f == p["facing"]:
                continue
            m.put(x, y, z, V.stair(ST, f))
            self.assertTrue(lane_faults(get, 6, 6, 1, 7)[1], f)
        _, cs = self.bps[0]
        x, y, z = cs.m.notes["straight"][0]
        saved = cs.m.B[x, y, z]
        n, p = V.split_state(cs.m.string(saved))
        try:
            cs.m.B[x, y, z] = cs.m.idx(V.stair(ST, V.OPP[p["facing"]]))
            self.assertIsNotNone(straight_fault(self.getter(cs.m.B, cs.pal), x, y, z))
        finally:
            cs.m.B[x, y, z] = saved


class TestVendoredRender(unittest.TestCase):
    def test_render_writes_both_views_in_nether_colours(self):
        m = V.Model((16, 20, 16))
        V.cylinder(m, 7, 7, 9, 0, 8, STONE, wall=1)
        V.cone(m, 7, 7, 8, 4.5, MC + "red_nether_bricks", underlay_slab=MC + "nether_brick_slab")
        with tempfile.TemporaryDirectory() as td:
            out = R.render(m, Path(td) / "t", scale=2)
            for p in out:
                im = np.asarray(__import__("PIL.Image", fromlist=["Image"]).open(p))
                self.assertGreater(int((im[..., :3] != (34, 38, 46)).any(-1).sum()), 50, p)
        ns = R.load_vendored()
        ns["COL"].update(R.NETHER_COL)
        for i in range(2, len(m.pal)):
            self.assertNotEqual(ns["color_of"](m.pal.string(i)), (255, 120, 0), m.pal.string(i))

    def test_iso_depth_test(self):
        """A dark wall in front of a bright floor: inside the wall's own silhouette the corrected iso is pixel for
        pixel the wall alone. NEGATIVE: the vendored iso is not (the bleed this port exists to fix)."""
        m = V.Model((30, 12, 20))
        wall_box(m, 5, 25, 0, 10, 10, 12)
        alone = V.Model((30, 12, 20))
        wall_box(alone, 5, 25, 0, 10, 10, 12)
        m.box(0, 0, 0, 30, 1, 10, MC + "lava")
        with tempfile.TemporaryDirectory() as td:
            R.render(alone, Path(td) / "a", scale=3)
            R.render(m, Path(td) / "b", scale=3, keep_vendored_iso=True)
            img = __import__("PIL.Image", fromlist=["Image"])
            a = np.asarray(img.open(Path(td) / "a_iso.png"))[..., :3]
            b = np.asarray(img.open(Path(td) / "b_iso.png"))[..., :3]
            v = np.asarray(img.open(Path(td) / "b_iso_vendored.png"))[..., :3]
        sil = (a != (34, 38, 46)).any(-1)
        self.assertGreater(int(sil.sum()), 500)
        self.assertEqual(int((a[sil] != b[sil]).any(-1).sum()), 0, "the floor shows through the wall")
        self.assertGreater(int((a[sil] != v[sil]).any(-1).sum()), 0, "the vendored iso no longer bleeds: re-check")


if __name__ == "__main__":
    unittest.main()
