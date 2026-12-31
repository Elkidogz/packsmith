"""dp_test: test a datapack build the way references/test_rulebook.md says, with the scenarios of
references/build_scenarios.md.

    python -I -X utf8 dp_test.py init PACK_DIR [--zip ZIP] [--out FILE]
    python -I -X utf8 dp_test.py run  TEST_JSON [--level round|full|release] [--base ZIP] [--pack-dir DIR]
                                                [--scratch DIR] [--install] [--evidence DIR] [--keep-world DIR]

--keep-world DIR copies the throwaway server's world (region, dimensions, structure data) into a new
DIR/dp_test_<pack>_<time> after the server stops, so a FAIL row's position can be read back. DIR
must be outside any git tree (exit 2 otherwise). The world is the state after the self-test removed its planted cells.

Levels (rulebook ):
  round   (default) - the static check, then only what the change touches. The change is read by CATEGORY against the base
          (--base, else the last zip whose round passed everything in scope, else previous_zip):
            worldgen / templates / pools / processors / tags / loot / trial configs -> every structure of the pack
            functions / function tags                                              -> every probe
            assets, docs, pack.mcmeta only                                         -> static check and load
            anything this map does not know (dimension, noise, features, advancements, ...) -> a full run
          A dependency zip (extra_zips) that changed since the base also forces a full run.
  full    - the static check plus every scenario on everything (a full build).
  release - full plus zip, leak, design and jigsaw.

Order: the static check (MCDDD; get_tools.py gets it) first; errors stop the round and no server boots. Then ONE throwaway server (dependency packs
enabled at world creation) reads NATURAL copies of the structures in their own dimension and judges the build:
  natural  copies found (locate from several origins until each changed template is in a copy; else NOTRUN)
  fluid    water or lava the game left where the piece's template holds a non-fluid block (or explicit air)
  lids     chests under a full block, which cannot open
  markers  jigsaw, structure, structure_void or command blocks left in the build
  census   what a copy holds (INFO; a regression only against a reviewed `expect`)
  features the blocks each worldgen feature placed around its feature_pool_element pieces (hay, crops, a decor
           tree's logs, geode blocks, rocks; template-held, terrain, natural and shared blocks not counted); FAIL
           when a chosen feature placed nothing with 3+ expected placements, or a feature pool's jigsaws never
           joined
  biomes   every pack biome located in a dimension the server loads and read back from the saved chunk, with its own
           features counted in the 3x3 chunks around it; FAIL when not found or the read-back differs
  probes   declared command checks (bosses and the like)
Each judged scenario plants its own defect in the copy (water in an air cell, stone over a chest, a jigsaw block,
one of a feature's blocks; a wrong structure or biome id)
and must see it. Scenarios the catalogue lists for the pack's build types that are not built yet print one
MANUAL row naming them, with the /tp spots to look at.

Output: at most 40 lines, one row per scenario: PASS FAIL WARN INFO SKIP NOTRUN MANUAL ERROR. Exit 0 = no FAIL,
NOTRUN or ERROR; 1 = FAIL or NOTRUN, or a release whose static check did not run; 2 = bad, missing or draft test file (or a
--keep-world DIR that is a file or inside a git tree); 3 = a scenario crashed.
"""
from __future__ import annotations

import argparse
import contextlib
import glob
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "vendor"))
sys.path.insert(0, str(HERE))
import pack_inventory  # noqa: E402
from _versions import DEFAULT as DEFAULT_MC  # noqa: E402

import _config  # noqa: E402


def last_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "packsmith_dp_test" / "last"


LEVELS = {
    "round": ["static", "presets", "diff", "load", "natural", "fluid", "lids", "markers", "census", "features", "biomes", "probes",
              "notbuilt", "manual"],
    "full": ["static", "presets", "diff", "load", "natural", "fluid", "lids", "markers", "census", "features", "biomes", "probes",
             "notbuilt", "manual"],
    "release": ["static", "presets", "zip", "leak", "design", "jigsaw", "diff", "load", "natural", "fluid", "lids", "markers",
                "census", "features", "biomes", "probes", "notbuilt", "manual"],
}
ORDER = LEVELS["release"] + ["install"]
WORLD = {"natural", "fluid", "lids", "markers", "census", "features"}   # features
KEYS = {"_doc", "_draft", "pack", "zip", "previous_zip", "mc", "extra_zips", "build_types", "structures", "probes",
        "manual", "install", "skip", "copies", "extra", "removals_approved", "first_release", "previous_zip_sha1",
        "editions", "design_legacy", "leak_accepted"}   # leak_accepted: read and checked by leak_check
BUILD_TYPES = {"castle", "dungeon", "village", "house", "ship", "station", "tower", "underground", "nether", "end",
               "fort", "temple", "biome", "dimension"}   # biome and dimension packs
# the catalogue (build_scenarios.md) per build type; the runner builds fluid, lids, markers, census, probes today
CATALOGUE = {
    "castle": ["reach", "stairs", "entryways", "sealed", "standing", "terrain", "dark", "spawners", "containment",
               "siting"],
    "dungeon": ["reach", "encase", "sealed", "standing", "dark", "spawners", "vaults", "containment", "puzzle",
                "persist", "siting"],
    "village": ["reach", "entryways", "standing", "terrain", "dark", "residents", "composition", "siting", "eaves"],
    "house": ["entryways", "standing", "terrain", "eaves"],
    "ship": ["reach", "sealed", "standing", "spawners", "spacing", "dimension"],
    "station": ["reach", "sealed", "standing", "spawners", "spacing", "dimension"],
    "tower": ["reach", "stairs", "standing"],
    "underground": ["encase", "reach", "dark", "standing"],
    "nether": ["dimension"], "end": ["dimension"], "fort": ["reach", "standing", "spawners", "vaults", "siting"],
    "temple": ["reach", "standing", "spawners", "vaults", "puzzle", "siting"],
    "biome": [], "dimension": [],                  # the biomes scenario is built
}
MAX_LINES = 40
BAD_ROOTS = ("__MACOSX/", ".git/", ".idea/", ".vscode/", "research/", "design/")   # design records never ship
BAD_NAMES = ("Thumbs.db", ".DS_Store", "desktop.ini")
NETHER = {"nether_wastes", "basalt_deltas", "crimson_forest", "warped_forest", "soul_sand_valley", "is_nether"}
THE_END = {"the_end", "end_highlands", "end_midlands", "small_end_islands", "end_barrens", "is_end"}


class BadFile(Exception):
    """The test file is missing, invalid or a draft (exit 2)."""


# ---------------------------------------------------------------------------------------------------------- config
def load_test(path: Path) -> dict:
    if not path.is_file():
        raise BadFile(f"no test file at {path}")
    try:
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise BadFile(f"{path} is not valid JSON: {e}")
    if not isinstance(cfg, dict):
        raise BadFile(f"{path} must hold one JSON object")
    unknown = sorted(set(cfg) - KEYS)
    if unknown:
        raise BadFile(f"unknown key(s) {unknown}; allowed: {sorted(KEYS)}")
    if cfg.get("_draft"):
        raise BadFile(f"{path} is a draft (\"_draft\" is set): check every value, then delete the \"_draft\" key")
    for k in ("pack", "zip"):
        if not isinstance(cfg.get(k), str) or not cfg[k]:
            raise BadFile(f"\"{k}\" must be a non-empty string")
    bt = cfg.get("build_types") or []
    if not isinstance(bt, list) or not bt or set(bt) - BUILD_TYPES:
        raise BadFile(f"\"build_types\" must be a non-empty list from {sorted(BUILD_TYPES)}")
    for s in cfg.get("skip") or []:
        if not isinstance(s, dict) or not s.get("scenario") or not s.get("why"):
            raise BadFile("every \"skip\" entry needs {\"scenario\": ..., \"why\": ...}: a skip without a reason is "
                          "a silent hole")
        if s["scenario"] in ("static", "load"):
            raise BadFile(f"\"{s['scenario']}\" cannot be skipped: the static check and the load run every time (rulebook R1)")
        if s["scenario"] in ("diff", "presets", "design"):  # (-D33)
            raise BadFile(f"\"{s['scenario']}\" cannot be skipped: a removal is approved in removals_approved, "
                          "with a dated quote")
    if cfg.get("first_release") is not None and not isinstance(cfg["first_release"], bool):
        raise BadFile("\"first_release\" must be true or false")
    if cfg.get("previous_zip_sha1") is not None and not re.fullmatch(r"[0-9a-f]{40}", str(cfg["previous_zip_sha1"])):
        raise BadFile("\"previous_zip_sha1\" is the published file's sha1 (40 hex characters), from the platform")
    dl = cfg.get("design_legacy")
    if dl is not None and not (isinstance(dl, dict) and set(dl) == {"quote"} and pack_inventory.QUOTE.search(str(dl["quote"]))):
        raise BadFile("\"design_legacy\" is {\"quote\": \"<name>, YYYY-MM-DD: ...\"}: the user\'s word that this "
                      "older pack ships without the dp-design record")
    for e in cfg.get("editions") or []:                # one entry per other shipped zip
        if not (isinstance(e, dict) and isinstance(e.get("zip"), str) and set(e) <= {"zip", "previous_zip", "previous_zip_sha1"}):
            raise BadFile("every \"editions\" entry is {\"zip\", \"previous_zip\", \"previous_zip_sha1\"}")
    try:
        pack_inventory.approvals_list(cfg.get("removals_approved") or [])
    except ValueError as e:
        raise BadFile(f"removals_approved: {e}")
    probes = cfg.get("probes") or []
    if not isinstance(probes, list):
        raise BadFile("\"probes\" must be a list")
    for i, p in enumerate(probes):
        if not isinstance(p, dict) or not p.get("name") or not isinstance(p.get("checks"), list) or not p["checks"]:
            raise BadFile(f"probe {i} needs a \"name\" and a non-empty \"checks\" list")
        for c in p["checks"]:
            if not isinstance(c, dict) or not isinstance(c.get("cmd"), str) or not isinstance(c.get("expect"), str):
                raise BadFile(f"probe {p['name']!r}: every check needs \"cmd\" and \"expect\" (a regex)")
            try:
                re.compile(c["expect"])
            except re.error as e:
                raise BadFile(f"probe {p['name']!r}: bad regex {c['expect']!r}: {e}")
    if probes and not any(p.get("negative") for p in probes):
        raise BadFile("the probes include no negative probe (\"negative\": true, its checks must NOT match): "
                      "a check that cannot fail proves nothing")
    for s in cfg.get("structures") or []:
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or ":" not in s["id"]:
            raise BadFile(f"every structure needs an \"id\" like ns:name, got {s!r}")
        # any dimension id, a pack's own included (mypack:mire/world)
        if not DIM_ID.fullmatch(str(s.get("dimension", "minecraft:overworld"))):
            raise BadFile(f"{s['id']}: dimension must be a dimension id like minecraft:overworld or ns:path")
    return cfg


VANILLA_DIMS = ("minecraft:overworld", "minecraft:the_nether", "minecraft:the_end")


def check_dimensions(cfg: dict, zips) -> None:
    """a structure's dimension is a vanilla one or one the pack (or a dependency) defines in
    data/<ns>/dimension/<path>.json; anything else is a typo or a missing file."""
    own = [s for s in cfg.get("structures") or [] if s.get("dimension", "minecraft:overworld") not in VANILLA_DIMS]
    if not own:                          # open no zip at all when every dimension is vanilla
        return
    names = set()
    for z in zips:
        try:
            with zipfile.ZipFile(z) as zf:
                names |= set(zf.namelist())
        except (OSError, zipfile.BadZipFile) as e:
            raise BadFile(f"cannot read {Path(z).name} to check its dimensions: {e}")
    for s in own:
        dim = s["dimension"]
        ns, _, path = dim.partition(":")
        if f"data/{ns}/dimension/{path}.json" not in names:
            raise BadFile(f"{s['id']}: dimension {dim} is not vanilla and no zip defines data/{ns}/dimension/{path}.json")


def resolve_zip(base: Path, pattern: str, what="zip") -> Path:
    hits = sorted(glob.glob(pattern if Path(pattern).is_absolute() else str(base / pattern)))
    rel = pattern.replace("\\", "/")
    if not hits and not Path(pattern).is_absolute() and rel.startswith("dist/"):
        # dist/ is split into dist/<minecraft version>/ folders; a dp_test.json written
        # before that still names dist/<file> - look one level down, in the version folders
        hits = sorted(h for h in glob.glob(str(base / "dist" / "*" / rel[len("dist/"):]))
                      if re.fullmatch(r"\d+\.\d+(\.\d+)?", Path(h).parent.name))   # version folders, not prev/
    if len(hits) != 1:
        raise BadFile(f"\"{what}\" {pattern!r} must match exactly one file under {base}; it matches {len(hits)}"
                      + (": " + ", ".join(Path(h).name for h in hits[:5]) if hits else ""))
    return Path(hits[0])


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ---------------------------------------------------------------------------------------------------------- report
class Run:
    def __init__(self, scratch: Path):
        self.scratch = scratch
        self.rows: list[dict] = []
        self.logf = (scratch / "run.log").open("w", encoding="utf-8")

    def log(self, *parts):
        self.logf.write(" ".join(str(p) for p in parts) + "\n")
        self.logf.flush()

    def row(self, scenario, verdict, line, blocks_base=False, **detail):
        line = line.replace(str(Path.home()), "~")    # no home paths in committed evidence
        self.rows.append({"scenario": scenario, "verdict": verdict, "line": line, "blocks_base": blocks_base,
                          "detail": detail})
        self.log(f"== {scenario}: {verdict} - {line}")

    def close(self):
        with contextlib.suppress(Exception):
            self.logf.close()


def summary_lines(head: str, rows: list, reserve: int = 0) -> list:
    """reserve: lines the caller appends after the base line (the kept-world line)."""
    cap = MAX_LINES - reserve
    out = [head] + [f"{r['verdict']:<6} {r['scenario']:<9} {r['line']}"[:220] for r in rows]
    n = {}
    for r in rows:
        n[r["verdict"]] = n.get(r["verdict"], 0) + 1
    out.append("totals: " + ", ".join(f"{v} {c}" for v, c in n.items()))
    if len(out) > cap:
        cut = len(out) - cap + 1
        out = out[:cap - 3] + [f"... {cut} more row(s) in report.json"] + out[-1:]   # +1 base line = cap
    return out


def not_validated(rows) -> list:
    """The checks whose tool is missing or could not run them all (Run.row keeps the flag in the row's detail)."""
    return [r["scenario"] for r in rows if (r.get("detail") or {}).get("not_validated")]


def exit_code(rows, level="") -> int:
    if any(r["verdict"] == "ERROR" for r in rows):
        return 3
    if level == "release" and not_validated(rows):
        return 1                                       # a release needs every check to have run
    return 1 if any(r["verdict"] in ("FAIL", "NOTRUN") for r in rows) else 0


def verdict_line(rows, level: str) -> str:
    """The one line that says how it went: a check that did not run is always named."""
    skipped = not_validated(rows)
    code = exit_code(rows, level)
    word = {0: "PASSED", 1: "NOT PASSED", 3: "ERROR"}[code]
    return f"result: {word}" + (f"; NOT VALIDATED (tool missing or incomplete): {', '.join(skipped)}" if skipped else "")


def viewer_lines(z: Path) -> list:
    """Where to look at the build. The page is offered, never opened: that is the user's to do."""
    with zipfile.ZipFile(z) as zf:
        seen = any(re.match(r"data/[^/]+/structures?/.+\.nbt$", n) for n in zf.namelist())
    return [f"see it in 3D: open {_config.MCVIEW} and drop {z.name} on it (the pack stays on your computer)"] if seen else []


def base_may_advance(rows) -> bool:
    """The next round diffs against this zip only when everything in scope really ran and passed."""
    return exit_code(rows) == 0 and not any(r.get("blocks_base") for r in rows)


# ---------------------------------------------------------------------------------------------------------- scope
STRUCT = re.compile(r"data/[^/]+/(worldgen/(structure|structure_set|template_pool|processor_list|biome)/|structure/|"
                    r"tags/worldgen/|tags/block/|loot_table/|trial_spawner/|predicate/|item_modifier/)")
FUNCS = re.compile(r"data/[^/]+/(function/|tags/function/)")
INERT = re.compile(r"^(assets/|pack\.mcmeta$|pack\.png$|WIKI\.md$|README|LICENSE|CREDITS|[^/]+\.(md|txt)$)")


def zip_diff(old: Path, new: Path) -> dict:
    """What changed between two zips, by file."""
    with zipfile.ZipFile(old) as a, zipfile.ZipFile(new) as b:
        na, nb = set(a.namelist()), set(b.namelist())
        h = lambda z, n: hashlib.sha256(z.read(n)).hexdigest()  # noqa: E731
        changed = sorted(n for n in na & nb if h(a, n) != h(b, n))
        dropped = {}
        def values(z, names, tag):            # a broken tag is MCDDD's to report, not a crash
            try:
                return json.loads(z.read(tag)).get("values", []) if tag in names else []
            except (ValueError, AttributeError):
                return []
        for tag in ("data/minecraft/tags/function/load.json", "data/minecraft/tags/function/tick.json"):
            va, vb = values(a, na, tag), values(b, nb, tag)
            gone = [v for v in va if v not in vb]
            if gone:
                dropped[tag] = gone
    return {"changed": changed, "added": sorted(nb - na), "removed": sorted(na - nb), "dropped_tag_entries": dropped}


def change_scope(new: Path, base: Path) -> dict:
    """What a round tests, by CATEGORY of changed file (a forward-reference graph missed aliases,
    deletions and tags; categories cannot). full=True when a file nothing here maps changed."""
    d = zip_diff(base, new)
    files = sorted(set(d["changed"]) | set(d["added"]) | set(d["removed"]))
    sc = {"files": files, "structures": False, "probes": False, "full": False, "unmapped": [], "templates": set(),
          "diff": d, "biomes": any(re.match(r"data/[^/]+/(worldgen/biome|tags/worldgen/biome)/", f) for f in files)}
    for f in files:
        if f.endswith("/") or INERT.match(f):
            continue
        if STRUCT.match(f):
            sc["structures"] = True
            if (m := re.match(r"data/([^/]+)/structure/(.+)\.nbt$", f)) and f not in d["removed"]:
                sc["templates"].add(f"{m.group(1)}:{m.group(2)}")
            if re.match(r"data/[^/]+/(loot_table|trial_spawner|predicate|item_modifier|tags/block)/", f):
                sc["probes"] = True           # boss drops, keys, vault rewards and `if block #tag` tests live there
        elif FUNCS.match(f):
            sc["probes"] = True
        else:
            sc["unmapped"].append(f)
    if sc["unmapped"]:
        sc["full"] = True
    return sc


# ---------------------------------------------------------------------------------------------------------- tools
def _tool(run, cmd, cwd=None, timeout=900):
    run.log(f"$ {' '.join(map(str, cmd))}  (cwd {cwd})")
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    run.log(p.stdout[-20000:])
    if p.stderr.strip():
        run.log("[stderr]", p.stderr[-5000:])
    return p


def s_static(run: Run, ctx: dict):
    """MCDDD on the WHOLE pack, every level (never filter its errors - it reports a
    dangling reference at the unchanged file that refers to it). Errors stop the round."""
    d = _config.path("mcddd_dir")
    if d is None:                                      # a SKIP, never a PASS; the server still runs
        return run.row("static", "SKIP", f"NOT VALIDATED: MCDDD is not here; {_config.how('mcddd_dir')}", not_validated=True)
    if not d.is_dir():
        ctx["static_failed"] = True
        return run.row("static", "ERROR", f"mcddd_dir is set but is not a folder: {d}")
    p = _tool(run, [sys.executable, "-X", "utf8", "-m", "mcddd", "check", str(ctx["zip"]), "--mc", ctx["mc"],
                    "--format", "json", "--fail-on", "never"], cwd=d)
    try:
        rep = json.loads(p.stdout)
    except ValueError:
        ctx["static_failed"] = True
        return run.row("static", "ERROR", f"MCDDD printed no JSON (exit {p.returncode}); see run.log")
    finds = [f for pk in rep.get("packs", []) for f in pk.get("diagnostics", pk.get("findings", []))]
    c = {s: sum(1 for f in finds if f.get("severity") == s) for s in ("error", "warning", "info")}
    errs = [f for f in finds if f.get("severity") == "error"]
    codes = sorted({f.get("code") for f in finds if f.get("severity") in ("error", "warning")})
    line = (f"{c['error']} error(s), {c['warning']} warning(s), {c['info']} info"
            + (f" [{', '.join(codes[:6])}]" if codes else ""))
    if errs:
        ctx["static_failed"] = True
        e = errs[0]
        return run.row("static", "FAIL", line + f"; first: {e.get('code')} {e.get('path') or '<pack>'}: "
                       f"{(e.get('message') or '')[:90]}", errors=errs)
    if not rep.get("complete", False):
        return run.row("static", "WARN", f"NOT VALIDATED: MCDDD could not run every check for {ctx['mc']}; " + line, codes=codes,
                       not_validated=True)
    run.row("static", "WARN" if c["warning"] else "PASS", line, codes=codes)


def s_zip(run: Run, ctx: dict):
    z = ctx["zip"]
    with zipfile.ZipFile(z) as zf:
        bad = zf.testzip()
        names = zf.namelist()
        try:
            json.loads(zf.read("pack.mcmeta").decode("utf-8-sig"))
        except KeyError:
            return run.row("zip", "FAIL", "no pack.mcmeta at the zip root")
        except ValueError as e:
            return run.row("zip", "FAIL", f"pack.mcmeta is not valid JSON: {e}")
    junk = [n for n in names if n.startswith(BAD_ROOTS) or n.rsplit("/", 1)[-1] in BAD_NAMES]
    if bad:
        return run.row("zip", "FAIL", f"corrupt entry {bad}")
    if junk:
        return run.row("zip", "FAIL", f"{len(junk)} junk entr(ies), first {junk[0]}", junk=junk)
    run.row("zip", "PASS", f"{len(names)} entries, {z.stat().st_size} bytes")


def s_leak(run: Run, ctx: dict):
    args = [sys.executable, "-I", "-X", "utf8", str(HERE / "leak_check.py"), str(ctx["zip"])]
    if ctx["cfg"].get("leak_accepted"):                      # public names the user has said may stay
        args += ["--accepted", str(ctx["test_path"])]
    p = _tool(run, args)
    first = (p.stdout.strip().splitlines() or ["(no output)"])[0]
    found = [ln.strip() for ln in p.stdout.splitlines()[1:] if ln.strip()]
    run.row("leak", {0: "PASS", 1: "FAIL"}.get(p.returncode, "ERROR"),
            first + (f"; first: {found[0]}" if found else ""), found=found)


def s_jigsaw(run: Run, ctx: dict):
    d = _config.path("mcjig_dir")
    with zipfile.ZipFile(ctx["zip"]) as zf:
        if not any("/worldgen/template_pool/" in n for n in zf.namelist()):
            return run.row("jigsaw", "SKIP", "no template pools in the zip")
    if d is None:
        return run.row("jigsaw", "SKIP", f"NOT VALIDATED: MCJIG is not here; {_config.how('mcjig_dir')}", not_validated=True)
    if not d.is_dir():
        return run.row("jigsaw", "ERROR", f"mcjig_dir is set but is not a folder: {d}")
    p = _tool(run, [sys.executable, "-X", "utf8", "-m", "mcjig", "graph", str(ctx["zip"]), "--json"], cwd=d)
    try:
        rep = json.loads(p.stdout)
    except ValueError:
        return run.row("jigsaw", "ERROR", f"MCJIG printed no JSON (exit {p.returncode})")
    kinds: dict = {}
    for f in rep.get("faults", []):
        k = f.get("kind", "?") if isinstance(f, dict) else "?"
        kinds[k] = kinds.get(k, 0) + 1
    n = rep.get("fault_count", len(rep.get("faults", [])))
    run.row("jigsaw", "FAIL" if n else "PASS", f"{n} fault(s)" + (
        f" ({', '.join(f'{k} {c}' for k, c in sorted(kinds.items()))})" if n else ""))


def _tag_values(z: Path, tag: str) -> list:
    try:
        with zipfile.ZipFile(z) as zf:
            return [v.get("id") if isinstance(v, dict) else v for v in json.loads(zf.read(tag)).get("values", [])]
    except (KeyError, ValueError, OSError, zipfile.BadZipFile, AttributeError):
        return []


def _zip_log(z: Path) -> str:
    try:
        with zipfile.ZipFile(z) as zf:
            return zf.read("CHANGELOG.md").decode("utf-8", "replace").lower() if "CHANGELOG.md" in zf.namelist() else ""
    except (OSError, zipfile.BadZipFile):
        return ""


def _surgical(z: Path, prev: Path, appr: list, level: str, d: dict, pin=None) -> tuple:
    """One zip against its base: (verdict, line, log). Shared by the main zip and every edition."""
    r = pack_inventory.compare(prev, z, appr)
    shrank = pack_inventory.shrinkage(prev, z)
    log = ("pack_inventory lost:\n" + "\n".join(r["lost"]) + "\napproved:\n" + "\n".join(r["approved"])
           + "\nrenamed:\n" + "\n".join(f"{a} -> {b}" for a, b in r["renamed"]) + "\nshrank:\n" + "\n".join(shrank))
    line = (f"{z.name} vs {prev.name}: {len(d['changed'])} changed, {len(d['added'])} added, {len(d['removed'])} removed "
            f"files; {r['old']} -> {r['new']} provided items")
    if r["cross_version"]:
        line += " (cross-version base)"
    approved = set(r["approved"])
    renamed = dict(r["renamed"])
    for tag, vs in d["dropped_tag_entries"].items():   # a lost load/tick hook FAILs at every level
        for v in vs:
            if v in renamed and renamed[v] in _tag_values(z, tag):
                continue
            if f"tag-entry tags/function {tag.split('/')[1]}:{tag.rsplit('/', 1)[-1][:-5]} -> {v}" not in approved:
                return "FAIL", line + f"; {tag.rsplit('/', 1)[-1]} lost {v}", log
    if r["lost"]:
        return ("FAIL" if level == "release" else "WARN",
                line + f"; {len(r['lost'])} LOST, first: {r['lost'][0]} (put it back, or on the user's word add it to "
                "removals_approved exactly as printed)", log)
    if level == "release":
        used = [a for a in appr if a["item"] in approved]
        told = _zip_log(z)
        lines_ = {ln.strip().lstrip("-*#+ ").strip() for ln in told.splitlines()}
        untold = [a["item"] for a in used if len((a.get("changelog") or "").strip()) < 12
                  or a["changelog"].strip().lower() not in lines_]
        if untold:                                      # players are told in the changelog
            return "FAIL", line + f"; approved removal not in the zip's CHANGELOG.md: {untold[0]}", log
    if r["approved"]:
        line += f"; approved removal(s): {', '.join(r['approved'])}"
    if r["renamed"]:                                    # a rename is shown, and WARNs where players
        line += f"; {len(r['renamed'])} renamed (same bytes), first: {r['renamed'][0][0]} -> {r['renamed'][0][1]}"
        if r.get("renamed_keyed"):                      # or other packs hold the old id (progress, calls, worlds)
            return "WARN", line + f"; renamed ids others hold: {', '.join(r['renamed_keyed'][:3])}", log
    if shrank:
        return "WARN", line + f"; {len(shrank)} shrink(s) inside kept files, first: {shrank[0]} (read the log)", log
    return "PASS", line, log


def s_diff(run: Run, ctx: dict):
    """an update is surgical. Compares what each zip PROVIDES (pack_inventory) with its base,
    Minecraft's own renames folded away. At release the base is previous_zip, the last PUBLISHED zip, proven by its
    sha1 (previous_zip_sha1, copied from the platform); anything lost FAILs unless removals_approved names it exactly,
    pinned to that zip, with a dated quote and the CHANGELOG.md line; every edition in "editions" is compared the same
    way. In a round or full run a loss is a WARN (work in progress may move things), except a lost load/tick hook,
    which FAILs everywhere. Shrinks inside kept files are WARNs to read."""
    cfg, level = ctx["cfg"], ctx["level"]
    appr = pack_inventory.approvals_list(cfg.get("removals_approved") or [])
    if level != "release":
        prev, sc = ctx.get("base"), ctx.get("scope")
        if not prev:
            return run.row("diff", "SKIP", "no base zip (full run without previous_zip)")
        try:
            d = sc["diff"] if sc else zip_diff(prev, ctx["zip"])
            verdict, line, log = _surgical(ctx["zip"], prev, appr, level, d)
        except (pack_inventory.Unreadable, zipfile.BadZipFile, OSError, KeyError) as e:
            return run.row("diff", "WARN", f"base {prev.name} unreadable ({type(e).__name__}): surgical compare "
                                           "skipped; a full run re-baselines")
        run.log(json.dumps(d, indent=1) + "\n" + log)
        return run.row("diff", verdict, line)
    targets = [(ctx["zip"], ctx.get("published"), cfg.get("previous_zip_sha1"))]
    for e in cfg.get("editions") or []:               # every shipped edition, not only the first zip
        targets.append((resolve_zip(ctx["pack_dir"], e["zip"]),
                        resolve_zip(ctx["pack_dir"], e["previous_zip"], "previous_zip") if e.get("previous_zip") else None,
                        e.get("previous_zip_sha1")))
    worst, lines, used = "PASS", [], set()
    rank = {"PASS": 0, "WARN": 1, "FAIL": 2}
    for z, prev, pin in targets:
        if not prev:
            if cfg.get("first_release") is True:
                verdict, line = "PASS", f"{z.name}: first release (first_release: true), nothing published to compare"
            else:
                verdict, line = "FAIL", (f"{z.name}: a release compares with the last PUBLISHED zip: set previous_zip "
                                         "(and previous_zip_sha1), or first_release: true for a pack never published")
        else:
            h1 = hashlib.sha1(prev.read_bytes()).hexdigest()
            if sha(prev) == sha(z):
                verdict, line = "FAIL", f"{z.name}: previous_zip is the zip under test; it must be the last published one"
            elif pin != h1:
                verdict, line = "FAIL", (f"{z.name}: previous_zip {prev.name} (sha1 {h1[:12]}) is not pinned as the "
                                         f"published file (previous_zip_sha1 {str(pin)[:12]}); copy the sha1 the platform "
                                         "lists for the live file")
            else:
                d = zip_diff(prev, z)
                mine = [a for a in appr if a.get("previous_zip_sha1") == pin]   # per edition
                verdict, line, log = _surgical(z, prev, mine, level, d, pin)
                used |= {(a["item"], pin) for a in mine if a["item"] in pack_inventory.compare(prev, z, mine)["approved"]}
                run.log(json.dumps(d, indent=1) + "\n" + log)
                line += f"; published sha1 {h1[:12]}"
        lines.append(line)
        worst = max(worst, verdict, key=rank.get)
    unused = [a["item"] for a in appr if (a["item"], a.get("previous_zip_sha1")) not in used]
    if unused:                                          # an approval matching nothing, in any zip, FAILs
        worst = "FAIL"
        lines.append(f"approval for nothing lost in its pinned zip: {unused[0]} (remove it, or pin it to the published "
                     "zip it removes from)")
    run.row("diff", worst, " | ".join(lines))


def s_design(run: Run, ctx: dict):
    """rules 15 (features in and around every structure) and 16 (the dp-design record) at release. A pack's first release
    FAILs on them; an update of a pack older than the design record can carry design_legacy, and then WARNs."""
    import design_check as fc
    decl, fj = {}, Path(ctx["pack_dir"]) / "design_rules.json"
    if fj.is_file():                                    # its kind and exemptions apply here too
        decl = fc.validate_decl(json.loads(fj.read_text(encoding="utf-8-sig")))
    z, rep = fc.Zip(str(ctx["zip"])), fc.Report(decl)
    if any(str((s or {}).get("type", "")).endswith("jigsaw") for s in z.reg("worldgen/structure").values()):
        fc.run_check(fc.features, rep, z)
    if decl.get("kind") != "mechanic":
        fc.run_check(fc.design, rep, str(ctx["pack_dir"]))
    rep.finish()
    bad = [r for r in rep.rows if r["verdict"] in ("FAIL", "ERROR")]
    if not bad:
        return run.row("design", "PASS", f"rules 15 and 16: {sum(r['verdict'] == 'PASS' for r in rep.rows)} rows pass")
    legacy = (ctx["cfg"].get("design_legacy") or {}).get("quote", "")    # FAIL unless the user said
    verdict = "WARN" if pack_inventory.QUOTE.search(legacy) and not any(r["verdict"] == "ERROR" for r in bad) else "FAIL"
    run.row("design", verdict, f"{len(bad)} of rules 15/16 not met, first: {bad[0]['id']} {bad[0]['detail']}"
            + (f" (WARN on the legacy quote: {legacy[:60]})" if verdict == "WARN" else
               " (an older pack can carry design_legacy {quote: a dated quote})"))


def s_presets(run: Run, ctx: dict):
    """a world preset carries every biome of the pack's own dimension of the same id (one
    released pack's world type had 5 of 35)."""
    bad, unpaired = [], []
    zips, missing = [ctx["zip"]], []
    for e in (ctx.get("cfg") or {}).get("editions") or []:
        try:
            zips.append(resolve_zip(ctx["pack_dir"], e["zip"]))
        except BadFile:                                 # not built yet
            if ctx.get("level") == "release":
                raise
            missing.append(e["zip"])
    for z in zips:                                      # every shipped edition
        b, u = pack_inventory.presets_report(z)
        bad += b
        unpaired += u
    if missing and not bad:
        return run.row("presets", "WARN", f"edition(s) not built, not checked: {', '.join(missing)}")
    if not bad:
        return run.row("presets", "PASS" if not unpaired else "WARN",
                       "every world preset carries its dimension's biomes" if not unpaired else
                       f"{len(unpaired)} world preset entry(ies) with no pack dimension to compare with, first: "
                       f"{unpaired[0]['preset']} {unpaired[0]['dimension']} (check its biome list by hand)")
    x = bad[0]
    run.row("presets", "FAIL", f"{len(bad)} world preset(s) short; {x['preset']} {x['dimension']} has "
                                f"{x['preset_count']} biomes, its dimension {x['dimension_count']}; missing "
                                + ", ".join(x["missing"][:4]))


# ---------------------------------------------------------------------------------------------------------- world
FOUND = re.compile(r"is at \[(-?\d+), (~|-?\d+), (-?\d+)\]")
CMD_ERROR = re.compile(r"Unknown|Incorrect argument|Invalid|<--\[HERE\]|Could not|not found|No entity was found|"
                       r"There is no [\w ]+ with (type|id|name)|"   # an unknown id; not lore text
                       r"An unexpected error|found no elements|Can't find", re.I)
# locate's definite "nothing here" answers are a valid read for a negative probe, not a
# failed one. The 26.3 lang keys (en_us.json): commands.locate.biome.not_found and commands.locate.poi.not_found end
# "within a reasonable distance"; commands.locate.structure.not_found ends "nearby". An unknown id ("There is no
# structure with type ...") is still an error.
ABSENCE_ANSWER = re.compile(r'Could not find a (biome|structure|point of interest) of type ".+" '
                            r"(within a reasonable distance|nearby)", re.I)


def read_failed(rep: str, check: dict) -> bool:
    """Did this check's command fail to read at all? locate's not-found answers are answers (no
    per-check switch - one that turned off error detection let a typo'd negative pass)."""
    if ABSENCE_ANSWER.search(rep):
        return False
    return bool(CMD_ERROR.search(rep))
FLUID_NAMES = {"water", "lava", "bubble_column", "seagrass", "tall_seagrass", "kelp", "kelp_plant"}
# never right in a generated build. light and barrier blocks are left out: packs place them on purpose (a temple lights
# its halls with 6288 light blocks - the first pilot run flagged them all)
MARKER_NAMES = {"jigsaw", "structure_block", "structure_void", "command_block", "chain_command_block",
                "repeating_command_block"}
OPEN_ABOVE = re.compile(r"(^air$|cave_air|void_air|_slab$|stairs|glass|pane|fence|_wall$|leaves|carpet|torch|lantern|"
                        r"chain|bars|door|button|lever|sign|banner|rail|flower|sapling|short_grass|tall_grass|^grass$|fern|vine|ladder|candle|"
                        r"skull|head|pot|cake|bed$|chest|snow$|water|lava|fire|cobweb|scaffolding|rod|bell|plate|"
                        r"campfire|chain|amethyst_cluster|bud|sea_pickle|coral(?!_block)|mushroom$|moss_carpet|"
                        r"pressure|tripwire|string|redstone_wire|repeater|comparator|hopper|anvil|enchanting|"
                        r"brewing|cauldron|lectern|grindstone|stonecutter|composter|beacon|conduit)")
# A chest is blocked only by a redstone conductor above it (26.3 ChestBlock.isChestBlockedAt; the default conductor
# test is a full collision cube). These ids are 26.3 blocks with noCollision that OPEN_ABOVE's names miss (61, read
# from Blocks.<clinit> by javap), plus three with isRedstoneConductor(never): bamboo, pointed_dripstone, sulfur_spike.
# Exact ids, not substrings: bamboo_planks, dried_kelp_block, moss_block, sculk, resin_block, mangrove_roots are full.
OPEN_IDS = frozenset("""
allium attached_melon_stem attached_pumpkin_stem azure_bluet beetroots big_dripleaf_stem blue_orchid bubble_column bush
carrots closed_eyeblossom crimson_fungus crimson_roots dandelion dead_bush end_gateway end_portal frogspawn glow_lichen
golden_dandelion hanging_roots kelp kelp_plant leaf_litter lilac lily_of_the_valley mangrove_propagule melon_stem
nether_portal nether_sprouts nether_wart open_eyeblossom orange_tulip oxeye_daisy pale_hanging_moss peony pink_petals
pink_tulip pitcher_crop pitcher_plant poppy pumpkin_stem red_shrub red_tulip resin_clump rose_bush sculk_vein seagrass
short_dry_grass small_dripleaf spore_blossom structure_void sugar_cane sweet_berry_bush tall_dry_grass tall_seagrass
warped_fungus warped_roots wheat white_tulip wither_rose
bamboo pointed_dripstone sulfur_spike
""".split())
ROTS = ("NONE", "CLOCKWISE_90", "CLOCKWISE_180", "COUNTERCLOCKWISE_90")


def base_name(state: str) -> str:
    return state.split("[", 1)[0].split(":")[-1]


def is_fluid(state: str) -> bool:
    return base_name(state) in FLUID_NAMES or "waterlogged=true" in state


def above_is_full(state: str) -> bool:
    """Would this block over a chest keep its lid shut? Vanilla: a chest is blocked by a full, solid block above.
    A heuristic over names (the plugin has no collision table): everything not known to be open counts as full; a
    double slab is full."""
    b = base_name(state)
    if b in OPEN_IDS:                       # no collision / never a conductor, by exact id
        return False
    if b.endswith("_slab"):
        return "type=double" in state
    return not OPEN_ABOVE.search(b)


def to_local(c, x, y, z):
    """World cell -> the piece's template cell. Ported from packsmith_blackstone docs/TC/evidence//d12/hits.py."""
    dx, dy, dz = x - c["PosX"], y - c["PosY"], z - c["PosZ"]
    rot = c.get("rotation", "NONE")
    if rot == "CLOCKWISE_90":
        return dz, dy, -dx
    if rot == "COUNTERCLOCKWISE_90":
        return -dz, dy, dx
    if rot == "CLOCKWISE_180":
        return -dx, dy, -dz
    return dx, dy, dz


def to_world(c, lx, ly, lz):
    rot = c.get("rotation", "NONE")
    if rot == "CLOCKWISE_90":
        dx, dz = -lz, lx
    elif rot == "COUNTERCLOCKWISE_90":
        dx, dz = lz, -lx
    elif rot == "CLOCKWISE_180":
        dx, dz = -lx, -lz
    else:
        dx, dz = lx, lz
    return c["PosX"] + dx, c["PosY"] + ly, c["PosZ"] + dz


class Templates:
    """The pack's (and dependencies') structure templates, by id: {local (x,y,z): block state name}. Cells absent
    from the map are structure_void (don't-care)."""

    def __init__(self, zips):
        self.zips = [zipfile.ZipFile(z) for z in zips]
        self.cache: dict = {}

    def get(self, tid):
        if tid in self.cache:
            return self.cache[tid]
        from anvil import nbt as NBT
        ns, _, path = tid.partition(":")
        name = f"data/{ns}/structure/{path}.nbt"
        out = None
        for zf in self.zips:
            if name in zf.namelist():
                root = NBT.to_py(NBT.load(zf.read(name))[1])
                pal = root.get("palette") or (root.get("palettes") or [[]])[0]
                names = []
                for p in pal:
                    nm = p.get("Name", p.get("id", ""))
                    pr = p.get("Properties") or p.get("properties") or {}
                    names.append(nm + ("[" + ",".join(f"{k}={v}" for k, v in sorted(pr.items())) + "]" if pr else ""))
                out = {tuple(b["pos"]): names[b["state"]] for b in root.get("blocks", [])}
                break
        self.cache[tid] = out
        return out

    def jigsaws(self, tid) -> list:
        """the template's jigsaw blocks as [(pool, target, orientation)], cached."""
        key = ("jig", tid)
        if key not in self.cache:
            from anvil import nbt as NBT
            ns, _, path = tid.partition(":")
            name, out = f"data/{ns}/structure/{path}.nbt", []
            for zf in self.zips:
                if name in zf.namelist():
                    root = NBT.to_py(NBT.load(zf.read(name))[1])
                    pal = root.get("palette") or (root.get("palettes") or [[]])[0]
                    for b in root.get("blocks", []):
                        p = pal[b["state"]] if b.get("state", -1) < len(pal) else {}
                        if str(p.get("Name", "")).endswith(":jigsaw"):
                            nb = b.get("nbt") or {}
                            out.append((str(nb.get("pool", "")), str(nb.get("target", "")),
                                        str((p.get("Properties") or {}).get("orientation", ""))))
                    break
            self.cache[key] = out
        return self.cache[key]

    def pool(self, pid) -> dict:
        key = ("pool", pid)
        if key not in self.cache:
            ns, _, path = _rid(pid).partition(":")
            name, out = f"data/{ns}/worldgen/template_pool/{path}.json", {}
            for zf in self.zips:
                if name in zf.namelist():
                    with contextlib.suppress(ValueError):
                        out = json.loads(zf.read(name).decode("utf-8-sig"))
                    break
            self.cache[key] = out if isinstance(out, dict) else {}
        return self.cache[key]


def feature_pool_tries(pieces, tpl) -> dict:
    """per pool that holds feature elements, the jigsaws in these pieces' templates that point at it.
    {pool: {"tries": n, "p": share of the pool's weight that is features, "features": [ids], "targets": [..]}}.
    A feature element's own jigsaw is named minecraft:bottom; a jigsaw whose target is another name never joins it."""
    out = {}
    for c in pieces:
        loc = (c.get("pool_element") or {}).get("location")
        if not isinstance(loc, str):
            continue
        for pool, target, orient in tpl.jigsaws(loc):
            if not pool:
                continue
            els = [e for e in (tpl.pool(pool).get("elements") or []) if isinstance(e, dict)]
            feats = [e for e in els if element_features(e.get("element"))]
            if not feats:
                continue
            tw = sum(max(0, int(e.get("weight", 1) or 0)) for e in els) or 1
            o = out.setdefault(pool, {"tries": 0, "p": sum(max(0, int(e.get("weight", 1) or 0)) for e in feats) / tw,
                                      "features": sorted({feature_key(f) for e in feats for f in element_features(e["element"])}),
                                      "targets": set()})
            o["tries"] += 1
            o["targets"].add(f"{target} {orient}")
    return out


def merge_tries(into: dict, tries: dict) -> dict:
    for pool, t in tries.items():
        m = into.setdefault(pool, {"tries": 0, "p": t["p"], "features": t["features"], "targets": set()})
        m["tries"] += t["tries"]
        m["targets"] |= t["targets"]
    return into


DEAD_PIECES = 3           # pieces of a chosen feature with no block at which it FAILs
NEVER_JOINED = 5          # expected feature placements at which "none placed" is a FAIL, not chance (P(0) < 1%)


class Blocks:
    """Block states of a saved world, decoded one section at a time."""

    def __init__(self, world):
        self.w = world
        self.secs: dict = {}

    def section(self, cx, sy, cz):
        key = (cx, sy, cz)
        if key not in self.secs:
            import numpy as np
            from anvil.read_box import full_state
            ch = self.w.raw_chunk(cx, cz) or {}
            sec = next((s for s in ch.get("sections", []) or [] if s.get("Y") == sy), None)
            bs = (sec or {}).get("block_states") or {}
            pal = [full_state(p) for p in bs.get("palette", [])] or ["minecraft:air"]
            data = bs.get("data")
            if data is None:
                vals = np.zeros(4096, np.int64)
            else:
                idx = np.arange(4096)
                bits = max(4, math.ceil(math.log2(len(pal))))
                per = 64 // bits
                words = np.array(data, np.int64).view(np.uint64)
                vals = ((words[idx // per] >> ((idx % per) * bits).astype(np.uint64))
                        & np.uint64((1 << bits) - 1)).astype(np.int64)
            self.secs[key] = (pal, vals)
        return self.secs[key]

    def get(self, x, y, z) -> str:
        pal, vals = self.section(x >> 4, y >> 4, z >> 4)
        return pal[int(vals[((y & 15) << 8) | ((z & 15) << 4) | (x & 15)])]

    def cells(self, pieces, pred):
        """Every world cell inside the pieces' boxes whose state matches pred: [(x, y, z, state)]."""
        import numpy as np
        out, seen = [], set()
        for c in pieces:
            x0, y0, z0, x1, y1, z1 = c["BB"]
            for cx in range(x0 >> 4, (x1 >> 4) + 1):
                for cz in range(z0 >> 4, (z1 >> 4) + 1):
                    for sy in range(y0 >> 4, (y1 >> 4) + 1):
                        if (cx, sy, cz) in seen:
                            continue
                        seen.add((cx, sy, cz))
                        pal, vals = self.section(cx, sy, cz)
                        hit = [i for i, s in enumerate(pal) if pred(s)]
                        for i in hit:
                            for p in np.nonzero(vals == i)[0]:
                                out.append((cx * 16 + (int(p) & 15), sy * 16 + (int(p) >> 8),
                                            cz * 16 + ((int(p) >> 4) & 15), pal[i]))
        return out


def piece_at(pieces, x, y, z):
    return [c for c in pieces if c["BB"][0] <= x <= c["BB"][3] and c["BB"][1] <= y <= c["BB"][4]
            and c["BB"][2] <= z <= c["BB"][5]]


def judge_fluid(pieces, tpl: Templates, blocks: Blocks) -> dict:
    """Fluid the game left where the template that placed the cell holds a non-fluid block or explicit air
    (void cells, the template's own fluid and terrain_matching pieces are don't-care).

    - see docs/TC/records//tc_record.html
    The pieces are overlaid as the game places them (Children in list order; a later piece's written cell replaces
    an earlier one, a void cell keeps it - the rule capture_readback.composite uses), so the LAST covering piece that
    writes the cell decides. Before every covering piece voted and a shell tile's air in a room slot failed the
    nested room's own caged lava (128 cells in one pack). A covering piece whose template cannot be read ends the
    cell as unverifiable (counted, never passed to an earlier piece); a cell no piece writes is counted no_writer."""
    rigid = [c for c in pieces if (c.get("pool_element") or {}).get("projection", "rigid") != "terrain_matching"]
    bad, skipped = [], {"terrain_matching": len(pieces) - len(rigid), "no_template": 0, "no_writer": 0}
    for x, y, z, st in blocks.cells(rigid, is_fluid):
        for c in reversed(piece_at(rigid, x, y, z)):
            loc = (c.get("pool_element") or {}).get("location")
            t = tpl.get(loc) if isinstance(loc, str) else None
            if t is None:
                skipped["no_template"] += 1
                break
            want = t.get(to_local(c, x, y, z))
            if want is None:
                continue
            if not is_fluid(want):
                bad.append({"at": [x, y, z], "is": st, "template": loc, "wants": want})
            break
        else:
            skipped["no_writer"] += 1
    return {"bad": bad, "skipped": skipped}


def _is_chest(state) -> bool:
    return bool(state) and (base_name(state) in ("chest", "trapped_chest") or base_name(state).endswith("copper_chest"))


def _template_chest_at(covering, tpl, x, y, z) -> bool:
    """(): the pack's own template holds a chest at this cell, so the chest is the pack's. A
    covering piece whose template cannot be read cannot rule the pack out, so it counts. A terrain_matching piece's
    template is read by column (any chest at this local x, z): the game picks the height."""
    for c in piece_at(covering, x, y, z):
        pe = c.get("pool_element") or {}
        loc = pe.get("location")
        t = tpl.get(loc) if isinstance(loc, str) else None
        if t is None:
            return True
        if pe.get("projection", "rigid") == "terrain_matching":
            lx, _, lz = to_local(c, x, y, z)
            if any(k[0] == lx and k[2] == lz and _is_chest(v) for k, v in t.items()):
                return True
        elif _is_chest(t.get(to_local(c, x, y, z))):
            return True
    return False


def _claimed_by_vanilla(blocks: Blocks, ch: dict, x, y, z, own_id) -> bool:
    """(): a vanilla start owns the cell, or a reference that names it could not be read (so one
    may). The planted self-test chest must not land in either."""
    unread = []
    return bool(vanilla_owner(blocks, ch, x, y, z, own_id, unread) or unread)


def vanilla_owner(blocks: Blocks, ch: dict, x, y, z, own_id, unread=None):
    """the vanilla start (minecraft:*, not own_id) whose piece covers the cell, or None. The game
    writes a reference into each chunk a start's box touches (structures.References: structure id -> ChunkPos longs
    of the starts; x in the low 32 bits, z in the high 32, both signed). A start chunk that cannot be read is appended
    to `unread` as [id, cx, cz] (it may be a vanilla start the judge could not see)."""
    refs = ((ch.get("structures") or {}).get("References") or {})
    for sid, longs in refs.items():
        if not str(sid).startswith("minecraft:") or sid == own_id:
            continue
        for packed in longs:
            p = int(packed) & 0xFFFFFFFFFFFFFFFF
            sx = ((p & 0xFFFFFFFF) ^ 0x80000000) - 0x80000000
            sz = (((p >> 32) & 0xFFFFFFFF) ^ 0x80000000) - 0x80000000
            try:
                sch = blocks.w.raw_chunk(sx, sz) or {}
            except Exception:                       # a torn or unsupported region read: unread, not a crash
                sch = {}
            if not sch:
                if unread is not None:
                    unread.append([sid, sx, sz])
                continue
            start = ((sch.get("structures") or {}).get("starts") or {}).get(sid)
            kids = [c for c in (start or {}).get("Children", []) if "BB" in c]
            if piece_at(kids, x, y, z):
                return sid
    return None


def judge_lids(pieces, blocks: Blocks, raw, own_id, tpl) -> list:
    """Chests under a full block inside a tested piece. A chest that a vanilla start owns (vanilla_owner) is marked
    'vanilla' and reported as INFO, unless the pack's own template holds a chest at that cell (then it is the pack's)."""
    out = []
    for ch in raw:
        for be in ch.get("block_entities", []) or []:
            if base_name(str(be.get("id", ""))) not in ("chest", "trapped_chest") and not base_name(str(be.get("id", ""))).endswith("copper_chest"):
                continue
            x, y, z = be.get("x"), be.get("y"), be.get("z")
            if not piece_at(pieces, x, y, z):
                continue
            up = blocks.get(x, y + 1, z)
            if above_is_full(up):
                hit = {"at": [x, y, z], "above": up}
                unread = []
                owner = vanilla_owner(blocks, ch, x, y, z, own_id, unread)
                if owner and not _template_chest_at(pieces, tpl, x, y, z):
                    hit["vanilla"] = owner
                elif owner:
                    hit["vanilla_overruled"] = owner      # the pack's template holds a chest here: a FAIL
                elif unread:
                    hit["vanilla_unread"] = unread
                out.append(hit)
    return out


def judge_markers(pieces, blocks: Blocks) -> list:
    # cells() reads whole sections; keep only the cells inside a piece box
    return [{"at": [x, y, z], "is": s} for x, y, z, s in blocks.cells(pieces, lambda s: base_name(s) in MARKER_NAMES)
            if piece_at(pieces, x, y, z)]


def plain_name(cn) -> str:
    if isinstance(cn, str):
        try:
            cn = json.loads(cn)
        except ValueError:
            return cn
    if isinstance(cn, dict):
        return (cn.get("text") or "") + "".join(plain_name(e) for e in cn.get("extra", []))
    if isinstance(cn, list):
        return "".join(plain_name(e) for e in cn)
    return str(cn) if cn is not None else ""


def census(raw, ents, pieces) -> dict:
    c = {"pieces": len(pieces), "containers": 0, "loot_containers": 0, "spawners": 0, "trial_spawners": 0,
         "vaults": 0, "named": {}}
    for ch in raw:
        for be in ch.get("block_entities", []) or []:
            if not piece_at(pieces, be.get("x"), be.get("y"), be.get("z")):
                continue
            b = base_name(str(be.get("id", "")))
            if b in ("chest", "barrel", "trapped_chest", "decorated_pot", "dispenser", "dropper", "hopper") \
                    or b.endswith("shulker_box"):
                c["containers"] += 1
                c["loot_containers"] += bool(be.get("LootTable"))
            elif b == "mob_spawner":
                c["spawners"] += 1
            elif b in ("trial_spawner", "vault"):
                c[b + "s"] += 1
    for e in ents:
        pos = e.get("Pos") or [None] * 3
        if None not in pos and e.get("CustomName") is not None and piece_at(pieces, *(int(v // 1) for v in pos)):
            n = plain_name(e["CustomName"])
            c["named"][n] = c["named"].get(n, 0) + 1
    return c


def compare_expect(c: dict, expect: dict | None) -> tuple[str, str]:
    """/ counts are INFO unless a person set `expect`; an unreviewed baseline never gates."""
    if not expect:
        return "INFO", "counted (no reviewed expect)"
    flat = {k: v for k, v in c.items() if isinstance(v, int)}
    flat.update({f"named:{k}": v for k, v in c["named"].items()})
    low = [f"{k} {flat.get(k, 0)} < {v}" for k, v in expect.items() if isinstance(v, int) and flat.get(k, 0) < v]
    return ("FAIL", "below expect: " + "; ".join(low[:3])) if low else ("PASS", "meets expect")


DIM_ID = re.compile(r"[a-z0-9_.-]+:[a-z0-9_./-]+")


def region_world(world_dir, dim: str):
    """the saved chunks of any dimension - <world>/dimensions/<ns>/<path>/region, which for
    the vanilla three is what anvil.region.World already finds."""
    from anvil import region
    ns, _, path = dim.partition(":")
    w = region.World(world_dir, dimension=path)
    if ns != "minecraft" or "/" in path:
        w.dir = Path(world_dir) / "dimensions" / ns / Path(*path.split("/")) / "region"
    return w


def dim_of(st) -> str:
    return st.get("dimension", "minecraft:overworld")


def in_dim(dim, cmd):
    return cmd if dim == "minecraft:overworld" else f"execute in {dim} run {cmd}"


def _release(s, run, ctx):
    """remove every forceload range _forceload added this round, in its own dimension, and
    only those (`forceload remove all` would also drop a pack's own forceloads). Forced chunks
    used to pile up copy after copy, and the lag grew until the 60 s watchdog killed the server (one large villages pack
    builds 39-41, six crashes). The judges read the saved regions (_wait_full / save-all flush wrote them), so each
    copy is now read as saved when it is released, seconds after its chunks turned full - no longer after minutes of
    ticking while later copies were located: a flood or a fall that takes longer than that to
    develop is seen less often. Before that window was an accident of order (a round's last copies got seconds
    too); in the 38 copies both the build-39 and the rounds read, no verdict changed."""
    forced = ctx.setdefault("forced", {})
    for dim in sorted(forced):
        for r in forced[dim]:
            run.log("forceload remove ->", dim, r, s.rcon(in_dim(dim, "forceload remove %d %d %d %d" % r)))
    forced.clear()


DRAIN_S = 30          # how long the plant's water may take to drain


def _drain(s, world_dir, dim, before, wat):
    """the plant's water is still flowing when its source is cleared; unloading the
    chunk then freezes the flow into the save that --keep-world copies. Keep the chunks loaded and poll the box the
    water can reach (8 across, 16 down) until no cell that held no water before the plant holds water. Returns the
    cells still wet after DRAIN_S (natural water that kept moving, or a slow drain); the caller logs them."""
    x0, y0, z0 = wat
    dry = [(x, y, z) for x in range(x0 - 8, x0 + 9) for z in range(z0 - 8, z0 + 9) for y in range(y0 - 16, y0 + 1)
           if base_name(before.get(x, y, z)) != "water"]
    t0 = time.time()
    while True:
        s.rcon("save-all flush")
        now = Blocks(region_world(world_dir, dim))
        left = [c for c in dry if base_name(now.get(*c)) == "water"]
        if not left or time.time() - t0 >= DRAIN_S:
            return left
        time.sleep(2)


def _wait_loaded(s, dim, cells, timeout=60) -> bool:
    """a forceload loads its chunks on later ticks; a setblock before then says 'That position is not
    loaded'. True once every cell answers `execute if loaded` (the poll of proc/puzzle_bench.py)."""
    t0 = time.time()
    while True:
        if all("Test passed" in s.rcon(in_dim(dim, f"execute if loaded {x} {y} {z}")) for x, y, z in cells):
            return True
        if time.time() - t0 > timeout:
            return False
        time.sleep(1)


def _forceload(s, run, dim, x0, z0, x1, z1, ctx=None):
    cx0, cz0, cx1, cz1 = x0 >> 4, z0 >> 4, x1 >> 4, z1 >> 4
    for a in range(cx0, cx1 + 1, 16):
        for b in range(cz0, cz1 + 1, 16):
            r = (a * 16, b * 16, min(a + 15, cx1) * 16, min(b + 15, cz1) * 16)
            if ctx is not None:                           # _release removes exactly these ranges
                ctx.setdefault("forced", {}).setdefault(dim, []).append(r)
            run.log("forceload ->", s.rcon(in_dim(dim, "forceload add %d %d %d %d" % r)))
    return [(cx, cz) for cx in range(cx0, cx1 + 1) for cz in range(cz0, cz1 + 1)]


def chunk_status(raw) -> str:
    """A saved chunk's generation status: "status" (26.4) or "Status" (26.3); "" when neither."""
    raw = raw or {}
    return raw.get("status") or raw.get("Status") or ""


def _wait_full(s, world_dir, dim, chunks, timeout=300) -> bool:
    from anvil import region
    t0 = time.time()
    while True:
        s.rcon("save-all flush")
        w = region_world(world_dir, dim)
        # 26.4 saves the chunk status as "status", 26.3 as "Status"
        left = [c for c in chunks if chunk_status(w.raw_chunk(*c)).split(":")[-1] != "full"]
        if not left:
            return True
        if time.time() - t0 > timeout:
            return False
        time.sleep(3)


ORIGINS = [(0, 0), (6000, 0), (0, 6000), (-6000, 0), (0, -6000), (6000, 6000)]


def find_copies(s, run, ctx, st, world_dir, want: int, templates: set, seen_starts: set):
    """Locate natural copies from several origins until `want` NEW copies are read and every template in
    `templates` has appeared in one of them. seen_starts: copies already read, shared across
    calls. Returns (copies, templates_seen, error)."""
    from anvil import region
    dim, copies, seen_tpl = dim_of(st), [], set()
    for ox, oz in ORIGINS:
        if len(copies) >= want and not (templates - seen_tpl):
            break
        rep = s.rcon(in_dim(dim, f"execute positioned {ox} 64 {oz} run locate structure {st['id']}"))
        run.log(f"locate {st['id']} from {ox},{oz} in {dim} -> {rep}")
        m = FOUND.search(rep)
        if not m:
            continue
        x, z = int(m.group(1)), int(m.group(3))
        if (x, z) in seen_starts:
            continue
        seen_starts.add((x, z))
        _release(s, run, ctx)                             # only this copy stays loaded
        near = _forceload(s, run, dim, x - 32, z - 32, x + 31, z + 31, ctx)
        if not _wait_full(s, world_dir, dim, near):
            return copies, seen_tpl, f"chunks around {x},{z} never became full"
        w = region_world(world_dir, dim)
        start = None
        for cxz in near:
            sts = ((w.raw_chunk(*cxz) or {}).get("structures") or {}).get("starts") or {}
            if (sts.get(st["id"]) or {}).get("Children"):
                start = sts[st["id"]]
                break
        if not start:
            return copies, seen_tpl, f"located at {x},{z} but no saved start for it"
        pieces = [c for c in start["Children"] if "BB" in c]
        for c in pieces:
            c["BB"] = [int(v) for v in c["BB"]]
        bx0, bz0 = min(c["BB"][0] for c in pieces), min(c["BB"][2] for c in pieces)
        bx1, bz1 = max(c["BB"][3] for c in pieces), max(c["BB"][5] for c in pieces)
        m = FEAT_MARGIN                                   # the feature census reads around the copy
        allc = _forceload(s, run, dim, bx0 - m, bz0 - m, bx1 + m, bz1 + m, ctx)
        if not _wait_full(s, world_dir, dim, allc):
            return copies, seen_tpl, f"the chunks of the copy at {x},{z} never became full"
        locs = {(c.get("pool_element") or {}).get("location") for c in pieces}
        seen_tpl |= {t for t in locs if isinstance(t, str)}
        copies.append({"at": [x, z], "pieces": pieces, "chunks": allc, "dim": dim, "id": st["id"]})
    return copies, seen_tpl, None


def plant_and_judge(s, run, ctx, copy, world_dir, tpl):
    """Read one copy, then plant one defect per judge in it, save, and read it again: each judge must see its
    planted defect, or its row is an ERROR (a judge that cannot fail proves nothing)."""
    from anvil import region

    def read():
        w = region_world(world_dir, copy["dim"])
        raw = [w.raw_chunk(*c) or {} for c in copy["chunks"]]
        blocks = Blocks(w)
        ents = [e for c in copy["chunks"] for e in (w.entities(*c) or [])]
        return raw, blocks, ents

    raw, blocks, ents = read()
    chunk_at = {tuple(c): ch for c, ch in zip(copy["chunks"], raw)}   # no new disk read for spots
    pieces = copy["pieces"]
    res = {"fluid": judge_fluid(pieces, tpl, blocks), "lids": judge_lids(pieces, blocks, raw, copy.get("id"), tpl),
           "markers": judge_markers(pieces, blocks), "census": census(raw, ents, pieces)}
    sigs = ctx.get("sigs")
    fplant = None
    if sigs is not None:                                  # the feature census and its planted block
        try:                                                # a census crash errors its row only
            terr, nat = sigs.terrain(copy["dim"]), sigs.natural(copy["dim"])
            res["features"] = feature_census(pieces, tpl, blocks, sigs, terr, nat)
            tcells = [c for c in pieces if c not in feature_pieces(pieces)]
            for c in feature_pieces(pieces):
                fe = element_features(c.get("pool_element"))[0]
                sig = res["features"].get(feature_key(fe), {}).get("sig")     # the census' own signature
                if not sig:
                    continue
                bx, (fx, _, fz) = feature_box(c), c["BB"][:3]
                for fy in range(bx[4], bx[1], -1):            # high in the box first: open air, no template there
                    if base_name(blocks.get(fx, fy, fz)) == "air" and not piece_at(tcells, fx, fy, fz):
                        fplant = ((fx, fy, fz), sorted(sig, key=lambda n: ("leaves" in n, n))[0], feature_key(fe))
                        break
                if fplant:
                    break
        except Exception as e:                              # noqa: BLE001
            run.log(traceback.format_exc())
            res["features_error"] = f"{type(e).__name__}: {str(e)[:100]}"
            res.pop("features", None)
            sigs, fplant = None, None
    # two template-air cells the world still holds as air, in rigid pieces, in different columns: a column of three
    # for the chest, stone and jigsaw, and one cell for the water (both from the template's air)
    spot, wat = None, None
    for c in pieces:
        if (c.get("pool_element") or {}).get("projection", "rigid") == "terrain_matching":
            continue
        t = tpl.get((c.get("pool_element") or {}).get("location") or "")
        for (lx, ly, lz), st in (t or {}).items():
            if base_name(st) != "air":
                continue
            x, y, z = to_world(c, lx, ly, lz)
            if base_name(blocks.get(x, y, z)) != "air":
                continue
            if spot is None and base_name(t.get((lx, ly + 1, lz), "")) == "air" \
                    and base_name(blocks.get(x, y + 1, z)) == "air" and base_name(blocks.get(x, y + 2, z)) == "air" \
                    and not _claimed_by_vanilla(blocks, chunk_at.get((x >> 4, z >> 4)) or {}, x, y, z, copy.get("id")):
                spot = (x, y, z)
            elif wat is None and spot and (x, z) != (spot[0], spot[2]) and abs(x - spot[0]) + abs(z - spot[2]) > 2:
                wat = (x, y, z)
            if spot and wat:
                break
        if spot and wat:
            break
    if not spot or not wat:
        return res, "not enough template-air cells outside vanilla-owned cells to plant the self-tests in"
    x, y, z = spot
    d = copy["dim"]
    # every copy is located before any is planted, and each copy's forceload was released when the
    # next one was located - load only the planted cells' chunks again, and wait until they answer
    cells = [(x, y, z), (x, y + 1, z), (x, y + 2, z), tuple(wat)] + ([fplant[0]] if fplant else [])
    _release(s, run, ctx)
    for cx, cz in {(c[0] >> 4, c[2] >> 4) for c in cells}:
        _forceload(s, run, d, cx * 16, cz * 16, cx * 16, cz * 16, ctx)
    if not _wait_loaded(s, d, cells):
        _release(s, run, ctx)
        return res, f"the chunks of the planted cells {x} {y} {z} / {' '.join(map(str, wat))} never loaded"
    for cmd in (f"setblock {x} {y} {z} minecraft:chest", f"setblock {x} {y + 1} {z} minecraft:stone",
                f"setblock {x} {y + 2} {z} minecraft:jigsaw", f"setblock {wat[0]} {wat[1]} {wat[2]} minecraft:water"):
        run.log("plant ->", cmd, s.rcon(in_dim(d, cmd)))
    if fplant:
        cmd = "setblock %d %d %d minecraft:%s" % (*fplant[0], fplant[1])
        run.log("plant ->", cmd, s.rcon(in_dim(d, cmd)))
    s.rcon("save-all flush")
    time.sleep(2)
    raw2, blocks2, _ = read()
    after = {"fluid": judge_fluid(pieces, tpl, blocks2), "lids": judge_lids(pieces, blocks2, raw2, copy.get("id"), tpl),
             "markers": judge_markers(pieces, blocks2)}
    if sigs is not None and feature_pieces(pieces):     # the planted feature block must be counted
        try:
            fc2 = feature_census(pieces, tpl, blocks2, sigs, terr, nat)
        except Exception as e:                            # noqa: BLE001
            run.log(traceback.format_exc())
            fc2, res["features_error"] = {}, f"{type(e).__name__}: {str(e)[:100]}"
        res["planted_features"] = (bool(fplant) and fc2.get(fplant[2], {}).get("blocks", 0)
                                   > res["features"].get(fplant[2], {}).get("blocks", 0)) if fplant else None
    # each judge must name the PLANTED cell (counts drift as water flows)
    res["planted"] = {
        "lids": [x, y, z] in [h["at"] for h in after["lids"] if "vanilla" not in h],
        "markers": [x, y + 2, z] in [m["at"] for m in after["markers"]],
        "fluid": list(wat) in [b["at"] for b in after["fluid"]["bad"]],
        "spot": [x, y, z], "water": list(wat)}
    # take the plants out again, so no later copy or structure reads them
    for cell in ((x, y, z), (x, y + 1, z), (x, y + 2, z), wat) + ((fplant[0],) if fplant else ()):
        s.rcon(in_dim(d, f"setblock {cell[0]} {cell[1]} {cell[2]} minecraft:air"))
    left = _drain(s, world_dir, d, blocks, wat)           # (ends on save-all flush)
    if left:
        run.log(f"plant water: {len(left)} cell(s) near {list(wat)} still hold water after {DRAIN_S} s, first "
                f"{list(left[0])}")
    _release(s, run, ctx)
    return res, None


def lids_row(sid, lids) -> tuple:
    """FAIL for a chest the pack owns (or one a vanilla start owns that the pack's template holds),
    INFO for a vanilla-owned chest, PASS when none. A FAIL says how many vanilla start chunks could not be read."""
    fails = [h for h in lids if "vanilla" not in h]
    vans = [h for h in lids if "vanilla" in h]
    if fails:
        unread = {tuple(u) for h in fails for u in h.get("vanilla_unread", [])}
        note = (f"; {len(unread)} vanilla start chunk(s) could not be read, so a vanilla owner is not ruled out"
                if unread else "")
        return ("FAIL", f"{sid}: {len(fails)} chest(s) under a full block, first at "
                        f"{' '.join(map(str, fails[0]['at']))} under {fails[0]['above']}{note}")
    if vans:
        return ("INFO", f"{sid}: vanilla {vans[0]['vanilla']} chest at {' '.join(map(str, vans[0]['at']))}, skipped"
                        + (f" (+{len(vans) - 1} more)" if len(vans) > 1 else ""))
    return ("PASS", f"{sid}: none")


def s_world(run: Run, ctx: dict, s, world_dir: Path):
    """natural + fluid + lids + markers + census, on natural copies of the structures in scope."""
    cfg, sc = ctx["cfg"], ctx.get("scope")
    sts = cfg.get("structures") or []
    mine = [n for n in ("natural", "fluid", "lids", "markers", "census", "features") if n in ctx["names"]]
    if sc and not sc["full"] and not sc["structures"]:
        for n in mine:
            run.row(n, "SKIP", "no structure-related file changed")
        return
    if not sts:
        for n in mine:
            run.row(n, "SKIP", "no structures declared")
        return
    full = ctx["level"] != "round" or bool(sc and sc["full"])
    want = int(cfg.get("copies", 2 if full else 1))            # a full read reads two
    tpl = Templates([ctx["zip"], *ctx["extras"]])
    if "features" in ctx["names"]:                     # what each worldgen feature can place
        ctx["sigs"] = Sigs([ctx["zip"], *ctx["extras"]], ctx["mc"])
    fmerge = {st["id"]: {} for st in sts}
    ftries = {st["id"]: {} for st in sts}
    if ctx.get("sigs") is not None and ctx["sigs"].blocks is None:   # say why vanilla is blind
        agg_note = ("INFO", f"no vanilla reports at {ctx['sigs'].van}: vanilla features cannot be told")
    else:
        agg_note = None
    changed_tpl = set() if full else set((sc or {}).get("templates", set()))
    agg = {"natural": [], "fluid": [], "lids": [], "markers": [], "census": [], "features": []}
    if agg_note:
        agg["features"].append(agg_note)
    tp_spots = []
    # the planted wrong id: locate must refuse it
    neg = s.rcon(f"locate structure {ctx['ns']}:dp_test_no_such_structure")
    run.log("planted wrong id ->", neg)
    neg_ok = not FOUND.search(neg)
    # ONE presence check across all structures - a changed template must be in a copy of SOME
    # structure. Pass 1 reads `want` copies of each; pass 2 looks further only for templates still unseen.
    found, starts, seen_all, errors = {st["id"]: [] for st in sts}, {st["id"]: set() for st in sts}, set(), {}
    for extra_pass in (False, True):
        unseen = changed_tpl - seen_all
        if extra_pass and not unseen:
            break
        for st in sts:
            if st["id"] in errors or (extra_pass and not (changed_tpl - seen_all)):
                continue
            cps, seen, err = find_copies(s, run, ctx, st, world_dir, 0 if extra_pass else want,
                                         changed_tpl - seen_all if extra_pass else set(), starts[st["id"]])
            found[st["id"]] += cps
            seen_all |= seen
            if err:
                errors[st["id"]] = err
    unseen = changed_tpl - seen_all
    if unseen:
        agg["natural"].append(("NOTRUN", f"changed template(s) in no copy read: {', '.join(sorted(unseen)[:3])}"
                                         + (f" (+{len(unseen) - 3})" if len(unseen) > 3 else "")))
    for st in sts:
        copies = found[st["id"]]
        if st["id"] in errors:
            agg["natural"].append(("ERROR", f"{st['id']}: {errors[st['id']]}"))
        elif not copies:
            agg["natural"].append(("FAIL", f"{st['id']}: no natural copy found in {dim_of(st)}"))
            continue
        else:
            agg["natural"].append(("PASS" if len(copies) >= want else "WARN",
                                   f"{st['id']}: {len(copies)} of {want} cop(ies) at "
                                   + "; ".join(f"{c['at'][0]} {c['at'][1]}" for c in copies)))
        for i, cp in enumerate(copies):
            tp_spots.append(f"{st['id']}: /execute in {cp['dim']} run tp @s {cp['at'][0]} ~ {cp['at'][1]}")
            if i == 0:                                   # the first copy carries the planted self-test
                res, why = plant_and_judge(s, run, ctx, cp, world_dir, tpl)
            else:
                res, why = _judge_only(cp, world_dir, tpl, ctx.get("sigs")), None
            merge_census(fmerge[st["id"]], res.get("features") or {})
            if res.get("features_error"):
                agg["features"].append(("ERROR", f"{st['id']}: feature census crashed: {res['features_error']}"))
            if ctx.get("sigs") is not None:
                merge_tries(ftries[st["id"]], feature_pool_tries(cp["pieces"], tpl))
            run.log(f"{st['id']} copy {cp['at']}: " + json.dumps(
                {k: (v if k != "fluid" else {"bad": v["bad"][:5], "n": len(v["bad"]), "skipped": v["skipped"]})
                 for k, v in res.items() if k != "census"}, default=str)[:3000])
            pl = res.get("planted", {})
            fb = res["fluid"]["bad"]
            agg["fluid"].append(("FAIL", f"{st['id']} at {cp['at']}: {len(fb)} fluid cell(s) the template does not "
                                 f"hold, first {fb[0]['is']} at {' '.join(map(str, fb[0]['at']))} "
                                 f"(template {fb[0]['wants']})") if fb else ("PASS", f"{st['id']}: none" + (
                                     f" (not judged: {res['fluid']['skipped']['no_template']} unreadable template, "
                                     f"{res['fluid']['skipped']['no_writer']} no piece writes)"
                                     if res['fluid']['skipped']['no_template'] or res['fluid']['skipped']['no_writer'] else "")))
            agg["lids"].append(lids_row(st["id"], res["lids"]))
            agg["markers"].append(("FAIL", f"{st['id']}: {len(res['markers'])} leftover block(s), first "
                                   f"{res['markers'][0]['is']} at {' '.join(map(str, res['markers'][0]['at']))}")
                                  if res["markers"] else ("PASS", f"{st['id']}: none"))
            v, why2 = compare_expect(res["census"], st.get("expect"))
            cs = res["census"]
            agg["census"].append((v, f"{st['id']}: {cs['pieces']} pieces, {cs['loot_containers']} loot chests, "
                                     f"{cs['trial_spawners']} trial spawners, {cs['vaults']} vaults, "
                                     f"{sum(cs['named'].values())} named mobs - {why2}"))
            if i == 0:
                if why:
                    for k in ("fluid", "lids", "markers"):
                        agg[k].append(("ERROR", f"could not plant the self-test defect: {why}"))
                    if res.get("features"):                      # say the census went untested
                        agg["features"].append(("INFO", f"{st['id']}: census self-test not run ({why})"))
                else:
                    for k in ("fluid", "lids", "markers"):
                        if pl.get(k) is False:
                            agg[k].append(("ERROR", f"the planted {k} defect at {pl['spot']} was NOT seen: the "
                                                    f"judge cannot fail"))
                    if res.get("planted_features") is False:
                        agg["features"].append(("ERROR", f"{st['id']}: the planted feature block was NOT counted: "
                                                         "the census cannot fail"))
                    elif res.get("planted_features") is None and any(
                            e["sig"] for e in (res.get("features") or {}).values()):
                        agg["features"].append(("ERROR", f"{st['id']}: no open cell in a feature box to plant the "
                                                         "census self-test in"))
        if copies and "features" in ctx["names"]:      # one row item per structure, over every copy read
            agg["features"].append(features_row(st["id"], fmerge[st["id"]],
                                                reachable_feature_count(ctx["zip"], st["id"]), ftries[st["id"]]))
    if not neg_ok:
        agg["natural"].append(("ERROR", "the planted wrong structure id was 'found': the locate parser cannot fail"))
    rank = ["PASS", "INFO", "WARN", "SKIP", "NOTRUN", "FAIL", "ERROR"]
    for k, items in agg.items():
        if k not in ctx["names"]:                  # a skipped judge writes no row
            continue
        if not items:
            run.row(k, "SKIP", "nothing read")
            continue
        worst = max((v for v, _ in items), key=rank.index)
        first = next(t for v, t in items if v == worst)
        extra = f" (+{len(items) - 1} more)" if len(items) > 1 and worst not in ("PASS", "INFO") else ""
        run.row(k, worst, first + extra, items=items)
    ctx["tp_spots"] = tp_spots


def _judge_only(copy, world_dir, tpl, sigs=None):
    from anvil import region
    w = region_world(world_dir, copy["dim"])
    raw = [w.raw_chunk(*c) or {} for c in copy["chunks"]]
    blocks = Blocks(w)
    ents = [e for c in copy["chunks"] for e in (w.entities(*c) or [])]
    p = copy["pieces"]
    out = {"fluid": judge_fluid(p, tpl, blocks), "lids": judge_lids(p, blocks, raw, copy.get("id"), tpl),
           "markers": judge_markers(p, blocks), "census": census(raw, ents, p)}
    if sigs is not None:
        try:
            out["features"] = feature_census(p, tpl, blocks, sigs, sigs.terrain(copy["dim"]), sigs.natural(copy["dim"]))
        except Exception as e:                            # noqa: BLE001  errors the features row only
            out["features_error"] = f"{type(e).__name__}: {str(e)[:100]}"
    return out


# ------------------------------------------------------------------------------------------- features and biomes
# A feature's SIGNATURE is the set of blocks it can place, read from its JSON. These prove nothing on their own (every
# patch of ground holds them), so a feature whose only blocks are these cannot be told (INFO, never a FAIL).
PROVES_NOTHING = {"air", "cave_air", "void_air", "dirt", "grass_block", "stone", "deepslate", "water", "lava", "sand",
                  "red_sand", "gravel", "coarse_dirt", "rooted_dirt", "podzol", "netherrack", "end_stone", "tuff",
                  "granite", "diorite", "andesite", "bedrock", "mycelium", "snow_block", "short_grass", "tall_grass"}
# block predicates and rule tests name blocks a feature TESTS, not blocks it places
PREDICATE_TYPES = {"matching_blocks", "matching_block_tag", "matching_fluids", "not", "all_of", "any_of", "solid",
                   "true", "has_sturdy_face", "would_survive", "replaceable", "inside_world_bounds", "unobstructed"}
SKIP_KEYS = {"placement", "can_place_on", "cannot_replace", "invalid_blocks", "replaceable", "allowed_placement",
             "predicate", "if_true", "target", "place_on", "can_grow_through", "root_replaceable", "valid_base_block",
             "type", "heightmap", "direction", "can_be_placed_on", "valid_blocks"}
REF = re.compile(r"[a-z0-9_.-]+(:[a-z0-9_./-]+)?")
FEAT_BOX = (7, 4, 24)     # x/z reach, depth below and height above a feature piece's box that the census reads
FEAT_MARGIN = 8           # find_copies loads this much more around a copy, so every feature box is saved


def vanilla_reports(mc: str) -> Path:
    """The version's vanilla data reports (worldgen JSON, blocks.json): the vanilla_reports setting."""
    return _config.path("vanilla_reports", mc) or Path("vanilla_reports-not-set")


def _rid(s: str) -> str:
    return s if ":" in s else "minecraft:" + s


class Sigs:
    """what blocks a placed feature (id or inline) can place, following placed_feature -> feature -> nested
    features and block_state_provider references; pack zips first, then the vanilla reports."""

    def __init__(self, zips, mc=DEFAULT_MC, vanilla=None):
        self.zfs = [zipfile.ZipFile(z) for z in zips]
        self.names = [set(zf.namelist()) for zf in self.zfs]
        self.van = Path(vanilla) if vanilla else vanilla_reports(mc)
        bj = self.van / "reports" / "blocks.json"
        self.blocks = None
        with contextlib.suppress(OSError, ValueError):
            self.blocks = {k.split(":")[-1] for k in json.loads(bj.read_text(encoding="utf-8"))}
        self.cache: dict = {}

    def load(self, kind: str, rid: str):
        ns, _, path = _rid(rid).partition(":")
        kinds = [kind] + (["configured_feature"] if kind == "feature" else [])
        for k in kinds:
            n = f"data/{ns}/worldgen/{k}/{path}.json"
            for zf, names in zip(self.zfs, self.names):
                if n in names:
                    with contextlib.suppress(ValueError):
                        return json.loads(zf.read(n).decode("utf-8-sig"))
        if ns == "minecraft":
            f = self.van / "data" / "minecraft" / "worldgen" / kind / f"{path}.json"
            with contextlib.suppress(OSError, ValueError):
                return json.loads(f.read_text(encoding="utf-8"))
        return None

    def chance(self, ref) -> float:
        """the share of placements a placed feature's rarity_filter lets through (1.0
        when it has none or cannot be read), so a FAIL on 'placed nothing' can model chance."""
        j = ref if isinstance(ref, dict) else self.load("placed_feature", ref) if isinstance(ref, str) else None
        p = 1.0
        for m in (j or {}).get("placement") or [] if isinstance(j, dict) else []:
            if isinstance(m, dict) and str(m.get("type", "")).endswith("rarity_filter"):
                with contextlib.suppress(TypeError, ValueError):
                    p /= max(1, int(m.get("chance", 1)))
        return p

    def of(self, ref):
        """frozenset of block base names (terrain removed), or None when the feature cannot be read at all."""
        key = ref if isinstance(ref, str) else json.dumps(ref, sort_keys=True)
        if key not in self.cache:
            out, seen = set(), set()
            if isinstance(ref, dict):
                self._walk(ref, out, seen)
                ok = True
            else:
                ok = self._ref(ref, out, seen, top=True)
            self.cache[key] = frozenset(out - PROVES_NOTHING) if ok else None
        return self.cache[key]

    def terrain(self, dim: str) -> frozenset:
        """The blocks a dimension's terrain is made of (its noise settings' default block and fluid and every block of
        its surface rule - material_rule in 26.3, surface_rule before;): a feature block that is also terrain proves nothing there (Ashen Vein is blackstone)."""
        if dim in self.cache.get("_terrain", {}):
            return self.cache["_terrain"][dim]
        gen = None
        ns, _, path = dim.partition(":")
        for zf, names in zip(self.zfs, self.names):
            n = f"data/{ns}/dimension/{path}.json"
            if n in names:
                with contextlib.suppress(ValueError):
                    gen = json.loads(zf.read(n).decode("utf-8-sig")).get("generator")
                break
        settings = (gen or {}).get("settings") if gen else {"minecraft:overworld": "minecraft:overworld",
                                                              "minecraft:the_nether": "minecraft:nether",
                                                              "minecraft:the_end": "minecraft:end"}.get(dim)
        if isinstance(settings, str):
            settings = self.load("noise_settings", settings)
        out = set()

        def walk(o):
            if isinstance(o, dict):
                bid = o.get("Name", o.get("id"))
                if isinstance(bid, str) and set(o) <= {"Name", "id", "properties", "Properties"}:
                    out.add(bid.split(":")[-1])
                    return
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
            elif isinstance(o, str) and self.blocks is not None and o.split(":")[-1] in self.blocks:
                out.add(o.split(":")[-1])
            elif isinstance(o, str) and REF.fullmatch(o) and o not in refs:   # 26.3: material_rule is a registry ref
                refs.add(o)
                j = self.load("material_rule", o)
                if j is not None:
                    walk(j)
        refs = set()
        if isinstance(settings, dict):
            walk({k: settings.get(k) for k in ("default_block", "default_fluid", "surface_rule", "material_rule")})
        res = frozenset(out | PROVES_NOTHING)
        self.cache.setdefault("_terrain", {})[dim] = res
        return res

    def natural(self, dim: str) -> frozenset:
        """every block the biome features of this dimension can place (a pack dimension's listed
        biomes; for a vanilla dimension the pack does not define, every vanilla biome of that dimension). A feature
        block in this set could have grown there on its own, so it proves nothing about the structure's feature."""
        nat = self.cache.setdefault("_natural", {})
        if dim in nat:
            return nat[dim]
        dims, _ = dimension_biomes_z(self.zfs)
        if dims.get(dim):                                 # a preset/the_end source lists none
            biomes = dims[dim]
        else:
            d = self.van / "data" / "minecraft" / "worldgen" / "biome"
            allv = {f"minecraft:{f.stem}" for f in d.glob("*.json")} if d.is_dir() else set()
            want = {"minecraft:the_nether": NETHER, "minecraft:the_end": THE_END}.get(dim)
            biomes = ({b for b in allv if b.split(":")[1] in want} if want else
                      {b for b in allv if b.split(":")[1] not in NETHER | THE_END})
        out = set()
        for b in sorted(biomes):
            j = self.load("biome", b) or {}
            for st in j.get("features") or []:
                for f in (st if isinstance(st, list) else [st]):
                    if isinstance(f, str) and not f.startswith("#"):
                        out |= self.of(f) or set()
        nat[dim] = frozenset(out)
        return nat[dim]

    def _ref(self, s, out, seen, top=False) -> bool:
        if not REF.fullmatch(s):
            return False
        was = False
        for kind in ("placed_feature", "feature", "block_state_provider"):
            if (kind, _rid(s)) in seen:                   # a placed feature's "feature" shares its id: go on
                was = True
                continue
            j = self.load(kind, s)
            if j is not None:
                seen.add((kind, _rid(s)))
                self._walk(j, out, seen)
                if not top and self.blocks is not None and s.split(":")[-1] in self.blocks:
                    out.add(s.split(":")[-1])           # glow_lichen is a feature AND the block it places
                return True
        if was:
            return True
        b = s.split(":")[-1]
        if not top and (self.blocks is None or b in self.blocks) and (":" in s or self.blocks is not None):
            out.add(b)
            return True
        return False

    def _walk(self, o, out, seen):
        if isinstance(o, dict):
            if str(o.get("type", "")).split(":")[-1] in PREDICATE_TYPES or "predicate_type" in o:
                return
            bid = o.get("Name", o.get("id"))
            if isinstance(bid, str) and set(o) <= {"Name", "id", "properties", "Properties"}:
                out.add(bid.split(":")[-1])
                return
            for k, v in o.items():
                if k not in SKIP_KEYS:
                    self._walk(v, out, seen)
        elif isinstance(o, list):
            for v in o:
                self._walk(v, out, seen)
        elif isinstance(o, str) and not o.startswith("#"):
            self._ref(o, out, seen)


def feature_key(fe) -> str:
    return fe if isinstance(fe, str) else "inline:" + hashlib.sha1(json.dumps(fe, sort_keys=True).encode()).hexdigest()[:8]


def element_features(pe) -> list:
    """The feature refs of a pool element, through list_pool_element."""
    t = str((pe or {}).get("element_type", ""))
    if t.endswith("feature_pool_element") and (pe or {}).get("feature") is not None:
        return [pe["feature"]]
    if t.endswith("list_pool_element"):
        return [f for e in pe.get("elements") or [] if isinstance(e, dict) for f in element_features(e)]
    return []


def feature_pieces(pieces) -> list:
    return [c for c in pieces if element_features(c.get("pool_element"))]


def feature_box(c) -> list:
    x0, y0, z0, x1, _, z1 = c["BB"]
    r, dn, up = FEAT_BOX
    return [x0 - r, y0 - dn, z0 - r, x1 + r, y0 + up, z1 + r]


def _explained(tpieces, tpl, x, y, z, name) -> bool:
    """A template piece covering the cell holds this block there: the build's own block, not the feature's."""
    for c in piece_at(tpieces, x, y, z):
        loc = (c.get("pool_element") or {}).get("location")
        t = tpl.get(loc) if isinstance(loc, str) else None
        if t and base_name(t.get(to_local(c, x, y, z), "")) == name:
            return True
    return False


def feature_census(pieces, tpl, blocks, sigs, terrain=frozenset(), natural=frozenset()) -> dict:
    """(E-R41-1): per feature placed in this copy, its pieces and the cells of its signature blocks in a box
    around each piece, minus cells a template already holds with that block. {fid: {pieces, blocks, names, sig,
    first}}; sig None = the feature could not be read, [] = only terrain blocks (cannot be told). terrain: the
    dimension's own blocks (Sigs.terrain), taken out of every signature. natural: blocks the dimension's biome features
    place (Sigs.natural), and blocks two features of this copy share, are taken out too (a dead oak
    beside natural oaks read as PASS), so what is left can only be this feature's."""
    fps = feature_pieces(pieces)
    tpieces = [c for c in pieces if c not in fps]
    base, raw, odds = {}, {}, {}
    for c in fps:
        for fe in element_features(c.get("pool_element")):
            sg = sigs.of(fe)
            k = feature_key(fe)
            raw.setdefault(k, sg)
            odds.setdefault(k, sigs.chance(fe) if hasattr(sigs, "chance") else 1.0)
            base.setdefault(k, None if sg is None else sg - terrain - natural)
    seen_in = {}
    for sg in base.values():
        for b in sg or ():
            seen_in[b] = seen_in.get(b, 0) + 1
    shared = {b for b, n in seen_in.items() if n > 1}
    out = {}
    for c, fe in ((c, fe) for c in fps for fe in element_features(c.get("pool_element"))):
        fid = feature_key(fe)
        sig = base[fid] - shared if base[fid] is not None else None
        e = out.setdefault(fid, {"pieces": 0, "blocks": 0, "names": {}, "sig": sorted(sig) if sig is not None else None,
                                 "first": None, "_cells": set(), "chance": odds[fid],
                                 # terrain/natural/shared took blocks out, so a live feature can
                                 # leave none of what is left (pile_pumpkin -> jack_o_lantern only): never a FAIL
                                 "reduced": sig is not None and raw[fid] is not None and set(sig) != set(raw[fid])})
        e["pieces"] += 1
        if not sig:
            continue
        box = feature_box(c)
        for x, y, z, st in blocks.cells([{"BB": box}], lambda s, sig=sig: base_name(s) in sig):
            if not (box[0] <= x <= box[3] and box[1] <= y <= box[4] and box[2] <= z <= box[5]) or (x, y, z) in e["_cells"]:
                continue
            b = base_name(st)
            if _explained(tpieces, tpl, x, y, z, b):
                continue
            e["_cells"].add((x, y, z))
            e["names"][b] = e["names"].get(b, 0) + 1
            e["first"] = e["first"] or [x, y, z]
    for e in out.values():
        e["blocks"] = len(e.pop("_cells"))
    return out


def merge_census(into: dict, fc: dict) -> dict:
    for fid, e in fc.items():
        m = into.setdefault(fid, {"pieces": 0, "blocks": 0, "names": {}, "sig": e["sig"], "first": None,
                                  "chance": e.get("chance", 1.0), "reduced": False})
        if e["sig"] is not None and m["sig"] is not None and set(e["sig"]) != set(m["sig"]):
            m["reduced"] = True                       # copies disagree, so never a FAIL
        m["sig"] = (None if m["sig"] is None and e["sig"] is None else
                    sorted(set(m["sig"] or []) | set(e["sig"] or [])))
        m["reduced"] = m["reduced"] or e.get("reduced", False)
        m["pieces"] += e["pieces"]
        m["blocks"] += e["blocks"]
        m["first"] = m["first"] or e["first"]
        for k, v in e["names"].items():
            m["names"][k] = m["names"].get(k, 0) + v
    return into


def reachable_feature_count(zip_path, sid):
    """framework rule 15's count of feature elements the structure's pools can reach; None when the pools cannot be
    read (not a false 'no feature')."""
    try:
        import design_check as fc
        z = fc.Zip(str(zip_path))
        st = z.reg("worldgen/structure")
        s = st.get(sid) or st.get(sid.split(":", 1)[-1])
        if not isinstance(s, dict) or not isinstance(s.get("start_pool"), str):
            return 0
        return fc.reachable_features(z, s["start_pool"], z.pools(), s.get("pool_aliases"))
    except Exception:                                    # noqa: BLE001  a count, never a crash
        return None


def _short(fid: str) -> str:
    return fid.split(":", 1)[-1] if fid.startswith("minecraft:") else fid


def features_row(sid, fc: dict, reachable: int, tries=None) -> tuple:
    """FAIL: a feature chosen in the copies read placed none of its blocks over all its pieces; or jigsaws in the copies
    pointed at a feature pool often enough (tries x feature share >= NEVER_JOINED) and none of its features was ever
    placed - the jigsaw never joins (a feature element's jigsaw is named minecraft:bottom). WARN: the pools hold feature
    elements but no copy read chose one. INFO: no feature at all, or only features that cannot be told."""
    never = sorted((pool, t) for pool, t in (tries or {}).items()
                   if t["tries"] * t["p"] >= NEVER_JOINED and not any(f in fc for f in t["features"]))
    if never:
        pool, t = never[0]
        return ("FAIL", f"{sid}: {len(never)} feature pool(s) never joined - {t['tries']} jigsaw(s) point at {pool} "
                        f"({_short(t['features'][0])}), none placed; their target/orientation "
                        f"{', '.join(sorted(t['targets'])[:2])} (a feature element's jigsaw is minecraft:bottom)")
    if not fc:
        if reachable is None:
            return ("INFO", f"{sid}: no feature placed in the copies read; its pools could not be read")
        if reachable:
            return ("WARN", f"{sid}: {reachable} feature element(s) in its pools, none chosen in the copies read "
                            "(read more copies: \"copies\")")
        return ("INFO", f"{sid}: no feature in or around it")
    def judged(e):                                       # an unreduced signature and enough expected placements
        return not e.get("reduced") and e["pieces"] * e.get("chance", 1.0) >= DEAD_PIECES
    dead = sorted(f for f, e in fc.items() if e["sig"] and not e["blocks"] and judged(e))
    few = sorted(f for f, e in fc.items() if e["sig"] and not e["blocks"] and not judged(e))
    blind = sorted(f for f, e in fc.items() if not e["sig"])
    live = sorted(((f, e) for f, e in fc.items() if e["blocks"]), key=lambda t: -t[1]["blocks"])
    seen = "; ".join(f"{_short(f)} {e['blocks']} {max(e['names'], key=e['names'].get)}" for f, e in live[:4])
    tail = (f"; cannot tell: {', '.join(_short(b) for b in blind[:2])}" if blind else "")
    if dead:
        e = fc[dead[0]]
        return ("FAIL", f"{sid}: {len(dead)} feature(s) placed nothing - {_short(dead[0])} in {e['pieces']} piece(s), "
                        f"no {'/'.join(e['sig'][:3])} near them" + (f"; placed: {seen}" if seen else "") + tail)
    if few:                                              # one ground-rejected piece is not a dead feature
        e = fc[few[0]]
        why = ("its signature lost blocks to terrain, natural or shared ones" if e.get("reduced") else
               f"{e['pieces']} piece(s) x chance {e.get('chance', 1.0):.2g} < {DEAD_PIECES} expected")
        return ("WARN", f"{sid}: {_short(few[0])} placed none of {'/'.join(e['sig'][:3])} ({why}: read more copies)"
                        + (f"; placed: {seen}" if seen else "") + tail)
    if not live:
        return ("INFO", f"{sid}: {len(blind)} feature(s), none whose blocks can be told apart from terrain or the "
                        "dimension's natural features: " + ", ".join(_short(b) for b in blind[:3]))
    return ("PASS", f"{sid}: {len(live)} feature(s) placed blocks: {seen}" + tail)


# --- biomes
def pack_biomes(z) -> list:
    with zipfile.ZipFile(z) as zf:
        out = []
        for n in zf.namelist():
            m = re.fullmatch(r"data/([^/]+)/worldgen/biome/(.+)\.json", n)
            if m and m.group(1) != "minecraft":
                out.append(f"{m.group(1)}:{m.group(2)}")
    return sorted(out)


def _biome_tag(zfs, tag: str, depth=0) -> set:
    ns, _, path = tag.lstrip("#").partition(":")
    out = set()
    for zf in zfs:
        n = f"data/{ns}/tags/worldgen/biome/{path}.json"
        if n in zf.namelist():
            with contextlib.suppress(ValueError):
                for v in json.loads(zf.read(n).decode("utf-8-sig")).get("values", []):
                    v = v.get("id") if isinstance(v, dict) else v
                    if isinstance(v, str):
                        out |= _biome_tag(zfs, v, depth + 1) if v.startswith("#") and depth < 8 else {_rid(v)}
    return out


def source_biomes(gen: dict, zfs) -> set:
    bs = (gen or {}).get("biome_source") or {}
    t = str(bs.get("type", "")).split(":")[-1]
    if t == "multi_noise" and isinstance(bs.get("biomes"), list):
        return {_rid(b["biome"]) for b in bs["biomes"] if isinstance(b, dict) and isinstance(b.get("biome"), str)}
    if t == "fixed" and isinstance(bs.get("biome"), str):
        return {_rid(bs["biome"])}
    if t == "checkerboard":
        b = bs.get("biomes")
        if isinstance(b, str):
            return _biome_tag(zfs, b) if b.startswith("#") else {_rid(b)}
        return {_rid(x) for x in b or [] if isinstance(x, str)}
    return set()


def dimension_biomes(zips) -> tuple:
    """({dimension id: biomes} the server loads, {world preset id: {dimension: biomes}}) from every zip."""
    return dimension_biomes_z([zipfile.ZipFile(z) for z in zips])


def dimension_biomes_z(zfs) -> tuple:
    dims, presets = {}, {}
    for zf in zfs:
        for n in zf.namelist():
            m = re.fullmatch(r"data/([^/]+)/(dimension|worldgen/world_preset)/(.+)\.json", n)
            if not m:
                continue
            try:
                j = json.loads(zf.read(n).decode("utf-8-sig"))
            except ValueError:
                continue
            rid = f"{m.group(1)}:{m.group(3)}"
            if m.group(2) == "dimension":
                dims.setdefault(rid, set()).update(source_biomes(j.get("generator"), zfs))
            else:
                for d, v in ((j or {}).get("dimensions") or {}).items():
                    presets.setdefault(rid, {})[d] = source_biomes((v or {}).get("generator"), zfs)
    return dims, presets


def biome_at(chunk: dict, x, y, z):
    """The biome the saved chunk holds at a cell: sections[].biomes is a 4x4x4 palette per section."""
    sec = next((s for s in chunk.get("sections", []) or [] if s.get("Y") == y >> 4), None)
    bm = (sec or {}).get("biomes") or {}
    pal = bm.get("palette") or []
    if not pal:
        return None
    if len(pal) == 1 or bm.get("data") is None:
        return pal[0]
    bits = max(1, math.ceil(math.log2(len(pal))))
    per = 64 // bits
    i = (((y & 15) >> 2) << 4) | (((z & 15) >> 2) << 2) | ((x & 15) >> 2)
    word = int(bm["data"][i // per]) & 0xFFFFFFFFFFFFFFFF
    v = (word >> ((i % per) * bits)) & ((1 << bits) - 1)
    return pal[v] if v < len(pal) else None


def biome_near(chunk: dict, x, y, z, b: str):
    """judge a located biome against the saved chunk. 'exact' when locate's cell holds it.
    On 26.4 a section-bottom quart (y & 15 == 0) at a biome edge can be stored as the neighbour while the quart above
    holds the located biome (vanilla meadow does it too; pattern measured, mechanism unknown): that is 'edge', and only
    that. Anything else is 'miss'. Returns (verdict, got, note)."""
    got = biome_at(chunk, x, y, z)
    if got == b:
        return "exact", got, ""
    if got is None:
        return "miss", None, "no saved biome data at that cell"
    if (y & 15) == 0 and biome_at(chunk, x, y + 4, z) == b:
        return "edge", got, f"the cell is stored as {got}, the quart above holds {b} (26.4 edge storage)"
    return "miss", got, f"the saved chunk holds {got} there"


def biome_features(zfs, b: str) -> list:
    """The pack's own placed features the biome lists (vanilla ones prove nothing about the pack)."""
    ns, _, path = b.partition(":")
    for zf in zfs:
        n = f"data/{ns}/worldgen/biome/{path}.json"
        if n in zf.namelist():
            try:
                steps = json.loads(zf.read(n).decode("utf-8-sig")).get("features") or []
            except ValueError:
                return []
            out = []
            for st in steps:
                for f in (st if isinstance(st, list) else [st]):
                    if isinstance(f, str) and not f.startswith("#") and not _rid(f).startswith("minecraft:"):
                        out.append(_rid(f))
            return sorted(set(out))
    return []


def s_biomes(run: Run, ctx: dict, s, world_dir: Path):
    """(E-R36-1): locate every pack biome in a dimension the server loads, read the biome back from the saved
    chunk, and count the biome's own features in the 3x3 chunks around it. A planted wrong id must not be found."""
    sc = ctx.get("scope")
    ids = pack_biomes(ctx["zip"])
    if not ids:
        return run.row("biomes", "SKIP", "the pack defines no biome")
    if sc and not sc["full"] and not sc.get("biomes"):
        return run.row("biomes", "SKIP", "no biome file changed")
    zips = [ctx["zip"], *ctx["extras"]]
    dims, presets = dimension_biomes(zips)
    zfs = [zipfile.ZipFile(z) for z in zips]
    sigs = ctx.get("sigs") or Sigs(zips, ctx["mc"])
    neg = s.rcon(f"locate biome {ids[0].split(':')[0]}:dp_test_no_such_biome")
    run.log("planted wrong biome id ->", neg)
    items, spots, located, edges = [], [], [], []   # edges = biomes passed as a 26.4 edge cell

    def one(b, where, out):                                # one biome's error is one item
        dim = next((d for d in where if not d.startswith("minecraft:")), where[0])
        m = None
        for ox, oz in ORIGINS:                            # every origin before "not found"
            rep = s.rcon(in_dim(dim, f"execute positioned {ox} 64 {oz} run locate biome {b}"))
            run.log(f"locate biome {b} in {dim} from {ox},{oz} -> {rep}")
            m = FOUND.search(rep)
            if m:
                break
        if not m:
            out.append(("FAIL", f"{b}: not found in {dim} from {len(ORIGINS)} origins: {rep.strip()[:80]}"))
            return
        x, z = int(m.group(1)), int(m.group(3))
        y = int(m.group(2)) if m.group(2) != "~" else 64
        _release(s, run, ctx)
        near = _forceload(s, run, dim, x - 16, z - 16, x + 16, z + 16, ctx)
        if not _wait_full(s, world_dir, dim, near):
            _release(s, run, ctx)
            out.append(("ERROR", f"{b}: the chunks around {x} {z} in {dim} never became full"))
            return
        w = region_world(world_dir, dim)
        verdict_b, got, note_b = biome_near(w.raw_chunk(x >> 4, z >> 4) or {}, x, y, z, b)
        blocks = Blocks(w)
        box = [{"BB": [((x >> 4) - 1) * 16, -128, ((z >> 4) - 1) * 16, ((x >> 4) + 1) * 16 + 15, 447,
                       ((z >> 4) + 1) * 16 + 15]}]
        fsig = {f: (sigs.of(f) or frozenset()) - sigs.terrain(dim) for f in biome_features(zfs, b)}
        fsig = {f: g for f, g in fsig.items() if g}       # every feature, one pass, true count
        names = {}
        for _, _, _, st in blocks.cells(box, lambda st, u=frozenset().union(*fsig.values()): base_name(st) in u):
            names[base_name(st)] = names.get(base_name(st), 0) + 1
        counts = {f: sum(names.get(n, 0) for n in g) for f, g in fsig.items()}
        expected = 9 * sum(sigs.chance(f) for f in fsig)  # rare features are chance, not a finding
        located.append(b)
        _release(s, run, ctx)
        spots.append(f"{b}: /execute in {dim} run tp @s {x} {y} {z}")
        if verdict_b == "miss":
            out.append(("FAIL", f"{b}: locate says {x} {y} {z} in {dim}, but {note_b}"))
            return
        if verdict_b == "edge":
            edges.append(b)
        seen = sum(1 for v in counts.values() if v)
        feat = (f"; {seen} of {len(counts)} of its own features left blocks" if counts else "")
        verdict = "WARN" if counts and not seen and expected >= NEVER_JOINED else "PASS"
        feat += f"; at an edge: {note_b}" if verdict_b == "edge" else ""
        out.append((verdict, f"{b} at {x} {y} {z} in {dim}{feat}" + (
            " - none of its own features generated in the 3x3 chunks around it" if verdict == "WARN" else
            f" (its features are rare here: {expected:.1f} expected in 9 chunks, not judged)"
            if counts and not seen else "")))
    for b in ids:
        where = sorted(d for d in dims if b in dims[d])
        if not where:
            pre = sorted(p for p, dd in presets.items() if any(b in v for v in dd.values()))
            items.append(("WARN", f"{b}: in no dimension the server loads" + (
                f" (only world preset {pre[0]})" if pre else " (no dimension or world preset lists it)")))
            continue
        try:
            one(b, where, items)
        except Exception as e:                            # noqa: BLE001  a slow locate (60 s RCON) or a torn read
            run.log(traceback.format_exc())
            with contextlib.suppress(Exception):
                _release(s, run, ctx)
            items.append(("ERROR", f"{b}: {type(e).__name__}: {str(e)[:100]}"))
    if FOUND.search(neg):
        items.append(("ERROR", "the planted wrong biome id was 'found': the locate parser cannot fail"))
    rank = ["PASS", "INFO", "WARN", "SKIP", "NOTRUN", "FAIL", "ERROR"]
    worst = max((v for v, _ in items), key=rank.index)
    first = next(t for v, t in items if v == worst)
    n_ok = sum(1 for v, _ in items if v == "PASS")
    head = (f"{n_ok} of {len(ids)} biome(s) located and read back clean ({len(located)} located)"
            if len(located) != n_ok else f"{n_ok} of {len(ids)} biome(s) located and read back") + (
            f" (edge {len(edges)} of {len(located)}: locate's cell stored as the neighbour, the quart above holds it)"
            if edges else "") + ("" if worst == "PASS" else "; ")
    run.row("biomes", worst, head + ("" if worst == "PASS" else first), items=items, spots=spots)
    ctx.setdefault("tp_spots", []).extend(spots)


def run_check(s, c: dict, subs: dict) -> tuple[bool, str]:
    cmd = c["cmd"].format(**subs)
    deadline = time.time() + float(c.get("within_s", 0))
    while True:
        rep = s.rcon(cmd)
        if re.search(c["expect"], rep):
            return True, rep
        if time.time() >= deadline:
            return False, rep
        time.sleep(1)


def s_probes(run: Run, ctx: dict, s):
    probes, sc = ctx["cfg"].get("probes") or [], ctx.get("scope")
    if not probes:
        return run.row("probes", "SKIP", "no probes declared")
    if sc and not sc["full"] and not sc["probes"]:
        return run.row("probes", "SKIP", "no function, loot or trial file changed")
    failed, passed = [], 0
    for i, p in enumerate(probes):
        x, y, z = p.get("at") or [-20000 - 512 * i, 100, -20000]
        subs = {"x": x, "y": y, "z": z}
        s.rcon(f"forceload add {x - 32} {z - 32} {x + 32} {z + 32}")
        for cmd in p.get("setup", []):
            run.log(f"[{p['name']}] setup {cmd.format(**subs)} -> {s.rcon(cmd.format(**subs))}")
        results = [run_check(s, c, subs) for c in p["checks"]]
        for c, (ok, rep) in zip(p["checks"], results):
            run.log(f"[{p['name']}] check {c['cmd'].format(**subs)} /{c['expect']}/ -> {ok}: {rep}")
        for cmd in p.get("teardown", []):
            run.log(f"[{p['name']}] teardown -> {s.rcon(cmd.format(**subs))}")
        if p.get("negative"):
            # a negative passes only when its reads WORKED and did not match
            errs = [rep for c, (ok, rep) in zip(p["checks"], results) if read_failed(rep, c)]
            if errs:
                failed.append((p["name"], f"its read failed, so it proves nothing: {errs[0][:90]}"))
            elif all(ok for ok, _ in results):
                failed.append((p["name"], "every check matched, so this negative cannot fail"))
            else:
                passed += 1
        elif all(ok for ok, _ in results):
            passed += 1
        else:
            failed.append((p["name"], next(rep for ok, rep in results if not ok)[:110]))
    if failed:
        return run.row("probes", "FAIL", f"{len(failed)} of {len(probes)} failed, first {failed[0][0]}: "
                       f"{failed[0][1]}", failed=failed)
    run.row("probes", "PASS", f"{passed} of {len(probes)} as expected "
            f"({sum(1 for p in probes if p.get('negative'))} negative)")


def s_load(run: Run, ctx: dict, s, test_server):
    errs = test_server.load_errors(s.log())
    listing = s.rcon("datapack list enabled")
    run.log("datapack list enabled ->", listing)
    missing = [z.name for z in [ctx["zip"], *ctx["extras"]] if z.name not in listing]
    if errs:
        return run.row("load", "FAIL", f"{len(errs)} ERROR/WARN log line(s), first: {errs[0][-150:]}", errors=errs)
    if missing:
        return run.row("load", "FAIL", f"booted but not enabled: {', '.join(missing)}")
    run.row("load", "PASS", f"booted, 0 ERROR/WARN lines, {1 + len(ctx['extras'])} pack(s) enabled at creation")


def s_notbuilt(run: Run, ctx: dict):
    """Catalogue scenarios the pack's build types call for that the runner does not have yet: one MANUAL row, so
    nothing reads as tested that was not."""
    need = sorted({s for t in ctx["cfg"]["build_types"] for s in CATALOGUE.get(t, [])})
    if not need:
        return run.row("notbuilt", "PASS", "every catalogue scenario for these build types is built")
    run.row("notbuilt", "MANUAL", f"not built yet, look in game: {', '.join(need)}", needed=need)


def s_manual(run: Run, ctx: dict):
    items = list(ctx["cfg"].get("manual") or [])
    spots = ctx.get("tp_spots") or []
    if not items and not spots:
        return run.row("manual", "SKIP", "no checks by a person declared and no copy read")
    run.row("manual", "MANUAL", f"checks by a person pending: {len(items)} declared"
            + (f"; copies to visit: {spots[0]}" + (f" (+{len(spots) - 1})" if len(spots) > 1 else "") if spots else ""),
            items=items, spots=spots)


# ---------------------------------------------------------------------------------------------------------- install
def lock_held(save: Path) -> bool:
    lk = save / "session.lock"
    if not lk.exists():
        return False
    try:
        with open(lk, "rb") as f:
            f.read(1)
        return False
    except OSError:
        return True


def s_install(run: Run, ctx: dict):
    """Swap the zip into the pack's ONE test world."""
    ins = ctx["cfg"].get("install") or {}
    if not ins.get("world") or not ins.get("replace"):
        return run.row("install", "SKIP", "no \"install\": {\"world\", \"replace\"} - ask the user which world is this "
                                         "pack's one test world")
    saves = _config.path("saves")
    if saves is None:
        return run.row("install", "FAIL", f"no saves folder; {_config.how('saves')}")
    save = saves / ins["world"]
    dp = save / "datapacks"
    if not dp.is_dir():
        return run.row("install", "FAIL", f"no world {ins['world']!r} in the saves folder (dp_test never creates one)")
    if lock_held(save):
        return run.row("install", "FAIL", f"Minecraft has {ins['world']!r} open (session.lock held); nothing touched")
    keep = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "packsmith_dp_test" / "removed_from_save" / \
        ctx["cfg"]["pack"] / time.strftime("%Y%m%d-%H%M%S")
    removed = []
    for pat in ins["replace"]:
        for f in sorted(dp.glob(pat)):
            if f.is_file():
                keep.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, keep / f.name)
                removed.append(f.name)
                f.unlink()
    shutil.copy2(ctx["zip"], dp / ctx["zip"].name)
    if sha(dp / ctx["zip"].name) != ctx["sha"]:
        return run.row("install", "FAIL", "the copy in the save does not match the zip's sha256")
    run.row("install", "PASS", f"{ins['world']}: removed {len(removed)} ({', '.join(removed[:3])}), added "
            f"{ctx['zip'].name}", removed=removed)


# ---------------------------------------------------------------------------------------------------------- driver
def _lock(f, take: bool) -> None:
    """Take or drop the one-byte lock without waiting (OSError when another process holds it)."""
    try:
        import msvcrt
    except ImportError:
        import fcntl
        fcntl.flock(f, (fcntl.LOCK_EX | fcntl.LOCK_NB) if take else fcntl.LOCK_UN)
        return
    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK if take else msvcrt.LK_UNLCK, 1)


@contextlib.contextmanager
def server_lock(run: Run, wait_s=1200):
    f = open(Path(tempfile.gettempdir()) / "packsmith_dp_test_server.lock", "a+b")
    t0 = time.time()
    while True:
        try:
            f.seek(0)
            _lock(f, True)
            break
        except OSError:
            if time.time() - t0 > wait_s:
                f.close()
                yield False
                return
            time.sleep(5)
    try:
        yield True
    finally:
        with contextlib.suppress(OSError):
            f.seek(0)
            _lock(f, False)
        f.close()


def guarded(run, name, fn, *a):
    try:
        fn(run, *a)
    except Exception as e:
        run.log(traceback.format_exc())
        run.row(name, "ERROR", f"{type(e).__name__}: {str(e)[:150]}")


def base_key(z: Path, extras) -> dict:
    return {"zip": sha(z), "extras": {e.name: sha(e) for e in extras}}


def cmd_run(a) -> int:
    test = Path(a.test).resolve()
    try:
        cfg = load_test(test)
        pack_dir = (Path(a.pack_dir).resolve() if a.pack_dir else
                    test.parent.parent if test.parent.name == "tests" else test.parent)
        z = resolve_zip(pack_dir, cfg["zip"])
        prev = resolve_zip(pack_dir, cfg["previous_zip"], "previous_zip") if cfg.get("previous_zip") else None
        extras = [resolve_zip(pack_dir, e, "extra_zips") for e in cfg.get("extra_zips") or []]
        check_dimensions(cfg, [z, *extras])
    except BadFile as e:
        print(f"dp_test: {e}")
        return 2
    level = a.level
    last = last_dir() / cfg["pack"]
    base, why_full = None, None
    if a.base:
        base = Path(a.base).resolve()
    elif (last / "base.zip").is_file():
        base = last / "base.zip"
    elif prev:
        base = prev
    if level == "round":
        if not base or not base.is_file():
            print("dp_test: a round needs a base to diff against and has none: pass --base OLD.zip, or run --level "
                  "full once (a run that passes everything keeps its zip as the next base)")
            return 2
        # the dependency hashes are known only for the kept base; for any other base, or a base
        # without the record, dependencies count as changed (no record is never read as "unchanged", )
        keyed = None
        if base == last / "base.zip":
            with contextlib.suppress(OSError, ValueError):
                keyed = json.loads((last / "base.json").read_text(encoding="utf-8"))
        if extras and (keyed is None or keyed.get("extras") != {e.name: sha(e) for e in extras}):
            why_full = "a dependency zip changed since the base, or the base has no record of them"
    keep = Path(a.keep_world).resolve() if getattr(a, "keep_world", None) else None
    if keep and keep.exists() and not keep.is_dir():   # DIR is a parent; each run gets its own child
        print(f"dp_test: --keep-world {keep} is a file, not a folder; nothing ran")
        return 2
    if keep and any((p / ".git").exists() for p in (keep, *keep.parents)):   # 12 MB + zips
        print(f"dp_test: --keep-world {keep} is inside a git tree; keep worlds outside any repo; nothing ran")
        return 2
    scratch = Path(a.scratch) if a.scratch else Path(tempfile.mkdtemp(prefix=f"dp_test_{cfg['pack']}_"))
    scratch.mkdir(parents=True, exist_ok=True)
    run = Run(scratch)
    ns = (cfg.get("structures") or [{"id": "packsmith:x"}])[0]["id"].split(":")[0]
    ctx = {"cfg": cfg, "zip": z, "sha": sha(z), "pack_dir": pack_dir, "mc": cfg.get("mc", DEFAULT_MC), "base": base,
           "extras": extras, "ns": ns, "level": level, "scope": None, "published": prev, "test_path": test}
    t0 = time.time()
    served = None                                      # the world folder of the server that ran, if any
    booted = False                                     # a server was started (even if it died)
    if level == "round" and base:
        try:
            sc = change_scope(z, base)
        except (OSError, zipfile.BadZipFile, ValueError, KeyError) as e:   # a corrupt base
            sc = {"files": ["?"], "structures": True, "probes": True, "full": True, "unmapped": [],
                  "templates": set(), "diff": {"changed": [], "added": [], "removed": [], "dropped_tag_entries": {}}}
            why_full = f"the base could not be read ({type(e).__name__})"
        if why_full or sc["full"]:
            sc["full"] = True
            why_full = why_full or f"unmapped change(s): {', '.join(sc['unmapped'][:3])}"
        ctx["scope"] = sc
        run.row("scope", "INFO", f"{len(sc['files'])} changed file(s) vs {base.name}: "
                + ("FULL - " + why_full if sc["full"] else
                   f"structures {'yes' if sc['structures'] else 'no'}, probes {'yes' if sc['probes'] else 'no'}"))
    names = list(LEVELS[level])
    for sk in cfg.get("skip") or []:
        if sk["scenario"] in names:
            names.remove(sk["scenario"])
            run.row("skipped", "SKIP", f"{sk['scenario']}: {sk['why']}")
    ctx["names"] = names
    run.log(f"dp_test {cfg['pack']} {z} sha256 {ctx['sha']} level {level} scenarios {names}")
    # the nothing-changed shortcut only when no full run is forced, and MCDDD still runs
    if level == "round" and ctx["scope"] and not ctx["scope"]["files"] and not ctx["scope"]["full"]:
        run.row("diff", "WARN", f"nothing changed vs {base.name}: was the zip rebuilt after the edit?")
        names = ctx["names"] = ["static"]
    for n in names:                                    # MCDDD first; then the static release checks
        if n in ("static", "presets", "zip", "leak", "design", "jigsaw", "diff"):
            guarded(run, n, globals()["s_" + n], ctx)
            if n == "static" and run.rows[-1]["verdict"] not in ("PASS", "WARN", "SKIP"):
                ctx["static_failed"] = True            # an MCDDD crash also stops the server
    world_names = [n for n in names if n in WORLD or n in ("load", "probes", "biomes")]   # biomes
    if world_names and ctx.get("static_failed"):
        for n in world_names:
            run.row(n, "SKIP", "the static check failed: no server until they are fixed", blocks_base=True)
    elif world_names:
        import test_server
        with server_lock(run) as got:
            if not got:
                for n in world_names:
                    run.row(n, "SKIP", "another dp_test run held the server for 20 min; run again later",
                            blocks_base=True)
            else:
                test_server.isolate("packsmith_dp_test_server_")
                booted = True
                try:
                    with test_server.boot(z, timeout=600, structures=True, extra_zips=extras) as s:
                        world = served = test_server.RUN / "world"
                        if "load" in names:
                            guarded(run, "load", s_load, ctx, s, test_server)
                        if any(n in WORLD for n in names):
                            try:
                                s_world(run, ctx, s, world)
                            except Exception as e:
                                run.log(traceback.format_exc())
                                for n in WORLD:
                                    if not any(r["scenario"] == n for r in run.rows):
                                        run.row(n, "ERROR", f"{type(e).__name__}: {str(e)[:140]}")
                        if "biomes" in names:
                            guarded(run, "biomes", s_biomes, ctx, s, world)
                        if "probes" in names:
                            guarded(run, "probes", s_probes, ctx, s)
                        run.log("server log tail:\n" + s.log()[-6000:])
                except Exception as e:
                    run.log(traceback.format_exc())
                    msg = str(e)
                    errs = test_server.load_errors(msg) if msg.startswith("server exited early") else []
                    for n in world_names:
                        if any(r["scenario"] == n for r in run.rows):
                            continue
                        if n != "load":
                            run.row(n, "SKIP", "the server did not boot", blocks_base=True)
                        elif errs:
                            run.row(n, "FAIL", f"the server refused the pack at boot, first error: {errs[0][-150:]}")
                        else:
                            run.row(n, "ERROR", f"server did not boot: {msg.splitlines()[0][:140]}")
    # after boot() exited: the server was sent 'stop' (killed after 90 s if it did not stop; then the last save-all)
    kept = keep_world(run, served, keep, cfg["pack"], booted) if keep else None
    for n in ("notbuilt", "manual"):
        if n in names:
            guarded(run, n, globals()["s_" + n], ctx)
    if a.install:
        guarded(run, "install", s_install, ctx)
    order = {n: i for i, n in enumerate(["scope", "skipped"] + ORDER)}
    run.rows.sort(key=lambda r: order.get(r["scenario"], 99))
    head = (f"dp_test {cfg['pack']} [{level}] {z.name} sha256 {ctx['sha'][:12]} in {time.time() - t0:.0f}s")
    view = viewer_lines(z)
    lines = summary_lines(head, run.rows, reserve=(2 if keep else 1) + len(view))
    lines.append(verdict_line(run.rows, level))
    code = exit_code(run.rows, level)
    advanced = base_may_advance(run.rows) and level in ("round", "full", "release")
    why_not = "not everything in scope ran and passed"
    if advanced:                                       # atomic: a temp file, then os.replace
        try:
            # only the zip that was TESTED becomes the base - a pack session may rebuild it mid-run
            if sha(z) != ctx["sha"]:
                raise OSError("the zip changed during the run")
            last.mkdir(parents=True, exist_ok=True)
            tmp = last / "base.zip.tmp"
            shutil.copy2(z, tmp)
            if sha(tmp) != ctx["sha"]:
                raise OSError("the zip changed while it was copied")
            os.replace(tmp, last / "base.zip")
            (last / "base.json.tmp").write_text(json.dumps(base_key(z, extras)), encoding="utf-8")
            os.replace(last / "base.json.tmp", last / "base.json")
        except OSError as e:
            advanced, why_not = False, f"{z.name} was rebuilt or moved during the run ({str(e)[:60]})"
    lines.append("base for the next round: " + ("this zip" if advanced else f"unchanged ({why_not})"))
    if keep:
        lines.append(kept["line"])
    lines += view
    report = {"pack": cfg["pack"], "zip": z.name, "sha256": ctx["sha"], "level": level, "scenarios": names,
              "seconds": round(time.time() - t0), "rows": run.rows, "exit": code, "base_advanced": advanced}
    if keep:
        report["kept_world"] = {k: v for k, v in kept.items() if k not in ("line", "real")}
    (scratch / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str),
                                         encoding="utf-8")
    (scratch / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    keep_last(last, report, lines)
    if a.evidence:
        ev = Path(a.evidence)
        ev.mkdir(parents=True, exist_ok=True)
        for f in ("report.json", "summary.txt"):
            shutil.copy2(scratch / f, ev / f)
    run.close()
    print("\n".join(lines))
    print(f"details: {scratch / 'report.json'} and {scratch / 'run.log'}")
    if keep and kept.get("real"):
        print(f"kept world: {kept['real']}")
    return code


def keep_last(last: Path, report: dict, lines: list) -> bool:
    """the last result of each level outlives its scratch - one file per level, so a
    round never hides the release run, replaced atomically. A failure is one printed line, leaves
    no temp file, and never changes the run's exit code."""
    tmp = None
    try:
        last.mkdir(parents=True, exist_ok=True)
        tmp = last / f"last_run_{report.get('level', 'unknown')}.json.{os.getpid()}.tmp"
        tmp.write_text(json.dumps({**report, "summary": lines}, indent=1, ensure_ascii=False, default=str),
                       encoding="utf-8")
        dest = last / f"last_run_{report.get('level', 'unknown')}.json"
        try:
            os.replace(tmp, dest)
        except OSError:
            time.sleep(0.5)                 # a reader holding the file open (Windows)
            try:
                os.replace(tmp, dest)
            except OSError:
                try:
                    dest.unlink(missing_ok=True)    # an older result must not stand in for this run
                except OSError:
                    pass
                raise
        return True
    except OSError as e:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        print(f"dp_test: last result not kept ({str(e).replace(str(Path.home()), '~')[:80]})")
        return False


def keep_world(run: Run, src, parent: Path, pack: str, booted: bool = True) -> dict:
    """copy the stopped server's world folder (region, dimensions, data, level.dat) into a NEW child of
    parent, dp_test_<pack>_<time> (capture_readback the earlier version's convention: two runs never merge), so a FAIL row can be read
    back. The world is the state after the self-test removed its planted cells. Never changes a verdict or the exit
    code: a failure is logged, printed, and its partial copy removed. Paths in the result are home-redacted ('~',
    like every row); the real path is in 'real' for stdout only."""
    home = str(Path.home())
    if src is None or not Path(src).is_dir():
        return {"path": None, "line": "world not kept: " + ("the server did not boot" if booted else "no server ran")}
    dest = parent / f"dp_test_{re.sub(r'[^A-Za-z0-9_.-]', '_', pack)}_{time.strftime('%Y%m%d_%H%M%S')}"
    shown = str(dest).replace(home, "~")
    try:
        parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("session.lock"))   # fails if dest exists
        files = [f for f in dest.rglob("*") if f.is_file()]
        mb = sum(f.stat().st_size for f in files) / 1e6
    except Exception as e:                               # best-effort, never a crash
        run.log("keep-world failed:\n" + traceback.format_exc())
        if not isinstance(e, FileExistsError):
            shutil.rmtree(dest, ignore_errors=True)      # no partial world under a NOT kept line
        err = str(e).replace(home, "~").replace(home.replace("\\", "\\\\"), "~")   # shutil.Error holds reprs
        return {"path": shown, "error": err[:300],
                "line": f"world NOT kept: copy to {shown} failed ({type(e).__name__}: {err[:80]})"}
    run.log(f"world kept: {src} -> {dest} ({len(files)} files, {mb:.1f} MB)")
    return {"path": shown, "real": str(dest), "files": len(files), "mb": round(mb, 1),
            "line": f"world kept: {shown} ({len(files)} files, {mb:.1f} MB)"}


# ---------------------------------------------------------------------------------------------------------- init
def draft(zip_path: Path, pack: str) -> dict:
    import pack_facts as W
    p = W.Pack([str(zip_path)])
    sts = W.structures(p)
    fns = W.scan_functions(p, W.functions(p))
    probes = []
    for fid, f in sorted(fns.items()):
        for sm in f.get("summon", []):
            hp = sm.get("health") or (sm.get("attributes") or {}).get("max_health")
            if not (hp and float(hp) >= 100 and sm.get("tags")):
                continue
            tag, hp, nm = sm["tags"][0], float(hp), sm.get("name") or fid
            sel = f"@e[tag={tag},limit=1]"
            setup = [f"execute positioned {{x}} {{y}} {{z}} run function {fid}"]
            probes.append({"name": f"summon {nm}", "setup": setup,
                           "checks": [{"cmd": f"execute if entity {sel}", "expect": "Test passed", "within_s": 10},
                                      {"cmd": f"data get entity {sel} Health",
                                       "expect": rf"has the following entity data: {hp:g}(\.0)?f"}],
                           "teardown": [f"kill @e[tag={tag}]"]})
            probes.append({"name": f"NEGATIVE: {nm} health is not {hp + 1:g}", "negative": True, "setup": setup,
                           "checks": [{"cmd": f"data get entity {sel} Health", "within_s": 5,
                                       "expect": rf"has the following entity data: {hp + 1:g}(\.0)?f"}],
                           "teardown": [f"kill @e[tag={tag}]"]})

    def dim(b):
        names = {x.lstrip("#").split(":")[-1].split("/")[-1] for x in (b if isinstance(b, list) else [b]) if x}
        if names and names <= NETHER:
            return "minecraft:the_nether"
        if names and names <= THE_END:
            return "minecraft:the_end"
        return "minecraft:overworld"

    stem = re.split(r"[_-]\d", zip_path.stem, maxsplit=1)[0]
    return {
        "_doc": "dp_test file. Check every value, then DELETE \"_draft\". Rules: packsmith "
                "references/test_rulebook.md; scenarios: references/build_scenarios.md; shape: "
                "references/dp_test_template.json.",
        "_draft": True,
        "pack": pack,
        "zip": (f"dist/{zip_path.parent.name}/{zip_path.name}" if zip_path.parent.parent.name == "dist"
                else "dist/" + zip_path.name),
        "previous_zip": None,
        "previous_zip_sha1": None,
        "first_release": None,
        "mc": DEFAULT_MC,
        "build_types": ["SET ME: castle, dungeon, village, house, ship, station, tower, underground, nether, end, "
                        "fort, temple"],
        "structures": [{"id": sid, "dimension": dim(st.get("biomes") or [])} for sid, st in sorted(sts.items())],
        "probes": probes,
        "manual": [],
        "install": {"world": None, "replace": [stem + "*.zip"]},
    }


def cmd_init(a) -> int:
    pack_dir = Path(a.pack_dir).resolve()
    out = Path(a.out).resolve() if a.out else pack_dir / "tests" / "dp_test.json"
    if out.exists():
        print(f"dp_test: {out} exists; init never overwrites (edit it, or delete it first)")
        return 2
    z = Path(a.zip).resolve() if a.zip else None
    if not z:
        cands = [c for c in sorted([*pack_dir.glob("dist/*.zip"), *pack_dir.glob("dist/*/*.zip")],
                                   key=lambda p: p.stat().st_mtime)
                 if "resource" not in c.name.lower() and "_rp" not in c.name.lower()]
        if not cands:
            print(f"dp_test: no dist/*.zip in {pack_dir}; pass --zip")
            return 2
        z = cands[-1]
    d = draft(z, pack_dir.name)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"dp_test: drafted {out} from {z.name}: {len(d['structures'])} structure(s), {len(d['probes'])} probe(s). "
          f"Set build_types, check it, delete \"_draft\".")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init")
    i.add_argument("pack_dir")
    i.add_argument("--zip")
    i.add_argument("--out")
    r = sub.add_parser("run")
    r.add_argument("test")
    r.add_argument("--level", choices=tuple(LEVELS), default="round")
    r.add_argument("--base")
    r.add_argument("--pack-dir")
    r.add_argument("--scratch")
    r.add_argument("--install", action="store_true")
    r.add_argument("--evidence")
    r.add_argument("--keep-world", metavar="DIR", help="copy the test server's world into a new DIR/dp_test_<pack>_<time> "
                                                       "after it stops; DIR outside any git tree")
    a = ap.parse_args(argv)
    if a.cmd == "init":
        return cmd_init(a)
    try:
        return cmd_run(a)
    except Exception as e:      # a crash still leaves a summary, and exits 3 (not "a FAIL")
        tb = traceback.format_exc()
        line = f"ERROR  dp_test   crashed: {type(e).__name__}: {str(e)[:150]}".replace(str(Path.home()), "~")
        if a.scratch:
            with contextlib.suppress(OSError):
                Path(a.scratch).mkdir(parents=True, exist_ok=True)
                (Path(a.scratch) / "summary.txt").write_text(line + "\n", encoding="utf-8")
                (Path(a.scratch) / "run.log").open("a", encoding="utf-8").write(tb)
        print(line)
        return 3


if __name__ == "__main__":
    sys.exit(main())
