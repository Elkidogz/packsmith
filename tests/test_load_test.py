"""load_test.py: what it says when it cannot run, and, with a server jar configured, one pack that loads and one that must not."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/load_test.py"
sys.path.insert(0, str(SCRIPT.parent))
import _config  # noqa: E402

READY = bool(_config.get("server_jar")) and str(_config.get("accept_eula", "")).lower() == "true"


def run(*args, env=None):
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", str(SCRIPT), *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                       env=env)
    return p.returncode, p.stdout + p.stderr


class LoadTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="load_test_test_")
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def pack(self, name, recipe_result):
        p = self.d / name
        (p / "data/tlt/recipe").mkdir(parents=True)
        (p / "pack.mcmeta").write_text(json.dumps({"pack": {"description": "t", "min_format": [129, 0], "max_format": [129, 0]}}), encoding="utf-8")
        (p / "data/tlt/recipe/a.json").write_text(json.dumps({"type": "minecraft:crafting_shapeless", "ingredients": ["minecraft:dirt"],
                                                              "result": {"id": recipe_result}}), encoding="utf-8")
        return p

    def test_no_such_pack(self):
        self.assertEqual(run(self.d / "none.zip")[0], 2)

    def test_a_folder_that_is_no_pack(self):
        code, out = run(self.d)
        self.assertEqual(code, 2, out)
        self.assertIn("no pack.mcmeta", out)

    def test_without_a_jar_or_the_eula_it_says_what_to_set(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PACKSMITH_")}
        env["PACKSMITH_CONFIG"] = str(self.d / "none.json")
        p = self.pack("ok", "minecraft:diamond")
        code, out = run(p, env=env)
        self.assertEqual(code, 2, out)
        self.assertIn("PACKSMITH_SERVER_JAR", out)
        (self.d / "server.jar").write_bytes(b"")
        code, out = run(p, env=dict(env, PACKSMITH_SERVER_JAR=str(self.d / "server.jar")))
        self.assertEqual(code, 2, out)
        self.assertIn("PACKSMITH_ACCEPT_EULA", out)

    @unittest.skipUnless(READY, "needs the server_jar and accept_eula settings")
    def test_a_good_pack_passes(self):
        code, out = run(self.pack("good", "minecraft:diamond"))
        self.assertEqual(code, 0, out)
        self.assertIn("PASS", out)

    @unittest.skipUnless(READY, "needs the server_jar and accept_eula settings")
    def test_a_bad_pack_fails(self):
        code, out = run(self.pack("bad", "minecraft:no_such_item"))
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL", out)


if __name__ == "__main__":
    unittest.main()
