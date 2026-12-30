"""Scan what ships for what must not. Read-only.

Names, private paths, secrets and development notes do not belong in a shipped zip; comments that explain a function do.
The names it looks for are yours: the leak_names setting. With none set it says so, and that check did not run.

A comment saying what a function does passes, and a change number, a GitHub link or a name does not. Every entry is read, `.nbt`, gzip, PNG text and Ogg tags unpacked, and the
count is printed: 0 found over 0 scanned is not a pass. A file it cannot see inside is reported, not cleared. Exit 0 means no pattern matched, which is not proof: read the zip's
list of files too. Give it every zip that ships, resource pack included, and the listing text.

    python -I -X utf8 leak_check.py PACK.zip        exit 0 nothing matched, 1 something found, 2 not fully read
    python -I -X utf8 leak_check.py LISTING.md
    python -I -X utf8 leak_check.py PACK.zip --accepted PACK/tests/dp_test.json

--accepted reads that file's leak_accepted list: a public name you have said may stay, in exactly named files.
    [{"term": "Name", "files": ["data/x/structure/y.nbt"], "quote": "<name>, YYYY-MM-DD: ..."}]
Only the person pattern skips it, and only there. A listed file that no longer holds the term is stale: exit 2.
"""
from __future__ import annotations

import gzip
import json
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _config  # noqa: E402
import pack_inventory  # noqa: E402

TAG = "[leak_check]"
TEXT = re.compile(rb"[\x20-\x7e]{4,}")        # the readable runs: unpacked NBT is binary, and its packed numbers throw up chance letters
LONG = re.compile(rb"[\x20-\x7e]{12,}")       # audio and images throw up far more of them
TEXT_FILES = (".md", ".txt", ".json", ".html", ".mcmeta")
UNPACKED = {".png", ".ogg"}                   # read through their own metadata, see tags()
PACK_ROOTS = ("pack.mcmeta", "pack.png", "data/", "assets/", "LICENSE")
ROOT_FILES = ("WIKI.md",)   # a player wiki may ship as WIKI.md at the root, matched exactly; its text is still scanned
DEV_FILE = re.compile(r"(?i)(?:^|/)(?:\.git|__pycache__|\.claude|\.vscode|\.idea)/|\.(?:log|py|pyc|bak|tmp|orig|swp|env|ps1|bat|sh)$|(?:^|/)(?:\.env|thumbs\.db|\.ds_store|desktop\.ini)$|(?:^|/)\.\.(?:/|$)")
PATTERNS = {k: re.compile(v.encode()) for k, v in {
    "TC reference": r"(?i:(?<![a-z0-9])tc[rd]?[-_]?\d|docs[\\/]+tc\b|\bdefect\s+D\d)|\bTC[RD]?\b",
    "GitHub reference": r"(?i)github|gitlab|bitbucket|\bgh\b[ -]*#?\d|\bgh:[\w.-]+/|\bgh (?:issue|pr|repo|api)\b|\b(?:issue|pr)\s*#\d|\b(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?|see|refs?)\s+#\d"
                        r"",
    "email": r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,}",
    "local path": r"(?i)[a-z]:[\\/]+users[\\/]|/(?:c|d|mnt)/users/|/users/\w|onedrive|appdata[\\/]|/home/\w|/tmp/",
    "tooling": r"(?i)\bclaude\b|\banthropic\b|\bsuno\b|\bMCDDD\b|\bMCJIG\b"
               r"|session_[0-9a-z]{8,}|DESIGN\.md",
    "dev log": r"(?i:\btodo\b|\bfixme\b|\bdebug\b)|\bHACK\b|\bTraceback\b",
    "secret": r"(?i)(?:api[_-]?token|api[_-]?key|password|secret|bearer|_token)[\"']?\s*[=:]",
}.items()}


def person_pattern():
    """The configured names as one pattern (each also matches with a trailing s), or None when no name is set."""
    names = _config.names()
    return re.compile(rb"(?i)\b(?:" + b"|".join(re.escape(n).encode() for n in names) + rb")s?\b") if names else None
# text only: packed bytes throw these up by chance
MARKER = re.compile(rb"(?<![\w.:/=-])[DR]\d{1,3}(?!\w|-(?![DR]\d)\w|\.\d)|(?i:(?<![a-z0-9])[a-z]:\\[a-z_ -]|(?<![a-z0-9])[a-z]:/[a-z])")


def text_of(body: bytes):
    """The bytes as text, or None. One stray byte must not put a file out of reach of the short patterns."""
    if body[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return body.decode("utf-16", "replace").encode("utf8", "replace")
    if body[:3] == b"\xef\xbb\xbf":
        return body[3:]
    if b"\0" in body[:4096]:
        return body.replace(b"\0", b"") if body[1:64:2].count(0) > 20 else None      # UTF-16 with no mark
    try:
        body.decode("utf8")
    except UnicodeDecodeError:
        return body if sum(b < 9 or 13 < b < 32 for b in body[:4096]) < 8 else None   # another single-byte encoding is still text
    return body


def gz_fields(raw: bytes) -> list:
    """The file name and comment a gzip header can carry."""
    flags, i, out = raw[3], 10, []
    if flags & 4:
        i += 2 + raw[i] + 256 * raw[i + 1]
    for bit in (8, 16):
        if flags & bit:
            j = raw.index(0, i)
            out.append(raw[i:j])
            i = j + 1
    return out


def tags(ext: str, raw: bytes) -> list:
    """What a PNG or an Ogg carries beside its pixels and sound, unpacked. Chance letters do not reach this list."""
    out = []
    if ext == ".png":
        i = 8
        while i + 8 <= len(raw):
            n = struct.unpack(">I", raw[i:i + 4])[0]
            kind, d = raw[i + 4:i + 8], raw[i + 8:i + 8 + n]
            i += 12 + n
            if kind == b"tEXt":
                out += d.split(b"\0")
            elif kind == b"zTXt":
                key, _, rest = d.partition(b"\0")
                out += [key, zlib.decompress(rest[1:])]
            elif kind == b"iTXt":
                key, _, rest = d.partition(b"\0")
                _, _, tail = rest[2:].partition(b"\0")
                _, _, text = tail.partition(b"\0")
                out += [key, zlib.decompress(text) if rest[0] else text]
            elif kind == b"eXIf":
                out += TEXT.findall(d)
    elif ext == ".ogg":
        i = raw.find(b"\x03vorbis")
        if i >= 0:
            j = i + 7
            n = struct.unpack("<I", raw[j:j + 4])[0]
            out.append(raw[j + 4:j + 4 + n])
            j += 4 + n
            count = struct.unpack("<I", raw[j:j + 4])[0]
            j += 4
            for _ in range(min(count, 256)):
                n = struct.unpack("<I", raw[j:j + 4])[0]
                out.append(raw[j + 4:j + 4 + n])
                j += 4 + n
    return out


def load_accepted(path: Path) -> dict:
    """{file: {term: 0}} from the leak_accepted list. ValueError on anything but a complete, dated entry."""
    try:
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise ValueError(f"cannot read {path}: {e}")
    items = cfg.get("leak_accepted", []) if isinstance(cfg, dict) else None
    if not isinstance(items, list):
        raise ValueError("leak_accepted must be a list")
    out = {}
    for e in items:
        if not isinstance(e, dict) or set(e) != {"term", "files", "quote"}:
            raise ValueError("every leak_accepted entry is {term, files, quote}")
        if not isinstance(e["term"], str) or not re.fullmatch(r"[A-Za-z0-9_]{4,}", e["term"]):
            raise ValueError(f"leak_accepted term {e['term']!r} must be one word of 4+ letters or digits")
        if not isinstance(e["files"], list) or not e["files"] or not all(isinstance(f, str) and f and "*" not in f for f in e["files"]):
            raise ValueError("leak_accepted files must be a non-empty list of exact paths in the zip")
        if not isinstance(e["quote"], str) or not pack_inventory.QUOTE.search(e["quote"]):
            raise ValueError("leak_accepted quote must be dated words: <name>, YYYY-MM-DD: ...")
        for f in e["files"]:
            out.setdefault(f, {})[e["term"]] = 0
    return out


class Scan:
    def __init__(self, accepted: dict | None = None):
        self.found, self.unread, self.entries, self.nbt = [], [], 0, 0
        self.accepted, self.seen = accepted or {}, set()
        self.person = person_pattern()
        self.patterns = {**PATTERNS, **({"person": self.person} if self.person else {})}

    def run(self, name: str, run: bytes, markers: bool = True) -> bool:
        """Test one readable run; say whether anything matched."""
        before = len(self.found)
        person = run
        for term in self.accepted.get(name, {}):
            # blanked, not filtered from the output: only the first match is reported, and a second name could hide behind it
            person, n = re.subn(rb"\b" + term.encode() + rb"\b", b" " * len(term), person)
            self.accepted[name][term] += n
        for kind, p in self.patterns.items():
            m = p.search(person if kind == "person" else run)
            if m:
                self.found.append((kind, name, run[max(0, m.start() - 24):m.end() + 24].decode("latin1")))
        m = markers and MARKER.search(run)
        if m:
            self.found.append(("TC reference", name, run[max(0, m.start() - 24):m.end() + 24].decode("latin1")))
        return len(self.found) > before

    def text(self, name: str, body: bytes) -> None:
        for run in TEXT.findall(body):
            self.run(name, run)

    def entry(self, name: str, raw: bytes) -> None:
        ext = Path(name).suffix.lower()
        body, packed = raw, raw[:2] == b"\x1f\x8b"
        if packed:
            for field in gz_fields(raw):
                self.run(name, field)
            body = gzip.decompress(raw)
        if ext == ".nbt" and packed:
            self.nbt += 1
            for run in TEXT.findall(body):
                self.run(name, run, False) or self.run(name, run[1:], False)   # the low byte of a length can print, and glue to the string's first word
            return
        text = text_of(body)
        if text is not None:
            self.text(name, text)
        elif ext in UNPACKED:
            for run in tags(ext, body):
                self.text(name, run)
            for run in LONG.findall(body):
                self.run(name, run, False)
        else:
            self.unread.append(name)

    def archive(self, path: Path) -> None:
        with zipfile.ZipFile(path) as z:
            self.text("(zip comment)", z.comment)
            for info in z.infolist():                  # by info, not by name: a second entry of one name would hide the first
                n = info.filename
                self.seen.add(n)
                self.run(n, n.encode())
                if not (n.startswith(PACK_ROOTS) or n in ROOT_FILES) or DEV_FILE.search(n):
                    self.found.append(("not pack content", n, n))
                self.text(n, info.comment)
                raw = z.read(info)
                self.entries += not info.is_dir()
                if raw:
                    self.entry(n, raw)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    accepted = {}
    if len(argv) == 3 and argv[1] == "--accepted":
        try:
            accepted = load_accepted(Path(argv[2]))
        except ValueError as e:
            print(f"{TAG} ERROR: {e}")
            return 2
    elif len(argv) != 1:
        print("usage: leak_check.py FILE [--accepted PACK/tests/dp_test.json]")
        return 2
    path, s = Path(argv[0]), Scan(accepted)
    try:
        if path.suffix.lower() in TEXT_FILES:
            s.entries = 1
            s.entry(path.name, path.read_bytes())
        else:
            s.archive(path)
    except (OSError, zipfile.BadZipFile, EOFError, zlib.error, RuntimeError, NotImplementedError, ValueError, IndexError, struct.error) as e:
        print(f"{TAG} ERROR: cannot read {path}: {e}")
        return 2
    if not s.entries:
        print(f"{TAG} ERROR: {path} has no entries, so nothing was checked")
        return 2
    print(f"{TAG} {s.entries} entries read, {s.nbt} .nbt unpacked, {len(s.found)} found, {len(s.unread)} unreadable")
    if not s.person:
        print(f"  SKIP: no names configured, so none were looked for; {_config.how('leak_names')}")
    for kind, n, text in s.found:
        print(f"  {kind}: {n}: {text}")
    for n in s.unread:
        print(f"  UNREAD: {n}: nothing here can see inside it, so it is not cleared")
    stale = False
    for n, terms in accepted.items():
        for term, count in terms.items():
            gone = n in s.seen and not count
            stale |= gone
            print(f"  {'STALE' if gone else 'accepted'}: {n}: {term}: "
                  + (f"{count} time(s), on your word" if count else "not in the file; take the entry out" if gone else "file not in this zip"))
    return 2 if s.unread or stale else 1 if s.found else 0


if __name__ == "__main__":
    sys.exit(main())
