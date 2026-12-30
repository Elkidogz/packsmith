"""Tests for the maze, mob and loot area: proc/maze.py (labyrinth carve, contract openings, the model BFS), the
Nether castle example's mazes.py (24 keep_maze variants; T13, T15, T17) and assets.py (loot tiers, the trial spec, the
mob pieces and aliases; T15, T16), plus the vendored labyrinth's drift test. Stdlib unittest + numpy; offline (no
server). Every refusal is tested by a variant or a spec that must be refused.
"""
import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
EXAMPLE = HERE.parent / "examples" / "nether_castle"
for _p in (EXAMPLE, SCRIPTS, SCRIPTS / "vendor", SCRIPTS / "vendor" / "anvil"):
    sys.path.insert(0, str(_p))

import assets  # noqa: E402
import contract as C  # noqa: E402
import mazes  # noqa: E402
import _config  # noqa: E402
import scaffold_trial  # noqa: E402
import structure_writer as SW  # noqa: E402
from _versions import target  # noqa: E402
from anvil import nbt  # noqa: E402
from proc import maze  # noqa: E402

VANILLA = _config.path("vanilla_reports", "26.4")
VANILLA_OK = VANILLA is not None and (VANILLA / "reports" / "registries.json").exists()


# ---------------------------------------------------------------- proc/maze.py
class TestMazeLib(unittest.TestCase):
    OPEN = [("n", 1), ("n", 8), ("s", 4)]

    def test_labyrinth_carve_joins_fixed_openings_on_every_seed(self):
        """T17: tile_maze spans every cell, so any border opening set is joined; 200 seeds, braid on."""
        for seed in range(200):
            g = maze.carve_labyrinth(10, 8, seed, self.OPEN, braid=0.1, straight=0.3 + (seed % 4) / 10)
            self.assertEqual(g.shape, (21, 17))
            self.assertTrue(maze.solvable(g, self.OPEN), seed)
            self.assertFalse(g[0::2, 0::2].any(), "a wall post was opened")

    def test_from_walls_refuses_a_wall_between_non_neighbours(self):
        with self.assertRaises(ValueError):
            maze.from_walls(3, 3, {frozenset({(0, 0), (2, 0)})})
        with self.assertRaises(ValueError):
            maze.from_walls(3, 3, set(), [("e", 5)])

    def test_openings_from_the_contract_slot(self):
        self.assertEqual(maze.openings_from_cells(C.SLOTS["keep_maze"].size, C.SLOTS["keep_maze"].openings), self.OPEN)
        with self.assertRaises(ValueError):          # an even coordinate is a wall post, never a doorway
            maze.openings_from_cells((21, 3, 17), [(4, 0)])
        with self.assertRaises(ValueError):          # an even-sided volume is not a 2-cell-pitch maze
            maze.openings_from_cells((20, 3, 17), [(3, 0)])

    def test_walk_check_treats_every_footprint_as_solid(self):
        B = np.full((5, 3, 3), SW.AIR, np.uint16)
        B[:, :, 0] = B[:, :, 2] = 5                    # a 1-wide corridor along x at z 1
        ok, bad = maze.walk_check(B, [(0, 1), (4, 1)])
        self.assertTrue(ok)
        B[2, 1, 1] = 6                                 # a skull on the path at head height
        ok, bad = maze.walk_check(B, [(0, 1), (4, 1)])
        self.assertFalse(ok)
        self.assertEqual(bad, [(4, 1)])
        B[0, 0, 1] = 6
        self.assertEqual(maze.walk_check(B, [(0, 1), (4, 1)]), (False, [(0, 1)]))

    def test_backtracker_api_unchanged(self):
        g = maze.build(8, 11, 3, [("w", 2), ("e", 9)])
        self.assertTrue(maze.solvable(g, [("w", 2), ("e", 9)]))


# ---------------------------------------------------------------- examples/nether_castle/mazes.py
class TestMazeRooms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pal = SW.Palette()
        cls.rooms = mazes.variants(cls.pal)
        cls.wall = cls.pal.state(mazes.WALL)

    def test_24_distinct_variants_every_one_passes(self):
        self.assertEqual(len(self.rooms), 24)
        self.assertEqual(len({hashlib.sha256(r["B"].tobytes()).hexdigest() for r in self.rooms}), 24)
        for r in self.rooms:
            self.assertEqual(mazes.check(r, self.pal), [], r["name"])

    def test_volume_and_openings_come_from_the_contract(self):
        """T13: openings are the slot's, every opening and the cell inside it walkable (contract rule 2)."""
        self.assertEqual(mazes.OPENINGS, tuple(C.SLOTS["keep_maze"].openings))
        for r in self.rooms:
            self.assertEqual(r["B"].shape, C.SLOTS["keep_maze"].size)
            for x, z in mazes.OPENINGS:
                for cx, cz in ((x, z), mazes.inside_cell(x, z)):
                    self.assertTrue((r["B"][cx, :2, cz] == SW.AIR).all(), (r["name"], cx, cz))

    def test_model_bfs_joins_every_opening_with_footprints_solid(self):
        for r in self.rooms:
            self.assertEqual(maze.walk_check(r["B"], mazes.OPENINGS), (True, []), r["name"])
            self.assertTrue(all(v is not None for v in r["info"]["path"].values()))

    def test_braiding_adds_loops(self):
        """10% braiding: a perfect maze opens exactly cells - 1 internal walls; braided variants open more."""
        cells = mazes.CW * mazes.CD
        extra = []
        for r in self.rooms:
            g = r["grid"]
            internal = sum(int(g[x, z]) for x in range(1, mazes.W - 1) for z in range(1, mazes.D - 1) if (x + z) % 2)
            self.assertGreaterEqual(internal, cells - 1, r["name"])
            extra.append(internal - (cells - 1))
        self.assertGreater(sum(1 for e in extra if e), 0, extra)
        self.assertLessEqual(max(extra), 6, extra)

    def test_chests_only_in_post_braid_dead_ends_with_air_above(self):
        n = 0
        for r in self.rooms:
            ends = {(2 * a + 1, 2 * b + 1) for a, b in maze.dead_ends(r["grid"])}
            for (x, y, z), be in r["be"].items():
                n += 1
                self.assertEqual(self.pal.name(int(r["B"][x, y, z])), "minecraft:chest")
                self.assertEqual((y, int(r["B"][x, 1, z])), (0, SW.AIR))
                self.assertIn((x, z), ends)
                self.assertEqual(be["LootTable"], C.LOOT["common"])
            self.assertTrue(1 <= r["info"]["chests"] <= 3)
        self.assertGreater(n, 24)

    def test_no_mob_slot_only_the_connector_on_a_wall_post(self):
        """T15: no spawners or mob jigsaws in the maze; the connector's final_state is its wall post's block."""
        for r in self.rooms:
            self.assertEqual(list(r["jig"]), [tuple(C.SLOTS["keep_maze"].anchor)])
            o, j = r["jig"][tuple(C.SLOTS["keep_maze"].anchor)]
            self.assertEqual((o, j["name"], j["pool"]), ("down_north", C.room_name("keep_maze"), "minecraft:empty"))
            x, y, z = C.SLOTS["keep_maze"].anchor
            self.assertEqual(j["final_state"], self.pal.string(int(r["B"][x, y, z])))
            names = {self.pal.name(int(i)) for i in np.unique(r["B"])}
            self.assertFalse(names & {"minecraft:spawner", "minecraft:trial_spawner", "minecraft:lava"})

    # --- negative cases: each must be refused
    def mutant(self, i=0):
        r = self.rooms[i]
        return dict(r, B=r["B"].copy(), be=dict(r["be"]), jig=dict(r["jig"]))

    def test_a_variant_that_walls_an_opening_is_refused(self):
        for x, z in mazes.OPENINGS:
            m = self.mutant()
            m["B"][x, 0, z] = self.wall
            errs = mazes.check(m, self.pal)
            self.assertTrue(any(f"opening {(x, z)}" in e for e in errs), errs)
            self.assertTrue(any("BFS" in e for e in errs), errs)

    def test_the_build_refuses_a_carve_that_strands_an_opening(self):
        real = maze.carve_labyrinth

        def walled(*a, **k):
            g = real(*a, **k)
            g[9, 16] = False                             # the turret door's border block
            return g
        with mock.patch.object(maze, "carve_labyrinth", walled):
            with self.assertRaisesRegex(ValueError, r"maze variant 0 refused: .*opening \(9, 16\)"):
                mazes.variant(0, SW.Palette())

    def test_a_footprint_on_the_path_is_refused(self):
        m = self.mutant(1)
        cut = None
        for x in range(1, mazes.W - 1):                  # find a corridor cell whose loss cuts an opening off
            for z in range(1, mazes.D - 1):
                if (x, z) in mazes.OPENINGS or (m["B"][x, :, z] != SW.AIR).any():
                    continue
                B = m["B"].copy()
                B[x, 0, z] = self.wall
                if not maze.walk_check(B, mazes.OPENINGS)[0]:
                    cut = (x, z)
                    break
            if cut:
                break
        self.assertIsNotNone(cut)
        m["B"][cut[0], 0, cut[1]] = self.pal.state("minecraft:bone_block", axis="x")
        self.assertTrue(any("BFS" in e for e in mazes.check(m, self.pal)))

    def test_a_chest_off_a_dead_end_or_under_a_block_is_refused(self):
        m = self.mutant(2)
        (x, y, z), be = next(iter(m["be"].items()))
        m["B"][x, 1, z] = self.wall
        self.assertTrue(any("air above" in e for e in mazes.check(m, self.pal)))
        m = self.mutant(2)
        free = next((a, b) for a in range(1, mazes.W, 2) for b in range(1, mazes.D, 2)
                    if (m["B"][a, :, b] == SW.AIR).all() and (a, b) not in
                    {(2 * p + 1, 2 * q + 1) for p, q in maze.dead_ends(m["grid"])})
        m["B"][free[0], 0, free[1]] = self.pal.state("minecraft:chest", facing="north", type="single", waterlogged="false")
        m["be"][(free[0], 0, free[1])] = {"id": "minecraft:chest", "LootTable": C.LOOT["common"]}
        self.assertTrue(any("not in a dead end" in e for e in mazes.check(m, self.pal)))

    def test_a_mob_slot_or_a_fluid_is_refused(self):
        m = self.mutant(3)
        x, z = next((2 * a + 1, 2 * b + 1) for a, b in maze.dead_ends(m["grid"]))
        m["jig"][(x, 0, z)] = assets.mob_slot("guard")
        self.assertTrue(any("no mob slots" in e for e in mazes.check(m, self.pal)))
        m = self.mutant(3)
        m["B"][x, 0, z] = self.pal.state("minecraft:lava", level="0")
        self.assertTrue(any("minecraft:lava" in e for e in mazes.check(m, self.pal)))
        m = self.mutant(3)
        m["B"][x, 0, z] = self.pal.state("minecraft:polished_blackstone_wall", up="true", north="low", south="none",
                                         east="none", west="none", waterlogged="false")
        self.assertTrue(any("polished_blackstone_wall" in e for e in mazes.check(m, self.pal)))

    def test_templates_and_pool(self):
        tgt = target("26.3")
        out = mazes.files(tgt)
        pool_rel = "data/packsmith_nc/worldgen/template_pool/rooms/keep_maze.json"
        self.assertEqual(f"{C.NS}:rooms/keep_maze", C.SLOTS["keep_maze"].pool)
        pool = json.loads(out[pool_rel])
        self.assertEqual(len(pool["elements"]), 24)
        self.assertEqual({e["element"]["processors"] for e in pool["elements"]}, {"minecraft:empty"})   # T5
        nbts = sorted(k for k in out if k.endswith(".nbt"))
        self.assertEqual(len(nbts), 24)
        _, root = nbt.load(out[nbts[0]])
        t = nbt.to_py(root)
        self.assertEqual(t["size"], [21, 3, 17])
        self.assertEqual(t["DataVersion"], tgt.data_version)
        pal = nbt.palette(root)
        jigs = [b for b in t["blocks"] if pal[b["state"]]["id"] == "minecraft:jigsaw"]
        self.assertEqual([(b["pos"], b["nbt"]["name"]) for b in jigs], [([10, 0, 8], C.room_name("keep_maze"))])
        chests = [b for b in t["blocks"] if pal[b["state"]]["id"] == "minecraft:chest"]
        self.assertTrue(chests and all(b["nbt"]["LootTable"] == C.LOOT["common"] for b in chests))
        self.assertEqual(len(t["blocks"]), 21 * 3 * 17)          # every cell written: the room clears its volume


# ---------------------------------------------------------------- examples/nether_castle/assets.py
@unittest.skipUnless(VANILLA_OK, "the vanilla_reports setting is not set")
class TestAssets(unittest.TestCase):
    def test_data_dir_is_current(self):
        want = assets.data_files()
        have = {p.relative_to(EXAMPLE).as_posix(): p.read_bytes() for p in (EXAMPLE / "data").rglob("*") if p.is_file()}
        self.assertEqual(sorted(have), sorted(want), "run: python examples/nether_castle/assets.py write")
        for rel, data in want.items():
            self.assertEqual(have[rel], data, rel)

    def test_loot_is_the_26_3_shape(self):
        for lt, t in assets.loot_tables().items():
            self.assertEqual(assets.loot_shape_errors(lt, t), [], lt)
        bad = {"type": "minecraft:chest", "pools": [{"rolls": 1, "entries": [
            {"type": "minecraft:item", "name": "minecraft:stone", "functions": [{"function": "minecraft:set_count", "count": 2}]}]}]}
        self.assertEqual(len(assets.loot_shape_errors("bad", bad)), 2)

    def test_tiers_keep_the_demo_items(self):
        t = assets.loot_tables()
        names = lambda lt: sorted(e["name"] for p in t[lt]["pools"] for e in p["entries"] if e["type"] == "minecraft:item")  # noqa: E731
        self.assertEqual(len(names(C.LOOT["common"])), 13)
        self.assertEqual(len(names(C.LOOT["armory"])), 16)
        self.assertIn("minecraft:netherite_upgrade_smithing_template", names(C.LOOT["treasury"]))
        self.assertEqual(len(t[assets.ELITE]["pools"][0]["entries"]), 4)

    def test_trial_spec_passes_and_bad_specs_are_refused(self):
        van = scaffold_trial.Vanilla("26.3")
        loot = set(assets.loot_tables())
        self.assertEqual(scaffold_trial.validate(assets.TRIAL_SPEC, "26.3", van, loot), [])
        bad = copy.deepcopy(assets.TRIAL_SPEC)
        bad["spawners"][0]["normal"]["spawn_potentials"][0]["data"]["entity"]["HandItems"] = []
        self.assertTrue(any("" in e for e in scaffold_trial.validate(bad, "26.3", van, loot)))
        bad = copy.deepcopy(assets.TRIAL_SPEC)
        bad["spawners"][0]["normal"]["loot_tables_to_eject"][1]["data"] = "packsmith_nc:spawners/missing"
        self.assertTrue(any("does not exist" in e for e in scaffold_trial.validate(bad, "26.3", van, loot)))

    def test_patrol_spawners_follow_t15(self):
        have = scaffold_trial.Vanilla("26.3").loot | set(assets.loot_tables())
        self.assertEqual(assets.ANY_LIGHT, {"min_inclusive": 0, "max_inclusive": 15})     # T15, pinned literally
        for theme in C.MOB_THEMES:
            self.assertEqual(assets.patrol_errors(assets.patrol_be(theme), have), [], theme)
            for i, p in enumerate(assets.patrol_be(theme)["SpawnPotentials"]):
                self.assertEqual(list(p["data"]["entity"]), ["id"], (theme, i))
                if p["data"]["entity"]["id"] == "minecraft:piglin":
                    self.assertEqual(p["data"]["equipment"]["loot_table"], "packsmith_nc:equipment/piglin_crossbow")
        be = assets.patrol_be("warband")
        be["SpawnPotentials"][0]["data"]["entity"]["HandItems"] = [{"id": "minecraft:crossbow"}]
        self.assertTrue(any("exactly ['id']" in e for e in assets.patrol_errors(be, have)))
        be = assets.patrol_be("garrison")
        be["SpawnData"]["custom_spawn_rules"]["block_light_limit"] = {"min_inclusive": 0, "max_inclusive": 7}
        self.assertTrue(any("block_light_limit" in e for e in assets.patrol_errors(be, have)))
        be = assets.patrol_be("warband")
        be["SpawnData"]["equipment"]["loot_table"] = "packsmith_nc:equipment/nothing"
        self.assertTrue(any("does not exist" in e for e in assets.patrol_errors(be, have)))

    def test_mob_pieces_follow_the_contract(self):
        files, bes = assets.trial_build()
        for theme in C.MOB_THEMES:
            for role in C.MOB_ROLES:
                pal = SW.Palette()
                p = assets.mob_piece(theme, role, pal, bes)
                self.assertEqual(p["B"].shape, (1, 2, 1))
                o, j = p["jig"][(0, 0, 0)]
                self.assertEqual((o, j["name"], j["final_state"]), ("down_north", assets.MOB_TARGET, C.PEDESTAL_TOP))
                be = p["be"][(0, 1, 0)]
                if role == "patrol":
                    self.assertEqual(pal.name(int(p["B"][0, 1, 0])), "minecraft:spawner")
                else:
                    self.assertEqual(pal.name(int(p["B"][0, 1, 0])), "minecraft:trial_spawner")
                    for cfg in (be["normal_config"], be["ominous_config"]):
                        ns, path = cfg.split(":", 1)
                        self.assertIn(f"data/{ns}/trial_spawner/{path}.json", files)

    def test_mob_templates_read_back(self):
        """The written .nbt, not the model: jigsaw at y 0 (name, final_state, facing down), spawner + BE at y 1."""
        out = assets.mob_files()
        self.assertEqual(sum(k.endswith(".nbt") for k in out), 24)
        self.assertEqual(sum(k.endswith(".json") for k in out), 27)          # 24 pools + 3 alias pools
        for theme, role in (("warband", "guard"), ("brood", "patrol")):
            _, root = nbt.load(out[f"data/packsmith_nc/structure/mobs/{theme}/{role}.nbt"])
            t, pal = nbt.to_py(root), nbt.palette(root)
            self.assertEqual(t["size"], [1, 2, 1])
            by_y = {b["pos"][1]: b for b in t["blocks"]}
            self.assertEqual((pal[by_y[0]["state"]]["id"], pal[by_y[0]["state"]]["properties"]),
                             ("minecraft:jigsaw", {"orientation": "down_north"}))
            self.assertEqual((by_y[0]["nbt"]["name"], by_y[0]["nbt"]["final_state"]), (assets.MOB_TARGET, C.PEDESTAL_TOP))
            spawner = pal[by_y[1]["state"]]["id"]
            if role == "patrol":
                self.assertEqual(spawner, "minecraft:spawner")
                self.assertEqual(set(by_y[1]["nbt"]["SpawnData"]["entity"]), {"id"})
            else:
                self.assertEqual(spawner, "minecraft:trial_spawner")
                self.assertEqual(by_y[1]["nbt"]["normal_config"], f"packsmith_nc:castle/{role}_{theme}/normal")

    def test_mob_slot_and_aliases(self):
        o, j = assets.mob_slot("elite", "east")
        self.assertEqual((o, j["target"], j["pool"], j["final_state"]),
                         ("up_east", assets.MOB_TARGET, C.mob_alias("elite"), C.PEDESTAL))
        with self.assertRaises(ValueError):
            assets.mob_slot("boss")
        groups = assets.POOL_ALIASES[0]["groups"]
        self.assertEqual(assets.POOL_ALIASES[0]["type"], "minecraft:random_group")
        self.assertEqual(len(groups), 8)
        weights = [g["weight"] for g in groups]                               # item 8: a third non-Nether
        self.assertEqual(weights, [2, 2, 2, 2, 1, 1, 1, 1])
        self.assertAlmostEqual(sum(weights[4:]) / sum(weights), 1 / 3)
        for g, theme in zip(groups, C.MOB_THEMES):
            self.assertEqual({d["alias"]: d["target"] for d in g["data"]},
                             {C.mob_alias(r): f"{C.NS}:mobs/{theme}/{r}" for r in C.MOB_ROLES})
        self.assertEqual(assets.SPAWN_OVERRIDES["monster"], {"bounding_box": "piece", "spawns": []})

    def test_no_breeze_and_pillagers_on_patrol_only(self):
        """item 8: a breeze's wind charges flipped puzzle levers and opened the door in 6.0 s; a pillager on a trial
        spawner sticks it active in light. Every theme states all three roles."""
        for theme, roles in assets.MOBS.items():
            self.assertEqual(set(roles), set(C.MOB_ROLES), theme)
            for role, mobs in roles.items():
                ids = [m[0] for m in mobs]
                self.assertNotIn("minecraft:breeze", ids, theme)
                if role != "patrol":
                    self.assertNotIn("minecraft:pillager", ids, theme)

    def test_key_chest_and_vault_share_one_components_dict(self):
        files, bes = assets.trial_build()
        key = json.loads(files["data/packsmith_nc/loot_table/castle/keys/castle_key.json"])
        comps = key["pools"][0]["entries"][0]["modifier"]["components"]
        self.assertEqual(comps, bes["vault_treasury"]["nbt"]["config"]["key_item"]["components"])
        self.assertEqual(assets.loot_tables()[C.KEY_LOOT]["pools"][0]["entries"][0],
                         {"type": "minecraft:loot_table", "value": assets.key_loot_id("castle_key")})
        state, be = assets.vault("elite", "west", bes)
        self.assertEqual(state, "minecraft:vault[facing=west,ominous=true,vault_state=inactive]")
        self.assertEqual(be["config"]["loot_table"], "packsmith_nc:vaults/elite")

    def test_stage_passes_offline_and_a_missing_table_fails(self):
        tmp = Path(tempfile.mkdtemp(prefix="packsmith_assets_"))
        try:
            out, res = assets.stage(tmp / "stage")
            self.assertTrue(all(r[2] for r in res), [r for r in res if not r[2]])
            (out / "data/packsmith_nc/loot_table/spawners/guard.json").unlink()
            res = assets.offline_checks(out, {}, assets.trial_build()[1])
            r5 = [r for r in res if r[0] == "R5"]
            self.assertFalse(r5[0][2])
            self.assertIn("packsmith_nc:spawners/guard", r5[0][3])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- vendor/ice/labyrinth.py
if __name__ == "__main__":
    unittest.main()
