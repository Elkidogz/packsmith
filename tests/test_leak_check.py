"""Tests for leak_check.py: one fixture per class, every state the two older scanners held, and the comments Robin said may stay.

Run:  python -I -X utf8 -m unittest discover -s datapack/tests -p test_leak_check.py -v
"""
import contextlib
import gzip
import io
import shutil
import struct
import sys
import tempfile
import unittest
import warnings
import zipfile
import zlib
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

os.environ["PACKSMITH_LEAK_NAMES"] = "robin,robinplays"      # the names this file plants
import leak_check  # noqa: E402

CLEAN = {
    "pack.mcmeta": '{"pack": {"description": "Glowing jellyfish for the End. [MyPack:end_lights_26.3.1.0.0]"}}',
    "data/x/function/spawn.mcfunction": "# spawns the boss at the altar\nsay hello\n",
    "data/x/loot_table/chest.json": '{"pools": [{"rolls": 1, "entries": [{"type": "item", "name": "minecraft:debug_stick"}]}]}',
    "data/x/function/skin.mcfunction": "# keeps alex and steve on the same team\n",
}
LEAKY = [
    "# TC\x2d023 R4 fix", "# tc\x2d023", "# the TC record", "# see TCD for the cause", "# TCR", "# docs/TC/records", "# guard (D3)", "# fixed in R17", "# R72: guard", "# D12: guard",
    "# see D3", "# D62 and D63", "# see D62. Next", "# per R72. Next", "# R72- ok", "# fixed in R72-R73 and D62-D63", "fix_TC\x2d023", "# https://github.com/someone/pack", "# fixed in gh #12", "# gh issue 12", "# closes issue #7", "# fixes #12", "# gh:owner/repo", 
    "# Robin asked for this", "# robin", "# ROBIN", "# Robins-Minecraft", "# by robinplays", "# ask me@example.com", "# C:\\Users\\someone\\pack", "# /c/Users/someone",
    "# /home/someone", "# in OneDrive", "# written by claude", "# MCDDD", 
    "# my_session_abcd1234", "# see DESIGN.md", "# TODO tidy this", "# todo", "# DEBUG start", "say [debug]", "# Debug: boss hp", "# api_key = abc", '"password": "x"', '"api_key": "x"',
    "MODRINTH_API_TOKEN=x",
]


def png(*chunks):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + b"\0\0\0\0"
    return b"\x89PNG\r\n\x1a\n" + b"".join(chunk(k, d) for k, d in (*chunks, (b"IEND", b"")))


def ogg(*tags):
    body = struct.pack("<I", 6) + b"vendor" + struct.pack("<I", len(tags))
    for t in tags:
        body += struct.pack("<I", len(t)) + t
    return b"OggS\0\xff\xfe\x00\x03vorbis" + body + b"\x00\xff\x80"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="leak_check_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def zip(self, entries, comment=b""):
        p = self.tmp / "pack.zip"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with zipfile.ZipFile(p, "w") as z:
                z.comment = comment
                for n, d in entries.items() if isinstance(entries, dict) else entries:
                    z.writestr(n, d)
        return p

    def run_it(self, path):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = leak_check.main([str(path)])
        return rc, out.getvalue()

    def with_entry(self, name, data):
        return self.run_it(self.zip({**CLEAN, name: data}))


class Found(Base):
    def test_functional_comments_stay(self):
        rc, out = self.run_it(self.zip(CLEAN))
        self.assertEqual(rc, 0, out)
        self.assertIn("4 entries read", out)

    def test_each_class_is_found(self):
        for text in LEAKY:
            with self.subTest(text):
                self.assertEqual(self.with_entry("data/x/function/a.mcfunction", text + "\n")[0], 1, text)

    def test_marker_lookalikes_in_a_pack_are_left_alone(self):
        for text in ("minecraft:stone", "x:r1", "1.R2.3", "note D=1", "RD2-D2", "version R2.3 here", "the D2-class door"):
            with self.subTest(text):
                self.assertEqual(self.with_entry("data/x/function/a.mcfunction", text + "\n")[0], 0, text)

    def test_inside_unpacked_nbt(self):
        rc, out = self.with_entry("data/x/structure/a.nbt", gzip.compress(b"\n\x00\x00\x08\x00\x06author\x00\x0fRobin was here\x00"))
        self.assertEqual(rc, 1, out)
        self.assertIn("1 .nbt unpacked", out)

    def test_a_length_byte_that_prints_does_not_hide_the_word(self):
        self.assertEqual(self.with_entry("data/x/structure/a.nbt", gzip.compress(b"\x08\x00\x04note\x00ATC\x2d023 fix\x00"))[0], 1)

    def test_a_clean_nbt_passes(self):
        rc, out = self.with_entry("data/x/structure/a.nbt", gzip.compress(b"\n\x00\x00\x08\x00\x04name\x00\x0fminecraft:stone\x00"))
        self.assertEqual(rc, 0, out)

    def test_wiki_md_at_the_root_only(self):
        # TC\x2d023 R50 (defect D38): a root wiki passes; its text is still scanned; look-alikes do not pass
        rc, out = self.with_entry("WIKI.md", "# The Archive\nA library under the hills.\n")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.with_entry("WIKI.md", "See TC\x2d023 and github.com/x/y\n")[0], 1)
        for name in ("WIKI.md.old", "WIKI.mdx", "WIKI.md/notes.json", "wiki/WIKI.md", "wiki.md", "README.md"):
            with self.subTest(name):
                rc, out = self.with_entry(name, "plain\n")
                self.assertEqual(rc, 1, out)
                self.assertIn("not pack content", out)

    def test_an_entry_name(self):
        self.assertEqual(self.run_it(self.zip({**CLEAN, "data/x/TC\x2d001.json": "{}"}))[0], 1)

    def test_the_first_of_two_entries_of_one_name(self):
        self.assertEqual(self.run_it(self.zip([*CLEAN.items(), ("data/x/a.json", "# TC\x2d023"), ("data/x/a.json", "{}")]))[0], 1)

    def test_one_stray_byte_does_not_hide_a_text_file(self):
        self.assertEqual(self.with_entry("data/x/function/a.mcfunction", b"# Robin\n\xff\n")[0], 1)

    def test_utf16_with_and_without_a_mark(self):
        for data in ("# TC\x2d023 fix\n".encode("utf-16"), ("# TC\x2d023 fix and more words to read\n" * 4).encode("utf-16-le")):
            self.assertEqual(self.with_entry("data/x/function/a.mcfunction", data)[0], 1)

    def test_gzip_is_found_by_its_bytes_not_its_name(self):
        for name in ("data/x/a.NBT", "data/x/a.txt", "data/x/a"):
            self.assertEqual(self.with_entry(name, gzip.compress(b"# Robin was here\n"))[0], 1, name)

    def test_gzip_header_fields(self):
        buf = io.BytesIO()
        with gzip.GzipFile(filename="robin.txt", fileobj=buf, mode="wb") as g:
            g.write(b"{}")
        self.assertEqual(self.with_entry("data/x/a.json.gz", buf.getvalue())[0], 1)

    def test_png_text_of_every_kind(self):
        for chunk in ((b"tEXt", b"Author\0Robin"), (b"zTXt", b"Author\0\0" + zlib.compress(b"Robin")), (b"iTXt", b"Author\0\0\0\0\0Robin"), (b"iTXt", b"Author\0\x01\0\0\0" + zlib.compress(b"Robin"))):
            with self.subTest(chunk[0]):
                self.assertEqual(self.with_entry("assets/x/textures/a.png", png(chunk))[0], 1)

    def test_a_plain_png_passes(self):
        self.assertEqual(self.with_entry("assets/x/textures/a.png", png((b"IDAT", b"\x00\xff$D4-G\xff")))[0], 0)

    def test_ogg_tags_however_short(self):
        rc, out = self.with_entry("assets/x/sounds/a.ogg", ogg(b"artist=Robin"))
        self.assertEqual(rc, 1, out)
        self.assertIn("person", out)

    def test_ogg_suno_tags_with_no_artist(self):
        rc, out = self.with_entry("assets/x/sounds/a.ogg", ogg(b"DESCRIPTION=made with suno; id=abc"))
        self.assertEqual(rc, 1, out)
        self.assertIn("tooling", out)

    def test_ogg_found_without_a_tag_header(self):
        self.assertEqual(self.with_entry("assets/x/sounds/a.ogg", b"\xff\x00artist=robinplays\x00\xff")[0], 1)

    def test_chance_letters_in_audio_pass(self):
        noise = b"OggS\0\xff$D4-G\xff5@ci.Um\xffGh-9\xfe%D4:\x00D62\xffR72:\xff"     # measured in a pack's music: none of these is a leak
        rc, out = self.with_entry("assets/x/sounds/a.ogg", noise)
        self.assertEqual(rc, 0, out)

    def test_a_zip_comment(self):
        self.assertEqual(self.run_it(self.zip(CLEAN, b"TC\x2d023 build"))[0], 1)

    def test_an_entry_comment(self):
        p = self.zip(CLEAN)
        with zipfile.ZipFile(p, "a") as z:
            info = zipfile.ZipInfo("data/x/b.json")
            info.comment = b"by Robin"
            z.writestr(info, "{}")
        self.assertEqual(self.run_it(p)[0], 1)

    def test_a_directory_entry_with_a_body(self):
        self.assertEqual(self.with_entry("data/x/dir/", "# TC\x2d023")[0], 1)

    def test_files_that_are_not_pack_content(self):
        for name in ("logs/build.log", "data/x/build.log", "notes.txt", "scripts/gen.py", "data/x/gen.py", ".git/config", ".git/HEAD", ".env", "data/.env", "__pycache__/a.pyc", "README.md"):
            with self.subTest(name):
                rc, out = self.with_entry(name, "{}")
                self.assertEqual(rc, 1, out)
                self.assertIn("not pack content", out)

    def test_every_hit_is_listed(self):
        rc, out = self.run_it(self.zip({f"data/x/function/{i}.mcfunction": "# TC\x2d001\n" for i in range(30)}))
        self.assertEqual(rc, 1)
        self.assertIn("30 found", out)
        self.assertEqual(out.count("TC reference:"), 30)

    def test_listing_text(self):
        for name, text, want in (("MODRINTH_DESCRIPTION.md", "Glowing jellyfish for the End.\n", 0), ("PATREON_POST.md", "Built under TC\x2d001.\n", 1)):
            p = self.tmp / name
            p.write_text(text, encoding="utf8")
            self.assertEqual(self.run_it(p)[0], want, name)


class NotCleared(Base):
    def test_no_entries_is_not_a_pass(self):
        self.assertEqual(self.run_it(self.zip({}))[0], 2)

    def test_only_folders_is_not_a_pass(self):
        self.assertEqual(self.run_it(self.zip({"data/": ""}))[0], 2)

    def test_not_a_zip(self):
        p = self.tmp / "pack.zip"
        p.write_text("x")
        self.assertEqual(self.run_it(p)[0], 2)

    def test_no_file(self):
        self.assertEqual(self.run_it(self.tmp / "gone.zip")[0], 2)

    def test_a_broken_gzip_is_not_skipped(self):
        self.assertEqual(self.with_entry("data/x/structure/a.nbt", b"\x1f\x8b broken")[0], 2)

    def test_a_corrupt_deflate_stream_is_not_a_traceback(self):
        raw = gzip.compress(b"")[:10] + b"\x07" + b"\0" * 20                  # a deflate block of a type that does not exist: zlib.error, not BadGzipFile
        self.assertEqual(self.with_entry("data/x/structure/a.nbt", raw)[0], 2)

    def test_a_nested_archive_is_reported_unread(self):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            z.writestr("a.txt", "# TC\x2d023")
        rc, out = self.with_entry("data/x/payload.bin", inner.getvalue())
        self.assertEqual(rc, 2, out)
        self.assertIn("UNREAD", out)


if __name__ == "__main__":
    unittest.main()
