"""Custom trees -> structure templates (and jigsaw tiles for the big ones), sorted by the forest they belong to.

This is the builder; the tree-builder agent drives it (agents/tree-builder.md holds the craft - the End-tree
method, sizes, fences for twigs). Methods, each a model generator under scripts/trees/:
    end      the End-tree method (leaning tapering trunk, 11 branches, hidden lights, foliage, drips)  trees/end_tree.py
    type     eight shapes: baobab umbrella banyan willow windswept mushroom wisteria reclining        trees/tree_types.py
    winter   bare deciduous, fence twigs, snow; sizes sapling young mature big(2x2) ancient(3x3 ring) trees/winter_tree.py
    conifer  giant redwood / sequoia / pine: round 3-7 wide trunk, buttress roots, whorled boughs        (here)
    model    any block model already made: a {"x,y,z": "state"} JSON (litematic exports, captures)
Every tree is normalised: lowest block to y = SINK, the trunk's foot carried SINK blocks into the ground so it never
floats on a slope, leaves forced persistent, waterloggable blocks dry, everything else OMIT (the tree carves no air).
Footprint up to TILE*1.5 (48) -> one template; wider -> 32x32 tiles chained by one receiving jigsaw each
(jigsaw_capture.tile_tree_any_y, the ice-castle pattern), the root tile holding the trunk.

Writes into a STAGING folder (outside every git tree; the pack adopts it from there):
    pack/data/<ns>/structure/trees/<forest>/<name>[/t_a_b].nbt
    pack/data/<ns>/worldgen/template_pool/trees/<forest>/<name>/start.json (+ t_a_b.json per tile)
    pack/data/<ns>/worldgen/structure/trees/<forest>/<name>.json      (jigsaw structure, the forest's biomes)
    pack/data/<ns>/worldgen/structure_set/trees/<forest>/<name>.json  (random_spread, --spacing/--separation)
    previews/<forest>__<name>.png   side and top view to LOOK at before handing it on
    catalogue.json                  one row per tree: forest, method, args, size, blocks, tiles, biomes
    python tree_builder.py forests
    python tree_builder.py build --out STAGING --forest taiga --name redwood_a --method conifer --species spruce --height 52 --width 5 [--seed 3]
    python tree_builder.py build --out STAGING --forest dark_oak --name bare_ancient --method winter --species dark_oak --size ancient
    python tree_builder.py build --out STAGING --forest savanna --name baobab_n --method type --type baobab --palette natural
    python tree_builder.py build --out STAGING --forest end --name basalt --method end --palette basalt_amethyst
    python tree_builder.py build --out STAGING --forest forest --name my_oak_1 --method model --model M.json
    options: --ns packsmith --mc 26.4 --biomes a,b (overrides the forest's) --spacing 24 --separation 8 --salt N --sink 2
"""
from __future__ import annotations

import argparse, json, math, random, sys, zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "trees")); sys.path.insert(0, str(HERE / "vendor"))
from _staging import staging_dir  # noqa: E402
from _versions import target  # noqa: E402
from structure_writer import Palette, pack_template, OMIT  # noqa: E402
import jigsaw_capture as JC  # noqa: E402

TAG = "[tree_builder]"
TILE, SINGLE_MAX = 32, 48
# Forest -> biomes. For a custom biome pass --biomes, e.g. mypack:amber_wood.
FORESTS = {
    "pale_oak": ["minecraft:pale_garden"],
    "taiga": ["minecraft:taiga", "minecraft:old_growth_pine_taiga", "minecraft:old_growth_spruce_taiga"],
    "snowy": ["minecraft:snowy_taiga", "minecraft:snowy_plains", "minecraft:grove"],
    "birch": ["minecraft:birch_forest", "minecraft:old_growth_birch_forest"],
    "dark_oak": ["minecraft:dark_forest"],
    "forest": ["minecraft:forest", "minecraft:flower_forest"],
    "badlands": ["minecraft:wooded_badlands"],
    "savanna": ["minecraft:savanna", "minecraft:savanna_plateau", "minecraft:windswept_savanna"],
    "jungle": ["minecraft:jungle", "minecraft:sparse_jungle", "minecraft:bamboo_jungle"],
    "swamp": ["minecraft:swamp", "minecraft:mangrove_swamp"],
    "cherry": ["minecraft:cherry_grove"],
    "end": ["minecraft:end_highlands", "minecraft:end_midlands"],
    "nether": ["minecraft:crimson_forest", "minecraft:warped_forest"],
}
CONIFER = {"spruce": ("spruce_log", "spruce_leaves", "spruce_wood"), "redwood": ("mangrove_log", "spruce_leaves", "mangrove_wood"),
           "sequoia": ("jungle_log", "spruce_leaves", "jungle_wood"), "pine": ("spruce_log", "spruce_leaves", "spruce_wood")}


def log(msg):
    print(f"{TAG} {msg}", flush=True)


# ---------------------------------------------------------------- the conifer method (big vanilla-style trees)
def conifer(species, height, width, seed):
    """A giant conifer: round trunk `width` across tapering to 1, buttress roots, whorls of boughs that shorten up the
    trunk (a cone), each bough a log arm drooping at the tip with a leaf sleeve; a leaf spire on top. Bark-all-sides
    wood for the buttresses. Redwood = mangrove bark (red), sequoia = jungle bark (orange-brown)."""
    lg, lv, wd = CONIFER[species]
    rnd = random.Random(seed); M = {}
    def put(p, b, over=True):
        p = (round(p[0]), round(p[1]), round(p[2]))
        if over or p not in M: M[p] = b
    bare = int(height * (0.45 if species in ("redwood", "sequoia") else 0.3))   # clear trunk below the crown
    for y in range(height):
        r = max(0.5, width / 2 * (1 - 0.85 * y / height))
        for dx in range(-width, width + 1):
            for dz in range(-width, width + 1):
                if dx * dx + dz * dz <= r * r: put((dx, y, dz), f"minecraft:{lg}[axis=y]")
    for k in range(5 + width):                                       # buttress roots
        a = 2 * math.pi * k / (5 + width) + rnd.uniform(-0.3, 0.3)
        for i in range(width // 2, width + 3):
            hgt = max(0, round((width + 3 - i) * 0.9))
            for y in range(hgt): put((math.cos(a) * i, y, math.sin(a) * i), f"minecraft:{wd}")
    y = bare
    while y < height - 3:                                            # whorls
        frac = (y - bare) / max(1, height - bare)
        L = max(2, round((width * 1.6 + 6) * (1 - frac) + 1))
        for k in range(rnd.randint(4, 6)):
            a = rnd.uniform(0, 2 * math.pi); dx, dz = math.cos(a), math.sin(a)
            for i in range(1, L + 1):
                droop = -round(max(0, i - L * 0.6) * 0.5)
                p = (dx * (width / 2 + i), y + droop, dz * (width / 2 + i))
                put(p, f"minecraft:{lg}[axis={'x' if abs(dx) > abs(dz) else 'z'}]")
                rr = 1.6 if i < L - 1 else 1.1
                for ex in (-1, 0, 1):
                    for ey in (-1, 0, 1):
                        for ez in (-1, 0, 1):
                            if ex * ex + ey * ey + ez * ez <= rr * rr and rnd.random() < 0.85:
                                put((p[0] + ex, p[1] + ey, p[2] + ez), f"minecraft:{lv}", over=False)
        y += rnd.randint(2, 4)
    for y in range(height - 4, height + 4):                          # spire
        r = max(0, (height + 4 - y) / 3)
        for dx in range(-2, 3):
            for dz in range(-2, 3):
                if dx * dx + dz * dz <= r * r: put((dx, y, dz), f"minecraft:{lv}", over=False)
        if y < height + 2: put((0, y, 0), f"minecraft:{lg}[axis=y]")
    return M


# ---------------------------------------------------------------- model from a method
def make_model(a) -> dict:
    if a.method == "conifer":
        return conifer(a.species or "spruce", a.height or 44, a.width or 5, a.seed)
    if a.method == "end":
        import end_tree
        return end_tree.grow(end_tree.PALETTES[a.palette or "basalt_amethyst"], a.seed)
    if a.method == "type":
        import tree_types as TT
        t = TT.T(a.seed, TT.PAL[a.type][a.palette or "natural"]); TT.TYPES[a.type](t)
        return {p: v for p, v in t.M.items() if v and not v.endswith("None")}
    if a.method == "winter":
        import winter_tree as WT
        size = next(s for s in WT.SIZES if s[0] == (a.size or "mature"))
        cells, edges = WT.tree(a.species or "oak", size, 0, 0, random.Random(a.seed))
        return WT.states(a.species or "oak", cells, edges)
    if a.method == "model":
        d = json.loads(Path(a.model).read_text(encoding="utf-8"))
        return {tuple(int(v) for v in k.split(",")): s for k, s in d.items()}
    raise SystemExit(f"{TAG} FAIL unknown --method {a.method}")


def tidy(state: str) -> str:
    s = state if state.startswith("minecraft:") or ":" in state.split("[")[0] else "minecraft:" + state
    name = s.split("[")[0]
    props = dict(kv.split("=") for kv in s[len(name) + 1:-1].split(",")) if "[" in s else {}
    if name.endswith("_leaves"): props["persistent"] = "true"
    if "waterlogged" in props: props["waterlogged"] = "false"
    return name + ("[" + ",".join(f"{k}={v}" for k, v in sorted(props.items())) + "]" if props else "")


def normalise(M: dict, sink: int):
    """Lowest block to y = sink; every trunk/root cell on the bottom layer carried down `sink` blocks."""
    M = {p: tidy(v) for p, v in M.items() if v and not v.endswith(":air")}
    x0 = min(p[0] for p in M); y0 = min(p[1] for p in M); z0 = min(p[2] for p in M)
    out = {(x - x0, y - y0 + sink, z - z0): v for (x, y, z), v in M.items()}
    for (x, y, z), v in list(out.items()):
        if y == sink and any(w in v for w in ("_log", "_wood", "_stem", "_hyphae", "fence", "wall")):
            for d in range(1, sink + 1): out[(x, y - d, z)] = v
    return out


def preview(M: dict, path: Path):
    try:
        from PIL import Image
    except ImportError:
        return log("no PIL: preview skipped")
    X = max(p[0] for p in M) + 1; Y = max(p[1] for p in M) + 1; Z = max(p[2] for p in M) + 1
    s = max(2, min(8, 1200 // max(2 * X + 4, Y)))
    img = Image.new("RGB", ((2 * X + 4) * s, (max(Y, Z) + 1) * s), (235, 235, 230))
    def col(v):
        n = v.split("[")[0].split(":")[-1]
        if "leaves" in n or "moss" in n or "vine" in n: return {"cherry": (240, 170, 200), "pale": (180, 190, 175), "azalea": (90, 140, 60)}.get(n.split("_")[0], (60, 120, 50))
        if "snow" in n: return (250, 250, 255)
        h = zlib.crc32(n.encode()); return (90 + h % 90, 60 + (h >> 8) % 70, 40 + (h >> 16) % 50)
    front = {}                                                       # side view (looking north): nearest z wins
    for (x, y, z), v in M.items():
        if (x, y) not in front or z > front[(x, y)][0]: front[(x, y)] = (z, v)
    for (x, y), (_, v) in front.items():
        img.paste(col(v), (x * s, (Y - 1 - y) * s, x * s + s, (Y - y) * s))
    top = {}
    for (x, y, z), v in M.items():
        if (x, z) not in top or y > top[(x, z)][0]: top[(x, z)] = (y, v)
    for (x, z), (_, v) in top.items():                               # top view, right of the side view
        ox = (X + 4) * s
        img.paste(col(v), (ox + x * s, z * s, ox + x * s + s, z * s + s))
    img.save(path)


# ---------------------------------------------------------------- writing
def to_grid(M: dict, pad_to: int):
    X = max(p[0] for p in M) + 1; Y = max(p[1] for p in M) + 1; Z = max(p[2] for p in M) + 1
    n = max(X, Z); n = -(-n // pad_to) * pad_to if pad_to else n
    pal = Palette(); B = np.zeros((n if pad_to else X, Y, n if pad_to else Z), np.uint16)
    for (x, y, z), v in M.items():
        name = v.split("[")[0]
        props = dict(kv.split("=") for kv in v[len(name) + 1:-1].split(",")) if "[" in v else {}
        B[x, y, z] = pal.state(name, **props)
    return B, pal


def bridge(B, pal):
    """Trees are airy: two neighbouring tiles can share no cell pair that is solid on both sides of the seam, and the
    tiler then refuses. For every such pair, copy one non-turning solid block across the seam (the lowest one), so a
    jigsaw has a joint. Adds at most one block per tile pair (a leaf beside a leaf, usually). Returns cells added."""
    nt, added = B.shape[0] // TILE, 0
    def good(i):
        if i in (0, 1): return False
        name, props = JC.parse_state(pal.string(int(i)))
        return not (JC.ROTATING & set(props)) and not JC.is_fluid(pal.string(int(i)))
    G = np.vectorize(good)(np.arange(len(pal)))
    for a in range(nt):
        for b in range(nt):
            for da, db in ((1, 0), (0, 1)):
                if a + da >= nt or b + db >= nt: continue
                if da: L, Rr = B[a * TILE + TILE - 1, :, b * TILE:(b + 1) * TILE], B[(a + 1) * TILE, :, b * TILE:(b + 1) * TILE]
                else: L, Rr = B[a * TILE:(a + 1) * TILE, :, b * TILE + TILE - 1], B[a * TILE:(a + 1) * TILE, :, (b + 1) * TILE]
                if not (B[a * TILE:(a + 1) * TILE, :, b * TILE:(b + 1) * TILE] != OMIT).any(): continue
                if not (B[(a + da) * TILE:(a + da + 1) * TILE, :, (b + db) * TILE:(b + db + 1) * TILE] != OMIT).any(): continue
                if (G[L] & G[Rr]).any(): continue
                for src, dst in ((L, Rr), (Rr, L)):
                    c = np.argwhere(G[src] & (dst == OMIT))
                    if len(c):
                        y, i = c[np.argmin(c[:, 0])]; dst[y, i] = src[y, i]; added += 1; break
    return added


def build(a):
    out = staging_dir(a.out) if a.out else None
    if out is None: raise SystemExit(f"{TAG} FAIL --out STAGING is required (outside every git tree)")
    t = target(a.mc)
    M = normalise(make_model(a), a.sink)
    X = max(p[0] for p in M) + 1; Y = max(p[1] for p in M) + 1; Z = max(p[2] for p in M) + 1
    biomes = a.biomes.split(",") if a.biomes else FORESTS.get(a.forest)
    if not biomes: raise SystemExit(f"{TAG} FAIL forest {a.forest!r} has no biome list: pass --biomes")
    ns, path = a.ns, f"trees/{a.forest}/{a.name}"
    pk = out / "pack" / "data" / ns
    single = X <= SINGLE_MAX and Z <= SINGLE_MAX
    if single:
        B, pal = to_grid(M, 0)
        nbt, n = pack_template(B, pal, (0, 0), lambda *_: None, {}, Y, t.data_version, keys=t.palette_keys)
        f = pk / "structure" / f"{path}.nbt"; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(nbt)
        JC.write_json(pk / "worldgen" / "template_pool" / path / "start.json",
                      JC.pool_json([JC.pool_element(f"{ns}:{path}", "minecraft:empty")]))
        tiles, depth_max, budget = 1, 0, max(X, Z)
    else:
        B, pal = to_grid(M, TILE)
        # root tile: the one holding the trunk's foot (the bottom layer's centre of mass)
        foot = np.argwhere(B[:, a.sink, :] != OMIT); cx, cz = foot.mean(axis=0)
        root = (int(cx) // TILE, int(cz) // TILE)
        nb = bridge(B, pal)
        if nb: log(f"bridged {nb} tile seam(s) with one copied block each")
        jig, depth, tl = JC.tile_tree_any_y(B, TILE, root, pal, f"{ns}:{path}")
        for (ta, tb) in tl:
            sub = B[ta * TILE:(ta + 1) * TILE, :, tb * TILE:(tb + 1) * TILE]
            nbt, n = pack_template(sub, pal, (ta * TILE, tb * TILE), lambda x, y, z: jig.get((x, y, z)), {}, Y,
                                   t.data_version, keys=t.palette_keys)
            f = pk / "structure" / path / f"t_{ta}_{tb}.nbt"; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(nbt)
            pool = "start" if (ta, tb) == root else f"t_{ta}_{tb}"
            JC.write_json(pk / "worldgen" / "template_pool" / path / f"{pool}.json",
                          JC.pool_json([JC.pool_element(f"{ns}:{path}/t_{ta}_{tb}", "minecraft:empty")]))
        tiles, depth_max = len(tl), max(depth.values())
        budget = max(abs(ta * TILE + TILE // 2 - (root[0] * TILE + TILE // 2)) + TILE for ta, _ in tl)
        budget = max(budget, max(abs(tb * TILE + TILE // 2 - (root[1] * TILE + TILE // 2)) + TILE for _, tb in tl))
        if budget > 128: raise SystemExit(f"{TAG} FAIL tree too wide for one jigsaw budget (128): {X}x{Z}")
    s = JC.structure_json(biomes, "surface_structures", "beard_thin", f"{ns}:{path}/start", min(20, depth_max + 1),
                          min(128, max(budget, 16)), -a.sink, False)
    JC.write_json(pk / "worldgen" / "structure" / f"{path}.json", s)
    salt = a.salt if a.salt is not None else zlib.crc32(path.encode()) % 1_000_000_000
    JC.write_json(pk / "worldgen" / "structure_set" / f"{path}.json",
                  JC.structure_set_json(f"{ns}:{path}", {"spacing": a.spacing, "separation": a.separation, "salt": salt}))
    (out / "previews").mkdir(exist_ok=True)
    preview(M, out / "previews" / f"{a.forest}__{a.name}.png")
    cat = out / "catalogue.json"
    rows = json.loads(cat.read_text(encoding="utf-8")) if cat.exists() else []
    rows = [r for r in rows if r["id"] != f"{ns}:{path}"]
    rows.append({"id": f"{ns}:{path}", "forest": a.forest, "biomes": biomes, "method": a.method,
                 "args": {k: v for k, v in vars(a).items() if k not in ("out", "cmd") and v is not None},
                 "size": [X, Y, Z], "blocks": len(M), "tiles": tiles, "mc": t.id})
    cat.write_text(json.dumps(sorted(rows, key=lambda r: r["id"]), indent=1), encoding="utf-8")
    log(f"OK {ns}:{path}: {X}x{Y}x{Z}, {len(M)} blocks, {'1 template' if single else f'{tiles} jigsaw tiles, depth {depth_max}'}, "
        f"biomes {', '.join(biomes)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("forests")
    b = sub.add_parser("build")
    for k in ("out", "forest", "name", "method"): b.add_argument("--" + k, required=True)
    for k in ("species", "size", "type", "palette", "model", "biomes", "mc"): b.add_argument("--" + k)
    b.add_argument("--ns", default="packsmith")
    for k, d in (("seed", 7), ("height", None), ("width", None), ("spacing", 24), ("separation", 8), ("salt", None), ("sink", 2)):
        b.add_argument("--" + k, type=int, default=d)
    a = ap.parse_args()
    if a.cmd == "forests":
        for k, v in FORESTS.items(): print(f"{k:10s} {', '.join(v)}")
        return
    build(a)


if __name__ == "__main__":
    main()
