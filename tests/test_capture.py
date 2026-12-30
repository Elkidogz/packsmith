"""Tests for capture_build, jigsaw_new --from-capture, jigsaw_capture and the offline parts of
capture_readback. Stdlib unittest + numpy; offline (no server).

The worlds here are tiny synthetic Anvil regions written with the vendored nbt module, so every case (a corner-joined
cap, a clipped box, a lava cell on the edge, a chest with items, two DataVersions) is built on purpose. The in-game
proof is capture_readback.py on 26.3 servers.
"""
import ast
import gzip
import hashlib
import io
import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
VENDOR = SCRIPTS / "vendor"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(VENDOR))

import _config  # noqa: E402
import capture_build  # noqa: E402
import capture_readback  # noqa: E402
import jigsaw_capture as JC  # noqa: E402
import jigsaw_new  # noqa: E402
import structure_writer as SW  # noqa: E402
import test_server  # noqa: E402
from anvil import nbt, states  # noqa: E402
from anvil.read_box import rotate_state  # noqa: E402

REPORT = _config.path("vanilla_reports", "26.3")
REPORT = REPORT / "reports" / "blocks.json" if REPORT else None


def run(fn, *argv):
    buf = io.StringIO()
    try:
        with redirect_stdout(buf), redirect_stderr(buf):
            code = fn(list(argv))
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
        buf.write(str(e))
    return code, buf.getvalue()


# ---------------------------------------------------------------- a minimal Anvil writer (tests only)
def S(v):
    return (8, v)


def comp(d):
    return (10, d)


def state_tag(s):
    name, props = JC.parse_state(s)
    d = {"Name": S(name)}
    if props:
        d["Properties"] = comp({k: S(v) for k, v in props.items()})
    return d


def section(sy, cells):
    """cells: {(x, y, z) local 0..15: state}; the rest is air."""
    pal = ["minecraft:air"] + sorted(set(cells.values()) - {"minecraft:air"})
    idx = {s: i for i, s in enumerate(pal)}
    st = {"palette": (9, (10, [state_tag(s) for s in pal]))}
    if len(pal) > 1:
        bits = max(4, math.ceil(math.log2(len(pal))))
        per = 64 // bits
        words = [0] * (-(-4096 // per))
        for (x, y, z), s in cells.items():
            i = (y * 16 + z) * 16 + x
            words[i // per] |= idx[s] << ((i % per) * bits)
        st["data"] = (12, [w - (1 << 64) if w >= 1 << 63 else w for w in words])
    return comp({"Y": (1, sy), "block_states": comp(st)})


def chunk_root(cx, cz, blocks, bes=(), dv=4903):
    secs = {}
    for (x, y, z), s in blocks.items():
        if x >> 4 == cx and z >> 4 == cz:
            secs.setdefault(y >> 4, {})[(x & 15, y & 15, z & 15)] = s
    sections = [section(sy, c)[1] for sy, c in sorted(secs.items())]
    be = [b for b in bes if b["x"][1] >> 4 == cx and b["z"][1] >> 4 == cz]
    return {"DataVersion": (3, dv), "xPos": (3, cx), "zPos": (3, cz), "sections": (9, (10, sections)),
            "block_entities": (9, (10 if be else 0, be))}


def mca(chunks):
    loc, body, sector = bytearray(8192), bytearray(), 2
    for (cx, cz), root in chunks.items():
        raw = gzip.decompress(nbt.dump("", (10, root)))
        data = zlib.compress(raw)
        payload = struct.pack(">i", len(data) + 1) + bytes([2]) + data
        n = -(-len(payload) // 4096)
        payload += bytes(n * 4096 - len(payload))
        i = 4 * ((cx & 31) + (cz & 31) * 32)
        loc[i:i + 3] = sector.to_bytes(3, "big")
        loc[i + 3] = n
        body += payload
        sector += n
    return bytes(loc + body)


def write_world(root, blocks, bes=(), dvs=None, entities=()):
    (root / "region").mkdir(parents=True)
    dvs = dvs or {}
    chunks = {(cx, cz): chunk_root(cx, cz, blocks, bes, dvs.get((cx, cz), 4903)) for cx in (0, 1) for cz in (0, 1)}
    (root / "region" / "r.0.0.mca").write_bytes(mca(chunks))
    if entities:
        (root / "entities").mkdir()
        ents = {}
        for e in entities:
            ents.setdefault((int(e["Pos"][1][1][0]) >> 4, int(e["Pos"][1][1][2]) >> 4), []).append(e)
        (root / "entities" / "r.0.0.mca").write_bytes(mca({k: {"Entities": (9, (10, v))} for k, v in ents.items()}))


def ground():
    b = {}
    for x in range(32):
        for z in range(32):
            b[(x, 0, z)] = "minecraft:bedrock"
            b[(x, 1, z)] = "minecraft:dirt"
            b[(x, 2, z)] = "minecraft:grass_block[snowy=false]"
    return b


def keep_world(extra=False):
    """A hollow stone-brick keep x 8..15, y 2..8, z 8..15 (its floor replaces the grass), a cap joined ONLY by a corner
    at (16, 9, 16), lava in the floor at (12, 2, 12) over dirt, lava in the west wall at (8, 5, 11), a chest with
    items, a loose block 6 away, and a strider."""
    b = ground()
    for x in range(8, 16):
        for y in range(2, 9):
            for z in range(8, 16):
                if x in (8, 15) or z in (8, 15) or y in (2, 8):
                    b[(x, y, z)] = "minecraft:stone_bricks"
                else:
                    b[(x, y, z)] = "minecraft:air"
    b[(16, 9, 16)] = "minecraft:red_nether_bricks"                     # corner-joined to (15, 8, 15) only
    b[(12, 2, 12)] = "minecraft:lava[level=0]"
    b[(8, 5, 11)] = "minecraft:lava[level=0]"
    b[(10, 3, 10)] = "minecraft:chest[facing=north,type=single,waterlogged=false]"
    b[(22, 3, 22)] = "minecraft:cobblestone"                            # a separate cluster, 6 from the keep
    if extra:   # /A6: a block floating in the keep's own air, a structure void, a barrier
        b[(12, 5, 12)] = "minecraft:glowstone"                         # touches nothing: its own cluster, inside
        b[(13, 3, 13)] = "minecraft:structure_void"                    # on the floor: would join the build if solid
        b[(11, 3, 13)] = "minecraft:barrier"
    chest = {"x": (3, 10), "y": (3, 3), "z": (3, 10), "id": S("minecraft:chest"), "keepPacked": (1, 0),
             "Items": (9, (10, [{"Slot": (1, 0), "id": S("minecraft:diamond"), "count": (3, 3)},
                                {"Slot": (1, 5), "id": S("minecraft:stick"), "count": (3, 2)}]))}
    strider = {"id": S("minecraft:strider"), "Pos": (9, (6, [12.5, 3.0, 12.5]))}
    return b, [chest], [strider]


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dpk_r4_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def world(self, blocks, bes=(), dvs=None, entities=()):
        w = self.tmp / "world"
        write_world(w, blocks, bes, dvs, entities)
        return w

    def capture(self, w, *extra, box=(2, 0, 2, 29, 20, 29), out="cap"):
        return run(capture_build.main, "--world", str(w), "--box", *map(str, box), "--out", str(self.tmp / out), *extra)


class TestCapture(Temp):
    def test_capture_keeps_a_corner_joined_cap_and_records_everything(self):
        b, bes, ents = keep_world()
        code, out = self.capture(self.world(b, bes, entities=ents))
        self.assertEqual(code, 0, out)
        cap = JC.load_capture(self.tmp / "cap")
        info = cap["info"]
        self.assertEqual(info["origin"], [8, 2, 8])
        self.assertEqual(info["size"], [9, 8, 9])                     # x 8..16, y 2..9 (the cap), z 8..16
        self.assertTrue(cap["mask"][8, 7, 8], "the corner-joined cap at (16, 9, 16) is part of the build (26-conn)")
        self.assertEqual(info["data_version"], 4903)
        self.assertEqual(info["palette_keys"], ["Name", "Properties"])
        self.assertEqual(info["pad_y"], 2)
        self.assertEqual(cap["ids"].dtype, np.uint16)
        near = info["clusters"]["near"]
        self.assertEqual([(c["blocks"], c["top"][0][0]) for c in near], [(1, "minecraft:cobblestone")])
        self.assertEqual(info["entities_summary"], {"minecraft:strider": 1})   # listed, not placed (condition 10)
        self.assertEqual(info["fluids"], {"minecraft:lava[level=0]": 2})
        # the keep's enclosed air less the chest, and the 6 air cells roofed by the cap in its column
        self.assertEqual(int(cap["air"].sum()), 6 * 5 * 6 - 1 + 6)
        self.assertTrue((self.tmp / "cap" / "front.png").is_file() and (self.tmp / "cap" / "top.png").is_file())

    def test_six_connectivity_would_have_dropped_the_cap(self):
        """The defect condition 1 fixes, shown on the same world: the cap is its own 6-connected cluster."""
        b, _, _ = keep_world()
        solid = np.zeros((20, 12, 20), bool)
        for (x, y, z), s in b.items():
            if 0 <= x < 20 and y < 12 and 0 <= z < 20 and JC.parse_state(s)[0] not in (
                    "minecraft:air", "minecraft:bedrock", "minecraft:dirt", "minecraft:grass_block"):
                solid[x, y, z] = True
        _, s6 = capture_build.label(solid, capture_build.C6)
        _, s26 = capture_build.label(solid, capture_build.C26)
        self.assertEqual(len(s6) - len(s26), 1)

    def test_clipped_box_refused_before_writing(self):
        b, bes, _ = keep_world()
        code, out = self.capture(self.world(b, bes), box=(2, 0, 2, 12, 20, 29))
        self.assertEqual(code, 1, out)
        self.assertIn("it was clipped", out)
        self.assertIn("east x1", out)
        self.assertFalse((self.tmp / "cap").exists())

    def test_two_dataversions_refused(self):
        b, bes, _ = keep_world()
        code, out = self.capture(self.world(b, bes, dvs={(1, 1): 5023}))
        self.assertEqual(code, 1, out)
        self.assertIn("more than one DataVersion", out)

    def test_block_entities_stripped_typed_and_items_counted(self):
        b, bes, _ = keep_world()
        w = self.world(b, bes)
        code, out = self.capture(w)
        self.assertEqual(code, 0, out)
        be = json.loads((self.tmp / "cap" / "block_entities.json").read_text(encoding="utf-8"))
        self.assertEqual(len(be), 1)
        self.assertEqual(be[0]["pos"], [2, 1, 2])
        self.assertEqual(set(be[0]["nbt"]), {"id"})                   # x, y, z, keepPacked and Items stripped
        self.assertEqual(json.loads((self.tmp / "cap" / "capture.json").read_text(encoding="utf-8"))["items_stripped"], 5)
        code, out = self.capture(w, "--keep-items", out="cap2")
        self.assertEqual(code, 0, out)
        be = json.loads((self.tmp / "cap2" / "block_entities.json").read_text(encoding="utf-8"))
        items = be[0]["nbt"]["Items"]
        self.assertEqual(items[0], 9)
        self.assertEqual(items[1][0], 10)
        self.assertEqual(items[1][1][0]["Slot"], [1, 0])              # Slot stays a BYTE
        code, out = self.capture(w, "--loot-table", "minecraft:chest=packsmith:nether/castle", out="cap3")
        self.assertEqual(code, 0, out)
        be = json.loads((self.tmp / "cap3" / "block_entities.json").read_text(encoding="utf-8"))
        self.assertEqual(be[0]["nbt"]["LootTable"], [8, "packsmith:nether/castle"])
        self.assertNotIn("Items", be[0]["nbt"])
        code, out = self.capture(w, "--keep-items", "--loot-table", "minecraft:chest=packsmith:x", out="cap4")
        self.assertEqual(code, 1, out)
        self.assertIn("never both", out)

    def test_narrow_tag_type_refused(self):
        b, bes, _ = keep_world()
        bes[0]["LootTableSeed"] = (4, 12345)                          # a long: the writer would turn it into an int
        code, out = self.capture(self.world(b, bes))
        self.assertEqual(code, 1, out)
        self.assertIn("LootTableSeed (long)", out)

    def test_more_than_255_states_stay_uint16(self):
        b = ground()
        sides = ("none", "side", "up")
        wires = [f"minecraft:redstone_wire[east={e},north={n},power={p},south={s},west=none]"
                 for p in range(16) for e in sides for n in sides for s in sides][:300]
        for i, s in enumerate(wires):
            b[(3 + i % 10, 3 + (i // 100), 3 + (i // 10) % 10)] = s
        code, out = self.capture(self.world(b), box=(0, 0, 0, 15, 15, 15))
        self.assertEqual(code, 0, out)
        cap = JC.load_capture(self.tmp / "cap")
        self.assertEqual(cap["ids"].dtype, np.uint16)
        self.assertGreater(int(cap["ids"].max()), 255)
        self.assertEqual(cap["info"]["build_states"], 300)
        pal = SW.Palette()
        B, _, _ = JC.build_model(cap, pal)
        self.assertEqual(B.dtype, np.uint16)
        self.assertGreaterEqual(len(np.unique(B[B > SW.AIR])), 300)


class TestModel(Temp):
    def keep(self, *extra):
        b, bes, ents = keep_world()
        code, out = self.capture(self.world(b, bes, entities=ents), *extra)
        self.assertEqual(code, 0, out)
        return JC.load_capture(self.tmp / "cap")

    def test_air_envelope_and_containment(self):
        cap = self.keep("--keep-items")
        pal = SW.Palette()
        B, be, meta = JC.build_model(cap, pal)
        d = meta["capture_to_model"]
        self.assertEqual(d, [1, 1, 1])                # grew one west (edge lava, skin), one down (lava), one north (skin)
        C = pal.state("minecraft:polished_blackstone_bricks")
        under = (12 - 8 + d[0], 2 - 2 + d[1] - 1, 12 - 8 + d[2])
        self.assertEqual(B[under], C, "the cell under the floor lava is contained")
        west = (8 - 8 + d[0] - 1, 5 - 2 + d[1], 11 - 8 + d[2])
        self.assertEqual(B[west], C, "the cell west of the edge lava is contained")
        self.assertEqual(len(meta["contained_cells"]), 2)
        # air: the keep's interior, and every empty cell of the capture box above the pad (the pocket)
        self.assertEqual(B[11 - 8 + d[0], 5 - 2 + d[1], 11 - 8 + d[2]], SW.AIR)
        self.assertEqual(B[16 - 8 + d[0], 4 - 2 + d[1], 9 - 8 + d[2]], SW.AIR)    # beside the keep, above the pad
        VOIDI = pal.state("minecraft:structure_void")
        self.assertEqual(B[16 - 8 + d[0], 0 + d[1], 9 - 8 + d[2]], VOIDI)  # at the pad under pocket air: the skin
        self.assertEqual(B[12 - 8 + d[0], 1 - 2 + d[1], 13 - 8 + d[2]], SW.OMIT)  # under the floor: terrain decides
        # the skin wraps every air cell: no AIR cell has an OMIT neighbour
        isair = B == SW.AIR
        om = B == SW.OMIT
        for ax in range(3):
            for sh in (1, -1):
                nb = np.roll(om, sh, axis=ax)
                edge = [slice(None)] * 3
                edge[ax] = 0 if sh == 1 else -1
                nb[tuple(edge)] = False
                self.assertFalse((isair & nb).any(), f"air beside OMIT along axis {ax}")
        self.assertEqual(meta["skin_cells"], int((B == VOIDI).sum()))
        self.assertFalse((B[cap["mask"].nonzero()[0] + d[0], cap["mask"].nonzero()[1] + d[1],
                            cap["mask"].nonzero()[2] + d[2]] == VOIDI).any(), "a build cell is never skin")
        # block-entity keys shift with the added layers (condition 9)
        self.assertEqual(list(be), [(2 + d[0], 1 + d[1], 2 + d[2])])
        self.assertIsInstance(be[(3, 2, 3)]["Items"][0]["Slot"], SW.Byte)

    def test_template_carries_the_byte_slot_and_the_capture_dataversion(self):
        cap_dir = self.tmp / "cap"
        self.keep("--keep-items")
        code, out = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / "gen"), "--from-capture", str(cap_dir))
        self.assertEqual(code, 0, out)
        gen = self.tmp / "gen" / "gen_toy_keep.py"
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(gen)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        tiles = list((self.tmp / "gen" / "pack" / "data" / "packsmith" / "structure" / "toy_keep").glob("*.nbt"))
        self.assertEqual(len(tiles), 1)
        _, root = nbt.load(tiles[0].read_bytes())
        t = root[1]
        self.assertEqual(t["DataVersion"], (3, 4903))                  # the capture's, not 26.3's 5023 (condition 3)
        self.assertIn("Name", t["palette"][1][1][0])                    # 26.2 palette keys
        chests = [blk for blk in t["blocks"][1][1] if "nbt" in blk and blk["nbt"][1].get("id") == (8, "minecraft:chest")]
        self.assertEqual(len(chests), 1)
        items = chests[0]["nbt"][1]["Items"][1]
        self.assertEqual(items[0], 10)
        self.assertEqual(items[1][0]["Slot"], (1, 0))                  # TAG_Byte in the template
        self.assertNotIn("x", chests[0]["nbt"][1])
        model = json.loads((self.tmp / "gen" / "model.json").read_text(encoding="utf-8"))
        self.assertEqual(model["data_version"], 4903)
        self.assertEqual(len(model["contained_cells"]), 2)

    def test_capture_newer_than_target_refused(self):
        self.keep()
        info = json.loads((self.tmp / "cap" / "capture.json").read_text(encoding="utf-8"))
        info["data_version"] = 9999
        (self.tmp / "cap" / "capture.json").write_text(json.dumps(info), encoding="utf-8")
        code, out = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / "gen"), "--from-capture",
                        str(self.tmp / "cap"))
        self.assertEqual(code, 1, out)
        self.assertIn("newer than 26.4", out)

    def test_nether_roof_refused(self):
        self.keep()
        code, out = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / "gen"), "--from-capture",
                        str(self.tmp / "cap"), "--nether", "--start-y", "120")
        self.assertEqual(code, 0, out)
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.tmp / "gen" / "gen_toy_keep.py")],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("the bedrock roof", r.stdout + r.stderr)


class TestJoins(unittest.TestCase):
    def grid(self):
        pal = SW.Palette()
        stone = pal.state("minecraft:stone")
        stairs = pal.state("minecraft:stone_stairs", facing="east", half="bottom", shape="straight", waterlogged="false")
        B = np.full((64, 8, 32), SW.OMIT, np.uint16)
        B[:, 0, :] = SW.AIR                                           # y=0 on the seam is air: tile_tree would fail
        B[28:36, 2, 10:20] = stairs                                   # y=2: a turning block on both sides
        B[28:36, 3, 10:20] = stone                                    # y=3: plain stone on both sides
        B[28:36, 5, 10:20] = stone
        return B, pal

    def test_joins_at_the_lowest_solid_y_not_on_turning_blocks_or_block_entities(self):
        B, pal = self.grid()
        with self.assertRaises(SystemExit):
            SW.tile_tree(B, 32, (0, 0), pal, "t:x")                    # the vendored y=0 join cannot do it
        blocked = {(31, 3, 15), (32, 3, 15)}
        jig, depth, tiles = JC.tile_tree_any_y(B, 32, (0, 0), pal, "t:x", blocked=blocked)
        self.assertEqual(tiles, [(0, 0), (1, 0)])
        self.assertEqual({k[1] for k in jig}, {3})
        self.assertFalse(blocked & set(jig))
        self.assertEqual(sorted(k[0] for k in jig), [31, 32])

    def test_unjoinable_seam_is_reported(self):
        B, pal = self.grid()
        B[28:36, 3, :] = SW.AIR
        B[28:36, 5, :] = pal.state("minecraft:lava", level="0")
        with self.assertRaises(SystemExit) as cm:
            JC.tile_tree_any_y(B, 32, (0, 0), pal, "t:x")
        self.assertIn("no joinable seam", str(cm.exception))

    def test_budget(self):
        self.assertEqual(JC.check_budget([(a, b) for a in range(3) for b in range(3)], 32, (1, 1), 128, 93), 48)
        with self.assertRaises(SystemExit):
            JC.check_budget([(0, 0), (9, 0)], 32, (0, 0), 128, 50)


class TestReadbackOffline(Temp):
    def test_score_finds_the_rotation_and_a_missing_cell(self):
        b, bes, _ = keep_world()
        code, out = self.capture(self.world(b, bes))
        self.assertEqual(code, 0, out)
        cap = JC.load_capture(self.tmp / "cap")
        pal = SW.Palette()
        B, _, meta = JC.build_model(cap, pal)
        ref = capture_readback.reference(cap)
        gen = {"capture_to_model": meta["capture_to_model"], "contained_cells": meta["contained_cells"],
               "contain": meta["contain"]}
        m, want, cls = capture_readback.model_cells(ref, gen)
        self.assertEqual(sorted(set(cls.tolist())), [0, 1, 2, 3])          # build, own air, containment, pocket
        # a "world" built from the MODEL turned once, inside a filler: the scorer must find rot 1 and match all
        rot, origin, root = 1, (40, 10, 40), (0, 0)
        names = ["minecraft:end_stone"] + [states.canonical_str(pal.string(i)) if i else "" for i in range(1, len(pal))]
        names = [("minecraft:end_stone" if n == "minecraft:structure_void" else n) for n in names]   # skin dropped
        W = np.zeros((90, 40, 90), np.int32)
        cells = np.argwhere(B != SW.OMIT)
        wx, wy, wz = capture_readback.to_world(cells, rot, origin, root)
        rotated = [names[0]] + [rotate_state(n, rot) if n else n for n in names[1:]]
        W[wx, wy, wz] = B[cells[:, 0], cells[:, 1], cells[:, 2]]
        res, ok, r, y0, _ = capture_readback.best_fit(W, rotated, (0, 0, 0), m, want, cls, ref["pal"], (40, 40),
                                                      (9, 10, 11), root)
        self.assertEqual((r, y0), (1, 10))
        self.assertEqual(res["matched"], res["cells"], res["top_misses"])
        # the negative: one build cell (the west wall at world 8, 4, 10) left out of the world -> exactly one miss
        d = meta["capture_to_model"]
        x, y, z = capture_readback.to_world(np.array([[0 + d[0], 2 + d[1], 2 + d[2]]]), rot, origin, root)
        W[x[0], y[0], z[0]] = 0
        res, *_ = capture_readback.best_fit(W, rotated, (0, 0, 0), m, want, cls, ref["pal"], (40, 40), (10,), root)
        self.assertEqual(res["cells"] - res["matched"], 1)
        self.assertEqual(res["build"].split("/")[1], str(int(res["build"].split("/")[0]) + 1))

    def test_block_entity_compare(self):
        """typed, path by path; the pot's sherds list -> map face by face is the only allowed change."""
        exp = {"id": [8, "minecraft:decorated_pot"], "sherds": [9, [8, ["a", "b", "c", "d"]]], "components": [10, {}]}
        face = lambda v: (10, {"id": (8, v)})    # noqa: E731
        same = {"id": (8, "minecraft:decorated_pot"), "x": (3, 1),
                "sherds": (10, {"back": face("a"), "left": face("b"), "right": face("c"), "front": face("d")})}
        f, n = capture_readback.compare_be(exp, same)
        self.assertEqual(f, [])
        self.assertTrue(any("face by face" in x for x in n))
        self.assertTrue(any("empty, omitted" in x for x in n))
        cases = {
            "lost": {"id": (8, "minecraft:decorated_pot")},
            "changed": dict(same, sherds=(10, {"back": face("z")})),
            "permuted": dict(same, sherds=(10, {"back": face("b"), "left": face("a"), "right": face("c"),
                                                "front": face("d")})),
        }
        for k, placed in cases.items():
            self.assertTrue(capture_readback.compare_be(exp, placed)[0], k)
        chest = {"id": [8, "minecraft:chest"]}
        ok_items = {"id": (8, "minecraft:chest"), "Items": (9, (0, []))}
        self.assertEqual(capture_readback.compare_be(chest, ok_items)[0], [])
        back = {"id": (8, "minecraft:chest"),
                "Items": (9, (10, [{"Slot": (1, 0), "id": (8, "minecraft:diamond"), "count": (3, 3)}]))}
        self.assertTrue(capture_readback.compare_be(chest, back)[0], "stripped items came back")
        self.assertTrue(capture_readback.compare_be(chest, dict(ok_items, Lock=(1, 0)))[0], "an unknown key added")
        sign = {"front_text": [10, {"messages": [9, [8, ["one", "two", "", ""]]], "color": [8, "black"]}]}
        rev = {"front_text": (10, {"messages": (9, (8, ["two", "one", "", ""])), "color": (8, "black")})}
        self.assertTrue(capture_readback.compare_be(sign, rev)[0], "sign lines reversed")
        swap = {"front_text": (10, {"messages": (9, (8, ["one", "two", "", ""])), "color": (8, "red")})}
        self.assertTrue(capture_readback.compare_be(sign, swap)[0], "sign colour changed")
        self.assertTrue(capture_readback.compare_be({"Lock": [1, 1]}, {"Lock": (3, 1)})[0], "byte retyped as int")
        self.assertEqual(capture_readback.compare_be({"Lock": [1, 1]}, {"Lock": (1, 1)})[0], [])

    def test_natural_verdict(self):
        """own air must stay air; build misses are foreign unless they are the capped ore signature."""
        inv = {0: "minecraft:netherrack", 1: "minecraft:air", 2: "minecraft:magma_block", 3: "minecraft:glowstone",
               4: "minecraft:spruce_door[facing=south]", 5: "minecraft:spruce_door[facing=west]"}
        def judge(exp, got, cls):           # noqa: E306
            exp, got, cls = np.array(exp), np.array(got), np.array(cls)
            w = (np.arange(len(exp)),) * 3
            return capture_readback.judge_natural(exp == got, cls, exp, got, inv, w)
        res, f = judge([0, 1, 1], [2, 1, 3], [0, 1, 3])                 # ore in the build; a feature in the pocket
        self.assertEqual(f, [])
        self.assertEqual(res["build_misses_ore_signature"], 1)
        self.assertEqual(res["pocket_intrusions"], [("minecraft:glowstone", 1)])
        res, f = judge([1], [3], [1])                                     # a feature in the build's own air
        self.assertTrue(f)
        inv[6] = "minecraft:brown_mushroom"
        inv[7] = "minecraft:red_mushroom"
        cap = capture_readback.VEG_CAP
        res, f = judge([1] * cap, [6, 7] * (cap // 2), [1] * cap)          # mushrooms in own air, at the cap: allowed
        self.assertEqual(f, [], f)
        self.assertEqual(sum(n for _, n in res["own_air_vegetation_signature"]), cap)
        res, f = judge([1] * (cap + 1), [6] * (cap + 1), [1] * (cap + 1))  # one over the cap
        self.assertTrue(f)
        res, f = judge([1, 1], [6, 3], [1, 1])                             # a mushroom and a glowstone: the glowstone FAILS
        self.assertTrue(f)
        self.assertEqual(res["own_air_intrusions"], [("minecraft:glowstone", 1)])
        res, f = judge([4], [5], [0])                                     # a door turned: foreign
        self.assertTrue(f)
        self.assertEqual(res["build_misses"][0]["want"], "minecraft:spruce_door[facing=south]")
        n = capture_readback.ORE_CAP + 1
        res, f = judge([0] * n, [2] * n, [0] * n)                         # over the cap
        self.assertTrue(f)

    def test_test_server_flat_layers_default_unchanged(self):
        base = test_server.properties("p.zip")
        self.assertEqual(test_server.properties("p.zip", flat_layers=None), base)
        deep = test_server.properties("p.zip", flat_layers=[("minecraft:bedrock", 1), ("minecraft:end_stone", 99)])
        extra = [ln for ln in deep.splitlines() if ln not in base.splitlines()]
        self.assertEqual(len(extra), 1)
        self.assertTrue(extra[0].startswith("generator-settings="))
        self.assertEqual(json.loads(extra[0].split("=", 1)[1])["layers"][1], {"block": "minecraft:end_stone", "height": 99})
        with self.assertRaises(ValueError):
            test_server.properties("p.zip", structures=True, flat_layers=[("minecraft:stone", 1)])


class TestVendoredAnvil(unittest.TestCase):
    """The vendored save readers (scripts/vendor/anvil)."""
    def test_modified_utf8_strings_round_trip_byte_for_byte(self):
        def blob(*pairs):                                    # a root compound of string tags, raw bytes
            body = bytearray([10, 0, 0])
            for key, val in pairs:
                body += bytes([8]) + struct.pack(">H", len(key)) + key + struct.pack(">H", len(val)) + val
            return gzip.compress(bytes(body + b"\x00"), mtime=0)
        java = [(b"plain", "abc".encode()), (b"nul", b"a\xc0\x80b"), (b"emoji", b"\xed\xa0\xbd\xed\xb8\x80"),
                (b"lone", b"\xed\xa0\x80"), (b"bmp", "\u00e9\u4e2d".encode())]
        raw = blob(*java)
        name, root = nbt.load(raw)
        got = {k: v for k, (t, v) in root[1].items()}
        self.assertEqual(got, {"plain": "abc", "nul": "a\x00b", "emoji": "\U0001F600", "lone": "\ud800", "bmp": "\u00e9\u4e2d"})
        self.assertEqual(gzip.decompress(nbt.dump(name, root)), gzip.decompress(raw))      # byte for byte
        with self.assertRaises(ValueError):
            nbt.load(blob((b"bad", b"\xff\xfe")))
        with self.assertRaises(ValueError):                  # 4-byte UTF-8: Java's readUTF refuses it
            nbt.load(blob((b"four", b"\xf0\x9f\x98\x80")))
        # what Java reads but never writes is normalised to what Java writes: a raw 00 byte becomes
        # C0 80, and overlong forms of 'A' read as 'A'
        for raw_in, text, java_out in ((b"a\x00b", "a\x00b", b"a\xc0\x80b"), (b"\xc1\x81", "A", b"A"), (b"\xe0\x81\x81", "A", b"A")):
            name, root = nbt.load(blob((b"k", raw_in)))
            self.assertEqual(root[1]["k"][1], text)
            self.assertEqual(gzip.decompress(nbt.dump(name, root)), gzip.decompress(blob((b"k", java_out))))

    # refused these; the writer now writes modified UTF-8,
    # so the capture accepts them; an unwritable TAG TYPE inside the same strings is still refused (the negative below)
    def test_capture_accepts_strings_the_writer_now_writes(self):
        import capture_build
        for tag in ((10, {"text": (8, "a \U0001F600 b")}), (10, {"\U0001F600": (8, "x")}),
                    (10, {"pages": (9, (8, ["ok", "\U00013000 hieroglyph"]))}), (10, {"lone": (8, "\ud800")})):
            bad = []
            capture_build.check_types(tag, "be", bad)
            self.assertEqual(bad, [], tag)
        bad = []
        capture_build.check_types((10, {"\U0001F600": (12, [1, 2])}), "be", bad)   # NEGATIVE: a long_array is unwritable
        self.assertEqual(len(bad), 1)
        self.assertIn("long_array", bad[0])
        bad = []
        capture_build.check_types((10, {"text": (8, "a\u00e9\u4e2d\x00 b"), "pages": (9, (8, ["ok"]))}), "be", bad)
        self.assertEqual(bad, [])

    def test_rotate_state_asserts_from_the_source(self):
        """test_place.py runs these at import; the vendored copy runs them here."""
        self.assertEqual(rotate_state("minecraft:iron_bars[east=false,north=true,south=false,waterlogged=false,west=true]", 2),
                         "minecraft:iron_bars[east=true,north=false,south=true,waterlogged=false,west=false]")
        self.assertEqual(rotate_state("minecraft:skeleton_skull[powered=false,rotation=14]", 1),
                         "minecraft:skeleton_skull[powered=false,rotation=2]")

    def test_defaults_table_is_the_26_3_report(self):
        if REPORT is None or not REPORT.exists():
            self.skipTest("26.3 reports not present")
        sys.path.insert(0, str(VENDOR / "anvil"))
        import make_defaults263
        want = make_defaults263.render(json.loads(REPORT.read_text(encoding="utf-8")))
        self.assertEqual((VENDOR / "anvil" / "block_defaults263.json").read_text(encoding="utf-8"), want)
        self.assertEqual(states.canonical("minecraft:jukebox"), "minecraft:jukebox[has_record=false]")   # 26.3, not 26.4


if __name__ == "__main__":
    unittest.main()


class TestGateB(Temp):
    """A1 exclusion zone, A2 roof/skin/processors/dry, A5 user decisions, A6 voids, A8 zip."""

    def gen(self, cap="cap", out="gen", *extra, run_it=True):
        code, msg = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / out), "--from-capture",
                        str(self.tmp / cap), *extra)
        self.assertEqual(code, 0, msg)
        if not run_it:
            return None
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.tmp / out / "gen_toy_keep.py")],
                           capture_output=True, text=True)
        return r

    def keep(self, *extra, extra_blocks=False):
        b, bes, ents = keep_world(extra_blocks)
        code, out = self.capture(self.world(b, bes, entities=ents), *extra)
        return code, out

    def test_nether_structure_set_keeps_clear_of_fortresses_and_bastions(self):
        self.keep()
        r = self.gen("cap", "gen", "--nether", "--start-y", "40")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        sset = json.loads((self.tmp / "gen/pack/data/packsmith/worldgen/structure_set/toy_keep.json").read_text())
        self.assertEqual(sset["placement"]["exclusion_zone"],
                         {"other_set": "minecraft:nether_complexes", "chunk_count": 12})      # N2: 12, not 10
        r = self.gen("cap", "gen_ow")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        sset = json.loads((self.tmp / "gen_ow/pack/data/packsmith/worldgen/structure_set/toy_keep.json").read_text())
        self.assertNotIn("exclusion_zone", sset["placement"])
        code, msg = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / "demo"), "--nether")
        self.assertEqual(code, 0, msg)
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.tmp / "demo" / "gen_toy_keep.py")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        sset = json.loads((self.tmp / "demo/pack/data/packsmith/worldgen/structure_set/toy_keep.json").read_text())
        self.assertIn("exclusion_zone", sset["placement"])

    def test_roof_counts_the_ground_level_delta(self):
        """The top written cell lands at START_Y - 1 + top: accepted at exactly 122, refused at 123 (the skin is not
        counted). The keep's top written model y is 8 (the cap, one layer of containment below)."""
        self.keep()
        r = self.gen("cap", "g115", "--nether", "--start-y", "115")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("top y 122", r.stdout)
        r = self.gen("cap", "g116", "--nether", "--start-y", "116")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("lands at y 123", r.stdout + r.stderr)

    def test_skin_processors_and_dry_states(self):
        b, bes, ents = keep_world()
        b[(14, 3, 14)] = "minecraft:stone_slab[type=bottom,waterlogged=true]"
        code, out = self.capture(self.world(b, bes, entities=ents))
        self.assertEqual(code, 0, out)
        r = self.gen()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        d = self.tmp / "gen/pack/data/packsmith"
        proc = json.loads((d / "worldgen/processor_list/toy_keep_seal.json").read_text())
        self.assertEqual(proc, JC.seal_processors("minecraft:polished_blackstone_bricks"))
        rule, ignore = proc["processors"]
        self.assertEqual(rule["processor_type"], "minecraft:rule")
        self.assertIn({"input_predicate": {"predicate_type": "minecraft:block_match", "block": "minecraft:structure_void"},
                       "location_predicate": {"predicate_type": "minecraft:block_match", "block": "minecraft:lava"},
                       "output_state": "minecraft:polished_blackstone_bricks"}, rule["rules"])
        self.assertEqual(ignore, {"processor_type": "minecraft:block_ignore", "blocks": ["minecraft:structure_void"]})
        for pool in (d / "worldgen/template_pool/toy_keep").glob("*.json"):
            self.assertEqual(json.loads(pool.read_text())["elements"][0]["element"]["processors"], "packsmith:toy_keep_seal")
        s = json.loads((d / "worldgen/structure/toy_keep.json").read_text())
        self.assertEqual(s["liquid_settings"], "ignore_waterlogging")
        model = json.loads((self.tmp / "gen/model.json").read_text())
        self.assertGreater(model["skin_cells"], 0)
        self.assertFalse([x for x in model["palette"] if "waterlogged=true" in x], "every state is written dry")
        self.assertIn("minecraft:stone_slab[type=bottom,waterlogged=false]", model["palette"])
        ref = capture_readback.reference(JC.load_capture(self.tmp / "cap"))
        self.assertIn("minecraft:stone_slab[type=bottom,waterlogged=false]", ref["pal"])

    def test_owner_decisions_on_clusters(self):
        """a source block inside the box that the reference would score as air needs a recorded decision."""
        code, out = self.keep(extra_blocks=True)
        self.assertEqual(code, 0, out)
        info = json.loads((self.tmp / "cap/capture.json").read_text())
        glow = [c for c in info["clusters"]["near"] if c["top"][0][0] == "minecraft:glowstone"]
        self.assertEqual(len(glow), 1)
        self.assertEqual(glow[0]["decision"], "UNDECIDED")
        with self.assertRaises(capture_readback.Fail) as cm:
            capture_readback.reference(JC.load_capture(self.tmp / "cap"))
        self.assertIn("no user decision", str(cm.exception))
        gid = glow[0]["id"]
        code, out = self.capture(self.tmp / "world", "--exclude-cluster", str(gid), out="cap_x")
        self.assertEqual(code, 0, out)
        ref = capture_readback.reference(JC.load_capture(self.tmp / "cap_x"))
        self.assertEqual(ref["excluded_air_cells"], 1)
        code, out = self.capture(self.tmp / "world", "--keep-cluster", str(gid), out="cap_k")
        self.assertEqual(code, 0, out)
        cap = JC.load_capture(self.tmp / "cap_k")
        self.assertTrue(cap["mask"][12 - 8, 5 - 2, 12 - 8])
        capture_readback.reference(cap)                                   # nothing undecided: no Fail
        code, out = self.capture(self.tmp / "world", "--keep-cluster", str(gid), "--exclude-cluster", str(gid), out="c2")
        self.assertEqual(code, 1, out)

    def test_structure_void_is_never_build_and_technical_blocks_are_listed(self):
        code, out = self.keep("--exclude-cluster", "1", extra_blocks=True)
        self.assertEqual(code, 0, out)
        cap = JC.load_capture(self.tmp / "cap")
        capture_readback.reference(cap)                 # the glowstone (cluster 1) excluded by decision: no Fail
        v = (13 - 8, 3 - 2, 13 - 8)
        self.assertFalse(cap["mask"][v])
        self.assertTrue(cap["void"][v])
        self.assertEqual(cap["info"]["structure_void_cells"], 1)
        self.assertEqual(cap["info"]["technical_blocks"]["minecraft:barrier"]["cells"], 1)
        pal = SW.Palette()
        B, _, meta = JC.build_model(cap, pal)
        d = meta["capture_to_model"]
        self.assertEqual(B[v[0] + d[0], v[1] + d[1], v[2] + d[2]], SW.OMIT, "a source structure_void stays OMIT")

    def test_beard_box_and_no_pocket(self):
        """The user's ancient-city terrain setup: beard_box is written, the budget drops to 116; --no-pocket writes only
        the build's own air (and its skin), and the read-back then leaves the pocket cells undecided."""
        self.keep()
        r = self.gen("cap", "gbb", "--nether", "--start-y", "40")            # the defaults for a Nether capture
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = json.loads((self.tmp / "gbb/pack/data/packsmith/worldgen/structure/toy_keep.json").read_text())
        self.assertEqual(s["terrain_adaptation"], "beard_box")
        self.assertEqual(s["max_distance_from_center"]["horizontal"], 116)
        self.assertEqual(s["start_height"], {"type": "minecraft:constant", "value": {"absolute": 40}})
        for pool in (self.tmp / "gbb/pack/data/packsmith/worldgen/template_pool/toy_keep").glob("*.json"):
            self.assertEqual(json.loads(pool.read_text())["elements"][0]["element"]["projection"], "rigid")
        model = json.loads((self.tmp / "gbb/model.json").read_text())
        self.assertFalse(model["pocket"])
        self.assertEqual(model["pocket_cells"], 0)
        cap = JC.load_capture(self.tmp / "cap")
        with_p, without = capture_readback.reference(cap), capture_readback.reference(cap, pocket=False)
        self.assertGreater(int((with_p["cls"] == 3).sum()), 0)
        self.assertEqual(int((without["cls"] == 3).sum()), 0)
        self.assertEqual(int((without["cls"] == 1).sum()), int((with_p["cls"] == 1).sum()))
        r = self.gen("cap", "gow")                                            # without --nether: none + the pocket
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        model = json.loads((self.tmp / "gow/model.json").read_text())
        self.assertEqual((model["terrain"], model["pocket"]), ("none", True))

    def test_nether_capture_biomes_and_natural_coverage(self):
        """N1: a Nether capture defaults to the three biomes it was measured clean in, and the natural run must
        cover every allowed biome (a tag is expanded, or refused)."""
        self.keep()
        r = self.gen("cap", "gb", "--nether", "--start-y", "40")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = json.loads((self.tmp / "gb/pack/data/packsmith/worldgen/structure/toy_keep.json").read_text())
        self.assertEqual(s["biomes"], ["minecraft:nether_wastes", "minecraft:crimson_forest", "minecraft:warped_forest"])
        gen = json.loads((self.tmp / "gb/model.json").read_text())
        self.assertEqual(capture_readback.natural_biomes(gen), s["biomes"])
        self.assertEqual(len(capture_readback.natural_biomes({"biomes": "#minecraft:is_nether"})), 5)
        with self.assertRaises(capture_readback.Fail):
            capture_readback.natural_biomes({"biomes": "#packsmith:somewhere"})
        code, msg = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / "demo"), "--nether")
        self.assertEqual(code, 0, msg)
        self.assertIn("BIOMES = '#minecraft:is_nether'", (self.tmp / "demo/gen_toy_keep.py").read_text())   # demo unchanged

    def test_immersed_level_change_cap(self):
        """The immersed run's exemption (a build fluid cell at another level) is capped at the capture's own non-source
        fluid cells."""
        pal = ["minecraft:lava[level=0]", "minecraft:lava[level=2]", "minecraft:stone"]
        inv = {0: "minecraft:lava[level=0]", 1: "minecraft:lava[level=2]", 2: "minecraft:stone",
               3: "minecraft:lava[level=8]"}
        want = np.array([0, 1, 1, 2])                 # a source, two flowing cells, stone: the cap is 2
        cls = np.zeros(4, np.int64)
        def go(got):                                   # noqa: E306
            got = np.array(got)
            exp = np.array([0, 1, 1, 2])
            return capture_readback.sea_level_changes(exp == got, exp, got, inv, pal, want, cls)
        level, cap, within = go([0, 3, 3, 2])           # both flowing cells fell: within the cap
        self.assertEqual((len(level), cap, within), (2, 2, True))
        level, cap, within = go([3, 3, 3, 2])           # the source changed too: over the cap
        self.assertEqual((len(level), cap, within), (3, 2, False))

    def test_zip_is_deterministic(self):
        import hashlib
        import time
        self.keep()
        r = self.gen()
        self.assertEqual(r.returncode, 0, r.stderr)
        z = self.tmp / "gen" / "toy_keep.zip"
        first = hashlib.sha256(z.read_bytes()).hexdigest()
        time.sleep(2.2)                         # a zip date has 2 s resolution
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(self.tmp / "gen" / "gen_toy_keep.py")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(hashlib.sha256(z.read_bytes()).hexdigest(), first)
        import zipfile
        names = zipfile.ZipFile(z).namelist()
        self.assertEqual(names, sorted(names))
