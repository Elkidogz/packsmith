"""Tests for the procedural kit: proc/kit.py, proc/connect.py and the T16 factoring of
jigsaw_capture.py. Stdlib unittest + numpy; offline (no server).

The fixture is a small synthetic castle (2 x 2 tiles of 16, 24 high) built on purpose: a lava strip on the model's
edge (the rim), a square hall with a door, a round tower with a door, a hall variant with a fence row, a mob slot and a
loot add-on, a lava hall variant, and two mob themes. The pack is read back with the vendored NBT reader, so every
claim is about what the files hold. Each check that refuses a build has a case here; r12_build/kit/kit_mutate.py breaks
each one in a copy of the tree and shows these tests fail.
"""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
for _p in (SCRIPTS / "vendor", SCRIPTS):
    sys.path.insert(0, str(_p))

import jigsaw_capture as JC  # noqa: E402
import jigsaw_new  # noqa: E402
import structure_writer as SW  # noqa: E402
from _versions import target  # noqa: E402
from anvil import nbt  # noqa: E402
from proc import connect as CN  # noqa: E402
from proc import kit  # noqa: E402

OMIT, AIR = SW.OMIT, SW.AIR
T, G, H = 16, 2, 24
S = T * G
TGT = target("26.3")
FENCE0 = dict(east="false", north="false", south="false", west="false", waterlogged="false")


def tpl(path):
    """A template file -> (size, {pos: (name, props, nbt)})."""
    _, root = nbt.load(Path(path).read_bytes())
    t = root[1]
    pal = []
    for p in t["palette"][1][1]:
        name = (p.get("id") or p.get("Name"))[1]
        props = {k: v[1] for k, v in (p.get("properties") or p.get("Properties") or (10, {}))[1].items()}
        pal.append((name, props))
    blocks = {}
    for b in t["blocks"][1][1]:
        n, pr = pal[b["state"][1]]
        blocks[tuple(b["pos"][1][1])] = (n, pr, {k: v[1] for k, v in b.get("nbt", (10, {}))[1].items()})
    return tuple(t["size"][1][1]), blocks


class Fix:
    """The synthetic castle and its pieces."""

    def __init__(self):
        self.pal = pal = SW.Palette()
        self.BR = pal.state("minecraft:polished_blackstone_bricks")
        self.PB = pal.state("minecraft:polished_blackstone")              # contract PEDESTAL
        self.PT = pal.state("minecraft:chiseled_polished_blackstone")     # contract PEDESTAL_TOP
        self.LAVA = pal.state("minecraft:lava", level="0")
        self.FENCE = pal.state("minecraft:nether_brick_fence", **FENCE0)
        B = np.full((S, H, S), OMIT, np.uint16)
        B[1:S - 1, 0:2, 1:S - 1] = self.BR             # foundation: every seam can join at y 0
        B[1:4, 1, 1:S - 1] = self.LAVA                  # a lake on the west edge: its outer faces are the rim
        B[17:26, 2:7, 17:24] = self.BR                  # the hall's walls and roof; cavity x 18..24 y 2..5 z 18..22
        B[18:25, 2:6, 18:23] = AIR
        B[21, 2:4, 17] = AIR                            # its door (opening (3, 0), front north)
        B[3:10, 2:7, 3:10] = self.BR                    # the tower; its 5-disk cavity at x 4..8 z 4..8
        dk = kit.disk((5, 4, 5))
        for x in range(5):
            for z in range(5):
                if dk[x, z]:
                    B[4 + x, 2:6, 4 + z] = AIR
        B[9, 2:4, 6] = AIR                              # its door (opening (2, 0), front east)
        self.B = B
        self.hall = kit.SlotType("hall", (7, 4, 5), ((3, 0),))
        self.tower = kit.SlotType("tower", (5, 4, 5), ((2, 0),), round=True)
        self.loot = kit.SlotType("loot", (1, 2, 1))
        self.slots = [kit.Placed("hall", (18, 2, 18), "north"), kit.Placed("tower", (4, 2, 4), "east")]

    def plain(self):
        R = np.full((7, 4, 5), AIR, np.uint16)
        R[1:6, 0, 4] = self.FENCE                       # a fence row, written unjoined: connect must join it
        R[5, 0, 2] = self.PB                            # the mob's pedestal
        R[1, 0, 1] = self.PB                            # the loot add-on's pedestal
        return kit.Variant("plain", R, weight=2, slots=[kit.mob("t:mobs/guard", 5, 2), kit.Placed("loot", (1, 1, 1))])

    def lava_hall(self):
        R = np.full((7, 4, 5), AIR, np.uint16)
        R[5, 0, 3] = self.LAVA                          # held by its own bricks and the shell floor
        R[4, 0, 3] = R[6, 0, 3] = R[5, 0, 2] = R[5, 0, 4] = self.BR
        return kit.Variant("lava", R)

    def tower_rooms(self):
        dk = kit.disk((5, 4, 5))
        R = np.full((5, 4, 5), OMIT, np.uint16)
        R[np.broadcast_to(dk[:, None, :], R.shape)] = AIR
        R2 = R.copy()
        R2[1:4, 0, 3] = self.pal.state("minecraft:polished_blackstone_brick_wall", east="none", north="none",
                                       south="none", west="none", up="true", waterlogged="false")
        return [kit.Variant("t1", R), kit.Variant("t2", R2)]

    def chest(self):
        R = np.full((1, 2, 1), OMIT, np.uint16)
        R[0, 0, 0] = self.PT
        R[0, 1, 0] = self.pal.state("minecraft:chest", facing="north", type="single", waterlogged="false")
        return kit.Variant("chest", R, be={(0, 1, 0): {"id": "minecraft:chest", "LootTable": "t:chests/common"}})

    def mob(self, name, entity):
        R = np.full((1, 2, 1), OMIT, np.uint16)
        R[0, 0, 0] = self.PT
        R[0, 1, 0] = self.pal.state("minecraft:spawner")
        return kit.Variant(name, R, be={(0, 1, 0): {"id": "minecraft:mob_spawner",
                                                    "SpawnData": {"entity": {"id": entity}}}})

    def spec(self, **over):
        kw = dict(ns="t", pal=self.pal, blueprints=[kit.Blueprint("bp1", self.B, slots=list(self.slots))],
                  variants={"hall": [self.plain(), self.lava_hall()], "tower": self.tower_rooms(),
                            "loot": [self.chest()]},
                  slot_types={"hall": self.hall, "tower": self.tower, "loot": self.loot},
                  slot_name=lambda k: f"t:slot/{k}", room_name=lambda k: f"t:room/{k}",
                  data_version=TGT.data_version, pack_format=TGT.pack_format, keys=TGT.palette_keys, start_y=24,
                  spread={"spacing": 40, "separation": 16, "salt": 7}, mob_alias=lambda r: f"t:mobs/{r}",
                  mob_roles=("guard",), mobs={"a": {"guard": [self.mob("blaze", "minecraft:blaze")]},
                                              "b": {"guard": [self.mob("wither", "minecraft:wither_skeleton")]}},
                  empty={"loot": 2}, tile=T, grid=G, model_h=H, margin=1, vanilla_loot=set(),
                  extra={"data/t/loot_table/chests/common.json": {"type": "minecraft:chest", "pools": [
                      {"rolls": 1, "entries": [{"type": "minecraft:item", "name": "minecraft:gold_ingot"}]}]}})
        kw.update(over)
        return kit.Spec(**kw)


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dpk_r5_"))
        self.f = Fix()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self, spec=None, out="out"):
        return kit.build(spec or self.f.spec(), self.tmp / out, quiet=True)

    def refused(self, spec, *needles):
        with self.assertRaises(kit.KitError) as cm:
            kit.build(spec, self.tmp / "bad", quiet=True)
        msg = str(cm.exception)
        for n in needles:
            self.assertIn(n, msg)
        self.assertFalse((self.tmp / "bad" / "pack").exists(), "a refused build writes nothing")
        return msg


class TestFrames(unittest.TestCase):
    def test_every_front_is_a_rotation_and_the_anchor_sits_over_its_jigsaw(self):
        st = kit.SlotType("x", (5, 3, 3))
        X, Y, Z = np.indices(st.size)
        for f, north in (("north", (0, -1)), ("east", (1, 0)), ("south", (0, 1)), ("west", (-1, 0))):
            p = kit.Placed("x", (10, 4, 20), f)
            lo, hi = kit.box(p, st.size)
            px, py, pz = kit.to_parent(p, st.size, X, Y, Z)
            cells = set(zip(px.ravel().tolist(), py.ravel().tolist(), pz.ravel().tolist()))
            self.assertEqual(len(cells), 45)
            self.assertEqual(cells, {(x, y, z) for x in range(lo[0], hi[0]) for y in range(lo[1], hi[1])
                                     for z in range(lo[2], hi[2])}, f)
            a = kit.to_parent(p, st.size, 2, 0, 1)
            b = kit.to_parent(p, st.size, 2, 0, 0)                     # one step to local north
            self.assertEqual((b[0] - a[0], b[2] - a[2]), north, f)
            e = kit.to_parent(p, st.size, 3, 0, 1)                     # one step to local east: north turned cw
            self.assertEqual((e[0] - a[0], e[2] - a[2]), {"north": (1, 0), "east": (0, 1), "south": (-1, 0),
                                                          "west": (0, -1)}[f], f"{f}: a mirror, not a rotation")
            fc = kit.floor_cell(p, st)
            self.assertEqual((fc[0], fc[1] + 1, fc[2]), tuple(int(v) for v in kit.to_parent(p, st.size, *st.anchor)))


class TestBuild(Temp):
    def test_pack_reads_back(self):
        rep = self.build()
        pk = self.tmp / "out" / "pack" / "data" / "t"
        s = json.loads((pk / "worldgen/structure/castle.json").read_text())
        self.assertEqual(s["size"], 4)                                 # T1: tile (1, 1) depth 2 + hall + add-on/mob
        self.assertEqual(rep["size"], 4)
        self.assertEqual((s["step"], s["terrain_adaptation"], s["start_pool"]), ("strongholds", "beard_box", "t:castle/start"))
        self.assertEqual(s["spawn_overrides"], {"monster": {"bounding_box": "piece", "spawns": []}})       # T15
        self.assertEqual(s["max_distance_from_center"], {"horizontal": 116, "vertical": 256})
        self.assertNotIn("project_start_to_heightmap", s)
        self.assertEqual(s["start_height"], {"type": "minecraft:constant", "value": {"absolute": 24}})
        (alias,) = s["pool_aliases"]
        self.assertEqual(alias["type"], "minecraft:random_group")
        self.assertEqual([g["data"] for g in alias["groups"]], [
            [{"type": "minecraft:direct", "alias": "t:mobs/guard", "target": "t:mobs/guard/a"}],
            [{"type": "minecraft:direct", "alias": "t:mobs/guard", "target": "t:mobs/guard/b"}]])
        self.assertEqual([g["weight"] for g in alias["groups"]], [1, 1])
        rep2 = self.build(self.f.spec(mob_theme_weight={"a": 3, "b": 1}), "out_w")     # item 8
        s2 = json.loads((self.tmp / "out_w/pack/data/t/worldgen/structure/castle.json").read_text())
        self.assertEqual([g["weight"] for g in s2["pool_aliases"][0]["groups"]], [3, 1])
        sset = json.loads((pk / "worldgen/structure_set/castle.json").read_text())
        self.assertEqual(sset["placement"]["exclusion_zone"],
                         {"other_set": "minecraft:nether_complexes", "chunk_count": kit.exclusion_chunks(31)})
        start = json.loads((pk / "worldgen/template_pool/castle/start.json").read_text())
        self.assertEqual([e["element"]["location"] for e in start["elements"]], ["t:castle/bp1/tile_0_0"])
        self.assertEqual(start["elements"][0]["element"]["processors"], "t:castle_shell")
        hall = json.loads((pk / "worldgen/template_pool/rooms/hall.json").read_text())
        self.assertEqual([(e["weight"], e["element"]["location"], e["element"]["processors"]) for e in hall["elements"]],
                         [(2, "t:castle/rooms/hall/plain", "minecraft:empty"), (1, "t:castle/rooms/hall/lava",
                                                                                 "minecraft:empty")])
        loot = json.loads((pk / "worldgen/template_pool/rooms/loot.json").read_text())
        self.assertEqual(loot["elements"][-1], {"weight": 2, "element": {"element_type": "minecraft:empty_pool_element"}})
        self.assertEqual(json.loads((pk / "worldgen/template_pool/mobs/guard.json").read_text())["elements"],
                         [{"weight": 1, "element": {"element_type": "minecraft:empty_pool_element"}}])
        self.assertEqual(json.loads((pk / "worldgen/template_pool/mobs/guard/a.json").read_text())["elements"][0]
                         ["element"]["location"], "t:castle/mobs/a/guard/blaze")
        # the shell: the hall's slot jigsaw under its anchor, the tower's facing east
        size, b11 = tpl(pk / "structure/castle/bp1/tile_1_1.nbt")
        self.assertEqual(size, (16, 24, 16))
        n, pr, j = b11[(21 - 16, 1, 20 - 16)]
        self.assertEqual((n, pr["orientation"]), ("minecraft:jigsaw", "up_north"))
        self.assertEqual({k: j[k] for k in ("name", "target", "pool", "joint", "final_state")},
                         {"name": "t:slot/hall", "target": "t:room/hall", "pool": "t:rooms/hall", "joint": "aligned",
                          "final_state": "minecraft:polished_blackstone_bricks"})
        _, b00 = tpl(pk / "structure/castle/bp1/tile_0_0.nbt")
        self.assertEqual((b00[(6, 1, 6)][1]["orientation"], b00[(6, 1, 6)][2]["pool"]), ("up_east", "t:rooms/tower"))
        self.assertEqual(b00[(0, 1, 5)][0], "minecraft:barrier", "T14: the lake's outer face is the rim marker")
        self.assertEqual(b00[(1, 1, 5)][0], "minecraft:lava")
        # the rooms: connector at the anchor, child jigsaws on their pedestals, the fence row joined (T6)
        size, plain = tpl(pk / "structure/castle/rooms/hall/plain.nbt")
        self.assertEqual(size, (7, 4, 5))
        n, pr, j = plain[(3, 0, 2)]
        self.assertEqual((n, pr["orientation"], j["name"], j["final_state"]),
                         ("minecraft:jigsaw", "down_north", "t:room/hall", "minecraft:air"))
        n, pr, j = plain[(5, 0, 2)]
        self.assertEqual((pr["orientation"], j["name"], j["target"], j["pool"], j["final_state"]),
                         ("up_north", "t:slot/mob", "t:room/mob", "t:mobs/guard", "minecraft:polished_blackstone"))
        self.assertEqual((plain[(1, 0, 1)][2]["pool"], plain[(1, 0, 1)][2]["target"]), ("t:rooms/loot", "t:room/loot"))
        fences = {x: plain[(x, 0, 4)][1] for x in range(1, 6)}
        self.assertEqual((fences[1]["east"], fences[1]["west"]), ("true", "false"))
        self.assertEqual((fences[3]["east"], fences[3]["west"], fences[3]["north"]), ("true", "true", "false"))
        self.assertEqual((fences[5]["east"], fences[5]["west"]), ("false", "true"))
        _, t2 = tpl(pk / "structure/castle/rooms/tower/t2.nbt")
        self.assertEqual({k: t2[(2, 0, 3)][1][k] for k in ("east", "west", "up")}, {"east": "low", "west": "low",
                                                                                      "up": "false"})
        self.assertEqual(t2[(1, 0, 3)][1]["up"], "true")
        self.assertNotIn((0, 0, 0), tpl(pk / "structure/castle/rooms/tower/t1.nbt")[1])   # outside the disk: OMIT
        _, chest = tpl(pk / "structure/castle/rooms/loot/chest.nbt")
        self.assertEqual(chest[(0, 1, 0)][2]["LootTable"], "t:chests/common")
        self.assertEqual(chest[(0, 0, 0)][1]["orientation"], "down_north")
        _, blaze = tpl(pk / "structure/castle/mobs/a/guard/blaze.nbt")
        self.assertEqual((blaze[(0, 0, 0)][2]["name"], blaze[(0, 0, 0)][2]["final_state"]),
                         ("t:room/mob", "minecraft:chiseled_polished_blackstone"))
        # every jigsaw in the pack: 4 slot/connector families + the seams, nothing else
        js = 0
        for f in (self.tmp / "out" / "pack").rglob("*.nbt"):
            js += sum(1 for b in tpl(f)[1].values() if b[0] == "minecraft:jigsaw")
        seams = 2 * rep["blueprints"]["bp1"]["joins"]
        self.assertEqual(js, seams + 2 + 2 + 2 + 2 + 1 + 2, "slots 2, hall connectors 2, tower connectors 2, plain's "
                                                            "2 children, chest 1, mobs 2")
        self.assertTrue((self.tmp / "out" / "pack" / "data/t/loot_table/chests/common.json").is_file())
        bp = rep["blueprints"]["bp1"]
        self.assertEqual((bp["tiles"], bp["depth"], bp["root"]), (4, 2, [0, 0]))
        self.assertGreater(bp["rim"], 0)
        self.assertGreater(bp["skin"], 0)
        self.assertEqual(bp["slots"][0]["jigsaw"], [21, 1, 20])
        self.assertEqual(rep["templates"], {"tiles/bp1": 4, "rooms/hall": 2, "rooms/tower": 2, "rooms/loot": 1,
                                            "mobs/a/guard": 1, "mobs/b/guard": 1})

    def test_two_blueprints_one_start_pool(self):
        """One blueprint is drawn per copy: the start pool holds each root tile, weighted; names never collide."""
        B2 = self.f.B.copy()
        B2[12:15, 2:5, 20:23] = self.f.BR                             # a second plan: one more mass
        spec = self.f.spec(blueprints=[kit.Blueprint("bp1", self.f.B, slots=list(self.f.slots), weight=3),
                                       kit.Blueprint("bp2", B2, slots=[kit.Placed("hall", (18, 2, 18))])])
        rep = self.build(spec)
        pk = self.tmp / "out" / "pack" / "data" / "t"
        start = json.loads((pk / "worldgen/template_pool/castle/start.json").read_text())
        self.assertEqual([(e["weight"], e["element"]["location"]) for e in start["elements"]],
                         [(3, "t:castle/bp1/tile_0_0"), (1, "t:castle/bp2/tile_0_0")])
        self.assertEqual(sorted(p.name for p in (pk / "worldgen/template_pool/castle/bp2").glob("*.json")),
                         ["t_0_1.json", "t_1_0.json", "t_1_1.json"])
        _, b = tpl(pk / "structure/castle/bp2/tile_1_0.nbt")
        names = {j[2]["name"] for j in b.values() if j[0] == "minecraft:jigsaw"}
        self.assertTrue(all("bp2/" in n for n in names if n != "minecraft:empty"), names)
        self.assertEqual(sorted(rep["blueprints"]), ["bp1", "bp2"])
        self.refused(self.f.spec(mob_themes=("b", "a")), "themes ['a', 'b'] are not the contract's ['b', 'a']")

    def test_zip_is_deterministic(self):
        a = self.build(out="a")
        b = self.build(self.f.spec(), out="b")
        self.assertEqual(a["sha256"], b["sha256"])
        self.assertEqual(hashlib.sha256((self.tmp / "a" / "castle.zip").read_bytes()).hexdigest(), a["sha256"])


class TestDepth(Temp):
    def test_size_is_the_deepest_chain_not_the_tiles(self):
        """T1 (A1, X2): tiles alone give 3; the hall in tile (1, 1) at depth 2 carries add-on and mob slots: 4."""
        rep = self.build()
        self.assertEqual(rep["size"], 4)
        flat = self.f.spec(variants={"hall": [self.f.lava_hall()], "tower": self.f.tower_rooms(), "loot": [self.f.chest()]})
        self.assertEqual(self.build(flat, out="flat")["size"], 3)     # no children: rooms are the leaves
        with self.assertRaises(kit.KitError):
            kit.check_size(3, 4)
        with self.assertRaises(kit.KitError):
            kit.check_size(21, 21)
        kit.check_size(4, 4)


class TestRefusals(Temp):
    def test_T2_room_over_the_shell(self):
        """X1 reproduced 200 of 240 wall cells overwritten: a room may write only its cavity."""
        B = self.f.B.copy()
        B[19, 2:6, 21] = self.f.BR                                     # a pillar in the hall's volume
        bp = kit.Blueprint("bp1", B, slots=list(self.f.slots))
        self.refused(self.f.spec(blueprints=[bp]), "T2 rooms/hall/plain", "outside the cavity")
        R = self.f.tower_rooms()[0].model.copy()
        R[0, 0, 0] = self.f.BR                                         # a corner outside the disk
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, tower=[kit.Variant("t1", R)])),
                     "T2 rooms/tower/t1: writes outside its round slot's disk")
        B = self.f.B.copy()
        B[6, 4, 6] = self.f.BR                                         # a shell block inside the tower's disk
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", B, slots=list(self.f.slots))]),
                     "T13 blueprint bp1: tower at (4, 2, 4): 1 disk cell(s) of the shell are not AIR")

    def test_sparse_room_keeps_its_connector(self):
        """pack_template writes non-OMIT cells only: a room that leaves its anchor OMIT still gets its connector."""
        R = np.full((7, 4, 5), OMIT, np.uint16)
        R[0, 3, 4] = self.f.BR
        self.build(self.f.spec(variants=dict(self.f.spec().variants, hall=[kit.Variant("sparse", R)])))
        size, blocks = tpl(self.tmp / "out/pack/data/t/structure/castle/rooms/hall/sparse.nbt")
        self.assertEqual(size, (7, 4, 5))
        self.assertEqual(len(blocks), 2)
        self.assertEqual((blocks[(3, 0, 2)][0], blocks[(3, 0, 2)][2]["final_state"]), ("minecraft:jigsaw", "minecraft:air"))

    def test_T2_child_over_its_room(self):
        v = self.f.plain()
        v.model[1, 1, 1] = self.f.BR                                   # where the chest add-on goes
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])), "T2 rooms/loot/chest in rooms/hall/plain")

    def test_oversized_room(self):
        R = np.full((8, 4, 5), AIR, np.uint16)
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[kit.Variant("big", R)])),
                     "shape (8, 4, 5) != slot hall size (7, 4, 5)")

    def test_T3_overlap_seam_and_children(self):
        slots = list(self.f.slots) + [kit.Placed("hall", (18, 2, 22), "north")]
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", self.f.B, slots=slots)]), "T3", "slot boxes overlap")
        slots = list(self.f.slots) + [kit.Placed("hall", (12, 2, 20), "north")]
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", self.f.B, slots=slots)]), "crosses a tile seam")
        v = self.f.plain()
        v.slots.append(kit.Placed("loot", (1, 2, 1)))
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])), "child boxes overlap")
        v = self.f.plain()
        v.slots.append(kit.Placed("loot", (3, 1, 1)))
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])), "T13", "covers a doorway cell")

    def test_T5_wear_allow_list(self):
        """item 7: light, falling blocks and block entities stay out, and a wear output is never an input."""
        pbb = "minecraft:polished_blackstone_bricks"
        for bad in ("minecraft:shroomlight", "minecraft:gravel", "minecraft:sand", "minecraft:glowstone"):
            self.refused(self.f.spec(wear=((pbb, 0.1, bad),)), "T5")
            self.refused(self.f.spec(wear=((bad, 0.1, pbb),)), "T5")
        self.refused(self.f.spec(wear=((pbb, 0.1, "minecraft:polished_blackstone"),
                                       ("minecraft:polished_blackstone", 0.1, "minecraft:gilded_blackstone"))),
                     "a wear output is never an input")

    def test_T5_wear_closed_and_solid(self):
        for i, p, o in kit.DEFAULT_WEAR:
            self.assertTrue(CN.full(o) and CN.full(i), (i, o))
            self.assertNotIn(o, kit.BASE_STONE_NETHER | kit.SPRING_ROCK)
        proc = kit.shell_processors("minecraft:polished_blackstone_bricks", kit.DEFAULT_WEAR)["processors"]
        self.assertEqual(proc[0], JC.seal_processors("minecraft:polished_blackstone_bricks")["processors"][0])
        self.assertEqual([r["output_state"] for r in proc[1]["rules"]], ["minecraft:lava",
                                                                         "minecraft:polished_blackstone_bricks"])
        self.assertTrue(all(r["input_predicate"]["predicate_type"] == "minecraft:random_block_match"
                            for r in proc[2]["rules"]))
        self.assertEqual(proc[-1], {"processor_type": "minecraft:block_ignore", "blocks": ["minecraft:structure_void"]})
        self.assertEqual(len(proc), 4)
        rep = self.build()
        self.assertEqual(json.loads((self.tmp / "out/pack/data/t/worldgen/processor_list/castle_shell.json")
                                    .read_text())["processors"], proc)
        for bad in ("minecraft:air", "minecraft:polished_blackstone_slab", "minecraft:blackstone", "minecraft:chest"):
            self.refused(self.f.spec(wear=(("minecraft:polished_blackstone_bricks", 0.1, bad),)), "T5", bad)
        self.assertTrue(rep)

    def test_T6_unjoined_found_and_settled_kept(self):
        R = self.f.plain().model
        P, inner = CN.context(R, self.f.pal, ((3, 0),), False, "wall")
        bad = CN.unjoined(P, self.f.pal, inner)
        self.assertEqual(sorted(c[0] for c in bad), [(x + 1, 1, 5) for x in range(1, 6)])
        v = self.f.plain()
        v.settled = True
        rep = self.build(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])))
        self.assertTrue(any("is settled (T7): 5 cell(s)" in n for n in rep["notes"]), rep["notes"])
        from unittest import mock
        with mock.patch.object(kit.CN, "apply", lambda M, pal: 0):    # the pass skipped: the check still catches it
            self.refused(self.f.spec(), "T6 rooms/hall/plain: 5 connection state(s) unjoined")

    def test_T8_fluids(self):
        v = self.f.lava_hall()
        v.model[6, 0, 3] = AIR                                         # its east bank opened
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])), "T8 rooms/hall/lava", "leaks into")
        R = np.full((7, 4, 5), AIR, np.uint16)
        R[3, 0, 2] = self.f.BR                                         # (the anchor cell holds its north bank)
        R[2, 0, 2] = self.f.LAVA
        R[1, 0, 2] = R[2, 0, 1] = R[2, 0, 3] = self.f.BR
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[kit.Variant("door", R)])),
                     "within 2 cells of the opening (3, 0)")
        B = self.f.B.copy()
        B[4, 1, 10] = AIR                                              # the lake's east bank opened into the castle
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", B, slots=list(self.f.slots))]),
                     "T8 blueprint bp1", "fluid face(s) open")

    def test_T11_feature_rules(self):
        pal = self.f.pal
        B = self.f.B.copy()
        B[12, 0, 12] = pal.state("minecraft:blackstone")              # buried in the foundation: debris takes it
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", B, slots=list(self.f.slots))]),
                     "T11 blueprint bp1: minecraft:blackstone x 1 with no face on guaranteed air")
        B = self.f.B.copy()
        B[17, 4, 20] = pal.state("minecraft:blackstone")              # the hall's west wall faces its cavity only
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", B, slots=list(self.f.slots))]), "T11")
        B = self.f.B.copy()
        B[12, 1, 12] = pal.state("minecraft:deepslate", axis="y")
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", B, slots=list(self.f.slots))]),
                     "minecraft:deepslate x 1 (a lava spring takes it)")
        B = self.f.B.copy()
        B[19, 6, 20] = pal.state("minecraft:nether_wart_block")       # in the hall's roof: the cavity below
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", B, slots=list(self.f.slots))]),
                     "nether_wart_block x 1 with air below")
        v = self.f.plain()
        v.model[0, 3, 0] = pal.state("minecraft:basalt", axis="y")    # a room's basalt on its own air: allowed
        self.build(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])))

    def test_T14_margin_rim_and_growth(self):
        B = self.f.B.copy()
        B[0, 0, 5] = self.f.BR
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", B, slots=list(self.f.slots))]),
                     "T14 blueprint bp1: the 1-cell margin")
        B = self.f.B.copy()
        B[12, H - 1, 12] = AIR                                         # air at the top layer: skin would grow it
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", B, slots=list(self.f.slots))]),
                     "containment or skin would grow the model")
        B = np.zeros((S + 16, H, S), np.uint16)
        self.refused(self.f.spec(blueprints=[kit.Blueprint("bp1", B)]), "T14 blueprint bp1: shape")
        G_, need, skin = JC.seal_model(self.f.B, self.f.pal, "minecraft:polished_blackstone_bricks", None, True, kit.RIM)
        rim = self.f.pal.state(kit.RIM)
        inner = G_[1:-1, 1:-1, 1:-1]
        self.assertEqual(inner[0, 1, 5], rim)                          # beside the lava: the rim
        self.assertNotIn(rim, inner[:, 0, :])                          # below: containment, never the rim

    def test_roof(self):
        """The top written cell (the roofs, model y 6) lands at START_Y - 1 + 6: 122 is accepted, 123 refused."""
        self.refused(self.f.spec(start_y=118), "roof", "lands at y 123")
        self.assertEqual(self.build(self.f.spec(start_y=117))["blueprints"]["bp1"]["top_y"], 122)

    def test_anchor_rules(self):
        v = self.f.plain()
        v.model[3, 0, 2] = self.f.pal.state("minecraft:polished_blackstone_stairs", facing="north", half="bottom",
                                            shape="straight", waterlogged="false")
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])), "anchor rooms/hall/plain")
        v = self.f.plain()
        v.model[1, 0, 1] = AIR                                         # the add-on's jigsaw on air
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])), "jigsaw cell (1, 0, 1) is minecraft:air")
        v = self.f.plain()
        v.model[1, 0, 1] = self.f.pal.state("minecraft:polished_blackstone_stairs", facing="east", half="bottom",
                                            shape="straight", waterlogged="false")     # a final_state that would turn
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])), "jigsaw cell (1, 0, 1) turns")
        v = self.f.plain()
        v.model[3, 1, 0] = self.f.BR                                   # the doorway blocked
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])), "opening (3, 0) not walkable")

    def test_loot_and_mobs_resolved(self):
        c = self.f.chest()
        c.be = {(0, 1, 0): {"id": "minecraft:chest", "LootTable": "t:chests/missing"}}
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, loot=[c])), "loot table t:chests/missing")
        extra = {"data/t/loot_table/chests/common.json": {"type": "minecraft:chest", "pools": [{"rolls": 1, "entries": [
            {"type": "minecraft:loot_table", "value": "t:chests/nested_missing"}]}]}}
        self.refused(self.f.spec(extra=extra), "loot table t:chests/nested_missing")
        mobs = {"a": {"guard": [self.f.mob("blaze", "minecraft:blaze")]}, "b": {}}
        self.refused(self.f.spec(mobs=mobs), "theme b has no piece for role guard")
        v = self.f.plain()
        v.slots[0] = kit.mob("t:mobs/nobody", 5, 2)
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[v])), "is not a role alias")
        self.refused(self.f.spec(variants=dict(self.f.spec().variants, hall=[])), "slot kind hall is placed")
        self.refused(self.f.spec(biomes=["#minecraft:is_nether"]), "biomes")      # fails to load on 26.3


class TestConnect(unittest.TestCase):
    def setUp(self):
        self.pal = SW.Palette()
        self.M = np.full((7, 3, 7), AIR, np.uint16)

    def st(self, x, y, z):
        return self.pal.entry(int(self.M[x, y, z]))

    def test_fences_panes_walls(self):
        p = self.pal
        f = p.state("minecraft:oak_fence", **FENCE0)
        self.M[1:4, 0, 1] = f
        self.M[4, 0, 1] = p.state("minecraft:nether_brick_fence", **FENCE0)     # never joins a wooden fence
        self.M[1, 0, 2] = p.state("minecraft:stone_bricks")                     # a full face joins
        bars = p.state("minecraft:iron_bars", **FENCE0)
        self.M[1:3, 0, 4] = bars
        self.M[3, 0, 4] = p.state("minecraft:cobblestone_wall", east="none", north="none", south="none", west="none",
                                  up="true", waterlogged="false")
        self.M[3, 1, 4] = p.state("minecraft:stone_bricks")                     # makes the wall's west side tall
        self.assertEqual(CN.apply(self.M, p), 6)                               # 3 oak, 2 bars, the wall
        self.assertEqual(CN.unjoined(self.M, p), [])
        self.assertEqual({k: self.st(1, 0, 1)[1][k] for k in ("east", "west", "south")},
                         {"east": "true", "west": "false", "south": "true"})
        self.assertEqual(self.st(3, 0, 1)[1]["east"], "false")
        self.assertEqual(self.st(2, 0, 4)[1]["east"], "true")                   # bars join the wall
        w = self.st(3, 0, 4)[1]
        self.assertEqual((w["west"], w["east"], w["up"]), ("tall", "none", "true"))

    def test_stairs_corners(self):
        p = self.pal

        def stair(f):
            return p.state("minecraft:stone_stairs", facing=f, half="bottom", shape="straight", waterlogged="false")
        self.M[2, 0, 2] = stair("north")
        self.M[2, 0, 1] = stair("east")             # in front (north) of a north stair, facing across: outer
        self.M[4, 0, 4] = stair("north")
        self.M[4, 0, 5] = stair("west")             # behind it: inner
        CN.apply(self.M, p)
        self.assertEqual(self.st(2, 0, 2)[1]["shape"], "outer_right")
        self.assertEqual(self.st(4, 0, 4)[1]["shape"], "inner_left")

    def test_wire_dot_line_cross(self):
        p = self.pal
        dot = p.state("minecraft:redstone_wire", east="none", north="none", south="none", west="none", power="0")
        cross = p.state("minecraft:redstone_wire", east="side", north="side", south="side", west="side", power="0")
        self.M[1, 0, 1] = dot                       # alone, a dot stays a dot
        self.M[5, 0, 1] = cross                     # alone, anything else is a cross
        self.M[1:4, 0, 4] = dot                     # a line: the ends extend through
        self.M[5, 0, 4] = p.state("minecraft:lever", face="floor", facing="north", powered="false")
        CN.apply(self.M, p)
        self.assertEqual(self.st(1, 0, 1)[1], {"east": "none", "north": "none", "south": "none", "west": "none",
                                               "power": "0"})
        self.assertEqual({k: self.st(5, 0, 1)[1][k] for k in ("east", "north")}, {"east": "side", "north": "side"})
        self.assertEqual({k: self.st(1, 0, 4)[1][k] for k in ("east", "west", "north")},
                         {"east": "side", "west": "side", "north": "none"})
        self.assertEqual(self.st(3, 0, 4)[1]["north"], "none")
        self.M[1:4, 0, 3] = p.state("minecraft:stone_bricks")      # a conductor beside, a wire on it: up
        self.M[2, 1, 3] = dot
        CN.apply(self.M, p)
        self.assertEqual(self.st(2, 0, 4)[1]["north"], "up")
        self.M[4, 0, 4] = self.M[1, 0, 4]
        CN.apply(self.M, p)
        self.assertEqual(self.st(4, 0, 4)[1]["east"], "side")      # a signal source joins

    def test_full_table(self):
        for n in ("minecraft:polished_blackstone_bricks", "minecraft:sea_lantern", "minecraft:fire_coral_block",
                  "minecraft:light_blue_wool", "minecraft:grass_block", "minecraft:nether_wart_block", "minecraft:glass"):
            self.assertTrue(CN.full(n), n)
        for n in ("minecraft:lantern", "minecraft:oak_stairs", "minecraft:air", "minecraft:lava", "minecraft:chest",
                  "minecraft:redstone_wire", "minecraft:nether_brick_fence", "minecraft:torch", "minecraft:skeleton_skull"):
            self.assertFalse(CN.full(n), n)
        self.assertTrue(CN.full("minecraft:stone_slab", {"type": "double"}))
        self.assertTrue(CN.holds("minecraft:oak_stairs", {"waterlogged": "false"}, "minecraft:lava"))
        self.assertFalse(CN.holds("minecraft:oak_stairs", {"waterlogged": "false"}, "minecraft:water"))
        self.assertFalse(CN.holds("minecraft:white_carpet", {}, "minecraft:lava"))


class TestExclusion(unittest.TestCase):
    def test_T10_reach_and_cost(self):
        """A4: the capture generator's 12 chunks were sized for a 63-block reach; the 4 x 4 castle reaches 95 -> 14 chunks."""
        self.assertEqual(kit.reach([(a, b) for a in range(3) for b in range(3)], (1, 1)), kit.R10_REACH)
        self.assertEqual(kit.exclusion_chunks(kit.R10_REACH), JC.EXCLUSION_CHUNKS)
        r = kit.reach([(a, b) for a in range(4) for b in range(4)], (1, 1))
        self.assertEqual((r, kit.exclusion_chunks(r)), (95, 14))
        f12, f14 = kit.free_share(12), kit.free_share(14)
        self.assertLess(f14, f12)
        self.assertGreater(f14, 0)
        self.assertAlmostEqual(kit.free_share(0), (1 - 1 / 27 ** 2), places=3)   # only the candidate chunk itself


class TestShared(unittest.TestCase):
    def test_T16_capture_generator_writes_through_the_shared_writer(self):
        g = jigsaw_new.GEN_CAPTURE
        for call in ("JC.structure_json(", "JC.structure_set_json(", "JC.write_zip(", "JC.check_roof(",
                     "JC.seal_processors(CONTAIN)", "JC.pool_element("):
            self.assertIn(call, g)
        for own in ('"chunk_count"', "ZipInfo", '"liquid_settings"', "NETHER_TOP = 122"):
            self.assertNotIn(own, g)
        import inspect
        self.assertIn("seal_model(B, pal, contain", inspect.getsource(JC.build_model))
        self.assertIn("JC.seal_model(", inspect.getsource(kit._Build.check_blueprints))


class TestRealSize(Temp):
    def test_contract_spec_at_full_size(self):
        """The contract's frame: 4 x 4 tiles of 32, 100 high, START_Y 24; one keep-hall half on a plain plinth."""
        sys.path.insert(0, str(HERE.parent / "examples" / "nether_castle"))
        import contract as C
        pal = SW.Palette()
        br = pal.state("minecraft:polished_blackstone_bricks")
        B = np.full((C.SIDE, C.MODEL_H, C.SIDE), OMIT, np.uint16)
        B[1:-1, 0:C.WARD_FLOOR + 1, 1:-1] = br
        st = C.SLOTS["keep_hall"]
        W, Hh, D = st.size
        o = (40, C.WARD_FLOOR + 1, 34)                                  # tile (1, 1): x 32..63, z 32..63
        B[o[0] - 1:o[0] + W + 1, o[1]:o[1] + Hh + 1, o[2] - 1:o[2] + D + 1] = br
        B[o[0]:o[0] + W, o[1]:o[1] + Hh, o[2]:o[2] + D] = AIR
        R = np.full(st.size, AIR, np.uint16)
        spec = kit.from_contract(C, pal=pal, blueprints=[kit.Blueprint("bp1", B, slots=[kit.Placed("keep_hall", o)])],
                                 variants={"keep_hall": [kit.Variant("bare", R)]}, vanilla_loot=set())
        rep = kit.build(spec, self.tmp / "real", quiet=True)
        self.assertEqual(rep["exclusion"]["chunks"], 14)
        self.assertEqual(rep["blueprints"]["bp1"]["tiles"], 16)
        self.assertEqual(rep["blueprints"]["bp1"]["top_y"], C.Y0 + C.WARD_FLOOR + Hh + 1)    # the hall's roof
        s = json.loads((self.tmp / "real/pack/data/packsmith_nc/worldgen/structure/castle.json").read_text())
        self.assertEqual(s["biomes"], ["minecraft:nether_wastes", "minecraft:crimson_forest", "minecraft:warped_forest"])
        self.assertEqual(s["start_height"]["value"]["absolute"], C.START_Y)
        size, blocks = tpl(self.tmp / "real/pack/data/packsmith_nc/structure/castle/rooms/keep_hall/bare.nbt")
        self.assertEqual(size, st.size)
        self.assertEqual(blocks[st.anchor][2]["name"], C.room_name("keep_hall"))


if __name__ == "__main__":
    unittest.main()
