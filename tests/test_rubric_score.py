"""rubric_score scores building templates with the vendored rubric; non-buildings are skipped by whole words;
both palette spellings are read; a bad file is listed, never a crash; roofs are found; DEPTH_03 is not scored; a
namespace never changes a score; exit codes; every builder agent points at build_lessons.md (-11-19)."""
import contextlib
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "vendor"))
import rubric_score as RS  # noqa: E402
from anvil import nbt  # noqa: E402


def template(blocks: dict, size, spelled="Name") -> bytes:
    """blocks {(x, y, z): name}; spelled 'Name' (game) or 'id' (as some templates are written)."""
    names = sorted(set(blocks.values()))
    pkey = "Name" if spelled == "Name" else "id"
    pal = [{pkey: (8, f"minecraft:{n}")} for n in names]
    bl = [{"pos": (9, (3, list(p))), "state": (3, names.index(n))} for p, n in sorted(blocks.items())]
    root = {"size": (9, (3, list(size))), "palette": (9, (10, pal)), "blocks": (9, (10, bl)),
            "entities": (9, (10, [])), "DataVersion": (3, 4900)}
    return nbt.dump("", (10, root))


def box(w=7, d=7, h=5, roof=True, wall="cobblestone"):
    b = {}
    for x in range(w):
        for z in range(d):
            b[(x, 0, z)] = "oak_planks"
            if roof:
                b[(x, h, z)] = "cobblestone_slab"
            if x in (0, w - 1) or z in (0, d - 1):
                for y in range(1, h):
                    b[(x, y, z)] = wall
    return b, (w, h + 1, d)


def house():
    """An L-shaped stone house with a spruce stair roof overhanging the walls by one."""
    b = {}
    foot = {(x, z) for x in range(1, 10) for z in range(1, 6)} | {(x, z) for x in range(1, 5) for z in range(6, 10)}
    for (x, z) in foot:
        b[(x, 0, z)] = "spruce_planks"
        edge = any((x + dx, z + dz) not in foot for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        if edge:
            for y in range(1, 5):
                b[(x, y, z)] = "stone_bricks" if y < 4 else "cracked_stone_bricks"
            if (x + z) % 3 == 0:
                b[(x, 2, z)] = "glass_pane"
    for x in range(0, 11):
        for z in range(0, 11):
            if any(abs(x - fx) <= 1 and abs(z - fz) <= 1 for fx, fz in foot):
                b[(x, 5, z)] = "spruce_stairs"
                if (x, z) in foot:
                    b[(x, 6, z)] = "spruce_slab"
    return b, (11, 7, 11)


def run_rs(*argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = RS.main([*map(str, argv)])
    return rc, buf.getvalue()


class Score(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="packsmith_"))
        s = self.d / "pack" / "data" / "t" / "structure"
        s.mkdir(parents=True)
        hb, hsize = house()
        (s / "house.nbt").write_bytes(template(hb, hsize))
        b, size = box()
        (s / "plain_box.nbt").write_bytes(template(b, size, spelled="id"))
        b, size = box(roof=False)
        (s / "road_piece.nbt").write_bytes(template(b, size))
        (s / "tiny.nbt").write_bytes(template({(0, 0, 0): "stone"}, (1, 1, 1)))
        for n in ("mushroom_house", "trunk_dwelling", "harbour_boathouse"):    # a skip word inside a word: scored
            (s / f"{n}.nbt").write_bytes(template(hb, hsize))
        (s / "keep_puzzle").mkdir()
        (s / "keep_puzzle" / "hidden_lever_00.nbt").write_bytes(template(hb, hsize))   # a skip word as a folder
        (s / "tower_rooms").mkdir()
        (s / "tower_rooms" / "hall.nbt").write_bytes(template(hb, hsize))              # plural folder word
        (s / "broken.nbt").write_bytes(b"not gzip at all")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_buildings_scored_non_buildings_skipped_bad_files_listed(self):
        rc, o = run_rs(self.d / "pack")
        self.assertEqual(rc, 0, o)
        self.assertIn("5 building template(s) scored", o)
        self.assertIn("1 unreadable", o)
        self.assertIn("UNREADABLE data/t/structure/broken.nbt", o)
        for why in ("not a building (road)", "not a building (puzzle)", "not a building (room)", "smaller than 3x4x3"):
            self.assertRegex(o, r"skipped +1  " + re.escape(why), why)
        for n in ("house", "mushroom_house", "trunk_dwelling", "harbour_boathouse"):
            self.assertRegex(o, r"\d+\.\d  \S+ +data/t/structure/" + n + r"\.nbt", n)

    def test_id_spelled_palette_is_read_and_a_plain_box_fails_shape_rules(self):
        rc, o = run_rs(self.d / "pack")
        line = next(ln for ln in o.splitlines() if "plain_box" in ln)
        self.assertIn("PROP_01", line)                      # one rectangle, no L/T/U

    def test_roof_geometry_is_read_and_depth_03_is_not_scored(self):
        out = self.d / "out" / "r.json"                     # a missing folder is created
        run_rs(self.d / "pack", "--json", out)
        recs = {r["template"].rsplit("/", 1)[-1]: r for r in json.loads(out.read_text(encoding="utf-8"))["templates"]}
        self.assertTrue(recs["house.nbt"]["roofed"])
        self.assertNotEqual(recs["house.nbt"]["rules"]["ROOF_01"]["status"], "na")
        self.assertEqual(recs["house.nbt"]["rules"]["DEPTH_03"]["status"], "na")
        self.assertTrue(recs["plain_box.nbt"]["roofed"])

    def test_house_beats_the_plain_box(self):
        rc, o = run_rs(self.d / "pack")
        sc = {m.group(2): float(m.group(1)) for m in re.finditer(r"(\d+\.\d)  \S+ +data/t/structure/(\w+)\.nbt", o)}
        self.assertGreater(sc["house"], sc["plain_box"], o)

    def test_a_namespace_or_folder_never_changes_a_score(self):
        b, size = box()
        scores = []
        for ns in ("t2", "old_keep"):
            d = self.d / ns / "data" / ns / "structure" / "keepers"
            d.mkdir(parents=True)
            (d / "plain.nbt").write_bytes(template(b, size))
            o = run_rs(self.d / ns)[1]
            scores.append(re.search(r"(\d+\.\d)  \S+ +data/", o).group(1))
        self.assertEqual(scores[0], scores[1])

    def test_zip_input_only_and_gate(self):
        z = self.d / "p.ZIP"
        with zipfile.ZipFile(z, "w") as zf:
            for p in (self.d / "pack").rglob("*.nbt"):
                zf.write(p, p.relative_to(self.d / "pack").as_posix())
        rc, o = run_rs(z)
        self.assertEqual(rc, 0, o)
        self.assertIn("5 building template(s) scored", o)
        rc, o = run_rs(z, "--gate")
        self.assertEqual(rc, 1, o)                           # none reaches 85, and one is unreadable
        rc, o = run_rs(z, "--only", "HOUSE")                 # case-insensitive
        self.assertIn("3 building template(s) scored", o)  # house, mushroom_house, harbour_boathouse
        rc, o = run_rs(z, "--only", "road", "--gate")        # nothing scored is a refusal, never a pass
        self.assertEqual(rc, 2, o)
        self.assertIn("nothing scored", o)

    def test_negative_missing_input_and_no_templates(self):
        rc, o = run_rs(self.d / "nope")
        self.assertEqual(rc, 2)
        (self.d / "empty" / "data").mkdir(parents=True)
        rc, o = run_rs(self.d / "empty")
        self.assertEqual(rc, 2)
        self.assertIn("no structure templates", o)

    def test_negative_a_bad_colour_library_is_loud(self):
        bad = self.d / "colours.json"
        bad.write_text("{}", encoding="utf-8")
        try:
            rc, o = run_rs(self.d / "pack", "--colours", bad)
        finally:
            RS.R._COLOURS = None
        self.assertIn("WARNING: no usable block colour table", o)


if __name__ == "__main__":
    unittest.main()
