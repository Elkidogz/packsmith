"""Every file, script, option and agent the prose names exists, and every script starts without settings."""
import ast
import json
import os
import re
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROSE = [p for d in ("agents", "skills", "references") for p in sorted((ROOT / d).rglob("*.md"))] + \
        [p for p in (ROOT / "README.md", ROOT / "examples/nether_castle/DESIGN.md") if p.is_file()]
SCRIPTS = {p.name: p for p in sorted((ROOT / "scripts").rglob("*.py"), reverse=True) if p.name != "__init__.py"}
OTHER = {p.name for d in ("tools", "tests", "examples") for p in (ROOT / d).rglob("*.py")}
# files a pack or a build makes, so not ours to have
MADE = {"build.py", "gen_x.py", "json.py", "tooling.py"}


class References(unittest.TestCase):
    def test_paths_exist(self):
        bad = []
        for p in PROSE:
            t = p.read_text(encoding="utf-8")
            paths = re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)", t)
            paths += re.findall(r"`((?:scripts|references|templates|examples|tests|tools|agents|skills)/[\w./-]+\.(?:py|md|json))`", t)
            bad += [f"{p.relative_to(ROOT)}: {x}" for x in paths if not (ROOT / x.rstrip("./")).exists()
                    and x not in ("tests/dp_test.json", "scripts/build.py")]          # these two are the pack's own
        self.assertEqual(bad, [])

    def test_scripts_exist(self):
        bad = []
        for p in PROSE:
            for n in re.findall(r"(?<![\w<>*])([a-z_][\w]*\.py)\b", p.read_text(encoding="utf-8")):
                if n not in SCRIPTS and n not in OTHER and n not in MADE:
                    bad.append(f"{p.relative_to(ROOT)}: {n}")
        self.assertEqual(sorted(set(bad)), [])

    def test_options_exist(self):
        bad = []
        for p in PROSE:
            for line in re.findall(r"[^\n]+", re.sub(r"\\\n", " ", p.read_text(encoding="utf-8"))):
                m = re.search(r'/([a-z_]+\.py)"?((?: [^`|]*)?)', line)
                if m and m.group(1) in SCRIPTS:
                    src = SCRIPTS[m.group(1)].read_text(encoding="utf-8")
                    bad += [f"{p.relative_to(ROOT)}: {m.group(1)} {o}" for o in re.findall(r"(?<!\S)\[?(--[a-z][a-z-]+)", m.group(2))
                            if o not in src and o != "--help"]
        self.assertEqual(sorted(set(bad)), [])

    def test_a_missing_name_is_caught(self):
        self.assertNotIn("no_such_script.py", SCRIPTS)
        self.assertFalse((ROOT / "references/no_such.md").exists())

    def test_local_imports_resolve(self):
        known = set(sys.stdlib_module_names) | {"numpy", "PIL", "pytest", "yaml", "mcjig"}     # mcjig: the optional checker
        local = {p.stem for d in ("scripts", "tests", "examples", "tools") for p in (ROOT / d).rglob("*.py")} | \
                {p.name for d in ("scripts", "examples") for p in (ROOT / d).rglob("*") if p.is_dir()}
        bad = []
        for p in [*SCRIPTS.values(), *(ROOT / "examples").rglob("*.py"), *(ROOT / "tests").glob("*.py"), *(ROOT / "tools").glob("*.py")]:
            for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and not n.level else []
                bad += [f"{p.relative_to(ROOT)}: {m}" for m in mods if m and m.split(".")[0] not in known | local]
        self.assertEqual(bad, [])

    def test_every_command_line_starts_without_settings(self):
        """--help on each script with a parser, with an empty configuration: no import may need a setting."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("PACKSMITH_")}
        env["PACKSMITH_CONFIG"] = str(ROOT / "no-such-config.json")
        todo = [p for p in SCRIPTS.values() if "ArgumentParser(" in (s := p.read_text(encoding="utf-8")) and "__main__" in s]
        self.assertGreater(len(todo), 15)

        def run(p):
            r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(p), "--help"], capture_output=True, text=True, encoding="utf-8", env=env)
            return f"{p.name}: exit {r.returncode}: {r.stderr[-300:]}" if r.returncode or "usage" not in r.stdout else None
        with ThreadPoolExecutor(6) as ex:
            self.assertEqual([x for x in ex.map(run, todo) if x], [])

    def test_plugin_json(self):
        d = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(d["name"], "packsmith")
        self.assertRegex(d["version"], r"^\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
