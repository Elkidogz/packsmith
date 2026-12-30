"""dp_new: start a new datapack folder in one run.

    python -I -X utf8 dp_new.py <pack> [--root DIR] [--ns NS] [--title T] [--zipname Z] [--world W]
                                       [--build-types castle,dungeon] [--summary S] [--mc 26.4] [--no-git]

Every file it writes comes from templates/new_pack/ ({{KEY}} placeholders; a `.tmpl` suffix is dropped and a `dot_`
prefix becomes `.`). To change what every new pack gets, change the template, not this script.

The pack goes in --root, or in the packs_root setting (_config.py). It refuses a bad name or an existing folder before
anything is written, renders into a temp folder beside the target, runs `git init` and a first commit there (--no-git
skips that), then moves the folder into place. It makes no remote and sends nothing anywhere.
Exit 0 done, 1 a step failed (nothing is kept), 2 refused (nothing was written).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _config  # noqa: E402
import _versions  # noqa: E402

TEMPLATES = HERE.parent / "templates" / "new_pack"
PH = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{1,63}")
NSRE = re.compile(r"[a-z0-9_-]([a-z0-9_.-]{0,62}[a-z0-9_-])?")      # never '.', '..' or a trailing dot
ZIPRE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_]{2,63}")                # 3+: 'A_*.zip' would match other packs' zips
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class Refused(Exception):
    """A refusal before anything is written (exit 2)."""


def bad_chars(s: str) -> bool:
    """Control, format and line separators: a newline in a title would become a command line in load.mcfunction."""
    return any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in s)


def render(text: str, values: dict, json_mode: bool, where: str) -> str:
    def sub(m):
        k = m.group(1)
        if k not in values:
            raise RuntimeError(f"template {where} uses {{{{{k}}}}}, which dp_new does not fill")
        v = values[k]
        if k.endswith("_JSON"):
            return v
        return json.dumps(v, ensure_ascii=False)[1:-1] if json_mode else v
    return PH.sub(sub, text)


def out_name(rel: Path, values: dict) -> Path:
    parts = []
    for p in rel.parts:
        p = render(p, values, False, str(rel)).removesuffix(".tmpl")
        parts.append("." + p[4:] if p.startswith("dot_") else p)
    return Path(*parts)


def git(cwd: Path, *args) -> str:
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise RuntimeError("git is not installed; install it or pass --no-git")
    if r.returncode:
        raise RuntimeError(f"git {args[0]} failed (exit {r.returncode}): {(r.stdout + r.stderr).strip()[-600:]}")
    return r.stdout.strip()


def build_types() -> set:
    """dp_test's BUILD_TYPES, read from its source text so that this script never imports that big module."""
    m = re.search(r"^BUILD_TYPES\s*=\s*\{([^}]*)\}", (HERE / "dp_test.py").read_text(encoding="utf-8"), re.M)
    return set(re.findall(r"\"([a-z_]+)\"", m.group(1))) if m else set()


def values_for(a) -> dict:
    t = _versions.target(a.mc)
    title = a.title or " ".join(w.capitalize() for w in re.split(r"[_-]+", a.pack))
    folded = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()       # an accent is folded, not lost
    words = [w for w in (re.sub(r"[^A-Za-z0-9]", "", w) for w in folded.split()) if w]
    return {
        "PACK": a.pack, "NS": a.ns or a.pack.replace("-", "_"), "TITLE": title, "ZIPNAME": a.zipname or "_".join(words),
        "WORLD": a.world or " ".join(re.sub(r'[\\/:*?"<>|]', " ", f"{title} Preview").split()),
        "SUMMARY": a.summary or "Say here in two or three sentences what the pack is.",
        "MC": t.id, "PACK_FORMAT_JSON": json.dumps(t.pack_format),
        "BUILD_TYPES_JSON": json.dumps([b.strip() for b in a.build_types.split(",") if b.strip()]),
    }


def check_args(a, v: dict) -> Path:
    if not NAME.fullmatch(a.pack) or a.pack in RESERVED:
        raise Refused(f"pack name {a.pack!r}: lower case letters, digits, _ and -, 2-64 characters")
    if not NSRE.fullmatch(v["NS"]) or v["NS"] in ("minecraft", "realms") or v["NS"].split(".")[0] in RESERVED:
        raise Refused(f"namespace {v['NS']!r}: lower case letters, digits, _ . - (no '.' at either end), not minecraft")
    if not ZIPRE.fullmatch(v["ZIPNAME"]):
        raise Refused(f"zip name {v['ZIPNAME']!r}: 3+ letters, digits and _ (give --zipname, or a title with letters)")
    for k in ("TITLE", "WORLD", "SUMMARY"):
        if bad_chars(v[k]) or "{{" in v[k] or "}}" in v[k]:
            raise Refused(f"{k.lower()} holds a control character, a line break or a {{{{ }}}} pair")
    w = v["WORLD"]
    if not w or re.search(r'[\\/:*?"<>|]', w) or w.strip(". ") != w or w.split(".")[0].lower() in RESERVED:
        raise Refused(f"world name {w!r} is not a folder name")
    bt, known = json.loads(v["BUILD_TYPES_JSON"]), build_types()
    if not bt or set(bt) - known:
        raise Refused(f"build types {bt}: choose from {sorted(known)}")
    root = Path(a.root).expanduser() if a.root else _config.require("packs_root")
    if not root.is_dir():
        raise Refused(f"the packs folder {root} does not exist")
    dest = root.resolve() / a.pack
    if dest.exists():
        raise Refused(f"{dest} already exists")
    return dest


def write_files(tmp: Path, v: dict) -> int:
    n = 0
    for src in sorted(p for p in TEMPLATES.rglob("*") if p.is_file()):
        rel = src.relative_to(TEMPLATES)
        dst = tmp / out_name(rel, v)
        is_json = dst.suffix in (".json", ".mcmeta")
        text = render(src.read_text(encoding="utf-8"), v, is_json, str(rel))
        if is_json:
            json.loads(text)                                          # a template that renders to bad JSON stops here
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8", newline="\n")
        n += 1
    return n


def remove_tree(p: Path) -> None:
    """rmtree that also removes git's read-only object files on Windows."""
    def again(func, path, _exc):
        os.chmod(path, stat.S_IWRITE)
        func(path)
    if p.exists():
        try:
            shutil.rmtree(p, **({"onexc": again} if sys.version_info >= (3, 12) else {"onerror": again}))
        except OSError:
            pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pack", help="folder and pack id, e.g. frost_keep")
    ap.add_argument("--root", help="the folder to make it in (default: the packs_root setting)")
    ap.add_argument("--ns", help="datapack namespace (default: the pack name, - as _)")
    ap.add_argument("--title", help="working title (default: from the pack name)")
    ap.add_argument("--zipname", help="zip name stem (default: the title, words joined by _)")
    ap.add_argument("--world", help="the pack's ONE test world (default: '<title> Preview')")
    ap.add_argument("--build-types", default="dungeon", help="comma list for dp_test (default dungeon)")
    ap.add_argument("--summary", help="one or two sentences: what the pack is")
    ap.add_argument("--mc", default=_versions.DEFAULT)
    ap.add_argument("--no-git", action="store_true", help="no git repository")
    a = ap.parse_args(argv)
    try:
        v = values_for(a)
        dest = check_args(a, v)
    except (Refused, SystemExit) as e:
        print(f"dp_new: refused: {e}")
        return 2
    tmp = dest.parent / f".{a.pack}.dp_new_tmp"
    try:
        tmp.mkdir()                     # outside the cleanup: a second run must never delete the first run's tree
    except OSError as e:
        print(f"dp_new: refused: cannot make {tmp} ({e}); another dp_new run for this name?")
        return 2
    try:
        n = write_files(tmp, v)
        if not a.no_git:
            git(tmp, "init", "-q", "-b", "main")
            git(tmp, "add", "-A")
            git(tmp, "commit", "-q", "-m", f"{v['TITLE']}: new datapack")
        tmp.rename(dest)
    except (RuntimeError, OSError, ValueError) as e:
        remove_tree(tmp)
        print(f"dp_new: FAILED, nothing kept: {e}" if not tmp.exists() else
              f"dp_new: FAILED: {e}\ndp_new: could not remove {tmp}; remove it by hand before the next run")
        return 1
    print(f"dp_new: {dest} ({n} files{'' if a.no_git else ', first commit made'})")
    print(f"next: the dp-design skill (research/, design/), then scripts/build.py 0.1.0 and dp_test --level full. "
          f"The pack's one test world is '{v['WORLD']}': make it once, in the game")
    return 0


if __name__ == "__main__":
    sys.exit(main())
