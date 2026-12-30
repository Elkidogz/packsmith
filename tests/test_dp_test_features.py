"""dp_test features census and biomes scenario, without a server: feature signatures from feature JSON (26.3 shapes:
{"id": ...} states, string states, nested and inline placed features, block_state_provider references, predicates
left out), the census box and template exclusion, the per-structure verdict, dimension membership and the saved
chunk's biome palette."""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dp_test as T  # noqa: E402

VANILLA = T.vanilla_reports("26.3")


def make_zip(files: dict) -> Path:
    d = Path(tempfile.mkdtemp(prefix="packsmith_"))
    z = d / "p.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("pack.mcmeta", "{}")
        for n, v in files.items():
            zf.writestr(n, json.dumps(v))
    return z


PACK = {
    "data/t/worldgen/placed_feature/hay.json": {"feature": "t:hay", "placement": [
        {"type": "minecraft:block_predicate_filter", "predicate": {"type": "minecraft:matching_blocks",
                                                                   "blocks": "minecraft:diamond_block"}}]},
    "data/t/worldgen/feature/hay.json": {"type": "minecraft:block_pile", "state_provider": {
        "type": "minecraft:simple_state_provider", "state": {"id": "minecraft:hay_block", "properties": {"axis": "y"}}}},
    "data/t/worldgen/feature/sel.json": {"type": "minecraft:random_selector", "config": {
        "features": [{"chance": 0.5, "feature": "t:hay"}],
        "default": {"feature": {"type": "minecraft:simple_block", "config": {"to_place": {"id": "minecraft:melon"}}},
                    "placement": []}}},
    "data/t/worldgen/feature/rock.json": {"type": "minecraft:block_blob", "state": "minecraft:mossy_cobblestone",
                                          "can_place_on": {"type": "minecraft:matching_blocks",
                                                           "blocks": "minecraft:emerald_block"}},
    "data/t/worldgen/feature/dirtonly.json": {"type": "minecraft:simple_block", "to_place": {"id": "minecraft:dirt"}},
    "data/t/worldgen/feature/ore.json": {"type": "minecraft:ore", "targets": [
        {"target": {"predicate_type": "minecraft:block_match", "block": "minecraft:gold_block"},
         "state": {"Name": "minecraft:coal_ore"}}]},
}


class SigTests(unittest.TestCase):
    def setUp(self):
        self.s = T.Sigs([make_zip(PACK)], "26.3")

    def test_pack_feature_through_placed(self):
        self.assertEqual(self.s.of("t:hay"), frozenset({"hay_block"}))      # the predicate's diamond is not placed

    def test_nested_and_inline(self):
        self.assertEqual(self.s.of("t:sel"), frozenset({"hay_block", "melon"}))

    def test_string_state_and_predicate_skipped(self):
        self.assertEqual(self.s.of("t:rock"), frozenset({"mossy_cobblestone"}))

    def test_rule_test_skipped_legacy_name(self):
        self.assertEqual(self.s.of("t:ore"), frozenset({"coal_ore"}))

    def test_terrain_only_is_empty_and_missing_is_none(self):
        self.assertEqual(self.s.of("t:dirtonly"), frozenset())
        self.assertIsNone(self.s.of("t:no_such_feature"))

    @unittest.skipUnless((VANILLA / "data/minecraft/worldgen/feature/acacia.json").is_file(), "no vanilla reports")
    def test_vanilla(self):
        self.assertEqual(self.s.of("minecraft:pile_hay"), frozenset({"hay_block"}))
        self.assertEqual(self.s.of("minecraft:acacia"), frozenset({"acacia_log", "acacia_leaves"}))
        self.assertIn("amethyst_block", self.s.of("minecraft:amethyst_geode"))


class FakeBlocks:
    """cells() over a dict of placed blocks."""

    def __init__(self, cells):
        self.c = cells

    def get(self, x, y, z):
        return self.c.get((x, y, z), "minecraft:air")

    def cells(self, pieces, pred):
        return [(x, y, z, s) for (x, y, z), s in self.c.items() if pred(s)]


class OneTpl:
    def __init__(self, cells):
        self.cells = cells

    def get(self, loc):
        return self.cells


def fpiece(fid, at=(0, 64, 0)):
    x, y, z = at
    return {"BB": [x, y, z, x, y, z], "pool_element": {"element_type": "minecraft:feature_pool_element",
                                                       "feature": fid, "projection": "rigid"}}


class CensusTests(unittest.TestCase):
    def setUp(self):
        self.s = T.Sigs([make_zip(PACK)], "26.3")

    def test_counts_inside_box_only(self):
        b = FakeBlocks({(1, 64, 0): "minecraft:hay_block", (0, 66, 2): "minecraft:hay_block[axis=x]",
                        (30, 64, 0): "minecraft:hay_block", (0, 64, 0): "minecraft:dirt"})
        fc = T.feature_census([fpiece("t:hay")], OneTpl({}), b, self.s)
        self.assertEqual(fc["t:hay"]["blocks"], 2)
        self.assertEqual(fc["t:hay"]["pieces"], 1)

    def test_template_held_block_not_counted(self):
        tp = {"BB": [0, 64, 0, 4, 70, 4], "pool_element": {"element_type": "minecraft:single_pool_element",
                                                           "location": "t:barn"}, "PosX": 0, "PosY": 64, "PosZ": 0}
        b = FakeBlocks({(1, 64, 0): "minecraft:hay_block"})
        fc = T.feature_census([tp, fpiece("t:hay")], OneTpl({(1, 0, 0): "minecraft:hay_block"}), b, self.s)
        self.assertEqual(fc["t:hay"]["blocks"], 0)

    def test_dimension_terrain_taken_out(self):
        z = make_zip(dict(PACK, **{
            "data/t/dimension/w.json": {"generator": {"type": "minecraft:noise", "settings": "t:ns"}},
            "data/t/worldgen/noise_settings/ns.json": {"default_block": {"id": "minecraft:blackstone"},
                                                       "default_fluid": {"id": "minecraft:lava"},
                                                       "material_rule": {"type": "minecraft:block", "result_state": {
                                                           "id": "minecraft:basalt"}}},   # the 26.3 key
            "data/t/worldgen/feature/leg.json": {"type": "minecraft:simple_block", "to_place": {
                "type": "minecraft:weighted", "entries": [{"data": {"id": "minecraft:blackstone"}, "weight": 3},
                                                          {"data": {"id": "minecraft:basalt"}, "weight": 1}]}},
            "data/t/worldgen/feature/sul.json": {"type": "minecraft:simple_block", "to_place": {"id": "minecraft:sponge"}}}))
        s = T.Sigs([z], "26.3")
        terr = s.terrain("t:w")
        self.assertTrue({"blackstone", "basalt", "lava"} <= terr)
        b = FakeBlocks({(1, 64, 0): "minecraft:blackstone", (2, 64, 0): "minecraft:sponge"})
        fc = T.feature_census([fpiece("t:leg"), fpiece("t:sul")], OneTpl({}), b, s, terr)
        self.assertEqual(fc["t:leg"]["sig"], [])                 # only terrain: cannot be told, never a FAIL
        self.assertEqual(fc["t:sul"]["blocks"], 1)
        self.assertEqual(T.features_row("t:v", fc, 2)[0], "PASS")

    @unittest.skipUnless((VANILLA / "data/minecraft/worldgen/noise_settings/overworld.json").is_file(), "no reports")
    def test_vanilla_overworld_terrain_reads_material_rule(self):
        terr = T.Sigs([make_zip({})], "26.3").terrain("minecraft:overworld")
        self.assertTrue({"sandstone", "terracotta"} & terr, sorted(terr)[:20])

    @unittest.skipUnless((VANILLA / "data/minecraft/worldgen/biome/forest.json").is_file(), "no vanilla reports")
    def test_natural_and_shared_blocks_are_not_evidence(self):
        s = T.Sigs([make_zip(PACK)], "26.3")
        nat = s.natural("minecraft:overworld")
        self.assertIn("oak_log", nat)                            # forest trees grow oak on their own
        b = FakeBlocks({(1, 64, 0): "minecraft:oak_log", (2, 64, 0): "minecraft:hay_block"})
        fc = T.feature_census([fpiece("minecraft:oak"), fpiece("t:hay")], OneTpl({}), b, s, frozenset(), nat)
        self.assertEqual(fc["minecraft:oak"]["sig"], [])          # cannot tell, never PASS on a natural oak
        two = T.feature_census([fpiece("t:hay"), fpiece("t:sel", (40, 64, 0))], OneTpl({}), b, s)
        self.assertEqual((two["t:hay"]["sig"], two["t:sel"]["sig"]), ([], ["melon"]))   # hay is shared

    def test_list_pool_element_features_are_seen(self):
        pe = {"element_type": "minecraft:list_pool_element", "elements": [
            {"element_type": "minecraft:single_pool_element", "location": "t:x"},
            {"element_type": "minecraft:feature_pool_element", "feature": "t:hay"}]}
        self.assertEqual(T.element_features(pe), ["t:hay"])
        b = FakeBlocks({(1, 64, 0): "minecraft:hay_block"})
        fc = T.feature_census([{"BB": [0, 64, 0, 0, 64, 0], "pool_element": pe}], OneTpl({}), b, T.Sigs([make_zip(PACK)]))
        self.assertEqual(fc["t:hay"]["blocks"], 1)

    @unittest.skipUnless((VANILLA / "reports/blocks.json").is_file(), "no vanilla reports")
    def test_block_named_like_its_feature_and_skipped_keys(self):
        self.assertIn("glow_lichen", T.Sigs([make_zip({})], "26.3").of("minecraft:glow_lichen"))

    def test_reduced_signature_never_fails(self):
        """pile_pumpkin minus natural pumpkin leaves only jack_o_lantern; zero of it is chance."""
        live = {"t:pp": {"pieces": 3, "blocks": 0, "names": {}, "sig": ["jack_o_lantern"], "first": None,
                         "chance": 1.0, "reduced": True}}
        self.assertEqual(T.features_row("t:taiga", live, 1)[0], "WARN")
        whole = {"t:pp": dict(live["t:pp"], reduced=False)}
        self.assertEqual(T.features_row("t:taiga", whole, 1)[0], "FAIL")

    def test_rarity_models_chance(self):
        """a 1-in-20 feature in 3 pieces placing nothing is chance, not a dead feature."""
        z = make_zip(dict(PACK, **{"data/t/worldgen/placed_feature/rare.json": {
            "feature": "t:hay", "placement": [{"type": "minecraft:rarity_filter", "chance": 20}]}}))
        s = T.Sigs([z], "26.3")
        self.assertAlmostEqual(s.chance("t:rare"), 0.05)
        self.assertEqual(s.chance("t:hay"), 1.0)
        fc = T.feature_census([fpiece("t:rare")] * 3, OneTpl({}), FakeBlocks({}), s)
        self.assertEqual(T.features_row("t:v", fc, 1)[0], "WARN")
        fc = T.feature_census([fpiece("t:hay")] * 3, OneTpl({}), FakeBlocks({}), s)
        self.assertEqual(T.features_row("t:v", fc, 1)[0], "FAIL")

    def test_merge_copies_that_disagree(self):
        """copy order must not decide the verdict."""
        a = {"t:a": {"pieces": 1, "blocks": 0, "names": {}, "sig": [], "first": None, "chance": 1.0, "reduced": True}}
        b = {"t:a": {"pieces": 4, "blocks": 0, "names": {}, "sig": ["hay_block"], "first": None, "chance": 1.0,
                     "reduced": False}}
        v1 = T.features_row("t:v", T.merge_census(T.merge_census({}, a), b), 1)[0]
        v2 = T.features_row("t:v", T.merge_census(T.merge_census({}, b), a), 1)[0]
        self.assertEqual((v1, v2), ("WARN", "WARN"))

    @unittest.skipUnless((VANILLA / "data/minecraft/worldgen/biome/forest.json").is_file(), "no vanilla reports")
    def test_natural_for_a_preset_source_dimension(self):
        """a pack dimension with a preset biome source lists no biome: use vanilla's."""
        z = make_zip({"data/t/dimension/p.json": {"generator": {"type": "minecraft:noise", "biome_source": {
            "type": "minecraft:multi_noise", "preset": "minecraft:overworld"}}}})
        self.assertIn("oak_log", T.Sigs([z], "26.3").natural("t:p"))

    def test_unreadable_pools_are_not_no_feature(self):
        """."""
        self.assertIsNone(T.reachable_feature_count(Path(tempfile.gettempdir()) / "no_such.zip", "t:x"))
        self.assertIn("could not be read", T.features_row("t:v", {}, None)[1])

    def test_never_joined_pool_fails(self):
        class JigTpl:
            def jigsaws(self, loc):
                return [("t:legs", "minecraft:empty", "down_south")] * 5

            def pool(self, pid):
                return {"elements": [{"weight": 1, "element": {"element_type": "minecraft:feature_pool_element",
                                                               "feature": "t:hay"}}]}
        pieces = [{"pool_element": {"element_type": "minecraft:single_pool_element", "location": "t:goblet"}}]
        tries = T.merge_tries(T.feature_pool_tries(pieces, JigTpl()), T.feature_pool_tries(pieces, JigTpl()))
        self.assertEqual((tries["t:legs"]["tries"], tries["t:legs"]["p"]), (10, 1.0))
        v, line = T.features_row("t:goblet", {}, 1, tries)
        self.assertEqual(v, "FAIL")
        self.assertIn("minecraft:empty down_south", line)
        few = {"t:legs": dict(tries["t:legs"], tries=3)}             # 3 tries: chance, not a FAIL
        self.assertEqual(T.features_row("t:goblet", {}, 1, few)[0], "WARN")
        placed = {"t:hay": {"pieces": 2, "blocks": 4, "names": {"hay_block": 4}, "sig": ["hay_block"], "first": None}}
        self.assertEqual(T.features_row("t:goblet", placed, 1, tries)[0], "PASS")

    def test_row_fail_pass_warn(self):
        dead = {"t:hay": {"pieces": 3, "blocks": 0, "names": {}, "sig": ["hay_block"], "first": None}}
        live = {"t:hay": {"pieces": 3, "blocks": 9, "names": {"hay_block": 9}, "sig": ["hay_block"], "first": [1, 2, 3]}}
        self.assertEqual(T.features_row("t:v", dead, 2)[0], "FAIL")
        one = {"t:hay": dict(dead["t:hay"], pieces=1)}          # one rejected piece is a WARN
        self.assertEqual(T.features_row("t:v", one, 2)[0], "WARN")
        self.assertEqual(T.features_row("t:v", live, 2)[0], "PASS")
        self.assertEqual(T.features_row("t:v", {}, 2)[0], "WARN")
        self.assertEqual(T.features_row("t:v", {}, 0)[0], "INFO")
        blind = {"t:d": {"pieces": 1, "blocks": 0, "names": {}, "sig": [], "first": None}}
        self.assertEqual(T.features_row("t:v", blind, 1)[0], "INFO")
        both = T.merge_census(T.merge_census({}, dead), live)
        self.assertEqual((both["t:hay"]["pieces"], both["t:hay"]["blocks"]), (6, 9))


class BiomeTests(unittest.TestCase):
    def test_dimension_membership(self):
        z = make_zip({
            "data/t/worldgen/biome/a.json": {}, "data/t/worldgen/biome/b.json": {}, "data/t/worldgen/biome/c.json": {},
            "data/t/dimension/w.json": {"generator": {"biome_source": {"type": "minecraft:multi_noise",
                                                                        "biomes": [{"biome": "t:a", "parameters": {}}]}}},
            "data/t/dimension/f.json": {"generator": {"biome_source": {"type": "minecraft:fixed", "biome": "t:b"}}},
            "data/t/worldgen/world_preset/p.json": {"dimensions": {"minecraft:overworld": {"generator": {
                "biome_source": {"type": "minecraft:checkerboard", "biomes": "#t:pre"}}}}},
            "data/t/tags/worldgen/biome/pre.json": {"values": ["t:c"]}})
        self.assertEqual(T.pack_biomes(z), ["t:a", "t:b", "t:c"])
        dims, presets = T.dimension_biomes([z])
        self.assertEqual(dims, {"t:w": {"t:a"}, "t:f": {"t:b"}})
        self.assertEqual(presets, {"t:p": {"minecraft:overworld": {"t:c"}}})

    def test_biome_at_palette(self):
        pal = ["t:a", "t:b", "t:c"]                 # 3 entries -> 2 bits, 32 per long
        vals = [0] * 64
        i = (((70 & 15) >> 2) << 4) | (((9 & 15) >> 2) << 2) | ((5 & 15) >> 2)
        vals[i] = 2
        words = []
        for w in range(2):
            v = 0
            for k in range(32):
                v |= vals[w * 32 + k] << (k * 2)
            words.append(v - (1 << 64) if v >= 1 << 63 else v)   # NBT longs are signed
        ch = {"sections": [{"Y": 70 >> 4, "biomes": {"palette": pal, "data": words}}]}
        self.assertEqual(T.biome_at(ch, 5, 70, 9), "t:c")
        self.assertEqual(T.biome_at(ch, 0, 70, 0), "t:a")
        self.assertEqual(T.biome_at({"sections": [{"Y": 4, "biomes": {"palette": ["t:x"]}}]}, 0, 70, 0), "t:x")
        self.assertIsNone(T.biome_at({}, 0, 70, 0))

    def test_levels_and_scope(self):
        for lv in T.LEVELS.values():
            self.assertLess(lv.index("census"), lv.index("features"))
            self.assertIn("biomes", lv)
        old = make_zip({"data/t/worldgen/biome/a.json": {"x": 1}})
        new = make_zip({"data/t/worldgen/biome/a.json": {"x": 2}})
        self.assertTrue(T.change_scope(new, old)["biomes"])


if __name__ == "__main__":
    unittest.main()
