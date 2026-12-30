"""Tests for proc/puzzles.py (the keep's F2 puzzle rooms) and the offline parts of proc/puzzle_bench.py. Stdlib
unittest + numpy; no server. The in-game proof is puzzle_bench.py on 26.3.

Every mutant here is a defect the module promises to refuse: each must be caught by check().
"""
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "vendor"))

from proc import puzzles as P  # noqa: E402
from proc import puzzle_bench as B  # noqa: E402
from anvil.read_box import rotate_state  # noqa: E402
import structure_writer as SW  # noqa: E402

VS = P.variants()
BY = {v.name: v for v in VS}


def mutant(v, **cells):
    """A copy of v with cells replaced ({"x_y_z": state}); the model is rebuilt so check() sees one variant."""
    s = v.states.copy()
    for k, st in cells.items():
        x, y, z = (int(t) for t in k.split("_"))
        s[x, y, z] = st
    return remodel(v, s)


def remodel(v, s, **kw):
    pal = SW.Palette()
    M = np.zeros(s.shape, np.uint16)
    for c in np.ndindex(s.shape):
        n, pr = P.split(s[c])
        M[c] = pal.state(n, **pr)
    d = dict(v.__dict__, states=s, model=M, pal=pal)
    d.update(kw)
    return P.Variant(**d)


class TestFamily(unittest.TestCase):
    def test_counts_and_weights_divided_per_type(self):
        want = {"lever_lock": (20, 12), "hidden_lever": (12, 20), "lava_parkour": (16, 15), "plate_path": (12, 20)}
        for t, (n, w) in want.items():
            vs = [v for v in VS if v.type == t]
            self.assertEqual(len(vs), n, t)
            self.assertEqual({v.weight for v in vs}, {w}, t)
            self.assertEqual(sum(v.weight for v in vs), 240, f"{t}: every type totals the same share")
        self.assertEqual(len(BY), 60)

    def test_every_variant_fills_the_contract_slot(self):
        slot = P.contract().SLOTS["keep_puzzle"]
        for v in VS:
            self.assertEqual(v.model.shape, tuple(slot.size), v.name)
            self.assertEqual(v.model.dtype, np.uint16)
            self.assertFalse((v.model == SW.OMIT).any(), v.name)
            self.assertEqual(v.slot, "keep_puzzle")

    def test_variants_differ(self):
        self.assertEqual(len({tuple(v.meta["solution"]["correct"]) for v in VS if v.type == "lever_lock"}), 20)
        self.assertEqual(len({(v.meta["solution"]["spot"], v.meta["solution"]["layout"])
                              for v in VS if v.type == "hidden_lever"}), 12)
        self.assertEqual(len({str(v.meta["solution"]["route"]) for v in VS if v.type == "lava_parkour"}), 16)
        self.assertEqual(len({str(v.meta["solution"]["safe"]) for v in VS if v.type == "plate_path"}), 12)
        self.assertEqual(len({v.model.tobytes() + str(v.pal.entries).encode() for v in VS}), 60)

    def test_builds_are_deterministic(self):
        for t, (b, n) in P.TYPES.items():
            a, c = b(n - 1), b(n - 1)
            self.assertTrue((a.states == c.states).all(), t)

    def test_frame_follows_the_contract_and_refuses_drift(self):
        self.assertEqual(P.keep_frame(), P.Frame())
        C = P.contract()
        old = C.SLOTS["keep_puzzle"]
        try:
            C.SLOTS["keep_puzzle"] = C.Slot("keep_puzzle", (21, 8, 17), old.openings)
            with self.assertRaises(ValueError):
                P.keep_frame()
        finally:
            C.SLOTS["keep_puzzle"] = old


class TestClean(unittest.TestCase):
    def test_check_is_clean_on_all_60(self):
        bad = {v.name: P.check(v) for v in VS}
        self.assertEqual({k: p for k, p in bad.items() if p}, {})

    def test_templates_are_settled_and_the_raw_form_settles_to_them(self):
        for v in VS:
            again, _ = P.settle(v.states)
            self.assertTrue((again == v.states).all(), v.name)
            back, _ = P.settle(v.raw)
            self.assertTrue((back == v.states).all(), v.name)
            if v.type != "lava_parkour":
                self.assertTrue((v.raw != v.states).any(), f"{v.name}: the raw form must be unsettled to prove anything")

    def test_turned_180_degrees_still_settled(self):
        for name in ("lever_lock_05", "hidden_lever_07", "plate_path_03"):
            v = BY[name]
            r = np.vectorize(lambda s: rotate_state(s, 2), otypes=[object])(v.states[::-1, :, ::-1])
            again, _ = P.settle(r)
            self.assertTrue((again == r).all(), name)

    def test_gate_states(self):
        for v in VS:
            if v.type in ("lever_lock", "hidden_lever"):
                lo, up = (tuple(c) for c in v.meta["gate"]["cells"])
                self.assertIn("open=false", v.states[lo])
                self.assertIn("open=false", v.states[up])
                self.assertIn("lit=false", v.states[tuple(v.meta["gate"]["indicator"])])
            if v.type == "plate_path":
                self.assertEqual(v.meta["mob_slots"], [], "T15")
                self.assertTrue(all("triggered=false" in v.states[tuple(c)] for s in ("west", "east")
                                    for c in v.meta["dispensers"][s]))


class TestCircuits(unittest.TestCase):
    def test_lever_lock_solution_neighbours_and_wrong_set(self):
        for v in [x for x in VS if x.type == "lever_lock"]:
            lv = [tuple(c) for c in v.meta["solution"]["levers"]]
            s = v.meta["solution"]
            self.assertTrue(P.evaluate(v, {lv[k]: True for k in s["correct"]})["door_open"], v.name)
            self.assertEqual(len(s["one_lever_neighbours"]), 6)
            for n in s["one_lever_neighbours"] + [s["wrong_set"]]:
                self.assertFalse(P.evaluate(v, {lv[k]: True for k in n})["door_open"], f"{v.name} {n}")

    def test_hidden_lever_real_vs_decoys(self):
        for v in [x for x in VS if x.type == "hidden_lever"]:
            s = v.meta["solution"]
            self.assertTrue(P.evaluate(v, {tuple(s["real"]): True})["door_open"])
            self.assertFalse(P.evaluate(v, {tuple(d): True for d in s["decoys"]})["door_open"])

    def test_plate_path_banks(self):
        v = BY["plate_path_04"]
        west = {tuple(c) for c in v.meta["dispensers"]["west"]}
        east = {tuple(c) for c in v.meta["dispensers"]["east"]}
        self.assertEqual(len(west), 6)
        self.assertEqual(P.evaluate(v, {tuple(v.meta["plates"]["wrong_west"][-1]): True})["triggered"], west)
        self.assertEqual(P.evaluate(v, {tuple(v.meta["plates"]["wrong_east"][0]): True})["triggered"], east)
        self.assertEqual(P.evaluate(v, {tuple(c): True for c in v.meta["solution"]["safe"]})["triggered"], set())

    def test_parkour_route_meets_the_jump_rules(self):
        for v in [x for x in VS if x.type == "lava_parkour"]:
            pts = [v.meta["solution"]["start"]] + v.meta["solution"]["route"] + [v.meta["solution"]["landing"]]
            for (x0, h0, z0), (x1, h1, z1) in zip(pts, pts[1:]):
                gap = abs(x1 - x0) + abs(z1 - z0) - 1
                self.assertTrue(x0 == x1 or z0 == z1, v.name)
                self.assertTrue(1 <= gap <= 3, f"{v.name} gap {gap}")
                self.assertLessEqual(h1 - h0, 1)
                if h1 > h0:
                    self.assertLessEqual(gap, 2, "built rises stay within 2")
                self.assertLessEqual(h1, 3, "4 clear cells above every route stand in the 7-high room")


class TestMutantsAreCaught(unittest.TestCase):
    """Each defect must be refused by check(): the negative cases."""

    def caught(self, v, needle):
        p = P.check(v)
        self.assertTrue(any(needle in x for x in p), f"{needle!r} not in {p[:4]}")

    def test_wrong_lever_wiring(self):
        v = BY["lever_lock_00"]
        x = P.LOCK_X[v.meta["solution"]["correct"][0]]
        # a correct lever loses its inverter: wired like a wrong one (its wire climbs to L through the cavity)
        m, _ = P.settle(mutant(v, **{f"{x}_1_4": P.WIRE0, f"{x}_{P.LINE_Y}_4": P.A}).states)
        self.caught(remodel(v, m), "door open")

    def test_missing_output_torch(self):
        v = BY["lever_lock_03"]
        self.caught(mutant(v, **{"_".join(map(str, P.TOUT)): P.A}), "door open")

    def test_live_place_dark_wire(self):
        # fix: L fed straight from the torch beside it (the pre-fix wiring) stays dark after a live /place
        v = BY["hidden_lever_02"]
        x = P.BANNER_X[v.meta["solution"]["spot"]]
        cells = {f"{i}_{P.LINE_Y}_3": P.WALL for i in range(5, x + 1)}
        cells.update({f"{i}_1_3": P.WIRE0 for i in range(5, x + 1)})
        cells.update({"_".join(map(str, P.TOUT)): P.WALL, "4_1_2": P.wtorch("north")})
        m, _ = P.settle(mutant(v, **cells).states)
        self.caught(remodel(v, m), "live /place leaves")

    def test_unsettled_template(self):
        v = BY["lever_lock_00"]
        self.caught(remodel(v, v.raw), "not settled")

    def test_lava_open_to_air(self):
        v = BY["lava_parkour_00"]
        self.caught(mutant(v, **{f"10_1_{P.KERB_Z}": P.A}), "T8")

    def test_lava_on_the_shell(self):
        v = BY["lava_parkour_01"]
        self.caught(mutant(v, **{"0_1_8": P.LAVA}), "rule 4")

    def test_magma_on_the_route(self):
        v = BY["lava_parkour_02"]
        x, h, z = v.meta["solution"]["route"][1]
        self.caught(mutant(v, **{f"{x}_{h - 1}_{z}": P.MAGMA}), "magma on the required route")

    def test_a_bridge_bypasses_the_parkour(self):
        v = BY["lava_parkour_03"]
        s = v.states.copy()
        for z in range(P.FIELD_Z[0], P.FIELD_Z[1] + 1):
            s[10, 1, z] = P.WALL
        self.caught(remodel(v, s), "the route is not the gate")

    def test_wire_under_a_safe_plate(self):
        v = BY["plate_path_00"]
        x, _, z = v.meta["solution"]["safe"][2]
        m, _ = P.settle(mutant(v, **{f"{x}_1_{z}": P.WIRE0}).states)
        self.caught(remodel(v, m), "fired")

    def test_mob_slot_in_the_plate_room(self):
        v = BY["plate_path_01"]
        self.caught(remodel(v, v.states, meta=dict(v.meta, mob_slots=[[3, 0, 14]])), "T15")

    def test_blocked_opening(self):
        v = BY["hidden_lever_00"]
        self.caught(mutant(v, **{"9_1_15": P.WALL}), "rule 2")

    def test_redstone_on_an_edge_cell(self):
        v = BY["hidden_lever_01"]
        self.caught(mutant(v, **{"0_1_10": P.lever("east")}), "edge cell")

    def test_forbidden_block(self):
        v = BY["lava_parkour_04"]
        self.caught(mutant(v, **{"10_0_8": "minecraft:basalt[axis=y]"}), "T11")

    def test_loot_table_outside_the_contract(self):
        v = BY["hidden_lever_02"]
        bes = dict(v.bes)
        bes[(1, 0, 0)] = {"id": "minecraft:chest", "LootTable": "minecraft:chests/simple_dungeon"}
        self.caught(remodel(v, v.states, bes=bes), "rule 5")

    def test_anchor_on_a_turning_block(self):
        v = BY["lever_lock_04"]
        self.caught(mutant(v, **{"10_0_8": P.stairs("north")}), "anchor")

    def test_door_left_out(self):
        v = BY["hidden_lever_03"]
        self.caught(mutant(v, **{"3_1_2": P.A, "3_2_2": P.A}), "door open")


class TestBenchOffline(unittest.TestCase):
    def test_every_part_gets_a_forced_update(self):
        for v in VS:
            plan = B.update_cells(v)
            self.assertFalse([p for p, q in plan if q is None], v.name)
            chosen = {q for _, q in plan}
            for p in [tuple(c) for c in v.meta["redstone"] + v.meta["fluids"]]:
                nb = {(p[0] + d[0], p[1] + d[1], p[2] + d[2]) for d in P.SIX}
                self.assertTrue(nb & chosen, f"{v.name} {p}")

    def test_pair_b_frame_maps_back(self):
        v = BY["lever_lock_00"]
        c = B.Copy(v, "pairB", (20, B.Y0, 94), rot=2)
        x0, x1, _, _, z0, z1 = c.box()
        self.assertEqual((x0, x1, z0, z1), (0, 21, 78, 95))
        self.assertEqual(c.w((0, 0, 0)), (20, B.Y0, 94))
        self.assertEqual(c.w((3, 0, -1)), (17, B.Y0, 95), "B's exit doorway is A's (17, -1) across the shared wall")
        self.assertEqual(c.st(P.lever("south")), P.lever("north"))

    def test_block_entities_round_trip(self):
        v = BY["plate_path_02"]
        for cell, nbt in v.bes.items():
            keep, dropped = B.writable(B.typed(nbt)[1])
            self.assertEqual(dropped, [])
            self.assertEqual(B.be_value([10, keep]), nbt)
        keep, dropped = B.writable({"id": [8, "minecraft:chest"], "LootTableSeed": [4, 0]})
        self.assertEqual(keep, {"id": [8, "minecraft:chest"]})
        self.assertEqual(len(dropped), 1)

    def test_templates_pack(self):
        v = BY["hidden_lever_05"]
        data = B.template(v.states, v.bes)
        self.assertTrue(data[:2] == b"\x1f\x8b")


class TestKitConnectPass(unittest.TestCase):
    """The kit's T6 pass (proc/connect.py) must leave the puzzles' settled wire and stair states alone."""

    def test_connect_agrees_with_the_settled_states(self):
        try:
            from proc import connect
        except ImportError:
            self.skipTest("proc/connect.py not present")
        for v in VS:
            Pd, inner = connect.context(v.model, v.pal, openings=P.keep_frame().openings)
            bad = connect.unjoined(Pd, v.pal, inner)
            self.assertEqual(bad, [], v.name)


if __name__ == "__main__":
    unittest.main()
