"""A capture (capture_build.py) -> the voxel model a jigsaw generator writes..

`jigsaw_new.py --from-capture` copies this file into the staging folder's lib/ beside the vendored structure_writer, and
the generated gen_<name>.py calls it. It is NOT part of the vendored writer (which stays byte-exact): the any-y tile
join lives here (design review condition 4).

    load_capture(dir)                  -> the capture's arrays, palette, block entities and capture.json
    build_model(cap, pal, contain)     -> (B uint16 grid, block entities by model cell, model info)
        the build's cells with --replace applied; the build's own air (condition 2) and the air pocket (owner ruling:
        every OMIT cell in the capture box above the ground pad is AIR, so terrain cannot fill the castle's box);
        then every OMIT face below or beside a fluid cell becomes the containment block (condition 5), growing the
        grid by one layer where a fluid sits on its edge (block-entity keys shift with it, condition 9); structure_void
        cells stay OMIT (A6); every waterloggable state is written waterlogged=false. Last, every OMIT cell beside an
        air cell becomes a one-cell SKIN of minecraft:structure_void (the grid grows one layer on the sides and top for
        it): the pool's processor list (SEAL_PROCESSORS) turns a skin cell into the containment block where the world
        holds lava or water there and drops it everywhere else, so a lava sea cannot pour into the rooms or the pocket
        and dry terrain is left alone (measured on 26.3 by the liquid research run: 12 of 12 face updates
        let lava in without it; with it the skin became solid in lava and water and the room stayed dry)
    tile_tree_any_y(B, tile, root, pal, ns_pack, blocked) -> one receiving jigsaw per tile, each seam joined at the
        LOWEST y where both cells are solid; never on air, OMIT, a fluid, a block entity or a block whose state turns
        with the structure (condition 4; the turning-block rule is a PRECAUTION, not measured: whether the game
        rotates a jigsaw's final_state has not been tested here)
    check_budget(...)                  -> every tile inside max_distance_from_center of the start piece (condition 9)

T16: the containment and skin are `seal_model(B, ...)`, over any model, and build_model calls it; the
procedural kit (scripts/proc/kit.py) calls it too, with the T14 rim marker. The writer both generators share lives here
too (this file is what --from-capture copies beside a generated generator):
    roof_top / check_roof (NETHER_TOP 122), structure_json (step, liquid settings, spawn overrides, pool aliases),
    structure_set_json (the nether_complexes exclusion zone), pool_json / pool_element, seal_processors, write_json,
    mcmeta, write_zip (fixed bytes)
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import numpy as np

_VENDOR = Path(__file__).resolve().parent / "vendor"
if _VENDOR.is_dir():                       # in the plugin tree; in a staging lib/ the writer sits beside this file
    sys.path.insert(0, str(_VENDOR))
from structure_writer import AIR, OMIT, Byte  # noqa: E402

FLUIDS = ("minecraft:lava", "minecraft:water", "minecraft:bubble_column")
# PRECAUTION (unmeasured,): a jigsaw's final_state may be placed without the structure's rotation, so a
# seam never sits on a block whose state would need turning
ROTATING = {"facing", "axis", "rotation", "north", "east", "south", "west", "shape", "orientation"}
VOID = "minecraft:structure_void"
# rule (skin cell where the world is a fluid -> the containment block), then drop every other skin cell. block_match
# sees the block only: waterlogged world blocks (a waterlogged stair, an ocean ruin's slab) are NOT matched.
SEAL_FLUIDS = ("minecraft:lava", "minecraft:water", "minecraft:bubble_column", "minecraft:kelp", "minecraft:kelp_plant",
               "minecraft:seagrass", "minecraft:tall_seagrass")


def seal_processors(contain: str) -> dict:
    """The processor list every tile's pool element names."""
    return {"processors": [
        {"processor_type": "minecraft:rule", "rules": [
            {"input_predicate": {"predicate_type": "minecraft:block_match", "block": VOID},
             "location_predicate": {"predicate_type": "minecraft:block_match", "block": f},
             "output_state": contain} for f in SEAL_FLUIDS]},     # the string form, as measured on 26.3
        {"processor_type": "minecraft:block_ignore", "blocks": [VOID]}]}


def dry(state: str) -> str:
    """The state with waterlogged=false where it has the property (no template carries water)."""
    name, props = parse_state(state)
    if props.get("waterlogged") == "true":
        props["waterlogged"] = "false"
        return name + "[" + ",".join(f"{k}={v}" for k, v in sorted(props.items())) + "]"
    return state
TYPES = {1: "byte", 3: "int", 8: "string", 9: "list", 10: "compound"}
DIRS_BELOW_SIDE = ((0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1))


def parse_state(s: str):
    if "[" not in s:
        return s, {}
    name, rest = s[:-1].split("[", 1)
    return name, dict(kv.split("=", 1) for kv in rest.split(",") if kv)


def is_fluid(state: str) -> bool:
    name, props = parse_state(state)
    return name in FLUIDS or props.get("waterlogged") == "true"


def load_capture(d) -> dict:
    d = Path(d)
    z = np.load(d / "capture.npz")
    cap = {"ids": z["ids"], "mask": z["mask"], "air": z["air"],
           "void": z["void"] if "void" in z.files else np.zeros(z["ids"].shape, bool),
           "clusters": z["clusters"] if "clusters" in z.files else np.full(z["ids"].shape, -1, np.int32),
           "palette": json.loads((d / "palette.json").read_text(encoding="utf-8")),
           "bes": json.loads((d / "block_entities.json").read_text(encoding="utf-8")),
           "info": json.loads((d / "capture.json").read_text(encoding="utf-8"))}
    if cap["ids"].dtype != np.uint16:
        raise SystemExit(f"capture ids are {cap['ids'].dtype}, expected uint16")
    if not (cap["ids"].shape == cap["mask"].shape == cap["air"].shape):
        raise SystemExit("capture arrays disagree in shape")
    return cap


def be_value(t):
    """capture_build's typed JSON [type, value] -> the value structure_writer.p_value writes with that exact type."""
    tid, v = t
    if tid == 1:
        return Byte(v)
    if tid == 3:
        return int(v)
    if tid == 8:
        return str(v)
    if tid == 10:
        return {k: be_value(x) for k, x in v.items()}
    if tid == 9:
        et, items = v
        return [be_value([et, x]) for x in items]
    raise SystemExit(f"block-entity tag type {tid} cannot be written exactly (condition 6)")


def seal_model(B, pal, contain: str, void=None, skin: bool = True, rim: str | None = None):
    """the capture generator's containment and skin over any model (build_model and the kit share it). The model grows by one
    layer on every side (G index = B index + (1, 1, 1)). Every OMIT face below or beside a fluid becomes `contain`
    (condition 5); with `rim` (a marker state) a face BESIDE a fluid and below none becomes the marker instead,
    which the rim rules turn into lava where the world holds lava and into `contain` elsewhere, so a lake meets a lava
    sea with no brick outline. With skin, every OMIT cell beside an air cell becomes structure_void (A2). void marks
    cells that stay OMIT (a source structure_void, A6). Returns (G, need, skin cells); need marks contained and rim cells."""
    X, Y, Z = B.shape
    G = np.full((X + 2, Y + 2, Z + 2), OMIT, np.uint16)
    G[1:-1, 1:-1, 1:-1] = B
    gvoid = np.zeros(G.shape, bool)
    if void is not None:
        gvoid[1:-1, 1:-1, 1:-1] = void
    fluid_ids = [i for i in range(len(pal)) if i not in (OMIT, AIR) and is_fluid(pal.string(i))]
    isf = np.isin(G, fluid_ids)
    below = np.zeros(G.shape, bool)
    below[:, :-1, :] = isf[:, 1:, :]                        # the cell below a fluid
    nb = below.copy()
    nb[1:, :, :] |= isf[:-1, :, :]
    nb[:-1, :, :] |= isf[1:, :, :]
    nb[:, :, 1:] |= isf[:, :, :-1]
    nb[:, :, :-1] |= isf[:, :, 1:]
    need = nb & (G == OMIT) & ~gvoid
    cname, cprops = parse_state(contain)
    G[need] = pal.state(cname, **cprops)
    if rim is not None:                                     # the lake's outer rim follows the world
        rname, rprops = parse_state(rim)
        G[need & ~below] = pal.state(rname, **rprops)
    skin_cells = 0
    if skin:                                                # A2: a structure_void skin round every air cell
        isa = G == AIR
        na = np.zeros(G.shape, bool)
        na[:, :-1, :] |= isa[:, 1:, :]
        na[:, 1:, :] |= isa[:, :-1, :]
        na[1:, :, :] |= isa[:-1, :, :]
        na[:-1, :, :] |= isa[1:, :, :]
        na[:, :, 1:] |= isa[:, :, :-1]
        na[:, :, :-1] |= isa[:, :, 1:]
        sk = na & (G == OMIT) & ~gvoid
        skin_cells = int(sk.sum())
        G[sk] = pal.state(VOID)
    return G, need, skin_cells


def build_model(cap: dict, pal, contain: str = "minecraft:polished_blackstone_bricks", pocket: bool = True,
                skin: bool = True):
    info = cap["info"]
    replace = info.get("replace", {})
    lut = []
    for e in cap["palette"]:
        src = e["source"]
        name, props = parse_state(src)
        if name in replace:
            name, props = parse_state(replace[name])
        if props.get("waterlogged") == "true":
            props["waterlogged"] = "false"
        lut.append(pal.state(name, **props))
    lut = np.array(lut, np.int64)
    ids, mask, air = cap["ids"], cap["mask"], cap["air"]
    B = np.full(ids.shape, OMIT, np.uint16)
    B[mask] = lut[ids[mask]]
    B[air & ~mask] = AIR
    pocket_cells = 0
    if pocket:
        above = np.zeros(B.shape, bool)
        above[:, max(0, info["pad_y_local"] + 1):, :] = True
        hole = above & (B == OMIT) & ~cap["void"]          # a structure_void cell stays OMIT (A6)
        pocket_cells = int(hole.sum())
        B[hole] = AIR
    if not pocket:
        hole = np.zeros(B.shape, bool)
    # containment (condition 5) and skin (A2): grown one layer on every side (G index = capture-local index + (1, 1, 1)),
    # then cropped to what is written
    G, need, skin_cells = seal_model(B, pal, contain, cap["void"], skin)
    fluid_ids = [i for i in range(len(pal)) if i not in (OMIT, AIR) and is_fluid(pal.string(i))]
    nz = np.argwhere(G != OMIT)
    lo, hi = nz.min(axis=0), nz.max(axis=0) + 1
    M = G[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]].copy()
    d = (np.array([1, 1, 1]) - lo).tolist()                 # model index = capture-local index + d
    be = {}
    for b in cap["bes"]:
        x, y, z = (int(b["pos"][i]) + d[i] for i in range(3))
        if M[x, y, z] in (OMIT, AIR):
            raise SystemExit(f"block entity {b['id']} at capture {b['pos']} is not on a build block")
        be[(x, y, z)] = be_value([10, b["nbt"]])
    contained = (np.argwhere(need) - lo).tolist()
    meta = {"capture_to_model": d, "shape": [int(v) for v in M.shape], "pocket_cells": pocket_cells,
            "air_cells": int((M == AIR).sum()), "build_cells": int(mask.sum()), "contained_cells": contained,
            "contain": contain, "fluid_cells": int(np.isin(M, fluid_ids).sum()), "block_entities": len(be),
            "skin_cells": skin_cells, "void_cells": int(cap["void"].sum())}
    return M, be, meta


def tile_tree_any_y(B, tile, root, pal, ns_pack, blocked=frozenset(), prefix=""):
    """structure_writer.tile_tree's BFS with the seam at the LOWEST y where both cells can carry a jigsaw (condition 4).
    Returns (jigsaws {(ix, y, iz): (orientation, nbt)}, depth {tile: depth}, tiles)."""
    nt = B.shape[0] // tile
    bad = np.zeros(max(len(pal), int(B.max()) + 1), bool)
    bad[OMIT] = bad[AIR] = True
    for i in range(len(pal)):
        if i in (OMIT, AIR):
            continue
        s = pal.string(i)
        name, props = parse_state(s)
        if is_fluid(s) or ROTATING & set(props) or name == VOID:
            bad[i] = True
    blk = np.zeros(B.shape, bool)
    for (x, y, z) in blocked:
        blk[x, y, z] = True
    ok = ~bad[B] & ~blk
    nonempty = {(a, b) for a in range(nt) for b in range(nt)
                if (B[a * tile:(a + 1) * tile, :, b * tile:(b + 1) * tile] != OMIT).any()}
    if root not in nonempty:
        raise SystemExit("the root tile must hold blocks")
    parent, depth, order, jig, tried = {root: None}, {root: 0}, [root], {}, {}
    used = np.zeros(B.shape, bool)
    for t in order:
        a, b = t
        for (da, db), (fac, back) in (((1, 0), ("east", "west")), ((-1, 0), ("west", "east")),
                                       ((0, 1), ("south", "north")), ((0, -1), ("north", "south"))):
            n = (a + da, b + db)
            if n not in nonempty or n in parent:
                continue
            if da:
                pix = a * tile + (tile - 1 if da > 0 else 0)
                cix = pix + da
                zs = slice(b * tile, (b + 1) * tile)
                good = ok[pix, :, zs] & ok[cix, :, zs] & ~used[pix, :, zs] & ~used[cix, :, zs]   # [y, i]
            else:
                piz = b * tile + (tile - 1 if db > 0 else 0)
                ciz = piz + db
                xs = slice(a * tile, (a + 1) * tile)
                good = (ok[xs, :, piz] & ok[xs, :, ciz] & ~used[xs, :, piz] & ~used[xs, :, ciz]).T  # [y, i]
            rows = np.nonzero(good.any(axis=1))[0]
            if not len(rows):
                tried.setdefault(n, []).append(t)
                continue
            y = int(rows[0])
            cands = np.nonzero(good[y])[0]
            i = int(cands[len(cands) // 2])
            if da:
                p, c = (pix, y, b * tile + i), (cix, y, b * tile + i)
            else:
                p, c = (a * tile + i, y, piz), (a * tile + i, y, ciz)
            parent[n] = t
            depth[n] = depth[t] + 1
            order.append(n)
            used[p] = used[c] = True
            tn = f"{n[0]}_{n[1]}"
            jig[p] = (fac + "_up", dict(name="minecraft:empty", target=f"{ns_pack}/{prefix}e_{tn}",
                                        pool=f"{ns_pack}/{prefix}t_{tn}", joint="aligned",
                                        final_state=pal.string(int(B[p]))))
            jig[c] = (back + "_up", dict(name=f"{ns_pack}/{prefix}e_{tn}", target="minecraft:empty",
                                         pool="minecraft:empty", joint="aligned", final_state=pal.string(int(B[c]))))
    missing = nonempty - set(parent)
    if missing:
        raise SystemExit(f"FAIL tiles with no joinable seam at any y to a placed neighbour: "
                         f"{ {m: tried.get(m, []) for m in sorted(missing)} } (seams on air, fluid, block entities and "
                         f"turning blocks are not used)")
    return jig, depth, sorted(nonempty)


def check_budget(tiles, tile, root, budget, height, vertical=256):
    """Every tile's box inside the jigsaw budget around the start piece's centre ((min + max) // 2, as the game takes
    it), and the height inside the vertical budget. Over it, a piece is silently refused at generation."""
    c = (root[0] * tile + (root[0] * tile + tile - 1)) // 2, (root[1] * tile + (root[1] * tile + tile - 1)) // 2
    worst = 0
    for (a, b) in tiles:
        for lo, ce in ((a * tile, c[0]), (b * tile, c[1])):
            worst = max(worst, ce - lo, lo + tile - 1 - ce)
    if worst > budget:
        raise SystemExit(f"FAIL a tile reaches {worst} blocks from the start centre; the budget is {budget}")
    if height > vertical:
        raise SystemExit(f"FAIL height {height} is over the vertical budget {vertical}")
    return worst


# ---------------------------------------------------------------- the shared writer (the capture generator's generator and the kit)
NETHER_TOP = 122            # the highest y below the Nether's bedrock roof (123..127) (the capture generator condition 8, A2)
STEP = "strongholds"        # vanilla villages and portals cannot build over the structure (ice castle ); jigsaw_new's
                            # --step default is the same
EXCLUSION_CHUNKS = 12       # a fortress was built through a 3 x 3 castle 58 blocks away; 12 chunks
                            # keep a full-reach fortress clear of a castle that reaches 63 blocks (an earlier version T10 rescales it)


def roof_top(B, pal, start_y: int) -> int:
    """World y of the highest written cell: model y 0 lands at start_y - 1 (a single pool element's ground-level delta
    is 1). The skin is not counted: it writes nothing unless the world holds a fluid there."""
    void = pal.index.get((VOID, ()), -1)
    written_y = np.nonzero(((B != OMIT) & (B != void)).any(axis=(0, 2)))[0]
    return start_y - 1 + int(written_y.max())


def check_roof(top: int, start_y: int, nether: bool = True, flag: str = "--nether"):
    if nether and top > NETHER_TOP:
        raise SystemExit(f"FAIL {flag}: the top block lands at y {top} > {NETHER_TOP} (the bedrock roof starts at 123); "
                         f"lower START_Y to {start_y - (top - NETHER_TOP)} or less")


def pool_element(location: str, processors: str, weight: int = 1) -> dict:
    return {"weight": weight, "element": {"element_type": "minecraft:single_pool_element", "location": location,
                                          "projection": "rigid", "processors": processors}}


def pool_json(elements, fallback: str = "minecraft:empty") -> dict:
    return {"fallback": fallback, "elements": list(elements)}


def structure_json(biomes, step, terrain, start_pool, size, budget, start_y, nether, spawn_overrides=None,
                   pool_aliases=None) -> dict:
    s = {"type": "minecraft:jigsaw", "biomes": biomes, "step": step, "terrain_adaptation": terrain,
         "start_pool": start_pool, "size": size,
         "max_distance_from_center": {"horizontal": budget, "vertical": 256},
         "start_height": {"type": "minecraft:constant", "value": {"absolute": start_y}},
         "use_expansion_hack": False,
         "liquid_settings": "ignore_waterlogging", "spawn_overrides": spawn_overrides or {}}
    if pool_aliases:
        s["pool_aliases"] = pool_aliases
    if not nether:  # the Nether's surface heightmap is the bedrock roof: there, a constant height and no projection
        s["project_start_to_heightmap"] = "WORLD_SURFACE_WG"
    return s


def structure_set_json(structure: str, spread: dict, exclusion: int | None = None) -> dict:
    s = {"structures": [{"structure": structure, "weight": 1}],
         "placement": {"type": "minecraft:random_spread", **spread}}
    if exclusion:   # fortresses and bastions share one set
        s["placement"]["exclusion_zone"] = {"other_set": "minecraft:nether_complexes", "chunk_count": exclusion}
    return s


def mcmeta(description: str, fmt) -> dict:
    return {"pack": {"description": description, "min_format": fmt, "max_format": fmt}}


def write_json(path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1))


def write_zip(out, z) -> None:
    """Every file under out, in sorted order, at one fixed date."""
    out = Path(out)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:   # A8: same input, same bytes
        for rel in sorted(f.relative_to(out).as_posix() for f in out.rglob("*") if f.is_file()):
            zf.writestr(zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0)), (out / rel).read_bytes(),
                        compress_type=zipfile.ZIP_DEFLATED)
