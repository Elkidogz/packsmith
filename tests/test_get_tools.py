"""scripts/get_tools.py with a pretend website, and what dp_test makes of the tools it gets. No network."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _config  # noqa: E402
import dp_test as T  # noqa: E402
import get_tools as G  # noqa: E402

# A stand-in checker: complete only with its data beside it, and an error for the word "broken" in the pack.
MCDDD = '''import json, pathlib, sys, zipfile
z = zipfile.ZipFile(sys.argv[2])
bad = any(b"broken" in z.read(n) for n in z.namelist())
full = pathlib.Path("spec/mcdoc/symbols.json").is_file()
print(json.dumps({"version": "V", "complete": full, "packs": [{"diagnostics":
      [{"severity": "error", "code": "X1", "path": "a", "message": "broken"}] if bad else []}]}))
'''


def zipped(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)
    return b.getvalue()


def site(version="1", **change):
    s = {f"{_config.SITE}/mcddd/{rel}": b"{}" for rel in G.DATA["mcddd"]}
    s[f"{_config.SITE}/mcddd/mcddd.zip"] = zipped({"mcddd/__init__.py": "", "mcddd/__main__.py": MCDDD.replace('"V"', f'"{version}"')})
    s.update({f"{_config.SITE}/mcddd/{k}": v for k, v in change.items()})
    return s


class GetTools(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="get_tools_test_"))
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        clean = {k: v for k, v in os.environ.items() if not k.startswith("PACKSMITH_")}
        p = mock.patch.dict(os.environ, dict(clean, PACKSMITH_CONFIG=str(self.d / "config.json")), clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.tool = self.d / "tools" / "mcddd"

    def run_it(self, pages):
        def fetch(url):
            if url not in pages:
                raise G.Failed(f"{url}: 404")
            return pages[url]
        err = io.StringIO()
        with mock.patch.object(G, "fetch", fetch), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            return G.main(["mcddd"]), err.getvalue()

    def static(self, text="say hi"):
        """The real static step on a small zip; its row, and the result line at release level."""
        z = self.d / "p.zip"
        z.write_bytes(zipped({"pack.mcmeta": "{}", "data/x/function/a.mcfunction": text}))
        run = types.SimpleNamespace(rows=[], log=lambda *a: None)
        run.row = lambda *a, **k: T.Run.row(run, *a, **k)
        T.s_static(run, {"zip": z, "mc": "26.4", "cfg": {}, "extras": []})
        return run.rows[0], T.verdict_line(run.rows, "release")

    def test_got_and_used_without_a_setting(self):
        self.assertIsNone(_config.path("mcddd_dir"))
        self.assertEqual(self.run_it(site()), (0, ""))
        self.assertEqual(_config.path("mcddd_dir"), self.tool)
        kept = json.loads((self.tool / "source.json").read_text(encoding="utf-8"))
        self.assertEqual((kept["version"], len(kept["files"])), ("1", 1 + len(G.DATA["mcddd"])))
        self.assertEqual((self.static()[0]["verdict"], self.static()[1]), ("PASS", "result: PASSED"))
        self.assertEqual((self.static("broken")[0]["verdict"], self.static("broken")[1]), ("FAIL", "result: NOT PASSED"))

    def test_a_setting_wins_over_the_folder(self):
        self.run_it(site())
        with mock.patch.dict(os.environ, PACKSMITH_MCDDD_DIR=str(self.d)):
            self.assertEqual(_config.path("mcddd_dir"), self.d)

    def test_no_tool_says_how_to_get_it(self):
        row, line = self.static()
        self.assertEqual(row["verdict"], "SKIP")
        self.assertIn("get_tools.py", row["line"])
        self.assertRegex(line, "^result: NOT PASSED; NOT VALIDATED .*: static$")

    def test_a_tool_without_its_data_is_not_a_check(self):
        self.run_it(site())
        shutil.rmtree(self.tool / "spec")
        row, line = self.static()
        self.assertEqual(row["verdict"], "WARN")
        self.assertRegex(line, "^result: NOT PASSED; NOT VALIDATED .*: static$")

    def test_a_failure_keeps_the_old_copy(self):
        self.run_it(site("1"))
        missing = site("2")
        del missing[f"{_config.SITE}/mcddd/spec/mcdoc/symbols.json"]
        bad = {"a missing file": missing,
               "not a zip": site("2", **{"mcddd.zip": b"<html>"}),
               "an empty zip": site("2", **{"mcddd.zip": zipped({})}),
               "a path outside": site("2", **{"mcddd.zip": zipped({"mcddd/__main__.py": MCDDD, "mcddd/../../x.py": ""})}),
               "another package": site("2", **{"mcddd.zip": zipped({"mcddd/__main__.py": MCDDD, "json.py": ""})}),
               "a data file": site("2", **{"mcddd.zip": zipped({"mcddd/__main__.py": MCDDD, "mcddd/x.dll": ""})}),
               "a crash": site("2", **{"mcddd.zip": zipped({"mcddd/__main__.py": "raise SystemExit(3)"})}),
               "never complete": site("2", **{"mcddd.zip": zipped({"mcddd/__main__.py": MCDDD.replace("full =", "full = False #")})})}
        for what, pages in bad.items():
            with self.subTest(what):
                code, err = self.run_it(pages)
                self.assertEqual(code, 1)
                self.assertIn("Nothing was changed", err)
                self.assertEqual(json.loads((self.tool / "source.json").read_text(encoding="utf-8"))["version"], "1")
                self.assertEqual([p.name for p in self.tool.parent.iterdir()], ["mcddd"])
        self.assertFalse((self.d / "x.py").exists())

    def test_an_update_replaces_it(self):
        self.run_it(site("1"))
        self.assertEqual(self.run_it(site("2")), (0, ""))
        self.assertEqual(json.loads((self.tool / "source.json").read_text(encoding="utf-8"))["version"], "2")

    def test_only_the_one_site_and_no_redirect(self):
        for url in (_config.SITE.replace("https", "http") + "/mcddd/mcddd.zip", _config.SITE + ".example.org/x", "https://example.org/x"):
            with self.assertRaises(G.Failed):
                G.fetch(url)
        with self.assertRaises(G.Failed):
            G._NoRedirect().redirect_request(types.SimpleNamespace(full_url="a"), None, 302, "", {}, "https://example.org/")


class Viewer(unittest.TestCase):
    def test_offered_only_when_there_is_something_to_see(self):
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "p.zip"
            z.write_bytes(zipped({"data/x/function/a.mcfunction": ""}))
            self.assertEqual(T.viewer_lines(z), [])
            z.write_bytes(zipped({"data/x/structure/a.nbt": ""}))
            self.assertEqual(len(T.viewer_lines(z)), 1)
            self.assertIn(_config.MCVIEW, T.viewer_lines(z)[0])


if __name__ == "__main__":
    unittest.main()
