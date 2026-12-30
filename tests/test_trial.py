"""Tests for scaffold_trial and trial_readback (stdlib unittest, offline). The in-game proof is trial_readback.py on a server."""
import copy
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import _config  # noqa: E402
import scaffold_trial  # noqa: E402
import trial_readback  # noqa: E402

sys.path.insert(0, str(SCRIPTS / "vendor"))
import structure_writer  # noqa: E402

TSPEC = HERE.parent / "templates" / "trial_spec.example.json"
TOKEN = "PLANTED.tok3n-ÿ-Zz9_secret"   # includes a non-ASCII (Latin-1) character


def run(fn, *argv):
    buf = io.StringIO()
    try:
        with redirect_stdout(buf), redirect_stderr(buf):
            code = fn(list(argv))
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
        buf.write(str(e))
    return code, buf.getvalue()


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dpk_r3_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestScaffoldTrial(Temp):
    def spec(self):
        return json.loads(TSPEC.read_text(encoding="utf-8"))

    def go(self, spec, *extra):
        p = self.tmp / "spec.json"
        p.write_text(json.dumps(spec), encoding="utf-8")
        return run(scaffold_trial.main, str(p), "--out", str(self.tmp / "out"), *extra)

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_example_writes_one_line_setblocks_and_shared_key_components(self):
        code, out = self.go(self.spec())
        self.assertEqual(code, 0, out)
        fn = self.tmp / "out/data/packsmith/function/deepfrost_crypt"
        for f in fn.glob("place_*.mcfunction"):
            cmds = [ln for ln in f.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
            self.assertEqual(len(cmds), 1, f.name)            # one command per line, one line
        vault = (fn / "place_vault_crypt_vault.mcfunction").read_text(encoding="utf-8")
        self.assertIn('loot_table:"packsmith:deepfrost_crypt/vaults/crypt_vault"', vault)   # own reward table
        loot = json.loads((self.tmp / "out/data/packsmith/loot_table/deepfrost_crypt/keys/crypt_key.json").read_text(encoding="utf-8"))
        comps = loot["pools"][0]["entries"][0]["modifier"]["components"]
        bes = json.loads((self.tmp / "out/block_entities.json").read_text(encoding="utf-8"))
        self.assertEqual(comps, bes["vault_crypt_vault"]["nbt"]["config"]["key_item"]["components"])
        self.assertIn("minecraft:item_name", comps)
        self.assertNotIn("minecraft:custom_name", comps)
        reward = json.loads((self.tmp / "out/data/packsmith/loot_table/deepfrost_crypt/vaults/crypt_vault.json").read_text(encoding="utf-8"))
        self.assertIn("packsmith:deepfrost_crypt/keys/vault_key", json.dumps(reward))
        sp = json.loads((self.tmp / "out/data/packsmith/trial_spawner/deepfrost_crypt/frost_archers/ominous.json").read_text(encoding="utf-8"))
        self.assertIn("items_to_drop_when_ominous", sp)
        self.assertIn("loot_tables_to_eject", sp)

    def refused(self, spec, needle):
        code, out = self.go(spec)
        self.assertEqual(code, 1, out)
        self.assertIn(needle, out)
        self.assertFalse((self.tmp / "out").exists(), "refused before staging")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_misspelled_config_field_refused(self):
        s = self.spec()
        s["spawners"][0]["normal"]["simultanious_mobs"] = 2.0
        self.refused(s, "'simultanious_mobs' is not a TrialSpawnerConfig field")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_block_entity_field_in_config_refused(self):
        s = self.spec()
        s["spawners"][0]["normal"]["required_player_range"] = 14
        self.refused(s, "'required_player_range' is not a TrialSpawnerConfig field")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_entity_extra_key_refused_c337(self):
        s = self.spec()
        s["spawners"][0]["normal"]["spawn_potentials"][1]["data"]["entity"]["Tags"] = ["x"]
        self.refused(s, "skips finalizeSpawn")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_display_loot_table_refused(self):
        s = self.spec()
        s["vaults"][0]["display_loot_table"] = "minecraft:chests/trial_chambers/reward"
        self.refused(s, "'display_loot_table' is not a vault config field")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_missing_loot_table_refused(self):
        s = self.spec()
        s["vaults"][1]["loot_table"] = "packsmith:nope/missing"
        self.refused(s, "loot table packsmith:nope/missing does not exist")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_missing_eject_and_ominous_drop_refused(self):
        s = self.spec()
        del s["spawners"][0]["ominous"]["items_to_drop_when_ominous"]
        self.refused(s, "items_to_drop_when_ominous is required")
        s = self.spec()
        del s["spawners"][0]["normal"]["loot_tables_to_eject"]
        self.refused(s, "loot_tables_to_eject is required")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_ranges_refused(self):
        s = self.spec()
        s["vaults"][0]["activation_range"] = 9.0
        self.refused(s, "activation_range <= deactivation_range")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_bad_mob_and_zero_count_refused(self):
        s = self.spec()
        s["spawners"][0]["normal"]["spawn_potentials"][0]["data"]["entity"]["id"] = "minecraft:frost_dragon"
        self.refused(s, "does not exist in 26.4")
        s = self.spec()
        s["spawners"][0]["normal"]["total_mobs"] = 0
        self.refused(s, "total_mobs must be at least 1")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_key_graph(self):
        s = self.spec()
        s["vaults"][0]["gives_keys"] = ["crypt_key", "vault_key"]          # gives its own key
        self.refused(s, "gives its own key")
        s = self.spec()
        s["keys"][0]["source"] = "vault:regent_vault"                      # crypt_key only from a vault it unlocks
        s["vaults"][1]["gives_keys"] = ["crypt_key"]
        self.refused(s, "no way to obtain it")
        s = self.spec()
        s["spawners"][0]["normal"]["loot_tables_to_eject"] = [{"data": "minecraft:spawners/trial_chamber/consumables", "weight": 1}]
        s["spawners"][0]["ominous"]["loot_tables_to_eject"] = [{"data": "minecraft:spawners/ominous/trial_chamber/consumables", "weight": 1}]
        self.refused(s, "the key never drops")

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_gate_b_r3_reproductions_refused(self):
        """Each was a 10/10 read-back PASS or a server that would not start."""
        s = self.spec()
        s["spawners"][0]["normal"]["spawn_potentials"][1]["data"]["custom_spawn_rules"] = {"block_light_limt": 7}
        self.refused(s, "custom_spawn_rules: 'block_light_limt' is not a field")
        s = self.spec()
        s["vaults"].append(copy.deepcopy(s["vaults"][1]))
        self.refused(s, "id 'regent_vault' is used more than once")
        s = self.spec()
        s["vaults"][0]["ominous"] = "false"
        self.refused(s, "ominous must be true or false")
        s = self.spec()
        s["spawners"][0]["normal"]["spawn_range"] = 200
        self.refused(s, "spawn_range must be 1..128")
        s = self.spec()
        s["spawners"][0]["required_player_range"] = 0
        self.refused(s, "required_player_range must be 1..128")
        s = self.spec()
        del s["spawners"][0]["normal"]["loot_tables_to_eject"][1]["weight"]
        self.refused(s, "loot_tables_to_eject[1].weight must be")
        s = self.spec()
        s["ns"] = "minecraft"
        self.refused(s, "would overwrite vanilla")
        s = self.spec()
        s["spawners"][0]["normal"]["spawn_potentials"][1]["data"]["entity"]["IsBaby"] = True   # a skeleton
        self.refused(s, "skips finalizeSpawn")
        s = self.spec()
        s["spawners"] = ["frost_archers"]
        self.refused(s, "spawners must be a list of objects")
        s = self.spec()
        s["vaults"][0]["loot_table"] = "packsmith:deepfrost_crypt/vaults/crypt_vault"
        self.refused(s, "own generated reward table")
        s = self.spec()
        s["spawners"][0]["normal"]["spawn_potentials"][1]["data"]["entity"] = {"id": "minecraft:zombie", "IsBaby": True}
        code, out = self.go(s)                                                            # vanilla's own pair (last: it writes)
        self.assertEqual(code, 0, out)

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_registry_recheck_sees_a_staged_typo(self):
        code, out = self.go(self.spec())
        self.assertEqual(code, 0, out)
        f = self.tmp / "out/data/packsmith/trial_spawner/deepfrost_crypt/frost_archers/normal.json"
        j = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual(scaffold_trial.validate_registry_file(f, "26.3"), [])
        j["simultanious_mobs"] = 2.0
        f.write_text(json.dumps(j), encoding="utf-8")
        self.assertTrue(any("simultanious_mobs" in e for e in scaffold_trial.validate_registry_file(f, "26.3")))
        f.write_text("[1, 2]", encoding="utf-8")
        self.assertTrue(scaffold_trial.validate_registry_file(f, "26.3"))      # an error, not a crash

    def test_unknown_version_refused(self):
        code, out = self.go(self.spec(), "--mc", "26.2")
        self.assertEqual(code, 1, out)
        self.assertIn("no closed field table for 26.2", out)


class TestR6Defects(Temp):
    """(trial_readback --pack merge) and (the vendored writer writes a byte)."""

    def make_tree(self, root, files):
        for rel, text in files.items():
            f = root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")

    def test_make_zip_takes_only_pack_loot_and_refuses_conflicts(self):
        """+ only --pack LOOT TABLES come in; a differing loot table or pack format is refused."""
        import zipfile
        meta = '{"pack": {"min_format": [121, 0], "max_format": [121, 0]}}'
        st, pk = self.tmp / "st", self.tmp / "pk"
        self.make_tree(st, {"pack.mcmeta": meta, "data/packsmith/loot_table/x/k.json": "{}"})
        self.make_tree(pk, {"pack.mcmeta": meta, "data/packsmith/loot_table/nether/elite_set.json": "{}",
                            "data/packsmith/loot_table/x/k.json": "{}",                       # identical: allowed
                            "data/packsmith/function/tick.mcfunction": "say tick\n",
                            "data/minecraft/tags/function/load.json": '{"values": []}'})
        z, merged = trial_readback.make_zip(st.resolve(), [pk.resolve()])
        names = zipfile.ZipFile(z).namelist()
        self.assertIn("data/packsmith/loot_table/nether/elite_set.json", names)
        self.assertNotIn("data/packsmith/function/tick.mcfunction", names)      # a pack's functions never ride along
        self.assertNotIn("data/minecraft/tags/function/load.json", names)
        self.assertIn("packsmith:nether/elite_set", trial_readback.loot_ids(merged))
        (pk / "data/packsmith/loot_table/x/k.json").write_text('{"pools": []}', encoding="utf-8")
        with self.assertRaises(trial_readback.Conflict):
            trial_readback.make_zip(st.resolve(), [pk.resolve()])
        (pk / "data/packsmith/loot_table/x/k.json").write_text("{}", encoding="utf-8")
        (pk / "pack.mcmeta").write_text('{"pack": {"pack_format": 48}}', encoding="utf-8")
        with self.assertRaises(trial_readback.Conflict):
            trial_readback.make_zip(st.resolve(), [pk.resolve()])

    @unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
    def test_r5_finds_a_reward_table_that_is_not_there(self):
        """reproduced: a vault's reward is resolved only when used, so must check it."""
        sp = json.loads(TSPEC.read_text(encoding="utf-8"))
        sp["vaults"][1]["loot_table"] = "packsmith:nether/elite_set"
        pk = self.tmp / "loot"
        self.make_tree(pk, {"pack.mcmeta": "{}", "data/packsmith/loot_table/nether/elite_set.json": '{"pools": []}'})
        spec = self.tmp / "spec.json"
        spec.write_text(json.dumps(sp), encoding="utf-8")
        out = self.tmp / "out"
        code, msg = run(scaffold_trial.main, str(spec), "--out", str(out), "--pack", str(pk))
        self.assertEqual(code, 0, msg)
        self.assertEqual(json.loads((out / "trial_packs.json").read_text(encoding="utf-8")), [str(pk.resolve())])
        bes = json.loads((out / "block_entities.json").read_text(encoding="utf-8"))
        refs = dict((w, i) for w, i in trial_readback.referenced_loot(out, bes))
        self.assertIn("packsmith:nether/elite_set", refs.values())
        _, without = trial_readback.make_zip(out, [])
        _, withp = trial_readback.make_zip(out, [pk.resolve()])
        self.assertNotIn("packsmith:nether/elite_set", trial_readback.loot_ids(without))
        self.assertIn("packsmith:nether/elite_set", trial_readback.loot_ids(withp))
        code, msg = run(trial_readback.main, str(out))                        # forgot --pack: refused before any server
        self.assertEqual(code, 1, msg)
        self.assertIn("Pass the same folders", msg)

    def test_test_server_structures_flag(self):
        eula = mock.patch.dict(os.environ, {"PACKSMITH_ACCEPT_EULA": "true"})          # the jar is an empty file: no server starts
        eula.start()
        self.addCleanup(eula.stop)
        """structure generation follows the flag; the default stays off (unchanged for every other boot)."""
        import test_server
        on, off = test_server.properties("p.zip", structures=True), test_server.properties("p.zip")
        self.assertIn("generate-structures=true", on.splitlines())
        self.assertIn("generate-structures=false", off.splitlines())
        self.assertIn("level-seed=" + test_server.SEED, on.splitlines())         # a normal world, fixed seed (adv 1)
        self.assertTrue(any(l.startswith("level-type=") and l.endswith(":flat") for l in off.splitlines()))
        self.assertTrue(any(l.startswith("level-type=") and l.endswith(":normal") for l in on.splitlines()))
        rest = lambda t: [l for l in t.splitlines() if not l.startswith(("generate-structures", "level-type", "level-seed"))]
        self.assertEqual(rest(on), rest(off))                                     # nothing else differs
        # and boot() really writes it (a review finding 2: a boot() that dropped the flag passed the line above)
        import subprocess as sp
        z = self.tmp / "p.zip"
        z.write_bytes(b"PK")
        jar = self.tmp / "server.jar"
        jar.write_bytes(b"")
        saved = (test_server.RUN, test_server.JAR, sp.Popen, test_server.socket.create_connection)
        test_server.RUN, test_server.JAR = self.tmp / "run", jar

        def port_free(*a, **k):          # never depend on the machine's ports in a unit test
            raise OSError("refused")
        test_server.socket.create_connection = port_free

        class Stop(Exception):
            pass

        def no_server(*a, **k):
            raise Stop()
        sp.Popen = no_server
        try:
            for flag, want in ((True, "generate-structures=true"), (False, "generate-structures=false")):
                with self.assertRaises(Stop):
                    with test_server.boot(z, structures=flag):
                        pass
                self.assertIn(want, (self.tmp / "run" / "server.properties").read_text().splitlines())
        finally:
            test_server.RUN, test_server.JAR, sp.Popen, test_server.socket.create_connection = saved

    W_STR_SHA256 = "f4238cfecac690e85eee94727f83fb22ae3a0753f545050026eee621bbe11289"

    def test_vendored_writer_writes_a_byte(self):
        self.assertEqual(structure_writer.p_value(structure_writer.Byte(3)), (1, bytes([3])))   # TAG_Byte
        tid, _ = structure_writer.p_value(3)
        self.assertNotEqual(tid, 1, "a plain int is not a byte")


if __name__ == "__main__":
    unittest.main()
