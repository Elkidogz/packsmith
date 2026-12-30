"""Tests for the Nether castle's room catalogue (examples/nether_castle/rooms.py): counts per kind and type, the
room-side rules (rooms.check), the weights, the 26.3 block states, and the kit's own checks run on EVERY variant
in a bench shell that places every kind the catalogue owns (rotated, stacked, the caps on their towers), so kit.build
refuses whatever breaks T1, T2, T3, T6, T8, T11, T13, an opening, an anchor or a loot reference. The packs are read
back with the vendored NBT reader. Offline (no server); stdlib unittest + numpy.

    bench_blueprint(pal, split)  -> (kit.Blueprint, [Placed])   also used by r12_build/rooms/rooms_run.py
    bench_spec(pal, cat, split)  -> kit.Spec
"""
import copy
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
EXAMPLE = HERE.parent / "examples" / "nether_castle"
for _p in (SCRIPTS / "vendor", SCRIPTS, EXAMPLE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _config  # noqa: E402
import contract as C  # noqa: E402
import rooms as R  # noqa: E402
import structure_writer as SW  # noqa: E402
from anvil import nbt  # noqa: E402
from proc import kit  # noqa: E402

OMIT, AIR = SW.OMIT, SW.AIR
TOWERS = (("tower7", "cap11", (2, 0), 12), ("tower9", "cap13", (3, 0), 11), ("tower11", "cap15", (2, 1), 10))
FRONTS = ("north", "east", "south", "west")


def bench_blueprint(pal, split=False):
    """A 4 x 4-tile shell holding every kind rooms.py owns: two keep stacks (crypt, hall, ante, upper; fronts north
    and south as the two halves), three towers of four floors (each floor a different front; the top floor the
    tower<n>_top kind when split) with their caps, and the wings and the guardroom in three fronts. Each slot sits in
    a solid box with its cavity AIR (the disk for a round slot) and its doorways cut 2 high."""
    S, Hm, T = C.SIDE, C.MODEL_H, C.TILE
    br = pal.state("minecraft:polished_blackstone_bricks")
    B = np.full((S, Hm, S), OMIT, np.uint16)
    B[1:S - 1, 0:2, 1:S - 1] = br
    places = []
    hall = {"north": "keep_hall_dais", "south": "keep_hall_feast"} if split else {}
    for (a, c), front in (((0, 0), "north"), ((1, 0), "south")):
        for kind, y in (("keep_crypt", 3), (hall.get(front, "keep_hall"), 9), ("keep_ante", 22), ("keep_upper", 30)):
            places.append(kit.Placed(kind, (a * T + 5, y, c * T + 7), front))
    caps = []
    for kind, cap, (a, c), off in TOWERS:
        x0, z0 = a * T + off, c * T + off
        for i, y in enumerate((3, 9, 15, 21)):
            k = f"{kind}_top" if split and i == 3 else kind
            places.append(kit.Placed(k, (x0, y, z0), FRONTS[i]))
        W = C.SLOTS[kind].size[0]
        Sc = C.SLOTS[cap].size[0]
        caps.append(kit.Placed(cap, (x0 + W // 2 - Sc // 2, 27, z0 + W // 2 - Sc // 2), "north"))
    for kind, o, front in (("drum_room", (5, 3, 70), "east"), ("drum_room", (15, 3, 70), "west"),
                           ("drum_lookout", (5, 10, 70), "north"), ("drum_lookout", (15, 10, 70), "south"),
                           ("wing_l", (3, 3, 35), "north"), ("wing_s", (17, 3, 35), "south"),
                           ("guardroom", (17, 3, 52), "east"), ("wing_s", (35, 3, 35), "east"),
                           ("wing_l", (35, 3, 46), "west"), ("guardroom", (54, 3, 35), "south"),
                           ("wing_s", (99, 3, 35), "north"), ("wing_l", (99, 3, 52), "east"),
                           ("guardroom", (112, 3, 35), "west")):
        places.append(kit.Placed(kind, o, front))
    st = R.SLOT_TYPES
    for p in places:                                       # solid boxes first, then every cavity, then the doors
        lo, hi = kit.box(p, st[p.kind].size)
        B[lo[0] - 2:hi[0] + 2, lo[1] - 1:hi[1] + 1, lo[2] - 2:hi[2] + 2] = br
    for p in places + caps:
        size = st[p.kind].size
        W, H, D = size
        X, Y, Z = np.indices(size)
        px, py, pz = kit.to_parent(p, size, X, Y, Z)
        cav = np.broadcast_to(kit.disk(size)[:, None, :], size) if st[p.kind].round else np.ones(size, bool)
        B[px[cav], py[cav], pz[cav]] = AIR
    for p in places:
        size = st[p.kind].size
        W, _, D = size
        for ox, oz in st[p.kind].openings:
            dx = -1 if ox == 0 else 1 if ox == W - 1 else 0
            dz = -1 if oz == 0 else 1 if oz == D - 1 else 0
            for k in (1, 2):
                for y in (0, 1):
                    q = kit.to_parent(p, size, ox + dx * k, y, oz + dz * k)
                    B[q] = AIR
    return kit.Blueprint("bench", B, slots=places + caps), places + caps


_CACHE = {}


def assets_data():
    if "data" not in _CACHE:
        import assets as A
        _CACHE["data"] = A.data_files()
    return _CACHE["data"]


def mob_variants(pal):
    import assets as A
    bes = R._bes()
    return {t: {r: [kit.Variant("piece", (p := A.mob_piece(t, r, pal, bes))["B"], be=p["be"])]
                for r in C.MOB_ROLES} for t in C.MOB_THEMES}


def bench_spec(pal, cat, split=False, blueprint=None):
    bp = blueprint or bench_blueprint(pal, split)[0]
    return kit.from_contract(C, pal=pal, blueprints=[bp], variants=cat, mobs=mob_variants(pal),
                             extra_slots=R.EXTRA_SLOTS + (R.SPLIT_SLOTS if split else ()), empty=dict(R.EMPTY),
                             extra=dict(assets_data()), pack="castle")


def built(split):
    """(pal, cat, report, out dir): kit.build over the bench, once per mode for the whole run."""
    if split not in _CACHE:
        pal = SW.Palette()
        cat = R.catalogue(pal, split=split)
        out = Path(tempfile.mkdtemp(prefix=f"packsmith_rooms_{int(split)}_"))
        rep = kit.build(bench_spec(pal, cat, split), out, quiet=True)
        _CACHE[split] = (pal, cat, rep, out)
    return _CACHE[split]


def tpl(data):
    """Template bytes -> (size, {pos: (name, props, nbt)}, entities)."""
    _, root = nbt.load(data)
    t = root[1]
    pal = []
    for p in t["palette"][1][1]:
        name = (p.get("id") or p.get("Name"))[1]
        props = {k: v[1] for k, v in (p.get("properties") or (10, {}))[1].items()}
        pal.append((name, props))
    blocks = {}
    for b in t["blocks"][1][1]:
        n, pr = pal[b["state"][1]]
        blocks[tuple(b["pos"][1][1])] = (n, pr, {k: v[1] for k, v in b.get("nbt", (10, {}))[1].items()})
    return tuple(t["size"][1][1]), blocks, t["entities"][1][1]


def tearDownModule():
    for k in (False, True):
        if k in _CACHE:
            shutil.rmtree(_CACHE[k][3], ignore_errors=True)


@unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
class Catalogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pal = SW.Palette()
        cls.cat = R.catalogue(cls.pal, split=True)

    def test_every_kind_and_type_has_its_variants(self):
        want = {"tower": ("barracks", "armory", "storeroom", "brewing", "library", "cells", "shrine", "lookout")}
        for kind in R.kinds(split=True):
            vs = self.cat[kind]
            types = {}
            for v in vs:
                types.setdefault(v.rtype, []).append(v)
            fam = R._family(kind)
            self.assertEqual(set(types), set(R.TYPE_SHARE[fam]), kind)
            least = {"tower": 3, "tower_top": 3, "keep_hall": 4, "keep_hall_dais": 4, "keep_hall_feast": 4,
                     "cap": 2}.get(fam, 3)
            for t, v in types.items():
                self.assertGreaterEqual(len(v), least, f"{kind}/{t}")
        self.assertEqual(set(R.TYPE_SHARE["tower"]), set(want["tower"]))
        self.assertEqual({v.rtype for v in self.cat["keep_hall"]}, {"dais", "feast"})
        self.assertEqual({v.rtype for v in self.cat["keep_upper"]}, {"treasury", "chapel"})
        self.assertEqual({v.rtype for v in self.cat["keep_crypt"]}, {"crypt", "ossuary"})
        self.assertEqual({v.rtype for v in self.cat["wing_l"]}, {"kitchen", "forge", "stable", "chapel"})
        self.assertEqual(set(R.CAP_TYPES), {"cone", "spire", "platform", "helm", "tiered"})

    def test_a_cap_blocking_the_stair_head_is_refused(self):
        """NEGATIVE: every cap keeps the head of the last flight and a lane to the axis; a block in either fails."""
        v = self.cat["cap11"][0]
        self.assertEqual(R.check("cap11", v, self.pal), [])
        for x, z in ((7, 1), (5, 1), (7, 6)):                  # on the landing, at its end, on the lane to the axis
            bad = copy.copy(v)
            bad.model = v.model.copy()
            bad.model[x, 1, z] = self.pal.state(R.PBB)
            self.assertTrue(any(e.startswith("cap exit") for e in R.check("cap11", bad, self.pal)), (x, z))

    def test_a_cap_without_its_lid_is_refused(self):
        """NEGATIVE: the part of the stair's head in the cap's volume is the cap's to lid."""
        v = self.cat["cap15"][0]
        bad = copy.copy(v)
        bad.model = v.model.copy()
        bad.model[9, 2, 1] = AIR
        self.assertTrue(any(e.startswith("cap lid") for e in R.check("cap15", bad, self.pal)))

    def test_a_cap_with_an_open_column_beside_the_head_is_refused(self):
        """NEGATIVE: a fall ran off the shell's lid and down these columns into the stair."""
        for kind in ("cap11", "cap13", "cap15"):
            for v in self.cat[kind]:
                self.assertFalse([e for e in R.check(kind, v, self.pal) if e.startswith("cap cheek")], v.name)
            v = self.cat[kind][0]
            dk = kit.disk(C.SLOTS[kind].size)
            x, z = next((x, z) for x, z in R.cap_cheeks(C.SLOTS[kind].size[0]) if dk[x, z])
            bad = copy.copy(v)
            bad.model = v.model.copy()
            bad.model[x, 1, z] = AIR
            self.assertTrue(any(e.startswith("cap cheek") for e in R.check(kind, bad, self.pal)), kind)

    def test_every_cap_keeps_a_walk_from_the_door_to_the_axis(self):
        """from the opening a player walks to the tower's axis, 2 high, on every cap variant of every size."""
        for kind in ("cap11", "cap13", "cap15"):
            ((ox, oz),) = C.SLOTS[kind].openings
            c = C.SLOTS[kind].size[0] // 2
            self.assertEqual((ox, oz), (c, 0), kind)
            for v in self.cat[kind]:
                self.assertTrue(all(v.model[c, y, z] in (AIR, OMIT) for z in range(c + 1) for y in (0, 1)),
                                f"{kind}/{v.name}")

    def test_drum_rooms(self):
        """the drum's kinds are furnished like the tower floors: lit, a door column free, the seam open, every
        lookout with its chart table and its watch; nothing on a window's row but low seats and the watch."""
        for v in self.cat["drum_room"]:
            self.assertTrue(int((v.model > AIR).sum()) >= 12, v.name)
        for v in self.cat["drum_lookout"]:
            names = {self.pal.name(int(i)) for i in np.unique(v.model) if int(i) > AIR}
            self.assertIn("minecraft:cartography_table", names, v.name)
            self.assertEqual(v.rtype, "lookout")
            self.assertTrue(v.entities, v.name)                  # the watch with its spyglass
            for x, z in ((3, 0), (4, 0), (4, 1), (4, 2), (4, 3), (4, 4)):
                self.assertTrue(all(v.model[x, y, z] in (AIR, OMIT) or "carpet" in self.pal.name(int(v.model[x, y, z]))
                                    for y in (0, 1)), (v.name, x, z))

    def test_room_checks_pass_for_every_variant(self):
        bad = {}
        for kind, vs in self.cat.items():
            for v in vs:
                e = R.check(kind, v, self.pal)
                if e:
                    bad[f"{kind}/{v.name}"] = e[:3]
        self.assertEqual(bad, {})

    def test_variants_are_distinct(self):
        for kind, vs in self.cat.items():
            self.assertEqual(len({R.digest(v) for v in vs}), len(vs), kind)

    def test_weights_divided_per_type(self):
        """a type's variants share its TYPE_SHARE; every weight 1..150; add-on pools 50-70% empty."""
        for kind in R.kinds(split=True):
            fam = R._family(kind)
            tot = {}
            for v in self.cat[kind]:
                self.assertTrue(1 <= v.weight <= kit.MAX_WEIGHT, (kind, v.name, v.weight))
                tot[v.rtype] = tot.get(v.rtype, 0) + v.weight
            self.assertEqual(tot, R.TYPE_SHARE[fam], kind)
        sh = R.shares(self.cat)
        for kind in R.EMPTY:
            self.assertTrue(50 <= sh[kind]["empty"] <= 70, (kind, sh[kind]["empty"]))
        self.assertGreater(sh["tower7_top"]["lookout"], 4 * sh["tower7"]["lookout"])

    def test_states_exist_in_26_3(self):
        if R.blocks_report() is None:
            self.skipTest("no 26.3 blocks.json on this machine")
        ids = set()
        for vs in self.cat.values():
            for v in vs:
                ids |= set(np.unique(v.model).tolist())
        self.assertEqual(R.state_errors(self.pal, ids), [])

    def test_elite_only_in_keep_upper_and_top_floors(self):
        seen = set()
        for kind, vs in self.cat.items():
            for v in vs:
                for c in v.slots:
                    if c.kind == "mob" and c.pool == C.mob_alias("elite"):
                        seen.add(kind)
        self.assertTrue(seen)
        self.assertLessEqual(seen, R.ELITE_KINDS)
        self.assertIn("keep_upper", seen)
        for v in self.cat["tower9_top"]:
            self.assertIn(C.mob_alias("elite"), [c.pool for c in v.slots if c.kind == "mob"], v.name)

    def test_mob_slots_and_containers(self):
        tiers = set()
        for kind, vs in self.cat.items():
            for v in vs:
                self.assertLessEqual(sum(c.kind == "mob" for c in v.slots), 2, (kind, v.name))
                for (x, y, z), b in v.be.items():
                    if "LootTable" in b:
                        tiers.add(b["LootTable"])
        self.assertEqual(tiers, set(C.LOOT.values()))
        vault = [b for v in self.cat["keep_upper"] for b in v.be.values() if b.get("id") == "minecraft:vault"]
        self.assertGreaterEqual(len(vault), 4 * 3)

    def test_caps_inside_the_disk_and_ribs_over_solid(self):
        for kind in ("cap11", "cap13", "cap15"):
            S_ = C.SLOTS[kind].size[0]
            dk = kit.disk(C.SLOTS[kind].size)
            for v in self.cat[kind]:
                B = v.model
                self.assertFalse((B[~np.broadcast_to(dk[:, None, :], B.shape)] != OMIT).any(), v.name)
                wart = self.pal.state("minecraft:nether_wart_block")
                for x, y, z in np.argwhere(B == wart):
                    self.assertGreater(int(B[x, y - 1, z]), AIR, (kind, v.name, (x, y, z)))
                self.assertGreaterEqual(v.info["top"], 5, v.name)        # the platform's set-back cone is the lowest
                self.assertLess(v.info["top"], B.shape[1], v.name)
                self.assertEqual(int(B[S_ // 2, 0, S_ // 2]), AIR, f"{v.name}: the anchor is the deck's air")

    def test_strider_stable_and_lava_rooms(self):
        for kind in ("wing_s", "wing_l"):
            st = [v for v in self.cat[kind] if v.rtype == "stable"]
            self.assertTrue(any(v.entities for v in st))
            for v in st:
                for _, _, n in v.entities or []:
                    self.assertEqual(set(n), {"id", "PersistenceRequired", "Rotation"})
            for v in self.cat[kind]:
                if v.rtype in ("forge", "stable"):
                    self.assertIn("minecraft:lava", {self.pal.name(int(i)) for i in np.unique(v.model)})


@unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
class Negative(unittest.TestCase):
    """Each must be refused: by rooms.check, by the Room canvas, or by kit.build."""

    @classmethod
    def setUpClass(cls):
        cls.pal = SW.Palette()
        cls.cat = R.catalogue(cls.pal)

    def one(self, kind, rtype):
        return next(v for v in self.cat[kind] if v.rtype == rtype)

    def test_chest_without_loot_refused(self):
        v = copy.deepcopy(self.one("tower9", "armory"))
        k = next(c for c, b in v.be.items() if b.get("id") == "minecraft:chest")
        del v.be[k]["LootTable"]
        self.assertTrue(any("LootTable" in e for e in R.check("tower9", v, self.pal)))

    def test_wrong_tier_refused(self):
        v = copy.deepcopy(self.one("tower9", "storeroom"))
        k = next(c for c, b in v.be.items() if "LootTable" in b)
        v.be[k]["LootTable"] = C.LOOT["treasury"]
        self.assertTrue(any("uses" in e for e in R.check("tower9", v, self.pal)))

    def test_elite_in_a_plain_tower_refused(self):
        r = R.Room("tower9", "barracks", 1, self.pal)
        with self.assertRaises(R.RoomError):
            r.mob("elite", 1, 4)
        v = copy.deepcopy(self.one("tower9", "barracks"))
        v.slots.append(kit.mob(C.mob_alias("elite"), 4, 4))
        self.assertTrue(any("elite" in e for e in R.check("tower9", v, self.pal)))

    def test_blocked_doorway_refused(self):
        v = copy.deepcopy(self.one("keep_ante", "ante"))
        br = self.pal.state("minecraft:polished_blackstone_bricks")
        v.model[8:11, 0:3, 15] = br                    # wall the turret door (9, 16) in, 3 high
        v.model[8, 0:3, 16] = v.model[10, 0:3, 16] = br
        errs = R.check("keep_ante", v, self.pal)
        self.assertIn("opening (9, 16) is not reached from the others (walk check)", errs)

    def test_canvas_refuses_lane_and_outside_writes(self):
        r = R.Room("tower7", "barracks", 1, self.pal)
        with self.assertRaises(R.RoomError):
            r.put(3, 0, 1, "minecraft:polished_blackstone_bricks")       # the door's inner cell
        with self.assertRaises(R.RoomError):
            r.put(0, 0, 0, "minecraft:polished_blackstone_bricks")       # outside the 7-disk

    def test_bad_state_refused(self):
        if R.blocks_report() is None:
            self.skipTest("no 26.3 blocks.json on this machine")
        i = self.pal.state("minecraft:chain", axis="y", waterlogged="false")                 # 26.3 is iron_chain
        j = self.pal.state("minecraft:lantern", hanging="true")                              # waterlogged missing
        errs = R.state_errors(self.pal, [i, j])
        self.assertEqual(len(errs), 2, errs)

    def test_flammable_by_lava_and_empty_container_refused(self):
        v = copy.deepcopy(self.one("wing_s", "forge"))
        x, z = next((x, z) for x in range(9) for z in range(2, 8) if v.model[x, 0, z] == AIR and (x, z) != (4, 0))
        v.model[x, 0, z] = self.pal.state("minecraft:red_carpet")
        self.assertTrue(any("flammable" in e for e in R.check("wing_s", v, self.pal)))
        v = copy.deepcopy(self.one("tower9", "brewing"))
        k = next(c for c, b in v.be.items() if b.get("id") == "minecraft:brewing_stand")
        v.be[k]["Items"] = []
        self.assertTrue(any("empty container" in e for e in R.check("tower9", v, self.pal)))

    def test_cap_outside_disk_refused(self):
        v = copy.deepcopy(self.cat["cap11"][0])
        v.model[0, 3, 0] = self.pal.state("minecraft:red_nether_bricks")
        self.assertTrue(any("disk" in e for e in R.check("cap11", v, self.pal)))

    def test_kit_refuses_lava_at_a_door_and_an_addon_on_a_lane(self):
        """The kit's own T8 and T13 on a room of this catalogue, in the bench shell."""
        pal = SW.Palette()
        cat = R.catalogue(pal)
        v = copy.deepcopy(next(v for v in cat["guardroom"]))
        v.model[3:6, 0, 1] = pal.state("minecraft:polished_blackstone_bricks")
        v.model[4, 0, 2] = pal.state("minecraft:lava", level="0")
        v.model[3:6, 0, 3] = pal.state("minecraft:polished_blackstone_bricks")
        v.model[3, 0, 2] = v.model[5, 0, 2] = pal.state("minecraft:polished_blackstone_bricks")
        w = copy.deepcopy(next(v for v in cat["wing_s"]))
        w.model[4, 0, 1] = pal.state("minecraft:oak_slab", type="top", waterlogged="false")
        w.slots.append(kit.Placed("decor", (4, 1, 1), "north"))
        cat["guardroom"] = [v] + cat["guardroom"][1:]
        cat["wing_s"] = [w] + cat["wing_s"][1:]
        with self.assertRaises(kit.KitError) as e:
            kit.build(bench_spec(pal, cat), Path(tempfile.mkdtemp(prefix="packsmith_rooms_neg_")), quiet=True)
        msg = str(e.exception)
        self.assertIn("T8", msg)
        self.assertIn("within 2 cells of the opening", msg)
        self.assertIn("T13", msg)


@unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
class KitBench(unittest.TestCase):
    """kit.build over the bench: every variant of every kind checked by the kit in its slot (T2 for every placement and
    variant, T3, T6, T8, T11, T13, openings, anchors, loot references) and written."""

    def test_contract_kinds_build(self):
        pal, cat, rep, out = built(False)
        self.assertLessEqual(rep["size"], kit.MAX_SIZE)
        for kind in R.MINE:
            self.assertIn(kind, rep["slot_kinds"], kind)
            self.assertEqual(rep["templates"][f"rooms/{kind}"], len(cat[kind]), kind)
        for a in R.ADDON_SLOTS:
            self.assertIn(a.kind, rep["slot_kinds"])
        self.assertFalse([n for n in rep["notes"] if "never placed" in n], rep["notes"])

    def test_split_kinds_build(self):
        pal, cat, rep, out = built(True)
        for t in R.SPLIT_SLOTS:
            self.assertIn(t.kind, rep["slot_kinds"])

    def test_read_back_templates(self):
        """From the zip: every room template is its slot's size with one connector facing down_north, its child
        jigsaws face up and name the right pools, chests keep their LootTable, entities are written, no OMIT in the
        cavity, the T6 pass joined the fences and bars."""
        pal, cat, rep, out = built(False)
        z = zipfile.ZipFile(rep["zip"])
        seen_ent, joined = 0, 0
        for kind in R.MINE:
            st = R.SLOT_TYPES[kind]
            for v in cat[kind]:
                size, blocks, ents = tpl(z.read(f"data/{C.NS}/structure/castle/rooms/{kind}/{v.name}.nbt"))
                self.assertEqual(size, tuple(st.size))
                jig = [(p, b) for p, b in blocks.items() if b[0] == "minecraft:jigsaw"]
                down = [p for p, b in jig if b[1]["orientation"] == "down_north"]
                self.assertEqual(down, [tuple(st.anchor)], (kind, v.name))
                ups = [b for p, b in jig if b[1]["orientation"].startswith("up_")]
                self.assertEqual(len(ups), len(v.slots), (kind, v.name))
                for b in ups:
                    self.assertTrue(b[2]["pool"].startswith(f"{C.NS}:"), b[2])
                for p, b in blocks.items():
                    if b[0] in ("minecraft:chest", "minecraft:barrel"):
                        self.assertIn(b[2].get("LootTable"), C.LOOT.values(), (kind, v.name, p))
                    if b[0].endswith("_fence") or b[0] == "minecraft:iron_bars":
                        joined += any(b[1].get(d) == "true" for d in ("north", "south", "east", "west"))
                seen_ent += len(ents)
                self.assertEqual(len(ents), len(v.entities or []), (kind, v.name))
        self.assertGreater(seen_ent, 50)
        self.assertGreater(joined, 50)


if __name__ == "__main__":
    unittest.main()
