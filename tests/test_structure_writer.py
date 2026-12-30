"""Tests for modified UTF-8 in the structure writer, isolate()'s prune reaching only its own folders,
and a trial key's colour. Stdlib unittest; offline."""
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
VENDOR = SCRIPTS / "vendor"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(VENDOR))

import _config  # noqa: E402
import structure_writer as SW  # noqa: E402
import test_server  # noqa: E402
from anvil import nbt  # noqa: E402


class TestModifiedUtf8Writer(unittest.TestCase):
    """w_str writes what 26.3's readUTF reads (premise check measured these byte forms against JDK 25)."""

    def body(self, s):
        b = SW.w_str(s)
        (n,) = struct.unpack(">H", b[:2])
        self.assertEqual(n, len(b) - 2, "the length prefix counts bytes")
        return b[2:]

    def test_supplementary_character_is_two_3_byte_units(self):
        self.assertEqual(self.body("\U0001F600"), bytes.fromhex("eda0bdedb880"))
        self.assertNotIn(b"\xf0", self.body("a \U00013000 hieroglyph"))       # NEGATIVE: no 4-byte sequence

    def test_nul_is_c0_80(self):
        self.assertEqual(self.body("a\x00b"), b"a\xc0\x80b")

    def test_lone_surrogate_is_written_not_raised(self):
        self.assertEqual(self.body("\ud800"), bytes.fromhex("eda080"))

    def test_over_long_string_is_refused_by_name(self):
        SW.w_str("x" * 65535)                                            # the limit itself is fine
        with self.assertRaisesRegex(ValueError, "the limit is 65535"):   # NEGATIVE: 4 x 16384 = 65536 bytes
            SW.w_str("\U0001F600" * 10923)

    def test_plain_strings_are_byte_identical_to_before(self):
        for s in ("minecraft:stone", "café 中", ""):
            self.assertEqual(self.body(s), s.encode("utf-8"))

    def test_matches_the_reader_and_the_anvil_encoder(self):
        for s in ("\U0001F600", "x\x00y", "\U00013000\U00013001 ok", "\ud800", "plain", "é中"):
            raw = self.body(s)
            self.assertEqual(raw, nbt._mutf8_encode(s), repr(s))
            self.assertEqual(nbt._mutf8_decode(raw), s, repr(s))


class TestIsolatePrune(unittest.TestCase):
    """the prune removes only old folders named prefix + mkdtemp's 8 characters."""
    P = "elk_r38_prune_"

    def setUp(self):
        self.base = pathlib.Path(tempfile.gettempdir())
        old = time.time() - 3 * 86400
        self.mine_old = self.base / (self.P + "ab_cd123")           # isolate()'s shape, 3 days old: pruned
        self.stranger = self.base / (self.P + "keep_this_folder")   # NEGATIVE: the prefix, not the shape: kept
        self.near = self.base / (self.P + "x_ab12cd34")             # NEGATIVE: 10 characters after the prefix: kept
        self.mine_new = self.base / (self.P + "zz999999")           # NEGATIVE: the shape, but young: kept
        for d in (self.mine_old, self.stranger, self.mine_new, self.near):
            d.mkdir(exist_ok=True)
            (d / "f.txt").write_text("x")
        for d in (self.mine_old, self.stranger, self.near):
            os.utime(d, (old, old))
        self.saved = (test_server.RUN, test_server.PORT, test_server.RPORT)

    def tearDown(self):
        for d in self.base.glob(self.P + "*"):
            shutil.rmtree(d, ignore_errors=True)
        test_server.RUN, test_server.PORT, test_server.RPORT = self.saved

    def test_prune_reaches_only_its_own_folders(self):
        run, _, _ = test_server.isolate(self.P)
        self.assertFalse(self.mine_old.exists())
        self.assertTrue(self.stranger.exists())
        self.assertTrue(self.mine_new.exists())
        self.assertTrue(self.near.exists())
        # ACCEPTED RESIDUAL: a stranger named prefix + exactly 8 of [a-z0-9_] and a day old is
        # indistinguishable from isolate()'s own folder and is pruned (docs/ORIGINS.md says so)
        self.assertRegex(run.name, "^" + self.P + "[a-z0-9_]{8}$")   # the shape the prune matches is what mkdtemp makes


@unittest.skipUnless(_config.get("vanilla_reports"), "needs the vanilla_reports setting")
class TestTrialKeyColour(unittest.TestCase):
    """a key colour that is not a chat colour or #RRGGBB is refused; good colours still build."""
    SPEC = HERE.parent / "templates" / "trial_spec.example.json"

    def run_with(self, colour):
        tmp = Path(tempfile.mkdtemp(prefix="elk_r38_trial_"))
        try:
            d = json.loads(self.SPEC.read_text(encoding="utf-8"))
            d["keys"][0]["color"] = colour
            (tmp / "spec.json").write_text(json.dumps(d), encoding="utf-8")
            return subprocess.run([sys.executable, "-I", "-X", "utf8", str(SCRIPTS / "scaffold_trial.py"), "--out",
                                   str(tmp / "out"), str(tmp / "spec.json")], capture_output=True, text=True)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_bossbar_colours_are_refused(self):
        for c in ("pink", "purple", "orange", None, ["red"], {"a": 1}, "#33CCFF00"):   # null, a list, a dict, 8-digit hex
            r = self.run_with(c)
            self.assertNotEqual(r.returncode, 0, c)
            self.assertIn("is not a chat colour", r.stdout + r.stderr, c)

    def test_chat_and_hex_colours_build(self):
        for c in ("aqua", "dark_aqua", "#33CCFF", "#33ccff"):
            r = self.run_with(c)
            self.assertEqual(r.returncode, 0, (c, r.stdout, r.stderr))


if __name__ == "__main__":
    unittest.main()
