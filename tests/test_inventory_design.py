"""Surgical updates (pack_inventory, dp_test diff/presets), worldgen features (per structure), the
design record, the dp_test design row, and save_refs. Each check has its negative: what should fail, fails."""
import ast
import hashlib
import io
import json
import shutil
import socket
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE))
import dp_test as T  # noqa: E402
import pack_inventory as PI  # noqa: E402
import save_refs as SR  # noqa: E402
import design_fixture as TF  # noqa: E402

MCMETA = '{"pack":{"min_format":[94,1],"max_format":[94,1],"description":"x"}}'
QUOTE = "Sam, 2026-11-13: \"it was a mistake, take it out\""


def biome(spawns=None, new=False, feats=None):
    b = {"has_precipitation": True, "temperature": 0.5, "downfall": 0.5, "effects": {},
         "carvers": [], "features": feats or [[], ["ns:rocks"]]}
    sp = spawns or {"monster": [{"type": "minecraft:zombie", "weight": 10, "minCount": 1, "maxCount": 2}]}
    if new:
        b["attributes"] = {"minecraft:gameplay/natural_mob_spawns": {"argument": {"spawn_costs": {}, "spawns_by_category": {
            c: [{"type": s["type"], "weight": s["weight"], "count": {"type": "minecraft:uniform", "min_inclusive": 1,
                                                                      "max_inclusive": 2}} for s in lst]
            for c, lst in sp.items()}}, "modifier": "overlay"}}
    else:
        b["spawners"] = sp
    return json.dumps(b)


def gen(biomes, settings="ns:world"):
    return {"type": "minecraft:overworld", "generator": {"type": "minecraft:noise", "settings": settings, "biome_source": {
        "type": "minecraft:multi_noise", "biomes": [{"biome": b, "parameters": {}} for b in biomes]}}}


def dim(biomes, settings="ns:world"):
    return json.dumps(gen(biomes, settings))


def preset(biomes, nether=None):
    d = {"minecraft:overworld": gen(biomes)}
    if nether:
        d["minecraft:the_nether"] = gen(nether, "minecraft:nether")
    return json.dumps({"dimensions": d})


OLD = {  # a 26.1-style pack: plural folders, configured_feature, spawners in the biome
    "pack.mcmeta": MCMETA, "README.md": "x",
    "data/ns/functions/poi/scan.mcfunction": "say a\nsay b\nsay c\nsay d\n",
    "data/minecraft/tags/functions/tick.json": '{"values":["ns:poi/scan"]}',
    "data/ns/worldgen/configured_feature/rocks.json": '{"type":"minecraft:disk","config":{}}',
    "data/ns/worldgen/placed_feature/rocks.json": '{"feature":"ns:rocks","placement":[]}',
    "data/ns/worldgen/biome/hills.json": biome(),
    "data/ns/dimension/world.json": dim(["ns:hills", "ns:vale"]),
    "data/ns/dimension/deep.json": dim(["ns:ember"], "minecraft:nether"),
    "data/ns/worldgen/world_preset/world.json": preset(["ns:hills", "ns:vale"], nether=["ns:ember"]),
    "data/ns/tags/block/mud.json": '{"values":["#minecraft:convertable_to_mud","minecraft:chain"]}',
    "data/ns/worldgen/template_pool/decor.json": json.dumps({"fallback": "minecraft:empty", "elements": [
        {"weight": 1, "element": {"element_type": "minecraft:feature_pool_element", "feature": "minecraft:pile_hay",
                                  "projection": "rigid"}},
        {"weight": 1, "element": {"element_type": "minecraft:single_pool_element", "location": "ns:lamp",
                                  "projection": "rigid", "processors": "minecraft:empty"}}]}),
    "data/ns/loot_tables/chest.json": json.dumps({"type": "minecraft:chest", "pools": [{"rolls": 1, "entries": [
        {"type": "minecraft:item", "name": "minecraft:diamond"}, {"type": "minecraft:item", "name": "minecraft:emerald"}]}]}),
    "data/ns/advancements/find.json": '{"criteria":{"hills":{},"vale":{}}}',
    "assets/ns/sounds.json": '{"theme": {"sounds": ["ns:theme"]}}',
    "assets/ns/lang/en_us.json": '{"item.ns.key": "Key"}',
}


def renamed(**over):
    """The same pack after Minecraft's own renames (1.21 singular folders, 26.3 feature folder and spawn attribute,
    the value renames)."""
    new = {}
    for n, b in OLD.items():
        n = (n.replace("/functions/", "/function/").replace("tags/functions", "tags/function")
             .replace("configured_feature", "feature").replace("/loot_tables/", "/loot_table/")
             .replace("/advancements/", "/advancement/"))
        new[n] = b
    new["data/ns/worldgen/biome/hills.json"] = biome(new=True)
    new["data/ns/tags/block/mud.json"] = '{"values":["#minecraft:convertible_to_mud","minecraft:iron_chain"]}'
    for k, v in over.items():
        k = k.replace("__", "/")
        if v is None:
            new.pop(k, None)
        else:
            new[k] = v
    return new


class Zips(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="r41_"))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def zipof(self, name, files):
        z = self.d / name
        with zipfile.ZipFile(z, "w") as zf:
            for n, b in files.items():
                zf.writestr(n, b)
        return z


class Inventory(Zips):
    def test_renames_are_not_losses(self):
        r = PI.compare(self.zipof("old.zip", OLD), self.zipof("new.zip", renamed()))
        self.assertEqual(r["lost"], [], r["lost"])

    def test_negative_each_kind_of_loss_is_seen(self):
        cases = {
            "tick entry": ({"data/minecraft/tags/function/tick.json": '{"values":[]}'},
                           "tag-entry tags/function minecraft:tick -> ns:poi/scan"),
            "function": ({"data/ns/function/poi/scan.mcfunction": None}, "res function ns:poi/scan"),
            "preset biome": ({"data/ns/worldgen/world_preset/world.json": preset(["ns:hills"], nether=["ns:ember"])},
                             "preset-biome ns:world minecraft:overworld -> ns:vale"),
            "spawn": ({"data/ns/worldgen/biome/hills.json": biome({"monster": []}, new=True)},
                      "biome-spawn ns:hills monster -> minecraft:zombie"),
            "biome feature": ({"data/ns/worldgen/biome/hills.json": biome(new=True, feats=[[], []])},
                              "biome-feature ns:hills -> ns:rocks"),
            "pool element": ({"data/ns/worldgen/template_pool/decor.json": json.dumps({"elements": []})},
                             "pool-element ns:decor -> feature=minecraft:pile_hay"),
            "loot entry": ({"data/ns/loot_table/chest.json": json.dumps({"pools": [{"entries": [
                {"type": "minecraft:item", "name": "minecraft:diamond"}]}]})}, "loot-entry ns:chest -> minecraft:emerald"),
            "advancement criterion": ({"data/ns/advancement/find.json": '{"criteria":{"hills":{}}}'},
                                      "advancement-criterion ns:find -> vale"),
            "sound": ({"assets/ns/sounds.json": "{}"}, "sound ns:theme"),
            "lang": ({"assets/ns/lang/en_us.json": "{}"}, "lang item.ns.key"),
        }
        for what, (over, item) in cases.items():
            with self.subTest(what):
                new = renamed()
                for k, v in over.items():
                    if v is None:
                        new.pop(k)
                    else:
                        new[k] = v
                r = PI.compare(self.zipof("old.zip", OLD), self.zipof(f"new_{len(what)}.zip", new))
                self.assertIn(item, r["lost"])

    def test_feature_moved_between_steps_is_not_lost(self):
        new = renamed(**{"data__ns__worldgen__biome__hills.json": biome(new=True, feats=[[], [], ["ns:rocks"]])})
        self.assertEqual(PI.compare(self.zipof("o.zip", OLD), self.zipof("n.zip", new))["lost"], [])

    def test_same_bytes_under_a_new_id_is_a_rename(self):
        new = renamed(**{"data__ns__function__poi__scan.mcfunction": None,
                         "data__ns__function__poi__scan2.mcfunction": OLD["data/ns/functions/poi/scan.mcfunction"],
                         "data__minecraft__tags__function__tick.json": '{"values":["ns:poi/scan2"]}'})
        r = PI.compare(self.zipof("o.zip", OLD), self.zipof("n.zip", new))
        self.assertEqual(r["lost"], [])
        self.assertEqual(r["renamed"], [("ns:poi/scan", "ns:poi/scan2")])

    def test_exact_approval_passes_and_unused_approval_is_reported(self):
        new = renamed()
        new.pop("data/ns/function/poi/scan.mcfunction")
        appr = PI.approvals_list([{"item": "res function ns:poi/scan", "quote": QUOTE},
                                  {"item": "res function ns:nothing", "quote": QUOTE}])
        r = PI.compare(self.zipof("old.zip", OLD), self.zipof("new.zip", new), appr)
        self.assertEqual(r["lost"], [])
        self.assertEqual(r["approved"], ["res function ns:poi/scan"])
        self.assertEqual(r["unused_approvals"], ["res function ns:nothing"])

    def test_negative_approvals_that_could_hide_anything_are_refused(self):
        for bad in ({"item": "*", "quote": QUOTE}, {"item": "res *", "quote": QUOTE}, {"item": "res *:*", "quote": QUOTE},
                    {"item": "tag-entry *:*", "quote": QUOTE}, {"item": "res function ns:poi/[a-z]can", "quote": QUOTE},
                    {"item": "foo bar", "quote": QUOTE}, {"item": "res function ns:a", "quote": "approved"},
                    {"item": "res function ns:a"}, {"item": "res function ns:a", "quote": QUOTE, "extra": 1}):
            with self.subTest(bad), self.assertRaises(ValueError):
                PI.approvals_list([bad])

    def test_presets_pair_by_noise_settings_not_file_name(self):
        good = self.zipof("good.zip", renamed())
        self.assertEqual(PI.presets_report(good), ([], []))            # the nether entry pairs with deep, not world
        for name in ("world", "my_world_type"):
            with self.subTest(name):
                z = self.zipof(f"{name}.zip", renamed(**{"data__ns__worldgen__world_preset__world.json": None,
                               f"data__ns__worldgen__world_preset__{name}.json": preset(["ns:hills"], nether=["ns:ember"])}))
                short, _ = PI.presets_report(z)
                self.assertEqual([(s["dimension"], s["missing"]) for s in short], [("minecraft:overworld", ["ns:vale"])])

    def test_unrelated_dimension_with_the_same_settings_is_no_pair(self):
        z = self.zipof("x.zip", renamed(**{"data__ns__dimension__other.json": dim(["ns:a", "ns:b"], "minecraft:overworld"),
                                         "data__ns__worldgen__world_preset__x.json": json.dumps({"dimensions": {
                                             "minecraft:overworld": gen(["ns:x", "ns:y"], "minecraft:overworld")}})}))
        short, unpaired = PI.presets_report(z)
        self.assertEqual(short, [])
        self.assertIn("ns:x", [u["preset"] for u in unpaired])

    def test_rename_in_one_registry_never_hides_a_loss_in_another(self):
        old = {**OLD, "data/ns/predicates/poi/scan.json": '{"condition":"minecraft:random_chance","chance":0.5}'}
        new = renamed(**{"data__ns__function__poi__scan.mcfunction": None,
                         "data__ns__function__poi__scan2.mcfunction": OLD["data/ns/functions/poi/scan.mcfunction"],
                         "data__ns__predicate__poi__scan2.json": '{"condition":"minecraft:random_chance","chance":0.1}',
                         "data__minecraft__tags__function__tick.json": '{"values":["ns:poi/scan2"]}'})
        r = PI.compare(self.zipof("o.zip", old), self.zipof("n.zip", new))
        self.assertIn("res predicate ns:poi/scan", r["lost"])
        self.assertEqual(r["renamed_keyed"], ["ns:poi/scan"])        # a function id: the row WARNs

    def test_malformed_shapes_are_unreadable_items_not_crashes(self):
        new = renamed(**{"data__ns__dimension__world.json": "[1, 2]",
                         "data__ns__worldgen__template_pool__decor.json": '{"elements": {"a": 1}}'})
        z = self.zipof("m.zip", new)
        self.assertIn("unreadable dimension ns:world", PI.inventory(z))
        PI.presets_report(z)

    def test_unpaired_preset_is_reported_not_passed(self):
        z = self.zipof("u.zip", renamed(**{"data__ns__worldgen__world_preset__world.json":
                                          json.dumps({"dimensions": {"minecraft:overworld": gen(["ns:hills"], "ns:other")}})}))
        short, unpaired = PI.presets_report(z)
        self.assertEqual((short, [u["preset"] for u in unpaired]), ([], ["ns:world"]))

    def test_shrinkage_warns_on_lists_functions_and_keys(self):
        new = renamed(**{"data__ns__dimension__world.json": dim(["ns:hills", "ns:vale"])[:-2] + ',"x":1}}',
                         "data__ns__function__poi__scan.mcfunction": "say a\n",
                         "data__ns__worldgen__template_pool__decor.json": json.dumps({"fallback": "minecraft:empty",
                             "elements": json.loads(OLD["data/ns/worldgen/template_pool/decor.json"])["elements"][:1]})})
        s = PI.shrinkage(self.zipof("o.zip", OLD), self.zipof("n.zip", new))
        self.assertTrue(any("commands 4 -> 1" in x for x in s), s)
        self.assertTrue(any("template_pool ns:decor.elements: list 2 -> 1" in x for x in s), s)

    def test_unreadable_zip_is_exit_2(self):
        bad = self.d / "bad.zip"
        bad.write_bytes(b"not a zip")
        out, old = io.StringIO(), sys.stdout
        sys.stdout = out
        try:
            code = PI.main(["compare", str(bad), str(bad)])
        finally:
            sys.stdout = old
        self.assertEqual(code, 2)


class DpTestRows(Zips):
    def run_diff(self, level, cfg, new_files=None, base_files=OLD, pin=True, zip_is_base=False):
        base = self.zipof("base.zip", base_files)
        z = base if zip_is_base else self.zipof("new.zip", new_files or renamed())
        c = {"pack": "p", **cfg}
        if level == "release" and "previous_zip" in cfg and pin:
            c.setdefault("previous_zip_sha1", hashlib.sha1(base.read_bytes()).hexdigest())
        r = T.Run(self.d)
        ctx = {"cfg": c, "zip": z, "level": level, "base": base, "scope": None, "pack_dir": self.d,
               "published": base if cfg.get("previous_zip") else None}
        T.s_diff(r, ctx)
        return r.rows[-1]

    def lost_poi(self):
        new = renamed(CHANGELOG__md=None)
        new.pop("data/ns/function/poi/scan.mcfunction")
        return new

    def test_release_without_published_zip_fails_first_release_passes(self):
        self.assertEqual(self.run_diff("release", {})["verdict"], "FAIL")
        self.assertEqual(self.run_diff("release", {"first_release": True})["verdict"], "PASS")

    def test_release_base_must_be_pinned_and_not_the_zip_itself(self):
        self.assertEqual(self.run_diff("release", {"previous_zip": "x"})["verdict"], "PASS")
        self.assertEqual(self.run_diff("release", {"previous_zip": "x"}, pin=False)["verdict"], "FAIL")
        self.assertEqual(self.run_diff("release", {"previous_zip": "x", "previous_zip_sha1": "0" * 40})["verdict"], "FAIL")
        row = self.run_diff("release", {"previous_zip": "x"}, zip_is_base=True)
        self.assertEqual(row["verdict"], "FAIL")
        self.assertIn("zip under test", row["line"])

    def test_release_loss_fails_round_warns(self):
        row = self.run_diff("release", {"previous_zip": "x"}, new_files=self.lost_poi())
        self.assertEqual(row["verdict"], "FAIL")
        self.assertIn("res function ns:poi/scan", row["line"])
        self.assertEqual(self.run_diff("full", {}, new_files=self.lost_poi())["verdict"], "WARN")

    def test_lost_tick_hook_fails_at_every_level(self):
        new = renamed(**{"data__minecraft__tags__function__tick.json": '{"values":[]}'})
        base = renamed()                                # a 26.3 base, so zip_diff sees the tick file by its 26.3 name
        for level in ("round", "full", "release"):
            with self.subTest(level):
                cfg = {"previous_zip": "x"} if level == "release" else {}
                self.assertEqual(self.run_diff(level, cfg, new_files=new, base_files=base)["verdict"], "FAIL")

    def test_approval_must_be_pinned_used_and_in_the_changelog(self):
        base_sha = hashlib.sha1(self.zipof("base.zip", OLD).read_bytes()).hexdigest()
        ok = {"item": "res function ns:poi/scan", "quote": QUOTE, "changelog": "Removed the POI scan",
              "previous_zip_sha1": base_sha}
        told = {**self.lost_poi(), "CHANGELOG.md": "## 2.0\n- Removed the POI scan\n"}
        cases = {"good": ([ok], told, "PASS"),
                 "not in changelog": ([ok], self.lost_poi(), "FAIL"),
                 "pinned elsewhere": ([{**ok, "previous_zip_sha1": "1" * 40}], told, "FAIL"),
                 "unused extra": ([ok, {**ok, "item": "res function ns:never"}], told, "FAIL")}
        for what, (appr, files, want) in cases.items():
            with self.subTest(what):
                row = self.run_diff("release", {"previous_zip": "x", "removals_approved": appr}, new_files=files)
                self.assertEqual(row["verdict"], want, row)
        self.assertIn("res function ns:poi/scan", self.run_diff(
            "release", {"previous_zip": "x", "removals_approved": [ok]}, new_files=told)["line"])

    def test_every_edition_is_compared(self):
        ed_old, ed_new = self.zipof("ed_old.zip", OLD), self.zipof("ed_new.zip", self.lost_poi())
        row = self.run_diff("release", {"previous_zip": "x", "editions": [
            {"zip": str(ed_new), "previous_zip": str(ed_old),
             "previous_zip_sha1": hashlib.sha1(ed_old.read_bytes()).hexdigest()}]})
        self.assertEqual(row["verdict"], "FAIL")
        self.assertIn("ed_new.zip", row["line"])

    def test_renamed_tick_function_is_not_a_lost_hook(self):
        base = renamed()
        new = renamed(**{"data__ns__function__poi__scan.mcfunction": None,
                         "data__ns__function__poi__scan2.mcfunction": OLD["data/ns/functions/poi/scan.mcfunction"],
                         "data__minecraft__tags__function__tick.json": '{"values":["ns:poi/scan2"]}'})
        row = self.run_diff("full", {}, new_files=new, base_files=base)
        self.assertEqual(row["verdict"], "WARN", row)    # not a lost hook (no FAIL), but a function id others call
        self.assertIn("renamed ids others hold: ns:poi/scan", row["line"])
        gone = renamed(**{"data__ns__function__poi__scan.mcfunction": None,
                          "data__ns__function__poi__scan2.mcfunction": OLD["data/ns/functions/poi/scan.mcfunction"],
                          "data__minecraft__tags__function__tick.json": '{"values":[]}'})
        self.assertEqual(self.run_diff("full", {}, new_files=gone, base_files=base)["verdict"], "FAIL")   # tag emptied

    def test_design_row_honours_design_rules_json(self):
        z = self.zipof("p.zip", renamed())
        (self.d / "design_rules.json").write_text(json.dumps({"kind": "mechanic"}),
                                               encoding="utf-8")
        r = T.Run(self.d)
        T.s_design(r, {"zip": z, "pack_dir": self.d, "cfg": {"first_release": True}})
        self.assertEqual(r.rows[-1]["verdict"], "PASS", r.rows[-1])

    def test_corrupt_kept_base_warns_below_release(self):
        bad = self.d / "base.zip"
        z = self.zipof("new.zip", renamed())
        bad.write_bytes(b"not a zip")
        r = T.Run(self.d)
        T.s_diff(r, {"cfg": {"pack": "p"}, "zip": z, "level": "round", "base": bad, "scope": None, "pack_dir": self.d})
        self.assertEqual(r.rows[-1]["verdict"], "WARN", r.rows[-1])

    def test_unbuilt_edition_warns_below_release(self):
        r = T.Run(self.d)
        T.s_presets(r, {"zip": self.zipof("g.zip", renamed()), "level": "round", "pack_dir": self.d,
                        "cfg": {"editions": [{"zip": "dist/none_*.zip"}]}})
        self.assertEqual(r.rows[-1]["verdict"], "WARN")

    def test_changelog_line_must_be_a_real_line(self):
        base_sha = hashlib.sha1(self.zipof("base.zip", OLD).read_bytes()).hexdigest()
        for text, want in (("a", "FAIL"), ("Removed the POI scan", "PASS")):
            appr = [{"item": "res function ns:poi/scan", "quote": QUOTE, "changelog": text, "previous_zip_sha1": base_sha}]
            files = {**self.lost_poi(), "CHANGELOG.md": "## 2.0\nabc\n- Removed the POI scan\n"}
            with self.subTest(text):
                self.assertEqual(self.run_diff("release", {"previous_zip": "x", "removals_approved": appr},
                                               new_files=files)["verdict"], want)

    def test_presets_row(self):
        r = T.Run(self.d)
        for name, files in (("g.zip", renamed()), ("s.zip", renamed(**{"data__ns__worldgen__world_preset__world.json":
                                                                         preset(["ns:hills"], nether=["ns:ember"])}))):
            T.s_presets(r, {"zip": self.zipof(name, files), "cfg": {}, "pack_dir": self.d})
        self.assertEqual([x["verdict"] for x in r.rows[-2:]], ["PASS", "FAIL"])

    def test_design_row_fails_without_a_legacy_quote(self):
        z = self.zipof("p.zip", renamed())
        for cfg, want in (({"first_release": True}, "FAIL"), ({}, "FAIL"),
                          ({"design_legacy": {"quote": "Sam, 2026-11-13: \"ship the fix\""}}, "WARN")):
            r = T.Run(self.d)
            T.s_design(r, {"zip": z, "pack_dir": self.d, "cfg": cfg})
            self.assertEqual(r.rows[-1]["verdict"], want, (cfg, r.rows[-1]))

    def test_negative_test_file_cannot_skip_the_surgical_rows_or_approve_loosely(self):
        base = {"pack": "p", "zip": "dist/p.zip", "build_types": ["village"]}
        for bad in ({"skip": [{"scenario": "diff", "why": "x"}]}, {"skip": [{"scenario": "presets", "why": "x"}]},
                    {"skip": [{"scenario": "design", "why": "x"}]},
                    {"removals_approved": [{"item": "res *:*", "quote": QUOTE}]}, {"first_release": "yes"},
                    {"previous_zip_sha1": "abc"}, {"editions": [{"zip": "a", "oops": 1}]}):
            p = self.d / "dp_test.json"
            p.write_text(json.dumps({**base, **bad}), encoding="utf-8")
            with self.subTest(bad), self.assertRaises(T.BadFile):
                T.load_test(p)
        p.write_text(json.dumps({**base, "first_release": None, "previous_zip_sha1": None}), encoding="utf-8")
        T.load_test(p)                                  # the init draft's nulls load
        for level in ("round", "full", "release"):
            self.assertIn("presets", T.LEVELS[level])
        self.assertIn("design", T.LEVELS["release"])
        self.assertTrue(set(T.LEVELS["release"]) <= set(T.ORDER))

    def test_research_and_design_never_ship(self):
        self.assertTrue("research/x.png".startswith(T.BAD_ROOTS) and "design/a.md".startswith(T.BAD_ROOTS))


class FrameworkRules(TF.Pack):
    def run_check(self, z=None):
        z = TF.fc.Zip(str(z or self.build()))
        rep = TF.fc.Report(TF.fc.validate_decl(self.decl))
        TF.fc.run_check(TF.fc.features, rep, z)
        TF.fc.run_check(TF.fc.design, rep, str(self.packdir))
        rep.finish()
        return rep.rows

    def test_15_every_structure_needs_reachable_features(self):
        rows = self.run_check()
        self.assertEqual(sorted(r["subject"] for r in rows if r["id"] == "15" and r["verdict"] == "PASS"),
                         ["t:crypt", "t:keep"])
        for i in range(5):                              # the crypt's rooms stop pointing at the decor pool
            self.T(f"room_{i}", [5, 1, 5], TF.room(i))
        rows = self.run_check()
        self.assertEqual([r["subject"] for r in self.fails(rows, "15")], ["t:crypt"])
        self.assertIn("1 of 2", next(r for r in rows if r["id"] == "15.count")["detail"])

    def test_15_an_orphan_decor_pool_is_not_enough(self):
        for h in (10, 14, 20):
            self.T(f"tower_{h}", [1, h, 1], TF.column(h))
        for i in range(5):
            self.T(f"room_{i}", [5, 1, 5], TF.room(i))
        self.assertEqual(len(self.fails(self.run_check(), "15")), 2)

    def test_16_each_missing_design_file_fails(self):
        for rel, cid in (("research/findings.md", "16.findings"), ("design/PALETTE.md", "16.palette"),
                         ("design/MISSING.md", "16.missing"), ("design/APPROVAL.md", "16.approval")):
            with self.subTest(rel):
                (self.packdir / rel).unlink()
                self.assertTrue(self.fails(self.run_check(), cid))
                TF.design_record(self.packdir)
        shutil.rmtree(self.packdir / "design" / "sketches")
        self.assertTrue(self.fails(self.run_check(), "16.sketches"))

    def test_16_filler_references_fail(self):
        refs = self.packdir / "research" / "refs"
        cases = {"tiny": lambda i: TF.png(8, 8), "duplicates": lambda i: TF.png(400, 400)}
        for what, make in cases.items():
            with self.subTest(what):
                for i in range(3):
                    (refs / f"ref_{i}.png").write_bytes(make(i))
                self.assertTrue(self.fails(self.run_check(), "16.research"))
        TF.design_record(self.packdir)
        (refs / "SOURCES.md").write_text("nothing named\n", encoding="utf-8")
        self.assertTrue(self.fails(self.run_check(), "16.research"))

    def test_15_exempted_structure_and_aliases(self):
        for i in range(5):
            self.T(f"room_{i}", [5, 1, 5], TF.room(i))
        self.decl = {**self.decl, "exempt": [{"rule": "15", "subject": "t:crypt",
                                               "quote": 'Sam, 2026-11-13: "the crypt is fine bare"'}]}
        rows = self.run_check()
        self.assertFalse(self.fails(rows, "15"))
        self.assertNotEqual(next(r for r in rows if r["id"] == "15.count")["verdict"], "FAIL")
        self.decl = {k: v for k, v in self.decl.items() if k != "exempt"}
        self.json["data/t/worldgen/structure/crypt.json"]["pool_aliases"] = [
            {"type": "minecraft:direct", "alias": "t:crypt_decor", "target": "t:decor"}]
        for i in range(5):
            self.T(f"room_{i}", [5, 1, 5], TF.room(i), block_nbt={(0, 0, 0): {"pool": "t:crypt_decor"}})
        self.assertFalse(self.fails(self.run_check(), "15"))

    def test_16_fake_png_and_empty_sketches_fail(self):
        refs = self.packdir / "research" / "refs"
        fake = TF.fc.PNG + b"\x00\x00\x00\x0dIHDR" + (500).to_bytes(4, "big") * 2 + b"\x08\x02\x00\x00\x00" + b"\0" * 4
        for i in range(3):
            (refs / f"ref_{i}.png").write_bytes(fake + bytes([i]) * 1200)
        self.assertTrue(self.fails(self.run_check(), "16.research"))
        TF.design_record(self.packdir)
        (self.packdir / "design/sketches/plan.svg").write_bytes(b"")
        self.assertTrue(self.fails(self.run_check(), "16.sketches"))

    def test_16_a_generic_verdict_fails(self):
        TF.design_record(self.packdir, verdict="generic")
        self.assertTrue(self.fails(self.run_check(), "16.special"))

class FakeResp:
    def __init__(self, ctype, data, fail=None):
        self.headers, self._d, self.fail = {"Content-Type": ctype}, io.BytesIO(data), fail

    def read(self, n=-1):
        if self.fail:
            raise self.fail
        return self._d.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, ctype, data, fail=None):
        self.ctype, self.data, self.fail = ctype, data, fail

    def open(self, req, timeout=None):
        return FakeResp(self.ctype, self.data, self.fail)


PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def public(host, port, proto=0):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


def private(host, port, proto=0):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]


class SaveRefs(Zips):
    def save(self, refs, opener, resolve=public, cap=1 << 20, **kw):
        return SR.save(refs, self.d, cap, opener, resolve, **kw)

    def test_saves_a_png_with_its_source(self):
        saved, refused = self.save([{"url": "https://e.org/a.png", "page": "https://e.org/", "credit": "E",
                                     "note": "north gate"}], FakeOpener("image/png", PNG))
        self.assertEqual((len(saved), refused), (1, []))
        self.assertTrue((self.d / "research/refs/01_north_gate.png").is_file())
        self.assertIn("https://e.org/", (self.d / "research/refs/SOURCES.md").read_text(encoding="utf-8"))

    def test_negative_refusals(self):
        cases = {"html": ("https://e.org/x", FakeOpener("text/html", b"<html>"), public),
                 "svg": ("https://e.org/x.svg", FakeOpener("image/svg+xml", b"<svg onload=x>"), public),
                 "lying png": ("https://e.org/x.png", FakeOpener("image/png", b"MZ\x90\x00 not a png"), public),
                 "too big": ("https://e.org/big.png", FakeOpener("image/png", PNG + b"\0" * 4096), public),
                 "http": ("http://e.org/a.png", FakeOpener("image/png", PNG), public),
                 "loopback host": ("https://e.org/a.png", FakeOpener("image/png", PNG), private)}
        for what, (url, op, res) in cases.items():
            with self.subTest(what):
                saved, refused = SR.save([{"url": url}], self.d / what.replace(" ", "_"), 1024, op, res)
                self.assertEqual(saved, [])
                self.assertEqual(len(refused), 1)

    def test_one_bad_reference_never_stops_the_run(self):
        class Mixed:
            n = 0

            def open(self, req, timeout=None):
                Mixed.n += 1
                if Mixed.n == 2:
                    import http.client
                    return FakeResp("image/png", PNG, http.client.IncompleteRead(b""))
                return FakeResp("image/png", PNG + bytes([Mixed.n]))
        refs = [{"url": f"https://e.org/{i}.png", "note": f"r{i}"} for i in range(3)]
        saved, refused = self.save(refs, Mixed())
        self.assertEqual((len(saved), len(refused)), (2, 1))
        self.assertEqual((self.d / "research/refs/SOURCES.md").read_text(encoding="utf-8").count("- `"), 2)

    def test_numbers_continue_and_nothing_is_overwritten_or_saved_twice(self):
        out = self.d / "research" / "refs"
        out.mkdir(parents=True)
        (out / "03_old.png").write_bytes(PNG + b"old")
        saved, refused = self.save([{"url": "https://e.org/a.png", "note": "a"},
                                    {"url": "https://e.org/a.png", "note": "a"}], FakeOpener("image/png", PNG))
        self.assertEqual([n for n, _ in saved], ["04_a.png"])
        self.assertEqual(len(refused), 1)
        self.assertEqual((out / "03_old.png").read_bytes(), PNG + b"old")

    def test_fields_cannot_forge_a_sources_line(self):
        self.save([{"url": "https://e.org/a.png", "note": "a\n- `99_fake.png`: forged", "credit": "x\r\ny"}],
                  FakeOpener("image/png", PNG))
        text = (self.d / "research/refs/SOURCES.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("\n- `"), 1)

    def test_run_caps(self):
        class Distinct:
            n = 0

            def open(self, req, timeout=None):
                Distinct.n += 1
                return FakeResp("image/png", PNG + bytes([Distinct.n]))
        saved, refused = self.save([{"url": f"https://e.org/{i}.png"} for i in range(5)], Distinct(), max_files=2)
        self.assertEqual((len(saved), len(refused)), (2, 3))


if __name__ == "__main__":
    unittest.main()
