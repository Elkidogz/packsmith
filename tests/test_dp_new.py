"""dp_new.py on throwaway packs in a temp folder."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "dp_new.py"
sys.path.insert(0, str(SCRIPT.parent))
from dp_new import remove_tree  # noqa: E402

GIT = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def dp_new(root, *args, env=None):
    cmd = [sys.executable, "-I", "-X", "utf8", str(SCRIPT), *args]
    return subprocess.run(cmd + (["--root", str(root)] if root else []), capture_output=True, text=True,
                          encoding="utf-8", env=dict(os.environ, **GIT) if env is None else env)


class DpNew(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="dp_new_test_"))
        self.addCleanup(remove_tree, self.root)

    def test_makes_a_pack(self):
        r = dp_new(self.root, "tdn_pack", "--title", 'The "Odd" \\ Pack Éire', "--build-types", "dungeon,castle")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p = self.root / "tdn_pack"
        for f in ("CLAUDE.md", ".gitignore", ".gitattributes", "tests/dp_test.json", "src/pack.mcmeta",
                  "src/data/tdn_pack/function/load.mcfunction", "src/data/minecraft/tags/function/load.json",
                  "research/README.md", "research/findings.md", "scripts/build.py"):
            self.assertTrue((p / f).is_file(), f)
        for f in p.rglob("*"):
            if f.is_file() and ".git" not in f.parts:
                self.assertIsNone(re.search(r"\{\{[A-Z0-9_]+\}\}", f.read_text(encoding="utf-8")), f)
        t = json.loads((p / "tests/dp_test.json").read_text(encoding="utf-8"))
        self.assertEqual(t["build_types"], ["dungeon", "castle"])
        self.assertEqual(t["zip"], "dist/The_Odd_Pack_Eire_26.4.*.zip")          # the accent is folded, not dropped
        meta = json.loads((p / "src/pack.mcmeta").read_text(encoding="utf-8"))
        self.assertEqual(meta["pack"]["min_format"], [129, 0])
        self.assertEqual(subprocess.run(["git", "status", "--porcelain"], cwd=p, capture_output=True, text=True).stdout, "")
        b = subprocess.run([sys.executable, "-I", "-X", "utf8", str(p / "scripts/build.py"), "0.1.0"],
                           capture_output=True, text=True)
        self.assertEqual(b.returncode, 0, b.stdout + b.stderr)

    def test_its_test_file_is_one_dp_test_reads(self):
        import dp_test
        self.assertEqual(dp_new(self.root, "tdn_pack", "--no-git").returncode, 0)
        cfg = dp_test.load_test(self.root / "tdn_pack/tests/dp_test.json")
        self.assertEqual(cfg["pack"], "tdn_pack")

    def test_refusals_write_nothing(self):
        (self.root / "taken").mkdir()
        cases = [("taken",), ("Bad Name",), ("tdn_x", "--build-types", "spaceship"),
                 ("tdn_x", "--title", "A\nsay HACKED"), ("tdn_x", "--title", "x {{ y"),
                 ("tdn_x", "--zipname", 'Zip"Name'), ("tdn_x", "--world", "a/b"), ("tdn_x", "--title", "!!!"),
                 ("tdn_x", "--ns", ".."), ("tdn_x", "--ns", "foo."), ("tdn_x", "--ns", "minecraft"),
                 ("tdn_x", "--title", "A\u2028say HACKED"), ("tdn_x", "--mc", "1.8"),
                 ("tdn_x", "--world", "CON"), ("tdn_x", "--world", ".."), ("tdn_x", "--zipname", "A")]
        for c in cases:
            r = dp_new(self.root, *c)
            self.assertEqual(r.returncode, 2, f"{c}: {r.stdout}{r.stderr}")
            self.assertIn("refused", r.stdout, c)
        self.assertEqual(sorted(x.name for x in self.root.iterdir()), ["taken"])

    def test_no_root_says_what_to_set(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PACKSMITH_")}
        env["PACKSMITH_CONFIG"] = str(self.root / "none.json")
        r = dp_new(None, "tdn_x", env=env)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("PACKSMITH_PACKS_ROOT", r.stdout)

    def test_failed_commit_leaves_nothing(self):
        cfg = self.root / "empty.gitconfig"
        cfg.write_text("[user]\n\tuseConfigOnly = true\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "EMAIL"}
        env.update(GIT_CONFIG_GLOBAL=str(cfg), GIT_CONFIG_NOSYSTEM="1")
        r = dp_new(self.root, "tdn_fail", env=env)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("nothing kept", r.stdout)
        self.assertEqual(sorted(x.name for x in self.root.iterdir()), ["empty.gitconfig"])


if __name__ == "__main__":
    unittest.main()
