"""Tests for the procedural read-back, capture_readback.py --proc (DESIGN.md T4, T6, T7 part 4, T8, T9, T12).
Stdlib unittest + numpy; no server.

Two kinds of world:
- synthetic: a small pack (structure_writer) and an Anvil region written here, with a saved structure start whose
  piece list the read-back must follow; each check is built to pass, then broken one at a time;
"""
import argparse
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
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "vendor"))

import _versions  # noqa: E402
import capture_readback as CR  # noqa: E402
import jigsaw_capture as JC  # noqa: E402
import structure_writer as SW  # noqa: E402
import test_capture as R4  # noqa: E402
from anvil.read_box import read_box  # noqa: E402

TGT = _versions.target("26.3")
SID = "t:castle"
S, comp = R4.S, R4.comp


# ---------------------------------------------------------------- a small pack, authored cell by cell
class Tpl:
    """A template as cells {(x, y, z): state}, jigsaws and block entities; written with structure_writer and rendered
    into a world here by hand (rotation NONE), so the read-back never scores its own reading of the NBT."""

    def __init__(self, size, fill=None):
        self.size, self.cells, self.jigs, self.bes = size, {}, {}, {}
        if fill:
            for x in range(size[0]):
                for y in range(size[1]):
                    for z in range(size[2]):
                        self.cells[(x, y, z)] = fill

    def put(self, p, state, be=None):
        self.cells[p] = state
        if be:
            self.bes[p] = be

    def jig(self, p, orientation, name, target, pool, final):
        self.jigs[p] = (orientation, dict(name=name, target=target, pool=pool, final_state=final, joint="aligned"))
        self.cells.pop(p, None)

    def nbt(self):
        pal = SW.Palette()
        B = np.zeros(self.size, np.uint16)
        for p, s in self.cells.items():
            name, props = JC.parse_state(s)
            B[p] = pal.state(name, **props)
        for p in self.jigs:
            B[p] = SW.AIR
        data, _ = SW.pack_template(B, pal, (0, 0), lambda x, y, z: self.jigs.get((x, y, z)), self.bes, self.size[1],
                                   TGT.data_version, keys=TGT.palette_keys)
        return data

    def render(self, origin, world, bes):
        ox, oy, oz = origin
        for (x, y, z), s in self.cells.items():
            if s != "minecraft:structure_void":
                world[(x + ox, y + oy, z + oz)] = s
                bes.pop((x + ox, y + oy, z + oz), None)
        for (x, y, z), (_, j) in self.jigs.items():
            world[(x + ox, y + oy, z + oz)] = j["final_state"]
        for (x, y, z), be in self.bes.items():
            bes[(x + ox, y + oy, z + oz)] = be


WALL, FLOOR = "minecraft:blackstone", "minecraft:polished_blackstone_bricks"
LAVA = "minecraft:lava[level=0]"
FENCE_J = "minecraft:nether_brick_fence[east=false,north=false,south=false,waterlogged=false,west=true]"
FENCE_U = "minecraft:nether_brick_fence[east=false,north=false,south=false,waterlogged=false,west=false]"
BARS_J = "minecraft:iron_bars[east=true,north=false,south=false,waterlogged=false,west=false]"
CHEST = "minecraft:chest[facing=north,type=single,waterlogged=false]"
BARREL = "minecraft:barrel[facing=up,open=false]"
WORN = ((0, 2, 3), (15, 3, 9), (5, 2, 0))          # wall cells the world shows weathered (the wear rule's output)


def shell(fence=FENCE_J, lava_walls=4, key=True):
    t = Tpl((16, 6, 16))
    for x in range(16):
        for z in range(16):
            t.put((x, 0, z), FLOOR)
            t.put((x, 5, z), FLOOR)
            for y in range(1, 5):
                t.put((x, y, z), WALL if x in (0, 15) or z in (0, 15) else "minecraft:air")
    t.jig((4, 0, 4), "up_north", "t:slot", "t:room_in", "t:rooms", FLOOR)
    t.put((1, 1, 7), fence)
    t.put((14, 1, 7), BARS_J)
    if key:
        t.put((12, 1, 12), CHEST, {"id": "minecraft:chest", "LootTable": "t:keys/key"})
    t.put((10, 1, 10), LAVA)
    for p in ((9, 1, 10), (11, 1, 10), (10, 1, 9), (10, 1, 11))[:lava_walls]:
        t.put(p, WALL)
    t.put((13, 3, 2), "minecraft:structure_void")
    return t


def room(marker):
    t = Tpl((5, 4, 5), "minecraft:air")
    t.put((0, 0, 0), marker)
    t.put((4, 0, 4), BARREL, {"id": "minecraft:barrel", "LootTable": "t:chests/common"})
    t.jig((2, 0, 2), "down_north", "t:room_in", "minecraft:empty", "minecraft:empty", "minecraft:air")
    for p in ((1, 0, 3), (3, 0, 3)):
        t.jig(p, "up_north", "t:mob", "t:mob_in", "t:mobs/guard", "minecraft:polished_blackstone")
    t.jig((3, 0, 1), "up_north", "t:addon", "t:addon_in", "t:addons", "minecraft:air")
    return t


def mob(wool):
    t = Tpl((1, 2, 1))
    t.jig((0, 0, 0), "down_north", "t:mob_in", "minecraft:empty", "minecraft:empty",
          "minecraft:chiseled_polished_blackstone")
    t.put((0, 1, 0), wool)
    return t


def lamp():
    t = Tpl((1, 1, 1))
    t.jig((0, 0, 0), "down_north", "t:addon_in", "minecraft:empty", "minecraft:empty",
          "minecraft:lantern[hanging=false,waterlogged=false]")
    return t


def wide_room():
    """7 x 4 x 7 of air: inside the tile, so the game places it, but its box takes the fence (X1's mechanism)."""
    t = Tpl((7, 4, 7), "minecraft:air")
    t.put((6, 0, 6), "minecraft:emerald_block")
    t.jig((3, 0, 3), "down_north", "t:room_in", "minecraft:empty", "minecraft:empty", "minecraft:air")
    return t


def fallback_room():
    t = Tpl((1, 1, 1))
    t.jig((0, 0, 0), "down_north", "t:room_in", "minecraft:empty", "minecraft:empty", "minecraft:cobweb")
    return t


def el(loc, procs="minecraft:empty", w=1):
    return {"weight": w, "element": {"element_type": "minecraft:single_pool_element", "location": loc,
                                     "projection": "rigid", "processors": procs}}


EMPTY_EL = {"weight": 2, "element": {"element_type": "minecraft:empty_pool_element"}}
WEAR = {"processors": [
    {"processor_type": "minecraft:rule", "rules": [
        {"input_predicate": {"predicate_type": "minecraft:random_block_match", "block": WALL, "probability": 0.3},
         "location_predicate": {"predicate_type": "minecraft:always_true"}, "output_state": "minecraft:gilded_blackstone"}]},
    {"processor_type": "minecraft:block_ignore", "blocks": [{"Name": "minecraft:structure_void"}]}]}


def templates(**kw):
    return {"t:shell": shell(**kw), "t:room_a": room("minecraft:gold_block"), "t:room_b": room("minecraft:diamond_block"),
            "t:room_w": wide_room(), "t:room_fb": fallback_room(), "t:mob_a": mob("minecraft:red_wool"),
            "t:mob_b": mob("minecraft:blue_wool"), "t:addon_lamp": lamp()}


def make_pack(path, tpls, biomes="#minecraft:is_overworld"):
    pools = {"t:start": {"fallback": "minecraft:empty", "elements": [el("t:shell", "t:wear")]},
             "t:rooms": {"fallback": "t:rooms_fb", "elements": [el("t:room_a"), el("t:room_b"), el("t:room_w")]},
             "t:rooms_fb": {"fallback": "minecraft:empty", "elements": [el("t:room_fb")]},
             "t:addons": {"fallback": "minecraft:empty", "elements": [el("t:addon_lamp"), EMPTY_EL]},
             "t:mobs/a": {"fallback": "minecraft:empty", "elements": [el("t:mob_a")]},
             "t:mobs/b": {"fallback": "minecraft:empty", "elements": [el("t:mob_b")]},
             "t:mobs/guard": {"fallback": "minecraft:empty", "elements": [EMPTY_EL]}}   # never drawn: the alias wins
    st = {"type": "minecraft:jigsaw", "biomes": biomes, "step": "surface_structures",
          "terrain_adaptation": "none", "start_pool": "t:start", "size": 4, "max_distance_from_center": 80,
          "start_height": {"type": "minecraft:constant", "value": {"absolute": 11}}, "use_expansion_hack": False,
          "spawn_overrides": {}, "pool_aliases": [{"type": "minecraft:random_group", "groups": [
              {"weight": 1, "data": [{"type": "minecraft:direct", "alias": "t:mobs/guard", "target": "t:mobs/a"}]},
              {"weight": 1, "data": [{"type": "minecraft:direct", "alias": "t:mobs/guard", "target": "t:mobs/b"}]}]}]}
    with zipfile.ZipFile(path, "w") as z:
        for loc, t in tpls.items():
            z.writestr(f"data/t/structure/{loc.split(':')[1]}.nbt", t.nbt())
        for p, d in pools.items():
            z.writestr(f"data/t/worldgen/template_pool/{p.split(':')[1]}.json", json.dumps(d))
        z.writestr("data/t/worldgen/processor_list/wear.json", json.dumps(WEAR))
        z.writestr("data/t/worldgen/structure/castle.json", json.dumps(st))
        z.writestr("pack.mcmeta", json.dumps({"pack": {"description": "t", "min_format": TGT.pack_format,
                                                       "max_format": TGT.pack_format}}))
    return path


ORIGIN = (0, 10, 0)                                  # start height 11, ground-level delta 1


def copy_pieces(room_loc="t:room_a", mobs=("t:mob_a", "t:mob_a"), addon=True):
    """[(loc, origin, processors)] in the game's list order: the shell, its room, the room's children."""
    out = [("t:shell", ORIGIN, "t:wear")]
    if room_loc is None:
        return out
    ro = (ORIGIN[0] + 4 - (3 if room_loc == "t:room_w" else 0 if room_loc == "t:room_fb" else 2), ORIGIN[1] + 1,
          ORIGIN[2] + 4 - (3 if room_loc == "t:room_w" else 0 if room_loc == "t:room_fb" else 2))
    out.append((room_loc, ro, "minecraft:empty"))
    if room_loc in ("t:room_a", "t:room_b"):
        for m, (x, z) in zip(mobs, ((1, 3), (3, 3))):
            if m:
                out.append((m, (ro[0] + x, ro[1] + 1, ro[2] + z), "minecraft:empty"))
        if addon:
            out.append(("t:addon_lamp", (ro[0] + 3, ro[1] + 1, ro[2] + 1), "minecraft:empty"))
    return out


def start_tag(sid, pieces, tpls, chunk=(0, 0)):
    kids = []
    for loc, (x, y, z), proc in pieces:
        sx, sy, sz = tpls[loc].size
        kids.append({"id": S("minecraft:jigsaw"), "BB": (11, [x, y, z, x + sx - 1, y + sy - 1, z + sz - 1]),
                     "PosX": (3, x), "PosY": (3, y), "PosZ": (3, z), "rotation": S("NONE"),
                     "pool_element": comp({"element_type": S("minecraft:single_pool_element"), "location": S(loc),
                                           "processors": S(proc), "projection": S("rigid")}),
                     "ground_level_delta": (3, 1), "GD": (3, 0), "O": (3, -1), "junctions": (9, (0, []))})
    return comp({"id": S(sid), "ChunkX": (3, chunk[0]), "ChunkZ": (3, chunk[1]), "references": (3, 0),
                 "Children": (9, (10, kids))})


STATUS_KEY = "Status"   # the chunk status key; 26.3 saves "Status", 26.4 "status"


def write_world(root, tpls, pieces, saved=True, edit=None, extra_starts=()):
    """Render the pieces (list order, a later piece over an earlier one) and save chunks 0..1 x 0..1, the start in chunk
    (0, 0) unless saved=False (a /place world). edit(blocks, bes) changes the world after rendering."""
    blocks, bes = {}, {}
    for loc, o, _ in pieces:
        tpls[loc].render(o, blocks, bes)
    for p in WORN:
        blocks[(ORIGIN[0] + p[0], ORIGIN[1] + p[1], ORIGIN[2] + p[2])] = "minecraft:gilded_blackstone"
    if edit:
        edit(blocks, bes)
    blocks = {k: v for k, v in blocks.items() if v != "minecraft:air"}
    be_tags = [{"id": S(b["id"]), "x": (3, x), "y": (3, y), "z": (3, z),
                **({"LootTable": S(b["LootTable"])} if b.get("LootTable") else {})} for (x, y, z), b in bes.items()]
    chunks = {}
    for cx in (0, 1):
        for cz in (0, 1):
            r = R4.chunk_root(cx, cz, blocks, be_tags)
            r[STATUS_KEY] = S("minecraft:full")
            starts = {}
            if saved and (cx, cz) == (0, 0):
                starts[SID] = start_tag(SID, pieces, tpls)
            for ch, status, sp in extra_starts:
                if ch == (cx, cz):
                    starts[SID] = start_tag(SID, sp, tpls, ch)
                    r[STATUS_KEY] = S(status)
            r["structures"] = comp({"References": comp({}), "starts": comp(starts)})
            chunks[(cx, cz)] = r
    (root / "region").mkdir(parents=True)
    (root / "region" / "r.0.0.mca").write_bytes(R4.mca(chunks))
    return root


def opts(**kw):
    d = dict(may_overwrite="", key_loot=None, poke_block="minecraft:stone", tick_seconds=0, threshold=0.95)
    d.update(kw)
    return argparse.Namespace(**d)


class Base(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp(prefix="r12_rb_"))

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def readback(self, zp, world, *extra):
        out = self.td / f"rep_{len(list(self.td.glob('rep_*')))}.json"
        code, text = R4.run(CR.main, "--proc", "--zip", str(zp), "--structure", SID, "--world", str(world),
                            "--json", str(out), *extra)
        rep = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
        return code, text, rep

    def world(self, name, pieces=None, saved=True, edit=None, extra_starts=(), **kw):
        tpls = templates(**kw)
        zp = make_pack(self.td / f"{name}.zip", tpls)
        w = write_world(self.td / name, tpls, copy_pieces() if pieces is None else pieces, saved, edit, extra_starts)
        return zp, w, tpls


class TestChunkStatusKey(Base):
    """26.4 saves the chunk status under "status", 26.3 under "Status"."""
    def tearDown(self):
        global STATUS_KEY
        STATUS_KEY = "Status"
        super().tearDown()

    def _generated(self, key, name):
        global STATUS_KEY
        STATUS_KEY = key
        tpls = templates()
        w = write_world(self.td / name, tpls, copy_pieces())
        copy = CR.saved_copies(CR.Pack(make_pack(self.td / f"{name}.zip", tpls)), SID, w)[0]
        return copy["generated"], copy["chunk_status"]

    def test_a_26_4_world_reads_as_generated(self):
        self.assertEqual(self._generated("status", "k264"), (True, {"minecraft:full": 1}))

    def test_a_26_3_world_still_reads_as_generated(self):
        self.assertEqual(self._generated("Status", "k263"), (True, {"minecraft:full": 1}))

    def test_a_chunk_with_neither_key_is_not_generated(self):
        self.assertEqual(self._generated("xStatus", "knone"), (False, {"None": 1}))


class TestSyntheticCopy(Base):
    def test_a_whole_copy_passes_with_its_weathered_cells(self):
        zp, w, _ = self.world("ok")
        code, text, rep = self.readback(zp, w, "--key-loot", "t:keys/key")
        self.assertEqual(code, 0, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["source"], "saved structure start")
        self.assertEqual(c["pieces"], 5)
        self.assertEqual(c["matched"], c["cells"])
        self.assertEqual(c["weathered"], len(WORN))                  # T12: the rule's output passes and is counted
        self.assertGreater(c["wear_cells"], 100)
        self.assertEqual(c["required"], {"t:addons": "1/0", "t:mobs/guard": "2/2", "t:rooms": "1/1"})
        self.assertEqual(c["key_chests"], 1)
        self.assertEqual(c["loot_tables"], {"t:chests/common": "1/1", "t:keys/key": "1/1"})
        self.assertEqual(c["block_entities"], "2/2")
        self.assertEqual(c["connections"]["bad"], 0)
        self.assertGreaterEqual(c["connections"]["sides_checked"], 8)
        self.assertEqual((c["fluids"]["cells"], c["fluids"]["open_sides"]), (1, 0))
        self.assertEqual(c["themes"]["alias_entry_0"]["groups"], [0])
        self.assertEqual(c["variants"]["t:rooms"], ["t:room_a"])
        self.assertEqual(c["left_in_world"], {"minecraft:jigsaw": 0, "minecraft:structure_void": 0})

    def test_a_foreign_block_in_a_built_cell_fails(self):
        def edit(b, _):
            b[(0, 12, 8)] = "minecraft:netherrack"                    # a wall cell; netherrack is no wear output
        zp, w, _ = self.world("dmg", edit=edit)
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["cells"] - c["matched"], 1)
        self.assertIn("foreign blocks in build", c["verdict"])

    def test_a_missing_room_fails_t4(self):
        zp, w, _ = self.world("noroom", pieces=copy_pieces(room_loc=None))
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["required"]["t:rooms"], "0/1")
        self.assertEqual([m["pool"] for m in c["missing"]], ["t:rooms"])

    def test_a_missing_mob_fails_through_the_alias(self):
        zp, w, _ = self.world("nomob", pieces=copy_pieces(mobs=("t:mob_a", None)))
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["required"]["t:mobs/guard"], "1/2")    # the alias's own pool holds only empty: not decisive
        self.assertIn("required pieces missing", c["verdict"])

    def test_an_absent_add_on_is_allowed(self):
        zp, w, _ = self.world("noaddon", pieces=copy_pieces(addon=False))
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 0, text)
        self.assertEqual(rep["read"]["copies"][0]["required"]["t:addons"], "0/0")

    def test_a_mixed_theme_fails(self):
        zp, w, _ = self.world("mixed", pieces=copy_pieces(mobs=("t:mob_a", "t:mob_b")))
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["themes"]["alias_entry_0"], {"slots": 2, "groups": [], "targets": []})
        self.assertIn("mob theme is mixed", c["verdict"])

    def test_the_fallback_does_not_count_as_the_room(self):
        zp, w, _ = self.world("fb", pieces=copy_pieces(room_loc="t:room_fb"))
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["required"]["t:rooms"], "0/1 (+1 fallback)")
        self.assertIn("only the fallback t:room_fb", c["missing"][0]["why"])

    def test_an_unjoined_fence_fails_t6_though_the_world_equals_the_template(self):
        zp, w, _ = self.world("fence", fence=FENCE_U)
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["matched"], c["cells"])                # the scoring alone cannot see it
        self.assertEqual(c["connections"]["bad"], 1)
        self.assertEqual((c["connections"]["sample"][0]["side"], c["connections"]["sample"][0]["neighbour"]),
                         ("west", WALL))

    def test_a_fence_side_is_t6s_to_judge_not_the_templates(self):
        # fix nether-place: a shell fence joined north in the world (T6 0 bad) failed the cell scoring
        def joined(b, _):
            b[(1, 11, 7)] = FENCE_J.replace("east=false", "east=true")        # joined to the air east of it
        zp, w, _ = self.world("fence_side", edit=joined)
        code, text, rep = self.readback(zp, w)
        c = rep["read"]["copies"][0]
        self.assertEqual((c["matched"], c["sides_left_to_t6"]), (c["cells"], 1))   # the scoring leaves the side
        self.assertEqual(code, 1, text)                                            # and T6 fails it
        self.assertEqual((c["connections"]["bad"], c["connections"]["sample"][0]["side"]), (1, "east"))

        def wet(b, _):
            b[(1, 11, 7)] = FENCE_J.replace("waterlogged=false", "waterlogged=true")   # not a side: still scored
        zp, w, _ = self.world("fence_wet", edit=wet)
        code, text, rep = self.readback(zp, w)
        c = rep["read"]["copies"][0]
        self.assertEqual((code, c["cells"] - c["matched"], c["sides_left_to_t6"]), (1, 1, 0), text)

    def test_lava_open_at_a_side_fails_t8(self):
        zp, w, _ = self.world("lava", lava_walls=3)
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        f = rep["read"]["copies"][0]["fluids"]
        self.assertEqual(f["open_sides"], 1)
        self.assertEqual(f["sample"][0][3:], [LAVA, [0, 0, 1], "minecraft:air"])

    def test_a_jigsaw_left_in_the_world_fails(self):
        def edit(b, _):
            b[(4, 10, 4)] = "minecraft:jigsaw[orientation=up_north]"
        zp, w, _ = self.world("jig", edit=edit)
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["cells"] - c["matched"], 1)             # the slot cell should hold its final_state
        self.assertEqual(c["left_in_world"]["minecraft:jigsaw"], 1)
        self.assertIn("minecraft:jigsaw left in the world", c["verdict"])

    def test_a_lost_loot_table_and_a_missing_key_chest_fail(self):
        def edit(_, bes):
            bes[(12, 11, 12)] = {"id": "minecraft:chest"}
        zp, w, _ = self.world("loot", edit=edit)
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        self.assertIn("LootTable None, want t:keys/key", rep["read"]["copies"][0]["verdict"])
        zp, w, _ = self.world("nokey", key=False)
        code, text, rep = self.readback(zp, w, "--key-loot", "t:keys/key")
        self.assertEqual(code, 1, text)
        self.assertEqual(rep["read"]["copies"][0]["key_chests"], 0)
        self.assertIn("no key chest (t:keys/key)", rep["read"]["copies"][0]["verdict"])

    def test_a_room_rewriting_a_built_cell_fails_t2_unless_allowed(self):
        zp, w, _ = self.world("wide", pieces=copy_pieces(room_loc="t:room_w"))
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["matched"], c["cells"])                # the composite models what the game did
        self.assertEqual(c["overwrites"], [{"piece": "t:room_w", "via": "t:rooms", "cells": 1, "first": [1, 11, 7],
                                            "over": "t:shell"}])
        code, text, rep = self.readback(zp, w, "--may-overwrite", "t:rooms")
        self.assertEqual(code, 0, text)

    def test_a_start_saved_before_its_blocks_is_skipped_not_judged(self):
        late = [(loc, (o[0] + 16, o[1], o[2] + 16), p) for loc, o, p in copy_pieces()]
        zp, w, _ = self.world("late", extra_starts=[((1, 1), "minecraft:structure_starts", late)])
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 0, text)
        v = sorted(c["verdict"].split(" (")[0] for c in rep["read"]["copies"])
        self.assertEqual(v, ["NOT GENERATED", "PASS"])

    def test_a_place_copy_is_rebuilt_from_the_jigsaw_graph(self):
        zp, w, tpls = self.world("placed", saved=False)
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 1, text)                            # nothing saved: no copy found
        self.assertIn("no generated copy", text)
        code, text, rep = self.readback(zp, w, "--placed", "3,5")
        self.assertEqual(code, 0, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["source"], "rebuilt from the jigsaw graph (/place saves no start)")
        want = [[loc, list(o), 0] for loc, o, _ in copy_pieces()]
        self.assertEqual(sorted(p[:3] for p in c["piece_list"]), sorted(want))   # the same pieces; the walk's own order
        self.assertEqual(c["matched"], c["cells"])

    def test_a_rebuilt_copy_with_its_room_gone_fails(self):
        def edit(b, _):
            for p in [k for k in b if 2 <= k[0] <= 6 and 11 <= k[1] <= 14 and 2 <= k[2] <= 6]:
                b[p] = "minecraft:air"
        zp, w, _ = self.world("placed_gone", saved=False, edit=edit)
        code, text, rep = self.readback(zp, w, "--placed", "0,0")
        self.assertEqual(code, 1, text)
        c = rep["read"]["copies"][0]
        self.assertEqual(c["pieces"], 1)
        self.assertEqual([m["pool"] for m in c["missing"]], ["t:rooms"])

    def test_a_room_washed_by_world_lava_is_still_recognised(self):
        # fix nether-place: lava from a spring over the copy washed a room's skulls away and the room was refused
        def edit(b, _):
            b[(6, 11, 6)] = "minecraft:lava[level=3]"                 # the room's barrel, now flowing lava
        zp, w, _ = self.world("placed_lava", saved=False, edit=edit)
        code, text, rep = self.readback(zp, w, "--placed", "0,0")
        c = rep["read"]["copies"][0]
        self.assertEqual((c["pieces"], c["missing"]), (len(copy_pieces()), []))   # the room is found
        self.assertEqual(code, 1, text)                                            # the lava itself is still judged
        self.assertEqual(c["miss_sample"][0][:3], [6, 11, 6])


class TestPieces(Base):
    def test_processor_outcomes(self):
        zp = make_pack(self.td / "p.zip", templates())
        pk = CR.Pack(zp)
        rnd = WEAR["processors"]
        self.assertEqual(CR.outcomes(WALL, rnd, pk), ({WALL, "minecraft:gilded_blackstone"}, False))
        self.assertEqual(CR.outcomes(FLOOR, rnd, pk), ({FLOOR}, False))
        self.assertEqual(CR.outcomes("minecraft:structure_void", rnd, pk), (set(), True))
        sure = [{"processor_type": "minecraft:rule", "rules": [
            {"input_predicate": {"predicate_type": "minecraft:block_match", "block": WALL},
             "output_state": "minecraft:basalt[axis=y]"},
            {"input_predicate": {"predicate_type": "minecraft:always_true"}, "output_state": "minecraft:dirt"}]}]
        self.assertEqual(CR.outcomes(WALL, sure, pk)[0], {"minecraft:basalt[axis=y]"})    # first sure rule wins
        loc = [dict(sure[0], rules=[dict(sure[0]["rules"][0], location_predicate={
            "predicate_type": "minecraft:block_match", "block": "minecraft:lava"})])]
        self.assertEqual(CR.outcomes(WALL, loc, pk)[0], {WALL, "minecraft:basalt[axis=y]"})  # depends on the world
        seal = JC.seal_processors("minecraft:blackstone")["processors"]
        self.assertEqual(CR.outcomes(JC.VOID, seal, pk), ({"minecraft:blackstone"}, True))   # the capture generator's skin: undecided
        tag = [{"processor_type": "minecraft:rule", "rules": [
            {"input_predicate": {"predicate_type": "minecraft:tag_match", "tag": "minecraft:base_stone_nether"},
             "output_state": "minecraft:dirt"}]}]
        self.assertEqual(CR.outcomes(WALL, tag, pk)[0], {WALL, "minecraft:dirt"})
        self.assertEqual(pk.unresolved["tag minecraft:base_stone_nether"], 1)
        with self.assertRaises(CR.Fail):
            CR.outcomes(WALL, [{"processor_type": "minecraft:gravity"}], pk)

    def test_turns_follow_the_game(self):
        # vanilla StructureTemplate.transform, pivot 0: CW90 (x, z) -> (-z, x), 180 (-x, -z), CCW90 (z, -x)
        p = np.array([[3, 0, 1]])
        self.assertEqual([CR.turned(p, r, (0, 0, 0)).tolist()[0] for r in range(4)],
                         [[3, 0, 1], [-1, 0, 3], [-3, 0, -1], [1, 0, -3]])
        self.assertEqual([CR.turn("north", r) for r in range(4)], ["north", "east", "south", "west"])
        self.assertEqual(CR.turn("up", 3), "up")

    def test_cli_refusals(self):
        zp = make_pack(self.td / "c.zip", templates())
        for argv, msg in ((["--runs", "read"], "read needs --world"), (["--runs", "bogus"], "unknown runs"),
                          (["--runs", "settle", "--world", "x"], "settle runs inside natural")):
            code, text = R4.run(CR.main, "--proc", "--zip", str(zp), "--structure", SID, *argv)
            self.assertEqual(code, 2, text)
            self.assertIn(msg, text)
        code, text = R4.run(CR.main, "--proc", "--zip", str(self.td / "none.zip"), "--structure", SID, "--world", "x")
        self.assertEqual((code, "no pack at" in text), (2, True), text)
        zn = make_pack(self.td / "n.zip", templates(), biomes=["minecraft:nether_wastes", "minecraft:crimson_forest"])
        for runs in ("natural", "ab"):        # refused before any server boots: a Nether castle never generates up here
            code, text = R4.run(CR.main, "--proc", "--zip", str(zn), "--structure", SID, "--runs", runs)
            self.assertEqual(code, 2, text)
            self.assertIn("give --dim the_nether", text)

    def test_the_biome_search_factored_out_of_r10(self):
        """locate_per_biome is the capture generator run_natural's search, moved (T16): the same commands, the same sites."""
        castles = {(0, 0): (40, 40), (3000, 0): (2990, 10)}              # probe point -> castle start
        biome_at = {(40, 40): "minecraft:crimson_forest", (2990, 10): "minecraft:warped_forest"}
        log = []

        class Srv:
            def rcon(self, c):
                log.append(c)
                w = c.split()
                if c.endswith("locate structure t:castle"):
                    p = castles.get((int(w[4]), int(w[6])))
                    return f"The nearest t:castle is at [{p[0]}, ~, {p[1]}] (9 blocks away)" if p else "Could not find"
                if "positioned" in c:                                # locate biome from a castle start
                    return "(0 blocks away)" if biome_at.get((int(w[4]), int(w[6]))) == w[-1] else "(200 blocks away)"
                return "Could not find a biome"                     # no biome point: the grid alone
        sites, todo, probes, seen = CR.locate_per_biome(
            Srv(), "minecraft:the_nether", "t:castle",
            ["minecraft:crimson_forest", "minecraft:warped_forest", "minecraft:basalt_deltas"], 24)
        self.assertEqual({k: v["requested_biomes"] for k, v in sites.items()},
                         {(40, 40): ["minecraft:crimson_forest"], (2990, 10): ["minecraft:warped_forest"]})
        self.assertEqual(todo, ["minecraft:basalt_deltas"])
        self.assertEqual((probes, len(seen)), (len(CR.SEARCH), 2))
        self.assertIn("execute in minecraft:the_nether positioned 40 24 40 run locate biome minecraft:crimson_forest", log)

    def test_pack_holds_no_file_open(self):
        # verify b/c: an open handle on Windows stopped the run's temp folder being removed (WinError 32)
        zp = make_pack(self.td / "open.zip", templates())
        pk = CR.Pack(zp)
        zp.unlink()                                                  # refused while a handle is open on Windows
        self.assertFalse(zp.exists())
        self.assertIsNotNone(pk.structure(SID))                      # the pack still reads, from memory

    def test_ab_empties_every_pool_but_the_shell(self):
        zp = make_pack(self.td / "ab.zip", templates())
        pk = CR.Pack(zp)
        empty = CR.default_child_pools(pk, pk.structure(SID))
        self.assertEqual(empty, ["t:addons", "t:mobs/a", "t:mobs/b", "t:mobs/guard", "t:rooms", "t:rooms_fb"])
        zb = CR.emptied_zip(pk, empty, self.td / "ab_b.zip")
        pk_b = CR.Pack(zb)
        with zipfile.ZipFile(zp) as a, zipfile.ZipFile(zb) as b:
            self.assertEqual(a.namelist(), b.namelist())
            for n in a.namelist():
                if any(n == CR._res(p, "worldgen/template_pool", "json") for p in empty):
                    # one empty element, not none: an element-less pool is "Empty or non-existent" (a WARN per jigsaw)
                    self.assertEqual(json.loads(b.read(n)), {"fallback": "minecraft:empty", "elements": [
                        {"weight": 1, "element": {"element_type": "minecraft:empty_pool_element"}}]})
                    self.assertFalse(CR.pool_required(pk_b, {}, next(p for p in empty if n == CR._res(
                        p, "worldgen/template_pool", "json"))))
                else:
                    self.assertEqual(a.read(n), b.read(n), n)


class FakeServer:
    def __init__(self):
        self.cmds = []

    def rcon(self, c):
        self.cmds.append(c)
        if c.startswith("gamerule "):
            return "Game rule %s is now set to %s" % tuple(c.split()[1:3])      # 26.3's reply (fix natural.txt)
        return "Successfully filled 1 block(s)"


class TestSettle(Base):
    """T7 part 4, without a server: the RCON commands are recorded, the two reads are given."""

    def settle(self, after_edit=None):
        tpls = templates()
        zp = make_pack(self.td / "s.zip", tpls)
        w = write_world(self.td / "s", tpls, copy_pieces())
        w2 = write_world(self.td / "s2", tpls, copy_pieces(), edit=after_edit)
        pk = CR.Pack(zp)
        copy = CR.saved_copies(pk, SID, w)[0]
        res, f = CR.judge_copy(pk, SID, copy, w, opts(), natural=True)
        self.assertEqual(f, [])
        worlds = iter((w, w2))
        srv = FakeServer()
        out, fails = CR.settle_run(srv, pk, SID, "minecraft:overworld", w, res, opts(),
                                   read=lambda _d, *box: read_box(next(worlds), *box), wait=lambda s: None)
        return out, fails, srv.cmds

    def test_nothing_changes_passes_and_every_poke_is_undone(self):
        out, fails, cmds = self.settle()
        self.assertEqual(fails, [])
        self.assertEqual(out["redstone_and_fluid_cells"], 1)         # the shell's lava
        self.assertEqual(out["air_cells_poked"], 1)                  # its one air neighbour: above
        # random ticks off and saved before the first read (verify d: growth in the window is not an update's doing)
        self.assertEqual(cmds[:2], ["gamerule random_tick_speed 0", "save-all flush"])
        self.assertEqual(out["random_ticks"], "Game rule random_tick_speed is now set to 0")
        self.assertEqual(cmds[2:4], ["fill 10 12 10 10 12 10 minecraft:stone replace minecraft:air",
                                     "fill 10 12 10 10 12 10 minecraft:air replace minecraft:stone"])
        self.assertEqual(cmds[-1], "save-all flush")

    def test_random_ticks_not_off_refuses(self):
        srv = FakeServer()
        srv.rcon = lambda c: "Unknown or incomplete command, see below for error"
        tpls = templates()
        zp = make_pack(self.td / "s.zip", tpls)
        w = write_world(self.td / "s", tpls, copy_pieces())
        pk = CR.Pack(zp)
        res, _ = CR.judge_copy(pk, SID, CR.saved_copies(pk, SID, w)[0], w, opts(), natural=True)
        with self.assertRaises(CR.Fail):
            CR.settle_run(srv, pk, SID, "minecraft:overworld", w, res, opts(), wait=lambda s: None)

    def test_a_block_that_moved_fails(self):
        def flowed(b, _):
            b[(10, 11, 10)] = "minecraft:air"                        # the lava ran off after the update
        out, fails, _ = self.settle(flowed)
        self.assertEqual(out["changed"], 1)
        self.assertIn("blocks changed after a neighbour update", fails[0])


class TestBuriedParts(unittest.TestCase):
    """a redstone part with no poked air beside it is re-placed, or fails as unpoked."""
    NAMES = ["minecraft:air", "minecraft:stone", "minecraft:redstone_wire[east=side,north=none,power=0,south=none,west=side]",
             "minecraft:iron_door[facing=north,half=lower,hinge=left,open=false,powered=false]"]

    def test_buried_wire_is_replaced_a_buried_door_is_unpoked_a_wire_by_poked_air_is_neither(self):
        W = np.ones((5, 3, 5), np.int64)                              # stone
        W[1, 1, 1] = 2                                                 # a wire walled in
        W[3, 1, 3] = 3                                                 # a door walled in
        W[3, 1, 1] = 2                                                 # a wire with air above
        W[3, 2, 1] = 0
        red = np.isin(W, [2, 3])
        poke = W == 0
        rep, unp = CR.buried_parts(red, poke, W, self.NAMES)
        self.assertEqual([c for c, _ in rep], [(1, 1, 1)])
        self.assertEqual(rep[0][1], self.NAMES[2])                     # re-placed with its exact state
        self.assertEqual([c for c, _ in unp], [(3, 1, 3)])


class TestSidesScoring(unittest.TestCase):
    """score_copy leaves a fence side to T6 only where T6 judges it (a written neighbour); a side
    toward an unwritten cell must match the template exactly."""
    FENCE = "minecraft:nether_brick_fence[east=false,north=false,south=false,waterlogged=false,west=false]"

    def run_(self, world_state):
        ex = CR.Expect(pack=None)
        exp = np.full((3, 1, 3), -2, np.int32)                       # only the fence and its east neighbour written
        exp[1, 0, 1] = ex.aid(self.FENCE, [], "k", 0)
        exp[2, 0, 1] = ex.aid("minecraft:air", [], "k", 0)
        names = ["minecraft:air", world_state]
        W = np.zeros((3, 1, 3), np.int64)
        W[1, 0, 1] = 1
        rep = CR.score_copy(ex, exp, W, names, (0, 0, 0))[0]
        return rep["cells"] - rep["matched"], rep["sides_left_to_t6"]

    def test_a_side_toward_a_written_cell_is_left_to_t6(self):
        self.assertEqual(self.run_(self.FENCE.replace("east=false", "east=true")), (0, 1))

    def test_a_side_toward_an_unwritten_cell_is_a_miss(self):
        self.assertEqual(self.run_(self.FENCE.replace("north=false", "north=true")), (1, 0))


class TestSwapCells(unittest.TestCase):
    """a part that cannot be re-placed is updated through a plain neighbour, shared where it can be."""
    NAMES = ["minecraft:air", "minecraft:polished_blackstone_bricks", "minecraft:dispenser[facing=up,triggered=false]",
             "minecraft:chest[facing=north,type=single,waterlogged=false]", "minecraft:stone"]

    def test_a_dispenser_swaps_a_plain_neighbour_and_one_with_none_is_stuck(self):
        W = np.ones((5, 3, 5), np.int64)                              # bricks
        W[1, 1, 1] = 2                                                 # a dispenser
        W[2, 1, 1] = 2                                                 # its neighbour: shares the swap or finds its own
        parts = [((1, 1, 1), self.NAMES[2]), ((2, 1, 1), self.NAMES[2])]
        swap, stuck = CR.swap_cells(parts, W, self.NAMES, "minecraft:stone")
        self.assertEqual(stuck, [])
        self.assertTrue(all(st == self.NAMES[1] for _, st in swap))
        W2 = np.full((3, 3, 3), 3, np.int64)                           # chests all round: never swapped
        W2[1, 1, 1] = 2
        swap, stuck = CR.swap_cells([((1, 1, 1), self.NAMES[2])], W2, self.NAMES, "minecraft:stone")
        self.assertEqual((swap, len(stuck)), ([], 1))


class TestIntrusions(unittest.TestCase):
    """intrusions(): world fluid is excused only when everything FEEDING the filled cells (upstream of them: up or
    sideways) - a source, or a cell on the read box's face where the stream comes in - is a world cell higher than
    every filled cell (verify e: a fall through a cap ran on into the sea, and the whole body was judged
    as the sea's; fix probe: a fall from above the box had no source in it). A 3 x 14 x 5 box, the room at x 1, z 2."""
    NAMES = ["minecraft:air", "minecraft:lava[level=8]", "minecraft:lava[level=0]", "minecraft:lava[level=1]"]

    def grid(self):
        ex = CR.Expect(pack=None)
        W = np.zeros((3, 14, 5), np.int64)
        exp = np.full(W.shape, -2, np.int32)
        exp[1, 6:9, 2] = ex.aid("minecraft:air", [], "k", 0)          # the castle's air: y 6..8
        return ex, W, exp

    def excused(self, ex, W, exp):
        m, rep = CR.intrusions(ex, exp, W, self.NAMES, (0, 0, 0))
        return int(m.sum()), rep

    def test_a_fall_that_runs_on_into_the_sea_is_a_fall(self):
        ex, W, exp = self.grid()
        W[:, 0, :] = 2                                                # the sea's sources at y 0
        W[1, 1:12, 2] = 1                                             # the fall, through the castle and on down
        W[1, 12, 2] = 2                                               # its world source, above the castle
        n, rep = self.excused(ex, W, exp)
        self.assertEqual((n, rep["fluid_bodies"]), (3, 1))
        self.assertEqual(rep["sample"][0]["sources"], [[1, 12, 2]])

    def test_a_fall_from_above_the_read_box_is_a_fall(self):
        ex, W, exp = self.grid()
        W[1, 6:14, 2] = 1                                             # falling from the box's top face: no source seen
        n, rep = self.excused(ex, W, exp)
        self.assertEqual(n, 3)
        self.assertEqual(rep["sample"][0]["sources"], [[1, 13, 2]])

    def test_a_castle_source_is_never_excused(self):
        ex, W, exp = self.grid()
        W[1, 6:12, 2] = 1
        W[1, 12, 2] = 2
        exp[1, 12, 2] = ex.aid("minecraft:lava[level=0]", [], "k", 0)    # the castle wrote that source
        self.assertEqual(self.excused(ex, W, exp)[0], 0)

    def test_a_source_beside_the_room_is_a_leak(self):
        ex, W, exp = self.grid()
        W[1, 7, 1] = 2                                                # level with the castle air
        W[1, 7, 2] = 3
        W[1, 6, 2] = 1
        self.assertEqual(self.excused(ex, W, exp)[0], 0)

    def test_a_flow_in_through_the_box_side_level_with_the_room_is_a_leak(self):
        ex, W, exp = self.grid()
        W[1, 7, 0:3] = 3                                              # from the z 0 face, level with the room
        W[1, 6, 2] = 1
        self.assertEqual(self.excused(ex, W, exp)[0], 0)

    def test_a_vine_grown_in_from_the_world_is_excused_one_rooted_in_the_room_is_not(self):
        names = ["minecraft:air", "minecraft:weeping_vines_plant", "minecraft:weeping_vines[age=24]"]
        ex, W, exp = self.grid()
        W[1, 7:11, 2] = 1                                             # the stem, from the world's y 9..10 down
        W[1, 6, 2] = 2                                                # its tip, in the room's air
        m, rep = CR.intrusions(ex, exp, W, names, (0, 0, 0))
        self.assertEqual((int(m.sum()), rep["vine_cells"]), (3, 3))
        W[1, 9:11, 2] = 0                                             # no stem outside the room: not the world's
        m, rep = CR.intrusions(ex, exp, W, names, (0, 0, 0))
        self.assertEqual((int(m.sum()), rep["vine_cells"]), (0, 0))

    def test_a_fall_into_a_cell_that_should_be_solid_is_never_excused(self):
        """lava cannot push a written block out; lava there means the block was never written."""
        ex, W, exp = self.grid()
        exp[1, 6:9, 2] = ex.aid("minecraft:polished_blackstone_bricks", [], "k", 0)   # a wall, not air
        W[1, 6:12, 2] = 1
        W[1, 12, 2] = 2
        n, rep = self.excused(ex, W, exp)
        self.assertEqual((n, rep["fluid_in_solid_cells"]), (0, 3))

    def test_a_lever_washed_out_by_a_world_fall_is_not_excused(self):
        """lava destroys a lever, wire or plate; only cells the template leaves AIR are excused."""
        ex, W, exp = self.grid()
        exp[1, 6, 2] = ex.aid("minecraft:lever[face=floor,facing=north,powered=false]", [], "k", 0)
        W[1, 6:12, 2] = 1
        W[1, 12, 2] = 2
        n, rep = self.excused(ex, W, exp)
        self.assertEqual(n, 2)                                         # the two air cells above it only

    def test_two_falls_that_meet_below_are_judged_one_at_a_time(self):
        """prep (verify e, copy [90, 0]): the lower fall's source (y 10) sits below the other fall's top filled
        cell (y 11); judged as one body every cell was refused, judged per cluster both are falls."""
        ex, W, exp = self.grid()
        exp[1, 6:12, 1] = ex.aid("minecraft:air", [], "k", 0)            # castle air at z 1, y 6..11
        exp[1, 6:9, 3] = ex.aid("minecraft:air", [], "k", 0)             # and at z 3, y 6..8 (off the box faces)
        W[1, 1:12, 1] = 1
        W[1, 12, 1] = 2                                                  # fall A's source, y 12
        W[1, 1:10, 3] = 1
        W[1, 10, 3] = 2                                                  # fall B's source, y 10
        W[1, 1, 1:4] = 1                                                 # they meet in the lava below
        n, rep = self.excused(ex, W, exp)
        self.assertEqual((n, rep["fluid_bodies"]), (9, 2))

    def test_gravel_in_the_castles_lava_is_a_fall_gravel_in_its_wall_is_not(self):
        names = ["minecraft:air", "minecraft:gravel"]
        ex, W, exp = self.grid()
        exp[1, 5, 2] = ex.aid("minecraft:lava[level=0]", [], "k", 0)    # the lake under the room's air
        W[1, 5, 2] = 1
        m, rep = CR.intrusions(ex, exp, W, names, (0, 0, 0))
        self.assertEqual(rep["falling_cells"], 1)
        exp[1, 5, 2] = ex.aid("minecraft:polished_blackstone_bricks", [], "k", 0)
        m, rep = CR.intrusions(ex, exp, W, names, (0, 0, 0))
        self.assertEqual(rep["falling_cells"], 0)

    def test_gravel_in_a_waterlogged_blocks_cell_is_not_a_fall(self):
        names = ["minecraft:air", "minecraft:gravel"]
        ex, W, exp = self.grid()
        exp[1, 5, 2] = ex.aid("minecraft:polished_blackstone_slab[type=bottom,waterlogged=true]", [], "k", 0)
        W[1, 5, 2] = 1
        m, rep = CR.intrusions(ex, exp, W, names, (0, 0, 0))
        self.assertEqual(rep["falling_cells"], 0)

    def test_gravel_under_a_written_roof_is_not_a_fall(self):
        names = ["minecraft:air", "minecraft:gravel", "minecraft:polished_blackstone_bricks"]
        ex, W, exp = self.grid()
        W[1, 6, 2] = 1                                                   # gravel on the room's floor
        m, rep = CR.intrusions(ex, exp, W, names, (0, 0, 0))
        self.assertEqual(rep["falling_cells"], 1)                        # open column above: it fell in
        exp[1, 9, 2] = ex.aid("minecraft:polished_blackstone_bricks", [], "k", 0)
        W[1, 9, 2] = 2                                                   # the castle roofs the room
        m, rep = CR.intrusions(ex, exp, W, names, (0, 0, 0))
        self.assertEqual(rep["falling_cells"], 0)

    def test_a_refused_cluster_names_its_feeders(self):
        """chunk 108's shape, a world source level with the top of the filled cells. It stays refused, and the
        report says which feeder refused it, where, and that no piece wrote it."""
        ex, W, exp = self.grid()
        W[1, 6:9, 2] = 3
        W[1, 8, 3] = 2                                                # the source beside the top filled cell
        n, rep = self.excused(ex, W, exp)
        self.assertEqual(n, 0)
        (q,) = rep["refused"]
        self.assertEqual((q["cells"], q["y"]), (3, [6, 8]))
        self.assertIn("at or below", q["why"])
        self.assertEqual(q["feeders"], [{"at": [1, 8, 3], "written": False}])

    def test_a_refused_cluster_says_when_a_piece_wrote_its_feeder(self):
        ex, W, exp = self.grid()
        W[1, 6:12, 2] = 1
        W[1, 12, 2] = 2
        exp[1, 12, 2] = ex.aid("minecraft:lava[level=0]", [], "k", 0)
        n, rep = self.excused(ex, W, exp)
        self.assertEqual(n, 0)
        self.assertEqual(rep["refused"][0]["why"], "a feeder a piece wrote")
        self.assertTrue(rep["refused"][0]["feeders"][0]["written"])

    def test_a_fall_refuses_nothing(self):
        ex, W, exp = self.grid()
        W[1, 6:12, 2] = 1
        W[1, 12, 2] = 2
        n, rep = self.excused(ex, W, exp)
        self.assertEqual((n, rep["refused"]), (3, []))

    def test_the_world_is_kept_on_a_fail_and_only_then(self):
        """the next boot wipes the run folder. NEGATIVE: no failure, nothing is copied."""
        import argparse
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            run = Path(td) / "run"
            (run / "world" / "region").mkdir(parents=True)
            (run / "world" / "region" / "r.0.0.mca").write_bytes(b"x")
            o = argparse.Namespace(keep_world=str(Path(td) / "kept"))
            rep = {}
            with mock.patch.object(CR.test_server, "RUN", run):
                self.assertIsNone(CR.keep_world_on_fail([], o, rep, "t"))
                self.assertFalse((Path(td) / "kept").exists())
                dst = CR.keep_world_on_fail(["a copy failed"], o, rep, "t")
            self.assertEqual((dst / "region" / "r.0.0.mca").read_bytes(), b"x")
            self.assertEqual(rep["kept_world"], str(dst))

    def test_the_sea_through_a_hole_is_not_excused(self):
        ex, W, exp = self.grid()
        W[1, 0:9, 1] = 2                                              # the sea beside the castle, up to y 8
        W[1, 6:9, 2] = 3
        W[1, 9:12, 2] = 1                                             # and a fall from above into the same cells
        W[1, 12, 2] = 2
        self.assertEqual(self.excused(ex, W, exp)[0], 0)


class TestVarietyAndRotation(Base):
    """the retired an earlier version world tests were the only ones asserting the variety report
    and rotation_deg. Rotation of a REAL rotated copy needs a game-made world: one is made ad
    hoc when the read-back changes ("make a new world if needed when needed")."""

    def test_variety_counts_each_slot_variant_across_copies(self):
        a = {"blueprint": "t:shell", "variants": {"t:rooms": ["t:room_a"]}, "themes": {"alias_entry_0": {"groups": [0]}}}
        b = {"blueprint": "t:shell", "variants": {"t:rooms": ["t:room_b"]}, "themes": {"alias_entry_0": {"groups": [1]}}}
        v = CR.variety([a, b, dict(a)])
        self.assertEqual(v["copies"], 3)
        self.assertEqual(v["distinct_copies"], 2)                  # two copies alike count once
        self.assertEqual(v["per_kind"]["t:rooms"], {"distinct": 2, "seen": {"t:room_a": 2, "t:room_b": 1}})
        self.assertEqual(v["blueprints"], {"t:shell": 3})
        self.assertEqual(sorted(v["themes"].values()), [1, 2])     # both themes, counted per copy
        self.assertEqual(CR.variety([a])["per_kind"]["t:rooms"]["distinct"], 1)   # NEGATIVE: one variant is one

    def test_the_report_carries_variety_and_each_copy_its_rotation(self):
        zp, w, _ = self.world("vr")
        code, text, rep = self.readback(zp, w)
        self.assertEqual(code, 0, text)
        self.assertEqual(rep["read"]["copies"][0]["rotation_deg"], 0)
        self.assertEqual(rep["read"]["variety"]["per_kind"]["t:rooms"]["seen"], {"t:room_a": 1})
        zp, w, _ = self.world("vr_placed", saved=False)             # the rebuild path reports a rotation too
        code, text, rep = self.readback(zp, w, "--placed", "3,5")
        self.assertEqual(code, 0, text)
        self.assertEqual(rep["read"]["copies"][0]["rotation_deg"], 0)


class TestIntrusionClusters(unittest.TestCase):
    """prep (verify e): two falls that meet in the lava below them are judged one cluster at a time."""

    def test_clusters_split_and_join(self):
        a = {(0, 0, 0), (0, 1, 0), (0, 2, 0)}
        b = {(5, 0, 0), (5, 1, 0)}
        parts = sorted(sorted(p) for p in CR._clusters(a | b))
        self.assertEqual(parts, [sorted(a), sorted(b)])
        self.assertEqual(len(CR._clusters(a | b | {(1, 0, 0), (2, 0, 0), (3, 0, 0), (4, 0, 0)})), 1)
        self.assertEqual(CR._clusters(set()), [])


if __name__ == "__main__":
    unittest.main()
