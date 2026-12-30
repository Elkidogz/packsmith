"""full_state(), CW, rotate_state() and read_box() copied verbatim from
an earlier pack's test_place.py (see docs/ORIGINS.md). Only this header and the
imports are new: test_place.py boots its own server and cannot be imported, so the pieces are lifted out; the drift
test compares each piece's text with the source."""
import math

import numpy as np

from . import region, states


def full_state(p):
    """A chunk palette entry as 'id[k=v,...]' with keys sorted - the generator's own spelling.
    region.World drops properties, so top and bottom slabs read the same."""
    return states.canonical_entry(p)


CW = {"north": "east", "east": "south", "south": "west", "west": "north"}


def rotate_state(s, rot):
    """The state a block written as s has after the structure turns rot quarter turns
    (each turn maps +x to +z, matching rotated() below): facing turns, axis x/z swap. canonical first -
    every property present (a saved 26.4 chunk omits defaults), so a default axis turns too."""
    s = states.canonical_str(s)
    if "[" not in s or rot % 4 == 0:
        return s
    name, props = s[:-1].split("[", 1)
    kv = dict(p.split("=", 1) for p in props.split(","))
    for _ in range(rot % 4):
        if kv.get("facing") in CW:
            kv["facing"] = CW[kv["facing"]]
        if kv.get("axis") in ("x", "z"):
            kv["axis"] = "z" if kv["axis"] == "x" else "x"
        # side connections (iron bars, panes, walls) are keyed by direction, and
        # skulls/signs/banners carry a 16-step rotation
        sides = {CW[k]: kv.pop(k) for k in list(kv) if k in CW}
        kv.update(sides)
        if kv.get("rotation", "").isdigit():
            kv["rotation"] = str((int(kv["rotation"]) + 4) % 16)
    return name + "[" + ",".join(f"{k}={v}" for k, v in sorted(kv.items())) + "]"


def read_box(world_dir, x0, x1, y0, y1, z0, z1):
    """Bulk-decode FULL block states for [x0,x1) x [y0,y1) x [z0,z1) into (ids, palette)."""
    w = region.World(world_dir)
    names, lut = ["minecraft:air"], {"minecraft:air": 0}
    out = np.zeros((x1 - x0, y1 - y0, z1 - z0), np.int32)
    idx = np.arange(4096)
    for cx in range(x0 >> 4, ((x1 - 1) >> 4) + 1):
        for cz in range(z0 >> 4, ((z1 - 1) >> 4) + 1):
            ch = w.raw_chunk(cx, cz) or {}
            secs = {}
            for sec in ch.get("sections", []):
                bs = sec.get("block_states")
                if bs:
                    secs[sec["Y"]] = ([full_state(p) for p in bs["palette"]], bs.get("data"))
            for sy, (pal, data) in secs.items():
                if sy * 16 + 15 < y0 or sy * 16 >= y1:
                    continue
                gid = np.array([lut.setdefault(p, len(lut)) for p in pal])
                for p in pal:
                    if lut[p] >= len(names):
                        names.append(p)
                if data is None:
                    vals = np.zeros(4096, np.int64)
                else:
                    bits = max(4, math.ceil(math.log2(len(pal))))
                    per = 64 // bits
                    words = np.array(data, np.int64).view(np.uint64)
                    vals = ((words[idx // per] >> ((idx % per) * bits).astype(np.uint64))
                            & np.uint64((1 << bits) - 1)).astype(np.int64)
                cube = gid[vals].reshape(16, 16, 16).transpose(2, 0, 1)     # -> [x, y, z]
                bx, by, bz = cx * 16, sy * 16, cz * 16
                xs = slice(max(x0, bx), min(x1, bx + 16)); ys = slice(max(y0, by), min(y1, by + 16))
                zs = slice(max(z0, bz), min(z1, bz + 16))
                out[xs.start - x0:xs.stop - x0, ys.start - y0:ys.stop - y0, zs.start - z0:zs.stop - z0] = \
                    cube[xs.start - bx:xs.stop - bx, ys.start - by:ys.stop - by, zs.start - bz:zs.stop - bz]
    return out, names
