"""Prove a captured build came through: place the generated structure on throwaway 26.3 servers, read the region files
back, and score every cell against the SOURCE capture, not against the generator's model. (design review condition 7). `--proc` reads back a PROCEDURAL jigsaw structure instead: see the
an earlier version section at the end of this file.

    python capture_readback.py --capture CAPTURE_DIR --gen GEN_DIR [--runs place,fluid,immersed,natural]
        [--filler minecraft:end_stone] [--tick-seconds 30] [--json OUT.json]

CAPTURE_DIR is the capture_build.py folder the build came from (the reference); GEN_DIR is the jigsaw_new
--from-capture folder after `gen_<name>.py` ran (its zip, model.npz, model.json). The reference is NEVER the generator's
own copy in GEN_DIR/capture: a generator built from an edited capture must fail here (the negative case).

The reference, built from the capture alone:
  build cells    the source state, with the capture's --replace applied and waterlogged=false
  own air        the build's enclosed or roofed air (condition 2): air
  pocket air     every other cell of the capture box above the ground pad: air (the user's air-pocket ruling)
                 - only when the generator wrote the pocket (model.json "pocket"); a Nether capture defaults to
                 beard_box with no explicit pocket, and these cells are then not scored
  not decided    terrain at or below the pad, and structure_void cells (left alone)
  A cell where the SOURCE holds a non-ground block that the reference would expect as air is refused before any
  server runs, unless the capture records the user's decision to exclude its cluster (--exclude-cluster).
  The generator's own additions are scored as declared: containment cells (condition 5) must hold the containment
  block. The structure_void skin is not scored by cell; the immersed run proves what it does.

Runs (one 26.3 server at a time; exit 0 only if every run passes, 1 on a FAIL, 2 when a server cannot start):
  place     a superflat world whose layers fill the structure's whole height with --filler (a block the build does not
            use), so an omitted cell can never pass as a written one. The harness pins the structure's start height
            (absolute, no heightmap projection) in a test copy of the pack; templates, pools, processors and joins are
            the generated ones. `place structure`, then every cell is read back and scored, rotation-aware. Any
            mismatch FAILS. Every block entity is compared path by path with the capture, types included; the one
            allowed change is the decorated pot's sherds, list -> map, compared face by face in the order [back, left,
            right, front]; a key the capture does not have FAILS unless it is on a closed list (Items, and then only
            empty, unless the capture kept items). Any ERROR/WARN line in latest.log FAILS.
  fluid     the vanilla superflat with the structure floating above the ground; after --tick-seconds any lava or water
            outside the model's own fluid cells FAILS (condition 5: the build's own fluids are contained).
  immersed  a superflat world of lava over the structure's whole height: the skin must turn solid where it meets the
            lava; the lava one cell outside the model is set to air and back (a forced update at every face), and after
            --tick-seconds any fluid in a build, air or containment cell FAILS (the lava sea stays out), as
            does any other difference from the source, except a build fluid cell whose level the poured-on sea changed
            (lava stays lava; reported as fluid_level_changed_by_the_sea), and only up to the number of the capture's
            own NON-SOURCE fluid cells (14 lava[level=2] for the castle): over that it FAILS.
  natural   (Nether structures) a normal world with structure generation on. ONE castle per allowed biome (
            N1: the spawn-nearest castle alone passed while 6 of 25 castles stood in basalt deltas): `locate biome`, then
            `locate structure` from there and then from a 7 x 7 grid at 3,000 blocks until a castle whose START stands in
            that biome turns up (`locate biome` from its start reads 0 blocks; a biome with none FAILS); every castle is
            loaded, read back and judged. A biome tag other than #minecraft:is_nether is refused (it cannot be expanded here).
            FAILS if any castle is not found, on any non-air block in the build's OWN air except the
            vegetation signature (brown_mushroom, red_mushroom: at most VEG_CAP cells; chosen from measurements
            measured: vanilla vegetal_decoration runs after the strongholds step, and moving the step was measured
            worse), on any foreign
            block in a build or containment cell except the measured ore signature (netherrack -> magma_block, gravel,
            nether_quartz_ore, nether_gold_ore: ore features run after the strongholds step; at most ORE_CAP cells), or on a log
            ERROR/WARN. Every build miss is named with its states and position; pocket intrusions (terrain features,
            lava) are REPORTED with counts and positions. A non-Nether structure prints SKIPPED.

a procedural structure (every copy a different set of pieces; DESIGN.md T4, T6-T9, T12):

    python capture_readback.py --proc --zip PACK.zip --structure NS:ID [--runs read,nether-place,natural,immersed,ab,settle]
        [--world WORLD --dim overworld|the_nether] [--placed "X,Z;X,Z"] [--copies 8] [--key-loot NS:TABLE]
        [--may-overwrite POOL,...] [--empty-pools POOL,...] [--threshold 0.95] [--tick-seconds 30] [--json OUT.json]

  read          an existing world (no server): every copy whose saved structure start is in --world (natural
                generation), or with --placed, the copies `/place structure` put at those x,z (rebuilt, see below)
  nether-place  --copies copies by `execute in minecraft:the_nether run place structure`, each rebuilt and judged
  natural       one castle per allowed biome (the capture generator's search), judged from its saved piece list with judge_natural
  immersed      one copy placed in a superflat lava sea; after forced updates no decided non-fluid cell holds fluid
  ab            the same seed twice, the child pools emptied in the second (--empty-pools, default: every pool
                that holds no template of the start template's footprint): the terrain change outside the
                structure is reported, and the bare shell must still be sealed (no fluid in it, nothing in its air)
  settle        with natural: beside every redstone and fluid cell of the first castle an air cell is set to the
                poke block and back (RCON), and after --tick-seconds no block in the castle's box may differ
The reference for a copy is the composite of the pieces the GAME placed, read from the saved structure start's piece
list (structures.starts: location, position, rotation, bounding box) - never from marker blocks. `/place` saves NO
structure start (measured, an earlier version fixtures: 0 starts in 8 placed copies, 38 in the natural world), so a placed copy is
rebuilt by walking the pack's jigsaw graph from its start chunk, keeping at each jigsaw the candidate the world
matches (solid cells >= --threshold). Each template is loaded from the zip, turned, run through its element's
processors and overlaid in list order. A cell passes when the world holds the template state or an output its wear
rule could make of it (the weathered share is reported); structure_void and other ignored cells are not scored.
FAILS on: a decided cell that matches nothing (natural: judge_natural's rules); a REQUIRED piece missing (a jigsaw
whose pool, every alias target included, has no empty element and nothing attached: rooms, maze halves, mob slots,
caps, tiles), or attached only from the fallback; a key chest (--key-loot) missing; a block entity or loot table lost;
a mob theme mixed within a copy (random_group); a bar, pane, fence or wall whose sides disagree with its neighbours;
a fluid cell open below or at a side; a child piece rewriting an earlier piece's built cell (unless its pool is
--may-overwrite); a jigsaw or structure_void left in the world; any ERROR/WARN in latest.log.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import re
import shutil
import struct
import sys
import tempfile
import time
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "vendor"))
import jigsaw_capture as JC  # noqa: E402
import test_server  # noqa: E402
from anvil import nbt, region, states  # noqa: E402
from anvil.read_box import CW, read_box, rotate_state  # noqa: E402
from capture_build import AIRS, VOID, typed_chunk  # noqa: E402

TAG = "[capture_readback]"
AIR = "minecraft:air"
GAME_KEYS = {"x", "y", "z", "id", "keepPacked"}
CLASSES = ((0, "build"), (1, "own_air"), (3, "pocket_air"), (2, "containment"))
POT_FACES = ("back", "left", "right", "front")
# Ore features place after the strongholds step and replace netherrack (measured on two seeded castles: 3 and 5 cells)
# nether_gold_ore is the same ore-feature class as quartz; the cap allows for seeds
# (crimson_forest measured 7 of the old 8, so 8 would fail at random across seeds).
ORE_SIGNATURE = ("minecraft:netherrack", ("minecraft:magma_block", "minecraft:gravel", "minecraft:nether_quartz_ore",
                                          "minecraft:nether_gold_ore"))
ORE_CAP = 24
# probe points for the natural run's castle search, nearest the origin first (a 7 x 7 grid at 3,000 blocks)
SEARCH = sorted(((dx * 3000, dz * 3000) for dx in range(-3, 4) for dz in range(-3, 4)), key=lambda v: (v[0] ** 2 + v[1] ** 2, v))
NETHER_BIOMES = ("minecraft:nether_wastes", "minecraft:crimson_forest", "minecraft:warped_forest",
                 "minecraft:soul_sand_valley", "minecraft:basalt_deltas")      # #minecraft:is_nether in 26.3
# Mushrooms decorate after strongholds and grow in the castle's dark rooms (measured: 16 at the seeded castle). Allowed
# in the build's own air up to VEG_CAP ; any other block there still FAILS.
VEG_SIGNATURE = ("minecraft:brown_mushroom", "minecraft:red_mushroom")
VEG_CAP = 32


class Fail(Exception):
    pass


# ---------------------------------------------------------------- the reference, from the SOURCE capture only
def reference(cap: dict, pocket: bool = True) -> dict:
    """Expected canonical state per capture-local cell: an index into `pal`, or -1 where the source does not decide.
    Built from capture.npz, palette.json and capture.json alone. Refuses (Fail) a source block it would expect as air
    whose cluster the user did not exclude. pocket=False: the generator wrote no air pocket, so the
    pocket cells are not decided."""
    pocket_on = pocket
    info = cap["info"]
    repl = info.get("replace", {})
    pal = []
    for e in cap["palette"]:
        name, _ = JC.parse_state(e["state"])
        pal.append(JC.dry(states.canonical_str(repl[name]) if name in repl else e["state"]))
    if AIR not in pal:
        pal.append(AIR)
    air = pal.index(AIR)
    ids, mask, own = cap["ids"].astype(np.int64), cap["mask"], cap["air"] & ~cap["mask"]
    exp = np.full(ids.shape, -1, np.int64)
    cls = np.full(ids.shape, -1, np.int64)
    exp[mask] = ids[mask]
    cls[mask] = 0
    above = np.zeros(ids.shape, bool)
    above[:, max(0, info["pad_y_local"] + 1):, :] = True
    pocket_all = ~mask & ~own & above & ~cap["void"]
    # without the explicit pocket (beard_box clears the box instead) those cells are not scored, but a source block there
    # is still lost from the structure, so the user-decision rule below looks at them either way
    pocket = pocket_all if pocket_on else np.zeros(ids.shape, bool)
    exp[own] = air
    cls[own] = 1
    exp[pocket] = air
    cls[pocket] = 3
    ground = set(info.get("ground", [])) | set(AIRS)
    srcblock = np.array([JC.parse_state(e["state"])[0] not in ground and JC.parse_state(e["state"])[0] != VOID
                         for e in cap["palette"]])[ids]
    excluded = set(info.get("clusters", {}).get("excluded", []))
    clash = (own | pocket_all) & srcblock
    undecided = clash & ~np.isin(cap["clusters"], sorted(excluded) or [-2])
    if undecided.any():
        o = np.array(info["origin"])
        cells = np.argwhere(undecided)
        what = Counter((cap["palette"][int(ids[tuple(c)])]["state"], int(cap["clusters"][tuple(c)])) for c in cells)
        raise Fail(f"{len(cells)} cells where the SOURCE holds a block the reference would expect as air, in clusters "
                   f"with no user decision (give --keep-cluster or --exclude-cluster to capture_build): "
                   f"{[[s, c, n] for (s, c), n in what.most_common(6)]}, e.g. world {(cells[:3] + o).tolist()}")
    return {"pal": pal, "exp": exp, "cls": cls, "air": air, "mask": mask,
            "excluded_air_cells": int((clash & ~undecided).sum())}


def model_cells(ref: dict, gen: dict):
    """(model coords N x 3, expected pal index N, class N: 0 build, 1 own air, 3 pocket air, 2 containment)."""
    d = np.array(gen["capture_to_model"])
    loc = np.argwhere(ref["exp"] >= 0)
    want = ref["exp"][loc[:, 0], loc[:, 1], loc[:, 2]]
    cls = ref["cls"][loc[:, 0], loc[:, 1], loc[:, 2]]
    m = loc + d
    cont = np.array(gen["contained_cells"], np.int64).reshape(-1, 3)
    if len(cont):
        cs = states.canonical_str(gen["contain"])
        if cs not in ref["pal"]:
            ref["pal"].append(cs)
        ci = ref["pal"].index(cs)
        # a containment cell is never a source build or air cell (the generator only fills OMIT faces)
        key = {tuple(v) for v in m.tolist()}
        clash = [tuple(v) for v in cont.tolist() if tuple(v) in key]
        if clash:
            raise Fail(f"{len(clash)} containment cells sit on cells the source decides, e.g. {clash[:3]}")
        m = np.concatenate([m, cont])
        want = np.concatenate([want, np.full(len(cont), ci)])
        cls = np.concatenate([cls, np.full(len(cont), 2)])
    return m, want, cls


def to_world(m, rot, origin, root_xz):
    """Model cells -> world, for the start piece placed at origin (x, y0, z) turned rot clockwise quarter turns."""
    x, z = m[:, 0] - root_xz[0], m[:, 2] - root_xz[1]
    for _ in range(rot % 4):
        x, z = -z, x
    return x + origin[0], m[:, 1] + origin[1], z + origin[2]


def extent(gen: dict) -> int:
    side, r = gen["shape_padded"], gen["root_xz"]
    return int(max(r[0], side - 1 - r[0], r[1], side - 1 - r[1])) + 2


def score(W, wnames, box0, m, want, cls, pal, rot, origin, root_xz):
    """Compare every expected cell with the world under one rotation and origin. Returns (result, ok, got names)."""
    wx, wy, wz = to_world(m, rot, origin, root_xz)
    ix, iy, iz = wx - box0[0], wy - box0[1], wz - box0[2]
    inside = (ix >= 0) & (ix < W.shape[0]) & (iy >= 0) & (iy < W.shape[1]) & (iz >= 0) & (iz < W.shape[2])
    lut = {}
    w2u = np.array([lut.setdefault(n, len(lut)) for n in wnames] or [0])
    rp = [rotate_state(s, rot) for s in pal]
    e2u = np.array([lut.setdefault(s, len(lut)) for s in rp])
    got = np.full(len(m), -1, np.int64)
    got[inside] = w2u[W[ix[inside], iy[inside], iz[inside]]]
    exp = e2u[want]
    ok = got == exp
    inv = {v: k for k, v in lut.items()}
    res = {"rotation_deg": 90 * (rot % 4), "origin": [int(v) for v in origin], "matched": int(ok.sum()),
           "cells": int(len(m)), "outside_read_box": int((~inside).sum())}
    for c, name in CLASSES:
        sel = cls == c
        res[name] = f"{int(ok[sel].sum())}/{int(sel.sum())}"
    miss = Counter((inv[int(a)], inv.get(int(b), "<outside>")) for a, b in zip(exp[~ok], got[~ok]))
    res["top_misses"] = [[a, b, n] for (a, b), n in miss.most_common(8)]
    return res, ok, (exp, got, inv, (wx, wy, wz))


def tiles_ok(m, ok, cls, tile):
    """Per tile (model x // tile, z // tile): the share of its build cells that matched."""
    sel = cls == 0
    keys = [f"{a}_{b}" for a, b in zip((m[sel, 0] // tile).tolist(), (m[sel, 2] // tile).tolist())]
    t, good = Counter(keys), Counter(k for k, o in zip(keys, ok[sel].tolist()) if o)
    return {k: round(good[k] / t[k], 4) for k in sorted(t)}


# ---------------------------------------------------------------- block entities, path by path
def flat(tag, path=""):
    """{path: (type, value)} for every scalar leaf and every EMPTY list/compound of a typed tag ([type, value] JSON or
    (type, value) tuple). List elements are indexed, so order counts."""
    tid, v = tag
    if tid == 10:
        if not v:
            return {path: (10, "{}")}
        out = {}
        for k, x in v.items():
            out.update(flat(x, f"{path}.{k}" if path else k))
        return out
    if tid == 9:
        et, items = v
        if not items:
            return {path: (9, "[]")}
        out = {}
        for i, x in enumerate(items):
            out.update(flat((et, x), f"{path}[{i}]"))
        return out
    if tid in (7, 11, 12):
        return {path: (tid, tuple(int(i) for i in v))}
    return {path: (tid, v)}


def sherds(exp, placed):
    """The one allowed upgrade: a 26.2 pot's sherds list [back, left, right, front] -> 26.3's map of faces."""
    fails = []
    want = list(exp[1][1])
    faces = placed[1]
    if len(want) != 4:
        fails.append(f"sherds: the capture has {len(want)} sherds, not 4")
    for face, w in zip(POT_FACES, want):
        f = faces.get(face)
        got = None
        if f is not None and f[0] == 10 and "id" in f[1] and set(f[1]) == {"id"}:
            got = f[1]["id"][1]
        elif f is not None and f[0] == 8:
            got = f[1]
        if f is None and w == "minecraft:brick":
            continue        # a plain face may be left out of the map (unmeasured; no castle pot has one)
        if got != w:
            fails.append(f"sherds.{face}: want {w}, got {None if f is None else json.dumps(f)[:80]}")
    extra = sorted(set(faces) - set(POT_FACES))
    if extra:
        fails.append(f"sherds: unknown faces {extra}")
    return fails


def compare_be(expected: dict, placed: dict, items_allowed: bool = False):
    """expected: capture typed JSON {key: [type, value]}; placed: the chunk's typed compound {key: (type, value)}.
    Returns (failures, notes)."""
    fails, notes = [], []
    exp, pl = dict(expected), dict(placed)
    if "sherds" in exp and exp["sherds"][0] == 9 and "sherds" in pl and pl["sherds"][0] == 10:
        fails += sherds(exp.pop("sherds"), pl.pop("sherds"))
        notes.append("sherds: list -> map, face by face")
    fe, fp = flat((10, exp)), flat((10, pl))
    for path, tv in fe.items():
        if path not in fp:
            if tv in ((9, "[]"), (10, "{}")):
                notes.append(f"{path}: empty, omitted by the game")
            else:
                fails.append(f"{path}: LOST {tv}")
        elif tuple(fp[path]) != tuple(tv):
            fails.append(f"{path}: CHANGED {tv} -> {fp[path]}")
    for path in sorted(set(fp) - set(fe)):
        top = re.split(r"[.\[]", path, maxsplit=1)[0]
        if top in GAME_KEYS:
            continue
        if top == "Items" and path == "Items" and fp[path] == (9, "[]"):
            notes.append("Items: [] added by the game")
            continue
        fails.append(f"{path}: ADDED {fp[path]}" + ("" if top != "Items" or items_allowed else
                                                    " (items came back into a container the capture emptied)"))
    return fails, notes


def placed_bes(world_dir, box0, box1):
    w = region.World(world_dir)
    out = {}
    for cx in range(box0[0] >> 4, ((box1[0] - 1) >> 4) + 1):
        for cz in range(box0[2] >> 4, ((box1[2] - 1) >> 4) + 1):
            ch = typed_chunk(w, cx, cz)
            if ch is None:
                continue
            for be in ch[1].get("block_entities", (9, (10, [])))[1][1]:
                out[(be["x"][1], be["y"][1], be["z"][1])] = be
    return out


# ---------------------------------------------------------------- the server runs
def test_zip(src: Path, dst: Path, ns: str, pack: str, start_y: int) -> Path:
    """The generated pack with the structure's start pinned to an absolute height and no heightmap projection (so a
    run controls where the structure sits). Templates, pools, processors, joins and the structure set are untouched."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in zin.namelist():
            data = zin.read(n)
            if n == f"data/{ns}/worldgen/structure/{pack}.json":
                s = json.loads(data)
                s["start_height"] = {"type": "minecraft:constant", "value": {"absolute": start_y}}
                s.pop("project_start_to_heightmap", None)
                data = json.dumps(s, indent=1).encode()
            zout.writestr(n, data)
    return dst


def place(srv, ns, pack, x, z, e, dim=""):
    pre = f"execute in {dim} run " if dim else ""
    r = srv.rcon(f"{pre}forceload add {x - e} {z - e} {x + e} {z + e}")
    if "Marked" not in r and "already" not in r.lower():
        raise Fail(f"forceload refused: {r.strip()[:200]}")
    t0 = time.time()
    while True:
        r = srv.rcon(f"{pre}place structure {ns}:{pack} {x} 0 {z}")
        if "Generated" in r or time.time() - t0 > 180:
            break
        time.sleep(5)
    if "Generated" not in r:
        raise Fail(f"place structure failed: {r.strip()[:300]}")
    return r.strip()


def best_fit(W, names, box0, m, want, cls, pal, origin_xz, y0s, root_xz):
    best = None
    for rot in range(4):
        for y0 in y0s:
            res, ok, detail = score(W, names, box0, m, want, cls, pal, rot, (origin_xz[0], y0, origin_xz[1]), root_xz)
            if best is None or res["matched"] > best[0]["matched"]:
                best = (res, ok, rot, y0, detail)
    return best


# The server's lag warning carries a changing millisecond count, so test_server's exact-text BENIGN list cannot hold it.
# It says the machine was slow generating a deep world, nothing about the pack; it is reported, never counted.
LAG = "Can't keep up! Is the server overloaded?"


def log_lines(srv):
    """(counted ERROR/WARN lines, lag lines reported only)."""
    lines = test_server.load_errors(srv.log())
    lag = [ln for ln in lines if ln.split("]: ", 1)[-1].startswith(LAG)]
    return [ln for ln in lines if ln not in lag], lag


def model_fluids(gdir, gen):
    B = np.load(gdir / "model.npz")["B"]
    fl = [i for i, s in enumerate(gen["palette"]) if s and JC.is_fluid(s)]
    return B, np.argwhere(np.isin(B, fl))


def run_place(ref, gen, gdir, a, report):
    H = gen["shape"][1]
    y0 = -60                                     # model y=0 lands here (start height y0 + 1; ground-level delta 1)
    top = y0 + H + 2
    filler = a.filler
    m, want, cls = model_cells(ref, gen)               # may add the containment block to ref["pal"]
    used = {JC.parse_state(s)[0] for s in ref["pal"]}
    if filler in used:
        raise Fail(f"--filler {filler} is in the build's palette: an omitted cell could pass as written")
    layers = [("minecraft:bedrock", 1), (filler, top - (-63) + 1)]
    with tempfile.TemporaryDirectory(prefix="dpk_r10_") as td:
        z = test_zip(gdir / gen["zip"], Path(td) / gen["zip"], gen["ns"], gen["pack"], y0 + 1)
        e = extent(gen)
        with test_server.boot(z, timeout=600, flat_layers=layers) as srv:
            resp = place(srv, gen["ns"], gen["pack"], 0, 0, e)
            time.sleep(5)
            srv.rcon("save-all flush")
            time.sleep(8)
            errs, lag = log_lines(srv)
        world = test_server.RUN / "world"
        box0, box1 = (-e, y0 - 3, -e), (e + 1, y0 + H + 3, e + 1)
        W, names = read_box(world, box0[0], box1[0], box0[1], box1[1], box0[2], box1[2])
        res, ok, rot, yy, _ = best_fit(W, names, box0, m, want, cls, ref["pal"], (0, 0), (y0 - 1, y0, y0 + 1),
                                       gen["root_xz"])
        res["place"] = resp
        res["filler"] = filler
        res["filler_top_y"] = top
        res["excluded_source_cells_scored_as_air"] = ref["excluded_air_cells"]
        res["tiles_build_ok"] = tiles_ok(m, ok, cls, gen["tile"])
        pbe = placed_bes(world, box0, box1)
        d = np.array(gen["capture_to_model"])
        be_fail, be_note, be_ok = [], Counter(), 0
        for b in ref["bes"]:
            mm = np.array([b["pos"]]) + d
            wx, wy, wz = to_world(mm, rot, (0, yy, 0), gen["root_xz"])
            at = (int(wx[0]), int(wy[0]), int(wz[0]))
            p = pbe.get(at)
            if p is None:
                be_fail.append(f"{b['id']} at {at}: no block entity placed")
                continue
            if p["id"][1] != b["id"]:
                be_fail.append(f"{b['id']} at {at}: placed {p['id'][1]}")
                continue
            f, n = compare_be(b["nbt"], p, ref["items_allowed"](b["id"]))
            be_fail += [f"{b['id']} at {at}: {x}" for x in f]
            for x in n:
                be_note[f"{b['id']}: {x}"] += 1
            be_ok += not f
        res["block_entities"] = f"{be_ok}/{len(ref['bes'])} path by path"
        res["block_entity_failures"] = be_fail[:20]
        res["block_entity_notes"] = dict(be_note)
        res["log_errors"] = errs[:20]
        res["log_lag_lines"] = len(lag)
    report["place"] = res
    fails = []
    if res["matched"] != res["cells"]:
        fails.append(f"{res['cells'] - res['matched']} cells differ from the source")
    if be_fail:
        fails.append(f"{len(be_fail)} block-entity failures")
    if errs:
        fails.append(f"{len(errs)} ERROR/WARN lines in latest.log")
    return fails


def run_fluid(ref, gen, gdir, a, report):
    H = gen["shape"][1]
    y0 = -61 + 30                                # floats 30 blocks over the vanilla superflat's grass (y -61)
    B, fm = model_fluids(gdir, gen)
    with tempfile.TemporaryDirectory(prefix="dpk_r10_") as td:
        z = test_zip(gdir / gen["zip"], Path(td) / gen["zip"], gen["ns"], gen["pack"], y0 + 1)
        m, want, cls = model_cells(ref, gen)
        e = extent(gen)
        with test_server.boot(z, timeout=600) as srv:
            resp = place(srv, gen["ns"], gen["pack"], 0, 0, e)
            time.sleep(a.tick_seconds)
            srv.rcon("save-all flush")
            time.sleep(8)
            errs, lag = log_lines(srv)
        world = test_server.RUN / "world"
        box0, box1 = (-e, -64, -e), (e + 1, y0 + H + 3, e + 1)
        W, names = read_box(world, box0[0], box1[0], box0[1], box1[1], box0[2], box1[2])
        res, ok, rot, yy, _ = best_fit(W, names, box0, m, want, cls, ref["pal"], (0, 0), (y0 - 1, y0, y0 + 1),
                                       gen["root_xz"])
        wx, wy, wz = to_world(fm, rot, (0, yy, 0), gen["root_xz"])
        own = np.zeros(W.shape, bool)
        own[wx - box0[0], wy - box0[1], wz - box0[2]] = True
        isfl = np.array([JC.is_fluid(n) for n in names])
        wf = isfl[W]
        leak = wf & ~own
        res.pop("top_misses", None)
        res["place"] = resp
        res["tick_seconds"] = a.tick_seconds
        res["model_fluid_cells"] = int(len(fm))
        res["fluid_cells_after_ticks"] = int(wf.sum())
        res["fluid_outside_model"] = int(leak.sum())
        res["leak_states"] = Counter(names[int(i)] for i in W[leak].tolist()).most_common(5)
        res["leak_sample"] = [[int(v[0]) + box0[0], int(v[1]) + box0[1], int(v[2]) + box0[2]] for v in np.argwhere(leak)[:5]]
        res["log_errors"] = errs[:20]
        res["log_lag_lines"] = len(lag)
    report["fluid"] = res
    fails = []
    if res["fluid_outside_model"]:
        fails.append(f"{res['fluid_outside_model']} fluid cells outside the model's fluid cells after {a.tick_seconds}s")
    if errs:
        fails.append(f"{len(errs)} ERROR/WARN lines in latest.log")
    return fails


def sea_level_changes(ok, exp, got, inv, pal, want, cls):
    """The immersed run's one exemption: a build fluid cell that is still the same fluid but at another level. Capped at
    the capture's own non-source fluid cells (a source block never legitimately changes). Returns (cells, cap, within)."""
    miss = np.nonzero(~ok)[0]
    fbase = lambda i, arr: inv.get(int(arr[i]), "").split("[")[0]    # noqa: E731
    level = [i for i in miss if fbase(i, exp) == fbase(i, got) and JC.is_fluid(inv.get(int(exp[i]), ""))]
    nonsource = [i for i, s in enumerate(pal) if JC.is_fluid(s) and JC.parse_state(s)[1].get("level", "0") != "0"]
    cap_n = int(np.isin(want[cls == 0], nonsource).sum())
    return level, cap_n, len(level) <= cap_n


def run_immersed(ref, gen, gdir, a, report):
    """the structure placed inside a lava sea; the skin must seal every face."""
    H = gen["shape"][1]
    y0 = -60
    top = y0 + H + 2
    B, _ = model_fluids(gdir, gen)
    void = gen["palette"].index(VOID) if VOID in gen["palette"] else -1
    skin = np.argwhere(B == void)
    m, want, cls = model_cells(ref, gen)
    layers = [("minecraft:bedrock", 1), ("minecraft:lava", top - (-63) + 1)]
    with tempfile.TemporaryDirectory(prefix="dpk_r10_") as td:
        z = test_zip(gdir / gen["zip"], Path(td) / gen["zip"], gen["ns"], gen["pack"], y0 + 1)
        e = extent(gen)
        with test_server.boot(z, timeout=600, flat_layers=layers) as srv:
            resp = place(srv, gen["ns"], gen["pack"], 0, 0, e)
            time.sleep(3)
            srv.rcon("save-all flush")
            time.sleep(5)
            W, names = read_box(test_server.RUN / "world", -e, e + 1, y0 - 3, top + 2, -e, e + 1)
            box0 = (-e, y0 - 3, -e)
            res, ok, rot, yy, _ = best_fit(W, names, box0, m, want, cls, ref["pal"], (0, 0), (y0 - 1, y0, y0 + 1),
                                           gen["root_xz"])
            # the forced update: the lava one cell outside the model's box, on every side and on top, to air and back
            S = gen["shape"]                     # the model's own extent (B is padded to whole tiles)
            corners = np.array([[x, y, zz] for x in (0, S[0] - 1) for y in (0, S[1] - 1) for zz in (0, S[2] - 1)])
            cx, cy, cz = to_world(corners, rot, (0, yy, 0), gen["root_xz"])
            lo = (int(cx.min()) - 1, int(cy.min()), int(cz.min()) - 1)
            hi = (int(cx.max()) + 1, int(cy.max()) + 1, int(cz.max()) + 1)
            shells = [(lo[0], lo[1], lo[2], lo[0], hi[1] - 1, hi[2]), (hi[0], lo[1], lo[2], hi[0], hi[1] - 1, hi[2]),
                      (lo[0], lo[1], lo[2], hi[0], hi[1] - 1, lo[2]), (lo[0], lo[1], hi[2], hi[0], hi[1] - 1, hi[2]),
                      (lo[0], hi[1], lo[2], hi[0], hi[1], hi[2])]
            nudged = 0
            for f in shells:
                box = " ".join(map(str, f))
                r1 = srv.rcon(f"fill {box} minecraft:air replace minecraft:lava")
                srv.rcon(f"fill {box} minecraft:lava replace minecraft:air")
                hit = re.search(r"filled (\d+)", r1)
                nudged += int(hit.group(1)) if hit else 0
            time.sleep(a.tick_seconds)
            srv.rcon("save-all flush")
            time.sleep(8)
            errs, lag = log_lines(srv)
        W, names = read_box(test_server.RUN / "world", -e, e + 1, y0 - 3, top + 2, -e, e + 1)
        res, ok, rot2, yy2, (exp, got, inv, (wx, wy, wz)) = best_fit(W, names, box0, m, want, cls, ref["pal"], (0, 0),
                                                                     (yy,), gen["root_xz"])
        isfl = np.array([JC.is_fluid(n) for n in names])
        inside = (wx - box0[0] >= 0) & (wx - box0[0] < W.shape[0]) & (wz - box0[2] >= 0) & (wz - box0[2] < W.shape[2])
        fl = np.zeros(len(m), bool)
        fl[inside] = isfl[W[wx[inside] - box0[0], wy[inside] - box0[1], wz[inside] - box0[2]]]
        wantfl = np.array([JC.is_fluid(s) for s in ref["pal"]])[want]
        bad = fl & ~wantfl
        sx, sy, sz = to_world(skin, rot2, (0, yy2, 0), gen["root_xz"])
        sk = Counter(names[int(i)].split("[")[0] for i in W[sx - box0[0], sy - box0[1], sz - box0[2]].tolist())
        res["place"] = resp
        res["lava_layers_top_y"] = top
        # The harness fills every cell the structure leaves alone with lava, including the build's open courtyards (a
        # natural cavern holds air there). A build FLUID cell may then change level under the sea poured on it (measured:
        # 2 lava[level=2] -> lava[level=8]); that is the harness, not a leak, and it is counted apart. Every other
        # difference still FAILS.
        level, cap_n, within = sea_level_changes(ok, exp, got, inv, ref["pal"], want, cls)
        res["fluid_level_changed_by_the_sea"] = len(level)
        res["fluid_level_change_cap"] = cap_n
        res["skin_cells"] = int(len(skin))
        res["skin_cells_hold"] = sk.most_common(4)
        res["forced_updates"] = nudged
        res["tick_seconds"] = a.tick_seconds
        res["fluid_in_rooms_pocket_build"] = {name: int((bad & (cls == c)).sum()) for c, name in CLASSES}
        res["fluid_sample"] = [[int(wx[i]), int(wy[i]), int(wz[i])] for i in np.nonzero(bad)[0][:5]]
        res["log_errors"] = errs[:20]
        res["log_lag_lines"] = len(lag)
    report["immersed"] = res
    fails = []
    if bad.any():
        fails.append(f"{int(bad.sum())} build, air or containment cells hold a fluid after {a.tick_seconds}s in lava")
    exempt = res["fluid_level_changed_by_the_sea"] if within else 0
    if not within:
        fails.append(f"{res['fluid_level_changed_by_the_sea']} fluid cells changed level in the lava sea, over the cap "
                     f"{res['fluid_level_change_cap']} (the capture's own non-source fluid cells)")
    if res["matched"] + exempt != res["cells"]:
        fails.append(f"{res['cells'] - res['matched'] - exempt} cells differ from the source in the lava sea")
    if errs:
        fails.append(f"{len(errs)} ERROR/WARN lines in latest.log")
    return fails


def judge_natural(ok, cls, exp, got, inv, wxyz):
    """the natural run's verdict. FAIL on any non-air block in the build's OWN air and on any foreign block
    in a build or containment cell, except the ore signature (at most ORE_CAP cells); name every build miss; report
    pocket intrusions. Returns (report fields, failures)."""
    wx, wy, wz = wxyz
    res = {}
    misses = []
    for i in np.nonzero(~ok & ((cls == 0) | (cls == 2)))[0].tolist():
        misses.append({"world": [int(wx[i]), int(wy[i]), int(wz[i])], "want": inv[int(exp[i])],
                       "got": inv.get(int(got[i]), "<outside>")})
    ore = [x for x in misses if x["want"] == ORE_SIGNATURE[0] and x["got"].split("[")[0] in ORE_SIGNATURE[1]]
    foreign = [x for x in misses if x not in ore]
    own_miss = np.nonzero(~ok & (cls == 1))[0]
    own_veg = [i for i in own_miss if inv.get(int(got[i]), "").split("[")[0] in VEG_SIGNATURE]
    own_bad = np.array([i for i in own_miss if i not in set(own_veg)], np.int64)
    pocket_bad = np.nonzero(~ok & (cls == 3))[0]
    res["build_misses"] = misses[:60]
    res["build_misses_ore_signature"] = len(ore)
    res["build_misses_foreign"] = len(foreign)
    res["own_air_intrusions"] = Counter(inv.get(int(got[i]), "<outside>").split("[")[0] for i in own_bad).most_common()
    res["own_air_intrusion_sample"] = [[int(wx[i]), int(wy[i]), int(wz[i])] for i in own_bad[:20]]
    res["own_air_vegetation_signature"] = Counter(inv[int(got[i])].split("[")[0] for i in own_veg).most_common()
    res["own_air_vegetation_sample"] = [[int(wx[i]), int(wy[i]), int(wz[i])] for i in own_veg[:20]]
    res["pocket_intrusions"] = Counter(inv.get(int(got[i]), "<outside>").split("[")[0] for i in pocket_bad).most_common()
    res["pocket_intrusion_sample"] = [[int(wx[i]), int(wy[i]), int(wz[i]), inv.get(int(got[i]), "?").split("[")[0]]
                                      for i in pocket_bad[:25]]
    fails = []
    if len(own_bad):
        fails.append(f"{len(own_bad)} blocks in the build's own air: {res['own_air_intrusions'][:5]}")
    if foreign:
        fails.append(f"{len(foreign)} foreign blocks in build or containment cells: {foreign[:5]}")
    if len(own_veg) > VEG_CAP:
        fails.append(f"{len(own_veg)} mushrooms in the build's own air, over the cap {VEG_CAP}")
    if len(ore) > ORE_CAP:
        fails.append(f"{len(ore)} ore-feature replacements in the build, over the cap {ORE_CAP}")
    return res, fails


def natural_biomes(gen) -> list:
    """The biomes the natural run must cover: the structure's list, or #minecraft:is_nether expanded (N1)."""
    b = gen.get("biomes")
    if isinstance(b, list):
        return list(b)
    if b == "#minecraft:is_nether":
        return list(NETHER_BIOMES)
    raise Fail(f"the natural run cannot expand the biome tag {b!r}: give the structure a biome list")


def _xz(r):
    h = re.search(r"\[(-?\d+), [^,]+, (-?\d+)\]", r)
    return (int(h.group(1)), int(h.group(2))) if h else None


def locate_per_biome(srv, dim, sid, biomes, start_y):
    """One structure START per biome, found through RCON (N1; factored out of run_natural for an earlier version, T16).
    Returns (sites {(x, z): {requested_biomes, probe, locate}}, biomes left uncovered, probes, starts seen)."""
    # The castle nearest a biome point often stands in another biome (measured: 4 of 5 biome points led to the spawn
    # castle). So: the located biome points first, then a 7 x 7 grid at 3,000 blocks (the castles stand about that
    # far apart once the biome and exclusion rules thin them), nearest first; each new castle is tested against the
    # biomes still uncovered (`locate biome` from its start reads 0 blocks when the start stands in it), until every
    # allowed biome has its castle. A biome with none FAILS.
    sites, points = {}, []
    for b in biomes:
        bp = _xz(srv.rcon(f"execute in {dim} run locate biome {b}"))
        if bp:
            points.append(bp)
    points += [p for p in SEARCH if p not in points]
    todo, seen, probes = list(biomes), set(), 0
    for px, pz in points:
        if not todo:
            break
        probes += 1
        rs = srv.rcon(f"execute in {dim} positioned {px} 64 {pz} run locate structure {sid}")
        sp = _xz(rs)
        if sp is None or sp in seen:
            continue
        seen.add(sp)
        for b in list(todo):
            t = srv.rcon(f"execute in {dim} positioned {sp[0]} {start_y} {sp[1]} run locate biome {b}")
            if "(0 blocks away)" in t:
                sites.setdefault(sp, {"requested_biomes": [], "probe": [px, pz], "locate": rs.strip()[:160]})
                sites[sp]["requested_biomes"].append(b)
                todo.remove(b)
                break
    return sites, todo, probes, seen


def run_natural(ref, gen, gdir, a, report):
    if not gen.get("nether"):
        report["natural"] = {"SKIPPED": "the natural run is implemented for Nether structures (constant start height)"}
        return None
    dim = "minecraft:the_nether"
    y0 = gen["start_y"] - 1
    H = gen["shape"][1]
    m, want, cls = model_cells(ref, gen)
    e = extent(gen)
    biomes = natural_biomes(gen)
    fails, out = [], {"biomes": biomes, "castles": []}
    with test_server.boot(gdir / gen["zip"], timeout=600, structures=True) as srv:
        sites, todo, probes, seen = locate_per_biome(srv, dim, f"{gen['ns']}:{gen['pack']}", biomes, gen["start_y"])
        out["probes"], out["castles_seen"] = probes, len(seen)
        for b in todo:
            fails.append(f"{b}: no castle starting in this biome among {len(seen)} castles from {probes} probes")
        for (ox, oz), site in sites.items():
            near = {}
            for other in ("minecraft:fortress", "minecraft:bastion_remnant"):
                q = srv.rcon(f"execute in {dim} positioned {ox} 64 {oz} run locate structure {other}")
                dist = re.search(r"\((\d+) blocks away\)", q)
                near[other] = int(dist.group(1)) if dist else q.strip()[:80]
            site["nearest_from_castle"] = near
            site["forceload"] = srv.rcon(f"execute in {dim} run forceload add {ox - e} {oz - e} {ox + e} {oz + e}").strip()[:120]
        time.sleep(a.natural_wait + 30 * max(0, len(sites) - 1))
        srv.rcon("save-all flush")
        time.sleep(10)
        errs, lag = log_lines(srv)
    nd = test_server.RUN / "world" / "dimensions" / "minecraft" / "the_nether"
    w = region.World(nd)
    for (ox, oz), site in sites.items():
        box0, box1 = (ox - e, y0 - 3, oz - e), (ox + e + 1, min(y0 + H + 3, 128), oz + e + 1)
        W, names = read_box(nd, box0[0], box1[0], box0[1], box1[1], box0[2], box1[2])
        res, ok, rot, yy, (exp, got, inv, (wx, wy, wz)) = best_fit(W, names, box0, m, want, cls, ref["pal"], (ox, oz),
                                                                   (y0 - 1, y0, y0 + 1), gen["root_xz"])
        res.update(site)
        res["start_biome"] = w.biome(ox, y0 + 1, oz)
        res["covers"] = [b for b in site["requested_biomes"] if b == res["start_biome"]]
        res["tiles_build_ok"] = tiles_ok(m, ok, cls, gen["tile"])
        verdict, nfails = judge_natural(ok, cls, exp, got, inv, (wx, wy, wz))
        res.update(verdict)
        low = {k: v for k, v in res["tiles_build_ok"].items() if v < 0.5}
        if low:
            nfails.append(f"tiles not attached (build cells matched under half): {low}")
        res["verdict"] = "PASS" if not nfails else "FAIL - " + "; ".join(map(str, nfails))
        out["castles"].append(res)
        fails += [f"castle at ({ox}, {oz}) [{res['start_biome']}]: {x}" for x in nfails]
    out["covered_biomes"] = sorted({c["start_biome"] for c in out["castles"]})
    out["log_errors"] = errs[:20]
    out["log_lag_lines"] = len(lag)
    report["natural"] = out
    if errs:
        fails.append(f"{len(errs)} ERROR/WARN lines in latest.log")
    return fails


def load_gen(gdir: Path, ref_info: dict) -> dict:
    mj = gdir / "model.json"
    if not mj.is_file():
        raise Fail(f"{gdir} has no model.json: run gen_<name>.py first")
    gen = json.loads(mj.read_text(encoding="utf-8"))
    if gen["capture_box"] != ref_info["world_box"]:
        raise Fail(f"the generator's capture box {gen['capture_box']} is not the reference's {ref_info['world_box']}")
    if gen["data_version"] != ref_info["data_version"]:
        raise Fail(f"DataVersion {gen['data_version']} vs the reference's {ref_info['data_version']}")
    B = np.load(gdir / "model.npz")["B"]
    gen["shape_padded"] = int(B.shape[0])
    gen["root_xz"] = [gen["root"][0] * gen["tile"], gen["root"][1] * gen["tile"]]
    return gen


RUNS = {"place": run_place, "fluid": run_fluid, "immersed": run_immersed, "natural": run_natural}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--proc" in argv:                         # a procedural structure, read through its pack's pieces
        argv.remove("--proc")
        return proc_main(argv)
    ap = argparse.ArgumentParser(description="Place a captured build on 26.3 and score it against the source capture")
    ap.add_argument("--capture", required=True, help="the ORIGINAL capture_build.py folder (the reference)")
    ap.add_argument("--gen", required=True, help="the jigsaw_new --from-capture folder, after gen_<name>.py ran")
    ap.add_argument("--runs", default="place,fluid,immersed,natural")
    ap.add_argument("--filler", default="minecraft:end_stone")
    ap.add_argument("--tick-seconds", type=int, default=30)
    ap.add_argument("--natural-wait", type=int, default=90)
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    runs = [r.strip() for r in a.runs.split(",") if r.strip()]
    unknown = set(runs) - set(RUNS)
    if unknown:
        print(f"{TAG} ERROR: unknown runs {sorted(unknown)}", file=sys.stderr)
        return 2
    capd, gdir = Path(a.capture).resolve(), Path(a.gen).resolve()
    report, fails, skipped = {}, {}, []
    try:
        cap = JC.load_capture(capd)
        gen = load_gen(gdir, cap["info"])
        ref = reference(cap, pocket=gen.get("pocket", True))
        ref["bes"] = cap["bes"]
        keep_items, loot = cap["info"].get("keep_items", False), set(cap["info"].get("loot_tables", {}))
        ref["items_allowed"] = lambda bid: keep_items or bid in loot
        for r in runs:
            f = RUNS[r](ref, gen, gdir, a, report)
            res = report.get(r, {})
            print(f"{TAG} {r}: " + json.dumps({k: v for k, v in res.items() if k not in ("place",)}, default=str))
            if f is None:
                skipped.append(r)
                print(f"{TAG} {r}: SKIPPED - {res.get('SKIPPED')}")
                continue
            fails[r] = f
            print(f"{TAG} {r}: {'PASS' if not f else 'FAIL - ' + '; '.join(map(str, f))}")
    except Fail as e:
        print(f"{TAG} FAIL: {e}")
        return 1
    except (RuntimeError, TimeoutError, FileNotFoundError, OSError) as e:
        print(f"{TAG} ERROR: a server could not run: {str(e)[:2000]}", file=sys.stderr)
        return 2
    out = Path(a.json) if a.json else gdir / "readback.json"
    out.write_text(json.dumps({"fails": fails, "skipped": skipped, **report}, indent=1, default=str), encoding="utf-8")
    bad = [r for r, f in fails.items() if f]
    tail = f"; SKIPPED: {', '.join(skipped)}" if skipped else ""
    print(f"{TAG} {'FAIL: ' + ', '.join(bad) if bad else 'PASS: ' + ', '.join(fails)}{tail} (report {out})")
    return 1 if bad else 0


# ==================================================================================== procedural structures
# A procedural castle has no one model to score against: every copy is a different set of pieces. The reference for a
# copy is the composite of the pieces the game placed (T4: from the saved structure start, never from marker blocks),
# each template loaded from the pack zip, turned, run through its element's processors and overlaid in list order.
TAG12 = "[capture_readback]"
ROTS = ("NONE", "CLOCKWISE_90", "CLOCKWISE_180", "COUNTERCLOCKWISE_90")      # index = clockwise quarter turns
DIRV = {"north": (0, 0, -1), "south": (0, 0, 1), "east": (1, 0, 0), "west": (-1, 0, 0), "up": (0, 1, 0),
        "down": (0, -1, 0)}
OPP = {"north": "south", "south": "north", "east": "west", "west": "east", "up": "down", "down": "up"}
EMPTY = "minecraft:empty"
JIGSAW = "minecraft:jigsaw"
NETHER_DIM = "minecraft:the_nether"
SINGLE = ("minecraft:single_pool_element", "minecraft:legacy_single_pool_element")
# A start saved at structure_starts has its piece list and none of its blocks (measured, an earlier version natural fixture: 17 of the
# 19 saved starts), so a copy is judged only when every chunk under it reached the features step.
GENERATED = ("minecraft:features", "minecraft:initialize_light", "minecraft:light", "minecraft:spawn", "minecraft:full")
FORCELOAD_MAX = 112          # half-width of a forceload square: 15 x 15 = 225 chunks, under the command's 256


def turn(d, r):
    """A direction after r clockwise quarter turns (up and down stay)."""
    for _ in range(r % 4):
        d = CW.get(d, d)
    return d


def turned(pos, r, origin):
    """Template-local cells (N x 3) -> world for a piece at origin turned r clockwise quarter turns: vanilla
    StructureTemplate.transform with pivot 0 (a pool element sets none), CLOCKWISE_90 maps (x, z) to (-z, x)."""
    pos = np.asarray(pos, np.int64).reshape(-1, 3)
    x, y, z = pos[:, 0], pos[:, 1], pos[:, 2]
    for _ in range(r % 4):
        x, z = -z, x
    return np.stack([x + origin[0], y + origin[1], z + origin[2]], axis=1)


def _res(ident, folder, ext):
    ns, path = ident.split(":", 1) if ":" in ident else ("minecraft", ident)
    return f"data/{ns}/{folder}/{path}.{ext}"


class Pack:
    """A datapack zip as the read-back needs it: templates (parsed once), pools, processor lists, block tags."""

    def __init__(self, path):
        self.path = Path(path)
        # read into memory: an open handle on Windows stops the run's temp folder being removed (WinError 32, verify b/c)
        self.z = zipfile.ZipFile(io.BytesIO(self.path.read_bytes()))
        self.files = set(self.z.namelist())
        self._tpl = {}
        self.unresolved = Counter()          # what could not be seen from the zip (vanilla tags, predicates)

    def json(self, folder, ident):
        n = _res(ident, folder, "json")
        return json.loads(self.z.read(n)) if n in self.files else None

    def structure(self, sid):
        s = self.json("worldgen/structure", sid)
        if s is None:
            raise Fail(f"{self.path.name} has no structure {sid}")
        if s.get("type") != "minecraft:jigsaw":
            raise Fail(f"{sid} is {s.get('type')}, not a jigsaw structure")
        return s

    def pool(self, name):
        return None if name == EMPTY else self.json("worldgen/template_pool", name)

    def tag(self, tag, seen=frozenset()):
        """Block ids of a block tag the pack itself defines (nested tags followed); None when it is not in the pack."""
        d = self.json("tags/block", tag.lstrip("#"))
        if d is None:
            return None
        out = set()
        for v in d.get("values", []):
            v = v["id"] if isinstance(v, dict) else v
            if v.startswith("#"):
                sub = None if v in seen else self.tag(v, seen | {tag})
                if sub is None:
                    return None
                out |= sub
            else:
                out.add(v)
        return out

    def processors(self, ref):
        """The processors a pool element names: a processor list id, an inline {processors: [...]}, or a list."""
        if isinstance(ref, str):
            if ref == EMPTY:
                return []
            d = self.json("worldgen/processor_list", ref)
            if d is None:
                raise Fail(f"processor list {ref} is not in {self.path.name}")
            ref = d
        if isinstance(ref, dict):
            ref = ref.get("processors", [])
        return list(ref or [])

    def template(self, loc):
        if loc not in self._tpl:
            n = _res(loc, "structure", "nbt")
            if n not in self.files:
                raise Fail(f"template {loc} is not in {self.path.name}")
            self._tpl[loc] = parse_template(self.z.read(n), loc)
        return self._tpl[loc]


def parse_template(data, loc):
    """A structure template: size, canonical palette, block cells, block entities, jigsaws (world-free)."""
    t = nbt.to_py(nbt.load(data)[1])
    if "palette" not in t:
        raise Fail(f"{loc}: several palettes (the game picks one at random per copy); the read-back cannot score it")
    pal = [states.canonical(p.get("id") or p.get("Name"), p.get("properties") or p.get("Properties"))
           for p in t["palette"]]
    blocks = t.get("blocks", [])
    jig_pal = {k for k, s in enumerate(pal) if s.split("[")[0] == JIGSAW}
    jigs = []
    for i, b in enumerate(blocks):
        if b["state"] not in jig_pal:
            continue
        n = b.get("nbt", {})
        front, top = JC.parse_state(pal[b["state"]])[1].get("orientation", "north_up").split("_")
        jigs.append({"i": i, "pos": tuple(int(v) for v in b["pos"]), "front": front, "top": top,
                     "name": n.get("name", EMPTY), "target": n.get("target", EMPTY), "pool": n.get("pool", EMPTY),
                     # the game's default joint: aligned for a side jigsaw, rollable for one facing up or down
                     "joint": n.get("joint") or ("rollable" if front in ("up", "down") else "aligned"),
                     "final_state": states.canonical_str(n.get("final_state", AIR).split("{", 1)[0])})
    return {"loc": loc, "size": tuple(int(v) for v in t["size"]), "pal": pal,
            "pos": np.array([b["pos"] for b in blocks], np.int64).reshape(-1, 3),
            "sid": np.array([b["state"] for b in blocks], np.int64), "jigs": jigs,
            "nbts": {i: b["nbt"] for i, b in enumerate(blocks) if "nbt" in b}, "entities": len(t.get("entities", []))}


# ---------------------------------------------------------------- processors: what a template cell may become (T12)
def _state_of(v):
    """A rule's output_state or a predicate's block_state: the string form (26.3) or {Name, Properties}."""
    if isinstance(v, str):
        return states.canonical_str(v.split("{", 1)[0])
    return states.canonical(v.get("Name") or v.get("id"), v.get("Properties") or v.get("properties"))


def _pred(p, state, pack):
    """Can this input predicate match a cell whose template state is `state`? 'yes', 'no' or 'maybe' (random)."""
    t = (p or {}).get("predicate_type", "minecraft:always_true")
    name = state.split("[")[0]
    if t == "minecraft:always_true":
        return "yes"
    if t in ("minecraft:block_match", "minecraft:random_block_match"):
        hit = name == p["block"]
    elif t in ("minecraft:blockstate_match", "minecraft:random_blockstate_match"):
        hit = _state_of(p["block_state"]) == state
    elif t == "minecraft:tag_match":
        members_ = pack.tag(p["tag"])
        if members_ is None:
            pack.unresolved[f"tag {p['tag']}"] += 1
            return "maybe"
        return "yes" if name in members_ else "no"
    else:
        pack.unresolved[f"predicate {t}"] += 1
        return "maybe"
    if not hit:
        return "no"
    return "maybe" if t.startswith("minecraft:random_") and float(p.get("probability", 1)) < 1 else "yes"


def _sure(rule):
    """The rule fires on every cell its input matches: no world or position condition."""
    return all((rule.get(k) or {}).get("predicate_type", "minecraft:always_true") == "minecraft:always_true"
               for k in ("location_predicate", "position_predicate"))


def _rule(proc, state, pack):
    """The states a rule processor can leave: the first rule that matches wins; a random or world-dependent one may
    not match, so the next rules (and the state itself) stay possible."""
    outs = set()
    for r in proc.get("rules", []):
        hit = _pred(r.get("input_predicate"), state, pack)
        if hit == "no":
            continue
        outs.add(_state_of(r["output_state"]))
        if hit == "yes" and _sure(r):
            return outs
    return outs | {state}


def outcomes(state, procs, pack):
    """What a template cell may become after its element's processors, in order: (states, may_be_left) - may_be_left
    when a processor can drop the cell (block_ignore: the world keeps what it had)."""
    cur, skip = {state}, False
    for p in procs:
        t = p.get("processor_type")
        nxt = set()
        for s in cur:
            if t == "minecraft:rule":
                nxt |= _rule(p, s, pack)
            elif t == "minecraft:block_ignore":
                if s.split("[")[0] in {_state_of(b).split("[")[0] for b in p.get("blocks", [])}:
                    skip = True
                else:
                    nxt.add(s)
            elif t == "minecraft:capped":                # the delegate runs on some cells only
                d, k = outcomes(s, [p["delegate"]], pack)
                nxt |= d | {s}
                skip |= k
            elif t == "minecraft:nop":
                nxt.add(s)
            else:
                raise Fail(f"processor {t}: the read-back cannot score it (rule, block_ignore, capped and nop only)")
        cur = nxt
    return cur, skip


# A trial spawner and a vault tick their own state from the moment they are placed (inactive -> waiting_for_players
# with nobody near, measured on the whole build: 35 mob pieces per copy refused for it), so the read-
# back allows every value of these properties; the block, its other properties and its block entity are still judged.
VOLATILE = {"trial_spawner_state": ("inactive", "waiting_for_players", "active", "waiting_for_reward_ejection",
                                    "ejecting_reward", "cooldown"),
            "vault_state": ("inactive", "active", "unlocking", "ejecting"),
            "age": tuple(str(i) for i in range(26))}           # random-tick growth: nether wart grew 1 -> 2 in a copy
OXIDISE = ("", "exposed_", "weathered_", "oxidized_")          # unwaxed copper ages: a lightning rod -> exposed


def volatile(state):
    """The states a placed block may have ticked to by itself: the state, its VOLATILE values, and for unwaxed copper
    every later oxidation stage."""
    name, props = JC.parse_state(state)
    ns, s = name.split(":", 1) if ":" in name else ("minecraft", name)
    names = [name]
    if ("copper" in s or s == "lightning_rod") and not s.startswith("waxed_"):
        stage = next((i for i, o in enumerate(OXIDISE) if o and s.startswith(o)), 0)
        bare = s[len(OXIDISE[stage]):]
        names = [f"{ns}:{o}{bare}" for o in OXIDISE[stage:]]
    keys = [k for k in VOLATILE if k in props]
    out = []
    for nm in names:
        if not keys:
            out.append(nm + (state[len(name):] if "[" in state else ""))
        for k in keys:
            for v in VOLATILE[k]:
                p = dict(props, **{k: v})
                out.append(nm + "[" + ",".join(f"{a}={b}" for a, b in sorted(p.items())) + "]")
    return tuple(out)


class Expect:
    """Every placed cell's allowed states, deduplicated: allowed id -> (the states it may hold, its template state
    turned). Ids -2 (never written: structure_void, ignored) and -1 (may be left as the world had it) are not scored."""

    def __init__(self, pack):
        self.pack, self._memo = pack, {}
        self.sets, self.base, self.ruled, self.solid = [], [], [], []
        self.names, self.nid = [], {}

    def n(self, s):
        if s not in self.nid:
            self.nid[s] = len(self.names)
            self.names.append(s)
        return self.nid[s]

    def aid(self, state, procs, pkey, rot):
        k = (state, pkey, rot % 4)
        if k not in self._memo:
            outs, skip = outcomes(state, procs, self.pack)
            if not outs:
                a = -2
            elif skip:
                a = -1
            else:
                a = len(self.sets)
                base = rotate_state(state, rot)              # processors see the template state; the game turns after
                ss = frozenset(v for s in outs for v in volatile(rotate_state(s, rot)))
                self.sets.append(ss)
                self.base.append(base)
                self.ruled.append({rotate_state(s, rot) for s in outs} != {base})   # wear only, not VOLATILE
                self.solid.append(base.split("[")[0] not in AIRS)
                for s in ss | {base}:
                    self.n(s)
            self._memo[k] = a
        return self._memo[k]

    def arrays(self):
        """(template-state name id, solid, ruled) per allowed id."""
        return (np.array([self.nid[b] for b in self.base] or [0], np.int64), np.array(self.solid or [False]),
                np.array(self.ruled or [False]))

    def match(self, aids, wn):
        """Per cell, does the world's state (name id wn) belong to the cell's allowed set (aids >= 0)?"""
        if not len(aids):
            return np.zeros(0, bool)
        m = len(self.names) + 1
        u, inv = np.unique(aids.astype(np.int64) * m + wn, return_inverse=True)
        hit = np.array([self.names[int(k % m)] in self.sets[int(k // m)] for k in u])
        return hit[inv.reshape(-1)]


def piece_cells(pack, ex, pc):
    """One placed piece: (world cells N x 3, allowed id per cell, template). A jigsaw becomes its final_state and the
    element's processors then run on it, as the game does (JigsawReplacementProcessor comes first)."""
    t = pack.template(pc["loc"])
    procs = pack.processors(pc.get("processors", EMPTY))
    pkey = json.dumps(procs, sort_keys=True)
    r = pc["rot"]
    pal_aid = np.array([-2 if s.split("[")[0] in (JIGSAW, "minecraft:structure_block") else ex.aid(s, procs, pkey, r)
                        for s in t["pal"]] or [-2], np.int64)
    aid = pal_aid[t["sid"]] if len(t["sid"]) else np.zeros(0, np.int64)
    for j in t["jigs"]:
        fs = j["final_state"]
        aid[j["i"]] = -2 if fs.split("[")[0] == VOID else ex.aid(fs, procs, pkey, r)
    return turned(t["pos"], r, pc["origin"]), aid, t


def bb_of(t, pc):
    sx, sy, sz = t["size"]
    c = turned([[0, 0, 0], [sx - 1, sy - 1, sz - 1]], pc["rot"], pc["origin"])
    lo, hi = c.min(0), c.max(0)
    return [int(lo[0]), int(lo[1]), int(lo[2]), int(hi[0]), int(hi[1]), int(hi[2])]


# ---------------------------------------------------------------- pools and aliases
def _elements(pack, name):
    d = pack.pool(name)
    return None if d is None else [e for e in d.get("elements", []) if e.get("weight", 1) > 0]


def _loc(el):
    loc = el.get("location")
    return loc.get("id") if isinstance(loc, dict) else loc


def aliases(struct):
    """({alias: every target pool}, [(alias entry index, [{alias: targets} per group])] for random_group entries)."""
    def bind(b, into):
        t = b.get("type", "minecraft:direct")
        if t == "minecraft:direct":
            into.setdefault(b["alias"], set()).add(b["target"])
        elif t == "minecraft:random":
            into.setdefault(b["alias"], set()).update(x["data"] for x in b["targets"])
        else:
            raise Fail(f"pool alias type {t} is not understood here")
    alias_map, groups = {}, []
    for k, a in enumerate(struct.get("pool_aliases", [])):
        if a.get("type") == "minecraft:random_group":
            gs = []
            for g in a["groups"]:
                m = {}
                for b in g["data"]:
                    bind(b, m)
                gs.append(m)
                for al, ts in m.items():
                    alias_map.setdefault(al, set()).update(ts)
            groups.append((k, gs))
        else:
            bind(a, alias_map)
    return alias_map, groups


def members(pack, pools):
    out = set()
    for p in pools:
        for e in _elements(pack, p) or []:
            if e["element"].get("element_type") in SINGLE:
                out.add(_loc(e["element"]))
    return out


def pool_required(pack, alias_map, pool):
    """T4: a jigsaw's child is REQUIRED when every pool it can draw from (each alias target) exists, holds an element
    and holds no empty element. True, False, or None for a pool the zip does not have (a vanilla pool)."""
    for p in alias_map.get(pool, {pool}):
        els = _elements(pack, p)
        if els is None:
            return None
        if not els or any(e["element"].get("element_type") == "minecraft:empty_pool_element" for e in els):
            return False
    return True


# ---------------------------------------------------------------- the copies: saved starts (natural) or rebuilt (/place)
def _region_chunks(dim_dir, area=None):
    """(cx, cz, chunk) for every saved chunk of a dimension, each region file read once; area = (cx0, cz0, cx1, cz1)."""
    w = region.World(dim_dir)
    for f in sorted(w.dir.glob("r.*.mca")):
        try:
            rx, rz = (int(v) for v in f.name.split(".")[1:3])
        except ValueError:
            continue
        if area and (rx * 32 > area[2] or rx * 32 + 31 < area[0] or rz * 32 > area[3] or rz * 32 + 31 < area[1]):
            continue
        b = f.read_bytes()
        for i in range(1024):
            cx, cz = rx * 32 + (i & 31), rz * 32 + (i >> 5)
            if area and not (area[0] <= cx <= area[2] and area[1] <= cz <= area[3]):
                continue
            off = int.from_bytes(b[4 * i:4 * i + 3], "big") * 4096
            if not off or off + 5 > len(b):
                continue
            n = struct.unpack(">i", b[off:off + 4])[0]
            raw = region._DECOMPRESS[b[off + 4]](b[off + 5:off + 4 + n])
            yield cx, cz, nbt.to_py(nbt.load(gzip.compress(raw))[1])


def saved_copies(pack, sid, dim_dir, area=None):
    """T4: every saved start of sid (natural generation), its pieces from the start's piece list (pool element
    location, position, rotation, bounding box), and whether every chunk under it was generated."""
    starts, status = [], {}
    for cx, cz, ch in _region_chunks(dim_dir, area):
        status[(cx, cz)] = ch.get("status") or ch.get("Status")      # 26.4 "status", 26.3 "Status"
        st = ((ch.get("structures") or {}).get("starts") or {}).get(sid)
        if st and st.get("id") != "INVALID":
            starts.append((cx, cz, st))
    out = []
    for cx, cz, st in starts:
        pieces = []
        for c in st.get("Children", []):
            el = c.get("pool_element") or {}
            if el.get("element_type") not in SINGLE:
                raise Fail(f"start at chunk ({cx}, {cz}): a {el.get('element_type') or c.get('id')} piece; only single "
                           f"pool elements are read back")
            pieces.append({"loc": _loc(el), "origin": (int(c["PosX"]), int(c["PosY"]), int(c["PosZ"])),
                           "rot": ROTS.index(c.get("rotation", "NONE")), "processors": el.get("processors", EMPTY),
                           "bb": [int(v) for v in c["BB"]]})
        bb = [min(p["bb"][k] for p in pieces) for k in range(3)] + [max(p["bb"][k] for p in pieces) for k in range(3, 6)]
        chunks = [(a, b) for a in range(bb[0] >> 4, (bb[3] >> 4) + 1) for b in range(bb[2] >> 4, (bb[5] >> 4) + 1)]
        cs = Counter(status.get(k) for k in chunks)
        out.append({"chunk": [cx, cz], "source": "saved structure start", "pieces": pieces, "bb": bb,
                    "chunk_status": {str(k): v for k, v in cs.items()}, "generated": set(cs) <= set(GENERATED)})
    return out


def _start_y(struct):
    sh = struct.get("start_height", {})
    v = sh.get("value") if sh.get("type", "minecraft:constant") == "minecraft:constant" and "value" in sh else sh
    if isinstance(v, dict) and "absolute" in v:
        return int(v["absolute"])
    raise Fail(f"start_height {sh}: only a constant absolute height can be rebuilt (pin it, as test_zip does)")


def radius(struct):
    d = struct.get("max_distance_from_center", 80)
    return int(d["horizontal"] if isinstance(d, dict) else d)


def jig_rows(pack, i, pc):
    """A placed piece's jigsaws in world terms: position, front and top turned with the piece."""
    out = []
    for j in pack.template(pc["loc"])["jigs"]:
        p = turned([j["pos"]], pc["rot"], pc["origin"])[0]
        out.append(dict(j, piece=i, pos=(int(p[0]), int(p[1]), int(p[2])), front=turn(j["front"], pc["rot"]),
                        top=turn(j["top"], pc["rot"])))
    return out


def _leaves(v, path=""):
    """A block entity's (path, value) leaves, without its id and position."""
    if isinstance(v, dict):
        return set().union(*[_leaves(x, f"{path}/{k}") for k, x in v.items() if path or k not in ("id", "x", "y", "z")]
                           or [set()])
    if isinstance(v, list):
        return set().union(*[_leaves(x, f"{path}/{i}") for i, x in enumerate(v)] or [set()])
    return {(path, repr(v))}


def rebuild(pack, sid, W, wnames, box0, chunk, thr=0.95, bes=None):
    """A /place copy's pieces (/place saves no structure start): the start piece at its chunk's corner (each start-pool
    element, each turn), then at every open jigsaw each candidate its pools allow (alias targets and the fallback
    included) where the game would attach it (front against front, top kept for an aligned vertical joint, name ==
    target); the candidate the world matches best is kept when its solid cells match >= thr (an air-only candidate
    only at 100%, and flagged). A refused piece is then absent, and links() reports it if it was required. Candidates
    that tie on blocks are told apart by their block entities against the world's (bes, {pos: nbt}): the mob themes'
    pieces are the same blocks with different spawner configs (a read-back in game: every copy read as the
    alphabetically first theme)."""
    st = pack.structure(sid)
    if st.get("project_start_to_heightmap") or st.get("start_jigsaw_name"):
        raise Fail("a projected or start_jigsaw_name start cannot be rebuilt (pin the height, as test_zip does)")
    alias_map, _ = aliases(st)
    ex = Expect(pack)
    w2n = np.array([ex.n(n) for n in wnames], np.int64)
    wfl = np.array([JC.is_fluid(n) for n in wnames])
    afl = []                                              # per allowed id: does the candidate place a fluid there
    b0, shape = np.array(box0), np.array(W.shape)

    def fit(pc):
        xyz, aid, _ = piece_cells(pack, ex, pc)
        sel = aid >= 0
        loc = xyz[sel] - b0
        if ((loc < 0) | (loc >= shape)).any():
            return None                                   # it would leave the read box: not where the game put it
        wi = W[loc[:, 0], loc[:, 1], loc[:, 2]]
        a = aid[sel]
        # a cell the world's fluid holds where the candidate places none is no evidence either way: lava from a spring
        # over the copy washed a room's skulls away and the room was refused (fix nether-place: 14 of 18 solid); the
        # judging still scores that fluid (intrusions() decides whether the world brought it)
        base = ex.arrays()[0]
        if len(afl) != len(base):                         # the allowed ids grow as candidates are seen
            afl[:] = [JC.is_fluid(ex.names[int(v)]) for v in base]
        keep = ~wfl[wi] | np.array(afl, bool)[a]
        ok = ex.match(a[keep], w2n[wi[keep]])
        so = np.array(ex.solid or [False])[a[keep]]
        return int(ok[so].sum()), int(so.sum()), int(ok.sum()), int(len(ok))

    def be_fit(c):
        t = pack.template(c["loc"])
        if not bes or not t["nbts"]:
            return 0
        idx = sorted(t["nbts"])
        n = 0
        for i, q in zip(idx, turned(t["pos"][idx], c["rot"], c["origin"])):
            wb = bes.get(tuple(int(v) for v in q))
            if wb is not None:            # leaf by leaf: the game drops a default (custom_spawn_rules 0-15 -> {})
                n += len(_leaves(t["nbts"][i]) & _leaves(wb))
        return n

    def pick(cands):
        seen, scored = set(), []
        for c in cands:
            k = (c["loc"], tuple(c["origin"]), c["rot"])
            if k in seen:
                continue
            seen.add(k)
            f = fit(c)
            if f is None:
                continue
            so, sn, to, tn = f
            good = so / sn >= thr if sn else tn > 0 and to == tn
            if good:
                scored.append(((so / sn if sn else 1.0, to / tn, be_fit(c)), c, f))
        if not scored:
            return None
        scored.sort(key=lambda s: s[0], reverse=True)
        key, c, f = scored[0]
        c = dict(c, score={"solid": f"{f[0]}/{f[1]}", "all": f"{f[2]}/{f[3]}"})
        ties = sorted({s[1]["loc"] for s in scored[1:] if s[0] == key and s[1]["loc"] != c["loc"]})
        if ties:
            c["ambiguous"] = ties
        if not f[1]:
            c["air_only"] = True
        return c

    o = (chunk[0] * 16, _start_y(st) - 1, chunk[1] * 16)   # a single element's ground-level delta is 1: y 0 lands below
    start = pick([{"loc": _loc(e["element"]), "origin": o, "rot": r, "processors": e["element"].get("processors", EMPTY)}
                  for e in _elements(pack, st["start_pool"]) or [] if e["element"].get("element_type") in SINGLE
                  for r in range(4)])
    if start is None:
        return []
    pieces, at = [start], {}
    for row in jig_rows(pack, 0, start):
        at.setdefault(row["pos"], []).append(row)
    i = 0
    while i < len(pieces):
        for row in jig_rows(pack, i, pieces[i]):
            if row["pool"] == EMPTY:
                continue
            f = DIRV[row["front"]]
            q = (row["pos"][0] + f[0], row["pos"][1] + f[1], row["pos"][2] + f[2])
            if any(m["front"] == OPP[row["front"]] for m in at.get(q, [])):
                continue                                  # joined already (the jigsaw this piece came in by)
            pools = sorted(alias_map.get(row["pool"], {row["pool"]}))
            fb = sorted({(pack.pool(p) or {}).get("fallback", EMPTY) for p in pools} - set(pools) - {EMPTY})
            cands = []
            for p in pools + fb:
                for e in _elements(pack, p) or []:
                    el = e["element"]
                    if el.get("element_type") not in SINGLE:
                        continue
                    for c in pack.template(_loc(el))["jigs"]:
                        if c["name"] != row["target"]:
                            continue
                        for r in range(4):
                            if turn(c["front"], r) != OPP[row["front"]]:
                                continue
                            if row["front"] in ("up", "down") and row["joint"] != "rollable" and \
                                    turn(c["top"], r) != row["top"]:
                                continue
                            cp = turned([c["pos"]], r, (0, 0, 0))[0]
                            cands.append({"loc": _loc(el), "rot": r, "processors": el.get("processors", EMPTY),
                                          "origin": (q[0] - int(cp[0]), q[1] - int(cp[1]), q[2] - int(cp[2]))})
            child = pick(cands)
            if child is not None:
                pieces.append(child)
                for r2 in jig_rows(pack, len(pieces) - 1, child):
                    at.setdefault(r2["pos"], []).append(r2)
        i += 1
    return pieces


def placed_copy(pack, sid, dim_dir, xz, thr=0.95):
    """The copy `/place structure` put at (x, z), rebuilt from the world (its start chunk is the chunk holding x, z)."""
    st = pack.structure(sid)
    ch = (xz[0] >> 4, xz[1] >> 4)
    e = radius(st) + 16
    y = _start_y(st) - 1
    h = max([pack.template(_loc(el["element"]))["size"][1] for el in _elements(pack, st["start_pool"]) or []] or [64])
    box0 = (ch[0] * 16 - e, y - 16, ch[1] * 16 - e)
    W, names = read_box(dim_dir, box0[0], ch[0] * 16 + 16 + e, box0[1], y + h + 48, box0[2], ch[1] * 16 + 16 + e)
    hi = (ch[0] * 16 + 16 + e, y + h + 48, ch[1] * 16 + 16 + e)
    bes = {k: nbt.to_py((10, v)) for k, v in placed_bes(dim_dir, box0, hi).items()}
    pieces = rebuild(pack, sid, W, names, box0, ch, thr, bes)
    return {"chunk": list(ch), "source": "rebuilt from the jigsaw graph (/place saves no start)", "pieces": pieces,
            "generated": True}


# ---------------------------------------------------------------- judging a copy
def links(pack, st, pieces):
    """T4: which jigsaw holds which piece. A jigsaw is joined when another piece has an opposite-facing jigsaw on the
    cell in front of it; its child is the later piece whose jigsaw's name is this one's target, and a child that is not
    in the jigsaw's pool came from the fallback. Returns ({pool: [placed, required, from fallback]}, missing required
    pieces, [(jigsaw row, child piece)], pools the zip does not hold)."""
    alias_map, _ = aliases(st)
    rows, at = [], {}
    for i, pc in enumerate(pieces):
        for r in jig_rows(pack, i, pc):
            rows.append(r)
            at.setdefault(r["pos"], []).append(r)
    req, mem = {}, {}
    counts, missing, edges, unknown = {}, [], [], set()
    for r in rows:
        if r["pool"] == EMPTY:
            continue
        f = DIRV[r["front"]]
        q = (r["pos"][0] + f[0], r["pos"][1] + f[1], r["pos"][2] + f[2])
        mates = [m for m in at.get(q, []) if m["piece"] != r["piece"] and m["front"] == OPP[r["front"]]]
        kids = [m for m in mates if m["name"] == r["target"] and m["piece"] > r["piece"]]
        if mates and not kids:
            continue                                      # the jigsaw this piece came in by
        if r["pool"] not in req:
            req[r["pool"]] = pool_required(pack, alias_map, r["pool"])
            mem[r["pool"]] = members(pack, alias_map.get(r["pool"], {r["pool"]}))
        need = req[r["pool"]]
        if need is None:
            unknown.add(r["pool"])
        c = counts.setdefault(r["pool"], [0, 0, 0])
        c[1] += bool(need)
        where = {"pool": r["pool"], "at": list(q), "parent": pieces[r["piece"]]["loc"]}
        if kids:
            k = kids[0]["piece"]
            edges.append((r, k))
            if pieces[k]["loc"] in mem[r["pool"]]:
                c[0] += 1
            else:
                c[2] += 1
                if need:
                    missing.append(dict(where, why=f"only the fallback {pieces[k]['loc']} attached"))
        elif need:
            missing.append(dict(where, why="nothing attached"))
    return counts, missing, edges, sorted(unknown)


def themes(pack, st, edges, pieces):
    """A random_group alias binds one group per copy (spike: 4 of 4 mob slots matched in 8 of 8): for each such entry,
    the groups every alias-attached piece agrees with. An empty list means the theme is mixed in this copy."""
    out = {}
    for k, gs in aliases(st)[1]:
        names_ = set().union(*[set(m) for m in gs]) if gs else set()
        ok, n = set(range(len(gs))), 0
        for r, ci in edges:
            if r["pool"] not in names_:
                continue
            n += 1
            ok &= {g for g, m in enumerate(gs) if pieces[ci]["loc"] in members(pack, m.get(r["pool"], set()))}
        out[f"alias_entry_{k}"] = {"slots": n, "groups": sorted(ok),
                                   "targets": [sorted({t for ts in gs[g].values() for t in ts}) for g in sorted(ok)]}
    return out


def composite(pack, ex, pieces, box0, shape):
    """Overlay the pieces in list order, as the game places them: a later piece's written cell replaces an earlier one,
    a cell it does not write keeps it. Returns (allowed id per cell: -2 none, -1 not decided; owner piece per cell;
    block entities {world pos: (piece, nbt)}; {piece: (cells it rewrote that an earlier piece BUILT, first such cell,
    that piece)} - T2 seen in the world; template entities)."""
    exp = np.full(shape, -2, np.int32)
    own = np.full(shape, -1, np.int32)
    bes, over, ents = {}, {}, 0
    b0 = np.array(box0)
    for i, pc in enumerate(pieces):
        xyz, aid, t = piece_cells(pack, ex, pc)
        loc = xyz - b0
        if len(loc) and ((loc < 0).any() or (loc >= np.array(shape)).any()):
            raise Fail(f"piece {pc['loc']} at {list(pc['origin'])} leaves the read box at {list(box0)} {list(shape)}")
        w = aid != -2
        lx, ly, lz = loc[w, 0], loc[w, 1], loc[w, 2]
        prev, new = exp[lx, ly, lz], aid[w]
        if i and len(prev):
            base, solid, _ = ex.arrays()
            pv = np.nonzero(prev >= 0)[0]
            hit = solid[prev[pv]] & ((new[pv] < 0) | (base[np.maximum(new[pv], 0)] != base[prev[pv]]))
            if hit.any():
                h = pv[np.argmax(hit)]
                over[i] = (int(hit.sum()), [int(lx[h] + b0[0]), int(ly[h] + b0[1]), int(lz[h] + b0[2])],
                           int(own[lx[h], ly[h], lz[h]]))
        exp[lx, ly, lz] = new
        own[lx, ly, lz] = i
        for k in [k for k, v in bes.items() if v[0] != i and own[k[0] - box0[0], k[1] - box0[1], k[2] - box0[2]] == i]:
            del bes[k]
        for idx, n in t["nbts"].items():
            if aid[idx] >= 0 and n.get("id") != JIGSAW:
                bes[tuple(int(v) for v in xyz[idx])] = (i, n)
        ents += t["entities"]
    return exp, own, bes, over, ents


FALLING = ("gravel", "sand", "red_sand", "suspicious_sand", "suspicious_gravel", "_concrete_powder")
# Nether vines grow by random tick from a tip: weeping down, twisting up (fix nether-place: a weeping vine in the terrain
# over a copy grew one cell into its air)
VINES = {"minecraft:weeping_vines": -1, "minecraft:weeping_vines_plant": -1, "minecraft:twisting_vines": 1,
         "minecraft:twisting_vines_plant": 1}


def _clusters(cells):
    """6-connected clusters of a set of cells (intrusions() judges each one by its own feeders)."""
    left, out = set(cells), []
    while left:
        c = left.pop()
        part, q = [c], [c]
        while q:
            x = q.pop()
            for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                n = (x[0] + d[0], x[1] + d[1], x[2] + d[2])
                if n in left:
                    left.remove(n)
                    part.append(n)
                    q.append(n)
        out.append(part)
    return out


def intrusions(ex, exp, W, wnames, box0):
    """Cells the world changed from OUTSIDE the copy (a read-back in game, /place in the Nether: lava from
    springs in the terrain over the castle, which /place keeps and natural generation's beard_box carves, fell into the
    wards; gravel fell into the lake). A cell is excused only when:
    - fluid: every source (level 0) that FEEDS it lies in a cell no piece writes, every one of them higher than the
      highest cell the body filled: it fell in (it may then run sideways). The feeders are the sources upstream of the
      filled cells (reached from them going up or sideways only: fluid runs down and sideways), so a fall that runs on
      past the castle into the sea, or lands on the lake, is still a fall (verify e: a fall through a cap, judged as
      the sea's because its body touched it). A filled cell fed by any source a piece wrote (the lake, a room's lava)
      is never excused, nor one fed by a world source at or below a filled cell (the lava sea through a hole: the sea
      holds sources at its surface; a source beside the room is a leak, not a fall);
    - falling block: a gravel or sand the pack places nowhere, in a cell that does not allow it;
    - vine: a weeping or twisting vine the pack places nowhere whose stem runs on, against its growth, into a cell no
      piece writes: it grew in from the world.
    Returns (mask over the box, report)."""
    names = np.array(wnames, dtype=object)
    kind = np.array([("lava" if "lava" in n.split("[")[0] else "water") if JC.is_fluid(n) and
                     n.split("[")[0] in JC.FLUIDS else "" for n in wnames], dtype=object)
    src = np.array([JC.parse_state(n)[1].get("level", "0") == "0" for n in wnames])
    allowed = np.zeros(W.shape, bool)
    sel = exp >= 0
    a = exp[sel].astype(np.int64)
    w2n = np.array([ex.n(n) for n in wnames], np.int64)
    allowed[sel] = ex.match(a, w2n[W[sel]]) if len(a) else allowed[sel]
    # lava and gravel cannot push a written full block out, so a cell whose template state holds
    # fluid is never excused - a fluid there means the castle never wrote the block (a missing wall or roof).
    enter_id = np.array([not holds(b) for b in ex.base] or [False])
    air_id = np.array([b.split("[")[0] in AIRS for b in ex.base] or [False])
    enter = np.zeros(W.shape, bool)
    enter[sel] = enter_id[a] if len(a) else enter[sel]
    exp_air = np.zeros(W.shape, bool)
    exp_air[sel] = air_id[a] if len(a) else exp_air[sel]
    # a falling block also lands in a fluid the castle wrote (final run: 65 gravel in the lake's lava under /place)
    # the fluid block itself, never a waterlogged one: gravel cannot replace a waterlogged block
    open_id = air_id | np.array([b.split("[")[0] in JC.FLUIDS for b in ex.base] or [False])
    exp_open = np.zeros(W.shape, bool)
    exp_open[sel] = open_id[a] if len(a) else exp_open[sel]
    K, S = kind[W], src[W]
    solid_hit = int(((K != "") & sel & ~allowed & ~enter).sum())   # reported: these stay failures
    mask = np.zeros(W.shape, bool)
    seen = np.zeros(W.shape, bool)
    bodies, fluid_cells = 0, 0
    sample, refused = [], []
    for start in map(tuple, np.argwhere((K != "") & sel & ~allowed)):
        if seen[start]:
            continue
        k, body, q = K[start], [], [start]
        seen[start] = True
        while q:
            c = q.pop()
            body.append(c)
            for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                n = (c[0] + d[0], c[1] + d[1], c[2] + d[2])
                if all(0 <= n[i] < W.shape[i] for i in range(3)) and not seen[n] and K[n] == k:
                    seen[n] = True
                    q.append(n)
        bad_all = {c for c in body if sel[c] and not allowed[c] and exp_air[c]}   # air only
        # prep (verify e): judge each CLUSTER of filled cells by its own feeders. Two falls that meet
        # in the lava under them are one body; judged together, the lower spring (y 87) sat below the other fall's top
        # (y 89) and all 98 cells were refused (probe_split90: together NOT excused, per cluster 3 of 3 excused).
        for bad in _clusters(bad_all):
            up, q = set(bad), list(bad)                      # upstream of the filled cells: up or sideways only
            while q:
                c = q.pop()
                for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, -1)):
                    n = (c[0] + d[0], c[1] + d[1], c[2] + d[2])
                    if n not in up and all(0 <= n[i] < W.shape[i] for i in range(3)) and K[n] == k:
                        up.add(n)
                        q.append(n)
            # a feeder is an upstream source, or an upstream cell on the read box's face: the stream comes in from
            # outside the box, its source unseen (fix probe: a fall from a spring above the box top, 45 cells, no source)
            srcs = [c for c in up if S[c] or any(c[i] in (0, W.shape[i] - 1) for i in range(3))]
            world = [c for c in srcs if not sel[c]]
            if not world or len(world) != len(srcs) or min(c[1] for c in world) <= max(c[1] for c in bad):
                # say why, or a failure like place16's chunk 108 cannot be probed after the fact
                top = max(c[1] for c in bad)
                why = ("no feeder seen" if not srcs else "a feeder a piece wrote" if len(world) != len(srcs) else
                       f"a world feeder at or below the top filled cell (y {top + box0[1]})")
                refused.append({"fluid": k, "cells": len(bad), "y": [int(min(c[1] for c in bad) + box0[1]),
                                                                    int(top + box0[1])], "why": why,
                                "sample": [[int(c[i] + box0[i]) for i in range(3)] for c in sorted(bad)[:4]],
                                "feeders": [{"at": [int(c[i] + box0[i]) for i in range(3)],
                                             "written": bool(sel[c])} for c in sorted(srcs)[:8]]})
                continue
            bodies += 1
            fluid_cells += len(bad)
            for c in bad:
                mask[c] = True
            if len(sample) < 6:
                sample.append({"fluid": k, "cells": len(bad), "lowest_y": int(min(c[1] for c in bad) + box0[1]),
                               "sources": [[int(c[i] + box0[i]) for i in range(3)] for c in world[:3]]})
    placed = {b.split("[")[0] for b in ex.base}
    fall = np.array([n.split("[")[0].split(":")[-1].endswith(FALLING) and n.split("[")[0] not in placed
                     for n in wnames])[W] & sel & ~allowed & exp_open
    for c in map(tuple, np.argwhere(fall)):              # it must have had a way to fall in
        x, y, z = c
        while y + 1 < W.shape[1] and sel[x, y + 1, z] and exp_open[x, y + 1, z]:
            y += 1
        if y + 1 < W.shape[1] and sel[x, y + 1, z]:
            fall[c] = False                                  # a written non-air cell roofs it: not a fall
    mask |= fall
    vn = np.array([VINES.get(n.split("[")[0], 0) if n.split("[")[0] not in placed else 0 for n in wnames])[W]
    vines = 0
    for c in map(tuple, np.argwhere((vn != 0) & sel & ~allowed)):
        g, y = int(vn[c]), c[1]
        while 0 <= y - g < W.shape[1] and vn[c[0], y - g, c[2]] == g and sel[c[0], y - g, c[2]]:
            y -= g                                           # back along the stem, against its growth
        nxt = (c[0], y - g, c[2])
        if 0 <= nxt[1] < W.shape[1] and vn[nxt] == g and not sel[nxt]:
            mask[c] = True
            vines += 1
    return mask, {"fluid_bodies": bodies, "fluid_cells": fluid_cells, "falling_cells": int(fall.sum()),
                  "fluid_in_solid_cells": solid_hit,
                  "vine_cells": vines, "sample": sample, "refused": refused[:6]}


def score_copy(ex, exp, W, wnames, box0, excuse=None):
    """Every decided cell against the world: passes when the world holds a state the cell's processors allow (its
    template state, or a wear rule's output: weathered), or when intrusions() excused it (counted apart). Returns
    (report, ok, allowed ids, template ids, world ids, world xyz)."""
    sel = exp >= 0
    a = exp[sel].astype(np.int64)
    w2n = np.array([ex.n(n) for n in wnames], np.int64)
    g = w2n[W[sel]]
    ok = ex.match(a, g)
    exc = excuse[sel] & ~ok if excuse is not None else np.zeros(len(a), bool)
    ok = ok | exc
    base, _, ruled = ex.arrays()
    b = base[a] if len(a) else np.zeros(0, np.int64)
    # a bar, pane, fence or wall: its sides are T6's to judge (check_connections, against the world neighbour), not
    # the template's: a later piece or the terrain beside it may join it (fix nether-place: a shell fence's north
    # side joined, T6 0 bad of 1815, yet the cell failed here)
    sides = np.zeros(len(a), bool)
    at = np.argwhere(sel)
    for i in np.nonzero(~ok)[0]:
        bn, bp = JC.parse_state(ex.names[int(b[i])])
        gn, gp = JC.parse_state(ex.names[int(g[i])])
        if bn == gn and _fam(bn) in ("pane", "fence", "wall") and \
                {k: v for k, v in bp.items() if k not in DIRV} == {k: v for k, v in gp.items() if k not in DIRV}:
            # only a side T6 judges (its neighbour is a written cell) may differ from the template;
            # a side toward terrain or an OMIT pocket is judged by neither check, so it must match exactly
            x, y, z = (int(v) for v in at[i])
            sides[i] = all(0 <= x + DIRV[d][0] < W.shape[0] and 0 <= z + DIRV[d][2] < W.shape[2]
                           and exp[x + DIRV[d][0], y, z + DIRV[d][2]] >= 0
                           for d in ("north", "south", "east", "west") if bp.get(d) != gp.get(d))
    ok = ok | sides
    wear = ruled[a] if len(a) else np.zeros(0, bool)
    weathered = ok & ~exc & ~sides & (g != b)
    cells = np.argwhere(sel) + np.array(box0)
    miss = Counter((ex.names[int(x)], ex.names[int(y)]) for x, y in zip(b[~ok], g[~ok]))
    res = {"cells": int(len(a)), "matched": int(ok.sum()), "world_intruded": int(exc.sum()),
           "sides_left_to_t6": int(sides.sum()), "wear_cells": int(wear.sum()),
           "weathered": int(weathered.sum()), "weathered_share": round(float(weathered.sum()) / max(1, int(wear.sum())), 4),
           "top_misses": [[x, y, n] for (x, y), n in miss.most_common(8)],
           "miss_sample": [[*map(int, cells[i]), ex.names[int(b[i])], ex.names[int(g[i])]]
                           for i in np.nonzero(~ok)[0][:10]]}
    return res, ok, a, b, g, cells


def check_bes(bes, placed, key_loot):
    """Every block entity the composite places is in the world with the same id, and a container keeps its loot table."""
    fails, loot, good, keys = [], {}, 0, 0
    for pos, (_, n) in sorted(bes.items()):
        p = placed.get(pos)
        want, lt = n.get("id"), n.get("LootTable")
        if lt:
            loot.setdefault(lt, [0, 0])[1] += 1
        if p is None:
            fails.append(f"{want} at {list(pos)}: no block entity in the world")
            continue
        if want and p["id"][1] != want:
            fails.append(f"{want} at {list(pos)}: the world has {p['id'][1]}")
            continue
        if lt:
            got = p.get("LootTable", (8, None))[1]
            if got != lt:
                fails.append(f"{want} at {list(pos)}: LootTable {got}, want {lt}")
                continue
            loot[lt][0] += 1
            keys += lt == key_loot
        good += 1
    return {"block_entities": f"{good}/{len(bes)}", "loot_tables": {k: f"{a}/{b}" for k, (a, b) in sorted(loot.items())},
            "key_chests": keys, "failures": fails[:20]}, fails


# T6: which neighbours a bar, pane, fence or wall joins (vanilla CrossCollisionBlock/WallBlock rules: same family,
# fence gates side-on, and any sturdy full face; leaves, barriers, pumpkins, melons and shulker boxes never). The
# shape table is not in the zip, so a neighbour whose face is not known here leaves that side unjudged.
EXCEPTION = ("_leaves", "barrier", "pumpkin", "jack_o_lantern", "melon", "shulker_box")
NOT_STURDY = ("torch", "lantern", "chain", "_sign", "_banner", "_button", "lever", "_pressure_plate", "carpet", "rail",
              "ladder", "vine", "vines", "_fungus", "_roots", "_sprouts", "_sapling", "petals", "lichen", "candle",
              "_pot", "_head", "_skull", "_bed", "chest", "cobweb", "_rod", "_bud", "amethyst_cluster",
              "pointed_dripstone", "sea_pickle", "turtle_egg", "cake", "campfire", "brewing_stand", "scaffolding",
              "enchanting_table", "daylight_detector", "stonecutter", "conduit", "frogspawn", "sculk_vein", "dripleaf",
              "azalea", "spore_blossom", "farmland", "dirt_path", "tripwire", "tripwire_hook", "heavy_core",
              "dragon_egg", "_pane", "_bars", "_fence", "_wall", "_fence_gate", "redstone_wire", "repeater",
              "comparator", "coral", "coral_fan", "kelp", "_plant", "seagrass", "bush", "fern", "_mushroom", "fire",
              "_tulip", "orchid", "allium", "bluet", "daisy", "poppy", "dandelion", "lily_pad", "peony", "lilac",
              "_grass", "sunflower", "cornflower", "lily_of_the_valley", "wither_rose", "torchflower", "eyeblossom",
              "leaf_litter", "_wall_fan", "snow")
UNSURE = ("door", "anvil", "hopper", "bell", "grindstone", "lectern", "cauldron", "composter", "vault", "chorus",
          "shelf", "statue", "bamboo", "cactus", "piston", "sculk_s", "lightning", "copper_golem")
FULL = ("sea_lantern", "snow_block", "glowstone", "shroomlight")


def _fam(name):
    s = name.split(":")[-1]
    if s.endswith(("_bars", "_pane")) or s in ("iron_bars", "glass_pane"):
        return "pane"
    if s.endswith("_fence_gate"):
        return "gate"
    if s.endswith("_fence"):
        return "fence"
    if s.endswith("_wall"):
        return "wall"
    return None


def sturdy_side(state, face):
    """Is this block's `face` (a side) full and sturdy? True, False, or None when its shape is not known here."""
    name, props = JC.parse_state(state)
    s = name.split(":")[-1]
    if name in AIRS or name in JC.FLUIDS or name == VOID:
        return False
    if s in FULL or s.endswith(("_block", "_planks", "_bricks", "_log", "_wood", "_stem", "_hyphae", "_ore", "_wool")):
        return True
    if s.endswith("_slab"):
        return props.get("type") == "double"
    if s.endswith("_stairs"):                             # straight stairs: only the tall back face is full
        return None if props.get("shape") != "straight" else face == props.get("facing")
    if any(k in s for k in UNSURE):
        return None
    if s.endswith(NOT_STURDY):
        return False
    return True


def link_expect(fam, me, nb, d):
    """Should a `fam` block (pane = bars and panes, fence, wall) join its neighbour state nb on side d?"""
    nname, nprops = JC.parse_state(nb)
    nf = _fam(nname)
    if fam in ("pane", "wall") and nf in ("pane", "wall"):
        return True
    if fam == "fence" and nf == "fence":                  # wooden fences join each other; nether brick only itself
        return (nname == "minecraft:nether_brick_fence") == (me == "minecraft:nether_brick_fence")
    if fam in ("fence", "wall") and nf == "gate":         # a gate joins when it faces across the line
        return (DIRV.get(nprops.get("facing"), (0, 0, 1))[0] == 0) != (DIRV[d][0] == 0)
    if any(k in nname for k in EXCEPTION):
        return False
    return sturdy_side(nb, OPP[d])


def check_connections(W, wnames, exp, box0=(0, 0, 0)):
    """T6 (X3: bars and fences stayed unjoined in 6 of 6): every bar, pane, fence and wall in the copy's cells, each
    side judged against its world neighbour. A side facing a cell no piece writes (the terrain round the copy, an OMIT
    pocket) is not judged: generation never updates a join to the world, in a vanilla structure either (a
    read-back in game: walls and fences beside netherrack and gravel)."""
    fam = [_fam(JC.parse_state(n)[0]) for n in wnames]
    sel = (exp >= 0) & np.array([f in ("pane", "fence", "wall") for f in fam])[W]
    bad, checked, unjudged = [], 0, 0
    for x, y, z in np.argwhere(sel).tolist():
        st = wnames[W[x, y, z]]
        me, props = JC.parse_state(st)
        for d in ("north", "south", "east", "west"):
            nx, nz = x + DIRV[d][0], z + DIRV[d][2]
            e = None
            if 0 <= nx < W.shape[0] and 0 <= nz < W.shape[2] and exp[nx, y, nz] >= 0:
                e = link_expect(fam[W[x, y, z]], me, wnames[W[nx, y, nz]], d)
            if e is None:
                unjudged += 1
                continue
            checked += 1
            if (props.get(d, "false") not in ("false", "none")) != e:
                bad.append({"cell": st, "at": [x + box0[0], y + box0[1], z + box0[2]], "side": d,
                            "joined": props.get(d), "neighbour": wnames[W[nx, y, nz]], "should_join": e})
    return {"cells": int(sel.sum()), "sides_checked": checked, "sides_not_judged": unjudged, "bad": len(bad),
            "sample": bad[:12]}


FLOWS_INTO = ("torch", "carpet", "rail", "_mushroom", "_fungus", "_roots", "_sprouts", "vine", "vines", "_plant",
              "_sapling", "_button", "lever", "_pressure_plate", "petals", "lichen", "fern", "bush", "_tulip", "poppy",
              "dandelion", "_grass", "fire", "seagrass", "kelp", "tripwire", "tripwire_hook", "redstone_wire", "cobweb")


def holds(state):
    """A fluid beside this block cannot flow into it."""
    name = state.split("[")[0]
    s = name.split(":")[-1]
    return not (name in AIRS or name == VOID or s == "snow" or s.endswith(FLOWS_INTO))


def check_fluids(W, wnames, exp, box0, excuse=None):
    """T8 (X5: room lava leaked from 1 cell to 10): every fluid in the copy's cells is held below and on its four sides
    by a block it cannot flow into, or by the same fluid (the top stays open: a lava surface). Non-source cells are
    reported; the settle run decides whether they hold."""
    kind = [("lava" if "lava" in n.split("[")[0] else "water") if JC.is_fluid(n) else None for n in wnames]
    sel = (exp >= 0) & np.array([k is not None for k in kind])[W]
    if excuse is not None:
        sel &= ~excuse                                    # fluid that fell in from the world (intrusions)
    hold = np.array([holds(n) for n in wnames])
    bad, nonsource = [], 0
    for x, y, z in np.argwhere(sel).tolist():
        k = kind[W[x, y, z]]
        nonsource += JC.parse_state(wnames[W[x, y, z]])[1].get("level", "0") != "0"
        for dx, dy, dz in ((0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
            nx, ny, nz = x + dx, y + dy, z + dz
            if not (0 <= nx < W.shape[0] and 0 <= ny < W.shape[1] and 0 <= nz < W.shape[2]):
                continue
            nb = W[nx, ny, nz]
            if (kind[nb] is not None and kind[nb] != k) or (kind[nb] is None and not hold[nb]):
                bad.append([x + box0[0], y + box0[1], z + box0[2], wnames[W[x, y, z]], [dx, dy, dz], wnames[nb]])
    return {"cells": int(sel.sum()), "non_source": int(nonsource), "open_sides": len(bad), "sample": bad[:12]}


def is_redstone(state):
    name, props = JC.parse_state(state)
    s = name.split(":")[-1]
    return bool({"power", "powered", "triggered", "enabled"} & set(props)) or "redstone" in s or \
        s in ("repeater", "comparator", "observer", "piston", "sticky_piston", "lever", "target", "note_block")


def judge_copy(pack, sid, copy, dim_dir, o, natural=False, expect_missing=False):
    """One copy, judged on its own pieces (T4, T6, T8, T12). Returns (report, failures)."""
    st = pack.structure(sid)
    pieces = copy["pieces"]
    res = {"chunk": copy["chunk"], "source": copy["source"], "pieces": len(pieces)}
    if not pieces:
        return dict(res, verdict="FAIL - no start piece matches the world"), ["no start piece matches the world"]
    for pc in pieces:
        bb = bb_of(pack.template(pc["loc"]), pc)
        if pc.get("bb") is not None and list(pc["bb"]) != bb:
            raise Fail(f"piece {pc['loc']} at {list(pc['origin'])}: saved box {pc['bb']}, the zip's template gives {bb} "
                       f"(is this the pack the world was made with?)")
        pc["bb"] = bb
    lo = np.min([p["bb"][:3] for p in pieces], 0) - 1
    hi = np.max([p["bb"][3:] for p in pieces], 0) + 2
    box0 = tuple(int(v) for v in lo)
    W, wnames = read_box(dim_dir, int(lo[0]), int(hi[0]), int(lo[1]), int(hi[1]), int(lo[2]), int(hi[2]))
    ex = Expect(pack)
    counts, missing, edges, unknown = links(pack, st, pieces)
    via = {k: r["pool"] for r, k in edges}
    exp, own, bes, over, ents = composite(pack, ex, pieces, box0, W.shape)
    exc, res["world_intrusion"] = intrusions(ex, exp, W, wnames, box0)
    sc, ok, a, b, g, cells = score_copy(ex, exp, W, wnames, box0, exc)
    res.update(blueprint=pieces[0]["loc"], rotation_deg=90 * pieces[0]["rot"], **sc)
    res["piece_list"] = [[p["loc"], list(p["origin"]), 90 * p["rot"], via.get(i), (p.get("score") or {}).get("solid")]
                         for i, p in enumerate(pieces)]
    res["required"] = {k: f"{v[0]}/{v[1]}" + (f" (+{v[2]} fallback)" if v[2] else "") for k, v in sorted(counts.items())}
    res["missing"] = missing[:30]
    res["pools_not_in_zip"] = unknown
    res["variants"] = {}
    for r, k in edges:
        res["variants"].setdefault(r["pool"], []).append(pieces[k]["loc"])
    res["variants"] = {k: sorted(v) for k, v in sorted(res["variants"].items())}
    res["themes"] = themes(pack, st, edges, pieces)
    may = [p for p in (o.may_overwrite or "").split(",") if p]
    res["overwrites"] = [{"piece": pieces[i]["loc"], "via": via.get(i), "cells": n, "first": c,
                          "over": pieces[j]["loc"] if j >= 0 else None} for i, (n, c, j) in sorted(over.items())]
    be_res, be_fails = check_bes(bes, placed_bes(dim_dir, box0, tuple(int(v) for v in hi)), o.key_loot)
    res.update(be_res)
    res["connections"] = check_connections(W, wnames, exp, box0)
    res["fluids"] = check_fluids(W, wnames, exp, box0, exc)
    names_ = np.array([n.split("[")[0] for n in wnames])
    res["left_in_world"] = {n: int((names_[W] == n).sum()) for n in (JIGSAW, VOID)}
    res["template_entities_not_scored"] = ents
    res["ambiguous"] = [{"piece": p["loc"], "also_fits": p["ambiguous"]} for p in pieces if p.get("ambiguous")]
    res["air_only_pieces"] = [p["loc"] for p in pieces if p.get("air_only")]
    fails = []
    if natural:
        cls = np.where(np.array(ex.solid or [False])[a], 0, 1) if len(a) else np.zeros(0, np.int64)
        verdict, nf = judge_natural(ok, cls, b, g, dict(enumerate(ex.names)), tuple(cells.T))
        res.update(verdict)
        fails += nf
    elif sc["matched"] != sc["cells"]:
        fails.append(f"{sc['cells'] - sc['matched']} of {sc['cells']} cells differ from the pieces' templates "
                     f"(modulo wear): {sc['top_misses'][:4]}")
    if missing and not expect_missing:
        fails.append(f"{len(missing)} required pieces missing: {missing[:4]}")
    for k, t in res["themes"].items():
        if t["slots"] and not t["groups"]:
            fails.append(f"the mob theme is mixed ({k}: no one random_group group fits all {t['slots']} slots)")
    bad_over = [x for x in res["overwrites"] if not any((x["via"] or "").startswith(p) or x["piece"].startswith(p)
                                                        for p in may)]
    if bad_over:
        fails.append(f"{len(bad_over)} pieces rewrite cells an earlier piece built (T2, cavity): {bad_over[:3]}")
    fails += [f"block entity: {x}" for x in be_fails[:10]]
    if o.key_loot and not res["key_chests"]:
        fails.append(f"no key chest ({o.key_loot}) in the world")
    if res["connections"]["bad"]:
        fails.append(f"{res['connections']['bad']} bar/pane/fence/wall sides disagree with their neighbours (T6): "
                     f"{res['connections']['sample'][:3]}")
    if res["fluids"]["open_sides"]:
        fails.append(f"{res['fluids']['open_sides']} fluid sides open below or beside (T8): {res['fluids']['sample'][:3]}")
    fails += [f"{v} {k} left in the world" for k, v in res["left_in_world"].items() if v]
    res["verdict"] = "PASS" if not fails else "FAIL - " + "; ".join(map(str, fails))
    res["_ex"], res["_exp"], res["_box0"] = ex, exp, box0      # for the settle and A/B runs; dropped from the report
    return res, fails


def variety(copies):
    """T4/T9: which variant went into each slot kind, theme and blueprint per copy, and distinct counts across copies."""
    kinds, sigs = {}, set()
    for c in copies:
        for k, locs in c.get("variants", {}).items():
            kinds.setdefault(k, Counter()).update(locs)
        sigs.add(json.dumps([c.get("blueprint"), c.get("variants")], sort_keys=True))
    theme = Counter(json.dumps({k: v["groups"] for k, v in c.get("themes", {}).items()}, sort_keys=True) for c in copies)
    return {"copies": len(copies), "distinct_copies": len(sigs),
            "blueprints": dict(Counter(c.get("blueprint") for c in copies)), "themes": dict(theme),
            "per_kind": {k: {"distinct": len(v), "seen": dict(sorted(v.items()))} for k, v in sorted(kinds.items())}}


def _public(res):
    return {k: v for k, v in res.items() if not k.startswith("_")}


def judge_all(pack, sid, copies, dim_dir, o, report, name, natural, expect_missing=False):
    out, fails, judged = {"structure": sid, "zip": str(pack.path), "copies": []}, [], []
    for c in copies:
        if not c.get("generated", True):
            out["copies"].append({"chunk": c["chunk"], "verdict": "NOT GENERATED (skipped: a chunk under it is short of "
                                  "the features step)", "chunk_status": c.get("chunk_status")})
            continue
        res, f = judge_copy(pack, sid, c, dim_dir, o, natural=natural, expect_missing=expect_missing)
        res.update({k: c[k] for k in ("site", "requested_biomes", "probe", "locate", "forceload") if k in c})
        judged.append(res)
        out["copies"].append(_public(res))
        fails += [f"copy at chunk {c['chunk']}: {x}" for x in f]
    if not judged:
        fails.append(f"no generated copy of {sid} was found")
    out["variety"] = variety(judged)
    out["unresolved"] = dict(pack.unresolved)
    report[name] = out
    return fails, judged


def world_dim(world, dim):
    dim = dim.split(":")[-1]
    return Path(world) if dim == "overworld" else Path(world) / "dimensions" / "minecraft" / dim


def _dim_id(dim):
    return "minecraft:" + dim.split(":")[-1]


def proc_read(pack, o, report):
    """An existing world: the saved starts of --structure in --dim, or the --placed copies, rebuilt."""
    d = world_dim(o.world, o.dim)
    if o.placed:
        xz = [tuple(int(v) for v in p.split(",")) for p in o.placed.split(";") if p.strip()]
        copies = [placed_copy(pack, o.structure, d, p, o.threshold) for p in xz]
    else:
        copies = saved_copies(pack, o.structure, d)
    return judge_all(pack, o.structure, copies, d, o, report, "read", natural=not o.placed)[0]


# ---------------------------------------------------------------- the server runs (T9, T7 part 4)
def keep_world_on_fail(fails, o, rep, tag):
    """the next boot wipes the server's folder, and with it the only evidence of a failed copy (place16
    chunk 108 could not be probed). On a failure the world is copied out, the path printed and put in the report. Returns
    the path, or None when nothing failed or the run left no world."""
    src = test_server.RUN / "world"
    if not fails or not src.exists():
        return None
    dst = Path(o.keep_world or tempfile.gettempdir()) / f"dpk_kept_{tag}_{time.strftime('%Y%m%d_%H%M%S')}"
    shutil.copytree(src, dst)
    rep["kept_world"] = str(dst)
    print(f"{TAG12} {tag}: FAIL: the world is kept at {dst}")
    return dst


def proc_nether_place(pack, o, report):
    """T9: --copies copies by `execute in minecraft:the_nether run place structure`, each rebuilt and judged."""
    st = pack.structure(o.structure)
    ns, path = o.structure.split(":", 1)
    e = min(radius(st), FORCELOAD_MAX)
    step = 16 * -(-(2 * e + 64) // 16)
    xs = [i * step for i in range(o.copies)]
    with test_server.boot(pack.path, timeout=600) as srv:
        # a copy is judged against its templates: random-tick growth in the window (a terrain mushroom spreading into
        # a dark room, fix run 3; a weeping vine growing in, run 1) is the world's, not the castle's (as in settle_run)
        rt = srv.rcon("gamerule random_tick_speed 0").strip()
        if "random_tick_speed" not in rt or "0" not in rt.rsplit(" ", 1)[-1]:
            raise Fail(f"nether-place: random ticks could not be turned off: {rt[:200]!r}")
        resp = [place(srv, ns, path, x, 0, e, dim=NETHER_DIM) for x in xs]
        time.sleep(o.tick_seconds)
        srv.rcon("save-all flush")
        time.sleep(8)
        errs, lag = log_lines(srv)
    nd = world_dim(test_server.RUN / "world", NETHER_DIM)
    copies = [placed_copy(pack, o.structure, nd, (x, 0), o.threshold) for x in xs]
    fails, _ = judge_all(pack, o.structure, copies, nd, o, report, "nether-place", natural=False)
    report["nether-place"].update(place=resp, random_ticks=rt, log_errors=errs[:20], log_lag_lines=len(lag))
    fails = fails + ([f"{len(errs)} ERROR/WARN lines in latest.log"] if errs else [])
    keep_world_on_fail(fails, o, report["nether-place"], "nether_place")
    return fails


def settle_run(srv, pack, sid, dim, dim_dir, res, o, read=read_box, wait=time.sleep):
    """T7 part 4 (X4: natural generation leaves redstone and fluids as written, /place settles them): beside every
    redstone and fluid cell of a judged copy, each air cell is set to the poke block and back by RCON (a neighbour
    update on every side it touches); after --tick-seconds no block in the copy's box may differ. Random ticks are off
    for the run (random_tick_speed 0): they are not the updates under test, and a mushroom spreading or a wart
    growing in the window failed 3 of 4 plan types with no redstone or fluid cell changed (verify d)."""
    ex, exp, box0 = res["_ex"], res["_exp"], res["_box0"]
    rt = srv.rcon("gamerule random_tick_speed 0").strip()
    if "random_tick_speed" not in rt or "0" not in rt.rsplit(" ", 1)[-1]:
        raise Fail(f"settle: random ticks could not be turned off: {rt[:200]!r}")
    srv.rcon("save-all flush")                       # the before-read must not hold growth from while they were on
    wait(8)
    hi = [box0[k] + exp.shape[k] for k in range(3)]
    W0, n0 = read(dim_dir, box0[0], hi[0], box0[1], hi[1], box0[2], hi[2])
    if any(n.split("[")[0] == o.poke_block for n in n0):
        raise Fail(f"--poke-block {o.poke_block} is already in the copy's box: a poke could not be told from the build")
    target = (exp >= 0) & np.array([is_redstone(n) or JC.is_fluid(n) for n in n0])[W0]
    airy = np.array([n.split("[")[0] in AIRS for n in n0])[W0]
    near = np.zeros_like(target)
    for ax in range(3):
        for s in (1, -1):
            near |= np.roll(target, s, axis=ax) & ~_edge(target.shape, ax, s)
    poke = near & airy
    # a redstone part with no air beside it (a wire under a floor, a torch in a wall: 9 of 15 wires
    # and 3 of 4 torches of a natural lever_lock) got no update. Each is re-placed with its own exact state instead -
    # it recomputes on placement, so an unsettled part changes and fails; a part that cannot be re-placed safely
    # (doors pop their other half, block entities lose contents) fails as unpoked.
    replace, unpoked = buried_parts((exp >= 0) & np.array([is_redstone(n) for n in n0])[W0], poke, W0, n0)
    # a part that cannot be re-placed (a plate path's dispensers, full of fire charges) gets its update
    # through a plain full neighbour swapped and restored, as the puzzle bench's update_cells does
    swap, stuck = swap_cells(unpoked, W0, n0, o.poke_block)
    if stuck:
        raise Fail(f"settle: {len(stuck)} redstone part(s) have no air neighbour and no plain neighbour to swap: "
                   f"{[(int(c[0]) + box0[0], int(c[1]) + box0[1], int(c[2]) + box0[2], st) for c, st in stuck[:6]]}")
    pre = "" if dim == "minecraft:overworld" else f"execute in {dim} run "
    runs, cmds = [], 0
    for y, z in sorted({(int(y), int(z)) for _, y, z in np.argwhere(poke).tolist()}):
        xs = np.nonzero(poke[:, y, z])[0].tolist()
        start = prev = xs[0]
        for x in xs[1:] + [None]:
            if x is not None and x == prev + 1 and n0[W0[x, y, z]] == n0[W0[prev, y, z]]:
                prev = x
                continue
            runs.append((start, prev, y, z, n0[W0[start, y, z]].split("[")[0]))
            start = prev = x
    for x1, x2, y, z, air in runs:
        a = (x1 + box0[0], y + box0[1], z + box0[2], x2 + box0[0])
        srv.rcon(f"{pre}fill {a[0]} {a[1]} {a[2]} {a[3]} {a[1]} {a[2]} {o.poke_block} replace {air}")
        srv.rcon(f"{pre}fill {a[0]} {a[1]} {a[2]} {a[3]} {a[1]} {a[2]} {air} replace {o.poke_block}")
        cmds += 2
    for c, st in replace:
        w = (c[0] + box0[0], c[1] + box0[1], c[2] + box0[2])
        srv.rcon(f"{pre}setblock {w[0]} {w[1]} {w[2]} minecraft:air")
        srv.rcon(f"{pre}setblock {w[0]} {w[1]} {w[2]} {st}")
        cmds += 2
    for c, st in swap:
        w = (c[0] + box0[0], c[1] + box0[1], c[2] + box0[2])
        srv.rcon(f"{pre}setblock {w[0]} {w[1]} {w[2]} {o.poke_block}")
        srv.rcon(f"{pre}setblock {w[0]} {w[1]} {w[2]} {st}")
        cmds += 2
    wait(o.tick_seconds)
    srv.rcon("save-all flush")
    wait(8)
    W1, n1 = read(dim_dir, box0[0], hi[0], box0[1], hi[1], box0[2], hi[2])
    lut = {}
    a0 = np.array([lut.setdefault(n, len(lut)) for n in n0])[W0]
    a1 = np.array([lut.setdefault(n, len(lut)) for n in n1])[W1]
    inv = {v: k for k, v in lut.items()}
    ch = np.argwhere(a0 != a1)
    out = {"random_ticks": rt, "redstone_and_fluid_cells": int(target.sum()), "air_cells_poked": int(poke.sum()),
           "redstone_replaced": len(replace), "neighbours_swapped": len(swap),
           "fill_commands": cmds,
           "changed": int(len(ch)), "changed_sample": [[int(x) + box0[0], int(y) + box0[1], int(z) + box0[2],
                                                      inv[int(a0[x, y, z])], inv[int(a1[x, y, z])]]
                                                     for x, y, z in ch[:20].tolist()]}
    fails = [f"{len(ch)} blocks changed after a neighbour update beside every redstone and fluid cell: "
             f"{out['changed_sample'][:4]}"] if len(ch) else []
    return out, fails


# parts settle_run must not re-place: a door's other half pops, a block entity loses its contents
NO_REPLACE = ("door", "dispenser", "dropper", "piston", "observer", "hopper", "chest", "barrel", "crafter", "lectern",
              "comparator", "spawner", "vault")


def buried_parts(red, poke, W, names):
    """Redstone cells (mask red) with no poked air beside them, split into (re-place [(cell, state)], unpoked [...])."""
    covered = np.zeros_like(red)
    for ax in range(3):
        for s in (1, -1):
            covered |= np.roll(poke, s, axis=ax) & ~_edge(poke.shape, ax, s)
    replace, unpoked = [], []
    for c in map(tuple, np.argwhere(red & ~covered).tolist()):
        st = names[W[c]]
        (unpoked if any(k in st.split("[")[0] for k in NO_REPLACE) else replace).append((c, st))
    return replace, unpoked


def swap_cells(parts, W, names, poke_block):
    """For each (cell, state) that cannot be re-placed: one plain full neighbour to swap and restore (shared where it
    can be). Plain = a bare state with no block entity, by name. Returns (swaps [(cell, state)], stuck parts)."""
    chosen, stuck = {}, []
    for c, st in parts:
        nbrs = [(c[0] + d[0], c[1] + d[1], c[2] + d[2]) for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
        nbrs = [q for q in nbrs if all(0 <= q[i] < W.shape[i] for i in range(3))]
        if any(q in chosen for q in nbrs):
            continue
        q = next((q for q in nbrs if "[" not in names[W[q]] and names[W[q]].endswith(PLAIN_SUFFIX)
                  and names[W[q]] != poke_block), None)
        if q is None:
            stuck.append((c, st))
        else:
            chosen[q] = names[W[q]]
    return list(chosen.items()), stuck


PLAIN_SUFFIX = ("_bricks", "blackstone", "_tiles", "_planks", "obsidian", "smooth_basalt")


def _edge(shape, ax, s):
    """The slab np.roll wraps round: excluded from a shifted mask."""
    m = np.zeros(shape, bool)
    idx = [slice(None)] * 3
    idx[ax] = 0 if s > 0 else -1
    m[tuple(idx)] = True
    return m


def proc_natural(pack, o, report, settle=False):
    """T9: one castle per allowed biome (the capture generator's search), each judged from its saved piece list with judge_natural;
    with settle, T7 part 4 on the first castle while the server still runs."""
    st = pack.structure(o.structure)
    dim = _dim_id(o.dim)
    biomes = natural_biomes({"biomes": st.get("biomes")})
    y = _start_y(st)
    e = min(radius(st), FORCELOAD_MAX)
    fails, sfails = [], []
    dd = world_dim(test_server.RUN / "world", dim)
    with test_server.boot(pack.path, timeout=600, structures=True) as srv:
        sites, todo, probes, seen = locate_per_biome(srv, dim, o.structure, biomes, y)
        fails += [f"{b}: no castle starting in this biome among {len(seen)} castles from {probes} probes" for b in todo]
        for ox, oz in sites:
            sites[(ox, oz)]["forceload"] = srv.rcon(f"execute in {dim} run forceload add {ox - e} {oz - e} {ox + e} "
                                                    f"{oz + e}").strip()[:120]
        time.sleep(o.natural_wait + 30 * max(0, len(sites) - 1))
        srv.rcon("save-all flush")
        time.sleep(10)
        copies = []
        for (ox, oz), site in sites.items():
            r = (e >> 4) + 2
            near = saved_copies(pack, o.structure, dd, ((ox >> 4) - r, (oz >> 4) - r, (ox >> 4) + r, (oz >> 4) + r))
            if not near:
                fails.append(f"castle at ({ox}, {oz}): no saved start of {o.structure} near the located point")
                continue
            c = min(near, key=lambda c: (c["chunk"][0] * 16 - ox) ** 2 + (c["chunk"][1] * 16 - oz) ** 2)
            c.update(site=[ox, oz], **site)
            copies.append(c)
        f2, judged = judge_all(pack, o.structure, copies, dd, o, report, "natural", natural=True)
        fails += f2
        judged = [j for j in judged if "_ex" in j]           # a copy with no matched start has nothing to poke
        if settle and judged:
            report["settle"], sfails = settle_run(srv, pack, o.structure, dim, dd, judged[0], o)
            report["settle"]["copy_chunk"] = judged[0]["chunk"]
        elif settle:
            sfails = ["no judged copy to settle"]
        errs, lag = log_lines(srv)
    w = region.World(dd)
    for c in report["natural"]["copies"]:
        if "chunk" in c and "blueprint" in c:
            c["start_biome"] = w.biome(c["chunk"][0] * 16, y, c["chunk"][1] * 16)
    report["natural"].update(biomes=biomes, probes=probes, castles_seen=len(seen), log_errors=errs[:20],
                             log_lag_lines=len(lag), covered_biomes=sorted({c.get("start_biome") for c in
                                                                            report["natural"]["copies"]} - {None}))
    if errs:
        fails.append(f"{len(errs)} ERROR/WARN lines in latest.log")
    return fails, sfails


def proc_immersed(pack, o, report):
    """T9: one copy placed in a superflat lava sea, the start pinned inside it (test_zip); the lava one cell outside the
    copy's box is set to air and back on every side (the capture generator's forced update), and after --tick-seconds the copy must
    still match with no fluid in any decided cell that should be dry."""
    st = pack.structure(o.structure)
    ns, path = o.structure.split(":", 1)
    y0 = -60
    h = max([pack.template(_loc(el["element"]))["size"][1] for el in _elements(pack, st["start_pool"]) or []] or [64])
    top = y0 + h + 2
    layers = [("minecraft:bedrock", 1), ("minecraft:lava", top - (-63) + 1)]
    e = min(radius(st), FORCELOAD_MAX)
    with tempfile.TemporaryDirectory(prefix="dpk_r12_") as td:
        zp = test_zip(pack.path, Path(td) / pack.path.name, ns, path, y0 + 1)
        tp = Pack(zp)
        with test_server.boot(zp, timeout=600, flat_layers=layers) as srv:
            resp = place(srv, ns, path, 0, 0, e)
            time.sleep(3)
            srv.rcon("save-all flush")
            time.sleep(5)
            world = test_server.RUN / "world"
            copy = placed_copy(tp, o.structure, world, (0, 0), o.threshold)
            bbs = [bb_of(tp.template(p["loc"]), p) for p in copy["pieces"]] or [[0, y0, 0, 0, y0, 0]]
            lo = [min(b[k] for b in bbs) - 1 for k in range(3)]
            hi = [max(b[k] for b in bbs) + 1 for k in range(3, 6)]
            nudged = 0
            for f in ((lo[0], lo[1], lo[2], lo[0], hi[1], hi[2]), (hi[0], lo[1], lo[2], hi[0], hi[1], hi[2]),
                      (lo[0], lo[1], lo[2], hi[0], hi[1], lo[2]), (lo[0], lo[1], hi[2], hi[0], hi[1], hi[2]),
                      (lo[0], hi[1], lo[2], hi[0], hi[1], hi[2])):
                box = " ".join(map(str, f))
                r1 = srv.rcon(f"fill {box} minecraft:air replace minecraft:lava")
                srv.rcon(f"fill {box} minecraft:lava replace minecraft:air")
                hit = re.search(r"filled (\d+)", r1)
                nudged += int(hit.group(1)) if hit else 0
            time.sleep(o.tick_seconds)
            srv.rcon("save-all flush")
            time.sleep(8)
            errs, lag = log_lines(srv)
        fails, judged = judge_all(tp, o.structure, [copy], world, o, report, "immersed", natural=False)
    report["immersed"].update(place=resp, lava_layers_top_y=top, forced_updates=nudged, log_errors=errs[:20],
                              log_lag_lines=len(lag))
    return fails + ([f"{len(errs)} ERROR/WARN lines in latest.log"] if errs else [])


def default_child_pools(pack, st):
    """The A/B run's emptied pools: every pool holding no template of the start template's footprint (the shell tiles
    stay; rooms, add-ons, mobs, mazes and caps go)."""
    starts = [pack.template(_loc(e["element"]))["size"] for e in _elements(pack, st["start_pool"]) or []]
    feet = {(s[0], s[2]) for s in starts} | {(s[2], s[0]) for s in starts}
    out = []
    for n in sorted(pack.files):
        m = re.match(r"data/([^/]+)/worldgen/template_pool/(.+)\.json$", n)
        if not m:
            continue
        p = f"{m.group(1)}:{m.group(2)}"
        sizes = [pack.template(_loc(e["element"]))["size"] for e in _elements(pack, p) or []
                 if e["element"].get("element_type") in SINGLE]
        if p != st["start_pool"] and not any((s[0], s[2]) in feet for s in sizes):
            out.append(p)
    return out


# An emptied pool keeps ONE empty element: a pool with no elements is "Empty or non-existent" to the game, which logs a
# WARN per jigsaw (verify c: 23 such lines failed B's log check), while an empty element attaches nothing, silently.
EMPTIED_POOL = {"fallback": EMPTY,
                "elements": [{"weight": 1, "element": {"element_type": "minecraft:empty_pool_element"}}]}


def emptied_zip(pack, pools, dst):
    """The pack with these pools' elements replaced by one empty element (fallback minecraft:empty); every other byte
    the same."""
    files = {_res(p, "worldgen/template_pool", "json") for p in pools}
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in pack.z.namelist():
            zout.writestr(n, json.dumps(EMPTIED_POOL) if n in files else pack.z.read(n))
    return dst


def proc_ab(pack, o, report):
    """T9: the same seed twice, the child pools emptied in the second: the terrain change outside the structure under
    beard_box is reported (both worlds read over the full run's box), and the bare shell must still be sealed and
    closed (no fluid open in it, nothing in its air: judge_natural without the required-piece count)."""
    st = pack.structure(o.structure)
    dim = _dim_id(o.dim)
    e = min(radius(st), FORCELOAD_MAX)
    empty = [p for p in o.empty_pools.split(",") if p] or default_child_pools(pack, st)
    runs, box = {}, None
    with tempfile.TemporaryDirectory(prefix="dpk_r12_ab_") as td:
        zb = emptied_zip(pack, empty, Path(td) / pack.path.name)
        for tag, zp in (("A_full", pack.path), ("B_emptied", zb)):
            pk = Pack(zp)
            with test_server.boot(zp, timeout=600, structures=True) as srv:
                site = _xz(srv.rcon(f"execute in {dim} positioned 0 64 0 run locate structure {o.structure}"))
                if site is None:
                    raise Fail(f"{tag}: locate structure found no {o.structure}")
                srv.rcon(f"execute in {dim} run forceload add {site[0] - e} {site[1] - e} {site[0] + e} {site[1] + e}")
                time.sleep(o.natural_wait)
                srv.rcon("save-all flush")
                time.sleep(10)
                errs, _ = log_lines(srv)
            dd = world_dim(test_server.RUN / "world", dim)
            r = (e >> 4) + 2
            near = saved_copies(pk, o.structure, dd, ((site[0] >> 4) - r, (site[1] >> 4) - r, (site[0] >> 4) + r,
                                                      (site[1] >> 4) + r))
            if not near:
                raise Fail(f"{tag}: no saved start near {site}")
            c = min(near, key=lambda c: (c["chunk"][0] * 16 - site[0]) ** 2 + (c["chunk"][1] * 16 - site[1]) ** 2)
            rep = {}
            f, judged = judge_all(pk, o.structure, [c], dd, o, rep, tag, natural=True, expect_missing=tag != "A_full")
            if not judged or "_ex" not in judged[0]:
                raise Fail(f"{tag}: the structure at {site} was not generated, or no start piece matched")
            j = judged[0]
            if box is None:
                box = (j["_box0"], j["_exp"].shape)
            lo, sh = box
            W, names = read_box(dd, lo[0], lo[0] + sh[0], lo[1], lo[1] + sh[1], lo[2], lo[2] + sh[2])
            exp = composite(pk, Expect(pk), c["pieces"], lo, sh)[0]      # this run's pieces over the full run's box
            runs[tag] = {"site": site, "chunk": c["chunk"], "fails": f + [f"{len(errs)} ERROR/WARN lines"] * bool(errs),
                         "judged": j, "W": W, "names": names, "exp": exp, "report": rep[tag]}
    a_, b_ = runs["A_full"], runs["B_emptied"]
    out = {"emptied_pools": empty, "A_full": a_["report"], "B_emptied": b_["report"]}
    fails = [f"A_full: {x}" for x in a_["fails"]] + [f"B_emptied: {x}" for x in b_["fails"]]
    if a_["chunk"] != b_["chunk"]:
        fails.append(f"the emptied pack moved the structure's start: chunk {a_['chunk']} -> {b_['chunk']}")
    else:
        lut = {}
        wa = np.array([lut.setdefault(n, len(lut)) for n in a_["names"]])[a_["W"]]
        wb = np.array([lut.setdefault(n, len(lut)) for n in b_["names"]])[b_["W"]]
        terrain = (a_["exp"] == -2) & (b_["exp"] == -2)              # no piece of either run writes it
        d = terrain & (wa != wb)
        inv = {v: k for k, v in lut.items()}
        lo = box[0]
        out["terrain_cells"] = int(terrain.sum())
        out["terrain_changed"] = int(d.sum())
        out["terrain_changed_sample"] = [[int(x) + lo[0], int(y) + lo[1], int(z) + lo[2], inv[int(wa[x, y, z])],
                                          inv[int(wb[x, y, z])]] for x, y, z in np.argwhere(d)[:20].tolist()]
        out["B_shell_fluid_open_sides"] = b_["judged"]["fluids"]["open_sides"]
        out["B_shell_own_air_intrusions"] = b_["judged"].get("own_air_intrusions")
    report["ab"] = out
    return fails


PROC_RUNS = ("read", "nether-place", "natural", "immersed", "ab", "settle")


def _line(run, c):
    if "blueprint" not in c:
        return f"{TAG12} {run}: copy at chunk {c['chunk']}: {c['verdict']}"
    req = sum(int(v.split("/")[0]) for v in c["required"].values())
    need = sum(int(v.split("/")[1].split()[0]) for v in c["required"].values())
    return (f"{TAG12} {run}: copy at chunk {c['chunk']} [{c['source']}] {c['blueprint']} rot {c['rotation_deg']}: "
            f"{c['pieces']} pieces, cells {c['matched']}/{c['cells']} (weathered {c['weathered']} of {c['wear_cells']} "
            f"wear cells), pieces {req}, required {need}, missing {len(c['missing'])}, overwrites {len(c['overwrites'])}, "
            f"block entities {c['block_entities']}, key chests {c['key_chests']}, connections bad "
            f"{c['connections']['bad']} of {c['connections']['sides_checked']} sides, fluid open sides "
            f"{c['fluids']['open_sides']}, world intrusion {c.get('world_intruded', 0)} cells, themes "
            f"{[v['groups'] for v in c['themes'].values()]}: {c['verdict'][:400]}")


def proc_main(argv) -> int:
    ap = argparse.ArgumentParser(prog="capture_readback.py --proc",
                                 description="Read back a procedural jigsaw structure piece by piece")
    ap.add_argument("--zip", required=True)
    ap.add_argument("--structure", required=True, help="the jigsaw structure id, e.g. packsmith_nc:castle")
    ap.add_argument("--runs", default="read", help=",".join(PROC_RUNS))
    ap.add_argument("--world", help="read: the world folder")
    ap.add_argument("--dim", default="overworld", help="read/natural/ab: overworld or the_nether")
    ap.add_argument("--placed", default=None, help='read: "X,Z;X,Z" where /place put copies (rebuilt: no start is saved)')
    ap.add_argument("--copies", type=int, default=8, help="nether-place: how many")
    ap.add_argument("--key-loot", default=None, help="the key chest's loot table; each copy must hold one")
    ap.add_argument("--may-overwrite", default="", help="pool or template prefixes allowed to rewrite built cells")
    ap.add_argument("--empty-pools", default="", help="ab: the pools to empty (default: every non-tile pool)")
    ap.add_argument("--threshold", type=float, default=0.95, help="rebuild: solid-cell match to accept a piece")
    ap.add_argument("--poke-block", default="minecraft:stone", help="settle: the block set beside and taken away")
    ap.add_argument("--tick-seconds", type=int, default=30)
    ap.add_argument("--natural-wait", type=int, default=90)
    ap.add_argument("--json", default=None)
    ap.add_argument("--keep-world", default=None, help="nether-place: on a FAIL copy the world under this folder "
                                                       "(default: the system temp folder)")
    o = ap.parse_args(argv)
    runs = [r.strip() for r in o.runs.split(",") if r.strip()]
    err = ([f"unknown runs {sorted(set(runs) - set(PROC_RUNS))}"] if set(runs) - set(PROC_RUNS) else []) + \
        (["settle runs inside natural: give --runs natural,settle"] if "settle" in runs and "natural" not in runs else []) + \
        (["read needs --world"] if "read" in runs and not o.world else []) + \
        ([f"no pack at {o.zip}"] if not Path(o.zip).is_file() else [])
    if err:
        print(f"{TAG12} ERROR: {'; '.join(err)}", file=sys.stderr)
        return 2
    report, fails = {}, {}
    try:
        pack = Pack(o.zip)
        b = pack.structure(o.structure).get("biomes")
        nether_only = b == "#minecraft:is_nether" or (isinstance(b, list) and b and set(b) <= set(NETHER_BIOMES))
        if nether_only and {"natural", "ab"} & set(runs) and _dim_id(o.dim) != NETHER_DIM:
            err.append(f"{o.structure} generates only in Nether biomes: give --dim the_nether for natural/ab")
        if err:
            print(f"{TAG12} ERROR: {'; '.join(err)}", file=sys.stderr)
            return 2
        for r in runs:
            if r == "settle":
                continue
            if r == "natural":
                fails[r], sf = proc_natural(pack, o, report, settle="settle" in runs)
                if "settle" in runs:
                    fails["settle"] = sf
            else:
                fails[r] = {"read": proc_read, "nether-place": proc_nether_place, "immersed": proc_immersed,
                            "ab": proc_ab}[r](pack, o, report)
            for c in (report.get(r) or {}).get("copies", []):
                print(_line(r, c))
                for q in (c.get("world_intrusion") or {}).get("refused", []):
                    print(f"{TAG12} {r}: copy at chunk {c['chunk']} REFUSED {q['cells']} {q['fluid']} cell(s), y "
                          f"{q['y'][0]}..{q['y'][1]}, {q['why']}; e.g. {q['sample'][:2]}; feeders {q['feeders']}")
            if r in report and "variety" in report[r]:
                print(f"{TAG12} {r}: variety " + json.dumps(report[r]["variety"], default=str))
            if r == "ab" and "ab" in report:
                print(f"{TAG12} ab: " + json.dumps({k: v for k, v in report["ab"].items() if k not in ("A_full", "B_emptied")},
                                                   default=str))
            if "settle" in report and r == "natural":
                print(f"{TAG12} settle: " + json.dumps(report["settle"], default=str))
            print(f"{TAG12} {r}: {'PASS' if not fails[r] else 'FAIL - ' + '; '.join(map(str, fails[r]))[:3000]}")
    except Fail as e:
        print(f"{TAG12} FAIL: {e}")
        return 1
    except (RuntimeError, TimeoutError, FileNotFoundError, OSError) as e:
        print(f"{TAG12} ERROR: a server could not run: {str(e)[:2000]}", file=sys.stderr)
        return 2
    out = Path(o.json) if o.json else Path(o.zip).with_suffix(".readback.json")
    out.write_text(json.dumps({"fails": fails, **report}, indent=1, default=str), encoding="utf-8")
    bad = [r for r, f in fails.items() if f]
    print(f"{TAG12} {'FAIL: ' + ', '.join(bad) if bad else 'PASS: ' + ', '.join(fails)} (report {out})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
