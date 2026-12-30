"""How far a jigsaw structure's blocks can lie from the nearest marker, over N generated layouts. Read-only.

    python -I -X utf8 marker_reach.py PACK.zip [--structure ID] [--seeds 8]
        [--entity minecraft:marker] [--block ID ...] [--radius R] [--json OUT.json]

A marker here is what a function ranges from: a marker entity baked into a template (the default), or a block given
with --block (a command block, a lodestone, a structure block in data mode...). Music range triggers, boss leashes,
"is a player inside" checks and despawn guards all say `distance=..R` from such a marker. If some room of some layout
lies farther than R from every marker, that room is outside the rule.

It lays the structure out with MCJIG's own generator (the mcjig_dir setting; the same pieces, rotations and budget as
`mcjig simulate`), puts every template block into structure space with its piece's rotation, and for each layout
reports the occupied cell (not air, not structure_void, not a jigsaw block) farthest from its nearest marker,
Euclidean, cell centre to cell centre - the shape of a `distance=` selector.

MCJIG under-reports +x/+z edge tiles (pack-validator notes it), so treat a pass near the limit as a pass on these
layouts, not a proof for every world.

--radius R: FAIL when any layout's farthest cell is more than R from every marker, or a layout has no marker at all.
Exit 0 pass (or no --radius), 1 FAIL, 2 cannot run (no MCJIG, no such structure, a template missing).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _config  # noqa: E402

SKIP_BLOCKS = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air", "minecraft:structure_void", "minecraft:jigsaw"}


def _short(v) -> str:
    s = str(v or "")
    return s if ":" in s or not s else "minecraft:" + s


def piece_cells(gen, jig, placed, want_entity: str, want_blocks: set):
    """World cells of one placed piece: (occupied cells, marker cells)."""
    parts = jig.list_parts(placed.rid)
    if parts == []:        # a feature element places no template
        return [], []
    parts = parts or [placed.rid]
    shape = gen.piece(placed.rid)    # the generator's own piece: its rotation offset is what it placed with
    occ, marks = [], []
    ox, oy, oz = placed.origin
    for part in parts:
        root = gen.pack.structure_nbt(part)
        pal = root.get("palette")
        if pal is None:
            pal = (root.get("palettes") or [[]])[0]
        names = [_short((st or {}).get("Name") or (st or {}).get("id")) for st in pal]
        for b in root.get("blocks") or []:
            pos = tuple(int(v) for v in b["pos"])
            name = names[int(b["state"])] if int(b["state"]) < len(names) else ""
            lx, ly, lz = shape.local(pos, placed.rotation)
            cell = (ox + lx, oy + ly, oz + lz)
            if name in want_blocks:
                marks.append(cell)
            if name not in SKIP_BLOCKS:
                occ.append(cell)
        if want_entity:
            for e in root.get("entities") or []:
                nb = e.get("nbt") or {}
                if _short(nb.get("id")) != want_entity:
                    continue
                bp = e.get("blockPos")
                if bp is None:
                    bp = [math.floor(float(v)) for v in e.get("pos")]
                lx, ly, lz = shape.local(tuple(int(v) for v in bp), placed.rotation)
                marks.append((ox + lx, oy + ly, oz + lz))
    return occ, marks


G = 16    # grid bucket edge, in blocks


def _gap2(a, b) -> int:
    """Smallest squared distance between any cell of bucket a and any cell of bucket b."""
    s = 0
    for i in range(3):
        d = abs(a[i] - b[i])
        s += (max(0, d - 1) * G + 1) ** 2 if d else 0
    return s


def farthest(occ: set, marks: list):
    """The occupied cell whose nearest marker is farthest away, and that distance.

    cells x markers was 8.8 s a seed on a large temple. Markers are bucketed on a G grid; each
    bucket of cells gets the marker buckets sorted by the smallest possible gap, and a cell stops looking once the next
    bucket's gap is no nearer than its best. Exact: the gap is a true lower bound."""
    mb = {}
    for m in marks:
        mb.setdefault((m[0] // G, m[1] // G, m[2] // G), []).append(m)
    cb = {}
    for c in occ:
        cb.setdefault((c[0] // G, c[1] // G, c[2] // G), []).append(c)
    best, best_d2 = None, -1
    for b, cells in cb.items():
        order = sorted((_gap2(b, k), ms) for k, ms in mb.items())
        for c in cells:
            near = None
            for gap, ms in order:
                if near is not None and gap >= near:
                    break
                for m in ms:
                    d2 = (c[0] - m[0]) ** 2 + (c[1] - m[1]) ** 2 + (c[2] - m[2]) ** 2
                    if near is None or d2 < near:
                        near = d2
            if near > best_d2:
                best, best_d2 = c, near
    return best, math.sqrt(best_d2) if best_d2 >= 0 else 0.0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pack")
    ap.add_argument("--structure", help="resource id or short name (needed when the pack has several jigsaw structures)")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--entity", default="minecraft:marker", help="marker entity id; '' for none")
    ap.add_argument("--block", action="append", default=[], help="marker block id (repeatable)")
    ap.add_argument("--radius", type=float, help="FAIL when a cell lies farther than this from every marker")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)

    mj = _config.path("mcjig_dir")
    if mj is None or not (mj / "mcjig" / "generate.py").is_file():
        print(f"NOT VALIDATED: MCJIG not found ({mj}); {_config.how('mcjig_dir')}")
        return 2
    sys.path.insert(0, str(mj))
    from mcjig import jigsaw as jig            # noqa: E402
    from mcjig.cli import _pick_structure      # noqa: E402
    from mcjig.generate import Generator       # noqa: E402
    from mcjig.pack import Pack                # noqa: E402

    want_entity = _short(a.entity) if a.entity else ""
    want_blocks = {_short(b) for b in a.block}
    if a.seeds < 1:
        print("ERROR: --seeds must be at least 1 (0 layouts prove nothing)")
        return 2
    if not want_entity and not want_blocks:
        print("ERROR: no marker given (--entity '' and no --block)")
        return 2
    try:
        pack = Pack(a.pack)
        sid = _pick_structure(pack, a.structure)
        gen = Generator(pack, sid)
    except (SystemExit, ValueError, KeyError) as e:
        print(f"ERROR: {e}")
        return 2
    what = " or ".join(filter(None, [want_entity and f"entity {want_entity}", *(f"block {b}" for b in sorted(want_blocks))]))
    print(f"marker reach: {sid} in {Path(a.pack).name}, {a.seeds} layout(s), marker = {what or '(none given)'}")
    rows, fail = [], []
    for seed in range(a.seeds):
        try:
            res = gen.run(seed=seed)
            occ, marks, owner = set(), [], {}
            for p in res.placed:
                o, m = piece_cells(gen, jig, p, want_entity, want_blocks)
                for c in o:
                    owner.setdefault(c, p.rid)
                occ.update(o)
                marks += m
        except KeyError as e:
            print(f"ERROR: seed {seed}: template {e} is not in the pack")
            return 2
        except Exception as e:     # a generator crash is "could not run" (2), never a FAIL (1)
            print(f"ERROR: seed {seed}: {type(e).__name__}: {e}")
            return 2
        if not marks:
            print(f"  seed {seed}: {len(res.placed)} pieces, {len(occ)} cells, NO MARKER in this layout")
            rows.append({"seed": seed, "pieces": len(res.placed), "cells": len(occ), "markers": 0, "reach": None})
            fail.append(f"seed {seed}: no marker")
            continue
        cell, d = farthest(occ, marks)
        rows.append({"seed": seed, "pieces": len(res.placed), "cells": len(occ), "markers": len(marks),
                     "reach": round(d, 2), "cell": cell, "piece": owner.get(cell)})
        print(f"  seed {seed}: {len(res.placed)} pieces, {len(occ)} cells, {len(marks)} marker(s); farthest cell "
              f"{cell} in {owner.get(cell)} is {d:.1f} from the nearest marker")
        if a.radius is not None and d > a.radius:
            fail.append(f"seed {seed}: {d:.1f} > {a.radius:g} at {cell} in {owner.get(cell)}")
    reached = [r["reach"] for r in rows if r["reach"] is not None]
    if reached:
        print(f"max over layouts: {max(reached):.1f} blocks")
    if a.json:
        a.json.write_text(json.dumps({"structure": sid, "rows": rows}, indent=2) + "\n", encoding="utf-8")
    if a.radius is None:
        if fail:
            print("note: " + "; ".join(fail))
        return 0
    if fail:
        for f in fail:
            print("FAIL " + f)
        return 1
    print(f"PASS: every cell of {a.seeds} layout(s) is within {a.radius:g} of a marker")
    return 0


if __name__ == "__main__":
    sys.exit(main())
