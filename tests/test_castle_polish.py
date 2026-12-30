"""Tests for the polish of the generated Nether castle (DESIGN.md sections 12 and 12.1): stairs in the walls, the
roof space, dressed roofs, wing doors and porches, the ward pass, floors, the block mix, Room.mob's reservation and the
parkour's marks. Every gate has a case that must fail. Offline; stdlib unittest + numpy.
"""
import copy
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
EXAMPLE = HERE.parent / "examples" / "nether_castle"
for _p in (EXAMPLE, SCRIPTS, SCRIPTS / "vendor"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _config  # noqa: E402
import castle as K  # noqa: E402
import contract as C  # noqa: E402
import mazes  # noqa: E402
import rooms as R  # noqa: E402
import structure_writer as SW  # noqa: E402
from proc import kit  # noqa: E402
from proc import puzzles as P  # noqa: E402
from proc import vox as V  # noqa: E402

OMIT, AIR = SW.OMIT, SW.AIR
_BUILT = {}
# kind -> mob slots over its variants: an earlier version's counts, but wing_l, 10 there (its rooms' draws moved with the aisle)
PINNED_MOB_SLOTS = {"drum_lookout": 7, "drum_room": 13, "guardroom": 4, "keep_ante": 3, "keep_crypt": 3, "keep_hall": 10,
                    "keep_upper": 9, "tower11": 21, "tower7": 26, "tower9": 25, "wing_l": 13, "wing_s": 11}


def mob_slot_counts(cat):
    return {k: sum(c.kind == "mob" for v in vs for c in v.slots) for k, vs in sorted(cat.items())
            if any(c.kind == "mob" for v in vs for c in v.slots)}


def bps():
    if not _BUILT:
        pal = SW.Palette()
        for b, cs in K.blueprints(pal):
            _BUILT[cs.name] = cs
    return _BUILT


def wings(cs):
    return [p for p in cs.parts if isinstance(p, K.Wing)]


class RestoreB:
    def __init__(self, cs):
        self.cs = cs

    def __enter__(self):
        self.B = self.cs.m.B.copy()
        return self.cs

    def __exit__(self, *a):
        self.cs.m.B[:] = self.B


class TestRoofSpace(unittest.TestCase):
    def test_every_roof_space_is_walked_to_and_closed(self):
        for cs in bps().values():
            r = K.reach(cs)["regions"]
            self.assertEqual(K.roof_open(cs), [], cs.name)
            names = [a.label for a in cs.attics]
            self.assertIn("walk keep roof", names, cs.name)
            self.assertEqual(len(names), len(wings(cs)) + 1, cs.name)
            for n in names:
                self.assertGreater(r[n]["reached"], 0, (cs.name, n))
                self.assertGreater(r[n]["probes"], 50, (cs.name, n))

    def test_a_probe_in_omit_is_no_probe(self):
        """NEGATIVE: the walker takes OMIT for passable, so a roof space left OMIT must not count as reached."""
        cs = bps()["long_axis_0"]
        with RestoreB(cs):
            cs.m.B[cs.attics[0].mask] = OMIT
            self.assertEqual(K.regions(cs)[cs.attics[0].label], [])

    def test_an_unglazed_dormer_is_a_hole(self):
        """NEGATIVE: take a dormer's glaze out and roof_open names it, and validate refuses the blueprint."""
        cs = bps()["concentric_0"]
        at = next(a for a in cs.attics if a.label.startswith("roof wing"))
        fence = {i for i in np.unique(cs.m.B) if cs.pal.name(int(i)) == "minecraft:nether_brick_fence"}
        ring = np.zeros(cs.m.B.shape, bool)
        ring[:, :, 1:] |= at.mask[:, :, :-1]
        ring[:, :, :-1] |= at.mask[:, :, 1:]
        ring[1:] |= at.mask[:-1]
        ring[:-1] |= at.mask[1:]
        cells = np.argwhere(ring & np.isin(cs.m.B, list(fence)))
        self.assertGreater(len(cells), 0)
        with RestoreB(cs):
            cs.m.B[tuple(cells[0])] = AIR
            self.assertTrue(K.roof_open(cs))
            self.assertTrue(any(e.startswith("roof_open") for e in K.validate(cs)))

    def test_the_keep_roof_lies_past_the_puzzle(self):
        """NEGATIVE: a door from the F2 side of a walk into the keep's roof space falls to t18, whose prefix names it."""
        cs = bps()["concentric_0"]
        self.assertEqual(K.t18(cs), [])
        k = cs.keep
        with RestoreB(cs):
            # a shaft from the ward's side of the keep up into the roof space, round the puzzle
            cs.m.box(k.S + 16, 13, k.z1, k.S + 17, 50, k.z1 + 1, K.LADDER_BLOCK + "[facing=south,waterlogged=false]")
            cs.m.box(k.S + 16, 47, k.oz + 5, k.S + 17, 50, k.z1, K.AIR)
            self.assertTrue(any("walk keep roof" in e for e in K.t18(cs)), K.t18(cs))


class TestDoors(unittest.TestCase):
    def test_side_doors_are_cut_and_reached_apart(self):
        n = 0
        for cs in bps().values():
            self.assertEqual(K.wing_doors(cs), [], cs.name)
            for w in wings(cs):
                for d in w.sides:
                    x, z = d["wall"]
                    self.assertTrue(all(cs.m.B[x, w.base + 1 + r, z] == AIR for r in (0, 1, 2)), (cs.name, w.label))
                    n += 1
        self.assertGreater(n, 20)

    def test_a_door_that_leads_nowhere_is_named(self):
        """NEGATIVE: wall the ground before a side door and wing_doors names it."""
        cs = bps()["concentric_1"]
        w = next(w for w in wings(cs) if w.sides)
        d = w.sides[0]
        fx, fz = K.DIRV[d["face"]]
        tx, tz = K.tan(d["face"])
        with RestoreB(cs):
            x, z = d["wall"]
            for k in (1, 2, 3):
                for a in range(-6, 7):
                    for b in range(-6, 7):
                        c = (x + fx * k + tx * a + fx * b, z + fz * k + tz * a + fz * b)
                        if max(abs(tx * a + fx * (k + b)), abs(tz * a + fz * (k + b))) in (3, 4) and 2 < c[0] < 126 \
                                and 2 < c[1] < 126 and not w.walls[c]:
                            cs.m.B[c[0], w.base + 1:w.base + 8, c[1]] = cs.m.idx(K.PBB)
            self.assertTrue(K.wing_doors(cs))

    def test_no_window_in_a_door_span(self):
        for cs in bps().values():
            for w in wings(cs):
                for d in w.sides:
                    (x, z), face = d["wall"], d["face"]
                    fx, fz = K.DIRV[face]
                    tx, tz = K.tan(face)
                    for a in range(-1, 2):
                        self.assertNotIn("fence", cs.m.string(cs.m.B[x + fx + tx * a, w.base + 3, z + fz + tz * a]))

    def test_the_closed_ward_is_opened(self):
        """NEGATIVE: quadrangle_0's north-east ward (376 cells, m1) is closed at ground level with no pass."""
        cs = bps()["quadrangle_0"]
        self.assertEqual(K.wards_open(cs), [])
        self.assertTrue(any("a pass through the back range" in n for n in cs.notes))
        with mock.patch.object(K, "ward_passes", lambda c: 0):
            _, cs2 = K.blueprint("quadrangle", 0, SW.Palette())
        self.assertTrue(K.wards_open(cs2))


class TestStairs(unittest.TestCase):
    def test_flights_stand_where_ladders_stood(self):
        """cut 10 wall ladders over 8 blueprints; a flight takes each that fits."""
        flights = sum(n.count(": a flight of") for cs in bps().values() for n in cs.notes)
        ladders = sum(": a ladder at" in n for cs in bps().values() for n in cs.notes)
        self.assertGreaterEqual(flights, 7)
        self.assertLessEqual(ladders, 2)

    def test_a_flight_leaves_the_walk_a_lane(self):
        for cs in bps().values():
            r = K.reach(cs)["regions"]
            for kind, ring, name, cells in K.walk_regions(cs):
                self.assertEqual(r[name]["reached"], len(cells), (cs.name, name))


class TestRoofDress(unittest.TestCase):
    def slope(self, cs, w):
        x0, x1, z0, z1, y0, axis, pitch, eave = w.gable()
        return V.gable_face(cs.m, x0, x1, z0, z1, y0, axis, pitch, eave)

    def test_no_slope_runs_plain(self):
        """the user: the roofs are "giagantic, needs to be more decorated". On every slope of every long house and the keep no
        course of plain tile runs more than 8 cells without a rib, a pattern tile, a dormer or a band."""
        plain = {K.RNB, K.NB, K.CNB}
        for cs in bps().values():
            k = cs.keep
            faces = [(w.label, self.slope(cs, w)) for w in wings(cs)]
            faces.append(("keep", V.gable_face(cs.m, k.S - 18, k.S + 18, k.oz, k.oz + 21, k.DECK + 1, "x", k.roof_pitch, 0)))
            for label, face in faces:
                rows = {}
                for x, y, z, a, v, side in face:
                    rows.setdefault((side, v), {})[a] = cs.m.name(cs.m.B[x, y, z])
                dress = 0
                for key, cells in rows.items():
                    if key[1] == 0:                          # the eave's own row
                        continue
                    run = best = 0
                    for a in sorted(cells):
                        run = run + 1 if cells[a] in plain else 0
                        best = max(best, run)
                        dress += cells[a] not in plain
                    self.assertLessEqual(best, 8, (cs.name, label, key))
                self.assertGreater(dress, 40, (cs.name, label))

    def test_each_long_house_has_dormers_a_chimney_and_cresting(self):
        for cs in bps().values():
            for w in wings(cs):
                x0, x1, z0, z1 = w.roof_rect
                B = cs.m.B[x0 - 1:x1 + 1, w.y0:, z0 - 1:z1 + 1]
                names = {cs.m.name(i) for i in np.unique(B) if i > AIR}
                self.assertIn(K.MC + "campfire", names, (cs.name, w.label))
                self.assertIn(K.MC + "nether_brick_fence", names, (cs.name, w.label))
                self.assertIn(K.MC + "lantern", names, (cs.name, w.label))

    def test_decor_draws_nothing_from_the_layout_rng(self):
        """NEGATIVE of a kind: with roofs and floors undressed the plan's Random ends in the same state."""
        a = K.Castle("long_axis", 1, SW.Palette())
        K.plan_long_axis(a)
        K.wing_works(a)
        a.build()
        with mock.patch.object(K, "dress_roof", lambda *x, **y: None), mock.patch.object(K.Castle, "floors", lambda s: None):
            b = K.Castle("long_axis", 1, SW.Palette())
            K.plan_long_axis(b)
            K.wing_works(b)
            b.build()
        self.assertEqual(a.rng.getstate(), b.rng.getstate())

    def test_the_lookout_keeps_its_windows(self):
        """The dress takes no window, and nothing of it stands on the lookout's row but a finial far off."""
        def windows(cs):
            k = cs.keep
            y = k.drum_floors[-1] + 2
            return int(sum(cs.m.name(i) == K.MC + "nether_brick_fence" for i in cs.m.B[:, y, :][V.disk(cs.m, k.S, k.oz + 11, 14)]))
        for cs in bps().values():
            with mock.patch.object(K, "dress_roof", lambda *x, **y: None):
                _, bare = K.blueprint(cs.plan, cs.seed, SW.Palette())
            self.assertEqual(windows(cs), windows(bare), cs.name)
            k = cs.keep
            y = k.drum_floors[-1] + 2
            x0, x1, z0, z1 = k.S - 18, k.S + 18, k.oz, k.oz + 21
            drum = V.disk(cs.m, k.S, k.oz + 11, 14) | V.octagon(cs.m, k.S - 10, k.oz + 11, 3.6)
            mask = V.rect(cs.m, x0, x1, z0, z1) & ~drum
            names = {cs.m.name(i) for i in np.unique(cs.m.B[:, y:, :][np.broadcast_to(mask[:, None, :], cs.m.B[:, y:, :].shape)])}
            self.assertFalse({K.MC + "campfire", K.CHIS, K.DT} & names, cs.name)


class TestFloors(unittest.TestCase):
    def test_floors_are_dressed_and_the_maze_is_not(self):
        cs = bps()["concentric_0"]
        with mock.patch.object(K.Castle, "floors", lambda s: None):
            _, bare = K.blueprint("concentric", 0, SW.Palette())
        changed = 0
        for p, label in cs.slots:
            st = C.SLOTS[p.kind]
            (x0, y0, z0), (x1, _, z1) = kit.box(p, st.size)
            a = [cs.m.string(i) for i in cs.m.B[x0:x1, y0 - 1, z0:z1].ravel()]
            b = [bare.m.string(i) for i in bare.m.B[x0:x1, y0 - 1, z0:z1].ravel()]
            diff = sum(i != j for i, j in zip(a, b))
            if p.kind == "keep_maze":
                self.assertEqual(diff, 0, label)
            else:
                changed += diff > 0
        self.assertGreater(changed, 30)

    def test_no_turning_state_at_an_anchor(self):
        for cs in bps().values():
            for p, label in cs.slots:
                c = kit.floor_cell(p, C.SLOTS[p.kind])
                n, props = cs.pal.entry(int(cs.m.B[c]))
                self.assertFalse(set(props) & {"axis", "facing", "rotation"}, (cs.name, label, n))


@unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
class TestRooms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pal = SW.Palette()
        cls.cat = R.catalogue(cls.pal)

    def test_no_chain_or_lantern_over_a_mob(self):
        """item 9: a chain could hang onto a spawner (rooms.py:256, seen at -262,44,-2956)."""
        n = 0
        for kind, vs in self.cat.items():
            for v in vs:
                st = R.SLOT_TYPES.get(kind)
                for c in v.slots:
                    if c.kind == "mob":
                        x, _, z = c.origin
                        self.assertTrue(all(v.model[x, y, z] == AIR for y in (1, 2)), (kind, v.name, c.origin))
                        names = [self.pal.name(int(v.model[x, y, z])) for y in range(3, st.size[1])]
                        self.assertFalse([n_ for n_ in names if "chain" in n_ or "lantern" in n_], (kind, v.name, c.origin))
                        n += 1
        self.assertGreater(n, 100)

    def test_mob_slots_per_kind_are_pinned(self):
        """a change that empties a room's mob slots passes every other check silently."""
        self.assertEqual(mob_slot_counts(self.cat), PINNED_MOB_SLOTS)

    def test_every_stable_keeps_its_striders(self):
        """a skip wider than the aisle took wing_s from 19 striders to 4, and left stable_0 with none."""
        for kind, least_each, least_all in (("wing_s", 2, 8), ("wing_l", 4, 16)):
            total = 0
            for v in [v for v in self.cat[kind] if v.rtype == "stable"]:
                n = v.info.get("strider", 0)
                self.assertGreaterEqual(n, least_each, (kind, v.name))
                total += n
            self.assertGreaterEqual(total, least_all, kind)

    def test_a_mob_is_refused_under_a_light(self):
        """NEGATIVE: the column is checked: hall, ante, upper and crypt call _mobs after their lights."""
        r = R.Room("keep_ante", "ante", 1, self.pal)
        r.put(4, r.H - 1, 4, R.CHAIN)
        self.assertFalse(r.mob("guard", 4, 4))
        self.assertTrue(r.mob("guard", 6, 4))
        self.assertFalse(r.free([(6, r.H - 1, 4)], floor=False))

    def test_every_wing_keeps_its_cross_aisle(self):
        for kind in ("wing_s", "wing_l"):
            zs = C.WING_SIDE_Z[kind]
            self.assertEqual(C.SLOTS[kind].openings[0], (C.SLOTS[kind].size[0] // 2, 0))
            for v in self.cat[kind]:
                self.assertEqual(R.check(kind, v, self.pal), [], v.name)
                carpet = [self.pal.name(int(i)) for i in v.model[:, 0, zs]]
                self.assertTrue(all(c == K.MC + "air" or c.endswith("carpet") for c in carpet), (kind, v.name, carpet))

    def test_side_doors_do_not_land_on_a_pier(self):
        for kind, n in (("wing_s", 15), ("wing_l", 21)):
            piers = {s for k, s, w in V.repeat_split(n, 4, 1) if k == "pier"}
            z = C.WING_SIDE_Z[kind]
            for door in (z, n - 1 - z):                  # a wing turned 180 mirrors z along the wall
                self.assertFalse({door - 1, door, door + 1} & piers, (kind, door))

    def test_runners_stop_short_of_doors_and_skip_lava(self):
        for kind, vs in self.cat.items():
            for v in vs:
                names = {self.pal.name(int(i)) for i in np.unique(v.model)}
                if K.MC + "lava" in names:
                    self.assertFalse(any(n.endswith("_carpet") for n in names), (kind, v.name))
        ran = 0
        for kind in ("wing_s", "wing_l", "guardroom", "keep_crypt", "keep_upper"):   # the kinds runner() lays
            st = R.SLOT_TYPES[kind]
            for v in self.cat[kind]:
                for x, z in np.argwhere(np.vectorize(lambda i: self.pal.name(int(i)).endswith("_carpet"))(v.model[:, 0, :])):
                    ran += 1
                    self.assertTrue(all(max(abs(int(x) - o[0]), abs(int(z) - o[1])) > 2 for o in st.openings), (kind, v.name, x, z))
        self.assertGreater(ran, 50)

    def test_a_runner_stops_two_short(self):
        """NEGATIVE: the same room's cells, given to runner, leave out the door's two rows."""
        r = R.Room("guardroom", "guardroom", 3, self.pal)
        R.runner(r, [(4, z) for z in range(r.D)], "red")
        laid = [z for z in range(r.D) if self.pal.name(r.get(4, 0, z)).endswith("_carpet")]
        self.assertEqual(laid, list(range(3, r.D)))

    def test_a_widened_room_keeps_its_pedestals(self):
        ids = {self.pal.name(int(i)) for v in self.cat["keep_upper"] for i in np.unique(v.model) if i > AIR}
        self.assertIn(K.MC + "polished_deepslate", ids)
        for kind, vs in self.cat.items():
            for v in vs:
                for c in v.slots:
                    if c.kind == "mob":
                        x, y, z = c.origin
                        self.assertEqual(self.pal.string(int(v.model[x, y - 1, z])), C.PEDESTAL)

    def test_the_mix_never_reaches_a_maze_or_a_puzzle(self):
        mixed = {K.MC + "polished_deepslate", K.MC + "cobbled_deepslate", K.MC + "chiseled_deepslate"}
        for v in P.variants(SW.Palette()):
            names = {v.pal.name(int(i)) for i in np.unique(v.model)}
            self.assertFalse(names & mixed, v.name)
        pal = SW.Palette()
        vs = mazes.variants(pal)
        self.assertEqual(len(vs), 24)
        for r in vs:
            names = {pal.name(int(i)) for i in np.unique(r["B"])}
            self.assertFalse(names & mixed, r["name"])


class TestParkour(unittest.TestCase):
    def test_the_route_is_marked_and_no_decoy_is(self):
        for v in [x for x in P.variants() if x.type == "lava_parkour"]:
            sol = v.meta["solution"]
            for x, h, z in sol["route"]:
                self.assertEqual(v.states[x, h - 1, z], P.GILD, v.name)
            for x, top, z in v.meta["decoys"]:
                self.assertNotEqual(v.states[x, top, z], P.GILD, v.name)
            self.assertEqual(P.check(v), [], v.name)

    def test_the_exit_stands_in_a_lit_portal(self):
        v = P.lava_parkour(0)
        ex = v.meta["exit"][0]
        self.assertEqual(v.states[ex, 3, 0], P.GILD)
        self.assertEqual(v.states[ex, 4, 0], P.SHROOM)
        for y in (0, 1, 2):
            self.assertEqual(P.split(v.states[ex, y, 0])[0], P.A)


class TestMix(unittest.TestCase):
    def test_one_rule_processor(self):
        """Two lists on one cell share a position-seeded random: gilded 0 of 4096 at equal p (design review run3)."""
        rules = kit.DEFAULT_WEAR + K.MIX_RULES
        proc = kit.shell_processors("minecraft:polished_blackstone_bricks", rules)["processors"]
        self.assertEqual(len(proc), 4)
        self.assertEqual(len(proc[2]["rules"]), len(rules))

    def test_no_output_is_an_input(self):
        rules = kit.DEFAULT_WEAR + K.MIX_RULES
        self.assertFalse({r[2] for r in rules} & {r[0] for r in rules})
        self.assertTrue(all(r[0] in kit.WEAR_BLOCKS and r[2] in kit.WEAR_BLOCKS for r in rules))


if __name__ == "__main__":
    unittest.main()
