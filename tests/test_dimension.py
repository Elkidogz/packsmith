"""vanilla_data.py (vanilla 26.3 from the jar) and dimension_new.py (a pack-owned dimension scaffold). Each check has
its negative. Needs a server jar (the server_jar setting); skipped without it."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import dimension_new as DN  # noqa: E402
import vanilla_data as VD  # noqa: E402

HAVE_JAR = VD.JAR is not None and VD.JAR.is_file()


@unittest.skipUnless(HAVE_JAR, "no server jar configured")
class VanillaData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = VD.Vanilla()

    def test_measured_folders(self):
        r = self.v.registries()
        self.assertRegex(self.v.version, r"^26\.[3-9]")
        for k in ("worldgen/feature", "worldgen/carver", *VD.NEW_263):
            self.assertGreater(r.get(k, 0), 0, k)
        for old in ("worldgen/configured_feature", "worldgen/configured_carver"):
            self.assertNotIn(old, r)                          # negative: the 26.2 names are gone
        self.assertEqual(sorted(self.v.dimensions()), ["overworld", "the_end", "the_nether"])

    def test_shapes(self):
        f = self.v.get("worldgen/feature", "ore_iron")
        self.assertNotIn("config", f)
        self.assertEqual(f["targets"][0]["state"], "minecraft:iron_ore")
        ns = self.v.get("worldgen/noise_settings", "minecraft:overworld")
        self.assertIn("material_rule", ns)
        self.assertNotIn("surface_rule", ns)

    def test_missing(self):
        with self.assertRaises(KeyError):
            self.v.get("worldgen/configured_feature", "ore_iron")
        self.assertEqual(VD.main(["list", "worldgen/configured_feature"]), 1)

    def test_fill(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "worldgen/feature").mkdir(parents=True)
            (d / "worldgen/feature/ore_iron.json").write_text('{"changed": true}', encoding="utf-8")
            c = self.v.fill(d)
            self.assertEqual(c["differs_kept"], 1)            # a differing file is never overwritten
            self.assertEqual(json.loads((d / "worldgen/feature/ore_iron.json").read_text()), {"changed": True})
            self.assertTrue((d / "worldgen/material_rule/overworld.json").is_file())
            self.assertTrue((d / "dimension/overworld.json").is_file())
            again = self.v.fill(d)
            self.assertEqual(again["wrote"], 0)               # idempotent
            self.assertEqual(self.v.fill(d, force=True)["wrote"], 1)


@unittest.skipUnless(HAVE_JAR, "no server jar configured")
class DimensionNew(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = VD.Vanilla()
        cls.blocks = DN.blocks_of(cls.v)

    def build(self, *specs, ns="tst", dim="mire"):
        return DN.build(ns, dim, [DN.parse_biome(s) for s in specs], self.v, self.blocks)

    def test_scaffold(self):
        out = self.build("fen=swamp,top=mud,under=mud,water=#112233", "grove=mangrove_swamp,top=moss_block,under=dirt",
                         "moor=plains,top=coarse_dirt,under=dirt,shore=gravel,cliff=tuff")
        dim = out["data/tst/dimension/mire.json"]
        self.assertEqual(dim["type"], "tst:mire")
        pts = dim["generator"]["biome_source"]["biomes"]
        listed = [p["biome"] for p in pts]
        self.assertEqual(listed, ["tst:mire/fen", "tst:mire/grove", "tst:mire/moor"])   # every biome is in the dimension
        self.assertEqual(out["data/tst/tags/worldgen/biome/has_structure/mire.json"]["values"], listed)
        self.assertEqual(out["data/tst/worldgen/noise_settings/mire.json"]["material_rule"], "tst:mire")
        fen = out["data/tst/worldgen/biome/mire/fen.json"]
        self.assertEqual(fen["effects"]["water_color"], "#112233")
        self.assertEqual(fen["attributes"]["minecraft:visual/water_fog_color"], "#232317")   # vanilla swamp's, kept
        moor = out["data/tst/worldgen/biome/mire/moor.json"]                                  # plains has none: filled
        self.assertEqual(moor["attributes"]["minecraft:visual/water_fog_color"], moor["effects"]["water_color"])
        moor_rule = json.dumps(out["data/tst/worldgen/material_rule/mire.json"])
        for want in ('"biome_is": "tst:mire/moor"', '"minecraft:steep"', '"minecraft:tuff"', '"minecraft:gravel"',
                     "minecraft:not_underwater", "minecraft:under_floor"):
            self.assertIn(want, moor_rule)
        for axis in ("temperature", "humidity", "erosion"):                   # the user's BIOME_01: three varied axes
            self.assertEqual(len({p["parameters"][axis] for p in pts}), 3, axis)
        self.assertEqual([p["parameters"]["temperature"] for p in pts], [-0.6667, 0.0, 0.6667])

    def test_refusals(self):
        for kwargs, specs in (({"ns": "minecraft"}, ["a=swamp,top=mud,under=mud"]),
                              ({}, []),
                              ({}, ["a=swamp,top=mud,under=mud", "a=forest,top=mud,under=mud"]),
                              ({}, ["a=no_such_biome,top=mud,under=mud"]),
                              ({}, ["a=swamp,top=no_such_block,under=mud"])):
            with self.subTest(kwargs=kwargs, specs=specs), self.assertRaises(DN.Refused):
                self.build(*specs, **kwargs)
        for bad in ("noequals", "a=swamp,top=mud,under=mud,water=blue", "a=swamp,top=mud,under=mud,colour=#112233",
                    "A B=swamp,top=mud,under=mud", "a=swamp,top=mud"):                  # last: SURF_01 needs under=
            with self.subTest(spec=bad), self.assertRaises(DN.Refused):
                DN.parse_biome(bad)

    def test_write_refuses_overwrite(self):
        out = self.build("fen=swamp,top=mud,under=mud")
        with tempfile.TemporaryDirectory() as d:
            files = DN.write(out, d, "t")
            self.assertIn("pack.mcmeta", files)
            meta = json.loads((Path(d) / "pack.mcmeta").read_text())
            self.assertEqual(meta["pack"]["min_format"], DN.PACK_FORMAT)
            with self.assertRaises(DN.Refused):
                DN.write(out, d, "t")
            DN.write(out, d, "t", force=True)


@unittest.skipUnless(HAVE_JAR, "no server jar configured")
class WorldgenRules(unittest.TestCase):
    """the user's rules: the scaffold passes every checked rule; each broken shape fails its own rule."""

    @classmethod
    def setUpClass(cls):
        cls.v = VD.Vanilla()
        cls.out = DN.build("tst", "mire", [DN.parse_biome(s) for s in (
            "fen=swamp,top=mud,under=mud", "grove=mangrove_swamp,top=moss_block,under=mud", "moor=plains,top=coarse_dirt,under=dirt")],
            cls.v, DN.blocks_of(cls.v))

    def rows(self, out):
        with tempfile.TemporaryDirectory() as d:
            DN.write(out, d, "t")
            pack = WR.Pack(d)
            return WR.check(pack, "tst:mire", pack.dims()["tst:mire"])

    def test_scaffold_passes(self):
        rows = self.rows(self.out)
        self.assertEqual([r for r, (st, _) in rows.items() if st == "FAIL"], [])
        self.assertEqual(rows["BIOME_03"][0], "LOOK")                          # width needs a map, never claimed

    def test_each_fault_fails_its_rule(self):
        import copy
        cases = {
            "BIOME_01": lambda o: [p["parameters"].update(humidity=0.0, erosion=0.0)
                                   for p in o["data/tst/dimension/mire.json"]["generator"]["biome_source"]["biomes"]],
            "SURF_02": lambda o: o.__setitem__("data/tst/worldgen/material_rule/mire.json", json.loads(
                json.dumps(o["data/tst/worldgen/material_rule/mire.json"]).replace('"minecraft:steep"', '"minecraft:hole"'))),
            "ATMOS_02": lambda o: o["data/tst/dimension_type/mire.json"].update(height=380),
            "ATMOS_01": lambda o: o["data/tst/worldgen/biome/mire/fen.json"]["effects"].update(water_color=4159204),
        }
        for rule, breaker in cases.items():
            out = copy.deepcopy(self.out)
            breaker(out)
            with self.subTest(rule=rule):
                self.assertEqual(self.rows(out)[rule][0], "FAIL")


@unittest.skipUnless(HAVE_JAR, "no server jar configured")
class GateBR3(unittest.TestCase):
    """'s findings, each pinned."""

    @classmethod
    def setUpClass(cls):
        cls.v = VD.Vanilla()
        cls.blocks = DN.blocks_of(cls.v)

    def build(self, specs, **kw):
        return DN.build("tst", "mire", [DN.parse_biome(s) for s in specs], self.v, self.blocks, **kw)

    def rows(self, out, extra=None):
        with tempfile.TemporaryDirectory() as d:
            DN.write(out, d, "t")
            for rel, body in (extra or {}).items():
                p = Path(d) / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(body), encoding="utf-8")
            pack = WR.Pack(d)
            return WR.check(pack, "tst:mire", pack.dims()["tst:mire"])

    def test_1_fog_sky_reach_the_biomes(self):
        out = self.build(["a=swamp,top=mud,under=mud", "b=plains,top=mud,under=mud,sky=#010203"], fog="#ff0000", sky="#00ff00")
        a, b = out["data/tst/worldgen/biome/mire/a.json"], out["data/tst/worldgen/biome/mire/b.json"]
        self.assertEqual(a["attributes"]["minecraft:visual/sky_color"], "#00ff00")     # swamp's own #78a7ff replaced
        self.assertEqual(a["attributes"]["minecraft:visual/fog_color"], "#ff0000")
        self.assertEqual(b["attributes"]["minecraft:visual/sky_color"], "#010203")     # a biome's own flag still wins

    def test_2_biome_is_not_expanded(self):
        out = self.build(["a=swamp,top=mud,under=mud", "b=plains,top=mud,under=mud", "c=forest,top=mud,under=mud"])
        # a material rule that shares a biome's id must not replace the biome_is value
        rows = self.rows(out, {"data/tst/worldgen/material_rule/mire/a.json": {"type": "minecraft:block", "result_state": "minecraft:stone"}})
        self.assertEqual([rows[r][0] for r in ("SURF_01", "SURF_02", "SURF_03")], ["PASS"] * 3)

    def test_3_feat02_bare_id_and_tag_of_tags(self):
        out = self.build(["a=swamp,top=mud,under=mud"])
        hut = {"type": "minecraft:jigsaw", "step": "surface_structures", "project_start_to_heightmap": "NONE"}
        for biomes, tags in (("tst:mire/a", {}),
                             ("#tst:outer", {"data/tst/tags/worldgen/biome/outer.json": {"values": ["#tst:has_structure/mire"]}})):
            with self.subTest(biomes=biomes):
                rows = self.rows(out, {"data/tst/worldgen/structure/hut.json": dict(hut, biomes=biomes), **tags})
                self.assertEqual(rows["FEAT_02"][0], "FAIL")

    def test_5_terrain01_is_look_and_axes_differ(self):
        out = self.build(["a=swamp,top=mud,under=mud", "b=plains,top=mud,under=mud", "c=forest,top=mud,under=mud"])
        ns = out["data/tst/worldgen/noise_settings/mire.json"]
        ns["noise_router"]["final_density"] = {"type": "minecraft:noise", "noise": "minecraft:jagged", "xz_scale": 1.0, "y_scale": 0.0}
        self.assertEqual(self.rows(out)["TERRAIN_01"][0], "LOOK")
        pts = out["data/tst/dimension/mire.json"]["generator"]["biome_source"]["biomes"]
        hum = [p["parameters"]["humidity"] for p in pts]
        ero = [p["parameters"]["erosion"] for p in pts]
        self.assertNotEqual(hum, ero)                                                   # three biomes: three orders

    def test_adv1_no_path_escape(self):
        for ns, dim, spec in (("tst", "a/../../../x", "a=swamp,top=mud,under=mud"),
                              ("tst", "mire", "../../zz=swamp,top=mud,under=mud"), ("..", "mire", "a=swamp,top=mud,under=mud")):
            with self.subTest(ns=ns, dim=dim, spec=spec), self.assertRaises(DN.Refused):
                DN.build(ns, dim, [DN.parse_biome(spec)], self.v, self.blocks)

    def test_adv5_second_dimension_keeps_pack_mcmeta(self):
        with tempfile.TemporaryDirectory() as d:
            DN.write(self.build(["a=swamp,top=mud,under=mud"]), d, "first")
            (Path(d) / "pack.mcmeta").write_text('{"pack": {"description": "mine", "min_format": [121, 0], "max_format": [121, 0]}}')
            other = DN.build("tst", "other", [DN.parse_biome("b=plains,top=mud,under=mud")], self.v, self.blocks)
            DN.write(other, d, "second")                                                # no --force needed
            self.assertIn('"mine"', (Path(d) / "pack.mcmeta").read_text())

    def test_adv2_checkerboard_and_flat(self):
        out = self.build(["a=swamp,top=mud,under=mud", "b=plains,top=mud,under=mud"])
        dim = out["data/tst/dimension/mire.json"]
        dim["generator"]["biome_source"] = {"type": "minecraft:checkerboard", "biomes": ["tst:mire/a", "tst:mire/b"]}
        self.assertEqual(self.rows(out)["SURF_01"][0], "PASS")                        # biomes read, not "no pack biomes"
        dim["generator"] = {"type": "minecraft:flat", "settings": {"layers": [], "biome": "tst:mire/a"}}
        rows = self.rows(out)
        self.assertEqual({rows[r][0] for r in ("TERRAIN_01", "TERRAIN_02", "SURF_01")}, {"N/A"})

    def test_adv8_light_nan_refused(self):
        with self.assertRaises(DN.Refused):
            self.build(["a=swamp,top=mud,under=mud"], light=float("nan"))

    def test_7_exit_codes(self):
        out = self.build(["a=swamp,top=mud,under=mud", "b=plains,top=mud,under=mud", "c=forest,top=mud,under=mud"])
        with tempfile.TemporaryDirectory() as d:
            DN.write(out, d, "t")
            self.assertEqual(WR.main([d]), 0)
            self.assertEqual(WR.main([d, "--dim", "tst:nope"]), 2)
            self.assertEqual(WR.main([str(Path(d) / "missing.zip")]), 3)
            p = Path(d) / "data/tst/worldgen/material_rule/mire.json"
            p.write_text(p.read_text(encoding="utf-8").replace('"minecraft:steep"', '"minecraft:hole"'), encoding="utf-8")
            self.assertEqual(WR.main([d]), 1)                                            # SURF_02 is weight 9
            (Path(d) / "data/tst/dimension/mire.json").write_text("{bad json,}", encoding="utf-8")
            self.assertEqual(WR.main([d]), 3)                                            # parse error is not a FAIL


import worldgen_rules as WR  # noqa: E402

if __name__ == "__main__":
    unittest.main()
