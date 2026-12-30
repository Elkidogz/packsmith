"""Score a pack's building templates against the architecture rubric (references/architecture_rubric.json).

    python -I -X utf8 rubric_score.py PACK_DIR_OR_ZIP [--only TEXT] [--top N] [--json OUT] [--gate] [--colours FILE]

The scorer is vendor/vt_rubric.py (18 rules, score = satisfied weight /
applicable weight * 100, pass 85). This reads each data/*/structure/**/*.nbt one at a time, skips pieces that are not
whole buildings (a whole word of the path after structure/ is one of SKIP_WORDS: road, path, street, lane, decor,
farm, well, pier, dock, ship, boat, footing, support, plaza, tree, feature, bush, rock, roof, facade, puzzle, room,
corridor, maze, interior - words, not letters inside a word, so mushroom_house, dwelling and boathouse are scored), and
hands the scorer the voxel model it expects: the template's y 0 as the floor row, the walls found by the scorer from
the body rows, the roof row above the highest layer that still closes half the walls, roofed when half the walls'
bounding box is covered above it.

APPROXIMATE on a raw template, a REPORT (exit 0) unless --gate:
- no processors and no generator metadata, so TEX rules see the template's own blocks only;
- DEPTH_03 (grounding) cannot be measured without the ground under the piece: it is N/A here, its weight dropped;
- it reads a template a little differently from a build-time scorer. Use it to find a pack's weakest templates and judge
  them by eye in a render; a pack's own build-time scorer, where it has one, is the score of record.

Exit: 0 report written; 1 --gate and a template under the pass line or unreadable; 2 refused (no input, no rubric,
no templates read, nothing scored).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "vendor"))

import numpy as np  # noqa: E402

import vt_rubric as R  # noqa: E402
from anvil import nbt  # noqa: E402

TAG = "[rubric_score]"
R.RUBRIC_PATH = HERE.parent / "references" / "architecture_rubric.json"
import _config  # noqa: E402
DEFAULT_COLOURS = _config.path("block_colours")
SKIP_WORDS = {"road", "path", "street", "lane", "decor", "farm", "well", "pier", "dock", "ship", "boat", "footing",
              "support", "plaza", "tree", "feature", "bush", "rock", "roof", "facade",       # parts, not buildings
              "puzzle", "room", "corridor", "maze", "interior"}                              # pieces inside one
NA_HERE = {"DEPTH_03": "grounding needs the ground under the piece; a raw template has none"}


def templates(src: Path):
    """(path inside the pack, raw .nbt bytes) for every structure template, one at a time."""
    if src.is_file() and src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as z:
            for n in sorted(z.namelist()):
                m = n.replace("\\", "/")
                if m.startswith("data/") and "/structure/" in m and m.lower().endswith(".nbt"):
                    yield m, z.read(n)
        return
    root = src / "src" if (src / "src" / "data").is_dir() else src
    for p in sorted((root / "data").glob("*/structure/**/*.nbt")):
        yield p.relative_to(root).as_posix(), p.read_bytes()


def skipped(name: str) -> str | None:
    """The skip word that names this piece, as a whole word of any path segment after structure/ (plural s too)."""
    tail = name.rsplit("/structure/", 1)[-1].rsplit(".", 1)[0].lower()
    for tok in re.split(r"[^a-z]+", tail):
        if tok in SKIP_WORDS:
            return tok
        if tok.endswith("s") and tok[:-1] in SKIP_WORDS:
            return tok[:-1]
    return None


def voxels(raw: bytes):
    """(M int array X*Y*Z of palette ids: 0 omitted, 1 air, 2+ palette entries), entries list for Tables."""
    _n, root = nbt.load(raw)
    t = nbt.to_py(root)
    sx, sy, sz = (int(v) for v in t["size"])
    pal = t.get("palette") or (t.get("palettes") or [[]])[0]
    entries = [None, None]
    for p in pal:
        n = p.get("Name") or p.get("id") or "minecraft:air"                  # both spellings occur (seen in one pack)
        entries.append((n if ":" in n else "minecraft:" + n,
                        sorted((p.get("Properties") or p.get("properties") or {}).items())))
    M = np.zeros((sx, sy, sz), np.int32)                       # structure_void / not stored = omitted
    for b in t.get("blocks", []):
        x, y, z = (int(v) for v in b["pos"])
        st = int(b["state"])
        if not (0 <= x < sx and 0 <= y < sy and 0 <= z < sz) or not 0 <= st < len(pal):
            raise ValueError(f"block {x},{y},{z} state {st} outside size {sx}x{sy}x{sz} / palette {len(pal)}")
        M[x, y, z] = st + 2
    return M, entries


def to_subject(stem: str, M, T):
    """The template's y 0 is its floor; roof row above the walls; None when the piece is not a building."""
    X, Y, Z = M.shape
    if min(X, Z) < 3 or Y < 4:
        return None, "smaller than 3x4x3"
    solid = ~T.empty[M]
    if not solid.any():
        return None, "empty"
    # the scorer's floor row is y 1 (FL), walking y 2 (WALK); measured against one pack's build-time scores, taking the
    # template's y 0 as the floor fit best (calibration file)
    M = np.concatenate([np.zeros((X, 1, Z), M.dtype), M], axis=1)
    X, Y, Z = M.shape
    solid = ~T.empty[M]
    occ = np.zeros((X, Z), bool)
    for y in range(2, min(Y, 5)):
        occ |= T.full[M[:, y, :]] | T.glass[M[:, y, :]] | T.door[M[:, y, :]]
    if not occ.any():
        return None, "no walls at body height"
    per = R.perimeter(occ)
    inner = occ & ~per
    wallish = (T.full[M] & ~T.stair[M] & ~T.slab[M]) | T.glass[M] | T.door[M]
    wtop = 2                       # the highest layer that still closes half the walls and leaves the inside open
    for y in range(2, Y):          # (a layer of stairs or slabs, or one covering the inside, is roof, not wall)
        if np.mean(wallish[:, y, :][per]) >= 0.5 and (not inner.any() or np.mean(solid[:, y, :][inner]) < 0.5):
            wtop = y
    yb = wtop + 1
    xs, zs = np.nonzero(occ)
    box = np.zeros((X, Z), bool)
    box[xs.min():xs.max() + 1, zs.min():zs.max() + 1] = True  # the walls' bounding box
    above = solid[:, yb:, :].any(axis=1) if yb < Y else np.zeros((X, Z), bool)
    roofed = bool(above[box].mean() >= 0.5)
    foot = np.ones((X, Z), bool)                               # the scorer derives the walls from the body rows
    return R.Subject("pack", stem, "building", M, foot, yb, roofed, [], {0: []}), None


def score_one(name: str, raw: bytes, rules):
    """(record, None) or (None, skip reason). The scorer is given the file stem, never the path: it reads kind words
    (keep, tower, silo...) in the name, and a namespace or folder must not exempt a piece."""
    M, entries = voxels(raw)
    T = R.Tables(entries)
    stem = name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    s, why = to_subject(stem, M, T)
    if s is None:
        return None, why
    res = R.score_subject(s, T, rules)
    for rid, why_na in NA_HERE.items():
        res[rid] = ("na", {"why": why_na})
    sc = R.total(res, rules)
    failed = sorted((r for r, (st, _d) in res.items() if st == "fail"), key=lambda r: -rules[r]["weight"])
    return {"template": name, "score": round(sc, 1), "roofed": s.roofed, "failed": failed,
            "rules": {r: {"status": st, "detail": d} for r, (st, d) in res.items()}}, None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("src")
    ap.add_argument("--only", help="score only templates whose path contains this text (case-insensitive)")
    ap.add_argument("--top", type=int, default=25, help="list this many of the lowest scores (default 25; 0 = all)")
    ap.add_argument("--json", help="write the full report here")
    ap.add_argument("--gate", action="store_true", help="exit 1 when a scored template is under the pass line or unreadable")
    ap.add_argument("--colours", type=Path, default=DEFAULT_COLOURS, help="block colour table (block lightness); default the block_colours setting")
    a = ap.parse_args(argv)
    src = Path(a.src)
    if not src.exists():
        print(f"{TAG} REFUSED: {src} does not exist")
        return 2
    if not R.RUBRIC_PATH.is_file():
        print(f"{TAG} REFUSED: the rubric is missing ({R.RUBRIC_PATH.name} in references/)")
        return 2
    R.COLOUR_LIB = a.colours
    R._COLOURS = None
    if not R.colours():
        print(f"{TAG} WARNING: no usable block colour table ({a.colours}); the lightness rules (PROP_03, "
              "ROOF_02, TEX_*) use L* 50 for every block, so those scores are not meaningful")
    rules, thr = R.load_rubric(R.RUBRIC_PATH)
    recs, skips, bad, read = [], {}, [], 0
    only = a.only.lower() if a.only else None
    for name, raw in templates(src):
        read += 1
        if only and only not in name.lower():
            continue
        w = skipped(name)
        if w:
            skips.setdefault(f"not a building ({w})", []).append(name)
            continue
        try:
            rec, why = score_one(name, raw, rules)
        except Exception as e:                                 # noqa: BLE001  one bad file never stops the report
            bad.append((name, f"{type(e).__name__}: {e}"[:160]))
            continue
        if rec is None:
            skips.setdefault(why, []).append(name)
        else:
            recs.append(rec)
    if read == 0:
        print(f"{TAG} REFUSED: no structure templates in {src.name}")
        return 2
    nskip = sum(len(v) for v in skips.values())
    print(f"{TAG} {src.name}: {len(recs)} building template(s) scored, {nskip} skipped, {len(bad)} unreadable, "
          f"pass {thr} ({'GATE' if a.gate else 'REPORT'}; approximate, see the docstring)")
    if not recs:
        print(f"{TAG} REFUSED: nothing scored" + (f" (--only {a.only} matched no building)" if only else
                                                  " (every template was skipped or unreadable)"))
        for why, ns in sorted(skips.items(), key=lambda kv: -len(kv[1])):
            print(f"  skipped {len(ns):5d}  {why}")
        return 2
    mean = float(np.mean([r["score"] for r in recs]))
    below = [r for r in recs if r["score"] < thr]
    print(f"{TAG} mean {mean:.1f}; {len(below)}/{len(recs)} under {thr}")
    for why, ns in sorted(skips.items(), key=lambda kv: -len(kv[1])):
        print(f"  skipped {len(ns):5d}  {why}  e.g. {ns[0]}")
    for n, why in bad:
        print(f"  UNREADABLE {n}: {why}")
    low = sorted(recs, key=lambda r: (r["score"], r["template"]))
    shown = low if a.top == 0 else low[:a.top]
    print(f"{TAG} lowest {len(shown)} of {len(recs)}:")
    for r in shown:
        mark = "PASS" if r["score"] >= thr else "LOW "
        print(f"  {mark} {r['score']:5.1f}  {'roofed  ' if r['roofed'] else 'unroofed'}  {r['template']}"
              + (f"  failed: {', '.join(r['failed'])}" if r["failed"] else ""))
    if a.json:
        out = Path(a.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"pass_threshold": thr, "mean": round(mean, 1), "templates": recs, "skipped": skips,
                                   "unreadable": bad}, indent=1,
                                  default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)), encoding="utf-8")
    return 1 if a.gate and (below or bad) else 0


if __name__ == "__main__":
    sys.exit(main())
