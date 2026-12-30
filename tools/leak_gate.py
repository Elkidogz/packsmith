"""Refuse to publish this repository while anything private is in it. Read-only, except --write-manifest.

    python -I -X utf8 tools/leak_gate.py [ROOT] [--denylist FILE] [--write-manifest]

It reads every file git would publish (tracked, or new and not ignored), the file names, and every commit reachable
from any branch or tag: author, committer, message and old file versions. gzip, .nbt, zip, PNG text and Ogg tags are
unpacked. It looks for:
- the general patterns below: home paths, email addresses, long numeric ids, a secrets folder, change-record numbers;
- your own names, hosts and projects: one regular expression per line in _private/denylist.txt, which git ignores. The
  list is private itself, so it is never in the repository. No list, or an empty one, is a failure and not a pass.
MANIFEST.txt names every file that ships. A file missing from it, or named but gone, is a failure, so nothing slips in.
tools/leak_allow.json holds the few lines that may match, each {file, text, reason}; an entry nothing uses is a failure.

Exit 0 nothing found, 1 something found, 2 the check could not be done in full.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import re
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
from leak_check import LONG, TEXT, gz_fields, tags, text_of  # noqa: E402

TAG = "[leak_gate]"
MANIFEST, ALLOW = "MANIFEST.txt", "tools/leak_allow.json"
GENERAL = {
    "home path": r"(?i)\b[a-z]:[\\/]+users[\\/]+(?!someone\b)\w|(?<![\w.])/(?:c/users|users|home)/(?!someone\b)\w",
    "email": r"[A-Za-z0-9._%+-]+@(?!example\.|users\.noreply\.github\.com\b)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b",
    "long id": r"(?<![\w.-])\d{17,20}(?![\w.])",
    "secrets folder": r"(?<!\w)_secret[s]\b",
    "change record": r"\bTC[DR]?-\d",
}
MAIL_OK = re.compile(r"noreply@anthropic\.com\b")           # the co-author trailer


class Gate:
    def __init__(self, names, allow=()):
        self.rules = [(k, re.compile(v)) for k, v in GENERAL.items()] + [("private name", re.compile(f"(?i:{n})")) for n in names]
        self.allow = {(a["file"], a["text"]): 0 for a in allow}
        self.found, self.unread, self.read = [], [], 0

    def line(self, where: str, text: str) -> None:
        for kind, rx in self.rules:
            for m in rx.finditer(text):
                if kind == "email" and MAIL_OK.match(m.group()):
                    continue
                key = (where.split(" @ ")[0], text.strip())
                if key in self.allow:
                    self.allow[key] += 1
                else:
                    self.found.append((kind, where, text[max(0, m.start() - 30):m.end() + 30].strip()))
                break

    def runs(self, where: str, body: bytes, rx=TEXT) -> None:
        for r in rx.findall(body):
            self.line(where, r.decode("latin1"))

    def blob(self, where: str, name: str, raw: bytes, depth: int = 0) -> None:
        self.read += 1
        if name == ALLOW and not depth:                  # each text is judged as the line of the file it names
            try:
                for e in json.loads(raw):
                    self.line(e["file"], e["text"])
                    self.line(where, f"{e['file']} {e['reason']}")
            except (ValueError, KeyError, TypeError) as e:
                self.unread.append(f"{where}: {e}")
            return
        ext = Path(name).suffix.lower()
        try:
            if raw[:4] == b"PK\x03\x04":
                if depth > 2:
                    raise ValueError("zips nested too deep")
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    self.runs(where, z.comment)
                    for i in z.infolist():
                        self.line(where, i.filename)
                        self.blob(where, i.filename, z.read(i), depth + 1)
                return
            if raw[:2] == b"\x1f\x8b":
                for f in gz_fields(raw):
                    self.runs(where, f)
                self.runs(where, gzip.decompress(raw))
                return
            text = text_of(raw)
            if text is not None:
                for x in text.decode("utf-8", "replace").splitlines():
                    self.line(where, x)
            elif ext in (".png", ".ogg"):
                for t in tags(ext, raw):
                    self.runs(where, t)
                self.runs(where, raw, LONG)
            else:
                self.unread.append(where)
        except (OSError, EOFError, ValueError, IndexError, zlib.error, zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
            self.unread.append(f"{where}: {type(e).__name__}: {e}")


def git(root, *args, data=None) -> bytes:
    p = subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True)
    if p.returncode:
        raise RuntimeError(f"git {args[0]}: {p.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return p.stdout


def published(root) -> list:
    out = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").decode("utf-8")
    return sorted({n for n in out.split("\0") if n and (root / n).is_file()})


def history(root, gate: Gate) -> int:
    """Every commit's people and message, and every file version any branch, tag or stash still holds."""
    revs = git(root, "rev-list", "--all").decode().split()
    if not revs:
        return 0
    for rec in git(root, "log", "--all", "--format=%h%x1f%an%n%ae%n%cn%n%ce%n%B%x1e").decode("utf-8", "replace").split("\x1e"):
        h, _, body = rec.strip().partition("\x1f")
        for x in body.splitlines():
            gate.line(f"commit {h}", x)
    for ref in git(root, "for-each-ref", "--format=%(refname) %(contents)").decode("utf-8", "replace").splitlines():
        gate.line("a branch or tag", ref)
    ids = dict(x.partition(" ")[::2] for x in git(root, "rev-list", "--objects", "--all").decode("utf-8", "replace").splitlines())
    out, i = git(root, "cat-file", "--batch", data="\n".join(ids).encode()), 0
    while i < len(out):
        j = out.index(b"\n", i)
        sha, kind, size = out[i:j].decode().split()
        raw, i = out[j + 1:j + 1 + int(size)], j + 2 + int(size)
        if kind == "blob":
            gate.line(f"{ids[sha]} @ history", ids[sha])
            gate.blob(f"{ids[sha]} @ history", ids[sha], raw)
    return len(revs)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", type=Path, default=HERE.parent)
    ap.add_argument("--denylist", type=Path, help="default ROOT/_private/denylist.txt")
    ap.add_argument("--write-manifest", action="store_true", help="rewrite MANIFEST.txt from what git would publish, then check")
    a = ap.parse_args(argv)
    root, deny = a.root.resolve(), a.denylist or a.root / "_private/denylist.txt"
    try:
        names = [x.strip() for x in deny.read_text(encoding="utf-8").splitlines() if x.strip() and x[0] != "#"]
        if not names:
            raise ValueError(f"{deny} is empty")
        allow = json.loads((root / ALLOW).read_text(encoding="utf-8")) if (root / ALLOW).is_file() else []
        if any(set(e) != {"file", "text", "reason"} or not e["reason"].strip() for e in allow):
            raise ValueError(f"every {ALLOW} entry needs file, text and a reason")
        gate = Gate(names, allow)
        files = published(root)
        if not files:
            raise ValueError("git would publish no files, so nothing was checked")
    except (OSError, ValueError, RuntimeError, re.error, TypeError) as e:
        print(f"{TAG} CANNOT CHECK: {e}")
        return 2
    if a.write_manifest:
        (root / MANIFEST).write_text("\n".join(sorted({*files, MANIFEST})) + "\n", encoding="utf-8", newline="\n")
        files = published(root)
    problems = []
    listed = set((root / MANIFEST).read_text(encoding="utf-8").split("\n")) - {""} if (root / MANIFEST).is_file() else set()
    problems += [f"not in {MANIFEST}: {n}" for n in files if n not in listed]
    problems += [f"in {MANIFEST} but not in the repository: {n}" for n in sorted(listed - set(files))]
    ignored = git(root, "ls-files", "-z", "--cached", "--ignored", "--exclude-standard").decode("utf-8").split("\0")
    problems += [f"tracked although git ignores it: {n}" for n in ignored if n]
    for n in files:
        gate.line(n, n)
        gate.blob(n, n, (root / n).read_bytes())
    try:
        commits = history(root, gate)
    except (RuntimeError, ValueError, KeyError) as e:
        print(f"{TAG} CANNOT CHECK the history: {e}")
        return 2
    problems += [f"{ALLOW}: nothing uses the entry for {f}: {t[:60]}" for (f, t), k in gate.allow.items() if k < 2]   # 1 is the entry itself
    for kind, where, text in gate.found:
        problems.append(f"{kind}: {where}: {text}")
    for p in problems:
        print(f"  FAIL {p}")
    for u in gate.unread:
        print(f"  UNREAD {u}")
    print(f"{TAG} {len(files)} files, {gate.read} contents read, {commits} commit(s), {len(names)} private patterns, "
          f"{len(allow)} allowed line(s): {len(problems)} problem(s), {len(gate.unread)} unreadable")
    print(f"{TAG} " + ("FAIL" if problems else "NOT CLEARED" if gate.unread else "PASS"))
    return 1 if problems else 2 if gate.unread else 0


if __name__ == "__main__":
    sys.exit(main())
