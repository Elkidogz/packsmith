"""Is a set of buildings really a set, or one building recoloured?

Run it on every set of whole buildings before you hand them over, then LOOK at the sheet.

    python -I -X utf8 set_compare.py FILE FILE [...]          .litematic, .schem or structure .nbt, two or more
        --sheet OUT.png     plan, south and east view of every building at one scale (needs Pillow). Look at it.
        --ground N          bottom layers to leave out; default: up to 4 layers that are 90% full or more
        --allow A+B=REASON  accept one copied pair, by file name without the ending
        --allow set=REASON  accept a set that is too alike; both are still printed, as WAIVED

One score per pair, 0 to 1: how alike the roof heights are, seen from above, each building stretched to one square and
one height, so a bigger copy is still a copy. The second building is tried in its 4 turns and their mirrors. The score
drops when the proportions differ (height against width, width against depth): a tower and a block are not alike.
Colour never counts.
  COPY   a pair at 0.95 or more: the same building recoloured, turned, mirrored or scaled
  SET    four or more buildings whose middle score is 0.73 or more: one plan with the settings changed

Where 0.73 comes from: a set of eight buildings refused as one design recoloured scores 0.78; sets accepted as
really different score 0.32 to 0.69. That is few sets, all fairly large
buildings, so read a score near the line with the sheet in hand. It cannot see rooms, roof shape or wall detail, and one
tall spire on a copy lowers the score.

Exit: 0 neither, 1 a copy or a set too alike, 2 a file that cannot be read, or fewer than two, 3 only waived ones."""
from __future__ import annotations

import argparse
import itertools
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from block_files import BlockFileError, load  # noqa: E402

N, COPY, SET, SET_MIN = 48, 0.95, 0.73, 4
IGNORE = ("structure_void", "light", "barrier")
COL = (("lapis", (40, 70, 160)), ("light_blue", (110, 170, 210)), ("oxidized", (80, 160, 130)), ("copper", (200, 110, 70)),
       ("gold", (240, 200, 60)), ("red_sand", (190, 100, 50)), ("sand", (225, 210, 160)), ("terracotta", (170, 90, 60)),
       ("quartz", (235, 230, 225)), ("leaves", (60, 130, 50)), ("log", (110, 80, 50)), ("planks", (150, 110, 70)),
       ("water", (60, 110, 200)), ("glass", (170, 210, 220)), ("brick", (150, 80, 60)), ("deepslate", (70, 70, 78)),
       ("stone", (140, 140, 140)))


def solid(blocks, ground=None):
    """The building alone: palette numbers (y, z, x), ground layers and empty margins cut away."""
    idx = blocks.idx.copy()
    for i, n in enumerate(blocks.names):
        if n.split("[")[0].split(":")[-1] in IGNORE:
            idx[idx == i] = 0
    k = ground
    if k is None:
        k = 0
        while k < min(4, idx.shape[0] - 1) and (idx[k] > 0).mean() >= 0.9:
            k += 1
    idx = idx[k:]
    if not (idx > 0).any():
        raise BlockFileError("no building above the ground layers")
    at = np.nonzero(idx > 0)
    return idx[tuple(slice(a.min(), a.max() + 1) for a in at)]


def turns(full):
    """The 4 turns and their mirrors, over (y, z, x)."""
    for m in (full, full[:, :, ::-1]):
        for k in range(4):
            yield np.rot90(m, k, axes=(1, 2))


def heights(full):
    h, d, w = full.shape
    top = np.where(full.any(0), h - np.argmax(full[::-1], axis=0), 0) / h
    # each grid cell reads its nearest source column: writing forward instead leaves gaps in a small building (TCD-S2-1)
    return top[np.ix_((np.arange(N) * d) // N, (np.arange(N) * w) // N)]


def proportions(full):
    h, d, w = full.shape
    return h / max(d, w), max(d, w) / min(d, w)


def likeness(a, b):
    """0 to 1 for two solid masks (y, z, x), at the turn where they come closest."""
    ha = heights(a)
    close = max(1 - float(np.abs(ha - heights(t)).mean()) for t in turns(b))
    return close * min(min(p, q) / max(p, q) for p, q in zip(proportions(a), proportions(b))) ** 0.5


def sheet(out, items):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("--sheet needs Pillow, which is not installed: no sheet written", file=sys.stderr)
        return False
    def paint(idx, names, axis, last):
        a = np.flip(idx, axis) if last else idx
        first = np.take_along_axis(a, np.expand_dims(np.argmax(a > 0, axis=axis), axis), axis).squeeze(axis)
        lut = np.array([(28, 32, 38)] + [next((c for k, c in COL if k in n), (165, 155, 135)) for n in names[1:]], np.uint8)
        return lut[first]
    s, rows = 3, []
    for name, idx, names in items:
        v = paint(idx, names, 0, True), paint(idx, names, 1, True)[::-1], paint(idx, names, 2, True)[::-1, ::-1]
        rows.append((f"{name}   {idx.shape[2]} x {idx.shape[1]}, {idx.shape[0]} high   |  from above  |  from the south  |  from the east", v))
    width = max(sum(a.shape[1] * s + 24 for a in v) for _, v in rows) + 12
    img = Image.new("RGB", (max(width, 760), sum(max(a.shape[0] for a in v) * s + 34 for _, v in rows)), (12, 14, 18))
    draw, y = ImageDraw.Draw(img), 0
    for text, v in rows:
        draw.text((6, y + 5), text, fill=(255, 215, 130))
        x = 6
        for a in v:
            img.paste(Image.fromarray(a).resize((a.shape[1] * s, a.shape[0] * s), Image.NEAREST), (x, y + 24))
            x += a.shape[1] * s + 24
        y += max(a.shape[0] for a in v) * s + 34
    img.save(out)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--sheet")
    ap.add_argument("--ground", type=int)
    ap.add_argument("--allow", action="append", default=[], metavar="A+B=REASON")
    o = ap.parse_args(argv)
    waive = {}
    for a in o.allow:
        names, _, why = a.partition("=")
        if not why.strip() or not (names == "set" or names.count("+") == 1):
            ap.error("--allow needs A+B=REASON or set=REASON")
        waive[frozenset(names.split("+"))] = why.strip()
    if len(o.files) < 2:
        print("a set needs two or more files", file=sys.stderr)
        return 2
    items = []
    for f in o.files:
        try:
            b = load(f)
            items.append((Path(f).stem, solid(b, o.ground), b.names))
        except (BlockFileError, OSError) as e:
            print(f"{f}: cannot be read: {e}", file=sys.stderr)
            return 2
    stems = [n for n, _, _ in items]
    if len(set(stems)) < len(stems):                                  # the same name in two folders
        items = [(f"{i + 1}:{n}", a, b) for i, (n, a, b) in enumerate(items)]
    bad = waived = 0
    pairs = sorted(((likeness(a[1] > 0, b[1] > 0), a[0], b[0]) for a, b in itertools.combinations(items, 2)), reverse=True)
    for s, a, b in pairs:
        why = waive.get(frozenset((a, b))) if s >= COPY else None
        waived += bool(why)
        bad += s >= COPY and not why
        print(f"{s:5.2f}  {a}  |  {b}{'   WAIVED: ' + why if why else '   COPY' if s >= COPY else ''}")
    if o.sheet and sheet(o.sheet, items):
        print("sheet:", o.sheet)
    if len(items) < SET_MIN:
        print(f"SET SKIPPED: needs {SET_MIN} or more buildings")
    else:
        mid = float(np.median([s for s, _, _ in pairs]))
        why = waive.get(frozenset(("set",))) if mid >= SET else None
        waived += bool(why)
        bad += mid >= SET and not why
        print(f"SET middle score {mid:.2f} (too alike from {SET}): {'WAIVED: ' + why if why else 'TOO ALIKE' if mid >= SET else 'ok'}")
    print("Rooms, roof shape and wall detail are not measured: look at the sheet.")
    return 1 if bad else 3 if waived else 0


if __name__ == "__main__":
    sys.exit(main())
