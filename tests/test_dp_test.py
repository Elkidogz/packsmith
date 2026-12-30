"""dp_test.py: what needs no server - the test file, the change scope, the build judges on synthetic worlds, the base
rule, the summary, install."""
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dp_test as T  # noqa: E402

MCMETA = '{"pack":{"min_format":[121,0],"max_format":[121,0],"description":"x"}}'
STRUCT = '{"type":"minecraft:jigsaw","start_pool":"ns:a/start","biomes":"#ns:has","size":3,' \
         '"pool_aliases":[{"type":"minecraft:direct","alias":"ns:a/x","target":"ns:a/alias_target"}]}'
POOL = '{"fallback":"minecraft:empty","elements":[{"weight":1,"element":{"element_type":' \
       '"minecraft:single_pool_element","location":"ns:a/room","processors":"ns:a/proc","projection":"rigid"}}]}'
BASE = {"pack.mcmeta": MCMETA, "data/ns/worldgen/structure/a.json": STRUCT,
        "data/ns/worldgen/template_pool/a/start.json": POOL,
        "data/ns/worldgen/template_pool/a/alias_target.json": POOL,
        "data/ns/structure/a/room.nbt": b"x", "data/ns/structure/a/other.nbt": b"y",
        "data/ns/worldgen/processor_list/a/proc.json": '{"processors":[]}',
        "data/ns/tags/worldgen/biome/has.json": '{"values":["minecraft:plains"]}',
        "data/ns/loot_table/a/chest.json": '{"type":"minecraft:chest","pools":[]}',
        "data/ns/function/boss/spawn.mcfunction": "function #ns:ai\n",
        "data/ns/tags/function/ai.json": '{"values":["ns:boss/ai"]}',
        "data/ns/function/boss/ai.mcfunction": "say hi\n",
        "assets/ns/lang/en_us.json": "{}", "WIKI.md": "# x"}


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def zipof(self, name, extra=None, drop=()):
        files = {**BASE, **(extra or {})}
        for n in drop:
            files.pop(n, None)
        p = self.d / name
        with zipfile.ZipFile(p, "w") as z:
            for n, t in files.items():
                z.writestr(n, t)
        return p

    def cfg(self, **kw):
        c = {"pack": "p", "zip": "p.zip", "build_types": ["castle"], "structures": [{"id": "ns:a"}],
             "probes": [{"name": "boss", "setup": ["function ns:boss/spawn"], "checks": [{"cmd": "x", "expect": "y"}]},
                        {"name": "neg", "negative": True, "checks": [{"cmd": "x", "expect": "z"}]}]}
        c.update(kw)
        p = self.d / "dp_test.json"
        p.write_text(json.dumps(c), encoding="utf-8")
        return p


class Config(Base):
    def test_good_file_loads(self):
        self.assertEqual(T.load_test(self.cfg())["pack"], "p")

    def test_refusals(self):
        for kw, msg in (({"_draft": True}, "draft"), ({"colour": 1}, "unknown key"),
                        ({"build_types": []}, "build_types"), ({"build_types": ["spaceship"]}, "build_types"),
                        ({"skip": ["probes"]}, "without a reason"),
                        ({"skip": [{"scenario": "static", "why": "slow"}]}, "cannot be skipped"),
                        ({"probes": [{"name": "a", "checks": [{"cmd": "x", "expect": "y"}]}]}, "no negative probe"),
                        ({"probes": [{"name": "a", "negative": True, "checks": [{"cmd": "x", "expect": "("}]}]},
                         "bad regex"),
                        ({"structures": [{"id": "ns:a", "dimension": "Not A Dimension"}]}, "dimension")):
            with self.subTest(kw=kw), self.assertRaisesRegex(T.BadFile, msg):
                T.load_test(self.cfg(**kw))

    def test_zip_glob_must_match_exactly_one(self):
        self.zipof("a_1.zip")
        self.zipof("a_2.zip")
        with self.assertRaisesRegex(T.BadFile, "matches 2"):
            T.resolve_zip(self.d, "a_*.zip")


class Scope(Base):
    """a review's reproduced misses (V1-V8): each must now put the right thing in scope."""

    def sc(self, **kw):
        return T.change_scope(self.zipof("n.zip", **kw), self.zipof("b.zip"))

    def test_alias_target_pool_edit_tests_the_structures(self):                       # V1
        s = self.sc(extra={"data/ns/worldgen/template_pool/a/alias_target.json": POOL.replace("room", "lava")})
        self.assertTrue(s["structures"])
        self.assertFalse(s["full"])

    def test_deleted_template_tests_the_structures(self):                             # V3
        self.assertTrue(self.sc(drop=("data/ns/structure/a/room.nbt",))["structures"])

    def test_deleted_loot_table_tests_structures_and_probes(self):                    # V4
        s = self.sc(drop=("data/ns/loot_table/a/chest.json",))
        self.assertTrue(s["structures"] and s["probes"])

    def test_biome_tag_edit_tests_the_structures(self):                               # V5
        self.assertTrue(self.sc(extra={"data/ns/tags/worldgen/biome/has.json": '{"values":["minecraft:ocean"]}'})
                        ["structures"])

    def test_function_tag_and_tick_functions_run_the_probes(self):                    # V6, V7, V8
        self.assertTrue(self.sc(extra={"data/ns/function/boss/ai.mcfunction": "kill @s\n"})["probes"])
        self.assertTrue(self.sc(drop=("data/ns/function/boss/ai.mcfunction",))["probes"])
        self.assertTrue(self.sc(extra={"data/ns/tags/function/ai.json": '{"values":[]}'})["probes"])

    def test_changed_template_is_named_for_the_presence_check(self):
        s = self.sc(extra={"data/ns/structure/a/room.nbt": b"z"})
        self.assertEqual(s["templates"], {"ns:a/room"})

    def test_unmapped_file_makes_it_full(self):
        s = self.sc(extra={"data/ns/worldgen/noise_settings/x.json": "{}"})
        self.assertTrue(s["full"])
        self.assertIn("data/ns/worldgen/noise_settings/x.json", s["unmapped"])

    def test_assets_and_docs_only_touch_nothing(self):
        s = self.sc(extra={"assets/ns/lang/en_us.json": '{"a":1}', "WIKI.md": "# y"})
        self.assertEqual((s["structures"], s["probes"], s["full"]), (False, False, False))
        self.assertEqual(len(s["files"]), 2)


class _NoWorld:
    """the real Blocks carries .w; these synthetic worlds have no saved chunks."""
    def raw_chunk(self, cx, cz):
        return None


class FakeBlocks:
    def __init__(self, cells):
        self.c = cells                                   # {(x,y,z): state}
        self.w = _NoWorld()

    def get(self, x, y, z):
        return self.c.get((x, y, z), "minecraft:air")

    def cells(self, pieces, pred):
        return [(x, y, z, s) for (x, y, z), s in self.c.items() if pred(s) and T.piece_at(pieces, x, y, z)]


class FakeTpl:
    def __init__(self, t):
        self.t = t

    def get(self, tid):
        return self.t.get(tid)


PIECE = {"BB": [0, 0, 0, 3, 3, 3], "PosX": 0, "PosY": 0, "PosZ": 0, "rotation": "NONE",
         "pool_element": {"location": "ns:a/room", "projection": "rigid"}}


class Judges(unittest.TestCase):
    def test_fluid_only_where_the_template_holds_air_or_a_block(self):
        tpl = FakeTpl({"ns:a/room": {(1, 1, 1): "minecraft:air", (2, 1, 1): "minecraft:water[level=0]",
                                     (1, 2, 1): "minecraft:stone"}})
        b = FakeBlocks({(1, 1, 1): "minecraft:water[level=1]",     # flood into template air: counts
                        (2, 1, 1): "minecraft:water[level=0]",     # the template's own water: don't-care
                        (1, 2, 1): "minecraft:lava[level=0]",      # lava where the template has stone: counts
                        (3, 3, 3): "minecraft:water[level=0]",     # a structure_void cell: don't-care
                        (9, 9, 9): "minecraft:water[level=0]"})    # outside the piece
        bad = T.judge_fluid([dict(PIECE)], tpl, b)["bad"]
        self.assertEqual(sorted(tuple(x["at"]) for x in bad), [(1, 1, 1), (1, 2, 1)])

    # nested pieces - the last-placed piece that writes a cell decides (a shell
    # tile's air in a room slot, the later room's caged lava)
    SHELL = {**PIECE, "BB": [0, 0, 0, 7, 7, 7], "pool_element": {"location": "ns:a/shell", "projection": "rigid"}}
    ROOM = {**PIECE, "BB": [2, 2, 2, 5, 5, 5], "PosX": 2, "PosY": 2, "PosZ": 2, "rotation": "CLOCKWISE_90",
            "pool_element": {"location": "ns:a/room", "projection": "rigid"}}

    def nested(self, room_cell, order=None, shell_cell="minecraft:air"):
        """World lava at (3, 3, 3), inside both boxes; the room is rotated, so its cell is read through to_local."""
        lc = T.to_local(self.ROOM, 3, 3, 3)
        room = {} if room_cell is None else {lc: room_cell}
        tpl = FakeTpl({"ns:a/shell": {(3, 3, 3): shell_cell}, "ns:a/room": room}
                      if room_cell != "UNREADABLE" else {"ns:a/shell": {(3, 3, 3): shell_cell}})
        return T.judge_fluid(order or [dict(self.SHELL), dict(self.ROOM)], tpl,
                             FakeBlocks({(3, 3, 3): "minecraft:lava[level=8]"}))

    def test_nested_room_fluid_over_shell_air_passes(self):
        self.assertEqual(self.nested("minecraft:lava[level=8]")["bad"], [])

    def test_nested_room_not_writing_fluid_fails(self):
        for want in ("minecraft:stone", "minecraft:air"):                     # mutant: the room holds no fluid
            self.assertEqual([b["at"] for b in self.nested(want)["bad"]], [[3, 3, 3]], want)

    def test_nested_room_void_falls_through_to_shell(self):
        self.assertEqual([b["at"] for b in self.nested(None)["bad"]], [[3, 3, 3]])   # shell's air decides

    def test_nested_order_decides(self):
        r = self.nested("minecraft:lava[level=8]", order=[dict(self.ROOM), dict(self.SHELL)])
        self.assertEqual([b["at"] for b in r["bad"]], [[3, 3, 3]])           # shell placed last: its air wins

    def test_nested_unreadable_room_is_counted_not_passed_down(self):
        r = self.nested("UNREADABLE", shell_cell="minecraft:lava[level=0]")
        self.assertEqual((r["bad"], r["skipped"]["no_template"]), ([], 1))
        r = self.nested("UNREADABLE")                                         # shell air below: still not judged
        self.assertEqual((r["bad"], r["skipped"]["no_template"]), ([], 1))

    def test_fluid_no_writer_is_counted(self):
        r = T.judge_fluid([dict(self.SHELL)], FakeTpl({"ns:a/shell": {}}),
                          FakeBlocks({(3, 3, 3): "minecraft:water[level=0]"}))
        self.assertEqual((r["bad"], r["skipped"]["no_writer"]), ([], 1))

    def test_terrain_matching_pieces_are_skipped(self):
        p = {**PIECE, "pool_element": {"location": "ns:a/room", "projection": "terrain_matching"}}
        r = T.judge_fluid([p], FakeTpl({"ns:a/room": {(1, 1, 1): "minecraft:air"}}),
                          FakeBlocks({(1, 1, 1): "minecraft:water[level=0]"}))
        self.assertEqual((r["bad"], r["skipped"]["terrain_matching"]), ([], 1))

    def test_rotation_maps_world_to_template(self):
        p = {**PIECE, "BB": [-3, 0, 0, 0, 3, 3], "rotation": "CLOCKWISE_90"}
        for lx, lz in ((1, 2), (0, 3), (2, 0)):
            x, y, z = T.to_world(p, lx, 1, lz)
            self.assertEqual(T.to_local(p, x, y, z), (lx, 1, lz))

    def test_lids(self):
        raw = [{"block_entities": [{"id": "minecraft:chest", "x": 1, "y": 1, "z": 1},
                                   {"id": "minecraft:chest", "x": 2, "y": 1, "z": 1},
                                   {"id": "minecraft:barrel", "x": 3, "y": 1, "z": 1},
                                   {"id": "minecraft:chest", "x": 1, "y": 1, "z": 2}]}]
        b = FakeBlocks({(1, 2, 1): "minecraft:stone_bricks", (2, 2, 1): "minecraft:oak_slab[type=bottom]",
                        (3, 2, 1): "minecraft:stone", (1, 2, 2): "minecraft:oak_slab[type=double]"})
        hit = sorted(tuple(h["at"]) for h in T.judge_lids([dict(PIECE)], b, raw, None, {}))
        self.assertEqual(hit, [(1, 1, 1), (1, 1, 2)])         # not the bottom slab, not the barrel
        raw2 = [{"block_entities": [{"id": "minecraft:copper_chest", "x": 0, "y": 1, "z": 0},
                                    {"id": "minecraft:chest", "x": 0, "y": 1, "z": 3}]}]
        b2 = FakeBlocks({(0, 2, 0): "minecraft:grass_block[snowy=false]", (0, 2, 3): "minecraft:short_grass"})
        self.assertEqual([h["at"] for h in T.judge_lids([dict(PIECE)], b2, raw2, None, {})], [[0, 1, 0]])

    def test_lids_thin_plants_open_full_blocks_shut(self):
        # glow lichen over a chest let it open in a natural run, yet read full
        for s in ("minecraft:glow_lichen[down=false,east=false,north=true,south=false,up=true,waterlogged=false,west=false]",
                  "minecraft:sculk_vein[down=true]", "minecraft:poppy", "minecraft:kelp_plant", "minecraft:hanging_roots",
                  "minecraft:bamboo[age=0,leaves=none,stage=0]", "minecraft:pointed_dripstone[thickness=tip]",
                  "minecraft:sulfur_spike", "minecraft:sugar_cane[age=0]", "minecraft:wheat[age=7]"):
            self.assertFalse(T.above_is_full(s), s)
        for s in ("minecraft:stone", "minecraft:tuff_bricks", "minecraft:sulfur_bricks", "minecraft:bamboo_planks",
                  "minecraft:bamboo_block[axis=y]", "minecraft:dried_kelp_block", "minecraft:moss_block",
                  "minecraft:sculk", "minecraft:resin_block", "minecraft:mangrove_roots[waterlogged=false]",
                  "minecraft:muddy_mangrove_roots[axis=y]", "minecraft:mud", "minecraft:soul_sand",
                  "minecraft:dripstone_block", "minecraft:oak_slab[type=double]"):
            self.assertTrue(T.above_is_full(s), s)

    def test_markers_ignore_light_and_barrier(self):
        b = FakeBlocks({(1, 1, 1): "minecraft:jigsaw[orientation=up_north]", (2, 2, 2): "minecraft:light[level=3]",
                        (1, 2, 1): "minecraft:barrier", (2, 1, 1): "minecraft:command_block"})
        self.assertEqual(sorted(m["is"].split("[")[0] for m in T.judge_markers([dict(PIECE)], b)),
                         ["minecraft:command_block", "minecraft:jigsaw"])

    def test_census_is_info_without_a_reviewed_expect(self):
        c = {"pieces": 3, "vaults": 2, "named": {"Knight": 3}}
        self.assertEqual(T.compare_expect(c, None)[0], "INFO")
        self.assertEqual(T.compare_expect(c, {"vaults": 2, "named:Knight": 3})[0], "PASS")
        self.assertEqual(T.compare_expect(c, {"vaults": 3})[0], "FAIL")


class BaseRule(unittest.TestCase):
    def test_base_advances_only_when_everything_in_scope_ran_and_passed(self):
        ok = [{"verdict": "PASS"}, {"verdict": "INFO"}, {"verdict": "MANUAL"}]
        self.assertTrue(T.base_may_advance(ok))
        self.assertFalse(T.base_may_advance(ok + [{"verdict": "NOTRUN"}]))
        self.assertFalse(T.base_may_advance(ok + [{"verdict": "FAIL"}]))
        self.assertFalse(T.base_may_advance(ok + [{"verdict": "SKIP", "blocks_base": True}]))
        self.assertTrue(T.base_may_advance(ok + [{"verdict": "SKIP"}]))

    def test_exit_codes_and_summary_cap(self):
        self.assertEqual(T.exit_code([{"verdict": "NOTRUN"}]), 1)
        self.assertEqual(T.exit_code([{"verdict": "FAIL"}, {"verdict": "ERROR"}]), 3)
        rows = [{"scenario": f"s{i}", "verdict": "PASS", "line": "x"} for i in range(80)]
        out = T.summary_lines("head", rows)
        self.assertLessEqual(len(out) + 1, T.MAX_LINES)        # + the "base for the next round" line

    def test_rows_carry_no_home_path(self):
        d = Path(tempfile.mkdtemp())
        r = T.Run(d)
        r.row("static", "ERROR", f"MCDDD crashed reading {Path.home() / 'x.zip'}")
        r.close()
        self.assertNotIn(str(Path.home()), r.rows[-1]["line"])
        self.assertIn("~", r.rows[-1]["line"])


class KeepWorld(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.src = self.d / "world"
        (self.src / "region").mkdir(parents=True)
        for n in ("level.dat", "session.lock", "region/r.0.0.mca", "region/r.0.1.mca"):
            (self.src / n).write_bytes(b"x" * 10)
        self.run_ = T.Run(self.d)

    def tearDown(self):
        self.run_.close()

    def test_copies_into_a_new_child_without_lock_or_home_path(self):
        k = T.keep_world(self.run_, self.src, self.d / "kept", "p", True)
        real = Path(k["real"])
        self.assertEqual(real.parent, self.d / "kept")
        self.assertTrue((real / "region" / "r.0.1.mca").is_file())
        self.assertFalse((real / "session.lock").exists())
        self.assertEqual(k["files"], 3)
        if str(self.d).startswith(str(Path.home())):
            for v in (k["line"], k["path"]):
                self.assertNotIn(str(Path.home()), v)

    def test_no_server_and_failed_copy_never_raise_or_leave_a_partial(self):
        self.assertIn("no server ran", T.keep_world(self.run_, None, self.d / "k", "p", False)["line"])
        self.assertIn("did not boot", T.keep_world(self.run_, None, self.d / "k", "p", True)["line"])
        import shutil
        orig, n = shutil.copy2, {"c": 0}

        def flaky(a, b, **kw):
            n["c"] += 1
            if n["c"] == 2:
                raise OSError("injected")
            return orig(a, b, **kw)
        real_ct = shutil.copytree

        def outer(s, d, **kw):                     # copytree recurses through the module name: patch the top call
            shutil.copytree = real_ct
            return real_ct(s, d, copy_function=flaky, **kw)
        shutil.copytree = outer
        try:
            k = T.keep_world(self.run_, self.src, self.d / "k2", "p", True)
        finally:
            shutil.copytree = real_ct
        self.assertTrue(k["line"].startswith("world NOT kept"))
        self.assertIn("injected", k["error"])               # copytree wraps it in shutil.Error (path reprs)
        for form in (str(Path.home()), str(Path.home()).replace("\\", "\\\\")):
            self.assertNotIn(form, k["error"] + k["line"])
        self.assertGreaterEqual(n["c"], 2)
        self.assertEqual(list((self.d / "k2").iterdir()), [])

    def test_summary_reserves_the_kept_line(self):
        rows = [{"verdict": "PASS", "scenario": f"s{i}", "line": "x"} for i in range(60)]
        self.assertEqual(len(T.summary_lines("h", rows, reserve=1)), T.MAX_LINES - 2)


class Dimensions(Base):
    def test_a_packs_own_dimension_loads_and_junk_is_refused(self):
        ok = T.load_test(self.cfg(structures=[{"id": "mypack:mire/pagoda",
                                               "dimension": "mypack:mire/world"}]))
        self.assertEqual(ok["structures"][0]["dimension"], "mypack:mire/world")
        with self.assertRaisesRegex(T.BadFile, "dimension"):
            T.load_test(self.cfg(structures=[{"id": "ns:a", "dimension": "Not A Dimension"}]))

    def test_the_dimension_must_exist(self):
        z = self.zipof("p.zip", extra={"data/mypack/dimension/mire/world.json": "{}"})
        T.check_dimensions({"structures": [{"id": "a:b", "dimension": "mypack:mire/world"},
                                           {"id": "a:c", "dimension": "minecraft:the_end"}]}, [z])
        for bad in ("minecraft:moon", "mypack:mire/wrold"):
            with self.subTest(bad=bad), self.assertRaisesRegex(T.BadFile, "no zip defines"):
                T.check_dimensions({"structures": [{"id": "a:b", "dimension": bad}]}, [z])

    def test_absence_answers_are_reads_not_errors(self):
        for ans in ('Could not find a biome of type "minecraft:desert" within a reasonable distance',   # 26.3 en_us
                    'Could not find a point of interest of type "minecraft:bee_nest" within a reasonable distance',
                    'Could not find a structure of type "minecraft:village" nearby'):
            self.assertFalse(T.read_failed(ans, {}), ans)
        self.assertTrue(T.read_failed('There is no structure with type "ns:typo"', {}))
        self.assertTrue(T.read_failed("No entity was found", {}))
        self.assertFalse(T.read_failed('Old Book has the following entity data: "There is no escape"', {}))
        self.assertTrue(T.read_failed("Unknown or incomplete command, see below for error<--[HERE]", {"absence": True}))

    def test_a_broken_zip_is_a_bad_file_not_a_crash(self):
        bad = self.d / "bad.zip"
        bad.write_bytes(b"not a zip")
        T.check_dimensions({"structures": [{"id": "a:b"}]}, [bad])            # vanilla only: the zip is not opened
        with self.assertRaisesRegex(T.BadFile, "cannot read bad.zip"):
            T.check_dimensions({"structures": [{"id": "a:b", "dimension": "ns:own"}]}, [bad])

    def test_region_paths(self):
        w = self.d / "world"
        self.assertEqual(T.region_world(w, "mypack:mire/world").dir,
                         w / "dimensions" / "mypack" / "mire" / "world" / "region")
        (w / "dimensions" / "minecraft" / "the_nether" / "region").mkdir(parents=True)
        self.assertEqual(T.region_world(w, "minecraft:the_nether").dir,
                         w / "dimensions" / "minecraft" / "the_nether" / "region")


class Install(Base):
    def test_install_swaps_backs_up_and_refuses_a_missing_world(self):
        saves = self.d / "saves"
        (saves / "W" / "datapacks").mkdir(parents=True)
        (saves / "W" / "datapacks" / "p_old.zip").write_bytes(b"old")
        z = self.zipof("p.zip")
        old_saves, old_app = os.environ.get("PACKSMITH_SAVES"), os.environ.get("LOCALAPPDATA")
        os.environ["PACKSMITH_SAVES"], os.environ["LOCALAPPDATA"] = str(saves), str(self.d / "app")
        try:
            r = T.Run(self.d)
            ctx = {"zip": z, "sha": T.sha(z), "cfg": {"pack": "p", "install": {"world": "W", "replace": ["p_*.zip"]}}}
            T.s_install(r, ctx)
            self.assertEqual(r.rows[-1]["verdict"], "PASS", r.rows[-1])
            self.assertEqual(sorted(p.name for p in (saves / "W" / "datapacks").iterdir()), ["p.zip"])
            self.assertTrue(list((self.d / "app").rglob("p_old.zip")))
            ctx["cfg"]["install"]["world"] = "Nope"
            T.s_install(r, ctx)
            self.assertEqual(r.rows[-1]["verdict"], "FAIL")
            self.assertFalse((saves / "Nope").exists())
            r.close()
        finally:
            os.environ.pop("PACKSMITH_SAVES", None)
            if old_saves is not None:
                os.environ["PACKSMITH_SAVES"] = old_saves
            if old_app is not None:
                os.environ["LOCALAPPDATA"] = old_app


# forceloads are released copy by copy; the plant reloads its own cells; 5-min watchdog
class FakeServer:
    def __init__(self, loaded_after=0):
        self.cmds, self.loaded_after, self.asks = [], loaded_after, 0

    def rcon(self, cmd):
        self.cmds.append(cmd)
        if "locate structure" in cmd:
            ox = int(cmd.split("positioned ")[1].split()[0])
            return f"The nearest ns:a is at [{ox + 100}, ~, 100] (100 blocks away)"
        if "execute if loaded" in cmd:
            self.asks += 1
            return "Test passed" if self.asks > self.loaded_after else "Test failed"
        return ""


class FakeLog:
    def log(self, *a):
        pass


class FakeWorld:
    def raw_chunk(self, cx, cz):
        return {"structures": {"starts": {"ns:a": {"Children": [
            {"BB": [cx * 16, 60, cz * 16, cx * 16 + 15, 70, cz * 16 + 15],
             "pool_element": {"location": "ns:a/room"}}]}}}}


class Forceload(unittest.TestCase):
    def setUp(self):
        self.old = T.region_world, T._wait_full
        T.region_world = lambda *a: FakeWorld()
        T._wait_full = lambda *a, **k: True

    def tearDown(self):
        T.region_world, T._wait_full = self.old

    def test_earlier_copies_are_released_before_the_next_copy_loads(self):
        s, ctx = FakeServer(), {}
        cps, _, err = T.find_copies(s, FakeLog(), ctx, {"id": "ns:a"}, Path("."), 3, set(), set())
        self.assertIsNone(err)
        self.assertEqual(len(cps), 3)
        kinds = ["remove" if "forceload remove" in c else "add" for c in s.cmds if "forceload" in c]
        # per copy: release, then the near square and the bounding box (one 16x16 forceload each here)
        self.assertEqual(kinds, ["add", "add", "remove", "remove", "add", "add", "remove", "remove", "add", "add"])
        self.assertEqual(list(ctx["forced"]), ["minecraft:overworld"])
        removed = [c.split("remove ")[1] for c in s.cmds if "forceload remove" in c]
        added = [c.split("add ")[1] for c in s.cmds if "forceload add" in c]
        self.assertEqual(removed, added[:4])               # exactly the ranges added, never 'remove all'
        self.assertFalse(any("remove all" in c for c in s.cmds))

    def test_release_covers_every_dimension_forced(self):
        s, ctx = FakeServer(), {"forced": {"minecraft:overworld": [(0, 0, 16, 16)],
                                           "minecraft:the_nether": [(-32, -32, -16, -16), (0, 0, 0, 0)]}}
        T._release(s, FakeLog(), ctx)
        self.assertEqual(s.cmds, ["forceload remove 0 0 16 16",
                                  "execute in minecraft:the_nether run forceload remove -32 -32 -16 -16",
                                  "execute in minecraft:the_nether run forceload remove 0 0 0 0"])
        self.assertEqual(ctx["forced"], {})
        T._release(s, FakeLog(), ctx)                    # nothing forced: nothing sent
        self.assertEqual(len(s.cmds), 3)

    def test_wait_loaded_waits_and_gives_up(self):
        s = FakeServer(loaded_after=2)
        self.assertTrue(T._wait_loaded(s, "minecraft:overworld", [(1, 2, 3)], timeout=10))
        self.assertGreaterEqual(s.asks, 3)
        never = FakeServer(loaded_after=10 ** 6)                       # negative: never loads -> False
        self.assertFalse(T._wait_loaded(never, "minecraft:the_nether", [(1, 2, 3)], timeout=1))
        self.assertTrue(all(c.startswith("execute in minecraft:the_nether run execute if loaded")
                            for c in never.cmds))


class PlantReloads(unittest.TestCase):
    """the plant forceloads its cells' chunks and waits before the first setblock."""
    TPL = FakeTpl({"ns:a/room": {(1, 1, 1): "minecraft:air", (1, 2, 1): "minecraft:air",
                                 (1, 3, 1): "minecraft:air", (20, 1, 3): "minecraft:air"}})
    PIECE = {**PIECE, "BB": [0, 0, 0, 23, 3, 3]}

    def setUp(self):
        self.old = T.region_world, T.Blocks, T.census, T._wait_loaded, time_sleep()
        world = FakeWorld()
        world.entities = lambda *a: []
        T.region_world = lambda *a: world
        T.Blocks = lambda w: FakeBlocks({})
        T.census = lambda *a: {}
        T.time.sleep = lambda *_: None

    def tearDown(self):
        T.region_world, T.Blocks, T.census, T._wait_loaded, T.time.sleep = self.old

    def copy(self):
        return {"pieces": [dict(self.PIECE)], "chunks": [(0, 0)], "dim": "minecraft:the_nether", "at": [0, 0]}

    def test_cells_are_loaded_before_the_first_setblock_and_released_after(self):
        s, ctx = FakeServer(), {"forced": {"minecraft:overworld": [(64, 64, 80, 80)]}}
        res, why = T.plant_and_judge(s, FakeLog(), ctx, self.copy(), Path("."), self.TPL)
        self.assertIsNone(why)
        first_set = next(i for i, c in enumerate(s.cmds) if "setblock" in c)
        before, after = s.cmds[:first_set], s.cmds[first_set:]
        self.assertEqual(before[0], "forceload remove 64 64 80 80")             # earlier copies released first
        adds = [c for c in before if "forceload add" in c]
        self.assertEqual(sorted(adds), ["execute in minecraft:the_nether run forceload add 0 0 0 0",       # spot column
                                "execute in minecraft:the_nether run forceload add 16 0 16 0"])    # water at x=20
        self.assertTrue(any("execute if loaded 1 1 1" in c for c in before))
        self.assertEqual(sorted(after[-2:]), ["execute in minecraft:the_nether run forceload remove 0 0 0 0",
                                              "execute in minecraft:the_nether run forceload remove 16 0 16 0"])
        self.assertEqual(ctx["forced"], {})

    def test_cells_that_never_load_plant_nothing(self):
        T._wait_loaded = lambda *a, **k: False                                    # negative
        s, ctx = FakeServer(), {}
        res, why = T.plant_and_judge(s, FakeLog(), ctx, self.copy(), Path("."), self.TPL)
        self.assertIn("never loaded", why)
        self.assertFalse(any("setblock" in c for c in s.cmds))
        self.assertTrue(s.cmds[-1].startswith("execute in minecraft:the_nether run forceload remove "))


    def test_chunks_stay_loaded_until_the_planted_water_drains(self):
        """the release waits until the water the plant left has drained."""
        wet = FakeBlocks({(20, 1, 3): "minecraft:water[level=1]"})
        seq = iter([FakeBlocks({}), FakeBlocks({}), wet, wet, FakeBlocks({})])   # 2 judge reads, then 3 drain polls
        T.Blocks = lambda w: next(seq)
        s, ctx = FakeServer(), {}
        res, why = T.plant_and_judge(s, FakeLog(), ctx, self.copy(), Path("."), self.TPL)
        self.assertIsNone(why)
        last_clear = max(i for i, c in enumerate(s.cmds) if c.endswith("minecraft:air"))
        tail = s.cmds[last_clear + 1:]
        self.assertEqual(tail.count("save-all flush"), 3)                     # polled until dry
        self.assertTrue(all("forceload remove" in c for c in tail[3:]) and len(tail) == 5)

    def test_planted_chest_avoids_a_cell_a_vanilla_start_covers(self):
        """(): the self-test chest must not land where a vanilla start owns the cell, or the
        judge would call it vanilla and the self-test would ERROR. The first candidate is claimed; the next is used."""
        class Refs(FakeWorld):
            def raw_chunk(self, cx, cz):
                if (cx, cz) == (0, 0):   # the copy's chunk names a vanilla start, saved at chunk (5, 5)
                    return {"structures": {"References": {"minecraft:mineshaft": [5 + (5 << 32)]}, "starts": {}}}
                if (cx, cz) == (5, 5):   # a readable start whose one piece covers the first candidate cell only
                    return {"structures": {"starts": {"minecraft:mineshaft": {"Children": [{"BB": [1, 1, 1, 1, 1, 1]}]}}}}
                return None
        w = Refs()
        w.entities = lambda *a: []
        T.region_world = lambda *a: w
        blocks = FakeBlocks({})
        blocks.w = w                       # the vanilla start chunk is read through the same world
        T.Blocks = lambda _w: blocks
        s, ctx = FakeServer(), {}
        res, why = T.plant_and_judge(s, FakeLog(), ctx, self.copy(), Path("."), self.TPL)
        chests = [c for c in s.cmds if "minecraft:chest" in c and "setblock" in c]
        self.assertTrue(chests, why)
        self.assertFalse(any(c.endswith("setblock 1 1 1 minecraft:chest") for c in chests), chests)

    def test_water_that_never_drains_is_released_after_the_limit(self):
        old = T.DRAIN_S
        T.DRAIN_S = 0                                                           # negative: never dry
        try:
            wet = FakeBlocks({(20, 1, 3): "minecraft:water[level=1]"})
            seq = iter([FakeBlocks({}), FakeBlocks({})])
            T.Blocks = lambda w: next(seq, wet)
            s, ctx = FakeServer(), {}
            msgs = []
            log = FakeLog()
            log.log = lambda *a: msgs.append(" ".join(map(str, a)))
            res, why = T.plant_and_judge(s, log, ctx, self.copy(), Path("."), self.TPL)
            self.assertIsNone(why)
            self.assertTrue(any("still hold water" in m for m in msgs))
            self.assertTrue(s.cmds[-1].startswith("execute in minecraft:the_nether run forceload remove "))
        finally:
            T.DRAIN_S = old


def time_sleep():
    return T.time.sleep


class Watchdog(unittest.TestCase):
    def test_watchdog_is_five_minutes(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "vendor"))
        import test_server
        self.assertIn("max-tick-time=300000\n", test_server.properties("p.zip", structures=True))
        self.assertIn("max-tick-time=300000\n", test_server.properties("p.zip"))


class ChunkStatus(unittest.TestCase):
    """_wait_full counts a chunk as full from "status" (26.4) or "Status" (26.3)."""
    def wait(self, chunks):
        class W:
            def raw_chunk(self, cx, cz):
                return chunks.get((cx, cz))
        old = T.region_world
        T.region_world = lambda *a: W()
        try:
            return T._wait_full(FakeServer(), Path("."), "minecraft:overworld", list(chunks), timeout=0)
        finally:
            T.region_world = old

    def test_26_4_and_26_3_keys_both_count_as_full(self):
        self.assertTrue(self.wait({(0, 0): {"status": "minecraft:full"}, (0, 1): {"Status": "minecraft:full"}}))

    def test_a_26_4_chunk_alone_counts_as_full(self):
        self.assertTrue(self.wait({(0, 0): {"DataVersion": 5136, "status": "minecraft:full"}}))

    def test_a_chunk_with_neither_key_is_not_full(self):
        self.assertFalse(self.wait({(0, 0): {"status": "minecraft:full"}, (0, 1): {"xPos": 0}}))

    def test_a_26_4_chunk_still_generating_is_not_full(self):
        self.assertFalse(self.wait({(0, 0): {"status": "minecraft:features"}}))

    def test_a_chunk_not_saved_yet_is_not_full(self):
        self.assertFalse(self.wait({(0, 0): None}))


class BiomeNearTest(unittest.TestCase):
    """an edge passes only on a section-bottom cell whose quart above holds the biome."""

    @staticmethod
    def chunk(column, x=0, z=0):
        """column: {y: biome} for the quarts of one x/z column; every other cell holds 'minecraft:plains'."""
        secs = {}
        for y, bio in column.items():
            secs.setdefault(y >> 4, {})[(y & 15) >> 2] = bio
        out = []
        for sy, qs in secs.items():
            cells = ["minecraft:plains"] * 64
            for qy, bio in qs.items():
                cells[(qy << 4) | (((z & 15) >> 2) << 2) | ((x & 15) >> 2)] = bio
            pal = sorted(set(cells))
            bits = max(1, (len(pal) - 1).bit_length())
            per = 64 // bits
            words = [0] * ((64 + per - 1) // per)
            for i, c in enumerate(cells):
                words[i // per] |= pal.index(c) << ((i % per) * bits)
            words = [w - (1 << 64) if w >= (1 << 63) else w for w in words]
            out.append({"Y": sy, "biomes": {"palette": pal, "data": words}})
        return {"sections": out}

    def v(self, column, y, b="z:b", x=0, z=0):
        return T.biome_near(self.chunk(column, x, z), x, y, z, b)[0]

    def test_exact(self):
        self.assertEqual(self.v({64: "z:b"}, 64), "exact")

    def test_edge_at_section_bottom(self):
        self.assertEqual(self.v({64: "minecraft:river", 68: "z:b"}, 64), "edge")

    def test_edge_at_negative_section_bottom(self):
        self.assertEqual(self.v({-64: "minecraft:river", -60: "z:b"}, -64), "edge")

    def test_not_a_section_bottom_fails(self):              # must-fail
        self.assertEqual(self.v({-62: "minecraft:river", -58: "z:b"}, -62), "miss")
        self.assertEqual(self.v({72: "minecraft:river", 76: "z:b"}, 72), "miss")

    def test_two_quarts_away_fails(self):                  # must-fail
        self.assertEqual(self.v({64: "minecraft:river", 68: "minecraft:river", 72: "z:b"}, 64), "miss")

    def test_third_biome_above_fails(self):                # must-fail
        self.assertEqual(self.v({64: "minecraft:river", 68: "minecraft:beach", 60: "z:b"}, 64), "miss")

    def test_missing_section_says_no_data(self):           # must-fail
        verdict, got, note = T.biome_near({"sections": []}, 0, 64, 0, "z:b")
        self.assertEqual((verdict, got), ("miss", None))
        self.assertIn("no saved biome data", note)

    def test_measured_columns_replay(self):                # columns read on a 26.4 server
        cols = {  # biome, locate y, stored y48..y80 step 4
            "minecraft:meadow": "meadow,meadow,meadow,meadow,plains,meadow,meadow,meadow,plains",
            "mypack:new_dimension/cold_mesa": "river,cold_mesa,cold_mesa,cold_mesa,river,cold_mesa,cold_mesa,cold_mesa,river",
            "mypack:new_dimension/cursed_jungle": "cursed_jungle,cursed_jungle,cursed_jungle,cursed_jungle,beach,cursed_jungle,cursed_jungle,cursed_jungle,beach",
            "mypack:new_dimension/pale_woods": "fertile_plains,fertile_plains,pale_woods,pale_woods,fertile_plains,pale_woods,pale_woods,pale_woods,fertile_plains",
            "mypack:new_dimension/cold_forest": ",".join(["cold_forest"] * 9)}
        for b, col in cols.items():
            ns = b.rsplit("/", 1)[0] + "/" if "/" in b else "minecraft:"
            full = lambda n: n if ":" in n else (ns + n if n == b.rsplit("/", 1)[-1].split(":")[-1] else "minecraft:" + n)
            column = {48 + 4 * i: full(n) for i, n in enumerate(col.split(","))}
            want = "exact" if column[64] == b else "edge"
            self.assertEqual(self.v(column, 64, b), want, b)


class NotValidated(unittest.TestCase):
    """A check whose tool is not configured is named in the result, and a release without it is not passed. The rows are
    made by Run.row and s_static themselves: a flag kept in the wrong place passed when rows were written by hand."""

    def rows(self):
        run = types.SimpleNamespace(rows=[], log=lambda *a: None)
        run.row = lambda *a, **k: T.Run.row(run, *a, **k)
        with mock.patch.object(T._config, "path", lambda k: None):
            T.s_static(run, {"zip": Path("x.zip"), "mc": "26.4", "cfg": {}, "extras": []})
        run.row("load", "PASS", "booted")
        return run.rows

    def test_a_round_names_it(self):
        rows = self.rows()
        self.assertEqual(T.exit_code(rows, "round"), 0)
        self.assertRegex(T.verdict_line(rows, "round"), "^result: PASSED; NOT VALIDATED .*: static$")

    def test_a_release_is_not_passed(self):
        rows = self.rows()
        self.assertEqual(T.exit_code(rows, "release"), 1)
        self.assertRegex(T.verdict_line(rows, "release"), "^result: NOT PASSED; NOT VALIDATED .*: static$")

    def test_with_every_check_run_a_release_passes(self):
        rows = [r for r in self.rows() if r["scenario"] != "static"]
        self.assertEqual((T.exit_code(rows, "release"), T.verdict_line(rows, "release")), (0, "result: PASSED"))


if __name__ == "__main__":
    unittest.main()
