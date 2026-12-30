"""Capture a build the user made in a world: a LOCAL copy of a dimension's region/ + entities/ -> a capture folder
that `jigsaw_new.py --from-capture` turns into a generated jigsaw structure..

Never connects to a server and never writes into the world folder: copy region/ + entities/ out of the save first
(read-only), then point --world at the copy.

    python capture_build.py --world COPY --box X0 Y0 Z0 X1 Y1 Z1 --out STAGING
        [--ground minecraft:grass_block,...] [--replace minecraft:green_concrete=minecraft:polished_blackstone_bricks]
        [--keep-items] [--loot-table minecraft:chest=ns:path ...] [--keep-cluster N ...] [--exclude-cluster N ...]
        [--near 8] [--pad-y Y]

What it does (numbered):
  * reads FULL block states with the ice castle's reader (vendor/anvil: region, nbt, states with a 26.3 defaults table,
    read_box), and every chunk's DataVersion; a box holding two DataVersions, or an ungenerated chunk, is refused (3);
  * keeps the largest 26-connected cluster of non-ground blocks (1): edge- and corner-joined blocks (spire tips, a
    floor, copper bulbs) belong to the build. Every other cluster within --near blocks of the kept box is LISTED in
    capture.json with an id; each needs the user's decision, given back as --keep-cluster ID or --exclude-cluster ID
    (recorded; capture_readback FAILS where the source has a block it would expect as air in an undecided cluster);
  * minecraft:structure_void is never part of the build: its cells stay OMIT (the template leaves them alone), and
    technical blocks (barrier, light, command blocks, jigsaw, structure blocks) are LISTED for the user;
  * refuses a kept build that touches the read box on any face: it was clipped;
  * records the air that is part of the build (2): source air that is enclosed, or has a build block above it in its
    column, is marked in the `air` mask; the ground pad (the terrain's top y) is recorded for the generator's pocket;
  * carries block entities (6): x, y, z and keepPacked stripped; Items stripped unless --keep-items (counted);
    --loot-table BE_ID=TABLE sets a LootTable on that container type (default: none; never both in one container);
    every tag type the structure writer cannot write exactly (short, long, float, double, arrays) is refused loudly;
  * lists entities (mobs, frames, stands) inside the build, NOT placed (10);
  * writes capture.npz (ids uint16 into palette.json, mask, air), palette.json (each state as canonical 26.3 text
    and as the source chunk spelled it), block_entities.json (typed NBT), capture.json, front.png and top.png.
"""
from __future__ import annotations

import argparse
import gzip
import json
import struct
import sys
from collections import Counter, deque
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "vendor"))
from _staging import record, staging_dir  # noqa: E402
import _versions  # noqa: E402
from anvil import nbt, region, states  # noqa: E402
from anvil.read_box import read_box  # noqa: E402

TAG = "[capture_build]"
AIRS = ("minecraft:air", "minecraft:cave_air", "minecraft:void_air")
GROUND = ("minecraft:grass_block", "minecraft:dirt", "minecraft:bedrock", "minecraft:short_grass")
FLUIDS = ("minecraft:lava", "minecraft:water", "minecraft:bubble_column")
VOID = "minecraft:structure_void"           # "leave this cell alone": OMIT, never build, never pocket air (A6)
TECHNICAL = ("minecraft:barrier", "minecraft:light", "minecraft:command_block", "minecraft:chain_command_block",
             "minecraft:repeating_command_block", "minecraft:jigsaw", "minecraft:structure_block")
# tag types the vendored structure writer reproduces exactly: byte (Byte), int, string, list, compound (condition 6)
WRITABLE = {0, 1, 3, 8, 9, 10}
TAG_NAMES = {1: "byte", 2: "short", 3: "int", 4: "long", 5: "float", 6: "double", 7: "byte_array", 8: "string",
             9: "list", 10: "compound", 11: "int_array", 12: "long_array"}
C26 = [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1) if (a, b, c) != (0, 0, 0)]
C6 = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]


class Refused(SystemExit):
    pass


def refuse(msg):
    raise Refused(f"{TAG} REFUSED: {msg}")


def base(state: str) -> str:
    return state.split("[", 1)[0]


def typed_chunk(world: region.World, cx: int, cz: int):
    """The chunk's NBT with tag types KEPT ((type, value) tuples, nbt.py's form), or None if the chunk is absent.
    region.World.raw_chunk() returns plain Python values, which loses the byte/int/long distinction (condition 6)."""
    f = world.dir / ("r.%d.%d.mca" % (cx >> 5, cz >> 5))
    if not f.exists():
        return None
    b = f.read_bytes()
    i = 4 * ((cx & 31) + (cz & 31) * 32)
    off = int.from_bytes(b[i:i + 3], "big") * 4096
    if not off:
        return None
    n = struct.unpack(">i", b[off:off + 4])[0]
    raw = region._DECOMPRESS[b[off + 4]](b[off + 5:off + 4 + n])
    return nbt.load(gzip.compress(raw))[1]


def raw_state(p) -> str:
    """A chunk palette entry exactly as the source spelled it (only the properties it stored), as 'id[k=v,...]'."""
    if isinstance(p, str):
        return p
    if "" in p:
        return p[""]
    name = p.get("id") or p.get("Name")
    props = p.get("properties") or p.get("Properties") or {}
    return name + ("[" + ",".join(f"{k}={v}" for k, v in sorted(props.items())) + "]" if props else "")


def check_types(tag, path, bad):
    # no string check any more - vendor/structure_writer.w_str writes Java modified UTF-8, so
    # a character above U+FFFF (a book page in hieroglyphs) or a lone surrogate is written the way 26.3 reads it.
    tid, v = tag
    if tid not in WRITABLE:
        bad.append(f"{path} ({TAG_NAMES.get(tid, tid)})")
    elif tid == 10:
        for k, x in v.items():
            check_types(x, f"{path}.{k}", bad)
    elif tid == 9:
        et, items = v
        if et not in WRITABLE:
            bad.append(f"{path}[] ({TAG_NAMES.get(et, et)})")
        elif et in (8, 9, 10):
            for i, x in enumerate(items):
                check_types((et, x), f"{path}[{i}]", bad)


def to_json(tag):
    """(type, value) -> JSON: [type, value]; compound values are {key: [type, value]}, list values [elem type, [...]]."""
    tid, v = tag
    if tid == 10:
        return [10, {k: to_json(x) for k, x in v.items()}]
    if tid == 9:
        et, items = v
        return [9, [et, [to_json((et, x))[1] for x in items]]]
    return [tid, v]


def label(solid: np.ndarray, conn):
    """Connected components of `solid` (BFS). Returns (labels int32, sizes {label: n})."""
    lab = np.zeros(solid.shape, np.int32)
    sizes, cur = {}, 0
    X, Y, Z = solid.shape
    for start in zip(*np.nonzero(solid)):
        if lab[start]:
            continue
        cur += 1
        lab[start] = cur
        q, n = deque([start]), 0
        while q:
            x, y, z = q.popleft()
            n += 1
            for dx, dy, dz in conn:
                a, b, c = x + dx, y + dy, z + dz
                if 0 <= a < X and 0 <= b < Y and 0 <= c < Z and solid[a, b, c] and not lab[a, b, c]:
                    lab[a, b, c] = cur
                    q.append((a, b, c))
        sizes[cur] = n
    return lab, sizes


def interior_air(isair: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Condition 2: air that is enclosed (not reachable through air from the box's sides or top) or has a build block
    above it in its column."""
    reach = np.zeros(isair.shape, bool)
    X, Y, Z = isair.shape
    q = deque()
    for p in zip(*np.nonzero(isair)):
        if p[0] in (0, X - 1) or p[1] == Y - 1 or p[2] in (0, Z - 1):
            reach[p] = True
            q.append(p)
    while q:
        x, y, z = q.popleft()
        for dx, dy, dz in C6:
            a, b, c = x + dx, y + dy, z + dz
            if 0 <= a < X and 0 <= b < Y and 0 <= c < Z and isair[a, b, c] and not reach[a, b, c]:
                reach[a, b, c] = True
                q.append((a, b, c))
    roofed = isair & (np.cumsum(mask[:, ::-1, :], axis=1)[:, ::-1, :] > 0)
    return isair & (~reach | roofed)


def palette_keys(dv: int):
    """The structure-palette keys of the version whose DataVersion is dv (condition 3), from mc_versions.json."""
    rows = json.loads(_versions.VERSIONS_JSON.read_text(encoding="utf-8"))
    row = next((r for r in rows if r.get("data_version") == dv and r.get("stable")), None) or \
        next((r for r in rows if r.get("data_version") == dv), None)
    rules = _versions._rules(row["id"]) if row else None
    if not rules:
        refuse(f"DataVersion {dv} has no palette-key rule in _versions.py (known: {[p for p, *_ in _versions._RULES]})")
    return row["id"], list(rules[2])


def previews(ids, names, mask, out: Path):
    """front.png (looking north, +y up) and top.png (looking down) of the kept build, coloured by block family."""
    try:
        from PIL import Image
    except ImportError:
        return []
    col = {"blackstone": (40, 38, 46), "red_nether": (130, 25, 25), "nether_brick": (70, 30, 35), "lava": (255, 120, 20),
           "magma": (200, 70, 20), "basalt": (90, 90, 95), "glass": (180, 200, 220), "lantern": (255, 220, 120),
           "shroomlight": (255, 170, 80), "gold": (220, 180, 40), "soul": (90, 180, 210), "copper": (190, 110, 70),
           "deepslate": (70, 70, 80), "concrete": (60, 140, 60), "water": (40, 80, 220)}
    rgb = np.array([next((c for k, c in col.items() if k in n), (120, 120, 120)) for n in names] + [(255, 255, 255)],
                   np.uint8)
    blank = len(names)
    model = np.where(mask, ids, blank)

    def project(arr, axis):
        hit = arr != blank
        idx = np.argmax(hit, axis=axis)
        vals = np.take_along_axis(arr, np.expand_dims(idx, axis), axis=axis).squeeze(axis)
        return rgb[np.where(hit.any(axis=axis), vals, blank)]

    front = np.transpose(project(model, 2), (1, 0, 2))[::-1]
    top = np.transpose(project(model[:, ::-1, :], 1), (1, 0, 2))
    s = 4
    files = []
    for name, img in (("front.png", front), ("top.png", top)):
        Image.fromarray(np.kron(img, np.ones((s, s, 1), np.uint8))).save(out / name)
        files.append(name)
    return files


def parse_pairs(items, what):
    out = {}
    for it in items or []:
        if "=" not in it:
            refuse(f"{what} {it!r}: give OLD=NEW")
        a, b = (s.strip() for s in it.split("=", 1))
        if ":" not in a or ":" not in b:
            refuse(f"{what} {it!r}: use full ids (minecraft:...)")
        out[a] = b
    return out


def capture(a) -> dict:
    world_dir = Path(a.world).resolve()
    if not (world_dir / "region").is_dir():
        refuse(f"{world_dir} has no region/ folder (copy the dimension's region/ and entities/ there first)")
    x0, x1 = sorted((a.box[0], a.box[3]))
    y0, y1 = sorted((a.box[1], a.box[4]))
    z0, z1 = sorted((a.box[2], a.box[5]))
    x1, y1, z1 = x1 + 1, y1 + 1, z1 + 1                       # inclusive corners -> half-open
    ground = set(a.ground.split(",")) if a.ground else set(GROUND)
    replace = parse_pairs(a.replace, "--replace")
    loot = parse_pairs(a.loot_table, "--loot-table")
    if a.keep_items and loot:
        refuse("--keep-items with --loot-table: a container holds its items OR a loot table, never both (condition 6)")

    w = region.World(world_dir)
    chunks, dvs, missing = {}, Counter(), []
    for cx in range(x0 >> 4, ((x1 - 1) >> 4) + 1):
        for cz in range(z0 >> 4, ((z1 - 1) >> 4) + 1):
            ch = typed_chunk(w, cx, cz)
            if ch is None:
                missing.append((cx, cz))
                continue
            chunks[(cx, cz)] = ch
            dvs[ch[1].get("DataVersion", (3, None))[1]] += 1
    if missing:
        refuse(f"{len(missing)} chunk(s) in the box are not in the region copy (ungenerated or not copied): {missing[:8]}")
    if len(dvs) != 1:
        refuse(f"the box holds chunks of more than one DataVersion {dict(dvs)}; re-save the world in one version (condition 3)")
    dv = int(next(iter(dvs)))
    version_id, keys = palette_keys(dv)

    ids, names = read_box(world_dir, x0, x1, y0, y1, z0, z1)
    # the source spelling of each canonical state (condition 3: the templates keep the capture's own text)
    source_of = {}
    for ch in chunks.values():
        for sec in nbt.to_py(ch).get("sections", []):
            for p in (sec.get("block_states") or {}).get("palette", []):
                c, r = states.canonical_entry(p), raw_state(p)
                if c not in source_of or len(r) < len(source_of[c]):
                    source_of[c] = r
    bases = [base(n) for n in names]
    nonsolid = np.array([b in AIRS or b in ground or b == VOID for b in bases])
    solid = ~nonsolid[ids]
    lab, sizes = label(solid, C26)
    if not sizes:
        refuse("no non-ground block in the box")
    nzc = np.argwhere(lab > 0)                                 # C order: the first row of a label is its first cell
    L = lab[nzc[:, 0], nzc[:, 1], nzc[:, 2]]
    labs, first = np.unique(L, return_index=True)
    lo = np.full((len(sizes) + 1, 3), 1 << 30, np.int64)
    hi = np.full((len(sizes) + 1, 3), -1, np.int64)
    np.minimum.at(lo, L, nzc)
    np.maximum.at(hi, L, nzc)
    firstcell = {int(k): tuple(int(v) for v in nzc[i]) for k, i in zip(labs, first)}
    order = sorted(sizes, key=lambda k: (-sizes[k], firstcell[k]))
    cid = {k: i for i, k in enumerate(order)}                  # stable ids: 0 = the build, then by size
    keep = {order[0]}
    for want in (a.keep_cluster or []) + (a.exclude_cluster or []):
        if want < 1 or want >= len(order):
            refuse(f"cluster {want}: no such cluster (ids 1..{len(order) - 1}; see capture.json)")
    both = sorted(set(a.keep_cluster or []) & set(a.exclude_cluster or []))
    if both:
        refuse(f"clusters {both} are both kept and excluded")
    for want in a.keep_cluster or []:
        keep.add(order[want])
    excluded = sorted(set(a.exclude_cluster or []))
    kept = np.isin(lab, list(keep))
    klo, khi = lo[list(keep)].min(axis=0), hi[list(keep)].max(axis=0)
    bb = [int(klo[0]), int(khi[0]) + 1, int(klo[1]), int(khi[1]) + 1, int(klo[2]), int(khi[2]) + 1]
    shape = ids.shape
    faces = [f for f, t in (("west x0", bb[0] == 0), ("east x1", bb[1] == shape[0]), ("bottom y0", bb[2] == 0),
                            ("top y1", bb[3] == shape[1]), ("north z0", bb[4] == 0), ("south z1", bb[5] == shape[2])) if t]
    if faces:
        refuse(f"the build touches the read box on {faces}: it was clipped. Grow --box past "
               f"x {x0 + bb[0]}..{x0 + bb[1] - 1}, y {y0 + bb[2]}..{y0 + bb[3] - 1}, z {z0 + bb[4]}..{z0 + bb[5] - 1}")

    # clusters left out, near the kept box: each needs the user's yes (condition 1)
    near, dropped_total = [], 0
    for k in order[1:]:
        if k in keep:
            continue
        dropped_total += sizes[k]
        cb = (int(lo[k, 0]), int(hi[k, 0]), int(lo[k, 1]), int(hi[k, 1]), int(lo[k, 2]), int(hi[k, 2]))
        gap = [max(0, bb[0] - cb[1], cb[0] - (bb[1] - 1)), max(0, bb[2] - cb[3], cb[2] - (bb[3] - 1)),
               max(0, bb[4] - cb[5], cb[4] - (bb[5] - 1))]
        if max(gap) <= a.near:
            near.append({"id": cid[k], "decision": "excluded" if cid[k] in excluded else "UNDECIDED",
                         "blocks": sizes[k], "x": [x0 + cb[0], x0 + cb[1]], "y": [y0 + cb[2], y0 + cb[3]],
                         "z": [z0 + cb[4], z0 + cb[5]], "gap_xyz": gap, "inside_box": gap == [0, 0, 0],
                         "top": Counter(bases[i] for i in ids[lab == k].tolist()).most_common(3)})

    # the ground pad: the terrain's top y, the mode over the read box's columns outside the build's footprint
    groundcell = np.array([b in ground and b not in AIRS for b in bases])[ids]
    has = groundcell.any(axis=1)
    tops = np.where(has, shape[1] - 1 - np.argmax(groundcell[:, ::-1, :], axis=1), -1)
    foot = np.zeros(has.shape, bool)
    foot[bb[0]:bb[1], bb[4]:bb[5]] = True
    hist = Counter(int(t) + y0 for t in tops[has & ~foot].ravel().tolist())
    if a.pad_y is not None:
        pad_y = a.pad_y
    elif hist:
        pad_y = hist.most_common(1)[0][0]
    else:
        refuse("no ground outside the build to find the ground pad; give --pad-y")

    sl = (slice(bb[0], bb[1]), slice(bb[2], bb[3]), slice(bb[4], bb[5]))
    box, mask = ids[sl], kept[sl]
    used = np.unique(box)
    if len(used) > 65535:
        refuse(f"{len(used)} states do not fit uint16")
    remap = np.zeros(len(names), np.int64)
    remap[used] = np.arange(len(used))
    cap_ids = remap[box].astype(np.uint16)
    pal = [{"state": names[i], "source": source_of.get(names[i], names[i])} for i in used.tolist()]
    pbase = [base(p["state"]) for p in pal]
    for old, new in replace.items():
        if old not in pbase:
            refuse(f"--replace {old}: not in the capture")
    isair = np.isin(cap_ids, [i for i, b in enumerate(pbase) if b in AIRS])
    air = interior_air(isair, mask) & ~mask
    void = np.isin(cap_ids, [i for i, b in enumerate(pbase) if b == VOID]) & ~mask
    # each capture-box cell's cluster id (-1: no cluster), so the read-back can tell a user's exclusion (A5)
    clusters = np.full(box.shape, -1, np.int32)
    lbox = lab[sl]
    for k in np.unique(lbox[lbox > 0]).tolist():
        clusters[lbox == k] = cid[k]
    tech = {}
    for i, b in enumerate(pbase):
        if b in TECHNICAL:
            cells = np.argwhere(cap_ids == i)
            if len(cells):
                tech.setdefault(b, {"cells": 0, "in_build": 0, "world_sample": []})
                tech[b]["cells"] += int(len(cells))
                tech[b]["in_build"] += int(mask[cells[:, 0], cells[:, 1], cells[:, 2]].sum())
                tech[b]["world_sample"] += [[int(c[0]) + x0 + bb[0], int(c[1]) + y0 + bb[2], int(c[2]) + z0 + bb[4]]
                                            for c in cells[:8]]
    ox, oy, oz = x0 + bb[0], y0 + bb[2], z0 + bb[4]

    # block entities in the build (condition 6)
    bes, dropped_be, bad, items_stripped = [], Counter(), [], 0
    for ch in chunks.values():
        for be in ch[1].get("block_entities", (9, (10, [])))[1][1]:
            x, y, z = be["x"][1], be["y"][1], be["z"][1]
            lx, ly, lz = x - ox, y - oy, z - oz
            if not (0 <= lx < mask.shape[0] and 0 <= ly < mask.shape[1] and 0 <= lz < mask.shape[2]):
                continue
            bid = be["id"][1]
            if not mask[lx, ly, lz]:
                dropped_be[bid] += 1
                continue
            t = {k: v for k, v in be.items() if k not in ("x", "y", "z", "keepPacked")}
            src_items = t.get("Items")
            if src_items and not a.keep_items:
                items_stripped += sum(int(it.get("count", (3, 1))[1]) for it in src_items[1][1])
                del t["Items"]
            if bid in loot:
                t["LootTable"] = (8, loot[bid])
            if "LootTable" in t and t.get("Items") and t["Items"][1][1]:
                refuse(f"block entity {bid} at {x} {y} {z} has items AND a loot table (condition 6)")
            check_types((10, t), f"{bid}@{x},{y},{z}", bad)
            bes.append({"pos": [lx, ly, lz], "id": bid, "block": pal[int(cap_ids[lx, ly, lz])]["state"],
                        "nbt": to_json((10, t))[1]})
    if bad:
        refuse(f"{len(bad)} block-entity tag(s) the structure writer cannot write exactly (condition 6): {bad[:10]}")
    unused_loot = sorted(set(loot) - {b["id"] for b in bes})
    if unused_loot:
        refuse(f"--loot-table for {unused_loot}: no such block entity in the build")
    bes.sort(key=lambda b: b["pos"])

    # entities inside the build: listed, never placed (condition 10)
    ents = []
    for cx in range(ox >> 4, ((ox + mask.shape[0] - 1) >> 4) + 1):
        for cz in range(oz >> 4, ((oz + mask.shape[2] - 1) >> 4) + 1):
            for e in w.entities(cx, cz):
                p = e.get("Pos", [0, 0, 0])
                if ox <= p[0] < ox + mask.shape[0] and oy <= p[1] < oy + mask.shape[1] + 2 and oz <= p[2] < oz + mask.shape[2]:
                    ents.append({"id": e.get("id"), "pos": [round(float(v), 2) for v in p],
                                 **({"name": e["CustomName"]} if e.get("CustomName") else {})})

    side = -(-max(mask.shape[0], mask.shape[2]) // 32) * 32
    tiles = {f"{i}_{j}": int(mask[i * 32:(i + 1) * 32, :, j * 32:(j + 1) * 32].sum())
             for i in range(side // 32) for j in range(side // 32)}
    fluids = Counter(pal[int(i)]["state"] for i in cap_ids[mask].tolist()
                     if pbase[int(i)] in FLUIDS or "waterlogged=true" in pal[int(i)]["state"])
    info = {
        "tool": "capture_build.py", "tc": "", "world": str(world_dir),
        "read_box": {"x": [x0, x1 - 1], "y": [y0, y1 - 1], "z": [z0, z1 - 1]},
        "origin": [ox, oy, oz], "size": [int(v) for v in mask.shape],
        "world_box": {"x": [ox, ox + mask.shape[0] - 1], "y": [oy, oy + mask.shape[1] - 1], "z": [oz, oz + mask.shape[2] - 1]},
        "data_version": dv, "data_version_id": version_id, "palette_keys": keys, "chunks": sum(dvs.values()),
        "ground": sorted(ground), "pad_y": pad_y, "pad_y_local": pad_y - oy,
        "pad_y_histogram": dict(sorted(hist.most_common(6))), "connectivity": 26,
        "build_blocks": int(mask.sum()), "build_states": len({int(i) for i in cap_ids[mask].tolist()}),
        "palette_states": len(pal), "air_cells": int(air.sum()),
        "clusters": {"total": len(order), "kept": sorted(cid[k] for k in keep), "excluded": excluded,
                     "undecided_near": [c["id"] for c in near if c["decision"] == "UNDECIDED"],
                     "in_box_not_kept": sorted({int(v) for v in np.unique(clusters[(clusters >= 0) & ~mask])}),
                     "dropped_blocks": dropped_total,
                     "near": near, "near_rule": f"within {a.near} blocks of the kept box; each needs the user's "
                                                f"decision (--keep-cluster ID or --exclude-cluster ID)"},
        "structure_void_cells": int(void.sum()), "technical_blocks": tech,
        "replace": replace, "loot_tables": loot, "keep_items": bool(a.keep_items), "items_stripped": items_stripped,
        "block_entities": dict(Counter(b["id"] for b in bes)), "block_entities_dropped": dict(dropped_be),
        "fluids": dict(fluids),
        "entities_not_placed": ents, "entities_summary": dict(Counter(e["id"] for e in ents)),
        "tiles_32": {"side": side, "cells": tiles},
        "rotation": "random per copy (0, 90, 180 or 270 degrees), vanilla jigsaw behaviour",
    }
    return {"ids": cap_ids, "mask": mask, "air": air, "void": void, "clusters": clusters, "palette": pal, "bes": bes, "info": info,
            "all_ids": ids, "all_names": names, "bb": bb}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Capture a user's build from a LOCAL region copy")
    ap.add_argument("--world", required=True, help="folder holding region/ (+ entities/), copied read-only")
    ap.add_argument("--box", required=True, type=int, nargs=6, metavar=("X0", "Y0", "Z0", "X1", "Y1", "Z1"),
                    help="two opposite corners, inclusive")
    ap.add_argument("--out", required=True)
    ap.add_argument("--ground", default=None, help=f"comma list of terrain block ids (default {','.join(GROUND)})")
    ap.add_argument("--replace", action="append", help="OLD=NEW block id, applied by the generator (repeatable)")
    ap.add_argument("--keep-items", action="store_true", help="keep container contents (default: stripped)")
    ap.add_argument("--loot-table", action="append", help="BLOCK_ENTITY_ID=LOOT_TABLE (repeatable; default none)")
    ap.add_argument("--keep-cluster", action="append", type=int, help="also keep this listed cluster (the user's yes)")
    ap.add_argument("--exclude-cluster", action="append", type=int,
                    help="leave this listed cluster out, as the user decided (recorded in capture.json)")
    ap.add_argument("--near", type=int, default=8, help="list dropped clusters within this many blocks (default 8)")
    ap.add_argument("--pad-y", type=int, default=None, help="the terrain's top y (default: measured)")
    a = ap.parse_args(argv)
    world = Path(a.world).resolve()
    outp = Path(a.out).resolve()
    if outp == world or world in outp.parents:
        print(f"{TAG} ERROR: --out must not be inside the world copy {world}", file=sys.stderr)
        return 1
    try:
        cap = capture(a)
    except Refused as e:
        print(str(e), file=sys.stderr)
        return 1
    out = staging_dir(a.out, "capture_build")
    np.savez_compressed(out / "capture.npz", ids=cap["ids"], mask=cap["mask"], air=cap["air"], void=cap["void"],
                        clusters=cap["clusters"])
    (out / "palette.json").write_text(json.dumps(cap["palette"], indent=0), encoding="utf-8")
    (out / "block_entities.json").write_text(json.dumps(cap["bes"]), encoding="utf-8")
    (out / "capture.json").write_text(json.dumps(cap["info"], indent=1, default=str), encoding="utf-8")
    pics = previews(cap["ids"], [p["state"] for p in cap["palette"]], cap["mask"], out)
    record(out, "capture_build", ["capture.npz", "palette.json", "block_entities.json", "capture.json", *pics])
    i = cap["info"]
    print(f"{TAG} {i['build_blocks']} build blocks, {i['build_states']} states ({i['palette_states']} in the box), "
          f"{i['air_cells']} air cells, size {i['size']} at {i['origin']}, DataVersion {i['data_version']} "
          f"({i['data_version_id']}), pad y {i['pad_y']}")
    print(f"{TAG} block entities {i['block_entities']} (items stripped: {i['items_stripped']}); fluids {i['fluids']}")
    print(f"{TAG} clusters: {i['clusters']['total']} total, {len(i['clusters']['near'])} dropped within {a.near} "
          f"({sum(c['blocks'] for c in i['clusters']['near'])} blocks); kept {i['clusters']['kept']}, excluded "
          f"{i['clusters']['excluded']}, UNDECIDED {i['clusters']['undecided_near']}")
    print(f"{TAG} structure_void cells left alone: {i['structure_void_cells']}; technical blocks: "
          f"{ {k: v['cells'] for k, v in i['technical_blocks'].items()} }")
    print(f"{TAG} entities NOT placed: {i['entities_summary']}")
    print(f"{TAG} wrote {out} ({', '.join(['capture.npz', 'palette.json', 'block_entities.json', 'capture.json', *pics])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
