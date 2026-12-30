"""Look at the WORLD after a copy, not at the model: faults a read-back cannot see.

A read-back compares the world with the model, so a fault the model holds, or one that appears because the target's
sea or ground differs, passes it. Real faults have passed a clean read-back.

    python -I -X utf8 world_check.py BOX.schem [BOX ...]      a box saved from the live world (//schem save)
        --origin X,Y,Z      world position of the box's min corner; needed for a .litematic or .nbt, which carry none
        --sea Y             the WORLD y of the target's sea surface (62 in a default overworld), never the model's
        --road X,Y,Z,DIR    the last block of a road and the way it runs out (north, south, east, west, or two joined:
                            southeast); repeat for each gate
        --allow KIND:N=REASON    accept up to N findings of one kind; each is still printed as WAIVED
        --detail  --json

  post    a lamp post (fences or walls with a lantern on top) with air or water under it and nothing beside it
  slit    one open course through a wall: 8+ joined cells of air or water with 3 built blocks above and 3 below
  sheet   a flat skin of ground 1 to 4 thick, 60+ columns, with a gap under it and water below (a flat world's floor
          copied over a sea)
  sea     still water standing above the sea and joined down to it (needs --sea)
  road    within 8 blocks of the road's end: a step of more than 1, under 3 clear, or the box ends first (needs --road)

A rule that was not run prints SKIPPED: a pass without --sea says nothing about the sea.
Exit: 0 pass, 1 findings, 2 a file that cannot be read or bad options, 3 passed only with waivers."""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from block_files import BlockFileError, load  # noqa: E402

KINDS = ("post", "slit", "sheet", "sea", "road")
GROUND = {"dirt", "grass_block", "coarse_dirt", "rooted_dirt", "podzol", "mycelium", "mud", "sand", "red_sand", "gravel",
          "clay", "suspicious_sand", "suspicious_gravel", "dirt_path", "farmland"}
ROCK = {"stone", "granite", "diorite", "andesite", "deepslate", "tuff", "calcite", "bedrock", "netherrack", "end_stone",
        "dripstone_block", "pointed_dripstone", "ice", "packed_ice", "blue_ice", "snow_block", "magma_block", "obsidian",
        "terracotta", "moss_block", "basalt", "blackstone"}
PLANTS = {"short_grass", "tall_grass", "fern", "large_fern", "dead_bush", "vine", "seagrass", "tall_seagrass", "kelp",
          "kelp_plant", "sugar_cane", "lily_pad", "bush", "leaf_litter", "wildflowers", "firefly_bush", "short_dry_grass",
          "tall_dry_grass", "snow", "pink_petals", "dandelion", "poppy", "azure_bluet", "oxeye_daisy", "cornflower",
          "allium", "lily_of_the_valley", "sweet_berry_bush", "cactus_flower"}
WET = {"water", "bubble_column", "seagrass", "tall_seagrass", "kelp", "kelp_plant"}
STEP = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}


def nm(st):
    return st.split("[")[0].split(":")[-1]


def groups(mask, near):
    """joined cells of a 3-D mask: lists of (y, z, x)."""
    left = set(zip(*(a.tolist() for a in np.nonzero(mask))))
    out = []
    while left:
        todo = [left.pop()]
        grp = list(todo)
        while todo:
            y, z, x = todo.pop()
            for dy, dz, dx in near:
                q = (y + dy, z + dz, x + dx)
                if q in left:
                    left.discard(q)
                    todo.append(q)
                    grp.append(q)
        out.append(grp)
    return out


PLANE4 = ((0, 0, 1), (0, 0, -1), (0, 1, 0), (0, -1, 0))
PLANE8 = tuple((0, dz, dx) for dz in (-1, 0, 1) for dx in (-1, 0, 1) if dz or dx)


EITHER = {"sandstone", "red_sandstone"}                         # laid by masons and by the desert alike


class World:
    def __init__(self, blocks, origin):
        self.o, self.idx, self.names = origin, blocks.idx, [nm(n) for n in blocks.names]
        self.full = blocks.names
        self.h, self.d, self.w = self.idx.shape
        n = self.names
        self.wet = self._is(lambda i: n[i] in WET)
        self.open = self._is(lambda i: i == 0 or n[i] in WET or n[i] in PLANTS or n[i].endswith("_tulip"))
        self.ground = self._is(lambda i: n[i] in GROUND)
        self.built = ~self.open & ~self.ground & ~self._is(
            lambda i: n[i] in ROCK or n[i].endswith(("_ore", "_leaves", "_log", "_wood")) or n[i] in ("cactus", "lava"))

    def _is(self, f):
        return np.array([bool(f(i)) for i in range(len(self.names))])[self.idx]

    def at(self, y, z, x):
        return int(x) + self.o[0], int(y) + self.o[1], int(z) + self.o[2]

    def name(self, y, z, x):
        return self.names[self.idx[y, z, x]] if 0 <= y < self.h and 0 <= z < self.d and 0 <= x < self.w else None


def posts(w):
    out, seen = [], 0
    lamp = w._is(lambda i: w.names[i].endswith("lantern") and "hanging=true" not in w.full[i])
    for y, z, x in zip(*np.nonzero(lamp)):
        y0 = y
        while y0 and w.name(y0 - 1, z, x).endswith(("_fence", "_wall")):
            y0 -= 1
        if y0 == y or y0 == 0:                                  # not on a post, or its foot is outside the box
            continue
        seen += 1
        beside = any(w.name(yy, z + dz, x + dx) is not None and not w.open[yy, z + dz, x + dx]
                     for yy in range(y0, y + 1) for _, dz, dx in PLANE4)
        if w.open[y0 - 1, z, x] and not beside:
            out.append((w.at(y0, z, x), f"{y - y0} high, {w.name(y0 - 1, z, x)} under it"))
    return out, f"{seen} posts"


def slits(w):
    gap = np.zeros_like(w.open)                                 # wall for 3 courses above and below: not a floor's
    if w.h >= 7:                                                # underside, a cornice or a shelf
        gap[3:-3] = w.open[3:-3]
        for k in (1, 2, 3):
            gap[3:-3] &= w.built[3 - k:w.h - 3 - k] & w.built[3 + k:w.h - 3 + k]
    dressed = w.built & ~w._is(lambda i: w.names[i] in EITHER)
    out = []
    for grp in groups(gap, PLANE8):                             # a gap all in plain sandstone is a desert cave
        if len(grp) >= 8 and 4 * sum(bool(dressed[y - 1, z, x] or dressed[y + 1, z, x]) for y, z, x in grp) >= len(grp):
            y, z, x = min(grp)
            out.append((w.at(y, z, x), f"{len(grp)} open cells in one course ({w.name(y, z, x)}), built above and below"))
    return out, f"{int(gap.sum())} one-high gaps in walls" if w.h >= 7 else "SKIPPED (the box is under 7 high)"


def sheets(w):
    """flat undersides: ground with a gap under it, the same height over 60+ columns, water below the gap."""
    under = np.zeros_like(w.open)
    under[1:] = w.ground[1:] & w.open[:-1]
    thick = np.zeros_like(under)
    for t in range(1, 5):                                       # open sky (or plants) within 4 blocks above it
        if t < w.h:
            solid = np.ones_like(under[:-t])
            for k in range(1, t):
                solid &= ~w.open[k:w.h - t + k]
            thick[:-t] |= solid & w.open[t:]
    wet_below = np.zeros_like(under)
    wet_below[1:] = np.logical_or.accumulate(w.wet, axis=0)[:-1]
    out = []
    for grp in groups(under & thick & wet_below, PLANE4):
        if len(grp) >= 60:                                        # caves under a natural beach ran to 47
            y, z, x = min(grp)
            out.append((w.at(y, z, x), f"{len(grp)} columns of {w.name(y, z, x)} with {w.name(y - 1, z, x)} under them"))
    return out, f"{int(under.sum())} ground blocks over a gap"


def raised_sea(w, sea):
    y = sea - w.o[1]
    if not 0 <= y < w.h - 1:
        return None, f"y {sea} is outside the box"
    still = w._is(lambda i: w.names[i] in WET and ("level=" not in w.full[i] or "level=0" in w.full[i]))
    joined = np.logical_and.accumulate(w.wet[y:], axis=0)[1]
    out = []
    for grp in groups((joined & still[y + 1])[None], PLANE4):
        if len(grp) >= 9:
            _, z, x = min(grp)
            out.append((w.at(y + 1, z, x), f"{len(grp)} columns of water above the sea at {sea}"))
    return out, f"{int(w.wet[y].sum())} columns of sea"


def road(w, x, y, z, way):
    dx = sum(STEP[s][0] for s in STEP if s in way)
    dz = sum(STEP[s][1] for s in STEP if s in way)
    x, y, z = x - w.o[0], y - w.o[1], z - w.o[2]
    if w.name(y, z, x) is None or w.open[y, z, x]:
        return [((x + w.o[0], y + w.o[1], z + w.o[2]), "the road's last block is not in the box or not solid")]
    path = [(x, z)]
    for _ in range(8):                                          # a diagonal road is walked one side at a time
        x += dx
        if dx and dz:
            path.append((x, z))
        z += dz
        path.append((x, z))

    def feet(y, z, x):                                          # a top slab is a whole block
        st = w.full[w.idx[y, z, x]]
        return y + (0.5 if nm(st).endswith("_slab") and "type=top" not in st and "type=double" not in st else 1.0)

    level = feet(y, path[0][1], path[0][0])
    for x, z in path[1:]:
        if w.name(0, z, x) is None:
            return [((x + w.o[0], y + w.o[1], z + w.o[2]), "the box ends before the 8 blocks past the road: save a wider one")]
        top = min(w.h - 1, y + 3)
        while top >= 0 and w.open[top, z, x]:
            top -= 1
        if top < 0:
            return [(w.at(y, z, x), "nothing under the way out")]
        now = feet(top, z, x)
        if w.wet[min(top + 1, w.h - 1), z, x]:
            return [(w.at(top + 1, z, x), "the road runs into water")]
        if abs(now - level) > 1:
            return [(w.at(top, z, x), f"a step of {now - level:+.1f} on the way out ({w.name(top, z, x)})")]
        if any(top + k < w.h and not w.open[top + k, z, x] for k in (1, 2, 3)):
            return [(w.at(top, z, x), "under 3 clear above the way out")]
        y, level = top, now
    return []


def check(blocks, origin, sea=None, roads=()):
    """-> (findings [(kind, where, detail)], {kind: what was looked at, or SKIPPED ...})."""
    w = World(blocks, origin)
    out, looked = [], {}
    for kind, f in (("post", posts), ("slit", slits), ("sheet", sheets)):
        found, looked[kind] = f(w)
        out += [(kind, at, d) for at, d in found]
    if sea is None:
        looked["sea"] = "SKIPPED (no --sea)"
    else:
        found, looked["sea"] = raised_sea(w, sea)
        if found is None:
            looked["sea"] = f"SKIPPED ({looked['sea']})"
        out += [("sea", at, d) for at, d in found or []]
    looked["road"] = f"{len(roads)} roads" if roads else "SKIPPED (no --road)"
    for r in roads:
        out += [("road", at, d) for at, d in road(w, *r)]
    return out, looked


def _road_arg(s):
    x, y, z, way = s.split(",")
    if way not in STEP and way not in {a + b for a in ("north", "south") for b in ("east", "west")}:
        raise argparse.ArgumentTypeError(f"{way}: not a direction")
    return int(x), int(y), int(z), way


def main(argv=None):
    from build_check import judge, waivers
    ap = argparse.ArgumentParser(description="Faults a read-back cannot see (see the top of this file).")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--origin", type=lambda s: tuple(int(v) for v in s.split(",")))
    ap.add_argument("--sea", type=int)
    ap.add_argument("--road", type=_road_arg, action="append", default=[])
    ap.add_argument("--allow", action="append", default=[], metavar="KIND:N=REASON")
    ap.add_argument("--detail", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.origin and (len(a.origin) != 3 or len(a.files) > 1):
        print("world_check: --origin takes X,Y,Z and one file", file=sys.stderr)
        return 2
    try:
        allow = waivers(a.allow, KINDS)
    except ValueError as e:
        print(f"world_check: {e}", file=sys.stderr)
        return 2
    worst, rows = set(), []
    for f in a.files:
        try:
            b = load(f)
            origin = a.origin or b.origin
            if origin is None:
                raise BlockFileError(f"{Path(f).name}: the file carries no world position, give --origin X,Y,Z")
            if not b.idx.any():
                raise BlockFileError(f"{Path(f).name}: the box holds nothing but air")
        except BlockFileError as e:
            worst.add(2)
            rows.append({"file": f, "result": "UNREADABLE", "error": str(e)})
            if not a.json:
                print(f"UNREADABLE  {e}")
            continue
        found, looked = check(b, origin, a.sea, a.road)
        bad, waived = judge(found, allow)
        res = "FAIL" if bad else "WAIVED" if waived else "PASS"
        worst.add({"FAIL": 1, "WAIVED": 3, "PASS": 0}[res])
        rows.append({"file": f, "result": res, "origin": origin, "findings": bad, "waived": waived, "looked_at": looked})
        if a.json:
            continue
        n = collections.Counter(k for k, _, _ in bad)
        print(f"{res:7s} {Path(f).name}  box from {origin}, size {b.size}")
        for k in KINDS:
            print(f"    {k:6s} {n[k]} found; {looked[k]}")
        for k, at, d in bad if a.detail else bad[:12]:
            print(f"    {k:6s} {at}: {d}")
        if len(bad) > 12 and not a.detail:
            print(f"    ... {len(bad) - 12} more (--detail)")
        for k, at, d in waived:
            print(f"    WAIVED {k} {at}: {d} - {allow[k][1]}")
    if a.json:
        print(json.dumps(rows, indent=1))
    return next((k for k in (2, 1, 3) if k in worst), 0)


if __name__ == "__main__":
    sys.exit(main())
