"""Tests for the packsmith scripts (stdlib unittest; jigsaw tests need numpy).

Run:  python -I -X utf8 -m unittest discover -s datapack/tests -v
Staging folders are made under the system temp folder, which is outside every git tree. The repo-refusal tests
point --out INSIDE this repo and assert that nothing is written there.
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
REPO = HERE.parent  # inside this plugin's git tree
sys.path.insert(0, str(SCRIPTS))

import _staging  # noqa: E402
import _versions  # noqa: E402
import scaffold_boss  # noqa: E402
import jigsaw_new  # noqa: E402

SPEC = HERE.parent / "templates" / "boss_spec.example.json"


def run(fn, *argv):
    """Call a script's main(argv) quietly, returning (exit code, stdout+stderr)."""
    buf = io.StringIO()
    try:
        with redirect_stdout(buf), redirect_stderr(buf):
            code = fn(list(argv))
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
        buf.write(str(e))
    return code, buf.getvalue()


def lf(b: bytes) -> bytes:
    return b.replace(b"\r\n", b"\n")


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dpk_test_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def spec(self, **changes):
        s = json.loads(SPEC.read_text(encoding="utf-8"))
        for k, v in changes.items():
            if v is None:
                s.pop(k, None)
            else:
                s[k] = v
        p = self.tmp / f"spec_{len(list(self.tmp.glob('spec_*')))}.json"
        p.write_text(json.dumps(s), encoding="utf-8")
        return p

    def assert_refused_in_repo(self, fn, *argv):
        target = REPO / "zz_should_not_exist"
        code, out = run(fn, *argv, "--out", str(target))
        self.assertNotEqual(code, 0, out)
        self.assertFalse(target.exists(), "a refused run must write nothing")


class TestVersions(unittest.TestCase):
    def test_default_is_264(self):
        t = _versions.target()
        self.assertEqual((t.id, t.pack_format, t.loot_style), ("26.4", [129, 0], "modifier"))
        self.assertTrue(t.map_destination_hash)
        self.assertEqual(t.palette_keys, ("id", "properties"))

    def test_262_uses_functions(self):
        t = _versions.target("26.2")
        self.assertEqual((t.pack_format, t.loot_style, t.loot_fns_key()), ([107, 1], "functions", "functions"))
        self.assertEqual(t.loot_fn("set_count", count=1), {"function": "minecraft:set_count", "count": 1})

    def test_264_snapshot_named_explicitly(self):
        t = _versions.target("26.4-snapshot-5")
        self.assertEqual((t.pack_format, t.data_version, t.stable), ([125, 0], 5125, False))

    def test_unknown_version_refused(self):
        for bad in ("1.20.1", "26.9", "nonsense"):
            with self.assertRaises(SystemExit):
                _versions.target(bad)


class TestStaging(Temp):
    def test_outside_repo_ok(self):
        self.assertTrue(_staging.staging_dir(self.tmp / "a" / "b").is_dir())

    def test_inside_repo_refused(self):
        with self.assertRaises(SystemExit):
            _staging.staging_dir(REPO / "zz_should_not_exist")
        self.assertFalse((REPO / "zz_should_not_exist").exists())

    def test_foreign_folder_refused_and_rerun_keeps_hand_work(self):
        d = self.tmp / "s"
        d.mkdir()
        (d / "someone_elses.txt").write_text("x")
        with self.assertRaises(SystemExit):
            _staging.staging_dir(d, "toolA")
        (d / "someone_elses.txt").unlink()
        _staging.staging_dir(d, "toolA")
        (d / "out.txt").write_text("v1")
        _staging.record(d, "toolA", ["out.txt"])
        (d / "mine.txt").write_text("hand-added")
        _staging.staging_dir(d, "toolA")                      # same tool: removes only its unchanged output
        self.assertFalse((d / "out.txt").exists())
        self.assertEqual((d / "mine.txt").read_text(), "hand-added", "files the author added are never touched")
        (d / "out.txt").write_text("v2")
        _staging.record(d, "toolA", ["out.txt"])
        (d / "out.txt").write_text("v2 edited by hand")
        with self.assertRaises(SystemExit):                   # an edited output stops the re-run
            _staging.staging_dir(d, "toolA")
        self.assertEqual((d / "out.txt").read_text(), "v2 edited by hand")
        with self.assertRaises(SystemExit):
            _staging.staging_dir(d, "toolB")

    def test_inside_refuses_escape(self):
        with self.assertRaises(SystemExit):
            _staging.inside(self.tmp, "../escape.txt")


class TestScaffoldBoss(Temp):
    def fn(self):
        return self.tmp / "b" / "data" / "packsmith" / "function" / "ember_warden"

    def test_example_spec_writes_a_guarded_linked_file_set(self):
        code, out = run(scaffold_boss.main, str(SPEC), "--out", str(self.tmp / "b"))
        self.assertEqual(code, 0, out)
        for f in ("load", "tick", "spawn", "can_spawn", "call", "altar_scan", "anchor/init", "anchor/tick",
                  "anchor/end", "anchor/withdraw", "boss/phase_check", "boss/phase_2", "boss/phase_3",
                  "boss/orphan_check", "moon/read", "moonlit"):
            self.assertTrue((self.fn() / f"{f}.mcfunction").exists(), f)
        self.assertEqual(scaffold_boss.reassert(self.tmp / "b", "packsmith"), [])
        tick = (self.fn() / "anchor" / "tick.mcfunction").read_text(encoding="utf-8")
        self.assertIn("if loaded ~ ~ ~", tick)                  # loot only when the last position is loaded
        self.assertIn(".lost matches 200..", tick)              # missing boss withdraws without loot
        self.assertIn("distance=32..] run tp @s ~ ~ ~", tick)   # leash: beyond 32 blocks, pulled back
        self.assertNotIn("distance=32..64", tick)
        self.assertIn("tag=packsmith.ember_warden.mine,limit=1]", tick)  # tp destination is a single entity (MCD506)
        lines = tick.splitlines()
        leash = next(i for i, l in enumerate(lines) if "distance=32..] run tp @s ~ ~ ~" in l)
        follow = next(i for i, l in enumerate(lines) if "run tp @e[type=minecraft:marker" in l)
        death = next(i for i, l in enumerate(lines) if "if loaded ~ ~ ~" in l)
        self.assertLess(leash, follow, "the leash must run before the pos marker follows the boss")
        self.assertLess(follow, death)
        orphan = (self.fn() / "boss" / "orphan_check.mcfunction").read_text(encoding="utf-8")
        self.assertIn("lost matches 400.. run function packsmith:ember_warden/boss/vanish", orphan)  # grace (N7, adv 1)
        vanish = (self.fn() / "boss" / "vanish.mcfunction").read_text(encoding="utf-8")
        self.assertIn("tag=packsmith.ember_warden.pos] if score @s packsmith.ember_warden.fid = #b packsmith.ember_warden.fid run kill @s", vanish)
        self.assertIn("lost matches 200.. run function packsmith:ember_warden/anchor/withdraw", tick)   # missing -> no loot
        self.assertIn("distance=..16] run return run function packsmith:ember_warden/anchor/end", tick)   # death radius 16
        gone = next(i for i, l in enumerate(tick.splitlines()) if "= #gone packsmith.ember_warden.fid run return run function" in l)
        self.assertLess(gone, next(i for i, l in enumerate(tick.splitlines()) if "if loaded ~ ~ ~" in l))
        self.assertIn("#gone packsmith.ember_warden.fid = #b", vanish)
        self.assertIn("as @e[tag=packsmith.ember_warden.boss] at @s run function packsmith:ember_warden/boss/orphan_check",
                      (self.fn() / "tick.mcfunction").read_text(encoding="utf-8"))
        self.assertIn("PortalCooldown:2147483647", (self.fn() / "anchor" / "init.mcfunction").read_text(encoding="utf-8"))
        self.assertIn("matches 10..", (self.fn() / "tick.mcfunction").read_text(encoding="utf-8"))  # altar throttled
        self.assertIn("charges=0", (self.fn() / "altar_scan.mcfunction").read_text(encoding="utf-8"))
        self.assertIn("time query minecraft:day repetition", (self.fn() / "moon" / "read.mcfunction").read_text(encoding="utf-8"))
        binit = (self.fn() / "boss" / "init.mcfunction").read_text(encoding="utf-8")
        self.assertIn("#phase packsmith.ember_warden.moon matches 0 run function packsmith:ember_warden/moonlit", binit)
        loot = json.loads((self.tmp / "b" / "data" / "packsmith" / "loot_table" / "entities" / "ember_warden.json").read_text())
        self.assertIn("modifier", loot["pools"][0]["entries"][0])

    def test_moon_only_gates_every_entry_point(self):
        code, out = run(scaffold_boss.main, str(self.spec(moon_only=True, call=None)), "--out", str(self.tmp / "b"))
        self.assertEqual(code, 0, out)
        can = (self.fn() / "can_spawn.mcfunction").read_text(encoding="utf-8")
        self.assertIn("moon/read", can)
        self.assertIn("execute unless score #phase packsmith.ember_warden.moon matches 0 run return 0", can)  # exact gate
        self.assertIn("can_spawn", (self.fn() / "spawn.mcfunction").read_text(encoding="utf-8"))

    def test_no_moon_when_not_asked(self):
        code, out = run(scaffold_boss.main, str(self.spec(moonlit=None)), "--out", str(self.tmp / "b"), "--mc", "26.2")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.fn() / "moonlit.mcfunction").exists())
        self.assertNotIn("moon/read", (self.fn() / "can_spawn.mcfunction").read_text(encoding="utf-8"))
        loot = json.loads((self.tmp / "b" / "data" / "packsmith" / "loot_table" / "entities" / "ember_warden.json").read_text())
        self.assertIn("functions", loot["pools"][0]["entries"][0])
        self.assertEqual(json.loads((self.tmp / "b" / "pack.mcmeta").read_text())["pack"]["min_format"], [107, 1])

    def test_bad_specs_refused_before_writing(self):
        bad = [dict(mob="minecraft:zombie\nexecute as @a run kill @s"), dict(color="aqua"), dict(leash=80),
               dict(health=2000), dict(ns="MyPack"), dict(id="Ember Warden")]
        for change in bad:
            code, out = run(scaffold_boss.main, str(self.spec(**change)), "--out", str(self.tmp / "b"))
            self.assertEqual(code, 1, f"{change}: {out}")
            self.assertFalse((self.tmp / "b").exists(), change)

    def test_refused_inside_repo(self):
        self.assert_refused_in_repo(scaffold_boss.main, str(SPEC))

    def test_reassert_catches_a_dangling_function_and_a_missing_guard(self):
        run(scaffold_boss.main, str(SPEC), "--out", str(self.tmp / "b"))
        (self.fn() / "anchor" / "end.mcfunction").unlink()
        tick = self.fn() / "anchor" / "tick.mcfunction"
        tick.write_text(tick.read_text(encoding="utf-8").replace("if loaded ~ ~ ~", ""), encoding="utf-8")
        problems = scaffold_boss.reassert(self.tmp / "b", "packsmith")
        self.assertTrue(any("anchor/end" in p for p in problems))
        self.assertTrue(any("if loaded" in p for p in problems))

    def test_reassert_catches_the_advisors_mutants(self):
        """lost -> end, and vanish sparing its pos marker, both slipped the old substring guards."""
        mutants = {("anchor", "tick"): (".lost matches 200.. run function packsmith:ember_warden/anchor/withdraw",
                                        ".lost matches 200.. run function packsmith:ember_warden/anchor/end"),
                   ("boss", "vanish"): ("fid = #b packsmith.ember_warden.fid run kill @s\n", "fid = #b packsmith.ember_warden.fid\n")}
        for (d, name), (a, b) in mutants.items():
            out = self.tmp / f"m_{name}"
            run(scaffold_boss.main, str(SPEC), "--out", str(out))
            f = out / "data" / "packsmith" / "function" / "ember_warden" / d / f"{name}.mcfunction"
            body = f.read_text(encoding="utf-8")
            self.assertIn(a, body, name)
            f.write_text(body.replace(a, b, 1), encoding="utf-8")
            self.assertNotEqual(scaffold_boss.reassert(out, "packsmith"), [], name)

    def test_bar_colours_that_are_not_chat_colours_become_light_purple_in_text(self):
        for bar in ("purple", "pink"):
            out = self.tmp / f"c_{bar}"
            code, msg = run(scaffold_boss.main, str(self.spec(color=bar)), "--out", str(out))
            self.assertEqual(code, 0, msg)
            fdir = out / "data" / "packsmith" / "function" / "ember_warden"
            text = "\n".join(f.read_text(encoding="utf-8") for f in fdir.rglob("*.mcfunction"))
            self.assertNotIn(f'color:"{bar}"', text, bar)                  # never a text colour
            self.assertIn('color:"light_purple"', text, bar)
            self.assertIn(f"bossbar set packsmith:ember_warden color {bar}", text, bar)   # the bar keeps its own colour
        # the re-read refuses a bossbar colour in a text component (the earlier mutant)
        load = self.tmp / "c_purple" / "data" / "packsmith" / "function" / "ember_warden" / "load.mcfunction"
        load.write_text(load.read_text(encoding="utf-8").replace('color:"light_purple"', 'color:"purple"'), encoding="utf-8")
        self.assertTrue(any("not a chat colour" in p for p in scaffold_boss.reassert(self.tmp / "c_purple", "packsmith")))

    def test_peaceful_refuses_a_spawn_and_withdraws_before_the_death_test(self):
        run(scaffold_boss.main, str(SPEC), "--out", str(self.tmp / "b"))
        can = (self.fn() / "can_spawn.mcfunction").read_text(encoding="utf-8")
        self.assertIn("execute if score #diff packsmith.ember_warden.st matches 0 run return 0", can)
        lines = (self.fn() / "anchor" / "tick.mcfunction").read_text(encoding="utf-8").splitlines()
        peace = next(i for i, l in enumerate(lines) if "#diff packsmith.ember_warden.st matches 0 run return run function "
                     "packsmith:ember_warden/anchor/withdraw" in l)
        death = next(i for i, l in enumerate(lines) if "if loaded ~ ~ ~" in l)
        self.assertLess(peace, death, "Peaceful must withdraw before the death test can pay")
        # mutants: the withdraw removed, and moved after the death test, each fail the re-read
        tick = self.fn() / "anchor" / "tick.mcfunction"
        body = tick.read_text(encoding="utf-8")
        withdraw = lines[peace] + "\n"
        tick.write_text(body.replace(withdraw, ""), encoding="utf-8")
        self.assertNotEqual(scaffold_boss.reassert(self.tmp / "b", "packsmith"), [])
        tick.write_text(body.replace(withdraw, "") + withdraw, encoding="utf-8")
        self.assertTrue(any("Peaceful withdraw does not precede" in p for p in scaffold_boss.reassert(self.tmp / "b", "packsmith")))

    # — a decoy line cannot satisfy the order check
    def test_order_check_is_not_fooled_by_a_decoy_line(self):
        run(scaffold_boss.main, str(SPEC), "--out", str(self.tmp / "b"))
        tick = self.fn() / "anchor" / "tick.mcfunction"
        lines = tick.read_text(encoding="utf-8").splitlines()
        i = next(k for k, l in enumerate(lines) if "#diff packsmith.ember_warden.st matches 0 run return run function" in l)
        real = lines.pop(i)
        lines.insert(i, "execute if score #x packsmith.ember_warden.st matches 0 run return run function packsmith:ember_warden/x")
        lines.append(real)                                         # the real withdraw now AFTER the death test
        tick.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertTrue(any("Peaceful withdraw does not precede" in p for p in scaffold_boss.reassert(self.tmp / "b", "packsmith")))

    # — Peaceful while the anchor is unloaded: the boss marks its fight gone
    def test_the_boss_marks_its_fight_gone_on_peaceful(self):
        run(scaffold_boss.main, str(SPEC), "--out", str(self.tmp / "b"))
        orphan = self.fn() / "boss" / "orphan_check.mcfunction"
        body = orphan.read_text(encoding="utf-8")
        line = "execute if score #diff packsmith.ember_warden.st matches 0 run scoreboard players operation #gone packsmith.ember_warden.fid = @s packsmith.ember_warden.fid"
        self.assertIn(line, body)
        orphan.write_text(body.replace(line + "\n", ""), encoding="utf-8")
        self.assertNotEqual(scaffold_boss.reassert(self.tmp / "b", "packsmith"), [])

    # — a dye colour in a book's banner pattern is not a text colour
    def test_colour_check_judges_text_components_only(self):
        run(scaffold_boss.main, str(SPEC), "--out", str(self.tmp / "b"))
        give = self.fn() / "books" / "give.mcfunction"
        give.parent.mkdir(parents=True, exist_ok=True)
        give.write_text('give @s white_banner[banner_patterns=[{pattern:"minecraft:border",color:"lime"}]]\n', encoding="utf-8")
        self.assertEqual([p for p in scaffold_boss.reassert(self.tmp / "b", "packsmith") if "colour" in p], [])
        give.write_text('tellraw @s {text:"x",color:"pink"}\n', encoding="utf-8")
        self.assertTrue(any("not a chat colour" in p for p in scaffold_boss.reassert(self.tmp / "b", "packsmith")))

    def test_withdraw_and_vanish_send_the_adds_below_the_floor_before_the_kill(self):
        A = "@e[tag=packsmith.ember_warden.add,tag=packsmith.ember_warden.mine]"
        V = "execute as @e[tag=packsmith.ember_warden.add] if score @s packsmith.ember_warden.fid = #b packsmith.ember_warden.fid"
        seq = {("anchor", "withdraw"): [f"execute as {A} on passengers run ride @s dismount", f"tp {A} ~ -300 ~", f"kill {A}"],
               ("boss", "vanish"): [f"{V} on passengers run ride @s dismount", f"{V} run tp @s ~ -300 ~", f"{V} run kill @s"]}
        run(scaffold_boss.main, str(SPEC), "--out", str(self.tmp / "b"))
        self.assertEqual(scaffold_boss.reassert(self.tmp / "b", "packsmith"), [])
        for (d, name), want in seq.items():
            lines = (self.fn() / d / f"{name}.mcfunction").read_text(encoding="utf-8").splitlines()
            i = lines.index(want[2])
            self.assertEqual(lines[i - 2:i + 1], want, name)
        self.assertIn("CanPickUpLoot:0b", (self.fn() / "boss" / "phase_3.mcfunction").read_text(encoding="utf-8"))
        withdraw = (self.fn() / "anchor" / "withdraw.mcfunction").read_text(encoding="utf-8").splitlines()
        b = withdraw.index("tp @e[tag=packsmith.ember_warden.boss,tag=packsmith.ember_warden.mine] ~ -300 ~")
        self.assertEqual(withdraw[b - 1], "execute as @e[tag=packsmith.ember_warden.boss,tag=packsmith.ember_warden.mine] on passengers run ride @s dismount")
        # mutants: the tp removed / moved after its kill / moved to the top; the tp aimed at other adds;
        # an extra in-place kill before the pair; the dismount removed - each fails the re-read
        for (d, name), (dis, tp, kill) in seq.items():
            mutants = (lambda ls: [l for l in ls if l != tp],
                       lambda ls: [l for l in ls if l != tp] + [tp],
                       lambda ls: [tp] + [l for l in ls if l != tp],
                       lambda ls: [l.replace("packsmith.ember_warden.add", "packsmith.other.add") if l == tp else l for l in ls],
                       lambda ls: [kill] + ls,
                       lambda ls: [l for l in ls if l != dis])
            for k, mutate in enumerate(mutants):
                out = self.tmp / f"d17_{name}_{k}"
                run(scaffold_boss.main, str(SPEC), "--out", str(out))
                f = out / "data" / "packsmith" / "function" / "ember_warden" / d / f"{name}.mcfunction"
                f.write_text("\n".join(mutate(f.read_text(encoding="utf-8").splitlines())) + "\n", encoding="utf-8")
                self.assertTrue(any("sent to y -300 immediately before" in p for p in scaffold_boss.reassert(out, "packsmith")),
                                (name, k))
        # a boss whose id starts with "add" is not mistaken for an add kill
        out = self.tmp / "d17_adder"
        code, msg = run(scaffold_boss.main, str(self.spec(id="adder", name="The Adder")), "--out", str(out))
        self.assertEqual(code, 0, msg)
        self.assertEqual(scaffold_boss.reassert(out, "packsmith"), [])
        # mobs that pick up items whatever the flag says are refused as adds
        for mob in ("minecraft:sulfur_cube", "minecraft:allay"):
            spec = json.loads(SPEC.read_text(encoding="utf-8"))
            spec["phases"][1]["adds"] = {"mob": mob, "count": 2}
            sp = self.tmp / f"spec_{mob.split(':')[1]}.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")
            code, msg = run(scaffold_boss.main, str(sp), "--out", str(self.tmp / f"refused_{mob.split(':')[1]}"))
            self.assertEqual(code, 1, mob)
            self.assertIn("picks up items whatever CanPickUpLoot says", msg)
        # the boss's own riders, and an add that may pick up loot
        for rel, old, new, msg in ((("anchor", "withdraw"), "execute as @e[tag=packsmith.ember_warden.boss,tag=packsmith.ember_warden.mine] on passengers run ride @s dismount\n", "", "boss's riders"),
                                   (("boss", "vanish"), "execute on passengers run ride @s dismount\n", "", "boss's riders"),
                                   (("boss", "phase_3"), "CanPickUpLoot:0b,", "", "CanPickUpLoot")):
            out = self.tmp / f"d17_{rel[1]}_{msg[:4]}"
            run(scaffold_boss.main, str(SPEC), "--out", str(out))
            f = out / "data" / "packsmith" / "function" / "ember_warden" / rel[0] / f"{rel[1]}.mcfunction"
            body = f.read_text(encoding="utf-8")
            self.assertIn(old, body, rel)
            f.write_text(body.replace(old, new), encoding="utf-8")
            self.assertTrue(any(msg in p for p in scaffold_boss.reassert(out, "packsmith")), rel)


class TestTestServerIsolation(Temp):
    """item 1, after the defaults are unchanged; isolate() is opt-in; a Server keeps its own port;
    a folder that cannot be cleared is refused with a way out."""

    def setUp(self):
        super().setUp()
        sys.path.insert(0, str(SCRIPTS / "vendor"))
        import test_server
        self.ts = test_server
        self.saved = (test_server.RUN, test_server.PORT, test_server.RPORT, test_server.JAR)

    def tearDown(self):
        self.ts.RUN, self.ts.PORT, self.ts.RPORT, self.ts.JAR = self.saved
        super().tearDown()

    def test_defaults_are_the_old_ones(self):
        import importlib
        ts = importlib.reload(self.ts)
        self.ts = ts
        self.assertEqual(ts.RUN.name, "packsmith_datapack_server")
        self.assertEqual((ts.PORT, ts.RPORT), (25621, 25620))

    def test_isolate_gives_a_fresh_folder_and_free_ports_and_sets_the_globals(self):
        run1 = self.ts.isolate()
        run2 = self.ts.isolate()
        try:
            self.assertNotEqual(run1[0], run2[0])
            self.assertEqual((self.ts.RUN, self.ts.PORT, self.ts.RPORT), run2)
            self.assertNotEqual(run2[1], run2[2])
            self.assertTrue(run2[0].is_dir())
        finally:
            for r in (run1[0], run2[0]):
                shutil.rmtree(r, ignore_errors=True)

    def test_a_server_keeps_its_own_rcon_port(self):
        s = self.ts.Server(None, self.tmp / "latest.log", 40001)
        self.ts.RPORT = 40002
        self.assertEqual(s.rport, 40001)

    def test_a_folder_that_cannot_be_cleared_is_refused_with_a_way_out(self):
        eula = mock.patch.dict(os.environ, {"PACKSMITH_ACCEPT_EULA": "true"})          # the jar is an empty file: no server starts
        eula.start()
        self.addCleanup(eula.stop)
        jar = self.tmp / "server.jar"
        jar.write_bytes(b"")
        run_dir = self.tmp / "run"
        (run_dir / "world").mkdir(parents=True)
        self.ts.RUN, self.ts.JAR = run_dir, jar
        real_rmtree, real_conn = self.ts.shutil.rmtree, self.ts.socket.create_connection

        def port_free(*a, **k):
            raise OSError("refused")
        self.ts.shutil.rmtree = lambda *a, **k: None               # the leftovers cannot be deleted
        self.ts.socket.create_connection = port_free
        try:
            z = self.tmp / "p.zip"
            z.write_bytes(b"PK")
            with self.assertRaises(RuntimeError) as cm:
                with self.ts.boot(z):
                    pass
            self.assertIn("isolate()", str(cm.exception))
        finally:
            self.ts.shutil.rmtree, self.ts.socket.create_connection = real_rmtree, real_conn


class TestJigsawNew(Temp):
    def make(self, *extra):
        code, out = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / "j"), *extra)
        self.assertEqual(code, 0, out)
        return self.tmp / "j"

    def gen(self, j):
        r = subprocess.run([sys.executable, "-X", "utf8", str(j / "gen_toy_keep.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads((j / "pack" / "data" / "packsmith" / "worldgen" / "structure" / "toy_keep.json").read_text()), r.stdout

    def test_skeleton_runs_and_emits_a_pack(self):
        j = self.make()
        s, _ = self.gen(j)
        self.assertEqual((s["type"], s["step"], s["max_distance_from_center"]["horizontal"]),
                         ("minecraft:jigsaw", "strongholds", 128))
        self.assertEqual(s["project_start_to_heightmap"], "WORLD_SURFACE_WG")
        d = j / "pack" / "data" / "packsmith"
        self.assertTrue((d / "worldgen" / "template_pool" / "toy_keep" / (s["start_pool"].split("/")[-1] + ".json")).exists())
        self.assertEqual(len(list((d / "structure" / "toy_keep").glob("*.nbt"))), 4)

    def test_nether_preset_and_adaptation_budget(self):
        j = self.make("--nether", "--terrain", "bury")
        s, _ = self.gen(j)
        self.assertNotIn("project_start_to_heightmap", s)
        self.assertEqual(s["start_height"]["value"]["absolute"], 32)
        self.assertEqual(s["max_distance_from_center"]["horizontal"], 116)

    def test_non_square_model_is_not_cropped(self):
        j = self.make()
        g = j / "gen_toy_keep.py"
        src = g.read_text(encoding="utf-8").replace("    w, h = 64, 48\n    B = np.full((w, h, w), OMIT, dtype=np.uint8)",
                                                    "    w, h = 64, 48\n    B = np.full((w, h, 128), OMIT, dtype=np.uint8)")
        self.assertIn("(w, h, 128)", src)
        g.write_text(src, encoding="utf-8")
        _, out = self.gen(j)
        self.assertIn("8 tiles", out)
        written, total = [int(x) for x in out.split(", ")[-1].split(" cells")[0].split(" of ")]
        self.assertEqual(written, total)

    def test_rerun_refuses_to_overwrite_an_edited_model(self):
        j = self.make()
        g = j / "gen_toy_keep.py"
        g.write_text(g.read_text(encoding="utf-8") + "\n# my hand-built model\n", encoding="utf-8")
        code, _ = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(j))
        self.assertNotEqual(code, 0)
        self.assertIn("# my hand-built model", g.read_text(encoding="utf-8"))

    def test_nether_biomes(self):
        j = self.make("--nether")
        s, _ = self.gen(j)
        self.assertEqual(s["biomes"], "#minecraft:is_nether")  # a bare tag string; a list holding it fails to load
        code, out = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / "j2"), "--nether",
                        "--biomes", "minecraft:plains")
        self.assertEqual(code, 1, out)
        code, out = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / "j3"),
                        "--biomes", "#minecraft:is_forest,minecraft:plains")
        self.assertEqual(code, 1, out)
        self.assertFalse((self.tmp / "j3").exists(), "a refused run leaves no staging folder")
        for bad in ("#minecraft:is_nether", "minecraft:nether_wastes", ","):   # nether without --nether; empty
            code, out = run(jigsaw_new.main, "--name", "toy_keep", "--out", str(self.tmp / "j4"), "--biomes", bad)
            self.assertEqual(code, 1, bad + out)
            self.assertFalse((self.tmp / "j4").exists())
        g = j / "gen_toy_keep.py"   # the skeleton itself refuses the bad shape an agent might type back in
        g.write_text(g.read_text(encoding="utf-8").replace("BIOMES = '#minecraft:is_nether'", "BIOMES = ['#minecraft:is_nether']"),
                     encoding="utf-8")
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(g)], capture_output=True, text=True, cwd=j)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("bare '#ns:tag'", r.stderr)

    def test_bad_name_and_repo_refused(self):
        code, _ = run(jigsaw_new.main, "--name", "Bad Name", "--out", str(self.tmp / "j"))
        self.assertEqual(code, 1)
        self.assert_refused_in_repo(jigsaw_new.main, "--name", "toy_keep")


HEADER_FILES = ("agents/*.md", "skills/*/SKILL.md")


def frontmatter_problems(text: str, where: str, need_tools: bool) -> list:
    """What Claude Code's YAML reader would make of a header (PyYAML, not a hand-rolled check, is the
    authority). It must parse; name, description (and an agent's tools) must be there and not empty; and every
    single-line value must read back whole: a ' #' turns the rest into a comment (a cut-short description), and an
    escape inside quotes changes the text, so either one is a finding."""
    import re
    import yaml
    text = text.lstrip("\ufeff")
    m = re.match(r"---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    if not m:
        return [f"{where}: no frontmatter"]
    block = m.group(1)
    try:
        data = yaml.safe_load(block)
    except yaml.YAMLError as e:
        return [f"{where}: YAML refuses the header ({str(e).splitlines()[0]})"]
    if not isinstance(data, dict):
        return [f"{where}: the header is not a mapping"]
    out = [f"{where}: {k} is missing or empty" for k in ("name", "description") + (("tools",) if need_tools else ())
           if not data.get(k)]
    lines = block.splitlines()
    for i, line in enumerate(lines):
        k, sep, raw = line.partition(":")
        raw = raw.strip()
        more = i + 1 < len(lines) and lines[i + 1][:1].isspace()     # the value goes on over indented lines
        if line[:1].isspace() or not sep or not raw or raw[0] in "|>[{" or more:
            continue                                   # block scalars, flow lists and folded values read as YAML says
        val = data.get(k.strip())
        if not isinstance(val, str):
            continue
        want = raw[1:-1] if raw[0] in "\"'" and len(raw) > 1 and raw[-1] == raw[0] else raw
        if val != want:
            out.append(f"{where}: {k.strip()} reads as {len(val)} of its {len(want)} characters (a ' #' comment or an "
                       f"escape changes it)")
    return out


class TestFrontmatter(unittest.TestCase):
    """every agent's and skill's header reads whole, the way Claude Code reads it."""

    def files(self):
        return sorted(p for g in HEADER_FILES for p in REPO.glob(g))

    def test_every_header_parses_whole(self):
        bad = [x for p in self.files() for x in
               frontmatter_problems(p.read_text(encoding="utf-8"), p.relative_to(REPO).as_posix(), p.parent.name == "agents")]
        self.assertEqual(bad, [])
        self.assertEqual(len(self.files()), 16)               # 11 agents and 5 skills: a pass over them all

    def test_the_broken_shapes_are_caught_and_good_ones_pass(self):
        h = lambda d, extra="": f"---\nname: x\ndescription: {d}\ntools: Read\n{extra}---\n"   # noqa: E731
        for bad in ("Drafts a page; gaps become [NOTE: ...] questions.",          # ': ' -> YAML refuses
                    "a trade (map loot, #mypack:cartographer tag)",              # ' #' -> cut short
                    '"reads D:\\work\\pack"', "'the pack's namespace'", '"a \\q escape"', '"a: b'):
            self.assertTrue(frontmatter_problems(h(bad), "x", True), bad)
        self.assertTrue(frontmatter_problems("---\nname: x\ndescription: d\ntools:\n---\n", "x", True))   # empty tools
        for good in ('"a: b #c"', "plain words, no colon-space", "'single: quoted'"):
            self.assertEqual(frontmatter_problems(h(good), "x", True), [], good)
        self.assertEqual(frontmatter_problems("---\nname: x\ndescription: |\n  a: b\ntools: [Read, Grep]\n---\n", "x", True), [])
        self.assertEqual(frontmatter_problems("\ufeff---\nname: x\ndescription: d\ntools: Read\n---", "x", True), [])
        self.assertEqual(frontmatter_problems("---\nname: x\ndescription: a long one\n  that folds on\ntools: Read\n---\n",
                                              "x", True), [])                       # confirming 8: a folded value

if __name__ == "__main__":
    unittest.main()
