"""tools/leak_gate.py on throwaway repositories. The planted strings are put together at run time, so this file is clean."""
import contextlib
import gzip
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import leak_gate  # noqa: E402

AT, BS = chr(64), chr(92)
NAME = "zork" + "lington"                                    # stands for a private name in the test's own list
PLANTS = {
    "email": f"write to jo{AT}mail.test.org",
    "home path": f"C:{BS}Users{BS}jo{BS}packs",
    "home path 2": "C:/" + "Users/jo/packs",
    "home path 3": "/ho" + "me/jo/packs",
    "long id": "channel " + "12345678" * 2 + "90",
    "secrets folder": "see _sec" + "rets/key.txt",
    "change record": "# TC" + "-023 fix",
    "private name": f"made by {NAME.title()}",
}


def png(text):
    def chunk(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", b"\0" * 13) + chunk(b"zTXt", b"Comment\0\0" + zlib.compress(text)) + chunk(b"IEND", b"")


class LeakGate(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="leak_gate_test_"))
        self.addCleanup(shutil.rmtree, self.root, onexc=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
        self.git("init", "-q")
        self.write(".gitignore", "_private/\n")
        self.write("_private/denylist.txt", f"# a comment\n{NAME}\n")
        self.write("README.md", "A clean file. someone" + AT + "example.com is an example.\n")
        self.commit()

    def git(self, *args, name="Packsmith", mail="p" + AT + "example.invalid"):
        env = dict(os.environ, GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=mail, GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=mail)
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, env=env)

    def write(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def commit(self, **who):
        self.gate("--write-manifest")
        self.git("add", "-A")
        self.git("commit", "-qm", "change", **who)

    def gate(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = leak_gate.main([str(self.root), *args])
        return code, out.getvalue()

    def test_a_clean_repository_passes(self):
        code, out = self.gate()
        self.assertEqual(code, 0, out)
        self.assertIn("PASS", out)

    def test_every_planted_string_fails(self):
        for i, text in enumerate(PLANTS.values()):
            self.write(f"n{i}.md", f"ok\n{text}\n")
        code, out = self.gate("--write-manifest")
        self.assertEqual(code, 1, out)
        for i, kind in enumerate(PLANTS):                    # each is found on its own, by its own rule
            self.assertRegex(out, "FAIL " + kind.rstrip(" 23") + rf": n{i}\.md", kind)

    def test_inside_packed_files(self):
        t = PLANTS["private name"].encode()
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("data/a.json", t)
        packed = {"a.nbt": gzip.compress(b"\n\0\0\x08\0\x01a\0" + bytes([len(t)]) + t), "a.zip": z.getvalue(), "a.png": png(t),
                  "a16.txt": t.decode().encode("utf-16")}
        for name, raw in packed.items():
            self.write(name, raw)
        code, out = self.gate("--write-manifest")
        self.assertEqual(code, 1, out)
        for name in packed:
            self.assertIn(f"private name: {name}", out)

    def test_a_file_name_fails(self):
        self.write(f"{NAME}.md", "fine\n")
        self.assertEqual(self.gate("--write-manifest")[0], 1)

    def test_an_unreadable_file_is_not_a_pass(self):
        self.write("blob.bin", bytes(range(256)) * 4)
        code, out = self.gate("--write-manifest")
        self.assertEqual(code, 2, out)
        self.assertIn("NOT CLEARED", out)

    def test_history_is_read(self):
        self.write("old.md", PLANTS["private name"])
        self.commit()
        (self.root / "old.md").unlink()
        self.commit()
        code, out = self.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("old.md @ history", out)

    def test_a_private_committer_fails(self):
        self.write("more.md", "fine\n")
        self.commit(name=NAME)
        code, out = self.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("private name: commit", out)

    def test_no_list_or_an_empty_one_is_not_a_pass(self):
        self.write("_private/denylist.txt", "# nothing\n")
        self.assertEqual(self.gate()[0], 2)
        (self.root / "_private/denylist.txt").unlink()
        self.assertEqual(self.gate()[0], 2)

    def test_the_manifest_holds_both_ways(self):
        self.write("extra.md", "fine\n")
        code, out = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("not in MANIFEST.txt: extra.md", out)
        (self.root / "extra.md").unlink()
        (self.root / "README.md").unlink()
        self.assertIn("but not in the repository: README.md", self.gate()[1])

    def test_an_ignored_file_that_is_tracked_fails(self):
        self.git("add", "-f", "_private/denylist.txt")
        code, out = self.gate()
        self.assertEqual(code, 1, out)
        self.assertIn("tracked although git ignores it", out)

    def test_an_allowed_line_passes_only_there_and_must_be_used(self):
        line = PLANTS["private name"]
        self.write("a.md", line + "\n")
        self.write("tools/leak_allow.json", json.dumps([{"file": "a.md", "text": line, "reason": "a public credit"}]))
        code, out = self.gate("--write-manifest")
        self.assertEqual(code, 0, out)
        self.write("b.md", line + "\n")
        self.assertEqual(self.gate("--write-manifest")[0], 1)
        (self.root / "b.md").unlink()
        self.write("a.md", "fine\n")
        code, out = self.gate("--write-manifest")
        self.assertEqual(code, 1)
        self.assertIn("nothing uses the entry", out)


if __name__ == "__main__":
    unittest.main()
